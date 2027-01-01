const fs=require('fs'),http=require('http'),path=require('path'),tmi=require(process.env.TMI||'tmi.js');
const DIR=process.env.BOT_DIR||__dirname,CFG=path.join(DIR,'config.json');
let cfg={channel:'',botName:'',token:''},channel='',token='',client=null,status='Не подключён';
const store=require('./storage')(DIR);
const bus=require('./core/bus')((where,e)=>store.log(where,e)),commands=require('./bot/commands')((where,e)=>store.log(where,e));
var control=null;
cfg=store.load('config.json',cfg);
for(const k of ['token','modPass','ngrokToken'])if(String(cfg[k]||'').length>5)store.secrets.add(String(cfg[k]).replace('oauth:',''));
const PORT=Number(process.env.BOT_PORT??3000),VER=require('./package.json').version;
const FILE=path.join(DIR,'data.json');
{const copy=path.join(DIR,`data.before-${require('./package.json').version}.json`);if(fs.existsSync(FILE)&&!fs.existsSync(copy))fs.copyFileSync(FILE,copy);}
let db={users:{},rewards:[],settings:{per:10,minutes:5,bonus:50,bonusMinutes:15,songPrice:50,volume:30}};
db=store.load('data.json',db);
db.settings=db.settings||{};db.rewards=db.rewards||[];
const DEF={help:'!команды',points:'!баллы',bonus:'!бонус',rewards:'!награды',buy:'!купить',order:'!заказ',song:'!песня',queue:'!очередь',skip:'!скип',volume:'!громкость',vote:'!голос',voteskip:'!голосскип',streak:'!серия',role:'!роль',ach:'!ачивки',profile:'!профиль',level:'!уровень',tasks:'!задания',inventory:'!инвентарь',season:'!сезон',give:'!дать',bet:'!ставка',predict:'!прогноз'};
// свои команды стримера с такими же словами не перекрываем
for(const k of ['vote','voteskip','profile','level','tasks','inventory','season'])if(!db.commands?.[k]&&(db.own||[]).some(o=>'!'+String(o.name).toLowerCase().replace(/^!+/,'')===DEF[k]))(db.commands||={})[k]=DEF[k]+'2';
db.commands={...DEF,...db.commands};
const words=k=>db.commands[k].toLowerCase().split(/[\s,]+/).filter(Boolean).map(w=>'!'+w.replace(/^!+/,'')),c=k=>words(k)[0];
const EN="qwertyuiop[]asdfghjkl;'zxcvbnm,.`",RU='йцукенгшщзхъфывапролджэячсмитьбюё';
const swap=(t,a,b)=>[...t].map(ch=>a.includes(ch)?b[a.indexOf(ch)]:ch).join('');
const variants=t=>{t=t.toLowerCase();return [t,swap(t,EN,RU),swap(t,RU,EN)];};
const music=require('./bot/music-source')(),musicFails=[];
const widgets=require('./bot/widgets');
let community=null,juke=null;
function jukebox(){return juke||=require('./bot/jukebox')({db});}
const com=()=>community||=require('./bot/community')({db,atomic,done:(n,t)=>{log(`${n} выполнил задание «${t.name}»: +${t.points}`,{user:n});if(on('taskmsg'))say(`🏆 ${n} выполняет задание «${t.name}»! +${t.points} баллов, +${t.xp} опыта${t.item?', предмет: '+t.item:''}`);}});
bus.on('viewer:event',(n,type,amount)=>com().event(n,type,amount,user));
async function search(q){return music.search(q);}
db.settings={per:10,minutes:5,bonus:50,bonusMinutes:15,songPrice:50,volume:30,restart:30,streak:20,streakMinutes:10,screenW:1920,screenH:1080,...db.settings};
db.off=db.off||{};db.widgets=db.widgets||[];db.own=db.own||[];
db.history=db.history||[];db.black=db.black||[];
const log=(text,back)=>{db.history.unshift({id:Date.now()+Math.random(),time:Date.now(),text,...back});db.history.length=Math.min(db.history.length,300);};
const banned=(id,title)=>db.black.some(w=>w===id||title.toLowerCase().includes(w.toLowerCase()));
let dirty=null;
let frozen=false; // после восстановления старые данные из памяти не должны затереть копию
const orders=require('./orders');
var queue=[],current=null,restored=false,holding=0;
// atomic: всё внутри попадает на диск одной записью (баллы, история и заказ не расходятся при сбое)
function atomic(fn){holding++;try{return fn();}finally{if(!--holding)save();}}
function flush(){clearTimeout(dirty);dirty=null;if(frozen||holding)return;if(restored)orders.reconcile(db,queue,current);try{store.write(FILE,db);}catch(e){store.log('запись data.json',e);dirty=setTimeout(flush,5000);}}
// изменения баллов пишутся сразу, остальное раз в секунду
const save=()=>{if(holding)return;const money=store.points(db.users,ctx&&`${ctx.name}: ${ctx.key}`),moved=restored&&orders.reconcile(db,queue,current);
  if(money||moved)flush();else dirty||=setTimeout(flush,1000);};
global.flushNow=flush;process.on('exit',flush);
store.points(db.users);
const autoBackup=()=>{try{flush();if(fs.existsSync(CFG))store.write(CFG,cfg);store.backup('auto');}catch(e){store.log('копия',e);}};
setTimeout(autoBackup,500);setInterval(autoBackup,30*60000).unref();
process.on('unhandledRejection',e=>store.log('фоновая задача',e));
process.on('exit',()=>{if(dirty)flush();});
const user=n=>db.users[n]||(db.users[n]=db.archive?.[n]||{points:0,bonusAt:0},db.archive&&delete db.archive[n],db.users[n]);
const mask=t=>db.black.reduce((s,w)=>w?s.replace(new RegExp(w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'gi'),'***'):s,String(t));
let paused=false,rate=1;
let nextId=1,clients=[];
({queue,current,nextId}=orders.restore(db));restored=true; // возвращаем очередь после перезапуска, баллы повторно не списываются
const active=new Map();
const send=(type,data)=>clients.forEach(r=>r.write(`data: ${JSON.stringify({type,...data})}\n\n`));
const syncView=()=>send('state',{fxVol:db.fxVol??100,fxOff:!!db.fxOff,widgets:db.widgets,ver:VER,player:db.player||'big',current,queue,paused,rate,volume:db.settings.volume,...(current&&{current:{...current,title:mask(current.title)}})});
const sync=()=>{if(restored&&orders.reconcile(db,queue,current))flush();syncView();};
const {AsyncLocalStorage}=require('async_hooks'),local=new AsyncLocalStorage();
const chat=[],line=(who,text)=>{chat.push({who,text:mask(text)});send('chat',{who,text:mask(text)});if(chat.length>100)chat.shift();};
var ctx=null; // кому и на какую команду сейчас отвечаем
const custom=t=>{const tpl=ctx&&db.replies?.[ctx.key];if(!tpl)return t;const u=db.users[ctx.name]||{},v={ответ:t,ник:ctx.name,баллы:u.points||0,серия:(u.streak||0)+(u.adj||0)};return tpl.replace(/\{(ответ|ник|баллы|серия)\}/g,(m,k)=>v[k]);};
const say=t=>{if(control&&!control.running)return;t=custom(t);line('Бот',t);if(!local.getStore())client?.say(channel,t)?.catch(console.error);};
const find=t=>db.rewards.find(r=>variants(t.trim()).includes(r.name.trim().toLowerCase()));
function buy(name,r){
  const u=user(name),cost=free(name)?0:r.price;
  if(cooling('r:'+r.name,+r.cd,name))return;
  if(u.points<cost)return say(`@${name}, не хватает баллов: ${u.points}/${cost}`);
  u.points-=cost;ev(name,'rew',`Награда «${r.name}» за ${cost}`);send('alert',{by:name,reward:r});log(`${name} купил «${r.name}» за ${cost}`,{user:name,cost});save();
  say(`🎁 ${name} берёт «${r.name}»! ${fill(r.text||'',name,[],'reward:'+r.name)}`);
}
// Вход по коду устройства. Старый токен в config.json не трогаем: пока нет нового входа, работает он
var twitch=require('./auth')({store,
  onToken:t=>{token=t;if(client?.opts?.identity)client.opts.identity.password='oauth:'+t;}, // чат не переподключаем без нужды
  onLogin:d=>{cfg={...cfg,channel:cfg.channel||d.login,botName:d.login||cfg.botName};store.write(CFG,cfg);connect();global.focusApp?.();}});
twitch.load();
twitch.check(true);setInterval(()=>twitch.check(),60000).unref();
let authRetry=0;
control=require('./bot/control')({bus,connect:()=>{authRetry=0;connect();},disconnect:()=>{client?.disconnect().catch(()=>{});client=null;status='Бот остановлен';},
  refresh:()=>twitch.check(true),checks});
