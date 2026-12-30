import json
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from . import accounts, agent_transport, work
from .models import Activity, Agent, AgentRun, Brick, Finding
from .nectar import build_id


LOCAL = {
    "SPARK_AGENT_LOCAL_URL": "http://127.0.0.1:1234/v1/chat/completions",
    "SPARK_AGENT_LOCAL_MODEL": "test/model",
}
REMOTE = {
    "SPARK_AGENT_REMOTE_URL": "https://provider.invalid/v1/chat/completions",
    "SPARK_AGENT_REMOTE_MODEL": "test/other",
    "SPARK_AGENT_REMOTE_KEY": "fixture-value-only",
}


class AgentTests(TestCase):
    def setUp(self):
        variables = {name: "" for name in os.environ if name.startswith("SPARK_AGENT_")}
        self.enterContext(patch.dict(os.environ, variables))
        self.complete = agent_transport.complete
        self.send = self.enterContext(patch.object(agent_transport, "complete", return_value="A draft."))
        users = get_user_model().objects
        self.requester = users.create_user("Maker", password="for-test-only")
        self.sponsor = users.create_user("Guide", password="for-test-only")
        self.bystander = users.create_user("Other", password="for-test-only", is_staff=True)
        self.task = Brick.objects.create(
            parent_id=build_id(), creator=self.requester, title="Private project", criteria="Hidden detail",
        )
        self.path = reverse("agents", args=[self.task.pk])
        self.inbox = reverse("agent_overview")

    def post(self, actor, action, *, expected=200, path=None, **data):
        self.client.force_login(actor)
        response = self.client.post(path or self.path, {"action": action, "version": self.task.version, **data})
        self.assertEqual(response.status_code, expected, response.content[:500])
        return response.json()

    def read(self, actor, path=None):
        self.client.force_login(actor)
        response = self.client.get(path or self.path)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def agent(self, provider="manual"):
        data = self.post(self.sponsor, "register", name="Pine", provider=provider)
        return data["agents"][0]["id"]

    def ask(self, agent_id, **kwargs):
        info = self.post(self.requester, "request", agent=agent_id, prompt="Try a counterexample.",
                         context="Selected excerpt", consent="yes", **kwargs)
        return info["runs"][0]["id"]

    def test_auth_csrf_and_scoping(self):
        self.assertEqual(self.client.get(self.inbox).status_code, 302)
        self.assertEqual(self.client.get(self.path).status_code, 302)
        guard = Client(enforce_csrf_checks=True)
        guard.force_login(self.requester)
        self.assertEqual(guard.post(self.path, {"action": "register"}).status_code, 403)
        nonhuman = get_user_model().objects.create_user("Automation", password=None, last_name="AI")
        self.client.force_login(nonhuman)
        self.assertEqual(self.client.get(self.path).status_code, 403)
        self.assertEqual(self.client.get(self.inbox).status_code, 403)
        elsewhere = Brick.objects.create(title="Not the workspace")
        outside = reverse("agents", args=[elsewhere.pk])
        self.client.force_login(self.requester)
        self.assertEqual(self.client.get(outside).status_code, 404)
        self.assertEqual(self.client.post(outside, {"action": "register"}).status_code, 404)
        self.assertEqual(self.client.post(self.inbox, {}).status_code, 405)
        self.assertFalse(Agent.objects.exists())

    def test_registration_never_adopts_an_existing_member(self):
        self.assertEqual([p["id"] for p in self.read(self.requester)["providers"]], ["manual"])
        self.post(self.sponsor, "register", name="Maker", expected=400)
        self.post(self.sponsor, "register", name="Maker", provider="remote", expected=400)
        result = self.post(self.sponsor, "register", name="Maker", provider="manual")
        agent = Agent.objects.get()
        self.assertTrue(result["agents"][0]["mine"])
        self.assertNotEqual(agent.account, self.requester)
        self.assertFalse(agent.account.has_usable_password())
        self.assertFalse(agent.account.is_active or agent.account.is_staff or agent.account.is_superuser)
        with self.assertRaises(work.WorkError):
            work.selected_members([agent.account_id])
        count = get_user_model().objects.count()
        self.post(self.sponsor, "register", name="maker", provider="manual", expected=409)
        self.assertEqual(get_user_model().objects.count(), count)
        self.assertFalse(self.read(self.requester)["agents"][0]["mine"])

    def test_by_hand_from_request_to_human_decision(self):
        agent_id = self.agent()
        run = self.ask(agent_id)
        self.assertFalse(Activity.objects.filter(brick=self.task).exists())
        self.assertFalse(self.read(self.bystander)["runs"])
        self.assertFalse(self.read(self.bystander, self.inbox)["inbox"])
        inbox = self.read(self.sponsor, self.inbox)["inbox"]
        self.assertEqual((inbox[0]["id"], inbox[0]["task"]), (run, self.task.pk))
        self.assertIn("dispatch", inbox[0]["actions"])
        self.assertNotIn("context", inbox[0])
        self.assertFalse(self.read(self.sponsor)["runs"][0]["packet"])
        self.post(self.bystander, "dispatch", run=run, consent="yes", expected=404)
        self.post(self.requester, "dispatch", run=run, consent="yes", expected=403)
        self.post(self.sponsor, "dispatch", run=run, expected=403)
        data = self.post(self.sponsor, "dispatch", run=run, consent="yes")["runs"][0]
        self.assertEqual(data["status"], "waiting")
        self.assertIn("Try a counterexample.", data["packet"])
        self.assertIn("Selected excerpt", data["packet"])
        for value in (self.task.title, self.task.criteria, self.requester.username, self.sponsor.username):
            self.assertNotIn(value, data["packet"])
        self.assertFalse(self.read(self.requester)["runs"][0]["packet"])
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.post(self.requester, "reply", run=run, reply="False answer", expected=403)
        self.post(self.sponsor, "reply", run=run, reply="Too long" * 1001, expected=400)
        proposal = "Compare a second reading. <script>untrusted text</script>"
        draft = self.post(self.sponsor, "reply", run=run, reply=proposal)["runs"][0]
        self.assertEqual((draft["status"], draft["reply"]), ("draft", proposal))
        self.assertFalse(self.read(self.requester)["runs"][0]["reply"])
        self.assertFalse(self.read(self.bystander)["runs"])
        self.post(self.requester, "share", run=run, expected=403)
        self.post(self.sponsor, "share", run=run)
        shared = self.read(self.bystander)["runs"][0]
        self.assertEqual((shared["status"], shared["reply"]), ("proposed", proposal))
        self.assertFalse(shared["context"] or shared["prompt"] or shared["packet"] or shared["actions"])
        self.post(self.sponsor, "decide", run=run, decision="used", note="No", expected=403)
        self.post(self.requester, "decide", run=run, decision="used", expected=400)
        done = self.post(self.requester, "decide", run=run, decision="used", note="Repeated twice.")["runs"][0]
        self.assertEqual((done["status"], done["note"]), ("used", "Repeated twice."))
        self.assertTrue(all(done[key] for key in ["created", "dispatched", "responded", "shared", "decided"]))
        self.assertFalse(self.read(self.sponsor, self.inbox)["inbox"])
        self.post(self.requester, "decide", run=run, decision="declined", note="Changed", expected=409)
        self.assertEqual(list(self.task.activity.order_by("pk").values_list("actor_id", flat=True)),
                         [self.sponsor.pk, self.requester.pk])
        self.task.refresh_from_db()
        self.assertEqual((self.task.version, self.task.state), (1, "open"))
        self.assertFalse(Finding.objects.filter(brick=self.task).exists())
        self.send.assert_not_called()

    def test_reject_implicit_context_mutation_uploads_and_duplicate_requests(self):
        agent_id = self.agent()
        self.post(self.requester, "request", agent=agent_id, prompt="Test", expected=403)
        self.post(self.requester, "request", agent=agent_id, prompt="Test", consent="yes", url="override", expected=400)
        self.post(self.requester, "request", agent=agent_id, prompt="Test", consent=["no", "yes"], expected=400)
        self.post(self.requester, "request", agent=agent_id, prompt="Test", consent="yes",
                  image=SimpleUploadedFile("test.txt", b"private"), expected=400)
        self.post(self.requester, "request", agent=agent_id, context="x", consent="yes", expected=400)
        self.post(self.requester, "request", agent=agent_id, prompt="Test", context="x"*6001,
                  consent="yes", expected=400)
        self.assertFalse(AgentRun.objects.exists())
        run = self.ask(agent_id)
        self.post(self.requester, "request", agent=agent_id, prompt="Test", consent="yes", expected=409)
        self.post(self.sponsor, "dispatch", run=run, prompt="Override", consent="yes", expected=400)
        self.assertEqual(AgentRun.objects.get().status, "requested")
        self.send.assert_not_called()

    def test_stale_cross_task_and_archived_requests_cannot_send(self):
        run = self.ask(self.agent())
        another = Brick.objects.create(parent_id=build_id(), title="Other task")
        self.post(self.sponsor, "dispatch", run=run, consent="yes", path=reverse("agents", args=[another.pk]),
                  expected=404)
        work.claim(self.sponsor, self.task.pk, self.task.version)
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.task.refresh_from_db()
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.assertEqual(self.read(self.sponsor)["runs"][0]["actions"], ["cancel"])
        self.task.archived_at = timezone.now()
        self.task.save()
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.post(self.requester, "cancel", run=run)
        done = AgentRun.objects.get()
        self.assertEqual((done.status, done.cancelled_by), ("cancelled", self.requester))
        self.send.assert_not_called()

    def test_only_one_individual_task_can_be_selected(self):
        agent_id = self.agent()
        group = reverse("agents", args=[build_id()])
        info = self.read(self.requester, group)
        self.assertFalse(info["can_request"])
        self.post(self.requester, "request", path=group, version=info["version"], agent=agent_id,
                  prompt="Whole workspace", consent="yes", expected=400)
        self.assertTrue(self.read(self.requester)["can_request"])
        self.task.archived_at = timezone.now()
        self.task.save()
        self.assertFalse(self.read(self.requester)["can_request"])
        self.post(self.requester, "request", agent=agent_id, prompt="Archived", consent="yes", expected=409)
        self.send.assert_not_called()

    def test_shared_contribution_survives_retirement_and_the_requester_can_decline_it(self):
        agent_id = self.agent()
        run = self.ask(agent_id)
        self.post(self.sponsor, "dispatch", run=run, consent="yes")
        self.post(self.sponsor, "reply", run=run, reply="Check with another meter")
        self.post(self.sponsor, "share", run=run)
        self.post(self.sponsor, "retire", agent=agent_id)
        self.assertTrue(accounts.set_member_access(str(self.sponsor.pk), False))
        shared = self.read(self.bystander)["runs"][0]
        self.assertEqual(shared["reply"], "Check with another meter")
        self.assertEqual(shared["status"], "proposed")
        self.post(self.requester, "decide", run=run, decision="declined", note="No independent meter.")
        final = self.read(self.bystander)["runs"][0]
        self.assertEqual((final["status"], final["note"]), ("declined", "No independent meter."))
        self.assertFalse(final["prompt"] or final["context"])
        self.send.assert_not_called()

    def test_retirement_revokes_unshared_requests(self):
        agent_id = self.agent()
        run = self.ask(agent_id)
        self.post(self.bystander, "retire", agent=agent_id, expected=403)
        self.post(self.sponsor, "retire", agent=agent_id)
        self.assertEqual(AgentRun.objects.get().status, "cancelled")
        self.assertFalse(self.read(self.requester)["agents"])
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.assertNotEqual(self.agent(), agent_id)
        self.send.assert_not_called()

    def test_suspension_withdraws_both_parties_pending_consent_even_after_reactivation(self):
        agent_id = self.agent()
        for person in (self.requester, self.sponsor):
            for status in ("requested", "waiting", "draft"):
                with self.subTest(person=person.username, status=status):
                    run = self.ask(agent_id)
                    if status != "requested":
                        self.post(self.sponsor, "dispatch", run=run, consent="yes")
                    if status == "draft":
                        self.post(self.sponsor, "reply", run=run, reply="Draft only")
                    self.assertTrue(accounts.set_member_access(str(person.pk), False))
                    self.assertEqual(AgentRun.objects.get(pk=run).status, "cancelled")
                    self.assertTrue(accounts.set_member_access(str(person.pk), True))
                    self.assertFalse(self.read(self.sponsor, self.inbox)["inbox"])
                    hidden = self.read(self.sponsor)["runs"][0]
                    self.assertFalse(hidden["packet"] or hidden["reply"] or hidden["prompt"] or hidden["context"])
                    self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
                    self.post(self.sponsor, "reply", run=run, reply="Late draft", expected=409)
                    self.post(self.sponsor, "share", run=run, expected=409)
        self.send.assert_not_called()

    def test_stale_manual_packet_and_draft_cannot_be_used(self):
        run = self.ask(self.agent())
        self.post(self.sponsor, "dispatch", run=run, consent="yes")
        work.claim(self.sponsor, self.task.pk, self.task.version)
        self.task.refresh_from_db()
        self.assertFalse(self.read(self.sponsor)["runs"][0]["packet"])
        self.post(self.sponsor, "reply", run=run, reply="Late", expected=409)
        self.post(self.sponsor, "cancel", run=run)
        run = self.ask(Agent.objects.get().pk)
        self.post(self.sponsor, "dispatch", run=run, consent="yes")
        self.post(self.sponsor, "reply", run=run, reply="Draft")
        work.release(self.sponsor, self.task.pk, self.task.version)
        self.task.refresh_from_db()
        self.post(self.sponsor, "share", run=run, expected=409)

    @patch.dict(os.environ, LOCAL)
    def test_suspending_requester_during_dispatch_discards_in_flight_response(self):
        run = self.ask(self.agent("local"))

        def delayed(*args):
            accounts.set_member_access(str(self.requester.pk), False)
            accounts.set_member_access(str(self.requester.pk), True)
            return "This answer came too late."

        self.send.side_effect = delayed
        result = self.post(self.sponsor, "dispatch", run=run, consent="yes")["runs"][0]
        self.assertEqual(result["status"], "cancelled")
        self.assertFalse(AgentRun.objects.get().reply)

    @patch.dict(os.environ, LOCAL)
    def test_changed_route_or_invalid_identity_disables_dispatch(self):
        run = self.ask(self.agent("local"))
        for variable in ({"SPARK_AGENT_LOCAL_MODEL": "different"}, {"SPARK_AGENT_LOCAL_URL": ""}):
            with patch.dict(os.environ, variable):
                self.assertFalse(self.read(self.sponsor)["agents"][0]["available"])
                self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.requester.is_active = False
        self.requester.save()
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.requester.is_active = True
        self.requester.save()
        ai = Agent.objects.get().account
        ai.is_staff = True
        ai.save()
        self.assertFalse(self.read(self.sponsor)["agents"][0]["available"])
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.send.assert_not_called()

    @patch.dict(os.environ, REMOTE)
    def test_remote_requires_separate_permission_from_both_humans(self):
        agent_id = self.agent("remote")
        self.post(self.requester, "request", agent=agent_id, prompt="Yes?", consent="yes", expected=403)
        run = self.ask(agent_id, remote="yes")
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=403)
        self.post(self.sponsor, "dispatch", run=run, remote="yes", expected=403)
        self.send.assert_not_called()
        output = self.post(self.sponsor, "dispatch", run=run, consent="yes", remote="yes")
        self.assertEqual(output["runs"][0]["status"], "draft")
        self.assertNotIn(REMOTE["SPARK_AGENT_REMOTE_KEY"], str(output))
        self.assertNotIn(REMOTE["SPARK_AGENT_REMOTE_KEY"], str(Agent.objects.values().get()))
        self.assertEqual(self.send.call_args.args[1:], ("Try a counterexample.", "Selected excerpt"))
        self.post(self.sponsor, "dispatch", run=run, consent="yes", remote="yes", expected=409)
        self.post(self.sponsor, "reply", run=run, reply="Overwritten", expected=409)
        self.send.assert_called_once()

    @patch.dict(os.environ, LOCAL)
    def test_single_member_must_still_dispatch_and_handle_failure(self):
        agent_id = self.agent("local")
        data = self.post(self.sponsor, "request", agent=agent_id, prompt="What else?", consent="yes")
        self.assertFalse(data["runs"][0]["context"])
        run = data["runs"][0]["id"]
        self.send.assert_not_called()
        self.send.return_value = None
        result = self.post(self.sponsor, "dispatch", run=run, consent="yes")["runs"][0]
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["reply"] or result["actions"])
        self.post(self.sponsor, "dispatch", run=run, consent="yes", expected=409)
        self.send.assert_called_once()

    @patch.dict(os.environ, LOCAL)
    def test_in_flight_cancellation_discards_late_output(self):
        run = self.ask(self.agent("local"))

        def delayed(*args):
            self.assertEqual(AgentRun.objects.get().status, "sending")
            other = Client()
            other.force_login(self.requester)
            self.assertEqual(other.post(self.path, {"version": 1, "run": run, "action": "cancel"}).status_code, 200)
            return "This answer came too late."

        self.send.side_effect = delayed
        result = self.post(self.sponsor, "dispatch", run=run, consent="yes")["runs"][0]
        self.assertEqual(result["status"], "cancelled")
        self.assertFalse(AgentRun.objects.get().reply)

    @patch.dict(os.environ, REMOTE)
    def test_full_request_to_mocked_provider_dispatches_once_outside_reservation(self):
        run = self.ask(self.agent("remote"), remote="yes")
        self.send.side_effect = self.complete
        self.client.force_login(self.sponsor)
        repeated = Client()
        repeated.force_login(self.sponsor)
        data = {"action": "dispatch", "run": run, "remote": "yes", "consent": "yes", "version": 1}
        depth = len(connection.atomic_blocks)

        def verify(method, path, body, headers):
            self.assertEqual(len(connection.atomic_blocks), depth)
            self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
            self.assertEqual(repeated.post(self.path, data).status_code, 409)
            messages = json.loads(body)["messages"]
            self.assertEqual(len(messages), 2)
            self.assertEqual(json.loads(messages[1]["content"]),
                             {"question": "Try a counterexample.", "excerpt": "Selected excerpt"})
            for value in (self.task.title, self.task.criteria, self.requester.username, self.sponsor.username):
                self.assertNotIn(value, str(messages))

        with patch.object(agent_transport.http.client, "HTTPSConnection") as provider:
            provider.return_value.request.side_effect = verify
            response = provider.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"choices":[{"message":{"role":"assistant","content":"Check twice."}}]}'
            result = self.client.post(self.path, data).json()["runs"][0]
            provider.return_value.request.assert_called_once()
        self.assertEqual((result["status"], result["reply"]), ("draft", "Check twice."))
        self.assertFalse(self.read(self.requester)["runs"][0]["reply"])
