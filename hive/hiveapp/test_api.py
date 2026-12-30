"""Public clients through middleware, real sessions, no shell or admin login for the journeys."""
from hashlib import sha256
import json
from urllib.parse import urlencode
from uuid import uuid4

from django.test import TestCase, override_settings

from .test_release_journey import Inputs, browser, registration


BASE = "/api/v1/"


class DataCase(TestCase):
    def post(self, path, status=200, client=None, **data):
        client = client or self.owner
        form = path == "session/" or path.endswith(("/agents/", "/workshop/"))
        response = client.post(
            BASE + path, urlencode(data) if form else json.dumps(data, ensure_ascii=False),
            content_type="application/x-www-form-urlencoded" if form else "application/json",
            HTTP_X_CSRFTOKEN=client.token, HTTP_ORIGIN="http://localhost",
        )
        self.assertEqual(response.status_code, status, (path, response.content[:350]))
        self.assertIn("no-store", response.headers["Cache-Control"])
        result = response.json()
        if path == "session/" and status == 200:
            client.token = result["csrf"]
        if status >= 400:
            self.assertIn("error", result)
        return result

    def guest(self):
        client = browser()
        response = client.get(BASE + "session/")
        self.assertEqual(response.json()["api"], "spark.v1")
        client.token = response.json()["csrf"]
        return client

    def setUp(self):
        self.owner = self.guest()
        self.creds = registration("localpilot")
        self.assertTrue(self.owner.get(BASE + "session/").json()["setup"])
        self.assertEqual(self.post("session/", action="setup", workspace="Garden", **self.creds)["member"],
                         self.creds["username"])
        self.root = self.owner.get(BASE + "tasks/").json()["workspace"]
        self.first = self.post("tasks/", version=self.root["version"], title="Gate timer",
                               criteria="Compare two logs")["task"]
        self.path = "tasks/%d/" % self.first["id"]


