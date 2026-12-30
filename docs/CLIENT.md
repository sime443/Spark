# Use Spark from a terminal

A member needs Python 3.11 or later, a trusted copy of [spark_client.py](../spark_client.py) and the address of their Spark. The client uses only the Python standard library. If the server is already running, skip to [Sign in](#sign-in). The same client works with either server interface.

## Start a data-only server

On the host, use a fresh, verified release in a private local folder. Start in the directory containing `spark.py`, with no inherited `HIVE_*`, `SPARK_*` or `DJANGO_*` settings. Use a separate extraction, data directory and port for each independent installation. The server needs Python 3.11+ with SQLite and venv. Setup installs its dependencies from the included wheels.

**Windows PowerShell**

```powershell
python -I -B verify_release.py --fresh
$env:SPARK_INTERFACE = "data"
.\spark.cmd setup
.\spark.cmd doctor
.\spark.cmd start
```

**macOS or Linux**

```sh
python3 -I -B verify_release.py --fresh
export SPARK_INTERFACE=data
sh spark.sh setup
sh spark.sh doctor
sh spark.sh start
```

Leave this terminal open. Data mode serves `/api/v1/` with the web pages, assets and Observer disabled. On later starts set `SPARK_INTERFACE=data` again in the server terminal and use only the start command. The default interface is `web`. Use **Ctrl+C** in the server terminal to stop your instance.

**Create the owner immediately**, before enabling remote access. In a second terminal on the host, from the folder with `spark_client.py`, run the following command. Use `python3` in place of `python` on macOS or Linux.

```sh
python -I -B spark_client.py --setup
```

Choose a workspace, username and a unique password of at least 12 characters. The first local visitor to finish setup owns the workspace. The session opens at `spark>`. Type `help` for commands or `quit` to sign out.

## Sign in

Run one command per session from a private, interactive terminal. For an existing account on the same host, use the default address `http://127.0.0.1:4190`.

```sh
python -I -B spark_client.py
```

For a different port, supply the whole origin, for example `--origin http://127.0.0.1:4201`. For another computer, first follow [Private HTTPS access](OPERATIONS.md#private-https-access). Replace the example hostname with the trusted address your operator gave you. Omit `/api/v1/` from the address.

```sh
python -I -B spark_client.py --origin https://spark.example.test
```

The client accepts plain HTTP only on `127.0.0.1` and `[::1]`. It checks HTTPS certificates, ignores proxy settings and stops at redirects. Verify the printed origin before entering secrets. Passwords and invitation codes go into hidden prompts. Keep terminal recording off. The client holds cookies in memory and attempts to sign out when you leave.

### Give a member access

One installation is a single trust group. Everyone admitted can see the shared work and evidence. To exchange just one problem with another group, use independent installations and the packet workflow below.

1. As owner, type `invite` and confirm. The code appears once on the terminal and may remain in scrollback. Give the intended member the origin and use a private channel for the one-use code.
2. The member runs `python -I -B spark_client.py --origin https://spark.example.test --join` with the actual origin. They choose their own username and password and enter the code.
3. As owner, use `team` to see active invitations and member IDs. Use `revoke 3` for invitation 3, or `suspend 4` and `reactivate 4` for member 4. Check the displayed target before confirming. Reactivated members sign in again.

## Start with a conversation

At `spark>`, type `chat` for recent messages. The first number on each line is a message ID. The bracketed label shows the team or task and any reply link. Use `chat before 21` for older messages, `chat after 21` for newer ones or `chat 21` for the full message. These are manual lookups. Reading here leaves your web read position unchanged.

**Everyone in this workspace can read messages, replies, tasks and work notes.** At a confirmation prompt, type the command word to proceed or press Enter to cancel.

1. Use `say` to ask the team a question. Enter up to 300 characters on one line. Review the text and type `say` to post it. Use `reply 21` to answer message 21 in its original conversation.
2. Use `new 21` to turn the idea into a task. Check the original message and enter your own task title and completion criterion. `show 14` on a resulting task numbered 14 includes the original `message_id`. Use `new` alone to start without a message.
3. Use `say 14` for discussion on task 14. If someone has agreed to take it, use `handoff 14` and enter their exact username. Confirming immediately changes the assignee. For work in progress, the current assignee or owner can do this. The assignee can use `comment 14` to leave a shared work note.

### Keep a draft private

Use `note` for a personal note or `note 14` to link it to task 14. Enter up to 4,000 characters on one line. Check the preview and type `note` to save. Linking a note to a task keeps it private to your account. The host operator can access stored data and the preview may remain in terminal scrollback.

Use `notes` for your latest 30 private notes and `notes 30` for the next page. Use `recall-private` to include them in a search. The terminal has no publish command for notes. If you choose to share an observation, compose a separate message and check the audience first.

## Carry one problem out and an answer back

Suppose one group wants to know if a sign is legible after dark. Another group can test a sample. Both groups use their own accounts and task IDs. Type commands at `spark>` and use the actual IDs printed by each installation. Enter one line per prompt. Press Enter at a confirmation to cancel.

1. **Originating group** — Use `new`. For the title try *Check the entrance sign*. For the criterion try *Can someone read every word from five metres at dusk?* If the new task is 14, use `claim 14` and then `export 14`. Enter a credit alias and a new filename such as `question.json` in a private, unsynced folder. Inspect the title, criterion, credit and identifiers. Type `export` only if you have permission to share those details. Hand the file to the other group through an agreed channel. Keep task 14 claimed and at the same version while waiting.
2. **Receiving group** — Type `import` and give the path to the packet. You see the fields locally first. Treat them as unverified text. Type `preview` to send those fields to your own Spark for validation. Type `import` only if the workspace may see this material. An open task appears with its own local ID.
3. **Test and return** — For a local task numbered 8, use `claim 8`, perform the test and run `submit 8`. Choose `delivery`, `observation`, `counterexample` or `dead_end`. Give the actual result and evidence a reviewer can check. The author can then use `export 8` to inspect the proposed answer, its link to the original problem and the credit. Confirm only the permitted content. Hand the new file back. No command delivers a file to another group.
4. **Originating group** — The member who exported the problem uses `import`, inspects the proposal and confirms `preview`. Check the destination task before typing `import`. This records the proposal under the importing member’s account, with outside credit marked unverified. A different member can use `show 14` and `review 14` to record `accepted` or `changes` with a note about what they checked.
5. **Find it again** — Use `recall` and enter `#14` or a few words. `graph` contains matching sources and `chimera` suggests other angles. Use `recall-private` only when you want to include your personal notes in the search. Use `tasks` to browse or `tasks 50` to request the page after ID 50.

A packet is one UTF-8 JSON object up to 64 KiB. Its digest binds the reviewed fields. Verify the sender and their permission separately. Review free text for private information and respect separate permissions for AI use, training or publicity. Keep files and backups private.

## Use the Python library

The [review queue](../examples/README.md) is a working read-only client. It also has a fictional demo with no network access. Its task list and the Galaxy use the same local IDs.

For an application with `spark_client.py` on its import path, create one `SparkClient` for each member session. This example reads task IDs without displaying the session, password or content.

```python
import getpass
import warnings
from spark_client import SparkClient

client = SparkClient("http://127.0.0.1:4190")
with warnings.catch_warnings():
    warnings.simplefilter("error", getpass.GetPassWarning)
    client.login(input("Username > "), getpass.getpass("Password > "))
try:
    page = client.get("tasks/")
    print([task["id"] for task in page["tasks"]])
finally:
    client.logout()
```

`get("session/")` works before sign-in. `setup(workspace, username, password)` and `join(username, password, code)` also open sessions. `get(path)` and `post(path, data)` return dictionaries. Paths are relative to `/api/v1/`. The client handles form encoding for sessions, workshops and agent requests, JSON for other writes, and the origin and CSRF headers. Use the latest workspace version to create a task and the latest task version for changes. For a lookup, call `client.post("memory/", {"action": "recall", "query": "#14"})`.

The library leaves consent to your interface. Show the exact destination and fields before disclosure. Get a fresh human decision before any import, export, sharing or dispatch. Keep credentials, cookies, invitation codes and private responses out of logs.

### Build a workshop view

The Python library supports workshops in either server mode. In the signed-in `try` block above, use a real task ID in place of 14. This reads the available controls without printing notes or briefs.

```python
path = "tasks/14/workshop/"
view = client.get(path)
print(view["actions"])
if view["session"]:
    for step in view["session"]["steps"]:
        print(step["role"], step["status"], step["actions"])
```

When a member selects an offered **Try example** action, call `client.post(path, {"action": "example", "version": view["version"]})`. Render the returned view. The [workshop API](WORKSHOP.md#workshop-api) explains how to continue, close an example and obtain permission for each disclosure. These are library calls. The interactive terminal has no workshop command.

## Recover from an interruption

- `SparkError.status` carries the HTTP status, or `None` for a connection failure. The client stops on unexpected responses and limits replies to 4 MiB. It never retries a write. After a lost connection, check `chat`, `notes`, the task, receipts or invitation list before trying again.
- On `401` sign in again. On `403` check the account and origin. On `409` inspect the latest task and receipt. A stale version, duplicate import or changed packet requires a fresh decision. On `429` pause before signing in again.
- An export records its receipt before the file write. If writing fails, check `show ID` and repeat the export with the same credit and a different filename. The client refuses to overwrite an existing file.
