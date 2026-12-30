// Map and board use the same stages, tree and recorded transitions.
export const stages = {
  group:   { label: 'Split into tasks', color: '#f1c17c', levels: 2 },
  open:    { label: 'Open',             color: '#95badb', levels: 1 },
  working: { label: 'In progress',      color: '#f1aa68', levels: 2 },
  review:  { label: 'In review',        color: '#c5a4f5', levels: 3 },
  done:    { label: 'Accepted',         color: '#83dfbb', levels: 4 },
};

export function indexTasks(tasks) {
  const byId = new Map();
  const children = new Map();
  const totals = new Map();
  const counts = {open: 0, working: 0, review: 0, done: 0};
  for (const task of tasks) {
    byId.set(task.id, task);
    if (task.archived) {
      totals.set(task.id, {done:0, total:0});
      continue;
    }
    if (!children.has(task.parent)) children.set(task.parent, []);
    children.get(task.parent).push(task);
    if (task.state !== 'group') counts[task.state]++;
    totals.set(task.id, {done: Number(task.state === 'done'), total: Number(task.state !== 'group')});
  }
  // Snapshots arrive in tree order, including when later changes have been rewound.
  for (let i = tasks.length - 1; i >= 0; i--) {
    const task = tasks[i];
    const parent = totals.get(task.parent);
    if (parent) {
      parent.done += totals.get(task.id).done;
      parent.total += totals.get(task.id).total;
    }
  }
  return {byId, children, totals, counts};
}

export function statusLine(task, totals) {
  if (task.state === 'group') {
    const sum = totals.get(task.id);
    return sum.done + ' / ' + sum.total + ' accepted';
  }
  return stages[task.state].label + (task.owner ? ' · ' + task.owner : '');
}

export function recordedSteps(history) {
  // Older activity without a state snapshot is still visible in the task record.
  let start = history.length;
  while (start && history[start - 1].delta) start--;
  return history.slice(start);
}

export function tasksAt(snapshot, steps, index) {
  if (index === steps.length - 1) return snapshot.tasks;
  const visible = new Map(snapshot.tasks.map(t => [t.id, t]));
  for (let i = steps.length - 1; i > index; i--) {
    const step = steps[i];
    if (step.delta.before === null) visible.delete(step.task);
    else visible.set(step.task, {...visible.get(step.task), archived:false, ...step.delta.before});
  }
  return snapshot.tasks.filter(task => visible.has(task.id)).map(task => visible.get(task.id));
}

// Approval and being a UI standard are separate decisions. The library indexes
// accepted findings only. A source line in a brief links back to a real one.
export function acceptedWork(data) {
  const tasks=new Map(data.tasks.filter(t=>t.state==='done').map(t=>[t.id,t]));
  return data.findings.filter(f=>f.decision==='accepted' && tasks.has(f.task))
    .map(f=>({...f,work:tasks.get(f.task)})).sort((a,b)=>b.id-a.id);
}
export function solutionLine(f) {
  return 'Based on task #'+f.task+' · result #'+f.id;
}
export function solutionSource(task,solutions) {
  if(task.reuse)return solutions.find(f=>f.id===task.reuse);
  const lines=task.criteria.split(/\r?\n/);
  return solutions.find(f=>f.task!==task.id && lines.includes(solutionLine(f)));
}
export function isDarkStandard(f) {
  return /^dark[ -]?mode$/i.test(f.work.title.trim()) && /#000000\b/i.test(f.summary);
}
export function relevantSolutions(solutions,text) {
  const words=text.toLowerCase().match(/[\p{L}\p{N}]{3,}/gu)||[];
  const stop=new Set(['how','the','for','our','and','with','need','can','from','this','make','new','have']);
  const terms=[...new Set(words.filter(w=>!stop.has(w)))];
  return solutions.map(f=>{
    const title=f.work.title.toLowerCase();
    const tokens=new Set((title+' '+f.summary.toLowerCase()).match(/[\p{L}\p{N}]+/gu));
    return {f,score:terms.reduce((s,w)=>s+(title.includes(w)?3:tokens.has(w)?1:0),0)};
  }).filter(x=>x.score>=2).sort((a,b)=>b.score-a.score).slice(0,3).map(x=>x.f);
}

