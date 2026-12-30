"""Authenticated commands for one hive. Each command commits as a single transaction."""
from collections import defaultdict
from uuid import UUID

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, F
from django.utils import timezone

from .models import Activity, Brick, Finding
from .planner import assign_members
from .workspace import build_id


class WorkError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def text_value(value, label, limit):
    value = str(value or "").strip()
    if not value or len(value) > limit:
        raise WorkError(f"Enter {label} in 1–{limit} characters.")
    return value


def member(actor):
    if not actor.is_authenticated or not actor.is_active:
        raise WorkError("Sign in as a member to change this workspace.", 403)


def current(actor, brick_id, version, *, allow_archived=False):
    member(actor)
    try:
        brick = Brick.objects.select_for_update().select_related("assignee").get(pk=brick_id)
    except Brick.DoesNotExist:
        raise WorkError("This task is unavailable.", 404)
    if str(brick.version) != str(version):
        raise WorkError("This task changed while you were working. Check the latest version before submitting again.", 409)
    if brick.archived_at and not allow_archived:
        raise WorkError("This task was removed. Restore it before making changes.", 409)
    return brick


def task_stage(brick):
    stage = {"state": brick.state, "owner": brick.assignee.username if brick.assignee_id else ""}
    if brick.archived_at:
        stage["archived"] = True
    return stage


def record(brick, actor, text, before=None, finding=None):
    transition = {"before": before, "after": task_stage(brick)}
    if finding:
        transition["finding"] = finding.pk
    Activity.objects.create(brick=brick, actor=actor, text=text, transition=transition)


@transaction.atomic
def comment(actor, brick_id, version, message):
    """Leave a task note without advancing the work or invalidating another draft."""
    brick = current(actor, brick_id, version)
    if brick.assignee_id != actor.pk or brick.state != "working":
        raise WorkError("Only the current contributor can post a work note.", 403)
    body = text_value(message, "a work note", 300)
    stage = task_stage(brick)
    return Activity.objects.create(
        brick=brick, actor=actor, text=f"wrote “{body}”",
        transition={"kind": "comment", "before": stage, "after": stage, "message": body},
    )


def change(brick, actor, text, *, finding=None, **values):
    before = task_stage(brick)
    for field, value in values.items():
        setattr(brick, field, value)
    brick.version += 1
    brick.save(update_fields=[*values, "version"])
    record(brick, actor, text, before, finding)


def scope_rows(root_id):
    """Return an entire branch without making a query per generation."""
    children = defaultdict(list)
    for ident, parent in Brick.objects.values_list("id", "parent_id"):
        children[parent].append(ident)
    pending, ids = [root_id], []
    while pending:
        ident = pending.pop()
        ids.append(ident)
        pending.extend(children[ident])
    return ids


def board_rows(root_id=None):
    """Preorder for display, postorder for accepted leaf counts of any depth."""
    children = defaultdict(list)
    for brick in Brick.objects.select_related("assignee", "source").order_by("pk"):
        children[brick.parent_id].append(brick)
    rows = []
    stack = [(item, 0) for item in reversed(children[None]) if root_id is None or item.pk == root_id]
    while stack:
        brick, depth = stack.pop()
        brick.depth = depth
        brick.indent = min(depth, 4)
        rows.append(brick)
        stack.extend((item, depth + 1) for item in reversed(children[brick.pk]))
    for brick in reversed(rows):
        if brick.archived_at:
            brick.total = brick.finished = 0
        elif brick.state == Brick.State.GROUP:
            brick.total = sum(child.total for child in children[brick.pk])
            brick.finished = sum(child.finished for child in children[brick.pk])
        else:
            brick.total = 1
            brick.finished = int(brick.state == Brick.State.DONE)
    return rows


def can_split(brick, actor):
    if brick.archived_at:
        return False
    return brick.state in (Brick.State.OPEN, Brick.State.GROUP) or (
        brick.state == Brick.State.WORKING and (brick.assignee_id == actor.pk or actor.is_staff)
    )


