"""Member-facing read model. Both the browser and the API use the same work commands."""

from django.contrib.auth import get_user_model
from django.db import transaction

from . import agent_work, colab, work
from .models import Brick
from .workspace import build_id


PAGE = 50


def describe(task):
    return {
        "id": task.pk, "parent": task.parent_id, "title": task.title,
        "criteria": task.criteria, "state": task.state, "version": task.version,
        "assignee": task.assignee.username if task.assignee_id else None,
    }


def root_and_ids(actor):
    agent_work.require_human(actor)
    root = Brick.objects.filter(pk=build_id()).first()
    if not root:
        raise work.WorkError("Workspace unavailable.", 404)
    return root, work.scope_rows(root.pk)


@transaction.atomic
def page(actor, after):
    root, ids = root_and_ids(actor)
    rows = Brick.objects.filter(pk__in=ids, pk__gt=after, archived_at=None).exclude(
        pk=root.pk).select_related("assignee").order_by("pk")[:PAGE + 1]
    rows = list(rows)
    return {
        "workspace": {"id": root.pk, "title": root.title, "version": root.version},
        "tasks": [describe(task) for task in rows[:PAGE]], "more": len(rows) > PAGE,
    }


@transaction.atomic
def one(actor, ident):
    from .exchange import history
    root, ids = root_and_ids(actor)
    if ident not in ids or ident == root.pk:
        raise work.WorkError("Task unavailable.", 404)
    task = Brick.objects.select_related("assignee").filter(pk=ident, archived_at=None).first()
    if not task:
        raise work.WorkError("Task unavailable.", 404)
    results = task.findings.select_related("author", "reviewer").order_by("-pk")
    activity = task.activity.select_related("actor").order_by("-pk")
    return {
        **describe(task),
        "message_id": activity.filter(transition__kind="origin").values_list(
            "transition__messageId", flat=True).first(),
        "recent": [{
            "id": entry.pk, "actor": entry.actor.username,
            "at": entry.created.isoformat(), "text": entry.text,
            "message": (entry.transition or {}).get("message"),
        } for entry in activity[:PAGE]],
        "findings": [{
            "id": item.pk, "kind": item.kind, "summary": item.summary, "evidence": item.evidence,
            "author": item.author.username, "decision": item.decision,
            "reviewer": item.reviewer.username if item.reviewer_id else None,
            "note": item.note,
        } for item in results],
        "receipts": history(actor, ident),
    }


@transaction.atomic
def create(actor, version, title, criteria, message_id=None):
    root, _ = root_and_ids(actor)
    changed = work.split(actor, root.pk, version, [(title, criteria)], "open", [])
    if message_id:
        colab.link_task(actor, changed, message_id)
    return one(actor, changed.new_tasks[0].pk)


@transaction.atomic
def act(actor, ident, data):
    root, ids = root_and_ids(actor)
    if ident not in ids or ident == root.pk:
        raise work.WorkError("Task unavailable.", 404)
    action = data["action"]
    ref = actor, ident, data["version"]
    if action == "claim":
        work.claim(*ref)
    elif action == "release":
        work.release(*ref)
    elif action == "comment":
        work.comment(*ref, data["message"])
    elif action == "handoff":
        recipient = get_user_model().objects.filter(is_active=True, username=data["username"]).first()
        if not recipient or not agent_work.human(recipient):
            raise work.WorkError("Choose an active human contributor.", 400)
        work.handoff(*ref, recipient.pk)
    elif action == "submit":
        work.submit(*ref, {key: data[key] for key in ("kind", "summary", "evidence")})
    elif action == "review":
        work.review(*ref, data["decision"], data["note"])
    else:
        raise work.WorkError("Unknown task action.")
    return one(actor, ident)
