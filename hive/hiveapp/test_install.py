"""Installation and recovery checks. All data is temporary. No network listener is opened."""
import os
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import deployment, recovery
from .models import Agent, AgentRun, Attachment, Brick, Invitation, NotebookEntry
from .nectar import PROJECT_KEY


# Run operational commands against separate Django settings, using the test interpreter.
# Keep the release .venv optional for developers already using the pinned packages.
RUN = """
import os, sys
from pathlib import Path
if os.name == 'posix':
    os.umask(0o077)
sys.path[:0] = [str(Path.cwd()), str(Path.cwd() / 'hive')]
import spark
from hiveapp import operations
operations.run(spark.arguments())
"""


class OperatorCase:
    def setUp(self):
        super().setUp()
        scratch = tempfile.TemporaryDirectory(prefix="spark-install-", dir=settings.DATA_DIR)
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.data = self.root / "private data"
        self.snapshot = self.root / "example.sqlite3"

    def run_operator(self, *args, ok=True, program=RUN, **extra):
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "LANG") if k in os.environ}
        env.update(HIVE_DATA_DIR=str(self.data), TMP=str(self.root), TEMP=str(self.root),
                   TMPDIR=str(self.root), HIVE_OBSERVER="0")
        env.update(extra)
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", program, *args], cwd=settings.BASE_DIR.parent, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60,
        )
        self.assertEqual(result.returncode == 0, ok, result.stdout)
        return result.stdout


