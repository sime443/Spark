"""Offline contract tests. No real provider, listener or GPU required."""
from dataclasses import FrozenInstanceError, replace
import json
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.test import SimpleTestCase, TestCase

from . import agent_transport, agent_work, work
from .models import Agent, AgentRun, Brick
from .nectar import build_id
from .providers import (
    ComputeCapabilities, ComputeRequest, InferenceCapabilities, InferenceRequest, matching_compute, propose_once,
)


class OfflineProvider:
    """Deliberately unavailable to workspace members."""

    def __init__(self, answer="Try a second meter.", limits=InferenceCapabilities()):
        self.capabilities = limits
        self.answer = answer
        self.calls = []

    def propose(self, request):
        self.calls.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class ProviderTests(SimpleTestCase):
    def test_request_has_no_authority_and_hides_its_content(self):
        request = InferenceRequest("Private question", "Private excerpt")
        self.assertNotIn("Private", repr(request))
        with self.assertRaises(FrozenInstanceError):
            request.excerpt = "New context"
        with self.assertRaises(TypeError):
            InferenceRequest("Q", url="https://other.invalid/")
        self.assertIsNone(propose_once(request))

    def test_validate_brief_and_generation_limits(self):
        request = InferenceRequest("q" * 2000, "x" * 6000, 1500)
        self.assertTrue(InferenceCapabilities().supports(request))
        for changes in [
            {"question": ""}, {"question": " \t"}, {"question": "q" * 2001}, {"question": ["Q"]},
            {"excerpt": "x" * 6001}, {"excerpt": "\x00"}, {"excerpt": "\ud800"}, {"excerpt": None},
            {"max_output_tokens": True}, {"max_output_tokens": 0}, {"max_output_tokens": 1501},
        ]:
            with self.subTest(field=next(iter(changes))), self.assertRaises(ValueError):
                replace(request, **changes)

    def test_capability_mismatch_never_sends_or_truncates(self):
        provider = OfflineProvider(limits=InferenceCapabilities(3, 0, 10))
        for request in [
            InferenceRequest("Long", "", 10), InferenceRequest("Q", "x", 10),
            InferenceRequest("Q", "", 11), ComputeRequest(1, 16, 5),
        ]:
            self.assertIsNone(propose_once(request, provider=provider))
        self.assertFalse(provider.calls)
        fits = InferenceRequest("Q?", "", 10)
        self.assertEqual(propose_once(fits, provider=provider), provider.answer)
        self.assertEqual(provider.calls, [fits])

    def test_invalid_responses_and_errors_fail_once(self):
        request = InferenceRequest("Question")
        for answer in [
            "   ", "a\x00b", "\ud800", "x" * 8001, None, {"tool_calls": ["example"]},
            RuntimeError("private diagnostic"),
        ]:
            provider = OfflineProvider(answer)
            self.assertIsNone(propose_once(request, provider=provider))
            self.assertEqual(provider.calls, [request])
        self.assertEqual(propose_once(request, provider=OfflineProvider("  Unicode ✓  ")), "Unicode ✓")

    @patch.dict(os.environ, SPARK_AGENT_LOCAL_URL="http://127.0.0.1:1234/v1", SPARK_AGENT_LOCAL_MODEL="tiny",
                SPARK_AGENT_LOCAL_KEY="fixture-value-only")
    def test_manual_unconfigured_stale_and_invalid_sends_never_reach_adapter(self):
        routes = agent_transport.routes()
        local = routes["local"]
        with patch.object(agent_transport, "_bind_provider") as adapter:
            for route in [routes["manual"], replace(local, url="http://other.invalid/v1"), replace(local, key="")]:
                self.assertIsNone(agent_transport.complete(route, "Q", ""))
            self.assertIsNone(agent_transport.complete(local, "Q", "x" * 6001))
            with patch.dict(os.environ, SPARK_AGENT_LOCAL_MODEL="changed"):
                self.assertIsNone(agent_transport.complete(local, "Q", ""))
            adapter.assert_not_called()

    @patch.dict(os.environ, SPARK_AGENT_LOCAL_URL="http://127.0.0.1:1234/v1", SPARK_AGENT_LOCAL_MODEL="tiny",
                SPARK_AGENT_LOCAL_KEY="fixture-value-only")
    def test_adapter_setup_failure_and_echoed_key_are_private(self):
        route = agent_transport.routes()["local"]
        with patch.object(agent_transport, "_bind_provider", side_effect=RuntimeError("private diagnostic")):
            self.assertIsNone(agent_transport.complete(route, "Q", ""))
        with patch.object(agent_transport, "_bind_provider", return_value=OfflineProvider("echo " + route.key)):
            self.assertIsNone(agent_transport.complete(route, "Q", ""))

    @patch.dict(os.environ, SPARK_AGENT_LOCAL_URL="http://127.0.0.1:1234/v1", SPARK_AGENT_LOCAL_MODEL="tiny",
                SPARK_AGENT_LOCAL_KEY="")
    def test_chat_adapter_rejects_ambiguous_responses(self):
        route = agent_transport.routes()["local"]
        choice = {"message": {"role": "assistant", "content": "Answer"}}
        with patch.object(agent_transport.http.client, "HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = json.dumps({"choices": [choice, choice]}).encode()
            self.assertIsNone(agent_transport.complete(route, "Q", ""))
            connection.return_value.request.assert_called_once()

    def test_compute_is_local_matching_only_and_requires_per_device_memory(self):
        request = ComputeRequest(gpu_count=2, memory_gib_per_gpu=16, minutes=30)
        self.assertEqual(matching_compute(request), ())
        providers = {
            "one": ComputeCapabilities(1, 48, 60),
            "pooled": ComputeCapabilities(4, 8, 60),
            "short": ComputeCapabilities(2, 16, 29),
            "fits": ComputeCapabilities(2, 16, 30),
            "larger": ComputeCapabilities(4, 24, 45),
            "text": InferenceCapabilities(),
        }
        self.assertEqual(matching_compute(request, providers), ("fits", "larger"))
        self.assertEqual(matching_compute(InferenceRequest("Q"), providers), ())
        with self.assertRaises(TypeError):
            ComputeRequest(1, 16, 10, command="example")

    def test_reject_invalid_resource_counts_and_capabilities(self):
        for cls in (ComputeRequest, ComputeCapabilities, InferenceCapabilities):
            for invalid in [True, -1, 1.5, "1", None]:
                with self.subTest(cls=cls, invalid=invalid), self.assertRaises(ValueError):
                    cls(2, invalid, 30)
            with self.assertRaises(ValueError):
                cls(2, 16, 0)


class ApprovedProviderTests(TestCase):
    @patch.dict(os.environ, SPARK_AGENT_REMOTE_URL="https://test.invalid/v1", SPARK_AGENT_REMOTE_MODEL="demo",
                SPARK_AGENT_REMOTE_KEY="fixture-value-only")
    def test_alternate_provider_receives_only_the_approved_brief_once(self):
        users = get_user_model().objects
        requester = users.create_user("Maker", password="for-test-only")
        sponsor = users.create_user("Sponsor", password="for-test-only")
        task = Brick.objects.create(parent_id=build_id(), creator=requester, title="Private task")
        provider = OfflineProvider()

        def act(actor, action, **fields):
            data = QueryDict(mutable=True)
            data.update({"action": action, "version": str(task.version), **fields})
            agent_work.act(actor, task.pk, data)

        with patch.object(agent_transport, "_bind_provider", return_value=provider) as bind:
            act(sponsor, "register", name="Test", provider="remote")
            act(requester, "request", agent=str(Agent.objects.get().pk), prompt="How?", context="One line.",
                consent="yes", remote="yes")
            run = AgentRun.objects.get()
            with self.assertRaises(work.WorkError):
                act(sponsor, "dispatch", run=str(run.pk), consent="yes")
            bind.assert_not_called()
            act(sponsor, "dispatch", run=str(run.pk), consent="yes", remote="yes")
            with self.assertRaises(work.WorkError):
                act(sponsor, "dispatch", run=str(run.pk), consent="yes", remote="yes")
            bind.assert_called_once_with(agent_transport.routes()["remote"])
        self.assertEqual(provider.calls, [InferenceRequest("How?", "One line.")])
        run.refresh_from_db()
        self.assertEqual((run.status, run.reply), ("draft", provider.answer))
