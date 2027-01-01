(async()=>{
const el=(t,x,p)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;p?.append(e);return e};
const h2=name=>[...document.querySelectorAll('h2')].find(h=>h.textContent.trim()===name);
// настройки по своим разделам: элементы переезжают, их работа не меняется
const move=(node,name,label)=>{const s=h2(name)?.closest('section');if(!node||!s||s.contains(node))return;if(label&&!s.querySelector('[data-block="'+label+'"]'))el('h3',label,s).dataset.block=label;s.append(node)};
const place=()=>{move(document.getElementById('songPrice')?.closest('label'),'Музыка','Цена заказа');move(document.querySelector('button[data-w="music"]'),'Музыка','Плееры');
 move(document.getElementById('obsp')?.closest('label'),'OBS','Пароль OBS');move(document.getElementById('vcopy')?.parentElement,'Виджеты для OBS','Счётчик зрителей')};
const HELP={'Музыка':'Зрители заказывают треки командой !заказ. Здесь цена, плеер, очередь, плейлисты и голосования. Если что-то не работает, нажми «Мастер музыки и проверка».','Виджеты для OBS':'Виджет это страница, которую OBS показывает источником «Браузер». Кнопка «Центр виджетов» даёт ссылку, предпросмотр, настройки и проверку.','Мои виджеты':'Твои картинки и видео поверх стрима. Они показываются виджетом «Награды и мои картинки».','OBS':'Связь с OBS нужна, чтобы бот переключал сцены и источники. Начни с «Мастера подключения OBS».'};
for(const [name,text] of Object.entries(HELP)){const h=h2(name);if(h){const b=el('button','? Помощь');b.onclick=()=>alert(text);h.after(b)}}
place();setTimeout(place,700);setTimeout(place,2500);
const api=async juke=>(await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({juke})})).json();
let D;try{D=await api({action:'state'})}catch{return}
const dlg=el('dialog',null,document.body);dlg.style.cssText='max-width:660px;width:92%;max-height:85vh;line-height:1.5';
const btn=(t,f,p=dlg)=>{const b=el('button',t,p);b.onclick=f;return b};
const send=async q=>{D=await api(q);draw()};
function draw(){dlg.replaceChildren();el('h3','📜 Плейлисты, голосования и история',dlg);if(D.error)el('p','❌ '+D.error,dlg);
 el('h4','Голосования',dlg);const a=el('label','Пропуск по голосам (!голосскип): сколько голосов нужно, 0 = выключено ',dlg),n=el('input',null,a);n.type='number';n.min=0;n.value=D.voteSkip;
 const b=el('label','Зрители выбирают следующий трек (!голос номер) ',dlg),c=el('input',null,b);b.style.display='block';c.type='checkbox';c.checked=D.voteNext;
 btn('Сохранить',()=>send({action:'votes',skip:+n.value,next:c.checked}));el('p','Пропуск по голосам баллы не возвращает.',dlg);
 el('h4','Плейлисты',dlg);const name=el('input',null,dlg);name.placeholder='название';const link=el('input',null,dlg);link.placeholder='ссылка или название трека';
 btn('Добавить трек',()=>send({action:'add',name:name.value,text:link.value}));btn('Сохранить очередь',()=>send({action:'save',name:name.value}));
 for(const l of D.playlists){const r=el('p',`${l.name} (${l.tracks.length}) `,dlg);btn('▶ В очередь',()=>send({action:'play',name:l.name}),r);btn('Удалить',()=>confirm('Удалить плейлист?')&&send({action:'remove',name:l.name}),r)}
 el('h4','История',dlg);if(!D.history.length)el('p','Пока пусто',dlg);for(const h of D.history)el('p',`${new Date(h.ended).toLocaleString('ru')} · ${h.status==='done'?'сыгран':'отменён'} · ${h.title} (${h.by})`,dlg);
 btn('Закрыть',()=>dlg.close())}
const open=el('button','📜 Плейлисты, голосования, история');open.onclick=async()=>{D=await api({action:'state'});draw();dlg.showModal()};h2('Музыка')?.after(open);
})();
