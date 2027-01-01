const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),{spawn}=require('child_process');
test('заказ: при неудаче баллы целы, повтор сообщения не списывает дважды, битый файл не мешает запуску',async()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'sb-')),f=n=>path.join(d,n);
  fs.writeFileSync(f('tmi.js'),"module.exports={Client:class{on(e,h){if(e==='message')global.msg=h}connect(){return Promise.resolve()}disconnect(){return Promise.resolve()}say(){return Promise.resolve()}}};");
  fs.writeFileSync(f('config.json'),JSON.stringify({channel:'me',botName:'me',token:'oauth:x'}));
  fs.mkdirSync(f('backups/2026-01-01T00-00-00-000Z_manual'),{recursive:true});
  fs.writeFileSync(f('backups/2026-01-01T00-00-00-000Z_manual/data.json'),JSON.stringify({users:{v:{points:500}},rewards:[{name:'чай',price:100}]}));
  fs.writeFileSync(f('data.json'),'{broken');
  fs.writeFileSync(f('run.js'),`global.fetch=async()=>{throw new Error('нет сети')};require(${JSON.stringify(path.resolve('bot.js'))});
    setTimeout(()=>{const t={username:'v','display-name':'v',id:'1'};global.msg('#me',t,'!заказ песня',false);
    setTimeout(()=>{const b={...t,id:'2'};global.msg('#me',b,'!купить чай',false);global.msg('#me',b,'!купить чай',false);setTimeout(()=>process.exit(0),300)},300)},500);`);
  const code=await new Promise(r=>spawn(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:'0',TMI:f('tmi.js')},stdio:'inherit'}).on('exit',r));
  assert.equal(code,0);assert.equal(JSON.parse(fs.readFileSync(f('data.json'))).users.v.points,400);
});
test('неполные настройки (вход не завершён) не роняют бота',async()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'sc-')),f=n=>path.join(d,n);
  fs.writeFileSync(f('tmi.js'),'module.exports={Client:class{}};');
  fs.writeFileSync(f('config.json'),'{"clientId":"abc"}');
  fs.writeFileSync(f('run.js'),`require(${JSON.stringify(path.resolve('bot.js'))});setTimeout(()=>process.exit(0),500);`);
  const code=await new Promise(r=>spawn(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:'0',TMI:f('tmi.js')},stdio:'inherit'}).on('exit',r));
  assert.equal(code,0);
});
test('переход: старый вход работает, новый имеет приоритет, Implicit выключен, токены не отдаются панели',async()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'sm-')),f=n=>path.join(d,n);
  fs.writeFileSync(f('tmi.js'),"module.exports={Client:class{constructor(o){console.log('PASS '+o.identity.password)}on(){}connect(){return Promise.resolve()}disconnect(){return Promise.resolve()}say(){return Promise.resolve()}}};");
  fs.writeFileSync(f('config.json'),'{"channel":"me","botName":"me","token":"legacy111111","clientId":"oldclient1"}');
  fs.writeFileSync(f('pre.js'),`global.fetch=async()=>({ok:true,status:200,json:async()=>({login:'me',data:[]})});const h=require('http'),c=h.createServer;h.createServer=x=>{const s=c(x),l=s.listen;s.listen=function(...a){l.apply(s,a);s.on('listening',()=>go(s.address().port));return s;};return s;};
    async function go(p){const http=require('http'),post=b=>new Promise(r=>{const q=http.request({host:'localhost',port:p,path:'/api',method:'POST',headers:{'Content-Type':'application/json',host:'localhost:0'}},x=>{let t='';x.on('data',v=>t+=v);x.on('end',()=>r(t))});q.end(JSON.stringify(b))});
      console.log('AUTH '+await post({auth:{action:'state'}}));console.log('OLD '+await post({loginStart:{}}));process.exit(0);}`);
  const run=()=>new Promise(r=>{let out='';const p=spawn(process.execPath,['-r',f('pre.js'),path.resolve('bot.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:'0',TMI:f('tmi.js')}});p.stdout.on('data',v=>out+=v);p.on('exit',()=>r(out));});
  let out=await run();assert(out.includes('PASS oauth:legacy111111'),out);assert(out.includes('"legacy":true'),out);assert(out.includes('Старый способ входа выключен'),out);
  fs.writeFileSync(f('auth.json'),JSON.stringify({clientId:'newclient1',access:'newtoken2222',refresh:'newrefresh333',expiresAt:Date.now()+1e7,savedAt:1,login:'me'}));
  out=await run();assert(out.includes('PASS oauth:newtoken2222'),out);assert(!/AUTH .*(newtoken|newrefresh|legacy111)/.test(out),out);
  assert.equal(JSON.parse(fs.readFileSync(f('config.json'))).token,'legacy111111');
});
