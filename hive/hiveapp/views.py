import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse, FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from . import colab, connections, observer, peers, work
from .models import Activity, Attachment, Brick, Finding, ReadPosition, Workshop
from .attachments import attach
from .workspace import build_id
from .planner import checklist_pieces
from .progress import load_progress, revision as activity_revision, viewer_key


ASSETS = Path(__file__).with_name("assets")
ASSET_FILES = ("hive.css", "hive.js", "progress-room.js", "progress-model.js",
               "live-galaxy.js", "live-sky.js", "live-return.js", "live-galaxy.css",
               "planner.css", "planner.js", "observer.css", "observer.js",
               "spark-tools.js", "spark-tools.css", "spark-agents.js", "spark-agents.css",
               "spark-room.js", "spark-room.css", "exchange.css", "workshop.js", "workshop.css")


@require_GET
def asset(request, name):
    if name not in ASSET_FILES:
        raise Http404
    if not (ASSETS / name).is_file():
        raise Http404
    media = "text/css" if name.endswith(".css") else "text/javascript"
    response = FileResponse((ASSETS / name).open("rb"), content_type=media)
    response["Cache-Control"] = "no-cache"
    return response


@login_required
@require_GET
def updates(request):
    from django.db.models import Q
    from .models import Agent, AgentRun
    votes = {"hearts": connections.hearts(request.user)} if request.GET.get("votes") else {}
    signals = {}
    if request.GET.get("signals"):
        scope = work.scope_rows(build_id())
        room_read = ReadPosition.objects.filter(member=request.user).values_list("room_through", flat=True).first() or 0
        signals["roomUnread"] = colab.visible(scope).exclude(actor=request.user).filter(pk__gt=room_read).exists()
        signals["requests"] = AgentRun.objects.filter(
            Q(agent__sponsor=request.user, status__in=["requested", "waiting", "draft"]) |
            Q(requester=request.user, status="proposed"),
            task_id__in=scope, task__archived_at=None,
        ).count()
    return JsonResponse({**votes, **signals, "revision": activity_revision(),
                         "member": request.user.username, "viewerKey": viewer_key(request.user),
                         "members": list(get_user_model().objects.filter(is_active=True).order_by(
                             "username").values_list("username", flat=True)),
                         "agentNames": list(Agent.objects.filter(retired=None, sponsor__is_active=True).order_by(
                             "name", "pk").values_list("name", flat=True)),
                         "through": ReadPosition.objects.filter(member=request.user).values_list("through", flat=True).first() or 0})


@login_required
@require_GET
def progress_data(request):
    _, snapshot = load_progress(request.GET, request.user)
    return JsonResponse(snapshot)


@login_required
@require_GET
def board(request):
    rows, snapshot = load_progress(request.GET, request.user)
    return render(request, "board.html", {"rows": rows, "progress": snapshot, "revision": snapshot["revision"],
        "workspace_title": snapshot["goals"][0]["title"] if snapshot["goals"] else "Spark",
        "show_observer": request.user.is_staff and observer.enabled()})


def require_workspace_task(ident):
    goal = build_id()
    if not goal or ident not in work.scope_rows(goal):
        raise Http404


