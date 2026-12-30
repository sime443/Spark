"""Private release acceptance tests using public routes and the forms members actually receive.

No seeded accounts, direct model writes, force_login, provider requests or running server.
"""
from html.parser import HTMLParser
from secrets import token_urlsafe

from django.test import Client, TestCase


class Inputs(HTMLParser):
    def __init__(self, response):
        super().__init__()
        self.values = {}
        self.feed(response.content.decode())

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            item = dict(attrs)
            for attr in ("name", "id"):
                if item.get(attr) and item.get("value"):
                    self.values.setdefault(item[attr], item["value"])


def browser():
    return Client(enforce_csrf_checks=True, HTTP_HOST="localhost")


def registration(username):
    password = token_urlsafe(27)
    return {"username": username, "password1": password, "password2": password}


class ReleaseJourney(TestCase):
    def post(self, client, path, data, *, page="/", status=200):
        form = client.get(page)
        self.assertEqual(form.status_code, 200, page)
        token = Inputs(form).values["csrfmiddlewaretoken"]
        response = client.post(path, data, HTTP_X_CSRFTOKEN=token, HTTP_X_SPARK="workspace")
        self.assertEqual(response.status_code, status, path)
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))
        return response

    def invite(self, username):
        ticket = Inputs(self.host.get("/team/")).values["ticket"]
        issue = self.post(self.host, "/team/", {"action": "invite", "ticket": ticket})
        code = Inputs(issue).values["issued-code"]
        teammate = browser()
        response = self.post(teammate, "/join/", {**registration(username), "code": code},
                             page="/join/", status=302)
        self.assertEqual(response.url, "/")
        self.assertNotContains(self.host.get("/team/"), code)
        self.assertEqual(teammate.get("/progress/data/").json()["member"], username)
        return teammate

    def board(self, client):
        return client.get("/progress/data/").json()

    def version(self, client, task):
        return Inputs(client.get(f"/tasks/{task}/")).values["version"]

    def act(self, client, task, action, *, status=None, **data):
        if "version" not in data:
            data["version"] = self.version(client, task)
        return self.post(client, f"/tasks/{task}/act/", {"action": action, **data},
                         status=status or (200 if action == "split" else 302))

    def setUp(self):
        self.host = browser()
        self.assertEqual(self.host.get("/login/").url, "/setup/")
        account = registration("keeper")
        self.owner_password = account["password1"]
        response = self.post(self.host, "/setup/", {
            **account, "workspace": "Reading room",
        }, page="/setup/", status=302)
        self.assertEqual(response.url, "/")
        board = self.board(self.host)
        self.assertEqual(board["total"], 0)
        self.assertEqual(board["history"], [])
        self.root = board["goal"]
        self.assertEqual(board["goals"], [{"id": self.root, "title": "Reading room"}])
        self.member = self.invite("builder")
        self.member_id = Inputs(self.host.get("/team/")).values["member_id"]
        self.task = self.act(self.host, self.root, "split", mode="open",
                             piece_title="Improve labels", piece_criteria="Can read in low light").json()["created"]

    def search(self, client, text):
        return self.post(client, "/notebook/recall/", {"query": text, "includePrivate": "yes"}).json()

    def find_task(self, client):
        return next(t for t in self.board(client)["tasks"] if t["id"] == self.task)

    def test_from_empty_room_to_reuse(self):
        # The owner picks up work, adds a discussion and then hands it off.
        initial = self.version(self.member, self.task)
        self.act(self.host, self.task, "claim")
        self.act(self.member, self.task, "claim", version=initial, status=409)
        question = "Which setting works at dusk?"
        self.act(self.host, self.task, "discuss", message=question)
        self.act(self.host, self.task, "handoff", recipient=self.member_id)
        self.assertEqual(self.find_task(self.member)["owner"], "builder")
        self.assertEqual(self.search(self.member, "dusk")["graph"][0]["body"], question)
        self.assertEqual(self.search(self.member, "dusk")["replies"], 0)
        self.act(self.host, self.task, "submit", kind="delivery", summary="Owner version",
                 evidence="No longer assigned", status=403)

        # The member lets the owner read a private note, then withdraws it again.
        secret = "Alabaster > ivory"
        create = {"action": "create", "body": secret, "task": self.task}
        note = self.post(self.member, "/notebook/", create).json()["note"]
        self.assertFalse(note["shared"])
        self.assertEqual(self.find_task(self.member)["myNoteCount"], 1)
        self.assertEqual(self.find_task(self.host)["myNoteCount"], 0)
        self.assertEqual(self.search(self.host, "alabaster")["graph"], [])
        self.assertEqual(self.search(self.member, "alabaster")["graph"][0]["body"], secret)
        self.assertEqual(self.host.get("/notebook/", {"note": note["id"]}).json()["notes"], [])
        share = {"action": "share", "id": note["id"], "version": note["version"], "consent": "yes"}
        self.post(self.host, "/notebook/", share, status=404)
        public = self.post(self.member, "/notebook/", share).json()["note"]
        self.assertEqual(self.find_task(self.host)["sharedNoteCount"], 1)
        seen = self.search(self.host, "alabaster")["graph"][0]
        self.assertEqual((seen["id"], seen["body"]), (note["id"], secret))
        private = self.post(self.member, "/notebook/", {
            "action": "withdraw", "id": public["id"], "version": public["version"],
        }).json()["note"]
        self.assertFalse(private["shared"])
        self.assertEqual(self.search(self.host, "alabaster")["graph"], [])
        self.assertEqual(self.find_task(self.host)["sharedNoteCount"], 0)

        # A proposal from a member's manually sponsored AI is a separate step.
        self.manual_proposal()
        self.assertNotContains(self.host.get(f"/tasks/{self.task}/"), "Alabaster")
        self.assertNotContains(self.host.get("/progress/data/"), "Alabaster")
        self.assertEqual(self.find_task(self.member)["state"], "working")

        # A proposal never completes the task. Review a delivery, request a change, then accept.
        self.act(self.member, self.task, "submit", kind="delivery", summary="Text labels",
                 evidence="Checked in the afternoon")
        self.act(self.member, self.task, "review", decision="accepted", note="Self review", status=403)
        self.act(self.host, self.task, "review", decision="changes", note="Please try it at night")
        self.act(self.member, self.task, "submit", kind="delivery", summary="Low-light labels",
                 evidence="Read labels from the back row at night")
        self.act(self.host, self.task, "review", decision="accepted", note="I could read the back row")
        board = self.board(self.member)
        self.assertEqual(board["counts"]["done"], 1)
        accepted = [item for item in board["findings"] if item["decision"] == "accepted"]
        self.assertEqual(len(accepted), 1)
        self.assertEqual((accepted[0]["author"], accepted[0]["reviewer"]), ("builder", "keeper"))
        target = dict(project="Upstairs", piece_title="Signs", piece_criteria="Signs visible at night",
                      reuse=accepted[0]["id"], mode="open")
        self.act(self.host, self.root, "split", **target, status=403)
        second = self.act(self.host, self.root, "split", **target, permission="yes").json()["created"]
        origin = next(t for t in self.board(self.member)["tasks"] if t["id"] == second)
        self.assertEqual((origin["project"], origin["reuse"]), ("Upstairs", accepted[0]["id"]))
        self.assertEqual(self.search(self.host, "alabaster")["graph"], [])

    def manual_proposal(self):
        path = f"/tasks/{self.task}/agents/"
        version = self.version(self.member, self.task)

        def ask(client, action, *, status=200, **details):
            return self.post(client, path, dict(action=action, version=version, **details), status=status).json()

        agent = ask(self.member, "register", name="Proofreader", provider="manual")["agents"][0]
        self.assertEqual(agent["sponsor"], "builder")
        self.assertNotIn("Proofreader", self.host.get("/updates/").json()["members"])
        brief = {"agent": agent["id"], "prompt": "Evaluate legibility", "context": "Frostglow example"}
        ask(self.host, "request", **brief, status=403)
        run = ask(self.host, "request", **brief, consent="yes")["runs"][0]
        rid = run["id"]
        inbox = self.member.get("/agents/").json()["inbox"]
        self.assertEqual([item["id"] for item in inbox], [rid])
        self.assertNotIn("Frostglow", str(inbox))
        ask(self.host, "dispatch", run=rid, consent="yes", status=403)
        request = ask(self.member, "dispatch", run=rid, consent="yes")["runs"][0]
        self.assertIn("Frostglow", request["packet"])
        self.assertNotIn("Alabaster", request["packet"])
        self.assertNotIn("setting works at dusk", request["packet"])
        draft = "Moonrise contrast sample"
        private = ask(self.member, "reply", run=rid, reply=draft)["runs"][0]
        self.assertEqual(private["status"], "draft")
        self.assertNotContains(self.host.get(path), draft)
        for client in (self.host, self.member):
            self.assertNotContains(client.get("/progress/data/"), draft)
            self.assertEqual(self.search(client, "moonrise")["graph"], [])
        ask(self.host, "share", run=rid, status=403)
        self.assertEqual(ask(self.member, "share", run=rid)["runs"][0]["status"], "proposed")
        self.assertContains(self.host.get(path), draft)
        hit = self.search(self.host, "moonrise")["graph"][0]
        self.assertEqual((hit["kind"], hit["id"], hit["body"]), ("proposal", rid, draft))
        decision = {"run": rid, "decision": "used", "note": "Try a pale background"}
        ask(self.member, "decide", **decision, status=403)
        self.assertEqual(ask(self.host, "decide", **decision)["runs"][0]["status"], "used")
        self.assertFalse(self.host.get("/agents/").json()["inbox"])
        self.assertEqual(self.search(self.host, "frostglow")["graph"], [])
        newcomer = self.invite("visitor")
        self.assertNotContains(newcomer.get(path), "Frostglow")
        self.assertContains(newcomer.get(path), draft)
        self.assertEqual(self.search(newcomer, "frostglow")["graph"], [])
        self.assertEqual(self.search(newcomer, "alabaster")["graph"], [])

    def test_anonymous_or_unconfirmed_browser_cannot_write(self):
        anonymous = browser()
        for path in ("/", "/agents/", "/notebook/", "/progress/data/", "/updates/", "/team/",
                     f"/tasks/{self.task}/", f"/tasks/{self.task}/agents/"):
            with self.subTest(path=path):
                self.assertEqual(anonymous.get(path).status_code, 302)
        for path in ("/team/", "/notebook/", "/notebook/recall/", f"/tasks/{self.task}/agents/",
                     f"/tasks/{self.task}/act/", "/caught-up/", "/logout/"):
            with self.subTest(path=path):
                self.assertEqual(self.host.post(path, {"action": "claim", "version": "1"}).status_code, 403)
        before = self.board(self.host)
        self.assertEqual(before["counts"]["open"], 1)
        self.assertEqual(before["member"], "keeper")

    def accepted_source(self):
        self.act(self.member, self.task, "claim")
        self.act(self.member, self.task, "submit", kind="delivery", summary="Ochre panels",
                 evidence="Read the labels after dark")
        self.act(self.host, self.task, "review", decision="accepted", note="Checked again")
        return self.board(self.host)["findings"][0]["id"]

    def reuse(self, result, destination, status=200):
        return self.act(self.host, self.root, "split", mode="open", piece_title="More signs",
                        piece_criteria="Signs visible at night", project=destination,
                        reuse=result, permission="yes", status=status)

    def test_archived_source_cannot_start_a_new_project_until_restored(self):
        result = self.accepted_source()
        self.act(self.host, self.task, "archive")
        before = self.board(self.host)
        self.assertEqual(self.search(self.host, "ochre")["graph"], [])
        self.reuse(result, "Garden", status=403)
        self.assertEqual(self.board(self.host), before)
        self.act(self.host, self.task, "restore")
        self.assertEqual(self.search(self.host, "ochre")["graph"][0]["id"], result)
        self.assertIn("created", self.reuse(result, "Garden").json())

    def test_peer_history_keeps_existing_record_but_excludes_archived_sources_from_new_checks(self):
        result = self.accepted_source()
        targets = [self.reuse(result, name).json()["created"] for name in ("East", "West", "North")]
        for ident in targets:
            self.act(self.member, ident, "claim")
        submission = dict(kind="delivery", summary="New panel", evidence="Compared at night", peer_mode="history")
        self.act(self.member, targets[0], "submit", **submission)
        self.assertContains(self.host.get(f"/tasks/{targets[0]}/"), "Ochre panels")
        self.act(self.host, self.task, "archive")
        # A check already performed is a historical record. A fresh check has no live source now.
        self.assertContains(self.host.get(f"/tasks/{targets[0]}/"), "Ochre panels")
        self.act(self.member, targets[1], "submit", **submission)
        hidden = self.host.get(f"/tasks/{targets[1]}/")
        self.assertContains(hidden, "Original criterion")
        self.assertNotContains(hidden, "Ochre panels")
        self.act(self.host, self.task, "restore")
        self.act(self.member, targets[2], "submit", **submission)
        self.assertContains(self.host.get(f"/tasks/{targets[2]}/"), "Ochre panels")
        self.assertContains(self.host.get(f"/tasks/{targets[1]}/"), "Original criterion")

    def test_https_team_round_trip_with_secure_cookies(self):
        # Simulate the scheme and canonical authority passed by the configured reverse proxy.
        # This checks application behavior only. It never binds a port or negotiates TLS.
        authority = "spark.example.test:8443"
        origin = "https://" + authority
        with self.settings(PUBLIC_ORIGIN=origin, ALLOWED_HOSTS=["spark.example.test"],
                           SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True,
                           CSRF_COOKIE_NAME="__Host-test_csrf", SESSION_COOKIE_NAME="__Host-test_session",
                           SECURE_SSL_REDIRECT=True):
            visitor = Client(enforce_csrf_checks=True, HTTP_HOST=authority)
            self.assertEqual(visitor.get("/setup/", secure=True).url, "/login/")
            page = visitor.get("/login/", secure=True)
            data = {"username": "keeper", "password": self.owner_password,
                    "csrfmiddlewaretoken": Inputs(page).values["csrfmiddlewaretoken"]}
            signed_in = visitor.post("/login/", data, secure=True, HTTP_ORIGIN=origin)
            self.assertEqual(signed_in.status_code, 302)
            for name in ("__Host-test_csrf", "__Host-test_session"):
                cookie = visitor.cookies[name]
                self.assertTrue(cookie["secure"] and cookie["httponly"])
                self.assertEqual(cookie["path"], "/")
                self.assertEqual(cookie["domain"], "")
            team = visitor.get("/team/", secure=True)
            self.assertContains(team, origin + "/join/")
            fields = Inputs(team).values
            invite = {"action": "invite", "ticket": fields["ticket"],
                      "csrfmiddlewaretoken": fields["csrfmiddlewaretoken"]}
            code = Inputs(visitor.post("/team/", invite, secure=True, HTTP_ORIGIN=origin)).values["issued-code"]
            newcomer = Client(enforce_csrf_checks=True, HTTP_HOST=authority)
            form = Inputs(newcomer.get("/join/", secure=True)).values
            invitation = {**registration("guest"), "code": code, "csrfmiddlewaretoken": form["csrfmiddlewaretoken"]}
            self.assertEqual(newcomer.post("/join/", invitation, secure=True, HTTP_ORIGIN=origin).url, "/")
            self.assertEqual(newcomer.get("/progress/data/", secure=True).json()["member"], "guest")
            self.assertEqual(newcomer.get("/progress/data/").status_code, 301)
            self.assertEqual(newcomer.get("/progress/data/", secure=True, HTTP_HOST="localhost").status_code, 400)
            token = Inputs(newcomer.get("/", secure=True)).values["csrfmiddlewaretoken"]
            payload = {"action": "create", "body": "A note over HTTPS"}
            wrong_origin = newcomer.post("/notebook/", payload, HTTP_X_CSRFTOKEN=token,
                                         HTTP_ORIGIN="https://other.example.test", secure=True)
            self.assertEqual(wrong_origin.status_code, 403)
            note = newcomer.post("/notebook/", payload, HTTP_X_CSRFTOKEN=token,
                                 HTTP_ORIGIN=origin, secure=True).json()["note"]
            self.assertFalse(note["shared"])
            self.assertNotContains(visitor.get("/notebook/", secure=True), "A note over HTTPS")

    def test_long_delivery_keeps_evidence_and_review_discoverable(self):
        self.act(self.member, self.task, "claim")
        self.act(self.member, self.task, "submit", kind="delivery",
                 summary="Sample " * 570, evidence=("Checked " * 492) + "turquoise sample visible at dawn")
        self.act(self.host, self.task, "review", decision="accepted", note="Afterglow confirmed")
        result = self.board(self.host)["findings"][0]["id"]
        for term in ("turquoise", "Afterglow"):
            with self.subTest(term=term):
                data = self.search(self.member, term)
                visible = [(hit["kind"], hit["id"]) for hit in data["graph"] if term in hit["body"]]
                self.assertIn(("finding", result), visible)

    def test_reply_pages_are_thread_specific_and_preserve_distinct_authors(self):
        def share(client, text, **fields):
            entry = self.post(client, "/notebook/", {
                "action": "create", "body": text, "task": self.task, **fields,
            }).json()["note"]
            return self.post(client, "/notebook/", {
                "action": "share", "id": entry["id"], "version": entry["version"], "consent": "yes",
            }).json()["note"]

        parent = share(self.host, "Can the labels be read without glasses?")
        other = share(self.member, "How does the contrast look in sunlight?")
        expected = {}
        for n in range(31):
            sender = self.host if n % 2 else self.member
            reply = share(sender, "Result from row " + str(n), replyTo=parent["id"])
            expected[reply["id"]] = "keeper" if n % 2 else "builder"
        share(self.member, "Not a glasses check", replyTo=other["id"])
        self.post(self.host, "/notebook/", {
            "action": "create", "body": "Not ready to share", "replyTo": parent["id"],
        })
        seen = {}
        for offset in (0, 30):
            page = self.post(self.member, "/notebook/", {
                "action": "list", "replyTo": parent["id"], "offset": offset,
            }).json()
            self.assertEqual(page["more"], offset == 0)
            for entry in page["notes"]:
                self.assertEqual(entry["replyTo"], parent["id"])
                self.assertTrue(entry["shared"])
                self.assertNotIn(entry["id"], seen)
                seen[entry["id"]] = entry["author"]
        self.assertEqual(seen, expected)
        self.assertEqual(self.search(self.member, "glasses")["replies"], 32)

    def test_owner_rescues_an_assignment_after_suspension_without_reopening_sponsorship(self):
        self.act(self.member, self.task, "claim")
        path = f"/tasks/{self.task}/agents/"
        version = self.version(self.member, self.task)
        listed = self.post(self.member, path, {
            "action": "register", "name": "Contrast", "provider": "manual", "version": version,
        }).json()
        request = {
            "action": "request", "agent": listed["agents"][0]["id"], "version": version,
            "consent": "yes", "prompt": "Estimate the minimum readable font size",
        }
        run = self.post(self.host, path, request).json()["runs"][0]
        self.assertEqual(run["status"], "requested")
        self.post(self.host, "/team/", {"action": "suspend", "member_id": self.member_id}, status=302)
        self.assertEqual(self.member.get(path).status_code, 302)
        self.assertEqual(self.host.get(path).json()["runs"][0]["status"], "cancelled")
        self.assertEqual(self.host.get("/agents/").json()["inbox"], [])
        self.act(self.host, self.task, "release")
        self.act(self.host, self.task, "claim")
        self.assertEqual(self.find_task(self.host)["owner"], "keeper")
        self.post(self.host, "/team/", {"action": "reactivate", "member_id": self.member_id}, status=302)
        self.assertEqual(self.member.get("/").status_code, 302)
        self.assertEqual(self.host.get(path).json()["runs"][0]["status"], "cancelled")
        self.assertEqual(self.host.get("/agents/").json()["inbox"], [])
        self.assertEqual(self.find_task(self.host)["owner"], "keeper")
