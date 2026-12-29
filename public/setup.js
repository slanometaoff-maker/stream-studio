(async()=>{
const api=v=>fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(v)});
const diag=()=>api({diag:true}).then(r=>r.json());
let D; try{D=await diag()}catch{return} // у модератора мастера нет
const el=(t,x,p)=>{const e=document.createElement(t);if(x)e.textContent=x;if(p)p.append(e);return e};
const open=(name)=>()=>{dlg.close();const cat=['Музыка'].includes(name)?'Музыка':['Баллы и цены','Свои награды','Команды'].includes(name)?'Баллы':'Настройки стрима';
 [...document.querySelectorAll('#cards button')].find(b=>b.textContent.includes(cat))?.click();
 setTimeout(()=>[...document.querySelectorAll('nav button')].find(b=>b.dataset.s===name)?.click(),50)};
// id: [название, раздел, зачем, шаги, действие]
const S={
twitch:['Twitch','Подключение','Без входа бот не видит чат и не отвечает зрителям.',['Включи на Twitch двухфакторную защиту (Настройки → Безопасность).','Открой dev.twitch.tv/console/apps и нажми Register Your Application.','Name любое, OAuth Redirect URL: http://localhost:3000, Category: Chat Bot, Client Type: Public.','Открой созданное приложение, скопируй Client ID (это номер твоего приложения, не пароль).','Вставь его в поле Client ID и нажми «Войти через Twitch». Токен получится сам, вводить его не нужно.']],
bot:['Бот','Подключение','Бот отвечает на команды и начисляет баллы.',['Сначала сделай шаг Twitch: после входа бот запускается сам.','Если нужен отдельный аккаунт бота, войди на Twitch под ним перед кнопкой «Войти через Twitch», канал впиши в «Дополнительно».','Напиши в своём чате !команды: бот должен ответить.']],
music:['Музыка и заказы треков','Музыка','Зрители заказывают песни за баллы.',['Отдельно подключать сервисы не нужно: треки играют с YouTube.','Зритель пишет !заказ и название или ссылку YouTube, Spotify, SoundCloud, Яндекс, ВК.','Из ссылки берётся название и ищется на YouTube. ВК и Яндекс иногда не отдают название.','Цена заказа настраивается в «Баллы и цены».']],
rewards:['Баллы и награды','Свои награды','Награды дают зрителям тратить баллы.',['В «Баллы и цены» задай, сколько баллов за просмотр.','В «Свои награды» нажми «Добавить награду», задай название и цену.','Нажми «Сохранить всё».']],
player:['Плеер в OBS','Виджеты для OBS','Без плеера заказанная музыка не звучит.',['Нажми «Скопировать ссылку плеера».','В OBS: Источники → + → Браузер. Вставь ссылку.','Поставь галочку «Управлять аудио через OBS» и нажми ОК.','Вернись сюда и нажми «Проверить».']],
widgets:['Виджеты в OBS','Виджеты для OBS','Показывают награды и чибиков на стриме.',['Нажми «Скопировать ссылку наград» (или ссылку чибиков).','В OBS добавь источник «Браузер», ширина и высота как у холста.','Пока OBS открыт, «Проверить» должно показать «подключён».']],
obs:['Связь с OBS','OBS','Нужна, чтобы бот переключал сцены и источники. Без неё виджеты всё равно работают.',['В OBS: Сервис → Настройки сервера WebSocket.','Включи сервер, нажми «Показать сведения о подключении».','Скопируй пароль, вставь в раздел «OBS» и сохрани. Порт оставь 4455.']]};
const L={ok:'✅ Готово',todo:'⚪ Не настроено',err:'❌ Ошибка',wait:'⏳ Проверяю…'};
const dlg=el('dialog','',document.body);dlg.style.cssText='max-width:640px;width:90%;line-height:1.45;max-height:85vh';
function step(id){const [name,sec,why,how]=S[id],s=D[id]||{state:'todo',text:''};dlg.replaceChildren();
 el('h3',name,dlg);el('p',L[s.state]+(s.text?': '+s.text:''),dlg);
 const w=el('details','',dlg);el('summary','Зачем это нужно?',w);el('p',why,w);
 el('b','Как настроить',dlg);const o=el('ol','',dlg);how.forEach(t=>el('li',t,o));
 el('button','Перейти к настройке',dlg).onclick=open(sec);
 const c=el('button','Проверить подключение',dlg);c.onclick=async()=>{D[id]={state:'wait'};step(id);D=await diag();step(id)};
 el('button','Все этапы',dlg).onclick=()=>list();el('button','Закрыть',dlg).onclick=()=>dlg.close();if(!dlg.open)dlg.showModal()}
function list(){const ids=Object.keys(S),done=ids.filter(i=>D[i]?.state==='ok').length;dlg.replaceChildren();
 el('h3',`Настройка: готово ${Math.round(done/ids.length*100)}%`,dlg);
 el('p','Stream Studio: бот для чата, баллы, заказы музыки, виджеты и нарезки. Пройди этапы по порядку.',dlg);
 for(const i of ids){const b=el('button',`${S[i][0]} — ${L[D[i]?.state||'todo']}`,dlg);b.style.cssText='display:block;width:100%;text-align:left;margin:4px 0';b.onclick=()=>step(i)}
 const next=ids.find(i=>D[i]?.state!=='ok');if(next)el('button','Продолжить настройку',dlg).onclick=()=>step(next);
 el('button','Проверить всё заново',dlg).onclick=async e=>{e.target.textContent='Проверяю…';D=await diag();list()};
 el('button','Закрыть',dlg).onclick=()=>dlg.close();
 const x=el('details','',dlg);el('summary','Другие проверки',x);for(const k of ['youtube','links','clips'])if(D[k])el('p',L[D[k].state]+': '+D[k].text,x);
 if(!dlg.open)dlg.showModal()}
const home=el('button','🧭 Настройка и проверка',document.getElementById('home'));home.onclick=async()=>{list();D=await diag();list()};
// помощь прямо в разделах
for(const h of document.querySelectorAll('h2')){const ids=Object.keys(S).filter(i=>S[i][1]===h.textContent.trim());
 for(const i of ids){const b=el('button','? Как настроить'+(ids.length>1?': '+S[i][0]:''));b.onclick=()=>step(i);h.after(b)}}
// мастер сам открывается только новым пользователям
if(!D.configured&&!localStorage.wizSeen&&!location.hash.includes('access_token')){localStorage.wizSeen=1;list()}
})();
