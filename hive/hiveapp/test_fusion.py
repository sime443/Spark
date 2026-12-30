from django.test import SimpleTestCase
from .structured_graph.fusion_common import fuse, source_lists
from .structured_graph.fusion import choose


class FusionChecks(SimpleTestCase):
    def test_sizes_and_input_only(self):
        for size in range(10):
            ids = list(range(50, 50 + size))
            titles = {i: f"Example task {i}" for i in ids}
            margins = {i: float(-i) for i in ids}
            for scores in [margins, None]:
                sources = source_lists(
                    "Unseen topic", ids, titles, [], "solution", scores
                )
                before = repr(sources)
                result = fuse("Unseen topic", ids, titles, sources, choose)
                self.assertEqual(len(result), min(3, size))
                self.assertEqual(len({x["id"] for x in result}), len(result))
                self.assertEqual(
                    result, fuse("Unseen topic", ids, titles, sources, choose)
                )
                self.assertEqual(before, repr(sources))
                for row in result:
                    self.assertTrue(row["signals"])
                    for name, position in row["signals"].items():
                        self.assertEqual(sources[name][position - 1], row["id"])

    def test_unrelated_ids_are_forbidden(self):
        with self.assertRaises(ValueError):
            fuse("Text", [10], {10: "Check"}, {"A": [10], "B": [20]}, choose)

    def test_pins_survive_an_omitted_model_candidate(self):
        titles = {1: "Grid layout", 2: "List", 3: "Image", 4: "Table", 5: "Card"}
        scores = {2: 5.0, 3: 4.0, 4: 3.0, 5: 2.0}
        sources = source_lists(
            "Grid layout", list(titles), titles, [], "solution", scores
        )
        result = fuse("Grid layout", list(titles), titles, sources, choose)
        self.assertTrue(result[0]["strong"])
        self.assertEqual(result[0]["id"], 1)
        self.assertNotIn("C", result[0]["signals"])

    def test_changing_current_or_future_links_cannot_change_picks(self):
        # The adapter gives the ranker only edges to strictly earlier destinations.
        titles = {i: f"Build feature {i}" for i in range(1, 8)}

        def picks(edges):
            eligible = [(i, j) for i, j in edges if j in titles]
            sources = source_lists(
                "Build example",
                list(titles),
                titles,
                eligible,
                "solution",
                {i: i / 10 for i in titles},
            )
            return fuse("Build example", list(titles), titles, sources, choose)

        self.assertEqual(
            picks([(1, 4), (1, 8), (2, 9)]), picks([(1, 4), (6, 8), (5, 9)])
        )

    def test_conflicting_rankers_never_append_recent_choices(self):
        titles = {i: f"Feature {i}" for i in range(9)}
        lists = dict(A=[0, 1, 2], B=[3, 4, 5], C=[6, 7, 8])
        result = fuse("New task", list(titles), titles, lists, choose)
        self.assertEqual(len(result), 3)
        self.assertEqual(len({row["id"] for row in result}), 3)
