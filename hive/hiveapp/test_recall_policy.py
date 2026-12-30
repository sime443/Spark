"""The public replay API and examples run with the Python standard library."""
from unittest import TestCase

from .recall_engine import Living
from .recall_local import phrase_only, sibling_replies
from .recall_policy import Query, RankingError, Recall, Source
from .recall_rank import rank


class Replay(TestCase):
    def test_change_one_ranker_at_a_time(self):
        examples = [
            ({}, (2, 4), (2, 1, 4)),
            ({"graph": phrase_only}, (2,), (2, 1, 4)),
            ({"chimera": sibling_replies}, (2, 4), (3,)),
        ]
        for options, graph, chimera in examples:
            with self.subTest(options=options):
                index = Recall(**options)
                root = index.add("How should we finish the sign?")
                index.add("Check the glare at dusk.", parent=root)
                index.add("Matte paint helped.", parent=root)
                index.add("Dusk survey postponed.")
                self.assertEqual(index.rank("graph", "glare at dusk"), graph)
                self.assertEqual(index.rank("chimera", "glare at dusk"), chimera)
                self.assertEqual(index.replies, 2)

    def test_defaults_follow_the_existing_rankers_as_replies_accumulate(self):
        engine, records, index = Living(), {}, Recall()
        for i in range(1, 35):
            text = ("red glass", "red paint", "clear glass", "clear paint")[i % 4]
            for desk, config in (("graph", {}), ("chimera", {"expand": 65, "diversity": 85})):
                expected = rank(engine, records, desk, config, text, "")
                self.assertEqual(index.rank(desk, text), tuple(expected))
            parent = i - 1 if i > 1 else None
            engine.ingest(i, "", text, parent)
            records[str(i)] = text
            self.assertEqual(index.add(text, parent), i)

    def test_predictions_see_only_earlier_sources_and_are_immutable(self):
        seen, result = [], [1]

        def custom(query):
            seen.append(query)
            return result

        index = Recall(graph=custom)
        first = index.add("Copper")
        prediction = index.rank("graph", "Matte")
        second = index.add("Matte", parent=first)
        result.append(second)
        self.assertEqual(prediction, (first,))
        self.assertEqual(seen, [Query("Matte", (Source(first, "Copper", None),), ())])
        with self.assertRaises(AttributeError):
            seen[0].sources[0].text = "Changed"
        with self.assertRaises(TypeError):
            seen[0].sources[0] = None
        self.assertEqual(index.rank("graph", "Matte"), (first, second))
        self.assertEqual(seen[-1].sources[-1].parent, first)

    def test_reject_bad_choices_without_partial_credit(self):
        invalid = [None, 1, "1", {1}, iter([1]), [True], [1.0], [1, 1], [1, 0],
                   [-1], [7], [1, 2, 3, 4, 5, 6], [{"id": 1, "text": "invented"}]]
        for result in invalid:
            with self.subTest(result=result):
                index = Recall(chimera=lambda q: result)
                for text in ("glass", "wood", "resin", "steel", "tin", "paper"):
                    index.add(text)
                with self.assertRaises(RankingError) as failure:
                    index.rank("chimera", "glass")
                self.assertEqual(failure.exception.baseline, (1,))

    def test_reject_unknown_parents_and_bad_inputs(self):
        index = Recall()
        index.add("Existing")
        for parent in (0, -1, 2, 3, True, 1.0, "1"):
            with self.subTest(parent=parent), self.assertRaises(ValueError):
                index.add("Reply", parent)
        self.assertEqual(index.add("Valid", 1), 2)
        with self.assertRaises(ValueError):
            index.rank("unknown", "query")
        with self.assertRaises(ValueError):
            index.rank("graph", {})
        with self.assertRaises(ValueError):
            index.add(None)
