const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),{execFileSync}=require('child_process');
test('шина: ошибка одного обработчика не мешает другим',async()=>{
  const errors=[],bus=require('../core/bus')(w=>errors.push(w));let got=0;
  bus.on('x',()=>{throw new Error('1')});bus.on('x',async()=>{throw new Error('2')});bus.on('x',v=>got=v);bus.emit('x',5);
  await new Promise(r=>setImmediate(r));assert.equal(got,5);assert.equal(errors.length,2);});
test('реестр: новая команда добавляется, повтор запрещён, ошибка изолирована',()=>{
  const errors=[],c=require('../bot/commands')(w=>errors.push(w));let ran=false;
  c.register({hello:()=>ran=true,broken:()=>{throw 1}});c.run('hello',{});c.run('broken',{});assert(ran);assert.deepEqual(errors,['команда broken']);
  assert.throws(()=>c.register({points:()=>{}}));assert.equal(c.keys().length,23);});
test('остановка, запуск и перезапуск бота',()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'ct-')),f=n=>path.join(d,n);
  fs.writeFileSync(f('tmi.js'),"module.exports={Client:class{on(e,h){if(e==='message')global.msg=h}connect(){global.joined=(global.joined||0)+1;return Promise.resolve()}disconnect(){return Promise.resolve()}say(c,t){global.said.push(t);return Promise.resolve()}}};");
  fs.writeFileSync(f('config.json'),'{"channel":"me","botName":"me","token":"x"}');
  fs.writeFileSync(f('run.js'),`global.said=[];global.fetch=async()=>({ok:true,status:200,json:async()=>({data:[],login:'me'})});require(${JSON.stringify(path.resolve('bot.js'))});
    const say=(id)=>global.msg('#me',{username:'u'+id,id:String(id)},'!баллы',false),c=global.botControl;
    setTimeout(async()=>{say(1);c.stop();say(2);const off=global.said.length;const r=c.reconnect();c.start();say(3);await c.restart();say(4);
      process.stdout.write('@@'+JSON.stringify({off,said:global.said.length,joined:global.joined,r,checks:(await c.check()).length}));process.exit(0)},300);`);
  const o=JSON.parse(execFileSync(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:'0',TMI:f('tmi.js')},encoding:'utf8'}).split('@@')[1]);
  assert.equal(o.off,1);assert.equal(o.said,3);assert(o.joined>=3);assert.match(o.r,/остановлен/);assert.equal(o.checks,5);});
