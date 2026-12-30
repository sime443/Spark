// Colab is one conversation. Linking a post to a task also puts it in that task's discussion.
function node(tag, name, text) {
  const part = document.createElement(tag);
  if (name) part.className = name;
  if (text !== undefined) part.textContent = text;
  return part;
}
function control(text, name, action) {
  const part = node("button", "quiet " + name, text);
  part.type = "button";
  part.addEventListener("click", action);
  return part;
}

function ticket() {
  if (crypto.randomUUID) return crypto.randomUUID();
  // randomUUID is unavailable on some private HTTP networks.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  return Array.from(bytes, (b,i) => ([4,6,8,10].includes(i) ? "-" : "") + b.toString(16).padStart(2, "0")).join("");
}

export function showRoom(host, options) {
  const {tasks = [], member, signal, request, refresh, openTask, makeTask, messageId} = options;
  const url = "/colab/";
  const stamp = new Intl.DateTimeFormat(undefined, {day:"numeric", month:"short", hour:"numeric", minute:"2-digit"});
  const active = () => !signal.aborted && host.isConnected;
  const rows = new Map();
  let first = 0, last = 0, cursor = 0, through = 0;
  let loaded = false, polling = false, pollAgain = false, reading = false, sending = false;
  let nextPoll, readTimer, reply, retry;

  const bar = node("div", "room-bar");
  const live = node("span", "room-state", "Connecting");
  live.setAttribute("role", "status");
  bar.append(node("span", "", "Visible to everyone in this workspace. No automatic AI sharing."), live);
  const panel = node("div", "room-panel");
  const feed = node("div", "room-feed");
  feed.tabIndex = 0;
  feed.setAttribute("role", "region");
  feed.setAttribute("aria-label", "Team conversation");
  const older = control("Earlier messages ↑", "room-older", history);
  older.hidden = true;
  const stream = node("div", "room-stream");
  stream.setAttribute("role", "log");
  stream.setAttribute("aria-label", "Colab messages");
  stream.setAttribute("aria-live", "off");
  const empty = node("div", "room-empty");
  empty.append(node("span", "room-star"), node("h3", "", "What’s on your mind?"),
    node("p", "", "Share an idea with the team. You can turn any message into a task later."));
  empty.hidden = true;
  const jump = control("New messages ↓", "room-jump", () => {
    bottom();
    feed.focus({preventScroll:true});
  });
  jump.hidden = true;
  feed.append(older, stream, empty);
  panel.append(feed, jump);

  const warning = node("div", "room-warning");
  warning.setAttribute("role", "status");
  warning.hidden = true;
  const warningText = node("span");
  warning.append(warningText, control("Reconnect", "room-retry", poll));
  const form = node("form", "room-form");
  const quote = node("div", "room-reply");
  const context = node("div");
  const cancel = control("Cancel", "room-cancel", () => startReply(null));
  quote.append(context, cancel);
  quote.hidden = true;
  const input = node("textarea", "room-input");
  input.rows = 2;
  input.placeholder = "Message the team…";
  input.setAttribute("aria-label", "Message");
  const controls = node("div", "room-controls");
  const destination = node("select", "room-destination");
  destination.setAttribute("aria-label", "Post to the team or link to a task discussion");
  function choice(value, name) {
    const option = node("option", "", name);
    option.value = value;
    destination.append(option);
  }
  choice("", "Team chat");
  for (const task of tasks) {
    if (!task.archived && task.state !== "group") choice(task.id, "#" + task.id + " · " + task.title);
  }
  const shortcuts = node("span", "room-keys", "Shift + Enter for a new line");
  const count = node("span", "room-count");
  count.id = "room-length";
  input.setAttribute("aria-describedby", count.id);
  const send = node("button", "room-send", "Send");
  send.type = "submit";
  const issue = node("p", "room-issue");
  issue.setAttribute("role", "alert");
  issue.hidden = true;
  controls.append(destination, shortcuts, count, send);
  form.append(quote, input, controls, issue);
  host.classList.add("room-host");
  host.replaceChildren(bar, panel, warning, form);

  function bottom() {
    feed.scrollTop = feed.scrollHeight;
    jump.hidden = true;
    checkRead();
  }
  function atBottom() {
    return feed.scrollHeight - feed.scrollTop - feed.clientHeight <= 8;
  }
  function checkRead() {
    clearTimeout(readTimer);
    if (!active() || !atBottom()) return;
    jump.hidden = true;
    if (last > through && last === cursor && !document.hidden && !reading) {
      readTimer = setTimeout(markRead, 500);
    }
  }
  async function markRead() {
    if (!active() || document.hidden || !document.hasFocus() || !atBottom() || last !== cursor) return;
    const rect = rows.get(last).getBoundingClientRect();
    const frame = feed.getBoundingClientRect();
    if (rect.bottom <= frame.top || rect.top >= frame.bottom || rect.top >= window.innerHeight) return;
    reading = true;
    try {
      const result = await request(url, {action:"read", through:last});
      through = Math.max(through, result.through);
    } catch {
      // The next successful poll rechecks visibility before advancing the read position.
    } finally { reading = false; }
  }

  function measure() {
    const length = Array.from(input.value.trim()).length;
    count.textContent = length + " / 300";
    count.classList.toggle("room-over", length > 300);
    input.setAttribute("aria-invalid", String(length > 300));
    send.disabled = !loaded || sending || !length || length > 300;
    input.readOnly = sending;
    cancel.disabled = destination.disabled = sending;
    send.textContent = sending ? "Sending…" : "Send";
  }
  function startReply(message) {
    if (sending) return;
    const follow = atBottom();
    reply = message;
    quote.hidden = !reply;
    destination.hidden = !!reply || destination.options.length < 2;
    issue.hidden = true;
    if (reply) {
      const scope = reply.task ? " · #" + reply.task : " · Team chat";
      context.replaceChildren(node("strong", "", "Replying to " + reply.author + scope), node("p", "", reply.body));
    }
    input.placeholder = reply ? "Write a reply…" : "Message the team…";
    if (follow) bottom();
    input.focus();
  }
  function leave(action) {
    if (!sending && (!input.value.trim() || window.confirm("Leave Colab and discard your unsent message?"))) action();
  }
  function messageRow(message) {
    const {id, task, title, author, body, at, parent} = message;
    const own = author === member;
    const row = node("article", "room-message" + (own ? " room-own" : ""));
    row.dataset.messageId = id;
    const badge = node("span", "room-badge", Array.from(author)[0]?.toUpperCase());
    badge.setAttribute("aria-hidden", "true");
    const text = node("div", "room-text");
    const meta = node("div", "room-meta");
    const date = new Date(at);
    const time = node("time", "", stamp.format(date));
    time.dateTime = at;
    time.title = date.toLocaleString();
    meta.append(node("strong", "", own ? author + " (you)" : author), time);
    if (task) {
      const ref = control("#" + task + " · " + title, "room-task", () => leave(() => openTask(task)));
      ref.title = "Open task #" + task + " · " + title;
      meta.append(ref);
    }
    text.append(meta);
    if (parent) {
      const citation = node("blockquote", "room-citation");
      citation.append(node("strong", "", parent.author), node("span", "", parent.body));
      text.append(citation);
    }
    const content = node("p", "room-copy", body);
    content.dir = "auto";
    const actions = node("div", "room-actions");
    actions.append(control("Reply", "room-answer", () => {
      if (messageId) showRoom(host, {...options, messageId:null, initialReply:message});
      else startReply(message);
    }), control("Create task", "room-make", () => leave(() => makeTask({id, author, body}))));
    text.append(content, actions);
    row.append(badge, text);
    return row;
  }

  // An isolated source view must not mark the rest of the conversation as read.
  if (messageId) {
    const source = node("div", "room-source", "Opening the original message…");
    const all = control("All messages", "room-all", () => showRoom(host, {...options, messageId:null}));
    bar.replaceChildren(node("strong", "", "Original message"), all);
    host.replaceChildren(bar, source);
    request(url + "?message=" + encodeURIComponent(messageId)).then(page => {
      if (!active() || !source.isConnected) return;
      const found = page.messages.find(m => String(m.id) === String(messageId));
      if (found) source.replaceChildren(messageRow(found));
      else source.textContent = "The original message is no longer available.";
    }).catch(error => { source.textContent = error.message || "Could not open the original message."; });
    return;
  }

  // A send may finish before a poll that includes someone else's earlier post.
  // Only GET responses advance the poll cursor, so that earlier post still arrives.
  function insert(messages) {
    let added = 0;
    for (const message of messages) {
      const {id} = message;
      if (rows.has(id)) continue;
      const row = messageRow(message);
      if (id > last) stream.append(row);
      else {
        const before = id < first ? rows.get(first) : Array.from(stream.children).find(e => Number(e.dataset.messageId) > id);
        stream.insertBefore(row, before);
      }
      rows.set(id, row);
      first = first ? Math.min(first, id) : id;
      last = Math.max(last, id);
      ++added;
    }
    empty.hidden = !!rows.size;
    return added;
  }
  function receive(messages) {
    const follow = atBottom();
    const added = insert(messages);
    if (follow) bottom();
    else if (added) jump.hidden = false;
  }
  async function history() {
    if (!first || older.disabled) return;
    older.disabled = true;
    older.textContent = "Loading…";
    try {
      const page = await request(url + "?before=" + first);
      if (!active()) return;
      const height = feed.scrollHeight;
      insert(page.messages);
      older.hidden = !page.more;
      older.textContent = "Earlier messages ↑";
      feed.scrollTop += feed.scrollHeight - height;
      if (older.hidden) feed.focus({preventScroll:true});
    } catch (error) {
      older.textContent = "Retry earlier messages ↑";
      older.title = error.message;
    } finally { older.disabled = false; }
  }
  function later(delay) {
    clearTimeout(nextPoll);
    if (active() && !document.hidden) nextPoll = setTimeout(poll, delay);
  }
  async function poll() {
    if (!active() || document.hidden) return;
    if (polling) { pollAgain = true; return; }
    polling = true;
    let delay = 3500;
    try {
      const page = await request(cursor ? url + "?after=" + cursor : url);
      if (!active()) return;
      const initial = !cursor;
      if (initial) older.hidden = !page.more;
      through = Math.max(through, page.through);
      if (page.messages.length) cursor = page.messages[page.messages.length - 1].id;
      warning.hidden = true;
      if (live.textContent !== "Live") live.textContent = "Live";
      live.classList.add("room-live");
      receive(page.messages);
      if (initial) bottom();
      else if (page.more) delay = 150;
      loaded = true;
      stream.setAttribute("aria-live", "polite");
      measure();
    } catch (error) {
      if (!active()) return;
      warningText.textContent = error.message || "Colab is offline.";
      warning.hidden = false;
      live.textContent = "Paused";
      live.classList.remove("room-live");
      delay = 10000;
    } finally {
      polling = false;
      later(pollAgain ? 0 : delay);
      pollAgain = false;
    }
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    measure();
    if (send.disabled || !active()) return;
    const data = {action:"send", message:input.value.trim()};
    if (reply) data.replyTo = reply.id;
    else if (destination.value) data.task = destination.value;
    const key = JSON.stringify(data);
    if (retry?.key !== key) retry = {key, ticket:ticket()};
    sending = true;
    issue.hidden = true;
    measure();
    try {
      const result = await request(url, {...data, ticket:retry.ticket});
      if (!active()) return;
      receive([result.message]);
      input.value = "";
      retry = null;
      sending = false;
      startReply(null);
      refresh();
      poll();
    } catch (error) {
      if (!active()) return;
      issue.textContent = error.message || "Could not confirm delivery. Try sending again.";
      issue.hidden = false;
    } finally {
      sending = false;
      measure();
    }
  });
  input.addEventListener("input", () => { issue.hidden = true; measure(); });
  input.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && !matchMedia("(pointer:coarse)").matches) {
      event.preventDefault();
      if (!event.repeat) form.requestSubmit();
    }
  });
  feed.addEventListener("scroll", checkRead, {passive:true});
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) clearTimeout(nextPoll);
    else poll();
  }, {signal});
  window.addEventListener("focus", checkRead, {signal});
  signal.addEventListener("abort", () => {
    clearTimeout(nextPoll);
    clearTimeout(readTimer);
  }, {once:true});
  destination.hidden = destination.options.length < 2;
  if (options.initialReply) startReply(options.initialReply);
  measure();
  poll();
}
