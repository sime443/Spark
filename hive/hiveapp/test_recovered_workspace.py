"""Exercise the usable workspace after a real offline recovery, without starting a server."""
from contextlib import closing
import os
import secrets
import shutil
import sqlite3
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client, SimpleTestCase

from . import recovery
from .models import Agent, AgentRun, Brick, Invitation
from .nectar import build_id
from .test_install import OperatorCase, RUN


class RecoveredWorkspace(OperatorCase, SimpleTestCase):
    def test_backup_catches_missing_release_columns_even_if_sqlite_is_sound(self):
        self.run_operator("setup")
        recovery.backup(self.data / "hive.sqlite3", self.snapshot)
        for table, field in (
            ("agent", "sponsor_id"), ("agentrun", "reply"), ("notebookentry", "body"),
            ("activity", "client_ref"), ("readposition", "room_through"),
        ):
            with self.subTest(field=field):
                damaged = self.root / (table + ".sqlite3")
                candidate = self.root / (table + "-backup.sqlite3")
                shutil.copyfile(self.snapshot, damaged)
                with closing(sqlite3.connect(damaged)) as db:
                    db.execute(f"ALTER TABLE hiveapp_{table} RENAME COLUMN {field} TO missing")
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
                    self.assertIsNone(db.execute("PRAGMA foreign_key_check").fetchone())
                with self.assertRaises(recovery.RecoveryError):
                    recovery.backup(damaged, candidate)
                self.assertFalse(candidate.exists())
                self.assertFalse(recovery.checksum_path(candidate).exists())

    def test_recovered_members_can_continue_work_with_original_permissions(self):
        # Separate processes exercise the deployed password hashers and the new signing key.
        passwords = {f"TEST_{name}": secrets.token_urlsafe(27) for name in ("OWNER", "WRITER", "PAUSED")}
        probe = RUN + "\nfrom hiveapp.test_recovered_workspace import WorkspaceProbe\n"
        self.run_operator("setup", program=probe + "WorkspaceProbe().seed()", **passwords)
        self.run_operator("backup", self.snapshot)
        restored = self.root / "restored"
        self.run_operator("restore", self.snapshot, restored, program=probe + "WorkspaceProbe().resume()", **passwords)
        self.assertNotEqual((restored / "signing.key").read_bytes(), (self.data / "signing.key").read_bytes())
        recovery.verify(self.snapshot)
        # Work performed after recovery must not change the original workspace.
        with closing(sqlite3.connect(self.data / "hive.sqlite3")) as original:
            self.assertCountEqual(original.execute("SELECT status FROM hiveapp_agentrun").fetchall(),
                                  [("draft",), ("requested",)])
            messages = original.execute("SELECT count(*) FROM hiveapp_activity WHERE client_ref IS NOT NULL")
            self.assertEqual(messages.fetchone()[0], 2)


