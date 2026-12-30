"""Team conversation and task discussion share one chronological record."""
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import work
from .models import Activity, Brick, ReadPosition
from .workspace import build_id
from .memory import workspace_ids


PAGE = 40


def visible(scope):
    return Activity.objects.filter(
        brick_id__in=scope, brick__archived_at=None, transition__kind="comment",
    ).select_related("actor", "brick")


def describe(event, parents):
    reply = (event.transition or {}).get("replyTo")
    source = parents.get(reply)
    if source and source.brick_id != event.brick_id:
        source = None
    return dict(
        id=event.pk, author=event.actor.username, at=event.created.isoformat(),
        task=event.brick_id if event.brick.parent_id else None,
        title=event.brick.title if event.brick.parent_id else "",
        body=event.transition.get("message") or event.text,
        replyTo=source.pk if source else None,
        parent=dict(id=source.pk, author=source.actor.username,
                    body=source.transition.get("message") or source.text) if source else None,
    )


def link_task(actor, parent, message_id):
    """Keep local source attribution when a message becomes a workspace task."""
    root = build_id()
    if len(parent.new_tasks) != 1 or parent.pk != root:
        raise work.WorkError("Choose one visible Colab message for this task.", 409)
    source = visible(work.scope_rows(root)).filter(pk=work.positive_id(message_id)).first()
    if not source:
        raise work.WorkError("Choose one visible Colab message for this task.", 409)
    task = parent.new_tasks[0]
    stage = work.task_stage(task)
    Activity.objects.create(
        brick=task, actor=actor, text=f"turned {source.actor.username}’s Colab message into this task",
        transition={"kind": "origin", "messageId": source.pk, "before": stage, "after": stage})


def page(actor, scope, params):
    entries = visible(scope)
    if params.get("message"):
        entries = entries.filter(pk=work.positive_id(params["message"]))
    after = work.positive_id(params.get("after", "0"))
    if params.get("before"):
        if after:
            raise work.WorkError("Choose only one direction.")
        entries = entries.filter(pk__lt=work.positive_id(params["before"]))
    if after:
        entries = entries.filter(pk__gt=after)
    block = list(entries.order_by("pk" if after else "-pk")[:PAGE + 1])
    picked = block[:PAGE] if after else list(reversed(block[:PAGE]))
    ids = {e.transition.get("replyTo") for e in picked} - {None}
    parents = {e.pk: e for e in visible(scope).filter(pk__in=ids)}
    through = ReadPosition.objects.filter(member=actor).values_list("room_through", flat=True).first() or 0
    return dict(messages=[describe(e, parents) for e in picked], more=len(block) > PAGE, through=through)


@transaction.atomic
def send(actor, scope, data):
    try:
        ticket = UUID(data.get("ticket", ""))
    except ValueError:
        raise work.WorkError("Refresh before sending this message.")
    if "\x00" in data.get("message", ""):
        raise work.WorkError("Use plain text.")
    body = work.text_value(data.get("message"), "a message", 300)
    parent = None
    explicit = work.positive_id(data.get("task")) if data.get("task") else None
    if data.get("replyTo"):
        parent = visible(scope).filter(pk=work.positive_id(data["replyTo"])).first()
        if not parent or (explicit and explicit != parent.brick_id):
            raise work.WorkError("The original message is not available in this conversation.", 409)
    ident = parent.brick_id if parent else explicit or build_id()
    if ident not in scope:
        raise work.WorkError("Task unavailable.", 404)
    task = Brick.objects.filter(pk=ident, archived_at=None).first()
    # Splitting a task preserves its existing conversations. Fresh posts go to a child.
    if not task or (task.parent_id and task.state == Brick.State.GROUP and not parent):
        raise work.WorkError("Choose an available task or post to the team.", 409)
    stage = work.task_stage(task)
    transition = dict(kind="comment", before=stage, after=stage, message=body)
    if parent:
        transition["replyTo"] = parent.pk
    event, created = Activity.objects.get_or_create(
        client_ref=ticket,
        defaults=dict(brick=task, actor=actor, text=f"wrote “{body}”", transition=transition),
    )
    if not created and (event.actor_id != actor.pk or event.brick_id != ident
                        or event.transition.get("message") != body
                        or event.transition.get("replyTo") != transition.get("replyTo")):
        raise work.WorkError("This message changed. Send it as a new post.", 409)
    return {"message": describe(event, {parent.pk: parent} if parent else {})}


@transaction.atomic
def mark_read(actor, scope, data):
    ident = work.positive_id(data.get("through"))
    if not visible(scope).filter(pk=ident).exists():
        raise work.WorkError("Choose a visible message.", 404)
    position, _ = ReadPosition.objects.get_or_create(member=actor)
    if ident > position.room_through:
        position.room_through = ident
        position.save(update_fields=["room_through"])
    return {"through": position.room_through}


@login_required
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def room(request):
    try:
        actor = request.user
        work.member(actor)
        scope = workspace_ids()
        if request.method == "GET":
            return JsonResponse(page(actor, scope, request.GET))
        data = request.POST
        if request.FILES or any(len(values) != 1 for _, values in data.lists()):
            raise work.WorkError("Send one plain-text message at a time.")
        if data.get("action") == "read":
            return JsonResponse(mark_read(actor, scope, data))
        if data.get("action") == "send":
            return JsonResponse(send(actor, scope, data))
        raise work.WorkError("Unknown action.")
    except work.WorkError as error:
        return JsonResponse({"error": str(error)}, status=error.status)
