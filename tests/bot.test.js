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
  const code=await new Promise(r=>spawn(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,TMI:f('tmi.js')},stdio:'inherit'}).on('exit',r));
  assert.equal(code,0);assert.equal(JSON.parse(fs.readFileSync(f('data.json'))).users.v.points,400);
});