global.botControl=control;
async function musicCheck(){
  const list=[],add=(name,state,text)=>list.push({name,state,text});
  const test=async(name,work,ok)=>{try{await work();add(name,'ok',ok);}catch(e){add(name,'err',({network:'Сеть: ',source:'Источник: ',access:'Доступ: ',track:'Трек: '}[e.kind]||'')+(e.kind?e.message:'внутренняя ошибка'));}};
  let found;
  await test('Поиск',async()=>found=await music.search('lofi music'),'Поиск на YouTube работает');
  if(found)await test('Видео',()=>music.video(found),'Найденное видео можно получить');
  await test('Spotify',()=>music.get('https://open.spotify.com/','Spotify'),'Сайт открывается (конкретная ссылка может не отдать название)');
  await test('SoundCloud',()=>music.get('https://soundcloud.com/','SoundCloud'),'Сайт открывается (закрытые треки не подойдут)');
  const open=clients.some(x=>x.page?.includes('/music'));add('Плеер',open?'ok':'warn',open?'Плеер открыт':'Плеер не открыт: добавь ссылку плеера в OBS');
  if(!on('music'))add('Приём заказов','err','Музыка выключена в «Функциях»');
  else if(control&&!control.running)add('Приём заказов','err','Бот остановлен: нажми «Запустить»');
  else if(!status.startsWith('Подключён'))add('Приём заказов','err','Авторизация: бот не в чате, подключи Twitch');
  else add('Приём заказов','ok','Бот в чате и принимает заказы');
  const probe=path.join(DIR,'queue-test.json');
  try{store.write(probe,{ok:1});fs.rmSync(probe);add('Очередь','ok','Очередь сохраняется на диск');}catch(e){store.log('проверка очереди',e);add('Очередь','err','Очередь не записывается на диск: проверь свободное место');}
  return list;
}
async function musicAction(m){
  const q=queue.findIndex(t=>t.id===m.id),track=current?.id===m.id?current:queue[q];
  if(m.action==='price'&&Number.isInteger(m.price)&&m.price>=0&&m.price<=1000000){db.settings.songPrice=m.price;save();}
  if(m.action==='up'&&q>0){[queue[q-1],queue[q]]=[queue[q],queue[q-1]];sync();}
  if(m.action==='skip')next();
  if(m.action==='remove'&&track){const h=db.history.find(x=>x.track===track.id&&x.cost&&!x.done);
    if(h)refund(h.id);else if(track===current)next();else{queue=queue.filter(t=>t!==track);sync();}}
  return {current,queue,price:db.settings.songPrice,fails:musicFails,checks:m.action==='check'?await musicCheck():null};
}
async function checks(){
  const list=[],add=(state,text)=>list.push({state,text}),access=twitch.data?.access||String(cfg.token||'').replace('oauth:','');
  if(!access)add('err','Twitch не подключён. Нажми кнопку Twitch на главном экране.');
  else try{const r=await fetch('https://id.twitch.tv/oauth2/validate',{headers:{Authorization:'OAuth '+access},signal:AbortSignal.timeout(8000)});
    r.ok?add('ok','Вход в Twitch действует'):add('err','Twitch не принимает вход. Подключи Twitch снова.');}catch(e){add('err','Нет связи с Twitch. Проверь интернет.');}
  if(!control.running)add('warn','Бот остановлен. Нажми «Запустить».');else add(status.startsWith('Подключён')?'ok':'err','Чат: '+status);
  add(obsState.startsWith('Связь с OBS есть')?'ok':'warn',obsState.startsWith('Связь с OBS есть')?'Связь с OBS есть':'OBS не подключён (нужно только для переключения сцен и источников)');
  add(clients.some(x=>x.page?.includes('/music'))?'ok':'warn',clients.some(x=>x.page?.includes('/music'))?'Плеер открыт':'Плеер не открыт в OBS: музыку не будет слышно');
  const day=store.errors().filter(l=>Date.now()-Date.parse(l.slice(0,24))<86400000).length;add(day?'warn':'ok',day?`Ошибок за сутки: ${day}${day>=30?' или больше':''}`:'Ошибок за сутки нет');
  return list;
}
function connect(){
  client?.disconnect().catch(()=>{});client=null;
  if(control&&!control.running){status='Бот остановлен';return;}
  channel=String(cfg.channel||'').toLowerCase().replace(/[#@\s]/g,'');token=twitch.data?.access||String(cfg.token||'').trim().replace('oauth:','');
  if(!channel||!cfg.botName||!token){status='Заполни подключение';return;}
  status='Подключаюсь…';
  const c=client=new tmi.Client({identity:{username:cfg.botName.trim(),password:'oauth:'+token},channels:[channel],connection:{reconnect:true,secure:true}});
  c.on('connected',()=>{if(c===client)status='Подключён к '+channel;});
  c.on('disconnected',()=>{if(c===client)status='Связь с чатом потеряна, переподключаюсь…';});
  c.on('message',onMessage);
  c.connect().then(()=>{status='Подключён к '+channel;authRetry=0;}).catch(async e=>{
    if(c!==client)return;
    const rejected=/authentication failed|login unsuccessful/i.test(String(e));
    if(rejected&&!authRetry++&&await twitch.refresh())return connect();
    status=rejected?'Twitch не принял вход. Нажми «Подключить Twitch снова».':'Не получилось подключиться к чату. Проверь интернет.';store.log('чат',e);});
}

function next(){jukebox().beforeNext(queue);paused=false;current=queue.shift()||null;sync();if(current&&!current.quiet)say(`🎵 Играет: ${current.title} (заказал ${current.by})`);}

const ordering=new Set();
// Сначала находим и проверяем трек, и только потом списываем баллы
async function order(name,link){
  let id=(link||'').match(/(?:youtu\.be\/|[?&]v=|shorts\/)([\w-]{11})/)?.[1];
  const price=free(name)||!on('points')?0:db.settings.songPrice,u=user(name);
  if(!link)return say(`@${name}, пиши так: ${c('order')} название или ссылка. Цена: ${price}`);
  if(u.points<price)return say(`@${name}, не хватает баллов: ${u.points}/${price}`);
  if(ordering.has(name))return say(`@${name}, ещё ищу твой прошлый заказ`);
  ordering.add(name);
  try{
    if(!id)id=await search(await linkTitle(link));
    const title=await music.video(id);
    if(banned(id,title)){why({title,by:name},'запрещённые слова в названии',badWords(id,title));return say(`@${name}, такой трек нельзя, баллы не списаны`);}
    if(u.points<price)return say(`@${name}, пока искал, баллов стало не хватать: ${u.points}/${price}`);
    atomic(()=>{
    u.points-=price;
    queue.push({id:nextId++,video:id,title,by:name,price,...info.get(link)});ev(name,'song',`Трек: ${title}`);log(`${name} заказал «${title}» за ${price}`,{user:name,cost:price,track:nextId-1,o:1});
    });
  }catch(e){
    const reason=e.kind?e.message:'внутренняя ошибка, подробности у стримера в журнале';
    musicFails.unshift({time:Date.now(),by:name,text:link.slice(0,100),kind:e.kind||'app',reason});musicFails.length=Math.min(musicFails.length,20);
    store.log('заказ трека',e.kind?`${e.kind}: ${reason}`:e);return say(`@${name}, ${reason}. Баллы не списаны`);}
  finally{ordering.delete(name);}
  save();say(`@${name}, трек в очереди №${queue.length}`);
  if(!current)next();else sync();
}

let lastMoney={};
const on=f=>db.features?.[f]!==false;
const GROUP={points:'points',bonus:'points',rewards:'points',buy:'points',give:'points',bet:'auction',predict:'predict',order:'music',song:'music',queue:'music',skip:'music',volume:'music',vote:'music',voteskip:'music'};
const allowed=g=>on(g)&&(!['auction','predict','games'].includes(g)||on('points'));
const seenIds=new Set();
function onMessage(...a){
  const id=a[1]?.id;
  if(id){if(seenIds.has(id))return;seenIds.add(id);if(seenIds.size>2000)seenIds.delete(seenIds.values().next().value);} // одно сообщение списывает баллы один раз
  if(control&&!control.running)return;
  bus.emit('chat:message',...a);
}
bus.on('chat:message',(...a)=>{try{handle(...a);}finally{ctx=null;}});
function handle(ch,tags,msg,self){
  if(self)return;
  if(tags['source-room-id']&&tags['source-room-id']!==tags['room-id'])return; // зритель из коллаба
  if(!self)bus.emit('viewer:event',String(tags.username).toLowerCase(),String(msg).startsWith('!')?'commands':'messages',1);
  if(!self&&process.env.NAREZKI_DATA)try{const file=path.join(process.env.NAREZKI_DATA,'chat-activity.log');
    if(fs.existsSync(file)&&fs.statSync(file).size>5e6)fs.renameSync(file,file+'.1');
    fs.mkdirSync(process.env.NAREZKI_DATA,{recursive:true});fs.appendFileSync(file,`${Math.floor(Date.now()/1000)} ${/а?ха(ха)+|ахах|lol|лол|kekw|ору|ржу|xd/i.test(msg)?1:0}\n`); // только время и был ли смех, без текста и ников
  }catch(e){store.log('активность чата',e);}
  send('viewer',{n:tags['display-name']||tags.username,text:String(msg).slice(0,140)});
  const name=tags.username,[cmd,...args]=msg.trim().split(/\s+/);
  active.set(name,Date.now());line(name,msg);
  const owner=name===(channel||'стример'),mod=owner||tags.mod,u=user(name),s=db.settings;
  const typed=variants(cmd);
  
  
  const x=st(name);if(tags.mod)user(name).mod=true;if(tags['display-name'])x.dn=tags['display-name'];
  if(/^!(cat|категория)$/i.test(cmd)){if((name===channel||tags.mod)&&args.length)setCategory(args.join(' ')).then(ok=>{if(!ok)log(`Категория не найдена: ${args.join(' ')}`);},e=>log(e.message)).finally(save);return;}x.msg++;if(!cmd.startsWith('!'))style(x,msg);if(live&&db.sessions?.length){db.sessions.at(-1).msg++;seat(name).m++;}const day=new Date().toLocaleDateString('ru');x.days=x.days||{};x.days[day]=(x.days[day]||0)+1;x.ch+=msg.length;x.last=Date.now();if(tags['reply-parent-msg-id'])x.rep++;
  if(Object.keys(DEF).some(k=>!db.off[k]&&words(k).some(w=>typed.includes(w)))||db.own.some(o=>typed.includes('!'+o.name.toLowerCase().replace(/^!+/,'')))||(cmd.startsWith('!')&&find(msg.trim().slice(1))))x.cmd++;
  const fk=Object.keys(DEF).find(k=>words(k).some(w=>typed.includes(w)))||(typed.includes('!заказать')?'order':typed.includes('!награда')?'rewards':null);
  if(fk&&GROUP[fk]&&!allowed(GROUP[fk]))return;
  if(fk)ctx={key:fk,name};
  if(typed.includes('!игры'))ctx={key:'games',name};
  if(typed.includes('!игры')&&!(db.fun.on&&allowed('games')))return say('Игры сейчас выключены');
  if(!on('points')&&cmd.startsWith('!')&&find(msg.trim().slice(1)))return;
  if(extra(name,typed,args))return;
  if(allowed('games')&&casino(name,typed,args))return;
  const key=Object.keys(DEF).find(k=>words(k).some(w=>typed.includes(w)))||(typed.includes('!заказать')?'order':typed.includes('!награда')?'rewards':null);
  if(!key&&cmd.startsWith('!')){const r=find(msg.trim().slice(1));if(r)return buy(name,r);}
  const mine=db.own.find(o=>typed.includes('!'+o.name.toLowerCase().replace(/^!+/,'')));
  if(mine)return runOwn(mine,name,args,mod);
  if(key&&db.off[key])return;
  if(cooling((key||typed[0])+':'+name,cdFor(key?c(key):typed[0]),name))return;
  commands.run(key,{name,args:args,u,s,mod,owner,say,c,db,find,buy,order,queue,current,drop,next,ev,has,log,save,sync,give,user,allowed,com:com(),jb:jukebox()});
}
function give(to,n){const was=user(to).points;user(to).points=Math.max(0,was+n);const a=st(to).adj||(st(to).adj={});a.points=(a.points||0)+user(to).points-was;ev(to,null,`Стример: ${n>0?'+':''}${n} баллов`);log(`${to}: ${n>0?'+':''}${n} баллов от стримера`);save();}

async function helix(p,retried){
  const v=await(await fetch('https://id.twitch.tv/oauth2/validate',{headers:{Authorization:'OAuth '+token}})).json();
  const r=await fetch('https://api.twitch.tv/helix/'+p.replace('ME',v.user_id),{headers:{Authorization:'Bearer '+token,'Client-Id':v.client_id}});
  if(r.status===401&&!retried&&await twitch.refresh())return helix(p,true);
  if(!r.ok)throw new Error('Twitch API '+r.status);
  return (await r.json()).data;
}
// Баллы за просмотр: только пока стрим идёт
async function accrue(){
  let names;
  if(!on('points')||(control&&!control.running))return;
  try{
    if(!(await helix('streams?user_login='+channel)).length)return;
    const [b]=await helix('users?login='+channel);
    names=(await helix(`chat/chatters?first=1000&broadcaster_id=${b.id}&moderator_id=ME`)).map(c=>c.user_login);
  }catch(e){
    console.log('Список зрителей недоступен, начисляю писавшим в чат:',e.message);
    names=[...active].filter(([,t])=>Date.now()-t<15*60000).map(([n])=>n);
  }
  names.filter(n=>n!==cfg.botName.trim().toLowerCase()).forEach(n=>{user(n).points+=db.settings.per;bus.emit('viewer:event',n,'watch',db.settings.minutes);});
  save();
}
let last=Date.now();
setInterval(()=>{if(token&&Date.now()-last>=db.settings.minutes*60000){last=Date.now();accrue();}},10000);

const MEDIA=path.join(DIR,'media');
const TYPES={png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',gif:'image/gif',webp:'image/webp',mp4:'video/mp4',webm:'video/webm',mp3:'audio/mpeg',wav:'audio/wav',ogg:'audio/ogg',m4a:'audio/mp4'};
const pages={'/':'panel.html','/music':'music.html','/widget':'alerts.html','/viewers':'viewers.html','/chibi':'chibi.html','/chat':'chat.html'};
const handler=(req,res)=>{
  if(!req.mod&&req.headers.host!=='localhost:'+PORT){res.writeHead(403);return res.end('Открой http://localhost:3000');}
  const url=req.url.split('?')[0];
  if(url==='/home.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','home.js')));}
  if(url==='/help.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','help.js')));}
  if(url==='/music-extra.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','music-extra.js')));}
  if(url==='/community.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','community.js')));}
  if(url==='/widgets-hub.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','widgets-hub.js')));}
  if(url==='/music-setup.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','music-setup.js')));}
  if(url==='/control.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','control.js')));}
  if(url==='/connect.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','connect.js')));}
  if(url==='/backup.js'){res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});return res.end(fs.readFileSync(path.join(__dirname,'public','backup.js')));}
  if(url==='/upload'&&req.method==='POST'&&req.headers['content-type']==='application/octet-stream'){
    const ext=new URLSearchParams(req.url.split('?')[1]).get('ext'),parts=[];let size=0;
    if(!TYPES[ext]){res.writeHead(400);return res.end('Такой формат не поддерживается');}
    req.on('data',p=>{size+=p.length;if(size<=5e7)parts.push(p);});
    return req.on('end',()=>{
      if(size>5e7){res.writeHead(413);return res.end('Файл больше 50 МБ');}
      fs.mkdirSync(MEDIA,{recursive:true});const file=Date.now()+'.'+ext;
      fs.writeFileSync(path.join(MEDIA,file),Buffer.concat(parts));res.end('/media/'+file);
    });
  }
  if(url.startsWith('/media/')){
    const file=path.join(MEDIA,path.basename(url)),type=TYPES[path.extname(file).slice(1)];
    if(type&&fs.existsSync(file)){const data=fs.readFileSync(file),m=/bytes=(\d*)-(\d*)/.exec(req.headers.range||'');
      let from=0,to=data.length-1;
      if(m){if(m[1]){from=+m[1];if(m[2])to=Math.min(to,+m[2]);}else from=Math.max(0,data.length-m[2]);}
      if(from>to){res.writeHead(416);return res.end();}
      res.writeHead(m?206:200,{'Content-Type':type,'Accept-Ranges':'bytes','Content-Length':to-from+1,...(m&&{'Content-Range':`bytes ${from}-${to}/${data.length}`})});
      return res.end(data.subarray(from,to+1));}
  }
  if(url==='/stats'){res.writeHead(200,{'Content-Type':'application/json'});return res.end(JSON.stringify(statsFor(req.url.split('?')[1])));}
  if(url==='/stats-series')return res.end(JSON.stringify(series(new URLSearchParams(req.url.split('?')[1]).get('cat')||'')));
  if(url==='/cats')return res.end(JSON.stringify(cats()));
  if(url==='/sessions')return res.end(JSON.stringify((db.sessions||[]).map(s=>({...s,v:Object.fromEntries(Object.entries(s.v||{}).filter(([n])=>!hidden(n)))}))));
  if(url==='/vod')return helix('streams?user_login='+channel).then(async([live])=>{if(!live)return res.end('{}');
    const v=(await helix(`videos?type=archive&first=1&user_id=${live.user_id}`))[0];res.end(JSON.stringify(v&&v.stream_id===live.id?{id:v.id,start:Date.parse(live.started_at)}:{}));}).catch(()=>res.end('{}'));
  if(url==='/rtc'&&req.method==='POST'&&req.headers['content-type']==='application/json')return rtc(req,res);
  if(url==='/obs'){if(req.mod&&!db.perms2.obs){res.writeHead(403);return res.end('Стример не разрешил OBS');}return obsTree(new URLSearchParams(req.url.split('?')[1]).get('scene')).then(t=>res.end(JSON.stringify(t)),e=>{res.writeHead(503);res.end(e.message);});}
  if(url==='/events'){
    res.writeHead(200,{'Content-Type':'text/event-stream'});res.alerts=req.url.includes('alerts')||/\/alerts/.test(req.headers.referer||'');res.old=!req.url.includes('v='+VER);res.page=String(req.headers.referer||'');if(res.page.includes('preview')){res.page='preview';res.alerts=false;} // предпросмотр не считается виджетом в OBS
    clients.push(res);sync();
    return req.on('close',()=>clients=clients.filter(c=>c!==res));
  }
  if(url==='/api'&&req.method==='GET'){res.writeHead(200,{'Content-Type':'application/json'});return res.end(JSON.stringify({settings:db.settings,rewards:db.rewards,black:db.black,off:db.off,own:db.own,lists:db.lists||[],widgets:db.widgets,commands:db.commands,version:require('./package.json').version,history:db.history,mod:!!req.mod,fxVol:db.fxVol??100,fxOff:!!db.fxOff,skips,fun:db.fun,keyError,...(!req.mod&&{roles:db.roles,ach:db.ach,cd:db.cd,keys:db.keys}),obsInfo:obsState+(obsLast?' · '+obsLast:''),viewers,autoStatus,...(!req.mod&&{live:{graph:db.live.graph,obsRules:db.live.obsRules||'',hide:db.live.hide||'',rules:db.live.rules,games:db.live.games,auto:db.live.auto}}),queue:queue.map(t=>({id:t.id,title:mask(t.title),by:t.by})),others:JSON.stringify(Object.entries(db.revs||{}).filter(([k])=>k!==(req.mod||'')).sort()),perms:db.perms2,...(!req.mod&&{mods,link}),status,hasId:!!(twitch.data?.clientId||clientId()),channel:cfg.channel,botName:cfg.botName,
    chat,game:db.game,pred:db.pred,users:Object.entries(db.users).map(([n,u])=>[n,u.points]).sort((a,b)=>b[1]-a[1])}));}
  if(url==='/api'&&req.method==='POST'&&req.headers['content-type']==='application/json'){
    let body='';req.on('data',c=>body+=c);
    return req.on('end',()=>{
      try{
        const d=JSON.parse(body);
        if(req.mod)filterMod(d,req.mod);
        if(d.backup){if(req.mod){res.writeHead(403);return res.end();}
          if(d.backup.action==='check')return res.end(JSON.stringify({issues:orders.check(db)}));
          try{const q=d.backup;
            if(q.action==='create'){flush();store.backup('manual');}
            if(q.action==='restore'){flush();store.restore(q.id,q.part);frozen=true;res.end(JSON.stringify({restart:true}));return setTimeout(()=>global.restartApp?global.restartApp():process.exit(0),800);}
            return res.end(JSON.stringify({list:store.list().slice(0,60),notices:store.notices,errors:store.errors(),ops:store.ops()}));
          }catch(e){store.log('копии',e);return res.end(JSON.stringify({error:e.message}));}}
        if((d.give||d.refund)){const k=JSON.stringify([d.give,d.refund]);if(k===lastMoney.k&&Date.now()-lastMoney.t<1500)return res.end('Уже сделано');lastMoney={k,t:Date.now()};}
        if(d.features){if(!req.mod){db.features={...db.features,...d.features};save();}return res.end(JSON.stringify(db.features||{}));}
        if(d.chibi!==undefined){const def={on:true,bubbles:true,size:100,max:20,x:0,y:70,w:100,h:28};
          if(!req.mod&&d.chibi){const n=(k,a,z)=>Math.max(a,Math.min(z,Number(d.chibi[k])||0));db.chibi={on:!!d.chibi.on,bubbles:!!d.chibi.bubbles,size:n('size',30,300),max:n('max',1,60),x:n('x',0,95),y:n('y',0,95),w:n('w',5,100),h:n('h',0,100)};save();}
          return res.end(JSON.stringify({...def,...db.chibi}));}
        if(d.wheel){if(!req.mod)d.wheel.spin?wheelSpin(d.wheel.sec,d.wheel.mode):db.game?.left&&wheelView();return res.end('ok');}
        if(d.replies!==undefined){if(!req.mod&&d.replies){db.replies=d.replies;save();}return res.end(JSON.stringify({replies:db.replies||{},keys:Object.fromEntries([...Object.keys(DEF),'games'].map(k=>[k,k==='games'?'!игры':c(k)]))}));}
        if(d.playerMode!==undefined){if(!req.mod&&['big','small'].includes(d.playerMode)){db.player=d.playerMode;save();sync();}return res.end(db.player||'big');}
        if(d.open)return res.end(!req.mod&&global.openFolder?global.openFolder(d.open):'Только в приложении');
        if(d.layout!==undefined){if(!req.mod){db.layout=String(d.layout).slice(0,5000);save();}return res.end('ok');}
        if(d.theme!==undefined){if(!req.mod)global.clipsTheme=d.theme;return res.end('ok');}
        if(d.clipsView!==undefined)return res.end(req.mod?'Нарезки доступны только стримеру':global.clipsView?global.clipsView(!!d.clipsView):'Нарезки открываются только в приложении');
        const WHAT={rewards:'награды',widgets:'виджеты',commands:'команды',off:'вкл/выкл команд',own:'свои команды',lists:'списки',black:'чёрный список',settings:'настройки'};
        const fxKeys=()=>[...db.rewards,...db.widgets.filter(w=>w.on!==false)].map(x=>JSON.stringify({name:x.name,image:x.image||''}));
        const had=fxKeys();
        const before=Object.keys(WHAT).map(k=>JSON.stringify(db[k]));
        if(d.perms){db.perms2={...DEFP,...d.perms};save();return res.end('ok');}
        if(d.ngrok){const domain=String(d.ngrok.domain).trim().replace(/^https?:\/\/|\/.*$/g,''),key=String(d.ngrok.token).trim().split(/\s+/).pop();
          if(!domain.includes('.')||!key)return res.end('Заполни оба поля');
          tunnel?.kill();tunnel=null;cfg.ngrok={domain,token:key};autoShare(true);return res.end('Сохранено, теперь нажми «Создать ссылку»');}
        if(d.clean)return clean().then(t=>res.end(t));
        if(d.share)autoShare(true);if(d.unshare)autoShare(false);
        if(d.share)return share().then(t=>res.end(t),e=>res.end('Ошибка: '+e.message));
        if(d.unshare)return res.end(unshare());
        if(d.modpass!==undefined){const p=String(d.modpass);if(p&&p.length<8)return res.end('Пароль: минимум 8 символов');
          cfg.modPass=p;store.write(CFG,cfg);modStart();return res.end(p?'Доступ модератору включён':'Доступ выключен');}
        if(d.obsInfo){if(req.mod){res.writeHead(403);return res.end();}return res.end(JSON.stringify({host:db.live.obsHost||'127.0.0.1',port:db.live.obsPort||4455,hasPassword:!!db.live.obsPass}));}
        if(d.obsAuto){if(req.mod){res.writeHead(403);return res.end();}return obsAuto().then(t=>res.end(t));}
        if(d.obsTest){if(req.mod){res.writeHead(403);return res.end();}return obsTest(d.obsTest).then(t=>res.end(t));}
        if(d.loginStart)return res.end(LEGACY_IMPLICIT?loginStart(d.loginStart):'Старый способ входа выключен. Нажми «Подключить Twitch».');
        if(d.eco){if(req.mod){res.writeHead(403);return res.end();}
          const q=d.eco,eco=require('./bot/eco');let error='',lines=[];
          try{
            if(q.action==='preview'||q.action==='apply'){const p=eco.plan(db,q.preset?(Object.hasOwn(eco.PRESETS,q.preset)&&eco.PRESETS[q.preset].pack):q.pack);lines=p.lines;
              if(q.action==='apply'){flush();store.backup('before-preset');p.apply();save();flush();}}
            if(q.action==='plan'){if(!(q.time>Date.now())||!String(q.title||'').trim())throw new Error('Укажи будущее время и название');(db.schedule||=[]).push({id:Date.now(),time:q.time,title:String(q.title).slice(0,60)});db.schedule.sort((a,z)=>a.time-z.time);save();}
            if(q.action==='unplan'){db.schedule=(db.schedule||[]).filter(x=>x.id!==q.id);save();}
          }catch(e){error=e.message;store.log('наборы и расписание',e);}
          return res.end(JSON.stringify({error,lines,pack:q.action==='export'?eco.exportPack(db):undefined,schedule:db.schedule||[]}));}
        if(d.juke){if(req.mod){res.writeHead(403);return res.end();}
          return (async()=>{const q=d.juke,j=jukebox();let error='';
            try{
              if(q.action==='votes'){db.voteSkip=Math.max(0,Math.min(1000,Math.floor(+q.skip||0)));db.voteNext=!!q.next;}
              if(q.action==='add'){const text=String(q.text||'').trim();if(!text)throw new Error('Вставь ссылку или название');
                const id=text.match(/(?:youtu\.be\/|[?&]v=|shorts\/)([\w-]{11})/)?.[1]||await search(await linkTitle(text));j.add(q.name,{video:id,title:await music.video(id)});}
              if(q.action==='save')j.save(q.name,[...(current?[current]:[]),...queue]);
              if(q.action==='remove')j.remove(q.name);
              if(q.action==='play'){for(const t of j.find(q.name)?.tracks||[])queue.push({id:nextId++,video:t.video,title:t.title,by:'стример',price:0,quiet:true});if(!current)next();else sync();}
              if(q.action!=='state')save();
            }catch(e){error=e.message;store.log('плейлисты',e);}
            res.end(JSON.stringify({error,voteSkip:db.voteSkip||0,voteNext:!!db.voteNext,playlists:db.playlists||[],history:j.history()}));})();}
        if(d.com){if(req.mod){res.writeHead(403);return res.end();}
          const q=d.com,c=com();let error='',profile=null;
          try{
            if(q.action==='saveTask')c.saveTask(q.task||{});
            if(q.action==='delTask')db.tasks=db.tasks.filter(t=>t.id!==q.id);
            if(q.action==='season')c.newSeason();
            const who=String(q.name||'').toLowerCase().replace(/[@\s]/g,'');
            if(q.action==='give'&&Object.hasOwn(db.users,who)&&String(q.item||'').trim())c.give(db.users[who],String(q.item).trim().slice(0,40),'стример');
            if(q.action==='profile'&&Object.hasOwn(db.users,who))profile=c.profile(who);
            if(q.action==='addReward'){const r=q.reward||{};if(db.rewards.some(x=>x.name.toLowerCase()===String(r.name).toLowerCase()))throw new Error('Такая награда уже есть');db.rewards.push({name:String(r.name).slice(0,40),price:Math.max(0,+r.price||0),text:String(r.text||'').slice(0,160)});}
            if(!['state','profile'].includes(q.action))save();
          }catch(e){error=e.message;}
          return res.end(JSON.stringify({error,profile,tasks:db.tasks,season:db.season,top:c.top(),types:c.TYPES,periods:c.PERIODS,templates:c.TEMPLATES}));}
        if(d.hub){if(req.mod){res.writeHead(403);return res.end();}
          const q=d.hub,W=widgets.LIST;
          if(Object.hasOwn(W,q.id)){
            if(q.action==='set')widgets.set(db,q.id,q.values||{});
            if(q.action==='reset')widgets.reset(db,q.id);
            if(q.action==='undo')widgets.undo(db,q.id);
            if(q.action!=='state'&&q.action!=='check'){save();sync();}
          }
          const list=Object.entries(W).map(([id,w])=>({id,name:w.name,what:w.what,size:w.size,fields:w.fields,url:'http://localhost:'+PORT+w.path,values:widgets.get(db,id),canUndo:!!db.widgetUndo?.[id],
            open:clients.some(x=>x.page&&x.page!=='preview'&&new URL(x.page,'http://x').pathname===w.path),file:fs.existsSync(path.join(__dirname,'public',{music:'music',alerts:'alerts',chibi:'chibi',viewers:'viewers',chatbox:'chat'}[id]+'.html'))}));
          return res.end(JSON.stringify({list}));}
        if(d.music){if(req.mod){res.writeHead(403);return res.end();}
          return musicAction(d.music).then(x=>res.end(JSON.stringify(x))).catch(e=>{store.log('музыка',e);res.writeHead(500);res.end();});}
        if(d.bot){if(req.mod){res.writeHead(403);return res.end();}
          return Promise.resolve(['start','stop','restart','reconnect','check'].includes(d.bot)?control[d.bot]():null).then(out=>
            res.end(JSON.stringify({running:control.running,status,message:typeof out==='string'?out:'',checks:Array.isArray(out)?out:null,errors:store.errors()}))).catch(e=>{store.log('управление ботом',e);res.writeHead(500);res.end();});}
        if(d.auth){if(req.mod){res.writeHead(403);return res.end();}
          const a=d.auth,pub=require('./package.json').twitchClientId||a.clientId||cfg.publicClientId||twitch.data?.clientId||cfg.clientId;
          const reply=()=>res.end(JSON.stringify({...twitch.state(),clientId:pub||'',built:!!require('./package.json').twitchClientId,legacy:!twitch.data&&!!cfg.token,secure:!!global.secure,status}));
          if(a.action==='start'){if(a.clientId){cfg.publicClientId=String(a.clientId).trim();store.write(CFG,cfg);}return twitch.start(pub).then(reply);}
          if(a.action==='cancel')twitch.cancel();
          if(a.action==='open'){const u=String(twitch.state().url||'');if(u.startsWith('https://www.twitch.tv/'))require('child_process').execFile('rundll32',['url.dll,FileProtocolHandler',u],e=>e&&store.log('браузер',e.code));}
          return reply();}
        if(d.login)return loginEnd(d.login).then(t=>res.end(t),()=>res.end('Нет связи с Twitch'));
        if(d.settings)for(const k in db.settings){const n=Number(d.settings[k]);if(d.settings[k]!==undefined&&n>=0)db.settings[k]=n;}
        if(d.rewards)db.rewards=d.rewards;
        if(d.commands)for(const k in DEF)db.commands[k]=String(d.commands[k]||'').trim()||DEF[k];
        if(d.update&&!req.mod)global.pickUpdate?.();
        if(d.black)db.black=d.black.map(w=>String(w).trim()).filter(Boolean);
        if(d.ban&&current){db.black.push(current.video);log(`В чёрный список: «${current.title}»`);next();}
        const to=String(d.give?.name||'').trim().replace('@','').toLowerCase(),n=Number(d.give?.n);
        if(to&&Number.isInteger(n))give(to,n);
        if(d.cfg){if(d.cfg.token)twitch.forget();cfg={...cfg,channel:d.cfg.channel,botName:d.cfg.botName,token:d.cfg.token||cfg.token};store.write(CFG,cfg);connect();}
        if(d.test){const bad=[d.test.image,d.test.sound].find(v=>v&&!/^(\/media\/|https?:\/\/)/.test(v));
          if(bad)return res.end('Это не ссылка: выбери файл кнопкой «Выбрать»');send('alert',{by:'Тест',reward:d.test});return res.end(clients.some(x=>x.alerts&&x.old)?'В OBS открыт СТАРЫЙ виджет: удали источник /widget и добавь заново':clients.some(x=>x.alerts)?'Тест отправлен в OBS, версия '+VER:'Виджет наград не открыт: добавь источник /widget в OBS');}
        if(d.chat?.trim()){
          let t=d.chat.trim();const first='!'+t.split(/\s+/)[0].toLowerCase();
          if(t[0]!=='!'&&(first==='!заказать'||Object.keys(DEF).some(k=>words(k).includes(first))))t='!'+t;
          let nick=String(req.mod||'').toLowerCase().replace(/[^a-z0-9_]/g,'');if(!nick||nick===channel)nick='mod';
          const tags=req.mod?{username:nick,mod:db.perms2.skip}:{username:channel||'стример'};
          local.run(true,()=>onMessage('',tags,t,false));
        }
        const g=d.game,p=d.pred;
        if(g?.start&&!db.game&&allowed(g.start==='auction'?'auction':'raffle'))db.game={type:g.start,mode:g.mode,word:'!'+String(g.word||'120').replace(/^!+/,'').toLowerCase(),ends:Date.now()+Math.max(10,+g.seconds||120)*1000,lots:{},bets:[]};
        if(g?.stop){if(db.game&&g.mode)db.game.mode=g.mode;finish(g.stop==='cancel');}
        if(g?.extend!==undefined&&db.game)db.game.extend=Math.max(0,+g.extend||0);
        if(d.lot)lotAction(d.lot);
        if(d.timer)timerAction(d.timer);
        if(p?.start&&!db.pred&&allowed('predict')){const options=String(p.options).split(',').map(x=>x.trim()).filter(Boolean);
          if(options.length>1){db.pred={title:String(p.title),options,ends:Date.now()+Math.max(10,+p.seconds||120)*1000,bets:{}};say(`Прогноз «${p.title}»: ${options.map((o,k)=>k+1+') '+o).join(', ')}. Ставь: ${c('predict')} номер баллы`);}}
        if(p&&'win' in p)settle(p.win);
        if(d.refund)refund(d.refund);
        if(d.off)db.off=d.off;
        if(d.widgets)db.widgets=d.widgets;
        if(d.lists)db.lists=d.lists.filter(l=>l.name);
        if(d.own)db.own=d.own.filter(o=>o.name&&o.reply);
        if(d.spin){const real=db.game?Object.keys(db.game.lots).map(k=>k.replace(/^\$/,'')):[],names=real.length>1?real:['Котик','Пёс','Лягуха','Моаи','Клоун'];
          send('wheel',{names,weights:names.map(()=>1),out:[],winner:names[Math.random()*names.length|0]});}
        if(d.streak?.name&&db.users[d.streak.name]){streak(d.streak);ev(d.streak.name,null,'Стример изменил серию');}
        if(d.fix)fix(d.fix);
        if(d.drop)drop(d.drop);
        if(d.pause){paused=!paused;sync();}
        if(d.rate){rate=Math.max(0.25,Math.min(2,+d.rate||1));sync();}
        if(d.live){if(d.live.obsPass)d.live.obsPass=String(d.live.obsPass).trim();Object.assign(db.live,d.live);if('rules' in d.live){lastGame='';category='';}save();}
        if(d.stopStream)return obs('StopStream').then(()=>{log(`Стрим выключен: ${req.mod||'стример'}`);save();res.end('Стрим выключен');},e=>res.end(e.message));
        if(d.obsDo)return obsDo(d.obsDo).then(()=>res.end('ok'),e=>res.end(e.message));
        if(d.fire)trigger(String(d.fire));
        for(const k of ['roles','ach','cd','keys'])if(Array.isArray(d[k])){db[k]=d[k];if(k==='keys')bindKeys();}
        if(d.grant)grant(d.grant);
        if(d.play?.text&&on('music'))return addTrack(String(d.play.text).trim(),!!d.play.now).then(t=>res.end(t));
        if(d.fun&&!req.mod){db.fun={...db.fun,...d.fun};db.fun.rtp=Math.max(10,Math.min(100,+db.fun.rtp||95));}
        if(d.black)checkQueue();
        if(d.skip)next();
        if(d.ended&&current?.id===d.ended)next();
        if(d.failed&&current?.id===d.failed)atomic(()=>{const h=db.history.find(x=>x.track===current.id),paid=h&&h.done;if(h)h.done=true;why(current,PLAYER[d.code]||'ошибка плеера');if(!paid)user(current.by).points+=current.price;next();});
        db.settings.minutes=Math.max(1,db.settings.minutes);db.settings.volume=Math.min(100,db.settings.volume);
        const now=fxKeys(),gone=had.filter(x=>!now.includes(x)).map(x=>JSON.parse(x));
        if(d.drop2)gone.push(d.drop2);
        if(gone.length)send('fx',{drop:gone});
        if(d.fxClear)send('fx',{clear:true});
        if(d.fxOff!==undefined)db.fxOff=!!d.fxOff;
        if(d.fxVol!==undefined)db.fxVol=Math.max(0,Math.min(100,+d.fxVol||0));
        const changed=Object.keys(WHAT).filter((k,i)=>JSON.stringify(db[k])!==before[i]);
        if(changed.length){const by=req.mod||'';db.revs=db.revs||{};db.revs[by]=(db.revs[by]||0)+1;if(by)log(`Модер ${by} изменил: ${changed.map(k=>WHAT[k]).join(', ')}`);}
        save();sync();res.end('ok');
      }catch(e){store.log('панель',e);res.writeHead(400);res.end('Не получилось, подробности в журнале ошибок');}
    });
  }
  if(pages[url]){res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'});return res.end(fs.readFileSync(path.join(__dirname,'public',pages[url]),'utf8').replace('__VER__',VER).replace('<meta charset="utf-8">',()=>'<meta charset="utf-8"><script>window.LAYOUT='+JSON.stringify(req.mod?'':db.layout||'').replace(/</g,'\\u003c')+'</script>'));}
  res.writeHead(404);res.end();
};
http.createServer(handler).listen(PORT,'localhost',()=>console.log('Панель: http://localhost:3000'));
// Вход для модератора по паролю
let modServer=null;
// сравнение за постоянное время, чтобы пароль нельзя было подобрать по задержкам
const same=(a,z)=>{const h=t=>require('crypto').createHash('sha256').update(String(t)).digest();return require('crypto').timingSafeEqual(h(a),h(z));};
function modStart(){
  modServer?.close();modServer?.closeAllConnections();modServer=null;
  if(!cfg.modPass)return;
  let fails=0,until=0;
  modServer=http.createServer((req,res)=>{
    const [who,...p]=Buffer.from((req.headers.authorization||'').slice(6),'base64').toString().split(':');
    if(Date.now()<until){res.writeHead(429);return res.end('Too many attempts');}
    if(!same(p.join(':'),cfg.modPass)){if(req.headers.authorization&&++fails>=10){fails=0;until=Date.now()+600000;}res.writeHead(401,{'WWW-Authenticate':'Basic realm="bot"'});return res.end();}
    req.mod=who.slice(0,25)||'mod';mods[req.mod]=Date.now();handler(req,res);
  }).listen(Number(process.env.BOT_MOD_PORT??3001),'127.0.0.1');
}
modStart();
connect();

