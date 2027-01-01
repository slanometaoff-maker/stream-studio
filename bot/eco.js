// Наборы настроек, перенос и дополнения. Это только данные: код из файлов никогда не выполняется.
const NUM={per:'Баллов за просмотр',minutes:'Раз во сколько минут',bonus:'Размер бонуса',bonusMinutes:'Бонус раз в минут',songPrice:'Цена заказа трека',volume:'Громкость музыки'};
const FEATURES={clips:'Нарезки',points:'Баллы',raffle:'Розыгрыш',auction:'Аукцион',predict:'Прогнозы',games:'Игры',music:'Музыка',obs:'OBS',streakmsg:'Сообщения о сериях',taskmsg:'Сообщения о заданиях'};
const LISTS={rewards:'Награда',own:'Своя команда',tasks:'Задание',playlists:'Плейлист'};
const task=(name,type,goal,period,points,xp)=>({name,type,goal,period,points,xp,on:true});
const PRESETS={
  newbie:{title:'Для новичков',pack:{features:{auction:false,predict:false,games:false},settings:{per:10,minutes:5,songPrice:100},rewards:[{name:'Привет на стриме',price:300,text:'передаёт привет'}]}},
  games:{title:'Игровые стримы',pack:{features:{games:true,predict:true,auction:true},rewards:[{name:'Выбрать игру',price:2000,text:'выбирает следующую игру'}],tasks:[task('Игрок','games',5,'day',150,30)]}},
  music:{title:'Музыкальные стримы',pack:{features:{music:true},settings:{songPrice:50,volume:40},voteSkip:5,voteNext:true,tasks:[task('Меломан','song',3,'week',100,40)]}},
  chat:{title:'Общение с чатом',pack:{features:{raffle:true,taskmsg:true},tasks:[task('Болтун','messages',10,'day',100,20),task('Свой человек','watch',180,'week',500,100)],rewards:[{name:'Вопрос стримеру',price:500,text:'задаёт вопрос'}]}}
};
const plain=o=>Object.fromEntries(Object.entries(o||{}).filter(([k,v])=>!['__proto__','constructor','prototype'].includes(k)&&['string','number','boolean'].includes(typeof v)));
function exportPack(db){
  const pick=k=>(db[k]||[]);
  return {app:'stream-studio',settings:Object.fromEntries(Object.keys(NUM).filter(k=>db.settings?.[k]!==undefined).map(k=>[k,db.settings[k]])),features:db.features||{},replies:db.replies||{},voteSkip:db.voteSkip||0,voteNext:!!db.voteNext,
    rewards:pick('rewards'),own:pick('own'),tasks:pick('tasks').map(({winners,...t})=>t),playlists:pick('playlists')};
}
// Возвращает список изменений и функцию применения. Ничего не удаляет и не заменяет одноимённое.
function plan(db,pack){
  if(!pack||typeof pack!=='object')throw new Error('Это не файл настроек Stream Studio');
  const lines=[],work=[],change=(text,fn)=>{lines.push(text);work.push(fn);};
  for(const [k,label] of Object.entries(NUM)){const v=pack.settings?.[k];if(Number.isFinite(v)&&v>=0&&v<=1e6&&v!==db.settings?.[k])change(`${label}: ${db.settings?.[k]??'—'} → ${v}`,()=>(db.settings||={})[k]=v);}
  for(const [k,label] of Object.entries(FEATURES)){const v=pack.features?.[k];if(typeof v==='boolean'&&v!==(db.features?.[k]!==false))change(`${label}: ${v?'включить':'выключить'}`,()=>(db.features||={})[k]=v);}
  if(Number.isInteger(pack.voteSkip)&&pack.voteSkip>=0&&pack.voteSkip!==(db.voteSkip||0))change(`Голосов для пропуска трека: ${db.voteSkip||0} → ${pack.voteSkip}`,()=>db.voteSkip=pack.voteSkip);
  if(typeof pack.voteNext==='boolean'&&pack.voteNext!==!!db.voteNext)change(`Выбор следующего трека голосованием: ${pack.voteNext?'включить':'выключить'}`,()=>db.voteNext=pack.voteNext);
  for(const [k,text] of Object.entries(plain(pack.replies)))if(typeof text==='string'&&!db.replies?.[k])change(`Свой ответ бота на «${k}»`,()=>(db.replies||={})[k]=text.slice(0,300));
  for(const [k,label] of Object.entries(LISTS))for(const raw of Array.isArray(pack[k])?pack[k].slice(0,100):[]){
    const item=plain(raw),name=String(item.name||'').slice(0,60);
    if(!name||(db[k]||[]).some(x=>String(x.name).toLowerCase()===name.toLowerCase()))continue;
    if(k==='rewards'&&!(item.price>=0))continue;
    if(k==='own'&&typeof item.reply!=='string')continue;
    if(k==='tasks'&&!(item.goal>0&&['messages','commands','games','rew','song','watch'].includes(item.type)&&['day','week','season','once'].includes(item.period)))continue;
    if(k==='playlists')item.tracks=(Array.isArray(raw.tracks)?raw.tracks:[]).map(plain).filter(t=>/^[\w-]{11}$/.test(t.video));
    change(`${label} «${name}»: добавить`,()=>{const list=db[k]||=[];list.push(k==='tasks'?{...item,name,points:+item.points||0,xp:+item.xp||0,id:Math.max(0,...list.map(t=>t.id||0))+1,winners:0}:{...item,name});});
  }
  return {lines,apply:()=>work.forEach(f=>f())};
}
module.exports={PRESETS,exportPack,plan};
