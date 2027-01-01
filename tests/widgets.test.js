const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),net=require('net'),{execFileSync}=require('child_process'),W=require('../bot/widgets');
const port=()=>new Promise(r=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p));});});
test('настройки: проверка значений, обычные и прежние',()=>{
  const db={settings:{volume:50}};W.set(db,'music',{volume:500,player:'zzz'});assert.equal(db.settings.volume,100);assert.equal(W.get(db,'music').player,'big');
  W.reset(db,'music');assert.equal(db.settings.volume,30);W.undo(db,'music');assert.equal(db.settings.volume,100);});
test('чистая установка: все виджеты открываются; модератор не меняет их настройки',async()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'wg-')),f=n=>path.join(d,n),p=await port(),m=await port();
  fs.writeFileSync(f('tmi.js'),'module.exports={Client:class{on(){}}};');
  fs.writeFileSync(f('config.json'),'{"modPass":"longpassword1"}');
  fs.writeFileSync(f('run.js'),`require(${JSON.stringify(path.resolve('bot.js'))});
    const mod={Authorization:'Basic '+Buffer.from('mod:longpassword1').toString('base64')},base='http://localhost:${p}',modBase='http://127.0.0.1:${m}';
    const post=(url,body,h={})=>fetch(url+'/api',{method:'POST',headers:{'Content-Type':'application/json',...h},body:JSON.stringify(body)}).then(async r=>[r.status,await r.text()]);
    setTimeout(async()=>{const list=JSON.parse((await post(base,{hub:{action:'state'}}))[1]).list;
      const pages=[];for(const w of list){pages.push((await fetch(w.url)).status,(await fetch(modBase+new URL(w.url).pathname,{headers:mod})).status);}
      const noAuth=(await fetch(modBase+'/widget')).status;
      const m1=await post(modBase,{hub:{action:'set',id:'music',values:{volume:99}}},mod);
      const after=JSON.parse((await post(base,{hub:{action:'state'}}))[1]).list.find(x=>x.id==='music').values.volume;
      process.stdout.write('@@'+JSON.stringify({n:list.length,pages:[...new Set(pages)],noAuth,leak:m1[1].includes('"fields"'),after,open:list.some(x=>x.open)}));process.exit(0);},500);`);
  const o=JSON.parse(execFileSync(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:String(p),BOT_MOD_PORT:String(m),TMI:f('tmi.js')},encoding:'utf8'}).split('@@')[1]);
  assert.deepEqual(o,{n:5,pages:[200],noAuth:401,leak:false,after:30,open:false});});
