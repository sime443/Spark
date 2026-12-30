// A workshop opens only on a member's click. The server owns every transition.
// Keep all workshop text in text nodes and field values, never in the task DOM.
const el = (tag, cls, text) => {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text !== undefined) item.textContent = text;
  return item;
};
const stack = () => el("div", "wk-stack");
const row = () => el("div", "wk-row");
const hint = text => el("p", "wk-hint", text);
const text = value => el("p", "wk-text", value);
const caption = value => el("p", "wk-caption", value);

function button(label, click, cls = "secondary") {
  const control = el("button", cls, label);
  control.type = "button";
  control.addEventListener("click", click);
  return control;
}

function details(label, ...children) {
  const box = el("details");
  box.append(el("summary", "", label), ...children);
  return box;
}

function form(onSubmit) {
  const panel = el("form", "wk-stack");
  panel.autocomplete = "off";
  panel.addEventListener("submit", event => {
    event.preventDefault();
    onSubmit(Object.fromEntries(new FormData(panel)));
  });
  return panel;
}

function submit(label) {
  const item = el("button", "wk-action", label);
  item.type = "submit";
  return item;
}

function field(parent, title, name, input) {
  const label = el("label", "", title);
  input.name = name;
  input.required = true;
  input.autocomplete = "off";
  label.append(input);
  parent.append(label);
  return input;
}

function pick(parent, title, name, choices) {
  const input = field(parent, title, name, el("select"));
  input.append(new Option("Choose…", ""));
  for (const [id, label] of choices) input.append(new Option(label, id));
  return input;
}

function permission(parent, name, message) {
  const box = el("input");
  box.type = "checkbox";
  box.name = name;
  box.value = "yes";
  box.required = true;
  box.autocomplete = "off";
  const label = el("label", "wk-check");
  label.append(box, el("span", "", message));
  parent.append(label);
}

// Drafts live only in this open dialog. Preserve the other worker's typing on
// save, but never remember a recipient, any permission or a confirmation.
function note(parent, draft, label, name, limit, rows, placeholder) {
  const input = field(parent, label, name, el("textarea"));
  input.rows = rows;
  input.maxLength = limit;
  input.placeholder = placeholder;
  input.value = draft[name] || "";
  input.addEventListener("input", () => {
    draft[name] = input.value;
    input.setCustomValidity(input.required && !input.value.trim() ? "Enter some text." : "");
  });
  return input;
}

const kinds = [
  ["delivery", "Completed work"], ["observation", "Observation"],
  ["counterexample", "Counterexample"], ["dead_end", "Dead end"]
];
const runStates = {
  requested: "Awaiting sponsor approval", sending: "Sending", waiting: "Awaiting a reply",
  draft: "Sponsor reviewing a private draft", proposed: "Your decision needed",
  used: "Used", declined: "Declined", cancelled: "Cancelled", failed: "Send failed"
};

function showRequest(parent, run, agents) {
  const item = stack();
  item.classList.add("wk-box");
  item.append(caption("Request #" + run.id + " · " + runStates[run.status]),
    text(run.name + " · Sponsored by " + run.sponsor));
  if (run.reply) item.append(caption("AI reply shared with the workspace"), text(run.reply));
  if (run.status === "proposed") {
    item.append(hint("Record whether you used the proposal in Agents. Everyone in the workspace can read your reason. Then write your own private note here."));
  } else if (run.status === "failed") {
    item.append(hint("The provider may have received this brief. Spark won’t retry. Finish this role by hand."));
  } else if (run.status === "cancelled" || run.status === "declined") {
    item.append(hint("This role has used its one request. You can finish by hand."));
  } else if (!run.reply) {
    item.append(hint("The sponsor controls sending and sharing. You can cancel an unshared request in Agents, then finish by hand."));
  }
  item.append(button("Open request in Agents", () => agents(run.id)));
  parent.append(item);
}

