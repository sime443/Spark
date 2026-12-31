import {constellation} from './constellation.js';
import {graph,kinship,chimera} from './lineage.js';
import {imageField, pastedMedia, previewImages, catchUpCards, catchUpPanel} from './collaboration.js';
import {indexTasks, recordedSteps, stages, tasksAt, acceptedWork, solutionLine, solutionSource, isDarkStandard, relevantSolutions} from '/assets/progress-model.js';
import {core, positionNodes} from './hive-core.js';

const states = ['open','working','review','done'];
const h = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const glyphs = {
  memory:'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M8 4v16M11 9h6M11 13h4',
  agents:'M10 3v3h4V3m-2 3v2M5 8h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2M8 13v2m8-2v2M1 12v4m22-4v4',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5',
  chat:'M20 14a4 4 0 0 1-4 4H9l-5 3v-4a4 4 0 0 1-2-3V8a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z M7 9h8 M7 13h5',
  clip:'M20 11 11 20a6 6 0 0 1-8-9l9-9a4 4 0 0 1 6 6L9 17a2 2 0 0 1-3-3l8-8',
  link:'M10 13a5 5 0 0 0 7 0l3-3a5 5 0 1 0-7-7l-2 2 M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
  history:'M3 5v5h5 M3 10a9 9 0 1 1 2 8 M12 7v5l3 2',
  more:'M5 11a1 1 0 1 1-.01 0 M12 11a1 1 0 1 1-.01 0 M19 11a1 1 0 1 1-.01 0',
  fork:'M6 4a2 2 0 1 1-4 0 2 2 0 1 1 4 0M22 4a2 2 0 1 1-4 0 2 2 0 1 1 4 0M14 20a2 2 0 1 1-4 0 2 2 0 1 1 4 0M4 6v2c0 5 8 2 8 8v2M20 6v2c0 5-8 2-8 8',
  invite:'M15 20v-1a6 6 0 0 0-12 0v1M9 4a4 4 0 1 0 0 8 4 4 0 1 0 0-8M19 6v8M15 10h8',
  solutions:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  design:'M3 4h7v7H3z M14 4h7v7h-7z M3 15h7v6H3z M14 15h7v6h-7z',
  eye:'M2 12Q12 -3 22 12Q12 27 2 12Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  map:'M12 8a4 4 0 1 1-.01 0M3 9a9.5 9.5 0 0 1 17-2M21 15a9.5 9.5 0 0 1-17 2M1 12a2 2 0 1 1 4 0 2 2 0 1 1-4 0M19 11a2 2 0 1 1 4 0 2 2 0 1 1-4 0',
  path:'M6 3a2 2 0 1 0 0 4 2 2 0 1 0 0-4M18 17a2 2 0 1 0 0 4 2 2 0 1 0 0-4M8 5h8a3.5 3.5 0 1 1 0 7H8a3.5 3.5 0 1 0 0 7h8',
  board:'M3 4h7v16H3z M14 4h7v10h-7z', play:'M7 4v16l12-8z', pause:'M8 5v14m8-14v14',
  pulse:'M2 12h5l3-8 4 16 3-8h5', add:'M12 5v14M5 12h14', arrow:'M5 19 19 5M6 5h13v13',
  box:'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5M12 12v10', down:'m6 9 6 6 6-6',
  check:'m4 12 5 5L20 6', close:'M6 6 18 18M6 18 18 6',
  list:'M8 5h13M8 12h13M8 19h13M3 5h.2M3 12h.2M3 19h.2',
};
const icon = k => '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8"><path d="'+glyphs[k]+'"/></svg>';
const badge = task => '<span class="ws-tag '+task.state+'"><i></i>'+stages[task.state].label+'</span>';
const taskURL = id => '/tasks/'+Number(id)+'/';
const title = goal => goal?.title || 'Workspace';
const timeLabel = at => new Date(at).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
const getDoc = html => new DOMParser().parseFromString(html, 'text/html');

