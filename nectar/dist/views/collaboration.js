// Media bytes never enter the board snapshot, activity log, or saved text drafts.
const escapeText=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

// Only inspect files supplied by an actual paste in the workspace. Ordinary
// text pastes, clipboard URLs and HTML stay with the browser.
const mediaTypes={png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp',
                  mp4:'video/mp4',webm:'video/webm'};
export function pastedMedia(clipboard) {
  if(!clipboard)return null;
  let files=Array.from(clipboard.files || []);
  if(!files.length)files=Array.from(clipboard.items || [])
    .filter(item=>item.kind==='file').map(item=>item.getAsFile()).filter(Boolean);
  if(!files.length)return null;
  if(files.length>1)return {error:'Paste one image or video at a time.'};
  const file=files[0];
  if(Object.values(mediaTypes).includes(file.type))return {file};
  // Windows can supply a copied file with a filename but no media type.
  const ext=file.name.split('.').pop().toLowerCase();
  if((!file.type||file.type==='application/octet-stream')&&Object.hasOwn(mediaTypes,ext))
    return {file:new File([file],file.name,{type:mediaTypes[ext]})};
  return {error:'Paste a PNG, JPEG, WebP, MP4 or WebM, or choose a file.'};
}

export function imageField(form, required=false) {
  const block=document.createElement('div');
  block.className='shot-field';
  block.innerHTML='<label class="shot-pick"><span>'+(required?'Image or video':'＋ Image or video')+'</span>'+
    '<input type="file" name="image" accept="image/png,image/jpeg,image/webp,video/mp4,video/webm"'+(required?' required':'')+'></label>'+
    '<button type="button" class="quiet" hidden>Clear</button><canvas hidden></canvas><video hidden controls muted playsinline></video><small>Paste with '+(/Mac|iPhone|iPad/.test(navigator.platform)?'⌘V':'Ctrl+V')+' or choose a file. MP4 or WebM up to 5 MB.</small>'+
    '<small role="status" hidden>Shared with workspace members. Check for private details before posting.</small>';
  const input=block.querySelector('input'), clear=block.querySelector('button');
  const canvas=block.querySelector('canvas'), hint=block.querySelector('small[hidden]'), clip=block.querySelector('video');
  const label=block.querySelector('span'), initial=label.textContent;
  const submit=form.querySelector('button:not([type=button])');
  let generation=0, prepared, clipURL, removal;
  function resetVideo(){
    removal?.disconnect();
    removal=null;
    clip.onloadedmetadata=clip.onerror=null;
  }
  function release(){
    resetVideo();
    if(!clipURL)return;
    clip.removeAttribute('src');clip.load();URL.revokeObjectURL(clipURL);clipURL=null;
  }
  function reset(){
    generation++;
    prepared=null;
    release();clip.hidden=true;
    label.textContent=initial;
    hint.hidden=canvas.hidden=clear.hidden=true;
    hint.textContent='Shared with workspace members. Check for private details before posting.';
    input.setCustomValidity('');
    submit.disabled=false;
  }
  clear.onclick=()=>{input.value='';reset();};
  input.onchange=async()=>{
    reset();
    const file=input.files[0];
    if(!file)return;
    const token=generation;
    submit.disabled=true;
    clear.hidden=false;
    label.textContent='Preparing…';
    let bitmap;
    try{
      if(['video/mp4','video/webm'].includes(file.type)){
        if(file.size>5*1024*1024)throw Error('Choose a video up to 5 MB.');
        clipURL=URL.createObjectURL(file);
        clip.src=clipURL;
        removal=new MutationObserver(()=>{
          if(!form.isConnected){generation++;release();}
        });
        removal.observe(document.querySelector('#workspace'),{childList:true,subtree:true});
        await new Promise((ok,fail)=>{
          clip.onloadedmetadata=ok;
          clip.onerror=()=>fail(Error('This browser cannot play the video. Try WebM or MP4.'));
        });
        if(generation!==token)return;
        if(!clip.videoWidth)throw Error('Choose a file with a video track.');
        const bytes=await file.arrayBuffer();
        if(generation!==token)return;
        prepared=new Blob([bytes],{type:file.type});
        label.textContent='Replace video';
        hint.textContent='Your original clip, including audio and file metadata, will be shared with workspace members.';
        clip.hidden=hint.hidden=false;
        return;
      }
      if(!['image/png','image/jpeg','image/webp'].includes(file.type) || file.size>16*1024*1024)
        throw Error('Choose a PNG, JPEG or WebP up to 16 MB, or a WebM or MP4 up to 5 MB.');
      bitmap=await createImageBitmap(file);
      if(generation!==token)return;
      let scale=Math.min(1,2048/Math.max(bitmap.width,bitmap.height));
      for(let attempt=0;attempt<5;attempt++){
        canvas.width=Math.max(1,Math.round(bitmap.width*scale));
        canvas.height=Math.max(1,Math.round(bitmap.height*scale));
        canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);
        const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
        if(generation!==token)return;
        if(blob && blob.size<=5*1024*1024){prepared=blob;break;}
        scale*=.75;
      }
      if(!prepared)throw Error('Choose a smaller image.');
      label.textContent='Replace image';
      canvas.hidden=hint.hidden=false;
    } catch(error) {
      if(generation!==token)return;
      release();
      const message=error.name==='Error'?error.message:'This image or video could not be read.';
      label.textContent='Choose again';
      hint.hidden=false;hint.textContent=message;
      input.setCustomValidity(message);
    } finally {
      bitmap?.close();
      if(generation===token)submit.disabled=false;
    }
  };
  form.insertBefore(block,submit);
  form.imagePayload=()=>prepared;
  form.pasteMedia=file=>{
    // Use the same input so required fields, limits and pending-preview
    // guards apply equally to picked and pasted media.
    if(input.files.length)return false;
    const transfer=new DataTransfer();
    transfer.items.add(file);
    input.files=transfer.files;
    input.dispatchEvent(new Event('change',{bubbles:true}));
    block.scrollIntoView({block:'nearest'});
    return true;
  };
  form.clearMedia=()=>{input.value='';reset();};
}

