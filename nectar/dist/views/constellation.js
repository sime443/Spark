import {stages} from '/assets/progress-model.js';

// Positions live in model space. Paint and hit-test the same projected points.
const {sin,cos,PI}=Math, tau=2*PI;
const color={open:'#b4d7ff',working:'#ffb653',review:'#c69bff',done:'#54e4b7'};
const faint='#9eb5db', gold='#ffc563';
const clip=(n,a,b)=>Math.max(a,Math.min(n,b));
const fraction=n=>n-Math.floor(n);
const rand=n=>fraction(Math.sin(n*12.98+17.54)*4502.01);

// The same winding curve shapes the clouds, stars and task positions. Ease
// the spiral into a shallow bar so its inner lanes flow through the centre.
function winding(r){
  return 2.55*Math.log(Math.sqrt(Math.sqrt(r**4+.204**4))/.42)-.08;
}
const arm=(r,i)=>i*tau/3+winding(r)+.14*sin(i*3+r*8);

function galaxy(){
  // Seed the structure once in the plane of the galaxy. Fine-grained dust
  // absorbs light along the inside of the arms, including the central glow.
  const noise=Float32Array.from({length:65536},(_,i)=>rand(313+i)-.5);
  function cloud(x,y){
    const i=Math.floor(x),j=Math.floor(y),k=(i+256*j)&65535;
    let u=x-i,v=y-j;
    u*=u*(3-2*u);v*=v*(3-2*v);
    return (1-v)*((1-u)*noise[k]+u*noise[(k+1)&65535])+
      v*((1-u)*noise[(k+256)&65535]+u*noise[(k+257)&65535]);
  }
  const pixels=896, span=2.7;
  const field=new Uint8ClampedArray(pixels*pixels*3);
  const falloff=t=>1/(1+t*t);
  for(let j=0;j<pixels;j++)for(let i=0;i<pixels;i++){
    const x=(i/pixels-.5)*span,y=(j/pixels-.5)*span;
    const r=Math.sqrt(x*x+y*y);
    if(r>1.34)continue;
    const broad=cloud(x*7,y*7),grit=cloud(x*83,y*83)+.7*cloud(x*191,y*191);
    const eddy=cloud(x*24+1.6*broad,y*24)+.46*grit;
    const angle=Math.atan2(y,x)-winding(r);
    const lane=Math.round(angle*3/tau), section=angle-lane*tau/3;
    const strand=lane-3*Math.floor(lane/3);
    const phase=section-.14*sin(strand*3+r*8)+.39*broad+.19*eddy;
    const v=phase*(.42+.85*r);
    const haze=falloff(v/.42), ridge=falloff(v/.107);
    const filament=falloff((v-.19-.07*broad)/.052);
    const edge=clip((tau/6-Math.abs(section))*4,0,1);
    const dust=falloff((v+.13+.041*grit)/.054)*(.69+.3*eddy)*edge;
    const fade=clip((1.29-r+.13*broad)*3.1,0,1);
    const strength=fade*clip(.84+.51*broad+.65*eddy+.2*grit,.12,1.9);
    const arms=strength*(edge*(.23*haze+.56*ridge+.26*filament)+.045);
    const bar=.12+.74*r*r;
    const minor=y*cos(bar)-x*sin(bar);
    const d=Math.sqrt(r*r+1.75*minor*minor);
    const glow=2.15*Math.exp(-12*d)+.38*Math.exp(-4.3*d);
    const body=glow*(1+.14*broad+.18*eddy+.08*grit);
    const warmth=clip(1.48-r*3.1+.36*broad,0,1);
    const warm=body+warmth*arms*.54*clip(r*6,0,1);
    const cool=arms*(1-warmth*.93);
    const light=1-dust*clip((r-.055)*3.25,0,.79);
    const k=3*(j*pixels+i);
    const knot=clip((grit+.18)*1.5,0,1)*ridge;
    field[k]=light*(249*(1-Math.exp(-1.95*warm))+cool*(93+55*broad+56*knot));
    field[k+1]=light*(242*(1-Math.exp(-1.42*warm))+cool*(126-62*broad+28*knot));
    field[k+2]=light*(224*(1-Math.exp(-.92*warm))+cool*207+27*haze*strength*edge);
  }

  // Scatter fine points at different heights for parallax while turning.
  const stars=[];
  const spread=i=>rand(i)+rand(i+8)+rand(i+19)-1.5;
  for(let i=0;i<18000;i++){
    const r=.036+1.21*rand(i+44), lane=i%3, loose=i%5===0;
    const a=arm(r,lane)+spread(i+11)*(loose ? .93:.24)/Math.sqrt(r);
    const z=spread(i+90)*((loose ? .18:.047)+.21*Math.exp(-r*7));
    const warm=r+.32*spread(i+27)<.41;
    const tint=warm?'#ffe3bd':i%4===0?'#cbc2ff':i%5===0?'#f4f4ff':'#a2cbff';
    const fade=clip((1.26-r)*3.8,0,1)*clip(.08+r*2.7,0,1);
    stars.push({r,a,z,tint,fade,size:rand(i+65)});
  }
  return {field,stars,pixels,span};
}

// Invert the task projection for the luminous plane at z=0. Sample only
// visible pixels, then layer the stars above it. Cache until the view moves.
function skyLayer(w,h,scale,project,galaxy,center,radius,solo,yaw,theta,tilt,moving){
  const {stars,field,pixels,span}=galaxy;
  const layer=document.createElement('canvas');
  layer.width=Math.round(w*scale);layer.height=Math.round(h*scale);
  const ctx=layer.getContext('2d');
  const frame=ctx.createImageData(layer.width,layer.height), rgb=frame.data;
  const roll=cos(tilt), slant=sin(tilt), ct=cos(theta), st=sin(theta);
  const c=cos(yaw),s=sin(yaw),gain=solo ? .19:1;
  for(let j=0,k=0;j<layer.height;j++){
    const dy=(j+.5)/scale-center.y;
    for(let i=0;i<layer.width;i++,k+=4){
      const dx=(i+.5)/scale-center.x;
      const x=dx*roll+dy*slant,y=(dy*roll-dx*slant)/ct;
      const depth=radius+y*st/6.2;
      const factor=pixels/span/depth;
      const u=pixels*.5+(x*c+y*s)*factor,v=pixels*.5+(y*c-x*s)*factor;
      rgb[k]=5;rgb[k+1]=7;rgb[k+2]=17;rgb[k+3]=255;
      if(depth<=0||u<0||v<0||u>=pixels-1||v>=pixels-1)continue;
      const a=u|0,b=v|0,du=u-a,dv=v-b;
      const p=3*(a+pixels*b),q=p+pixels*3;
      if(moving){
        rgb[k]+=gain*field[p];rgb[k+1]+=gain*field[p+1];rgb[k+2]+=gain*field[p+2];
        continue;
      }
      for(let l=0;l<3;l++){
        const top=field[p+l]*(1-du)+field[p+l+3]*du;
        const bottom=field[q+l]*(1-du)+field[q+l+3]*du;
        rgb[k+l]+=gain*(top*(1-dv)+bottom*dv);
      }
    }
  }
  ctx.putImageData(frame,0,0);
  ctx.scale(scale,scale);
  for(let i=0;i<w*h/410;i++){
    const size=.32+rand(i+580)**5*1.1;
    ctx.fillStyle=i%6?'#bbcfff':'#ffe0ae';ctx.globalAlpha=.12+rand(i+17)*.48;
    ctx.fillRect(rand(i)*w,rand(i+231)*h,size,size);
  }
  ctx.globalCompositeOperation='lighter';
  // The nucleus has a soft spherical bloom over the foreshortened disc.
  const core=project(0,0), inner=radius*.21;
  if(core.x>-inner&&core.x<w+inner&&core.y>-inner&&core.y<h+inner){
    const halo=ctx.createRadialGradient(core.x,core.y,0,core.x,core.y,inner);
    halo.addColorStop(0,'#fffff8');halo.addColorStop(.14,'#ffd59580');
    halo.addColorStop(.55,'#ff994a21');halo.addColorStop(1,'#ff873300');
    ctx.globalAlpha=gain;ctx.fillStyle=halo;ctx.fillRect(core.x-inner,core.y-inner,2*inner,2*inner);
  }
  for(let i=0;i<stars.length;i+=moving?4:1){
    const star=stars[i];
    const p=project(star.a,star.r,star.z);
    if(p.x<-4||p.x>w+4||p.y<-4||p.y>h+4)continue;
    const size=(.32+.98*star.size**7)*p.k*clip(radius/270,.75,1.65);
    ctx.globalAlpha=(.13+.5*star.size**3)*star.fade*gain;
    ctx.fillStyle=star.tint;ctx.fillRect(p.x,p.y,size,size);
    if(star.size>.992&&!moving){
      // Faint diffraction spikes are deliberately smaller than task stars.
      ctx.globalAlpha*=.25;
      ctx.fillRect(p.x-1.6*size,p.y,4*size,size*.6);
      ctx.fillRect(p.x,p.y-1.6*size,size*.6,4*size);
    }
  }
  return layer;
}

