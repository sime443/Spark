import {showAgents} from "./spark-agents.js";

const el = (tag, cls, text) => {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text !== undefined) item.textContent = text;
  return item;
};
const button = (label, action, cls = "quiet") => {
  const b = el("button", cls, label);
  b.type = "button";
  b.addEventListener("click", action);
  return b;
};
const line = () => el("div", "nt-line");
const hint = text => el("p", "nt-hint", text);
const when = stamp => stamp ? new Date(stamp).toLocaleString(undefined,
  {month:"short", day:"numeric", year:"numeric", hour:"numeric", minute:"2-digit"}) : "";
const refresh = () => window.dispatchEvent(new CustomEvent("spark:refresh"));

async function request(path, fields) {
  const csrf = document.querySelector(".nav-end [name=csrfmiddlewaretoken]")?.value;
  if (!csrf) throw Error("Sign in again before continuing.");
  const res = await fetch(path, {
    method: fields ? "POST" : "GET",
    credentials: "same-origin", mode: "same-origin", cache: "no-store",
    headers: {"X-CSRFToken": csrf, Accept: "application/json"},
    body: fields ? new URLSearchParams(fields) : undefined
  });
  if (res.redirected) throw Error("Your session ended. Sign in again.");
  let data;
  try { data = await res.json(); }
  catch { throw Error("Spark could not confirm the result. Refresh before trying again."); }
  if (!res.ok) throw Error(data.error || "Cannot complete that action.");
  return data;
}

let active = null;

function openTools({kind, taskId = null, title = "", tasks = [], runId, noteId, makeTask, member, messageId}) {
  if (!["agents", "memory", "room"].includes(kind)) return;
  const lifecycle = new AbortController();
  if (active) active.close();
  const dialog = el("dialog", "nt-dialog");
  active = dialog;
  dialog.setAttribute("aria-labelledby", "nt-title");
  const head = el("div", "nt-head");
  const info = el("div", "nt-ident");
  const label = el("h2", "", kind === "agents" ? "AI contributors" : kind === "room" ? "Colab" : "Memory");
  label.id = "nt-title";
  info.append(el("small", "", taskId ? "Task #" + taskId : "Workspace"), label);
  const close = () => dialog.close();
  const exit = button("×", close, "nt-close quiet");
  exit.setAttribute("aria-label", "Close");
  head.append(info, exit);
  const host = el("div", "nt-body");
  dialog.append(head, host);
  document.body.append(dialog);
  dialog.addEventListener("close", () => {
    lifecycle.abort();
    window.dispatchEvent(new CustomEvent("spark:signals"));
    host.replaceChildren();
    dialog.remove();
    if (active === dialog) active = null;
  }, {once:true});
  dialog.showModal();
  const openTask = id => {
    close();
    window.dispatchEvent(new CustomEvent("spark:open", {detail:{taskId:id}}));
  };
  const showTaskAgents = (id, name, run) => openTools({kind:"agents", taskId:id, title:name, tasks, runId:run});
  if (kind === "room") {
    dialog.classList.add("nt-room");
    import("./spark-room.js").then(({showRoom}) => {
      if (!lifecycle.signal.aborted) showRoom(host, {
        tasks, request, refresh, close, openTask, member, messageId, signal:lifecycle.signal,
        makeTask: row => {close(); makeTask(row);}
      });
    }).catch(() => {host.textContent = "Could not load Colab. Refresh to try again.";});
  } else if (kind === "agents") {
    showAgents(host, {taskId, tasks, title, runId, openTask, showTaskAgents, request, refresh, close});
  } else {
    const showMessage = messageId => openTools({kind:"room", tasks, makeTask, member, messageId});
    showNotebook(host, {taskId, title, tasks, noteId, openTask, showTaskAgents, showMessage});
  }
}

window.addEventListener("spark:tools", e => openTools(e.detail || {}));
window.addEventListener("pagehide", () => active?.close());