class DataMember(DataCase):
    def invite(self):
        ticket = Inputs(self.owner.get("/team/")).values["ticket"]
        issue = self.owner.post("/team/", {"action": "invite", "ticket": ticket},
                                HTTP_X_CSRFTOKEN=self.owner.token)
        code = Inputs(issue).values["issued-code"]
        client = self.guest()
        self.post("session/", client=client, action="join", **registration("visitor"), code=code)
        self.post("session/", 400, client=self.guest(), action="join", **registration("other"), code=code)
        return client

    def test_account_boundary(self):
        anon = self.guest()
        self.assertFalse(anon.get(BASE + "session/").json()["setup"])
        self.post("session/", 403, client=anon, action="setup", workspace="Other", **registration("other"))
        for path in ["", "tasks/", self.path, self.path + "agents/"]:
            self.assertEqual(anon.get(BASE + path).status_code, 401)
        self.post("memory/", 401, client=anon, action="recall", query="Gate")
        self.assertEqual(self.owner.get(BASE).json()["api"], "spark.v1")
        self.assertEqual(self.owner.post(BASE + self.path, {}, content_type="application/json").status_code, 403)
        self.assertEqual(self.owner.post(BASE + self.path, {}, content_type="application/json",
                         HTTP_X_CSRFTOKEN=self.owner.token, HTTP_ORIGIN="http://other.test").status_code, 403)
        self.assertIsNone(self.post("session/", action="logout")["member"])
        self.assertEqual(self.owner.get(BASE + "tasks/").status_code, 401)
        self.post("session/", 401, action="login", username=self.creds["username"], password="incorrect")
        self.post("session/", action="login", username=self.creds["username"], password=self.creds["password1"])
        self.assertEqual(self.owner.get(BASE + self.path).json()["task"], self.first)

    @override_settings(ROOT_URLCONF="hiveapp.data_urls")
    def test_owner_can_run_team_without_web_interface(self):
        for path in ["/", "/login/", "/assets/hive.css", "/observer/", "/team/", "/exchange/"]:
            self.assertEqual(self.owner.get(path).status_code, 404)
        self.post("team/", 400, action="invite", ticket="short")
        ticket = str(uuid4())
        invite = self.post("team/", action="invite", ticket=ticket)
        self.assertEqual(self.post("team/", action="invite", ticket=ticket), invite)
        self.assertNotContains(self.owner.get(BASE + "team/"), invite["code"])
        client = self.guest()
        self.post("session/", client=client, action="join", **registration("mechanic"), code=invite["code"])
        self.post("team/", 409, action="invite", ticket=ticket)
        self.post("team/", 403, client=client, action="invite", ticket=str(uuid4()))
        people = self.owner.get(BASE + "team/").json()
        self.assertEqual(people["invitations"], [])
        who = people["members"][0]["id"]
        self.assertEqual(client.get(BASE + "tasks/").status_code, 200)
        self.post("team/", action="suspend", id=who)
        self.assertEqual(client.get(BASE + "tasks/").status_code, 401)
        self.post("team/", action="reactivate", id=who)
        self.assertEqual(client.get(BASE + "tasks/").status_code, 401)
        expired = self.post("team/", action="invite", ticket=str(uuid4()))
        self.post("team/", action="revoke", id=expired["id"])
        self.post("session/", 400, client=client, action="join", **registration("extra"), code=expired["code"])

    def test_malformed_commands_never_change_work(self):
        self.post(self.path, 400, action="claim", version=True)
        self.post(self.path, 400, action="claim", version=1, unexpected=1)
        self.post(self.path, 400, action=[], version=1)
        for raw in [b"{}", b"[]", b'{"action":"claim","action":"claim","version":1}',
                    b'{"action":"claim","version":NaN}', b"\xff", b'{"action":"claim","version":"\\ud800"}']:
            response = self.owner.post(BASE + self.path, raw, content_type="application/json",
                                       HTTP_X_CSRFTOKEN=self.owner.token)
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.owner.get(BASE + "tasks/?after=1&after=2").status_code, 400)
        self.assertEqual(self.owner.get(BASE + "tasks/?after=%d" % self.first["id"]).json()["tasks"], [])
        self.assertEqual(self.owner.get(BASE + "tasks/%d/" % self.root["id"]).status_code, 404)
        self.assertEqual(self.owner.get(BASE + self.path).json()["task"], self.first)

    def test_colab_source_becomes_local_work_with_handoff(self):
        teammate = self.invite()
        original = dict(action="send", message="Is the gate still open?", ticket=str(uuid4()))
        origin = self.post("messages/", **original)["message"]
        self.assertEqual(self.post("messages/", **original)["message"], origin)
        self.post("messages/", 409, **{**original, "message": "A different question"})
        reply = self.post("messages/", client=teammate, action="send", message="It was locked at dusk",
                          replyTo=origin["id"], ticket=str(uuid4()))["message"]
        self.assertEqual(reply["parent"]["body"], original["message"])
        self.assertEqual(self.post("messages/", action="list", after=origin["id"])["messages"], [reply])
        self.assertEqual(self.post("messages/", action="list", message_id=origin["id"])["messages"], [origin])
        self.assertEqual(self.post("messages/", action="read", through=reply["id"])["through"], reply["id"])
        self.assertEqual(teammate.get(BASE + "messages/").json()["through"], 0)
        workspace = self.owner.get(BASE + "tasks/").json()["workspace"]
        spec = dict(title="Check closing times", criteria="Verify the weekend hours", version=workspace["version"])
        self.post("tasks/", 409, message_id=9999999, **spec)
        task = self.post("tasks/", message_id=origin["id"], **spec)["task"]
        self.assertEqual(task["message_id"], origin["id"])
        path = "tasks/%d/" % task["id"]
        started = self.post(path, action="claim", version=task["version"])["task"]
        self.post(path, 400, action="handoff", version=started["version"], username="not_here")
        passed = self.post(path, action="handoff", version=started["version"], username="visitor")["task"]
        self.assertEqual(passed["assignee"], "visitor")
        self.assertEqual(teammate.get(BASE + path).json()["task"], passed)
        check = self.post("memory/", client=teammate, action="recall", query="message %d" % reply["id"])
        self.assertEqual(check["graph"][0]["body"], reply["body"])
        self.assertEqual(check["chimera"][0]["body"], origin["body"])

    def test_versioned_work_and_review(self):
        second = self.invite()
        self.post("tasks/", 409, version=self.root["version"], title="Extra", criteria="Later")
        started = self.post(self.path, action="claim", version=self.first["version"])["task"]
        self.post(self.path, 409, client=second, action="claim", version=self.first["version"])
        touched = self.post(self.path, action="comment", version=started["version"], message="Timer reset")["task"]
        self.assertEqual(touched["recent"][0]["message"], "Timer reset")
        submitted = self.post(self.path, action="submit", version=touched["version"], kind="delivery",
                              summary="One interval", evidence="Compared two logs")["task"]
        self.assertEqual(submitted["state"], "review")
        self.assertEqual(submitted["findings"][0]["decision"], "pending")
        review = dict(action="review", version=submitted["version"], decision="accepted", note="Rechecked both logs")
        self.post(self.path, 403, **review)
        final = self.post(self.path, client=second, **review)["task"]
        self.assertEqual((final["state"], final["findings"][0]["reviewer"]), ("done", "visitor"))
        self.post(self.path, 409, client=second, **review)

    def test_shared_memory_lifecycle_and_consent(self):
        second = self.invite()
        note = self.post("memory/", action="create", task=self.first["id"], body="QuartzDelta private")["note"]
        def find(client, private):
            return self.post("memory/", client=client, action="recall", query="QuartzDelta", private=private)
        self.assertFalse(find(self.owner, False)["graph"])
        self.assertTrue(find(self.owner, True)["graph"][0]["private"])
        self.assertFalse(find(second, True)["graph"])
        self.post("memory/", 400, action="recall", query="Gate", private="false")
        self.assertEqual(self.post("memory/", action="list")["notes"], [])
        self.assertEqual(self.post("memory/", action="list", filter="personal", offset=0)["notes"], [note])
        change = dict(action="share", id=note["id"], version=note["version"])
        self.post("memory/", 403, **change, consent=False)
        shared = self.post("memory/", **change, consent=True)["note"]
        self.assertFalse(find(second, False)["graph"][0]["private"])
        self.post("memory/", action="withdraw", id=note["id"], version=shared["version"])
        self.assertFalse(find(second, True)["graph"])
        self.assertIn("QuartzDelta", find(self.owner, True)["graph"][0]["body"])

    def test_manual_proposal_no_dispatch_by_default(self):
        viewer = self.invite()
        action = self.path + "agents/"
        version = self.first["version"]
        result = self.post(action, action="register", version=version, name="Assistant", provider="manual")
        who = result["agents"][0]["id"]
        brief = dict(action="request", agent=who, version=version, prompt="Give another view", context="Clock")
        self.post(action, 403, **brief)
        run = self.post(action, **brief, consent="yes")["runs"][0]
        self.assertEqual(run["status"], "requested")
        row = dict(run=run["id"], version=version)
        self.post(action, 403, action="dispatch", **row)
        self.post(action, action="dispatch", consent="yes", **row)
        self.post(action, action="reply", reply="A private draft", **row)
        self.assertEqual(viewer.get(BASE + action).json()["runs"], [])
        self.post(action, action="share", **row)
        published = viewer.get(BASE + action).json()["runs"][0]
        self.assertEqual(published["reply"], "A private draft")
        self.assertEqual((published["prompt"], published["context"]), ("", ""))
        self.assertEqual(self.owner.get(BASE + self.path).json()["task"]["state"], "open")

    def test_out_and_back(self):
        partner = self.invite()
        task = self.post(self.path, action="claim", version=self.first["version"])["task"]
        self.post("memory/", action="create", body="irrelevant secrets", task=task["id"])
        outgoing = dict(task=task["id"], version=task["version"], credit="Library")
        preview = self.post("exchange/", action="prepare", **outgoing)
        self.assertNotIn("irrelevant", str(preview))
        self.assertNotIn("localpilot", str(preview))
        self.assertFalse(self.owner.get(BASE + self.path).json()["task"]["receipts"])
        confirm = dict(action="send", digest=preview["digest"], **outgoing)
        self.post("exchange/", 403, **confirm, consent=False)
        sent = self.post("exchange/", **confirm, consent=True)
        self.assertEqual(preview, sent)
        packet = sent["packet"]
        raw = json.dumps(packet, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(sha256(raw.encode("utf-8")).hexdigest(), preview["digest"])
        self.post("exchange/", 409, action="preview", raw=raw)
        reply = dict(format=packet["format"], id=str(uuid4()), type="proposal", problem_id=packet["id"],
                     problem_digest=preview["digest"], credit="Watchmaker", kind="observation",
                     summary="Sensor delay", evidence="Read the two timestamps")
        incoming = json.dumps(reply)
        self.post("exchange/", 403, action="preview", client=partner, raw=incoming)
        check = self.post("exchange/", action="preview", raw=incoming)
        self.assertEqual(check["target"]["id"], task["id"])
        receive = dict(action="receive", digest=check["digest"], consent=True)
        self.post("exchange/", 409, **receive, raw=incoming.replace("delay", "drift"))
        returned = self.post("exchange/", **receive, raw=incoming)["task"]
        self.assertEqual(returned["state"], "review")
        self.assertEqual(returned["receipts"][0]["credit"], "Watchmaker")
        self.assertEqual(returned["findings"][0]["author"], "localpilot")
        source = self.post("memory/", action="recall", query="finding %d" % returned["findings"][0]["id"])
        self.assertEqual(source["graph"][0]["origin"],
                         {"id": reply["id"], "credit": "Watchmaker", "verified": False})
        self.post("exchange/", 409, **receive, raw=incoming)
        # A non-login helper cannot sign off even if called directly from a local adapter.
        from django.contrib.auth import get_user_model
        from . import work
        helper = get_user_model().objects.create_user("nel", password=None)
        with self.assertRaises(work.WorkError) as error:
            work.review(helper, returned["id"], returned["version"], "accepted", "Automatic")
        self.assertEqual(error.exception.status, 403)
        accepted = self.post(self.path, client=partner, action="review", version=returned["version"],
                             decision="accepted", note="Measured the delay twice")["task"]
        self.assertEqual(accepted["state"], "done")

    def test_receive_problem_submit_and_prepare(self):
        raw = json.dumps(dict(format="spark.exchange.v1", type="problem", id=str(uuid4()), credit="Band",
                              title="Late start", criteria="Compare the clocks"))
        preview = self.post("exchange/", action="preview", raw=raw)
        task = self.post("exchange/", action="receive", raw=raw, consent=True, digest=preview["digest"])["task"]
        self.assertEqual(task["state"], "open")
        source = self.post("memory/", action="recall", query="#%d" % task["id"])
        self.assertEqual(source["graph"][0]["origin"]["credit"], "Band")
        path = "tasks/%d/" % task["id"]
        started = self.post(path, action="claim", version=task["version"])["task"]
        done = self.post(path, action="submit", version=started["version"], kind="delivery",
                         summary="Wait two beats", evidence="Counted the first four")["task"]
        packet = self.post("exchange/", action="prepare", credit="Builder",
                           task=task["id"], version=done["version"])["packet"]
        self.assertEqual(packet["problem_digest"], preview["digest"])
        self.assertEqual(packet["type"], "proposal")
