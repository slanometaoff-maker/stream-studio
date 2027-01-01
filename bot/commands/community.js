// Команды сообщества
module.exports={
  profile({name,com,say}){const p=com.profile(name);return say(`@${name}: уровень ${p.level} (опыт ${p.xp}), баллы ${p.points}, серия ${p.streak}, ачивок ${p.ach.length}, предметов ${p.inv.length}`);},
  level({name,com,say}){const p=com.profile(name);return say(`@${name}, уровень ${p.level}. До следующего: ${50*p.level**2-p.xp} опыта`);},
  tasks({name,com,say}){const t=com.profile(name).tasks;return say(t.length?`@${name}: ${t.map(x=>`${x.name} ${x.done?'✅':x.count+'/'+x.goal}`).join(' · ')}`.slice(0,450):`@${name}, заданий сейчас нет`);},
  inventory({name,com,say}){const i=com.profile(name).inv;return say(`@${name}, инвентарь: ${i.map(x=>x.name).join(', ')||'пусто'}`.slice(0,450));},
  season({com,say,db}){return say(`Сезон ${db.season.no}. Лидеры: ${com.top().slice(0,5).map(([n,x],i)=>`${i+1}) ${n} ${x}`).join(', ')||'пока никого'}`);}
};