// Аукцион, розыгрыш, прогнозы, серии, возврат
function extra(name,typed,args){
  const u=user(name),g=db.game,p=db.pred,has=k=>words(k).some(w=>typed.includes(w));
  if(g?.type==='raffle'&&typed.some(t=>t===g.word||'!'+t===g.word)){g.lots[name]=1;save();return true;}
  if(has('bet')&&!db.off.bet){
    const n=Math.floor(+args[0]),lot=mask(args.slice(1).join(' ')).slice(0,40).toLowerCase();
    if(g?.type!=='auction'||(!g.paused&&Date.now()>g.ends))say('Ставки на аукционе сейчас не принимаются');
    else if(!(n>0)||!lot||n>u.points)say(`@${name}, пиши: ${c('bet')} баллы игра. У тебя ${u.points}`);
    else if(g.left)say('Ставки закрыты: крутим колесо');
      else{u.points-=n;const lead=()=>Object.entries(g.lots).sort((a,b)=>b[1]-a[1])[0]?.[0],was=lead();g.lots['$'+lot]=(g.lots['$'+lot]||0)+n;if(g.extend&&!g.paused&&lead()!==was&&g.ends-Date.now()<g.extend*1000)g.ends=Date.now()+g.extend*1000;g.bets.push([name,n,lot]);const x=st(name);if(x.lastAu!==g.ends){x.au++;x.lastAu=g.ends;}x.auSpent+=n;ev(name,null,`Аукцион: ${n} на «${lot}»`);save();say(`@${name}: ${n} на «${lot}»`);}
    return true;
  }
  if(has('predict')&&!db.off.predict){
    const i=+args[0]-1,n=Math.floor(+args[1]),old=p?.bets[name];
    if(!p||Date.now()>p.ends)say('Ставки на прогноз закрыты');
    else if(!p.options[i]||!(n>0)||n>u.points||(old&&old.i!==i))say(`${p.title}: ${p.options.map((o,k)=>k+1+') '+o).join(', ')}. Пиши: ${c('predict')} номер баллы (вариант один)`);
    else{u.points-=n;p.bets[name]={i,n:(old?.n||0)+n};save();say(`@${name}: ${n} на «${p.options[i]}»`);}
    return true;
  }
}
const pay=(n,v)=>user(n).points+=v;
let spinBusy=0;
// Колесо аукциона: сначала показываем, крутим только по кнопке, по одному прокруту
function wheelView(extra){const g=db.game,all=Object.entries(g.lots).map(([k,v])=>[k.replace(/^\$/,''),v]),rest=all.filter(l=>g.left.includes(l[0]));
  send('wheel',{manual:true,mode:g.mode,started:g.left.length<all.length,names:rest.map(l=>l[0]),bids:rest.map(l=>l[1]),weights:rest.map(l=>g.mode==='out'?1/l[1]:l[1]),...extra});}
