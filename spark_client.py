"""Spark v1 data client. Run with --help for the interactive terminal."""
import argparse
import getpass
import hashlib
from http.client import HTTPException
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode
from urllib.request import HTTPHandler, HTTPSHandler, HTTPCookieProcessor, OpenerDirector, Request
from uuid import uuid4
import warnings


DEFAULT_ORIGIN = "http://127.0.0.1:4190"
MAX_PACKET = 65536
MAX_RESPONSE = 4 * 1024 * 1024
ROUTE = re.compile(
    r"(?:|session/|team/|messages/|memory/|exchange/|"
    r"tasks/(?:\?after=[0-9]{1,18}|[1-9][0-9]{0,17}/(?:agents/|workshop/)?)?)"
)


class SparkError(Exception):
    """HTTP status is None for local errors, including connection failures."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _origin(value):
    match = re.fullmatch(r"(https?)://([a-zA-Z0-9.-]+|\[::1\])(?::([1-9][0-9]{0,4}))?/?", value)
    if not match:
        raise ValueError("Supply a single Spark origin without a path, credentials or query.")
    scheme, host, port = match.groups()
    host = host.lower()
    if scheme == "http" and host not in {"127.0.0.1", "[::1]"}:
        raise ValueError("Use HTTPS except on 127.0.0.1 or [::1].")
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if host != "[::1]" and (len(host) > 253 or not all(re.fullmatch(label, s) for s in host.split("."))):
        raise ValueError("Check the Spark hostname.")
    if port and int(port) > 65535:
        raise ValueError("Check the Spark port.")
    default = "443" if scheme == "https" else "80"
    return f"{scheme}://{host}" + (f":{port}" if port and port != default else "")


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON field.")
    return result


def _invalid_constant(value):
    raise ValueError("Invalid JSON number.")


def _decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant)


def _json(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


class SparkClient:
    """One human session per instance. No shared cookies, redirects, proxy or retries."""

    def __init__(self, origin=DEFAULT_ORIGIN, *, timeout=30):
        self._origin = _origin(origin)
        self._timeout = timeout
        self._csrf = None
        self._cookies = CookieJar()
        # Opt in to these handlers only. Inspect every HTTP status ourselves.
        self._http = OpenerDirector()
        self._http.add_handler(HTTPHandler())
        self._http.add_handler(HTTPSHandler())
        self._http.add_handler(HTTPCookieProcessor(self._cookies))

    @property
    def origin(self):
        return self._origin

    def get(self, path):
        return self._request(path, None)

    def post(self, path, data):
        if not isinstance(data, dict):
            raise ValueError("Send one dictionary.")
        return self._request(path, data)

    def setup(self, workspace, username, password):
        return self.post("session/", dict(action="setup", workspace=workspace, username=username,
                                          password1=password, password2=password))

    def login(self, username, password):
        return self.post("session/", dict(action="login", username=username, password=password))

    def join(self, username, password, code):
        return self.post("session/", dict(action="join", username=username, code=code,
                                          password1=password, password2=password))

    def logout(self):
        try:
            return self.post("session/", {"action": "logout"})
        finally:
            self._cookies.clear()
            self._csrf = None

    def _request(self, path, data):
        if not ROUTE.fullmatch(path):
            raise ValueError("Use a relative Spark v1 route ending with a slash.")
        body = None
        headers = {"Accept": "application/json"}
        if data is not None:
            if self._csrf is None:
                self.get("session/")
            form = path == "session/" or path.endswith(("/agents/", "/workshop/"))
            body = urlencode(data).encode("ascii") if form else _json(data)
            headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
            headers["X-CSRFToken"] = self._csrf
            headers["Origin"] = self.origin
        request = Request(self.origin + "/api/v1/" + path, data=body, headers=headers)
        try:
            with self._http.open(request, timeout=self._timeout) as response:
                status = response.status
                if response.headers.get_content_type() != "application/json" or 300 <= status < 400:
                    raise SparkError(status, "Expected Spark JSON. Check the origin and session.")
                raw = response.read(MAX_RESPONSE + 1)
        except (HTTPException, OSError) as exc:
            raise SparkError(None, "Could not complete the request. Check the connection and origin.") from exc
        if len(raw) > MAX_RESPONSE:
            raise SparkError(status, "Spark response exceeded 4 MiB.")
        try:
            result = _decode(raw)
        except (ValueError, RecursionError):
            raise SparkError(status, "Invalid JSON response.") from None
        if not isinstance(result, dict):
            raise SparkError(status, "Expected a JSON object.")
        if not 200 <= status < 300:
            error = result.get("error")
            raise SparkError(status, error if isinstance(error, str) else "Request failed.")
        if path == "session/":
            token = result.get("csrf")
            if (result.get("api") != "spark.v1" or not isinstance(token, str)
                    or not re.fullmatch("[a-zA-Z0-9]{32,64}", token)
                    or type(result.get("setup")) is not bool):
                raise SparkError(status, "Invalid Spark v1 session.")
            self._csrf = token
        return result


def _render(value, *, indent=None):
    # JSON quotes all string values. Escape terminal controls and direction overrides too.
    rendered = json.dumps(value, ensure_ascii=False, indent=indent)
    return "".join(c if c.isprintable() or c == "\n" else json.dumps(c)[1:-1] for c in rendered)


def _show(value):
    print(_render(value, indent=2))


def _approve(word):
    if input(f"Type {word} to confirm or press Enter to cancel > ").strip() != word:
        print("Cancelled.")
        return False
    return True


def _packet_bytes(packet, digest=None):
    fields = {
        "problem": {"title", "criteria"},
        "proposal": {"problem_id", "problem_digest", "kind", "summary", "evidence"},
    }
    if (not isinstance(packet, dict) or not all(isinstance(s, str) for s in packet.values())
            or packet.get("format") != "spark.exchange.v1" or packet.get("type") not in fields
            or set(packet) != {"format", "id", "type", "credit"} | fields[packet["type"]]):
        raise ValueError("Expected one Spark problem or proposal with exactly its permitted fields.")
    encoded = _json(packet)
    if len(encoded) > MAX_PACKET:
        raise ValueError("Packets must fit in 64 KiB.")
    if digest is not None and hashlib.sha256(encoded).hexdigest() != digest:
        raise ValueError("Packet digest mismatch. Start a fresh preview.")
    return encoded


def _checked_preview(result):
    if not isinstance(result.get("digest"), str):
        raise ValueError("Missing packet digest.")
    return _packet_bytes(result.get("packet"), result["digest"])


def _local_path(prompt):
    path = Path(input(prompt))
    if path.drive.startswith("\\\\") or (os.name == "nt" and ":" in path.name):
        raise ValueError("Choose a local file in a private folder.")
    return path


def _import(client):
    source = _local_path("Path to a local packet > ")
    if not source.is_file() or source.is_symlink():
        raise ValueError("Choose a regular file.")
    with source.open("rb") as stream:
        raw = stream.read(MAX_PACKET + 1)
    if len(raw) > MAX_PACKET:
        raise ValueError("Packets must fit in 64 KiB.")
    packet = _decode(raw)
    encoded = _packet_bytes(packet)
    print("Treat this as unverified text. Check for private details before sending it for validation.")
    _show(packet)
    print(f"Preview will send these fields to {client.origin}.")
    if not _approve("preview"):
        return
    # Keep one snapshot. A file replacement after the preview cannot alter the import.
    data = {"action": "preview", "raw": encoded.decode("utf-8")}
    preview = client.post("exchange/", data)
    if _checked_preview(preview) != encoded:
        raise ValueError("Server returned different content. Import stopped.")
    if packet["type"] == "proposal":
        target = preview.get("target")
        if (not isinstance(target, dict) or type(target.get("id")) is not int or target["id"] < 1
                or not isinstance(target.get("title"), str)):
            raise ValueError("Missing destination task. Import stopped.")
        print("Import will submit this proposal for review on the following task under your account.")
        _show(target)
    else:
        if "target" in preview:
            raise ValueError("Unexpected destination task. Import stopped.")
        print("Import will create an open task visible to the whole workspace.")
    _show({"digest": preview["digest"]})
    if _approve("import"):
        return client.post("exchange/", dict(data, action="receive", digest=preview["digest"], consent=True))


def _export(client, task):
    credit = input("Credit to include in this packet > ").strip()
    path = _local_path("New local .json file > ")
    if path.suffix.lower() != ".json" or path.exists() or path.is_symlink() or not path.parent.is_dir():
        raise ValueError("Choose a new .json filename in an existing private folder.")
    data = dict(action="prepare", task=task["id"], version=task["version"], credit=credit)
    preview = client.post("exchange/", data)
    encoded = _checked_preview(preview)
    if preview["packet"]["credit"] != credit:
        raise ValueError("Unexpected credit. Export stopped.")
    print("Check every field and the permission to share it. Export records a receipt and writes one file.")
    _show(preview)
    _show({"destination": str(path.absolute())})
    if not _approve("export"):
        return
    sent = client.post("exchange/", dict(data, action="send", digest=preview["digest"], consent=True))
    if _checked_preview(sent) != encoded:
        raise ValueError("The server changed the packet. No file written. Check the receipt.")
    try:
        with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
            stream.write(encoded)
    except OSError:
        raise ValueError("Receipt recorded but file write failed. Retry with the same credit and a new filename.") from None
    print("Packet saved. Deliver only through a channel agreed with the recipient.")


def _invite(client):
    print("Anyone with this code can join your workspace once. It will appear on this terminal.")
    if _approve("invite"):
        result = client.post("team/", {"action": "invite", "ticket": str(uuid4())})
        print("Give only the intended member this code through a private channel.")
        _show({k: result[k] for k in ("id", "expires", "code")})


def _access(client, action, ident):
    group = "invitations" if action == "revoke" else "members"
    records = client.get("team/")[group]
    target = next((row for row in records if row["id"] == ident), None)
    if not target:
        raise ValueError("Check the ID using team.")
    _show(target)
    if _approve(action):
        return client.post("team/", dict(action=action, id=ident))


def _id(word):
    if not re.fullmatch("[1-9][0-9]{0,17}", word):
        raise ValueError("Use a positive ID. Type help for the command list.")
    return int(word)


def _task(client, ident):
    task = client.get(f"tasks/{ident}/").get("task")
    if (not isinstance(task, dict) or type(task.get("id")) is not int or task["id"] != ident
            or type(task.get("version")) is not int or task["version"] < 1):
        raise ValueError("Unexpected task or version. Command stopped.")
    return task


def _message(client, ident):
    page = client.post("messages/", dict(action="list", message_id=ident))
    rows = page["messages"]
    if len(rows) != 1 or type(rows[0].get("id")) is not int or rows[0]["id"] != ident:
        raise ValueError("Could not verify the original message. Check chat.")
    _show(rows[0])


def _chat(client, args):
    if not args:
        page = client.get("messages/")
    elif len(args) == 1:
        return _message(client, _id(args[0]))
    elif len(args) == 2 and args[0] in {"before", "after"}:
        page = client.post("messages/", {"action": "list", args[0]: _id(args[1])})
    else:
        raise ValueError("Use chat, chat ID, chat before ID or chat after ID.")
    rows = page["messages"]
    if not rows:
        print("No messages on this page.")
        return
    for row in rows:
        where = "team" if row["task"] is None else "task " + _render(row["task"])
        if row.get("replyTo"):
            where += ", reply to " + _render(row["replyTo"])
        print(f'{_render(row["id"])}  {_render(row["author"])}  [{where}]  {_render(row["body"])}')
    print(f'chat before {_render(rows[0]["id"])}    |    chat after {_render(rows[-1]["id"])}')


def _say(client, action, ident):
    data = {"action": "send"}
    if action == "reply":
        if ident is None:
            raise ValueError("Use reply followed by a message ID.")
        _message(client, ident)
        data["replyTo"] = ident
    elif ident is not None:
        _show({"task": ident, "title": _task(client, ident)["title"]})
        data["task"] = ident
    print("Everyone in this workspace can read this message, including replies.")
    data["message"] = input("Message (up to 300 characters) > ").strip()
    _show(data)
    if _approve(action):
        return client.post("messages/", dict(data, ticket=str(uuid4())))


def _note(client, ident):
    data = {"action": "create"}
    if ident is not None:
        _show({"task": ident, "title": _task(client, ident)["title"]})
        data["task"] = ident
    print("Private to your account on this Spark. The host operator can access stored data.")
    data["body"] = input("Private note (up to 4000 characters) > ").strip()
    _show(data)
    if _approve("note"):
        note = client.post("memory/", data)["note"]
        if note.get("shared") is not False or note.get("mine") is not True:
            raise ValueError("Could not verify note privacy. Check your notes before continuing.")
        return {"private_note": note["id"]}


def _new(client, message_id):
    workspace = client.get("tasks/")["workspace"]
    _show(workspace)
    data = {"version": workspace["version"]}
    if message_id is not None:
        print("The task will link to this original message.")
        _message(client, message_id)
        data["message_id"] = message_id
    print("Everyone in this workspace can read the task.")
    data.update(title=input("Task title > "), criteria=input("How to check it > "))
    _show(data)
    if _approve("new"):
        return client.post("tasks/", data)


HELP = """chat [ID]          Read latest messages or inspect one message
chat before ID     Read older messages (use chat after ID for newer ones)
say [task-id]      Post to the workspace, optionally on a task
reply ID           Reply to a message where all members can read it
note [task-id]     Draft a private note, optionally linked to a task
notes [offset]     List your private notes
tasks [after-id]   List a page of tasks
show ID            Read the task, activity, findings and exchange receipts
new [message-id]   Create a task, optionally linked to a message
claim ID           Pick up an open task
handoff ID         Assign a task to an agreed contributor
release ID         Return a task to the pool
comment ID         Leave a shared work note as the assignee
submit ID          Propose a result with evidence
review ID          Check another member's result
recall             Look up visible sources and related work
recall-private     Also search your private notes
import             Inspect and import a problem or returned proposal
export ID          Inspect and save a problem or proposal for hand delivery
team               List members and outstanding invitations as owner
invite             Create a one-use invitation as owner
revoke ID          Revoke an invitation by invitation ID
suspend ID         Suspend access by member ID
reactivate ID      Restore access by member ID
help               Show these commands
quit               Sign out"""


def _command(client, line):
    parts = line.strip().split()
    if not parts or parts == ["help"]:
        print(HELP)
        return
    action = parts[0]
    if action == "chat":
        return _chat(client, parts[1:])
    if parts == ["import"]:
        return _import(client)
    if parts == ["team"]:
        return client.get("team/")
    if parts == ["invite"]:
        return _invite(client)
    if parts == ["tasks"]:
        return client.get("tasks/")
    if parts in (["recall"], ["recall-private"]):
        return client.post("memory/", dict(action="recall", query=input("Search > "), private=action == "recall-private"))
    if len(parts) > 2:
        raise ValueError("Type help for the command list.")
    ident = _id(parts[1]) if len(parts) == 2 else None
    if action == "new":
        return _new(client, ident)
    if action in {"say", "reply"}:
        return _say(client, action, ident)
    if action == "note":
        return _note(client, ident)
    if action == "notes":
        print("Your private notes on this Spark")
        return client.post("memory/", dict(action="list", filter="personal", offset=ident or 0))
    if ident is None:
        raise ValueError("Type help for the command list.")
    if action == "tasks":
        return client.get("tasks/?after=" + parts[1])
    if action in {"revoke", "suspend", "reactivate"}:
        return _access(client, action, ident)
    if action not in {"show", "claim", "handoff", "release", "comment", "submit", "review", "export"}:
        raise ValueError("Type help for the command list.")
    task = _task(client, ident)
    if action == "show":
        return task
    _show({k: task[k] for k in ("id", "title", "criteria", "state", "version", "assignee")})
    if action == "export":
        return _export(client, task)
    data = dict(action=action, version=task["version"])
    if action == "submit":
        data.update(kind=input("Kind (delivery, observation, counterexample, dead_end) > ").strip(),
                    summary=input("Result > "), evidence=input("Evidence someone else can check > "))
    elif action == "review":
        _show(task["findings"])
        data.update(decision=input("Decision (accepted, changes) > ").strip(), note=input("What did you check? > "))
    elif action == "comment":
        data["message"] = input("Work note visible to everyone here > ")
    elif action == "handoff":
        print("This changes the assignee immediately. Confirm the recipient agreed first.")
        data["username"] = input("Recipient's exact username > ").strip()
    _show(data)
    if _approve(action):
        return client.post(f"tasks/{ident}/", data)


def _report(exc):
    if isinstance(exc, SparkError) and exc.status is not None:
        print(f"HTTP {exc.status}")
    _show(str(exc))


def _terminal(client):
    print(HELP)
    while True:
        line = input("spark> ").strip()
        if line == "quit":
            return
        try:
            result = _command(client, line)
            if result is not None:
                _show(result)
        except (SparkError, ValueError, OSError, RecursionError) as exc:
            _report(exc)
            if isinstance(exc, SparkError) and exc.status in (None, 401):
                return
        except (KeyError, TypeError):
            print("Unexpected Spark response. Check the server and session.")
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--origin", default=DEFAULT_ORIGIN, help="Spark origin (default %(default)s)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--setup", action="store_true", help="create the first owner on this computer")
    mode.add_argument("--join", action="store_true", help="redeem a private invitation")
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("Use an interactive terminal for private prompts and previews.")
    try:
        client = SparkClient(args.origin)
        print(f"Spark at {client.origin}")
        session = client.get("session/")
        if args.setup and not session["setup"]:
            raise ValueError("First setup is unavailable at this origin.")
        workspace = input("Workspace name > ") if args.setup else None
        username = input("Username > ").strip()
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Password > ")
            if (args.setup or args.join) and password != getpass.getpass("Repeat password > "):
                raise ValueError("The passwords did not match.")
            if args.setup:
                client.setup(workspace, username, password)
            elif args.join:
                client.join(username, password, getpass.getpass("Invitation code > ").strip())
            else:
                client.login(username, password)
            del password
        try:
            _terminal(client)
        finally:
            client.logout()
    except (KeyboardInterrupt, EOFError):
        print("\nSession ended.")
        return 130
    except (SparkError, ValueError, OSError, getpass.GetPassWarning) as exc:
        _report(exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
