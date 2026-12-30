'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// Without a mod the window says so, whether it starts that way or the last one is deleted, and nothing goes on as if it were still working.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
(async()=>{let server,browser;try{
 server=await launch({EvtCfg:{901001:{id:901001,title:'散场',type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId:[],condition:[]}}});browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1280,height:800}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(20000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 // Saving by itself brings saving at the end along, and both say so.
 await page.evaluate(()=>STUDIO_NAV.setAutoSave(true));assert.deepEqual(await page.evaluate(()=>[STUDIO_NAV.autoSave,STUDIO_NAV.saveOnExit]),[true,true]);await page.evaluate(()=>STUDIO_NAV.setSaveOnExit(false));await page.evaluate(()=>STUDIO_NAV.setAutoSave(false));assert.deepEqual(await page.evaluate(()=>[STUDIO_NAV.autoSave,STUDIO_NAV.saveOnExit]),[false,false]);
 // Alt and a figure already open a part of the editor.
 assert.equal(await page.evaluate(()=>fetch('/api/display-settings',{method:'POST',headers:{'X-Studio-Token':STUDIO_TOKEN,'Content-Type':'application/json'},body:JSON.stringify({dialogueShortcuts:{previous:'Alt+Digit1',next:'Alt+ArrowDown'}})}).then(r=>r.status)),400);
 await page.evaluate(()=>{STUDIO_REMOVE_PROJECT(STUDIO_PROJECTS()[0]);});await page.click('dialog[open] button:has-text("删除")');await page.waitForSelector('#studio-empty-home');await page.waitForTimeout(700*PACE);
 const state=()=>page.evaluate(()=>[STUDIO_CURRENT_PROJECT(),STUDIO_WORKSHOP_NAV.isOpen(),document.querySelector('#workshop').hidden,STUDIO_NAV.status().view,STUDIO_NAV.status().busy,document.querySelector('#studio-empty-home h3').textContent,/正在处理/.test(document.body.innerText)]);
 const none=[null,false,true,'none',false,'暂无模组',false];assert.deepEqual(await state(),none);
 // The same after a new start.
 await page.reload();await page.waitForFunction(()=>window.STUDIO_BOOTSTRAPPING===false&&document.getElementById('studio-onboarding')?.hidden);await page.waitForTimeout(700*PACE);assert.deepEqual(await state(),none);
 // What went wrong at the start leaves a way into the settings.
 const other=await browser.newPage();await other.route('**/api/game-locations',r=>r.fulfill({status:500,contentType:'application/json',body:JSON.stringify({error:'读取失败。'})}),{times:1});await other.goto(server.url);await other.click('#studio-onboarding [data-game-location]');await other.waitForSelector('dialog[open]',{state:'visible'});
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
