(async()=>{
const api=async com=>(await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({com})})).json();
let D;try{D=await api({action:'state'})}catch{return} // только для стримера
const el=(t,x,p)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;p?.append(e);return e};
const dlg=el('dialog',null,document.body);dlg.style.cssText='max-width:700px;width:94%;max-height:88vh;line-height:1.5';
const btn=(t,f,p=dlg)=>{const b=el('button',t,p);b.onclick=f;return b};
const send=async(x,ok)=>{D=await api(x);list(D.error?'❌ '+D.error:ok)};
function list(note){dlg.replaceChildren();el('h3','🏆 Сообщество',dlg);if(note)el('p',note,dlg);
 el('p','Зрители выполняют задания и получают баллы, опыт и предметы. Команды чата: !задания !профиль !уровень !инвентарь !сезон.',dlg);
 el('h4','Задания',dlg);for(const t of D.tasks){const r=el('p',`${t.on?'🟢':'⚪'} ${t.name}: ${D.types[t.type]} ${t.goal}, ${D.periods[t.period]} (выполнили: ${t.winners}) `,dlg);btn('Изменить',()=>edit(t),r);
  btn('Удалить',()=>confirm(`Удалить задание «${t.name}»? Выданные награды останутся у зрителей.`)&&send({action:'delTask',id:t.id},'Удалено'),r)}
 el('p','Создать из шаблона (всё можно поменять):',dlg);D.templates.forEach(t=>btn('➕ '+t.name,()=>edit(t)));btn('➕ Своё задание',()=>edit({type:'messages',goal:10,period:'day',points:100,xp:20}));
 el('h4',`Сезон ${D.season.no}`,dlg);el('p',D.top.map(([n,x],i)=>`${i+1}) ${n}: ${x}`).join(' · ')||'Опыта в этом сезоне пока нет',dlg);
 btn('Начать новый сезон',()=>confirm('Начать новый сезон? Таблица сезона сохранится в архив и обнулится. Баллы, уровни, предметы и ачивки останутся.')&&send({action:'season'},'✅ Новый сезон начат'));
 el('h4','Профиль зрителя',dlg);const nick=el('input',null,dlg);nick.placeholder='ник зрителя';const out=el('div',null,dlg);
 btn('Показать',async()=>{const p=(await api({action:'profile',name:nick.value})).profile;out.replaceChildren();if(!p)return void el('p','Такого зрителя пока нет',out);
  el('p',`Уровень ${p.level}, опыт ${p.xp}, баллы ${p.points}, серия ${p.streak}. Ачивки: ${p.ach.join(', ')||'нет'}. Предметы: ${p.inv.map(i=>i.name).join(', ')||'нет'}. Сообщений ${p.stat.messages||0}, команд ${p.stat.commands||0}, заданий ${p.stat.tasks||0}.`,out);
  const item=el('input',null,out);item.placeholder='название предмета';btn('Выдать предмет',()=>send({action:'give',name:p.name,item:item.value},'✅ Предмет выдан'),out)});
 el('h4','Готовые награды за баллы',dlg);for(const [name,price,text] of [['Выбрать игру',2000,'выбирает следующую игру'],['Привет на стриме',300,'просит передать привет'],['Вопрос стримеру',500,'задаёт вопрос']])btn(`➕ ${name} (${price})`,()=>send({action:'addReward',reward:{name,price,text}},'✅ Награда добавлена, изменить можно в «Свои награды»'));
 el('p','',dlg);btn('Закрыть',()=>dlg.close())}
function edit(t){dlg.replaceChildren();el('h3',t.id?'Изменить задание':'Новое задание',dlg);const f={};
 const field=(key,label,hint,type='text',options)=>{const l=el('label',label,dlg);l.style.display='block';const i=el(options?'select':'input',null,l);if(options)for(const [v,n] of Object.entries(options))i.add(new Option(n,v));else i.type=type;i.style.marginLeft='8px';i.value=t[key]??(options?Object.keys(options)[0]:'');el('small',hint,l).style.cssText='display:block;opacity:.7';f[key]=i};
 field('name','Название','Так задание увидят зрители в !задания.');field('desc','Описание','Коротко, что сделать (для тебя).');
 field('type','Условие','Что должен делать зритель.','text',D.types);field('goal','Сколько раз','Для просмотра это минуты.','number');
 field('period','Срок','Как часто задание начинается заново.','text',D.periods);field('until','Действует до','Пусто = бессрочно.','date');
 field('points','Награда: баллы','Начисляются один раз за срок.','number');field('xp','Награда: опыт','Опыт повышает уровень.','number');
 field('item','Награда: предмет','Попадёт в инвентарь. Можно оставить пустым.');field('ach','Награда: ачивка','Название ачивки. Можно оставить пустым.');
 field('limit','Ограничение: сколько раз можно выполнить всего','0 = без ограничения. Считаются все выполнения всех зрителей.','number');
 field('on','Включено','Выключенное задание не считается.','text',{'true':'да','false':'нет'});f.on.value=String(t.on!==false);
 btn('Сохранить',()=>send({action:'saveTask',task:{...Object.fromEntries(Object.entries(f).map(([k,i])=>[k,i.value])),id:t.id,on:f.on.value==='true'}},'✅ Задание сохранено'));btn('Отмена',()=>list())}
btn('🏆 Сообщество',async()=>{D=await api({action:'state'});list();dlg.showModal()},document.getElementById('home'));
})();
