"""Access and handoff tests for the one-project workspace."""
import io
import json
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from uuid import uuid4

from django.test import TestCase

from .models import Brick, Finding
from . import work
from .identity import helper_account
from .nectar import build_id


class NectarTests(TestCase):
    def test_upgrade_preserves_claimed_brief_without_adding_demonstration_tasks(self):
        from django.db import connection
        from django.db.migrations.loader import MigrationLoader

        member = get_user_model().objects.create_user("test-member")
        starter = Brick.objects.create(parent_id=build_id(), creator=member, title="Test a display",
                                       criteria="Document viewing angles", version=2)
        work.claim(member, starter.pk, 2)
        loader = MigrationLoader(connection)
        for _ in range(2):
            state = loader.project_state([("hiveapp", "0004_activity_transition")])
            for name in ("0005_first_handoff", "0006_evolve_the_hive", "0007_board_check"):
                migration = loader.get_migration("hiveapp", name)
                state = migration.apply(state, connection.schema_editor(atomic=False))
        starter.refresh_from_db()
        self.assertEqual((starter.title, starter.criteria, starter.assignee, starter.version),
                         ("Test a display", "Document viewing angles", member, 3))
        self.assertEqual(starter.activity.count(), 1)
        self.assertEqual(list(Brick.objects.exclude(pk=build_id())), [starter])
        self.client.force_login(member)
        self.assertRedirects(self.client.get("/nectar/workroom/?start=1"), "/")

    def test_scope_and_legacy_links(self):
        owner = get_user_model().objects.create_user("operator")
        self.client.force_login(owner)
        self.assertRedirects(self.client.get("/nectar/"), "/")
        hidden = work.create_goal(owner, "Other project", "Different goal", uuid4())
        data = self.client.get(f"/progress/data/?goal={hidden.id}&focus={hidden.id}").json()
        self.assertEqual(data["goal"], build_id())
        self.assertEqual(len(data["goals"]), 1)
        self.assertNotContains(self.client.get("/"), hidden.title)
        self.assertEqual(self.client.get(f"/tasks/{hidden.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"/tasks/{hidden.pk}/act/", {"action":"claim","version":1}).status_code, 404)
        for name in ("views/workspace.js","styles/workspace.css","views/hive-core.js"):
            response = self.client.get("/nectar/"+name)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(b"".join(response.streaming_content))
        for name in ("data/.env", "app.js", "views/origin.js", "assets/nectar.png"):
            self.assertEqual(self.client.get("/nectar/"+name).status_code,404)

    def test_helper_queue_includes_latest_review_alongside_original_brief(self):
        reviewer = get_user_model().objects.create_user("reviewer", is_staff=True)
        call_command("local_helper", "enable", stdout=io.StringIO())
        helper = helper_account()
        task = Brick.objects.create(parent_id=build_id(), creator=reviewer, title="Make a readable map",
                                    criteria="Verify the shape and contrast with a second member")
        work.claim(helper, task.pk, task.version)
        for feedback in ["Try a different shape", "Keep that shape and improve the contrast"]:
            task.refresh_from_db()
            work.submit(helper, task.pk, task.version, {
                "kind": "delivery", "summary": "New map", "evidence": "Open the map"})
            work.review(reviewer, task.pk, task.version + 1, "changes", feedback)
        queue = io.StringIO()
        call_command("local_helper", "queue", stdout=queue)
        row = json.loads(queue.getvalue())
        self.assertEqual(row["criteria"], task.criteria)
        self.assertEqual(row["changes_requested"], feedback)

    def test_explicit_ai_handoff_and_human_review(self):
        owner = get_user_model().objects.create_user("operator", is_staff=True)
        self.client.force_login(owner)
        call_command("local_helper", "enable", stdout=io.StringIO())
        helper = helper_account()
        self.assertEqual(helper_account().pk, helper.pk)
        root = Brick.objects.get(pk=build_id())
        response = self.client.post(f"/tasks/{root.pk}/act/", {
            "action":"split", "version":root.version, "mode":"balance", "participants":helper.pk,
            "piece_title":"Check the live map", "piece_criteria":"Record the observed delay."
        })
        self.assertEqual(response.status_code,302)
        added = root.children.get(title="Check the live map")
        self.assertEqual(added.assignee, helper)
        request = {"action":"submit","version":1,"kind":"observation","summary":"Timing measured",
                   "evidence":"Two local browser profiles", "next_title":"Check mobile", "next_criteria":"Record the width."}
        self.assertEqual(self.client.post(f"/tasks/{added.pk}/act/", request).status_code,403)
        queue = io.StringIO()
        call_command("local_helper", "queue", stdout=queue)
        self.assertEqual(json.loads(queue.getvalue())["task"], added.pk)
        body = {key:value for key,value in request.items() if key not in {"action","version"}}
        def command(verb, version, data):
            with patch("sys.stdin", io.TextIOWrapper(io.BytesIO(json.dumps(data).encode()))):
                call_command("local_helper", verb, task=added.pk, task_version=version, stdout=io.StringIO())
        for version, payload in [(0, {"message":"stale"}), (1, {"message":"x"*301}),
                                 (1, {"actor":"operator","message":"spoof"}), (1, {"message":"  "})]:
            with self.assertRaises(CommandError):
                command("comment", version, payload)
        command("comment", 1, {"message":"Testing the filament <glow>"})
        added.refresh_from_db()
        self.assertEqual((added.state, added.version), ("working", 1))
        note = added.activity.order_by("-pk").first()
        self.assertEqual((note.actor, note.transition["kind"]), (helper, "comment"))
        self.assertEqual(note.transition["before"], note.transition["after"])
        self.assertFalse(Finding.objects.filter(brick=added).exists())
        self.assertContains(self.client.get(f"/tasks/{added.pk}/"), "Testing the filament &lt;glow&gt;")
        with self.assertRaises(work.WorkError):
            work.comment(owner, added.pk, 1, "wrong account")
        def submit(version, data):
            command("submit", version, data)
        with self.assertRaises(CommandError):
            submit(1, {**body,"author":"operator"})
        with self.assertRaises(CommandError):
            submit(3, body)
        submit(1, body)
        with self.assertRaises(CommandError):
            submit(1,body)
        with self.assertRaises(CommandError):
            command("comment", 2, {"message":"already returned"})
        result = Finding.objects.get(brick=added)
        self.assertContains(self.client.get(f"/tasks/{added.pk}/"), "Accept result")
        self.assertEqual(self.client.post(f"/tasks/{added.pk}/act/", {
            "action":"review","version":2,"decision":"accepted","note":"I repeated the check."
        }).status_code,302)
        result.refresh_from_db()
        self.assertEqual((result.author,result.reviewer),(helper,owner))
        self.assertEqual(result.follow_up.title,"Check mobile")
        self.assertEqual(result.follow_up.parent,root)
