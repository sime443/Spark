"""A fixed, human-paced workshop. No model calls, background jobs or automatic forwarding."""
from hashlib import sha256

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from . import agent_transport, agent_work, work
from .models import Agent, AgentRun, Brick, Workshop, WorkshopStep


Role = WorkshopStep.Role
DEPENDENCIES = {
    Role.FIRST: (),
    Role.SECOND: (),
    Role.CHALLENGE: (Role.FIRST, Role.SECOND),
    Role.HANDOFF: (Role.FIRST, Role.SECOND, Role.CHALLENGE),
}
FIELDS = {
    "start": {"question", "excerpt", "first", "second"},
    "example": set(),
    "answer": {"role", "answer"},
    "request": {"role", "agent", "preview", "consent", "remote"},
    "submit": {"kind", "summary", "evidence", "confirm"},
    "cancel": set(),
}


def example():
    """A fixed counterexample. No workspace information enters this exercise."""
    return dict(
        question="Can four sealed boxes fit in two crates?",
        excerpt="The boxes weigh 6, 6, 6 and 2 kg. Each crate holds at most 10 kg. Space is ample.",
        first="Estimate how many crates we need by weight.",
        second="Make an actual packing plan.",
    ), {
        Role.FIRST: "6 + 6 + 6 + 2 = 20 kg. Two crates have 20 kg of capacity, so two look sufficient.",
        Role.SECOND: "Pack 6 + 2 kg in one crate. The other two boxes weigh 12 kg together. I need three crates.",
        Role.CHALLENGE: "Total capacity gives a lower bound. No pair of 6 kg boxes fits in one 10 kg crate. "
                        "The three heavy boxes need three different crates, whatever order we try.",
        Role.HANDOFF: "Bring three crates. Pack 8, 6 and 6 kg. Check that the boxes must stay sealed. "
                      "If splitting the contents is allowed, try two loads of 10 kg instead.",
    }


def start(actor, task, data, *, demo):
    if task.state == Brick.State.GROUP:
        raise work.WorkError("Choose one individual task.", 404)
    if demo:
        brief, answers = example()
    else:
        if task.state != Brick.State.WORKING or task.assignee_id != actor.pk:
            raise work.WorkError("Claim this task before starting a workshop.", 403)
        brief = {
            "question": work.text_value(data.get("question"), "one question", 1000),
            "excerpt": data.get("excerpt", "").strip(),
            "first": work.text_value(data.get("first"), "a job for the first worker", 500),
            "second": work.text_value(data.get("second"), "a job for the second worker", 500),
        }
        if len(brief["excerpt"]) > 2000:
            raise work.WorkError("Keep the excerpt to 2,000 characters or fewer.")
        if brief["first"].casefold().split() == brief["second"].casefold().split():
            raise work.WorkError("Give the two workers different jobs.")
        answers = {}
    session = Workshop.objects.create(owner=actor, task=task, version=task.version, example=demo, **brief)
    WorkshopStep.objects.bulk_create([
        WorkshopStep(workshop=session, role=role, answer=answers.get(role, ""),
                     completed=session.created if demo else None)
        for role in Role
    ])


def load_steps(session):
    steps = {step.role: step for step in session.steps.select_related("run__agent__sponsor")}
    if steps.keys() != DEPENDENCIES.keys():
        raise work.WorkError("This workshop is incomplete. Close it and start again.", 409)
    return steps


def status(session, task, steps):
    if session.finding_id:
        return "submitted"
    if (task.archived_at or task.version != session.version or task.state == Brick.State.GROUP or
            not session.example and (task.state != Brick.State.WORKING or task.assignee_id != session.owner_id)):
        return "stale"
    return "ready" if all(step.completed for step in steps.values()) else "active"


def preview(session, steps, role):
    """Build only from explicitly selected text. Two independent workers never see each other."""
    if any(not steps[key].completed for key in DEPENDENCIES[role]):
        return None
    instructions = {
        Role.FIRST: session.first,
        Role.SECOND: session.second,
        Role.CHALLENGE: "Compare both notes. Identify the weakest assumption and a check that could disprove it.",
        Role.HANDOFF: "Use both notes and the challenge. Propose a next action, its evidence and what remains uncertain.",
    }
    prompt = f"{session.question}\n\n{role.label}\n{instructions[role]}"
    parts = [session.excerpt] if session.excerpt else []
    for key in DEPENDENCIES[role]:
        parts.append(f"{key.label} note\n{steps[key].answer}")
    context = "\n\n".join(parts)
    # A changed packet, including changes to fixed instructions after an upgrade, needs a fresh preview.
    packet = agent_transport.packet(prompt, context)
    return {"prompt": prompt, "context": context, "packet": packet,
            "preview": sha256(packet.encode()).hexdigest()}


def describe_step(session, steps, role, active):
    step = steps[role]
    brief = preview(session, steps, role)
    run = step.run
    if run and (run.requester_id, run.task_id, run.version) != (session.owner_id, session.task_id, session.version):
        raise work.WorkError("This request does not match the workshop.", 409)
    actions = []
    if step.completed:
        state = "done"
    elif brief is None:
        state = "locked"
    elif run and run.status in agent_work.PRIVATE:
        state = "waiting"
    elif run and run.status == AgentRun.Status.PROPOSED:
        state = "decision"
    else:
        state = "ready"
        if active:
            actions = ["answer"] if run else ["answer", "request"]
    return {
        "role": role, "label": role.label, "status": state, "actions": actions,
        **(brief or {"prompt": "", "context": "", "packet": "", "preview": ""}),
        "answer": step.answer,
        "run": {
            "id": run.pk, "name": run.agent.name, "sponsor": run.agent.sponsor.username,
            "status": run.status, "reply": run.reply if run.shared else "",
        } if run else None,
    }