function wheelSpin(sec,mode){const g=db.game;if(!g?.left||Date.now()<spinBusy)return;
  const all=Object.entries(g.lots).map(([k,v])=>[k.replace(/^\$/,''),v]),rest=all.filter(l=>g.left.includes(l[0]));
  if(g.left.length===all.length&&['win','out'].includes(mode))g.mode=mode;
  sec=Math.max(2,Math.min(120,+sec||8));spinBusy=Date.now()+sec*1000+500;
  const w=rest.map(l=>g.mode==='out'?1/l[1]:l[1]);let r=Math.random()*w.reduce((a,x)=>a+x,0);const pick=rest[w.findIndex(x=>(r-=x)<0)][0];
  const win=g.mode!=='out'?pick:rest.length===2?rest.find(l=>l[0]!==pick)[0]:null;
  wheelView({target:pick,sec,win});
  if(g.mode==='out')g.left=g.left.filter(n=>n!==pick);
  if(win)finish(false,win,sec);else{save();setTimeout(()=>say(`💀 Выбывает: ${pick}. Осталось: ${g.left.length}`),sec*1000);}
}
function finish(cancel,forced,delay){
  const g=db.game;if(!g)return;
  const lots=Object.entries(g.lots).map(([k,v])=>[k.replace(/^\$/,''),v]);
  if(!cancel&&!forced&&g.type==='auction'&&g.mode!=='max'&&lots.length>1){g.left=g.left||lots.map(l=>l[0]);save();return wheelView();}
  db.game=null;
  if(cancel){(g.bets||[]).forEach(([n,v])=>{pay(n,v);st(n).auSpent-=v;});save();return say('Отменено, баллы вернул');}
  if(!lots.length){save();return say('Участников нет');}
  const roll=list=>{let r=Math.random()*list.reduce((s,x)=>s+x[1],0);return list.findIndex(x=>(r-=x[1])<0);};
  const left=[...lots],out=[];let win;
  if(forced)win=lots.find(l=>l[0]===forced);
  else if(g.mode==='max')win=[...lots].sort((a,b)=>b[1]-a[1])[0];
  else if(g.mode==='out'){while(left.length>1)out.push(left.splice(roll(left.map(x=>[x[0],1/x[1]])),1)[0][0]);win=left[0];}
  else win=lots[roll(lots)];
  if(g.type==='raffle'){lots.forEach(([n])=>ev(n,'raf',`Розыгрыш ${g.word}: ${n===win[0]?'ПОБЕДА':'участие'}`));st(win[0]).rafWin++;}
  else for(const [n,v,lot] of g.bets){const w=lot===win[0];if(w)st(n).auWin++;ev(n,null,`Аукцион: «${lot}» (${v}) ${w?'победила':'проиграла'}`);}
  save();if(!forced&&g.mode!=='max')send('wheel',{weights:lots.map(x=>x[1]),names:lots.map(x=>x[0]),out,winner:win[0]});
  setTimeout(()=>{log(`Победил: ${win[0]}`);save();say(`🏆 Победил: ${win[0]}!`);},forced?delay*1000:g.mode==='max'?0:(out.length*2+5)*1000);
}
function settle(win){
  const p=db.pred;if(!p)return;db.pred=null;
  const bets=Object.entries(p.bets);bets.forEach(([n,b])=>{if(win>=0){if(b.i===win)st(n).predWin++;ev(n,'pred',`Прогноз «${p.title}»: ${b.n} на «${p.options[b.i]}», ${b.i===win?'угадал':'мимо'}`);}});const total=bets.reduce((s,[,b])=>s+b.n,0),won=bets.filter(([,b])=>b.i===win).reduce((s,[,b])=>s+b.n,0);
  bets.forEach(([n,b])=>{if(!won)pay(n,b.n);else if(b.i===win)pay(n,Math.floor(total*b.n/won));});
  save();say(won?`Прогноз: победил «${p.options[win]}», банк ${total} разделён`:'Прогноз отменён, баллы вернул');
}
function refund(id){
  const h=db.history.find(x=>x.id===id);if(!h?.cost||h.done)return;
  atomic(()=>{pay(h.user,h.cost);h.done=true;h.text+=' (возвращено)';
  if(h.track){queue=queue.filter(t=>t.id!==h.track);if(current?.id===h.track)next();}
  save();});
}
let live=false;
setInterval(async()=>{
  if(!token)return;
  try{
    const [s]=await helix('streams?user_login='+channel);
    if(s&&s.id!==db.streamId){db.streamId=s.id;if(!db.streamNo||Date.now()-(db.lastLive||0)>db.settings.restart*60000)db.streamNo=(db.streamNo||0)+1;save();if(!status.startsWith('Подключён'))connect();setTimeout(()=>say('Бот на месте, стрим начался! '+c('help')),5000);}
    live=!!s;if(s)session(s);if(s){db.lastLive=Date.now();save();}
  }catch(e){console.log(e.message);}
},30000);
setInterval(()=>{if(db.game?.type==='raffle'&&Date.now()>db.game.ends)finish();send('game',{game:db.game});},1000);