function askAI(step, available, save, agents) {
  const box = details("Preview AI brief");
  let recipient;
  const panel = form(fields => {
    if (!recipient || fields.agent !== String(recipient.id) || fields.consent !== "yes") return;
    if (recipient.provider === "remote" && fields.remote !== "yes") return;
    save("request", {...fields, role:step.role, preview:step.preview});
  });
  box.append(panel);
  panel.append(caption("Exact question and role"), text(step.prompt),
    caption("Exact excerpt and selected notes"), step.context ? text(step.context) : hint("No excerpt or notes."),
    details("Full AI instructions and brief", el("pre", "wk-packet", step.packet)));
  if (!available.length) {
    panel.append(hint("No AI is available. You can finish by hand or add your own AI in Agents."),
      button("Open Agents", () => agents()));
    return box;
  }
  const choice = pick(panel, "AI and sponsor", "agent",
    available.map(a => [a.id, a.name + " · " + a.sponsor + " · " + a.label]));
  const controls = stack();
  panel.append(controls);
  choice.addEventListener("change", () => {
    controls.replaceChildren();
    recipient = available.find(item => String(item.id) === choice.value);
    const agent = recipient;
    if (!agent) return;
    controls.append(text(agent.label),
      hint("One request is available for this role. The sponsor approves any send in Agents and may share the full reply with the workspace, including quotes from this brief."));
    if (agent.provider === "manual") {
      controls.append(hint("Agree on the AI before copying. A hosted service needs separate permission."));
    }
    permission(controls, "consent", "I have permission to share this exact brief, including any notes, with " +
      agent.sponsor + " and " + agent.name + " for this role.");
    if (agent.provider === "remote") {
      permission(controls, "remote", "I also have permission to send this brief to the remote provider shown above.");
    }
    controls.append(submit("Request help from sponsor"));
  });
  return box;
}

function brief(parent, draft, save) {
  const panel = form(fields => save("start", fields));
  panel.append(el("h3", "", "Your question"));
  note(panel, draft, "What are you trying to decide?", "question", 1000, 2, "Ask one question both workers can test.");
  note(panel, draft, "Excerpt for all four roles (optional)", "excerpt", 2000, 2,
    "Only include details you have permission to use.").required = false;
  const pair = el("div", "wk-pair");
  note(pair, draft, "First worker’s job", "first", 500, 3, "Estimate what it will take.");
  note(pair, draft, "Second worker’s job", "second", 500, 3, "Try a concrete plan.");
  panel.append(pair, hint("Give them different jobs. Each worker gets only their own instructions, your question and the excerpt."),
    submit("Start workshop"));
  parent.append(panel);
}

function example(parent, session, close) {
  const [first, second, challenge, handoff] = session.steps;
  const pair = el("div", "wk-pair");
  for (const [label, step] of [["Estimate", first], ["Packing plan", second]]) {
    const card = el("div", "wk-box wk-stack");
    card.append(caption(label), text(step.answer));
    pair.append(card);
  }
  const reveal = details("Reveal the challenge", text(challenge.answer));
  const result = details("Reveal the handoff", text(handoff.answer));
  parent.append(caption("Worked example · No AI"), el("h3", "", session.question), text(session.excerpt),
    pair, hint("Which answer would you trust? What assumption would you check first?"),
    reveal, result, button("Close example", close));
}

function result(parent, draft, save) {
  const editor = form(fields => {
    fields.summary = fields.summary.trim();
    fields.evidence = fields.evidence.trim();
    const preview = form(({confirm}) => {
      if (confirm === "yes") save("submit", {...fields, confirm});
    });
    preview.append(caption("Workspace preview"), el("h3", "", kinds.find(([id]) => id === fields.kind)[1]),
      caption("Summary"), text(fields.summary), caption("Evidence"), text(fields.evidence));
    permission(preview, "confirm", "I have checked this result and agree to share it with the workspace for independent human review.");
    const controls = row();
    controls.append(button("Edit draft", () => {
      preview.remove();
      editor.hidden = false;
      kind.focus();
    }), submit("Submit for review"));
    preview.append(controls);
    editor.hidden = true;
    parent.append(preview);
    preview.tabIndex = -1;
    preview.focus();
  });
  editor.append(el("h3", "", "Draft your result"),
    hint("The workshop stays private. Write the summary and evidence you want members to see. Another human must check the result."));
  const kind = pick(editor, "Result type", "kind", kinds);
  kind.value = draft.kind || "";
  kind.addEventListener("change", () => { draft.kind = kind.value; });
  note(editor, draft, "Summary", "summary", 4000, 3, "What did you deliver or learn?");
  note(editor, draft, "Evidence", "evidence", 4000, 3, "How can another person check it?");
  editor.append(submit("Preview result"));
  parent.append(editor);
}

