"""Synthetic terminology tests. No checkpoint, saved task rows or network required."""

from unittest import TestCase
from .structured_graph import learning, priority
from .structured_graph.learn_common import Evidence, Vocabulary, rank, root
from .structured_graph.priority_common import rank as previous
from .structured_graph.term_vectors import checked_batch, terms


class LearningTests(TestCase):
    def setUp(self):
        self.titles = {
            1: "Render thumbnails",
            2: "Tune runtime",
            3: "Backup index",
            4: "Compute totals",
            5: "Stream packets",
            6: "Verify exports",
            7: "Archive snapshots",
            8: "Warehouse checkout routine",
            9: "Warehouse invoice",
            10: "Restore compressed storage",
        }
        self.pool = list(range(1, 8))
        self.lists = {"A": [4, 3, 7], "B": [7, 4, 5], "C": [7, 4, 3, 2]}

    def picks(
        self,
        query,
        links=(),
        affinities=None,
        kind="solution",
        method="fusion",
        lists=None,
    ):
        return rank(
            query,
            self.pool,
            self.titles,
            links,
            kind,
            self.lists if lists is None else lists,
            affinities or {},
            learning.POLICIES[method],
        )

    def test_language_learned_from_two_uses_and_removed_with_evidence(self):
        q = "Improve warehouse availability"
        links = [(1, 8), (1, 9)]
        learned = self.picks(q, links)
        self.assertEqual(learned[0]["id"], 1)
        self.assertEqual(learned[0]["signals"], {"uses": 2, "term": "warehouse"})
        self.assertEqual(learned[0]["reason"], "Learned from prior use")
        self.assertEqual(learned, self.picks(q, [(1, 9), (1, 8), (1, 8)]))
        self.assertNotEqual(self.picks(q, [(1, 8), (1, 8)])[0]["id"], 1)
        self.assertNotEqual(self.picks(q)[0]["id"], 1)

    def test_prior_phrase_promotes_a_source_outside_model_window(self):
        result = self.picks("Document compressed storage", [(1, 10), (10, 9), (3, 999)])
        self.assertEqual(result[0]["id"], 1)
        self.assertEqual(result[0]["signals"]["term"], "compressed storage")
        self.assertNotIn("C", result[0]["signals"])
        self.assertTrue(all(r["id"] in self.pool for r in result))
        self.assertEqual(len({r["id"] for r in result}), 3)

    def test_recent_reuse_needs_a_single_source_and_model_support(self):
        query = "Different requirement"
        self.assertEqual(self.picks(query, [(4, 9)])[0]["id"], 4)
        self.assertEqual(self.picks(query, [(4, 9), (1, 9)])[0]["id"], 7)
        self.assertEqual(self.picks(query, [(1, 9)])[0]["id"], 7)

    def test_only_eligible_source_profiles(self):
        q = "Support warehouse checkout"
        self.assertEqual(self.picks(q), self.picks(q, [(10, 8), (2, 99), (9, 9)]))

    def test_shared_family_can_recover_upstream_source(self):
        self.titles[7] = "Review streaming costs"
        self.assertEqual(root("streaming"), root("stream"))
        rows = self.picks("Unexpected measurements", [(5, 7), (4, 8), (4, 9), (1, 9)])
        self.assertEqual([r["id"] for r in rows], [7, 4, 5])
        self.assertEqual(rows[2]["reason"], "Source with shared terminology")

    def test_vector_needs_agreement_for_promotion(self):
        q = "Network delivery"
        idx = terms(q).index("network")
        target = terms(self.titles[5]).index("packets")
        affinities = {5: [[idx, target, 0.30]]}
        links = [(4, 8), (4, 9), (1, 9)]
        rows = self.picks(q, links, affinities)
        self.assertEqual(rows[2]["id"], 5)
        self.assertEqual(rows[2]["signals"]["term"], "network ~ packets")
        self.titles[10] = "Inspect packets"
        raised = self.picks(q, links + [(5, 10)], affinities)
        self.assertEqual(raised[0]["id"], 5)

    def test_source_words_are_distinct_per_title(self):
        self.titles[8] = "Warehouse warehouse warehouse"
        vocab = Vocabulary(
            "warehouse",
            self.pool,
            self.titles,
            [(1, 8), (1, 8)],
            self.lists,
            {},
            self.picks("Check numbers"),
        )
        self.assertEqual(vocab.profiles[1]["warehouse"], 1)

    def test_preserve_exact_duplicates_model_free_and_branch_rankings(self):
        for kind, lists, q in [
            ("solution", self.lists, self.titles[7]),
            (
                "solution",
                {k: v for k, v in self.lists.items() if k != "C"},
                "Review warehouse checkout",
            ),
            ("branch", dict(self.lists, C=[7, 4, 3]), "Review warehouse checkout"),
        ]:
            links = [(1, 8)]
            expected = previous(
                q, self.pool, self.titles, links, kind, lists, priority.choose
            )
            self.assertEqual(self.picks(q, links, kind=kind, lists=lists), expected)

    def test_policy_cannot_nominate_outside_pool(self):
        with self.assertRaises(ValueError):
            rank(
                "Review",
                self.pool,
                self.titles,
                [],
                "solution",
                self.lists,
                {},
                lambda v: (0, Evidence(10, "Invalid")),
            )

    def test_reject_invalid_worker_data(self):
        pairs = [("solution", "Design board", "Connect pieces")]
        good = [[0, 1, 0.35]]
        self.assertIsNotNone(
            checked_batch(pairs, dict(scores=[0.1], affinities=[good]))
        )
        for bad in (
            good + good,
            [[7, 1, 0.3]],
            [[0, -1, 1]],
            [[0, 0, float("nan")]],
            [[0, 1, 1.1]],
            [[0, True, 0.4]],
            [[0, 1]],
        ):
            self.assertIsNone(
                checked_batch(pairs, dict(scores=[0.1], affinities=[bad]))
            )
        self.assertIsNone(
            checked_batch(pairs, dict(scores=[float("inf")], affinities=[good]))
        )
        self.assertIsNone(checked_batch(pairs, [0.1]))
        self.assertIsNone(
            checked_batch(
                [("branch", "Design board", "Connect pieces")],
                dict(scores=[0.1], affinities=[good]),
            )
        )

    def test_tokens_are_bounded_and_specialized_terms_are_preserved(self):
        self.assertEqual(terms("3D spin-off spin-off"), ["3d", "spin-off"])
        self.assertLessEqual(
            len(terms(" ".join("word" + str(n) for n in range(50)))), 24
        )
