"""Two human approvals for a single immutable brief. AI replies are data only."""
from contextlib import ExitStack
import re
from threading import BoundedSemaphore
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from . import agent_transport, work
from .agent_models import Agent, AgentRun
from .models import Brick
from .workspace import build_id


Status = AgentRun.Status
# Reserve four of the release server's six threads for ordinary workspace traffic.
_PROVIDER_SLOTS = BoundedSemaphore(2)
PRIVATE = (Status.REQUESTED, Status.SENDING, Status.WAITING, Status.DRAFT)
PUBLIC = (Status.PROPOSED, Status.USED, Status.DECLINED)
FIELDS = {
    "register": {"name", "provider"},
    "retire": {"agent"},
    "request": {"agent", "prompt", "context", "consent", "remote"},
    "dispatch": {"run", "consent", "remote"},
    "reply": {"run", "reply"},
    "share": {"run"},
    "decide": {"run", "decision", "note"},
    "cancel": {"run"},
}


def human(user):
    return user.is_authenticated and user.is_active and user.last_name != "AI" and user.has_usable_password()


def require_human(actor):
    if (not human(actor) or Agent.objects.filter(account=actor).exists()
            or not get_user_model().objects.filter(pk=actor.pk, is_active=True).exists()):
        raise work.WorkError("Sign in with a human member account.", 403)


def workspace():
    root = build_id()
    return work.scope_rows(root) if root else []


def available(agent, providers):
    route = providers.get(agent.provider)
    account = agent.account
    return bool(route and route.destination == agent.destination and not agent.retired
                and human(agent.sponsor) and account.last_name == "AI" and not account.is_active
                and not account.is_staff and not account.is_superuser and not account.has_usable_password())


def require_consent(data, agent):
    if data.get("consent") != "yes":
        raise work.WorkError("Confirm permission to share this exact brief with the selected AI.", 403)
    if agent.provider == Agent.Provider.REMOTE and data.get("remote") != "yes":
        raise work.WorkError("Confirm separate permission for this remote provider.", 403)


def register(actor, data, providers):
    name = work.text_value(data.get("name"), "an AI name", 40)
    if not re.fullmatch(r"[\w][\w .-]*", name):
        raise work.WorkError("Use letters, numbers, underscores, dots, spaces or hyphens.")
    route = providers.get(data.get("provider"))
    if not route:
        raise work.WorkError("Choose an available provider.")
    # Never adopt an existing member, even if an agent's display name matches.
    account = get_user_model().objects.create_user(
        username="ai-" + uuid4().hex, password=None, first_name=name, last_name="AI",
        is_active=False, is_staff=False, is_superuser=False,
    )
    Agent.objects.create(account=account, sponsor=actor, name=name, provider=route.id,
                         label=route.label, destination=route.destination)


def participants(actor):
    return Q(requester=actor) | Q(agent__sponsor=actor)


def cancel_for_member(member):
    """Run within the suspension transaction. Restoring a login never revives consent."""
    AgentRun.objects.filter(participants(member), status__in=PRIVATE).update(
        status=Status.CANCELLED, cancelled=timezone.now(), cancelled_by=None,
    )


def runs():
    return AgentRun.objects.select_related("task", "agent__account", "agent__sponsor", "requester", "cancelled_by")


def actions(run, actor, providers):
    """Source of both UI affordances and server-side authorization."""
    sponsor = run.agent.sponsor_id == actor.pk
    requester = run.requester_id == actor.pk
    if run.status == Status.PROPOSED:
        return ["decide"] if requester and not run.task.archived_at else []
    if run.status not in PRIVATE or not (sponsor or requester):
        return []
    allowed = ["cancel"]
    if (not sponsor or run.task.archived_at or run.task.version != run.version
            or not human(run.requester) or not available(run.agent, providers)):
        return allowed
    action = {Status.REQUESTED: "dispatch", Status.WAITING: "reply", Status.DRAFT: "share"}.get(run.status)
    return [action, *allowed] if action else allowed