function readOnly(parent, session) {
  parent.append(el("h3", "", session.question));
  if (session.excerpt) parent.append(text(session.excerpt));
  for (const step of session.steps) {
    const entry = details(step.label);
    if (step.role === "first" || step.role === "second") entry.append(hint(session[step.role]));
    if (step.answer) entry.append(text(step.answer));
    if (entry.childElementCount > 1) parent.append(entry);
  }
}

const stepStatus = {
  ready:"Write a note", waiting:"Waiting", decision:"Decide", done:"Saved"
};

function nextStep(steps, preferred) {
  const find = status => steps.find(step => step.status === status);
  return steps.find(step => step.role === preferred && step.status !== "locked") ||
    find("decision") || find("ready") || find("waiting");
}

function workbench(parent, data, selected, draft, save, select, agents) {
  const {session, actions} = data;
  const {steps} = session;
  const current = nextStep(steps, selected);
  const count = steps.filter(s => s.status === "done").length;
  parent.append(caption("Private · " + count + " of 4 notes saved"), el("h3", "", session.question));
  if (session.excerpt) parent.append(details("Excerpt for these roles", text(session.excerpt)));
  const nav = el("div", "wk-steps");
  nav.setAttribute("role", "group");
  nav.setAttribute("aria-label", "Workshop roles");
  for (const step of steps) {
    const control = button(step.label, () => select(step.role), "wk-step");
    control.disabled = step.status === "locked";
    control.setAttribute("aria-pressed", String(current === step));
    const status = stepStatus[step.status] || (step.role === "challenge" ? "Needs both notes" : "Needs challenge");
    control.append(el("span", step.status === "done" ? "wk-done" : "", status));
    nav.append(control);
  }
  parent.append(nav);
  if (actions.includes("submit")) {
    if (!current) return result(parent, draft("submit"), save);
    parent.append(button("Return to draft", () => select("submit")));
  }
  if (!current) return;
  const {role, run} = current;
  const job = {
    first: session.first, second: session.second,
    challenge: "Compare both notes. What is the weakest assumption? How could you disprove it?",
    handoff: "Use both notes and the challenge. What should happen next, what supports it and what remains uncertain?"
  }[role];
  parent.append(caption(current.label), text(job));
  if (role === "challenge" || role === "handoff") {
    for (const input of steps.slice(0, role === "challenge" ? 2 : 3)) {
      const saved = details(input.label + " note", text(input.answer));
      saved.open = current.status !== "done";
      parent.append(saved);
    }
  }
  if (current.answer) parent.append(caption("Your saved note"), text(current.answer));
  if (run) showRequest(parent, run, agents);
  if (current.actions.includes("request")) parent.append(askAI(current, data.agents, save, agents));
  if (current.actions.includes("answer")) {
    const panel = form(fields => save("answer", {role, answer:fields.answer}));
    note(panel, draft(role), "Your private note", "answer", 1200, 4, "What did you check? What should you keep?");
    const recipients = role === "handoff" ? "You decide what goes into the result." :
      role === "challenge" ? "This note goes into the handoff brief." :
      "This note goes into the challenge and handoff briefs.";
    panel.append(hint("Saved notes are final. " + recipients + " AI requests need your permission each time."), submit("Save note"));
    parent.append(panel);
  }
}

function landing(parent, data, draft, save, leave) {
  const {actions, session} = data;
  if (session?.status === "submitted") {
    const saved = details("Read your private notes");
    readOnly(saved, session);
    parent.append(caption("Result #" + session.finding), el("h3", "", "Submitted for independent review"),
      hint("Another human checks the result. Open the task to see its current decision."), saved,
      button("Return to task", leave));
    if (actions.includes("start") || actions.includes("example")) {
      const again = details("Start again", hint("Starting a new workshop or example will replace these notes in this view. The submitted result stays on the task."));
      if (actions.includes("example")) again.append(button("Try example", () => save("example")));
      if (actions.includes("start")) brief(again, draft("start"), save);
      parent.append(again);
    }
    return;
  }
  if (!actions.length) {
    parent.append(hint("Choose an active, individual task to start a workshop."), button("Return to task", leave));
    return;
  }
  parent.append(el("h3", "", "Compare two approaches"),
    text("Try two answers, challenge their assumptions and decide what to submit for review. Work by hand or ask a sponsored AI for one role at a time."));
  if (actions.includes("example")) {
    const demo = el("div", "wk-demo wk-box");
    const info = el("div");
    info.append(el("strong", "", "Will four boxes fit in two crates?"),
      hint("Worked example · No AI or changes to the task"));
    demo.append(info, button("Try example", () => save("example")));
    parent.append(demo);
  }
  if (actions.includes("start")) brief(parent, draft("start"), save);
  else parent.append(hint("Only the assignee of a task in progress can start a real workshop. If the task is open, claim it first."),
    button("Return to task", leave));
}

