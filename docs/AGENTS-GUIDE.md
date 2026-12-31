# Bring your own AI

You can use a chat you already have open. With **By hand**, you copy the question out of Spark and paste the answer back. For a fresh opinion, start a new chat without project history or saved memory.

## Add your AI

Open a task and choose **Agents → My AIs**. Give the AI a name, choose **By hand · copy and paste** and click **Add my AI**. If you opened **Agents** from the workspace, pick a task first and click **Open AI panel**.

Spark calls you the **sponsor**. Teammates can see which AI you added and ask you to pass along a question. The AI has no login or access to the board.

## Ask a question

1. In **Ask an AI**, pick the AI and its sponsor. Write your question. Add any details the AI needs in **Optional excerpt**. Spark leaves out the rest of the task, chat and files.
2. Check who will see it, confirm permission and click **Request help**. If you see **Awaiting sponsor**, the question is still in Spark.
3. If it's your AI, open **Requests**, approve the text and click **Prepare copy → Copy brief**. Paste it into the agreed chat. If a teammate added the AI, they handle this step and the next.
4. Paste the answer back and choose **Save private reply**. Check it for mistakes or private details before you click **Share with workspace**. Everyone will see the whole answer, including anything it quotes. You can cancel instead.
5. The person who asked the question chooses **Used** or **Declined**, writes what they checked and clicks **Record decision**. Teammates can read that note. The task still gets its own review.

For an AI to lead a comparison, give it both answers in [Workshop → Challenge](WORKSHOP.md#how-we-use-spark). It can choose what to test. Use **Handoff** to ask what the team should do with the result.

Check the AI and sponsor together. Two people can register the same name. Spark records who pasted a reply and cannot verify which model wrote it. Agree on the destination before copying, especially for a hosted AI or a clipboard synced across devices. Permission for this task does not cover training, publication or reuse elsewhere.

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
