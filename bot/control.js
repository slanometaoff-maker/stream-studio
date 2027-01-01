// Управление ботом: запуск, остановка, перезапуск, переподключение, проверка
module.exports=({connect,disconnect,refresh,checks,bus})=>{
  let running=true;
  const go=(value,message)=>{running=value;value?connect():disconnect();bus.emit('bot:state',{running});return message;};
  return {get running(){return running;},
    start:()=>go(true,'Бот запускается'),
    stop:()=>go(false,'Бот остановлен: в чат не отвечает и баллы не начисляет. Панель, плеер и виджеты работают.'),
    async restart(){go(false);await refresh();return go(true,'Бот перезапускается');},
    reconnect(){if(!running)return 'Бот остановлен, сначала нажми «Запустить»';connect();return 'Переподключаюсь к чату';},
    check:()=>checks()};
};
