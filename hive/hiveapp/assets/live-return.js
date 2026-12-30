import {activityLine, ideaReturnView, returnOutcomes, resultByline, stages} from './progress-model.js';

// Only numeric task IDs and a revision are stored. No members, titles, evidence,
// or notes. The server scopes the opaque viewer key to this account and host.
export function ideaSelectionKey(snapshot) {
  const {member, viewerKey, goal} = snapshot;
  if (!member || typeof viewerKey !== 'string' || !viewerKey || !Number.isSafeInteger(goal) || goal <= 0) return null;
  return 'spark.galaxy.ideas.2.' + encodeURIComponent(viewerKey) + '.' + goal;
}

export function decodeIdeaSelection(value) {
  try {
    const ids = JSON.parse(value);
    if (Array.isArray(ids)) return [...new Set(ids.filter(id => Number.isSafeInteger(id) && id > 0))];
  } catch {}
  return [];
}

// localStorage reads and writes are separate operations. In browsers with
// Web Locks, serialize the whole read/merge/write across tabs on this origin.
export async function writePreference(scope, change, locks = globalThis.navigator?.locks) {
  if (!scope || !locks) return change();
  let started = false;
  try {
    return await locks.request(scope, () => {
      started = true;
      return change();
    });
  } catch (error) {
    // A browser may disable locks along with persistent storage. Do not
    // replay a change if it was the callback itself that threw.
    if (started) throw error;
    return change();
  }
}

export function ideaPreferences(snapshot, store) {
  const key = ideaSelectionKey(snapshot);
  const cursor = key && key + '.through';
  let selected = new Set(), since = null, local = false;
  function readCursor() {
    const raw = store.getItem(cursor);
    return /^\d+$/.test(raw) && Number.isSafeInteger(Number(raw)) ? Number(raw) : null;
  }
  function sync() {
    try {
      if (!key || !store) return;
      since = readCursor();
      if (!local) selected = new Set(decodeIdeaSelection(store.getItem(key)));
    } catch { local = true; }
  }
  sync();
  return {
    get persistent() { return Boolean(key && store && !local); },
    get selected() { return selected; },
    get since() { return since; },
    owns(name) { return name === null || name === key || name === cursor; },
    sync,
    setFollow(ids, follow) {
      // Merge the requested change with what other tabs saved in the meantime.
      sync();
      if (follow) selected.add(ids[0]);
      else for (const id of ids) selected.delete(id);
      if (this.persistent) {
        try { store.setItem(key, JSON.stringify([...selected])); }
        catch { local = true; }
      }
    },
    acknowledge(through) {
      if (!cursor || !store || !Number.isSafeInteger(through) || through < 0) return false;
      try {
        // A stale tab must never move a newer visit backwards. Incoming work
        // after the review opened is excluded from this particular check-in.
        const next = Math.max(readCursor() ?? 0, through);
        store.setItem(cursor, String(next));
        since = next;
        return true;
      } catch { return false; }
    }
  };
}