// Append roots by successively filling gaps in each arm. Adding a task
// leaves older roots in place. A fork starts close to its parent, with
// extra room for siblings seen either face-on or in the opening view.
function taskGroups(tasks,forks){
  const ids=new Set(tasks.map(t=>t.id)), children=new Map(), childOf=new Set();
  for(const {from,to} of forks){
    if(!ids.has(from)||!ids.has(to)||from===to||childOf.has(to))continue;
    if(!children.has(from))children.set(from,[]);
    children.get(from).push(to);childOf.add(to);
  }
  const points=[],seen=new Set(),cells=new Map();
  function insert(id,x,y,z,root){
    const p={id,x,y,z,root,r:Math.hypot(x,y),angle:Math.atan2(y,x),forks:children.get(id)?.length||0};
    points.push(p);seen.add(id);
    const key=Math.floor(4*x)+64*Math.floor(4*y);
    if(!cells.has(key))cells.set(key,[]);
    cells.get(key).push(p);
  }
  // Limit collision checks to neighbours in the galactic plane.
  function clearance(x,y,z){
    let best=.18**2;
    const key=Math.floor(4*x)+64*Math.floor(4*y);
    for(let i=-1;i<=1;i++)for(let j=-1;j<=1;j++){
      const cell=cells.get(key+i+64*j);
      if(!cell)continue;
      for(const p of cell){
        const dx=x-p.x,dy=y-p.y,dz=z-p.z;
        best=Math.min(best,dx*dx+dy*dy,(dx*dx+(dy*.56-dz*.83)**2)*1.6);
      }
    }
    return Math.sqrt(best);
  }
  let slot=0;
  function root(id){
    const lane=slot%3;
    const t=fraction(.55+lane*.06+Math.floor(slot/3)*.381966);
    const r=.305+.64*t, a=arm(r,lane)+.05*sin(r*22+lane);
    const z=(rand(id+27)-.5)*.064;
    let x=r*cos(a), y=r*sin(a), best=clearance(x,y,z);
    for(let j=1;best<.111&&j<=14;j++){
      const offset=(j%2?1:-1)*.025*Math.ceil(j/2);
      const dx=r*cos(a+offset/r),dy=r*sin(a+offset/r);
      const score=clearance(dx,dy,z)-Math.abs(offset)*.16;
      if(score>best){best=score;x=dx;y=dy;}
    }
    insert(id,x,y,z,id);slot++;
  }
  const ordered=[...ids].sort((a,b)=>a-b);
  for(const id of ordered)if(!childOf.has(id))root(id);
  let next=0;
  function expand(){
    while(next<points.length){
      const parent=points[next++];
      if(!parent.forks)continue;
      for(const id of children.get(parent.id)){
        if(seen.has(id))continue;
        let best=-Infinity,choice;
        for(let j=0;j<36;j++){
          const a=tau*(j*.381966+rand(id)),d=.11+.033*(j%5);
          const x=parent.x+d*cos(a),y=parent.y+d*sin(a);
          const z=parent.z*.5-.041*sin(a),r=Math.hypot(x,y);
          const score=clearance(x,y,z)-2*Math.max(0,.24-r,r-.985)-.23*Math.abs(d-.15);
          if(score>best){best=score;choice={x,y,z};}
        }
        insert(id,choice.x,choice.y,choice.z,parent.root);
      }
    }
  }
  expand();
  // Even an incomplete or circular family gets a visible starting point.
  for(const id of ordered)if(!seen.has(id)){root(id);expand();}
  return points;
}

// The same account-visible data feeds the zoom labels, task picker and
// keyboard announcements. Never infer activity from a star's position.
const detailZoom=1.48;
const ownerOf=t=>t.owner||'Unassigned';
const stageOf=t=>stages[t.state]?.label||t.state;
const overlaps=(a,b)=>a.x+a.w>b.x-4&&b.x+b.w>a.x-4&&a.y+a.h>b.y-4&&b.y+b.h>a.y-4;
const labelFont='500 11.5px system-ui, sans-serif';
const titleFont='600 13px system-ui, sans-serif';
const idFont='600 11px ui-monospace, monospace';
const dateFormat=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric'});
const oldDateFormat=new Intl.DateTimeFormat(undefined,{month:'short',day:'numeric',year:'numeric'});
const shortDateFormat=new Intl.DateTimeFormat(undefined,{month:'numeric',day:'numeric'});
const shortOldDateFormat=new Intl.DateTimeFormat(undefined,{month:'numeric',day:'numeric',year:'2-digit'});

// Summarise the recorded action rather than clipping a message or reason
// mid-sentence. The task history retains the complete event.
function eventLabel(event){
  if(!event?.action)return '';
  const action=event.action;
  switch(event.delta?.kind){
    case 'comment':return 'comment';
    case 'notebook':return 'note';
    case 'peer':return 'peer review';
    case 'image':return action.includes('proof')?'proof':'attachment';
  }
  if(action.startsWith('wrote '))return 'comment';
  if(action.startsWith('opened alternative'))return 'fork';
  if(action.startsWith('opened the follow-up'))return 'follow-up';
  if(action.startsWith('picked up'))return 'claimed';
  if(action.startsWith('handed '))return 'handoff';
  if(action.startsWith('requested changes'))return 'revision request';
  if(action.includes(' AI proposal #'))return 'AI proposal';
  return action.match(/^(opened|claimed|assigned|submitted|reviewed|accepted|linked|unlinked|returned|restored|removed)\b/)?.[0]||'update';
}