def selected_members(raw_ids):
    try:
        ids = {positive_id(value) for value in raw_ids}
    except (TypeError, ValueError):
        raise WorkError("Choose members of this workspace.")
    people = list(get_user_model().objects.filter(pk__in=ids, is_active=True).order_by("pk"))
    if not people or len(people) != len(ids):
        raise WorkError("Choose at least one active member to receive tasks.")
    return people


def allocation(people, count):
    by_id = {person.pk: person for person in people}
    loads = dict(Brick.objects.filter(
        archived_at__isnull=True, assignee_id__in=by_id, state__in=[Brick.State.WORKING, Brick.State.REVIEW]
    ).values("assignee_id").annotate(n=Count("pk")).values_list("assignee_id", "n"))
    return [by_id[ident] for ident in assign_members(by_id, loads, count)]


@transaction.atomic
def create_goal(actor, title, criteria, ticket):
    member(actor)
    try:
        key = UUID(str(ticket))
    except ValueError:
        raise WorkError("Refresh the board to open a new goal.")
    values = {"creator": actor, "title": text_value(title, "a task title", 160),
              "criteria": text_value(criteria, "a completion criterion", 2000)}
    brick, new = Brick.objects.get_or_create(creation_key=key, defaults=values)
    if new:
        record(brick, actor, "opened the goal")
    elif (brick.creator_id, brick.title, brick.criteria) != (actor.pk, values["title"], values["criteria"]):
        raise WorkError("This form has already opened a different goal. Refresh the board.", 409)
    return brick


def positive_id(value):
    if not str(value).isascii() or not str(value).isdigit() or len(str(value)) > 18:
        raise WorkError("Choose a valid reference.")
    return int(value)


@transaction.atomic
def discuss(actor, ident, version, message):
    task = current(actor, ident, version)
    if task.state == Brick.State.GROUP:
        raise WorkError("Choose a task to discuss.")
    note = text_value(message, "a question or reply", 300)
    stage = task_stage(task)
    return Activity.objects.create(brick=task, actor=actor, text=f"wrote “{note}”",
        transition={"kind":"comment", "before":stage, "after":stage, "message":note})


def record_alternative(origin, child, actor):
    """Keep replay and task history consistent for single and batch branches."""
    stage = task_stage(origin)
    Activity.objects.create(
        brick=origin, actor=actor, text=f"opened alternative #{child.pk}",
        transition={"kind": "link", "target": child.pk, "before": stage, "after": stage},
    )


