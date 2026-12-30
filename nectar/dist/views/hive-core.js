// Spark's task map. Each stationary contact belongs to a visible card.
const tau = 2*Math.PI;
const pi = Math.PI;
const {sin,cos}=Math;
const controllers=new WeakMap();

export function core() {
  return '<canvas class="spark-field" tabindex="0" role="group" aria-label="3D task orbits. Drag or use arrow keys to rotate. Home resets the view. Space toggles motion. Select a light or its task card."></canvas>'+
    '<span class="orbit-tip" hidden></span><div class="orbit-tools"><span>Drag to rotate</span><button type="button" class="view-reset" hidden>Reset view</button></div>';
}

function mount(host) {
  const panel=host.querySelector('.ws-canvas');
  const canvas=host.querySelector('.spark-field');
  const pen=canvas.getContext('2d');
  const motion=matchMedia('(prefers-reduced-motion: reduce)');
  const toggle=host.querySelector('#ws-motion');
  let paused=motion.matches, visible=true, raf, last=0, phase=0, ignition=-Infinity;
  let theme,unit=1,reaction=-Infinity,previousSelection,changedTask;

  let compact=false;
  const tracks=['open','working','review','done'];
  const tip=panel.querySelector('.orbit-tip');
  const reset=panel.querySelector('.view-reset'), hint=panel.querySelector('.orbit-tools span');
  const turn={yaw:0,pitch:0};
  let drag=null, beacons=[], groups=[];
  let points=[], hover, w=0,h=0,centerX,centerY,r,size;
  function circle(x,y,radius,fill,stroke,width=1) {
    pen.beginPath();pen.arc(x,y,radius,0,tau);
    if(fill) {pen.fillStyle=fill;pen.fill();}
    if(stroke) {pen.strokeStyle=stroke;pen.lineWidth=width;pen.stroke();}
  }
  function line(a,b,c,d,stroke,width=1){
    pen.beginPath();pen.moveTo(a,b);pen.lineTo(c,d);
    pen.strokeStyle=stroke;pen.lineWidth=width;pen.stroke();
  }
  function measure() {
    const css=getComputedStyle(document.documentElement);
    const color=name=>css.getPropertyValue('--'+name).trim();
    theme={dark:document.documentElement.dataset.theme==='dark',accent:color('accent'),
      wire:color('track'),panel:color('canvas'),pin:color('strong'),color};
    w=panel.clientWidth;
    h=canvas.clientHeight;
    if(!w||!h) return;
    if(drag)endDrag();
    const dpr=Math.min(devicePixelRatio||1,2);
    canvas.width=w*dpr;canvas.height=h*dpr;pen.setTransform(dpr,0,0,dpr,0,0);
    centerX=w*.5;centerY=h*.50;
    compact=innerWidth<=575 || panel.classList.contains('many');
    size=compact ? Math.min(h*.86,w*.71) : Math.min(w*.365,h*.79);
    r=size*.5;
    unit=r/119;
    tip.hidden=true;
    tip.style.top=Math.max(2,centerY-r-42)+'px';
    panel.querySelector('.orbit-tools').style.top=Math.min(h-32,centerY+r+18)+'px';
    const nodes=[...panel.querySelectorAll('.ws-node')];
    hover?.node.classList.remove('hovered');
    hover=undefined;
    canvas.style.cursor='';
    const left=Math.ceil(nodes.length/2);
    points=nodes.map((node,i)=>{
      const isLeft=i<left, k=isLeft?i:i-left, n=isLeft?left:nodes.length-left;
      const side=isLeft?-1:1;
      const y=(k+.5)/n;
      const angle=(isLeft?pi:0)+side*(y-.5)*2.65;
      node.classList.toggle('left',isLeft);
      node.style.top=(y*100)+'%';
      const active=node.getAttribute('aria-pressed')==='true';
      return cable({node,angle, x:centerX+cos(angle)*r, y:centerY+sin(angle)*r, active, side, top:h*y,
        port:isLeft ? node.offsetLeft+node.offsetWidth : node.offsetLeft,
        ink:theme.color(node.dataset.state)});
    });
    groups=tracks.map(state=>points.filter(p=>p.node.dataset.state===state));
    const main=points.find(p=>p.active);
    const selected=main?.node.dataset.task;
    const parent=main?.node.dataset.parentBranch || selected;
    for(const point of points){
      point.child=Boolean(parent && point.node.dataset.parentBranch===parent);
      point.root=point.node.dataset.task===parent;
      point.node.classList.toggle('family',point.child||point.root && points.some(p=>p.node.dataset.parentBranch===parent));
    }
    if(previousSelection && selected && selected!==previousSelection && !paused)reaction=performance.now();
    previousSelection=selected;
    draw();
  }
  function gradient(x,y,x2,y2,colors) {
    const g=pen.createLinearGradient(x,y,x2,y2);
    colors.forEach((v,i)=>g.addColorStop(i/(colors.length-1),v));
    return g;
  }
  function glow(x,y,radius,colors) {
    const g=pen.createRadialGradient(x,y,0,x,y,radius);
    colors.forEach((v,i)=>g.addColorStop(i/(colors.length-1),v));
    circle(x,y,radius,g);
  }
  function glint(x,y,a,tint) {
    pen.save();pen.translate(x,y);
    pen.beginPath();pen.moveTo(0,-a);
    for(let i=0;i<4;i++){
      pen.quadraticCurveTo(a*.10,-a*.1,a,0);pen.rotate(pi/2);
    }
    pen.fillStyle=tint;pen.fill();pen.restore();
  }
  // A fixed astrolabe scale keeps the task contacts still. Only the mechanism
  // inside it moves. Its depth is independent of the screen-space dial.
  function arc(radius,from,to,color,width=1) {
    pen.beginPath();pen.arc(0,0,radius,from,to);
    pen.strokeStyle=color;pen.lineWidth=width;pen.stroke();
  }
  function orb(x,y,radius,hue) {
    const body=pen.createRadialGradient(x-.32*radius,y-.45*radius,0,x,y,radius);
    body.addColorStop(0,'#ffffff');body.addColorStop(.28,hue);
    body.addColorStop(.78,theme.dark?'#633208':'#1f2893');
    body.addColorStop(1,'#11101c');
    glow(x,y,radius*2.6,[hue+'78',hue+'00']);
    circle(x,y,radius,body,hue,.65);
  }
  // Rotate a point on the orbital plane into camera space. The stationary
  // scale, wires and cards remain in screen space, independent of the camera.
  function projectOrbit(radius,tilt,roll,azimuth) {
    const u=radius*cos(azimuth), v=radius*sin(azimuth);
    const x=u*cos(roll)-v*tilt*sin(roll), y=u*sin(roll)+v*tilt*cos(roll);
    const z=v*Math.sqrt(1-tilt*tilt);
    const a=turn.yaw, b=turn.pitch;
    const rx=cos(a)*x+sin(a)*z, rz=cos(a)*z-sin(a)*x;
    const ry=cos(b)*y-sin(b)*rz, depth=sin(b)*y+cos(b)*rz;
    const scale=380/(380-depth);
    return {x:rx*scale,y:ry*scale,z:depth,scale};
  }
  function orrery(now) {
    const dark=theme.dark;
    const gold=dark?'#ffc365':'#385deb', pale=dark?'#fff1c4':'#738aff';
    const brass=dark?'#a16a2a':'#4158bc', dusk=dark?'#513012':'#99b0da';
    const t=phase, pulse=paused?0:Math.max(0,1-(now-Math.max(reaction,ignition))/1200);
    const focus=focusPoint(now);
    pen.save();pen.translate(centerX,centerY);pen.scale(unit,unit);
    circle(0,0,116,theme.panel);
    glow(0,0,138,dark?['#ff960e4f','#e579101d','#fda51a09','#fa8b0000']:['#7f9fff66','#d3e2ff55','#a3bdff00']);
    circle(0,0,119,null,dark?'#675132':'#afbfe8',.8);
    circle(0,0,103,null,brass+'70',.7);
    circle(0,0,99,null,brass+'60',.6);
    for(let i=0;i<144;i++){
      const a=i*tau/144, x=cos(a), y=sin(a);
      const n=i%12===0?102:i%3===0?106:109;
      line(x*n,y*n,x*112,y*112,i%12===0?gold:brass+'bd',i%3===0?1.1:.7);
    }
    for(let i=0;i<4;i++){
      const a=i*pi/2+t*.049;
      arc(100.5,a+.06,a+.51,gold,1.4);
      arc(100.5,a+.54,a+.61,pale,1.4);
      const z=i*pi/2;
      glint(cos(z)*112,sin(z)*112,4.2,gold);
    }
    if(focus){
      const a=focus.angle;
      arc(115,a-.102,a+.102,gold,2.1);
      line(cos(a)*111,sin(a)*111,cos(a)*98,sin(a)*98,gold,1.35);
      glint(cos(a)*98,sin(a)*98,5,pale);
    }
    // A slowly drifting dust field gives the moving planes depth even when idle.
    for(let i=1;i<=88;i++){
      const rho=26+68*Math.sqrt((i*37%89)/89), a=i*2.4+t*(i%5+1)*.025;
      const x=rho*cos(a), y=rho*sin(a);
      if(i%19===0)glint(x,y,2.5,gold);
      else circle(x,y,.4+.5*(i%3)/2,(i%3?brass:gold)+'ac');
    }
    // Each track carries exactly its own visible cards. Use one moving
    // beacon per task, with the original fixed ports as the click targets.
    let tracked=null;
    const rings=[
      [93, .55+.17*sin(t*.46), -.62+.42*sin(t*.22), .45*t+.43],
      [85, .49+.14*sin(t*.51), 1.08+.42*cos(t*.34), -.70*t+4.0],
      [74, .62+.14*cos(t*.37), .42-t*.16, .56*t+2.3],
      [60, .58+.12*cos(t*.63), -.97+t*.23, -.83*t+5.9]
    ];
    // Sort short arc segments, their ticks and the task lights together.
    // The star sits between the two depth passes.
    const fragments=[];
    beacons=[];
    rings.forEach(([a,tilt,roll,azimuth],i)=>{
      const members=groups[i]||[], hue=members[0]?.ink||brass;
      const at=(angle,rad=a)=>projectOrbit(rad,tilt,roll,angle);
      const n=96;
      let prev=at(0);
      for(let j=1;j<=n;j++){
        const angle=tau*j/n, end=at(angle);
        const z=(prev.z+end.z)/2;
        fragments.push({start:prev,end,z,track:i,hue,angle,
          tick:i<2 && j%2===0 ? at(angle,a-(j%12===0?5:2)):null});
        prev=end;
      }
      const dir=i%2?-1:1;
      members.forEach((point,index)=>{
        const phi=azimuth+tau*index/members.length;
        const pos=at(phi);
        const chosen=point===focus;
        const radius=(chosen?5.5:members.length>8?2.85:3.75)*pos.scale;
        fragments.push({...pos,point,radius,chosen,hue,at,phi,dir});
        if(chosen)tracked={...pos,ink:hue};
      });
    });
    fragments.sort((a,b)=>a.z-b.z);
    function hemisphere(front) {
      pen.save();pen.lineCap='round';
      for(const f of fragments){
        if((f.z>=0)!==front)continue;
        if(f.start){
          const {start,end,tick,angle,track,hue}=f;
          const shine=cos(angle*3+t*.4+track);
          pen.globalAlpha=(front ? .79:.51)+f.z*.002+.1*shine;
          line(start.x,start.y,end.x,end.y,shine>.87?pale:shine>.22?gold:hue,
               (track===0?1.35:track===1?1.12:.9)*end.scale);
          if(tick)line(end.x,end.y,tick.x,tick.y,brass,.8);
          continue;
        }
        const {point,x,y,z,chosen,hue,radius,at,phi,dir}=f;
        const obscured=z<0 && Math.hypot(x,y)<16 && !chosen;
        if(obscured)continue;
        for(let j=12;j>0;j--){
          const tail=at(phi-dir*j*.024);
          pen.globalAlpha=(1-j/13)*(chosen ? .92:.52);
          circle(tail.x,tail.y,radius*.46,hue);
        }
        pen.globalAlpha=front?1:.75;
        orb(x,y,radius,hue);
        beacons.push({x:centerX+x*unit,y:centerY+y*unit,point,z,radius:radius*unit});
      }
      pen.restore();
    }
    hemisphere(false);
    // The star eclipses the rear arcs. A real selection or update briefly
    // expands its corona without changing the speed or position of the dial.
    pen.save();
    pen.scale(1+pulse*.15,1+pulse*.15);
    glow(0,0,62,dark?['#fff4c4','#ffaf23c9','#ff8d123d','#ff8b0800']:['#ffffff','#92b3ffb0','#477cff00']);
    for(let j=0;j<42;j++){
      const a=j*tau/42+t*.083;
      const length=19+5*sin(j*77+t*1.6)+4*cos(j*57+t);
      line(9*cos(a),9*sin(a),length*cos(a),length*sin(a),gold+'a0',.7);
    }
    arc(18,-t*.43,3.8-t*.43,pale,1.1);
    arc(18,4.2-t*.43,5.8-t*.43,gold,1.1);
    circle(0,0,13,dark?'#ffb223':'#3057ff',pale,1.3);
    glow(0,0,14,['#ffffff','#fffce2',dark?'#ffdb68':'#647cff']);
    pen.rotate(t*.12);
    glint(0,0,28,dark?'#ffffdd':'#ffffff');
    pen.restore();
    hemisphere(true);
    if(tracked){
      const {x,y,ink}=tracked, a=focus.angle;
      const ox=cos(a)*99, oy=sin(a)*99;
      pen.save();
      const cx=(x+ox)*.5-sin(a)*19, cy=(y+oy)*.5+cos(a)*19;
      pen.setLineDash([2,4]);pen.lineDashOffset=-t*22;
      pen.beginPath();pen.moveTo(ox,oy);pen.quadraticCurveTo(cx,cy,x,y);
      pen.strokeStyle=ink+'ad';pen.lineWidth=1.05;pen.stroke();pen.setLineDash([]);
      const u=(t*.79)%1, v=1-u;
      const sx=v*v*ox+2*v*u*cx+u*u*x, sy=v*v*oy+2*v*u*cy+u*u*y;
      glow(sx,sy,7,[ink+'aa',ink+'00']);glint(sx,sy,3.8,pale);
      glow(x,y,16,[ink+'72',ink+'00']);
      circle(x,y,8+sin(t*3),null,ink,1.1);
      glint(x,y,5.5,dark?'#fffbdc':'#ffffff');
      if(pulse>0){
        pen.globalAlpha=pulse;
        circle(x,y,9+25*(1-pulse),null,ink,1.2);
      }
      pen.restore();
    }
    pen.restore();
  }

  // A single geometry drives the wire, its travelling spark and the hit area.
  function cable(p) {
    const startX=p.port,startY=p.top;
    const dx=(p.x-startX)*.56;
    const wire=new Path2D();
    const desktop=!compact;
    const pieces=[];
    function curve(x1,y1,x2,y2,x3,y3,x4,y4) {
      wire.moveTo(x1,y1);
      wire.bezierCurveTo(x2,y2,x3,y3,x4,y4);
      pieces.push([x1,y1,x2,y2,x3,y3,x4,y4]);
    }
    if(desktop)curve(startX,startY,startX+dx,startY,p.x-dx,p.y,p.x,p.y);
    if(compact) {
      const x=centerX+cos(p.angle)*98*unit, y=centerY+sin(p.angle)*98*unit;
      curve(p.x,p.y,p.x,p.y,x,y,x,y);
    }
    p.wire=wire;p.pieces=pieces;
    return p;
  }
  function along(p,t) {
    const k=t*p.pieces.length;
    const index=Math.min(p.pieces.length-1,Math.floor(k));
    const [x0,y0,x1,y1,x2,y2,x3,y3]=p.pieces[index];
    const v=k-index,s=1-v;
    const a=s*s*s,b=3*s*s*v,c=3*s*v*v,d=v*v*v;
    return [x0*a+x1*b+x2*c+x3*d,y0*a+y1*b+y2*c+y3*d];
  }
  function trace(p,t) {
    if(t<0||t>1)return;
    const tint=theme.dark?'#ffc355':'#e57704';
    pen.save();
    for(let i=8;i>=0;i--){
      const k=t-i*.014;
      if(k<0)continue;
      pen.globalAlpha=1-i/9;
      const [x,y]=along(p,k);
      circle(x,y,2.4-i*.2,tint);
    }
    pen.globalAlpha=1;
    const [x,y]=along(p,t);
    glow(x,y,14,['#ffb62fb0','#ffbe3a00']);
    glint(x,y,6,theme.dark?'#fffbd9':'#bd5900');
    pen.restore();
  }
  function focusPoint(now){
    const changed=now-ignition<1400 && points.find(p=>p.node.dataset.task===changedTask);
    return hover || changed || points.find(p=>p.active);
  }
  function draw(){
    if(!w||!h)return;
    const now=performance.now();
    const current=focusPoint(now);
    pen.clearRect(0,0,w,h);
    for(const p of points) {
      const lit=current===p || p.active;
      const ink=lit?theme.accent:p.child||p.root?p.ink:theme.wire;
      pen.save();
      if(lit && theme.dark){pen.shadowColor='#f7a425';pen.shadowBlur=6;}
      pen.strokeStyle=ink;pen.lineWidth=lit?1.6:1;
      pen.stroke(p.wire);
      pen.restore();
      if(!compact)circle(p.port,p.top,lit?3.5:2.5,lit?ink:theme.pin);
      if(!paused && p===current) {
        const elapsed=(now-reaction)/690;
        trace(p,elapsed<1?elapsed:(phase*.68)%1.65);
      }
    }
    // The branch ring joins only the selected family, outside the orbit model.
    const root=points.find(p=>p.root);
    if(root && !compact){
      const arms=points.filter(p=>p.child);
      pen.save();pen.translate(centerX,centerY);
      for(const [i,p] of arms.entries()){
        const delta=Math.atan2(sin(p.angle-root.angle),cos(p.angle-root.angle));
        const radius=r+Math.min(16,8+i*3)*unit;
        pen.beginPath();
        pen.moveTo(r*cos(root.angle),r*sin(root.angle));
        pen.arc(0,0,radius,root.angle,p.angle,delta<0);
        pen.lineTo(r*cos(p.angle),r*sin(p.angle));
        pen.strokeStyle=p.ink;pen.lineWidth=1.3;pen.globalAlpha=.85;pen.stroke();
        const pos=root.angle+delta*((phase*.48+i*.16)%1);
        glint(radius*cos(pos),radius*sin(pos),4,p.ink);
      }
      pen.restore();
    }
    orrery(now);
    for(const p of points){
      const active=p===current || p.active;
      const ink=active?theme.accent:p.ink;
      if(active){
        circle(p.x,p.y,10+1.6*cos(phase*3),ink+'2b');
        circle(p.x,p.y,7,null,ink,1);
      }
      circle(p.x,p.y,active?4.7:3.85,ink,theme.panel,1.6);
      if(p.node.hasAttribute('data-visit-new')){
        const rim=active?11:9;
        pen.save();
        pen.strokeStyle=theme.accent;pen.lineCap='round';pen.lineWidth=1.6;
        pen.beginPath();pen.arc(p.x,p.y,rim,-.38,tau-1.18);pen.stroke();
        circle(p.x+rim*.707,p.y-rim*.707,2.4,theme.accent,theme.panel,1);
        pen.restore();
      }
    }
  }
  function loop(now) {
    raf=0;
    if(!visible||paused||document.hidden||!panel.isConnected)return;
    if(now-last>31 && !drag && tip.hidden){
      phase+=Math.min(90,now-last)/1000;
      last=now;
      draw();
    }
    start();
  }
  function start() {
    if(!raf && !paused && !document.hidden && visible)raf=requestAnimationFrame(loop);
  }
  function setPaused(value){
    paused=value;
    panel.classList.toggle('motion-still',paused);
    toggle.textContent=paused?'Animate':'Pause motion';
    toggle.setAttribute('aria-pressed',String(paused));
    if(paused) {
      ignition=reaction=-Infinity;
      draw();
    } else start();
  }
  function hit(e){
    const x=e.offsetX,y=e.offsetY;
    const pin=points.reduce((best,p)=>{
      const distance=Math.hypot(p.x-x,p.y-y);
      return distance<best.distance?{point:p,distance}:best;
    },{distance:17}).point;
    const distance=Math.hypot(x-centerX,y-centerY);
    if(pin && distance>r*.89)return pin;
    let nearest, best=Infinity;
    for(const light of beacons){
      const d=Math.hypot(light.x-x,light.y-y);
      const score=d-Math.min(2,light.z*.018);
      if(d<Math.max(9,light.radius+5) && score<best){nearest=light.point;best=score;}
    }
    if(nearest)return nearest;
    if(pin)return pin;
    // The face of the dial covers the terminal section of each cable.
    const dx=(x-centerX)/unit,dy=(y-centerY)/unit;
    if(Math.hypot(dx,dy)<112)return;
    pen.save();
    pen.lineWidth=14;
    const dpr=pen.getTransform().a;
    const wire=points.find(p=>pen.isPointInStroke(p.wire,x*dpr,y*dpr));
    pen.restore();
    return wire;
  }
  function focusPin(p){
    if(hover===p)return;
    hover?.node.classList.remove('hovered');
    hover=p;
    p?.node.classList.add('hovered');
    canvas.style.cursor=p?'pointer':'';
    if(p&&!paused)reaction=performance.now();
    draw();
  }
  function spotlight(p){
    const show=p && !drag;
    tip.hidden=!show;
    if(!show)return;
    const label='#'+p.node.dataset.task+' · '+p.node.title;
    if(tip.textContent!==label)tip.textContent=label;
  }
  function setView(yaw,pitch){
    spotlight(null);
    turn.yaw=yaw;
    turn.pitch=Math.max(-pi/2,Math.min(pi/2,pitch));
    const rotated=Boolean(turn.yaw||turn.pitch);
    reset.hidden=!rotated;
    hint.hidden=rotated;
    draw();
  }
  function endDrag(){
    drag=null;
    canvas.classList.remove('dragging');
    canvas.style.cursor='';
    start();
  }
  canvas.addEventListener('pointerdown',e=>{
    if(!e.isPrimary || e.button!==0)return;
    const p=hit(e);
    const inside=Math.hypot(e.offsetX-centerX,e.offsetY-centerY)<r*.91;
    if(!p && !inside)return;
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,yaw:turn.yaw,pitch:turn.pitch,p,moved:false,inside};
    canvas.setPointerCapture(e.pointerId);
    tip.hidden=true;
    if(inside)canvas.classList.add('dragging');
  });
  canvas.addEventListener('pointerup',e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const {p,moved}=drag;
    endDrag();
    if(moved)return;
    if(p && p.node.isConnected)p.node.click();
    else if(!paused)reaction=performance.now();
  });
  canvas.addEventListener('lostpointercapture',()=>{if(drag)endDrag();});
  canvas.addEventListener('pointercancel',endDrag);
  panel.addEventListener('pointermove',e=>{
    if(!w)return;
    if(drag){
      if(e.pointerId!==drag.id)return;
      const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
      if(Math.hypot(dx,dy)>4)drag.moved=true;
      if(drag.moved && drag.inside){
        focusPin(undefined);
        setView(drag.yaw+dx*1.6/r,drag.pitch-dy*1.6/r);
      }
      return;
    }
    if(e.pointerType==='touch')return;
    if(e.target===canvas){
      const p=hit(e);
      focusPin(p);
      const inside=Math.hypot(e.offsetX-centerX,e.offsetY-centerY)<r;
      canvas.style.cursor=p?'pointer':inside?'grab':'';
      spotlight(inside?p:null);
    }else{
      spotlight(null);
      focusPin(points.find(p=>p.node.contains(e.target)));
    }
  });
  panel.addEventListener('pointerleave',()=>{spotlight(null);if(!drag)focusPin(undefined);});
  panel.addEventListener('focusin',e=>focusPin(points.find(p=>p.node===e.target)));
  panel.addEventListener('focusout',()=>focusPin(undefined));
  canvas.addEventListener('keydown',e=>{
    const angle=.17;
    if(e.key==='Home')setView(0,0);
    else if(e.key==='ArrowLeft')setView(turn.yaw-angle,turn.pitch);
    else if(e.key==='ArrowRight')setView(turn.yaw+angle,turn.pitch);
    else if(e.key==='ArrowUp')setView(turn.yaw,turn.pitch+angle);
    else if(e.key==='ArrowDown')setView(turn.yaw,turn.pitch-angle);
    else if(e.key===' ')setPaused(!paused);
    else return;
    e.preventDefault();
  });
  reset.addEventListener('click',()=>setView(0,0));
  toggle.addEventListener('click',()=>setPaused(!paused));
  motion.addEventListener('change',()=>setPaused(motion.matches));
  new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;start();}).observe(panel);
  const resize=new ResizeObserver(measure);resize.observe(panel);resize.observe(canvas);
  document.addEventListener('visibilitychange',start);
  setPaused(paused);
  window.addEventListener('spark:theme',measure);
  return pulse=>{
    if(pulse && !paused && visible && !document.hidden) {
      ignition=performance.now();
      changedTask=panel.querySelector('.ws-node.changed')?.dataset.task;
    }
    measure();
  };
}

export function positionNodes(host,pulse=false) {
  if(!controllers.has(host))controllers.set(host,mount(host));
  controllers.get(host)(pulse);
}
