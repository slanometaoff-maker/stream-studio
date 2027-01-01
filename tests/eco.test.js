const test=require('node:test'),assert=require('assert'),eco=require('../bot/eco');
const base=()=>({users:{a:{points:5}},settings:{songPrice:200},rewards:[{name:'Привет на стриме',price:1}],obs:'x',live:{obsPass:'secret'}});
test('набор показывает изменения, ничего не удаляет и не заменяет',()=>{
  for(const [id,p] of Object.entries(eco.PRESETS)){const db=base(),plan=eco.plan(db,p.pack),before=JSON.stringify(db);assert(plan.lines.length,id);assert.equal(JSON.stringify(db),before);
    plan.apply();assert.equal(db.users.a.points,5);assert.equal(db.rewards[0].price,1);assert.equal(eco.plan(db,p.pack).lines.length,0,id);}});
test('в файле нет паролей и баллов; вредный файл не проходит',()=>{
  assert(!JSON.stringify(eco.exportPack(base())).includes('secret'));assert(!JSON.stringify(eco.exportPack(base())).includes('points":5'));
  const db=base();eco.plan(db,JSON.parse('{"users":{"a":{"points":999999}},"token":"x","replies":{"__proto__":"y"},"settings":{"per":-5},"features":{"zzz":true},"rewards":[{"name":"x","price":-1},{"name":""}]}')).apply();
  assert.deepEqual(db,base());assert.equal({}.y,undefined);assert.throws(()=>eco.plan(db,null));});
