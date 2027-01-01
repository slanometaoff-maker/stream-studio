// Музыка
module.exports={
  vote({name,args,say,db,queue,jb}){if(!db.voteNext)return say(`@${name}, выбор следующего трека выключен`);const t=queue[Math.floor(+args[0])-1];if(!t)return say(`@${name}, пиши !голос и номер из !очередь`);jb.voteNext(name,t.id);return say(`@${name}, голос за «${t.title}» принят`);},
  voteskip({name,say,db,current,next,jb}){if(!db.voteSkip)return say(`@${name}, пропуск по голосам выключен`);if(!current)return;const r=jb.voteSkip(name,current.id);say(`Голоса за пропуск: ${r.have}/${r.need}`);if(r.done)next();},
  order({name,args,order}){
    return order(name,args.join(' '));
  },
  song({say,current}){
    return say(current?`Сейчас: ${current.title} (${current.by})`:'Музыка не играет');
  },
  queue({say,queue}){
    return say(queue.slice(0,5).map((t,i)=>`${i+1}. ${t.title}`).join(' | ')||'Очередь пуста');
  },
  skip({name,args,mod,queue,current,drop,next,ev,has}){
    if(args[0]){const t=queue[args[0]-1];if(t&&(mod||t.by===name)){ev(name,'skip',`Скип: ${t.title}`);drop(t.id);}return;}
      if(current&&(mod||has(name,'skip')||current.by===name)){ev(name,'skip',`Скип: ${current.title}`);next();}
      return;
  },
  volume({name,args,s,owner,say,has,save,sync}){
    if(!owner&&!has(name,'volume'))return;
      if(args[0]&&!isNaN(args[0])){s.volume=Math.max(0,Math.min(100,+args[0]));save();sync();}
      return say(`Громкость: ${s.volume}`);
  },
};
