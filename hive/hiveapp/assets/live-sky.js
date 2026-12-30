// Spread crowded rings on narrow displays. Only the projected coordinates
// move, so panning, zooming and fresh data keep each group's world position.
export function separateMarkers(targets, selected, width, height, zoom) {
  if (width <= 0 || height <= 0 || width >= 640 || zoom >= 1.8 || targets.length > 80) return;
  const maxShift = Math.min(34, width / 10, height / 5) * Math.min(1, (1.8 - zoom) / .6);
  const rows = targets.map(({p,g}) => ({p, id:g.id, x:p.x, y:p.y})).sort((a,b) => a.id - b.id);
  function move(row, dx, dy) {
    if (row.id === selected) return;
    const x = row.p.x + dx - row.x, y = row.p.y + dy - row.y;
    const scale = maxShift / Math.max(maxShift, Math.hypot(x, y));
    row.p.x = row.x + x * scale;
    row.p.y = row.y + y * scale;
  }
  for (let pass = 0; pass < 6; pass++) {
    for (let i = 0; i < rows.length; i++) {
      const a = rows[i];
      for (let j = i + 1; j < rows.length; j++) {
        const b = rows[j];
        const anchored = a.id === selected || b.id === selected;
        const x = b.p.x - a.p.x, y = b.p.y - a.p.y, d = Math.hypot(x,y);
        const overlap = (anchored ? 30 : 22) - d;
        if (overlap <= 0) continue;
        const amount = anchored ? overlap : overlap / 2;
        const dx = d ? amount*x/d : amount, dy = d ? amount*y/d : 0;
        move(a, -dx, -dy);
        move(b, dx, dy);
      }
    }
    // Keep the count and camera controls clear on short phone displays.
    for (const row of rows) {
      const {x,y} = row.p;
      if (x < 185 && y < 36) move(row, 0, 36 - y);
      if (x > width-190 && y > height-58) {
        const left = width-190-x, up = height-58-y;
        if (left > up) move(row,left,0);
        else move(row,0,up);
      }
    }
  }
}

