// Баллы
module.exports={
  points({name,u,say}){
    return say(`@${name}, у тебя ${u.points} баллов`);
  },
  bonus({name,u,s,say,ev,log,save}){
    {
      const wait=u.bonusAt+s.bonusMinutes*60000-Date.now();
      if(wait>0)return say(`@${name}, бонус будет через ${Math.ceil(wait/60000)} мин.`);
      u.points+=s.bonus;u.bonusAt=Date.now();log(`${name} забрал бонус +${s.bonus}`);ev(name,null,`Бонус +${s.bonus}`);save();return say(`@${name}, +${s.bonus}! Всего: ${u.points}`);}
  },
  give({args,owner,say,save,give,user}){
    {
      const n=+args[1],to=(args[0]||'').replace('@','').toLowerCase();
      if(!owner||!to||!Number.isInteger(n))return;
      give(to,n);save();return say(`У ${to} теперь ${user(to).points} баллов`);}
  },
};
