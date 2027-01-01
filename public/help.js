(async()=>{
// [категория, вопрос, шаги, куда перейти: [раздел меню, подраздел]]
const A=[
['Начало','Как подключить Twitch',['На главном экране нажми кнопку со статусом Twitch.','Если просят Client ID: создай на dev.twitch.tv/console/apps приложение типа Public (адрес возврата http://localhost:3000) и скопируй его Client ID.','Нажми «Подключить Twitch», затем «Открыть Twitch», сверь код и нажми «Разрешить».']],
['Бот','Бот не отвечает в чате',['Главный экран → «Управление ботом».','Нажми «Проверить» и прочитай строки с ❌.','Если бот остановлен, нажми «Запустить», иначе «Переподключить чат».']],
['Музыка','Музыка не играет',['Открой «Музыка» → «Мастер музыки и проверка».','Добавь ссылку плеера в OBS как источник «Браузер» с галочкой «Управлять аудио через OBS».','Нажми «Проверить музыку».'],['Музыка','Музыка']],
['Музыка','Почему трек не заказался',['В мастере музыки внизу есть список непринятых заказов с причиной.','Баллы за непринятый заказ не списываются.','Если сервис не отдал название, пусть зритель напишет заказ словами.'],['Музыка','Музыка']],
['Виджеты','Как добавить виджет в OBS',['Главный экран → «Виджеты», выбери виджет.','Нажми «Копировать ссылку».','В OBS: Источники → + → Браузер, вставь ссылку, задай указанный размер.','Вернись и нажми «Проверить».']],
['OBS','Как подключить OBS к боту',['Настройки стрима → OBS → «Мастер подключения OBS».','В OBS: Сервис → Настройки сервера WebSocket, включи сервер и посмотри пароль.','Нажми «Проверить подключение».'],['Настройки стрима','OBS']],
['Баллы','Как добавить награду',['Открой «Баллы» → «Свои награды».','Нажми «Добавить награду», задай название и цену.','Нажми «Сохранить всё».'],['Баллы','Свои награды']],
['Сообщество','Как создать задание',['Главный экран → «Сообщество».','Выбери шаблон, поменяй что нужно и нажми «Сохранить».']],
['Данные','Пропали баллы или настройки',['Главный экран → «Дополнительно» → «Копии и восстановление».','Выбери, что вернуть, и копию со временем, когда всё было в порядке.','Приложение перезапустится само.']],
['Данные','Как перенести настройки на другой компьютер',['«Помощь» → «Сохранить настройки в файл».','На другом компьютере: «Загрузить из файла», проверь список изменений и подтверди.','Баллы зрителей и пароли в файл не входят.']],
['Нарезки','Как сделать нарезки',['Открой «Нарезки», вставь ссылку на запись и скачай.','Обведи вебку и игру кнопкой «Раскладка».','При желании расставь блоки кнопкой «Расставить на кадре».','Выбери длину и количество и нажми «Нарезать».']],
['Модераторы','Как дать доступ модератору',['Настройки стрима → «Модераторы», следуй подсказкам в разделе.','Настройки копий, виджетов и сообщества модератору недоступны.'],['Настройки стрима','Модераторы']],
['Вопросы','Windows пишет «неизвестный издатель»',['У установщика нет платной цифровой подписи.','Запускай только файл из своего репозитория на GitHub: «Подробнее» → «Выполнить в любом случае».']],
['Вопросы','Сохранятся ли данные после обновления',['Да, данные лежат отдельно от программы.','Перед важными изменениями сделай копию в «Копии и восстановление».']]];
const post=async b=>{const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});return r.json()};
const el=(t,x,p)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;p?.append(e);return e};
const dlg=el('dialog',null,document.body);dlg.style.cssText='max-width:700px;width:94%;max-height:88vh;line-height:1.5';
const btn=(t,f,p=dlg)=>{const b=el('button',t,p);b.onclick=f;return b};
const show=()=>{if(!dlg.open)dlg.showModal()};
const go=to=>{dlg.close();[...document.querySelectorAll('#cards button')].find(b=>b.textContent.includes(to[0]))?.click();setTimeout(()=>[...document.querySelectorAll('nav button')].find(b=>b.dataset.s===to[1])?.click(),100)};
function article(a,back){dlg.replaceChildren();btn('← Назад',back||home);el('h3',a[1],dlg);const o=el('ol',null,dlg);a[2].forEach(t=>el('li',t,o));if(a[3])btn('Перейти к настройке',()=>go(a[3]));btn('Закрыть',()=>dlg.close());show()}
function home(){dlg.replaceChildren();el('h3','❓ Помощник и справочник',dlg);
 el('p','Напиши, что не получается. Помощник ищет по справочнику, это не искусственный интеллект.',dlg);
 const q=el('input',null,dlg);q.placeholder='например: не играет музыка';q.style.width='100%';const out=el('div',null,dlg);
 const find=()=>{out.replaceChildren();const words=q.value.toLowerCase().split(/\s+/).filter(w=>w.length>2).map(w=>w.slice(0,5));
  const score=a=>{const title=(a[0]+' '+a[1]).toLowerCase(),body=a[2].join(' ').toLowerCase();return words.reduce((s,w)=>s+(title.includes(w)?3:body.includes(w)?1:0),0)};
  const list=words.length?A.map(a=>[score(a),a]).filter(x=>x[0]).sort((x,y)=>y[0]-x[0]).map(x=>x[1]):A;let cat='';
  if(!list.length)el('p','Такого в справочнике нет. Напиши через «Дополнительно» → «Написать об ошибке или идее».',out);
  for(const a of list){if(!words.length&&a[0]!==cat){cat=a[0];el('h4',cat,out)}btn(a[1],()=>article(a),out).style.cssText='display:block;width:100%;text-align:left;margin:3px 0'}};
 q.oninput=find;find();
 btn('🩺 Что не так прямо сейчас?',async()=>{out.replaceChildren();el('p','⏳ Проверяю…',out);const d=await post({bot:'check'});out.replaceChildren();for(const c of d.checks){el('p',({ok:'✅ ',warn:'⚠️ ',err:'❌ '})[c.state]+c.text,out);
   const key=/Twitch/.test(c.text)?0:/Чат|остановлен/.test(c.text)?1:/OBS/.test(c.text)?5:/Плеер/.test(c.text)?2:-1;if(c.state!=='ok'&&key>=0)btn('Как исправить: '+A[key][1],()=>article(A[key]),out)}});
 el('h4','Готовые наборы и перенос настроек',dlg);
 for(const [id,title] of [['newbie','Для новичков'],['games','Игровые стримы'],['music','Музыкальные стримы'],['chat','Общение с чатом']])btn('📦 '+title,()=>preview({preset:id},title));
 btn('⬇ Сохранить настройки в файл',async()=>{const d=await post({eco:{action:'export'}});const a=el('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(d.pack,null,1)],{type:'application/json'}));a.download='stream-studio-nastroyki.json';a.click()});
 const file=el('input');file.type='file';file.accept='.json';file.onchange=async()=>{try{const t=await file.files[0].text();if(t.length>500000)throw 0;preview({pack:JSON.parse(t)},'Файл '+file.files[0].name)}catch{alert('Это не файл настроек Stream Studio')}};
 btn('⬆ Загрузить из файла (настройки или дополнение)',()=>file.click());
 el('h4','Расписание и обновления',dlg);btn('📅 Расписание стримов',schedule);
 btn('🔄 Проверить обновления',async()=>{await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"update":true}'});el('p','Ответ появится отдельным окном. В тестовой и браузерной версии обновления не проверяются.',dlg)});
 el('p','',dlg);btn('Закрыть',()=>dlg.close());show()}
async function preview(source,title){const d=await post({eco:{action:'preview',...source}});dlg.replaceChildren();btn('← Назад',home);el('h3',title,dlg);
 if(d.error)return void el('p','❌ '+d.error,dlg);if(!d.lines.length)return void el('p','Всё из этого набора у тебя уже есть.',dlg);
 el('p','Изменится только это. Ничего не удаляется, перед применением делается копия:',dlg);const u=el('ul',null,dlg);d.lines.forEach(t=>el('li',t,u));
 btn('Применить',async()=>{const r=await post({eco:{action:'apply',...source}});dlg.replaceChildren();el('p',r.error?'❌ '+r.error:'✅ Применено. Открой приложение заново, чтобы увидеть изменения в разделах.',dlg);btn('Обновить сейчас',()=>location.reload())});btn('Отмена',home)}
async function schedule(){const d=await post({eco:{action:'state'}});draw(d.schedule);function draw(list){dlg.replaceChildren();btn('← Назад',home);el('h3','📅 Расписание стримов',dlg);el('p','Приложение напомнит за 30 минут, если открыто.',dlg);
 for(const s of list){const r=el('p',`${new Date(s.time).toLocaleString('ru')} · ${s.title} `,dlg);btn('Удалить',async()=>draw((await post({eco:{action:'unplan',id:s.id}})).schedule),r)}
 const t=el('input',null,dlg);t.type='datetime-local';const n=el('input',null,dlg);n.placeholder='название';btn('Добавить',async()=>draw((await post({eco:{action:'plan',time:new Date(t.value).getTime(),title:n.value}})).schedule))}}
let S;try{S=await post({eco:{action:'state'}})}catch{return} // модератору не показываем
btn('❓ Помощь и наборы',home,document.getElementById('home'));
// помощь рядом с каждым разделом
const NEAR={'Подключение':0,'Чат':1,'Музыка':2,'Виджеты для OBS':4,'Мои виджеты':4,'OBS':5,'Эфир':5,'Свои награды':6,'Баллы и цены':6,'Баллы зрителей':8,'История':8,'Модераторы':11};
for(const h of document.querySelectorAll('h2')){const name=h.textContent.trim(),i=NEAR[name];const b=btn(i===undefined?'? Справка':'? Как настроить',()=>i===undefined?(home(),show()):article(A[i],()=>dlg.close()),h.parentElement);h.after(b)}
const remind=()=>post({eco:{action:'state'}}).then(d=>{for(const s of d.schedule){const left=s.time-Date.now(),key='seen'+s.id+s.time;if(left>0&&left<1800000&&!sessionStorage[key]){sessionStorage[key]=1;alert(`Скоро стрим «${s.title}»: начало в ${new Date(s.time).toLocaleTimeString('ru')}`)}}}).catch(()=>{});remind();setInterval(remind,60000);
window.helpArticles=A;
})();