export function mountWorkspace(main, initial) {
  const owner=main.querySelector('#hive-progress')?.dataset.owner==='yes';
  const plannerURL = main.querySelector('#project-planner')?.getAttribute('href');
  const box = document.createElement('div');
  box.id = 'workspace';
  const identity=document.querySelector('.nav-end span');
  const user=identity.dataset.handle || identity.textContent.trim();
  // Assignment labels come from the authenticated team list. An avatar
  // is presentation only and never grants a contributor permission.
  const aiMembers=new Set();
  const avatarClass=name=>aiMembers.has(name)?'ai':'human';
  const person=name=>name;
  // Keep the outside alias separate from every local identity and permission check.
  const resultByline=f=>f.outsideCredit
    ? 'Unverified credit “'+f.outsideCredit+'” · Imported by '+person(f.author)
    : person(f.author);
  const creditedSummary=f=>f.outsideCredit ? resultByline(f)+'\n'+f.summary : f.summary;
  const actionText=text=>text.replace(/^added 1 smaller tasks$/, 'added a task');
  const reviewQueue=':review'; // A colon cannot be part of a member's handle.
  const assignment=t=>!t.archived && t.state==='review' && t.owner!==user;
  let who='', project='';
  function matches(t) {
    if(project && t.project!==project)return false;
    if(who===reviewQueue) return assignment(t);
    return !who || t.owner===who;
  }
  const $ = sel => box.querySelector(sel);
  const preferred = initial.focus && initial.focus !== initial.goal ? initial.focus : initial.tasks.findLast(assignment)?.id || initial.tasks.find(t=>!t.archived && t.owner===user && t.state==='working')?.id;
  let watching = new URL(location.href).searchParams.get('watch')==='1';
  const query=new URL(location.href).searchParams;
  let pathIndex=Math.max(0,Number.parseInt(query.get('path'),10)-1||0);
  let live=initial, selected=preferred, filter='';
  const view=query.get('view')==='design'?'solutions':query.get('view');
  let mode=watching?'map':query.has('path')?'path':['board','solutions','task'].includes(view)?view:'map';
  let replay, step, timer, displayed, visible, tree, detailsRequest, syncRequest, saving = false;
  const drafts = new Map();
  const assistantControls=scope=>['memory','agents'].map(kind=>
    '<button type="button" class="quiet" data-spark-tools="'+kind+'" data-scope="'+scope+'" aria-haspopup="dialog">'+
    icon(kind)+(kind==='memory'?'Memory':'Agents')+'</button>').join('');
  const design = '<div class="ws-heading"><div class="ws-title"><div class="ws-meta"><span id="ws-live" role="status"></span> </div>'+
    '<h1 id="ws-title"></h1><a class="spark-galaxy-link" href="/?galaxy=live">'+icon('map')+'Live Galaxy</a></div><div class="ws-tools">'+
    '<div class="ws-assist" role="group" aria-label="Workspace tools">'+
    '<button type="button" class="quiet" data-spark-tools="room" aria-haspopup="dialog">'+icon('chat')+'Colab</button>'+
    assistantControls('workspace')+'</div>'+
    '<button class="outline" id="ws-watch" title="Watch live changes"></button>'+
    (plannerURL ? '<button class="outline" id="ws-plan">'+icon('fork')+' Plan project</button>' : '')+
    '<button id="ws-add">'+icon('add')+' Add task</button></div></div>'+
    '<section id="ws-welcome" aria-labelledby="first-title" hidden>'+
      '<div class="welcome-copy"><div class="eyebrow">Your workshop</div>'+
      '<h2 id="first-title">What are we making?</h2>'+
      '<p>Got a job in mind? Add it here so someone can pick it up. Still figuring it out? <button type="button" class="quiet" data-spark-tools="room" aria-haspopup="dialog">Ask in Colab</button>, the group chat.</p>'+
      '<div class="welcome-actions">'+
        '<button type="button" data-first-task>'+icon('add')+' Add first task</button>'+
        (owner?'<button type="button" class="outline" data-invite>'+icon('invite')+' Invite a teammate</button>':'')+
      '</div><button type="button" class="quiet" data-first-guide aria-haspopup="dialog">How to use Spark</button></div>'+
      '<div class="welcome-sky"><canvas data-sky aria-hidden="true"></canvas></div></section>'+
    '<div class="ws-people" role="group" aria-label="Work by contributor"></div><div class="ws-layout"><div class="ws-left">'+
    '<div class="ws-stage"><div class="ws-bar"><div class="ws-modes"><button data-mode="map">'+icon('map')+' Galaxy</button>'+
    '<button data-mode="board">'+icon('board')+' Board</button><button data-mode="path">'+icon('path')+' Path</button>'+
    '<button data-mode="solutions">'+icon('solutions')+' Solutions</button></div>'+
    '<div class="ws-totals"></div></div>'+
    '<div id="map-switch"><button data-mode="map">Galaxy</button><button data-mode="task">Task map</button><button data-dial>Dial</button><button id="visit-toggle" aria-controls="visit-panel" aria-expanded="false" hidden></button><small></small></div>'+
    '<div id="visit-panel" hidden><div id="visit-body" aria-live="polite"></div><div class="visit-nav">'+
    '<button data-visit-step="-1" aria-label="Previous changed task">'+icon('arrow').replace('<svg ','<svg class="back-arrow" ')+'</button>'+
    '<button data-visit-step="1" aria-label="Next changed task">'+icon('arrow')+'</button>'+
    '<button data-visit-close aria-label="Close change summary">'+icon('close')+'</button></div></div>'+
    '<div id="family-nav" role="group" aria-label="Related branches" hidden></div>'+
    '<div id="space-map" hidden></div><div id="task-map" hidden></div><div id="ws-library" hidden></div>'+
    '<div class="ws-canvas">'+core()+'<div class="ws-nodes"></div><button id="ws-motion" type="button" aria-label="Toggle map motion"></button></div>'+
    '<div id="spark-path" hidden></div><div id="ws-lanes" hidden></div><div class="ws-foot">'+
    '<div class="ws-filter" role="group" aria-label="Filter by status"></div></div></div>'+
    '<div id="ws-focus" aria-live="polite" hidden></div><div class="ws-log"><div class="ws-bar"><h2>'+icon('pulse')+' Activity</h2><button class="outline" id="ws-replay"></button></div>'+
    '<div class="ws-player" hidden><button class="outline" id="ws-play"></button><input type="range" min="0" aria-label="Recorded change"><span></span></div>'+
    '<div class="ws-events"></div></div></div>'+
    '<aside id="ws-inspect" tabindex="-1" aria-label="Selected task"><div class="ws-bar"><h2>'+icon('list')+' Task details</h2><button class="quiet" id="ws-zoom">Task map</button><button class="quiet" id="ws-full" title="Task history" aria-label="History">'+icon('history')+'</button><button id="ws-manage" class="quiet" title="Manage task" aria-label="Manage task" aria-haspopup="dialog" hidden>'+icon('more')+'</button></div>'+
    '<button type="button" class="quiet" data-back-map>↑ Back to Galaxy</button><div id="ws-path-note" hidden></div><div class="ws-body"><div id="ws-brief"></div><div id="ws-actions"></div></div></aside></div>'+
    '<div id="ws-notice" hidden role="status"></div><dialog aria-labelledby="ws-dialog-title"><div class="ws-bar"><h2 id="ws-dialog-title"></h2><button aria-label="Close" class="outline" id="ws-close">'+icon('close')+'</button></div><div id="ws-content"></div></dialog>';
  box.innerHTML = design;
  main.prepend(box);
  main.classList.add('workspace-on');
  document.body.classList.add('live-board');
  const dialog = $('dialog');
  const status=$('#ws-live');
  document.querySelector('header .brand')?.after(status);
  const help=document.createElement('button');
  help.type='button';
  help.className='quiet spark-how';
  help.textContent='Help';
  help.setAttribute('aria-haspopup','dialog');
  help.title='How to use Spark';
  help.addEventListener('click',showGuide);
  status.after(help);
  const notify = message => {
    const n = $('#ws-notice');
    n.textContent = message;
    n.hidden = false;
    clearTimeout(n.dismiss);
    n.dismiss = setTimeout(()=>n.hidden=true,2600);
  };
  let edges=[],sort='standard',actorFilter='',trail=[],dial=query.get('map')==='dial';
  const space=$('#space-map');
  const network=constellation(space,(id,jump=true)=>choose(id,jump),id=>{
    if(!id||replay||watching)return;
    enterMode('task');
    $('.ws-stage').scrollIntoView({block:'start'});
  });
  const around=id=>edges.filter(e=>e.from===id||e.to===id);
  function connectionsFor(t){
    const labels={solution:['Used in','Uses'],branch:['Branch','Branched from'],'follow-up':['Follow-up','From'],part:['Includes','Part of']};
    const items=around(t.id);
    if(!items.length&&!trail.length)return '';
    return '<div class="rel-list"><div class="kit-label"><span>Connections · '+items.length+'</span>'+
      (trail.length?'<button class="ws-text" data-back>← Back to #'+trail.at(-1)+'</button>':'')+'</div>'+
      items.map(e=>{
        const out=e.from===t.id,other=tree.byId.get(out?e.to:e.from);
        const reason=e.link?.reason;
        return '<div class="rel-row"><button data-show="'+other.id+'" class="quiet '+other.state+'">'+
          '<span>'+labels[e.kind][out?0:1]+' #'+other.id+' '+icon('arrow')+'</span><b>'+h(other.title)+'</b>'+
          (reason?'<small>'+h(reason)+' · '+h(person(e.link.actor__username))+'</small>':'')+'</button>'+
          (e.result&&solutions.some(f=>f.id===e.result)?'<button class="ws-text" data-result="'+e.result+'">Result #'+e.result+'</button>':'')+
          (e.link&&tree.byId.get(e.to).canLink?'<button class="quiet" data-unlink="'+e.link.id+'" aria-label="Unlink task #'+other.id+'" title="Unlink task #'+other.id+'">'+icon('close')+'</button>':'')+'</div>';
      }).join('')+'</div>';
  }
  async function connectionRequest(id,params){
    const csrfmiddlewaretoken=document.querySelector('.nav-end [name=csrfmiddlewaretoken]').value;
    const response=await request(taskURL(id)+'act/',{method:'POST',body:new URLSearchParams({...params,csrfmiddlewaretoken})});
    if(!response.headers.get('content-type')?.includes('application/json'))throw Error('Refresh Spark and try again.');
    const data=await response.json();
    if(!response.ok)throw Error(data.error||'Could not save this change.');
    return data;
  }
  function linkDialog(taskId,resultId,remove){
    const host=modal(remove?'Remove connection':'Link an existing task');
    const tasks=live.tasks.filter(t=>t.canLink&&(!taskId||t.id===taskId));
    const pool=solutions.filter(f=>!resultId||f.id===resultId);
    const allowed=(t,f)=>t.id!==f.task&&(remove||!edges.some(e=>e.to===t.id&&e.result===f.id));
    const available=tasks.filter(t=>pool.some(f=>allowed(t,f)));
    if(!available.length){host.textContent='No new connections available for the tasks you can edit.';return;}
    host.innerHTML='<form class="connect-form"><label>Task<select name="target"></select></label>'+
      '<label>Accepted solution<select name="solution"></select></label><p class="link-preview"></p>'+
      (remove?'<p>Only this connection will be removed. Both tasks and their reviews will stay.</p>':
      '<label>How did this help?<input required maxlength="180" name="reason" placeholder="We reused the colour palette for the map"></label>'+
      '<label class="link-permission" hidden><input type="checkbox" name="permission"> I have permission to reuse this work across projects.</label>')+
      '<button>'+(remove?'Remove connection':'Connect')+'</button></form>';
    const form=host.querySelector('form'), fields=form.elements;
    for(const t of available)fields.target.add(new Option('#'+t.id+' · '+t.title,t.id));
    const task=()=>available.find(t=>t.id===Number(fields.target.value));
    const result=()=>pool.find(f=>f.id===Number(fields.solution.value));
    const preview=()=>{
      const f=result(),t=task();
      host.querySelector('.link-preview').textContent=creditedSummary(f);
      if(!remove){
        const cross=(f.work.project||'')!==(t.project||'');
        fields.permission.closest('label').hidden=!cross;
        fields.permission.required=cross;
        fields.permission.checked=false;
      }
    };
    fields.target.onchange=()=>{
      fields.solution.replaceChildren(...pool.filter(f=>allowed(task(),f)).map(f=>new Option('#'+f.task+' · '+f.work.title,f.id)));
      preview();
    };
    fields.solution.onchange=preview;
    fields.target.onchange();
    fields.target.disabled=fields.target.length===1;
    fields.solution.disabled=pool.length===1;
    form.onsubmit=async e=>{
      e.preventDefault();
      const button=form.querySelector('button:not([type=button])');button.disabled=true;
      try{
        await connectionRequest(task().id,{action:remove?'disconnect':'connect',result:result().id,link:remove||'',
          reason:fields.reason?.value||'',permission:fields.permission?.checked?'yes':''});
        if(form.isConnected)dialog.close();
        await sync(true,true);
        notify(remove?'Connection removed':'Connected · See both tasks on the map');
      }catch(error){errorIn(form,error.message);button.disabled=false;}
    };
  }
  function updateVotes(hearts){
    live.hearts=hearts;
    for(const button of box.querySelectorAll('[data-heart]')){
      const [count,mine]=hearts[button.dataset.heart]||[0,false];
      button.textContent=(mine?'♥ ':'♡ ')+count;
      button.title=mine?'Remove like':'Like this solution';
      button.setAttribute('aria-label',button.title+' · '+count);
      button.setAttribute('aria-pressed',String(mine));
    }
  }
  async function vote(button){
    const result=button.dataset.heart;
    const f=solutions.find(row=>row.id===Number(result));
    if(!f||button.disabled)return;
    button.disabled=true;
    try{
      const data=await connectionRequest(f.task,{action:live.hearts?.[result]?.[1]?'unlike':'like',result});
      updateVotes(data.hearts);
      if(sort==='hearts'&&libraryMode())renderMatches();
    }catch(error){notify(error.message);}
    finally{button.disabled=false;}
  }
  function creature(f,crew){
    const names=[...crew.members].map(([member,tasks])=>'<div><b>'+h(person(member))+'</b> '+tasks.join(' · ')+'</div>').join('');
    return '<div class="creature">'+chimera(f.id,crew)+'<div><div class="gen-title">Chimera <small>№ '+f.id+'</small></div>'+
      '<details><summary>'+crew.members.size+' contributors · '+crew.work+' accepted '+(crew.work===1?'task':'tasks')+'</summary>'+
      '<div>'+names+'<p>Each contributor adds a pair of wings. Accepted work connected by reuse adds facets. Likes are separate.</p></div></details></div>'+
      '<button class="heart" data-heart="'+f.id+'"></button></div>';
  }
  function filterHistory(){
    for(const li of box.querySelectorAll('.flow-lines li'))li.hidden=Boolean(actorFilter&&li.dataset.actor!==actorFilter);
    for(const b of box.querySelectorAll('button[data-actor]'))b.setAttribute('aria-pressed',String(b.dataset.actor===actorFilter));
  }

  function signal(ok) {
    const n = status;
    n.className = replay ? 'recorded' : ok ? 'connected' : 'offline';
    n.textContent = replay ? 'Replay' : ok ? 'Live' : 'Reconnecting';
    if (ok) n.title = 'Last checked '+timeLabel(Date.now());
  }
  function setFocus() {
    const url = new URL(location.href);
    for(const key of ['goal','scene','view'])url.searchParams.delete(key);
    if(mode==='path')url.searchParams.set('path',String(pathIndex+1));
    else url.searchParams.delete('path');
    if(!['map','path'].includes(mode))url.searchParams.set('view',mode);
    if (selected && selected!==live.goal) url.searchParams.set('focus',selected);
    else url.searchParams.delete('focus');
    if (watching) url.searchParams.set('watch','1');
    else url.searchParams.delete('watch');
    if(dial)url.searchParams.set('map','dial');else url.searchParams.delete('map');
    url.hash = '';
    history.replaceState(null,'',url);
  }
  function choose(id, jump=false, back=false) {
    if (saving || !tree.byId.has(id)) return;
    if (replay) pause();
    if(mode==='path'||libraryMode())mode='map';
    const t = tree.byId.get(id);
    if(project && project!==t.project)project='';
    if(!matches(t))who='';
    if(filter && filter!==t.state) filter='';
    if(id!==selected){
      if(mode==='task'&&selected&&!back)trail=[...trail.slice(-15),selected];
      actorFilter='';
    }
    selected = id;
    if (!replay) setFocus();
    draw();
    inspect();
    if(mode==='task'&&$('.ws-stage').getBoundingClientRect().top<-150)$('#map-switch').scrollIntoView({block:'start'});
    if(jump && !watching && mode!=='task' && matchMedia('(max-width: 1000px)').matches) {
      $('#ws-inspect').focus({preventScroll:true});
      $('#ws-inspect').scrollIntoView({block:'start'});
    }
  }
  function branchesOf(id) {
    return displayed.filter(t=>t.branch===id && !t.archived);
  }
  function family(task){
    if(!task || task.archived)return null;
    const root=task.branch?tree.byId.get(task.branch):task;
    if(!root || root.archived)return null;
    const arms=branchesOf(root.id);
    return arms.length?{root,arms}:null;
  }
  function forkBadge(t){
    const count=branchesOf(t.id).length;
    if(!count&&!t.branch)return '';
    const label=count?count+' branch'+(count===1?'':'es'):'Branch of #'+t.branch;
    return '<span class="fork-badge" title="'+label+'" aria-label="'+label+'">'+icon('fork')+(count||'#'+t.branch)+'</span>';
  }
  function drawFamily(){
    const row=$('#family-nav');
    const group=family(tree.byId.get(selected));
    row.hidden=!group||mode!=='map'||watching||Boolean(replay);
    if(row.hidden){row.replaceChildren();return;}
    const link=t=>'<button class="'+t.state+'" data-show="'+t.id+'" aria-pressed="'+(t.id===selected)+'" title="'+h(t.title)+'">'+
      '<i></i>#'+t.id+'</button>';
    row.innerHTML='<span>'+icon('fork')+' Branches</span>'+link(group.root)+'<span aria-hidden="true">→</span>'+
      group.arms.map(link).join('')+'<button class="ws-text" data-compare>Compare '+icon('arrow')+'</button>';
  }
  function compareBranches(group,t){
    const {root,arms}=group;
    const rootResult=live.findings.findLast(f=>f.task===root.id);
    const add=root.state==='done'?'':'<button class="outline" data-new-arm="'+root.id+'">＋ Branch</button>';
    const card=arm=>{
      const result=live.findings.findLast(f=>f.task===arm.id);
      const note=commentsFor(arm.id).at(-1);
      const owner=arm.owner?person(arm.owner):'Unassigned';
      const text=result?.summary || note?.delta?.message || note?.action;
      return '<button class="branch-option '+arm.state+'" data-show="'+arm.id+'" aria-pressed="'+(arm.id===selected)+'">'+
        '<span class="ws-card-head">'+badge(arm)+'<span class="ws-id">#'+arm.id+'</span></span>'+
        '<strong>'+h(arm.title)+'</strong><span class="branch-owner">'+h(owner)+'</span>'+
        '<small>Done when</small><span>'+h(arm.criteria)+'</span>'+
        (text?'<small>'+(result?'Result · '+h(resultByline(result)):'Latest note')+'</small><span>'+h(text)+'</span>':'')+
        '<b>'+(arm.id===selected?'Selected':'View task '+icon('arrow'))+'</b></button>';
    };
    return '<div class="fork-tree">'+
      '<div class="fork-header"><span>'+icon('fork')+' '+arms.length+(arms.length===1?' branch':' branches')+'</span>'+add+'</div>'+
      '<button class="branch-origin-card '+root.state+'" data-show="'+root.id+'" aria-pressed="'+(t.id===root.id)+'">'+
      '<span class="ws-card-head">'+badge(root)+'<span class="ws-id">#'+root.id+'</span></span>'+
      '<strong>'+h(root.title)+'</strong><span>'+h(person(root.owner)||'Unassigned')+'</span>'+
      (rootResult?'<small>Result</small><span>'+h(creditedSummary(rootResult))+'</span>':'')+'</button>'+
      '<div class="fork-stem" aria-hidden="true"><i></i></div>'+
      '<div class="fork-arms'+(arms.length===1?' single':'')+'">'+arms.map(card).join('')+'</div></div>';
  }
  // A marker belongs to a task, never to a camera position. Keep the two
  // projections and navigation in sync without changing the map's layout.
  let visitOpen=false, marked=new Map();
  // A refresh or a second tab must never consume another member's changes.
  // The map, task cards and Activity use the same explicit read position.
  function newWork(){
    const active=['map','board'].includes(mode)&&!watching&&!replay;
    const ids=new Set(visible.map(t=>t.id));
    const cards=active ? catchUpCards(live).filter(c=>ids.has(c.task.id)) : [];
    marked=new Map(cards.map(c=>[c.task.id,c]));
    const button=$('#visit-toggle'),panel=$('#visit-panel');
    button.hidden=!active;
    button.setAttribute('aria-expanded',String(visitOpen&&active));
    button.innerHTML='<i aria-hidden="true"></i><span>What’s new</span>'+
      (cards.length?'<b>'+cards.length+'</b>':'');
    button.title='Unread changes by others in this view';
    panel.hidden=!active||!visitOpen;
    if(panel.hidden)return;
    for(const b of panel.querySelectorAll('[data-visit-step]')){
      b.hidden=!cards.length;
      b.disabled=cards.length<2;
    }
    if(!cards.length){
      $('#visit-body').textContent=catchUpCards(live).length
        ? 'No unread changes in this view.' : 'You’re all caught up.';
      if(catchUpCards(live).length)$('#visit-body').insertAdjacentHTML('beforeend',' <button type="button" class="ws-text" data-unread>Review all updates</button>');
      return;
    }
    const card=marked.get(selected)||cards[0];
    const {task,events}=card, event=events[0];
    const number=cards.indexOf(card)+1;
    const observer=box.querySelector('.spark-observer-link');
    const description=person(event.actor)+' · '+actionText(event.action);
    $('#visit-body').innerHTML='<div class="visit-time">What’s new · '+number+' / '+cards.length+' · '+h(timeLabel(event.at))+'</div>'+
      '<button class="visit-title" data-visit-task="'+task.id+'" title="Open task activity">#'+task.id+' · '+h(task.title)+'</button>'+
      '<div class="visit-action" title="'+h(description)+'">'+h(description)+'</div>'+
      '<div class="visit-links"><button type="button" data-unread>Review all updates</button><button data-visit-task="'+task.id+'">'+events.length+' change'+(events.length===1?'':'s')+' ↗</button>'+
      (observer?'<a target="_blank" rel="noopener" href="'+h(observer.getAttribute('href'))+'?focus='+task.id+'">Observer ↗</a>':'')+'</div>';
  }
  function stepVisit(dir){
    const cards=[...marked.keys()];
    if(!cards.length)return;
    const at=Math.max(0,cards.indexOf(selected));
    choose(cards[(at+dir+cards.length)%cards.length]);
  }
  function card(t, node, changes) {
    const fresh=marked.has(t.id);
    const peer = !replay && !node && !t.archived && live.peerStages?.[t.id];
    return '<button '+(fresh?'data-visit-new="true" ':'')+'data-task="'+t.id+'" data-parent-branch="'+(t.branch||'')+'" data-state="'+t.state+'" aria-pressed="'+(selected===t.id)+'" title="'+(fresh?'Unread changes · ':'')+h(t.title)+'" class="ws-card '+t.state+(node?' ws-node':'')+(changes.has(t.id)?' changed':'')+'">'+
      '<span class="ws-card-head">'+(fresh?'<span class="visit-sr">Unread changes</span>':'')+badge(t)+forkBadge(t)+'<span class="ws-id">#'+t.id+'</span></span>'+
      '<strong>'+h(t.title)+'</strong><span class="ws-person" title="'+h(person(t.owner)||'Unassigned')+'">'+(t.owner?'<b class="'+(avatarClass(t.owner))+'">'+h(Array.from(t.owner)[0].toUpperCase())+'</b>'+h(person(t.owner)):'Unassigned')+
      (t.source?' · from #'+t.source.task:'')+'</span>'+
      (peer ? '<span class="peer-indicator">'+icon('chat')+h(peer)+'</span>' : '')+'</button>';
  }
  function findTask(){
    const host=modal('Find a task');
    host.innerHTML='<label>Search all projects<input data-task-query type="search" autocomplete="off" placeholder="Title, #number, owner or project"></label>'+
      '<small role="status"></small><div class="task-hits"></div>';
    const input=host.querySelector('input'), list=host.querySelector('.task-hits');
    function update(){
      const q=input.value.trim().toLowerCase();
      const hits=live.tasks.filter(t=>!t.archived && t.state!=='group' &&
        (/^#\d+$/.test(q)?'#'+t.id===q:[t.title,t.owner,t.project,t.criteria].some(value=>value?.toLowerCase().includes(q))));
      host.querySelector('small').textContent=hits.length?hits.length+' matching '+(hits.length===1?'task':'tasks'):'No matching tasks';
      list.innerHTML=hits.slice(0,100).map(t=>'<button type="button" class="quiet" data-task-hit="'+t.id+'"><span class="ws-id">#'+t.id+'</span><span>'+h(title(t))+
        '<small>'+h([t.owner||'Unassigned',t.project].filter(Boolean).join(' · '))+'</small></span>'+badge(t)+'</button>').join('');
      if(hits.length>100)host.querySelector('small').textContent+=' · Showing the first 100. Type more to narrow the list.';
      list.scrollTop=0;
    }
    input.oninput=update;
    input.onkeydown=e=>{
      if(e.key==='Enter'&&!e.isComposing){e.preventDefault();list.firstElementChild?.click();}
      if(e.key==='Escape'){e.preventDefault();dialog.close();}
    };
    list.onclick=e=>{
      const hit=e.target.closest('[data-task-hit]');
      if(!hit||saving)return;
      const task=tree.byId.get(Number(hit.dataset.taskHit));
      if(!task||task.archived||task.state==='group'){update();return;}
      dialog.close();
      choose(task.id,true);
      $('#ws-inspect').focus({preventScroll:true});
    };
    update();
    input.focus();
  }
  function drawPeople(tasks){
    const projects=projectNames();
    if(project && !projects.includes(project))project='';
    const removed=displayed.filter(t=>t.archived).length;
    const scoped=project?tasks.filter(t=>t.project===project):tasks;
    const people=[...new Set([user,...members,...tasks.map(t=>t.owner).filter(Boolean)])];
    const ownerButtons = people.map(name=>{
      const active=scoped.filter(t=>t.owner===name).length;
      return '<button data-owner="'+h(name)+'" aria-pressed="'+(who===name)+'"><span class="ws-avatar '+(avatarClass(name))+'">'+h(Array.from(name)[0].toUpperCase())+'</span><span class="member-name" title="'+h(person(name))+'">'+h(person(name))+'</span>'+(aiMembers.has(name)?'<small>AI</small>':'')+' <b>'+active+'</b></button>';
    });
    $('.ws-people').hidden=watching||Boolean(replay)||mode==='path'||libraryMode()||mode==='task'||box.classList.contains('ws-empty-room');
    const queue=who===reviewQueue?tasks.filter(t=>matches(t)&&(!filter||t.state===filter)):[];
    const index=queue.findIndex(t=>t.id===selected);
    // A teammate may resolve the selection while we read it. Keep the
    // result open and resume after it in task order on the next click.
    const next=queue.length>1 || (queue.length===1 && index<0);
    const position=index<0?queue.length+' left':(index+1)+' / '+queue.length;
    const reviewCount=tasks.filter(t=>assignment(t)&&(!project||t.project===project)).length;
    $('.ws-people').innerHTML='<button type="button" class="outline" aria-haspopup="dialog" aria-keyshortcuts="/" title="Find a task ( / )" data-find-task>'+icon('search')+' Find task</button>'+
      (projects.length?'<select id="target-project" aria-label="Filter by project"><option value="">All projects</option>'+projects.map(p=>'<option '+(project===p?'selected':'')+'>'+h(p)+'</option>').join('')+'</select>':'')+
      '<button data-owner="" aria-pressed="'+(!who)+'">All <b>'+scoped.length+'</b></button>'+ownerButtons.join('')+
      (removed?'<button data-removed>Removed <b>'+removed+'</b></button>':'')+
      '<span class="review-nav"><button data-owner="'+reviewQueue+'" aria-pressed="'+(who===reviewQueue)+'">'+icon('check')+' For my review <b>'+reviewCount+'</b></button>'+
      (next?'<button type="button" class="outline" data-next-review>Next review <b>'+position+'</b></button>':'')+'</span>';
    if(next)$('[data-next-review]').onclick=()=>{
      if(saving)return;
      const following=index<0
        ? displayed.slice(displayed.findIndex(t=>t.id===selected)+1).find(t=>queue.includes(t))
        : queue[index+1];
      choose((following||queue[0]).id,true);
      if(!matchMedia('(max-width: 1000px)').matches)$('[data-next-review]')?.focus({preventScroll:true});
    };
  }

  // Controls and one-use tickets come from the authenticated team page.
  let members=[];
  async function invitations(body) {
    const response=await request('/team/',body?{method:'POST',body}:{});
    if(!response.ok)throw Error();
    const doc=getDoc(await response.text());
    if(doc.querySelector('.nav-end span')?.textContent.trim()!==user)throw Error();
    const section=doc.querySelector('main section:has([name=ticket])');
    const names=[...doc.querySelectorAll('main .team-list strong')].map(n=>n.textContent);
    const labelled=[...doc.querySelectorAll('main .team-list strong:has(+ [data-ai])')];
    aiMembers.clear();
    for(const label of labelled)aiMembers.add(label.textContent);
    if(names.length && JSON.stringify(names)!==JSON.stringify(members)) {
      members=names;
      if(!replay)drawPeople(displayed.filter(t=>!t.archived&&t.state!=='group'));
    }
    return section;
  }
  invitations().catch(()=>{ /* The team page remains available from the header. */ });
  async function showInvites(host,body){
    const waiting=document.createTextNode('Checking invitations…');
    host.replaceChildren(waiting);
    try {
      const section=await invitations(body);
      if(!dialog.open || !waiting.isConnected)return;
      if(!section)throw Error();
      const pane=document.importNode(section,true);
      pane.className='invite-panel';
      pane.querySelector('h2')?.remove();
      for(const form of pane.querySelectorAll('form')) {
        form.addEventListener('submit',e=>{
          e.preventDefault();
          showInvites(host,new URLSearchParams(new FormData(form,e.submitter)));
        });
      }
      const code=pane.querySelector('#issued-code');
      if(code){
        const copy=document.createElement('button');
        copy.type='button';copy.className='outline';copy.textContent='Copy code';
        copy.addEventListener('click',()=>copyText(code.value,copy));
        code.closest('label').after(copy);
      }
      host.replaceChildren(pane);
      if(code)code.focus();
    }catch{
      if(waiting.isConnected)host.textContent='Couldn’t load invitations. Reopen to check before trying again.';
    }
  }
  function invite(){
    if(owner)showInvites(modal('Invite a contributor'));
  }
  dialog.addEventListener('close',()=>{
    if(dialog.open)return;
    const host=$('#ws-content');
    host.querySelector('form[data-command="attach"]')?.clearMedia?.();
    host.replaceChildren();
  });

  function projectNames(){return [...new Set(live.tasks.map(t=>t.project).filter(Boolean))].sort();}
  function sourceFor(task) {
    if(task.branch)return {task:task.branch};
    return task.source || solutionSource(task,solutions);
  }
  function drawDetail() {
    const t=tree.byId.get(selected), host=$('#task-map');
    if(!t){delete host.dataset.timeline;host.textContent='Select a task on the work map.';return;}
    const group=family(t);
    const events=timeline(live).filter(e=>e.task===t.id);
    const own=live.findings.filter(f=>f.task===t.id);
    // Do not restart the timeline animation when a different task changes.
    const key=[t.id,t.state,t.owner,t.archived,events.at(-1)?.id,events.length,trail.at(-1),around(t.id).map(e=>[e.from,e.to,e.link?.id].join(',')).join('|'),
      ...(group?[group.root,...group.arms].map(item=>[item.id,item.state,item.owner,timeline(live).findLast(e=>e.task===item.id)?.id].join('|')):[])].join('/');
    if(host.dataset.timeline===key)return;
    host.dataset.timeline=key;
    const step=states.indexOf(t.state);
    const progress='<ol class="task-progress" aria-label="Task status">'+states.map((k,i)=>
      '<li class="'+k+(i<=step?' reached':'')+'"'+(i===step?' aria-current="step"':'')+'><span></span>'+stages[k].label+'</li>').join('')+'</ol>';
    const head='<div class="focus-map-head"><div class="focus-card '+t.state+'">'+
      '<div class="ws-card-head"><span class="ws-id">#'+t.id+'</span>'+badge(t)+'</div><h3>'+h(t.title)+'</h3>'+
      '<small>'+h(person(t.owner)||'Unassigned')+' · '+own.length+' result'+(own.length===1?'':'s')+'</small></div></div>';
    host.innerHTML=head+progress+(group?compareBranches(group,t):'')+connectionsFor(t)+
      '<div class="kit-label"><span>Task history · #'+t.id+'</span><button class="ws-text" data-history>Evidence '+icon('arrow')+'</button></div>'+
      '<div class="history-actors"><button class="quiet" data-actor="">All changes</button>'+[...new Set(events.map(e=>e.actor))].map(a=>'<button class="quiet" data-actor="'+h(a)+'">'+h(person(a))+'</button>').join('')+'</div>'+
      '<ol class="flow-lines" aria-label="Activity for task #'+t.id+'">'+events.slice().reverse().map(e=>{
        const state=e.delta?.after?.state || t.state;
        const result=own.find(f=>f.id===e.delta?.finding);
        const info=e.delta?.kind==='comment'?e.delta.message:actionText(e.action);
        const detail=result?.reviewStep===e.id?result.note:result&&creditedSummary(result);
        return '<li id="change-'+e.id+'" data-actor="'+h(e.actor)+'" class="'+state+'"><i></i><div><small>'+h(timeLabel(e.at))+'</small><p><b>'+h(person(e.actor))+'</b> '+h(info)+'</p>'+
          (detail?'<p>'+h(detail)+'</p>':'')+
          (e.delta?.target&&tree.byId.has(e.delta.target)?'<button class="ws-text" data-show="'+e.delta.target+'">Open #'+e.delta.target+' '+icon('arrow')+'</button>':'')+
          (result?'<button class="ws-text" data-evidence="'+result.id+'">See evidence '+icon('arrow')+'</button>':'')+'</div></li>';
      }).join('')+'</ol>'+(events.length?'':'<p>New updates will appear here.</p>');
    filterHistory();
  }

  // Accepted work stays in this workspace. Other projects can take a copy
  // explicitly. No private evidence or invitation is included in a CSS export.
  let solutions=[],search='',snippet='theme',libraryKey='';
  const libraryMode=()=>mode==='solutions';
  const hasDesign=f=>isDarkStandard(f)||/\b(design|desing|palette|theme|stylesheet|css)\b/i.test(f.work.title);
  const baseTheme=()=>solutions.find(isDarkStandard);
  const proposal='Proposed Spark standard';
  const proposed=t=>t.criteria.split(/\r?\n/,1)[0].trim()===proposal;
  const standard=f=>isDarkStandard(f)||proposed(f.work);
  function saveFile(name,text,type='text/plain'){
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([text],{type:type+';charset=utf-8'}));
    a.download=name;document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  }
  async function copyText(value,button) {
    try {
      await navigator.clipboard.writeText(value);
      const old=button.textContent;
      button.textContent='Copied';
      setTimeout(()=>{if(button.isConnected)button.textContent=old},1600);
    } catch {
      const field=document.createElement('textarea');
      field.readOnly=true;field.value=value;field.rows=3;
      button.after(field);field.focus();field.select();
      field.addEventListener('blur',()=>field.remove(),{once:true});
    }
  }
  function briefLink(f){
    return '<button class="outline" data-use="'+f.id+'">'+icon('add')+' Use in new task</button>';
  }
  function renderMatches(){
    const tokens=search.toLowerCase().trim().split(/\s+/);
    const crews=new Map(solutions.map(f=>[f.id,kinship(f,edges,solutions)]));
    const matches=solutions.filter(f=>{
      const text=[f.work.title,f.work.project||'',...crews.get(f.id).members.keys(),...around(f.task).map(e=>{
        const other=tree.byId.get(e.from===f.task?e.to:e.from);
        return '#'+other.id+' '+other.title+' '+(e.link?.reason||'');
      }),f.summary,f.author,f.outsideCredit||'',person(f.reviewer),'#'+f.task,standard(f)?'standard':'',isDarkStandard(f)?'theme palette dark mode css black':''].join(' ').toLowerCase();
      return tokens.every(term=>text.includes(term));
    });
    $('#solution-count').textContent=matches.length+' / '+solutions.length;
    $('#solution-list').innerHTML=matches.sort((a,b)=>sort==='hearts'?((live.hearts[b.id]?.[0]||0)-(live.hearts[a.id]?.[0]||0)):sort==='crew'?crews.get(b.id).members.size-crews.get(a.id).members.size:sort==='new'?b.id-a.id:Number(standard(b))-Number(standard(a))).map(f=>{
      const dark=isDarkStandard(f);
      return '<section class="solution-card"><div class="kit-label"><span>'+badge(f.work)+(standard(f)?'<b class="is-standard">Standard</b>':'')+'</span><span>Task #'+f.task+' · Result #'+f.id+'</span></div>'+
        creature(f,crews.get(f.id))+'<h3>'+h(f.work.title)+'</h3>'+
        (dark?'<div class="spark-kit paint-strip" data-theme="dark" aria-label="Black, charcoal and amber theme"><i></i><i></i><i></i><i></i></div>':'')+
        '<p>'+h(f.summary)+'</p><small>'+h(resultByline(f))+' · Accepted by '+h(person(f.reviewer))+'</small>'+
        '<div class="lib-actions">'+briefLink(f)+projectLink(f)+
        '<button class="outline" data-result="'+f.id+'">View solution</button>'+
        (live.tasks.some(t=>t.canLink&&t.id!==f.task)?'<button class="outline" data-link-result="'+f.id+'">Link existing task</button>':'')+
        '<button class="ws-text" data-task="'+f.task+'">Source #'+f.task+' '+icon('arrow')+'</button></div>'+
        (hasDesign(f)?kitPopup():'')+destinationLinks(f)+'</section>';
    }).join('') || '<p class="lib-empty">'+(solutions.length?'No matches. Try a task number, name or keyword.':'Accepted results will appear here after independent review.')+'</p>';
    updateVotes(live.hearts||{});
  }
  function projectLink(f){
    return '<button class="outline" data-project="'+f.id+'">Use in another project '+icon('arrow')+'</button>';
  }
  function destinationLinks(f){
    const related=edges.filter(e=>e.result===f.id||e.to===f.task&&e.kind==='solution');
    if(!related.length)return '';
    return '<div class="target-links"><small>Where it’s used</small>'+related.map(e=>{
      const t=tree.byId.get(e.to===f.task?e.from:e.to);
      return '<button class="ws-text" data-task="'+t.id+'">'+(e.to===f.task?'Uses ':'')+
        (t.project?h(t.project)+' · ':'')+'#'+t.id+' · '+h(t.title)+' · '+stages[t.state].label+'</button>'+
        (e.link?'<small>'+h(e.link.reason)+'</small>':'');
    }).join('')+'</div>';
  }
  function kitPopup(){
    return '<details class="design-popup"><summary>'+icon('design')+' Design snippets <small>HTML + CSS</small></summary><div class="kit-inline"></div></details>';
  }
  async function readSolution(f) {
    const host=modal('Solution · #'+f.task);
    const waiting=document.createTextNode('Loading result…');host.append(waiting);
    try {
      const doc=await taskPage(f.task);
      if(!waiting.isConnected)return;
      const item=doc.querySelector('article#finding-'+f.id);
      if(!item)throw Error();
      const summary=item.querySelector('p').textContent;
      const text=[f.work.title,solutionLine(f),resultByline(f)+' · Accepted by '+person(f.reviewer),'',summary].join('\n');
      host.replaceChildren();addRecord(doc,host,item);
      const gallery=document.createElement('div');host.append(gallery);
      previewImages(doc,gallery,modal,f.id);
      const actions=document.createElement('div');actions.className='lib-actions';
      actions.innerHTML='<button class="outline" type="button">Copy solution</button><button class="outline" type="button">Save .txt</button>'+briefLink(f)+projectLink(f);
      actions.children[0].onclick=e=>copyText(text,e.currentTarget);
      actions.children[1].onclick=()=>saveFile('spark-result-'+f.id+'.txt',text);
      host.append(actions);
      if(hasDesign(f))host.insertAdjacentHTML('beforeend',kitPopup());
    } catch { if(waiting.isConnected)host.textContent='Couldn’t load the accepted result. Try again.'; }
  }
  function suggestSolutions(form,initialSource) {
    if(!solutions.length)return;
    const field=form.elements.piece_title;
    const criteria=form.elements.piece_criteria;
    const list=document.createElement('div');list.className='matches';
    field.closest('label').after(list);
    function refresh(){
      const linked=solutionSource({criteria:criteria.value},solutions);
      if(linked) {
        list.innerHTML='<small>Linked to #'+linked.task+' · '+h(linked.work.title)+'</small><button type="button" class="quiet">Remove link</button>';
        list.querySelector('button').onclick=()=>{
          criteria.value=criteria.value.split(/\r?\n/).filter(line=>line!==solutionLine(linked)).join('\n').replace(/\n+$/,'');
          criteria.dispatchEvent(new Event('input',{bubbles:true}));
        };
        return;
      }
      const hits=relevantSolutions(solutions,field.value);
      list.innerHTML=hits.length?'<small>Already solved?</small>':'';
      for(const f of hits){
        const b=document.createElement('button');b.type='button';b.className='outline';
        b.textContent='Link #'+f.task+' · '+f.work.title;
        b.title=creditedSummary(f);b.onclick=()=>link(f);list.append(b);
      }
    }
    function link(f){
      const next=[criteria.value.trimEnd(),solutionLine(f)].filter(Boolean).join('\n\n');
      if(next.length>criteria.maxLength){errorIn(form,'Shorten the completion check to fit the source link.');return;}
      criteria.value=next;
      criteria.dispatchEvent(new Event('input',{bubbles:true}));
      refresh();
    }
    if(initialSource){
      if(!field.value)field.value=('Apply '+initialSource.work.title).slice(0,160);
      if(!criteria.value)criteria.value='Check that the accepted solution works here and record what changed.';
      if(!drafts.has(form.dataset.draft) && !criteria.value.split('\n').includes(solutionLine(initialSource)))link(initialSource);
    }
    field.addEventListener('input',refresh);criteria.addEventListener('input',refresh);refresh();
  }

  // The reusable examples and the exported CSS share one set of declarations.
  // Read only our two local stylesheets. No project text is executed as markup.
  function kitCSS(){
    const css=[];
    function gather(sheet){
      for(const rule of sheet.cssRules){
        if(rule.styleSheet){gather(rule.styleSheet);continue;}
        const selector=rule.selectorText||'';
        if(selector===':root'||selector===':root[data-theme=dark]'||selector===':root[data-theme="dark"]'){
          const vars=Array.from(rule.style).filter(k=>k.startsWith('--')).map(k=>'  '+k+': '+rule.style.getPropertyValue(k).trim()+';');
          css.push((selector===':root'?'.spark-kit':'.spark-kit[data-theme="dark"]')+' {\n'+vars.join('\n')+'\n}');
        }else if(selector.startsWith('.spark-kit'))css.push(rule.cssText);
      }
    }
    const sheet=Array.from(document.styleSheets).find(s=>s.href?.endsWith('/assets/hive.css'));
    if(!sheet)throw Error('Missing theme stylesheet');
    gather(sheet);
    return css.join('\n\n');
  }
  const examples={
    theme:['Palette','<div class="sk-row"><span class="sk-chip sk-bg">Canvas</span><span class="sk-chip sk-face">Panel</span><span class="sk-chip sk-accent">Accent</span><span class="sk-chip sk-ink">Text</span></div>'],
    actions:['Buttons','<div class="sk-row"><button type="button" class="sk-primary">Accept result</button><button type="button" class="sk-alt">Request changes</button></div>'],
    badges:['Task states','<div class="sk-row">'+states.map(k=>'<span class="sk-tag sk-'+k+'">'+stages[k].label+'</span>').join('')+'</div>'],
    task:['Task card','<div class="sk-card"><span class="sk-tag sk-review">In review</span><strong>Check the new theme</strong><small>Waiting for a second pair of eyes</small></div>'],
    input:['Text field','<label class="sk-label">Task title<input type="text" placeholder="What are we building?"></label>']
  };
  function renderDesign(host){
    if(!host)return;
    const dark=baseTheme();
    const theme=document.documentElement.dataset.theme==='dark'?'dark':'light';
    const markup='<div class="spark-kit" data-theme="'+theme+'">\n  '+examples[snippet][1]+'\n</div>';
    const css=kitCSS();
    host.innerHTML='<div class="kit-choices">'+Object.entries(examples).map(([k,[name]])=>'<button data-snippet="'+k+'" aria-pressed="'+(k===snippet)+'">'+name+'</button>').join('')+'</div>'+
      '<section class="kit-preview">'+markup+'</section>'+
      '<div class="kit-values"></div>'+
      '<div class="lib-actions"><button class="outline" data-copy-html>Copy HTML</button><button class="outline" data-copy-css>Copy CSS</button><button class="outline" data-download>Save spark.css</button><button class="outline" data-example>Save example</button></div>'+
      '<details><summary>View snippet</summary><pre></pre></details>'+
      (dark?'<small>Dark palette · #'+dark.task+' · Accepted by '+h(person(dark.reviewer))+'</small>':'');
    const preview=host.querySelector('.spark-kit');
    const values=getComputedStyle(preview);
    const labels={bg:'Canvas',paper:'Panel',bright:'Card',accent:'Accent',text:'Text',muted:'Muted'};
    for(const [key,name] of Object.entries(labels)){
      const color=values.getPropertyValue('--'+key).trim();
      const swatch=document.createElement('button');swatch.title='Copy '+name+' colour';
      swatch.innerHTML='<i></i><span>'+name+'<small>'+h(color)+'</small></span>';
      swatch.querySelector('i').style.backgroundColor=color;
      swatch.onclick=()=>copyText(color,swatch.querySelector('small'));
      host.querySelector('.kit-values').append(swatch);
    }
    host.querySelector('pre').textContent=markup+'\n\n'+css;
    host.querySelector('[data-copy-css]').onclick=e=>copyText(css,e.currentTarget);
    host.querySelector('[data-copy-html]').onclick=e=>copyText(markup,e.currentTarget);
    host.querySelector('[data-download]').onclick=()=>saveFile('spark.css',css,'text/css');
    host.querySelector('[data-example]').onclick=()=>saveFile('spark-'+snippet+'.html',
      '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Spark · '+examples[snippet][0]+'</title><style>body{margin:0}'+css+'</style><body>'+markup+'</body></html>','text/html');
    for(const button of preview.querySelectorAll('button'))button.onclick=()=>notify('Design preview only');
  }
  function renderLibrary(){
    const host=$('#ws-library');
    const key=mode+'-'+edges.map(e=>e.from+':'+e.to+':'+e.link?.id).join(';')+'-'+solutions.map(f=>f.id).join(',')+'-'+live.tasks.filter(t=>t.reuse&&!t.archived).map(t=>t.id+t.state).join(',');
    if(libraryKey===key)return;
    libraryKey=key;

    host.innerHTML='<div class="kit-label"><span>Project · Accepted work</span><span id="solution-count"></span></div>'+
      '<div class="solution-heading"><h2>Solutions</h2><button class="outline" data-propose>'+icon('add')+' Propose standard</button></div><p>Browse accepted work, see who built on it and vote for your favourites.</p>'+
      '<div class="library-search"><input type="search" aria-label="Search solutions" placeholder="Search solutions, people or #task">'+
      '<select aria-label="Sort solutions"><option value="standard">Standards first</option><option value="hearts">Most liked</option><option value="crew">Most contributors</option><option value="new">Newest</option></select></div>'+
      '<div id="solution-list"></div>';
    const order=host.querySelector('select');order.value=sort;order.onchange=()=>{sort=order.value;renderMatches();};
    const input=host.querySelector('input');input.value=search;
    input.oninput=()=>{search=input.value;renderMatches();};renderMatches();
  }
  box.addEventListener('toggle',e=>{
    if(e.target.matches('details.design-popup') && e.target.open)renderDesign(e.target.querySelector('.kit-inline'));
  },true);
  window.addEventListener('spark:theme',()=>{
    for(const node of box.querySelectorAll('.design-popup[open] .kit-inline'))renderDesign(node);
  });

  function draw(changes=new Set()) {
    const data = replay || live;
    displayed = replay ? tasksAt(data,replay.steps,step) : data.tasks;
    tree = indexTasks(displayed);
    const tasks = displayed.filter(t=>!t.archived && t.state!=='group');
    const first=!tasks.length && !displayed.some(t=>t.archived) && !replay && !watching;
    const wasEmpty=box.classList.contains('ws-empty-room');
    box.classList.toggle('ws-empty-room',first);
    $('#ws-welcome').hidden=!first;
    if(first&&!wasEmpty)$('#ws-welcome canvas').dispatchEvent(new Event('spark:sky',{bubbles:true}));
    if (!tree.byId.has(selected) || (wasEmpty && tasks.length))selected = tasks[0]?.id ?? displayed[0]?.id;
    const goal = data.goals.find(g=>g.id===data.goal);
    const heading = title(goal);
    document.title = heading+' · Spark';
    $('#ws-title').textContent = heading;
    const pathMode=mode==='path',library=libraryMode(),detail=mode==='task';
    solutions=replay?[]:acceptedWork(live).filter(f=>!f.work.archived);
    edges=replay?[]:graph(live,solutions);
    for(const k of ['task','solutions'])$('[data-mode='+k+']').hidden=watching||Boolean(replay);
    $('#ws-library').hidden=!library;
    $('#task-map').hidden=!detail;
    $('#map-switch').hidden=!['task','map','board'].includes(mode)||watching||Boolean(replay);
    $('#map-switch [data-mode=map]').hidden=mode!=='task';
    $('#map-switch [data-mode=task]').hidden=mode==='task'||!selected||selected===live.goal;
    $('#map-switch [data-mode=task]').title='See this task’s connections and history';
    $('#map-switch [data-mode=task]').textContent=selected?'Task map · #'+selected:'Task map';
    $('#map-switch [data-mode=task]').disabled=!tree.byId.has(selected);
    $('#map-switch small').textContent=detail?'':tasks.length+(tasks.length===1?' task':' tasks');
    box.classList.toggle('library-mode',library);
    if(!library)libraryKey='';
    box.classList.toggle('path-mode',pathMode);
    box.classList.toggle('task-mode',detail);
    $('#spark-path').hidden=!pathMode;
    $('[data-mode=path]').hidden=watching||Boolean(replay);
    $('#ws-inspect h2').innerHTML=pathMode?icon('path')+' Milestone':icon('list')+' Task details';
    $('#ws-manage').hidden=pathMode||Boolean(replay)||!$('#ws-manage').onclick;
    $('#ws-zoom').hidden=pathMode||Boolean(replay)||!tree.byId.has(selected);
    $('#ws-zoom').textContent=detail?'All tasks':'Task map';
    $('#ws-path-note').hidden=!pathMode;
    $('.ws-body').hidden=pathMode;
    $('.ws-foot').hidden=pathMode||library||detail;
    box.classList.toggle('watching',watching);
    $('#ws-watch').innerHTML=watching ? icon('list')+' Back to work' : icon('eye')+' Watch';
    $('#ws-watch').setAttribute('aria-pressed',String(watching));
    $('#ws-add').hidden = !goal || Boolean(replay) || watching || first;
    $('#ws-watch').hidden=first;
    $('.ws-assist').hidden=Boolean(replay) || watching;
    if (plannerURL) $('#ws-plan').hidden = !goal || Boolean(replay) || watching;
    $('#ws-inspect').hidden=watching;
    $('#ws-focus').hidden=!watching;
    const total = tasks.length;
    drawPeople(tasks);
    const count = tree.counts.done;
    const pct=total?Math.floor(count/total*100):0;
    $('.ws-totals').innerHTML='<svg class="pct" aria-hidden="true" viewBox="0 0 22 22"><circle cx="11" cy="11" r="8" /><circle class="progress" cx="11" cy="11" r="8" pathLength="100" stroke-dasharray="'+pct+' 100"/></svg><strong>'+count+' / '+total+'</strong> accepted';
    $('.ws-totals').title=pct+'% accepted';
    $('.ws-filter').innerHTML = states.map(k=>'<button class="'+k+'" data-filter="'+k+'" aria-pressed="'+(filter===k)+'"><i></i>'+stages[k].label+' <b>'+tree.counts[k]+'</b></button>').join('');
    if (filter && !tree.counts[filter] && !replay) {
      // Keep the filter until dismissed, even if a teammate claims the last open task.
      $('.ws-filter').title='Click the highlighted status again to show everything';
    }
    visible = tasks.filter(t=>matches(t)&&(!filter||t.state===filter));
    $('#ws-inspect').hidden=watching || library || (!pathMode && !detail && !visible.length && Boolean(who||filter||project));
    $('.ws-layout').classList.toggle('ws-no-match', !watching && $('#ws-inspect').hidden);
    $('.ws-canvas').classList.toggle('no-pins',!visible.length);
    if(mode==='map'){
      const rows=Math.ceil(visible.length/2);
      $('.ws-canvas').classList.toggle('dense',rows>4);
      $('.ws-canvas').classList.toggle('deep',rows>7 && rows<=14);
      $('.ws-canvas').classList.toggle('many',rows>14);
      $('.ws-canvas').style.setProperty('--map-rows',String(rows));
      $('#map-switch small').textContent=(tasks.length===visible.length?'':visible.length+' of ')+tasks.length+(tasks.length===1?' task':' tasks');
    }
    for (const b of box.querySelectorAll('[data-mode]')) b.setAttribute('aria-pressed',String(mode===b.dataset.mode || (detail&&b.closest('.ws-modes')&&b.dataset.mode==='map') || false));
    const spatial=mode==='map'&&!dial&&!replay&&visible.length;
    const vicinity=detail&&around(selected).length>0;
    $('[data-dial]').textContent=dial?'3D map':'Dial';
    $('[data-dial]').hidden=mode!=='map';
    if(!detail && space.parentElement!==$('.ws-stage'))$('#task-map').before(space);
    space.hidden=!spatial&&!vicinity;
    newWork();
    if(spatial)network(visible,edges,selected,false,watching,marked,data.history);
    $('.ws-canvas').hidden = mode!=='map'||Boolean(spatial);
    $('#ws-lanes').hidden = mode!=='board';
    const empty = '<div class="ws-empty">'+(filter||who||project?'<button class="outline" data-filter="">No matches · Clear filter</button>':'No active tasks')+'</div>';
    if(library||detail){
      $('.ws-nodes').replaceChildren();$('#ws-lanes').replaceChildren();
      if(detail){
        drawDetail();
        const head=$('#task-map .focus-map-head');
        if(head && vicinity){
          if(space.parentElement!==head)head.append(space);
          network(tasks,edges,selected,true);
        }else if(!space.isConnected)$('#task-map').before(space);
      }else renderLibrary();
    } else if(pathMode) {
      $('#ws-lanes').replaceChildren();
      $('.ws-nodes').replaceChildren();
      drawPath();
    } else if (mode==='map') {
      $('#ws-lanes').replaceChildren();
      $('.ws-nodes').innerHTML = spatial?'':visible.length ? visible.map(t=>card(t,true,changes)).join('') : empty;
      if(!spatial&&!first)positionNodes(box,visible.some(t=>changes.has(t.id)));
    } else {
      $('.ws-nodes').replaceChildren();
      $('#ws-lanes').innerHTML=visible.length ? states.filter(k=>!filter||filter===k).map(k=>
        '<div class="ws-lane '+k+'"><h3>'+stages[k].label+' · '+visible.filter(t=>t.state===k).length+'</h3>'+
        (visible.filter(t=>t.state===k).map(t=>card(t,false,changes)).join('')||'<small>No tasks</small>')+'</div>').join('') : empty;
    }
    drawFamily();
    drawLog(data);
  }


  // A retrospective is explanatory context. Only the server activity log is a replay.
  function timeline(data){
    return data.past ? data.past.concat(data.history) : data.history;
  }
  function pathSteps(){
    const note=live.milestones || live.history.find(e=>e.delta?.milestones)?.delta.milestones;
    const steps=Array.isArray(note)?note.map(s=>({...s,tasks:[...s.tasks]})):[];
    const linked=new Set(steps.flatMap(s=>s.tasks));
    for(const t of live.tasks) {
      if(t.state==='group'||linked.has(t.id))continue;
      const previous=t.source?.task;
      steps.push({kind:previous?'Follow-up':'Task',label:t.title,note:t.criteria,
        decision:previous?'Opened from the accepted result on task #'+previous+'.':'',
        tasks:previous?[previous,t.id]:[t.id],recorded:true});
    }
    return steps;
  }
  function drawPath() {
    const host=$('#spark-path');
    const steps=pathSteps();
    pathIndex=Math.max(0,Math.min(pathIndex,steps.length-1));
    const key=steps.map(s=>s.label+'-'+s.tasks.join(',')).join('|');
    if(!steps.length){host.textContent='The first task will appear here.';$('#ws-path-note').textContent='Add a task to begin.';return;}
    if(host.dataset.key!==key){
      host.dataset.key=key;
      const x=i=>38+24*Math.sin(i*1.14);
      let d='M'+x(0)+' 32';
      for(let i=1;i<steps.length;i++){
        const mid=i*64;
        d+=' C'+x(i-1)+' '+mid+' '+x(i)+' '+mid+' '+x(i)+' '+(mid+32);
      }
      host.innerHTML='<div class="path-caption"><span>Build path</span><span>'+steps.length+' steps</span></div>'+
        '<div class="path-steps"><svg aria-hidden="true" width="82" height="'+steps.length*64+'" viewBox="0 0 82 '+steps.length*64+'"><path class="path-curve" d="'+d+'"/>'+
        steps.map((s,i)=>'<circle cx="'+x(i)+'" cy="'+(32+64*i)+'" r="5" data-pin="'+i+'"/>').join('')+'</svg>'+
        steps.map((s,i)=>'<button data-step-index="'+i+'"><span class="path-key">'+String(i+1).padStart(2,'0')+'</span><span class="path-name">'+h(s.label)+'</span><span class="path-kind">'+h(s.kind)+'</span>'+icon('arrow')+'</button>').join('')+'</div>';
    }
    for(const b of host.querySelectorAll('[data-step-index]'))b.setAttribute('aria-pressed',String(Number(b.dataset.stepIndex)===pathIndex));
    for(const pin of host.querySelectorAll('[data-pin]'))pin.classList.toggle('picked',Number(pin.dataset.pin)===pathIndex);
    const step=steps[pathIndex];
    const taskIds=new Set(step.tasks);
    const linked=step.tasks.map(id=>tree.byId.get(id)).filter(Boolean);
    const changes=timeline(live).filter(e=>taskIds.has(e.task));
    const card=$('#ws-path-note');
    card.innerHTML='<div class="path-key">STEP '+String(pathIndex+1).padStart(2,'0')+' / '+String(steps.length).padStart(2,'0')+'</div>'+
      '<h3>'+h(step.label)+'</h3><span class="path-type">'+(step.recorded?'Workspace task':'Project notes · Retrospective')+'</span>'+
      '<p>'+h(step.note)+'</p>'+(step.decision?'<h4>'+(step.recorded?'Source':'Decision')+'</h4><p>'+h(step.decision)+'</p>':'')+
      (linked.length?'<h4>Linked work</h4>'+linked.map(t=>'<button class="path-task" data-task="'+t.id+'"><span><small>#'+t.id+' · '+h(person(t.owner)||'Unassigned')+' · '+stages[t.state].label+'</small>'+h(t.title)+'</span>'+icon('arrow')+'</button>').join(''):'')+
      '<div class="path-next"><button data-walk="-1" '+(pathIndex===0?'disabled':'')+'>← Previous</button><button class="path-top" data-top>All steps</button><button data-walk="1" '+(pathIndex===steps.length-1?'disabled':'')+'>Next →</button></div>'+
      (changes.length?'<h4>Recorded changes</h4>'+changes.map(e=>'<button class="path-change" data-task="'+e.task+'"><small>#'+e.task+' · '+h(timeLabel(e.at))+'</small><span><b>'+h(person(e.actor))+'</b> '+h(actionText(e.action))+'</span></button>').join(''):'');
  }
  function enterMode(next){
    if(!['map','board'].includes(next) && (watching||replay))return;
    if(next!==mode){actorFilter='';trail=[];delete $('#task-map').dataset.timeline;}
    if(next==='task'||(next==='map'&&mode==='task')){project=filter=who='';}
    if(next==='path' && mode!=='path'){
      const nearest=pathSteps().findLastIndex(s=>s.tasks.includes(selected));
      pathIndex=nearest<0?0:nearest;
    }
    if(next==='map')dial=false;
    if(next==='task')$('#ws-notice').hidden=true;
    mode=next;
    if(!replay)setFocus();
    draw();
    if(next==='path')$('#ws-path-note').scrollTop=0;
  }
  function walk(index) {
    pathIndex=index;
    drawPath();
    setFocus();
    $('#ws-path-note').scrollTop=0;
    if(matchMedia('(max-width: 1000px)').matches) $('#ws-inspect').scrollIntoView({block:'start'});
  }

  // Only fold an uninterrupted run directly after its submission.
  function sharedActivity(history){
    const rows=[];
    for(const event of history){
      const last=rows.at(-1);
      if(event.delta?.kind==='image' && event.action==='attached proof to the result' &&
         last?.delta?.finding && last.delta.after?.state==='review' &&
         last.task===event.task && last.actor===event.actor){
        rows[rows.length-1]={...last,proofCount:(last.proofCount||0)+1};
      }else rows.push(event);
    }
    return rows;
  }
  function drawLog(data) {
    // Task map already has its own complete timeline in drawDetail().
    const local=mode==='task' || libraryMode();
    $('.ws-log').hidden=local;
    if(local){
      $('.ws-events').replaceChildren();
      return;
    }
    // Connecting two tasks creates one history entry per endpoint. In the
    // shared stream show only the consumer's event. Replay keeps both steps.
    const sources=new Map(data.findings.map(f=>[f.id,f.task]));
    const events = replay ? replay.steps.slice(0,step+1) : mode==='path'?timeline(data):
      (watching?data.history:sharedActivity(data.history)).filter(e=>e.delta?.kind!=='connection'||sources.get(e.delta.result)!==e.task);
    $('#ws-replay').hidden=!replay && !recordedSteps(live.history).length;
    $('#ws-replay').innerHTML = replay ? icon('pulse')+' Back to live' : icon('play')+' Replay';
    $('.ws-player').hidden=!replay;
    const unread=watching||replay||mode==='path'?0:catchUpCards(live).length;
    $('.ws-log h2').innerHTML=icon('pulse')+(mode==='path'?' Recorded activity':' Activity')+
      (unread?'<button type="button" class="quiet" id="activity-unread" aria-haspopup="dialog" title="While you were away">'+unread+' unread</button>':'');
    if (replay) {
      $('.ws-player input').max = replay.steps.length-1;
      $('.ws-player input').value = step;
      $('.ws-player span').textContent = (step+1)+' / '+replay.steps.length;
      $('#ws-play').innerHTML=timer ? icon('pause')+' Pause' : icon('play')+' Play';
    }
    if(watching) {
      const current=tree.byId.get(selected);
      const event=events.findLast(e=>e.task===selected);
      const from=event?.delta?.before?.state;
      const to=event?.delta?.after?.state;
      const focus=$('#ws-focus');
      focus.className=current?.state || 'group';
      const detail=event?'<span class="ws-watch-actor">'+h(person(event.actor))+' '+h(actionText(event.action))+' · '+h(timeLabel(event.at))+'</span>':'';
      const state=from && to && from!==to?'<span>'+stages[from].label+'</span> → ':'';
      focus.innerHTML=current?
        '<div class="ws-watch-line">'+state+badge(current)+'</div><h2>#'+current.id+' · '+h(current.title)+'</h2>'+detail :
        '<span>Waiting for the first task</span>';
    }
    $('.ws-events').innerHTML = events.length ? (mode==='path'?events:events.slice().reverse()).map(e=>
      '<button data-task="'+e.task+'" class="ws-event '+(e.delta?.after?.state || 'group')+'">'+
      '<i></i><span><b>'+h(person(e.actor))+'</b> '+h(actionText(e.action))+
      (e.proofCount?'<b data-proof-count="'+e.proofCount+'"> · '+e.proofCount+' proof '+(e.proofCount===1?'file':'files')+'</b>':'')+' <span class="ws-ref">#'+e.task+' · '+h(title(tree.byId.get(e.task)))+'</span></span>'+
      '<time datetime="'+h(e.at)+'">'+h(timeLabel(e.at))+'</time></button>').join('') :
      '<p>Claims, submissions and reviews will appear here.</p>';
  }
  function pause() {
    clearInterval(timer);
    timer = null;
    if(replay) drawLog(replay);
  }
  function showStep(index) {
    step = index;
    selected = replay.steps[step].task;
    if(step===replay.steps.length-1) pause();
    draw(replay.steps[step].delta?.kind==='comment' ? new Set() : new Set([selected]));
    inspect();
  }
  function play() {
    if(step===replay.steps.length-1) showStep(0);
    if(replay.steps.length===1)return;
    timer = setInterval(()=>showStep(step+1),2300);
    drawLog(replay);
  }
  function toggleReplay() {
    if(saving) return;
    if(!['map','board'].includes(mode))enterMode('map');
    if(replay) {
      pause();
      selected=replay.selection;
      replay=null;
      draw();
      inspect();
      signal(online);
      sync();
    } else {
      replay={...live, selection:selected, steps:recordedSteps(live.history)};
      project=filter=who='';
      signal(online);
      showStep(0);
      play();
    }
  }

  // Pull the current user's actual Django forms. The server still authorizes each
  // command, checks CSRF and rejects stale versions, including simultaneous claims.
  async function request(url, options={}) {
    const result = await fetch(url,{cache:'no-store',credentials:'same-origin',mode:'same-origin', ...options});
    if (new URL(result.url).pathname.startsWith('/login/')) {
      main.replaceChildren();
      location.replace('/login/?next='+encodeURIComponent(location.pathname+location.search));
      throw Error('Sign in again.');
    }
    return result;
  }
  async function taskPage(id,signal) {
    const response = await request(taskURL(id),{signal});
    if(!response.ok) throw Error();
    const doc = getDoc(await response.text());
    if(doc.querySelector('.nav-end span')?.textContent.trim()!==user) {
      location.reload();
      throw Error();
    }
    return doc;
  }
  function command(doc,id,name,suffix='') {
    const input=doc.querySelector('main form[action="'+taskURL(id)+'act/"] input[name="action"][value="'+name+'"]');
    if(!input) return null;
    const form=document.importNode(input.form,true);
    form.dataset.command=name;
    const key=id+':'+name+':'+form.elements.version.value+suffix;
    form.dataset.draft=key;
    if(name!=='split')for(const [field,value] of drafts.get(key)||[]) form.elements.namedItem(field).value=value;
    return form;
  }
  function errorIn(host, message) {
    let n=host.querySelector('.error');
    if(!n) {
      n=document.createElement('p');
      n.className='error';
      n.setAttribute('role','alert');
      host.prepend(n);
    }
    n.textContent=message;
  }
  let requestedPeer = location.hash === '#peer-check' ? Number(query.get('focus')) : null;
  function peerControls(doc, id, host) {
    const source = doc.querySelector('main [data-peer-controls]');
    if (!source) return;
    const panel = document.importNode(source, true);
    const copy = panel.querySelector('[data-copy-brief]');
    if (copy) {
      copy.onclick = async () => {
        const prompt = copy.parentElement.querySelector('textarea');
        const feedback = copy.parentElement.querySelector('[role="status"]');
        try {
          await navigator.clipboard.writeText(prompt.value);
          feedback.textContent = 'Copied. Bring the response back here.';
        } catch {
          prompt.select();
          feedback.textContent = 'Prompt selected. Use your device’s copy command.';
        }
      };
    }
    for (const placeholder of panel.querySelectorAll('form')) {
      const name = placeholder.querySelector('[name="action"]').value;
      const form = command(doc, id, name);
      if (drafts.has(form.dataset.draft)) {
        panel.open = true;
        const custom = placeholder.closest('.peer-custom');
        if (custom) custom.open = true;
      }
      const mode = form.elements.peer_mode;
      if (mode) {
        const label = () => {
          const history = mode.value === 'history';
          panel.querySelector('[data-peer-preview]').hidden = !history;
          form.querySelector('[data-peer-hint]').textContent = history
            ? 'Preview only. Sending pauses acceptance until the author replies and stands by the result.'
            : 'A local operator must run this role. Queuing puts acceptance on hold.';
          form.querySelector('button').textContent = history ? 'Send history question' : 'Queue peer review';
        };
        mode.addEventListener('change', label);
        label();
      }
      placeholder.replaceWith(form);
    }
    host.append(panel);
  }
  function showRequestedPeer(id, host) {
    if (requestedPeer !== id) return;
    requestedPeer = null;
    const target = host.querySelector('.peer-thread, [data-peer-controls]');
    if (!target) return;
    if (target.tagName === 'DETAILS') target.open = true;
    requestAnimationFrame(() => {
      if (target.isConnected) target.scrollIntoView({block:'start'});
    });
  }
  function addRecord(doc, host, article=doc.querySelector('main article[id^="finding-"]')) {
    if(!article) return;
    const record = document.importNode(article,true);
    record.removeAttribute('id');
    for(const a of record.querySelectorAll('a')) {
      if(!['http:','https:'].includes(a.protocol)) a.replaceWith(a.textContent);
      else {
        a.rel='noreferrer noopener';
        a.target='_blank';
      }
    }
    host.append(record);
  }
  const openThreads=new Set();
  function commentsFor(id){
    // Older entries have no delta. Their recorded text still contains the note.
    return timeline(live).filter(e=>e.task===id && (e.delta?.kind==='comment'||e.action.startsWith('wrote “')));
  }
  function paintDiscussion(){
    const log=$('#task-conversation .messages');
    if(!log || replay)return;
    const entries=commentsFor(selected);
    const latest=String(entries.at(-1)?.id||0);
    if(log.dataset.latest===latest)return;
    const follow=!log.dataset.latest || log.scrollTop+log.clientHeight>=log.scrollHeight-18;
    log.dataset.latest=latest;
    const marker=log.parentElement.querySelector('.note-count');
    marker.textContent=entries.length+' message'+(entries.length===1?'':'s');
    const toggle=$('[data-discuss]');
    toggle.title=entries.length?'Discuss · '+marker.textContent:'Discuss this task';
    toggle.classList.toggle('has-notes',Boolean(entries.length));
    log.innerHTML=entries.map(e=>{
      const from=person(e.actor), text=e.delta?.message??e.action.slice(7,-1);
      return '<div class="reply'+(user===e.actor?' mine':'')+'"><div class="note-head">'+
        '<span class="ws-avatar '+(avatarClass(e.actor))+'">'+h(Array.from(from)[0].toUpperCase())+'</span>'+
        '<b>'+h(from)+'</b><time datetime="'+h(e.at)+'">'+h(timeLabel(e.at))+'</time></div>'+
        '<p>'+h(text)+'</p></div>';
    }).join('');
    if(follow)log.scrollTop=log.scrollHeight;
  }
  function mountDiscussion(form,task){
    if(!form)return;
    const toggle=$('[data-discuss]');
    const thread=document.createElement('section');
    const result=live.findings.findLast(f=>f.task===task.id && f.decision==='pending');
    thread.id='task-conversation';
    thread.setAttribute('aria-label','Discussion on task #'+task.id);
    thread.innerHTML='<div class="conversation-head"><strong>'+(result?'Discuss result #'+result.id:'Discussion')+'</strong>'+
      '<span class="note-count"></span><button type="button" class="quiet" aria-label="Collapse discussion">'+icon('close')+'</button></div>'+
      '<div class="messages" role="log" aria-label="Task messages" aria-live="polite" aria-relevant="additions"></div>';
    form.elements.message.rows=2;
    form.elements.message.placeholder='Ask a question or reply…';
    form.elements.message.setAttribute('aria-label','Question or reply');
    const input=form.elements.message;
    input.closest('label').replaceWith(input);
    form.querySelector('button').className='secondary';
    if(result)form.insertAdjacentHTML('beforeend','<small>Posting keeps the result in review.</small>');
    thread.append(form);
    $('#ws-actions').prepend(thread);
    toggle.setAttribute('aria-controls',thread.id);
    const setOpen=(expanded,focus)=>{
      thread.hidden=!expanded;
      toggle.setAttribute('aria-expanded',String(expanded));
      $('#ws-brief').classList.toggle('thread-open',expanded);
      if(expanded){
        openThreads.add(task.id);
        const log=thread.querySelector('.messages');
        log.scrollTop=log.scrollHeight;
        if(focus){
          form.elements.message.focus({preventScroll:true});
          thread.scrollIntoView({block:'nearest'});
        }
      } else {
        openThreads.delete(task.id);
        if(focus)toggle.focus({preventScroll:true});
      }
    };
    paintDiscussion();
    toggle.onclick=()=>setOpen(thread.hidden,true);
    thread.querySelector('.conversation-head button').onclick=()=>setOpen(false,true);
    form.elements.message.addEventListener('keydown',e=>{
      if((e.ctrlKey||e.metaKey) && e.key==='Enter'){e.preventDefault();form.requestSubmit();}
    });
    setOpen(Boolean(openThreads.has(task.id) || form.elements.message.value),false);
  }
  function showWorkNote() {
    const host=$('#ws-work-note');
    if(!host || replay) return;
    paintDiscussion();
    const notes=commentsFor(selected);
    const note=notes.pop();
    if(!note){host.hidden=true;host.replaceChildren();return;}
    if(host.dataset.event===String(note.id)) return;
    $('#ws-actions .assignment-hint')?.remove();
    host.dataset.event=note.id;
    host.hidden=false;
    const avatar='<span class="ws-avatar '+avatarClass(note.actor)+'" aria-hidden="true">'+h(Array.from(note.actor)[0]?.toUpperCase())+'</span>';
    host.innerHTML='<div class="note-head">'+avatar+'<b>'+h(person(note.actor))+'</b>'+
      (aiMembers.has(note.actor)?'<small>AI</small>':'')+'<time datetime="'+h(note.at)+'">'+h(timeLabel(note.at))+'</time></div>'+
      '<p>'+h(note.delta?.message??note.action.slice(7,-1))+'</p>'+
      (notes.length?'<details><summary>Earlier notes ('+notes.length+')</summary>'+
        notes.map(e=>'<p><b>'+h(person(e.actor))+'</b> · '+h(timeLabel(e.at))+'<br>'+h(e.delta?.message??e.action.slice(7,-1))+'</p>').join('')+
        '</details>':'');
  }
  function revisionContext(task,doc,actions){
    if(task.state!=='review'||task.archived)return;
    const pending=live.findings.findLast(f=>f.task===task.id&&f.decision==='pending');
    if(!pending)return;
    const articles=[...doc.querySelectorAll('main article[id^="finding-"]')];
    const current=articles.findIndex(a=>a.id==='finding-'+pending.id);
    if(current<0)return;
    const prior=articles.slice(current+1).find(a=>/^Changes requested\b/i.test(a.querySelector(':scope > .meta')?.textContent.trim()||''));
    const meta=prior?.querySelector('.meta'), note=meta?.nextElementSibling;
    const summary=prior?.querySelector('h3 + p');
    if(!note || !summary)return;
    const section=document.createElement('details');
    section.dataset.revisionContext='';
    section.innerHTML='<summary>Last change request</summary><p></p><strong>Previous summary</strong><p></p>';
    const paragraphs=section.querySelectorAll('p');
    paragraphs[0].textContent=note.textContent;
    paragraphs[1].textContent=summary.textContent;
    actions.append(section);
  }
  async function copyTaskLink(button){
    const id=selected;
    const url=new URL('/?view=task&focus='+id,location.origin).href;
    try{
      await navigator.clipboard.writeText(url);
      notify('Private link copied for task #'+id);
    }catch{
      if(!button.isConnected||dialog.open||watching||replay)return;
      const host=modal('Copy private task link');
      host.innerHTML='<label>Copy this link manually<input readonly></label><small>Only members with access can open it.</small>';
      const input=host.querySelector('input');
      input.value=url;
      input.focus();
      input.select();
    }
  }
  function noteCounts(task){
    const button=$('#task-assist [data-spark-tools=memory]');
    if(!button||!task)return;
    const shared=Number(task.sharedNoteCount)||0, mine=Number(task.myNoteCount)||0;
    const count=shared+mine;
    button.title=shared+' shared · '+mine+' private';
    button.setAttribute('aria-label','Task memory · '+button.title);
    button.innerHTML=icon('memory')+'Memory'+(count?'<b>'+count+'</b>':'');
  }
  async function passTask(id){
    const task=tree.byId.get(id);
    if(!task||replay||watching||task.archived)return;
    const host=modal((task.owner?'Hand off':'Assign')+' task #'+id);
    const loading=document.createTextNode('Looking up teammates…');
    host.append(loading);
    try{
      const doc=await taskPage(id);
      if(!dialog.open||!loading.isConnected)return;
      const form=command(doc,id,'handoff');
      if(!form){
        host.textContent='This task changed. Close this window and check its current owner.';
        sync(true);
        return;
      }
      const recipients=form.elements.recipient;
      for(const option of [...recipients.options]){
        if(!task.owner&&option.textContent===user)option.remove();
      }
      const name=document.createElement('h3');
      name.textContent=task.title;
      host.replaceChildren(name);
      if(recipients.options.length<2){
        host.insertAdjacentHTML('beforeend','<p>No other members are available yet.</p>'+
          (owner?'<button type="button" class="outline" data-invite>'+icon('invite')+' Invite a teammate</button>':'<p>Ask the owner to invite a teammate.</p>'));
        return;
      }
      form.classList.add('stack');
      form.querySelector('button').className='';
      form.querySelector('button').insertAdjacentHTML('beforebegin','<small>The task, files and discussion stay together. Private notes and unsent drafts stay with you.</small>');
      host.append(form);
      recipients.focus();
    }catch{
      if(loading.isConnected)host.textContent='Couldn’t load the team. Close this window and try again.';
    }
  }
  async function inspect() {
    detailsRequest?.abort();
    if(watching||box.classList.contains('ws-empty-room')) { $('#ws-actions').replaceChildren();return; }
    const manage=$('#ws-manage');
    manage.hidden=true;manage.onclick=null;
    const task = tree.byId.get(selected);
    const brief = $('#ws-brief'), actions = $('#ws-actions');
    const full = $('#ws-full');
    actions.replaceChildren();
    brief.classList.remove('thread-open');
    $('.ws-body').scrollTop=0;
    full.hidden=!task||Boolean(replay);
    if(!task) {
      brief.textContent='Add a task to start.';
      return;
    }
    const id=task.id;
    full.disabled=false;
    const parent=tree.byId.get(task.parent);
    const reuse=solutionSource(task,solutions);
    brief.innerHTML='<div class="ws-card-head"><span class="ws-id">#'+id+'</span>'+badge(task)+
      '<span class="ws-owner">'+(task.archived?'Removed':task.state==='group'?'Project group':task.owner?'Owner <b>'+h(person(task.owner))+'</b>':'Unassigned')+'</span></div>'+
      '<h3>'+h(title(task))+'</h3><div id="task-tools" role="group" aria-label="Task tools"></div>'+
      (parent && parent.id!==live.goal?'<button class="ws-text" data-task="'+parent.id+'">Part of '+h(parent.title)+'</button>':'')+
      (reuse?'<button class="ws-text" data-task="'+reuse.task+'">Based on #'+reuse.task+' · '+h(reuse.work.title)+' '+icon('arrow')+'</button>':'')+
      (task.source?'<button class="ws-text" data-task="'+task.source.task+'">From result #'+task.source.finding+' · Task #'+task.source.task+'</button>':'')+
      '<div id="task-links">'+related(task)+'</div>'+
      (task.fromMessage&&!watching&&!replay?'<button type="button" class="quiet" data-spark-tools="room" data-message="'+h(task.fromMessage)+'">'+icon('chat')+' Original message</button>':'')+
      '<h4>Done when</h4><p>'+h(task.criteria)+'</p>'+
      '<div id="task-shots"></div><div id="ws-work-note" hidden></div>';
    if(!replay&&!task.archived&&task.state!=='group'){
      brief.querySelector('#task-tools').insertAdjacentHTML('afterend',
        '<div id="task-assist" role="group" aria-label="Task context">'+assistantControls('task')+'</div>');
      noteCounts(task);
    }
    if(!replay&&!task.archived&&task.state!=='group'){
      brief.querySelector('.ws-id').insertAdjacentHTML('afterend','<button type="button" class="quiet" data-copy-task-link aria-label="Copy private task link" title="Copy private task link">'+icon('link')+'<span>Copy link</span></button>');
    }
    showWorkNote();
    if(replay) {
      const current=replay.steps[step];
      const result=replay.findings.find(f=>f.id===current.delta.finding && f.task===id);
      actions.innerHTML='<h4>Recorded change · #'+current.task+'</h4><p><b>'+h(person(current.actor))+'</b> '+h(actionText(current.action))+'</p>'+
        (result?'<p>'+h(creditedSummary(result))+'</p>'+(result.reviewStep===current.id?'<p>'+h(result.note)+'</p>':''):'')+
        '<button class="outline" data-return>Back to live</button>';
      return;
    }
    const controller = new AbortController();
    detailsRequest = controller;
    actions.textContent='Loading task…';
    try {
      const doc = await taskPage(id,controller.signal);
      if(controller!==detailsRequest || controller.signal.aborted) return;
      actions.replaceChildren();
      const claim=command(doc,id,'claim'), submit=command(doc,id,'submit'), review=command(doc,id,'review'), release=command(doc,id,'release');
      previewImages(doc,$('#task-shots'),modal);
      const discussion=support(doc,task);
      const workshop=doc.querySelector('main [data-task-workshop]');
      if(workshop) ($('#task-assist') || actions).prepend(document.importNode(workshop,true));
      const exchange=doc.querySelector('main [data-task-exchange]');
      if(exchange) ($('#task-assist') || actions).append(document.importNode(exchange,true));
      const credit=doc.querySelector('main [data-problem-credit]');
      if(credit) brief.querySelector('h3').after(document.importNode(credit,true));
      const restore=command(doc,id,'restore'), archive=command(doc,id,'archive');
      const canPass=Boolean(doc.querySelector('main form.task-handoff'));
      if(task.archived || restore) {
        actions.insertAdjacentHTML('beforeend','<p class="ws-hint">History and results are kept. Restoring returns the task to its previous status and owner.</p>');
        if(restore) actions.append(restore);
        addRecord(doc,actions);
        return;
      }
      const pass='<button type="button" class="outline" aria-haspopup="dialog" data-pass="'+id+'">'+icon('invite')+(claim?' Assign':' Hand off')+'</button>';
      if(claim){
        const actionsRow=document.createElement('div');
        actionsRow.className='claim-actions';
        actionsRow.append(claim);
        if(canPass)actionsRow.insertAdjacentHTML('beforeend',pass);
        actions.append(actionsRow);
      }else if(canPass){
        $('#task-assist')?.insertAdjacentHTML('beforeend',pass);
      }
      revisionContext(task,doc,actions);
      addRecord(doc,actions);
      mountDiscussion(discussion,task);
      peerControls(doc,id,actions);
      showRequestedPeer(id,actions);
      if (submit) {imageField(submit); actions.append(submit);}
      if (review) {
        if(proposed(task)){
          const reminder=document.createElement('p');
          reminder.textContent='Accepting will list this solution as a shared Spark standard.';
          actions.append(reminder);
        }
        actions.append(review);
      }
      if (!review && task.state==='review' && !doc.querySelector('[name="action"][value="peer_answer"]')){
        actions.insertAdjacentHTML('beforeend','<p class="ws-hint">Another member needs to check this result before it can be accepted.</p>'+
          (owner&&members.length===1?'<button class="ws-text" data-invite>Invite a reviewer '+icon('arrow')+'</button>':''));
      }
      const management=[release,archive].filter(Boolean);
      if(management.length){
        manage.hidden=mode==='path';
        manage.onclick=()=>{
          const panel=modal('Manage task #'+id);
          const title=document.createElement('h3');
          title.textContent=task.title;
          const forms=document.createElement('div');forms.className='manage-forms';
          forms.append(...management);panel.append(title,forms);
        };
      }
      if (task.state==='done') {
        const next=live.tasks.find(t=>t.source?.task===id);
        if(next) actions.insertAdjacentHTML('beforeend','<button class="outline" data-task="'+next.id+'">Follow-up #'+next.id+' · '+h(next.title)+'</button>');
      }
    } catch {
      if (controller.signal.aborted) return;
      actions.innerHTML='<button data-retry class="outline">Reload task</button>';
      errorIn(actions,'Couldn’t load the task. Try again.');
    }
  }

  function modal(name) {
    const host=$('#ws-content');
    host.replaceChildren();
    $('#ws-dialog-title').textContent=name;
    if(!dialog.open) dialog.showModal();
    return host;
  }
  function showGuide(){
    if(dialog.open || saving)return;
    const host=modal('How to use Spark');
    const guide=document.createElement('div');
    guide.className='ws-guide';
    const tip=(title,body,open=false)=>{
      const section=document.createElement('details');
      section.open=open;
      const summary=document.createElement('summary');
      summary.textContent=title;
      const copy=document.createElement('div');
      copy.innerHTML=body;
      section.append(summary,copy);
      guide.append(section);
    };
    const empty=box.classList.contains('ws-empty-room');
    tip('Ask for a hand',
      '<p>Post a question in <b>Colab</b>. Everyone in this workshop can read it. Choose <b>Create task</b> under the message when there’s a job to do.</p>'+
      '<p>Give it a title. In <b>Done when</b>, say how someone can check the result. Choose <b>Leave open</b> or assign it, then click <b>Create task</b>.</p>',empty);
    tip('Pick up a task',
      '<p>Open <b>Board</b> and choose a job under <b>Open</b>. Read <b>Original message</b> if there is one. Ask questions in <b>Discuss</b>.</p>'+
      '<p>Click <b>Claim task</b> when you’re ready. To try a different idea alongside someone else’s work, choose <b>Branch</b>.</p>'+
      '<p>On an empty board, ask in <b>Colab</b> what people are making.</p>',!empty);
    tip('Submit work',
      '<p>Open the task you claimed and scroll down in <b>Task details</b>. Describe what you made and how someone else can try it. Add a link or use <b>Image or video</b> to show them.</p>'+
      '<p>Click <b>Submit for review</b>. Another member can now check your work. If they ask for changes, update the same task and submit it again.</p>');
    tip('Review a result',
      '<p>Choose <b>For my review</b> and open the task. Try what they made. Write down what you saw.</p>'+
      '<p>Choose <b>Request changes</b> or <b>Accept result</b>. To see what changed later, open the group in <b>Live Galaxy</b> and choose <b>Results</b>.</p>');
    tip('Where did we leave it?',
      '<p>Open <b>What’s new</b> for recent changes. In <b>Live Galaxy</b>, choose <b>Find work</b> and search by title, person or task number.</p>'+
      '<p>Choose a group, then <b>Activity</b> for the timeline or <b>Results</b> for decisions. <b>Open task</b> takes you to the files and discussion.</p>');
    tip('Who can see my work?',
      '<p>Everyone in this workshop can see shared tasks, files and messages. Keep a rough idea in <b>Memory</b> until you want to share it. The person running the computer can access its files.</p>'+
      '<p>Chat stays in Spark. If you want an AI’s opinion, open <b>Agents</b> and choose what to send.</p>');
    if(owner)tip('Invite a teammate',
      '<p>Open <b>Team</b> and choose <b>Create invitation</b>. Copy the join address and one-use code before leaving. Send them privately to someone you trust.</p>'+
      '<p>An address starting with 127.0.0.1 only works on this computer. For another device, the host needs to set up private HTTPS first.</p>');
    host.append(guide);
    if(!watching && !replay){
      const ask=document.createElement('button');
      ask.type='button';
      ask.textContent='Open Colab';
      ask.addEventListener('click',()=>{
        dialog.close();
        $('.ws-assist [data-spark-tools="room"]').click();
      });
      guide.append(ask);
    }
    dialog.scrollTop=0;
  }
  function showCatchUp(){
    const host=modal('While you were away');
    catchUpPanel(host,live,person,actionText,timeLabel,(id,event)=>{
      dialog.close();
      mode='task';
      project=who=filter='';
      choose(id);
      const target=$('#change-'+event);
      if(target){
        box.querySelector('.caught-event')?.classList.remove('caught-event');
        target.classList.add('caught-event');
        target.scrollIntoView({block:'center'});
      }
    },async through=>{
      const csrf=document.querySelector('.nav-end [name=csrfmiddlewaretoken]').value;
      const response=await request('/caught-up/',{method:'POST',body:new URLSearchParams({through,csrfmiddlewaretoken:csrf})});
      if(!response.ok)throw Error();
      live.through=(await response.json()).through;
      draw();
      if($('#ws-dialog-title').textContent==='While you were away')dialog.close();
      notify('Caught up · Saved for you');
    });
  }
  function related(task){
    const labels=[];
    if(task.project)labels.push('<span class="target-name">'+h(task.project)+'</span>');
    const parent=tree.byId.get(task.branch);
    if(parent)labels.push('<button class="ws-text" data-task="'+parent.id+'" title="'+h(parent.title)+'">From #'+parent.id+'</button>');
    const children=displayed.filter(t=>t.branch===task.id && !t.archived);
    if(children.length)labels.push(children.map(t=>'<button class="ws-text" data-task="'+t.id+'" title="'+h(t.title)+'">Branch #'+t.id+'</button>').join(''));
    if(task.reuse){
      const f=solutions.find(row=>row.id===task.reuse);
      if(f)labels.push('<button class="ws-text" data-result="'+f.id+'">Open original result #'+f.id+' · '+h(resultByline(f))+'</button>');
    }
    for(const edge of around(task.id)){
      if(edge.kind!=='solution'||(edge.to===task.id&&!edge.link))continue;
      const out=edge.from===task.id, id=out?edge.to:edge.from;
      labels.push('<button class="ws-text" data-task="'+id+'" title="'+h(tree.byId.get(id).title)+'">'+(out?'Used in #':'Uses #')+id+'</button>');
    }
    if(labels.length>3)return '<details><summary>'+labels.length+' related items</summary><div>'+labels.join('')+'</div></details>';
    return labels.join('');
  }
  function support(doc,task){
    const host=$('#task-tools');
    const discuss=command(doc,task.id,'discuss'), attach=command(doc,task.id,'attach');
    if(!host||!attach||!discuss)return;
    const allowBranch=task.state!=='done';
    const splitLink = doc.querySelector('a[href="' + taskURL(task.id) + 'plan/"]');
    const tool=(attr,glyph,label,tip)=>'<button type="button" class="quiet" '+attr+' title="'+tip+'">'+icon(glyph)+'<span>'+label+'</span></button>';
    host.innerHTML=tool('data-discuss','chat','Discuss','Discuss this task')+
      tool('data-attach aria-label="Attach image or video"','clip','Attach','Attach an image or video, or paste it here')+
      (task.canLink&&solutions.some(f=>f.task!==task.id)?tool('data-link-task="'+task.id+'" aria-label="Link solution"','link','Link','Link an accepted solution'):'')+
      (allowBranch?tool('data-branch','fork','Branch','Create a branch'):'')+
      (splitLink ? tool('data-plan-split','list','Draft split','Review a task breakdown') : '');
    if (splitLink) host.querySelector('[data-plan-split]').onclick=()=>location.assign(splitLink.getAttribute('href'));
    host.querySelector('[data-attach]').onclick=()=>{
      const content=modal('Attach an image or video · #'+task.id);
      content.innerHTML='<h3>'+h(task.title)+'</h3>';
      if(!attach.elements.image)imageField(attach,true);
      content.append(attach);
    };
    if(allowBranch)host.querySelector('[data-branch]').onclick=()=>addTask(null,false,task);
    return discuss;
  }
  box.addEventListener('change',e=>{
    if(e.target.id!=='target-project')return;
    project=e.target.value;
    filter=who='';
    const first=displayed.find(t=>t.state!=='group'&&!t.archived&&matches(t));
    if(first)choose(first.id);
    else draw();
  });

  function removedPanel() {
    const host=modal('Removed tasks');
    host.innerHTML='<p>Open a task to see its history or restore it.</p><div class="removed-list">'+
      live.tasks.filter(t=>t.archived).map(t=>'<button class="outline" data-removed-id="'+t.id+'">#'+t.id+' · '+h(t.title)+'</button>').join('')+'</div>';
  }
  function confirmRemoval(form) {
    const task=tree.byId.get(selected);
    const host=modal('Remove task #'+task.id+'?');
    host.innerHTML='<h3>'+h(task.title)+'</h3><p>This takes it off everyone’s map, board and progress count. Its history and results stay available. You can restore it from Removed.</p>'+
      '<div class="remove-choice"><button class="outline" data-cancel>Keep task</button></div>';
    const confirmation=form.cloneNode(true);
    confirmation.dataset.confirmed='true';
    confirmation.querySelector('button').textContent='Remove from board';
    host.querySelector('.remove-choice').append(confirmation);
    host.querySelector('[data-cancel]').focus();
  }
  async function historyPanel(finding) {
    const id=selected;
    const host=modal('Task #'+id+(finding?' · Result #'+finding:' · History'));
    host.textContent='Loading…';
    try {
      const doc=await taskPage(id);
      if(!dialog.open || host.textContent!=='Loading…')return;
      host.replaceChildren();
      if(finding){
        const record=doc.querySelector('main article#finding-'+finding);
        if(!record){host.textContent='This result is no longer available.';return;}
        addRecord(doc,host,record);
        const gallery=document.createElement('div');host.append(gallery);
        previewImages(doc,gallery,modal,finding);
        return;
      }
      const log=doc.querySelector('.history');
      if(log) {
        const copy=document.importNode(log,true);
        for(const actor of copy.querySelectorAll('b'))actor.textContent=person(actor.textContent);
        host.append(copy);
      }
      else host.textContent='No recorded changes yet.';
      for(const entry of doc.querySelectorAll('main article[id^="finding-"]')) addRecord(doc,host,entry);
    }catch{host.textContent='Couldn’t load the task history.'}
  }
  async function addTask(source,asStandard=false,branch=null,transfer=false,message=null) {
    const host=modal(branch?'Branch from #'+branch.id:transfer?'Use in another project':asStandard?'Propose standard':source?'Reuse result #'+source.id:'Add a task');
    host.textContent='Loading…';
    try {
      const doc=await taskPage(live.goal);
      if(!dialog.open || host.textContent!=='Loading…')return;
      const form=command(doc,live.goal,'split',message?':colab:'+message.id:branch?':branch:'+branch.id:transfer?':target:'+source.id:source?':source:'+source.id:asStandard?':proposal':'');
      if (!form) throw Error();
      const first=form.querySelector('.piece');
      if(message){
        const sourceInfo=document.createElement('div');
        sourceInfo.className='branch-origin';
        sourceInfo.textContent='From Colab · '+message.author+' · '+message.body;
        form.prepend(sourceInfo);
        first.querySelector('input').value=Array.from(message.body.replace(/\s+/g,' ')).slice(0,100).join('').slice(0,160);
        first.querySelector('textarea').placeholder='What will tell the team this worked?';
        const ref=document.createElement('input');
        ref.name='colab_message';ref.type='hidden';ref.value=message.id;
        form.append(ref);
      }
      form.querySelector('[data-pieces]').replaceChildren(first);
      form.querySelector('template')?.remove();
      form.querySelector('[data-add-piece]')?.remove();
      const mode=form.querySelector('select[name=mode]');
      mode.parentElement.hidden=true;
      const owner=document.createElement('label');
      owner.textContent='Assign to';
      const pick=document.createElement('select');
      pick.name='owner';
      pick.add(new Option('Leave open',''));
      for(const choice of form.querySelectorAll('.people input[name=participants]')) {
        const name=choice.parentElement.textContent.trim();
        pick.add(new Option(person(name)+(aiMembers.has(name)?' · AI':name===user?' · You':''),choice.value));
      }
      const hint=document.createElement('small');
      hint.textContent='Assignment records the owner. Open Agents to coordinate a handoff.';
      owner.append(pick,hint);
      form.querySelector('.people').replaceWith(owner);
      if(branch){
        form.insertAdjacentHTML('afterbegin','<div class="branch-origin"><small>Alternative to #'+branch.id+'</small><strong>'+h(branch.title)+'</strong><p>Give the new idea its own test. The original task and review stay open.</p></div><input type="hidden" name="branch" value="'+branch.id+'">');
        first.querySelector('input').placeholder='What would you try instead?';
        first.querySelector('textarea').placeholder='How will we tell which approach works?';
      }
      if(transfer){
        form.insertAdjacentHTML('afterbegin','<div class="branch-origin"><small>Accepted result #'+source.id+' · '+h(resultByline(source))+'</small><strong>'+h(source.work.title)+'</strong><p>'+h(source.summary)+'</p></div>'+
          '<input type="hidden" name="reuse" value="'+source.id+'"><label>Destination project<input list="known-projects" name="project" maxlength="80" placeholder="Choose a project or type a new name" required></label>'+
          '<datalist id="known-projects">'+projectNames().filter(p=>p!==source.work.project).map(p=>'<option value="'+h(p)+'"></option>').join('')+'</datalist>');
        owner.insertAdjacentHTML('afterend','<small>This creates a tracked implementation task in Spark. All members can see it. Nothing is sent outside the workspace.</small>'+
          '<label class="permission"><input type="checkbox" name="permission" required value="yes"> I have permission to reuse this result here.</label>');
        first.querySelector('input').value=('Apply '+source.work.title).slice(0,160);
        first.querySelector('textarea').value='Adapt result #'+source.id+' to the destination project. Show what changed and one check that proves it works there.';
      } else if(!branch && !source && !asStandard && projectNames().length){
        owner.insertAdjacentHTML('beforebegin','<label>Project<select name="project"><option value="">'+h(title(live.goals.find(g=>g.id===live.goal)))+'</option>'+projectNames().map(p=>'<option '+(p===project?'selected':'')+'>'+h(p)+'</option>').join('')+'</select></label>');
      }
      const syncChoice=()=>{
        mode.value=pick.value?'balance':'open';
        hint.hidden=!pick.selectedOptions[0].textContent.includes(' · AI');
      };
      pick.addEventListener('change',syncChoice);
      for(const [field,value] of drafts.get(form.dataset.draft)||[]) {
        const target=form.elements.namedItem(field);
        if(target)target.value=value;
      }
      syncChoice();
      for(const n of first.querySelectorAll('input,textarea')) n.required=true;
      form.querySelector('button').textContent=branch?'Create branch':transfer?'Create implementation task':'Create task';
      imageField(form);
      host.replaceChildren(form);
      if (plannerURL && !source && !branch && !transfer && !asStandard && !message) {
        const check = document.createElement('button');
        check.type = 'button';
        check.className = 'secondary';
        check.textContent = 'Check past work';
        check.onclick = () => {
          if (saving || replay || !form.elements.piece_title.reportValidity()) return;
          if (form.elements.image?.files.length || form.imagePayload?.()) {
            errorIn(form, 'Check past work before attaching media, or use Create task to keep the attachment.');
            return;
          }
          if (solutionSource({ criteria: form.elements.piece_criteria.value }, solutions)) {
            errorIn(form, 'Remove the existing link first, or use Create task to keep it.');
            return;
          }
          const review = document.createElement('form');
          review.method = 'post';
          review.action = plannerURL;
          const fields = new FormData(form);
          fields.set('action', 'single');
          for (const name of ['action', 'csrfmiddlewaretoken', 'piece_title', 'piece_criteria', 'owner', 'project']) {
            const input = document.createElement('input');
            input.name = name;
            input.type = 'hidden';
            input.value = fields.get(name) || '';
            review.append(input);
          }
          document.body.append(review);
          review.submit();
        };
        form.querySelector('button:not([type=button])').before(check);
      }
      if(asStandard){
        const criteria=form.elements.piece_criteria;
        if(!criteria.value)criteria.value=proposal+'\n';
        criteria.rows=4;
        const explain=document.createElement('small');
        explain.textContent='Describe the rule and how to check it. Keep the first line to propose it as a standard. A second member must accept the result first.';
        form.prepend(explain);
      }
      if(!source&&!branch&&!asStandard){
        first.querySelector('input').placeholder='What should happen next?';
        first.querySelector('textarea').placeholder='How can a teammate tell it works?';
        first.querySelector('textarea').rows=3;
      }
      if(!branch&&!transfer)suggestSolutions(form,source);
      (transfer?form.elements.project:first.querySelector('input')).focus();
    }catch{host.textContent='Couldn’t load the form. Reopen to try again.'}
  }

  let online = true;
  let signalTime=0;
  function updateToolIndicator(kind, value, text){
    const b=$('.ws-assist [data-spark-tools="'+kind+'"]');
    if(!b)return;
    b.classList.toggle('ws-signal',Boolean(value));
    if(value){
      b.title=text;
      b.setAttribute('aria-label',(kind==='room'?'Colab':'Agents')+' · '+text);
    }else{
      b.removeAttribute('title');
      b.removeAttribute('aria-label');
    }
  }
  async function sync(force=false,keepPanel=false) {
    if(!force && (document.hidden || syncRequest || saving)) return;
    syncRequest?.abort();
    const controller = new AbortController();
    syncRequest = controller;
    const timeout=setTimeout(()=>controller.abort(),9000);
    const json=async path=>{
      const response=await request(path,{signal:controller.signal});
      if(!response.ok) throw Error();
      return response.json();
    };
    try {
      const askSignals=!watching && !replay && Date.now()-signalTime>6500;
      const params=new URLSearchParams();
      if(libraryMode())params.set('votes','1');
      if(askSignals)params.set('signals','1');
      const latest=force?null:await json('/updates/'+(params.size?'?'+params:''));
      if(askSignals && latest){
        updateToolIndicator('room',latest.roomUnread,'New messages');
        updateToolIndicator('agents',latest.requests,latest.requests===1?'One request to review':latest.requests+' requests to review');
        signalTime=Date.now();
      }
      if(Array.isArray(latest?.members) && JSON.stringify(latest.members)!==JSON.stringify(members)){
        const before=new Set(members);
        members=latest.members;
        if(!replay)drawPeople(displayed.filter(t=>!t.archived&&t.state!=='group'));
        const newMember=members.find(name=>!before.has(name));
        if(newMember&&before.size)notify(newMember+' is now on the team');
      }
      if(latest?.hearts&&JSON.stringify(latest.hearts)!==JSON.stringify(live.hearts)){
        updateVotes(latest.hearts);
        if(sort==='hearts'&&libraryMode())renderMatches();
      }
      if(latest && latest.through!==live.through){live.through=latest.through;draw();}
      if(force || latest.revision!==live.revision) {
        const next=await json('/progress/data/?goal='+live.goal);
        if(controller!==syncRequest)return;
        if(next.member && next.member!==user){location.reload();return;}
        const events=next.history.filter(e=>e.id>live.revision);
        const changes=new Set(events.filter(e=>!['comment','connection'].includes(e.delta?.kind)).map(e=>e.task));
        const old=live.tasks.find(t=>t.id===selected);
        live=next;
        main.dataset.revision=next.revision;
        if(!replay) {
          if(watching && events.length) {
            selected=next.history.at(-1).task;
            filter='';
          }
          draw(changes);
          const fresh=tree.byId.get(selected);
          noteCounts(fresh);
          if((force && !keepPanel) || old?.id!==fresh?.id || changes.has(selected) || old?.state!==fresh?.state || old?.owner!==fresh?.owner || old?.archived!==fresh?.archived) inspect();
          else {
            if(events.some(e=>e.task===selected && e.delta?.kind==='comment'))showWorkNote();
            if($('#task-links') && fresh)$('#task-links').innerHTML=related(fresh);
          }
          const event=mode==='task'?events.findLast(e=>e.task===selected):events.at(-1);
          if(!force && event && !watching) {
            const action=event.delta?.kind==='comment'?'left a note':actionText(event.action);
            notify(person(event.actor)+' '+action+' · #'+event.task);
          }
        }
      }
      online=true;
      signal(true);
      return true;
    } catch {
      if(controller===syncRequest) { online=false; signal(false); }
      return false;
    } finally {
      clearTimeout(timeout);
      if(syncRequest===controller)syncRequest=null;
    }
  }

  document.addEventListener('paste',event=>{
    if(event.defaultPrevented||!box.isConnected||saving||replay||watching)return;
    const target=event.target;
    if(!(target instanceof Element))return;
    if(!box.contains(target)&&target.closest('form,dialog,input,textarea,[contenteditable]'))return;
    const focused=target.closest('form');
    let form=dialog.open?dialog.querySelector('form .shot-field')?.closest('form'):focused;
    // An open dialog owns the paste. Never send it to the task behind it.
    if(dialog.open&&!form?.pasteMedia)return;
    if(!dialog.open&&!form?.pasteMedia){
      if(mode==='path'||libraryMode()||$('#ws-inspect').hidden)return;
      if(target.closest('input,textarea,[contenteditable]')&&!target.closest('#ws-actions'))return;
      form=null;
    }
    const media=pastedMedia(event.clipboardData);
    if(!media)return;
    event.preventDefault();
    const warn=message=>{
      if(dialog.open)errorIn($('#ws-content'),message);
      else notify(message);
    };
    if(media.error){warn(media.error);return;}
    if(!form){
      const attach=$('#task-tools [data-attach]');
      if(!attach){notify('Select a task with Attach available, then paste again.');return;}
      attach.click();
      form=dialog.querySelector('form[data-command="attach"]');
    }
    if(!form?.pasteMedia)return;
    const oldError=dialog.open&&$('#ws-content').querySelector(':scope > .error');
    if(oldError)oldError.remove();
    try{
      if(!form.pasteMedia(media.file))warn('Clear the current file before pasting another.');
    }catch{warn('Choose a file using the image or video button in this browser.');}
  });
  box.addEventListener('input',e=>{
    const f=e.target.form;
    if(!f?.dataset.draft)return;
    const fields = [...f.querySelectorAll('textarea,input:not([type=hidden],[type=file],[type=checkbox]),select')];
    drafts.set(f.dataset.draft,fields.map(n=>[n.name,n.value]));
  });
  box.addEventListener('submit',async e=>{
    const f=e.target, action=f.dataset.command;
    if(!action) return;
    e.preventDefault();
    if(saving||replay)return;
    if(action==='archive' && !f.dataset.confirmed){confirmRemoval(f);return;}
    const payload=new FormData(f,e.submitter);
    payload.delete('image');
    const photo=f.imagePayload?.();
    if(f.elements.image?.files.length && !photo){errorIn(f,'Wait for the media preview before posting.');return;}
    if(photo)payload.set('image',photo,photo.type.startsWith('video/')?'clip.'+photo.type.slice(6):'screenshot.png');
    const body=photo?payload:new URLSearchParams(payload);
    const dismiss=action==='split';
    if(dismiss && body.get('owner'))body.set('participants',body.get('owner'));
    body.delete('owner');
    saving=true;
    syncRequest?.abort();
    const buttons=[...f.querySelectorAll('button')];
    for(const button of buttons)button.disabled=true;
    f.setAttribute('aria-busy','true');
    try {
      const result=await request(f.getAttribute('action'),{method:'POST',headers:{'X-Spark':'workspace'},body});
      if(!result.ok) {
        const message=getDoc(await result.text()).querySelector('main .error')?.textContent || 'Couldn’t save. Check the task and try again.';
        errorIn(f,message);
        if(result.status===409) {
          notify(message);
          if(dismiss) {
            const current=await taskPage(live.goal);
            const replacement=command(current,live.goal,'split');
            if(replacement) f.elements.version.value=replacement.elements.version.value;
          }
          await sync(true);
        }
        return;
      }
      const stillTyping=action==='discuss' && f.elements.message.value!==body.get('message');
      if(!stillTyping)drafts.delete(f.dataset.draft);
      if(action==='discuss'){
        if(!stillTyping)f.elements.message.value='';
        f.querySelector('.error')?.remove();
        const refreshed=await sync(true,true);
        if(f.isConnected){
          const log=$('#task-conversation .messages');
          log.scrollTop=log.scrollHeight;
          f.elements.message.focus({preventScroll:true});
        }
        notify(refreshed?'Reply posted':'Posted · Waiting for the latest messages');
        return;
      }
      if(['archive','attach','handoff','release'].includes(action)&&dialog.open)dialog.close();
      if(action==='archive' || action==='restore'){
        who=filter='';
        if(mode==='task')mode='map';
        setFocus();
      }
      const created=dismiss && result.headers.get('content-type')?.includes('application/json')?(await result.json()).created:null;
      if(dismiss){dialog.close();project=who=filter='';if(mode!=='board')mode='map';}
      const before = new Set(live.tasks.map(t=>t.id));
      const refreshed=await sync(true);
      if(!refreshed){
        f.remove();
        notify('Saved. Waiting to reconnect for the latest status.');
        return;
      }
      if(dismiss) {
        const added=live.tasks.find(t=>created?t.id===created:!before.has(t.id)&&t.title===body.get('piece_title').trim()&&t.criteria===body.get('piece_criteria').trim());
        if(added) { selected=added.id; setFocus(); inspect(); }
      }
      if(!matches(tree.byId.get(selected)))project=who='';
      if(filter && tree.byId.get(selected)?.state!==filter) { filter='';  }
      if(dismiss || !filter) draw(new Set([selected]));
      notify(({attach:'File attached',discuss:'Reply posted',archive:'Task removed · Find it under Removed',restore:'Task restored',handoff:'Assigned to '+person(tree.byId.get(selected)?.owner),claim:'Claimed · now in progress',distribute:'Open work assigned',release:'Task returned to open',split:body.has('branch')?'Branch created':body.has('reuse')?'Implementation task created':'Task added',submit:'Sent for review',
        peer_start:body.get('peer_mode')==='history'?'History checked':'Peer review queued',
        peer_ask:'Question sent to the author',peer_answer:'Reply saved for review',
        review:body.get('decision')==='accepted'?'Result accepted':'Changes requested'})[action]);
    } catch {
      errorIn(f,'Save unconfirmed. Check the current task before retrying.');
    } finally {
      f.removeAttribute('aria-busy');
      for(const button of buttons)button.disabled=false;
      saving=false;
    }
  });
  box.addEventListener('click',e=>{
    const b=e.target.closest('button');
    if(!b||saving)return;
    const d=b.dataset;
    if(d.sparkTools){
      const task=d.scope==='task'?tree.byId.get(selected):null;
      window.dispatchEvent(new CustomEvent('spark:tools',{detail:{
        kind:d.sparkTools,taskId:task?.id??null,messageId:d.message?Number(d.message):undefined,
        title:task?.title||$('#ws-title').textContent,tasks:live.tasks,member:user,
        makeTask:message=>addTask(null,false,null,false,message),
      }}));
    }
    else if('firstGuide' in d)showGuide();
    else if('firstTask' in d)addTask();
    else if('invite' in d)invite();
    else if('unread' in d)showCatchUp();
    else if('pass' in d)passTask(Number(d.pass));
    else if('backMap' in d){
      enterMode('map');
      $('.ws-stage').scrollIntoView({block:'start'});
      $('.ws-modes [data-mode=map]').focus({preventScroll:true});
    }
    else if(b.id==='visit-toggle'){
      visitOpen=!visitOpen;
      if(visitOpen && marked.size && !marked.has(selected))stepVisit(0);
      else newWork();
    }
    else if('visitClose' in d){visitOpen=false;newWork();$('#visit-toggle').focus();}
    else if(d.visitStep)stepVisit(Number(d.visitStep));
    else if(d.visitTask){choose(Number(d.visitTask));enterMode('task');$('.ws-stage').scrollIntoView({block:'start'});}
    else if('dial' in d){dial=!dial;setFocus();draw();}
    else if(d.heart)vote(b);
    else if(d.linkTask)linkDialog(Number(d.linkTask));
    else if(d.linkResult)linkDialog(null,Number(d.linkResult));
    else if(d.unlink){
      const edge=edges.find(e=>e.link?.id===Number(d.unlink));
      if(edge)linkDialog(edge.to,edge.result,edge.link.id);
    }
    else if('actor' in d){actorFilter=d.actor;filterHistory();}
    else if('back' in d)choose(trail.pop(),false,true);
    else if(d.show)choose(Number(d.show));
    else if('compare' in d)enterMode('task');
    else if(d.newArm)addTask(null,false,tree.byId.get(Number(d.newArm)));
    else if (d.task) choose(Number(d.task),true);
    else if('removed' in d) removedPanel();
    else if('cancel' in d) dialog.close();
    else if(d.removedId){dialog.close(); choose(Number(d.removedId),true);}
    else if(d.mode) enterMode(d.mode);
    else if(d.evidence)historyPanel(Number(d.evidence));
    else if('history' in d)historyPanel();
    else if('propose' in d)addTask(null,true);
    else if(d.snippet){snippet=d.snippet;renderDesign(b.closest('.kit-inline'));}
    else if(d.project){const solution=solutions.find(row=>row.id===Number(d.project));if(solution)addTask(solution,false,null,true);}
    else if(d.result||d.use){
      const f=solutions.find(row=>row.id===Number(d.result||d.use));
      if(!f || replay)return;
      if(d.result)readSolution(f);else addTask(f);
    }
    else if('stepIndex' in d)walk(Number(d.stepIndex));
    else if('walk' in d)walk(pathIndex+Number(d.walk));
    else if('top' in d)$('#spark-path').scrollIntoView({block:'start'});

    else if ('copyTaskLink' in d) copyTaskLink(b);
    else if ('findTask' in d) findTask();
    else if ('owner' in d) {
      who=who===d.owner?'':d.owner;
      filter='';

      const match=displayed.find(t=>!t.archived && t.state!=='group' && matches(t));
      if(match)choose(match.id);
      else draw();
    }
    else if ('filter' in d) {
      if(!d.filter)project=who='';
      filter=filter===d.filter?'':d.filter;
      const match=displayed.find(t=>!t.archived && t.state!=='group' && matches(t) && (!filter||t.state===filter));
      if (match) choose(match.id);
      else draw();
    }
    else if (b.id==='ws-watch') {
      if(replay)toggleReplay();
      if(mode!=='board')mode='map';
      watching=!watching;
      project=filter=who='';
      if(watching)dial=false;
      if(watching) selected=live.history.at(-1)?.task || selected;
      setFocus();
      draw();
      inspect();
      box.scrollIntoView({block:'start'});
    }
    else if(b.id==='ws-zoom'){
      enterMode(mode==='task'?'map':'task');
      $('.ws-stage').scrollIntoView({block:'start'});
    }
    else if (b.id==='ws-full')historyPanel();
    else if (b.id==='activity-unread')showCatchUp();
    else if (b.id==='ws-add')addTask();
    else if (b.id==='ws-plan' && plannerURL)location.assign(plannerURL);
    else if (b.id==='ws-close')dialog.close();
    else if (b.id==='ws-replay' || 'return' in d)toggleReplay();
    else if (b.id==='ws-play')timer ? pause() : play();
    else if ('retry' in d)inspect();
  });
  $('.ws-player input').addEventListener('input',e=>{ const next=Number(e.target.value);pause();showStep(next); });
  window.addEventListener('spark:refresh',()=>{signalTime=0;sync(true,true);});
  window.addEventListener('spark:signals',()=>{signalTime=0;sync();});
  window.addEventListener('spark:open',async event=>{
    const id=Number(event.detail?.taskId);
    if(!Number.isSafeInteger(id)||id<1||saving)return;
    if(!live.tasks.some(t=>t.id===id))await sync(true,true);
    if(!live.tasks.some(t=>t.id===id)){
      notify('This task is unavailable in this workspace.');
      return;
    }
    if(replay)toggleReplay();
    watching=false;
    dial=false;
    mode='map';
    who=filter=project='';
    choose(id,true);
  });
  document.addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.isComposing||e.repeat||e.altKey||e.ctrlKey||e.metaKey||e.key!=='/')return;
    if(saving||watching||replay||document.querySelector('dialog[open]'))return;
    if(e.target.closest?.('input,textarea,select,[contenteditable]'))return;
    e.preventDefault();
    findTask();
  });
  document.addEventListener('visibilitychange',()=>{
    if(document.hidden)pause();
    else sync();
  });
  window.addEventListener('pageshow',e=>{ if(e.persisted)location.reload(); });
  window.addEventListener('online',()=>sync());
  window.addEventListener('offline',()=>{online=false;signal(false)});
  if (watching) selected=live.history.at(-1)?.task || selected;
  draw();
  inspect();
  signal(true);
  setInterval(()=>sync(),2500);
}
