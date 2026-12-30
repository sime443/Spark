(() => {
  // Task pages are also the source of the server-validated action forms.
  // Leave them available when a submitted form needs correcting.
  const item=location.pathname.match(/^\/tasks\/(\d+)\/(?:act\/)?$/);
  if(item && !document.querySelector('main > .error')){
    location.replace('/?focus='+item[1]);
    return;
  }
  if(location.pathname==='/goals/')location.replace('/');

  for(const field of document.querySelectorAll('.auth-form input[type=password]')){
    field.spellcheck=false;
    field.autocapitalize='off';
    const wrap=document.createElement('div'), toggle=document.createElement('button');
    wrap.className='auth-secret';
    toggle.type='button';
    toggle.className='quiet';
    toggle.textContent='Show';
    toggle.setAttribute('aria-controls',field.id);
    const label=field.labels?.[0]?.textContent.trim().toLowerCase() || 'password';
    toggle.setAttribute('aria-label','Show '+label);
    toggle.addEventListener('click',()=>{
      const reveal=field.type==='password';
      field.type=reveal?'text':'password';
      toggle.textContent=reveal?'Hide':'Show';
      toggle.setAttribute('aria-label',toggle.textContent+' '+label);
    });
    field.before(wrap);
    wrap.append(field,toggle);
  }
  const name=document.querySelector('.auth-form input[name=username]');
  if(name){name.autocapitalize='off';name.spellcheck=false;}
  const firstError=document.querySelector('.account-field [aria-invalid=true]');
  const firstField=document.querySelector('.auth-form [name=workspace],.auth-form [name=code]');
  if(firstError)firstError.focus();
  else if(firstField && !matchMedia('(pointer:coarse)').matches){
    name?.removeAttribute('autofocus');
    firstField.focus({preventScroll:true});
  }

  const issued=document.querySelector('.team-home #issued-code');
  if(issued){
    const copy=document.createElement('button');
    copy.type='button';
    copy.className='outline';
    copy.textContent='Copy code';
    copy.setAttribute('aria-live','polite');
    issued.closest('label').after(copy);
    issued.focus();
    issued.select();
    copy.addEventListener('click',async()=>{
      try{
        await navigator.clipboard.writeText(issued.value);
        copy.textContent='Copied';
      }catch{
        issued.focus();
        issued.select();
        copy.textContent='Selected · copy manually';
      }
    });
  }

  // A decorative first view, drawn once per size. It uses no workspace records.
  function sky(canvas) {
    const ctx=canvas.getContext('2d');
    if(!ctx)return;
    const rect=canvas.getBoundingClientRect();
    const dpr=Math.min(window.devicePixelRatio || 1,2);
    const width=Math.round(rect.width*dpr), height=Math.round(rect.height*dpr);
    if(!width || !height || (canvas.width===width && canvas.height===height && canvas.dataset.drawn))return;
    canvas.width=width;
    canvas.height=height;
    canvas.dataset.drawn='true';
    ctx.scale(dpr,dpr);
    let seed=814;
    const random=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
    const tau=Math.PI*2;
    const dot=(x,y,r,colour,a)=>{
      ctx.fillStyle=colour;
      ctx.globalAlpha=a;
      ctx.beginPath();
      ctx.arc(x,y,r,0,tau);
      ctx.fill();
    };
    const glow=(x,y,r,colour,strength)=>{
      const light=ctx.createRadialGradient(x,y,0,x,y,r);
      light.addColorStop(0,colour);
      light.addColorStop(1,'transparent');
      ctx.fillStyle=light;
      ctx.globalAlpha=strength;
      ctx.fillRect(x-r,y-r,2*r,2*r);
    };
    ctx.globalCompositeOperation='lighter';
    for(let i=0;i<Math.min(1900,rect.width*rect.height/200);i++)
      dot(random()*rect.width,random()*rect.height,.8*random()+.15,'#afcafa',random()**3*.72+.1);

    const small=rect.height<190;
    const r=Math.min(rect.width*(small ? .39 : .65),rect.height*(small ? 1.05 : .56));
    ctx.translate(rect.width*(small ? .7 : .51),rect.height*(small ? .48 : .45));
    ctx.rotate(-.43);
    ctx.scale(1,.54);
    glow(0,0,r*.98,'#3f5299',.23);
    for(let i=0;i<(small ? 2400 : 12500);i++){
      const radius=random()**1.3;
      const arm=i%3*tau/3+Math.log(radius+.13)*2.65;
      const fluff=random()+random()+random()-1.5;
      const angle=arm+fluff*(i%4===0?2.2:.49);
      const x=Math.cos(angle)*radius*r, y=Math.sin(angle)*radius*r;
      const colour=radius<.29 ? '#ffae55' : i%2 ? '#7cb0ff' : '#cda3ff';
      const size=random()**5+.36;
      if(i%7===1)glow(x,y,size*6,colour,.1);
      dot(x,y,size,colour,Math.min(1,(1-radius**2)*random()*.88));
    }
    const rings=[.3,.58,.87,1.12];
    for(const [i,orbit] of rings.entries()){
      ctx.strokeStyle='#c3d2ff';
      ctx.lineWidth=.85;
      ctx.globalAlpha=.31;
      ctx.beginPath();
      ctx.arc(0,0,r*orbit,0,tau);
      ctx.stroke();
      const angle=[2.6,.96,3.8,5.84][i];
      const x=r*orbit*Math.cos(angle), y=r*orbit*Math.sin(angle);
      ctx.save();
      ctx.translate(x,y);
      ctx.scale(1,1/.54);
      glow(0,0,17,'#649cff',.55);
      dot(0,0,1.8+i*.23,'#d7eaff',1);
      ctx.restore();
    }
    glow(0,0,.24*r,'#ee9446',.72);
    glow(0,0,.1*r,'#ffc460',.89);
    ctx.scale(1,1/.54);
    ctx.rotate(.43);
    const core=Math.max(7,r*.06);
    ctx.globalAlpha=1;
    ctx.fillStyle='#ffebae';
    ctx.beginPath();
    ctx.moveTo(0,-core);
    for(let i=0;i<4;i++){
      ctx.quadraticCurveTo(0,0,core,0);
      ctx.rotate(Math.PI/2);
    }
    ctx.fill();
  }
  const resize='ResizeObserver' in window?
    new ResizeObserver(items=>items.forEach(item=>sky(item.target))):null;
  const mount=canvas=>{
    resize?.observe(canvas);
    sky(canvas);
  };
  document.querySelectorAll('canvas[data-sky]').forEach(mount);
  document.addEventListener('spark:sky',e=>{
    if(e.target.matches('canvas[data-sky]'))mount(e.target);
  });
})();
