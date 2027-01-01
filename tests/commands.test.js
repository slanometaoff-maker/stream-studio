const test=require('node:test'),assert=require('assert'),fs=require('fs'),os=require('os'),path=require('path'),{execFileSync}=require('child_process');
test('все команды чата отвечают так же, как до разделения на модули',()=>{
  const d=fs.mkdtempSync(path.join(os.tmpdir(),'cm-'));
  const out=execFileSync(process.execPath,[path.join(__dirname,'fixtures','run-commands.js')],{env:{...process.env,BOT_DIR:d,BOT_PORT:'0'},encoding:'utf8'}).split('@@\n')[1];
  assert.equal(out,fs.readFileSync(path.join(__dirname,'fixtures','commands.txt'),'utf8').replace(/\r/g,''));
});