class PrivateInstallTests(OperatorCase, SimpleTestCase):
    def test_api_only_and_web_are_switchable_without_rebuilding_data(self):
        result = self.run_operator("setup", SPARK_INTERFACE="data")
        self.assertIn("data-only API", result)
        self.assertIn("spark_client.py", result)
        self.assertIn("workspace assets", self.run_operator("doctor", SPARK_INTERFACE="web"))
        self.assertIn("SPARK_INTERFACE", self.run_operator("doctor", ok=False, SPARK_INTERFACE="typo"))
        self.assertIn("data-only API", self.run_operator("doctor", SPARK_INTERFACE="data"))

    def test_setup_idempotent_and_missing_install_does_not_initialize(self):
        self.assertIn("run setup", self.run_operator("doctor", ok=False))
        self.assertFalse(self.data.exists())
        self.run_operator("setup")
        path = self.data / "signing.key"
        before = path.read_bytes()
        self.assertGreaterEqual(len(before), 50)
        self.run_operator("setup")
        self.assertEqual(before, path.read_bytes())
        self.assertIn("active owner", self.run_operator(
            "doctor", ok=False, HIVE_PUBLIC_ORIGIN="https://spark.example.test"
        ))
        path.unlink()
        self.assertIn("Missing signing key", self.run_operator("doctor", ok=False))
        self.assertFalse(path.exists())

    def test_first_install_stays_local_and_never_adopts_an_unrelated_folder(self):
        self.assertIn("first setup", self.run_operator("setup", ok=False, HIVE_PUBLIC_ORIGIN="https://spark.test"))
        self.assertFalse(self.data.exists())
        self.data.mkdir(mode=0o700)
        unrelated = self.data / "other"
        unrelated.write_bytes(b"untouched")
        self.assertIn("empty", self.run_operator("setup", ok=False))
        self.assertEqual(list(self.data.iterdir()), [unrelated])
        self.assertEqual(unrelated.read_bytes(), b"untouched")

    def test_predecessor_migrates_only_in_fresh_restored_copy(self):
        self.run_operator(program="""
import os, sys
from pathlib import Path
if os.name == 'posix':
    os.umask(0o077)
sys.path.insert(0, str(Path.cwd() / 'hive'))
os.environ['DJANGO_SETTINGS_MODULE'] = 'hiveapp.settings'
import django
django.setup()
from django.core.management import call_command
call_command('migrate', 'hiveapp', '0012_peer_check', interactive=False, verbosity=0)
call_command('migrate', 'auth', interactive=False, verbosity=0)
call_command('migrate', 'sessions', interactive=False, verbosity=0)
""")
        self.assertIn("Migrations pending", self.run_operator("doctor", ok=False))
        self.assertIn("Migrations pending", self.run_operator("setup", ok=False))
        self.run_operator("backup", self.snapshot)
        destination = self.root / "upgraded"
        self.run_operator("restore", self.snapshot, destination)
        self.run_operator("doctor", HIVE_DATA_DIR=str(destination))
        self.assertIn("Migrations pending", self.run_operator("doctor", ok=False))

    def test_ports_cookie_isolation_and_proxy_syntax(self):
        self.assertEqual(deployment.parse_port("4190"), 4190)
        for value in ("0", "4190 ", "-1", "443", "65536", "127.0.0.1:8000"):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                deployment.parse_port(value)
        self.assertEqual(deployment.parse_origin("https://Spark.Test:443/"), "https://spark.test")
        self.assertEqual(deployment.parse_origin("https://spark.test:8443"), "https://spark.test:8443")
        for value in (
            "http://spark.test", "https://name@spark.test", "https://spark.test/?",
            "https://spark.test/path", "https://*.test", "https://spark.test#",
            "https://spark.test:65536", "https://spark..test", "https://spark.test\n",
        ):
            with self.subTest(value=value), self.assertRaises(ImproperlyConfigured):
                deployment.parse_origin(value)
        scope = deployment.cookie_scope(self.data, 4190, "")
        self.assertNotEqual(scope, deployment.cookie_scope(self.data, 4191, ""))
        self.assertNotEqual(scope, deployment.cookie_scope(self.root, 4190, ""))
        self.assertTrue(deployment.cookie_scope(self.data, 4190, "https://spark.test").startswith("__Host-"))

    @override_settings(PUBLIC_ORIGIN="https://spark.test:8443", ALLOWED_HOSTS=["spark.test"])
    def test_proxy_host_and_port_are_exact(self):
        self.assertEqual(self.client.get("/", secure=True, HTTP_HOST="spark.test:8080").status_code, 400)
        self.assertEqual(self.client.get("/", secure=True, HTTP_HOST="spark.test:8443").status_code, 302)

    def test_server_options_only_no_listener_or_observer(self):
        import serve
        with patch.object(serve, "create_server") as server, patch.object(serve, "prepare"), \
                patch.object(serve, "get_wsgi_application"), patch("hiveapp.observer.start"), \
                patch.object(serve.os, "umask"), patch("builtins.print"):
            serve.main()
            self.assertEqual(server.call_args.kwargs["host"], "127.0.0.1")
            self.assertEqual(server.call_args.kwargs["url_scheme"], "http")
            with override_settings(PUBLIC_ORIGIN="https://spark.test"):
                serve.main()
            self.assertEqual(server.call_args.kwargs["host"], "127.0.0.1")
            self.assertEqual(server.call_args.kwargs["url_scheme"], "https")
            self.assertTrue(server.call_args.kwargs["clear_untrusted_proxy_headers"])