// Статистика
function st(n){return user(n).st||(user(n).st={snap:{points:user(n).points,honest:user(n).points},first:Date.now(),msg:0,rep:0,ch:0,cmd:0,song:0,skip:0,rew:0,au:0,auSpent:0,auWin:0,pred:0,predWin:0,raf:0,rafWin:0,log:[]});}
function ev(n,field,text){if(field)bus.emit('viewer:event',n,field,1);const s=st(n);if(field)s[field]++;if(text){s.log.unshift({t:Date.now(),text});s.log.length=Math.min(s.log.length,200);}s.last=Date.now();}
const KEYS=['msg','rep','ch','cmd','rew','au','auSpent','auWin','pred','predWin','raf','rafWin','song','skip'];
function stats(){return Object.keys(db.users).map(name=>{const u=db.users[name],x=st(name),adj=x.adj||{},h={points:Math.max(0,u.points-(adj.points||0)),streak:u.streak||0},e={points:u.points,streak:(u.streak||0)+(u.adj||0)};
  for(const k of KEYS){h[k]=x[k];e[k]=x[k]+(adj[k]||0);}
  return{name,days:x.days||{},watch:x.watch||0,ach:u.ach||[],roles:(u.roles||[]).filter(r=>!r.until||r.until>Date.now()),style:x.style,h,e,lost:u.lost||0,log:x.log};});}
function fix(d){if(!KEYS.includes(d.key)||!db.users[d.name])return;const x=st(d.name);x.adj=x.adj||{};x.adj[d.key]=Math.max(0,+d.set||0)-x[d.key];ev(d.name,null,`Стример исправил «${d.key}» на ${d.set}`);save();}
function streak(d){const u=user(d.name),h=u.streak||0;
  if(d.restore){u.adj=(u.adj||0)+(u.lost||0);u.lost=0;}
  else u.adj=Math.max(0,d.set!==undefined?+d.set||0:h+(u.adj||0)+(+d.add||0))-h;
  log(`${d.name}: серия изменена, теперь ${h+u.adj}`);save();}
setInterval(save,30000);

// Вход через Twitch
const LEGACY_IMPLICIT=false; // включать только для отладки, пока новый вход не проверен на настоящем аккаунте
let loginState='';
const clientId=()=>cfg.clientId||require('./package.json').twitchClientId||'';
function loginStart(d){
  if(d.clientId){cfg.clientId=String(d.clientId).trim();store.write(CFG,cfg);}
  if(!clientId())return 'Впиши Client ID (один раз) и нажми ещё раз';
  if(d.channel!==undefined)cfg.channel=String(d.channel);
  loginState=require('crypto').randomBytes(16).toString('hex');
  const url='https://id.twitch.tv/oauth2/authorize?'+new URLSearchParams({response_type:'token',client_id:clientId(),redirect_uri:'http://localhost:'+PORT,scope:'chat:read chat:edit moderator:read:chatters channel:manage:broadcast',state:loginState,force_verify:'true'});
  require('child_process').execFile('rundll32',['url.dll,FileProtocolHandler',url],e=>e&&console.log(e.message));
  return 'Открыл Twitch в браузере: нажми там «Разрешить»';
}
async function loginEnd(d){
  if(!loginState||d.state!==loginState)return 'Вход устарел: нажми «Войти через Twitch» ещё раз';
  loginState='';
  const r=await fetch('https://id.twitch.tv/oauth2/validate',{headers:{Authorization:'OAuth '+d.token}});
  if(!r.ok)return 'Twitch не принял вход, попробуй ещё раз';
  const {login}=await r.json();
  cfg={...cfg,channel:cfg.channel||login,botName:login,token:d.token};
  store.write(CFG,cfg);connect();
  return 'Готово! Бот подключён как '+login+'. Эту вкладку можно закрыть.';
}

// Модераторы: права и ссылка
const DEFP={obs:false,stop:false,chat:true,rewards:true,widgets:true,rename:true,off:true,own:true,skip:true,black:true,volume:false,auction:false,raffle:false,pred:true,give:false,take:false,refund:true,series:false,fix:false,prices:false};
db.perms2={...DEFP,...db.perms2};
const mods={};let tunnel=null,link='';
function filterMod(d,who){
  const p=db.perms2,n=Number(d.give?.n),kind=d.game?.start||db.game?.type;
  const allow={chat:p.chat,rewards:p.rewards,widgets:p.widgets,test:p.rewards||p.widgets,commands:p.rename,off:p.off,own:p.own,lists:p.own,stopStream:p.stop,obsDo:p.obs,play:p.skip,fxVol:p.rewards||p.widgets,drop2:p.rewards||p.widgets,fxClear:p.rewards||p.widgets,fxOff:p.rewards||p.widgets,skip:p.skip,drop:p.skip,pause:p.skip,rate:p.skip,ban:p.black,black:p.black,
    game:kind==='raffle'?p.raffle:p.auction,lot:p.auction,timer:kind==='raffle'?p.raffle:p.auction,spin:p.raffle,pred:p.pred,give:n>0?p.give:p.take,refund:p.refund,streak:p.series,fix:p.fix,ended:false};
  if(d.settings){const x=d.settings,keep={};
    if(p.volume)keep.volume=x.volume;
    if(p.rewards||p.widgets){keep.screenW=x.screenW;keep.screenH=x.screenH;}
    d.settings=p.prices?{...x,volume:keep.volume}:keep;allow.settings=true;}
  for(const k in d)if(!allow[k])delete d[k];
  const done=['give','refund','streak','fix','skip','ban','game','pred'].filter(k=>d[k]);
  if(done.length)log(`Модер ${who}: ${done.join(', ')}`);
}
async function share(){
  if(!cfg.modPass)return 'Сначала задай пароль';
  if(tunnel)return 'Ссылка уже создаётся или работает';
  if(cfg.ngrok)return shareNgrok();
  const exe=path.join(DIR,'cloudflared.exe');
  if(!fs.existsSync(exe)){
    const r=await fetch('https://github.com/cloudflare/cloudflared/releases/download/2024.12.2/cloudflared-windows-amd64.exe');
    if(!r.ok)return 'Не удалось получить модуль связи';
    fs.writeFileSync(exe,Buffer.from(await r.arrayBuffer()));
  }
  tunnel=require('child_process').spawn(exe,['tunnel','--no-autoupdate','--protocol','http2','--url','http://127.0.0.1:3001'],{windowsHide:true});
  let found='',out='';link='Подключаюсь, подожди…';
  const timer=setTimeout(()=>{if(!link.startsWith('https')){link='Не получилось: '+(out.match(/ERR (.*)/)?.[1]||'нет связи с Cloudflare').slice(0,160);tunnel?.kill();}},45000);
  tunnel.stderr.on('data',c=>{out=(out+c).slice(-4000);found=out.match(/https:\/\/(?!api\.)[\w-]+\.trycloudflare\.com/)?.[0]||found;
    if(found&&out.includes('Registered tunnel connection')){link=found;clearTimeout(timer);}});
  tunnel.on('error',e=>{console.log(e.message);tunnel=null;});tunnel.on('exit',()=>{tunnel=null;clearTimeout(timer);if(!link.startsWith('Не'))link='';});
  return 'Ссылка появится ниже через несколько секунд';
}
const unshare=()=>{tunnel?.kill();return 'Ссылка отключена';};
process.on('exit',unshare);

