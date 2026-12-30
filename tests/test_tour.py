"""Check the self-contained read-only Galaxy tour without installing Spark."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import tour


class OfflineTour(unittest.TestCase):
    def test_single_file_without_transport_or_persistent_storage(self):
        page = tour.html()
        self.assertEqual(tour.html(), page)
        self.assertEqual(page.count("<script>"), 1)
        self.assertNotIn("<script src", page)
        script = page.split("<script>")[1].split("</script>")[0]
        self.assertNotRegex(script, r"\b(?:fetch|import)\s*\(|\.(?:local|session)Storage")
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)
        self.assertIn("connect-src 'none'", page)
        self.assertIn("function createSky", script)
        self.assertIn("function createIdeaPanel", script)
        self.assertIn("function enterGalaxy", script)

    def test_example_does_not_close_the_script(self):
        actual = tour.read

        def quoted(path):
            if path.name == "night-market.json":
                return json.dumps({"tasks": [{"title": "</script> & <b>"}]})
            return actual(path)

        with patch.object(tour, "read", quoted):
            page = tour.html()
        self.assertEqual(page.count("</script>"), 1)
        self.assertIn(r"\u003c/script> & \u003cb>", page)

    def test_public_scene_contains_only_allowlisted_fields_in_order(self):
        scene = json.loads((ROOT / "laboratory/night-market.json").read_text(encoding="utf-8"))
        self.assertEqual(set(scene), {"tasks", "events", "findings"})
        tasks, events, findings = scene["tasks"], scene["events"], scene["findings"]
        for rows, keys in [
            (tasks, "id parent title state owner"),
            (events, "id task actor action"),
            (findings, "id task author summary decision note reviewer submittedStep reviewStep")
        ]:
            for row in rows:
                self.assertLessEqual(set(row), set(keys.split()))
            self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertEqual([e["id"] for e in events], list(range(1, 133)))
        self.assertEqual(sum(t.get("parent") == 1 for t in tasks), 12)
        self.assertEqual(sum(t["state"] != "group" for t in tasks), 40)
        self.assertEqual({e["actor"] for e in events}, {"Ivo", "Eden", "Jules", "Rae", "Nova", "Pax"})
        self.assertEqual([e["task"] for e in events[-4:]], [14] * 4)
        self.assertEqual([e["actor"] for e in events[-4:]], ["Ivo", "Ivo", "Rae", "Eden"])
        finding, = [f for f in findings if f["task"] == 14]
        self.assertEqual((finding["submittedStep"], finding["reviewStep"]), (130, 131))
        for f in findings:
            if "reviewer" in f:
                self.assertNotEqual(f["author"], f["reviewer"])
                self.assertLess(f["submittedStep"], f["reviewStep"])

    def test_tour_output_is_new_and_separate(self):
        with self.assertRaises(ValueError):
            tour.write(ROOT / "example.html")
        with tempfile.TemporaryDirectory() as folder:
            outside = Path(folder)
            with self.assertRaises(ValueError):
                tour.write(outside / "notes.txt")
            with patch.object(tour, "html", return_value="Sample"), patch.object(tour, "ROOT", outside / "source"):
                target = outside / "example.html"
                tour.write(target)
                with self.assertRaises(FileExistsError):
                    tour.write(target)
                self.assertEqual(target.read_bytes(), b"Sample")