function taskDetails(tasks,history,changes,watching){
  const latest=new Map(), year=new Date().getFullYear();
  for(const event of history)if(event.action)latest.set(event.task,event);
  const count=n=>Number.isSafeInteger(n)&&n>0?n:0;
  return new Map(tasks.map(t=>{
    const unread=changes.get(t.id)?.events||[];
    const event=latest.get(t.id)||unread[0];
    const tag=eventLabel(event);
    const action=tag?[event.actor,tag].filter(Boolean).join(' · '):'';
    const at=event?.at?new Date(event.at):null;
    const valid=at&&Number.isFinite(at.getTime()),thisYear=valid&&at.getFullYear()===year;
    const date=valid?(thisYear?dateFormat:oldDateFormat).format(at):'';
    const shortDate=valid?(thisYear?shortDateFormat:shortOldDateFormat).format(at):'';
    const mine=watching?0:count(t.myNoteCount), shared=count(t.sharedNoteCount);
    const counts=[shared&&shared+' shared',mine&&mine+' private'].filter(Boolean).join(' · ');
    const notes=counts?'Notes · '+counts:'';
    const summary=[changes.has(t.id)&&'Unread', '#'+t.id, t.title,ownerOf(t),stageOf(t),action,date,notes].filter(Boolean).join(' · ');
    return [t.id,{tag,action,date,shortDate,notes,counts,total:mine+shared,summary}];
  }));
}

function labelText(pen,p,width,maxLines){
  const {task:t,info}=p;
  const measure=text=>pen.measureText(text).width;
  function fit(text,limit){
    if(measure(text)<=limit)return text;
    if(limit<measure('…'))return '';
    const chars=Array.from(text);
    let lo=0,hi=chars.length;
    while(lo<hi){
      const mid=Math.ceil((lo+hi)/2);
      if(measure(chars.slice(0,mid).join('')+'…')<=limit)lo=mid;
      else hi=mid-1;
    }
    return chars.slice(0,lo).join('').trimEnd()+'…';
  }
  const stage=stageOf(t),room=width-22;
  pen.font=labelFont;
  const stageWidth=measure(stage);
  pen.font=idFont;
  const id=fit('#'+t.id,room-stageWidth-18),idWidth=measure(id);
  pen.font=labelFont;
  const separate=room-idWidth-stageWidth-25<52;
  const owner=fit(ownerOf(t),separate?room:room-idWidth-stageWidth-25);
  const metaWidth=separate?Math.max(idWidth+stageWidth+18,measure(owner)):idWidth+measure(owner)+stageWidth+25;
  let notes=info.notes, noteIcon=false;
  if(measure(notes)>room){
    notes=measure(info.counts)<=room?info.counts:info.total+' notes';
    noteIcon=measure(notes)+14<=room;
  }
  // Keep the action and calendar date whole. Drop the actor only when
  // even a compact local date cannot make enough room for the handle.
  let action=info.action,date=info.date;
  const activityWidth=()=>measure(action)+(date?measure(date)+8:0);
  if(activityWidth()>room)date=info.shortDate;
  if(activityWidth()>room){action=info.tag;date=info.date;}
  if(activityWidth()>room)date=info.shortDate;
  const splitDate=activityWidth()>room;
  const detailWidth=Math.max(measure(notes)+(noteIcon?14:0),
    splitDate?Math.max(measure(action),measure(date)):activityWidth());
  pen.font=titleFont;
  const lines=[];
  let rest=t.title.trim().replace(/\s+/g,' ');
  while(lines.length<maxLines-1&&measure(rest)>room){
    const sample=fit(rest,room);
    const split=sample.lastIndexOf(' ');
    if(split<1)break;
    lines.push(rest.slice(0,split));rest=rest.slice(split+1);
  }
  lines.push(fit(rest,room));
  const w=Math.min(width,Math.ceil(Math.max(metaWidth,detailWidth,...lines.map(measure)))+22);
  const rows=Number(separate)+Number(!!notes)+Number(!!action)+Number(splitDate);
  return {id,idWidth,stage,stageWidth,owner,separate,action,date,splitDate,notes,noteIcon,lines,w,h:32+lines.length*17+rows*16,
    clipped:owner!==ownerOf(t)||lines.at(-1)!==rest||action!==info.action||
      (notes!==info.notes&&notes!==info.counts)};
}

function layoutWork(pen,projected,obstacles,width,height,view,near){
  const visible=projected.filter(p=>p.x>3&&p.x<width-3&&p.y>3&&p.y<height-3);
  const focus=visible.find(p=>p.task.id===view.anchor)||
    (!view.free&&visible.find(p=>p.selected));
  const distance=p=>Math.hypot(p.x-(focus?.x??width/2),p.y-(focus?.y??height/2));
  visible.sort((a,b)=>distance(a)-distance(b));
  const root=focus?.root??visible[0]?.root;
  const family=near?visible:visible.filter(p=>p.root===root);
  const focusGroup=family.length>1;
  const budget=width<385?2:width<500?3:view.zoom>=2.6?6:4;
  const candidates=focusGroup&&view.zoom<2.6?family:
    [...family,...visible.filter(p=>p.root!==root&&!near)];
  const placed=[];
  // On a phone a small fork reads down one side, in the same vertical
  // order as its stars. The other side stays open for dragging the group.
  if(width<500&&focusGroup&&family.length<=budget&&!near){
    const column=Math.floor(Math.min(199,width*.57));
    const left=family.every(p=>p.x>=column+24);
    if(left||family.every(p=>p.x<=width-column-24)){
      const rows=family.slice().sort((a,b)=>a.y-b.y)
        .map(p=>({p,text:labelText(pen,p,column,2)}));
      const total=rows.reduce((n,row)=>n+row.text.h+8,-8);
      const mid=(rows[0].p.y+rows.at(-1).p.y)/2;
      let y=Math.round(clip(mid-total/2,52,height-total-8));
      const x=left?7:width-column-7;
      if(total<=height-62)return rows.map(({p,text})=>{
        const item={...text,w:column,x,y,task:p.task,px:p.x,py:p.y,
          tx:left?x+column-2:x+2,ty:y+text.h/2};
        y+=text.h+8;
        return item;
      });
    }
  }
  // In a dense sky, prefer clear space. Always protect the focus and
  // selection. Small families also keep every sibling visible.
  const protectedArea=obstacles.filter(b=>!b.point||b.point===focus||b.point.selected||
    (b.point.root===root&&family.length<=8));
  const background=obstacles.filter(b=>b.point&&!protectedArea.includes(b));
  for(const p of candidates.slice(0,16)){
    if(placed.length>=budget)break;
    const wide=width>=500?248:Math.min(199,Math.max(154,width*.57));
    let best;
    const lines=view.zoom>=2.6?3:2;
    const options=[[wide,lines],[Math.min(wide,158),lines]];
    if(p===focus)options.push([Math.min(width-12,248),1]);
    for(const [maxWidth,maxLines] of options){
      if(best&&maxLines===1)break;
      const text=labelText(pen,p,maxWidth,maxLines);
      const {w,h}=text;
      if(w>width-12||h>height-12)continue;
      // Try both sides of each star and prefer a short, unobstructed line.
      for(const gap of [19,34,55,82,116,158]){
        const offsets=[];
        for(const f of [.5,.12,.88]){
          offsets.push([gap,-h*f],[-w-gap,-h*f],[-w*f,gap],[-w*f,-h-gap]);
        }
        // Extra diagonal options around the map controls and sibling stars.
        if(gap===19)for(const sign of [-1,1])for(const offset of [26,54,86,120]){
          offsets.push([gap,-h/2+sign*offset],[-w-gap,-h/2+sign*offset]);
        }
        for(const [dx,dy] of offsets){
          const x=Math.round(clip(p.x+dx,6,width-w-6));
          const y=Math.round(clip(p.y+dy,6,height-h-6));
          const box={x,y,w,h};
          if(protectedArea.some(b=>overlaps(box,b)))continue;
          if(overlaps(box,{x:p.x-12,y:p.y-12,w:24,h:24}))continue;
          let covered=0;
          for(const b of background)if(overlaps(box,b))covered++;
          if(covered&&!family.includes(p))continue;
          const tx=clip(p.x,x+6,x+w-6),ty=clip(p.y,y+6,y+h-6);
          const length=Math.hypot(tx-p.x,ty-p.y);
          let cost=length+covered*145+(text.clipped?18:0)+Math.abs(y+h/2-p.y)*.055;
          if(best&&cost>=best.cost)continue;
          for(const q of visible){
            if(q===p)continue;
            const f=clip(((q.x-p.x)*(tx-p.x)+(q.y-p.y)*(ty-p.y))/(length*length),0,1);
            if(Math.hypot(p.x+f*(tx-p.x)-q.x,p.y+f*(ty-p.y)-q.y)<13)cost+=120;
          }
          if(!best||cost<best.cost)best={...text,x,y,tx,ty,cost,task:p.task,px:p.x,py:p.y};
        }
        if(best&&best.cost<gap+18)break;
      }
      if(best&&best.cost<65)break;
    }
    if(!best)continue;
    protectedArea.push(best);placed.push(best);
  }
  return placed;
}

