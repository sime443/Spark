"""Exercise the third place independently of the recorded work replay."""

from unittest import TestCase
from .structured_graph import robust, fusion
from .structured_graph.fusion_common import fuse, source_lists
from .structured_graph.robust_common import rank


class ComplementTests(TestCase):
    def setUp(self):
        self.titles = {
            11: "Build list",
            22: "Write notes",
            33: "Add icons",
            44: "Export patterns",
            55: "Read files",
            66: "Remove thumbnail",
        }
        self.pool = list(self.titles)
        self.lists = {"A": [55, 22, 33], "B": [66, 11, 22], "C": [11, 22, 33, 44]}

    def picks(
        self,
        links=(),
        query="Check things",
        lists=None,
        kind="solution",
        method="combined",
    ):
        return rank(
            query,
            self.pool,
            self.titles,
            links,
            kind,
            self.lists if lists is None else lists,
            robust.POLICIES[method],
        )

    def test_promote_fourth_only_into_visible_third(self):
        picks = self.picks([(11, 33)])
        self.assertEqual([r["id"] for r in picks], [11, 22, 44])
        self.assertEqual(picks[-1]["signals"], {"C": 4})
        self.assertEqual(picks[-1]["reason"], "Separate line of work")
        self.assertEqual(self.picks([(11, 33), (22, 44)])[-1]["id"], 66)

    def test_direct_source_must_be_in_graph_list(self):
        self.assertEqual(self.picks([(55, 11)])[-1]["id"], 66)
        lists = dict(self.lists, B=[66, 55, 33])
        self.assertEqual(self.picks([(55, 11)], lists=lists)[-1]["id"], 55)

    def test_reuse_beats_recency_on_strictly_more_uses(self):
        self.assertEqual(self.picks([(33, 55)])[-1]["id"], 33)
        self.assertEqual(self.picks([(33, 55), (66, 44)])[-1]["id"], 66)

    def test_rare_term_needs_model_support(self):
        for method in ["lexical", "combined"]:
            confirmed = self.picks(
                query="Locate patterns",
                lists=dict(self.lists, A=[44, 55, 33]),
                method=method,
            )
            self.assertEqual(confirmed[-1]["id"], 44)
            self.assertNotEqual(
                self.picks(query="Locate files", method=method)[-1]["id"], 55
            )

    def test_only_model_solution_list_can_have_four_inputs(self):
        for lists in [
            dict(self.lists, A=[55, 22, 33, 44]),
            dict(self.lists, C=[11, 22, 33, 44, 55]),
            dict(self.lists, C=[11, 22, 33, 33]),
            dict(self.lists, C=[11, 22, 33, 777]),
        ]:
            with self.assertRaises(ValueError):
                self.picks(lists=lists)
        with self.assertRaises(ValueError):
            self.picks(kind="branch")

    def test_previous_branch_and_model_off_behavior(self):
        for kind in ["branch", "solution"]:
            lists = dict(self.lists, C=[11, 22, 33])
            if kind == "solution":
                del lists["C"]
            expected = fuse(
                "Check things", self.pool, self.titles, lists, fusion.choose
            )
            self.assertEqual(self.picks([(11, 33)], lists=lists, kind=kind), expected)

    def test_small_pools_and_exact_titles(self):
        query = "Build list"
        for n in range(7):
            pool = self.pool[:n]
            lists = source_lists(
                query,
                pool,
                self.titles,
                [],
                "solution",
                {i: float(i) for i in pool},
                model_limit=4,
            )
            rows = rank(query, pool, self.titles, [], "solution", lists, robust.choose)
            self.assertEqual(len(rows), min(n, 3))
            self.assertEqual(len(set(r["id"] for r in rows)), len(rows))
            if n:
                self.assertEqual(rows[0]["id"], 11)
                self.assertTrue(rows[0]["strong"])
