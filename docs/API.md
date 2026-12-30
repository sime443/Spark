# Spark v1 data API

One private installation serves one membership group. The browser, terminal and your own clients operate on the same local tasks. To run without web pages or the Observer set `SPARK_INTERFACE=data` in the server process. [Try the terminal client](CLIENT.md) or inspect the [Python implementation](../spark_client.py). No model, directory service, public host or account with a central operator is required.

## Session and transport

Paths below are relative to `/api/v1/`, with trailing slashes. Use HTTPS on a dedicated trusted origin. For private local tests use `http://127.0.0.1:4190`. Keep a separate in-memory cookie jar per installation and per member. Cookies ignore port numbers. Do not follow redirects or use a shared proxy, cookie jar or request log. The host can read data in its installation.

1. `GET session/` returns `{api:"spark.v1", csrf, member, setup}` and sets an HTTP-only cookie. `member` is the signed-in username string or `null` for an anonymous visitor. `setup` is a boolean. Check the version and the origin.
2. On **every POST** include the cookies, `X-CSRFToken` set to the last session response's `csrf` and `Origin` set to the exact origin. Send session, workshop and AI actions as `application/x-www-form-urlencoded`. All other writes take one UTF-8 `application/json` object. Supply each field once. Never put secrets, private queries or payloads into URLs.
3. `POST session/` with `action=login`, `username` and `password` starts a session. On a new installation only, from the host on loopback, use `action=setup` with `workspace`, `username`, `password1` and `password2`. For a one-use invitation use `action=join` with `username`, `password1`, `password2` and `code`. `action=logout` ends the session. Refresh both cookies and CSRF from the response after each success.
4. Sign in as an active human member. `GET /api/v1/` lists routes, API and packet versions, and the task page size. A member can see the shared workspace. Only a separate installation gives another group independent access controls and storage.

Success is HTTP 200 with JSON. Positive IDs and versions in JSON are integers up to 18 digits. Use booleans for JSON `consent` and `private`. A response with `error` explains an expected failure. Middleware errors can also be HTML. Stop on any non-2xx or unexpected shape. Check the current record after a timeout before deciding to retry.

| Status | What to do |
| --- | --- |
| 400, 413, 415 | Check the fields, encoding and size. The JSON body limit is 96 KiB. |
| 401, 403 | Recheck membership, authority, consent, session and CSRF for this origin. |
| 404, 405 | Verify scope, route, trailing slash and method. |
| 409 | Fetch the current task or preview again. Never automatically replace the expected version. |
| 429 | Respect the sign-in cooldown or busy provider. Avoid retry loops. |

## From a message to reviewed work

`GET messages/` gives `{messages,more,through}`. Up to 40 visible messages arrive in chronological order. Each has `id, author, at, task, title, body, replyTo, parent`. A general conversation has a null task. Use `POST messages/` with one of these JSON actions.

| Action | Required fields beyond action | Optional fields | Effect |
| --- | --- | --- | --- |
| `list` | — | `before` or `after` or `message_id` | Page by message ID or read a single visible source. |
| `send` | `ticket, message` | `task, replyTo` | Returns `{message}`. Use a fresh UUID per post. Only an identical retry by the same actor is idempotent. A reply inherits the original task. Maximum 300 characters. |
| `read` | `through` | — | Advances this member's read position. |

`GET tasks/` returns `{workspace:{id,title,version},tasks,more}`. Each page contains up to 50 non-archived rows in increasing ID order, including groups. The workspace root itself is separate. If `more` is true, fetch `tasks/?after=ID` using the last row's ID. This is an exclusive cursor. Pages can reflect different moments. The workspace version tracks changes to the root and can stay the same when one of its tasks changes.

Each task row has `id,parent,title,criteria,state,version,assignee`. Workspace and task IDs and versions are positive integers local to this installation. `parent` is the parent ID. `title`, `criteria` and `state` are strings. `assignee` is a username string or `null`. For a list of pending work, filter on `state == "review"`.

For review eligibility, inspect the current pending finding on `GET tasks/ID/`. `author` is the local username accountable for that finding. `reviewer` is a username or `null` until reviewed. A member cannot review their own submission. Additional checks may delay acceptance. The server validates the action against the current state.

`POST tasks/` takes `{version,title,criteria}` using the latest **workspace** version. Optionally add `message_id` to record the original local message. Titles have up to 160 characters and criteria up to 2,000. The response and both methods on `tasks/ID/` return `{task}`. Single-task results include `message_id`, the 50 most recent activity items, `findings` and `receipts`. Findings list the accountable local author, review state, summary, evidence, decision note and reviewer. A received proposal's `finding_id` links to an outside credit, which remains unverified.

Use `GET tasks/ID/` before changing a task. On `POST tasks/ID/` send `action` and that **task** version plus the fields below.

| Action | Additional fields | Effect |
| --- | --- | --- |
| `claim` | — | An open task becomes the caller's work. |
| `release` | — | The assignee or owner can put work back into the open pool. |
| `handoff` | `username` | Assign to an active member. In progress, only the assignee or owner can hand off. |
| `comment` | `message` | Assignee's work note, up to 300 characters. For ordinary discussion use `messages/`. |
| `submit` | `kind,summary,evidence` | Assignee proposes a result for another member to check. Each text field has a 4,000 character limit. |
| `review` | `decision,note` | Another member records what they checked in up to 2,000 characters. `accepted` finishes it. `changes` returns it for another attempt. |

