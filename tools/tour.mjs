// Adapter for the offline tour. Runs in the bundle built by tools/tour.py.
// The source records are fictional. Times are scaled to the current viewing session.
const location = {href: 'https://example.invalid/', search: ''};
const history = {replaceState() {}};
const memory = new Map();
const tourStore = {
  getItem(key) { return memory.get(key) ?? null; },
  setItem(key, value) { memory.set(key, value); }
};
let render, frameNumber = 0, current;

function captureTour({apply}) {
  render = apply;
  return () => { render = null; };
}

function snapshot(index) {
  const revision = 129 + index;
  const now = Date.now();
  const stamp = id => new Date(now - 25000 * (revision - id)).toISOString();
  const events = market.events.filter(e => e.id <= revision).map(e => ({...e, at: stamp(e.id)}));
  const tasks = market.tasks.map(t => t.id !== 14 ? t : {...t, state: ['working','review','done','done'][index]});
  const findings = market.findings.filter(r => r.submittedStep <= revision).map(r => {
    const record = {...r, created: stamp(r.submittedStep)};
    if (!r.reviewStep || r.reviewStep > revision) {
      return {...record, decision:'pending', note:'', reviewer:'', reviewStep:null, reviewed:null};
    }
    return {...record, reviewed:stamp(r.reviewStep)};
  });
  return {goal:1, member:'Ivo', viewerKey:'night-market', revision, tasks, findings,
    history:events.slice(-80), past:events.slice(0,-80)};
}

const dialog = document.querySelector('#scene');
const content = dialog.querySelector('section');
function scene(name, headline) {
  dialog.querySelector('#kicker').textContent = name;
  dialog.querySelector('#heading').textContent = headline;
  content.replaceChildren();
}
function addLine(title, message) {
  const line = el('article');
  line.append(el('strong','',title),el('p','',message));
  content.append(line);
}
function guide() {
  scene('Spark   /   Offline tour', 'Find the night market');
  addLine('Follow the sign', 'Visitors can’t find the entrance from the river. Choose Visitor route, then Ivo. Each ring shows how many tasks are open, in progress, under review or accepted.');
  addLine('Watch a second person check it', 'Choose Next to reveal one update at a time. Open Results or choose an event to read its task. The arrow turns. The crowd arrives. What else could change?');
  addLine('Come back later', 'Star a group, open Find ideas and choose Start here. Advance the replay. While you were away shows what changed since your last check.');
  addLine('Explore', 'Drag or use the arrow keys to orbit. Zoom with + or −. Find work also lists every group. Follow latest returns to the story.');
  addLine('About this replay', 'Four moments from a scripted run with fictional accounts. The clock is illustrative. Everything stays in this tab. Reloading clears your stars. Start Spark separately to create real tasks.');
  content.append(button('continue','Back to the Galaxy',()=>dialog.close()));
  dialog.showModal();
}
function taskSheet(id) {
  const record = current.tasks.find(t => t.id === id);
  if (!record) return;
  const tasks = current.tasks.filter(t => t.parent === id);
  scene('Night market   /   ' + (tasks.length ? 'Group ' : 'Task ') + '#' + id, record.title);
  if (tasks.length) {
    for (const t of tasks) {
      const row = button('child', t.title, () => {taskSheet(t.id);dialog.querySelector('#close').focus();});
      row.append(el('small','',stages[t.state].label));
      content.append(row);
    }
  } else {
    addLine(stages[record.state].label,record.owner || 'Available to the team');
    if (id === 14) addLine('The question', 'Can visitors read the arrow from the river at dusk?');
    for (const item of current.findings.filter(f => f.task === id)) {
      addLine(item.author + '  /  Proposal',item.summary);
      if (item.note) addLine(item.reviewer + '  /  Accepted',item.note);
      else addLine('Independent review','Waiting for someone else to check the proposal.');
    }
    for (const event of [...current.past,...current.history].filter(e => e.task === id).reverse()) {
      addLine(event.actor,activityLine(event));
    }
    content.append(button('continue','See this group',()=>{taskSheet(record.parent);dialog.querySelector('#close').focus();}));
  }
  dialog.scrollTop = 0;
  if (!dialog.open) dialog.showModal();
}
dialog.querySelector('#close').onclick = () => dialog.close();
dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });

current = snapshot(0);
enterGalaxy(document.querySelector('main'),current);
const atlas = document.querySelector('#live-galaxy');
const links = atlas.querySelector('.lg-links');
const counter = atlas.querySelector('.lg-state');
const next = button('tour-next','',()=>{
  if (!render) return;
  if (frameNumber === 3) { window.location.reload(); return; }
  const closeIdeas = atlas.querySelector('.lg-return-view:not([hidden]) .return-close');
  closeIdeas?.click();
  const followLatest = atlas.querySelector('.lg-follow');
  if (followLatest.getAttribute('aria-pressed') === 'false') followLatest.click();
  atlas.querySelector('[data-stream=here]').click();
  current = snapshot(++frameNumber);
  render(current);
  atlas.querySelector('.lg-flow').scrollTop = 0;
  updateTour();
});
function updateTour() {
  counter.textContent = 'Replay ' + (frameNumber + 1) + '/4';
  counter.title = 'Offline tour with a fictional crew';
  next.textContent = frameNumber === 3 ? 'Restart' : 'Next  →';
  next.title = ['Reveal the proposal','Reveal the review','Hear from the crew','Restart the replay'][frameNumber];
}
links.setAttribute('aria-label','Night market tour');
links.replaceChildren(button('tour-help','Guide',guide),next);
atlas.querySelector('h1').textContent = 'Night market';
atlas.setAttribute('aria-label','Night market offline replay');
atlas.addEventListener('click',event=>{
  const anchor = event.target.closest('a');
  if (!anchor) return;
  event.preventDefault();
  const match = /^#task-(\d+)$/.exec(anchor.hash);
  if (match) taskSheet(Number(match[1]));
  else guide();
});
updateTour();
