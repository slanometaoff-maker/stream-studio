(async()=>{
const api=async bot=>(await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({bot})})).json();
let D;try{D=await api('state')}catch{return} // модератору управление не показываем
const el=(t,x,p)=>{const e=document.createElement(t);if(x)e.textContent=x;p?.append(e);return e};
const dlg=el('dialog','',document.body);dlg.style.cssText='max-width:620px;width:92%;max-height:85vh;line-height:1.5';
const home=el('button','',document.getElementById('home')),dot=()=>!D.running?'⚫':D.status.startsWith('Подключён')?'🟢':/Подключаюсь|переподключаюсь/.test(D.status)?'🟡':'🔴';
el('h3','🤖 Управление ботом',dlg);
const big=el('p','',dlg);big.style.cssText='font-size:22px;font-weight:700';
const note=el('p','',dlg),bar=el('div','',dlg),result=el('div','',dlg);
const more=el('details','',dlg);el('summary','Технические подробности: журнал ошибок',more);const log=el('pre','',more);log.style.cssText='white-space:pre-wrap;max-height:200px;overflow:auto;font-size:12px';
el('button','Закрыть',dlg).onclick=()=>dlg.close();
const draw=()=>{const state=!D.running?'Остановлен':D.status.startsWith('Подключён')?'Работает':D.status;big.textContent=dot()+' '+state;home.textContent=dot()+' Управление ботом';
 start.hidden=D.running;stop.hidden=!D.running;log.textContent=D.errors.join('\n')||'Ошибок нет'};
const button=(text,action,hint)=>{const b=el('button',text,bar);b.title=hint;b.onclick=async()=>{b.disabled=true;note.textContent='⏳ Выполняю…';result.replaceChildren();
 try{D=await api(action);note.textContent=D.message;for(const c of D.checks||[])el('p',({ok:'✅ ',warn:'⚠️ ',err:'❌ '})[c.state]+c.text,result)}catch{note.textContent='❌ Не получилось. Закрой приложение и открой снова.'}b.disabled=false;draw()};return b};
const start=button('▶ Запустить','start','Бот снова заходит в чат'),stop=button('⏹ Остановить','stop','Бот выходит из чата');
button('🔄 Перезапустить','restart','Проверить вход и зайти в чат заново');button('🔌 Переподключить чат','reconnect','Если бот молчит');button('🩺 Проверить','check','Что работает, а что нет');
home.onclick=()=>{note.textContent='';result.replaceChildren();draw();dlg.showModal()};
draw();setInterval(async()=>{try{D=await api('state');draw()}catch{}},4000);
})();
