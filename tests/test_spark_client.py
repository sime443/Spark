"""Offline checks for the standalone Spark client. No socket or server required."""
from contextlib import redirect_stdout
from email.message import Message
import hashlib
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import spark_client as sc


def session(member=None, char="a"):
    return {"api": "spark.v1", "csrf": char * 64, "member": member, "setup": member is None}


class Response(BytesIO):
    def __init__(self, value, status=200, *, cookie=None, media="application/json"):
        super().__init__(value if isinstance(value, bytes) else json.dumps(value).encode("utf-8"))
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = media
        if cookie:
            self.headers["Set-Cookie"] = cookie + "; Path=/; HttpOnly"
        if status == 302:
            self.headers["Location"] = "https://other.invalid/session/"

    def info(self):
        return self.headers


class Transport(unittest.TestCase):
    def setUp(self):
        self.start = self.enterContext(patch("socket.create_connection", side_effect=AssertionError("network")))
        self.enterContext(patch.dict(os.environ, {"HTTP_PROXY": "http://proxy.invalid:9000"}))
        self.wire = self.enterContext(patch.object(sc.HTTPHandler, "http_open"))
        self.client = sc.SparkClient()

    def test_setup_cookie_token_rotation_and_clear(self):
        self.wire.side_effect = [
            Response(session(), cookie="csrf=one"),
            Response(session("owner", "b"), cookie="logged=in"),
            Response({"task": {"version": 2}}),
            Response(session()),
            Response(session()),
        ]
        self.assertEqual(self.client.setup("River & Sea", "owner", "test & +")["member"], "owner")
        result = self.client.post("tasks/12/", {"action": "claim", "version": 1})
        self.assertEqual(result["task"]["version"], 2)
        self.assertIsNone(self.client.logout()["member"])
        self.assertTrue(self.client.get("session/")["setup"])
        first, setup, claim, logout, fresh = [call.args[0] for call in self.wire.call_args_list]
        self.assertEqual(first.full_url, sc.DEFAULT_ORIGIN + "/api/v1/session/")
        self.assertFalse(any(req.has_proxy() for req in (first, setup, claim, logout, fresh)))
        self.assertEqual(setup.get_header("Cookie"), "csrf=one")
        self.assertEqual(setup.get_header("Origin"), sc.DEFAULT_ORIGIN)
        self.assertEqual(setup.get_header("X-csrftoken"), "a" * 64)
        self.assertEqual(setup.get_header("Content-type"), "application/x-www-form-urlencoded")
        self.assertEqual(parse_qs(setup.data.decode()), {
            "action": ["setup"], "workspace": ["River & Sea"], "username": ["owner"],
            "password1": ["test & +"], "password2": ["test & +"],
        })
        self.assertIn("logged=in", claim.get_header("Cookie"))
        self.assertEqual(claim.get_header("Content-type"), "application/json")
        self.assertEqual(claim.get_header("X-csrftoken"), "b" * 64)
        self.assertEqual(json.loads(claim.data), {"action": "claim", "version": 1})
        self.assertEqual(logout.data, b"action=logout")
        self.assertIsNone(fresh.get_header("Cookie"))

    def test_independent_sessions_and_auth(self):
        other = sc.SparkClient("http://127.0.0.1:4201")
        self.wire.side_effect = [
            Response(session(), cookie="first=one"), Response(session("maker")),
            Response(session(), cookie="second=two"), Response(session("reader")),
            Response({"tasks": []}), Response({"graph": []}),
        ]
        self.client.login("maker", "test")
        other.join("reader", "test", "invite")
        self.client.get("tasks/?after=7")
        other.post("memory/", {"action": "recall", "query": "čaj", "private": False})
        _, login, fresh, join, tasks, recall = [call.args[0] for call in self.wire.call_args_list]
        self.assertEqual(parse_qs(login.data.decode())["action"], ["login"])
        self.assertIsNone(fresh.get_header("Cookie"))
        self.assertEqual(parse_qs(join.data.decode())["code"], ["invite"])
        self.assertEqual(tasks.get_header("Cookie"), "first=one")
        self.assertEqual(recall.get_header("Cookie"), "second=two")
        self.assertEqual(json.loads(recall.data)["query"], "čaj")
        self.assertEqual(recall.get_header("Origin"), "http://127.0.0.1:4201")

    def test_bad_origins_and_routes_rejected_locally(self):
        for origin in ("http://localhost", "http://127.0.0.1.evil.invalid", "http://127.1", "http://[::2]",
                       "file:///test", "https://u:p@one.invalid", "https://test.invalid:65536",
                       "https://test.invalid:0", "https://test.invalid?x", "https://test.invalid#",
                       "https://test.invalid/p", "https://test.invalid\n", "https://x%40y.invalid",
                       "https://two..dots.invalid", "https://test.invalid\\@two.invalid"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                sc.SparkClient(origin)
        self.assertEqual(sc.SparkClient("https://Team.Example:443/").origin, "https://team.example")
        self.assertEqual(sc.SparkClient("http://[::1]:4190").origin, "http://[::1]:4190")
        for path in ("//two.invalid/", "https://two.invalid/", "../admin/", "tasks/0/", "tasks/?password=x",
                     "tasks/1/\r\n", "tasks/?after=1&url=x", "tasks/1/../../", "tasks/0/workshop/",
                     "tasks/12/workshop", "tasks/12/workshop/?session=3", "tasks/12/workshop/dispatch/"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.client.post(path, {})
        self.wire.assert_not_called()

    def test_owner_routes_use_json_and_agent_routes_use_forms(self):
        self.wire.side_effect = [Response(session("owner")), Response({"members": []}), Response({"ok": True}),
                                 Response({"runs": []})]
        self.client.get("session/")
        self.client.get("team/")
        self.client.post("team/", {"action": "revoke", "id": 13})
        self.client.post("tasks/12/agents/", {"action": "register", "name": "By hand", "provider": "manual"})
        _, listing, revoke, agents = [call.args[0] for call in self.wire.call_args_list]
        self.assertEqual(listing.full_url, sc.DEFAULT_ORIGIN + "/api/v1/team/")
        self.assertEqual(json.loads(revoke.data), {"action": "revoke", "id": 13})
        self.assertEqual(parse_qs(agents.data.decode())["name"], ["By hand"])

    def test_workshop_forms_preserve_text_and_revisions_without_retrying(self):
        path = "tasks/12/workshop/"
        view = {"version": 4, "session": {"id": 8, "revision": 3}}
        self.wire.side_effect = [
            Response(session("maker"), cookie="logged=in"), Response(view),
            Response({"error": "Refresh the workshop."}, 409),
        ]
        self.client.get("session/")
        self.assertEqual(self.client.get(path), view)
        fields = dict(action="answer", version=4, session=8, revision=3, role="first",
                      answer="Try café signs & labels.\nSize + contrast = legibility?")
        with self.assertRaises(sc.SparkError) as error:
            self.client.post(path, fields)
        self.assertEqual(error.exception.status, 409)
        _, read, write = [call.args[0] for call in self.wire.call_args_list]
        self.assertIsNone(read.data)
        self.assertEqual(read.full_url, sc.DEFAULT_ORIGIN + "/api/v1/" + path)
        self.assertEqual(write.full_url, read.full_url)
        self.assertEqual(write.get_header("Cookie"), "logged=in")
        self.assertEqual(write.get_header("Origin"), sc.DEFAULT_ORIGIN)
        self.assertEqual(write.get_header("X-csrftoken"), "a" * 64)
        self.assertEqual(write.get_header("Content-type"), "application/x-www-form-urlencoded")
        self.assertEqual(parse_qs(write.data.decode("ascii")), {k: [str(v)] for k, v in fields.items()})

    def test_fail_closed_and_never_repeat(self):
        for reply, status in (
            (Response({}, 302), 302), (Response(b"hidden HTML", 403, media="text/html"), 403),
            (Response({"error": "stale"}, 409), 409), (Response(b"{}", 429), 429),
            (Response(b"not-json"), 200), (Response(b'{"x":1,"x":2}'), 200),
            (Response(dict(session(), other=float("inf"))), 200),
            (Response(b"x" * (sc.MAX_RESPONSE + 1)), 200), (Response([]), 200),
            (Response({"api": "spark.v0", "csrf": "unsafe"}), 200), (TimeoutError("timeout"), None),
        ):
            with self.subTest(status=status):
                self.wire.reset_mock()
                self.wire.side_effect = [reply]
                with self.assertRaises(sc.SparkError) as err:
                    self.client.get("session/")
                self.assertEqual(err.exception.status, status)
                self.assertNotIn("hidden HTML", str(err.exception))
                self.assertEqual(self.wire.call_count, 1)
        self.start.assert_not_called()

    def test_failed_logout_discards_cookies(self):
        self.wire.side_effect = [Response(session(), cookie="old=user"), Response({}, 403), Response(session())]
        with self.assertRaises(sc.SparkError):
            self.client.logout()
        self.client.get("session/")
        self.assertIsNone(self.wire.call_args.args[0].get_header("Cookie"))


PROBLEM = dict(format="spark.exchange.v1", type="problem", id="301343f8-58ba-4108-bae7-04c9f794ff6d",
               title="Check signs", criteria="Verify café signs after dark.", credit="Rook")


def preview(packet):
    encoded = json.dumps(packet, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"packet": packet, "digest": hashlib.sha256(encoded).hexdigest()}


PROPOSAL = dict(format="spark.exchange.v1", type="proposal", id="11c33355-e7a9-4c64-bafc-ce742145aa66",
                credit="Kite", problem_id=PROBLEM["id"], problem_digest=preview(PROBLEM)["digest"],
                kind="observation", summary="Visible", evidence="Read the text from five metres at dusk.")
TASK = dict(id=14, version=8, title=PROBLEM["title"], criteria=PROBLEM["criteria"], state="working", assignee="maker")
MESSAGE = dict(id=21, author="maker", task=14, title=TASK["title"], replyTo=None, body="Can anyone check?")
CHAT = dict(messages=[MESSAGE], more=False, through=20)


class Terminal(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("network")))
        self.out = self.enterContext(redirect_stdout(StringIO()))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.folder / "result.json"
        self.client = Mock(spec=sc.SparkClient, origin="https://team.example")
        self.client.get.return_value = {"task": TASK}

    def command(self, line, *answers):
        with patch("builtins.input", side_effect=answers):
            return sc._command(self.client, line)

    def test_preview_before_transmission_and_receive(self):
        self.path.write_text(json.dumps(PROBLEM), encoding="utf-8")
        self.command("import", str(self.path), "")
        self.client.post.assert_not_called()
        self.assertIn("café", self.out.getvalue())
        self.client.post.return_value = preview(PROBLEM)
        self.command("import", str(self.path), "preview", "no")
        self.client.post.assert_called_once()
        self.assertEqual(self.client.post.call_args.args[1]["action"], "preview")

    def test_same_bytes_even_after_replacement(self):
        self.path.write_text(json.dumps(PROBLEM), encoding="utf-8")

        def receive(route, data):
            self.assertEqual(route, "exchange/")
            self.assertEqual(json.loads(data["raw"]), PROBLEM)
            if data["action"] == "preview":
                self.path.write_text(json.dumps(PROPOSAL), encoding="utf-8")
                return preview(PROBLEM)
            self.assertEqual(data["action"], "receive")
            self.assertIs(data["consent"], True)
            self.assertEqual(data["digest"], preview(PROBLEM)["digest"])
            return {"task": TASK}

        self.client.post.side_effect = receive
        result = self.command("import", str(self.path), "preview", "import")
        self.assertEqual(result["task"]["id"], 14)
        self.assertEqual(self.client.post.call_count, 2)

    def test_local_rejection_without_upload(self):
        for content in (b"{}", b"\xff", b"[]" + b" " * 65535, b'{"a":1,"a":2}',
                        json.dumps(dict(PROBLEM, extra="private")).encode()):
            self.path.write_bytes(content)
            with self.assertRaises(ValueError):
                self.command("import", str(self.path), "preview", "import")
        self.client.post.assert_not_called()

    def test_proposal_requires_visible_target_before_approval(self):
        self.path.write_text(json.dumps(PROPOSAL), encoding="utf-8")
        self.client.post.return_value = preview(PROPOSAL)
        with self.assertRaises(ValueError):
            self.command("import", str(self.path), "preview", "import")
        self.client.post.assert_called_once()
        self.client.post.return_value = dict(preview(PROPOSAL), target={"id": 12, "title": "Destination task"})
        self.command("import", str(self.path), "preview", "")
        self.assertIn("Destination task", self.out.getvalue())
        self.assertEqual(self.client.post.call_args.args[1]["action"], "preview")

    def test_mismatch_and_changed_response_stop(self):
        self.path.write_text(json.dumps(PROBLEM), encoding="utf-8")
        for response in (preview(PROPOSAL), dict(preview(PROBLEM), digest="0" * 64)):
            self.client.post.side_effect = [response]
            with self.assertRaises(ValueError):
                self.command("import", str(self.path), "preview", "import")
        self.client.post.side_effect = [preview(PROBLEM), preview(PROPOSAL)]
        with self.assertRaises(ValueError):
            self.command("export 14", "Rook", str(self.path.with_name("new.json")), "export")
        self.assertFalse(self.path.with_name("new.json").exists())

    def test_export_requires_consent_and_no_overwrite(self):
        self.client.post.return_value = preview(PROPOSAL)
        self.command("export 14", "Kite", str(self.path), "yes")
        self.client.post.assert_called_once()
        self.assertEqual(self.client.post.call_args.args[1], dict(action="prepare", credit="Kite", task=14, version=8))
        self.assertFalse(self.path.exists())
        self.command("export 14", "Kite", str(self.path), "export")
        self.assertEqual(json.loads(self.path.read_bytes()), PROPOSAL)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), preview(PROPOSAL)["digest"])
        self.assertEqual(self.client.post.call_args.args[1], dict(action="send", credit="Kite", task=14,
                         version=8, consent=True, digest=preview(PROPOSAL)["digest"]))
        self.client.post.reset_mock()
        with self.assertRaises(ValueError):
            self.command("export 14", "Kite", str(self.path), "export")
        self.client.post.assert_not_called()

    def test_fresh_task_version_evidence_and_private_opt_in(self):
        self.command("submit 14", "observation", "Seen", "Measured", "submit")
        self.client.post.assert_called_once_with("tasks/14/", dict(action="submit", version=8, kind="observation",
                                                        summary="Seen", evidence="Measured"))
        self.command("recall", "signs")
        self.client.post.assert_called_with("memory/", dict(action="recall", query="signs", private=False))
        self.command("recall-private", "signs")
        self.client.post.assert_called_with("memory/", dict(action="recall", query="signs", private=True))

    def test_terminal_escapes_unsafe_text(self):
        sc._show({"text": "\x1b[2J\x9b\u202e"})
        for char in "\x1b\x9b\u202e":
            self.assertNotIn(char, self.out.getvalue())

    def test_chat_pages_and_exact_context(self):
        unsafe = dict(MESSAGE, id=22, author="reader\x1b", replyTo=21, body="Yes\n\u202e")
        self.client.get.return_value = dict(CHAT, messages=[MESSAGE, unsafe])
        self.command("chat")
        self.client.get.assert_called_once_with("messages/")
        screen = self.out.getvalue()
        self.assertIn("task 14, reply to 21", screen)
        self.assertIn("chat before 21", screen)
        self.assertIn("chat after 22", screen)
        self.assertNotIn("\x1b", screen)
        self.assertNotIn("\u202e", screen)
        self.client.post.return_value = CHAT
        for line, field, ident in (("chat before 22", "before", 22), ("chat after 20", "after", 20),
                                    ("chat 21", "message_id", 21)):
            self.command(line)
            self.client.post.assert_called_with("messages/", {"action": "list", field: ident})
        self.client.post.reset_mock()
        for line in ("chat before -1", "chat after 0", "chat before 1 after 2", "reply", "reply 1e1", "note 4 5"):
            with self.assertRaises(ValueError):
                self.command(line)
        self.client.post.assert_not_called()

    def test_message_consent_and_destination(self):
        self.command("say", "Check tonight?", "")
        self.client.post.assert_not_called()
        self.assertIn("Everyone in this workspace", self.out.getvalue())
        self.command("say", "Check tonight?", "say")
        self.command("say 14", "I am here", "say")
        first, second = [call.args[1] for call in self.client.post.call_args_list]
        self.assertEqual(set(first), {"action", "message", "ticket"})
        self.assertEqual(second["task"], 14)
        self.assertEqual(UUID(first["ticket"]).version, 4)
        self.assertNotEqual(first["ticket"], second["ticket"])
        self.client.post.side_effect = [CHAT, {"message": dict(MESSAGE, id=22, replyTo=21)}]
        self.command("reply 21", "At dusk", "reply")
        route, data = self.client.post.call_args.args
        self.assertEqual((route, data["message"], data["replyTo"]), ("messages/", "At dusk", 21))
        self.assertNotIn("task", data)
        self.assertIn(MESSAGE["body"], self.out.getvalue())

    def test_mismatched_message_and_cancelled_handoff_stop_before_writing(self):
        self.client.get.return_value = {"workspace": {"version": 3}}
        self.client.post.return_value = CHAT
        for command in ("reply 22", "new 22"):
            with self.assertRaises(ValueError):
                self.command(command)
            self.client.post.assert_called_once_with("messages/", {"action": "list", "message_id": 22})
            self.client.post.reset_mock()
        self.client.get.return_value = {"task": TASK}
        self.command("handoff 14", "reader", "")
        self.client.post.assert_not_called()

    def test_personal_drafts_and_list_only(self):
        self.command("note", "Private thought", "say")
        self.client.post.assert_not_called()
        self.client.post.return_value = {"note": {"shared": False, "mine": True, "id": 6}}
        self.assertEqual(self.command("note", "Private thought", "note"), {"private_note": 6})
        self.client.post.assert_called_once_with("memory/", {"action": "create", "body": "Private thought"})
        self.assertIn("Private to your account", self.out.getvalue())
        self.client.post.return_value = {"notes": [], "more": False}
        self.command("notes")
        self.client.post.assert_called_with("memory/", {"action": "list", "filter": "personal", "offset": 0})
        self.command("notes 30")
        self.client.post.assert_called_with("memory/", {"action": "list", "filter": "personal", "offset": 30})
        self.client.post.return_value = {"note": {"shared": True, "mine": True, "id": 7}}
        with self.assertRaisesRegex(ValueError, "privacy"):
            self.command("note", "Private thought", "note")

    def test_link_from_chat_handoff_and_task_note_remain_separate(self):
        client = sc.SparkClient()
        answers = [
            "chat", "new 21", "Sign", "Check at dusk", "new", "handoff 14", "reader", "handoff",
            "note 14", "Personal draft", "note", "say 14", "Please measure", "say", "quit",
        ]
        replies = [
            CHAT, {"workspace": {"version": 3}}, session("maker"), CHAT, {"task": TASK},
            {"task": TASK}, {"task": dict(TASK, assignee="reader")},
            {"task": TASK}, {"note": dict(id=9, task=14, shared=False, mine=True)},
            {"task": TASK}, {"message": dict(MESSAGE, id=22)},
        ]
        with (patch.object(sc.HTTPHandler, "http_open", side_effect=[Response(r) for r in replies]) as wire,
              patch("builtins.input", side_effect=answers)):
            sc._terminal(client)
        writes = [(c.args[0].selector, json.loads(c.args[0].data)) for c in wire.call_args_list if c.args[0].data]
        self.assertEqual(writes[:4], [
            ("/api/v1/messages/", {"action": "list", "message_id": 21}),
            ("/api/v1/tasks/", {"title": "Sign", "criteria": "Check at dusk", "message_id": 21, "version": 3}),
            ("/api/v1/tasks/14/", {"action": "handoff", "username": "reader", "version": 8}),
            ("/api/v1/memory/", {"action": "create", "task": 14, "body": "Personal draft"}),
        ])
        self.assertEqual(writes[4][0], "/api/v1/messages/")
        self.assertEqual(writes[4][1]["message"], "Please measure")
        self.assertEqual([path for path, data in writes if "Personal draft" in str(data)], ["/api/v1/memory/"])
        self.assertEqual(len(writes), 5)

    def test_invite_once_then_access_by_correct_id(self):
        self.command("invite", "")
        self.client.post.assert_not_called()
        self.client.post.return_value = {"id": 3, "expires": "tomorrow", "code": "synthetic-ticket"}
        self.assertIsNone(self.command("invite", "invite"))
        route, posted = self.client.post.call_args.args
        self.assertEqual((route, posted["action"], UUID(posted["ticket"]).version), ("team/", "invite", 4))
        self.assertEqual(self.out.getvalue().count("synthetic-ticket"), 1)
        self.client.get.return_value = {"members": [{"id": 4, "username": "maker"}], "invitations": [{"id": 3}]}
        self.client.post.reset_mock()
        self.client.post.return_value = {"ok": True}
        with self.assertRaises(ValueError):
            self.command("revoke 4", "revoke")
        self.command("suspend 4", "")
        self.client.post.assert_not_called()
        for action, ident in (("suspend", 4), ("reactivate", 4), ("revoke", 3)):
            self.command(f"{action} {ident}", action)
            self.client.post.assert_called_with("team/", dict(action=action, id=ident))
        self.assertEqual(self.out.getvalue().count("synthetic-ticket"), 1)

    def test_stale_command_does_not_retry_or_lose_the_session(self):
        self.client.post.side_effect = sc.SparkError(409, "Check the latest version")
        with patch("builtins.input", side_effect=["claim 14", "claim", "show 14", "quit"]):
            sc._terminal(self.client)
        self.client.post.assert_called_once_with("tasks/14/", dict(action="claim", version=8))
        self.assertEqual(self.client.get.call_count, 2)
        self.assertIn("HTTP 409", self.out.getvalue())

    def test_no_piped_approval_or_plaintext_fallback(self):
        with (patch.object(sys, "argv", ["spark_client.py"]), patch.object(sys, "stderr", StringIO()),
              patch.object(sys.stdin, "isatty", return_value=False), self.assertRaises(SystemExit)):
            sc.main()
        self.client.get.return_value = session()
        with (patch.object(sc, "SparkClient", return_value=self.client),
              patch.object(sys, "argv", ["spark_client.py"]),
              patch.object(sys.stdin, "isatty", return_value=True),
              patch.object(sys.stdout, "isatty", return_value=True),
              patch("builtins.input", return_value="owner"),
              patch.object(sc.getpass, "getpass", side_effect=sc.getpass.GetPassWarning("No echo control"))):
            self.assertEqual(sc.main(), 1)
        self.client.login.assert_not_called()

    def test_setup_interactive_and_cleanup(self):
        self.client.get.side_effect = [session(), {"tasks": []}]
        with (patch.object(sc, "SparkClient", return_value=self.client),
              patch.object(sys, "argv", ["spark_client.py", "--setup"]),
              patch.object(sys.stdin, "isatty", return_value=True),
              patch.object(sys.stdout, "isatty", return_value=True),
              patch("builtins.input", side_effect=["Board", "owner", "tasks", "quit"]),
              patch.object(sc.getpass, "getpass", side_effect=["hidden-value", "hidden-value"])):
            self.assertEqual(sc.main(), 0)
        self.client.setup.assert_called_once_with("Board", "owner", "hidden-value")
        self.client.logout.assert_called_once()
        self.assertNotIn("hidden-value", self.out.getvalue())

    def test_import_claim_submit_export_recall_through_http_interface(self):
        self.path.write_text(json.dumps(PROBLEM), encoding="utf-8")
        target = self.folder / "answer.json"
        opened = dict(TASK, version=1, state="open", assignee=None)
        claimed = dict(TASK, version=2)
        submitted = dict(TASK, version=3, state="review")
        answers = [
            "maker", "import", str(self.path), "preview", "import",
            "claim 14", "claim", "submit 14", PROPOSAL["kind"], PROPOSAL["summary"], PROPOSAL["evidence"], "submit",
            "export 14", "Kite", str(target), "export", "recall", "#14", "quit",
        ]
        replies = [
            session(), session("maker", "b"), preview(PROBLEM), {"task": opened},
            {"task": opened}, {"task": claimed}, {"task": claimed}, {"task": submitted},
            {"task": submitted}, preview(PROPOSAL), preview(PROPOSAL),
            {"graph": [{"title": "Synthetic local match"}], "chimera": []}, session(),
        ]
        with (patch.object(sc.HTTPHandler, "http_open", side_effect=[Response(r) for r in replies]) as wire,
              patch.object(sys, "argv", ["spark_client.py"]),
              patch.object(sys.stdin, "isatty", return_value=True),
              patch.object(sys.stdout, "isatty", return_value=True),
              patch("builtins.input", side_effect=answers),
              patch.object(sc.getpass, "getpass", return_value="hidden-value")):
            self.assertEqual(sc.main(), 0)
        bodies = [json.loads(c.args[0].data) for c in wire.call_args_list
                  if c.args[0].get_header("Content-type") == "application/json"]
        self.assertEqual([body["action"] for body in bodies],
                         ["preview", "receive", "claim", "submit", "prepare", "send", "recall"])
        self.assertEqual([body["version"] for body in bodies if "version" in body], [1, 2, 3, 3])
        self.assertEqual(bodies[3]["evidence"], PROPOSAL["evidence"])
        self.assertEqual(json.loads(target.read_bytes()), PROPOSAL)
        self.assertIn("Synthetic local match", self.out.getvalue())
        self.assertNotIn("hidden-value", self.out.getvalue())


if __name__ == "__main__":
    unittest.main()
