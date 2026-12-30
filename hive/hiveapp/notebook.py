"""Notebook HTTP surface. Access and note lifecycle are shared with the data API."""
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from . import work
from .memory import change_note, list_notes, workspace_ids


@login_required
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
@transaction.atomic
def notes(request):
    try:
        scope = workspace_ids()
        actor = request.user
        work.member(actor)
        data = request.POST if request.method == "POST" else request.GET
        if request.method == "POST" and data.get("action") != "list":
            if request.FILES or any(len(values) != 1 for _, values in data.lists()):
                raise work.WorkError("Send one plain-text note at a time.")
            return JsonResponse({"note": change_note(actor, data, scope)})
        return JsonResponse(list_notes(actor, data, scope))
    except work.WorkError as error:
        return JsonResponse({"error": str(error)}, status=error.status)


@login_required
@sensitive_post_parameters()
@require_POST
def recall(request):
    from .recall import retrieve
    try:
        work.member(request.user)
        query = work.text_value(request.POST.get("query"), "a few words to look up", 300)
        return JsonResponse(retrieve(request.user, query, request.POST.get("includePrivate") == "yes"))
    except work.WorkError as error:
        return JsonResponse({"error": str(error)}, status=error.status)
