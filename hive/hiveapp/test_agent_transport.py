import json
import os
from unittest import TestCase
from unittest.mock import patch

from . import agent_transport as transport


class TransportTests(TestCase):
    def setUp(self):
        variables = {name: "" for name in os.environ if name.startswith("SPARK_AGENT_")}
        variables.update({
            "SPARK_AGENT_LOCAL_URL": "http://127.0.0.1:1234/v1/chat/completions",
            "SPARK_AGENT_LOCAL_MODEL": "tiny:test",
            "SPARK_AGENT_REMOTE_URL": "https://provider.invalid/v1/chat/completions",
            "SPARK_AGENT_REMOTE_MODEL": "other/test",
            "SPARK_AGENT_REMOTE_KEY": "fixture-value-only",
        })
        self.enterContext(patch.dict(os.environ, variables))
        self.local = self.enterContext(patch.object(transport.http.client, "HTTPConnection"))
        self.remote = self.enterContext(patch.object(transport.http.client, "HTTPSConnection"))
        for connection in [self.local, self.remote]:
            response = connection.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = self.answer()

    @staticmethod
    def answer(**fields):
        message = {"role": "assistant", "content": "Try an independent reading.", **fields}
        return json.dumps({"choices": [{"message": message, "finish_reason": "stop"}]}).encode()

    def test_explicit_destinations_and_private_key(self):
        routes = transport.routes()
        self.assertEqual(list(routes), ["manual", "local", "remote"])
        self.assertNotIn("fixture-value-only", str(routes))
        self.assertIsNone(transport.complete(routes["manual"], "question", ""))
        self.local.assert_not_called()
        self.remote.assert_not_called()
        for url in [
            "http://192.168.1.1/v1", "http://host.invalid/v1", "http://127.0.0.1.host.invalid/v1",
            "http://127.0.0.1:bad/v1", "http://a:b@127.0.0.1/v1", "file:///v1",
            "http://127.0.0.1/v1?q=secret", "http://127.0.0.1/v1#parts",
        ]:
            with self.subTest(url=url), patch.dict(os.environ, SPARK_AGENT_LOCAL_URL=url):
                self.assertNotIn("local", transport.routes())
        for url in ["http://provider.invalid/v1", "https://a@provider.invalid/v1", "https://[::1"]:
            with self.subTest(url=url), patch.dict(os.environ, SPARK_AGENT_REMOTE_URL=url):
                self.assertNotIn("remote", transport.routes())
        with patch.dict(os.environ, SPARK_AGENT_LOCAL_URL="http://[::1]:11434/v1/chat/completions"):
            self.assertIn("local", transport.routes())

    def test_http_request_contains_only_two_messages_and_generation_controls(self):
        route = transport.routes()["local"]
        reply = transport.complete(route, "What if?", "One detail.\nUnicode ✓")
        self.assertEqual(reply, "Try an independent reading.")
        self.remote.assert_not_called()
        self.local.assert_called_once_with("127.0.0.1", 1234, timeout=45)
        method, path, body, headers = self.local.return_value.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
        self.assertNotIn("Authorization", headers)
        self.assertEqual(json.loads(body), {
            "model": "tiny:test", "stream": False, "max_tokens": 1500,
            "messages": [
                {"role": "system", "content": transport.INSTRUCTIONS},
                {"role": "user", "content": transport.brief("What if?", "One detail.\nUnicode ✓")},
            ],
        })
        self.local.return_value.close.assert_called_once()

    def test_authenticated_https_and_redirect_or_timeout_never_retry(self):
        route = transport.routes()["remote"]
        connection = self.remote.return_value
        response = connection.getresponse.return_value.__enter__.return_value
        response.status = 307
        self.assertIsNone(transport.complete(route, "Question", ""))
        self.remote.assert_called_once_with("provider.invalid", None, timeout=45)
        connection.request.assert_called_once()
        headers = connection.request.call_args.args[3]
        self.assertEqual(headers["Authorization"], "Bearer fixture-value-only")
        response.read.assert_not_called()
        self.local.assert_not_called()
        connection.getresponse.side_effect = TimeoutError("do not expose")
        self.assertIsNone(transport.complete(route, "Question", ""))
        self.assertEqual(connection.request.call_count, 2)
        self.assertEqual(connection.close.call_count, 2)

    def test_reject_oversize_malformed_tool_calls_and_echoed_credentials(self):
        route = transport.routes()["remote"]
        response = self.remote.return_value.getresponse.return_value.__enter__.return_value
        for raw in [
            b"x" * (transport.BODY_LIMIT + 1), b"\xff", b"[]", b'{"choices":[]}', b'{"choices":[null]}',
            self.answer(content=""), self.answer(role="tool"), self.answer(content=["not text"]),
            self.answer(content="x" * 8001), self.answer(content="x\x00"), self.answer(content="\ud800"),
            self.answer(tool_calls=[{"function": {"name": "unknown"}}]),
            self.answer(function_call={"name": "unknown"}), self.answer(content="echo fixture-value-only"),
        ]:
            with self.subTest(prefix=raw[:64]):
                response.read.return_value = raw
                self.assertIsNone(transport.complete(route, "Question", ""))
                response.read.assert_called_with(transport.BODY_LIMIT + 1)
