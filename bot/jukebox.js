// Голосования, плейлисты и история музыки
module.exports=({db})=>{
  const skips=new Set(),picks=new Map();let skipFor=0;
  const lists=()=>db.playlists||=[];
  const find=name=>lists().find(l=>l.name===name);
  function ensure(name){const n=String(name||'').trim().slice(0,40);if(!n)throw new Error('Дай плейлисту название');let l=find(n);if(!l){l={name:n,tracks:[]};lists().push(l);}return l;}
  return {
    find,
    voteSkip(user,trackId){if(skipFor!==trackId){skips.clear();skipFor=trackId;}skips.add(user);return {have:skips.size,need:db.voteSkip,done:skips.size>=db.voteSkip};},
    voteNext(user,trackId){picks.set(user,trackId);},
    beforeNext(queue){
      skips.clear();
      if(db.voteNext&&picks.size){
        const votes=t=>[...picks.values()].filter(id=>id===t.id).length;
        const best=queue.reduce((a,t)=>votes(t)>(a?votes(a):0)?t:a,null);
        if(best){queue.splice(queue.indexOf(best),1);queue.unshift(best);}
      }
      picks.clear();
    },
    add(name,track){const l=ensure(name);if(!l.tracks.some(t=>t.video===track.video))l.tracks.push({video:track.video,title:track.title});},
    save(name,tracks){if(!tracks.length)throw new Error('Очередь пуста, сохранять нечего');for(const t of tracks)this.add(name,t);},
    remove(name){db.playlists=lists().filter(l=>l.name!==name);},
    history:()=>(db.orders||[]).filter(o=>o?.ended).sort((a,b)=>b.ended-a.ended).slice(0,50).map(o=>({title:o.title,by:o.by,status:o.status,ended:o.ended,video:o.video}))
  };
};
