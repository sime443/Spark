"""Only the private workspace and its shared frontend assets remain."""
from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.views.decorators.http import require_safe

from .workspace import PROJECT_KEY, build_id  # Older adapters import these names here.

DIST = (settings.BASE_DIR.parent / "nectar" / "dist").resolve()
FILES = {"views/constellation.js": "text/javascript", "views/lineage.js": "text/javascript",
         "views/collaboration.js": "text/javascript", "views/workspace.js": "text/javascript", "views/hive-core.js": "text/javascript",
         "styles/workspace.css": "text/css"}


@require_safe
def legacy(request):
    return redirect("board")


@require_safe
def asset(request, name):
    path = (DIST / name).resolve()
    if name not in FILES or not path.is_relative_to(DIST) or not path.is_file():
        raise Http404
    response = FileResponse(path.open("rb"), content_type=FILES[name])
    response["Cache-Control"] = "no-cache"
    return response