@transaction.atomic
def split(actor, ident, version, pieces, mode, participants, *, branch=None, reuse=None, project="", permission=False):
    parent = current(actor, ident, version)
    if not can_split(parent, actor):
        raise WorkError("Only available tasks and work you own can be split.", 409)
    if len(pieces) > 24:
        raise WorkError("Add up to 24 smaller tasks at once.")
    pieces = [(text_value(t, "a title for every task", 160), text_value(c, "a completion criterion for every task", 2000))
              for t, c in pieces if t.strip() or c.strip()]
    minimum = 1 if parent.state == Brick.State.GROUP else 2
    if len(pieces) < minimum:
        raise WorkError(f"Enter at least {minimum} smaller task{'s' if minimum > 1 else ''}, each with its own completion criterion.")
    if mode not in ("open", "balance"):
        raise WorkError("Choose how to distribute the work.")
    # A branch is an independent sibling, never a split of the original.
    origin = solution = None
    project = " ".join((project or "").split())
    if branch or reuse or project:
        if ident != build_id() or len(pieces) != 1 or (branch and (reuse or project)):
            raise WorkError("Choose one task and one source.")
        allowed = scope_rows(ident)
        if branch:
            origin = Brick.objects.filter(pk__in=allowed, pk=positive_id(branch), archived_at=None,
                                          state__in=["open", "working", "review"]).first()
            if not origin:
                raise WorkError("Choose a current task that is still open for debate.", 409)
            project = origin.project
        else:
            project = text_value(project, "a destination project", 80)
            existing = Brick.objects.filter(pk__in=allowed, project__iexact=project).first()
            if project.casefold() == parent.title.casefold():
                raise WorkError("Use a new task for this project.")
            if existing:
                project = existing.project
            if reuse:
                solution = Finding.objects.select_related("brick").filter(pk=positive_id(reuse), brick_id__in=allowed,
                    decision=Finding.Decision.ACCEPTED, brick__state=Brick.State.DONE,
                    brick__archived_at=None).first()
                if not solution or not permission:
                    raise WorkError("Choose an accepted result and confirm permission to reuse it.", 403)
                if (solution.brick.project or "").casefold() == project.casefold():
                    raise WorkError("Choose another destination project.")
            elif not existing:
                raise WorkError("Start a project from a shared solution first.")
    else:
        project = parent.project
    people = selected_members(participants) if mode == "balance" else []
    change(parent, actor, f"added {len(pieces)} smaller tasks", state=Brick.State.GROUP, assignee=None)
    owners = allocation(people, len(pieces)) if people else [None] * len(pieces)
    parent.new_tasks = []
    for (title, criteria), owner in zip(pieces, owners, strict=True):
        child = Brick.objects.create(parent=parent, creator=actor, title=title, criteria=criteria, assignee=owner,
                                     branch_of=origin, reuse=solution, project=project,
                                     state=Brick.State.WORKING if owner else Brick.State.OPEN)
        parent.new_tasks.append(child)
        action = f"assigned this task to {owner.username}" if owner else "opened this task for a contributor"
        if origin:
            action += f" as an alternative to #{origin.pk}"
        elif solution:
            action += f" in {project} using result #{solution.pk}"
        record(child, actor, action[:320])
        if origin:
            record_alternative(origin, child, actor)
        elif solution:
            source = solution.brick
            stage = task_stage(source)
            Activity.objects.create(brick=source, actor=actor,
                text=f"linked result #{solution.pk} to {project} · #{child.pk}",
                transition={"kind":"link", "target":child.pk, "before":stage, "after":stage})
    return parent


@transaction.atomic
def distribute(actor, ident, version, participants):
    branch = current(actor, ident, version)
    people = selected_members(participants)
    available = list(Brick.objects.filter(pk__in=scope_rows(ident), archived_at__isnull=True, state=Brick.State.OPEN).order_by("pk"))
    if not available:
        raise WorkError("The available tasks have already been picked up.", 409)
    for leaf, owner in zip(available, allocation(people, len(available)), strict=True):
        change(leaf, actor, f"assigned this task to {owner.username}", assignee=owner, state=Brick.State.WORKING)
    if branch.state == Brick.State.GROUP:
        change(branch, actor, f"distributed {len(available)} open tasks")
    return branch


def can_handoff(brick, actor):
    if brick.archived_at or not brick.parent_id:
        return False
    return brick.state == Brick.State.OPEN or (
        brick.state == Brick.State.WORKING and (actor.is_staff or actor.pk == brick.assignee_id)
    )


@transaction.atomic
def handoff(actor, ident, version, recipient):
    brick = current(actor, ident, version)
    if not can_handoff(brick, actor):
        raise WorkError("Only the assignee or workspace owner can pass on work in progress.", 403)
    target, = selected_members([recipient])
    if brick.assignee_id == target.pk:
        raise WorkError("Choose a different contributor.")
    previous = brick.assignee.username if brick.assignee_id else None
    if previous:
        origin = f" from {previous}" if brick.assignee_id != actor.pk else ""
        text = f"handed the task{origin} to {target.username}"
    else:
        text = f"assigned this task to {target.username}"
    change(brick, actor, text, state=Brick.State.WORKING, assignee=target)


def can_manage(brick, actor):
    if not brick.parent_id or brick.state == Brick.State.GROUP:
        return False
    return (actor.is_staff or (brick.state == Brick.State.OPEN and brick.creator_id == actor.pk)
            or (brick.state == Brick.State.WORKING and brick.assignee_id == actor.pk))


@transaction.atomic
def set_archived(actor, ident, version, *, removed):
    brick = current(actor, ident, version, allow_archived=True)
    if not can_manage(brick, actor):
        raise WorkError("You cannot remove or restore this task.", 403)
    if bool(brick.archived_at) == removed:
        raise WorkError("The task is already in that view.", 409)
    change(brick, actor, "removed the task from the board" if removed else "restored the task to the board",
           archived_at=timezone.now() if removed else None)


