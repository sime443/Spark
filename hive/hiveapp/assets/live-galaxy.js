import {activityLine, galaxyIndex, stages, starHome, dustHome, galaxySeed, satellites, resultByline} from './progress-model.js';
import {createIdeaPanel, ideaSelectionKey} from './live-return.js';
import {createSky} from './live-sky.js';

const isRevision = n => Number.isSafeInteger(n) && n >= 0;
const taskHref = id => '/?focus=' + encodeURIComponent(id) + '&view=task';

// Check a lightweight revision first. Never apply a response after a pause,
// sign-out or account switch, even if a pending request completes late.
export function liveChanges({revision, goal, member, viewerKey, apply, status, interval = 3500}) {
  let timer, pending, failures = 0, stopped = false;
  const delay = Math.max(100, interval);

  function schedule(ms) {
    clearTimeout(timer);
    if (!stopped && !document.hidden) timer = setTimeout(tick, ms);
  }
  function stop() {
    stopped = true;
    clearTimeout(timer);
    pending?.abort();
    pending = null;
    document.removeEventListener('visibilitychange', resume);
    window.removeEventListener('online', resume);
  }
  function expire() {
    stop();
    status('signin');
  }
  async function get(url, request) {
    const response = await fetch(url, {
      mode:'same-origin', credentials:'same-origin', redirect:'manual', cache:'no-store', signal:request.signal
    });
    if (pending !== request || document.hidden) return;
    if ([401,403].includes(response.status) || response.redirected || response.type === 'opaqueredirect') {
      return expire();
    }
    if (!response.ok) throw Error('Request failed');
    const data = await response.json();
    if (pending !== request || document.hidden) return;
    if (!member || !viewerKey || data?.member !== member || data?.viewerKey !== viewerKey) return expire();
    if (!isRevision(data.revision)) throw Error('Invalid revision');
    return data;
  }
  async function tick() {
    if (stopped || pending || document.hidden) return;
    const request = pending = new AbortController();
    const timeout = setTimeout(() => request.abort(), 12000);
    let next = delay;
    try {
      const update = await get('/updates/', request);
      if (!update || pending !== request) return;
      if (update.revision < revision) return expire();
      if (update.revision > revision) {
        status('refresh');
        const snapshot = await get('/progress/data/?goal=' + encodeURIComponent(goal), request);
        if (!snapshot || pending !== request) return;
        if (snapshot.goal !== goal) return expire();
        if (snapshot.revision < update.revision || !Array.isArray(snapshot.tasks) ||
            !Array.isArray(snapshot.history) || !Array.isArray(snapshot.findings) ||
            (snapshot.past != null && !Array.isArray(snapshot.past))) throw Error('Incomplete snapshot');
        apply(snapshot);
        revision = snapshot.revision;
      }
      failures = 0;
      status('live');
    } catch {
      if (pending !== request || document.hidden) return;
      next = Math.min(60000, delay * 2 ** Math.min(++failures,10));
      status('retry');
    } finally {
      clearTimeout(timeout);
      if (pending === request) {
        pending = null;
        schedule(next);
      }
    }
  }
  function resume() {
    clearTimeout(timer);
    if (document.hidden) {
      pending?.abort();
      pending = null;
      status('paused');
    } else if (!pending) schedule(0);
  }
  window.addEventListener('online', resume);
  document.addEventListener('visibilitychange', resume);
  resume();
  return stop;
}

function el(tag, cls, text) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text != null) item.textContent = text;
  return item;
}

function button(cls, text, click) {
  const item = el('button', cls, text);
  item.type = 'button';
  item.onclick = click;
  return item;
}

function short(value, length = 36) {
  const letters = Array.from(value);
  return letters.length > length ? letters.slice(0, length-1).join('').trimEnd() + '…' : value;
}

function brand(name) {
  let value = 7;
  for (const c of String(name)) value = (value*31 + c.codePointAt(0)) >>> 0;
  const colors = ['#9ec3ff','#e1b5ff','#83e7d9','#ffc487','#ffa1b4','#a9e897','#f5d490','#94d5ff','#fab4df','#cecbff','#78efbc'];
  return colors[((value ^ (value >>> 7)) >>> 0) % colors.length];
}

