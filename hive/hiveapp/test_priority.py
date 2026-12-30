"""Synthetic coverage for graph and vocabulary nominations, independent of the film."""

from unittest import TestCase
from .structured_graph import robust, priority
from .structured_graph.priority_common import Nomination, rank, topics
from .structured_graph.robust_common import rank as previous


class RankingTests(TestCase):
    def setUp(self):
        self.titles = {
            2: "Upload images",
            6: "Add folder",
            7: "Account details",
            10: "Preview file",
            11: "Release notes",
            13: "Mark selected",
            19: "Dashboard",
            21: "Restore deleted photos",
            22: "Edit picture",
        }
        self.pool = [2, 6, 7, 10, 11, 13, 19]
        self.lists = {"A": [11, 7, 6], "B": [13, 11, 19], "C": [7, 11, 19, 6]}

    def run_rank(
        self,
        query="Check previous work",
        links=(),
        kind="solution",
        method="hybrid",
        lists=None,
    ):
        return rank(
            query,
            self.pool,
            self.titles,
            links,
            kind,
            self.lists if lists is None else lists,
            priority.POLICIES[method],
        )

    def test_related_title_outside_all_shortlists(self):
        rows = self.run_rank("Attach a screenshot")
        self.assertNotIn(2, set().union(*self.lists.values()))
        self.assertEqual(rows[0]["id"], 2)
        self.assertEqual(rows[0]["signals"], {"topic": "file, image"})
        self.assertEqual(rows[0]["reason"], "Related title")
        self.assertEqual(len(set(r["id"] for r in rows)), 3)
        self.assertEqual(topics("Image, photo and pictures"), {"image"})
        self.assertEqual(topics("Profile"), set())

    def test_earlier_uses_compete_without_showing_unaccepted_targets(self):
        links = [(6, 21), (6, 21), (6, 22), (11, 21), (6, 404), (19, 19), (21, 22)]
        rows = self.run_rank("Update photo", links)
        self.assertEqual(rows[0]["id"], 6)
        self.assertEqual(rows[0]["reason"], "Used for related work")
        self.assertEqual(rows[0]["signals"]["uses"], 2)
        self.assertEqual(rows[0]["signals"]["topic"], "image")
        self.assertTrue(all(r["id"] in self.pool for r in rows))
        self.assertEqual(rows, self.run_rank("Update photo", list(reversed(links))))

    def test_graph_can_promote_a_reused_solution(self):
        links = [(6, 21), (2, 22)]
        rows = self.run_rank(links=links)
        self.assertEqual([x["id"] for x in rows[:2]], [19, 2])
        self.assertEqual(rows[1]["signals"], {"uses": 1})

    def test_model_followup_diversifies(self):
        rows = self.run_rank(links=[(7, 11)], method="topics")
        self.assertEqual(rows[0]["id"], 19)
        self.assertEqual(rows[0]["reason"], "Alternative to a follow-up")
        self.assertEqual(
            self.run_rank(links=[(7, 11), (7, 19)], method="topics")[0]["id"], 7
        )

    def test_only_order_changes_on_first_branch(self):
        self.lists["B"] = [19, 13, 11]
        links = [(6, 21), (6, 22)]
        base = previous(
            "Attach screenshot",
            self.pool,
            self.titles,
            links,
            "solution",
            self.lists,
            robust.choose,
        )
        ordered = self.run_rank("Attach screenshot", links, method="order")
        self.assertEqual({r["id"] for r in base}, {r["id"] for r in ordered})
        self.assertEqual(ordered[0]["id"], 19)

    def test_pins_model_free_and_branch_lists_are_unchanged(self):
        for kind, query, lists in [
            ("solution", "Account details", self.lists),
            ("solution", "Attach photo", {k: self.lists[k] for k in ("A", "B")}),
            ("branch", "Upload file", dict(self.lists, C=self.lists["C"][:3])),
        ]:
            expected = previous(
                query, self.pool, self.titles, [], kind, lists, robust.choose
            )
            self.assertEqual(self.run_rank(query, kind=kind, lists=lists), expected)

    def test_reject_out_of_scope_nomination(self):
        with self.assertRaises(ValueError):
            rank(
                "Review",
                self.pool,
                self.titles,
                [],
                "solution",
                self.lists,
                lambda *args: [Nomination(21, "Ineligible")],
            )