// One visible root, its subtasks and its branches form an idea. A source
// or a reused result draws a link between ideas without merging them.
const validId = id => Number.isSafeInteger(id) && id > 0;
export function galaxyIndex(snapshot) {
  const tasks = new Map(), byTask = new Map(), roots = new Map(), groupsById = new Map();
  for (const task of snapshot.tasks || []) {
    if (validId(task?.id) && task.id !== snapshot.goal && !task.hidden && !task.archived) {
      tasks.set(task.id, task);
    }
  }

  function rootOf(id) {
    // Walk iteratively. A long branch cannot exhaust the call stack, and a
    // cycle gets the same root regardless of the order of the input rows.
    const path = [], seen = new Map();
    while (!roots.has(id)) {
      if (seen.has(id)) {
        for (let i = seen.get(id); i < path.length; i++) id = Math.min(id, path[i]);
        break;
      }
      seen.set(id, path.length);
      path.push(id);
      const task = tasks.get(id);
      const next = task.branch || task.parent;
      if (!tasks.has(next)) break;
      id = next;
    }
    const root = roots.get(id) ?? id;
    for (const key of path) roots.set(key, root);
    return root;
  }

  let total = 0;
  for (const task of tasks.values()) {
    const id = rootOf(task.id);
    if (!groupsById.has(id)) {
      groupsById.set(id, {
        id, root: tasks.get(id), tasks: [], events: [], records: [],
        counts: {working:0, review:0, done:0, open:0}, total:0
      });
    }
    const group = groupsById.get(id);
    group.tasks.push(task);
    // Match the Board. A container organizes work but is not itself a task.
    if (Object.hasOwn(group.counts, task.state)) {
      group.counts[task.state]++;
      group.total++;
      total++;
    }
    byTask.set(task.id, group);
  }

  // The detailed history wins if an event also occurs in the older index.
  const events = new Map(), recent = new Set();
  for (const event of snapshot.past || []) {
    if (validId(event?.id) && byTask.has(event.task)) events.set(event.id, event);
  }
  for (const event of snapshot.history || []) {
    if (!validId(event?.id)) continue;
    if (!byTask.has(event.task)) {
      events.delete(event.id);
      continue;
    }
    recent.add(event.id);
    events.set(event.id, event);
  }
  for (const event of events.values()) byTask.get(event.task).events.push(event);

  const findings = new Map(), results = new Map();
  for (const record of snapshot.findings || []) {
    if (!validId(record?.id) || !byTask.has(record.task) || findings.has(record.id)) continue;
    findings.set(record.id, record);
    byTask.get(record.task).records.push(record);
    for (const [step, text] of [[record.submittedStep, record.summary], [record.reviewStep, record.note]]) {
      if (text && events.get(step)?.task === record.task) results.set(step, text);
    }
  }

  const groups = [...groupsById.values()];
  for (const group of groups) {
    group.tasks.sort((a,b) => Number(b.id === group.id) - Number(a.id === group.id) || a.id - b.id);
    group.events.sort((a,b) => b.id - a.id);
    group.latest = group.events[0] || null;
    group.records.sort((a,b) => b.id - a.id);
  }
  groups.sort((a,b) => (b.latest?.id || 0) - (a.latest?.id || 0) || a.id - b.id);

  const links = [], pairs = new Set();
  function link(a, b) {
    const x = byTask.get(a), y = byTask.get(b);
    if (!x || !y || x === y) return;
    const pair = Math.min(x.id, y.id) + '/' + Math.max(x.id, y.id);
    if (pairs.has(pair)) return;
    pairs.add(pair);
    links.push([a, b]);
  }
  for (const task of tasks.values()) {
    link(task.id, task.source?.task);
    link(task.id, findings.get(task.reuse)?.task);
  }
  for (const connection of snapshot.connections || []) {
    link(connection.task_id, findings.get(connection.result_id)?.task);
  }
  return {groups, byTask, tasks, events, recent, results, links, total};
}

export function activityLine(event) {
  const message = event?.delta?.message, action = event?.action;
  if (typeof message === 'string' && message.trim()) return message.trim();
  if (typeof action !== 'string') return '';
  return /^wrote “([\s\S]*)”$/.exec(action)?.[1] || action;
}

export function resultByline(record) {
  return record.outsideCredit
    ? 'Unverified credit “' + record.outsideCredit + '” · Imported by ' + record.author
    : record.author || '';
}

// Show every fresh review plus the most recent decision for context. A
// result may have been submitted before this visit but reviewed since.
export function returnOutcomes(group, since = null) {
  const pending = [], reviews = [];
  for (const record of group.records) {
    if (record.decision === 'pending') pending.push(record);
    if (record.decision === 'accepted' || record.decision === 'changes') reviews.push(record);
  }
  const time = stamp => Date.parse(stamp) || 0;
  pending.sort((a,b) => time(b.created) - time(a.created) || b.id - a.id);
  reviews.sort((a,b) => time(b.reviewed) - time(a.reviewed) || b.id - a.id);
  return {
    pending,
    reviews: reviews.filter((record,i) => !i || (since !== null && record.reviewStep > since))
  };
}

