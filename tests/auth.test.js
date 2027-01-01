// Twitch заменён имитацией: настоящих запросов нет
const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),S=require('../storage'),A=require('../auth');
const res=(status,j)=>({status,ok:status<300,json:async()=>j});
const tok=n=>({access_token:'access-secret-'+n,refresh_token:'refresh-secret-'+n,expires_in:14400});
const CODE={device_code:'device-secret',user_code:'ABCD',verification_uri:'https://www.twitch.tv/activate?device-code=ABCD',expires_in:1800,interval:5};
function make(token,extra={},dir=fs.mkdtempSync(path.join(os.tmpdir(),'sa-'))){
  const store=S(dir),calls=[],waits=[];
  const auth=A({store,sleep:async ms=>{waits.push(ms);await new Promise(r=>setImmediate(r));},fetch:async(u,o)=>{calls.push([u,String(o.body||'')]);
    if(u.endsWith('device'))return res(200,CODE);if(u.endsWith('validate'))return extra.validate?.()||res(200,{login:'me',scopes:auth.SCOPES.split(' ')});return token(calls);},...extra});
  return {auth,store,dir,calls,waits};
}
const until=async(a,...p)=>{for(let i=0;i<500&&!p.includes(a.state().phase);i++)await new Promise(r=>setImmediate(r));return a.state().phase;};
const ID='abcdefghij1234567890';
test('pending, slow_down, сбой сети, затем успех; секрет не отправляется',async()=>{
  const q=[res(400,{message:'authorization_pending'}),res(400,{message:'slow_down'}),null,res(200,tok(1))];
  const m=make(()=>{const r=q.shift();if(!r)throw new Error('net');return r;});
  await m.auth.start(ID);assert.equal(await until(m.auth,'done','error'),'done');
  assert.deepEqual(m.waits,[5000,5000,10000,10000]);assert(!m.calls.some(c=>c[1].includes('client_secret')));
  assert.equal(JSON.parse(fs.readFileSync(path.join(m.dir,'auth.json'))).refresh,'refresh-secret-1');
  assert(!JSON.stringify(m.auth.state()).includes('secret'));});
for(const [msg,phase] of [['access_denied','denied'],['expired_token','expired'],['invalid client','error']])
test(msg+' → '+phase,async()=>{const m=make(()=>res(400,{message:msg}));await m.auth.start(ID);assert.equal(await until(m.auth,phase),phase);assert(!fs.existsSync(path.join(m.dir,'auth.json')));});
test('отмена: пришедший позже токен не сохраняется',async()=>{let m;m=make(()=>{m.auth.cancel();return res(200,tok(1));});await m.auth.start(ID);await until(m.auth,'idle');assert(!fs.existsSync(path.join(m.dir,'auth.json')));});
const logged=async(handler,extra)=>{let first=true;const m=make(c=>first?(first=false,res(200,tok(1))):handler(c),extra);await m.auth.start(ID);await until(m.auth,'done');return m;};
test('обновление: один запрос на параллельные вызовы, новая пара сохранена, другой процесс не повторяет',async()=>{
  let n=1;const m=await logged(()=>res(200,tok(++n)));const other=make(()=>{throw new Error('не должен обращаться');},{},m.dir);other.auth.load();
  await Promise.all([m.auth.refresh(),m.auth.refresh(),m.auth.refresh()]);assert.equal(n,2);
  assert.equal(await other.auth.refresh(),true);assert.equal(other.auth.data.refresh,'refresh-secret-2');assert(!fs.existsSync(path.join(m.dir,'auth.lock')));});
test('нет сети: токен остаётся; отвергнутый refresh token: нужен повторный вход; в журнале нет токенов',async()=>{
  let mode='net';const m=await logged(()=>{if(mode==='net')throw new Error('access-secret-1');return res(400,{message:'Invalid refresh token'});});
  assert.equal(await m.auth.refresh(),false);assert.equal(m.auth.state().phase,'done');mode='bad';await m.auth.refresh();assert.equal(m.auth.state().phase,'relogin');
  assert(!m.store.errors().join().includes('secret-'));});
test('validate вернул 401 → обновление',async()=>{let bad=false;const m=await logged(()=>res(200,tok(2)),{validate:()=>bad?res(401,{}):null});bad=true;await m.auth.check(true);assert.equal(m.auth.data.refresh,'refresh-secret-2');});
test('после сбоя берётся более новый .tmp; на диске шифр; копии не содержат вход',async()=>{
  global.secure={enc:t=>Buffer.from(t).toString('base64'),dec:t=>Buffer.from(t,'base64').toString()};
  try{const m=await logged(()=>res(200,tok(2))),f=path.join(m.dir,'auth.json');assert(!fs.readFileSync(f,'utf8').includes('secret'));
    const old=m.store.read(f,'auth.json');m.store.write(f,{...old,refresh:'newer',savedAt:old.savedAt+1});const newer=fs.readFileSync(f);
    m.store.write(f,old);fs.writeFileSync(f+'.tmp',newer); // падение между записью и переименованием
    fs.writeFileSync(path.join(m.dir,'data.json'),'{"users":{}}');const id=m.store.backup('manual');assert(!fs.existsSync(path.join(m.dir,'backups',id,'auth.json')));
    const again=make(()=>res(500,{}),{},m.dir);assert.equal(again.auth.load().refresh,'newer');}finally{delete global.secure;}});
test('два процесса обновляют одновременно: к Twitch уходит один запрос',async()=>{
  let n=1;const real={sleep:()=>new Promise(r=>setTimeout(r,5))};
  const m=await logged(()=>res(200,tok(++n)));const a=make(async()=>{await real.sleep();return res(200,tok(++n));},real,m.dir),b=make(()=>res(200,tok(++n)),real,m.dir);a.auth.load();b.auth.load();
  await Promise.all([a.auth.refresh(),b.auth.refresh()]);assert.equal(n,2);assert.equal(a.auth.data.refresh,b.auth.data.refresh);});
