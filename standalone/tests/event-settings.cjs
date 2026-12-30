'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// The settings of an event say what the game does: the two ways to write a chance, notices, events that others bring in, and options of a
// chapter that lose one of their number. A new event is to be seen whatever the list was narrowed to.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const event=(id,title,more={})=>({id,title,type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId:[id*1000+1],condition:[[1,12,101,7,9]],...more}),line=(id,more={})=>({id,content:'第一句。',roleIds:[-1],nextTalk:[],option:[1],...more});
const tables={
 EvtCfg:Object.fromEntries([event(901001,'甲'),event(901002,'乙',{condition:[]}),event(901003,'丙'),event(901004,'旧写法',{rate:0,probability:[1]}),event(901005,'通知',{type:50,talkId:[],content:'开业了。',condition:[]})].map(e=>[e.id,e])),
 TalkCfg:Object.fromEntries([line(901001001,{option:[90100101]}),line(901002001),line(901003001),line(901004001)].map(t=>[t.id,t])),OptionCfg:{90100101:{id:90100101,content:'去看看',talkId:[901002001]}},ActionEvtCfg:{},
 ToggleCfg:{800001:{id:800001,cond:[[60,1,5133]]},800002:{id:800002,cond:[[3,-1,901001]]}},InteractCfg:{1:{id:1,npc:101,text:'闲聊',map:[],talkId:901002001,cond:[],effect:[]}},
};
const OUTLINE={1:{id:1,title:'主线',state:'草稿',order:1,events:[{key:'c1',title:'相遇',choices:[{text:'甲'},{text:'乙'},{text:'丙'}]},{key:'c2',title:'后来',after_option:'c1.2'}]}};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});const id=await page.evaluate(()=>STUDIO_CURRENT_PROJECT());await server.api('save-all',{projectId:id,tables:{StoryOutlineCfg:{set:OUTLINE}}});
 const until=(f,arg)=>page.waitForFunction(f,arg),go=async p=>{await page.evaluate(p=>STUDIO_NAV.openPage(p),p);await until(p=>DeskHost.page?.def0.id===p&&DeskHost.page.s,p);};
 await go('story');await until(()=>document.querySelectorAll('.li.ev').length===5&&Desk.events.led(901002));const marks=()=>page.evaluate(()=>Object.fromEntries([...document.querySelectorAll('.li.ev')].map(n=>[n.querySelector('strong').textContent,/未完成/.test(n.querySelector('.ev-m').textContent)])));
 assert.deepEqual(await marks(),{甲:false,乙:false,丙:false,旧写法:false,通知:true});
 const pick=async id=>{await page.evaluate(id=>DeskHost.page.select(String(id)),id);await until(id=>document.querySelector('.ev-rate')?.dataset.hot.includes(id)||true,String(id));},rate=()=>page.evaluate(()=>document.querySelector('.ev-rate input[data-kind=pct]:not([type=range])').value),row=id=>page.evaluate(id=>{const e=STUDIO_DOC.S.doc.events[id];return [e.rate,e.probability,e.condition];},id);
 await pick(901004);assert.equal(await rate(),'100');await page.locator('.ev-rate input[data-kind=pct]:not([type=range])').fill('0');await page.keyboard.press('Enter');await until(()=>document.querySelector('.ev-rate input[data-kind=pct]:not([type=range])').value==='0');assert.deepEqual((await row(901004)).slice(0,2),[0,[]]);await page.evaluate(()=>Desk.save.step(true));assert.equal(await rate(),'100');
 // Only one of the two needs to be told: 乙 is played by 甲 and would start by itself with a condition of its own.
 await page.evaluate(()=>DeskHost.page.select('901003'));await page.click('[data-do=fl-link][data-v=before]');await page.click('.ev-jump [data-id="901002"]');await page.click('.desk-menu button:has-text("互斥")');await until(()=>STUDIO_DOC.S.doc.events[901003].condition.length===2);
 assert.deepEqual([(await row(901002))[2],(await row(901003))[2].at(-1)],[[],[3,-1,901002]]);await page.evaluate(()=>Desk.save.step(true));
 // A new event is there although the list shows finished ones only.
 await page.evaluate(()=>{Desk.events.mark(DeskHost.page,[901001],{state:'done'},'状态');DeskHost.page.draw();});await page.click('.ev-bar [data-v=done]');await until(()=>document.querySelectorAll('.li.ev').length===1);await page.evaluate(()=>Desk.events.create(DeskHost.page,{title:'新的'}));await until(()=>[...document.querySelectorAll('.li.ev strong')].some(n=>n.textContent==='新的'));
 // Switches: having a thing is looked at when it is given, “not happened” never by itself.
 await go('switches');const said=async id=>{await page.evaluate(id=>DeskHost.page.select(String(id)),id);await page.waitForTimeout(150*PACE);return page.evaluate(()=>/不会触发自动检查/.test(document.querySelector('.b-main').textContent));};assert.deepEqual([await said(800001),await said(800002)],[false,true]);
 // The option before it goes; the later chapter still waits for the same one.
 await go('outline');await until(()=>document.querySelector('.ol-c'));await page.evaluate(()=>{const P=DeskHost.page;(P.def.acts||P.def0.acts)['ol-cut'](P,{dataset:{i:'0',k:'choices',n:'0'}});});
 assert.equal(await page.evaluate(()=>{const [a,b]=Desk.Work.of(STUDIO_CURRENT_PROJECT()).now.StoryOutlineCfg[1].events,key=b.after_option.split('.')[1];return a.choices.map(c=>c.text).join()+'|'+a.choices.find(c=>c.key===key).text;}),'乙,丙|乙');
 // The calendar reaches the last round.
 assert.equal(await page.evaluate(()=>{const n=document.createElement('div');n.innerHTML=DeskHost.page.strip({from:61,to:61});return n.querySelectorAll('i[data-r]').length*Number(n.querySelector('.on').dataset.r==="61");}),61);
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
