'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// What the JSON panel has handed over to a page belongs to that page: undone there it stays undone, changed there again the later
// change counts, also after the editor was closed. Text with a mistake in it is kept, that of a dialogue as well.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const tables={ItemCfg:{5001:{id:5001,name:'甲物品',type:1,desc:'',value:1}},JobCfg:{900:{id:900,name:'工作'}},EvtCfg:{901001:{id:901001,title:'天台',type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId:[901001001],condition:[[1,12,101,7,9]]}},TalkCfg:{901001001:{id:901001001,content:'第一句。',roleIds:[-1],nextTalk:[],option:[1]}}};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 const until=(f,arg)=>page.waitForFunction(f,arg),start=async()=>{await page.goto('about:blank');await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});},go=async id=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await until(id=>DeskHost.page?.def0.id===id&&DeskHost.page.s,id);};
 const open=async file=>{await page.evaluate(file=>STUDIO_JSON_EDITOR.open(file),file);await until(()=>/语法正确/.test(document.querySelector('[data-json-status]')?.textContent));},close=async()=>{await page.evaluate(()=>STUDIO_JSON_EDITOR.close());await until(()=>!document.querySelector('#json-editor'));};
 const write=async(from,to)=>{await page.evaluate(([from,to])=>{const t=document.querySelector('.json-editor-text');if(!t.value.includes(from))throw Error(t.value);t.value=t.value.replace(from,to);t.dispatchEvent(new Event('input'));},[from,to]);},name=()=>page.evaluate(()=>DeskHost.page.s.get('ItemCfg','5001').name),save=()=>page.evaluate(()=>Desk.save.run()),disk=()=>server.read('ItemCfg')[5001].name;
 await start();await go('items');
 // Undone on the page after the panel is closed: saving does not bring it back.
 await open('ItemCfg.json');await write('甲物品','甲改名');await until(()=>DeskHost.page.s.get('ItemCfg','5001').name==='甲改名');await close();assert.equal(await page.evaluate(()=>DeskHost.page.s.past.length),1,'looking at a table is no change');
 await page.keyboard.press(process.platform==='darwin'?'Meta+z':'Control+z');await until(()=>DeskHost.page.s.get('ItemCfg','5001').name==='甲物品');await save();assert.deepEqual([await name(),disk()],['甲物品','甲物品']);
 // Changed once more on the page: the later name counts, and nobody is told that somebody else had changed it.
 await open('ItemCfg.json');await write('甲物品','甲旧改名');await until(()=>DeskHost.page.s.get('ItemCfg','5001').name==='甲旧改名');await close();
 await page.evaluate(()=>Desk.save.park());await start();await go('items');await until(()=>DeskHost.page.s.get('ItemCfg','5001').name==='甲旧改名');await save();assert.equal(disk(),'甲旧改名');
 await page.evaluate(()=>DeskHost.page.s.set('ItemCfg','5001','name','甲最终名'));await save();assert.equal(disk(),'甲最终名');
 await go('jobs');await open('JobCfg.json');await save();assert.equal(disk(),'甲最终名');await close();assert.deepEqual((await server.api('versions?projectId='+encodeURIComponent(await page.evaluate(()=>STUDIO_CURRENT_PROJECT()))).catch(()=>({items:[]}))).items||[],[]);
 // A mistake in the text of a dialogue: it waits, says so, and is there again after a new start.
 await go('story');await page.evaluate(()=>DeskHost.page.select('901001'));await page.click('[data-do=ev-write]');await until(()=>document.body.dataset.view==='story'&&STUDIO_DOC.S.selected);await page.evaluate(()=>STUDIO_JSON_EDITOR.open('TalkCfg.json'));await until(()=>/语法正确/.test(document.querySelector('[data-json-status]')?.textContent));
 await write('"content": "第一句。",','"content": "改过的第一句。"');await until(()=>/1 处语法错误/.test(document.querySelector('[data-json-status]').textContent));await close();await page.evaluate(()=>Desk.save.park());await start();await go('story');await page.evaluate(()=>DeskHost.page.select('901001'));await page.click('[data-do=ev-write]');await until(()=>document.body.dataset.view==='story'&&STUDIO_DOC.S.selected);
 await page.evaluate(()=>STUDIO_JSON_EDITOR.open('TalkCfg.json'));await until(()=>/1 处语法错误/.test(document.querySelector('[data-json-status]')?.textContent));assert(await page.evaluate(()=>document.querySelector('.json-editor-text').value.includes('改过的第一句。')));
 await page.click('[data-json-fix]');await until(()=>STUDIO_DOC.talk().content==='改过的第一句。');await close();await save();assert.equal(server.read('TalkCfg')[901001001].content,'改过的第一句。');
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