Task states are `open`, `working`, `review`, `done` and `group`. A finding's kind is `delivery`, `observation`, `counterexample` or `dead_end`. Its decision is `pending`, `accepted` or `changes`. A fresh task version is mandatory even for actions that leave the version unchanged. The v1 interface covers common work. Attachments, project splits, peer checks, password changes and some other web workflows remain outside v1.

## Supervised workshop

`GET tasks/ID/workshop/` returns `{version,actions,session,agents}` for the signed-in member. This works in both server modes. Use the top-level `actions` and each step's `actions` to decide which controls to show. The [workshop contract](WORKSHOP.md#workshop-api) covers all six actions, field limits and the JSON response.

Use **form encoding** for `POST tasks/ID/workshop/`. Send `action` and the current top-level task `version`. For `answer`, `request`, `submit` and `cancel`, also send `session` from `session.id` and `revision` from `session.revision`. Read the updated view after every action. A stale change returns 409.

Keep the member's notes private. Before requesting help, show the exact role packet, sponsor and provider. A request goes to the sponsor. Dispatch, sharing and the requester's decision use [sponsored AI requests](#sponsored-ai-requests). Only a confirmed submission puts the member's chosen result on the task for another person to review.

## Local memory

Send one JSON action to `POST memory/`. Notebook entries have their own versions and visibility. An entry body is limited to 4,000 characters.

| Action | Fields | Result |
| --- | --- | --- |
| `create` | `body` and optional `task` or `replyTo` | `{note}` private even for a reply. |
| `list` | Optional `task,query,offset,filter` | `{notes,more}`, 30 per page. Filter defaults to `shared`, or choose `personal`. |
| `edit` | `id,version,body` | Edit an owned private entry. |
| `share` | `id,version,consent:true` | Author deliberately publishes it to everyone in this installation. |
| `withdraw` | `id,version` | Returns a new private copy, detaches replies. Copies already seen or backed up can survive. |
| `delete` | `id,version` | Removes an owned private entry, returns `{note:null}`. |
| `recall` | `query` and optional `private:true` | Returns `graph,chimera,searched,clipped,window,replies` from a fresh permission-filtered snapshot. |

Graph returns up to five source matches. Chimera proposes up to three related sources or counterexamples. Each item includes its local kind and ID, task, author, label, time, excerpt, private flag and reason. A non-null `origin` identifies the outside packet and its unverified credit. Search includes up to 400 recent records per kind, plus up to five direct references such as `#2`, `message 17`, `note 8` or `finding 4`. A mention alone never creates a historical reply. The tools do not establish truth or automatically send memories to a model.

If a [local ranker](RECALL.md) fails, the optional `fallback` array names the searches that used built-in ranking instead, for example `["chimera"]`.

## Exchange with another installation

`POST exchange/` uses the [packet rules and reference vector](EXCHANGE.md). Transport happens outside Spark through a channel chosen by the participants. A checksum identifies content. It does not authenticate a person or encrypt a file.

| Action | Required fields | Response |
| --- | --- | --- |
| `prepare` | `task,version,credit` | `{packet,digest}` with no recorded export. |
| `send` | Same plus `digest,consent:true` | Same content and a local export receipt. Write just `packet` to a new file. Nothing is delivered by the server. |
| `preview` | `raw` as a UTF-8 file's text | `{packet,digest}` plus local `target:{id,title}` for replies. No import yet. |
| `receive` | Same plus `digest,consent:true` | `{task}` with a receipt and either a new open task or a pending local submission. |

A client should show the exact approved fields and the destination, confirm permission before sending an imported file to its local server for preview, then ask for confirmation again before saving. Keep the approved bytes fixed. A packet never carries a right to reuse a person's work for training, publication or model prompts.

## Member administration

The owner can call `GET team/` for managed human members and outstanding invitation IDs and expirations. `POST team/` accepts `action=invite` with a random version 4 UUID in `ticket` and returns `{id,code,expires}`. Protect the ticket as well as the code. Resubmitting the same ticket while the invitation remains valid returns the same code. Use `revoke` with invitation `id`, or `suspend` and `reactivate` with managed member `id`. Suspended sessions are invalidated. No invitation or membership travels with an exchanged problem.

## Sponsored AI requests

`GET tasks/ID/agents/` reports the task version, available providers, active agent identities and requests visible to this member. A run's `actions` list is the current set of choices. Use **form encoding** with `action` and task `version` for `POST tasks/ID/agents/`. Each response is the updated local view. The workflow and host options are in [AI contributors](AGENTS-GUIDE.md) and [provider interfaces](PROVIDERS.md).

| Action | Other form fields |
| --- | --- |
| `register` | `name,provider` from the local list. Use `manual` for by-hand assistance. |
| `retire` | `agent` ID as sponsor. |
| `request` | `agent,prompt,context,consent=yes`. Context is optional. Only supply approved text. |
| `dispatch` | `run,consent=yes` as sponsor. Both request and dispatch require separate `remote=yes` on a remote route. |
| `reply` | `run,reply` from the sponsor for a by-hand request. This saves a private draft. |
| `share` | `run` to publish the complete draft to the workspace. |
| `decide` | `run,decision,note` from the requester. Record `used` or `declined` and why. |
| `cancel` | `run` while permitted. Cancellation cannot recall data already sent. |

Run IDs are local. AI identities have no sign-in rights. Human accounts retain authority for every provider call, publication, submission and review. A custom client is trusted to present those decisions faithfully. Keep all credentials under the operator's control.
