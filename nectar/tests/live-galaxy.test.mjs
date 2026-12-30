// From the project root, run node --test nectar/tests/live-galaxy.test.mjs.
// Every snapshot, browser preference and network response is synthetic.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {
  galaxyIndex, ideaReturnView, returnOutcomes, activityLine, resultByline,
  starHome, dustHome, satellites
} from '../../hive/hiveapp/assets/progress-model.js';
import {ideaSelectionKey, decodeIdeaSelection, ideaPreferences, writePreference} from '../../hive/hiveapp/assets/live-return.js';
import {liveChanges} from '../../hive/hiveapp/assets/live-galaxy.js';
import {separateMarkers} from '../../hive/hiveapp/assets/live-sky.js';

const task = (id, fields = {}) => ({id, parent:1, title:'Task ' + id, state:'open', ...fields});
const event = (id, task, action = 'claimed') => ({id, task, actor:'maker', action});
const viewer = {member:'test-account',viewerKey:'synthetic-scope',goal:1};
const snapshot = () => ({
  ...viewer, revision:12,
  tasks:[
    task(1,{parent:null}), task(2,{title:'Check the hinge',state:'group',project:'Shelter'}),
    task(3,{parent:2,title:'Test the spring',owner:'guide',state:'done'}),
    task(4,{branch:3,parent:5,title:'Alternative repair',criteria:'Hold for a minute',state:'review'}),
    task(5,{source:{task:3},reuse:7,title:'Install the door'}),
    task(6,{hidden:true,title:'Unavailable sample'}), task(7,{archived:true}),
    task(8,{parent:7}), task(9,{branch:6})
  ],
  past:[event(2,2),event(3,3),event(4,4,'short copy')],
  history:[event(4,4,'wrote “A repair is possible”'), event(5,3),event(6,3),event(7,4),
    event(8,5), event(9,6), event(10,7), event(11,1),event(12,99)],
  findings:[
    {id:7,task:3,submittedStep:5,reviewStep:6,decision:'accepted',summary:'No rust',reviewer:'checker',note:'Looks sound'},
    {id:8,task:4,submittedStep:7,decision:'pending',summary:'Trial fit'},
    {id:9,task:7,submittedStep:10,decision:'pending',summary:'Archived finding'}
  ],
  connections:[{task_id:5,result_id:7},{task_id:8,result_id:9}]
});

test('one visible index feeds the map, activity and findings without merging reused work', () => {
  const data = snapshot(), before = structuredClone(data);
  const index = galaxyIndex(data);
  assert.deepEqual(index.groups.map(g => g.id),[5,2,8,9]);
  const idea = index.byTask.get(3);
  assert.equal(idea,index.byTask.get(4));
  assert.deepEqual(idea.tasks.map(t => t.id),[2,3,4]);
  assert.deepEqual(idea.events.map(e => e.id),[7,6,5,4,3,2]);
  assert.equal(activityLine(index.events.get(4)),'A repair is possible');
  assert.equal(activityLine({delta:{message:'  Keep my words. '},action:'fallback'}),'Keep my words.');
  assert.deepEqual([...index.results],[[5,'No rust'],[6,'Looks sound'],[7,'Trial fit']]);
  assert.deepEqual(index.links,[[5,3]]);
  assert.equal(index.events.size,7);
  for (const id of [1,6,7,99]) assert.equal(index.byTask.has(id),false);
  assert.deepEqual(data,before);
});

test('stage rings and the header count the same active non-group tasks as the Board', () => {
  const parents = Array.from({length:12},(_,i) => task(i+2,{state:'group'}));
  const children = Array.from({length:40},(_,i) => task(i+14,{
    parent:i%12+2, state:['open','working','review','done'][Math.floor(i/12)]
  }));
  const index = galaxyIndex({goal:1,tasks:[
    task(1,{state:'group'}),...parents,...children,task(54,{parent:2,archived:true}),task(55,{hidden:true})
  ]});
  assert.equal(index.groups.length,12);
  assert.equal(index.total,40);
  assert.equal(index.byTask.get(2).total,4);
  assert.deepEqual(index.byTask.get(2).counts,{open:1,working:1,review:1,done:1});
  assert.equal(index.groups.reduce((n,group) => n + group.total,0),index.total);
});

