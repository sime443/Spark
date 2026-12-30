"""Case replay in an isolated workspace. All task data here is fictional."""

from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase

from . import work
from .history_review import Catalog, ask_model
from .models import Activity, Brick, Finding, HistoryDecision, SolutionLink
from .structured_graph import learning
from .structured_graph.term_vectors import Batch
from .nectar import build_id


def score_batch(scores):
    return Batch(scores, [[] for _ in scores])


class HistoryWorkflow(TestCase):
    def setUp(self):
        self.member = get_user_model().objects.create_user("test-person")
        self.peer = get_user_model().objects.create_user("test-peer")
        self.client.force_login(self.member)
        self.root = Brick.objects.get(pk=build_id())
        self.base = Brick.objects.create(
            parent=self.root,
            title="Compact layout",
            criteria="Check screen sizes",
            project="Interface",
            state="done",
            assignee=self.peer,
        )
        self.result = Finding.objects.create(
            brick=self.base,
            author=self.peer,
            reviewer=self.member,
            kind="delivery",
            decision="accepted",
            summary="A responsive layout",
            evidence="Private sample evidence",
        )
        self.active = Brick.objects.create(
            parent=self.root,
            creator=self.member,
            title="Keyboard navigation",
            project="Accessibility",
            criteria="Tab through the page",
        )
        self.initial = Brick.objects.count()

    def single(self, title="Apply compact layout", **extra):
        r = self.client.post(
            "/plan/",
            dict(
                action="single",
                piece_title=title,
                piece_criteria="Test both widths",
                **extra,
            ),
        )
        self.assertEqual(r.status_code, 200)
        return r

    def fields(self, response):
        plan = response.context["plan"]
        fields = dict(
            ticket=response.context["ticket"], action="review", name=plan["name"] or ""
        )
        for i, item in enumerate(plan["tasks"]):
            fields[f"title_{i}"] = item["title"]
            fields[f"criteria_{i}"] = item["criteria"]
            fields[f"choice_{i}"] = "new"
            fields[f"include_{i}"] = "yes"
        return fields

    def review(self, fields):
        response = self.client.post("/plan/", fields)
        self.assertEqual(response.status_code, 200, response.context.get("error"))
        self.assertEqual(response.context["stage"], "review")
        return response

    def save(self, response, **extra):
        return self.client.post(
            "/plan/",
            dict(
                ticket=response.context["ticket"], action="save", confirm="yes", **extra
            ),
        )

    def test_strong_duplicate_requires_explicit_choice_then_reuse_has_no_task(self):
        r = self.single()
        self.assertContains(r, "Possible duplicate")
        self.assertNotContains(r, "Private sample evidence")
        fields = self.fields(r)
        del fields["choice_0"]
        self.assertEqual(self.client.post("/plan/", fields).status_code, 400)
        fields["choice_0"] = f"reuse:{self.base.pk}"
        ready = self.review(fields)
        self.assertContains(ready, "Confirm reuse")
        self.assertFalse(HistoryDecision.objects.exists())
        self.assertRedirects(self.save(ready), f"/?view=board&focus={self.base.pk}")
        self.assertEqual(self.save(ready).status_code, 409)
        self.assertEqual(Brick.objects.count(), self.initial)
        self.assertFalse(Activity.objects.exists())
        row = HistoryDecision.objects.get()
        self.assertEqual(
            (row.action, row.source_id, row.result_id, row.task_id),
            ("reuse", self.base.pk, self.result.pk, None),
        )
        self.assertNotIn("Compact", str(row.offered))

    def test_extend_permission_and_owner(self):
        fields = self.fields(self.single(owner=str(self.member.pk)))
        fields["choice_0"] = f"extend:{self.base.pk}"
        ready = self.review(fields)
        self.assertContains(ready, 'name="permission"')
        self.assertEqual(self.save(ready).status_code, 403)
        self.assertEqual(Brick.objects.count(), self.initial)
        self.assertFalse(HistoryDecision.objects.exists())
        self.assertEqual(self.save(ready, permission="yes").status_code, 302)
        link = SolutionLink.objects.get()
        self.assertEqual((link.result, link.task.assignee), (self.result, self.member))
        self.assertEqual(HistoryDecision.objects.get().task_id, link.task_id)
        self.assertEqual(
            Activity.objects.filter(transition__kind="connection").count(), 2
        )

    def test_branch_inherits_project_and_honors_existing_work(self):
        fields = self.fields(self.single("Improve keyboard navigation"))
        fields["choice_0"] = f"branch:{self.active.pk}"
        review = self.review(fields)
        self.assertContains(review, "Accessibility")
        self.assertEqual(self.save(review).status_code, 302)
        alt = self.active.branches.get()
        self.assertEqual((alt.parent, alt.project), (self.root, "Accessibility"))
        self.assertEqual(HistoryDecision.objects.get().source_id, self.active.pk)
        self.assertTrue(self.active.activity.filter(transition__kind="link").exists())
        self.active.refresh_from_db()
        self.assertEqual(self.active.state, "open")

    def test_new_stays_independent(self):
        fields = self.fields(self.single(project="Interface"))
        self.assertEqual(self.save(self.review(fields)).status_code, 302)
        row = HistoryDecision.objects.get()
        task = Brick.objects.get(pk=row.task_id)
        self.assertEqual(
            (task.project, row.action, task.branch_of_id, row.source_id),
            ("Interface", "new", None, None),
        )
        self.assertFalse(SolutionLink.objects.exists())

    def test_stale_or_withdrawn_approval_cannot_be_used(self):
        fields = self.fields(self.single())
        fields["choice_0"] = f"reuse:{self.base.pk}"
        review = self.review(fields)
        self.result.decision = "changes"
        self.result.save()
        self.assertEqual(self.save(review).status_code, 409)
        self.assertFalse(HistoryDecision.objects.exists())

    def test_changed_active_source_and_changed_actor(self):
        fields = self.fields(self.single())
        fields["choice_0"] = f"branch:{self.active.pk}"
        review = self.review(fields)
        self.client.force_login(self.peer)
        self.assertEqual(self.save(review).status_code, 403)
        self.client.force_login(self.member)
        work.claim(self.peer, self.active.pk, self.active.version)
        self.assertEqual(self.save(review).status_code, 409)
        self.assertEqual(Brick.objects.count(), self.initial)

    def test_hidden_archived_pending_and_forged_ids(self):
        hidden = work.create_goal(self.member, "Out of scope", "Unlisted", uuid4())
        work.set_archived(
            self.member, self.active.pk, self.active.version, removed=True
        )
        self.result.decision = "pending"
        self.result.save()
        catalog = Catalog(self.root)
        self.assertNotIn(hidden.pk, catalog.titles)
        self.assertNotIn(self.active.pk, catalog.titles)
        self.assertNotIn(self.base.pk, catalog.results)
        fields = self.fields(self.single())
        for forged in [
            f"branch:{hidden.pk}",
            f"branch:{self.active.pk}",
            f"extend:{self.base.pk}",
            f"reuse:{self.base.pk}",
        ]:
            self.assertEqual(
                self.client.post("/plan/", dict(fields, choice_0=forged)).status_code,
                400,
            )
        self.assertFalse(HistoryDecision.objects.exists())

    def test_mixed_project_review_rolls_back_then_records_decisions(self):
        draft = self.client.post(
            "/plan/",
            dict(
                action="draft",
                brief="Apply compact layout. Measure speed. Document the settings.",
            ),
        )
        fields = dict(
            self.fields(draft),
            name="Test project",
            choice_0=f"reuse:{self.base.pk}",
            choice_1=f"extend:{self.base.pk}",
        )
        review = self.review(fields)
        self.assertEqual(review.context["count"], 2)
        with patch(
            "hiveapp.connections.update", side_effect=work.WorkError("Link failed")
        ):
            self.assertEqual(self.save(review, permission="yes").status_code, 400)
        self.assertEqual(Brick.objects.count(), self.initial)
        self.assertFalse(HistoryDecision.objects.exists())
        self.assertFalse(Activity.objects.exists())
        self.assertEqual(self.save(review, permission="yes").status_code, 302)
        self.assertEqual(Brick.objects.filter(project="Test project").count(), 2)
        self.assertEqual(HistoryDecision.objects.count(), 3)
        self.assertEqual(SolutionLink.objects.get().result, self.result)

    def test_changed_title_resets_link_and_rechecks_duplicates(self):
        fields = self.fields(self.single("An unrelated job"))
        changed = self.client.post("/plan/", dict(fields, title_0="Compact layout"))
        self.assertEqual(changed.context["stage"], "edit")
        self.assertContains(changed, "Possible duplicate")
        self.assertFalse(HistoryDecision.objects.exists())

    def test_optional_rerank_and_fallback_stay_private(self):
        with patch(
            "hiveapp.history_review.ask_model",
            side_effect=lambda pairs: score_batch([0.5] * len(pairs)),
        ) as worker:
            fields = self.fields(self.single())
            worker.assert_not_called()
            fields.update(action="rank", card=1)
            response = self.client.post("/plan/", fields)
            self.assertEqual(response.context["plan"]["tasks"][0]["method"], "ABC")
            self.assertNotIn("Private sample evidence", str(worker.call_args))
            self.assertEqual(len(worker.call_args.args[0][0]), 3)
        with patch("hiveapp.history_review.ask_model", return_value=None):
            fallback = self.client.post("/plan/", fields)
            self.assertEqual(fallback.context["plan"]["tasks"][0]["method"], "AB")
            self.assertContains(fallback, "Showing graph suggestions")
        self.assertIsNone(ask_model([("solution", "task", "a")] * 33))
        self.assertIsNone(ask_model([("solution", "task", "x" * 161)]))
        self.assertIsNone(ask_model([("solution", "task", "é")]))
        self.assertEqual(
            self.client.post("/plan/", dict(fields, card=0)).status_code, 400
        )
        self.assertFalse(HistoryDecision.objects.exists())

    def test_learning_from_previous_uses_via_review(self):
        for i in range(4):
            task = Brick.objects.create(
                parent=self.root,
                title=f"Polish menu {i}",
                criteria="Check states",
                state="done",
                assignee=self.peer,
            )
            Finding.objects.create(
                brick=task,
                author=self.peer,
                reviewer=self.member,
                kind="delivery",
                decision="accepted",
                summary="Ready",
            )
        for title in ("Kiosk checkout controls", "Kiosk welcome screen"):
            example = Brick.objects.create(
                parent=self.root,
                title=title,
                criteria="Private project detail",
                creator=self.member,
            )
            SolutionLink.objects.create(
                task=example,
                result=self.result,
                actor=self.member,
                reason="Earlier use",
            )
        draft = self.single("Improve kiosk readability")
        with patch(
            "hiveapp.history_review.ask_model",
            side_effect=lambda pairs: score_batch(
                [-1.0 if title == self.base.title else 1.0 for _, _, title in pairs]
            ),
        ) as worker:
            response = self.client.post(
                "/plan/", dict(self.fields(draft), action="rank", card=1)
            )
        solutions = [
            r for r in response.context["plan"]["tasks"][0]["matches"] if r["result"]
        ]
        self.assertEqual(len(solutions), 3)
        self.assertEqual(solutions[0]["id"], self.base.pk)
        self.assertEqual(solutions[0]["signals"]["term"], "kiosk")
        self.assertNotIn("C", solutions[0]["signals"])
        self.assertNotIn("Private project detail", str(worker.call_args))
        self.assertContains(response, "Terms · kiosk")
        self.assertContains(response, "Learned from prior use")
        ready = self.review(
            dict(self.fields(response), choice_0=f"reuse:{self.base.pk}")
        )
        self.assertEqual(self.save(ready).status_code, 302)
        audit = HistoryDecision.objects.get()
        self.assertEqual(audit.offered["positions"][str(self.base.pk)]["term"], "kiosk")
        self.assertEqual(audit.source_id, self.base.pk)

    def test_topic_nomination_survives_review_and_receipt(self):
        source = Brick.objects.create(
            parent=self.root,
            title="Upload photographs and pictures",
            criteria="Verify preview",
            state="done",
            assignee=self.peer,
        )
        for i in range(6):
            task = Brick.objects.create(
                parent=self.root,
                title=f"Polish menu {i}",
                criteria="Check states",
                state="done",
                assignee=self.peer,
            )
            Finding.objects.create(
                brick=task,
                author=self.peer,
                reviewer=self.member,
                kind="delivery",
                decision="accepted",
                summary="Ready",
            )
        Finding.objects.create(
            brick=source,
            author=self.peer,
            reviewer=self.member,
            kind="delivery",
            decision="accepted",
            summary="Ready",
        )
        draft = self.single("Attach a screenshot")
        with patch(
            "hiveapp.history_review.ask_model",
            side_effect=lambda pairs: score_batch(
                [-2.0 if title == source.title else 1.0 for _, _, title in pairs]
            ),
        ):
            ranked = self.client.post(
                "/plan/", dict(self.fields(draft), action="rank", card=1)
            )
        solutions = [
            r for r in ranked.context["plan"]["tasks"][0]["matches"] if r["result"]
        ]
        self.assertEqual(len(solutions), 3)
        self.assertEqual(solutions[0]["id"], source.pk)
        self.assertNotIn("C", solutions[0]["signals"])
        self.assertContains(ranked, "Topic · file, image")
        ready = self.review(dict(self.fields(ranked), choice_0=f"reuse:{source.pk}"))
        self.assertEqual(self.save(ready).status_code, 302)
        audit = HistoryDecision.objects.get()
        self.assertEqual(
            audit.offered["positions"][str(source.pk)]["topic"], "file, image"
        )
        self.assertEqual(audit.source_id, source.pk)

    def test_fourth_model_candidate_can_be_chosen_as_third_solution(self):
        extra = []
        for title in ("Visual tokens", "Larger margins", "Responsive charts"):
            task = Brick.objects.create(
                parent=self.root,
                title=title,
                criteria="Check example",
                state="done",
                assignee=self.peer,
            )
            Finding.objects.create(
                brick=task,
                author=self.peer,
                reviewer=self.member,
                kind="delivery",
                decision="accepted",
                summary="Ready",
            )
            extra.append(task)
        SolutionLink.objects.create(
            task=extra[1], result=self.result, actor=self.member, reason="Adapt layout"
        )
        draft = self.single("Style the dashboard")
        values = {t.title: 10.0 - i for i, t in enumerate([self.base, *extra])}
        with patch(
            "hiveapp.history_review.ask_model",
            side_effect=lambda pairs: score_batch(
                [values.get(title, 0.0) for _, _, title in pairs]
            ),
        ):
            ranked = self.client.post(
                "/plan/", dict(self.fields(draft), action="rank", card=1)
            )
        item = ranked.context["plan"]["tasks"][0]
        solutions = [m for m in item["matches"] if m["result"]]
        ids = [r["id"] for r in solutions]
        self.assertEqual(ids, [self.base.pk, extra[0].pk, extra[2].pk])
        self.assertContains(ranked, "Qwen #4")
        self.assertContains(ranked, "Separate line of work")
        ready = self.review(dict(self.fields(ranked), choice_0=f"reuse:{ids[2]}"))
        self.assertEqual(self.save(ready).status_code, 302)
        audit = HistoryDecision.objects.get()
        self.assertEqual(audit.offered["positions"][str(ids[2])]["C"], 4)
        self.assertEqual(audit.offered["solutions"], ids)
        self.assertEqual(audit.source_id, ids[2])

    def test_three_distinct_solutions_in_form_and_receipt(self):
        branches = [self.active]
        for title in ("Document component states", "Document a keyboard example"):
            branches.append(Brick.objects.create(parent=self.root, creator=self.member,
                                                 title=title, criteria="Show a working example"))
        for i in range(7):
            task = Brick.objects.create(
                parent=self.root,
                title=f"Document component {i}",
                criteria="Give an example",
                state="done",
                assignee=self.peer,
            )
            Finding.objects.create(
                brick=task,
                author=self.peer,
                reviewer=self.member,
                kind="delivery",
                decision="accepted",
                summary="Ready",
            )
        draft = self.single("Describe component patterns")
        initial = draft.context["plan"]["tasks"][0]
        self.assertEqual(len([m for m in initial["matches"] if m["result"]]), 3)
        with patch(
            "hiveapp.history_review.ask_model",
            side_effect=lambda pairs: score_batch(
                [float(i) for i in range(len(pairs))]
            ),
        ):
            ranked = self.client.post(
                "/plan/", dict(self.fields(draft), action="rank", card=1)
            )
        item = ranked.context["plan"]["tasks"][0]
        solutions = [m for m in item["matches"] if m["result"]]
        self.assertEqual([m["rank"] for m in solutions], [1, 2, 3])
        ids = [m["id"] for m in solutions]
        self.assertEqual(len(set(ids)), 3)
        self.assertContains(ranked, 'data-list="solutions"', count=1)
        self.assertContains(ranked, 'data-list="branches"', count=1)
        self.assertContains(ranked, "Qwen #1")
        self.assertCountEqual(
            [m["id"] for m in item["matches"] if not m["result"]],
            [branch.pk for branch in branches],
        )
        hidden = next(i for i in Catalog(self.root).results if i not in ids)
        bad = dict(self.fields(ranked), choice_0=f"reuse:{hidden}")
        self.assertEqual(self.client.post("/plan/", bad).status_code, 400)
        self.assertFalse(HistoryDecision.objects.exists())
        ready = self.review(dict(self.fields(ranked), choice_0=f"reuse:{ids[2]}"))
        self.assertEqual(self.save(ready).status_code, 302)
        audit = HistoryDecision.objects.get()
        self.assertEqual(audit.offered["solutions"], ids)
        self.assertEqual(audit.offered["method"], "ABC")
        self.assertEqual(audit.offered["policy"], f"{learning.METHOD}-v0.20")
        self.assertEqual(audit.source_id, ids[2])
        self.assertEqual(
            audit.offered["positions"][str(ids[2])], solutions[2]["signals"]
        )

    def test_large_pool_keeps_model_budget_and_separate_lists(self):
        for i in range(40):
            Brick.objects.create(
                parent=self.root,
                title=f"Accessibility check {i}",
                criteria="Try a keyboard",
                state="open",
            )
        fields = self.fields(self.single("Keyboard alternatives"))
        with patch(
            "hiveapp.history_review.ask_model",
            side_effect=lambda pairs: score_batch(
                [float(i) for i in range(len(pairs))]
            ),
        ) as worker:
            ranked = self.client.post("/plan/", dict(fields, action="rank", card=1))
        self.assertEqual(len(worker.call_args.args[0]), 32)
        card = ranked.context["plan"]["tasks"][0]
        self.assertEqual(sum(bool(m["result"]) for m in card["matches"]), 1)
        self.assertEqual(sum(not m["result"] for m in card["matches"]), 3)
        refresh = self.client.post(
            "/plan/", dict(self.fields(ranked), action="refresh", card=1)
        )
        self.assertEqual(refresh.context["plan"]["tasks"][0]["method"], "AB")
        self.assertFalse(HistoryDecision.objects.exists())

    def test_comparison_group_cannot_be_broken_by_reuse(self):
        r = self.client.post("/plan/", dict(action="draft", brief="Try two layouts."))
        fields = self.fields(r)
        fields["choice_0"] = f"reuse:{self.base.pk}"
        self.assertEqual(self.client.post("/plan/", fields).status_code, 400)
        self.assertFalse(HistoryDecision.objects.exists())

    def test_existing_work_note_is_not_a_new_task(self):
        r = self.client.post(
            "/plan/",
            dict(
                action="draft",
                brief="Apply compact layout. We already have compact layout.",
            ),
        )
        items = r.context["plan"]["tasks"]
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["strong"])
        self.assertEqual(items[0]["matches"][0]["id"], self.base.pk)
