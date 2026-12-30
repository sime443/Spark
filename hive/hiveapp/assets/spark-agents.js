// All member and model text stays in text nodes or form values.
const statusNames = {
  requested: "Awaiting sponsor", sending: "Sending", waiting: "Awaiting reply",
  draft: "Private draft", proposed: "Ready to review", used: "Used", declined: "Declined",
  cancelled: "Cancelled", failed: "Send failed"
};
const node = (tag, cls = "", text) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
};
const hint = text => node("p", "sa-hint", text);
const stack = () => node("div", "sa-stack");
const row = () => node("div", "sa-row");
const when = stamp => new Date(stamp).toLocaleString(undefined, {dateStyle:"medium", timeStyle:"short"});

function button(text, onClick, cls = "secondary") {
  const el = node("button", cls, text);
  el.type = "button";
  el.addEventListener("click", onClick);
  return el;
}

function form(onSubmit) {
  const el = node("form", "sa-stack");
  el.autocomplete = "off";
  el.addEventListener("submit", event => {
    event.preventDefault();
    onSubmit();
  });
  return el;
}

function submit(text) {
  const btn = node("button", "sa-submit", text);
  btn.type = "submit";
  return btn;
}

function field(parent, title, el) {
  const label = node("label", "", title);
  label.append(el);
  parent.append(label);
  return el;
}

function textField(parent, title, limit, rows = 0, required = true) {
  const el = node(rows ? "textarea" : "input");
  if (rows) el.rows = rows;
  el.maxLength = limit;
  el.required = required;
  el.autocomplete = "off";
  return field(parent, title, el);
}

function pick(parent, title, entries) {
  const el = node("select");
  el.required = true;
  el.append(new Option("Choose…", ""));
  for (const [value, label] of entries) el.append(new Option(label, value));
  return field(parent, title, el);
}

function check(parent, text) {
  const label = node("label", "sa-check");
  const box = node("input");
  box.type = "checkbox";
  box.autocomplete = "off";
  box.checked = false;
  box.required = true;
  label.append(box, node("span", "", text));
  parent.append(label);
  return box;
}

function consent(parent, item, wording) {
  parent.replaceChildren(node("p", "sa-route", item.label));
  if (item.provider === "manual") {
    parent.append(hint("Agree on the AI before copying. Get separate permission for a hosted service."));
  }
  const yes = check(parent, wording);
  const remote = item.provider === "remote"
    ? check(parent, "I also have permission to send this brief to the remote provider shown above.") : null;
  return () => ({consent: yes.checked ? "yes" : "", ...(remote ? {remote: remote.checked ? "yes" : ""} : {})});
}

function confirmAction(label, message, action, callback) {
  const box = node("details", "sa-danger");
  box.append(node("summary", "", label), hint(message), button(action, callback));
  return box;
}

function badge(run) {
  return node("span", "sa-badge sa-" + run.status, statusNames[run.status]);
}

function overview(parent, data, options) {
  const tasks = (options.tasks || []).filter(t => !t.archived && t.state !== "group");
  if (tasks.length) {
    const picker = form(() => {
      const task = tasks.find(t => String(t.id) === selected.value);
      if (task) options.showTaskAgents(task.id, task.title);
    });
    const selected = pick(picker, "Choose a task to ask for help or add your AI",
      tasks.map(task => [task.id, "#" + task.id + " · " + task.title]));
    picker.classList.add("sa-picker");
    picker.append(submit("Open AI panel"));
    parent.append(picker);
  } else {
    parent.append(hint("Open an individual task on the board to add an AI or ask for help."));
  }
  parent.append(node("h3", "", "Your inbox"));
  if (!data.inbox.length) {
    parent.append(hint("No pending requests. You'll see requests you make or sponsor here."));
  }
  for (const run of data.inbox) {
    const card = node("section", "sa-card sa-stack");
    const title = row();
    title.append(node("strong", "", run.title), badge(run));
    const links = row();
    links.append(button("View request", () => options.showTaskAgents(run.task, run.title, run.id)),
      button("Open task", () => options.openTask(run.task), "quiet"));
    card.append(title, hint("#" + run.id + " · " + run.requester + " asked " + run.name +
      " with " + run.sponsor + " · " + when(run.created)), links);
    parent.append(card);
  }
}

function registry(data, save) {
  const panel = stack();
  const add = form(() => save({action: "register", name: name.value, provider: route.value}));
  const name = textField(add, "Name for your AI", 40);
  const route = pick(add, "How will it receive a brief?", data.providers.map(p => [p.id, p.label]));
  add.append(hint("Other members see the name, your handle and the route. Every request waits for your approval. The AI has no login."),
    submit("Add my AI"));
  if (data.archived) panel.append(hint("Choose an active task to add an AI."));
  else panel.append(add);
  for (const agent of data.agents.filter(a => a.mine)) {
    const card = node("section", "sa-card sa-stack");
    card.append(node("strong", "", agent.name), hint(agent.label));
    if (!agent.available) card.append(hint("Unavailable. Check the original provider with your host."));
    card.append(confirmAction("Retire " + agent.name,
      "Retiring cancels all unshared requests for this AI across every task. Shared proposals stay visible. A send already in progress cannot be recalled.",
      "Retire AI and cancel requests", () => save({action: "retire", agent: agent.id})));
    panel.append(card);
  }
  return panel;
}

