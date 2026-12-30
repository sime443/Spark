"""Wire tests with disposable SQLite records and an ephemeral HTTP peer on 127.0.0.1 only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
import json
import os
from queue import Queue
from secrets import token_urlsafe
from socketserver import TCPServer, ThreadingMixIn
from threading import Event, Thread
from unittest.mock import patch
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connections
from django.test import TransactionTestCase
from django.utils import timezone

from .agent_transport import INSTRUCTIONS
from .models import Activity, AgentRun, Attachment, Brick, NotebookEntry
from .nectar import PROJECT_KEY
from .test_release_journey import Inputs, browser


QUESTION = "Does the evidence rule out drift?"
EXCERPT = 'Meter A read "3.2".\nMeter B read 3.2 ± 0.1.'
ANSWER = "Check both meters against the same reference."


class Stub(ThreadingMixIn, TCPServer):
    """TCPServer avoids reverse DNS lookup when binding the test port."""


class Completions(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_POST(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= 65536:
            self.send_error(400)
            return
        raw = self.rfile.read(size)
        self.server.calls.put((self.path, {k.lower(): v for k, v in self.headers.items()}, raw))
        if not self.server.release.wait(timeout=10):
            self.send_error(504)
            return
        payload = self.server.body
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@contextmanager
def loopback():
    with Stub(("127.0.0.1", 0), Completions) as server:
        server.calls = Queue()
        server.release = Event()
        server.release.set()
        server.status = 200
        server.body = json.dumps({
            "choices": [{"message": {"role": "assistant", "content": ANSWER}, "finish_reason": "stop"}],
        }).encode()
        listener = Thread(target=server.serve_forever, args=(0.02,))
        listener.start()
        try:
            yield server
        finally:
            server.release.set()
            server.shutdown()
            listener.join()


class LoopbackTests(TransactionTestCase):
    def setUp(self):
        self.stub = self.enterContext(loopback())
        self.host = "127.0.0.1:" + str(self.stub.server_address[1])
        self.key = token_urlsafe(24)
        self.enterContext(patch.dict(os.environ, {
            "SPARK_AGENT_LOCAL_URL": f"http://{self.host}/v1/chat/completions",
            "SPARK_AGENT_LOCAL_MODEL": "wire-test",
            "SPARK_AGENT_LOCAL_KEY": self.key,
            "SPARK_AGENT_REMOTE_URL": "",
        }))
        root, _ = Brick.objects.get_or_create(creation_key=PROJECT_KEY,
                                             defaults={"state": "group", "title": "Synthetic root"})
        self.task = Brick.objects.create(parent=root, title="Unapproved title", criteria="Unapproved criteria")
        self.path = f"/tasks/{self.task.pk}/agents/"
        users = get_user_model().objects
        self.maker = users.create_user("test-requester", password=token_urlsafe(24), is_staff=True)
        self.guide = users.create_user("test-sponsor", password=token_urlsafe(24))
        self.requester = self.session(self.maker)
        self.sponsor = self.session(self.guide)

    @staticmethod
    def session(user):
        client = browser()  # CSRF checks enabled
        client.force_login(user)
        token = Inputs(client.get("/")).values["csrfmiddlewaretoken"]
        return client, token

    def post(self, session, action, *, expected=200, **fields):
        client, token = session
        payload = {"action": action, "version": self.task.version, **fields}
        response = client.post(self.path, urlencode(payload), content_type="application/x-www-form-urlencoded",
                               HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, expected, action)
        self.assertNotContains(response, self.key, status_code=expected)
        return response.json()

    def request_run(self, name="Meter", provider="local"):
        listing = self.post(self.sponsor, "register", name=name, provider=provider)
        agent = next(item for item in listing["agents"] if item["name"] == name)
        return self.post(self.requester, "request", agent=agent["id"], prompt=QUESTION,
                         context=EXCERPT, consent="yes")["runs"][0]["id"]

    def dispatch(self, run, session=None, expected=200):
        return self.post(session or self.sponsor, "dispatch", run=run, consent="yes", expected=expected)

    def test_only_the_approved_brief_crosses_the_wire(self):
        Activity.objects.create(brick=self.task, actor=self.maker, text="Unapproved discussion")
        NotebookEntry.objects.create(task=self.task, author=self.maker, body="Private requester memory")
        NotebookEntry.objects.create(task=self.task, author=self.guide, body="Private sponsor memory")
        NotebookEntry.objects.create(task=self.task, author=self.maker, body="Shared memory", shared=timezone.now())
        Attachment.objects.create(brick=self.task, author=self.maker, png=b"Unapproved attachment")
        run = self.request_run()
        client, token = self.sponsor
        approve = {"action": "dispatch", "run": run, "consent": "yes", "version": self.task.version}
        self.assertEqual(client.post(self.path, approve).status_code, 403)
        upload = SimpleUploadedFile("extra.txt", b"Unexpected upload")
        self.assertEqual(client.post(self.path, {**approve, "file": upload}, HTTP_X_CSRFTOKEN=token).status_code, 400)
        self.post(self.sponsor, "dispatch", run=run, expected=403)
        self.dispatch(run, self.requester, expected=403)
        self.assertTrue(self.stub.calls.empty())

        draft = self.dispatch(run)["runs"][0]
        self.assertEqual((draft["status"], draft["reply"]), ("draft", ANSWER))
        path, headers, raw = self.stub.calls.get_nowait()
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["host"], self.host)
        self.assertEqual(headers["authorization"], "Bearer " + self.key)
        self.assertEqual(headers["content-type"], "application/json")
        self.assertEqual(int(headers["content-length"]), len(raw))
        self.assertFalse(set(headers) - {"host", "authorization", "accept", "accept-encoding",
                                        "content-type", "content-length", "connection"})
        expected = json.dumps({"question": QUESTION, "excerpt": EXCERPT}, ensure_ascii=False, indent=2)
        self.assertEqual(json.loads(raw), {
            "model": "wire-test", "stream": False, "max_tokens": 1500,
            "messages": [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": expected}],
        })
        self.dispatch(run, expected=409)
        self.assertNotContains(self.requester[0].get(self.path), ANSWER)
        self.post(self.requester, "share", run=run, expected=403)
        self.post(self.sponsor, "share", run=run)
        decision = {"run": run, "decision": "used", "note": "Rechecked the reference."}
        self.post(self.sponsor, "decide", expected=403, **decision)
        result = self.post(self.requester, "decide", **decision)["runs"][0]
        self.assertEqual(result["status"], "used")
        self.assertTrue(self.stub.calls.empty())
        self.task.refresh_from_db()
        self.assertEqual((self.task.state, self.task.version), ("open", 1))

    def test_stale_brief_can_only_be_cancelled(self):
        run = self.request_run()
        client, token = self.requester
        change = client.post(f"/tasks/{self.task.pk}/act/", {"action": "claim", "version": self.task.version},
                             HTTP_X_CSRFTOKEN=token)
        self.assertEqual(change.status_code, 302)
        self.dispatch(run, expected=409)
        self.task.refresh_from_db()
        self.dispatch(run, expected=409)
        result = self.post(self.requester, "cancel", run=run)["runs"][0]
        self.assertEqual(result["status"], "cancelled")
        self.assertIsNone(result["dispatched"])
        self.assertTrue(self.stub.calls.empty())

    def test_provider_error_records_failure_without_echo_or_retry(self):
        self.stub.status = 503
        self.stub.body = b'{"error":"Private diagnostics"}'
        run = self.request_run()
        result = self.dispatch(run)
        self.assertNotIn("Private diagnostics", str(result))
        failed = result["runs"][0]
        self.assertEqual((failed["status"], failed["reply"], failed["actions"]), ("failed", "", []))
        self.assertTrue(failed["failed"])
        self.dispatch(run, expected=409)
        self.assertEqual(self.stub.calls.qsize(), 1)

    def test_failed_reservation_releases_capacity_before_any_network_call(self):
        run = self.request_run()
        with patch.object(AgentRun, "save", side_effect=IntegrityError):
            self.dispatch(run, expected=409)
            self.dispatch(run, expected=409)
        self.assertTrue(self.stub.calls.empty())
        self.assertIsNone(AgentRun.objects.get(pk=run).dispatched)
        self.assertEqual(self.dispatch(run)["runs"][0]["status"], "draft")
        self.assertEqual(self.stub.calls.qsize(), 1)

    def test_slow_provider_caps_network_calls_while_manual_work_and_cancellation_continue(self):
        first, second, third = [self.request_run(name) for name in ("One", "Two", "Three")]
        sessions = [self.session(self.guide), self.session(self.guide)]

        def send(run, session):
            try:
                self.dispatch(run, session)
            finally:
                connections.close_all()

        self.stub.release.clear()
        with ThreadPoolExecutor(max_workers=2) as workers:
            requests = [workers.submit(send, run, session) for run, session in zip((first, second), sessions)]
            try:
                self.stub.calls.get(timeout=5)
                self.stub.calls.get(timeout=5)
                # Both HTTP calls are still waiting. The third must return without queuing.
                busy = self.dispatch(third, expected=429)
                self.assertIn("still pending", busy["error"])
                self.assertIn("try again", busy["error"])
                self.post(self.requester, "cancel", run=first)
                self.dispatch(third, expected=429)
                untouched = AgentRun.objects.get(pk=third)
                self.assertEqual((untouched.status, untouched.dispatched), ("requested", None))
                self.assertEqual((untouched.prompt, untouched.context), (QUESTION, EXCERPT))
                manual = self.request_run("By hand", "manual")
                self.assertEqual(self.dispatch(manual)["runs"][0]["status"], "waiting")
                self.assertTrue(self.stub.calls.empty())
            finally:
                self.stub.release.set()
            for job in requests:
                job.result(timeout=5)
        cancelled = AgentRun.objects.get(pk=first)
        self.assertEqual((cancelled.status, cancelled.reply), ("cancelled", ""))
        self.assertEqual(AgentRun.objects.get(pk=second).status, "draft")
        self.dispatch(third)
        self.assertEqual(AgentRun.objects.get(pk=third).status, "draft")
        self.assertEqual(self.stub.calls.qsize(), 1)
