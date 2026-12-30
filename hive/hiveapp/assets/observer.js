// Read-only by design. Only authenticated GETs to the observer feed.
const $ = id => document.getElementById('ob-'+id);
const host=document.getElementById('ob');
const states={done:'Accepted',review:'In review',working:'In progress',open:'Open'};
const h = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const when = t => t ? new Date(t).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}) : '';
const person = name => name;
const badges = key => '<span class="ob-badge s-'+key+'"><i></i>'+states[key]+'</span>';
let live=null, selected=Number(new URL(location.href).searchParams.get('focus'))||null, scope='all', stage='', query='', show=false, pending=null, index=new Map(), rendered='';
const name=id=>index.get(id)?.title || 'Unavailable task';
const reference=id=>'<a class="ob-ref" href="/?view=task&amp;focus='+id+'"><span>#'+id+'</span> '+h(name(id))+' ↗</a>';
const pick=(id,label,cls='')=>'<button class="ob-pick '+cls+'" data-select="'+id+'" aria-pressed="'+(selected===id)+'">'+label+'</button>';

function drawRibbon(){
  const rows=live.tasks;
  const counts=Object.fromEntries(Object.keys(states).map(k=>[k,rows.filter(t=>t.state===k).length]));
  $('counts').innerHTML='<b>'+counts.done+'</b> / '+rows.length;
  $('dots').innerHTML=[...rows].sort((a,b)=>a.id-b.id).map(t=>
    '<button data-dot="'+t.id+'" class="s-'+t.state+'" title="'+h('#'+t.id+' · '+t.title+' · '+states[t.state])+'" aria-label="'+
    h('#'+t.id+' '+t.title+', '+states[t.state])+'" aria-pressed="'+(t.id===selected)+'"><i></i></button>').join('');
  $('filter').innerHTML=Object.entries(states).map(([k,label])=>
    '<button data-stage="'+k+'" aria-pressed="'+(stage===k)+'" title="Toggle '+label.toLowerCase()+' tasks">'+badges(k)+' <b>'+counts[k]+'</b></button>').join('');
}
function drawList(){
  for (const b of host.querySelectorAll('[data-scope]')) b.setAttribute('aria-pressed',String(b.dataset.scope===scope));
  const rows=live.tasks.filter(t=>(!stage || t.state===stage) && (scope!=='recent' || t.last>live.baseline)
      && ('#'+t.id+' '+t.title+' '+person(t.owner)+' '+person(t.actor)).toLowerCase().includes(query));
  $('total').textContent=rows.length+' '+(rows.length===1?'task':'tasks');
  if(!rows.some(t=>t.id===selected))selected=rows[0]?.id ?? null;
  $('list').innerHTML=rows.map(t=>{
    const action=t.action ? h(person(t.actor))+' · '+h(t.action) : 'No activity yet';
    return pick(t.id,'<span class="ob-num">#'+t.id+'</span><span class="ob-line"><strong>'+h(t.title)+'</strong><span class="ob-by">'+action+
      (t.at?' &nbsp;·&nbsp; '+h(when(t.at)):'')+'</span></span>'+badges(t.state));
  }).join('') || '<div class="ob-empty">'+(query||stage?'No tasks match these filters.':'No new activity since observation began. Keep working in Spark and changes will appear here.')+'</div>';
}
function summary(){
  const m=show && live.revealed ? live.comparison : null;
  $('paired').textContent=live.paired
    ? 'Blind comparison · '+live.pairCount+' tasks · Since revision '+live.pairBaseline
    : 'Comparison paused · Original Graph history available';
  $('stats').hidden=!m;
  $('next').hidden=!m?.different;
  $('stats').innerHTML='';
  if(!m)return;
  const stat=(n,label,cls='')=>'<div class="ob-stat '+cls+'"><b>'+n+'</b><span>'+label+'</span></div>';
  $('stats').innerHTML=stat(m.different,'Disagree','ob-diff')+stat(m.same,'Same pick')+stat(m.passes,'Both pass')+
    (m.scored?stat(m.graph+' / '+m.scored,'Graph hits','ob-a')+stat(m.chimera+' / '+m.scored,'Graph + Chimera hits','ob-b')+
    '<p class="ob-muted">Later links on '+m.settled+' of '+m.different+' disagreements. A match tells us which source was used.</p>':
    '<p class="ob-muted">Waiting for the first new source link. No tasks scored yet.</p>');
}
function pairedView(t){
  if(!t||!live.comparison)return '';
  const c=live.comparison.cases[t.id];
  if(!c)return '<p>This task was already complete when the comparison began.</p>';
  const labels={terms:'Shared wording',topic:'Related topic',exact:'Title match',lineage:'Family support'};
  const via={extra:'Related work matches another part of the task',linked:'Connected to a source already in use',shared:'Related work shares the same clue'};
  const side=(label,cls,p)=>{
    const hit=p && c.later.includes(p.source);
    let html='<div class="ob-arm '+cls+'"><div class="ob-ghead"><b>'+label+'</b>'+
      (hit?'<span class="ob-hit">Matched</span>':'')+'</div>';
    if(!p)html+='<p>Passed · No clear match</p>';
    else if(p.unavailable)html+='<p>Source unavailable</p>';
    else {
      html+=reference(p.source);
      if(p.path){
        html+='<p>'+via[p.via]+'</p><div class="ob-path" aria-label="Accepted solution path">'+
          p.path.map(i=>'<a href="/?view=task&amp;focus='+i+'" title="'+h(name(i))+'">#'+i+'</a>').join('<span>↔</span>')+'</div>';
      } else html+='<p>'+labels[p.reason]+'</p>';
    }
    return html+'</div>';
  };
  const badge=c.different?'Disagree':c.graph?'Same pick':'Both pass';
  return '<div class="ob-ghead"><span class="ob-eyebrow">#'+t.id+' · Locked at r'+c.revision+'</span>'+
    '<span class="ob-verdict '+(c.different?'ob-diff':'')+'">'+badge+'</span></div>'+
    side('Graph','ob-a',c.graph)+side('Graph + Chimera','ob-b',c.chimera)+
    (c.later.length?'<div class="ob-key">Linked after prediction</div>'+c.later.map(id=>reference(id)+(t.links.includes(id)?'':'<p>Link removed since.</p>')).join(''):
      '<p class="ob-outcome">'+(c.closed?'Closed without a new eligible link.':'Waiting for a new eligible source link.')+'</p>');
}
function detail(){
  const t=index.get(selected);
  $('detail').hidden=!t;
  if (t) {
    const before=t.first===t.state?'':states[t.first]+' → ';
    $('detail').innerHTML='<div class="ob-ghead"><span class="ob-eyebrow">Task #'+t.id+'</span>'+badges(t.state)+'</div><h2>'+h(t.title)+'</h2>'+
      '<div class="ob-meta">'+h(person(t.owner)||'Unassigned')+' &nbsp;·&nbsp; '+before+states[t.state]+'</div>'+
      '<div class="ob-key">Recorded sources &amp; branches</div>'+
      (t.links.map(reference).join('')||'<p>No connections recorded.</p>')+
      '<div class="ob-destinations"><a class="ob-open" href="/?view=task&amp;focus='+t.id+'">Open task in Spark ↗</a>'+
      '<a class="ob-open" href="/?focus='+t.id+'">Galaxy</a><a class="ob-open" href="/?map=dial&amp;focus='+t.id+'">Dial</a></div>';
  }
  summary();
  $('reveal').hidden=!show;
  $('show').textContent=show?'Hide picks':'Reveal picks';
  $('show').setAttribute('aria-expanded',String(show));
  if(!show || !live.revealed) {
    $('reveal').textContent=show?'Reading saved picks…':'';
    return;
  }
  const open=$('reveal').querySelector('details')?.open;
  let html=pairedView(t)+'<details class="ob-history"'+(open?' open':'')+'><summary>Original Graph history</summary>';
  if (t){
    const words={exact:'Title match',terms:'Shared wording',topic:'Related topic'};
    html+='<div class="ob-key">First look · #'+t.id+' · revision '+t.since+'</div>';
    html+=t.picks.map(p=>{
      const later=t.newLinks.includes(p.source);
      const status=later?(t.links.includes(p.source)?'Linked later':'Linked later, now removed'):'No later link recorded';
      return '<div class="ob-pair"><b>'+(p.kind==='solution'?'Possible reuse':'Compare approaches')+'</b>'+
        reference(p.source)+'<span>'+words[p.reason]+' · '+(p.a&&p.b?'Both rankings':p.a?'Title ranking':'Graph ranking')+
        '</span><div class="'+(later?'ob-hit':'ob-muted')+'">'+status+'</div></div>';
    }).join('')||'<p>'+(t.first==='done'?'Already accepted on first sight. No prediction.':'Graph found no new match with enough title evidence.')+'</p>';
    const other=t.newLinks.filter(id=>!t.picks.some(p=>p.source===id));
    if(other.length)html+='<div class="ob-key">Other links added later</div>'+other.map(reference).join('');
  }
  const now=live.rounds.findLast(r=>!r.end);
  html+='<div class="ob-queue"><div class="ob-key">Queue comparison · oldest review first</div>'+
    (now?.focus?reference(now.focus):'<p>No current pick.</p>');
  const past=live.rounds.filter(r=>r.end).slice(-6).reverse();
  if(past.length){
    html+=past.map(r=>'<p>At revision '+r.revision+' · '+(r.focus?'Picked #'+r.focus:'No pick')+
      '<br>Next changes · '+(r.moved.map(n=>'#'+n).join(', ')||'Task left the board')+'</p>').join('');
  }else html+='<p>Waiting for the first new task or change of status.</p>';
  $('reveal').innerHTML=html+'</div></details>';
}
function draw(){
  if(!live)return;
  const focused=document.activeElement;
  const key=['select','stage','dot'].find(k=>focused?.dataset[k]!==undefined);
  const position=$('list').scrollTop;
  drawList();drawRibbon();detail();
  $('list').scrollTop=position;
  if(key)host.querySelector('[data-'+key+'="'+focused.dataset[key]+'"]')?.focus({preventScroll:true});
  $('start').textContent='Observation began '+when(live.start)+' at revision '+live.baseline+'. Existing work forms the starting point.';
}
function status(message,ok=false){
  $('signal').textContent=message;
  $('signal').classList.toggle('is-live',ok);
  $('stamp').textContent=ok?'Read only · Revision '+live.revision:'No live data';
}
function clear(){
  live=null;rendered='';index.clear();
  for(const id of ['detail','list','dots','reveal','filter','counts','start','stats','paired'])$(id).replaceChildren();
  $('dashboard').hidden=true;
}
async function refresh(force=false){
  if (pending && !force)return;
  pending?.abort();
  const controller=new AbortController();
  pending=controller;
  const timeout=setTimeout(()=>controller.abort(),9000);
  try{
    const response=await fetch(host.dataset.feed+(show?'?show=1':''),{cache:'no-store',signal:controller.signal,credentials:'same-origin'});
    if (pending!==controller)return;
    if(response.redirected || [401,403,404].includes(response.status)){
      clear();status('Session ended');return;
    }
    if(!response.ok)throw Error();
    const data=await response.json();
    if(pending!==controller)return;
    if(!data.live){clear();status('Observer paused');return;}
    live=data;
    const mark=[data.start,data.revision,data.revealed,data.paired,data.pairBaseline].join('-');
    if(mark!==rendered){
      index=new Map(live.tasks.map(t=>[t.id,t]));
      $('dashboard').hidden=false;
      const fromLink=!rendered && selected!==null;
      draw();rendered=mark;
      if(fromLink){
        const row=$('list').querySelector('[aria-pressed=true]');
        if(row)$('list').scrollTop+=row.getBoundingClientRect().top-$('list').getBoundingClientRect().top;
      }
    }
    status('Observing',true);
  }catch{
    if(pending===controller){clear();status('Reconnecting');}
  }finally{clearTimeout(timeout);if(pending===controller)pending=null;}
}
host.addEventListener('click',e=>{
  const b=e.target.closest('button');
  if(!b||!live)return;
  const d=b.dataset;
  if(b.id==='ob-show'){
    show=!show;
    if(!show){live.revealed=false;for(const t of live.tasks)delete t.picks;delete live.rounds;delete live.comparison;rendered='';}
    detail();refresh(true);return;
  }
  const next=b.id==='ob-next';
  if(next){
    const different=live.tasks.filter(t=>live.comparison?.cases[t.id]?.different);
    if(!different.length)return;
    const here=different.findIndex(t=>t.id===selected);
    selected=different[(here+1)%different.length].id;
  }
  if(d.dot||next){
    if(d.dot)selected=+d.dot;
    query='';$('search').value='';stage='';scope='all';
  } else if(d.select)selected=+d.select;
  else if(d.scope)scope=d.scope;
  else if(d.stage)stage=stage===d.stage?'':d.stage;
  else return;
  draw();
  if(d.dot||next)$('list').querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
  if(next)$('detail').scrollIntoView({block:'nearest'});
  if((d.select||d.dot||next)&&matchMedia('(max-width:820px)').matches)$('detail').scrollIntoView({block:'start'});
});
$('search').addEventListener('input',e=>{query=e.target.value.trim().toLowerCase();draw();});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh(true);});
window.addEventListener('pagehide',()=>{pending?.abort();show=false;clear();});
window.addEventListener('pageshow',e=>{if(e.persisted)refresh(true);});
setInterval(()=>{if(!document.hidden)refresh();},4000);
refresh();
