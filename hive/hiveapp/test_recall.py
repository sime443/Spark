"""Memory search exercises the same local policies through both HTTP surfaces."""
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils.timezone import now

from . import recall_local
from .models import Agent, AgentRun, Brick, ExchangeReceipt, NotebookEntry
from .workspace import build_id


class MemoryRankers(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.reader = users.create_user("reader", password=uuid4().hex)
        self.writer = users.create_user("writer", password=uuid4().hex)
        self.client.force_login(self.reader)
        self.root = self.share("How should we finish the sign?")
        self.first = self.share("Check the glare at dusk.", self.root)
        self.other = self.share("Matte paint helped.", self.root)
        self.last = self.share("Dusk survey postponed.")

    def share(self, body, parent=None, **extra):
        return NotebookEntry.objects.create(author=self.writer, body=body, shared=now(),
                                            reply_to=parent, **extra)

    def search(self, query="glare at dusk", private=False, api=False):
        if api:
            response = self.client.post("/api/v1/memory/", {
                "action": "recall", "query": query, "private": private,
            }, content_type="application/json")
        else:
            response = self.client.post("/notebook/recall/", {
                "query": query, "includePrivate": "yes" if private else "no",
            })
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_examples_replace_the_actual_display_independently(self):
        default = self.search()
        self.assertEqual([x["body"] for x in default["graph"]], [self.first.body, self.last.body])
        self.assertEqual([x["body"] for x in default["chimera"]], [self.root.body])
        with patch.object(recall_local, "GRAPH", recall_local.phrase_only):
            phrase = self.search()
            self.assertEqual([x["body"] for x in phrase["graph"]], [self.first.body])
            # The partial match is no longer a duplicate of a Graph hit.
            self.assertEqual(phrase["chimera"], [*default["chimera"], {
                **default["graph"][1], "why": "A different match to the same words. Compare the circumstances.",
            }])
            self.assertIn("local Graph", phrase["graph"][0]["why"])
        with patch.object(recall_local, "CHIMERA", recall_local.sibling_replies):
            sibling = self.search(api=True)
            self.assertEqual(sibling["graph"], default["graph"])
            self.assertEqual([x["body"] for x in sibling["chimera"]], [self.other.body])
            self.assertIn("local Chimera", sibling["chimera"][0]["why"])
            self.assertEqual(sibling, self.search())

    def test_empty_choices_stand_but_exact_references_bypass_rankers(self):
        with patch.object(recall_local, "CHIMERA", return_value=[]) as chimera:
            self.assertEqual(self.search()["chimera"], [])
            chimera.reset_mock()
            with patch.object(recall_local, "GRAPH", return_value=[]) as graph:
                self.assertEqual(self.search()["graph"], [])
                graph.assert_called_once()
                graph.reset_mock()
                exact = self.search(f"note {self.first.pk}")
                self.assertEqual(exact["graph"][0]["why"], "Direct reference")
                self.assertEqual(exact["chimera"][0]["body"], self.root.body)
                graph.assert_not_called()
                chimera.assert_not_called()

    def test_custom_source_keeps_import_credit_and_never_claims_an_exact_match(self):
        task = Brick.objects.create(parent_id=build_id(), creator=self.writer, title="Door hinges")
        packet = ExchangeReceipt.objects.create(packet_id=uuid4(), type="problem", direction="received",
                                                actor=self.writer, credit="Workshop", brick=task, version=1)

        def custom(query):
            return [s.id for s in query.sources if "hinges" in s.text]

        with patch.object(recall_local, "GRAPH", custom):
            hit = self.search()["graph"][0]
            self.assertEqual((hit["kind"], hit["id"], hit["author"]), ("task", task.pk, "writer"))
            self.assertEqual(hit["origin"], {"id": str(packet.packet_id), "verified": False, "credit": "Workshop"})
            self.assertIn("unverified", hit["label"])
            self.assertNotIn("Exact", hit["why"])

    @patch("hiveapp.recall.WINDOW", 2)
    def test_clipped_parents_stay_absent_until_an_authorized_reference(self):
        seen = []

        def custom(query):
            seen.append([(s.id, s.text, s.parent) for s in query.sources])
            return [query.sources[-1].id]

        with patch.object(recall_local, "GRAPH", custom):
            self.assertEqual(self.search()["replies"], 0)
            self.assertEqual(seen[-1], [(1, self.other.body, None), (2, self.last.body, None)])
            mixed = self.search(f"note {self.root.pk} dusk")
            self.assertEqual(mixed["replies"], 1)
            self.assertEqual(seen[-1], [(1, self.root.body, None), (2, self.other.body, 1),
                                        (3, self.last.body, None)])
            self.assertEqual([x["body"] for x in mixed["graph"]], [self.root.body, self.last.body])

    def test_alternatives_still_drop_repeated_text_and_stop_at_three(self):
        self.share(self.first.body.upper())
        self.share("Another suggestion")
        self.share("One too many")
        with patch.multiple(recall_local, GRAPH=lambda q: [2], CHIMERA=lambda q: [5, 3, 4, 6, 7]):
            result = self.search()
            self.assertEqual([x["body"] for x in result["chimera"]],
                             [self.other.body, self.last.body, "Another suggestion"])

    def test_rankers_receive_only_the_new_visible_snapshot(self):
        NotebookEntry.objects.create(author=self.reader, body="personal")
        NotebookEntry.objects.create(author=self.writer, body="private elsewhere")
        self.share("separate", task=Brick.objects.create(title="Separate workspace"))
        self.share("hidden", task=Brick.objects.create(parent_id=build_id(), title="Archive", archived_at=now()))
        task = Brick.objects.create(parent_id=build_id(), title="Display")
        helper = Agent.objects.create(account=get_user_model().objects.create_user("helper"),
                                      sponsor=self.writer, name="Guide", provider="manual")
        brief = dict(agent=helper, task=task, version=1, requester=self.reader,
                     prompt="private prompt", context="private context")
        AgentRun.objects.create(**brief, status="draft", reply="private draft")
        AgentRun.objects.create(**brief, status="proposed", shared=now(), reply="published")
        seen = []

        def inspect(query):
            seen.append({s.text for s in query.sources})
            return query.baseline

        public = {self.root.body, self.first.body, self.other.body, self.last.body, "Display\n", "published"}
        with patch.multiple(recall_local, GRAPH=inspect, CHIMERA=inspect):
            self.search(private=True, api=True)
            self.search()
            self.client.force_login(self.writer)
            withdrawal = self.client.post("/notebook/", {"action": "withdraw", "id": self.root.pk, "version": 1})
            self.assertEqual(withdrawal.status_code, 200)
            self.client.force_login(self.reader)
            self.assertEqual(self.search()["replies"], 0)
        self.assertEqual(seen, [public | {"personal"}] * 2 + [public] * 2 + [public - {self.root.body}] * 2)

    def test_bad_output_and_exceptions_fall_back_per_ranker_without_leaking(self):
        default = self.search()
        with patch.object(recall_local, "CHIMERA", return_value=[{"text": "invented"}]):
            self.assertEqual(self.search(api=True), {**default, "fallback": ["chimera"]})
            with patch.object(recall_local, "GRAPH", recall_local.phrase_only):
                result = self.search()
                self.assertEqual(result["fallback"], ["chimera"])
                self.assertEqual([x["body"] for x in result["graph"]], [self.first.body])
            with patch.object(recall_local, "GRAPH", side_effect=RuntimeError("private diagnostic")):
                self.assertEqual(self.search(), {**default, "fallback": ["graph", "chimera"]})
                empty = self.search("unmatched")
                self.assertEqual(empty["fallback"], ["graph"])
                self.assertEqual(empty["graph"], [])
                self.assertNotIn("private diagnostic", str(empty))

    def test_requests_cannot_choose_rankers(self):
        request = {"action": "recall", "query": "glare at dusk", "graph": "phrase_only"}
        self.assertEqual(self.client.post("/api/v1/memory/", request, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post("/notebook/recall/", request).json(), self.search())