function drawWork(pen,labels,selected,hover){
  pen.save();
  for(const b of labels){
    const {px,py,tx,ty,task}=b;
    const angle=Math.atan2(ty-py,tx-px);
    const chosen=task.id===selected||task.id===hover;
    pen.beginPath();pen.moveTo(px+cos(angle)*(chosen?14:9),py+sin(angle)*(chosen?14:9));
    pen.lineTo(tx,ty);pen.lineWidth=1;
    pen.strokeStyle=chosen?gold+'ce':'#c3d0f09c';pen.stroke();
  }
  for(const b of labels){
    const {task,x,y,w,h}=b, chosen=task.id===selected||task.id===hover;
    const tone=color[task.state]||faint;
    pen.beginPath();pen.roundRect(x+.5,y+.5,w-1,h-1,9);
    pen.fillStyle=chosen?'#161722f7':'#0a0d19ed';pen.fill();
    pen.strokeStyle=chosen?gold+'ce':'#c4cdf13d';pen.lineWidth=1;pen.stroke();
    pen.font=titleFont;pen.fillStyle='#f6f7ff';
    b.lines.forEach((s,i)=>pen.fillText(s,x+11,y+19+i*17));
    let base=y+21+b.lines.length*17;
    pen.font=idFont;pen.fillStyle=chosen?gold:'#a9b5cf';
    pen.fillText(b.id,x+11,base);
    pen.font=labelFont;pen.fillStyle='#d5daea';
    pen.fillText(b.owner,b.separate?x+11:x+19+b.idWidth,base+(b.separate?16:0));
    pen.fillStyle=tone;
    const sx=x+w-11-b.stageWidth;
    pen.beginPath();pen.arc(sx-8,base-4,2.7,0,tau);pen.fill();
    pen.fillText(b.stage,sx,base);
    if(b.separate)base+=16;
    if(b.action){
      base+=16;
      pen.fillStyle='#c2cbea';
      pen.fillText(b.action,x+11,base);
      if(b.splitDate)base+=16;
      pen.fillStyle='#b8c5e0';
      pen.fillText(b.date,b.splitDate?x+11:x+w-11-pen.measureText(b.date).width,base);
    }
    if(b.notes){
      pen.fillStyle='#91ddd9';
      if(b.noteIcon){
        pen.strokeStyle=pen.fillStyle;pen.lineWidth=1;
        pen.beginPath();pen.roundRect(x+11.5,base+7.5,8,9,1.5);pen.stroke();
        pen.fillRect(x+13,base+10,5,1);pen.fillRect(x+13,base+13,3,1);
      }
      pen.fillText(b.notes,x+(b.noteIcon?25:11),base+16);
    }
  }
  pen.restore();
}