def check_scope(actor, ident):
    agent_work.require_human(actor)
    if ident not in agent_work.workspace():
        raise work.WorkError("This task is unavailable.", 404)


def snapshot(actor, ident):
    check_scope(actor, ident)
    task = Brick.objects.get(pk=ident)
    session = Workshop.objects.filter(task=task, owner=actor).order_by("-pk").first()
    actions = []
    info = None
    if session and not session.cancelled:
        steps = load_steps(session)
        state = status(session, task, steps)
        info = {
            "id": session.pk, "version": session.version, "revision": session.revision,
            "example": session.example, "status": state, "finding": session.finding_id,
            "question": session.question, "excerpt": session.excerpt, "first": session.first, "second": session.second,
            "steps": [describe_step(session, steps, role, state == "active") for role in Role],
        }
        if state != "submitted":
            actions.append("cancel")
        if state == "ready" and not session.example:
            actions.append("submit")
    if session is None and task.state == Brick.State.GROUP:
        raise work.WorkError("Choose one individual task.", 404)
    if (info is None or info["status"] == "submitted") and not task.archived_at and task.state != Brick.State.GROUP:
        if task.state == Brick.State.WORKING and task.assignee_id == actor.pk:
            actions.append("start")
        actions.append("example")
    providers = agent_transport.routes()
    agents = Agent.objects.filter(retired=None).select_related("sponsor", "account").order_by("name", "pk")
    return {
        "version": task.version, "actions": actions, "session": info,
        "agents": [
            {"id": agent.pk, "name": agent.name, "sponsor": agent.sponsor.username,
             "provider": agent.provider, "label": agent.label}
            for agent in agents if agent_work.available(agent, providers)
        ],
    }


def request_agent(actor, task, step, data, details):
    if data.get("preview") != details["preview"]:
        raise work.WorkError("Review the current brief before requesting help.", 409)
    agent_id = work.positive_id(data.get("agent"))
    # Reuse route pinning, per-request consent and the unique outstanding-request constraint.
    # This operation only places a request in the sponsor's inbox. Agents handles any subsequent send.
    agent_work.manage_agent(actor, task, {
        "agent": agent_id, "prompt": details["prompt"], "context": details["context"],
        "consent": data.get("consent"), "remote": data.get("remote"),
    }, agent_transport.routes(), "request")
    step.run = AgentRun.objects.get(
        task=task, requester=actor, agent_id=agent_id, status=AgentRun.Status.REQUESTED,
    )
    step.save(update_fields=["run"])


def close(actor, session):
    session.cancelled = timezone.now()
    # Do not touch unrelated requests or erase shared proposals. Late replies lose their reservation.
    AgentRun.objects.filter(
        pk__in=session.steps.values("run_id"), task_id=session.task_id, requester=actor,
        version=session.version, status__in=agent_work.PRIVATE,
    ).update(status=AgentRun.Status.CANCELLED, cancelled=session.cancelled, cancelled_by=actor)


def advance(actor, task, session, data, action):
    if action == "cancel":
        close(actor, session)
    else:
        steps = load_steps(session)
        state = status(session, task, steps)
        if state == "stale" or session.example:
            raise work.WorkError("Only closing is available for this workshop.", 409)
        if action == "submit":
            if state != "ready":
                raise work.WorkError("Finish the four roles before submitting a result.", 409)
            if data.get("confirm") != "yes":
                raise work.WorkError("Confirm you want to share this result for independent review.", 403)
            session.finding = work.submit(actor, task.pk, session.version, data)
        else:
            if data.get("role") not in Role.values:
                raise work.WorkError("Choose one of the four roles.")
            role = Role(data["role"])
            details = describe_step(session, steps, role, state == "active")
            if action not in details["actions"]:
                raise work.WorkError("Check this role and any open request before continuing.", 409)
            step = steps[role]
            if action == "request":
                request_agent(actor, task, step, data, details)
            else:
                step.answer = work.text_value(data.get("answer"), "a note for the next role", 1200)
                step.completed = timezone.now()
                step.save(update_fields=["answer", "completed"])
    session.revision += 1
    session.save(update_fields=["revision", "updated", "cancelled", "finding"])


@sensitive_variables()
def act(actor, ident, data):
    try:
        with transaction.atomic():
            check_scope(actor, ident)
            action = data.get("action")
            allowed = {"action", "version", "csrfmiddlewaretoken"}
            if action not in ("start", "example"):
                allowed.update({"session", "revision"})
            if action not in FIELDS or set(data) - allowed - FIELDS[action]:
                raise work.WorkError("Use only the fields for this action.")
            if any(len(values) != 1 or "\x00" in values[0] for _, values in data.lists()):
                raise work.WorkError("Each field must contain a single text value.")
            task = work.current(actor, ident, data.get("version"), allow_archived=action == "cancel")
            if action in ("start", "example"):
                start(actor, task, data, demo=action == "example")
                return
            session = Workshop.objects.select_for_update().filter(
                owner=actor, task=task, pk=work.positive_id(data.get("session")),
            ).first()
            if session is None:
                raise work.WorkError("That workshop is unavailable.", 404)
            if session.cancelled or session.finding_id or str(session.revision) != data.get("revision"):
                raise work.WorkError("This workshop changed. Refresh before continuing.", 409)
            advance(actor, task, session, data, action)
    except IntegrityError:
        raise work.WorkError("A workshop or request already exists. Refresh before continuing.", 409) from None