function when(at) {
  const date = new Date(at), age = Date.now() - date;
  if (!Number.isFinite(age)) return '';
  if (age >= 0 && age < 55000) return 'just now';
  if (age >= 0 && age < 3600000) return Math.max(1, Math.floor(age/60000)) + 'm ago';
  const options = date.toDateString() === new Date().toDateString() ? {} : {month:'short', day:'numeric'};
  return date.toLocaleString(undefined, {...options, hour:'2-digit', minute:'2-digit'});
}

function clock(at) {
  const item = el('time', '', when(at));
  item.dateTime = at;
  item.title = new Date(at).toLocaleString();
  return item;
}

function frame() {
  const root = el('div');
  root.id = 'live-galaxy';
  root.setAttribute('role','region');
  root.setAttribute('aria-label','Live Galaxy');
  // All workspace values are inserted as text nodes after this static frame.
  root.innerHTML = `
    <div class="lg-bar">
      <a class="lg-brand" href="/" aria-label="Spark workspace" title="Return to the workspace">
        <svg width="32" height="32" viewBox="0 0 36 36" aria-hidden="true">
          <g fill="none" stroke="currentColor"><ellipse cx="18" cy="18" rx="17" ry="7" transform="rotate(-39 18 18)"/><circle cx="18" cy="18" r="13" opacity=".36"/></g>
          <path fill="currentColor" d="M18 7Q19.5 16.5 28 18Q19.5 19.5 18 29Q16.5 19.5 8 18Q16.5 16.5 18 7"/>
          <circle cx="30" cy="8" r="2" fill="currentColor"/>
        </svg><span>Spark</span>
      </a>
      <h1>Galaxy</h1>
      <span class="lg-state" role="status">Connecting</span>
      <nav class="lg-links" aria-label="Workspace navigation"><a href="/">Workspace</a><a href="/?view=board">Board</a></nav>
    </div>
    <div class="lg-stage">
      <canvas tabindex="0" aria-label="Interactive Galaxy. Each ring shows the task stages in one group. Use arrows to orbit, plus or minus to zoom and Home to reset. All groups are also in Find work."></canvas>
      <div class="lg-counts"></div>
      <div class="lg-float" hidden></div>
      <div class="lg-footer">
        <div class="lg-key" title="Each ring shows the share of tasks in each stage"><span>In progress</span><span>Review</span><span>Accepted</span><span>Open</span></div>
        <div class="lg-camera">
          <button type="button" data-zoom="out" aria-label="Zoom out">−</button>
          <button type="button" data-zoom="fit" title="Reset view" aria-label="Reset view">1×</button>
          <button type="button" data-zoom="in" aria-label="Zoom in">+</button>
          <button type="button" data-zoom="focus" aria-label="Zoom to selected work" title="Zoom to selected work">
            <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M2 7V2H7M13 2H18V7M18 13V18H13M7 18H2V13"/><circle cx="10" cy="10" r="3"/></svg>
          </button>
        </div>
      </div>
    </div>
    <aside aria-label="Galaxy activity">
      <div class="lg-tools">
        <button class="lg-follow" aria-pressed="true" type="button">Following latest</button>
        <button class="lg-find" aria-expanded="false" aria-controls="lg-directory" type="button">
          <svg width="15" height="15" viewBox="0 0 18 18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="7" cy="7" r="5.25"/><path d="m11 11 5 5"/></svg><span>Find work</span>
        </button>
      </div>
      <button type="button" class="lg-return" aria-controls="lg-idea-view"></button>
      <div id="lg-idea-view" class="lg-return-view" hidden></div>
      <div class="lg-info"></div>
      <div class="lg-tabs" role="group" aria-label="What to show">
        <button type="button" data-stream="here" aria-pressed="true">Activity</button>
        <button type="button" data-stream="results" aria-pressed="false">Results</button>
        <button type="button" data-stream="all" aria-pressed="false" title="Latest activity from each group">Across Spark</button>
      </div>
      <div class="lg-flow" role="region" tabindex="0" aria-label="Work history, newest first"></div>
      <div class="lg-open"></div>
      <div id="lg-directory" hidden>
        <input type="search" aria-label="Find a group, person or task number" placeholder="Group, person or #task" autocomplete="off">
        <div class="lg-results"></div>
      </div>
    </aside>`;
  return root;
}

