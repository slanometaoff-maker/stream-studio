(async()=>{
const api=async q=>(await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({backup:q})})).json();
let D;try{D=await api({action:'list'})}catch{return} // модератору раздел не показываем
const el=(t,x,p)=>{const e=document.createElement(t);if(x)e.textContent=x;p?.append(e);return e};
const dlg=el('dialog','',document.body);dlg.style.cssText='max-width:680px;width:92%;max-height:85vh;line-height:1.45';
const names={auto:'автоматическая',manual:'твоя','before-restore':'перед восстановлением','before-preset':'перед набором настроек'};
const title=id=>{const [t,r]=id.split('_');return new Date(t.replace(/T(\d\d)-(\d\d)-(\d\d)-(\d+)Z/,'T$1:$2:$3.$4Z')).toLocaleString('ru')+' ('+(names[r]||r)+')'};
function draw(msg){dlg.replaceChildren();el('h3','🛟 Копии и восстановление',dlg);
 el('p',msg||(D.notices.length?'⚠️ '+D.notices.join(' '):D.list.length?'✅ Данные в порядке. Последняя копия: '+title(D.list[0]):'Копий пока нет, нажми «Сделать копию сейчас».'),dlg);
 el('p','Копии делаются при запуске и каждые 30 минут, если что-то изменилось. Старые не удаляются.',dlg);
 el('button','Сделать копию сейчас',dlg).onclick=async()=>{D=await api({action:'create'});draw('✅ Копия сделана')};
 el('button','Проверить данные',dlg).onclick=async()=>{const {issues}=await api({action:'check'});const box=el('div','',dlg);el('b',issues.length?'⚠️ Найдено (ничего не изменено):':'✅ Подозрительных записей нет',box);
  for(const i of issues.slice(0,30)){const p=el('p',i.text+' ',box);if(i.refund)el('button','Вернуть баллы',p).onclick=async e=>{e.target.disabled=true;await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({refund:i.refund})});e.target.textContent='Возвращено'}}};
 const how=el('details','',dlg);el('summary','Как вернуть данные: по шагам',how);const ol=el('ol','',how);
 ['Лучше делай это не во время стрима.','Найди копию со временем, когда всё было в порядке.','Выбери, что вернуть: всё, только баллы или только настройки.','Нажми «Восстановить» и подтверди. Нынешние данные сначала тоже сохранятся в копию.','Приложение перезапустится само. Проверь баллы и награды.'].forEach(t=>el('li',t,ol));
 const what=el('select','',dlg);for(const [v,t] of [['all','Вернуть всё'],['points','Только баллы зрителей'],['settings','Только настройки, награды и команды'],['clips','Только настройки и историю нарезок']])what.add(new Option(t,v));
 const box=el('div','',dlg);box.style.cssText='max-height:220px;overflow:auto';
 for(const id of D.list){const r=el('div','',box);el('span',title(id)+' ',r);el('button','Восстановить',r).onclick=async()=>{if(!confirm(`Восстановить из копии ${title(id)}? Приложение перезапустится.`))return;const x=await api({action:'restore',id,part:what.value});draw(x.error?'❌ '+x.error:'⏳ Восстановлено, перезапускаюсь…')}}
 for(const [t,a] of [['Последние изменения баллов',D.ops.map(l=>{try{const o=JSON.parse(l);return `${new Date(o.t).toLocaleString('ru')} · ${o.user}: ${o.from} → ${o.to} · ${o.why}`}catch{return l}})],['Журнал ошибок (без паролей и токенов)',D.errors]]){const d=el('details','',dlg);el('summary',t,d);el('pre',a.join('\n')||'Пусто',d).style.cssText='white-space:pre-wrap;max-height:200px;overflow:auto;font-size:12px'}
 el('button','Закрыть',dlg).onclick=()=>dlg.close();if(!dlg.open)dlg.showModal()}
el('button','🛟 Копии и восстановление',document.getElementById('home')).onclick=async()=>{D=await api({action:'list'});draw()};
if(D.notices.length&&!sessionStorage.seenNotice){sessionStorage.seenNotice=1;draw()}
})();
