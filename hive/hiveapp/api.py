"""Spark's versioned JSON interface. Session cookies and CSRF also apply to data clients."""
from functools import wraps
import json
from uuid import UUID

from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import RequestDataTooBig, TooManyFieldsSent
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token, rotate_token
from django.urls import path
from django.views.decorators.debug import sensitive_post_parameters

from . import accounts, agent_views, agent_work, colab, memory, recall, work, work_data, workshop_views

VERSION = "spark.v1"
FORM = "application/x-www-form-urlencoded"


def fail(message, status=400):
    return JsonResponse({"error": message}, status=status)


def endpoint(*methods, public=False, query=False):
    """Ordinary Django middleware enforces host, session, CSRF, size and cache policy."""
    def decorate(view):
        @sensitive_post_parameters()
        @wraps(view)
        def handle(request, **kwargs):
            if request.method not in methods:
                response = fail("Method not supported.", 405)
                response["Allow"] = ", ".join(methods)
                return response
            if request.GET and not (query and request.method == "GET"):
                return fail("Use the request body for data.")
            try:
                if not public:
                    if not request.user.is_authenticated:
                        return fail("Sign in first.", 401)
                    agent_work.require_human(request.user)
                result = view(request, **kwargs)
                return result if isinstance(result, JsonResponse) else JsonResponse(result)
            except work.WorkError as exc:
                return fail(str(exc), exc.status)
            except (RequestDataTooBig, TooManyFieldsSent):
                return fail("Request exceeds the size limit.", 413)
        return handle
    return decorate


