"""Snapshots must preserve workshop boundaries even when SQLite foreign keys are valid."""
import hashlib
import shutil
import sqlite3
from contextlib import closing
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TransactionTestCase

from . import recovery, work
from .models import AgentRun, Brick, Workshop
from .test_install import OperatorCase
from .workspace import PROJECT_KEY


class WorkshopRecovery(OperatorCase, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.owner = get_user_model().objects.create_user("maker", password="for-test-only", is_staff=True)
        self.other = get_user_model().objects.create_user("other", password="for-test-only")
        root, _ = Brick.objects.get_or_create(creation_key=PROJECT_KEY, defaults={"state": "group"})
        self.task = Brick.objects.create(parent=root, title="Display", state="working", assignee=self.owner)
        self.unrelated = Brick.objects.create(parent=root, title="Other task")
        self.client.force_login(self.owner)
        self.agents = f"/tasks/{self.task.pk}/agents/"
        self.url = f"/tasks/{self.task.pk}/workshop/"
        registration = self.client.post(self.agents, {
            "action": "register", "version": self.task.version, "name": "Helper", "provider": "manual",
        })
        self.assertEqual(registration.status_code, 200)
        response = self.client.post(self.url, {
            "action": "start", "version": self.task.version, "question": "Can people see the display?",
            "first": "Try a larger card.", "second": "Check for glare.",
        })
        self.assertEqual(response.status_code, 200)
        answer = self.advance("answer", role="first", answer="Private first note")
        self.advance("request", role="second", agent=registration.json()["agents"][0]["id"],
                     consent="yes", preview=answer["session"]["steps"][1]["preview"])

    def advance(self, action, **fields):
        session = Workshop.objects.get()
        response = self.client.post(self.url, {
            "action": action, "version": self.task.version, "session": session.pk,
            "revision": session.revision, **fields,
        })
        self.assertEqual(response.status_code, 200, response.content[:500])
        return response.json()

    def agent_action(self, action, **fields):
        response = self.client.post(self.agents, {
            "action": action, "version": self.task.version, "run": AgentRun.objects.get().pk, **fields,
        })
        self.assertEqual(response.status_code, 200, response.content[:500])

    def backup(self):
        call_command("backup_hive", str(self.snapshot), stdout=StringIO())
        recovery.verify(self.snapshot)

    def changed_copy(self, name, sql, params=()):
        """Change only a disposable copy. The original verified snapshot is never opened for writing."""
        path = self.root / f"changed-{name}.sqlite3"
        shutil.copyfile(self.snapshot, path)
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute(sql, params)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        return path

    def check_rejected(self, cases):
        for name, sql, params in cases:
            with self.subTest(change=name):
                path = self.changed_copy(name, sql, params)
                with self.assertRaisesRegex(recovery.RecoveryError, "workshop"):
                    recovery.check_database(path)

    def test_restored_notes_and_cancelled_dispatch(self):
        self.backup()
        restored = self.root / "restored"
        self.run_operator("restore", self.snapshot, restored, SPARK_INTERFACE="data")
        path = restored / "hive.sqlite3"
        recovery.check_database(path)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT revision, owner_id FROM hiveapp_workshop").fetchone(), (3, self.owner.pk))
            self.assertEqual(db.execute("SELECT answer FROM hiveapp_workshopstep WHERE role='first'").fetchone(),
                             ("Private first note",))
            self.assertEqual(db.execute(
                "SELECT r.status FROM hiveapp_workshopstep s JOIN hiveapp_agentrun r ON r.id=s.run_id"
            ).fetchone(), ("cancelled",))
            # The disposable copy must fail verification if it no longer has the recorded schema.
            db.execute("ALTER TABLE hiveapp_workshopstep RENAME COLUMN answer TO missing")
        with self.assertRaisesRegex(recovery.RecoveryError, "0017_workshop"):
            recovery.check_database(path)
        self.assertEqual(AgentRun.objects.get().status, "requested")
        recovery.verify(self.snapshot)

    def test_workshop_shape_and_bound_request_identity(self):
        self.backup()
        self.check_rejected([
            ("empty", "DELETE FROM hiveapp_workshopstep", ()),
            ("missing", "DELETE FROM hiveapp_workshopstep WHERE role='challenge'", ()),
            ("task", "UPDATE hiveapp_agentrun SET task_id=?", (self.unrelated.pk,)),
            ("owner", "UPDATE hiveapp_agentrun SET requester_id=?", (self.other.pk,)),
            ("version", "UPDATE hiveapp_agentrun SET version=version+1", ()),
            ("private", "UPDATE hiveapp_agentrun SET shared=created", ()),
            ("unknown", "UPDATE hiveapp_agentrun SET status='unknown'", ()),
            ("cancelled", "UPDATE hiveapp_workshop SET cancelled=created", ()),
            ("example", "UPDATE hiveapp_workshop SET example=1", ()),
            ("pending", "UPDATE hiveapp_workshopstep SET completed=CURRENT_TIMESTAMP, answer='Early' "
                        "WHERE role='second'", ()),
            ("challenge", "UPDATE hiveapp_workshopstep SET completed=CURRENT_TIMESTAMP, answer='Early' "
                          "WHERE role='challenge'", ()),
        ])

    def test_matching_checksum_does_not_authorize_an_incomplete_restore(self):
        self.backup()
        path = self.changed_copy("incomplete", "DELETE FROM hiveapp_workshopstep WHERE role='handoff'")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        recovery.checksum_path(path).write_bytes((digest + "\n").encode("ascii"))
        with self.assertRaisesRegex(recovery.RecoveryError, "four roles"):
            recovery.verify(path)
        restored = self.root / "rejected"
        output = self.run_operator("restore", path, restored, SPARK_INTERFACE="data", ok=False)
        self.assertIn("four roles", output)
        self.assertNotIn("OK   ", output)
        self.assertFalse(restored.exists())

    def test_four_rows_cannot_hide_a_duplicate_or_unknown_role(self):
        self.backup()
        for role in ("first", "extra"):
            with self.subTest(role=role):
                # Model a damaged table that lost its role checks. Its row count is unchanged.
                path = self.changed_copy(role, "ALTER TABLE hiveapp_workshopstep RENAME TO saved_steps")
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute("CREATE TABLE hiveapp_workshopstep AS SELECT * FROM saved_steps")
                    db.execute("UPDATE hiveapp_workshopstep SET role=? WHERE role='challenge'", (role,))
                with self.assertRaisesRegex(recovery.RecoveryError, "four roles"):
                    recovery.check_database(path)

    def test_handoff_requires_a_challenge_even_when_both_workers_finished(self):
        self.agent_action("cancel")
        self.advance("answer", role="second", answer="By hand")
        self.backup()
        self.check_rejected([
            ("early-handoff", "UPDATE hiveapp_workshopstep SET completed=CURRENT_TIMESTAMP, answer='Early' "
                              "WHERE role='handoff'", ()),
        ])

    def test_stale_private_session_can_be_closed_after_task_handoff(self):
        work.handoff(self.owner, self.task.pk, self.task.version, self.other.pk)
        self.task.refresh_from_db()
        self.backup()
        self.advance("cancel")
        self.assertEqual(AgentRun.objects.get().status, "cancelled")
        self.snapshot = self.root / "closed.sqlite3"
        self.backup()

    def test_closed_workshop_can_have_a_shared_proposal_and_a_new_example(self):
        self.agent_action("dispatch", consent="yes")
        self.agent_action("reply", reply="Check at noon.")
        self.agent_action("share")
        self.advance("cancel")
        self.assertEqual(AgentRun.objects.get().status, "proposed")
        response = self.client.post(self.url, {"action": "example", "version": self.task.version})
        self.assertEqual(response.status_code, 200)
        self.backup()

    def test_manual_fallback_and_submission_survive_review_and_reassignment(self):
        self.agent_action("cancel")
        for role in ("second", "challenge", "handoff"):
            self.advance("answer", role=role, answer="Checked by hand")
        self.advance("submit", kind="observation", summary="Try matte paper.", evidence="Compare at noon.", confirm="yes")
        self.task.refresh_from_db()
        work.review(self.other, self.task.pk, self.task.version, "changes", "Repeat in the afternoon.")
        self.task.refresh_from_db()
        work.handoff(self.owner, self.task.pk, self.task.version, self.other.pk)
        self.backup()
        self.check_rejected([
            ("wrong-task", "UPDATE hiveapp_finding SET brick_id=?", (self.unrelated.pk,)),
            ("wrong-author", "UPDATE hiveapp_finding SET author_id=?, reviewer_id=?", (self.other.pk, self.owner.pk)),
            ("unready", "UPDATE hiveapp_workshopstep SET completed=NULL, answer='' WHERE role='handoff'", ()),
        ])
