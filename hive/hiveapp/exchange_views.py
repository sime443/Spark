"""Two deliberate steps for each hand-carried file. A preview never saves work."""
import json

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import exchange, work
from .agent_work import require_human
from .models import Brick, ExchangeReceipt, Finding
from .workspace import build_id


class _PreviewJSON:
    """Keep 64 KiB of UTF-8 below the 96 KiB form limit, even with non-ASCII text."""

    def dumps(self, data):
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    def loads(self, raw):
        return json.loads(raw)


def _scope(actor):
    try:
        require_human(actor)
    except work.WorkError as exc:
        raise PermissionDenied from exc
    root = build_id()
    if not root:
        raise Http404
    return work.scope_rows(root)


def _tasks(actor, scope):
    inbound = ExchangeReceipt.objects.filter(brick_id=OuterRef("pk"), direction="received", type="problem")
    return Brick.objects.filter(
        pk__in=scope, parent_id__isnull=False, archived_at__isnull=True, assignee=actor,
    ).annotate(inbound=Exists(inbound)).filter(
        Q(inbound=False, state=Brick.State.WORKING)
        | Q(inbound=True, state__in=[Brick.State.REVIEW, Brick.State.DONE])
    ).only("pk", "title", "state").order_by("-pk")


def _preview(request, info, task=None):
    # Keep the upload in the browser's signed form, never in the session or a draft table.
    # Export confirmation reconstructs the file from the current task and checks its digest.
    packet = info["packet"]
    ticket = signing.dumps({
        "actor": request.user.pk, "task": task.pk if task else None,
        "version": task.version if task else None, "digest": info["digest"],
        "credit": packet["credit"], "packet": None if task else packet,
    }, salt="spark.exchange.preview", serializer=_PreviewJSON)
    return render(request, "exchange_preview.html", {
        **info, "ticket": ticket, "task": task, "json": exchange.encode(packet).decode("utf-8"),
        "kind_label": dict(Finding.Kind.choices).get(packet.get("kind")),
    })


def _confirmed(request, ident=None):
    data = request.POST
    if (data.getlist("action") != ["import" if ident is None else "download"]
            or data.getlist("confirm") != ["yes"] or len(data.getlist("ticket")) != 1
            or set(data) - {"action", "confirm", "ticket", "csrfmiddlewaretoken"} or request.FILES):
        raise work.WorkError("Preview the packet and confirm it before continuing.")
    try:
        review = signing.loads(data["ticket"], salt="spark.exchange.preview", serializer=_PreviewJSON, max_age=1800)
    except signing.BadSignature:
        raise work.WorkError("This preview expired or changed. Preview the packet again.", 409)
    if (review["actor"], review["task"]) != (request.user.pk, ident):
        raise work.WorkError("Start a new preview from your own account for this task.", 403)
    return review


@login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def exchange_home(request):
    actor = request.user
    scope = _scope(actor)
    error = None
    try:
        if request.method == "POST":
            if request.POST.getlist("action") == ["preview"]:
                upload = request.FILES.get("packet")
                if not upload or upload.size > exchange.MAX_BYTES:
                    raise work.WorkError("Choose one Spark JSON file up to 64 KiB.")
                return _preview(request, exchange.preview(actor, upload.read(exchange.MAX_BYTES + 1)))
            review = _confirmed(request)
            task = exchange.receive(actor, exchange.encode(review["packet"]), review["digest"])
            return redirect(f"{reverse('board')}?focus={task.pk}")
    except work.WorkError as exc:
        error = exc
    recent = ExchangeReceipt.objects.filter(actor=actor, brick_id__in=scope).select_related(
        "brick"
    ).only("brick__title", "direction", "type", "created").order_by("-pk")[:6]
    return render(request, "exchange.html", {
        "tasks": _tasks(actor, scope), "recent": recent, "error": error,
    }, status=error.status if error else 200)


def _task_context(actor, task):
    receipts = exchange.history(actor, task.pk)
    for row in receipts:
        row["at"] = parse_datetime(row["created"])
    inbound = any(r["type"] == "problem" and r["direction"] == "received" for r in receipts)
    held = not task.archived_at and task.assignee_id == actor.pk
    current = None
    if inbound and held and task.state in (Brick.State.REVIEW, Brick.State.DONE):
        current = task.findings.order_by("-pk").first()
    proposal = current is not None and current.author_id == actor.pk
    problem = held and not inbound and task.state == Brick.State.WORKING
    prior = next((r for r in receipts if r["direction"] == "sent" and (
        problem and r["type"] == "problem" and r["version"] == task.version
        or proposal and r["finding_id"] == current.pk
    )), None)
    return {
        "task": task, "receipts": receipts, "inbound": inbound, "problem": problem,
        "proposal": proposal, "prior": prior,
    }


@login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def task_exchange(request, ident):
    actor = request.user
    if ident not in _scope(actor):
        raise Http404
    task = get_object_or_404(Brick, pk=ident, parent_id__isnull=False)
    error = None
    try:
        if request.method == "POST":
            if request.POST.getlist("action") == ["preview"] and not request.FILES:
                data = request.POST
                info = exchange.prepare(actor, ident, data.get("version"), data.get("credit"))
                return _preview(request, info, task)
            review = _confirmed(request, ident)
            packet = exchange.send(actor, ident, review["version"], review["credit"], review["digest"])
            return HttpResponse(exchange.encode(packet), content_type="application/json", headers={
                "Content-Disposition": f'attachment; filename="spark-{packet["type"]}-{packet["id"]}.json"',
                "X-Content-Type-Options": "nosniff",
            })
    except work.WorkError as exc:
        error = exc
        task.refresh_from_db()
    return render(request, "task_exchange.html", {
        **_task_context(actor, task), "error": error,
    }, status=error.status if error else 200)