class WorkspaceProbe(TestCase):
    """Run inside each disposable operator process after setup or restore."""

    def login(self, name, accepted=True):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        self.assertEqual(client.get("/login/").status_code, 200)
        self.post(client, "/login/", status=302 if accepted else 200,
                  username=name, password=os.environ["TEST_" + name.upper()])
        self.assertEqual(client.get("/").status_code, 200 if accepted else 302)
        return client

    def post(self, client, path, status=200, **payload):
        token = client.cookies[settings.CSRF_COOKIE_NAME].value
        response = client.post(path, payload, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, status, path)
        if response.headers["Content-Type"].startswith("application/json"):
            return response.json()

    @patch("hiveapp.agent_transport.complete", side_effect=AssertionError("Unexpected provider call"))
    def seed(self, provider):
        users = get_user_model().objects
        for name in ("owner", "writer", "paused"):
            users.create_user(username=name, password=os.environ["TEST_" + name.upper()],
                              is_staff=name == "owner", is_active=name != "paused")
        owner, writer = self.login("owner"), self.login("writer")
        task = Brick.objects.create(parent_id=build_id(), title="Switch labels", criteria="Legible at night")
        self.post(owner, "/team/", action="invite", ticket=str(uuid4()))
        self.post(writer, "/notebook/", action="create", task=task.pk, body="Private vermilion")
        note = self.post(writer, "/notebook/", action="create", task=task.pk, body="Shared green")["note"]
        self.post(writer, "/notebook/", action="share", id=note["id"], version=note["version"], consent="yes")

        message = self.post(owner, "/colab/", action="send", task=task.pk, ticket=str(uuid4()),
                            message="Check the contrast")["message"]
        reply = self.post(writer, "/colab/", action="send", ticket=str(uuid4()), replyTo=message["id"],
                          message="Try a larger font")["message"]
        self.post(writer, "/colab/", action="read", through=reply["id"])

        path = f"/tasks/{task.pk}/agents/"
        agent = self.post(writer, path, action="register", version=task.version, provider="manual", name="Reader")
        ask = dict(action="request", version=task.version, agent=agent["agents"][0]["id"], consent="yes")
        run = self.post(owner, path, prompt="Suggest a label", **ask)["runs"][0]
        self.post(writer, path, action="dispatch", version=task.version, run=run["id"], consent="yes")
        self.post(writer, path, action="reply", version=task.version, run=run["id"], reply="Draft violet")
        self.post(writer, path, prompt="Second request", **ask)
        provider.assert_not_called()

    @patch("hiveapp.agent_transport.complete", side_effect=AssertionError("Unexpected provider call"))
    def resume(self, provider):
        self.assertFalse(Session.objects.exists())
        self.assertTrue(Invitation.objects.get().revoked)
        self.login("paused", accepted=False)
        owner, writer = self.login("owner"), self.login("writer")
        self.post(owner, "/team/", action="invite", ticket=str(uuid4()))
        self.assertEqual(Invitation.objects.filter(revoked=False).count(), 1)
        self.post(writer, "/team/", status=403, action="invite", ticket=str(uuid4()))
        task = Brick.objects.get(title="Switch labels")
        self.check_notes(owner, writer)
        self.check_room(owner, writer, task)
        self.check_agent(owner, writer, task)
        provider.assert_not_called()

    def check_notes(self, owner, writer):
        path = "/notebook/"
        team = owner.get(path).json()["notes"]
        self.assertEqual([item["body"] for item in team], ["Shared green"])
        mine = writer.get(path, {"filter": "personal"}).json()["notes"]
        self.assertEqual([item["body"] for item in mine], ["Private vermilion"])
        self.assertFalse(owner.get(path, {"note": mine[0]["id"]}).json()["notes"])
        search = self.post(owner, "/notebook/recall/", query="vermilion", includePrivate="yes")
        self.assertFalse(search["graph"])
        self.post(writer, path, action="withdraw", id=team[0]["id"], version=team[0]["version"])
        self.assertFalse(owner.get(path).json()["notes"])

    def check_room(self, owner, writer, task):
        path = "/colab/"
        room = writer.get(path).json()
        original, reply = room["messages"]
        self.assertEqual((original["author"], original["body"]), ("owner", "Check the contrast"))
        self.assertEqual((reply["author"], reply["task"], reply["parent"]["id"]),
                         ("writer", task.pk, original["id"]))
        self.assertEqual(room["through"], reply["id"])
        self.assertEqual(owner.get(path).json()["through"], 0)
        # Replaying a form already committed before backup must not duplicate it.
        ticket = task.activity.get(pk=reply["id"]).client_ref
        self.assertIsNotNone(ticket)
        retried = self.post(writer, path, action="send", ticket=str(ticket), replyTo=original["id"],
                            message="Try a larger font")
        self.assertEqual(retried["message"], reply)
        self.post(owner, path, action="send", ticket=str(uuid4()), replyTo=reply["id"], message="Agreed")
        self.assertEqual(len(writer.get(path).json()["messages"]), 3)
        self.assertTrue(writer.get("/updates/?signals=1").json()["roomUnread"])

    def check_agent(self, owner, writer, task):
        agent = Agent.objects.get()
        self.assertEqual(agent.sponsor.username, "writer")
        self.assertFalse(agent.account.is_active or agent.account.has_usable_password())
        path = f"/tasks/{task.pk}/agents/"
        cancelled = AgentRun.objects.get(status="cancelled", prompt="Second request")
        self.assertIsNotNone(cancelled.cancelled)
        self.assertEqual(cancelled.prompt, "Second request")
        self.post(writer, path, status=409, action="dispatch", run=cancelled.pk, version=task.version, consent="yes")
        self.assertNotIn(b"Draft violet", owner.get(path).content)
        self.assertNotIn(b"Draft violet", writer.get(path).content)
        old = AgentRun.objects.get(status="cancelled", prompt="Suggest a label")
        self.assertIsNotNone(old.cancelled)
        self.assertEqual(old.reply, "Draft violet")
        self.post(writer, path, status=409, action="share", run=old.pk, version=task.version)
        # A fresh request and explicit sponsor confirmation can still complete the job.
        ask = dict(action="request", version=task.version, agent=agent.pk, prompt="Try a fresh label")
        self.post(owner, path, status=403, **ask)
        run = self.post(owner, path, consent="yes", **ask)["runs"][0]
        self.assertNotEqual(run["id"], old.pk)
        self.post(writer, path, action="dispatch", version=task.version, run=run["id"], consent="yes")
        self.post(writer, path, action="reply", version=task.version, run=run["id"], reply="New green")
        self.assertNotIn(b"New green", owner.get(path).content)
        self.assertIn(b"New green", writer.get(path).content)
        draft = AgentRun.objects.get(status="draft")
        share = dict(action="share", run=draft.pk, version=task.version)
        self.post(owner, path, status=403, **share)
        self.post(writer, path, **share)
        self.assertIn(b"New green", owner.get(path).content)
        self.assertNotIn(b"Draft violet", owner.get(path).content)
        self.post(owner, path, action="decide", run=draft.pk, version=task.version,
                  decision="used", note="Checked at dusk")
        draft.refresh_from_db()
        self.assertEqual(draft.status, "used")
