(async()=>{
const state=async()=>(await fetch('/api')).json();
const post=v=>fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(v)}).then(r=>r.text());
let S=await state();if(S.mod)return;
const el=(t,x,p)=>{const e=document.createElement(t);if(x)e.textContent=x;p?.append(e);return e};
const dlg=el('dialog','',document.body);dlg.style.cssText='max-width:640px;width:92%;max-height:85vh;line-height:1.5';
let timer;dlg.onclose=()=>clearInterval(timer);
const open=(title,steps)=>{clearInterval(timer);dlg.replaceChildren();el('h3',title,dlg);const o=el('ol','',dlg);steps.forEach(t=>el('li',t,o));if(!dlg.open)dlg.showModal()};
const field=(label,value,type)=>{const l=el('label',label+' ',dlg);l.style.display='block';const i=el('input','',l);i.value=value||'';if(type)i.type=type;return i};
const auth=async(action,clientId)=>JSON.parse(await post({auth:{action,clientId}}));
async function twitch(){
 open('Подключить Twitch',['Нажми «Подключить Twitch»: появится код.','Нажми «Открыть Twitch», войди в нужный аккаунт и нажми «Разрешить». Проверь, что код на сайте совпадает.','Вернись сюда: приложение само заметит подтверждение.']);
 let a=await auth('state');
 const help=el('details','',dlg);el('summary','Где взять Client ID (нужно один раз)',help);const ol=el('ol','',help);
 ['Открой https://dev.twitch.tv/console/apps (нужна двухфакторная защита Twitch).','Register Your Application. Name любое, OAuth Redirect URL: http://localhost:3000, Category: Chat Bot.','Client Type: Public. Тип потом изменить нельзя.','Открой созданное приложение и скопируй Client ID. Client Secret не нужен.'].forEach(t=>el('li',t,ol));
 const id=a.built?null:field('Client ID (приложение типа Public)',a.clientId);if(a.built)help.hidden=true;
 const info=el('p','',dlg),code=el('p','',dlg);code.style.cssText='font-size:32px;font-weight:700;letter-spacing:4px;margin:4px 0';
 const link=el('a','',dlg);link.style.display='block';link.target='_blank';
 const go=el('button','Подключить Twitch',dlg),site=el('button','Открыть Twitch',dlg),stop=el('button','Отменить',dlg);
 el('button','Закрыть',dlg).onclick=()=>dlg.close();
 const draw=()=>{const w=a.phase==='waiting',again=['relogin','denied','expired','error'].includes(a.phase)||a.connected;
  go.textContent=again?'Подключить Twitch снова':'Подключить Twitch';go.hidden=w||a.phase==='starting';site.hidden=stop.hidden=!w;
  code.textContent=w?a.userCode:'';link.textContent=w?a.url:'';link.href=w?a.url:'';
  info.textContent=(a.phase==='done'?'✅ ':['relogin','denied','expired','error'].includes(a.phase)?'❌ ':'')+(a.message||(a.connected?'✅ Вход сохранён: '+a.login:a.legacy?'Сейчас работает вход старым способом. Он действует, пока Twitch его принимает.':'Twitch ещё не подключён'))+' · Чат: '+a.status+(a.secure?'':' · ⚠️ без шифрования Windows')};
 go.onclick=async()=>{go.disabled=true;info.textContent='⏳ Получаю код…';a=await auth('start',id?.value.trim());go.disabled=false;draw()};
 site.onclick=()=>auth('open');stop.onclick=async()=>{a=await auth('cancel');draw()};
 draw();timer=setInterval(async()=>{a=await auth('state');draw()},2000)}
async function obs(){
 open('Подключение OBS',['Открой OBS Studio.','В верхнем меню: «Сервис» → «Настройки сервера WebSocket».','Поставь галочку «Включить сервер WebSocket» и нажми «Применить».','Порт написан в поле «Порт сервера» (обычно 4455).','Нажми «Показать сведения о подключении»: там пароль сервера. Свой пароль можно задать в том же окне настроек.','Адрес: если OBS на этом же компьютере, оставь 127.0.0.1. Если на другом, возьми IP из тех же сведений.','Впиши значения ниже и нажми «Проверить подключение».']);
 const cur=await(await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"obsInfo":true}'})).json();
 const host=field('Адрес',cur.host),port=field('Порт',cur.port,'number'),pass=field(cur.hasPassword?'Пароль (пусто = прежний)':'Пароль','','password');
 const res=el('p','',dlg);res.style.fontWeight='600';
 el('button','🔎 Найти и подключить автоматически',dlg).onclick=async()=>{res.textContent='⏳ Ищу настройки OBS…';res.textContent=await post({obsAuto:true})};
 const b=el('button','Проверить подключение',dlg);b.onclick=async()=>{b.disabled=true;res.textContent='⏳ Проверяю…';res.textContent=await post({obsTest:{host:host.value,port:port.value,password:pass.value}});b.disabled=false};
 el('button','Закрыть',dlg).onclick=()=>dlg.close()}
window.openObsWizard=obs;
const tw=document.getElementById('tw');tw.textContent='Подключить Twitch';tw.onclick=twitch;
document.getElementById('idrow').hidden=true;
const bar=el('button','',document.getElementById('home'));bar.onclick=twitch;
const watch=async()=>{try{const a=await auth('state');bar.textContent=a.phase==='relogin'?'⚠️ Подключить Twitch снова':a.status.startsWith('Подключён')?'🟢 Twitch: '+a.status:'🔴 Twitch: '+a.status}catch{}};watch();setInterval(watch,5000);
for(const h of document.querySelectorAll('h2')){const t=h.textContent.trim();if(t==='OBS'||t==='Эфир'){const b=el('button','🔌 Мастер подключения OBS');b.onclick=obs;h.after(b)}}
})();