function showNotebook(host, {taskId, title, noteId, openTask, showTaskAgents, showMessage}) {
  const notebook = "/notebook/";
  const nav = el("div", "nt-nav");
  const status = hint("");
  status.setAttribute("role", "status");
  status.tabIndex = -1;
  status.hidden = true;
  const panel = el("div", "nt-panel");
  const views = [["notes", "Notebook"], ["recall", "Graph + Chimera"]];
  const tabs = {};
  let sequence = 0, pending = false;
  let filter = "", query = "", offset = 0, recallQuery = "", privateOpt = false;
  let allTasks = false;
  let draft = "";
  for (const [view, text] of views) {
    tabs[view] = button(text, () => view === "notes" ? notes() : recall());
    nav.append(tabs[view]);
  }
  host.append(nav, status, panel);

  function announce(message = "", error = false) {
    status.hidden = !message;
    status.classList.toggle("nt-error", error);
    status.textContent = message;
    if (error) status.focus();
  }
  function show(view) {
    ++sequence;
    panel.replaceChildren();
    host.scrollTop = 0;
    for (const [value, tab] of Object.entries(tabs)) tab.setAttribute("aria-pressed", String(value === view));
    announce();
  }
  function submit(text) {
    const b = el("button", "nt-action", text);
    b.type = "submit";
    return b;
  }
  function searchBox(label, value, limit) {
    const input = el("input");
    input.type = "search";
    input.placeholder = label;
    input.setAttribute("aria-label", label);
    input.value = value;
    input.maxLength = limit;
    input.autocomplete = "off";
    return input;
  }
  function taskLink(id, name) {
    return button("#" + id + " · " + name, () => openTask(id), "nt-link quiet");
  }
  async function save(payload, message) {
    if (pending) return;
    pending = true;
    nav.inert = panel.inert = true;
    announce("Saving…");
    try {
      const result = await request(notebook, payload);
      if (payload.action === "create" && !payload.replyTo) draft = "";
      refresh();
      if (!host.isConnected) return;
      offset = 0;
      filter = "";
      query = "";
      await notes({message, highlight:result.note?.id});
    } catch (e) {
      announce(e.message, true);
    } finally {
      nav.inert = panel.inert = false;
      pending = false;
    }
  }

  function composer(entry = null, reply = false) {
    const form = el("form", "nt-compose");
    const text = el("textarea");
    const label = reply ? "Draft a reply" : entry ? "Edit your private note" : "Write a private note";
    text.setAttribute("aria-label", label);
    text.placeholder = reply ? label + "…" : "What would you like to remember?";
    text.value = entry ? (reply ? "" : entry.body) : draft;
    text.maxLength = 4000;
    text.rows = entry ? 5 : 3;
    text.required = true;
    const foot = line();
    const length = el("small", "", text.value.length + " / 4000");
    text.addEventListener("input", () => {
      if (!entry) draft = text.value;
      length.textContent = text.value.length + " / 4000";
    });
    foot.append(length);
    if (entry) foot.append(button("Cancel", () => notes()));
    foot.append(submit("Save privately"));
    form.append(text, foot);
    form.addEventListener("submit", e => {
      e.preventDefault();
      if (!text.value.trim()) return text.focus();
      const fields = {body:text.value, action:"create"};
      if (reply) fields.replyTo = entry.id;
      else if (entry) Object.assign(fields, {action:"edit", id:entry.id, version:entry.version});
      else if (taskId && !allTasks) fields.task = taskId;
      save(fields, "Saved privately. Only you can see it in Spark.");
    });
    return form;
  }

  function confirmChange(item, entry, action) {
    const [explain, confirm, done] = {
      share:["Everyone in this workspace will be able to read and search this note. Sharing does not send it to an AI.",
             "Share with team", "Shared with this workspace."],
      withdraw:["Remove this entry from shared search and keep a private copy? Replies will remain. Earlier readers may have saved copies.",
                "Withdraw note", "Removed from shared search. You kept a private copy."],
      delete:["Permanently delete this private note?", "Delete note", "Note deleted."]
    }[action];
    const box = el("div", "nt-confirm");
    const controls = line();
    const cancel = button("Cancel", () => box.replaceWith(actions(item, entry)));
    controls.append(cancel, button(confirm,
      () => save({action, id:entry.id, version:entry.version, ...(action === "share" ? {consent:"yes"} : {})}, done),
      action === "share" ? "nt-action" : "nt-danger secondary"));
    box.append(hint(explain), controls);
    item.querySelector(".nt-controls").replaceWith(box);
    cancel.focus();
  }

  function actions(item, entry) {
    const row = line();
    row.classList.add("nt-controls");
    function edit(reply) {
      const field = composer(entry, reply);
      row.replaceWith(field);
      field.querySelector("textarea").focus();
    }
    if (entry.shared) {
      if (!entry.archived) row.append(button("Reply", () => edit(true), "secondary"));
      row.append(button("Replies", () => notes({replyTo:entry.id})));
      if (entry.mine) row.append(button("Withdraw", () => confirmChange(item, entry, "withdraw")));
    } else {
      row.append(button("Edit", () => edit(false)), button("Delete", () => confirmChange(item, entry, "delete")));
      if (!entry.archived) row.append(button("Share…", () => confirmChange(item, entry, "share"), "secondary"));
    }
    return row;
  }

  function card(entry, highlight) {
    const item = el("article", "nt-card");
    item.classList.toggle("nt-highlight", entry.id === highlight);
    const top = line();
    top.append(el("small", entry.shared ? "nt-shared" : "nt-private", entry.shared ? "Shared" : "Private"),
      el("strong", "", entry.author), el("time", "", when(entry.updated)));
    item.append(top);
    if (entry.task && (!taskId || allTasks || entry.task !== taskId)) {
      item.append(entry.archived ? hint("Archived · " + entry.title) : taskLink(entry.task, entry.title));
    }
    if (entry.replyTo) item.append(button("↳ Reply to note " + entry.replyTo,
      () => notes({note:entry.replyTo}), "nt-link quiet"));
    item.append(el("p", "nt-copy", entry.body), actions(item, entry));
    return item;
  }

  async function notes({message, highlight, note, replyTo, pageOffset = 0} = {}) {
    show("notes");
    const id = sequence;
    const context = line();
    const single = note || replyTo;
    offset = pageOffset;
    if (single) {
      context.append(button("‹ All notes", () => notes(), "secondary"),
        el("strong", "", (note ? "Note " : "Replies to note ") + single));
    } else if (taskId) {
      context.append(el("strong", "", allTasks ? "All workspace notes" : title),
        button(allTasks ? "Only this task" : "All notes", () => {
          allTasks = !allTasks; offset = 0; notes();
        }, "nt-link quiet"));
    }
    if (context.childElementCount) panel.append(context);
    const payload = {action:"list"};
    if (single) {
      Object.assign(payload, note ? {note} : {replyTo, offset});
    } else {
      if (taskId && !allTasks) payload.task = taskId;
      Object.assign(payload, {filter, query, offset});
      panel.append(composer());
      const tools = el("form", "nt-search");
      const input = searchBox("Find a note", query, 200);
      const select = el("select");
      select.setAttribute("aria-label", "Note visibility");
      for (const [label, value] of [["All", ""], ["Private", "personal"], ["Shared", "shared"]]) {
        select.append(new Option(label, value, false, value === filter));
      }
      const search = () => { filter = select.value; query = input.value; offset = 0; notes(); };
      tools.append(input, select, submit("Find"));
      tools.addEventListener("submit", e => { e.preventDefault(); search(); });
      select.addEventListener("change", search);
      panel.append(tools);
    }
    const list = el("div", "nt-list");
    panel.append(list);
    list.append(hint("Loading notes…"));
    try {
      const result = await request(notebook, payload);
      if (id !== sequence) return;
      announce(message);
      list.replaceChildren(...result.notes.map(e => card(e, highlight)));
      if (!result.notes.length) {
        const empty = el("div", "nt-empty");
        const summary = single ? (note ? "This note is unavailable." : "No shared replies yet.") :
          query || filter ? "No matching notes." : "Your notebook starts here.";
        empty.append(el("strong", "", summary));
        if (!single && !query && !filter) empty.append(hint("Save a thought, a failed attempt or a question. It stays private until you choose to share it."));
        if (!single && (query || filter)) empty.append(button("Reset search", () => {query = filter = ""; offset = 0; notes();}));
        list.append(empty);
      }
      const page = line();
      if (offset > 0) page.append(button("Newer", () => notes({note, replyTo, pageOffset:Math.max(0, offset - 30)})));
      if (result.more) page.append(button("Older", () => notes({note, replyTo, pageOffset:offset + 30})));
      if (page.childElementCount) list.append(page);
    } catch (e) {
      list.replaceChildren(button("Try again", () => notes({note, replyTo, pageOffset}), "secondary"));
      announce(e.message, true);
    }
  }

  function source(entry) {
    const item = el("article", "nt-card");
    const top = line();
    const ref = entry.kind === "comment" ? "message" : entry.kind;
    top.append(el("small", entry.private ? "nt-private" : "nt-shared", entry.label + " · " + ref + " " + entry.id));
    if (entry.author) top.append(el("strong", "", entry.author));
    if (entry.at) top.append(el("time", "", when(entry.at)));
    const links = line();
    if (entry.kind === "note") links.append(button("Read note", () => notes({note:entry.id}), "secondary"));
    if (entry.kind === "comment") links.append(button("Original message", () => showMessage(entry.id), "secondary"));
    if (entry.kind === "proposal") links.append(button("View proposal",
      () => showTaskAgents(entry.task, entry.title, entry.id), "secondary"));
    if (entry.task) links.append(taskLink(entry.task, entry.title));
    item.append(top, el("p", "nt-copy", entry.body), hint(entry.why), links);
    return item;
  }

  function recall() {
    show("recall");
    const tools = el("form", "nt-panel");
    const row = el("div", "nt-search nt-query");
    const input = searchBox("A word, a question or a task number", recallQuery, 300);
    input.required = true;
    const go = submit("Search");
    row.append(input, go);
    const opt = el("label", "nt-option");
    const checkbox = el("input");
    checkbox.type = "checkbox";
    checkbox.checked = privateOpt;
    opt.append(checkbox, document.createTextNode("Include my private notes in this search"));
    tools.append(row, opt);
    if (taskId) tools.append(button("Try this task · " + title, () => {
      input.value = title;
      tools.requestSubmit();
    }, "nt-link quiet"));
    const results = el("div", "nt-list");
    panel.append(hint("Graph finds sources. Chimera looks for another angle. Both search here without sending your words to an AI."), tools, results);
    input.focus();
    tools.addEventListener("submit", async e => {
      e.preventDefault();
      recallQuery = input.value.trim();
      if (!recallQuery) return input.focus();
      const seq = ++sequence;
      privateOpt = checkbox.checked;
      tools.inert = true;
      results.replaceChildren();
      announce("Looking through this workspace…");
      try {
        const data = await request(notebook + "recall/", {query:recallQuery, includePrivate:privateOpt ? "yes" : "no"});
        if (sequence !== seq) return;
        announce(data.searched + (data.searched === 1 ? " source searched" : " sources searched") +
          " · " + data.replies + (data.replies === 1 ? " linked reply" : " linked replies"));
        if (data.fallback?.length) results.append(hint("A local ranker failed. Using built-in ranking for " +
          data.fallback.map(name => name === "graph" ? "Graph" : "Chimera").join(" and ") + "."));
        if (data.clipped.length) results.append(hint("For " + data.clipped.join(", ") +
          ", search covers the latest " + data.window + " per category. To find older items, enter up to five references such as #2, message 7 or note 3."));
        if (!data.graph.length) {
          results.append(hint("Nothing matched. Try a word from a task, a note or a result."));
          return;
        }
        results.append(el("h3", "", "Graph · Sources"), ...data.graph.map(source));
        if (data.chimera.length) results.append(el("h3", "nt-alternate", "Chimera · Other angles"), ...data.chimera.map(source));
        else results.append(hint("Chimera found no other relevant source."));
      } catch (error) {
        if (seq === sequence) announce(error.message, true);
      } finally {
        tools.inert = false;
      }
    });
  }
  notes({note:noteId});
}
