// Run from Spark with node --test nectar/tests/constellation.test.mjs.
// Use the installed sources and actual stage names without serving a page.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('../dist/views/constellation.js',import.meta.url),'utf8');
const model=new URL('../../hive/hiveapp/assets/progress-model.js',import.meta.url);
const moduleSource=source.replace('/assets/progress-model.js',model.href)+
  '\nexport {taskGroups,taskDetails,labelText,layoutWork,overlaps};';
const {taskGroups,taskDetails,labelText,layoutWork,overlaps,constellation}=await import(
  'data:text/javascript;base64,'+Buffer.from(moduleSource).toString('base64'));

const task=id=>({id,state:'working',title:'Test the hinge '+id,owner:'maker-'+id});
const tasks=n=>Array.from({length:n},(_,i)=>task(i+1));
const branch=(from,to)=>({kind:'branch',from,to});
const changes=[{task:1,actor:'maker-1',action:'claimed',at:'2023-02-01T22:52:00Z'},
  {task:1,actor:'maker-2',action:'reviewed',at:'2023-02-02T18:35:00Z'},
  {task:99,actor:'outside',action:'invisible'}];

test('roots stay in place as new stars arrive and forks stay near their parent',()=>{
  const existing=taskGroups(tasks(32),[]);
  const expanded=taskGroups(tasks(36).reverse(),[branch(1,35),branch(35,36)]);
  for(const p of existing){
    const q=expanded.find(row=>row.id===p.id);
    assert.deepEqual([p.x,p.y,p.z],[q.x,q.y,q.z]);
  }
  assert.equal(expanded.find(p=>p.id===36).root,1);
  for(const [from,to] of [[1,35],[35,36]]){
    const p=expanded.find(p=>p.id===to),q=expanded.find(p=>p.id===from);
    const separation=Math.hypot(p.x-q.x,p.y-q.y);
    assert.ok(separation>.1&&separation<.25);
  }
  assert.deepEqual(existing,taskGroups(tasks(32).reverse(),[]));
});

test('filtering a parent, circular edges and crowded families keep every visible task',()=>{
  const verify=(list,links)=>{
    const points=taskGroups(list,links);
    assert.equal(points.length,list.length);
    assert.deepEqual(new Set(points.map(p=>p.id)),new Set(list.map(t=>t.id)));
    assert.ok(points.every(p=>Number.isFinite(p.x+p.y+p.z+p.angle+p.r)&&p.r<1.1));
  };
  verify([],[]);
  verify(tasks(4),[branch(9,1),branch(1,2),branch(2,1),branch(2,3),branch(3,3)]);
  verify(tasks(1000),Array.from({length:999},(_,i)=>branch(Math.floor(i/4)+1,i+2)));
  verify(tasks(1000),[]);
});

test('only the task owner, latest visible action and permitted counts reach the labels',()=>{
  const list=[{...task(1),sharedNoteCount:2,myNoteCount:3}, {...task(2),owner:''}];
  const info=taskDetails(list,changes,new Map(),false);
  assert.equal(info.get(1).action,'maker-2 · reviewed');
  assert.match(info.get(1).summary,/maker-1 · In progress/);
  assert.match(info.get(1).summary,/Notes · 2 shared · 3 private/);
  assert.equal(info.has(99),false);
  assert.match(info.get(2).summary,/Unassigned/);
  assert.equal(info.get(2).action,'');
  assert.equal(info.get(2).notes,'');
  const watching=taskDetails(list,changes,new Map(),true);
  assert.doesNotMatch(watching.get(1).summary,/private|claimed|outside/);
  const unread=taskDetails(list,[],new Map([[1,{events:[changes[0]]}]]),false);
  assert.match(unread.get(1).summary,/^Unread · .*maker-1 · claimed/);
});