// Постоянная ссылка через ngrok; включается сама при запуске
async function shareNgrok(){
  const run=require('child_process'),exe=path.join(DIR,'ngrok.exe'),{token:key,domain}=cfg.ngrok;
  if(!fs.existsSync(exe)){
    const r=await fetch('https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-windows-amd64.zip');
    if(!r.ok)return 'Не удалось получить модуль связи';
    fs.writeFileSync(exe+'.zip',Buffer.from(await r.arrayBuffer()));
    run.execFileSync('tar',['-xf',exe+'.zip','-C',DIR]);
  }
  try{run.execFileSync('taskkill',['/f','/im','ngrok.exe'],{stdio:'ignore'});}catch{}
  let out='';link='Подключаюсь, подожди…';
  tunnel=run.spawn(exe,['http','--url='+domain,'--log=stdout','127.0.0.1:3001'],{windowsHide:true,env:{...process.env,NGROK_AUTHTOKEN:key}});
  tunnel.stdout.on('data',c=>{out=(out+c).slice(-4000);if(out.includes('started tunnel'))link='https://'+domain;});
  tunnel.on('error',e=>{link='Не получилось: '+e.message;tunnel=null;});
  tunnel.on('exit',()=>{tunnel=null;link='Не получилось: '+(out.match(/ERR_NGROK_\d+/)?.[0]||'связь прервалась');});
  return 'Ссылка появится ниже';
}
const autoShare=on=>{cfg.share=on;store.write(CFG,cfg);};
if(cfg.share)setTimeout(()=>share().catch(e=>console.log(e.message)),1000);

// Шаблоны: {count} {user} {ник} и свои списки
function fill(text,name,args,key){
  db.counts=db.counts||{};
  if(/\{(count|сч[её]тчик)\}/i.test(text))db.counts[key]=(db.counts[key]||0)+1;
  return String(text).replace(/\{([^{}]+)\}/g,(all,w)=>{
    const k=w.trim().toLowerCase();
    if(k==='count'||/^сч[её]тчик$/.test(k))return db.counts[key];
    if(k==='ник')return name;
    if(k==='user'){const near=[...active].filter(([n,t])=>n!==name&&Date.now()-t<30*60000).map(x=>x[0]);return args[0]?.replace('@','')||near[Math.random()*near.length|0]||name;}
    const list=(db.lists||[]).find(l=>l.name.toLowerCase()===k);if(!list)return all;
    const items=list.items.split('\n').map(x=>{const [t,v]=x.split('|');return[t.trim(),v===undefined?10:Math.max(0,+v||0)];}).filter(x=>x[0]);
    let r=Math.random()*items.reduce((s,x)=>s+x[1],0);return items.find(x=>(r-=x[1])<0)?.[0]||'';
  }).slice(0,450);
}
function runOwn(o,name,args,boss){
  const key='cmd:'+o.name.toLowerCase();
  const text=o.list&&!o.reply.includes('{список}')?o.reply+' {список}':o.reply;
  db.lists=[...(db.lists||[]).filter(l=>l.name!=='список'),{name:'список',items:o.list||''}];
  if(text.trim())say(fill(text,name,args,key));save();
  trigger('команда !'+o.name.toLowerCase().replace(/^!+/,''));
}

// Присутствие в чате: серии и чистка списка
async function chatters(){const [b]=await helix('users?login='+channel);return (await helix(`chat/chatters?first=1000&broadcaster_id=${b.id}&moderator_id=ME`)).map(x=>x.user_login);}
let presence={};
setInterval(async()=>{
  if(!live){presence={};return;}
  try{
    const here=await chatters(),next={},bot=cfg.botName.trim().toLowerCase(),no=db.streamNo;
    for(const n of here){
      if(n===channel||n===bot)continue;
      next[n]=(presence[n]||0)+1;const x=st(n);x.watch=(x.watch||0)+1;if(db.sessions?.length)seat(n).w++;
      const u=user(n);
      if(u.seen===no||next[n]<db.settings.streakMinutes)continue;
      if(!(Date.now()-active.get(n)<3*3600000))continue; // серия только тем, кто писал в твоём чате
      if(u.seen!==no-1&&u.streak){u.lost=u.streak+(u.adj||0);u.streak=0;u.adj=0;}
      u.streak=(u.streak||0)+1;u.seen=no;const total=u.streak+(u.adj||0),bonus=db.settings.streak*Math.min(total,10);u.points+=bonus;ev(n,null,`Серия: ${total}, +${bonus}`);
      if(on('streakmsg'))say(`🔥🔥🔥 ${n.toUpperCase()} — СЕРИЯ ${total} СТРИМОВ! +${bonus} 🔥🔥🔥`);
    }
    presence=next;save();
  }catch(e){console.log('Присутствие:',e.message);}
},60000);
async function clean(){
  let here;try{here=new Set(await chatters());}catch(e){return 'Twitch не отдал список чата, ничего не менял: '+e.message;}
  const gone=Object.keys(db.users).filter(n=>n!==channel&&!here.has(n)&&!db.game?.bets?.some(b=>b[0]===n)&&!db.pred?.bets[n]);
  db.archive=db.archive||{};for(const n of gone){db.archive[n]=db.users[n];delete db.users[n];}
  save();return `Скрыто: ${gone.length}. Они вернутся со своими баллами, когда появятся снова`;
}
db.own.forEach(o=>{if(o.type==='raffle'||o.type==='pred'){o.gone=true;return;}
  const l=!o.list&&(db.lists||[]).find(l=>o.reply.includes('{'+l.name+'}'));if(l){o.list=l.items;o.reply=o.reply.replace('{'+l.name+'}','{список}');}});
db.own=db.own.filter(o=>!o.gone);

// Очередь и озвучка чата (голоса Windows)
function drop(id){const h=db.history.find(x=>x.track===id);if(h)refund(h.id);queue=queue.filter(t=>t.id!==id);sync();}
// Ссылки других сервисов: берём название и ищем на YouTube
const info=new Map(); // ссылка -> сервис и обложка
async function linkTitle(text){
  const r=await music.title(text);if(r.source)info.set(text,{source:r.source,cover:r.cover});return r.title;
}

// История стримов
function session(s){
  db.sessions=db.sessions||[];let x=db.sessions.at(-1);
  if(!x||x.no!==db.streamNo){x={no:db.streamNo,start:Date.parse(s.started_at),sum:0,n:0,peak:0,msg:0};db.sessions.push(x);if(db.sessions.length>300)db.sessions.shift();}
  Object.assign(x,{end:Date.now(),title:s.title,game:s.game_name,sum:x.sum+s.viewer_count,n:x.n+1,peak:Math.max(x.peak,s.viewer_count)});
  if(x.n%4===1)(x.samples=x.samples||[]).push(s.viewer_count);
}
fs.rm(path.join(DIR,'silero'),{recursive:true,force:true},()=>{});fs.rm(path.join(DIR,'silero.py'),{force:true},()=>{});
function seat(n){const x=db.sessions.at(-1);x.v=x.v||{};return x.v[n]||(x.v[n]={m:0,w:0});}

// OBS, запрещённые категории, автокатегория
db.live={obsPass:'',rules:'',auto:false,games:'gta5.exe = Grand Theft Auto V\nterraria.exe = Terraria',...db.live};
const obsUrl=(h=db.live.obsHost,p=db.live.obsPort)=>`ws://${h||'127.0.0.1'}:${p||4455}`;
let obsSocket=null;
function obsTest(d){
  const host=String(d.host||'127.0.0.1').trim(),port=Number(d.port||4455),password=String(d.password||'').trim()||db.live.obsPass||'';
  if(!/^[a-zA-Z0-9.-]{1,100}$/.test(host))return Promise.resolve('❌ Адрес написан неверно. Пример: 127.0.0.1');
  if(!Number.isInteger(port)||port<1||port>65535)return Promise.resolve('❌ Порт это число, обычно 4455');
  return new Promise(done=>{
    let ws,timer;const end=text=>{clearTimeout(timer);ws?.terminate();done(text);};
    try{const WS=require(require.resolve('ws',{paths:[path.dirname(process.env.TMI||require.resolve('tmi.js'))]}));ws=new WS(obsUrl(host,port));}catch(e){store.log('проверка OBS',e);return end('❌ Не получилось начать проверку, подробности в журнале ошибок');}
    const hash=t=>require('crypto').createHash('sha256').update(t).digest('base64');
    timer=setTimeout(()=>end('❌ OBS не отвечает. Проверь адрес и что брандмауэр не блокирует OBS.'),5000);
    ws.on('error',()=>end('❌ Не удалось подключиться. Открой OBS, включи сервер WebSocket и проверь порт.'));
    ws.on('close',code=>end(code===4009?'❌ Пароль не подходит. Скопируй его из OBS ещё раз.':`❌ OBS закрыл соединение (код ${code})`));
    ws.on('message',m=>{const {op,d:x}=JSON.parse(m),a=x.authentication;
      if(op===0){if(a&&!password)return end('❌ OBS просит пароль, а он не указан.');ws.send(JSON.stringify({op:1,d:{rpcVersion:1,...(a&&{authentication:hash(hash(password+a.salt)+a.challenge)})}}));}
      if(op===2){Object.assign(db.live,{obsHost:host,obsPort:port,obsPass:password});save();flush();obsSocket?.terminate();end('✅ Подключение есть. Настройки сохранены.');}});
  });
}
// Пароль берётся из настроек OBS на этом компьютере только по нажатию кнопки и на экран не выводится
async function obsAuto(){
  let c;try{c=JSON.parse(fs.readFileSync(path.join(process.env.APPDATA||'','obs-studio','plugin_config','obs-websocket','config.json'),'utf8').replace(/^\uFEFF/,''));}
  catch{return '❌ Настройки OBS на этом компьютере не найдены. Открой OBS, включи сервер WebSocket и впиши пароль вручную.';}
  if(c.server_enabled===false)return '⚠️ В OBS выключен сервер WebSocket: «Сервис» → «Настройки сервера WebSocket» → «Включить», затем нажми кнопку ещё раз.';
  return obsTest({host:'127.0.0.1',port:c.server_port,password:c.server_password});
}
async function obs(requestType,requestData){
  if(!on('obs'))throw new Error('OBS выключен в функциях');
  const WS=require(require.resolve('ws',{paths:[path.dirname(process.env.TMI||require.resolve('tmi.js'))]})),crypto=require('crypto');
  const hash=t=>crypto.createHash('sha256').update(t).digest('base64');
  return new Promise((ok,no)=>{
    const ws=new WS(obsUrl()),end=(f,v)=>{clearTimeout(t);ws.terminate();f(v);},t=setTimeout(()=>end(no,new Error('OBS не отвечает')),5000);
    ws.on('error',()=>end(no,new Error('OBS недоступен: включи WebSocket-сервер')));
    ws.on('close',code=>end(no,new Error(code!==4009?'OBS закрыл соединение (код '+code+')':db.live.obsPass?'Пароль OBS не подходит: скопируй его из OBS заново':'Пароль OBS не сохранён: впиши его в поле выше')));
    ws.on('message',m=>{const {op,d}=JSON.parse(m),a=d.authentication;
      if(op===0)ws.send(JSON.stringify({op:1,d:{rpcVersion:1,...(a&&{authentication:hash(hash(db.live.obsPass+a.salt)+a.challenge)})}}));
      if(op===2)ws.send(JSON.stringify({op:6,d:{requestType,requestData,requestId:'1'}}));
      if(op===7)d.requestStatus.result?end(ok,d.responseData||{}):end(no,new Error(d.requestStatus.comment||'OBS отказал'));});
  });
}
let category='';
// Строка правила: Категория | стоп / сцена Название / награда Название / чат Текст
async function onCategory(name){
  if(!name||name===category)return;category=name;
  for(const line of db.live.rules.split('\n')){
    const [cat,act='']=line.split('|').map(x=>x.trim());
    if(cat.toLowerCase()!==name.toLowerCase())continue;
    const [verb,...rest]=act.split(' '),arg=rest.join(' '),v=verb.toLowerCase();
    log(`Запрещённая категория «${name}»: ${act}`);save();
    try{
      if(v==='стоп')await obs('StopStream');
      if(v==='сцена')await obs('SetCurrentProgramScene',{sceneName:arg});
      if(v==='награда'){const r=find(arg);if(r)send('alert',{by:'Бот',reward:r});}
      if(v==='чат')say(arg);
      if(v==='источник'){const state=rest.pop(),name=rest.join(' '),sc=(await obs('GetCurrentProgramScene')).currentProgramSceneName;
        const i=(await obs('GetSceneItemList',{sceneName:sc})).sceneItems.find(i=>i.sourceName===name);
        if(i)await obs('SetSceneItemEnabled',{sceneName:sc,sceneItemId:i.sceneItemId,sceneItemEnabled:state==='показать'});}
    }catch(e){log('Не получилось: '+e.message);}
  }
}
const sh=(exe,args)=>new Promise(ok=>require('child_process').execFile(exe,args,{windowsHide:true},(e,o)=>ok(e?'':String(o))));
async function runningGame(){
  const tasks=(await sh('tasklist',['/fo','csv','/nh'])).toLowerCase();
  for(const l of db.live.games.split('\n')){const [exe,name]=l.split('=').map(x=>x?.trim());if(exe&&name&&tasks.includes(`"${exe.toLowerCase()}"`))return name;}
  const id=parseInt((await sh('reg',['query','HKCU\\Software\\Valve\\Steam','/v','RunningAppID'])).match(/0x[0-9a-f]+/i)?.[0],16);
  if(id)return (await(await fetch('https://store.steampowered.com/api/appdetails?filters=basic&appids='+id)).json())[id]?.data?.name;
}
async function setCategory(name,exact){
  const auth=await(await fetch('https://id.twitch.tv/oauth2/validate',{headers:{Authorization:'OAuth '+token}})).json();
  const game=(await helix('games?name='+encodeURIComponent(name)))[0]||(!exact&&(await helix('search/categories?first=1&query='+encodeURIComponent(name)))[0]);
  const [b]=await helix('users?login='+channel);if(!game||!b)return false;
  const r=await fetch('https://api.twitch.tv/helix/channels?broadcaster_id='+b.id,{method:'PATCH',headers:{Authorization:'Bearer '+token,'Client-Id':auth.client_id,'Content-Type':'application/json'},body:JSON.stringify({game_id:game.id})});
  if(r.status===401)twitch.refresh(); // следующая попытка пойдёт с новым токеном
  if(!r.ok)throw new Error('Twitch не дал сменить категорию, попробуй ещё раз через минуту');
  log('Категория: '+game.name);save();await onCategory(game.name);return true;
}
let lastGame='',autoStatus='';
setInterval(async()=>{
  if(!token)return;
  try{
    if(db.live.auto){const g=await runningGame();if(g){if(g!==lastGame&&await setCategory(g))lastGame=g;autoStatus='Вижу игру: '+g;}
      else{autoStatus='Игру не вижу';for(const n of await frontApp()){if(n===lastGame)break;if(await setCategory(n,true)){lastGame=n;break;}}if(lastGame)autoStatus='Последняя игра: '+lastGame;}}
    if(live){const [s]=await helix('streams?user_login='+channel);await onCategory(s?.game_name);}else category='';
  }catch(e){autoStatus=e.message;}
},15000);

