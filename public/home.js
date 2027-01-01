// Главный экран для новичка: с чего начать, шесть разделов, остальное под «Дополнительно»
(()=>{
const home=document.getElementById('home'),cards=document.getElementById('cards');
const el=(t,x,p)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;p?.append(e);return e};
el('style','#home{justify-content:safe center}#cards{grid-template-columns:repeat(3,210px)!important}#cards button{font-size:19px!important}#start,#row{display:flex;gap:10px;flex-wrap:wrap;justify-content:center}#start{align-items:center;border:1px dashed currentColor;border-radius:12px;padding:8px 14px}#more{text-align:center}#more button{margin:4px}@media(max-width:700px){#cards{grid-template-columns:repeat(2,150px)!important}}',document.head);
const start=el('div'),row=el('div'),more=el('details');start.id='start';row.id='row';more.id='more';el('summary','Дополнительно: функции, копии, папки, вид',more);
home.querySelector('h1').after(start);cards.after(row,more);
el('b','Начни здесь:',start);
const find=t=>[...home.querySelectorAll('button')].find(b=>b.dataset.home===t);
const step=(text,target)=>{const b=el('button',text,start);b.onclick=()=>find(target)?.click();return b};
const s1=step('1. Подключить Twitch','twitch'),s2=step('2. Добавить плеер и виджеты в OBS','widgets'),s3=step('3. Проверить, что всё работает','bot');
const RULES=[['Twitch:','twitch',row],['Управление ботом','bot',row],['Помощь и наборы','help',row,'❓ Помощь'],['Виджеты','widgets',cards],['Сообщество','community',cards],
 ['Функции','f',more],['Папки','p',more],['Копии','k',more],['Настройки','s',more,'🎨 Вид и обновления'],['идея','i',more,'💬 Написать об ошибке или идее']];
function arrange(){
 for(const b of [...home.children].filter(x=>x.tagName==='BUTTON')){
  if(!b.textContent)continue; // текст появится позже, тогда и разложим
  if(b.textContent.includes('Как пользоваться')){b.hidden=true;b.style.display='none';continue}
  const r=RULES.find(r=>b.textContent.includes(r[0]));if(!r){more.append(b);continue}
  b.dataset.home=r[1];if(r[3])b.textContent=r[3];r[2].append(b)}
 const want=(find('twitch')?.textContent.startsWith('🟢')?'✅':'1.')+' Подключить Twitch';if(s1.textContent!==want)s1.textContent=want} // без проверки экран перерисовывал бы сам себя
new MutationObserver(arrange).observe(home,{childList:true,subtree:true,characterData:true});arrange();
})();