function endWorkshop(parent, save) {
  const stop = details("End workshop",
    hint("You won’t be able to resume. This cancels outstanding private requests. It cannot recall copied text, sends in progress or shared replies. Records and backups remain."),
    button("Confirm closure", () => save("cancel")));
  stop.className = "wk-danger";
  parent.append(stop);
}

function requestFields(data, action, fields) {
  const body = {action, version:data.version, ...fields};
  if (action !== "start" && action !== "example") {
    body.session = data.session.id;
    body.revision = data.session.revision;
  }
  return new URLSearchParams(body);
}

let theme = document.documentElement.dataset.theme === "light" ? "light" : "dark";

function openWorkshop(trigger, taskId) {
  const title = trigger.dataset.taskTitle;
  const dialog = el("dialog", "nt-dialog wk-dialog");
  dialog.setAttribute("aria-labelledby", "wk-title");
  const head = el("div", "nt-head");
  const ident = el("div", "nt-ident");
  const heading = el("h2", "", "Workshop");
  heading.id = "wk-title";
  heading.tabIndex = -1;
  ident.append(el("small", "", "Task #" + taskId), heading);
  const appearance = button("", () => {
    theme = theme === "light" ? "dark" : "light";
    applyTheme();
  }, "quiet");
  function applyTheme() {
    dialog.dataset.theme = theme;
    appearance.textContent = theme === "light" ? "Dark mode" : "Light mode";
  }
  applyTheme();
  const exit = button("×", leave, "nt-close quiet");
  exit.setAttribute("aria-label", "Close workshop panel");
  exit.title = "Return to the task. Saved notes stay here.";
  const reload = button("Refresh", () => load(), "quiet");
  head.append(ident, appearance, reload, exit);
  const body = el("div", "nt-body wk-stack");
  const notice = el("p", "wk-notice");
  notice.setAttribute("role", "status");
  notice.tabIndex = -1;
  const panel = stack();
  const privacy = details("Who can see this?", hint("Only you can open this workshop. The host and backups may hold copies. Requests share only the previewed brief with the sponsor. A shared AI reply and your reason for using or declining it are visible to the workspace."),
    hint("Only the result you confirm enters task review. Other uses, including public stories or training, need separate permission."));
  body.append(el("p", "wk-title", title), notice, panel, privacy);
  dialog.append(head, body);
  document.body.append(dialog);

  let data, selected, busy = false, blocked = false;
  const drafts = new Map();
  const lifetime = new AbortController();
  function draft(key) {
    if (!drafts.has(key)) drafts.set(key, {});
    return drafts.get(key);
  }

  function leave() {
    if (!Array.from(drafts.values()).some(fields => Object.values(fields).some(Boolean))) {
      dialog.close();
      return;
    }
    const guard = stack();
    guard.classList.add("nt-body");
    const choices = row();
    const keep = button("Keep editing", () => {
      guard.remove();
      head.hidden = body.hidden = false;
      exit.focus();
    });
    choices.append(keep, button("Discard and return", () => dialog.close()));
    guard.append(el("h3", "", "Discard unsaved text?"),
      hint("Your saved notes will be here when you return."), choices);
    head.hidden = body.hidden = true;
    dialog.append(guard);
    keep.focus();
  }
  dialog.addEventListener("cancel", event => {
    event.preventDefault();
    if (head.hidden) dialog.lastElementChild.querySelector("button").click();
    else leave();
  });
  dialog.addEventListener("close", () => {
    lifetime.abort();
    drafts.clear();
    dialog.remove();
    if (!trigger.isConnected) document.querySelector('[data-task-workshop="' + taskId + '"]')?.focus();
    window.dispatchEvent(new CustomEvent("spark:signals"));
  }, {once:true});
  window.addEventListener("pagehide", () => dialog.close(), {signal:lifetime.signal});

  function report(message = "", error = false) {
    notice.hidden = !message;
    notice.textContent = message;
    notice.classList.toggle("nt-error", error);
    if (message) notice.focus();
    else heading.focus({preventScroll:true});
  }

  function agents(runId) {
    // Agents stays responsible for dispatch, sharing and the requester decision.
    // Its closing signal brings back this workshop with a fresh server snapshot.
    window.addEventListener("spark:signals", () => load(), {once:true, signal:lifetime.signal});
    window.dispatchEvent(new CustomEvent("spark:tools", {detail:{kind:"agents", taskId, title, runId}}));
  }

  function select(role) {
    selected = role;
    notice.hidden = true;
    render();
    panel.querySelector('[aria-pressed="true"], select[name=kind]')?.focus();
  }

  function render() {
    const {actions, session} = data;
    panel.replaceChildren();
    body.scrollTop = 0;
    if (!session || session.status === "submitted") {
      landing(panel, data, draft, load, leave);
    } else if (session.status === "stale") {
      panel.append(el("p", "wk-warning", "This task changed. Read your saved notes, then end this workshop before starting again."));
      readOnly(panel, session);
      if (actions.includes("cancel")) endWorkshop(panel, load);
    } else if (session.example) {
      example(panel, session, () => load("cancel"));
    } else {
      workbench(panel, data, selected, draft, load, select, agents);
      if (actions.includes("cancel")) endWorkshop(panel, load);
    }
    if (blocked) {
      for (const control of panel.querySelectorAll("button, input, select")) control.disabled = true;
    }
  }

  async function load(action, fields = {}) {
    if (busy || (blocked && action)) return;
    busy = reload.disabled = panel.inert = true;
    panel.setAttribute("aria-busy", "true");
    const csrf = document.querySelector(".nav-end [name=csrfmiddlewaretoken]")?.value;
    const timeout = new AbortController();
    const timer = setTimeout(() => timeout.abort(), 20000);
    report(action ? "Saving…" : "Loading…");
    try {
      if (!csrf) throw Error();
      const response = await fetch("/tasks/" + taskId + "/workshop/", {
        method:action ? "POST" : "GET",
        body:action ? requestFields(data, action, fields) : undefined,
        headers:{"X-CSRFToken":csrf, Accept:"application/json"},
        signal:timeout.signal, credentials:"same-origin", mode:"same-origin", cache:"no-store", redirect:"error"
      });
      const fresh = await response.json();
      if (!dialog.open) return;
      if (!response.ok) {
        blocked = response.status !== 400;
        if (blocked && data) render();
        report((fresh.error || "Could not complete the action.") +
          (blocked ? " Copy any unsaved text you want to keep, then refresh." : ""), true);
        return;
      }
      blocked = false;
      const previous = data;
      data = fresh;
      if (previous?.session?.id !== data.session?.id) {
        selected = undefined;
        for (const key of drafts.keys()) if (key !== "start") drafts.delete(key);
      }
      if (action === "start") drafts.delete("start");
      if (action === "submit") drafts.clear();
      if (action === "answer") {
        drafts.delete(fields.role);
        selected = undefined;
      }
      if (action === "request") selected = fields.role;
      render();
      report({
        start:"Workshop saved. Start with either worker.",
        request:"Request saved. The sponsor must approve it in Agents.",
        answer:"Note saved privately.",
        cancel:previous?.session?.example ? "Example closed." : "Workshop closed."
      }[action] || (previous && !action ? "Workshop refreshed." : ""));
      if (action === "submit") window.dispatchEvent(new CustomEvent("spark:refresh"));
      if (action === "request" || action === "cancel") window.dispatchEvent(new CustomEvent("spark:signals"));
    } catch {
      if (!dialog.open) return;
      blocked = true;
      if (data) render();
      report("Spark could not confirm the latest state. Refresh before trying again. If your session ended, sign in again.", true);
    } finally {
      clearTimeout(timer);
      busy = reload.disabled = panel.inert = false;
      panel.removeAttribute("aria-busy");
    }
  }

  dialog.showModal();
  load();
}

document.addEventListener("click", event => {
  const trigger = event.target.closest("[data-task-workshop]");
  if (!trigger || document.querySelector(".wk-dialog[open]")) return;
  const taskId = Number(trigger.dataset.taskWorkshop);
  if (Number.isSafeInteger(taskId) && taskId > 0) openWorkshop(trigger, taskId);
});
