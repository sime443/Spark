"""Authenticated per-task API. Only shared proposals become workspace records."""
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods

from . import agent_transport, agent_work, work
from .agent_models import Agent, AgentRun
from .models import Brick


def summary(run, actor, providers):
    return {
        "id": run.pk, "task": run.task_id, "title": run.task.title,
        "agent": run.agent_id, "name": run.agent.name,
        "requester": run.requester.username, "sponsor": run.agent.sponsor.username,
        "status": run.status, "actions": agent_work.actions(run, actor, providers),
        "created": run.created.isoformat(),
    }


def detail(run, actor, providers):
    sponsor = actor.pk == run.agent.sponsor_id
    participant = actor.pk == run.requester_id or (sponsor and run.status != AgentRun.Status.CANCELLED)
    info = summary(run, actor, providers)
    export = "reply" in info["actions"]
    stamps = ("dispatched", "responded", "shared", "decided", "cancelled", "failed")
    return {
        **info,
        "provider": run.agent.provider, "label": run.agent.label, "version": run.version,
        "prompt": run.prompt if participant else "", "context": run.context if participant else "",
        "packet": agent_transport.packet(run.prompt, run.context) if export else "",
        "reply": run.reply if (sponsor and run.status == AgentRun.Status.DRAFT) or run.shared else "",
        "note": run.note,
        "cancelled_by": run.cancelled_by.username if run.cancelled_by else "",
        **{field: value.isoformat() if (value := getattr(run, field)) else None for field in stamps},
    }


def snapshot(actor, ident):
    agent_work.require_human(actor)
    if ident not in agent_work.workspace():
        raise work.WorkError("This task is unavailable.", 404)
    task = Brick.objects.get(pk=ident)
    providers = agent_transport.routes()
    members = Agent.objects.filter(retired=None).select_related("sponsor", "account").order_by("name", "pk")
    visible = agent_work.runs().filter(
        agent_work.participants(actor) | Q(status__in=agent_work.PUBLIC), task=task,
    ).order_by("-pk")
    return {
        "version": task.version,
        "archived": bool(task.archived_at),
        "can_request": not task.archived_at and task.state != Brick.State.GROUP,
        "providers": [{"id": route.id, "label": route.label} for route in providers.values()],
        "agents": [
            {"id": agent.pk, "name": agent.name, "sponsor": agent.sponsor.username,
             "mine": agent.sponsor_id == actor.pk, "provider": agent.provider, "label": agent.label,
             "available": agent_work.available(agent, providers)}
            for agent in members
        ],
        "runs": [detail(run, actor, providers) for run in visible],
    }


@login_required
@require_GET
def agent_overview(request):
    actor = request.user
    try:
        agent_work.require_human(actor)
    except work.WorkError as error:
        return JsonResponse({"error": str(error)}, status=error.status)
    providers = agent_transport.routes()
    visible = agent_work.runs().filter(
        agent_work.participants(actor), task_id__in=agent_work.workspace(),
        status__in=(*agent_work.PRIVATE, AgentRun.Status.PROPOSED),
    ).order_by("-pk")
    return JsonResponse({"inbox": [summary(run, actor, providers) for run in visible]})


@login_required
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def agents(request, ident):
    try:
        if request.method == "POST":
            if request.FILES:
                raise work.WorkError("Only plain text can be shared with an AI.")
            agent_work.act(request.user, ident, request.POST)
        return JsonResponse(snapshot(request.user, ident))
    except work.WorkError as error:
        return JsonResponse({"error": str(error)}, status=error.status)