const measureText=s=>({width:Array.from(s).length*6.4});
test('phone labels preserve the action, date and note status without clipping words',()=>{
  const t={...task(1),sharedNoteCount:2,myNoteCount:1};
  const year=new Date().getFullYear();
  const comment={task:1,actor:'reed',action:'wrote “This should stay in the thread”',
    delta:{kind:'comment'},at:year+'-03-07T12:00:00Z'};
  for(const [event,expected] of [
    [comment,'comment'],
    [{...comment,delta:null},'comment'],
    [{...comment,delta:null,actor:'a-very-long-handle',action:'submitted a result for independent review'},'submitted'],
    [{...comment,delta:null,at:'2021-12-19T13:42:00Z',action:'requested changes'},'revision request']
  ]){
    const info=taskDetails([t],[event],new Map(),false).get(1);
    for(const width of [154,158,182,199,248]){
      const b=labelText({measureText},{task:t,info},width,2);
      assert.ok(b.action.endsWith(expected));
      if(expected==='comment'&&width>=182)assert.equal(b.action,'reed · comment');
      assert.ok(b.date&&(b.date===info.date||b.date===info.shortDate));
      assert.doesNotMatch(b.action+b.date+b.notes,/…|wrote|thread/);
      assert.match(b.notes,/2 shared · 1 private/);
      assert.ok(measureText(b.notes).width+(b.noteIcon?14:0)<=b.w-21);
      if(!b.splitDate)assert.ok(measureText(b.action+b.date).width+8<=b.w-21);
    }
    const watching=taskDetails([t],[event],new Map(),true).get(1);
    assert.doesNotMatch(JSON.stringify(watching),/private|thread/);
    assert.equal(watching.total,2);
  }
});

test('reading-distance cards fit the viewport, respect controls and do not overlap',()=>{
  for(const [width,height] of [[292,303],[390,330],[746,418],[1200,575]]){
    const list=tasks(8).map(t=>({...t,myNoteCount:2,sharedNoteCount:3,
      title:'Revisit a very long task title and compare accepted versions',
      owner:'An-extremely-long-handle-'+t.id}));
    const info=taskDetails(list,changes,new Map(),false);
    const projected=list.map((t,i)=>({x:width*(.32+.09*i),y:height*(.45+(i%3)*.06),
      task:t,root:i<3?1:t.id,info:info.get(t.id),selected:i===0}));
    const controls=[{x:width-152,y:0,w:152,h:46},{x:0,y:0,w:122,h:39}];
    const obstacles=controls.concat(projected.map(p=>({x:p.x-12,y:p.y-12,w:24,h:24,point:p})));
    const labels=layoutWork({measureText},projected,obstacles,width,height,
      {zoom:2.1,anchor:1,free:false},false);
    assert.ok(labels.some(b=>b.task.id===1),'missing focus at '+width);
    for(const [i,b] of labels.entries()){
      assert.ok(b.x>=0&&b.y>=0&&b.x+b.w<=width&&b.y+b.h<=height);
      assert.ok(!controls.concat(labels.slice(i+1)).some(c=>overlaps(c,b)));
      assert.ok(b.lines.every(l=>measureText(l).width<=b.w-21));
    }
  }
});