test('deep chains and circular branches resolve consistently, including reordered snapshots', () => {
  const tasks = Array.from({length:4000},(_,i) => task(i+2,{branch:i+3}));
  tasks.at(-1).branch = 4000;
  for (const list of [tasks,[...tasks].reverse()]) {
    const {groups} = galaxyIndex({goal:1,tasks:list});
    assert.equal(groups.length,1);
    assert.equal(groups[0].id,4000);
    assert.equal(groups[0].tasks[0].id,4000);
    assert.equal(groups[0].tasks.length,4000);
  }
  assert.deepEqual(galaxyIndex({goal:1,tasks:[]}).groups,[]);
});

test('positions stay deterministic and finite across reordering and larger task IDs', () => {
  const ids = [2,17,2 ** 32 + 2,Number.MAX_SAFE_INTEGER];
  const positions = ids.map(starHome);
  assert.deepEqual([...ids].reverse().map(starHome).reverse(),positions);
  assert.notDeepEqual(positions[0],positions[2]);
  for (const id of ids) {
    for (const point of [starHome(id),dustHome(id),satellites(2,id)]) assert.ok(point.every(Number.isFinite));
    assert.ok(Math.hypot(...satellites(2,id)) < 0.06);
  }
});

test('narrow overview separates neighbouring rings, keeps focus and respects the display offset limit', () => {
  const markers = [2,3,4].map(id => ({g:{id},p:{x:127+id,y:198-id*6}}));
  const copy = structuredClone(markers);
  separateMarkers(markers,2,390,320,1);
  assert.deepEqual(markers[0],copy[0]);
  const distance = (a,b) => Math.hypot(a.p.x-b.p.x,a.p.y-b.p.y);
  for (const [i,row] of markers.entries()) {
    assert.ok(distance(row,copy[i]) <= 34.01);
    if (i) assert.ok(distance(row,markers[0]) > 25);
  }
  assert.ok(distance(markers[1],markers[2]) > 20);
  const corners = [{g:{id:5},p:{x:140,y:26}},{g:{id:6},p:{x:200,y:127}}];
  separateMarkers(corners,2,320,165,1);
  assert.ok(corners[0].p.y >= 36);
  assert.ok(corners[1].p.y <= 165-58);
  const reverse = structuredClone(copy).reverse();
  separateMarkers(reverse,2,390,320,1);
  assert.deepEqual(reverse.reverse(),markers);
  for (const [width,zoom] of [[1050,1],[390,3]]) {
    const untouched = structuredClone(copy);
    separateMarkers(untouched,2,width,320,zoom);
    assert.deepEqual(untouched,copy);
  }
});

test('first visits, missing follows, exact task references and abbreviated history stay distinct', () => {
  const data = snapshot(), index = galaxyIndex(data), cache = new Map();
  const view = options => ideaReturnView(data,options,index,cache);
  const first = view({selected:[3,4,6,6,7,0]});
  assert.equal(first.followedCount,1);
  assert.equal(first.rows[0].group.id,2);
  assert.equal(first.rows[0].updates.length,0);
  assert.deepEqual(first.unavailable,[6,7]);
  assert.equal(view({changedOnly:true}).rows.length,0);
  assert.equal(view({query:'Unavailable sample'}).rows.length,0);
  assert.equal(view({query:'Archived finding'}).rows.length,0);
  assert.equal(view({query:'#30'}).rows.length,0);
  assert.equal(view({query:'GUIDE  #4 shelter minute checker rust repair'}).rows[0].group.id,2);
  assert.equal(view({query:'#5 #3'}).rows.length,0);
  const tracked = view({selected:[3],followedOnly:true,since:2});
  assert.equal(tracked.rows.length,1);
  assert.equal(tracked.rows[0].gap,1);
  assert.deepEqual(tracked.rows[0].updates.map(e => e.id),[7,6,5,4,3]);
  assert.deepEqual(view({since:7,changedOnly:true}).rows.map(row => row.group.id),[5]);
  assert.equal(view({since:8,changedOnly:true}).rows.length,0);
  assert.equal(view({since:0,changedOnly:true}).rows.length,2);
});

test('show all fresh review decisions, the latest older outcome and pending work in creation order', () => {
  const group = {records:[
    {id:1,decision:'accepted',reviewed:'2025-01-04',reviewStep:13},
    {id:2,decision:'changes',reviewed:'2025-01-03',reviewStep:12},
    {id:3,decision:'accepted',reviewed:'2025-01-02',reviewStep:6},
    {id:4,decision:'pending',created:'2025-01-04'},
    {id:5,decision:'pending',created:'2025-01-03'}
  ]};
  assert.deepEqual(returnOutcomes(group,10).reviews.map(r => r.id),[1,2]);
  assert.deepEqual(returnOutcomes(group,13).reviews.map(r => r.id),[1]);
  assert.deepEqual(returnOutcomes(group).reviews.map(r => r.id),[1]);
  assert.deepEqual(returnOutcomes(group).pending.map(r => r.id),[4,5]);
  assert.equal(resultByline({author:'test',outsideCredit:'visitor'}),'Unverified credit “visitor” · Imported by test');
});

