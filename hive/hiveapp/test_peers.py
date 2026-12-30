import io
import json
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings

from . import accounts, peers, work
from .identity import helper_account
from .models import Activity, Brick, Finding, PeerCheck, SolutionLink
from .nectar import build_id


SUBMISSION = {"kind": "observation", "summary": "Every search recovered a source.",
              "evidence": "Four queries against the saved links."}
QUESTION = {"question": "Did every query recover both sources?",
            "basis": "There are two recorded sources for each query."}
ANSWER = {"position": "stand", "answer": "The original claim covers at least one source.",
          "evidence": "Count the intersections. Each contains one result."}


def command(action, *, body=None, name="peer", **options):
    buffer = io.StringIO()
    stream = io.TextIOWrapper(io.BytesIO(json.dumps(body).encode()))
    with patch("sys.stdin", stream):
        call_command(name, action, stdout=buffer, **options)
    return buffer.getvalue()


@override_settings(SPARK_OPERATOR_REVIEW=True)
class PeerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model()
        cls.reviewer = user.objects.create_user("reader", is_staff=True)
        cls.author = user.objects.create_user("author")
        command("enable", name="local_helper")
        cls.assistant = helper_account()
        cls.root = Brick.objects.get(pk=build_id())
        cls.task = Brick.objects.create(parent=cls.root, title="Search check", criteria="Verify the sources")
        cls.sources = [
            Brick.objects.create(parent=cls.root, title=label, criteria="Confirm the result")
            for label in ("First reference", "Second reference")
        ]
        cls.route = f"/tasks/{cls.task.pk}/"

    def submit(self, actor=None, mode="", **extra):
        actor = actor or self.author
        work.claim(actor, self.task.pk, 1)
        return work.submit(actor, self.task.pk, 2, {**SUBMISSION, "peer_mode": mode, **extra})

    def post(self, actor, action, version, status=302, **body):
        self.client.force_login(actor)
        response = self.client.post(self.route + "act/", {"action": action, "version": version, **body})
        self.assertEqual(response.status_code, status)
        return response

    def test_member_question_answer_and_check_keeps_original_markers(self):
        result = self.submit()
        self.post(self.author, "peer_ask", 3, 403, **QUESTION)
        self.post(self.reviewer, "peer_ask", 3, 400, question="Why?", basis=" ")
        self.post(self.reviewer, "peer_ask", 3, **QUESTION)
        page = self.client.get(self.route)
        self.assertContains(page, QUESTION["question"])
        self.assertNotContains(page, "Accept result")
        self.assertContains(page, "Request changes")
        self.post(self.reviewer, "review", 4, 409, decision="accepted", note="Unanswered")
        self.post(self.reviewer, "peer_ask", 4, 409, **QUESTION)
        self.post(self.reviewer, "peer_answer", 4, 403, result=result.pk, **ANSWER)
        self.post(self.author, "peer_answer", 4, 409, result=result.pk + 1, **ANSWER)
        self.assertContains(self.client.get(self.route), "Reply to the check")
        self.post(self.author, "peer_answer", 4, result=result.pk, **ANSWER)
        self.post(self.author, "peer_answer", 5, 409, result=result.pk, **ANSWER)
        self.post(self.author, "review", 5, 403, decision="accepted", note="My own work")
        self.post(self.reviewer, "review", 4, 409, decision="accepted", note="Stale")
        progress = self.client.get("/progress/data/").json()
        self.assertEqual(progress["peerStages"][str(self.task.pk)], "Verify reply")
        self.assertContains(self.client.get(self.route), "Accept result")
        self.post(self.reviewer, "review", 5, decision="accepted", note="Recounted all four.")
        progress = self.client.get("/progress/data/").json()
        self.assertEqual(progress["peerStages"], {})
        self.assertEqual(progress["findings"][0]["submittedStep"], progress["history"][1]["id"])
        self.assertEqual(progress["findings"][0]["reviewStep"], progress["history"][-1]["id"])
        self.assertContains(self.client.get(self.route), "Verified")
        self.assertEqual(Finding.objects.get(pk=result.pk).summary, SUBMISSION["summary"])

    def test_workspace_controls_and_prompt_follow_the_signed_in_role(self):
        work.claim(self.author, self.task.pk, 1)
        self.client.force_login(self.author)
        self.assertContains(self.client.get(self.route), 'name="peer_mode"')
        self.post(self.author, "submit", 2, **SUBMISSION)
        self.assertNotContains(self.client.get(self.route), 'name="question"')
        self.client.force_login(self.reviewer)
        page = self.client.get(self.route)
        self.assertContains(page, 'data-peer-controls')
        self.assertContains(page, 'data-copy-brief')
        self.assertContains(page, 'value="peer_ask"')
        self.assertContains(page, 'value="peer_start"')
        self.assertContains(page, "Find the weakest assumption.")
        self.assertContains(page, SUBMISSION["summary"])
        self.assertNotContains(page, self.sources[-1].title)
        self.post(self.reviewer, "peer_ask", 3, **QUESTION)
        self.assertNotContains(self.client.get(self.route), "data-copy-brief")
        self.client.force_login(self.author)
        page = self.client.get(self.route)
        self.assertContains(page, 'data-copy-brief')
        self.assertContains(page, 'value="peer_answer"')
        self.assertContains(page, 'Recheck the claim against the original criterion.')
        self.assertNotContains(page, 'value="review"')
        self.assertContains(page, 'name="version" value="4"')

    def test_reused_solution_carries_the_earlier_verified_check(self):
        source = self.submit(mode="history")
        peers.post_answer(self.author, self.task.pk, 4, source.pk, ANSWER)
        work.review(self.reviewer, self.task.pk, 5, "accepted", "Independently checked the IDs.")
        other = self.sources[-1]
        SolutionLink.objects.create(task=other, result=source, actor=self.reviewer, reason="Reuse")
        work.claim(self.assistant, other.pk, 1)
        target = work.submit(self.assistant, other.pk, 2, {**SUBMISSION, "peer_mode": "history"})
        self.assertIn("earlier check", target.peer_check.question)
        self.assertIn("Independently checked", target.peer_check.basis)
        self.assertIn("What case would fail", target.peer_check.basis)
        self.assertEqual(target.peer_check.sources[0]["kind"], "Member-linked")
        self.assertEqual(len(target.peer_check.sources), 1)

    def test_operator_default_and_return_to_builder_keep_question_distinct_from_verdict(self):
        work.claim(self.assistant, self.task.pk, 1)
        with patch.dict("os.environ", {"SPARK_PEER_MODE": "skeptic"}):
            command("submit", name="local_helper", task=self.task.pk, task_version=2, body=SUBMISSION)
        job = json.loads(command("queue"))
        self.assertEqual(job["role"], "skeptic")
        peers.post_from_queue(self.task.pk, 4, job["result"], QUESTION)
        peers.post_from_queue(self.task.pk, 5, job["result"], {**ANSWER, "position": "revise"}, reply=True)
        self.post(self.reviewer, "review", 6, decision="changes", note="Separate the two scores.")
        returned = json.loads(command("queue", name="local_helper"))
        self.assertEqual(returned["last_check"]["question"], QUESTION["question"])
        self.assertEqual(returned["last_check"]["evidence"], ANSWER["evidence"])
        self.assertEqual(returned["changes_requested"], "Separate the two scores.")
        counts = json.loads(command("stats"))["skeptic"]
        self.assertEqual((counts["revise"], counts["changes"], counts["accepted"]), (1, 1, 0))
        self.assertNotIn("question", counts)

    def test_history_checks_linked_sources_and_keeps_snapshot(self):
        for task in self.sources:
            work.claim(self.author, task.pk, 1)
            source = work.submit(self.author, task.pk, 2, SUBMISSION)
            work.review(self.reviewer, task.pk, 3, "accepted", "Checked")
            SolutionLink.objects.create(task=self.task, result=source, actor=self.author, reason="Used earlier work")
        result = self.submit(mode="history")
        check = result.peer_check
        self.assertEqual(len(check.sources), 2)
        self.assertIn("one contribution", check.question)
        self.assertEqual(check.sources[0]["kind"], "Author-linked")
        self.task.references.all().delete()
        check.refresh_from_db()
        self.assertEqual(len(check.sources), 2)
        self.assertTrue(check.asked)
        self.assertFalse(list(peers.jobs()))

    def test_history_fallback_excludes_archived_and_unrelated_records(self):
        for task in (self.sources[-1], Brick.objects.create(title="Outside", criteria="Other")):
            work.claim(self.author, task.pk, 1)
            source = work.submit(self.author, task.pk, 2, SUBMISSION)
            work.review(self.reviewer, task.pk, 3, "accepted", "Checked")
            SolutionLink.objects.create(task=self.task, result=source, actor=self.author, reason="Should stay hidden")
            if task.parent_id:
                work.set_archived(self.reviewer, task.pk, 4, removed=True)
        check = self.submit(mode="history").peer_check
        self.assertEqual(check.sources, [])
        self.assertIn("Original criterion", check.basis)
        self.assertIn(self.task.criteria[:30], check.basis)

    def test_revision_requires_a_new_submission_and_cites_original_review(self):
        first = self.submit(mode="history")
        self.post(self.author, "peer_answer", 4, result=first.pk, **{**ANSWER, "position": "revise"})
        self.post(self.reviewer, "review", 5, 409, decision="accepted", note="Ignored a revision")
        self.post(self.reviewer, "review", 5, decision="changes", note="Report coverage separately.")
        self.post(self.author, "submit", 6, peer_mode="history", **SUBMISSION)
        second = self.task.findings.get(decision="pending")
        self.assertIn("Report coverage separately.", second.peer_check.basis)
        self.assertEqual(second.peer_check.sources[0]["result"], first.pk)
        self.assertEqual(PeerCheck.objects.get(result=first).stage, "Returned")
        self.post(self.author, "peer_answer", 8, 409, result=first.pk, **ANSWER)
        self.post(self.author, "peer_answer", 8, result=second.pk, **{**ANSWER, "position": "unknown"})
        self.post(self.reviewer, "review", 9, 409, decision="accepted", note="Still uncertain")
        self.assertEqual(self.task.findings.count(), 2)

    def test_unresolved_reply_remains_blocked_until_returned(self):
        work.claim(self.author, self.task.pk, 1)
        self.post(self.author, "submit", 2, **SUBMISSION, peer_mode="experimenter")
        result = self.task.findings.get()
        job = json.loads(command("queue"))
        self.assertEqual(job["role"], "experimenter")
        self.assertFalse(job["assistant_author"])
        self.assertContains(self.client.get(self.route), "Awaiting peer")
        self.post(self.reviewer, "review", 4, 409, decision="accepted", note="Skip the queue")
        command("ask", task=self.task.pk, task_version=job["version"], result=result.pk, body=QUESTION)
        self.post(self.author, "peer_answer", 5, result=result.pk, position="unknown",
                  answer="I could not verify this.", evidence="The original sample is missing.")
        self.assertContains(self.client.get(self.route), "Needs changes")
        self.post(self.reviewer, "review", 6, 409, decision="accepted", note="Skip the recheck")
        self.post(self.reviewer, "review", 6, decision="changes", note="Recover the sample.")
        stats = json.loads(command("stats"))["experimenter"]
        self.assertEqual((stats["unknown"], stats["changes"], stats["accepted"]), (1, 1, 0))

    def test_bad_mode_rolls_back_submission(self):
        work.claim(self.author, self.task.pk, 1)
        self.post(self.author, "submit", 2, 400, peer_mode="bogus", **SUBMISSION)
        self.assertFalse(self.task.findings.exists())
        self.task.refresh_from_db()
        self.assertEqual(self.task.version, 2)

    def test_escaped_history_and_reply(self):
        result = self.submit()
        self.post(self.reviewer, "peer_ask", 3, question="<script>123</script>", basis="<img src=x>")
        self.post(self.author, "peer_answer", 4, result=result.pk, **{**ANSWER, "answer": "<b>pass</b>"})
        page = self.client.get(self.route)
        self.assertContains(page, "&lt;script&gt;123&lt;/script&gt;")
        self.assertContains(page, "&lt;b&gt;pass&lt;/b&gt;")
        self.assertNotContains(page, "<img src=x>")

    def verify_followup(self, opening):
        result = self.submit(mode="history", next_title="Next idea", next_criteria="Separate test")
        self.post(self.author, "peer_answer", 4, result=result.pk, **ANSWER)
        self.post(self.reviewer, "review", 5, decision="accepted", note="Verified",
                  open_followup="yes" if opening else "")
        self.assertEqual(Brick.objects.filter(source=result).exists(), opening)

    def test_approval_does_not_open_the_next_goal_implicitly_after_a_check(self):
        self.verify_followup(False)

    def test_deliberate_followup_works(self):
        self.verify_followup(True)

    def test_worker_session_with_distinct_roles(self):
        work.claim(self.assistant, self.task.pk, 1)
        command("submit", name="local_helper", task=self.task.pk, task_version=2,
                body={**SUBMISSION, "peer_mode": "historian"})
        result = self.task.findings.get()
        job = json.loads(command("queue"))
        self.assertEqual((job["task"], job["result"], job["role"]), (self.task.pk, result.pk, "historian"))
        self.assertFalse(command("inbox"))
        params = dict(task=self.task.pk, task_version=4, result=result.pk)
        for body in ({**QUESTION, "actor": "invented"}, {**QUESTION, "basis": " "}, {"question": 5}):
            with self.assertRaises(CommandError):
                command("ask", body=body, **params)
        command("ask", body=QUESTION, **params)
        with self.assertRaises(CommandError):
            command("ask", body=QUESTION, **params)
        actor = Activity.objects.order_by("-pk").first().actor
        self.assertFalse(actor.has_usable_password() or actor.is_active or actor.is_staff)
        self.assertNotEqual(actor, self.assistant)
        self.assertEqual(command("queue"), "")
        inbox = json.loads(command("inbox"))
        self.assertEqual(inbox["record"]["basis"], QUESTION["basis"])
        self.assertEqual(inbox["role"], "builder")
        self.assertEqual(inbox["version"], 5)
        with self.assertRaises(CommandError):
            command("answer", body=ANSWER, **params)
        params["task_version"] = 5
        command("answer", body=ANSWER, **params)
        self.assertEqual(command("inbox"), "")
        result.refresh_from_db()
        self.assertEqual(result.decision, "pending")
        self.post(self.reviewer, "review", 6, decision="accepted", note="I replayed the search.")

    def test_no_assistant_impersonation_of_a_human_or_writes_to_returned_task(self):
        result = self.submit()
        self.post(self.reviewer, "peer_start", 3, peer_mode="skeptic")
        peers.post_from_queue(self.task.pk, 4, result.pk, QUESTION)
        self.assertEqual(command("inbox"), "")
        with self.assertRaises(work.WorkError):
            peers.post_from_queue(self.task.pk, 5, result.pk, ANSWER, reply=True)
        self.post(self.reviewer, "review", 5, decision="changes", note="Return to the author")
        self.post(self.author, "peer_answer", 6, 409, result=result.pk, **ANSWER)

    def test_archived_queue_unavailable_and_stale_assignment_rejected(self):
        result = self.submit(self.assistant, "skeptic")
        work.set_archived(self.reviewer, self.task.pk, 4, removed=True)
        self.assertEqual(command("queue"), "")
        with self.assertRaises(work.WorkError):
            peers.post_from_queue(self.task.pk, 5, result.pk, QUESTION)
        work.set_archived(self.reviewer, self.task.pk, 5, removed=False)
        with self.assertRaises(work.WorkError):
            peers.post_from_queue(self.task.pk, 4, result.pk, QUESTION)
        self.post(self.reviewer, "review", 6, decision="changes", note="No worker today")
        self.assertEqual(command("queue"), "")

    def test_operator_filters_apply_before_serializing_either_queue(self):
        first = self.submit(self.assistant, "skeptic")
        other = self.sources[0]
        work.claim(self.assistant, other.pk, 1)
        second = work.submit(self.assistant, other.pk, 2, {
            **SUBMISSION, "summary": "Do not include this other claim", "peer_mode": "historian",
        })
        for action, version in (("queue", 4), ("inbox", 5)):
            with self.subTest(action=action), patch.object(peers, "packet", wraps=peers.packet) as packet:
                scoped = command(action, result=first.pk)
                self.assertEqual(json.loads(scoped)["task"], self.task.pk)
                self.assertNotIn("other claim", scoped)
                self.assertEqual(command(action, task=self.task.pk, result=second.pk), "")
                self.assertEqual(command(action, result=first.pk, task_version=version-1), "")
                packet.assert_called_once()
                self.assertEqual(json.loads(command(action, task=other.pk, task_version=version))["result"], second.pk)
                for bad in ({"task": 0}, {"result": 10**20}, {"task_version": version}, {"builder": Path("x")}):
                    with self.assertRaises(CommandError):
                        command(action, **bad)
            if action == "queue":
                for result in (first, second):
                    peers.post_from_queue(result.brick_id, version, result.pk, QUESTION)
        with self.assertRaises(CommandError):
            command("stats", result=first.pk)

    def test_missing_workspace_cannot_fall_back_to_every_root(self):
        result = self.submit(self.author, "skeptic")
        peers.post_from_queue(self.task.pk, 4, result.pk, QUESTION)
        check = PeerCheck.objects.get(result=result)
        with patch.object(peers, "build_id", return_value=None):
            self.assertEqual(json.loads(command("stats")), {})
            self.assertEqual(command("queue"), "")
            self.assertEqual(peers.handoff(result, self.author, check), "")
            with self.assertRaises(work.WorkError):
                peers.post_answer(self.author, self.task.pk, 5, result.pk, ANSWER)

    @override_settings(SPARK_OPERATOR_REVIEW=False)
    def test_disabled_operator_cannot_be_enabled_by_helper_defaults_or_queue_flags(self):
        work.claim(self.assistant, self.task.pk, 1)
        with patch.dict("os.environ", {"SPARK_PEER_MODE": "skeptic"}), self.assertRaises(CommandError):
            command("submit", name="local_helper", task=self.task.pk, task_version=2, body=SUBMISSION)
        self.assertFalse(Finding.objects.exists())
        self.assertFalse(PeerCheck.objects.exists())
        work.submit(self.assistant, self.task.pk, 2, SUBMISSION)
        self.client.force_login(self.reviewer)
        page = self.client.get(self.route)
        self.assertNotContains(page, "data-copy-brief")
        self.assertNotContains(page, 'value="skeptic"')
        self.assertContains(page, 'value="history"')
        for action in ("queue", "inbox", "ask", "answer", "round"):
            with self.assertRaisesMessage(CommandError, "disabled"):
                command(action)
        # A local helper cannot respond without an operator. Avoid opening a blocked check.
        self.post(self.reviewer, "peer_start", 3, 403, peer_mode="history")
        self.post(self.reviewer, "peer_ask", 3, 403, **QUESTION)
        human_task = self.sources[0]
        work.claim(self.author, human_task.pk, 1)
        work.submit(self.author, human_task.pk, 2, {**SUBMISSION, "peer_mode": "history"})
        self.assertTrue(PeerCheck.objects.get().asked)
        self.assertFalse(list(peers.jobs(replies=True)))

    def test_operator_disablement_or_inactive_participants_hide_pending_packets(self):
        result = self.submit(mode="skeptic")
        with override_settings(SPARK_OPERATOR_REVIEW=False):
            self.assertFalse(list(peers.jobs()))
            with self.assertRaises(work.WorkError):
                peers.post_from_queue(self.task.pk, 4, result.pk, QUESTION)
        self.author.is_active = False
        self.author.save(update_fields=["is_active"])
        self.assertFalse(list(peers.jobs()))
        with self.assertRaises(work.WorkError):
            peers.post_from_queue(self.task.pk, 4, result.pk, QUESTION)

    def test_member_suspension_cancels_unasked_job_before_adapter_even_after_reactivation(self):
        originator = get_user_model().objects.create_user("originator", password=token_urlsafe(24))
        result = self.submit(self.assistant)
        peers.request_check(originator, self.task.pk, 3, "skeptic")
        self.assertEqual(json.loads(command("queue"))["result"], result.pk)
        self.client.force_login(self.reviewer)
        with patch("hiveapp.management.commands.peer.run_adapter") as adapter:
            for action in ("suspend", "reactivate"):
                res = self.client.post("/team/", {"action": action, "member_id": originator.pk})
                self.assertEqual(res.status_code, 302)
                self.assertEqual(command("queue"), "")
                with self.assertRaisesMessage(CommandError, "unavailable"):
                    command("round", task=self.task.pk, task_version=4, result=result.pk,
                            challenger=Path(peers.__file__), builder=Path(work.__file__))
                adapter.assert_not_called()
        self.task.refresh_from_db()
        self.assertEqual(self.task.version, 5)
        self.assertEqual(self.task.activity.latest("pk").transition["stage"], "Cancelled")
        self.assertFalse(PeerCheck.objects.filter(result=result).exists())
        peers.request_check(self.reviewer, self.task.pk, 5, "skeptic")
        with self.assertRaises(work.WorkError):
            peers.post_from_queue(self.task.pk, 4, result.pk, QUESTION)
        self.assertEqual(json.loads(command("queue"))["version"], 6)

    def test_suspension_revokes_builder_inbox_without_losing_the_existing_question(self):
        originator = get_user_model().objects.create_user("originator", password=token_urlsafe(24))
        result = self.submit(self.assistant)
        peers.request_check(originator, self.task.pk, 3, "skeptic")
        peers.post_from_queue(self.task.pk, 4, result.pk, QUESTION)
        self.assertEqual(json.loads(command("inbox"))["result"], result.pk)
        for active in (False, True):
            self.assertTrue(accounts.set_member_access(str(originator.pk), active))
            self.assertEqual(command("inbox"), "")
        self.task.refresh_from_db()
        with self.assertRaises(work.WorkError):
            peers.post_from_queue(self.task.pk, self.task.version, result.pk, ANSWER, reply=True)
        check = PeerCheck.objects.get(result=result)
        self.assertEqual(check.question, QUESTION["question"])
        self.assertIsNone(check.answered)
        self.assertFalse(check.can_accept)
        self.assertEqual(check.stage, "Cancelled")
        self.client.force_login(self.reviewer)
        page = self.client.get(f"/tasks/{self.task.pk}/")
        self.assertContains(page, 'data-peer-stage="Cancelled"')
        self.assertContains(page, "The operator handoff was cancelled")
        self.assertNotContains(page, "Waiting for Local helper")
        board = self.client.get("/progress/data/").json()
        self.assertEqual(board["peerStages"][str(self.task.pk)], "Cancelled")
        work.review(self.reviewer, self.task.pk, self.task.version, "changes", "Repeat the check.")

    def test_suspension_during_challenge_discards_late_output_and_skips_second_adapter(self):
        originator = get_user_model().objects.create_user("originator", password=token_urlsafe(24))
        result = self.submit(self.assistant)
        peers.request_check(originator, self.task.pk, 3, "skeptic")

        def delayed(*args):
            self.assertTrue(accounts.set_member_access(str(originator.pk), False))
            self.assertTrue(accounts.set_member_access(str(originator.pk), True))
            return QUESTION

        with patch("hiveapp.management.commands.peer.run_adapter", side_effect=delayed) as adapter:
            with self.assertRaisesMessage(CommandError, "No matching peer job remains"):
                command("round", task=self.task.pk, task_version=4, result=result.pk,
                        challenger=Path(peers.__file__), builder=Path(work.__file__))
            adapter.assert_called_once()
        self.assertEqual(command("inbox"), "")
        self.assertFalse(PeerCheck.objects.filter(result=result).exists())
        result.refresh_from_db()
        self.assertEqual(result.decision, Finding.Decision.PENDING)

    def test_an_existing_human_conversation_survives_suspension(self):
        originator = get_user_model().objects.create_user("originator", password=token_urlsafe(24))
        result = self.submit()
        peers.request_check(originator, self.task.pk, 3, "member", QUESTION)
        self.assertTrue(accounts.set_member_access(str(originator.pk), False))
        self.assertEqual(command("queue"), "")
        self.assertEqual(command("inbox"), "")
        self.post(self.author, "peer_answer", 4, result=result.pk, **ANSWER)
        self.assertTrue(PeerCheck.objects.get(result=result).can_accept)

    def test_suspended_author_cannot_reopen_old_queue_by_restoring_archived_task(self):
        author = get_user_model().objects.create_user("submitter", password=token_urlsafe(24))
        self.submit(author)
        peers.request_check(self.reviewer, self.task.pk, 3, "skeptic")
        work.set_archived(self.reviewer, self.task.pk, 4, removed=True)
        self.assertTrue(accounts.set_member_access(str(author.pk), False))
        self.task.refresh_from_db()
        work.set_archived(self.reviewer, self.task.pk, self.task.version, removed=False)
        self.task.refresh_from_db()
        with self.assertRaises(work.WorkError):
            peers.request_check(self.reviewer, self.task.pk, self.task.version, "skeptic")
        self.assertTrue(accounts.set_member_access(str(author.pk), True))
        self.assertEqual(command("queue"), "")

    def test_one_round_with_local_fixture_adapters(self):
        result = self.submit(self.assistant, "integrator")
        with TemporaryDirectory() as directory:
            a, b = [Path(directory, name + ".py") for name in ("peer", "builder")]
            for path, role, data in [(a, "integrator", QUESTION), (b, "builder", ANSWER)]:
                path.write_text(
                    "import sys, json\np = json.load(sys.stdin)\n"
                    f"assert p['role'] == {role!r}\n"
                    "assert p['role'] != 'builder' or 'question' in p['record']\n"
                    f"print(json.dumps({data!r}))\n", encoding="utf-8"
                )
            args = dict(task=self.task.pk, task_version=4, result=result.pk, challenger=a, builder=b)
            with self.assertRaises(CommandError):
                command("round", **{**args, "builder": a})
            command("round", **args)
            with self.assertRaises(CommandError):
                command("round", **args)
        self.assertTrue(PeerCheck.objects.get(result=result).can_accept)
        self.assertEqual(Finding.objects.get(pk=result.pk).decision, Finding.Decision.PENDING)

    def test_adapter_failure_leaves_a_resumable_inbox(self):
        result = self.submit(self.assistant, "experimenter")
        with TemporaryDirectory() as directory:
            a, b = [Path(directory, name + ".py") for name in ("peer", "builder")]
            a.write_text(f"import json\nprint(json.dumps({QUESTION!r}))", encoding="utf-8")
            b.write_text("print('no answer')", encoding="utf-8")
            with self.assertRaises(CommandError):
                command("round", task=self.task.pk, task_version=4, result=result.pk, challenger=a, builder=b)
        self.assertEqual(json.loads(command("inbox"))["version"], 5)
        self.assertEqual(command("queue"), "")
        self.assertFalse(PeerCheck.objects.get(result=result).can_accept)

    def test_preview_is_not_a_queued_check_and_does_not_change_the_result(self):
        result = self.submit()
        count = Activity.objects.count()
        for actor in (self.reviewer, self.author):
            self.client.force_login(actor)
            page = self.client.get(self.route)
            self.assertContains(page, 'data-peer-preview')
            self.assertNotContains(page, 'data-peer-stage')
            self.assertNotContains(page, 'Awaiting peer')
            self.assertEqual(b'data-copy-brief' in page.content, actor == self.reviewer)
            preview = page.context["peer_preview"]
            self.assertIsNone(getattr(preview.result, "peer_check", None))
        self.assertFalse(PeerCheck.objects.exists())
        self.assertEqual(Activity.objects.count(), count)
        self.task.refresh_from_db()
        self.assertEqual(self.task.version, 3)
        self.post(self.reviewer, "peer_start", 3, peer_mode="history")
        actual = PeerCheck.objects.get(result=result)
        self.assertEqual(actual.question, preview.question)
        self.assertEqual(actual.sources, preview.sources)
        page = self.client.get(self.route)
        self.assertNotContains(page, 'data-peer-preview')
        self.assertContains(page, 'data-peer-stage="Awaiting author"')
        self.assertNotContains(page, 'value="accepted"')

    def test_no_preview_for_archived_or_missing_results(self):
        result = self.submit()
        from django.utils import timezone
        result.brick.archived_at = timezone.now()
        self.assertIsNone(peers.preview(result, None))
        self.assertIsNone(peers.preview(None, None))
