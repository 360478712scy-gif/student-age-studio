'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// The list of events goes by the state an author has given them, one click away like the unfinished ones; and whoever changes clothes is
// offered what the original has made for this person and what the mod has added, with the ones this school stage does not have set aside.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const event=(id,title)=>({id,title,type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId:[id*1000+1],condition:[[1,12,101,id===901001?7:1,9]]}),line=(id,more={})=>({id,content:'第一句。',roleIds:[9001],nextTalk:[],option:[1],...more});
const person=(id,name,more={})=>({id,name,gender:2,init:[2],url:['role_a'],url2:['role_a2'],l2d:[],l2d2:[],...more}),outfit=(id,name,blend,roles)=>({id,name,blend,roles,hair:0,hair2:0});
const cast=[101,9001,9002].map((id,i)=>[id,1002,1,i+1,0]);
const tables={
 EvtCfg:Object.fromEntries([event(901001,'换装'),event(901002,'天台'),event(901003,'放学'),event(901004,'食堂')].map(e=>[e.id,e])),TalkCfg:Object.fromEntries([line(901001001,{roles:cast}),line(901002001),line(901003001),line(901004001)].map(t=>[t.id,t])),
 PersonCfg:Object.fromEntries([person(101,'罗晓纯',{l2d:['xiaochun'],l2d2:['xiaochun2']}),person(9001,'新同学'),person(9002,'老师')].map(p=>[p.id,p])),ModFaceCfg:{9001200:{id:9001200,name:'默认',icon:'role_a2',icon_xx:'role_a'},9001300:{id:9001300,name:'默认',icon:'role_a2',icon_xx:'role_a'}},
 ClothTypeCfg:Object.fromEntries([outfit(0,null,[0],[0,101]),outfit(1,'xiaofu',[1],[0,101]),outfit(2,null,[0],[0,101]),outfit(2801,'hanfu',[-1,2],[101]),outfit(2601,'oufeng',[-1,2],[102])].map(r=>[r.id,r])),
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});await page.evaluate(()=>STUDIO_NAV.openPage('story'));await page.waitForSelector('.li.ev');
 const until=(f,arg)=>page.waitForFunction(f,arg),listed=()=>page.evaluate(()=>[...document.querySelectorAll('.li.ev strong')].map(n=>n.textContent).sort()),bar=()=>page.evaluate(()=>[...document.querySelectorAll('.b-list .ev-bar [data-do=fl-only]')].map(b=>b.textContent.trim()+(b.getAttribute('aria-pressed')==='true'?' ✓':'')));
 const shot=async name=>process.env.SHOTS&&page.screenshot({path:process.env.SHOTS+'/'+name+'.png'});
 // Only the states in use are listed, each with its number.
 assert.deepEqual(await bar(),['未完成0']);
 const give=async(id,state)=>{await page.evaluate(id=>DeskHost.page.select(String(id)),id);await page.click('[data-do=fl-state]');await page.click(`.desk-menu button:has-text("${state}")`);await until(state=>document.querySelector('.ev-meta [data-do=fl-state]')?.textContent.trim()===state,state);};
 await give(901002,'草稿');await give(901003,'编写中');await give(901004,'草稿');assert.deepEqual(await bar(),['未完成0','草稿2','编写中1']);await shot('states');
 await page.click('.ev-bar [data-v=draft]');await until(()=>document.querySelectorAll('.li.ev').length===2);assert.deepEqual([await listed(),await bar()],[['天台','食堂'],['未完成0','草稿2 ✓','编写中1']]);await shot('draft');
 await page.click('.ev-bar [data-v=doing]');await until(()=>document.querySelectorAll('.li.ev').length===1);assert.deepEqual(await listed(),['放学']);
 // The state somebody looks at stays in the bar when the last event has left it, and says so.
 await page.evaluate(()=>DeskHost.page.select('901003'));await page.click('[data-do=fl-state]');await page.click('.desk-menu button:has-text("已完成")');await until(()=>/没有标记为“编写中”的事件/.test(document.querySelector('.li-none')?.textContent));assert.deepEqual(await bar(),['未完成0','草稿2','编写中0 ✓','已完成1']);
 // The schedule goes by the same choice.
 await page.click('[data-do=fl-view][data-v=plan]');await until(()=>document.querySelector('.pl'));assert.deepEqual(await page.evaluate(()=>[document.querySelectorAll('.pl-r').length,document.querySelector('.b-main .ev-bar [data-v=doing]').getAttribute('aria-pressed')]),[0,'true']);await page.click('.b-main .ev-bar [data-v=draft]');await until(()=>document.querySelectorAll('.pl-r').length===2);await shot('plan');
 await page.click('.b-main .ev-bar [data-v=draft]');await until(()=>document.querySelectorAll('.pl-r').length===4);await page.click('[data-do=fl-view][data-v=set]');
 // Clothes: the event is set in middle school.
 await page.evaluate(()=>STUDIO_NAV.openStoryEvent?.(901001)??DeskHost.page.select('901001'));await page.evaluate(()=>document.querySelector('[data-do=ev-write]')?.click());await until(()=>document.body.dataset.view==='story'&&document.querySelector('.dk-cast'));
 const who=async id=>{await page.click(`.dk-cast [data-id="${id}"]`);await until(id=>document.querySelector(`.dk-cast [data-id="${id}"]`)?.classList.contains('on'),String(id));},worn=()=>page.evaluate(()=>[...document.querySelectorAll('.dk-act [data-do=st-cloth]')].map(b=>b.textContent+(b.disabled?' ×':'')+(b.getAttribute('aria-pressed')==='true'?' ✓':'')));
 const offered=async()=>{const all=await page.evaluate(()=>[...document.querySelectorAll('.desk-menu [role=menuitem]')].map(b=>b.querySelector('span').textContent+(b.querySelector('small')?'｜'+b.querySelector('small').textContent:'')+(b.disabled?' ×':'')));return all;};
 const change=async()=>{await page.click('.dk-act .st-add');await page.click('.desk-menu button:has-text("更换服装")');await until(()=>/更换为默认服装/.test([...document.querySelectorAll('.act-r')].at(-1)?.textContent));await page.locator('.act-r .tk').last().click();await until(()=>[...document.querySelectorAll('.desk-menu')].length===1&&document.querySelector('.desk-menu [role=menuitem] span').textContent==='默认服装');};
 await who(101);await until(()=>document.querySelectorAll('.dk-act [data-do=st-cloth]').length===3);assert.deepEqual(await worn(),['默认服装 ✓','校服','汉服'],'what the original has made for others is not offered');
 await change();assert.deepEqual(await offered(),['默认服装','校服','汉服']);await shot('menu');await page.click('.desk-menu button:has-text("汉服")');await until(()=>/更换为汉服/.test(document.querySelector('.dk-act').textContent));assert.deepEqual(await worn(),['默认服装','校服','汉服 ✓','还原']);await shot('worn');
 assert.deepEqual(await page.evaluate(()=>STUDIO_DOC.talk().roles.at(-1)),[101,3006,2801]);
 // In primary school the figure has no such clothes: it is said, not hidden.
 await page.evaluate(()=>{STUDIO_DOC.S.grade=0;DeskStory.render();});await until(()=>/×/.test([...document.querySelectorAll('.dk-act [data-do=st-cloth]')].map(b=>b.disabled?'×':'').join('')));assert.equal(await page.evaluate(()=>[...document.querySelectorAll('.dk-act [data-do=st-cloth]')].find(b=>b.textContent==='汉服').dataset.tip),'仅中学阶段可用');
 await page.evaluate(()=>{STUDIO_DOC.S.grade=1;DeskStory.render();});
 // The mod's own: by the pictures, with the names given on the page of people as soon as they are given.
 await who(9001);await until(()=>document.querySelectorAll('.dk-act [data-do=st-cloth]').length===3);assert.deepEqual(await worn(),['默认服装 ✓','服装 2','服装 3']);
 await page.evaluate(()=>STUDIO_NAV.openPage('persons'));await until(()=>DeskHost.page?.s&&DeskHost.page.def0.id==='persons');await page.evaluate(()=>{const s=DeskHost.page.s;s.edit('命名',()=>{s.add('PersonOutfitCfg',{slots:{2:{name:'冬季便服'},4:{name:'舞会礼服'}}},9001);});});
 await page.evaluate(()=>STUDIO_NAV.openPage('story'));await until(()=>DeskHost.page?.def0.id==='story'&&document.querySelector('.li.ev'));await page.evaluate(()=>DeskHost.page.select('901001'));await page.click('[data-do=ev-write]');await until(()=>document.body.dataset.view==='story'&&document.querySelector('.dk-cast'));await who(9001);
 await until(()=>document.querySelectorAll('.dk-act [data-do=st-cloth]').length===4);assert.deepEqual(await worn(),['默认服装 ✓','冬季便服','服装 3','舞会礼服']);
 // Somebody with nothing else to wear: the menu says where clothes come from.
 await who(9002);assert.deepEqual(await worn(),[]);await change();assert.deepEqual(await offered(),['默认服装｜其他服装在“人物”页添加']);await page.keyboard.press('Escape');
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
