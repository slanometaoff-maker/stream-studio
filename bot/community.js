// Сообщество: задания, уровни, сезоны, инвентарь. Баланс, ачивки и история остаются прежними.
const TYPES={messages:'Написать сообщения в чате',commands:'Использовать команды',games:'Сыграть в игры',rew:'Купить награды',song:'Заказать треки',watch:'Смотреть стрим, минут'};
const PERIODS={day:'каждый день',week:'каждую неделю',season:'один раз за сезон',once:'один раз навсегда'};
const TEMPLATES=[{name:'Болтун',desc:'Напиши 10 сообщений за день',type:'messages',goal:10,period:'day',points:100,xp:20},
 {name:'Свой человек',desc:'Посмотри 3 часа стрима за неделю',type:'watch',goal:180,period:'week',points:500,xp:100},
 {name:'Игрок',desc:'Сыграй 5 игр за день',type:'games',goal:5,period:'day',points:150,xp:30},
 {name:'Меломан',desc:'Закажи 3 трека за неделю',type:'song',goal:3,period:'week',points:100,xp:40,item:'Значок меломана'},
 {name:'Легенда сезона',desc:'500 сообщений за сезон',type:'messages',goal:500,period:'season',points:2000,xp:500,item:'Рамка легенды'}];
const level=xp=>Math.floor(Math.sqrt((xp||0)/50))+1;
const day=t=>new Date(t).toLocaleDateString('sv');
module.exports=({db,now=()=>Date.now(),atomic=f=>f(),done=()=>{}})=>{
  db.tasks||=[];db.season||={no:1,start:now()};db.seasons||=[];
  const last=new Map(); // защита от накрутки: сообщения, команды и игры считаются не чаще раза в 10 секунд
  const period=t=>{if(t.period==='day')return day(now());if(t.period==='week'){const d=new Date(now());d.setDate(d.getDate()-(d.getDay()+6)%7);return 'w'+day(d);}return t.period==='season'?'s'+db.season.no:'once';};
  const active=t=>t.on&&(!t.until||day(now())<=t.until)&&(!t.limit||(t.winners||0)<t.limit);
  const progress=(u,t)=>{const p=u.prog?.[t.id];return p&&p.period===period(t)?p:{period:period(t),count:0,done:false};};
  const give=(u,item,from)=>{if(item)(u.inv||=[]).push({name:item,time:now(),from});};
  function event(name,type,amount,user){
    if(!TYPES[type])return;
    if(['messages','commands','games'].includes(type)){const k=name+type;if(now()-(last.get(k)||0)<10000)return;last.set(k,now());}
    const u=user(name);
    atomic(()=>{
      (u.stat||={})[type]=(u.stat[type]||0)+amount;
      if(type==='messages'){u.xp=(u.xp||0)+1;u.sxp=(u.sxp||0)+1;}
      for(const t of db.tasks){
        if(t.type!==type||!active(t))continue;
        const p=progress(u,t);if(p.done)continue;
        p.count=Math.min(t.goal,p.count+amount);(u.prog||={})[t.id]=p;
        if(p.count<t.goal)continue;
        p.done=true;t.winners=(t.winners||0)+1;u.points+=t.points;u.xp=(u.xp||0)+t.xp;u.sxp=(u.sxp||0)+t.xp;u.stat.tasks=(u.stat.tasks||0)+1;
        give(u,t.item,t.name);if(t.ach&&!(u.ach||=[]).includes(t.ach))u.ach.push(t.ach);
        done(name,t);
      }
    });
  }
  const int=(v,min,max)=>Math.max(min,Math.min(max,Math.floor(Number(v))||0)),text=(v,n)=>String(v||'').trim().slice(0,n);
  function saveTask(x){
    const name=text(x.name,40);if(!name)throw new Error('Дай заданию название');
    if(!TYPES[x.type]||!PERIODS[x.period])throw new Error('Выбери условие и срок');
    const old=db.tasks.find(t=>t.id===x.id),t={id:old?.id||Math.max(0,...db.tasks.map(t=>t.id))+1,winners:old?.winners||0,name,desc:text(x.desc,160),type:x.type,period:x.period,
      goal:int(x.goal,1,100000),points:int(x.points,0,1000000),xp:int(x.xp,0,100000),item:text(x.item,40),ach:text(x.ach,40),until:/^\d{4}-\d\d-\d\d$/.test(x.until)?x.until:'',limit:int(x.limit,0,100000),on:x.on!==false};
    old?Object.assign(old,t):db.tasks.push(t);return t;
  }
  const top=()=>Object.entries(db.users).filter(([,u])=>u.sxp).sort((a,b)=>b[1].sxp-a[1].sxp).slice(0,10).map(([n,u])=>[n,u.sxp]);
  function newSeason(){
    atomic(()=>{db.seasons.push({...db.season,end:now(),top:top()});db.season={no:db.season.no+1,start:now()};for(const u of Object.values(db.users))delete u.sxp;});
  }
  const profile=name=>{const u=db.users[name];return u&&{name,points:u.points,level:level(u.xp),xp:u.xp||0,sxp:u.sxp||0,streak:(u.streak||0)+(u.adj||0),ach:u.ach||[],inv:u.inv||[],stat:u.stat||{},
    tasks:db.tasks.filter(active).map(t=>({name:t.name,goal:t.goal,...progress(u,t)}))};};
  return {TYPES,PERIODS,TEMPLATES,level,event,saveTask,newSeason,top,profile,active,progress,give};
};
