const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),{execFileSync}=require('child_process'),C=require('../bot/community');
const make=(extra={})=>{let t=Date.parse('2026-03-02T12:00:00');const db={users:{a:{points:100,ach:['старая']}},...extra},done=[],c=C({db,now:()=>t,done:(n,x)=>done.push(x.name)});
  return {db,c,done,user:n=>db.users[n]||={points:0},say(n=1){for(let i=0;i<n;i++){t+=11000;c.event('a','messages',1,this.user);}},skip:ms=>t+=ms};};
const TASK={name:'Болтун',type:'messages',period:'day',goal:2,points:50,xp:10,item:'значок',ach:'новая'};
test('награда один раз за срок, на следующий день снова; старое сохраняется',()=>{
  const m=make();m.c.saveTask(TASK);m.say(5);assert.equal(m.db.users.a.points,150);assert.deepEqual(m.db.users.a.ach,['старая','новая']);assert.equal(m.db.users.a.inv.length,1);
  m.skip(86400000);m.say(2);assert.equal(m.db.users.a.points,200);assert.equal(m.db.users.a.ach.length,2);});
test('накрутка, общий лимит, срок действия и проверка полей',()=>{
  const m=make();m.c.saveTask(TASK);for(let i=0;i<20;i++)m.c.event('a','messages',1,m.user);assert.equal(m.db.users.a.points,100);
  const l=make();l.c.saveTask({...TASK,goal:1,limit:1});l.say();l.c.event('b','messages',1,l.user);assert.equal(l.db.users.b.points,0);
  const e=make();e.c.saveTask({...TASK,goal:1,until:'2026-03-01'});e.say();assert.equal(e.done.length,0);
  assert.throws(()=>e.c.saveTask({name:''}));assert.throws(()=>e.c.saveTask({name:'x',type:'?',period:'day'}));});
test('новый сезон обнуляет только сезонную таблицу',()=>{
  const m=make();m.c.saveTask(TASK);m.say(2);m.c.newSeason();const u=m.db.users.a;assert.equal(m.db.season.no,2);assert.equal(m.db.seasons[0].top[0][0],'a');
  assert.equal(u.sxp,undefined);assert(u.xp>0);assert.equal(u.points,150);assert.equal(u.inv.length,1);});
test('в боте: задание считается по чату, команды отвечают, своя команда не перекрыта',()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'cy-')),f=n=>path.join(d,n);
  fs.writeFileSync(f('tmi.js'),"module.exports={Client:class{on(e,h){if(e==='message')global.msg=h}connect(){return Promise.resolve()}disconnect(){return Promise.resolve()}say(c,t){global.said.push(t);return Promise.resolve()}}};");
  fs.writeFileSync(f('config.json'),'{"channel":"me","botName":"me","token":"x"}');
  fs.writeFileSync(f('data.json'),JSON.stringify({users:{v:{points:10}},rewards:[],own:[{name:'сезон',reply:'моя команда'}],tasks:[{id:1,name:'Привет',type:'messages',period:'once',goal:1,points:5,xp:1,on:true}]}));
  fs.writeFileSync(f('run.js'),`global.said=[];require(${JSON.stringify(path.resolve('bot.js'))});const say=(t,i)=>global.msg('#me',{username:'v',id:String(i)},t,false);
    setTimeout(()=>{say('привет',1);say('!профиль',2);say('!задания',3);say('!сезон',4);global.flushNow();process.stdout.write('@@'+JSON.stringify(global.said));process.exit(0)},300);`);
  const out=execFileSync(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:'0',TMI:f('tmi.js')},encoding:'utf8'}).split('@@')[1];
  assert(out.includes('выполняет задание'));assert(out.includes('уровень 1'));assert(out.includes('Привет ✅'));assert(out.includes('моя команда'));
  assert.equal(JSON.parse(fs.readFileSync(f('data.json'))).users.v.points,15);});
