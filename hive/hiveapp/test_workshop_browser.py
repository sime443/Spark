"""Browser entry points, scoped visibility and the form encoding used by Workshop."""
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from . import work
from .models import Brick, Workshop
from .test_release_journey import Inputs, browser
from .workspace import build_id


class WorkshopBrowserTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.maker = users.create_user("maker", password="for-test-only")
        self.staff = users.create_user("staff", password="for-test-only", is_staff=True)
        self.task = Brick.objects.create(
            parent_id=build_id(), creator=self.maker, assignee=self.maker, state=Brick.State.WORKING,
            title='A "quoted" <label>', criteria="Try both plans.",
        )
        self.page = reverse("brick", args=[self.task.pk])
        self.endpoint = reverse("workshop", args=[self.task.pk])
        self.control = f'data-task-workshop="{self.task.pk}"'
        self.client = browser()
        self.client.force_login(self.maker)
        self.token = Inputs(self.client.get("/")).values["csrfmiddlewaretoken"]

    def action(self, **fields):
        response = self.client.post(
            self.endpoint, urlencode(fields), content_type="application/x-www-form-urlencoded",
            HTTP_X_CSRFTOKEN=self.token,
        )
        self.assertEqual(response.status_code, 200, response.content[:200])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json()

    def test_selected_task_and_fallback_load_the_same_local_assets(self):
        task = self.client.get(self.page)
        self.assertContains(task, self.control, count=1)
        self.assertContains(task, 'data-task-title="A &quot;quoted&quot; &lt;label&gt;"')
        self.assertNotContains(task, self.task.title)
        self.assertNotContains(self.client.get(reverse("brick", args=[build_id()])), "data-task-workshop")
        for page in [task, self.client.get("/"), self.client.get(f"/?focus={self.task.pk}")]:
            for name in ("workshop.js", "workshop.css", "spark-tools.js"):
                self.assertContains(page, f'"/assets/{name}"', count=1)
            self.assertNotIn("unsafe-inline", page.headers["Content-Security-Policy"])
        for name, media in (("workshop.js", "text/javascript"), ("workshop.css", "text/css")):
            response = self.client.get("/assets/" + name)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Content-Type"], media)
            self.assertTrue(b"".join(response.streaming_content))
        self.assertEqual(self.client.get("/assets/workshop.py").status_code, 404)
        self.assertFalse(Workshop.objects.exists())

    def test_example_access_does_not_depend_on_an_assignment(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(self.page), self.control)
        self.assertEqual(self.client.get(self.endpoint).json()["actions"], ["example"])
        helper = get_user_model().objects.create_user("helper", password=None, last_name="AI")
        self.client.force_login(helper)
        self.assertNotContains(self.client.get(self.page), self.control)
        self.assertEqual(self.client.get(self.endpoint).status_code, 403)

    def test_only_owner_can_return_after_archive_or_split(self):
        visitor = browser()
        visitor.force_login(self.staff)
        for change in ("archive", "split"):
            self.task.refresh_from_db()
            data = self.action(
                action="start", version=self.task.version, question="A private question?",
                first="Check the sum", second="Test the plan", excerpt="Member-only excerpt",
            )
            if change == "archive":
                work.set_archived(self.maker, self.task.pk, self.task.version, removed=True)
            else:
                work.split(self.maker, self.task.pk, self.task.version, [("One", "A"), ("Two", "B")], "open", [])
            self.assertContains(self.client.get(self.page), self.control)
            self.assertNotContains(visitor.get(self.page), self.control)
            for page in [self.client.get(self.page), visitor.get(self.page), self.client.get("/")]:
                self.assertNotContains(page, "A private question?")
                self.assertNotContains(page, "Member-only excerpt")
            stale = self.client.get(self.endpoint).json()
            self.assertEqual(stale["session"]["status"], "stale")
            self.assertEqual(stale["actions"], ["cancel"])
            closed = self.action(action="cancel", version=stale["version"],
                                 session=data["session"]["id"], revision=data["session"]["revision"])
            self.assertIsNone(closed["session"])
            self.assertNotContains(self.client.get(self.page), self.control)
            if change == "archive":
                work.set_archived(self.maker, self.task.pk, stale["version"], removed=False)
