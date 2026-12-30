import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from . import work
from .models import Activity, Brick, Finding
from .nectar import build_id
from .planner import assign_members, checklist_pieces

User = get_user_model()
FINDING = {"kind": "observation", "summary": "A second contributor could find the original note.",
           "evidence": "Open the handoff and follow its source link in another account.",
           "next_title": "Check the narrow layout", "next_criteria": "Record what the second person can read at phone width."}


class WorkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a, cls.b, cls.c = [User.objects.create_user(name) for name in ("mira", "nova", "scout")]

    def goal(self, title="Trace the handoff"):
        task = Brick.objects.create(parent_id=build_id(), creator=self.a, title=title, criteria="A peer can repeat the handoff.")
        work.record(task, self.a, "opened the task")
        return task

    def test_handoff_is_one_change_and_cannot_rewrite_submitted_work(self):
        item = self.goal()
        work.claim(self.a, item.pk, 1)
        inactive = User.objects.create_user("inactive", is_active=False)
        for actor, version, recipient in [(self.c, 2, self.b.pk), (self.a, 1, self.b.pk),
                                          (self.a, 2, self.a.pk), (self.a, 2, inactive.pk)]:
            with self.assertRaises(work.WorkError):
                work.handoff(actor, item.pk, version, recipient)
        self.client.force_login(self.a)
        path = f"/tasks/{item.pk}/"
        self.assertContains(self.client.get(path), 'name="recipient"')
        self.assertEqual(self.client.post(path+"act/", {"action":"handoff", "version":2,
                                                       "recipient":self.b.pk}).status_code, 302)
        item.refresh_from_db()
        self.assertEqual((item.assignee, item.version, item.state), (self.b, 3, "working"))
        move = item.activity.get(actor=self.a, text__contains="handed")
        self.assertEqual((move.transition["before"]["owner"], move.transition["after"]["owner"]), ("mira","nova"))
        self.assertNotContains(self.client.get(path), 'name="recipient"')
        with self.assertRaises(work.WorkError):
            work.submit(self.a, item.pk, 3, FINDING)
        work.submit(self.b, item.pk, 3, FINDING)
        owner = User.objects.create_user("lead", is_staff=True)
        with self.assertRaises(work.WorkError):
            work.handoff(owner, item.pk, 4, self.c.pk)
        work.review(self.c, item.pk, 4, "changes", "Try another screen")
        work.handoff(owner, item.pk, 5, self.c.pk)
        self.assertEqual(item.findings.get().author, self.b)

    def test_remove_restore_excludes_hidden_work_and_protects_history(self):
        item = self.goal()
        available = self.goal("A separate, unarchived task")
        root = Brick.objects.get(pk=build_id())
        owner = User.objects.create_user("lead", is_staff=True)
        with self.assertRaises(work.WorkError):
            work.set_archived(owner, root.pk, root.version, removed=True)
        with self.assertRaises(work.WorkError):
            work.set_archived(self.b, item.pk, 1, removed=True)
        self.client.force_login(self.a)
        path = f"/tasks/{item.pk}/"
        before = self.client.get("/progress/data/").json()["total"]
        for code, version in [(409, 0), (302, 1), (409, 2)]:
            self.assertEqual(self.client.post(path+"act/", {"action":"archive","version":version}).status_code, code)
        page = self.client.get(path)
        self.assertContains(page, 'value="restore"')
        self.assertNotContains(page, 'value="claim"')
        self.assertNotContains(page, 'name="recipient"')
        data = self.client.get("/progress/data/").json()
        self.assertEqual(data["total"], before - 1)
        self.assertTrue(data["history"][-1]["delta"]["after"]["archived"])
        self.assertEqual(work.board_rows(root.pk)[0].total, before - 1)
        with self.assertRaises(work.WorkError):
            work.claim(self.a, item.pk, 2)
        work.distribute(owner, root.pk, root.version, [self.a.pk])
        item.refresh_from_db()
        available.refresh_from_db()
        self.assertEqual((item.state, item.assignee), ("open", None))
        self.assertEqual((available.state, available.assignee), ("working", self.a))
        work.set_archived(self.a, item.pk, 2, removed=False)
        work.handoff(self.a, item.pk, 3, self.b.pk)
        work.set_archived(self.b, item.pk, 4, removed=True)
        with self.assertRaises(work.WorkError):
            work.submit(self.b, item.pk, 5, FINDING)
        work.set_archived(owner, item.pk, 5, removed=False)
        result = work.submit(self.b, item.pk, 6, FINDING)
        work.set_archived(owner, item.pk, 7, removed=True)
        with self.assertRaises(work.WorkError):
            work.review(self.a, item.pk, 8, "accepted", "Checked.")
        work.set_archived(owner, item.pk, 8, removed=False)
        work.review(self.a, item.pk, 9, "accepted", "Checked.")
        self.assertEqual(item.findings.get().pk, result.pk)
        self.assertEqual(item.findings.get().author, self.b)

    def test_balanced_recursive_split_and_progress(self):
        occupied = self.goal()
        work.claim(self.a, occupied.pk, 1)
        root = self.goal("Build the shared editor")
        parts = [("Save the draft", "A reload restores it."), ("Show the author", "The second account sees the right person."),
                 ("Return a finding", "The reviewer can open the evidence.")]
        work.split(self.a, root.pk, 1, parts, "balance", [self.a.pk, self.b.pk, self.c.pk])
        leaves = list(root.children.order_by("pk"))
        self.assertEqual([b.assignee_id for b in leaves], [self.b.pk, self.c.pk, self.a.pk])
        self.assertTrue(all(b.criteria for b in leaves))
        work.split(self.b, leaves[0].pk, 1, [("Write", "Record a draft."), ("Restore", "Read the same draft.")], "open", [])
        leaves[0].refresh_from_db()
        self.assertIsNone(leaves[0].assignee)
        work.distribute(self.a, leaves[0].pk, leaves[0].version, [self.b.pk, self.c.pk])
        self.assertEqual(list(leaves[0].children.order_by("id").values_list("assignee_id", flat=True)), [self.b.pk, self.b.pk])
        aggregate = next(b for b in work.board_rows() if b.pk == root.pk)
        self.assertEqual((aggregate.finished, aggregate.total), (0, 4))

    def test_atomic_invalid_split_and_repeat_creation(self):
        key = uuid4()
        root = work.create_goal(self.a, "A goal", "Checkable", key)
        self.assertEqual(work.create_goal(self.a, "A goal", "Checkable", key).pk, root.pk)
        for pieces, mode, participants in [
            ([("A", "Done")], "open", []),
            ([("A", "Done"), ("", "Other")], "open", []),
            ([("A", "Done"), ("B", "Checked")], "balance", [9876543]),
        ]:
            with self.assertRaises(work.WorkError):
                work.split(self.a, root.pk, 1, pieces, mode, participants)
        root.refresh_from_db()
        self.assertEqual((root.version, root.state, root.children.count()), (1, "open", 0))
        self.assertEqual(root.activity.count(), 1)

    def test_outcomes_become_editable_drafts_before_any_tasks_are_created(self):
        criteria = "- [ ] Reply | A teammate sees the answer.\n- [x] Retired experiment\n2. Return an evidence link"
        root = Brick.objects.create(parent_id=build_id(), creator=self.a, title="Build the reply", criteria=criteria)
        pieces = [("Reply", "A teammate sees the answer."), ("Return an evidence link", "Return an evidence link")]
        self.assertEqual(checklist_pieces(criteria), pieces)
        self.client.force_login(self.a)
        preview = self.client.get(f"/tasks/{root.pk}/?draft=checklist")
        self.assertTrue(preview.context["use_checklist"])
        self.assertEqual(preview.context["pieces"], pieces)
        self.assertFalse(root.children.exists())

    def test_transport_independent_planner_replays_the_same_assignment(self):
        snapshot = {1: 2, 2: 0, 3: 1}
        self.assertEqual(assign_members([3, 1, 2], snapshot, 4), [2, 2, 3, 1])
        self.assertEqual(assign_members([2, 3, 1], snapshot, 4), [2, 2, 3, 1])
        self.assertEqual(snapshot, {1: 2, 2: 0, 3: 1})

    def test_revision_independent_review_followup_and_immutable_history(self):
        root = self.goal()
        work.split(self.a, root.pk, 1, [("Compare notes", "Record what changes."), ("Try the control", "Name the next action.")], "open", [])
        leaf = root.children.first()
        work.claim(self.a, leaf.pk, 1)
        with self.assertRaises(work.WorkError) as blocked:
            work.submit(self.b, leaf.pk, 2, FINDING)
        self.assertEqual(blocked.exception.status, 403)
        first = work.submit(self.a, leaf.pk, 2, FINDING)
        with self.assertRaises(work.WorkError) as self_review:
            work.review(self.a, leaf.pk, 3, "accepted", "Approved")
        self.assertEqual(self_review.exception.status, 403)
        work.review(self.b, leaf.pk, 3, "changes", "Add a reference to the original note.")
        self.client.force_login(self.a)
        saved = self.client.get(f"/tasks/{leaf.pk}/").context["submission"]
        self.assertEqual((saved.summary, saved.next_criteria), (FINDING["summary"], FINDING["next_criteria"]))
        updated = work.submit(self.a, leaf.pk, 4, {**FINDING, "kind": "counterexample", "summary": "The note is hidden at phone width."})
        work.review(self.c, leaf.pk, 5, "accepted", "I repeated the same steps on a phone.")
        self.assertEqual(Brick.objects.filter(source=updated, parent=root, state="open").count(), 1)
        self.assertFalse(Brick.objects.filter(source=first).exists())
        first.refresh_from_db()
        self.assertEqual((first.decision, first.reviewer_id, first.summary), ("changes", self.b.pk, FINDING["summary"]))
        aggregate = next(b for b in work.board_rows() if b.pk == root.pk)
        self.assertEqual((aggregate.finished, aggregate.total), (1, 3))
        with self.assertRaises(work.WorkError):
            work.review(self.b, leaf.pk, 5, "accepted", "Retry")

    def test_status_and_actor_cannot_be_spoofed_by_browser(self):
        task = self.goal()
        self.client.force_login(self.b)
        url = f"/tasks/{task.pk}/act/"
        self.client.post(url, {"action": "claim", "version": "1", "assignee": self.a.pk, "state": "done"})
        task.refresh_from_db()
        self.assertEqual((task.assignee_id, task.state), (self.b.pk, "working"))
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(url, {"action": "release", "version": "2"}).status_code, 403)
        self.assertEqual(self.client.post(url, {"action": "claim", "version": "1"}).status_code, 409)
        self.client.force_login(self.b)
        self.assertEqual(self.client.post(url, {"action": "release", "version": "2"}).status_code, 302)
        task.refresh_from_db()
        self.assertEqual((task.assignee_id, task.state), (None, "open"))

    def test_inquiry_and_submissions_are_safely_rendered(self):
        task = self.goal("<b>Which note?</b>")
        self.client.force_login(self.a)
        self.assertContains(self.client.get(f"/tasks/{task.pk}/"), "&lt;b&gt;Which note?&lt;/b&gt;")
        board = self.client.get("/")
        self.assertContains(board, "0 / 1 accepted")
        self.assertContains(board, "&lt;b&gt;Which note?&lt;/b&gt;")
        self.assertNotContains(board, task.title)
        self.assertEqual(self.client.get("/updates/").json()["revision"], Activity.objects.last().pk)


class AccessTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST="localhost")

    def register_payload(self, name):
        password = secrets.token_urlsafe(22)
        return {"workspace": "Independent workshop", "username": name, "password1": password, "password2": password}

    def test_single_owner_and_no_seeded_identities(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        setup = self.client.get("/", follow=True)
        self.assertContains(setup, "Create the first account")
        self.assertContains(setup, 'name="workspace"')
        self.assertContains(setup, 'data-theme="dark"')
        owner_details = self.register_payload("firstbuilder")
        self.assertRedirects(self.client.post("/setup/", owner_details), "/")
        owner = User.objects.get(username="firstbuilder")
        self.assertTrue(owner.is_staff)
        self.assertEqual(User.objects.count(), 1)
        self.client.post("/logout/")
        self.assertEqual(Client().post("/setup/", self.register_payload("additional")).status_code, 302)
        self.assertEqual(User.objects.count(), 1)
        self.assertRedirects(self.client.post("/login/?next=/team/", {
            "username":owner.username, "password":owner_details["password1"]
        }), "/")
        board = self.client.get("/")
        self.assertContains(board, 'href="/team/"')
        self.assertContains(board, 'data-owner="yes"')
        self.assertContains(board, 'data-theme="dark"')
        self.assertEqual(board.context['workspace_title'], owner_details['workspace'])
        self.assertContains(self.client.get("/team/"), 'name="ticket"')

    def test_owner_invites_a_contributor_once_and_can_revoke(self):
        from .models import Invitation
        from django.utils import timezone
        from datetime import timedelta
        self.client.post('/setup/', self.register_payload('sparkowner'))
        guest = Client(HTTP_HOST="localhost")
        self.assertContains(guest.get('/login/'), 'href="/join/"')
        self.assertContains(guest.get('/join/'), 'name="code"')
        self.assertRedirects(guest.get('/team/'), '/login/?next=/team/')
        def issue():
            form = self.client.get('/team/')
            reply = self.client.post('/team/', {'action':'invite', 'ticket':str(form.context['ticket'])})
            return reply.context['new_code']
        def register(code, name):
            return guest.post('/join/', {**self.register_payload(name), 'code':code, 'is_staff':'1'})
        self.assertContains(register('', 'uninvited'), 'invalid')
        expired = issue()
        Invitation.objects.update(expires=timezone.now()-timedelta(seconds=1))
        self.assertContains(register(expired, 'late'), 'expired')
        cancelled = issue()
        item = Invitation.objects.latest('id')
        self.client.post('/team/', {'action':'revoke', 'invite_id':item.pk})
        self.assertContains(register(cancelled, 'revokedname'), 'invalid')
        invite = issue()
        duplicate = register(invite, 'SpArKoWnEr')
        self.assertContains(duplicate, 'already exists')
        self.assertTrue(duplicate.context['form'].has_error("username", "unique"))
        self.assertEqual(User.objects.count(), 1)
        self.assertRedirects(register(invite, 'newbuilder'), '/')
        member = User.objects.get(username='newbuilder')
        self.assertFalse(member.is_staff or member.is_superuser)
        self.assertEqual(guest.post('/team/', {'action':'invite'}).status_code,403)
        self.assertNotContains(guest.get('/team/'), 'name="ticket"')
        self.assertNotContains(guest.get('/team/'), 'value="suspend"')
        self.assertContains(guest.get('/'), 'data-owner="no"')
        self.assertContains(self.client.get('/team/'), 'value="suspend"', count=1)
        self.assertEqual(guest.post('/team/', {'action':'suspend', 'member_id':member.pk}).status_code,403)
        self.assertRedirects(self.client.post('/team/', {'action':'suspend', 'member_id':member.pk}), '/team/')
        self.assertContains(self.client.get('/team/'), 'value="reactivate"', count=1)
        self.assertRedirects(guest.get('/'), '/login/?next=/')
        self.assertRedirects(self.client.post('/team/', {'action':'reactivate', 'member_id':member.pk}), '/team/')
        self.assertRedirects(guest.get('/'), '/login/?next=/')
        member.refresh_from_db()
        self.assertTrue(member.is_active)
        guest.post('/logout/')
        self.assertContains(register(invite, 'newbuilder2'), 'already used')
        self.assertFalse(User.objects.filter(username='newbuilder2').exists())

    def test_private_commands_and_retired_routes(self):
        owner = User.objects.create_user("owner", is_staff=True)
        enforced = Client(enforce_csrf_checks=True)
        enforced.force_login(owner)
        self.assertEqual(enforced.post("/tasks/2/act/", {"action":"claim", "version":3}).status_code, 403)
        for url in ("/", "/tasks/1/", "/updates/", "/progress/data/"):
            self.assertEqual(Client().get(url).status_code, 302)
        for url in ("/goals/", "/nectar/summary/", "/nectar/views/discover.js"):
            self.assertEqual(enforced.get(url).status_code, 404)
            self.assertEqual(self.client.post(url).status_code, 405 if url.startswith('/nectar/') else 404)
        self.assertEqual(enforced.get("/logout/").status_code, 405)

    def test_local_bootstrap_is_disabled_for_other_hosts_and_public_mode(self):
        self.assertEqual(self.client.get("/setup/", REMOTE_ADDR="192.0.2.2").status_code, 302)
        with override_settings(PUBLIC_ORIGIN="https://hive.example.org"):
            self.assertEqual(self.client.post("/setup/", self.register_payload("remote")).status_code, 302)
        self.assertFalse(User.objects.exists())

    def test_login_throttle(self):
        User.objects.create_user("real")
        for _ in range(12):
            self.client.post("/login/", {"username": "absent", "password": "unset"})
        self.assertEqual(self.client.post("/login/", {"username": "absent", "password": "unset"}).status_code, 429)


class ContentionTests(TransactionTestCase):
    def parallel(self, left, right):
        start = Barrier(2)
        def run(fn):
            try:
                start.wait(timeout=5)
                fn()
                return 200
            except work.WorkError as error:
                return error.status
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return sorted(pool.map(run, [left, right]))

    def test_claim_split_and_review_races_commit_once(self):
        a, b, c = [User.objects.create_user(n) for n in ("mira", "nova", "scout")]
        root = work.create_goal(a, "Compare the handoff", "A peer can check it.", uuid4())
        parts = [("First layout", "Show the first sketch."), ("Second layout", "Show the other sketch.")]
        self.assertEqual(self.parallel(lambda: work.split(a, root.pk, 1, parts, "open", []),
                                       lambda: work.split(b, root.pk, 1, parts, "open", [])), [200, 409])
        self.assertEqual(root.children.count(), 2)
        piece = root.children.first()
        self.assertEqual(self.parallel(lambda: work.claim(a, piece.pk, 1), lambda: work.claim(b, piece.pk, 1)), [200, 409])
        piece.refresh_from_db()
        result = work.submit(piece.assignee, piece.pk, 2, FINDING)
        reviewer = a if piece.assignee_id == b.pk else b
        self.assertEqual(self.parallel(lambda: work.review(reviewer, piece.pk, 3, "accepted", "Confirmed."),
                                       lambda: work.review(c, piece.pk, 3, "accepted", "Checked too.")), [200, 409])
        self.assertEqual(Brick.objects.filter(source=result).count(), 1)
        self.assertEqual(Finding.objects.filter(brick=piece, decision="accepted").count(), 1)
