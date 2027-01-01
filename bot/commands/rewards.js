// Награды
module.exports={
  rewards({name,args,say,db,find,buy}){
    if(args.length){const r=find(args.join(' '));return r?buy(name,r):say(`@${name}, такой награды нет`);}
      return say(db.rewards.map(r=>`${r.name} (${r.price})`).join(', ')||'Наград пока нет');
  },
  buy({name,args,say,c,find,buy}){
    {const r=find(args.join(' '));return r?buy(name,r):say(`@${name}, такой награды нет. Список: ${c('rewards')}`);}
  },
};
