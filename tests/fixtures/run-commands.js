// Прогоняет все команды чата через бота и печатает ответы. Случайность и время зафиксированы.
const fs=require('fs'),path=require('path'),d=process.env.BOT_DIR;
let seed=7;Math.random=()=>(seed=(seed*16807)%2147483647)/2147483647;
const T=1800000000000;let t=0;Date.now=()=>T+(t+=7);
global.fetch=async()=>({ok:true,status:200,json:async()=>({title:'Песня',data:[],login:'me'}),text:async()=>''});
const out=[];
fs.writeFileSync(path.join(d,'tmi.js'),"module.exports={Client:class{on(e,h){if(e==='message')global.msg=h}connect(){return Promise.resolve()}disconnect(){return Promise.resolve()}say(c,t){global.said(t);return Promise.resolve()}}};");
process.env.TMI=path.join(d,'tmi.js');global.said=x=>out.push('  '+x);
const u=(points=1000)=>({points,bonusAt:0,streak:3,ach:['первый'],roles:[{name:'VIP'}]});
fs.writeFileSync(path.join(d,'config.json'),'{"channel":"me","botName":"me","token":"x"}');
fs.writeFileSync(path.join(d,'data.json'),JSON.stringify({users:{me:u(),a:u(),b:u(),c:u(10),e:u(),f:u(),g:u(),h:u(),i:u(),j:u(),k:u()},rewards:[{name:'чай',price:100,text:'держи'}],own:[{name:'привет',reply:'и тебе привет',list:''}],fun:{on:true,rtp:95,max:100},game:{type:'auction',mode:'max',word:'',lots:{},bets:[],ends:1900000000000},pred:{title:'Кто',options:['да','нет'],ends:1900000000000,bets:{}},settings:{per:10,minutes:5,bonus:50,bonusMinutes:15,songPrice:50,volume:30}}));
require(path.resolve(__dirname,'../../bot.js'));
const script=[['a','!команды'],['a','!баллы'],['a','!бонус'],['a','!бонус'],['b','!награды'],['b','!купить чай'],['c','!купить чай'],['b','!купить нет'],['e','!чай'],['e','!награды чай'],
 ['a','!серия'],['a','!роль'],['a','!ачивки'],['a','!игры'],['f','!заказ https://youtu.be/abcdefghijk'],['c','!заказ https://youtu.be/abcdefghijk'],['f','!заказ'],['g','!песня'],['g','!очередь'],['a','!заказ https://youtu.be/bbbbbbbbbbb'],['a','!скип 1'],['me','!скип'],['me','!песня'],
 ['me','!громкость 40'],['g','!громкость'],['me','!дать e 25'],['g','!дать e 25'],['e','!баллы'],['g','!привет'],['g','!ставка 10 дота'],['g','!прогноз 1 10'],['g','!монетка 10'],['g','!слоты 10'],['g','!21 10'],['g','!ракетка 10'],['g','!ещё'],['g','!стоп'],['g','!points'],['g','!баланс'],['g','!cat Just Chatting'],['g','привет всем'],['g','!нетакой'],['h','!монетка 10'],['i','!слоты 10'],['j','!21 10'],['j','!ещё'],['j','!хватит'],['k','!ракетка 10 2'],['h','!ставка 50 дота'],['i','!прогноз 1 10'],['i','!прогноз 2 10']];
(async()=>{await new Promise(r=>setTimeout(r,200));let n=0;
  for(const [name,text] of script){out.push(name+': '+text);global.msg('#me',{username:name,'display-name':name,id:'m'+n++,mod:false},text,false);await new Promise(r=>setTimeout(r,60));}
  const data=JSON.parse(fs.readFileSync(path.join(d,'data.json')));
  global.flushNow?.();const after=JSON.parse(fs.readFileSync(path.join(d,'data.json')));
  out.push('БАЛЛЫ '+Object.entries(after.users).map(([k,v])=>k+':'+v.points).join(' '));
  process.stdout.write('@@\n'+out.join('\n')+'\n');process.exit(0);})();
