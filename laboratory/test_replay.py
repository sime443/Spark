"""Offline protocol checks. Run with unittest discovery from the Spark directory."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch

import replay
from hiveapp.recall_policy import Recall, Source


class Protocol(TestCase):
    def test_one_question_keeps_rankings_and_shows_each_source_once(self):
        baseline = replay.run(replay.replies_first)
        expected = next(c for c in baseline["cases"] if c["at"] == 9)
        out = StringIO()
        with redirect_stdout(out):
            replay.main(["--variant", "--at", "9", "--json"])
        case = json.loads(out.getvalue())
        sources = case.pop("sources")
        self.assertEqual(case, expected)
        ticks = {case["wanted"], case["obsolete"]}
        for picks in case["picks"].values():
            ticks.update(picks)
        self.assertEqual([s["at"] for s in sources], sorted(ticks))
        self.assertTrue(all(s["at"] < case["at"] for s in sources))
        correction = next(s for s in sources if s["at"] == case["wanted"])
        self.assertEqual(correction["parent"], case["obsolete"])
        self.assertIn("woven liner", correction["text"])

    def test_one_question_shows_both_labels_even_if_every_method_misses(self):
        notes = {10: ("", "Blue paint"), 30: ("10", "Yellow"), 40: ("", "Later advice")}
        questions = {40: ("Which colour?",)}
        targets = {40: ("30", "10", "Yellow passed the test.")}
        self.enterContext(patch.object(replay, "read_rows", side_effect=[notes, questions, targets]))
        self.enterContext(patch.object(replay, "predict", return_value={40: {"Graph": []}}))
        out = StringIO()
        with redirect_stdout(out):
            replay.main(["--at", "40"])
        text = out.getvalue()
        self.assertIn("Which colour?", text)
        self.assertRegex(text, r"Graph\s+-")
        self.assertRegex(text, r"10!\s+Blue paint")
        self.assertRegex(text, r"30\+\s+Yellow \(reply to 10\)")
        self.assertIn("Yellow passed the test.", text)
        self.assertNotIn("Later advice", text)

    def test_at_requires_a_question_tick(self):
        for tick in ("0", "8", "32"):
            error = StringIO()
            with self.subTest(tick=tick), redirect_stderr(error):
                with self.assertRaises(SystemExit) as exc:
                    replay.main(["--at", tick])
                self.assertEqual(exc.exception.code, 2)
                self.assertIn(f"No question at {tick}", error.getvalue())
                self.assertIn("6, 7, 9", error.getvalue())

    def test_only_earlier_text_and_links_reach_the_ranker(self):
        # Sparse ticks make it possible to spot a leaked clock or a bad ID mapping.
        notes = {10: ("", "Blue paint"), 20: ("10", "Yellow"),
                 30: ("20", "Blue paint correction"), 40: ("", "Blue paint")}
        questions = {20: ("Blue paint?",), 30: ("Which colour?",)}
        seen = []

        def observe(query):
            seen.append(query)
            return [query.sources[-1].id]

        result = replay.predict(notes, questions, observe)
        first = Source(1, "Blue paint", None)
        self.assertEqual([q.text for q in seen], ["Blue paint?", "Which colour?"])
        self.assertEqual(seen[0].sources, (first,))
        self.assertEqual(seen[1].sources, (first, Source(2, "Yellow", 1)))
        self.assertEqual(result[20]["Variant"], [10])
        self.assertEqual(result[30]["Variant"], [20])
        notes[30] = ("10", "Which colour?")
        del notes[40]
        self.assertEqual(result, replay.predict(notes, questions, observe))

    def test_key_opens_after_the_last_prediction(self):
        events = []
        read = replay.read_rows

        def traced(name, header):
            events.append(name)
            return read(name, header)

        def variant(query):
            events.append("prediction")
            return query.baseline

        with patch.object(replay, "read_rows", traced):
            run = replay.run(variant)
        self.assertEqual(events, ["sources.csv", "questions.csv"]
                         + ["prediction"] * len(run["cases"]) + ["targets.csv"])

    def test_forward_links_and_bad_labels_fail(self):
        for ref in ("10", "20", "99"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                replay.predict({10: (ref, "Reply"), 20: ("", "Later")}, {30: ("Ask?",)})
        notes = {10: ("", "Early"), 20: ("", "Same time"), 30: ("", "Later")}
        questions = {20: ("Ask?",)}
        predictions = replay.predict(notes, questions)
        for key in ({}, {30: ("10", "", "Wrong question")},
                    {20: ("20", "", "Same tick")}, {20: ("30", "", "Future")},
                    {20: ("10", "30", "Future")}, {20: ("11", "", "Unknown")},
                    {20: ("10", "10", "Contradiction")}):
            with self.subTest(key=key), self.assertRaises(ValueError):
                replay.evaluate(notes, questions, predictions, key)

    def test_both_interleaves_then_caps_distinct_evidence(self):
        self.assertEqual(replay.both((1, 2, 3), (4, 5, 6)), (1, 4, 2))
        self.assertEqual(replay.both((1, 2, 3), (1, 4, 5)), (1, 2, 4))
        self.assertEqual(replay.both((), (1, 2, 3, 4)), (1, 2, 3))
        self.assertEqual(replay.both((1,), (1,)), (1,))
        self.assertEqual(replay.both((), ()), ())

    def test_fixture_matches_real_ranks_and_three_card_limit(self):
        notes = replay.read_rows("sources.csv", ["at", "parent", "text"])
        for _, text in notes.values():
            self.assertNotRegex(text, r"[#@\d]")
        for case in replay.run(lambda q: q.baseline)["cases"]:
            query, at, picks = case["question"], case["at"], case["picks"]
            self.assertNotRegex(query, r"[#@\d]")
            earlier = [t for t in notes if t < at]
            index = Recall()
            for t in earlier:
                parent, text = notes[t]
                index.add(text, earlier.index(int(parent)) + 1 if parent else None)
            self.assertEqual(picks["Recent"], earlier[::-1][:3])
            for name in ("Graph", "Chimera"):
                raw = index.rank(name.lower(), query)
                self.assertEqual(picks[name], [earlier[i - 1] for i in raw[:3]])
            self.assertEqual(picks["Variant"], picks["Graph"])
            for name, row in picks.items():
                with self.subTest(at=at, method=name):
                    self.assertLessEqual(len(row), 3)
                    self.assertEqual(len(set(row)), len(row))
                    self.assertTrue(set(row) <= set(earlier))

    def test_contributor_rule_preserves_all_reference_picks(self):
        baseline = replay.run()
        trial = replay.run(replay.replies_first)
        for case in trial["cases"]:
            variant = case["picks"].pop("Variant")
            self.assertLessEqual(len(variant), 3)
            self.assertTrue(all(t < case["at"] for t in variant))
        trial["scores"].pop("Variant")
        self.assertEqual(trial, baseline)

    def test_count_stale_even_when_wanted_is_also_found(self):
        notes = {1: ("", "Old"), 2: ("1", "New")}
        questions = {3: ("Ask?",), 4: ("Again?",)}
        picks = {3: {"A": [1, 2]}, 4: {"A": []}}
        key = {3: ("2", "1", "Changed"), 4: ("2", "1", "Still changed")}
        scores = replay.evaluate(notes, questions, picks, key)["scores"]
        self.assertEqual(scores["A"], dict(first=0, hit=1, stale=1, used=2))
