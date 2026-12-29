// Защита данных: безопасная запись, копии, восстановление, журнал, учёт баллов
const fs=require('fs'),path=require('path');
module.exports=function(DIR){
  const BK=path.join(DIR,'backups'),ERR=path.join(DIR,'errors.log'),OPS=path.join(DIR,'points.log'),FILES=['data.json','config.json'];
  const notices=[],secrets=new Set();let lastHash='';
  const stamp=()=>new Date().toISOString().replace(/[:.]/g,'-');
  const clean=t=>{t=String(t).replace(/(oauth:|OAuth |Bearer |access_token=)[\w-]+/gi,'$1***');for(const s of secrets)t=t.split(s).join('***');return t;};
  function append(file,line){try{fs.mkdirSync(DIR,{recursive:true});if(fs.existsSync(file)&&fs.statSync(file).size>2e6)fs.renameSync(file,file+'.1');fs.appendFileSync(file,line+'\n');}catch{}}
  const log=(where,e)=>append(ERR,clean(`${new Date().toISOString()} [${where}] ${e?.stack||e}`));
  const valid={'data.json':v=>!!v&&typeof v==='object'&&!Array.isArray(v)&&!!v.users&&typeof v.users==='object','config.json':v=>!!v&&typeof v==='object'&&!Array.isArray(v)};
  const read=(file,name)=>{try{const v=JSON.parse(fs.readFileSync(file,'utf8'));return valid[name](v)?v:null;}catch{return null;}};
  function write(file,value){
    const text=JSON.stringify(value);JSON.parse(text);
    const tmp=file+'.tmp',fd=fs.openSync(tmp,'w');
    try{fs.writeFileSync(fd,text);fs.fsyncSync(fd);}finally{fs.closeSync(fd);}
    for(let i=0;;i++){try{return fs.renameSync(tmp,file);}catch(e){if(i>=5)throw e;Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,60);}} // антивирус может ненадолго держать файл
  }
  const list=()=>{try{return fs.readdirSync(BK).filter(n=>/^\d{4}-/.test(n)).sort().reverse();}catch{return [];}};
  function backup(reason){
    const good=FILES.filter(n=>read(path.join(DIR,n),n));if(!good.length)return null;
    const hash=good.map(n=>fs.readFileSync(path.join(DIR,n),'utf8')).join('\0');
    if(reason==='auto'&&hash===lastHash)return null;
    const id=`${stamp()}_${reason}`,dir=path.join(BK,id);fs.mkdirSync(dir,{recursive:true});
    for(const n of good)fs.copyFileSync(path.join(DIR,n),path.join(dir,n));lastHash=hash;return id;
  }
  function load(name,fallback){
    const file=path.join(DIR,name),exists=fs.existsSync(file);
    if(exists){const v=read(file,name);if(v)return v;}
    const older=(()=>{try{return fs.readdirSync(DIR).filter(n=>name==='data.json'&&/^data\.before-.*\.json$/.test(n)).map(n=>path.join(DIR,n)).sort((a,b)=>fs.statSync(b).mtimeMs-fs.statSync(a).mtimeMs);}catch{return [];}})();
    const sources=[file+'.tmp',...list().map(id=>path.join(BK,id,name)),...older];
    const from=sources.find(s=>read(s,name));
    if(!exists&&!from)return fallback; // первый запуск
    if(exists){fs.mkdirSync(path.join(BK,'damaged'),{recursive:true});fs.copyFileSync(file,path.join(BK,'damaged',`${stamp()}_${name}`));}
    const v=from?read(from,name):fallback;write(file,v);
    const what=name==='data.json'?'Баллы и настройки':'Подключение';
    notices.push(from?`${what}: файл был повреждён или пропал, восстановлено из последней копии. Проверь баллы и настройки.`:`${what}: файл повреждён, а копий нет. Начато с пустого, повреждённый файл сохранён в backups/damaged.`);
    log('восстановление',`${name} <- ${from?path.relative(DIR,from):'пусто'}`);return v;
  }
  // part: all | points | settings. Перед восстановлением всегда делается копия нынешнего
  function restore(id,part){
    if(!list().includes(id))throw new Error('Такой копии нет');
    const old=read(path.join(BK,id,'data.json'),'data.json'),now=read(path.join(DIR,'data.json'),'data.json')||{users:{}};
    if(!old)throw new Error('Эта копия повреждена, выбери другую');
    if(!['all','points','settings'].includes(part))throw new Error('Неизвестный вариант');
    backup('before-restore');
    write(path.join(DIR,'data.json'),part==='all'?old:part==='points'?{...now,users:old.users}:{...old,users:now.users,game:now.game,pred:now.pred});
    const cfg=read(path.join(BK,id,'config.json'),'config.json');
    if(cfg&&part!=='points')write(path.join(DIR,'config.json'),cfg);
  }
  let prev=null;
  // Сверяет баллы с прошлой записью: не даёт уйти в минус и пишет каждое изменение в points.log
  function points(users,why){
    const next={};let changed=false;
    for(const [n,u] of Object.entries(users)){
      if(!Number.isFinite(u.points)||u.points<0){log('баллы',`неверный баланс у ${n}: ${u.points}`);u.points=prev?.[n]??0;}
      next[n]=u.points;
      if(prev&&next[n]!==(prev[n]??0)){changed=true;append(OPS,JSON.stringify({t:new Date().toISOString(),user:n,from:prev[n]??0,to:next[n],why:why||'начисление или действие с панели'}));}
    }
    prev=next;return changed;
  }
  const tail=(file,n)=>{try{return fs.readFileSync(file,'utf8').trim().split('\n').slice(-n).reverse();}catch{return [];}};
  return {DIR,BK,write,load,backup,restore,list,log,points,notices,secrets,errors:()=>tail(ERR,30),ops:()=>tail(OPS,50)};
};
