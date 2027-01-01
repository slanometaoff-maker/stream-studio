// Поиск и ссылки. Каждая ошибка имеет причину: network (сеть), source (сервис), track (трек), access (закрытый доступ)
class MusicError extends Error{constructor(kind,message){super(message);this.kind=kind;}}
const no=(kind,message)=>{throw new MusicError(kind,message);};
const SERVICES=[['spotify.com','Spotify'],['soundcloud.com','SoundCloud'],['music.yandex','Яндекс.Музыка'],['vk.','VK Музыка']];
module.exports=({fetch:f=(...a)=>fetch(...a)}={})=>{
  async function get(url,service,opt={}){
    for(let attempt=0;;attempt++){
      let r;try{r=await f(url,{...opt,signal:AbortSignal.timeout(10000)});}
      catch{if(attempt)no('network',`нет связи с ${service}, проверь интернет`);continue;} // один повтор при сбое сети
      if(r.status===429||r.status>=500)no('source',`${service} временно не отвечает, попробуй позже`);
      if(r.status===401||r.status===403)no('access',`${service} не даёт доступ: трек закрыт или запрещено встраивание`);
      if(r.status===404||r.status===400)no('track',`трек на ${service} удалён или ссылка неверна`);
      if(r.ok===false)no('source',`${service} ответил ошибкой ${r.status}`);
      return r;
    }
  }
  async function search(q){
    const html=await(await get('https://www.youtube.com/results?search_query='+encodeURIComponent(q),'YouTube',{headers:{Cookie:'SOCS=CAI','Accept-Language':'ru'}})).text();
    const id=html.match(/"videoRenderer":\{"videoId":"([\w-]{11})"/)?.[1];
    if(id)return id;
    if(!html.includes('ytInitialData'))no('source','YouTube не показал результаты (проверка или изменённая страница), пришли прямую ссылку на видео');
    no('track','по этому запросу на YouTube ничего не нашлось');
  }
  async function title(text){
    let url;try{url=new URL(String(text).trim());}catch{return {title:text};}
    if(!/^https?:$/.test(url.protocol))return {title:text};
    const host=url.hostname.replace(/^(www|m|on|open)\./,'');
    if(!/^(spotify\.com|music\.yandex\.(ru|com|by|kz)|vk\.(com|ru)|soundcloud\.com)$/.test(host))no('track','такие ссылки не поддерживаются: YouTube, Spotify, SoundCloud, Яндекс, ВК или название');
    url.protocol='https:';
    const source=SERVICES.find(s=>host.startsWith(s[0]))[1];
    let name,cover;
    if(url.hostname==='soundcloud.com'){const j=await(await get('https://soundcloud.com/oembed?format=json&url='+encodeURIComponent(url),source)).json();name=j.title;cover=j.thumbnail_url;}
    else{
      const html=await(await get(url,source,{headers:{'User-Agent':'facebookexternalhit/1.1','Accept-Language':'ru'}})).text();
      const og=k=>html.match(new RegExp('property="og:'+k+'" content="([^"]*)"'))?.[1];
      name=og('title');cover=og('image')?.replace('%%','400x400').replace(/^\/\//,'https://').replace(/&amp;/g,'&');
      if(name&&host==='spotify.com')name+=' '+(og('description')||'').split('·')[0];
    }
    if(!name||/captcha|вконтакте|^vk\b|web player|not found|^яндекс[ .]музыка/i.test(name))no('source',`${source} не отдал название трека, напиши заказ словами`);
    return {title:name.replace(/&amp;/g,'&').replace(/&#0?39;|&#x27;/g,"'").replace(/&quot;/g,'"'),cover,source};
  }
  async function video(id){return (await(await get('https://www.youtube.com/oembed?format=json&url=https://youtu.be/'+id,'YouTube')).json()).title;}
  return {search,title,video,get,MusicError};
};
