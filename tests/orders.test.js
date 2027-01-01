const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),{spawn}=require('child_process'),orders=require('../orders'),S=require('../storage');
const temp=()=>fs.mkdtempSync(path.join(os.tmpdir(),'so-'));
function app(){
  const d=temp(),f=n=>path.join(d,n);
  fs.writeFileSync(f('tmi.js'),"module.exports={Client:class{on(e,h){if(e==='message')global.msg=h}connect(){return Promise.resolve()}disconnect(){return Promise.resolve()}say(c,t){if(process.env.CRASH&&t.includes('в очереди №'))process.kill(process.pid,'SIGKILL');return Promise.resolve()}}};");
  fs.writeFileSync(f('config.json'),'{"channel":"me","botName":"me","token":"x"}');
  fs.writeFileSync(f('data.json'),JSON.stringify({users:{anna:{points:500}},rewards:[],settings:{per:10,minutes:5,bonus:50,bonusMinutes:15,songPrice:50,volume:30}}));
  fs.writeFileSync(f('run.js'),`global.fetch=async()=>({ok:true,status:200,json:async()=>({title:'Песня',data:[]}),text:async()=>''});require(${JSON.stringify(path.resolve('bot.js'))});
    let n=0;const say=(u,t)=>global.msg('#me',{username:u,'display-name':u,id:String(Date.now())+n++},t,false);
    const steps=JSON.parse(process.env.STEPS||'[]');const step=()=>{const s=steps.shift();if(!s)return process.exit(0);say(...s);setTimeout(step,300)};setTimeout(step,400);`);
  const run=(steps=[],crash)=>new Promise(r=>spawn(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:'0',TMI:f('tmi.js'),STEPS:JSON.stringify(steps),CRASH:crash?'1':''},stdio:['ignore','ignore','inherit']}).on('exit',r));
  const read=()=>JSON.parse(fs.readFileSync(f('data.json'))),live=()=>read().orders.filter(o=>o.status==='wait'||o.status==='playing');
  return {run,read,live};
}
const BUY=['anna','!заказ https://youtu.be/abcdefghijk'];
test('купил за 50 → аварийное закрытие → запуск: трек на месте, списано ровно один раз',async()=>{
  const a=app();await a.run([BUY],true);
  assert.equal(a.read().users.anna.points,450);assert.equal(a.live().length,1);
  await a.run();await a.run();
  assert.equal(a.read().users.anna.points,450);assert.equal(a.live().length,1);assert.equal(a.live()[0].status,'playing');assert.equal(a.read().orders.length,1);});
test('обычное закрытие, два заказа, отмена с возвратом и завершение',async()=>{
  const a=app();await a.run([BUY,BUY]);assert.equal(a.read().users.anna.points,400);assert.deepEqual(a.live().map(o=>o.status),['playing','wait']);assert.equal(new Set(a.live().map(o=>o.id)).size,2);
  await a.run([['me','!скип 1'],['me','!скип']]);await a.run();
  assert.equal(a.read().users.anna.points,450);assert.equal(a.live().length,0);assert.deepEqual(a.read().orders.map(o=>o.status).sort(),['cancel','done']);
  await a.run([BUY]);assert.equal(new Set(a.read().orders.map(o=>o.id)).size,3);});
test('проверка находит пропавший оплаченный заказ и ничего не меняет',()=>{
  const db={users:{a:{points:-1}},history:[{id:1,o:1,cost:50,track:7,user:'a',text:'t'}],orders:[{bad:true}]},copy=JSON.stringify(db);
  const out=orders.check(db);assert(out.some(i=>i.refund===1));assert(out.length>=3);assert.equal(JSON.stringify(db),copy);
  orders.reconcile(db,[],null);assert.equal(db.orders.length,1);});
test('настройки и история нарезок попадают в копию и восстанавливаются',()=>{
  const d=temp(),c=temp();process.env.NAREZKI_DATA=c;
  try{const s=S(d);s.write(path.join(d,'data.json'),{users:{}});fs.writeFileSync(path.join(c,'settings.json'),'{"a":1}');fs.writeFileSync(path.join(c,'history.json'),'[1]');
    const id=s.backup('manual');fs.writeFileSync(path.join(c,'settings.json'),'{"a":2}');s.restore(id,'clips');assert.equal(fs.readFileSync(path.join(c,'settings.json'),'utf8'),'{"a":1}');
  }finally{delete process.env.NAREZKI_DATA;}});
