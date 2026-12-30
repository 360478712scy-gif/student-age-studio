'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// Things that belong together in the real window: the favour an event asks for, a message and its answer, a copy and its own choices, a chapter and those that name it.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r])),talk=(id,content,nextTalk=[],more={})=>({id,content,nextTalk,nextTalk2:[],check:[],effect:[],effect2:[],option:[],roleIds:[],roles:[],highlights:[],screenEffect:[],bg:0,...more}),event=(id,talkId,more={})=>({id,title:'事件'+id,type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId,condition:[[2,100,3]],effect:[],options:[],...more}),option=(id,content,talkId)=>({id,content,talkId,talkId2:[],check:[],precondition:[],effect:[],effect2:[]});
const tables={
 PersonCfg:rows({id:9001,name:'苏晚',gender:2,init:[2],url:['role_a'],url2:['role_a']},{id:9002,name:'林舟',gender:1,init:[2],url:['role_a'],url2:['role_a']}),PersonGrowCfg:rows({id:9001},{id:9002}),KZoneProfileCfg:rows({id:9001,name:'',signature:''}),
 EvtCfg:rows(event(901001,[901001001],{type:2,npc:9001,condition:[[7,1,9001,50],[2,100,3]]}),event(901002,[901002001],{options:[90100201]})),
 TalkCfg:rows(talk(901001001,'在吗？',[],{option:[90100101]}),talk(901001002,'好。'),talk(901002001,'选吧。'),talk(901002002,'选了。')),OptionCfg:rows(option(90100101,'在',[901001002]),option(90100201,'去',[901002002])),
 KZoneMessageBoardCfg:rows({id:1999000,roles:[9002,9001],content:'踩踩',isPrivate:0,round:30,reply:0,cond:[[999,1000]]}),PhoneMsgCfg:rows({id:9001001,role:9001,content:'在吗',next:[9001002],option:null,cond:[[2,100,3]],effect:[]},{id:9001002,role:9001,content:'有事找你',next:[],option:null,cond:[],effect:[]}),
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const rest=()=>page.waitForTimeout(250*PACE),go=async(id,tab,row)=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await page.waitForFunction(id=>DeskHost.page?.def0.id===id&&DeskHost.page.s,id);await page.evaluate(([tab,row])=>{const P=DeskHost.page;if(tab)P.showTab(tab);if(row)P.select(String(row));},[tab,row]);await rest();},at=(t,id)=>page.evaluate(([t,id])=>DeskHost.page.s.get(t,id),[t,String(id)]),undo=()=>page.evaluate(()=>Desk.save.step(true)).then(rest);
 // Favour: one condition, the one that is shown.
 const favour=async()=>(await at('EvtCfg',901001)).condition.filter(c=>c[0]===7);await go('story',null,901001);assert.equal(await page.inputValue('[data-evfavor]'),'50');
 await page.click('[data-do=ev-favor][data-by="10"]');await rest();assert.deepEqual(await favour(),[[7,1,9001,60]]);await undo();assert.deepEqual(await favour(),[[7,1,9001,50]]);
 await page.fill('[data-evfavor]','30');await page.locator('[data-evfavor]').blur();await rest();assert.deepEqual(await favour(),[[7,1,9001,30]]);await undo();
 await page.evaluate(()=>{const P=DeskHost.page;P.s.edit('更换人物',()=>{P.s.set('EvtCfg','901001','npc',9002,{key:null});P.def0.on.npc(P,'901001',9002);});P.draw();});await rest();assert.deepEqual(await favour(),[[7,1,9002,50]]);await undo();
 // A copy has choices of its own.
 const made=await page.evaluate(async()=>{const P=DeskHost.page;P.select('901002');const before=new Set(Object.keys(P.s.doc.events));await P.def0.menu(P).find(x=>x.label==='复制事件和对话').run();const id=Object.keys(P.s.doc.events).find(k=>!before.has(k)),e=P.s.doc.events[id];return {id:Number(id),options:e.options,to:P.s.doc.options[e.options[0]].talkId};});
 assert.deepEqual([made.options.map(o=>Math.floor(o/100)),made.to.map(t=>Math.floor(t/1000))],[[made.id],[made.id]]);
 // A line with choices has no copy of its own: nothing would lead there.
 await page.evaluate(async()=>{await STUDIO_ENTER_EVENT(901001);await STUDIO_SHOW_STAGE();});await rest();const lines=()=>page.evaluate(()=>Object.keys(STUDIO_DOC.S.doc.talks).length),n=await lines();await page.evaluate(()=>{STUDIO_DOC.S.selected=901001001;STUDIO_DOC.render();});await rest();await page.evaluate(a=>{const b=document.createElement('button');b.dataset.action=a;document.querySelector('.workspace').append(b);b.click();b.remove();},'duplicate-talk');await rest();assert.equal(await lines(),n);await page.waitForFunction(()=>/不能单独创建副本/.test(document.querySelector('#toast-region')?.textContent||''));
 // An answer in a guestbook comes behind what it answers.
 await go('space','profile',9001);await page.evaluate(()=>{const P=DeskHost.page,ask=Desk.menu;Desk.menu=async()=>({v:'reply'});const b=document.createElement('button');b.dataset.id='1999000';return P.def0.acts['kz-mmenu'](P,b).finally(()=>Desk.menu=ask);});await rest();
 const reply=await page.evaluate(()=>Object.values(DeskHost.page.s.local('KZoneMessageBoardCfg')).find(r=>r.reply));assert.equal(reply.id,1999001);
 // Two messages in a row at the beginning: it is said, and the preview stops there.
 await go('messages',null,9001001);const text=()=>page.evaluate(()=>DeskHost.page.root.innerText);assert.match(await text(),/须由主角回复/);await page.click('[data-do=ms-play]');await page.waitForTimeout(1400*PACE);assert.match(await text(),/对方的下一条不会出现/);assert(!(await page.locator('.ms.play').innerText()).includes('有事找你'));
 // Chapters that are named by their titles stay connected when one gets another.
 await go('outline');await page.evaluate(()=>{const P=DeskHost.page;const id=P.s.add('StoryOutlineCfg',{title:'夏天',state:'草稿',events:[{key:'a',title:'相遇',plot:'见面',choices:[{text:'打招呼'}]},{key:'b',title:'再见',plot:'离开',after:'相遇',after_option:'相遇.打招呼'}]});P.select(String(id));});await rest();
 const other=()=>page.evaluate(()=>{const b=DeskHost.page.s.get('StoryOutlineCfg',DeskHost.page.id).events[1];return [b.after,b.after_option];});await page.click('[data-ch=a]');await rest();await page.fill('[data-ch=a] [data-set$="|events.0.title"]','初见');await page.locator('[data-ch=a] [data-set$="|events.0.title"]').blur();await rest();assert.deepEqual(await other(),['a','a.1']);await undo();assert.deepEqual(await other(),['相遇','相遇.打招呼']);
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
