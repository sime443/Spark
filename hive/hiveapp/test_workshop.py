"""Exercise the browser contract against a temporary workspace. No listener or provider is needed."""
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from . import accounts, agent_transport, work
from .models import Activity, AgentRun, Brick, Finding, NotebookEntry, Workshop, WorkshopStep
from .workspace import build_id


BRIEF = {
    "question": "Can the display stay readable outside?",
    "excerpt": "A card 30 cm wide must be read from 5 m.",
    "first": "Estimate the letter height.",
    "second": "Check the effect of glare.",
}
RESULT = {"kind": "observation", "summary": "Try a matte card.", "evidence": "Compare two finishes at 5 m."}
REMOTE = {
    "SPARK_AGENT_REMOTE_URL": "https://provider.invalid/v1/chat/completions",
    "SPARK_AGENT_REMOTE_MODEL": "sample/model",
    "SPARK_AGENT_REMOTE_KEY": "fixture-only",
}


def step(data, role):
    return next(row for row in data["session"]["steps"] if row["role"] == role)


class WorkshopTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"SPARK_AGENT_REMOTE_URL": "", "SPARK_AGENT_LOCAL_URL": ""}))
        self.send = self.enterContext(patch.object(agent_transport, "complete", return_value="Private reply"))
        users = get_user_model().objects
        self.maker = users.create_user("maker", password="for-test-only")
        self.sponsor = users.create_user("sponsor", password="for-test-only")
        self.staff = users.create_user("staff", password="for-test-only", is_staff=True)
        self.helper = users.create_user("helper", password=None, last_name="AI")
        self.task = Brick.objects.create(
            parent_id=build_id(), creator=self.staff, title="Project name", criteria="Project detail",
            state=Brick.State.WORKING, assignee=self.maker,
        )
        self.path = reverse("workshop", args=[self.task.pk])
        self.agents = reverse("agents", args=[self.task.pk])
        self.client.force_login(self.maker)

    def read(self, client=None):
        response = (client or self.client).get(self.path)
        self.assertEqual(response.status_code, 200, response.content[:500])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json()

    def post(self, action, previous=None, *, status=200, **fields):
        data = {"action": action, "version": self.task.version}
        if previous:
            session = previous["session"]
            data.update(version=previous["version"], session=session["id"], revision=session["revision"])
        response = self.client.post(self.path, {**data, **fields})
        self.assertEqual(response.status_code, status, response.content[:500])
        return response.json()

    def agent_action(self, actor, action, *, status=200, **fields):
        client = Client()
        client.force_login(actor)
        response = client.post(self.agents, {"action": action, "version": self.task.version, **fields})
        self.assertEqual(response.status_code, status, response.content[:500])
        return response.json()

    def register(self, name="Scout", provider="manual"):
        data = self.agent_action(self.sponsor, "register", name=name, provider=provider)
        return next(agent["id"] for agent in data["agents"] if agent["name"] == name)

    def request(self, data, agent, role="first", **fields):
        request = {"role": role, "agent": agent, "preview": step(data, role)["preview"], "consent": "yes"}
        return self.post("request", data, **{**request, **fields})

    def test_auth_csrf_scope_and_strict_form(self):
        self.assertEqual(Client().get(self.path).status_code, 302)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.maker)
        self.assertEqual(csrf.post(self.path, {"action": "example", "version": 1}).status_code, 403)
        self.assertEqual(self.client.put(self.path, {}).status_code, 405)
        outside = Brick.objects.create(title="Outside")
        for task_id in (outside.pk, build_id(), 2 ** 80):
            path = reverse("workshop", args=[task_id])
            self.assertEqual(self.client.get(path).status_code, 404)
            self.assertEqual(self.client.post(path, {"action": "example", "version": 1}).status_code, 404)
        for fields in (
            {"question": ""}, {"question": ["a", "b"]}, {"first": "x\x00y"}, {"excerpt": "e" * 2001},
            {"first": BRIEF["second"].upper()}, {"second": "a" * 501}, {"question": "a" * 1001},
            {"image": SimpleUploadedFile("file.txt", b"private")},
            {"owner": self.staff.pk}, {"packet": "overridden"}, {"session": 1},
        ):
            self.post("start", status=400, **{**BRIEF, **fields})
        self.post("dispatch", status=400)
        self.post("start", version=8, status=409, **BRIEF)
        self.client.force_login(self.staff)
        self.assertEqual(self.read()["actions"], ["example"])
        self.post("start", status=403, **BRIEF)
        self.client.force_login(self.helper)
        self.assertEqual(self.client.get(self.path).status_code, 403)
        self.post("example", status=403)
        self.assertFalse(Workshop.objects.exists())

    def test_example_is_private_offline_and_cannot_be_submitted_or_sent(self):
        before = self.read()
        self.assertEqual(before["actions"], ["start", "example"])
        data = self.post("example")
        self.assertTrue(data["session"]["example"])
        self.assertEqual(data["actions"], ["cancel"])
        self.assertEqual(data["session"]["status"], "ready")
        self.assertIn("dark mode", data["session"]["question"])
        self.assertIn("Close the tab", step(data, "challenge")["answer"])
        self.assertIn("Keep the page dark", step(data, "handoff")["answer"])
        self.assertNotIn(self.task.title, str(data))
        self.assertEqual(self.read(), data)
        self.post("example", status=409)
        self.post("request", data, role="first", agent=1, consent="yes", status=409)
        self.post("submit", data, confirm="yes", status=409, **RESULT)
        other = Client()
        other.force_login(self.staff)
        self.assertIsNone(self.read(other)["session"])
        self.assertIsNone(self.post("cancel", data)["session"])
        self.assertEqual(self.read(), before)
        self.assertFalse(AgentRun.objects.exists() or Activity.objects.exists() or Finding.objects.exists())
        self.send.assert_not_called()

    def test_independent_inputs_resume_after_login_and_one_human_publication(self):
        data = self.post("start", **BRIEF)
        self.assertEqual(data["session"]["revision"], 1)
        self.assertEqual(data["session"]["status"], "active")
        self.assertEqual([row["status"] for row in data["session"]["steps"]], ["ready", "ready", "locked", "locked"])
        self.post("start", status=409, **BRIEF)
        self.post("submit", data, status=409, confirm="yes", **RESULT)
        self.post("answer", data, status=409, role="challenge", answer="Too early")
        self.post("answer", data, status=400, role="extra", answer="Another step")
        self.post("answer", data, status=400, role="first", answer="x" * 1201)
        self.post("answer", data, status=400, role="first", answer=" ")
        partial = self.post("answer", data, role="second", answer="Watch for glare.")
        self.post("answer", data, status=409, role="first", answer="Stale browser tab")
        self.post("answer", partial, status=409, role="second", answer="Overwritten")
        self.assertNotIn("glare", str(step(partial, "first")))
        self.assertFalse(step(partial, "challenge")["context"])
        fresh = Client()
        fresh.force_login(self.maker)
        self.assertEqual(self.read(fresh), partial)
        self.client = fresh
        data = self.post("answer", partial, role="first", answer="Compare two heights.")
        notes = step(data, "challenge")["context"]
        self.assertIn("Watch for glare.", notes)
        self.assertIn("Compare two heights.", notes)
        self.post("answer", data, role="handoff", answer="Skip challenge", status=409)
        data = self.post("answer", data, role="challenge", answer="Check direction of light.")
        self.assertIn("Check direction of light.", step(data, "handoff")["context"])
        data = self.post("answer", data, role="handoff", answer="Private conclusion")
        self.assertEqual(data["actions"], ["cancel", "submit"])
        self.assertEqual(data["session"]["status"], "ready")
        self.post("submit", data, status=403, **RESULT)
        self.post("submit", data, status=400, next_title="Unexpected", confirm="yes", **RESULT)
        self.assertFalse(Activity.objects.exists() or Finding.objects.exists())
        done = self.post("submit", data, confirm="yes", **RESULT)
        result = Finding.objects.get()
        self.assertEqual(done["session"]["status"], "submitted")
        self.assertEqual(done["session"]["finding"], result.pk)
        self.assertEqual(result.workshop.owner, self.maker)
        self.assertEqual((result.author, result.summary, result.evidence, result.decision),
                         (self.maker, RESULT["summary"], RESULT["evidence"], "pending"))
        self.task.refresh_from_db()
        self.assertEqual(self.task.state, "review")
        self.post("submit", data, confirm="yes", status=409, **RESULT)
        for actor in (self.maker, self.helper):
            with self.assertRaises(work.WorkError) as error:
                work.review(actor, self.task.pk, self.task.version, "accepted", "Self or automated review")
            self.assertEqual(error.exception.status, 403)
        self.client.force_login(self.staff)
        self.assertIsNone(self.read()["session"])
        page = self.client.get(reverse("brick", args=[self.task.pk]))
        self.assertContains(page, RESULT["summary"])
        for text in (*BRIEF.values(), "Private conclusion"):
            self.assertNotContains(page, text)
        accepted = work.review(self.staff, self.task.pk, self.task.version, "accepted", "Confirmed at 5 m.")
        self.assertEqual(accepted.reviewer, self.staff)
        self.assertEqual(Finding.objects.count(), 1)
        self.send.assert_not_called()

    def test_other_members_and_other_tasks_cannot_read_or_advance_private_work(self):
        data = self.post("start", **BRIEF)
        other = Brick.objects.create(parent_id=build_id(), state="working", assignee=self.maker)
        fields = {"action": "cancel", "session": data["session"]["id"], "revision": 1, "version": 1}
        self.assertEqual(self.client.post(reverse("workshop", args=[other.pk]), fields).status_code, 404)
        self.client.force_login(self.staff)
        self.assertIsNone(self.read()["session"])
        self.post("cancel", data, status=404)
        self.post("answer", data, role="first", answer="Intercepted", status=404)
        self.post("example")
        self.client.force_login(self.maker)
        self.assertEqual(self.read(), data)
        self.assertEqual(WorkshopStep.objects.count(), 8)
        self.assertEqual(self.post("cancel", data)["session"], None)
        self.post("cancel", data, status=409)

    def test_task_reassignment_no_longer_permits_writes_but_owner_can_close(self):
        old = self.post("start", **BRIEF)
        work.handoff(self.maker, self.task.pk, self.task.version, self.sponsor.pk)
        self.post("answer", old, role="first", answer="Too late", status=409)
        data = self.read()
        self.assertEqual(data["session"]["status"], "stale")
        self.assertEqual(data["actions"], ["cancel"])
        self.assertFalse(any(row["actions"] for row in data["session"]["steps"]))
        self.post("answer", data, role="first", answer="Current form, stale brief", status=409)
        self.client.force_login(self.sponsor)
        self.assertIsNone(self.read()["session"])
        self.post("cancel", data, status=404)
        self.client.force_login(self.maker)
        self.assertIsNone(self.post("cancel", data)["session"])

    def test_turned_into_group_or_archived_sessions_can_still_be_closed(self):
        self.post("start", **BRIEF)
        work.set_archived(self.maker, self.task.pk, self.task.version, removed=True)
        stale = self.read()
        self.assertEqual(stale["actions"], ["cancel"])
        self.assertFalse(self.post("cancel", stale)["actions"])
        work.set_archived(self.maker, self.task.pk, stale["version"], removed=False)
        self.task.refresh_from_db()
        self.post("start", **BRIEF)
        work.split(self.maker, self.task.pk, self.task.version, [("One", "A"), ("Two", "B")], "open", [])
        self.assertFalse(self.post("cancel", self.read())["actions"])

    def test_preview_scoped_request_sponsor_privacy_and_selected_answer_only(self):
        NotebookEntry.objects.create(author=self.maker, task=self.task, body="Secret note")
        work.discuss(self.staff, self.task.pk, self.task.version, "Other members")
        agent = self.register()
        data = self.post("start", **BRIEF)
        self.assertEqual(data["agents"][0]["id"], agent)
        self.request(data, agent, preview="stale", status=409)
        self.request(data, agent, consent="no", status=403)
        self.request(data, agent, context="Other data", status=400)
        self.request(data, agent, role="challenge", status=409)
        self.assertFalse(AgentRun.objects.exists())
        waiting = self.request(data, agent)
        self.assertEqual(step(waiting, "first")["status"], "waiting")
        run = AgentRun.objects.get()
        self.assertEqual(run.prompt, step(data, "first")["prompt"])
        self.assertEqual(run.context, BRIEF["excerpt"])
        self.assertEqual(step(data, "first")["packet"], agent_transport.packet(run.prompt, run.context))
        self.assertEqual(step(waiting, "challenge")["packet"], "")
        self.assertEqual(run.status, "requested")
        for value in (self.task.title, self.task.criteria, self.maker.username, self.staff.username,
                      self.sponsor.username, "Secret note", "Other members", BRIEF["second"]):
            self.assertNotIn(value, agent_transport.packet(run.prompt, run.context))
        self.post("answer", waiting, role="first", answer="Too soon", status=409)
        self.request(waiting, agent, role="first", status=409)
        self.request(waiting, agent, role="second", status=409)
        self.agent_action(self.maker, "dispatch", run=run.pk, consent="yes", status=403)
        self.agent_action(self.sponsor, "dispatch", run=run.pk, consent="yes")
        draft = "Untrusted <script>text</script>. Never forward the whole draft."
        self.agent_action(self.sponsor, "reply", run=run.pk, reply=draft)
        self.assertEqual(step(self.read(), "first")["run"]["reply"], "")
        self.agent_action(self.sponsor, "share", run=run.pk)
        proposed = step(self.read(), "first")
        self.assertEqual((proposed["status"], proposed["run"]["reply"]), ("decision", draft))
        self.post("answer", waiting, role="first", answer="Still too soon", status=409)
        self.agent_action(self.maker, "decide", run=run.pk, decision="used", note="Checked against samples.")
        self.assertEqual(step(self.read(), "first")["actions"], ["answer"])
        data = self.post("answer", self.read(), role="first", answer="Test the larger size.")
        data = self.post("answer", data, role="second", answer="Keep the finish matte.")
        data = self.request(data, agent, role="challenge")
        comparison = AgentRun.objects.latest("pk")
        self.assertIn("Test the larger size.", comparison.context)
        self.assertIn("Keep the finish matte.", comparison.context)
        self.assertNotIn(draft, comparison.context)
        self.assertNotIn("Checked against samples.", comparison.context)
        self.assertEqual(comparison.status, "requested")
        self.assertFalse(Finding.objects.exists())
        self.send.assert_not_called()

    def test_two_pending_jobs_close_without_touching_unrelated_requests(self):
        a, b, outsider = self.register("A"), self.register("B"), self.register("Other")
        data = self.request(self.post("start", **BRIEF), a)
        data = self.request(data, b, role="second")
        first = step(data, "first")["run"]["id"]
        self.agent_action(self.sponsor, "dispatch", run=first, consent="yes")
        self.agent_action(self.maker, "request", agent=outsider, prompt="Separate question", consent="yes")
        self.post("cancel", data)
        self.assertEqual(AgentRun.objects.filter(status="cancelled", cancelled_by=self.maker).count(), 2)
        self.assertEqual(AgentRun.objects.get(status="requested").agent_id, outsider)
        self.agent_action(self.sponsor, "reply", run=first, reply="Late draft", status=409)
        self.send.assert_not_called()

    def test_suspension_withdraws_ai_consent_and_leaves_manual_fallback(self):
        agent = self.register()
        self.request(self.post("start", **BRIEF), agent)
        self.assertTrue(accounts.set_member_access(str(self.sponsor.pk), False))
        self.assertTrue(accounts.set_member_access(str(self.sponsor.pk), True))
        data = self.read()
        self.assertEqual(step(data, "first")["run"]["status"], "cancelled")
        self.assertEqual(step(data, "first")["actions"], ["answer"])
        self.request(data, agent, status=409)
        data = self.post("answer", data, role="first", answer="Checked by hand")
        self.assertEqual(step(data, "first")["status"], "done")
        self.send.assert_not_called()

    def test_remote_requires_two_confirmations_and_discards_late_output(self):
        with patch.dict(os.environ, REMOTE):
            agent = self.register(provider="remote")
            data = self.post("start", **BRIEF)
            self.request(data, agent, status=403)
            self.assertNotIn(REMOTE["SPARK_AGENT_REMOTE_KEY"], str(data))
            waiting = self.request(data, agent, remote="yes")
            run = step(waiting, "first")["run"]["id"]
            self.agent_action(self.sponsor, "dispatch", run=run, consent="yes", status=403)
            self.send.assert_not_called()

            def delayed(*args):
                self.post("cancel", waiting)
                return "Late private answer"

            self.send.side_effect = delayed
            self.agent_action(self.sponsor, "dispatch", run=run, consent="yes", remote="yes")
            self.send.assert_called_once()
            self.assertEqual(self.send.call_args.args[1:], (step(data, "first")["prompt"], BRIEF["excerpt"]))
            record = AgentRun.objects.get()
            self.assertEqual(record.status, "cancelled")
            self.assertFalse(record.reply)

    def test_longest_supported_brief_still_fits_agent_limits(self):
        agent = self.register()
        data = self.post("start", question="q" * 1000, first="1" * 500, second="2" * 500, excerpt="🌱" * 2000)
        for role in ("first", "second", "challenge"):
            data = self.post("answer", data, role=role, answer="🌱" * 1200)
        self.request(data, agent, role="handoff")
        run = AgentRun.objects.get()
        self.assertLessEqual(len(run.prompt), 2000)
        self.assertLessEqual(len(run.context), 6000)
        self.assertEqual(run.context.count("🌱"), 5600)
        self.send.assert_not_called()