export function ideaReturnView(snapshot, {selected = [], query = '', since = null,
  followedOnly = false, changedOnly = false} = {}, index = galaxyIndex(snapshot), cache = new Map()) {
  const followed = new Set(), unavailable = [];
  for (const id of new Set(selected)) {
    if (!validId(id)) continue;
    const group = index.byTask.get(id);
    if (group) followed.add(group.id);
    else unavailable.push(id);
  }
  const baseline = Number.isSafeInteger(since) && since >= 0 ? since : null;
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const rows = [];
  for (const group of index.groups) {
    const tracked = followed.has(group.id);
    if (followedOnly && !tracked) continue;
    if (changedOnly && (baseline === null || !(group.latest?.id > baseline))) continue;
    if (words.length) {
      if (!cache.has(group)) {
        cache.set(group, [
          ...group.tasks.map(t => [t.title, t.criteria, t.owner, t.project].join(' ')),
          ...group.events.map(e => [e.actor, activityLine(e)].join(' ')),
          ...group.records.map(r => [r.author, r.summary, r.reviewer, r.note].join(' '))
        ].join('\n').toLowerCase());
      }
      if (!words.every(word => /^#\d+$/.test(word)
        ? index.byTask.get(Number(word.slice(1))) === group : cache.get(group).includes(word))) continue;
    }
    const updates = baseline === null ? [] : group.events.filter(e => e.id > baseline);
    const older = (baseline === null ? group.events : updates).filter(e => !index.recent.has(e.id));
    rows.push({group, followed: tracked, latest: activityLine(group.latest), updates, gap: older.length});
  }
  // The index is already in recency order. Keep that order within each set.
  rows.sort((a,b) => Number(b.followed) - Number(a.followed));
  return {rows, unavailable, baseline, followedCount: followed.size};
}

// Stable world positions survive resorting groups and loading a fresh snapshot.
export function galaxySeed(id, salt) {
  let s = Math.imul((id | 0) ^ salt, 0x9e3779b1) ^ Math.floor(id / 4294967296);
  return function () {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t ^= t + Math.imul(t ^ (t >>> 7), 61 | t);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function galaxyDisk(rand, r, dust) {
  const pick = rand();
  const arm = pick < .34 ? 0 : pick < .56 ? 1 : pick < .85 ? 2 : 3;
  const phase = [0, 1.49, 3.24, 4.93][arm];
  const bend = .13 * Math.sin(9 * r + phase) + .05 * Math.sin(17 * r - arm);
  const width = dust && rand() < .24 ? 1.35 : .13 + .16 * r;
  const scatter = (rand() + rand() + rand() - 1.5) * width;
  const angle = phase + 2.85 * Math.log(1 + 5.2 * r) + bend + scatter;
  const warp = .035 * r * r * Math.sin(2 * angle + .7);
  const y = warp + (rand() + rand() - 1) * (.023 + .07 * (1 - r / 1.16));
  return [r * Math.cos(angle), y, r * Math.sin(angle)];
}

export function starHome(integerId) {
  const rand = galaxySeed(integerId, 0x382ac571);
  const r = Math.sqrt(.18 ** 2 + rand() * (.94 ** 2 - .18 ** 2));
  return galaxyDisk(rand, r, false);
}

export function dustHome(integerIndex) {
  const rand = galaxySeed(integerIndex, 0x57b8ed13);
  if (rand() < .29) {
    const r = .31 * rand() ** 1.45;
    const a = rand() * 2 * Math.PI;
    const h = 2 * rand() - 1;
    const d = r * Math.sqrt(1 - h * h);
    return [d * Math.cos(a), .48 * r * h, d * Math.sin(a)];
  }
  const r = 1.16 * rand() ** .82;
  return galaxyDisk(rand, r, true);
}

export function satellites(groupID, taskID) {
  const group = galaxySeed(groupID, 0x72a345cb);
  const rand = galaxySeed(taskID, (group() * 4294967296) | 0);
  const tilt = .18 + .52 * group();
  const node = group() * 2 * Math.PI;
  const a = rand() * 2 * Math.PI;
  const r = .013 + .046 * Math.sqrt(rand());
  const x = r * Math.cos(a), z = r * Math.sin(a) * Math.cos(tilt);
  return [x * Math.cos(node) - z * Math.sin(node),
    r * Math.sin(a) * Math.sin(tilt),
    x * Math.sin(node) + z * Math.cos(node)];
}