// Статистика по дням и категориям; кого не показывать
const dayKey=(t=Date.now())=>new Date(t-new Date(t).getTimezoneOffset()*60000).toISOString().slice(0,10);
const hidden=n=>n===channel||n===cfg.botName.trim().toLowerCase()||db.users[n]?.mod||String(db.live.hide||'').toLowerCase().split(/[\s,@]+/).some(h=>h===n||h===db.users[n]?.st?.dn?.toLowerCase());
function collect(){
  for(const n in db.users){
    const u=db.users[n],x=st(n),adj=x.adj?.points||0,now={points:u.points,honest:u.points-adj};
    for(const k of KEYS)now[k]=x[k]||0;
    if(x.snap){const d={};for(const k in now)if(now[k]!==x.snap[k])d[k]=now[k]-(x.snap[k]||0);
      if(Object.keys(d).length){x.daily=x.daily||{};const b=x.daily[dayKey()+'|'+category]||(x.daily[dayKey()+'|'+category]={});for(const k in d)b[k]=(b[k]||0)+d[k];}}
    x.snap=now;
  }
}
collect();setInterval(collect,15000);
function statsFor(query){
  collect();
  const q=new URLSearchParams(query),days=+q.get('days')||0,cat=q.get('cat')||'',from=days?dayKey(Date.now()-(days-1)*864e5):'';
  const list=stats().filter(u=>!hidden(u.name));
  if(!days&&!cat)return list;
  return list.map(u=>{const sum={};for(const [key,b] of Object.entries(db.users[u.name].st.daily||{})){const [day,game]=key.split('|');if(day>=from&&(!cat||game===cat))for(const k in b)sum[k]=(sum[k]||0)+b[k];}
    for(const side of ['h','e']){const v=u[side];for(const k of KEYS)v[k]=sum[k]||0;v.points=(side==='h'?sum.honest:sum.points)||0;}return u;});
}
const cats=()=>[...new Set(Object.values(db.users).flatMap(u=>Object.keys(u.st?.daily||{}).map(k=>k.split('|')[1])).filter(Boolean))];

// Игра в активном окне
async function frontApp(){
  const out=await sh('powershell',['-NoProfile','-Command',`Add-Type 'using System;using System.Runtime.InteropServices;public class W{[DllImport("user32.dll")]public static extern IntPtr GetForegroundWindow();[DllImport("user32.dll")]public static extern int GetWindowThreadProcessId(IntPtr h,out int p);}';$i=0;[void][W]::GetWindowThreadProcessId([W]::GetForegroundWindow(),[ref]$i);$p=Get-Process -Id $i;@($p.ProcessName,$p.Product,$p.Description,$p.MainWindowTitle,$p.Path)|%{"$_"}`]);
  const [proc='',product,desc,title,file='']=out.split(/\r?\n/).map(x=>x.replace(/[™®©]/g,'').trim());
  if(!proc||/^(chrome|msedge|firefox|opera|browser|obs64|discord|telegram|spotify|explorer|steam|steamwebhelper|twitchbot|code)$/i.test(proc))return [];
  const folder=file.match(/\\(?:common|Epic Games|Riot Games|XboxGames|Games|GOG Galaxy\\Games|games)\\([^\\]+)/i)?.[1];
  return [...new Set([product,desc,title,folder].filter(Boolean))];
}

// Прямой эфир без задержки: обмен приглашениями WebRTC
const rtcWait=new Map();
function rtc(req,res){
  let body='';req.on('data',c=>{body+=c;if(body.length>2e5)req.destroy();});
  req.on('end',()=>{try{
    const d=JSON.parse(body);
    if(d.answer){if(req.mod){res.writeHead(403);return res.end();}rtcWait.get(d.id)?.end(d.answer);rtcWait.delete(d.id);return res.end('ok');}
    const id=require('crypto').randomUUID();rtcWait.set(id,res);obs('StartVirtualCam').catch(()=>{});
    send('rtc',{id,offer:String(d.offer)});setTimeout(()=>{if(rtcWait.delete(id)){res.writeHead(504);res.end();}},15000);
  }catch(e){store.log('панель',e);res.writeHead(400);res.end('Не получилось, подробности в журнале ошибок');}});
}

// OBS: сцены, источники, триггеры; счётчик зрителей
async function obsTree(scene){
  const l=await obs('GetSceneList'),sel=scene||l.currentProgramSceneName;
  const items=await Promise.all((await obs('GetSceneItemList',{sceneName:sel})).sceneItems.map(async i=>{const x={id:i.sceneItemId,name:i.sourceName,on:i.sceneItemEnabled};
    try{x.muted=(await obs('GetInputMute',{inputName:x.name})).inputMuted;x.vol=Math.round((await obs('GetInputVolume',{inputName:x.name})).inputVolumeMul*100);}catch{}return x;}));
  return {current:l.currentProgramSceneName,scene:sel,scenes:l.scenes.map(s=>s.sceneName).reverse(),items:items.reverse()};
}
function obsDo(d){
  if(d.type==='scene')return obs('SetCurrentProgramScene',{sceneName:d.scene});
  if(d.type==='item')return obs('SetSceneItemEnabled',{sceneName:d.scene,sceneItemId:d.id,sceneItemEnabled:!!d.on});
  if(d.type==='mute')return obs('ToggleInputMute',{inputName:d.name});
  return obs('SetInputVolume',{inputName:d.name,inputVolumeMul:Math.max(0,Math.min(1,d.value/100))});
}
const fired={};let obsState='Нет связи с OBS: открой «Мастер подключения OBS»',obsLast='';
const sleep=sec=>new Promise(r=>setTimeout(r,Math.min(3600,Math.max(0,+sec||0))*1000));
async function act(cmd){
  const [verb,...rest]=String(cmd).split(' '),v=verb.toLowerCase(),arg=rest.join(' ');
  if(v==='задержка')await sleep(arg);
  if(v==='чат')say(arg);
  if(v==='сцена')await obs('SetCurrentProgramScene',{sceneName:arg});
  if(v==='награда'){const r=find(arg);if(r){send('alert',{by:'Бот',reward:r});await sleep(+r.duration||6);}}
  if(v==='источник'){const state=rest.pop(),name=rest.join(' '),sc=(await obs('GetCurrentProgramScene')).currentProgramSceneName;
    const i=(await obs('GetSceneItemList',{sceneName:sc})).sceneItems.find(i=>i.sourceName===name);
    if(i)await obs('SetSceneItemEnabled',{sceneName:sc,sceneItemId:i.sceneItemId,sceneItemEnabled:state==='показать'});}
  if(v==='виджет'){const state=rest.pop()?.toLowerCase(),w=db.widgets.find(w=>w.name.toLowerCase()===rest.join(' ').toLowerCase());
    if(w){w.on=state==='вкл'?true:state==='выкл'?false:!w.on;save();sync();}}
}
async function trigger(event){
  const g=db.live.graph||{nodes:[],links:[]};
  const starts=g.nodes.filter(n=>n.when&&String(n.cmd).toLowerCase()===event.toLowerCase()&&g.links.some(l=>l[0]===n.id));
  obsLast=`Последнее событие: ${event}. ${starts.length?'Выполняю цепочку':'Для него нет связанных действий'}`;
  const run=async(id,seen)=>Promise.all(g.links.filter(l=>l[0]===id).map(async([,to])=>{
    const n=g.nodes.find(n=>n.id===to);if(!n||seen.includes(to))return;
    try{await act(n.cmd);}catch(e){log('Действие OBS: '+e.message);save();return;}
    await run(to,[...seen,to]);
  }));
  for(const n of starts){if(Date.now()-fired[n.id]<2000)continue;fired[n.id]=Date.now();run(n.id,[n.id]);}
}
function obsListen(){
  let ws;obsSocket=null;const again=()=>setTimeout(obsListen,10000);
  try{const WS=require(require.resolve('ws',{paths:[path.dirname(process.env.TMI||require.resolve('tmi.js'))]}));ws=new WS(obsUrl());}catch{return;}
  const hash=t=>require('crypto').createHash('sha256').update(t).digest('base64');
  obsSocket=ws;
  ws.on('error',()=>{});ws.on('close',()=>{obsState='Нет связи с OBS: открой «Мастер подключения OBS»';again();});
  ws.on('message',async m=>{const {op,d}=JSON.parse(m),a=d.authentication;
    if(op===0)ws.send(JSON.stringify({op:1,d:{rpcVersion:1,...(a&&{authentication:hash(hash((db.live.obsPass||'')+a.salt)+a.challenge)})}}));
    if(op===2)obsState='Связь с OBS есть';
    if(op!==5)return;const e=d.eventData;
    if(d.eventType==='CurrentProgramSceneChanged')trigger('сцена '+e.sceneName);
    if(d.eventType==='StreamStateChanged'&&/STARTED|STOPPED/.test(e.outputState))trigger(e.outputActive?'стрим начался':'стрим закончился');
    if(d.eventType==='SceneItemEnableStateChanged'){try{const i=(await obs('GetSceneItemList',{sceneName:e.sceneName})).sceneItems.find(i=>i.sceneItemId===e.sceneItemId);if(i)trigger(`источник ${i.sourceName} ${e.sceneItemEnabled?'показан':'скрыт'}`);}catch{}}
  });
}
obsListen();
let viewers=0;
setInterval(async()=>{if(!token)return;try{const [s]=await helix('streams?user_login='+channel);viewers=s?.viewer_count||0;send('viewers',{n:viewers});}catch{}},5000);