function ask(data, save, switchTo) {
  if (data.can_request === false) {
    const empty = stack();
    empty.append(hint("Choose an active, individual task to request AI help."));
    return empty;
  }
  const available = data.agents.filter(a => a.available);
  if (!available.length) {
    const empty = stack();
    empty.append(hint("No AI is available yet. You can bring one by copying and pasting, even without a connected provider."),
      button("Add my AI", () => switchTo("mine")));
    return empty;
  }
  let permissions;
  const panel = form(() => save({
    action: "request", agent: selected.value, prompt: question.value, context: excerpt.value, ...permissions()
  }));
  const selected = pick(panel, "AI and sponsor", available.map(a => [a.id, a.name + " · " + a.sponsor]));
  const question = textField(panel, "What should they investigate?", 2000, 3);
  const excerpt = textField(panel, "Optional excerpt", 6000, 4, false);
  panel.append(hint("Only this question and excerpt go into the brief. Spark adds no task details, files or history."));
  const block = stack();
  const send = submit("Request help");
  send.disabled = true;
  panel.append(block, send);
  selected.addEventListener("change", () => {
    const agent = available.find(a => String(a.id) === selected.value);
    send.disabled = !agent;
    if (!agent) return block.replaceChildren();
    permissions = consent(block, agent, "I have permission to share this exact brief with " + agent.sponsor +
      " and " + agent.name + " for this task.");
    block.append(hint("The sponsor receives your request first. Nothing goes to the AI yet."));
  });
  for (const input of [question, excerpt]) {
    input.addEventListener("input", () => {
      for (const box of block.querySelectorAll("input")) box.checked = false;
    });
  }
  return panel;
}

function handoff(run, send) {
  const panel = form(() => send("reply", {reply: reply.value}));
  const packet = field(panel, "Approved brief", node("textarea", "sa-copy"));
  packet.readOnly = true;
  packet.rows = 6;
  packet.value = run.packet;
  const status = hint("");
  status.setAttribute("role", "status");
  const copy = button("Copy brief", async () => {
    try {
      await navigator.clipboard.writeText(run.packet);
      status.textContent = "Copied. Paste only into the agreed AI.";
    } catch {
      packet.focus();
      packet.select();
      status.textContent = "Text selected. Use your device’s Copy command.";
    }
  });
  const tools = row();
  tools.append(copy, status);
  panel.append(tools);
  const reply = textField(panel, "Paste the AI’s reply", 8000, 5);
  panel.append(submit("Save private reply"));
  return panel;
}

function decision(send) {
  const panel = form(() => send("decide", {decision: choice.value, note: note.value}));
  const choice = pick(panel, "Did you use this proposal?", [["used", "Used"], ["declined", "Declined"]]);
  const note = textField(panel, "What did you check, and why?", 1000, 3);
  panel.append(hint("Your decision and note will be visible to the workspace. The task still needs its usual review."),
    submit("Record decision"));
  return panel;
}

function requestCard(run, data, save) {
  const card = node("details", "sa-card");
  const head = node("summary");
  const name = node("span", "sa-id");
  name.append(node("strong", "", "#" + run.id + " · " + run.name), node("span", "sa-hint",
    "Requested by " + run.requester + " · Sponsored by " + run.sponsor + " · " + when(run.created)));
  head.append(name, badge(run));
  const body = stack();
  card.append(head, body);
  const can = action => run.actions.includes(action);
  const send = (action, fields = {}) => save({action, run: run.id, ...fields});
  const text = (label, value) => {
    if (value) body.append(node("div", "sa-caption", label), node("p", "sa-body", value));
  };
  if (!can("dispatch")) body.append(hint(run.label));
  if (!can("reply")) {
    text("Question", run.prompt);
    text("Excerpt", run.context);
  }
  text(run.shared ? "Shared proposal" : "Private draft", run.reply);
  text("Decision by " + run.requester, run.note);
  if (can("dispatch")) {
    const panel = form(() => send("dispatch", permissions()));
    const permissions = consent(panel, run, "I approve this exact brief for " + run.name + " on this task.");
    panel.append(submit(run.provider === "manual" ? "Prepare copy" : "Send once"));
    body.append(panel);
  } else if (can("reply")) {
    body.append(handoff(run, send));
  } else if (can("share")) {
    const panel = form(() => send("share"));
    panel.append(hint("Check the draft for mistakes and private details. Everyone in the workspace will see the whole reply, including anything it quotes."),
      submit("Share with workspace"));
    body.append(panel);
  } else if (can("decide")) {
    body.append(decision(send));
  } else if (run.status === "sending") {
    body.append(hint("The provider may have received this brief. Check again before making another request."));
  } else if (run.status === "failed") {
    body.append(hint("No usable reply came back. The provider may have received the brief. Spark won’t retry."));
  } else if (can("cancel")) {
    const changed = run.version !== data.version || !data.agents.some(a => a.id === run.agent && a.available);
    body.append(hint(changed ? "The task or route changed. Cancel and check the details before asking again."
      : "Waiting for " + run.sponsor + " to continue."));
  }
  const milestones = [
    ["dispatched", run.provider === "manual" ? "Prepared" : "Dispatched"],
    ["responded", "Reply saved"], ["shared", "Shared"], ["decided", "Decided"],
    ["cancelled", run.cancelled_by ? "Cancelled by " + run.cancelled_by : "Cancelled"],
    ["failed", "Failed"]
  ].filter(([key]) => run[key]).map(([key, label]) => label + " " + when(run[key]));
  if (milestones.length) body.append(hint(milestones.join(" · ")));
  if (can("cancel")) {
    body.append(confirmAction("Cancel request",
      "Stop this request in Spark. Copied text and briefs already sent cannot be recalled.",
      "Confirm cancellation", () => send("cancel")));
  }
  return card;
}

