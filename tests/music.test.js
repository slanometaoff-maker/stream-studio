const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),net=require('net'),{execFileSync}=require('child_process'),S=require('../bot/music-source');
const res=(status,body='')=>({status,ok:status<300,text:async()=>body,json:async()=>({title:'T'})});
const kind=async work=>{try{await work();return 'ok';}catch(e){return e.kind;}};
test('причина ошибки: сеть, источник, трек, доступ',async()=>{
  const m=r=>S({fetch:async()=>{if(r==='net')throw new Error('x');return r;}});
  assert.equal(await kind(()=>m('net').search('a')),'network');
  assert.equal(await kind(()=>m(res(503)).search('a')),'source');
  assert.equal(await kind(()=>m(res(200,'captcha')).search('a')),'source');
  assert.equal(await kind(()=>m(res(200,'ytInitialData')).search('a')),'track');
  assert.equal(await kind(()=>m(res(404)).video('abcdefghijk')),'track');
  assert.equal(await kind(()=>m(res(403)).video('abcdefghijk')),'access');
  assert.equal(await kind(()=>m(res(404)).title('https://soundcloud.com/a/b')),'track');
  assert.equal(await kind(()=>m(res(200,'<html>')).title('https://open.spotify.com/track/x')),'source');
  assert.equal(await kind(()=>m(res(200)).title('https://example.com/x')),'track');});
test('баллы: не списываются без заказа, списываются раз, возвращаются раз',async()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'mu-')),f=n=>path.join(d,n);
  const port=await new Promise(r=>{const s=net.createServer().listen(0,'localhost',()=>{const p=s.address().port;s.close(()=>r(p));});});
  fs.writeFileSync(f('tmi.js'),"module.exports={Client:class{on(e,h){if(e==='message')global.msg=h}connect(){return Promise.resolve()}disconnect(){return Promise.resolve()}say(){return Promise.resolve()}}};");
  fs.writeFileSync(f('config.json'),'{"channel":"me","botName":"me","token":"x"}');
  fs.writeFileSync(f('data.json'),JSON.stringify({users:{a:{points:500}},rewards:[],settings:{per:10,minutes:5,bonus:50,bonusMinutes:15,songPrice:50,volume:30}}));
  fs.writeFileSync(f('run.js'),`let mode='net';const real=global.fetch;
  global.fetch=async(u,o)=>{u=String(u);if(u.startsWith('http://localhost'))return real(u,o);if(mode==='net')throw new Error('net');const s=mode==='gone'?404:mode==='closed'?401:mode==='down'?503:200;return {status:s,ok:s===200,json:async()=>({title:'T',data:[]}),text:async()=>''};};
  require(${JSON.stringify(path.resolve('bot.js'))});
  const wait=()=>new Promise(r=>setTimeout(r,150)),api=b=>real('http://localhost:${port}/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.text());
  let n=0;const buy=async m=>{mode=m;global.msg('#me',{username:'a',id:String(n++)},'!заказ https://youtu.be/abcdefghijk',false);await wait();};
  const points=()=>{global.flushNow();return JSON.parse(require('fs').readFileSync(${JSON.stringify(f('data.json'))})).users.a.points;};
  setTimeout(async()=>{const out=[];for(const m of ['net','gone','closed','down']){await buy(m);out.push(points());}
    await buy('ok');await buy('ok');out.push(points());
    let q=JSON.parse(await api({music:{action:'state'}}));const first=q.current.id,second=q.queue[0].id;
    await api({music:{action:'remove',id:second}});await api({music:{action:'remove',id:second}});out.push(points());
    await api({failed:first,code:101});await api({failed:first,code:101});out.push(points());
    q=JSON.parse(await api({music:{action:'state'}}));out.push(q.fails.map(x=>x.kind).reverse().join());
    process.stdout.write('@@'+JSON.stringify(out));process.exit(0);},300);`);
  const out=JSON.parse(execFileSync(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:String(port),TMI:f('tmi.js')},encoding:'utf8'}).split('@@')[1]);
  assert.deepEqual(out,[500,500,500,500,400,450,500,'network,track,access,source']);});
