"""Members use the HTML forms and downloaded files. No running server is required."""
import hashlib
import json
import time
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from . import exchange, work
from .models import Activity, Attachment, Brick, ExchangeReceipt, Finding, NotebookEntry
from .test_release_journey import Inputs, browser
from .workspace import build_id


HOME = "/exchange/"


def task_page(task):
    return f"/tasks/{task.pk}/"


def packets(task):
    return task_page(task) + "exchange/"


def external_problem():
    return {
        "format": exchange.FORMAT, "id": str(uuid4()), "type": "problem", "credit": "River <west>",
        "title": "Are the markers visible at dusk?", "criteria": "Read both signs.\nRecord the distance.",
    }


def answer(download):
    return {
        "format": exchange.FORMAT, "id": str(uuid4()), "type": "proposal", "credit": "Badger",
        "problem_id": download.json()["id"], "problem_digest": hashlib.sha256(download.content).hexdigest(),
        "kind": "counterexample", "summary": "Only the north sign was visible.",
        "evidence": "Try <script>oops()</script> or https://example.invalid/evidence",
    }


class ExchangeUI(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user("maker-local", password=uuid4().hex)
        self.checker = users.create_user("checker-local", password=uuid4().hex, is_staff=True)
        self.a, self.b = browser(), browser()
        self.a.force_login(self.owner)
        self.b.force_login(self.checker)
        self.task = Brick.objects.create(
            parent_id=build_id(), creator=self.owner, title="Night trail", criteria="Verify the sign spacing.",
            project="Private location",
        )
        work.claim(self.owner, self.task.pk, self.task.version)
        self.task.refresh_from_db()

    def post(self, client, path, data, *, page=None):
        page = page or client.get(path)
        token = Inputs(page).values["csrfmiddlewaretoken"]
        response = client.post(path, data, HTTP_X_CSRFTOKEN=token)
        self.assertIn("no-store", response.headers["Cache-Control"])
        return response

    def preview_export(self, client, task, credit="Firefly"):
        page = client.get(packets(task))
        version = Inputs(page).values["version"]
        return self.post(client, packets(task), dict(action="preview", version=version, credit=credit), page=page)

    def preview_import(self, client, packet):
        raw = packet if isinstance(packet, bytes) else exchange.encode(packet)
        upload = SimpleUploadedFile("packet.json", raw, content_type="application/json")
        return self.post(client, HOME, dict(action="preview", packet=upload))

    def confirm(self, client, page, task=None, **changes):
        values = Inputs(page).values
        fields = dict(action="download" if task else "import", ticket=values["ticket"], confirm="yes")
        fields.update(changes)
        path = packets(task) if task else HOME
        token = Inputs(client.get(path)).values["csrfmiddlewaretoken"]
        return client.post(path, urlencode(fields, doseq=True), content_type="application/x-www-form-urlencoded",
                           HTTP_X_CSRFTOKEN=token)

    def act(self, client, task, action, **data):
        page = client.get(task_page(task))
        fields = dict(action=action, version=Inputs(page).values["version"], **data)
        return self.post(client, task_page(task) + "act/", fields, page=page)

    def counts(self):
        return tuple(model.objects.count() for model in (Brick, Activity, Finding, ExchangeReceipt))

    def test_links_scope_login_csrf_and_human_accounts(self):
        self.assertContains(self.a.get("/"), 'href="/exchange/"')
        self.assertContains(self.a.get(task_page(self.task)), f'href="{packets(self.task)}"')
        self.assertContains(self.a.get(HOME), self.task.title)
        self.assertNotContains(self.b.get(HOME), self.task.title)
        self.assertNotContains(self.a.get(task_page(Brick.objects.get(pk=build_id()))), "data-task-exchange")
        hidden = work.create_goal(self.owner, "Outside this workshop", "A different goal", uuid4())
        self.assertEqual(self.a.get(packets(hidden)).status_code, 404)
        self.assertEqual(self.a.get(f"/tasks/{build_id()}/exchange/").status_code, 404)
        helper = browser()
        helper.force_login(get_user_model().objects.create_user("no-login"))
        for path in (HOME, packets(self.task)):
            self.assertEqual(browser().get(path).status_code, 302)
            self.assertEqual(helper.get(path).status_code, 403)
            self.assertEqual(self.a.post(path, {"action": "preview"}).status_code, 403)
            self.assertEqual(self.a.get(path, {"action": "download", "confirm": "yes"}).status_code, 200)
        self.assertFalse(ExchangeReceipt.objects.exists())
        self.assertNotContains(self.b.get(packets(self.task)), 'name="credit"')
        denied = self.post(self.b, packets(self.task), dict(action="preview", version=self.task.version, credit="Me"))
        self.assertEqual(denied.status_code, 403)
        asset = self.a.get("/assets/exchange.css")
        self.assertEqual(asset.status_code, 200)
        self.assertTrue(b"".join(asset.streaming_content))

    def test_alias_preview_minimal_download_and_recovery(self):
        work.discuss(self.checker, self.task.pk, self.task.version, "A discussion to keep local")
        NotebookEntry.objects.create(author=self.owner, task=self.task, body="Unrelated note")
        Attachment.objects.create(author=self.owner, brick=self.task, png=b"private-photo")
        before = self.counts()
        self.assertContains(self.a.get(packets(self.task)), 'name="credit"')
        self.assertEqual(self.preview_export(self.a, self.task, "").status_code, 400)
        page = self.preview_export(self.a, self.task)
        for text in (self.task.title, self.task.criteria, "Firefly", "name=\"confirm\"", "Download problem"):
            self.assertContains(page, text)
        for text in (self.task.project, "A discussion to keep local", "Unrelated note", "private-photo"):
            self.assertNotContains(page, text)
        for changes in ({"confirm": "no"}, {"credit": "different"}, {"confirm": ["yes", "yes"]}):
            self.assertEqual(self.confirm(self.a, page, self.task, **changes).status_code, 400)
        self.assertEqual(self.confirm(self.b, page, self.task).status_code, 403)
        self.assertEqual(self.confirm(self.a, page).status_code, 403)
        self.assertEqual(self.counts(), before)
        result = self.confirm(self.a, page, self.task)
        self.assertEqual(result.status_code, 200)
        self.assertIn("no-store", result.headers["Cache-Control"])
        self.assertEqual(result.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(result.headers["Content-Type"], "application/json")
        data = result.json()
        self.assertEqual(data, dict(format=exchange.FORMAT, id=data["id"], type="problem",
                                    title=self.task.title, criteria=self.task.criteria, credit="Firefly"))
        self.assertEqual(result.headers["Content-Disposition"], f'attachment; filename="spark-problem-{data["id"]}.json"')
        self.assertEqual(result.content, page.context["json"].encode("utf-8"))
        self.assertEqual(self.confirm(self.a, page, self.task).content, result.content)
        self.assertEqual(ExchangeReceipt.objects.count(), 1)
        receipt = self.a.get(packets(self.task))
        for text in ("Exported problem", data["id"], hashlib.sha256(result.content).hexdigest(), "readonly"):
            self.assertContains(receipt, text)
        self.assertContains(self.a.get(HOME), f'href="{packets(self.task)}#receipts"')
        self.assertNotContains(self.b.get(HOME), "Your recent receipts")
        self.assertEqual(self.preview_import(self.a, result.content).status_code, 409)

    def test_open_claim_submit_and_return_while_pending(self):
        problem = external_problem()
        before = self.counts()
        page = self.preview_import(self.a, problem)
        self.assertContains(page, "Unverified sender")
        self.assertContains(page, "River &lt;west&gt;")
        self.assertContains(page, "Import open task")
        self.assertEqual(before, self.counts())
        result = self.confirm(self.a, page)
        task = Brick.objects.get(title=problem["title"])
        self.assertRedirects(result, f"/?focus={task.pk}")
        self.assertEqual((task.state, task.assignee), ("open", None))
        self.assertContains(self.b.get(task_page(task)), "River &lt;west&gt;")
        self.assertNotContains(self.b.get(packets(task)), 'name="credit"')
        self.assertContains(self.b.get(packets(task)), "Imported problem")
        self.assertEqual(self.confirm(self.a, page).status_code, 409)
        self.assertEqual(self.act(self.b, task, "claim").status_code, 302)
        self.assertNotContains(self.b.get(HOME), task.title)
        self.assertNotContains(self.b.get(packets(task)), 'name="credit"')
        self.assertEqual(self.act(self.b, task, "submit", kind="observation", summary="Visible at dusk",
                                  evidence="Compare at 20 m", next_title="Local follow-up",
                                  next_criteria="Only for this team").status_code, 302)
        self.assertContains(self.b.get(HOME), task.title)
        self.assertNotContains(self.a.get(packets(task)), 'name="credit"')
        page = self.preview_export(self.b, task, "Sunset")
        self.assertContains(page, "Download proposal")
        self.assertContains(page, "Compare at 20 m")
        self.assertNotContains(page, "Local follow-up")
        data = self.confirm(self.b, page, task).json()
        self.assertEqual(data, dict(format=exchange.FORMAT, type="proposal", id=data["id"], credit="Sunset",
                                    problem_id=problem["id"], kind="observation", summary="Visible at dusk",
                                    evidence="Compare at 20 m",
                                    problem_digest=hashlib.sha256(exchange.encode(problem)).hexdigest()))
        self.assertEqual(task.findings.get().decision, "pending")
        self.assertContains(self.a.get(packets(task)), "Exported proposal")
        self.assertIsNone(self.a.get("/progress/data/").json()["findings"][0]["outsideCredit"])

    def test_proposal_goes_to_matching_task_for_independent_review(self):
        download = self.confirm(self.a, self.preview_export(self.a, self.task), self.task)
        remote = dict(answer(download), credit="Badger </script><b>Guest</b>")
        before = self.counts()
        self.assertEqual(self.preview_import(self.b, remote).status_code, 403)
        page = self.preview_import(self.a, remote)
        for text in ("Import for review", "pending submission", self.task.title, "Badger", "&lt;script&gt;"):
            self.assertContains(page, text)
        self.assertNotContains(page, "<script>oops()")
        self.assertEqual(self.counts(), before)
        self.assertRedirects(self.confirm(self.a, page), f"/?focus={self.task.pk}")
        self.task.refresh_from_db()
        finding = self.task.findings.get()
        self.assertEqual((self.task.state, finding.author, finding.decision), ("review", self.owner, "pending"))
        self.assertEqual(self.confirm(self.a, page).status_code, 409)
        self.assertNotContains(self.a.get(task_page(self.task)), "Accept result")
        review = self.b.get(task_page(self.task))
        for text in ("Accept result", "Unverified sender", "Badger", "Imported by maker-local", "&lt;script&gt;"):
            self.assertContains(review, text)
        self.assertNotContains(review, 'href="https://example.invalid')
        self.assertContains(review, "Badger &lt;/script&gt;&lt;b&gt;Guest&lt;/b&gt;")
        self.assertLess(review.content.index(b"Unverified sender"), review.content.index(remote["summary"].encode()))
        self.assertContains(self.b.get(packets(self.task)), "Imported proposal")
        self.assertEqual(self.act(self.a, self.task, "review", decision="accepted", note="My own check").status_code, 403)
        self.assertEqual(self.act(self.b, self.task, "review", decision="accepted", note="Checked at dusk").status_code, 302)
        finding.refresh_from_db()
        self.assertEqual((finding.decision, finding.reviewer), ("accepted", self.checker))
        accepted = self.b.get("/progress/data/").json()["findings"][0]
        self.assertEqual((accepted["outsideCredit"], accepted["author"]), (remote["credit"], self.owner.username))
        self.assertNotContains(self.b.get("/?view=solutions"), remote["credit"])
        self.assertContains(self.b.get(task_page(self.task)), 'class="exchange-origin"')

    def test_invalid_uploads_and_edited_or_expired_confirmations(self):
        before = self.counts()
        for raw in (b"", b"x" * (exchange.MAX_BYTES + 1), b"\xff", b"[]", b'{"bad":"<script>oops()"}'):
            response = self.preview_import(self.a, raw)
            self.assertEqual(response.status_code, 400)
            self.assertNotContains(response, "<script>oops()", status_code=400)
        page = self.preview_import(self.a, external_problem())
        self.assertEqual(self.confirm(self.b, page).status_code, 403)
        self.assertEqual(self.confirm(self.a, page, confirm="").status_code, 400)
        self.assertEqual(self.confirm(self.a, page, ticket=Inputs(page).values["ticket"] + "x").status_code, 409)
        self.assertEqual(self.confirm(self.a, page, packet="replacement").status_code, 400)
        with patch("django.core.signing.time.time", return_value=time.time() + 2000):
            self.assertEqual(self.confirm(self.a, page).status_code, 409)
        self.assertEqual(self.counts(), before)

    def test_preview_is_bound_to_task_and_version(self):
        page = self.preview_export(self.a, self.task)
        other = Brick.objects.create(parent_id=build_id(), title=self.task.title, criteria=self.task.criteria)
        work.claim(self.owner, other.pk, other.version)
        self.assertEqual(self.confirm(self.a, page, other).status_code, 403)
        work.release(self.owner, self.task.pk, self.task.version)
        self.assertEqual(self.confirm(self.a, page, self.task).status_code, 409)
        self.assertFalse(ExchangeReceipt.objects.exists())

    def test_largest_unicode_proposal_survives_the_signed_form(self):
        download = self.confirm(self.a, self.preview_export(self.a, self.task), self.task)
        large = dict(answer(download), summary="🌘" * 4000, evidence="🧭" * 4000)
        packet = exchange.encode(large).ljust(exchange.MAX_BYTES)
        page = self.preview_import(self.a, packet)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(self.confirm(self.a, page).status_code, 302)
        self.assertEqual(self.task.findings.get().evidence, large["evidence"])

    def test_incoming_proposal_rechecks_the_target_after_preview(self):
        download = self.confirm(self.a, self.preview_export(self.a, self.task), self.task)
        page = self.preview_import(self.a, answer(download))
        work.release(self.owner, self.task.pk, self.task.version)
        self.assertContains(self.confirm(self.a, page), "task changed", status_code=409)
        self.assertFalse(self.task.findings.exists())
