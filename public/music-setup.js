(async()=>{
const api=async music=>(await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({music})})).json();
let D;try{D=await api({action:'state'})}catch{return}
const el=(t,x,p)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;p?.append(e);return e};
const dlg=el('dialog',null,document.body);dlg.style.cssText='max-width:660px;width:92%;max-height:85vh;line-height:1.5';
el('h3','🎵 Музыка: настройка и проверка',dlg);
const steps=el('ol',null,dlg);
const s1=el('li','Скопируй ссылку плеера. ',steps),copy=el('button','Скопировать ссылку',s1);copy.onclick=()=>{navigator.clipboard.writeText('http://localhost:3000/music');copy.textContent='Скопировано'};
el('li','В OBS: Источники → + → Браузер, вставь ссылку и поставь «Управлять аудио через OBS».',steps);
const s3=el('li','Цена заказа в баллах: ',steps),price=el('input',null,s3);price.type='number';price.min=0;price.style.width='7em';
el('button','Сохранить цену',s3).onclick=async()=>{D=await api({action:'price',price:Math.round(+price.value)});price.value=D.price;draw()};
el('li','Нажми «Проверить музыку».',steps);
el('p','Зрители пишут !заказ и название или ссылку YouTube, Spotify, SoundCloud, Яндекс, ВК. Отдельно подключать сервисы не нужно: играет всегда YouTube.',dlg);
const check=el('button','🩺 Проверить музыку',dlg),result=el('div',null,dlg),list=el('div',null,dlg),fails=el('div',null,dlg);
check.onclick=async()=>{check.disabled=true;result.textContent='⏳ Проверяю, это до минуты…';try{D=await api({action:'check'});result.replaceChildren();for(const c of D.checks)el('p',({ok:'✅ ',warn:'⚠️ ',err:'❌ '})[c.state]+c.name+': '+c.text,result)}catch{result.textContent='❌ Проверка не выполнилась, открой приложение заново'}check.disabled=false;draw()};
el('button','Закрыть',dlg).onclick=()=>dlg.close();
let shown='';
function draw(){const key=JSON.stringify([D.current,D.queue,D.fails]);if(key===shown)return;shown=key;list.replaceChildren();fails.replaceChildren();
 el('h4','Очередь',list);if(!D.current)el('p','Пусто',list);
 const row=(t,head,buttons)=>{const r=el('p',`${head} ${t.title} (${t.by}${t.price?', '+t.price+' 🪙':''}) `,list);for(const [text,action] of buttons)el('button',text,r).onclick=async e=>{e.target.disabled=true;D=await api({action,id:t.id});draw()}};
 if(D.current)row(D.current,'▶',[['Пропустить','skip'],['Убрать и вернуть баллы','remove']]);
 D.queue.forEach((t,i)=>row(t,(i+1)+'.',[...(i?[['Выше','up']]:[]),['Убрать и вернуть баллы','remove']]));
 if(D.fails.length){el('h4','Почему заказы не приняты',fails);for(const f of D.fails.slice(0,8))el('p',`${new Date(f.time).toLocaleTimeString('ru')} · ${f.by}: ${f.reason} («${f.text}»)`,fails)}}
const open=el('button','🧭 Мастер музыки и проверка');open.onclick=async()=>{D=await api({action:'state'});price.value=D.price;shown='';draw();dlg.showModal()};
document.getElementById('now').closest('section').querySelector('h2').after(open);
setInterval(async()=>{if(dlg.open){D=await api({action:'state'});draw()}},3000);
})();