def unique(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Repeated key")
    return record


def fields(data, required="", optional=""):
    """Permit only the fields of the requested operation. Reject ambiguous truth values."""
    expected, extra = set(required.split()), set(optional.split())
    if not expected <= data.keys() <= expected | extra:
        raise work.WorkError("Check the required and optional fields for this action.")
    for name, value in data.items():
        if name == "offset":
            if type(value) is not int or not 0 <= value <= 1000000:
                raise work.WorkError("Use an integer offset from 0 to 1000000.")
        elif name in {"version", "task", "id", "replyTo", "message_id", "before", "after", "through"}:
            if type(value) is not int or not 1 <= value < 10**18:
                raise work.WorkError(f"Use a positive integer for {name}.")
        elif name in {"consent", "private"}:
            if type(value) is not bool:
                raise work.WorkError(f"Use true or false for {name}.")
        elif not isinstance(value, str) or "\x00" in value or any(0xd800 <= ord(c) <= 0xdfff for c in value):
            raise work.WorkError("Use plain UTF-8 text.")
    if "consent" in expected and not data["consent"]:
        raise work.WorkError("Confirm permission before sharing or importing.", 403)


def payload(request):
    if request.content_type != "application/json":
        raise work.WorkError("Expected application/json.", 415)
    try:
        data = json.loads(request.body.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise work.WorkError("Send one UTF-8 JSON object with unique fields.") from None
    if not isinstance(data, dict):
        raise work.WorkError("Expected a JSON object.")
    return data


def command(request, actions, *, common="action"):
    data = payload(request)
    action = data.get("action")
    if not isinstance(action, str) or action not in actions:
        raise work.WorkError("Choose a supported action.")
    required, _, optional = actions[action].partition("?")
    fields(data, f"{common} {required}", optional)
    return data


@endpoint("GET", "POST", public=True)
def session(request):
    if request.method == "POST":
        if request.content_type != FORM:
            return fail("Use form encoding for a session.", 415)
        if any(len(values) != 1 for _, values in request.POST.lists()):
            return fail("Send each field once.")
        data = request.POST.dict()
        action = data.get("action")
        forms = {"setup": "workspace username password1 password2", "login": "username password",
                 "join": "username password1 password2 code", "logout": ""}
        if action not in forms:
            return fail("Choose a session action.")
        fields(data, "action " + forms[action])
        if action == "logout":
            logout(request)
            rotate_token(request)
        elif request.user.is_authenticated:
            return fail("Sign out before switching accounts.", 409)
        elif not accounts.attempt_allowed(request):
            response = fail("Too many attempts. Try again in ten minutes.", 429)
            response["Retry-After"] = "600"
            return response
        elif action == "login":
            form = AuthenticationForm(request, data=request.POST)
            if not form.is_valid():
                return fail("Sign-in failed.", 401)
            login(request, form.get_user())
        elif action == "setup":
            if not accounts.local_setup(request) or accounts.User.objects.exists():
                return fail("Local first setup is unavailable.", 403)
            form = accounts.FirstOwnerForm(request.POST)
            if not form.is_valid():
                return fail(" ".join(str(error) for errors in form.errors.values() for error in errors))
            if not accounts.create_owner(request, form):
                return fail("First setup is no longer available.", 409)
        elif not accounts.accept_invitation(request, UserCreationForm(request.POST)):
            return fail("Check the invitation, username and password.")
    return {
        "api": VERSION, "csrf": get_token(request),
        "member": request.user.username if request.user.is_authenticated else None,
        "setup": accounts.local_setup(request) and not accounts.User.objects.exists(),
    }


@endpoint("GET")
def index(request):
    return {
        "api": VERSION, "workspace": "one private membership group",
        "routes": ["session/", "team/", "messages/", "tasks/", "tasks/{id}/",
                   "tasks/{id}/agents/", "tasks/{id}/workshop/", "memory/", "exchange/"],
        "packet": "spark.exchange.v1", "task_page_size": work_data.PAGE,
    }


@endpoint("GET", "POST")
@transaction.atomic
def team(request):
    if not request.user.is_staff:
        return fail("Only the workspace owner manages access.", 403)
    if request.method == "GET":
        return {
            "members": list(accounts.managed_members().order_by("pk").values("id", "username", "is_active")),
            "invitations": list(accounts.unclaimed_invitations().values("id", "expires")),
        }
    data = command(request, {
        "invite": "ticket", "revoke": "id", "suspend": "id", "reactivate": "id",
    })
    if data["action"] == "invite":
        try:
            ticket = UUID(data["ticket"])
        except ValueError:
            return fail("Supply a new UUID for this invitation.")
        if ticket.version != 4:
            return fail("Use a random version 4 UUID.")
        code = accounts.issue_invitation(request.user, ticket)
        if not code:
            return fail("This ticket is no longer available.", 409)
        invite = accounts.unclaimed_invitations().get(digest=accounts.digest(code))
        return {"code": code, "id": invite.pk, "expires": invite.expires}
    if data["action"] == "revoke":
        if not accounts.unclaimed_invitations().filter(pk=data["id"]).update(revoked=True):
            return fail("This invitation is unavailable.", 404)
    elif not accounts.set_member_access(str(data["id"]), data["action"] == "reactivate"):
        return fail("Choose a contributor to manage.")
    return {"ok": True}


@endpoint("GET", "POST")
@transaction.atomic
def messages(request):
    scope = memory.workspace_ids()
    if request.method == "GET":
        return colab.page(request.user, scope, {})
    data = command(request, {
        "list": "? before after message_id", "send": "ticket message ? task replyTo", "read": "through",
    })
    if data["action"] == "send":
        return colab.send(request.user, scope, data)
    if data["action"] == "read":
        return colab.mark_read(request.user, scope, data)
    if "message_id" in data:
        if "before" in data or "after" in data:
            return fail("Use a message reference or a page cursor.")
        data["message"] = data.pop("message_id")
    return colab.page(request.user, scope, data)


@endpoint("GET", "POST", query=True)
def tasks(request):
    if request.method == "GET":
        if set(request.GET) - {"after"} or len(request.GET.getlist("after")) > 1:
            return fail("Supply at most one after parameter.")
        after = work.positive_id(request.GET.get("after", "0"))
        return work_data.page(request.user, after)
    data = payload(request)
    fields(data, "version title criteria", "message_id")
    return {"task": work_data.create(request.user, **data)}


@endpoint("GET", "POST")
def task(request, ident):
    if request.method == "GET":
        return {"task": work_data.one(request.user, ident)}
    data = command(request, {
        "claim": "", "release": "", "comment": "message", "handoff": "username",
        "submit": "kind summary evidence", "review": "decision note",
    }, common="action version")
    return {"task": work_data.act(request.user, ident, data)}


@endpoint("POST")
def memories(request):
    data = command(request, {
        "recall": "query ? private", "create": "body ? task replyTo",
        "share": "id version consent", "withdraw": "id version",
        "list": "? task query filter offset", "edit": "id version body", "delete": "id version",
    })
    if data["action"] == "recall":
        query = work.text_value(data["query"], "a few words to look up", 300)
        return recall.retrieve(request.user, query, data.get("private", False))
    with transaction.atomic():
        scope = memory.workspace_ids()
        if data["action"] == "list":
            if data.get("filter", "shared") not in {"shared", "personal"}:
                return fail("Choose shared or personal notes.")
            data.setdefault("filter", "shared")
            return memory.list_notes(request.user, data, scope)
        if "version" in data:
            data["version"] = str(data["version"])
        if "consent" in data:
            data["consent"] = "yes"
        return {"note": memory.change_note(request.user, data, scope)}


@endpoint("POST")
def packets(request):
    from . import exchange
    data = command(request, {
        "prepare": "task version credit", "send": "task version credit digest consent",
        "preview": "raw", "receive": "raw digest consent",
    })
    actor = request.user
    if data["action"] == "prepare":
        return exchange.prepare(actor, data["task"], data["version"], data["credit"])
    if data["action"] == "send":
        packet = exchange.send(actor, data["task"], data["version"], data["credit"], data["digest"])
        return {"packet": packet, "digest": data["digest"]}
    if data["action"] == "preview":
        return exchange.preview(actor, data["raw"])
    with transaction.atomic():
        local = exchange.receive(actor, data["raw"], data["digest"])
        return {"task": work_data.one(actor, local.pk)}


@endpoint("GET", "POST")
def agents(request, ident):
    if request.method == "POST" and request.content_type != FORM:
        return fail("Use form encoding for an AI action.", 415)
    return agent_views.agents(request, ident)


@endpoint("GET", "POST")
def workshop(request, ident):
    if request.method == "POST" and request.content_type != FORM:
        return fail("Use form encoding for a workshop action.", 415)
    return workshop_views.workshop(request, ident)


urlpatterns = [
    path("", index), path("session/", session), path("team/", team), path("messages/", messages),
    path("tasks/", tasks),
    path("tasks/<int:ident>/", task), path("tasks/<int:ident>/agents/", agents),
    path("tasks/<int:ident>/workshop/", workshop),
    path("memory/", memories), path("exchange/", packets),
]
