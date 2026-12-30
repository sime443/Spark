"""Offline contract checks with fictional data and no HTTP transport."""
import getpass
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch
import warnings

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
from review_queue import NightMarket, QueueError, review_queue, signed_in_queue


def page(*rows, more=False, version=7):
    return {"workspace": {"id": 1, "version": version}, "tasks": list(rows), "more": more}


def reader(*pages):
    client = Mock(spec=["get"])
    client.get.side_effect = pages
    return client


class QueueTests(unittest.TestCase):
    def test_ids_only_by_default(self):
        self.assertEqual(review_queue(NightMarket()), "Awaiting review: 2 of 3 listed tasks\n  #16\n  #24")

    def test_sample_matches_the_opening_galaxy(self):
        source = json.loads((ROOT / "laboratory/night-market.json").read_text(encoding="utf-8"))
        tasks = {item["id"]: item for item in source["tasks"]}
        for sample in NightMarket().get("tasks/")["tasks"]:
            self.assertEqual(sample, {k: tasks[sample["id"]][k] for k in sample})

    def test_cursor_uses_last_task_even_if_it_is_not_in_review(self):
        rows = [{"id": i, "state": "done"} for i in range(1, 51)]
        rows[0].update(state="review", title="Sign", criteria="Omit this criterion")
        tail = {"id": 120, "state": "review", "title": "Ramp"}
        client = reader(page(*rows, more=True), page({"id": 99, "state": "group"}, tail))
        self.assertEqual(review_queue(client, titles=True),
                         'Awaiting review: 2 of 52 listed tasks\n  #1 "Sign"\n  #120 "Ramp"')
        self.assertEqual(client.get.call_args_list, [call("tasks/"), call("tasks/?after=50")])

    def test_empty_workspace(self):
        self.assertEqual(review_queue(reader(page())), "Awaiting review: 0 of 0 listed tasks")

    def test_terminal_controls_and_direction_overrides_are_inert(self):
        row = {"id": 2, "state": "review", "title": "Café\n#3\x1b[2J\u202e"}
        report = review_queue(reader(page(row)), titles=True)
        self.assertEqual(report.splitlines()[1:], [r'  #2 "Café\n#3\u001b[2J\u202e"'])

    def test_malformed_pages_do_not_look_like_empty_queues(self):
        for bad in (None, {}, page(more=True), page(more=0), page({"id": True, "state": "open"}),
                    page({"id": 0, "state": "done"}), page({"id": 3, "state": "future"})):
            with self.subTest(bad=bad), self.assertRaises(QueueError):
                review_queue(reader(bad))

    def test_changed_version_or_repeated_row_aborts_the_whole_report(self):
        first = page({"id": 2, "state": "review"}, more=True)
        for second in (page(version=8), page({"id": 2, "state": "open"})):
            with self.subTest(second=second), self.assertRaises(QueueError):
                review_queue(reader(first, second))

    def test_no_unbounded_polling_or_partial_queue(self):
        pages = [page({"id": i, "state": "review"}, more=True) for i in range(1, 22)]
        client = reader(*pages)
        with self.assertRaisesRegex(QueueError, "20 task pages"):
            review_queue(client)
        self.assertEqual(client.get.call_count, 20)

    @patch("getpass.getpass", return_value=object())
    def test_logs_out_after_a_failed_read(self, prompt):
        client = Mock(spec=["login", "get", "logout"])
        client.get.side_effect = QueueError("Interrupted")
        with self.assertRaises(QueueError):
            signed_in_queue(client)
        self.assertEqual(prompt.call_count, 2)
        client.login.assert_called_once()
        client.logout.assert_called_once_with()

    def test_cannot_fall_back_to_visible_prompts(self):
        client = Mock(spec=["login"])
        with patch("getpass.getpass", side_effect=lambda _: warnings.warn(getpass.GetPassWarning())):
            with self.assertRaises(getpass.GetPassWarning):
                signed_in_queue(client)
        client.login.assert_not_called()
