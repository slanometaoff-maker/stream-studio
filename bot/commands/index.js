// Реестр команд. Новая группа команд: файл в этой папке и строка в списке ниже.
module.exports=(onError=()=>{})=>{
  const all=new Map();
  const register=group=>{for(const [key,run] of Object.entries(group)){if(all.has(key))throw new Error('Команда уже есть: '+key);all.set(key,run);}};
  for(const g of ['info','points','rewards','music','community'])register(require('./'+g));
  return {register,has:key=>all.has(key),keys:()=>[...all.keys()],
    run(key,k){const fn=all.get(key);if(!fn)return;const fail=e=>onError('команда '+key,e);
      try{const r=fn(k);r?.catch?.(fail);}catch(e){fail(e);}}};
};
