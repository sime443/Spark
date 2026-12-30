
from django.contrib.auth import get_user_model
from django.test import TestCase

from . import work
from .models import Activity, Brick
from .nectar import build_id
from .progress import HISTORY_LIMIT


class ProgressTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.builder = get_user_model().objects.create_user("builder")
        cls.peer = get_user_model().objects.create_user("peer")

    def snapshot(self, **query):
        return self.client.get("/progress/data/", query).json()

    def test_return_cursor_is_scoped_to_account_and_installation(self):
        self.client.force_login(self.builder)
        first = self.snapshot()
        key = first["viewerKey"]
        self.assertRegex(key, r"^[0-9a-f]{32}$")
        self.assertEqual(self.client.get("/updates/").json()["viewerKey"], key)
        self.assertEqual(self.client.get("/?galaxy=live").context["progress"]["viewerKey"], key)
        with self.settings(SECRET_KEY="a-distinct-test-installation"):
            from .progress import viewer_key
            self.assertNotEqual(viewer_key(self.builder), key)
        self.client.force_login(self.peer)
        update = self.client.get("/updates/").json()
        self.assertEqual(update["member"], self.peer.username)
        self.assertNotEqual(update["viewerKey"], key)
        self.assertEqual(update["viewerKey"], self.snapshot()["viewerKey"])
        self.client.force_login(self.builder)
        self.assertEqual(self.snapshot()["viewerKey"], key)

    def test_empty_workspace_and_private_access(self):
        self.assertEqual(self.client.get("/progress/data/").status_code, 302)
        self.client.force_login(self.builder)
        data = self.snapshot()
        self.assertEqual(data["counts"], {"open": 0, "working": 0, "review": 0, "done": 0})
        self.assertEqual((data["total"], len(data["tasks"]), data["history"]), (0, 1, []))
        root, = data["tasks"]
        self.assertEqual((root["id"], root["parent"], root["state"]), (build_id(), None, "group"))
        self.assertEqual(data["focus"], root["id"])
        self.assertEqual(data["findings"], [])
        board = self.client.get("/")
        self.assertEqual(board.context["progress"], data)
        self.assertNotContains(board, "Play walkthrough")
        self.assertContains(board, "Add the first task")
        self.assertContains(self.client.get(f"/tasks/{data['focus']}/"), "Open live workspace")

    def test_replay_records_committed_ownership_review_and_evidence(self):
        self.client.force_login(self.builder)
        # Place the test tree under the one public workspace key. Other roots stay private.
        from .nectar import PROJECT_KEY
        Brick.objects.filter(creation_key=PROJECT_KEY).update(creation_key=None)
        root = work.create_goal(self.builder, "Shared edits", "A peer can verify edits.", PROJECT_KEY)
        root.creator = None
        root.save(update_fields=["creator"])
        work.split(self.builder, root.pk, 1, [("Persist", "Reload it"), ("Read", "Find the edit")], "open", [])
        task = root.children.first()
        work.claim(self.builder, task.pk, 1)
        with self.assertRaises(work.WorkError):
            work.claim(self.peer, task.pk, 1)
        finding = work.submit(self.builder, task.pk, 2, {
            "kind": "delivery", "summary": "Saved", "evidence": "Reload and compare",
            "next_title": "Verify on mobile", "next_criteria": "Read it at phone width",
        })
        work.review(self.peer, task.pk, 3, "accepted", "Repeated the reload.")
        data = self.snapshot(focus=task.pk, goal=9999)
        self.assertEqual((data["goal"], data["focus"], len(data["goals"])), (root.pk, task.pk, 1))
        self.assertEqual(data["counts"], {"open": 2, "done": 1, "working": 0, "review": 0})
        self.assertEqual(data["total"], 3)
        steps = data["history"]
        self.assertEqual([event["id"] for event in steps], sorted(event["id"] for event in steps))
        self.assertEqual([e["delta"]["after"]["state"] for e in steps[:2]], ["open", "group"])
        self.assertEqual(steps[0]["delta"]["before"], None)
        task_steps = [e for e in steps if e["task"] == task.pk]
        self.assertEqual([s["delta"]["before"] for s in task_steps], [
            None, {"owner": "", "state": "open"}, {"owner": "builder", "state": "working"},
            {"owner": "builder", "state": "review"},
        ])
        self.assertEqual(task_steps[-1]["actor"], "peer")
        self.assertEqual(task_steps[-1]["delta"]["after"], {"owner": "builder", "state": "done"})
        follow = next(t for t in data["tasks"] if t["title"] == "Verify on mobile")
        self.assertEqual(follow["source"], {"task": task.pk, "finding": finding.pk})
        proof, = data["findings"]
        self.assertEqual((proof["id"], proof["author"], proof["reviewer"]), (finding.pk, "builder", "peer"))
        self.assertEqual(proof["note"], "Repeated the reload.")
        self.assertLessEqual(proof["created"], task_steps[-2]["at"])
        self.assertEqual(proof["submittedStep"], task_steps[-2]["id"])
        self.assertEqual(proof["reviewStep"], task_steps[-1]["id"])
        self.assertLessEqual(proof["reviewed"], task_steps[-1]["at"])
        self.assertEqual(data["revision"], steps[-1]["id"])
        self.assertEqual(self.snapshot()["history"], steps)

    def test_recent_window_preserves_unstructured_legacy_events(self):
        self.client.force_login(self.builder)
        task = Brick.objects.create(parent_id=build_id(), creator=self.builder,
                                    title="Recover older events", criteria="Verify the original note")
        Activity.objects.bulk_create([
            Activity(brick=task, actor=self.builder, text="Older note") for _ in range(HISTORY_LIMIT + 1)
        ])
        work.claim(self.peer, task.pk, task.version)
        work.release(self.peer, task.pk, task.version + 1)
        data = self.snapshot(focus=task.pk)
        self.assertEqual(len(data["history"]), HISTORY_LIMIT)
        self.assertIsNone(data["history"][-3]["delta"])
        released = data["history"][-1]["delta"]
        self.assertEqual(released, {"before": {"state": "working", "owner": "peer"},
                                    "after": {"state": "open", "owner": ""}})
        self.assertEqual(data["revision"], self.client.get("/updates/").json()["revision"])

    def test_build_path_is_private_and_outlives_the_replay_window(self):
        self.client.force_login(self.builder)
        task = Brick.objects.create(parent_id=build_id(), creator=self.builder,
                                    title="First handoff", criteria="A second person can open it")
        hidden = work.create_goal(self.builder, "Other", "Keep separate", "a2767131-3f9f-45dc-8fa4-b60359908911")
        marker = [{"label":"First handoff", "tasks":[task.id]}]
        Activity.objects.create(brick=task, actor=self.peer, text="Mapped project",
                                transition={"milestones":marker})
        Activity.objects.create(brick=hidden, actor=self.peer, text="Unrelated",
                                transition={"milestones":[{"label":"Private"}]})
        Activity.objects.bulk_create([Activity(brick=task, actor=self.builder, text="Later")
                                      for _ in range(HISTORY_LIMIT+2)])
        snapshot = self.snapshot()
        self.assertEqual(snapshot["milestones"],marker)
        self.assertEqual(len(snapshot["past"]),3)
        self.assertEqual(len(snapshot["history"]),HISTORY_LIMIT)
        self.assertLess(snapshot["past"][-1]["id"],snapshot["history"][0]["id"])
        self.assertNotIn("Unrelated", str(snapshot))
        self.client.logout()
        self.assertEqual(self.client.get("/progress/data/").status_code,302)
