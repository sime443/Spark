"""Local handoffs initiated by the operator. This command never signs a user in."""

import json
import os
import sys

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import OuterRef, Subquery

from hiveapp import work
from hiveapp.identity import ASSISTANT_NAME, helper_account
from hiveapp.models import Brick, Finding
from hiveapp.nectar import build_id


class Command(BaseCommand):
    help = "List assignments or record work for a local AI contributor."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["enable", "queue", "comment", "submit"])
        parser.add_argument("--task", type=int)
        parser.add_argument("--task-version", type=int)

    def handle(self, action, task, task_version, **options):
        contributor = ASSISTANT_NAME
        if action == "enable":
            if task is not None or task_version is not None:
                raise CommandError("Enable takes no task arguments.")
            if not build_id() or not get_user_model().objects.filter(is_active=True, is_staff=True).exists():
                raise CommandError("Create an owner in the local setup screen first.")
            try:
                helper_account()
            except ValueError as exc:
                raise CommandError(str(exc)) from exc
            self.stdout.write("Local helper is available for explicit assignments. No worker was started.")
            return
        actor = (
            get_user_model()
            .objects.filter(
                username=contributor,
                last_name="AI",
                is_active=True,
                is_staff=False,
                is_superuser=False,
            )
            .first()
        )
        if not actor or actor.has_usable_password() or not build_id():
            raise CommandError(f"The non-interactive {contributor} account or workspace is unavailable.")
        assigned = Brick.objects.select_related("reuse").filter(
            archived_at__isnull=True,
            assignee=actor,
            state="working",
            pk__in=work.scope_rows(build_id()),
        )
        if action == "queue":
            if task_version is not None:
                raise CommandError("Use --task-version only for a comment or submission.")
            if task is not None:
                if not 1 <= task < 10**18:
                    raise CommandError("Provide a positive task number.")
                assigned = assigned.filter(pk=task)
            # A returned task keeps its original brief. Carry the review alongside it.
            latest = Finding.objects.filter(
                brick_id=OuterRef("pk"), author=actor, decision=Finding.Decision.CHANGES
            ).order_by("-pk")
            for item in assigned.annotate(
                feedback=Subquery(latest.values("note")[:1]),
                question=Subquery(latest.values("peer_check__question")[:1]),
                response=Subquery(latest.values("peer_check__answer")[:1]),
                recheck=Subquery(latest.values("peer_check__evidence")[:1]),
            ).order_by("pk"):
                row = {
                    "task": item.pk,
                    "version": item.version,
                    "title": item.title,
                    "criteria": item.criteria,
                }
                if item.project:
                    row["project"] = item.project
                if item.branch_of_id:
                    row["branch_of"] = item.branch_of_id
                if item.reuse_id:
                    row["accepted_result"] = {"task": item.reuse.brick_id, "result": item.reuse_id}
                if item.images.exists():
                    row["has_images"] = True
                if item.feedback:
                    row["changes_requested"] = item.feedback
                if item.question:
                    row["last_check"] = {
                        "question": item.question, "answer": item.response, "evidence": item.recheck
                    }
                self.stdout.write(json.dumps(row))
            return
        if task is None or task_version is None or not 1 <= task < 10**18:
            raise CommandError("Provide --task and --task-version from the queue.")
        try:
            data = json.loads(sys.stdin.buffer.read(24576).decode("utf-8-sig"))
        except (ValueError, UnicodeError) as exc:
            raise CommandError("Read a UTF-8 JSON object from standard input.") from exc
        allowed = (
            {"message"}
            if action == "comment"
            else {"kind", "summary", "evidence", "next_title", "next_criteria", "peer_mode"}
        )
        if (
            not isinstance(data, dict)
            or set(data) - allowed
            or any(not isinstance(value, str) for value in data.values())
        ):
            raise CommandError("Only the expected fields with text values are accepted.")
        with transaction.atomic():
            if not assigned.filter(pk=task).exists():
                raise CommandError(f"This task is not assigned to {contributor}.")
            try:
                if action == "comment":
                    work.comment(actor, task, task_version, data.get("message"))
                    self.stdout.write(f"{contributor} posted a note on task #{task}.")
                    return
                data.setdefault("peer_mode", os.environ.get("SPARK_PEER_MODE", "").strip())
                result = work.submit(actor, task, task_version, data)
            except work.WorkError as exc:
                raise CommandError(str(exc)) from exc
        self.stdout.write(f"Task #{task} submitted for review as {contributor}, result #{result.pk}.")