def detail_page(request, ident, error=None):
    revision = activity_revision()
    brick = get_object_or_404(Brick.objects.select_related("parent", "assignee", "source__brick", "source__author"), pk=ident)
    results = list(brick.findings.select_related(
        "author", "reviewer", "follow_up", "peer_check__requested_by", "exchange_receipt"
    ).order_by("-pk"))
    pending = results[0] if results and brick.state == Brick.State.REVIEW else None
    check = getattr(pending, "peer_check", None)
    preview = peers.preview(pending, check)
    submission = {}
    if request.POST.get("action") == "submit":
        submission = request.POST
    elif results and results[0].decision == Finding.Decision.CHANGES and results[0].author_id == request.user.pk:
        submission = results[0]
    members = get_user_model().objects.filter(is_active=True).order_by("pk")
    titles, criteria = request.POST.getlist("piece_title"), request.POST.getlist("piece_criteria")
    can_split = work.can_split(brick, request.user)
    checklist = checklist_pieces(brick.criteria) if can_split and brick.state != Brick.State.GROUP else []
    use_checklist = request.method == "GET" and request.GET.get("draft") == "checklist" and bool(checklist)
    pieces = checklist if use_checklist else list(zip(titles, criteria)) or [("", ""), ("", "")]
    # Keep a way back to one's own stale notes after a split or removal.
    show_workshop = brick.parent_id and (
        (not brick.archived_at and brick.state != Brick.State.GROUP)
        or Workshop.objects.filter(task=brick, owner=request.user, cancelled=None, finding=None).exists()
    )
    return render(request, "brick.html", {
        "brick": brick, "results": results, "members": members, "can_split": can_split,
        "show_workshop": show_workshop,
        "incoming_problem": brick.exchange_receipts.filter(type="problem", direction="received").first(),
        "pending": pending,
        "check": check,
        "peer_preview": preview,
        "peer_brief": peers.handoff(pending, request.user, check, preview),
        "peer_modes": peers.OPTIONS if settings.SPARK_OPERATOR_REVIEW else peers.OPTIONS[:1],
        "positions": peers.Position.choices,
        "checklist_count": len(checklist), "use_checklist": use_checklist,
        "can_manage": work.can_manage(brick, request.user),
        "can_handoff": work.can_handoff(brick, request.user),
        "can_release": not brick.archived_at and brick.state == Brick.State.WORKING and (brick.assignee_id == request.user.pk or request.user.is_staff),
        "can_submit": not brick.archived_at and brick.state == Brick.State.WORKING and brick.assignee_id == request.user.pk,
        "can_review": not brick.archived_at and brick.state == Brick.State.REVIEW and brick.assignee_id != request.user.pk,
        "children": brick.children.filter(archived_at__isnull=True).select_related("assignee").order_by("pk"), "kinds": Finding.Kind.choices,
        "images": brick.images.defer("png").select_related("author").order_by("pk"),
        "events": brick.activity.select_related("actor").order_by("-pk")[:16], "revision": revision,
        "values": request.POST, "submission": submission, "pieces": pieces, "selected_people": request.POST.getlist("participants"),
        "error": str(error) if error else "",
    }, status=error.status if error else 200)


@login_required
@require_GET
def brick(request, ident):
    require_workspace_task(ident)
    if request.headers.get("Sec-Fetch-Dest") == "document":
        return redirect(f"/?focus={ident}")
    return detail_page(request, ident)


@login_required
@require_GET
def image(request, ident, pk):
    require_workspace_task(ident)
    item = get_object_or_404(Attachment, pk=pk, brick_id=ident)
    mime = item.media_type or "image/png"
    ext = {"video/mp4": "mp4", "video/webm": "webm", "image/png": "png"}.get(mime)
    if not ext:
        raise Http404
    raw = bytes(item.png)
    length = len(raw)
    segment = request.headers.get("Range", "") if item.media_type else ""
    if segment:
        match = re.fullmatch(r"bytes=(\d{0,12})-(\d{0,12})", segment)
        start, end = match.groups() if match else ("", "")
        first = int(start) if start else max(0, length-int(end or 0))
        last = min(length-1, int(end)) if start and end else length-1
        if first > last:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{length}"})
        response = HttpResponse(raw[first:last+1], status=206, content_type=mime)
        response["Content-Range"] = f"bytes {first}-{last}/{length}"
    else:
        response = HttpResponse(raw, content_type=mime)
    response["Content-Length"] = str(len(response.content))
    response["Accept-Ranges"] = "bytes" if item.media_type else "none"
    response["Content-Disposition"] = f'inline; filename="task-{ident}-{pk}.{ext}"'
    response["Cross-Origin-Resource-Policy"] = "same-origin"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_POST