export function createIdeaPanel(root, initial, {el, button, clock, short, choose, taskHref, closeDirectory, repaint}) {
  const news = root.querySelector('.lg-return');
  const panel = root.querySelector('.lg-return-view');
  let store;
  try { store = window.localStorage; } catch {}
  const prefs = ideaPreferences(initial, store);
  const scope = store && ideaSelectionKey(initial);
  let disposed = false;
  const write = change => writePreference(scope, () => { if (!disposed) change(); });
  let snapshot, index, review = null;
  let mode = 'all', query = '', page = 1;
  const pageSize = 14;
  const followed = group => group.tasks.some(task => prefs.selected.has(task.id));
  const unseen = group => prefs.since !== null && group.latest?.id > prefs.since;

  function paint(control, group) {
    const yes = followed(group);
    control.setAttribute('aria-pressed', String(yes));
    control.setAttribute('aria-label', (yes ? 'Unfollow ' : 'Follow ') + group.root.title);
    control.title = (yes ? 'Unfollow this idea' : 'Follow this idea') +
      (prefs.persistent ? ' in this browser' : ' for this tab only');
    control.textContent = yes ? '★' : '☆';
  }
  function ideaButton(group) {
    const control = button('lg-select', '', () => {
      const follow = !followed(group), opened = review;
      write(() => {
        prefs.setFollow(group.tasks.map(task => task.id), follow);
        updateControls();
        if (review) {
          renderCards(true);
          if (review !== opened) return;
          const next = panel.querySelector('[data-follow-idea="' + group.id + '"]') ||
            panel.querySelector('.return-filter[aria-pressed=true]');
          next?.focus({preventScroll:true});
        }
      });
    });
    control.dataset.followIdea = group.id;
    paint(control, group);
    return control;
  }
  function updateControls() {
    for (const control of root.querySelectorAll('[data-follow-idea]')) {
      const row = index.byTask.get(Number(control.dataset.followIdea));
      if (row) paint(control, row);
    }
    const changed = index.groups.filter(unseen);
    const count = changed.reduce((n, group) => n + group.events.filter(e => e.id > prefs.since).length, 0);
    const starred = changed.filter(followed).length;
    const label = prefs.since === null ? 'Find ideas' : count ? 'While you were away' : 'Ideas';
    const hint = count ? count.toLocaleString() + (count === 1 ? ' update' : ' updates') +
      (starred ? ' · ' + starred + ' followed' : '') :
      prefs.selected.size ? prefs.selected.size + ' followed' : prefs.since === null ? 'Start here' : 'All caught up';
    news.replaceChildren(el('strong', '', label), el('span', '', hint));
    news.title = prefs.persistent ? 'Follow ideas and check changes since your last visit' : 'Follows stay in this tab only';
    news.setAttribute('aria-expanded', String(Boolean(review)));
    if (review) panel.querySelector('.return-newer').hidden = snapshot.revision <= review.through;
  }

  function close(refocus = false) {
    if (!review) return;
    review = null;
    const url = new URL(location.href);
    if (url.searchParams.has('ideas')) {
      url.searchParams.delete('ideas');
      history.replaceState(null, '', url);
    }
    panel.hidden = true;
    panel.replaceChildren();
    for (const child of panel.parentElement.children) child.inert = false;
    news.setAttribute('aria-expanded', 'false');
    if (refocus) news.focus({preventScroll:true});
  }
  function acknowledge() {
    if (!review || document.hidden) return;
    const opened = review;
    write(() => {
      if (review !== opened || document.hidden) return;
      if (!prefs.acknowledge(opened.through)) {
        panel.querySelector('.return-error').textContent =
          'Your browser could not save this visit. Your updates are still here.';
        return;
      }
      close(true);
      updateControls();
      repaint();
    });
  }

  function open(keep = false) {
    closeDirectory();
    prefs.sync();
    if (!keep) {
      mode = index.groups.some(unseen) ? 'changed' : 'all';
      query = '';
    }
    if (prefs.since === null && mode === 'changed') mode = 'all';
    page = 1;
    // Freeze the data as well as the cursor. A review, search or expanded
    // history should not jump when another person posts a new finding.
    review = {index, snapshot, through: snapshot.revision, since: prefs.since, cache: new Map()};
    panel.hidden = false;
    for (const child of panel.parentElement.children) child.inert = child !== panel;
    const section = el('section', 'return-view');
    section.setAttribute('aria-label', 'Find ideas');
    const header = el('div', 'return-head');
    const back = button('return-close', '← Galaxy', () => close(true));
    const newer = button('return-newer', 'New updates ↻', () => open(true));
    newer.title = 'Include newer activity in this view';
    header.append(back, newer);
    section.append(header, el('h2', '', review.since === null ? 'Find ideas' : 'While you were away'));
    const search = el('input', 'return-search');
    search.type = 'search';
    search.autocomplete = 'off';
    search.setAttribute('aria-label', 'Search ideas, activity or task number');
    search.placeholder = 'Search ideas, activity or #task';
    search.value = query;
    search.oninput = () => { query = search.value; page = 1; renderCards(); };
    const filters = el('div', 'return-filters');
    filters.setAttribute('role', 'group');
    filters.setAttribute('aria-label', 'Filter ideas');
    for (const [key,label] of [['all','All ideas'], ['changed','Changed'], ['following','Following']]) {
      const filter = button('return-filter', label, () => { mode = key; page = 1; renderCards(); });
      filter.dataset.filter = key;
      filter.disabled = key === 'changed' && review.since === null;
      filters.append(filter);
    }
    const body = el('div', 'return-body');
    body.setAttribute('role', 'region');
    body.setAttribute('aria-label', 'Ideas');
    body.tabIndex = 0;
    const footer = el('div', 'return-foot');
    const done = button('return-acknowledge', review.since === null ? 'Start here' : 'Mark all seen', acknowledge);
    footer.append(el('span', '', review.since === null ?
      'Remember this visit in this browser' : 'All ideas up to when you opened this view'), done);
    const error = el('p', 'return-error');
    error.setAttribute('role', 'status');
    const count = el('div', 'sr-only return-count');
    count.setAttribute('role', 'status');
    section.append(search, filters, count, body, error, footer);
    panel.replaceChildren(section);
    renderCards();
    updateControls();
    back.focus({preventScroll:true});
  }

  function findingLine(record, label, step) {
    const block = el('div', 'return-finding');
    block.dataset.finding = record.id;
    block.dataset.state = record.decision;
    const name = el('strong', '', label);
    if (review.since !== null && step > review.since) name.append(el('small', '', ' · New'));
    block.append(name);
    if (record.summary) block.append(el('p', '', record.summary));
    if (record.note) block.append(el('p', 'return-note', (record.reviewer || 'Reviewer') + ' · ' + record.note));
    const link = el('a', 'return-link', (record.author ? resultByline(record) + ' · ' : '') + 'Task #' + record.task + ' ↗');
    link.href = taskHref(record.task);
    link.title = 'Open task evidence';
    block.append(link);
    return block;
  }

  function changes(events) {
    const detail = el('details', 'return-events');
    detail.append(el('summary', '', events.length + (events.length === 1 ? ' new update' : ' new updates')));
    const list = el('ul', 'return-event-list');
    let offset = 0;
    function more() {
      for (const event of events.slice(offset, offset + 20)) {
        const entry = el('li');
        const link = el('a', 'return-actor', (event.actor || 'Spark') + ' · #' + event.task + ' ↗');
        link.href = taskHref(event.task);
        entry.append(link, clock(event.at), el('p', '', activityLine(event) || 'Activity recorded'));
        list.append(entry);
      }
      offset += 20;
      earlier.hidden = offset >= events.length;
    }
    const earlier = button('return-link', 'Show earlier updates', more);
    detail.ontoggle = () => { if (detail.open && !offset) more(); };
    detail.append(list, earlier);
    return detail;
  }

  function card({group, latest, updates, gap}) {
    const item = el('li', 'return-card');
    item.dataset.idea = group.id;
    const heading = el('h3', 'return-title');
    const launch = button('return-open', group.root.title, () => {
      const live = index.byTask.get(group.id);
      if (!live) { launch.textContent = 'No longer available'; launch.disabled = true; return; }
      choose(live);
      root.querySelector('.lg-name')?.focus({preventScroll:true});
    });
    launch.title = 'Show this group in the Galaxy';
    const meta = el('div', 'return-meta');
    meta.append(el('span', '', '#' + group.id), el('span', '', stages[group.root.state]?.label || 'Open'));
    if (group.latest) meta.append(clock(group.latest.at));
    meta.append(ideaButton(group));
    heading.append(launch);
    item.append(meta, heading);
    const {pending, reviews} = returnOutcomes(group, review.since);
    for (const record of reviews) {
      item.append(findingLine(record, record.decision === 'accepted' ? 'Accepted' : 'Changes requested', record.reviewStep));
    }
    let container = item;
    if (pending.length > 1) {
      container = el('details', 'return-pending');
      container.append(el('summary', '', pending.length + ' awaiting review'));
      const newest = pending[0];
      if (newest.summary) item.append(el('p', 'return-preview', resultByline(newest) + ' · ' + short(newest.summary,175)));
      item.append(container);
    }
    for (const record of pending) container.append(findingLine(record, 'Awaiting review', record.submittedStep));
    if (latest && !review.index.results.has(group.latest.id)) {
      item.append(el('p', 'return-preview', (group.latest.actor || 'Spark') + ' · ' + short(latest,175)));
    }
    if (!reviews.length && !pending.length && !latest) item.append(el('p', 'return-muted', 'No recorded outcome yet.'));
    if (updates.length) item.append(changes(updates));
    else if (review.since !== null) item.append(el('p', 'return-muted', 'No changes since your last check-in.'));
    if (gap) item.append(el('p', 'return-gap', gap + (gap === 1 ? ' older update has' : ' older updates have') + ' limited detail.'));
    return item;
  }

  function renderCards(keepPlace = false) {
    const body = panel.querySelector('.return-body');
    const y = keepPlace ? body.scrollTop : 0;
    const view = ideaReturnView(review.snapshot, {
      selected: prefs.selected, query, since: review.since,
      changedOnly: mode === 'changed', followedOnly: mode === 'following'
    }, review.index, review.cache);
    for (const filter of panel.querySelectorAll('.return-filter')) {
      filter.setAttribute('aria-pressed', String(filter.dataset.filter === mode));
      if (filter.dataset.filter === 'following') filter.textContent = 'Following · ' + view.followedCount;
    }
    const contents = document.createDocumentFragment();
    if (!prefs.persistent) contents.append(el('p', 'return-gap', 'Your follows are available in this tab only.'));
    if (!prefs.selected.size) contents.append(el('p', 'return-intro',
      '☆  Follow any idea, including a teammate’s.' + (prefs.persistent ? ' Stars stay in this browser.' : '')));
    if (view.unavailable.length) {
      const missing = el('div', 'return-gap', 'Some followed work is unavailable. ');
      for (const id of view.unavailable) {
        missing.append(button('return-link', 'Forget #' + id, () => write(() => {
          prefs.setFollow([id], false);
          updateControls();
          if (review) renderCards();
          if (body.isConnected) body.focus();
        })));
      }
      contents.append(missing);
    }
    const pages = Math.max(1, Math.ceil(view.rows.length / pageSize));
    page = Math.min(page, pages);
    const list = el('ul', 'return-list');
    for (const row of view.rows.slice((page-1)*pageSize, page*pageSize)) list.append(card(row));
    if (!view.rows.length) contents.append(el('p', 'lg-empty', query.trim() ? 'No matching ideas.' :
      mode === 'following' ? 'Star an idea in All ideas to follow it here.' :
      mode === 'changed' ? 'All caught up.' : 'No visible ideas yet.'));
    contents.append(list);
    if (pages > 1) {
      const nav = el('div', 'return-pages');
      const move = n => { page += n; renderCards(); body.focus({preventScroll:true}); };
      const previous = button('', 'Previous', () => move(-1));
      const next = button('', 'Next', () => move(1));
      previous.disabled = page === 1;
      next.disabled = page === pages;
      nav.append(previous, el('span', '', page + ' / ' + pages), next);
      contents.append(nav);
    }
    const count = view.rows.length;
    panel.querySelector('.return-count').textContent = count + (count === 1 ? ' idea' : ' ideas') +
      (pages > 1 ? ', page ' + page + ' of ' + pages : '');
    body.replaceChildren(contents);
    body.scrollTop = y;
  }

  function onStorage(event) {
    if (!prefs.owns(event.key)) return;
    const previous = prefs.since;
    const selection = prefs.selected;
    prefs.sync();
    updateControls();
    if (review && (selection.size !== prefs.selected.size || [...selection].some(id => !prefs.selected.has(id)))) {
      renderCards(true);
    }
    if (prefs.since !== previous) repaint();
  }
  window.addEventListener('storage', onStorage);
  news.onclick = () => open();
  return {
    open, close, unseen, ideaButton,
    get active() { return Boolean(review); },
    get since() { return prefs.since; },
    update(next, board) {
      snapshot = next;
      index = board;
      // Do not retain withdrawn tasks in an open, otherwise frozen review.
      if (review && [...review.index.tasks.keys()].some(id => !board.tasks.has(id))) close(true);
      updateControls();
    },
    destroy() {
      disposed = true;
      window.removeEventListener('storage', onStorage);
    }
  };
}