function taskPanel(parent, data, save, selected, focusedRun) {
  const tabs = row();
  tabs.classList.add("sa-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", "AI requests and settings");
  const runs = stack();
  const panels = {runs, ask: ask(data, save, switchTo), mine: registry(data, save)};
  const controls = {};
  function switchTo(key) {
    for (const [id, panel] of Object.entries(panels)) {
      panel.hidden = id !== key;
      controls[id].setAttribute("aria-pressed", String(key === id));
    }
  }
  for (const [key, title] of [["runs", "Requests · " + data.runs.length], ["ask", "Ask an AI"], ["mine", "My AIs"]]) {
    controls[key] = button(title, () => switchTo(key), "");
    tabs.append(controls[key]);
  }
  const lead = focusedRun || data.runs.find(r => r.actions.some(a => a !== "cancel"))?.id || data.runs[0]?.id;
  if (!data.runs.length) runs.append(hint("No requests here yet. Ask one AI about this task or add your own."));
  for (const run of data.runs) {
    const card = requestCard(run, data, save);
    card.open = run.id === lead;
    if (card.open) runs.prepend(card);
    else runs.append(card);
  }
  parent.append(tabs, ...Object.values(panels));
  switchTo(selected || (data.runs.length || data.archived ? "runs" : data.agents.some(a => a.available) ? "ask" : "mine"));
}

export async function showAgents(host, options) {
  const {taskId, title, openTask, request, refresh} = options;
  const path = taskId ? "/tasks/" + taskId + "/agents/" : "/agents/";
  const root = node("div", "spark-agents sa-stack");
  const bar = row();
  bar.classList.add("sa-top");
  if (taskId) bar.append(button("#" + taskId + " · " + title, () => openTask(taskId), "sa-task"));
  else bar.append(hint("Choose one task. Only a brief you approve can go to an AI."));
  const reload = button("Refresh", () => load(), "quiet");
  bar.append(reload);
  const notice = node("p", "sa-hint");
  notice.tabIndex = -1;
  notice.setAttribute("role", "status");
  const content = stack();
  root.append(bar, notice, content);
  host.replaceChildren(root);
  let version;
  let busy = false;
  function report(message, failed = false) {
    notice.classList.toggle("sa-error", failed);
    notice.textContent = message;
    notice.hidden = !message;
  }
  async function load(fields) {
    if (busy) return;
    busy = true;
    reload.disabled = true;
    content.inert = true;
    report(fields?.action === "dispatch" ? "Preparing this one request…" : fields ? "Saving…" : "Loading…");
    try {
      const data = await request(path, fields ? {...fields, version} : undefined);
      if (!host.contains(root)) return;
      version = data.version;
      content.replaceChildren();
      const action = fields?.action;
      let selected;
      if (action) selected = action === "register" ? "ask" : action === "retire" ? "mine" : "runs";
      const focus = action === "request" ? data.runs[0]?.id : fields?.run || options.runId;
      if (taskId) taskPanel(content, data, load, selected, focus);
      else overview(content, data, options);
      const dispatched = action === "dispatch" && data.runs.find(run => run.id === fields.run);
      report({
        register: "AI added. You can ask a question now.",
        retire: "AI retired. Its unshared requests are cancelled.",
        request: "Request saved. The sponsor must approve it before dispatch.",
        dispatch: dispatched && statusNames[dispatched.status],
        reply: "Private draft saved. Review it before sharing.",
        share: "Proposal shared with the workspace.",
        decide: "Decision recorded.",
        cancel: "Request cancelled."
      }[action] || "", dispatched?.status === "failed");
      if (fields && !notice.hidden) notice.focus();
      if (action === "share" || action === "decide") refresh?.();
    } catch (error) {
      if (!host.contains(root)) return;
      report(error.message || "Unable to load AI requests. Refresh to check the latest state.", true);
      notice.focus();
    } finally {
      busy = false;
      reload.disabled = false;
      content.inert = false;
    }
  }
  await load();
}
