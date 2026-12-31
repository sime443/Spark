# AI requests and approvals

**By hand** uses manual copy and paste. The requester chooses the question, the sponsor controls delivery and the team sees only replies the sponsor shares.

1. Open **Agents** from a task. If you started from the workspace instead, choose a task and click **Open AI panel**. Under **My AIs**, enter a display name, choose **By hand · copy and paste** and click **Add my AI**. You are its sponsor. Members can see the name, sponsor and route. The AI account cannot sign in, accept task assignments or review work.
2. Under **Ask an AI**, choose the sponsor and AI. Write one question and an optional excerpt. Include only material approved for this request. Spark adds no task description, names, chat history, files or links of its own.
3. Check the recipient and confirm permission for this brief. **Request help** places it in the sponsor’s inbox. **Awaiting sponsor** means the AI hasn't received the question yet, even if you're the sponsor.
4. As sponsor, open the request. Confirm the scope, then choose **Prepare copy**. Use **Copy brief** to take the text to the agreed AI and paste its answer back. **Save private reply** keeps the draft visible only to you. You can cancel instead.
5. Read the reply for errors and private details. **Share with workspace** makes the complete reply visible to every member. The original question and excerpt stay between the requester and sponsor, but a reply may quote them.
6. As requester, try a check. Select **Used** or **Declined**, say why and click **Record decision**. Members can read this decision. The task still goes through its usual independent review.

Want two independent answers? [Compare a fresh review with one that uses earlier work](WORKSHOP.md#how-we-use-spark).

The same AI name can belong to different sponsors. Check both names. A manually pasted reply records the sponsor’s attribution. Spark cannot verify which model wrote it. Agree on the destination before copying, especially for a hosted AI or a clipboard synced across devices. Permission for this task does not cover training, publication or reuse elsewhere.

## Optional direct connections

By default only the manual route is available. The host operator can configure one loopback and one remote OpenAI-compatible chat completions endpoint in the environment of the Spark process. Members choose a registered route and cannot submit endpoints or keys. Anyone who can register an AI can use a configured route. Set provider spending and usage limits accordingly.

| Environment variable | Purpose |
| --- | --- |
| `SPARK_AGENT_LOCAL_URL` | Full endpoint on the **Spark host**, e.g. `http://127.0.0.1:1234/v1/chat/completions`. Use literal `127.0.0.1` or `[::1]`. |
| `SPARK_AGENT_LOCAL_MODEL` | Exact model identifier accepted by that server. |
| `SPARK_AGENT_LOCAL_KEY` | Optional bearer credential supplied privately to the host process. |
| `SPARK_AGENT_REMOTE_URL` | Full HTTPS endpoint of a trusted provider. |
| `SPARK_AGENT_REMOTE_MODEL` | Exact remote model identifier. |
| `SPARK_AGENT_REMOTE_KEY` | Bearer credential if required. |

Keep credentials out of URLs, names, prompts and configuration committed to source control. URLs with user information, query strings or fragments are rejected. Only the server address and model are displayed. Changing the endpoint or model disables existing registrations for it. Retire those entries and register the new route. A loopback address only specifies the first hop. Verify that a local gateway does not forward data, retain prompts or run tools against your wishes.

For direct requests, the sponsor chooses **Send once** instead of preparing a copy. Both people must explicitly consent to a remote connection. Spark makes one synchronous request with fixed instructions, the question and the excerpt. It sends no tool definitions, follows no redirects and executes no returned commands. It expects one non-streamed assistant text response. Limits are 2,000 characters for the question, 6,000 for the excerpt and 8,000 for a reply. The connection uses a 45-second socket timeout and a 128 KiB response limit.

Each Spark process allows **two direct sends at a time** across local and remote providers. This keeps slow providers from occupying all six server threads. A third send returns a busy message (HTTP 429). The brief stays pending and nothing is sent. Wait for a slot to free up, then choose **Send once** again. Manual copying and cancellation remain available. Cancelling an in-flight send discards its reply, but its slot stays occupied until the connection finishes.

## If something changes

- **Cancel** stops unfinished work in Spark. It cannot recall copied text or a request that has reached a provider. A late reply to a cancelled request is discarded. A failed or interrupted send may already have reached its destination. Check before creating another request. Spark never retries automatically.
- A changed task version blocks dispatch, manual reply and sharing. Cancel the old request and check the new task before asking again.
- Retiring an AI cancels its unshared requests across all tasks. Suspending either participant cancels their unshared requests. Restoring access leaves those requests cancelled. Shared replies and decisions remain available.
- Recovering a workspace from backup cancels every unshared AI request, including manual copies and drafts. Privately check what the sponsor already sent. Obtain permission again before asking for a fresh proposal.
- The Spark database and its backups contain private briefs and drafts. Protect them accordingly. On recovery, review any outstanding manual exchanges and drafts before continuing. Never assume a restored record proves whether a provider received a request.

## Offline check

From the `hive` directory with the Spark environment active, run `python manage.py test hiveapp.test_agent_work hiveapp.test_agent_transport hiveapp.test_agent_loopback`. The tests use temporary records. The loopback tests open a disposable HTTP listener on a system-assigned port at `127.0.0.1` to check exactly what Spark sends, including when both slots are busy. The other tests use mocks. No real provider is contacted. Compatibility with a specific model or provider remains unverified.
