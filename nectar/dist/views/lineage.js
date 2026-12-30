// Only recorded relationships are drawn. A mention in a comment is not reuse.
export function graph(data,solutions){
  const ids=new Set(data.tasks.filter(t=>!t.archived&&t.state!=='group').map(t=>t.id));
  const results=new Map(solutions.map(f=>[f.id,f.task]));
  const edges=[],seen=new Set();
  function add(from,to,kind,result,link){
    const key=[from,to,kind].join('/');
    if(!ids.has(from)||!ids.has(to)||from===to||seen.has(key))return;
    seen.add(key);edges.push({from,to,kind,result,link});
  }
  for(const t of data.tasks){
    if(t.branch)add(t.branch,t.id,'branch');
    if(t.source)add(t.source.task,t.id,'follow-up',t.source.finding);
    if(t.parent!==data.goal)add(t.parent,t.id,'part');
    if(t.reuse)add(results.get(t.reuse),t.id,'solution',t.reuse);
    for(const line of t.criteria.split(/\r?\n/)){
      const match=/^Based on task #(\d+) · result #(\d+)$/.exec(line);
      if(match&&results.get(+match[2])===+match[1])add(+match[1],t.id,'solution',+match[2]);
    }
  }
  for(const item of data.connections||[])add(results.get(item.result_id),item.task_id,'solution',item.result_id,item);
  return edges;
}

export function kinship(solution,edges,solutions){
  // Count each author or reviewer once across the accepted lineage.
  const accepted=new Map(solutions.map(f=>[f.task,f]));
  const members=new Map(),seen=new Set(),pending=[solution.task];
  while(pending.length){
    const task=pending.pop(), f=accepted.get(task);
    if(!f||seen.has(task))continue;
    seen.add(task);
    for(const [member,role] of [[f.author,f.outsideCredit?'Imported':'Made'],[f.reviewer,'Reviewed']]){
      if(!member)continue;
      if(!members.has(member))members.set(member,[]);
      members.get(member).push(role+' #'+task);
    }
    for(const edge of edges){
      if(edge.kind!=='solution'&&edge.kind!=='follow-up')continue;
      if(edge.from===task)pending.push(edge.to);
      if(edge.to===task)pending.push(edge.from);
    }
  }
  return {members,work:seen.size};
}

// A mirrored creature. A new collaborator changes the crest and adds a pair
// of feather plates. Reused, accepted work adds facets to the wings.
export function chimera(id,crew){
  const count=crew.members.size;
  let seed=id*43;
  for(const name of [...crew.members.keys()].sort())
    for(const letter of name)seed=(seed*31+letter.codePointAt(0))%65521;
  const hue=seed%360,second=(hue+45+seed%96)%360;
  const ink='hsl('+hue+',90%,71%)',glint='hsl('+second+',93%,69%)';
  const n=seed%14;
  let half='<path d="M88 60 74 47 53 '+(8+n)+' 79 25 90 40" fill="'+glint+'" fill-opacity=".72"/>';
  for(let i=0;i<Math.min(7,count);i++){
    const x=9+i*7,y=10+n+i*10;
    half+='<path d="M78 56 L'+x+' '+y+' L'+(x+10)+' '+(y+19)+' 69 70Z" fill="'+(i%2?glint:ink)+'" fill-opacity="'+(.22+i*.07)+'" stroke="'+(i%2?glint:ink)+'"/>'+
      '<path d="M72 59 L'+x+' '+y+'" stroke="'+ink+'"/>';
  }
  for(let i=0;i<Math.min(6,crew.work);i++){
    half+='<path d="M'+(28+i*6)+' '+(70+i*2)+' l3 5 -3 5 -3 -5Z" fill="'+glint+'"/>';
  }
  half+='<path d="M90 42 73 39 61 48 69 69 81 79 90 93" fill="#121522" stroke="'+ink+'"/>'+
    '<path d="M89 47 73 39 77 57 90 69 83 52Z" fill="'+ink+'" opacity=".65"/>'+
    '<path d="M63 51 84 60 80 67 72 64Z" fill="#fcfffa"/><path d="M76 58 79 64" stroke="#181325" stroke-width="2"/>'+
    '<path d="M87 73 61 66 44 87 73 76Z" fill="'+glint+'" fill-opacity=".65"/>';
  return '<svg class="chimera" aria-hidden="true" viewBox="0 0 180 104"><circle cx="90" cy="51" r="44" stroke="'+ink+'" opacity=".24" fill="none" stroke-dasharray="2 4"/>'+
    '<g stroke-width=".8">'+half+'<g transform="translate(180,0) scale(-1,1)">'+half+'</g></g>'+
    '<path fill="'+glint+'" d="M90 '+(24-Math.min(count,8)*2)+' 96 40 90 53 84 40Z"/><path fill="'+ink+'" d="M85 70H95L90 76Z"/></svg>';
}