// A deliberately small in-memory canvas checks inputs, navigation and
// repaint boundaries. It does not stand in for visual browser checks.
function fixture(){
  const frames=new Map(),controls=[],created=[];
  let sequence=0;
  class Element{
    constructor(){
      this.attrs={};this.style={};this.events={};this.hidden=false;
      this.classList={toggle(){}};
    }
    setAttribute(k,v){this.attrs[k]=String(v);}
    addEventListener(name,callback){this.events[name]=callback;}
    replaceChildren(...items){this.items=items;}
    click(){if(!this.disabled)this.onclick();}
  }
  class Surface extends Element{
    constructor(){
      super();this.clientWidth=720;this.clientHeight=416;
      const check=(...args)=>assert.ok(args.every(Number.isFinite));
      const ctx=this.ctx={
        text:[],arcs:[],measureText,paints:0,clearRect(){ctx.text.length=ctx.arcs.length=0;},drawImage(){ctx.paints++;},
        createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4)}),putImageData(){},
        createRadialGradient(...args){check(...args);return {addColorStop(){}};},
        fillText(text,x,y){check(x,y);ctx.text.push({text,x,y});},
        arc(...args){check(...args);ctx.arcs.push(args);},moveTo:check,lineTo:check,quadraticCurveTo:check,roundRect:check,
        fillRect:check,setTransform:check,scale:check,save(){},restore(){},beginPath(){},fill(){},stroke(){}
      };
    }
    getContext(){return this.ctx;}
    setPointerCapture(){}
  }
  const host=new Element(),canvas=new Surface(),elements={canvas};
  host.querySelector=selector=>elements[selector]??=new Element();
  for(let i=0;i<4;i++)controls.push(new Element());
  host.querySelectorAll=()=>controls;
  const motion=Object.assign(new Element(),{matches:true});
  Object.assign(globalThis,{
    document:Object.assign(new Element(),{documentElement:{dataset:{theme:'dark'}},
      createElement(){const c=new Surface();created.push(c);return c;}}),
    window:new Element(),devicePixelRatio:1,
    Option:class extends Element{constructor(text,value){super();Object.assign(this,{text,value});}},
    matchMedia:()=>motion,getComputedStyle:()=>({getPropertyValue:()=>''}),
    requestAnimationFrame:cb=>{frames.set(++sequence,cb);return sequence;},
    cancelAnimationFrame:id=>frames.delete(id),
    ResizeObserver:class {observe(){}},
    IntersectionObserver:class {constructor(cb){this.cb=cb;}observe(){this.cb([{isIntersecting:true}]);}}
  });
  const selected=[],opened=[];
  const update=constellation(host,(id,jump)=>selected.push([id,jump]),id=>opened.push(id));
  const key=k=>canvas.onkeydown({key:k,preventDefault(){}});
  return {elements,canvas,controls,frames,selected,opened,update,key,motion,
    scene:created[0].ctx,drawn:()=>created[0].ctx.text.map(b=>b.text).join(' ')};
}

test('motion, task selection, zoom, Watch, focus and filtered views stay in sync',()=>{
  const {elements,canvas,controls,frames,selected,opened,update,key,scene,drawn}=fixture();
  const [,plus,reset,motion]=controls;
  const list=tasks(5);
  Object.assign(list[0],{sharedNoteCount:2,myNoteCount:3});
  const links=[branch(1,2),{from:4,to:1,kind:'solution'},{from:1,to:99,kind:'solution'}];
  const paint=(readonly=false)=>update(list,links,1,false,readonly,new Map(),changes);
  paint();
  assert.equal(frames.size,0,'reduced motion is respected at startup');
  assert.equal(elements['[data-local]'].textContent,'Connections · 2');
  assert.doesNotMatch(drawn(),/Test the hinge|reviewed|Notes/);
  plus.click();plus.click();
  assert.match(drawn(),/Test the hinge 1/);
  assert.match(drawn(),/maker-1/);
  assert.match(drawn(),/maker-2 · reviewed/);
  assert.match(drawn(),/2 shared · 3 private/);
  key('PageDown');assert.equal(selected[0][1],false);
  key('Enter');assert.deepEqual(opened,[1]);
  elements['[data-local]'].click();assert.equal(elements.select.items.length,3);
  key('Escape');assert.equal(elements.select.items.length,5);
  reset.click();key('ArrowRight');key('ArrowDown');key('Home');
  motion.click();assert.equal(frames.size,1);
  const staticPaints=scene.paints;
  const tick=frames.values().next().value;frames.clear();tick(120);
  assert.equal(scene.paints,staticPaints,'light animation should reuse the composed scene');
  motion.click();
  paint(true);
  key('Enter');assert.deepEqual(opened,[1]);
  assert.ok(elements['[data-open]'].hidden);
  assert.doesNotMatch(elements['.visit-sr'].textContent,/private/);
  assert.doesNotMatch(elements.select.items[0].attrs['aria-label'],/private/);
  update(list,links,1,true);
  assert.ok(elements['[data-local]'].hidden);
  canvas.clientWidth=320;canvas.clientHeight=303;
  update([],links,1,false);assert.ok(elements.select.disabled);
  update(list.slice(1),links,1,false);
  assert.equal(elements.select.value,'');
  assert.equal(elements['[data-local]'].disabled,true);
  key('PageDown');assert.equal(selected.at(-1)[0],2);
  update(tasks(350),[],24,false);
  key('+');key('+');
  assert.equal(elements.select.items.length,350);
  assert.match(drawn(),/Test the hinge 24/);
});