function memoryStore() {
  const values = new Map();
  return {
    values,
    getItem:key => values.get(key) ?? null,
    setItem:(key,value) => values.set(key,String(value))
  };
}

test('storage is account and workspace scoped, validating cursors and following only positive integer IDs', () => {
  const key = ideaSelectionKey(viewer);
  assert.ok(!key.includes(viewer.member));
  assert.notEqual(key,ideaSelectionKey({...viewer,viewerKey:'other'}));
  assert.notEqual(key,ideaSelectionKey({...viewer,goal:2}));
  for (const field of ['member','viewerKey','goal']) assert.equal(ideaSelectionKey({...viewer,[field]:null}),null);
  for (const raw of [null,'','invalid','{}','[0,null,-1,1.3,"3",false]']) assert.deepEqual(decodeIdeaSelection(raw),[]);
  assert.deepEqual(decodeIdeaSelection('[3,3,8]'),[3,8]);
  const store = memoryStore();
  for (const value of ['-1','1.5','x','1e3','9007199254740992',' 4']) {
    store.setItem(key+'.through',value);
    assert.equal(ideaPreferences(viewer,store).since,null);
  }
  store.setItem(key+'.through','0');
  assert.equal(ideaPreferences(viewer,store).since,0);
  assert.equal(ideaPreferences({...viewer,viewerKey:'other'},store).since,null);
});

test('an older tab can follow a different idea without losing newer choices or rolling back another check-in', () => {
  const store = memoryStore();
  const old = ideaPreferences(viewer,store), current = ideaPreferences(viewer,store);
  old.setFollow([2,3],true);
  current.setFollow([5],true);
  old.setFollow([8],true);
  current.sync();
  assert.deepEqual([...current.selected],[2,5,8]);
  current.setFollow([5,2],false);
  old.setFollow([9],true);
  assert.deepEqual([...old.selected],[8,9]);
  assert.equal(current.acknowledge(12),true);
  assert.equal(old.acknowledge(8),true);
  assert.equal(old.since,12);
  assert.equal(ideaPreferences(viewer,store).since,12);
  assert.equal(old.acknowledge(-1),false);
  assert.deepEqual([...store.values.values()],['[8,9]','12']);
});

test('simultaneous follows and check-ins share the account lock and cannot replay a failed change', async () => {
  const store = memoryStore(), scope = ideaSelectionKey(viewer);
  const a = ideaPreferences(viewer,store), b = ideaPreferences(viewer,store);
  let queue = Promise.resolve(), attempts = 0;
  const locks = {request(key,run) {
    assert.equal(key,scope);
    return queue = queue.then(run);
  }};
  await Promise.all([
    writePreference(scope,() => a.setFollow([2],true),locks),
    writePreference(scope,() => b.setFollow([5],true),locks),
    writePreference(scope,() => b.acknowledge(12),locks),
    writePreference(scope,() => a.acknowledge(8),locks)
  ]);
  a.sync();
  assert.deepEqual([...a.selected],[2,5]);
  assert.equal(a.since,12);
  await assert.rejects(writePreference(scope,() => { attempts++; throw Error('failed'); },locks),/failed/);
  assert.equal(attempts,1);
  const denied = {request() { throw Error('blocked'); }};
  assert.equal(await writePreference(scope,() => 5,denied),5);
  assert.equal(await writePreference(scope,() => 5,null),5);
});

test('a visit is explicit and bounded by the snapshot that was open', () => {
  const store = memoryStore(), prefs = ideaPreferences(viewer,store);
  const opened = snapshot();
  const later = {...opened, revision:13, history:[...opened.history,event(13,2)]};
  ideaReturnView(later,{query:'door'});
  assert.equal(store.values.size,0);
  prefs.acknowledge(opened.revision);
  const changed = ideaReturnView(later,{since:prefs.since,changedOnly:true});
  assert.equal(changed.rows.length,1);
  assert.deepEqual(changed.rows[0].updates.map(e => e.id),[13]);
});

