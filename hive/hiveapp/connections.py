"""Links describe work. Hearts never change a review or create work events."""
from django.db import transaction
from django.db.models import Count, Q

from . import work
from .models import Activity, Brick, Finding, SolutionLike, SolutionLink
from .workspace import build_id


def accepted(task_ids):
    return Finding.objects.filter(brick_id__in=task_ids, decision="accepted",
                                  brick__state="done", brick__archived_at=None)


def hearts(actor, task_ids=None):
    rows = accepted(task_ids if task_ids is not None else work.scope_rows(build_id())).annotate(
        total=Count("likes"), mine=Count("likes", filter=Q(likes__member=actor)))
    return {str(pk): [total, bool(mine)] for pk, total, mine in rows.values_list("pk", "total", "mine")}


def can_link(actor, task):
    return bool(actor and not task.archived_at and task.state != "group"
                and (actor.is_staff or actor.pk in (task.creator_id, task.assignee_id)))


def links(task_ids):
    rows = SolutionLink.objects.filter(result__in=accepted(task_ids), task_id__in=task_ids,
                                       task__archived_at=None).order_by("pk")
    return list(rows.values("id", "task_id", "result_id", "reason", "actor__username"))


@transaction.atomic
def update(actor, ident, data):
    work.member(actor)
    ids = work.scope_rows(build_id())
    result = accepted(ids).select_related("brick").filter(pk=work.positive_id(data.get("result"))).first()
    if not result or ident not in ids:
        raise work.WorkError("Choose an accepted solution in this workspace.", 404)
    source = result.brick
    action = data.get("action")
    if action in ("like", "unlike"):
        if source.pk != ident:
            raise work.WorkError("The solution belongs to another task.", 409)
        votes = SolutionLike.objects.filter(member=actor, result=result)
        if action == "like":
            SolutionLike.objects.get_or_create(member=actor, result=result)
        else:
            votes.delete()
        return {"hearts": hearts(actor, ids)}

    target = Brick.objects.select_for_update().get(pk=ident)
    if not can_link(actor, target):
        raise work.WorkError("Only the task creator, owner or workspace admin can edit its sources.", 403)
    if ident == source.pk or result.pk in (target.source_id, target.reuse_id):
        raise work.WorkError("This task already contains that result.", 409)
    if f"Based on task #{source.pk} · result #{result.pk}" in target.criteria.splitlines():
        raise work.WorkError("This source is already in the completion check.", 409)
    if action == "connect":
        if source.project != target.project and data.get("permission") != "yes":
            raise work.WorkError("Confirm permission before reusing work in a different project.", 403)
        reason = work.text_value(data.get("reason"), "how the solution helped", 180)
        _, changed = SolutionLink.objects.get_or_create(task=target, result=result,
                                                       defaults={"actor": actor, "reason": reason})
        if not changed:
            raise work.WorkError("This task is already linked.", 409)
        verb = "linked"
    elif action == "disconnect":
        link = SolutionLink.objects.filter(task=target, result=result, pk=work.positive_id(data.get("link"))).first()
        if not link:
            raise work.WorkError("That connection has changed.", 409)
        reason = link.reason
        link.delete()
        verb = "unlinked"
    else:
        raise work.WorkError("Unknown solution action.")
    for task, other in [(target, source), (source, target)]:
        stage = work.task_stage(task)
        Activity.objects.create(
            brick=task, actor=actor, text=f"{verb} solution #{result.pk} · task #{other.pk} · {reason}",
            transition={"kind": "connection", "target": other.pk, "result": result.pk,
                        "before": stage, "after": stage})
    return {"ok": True}
