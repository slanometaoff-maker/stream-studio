const {app,BrowserWindow,dialog,screen,shell}=require('electron');
const TEST=app.getName()==='StreamStudioTest'; // тестовая сборка живёт отдельно и не трогает рабочие данные
app.setPath('userData',require('path').join(app.getPath('appData'),TEST?'TwitchBotTest':'TwitchBot'));
if(!app.requestSingleInstanceLock())app.quit();
else{
  const localData=()=>TEST?require('path').join(app.getPath('userData'),'local'):process.env.LOCALAPPDATA||'';
  let win,clips=null,manual=false,ready=false;
  const fs=require('fs'),path=require('path'),{spawn}=require('child_process');
  app.on('second-instance',()=>{win?.restore();win?.focus();});
  const box=(message,buttons=['OK'])=>dialog.showMessageBox(win,{type:'info',title:'Стрим Студия',message,buttons,cancelId:buttons.length-1});

  // Нарезки: живут внутри главного окна и продолжают работать, когда открыт другой раздел
  let view=false;
  const viewFile=()=>path.join(app.getPath('userData'),'clips-view.json');
  function place(){
    if(!win||win.isDestroyed())return;
    const visible=view&&!win.isMinimized(),b=win.getContentBounds(),top=52;
    const r=screen.dipToScreenRect(win,{x:b.x,y:b.y+top,width:b.width,height:b.height-top});
    fs.writeFileSync(viewFile(),JSON.stringify({visible,x:r.x,y:r.y,w:r.width,h:r.height}));
  }
  global.clipsView=on=>{
    view=on;
    const exe=path.join(process.resourcesPath,'narezki','NarezkiIzStrima.exe');
    if(on&&!fs.existsSync(exe))return 'Нарезки не найдены: переустанови приложение';
    place();
    if(on&&!clips){
      clips=spawn(exe,[],{stdio:'ignore',env:{...process.env,NAREZKI_BUNDLED:'1',...(TEST&&{LOCALAPPDATA:localData()}),NAREZKI_THEME:global.clipsTheme||'',NAREZKI_VIEW:viewFile(),
        NAREZKI_OWNER:String(win.getNativeWindowHandle().readBigUInt64LE())}});
      clips.on('exit',()=>clips=null);clips.on('error',()=>clips=null);
    }
    return 'ok';
  };

  global.openFolder=k=>{
    const work=path.join(localData(),'NarezkiIzStrima','work');
    const dir={out:path.join(work,'output'),vod:path.join(work,'vod'),data:app.getPath('userData'),app:path.dirname(process.execPath)}[k];
    if(!dir)return 'Нет такой папки';
    fs.mkdirSync(dir,{recursive:true});shell.openPath(dir);return 'ok';
  };

  // Обновления из GitHub Releases
  let updater=null;
  async function install(){
    const r=await box('Новая версия скачана. Приложение перезапустится, незаконченная нарезка прервётся. Если идёт стрим или нарезка, лучше нажать «Позже».',['Обновить сейчас','Позже']);
    if(r.response!==0)return;
    clips?.kill();
    updater.quitAndInstall();
  }
  function setupUpdates(){
    if(!app.isPackaged||TEST)return;
    updater=require('electron-updater').autoUpdater;
    updater.on('update-not-available',()=>{if(manual)box('У тебя последняя версия.');manual=false;});
    updater.on('update-available',i=>{if(manual)box(`Есть версия ${i.version}. Скачиваю, потом спрошу про установку.`);manual=false;});
    updater.on('update-downloaded',()=>{ready=true;install();});
    updater.on('error',e=>{if(manual)box('Не получилось проверить обновления: '+String(e.message).slice(0,200));manual=false;});
    updater.checkForUpdates().catch(()=>{});
  }
  global.pickUpdate=()=>{
    if(!updater)return;
    if(ready)return install();
    manual=true;updater.checkForUpdates().catch(()=>{});
  };

  app.whenReady().then(()=>{
    process.env.BOT_DIR=app.getPath('userData');
    process.env.NAREZKI_DATA=require('path').join(localData(),'NarezkiIzStrima');
    app.on('before-quit',()=>global.flushNow?.());
    const store=require('./storage')(app.getPath('userData'));global.restartApp=()=>{app.relaunch();app.quit();};
    process.on('uncaughtException',e=>store.log('сбой приложения',e)||dialog.showErrorBox('Ошибка',e.code==='EADDRINUSE'?'Порт 3000 занят: открыта другая Stream Studio (рабочая или тестовая) или старый бот. Закрой её и запусти снова.':e.message));
    const {safeStorage}=require('electron');
    if(safeStorage.isEncryptionAvailable())global.secure={enc:s=>safeStorage.encryptString(s).toString('base64'),dec:s=>safeStorage.decryptString(Buffer.from(s,'base64'))};
    global.focusApp=()=>{win?.restore();win?.show();win?.focus();};
    if(TEST){ // конфиг, скопированный прежними тестовыми сборками, откладываем один раз
      const fs2=require('fs'),dir=app.getPath('userData'),mark=require('path').join(dir,'own-auth'),cf=require('path').join(dir,'config.json');
      fs2.mkdirSync(dir,{recursive:true});if(!fs2.existsSync(mark)){if(fs2.existsSync(cf))fs2.renameSync(cf,cf+'.copied-old');fs2.writeFileSync(mark,'1');}
    }
    process.env.TMI=require.resolve('tmi.js');
    require('./bot.js');
    win=new BrowserWindow({width:1280,height:900,title:'Стрим Студия',autoHideMenuBar:true});
    win.webContents.setWindowOpenHandler(({url})=>{if(url.startsWith('http://localhost:3000/'))return {action:'allow'};if(url.startsWith('https://'))shell.openExternal(url);return {action:'deny'};});
    for(const e of ['move','resize','minimize','restore','maximize','unmaximize'])win.on(e,place);
    win.on('closed',()=>clips?.kill());
    win.webContents.on('will-navigate',(e,url)=>{if(!url.startsWith('http://localhost:3000/'))e.preventDefault();});
    setTimeout(()=>win.loadURL('http://localhost:3000'),500);
    setupUpdates();
    if(app.isPackaged){
      const icon=path.join(process.resourcesPath,'icon.ico');win.setIcon(icon);
      try{shell.writeShortcutLink(path.join(app.getPath('desktop'),TEST?'Стрим Студия ТЕСТ.lnk':'Стрим Студия.lnk'),'create',{target:process.execPath,icon,iconIndex:0});}catch(e){console.log(e.message)}
    }
  });
  app.on('window-all-closed',()=>app.quit());
}
