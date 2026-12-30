from django.test import SimpleTestCase
from .structured_graph.history import recommend


class RankingTests(SimpleTestCase):
    def test_phrase_wins_and_hidden_tasks_are_never_offered(self):
        titles = {
            1: "Grid layout",
            2: "Grid",
            3: "Scroll",
            4: "Apply grid layout",
            5: "Table",
        }
        args = ("Apply grid layout", [1, 2, 3, 5], titles, [(2, 3)], "solution")
        scores = {1: -4, 2: 2, 3: 5, 5: 4}
        picks = recommend(*args, margins=scores)
        self.assertEqual(picks, recommend(*args, margins=scores))
        self.assertEqual(picks[0]["id"], 1)
        self.assertTrue(picks[0]["strong"])
        self.assertNotIn(4, [row["id"] for row in picks])
        self.assertEqual(len(set(row["id"] for row in picks)), 3)
        self.assertTrue(all(p["reason"] for p in picks))

    def test_empty_and_tied_sets(self):
        self.assertEqual(recommend("Text", [], {}, [], "solution", margins={}), [])
        single = recommend("Text", [10], {10: "Text"}, [], "branch", margins={10: 0.2})
        self.assertEqual(single[0]["reason"], "Exact title")