class RecoveryTests(OperatorCase, TransactionTestCase):
    def save_backup(self):
        call_command("backup_hive", str(self.snapshot), stdout=StringIO())
        recovery.verify(self.snapshot)

    def test_restore_and_rehearsal_preserve_private_work_and_retire_old_access(self):
        users = get_user_model()
        owner = users.objects.create_user(username="recovery-owner", password=secrets.token_urlsafe(24), is_staff=True)
        bot = users.objects.create_user(username="offline-agent", password=None, is_active=False)
        root, _ = Brick.objects.get_or_create(creation_key=PROJECT_KEY, defaults={
            "title": "Recovery workspace", "criteria": "Check the restored copy", "state": "group",
        })
        agent = Agent.objects.create(account=bot, sponsor=owner, name="Helper", provider="manual", label="Offline")
        for status in ("requested", "sending", "draft", "waiting"):
            item = Brick.objects.create(parent=root, title=status, criteria="Check this", creator=owner)
            AgentRun.objects.create(agent=agent, requester=owner, task=item, version=1, status=status,
                                    prompt="private prompt", context="private context")
        Attachment.objects.create(brick=item, author=owner, png=b"private pixels")
        NotebookEntry.objects.create(author=owner, body="personal note")
        Invitation.objects.create(issuer=owner, digest="f" * 64, expires=timezone.now() + timedelta(days=1))
        self.client.force_login(owner)
        self.save_backup()
        # Revocations that happened after the backup cannot be inferred from it.
        AgentRun.objects.filter(status__in=("draft", "waiting")).update(
            status="cancelled", cancelled=timezone.now(), cancelled_by=owner,
        )
        members = users.objects.count()
        restored = self.root / "restored data"
        self.run_operator("verify", self.snapshot)
        self.run_operator("rehearse", self.snapshot)
        self.assertFalse(any(self.root.glob("spark-rehearsal-*")))
        self.run_operator("restore", self.snapshot, restored)
        self.assertFalse((restored / ".restore-incomplete").exists())
        self.assertTrue((restored / "signing.key").is_file())
        self.assertNotEqual((restored / "signing.key").read_text(), settings.SECRET_KEY)
        self.assertFalse(self.data.exists())
        self.run_operator("doctor", HIVE_DATA_DIR=str(restored), HIVE_PUBLIC_ORIGIN="https://spark.test:8443")
        with closing(sqlite3.connect(restored / "hive.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM auth_user").fetchone()[0], members)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM django_session").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT revoked FROM hiveapp_invitation").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT png FROM hiveapp_attachment").fetchone()[0], b"private pixels")
            self.assertEqual(db.execute("SELECT body, shared FROM hiveapp_notebookentry").fetchone(),
                             ("personal note", None))
            self.assertCountEqual(
                db.execute("SELECT status FROM hiveapp_agentrun WHERE context='private context'").fetchall(),
                [("cancelled",)] * 4,
            )
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM hiveapp_agentrun WHERE cancelled IS NOT NULL AND cancelled_by_id IS NULL"
            ).fetchone(), (4,))
        self.assertTrue(Session.objects.exists())
        self.assertFalse(Invitation.objects.get().revoked)
        self.assertEqual(AgentRun.objects.filter(status__in=("requested", "sending")).count(), 2)
        recovery.verify(self.snapshot)

    def test_committed_wal_content_survives_without_sqlite_side_files(self):
        self.save_backup()
        another = self.root / "independent.sqlite3"
        with closing(sqlite3.connect(self.snapshot)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("CREATE TABLE rehearsal_note(body TEXT)")
            db.execute("INSERT INTO rehearsal_note VALUES ('committed')")
            db.commit()
            db.execute("INSERT INTO rehearsal_note VALUES ('pending')")
            recovery.backup(self.snapshot, another)
            db.rollback()
        recovery.verify(another)
        with closing(sqlite3.connect(another)) as copy:
            self.assertEqual(copy.execute("SELECT body FROM rehearsal_note").fetchall(), [("committed",)])

    def test_no_overwrites_corruption_and_wrong_database(self):
        self.save_backup()
        source = Path(connection.settings_dict["NAME"])
        original = self.snapshot.read_bytes()
        with self.assertRaises(recovery.RecoveryError):
            recovery.backup(source, self.snapshot)
        self.assertEqual(self.snapshot.read_bytes(), original)
        self.data.mkdir(mode=0o700)
        with self.assertRaises(recovery.RecoveryError):
            recovery.copy_for_restore(self.snapshot, self.data)
        self.assertFalse(list(self.data.iterdir()))
        self.snapshot.write_bytes(original[:len(original) // 2])
        with self.assertRaisesRegex(recovery.RecoveryError, "checksum"):
            recovery.verify(self.snapshot)
        collision = self.root / "busy"
        recovery.checksum_path(collision).write_bytes(b"keep")
        with self.assertRaises(recovery.RecoveryError):
            recovery.backup(source, collision)
        self.assertEqual(recovery.checksum_path(collision).read_bytes(), b"keep")
        self.assertFalse(collision.exists())
        other = self.root / "other.sqlite3"
        with closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE another_app(id INTEGER PRIMARY KEY)")
        output = self.root / "wrong.sqlite3"
        with self.assertRaises(recovery.RecoveryError):
            recovery.backup(other, output)
        self.assertFalse(output.exists())
        self.assertFalse(recovery.checksum_path(output).exists())