export function constellation(host,onSelect,onOpen){
  host.innerHTML='<div class="sky"><canvas tabindex="0" role="group"></canvas>'+
    '<div class="sky-kicker"></div><div class="sky-ctrl"><button type="button" aria-label="Zoom out" title="Zoom out (−)">−</button><button type="button" aria-label="Zoom in" title="Zoom in (+)">+</button><button type="button" title="Reset view (Home)" aria-label="Reset view">↺</button><button type="button">Pause</button></div>'+
    '<div class="sky-tip" hidden></div></div><div class="sky-info"><select aria-label="Find a task in 3D"></select><button type="button" class="outline" data-local>Connections</button><button type="button" class="outline" data-open>Open task ↗</button></div>'+
    '<span class="visit-sr" role="status"></span>';
  const $=s=>host.querySelector(s), canvas=$('canvas'), display=canvas.getContext('2d');
  const scene=document.createElement('canvas'),pen=scene.getContext('2d');
  const [minus,plus,reset,animate]=host.querySelectorAll('.sky-ctrl button');
  const menu=$('select'), tip=$('.sky-tip'), toggle=$('[data-local]'), open=$('[data-open]');
  const touch=matchMedia('(pointer:coarse)').matches;
  const motion=matchMedia('(prefers-reduced-motion: reduce)');
  let stopped=motion.matches, dragging=null, width=0, height=0, scale=1, active=false, frame, last=0;
  let points=[],edges=[],routes=[],selected,local=false,near=false,hover=0,labels=[],projected=[],clock=0,key='';
  let details=new Map(), locations=[], topology='', traces=[], dust=[], settle, cameraFrame;
  const initial={pitch:0,yaw:0,zoom:1,panX:0,panY:0,free:false,anchor:null};
  const full={...initial},close={...initial};
  const hint=$('.sky-kicker');
  let view=full,sky,lastCamera,origin,clouds;
  let workLabels=[],layoutKey='';
  const accent=()=>getComputedStyle(host).getPropertyValue('--accent').trim()||gold;
  let markColor=accent();
  function paint(moving=false){
    if(!moving){
      clearTimeout(settle);
      if(cameraFrame)cancelAnimationFrame(cameraFrame);
      cameraFrame=null;
    }
    if(host.hidden||!width||!height)return;
    traces=[];dust=[];
    const compact=width<500, solo=near||local;
    const dark=document.documentElement.dataset.theme==='dark'||!local;
    let cx=width/2;
    const theta=clip((compact ? .63:.99)+view.pitch,.22,compact ? .805:1.1);
    const tilt=-.21,roll=cos(tilt),slant=sin(tilt);
    const ct=cos(theta),st=sin(theta);
    const extent=Math.hypot(slant,ct*roll);
    const front=st/6.2;
    const top=extent/(1+front),bottom=extent/(1-front);
    const inset=local?0:29;
    const fit=Math.max(1,Math.min(width*(local ? .42:.447),(height-inset-(local?34:39))/(bottom+top)));
    const radius=fit*view.zoom;
    const restY=(height+inset-fit*(bottom-top))/2;
    let cy=restY;
    const focusRadius=local?8.5:15;
    function project(angle,r,z=0){
      const a=angle+view.yaw;
      const depth=r*sin(a)*st+z*ct,k=6.2/(6.2-depth);
      const x=r*cos(a)*radius*k,y=(r*sin(a)*ct-z*st)*radius*k;
      return {x:cx+x*roll-y*slant,y:cy+x*slant+y*roll,k,z:depth};
    }
    // Keep an outer task in frame when zooming. A reset always returns to Spark.
    if(!solo&&view.zoom>1){
      if(view.free){
        cx+=view.panX*width;cy+=view.panY*height;
      }
      const target=!view.free&&points.find(p=>p.task.id===selected);
      if(target){
        const anchor=project(target.angle,target.r,target.z);
        const follow=1-1/(view.zoom*(1+.45*(view.zoom-1)));
        cx-=(anchor.x-cx)*follow;
        cy-=(anchor.y-cy)*follow;
      }
    }
    // Frame a fork as a group when zooming. Manual panning always wins.
    const anchor=view.anchor??(!view.free?selected:null);
    if(!solo&&anchor&&view.zoom>=detailZoom){
      const root=points.find(p=>p.task.id===anchor)?.root;
      const group=points.filter(p=>p.root===root).map(p=>project(p.angle,p.r,p.z));
      if(group.length>1){
        const xs=group.map(p=>p.x),ys=group.map(p=>p.y);
        const left=Math.min(...xs),right=Math.max(...xs);
        const top=Math.min(...ys),bottom=Math.max(...ys);
        if(bottom-top<height-100)cy+=clip(0,68-top,height-32-bottom);
        if(right-left<width-56){
          const room=Math.min(199,width*.57)+29;
          if(compact&&right-left<width-room-22){
            cx+=left+right>width?clip(0,room-left,width-22-right):clip(0,22-left,width-room-right);
          }else cx+=clip(0,28-left,width-28-right);
        }
      }
    }
    origin={x:cx,y:cy,restY};
    plus.disabled=view.zoom>=maxZoom();
    minus.disabled=view.zoom<=.55;
    const hintText=!solo&&view.zoom>1?(compact||touch?'Drag to pan':'Drag to pan · Shift to orbit'):
      compact?'Drag to orbit':'Drag to orbit · '+(touch?'Pinch':'Scroll')+' to zoom';
    if(hint.textContent!==hintText)hint.textContent=hintText;
    pen.setTransform(scale,0,0,scale,0,0);
    pen.clearRect(0,0,width,height);
    function dot(p,r,fill,line,lw=1){
      pen.beginPath();pen.arc(p.x,p.y,r,0,tau);
      if(fill){pen.fillStyle=fill;pen.fill();}
      if(line){pen.strokeStyle=line;pen.lineWidth=lw;pen.stroke();}
    }
    function glow(p,r,tint,alpha){
      const g=pen.createRadialGradient(p.x,p.y,0,p.x,p.y,r);
      g.addColorStop(0,tint+alpha);g.addColorStop(.42,tint+Math.floor(parseInt(alpha,16)*.32).toString(16).padStart(2,'0'));
      g.addColorStop(1,tint+'00');dot(p,r,g);
    }
    const camera=[width,height,scale,view.yaw,view.pitch,view.zoom,solo,cx,cy,moving].join('/');
    if(!local){
      if(camera!==lastCamera){
        clouds??=galaxy();
        const resolution=Math.min(scale,Math.sqrt((moving?125000:1100000)/(width*height)));
        sky=skyLayer(width,height,resolution,project,clouds,origin,radius,solo,view.yaw,theta,tilt,moving);
        lastCamera=camera;
      }
      pen.drawImage(sky,0,0,width,height);
      if(!solo&&!moving)for(let i=0;i<110;i++){
        const r=.12+rand(i+100)*1.02;
        const p=project(arm(r,i%3)+.31*(rand(i+9)-.5),r,.16*(rand(i)-.5));
        if(p.x<0||p.y<0||p.x>width||p.y>height)continue;
        glow(p,5*p.k,r<.48?'#ffbf76':'#93baff','75');
        dust.push({...p,phase:i*3.59,speed:.8+rand(i)*1.1});
      }
    }
    const crowded=points.length>Math.max(30,width*height/4000)*view.zoom**2;
    const manyLinks=edges.length>24;
    const byId=new Map(),connected=new Set();
    for(const edge of edges){connected.add(edge.from);connected.add(edge.to);}
    projected=points.map(t=>{
      const p=project(t.angle,t.r,t.z);
      p.task=t.task;p.root=t.root;p.forks=t.forks;p.info=details.get(t.task.id);
      p.selected=t.task.id===selected;
      p.lit=p.selected||(connected.has(t.task.id)&&(!manyLinks||t.task.id===hover));
      p.r=(p.selected?6.6:crowded&&!p.lit?3.15:p.forks?5.9:p.lit?5.4:4.25)*p.k;
      byId.set(t.task.id,p);return p;
    }).sort((a,b)=>Number(a.selected)-Number(b.selected)||a.z-b.z);
    // At overview distance a busy inbox should leave the spiral visible.
    // Restore the open orbit only for isolated unread stars with room.
    const unread=projected.filter(p=>marked.has(p.task.id)&&
      p.x>=-30&&p.y>=-30&&p.x<=width+30&&p.y<=height+30);
    const pips=crowded||unread.length>clip(width*height/22000,4,12);
    for(const p of unread){
      p.unread=true;
      p.pip=pips||projected.some(q=>q!==p&&
        (q.x-p.x)**2+(q.y-p.y)**2<(marked.has(q.task.id)||q.selected?36:24)**2);
    }
    // Show each fork permanently. Only the active family and the selected
    // task's other recorded relationships get moving light and labels.
    const activeRoot=byId.get(hover)?.root??byId.get(selected)?.root;
    for(const p of projected){
      if(!p.forks||crowded&&p.root!==activeRoot)continue;
      const lit=activeRoot===p.root;
      glow(p,clip(radius*.24,29,100),'#a284ff',lit?'53':'38');
      dot(p,p.r+4.2,null,lit?'#e1c4ff':'#c8a9ffb3',1.25);
    }
    for(const e of routes){
      const p=byId.get(e.from),q=byId.get(e.to);
      if(!p||!q)continue;
      const fork=!solo&&e.kind==='branch';
      const quiet=!p.selected&&!q.selected&&e.from!==hover&&e.to!==hover&&(!fork||p.root!==activeRoot);
      if(quiet&&!fork&&routes.length>36)continue;
      const subdued=manyLinks&&e.from!==hover&&e.to!==hover;
      if(fork&&!quiet&&!subdued){p.lit=true;q.lit=true;}
      const tint=e.kind==='branch'?'#bc97ff':e.kind==='solution'?(dark?'#64e0c1':'#258a75'):gold;
      // Give long paths a consistent curve away from the brightest dust.
      const dx=q.x-p.x,dy=q.y-p.y,len=Math.hypot(dx,dy)||1;
      const side=((p.y-cy)*dx-(p.x-cx)*dy)/len;
      const gap=Math.max(0,.085*radius-Math.abs(side));
      const bend=fork ? .16:solo ? .095:Math.sign(side||1)*Math.max(.09,Math.min(.43,2.4*gap/len));
      const v={x:(p.x+q.x)/2-dy*bend,y:(p.y+q.y)/2+dx*bend};
      pen.beginPath();pen.moveTo(p.x,p.y);pen.quadraticCurveTo(v.x,v.y,q.x,q.y);
      if(!quiet&&!subdued){
        pen.lineWidth=4;pen.strokeStyle=dark?'#02041194':'#ffffff90';pen.stroke();
      }
      pen.lineWidth=quiet||subdued?1:fork?1.65:1.4;
      pen.strokeStyle=tint+(subdued?'4f':quiet?(fork?'9a':'52'):local?'b0':fork?'ff':'dc');pen.stroke();
      if(!quiet&&!subdued&&traces.length<24)traces.push({p,v,q,tint,phase:e.to*.31});
    }
    for(const p of projected){
      if(p.x<-30||p.y<-30||p.x>width+30||p.y>height+30)continue;
      const tint=color[p.task.state]||faint;
      const focusRing=p.selected||p.task.id===hover;
      const ink=focusRing?gold:tint;
      const r=p.selected&&solo?focusRadius:p.r;
      if(focusRing||p.lit||!crowded)glow(p,focusRing?29:p.lit?20:15,ink,focusRing?'a5':'64');
      if(focusRing)dot(p,r+8,null,ink+'92',1);
      if((p.lit||focusRing)&&!p.forks)dot(p,r+3.5,dark?'#090913':'#fff',ink,1.2);
      dot(p,r,tint,dark?'#0c0a2099':'#5c5264',1);
      dot(p,r*.48,'#ffffffdb');
      if(p.unread){
        const mark=dark?'#ffd18a':markColor;
        const rim=r+(p.pip?(focusRing?8:p.lit?4:2.5):(focusRing?11:7));
        if(!p.pip){
          pen.save();pen.strokeStyle=mark;pen.lineCap='round';pen.lineWidth=2;
          pen.beginPath();pen.arc(p.x,p.y,rim,-.38,tau-1.18);pen.stroke();pen.restore();
        }
        dot({x:p.x+rim*.707,y:p.y-rim*.707},p.pip&&!focusRing?1.6:2.6,mark,'#090913',.9);
      }
    }
    // Reserve room for task stars and controls before placing text.
    const taken=projected.filter(p=>p.x>-28&&p.y>-28&&p.x<width+28&&p.y<height+28).map(p=>{
      const pad=(p.selected&&solo?focusRadius:p.r)+
        (p.unread&&!p.pip?13:p.selected?10:p.lit?5:3);
      return {x:p.x-pad,y:p.y-pad,w:2*pad,h:2*pad,point:p};
    });
    if(!local)taken.push({x:width-152,y:0,w:152,h:46},{x:0,y:0,w:compact?122:242,h:39});
    const reading=!local&&!moving&&(near||view.zoom>=detailZoom);
    const focusKey=camera+'/'+view.anchor+'/'+view.free;
    if(reading&&layoutKey!==focusKey){
      workLabels=layoutWork(pen,projected,taken,width,height,view,near);
      layoutKey=focusKey;
    }
    labels=reading?workLabels.slice():[];
    if(reading){
      drawWork(pen,workLabels,selected,hover);
      taken.push(...workLabels);
    }
    const order=p=>(p.selected?10:0)+(p.task.id===hover?8:0)+(p.lit?4:0)+p.z;
    const labelLimit=local?9:compact?4:8;
    for(const p of [...projected].sort((a,b)=>order(b)-order(a))){
      if(labels.length>=labelLimit)break;
      if(p.x<0||p.y<0||p.x>width||p.y>height)continue;
      if(reading&&workLabels.some(b=>b.task.id===p.task.id))continue;
      if(!solo&&!p.selected&&p.task.id!==hover&&(view.zoom<.95||crowded||moving))continue;
      if(!p.lit&&p.task.id!==hover&&(reading||!p.forks))continue;
      const text='#'+p.task.id+(p.forks&&!compact?' · '+p.forks+(p.forks===1?' fork':' forks'):'');
      pen.font='600 11px ui-monospace,monospace';
      const w=Math.ceil(pen.measureText(text).width)+14,h=21;
      const dy=solo&&p.selected?focusRadius+11:p.selected?20:16;
      const positions=[[-w/2,dy],[-w/2,-h-dy]];
      if(solo&&p.selected)positions.push([dy,-h/2],[-w-dy,-h/2]);
      else positions.unshift([dy,-h/2],[-w-dy,-h/2],[12,-h-10],[-w-12,10],[-w-12,-h-10],[12,10]);
      // When the immediate space is occupied, use a short leader line.
      for(const d of [43,54,67])for(let i=0;i<16;i++){
        positions.push([cos(i*tau/16)*d-w/2,sin(i*tau/16)*d-h/2,true]);
      }
      for(const [dx,offset,leader] of positions){
        const x=Math.round(p.x+dx),y=Math.round(p.y+offset),area={x,y,w,h};
        if(x<2||x+w>width-2||y<2||y+h>height-2||taken.some(b=>overlaps(area,b)))continue;
        taken.push(area);labels.push({...area,task:p.task});
        const chosen=p.selected||p.task.id===hover;
        if(leader){
          const angle=Math.atan2(offset+h/2,dx+w/2);
          pen.beginPath();pen.moveTo(p.x+cos(angle)*13,p.y+sin(angle)*13);
          pen.lineTo(x+w/2,y+h/2);pen.lineWidth=1;
          pen.strokeStyle=chosen?gold+'bf':dark?'#c5cfeeae':'#656a73';pen.stroke();
        }
        pen.fillStyle=chosen?gold:dark?'#1a1b22':'#f3f1ec';
        pen.beginPath();pen.roundRect(x,y,w,h,6);pen.fill();
        pen.fillStyle=chosen?'#221709':dark?'#e4e6f1':'#33323b';
        pen.fillText(text,x+7,y+14.5);break;
      }
    }
    dust=dust.filter(p=>!covered(p.x,p.y));
    present();
    if(!moving)start();
  }
  function covered(x,y){
    return labels.some(b=>x>b.x-5&&x<b.x+b.w+5&&y>b.y-5&&y<b.y+b.h+5);
  }
  // Only draw the light each frame. Hit targets and typesetting stay
  // fixed until the camera, selection or underlying snapshot changes.
  function present(){
    if(!width||!height||host.hidden)return;
    display.setTransform(1,0,0,1,0,0);
    if(local)display.clearRect(0,0,canvas.width,canvas.height);
    display.drawImage(scene,0,0);
    if(local)return;
    display.setTransform(scale,0,0,scale,0,0);
    display.fillStyle='#fffbec';
    for(const p of dust){
      display.globalAlpha=.53+.42*sin(clock*p.speed+p.phase);
      display.fillRect(p.x-.8,p.y-.8,p.k*1.6,p.k*1.6);
    }
    display.globalAlpha=1;
    for(const {p,q,v,tint,phase} of traces){
      const f=fraction(clock*.15+phase),g=1-f;
      const x=p.x*g*g+2*g*f*v.x+q.x*f*f,y=p.y*g*g+2*g*f*v.y+q.y*f*f;
      if(covered(x,y)||Math.hypot(x-p.x,y-p.y)<13||Math.hypot(x-q.x,y-q.y)<13)continue;
      display.fillStyle=tint+'47';display.beginPath();display.arc(x,y,5,0,tau);display.fill();
      display.fillStyle=tint;display.beginPath();display.arc(x,y,2,0,tau);display.fill();
    }
  }
  function moveCamera(){
    if(!cameraFrame)cameraFrame=requestAnimationFrame(()=>{
      cameraFrame=null;paint(true);
    });
    clearTimeout(settle);
    settle=setTimeout(()=>paint(),125);
  }
  function resize(){
    width=canvas.clientWidth;height=canvas.clientHeight;
    scale=Math.min(devicePixelRatio||1,2,Math.sqrt(2300000/(width*height||1)));
    if(canvas.width!==Math.round(width*scale))canvas.width=Math.round(width*scale);
    if(canvas.height!==Math.round(height*scale))canvas.height=Math.round(height*scale);
    if(scene.width!==canvas.width)scene.width=canvas.width;
    if(scene.height!==canvas.height)scene.height=canvas.height;
    paint();
  }
  function tick(now){
    frame=null;
    if(stopped||local||document.hidden||host.hidden||!active||dragging||pinch)return;
    if(now-last>40){
      const dt=Math.min(.06,(now-last)/1000);
      clock+=dt;
      // The tasks stay anchored while light flows along their paths.
      last=now;present();
    }
    start();
  }
  function start(){
    if(!frame&&!local&&!stopped&&active&&!host.hidden&&!document.hidden&&
      (dust.length||traces.length))frame=requestAnimationFrame(tick);
  }
  function pause(value){
    stopped=value;
    if(stopped&&frame){cancelAnimationFrame(frame);frame=null;}
    animate.textContent=stopped?'▶':'Ⅱ';
    animate.title=stopped?'Play motion':'Pause motion';
    animate.setAttribute('aria-label',animate.title);start();
  }
  const touches=new Map();
  let pinch;
  const maxZoom=()=>near||local?1.18:8;
  function setPan(x,y){
    const limit=(view.zoom-1)*.52;
    view.panX=clip(x/width-.5,-limit,limit);
    view.panY=clip((y-origin.restY)/height,-limit,limit);
    view.free=true;
  }
  function zoom(n,at,previous=at){
    if(at&&!near&&!local){
      // A wheel or pinch can explore a different cluster without changing
      // the task open in the inspector.
      let nearest=78;
      view.anchor=null;
      for(const p of projected){
        const d=Math.hypot(p.x-previous.x,p.y-previous.y);
        if(d<nearest){nearest=d;view.anchor=p.task.id;}
      }
    }
    const old=view.zoom, next=clip(old*n,.55,maxZoom());
    view.zoom=Math.abs(next-1)<.001?1:next;
    if(view.zoom<=1){
      view.free=false;view.anchor=null;view.panX=view.panY=0;
    }else if(!near&&!local&&origin&&(at||view.free)){
      const focus=at||{x:width/2,y:origin.restY};
      const prior=previous||focus, ratio=view.zoom/old;
      setPan(focus.x+(origin.x-prior.x)*ratio,focus.y+(origin.y-prior.y)*ratio);
    }
    clear();
    if(at)moveCamera();else paint();
  }
  canvas.addEventListener('wheel',e=>{
    if(!e.deltaY||dragging||pinch||e.ctrlKey||e.metaKey)return;
    const dy=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?height:1);
    if((view.zoom<=.55&&dy>0)||(view.zoom>=maxZoom()&&dy<0))return;
    e.preventDefault();
    zoom(Math.exp(clip(-dy*.002,-.31,.31)),{x:e.offsetX,y:e.offsetY});
  },{passive:false});
  minus.onclick=()=>zoom(1/1.25);plus.onclick=()=>zoom(1.25);
  reset.onclick=()=>{Object.assign(view,initial);clear();paint();};
  animate.onclick=()=>pause(!stopped);
  motion.addEventListener('change',()=>pause(motion.matches));pause(stopped);
  document.addEventListener('visibilitychange',start);
  window.addEventListener('spark:theme',()=>{markColor=accent();paint();});
  new ResizeObserver(resize).observe(canvas);
  new IntersectionObserver(([entry])=>{active=entry.isIntersecting;start();}).observe(canvas);
  const target=e=>{
    const x=e.offsetX,y=e.offsetY;
    const label=labels.find(r=>x>=r.x&&y>=r.y&&x<=r.x+r.w&&y<=r.y+r.h);
    if(label)return label.task;
    const p=projected.reduce((best,c)=>{
      const dist=Math.hypot(c.x-x,c.y-y);
      return dist<(best?.dist??(e.pointerType==='touch'?20:13))?{task:c.task,dist}:best;
    },null);
    return p?.task;
  };
  function clear(){hover=0;tip.hidden=true;tip.textContent='';canvas.style.cursor='grab';start();}
  function fingers(){
    const [a,b]=touches.values();
    return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.max(1,Math.hypot(a.x-b.x,a.y-b.y))};
  }
  canvas.onpointerdown=e=>{
    if(!origin||e.button!==0||touches.size>=2||(!e.isPrimary&&e.pointerType!=='touch'))return;
    canvas.setPointerCapture(e.pointerId);
    if(e.pointerType==='touch'){
      touches.set(e.pointerId,{x:e.offsetX,y:e.offsetY});
      if(touches.size===2){
        dragging=null;pinch=fingers();clear();return;
      }
    }
    dragging={id:e.pointerId,x:e.clientX,y:e.clientY,...view,task:target(e),
      pan:!near&&!local&&view.zoom>1&&!e.shiftKey,cx:origin.x,cy:origin.y};
    clear();canvas.style.cursor='grabbing';
  };
  canvas.onpointermove=e=>{
    if(touches.has(e.pointerId)){
      touches.set(e.pointerId,{x:e.offsetX,y:e.offsetY});
      if(pinch){
        const next=fingers();
        zoom(next.d/pinch.d,next,pinch);pinch=next;return;
      }
    }
    if(dragging){
      if(dragging.id!==e.pointerId)return;
      const dx=e.clientX-dragging.x,dy=e.clientY-dragging.y;
      if(Math.hypot(dx,dy)>4)dragging.moved=true;
      if(dragging.moved){
        if(dragging.pan){view.anchor=null;setPan(dragging.cx+dx,dragging.cy+dy);}
        else{view.yaw=dragging.yaw+dx*.009;view.pitch=clip(dragging.pitch-dy*.006,-.55,.44);}
        moveCamera();
      }
    }else if(e.pointerType!=='touch'){
      const t=target(e);
      if(!t){if(hover){clear();paint();}return;}
      if(hover===t.id)return;
      hover=t.id;canvas.style.cursor='pointer';
      tip.hidden=!!labels.find(l=>l.task.id===t.id&&l.lines&&!l.clipped);
      tip.textContent=details.get(t.id)?.summary||'';paint();
    }
  };
  function release(e){
    touches.delete(e.pointerId);
    if(pinch){
      pinch=null;dragging=null;clear();paint();return;
    }
    if(dragging?.id!==e.pointerId)return;
    const pick=e.type==='pointerup'&&!dragging.moved&&dragging.task;
    dragging=null;clear();
    if(pick&&details.has(pick.id)&&pick.id!==selected){
      if(!local&&!near&&view.zoom>=detailZoom){
        setPan(origin.x,origin.y);view.anchor=pick.id;
      }
      onSelect(pick.id);
    }
    else if(pick&&!open.hidden&&pick.id===selected)onOpen(pick.id);
    else paint();
  }
  canvas.onpointerup=canvas.onlostpointercapture=canvas.onpointercancel=release;
  canvas.onpointerleave=()=>{if(!dragging&&!pinch&&hover){clear();paint();}};
  canvas.onkeydown=e=>{
    if(e.ctrlKey||e.altKey||e.metaKey)return;
    const k=e.key;
    if(k==='Home')reset.click();
    else if(k==='Escape'&&near)toggle.click();
    else if(k==='Enter'&&!open.hidden)open.click();
    else if(k===' '&&!local)pause(!stopped);
    else if(k==='+'||k==='=')zoom(1.25);
    else if(k==='-')zoom(1/1.25);
    else if(points.length&&(k==='PageUp'||k==='PageDown')){
      const i=points.findIndex(p=>p.task.id===selected), n=points.length;
      const next=i<0?0:(i+(k==='PageUp'?-1:1)+n)%n;
      clear();
      onSelect(points[next].task.id,false);
    }else if(['ArrowRight','ArrowLeft','ArrowUp','ArrowDown'].includes(k)){
      if(k==='ArrowRight')view.yaw+=.15;
      if(k==='ArrowLeft')view.yaw-=.15;
      const change=k==='ArrowUp' ? .15:k==='ArrowDown'?-.15:0;
      view.pitch=clip(view.pitch+change,-.55,.44);
      clear();
      if(e.repeat)moveCamera();else paint();
    }else return;
    e.preventDefault();
  };
  menu.onchange=()=>{
    const id=Number(menu.value);
    if(details.has(id))onSelect(id);
  };
  open.onclick=()=>{if(!open.hidden)onOpen(selected);};
  let current, marked=new Map();
  toggle.onclick=()=>{
    if(!current||toggle.disabled)return;
    near=!near;
    if(near)Object.assign(close,initial);
    update(...current);
  };
  function update(tasks,allEdges,id,detail=false,readonly=false,changes=new Map(),history=[]){
    marked=readonly?new Map():changes;
    current=[tasks,allEdges,id,detail,readonly,changes,history];
    layoutKey='';clear();
    if(detail!==local||id!==selected){
      near=false;
      if(detail)Object.assign(close,initial);
      if(id!==selected&&full.anchor!==id){full.free=false;full.anchor=null;}
    }
    local=detail;
    selected=id;
    const byId=new Map(tasks.map(t=>[t.id,t]));
    const links=allEdges.filter(e=>e.from!==e.to&&byId.has(e.from)&&byId.has(e.to));
    const direct=links.filter(e=>e.from===id||e.to===id);
    const neighbors=new Set([id,...direct.flatMap(e=>[e.from,e.to])]);
    if(!direct.length)near=false;
    const center=local||near;
    const list=center?tasks.filter(t=>neighbors.has(t.id)):tasks;
    details=taskDetails(list,history,marked,readonly);
    view=center?close:full;
    edges=direct;
    routes=center?direct:links;
    if(center){
      const ring=list.filter(t=>t.id!==id);
      // A second ring keeps larger families reachable on touch screens.
      const inner=ring.length>12?Math.floor(ring.length/3):0;
      points=ring.map((task,i)=>{
        const inside=i<inner,angle=(inside?i/inner:(i-inner)/(ring.length-inner))*tau;
        return {task,r:inside ? .48:.814,angle:angle+(inside ? .2:-.43),z:0};
      });
      if(byId.has(id))points.unshift({task:byId.get(id),angle:0,r:0,z:0});
    }else{
      const forks=links.filter(e=>e.kind==='branch');
      const signature=JSON.stringify([tasks.map(t=>t.id),forks.map(e=>[e.from,e.to])]);
      if(topology!==signature){
        topology=signature;
        locations=taskGroups(tasks,forks);
        if(!byId.has(full.anchor))full.anchor=null;
        if(!byId.has(selected))Object.assign(full,initial);
      }
      points=locations.map(p=>({...p,task:byId.get(p.id)}));
    }
    host.classList.toggle('local',local);
    toggle.hidden=local;
    toggle.disabled=!direct.length;
    toggle.textContent=near?'Show all':'Connections · '+direct.length;
    toggle.setAttribute('aria-pressed',String(near));
    toggle.title=near?'Return to the Galaxy':direct.length?'Focus on connected tasks':'No connections in this view';
    open.hidden=local||readonly||!byId.has(id);
    const selectedInfo=details.get(id)?.summary;
    const status=$('.visit-sr');
    const announcement=selectedInfo||(tasks.length?'Choose a task':'No tasks visible');
    if(status.textContent!==announcement)status.textContent=announcement;
    menu.title=announcement;
    canvas.setAttribute('aria-label','3D task map. '+(center?'Connections for task #'+id+'.':'Select a star to inspect a task. Zoom in for titles, owners, activity and notes.')+
      ' Drag or use arrow keys to orbit. Drag to pan when zoomed. Plus and minus zoom. Home resets the view. Page Up and Page Down select tasks.'+
      (open.hidden?'':' Enter opens the selected task.')+(local?'':' Space pauses or resumes motion.')+(near?' Escape shows all tasks.':''));
    const signature=JSON.stringify([!!selectedInfo,...details.values()]);
    if(key!==signature){
      key=signature;
      const options=list.map(t=>{
        const option=new Option((marked.has(t.id)?'New · ':'')+'#'+t.id+' · '+t.title,t.id);
        option.setAttribute('aria-label',details.get(t.id).summary);
        return option;
      });
      if(!selectedInfo){
        const placeholder=new Option(list.length?'Choose a task':'No tasks visible','');
        placeholder.disabled=true;options.unshift(placeholder);
      }
      menu.replaceChildren(...options);
    }
    menu.disabled=!list.length;
    menu.value=selectedInfo?String(id):'';
    resize();start();
  }
  return update;
}