test('picking a label, dragging, cancelling and pinching never trigger one another',()=>{
  const {elements,canvas,controls,frames,selected,opened,update,scene}=fixture();
  const paint=id=>update(tasks(2),[branch(1,2)],id);
  const pointer=(type,pointerId,x,y,pointerType='touch')=>canvas['on'+type]({
    type,pointerId,pointerType,isPrimary:pointerId===1,button:0,
    clientX:x,clientY:y,offsetX:x,offsetY:y
  });
  const pressLabel=(text,end)=>{
    const b=scene.text.find(item=>item.text===text);
    assert.ok(b,'missing label '+text);
    pointer('pointerdown',1,b.x+3,b.y-6);
    pointer(end,1,b.x+3,b.y-6);
  };
  paint(1);
  pressLabel('#2','pointercancel');
  assert.deepEqual(selected,[]);
  pressLabel('#2','pointerup');
  assert.deepEqual(selected,[[2,undefined]]);
  paint(2);
  pressLabel('#2','pointerup');
  assert.deepEqual(opened,[2]);
  const b=scene.text.find(item=>item.text==='#2');
  pointer('pointerdown',1,b.x+3,b.y-6,'mouse');
  pointer('pointermove',1,b.x+37,b.y-46,'mouse');
  assert.equal(frames.size,1,'camera input queues one moving frame');
  const move=frames.values().next().value;
  frames.clear();move();
  pointer('pointerup',1,b.x+37,b.y-46,'mouse');
  pointer('pointerdown',1,220,155);
  pointer('pointerdown',2,310,155);
  pointer('pointermove',2,415,155);
  pointer('pointerup',2,415,155);
  pointer('pointerup',1,220,155);
  assert.match(elements['.sky-kicker'].textContent,/pan/);
  assert.deepEqual(opened,[2]);
  assert.equal(selected.length,1);
  controls[2].click();
  assert.match(elements['.sky-kicker'].textContent,/orbit/);
  assert.equal(frames.size,0,'no motion remains after reset with reduced motion');
});

test('103 unread tasks leave the overview legible and retain their real unread state',()=>{
  const {scene,update,canvas,elements,controls}=fixture();
  const list=tasks(120),unread=new Map(list.slice(0,103).map(t=>[t.id,{events:[]}]));
  const orbits=()=>scene.arcs.filter(([, , ,start,end])=>end-start<Math.PI*2-.1);
  for(const [width,height] of [[946,530],[320,303]]){
    canvas.clientWidth=width;canvas.clientHeight=height;
    update(list,[],1,false,false,unread);
    assert.equal(orbits().length,0);
    assert.equal(scene.arcs.filter(([, ,r])=>r===1.6).length,102);
    assert.equal(elements.select.items.filter(o=>o.text.startsWith('New ·')).length,103);
    assert.match(elements['.visit-sr'].textContent,/Unread · #1/);
    controls[1].click();controls[1].click();
    assert.equal(orbits().length,0);
    controls[2].click();
    update(list,[],1,false,true,unread);
    assert.equal(scene.arcs.filter(([, ,r])=>r===1.6).length,0);
    assert.doesNotMatch(elements['.visit-sr'].textContent,/Unread/);
  }
  update([task(1)],[],1,false,false,new Map([[1,{events:[]}]]));
  assert.equal(orbits().length,1,'an isolated unread task keeps its orbit');
});

test('plain text updates replace stale hover data and filtered options',()=>{
  const {elements,canvas,update,scene}=fixture();
  const first={...task(1),title:'<b>bracket</b>',myNoteCount:5};
  const list=[first,task(2)];
  update(list,[branch(1,2)],1,false,false,new Map(),changes);
  const b=scene.text.find(item=>item.text.startsWith('#1'));
  canvas.onpointermove({offsetX:b.x+2,offsetY:b.y-5,pointerType:'mouse'});
  const tip=elements['.sky-tip'];
  assert.match(tip.textContent,/<b>bracket<\/b>/);
  assert.match(tip.textContent,/5 private/);
  update([task(2)],[],2,false,true,new Map(),changes);
  assert.equal(tip.textContent,'');
  assert.equal(elements.select.items.length,1);
  assert.doesNotMatch(elements.select.title,/bracket|private|reviewed/);
  assert.equal(elements.select.items[0].value,2);
});
