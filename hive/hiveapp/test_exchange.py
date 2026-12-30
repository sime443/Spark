"""Use synthetic packets and isolated databases. No network or running Spark is needed."""
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import UUID, uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.db import IntegrityError, connections
from django.test import TestCase, TransactionTestCase, override_settings

from . import exchange, work
from .models import Activity, Agent, Attachment, Brick, ExchangeReceipt, Finding, NotebookEntry
from .workspace import PROJECT_KEY, build_id


def problem():
    return dict(format=exchange.FORMAT, type="problem", id=str(uuid4()), credit="Harbour",
                title="A flickering compass", criteria="Keep north steady\nwhen the ferry moves.")


def proposal(request):
    return dict(format=exchange.FORMAT, type="proposal", id=str(uuid4()), credit="Heron",
                problem_id=request["id"], problem_digest=hashlib.sha256(exchange.encode(request)).hexdigest(),
                kind="observation", summary="Watch the bearing.", evidence="Compare the two readings.")


def take(actor, packet):
    raw = exchange.encode(packet)
    return exchange.receive(actor, raw, exchange.preview(actor, raw)["digest"])


def give(actor, task, credit="Sparrow"):
    info = exchange.prepare(actor, task.pk, task.version, credit)
    return exchange.send(actor, task.pk, task.version, credit, info["digest"])


def _independent_answer():
    """Run on a second empty installation in a short-lived test interpreter."""
    call_command("migrate", interactive=False, verbosity=0)
    users = get_user_model().objects
    reader = users.create_user("private-local-reader", password=uuid4().hex)
    author = users.create_user("private-local-author", password=uuid4().hex)
    task = take(reader, json.load(sys.stdin.buffer))
    work.claim(author, task.pk, task.version)
    finding = work.submit(author, task.pk, task.version + 1, {
        "kind": "counterexample", "summary": "A turn through 0° breaks the average.",
        "evidence": "Try 359° and 1°. The compass should show north.",
        "next_title": "A private follow-up", "next_criteria": "For this workshop only.",
    })
    NotebookEntry.objects.create(task=task, author=author, body="A private notebook entry")
    Attachment.objects.create(brick=task, finding=finding, author=author, png=b"private local proof")
    task.refresh_from_db()
    sys.stdout.buffer.write(exchange.encode(give(author, task, "Wren")))


class ExchangeTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user("maker-private", password=uuid4().hex)
        self.other = users.create_user("reviewer-private", password=uuid4().hex, is_staff=True)
        self.root = Brick.objects.get(pk=build_id())
        self.task = Brick.objects.create(
            parent=self.root, creator=self.other, title="Bearing near 0°", criteria="Handle ±180°.\nTry 359°.",
            project="Private workshop name",
        )
        work.claim(self.owner, self.task.pk, self.task.version)
        self.task.refresh_from_db()

    def count(self):
        return tuple(model.objects.count() for model in (Brick, Finding, Activity, ExchangeReceipt, get_user_model()))

    def test_round_trip_two_independent_installations_local_review_and_key_rotation(self):
        task = self.task
        sent = give(self.owner, task, "Robin")
        child = subprocess.run(
            [sys.executable, "-I", "-B", "-c",
             "import os, sys, django; sys.path.insert(0, os.getcwd()); "
             "os.environ['DJANGO_SETTINGS_MODULE']='hiveapp.testing'; django.setup(); "
             "from django.db import connections; from hiveapp.test_exchange import _independent_answer; "
             "\ntry: _independent_answer()\nfinally: connections.close_all()"],
            cwd=settings.BASE_DIR,
            env={**{k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "LANG") if k in os.environ},
                 **{k: str(settings.DATA_DIR) for k in ("TMPDIR", "TMP", "TEMP")}},
            input=exchange.encode(sent), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
        )
        self.assertEqual(child.returncode, 0, child.stderr)
        raw = child.stdout
        answer = json.loads(raw)
        self.assertEqual(answer, {
            "format": "spark.exchange.v1", "type": "proposal", "id": answer["id"], "credit": "Wren",
            "problem_id": sent["id"], "problem_digest": hashlib.sha256(exchange.encode(sent)).hexdigest(),
            "kind": "counterexample", "summary": "A turn through 0° breaks the average.",
            "evidence": "Try 359° and 1°. The compass should show north.",
        })
        self.assertNotEqual(sent["id"], answer["id"])
        self.assertEqual(UUID(answer["id"]).version, 4)
        before = self.count()
        with override_settings(SECRET_KEY=uuid4().hex):
            self.assertEqual(give(self.owner, task, "Robin"), sent)
            info = exchange.preview(self.owner, raw)
            self.assertEqual(info["target"], {"id": task.pk, "title": task.title})
            self.assertEqual(before, self.count())
            imported = exchange.receive(self.owner, raw, info["digest"])
        self.assertEqual((imported.pk, imported.state, imported.version), (task.pk, "review", task.version + 1))
        finding = task.findings.get()
        self.assertEqual((finding.author, finding.kind, finding.decision), (self.owner, "counterexample", "pending"))
        self.assertEqual((finding.next_title, finding.next_criteria, finding.note, finding.reviewer), ("", "", "", None))
        self.assertEqual(get_user_model().objects.count(), before[-1])
        receipt = finding.exchange_receipt
        self.assertEqual((receipt.credit, receipt.direction, str(receipt.problem.packet_id)), ("Wren", "received", sent["id"]))
        self.assertEqual(receipt.problem.actor, self.owner)
        with self.assertRaises(work.WorkError):
            work.review(self.owner, task.pk, imported.version, "accepted", "I imported it.")
        with self.assertRaises(work.WorkError):
            exchange.receive(self.owner, raw, info["digest"])
        work.review(self.other, task.pk, imported.version, "accepted", "Reproduced both readings.")
        finding.refresh_from_db()
        self.assertEqual(finding.reviewer, self.other)
        self.assertEqual(task.findings.count(), 1)
        self.assertEqual(exchange.history(self.other, task.pk)[0]["finding_id"], finding.pk)

    def test_exact_export_minimal_fields_pure_preview_and_recoverable_download(self):
        owner, task = self.owner, self.task
        work.comment(owner, task.pk, task.version, "private work note")
        work.discuss(self.other, task.pk, task.version, "A discussion to keep local")
        NotebookEntry.objects.create(task=task, author=owner, body="Deliberately private")
        Attachment.objects.create(brick=task, author=owner, png=b"attachment")
        before = self.count()
        info = exchange.prepare(owner, task.pk, task.version, "Harbour")
        self.assertEqual(before, self.count())
        packet = info["packet"]
        self.assertEqual(packet, dict(type="problem", format="spark.exchange.v1", credit="Harbour", id=packet["id"],
                                      title=task.title, criteria=task.criteria))
        self.assertEqual(UUID(packet["id"]).version, 4)
        self.assertEqual(info["digest"], hashlib.sha256(exchange.encode(packet)).hexdigest())
        with self.assertRaises(work.WorkError):
            exchange.send(owner, task.pk, task.version, "Different", info["digest"])
        self.assertEqual(before, self.count())
        self.assertEqual(give(owner, task, "Harbour"), packet)
        self.assertEqual(give(owner, task, "Harbour"), packet)
        self.assertEqual(Activity.objects.count(), before[2] + 1)
        self.assertEqual(ExchangeReceipt.objects.count(), 1)
        self.assertEqual(Brick.objects.get(pk=task.pk).version, task.version)
        with self.assertRaises(work.WorkError):
            give(owner, task, "Different")
        with self.assertRaises(work.WorkError):
            take(owner, packet)
        history = exchange.history(owner, task.pk)
        self.assertEqual(history, [{
            "id": packet["id"], "direction": "sent", "credit": "Harbour", "type": "problem",
            "digest": info["digest"], "problem_id": None, "created": history[0]["created"],
            "version": task.version, "finding_id": None,
        }])
        self.assertNotIn(owner.username, json.dumps(history))

    def test_import_only_opens_task_and_alias_cannot_select_or_create_members(self):
        packet = dict(problem(), credit=self.other.username)
        before = self.count()
        raw = json.dumps(packet, indent=2)
        info = exchange.preview(self.owner, raw)
        self.assertEqual(before, self.count())
        self.assertEqual(info["packet"], packet)
        self.assertNotIn("target", info)
        for field in ("credit", "title", "criteria"):
            altered = dict(packet, **{field: "Changed after preview"})
            with self.subTest(field=field), self.assertRaises(work.WorkError):
                exchange.receive(self.owner, exchange.encode(altered), info["digest"])
        self.assertEqual(before, self.count())
        task = exchange.receive(self.owner, exchange.encode(packet), info["digest"])
        self.assertEqual((task.state, task.creator, task.assignee, task.parent), ("open", self.owner, None, self.root))
        self.assertEqual((task.title, task.criteria), (packet["title"], packet["criteria"]))
        self.assertEqual((task.reuse, task.source, task.branch_of), (None, None, None))
        self.assertEqual(get_user_model().objects.count(), before[-1])
        self.assertEqual(task.exchange_receipts.get().credit, self.other.username)
        for replay in (raw, exchange.encode(dict(packet, title="New title, same ID"))):
            with self.assertRaises(work.WorkError):
                exchange.preview(self.other, replay)
        self.assertEqual(Brick.objects.count(), before[0] + 1)

    def test_only_local_author_can_return_current_result_pending_or_accepted(self):
        incoming = problem()
        task = take(self.other, incoming)
        work.claim(self.owner, task.pk, task.version)
        task.refresh_from_db()
        with self.assertRaises(work.WorkError):
            give(self.owner, task)
        finding = work.submit(self.owner, task.pk, task.version, proposal(incoming))
        task.refresh_from_db()
        with self.assertRaises(work.WorkError):
            give(self.other, task)
        answer = give(self.owner, task)
        self.assertEqual(answer["type"], "proposal")
        self.assertEqual(answer["problem_id"], incoming["id"])
        self.assertEqual(answer["problem_digest"], hashlib.sha256(exchange.encode(incoming)).hexdigest())
        self.assertEqual(finding.exchange_receipt.problem.brick, task)
        work.review(self.other, task.pk, task.version, "accepted", "The reviewer note stays local.")
        task.refresh_from_db()
        with override_settings(SECRET_KEY=uuid4().hex):
            self.assertEqual(answer, give(self.owner, task))
        self.assertEqual(task.exchange_receipts.count(), 2)
        self.assertNotIn("reviewer", json.dumps(answer))
        with self.assertRaises(work.WorkError):
            take(self.owner, answer)

    def test_changes_require_a_new_current_submission_and_preserve_earlier_credit(self):
        incoming = problem()
        task = take(self.other, incoming)
        work.claim(self.owner, task.pk, task.version)
        first = work.submit(self.owner, task.pk, task.version + 1, proposal(incoming))
        task.refresh_from_db()
        first_packet = give(self.owner, task, "First alias")
        work.review(self.other, task.pk, task.version, "changes", "Repeat the check.")
        task.refresh_from_db()
        with self.assertRaises(work.WorkError):
            give(self.owner, task)
        latest = work.submit(self.owner, task.pk, task.version, dict(proposal(incoming), summary="Second try"))
        task.refresh_from_db()
        second = give(self.owner, task, "Second alias")
        self.assertNotEqual(first_packet["id"], second["id"])
        self.assertEqual((second["summary"], second["credit"]), ("Second try", "Second alias"))
        self.assertEqual([r["finding_id"] for r in exchange.history(self.owner, task.pk)], [latest.pk, first.pk, None])

    def test_unrelated_or_changed_return_and_stale_tasks_do_not_create_results(self):
        owner, task = self.owner, self.task
        packet = give(owner, task)
        answer = proposal(packet)
        raw = exchange.encode(answer)
        info = exchange.preview(owner, raw)
        before = self.count()
        for changed in (
            {"problem_id": str(uuid4())}, {"problem_digest": "0" * 64}, {"summary": "Edited"},
            {"decision": "accepted"}, {"kind": "admin"}, {"next_title": "Injected task"}, {"peer_mode": "member"},
            {"id": packet["id"]}, {"problem_digest": "not a digest"}, {"evidence": "x" * 4001},
        ):
            with self.subTest(field=list(changed)), self.assertRaises(work.WorkError):
                exchange.receive(owner, exchange.encode(dict(answer, **changed)), info["digest"])
        with self.assertRaises(work.WorkError) as error:
            take(self.other, answer)
        self.assertEqual(error.exception.status, 403)
        self.assertEqual(before, self.count())
        work.release(owner, task.pk, task.version)
        work.claim(owner, task.pk, task.version + 1)
        with self.assertRaises(work.WorkError):
            exchange.receive(owner, raw, info["digest"])
        with self.assertRaises(work.WorkError):
            give(owner, task)
        task.refresh_from_db()
        self.assertNotEqual(give(owner, task)["id"], packet["id"])
        self.assertFalse(task.findings.exists())

    def test_same_version_text_change_cannot_retarget_a_proposal(self):
        packet = give(self.owner, self.task)
        answer = proposal(packet)
        Brick.objects.filter(pk=self.task.pk).update(title="Another problem")
        with self.assertRaises(work.WorkError):
            give(self.owner, self.task)
        with self.assertRaises(work.WorkError):
            take(self.owner, answer)
        local = take(self.other, problem())
        work.claim(self.owner, local.pk, local.version)
        work.submit(self.owner, local.pk, local.version + 1, answer)
        Brick.objects.filter(pk=local.pk).update(criteria="Different criteria")
        local.refresh_from_db()
        with self.assertRaises(work.WorkError):
            give(self.owner, local)

    def test_humans_workspace_and_current_holder_only(self):
        hidden = Brick.objects.create(title="Separate", criteria="Out of scope", state="working", assignee=self.owner)
        with self.assertRaises(work.WorkError):
            give(self.owner, hidden)
        with self.assertRaises(work.WorkError):
            exchange.history(self.owner, hidden.pk)
        with self.assertRaises(work.WorkError):
            give(self.other, self.task)
        users = get_user_model().objects
        suspended = users.create_user("Suspended", password=uuid4().hex)
        users.filter(pk=suspended.pk).update(is_active=False)
        helper = users.create_user("Helper", last_name="AI", password=uuid4().hex)
        nonlogin = users.create_user("Non-login-owner", is_staff=True)
        agent = users.create_user("Registered", password=uuid4().hex)
        Agent.objects.create(account=agent, name="A", provider="manual", sponsor=self.owner)
        nonlogin_task = Brick.objects.create(parent=self.root, title="Held by a helper", criteria="Keep it local",
                                            state="working", assignee=nonlogin)
        with self.assertRaises(work.WorkError):
            give(nonlogin, nonlogin_task)
        for invalid in (AnonymousUser(), suspended, helper, agent, nonlogin):
            with self.subTest(actor=invalid.username), self.assertRaises(work.WorkError) as error:
                take(invalid, problem())
            self.assertEqual(error.exception.status, 403)
            with self.assertRaises(work.WorkError):
                exchange.history(invalid, self.task.pk)
        packet = give(self.owner, self.task)
        work.set_archived(self.owner, self.task.pk, self.task.version, removed=True)
        self.task.refresh_from_db()
        with self.assertRaises(work.WorkError):
            give(self.owner, self.task)
        with self.assertRaises(work.WorkError):
            take(self.owner, proposal(packet))
        self.assertEqual(len(exchange.history(self.owner, self.task.pk)), 1)

    def test_strict_schema_utf8_size_duplicate_keys_and_invalid_values(self):
        packet = problem()
        raw = exchange.encode(packet)
        malformed = [
            None, {}, b"", b"\xff", b"[]", b"null", b"false", raw + b"{}",
            b"[" * 1500 + b"]" * 1500, raw + b" " * exchange.MAX_BYTES, "🌑" * 18000,
            b'{"cr\\u0065dit":"other",' + raw[1:], b'{"number":' + b"1" * 5000 + b"}",
            b'{"x": NaN}', json.dumps(dict(packet, title="\ud800")), "\udfff",
            exchange.encode({k: v for k, v in packet.items() if k != "credit"}),
        ]
        malformed += [exchange.encode(dict(packet, **addition)) for addition in (
            {"type": []}, {"id": uuid4().hex}, {"id": str(UUID(int=0))}, {"format": "spark.exchange.v2"},
            {"title": ""}, {"criteria": ""}, {"credit": True}, {"title": "a" * 161}, {"title": "one\ntwo"},
            {"credit": "\nname"}, {"credit": "one\u202etwo"}, {"criteria": "a" * 2001}, {"criteria": "a\x00b"},
            {"criteria": "Check\nBased on task #1 · result #3"}, {"assignee": "other"}, {"images": []},
            {"url": "https://example.invalid"}, {"title": " trailing "}, {"criteria": "api_key=fixture"},
        )]
        before = self.count()
        for i, bad in enumerate(malformed):
            with self.subTest(index=i), self.assertRaises(work.WorkError):
                exchange.preview(self.owner, bad)
        self.assertEqual(before, self.count())
        maximum = raw.ljust(exchange.MAX_BYTES)
        self.assertEqual(exchange.preview(self.owner, maximum)["packet"], packet)

    def test_explicit_credit_and_no_credential_or_local_link_exports(self):
        for credit in (None, "", " ", "x" * 81, "A\nB", 3, "token=fixture"):
            with self.subTest(credit=credit), self.assertRaises(work.WorkError):
                give(self.owner, self.task, credit)
        for private in (
            "Based on task #33 · result #4", "https://user:fixture@example.invalid",
            "Authorization: Bearer fixture-name", 'Config "password": "fixture"', "-----BEGIN PRIVATE KEY-----",
            "HIVE_SECRET_KEY=fixture", "SPARK_AGENT_REMOTE_KEY=fixture", "API key: fixture",
            "Authorization: Basic fixture", "Invitation code: fixture", "Refresh token=fixture",
        ):
            Brick.objects.filter(pk=self.task.pk).update(criteria=private)
            with self.subTest(value=private), self.assertRaises(work.WorkError) as error:
                give(self.owner, self.task)
            self.assertNotIn(private, str(error.exception))
        self.assertFalse(ExchangeReceipt.objects.exists())

    def test_receipt_conflict_rolls_back_problem_and_submission(self):
        sent = give(self.owner, self.task)
        for packet in (problem(), proposal(sent)):
            before = self.count()
            with patch.object(ExchangeReceipt.objects, "create", side_effect=IntegrityError), \
                    self.assertRaises(work.WorkError):
                take(self.owner, packet)
            self.assertEqual(before, self.count())
            for task in (self.root, self.task):
                self.assertEqual(Brick.objects.get(pk=task.pk).version, task.version)


class SimultaneousExchangeTests(TransactionTestCase):
    def test_two_confirmations_of_one_problem_create_a_single_task(self):
        Brick.objects.get_or_create(creation_key=PROJECT_KEY, defaults={"title": "Workshop", "state": "group"})
        owner = get_user_model().objects.create_user("Receiver", password=uuid4().hex)
        raw = exchange.encode(problem())
        digest = exchange.preview(owner, raw)["digest"]
        ready = Barrier(2, timeout=15)

        def confirm():
            try:
                ready.wait()
                exchange.receive(owner, raw, digest)
                return 201
            except work.WorkError as error:
                return error.status
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(confirm) for _ in range(2)]
            self.assertEqual(sorted(f.result(timeout=30) for f in attempts), [201, 409])
        self.assertEqual(ExchangeReceipt.objects.count(), 1)
        self.assertEqual(Brick.objects.filter(parent_id=build_id()).count(), 1)
