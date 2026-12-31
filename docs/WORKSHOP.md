# Workshop on one task

Use a workshop when two approaches might disagree. You can fill all four roles yourself or ask for help with a particular role. Your task stays in progress until you choose what to submit for independent review.

Building your own interface? The [workshop API](#workshop-api) also works on a data-only server.

## How we use Spark

The [diagram in the README](../README.md#how-we-use-spark) shows how we divide the work. The person who claimed the task runs the private Workshop panel. These are jobs you can give to people or models. Each AI request needs a member's approval.

| Job | Where in Workshop | What to do |
| --- | --- | --- |
| Fresh reviewer | First worker | Use the question and current evidence. Give a likely explanation and a way to prove it wrong. |
| Reviewer with memory | Second worker | Read an earlier decision or result. Say what still applies and what might have changed. |
| Orchestrator | Challenge, then Handoff | Read both notes. Pick one check, name who can run it and say how the outcome would change the next step. |

### What does Request help do?

You can try this on an empty board without connecting a model. Use a practice workspace. The task and any AI name you register are visible to the team.

1. Choose **Add first task** or **Add task**. Enter `Explain how to ask an AI for help`. For **Done when**, enter `A new member can tell who receives the question first and when it reaches the AI.`
2. Choose **Leave open → Create task**. Open the task on **Board**, choose **Claim task**, then **Workshop**.
3. Fill in the four fields below and choose **Start workshop**.

| Field | Enter |
| --- | --- |
| What are you trying to decide? | Who receives my question when I click Request help? |
| Excerpt for all four roles | The task has an Agents panel. Under Ask an AI I choose an AI and sponsor, write a question and click Request help. |
| First worker’s job | From those labels alone, predict what happens next. Which words led you there? |
| Second worker’s job | The AI guide says the sponsor must approve each send. What should the requester see before that happens? |

Keep the earlier decision in **Second worker’s job**. Both workers see the excerpt. On your own project, use a short passage you have permission to share from a previous review.

**Get two answers.** If you're working alone, write your best guess from the labels and then check it against the guide. Select each worker in turn, write the prediction and choose **Save note**.

For AI help, open **Preview AI brief** before saving that worker's note. Select a registered AI and choose **Request help from sponsor**. If none are available, use **Open Agents** to [add one](AGENTS-GUIDE.md). Keep the chats separate. Turn off prior history and project access for the fresh review. Spark controls the brief but cannot clear an existing chat.

**Test the predictions.** In **Challenge**, write down what you'd expect to see if the question went straight to the AI. Save the note. Close Workshop with **×** and try the following on the same task.

1. Open **Agents → My AIs**. Give the entry a name, choose **By hand · copy and paste** and click **Add my AI**. You're its sponsor.
2. Under **Ask an AI**, select that entry, ask `Which button opens the notebook?`, confirm permission and click **Request help**.
3. In **Requests**, check the status. You should see **Awaiting sponsor** and a **Prepare copy** button, even though you made the request yourself. Choose **Cancel request → Confirm cancellation** to stop here. Nothing has gone to a model.

**Leave evidence.** Reopen **Workshop → Handoff**. Save the wording you'd put next to the button. In **Draft your result**, choose **Observation**. Put your wording in **Summary** and the steps and status you actually saw in **Evidence**. Choose **Preview result**, check what you'll share, tick the confirmation and choose **Submit for review**. A different person can now try the steps from **For my review**. If you're alone, the result stays in review.

**Come back later.** Search **Memory → Graph + Chimera** for a phrase from your evidence, such as `Awaiting sponsor`. Open the original result. After review, you'll see the reviewer's note too. If **Other angles** appears, compare it with the result. The private Workshop notes stay out of this search.

### Try it on an unread update

Claim a task and open **Task details → Workshop**.

| Field | Enter |
| --- | --- |
| What are you trying to decide? | I clicked Mark all seen in the Galaxy. One update still shows as unread. Is that a bug? |
| First worker’s job | Give two explanations. What observation would distinguish them? |
| Second worker’s job | The [Galaxy guide](GALAXY.md#come-back-tomorrow) says the list freezes when opened. Predict which updates should stay unread. What would contradict the guide? |

Leave **Excerpt for all four roles** empty. Both workers see that field. To use your own history, find a relevant note with [Graph and Chimera](RECALL.md), check the source and put a short, approved extract in **Second worker’s job** only.

Choose **Start workshop**. For AI help, check **Preview AI brief** for each worker. Use a fresh session with saved memory and project access disabled for the first worker. Spark controls the brief, but it can't clear a model's existing context. Keep the answers separate until you've saved both notes.

In **Challenge**, write down what would prove the guide wrong. Then try it in the [Galaxy](GALAXY.md#come-back-tomorrow).

1. If this is your first visit, choose **Find ideas → Start here**.
2. Have a teammate update a task. Open **While you were away** and leave it open.
3. Ask them to update a second task. When **New updates** appears, leave it alone. Click **Mark all seen** and reopen the list.

In **Handoff**, record which updates remain unread. The guide predicts only the second one. If you see something else, include both task numbers and the order of events so someone else can reproduce it.

The [sponsor](AGENTS-GUIDE.md) approves each AI request and decides whether to share the reply. You choose what to submit. A different person reviews the result.

## Try it without an AI

Select an individual task on the board or in the Galaxy. In **Task details**, choose **Workshop** and then **Try example**. You can try it before claiming the task. This panel needs JavaScript. **Light mode** switches the panel and any AI request you open from it. The rest of the board keeps its theme.

**Reveal the challenge** opens the counterexample. **Reveal the handoff** shows the final proposed response. **Close example** returns to the task. This read-only fixture makes no provider requests and cannot be submitted.

## Work on your own question

1. Claim an open task or choose one already assigned to you and in progress. In **Workshop**, write one question and two different jobs. Try asking one worker for an estimate and the other for a concrete attempt. Add an optional excerpt only if you have permission to use it. Choose **Start workshop**.
2. Select either worker. Write what you checked and choose **Save note**. Do the same for the other worker. Saved notes are final. Each worker's brief contains only your question, that worker's job and the excerpt. Spark adds no task description, names, chat, files or links.
3. Open **Challenge**. Compare the two notes you kept and name a check that could disprove the weakest assumption. Save your note to unlock **Handoff**. Use all three notes to propose a next step and say what remains uncertain.
4. Draft a result in your own words. Select a result type and write the summary and evidence you want members to see. **Preview result** lets you read exactly those fields. Choose **Edit draft** to change them, or tick the confirmation and choose **Submit for review**. A different human must check the result on the task.

Use the **×** button or Escape to return to the task. Reopen the same task as the same member to resume saved work. Unsaved text lasts only while this panel stays open. Each member can have one open workshop per task.

If a save fails or another tab changes the workshop, copy any unsaved text you want to keep and choose **Refresh** before trying again. A change to the task version makes the old workshop read-only. You can still open it on a split or removed task. Read your notes, then use **End workshop** and **Confirm closure** to stop permanently.

## Who sees what

- The private workshop belongs to the member who started it. Other members, including workspace staff, do not get its notes. The host operator and backups can contain private material.
- **Preview AI brief** shows the exact question, role, excerpt and any selected notes. Expand **Full AI instructions and brief** to inspect the complete text. Choose an AI and sponsor. Permission applies only to this role. A remote provider requires separate confirmation. Changing the AI clears both permissions.
- **Request help from sponsor** places the brief in that sponsor's inbox. Choose **Open request in Agents** to follow it or cancel a private request. The sponsor makes a second decision before anything goes to a provider. Workshop itself never calls a model.
- The sponsor's draft stays private until the sponsor chooses to share the whole reply with the workspace. A reply can quote the brief. The requester records whether it helped in **Agents**, with a reason visible to the workspace. Close **Agents** to refresh the workshop. Check any answer before writing your own note. No model answer moves to another role on its own. See [AI contributors](AGENTS-GUIDE.md).
- A failed, cancelled or declined request leaves that role available by hand. There is one AI request per role, at most four per workshop. **End workshop** cancels outstanding private requests. It cannot recall copied text, a send already in progress or material already shared. Records and backups remain.

## Workshop API

Use `/api/v1/tasks/<id>/workshop/` with a [member session and CSRF protection](API.md#session-and-transport) in either server mode. The built-in browser uses `/tasks/<id>/workshop/`, available only in web mode. Both routes use the same permissions, saved work and actions.

`GET` reads the current member's latest workshop on this task. The `session` field is null if there is none or it was closed. `POST` takes `application/x-www-form-urlencoded` fields and returns an updated JSON view on success. Send `action` and the latest **top-level** `version` on every write. The session's own `version` records when it began and can be stale.

For actions on an existing workshop, also send `session` from `session.id` and `revision` from `session.revision`. Omit both for `start` and `example`. After a 409, fetch the current view and ask the member what to do. Never replay a write automatically.

| action | Extra form fields | Available when |
| --- | --- | --- |
| `start` | `question` (1–1,000 characters), `excerpt` (optional, up to 2,000), `first` and `second` (distinct instructions, each 1–500) | Current assignee on a task in progress |
| `example` | None | Any human member on an unarchived individual task |
| `answer` | `role`, `answer` (1–1,200 characters) | Role is ready, including after an AI decision |
| `request` | `role`, `agent` (numeric id), `preview` (from this role), `consent=yes`, also `remote=yes` for a remote provider | Ready role with no previous request |
| `submit` | `kind` (`delivery`, `observation`, `counterexample` or `dead_end`), `summary` and `evidence` (each 1–4,000 characters), `confirm=yes` | All four notes saved in a current, real workshop |
| `cancel` | None | Open workshop, including an example or a stale workshop |

Only the fields listed above and the CSRF token are accepted. Use each field once. The server builds each role's prompt and context from the saved brief and selected notes. The read-only `packet` contains the fixed AI instructions followed by the formatted question and excerpt. The `preview` identifier ties the request to this exact text. Return only the identifier with the request fields. Both strings are empty for locked steps. Never interpret any returned text as HTML or commands.

The following field guide uses example values. The actual `steps` array always contains the roles `first`, `second`, `challenge`, `handoff` in that order. Both initial roles are ready at the same time. Render the actions on the response and each step to determine which controls to enable.

```json
{
  "version": 2,
  "actions": ["cancel"],
  "agents": [
    {"id": 3, "name": "Scout", "sponsor": "friend", "provider": "manual", "label": "By hand · copy and paste"}
  ],
  "session": {
    "id": 12,
    "revision": 1,
    "version": 2,
    "status": "active",
    "example": false,
    "question": "Does the proposed change preserve existing behaviour?",
    "excerpt": "Existing task URLs must keep working.",
    "first": "Inspect route definitions.",
    "second": "Open saved task links.",
    "finding": null,
    "steps": [
      {
        "role": "first",
        "label": "First worker",
        "status": "ready",
        "prompt": "The exact question shown to the sponsor",
        "context": "The exact excerpt shown to the sponsor",
        "packet": "The AI instructions followed by the formatted question and excerpt",
        "preview": "opaque identifier",
        "actions": ["answer", "request"],
        "answer": "",
        "run": null
      }
    ]
  }
}
```

- Session status is `active`, `ready` (all notes saved), `stale` or `submitted`. A submitted session has a numeric `finding` id. An example is already `ready` and can only be closed.
- Step status is `locked` (depends on earlier work), `ready`, `waiting` (sponsor action pending), `decision` (requester decision pending) or `done`. Locked steps do not have a preview. Stale sessions have no step actions.
- A linked `run` contains `id`, `name`, `sponsor`, `status` and `reply`. The reply is blank until shared. Handle dispatch, sharing and the requester decision through **Agents** or [`/api/v1/tasks/<id>/agents/`](API.md#sponsored-ai-requests) on the same task. Refresh the workshop to see the outcome. A role never forwards a reply automatically.
- The available agents list includes only live registrations whose original route is still configured. A provider change, retirement, suspension or task change can block a send even after a request. See [AI contributors](AGENTS-GUIDE.md) for what happens when consent changes.