export function enterGalaxy(main, initial) {
  const root = frame();
  const $ = selector => root.querySelector(selector);
  const state = $('.lg-state'), find = $('.lg-find'), dir = $('#lg-directory');
  const search = $('#lg-directory input'), follow = $('.lg-follow'), flow = $('.lg-flow'), info = $('.lg-info');
  const params = new URLSearchParams(location.search);
  let index, focus = null, pinned = Number(params.get('group')) || null, task = null;
  let stream = 'here', shown = 25, revision = initial.revision;
  let ideas, map, cancel, minute;

  function stop() {
    root.removeEventListener('keydown', onKey);
    cancel?.();
    clearInterval(minute);
    map?.destroy();
    ideas?.destroy();
  }
  function sessionExpired() {
    stop();
    const link = el('a', 'lg-session', 'Session changed. Sign in again to see the Galaxy.');
    link.href = '/?galaxy=live';
    root.replaceChildren(link);
    main.replaceChildren(root);
    document.querySelector('body > header')?.remove();
    document.title = 'Session changed · Spark';
    link.focus();
  }
  if (!ideaSelectionKey(initial) || !isRevision(initial.revision)) return sessionExpired();

  function tellFollow() {
    const behind = index.groups[0]?.latest?.id > (focus?.latest?.id || 0);
    follow.disabled = !focus;
    follow.setAttribute('aria-pressed', String(!pinned));
    follow.textContent = !pinned ? 'Following latest' : behind ? 'New work · Follow' : 'Follow latest';
    follow.title = pinned ? 'Show the most recently active group' : 'Keep this group in view';
    const url = new URL(location.href);
    if (pinned) url.searchParams.set('group',String(pinned));
    else url.searchParams.delete('group');
    if (location.href !== url.href) history.replaceState(null, '', url);
  }

  function choose(group, selected = null, fly = true) {
    if (!group) return;
    stream = 'here';
    focus = group;
    task = selected?.id || null;
    pinned = group.id;
    ideas.close();
    directory(false);
    tellFollow();
    showGroup();
    map.select(group, task, fly);
  }

  function directory(open) {
    if (open) ideas.close();
    dir.hidden = !open;
    for (const child of dir.parentElement.children) {
      if (child !== dir && !child.classList.contains('lg-tools')) child.inert = open;
    }
    find.setAttribute('aria-expanded', String(open));
    find.querySelector('span').textContent = open ? 'Close' : 'Find work';
    if (open) {
      search.value = '';
      showList();
      search.focus({preventScroll:true});
    } else $('.lg-results').replaceChildren();
  }
  find.onclick = () => directory(dir.hidden);
  search.oninput = showList;

  function showList() {
    const query = search.value.toLowerCase().trim();
    const id = /^#\d+$/.test(query) ? Number(query.slice(1)) : null;
    const results = $('.lg-results'), frag = document.createDocumentFragment();
    const active = document.activeElement;
    const selected = active?.closest('.lg-result-pair')?.dataset.group;
    let count = 0;
    for (const group of index.groups) {
      const matched = group.tasks.find(t => id !== null ? t.id === id :
        !query || [t.title, t.owner, t.project, '#' + t.id].join(' ').toLowerCase().includes(query));
      if (!matched) continue;
      const item = button('lg-result', null, () => {
        choose(group, matched.id === group.id ? null : matched);
        $('.lg-name')?.focus({preventScroll:true});
      });
      item.append(el('strong', '', group.root.title));
      const sub = matched.id === group.id ? [group.latest?.actor || matched.owner, when(group.latest?.at)] :
        [matched.owner, matched.title];
      item.append(el('small', '', ['#' + matched.id, ...sub].filter(Boolean).join(' · ')));
      if (ideas.unseen(group)) item.classList.add('lg-new');
      const pair = el('div', 'lg-result-pair');
      pair.dataset.group = group.id;
      pair.append(item, ideas.ideaButton(group));
      frag.append(pair);
      count++;
    }
    const label = el('div', 'lg-list-label', count + (count === 1 ? ' group' : ' groups'));
    label.setAttribute('role','status');
    results.replaceChildren(label, frag);
    if (!count) results.append(el('p', 'lg-empty', 'No matching work.'));
    if (selected) {
      const cls = active.matches('.lg-select') ? '.lg-select' : '.lg-result';
      (results.querySelector('[data-group="' + selected + '"] ' + cls) || search).focus({preventScroll:true});
    }
  }

  function onKey(event) {
    if (event.key !== 'Escape') return;
    if (ideas.active) ideas.close(true);
    else if (!dir.hidden) { directory(false); find.focus(); }
    else if (task) choose(focus, null, false);
    else map.reset();
  }
  root.addEventListener('keydown', onKey);
  follow.onclick = () => {
    directory(false);
    if (!pinned) {
      pinned = focus?.id;
    } else {
      stream = 'here';
      pinned = task = null;
      focus = index.groups[0] || null;
      showGroup();
      map.select(focus,null,false);
      map.reset();
    }
    tellFollow();
  };
  for (const tab of root.querySelectorAll('[data-stream]')) {
    tab.onclick = () => {
      stream = tab.dataset.stream;
      if (stream === 'results' && focus) { pinned = focus.id; tellFollow(); }
      showGroup();
    };
  }

  function resultRow(result) {
    const linked = index.tasks.get(result.task);
    const row = el('article','lg-row');
    row.dataset.result = result.id;
    const decision = {pending:'Awaiting review',accepted:'Accepted',changes:'Changes requested'}[result.decision] || 'Recorded';
    const link = el('a','lg-meta');
    link.href = taskHref(linked.id);
    const tag = el('b','',decision);
    tag.style.color = stages[result.decision === 'accepted' ? 'done' : result.decision === 'changes' ? 'working' : 'review'].color;
    link.append(tag,clock(result.reviewed || result.created));
    row.append(link,el('div','lg-source',resultByline(result) + ' · ' + linked.title), el('p','',result.summary));
    if (result.note) row.append(el('p','lg-evidence',(result.reviewer || 'Reviewer') + ' · ' + result.note));
    const original = el('a','lg-original','Open task #' + linked.id + ' ↗');
    original.href = link.href;
    row.append(original);
    return row;
  }

  function eventRow(event, expanded) {
    const origin = index.byTask.get(event.task);
    const row = el('article','lg-row');
    row.dataset.event = event.id;
    if (ideas.since !== null && event.id > ideas.since) row.classList.add('lg-new');
    if (stream === 'all') row.append(button('lg-goto',origin.root.title,() => {
      choose(origin);
      $('.lg-name')?.focus({preventScroll:true});
    }));
    const link = el('a','lg-meta');
    link.href = taskHref(event.task);
    link.title = 'Open task #' + event.task;
    const who = el('b','',event.actor || 'Spark');
    who.style.color = brand(event.actor);
    link.append(who);
    const reply = index.events.get(event.delta?.reply_to);
    if (reply) link.append(el('span','lg-reply',reply.actor === event.actor ? 'follow-up' : '→ ' + reply.actor));
    link.append(clock(event.at));
    const text = activityLine(event);
    const body = el('p','',text);
    const evidence = index.results.get(event.id);
    if (evidence) body.append(el('span','lg-evidence',evidence));
    row.append(link,body);
    const original = event.delta?.message || event.action || '';
    if (original && original !== text && original !== 'wrote “' + text + '”') {
      const more = el('details');
      more.append(el('summary','','Original'),el('p','',original));
      more.open = expanded.has(String(event.id));
      row.append(more);
    }
    return row;
  }

  function showGroup(keepPlace = false) {
    const group = focus, open = $('.lg-open');
    const active = document.activeElement;
    const key = active?.closest('article')?.dataset.row;
    const hold = flow.scrollTop;
    const anchor = keepPlace && hold > 5 && [...flow.querySelectorAll('article')].find(row => row.offsetTop + row.offsetHeight > hold);
    const y = anchor ? anchor.offsetTop - hold : 0;
    const expanded = new Set(keepPlace ? [...flow.querySelectorAll('details[open]')].map(d => d.closest('article').dataset.event) : []);
    const restore = info.contains(active) && (active.dataset.chip ? '[data-chip="' + active.dataset.chip + '"]' :
      active.matches('.lg-select') ? '.lg-select' : '.lg-name');
    info.replaceChildren();
    open.replaceChildren();
    $('.lg-tabs').hidden = !group;
    $('[data-zoom=focus]').disabled = !group;
    if (!group) {
      info.append(el('h2','','Waiting for the first task'));
      flow.replaceChildren(el('p','lg-empty','Create a task in the workspace to see it here.'));
      const workspace = el('a','lg-thread','Open workspace ↗');
      workspace.href = '/';
      open.append(workspace);
      return;
    }
    const current = index.tasks.get(task) || group.root;
    const stage = stages[current.state] || stages.open;
    const line = el('div','lg-kicker');
    line.append(el('span','','#' + current.id),el('span','',stage.label));
    if (group.total > 1 && !task) line.append(el('span','',group.counts.done + ' of ' + group.total + ' accepted'));
    line.append(ideas.ideaButton(group));
    const title = button('lg-name', current.title, () => map.select(group,task,true));
    title.title = 'Zoom to this work';
    const heading = el('h2');
    heading.append(title);
    info.append(line,heading);
    const crew = el('div','lg-crew');
    if (task) crew.append(button('lg-back','← Whole group',() => choose(group,null,false)));
    for (const t of group.tasks) {
      if (task && t.id !== task || t.id === group.id && !t.owner) continue;
      const label = t.owner || (stages[t.state]?.label || 'Task') + ' #' + t.id;
      const chip = task ? el('span','lg-who',t.owner || 'Unassigned') :
        button('lg-who',label,() => choose(group,t));
      if (!task) chip.dataset.chip = t.id;
      chip.style.setProperty('--who',t.owner ? brand(t.owner) : stages[t.state]?.color || stages.open.color);
      chip.title = t.title + ' · ' + (stages[t.state]?.label || t.state);
      if (!task) chip.setAttribute('aria-label','Show ' + label + ' · ' + t.title);
      crew.append(chip);
    }
    if (crew.childElementCount) info.append(crew);
    const records = group.records.filter(r => !task || r.task === task);
    for (const tab of root.querySelectorAll('[data-stream]')) {
      tab.setAttribute('aria-pressed',String(tab.dataset.stream === stream));
      if (tab.dataset.stream === 'results') tab.textContent = 'Results' + (records.length ? ' ' + records.length : '');
    }
    const link = el('a','lg-thread','Open task ↗');
    link.href = taskHref(current.id);
    open.append(link);
    const results = stream === 'results';
    const entries = results ? records : stream === 'all' ? index.groups.filter(g => g.latest).map(g => g.latest) :
      task ? group.events.filter(e => e.task === task) : group.events;
    if (!keepPlace) shown = 25;
    else if (anchor) {
      const offset = entries.findIndex(entry => String(entry.id) === anchor.dataset.row);
      if (offset !== -1) shown = Math.max(shown,offset + 25);
    }
    const frag = document.createDocumentFragment();
    if (stream === 'here' && entries.length <= 3 && current.criteria) frag.append(el('p','lg-purpose',current.criteria));
    let previous;
    for (const entry of entries.slice(0,shown)) {
      if (!results && ideas.since !== null && previous > ideas.since && entry.id <= ideas.since) {
        frag.append(el('div','lg-since','Last check-in'));
      }
      const row = results ? resultRow(entry) : eventRow(entry,expanded);
      row.dataset.row = entry.id;
      frag.append(row);
      previous = entry.id;
    }
    if (!entries.length) frag.append(el('p','lg-empty',results ? 'No recorded results for this work yet.' : 'No recorded activity for this selection yet.'));
    if (entries.length > shown) frag.append(button('lg-more',results ? 'Show earlier results' : 'Show earlier activity',() => {
      shown += 40;
      showGroup(true);
    }));
    flow.replaceChildren(frag);
    const restored = anchor && flow.querySelector('[data-row="' + anchor.dataset.row + '"]');
    flow.scrollTop = restored ? restored.offsetTop - y : keepPlace ? hold : 0;
    if (restore) (info.querySelector(restore) || title).focus({preventScroll:true});
    else if (keepPlace && key) {
      const row = flow.querySelector('[data-row="' + key + '"]');
      const selector = active.matches('summary') ? 'summary' : active.matches('button') ? 'button' :
        active.matches('.lg-original') ? '.lg-original' : 'a';
      (row?.querySelector(selector) || flow).focus({preventScroll:true});
    } else if (active?.matches('.lg-more')) ($('.lg-more') || flow).focus({preventScroll:true});
    else if (active?.matches('.lg-thread')) link.focus({preventScroll:true});
  }

  function refresh(snapshot) {
    const before = index, oldFocus = focus;
    index = galaxyIndex(snapshot);
    const arrived = before ? [...index.events.values()].filter(e => e.id > revision) : [];
    revision = snapshot.revision;
    focus = index.byTask.get(pinned) || index.groups[0] || null;
    if (pinned && focus?.id !== pinned) { pinned = null; stream = 'here'; focus = index.groups[0] || null; }
    if (task && index.byTask.get(task) !== focus) task = null;
    ideas.update(snapshot,index);
    const count = index.groups.length, size = index.total;
    $('.lg-counts').textContent = count.toLocaleString() + (count === 1 ? ' group' : ' groups') +
      '   /   ' + size.toLocaleString() + (size === 1 ? ' task' : ' tasks');
    tellFollow();
    if (!dir.hidden) showList();
    const same = oldFocus && oldFocus.id === focus?.id;
    showGroup(Boolean(same || stream === 'all' && before));
    map.update(index,focus,task,arrived);
    if (before && !same && !pinned) map.reset();
    if (!before && pinned) map.select(focus,task,true);
  }

  try {
    map = createSky($('.lg-stage'), {starHome,dustHome,galaxySeed,satellites,stages,brand,short,select:choose});
    ideas = createIdeaPanel(root,initial,{
      el,button,clock,short,choose,taskHref,
      closeDirectory:() => directory(false),
      repaint:() => { showGroup(true); if (!dir.hidden) showList(); }
    });
    main.append(root);
    document.body.classList.add('galaxy-on');
    refresh(initial);
    if (params.get('ideas') === '1') ideas.open();
    const logout = document.querySelector('body > header .nav-end');
    if (logout) $('.lg-links').append(logout);
    for (const child of [...main.children]) if (child !== root) child.remove();
    document.title = 'Live Galaxy · Spark';
    cancel = liveChanges({
      revision, goal:initial.goal, member:initial.member, viewerKey:initial.viewerKey, apply:refresh,
      status(key) {
        if (key === 'signin') return sessionExpired();
        const labels = {live:'Live',refresh:'Updating',retry:'Offline · retrying',paused:'Paused'};
        if (state.dataset.state !== key) {
          state.dataset.state = key;
          state.textContent = labels[key];
        }
        if (key === 'live') state.title = 'Board checked ' + new Date().toLocaleTimeString();
      }
    });
    minute = setInterval(() => {
      if (document.hidden) return;
      root.querySelectorAll('time').forEach(t => t.textContent = when(t.dateTime));
    },30000);
    window.addEventListener('pagehide', event => {
      stop();
      if (event.persisted) main.replaceChildren();
    }, {once:true});
    window.addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
  } catch (error) {
    stop();
    document.body.classList.remove('galaxy-on');
    root.remove();
    throw error;
  }
}