export function previewImages(doc,host,open,onlyResult=null) {
  const photos=[...doc.querySelectorAll('[data-gallery] [data-photo]')].filter(a=>!onlyResult || a.dataset.proof===String(onlyResult));
  host.replaceChildren();
  if(!photos.length)return;
  host.className='shot-list';
  for(const a of photos) {
    const src=a.getAttribute('href');
    if(!/^\/tasks\/\d+\/images\/\d+\/$/.test(src))continue;
    const video=['video/mp4','video/webm'].includes(a.dataset.media);
    const label=(video?'▶ Video · ':'')+(a.dataset.proof?'Proof #'+a.dataset.proof:(video?'#':'Image #')+a.dataset.photo)+' · '+a.dataset.by;
    const b=document.createElement('button');b.type='button';b.className='outline';
    const img=document.createElement(video?'video':'img');
    if(video){img.playsInline=true;img.muted=true;img.preload='metadata';}
    else {img.alt=label;img.loading='lazy';}
    img.src=src;
    b.append(img,document.createTextNode(label));
    b.onclick=()=>{
      const content=open(label), picture=img.cloneNode();
      picture.className='shot-full';
      if(video){picture.controls=true;picture.playsInline=true;picture.preload='metadata';picture.setAttribute('aria-label',label);}
      const link=document.createElement('a');link.href=src;link.target='_blank';link.rel='noopener noreferrer';
      link.textContent='Open at full size';
      content.append(picture,link);
    };
    host.append(b);
  }
}

// Opening a card or closing the dialog does not advance this member’s position.
export function catchUpCards(data) {
  const byId=new Map(data.tasks.map(t=>[t.id,t]));
  const grouped=new Map();
  for(const event of [...data.history].reverse().concat([...(data.past||[])].reverse())){
    if(event.id<=data.through)break;
    const task=byId.get(event.task);
    if(!task || task.state==='group' || event.actor===data.member)continue;
    if(!grouped.has(task.id))grouped.set(task.id,{task,events:[]});
    grouped.get(task.id).events.push(event);
  }
  return [...grouped.values()];
}

export function catchUpPanel(host, data, person, actionText, timestamp, jump, mark) {
  const cards=catchUpCards(data), h=escapeText;
  const limit=Math.max(0,...cards.map(c=>c.events[0].id));
  if(!cards.length){host.textContent='You’re up to date.';return;}
  let index=0;
  function render(){
    const {task,events}=cards[index];
    host.innerHTML='<div class="catch-counter"><span>Card '+(index+1)+' of '+cards.length+'</span>'+
      '<span>'+events.length+' change'+(events.length===1?'':'s')+' · #'+task.id+'</span></div>'+
      '<h3>'+h(task.title)+'</h3><div class="catch-events">'+events.map(e=>
        '<button class="outline" data-jump="'+e.id+'"><small>'+h(timestamp(e.at))+'</small><span><b>'+h(person(e.actor))+'</b> '+h(actionText(e.action))+'</span></button>').join('')+
      '</div><div class="catch-controls"><button class="outline" data-prev '+(!index?'disabled':'')+'>← Previous</button>'+
      '<button class="outline" data-next '+(index===cards.length-1?'disabled':'')+'>Next →</button>'+
      '<button data-mark>Mark all caught up</button></div>'+
      '<small>Only your place changes. New activity stays unread.</small>';
    for(const button of host.querySelectorAll('[data-jump]'))button.onclick=()=>jump(task.id,Number(button.dataset.jump));
    host.querySelector('[data-prev]').onclick=()=>{index--;render();};
    host.querySelector('[data-next]').onclick=()=>{index++;render();};
    host.querySelector('[data-mark]').onclick=async e=>{
      e.currentTarget.disabled=true;
      try{await mark(limit);}catch{
        const hint=host.querySelector('.catch-controls + small');
        if(hint){hint.textContent='Couldn’t save your place. Try again.';host.querySelector('[data-mark]').disabled=false;}
      }
    };
  }
  render();
}
