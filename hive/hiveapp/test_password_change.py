"""Password changes use the signed-in member, Django's validators and real session cookies."""
from datetime import timedelta
from secrets import token_urlsafe
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.sessions.models import Session
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .accounts import PASSWORD_CHECK_LIMIT, PASSWORD_CHECK_WINDOW
from .models import AccessWindow


User = get_user_model()


class PasswordChangeTests(TestCase):
    def setUp(self):
        self.path = reverse("password_change")
        self.before = token_urlsafe(27)
        self.after = token_urlsafe(27)
        self.owner = User.objects.create_user(username="host", password=self.before, is_staff=True)
        self.member = User.objects.create_user(username="contributor", password=self.before)

    def visit(self, user=None):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        if user:
            self.assertTrue(client.login(username=user.username, password=self.before))
        return client

    def change(self, client, **fields):
        form = {"old_password": self.before, "new_password1": self.after, "new_password2": self.after}
        form.update(fields)
        self.assertEqual(client.get(self.path).status_code, 200)
        return client.post(self.path, form, HTTP_X_CSRFTOKEN=client.cookies[settings.CSRF_COOKIE_NAME].value)

    def test_requires_authentication_and_csrf(self):
        anonymous = self.visit()
        self.assertRedirects(anonymous.get(self.path), "/login/?next=" + self.path, fetch_redirect_response=False)
        member = self.visit(self.member)
        self.assertEqual(member.get(self.path).status_code, 200)
        self.assertEqual(member.post(self.path, {
            "old_password": self.before, "new_password1": self.after, "new_password2": self.after,
        }).status_code, 403)
        self.assertFalse(AccessWindow.objects.exists())
        self.member.refresh_from_db()
        self.assertTrue(self.member.check_password(self.before))

    def test_owner_and_contributor_can_change_their_own_password(self):
        for user in (self.owner, self.member):
            with self.subTest(member=user.username):
                client = self.visit(user)
                self.assertContains(client.get("/team/"), f'href="{self.path}"')
                page = client.get(self.path)
                self.assertContains(page, 'autocomplete="current-password"', count=1)
                self.assertContains(page, 'autocomplete="new-password"', count=2)
                self.assertContains(page, 'for="id_old_password">Current password')
                self.assertContains(page, 'for="id_new_password2">Confirm new password')
                self.assertContains(page, "at least 12 characters")
                self.assertIn("no-store", page.headers["Cache-Control"])
                result = self.change(client)
                self.assertRedirects(result, "/team/", fetch_redirect_response=False)
                self.assertContains(client.get("/team/"), "Password changed.")
                self.assertNotContains(client.get("/team/"), "Password changed.")
                user.refresh_from_db()
                self.assertTrue(user.check_password(self.after))
                self.assertEqual(user.is_staff, user == self.owner)

    def test_passwordless_identity_cannot_enable_a_login_from_this_page(self):
        helper = User.objects.create_user(username="synthetic", password=None, last_name="AI")
        client = self.visit()
        client.force_login(helper)
        self.assertNotContains(client.get("/team/"), f'href="{self.path}"')
        self.assertEqual(client.get(self.path).status_code, 403)
        response = client.post(self.path, {
            "old_password": self.before, "new_password1": self.after, "new_password2": self.after,
        }, HTTP_X_CSRFTOKEN=client.cookies[settings.CSRF_COOKIE_NAME].value)
        self.assertEqual(response.status_code, 403)
        helper.refresh_from_db()
        self.assertFalse(helper.has_usable_password())

    def test_rotates_this_session_and_expires_other_logins_for_this_member_only(self):
        here = self.visit(self.member)
        elsewhere = self.visit(self.member)
        unrelated = self.visit(self.owner)
        old_key = here.session.session_key
        self.assertEqual(elsewhere.get("/team/").status_code, 200)
        here.get(self.path)
        csrf = here.cookies[settings.CSRF_COOKIE_NAME].value
        response = self.change(here, username=self.owner.username, member_id=self.owner.pk)
        self.assertEqual(response.status_code, 302)
        self.assertNotEqual(here.cookies[settings.CSRF_COOKIE_NAME].value, csrf)
        self.assertNotEqual(here.session.session_key, old_key)
        self.assertFalse(Session.objects.filter(session_key=old_key).exists())
        self.assertEqual(here.get("/team/").status_code, 200)
        self.assertRedirects(elsewhere.get("/team/"), "/login/?next=/team/", fetch_redirect_response=False)
        self.assertEqual(unrelated.get("/team/").status_code, 200)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(self.before))
        browser = self.visit()
        browser.get("/login/")
        for password, status in ((self.before, 200), (self.after, 302)):
            response = browser.post("/login/", {"username": self.member.username, "password": password},
                                    HTTP_X_CSRFTOKEN=browser.cookies[settings.CSRF_COOKIE_NAME].value)
            self.assertEqual(response.status_code, status)
            if password == self.before:
                self.assertTrue(response.context["form"].errors)
        self.assertEqual(browser.get("/team/").status_code, 200)

    def test_form_errors_do_not_echo_passwords_or_change_credentials(self):
        client = self.visit(self.owner)
        wrong = token_urlsafe(27)
        for data, field, code in (
            ({"old_password": wrong}, "old_password", "password_incorrect"),
            ({"new_password2": wrong}, "new_password2", "password_mismatch"),
            ({"new_password1": "a", "new_password2": "a"}, "new_password2", "password_too_short"),
        ):
            response = self.change(client, **data)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].has_error(field, code))
            self.assertContains(response, 'role="alert"')
            self.assertContains(response, 'aria-invalid="true"')
            for password in (wrong, self.before, self.after):
                self.assertNotContains(response, password)
        self.assertEqual(AccessWindow.objects.get().count, 1)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(self.before))
        self.assertEqual(self.change(client).status_code, 302)
        self.assertFalse(AccessWindow.objects.exists())

    def test_throttle_follows_member_between_sessions_and_expires(self):
        here, elsewhere = self.visit(self.member), self.visit(self.member)
        for _ in range(PASSWORD_CHECK_LIMIT):
            self.assertEqual(self.change(here, old_password=token_urlsafe(27)).status_code, 200)
        elsewhere.defaults["REMOTE_ADDR"] = "192.0.2.17"
        with patch.object(PasswordChangeForm, "is_valid", side_effect=AssertionError("throttled")):
            denied = self.change(elsewhere)
        self.assertContains(denied, "Too many attempts", status_code=429)
        self.assertEqual(int(denied["Retry-After"]), int(PASSWORD_CHECK_WINDOW.total_seconds()))
        self.assertEqual(self.change(self.visit(self.owner)).status_code, 302)
        self.assertEqual(self.change(here).status_code, 429)
        AccessWindow.objects.update(start=timezone.now() - PASSWORD_CHECK_WINDOW - timedelta(seconds=1))
        self.assertEqual(self.change(here).status_code, 302)

    def test_concurrent_change_cannot_be_overwritten_by_stale_form(self):
        client = self.visit(self.owner)
        save = PasswordChangeForm.save
        newer = token_urlsafe(27)

        def intervening_change(form, **kwargs):
            current = User.objects.get(pk=self.owner.pk)
            current.set_password(newer)
            current.save(update_fields=["password"])
            return save(form, **kwargs)

        with patch.object(PasswordChangeForm, "save", intervening_change):
            self.assertRedirects(self.change(client), "/login/", fetch_redirect_response=False)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(newer))
