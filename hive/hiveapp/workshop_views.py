"""Private, member-scoped browser endpoint for a single task."""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import work, workshop as commands


@login_required
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def workshop(request, ident):
    try:
        if request.method == "POST":
            if request.FILES:
                raise work.WorkError("A workshop accepts only plain text.")
            commands.act(request.user, ident, request.POST)
        return JsonResponse(commands.snapshot(request.user, ident))
    except work.WorkError as error:
        return JsonResponse({"error": str(error)}, status=error.status)
