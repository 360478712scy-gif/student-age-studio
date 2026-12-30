'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// What the preview and the stage do is what the game does: lines after a call are ordinary lines, the next event goes on in the same
// window, conditions about the protagonist and the school stage are judged by what is chosen above, and movements are said as they are.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const event=(id,title,more={})=>({id,title,type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId:[id*1000+1],condition:[[1,12,101,7,9]],...more}),line=(id,content,next=[],more={})=>({id,content,roleIds:[-1],nextTalk:next,option:next.length?[]:[1],bg:0,...more}),person=(id,name)=>({id,name,gender:2,init:[2],url:['role_a'],url2:['role_a2'],l2d:[],l2d2:[]});
const tables={
 EvtCfg:Object.fromEntries([event(901001,'来电',{type:71,npc:9001}),event(901002,'先'),event(901003,'后')].map(e=>[e.id,e])),
 TalkCfg:Object.fromEntries([line(901001001,'喂？',[901001002],{roleIds:[0],highlights:[0],bg:501,screenEffect:[4007,501,9001],roles:[[0,1002,1,2,0]]}),line(901001002,'再见。',[901001003],{screenEffect:[4008]}),line(901001003,'挂断以后。'),
  line(901002001,'甲在场。',[901002002],{bg:501,roles:[[9001,1002,1,1,0]]}),line(901002002,'男主角才看得到。',[901002003],{check:[[1,99,1]],nextTalk2:[901002004]}),line(901002003,'最后一句。',[],{effect:[[50,100,901003]]}),line(901002004,'女主角看到的。',[],{effect:[[50,100,901003]]}),
  line(901003001,'接着演。',[901003002],{roles:[[9002,1001,0,3,0,2],[9001,2001,0,0]]}),line(901003002,'完。',[],{roleName:'广播'})].map(t=>[t.id,t])),
 PersonCfg:{9001:person(9001,'甲'),9002:person(9002,'乙')},BgCfg:{501:{id:501,name:'教室',url:'bg/a',cloth:[1]},502:{id:502,name:'走廊',url:'bg/b',cloth:[0]}},
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const until=(f,arg)=>page.waitForFunction(f,arg),enter=async(e,n=0)=>{await page.evaluate(async([e,n])=>{await STUDIO_NAV.openPage('story');await STUDIO_ENTER_EVENT(e);await STUDIO_SHOW_STAGE();STUDIO_DOC.selectTalk(STUDIO_DOC.visibleIds()[n]);await STUDIO_DOC.Remote.ensure(STUDIO_DOC.S.doc.talks,STUDIO_DOC.visibleIds());},[e,n]);await until(()=>document.querySelector('.dk-act'));},talk=id=>page.evaluate(id=>STUDIO_DOC.S.doc.talks[id],id);
 // After hanging up another person comes on this line, and the call at the beginning stays.
 await enter(901001,2);const call=(await talk(901001001)).screenEffect;await page.click('[data-do=st-enter]');await page.click('dialog[open] .pick-list :text-is("乙")');const go=page.locator('dialog[open] .w-ft .primary');if(await go.count())await go.click();await until(()=>STUDIO_DOC.talk().roles?.length);assert.deepEqual((await talk(901001003)).roles[0],[9002,1002,1,1,0]);assert.deepEqual((await talk(901001001)).screenEffect,call);
 // Words of the movements.
 await enter(901003,0);const words=await page.evaluate(()=>[...document.querySelectorAll('.act-r .act-s')].map(n=>n.textContent.replace(/\s+/g,'')));assert.deepEqual(words,['乙从右侧滑入到中间','甲向就近一侧滑出']);
 await enter(901003,1);assert.equal(await page.evaluate(()=>document.querySelector('.scene-speaker-name strong').textContent),'旁白');
 // The one branch or the other, by the protagonist chosen above; then the next event with the stage as it was.
 const play=async sex=>page.evaluate(async sex=>{const a=STUDIO_DOC,S=a.S;await a.Remote.ensure(S.doc.talks,[901002001,901002002,901002003,901002004,901003001,901003002],{pin:true});const player=new StudentAgeScene.Player({getDoc:()=>({...S.doc,branchFolders:S.branchFolders}),getContext:()=>({roots:[901002001],grade:1}),onRender(){},loadTalk:id=>a.Remote.ensure(S.doc.talks,[id])});const rounds=Array.from({length:35},(_,i)=>i+27),seen={events:new Set(),options:new Set(),talks:new Set(),gender:sex,rounds};
  player.select(901002001,[901002001]);await player.choose(player.choices()[0]);const verdict=[[1,99,1],[1,20,1],[1,20,2],[1,12,1,7],[1,12,1,10],[7,1,101,5]].map(r=>StudentAgeNotes.judge([r],{seen,mode:'yes'})).map(v=>[v.ok,v.sure]);const go=player.choices().find(c=>c.id===(verdict[0][0]?901002003:901002004));await player.choose(go);await player.choose(player.choices().find(c=>c.eventId===901003));return [verdict,go.id,player.scene.background,Object.values(player.scene.roles).filter(r=>r.visible).map(r=>r.id).sort(),!!player.scene.motionStarts[9001],player.trace.length];},sex);
 assert.deepEqual(await play(1),[[[true,true],[false,true],[true,true],[true,true],[true,false],[true,false]],901002003,501,[9002],true,4]);assert.deepEqual((await play(2)).slice(0,2),[[[false,true],[false,true],[true,true],[true,true],[true,false],[true,false]],901002004]);
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
