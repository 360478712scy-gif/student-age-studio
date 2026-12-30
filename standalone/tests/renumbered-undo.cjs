'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// A record that gets another number is still the same record: steps from before are taken back on it, also when it has changed
// places with another one, and what a second window has not saved yet follows.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const item=(id,name)=>({id,name,type:1,desc:'',value:1,effect:[]}),tables={ItemCfg:Object.fromEntries([[1500001,'原名'],[1500002,'乙'],[1500003,'丙']].map(([i,n])=>[i,item(i,n)])),BookCfg:{3000001:{id:3000001,name:'书',effect:[[60,1500001,1]]}}};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const context=await browser.newContext({viewport:{width:1300,height:850}}),errors=[];
 const open=async()=>{const page=await context.newPage();page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});await page.evaluate(()=>STUDIO_NAV.openPage('items'));await page.waitForFunction(()=>DeskHost.page?.def0.id==='items'&&DeskHost.page.s);return page;};
 const names=()=>Object.fromEntries(Object.entries(server.read('ItemCfg')).map(([k,r])=>[k,r.name])),page=await open(),set=(p,id,path,v)=>p.evaluate(([id,path,v])=>DeskHost.page.s.set('ItemCfg',id,path,v,{key:null}),[String(id),path,v]),save=p=>p.evaluate(()=>Desk.save.run()),undo=p=>p.evaluate(()=>Desk.save.step(true)),rename=(p,a,b)=>p.evaluate(([a,b])=>STUDIO_IDS.rename('ItemCfg',a,b),[a,b]);
 await set(page,1500001,'name','新名');await rename(page,1500001,1500099);await set(page,1500099,'desc','说明');await save(page);assert.deepEqual(names(),{1500002:'乙',1500003:'丙',1500099:'新名'});
 await undo(page);await undo(page);await save(page);assert.deepEqual(names(),{1500002:'乙',1500003:'丙',1500099:'原名'},'the name of the same thing goes back');assert.equal(server.read('ItemCfg')[1500099].desc,'');
 // Two things change places.
 await set(page,1500002,'name','乙乙');await rename(page,1500002,1500003);await set(page,1500003,'desc','说明');await save(page);await undo(page);await undo(page);await save(page);assert.deepEqual(names(),{1500002:'丙',1500003:'乙',1500099:'原名'});
 // Another window has not saved its own change yet.
 const other=await open();await set(other,1500099,'name','另一个窗口的名字');await rename(page,1500099,1500050);await other.evaluate(()=>Desk.save.sync());assert.deepEqual(await other.evaluate(()=>Object.keys(DeskHost.page.s.now.ItemCfg)),['1500002','1500003','1500050']);await save(other);assert.deepEqual(names(),{1500002:'丙',1500003:'乙',1500050:'另一个窗口的名字'});
 // The same without a look at the other window in between: the change is written to the record as it is called now, also when two of them have changed places.
 await set(other,1500050,'desc','甲的说明');await set(other,1500002,'desc','丙的说明');await rename(page,1500050,1500060);await rename(page,1500002,1500003);await save(other);
 assert.deepEqual(names(),{1500002:'乙',1500003:'丙',1500060:'另一个窗口的名字'});assert.deepEqual([server.read('ItemCfg')[1500060].desc,server.read('ItemCfg')[1500003].desc,server.read('ItemCfg')[1500002].desc!=='丙的说明'],['甲的说明','丙的说明',true]);
 // A window that has read no table at all, only what others are called, can still save.
 await rename(page,1500060,1500061);await other.evaluate(()=>{const w=Desk.Work.of(STUDIO_CURRENT_PROJECT());w.now={};w.base={};w.orig={};});await other.evaluate(async()=>{const w=Desk.Work.of(STUDIO_CURRENT_PROJECT()),s=new Desk.Store(STUDIO_PROJECTS()[0]);w.moves--;w.now={BookCfg:{}};w.base={BookCfg:{}};s.edit('新书',()=>s.add('BookCfg',{name:'新书',effect:[]},3000099));w.base={};});
 assert.equal(await save(other),true);assert.equal(server.read('BookCfg')[3000099].name,'新书');
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
