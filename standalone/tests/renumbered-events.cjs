'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// Two events change numbers: their titles, storylines, remarks and chapters stay with them, also after everything is given up or an
// older change of a remark is taken back.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const event=(id,title)=>({id,title,type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId:[id*1000+1],condition:[[1,12,101,7,9]]}),line=(id,content)=>({id,content,roleIds:[-1],nextTalk:[],option:[1]});
const tables={EvtCfg:{901001:event(901001,'清晨'),901002:event(901002,'傍晚')},TalkCfg:{901001001:line(901001001,'甲。'),901002001:line(901002001,'乙。')}};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});const id=await page.evaluate(()=>STUDIO_CURRENT_PROJECT());
 await server.api('save-all',{projectId:id,tables:{StoryOutlineCfg:{set:{1:{id:1,title:'主线',state:'草稿',order:1,events:[{key:'a',title:'清晨',link:901001,plot:'一。'},{key:'b',title:'傍晚',link:901002,plot:'二。'}]}}},EventFolderCfg:{set:{1:{id:1,name:'甲线',color:'#f0b053',order:1,note:'',events:[901001]},2:{id:2,name:'乙线',color:'#e8705f',order:2,note:'',events:[901002]}}},EventNoteCfg:{set:{901001:{id:901001,note:'甲的备注'}}}}});
 await page.evaluate(()=>Desk.save.sync());await page.evaluate(()=>STUDIO_NAV.openPage('story'));await page.waitForFunction(()=>document.querySelectorAll('.li.ev').length===2);
 const soon=()=>page.waitForTimeout(200*PACE),state=()=>page.evaluate(async()=>{const {S,Remote}=STUDIO_DOC;await Remote.ensure(S.doc.talks,Object.values(S.doc.events).map(e=>e.talkId[0]));const now=Desk.Work.of(STUDIO_CURRENT_PROJECT()).now;return Object.fromEntries(Object.values(S.doc.events).map(e=>[S.doc.talks[e.talkId[0]].content,[e.id,e.title,Object.values(now.EventFolderCfg).filter(f=>f.events.includes(e.id)).map(f=>f.name).join(),now.EventNoteCfg[e.id]?.note||'',now.StoryOutlineCfg[1].events.filter(c=>c.link===e.id).map(c=>c.title).join()]]));});
 const first={'甲。':[901001,'清晨','甲线','甲的备注','清晨'],'乙。':[901002,'傍晚','乙线','','傍晚']},swapped={'甲。':[901002,'清晨','甲线','甲的备注','清晨'],'乙。':[901001,'傍晚','乙线','','傍晚']};
 await page.waitForFunction(()=>{const now=Desk.Work.of(STUDIO_CURRENT_PROJECT()).now;return now.StoryOutlineCfg&&now.EventFolderCfg&&now.EventNoteCfg;});assert.deepEqual(await state(),first);
 const swap=()=>page.evaluate(()=>{const P=DeskHost.page;P.select('901001');return P.def0.rename(P,901002);});
 await swap();await soon();assert.deepEqual(await state(),swapped);await page.evaluate(()=>Desk.save.step(true));await soon();assert.deepEqual(await state(),first);
 await swap();await soon();await page.evaluate(()=>Desk.save.drop());await soon();assert.deepEqual([await state(),await page.evaluate(()=>Desk.save.dirty())],[first,false]);
 // A remark, then the numbers, saved; the remark is taken back where it now belongs.
 await page.evaluate(()=>Desk.events.mark(DeskHost.page,[901001],{note:'新的备注'},'修改备注'));await swap();await soon();await page.evaluate(()=>Desk.save.run());assert.equal((await state())['甲。'][3],'新的备注');
 await page.evaluate(()=>{const w=Desk.Work.of(STUDIO_CURRENT_PROJECT());w.step(true);});assert.equal((await state())['甲。'][3],'甲的备注');assert.deepEqual(await page.evaluate(()=>Object.keys(Desk.Work.of(STUDIO_CURRENT_PROJECT()).now.EventNoteCfg)),['901002']);
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