// World coordinates for the spiral, groups and individual branches share one camera.
// The dust layer only needs to be projected again when the camera moves.
export function createSky(host,{starHome,dustHome,galaxySeed,satellites,stages,brand,short,select}){
  const canvas=host.querySelector('canvas'), ctx=canvas.getContext('2d',{alpha:false});
  const label=host.querySelector('.lg-float'), fit=host.querySelector('[data-zoom=fit]');
  const back=document.createElement('canvas'), bg=back.getContext('2d',{alpha:false});
  if(!ctx||!bg){
    canvas.hidden=true;
    host.querySelector('.lg-footer').hidden=true;
    const message=document.createElement('p');
    message.className='lg-no-canvas';
    message.textContent='The map is unavailable. Use Find work to browse all groups.';
    host.append(message);
    return {reset(){},update(){},select(){},destroy(){}};
  }
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const tau=Math.PI*2, clamp=(x,l,h)=>Math.max(l,Math.min(x,h));
  const idle=()=>({yaw:-.34,tilt:.83,zoom:1,dx:0,dy:0});
  let cam=idle(), width=0,height=0,ratio=1,scene,group,task,targets=[];
  let dirty=true,frame=0,destroyed=false,tween=null;
  const waves=new Map(),home=new Map(),dust=[],sky=[],sprites=new Map();
  const colors=['#ffe5ae','#f3ac6f','#76acfb','#bda2ff','#aff0ff','#ffe8d9','#e694cb'];
  const rand=galaxySeed(2,783509);
  for(let i=0;i<44000;i++){
    const p=dustHome(i), r=Math.hypot(p[0],p[2]);
    const b=rand(), key=r<.24?(b>.55?0:1):r<.37&&b<.48?1:b<.37?2:b<.61?3:b<.79?4:b<.9?5:6;
    dust.push({p,key,k:rand()**5,glow:rand()<.064});
  }
  for(let i=0;i<1350;i++)sky.push([rand(),rand(),rand()**4]);
  function sprite(color){
    if(sprites.has(color))return sprites.get(color);
    const s=document.createElement('canvas');s.width=s.height=96;
    const c=s.getContext('2d'),g=c.createRadialGradient(48,48,0,48,48,48);
    for(const [x,a] of [[0,'ff'],[.13,'a5'],[.36,'43'],[.72,'0d'],[1,'00']])g.addColorStop(x,color+a);
    c.fillStyle=g;c.fillRect(0,0,96,96);sprites.set(color,s);return s;
  }
  function glow(c,p,r,color,alpha){
    c.globalAlpha=alpha;c.drawImage(sprite(color),p.x-r,p.y-r,2*r,2*r);c.globalAlpha=1;
  }
  function dot(c,p,r,ink){
    c.fillStyle=ink;c.beginPath();c.arc(p.x,p.y,r,0,tau);c.fill();
  }
  function camera(v){
    const cy=Math.cos(v.yaw),sy=Math.sin(v.yaw),ct=Math.cos(v.tilt),st=Math.sin(v.tilt);
    const mx=width*.5+v.dx,my=height*.5+v.dy;
    const R=Math.max(40,Math.min(width*.433,(height-60)*.518))*v.zoom;
    return xyz=>{
      const x=cy*xyz[0]-sy*xyz[2],z=sy*xyz[0]+cy*xyz[2];
      const depth=z*ct+xyz[1]*st, scale=3.9/(3.9-depth);
      return {x:mx+R*x*scale,y:my+R*(z*st-xyz[1]*ct)*scale,z:depth,k:scale};
    };
  }
  const inFrame=(p,g=20)=>p.x>-g&&p.x<width+g&&p.y>-g&&p.y<height+g;
  function paintDust(project){
    bg.globalCompositeOperation='source-over';bg.fillStyle='#030610';bg.fillRect(0,0,width,height);
    bg.globalCompositeOperation='lighter';
    for(const [x,y,k] of sky){
      bg.fillStyle='rgba(137,176,220,'+(.16+k*.57)+')';
      bg.fillRect((x*width+cam.dx*.04+width*2)%width,(y*height+cam.dy*.04+height*2)%height,.65+k,.65+k);
    }
    const center=project([0,0,0]), r=Math.min(width,height)*cam.zoom;
    glow(bg,center,.68*r,'#1c3484',.43);
    glow(bg,center,.23*r,'#c57747',.19);
    const z=Math.sqrt(cam.zoom),atten=Math.min(1,1.24/z)*clamp(width/860,.29,1);
    for(const a of dust){
      const p=project(a.p);if(!inFrame(p,40))continue;
      const color=colors[a.key],k=a.k;
      if(a.glow)glow(bg,p,(13+18*k)*p.k*z,color,(.028+k*.058)*atten);
      const w=Math.min(2.45,(.64+1.12*k)*p.k*z);
      bg.globalAlpha=(.2+.49*k)*atten;bg.fillStyle=color;
      bg.fillRect(p.x-w/2,p.y-w/2,w,w);
    }
    bg.globalAlpha=1;bg.globalCompositeOperation='source-over';
    // Darken the very dense core without flattening the arms.
    glow(bg,center,.13*r,'#ffc386',.25);
    dirty=false;
  }
  function landmark(id){
    if(!home.has(id))home.set(id,starHome(id));
    return home.get(id);
  }
  const loc=(g,t)=>{
    if(!t||t.id===g.id)return landmark(g.id);
    const d=satellites(g.id,t.id);
    return landmark(g.id).map((u,i)=>u+d[i]);
  };
  function arc(a,b,ink,dashed=false){
    ctx.save();ctx.strokeStyle=ink;ctx.lineWidth=1;
    if(dashed)ctx.setLineDash([3,5]);
    ctx.beginPath();ctx.moveTo(a.x,a.y);
    ctx.quadraticCurveTo((a.x+b.x)*.5+(a.y-b.y)*.125,(a.y+b.y)*.5+(b.x-a.x)*.125,b.x,b.y);
    ctx.stroke();ctx.restore();
  }
  function ring(p,r,color,alpha=1){
    ctx.globalAlpha=alpha;ctx.lineWidth=1.35;ctx.strokeStyle=color;
    ctx.beginPath();ctx.arc(p.x,p.y,r,0,tau);ctx.stroke();ctx.globalAlpha=1;
  }
  function star(p,color,size,highlight){
    ctx.globalCompositeOperation='lighter';
    glow(ctx,p,size*4.4,color,highlight?.86:.47);
    ctx.globalCompositeOperation='source-over';
    dot(ctx,p,size+.8,'#0b1326');dot(ctx,p,size,color);dot(ctx,p,size*.51,'#ffffff');
    if(highlight){ring(p,size+5,color);ring(p,size+10,color,.37)}
  }
  // Unlike the background stars, every group has a dark disc and a ring.
  // The arc lengths represent the same stage counts shown by the Board.
  function groupMarker(obj,selected,density){
    const {p,g}=obj;
    const radius=selected?11:clamp((7+Math.log2(g.total+1)*.92)*density,4.4,11);
    const ink=selected?'#ffe0a2':stages[g.root.state]?.color||stages.open.color;
    const recent=waves.has(g.id)||g===scene.groups[0];
    glow(ctx,p,radius*3.4,ink,selected?.62:recent?.42:.22);
    dot(ctx,p,radius+2.6,'#050b19');
    let angle=-tau/4;
    ctx.lineWidth=clamp(radius*.27,1.55,2.7);
    for(const stage in g.counts){
      const count=g.counts[stage];
      if(!count)continue;
      const span=tau*count/g.total;
      const gap=count===g.total?0:Math.min(.085,span/5);
      ctx.strokeStyle=stages[stage].color;
      ctx.beginPath();ctx.arc(p.x,p.y,radius,angle+gap,angle+span-gap);ctx.stroke();
      angle+=span;
    }
    if(!g.total)ring(p,radius,ink);
    dot(ctx,p,radius*.45,ink);
    dot(ctx,p,radius*.23,'#fff');
    if(selected||recent)ring(p,radius+4,ink,selected?1:.75);
    if(selected)ring(p,radius+7,ink,.44);
    obj.radius=radius+(selected?7:3);
  }
  function paint(now){
    frame=0;
    if(!scene||!width||!height||destroyed||document.hidden)return;
    if(tween){
      const t=clamp((now-tween.start)/420,0,1);
      const f=1-(1-t)**3;
      for(const k in cam)cam[k]=tween.from[k]+(tween.to[k]-tween.from[k])*f;
      dirty=true;if(t===1)tween=null;
    }
    fit.textContent=(Math.round(cam.zoom*10)/10)+'×';
    const project=camera(cam);
    if(dirty)paintDust(project);
    ctx.drawImage(back,0,0,width,height);
    targets=[];
    const points=new Map(), subs=[];
    for(const g of scene.groups){
      const p=project(landmark(g.id));
      points.set(g.id,p);
      if(inFrame(p))targets.push({p,g});
    }
    separateMarkers(targets,group?.id,width,height,cam.zoom);
    if(group){
      const center=points.get(group.id);
      for(const [a,b] of scene.links){
        const x=scene.byTask.get(a),y=scene.byTask.get(b);
        if(x!==y&&(x===group||y===group))arc(points.get(x.id),points.get(y.id),'#dda6ff96',true);
      }
      // At overview scale a child would cover the group ring it belongs to.
      if(cam.zoom>1.8)for(const t of group.tasks.slice(1)){
        const p=project(loc(group,t));
        const active=task===t.id||(!task&&group.latest?.task===t.id);
        arc(center,p,active?'#ffdeadcc':'#b9def477');
        subs.push({p,g:group,t});
      }
    }
    const tint=t=>stages[t.state]?.color||'#95badb';
    targets.sort((a,b)=>a.p.z-b.p.z);
    const selected=targets.find(a=>a.g===group);
    const expanded=cam.zoom>2.05;
    const density=clamp(Math.sqrt(width*height/(Math.max(1,targets.length)*2100)),.52,width<520?.84:1);
    for(const obj of targets)if(obj!==selected)groupMarker(obj,false,density);
    if(selected)groupMarker(selected,true,density);
    for(const sub of subs){
      const {p,t}=sub;
      if(!inFrame(p))continue;
      const bright=task===t.id||(!task&&group.latest?.task===t.id);
      star(p,brand(t.owner),bright?4.4:3.2,bright);
      if(expanded)targets.push(sub);
    }
    // Keep dense families responsive during a drag. Every task remains
    // selectable in Find work even when its label does not fit the map.
    const occupied=[];
    const maxLabels=clamp(Math.floor(width*height/40000),3,14);
    function tag(obj,title,prime,ink){
      if(!obj||occupied.length>=maxLabels||!inFrame(obj.p,0))return;
      const {p}=obj;
      ctx.font=(prime?'650 13px':'550 12px')+' system-ui,sans-serif';
      let text=short(title,width<520?21:prime?41:27);
      while(ctx.measureText(text).width>width-36&&Array.from(text).length>2)
        text=short(text,Array.from(text).length-1);
      const w=ctx.measureText(text).width+18,h=prime?29:25;
      let x,y;
      const candidates=[[0,-h-21],[0,22],[w*.5+19,-h*.5],[-w*.5-19,-h*.5],[0,-h-53],[0,54],
        [w*.5+27,-h-29],[-w*.5-27,30],[-w*.5-27,-h-29],[w*.5+27,30],[0,86],[0,-h-84]];
      for(const [dx,dy] of candidates){
        const pos=p.y+dy;
        x=clamp(p.x-w*.5+dx,9,width-w-9);
        if(Math.abs(x+w*.5-p.x)>w*.5+34)continue;
        const collides=occupied.some(r=>r.x<x+w+4&&x<r.x+r.w+4&&r.y<pos+h+5&&pos<r.y+r.h+5);
        const overlaps=targets.some(s=>{
          const r=s.radius||8;
          return s.p.x>x-r&&s.p.x<x+w+r&&s.p.y>pos-r&&s.p.y<pos+h+r;
        });
        if(!overlaps&&!collides&&pos>36&&pos+h<height-56){y=pos;break}
      }
      if(y===undefined)return;
      ctx.strokeStyle=prime?'#ffde9fcc':'#b0c6f47a';ctx.lineWidth=1;
      ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(clamp(p.x,x+5,x+w-5),clamp(p.y,y+1,y+h-1));ctx.stroke();
      ctx.fillStyle=prime?'#111827f7':'#091120e8';
      ctx.strokeStyle=prime?ink+'c8':'#a7c7f354';ctx.lineWidth=1;
      ctx.beginPath();ctx.roundRect(x,y,w,h,7);ctx.fill();ctx.stroke();
      ctx.fillStyle=prime?ink:'#e0ecff';ctx.textBaseline='middle';ctx.fillText(text,x+9,y+h/2);
      obj.box={x,y,w,h};occupied.push(obj.box);
    }
    const activeSub=subs.find(s=>s.t.id===task);
    const concise=expanded&&subs.length>0&&group?.root.owner;
    tag(activeSub||selected,activeSub?.t.owner||activeSub?.t.title||concise||group?.root.title||'',true,'#ffe0a2');
    if(activeSub&&concise)tag(selected,concise,false,brand(concise));
    if(expanded){
      for(const obj of subs.slice(0,80))if(obj!==activeSub)tag(obj,obj.t.owner||obj.t.title,false,brand(obj.t.owner));
    }
    for(const g of scene.groups.slice(0,maxLabels)){
      if(g!==group)tag(targets.find(a=>a.g===g),g.root.title,false,tint(g.root));
    }
    for(const [id,start] of waves){
      const g=scene.byTask.get(id),t=scene.tasks.get(id),age=now-start;
      if(!g||age>6000){waves.delete(id);continue}
      if(id!==g.id&&(!expanded||g!==group))continue;
      const p=project(loc(g,t)), f=(age%2000)/2000;
      ring(p,reduced.matches?12:8+f*32,'#7ffce4',reduced.matches?.86:(1-f)*.94);
    }
    if(tween||waves.size&&!reduced.matches)redraw();
  }
  function redraw(changed=false){
    dirty=dirty||changed;
    if(!frame&&!destroyed)frame=requestAnimationFrame(paint);
  }
  function resize(){
    // Phones can temporarily hide the map while a reader checks their ideas.
    if(!host.clientWidth||!host.clientHeight)return;
    const ow=width,oh=height;
    width=host.clientWidth;height=host.clientHeight;
    if(ow&&oh&&(ow!==width||oh!==height)&&cam.zoom>2&&group){cam.dx=cam.dy=0;const p=camera(cam)(loc(group,scene.tasks.get(task)));cam.dx=width*.5-p.x;cam.dy=height*.5-p.y;}
    ratio=Math.min(2,devicePixelRatio||1);
    for(const c of [canvas,back]){c.width=Math.round(width*ratio);c.height=Math.round(height*ratio)}
    for(const context of [ctx,bg])context.setTransform(ratio,0,0,ratio,0,0);
    redraw(true);
  }
  const observe=new ResizeObserver(resize);observe.observe(host);
  function fly(to){
    if(reduced.matches){cam=to;tween=null}
    else tween={start:performance.now(),from:{...cam},to};
    redraw(true);
  }
  function focusOn(g,id){
    if(!g)return;
    if(!width||!height)resize();
    // On a phone, use more of the zoom range to separate child tasks.
    const familyZoom=width<520?clamp(1250/Math.max(40,Math.min(width*.433,(height-60)*.518)),6.6,14):6.6;
    const to={...cam,dx:0,dy:0,zoom:g.tasks.length>1?familyZoom:3.45};
    const p=camera(to)(loc(g,scene.tasks.get(id)));
    to.dx=width*.5-p.x;to.dy=height*.5-p.y;
    fly(to);
  }
  function zoom(factor,x=width*.5,y=height*.5){
    tween=null;
    const k=clamp(cam.zoom*factor,.48,14)/cam.zoom;
    cam.dx=k*cam.dx+(1-k)*(x-width*.5);
    cam.dy=k*cam.dy+(1-k)*(y-height*.5);
    cam.zoom*=k;redraw(true);
  }
  function pick(x,y){
    let result=null,dist=13;
    for(const obj of targets){
      const b=obj.box;
      if(b&&x>=b.x&&x<=b.x+b.w&&y>=b.y&&y<=b.y+b.h)return obj;
      const d=Math.hypot(x-obj.p.x,y-obj.p.y);
      if(d<dist){dist=d;result=obj}
    }
    return result;
  }
  const down=new Map();
  let dragged=false,start=null;
  const coords=e=>{const b=canvas.getBoundingClientRect();return [e.clientX-b.left,e.clientY-b.top]};
  const hide=()=>{label.hidden=true;canvas.style.cursor='grab'};
  canvas.onpointerleave=hide;
  canvas.onpointerdown=e=>{
    if(e.button!==0)return;
    hide();tween=null;canvas.setPointerCapture(e.pointerId);
    start=coords(e);down.set(e.pointerId,start);dragged=down.size>1;
    canvas.style.cursor='grabbing';
  };
  canvas.onpointermove=e=>{
    const [x,y]=coords(e),old=down.get(e.pointerId);
    if(!old){
      const obj=pick(x,y);
      if(!obj)return hide();
      canvas.style.cursor='pointer';
      const t=obj.t||obj.g.root;
      const summary=!obj.t&&obj.g.total>1?obj.g.counts.done+' of '+obj.g.total+' accepted':stages[t.state]?.label;
      label.textContent=t.title+'  ·  '+[t.owner,summary].filter(Boolean).join(' · ');
      label.hidden=false;
      label.style.left=clamp(x+18,10,width-label.offsetWidth-10)+'px';
      label.style.top=clamp(y+17,10,height-label.offsetHeight-10)+'px';
      return;
    }
    down.set(e.pointerId,[x,y]);
    if(down.size===2){
      const [u,v]=[...down].find(([id])=>id!==e.pointerId)[1];
      zoom(Math.hypot(x-u,y-v)/Math.max(1,Math.hypot(old[0]-u,old[1]-v)),(x+u)/2,(y+v)/2);
      return;
    }
    const dx=x-old[0],dy=y-old[1];
    if(Math.hypot(x-start[0],y-start[1])>3)dragged=true;
    if(!dragged)return;
    if((cam.zoom>2||e.shiftKey)&&!e.altKey){cam.dx+=dx;cam.dy+=dy}
    else {cam.yaw+=dx*.006;cam.tilt+=dy*.006}
    redraw(true);
  };
  canvas.onpointerup=e=>{
    if(!down.delete(e.pointerId))return;
    if(!dragged){
      const item=pick(...coords(e));
      if(item)select(item.g,item.t);
    }
    hide();
  };
  canvas.onpointercancel=e=>{down.delete(e.pointerId);hide()};
  canvas.addEventListener('wheel',e=>{
    if(e.ctrlKey||e.metaKey)return;
    e.preventDefault();hide();
    zoom(Math.exp(-clamp(e.deltaY*(e.deltaMode?16:1),-180,180)*.0018),...coords(e));
  },{passive:false});
  const reset=()=>fly(idle());
  host.querySelectorAll('[data-zoom]').forEach(b=>b.onclick=()=>{
    switch(b.dataset.zoom){
      case 'fit':return reset();
      case 'focus':return focusOn(group,task);
      default:zoom(b.dataset.zoom==='in'?1.4:1/1.4);
    }
  });
  canvas.onkeydown=e=>{
    if(e.ctrlKey||e.metaKey||e.altKey)return;
    if(e.key==='Home')reset();
    else if(['+','=','-'].includes(e.key))zoom(e.key==='-'?.8:1.25);
    else if(['ArrowRight','ArrowLeft','ArrowUp','ArrowDown'].includes(e.key)){
      tween=null;
      cam.yaw+=e.key==='ArrowRight'?.1:e.key==='ArrowLeft'?-.1:0;
      cam.tilt+=e.key==='ArrowUp'?.1:e.key==='ArrowDown'?-.1:0;
      redraw(true);
    }else return;
    e.preventDefault();
  };
  function resume(){if(!document.hidden)redraw()}
  document.addEventListener('visibilitychange',resume);
  let expire;
  return {
    reset,
    update(next,g,id,arrived){
      scene=next;group=g;task=id;targets=[];hide();
      for(const e of arrived){
        waves.set(e.task,performance.now());
        waves.set(scene.byTask.get(e.task).id,performance.now());
      }
      if(arrived.length){
        clearTimeout(expire);expire=setTimeout(()=>redraw(),6050);
      }
      redraw();
    },
    select(g,id,move){group=g;task=id;if(move)focusOn(group,id);else redraw()},
    destroy(){destroyed=true;cancelAnimationFrame(frame);clearTimeout(expire);observe.disconnect();document.removeEventListener('visibilitychange',resume)}
  };
}
