import hashlib
from uuid import UUID, uuid4
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model, login, logout, update_session_auth_hash
from django.contrib.sessions.models import Session
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, UserCreationForm
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http.request import split_domain_port
from django.middleware.csrf import rotate_token
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from .models import AccessWindow, Brick, Invitation
from .workspace import build_id


User = get_user_model()
CODE_LIFETIME = timedelta(days=2)
PASSWORD_CHECK_LIMIT = 5
PASSWORD_CHECK_WINDOW = timedelta(minutes=10)


class FirstOwnerForm(UserCreationForm):
    workspace = forms.CharField(label="Workspace name", max_length=70,
                                widget=forms.TextInput(attrs={"placeholder": "Choose a name for your group"}))
    field_order = ("workspace", "username", "password1", "password2")


def local_setup(request):
    return (not settings.PUBLIC_ORIGIN and request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")
            and split_domain_port(request.get_host().lower())[0] in ("localhost", "127.0.0.1", "[::1]"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@transaction.atomic
def attempt_allowed(request):
    now = timezone.now()
    limit_since = now - timedelta(minutes=10)
    AccessWindow.objects.filter(start__lte=limit_since).delete()
    address = request.META.get("REMOTE_ADDR", "")
    identity = request.POST.get("username", "")[:150].casefold()
    keys = [(digest("host/" + address), 90), (digest("login/" + address + "/" + identity), 12)]
    for key, limit in keys:
        row, _ = AccessWindow.objects.get_or_create(key=key, defaults={"start": now, "count": 0})
        if row.count >= limit:
            return False
        row.count += 1
        row.save(update_fields=["count"])
    return True


def limited(request):
    response = render(request, "problem.html", {"message": "Too many sign-in attempts. Try again in ten minutes."}, status=429)
    response["Retry-After"] = "600"
    return response


@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def sign_in(request):
    if request.user.is_authenticated:
        return redirect("board")
    if not User.objects.exists() and local_setup(request):
        return redirect("setup")
    if request.method == "POST" and not attempt_allowed(request):
        return limited(request)
    form = AuthenticationForm(request, data=request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        return redirect("board")
    return render(request, "account.html", {"form": form, "purpose": "login", "heading": "Sign in"})


def create_owner(request, form):
    """Caller validates FirstOwnerForm. Recheck the local-only gate under the write lock."""
    try:
        with transaction.atomic():
            if User.objects.exists() or not local_setup(request):
                return False
            root = Brick.objects.get(pk=build_id())
            root.title = form.cleaned_data["workspace"]
            root.save(update_fields=["title"])
            user = form.save(commit=False)
            user.is_staff = True
            user.save()
    except IntegrityError:
        return False
    login(request, user)
    return True


@sensitive_post_parameters("password1", "password2")
@require_http_methods(["GET", "POST"])
def register(request):
    """First run only. Existing installations have no public registration."""
    if request.user.is_authenticated:
        return redirect("board")
    if not local_setup(request) or User.objects.exists():
        return redirect("login")
    if request.method == "POST" and not attempt_allowed(request):
        return limited(request)
    form = FirstOwnerForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        return redirect("board" if create_owner(request, form) else "login")
    return render(request, "account.html", {"form": form, "purpose": "setup", "heading": "Create the first account"})


@login_required
@require_POST
def sign_out(request):
    logout(request)
    return redirect("login")


@transaction.atomic
def reserve_password_check(user):
    """Reserve before checking. Never hold the database writer lock during hashing."""
    now = timezone.now()
    window, _ = AccessWindow.objects.select_for_update().get_or_create(
        key=digest(f"password-change/{user.pk}"), defaults={"start": now, "count": 0}
    )
    if window.start + PASSWORD_CHECK_WINDOW <= now:
        window.start, window.count = now, 0
    if window.count >= PASSWORD_CHECK_LIMIT:
        return None
    window.count += 1
    window.save(update_fields=["start", "count"])
    return window


@sensitive_post_parameters()
@csrf_protect
@login_required
@require_http_methods(["GET", "POST"])
def change_password(request):
    user = request.user
    if not user.has_usable_password():
        return render(request, "problem.html", {"message": "This account cannot sign in with a password."}, status=403)
    page = {"purpose": "password", "heading": "Change password"}
    form = PasswordChangeForm(user, request.POST if request.method == "POST" else None)
    form.fields["old_password"].label = "Current password"
    form.fields["new_password2"].label = "Confirm new password"
    if request.method == "POST":
        window = reserve_password_check(user)
        if window is None:
            response = render(request, "account.html", {**page, "locked": True}, status=429)
            response["Retry-After"] = str(int(PASSWORD_CHECK_WINDOW.total_seconds()))
            return response
        checks = AccessWindow.objects.filter(key=window.key, start=window.start)
        if form.is_valid():
            previous = user.password
            changed = form.save(commit=False)
            with transaction.atomic():
                # Another session may have changed credentials or suspended this account.
                if not User.objects.select_for_update().filter(pk=user.pk, is_active=True, password=previous).exists():
                    logout(request)
                    return redirect("login")
                changed.save(update_fields=["password"])
                checks.delete()
            update_session_auth_hash(request, changed)
            rotate_token(request)
            request.session["password_changed"] = True
            return redirect("team")
        if not form.has_error("old_password"):
            # A typo in the confirmation or a weak new password isn't a failed identity check.
            checks.filter(count__gt=0).update(count=F("count") - 1)
    return render(request, "account.html", {**page, "form": form})


def accept_invitation(request, form):
    """Consume one invitation and sign in, or leave validation errors on the form."""
    code = request.POST.get("code", "").strip()
    available = Invitation.objects.filter(digest=digest(code), consumed=None, revoked=False,
                                          issuer__is_active=True, issuer__is_staff=True)
    invalid = "That invitation is invalid, expired or already used."
    if not available.filter(expires__gt=timezone.now()).exists():
        form.add_error(None, invalid)
    elif form.is_valid():
        name = form.cleaned_data["username"]
        if User.objects.filter(username__iexact=name).exists():
            form.add_error("username", "That name is already in use.")
        else:
            try:
                with transaction.atomic():
                    now = timezone.now()
                    if any(u.casefold() == name.casefold() for u in User.objects.values_list("username", flat=True)):
                        form.add_error("username", "That name is already in use.")
                    elif available.filter(expires__gt=now).update(consumed=now) != 1:
                        form.add_error(None, invalid)
                    else:
                        user = form.save(commit=False)
                        user.is_staff = user.is_superuser = False
                        user.save()
                        login(request, user)
                        return True
            except IntegrityError:
                form.add_error("username", "That name is already in use.")
    return False


@sensitive_post_parameters("password1", "password2", "code")
@require_http_methods(["GET", "POST"])
def join(request):
    if request.user.is_authenticated:
        return redirect("board")
    if request.method == "POST" and not attempt_allowed(request):
        return limited(request)
    form = UserCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and accept_invitation(request, form):
        return redirect("board")
    return render(request, "account.html", {"form": form, "purpose": "join", "heading": "Create account"})


def managed_members():
    return User.objects.filter(is_staff=False, is_superuser=False).exclude(password__startswith="!")


@transaction.atomic
def set_member_access(member_id, active):
    if not (member_id.isascii() and member_id.isdigit() and 1 <= len(member_id) <= 18):
        return False
    member = managed_members().filter(pk=int(member_id)).first()
    if member is None or not member.has_usable_password():
        return False
    if member.is_active == active:
        return True
    member.is_active = active
    member.save(update_fields=["is_active"])
    if not active:
        from .agent_work import cancel_for_member
        from .peers import cancel_for_member as cancel_peer_jobs
        cancel_for_member(member)
        cancel_peer_jobs(member)
    # A browser open before suspension must sign in again after restoration.
    # Keep unrelated members' sessions intact, including the owner's session.
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if session.get_decoded().get(SESSION_KEY) == str(member.pk):
            session.delete()
    return True


@transaction.atomic
def issue_invitation(issuer, ticket):
    """Same ticket gives one invitation, even if an operator retries a submission."""
    if not (issuer.is_active and issuer.is_staff):
        return ""
    code = salted_hmac("hive.invitation", f"{issuer.pk}/{ticket}", algorithm="sha256").hexdigest()
    invitation, _ = Invitation.objects.get_or_create(digest=digest(code), defaults={
        "issuer": issuer, "expires": timezone.now() + CODE_LIFETIME})
    if invitation.consumed or invitation.revoked or invitation.expires <= timezone.now():
        return ""
    return code


def unclaimed_invitations():
    return Invitation.objects.filter(revoked=False, consumed=None, expires__gt=timezone.now()).order_by("-id")


@login_required
@require_http_methods(["GET", "POST"])
def team(request):
    new_code = ""
    if request.method == "POST":
        if not request.user.is_staff:
            return render(request, "problem.html", {"message": "Only the workspace owner can manage invitations."}, status=403)
        if request.POST.get("action") in ("suspend", "reactivate"):
            if not set_member_access(request.POST.get("member_id", ""), request.POST["action"] == "reactivate"):
                return render(request, "problem.html", {"message": "Choose a contributor to manage."}, status=400)
            return redirect("team")
        if request.POST.get("action") == "invite":
            try:
                ticket = UUID(request.POST.get("ticket", ""))
            except ValueError:
                return render(request, "problem.html", {"message": "Reopen invitations and try again."}, status=400)
            new_code = issue_invitation(request.user, ticket)
            if not new_code:
                return redirect("team")
        elif request.POST.get("action") == "revoke" and request.POST.get("invite_id", "").isascii() and request.POST.get("invite_id", "").isdigit():
            Invitation.objects.filter(pk=int(request.POST["invite_id"][:18]), consumed=None).update(revoked=True)
            return redirect("team")
        else:
            return render(request, "problem.html", {"message": "Choose an invitation to manage."}, status=400)
    active_codes = unclaimed_invitations() if request.user.is_staff else []
    return render(request, "team.html", {"members": User.objects.filter(is_active=True).order_by("username"),
                  "password_changed": request.session.pop("password_changed", False) if request.method == "GET" else False,
                  "suspended": managed_members().filter(is_active=False).order_by("username") if request.user.is_staff else [],
                  "invitations": active_codes, "ticket": uuid4(), "new_code": new_code,
                  "local_only": not settings.PUBLIC_ORIGIN, "join_url": request.build_absolute_uri("/join/")})
