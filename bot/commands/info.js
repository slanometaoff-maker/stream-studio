// Справка и профиль зрителя
module.exports={
  help({say,c,db,allowed}){
    return say([['points'],['bonus'],['rewards'],['buy',' название'],['order',' название или ссылка'],['song'],['queue'],['skip'],['bet',' баллы игра'],['predict',' номер баллы']].concat(db.tasks?.some(t=>t.on)?[['tasks'],['profile']]:[]).filter(([k])=>!db.off[k]).map(([k,x])=>c(k)+(x||'')).concat([c('streak'),c('role'),c('ach')],db.fun.on&&allowed('games')?['!игры']:[],db.own.map(o=>o.name)).join(', '));
  },
  streak({name,u,say}){
    return say(`@${name}, твоя серия: ${(u.streak||0)+(u.adj||0)}`);
  },
  role({name,u,say}){
    return say(`@${name}, твои роли: ${(u.roles||[]).filter(r=>!r.until||r.until>Date.now()).map(r=>r.name).join(', ')||'пока нет'}`);
  },
  ach({name,u,say}){
    return say(`@${name}, твои ачивки: ${(u.ach||[]).join(', ')||'пока нет'}`);
  },
};
