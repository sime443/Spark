"""List tasks awaiting review. No arguments runs a fictional example offline."""
import argparse
import getpass
import json
from pathlib import Path
import sys
import warnings


class QueueError(Exception):
    """A fixed message, safe to show without printing the server response."""


MAX_PAGES = 20
STATES = ("open", "working", "review", "done", "group")


def _number(value):
    if type(value) is not int or not 1 <= value < 10**18:
        raise QueueError("Unexpected Spark ID or version.")
    return value


def _quote(title):
    # Keep one line per task and escape direction overrides as well as controls.
    quoted = json.dumps(title, ensure_ascii=False)
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in quoted)


def review_queue(client, *, titles=False):
    """Accept a signed-in SparkClient or any test double with get(path)."""
    cursor = 0
    workspace = None
    seen = set()
    waiting = {}
    for _ in range(MAX_PAGES):
        page = client.get(f"tasks/?after={cursor}" if cursor else "tasks/")
        if not isinstance(page, dict) or not isinstance(page.get("workspace"), dict):
            raise QueueError("Expected a Spark task page.")
        info = page["workspace"]
        stamp = (_number(info.get("id")), _number(info.get("version")))
        if workspace is not None and stamp != workspace:
            raise QueueError("The workspace changed during paging. Check again.")
        workspace = stamp
        rows, more = page.get("tasks"), page.get("more")
        if (type(more) is not bool or not isinstance(rows, list)
                or len(rows) > 50 or (more and not rows)):
            raise QueueError("Unexpected Spark task page.")
        for row in rows:
            if not isinstance(row, dict) or row.get("state") not in STATES:
                raise QueueError("Unexpected Spark task state.")
            task_id = _number(row.get("id"))
            if task_id <= cursor or task_id in seen:
                raise QueueError("Task pages overlap. Check again.")
            seen.add(task_id)
            if row["state"] == "review":
                if titles and not isinstance(row.get("title"), str):
                    raise QueueError("Expected a task title.")
                waiting[task_id] = " " + _quote(row["title"]) if titles else ""
        if not more:
            heading = f"Awaiting review: {len(waiting)} of {len(seen)} listed tasks"
            lines = [f"  #{i}{waiting[i]}" for i in sorted(waiting)]
            return "\n".join([heading, *lines])
        cursor = rows[-1]["id"]
    raise QueueError(f"More than {MAX_PAGES} task pages. No partial queue shown.")


class NightMarket:
    """Only the fields read by this example."""

    def get(self, path):
        if path != "tasks/":
            raise AssertionError("Unexpected route")
        return {
            "workspace": {"id": 1, "version": 4},
            "tasks": [
                {"id": 14, "state": "working", "title": "Keep signs readable at dusk"},
                {"id": 16, "state": "review", "title": "Match a detour to the map"},
                {"id": 24, "state": "review", "title": "Make a low power preset"},
            ],
            "more": False,
        }


def signed_in_queue(client, *, titles=False):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        client.login(getpass.getpass("Username (hidden) > "), getpass.getpass("Password > "))
    try:
        return review_queue(client, titles=titles)
    finally:
        client.logout()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", help="Sign in to this trusted Spark origin for one look")
    parser.add_argument("--titles", action="store_true", help="Include shared task titles")
    args = parser.parse_args()
    if args.origin is None:
        print("Night Market (fictional, offline)")
        print(review_queue(NightMarket(), titles=args.titles))
        return 0

    if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
        parser.exit(2, "Use a private interactive terminal for a live queue.\n")
    # With Python -I, add the trusted repository beside this example explicitly.
    sys.path.append(str(Path(__file__).resolve().parents[1]))
    from spark_client import SparkClient, SparkError

    try:
        client = SparkClient(args.origin)
        print(f"Signing in to {args.origin}. Verify the address before continuing.")
        report = signed_in_queue(client, titles=args.titles)
        encoding = sys.stdout.encoding or "utf-8"
        print(report.encode(encoding, "backslashreplace").decode(encoding))
    except SparkError as error:
        status = f"HTTP {error.status}" if error.status is not None else "connection error"
        parser.exit(1, f"Spark request failed ({status}). Check the origin and session.\n")
    except QueueError as error:
        parser.exit(1, f"{error}\n")
    except (ValueError, EOFError, KeyboardInterrupt, OSError, getpass.GetPassWarning):
        parser.exit(1, "Stopped. Check the origin and the private terminal.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
