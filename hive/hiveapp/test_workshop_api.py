"""Use only v1 routes with CSRF and separate human sessions. No web UI or provider."""
import os
from unittest.mock import patch
from uuid import uuid4

from django.test import override_settings

from . import agent_transport
from .test_api import BASE, DataCase
from .test_release_journey import registration
from .test_workshop import BRIEF, REMOTE, RESULT, step


@override_settings(ROOT_URLCONF="hiveapp.data_urls", INTERFACE="data")
class WorkshopAPI(DataCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"SPARK_AGENT_REMOTE_URL": "", "SPARK_AGENT_LOCAL_URL": ""}))
        send = self.enterContext(patch.object(agent_transport, "complete", side_effect=AssertionError("provider")))
        self.addCleanup(send.assert_not_called)
        super().setUp()
        invite = self.post("team/", action="invite", ticket=str(uuid4()))
        self.maker = self.guest()
        self.post("session/", client=self.maker, action="join", code=invite["code"], **registration("maker"))
        claimed = self.post(self.path, client=self.maker, action="claim", version=self.first["version"])
        self.version = claimed["task"]["version"]
        self.workshop = self.path + "workshop/"
        self.agents = self.path + "agents/"

    def read(self, client=None):
        response = (client or self.maker).get(BASE + self.workshop)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json()

    def act(self, action, previous=None, *, status=200, client=None, **fields):
        data = {"action": action, "version": self.version}
        if previous:
            session = previous["session"]
            data.update(version=previous["version"], session=session["id"], revision=session["revision"])
        return self.post(self.workshop, status, client or self.maker, **{**data, **fields})

    def test_only_api_routes_with_auth_csrf_and_single_form_values(self):
        self.assertIn("tasks/{id}/workshop/", self.maker.get(BASE).json()["routes"])
        for web in ("/", "/" + self.path, "/" + self.workshop, "/" + self.agents, "/assets/workshop.js"):
            self.assertEqual(self.maker.get(web).status_code, 404)
        path = BASE + self.workshop
        guest = self.guest()
        self.assertEqual(guest.get(path).status_code, 401)
        self.act("example", client=guest, status=401)
        before = self.read()
        headers = {"HTTP_X_CSRFTOKEN": self.maker.token, "HTTP_ORIGIN": "http://localhost"}
        form = "application/x-www-form-urlencoded"
        body = f"action=example&version={self.version}"
        self.assertEqual(self.maker.post(path, body, content_type=form).status_code, 403)
        wrong_origin = {**headers, "HTTP_ORIGIN": "https://other.invalid"}
        self.assertEqual(self.maker.post(path, body, content_type=form, **wrong_origin).status_code, 403)
        self.assertEqual(self.maker.put(path, body, content_type=form, **headers).status_code, 405)
        self.assertEqual(self.maker.get(path + "?session=1").status_code, 400)
        self.assertEqual(self.maker.post(path, {}, content_type="application/json", **headers).status_code, 415)
        self.assertEqual(self.maker.post(path, {"action": "example"}, **headers).status_code, 415)
        self.assertEqual(self.maker.post(path, body + "&action=start", content_type=form, **headers).status_code, 400)
        self.act("start", client=self.owner, status=403, **BRIEF)
        self.act("start", status=400, owner="other", **BRIEF)
        self.act("dispatch", status=400)
        self.assertEqual(self.read(), before)

    def test_private_workshop_to_independently_reviewed_finding(self):
        start = self.act("start", **BRIEF)
        self.assertEqual(self.read(), start)
        self.assertIsNone(self.read(self.owner)["session"])
        self.act("cancel", start, client=self.owner, status=404)
        self.act("answer", start, role="challenge", answer="Too early", status=409)
        first = self.act("answer", start, role="first", answer="Check both sizes.")
        self.assertNotIn("Check both sizes.", step(first, "second")["packet"])
        self.act("answer", start, role="second", answer="Old revision", status=409)
        both = self.act("answer", first, role="second", answer="Check the angle.")
        self.assertIn("Check both sizes.", step(both, "challenge")["packet"])
        challenged = self.act("answer", both, role="challenge", answer="Compare in direct light.")
        self.assertIn("Compare in direct light.", step(challenged, "handoff")["packet"])
        ready = self.act("answer", challenged, role="handoff", answer="Private working notes")
        self.assertEqual(ready["session"]["status"], "ready")
        self.act("submit", ready, status=403, **RESULT)
        self.assertFalse(self.owner.get(BASE + self.path).json()["task"]["findings"])
        done = self.act("submit", ready, confirm="yes", **RESULT)
        self.assertEqual(done["session"]["status"], "submitted")
        self.act("submit", ready, confirm="yes", status=409, **RESULT)
        shared = self.owner.get(BASE + self.path).json()["task"]
        self.assertEqual(shared["state"], "review")
        finding, = shared["findings"]
        self.assertEqual(finding["id"], done["session"]["finding"])
        self.assertEqual(finding["decision"], "pending")
        for key, value in RESULT.items():
            self.assertEqual(finding[key], value)
        for private in (*BRIEF.values(), "Private working notes"):
            self.assertNotIn(private, str(shared))
        self.assertIsNone(self.read(self.owner)["session"])
        review = dict(action="review", version=shared["version"], decision="accepted", note="Checked at dusk.")
        self.post(self.path, 403, client=self.maker, **review)
        self.assertEqual(self.post(self.path, **review)["task"]["state"], "done")

    def test_example_and_stale_task_can_only_be_closed(self):
        demo = self.act("example", client=self.owner)
        self.assertTrue(demo["session"]["example"])
        self.act("submit", demo, client=self.owner, confirm="yes", status=409, **RESULT)
        self.assertIsNone(self.act("cancel", demo, client=self.owner)["session"])
        start = self.act("start", **BRIEF)
        self.post(self.path, client=self.maker, action="handoff", version=self.version, username=self.creds["username"])
        self.act("cancel", start, status=409)
        stale = self.read()
        self.assertEqual(stale["session"]["status"], "stale")
        self.assertEqual(stale["actions"], ["cancel"])
        self.assertIsNone(self.read(self.owner)["session"])
        self.act("answer", stale, role="first", answer="Too late", status=409)
        self.assertIsNone(self.act("cancel", stale)["session"])

    def test_sponsor_controls_dispatch_and_draft_owner_selects_note(self):
        agent = self.post(self.agents, action="register", version=self.version, name="Scout", provider="manual")
        start = self.act("start", **BRIEF)
        request = dict(agent=agent["agents"][0]["id"], role="first", preview=step(start, "first")["preview"])
        self.act("request", start, status=409, consent="yes", **{**request, "preview": "old"})
        self.act("request", start, status=400, consent="yes", context="Extra text", **request)
        self.act("request", start, status=403, **request)
        waiting = self.act("request", start, consent="yes", **request)
        run = step(waiting, "first")["run"]
        self.assertEqual(run["status"], "requested")
        ref = dict(version=self.version, run=run["id"])
        self.post(self.agents, 403, client=self.maker, action="dispatch", consent="yes", **ref)
        self.post(self.agents, 403, action="dispatch", **ref)
        self.post(self.agents, action="dispatch", consent="yes", **ref)
        self.post(self.agents, action="reply", reply="Unverified draft", **ref)
        self.assertEqual(step(self.read(), "first")["run"]["reply"], "")
        self.post(self.agents, action="share", **ref)
        visible = self.read()
        self.assertEqual(step(visible, "first")["run"]["reply"], "Unverified draft")
        self.act("answer", visible, role="first", answer="Too early", status=409)
        self.post(self.agents, client=self.maker, action="decide", decision="used", note="Sampled.", **ref)
        first = self.act("answer", self.read(), role="first", answer="Selected note")
        both = self.act("answer", first, role="second", answer="Second note")
        packet = step(both, "challenge")["packet"]
        self.assertIn("Selected note", packet)
        self.assertNotIn("Unverified draft", packet)

    @patch.dict(os.environ, REMOTE)
    def test_remote_requires_separate_confirmations_and_closure_cancels_the_request(self):
        self.post(self.agents, action="register", version=self.version, name="Scout", provider="remote")
        start = self.act("start", **BRIEF)
        request = dict(agent=start["agents"][0]["id"], role="first", consent="yes",
                       preview=step(start, "first")["preview"])
        self.act("request", start, status=403, **request)
        waiting = self.act("request", start, remote="yes", **request)
        run = step(waiting, "first")["run"]
        self.post(self.agents, 403, action="dispatch", version=self.version, run=run["id"], consent="yes")
        self.assertIsNone(self.act("cancel", waiting)["session"])
        runs = self.maker.get(BASE + self.agents).json()["runs"]
        self.assertEqual(runs[0]["status"], "cancelled")
