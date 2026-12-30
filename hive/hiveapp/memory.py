"""Private-by-default notes, explicitly shared by their author, scoped before ranking."""
from django.db.models import F, Q
from django.utils import timezone

from . import work
from .models import Activity, Brick, NotebookEntry
from .workspace import build_id


def workspace_ids():
    root = build_id()
    if not root:
        raise work.WorkError("Workspace unavailable.", 404)
    return work.scope_rows(root)


def visible_notes(actor, scope):
    return NotebookEntry.objects.filter(
        Q(task_id__in=scope) | Q(task=None),
        Q(author=actor) | Q(shared__isnull=False),
    ).select_related("author", "task")


def describe(entry, actor):
    return dict(id=entry.pk, version=entry.version, author=entry.author.username,
                mine=entry.author_id == actor.pk, shared=bool(entry.shared), body=entry.body,
                task=entry.task_id, title=entry.task.title if entry.task else "",
                archived=bool(entry.task and entry.task.archived_at),
                created=entry.created.isoformat(), updated=entry.updated.isoformat(),
                replyTo=entry.reply_to_id)


def get_task(raw, scope):
    if not raw:
        return None
    ident = work.positive_id(raw)
    if ident not in scope:
        raise work.WorkError("Task unavailable.", 404)
    return Brick.objects.get(pk=ident)


def list_notes(actor, data, scope):
    entries = visible_notes(actor, scope)
    if task := get_task(data.get("task"), scope):
        entries = entries.filter(task=task)
    if data.get("note"):
        entries = entries.filter(pk=work.positive_id(data.get("note")))
    if data.get("replyTo"):
        entries = entries.filter(reply_to_id=work.positive_id(data.get("replyTo")))
    if data.get("filter") == "personal":
        entries = entries.filter(author=actor, shared=None)
    elif data.get("filter") == "shared":
        entries = entries.filter(shared__isnull=False)
    if query := data.get("query", "").strip():
        entries = entries.filter(body__icontains=work.text_value(query, "a search", 200))
    skip = min(work.positive_id(data.get("offset", "0")), 1000000)
    page = list(entries.order_by("-updated", "-pk")[skip:skip+31])
    return {"notes": [describe(e, actor) for e in page[:30]], "more": len(page) > 30}


def record_share(entry, actor, verb):
    # No note body in the immutable activity stream, even after sharing.
    task = entry.task or Brick.objects.get(pk=build_id())
    stage = work.task_stage(task)
    Activity.objects.create(
        brick=task, actor=actor, text=f"{verb} a notebook entry",
        transition={"kind": "notebook", "before": stage, "after": stage,
                    "note": entry.pk, "action": verb},
    )


def change_note(actor, data, scope):
    action = data.get("action")
    if action == "create":
        task = get_task(data.get("task"), scope)
        parent = None
        if data.get("replyTo"):
            parent = visible_notes(actor, scope).filter(
                pk=work.positive_id(data.get("replyTo")), shared__isnull=False).first()
            if not parent:
                raise work.WorkError("The original note is no longer shared.", 404)
            if task and parent.task_id != task.pk:
                raise work.WorkError("The original note belongs to a different conversation.", 409)
            task = parent.task
        if task and task.archived_at:
            raise work.WorkError("Restore this task to add a note.", 409)
        # Creation never publishes, even if an old browser tab still has a checkbox set.
        entry = NotebookEntry.objects.create(author=actor, body=work.text_value(
            data.get("body"), "a note", 4000), task=task, reply_to=parent)
        return describe(entry, actor)
    entry = visible_notes(actor, scope).filter(author=actor, pk=work.positive_id(data.get("id"))).first()
    if not entry:
        raise work.WorkError("Note unavailable.", 404)
    if str(entry.version) != data.get("version"):
        raise work.WorkError("This note changed. Reopen it before trying again.", 409)
    if action == "withdraw" and entry.shared:
        record_share(entry, actor, "withdrew")
        # A private copy has a new identity. No one can follow a historic link to it.
        restored = NotebookEntry.objects.create(
            author=actor, task=entry.task, body=entry.body, reply_to=entry.reply_to)
        # A previous sharing confirmation referred to this parent. Reconfirm after detaching.
        NotebookEntry.objects.filter(reply_to=entry).update(
            reply_to=None, version=F("version") + 1, updated=timezone.now())
        entry.delete()
        return describe(restored, actor)
    if entry.shared:
        raise work.WorkError("Withdraw the shared note before editing it.", 409)
    if action == "delete":
        entry.delete()
        return None
    if action == "edit":
        entry.body = work.text_value(data.get("body"), "a note", 4000)
    elif action == "share" and data.get("consent") == "yes":
        if entry.task and entry.task.archived_at:
            raise work.WorkError("Restore this task before sharing a note.", 409)
        entry.shared = timezone.now()
        record_share(entry, actor, "shared")
    else:
        raise work.WorkError("Choose an action and confirm any sharing.")
    entry.version += 1
    entry.save()
    return describe(entry, actor)