// Графики по дням: весь чат и каждый зритель
function series(cat){
  collect();const all={},users={};
  for(const name in db.users){
    if(hidden(name))continue;const x=st(name),mine=users[name]={};
    const add=(day,k,v)=>{for(const t of [all,mine]){const d=t[day]||(t[day]={});d[k]=(d[k]||0)+v;}};
    for(const [key,b] of Object.entries(x.daily||{})){const [day,game]=key.split('|');if(!cat||game===cat)for(const k in b)add(day,k==='honest'?'hpoints':k,b[k]);}
    if(!cat)for(const l of x.log)if(l.text.startsWith('Серия:'))add(dayKey(l.t),'streak',1);
  }
  return {all,users};
}
function style(x,msg){const s=x.style||(x.style={n:0,q:0,ex:0,caps:0,lol:0,emo:0,len:0});s.n++;s.len+=msg.length;
  if(msg.includes('?'))s.q++;if(msg.includes('!')&&!msg.startsWith('!'))s.ex++;if(msg.length>4&&msg===msg.toUpperCase()&&/[A-ZА-ЯЁ]/.test(msg))s.caps++;
  if(/(ах|хах|хех|ору|lol|kek|лол|кек|\)\)|😂|🤣)/i.test(msg))s.lol++;if(/\p{Extended_Pictographic}/u.test(msg))s.emo++;}

// Жанры заказанных треков (по каталогу iTunes), по одному раз в 4 секунды
setInterval(async()=>{
  for(const u of Object.values(db.users)){
    const l=u.st?.log?.find(l=>l.g===undefined&&l.text.startsWith('Трек: '));if(!l)continue;
    const term=l.text.slice(6).replace(/\(.*?\)|\[.*?\]|official|video|audio|clip|клип|lyrics/gi,' ').replace(/[-–—|"«»]/g,' ').replace(/\s+/g,' ').trim();
    try{const r=await fetch('https://itunes.apple.com/search?media=music&entity=song&limit=1&country=ru&term='+encodeURIComponent(term));
      if(r.ok){l.g=(await r.json()).results?.[0]?.primaryGenreName||'';save();}}catch{}
    return;
  }
},4000);

// Роли, достижения, кулдауны, горячие клавиши
db.roles=db.roles||[{name:'Диджей',skip:true,volume:true,free:false,nocd:true}];db.ach=db.ach||[];db.cd=db.cd||[];db.keys=db.keys||[];
const has=(n,p)=>(db.users[n]?.roles||[]).some(r=>(!r.until||r.until>Date.now())&&db.roles.find(x=>x.name===r.name)?.[p]);
const free=n=>n===(channel||'стример')||has(n,'free'),used={};
function cooling(id,sec,n){
  if(!sec||n===channel||has(n,'nocd'))return false;
  const left=(used[id]||0)+sec*1000-Date.now();
  if(left>0){say(`@${n}, подожди ещё ${Math.ceil(left/1000)} с`);return true;}
  used[id]=Date.now();return false;
}
const cdFor=word=>+db.cd.find(x=>variants(word).includes('!'+String(x.cmd).toLowerCase().replace(/^!+/,'')))?.sec||0;
function grant(d){
  const n=String(d.name||'').trim().replace('@','').toLowerCase();if(!n||!d.role)return;
  const u=user(n);u.roles=(u.roles||[]).filter(r=>r.name!==d.role);
  if(!d.remove){u.roles.push({name:d.role,until:+d.minutes>0?Date.now()+d.minutes*60000:0});say(`🎖 ${n} получает роль «${d.role}»${+d.minutes>0?` на ${d.minutes} мин`:''}`);}
  save();
}
setInterval(()=>{
  let said=0;
  for(const [n,u] of Object.entries(db.users)){
    if(hidden(n))continue;
    for(const a of db.ach){
      if(!a.name||!(+a.goal>0)||u.ach?.includes(a.name))continue;
      const v=a.metric==='points'?u.points:a.metric==='streak'?(u.streak||0)+(u.adj||0):st(n)[a.metric]||0;
      if(v<+a.goal)continue;
      (u.ach=u.ach||[]).push(a.name);u.points+=+a.bonus||0;ev(n,null,`Достижение «${a.name}»`);save();
      if(!a.hidden&&said++<3)say(`🏅 ${n} открывает достижение «${a.name}»${+a.bonus?` +${a.bonus}`:''}`);
    }
  }
},10000);
let keyError='';
function bindKeys(){
  let gs;try{gs=require('electron').globalShortcut;}catch{return;}if(!gs)return;
  gs.unregisterAll();keyError='';
  for(const k of db.keys){
    if(!k.key||!k.name)continue;
    const run=async()=>{try{
      if(k.type==='scene')return await obsDo({type:'scene',scene:k.name});
      if(k.type==='mute')return await obsDo({type:'mute',name:k.name});
      const t=await obsTree(),i=t.items.find(i=>i.name===k.name);if(i)await obsDo({type:'item',scene:t.scene,id:i.id,on:!i.on});
    }catch(e){log('Клавиша: '+e.message);save();}};
    try{if(!gs.register(k.key,run))keyError+=`Клавиша ${k.key} занята. `;}catch{keyError+=`Не понял клавишу ${k.key}. `;}
  }
}
bindKeys();

// Трек из приложения, без сообщений в чат
async function addTrack(text,now){
  try{
    let id=text.match(/(?:youtu\.be\/|[?&]v=|shorts\/)([\w-]{11})/)?.[1];
    if(!id)id=await search(await linkTitle(text));
    const r=id&&await fetch('https://www.youtube.com/oembed?format=json&url=https://youtu.be/'+id);
    if(!r?.ok)return 'Трек не нашёлся или недоступен';
    const title=(await r.json()).title;
    if(banned(id,title))return 'Этот трек в чёрном списке';
    const t={id:nextId++,video:id,title,by:'стример',price:0,quiet:true,...info.get(text)};
    now?queue.unshift(t):queue.push(t);
    if(now||!current)next();else sync();
    return (now?'Играет: ':'В очереди: ')+mask(title);
  }catch{return 'Не получилось найти трек';}
}

// Почему трек пропущен
const badWords=(id,title)=>db.black.filter(w=>w===id||title.toLowerCase().includes(w.toLowerCase()));
const skips=[];
function why(track,reason,words){
  skips.unshift({time:Date.now(),title:track.title,by:track.by,reason:reason+(words?': '+words.join(', '):'')});skips.length=Math.min(skips.length,20);
  log(`Пропущен «${track.title}»: ${skips[0].reason}`);say(`⏭ @${track.by}, трек пропущен: ${reason}`);save();
}
const PLAYER={2:'неверная ссылка',5:'плеер не смог воспроизвести',100:'видео удалено или закрыто',101:'автор запретил встраивать видео',150:'автор запретил встраивать видео'};
function checkQueue(){
  const bad=[current,...queue].filter(t=>t&&badWords(t.video,t.title).length);
  atomic(()=>{for(const t of bad){if(t.price){user(t.by).points+=t.price;const h=db.history.find(x=>x.track===t.id);if(h)h.done=true;}why(t,'запрещённые слова в названии',badWords(t.video,t.title));}
  queue=queue.filter(t=>!bad.includes(t));if(bad.includes(current))next();else sync();});
}

// Игры на баллы
db.fun={on:false,rtp:95,max:1000,...db.fun};
const hands={},played={};
const card=()=>[2,3,4,5,6,7,8,9,10,10,10,10,11][Math.random()*13|0];
const total=h=>{let s=h.reduce((a,b)=>a+b,0),aces=h.filter(x=>x===11).length;while(s>21&&aces--)s-=10;return s;};
function win(name,amount,text){user(name).points+=Math.floor(amount);ev(name,null,'Игра: '+text);save();say(`@${name} ${text}. Баллы: ${user(name).points}`);}
function stand(name){
  const g=hands[name];if(!g)return;delete hands[name];
  const me=total(g.me);while(total(g.dealer)<17)g.dealer.push(card());const d=total(g.dealer),k=db.fun.rtp/100;
  const pay=me>21?0:d>21||me>d?g.bet+g.bet*k:me===d?g.bet:0;
  win(name,pay,`21: у тебя ${me}, у дилера ${d}. ${pay>g.bet?'Победа +'+Math.floor(pay-g.bet):pay?'Ничья':'Проигрыш −'+g.bet}`);
}
function casino(name,typed,args){
  const is=(...w)=>w.some(x=>typed.includes(x)),f=db.fun,k=f.rtp/100,u=user(name);
  if(is('!игры','!шансы')){if(f.on)say(`Игры: !21 ставка (!ещё, !хватит), !ракетка ставка икс, !монетка ставка, !слоты ставка. Возврат ${f.rtp}%, ставка до ${f.max}`);return f.on;}
  if(is('!ещё','!еще')&&hands[name]){const g=hands[name];g.me.push(card());if(total(g.me)>=21)stand(name);else say(`@${name}: у тебя ${total(g.me)}. !ещё или !хватит`);return true;}
  if(is('!хватит')&&hands[name]){stand(name);return true;}
  const game=is('!21','!блэкджек')?'21':is('!ракетка')?'rocket':is('!монетка')?'coin':is('!слоты')?'slots':null;
  if(!game||!f.on)return false;
  const bet=Math.floor(+args[0]);
  if(!(bet>0)||bet>f.max||bet>u.points){say(`@${name}, ставка от 1 до ${Math.min(f.max,u.points)}`);return true;}
  if(hands[name]){say(`@${name}, сначала закончи партию: !ещё или !хватит`);return true;}
  if(Date.now()-(played[name]||0)<10000)return true;played[name]=Date.now();bus.emit('viewer:event',name,'games',1);
  const x=+String(args[1]||2).replace(',','.');
  if(game==='rocket'&&!(x>=1.1&&x<=50)){say(`@${name}, пиши: !ракетка ставка икс (от 1.1 до 50)`);return true;}
  u.points-=bet;
  if(game==='coin'){const ok=Math.random()<k/2;win(name,ok?bet*2:0,`🪙 ${ok?'выиграл +'+bet:'проиграл −'+bet}`);}
  if(game==='rocket'){const crash=Math.max(1,k/(1-Math.random())),ok=crash>=x;win(name,ok?bet*x:0,`🚀 ракета долетела до x${crash.toFixed(2)}, ${ok?'забрал x'+x:'ставка сгорела'}`);}
  if(game==='slots'){const r=Math.random(),m=r<.04*k?10:r<.34*k?2:0;win(name,bet*m,`🎰 ${m===10?'7️⃣7️⃣7️⃣ x10':m?'🍒🍒 x2':'🍋🍇🔔 мимо'}`);}
  if(game==='21'){hands[name]={bet,me:[card(),card()],dealer:[card()]};save();if(total(hands[name].me)===21)stand(name);else{say(`@${name}: у тебя ${total(hands[name].me)}, у дилера ${hands[name].dealer[0]}. !ещё или !хватит`);setTimeout(()=>stand(name),90000);}}
  return true;
}

// Аукцион: лоты вручную и управление таймером
function lotAction(d){
  const g=db.game;if(g?.type!=='auction')return;
  const name=String(d.name||'').trim().slice(0,40).toLowerCase(),k='$'+name,sum=Math.max(0,Math.floor(+d.sum||0));
  if(!name)return;
  if(d.del){g.bets=g.bets.filter(([n,v,l])=>l!==name||(user(n).points+=v,st(n).auSpent-=v,false));delete g.lots[k];}
  else g.lots[k]=d.set?sum:(g.lots[k]||0)+sum;
  save();
}
function timerAction(d){
  const g=db.game;if(!g)return;
  if(d.pause){if(g.paused){g.ends=Date.now()+g.paused;g.paused=0;}else{g.paused=Math.max(1,g.ends-Date.now());g.ends=Date.now()+1e11;}}
  else if(g.paused)g.paused=Math.max(1,g.paused+d.add*1000);else g.ends=Math.max(Date.now(),g.ends)+d.add*1000;
  save();
}
