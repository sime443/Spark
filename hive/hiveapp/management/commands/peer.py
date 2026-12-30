"""Local, versioned review packets. No daemon, remote calls or automatic decisions."""

import json
import os
from pathlib import Path
import subprocess
import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from hiveapp import peers, work

LIMIT = 32768


def decode(raw, reply):
    if len(raw) > LIMIT:
        raise CommandError("The reply exceeded 32 KiB.")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise CommandError("Expected one UTF-8 JSON object.") from exc
    expected = {"position", "answer", "evidence"} if reply else {"question", "basis"}
    if not isinstance(data, dict) or set(data) != expected or not all(isinstance(s, str) for s in data.values()):
        raise CommandError("Return exactly these text fields: " + ", ".join(sorted(expected)))
    return data


def run_adapter(script, packet):
    # Scripts are trusted local programs selected only on the command line.
    # No task string is ever interpreted as a path, argument or command.
    environment = {k: os.environ[k] for k in ("PATH", "SystemRoot", "TEMP", "TMP", "HOME", "USERPROFILE") if k in os.environ}
    try:
        response = subprocess.run(
            [sys.executable, "-I", "-B", str(script)],
            cwd=script.parent,
            input=json.dumps(packet).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=environment,
            timeout=90,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise CommandError("Adapter failed or timed out. Check the queue before retrying.") from exc
    return decode(response.stdout, packet["role"] == "builder")


class Command(BaseCommand):
    help = "Queue a peer's question or hand it to the original assistant for one evidence-backed reply."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["queue", "ask", "inbox", "answer", "round", "stats"])
        parser.add_argument("--task", type=int)
        parser.add_argument("--task-version", type=int)
        parser.add_argument("--result", type=int)
        parser.add_argument("--challenger", type=Path)
        parser.add_argument("--builder", type=Path)

    def handle(self, *args, action, task, task_version, result, challenger, builder, **options):
        if action != "round" and (challenger or builder):
            raise CommandError("Only round accepts adapter paths.")
        filters = (task, task_version, result)
        if action == "stats":
            if any(value is not None for value in filters):
                raise CommandError("Stats covers the whole workspace. Omit task and result filters.")
            self.stdout.write(json.dumps(peers.outcomes(), sort_keys=True))
            return
        if not settings.SPARK_OPERATOR_REVIEW:
            raise CommandError("Local operator reviews are disabled. The host can opt in with SPARK_OPERATOR_REVIEW=1.")
        if any(value is not None and not 0 < value < 10**18 for value in filters):
            raise CommandError("Use positive task, version and result numbers.")
        if action in ("queue", "inbox"):
            if task_version is not None and task is None and result is None:
                raise CommandError("Use --task-version with --task or --result.")
            for entry in peers.jobs(replies=action == "inbox", task=task, version=task_version, result=result):
                self.stdout.write(json.dumps(entry))
            return
        if None in filters:
            raise CommandError("Supply --task, --task-version and --result from the packet.")
        try:
            if action == "round":
                self.round_trip(task, task_version, result, challenger, builder)
                return
            reply = action == "answer"
            body = decode(sys.stdin.buffer.read(LIMIT + 1), reply)
            peers.post_from_queue(task, task_version, result, body, reply=reply)
            self.stdout.write(f"Saved {'answer' if reply else 'question'} on result #{result}.")
        except work.WorkError as exc:
            raise CommandError(str(exc)) from exc

    def round_trip(self, task, version, result, challenger, builder):
        if not all(p and p.is_file() and p.suffix.lower() == ".py" for p in (challenger, builder)):
            raise CommandError("Provide trusted Python files for --challenger and --builder.")
        if challenger.samefile(builder):
            raise CommandError("Choose separate challenger and builder adapters.")
        # Never hold a SQLite transaction open while waiting for a worker.
        for reply, path in ((False, challenger), (True, builder)):
            entry = next(peers.jobs(replies=reply, task=task, version=version, result=result), None)
            if not entry:
                raise CommandError("Job changed or unavailable. Read the queue or inbox again.")
            if not reply and not entry["assistant_author"]:
                raise CommandError("This result requires a member's reply. Use the ask command.")
            response = run_adapter(path.resolve(), entry)
            peers.post_from_queue(task, version, result, response, reply=reply)
            version += 1
        self.stdout.write(f"Result #{result} has one question and one reply. A member must decide.")
