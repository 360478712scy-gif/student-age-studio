'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// Levels of the small games and the contests: what the editor writes can be played to its end, and what cannot is said.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r])),team=(id,type,name)=>({id,type,name,grade:1,npcIds:[0,0,0]});
const tables={
 MinigameCfg:rows({id:24,name:'弹钢琴',bgm:0},{id:41,name:'音游',bgm:0},{id:48,name:'简笔画',bgm:0}),MinigameActionCfg:rows(...[2401,4101,4801].map(id=>({id,needRelation:3,cost:5,effect:[],mode:1500001,startTalk:0,winTalk:0,loseTalk:0}))),
 PianoCfg:rows({id:1500001,name:'小星星',time:.5,datas:[[1,1],[1,1],[5,1]],words:['一','闪','一']}),MusicMinigameCfg:rows({id:1500001,audio:1,deltaTime:.6,secondSpeed:600,target:.5,datas:[[1,1,0,0]]}),
 DrawingMinigameCfg:rows({id:1500001,title:'房子',playTIme:60,texture:'',node:[[0,0],[100,0],[100,100],[0,100],[50,160]],edge:[0,1,2,3,4,2,0,3]}),
 NegotiationTeamCfg:rows(team(1500001,0,'一队'),team(1500002,0,'二队'),team(1500003,0,'三队'),team(1500004,0,'四队'),team(1500005,2,'弃权队'),team(1500006,1,'老对手'),team(1500007,1,'新对手')),
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const go=async(id,tab,row)=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await page.waitForFunction(id=>DeskHost.page?.def0.id===id&&DeskHost.page.s,id);await page.evaluate(([tab,row])=>{const P=DeskHost.page;if(tab)P.showTab(tab);if(row)P.select(String(row));},[tab,row]);await page.waitForTimeout(250*PACE);},at=(t,id)=>page.evaluate(([t,id])=>DeskHost.page.s.get(t,id),[t,String(id)]),rest=()=>page.waitForTimeout(200*PACE);
 // Every note has its place in the words, also when there are fewer of them.
 await go('minigames',null,24);await page.click('[data-do=mg-key][data-v="8"]');await rest();let r=await at('PianoCfg',1500001);assert.deepEqual([r.datas.length,r.words],[4,['一','闪','一','']]);
 await page.fill('[data-lyric]','');await page.locator('[data-lyric]').blur();await rest();r=await at('PianoCfg',1500001);assert.deepEqual(r.words,['','','','']);
 // A long note as long in the game as it is drawn: one beat is .6 × 600 pixels, one unit of the length 100.
 await go('minigames',null,41);await page.evaluate(()=>document.querySelector('[data-beat="3"][data-lane="1"]').scrollIntoView({block:'center'}));const a=await page.locator('[data-beat="3"][data-lane="1"]').boundingBox(),b=await page.locator('[data-beat="5"][data-lane="1"]').boundingBox();await page.mouse.move(a.x+a.width/2,a.y+a.height/2);await page.mouse.down();await page.mouse.move(b.x+b.width/2,b.y+b.height/2,{steps:4});await page.mouse.up();await rest();
 assert.deepEqual((await at('MusicMinigameCfg',1500001)).datas,[[1,1,0,0],[3,8,0,0]]);assert.match(await page.locator('[data-beat="3"][data-lane="1"]').getAttribute('style'),/--n:2\.9/);
 // Lines that were joined by hand stay when a point comes or goes.
 await go('minigames',null,48);await page.click('[data-do=mg-undot]');await rest();assert.deepEqual((await at('DrawingMinigameCfg',1500001)).edge,[0,1,2,3,0,3].reduce((o,v)=>o.at(-1)===v||o.at(-2)===v?o:[...o,v],[]));
 // Of two teams with one place the last one plays: five are left here, and that is said.
 await go('negotiation','team',1500006);const cup=await page.evaluate(()=>[...DeskHost.page.root.querySelectorAll('.nd-cup button')].map(n=>n.textContent));assert(cup.some(t=>t.startsWith('新对手'))&&!cup.some(t=>t.startsWith('老对手')),cup.join());assert.match(await page.evaluate(()=>DeskHost.page.root.innerText),/不会参赛/);
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
