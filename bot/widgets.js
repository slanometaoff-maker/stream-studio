// Виджеты: что это, какой адрес, какие настройки. Адреса и размеры прежние.
const num=(label,def,min,max)=>({label,def,min,max,type:'number'}),flag=(label,def)=>({label,def,type:'checkbox'});
const LIST={
  music:{name:'Музыкальный плеер',path:'/music',size:'600 × 340',what:'Играет заказанные треки. Без него музыки не слышно.',
    fields:{player:{label:'Вид плеера',def:'big',type:'select',options:{big:'Большой (видео)',small:'Маленький (обложка)'}},volume:num('Громкость музыки',30,0,100)}},
  alerts:{name:'Награды и мои картинки',path:'/widget',size:'как холст OBS, например 1920 × 1080',what:'Показывает купленные награды и постоянные картинки из «Мои виджеты».',
    fields:{fxVol:num('Громкость наград',100,0,100),fxOff:flag('Временно выключить',false)}},
  chibi:{name:'Чибики на экране',path:'/chibi',size:'как холст OBS, например 1920 × 1080',what:'Человечки зрителей, которые гуляют по экрану.',
    fields:{on:flag('Включены',true),bubbles:flag('Текст из чата над головой',true),size:num('Размер, %',100,30,300),max:num('Сколько максимум',20,1,60),x:num('Отступ слева, %',0,0,95),y:num('Отступ сверху, %',70,0,95),w:num('Ширина территории, %',100,5,100),h:num('Высота территории, %',28,0,100)}},
  chatbox:{name:'Чат на экране',path:'/chat',size:'500 × 700',what:'Сообщения зрителей твоего чата поверх стрима.',
    fields:{count:num('Сколько сообщений',8,1,30),size:num('Размер шрифта',20,12,60),fade:num('Исчезать через секунд (0 = не исчезать)',30,0,600)}},
  viewers:{name:'Счётчик зрителей',path:'/viewers',size:'400 × 120',what:'Показывает число зрителей.',fields:{}}
};
// где лежит каждая настройка в data.json (как и раньше)
const place=(db,id,key)=>id==='chibi'||id==='chatbox'?[db[id]||={},key]:key==='volume'?[db.settings,'volume']:[db,key];
const get=(db,id)=>Object.fromEntries(Object.entries(LIST[id].fields).map(([k,f])=>{const [o,n]=place(db,id,k);return [k,o[n]??f.def];}));
function clean(id,key,v){
  const f=LIST[id].fields[key];
  if(f.type==='checkbox')return !!v;
  if(f.type==='select')return Object.hasOwn(f.options,v)?v:f.def;
  return Math.max(f.min,Math.min(f.max,Number(v)||0));
}
function set(db,id,values){
  const before=get(db,id);
  for(const k of Object.keys(LIST[id].fields))if(values[k]!==undefined){const [o,n]=place(db,id,k);o[n]=clean(id,k,values[k]);}
  if(JSON.stringify(before)!==JSON.stringify(get(db,id)))(db.widgetUndo||={})[id]=before;
}
module.exports={LIST,get,set,
  reset:(db,id)=>set(db,id,Object.fromEntries(Object.entries(LIST[id].fields).map(([k,f])=>[k,f.def]))),
  undo:(db,id)=>db.widgetUndo?.[id]&&set(db,id,db.widgetUndo[id])};
