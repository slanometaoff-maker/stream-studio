// Заказы музыки на диске. Лежат в том же data.json, что и баллы: списание и заказ пишутся одной записью.
const LIVE=['wait','playing'],ok=o=>!!o&&Number.isInteger(o.id)&&typeof o.video==='string'&&!!o.video;
function reconcile(db,queue,current){
  const old=Array.isArray(db.orders)?db.orders:[];
  const live=[...(current?[{...current,status:'playing'}]:[]),...queue.map(t=>({...t,status:'wait'}))],ids=new Set(live.map(t=>t.id));
  const rest=old.filter(o=>!ids.has(o?.id)).map(o=>{
    if(!ok(o)||!LIVE.includes(o.status))return o; // непонятные записи не трогаем
    const refunded=(db.history||[]).some(h=>h.o&&h.track===o.id&&h.done);
    return {...o,status:refunded||o.status==='wait'?'cancel':'done',ended:Date.now()};
  });
  const next=[...rest.slice(-500),...live];
  if(JSON.stringify(next)===JSON.stringify(old))return false;
  db.orders=next;return true;
}
function restore(db){
  const seen=new Set();let current=null;const queue=[];
  for(const o of db.orders||[]){
    if(!ok(o)||!LIVE.includes(o.status)||seen.has(o.id))continue;
    seen.add(o.id);const {status,...track}=o;
    if(status==='playing'&&!current)current=track;else queue.push(track);
  }
  if(!current)current=queue.shift()||null; // иначе после сбоя очередь стояла бы без дела
  const nextId=Math.max(0,...(db.orders||[]).map(o=>o?.id||0),...(db.history||[]).map(h=>h.track||0))+1;
  return {current,queue,nextId};
}
// Только находит подозрительное, ничего не удаляет и не исправляет
function check(db){
  const out=[],add=(text,refund)=>out.push({text,refund}),users=db.users||{},names={};
  for(const [n,u] of Object.entries(users)){
    if(!Number.isInteger(u?.points)||u.points<0)add(`Странный баланс у ${n}: ${u?.points}`);
    const k=n.toLowerCase();if(names[k])add(`Два зрителя с почти одинаковым ником: ${names[k]} и ${n}`);names[k]=n;
  }
  for(const r of db.rewards||[])if(!(Number(r.price)>=0))add(`У награды «${r.name}» непонятная цена`);
  const ids=new Set();
  for(const o of db.orders||[]){
    if(!ok(o)||![...LIVE,'done','cancel'].includes(o.status))add('Повреждённая запись заказа музыки');
    else if(ids.has(o.id))add(`Заказ №${o.id} записан дважды`);
    ids.add(o?.id);
  }
  for(const h of db.history||[]){
    if(h.cost&&h.user&&!users[h.user])add(`В истории есть зритель, которого нет в базе: ${h.user}`);
    if(h.o&&h.cost&&!h.done&&!ids.has(h.track))add(`${h.user} заплатил ${h.cost}, но трека нет в очереди: «${h.text}»`,h.id);
  }
  return out;
}
module.exports={reconcile,restore,check};
