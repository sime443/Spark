"""Exercise fresh installs without sample projects, identities or invitations."""
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings

from .models import Brick, Invitation
from .nectar import build_id

User = get_user_model()


@override_settings(ALLOWED_HOSTS=["testserver", "localhost"])
class WorkshopAccess(TestCase):
    def setUp(self):
        self.password = uuid4().hex + "^J"
        self.owner = Client(HTTP_HOST="localhost")
        self.member = Client()
        self.assertEqual(self.owner.get("/login/").url, "/setup/")
        self.assertEqual(self.owner.post("/setup/", {
            "workspace": "Glass workshop", **self.registration("manager"),
        }).url, "/")

    def registration(self, name):
        return {"username": name, "password1": self.password, "password2": self.password}

    def invite(self):
        result = self.owner.post("/team/", {"action": "invite", "ticket": str(uuid4())})
        self.assertEqual(result.status_code, 200)
        code = result.context["new_code"]
        self.assertTrue(code)
        self.assertNotContains(self.owner.get("/team/"), code)
        return code

    def join(self):
        code = self.invite()
        self.assertEqual(self.member.post("/join/", {**self.registration("member"), "code": code}).url, "/")
        self.assertFalse(User.objects.get(username="member").is_staff)
        return code

    def test_owner_gets_a_blank_named_workspace(self):
        self.assertTrue(User.objects.get().is_staff)
        self.assertEqual(Brick.objects.get(pk=build_id()).title, "Glass workshop")
        self.assertEqual(Brick.objects.count(), 1)
        self.assertContains(self.owner.get("/"), "Glass workshop")
        visitor = Client(HTTP_HOST="localhost")
        self.assertEqual(visitor.post("/setup/", {**self.registration("manager2"), "workspace": "X"}).url, "/login/")
        self.assertEqual(User.objects.count(), 1)

    def test_setup_denies_an_off_host_request(self):
        User.objects.all().delete()
        form = {**self.registration("outside"), "workspace": "External"}
        browser = Client(HTTP_HOST="localhost", REMOTE_ADDR="192.0.2.10")
        self.assertEqual(browser.post("/setup/", form).url, "/login/")
        with self.settings(PUBLIC_ORIGIN="https://work.example.test"):
            self.assertEqual(Client(HTTP_HOST="localhost").post("/setup/", form).status_code, 400)
        self.assertFalse(User.objects.exists())

    def test_codes_once_and_revocation(self):
        code = self.join()
        visitor = Client()
        self.assertContains(visitor.post("/join/", {**self.registration("third"), "code": code}), "invalid")
        second = self.invite()
        self.assertEqual(self.owner.post("/team/", {"action": "revoke", "invite_id": Invitation.objects.latest("id").pk}).url, "/team/")
        self.assertContains(visitor.post("/join/", {**self.registration("third"), "code": second}), "invalid")
        self.assertEqual(self.member.post("/team/", {"action": "invite", "ticket": str(uuid4())}).status_code, 403)
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Invitation.objects.count(), 2)

    def test_reactivation_never_restores_old_sessions(self):
        self.join()
        second = Client()
        self.assertTrue(second.login(username="member", password=self.password))
        pk = User.objects.get(username="member").pk
        owner_id = User.objects.get(username="manager").pk
        for invalid in [owner_id, "wrong", "123" * 10]:
            self.assertEqual(self.owner.post("/team/", {"action": "suspend", "member_id": invalid}).status_code, 400)
        self.assertEqual(self.member.post("/team/", {"action": "suspend", "member_id": owner_id}).status_code, 403)
        self.assertEqual(self.owner.post("/team/", {"action": "suspend", "member_id": pk}).url, "/team/")
        self.assertEqual(self.member.get("/agents/").status_code, 302)
        self.assertFalse(Client().login(username="member", password=self.password))
        self.assertContains(self.owner.get("/team/"), "Restore access")
        self.assertEqual(self.owner.post("/team/", {"action": "reactivate", "member_id": pk}).url, "/team/")
        self.assertEqual(second.get("/").status_code, 302)
        self.assertTrue(second.login(username="member", password=self.password))
        self.assertEqual(self.owner.get("/").status_code, 200)
        self.assertEqual(second.get("/").status_code, 200)
