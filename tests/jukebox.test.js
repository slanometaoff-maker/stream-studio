const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),net=require('net'),{execFileSync}=require('child_process'),J=require('../bot/jukebox');
test('голосования и плейлисты',()=>{
  const db={voteSkip:2,voteNext:true},j=J({db});assert.equal(j.voteSkip('a',1).done,false);assert.equal(j.voteSkip('a',1).done,false);assert.equal(j.voteSkip('b',1).done,true);assert.equal(j.voteSkip('a',2).done,false);
  const q=[{id:1},{id:2},{id:3}];j.voteNext('a',3);j.voteNext('b',3);j.voteNext('c',2);j.beforeNext(q);assert.deepEqual(q.map(t=>t.id),[3,1,2]);
  j.add('x',{video:'v',title:'t'});j.add('x',{video:'v',title:'t'});assert.equal(db.playlists[0].tracks.length,1);assert.throws(()=>j.save('y',[]));j.remove('x');assert.equal(db.playlists.length,0);});
test('в боте: плейлист бесплатен, пропуск по голосам, история',async()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'jb-')),f=n=>path.join(d,n);
  const port=await new Promise(r=>{const s=net.createServer().listen(0,'localhost',()=>{const p=s.address().port;s.close(()=>r(p));});});
  fs.writeFileSync(f('tmi.js'),"module.exports={Client:class{on(e,h){if(e==='message')global.msg=h}connect(){return Promise.resolve()}disconnect(){return Promise.resolve()}say(){return Promise.resolve()}}};");
  fs.writeFileSync(f('config.json'),'{"channel":"me","botName":"me","token":"x"}');
  fs.writeFileSync(f('data.json'),JSON.stringify({users:{a:{points:5},b:{points:5}},rewards:[],voteSkip:2,playlists:[{name:'p',tracks:[{video:'aaaaaaaaaaa',title:'A'},{video:'bbbbbbbbbbb',title:'B'}]}]}));
  fs.writeFileSync(f('run.js'),`const real=global.fetch;require(${JSON.stringify(path.resolve('bot.js'))});
    const api=b=>real('http://localhost:${port}/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json());
    setTimeout(async()=>{await api({juke:{action:'play',name:'p'}});for(const u of ['a','b'])global.msg('#me',{username:u,id:u},'!голосскип',false);
      const h=(await api({juke:{action:'state'}})).history,m=await api({music:{action:'state'}});global.flushNow();
      process.stdout.write('@@'+JSON.stringify([h.map(x=>x.title+':'+x.status),m.current.title,Object.values(JSON.parse(require('fs').readFileSync(${JSON.stringify(f('data.json'))})).users).map(u=>u.points)]));process.exit(0)},300);`);
  const out=JSON.parse(execFileSync(process.execPath,[f('run.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:String(port),TMI:f('tmi.js')},encoding:'utf8'}).split('@@')[1]);
  assert.deepEqual(out,[['A:done'],'B',[5,5]]);});
