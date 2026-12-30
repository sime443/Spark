"""Synthetic project drafts and versioned writes in the isolated Spark test database."""

from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, SimpleTestCase, Client

from . import work
from .models import Activity, Brick
from .project_plan import EXAMPLE
from .structured_graph.planning import draft
from .nectar import build_id


class ReadingTests(SimpleTestCase):
    def test_goal_features_constraints_and_branches(self):
        plan = draft(EXAMPLE)
        self.assertEqual(plan, draft(EXAMPLE))
        self.assertEqual(plan["name"], "Reading list")
        self.assertEqual(
            plan["rules"], ["works offline", "never uploads files"]
        )
        self.assertEqual(
            [x["title"] for x in plan["tasks"]],
            [
                "Remember the last page",
                "Use book covers",
                "Layouts · A",
                "Layouts · B",
                "Layouts · C",
                "Compare layouts",
                "Add tags",
            ],
        )
        self.assertEqual([t["group"] for t in plan["tasks"]], [0, 0, 3, 3, 3, 3, 0])
        self.assertEqual(
            [t["alternative"] for t in plan["tasks"]],
            [False, False, False, True, True, False, False],
        )
        for item in plan["tasks"]:
            self.assertIn(item["quote"], EXAMPLE)
            self.assertTrue(item["criteria"])
            self.assertEqual(item["optional"], item["title"] == "Add tags")

    def test_named_alternatives_require_distinct_complete_choices(self):
        source = "Try three storage designs: JSON files, SQLite, and local vectors."
        plan = draft(source)
        self.assertEqual(
            [x["title"] for x in plan["tasks"]],
            [
                "Storage designs · JSON files",
                "Storage designs · SQLite",
                "Storage designs · local vectors",
                "Compare storage designs",
            ],
        )
        self.assertTrue(all(x["quote"] == source for x in plan["tasks"]))
        self.assertIn("SQLite", plan["tasks"][-1]["criteria"])
        for bad in (
            "Try three layouts: table, cards.",
            "Try two layouts: Cards and cards.",
            "Try two layouts: cards and table. No table.",
            "Try two layouts: list and never add tracking.",
        ):
            self.assertTrue(draft(bad)["issues"])

    def test_checklist_keeps_explicit_checks_and_completed_work_out(self):
        plan = draft(
            "- [x] Logo | Already reviewed\nExport | Opens in Excel\nOptional: Add PDF | Matches the source"
        )
        self.assertEqual(
            [(t["title"], t["criteria"], t["optional"]) for t in plan["tasks"]],
            [
                ("Export", "Opens in Excel", False),
                ("Add PDF", "Matches the source", True),
            ],
        )

    def test_competing_requirements_fail_with_evidence(self):
        for brief in (
            "Add voice. Never add voice.",
            "No ads. Include ads.",
            "Use tracking. Don’t use tracking.",
        ):
            with self.subTest(brief=brief):
                p = draft(brief)
                self.assertEqual(p["tasks"], [])
                self.assertIn("conflicts", p["issues"][0])

    def test_bounds_and_confusing_counts(self):
        for brief in (
            "Try 13 algorithms.",
            "Never upload data.",
            "Name | ",
            "\n".join(f"Item {i}" for i in range(25)),
        ):
            self.assertTrue(draft(brief)["issues"])
        for brief in ("", None, "x" * 4001, "\x00"):
            with self.assertRaises(ValueError):
                draft(brief)
        self.assertEqual(len(draft("Test 3 devices.")["tasks"]), 1)
        self.assertEqual(len(draft("Test 3 layouts.")["tasks"]), 4)

    def test_optional_and_negative_clauses_do_not_create_required_tasks(self):
        plan = draft(
            "Build a tool. Don’t log or export files. Maybe collect feedback and add ratings."
        )
        self.assertEqual(plan["rules"], ["Don't log or export files"])
        self.assertEqual(
            [t["title"] for t in plan["tasks"] if not t["optional"]], ["Build a tool"]
        )
        self.assertTrue(plan["tasks"][-1]["optional"])

    def test_mid_sentence_prohibitions_and_optional_lists_stay_together(self):
        plan = draft(
            "Build a tool but never save files and export logs. Add search and maybe add tags and add colors."
        )
        self.assertEqual(plan["rules"], ["never save files and export logs"])
        self.assertEqual(
            [x["title"] for x in plan["tasks"] if not x["optional"]],
            ["Build a tool", "Add search"],
        )
        self.assertEqual(plan["tasks"][-1]["quote"], "maybe add tags and add colors.")
        self.assertTrue(draft("Add tracking. Please don't add tracking.")["issues"])


class PlanningTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("planner")
        self.peer = get_user_model().objects.create_user("reviewer")
        self.client.force_login(self.owner)
        self.root = Brick.objects.get(pk=build_id())
        self.url = "/plan/"
        self.initial = Brick.objects.count()
        self.initial_version = self.root.version
        self.initial_open = self.client.get("/progress/data/").json()["counts"]["open"]

    def edit(self, text=EXAMPLE):
        response = self.client.post(self.url, {"action": "draft", "brief": text})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stage"], "edit")
        plan = response.context["plan"]
        fields = dict(
            action="review", ticket=response.context["ticket"], name=plan["name"]
        )
        for index, item in enumerate(plan["tasks"]):
            fields[f"title_{index}"] = item["title"]
            fields[f"criteria_{index}"] = item["criteria"]
            if item["included"]:
                fields[f"include_{index}"] = "yes"
        return fields

    def review(self, fields):
        response = self.client.post(self.url, fields)
        self.assertEqual(response.status_code, 200, response.context.get("error"))
        self.assertEqual(response.context["stage"], "review")
        return dict(ticket=response.context["ticket"], action="save", confirm="yes")

    def assert_clean(self):
        self.assertEqual(Brick.objects.count(), self.initial)
        self.assertFalse(Activity.objects.exists())
        self.root.refresh_from_db()
        self.assertEqual(self.root.version, self.initial_version)

    def test_privacy_permissions_and_forms(self):
        self.assertEqual(Client().get(self.url).status_code, 302)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        self.assertEqual(
            csrf.post(self.url, {"action": "draft", "brief": "Add tasks."}).status_code,
            403,
        )
        self.assertContains(
            self.client.get("/plan/?example=reading"), "Try three different"
        )
        self.assertContains(self.client.get("/"), 'href="/plan/"')
        for asset in ("planner.css", "planner.js"):
            self.assertEqual(self.client.get("/assets/" + asset).status_code, 200)
        text = 'Build a card. Maybe add <script>alert("hi")</script>.'
        preview = self.client.post(self.url, dict(action="draft", brief=text))
        self.assertContains(preview, "&lt;script&gt;")
        self.assertNotContains(preview, "<script>alert")
        self.assertEqual(preview.headers["Cache-Control"], "no-store")
        self.assert_clean()

    def test_review_creates_only_selected_work_as_real_branches(self):
        fields = self.edit()
        fields.update(title_0="Save position", criteria_0="Reopen the book.")
        save = self.review(fields)
        self.assert_clean()
        result = self.client.post(self.url, save)
        rows = list(
            self.root.children.filter(project="Reading list").order_by("pk")
        )
        self.assertEqual(len(rows), 6)
        self.assertRedirects(result, f"/?view=board&focus={rows[0].pk}")
        self.assertEqual(rows[0].title, "Save position")
        self.assertEqual(
            rows[0].criteria,
            "Reopen the book.\n\nShared constraints\n• works offline\n• never uploads files",
        )
        self.assertTrue(all(t.state == "open" and not t.assignee_id for t in rows))
        self.assertFalse(any("tags" in t.criteria or "tags" in t.title for t in rows))
        self.assertEqual(
            [t.branch_of_id for t in rows],
            [None, None, None, rows[2].pk, rows[2].pk, None],
        )
        self.assertEqual(rows[2].activity.filter(transition__kind="link").count(), 2)
        snapshot = self.client.get("/progress/data/").json()
        self.assertEqual(snapshot["counts"]["open"], self.initial_open + 6)
        self.assertEqual(
            [x["branch"] for x in snapshot["tasks"] if x["branch"]], [rows[2].pk] * 2
        )
        self.assertEqual(self.client.post(self.url, save).status_code, 409)
        self.assertEqual(Brick.objects.count(), self.initial + 6)

    def test_review_back_and_opt_in(self):
        fields = self.edit()
        self.assertNotIn("include_6", fields)
        fields["include_6"] = "yes"
        fields["title_6"] = "Explore tags"
        save = self.review(fields)
        back = self.client.post(self.url, dict(action="edit", ticket=save["ticket"]))
        self.assertContains(back, "Explore tags")
        self.assertTrue(back.context["plan"]["tasks"][6]["included"])
        rewrite = self.client.post(
            self.url, dict(action="rewrite", ticket=back.context["ticket"])
        )
        self.assertEqual(rewrite.context["brief"], EXAMPLE)
        self.assert_clean()
        self.assertEqual(self.client.post(self.url, save).status_code, 302)
        self.assertTrue(Brick.objects.filter(title="Explore tags").exists())

    def test_rejects_cross_actor_modified_or_unreviewed_tickets(self):
        fields = self.edit()
        save = self.review(fields)
        for payload in (
            dict(save, confirm="no"),
            dict(save, title_0="Unexpected edit"),
            dict(save, ticket=fields["ticket"]),
            dict(save, ticket=save["ticket"] + "x"),
            dict(save, confirm=["yes", "no"]),
            dict(save, action="unknown"),
        ):
            with self.subTest(action=payload["action"]):
                self.assertIn(
                    self.client.post(self.url, payload).status_code, (400, 403, 409)
                )
        self.client.force_login(self.peer)
        self.assertEqual(self.client.post(self.url, save).status_code, 403)
        self.assert_clean()

    def test_stale_review_and_duplicate_name(self):
        fields = self.edit()
        save = self.review(fields)
        work.split(
            self.peer, self.root.pk, self.initial_version, [("Concurrent", "Reviewed.")], "open", []
        )
        self.assertEqual(self.client.post(self.url, save).status_code, 409)
        self.assertEqual(Brick.objects.count(), self.initial + 1)
        fields = self.edit("Build a rubric.")
        self.client.post(self.url, self.review(fields))
        self.assertEqual(
            self.client.post(self.url, dict(self.edit(), name="RUBRIC")).status_code,
            400,
        )

    def test_edited_conflicts_and_incomplete_groups_cannot_proceed(self):
        bad = self.client.post(
            self.url, dict(action="draft", brief="Add voice. Do not add voice.")
        )
        self.assertContains(bad, "conflicts")
        self.assertNotIn("ticket", bad.context)
        fields = self.edit("Design a screen. Never include tracking. Try two layouts.")
        for invalid in (
            dict(fields, title_0="Add tracking"),
            dict(fields, include_1="no"),
            dict(fields, title_0=""),
            dict(fields, name=""),
            dict(fields, criteria_0="Based on task #111 · result #7"),
        ):
            self.assertEqual(self.client.post(self.url, invalid).status_code, 400)
        self.assert_clean()

    def test_existing_task_split_with_permission(self):
        parent = Brick.objects.create(parent=self.root, creator=self.owner,
                                      title="Test an export", criteria="Verify files and document the results.",
                                      project="Reports")
        self.url = f"/tasks/{parent.pk}/plan/"
        self.assertEqual(self.client.get(self.url).context["brief"], parent.criteria)
        self.assertEqual(
            self.client.post(self.url, self.edit("Do one thing.")).status_code, 400
        )
        save = self.review(self.edit("Add tests. Document the results."))
        self.assertEqual(self.client.post("/plan/", save).status_code, 403)
        self.assertEqual(self.client.post(self.url, save).status_code, 302)
        parent.refresh_from_db()
        self.assertEqual(parent.state, "group")
        self.assertEqual(parent.children.count(), 2)
        self.assertTrue(all(t.project == parent.project for t in parent.children.all()))

    def test_follow_up_split_keeps_the_shared_checks(self):
        save = self.review(
            self.edit(
                "Add tests | Check the UI. Measure load time.\nConstraint: 50 MB maximum.\nNever upload files."
            )
        )
        self.assertEqual(self.client.post(self.url, save).status_code, 302)
        task = Brick.objects.get(title="Add tests")
        self.url = f"/tasks/{task.pk}/plan/"
        brief = self.client.get(self.url).context["brief"]
        fields = self.edit(brief)
        self.assertEqual(
            self.client.post(self.url, self.review(fields)).status_code, 302
        )
        self.assertEqual(
            set(task.children.values_list("title", flat=True)),
            {"Check the UI", "Measure load time"},
        )
        for child in task.children.all():
            self.assertTrue(
                child.criteria.endswith(
                    "Shared constraints\n• 50 MB maximum\n• Never upload files"
                )
            )
            self.assertEqual(child.project, task.project)

    def test_hidden_and_other_members_tasks_stay_inaccessible(self):
        task = Brick.objects.create(parent=self.root, creator=self.peer,
                                    title="Private draft", criteria="Only the assignee can split it.")
        hidden = work.create_goal(self.peer, "Private", "Check it.", uuid4())
        self.assertEqual(self.client.get(f"/tasks/{hidden.pk}/plan/").status_code, 404)
        work.claim(self.peer, task.pk, task.version)
        self.assertEqual(self.client.get(f"/tasks/{task.pk}/plan/").status_code, 403)
        self.assertEqual(
            self.client.get(f"/tasks/{self.root.pk}/plan/").status_code, 404
        )

    def test_atomic_on_failure_to_link(self):
        save = self.review(self.edit())
        with patch(
            "hiveapp.work.record_alternative", side_effect=work.WorkError("Cannot link.")
        ):
            self.assertEqual(self.client.post(self.url, save).status_code, 400)
        self.assert_clean()
