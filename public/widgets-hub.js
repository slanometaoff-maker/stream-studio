(async()=>{
const api=async hub=>(await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({hub})})).json();
let D;try{D=await api({action:'state'})}catch{return} // модератор настройки виджетов не меняет
const el=(t,x,p)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;p?.append(e);return e};
const dlg=el('dialog',null,document.body);dlg.style.cssText='max-width:720px;width:94%;max-height:88vh;line-height:1.5';
function list(){dlg.replaceChildren();el('h3','🖼 Виджеты для стрима',dlg);
 el('p','Виджет это маленькая веб-страница, которую OBS показывает поверх игры. Для этого в OBS есть источник «Браузер» (Browser Source): ему нужна только ссылка.',dlg);
 for(const w of D.list){const b=el('button',`${w.open?'🟢':'⚪'} ${w.name}`,dlg);b.style.cssText='display:block;width:100%;text-align:left;margin:4px 0';b.onclick=()=>one(w.id)}
 el('p','🟢 открыт сейчас, ⚪ не открыт.',dlg);
 if(window.openObsWizard)el('button','🔌 Мастер OBS WebSocket (нужен только для переключения сцен)',dlg).onclick=()=>{dlg.close();window.openObsWizard()};
 el('button','Закрыть',dlg).onclick=()=>dlg.close()}
function one(id,note){const w=D.list.find(x=>x.id===id);dlg.replaceChildren();el('button','← Все виджеты',dlg).onclick=list;el('h3',w.name,dlg);el('p',w.what,dlg);
 const link=el('input',null,dlg);link.value=w.url;link.readOnly=true;link.style.width='70%';
 el('button','Копировать ссылку',dlg).onclick=e=>{navigator.clipboard.writeText(w.url);e.target.textContent='Скопировано'};
 const how=el('details',null,dlg);el('summary','Как добавить в OBS?',how);const ol=el('ol',null,how);
 ['Открой OBS. Stream Studio тоже должна быть открыта.','Внизу в окне «Источники» нажми «+» и выбери «Браузер».','Назови источник, например «'+w.name+'», и нажми ОК.','В поле «URL» вставь ссылку выше.','Ширина и высота: '+w.size+'.',...(id==='music'||id==='alerts'?['Поставь галочку «Управлять аудио через OBS», чтобы зрители слышали звук.']:[]),'Нажми ОК и вернись сюда: «Проверить» должно показать, что виджет открыт.'].forEach(t=>el('li',t,ol));
 const res=el('p',note||'',dlg);res.style.fontWeight='600';
 el('button','Проверить',dlg).onclick=async()=>{D=await api({action:'check',id});const x=D.list.find(v=>v.id===id);one(id,!x.file?'❌ Файл виджета пропал: переустанови приложение':x.open?'✅ Виджет открыт (в OBS или браузере)':'⚠️ Виджет работает, но нигде не открыт. Проверь ссылку в источнике «Браузер».')};
 const view=el('div',null,dlg);
 el('button','Предпросмотр',dlg).onclick=()=>{view.replaceChildren();
  if(id==='music'){const c=el('div','♪ СЕЙЧАС ИГРАЕТ · пример · заказал зритель',view);c.style.cssText='padding:14px;border-radius:12px;background:#111;color:#ffd43b';el('small',' Настоящий плеер здесь не открывается, чтобы музыка не играла дважды.',view);return}
  const f=el('iframe',null,view);f.src=new URL(w.url).pathname+'?preview'+(id==='chibi'||id==='chatbox'?'#test':'');f.style.cssText='width:100%;height:300px;border:1px dashed gray;background:#333';
  if(id==='alerts')el('small','Пусто, пока нет постоянных картинок или купленной награды.',view)};
 const keys=Object.keys(w.fields);if(!keys.length)return void el('p','Настроек нет.',dlg);
 el('h4','Настройки',dlg);const inputs={};
 for(const k of keys){const f=w.fields[k],l=el('label',f.label+' ',dlg);l.style.display='block';const i=el(f.type==='select'?'select':'input',null,l);
  if(f.type==='select')for(const [v,t] of Object.entries(f.options))i.add(new Option(t,v));else{i.type=f.type;if(f.type==='number'){i.min=f.min;i.max=f.max}}
  f.type==='checkbox'?i.checked=w.values[k]:i.value=w.values[k];inputs[k]=i}
 const act=async(action,values,text)=>{D=await api({action,id,values});one(id,text)};
 el('button','Сохранить',dlg).onclick=()=>act('set',Object.fromEntries(keys.map(k=>[k,w.fields[k].type==='checkbox'?inputs[k].checked:inputs[k].value])),'✅ Сохранено');
 const undo=el('button','↩ Вернуть прежние',dlg);undo.disabled=!w.canUndo;undo.onclick=()=>act('undo',null,'✅ Вернул прежние настройки');
 el('button','Вернуть обычные',dlg).onclick=()=>{if(confirm('Вернуть настройки этого виджета к обычным?'))act('reset',null,'✅ Настройки обычные. Передумал? Нажми «Вернуть прежние».')}}
dlg.onclose=()=>dlg.replaceChildren(); // чтобы предпросмотр не работал в фоне
const open=async()=>{D=await api({action:'state'});list();dlg.showModal()};
el('button','🖼 Виджеты',document.getElementById('home')).onclick=open;
[...document.querySelectorAll('h2')].find(h=>h.textContent.trim()==='Виджеты для OBS')?.after(Object.assign(el('button','🖼 Центр виджетов'),{onclick:open}));
})();
