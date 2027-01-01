// Вход в Twitch по коду устройства (Device Code Grant Flow), приложение типа Public: Client Secret не используется.
// Пара токенов лежит отдельно в auth.json и не попадает в резервные копии: одноразовый refresh token нельзя возвращать из прошлого.
const fs=require('fs'),path=require('path');
const SCOPES='chat:read chat:edit moderator:read:chatters channel:manage:broadcast';
const ID='https://id.twitch.tv/oauth2/';
module.exports=function({store,onToken=()=>{},onLogin=()=>{},fetch:f=(...a)=>fetch(...a),now=()=>Date.now(),sleep=ms=>new Promise(r=>setTimeout(r,ms))}){
  const FILE=path.join(store.DIR,'auth.json'),LOCK=path.join(store.DIR,'auth.lock');
  let data=null,flow={phase:'idle'},gen=0,running=null,checked=0,unsaved=false;
  const note=(what,e)=>store.log('вход Twitch',what+(e?': '+(e.name||e):'')); // тела ответов в журнал не пишутся: там токены
  const hide=d=>{for(const t of [d?.access,d?.refresh])if(t)store.secrets.add(t);};
  function disk(){ // .tmp новее основного файла, если приложение упало между записью и переименованием
    const main=store.read(FILE,'auth.json'),tmp=store.read(FILE+'.tmp','auth.json');
    if(!tmp||(main&&tmp.savedAt<=main.savedAt))return main;
    try{fs.renameSync(FILE+'.tmp',FILE);}catch(e){note('не удалось вернуть новую пару на место',e);} // иначе следующая запись затрёт единственную живую пару
    return tmp;
  }
  function persist(){try{store.write(FILE,data);unsaved=false;}catch(e){unsaved=true;note('не удалось сохранить токены, повторю',e);}}
  function accept(d){data={...d,savedAt:now()};hide(data);persist();checked=now();onToken(data.access);}
  async function post(url,body){
    const r=await f(ID+url,{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:String(new URLSearchParams(body)),signal:AbortSignal.timeout(15000)});
    const j=await r.json().catch(()=>({}));
    return {status:r.status,j,error:String(j.message||j.error||'').toLowerCase()};
  }
  async function validate(access){
    const r=await f(ID+'validate',{headers:{Authorization:'OAuth '+access},signal:AbortSignal.timeout(15000)});
    return {status:r.status,j:r.ok?await r.json():null};
  }
  const relogin=message=>{flow={phase:'relogin',message};note('нужен повторный вход');};

  async function start(clientId){
    const mine=++gen;clientId=String(clientId||'').trim();
    if(!/^[a-z0-9]{10,60}$/i.test(clientId))return flow={phase:'error',message:'Вставь Client ID приложения Twitch типа Public.'};
    flow={phase:'starting'};
    let d;
    try{d=await post('device',{client_id:clientId,scopes:SCOPES});}catch(e){if(mine===gen)flow={phase:'error',message:'Нет связи с Twitch. Проверь интернет и нажми ещё раз.'};note('запрос кода',e);return flow;}
    if(mine!==gen)return flow;
    if(!d.j.device_code)return flow={phase:'error',message:'Twitch не выдал код. Проверь Client ID и что приложение создано с типом Public.'};
    const {device_code,user_code,verification_uri,expires_in,interval}=d.j;store.secrets.add(device_code);
    flow={phase:'waiting',userCode:user_code,url:verification_uri,expiresAt:now()+expires_in*1000,message:'Жду подтверждения на сайте Twitch…'};
    poll(mine,clientId,device_code,(interval||5)*1000);
    return flow;
  }
  async function poll(mine,clientId,device_code,wait){
    while(mine===gen){
      await sleep(wait);if(mine!==gen)return;
      if(now()>=flow.expiresAt)return void(flow={phase:'expired',message:'Код устарел. Нажми «Подключить Twitch», чтобы получить новый.'});
      let r;
      try{r=await post('token',{client_id:clientId,scopes:SCOPES,device_code,grant_type:'urn:ietf:params:oauth:grant-type:device_code'});}
      catch(e){if(mine===gen)flow.message='Нет связи с Twitch, пробую ещё…';continue;}
      if(mine!==gen)return; // отменено, пока ждали ответ: токен не сохраняем
      if(r.j.access_token)return finish(mine,clientId,r.j);
      if(r.error.includes('authorization_pending')){flow.message='Жду подтверждения на сайте Twitch…';continue;}
      if(r.error.includes('slow_down')){wait+=5000;continue;}
      if(r.status>=500||r.status===429){flow.message='Twitch временно не отвечает, пробую ещё…';wait+=5000;continue;}
      if(r.error.includes('access_denied'))return void(flow={phase:'denied',message:'Ты отменил доступ на сайте Twitch. Если это случайно, начни заново.'});
      if(r.error.includes('expired')||r.error.includes('invalid device code'))return void(flow={phase:'expired',message:'Код устарел. Получи новый.'});
      return void(flow={phase:'error',message:'Twitch отклонил вход. Проверь тип приложения (Public) и попробуй снова.'});
    }
  }
  async function finish(mine,clientId,t){
    const next={clientId,access:t.access_token,refresh:t.refresh_token,expiresAt:now()+(t.expires_in||14400)*1000};hide(next);
    let v=null;try{v=(await validate(next.access)).j;}catch(e){note('проверка нового токена',e);}
    if(mine!==gen)return;
    const have=[].concat(v?.scopes||t.scope||[]),missing=SCOPES.split(' ').filter(s=>!have.includes(s));
    if(!next.refresh||missing.length)return void(flow={phase:'error',message:'Twitch выдал не все разрешения. Попробуй войти ещё раз.'});
    next.login=v?.login||'';accept(next);flow={phase:'done',message:'Twitch подключён'+(next.login?': '+next.login:'')};onLogin(next);
  }
  function cancel(){gen++;flow={phase:'idle',message:'Вход отменён'};return flow;}

  // Замок между процессами: refresh token одноразовый, два обновления сразу сожгут вход
  async function lock(){
    for(let i=0;i<100;i++){
      try{fs.writeFileSync(LOCK,String(process.pid),{flag:'wx'});return ()=>fs.rmSync(LOCK,{force:true});}
      catch{try{if(Date.now()-fs.statSync(LOCK).mtimeMs>60000)fs.rmSync(LOCK,{force:true});}catch{}await sleep(200);}
    }
    return null;
  }
  async function doRefresh(used){
    const release=await lock();if(!release)return false;
    try{
      const fresh=disk();
      if(fresh&&fresh.refresh!==used&&!unsaved){data=fresh;hide(data);onToken(data.access);return true;} // уже обновил другой процесс
      let r;try{r=await post('token',{client_id:data.clientId,grant_type:'refresh_token',refresh_token:data.refresh});}
      catch(e){note('нет связи при обновлении',e);return false;}
      if(r.j.access_token&&r.j.refresh_token){
        accept({...data,access:r.j.access_token,refresh:r.j.refresh_token,expiresAt:now()+(r.j.expires_in||14400)*1000});
        if(['relogin'].includes(flow.phase))flow={phase:'idle'};return true;
      }
      if(r.status===400||r.status===401)relogin(r.error.includes('client secret')?'Это приложение Twitch не типа Public, поэтому вход не продлевается. Создай Public-приложение и подключись снова.':'Twitch больше не принимает сохранённый вход.');
      return false;
    }finally{release();}
  }
  function refresh(){ // внутри процесса обновление тоже одно на всех
    if(!data||flow.phase==='relogin')return Promise.resolve(false);
    return running||=doRefresh(data.refresh).finally(()=>running=null);
  }
  async function check(force){
    if(!data)return;
    if(unsaved)persist();
    if(data.expiresAt-now()<10*60000)return void await refresh();
    if(!force&&now()-checked<3600000)return;
    try{const v=await validate(data.access);if(v.status===401)await refresh();else if(v.j)checked=now();}catch(e){note('нет связи при проверке',e);}
  }
  function load(){
    data=disk();if(!data)return null;
    if(String(data.access).startsWith('enc:')){data=null;relogin('Сохранённый вход не расшифровывается на этом компьютере.');return null;}
    hide(data);return data;
  }
  function forget(){gen++;data=null;flow={phase:'idle'};try{fs.renameSync(FILE,path.join(store.DIR,'auth.replaced.json'));}catch{}fs.rmSync(FILE+'.tmp',{force:true});}
  return {start,cancel,refresh,check,load,forget,SCOPES,get data(){return data;},
    state:()=>({phase:flow.phase,message:flow.message,userCode:flow.userCode,url:flow.url,login:data?.login||'',connected:!!data&&flow.phase!=='relogin'})};
};