test('storage disabled or full keeps in-tab follows and never reports a saved visit', () => {
  const denied = () => { throw Error('unavailable'); };
  for (const store of [null,{getItem:denied,setItem:denied},{...memoryStore(),setItem:denied}]) {
    const prefs = ideaPreferences(viewer,store);
    prefs.setFollow([2],true);
    prefs.setFollow([4],true);
    assert.equal(prefs.persistent,false);
    assert.deepEqual([...prefs.selected],[2,4]);
    assert.equal(prefs.acknowledge(12),false);
    assert.equal(prefs.since,null);
  }
});

// Drive the real poller synchronously with a fake clock and no network.
function poller(t, responses) {
  const queue = new Map(), calls = [], applied = [], states = [];
  let id = 0;
  globalThis.document = Object.assign(new EventTarget(),{hidden:false});
  globalThis.window = new EventTarget();
  t.mock.method(globalThis,'setTimeout',(run,delay) => {
    queue.set(++id,{run,delay});
    return id;
  });
  t.mock.method(globalThis,'clearTimeout',key => queue.delete(key));
  t.mock.method(globalThis,'fetch',async (url,options) => {
    calls.push({url,options});
    const response = await responses.shift();
    if (response instanceof Error) throw response;
    return 'status' in response ? response : {ok:true,status:200,json:async () => response};
  });
  const stop = liveChanges({...viewer,revision:12,interval:100,apply:s => applied.push(s),status:s => states.push(s)});
  t.after(() => {
    stop();
    delete globalThis.document;
    delete globalThis.window;
  });
  const tick = (delay = 0) => {
    assert.equal(queue.size,1);
    const [key,job] = queue.entries().next().value;
    assert.equal(job.delay,delay);
    queue.delete(key);
    return job.run();
  };
  return {calls,applied,states,tick,stop,queue};
}

test('revision checks skip unchanged boards, reject incomplete snapshots and retry with backoff', async t => {
  const same = {...viewer,revision:12}, changed = {...viewer,revision:13};
  const valid = {...snapshot(),revision:14};
  const {tick,calls,applied,states,queue,stop} = poller(t,[
    same,new Error('offline'),changed,snapshot(),changed,{...valid,history:null},changed,valid,{...viewer,revision:14}
  ]);
  await tick();
  assert.equal(calls.length,1);
  await tick(100);
  await tick(200);
  await tick(400);
  assert.equal(applied.length,0);
  await tick(800);
  await tick(100);
  assert.deepEqual(applied,[valid]);
  assert.deepEqual(states,['live','retry','refresh','retry','refresh','retry','refresh','live','live']);
  assert.equal(calls[3].url,'/progress/data/?goal=1');
  for (const {options} of calls) {
    assert.equal(options.cache,'no-store');
    assert.equal(options.mode,'same-origin');
    assert.equal(options.credentials,'same-origin');
    assert.equal(options.redirect,'manual');
  }
  stop();
  assert.equal(queue.size,0);
});

test('a hidden tab aborts a pending request, ignores late data and refreshes on its return', async t => {
  let finish;
  const late = new Promise(resolve => { finish = resolve; });
  const {tick,calls,applied,states,queue} = poller(t,[late,{...viewer,revision:12}]);
  const pending = tick();
  document.hidden = true;
  document.dispatchEvent(new Event('visibilitychange'));
  assert.equal(calls[0].options.signal.aborted,true);
  finish({...viewer,revision:13});
  await pending;
  assert.equal(queue.size,0);
  document.hidden = false;
  document.dispatchEvent(new Event('visibilitychange'));
  await tick();
  assert.equal(calls.length,2);
  assert.deepEqual(states,['paused','live']);
  assert.deepEqual(applied,[]);
});

for (const [label,responses] of [
  ['a missing member',[{revision:12,viewerKey:viewer.viewerKey}]],
  ['a missing account key',[{revision:12,member:viewer.member}]],
  ['an account switch without a revision change',[{...viewer,revision:12,member:'other'}]],
  ['an installation switch',[{...viewer,revision:12,viewerKey:'other'}]],
  ['a snapshot for a different member',[{...viewer,revision:13},{...snapshot(),revision:13,member:'other'}]],
  ['a snapshot for a different workspace',[{...viewer,revision:13},{...snapshot(),revision:13,goal:2}]],
  ['a redirect to sign in',[{status:0,type:'opaqueredirect'}]],
  ['an expired session',[{status:401}]],
  ['a suspended account',[{status:403}]]
]) {
  test('the poller clears the view after ' + label, async t => {
    const {tick,applied,states,queue} = poller(t,responses);
    await tick();
    assert.equal(states.at(-1),'signin');
    assert.equal(applied.length,0);
    window.dispatchEvent(new Event('online'));
    assert.equal(queue.size,0);
  });
}
