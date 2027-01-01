// Шина событий: ошибка одного обработчика не останавливает остальные
module.exports=(onError=()=>{})=>{
  const subs=new Map();
  const fail=(event,e)=>onError('событие '+event,e);
  return {
    on(event,fn){if(!subs.has(event))subs.set(event,new Set());subs.get(event).add(fn);return ()=>subs.get(event).delete(fn);},
    emit(event,...args){for(const fn of subs.get(event)||[])try{const r=fn(...args);r?.catch?.(e=>fail(event,e));}catch(e){fail(event,e);}}
  };
};