@transaction.atomic
def claim(actor, ident, version):
    brick = current(actor, ident, version)
    if brick.state != Brick.State.OPEN:
        raise WorkError("Someone has already picked up or split this task.", 409)
    change(brick, actor, "picked up the task", assignee=actor, state=Brick.State.WORKING)


@transaction.atomic
def release(actor, ident, version):
    brick = current(actor, ident, version)
    if brick.assignee_id != actor.pk and not actor.is_staff:
        raise WorkError("Only the assignee or workspace owner can release this task.", 403)
    if brick.state != Brick.State.WORKING:
        raise WorkError("Only work in progress can be released.", 409)
    change(brick, actor, "returned the task to the open pool", assignee=None, state=Brick.State.OPEN)


@transaction.atomic
def submit(actor, ident, version, data):
    brick = current(actor, ident, version)
    if brick.assignee_id != actor.pk:
        raise WorkError("Only the assigned contributor can submit a result.", 403)
    if brick.state != Brick.State.WORKING:
        raise WorkError("This task is no longer awaiting a submission.", 409)
    kind = data.get("kind")
    if kind not in Finding.Kind.values:
        raise WorkError("Choose a result type.")
    title = (data.get("next_title") or "").strip()
    criteria = (data.get("next_criteria") or "").strip()
    if title or criteria:
        title = text_value(title, "a title for the follow-up", 160)
        criteria = text_value(criteria, "a completion criterion for the follow-up", 2000)
    result = Finding.objects.create(
        brick=brick, author=actor, kind=kind, summary=text_value(data.get("summary"), "a result", 4000),
        evidence=text_value(data.get("evidence"), "steps or a reference a reviewer can check", 4000),
        next_title=title, next_criteria=criteria,
    )
    change(brick, actor, "submitted a result for independent review", state=Brick.State.REVIEW, finding=result)
    if data.get("peer_mode"):
        from .peers import request_check

        request_check(actor, ident, brick.version, data["peer_mode"])
        brick.refresh_from_db(fields=["version"])
    return result


@transaction.atomic
def review(actor, ident, version, decision, note, *, open_followup=False):
    brick = current(actor, ident, version)
    if brick.state != Brick.State.REVIEW:
        raise WorkError("This submission has already been reviewed.", 409)
    result = brick.findings.select_related("peer_check", "exchange_receipt").get(decision=Finding.Decision.PENDING)
    receipt = getattr(result, "exchange_receipt", None)
    if (receipt and receipt.direction == "received") or hasattr(result, "workshop"):
        from .agent_work import require_human
        require_human(actor)
    if result.author_id == actor.pk:
        raise WorkError("Another member must check your result.", 403)
    if decision not in (Finding.Decision.ACCEPTED, Finding.Decision.CHANGES):
        raise WorkError("Choose a review decision.")
    check = getattr(result, "peer_check", None)
    if check and decision == Finding.Decision.ACCEPTED and not check.can_accept:
        raise WorkError("Wait for a supported reply or request changes before accepting.", 409)
    result.note = text_value(note, "what you checked", 2000)
    result.reviewer, result.reviewed, result.decision = actor, timezone.now(), decision
    result.save(update_fields=["note", "reviewer", "reviewed", "decision"])
    accepted = decision == Finding.Decision.ACCEPTED
    change(brick, actor, "accepted the result" if accepted else "requested changes",
           state=Brick.State.DONE if accepted else Brick.State.WORKING, finding=result)
    if accepted and result.next_title and (not check or open_followup):
        follow = Brick.objects.create(parent_id=brick.parent_id, source=result, creator=result.author, project=brick.project,
                                      title=result.next_title, criteria=result.next_criteria)
        if brick.parent_id:
            Brick.objects.filter(pk=brick.parent_id).update(version=F("version") + 1)
        record(follow, actor, f"opened the follow-up from task #{brick.pk}")
    return result