@transaction.atomic
def caught_up(request):
    try:
        through = work.positive_id(request.POST.get("through"))
    except work.WorkError:
        return JsonResponse({"error":"Invalid position."}, status=400)
    if not Activity.objects.filter(pk=through, brick_id__in=work.scope_rows(build_id())).exists():
        return JsonResponse({"error":"Unknown change."}, status=400)
    position, _ = ReadPosition.objects.select_for_update().get_or_create(member=request.user)
    if through > position.through:
        position.through = through
        position.save(update_fields=["through"])
    return JsonResponse({"through":position.through})


@login_required
@require_POST
def act(request, ident):
    require_workspace_task(ident)
    data, actor = request.POST, request.user
    version, action = data.get("version"), data.get("action")
    try:
        if (action in ("submit", "peer_start") and data.get("peer_mode") in peers.ROLES
                and not settings.SPARK_OPERATOR_REVIEW):
            raise work.WorkError("A local review operator has not been enabled. Choose a history check instead.", 403)
        if request.FILES and action not in ("split", "submit", "attach", "discuss"):
            raise work.WorkError("Choose a task or result for the image.")
        upload = request.FILES.get("image")
        if action in ("like", "unlike", "connect", "disconnect"):
            return JsonResponse(connections.update(actor, ident, data))
        if action == "split":
            titles, criteria = data.getlist("piece_title"), data.getlist("piece_criteria")
            if len(titles) != len(criteria):
                raise work.WorkError("Each smaller task needs a title and completion criterion.")
            with transaction.atomic():
                parent = work.split(actor, ident, version, list(zip(titles, criteria)), data.get("mode"),
                                    data.getlist("participants"), branch=data.get("branch"), reuse=data.get("reuse"),
                                    project=data.get("project"), permission=data.get("permission") == "yes")
                if data.get("colab_message"):
                    colab.link_task(actor, parent, data["colab_message"])
                if upload:
                    if len(parent.new_tasks) != 1:
                        raise work.WorkError("Attach media to one task at a time.")
                    attach(actor, parent.new_tasks[0], upload)
                if request.headers.get("X-Spark") == "workspace":
                    return JsonResponse({"created": parent.new_tasks[0].pk})
        elif action in ("discuss", "attach"):
            with transaction.atomic():
                task = work.current(actor, ident, version)
                if task.state == Brick.State.GROUP:
                    raise work.WorkError("Choose an individual task.")
                if action == "discuss":
                    work.discuss(actor, ident, version, data.get("message"))
                elif not upload:
                    raise work.WorkError("Choose an image or video first.")
                if upload:
                    attach(actor, task, upload)
        elif action == "distribute":
            work.distribute(actor, ident, version, data.getlist("participants"))
        elif action == "handoff":
            work.handoff(actor, ident, version, data.get("recipient"))
        elif action in ("archive", "restore"):
            work.set_archived(actor, ident, version, removed=action == "archive")
        elif action == "claim":
            work.claim(actor, ident, version)
        elif action == "release":
            work.release(actor, ident, version)
        elif action == "submit":
            with transaction.atomic():
                result = work.submit(actor, ident, version, data)
                if upload:
                    attach(actor, result.brick, upload, result)
        elif action in ("peer_start", "peer_ask"):
            mode = peers.Mode.MEMBER if action == "peer_ask" else data.get("peer_mode")
            peers.request_check(actor, ident, version, mode, data)
        elif action == "peer_answer":
            peers.post_answer(actor, ident, version, data.get("result"), data)
        elif action == "review":
            work.review(actor, ident, version, data.get("decision"), data.get("note"),
                        open_followup=data.get("open_followup") == "yes")
        else:
            raise work.WorkError("Choose a task action.")
    except work.WorkError as error:
        if action in ("like", "unlike", "connect", "disconnect"):
            return JsonResponse({"error": str(error)}, status=error.status)
        return detail_page(request, ident, error)
    return redirect("brick", ident=ident)