def manage_agent(actor, task, data, providers, action):
    agent = Agent.objects.select_for_update().select_related("sponsor", "account").filter(
        pk=work.positive_id(data.get("agent")), retired=None,
    ).first()
    if not agent:
        raise work.WorkError("That AI is unavailable.", 404)
    if action == "retire":
        if agent.sponsor_id != actor.pk:
            raise work.WorkError("Only this AI's sponsor can retire it.", 403)
        agent.retired = timezone.now()
        agent.save(update_fields=["retired"])
        agent.runs.filter(status__in=PRIVATE).update(
            status=Status.CANCELLED, cancelled=agent.retired, cancelled_by=actor,
        )
        return
    if not available(agent, providers):
        raise work.WorkError("That AI or its original provider is unavailable.", 409)
    if task.state == Brick.State.GROUP:
        raise work.WorkError("Choose an individual task for AI help.")
    require_consent(data, agent)
    prompt = work.text_value(data.get("prompt"), "a question", 2000)
    context = data.get("context", "").strip()
    if len(context) > 6000:
        raise work.WorkError("Keep the excerpt to 6,000 characters or fewer.")
    AgentRun.objects.create(task=task, version=task.version, agent=agent, requester=actor,
                            prompt=prompt, context=context)


def move(actor, task, data, providers, action, cleanup):
    run = runs().select_for_update().filter(
        participants(actor), pk=work.positive_id(data.get("run")), task=task,
    ).first()
    if not run:
        raise work.WorkError("That request is unavailable.", 404)
    if action not in actions(run, actor, providers):
        if action in ("dispatch", "reply", "share") and run.agent.sponsor_id != actor.pk:
            raise work.WorkError("Only this AI's sponsor can take that action.", 403)
        if action == "decide" and run.requester_id != actor.pk:
            raise work.WorkError("Only the requester can record that decision.", 403)
        raise work.WorkError("The task, provider or request has changed. Check its current state.", 409)
    now = timezone.now()
    if action == "dispatch":
        require_consent(data, run.agent)
        if run.agent.provider != Agent.Provider.MANUAL:
            if not _PROVIDER_SLOTS.acquire(blocking=False):
                raise work.WorkError(
                    "Two AI sends are already in progress. Your request is still pending. "
                    "Wait for one to finish, then try again.", 429,
                )
            # Keep the slot until I/O finishes, even if another member cancels the request.
            cleanup.callback(_PROVIDER_SLOTS.release)
        run.dispatched = now
        run.status = Status.WAITING if run.agent.provider == Agent.Provider.MANUAL else Status.SENDING
    elif action == "reply":
        run.reply = work.text_value(data.get("reply"), "a reply", agent_transport.REPLY_LIMIT)
        run.status, run.responded = Status.DRAFT, now
    elif action == "share":
        run.status, run.shared = Status.PROPOSED, now
        work.record(task, actor, f"shared AI proposal #{run.pk} from {run.agent.name}", work.task_stage(task))
    elif action == "decide":
        decision = data.get("decision")
        if decision not in (Status.USED, Status.DECLINED):
            raise work.WorkError("Choose whether you used the proposal.")
        run.note = work.text_value(data.get("note"), "what you checked and why", 1000)
        run.status, run.decided = decision, now
        work.record(task, actor, f"{decision} AI proposal #{run.pk} from {run.agent.name}", work.task_stage(task))
    elif action == "cancel":
        run.status, run.cancelled, run.cancelled_by = Status.CANCELLED, now, actor
    run.save()
    if run.status == Status.SENDING:
        return run


@transaction.atomic
def reserve(actor, ident, data, providers, cleanup):
    require_human(actor)
    if ident not in workspace():
        raise work.WorkError("This task is unavailable.", 404)
    action = data.get("action")
    if action not in FIELDS or set(data) - FIELDS[action] - {"action", "version", "csrfmiddlewaretoken"}:
        raise work.WorkError("Use only the fields for this action.")
    if any(len(values) != 1 or "\x00" in values[0] for _, values in data.lists()):
        raise work.WorkError("Each field must contain a single text value.")
    task = work.current(actor, ident, data.get("version"), allow_archived=action in ("cancel", "retire"))
    if action == "register":
        register(actor, data, providers)
    elif action in ("request", "retire"):
        manage_agent(actor, task, data, providers, action)
    else:
        return move(actor, task, data, providers, action, cleanup)


@sensitive_variables()
def act(actor, ident, data):
    providers = agent_transport.routes()
    with ExitStack() as cleanup:
        try:
            sending = reserve(actor, ident, data, providers, cleanup)
        except IntegrityError:
            raise work.WorkError("That AI name or pending request already exists.", 409) from None
        if not sending:
            return
        # Claim the one shot before I/O. No SQLite writer lock while a provider is responding.
        reply = agent_transport.complete(providers[sending.agent.provider], sending.prompt, sending.context)
    # Cancellation or retirement while in flight takes precedence over a late response.
    pending = AgentRun.objects.filter(pk=sending.pk, status=Status.SENDING)
    if reply is None:
        pending.update(status=Status.FAILED, failed=timezone.now())
    else:
        pending.update(status=Status.DRAFT, responded=timezone.now(), reply=reply)
