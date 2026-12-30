'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// The pages of content: what is looked up knows its number, small tables open where they are written, one item leaving a group leaves the
// others their turn, and changing one thing does not change another.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const item=(id,name)=>({id,name,type:1,desc:'',value:1,effect:[],usingEffect:[],itemTag:[],icon:'item/x'}),ware=(id,probability)=>({id,type:1,time:2001,price:3,group:5001,probability,cond:[],discountRound:0}),rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r]));
const tables={
 ItemCfg:rows(item(5001,'甲'),item(5002,'乙'),item(5003,'丙')),ShopCfg:rows(ware(5001,2),ware(5002,0),ware(5003,0)),PersonStateCfg:rows({id:1500001,name:'疲惫',hide:0,attrId:0,effect:[],duration:12,desc:'',mutex:[],rateType:0},{id:1500002,name:'心情',hide:0,attrId:0,effect:[],duration:0,desc:'',mutex:[],rateType:0}),
 PersonCfg:rows({id:9001,name:'苏晚',introduction:'爱看海。',gender:2,init:[2],url:['role_a'],url2:['role_a']},{id:9002,name:'林舟',gender:1,init:[2],url:['role_a'],url2:['role_a']}),PersonGrowCfg:rows({id:9001},{id:9002}),
 LoveRibbonCfg:rows({id:1001,names:['路人'],content:'平安',content2:'',weight:20,cond:[]},{id:1002,names:[],content:'顺利',content2:'',weight:20,cond:[]},{id:900101,names:[],content:'一直在一起',content2:'',weight:0,cond:[]}),
 ClubDailyCfg:rows({id:1950001,name:'观影',desc:'',icon:'',attr:0,effect:[]}),EvtCfg:rows({id:901001,title:'散场',type:131,npc:1950001,mapId:0,rate:1,maxcount:1,talkId:[],condition:[]}),
 TalkCfg:rows({id:901001001,roles:[],content:'做到了。',nextId:0},{id:901001002,roles:[],content:'真不错。',nextId:0}),IntentCfg:rows({id:1600001,name:'早起',npc:9001,group:0,reward:[[1,1,0,5]],condition:[],demand:[],finishTalk:[901001001,901001002],failTalk:[],finishType:0,round:0,targetRound:0}),
 NegotiationCfg:rows({id:1500001,group:1500001,name:'零花钱',name1:'多一点',type:0,difficulty:10,before:0,condition:[],condition2:0,effect1:[[1,1,0,5]],talks:[901001002,901001001,901001002],talks2:[]}),GiftEvtCfg:rows({id:1500001,item:5001,npc:[9001,9002],talkId:[[901001001,901001002],[901001001]],type:[0,0],cond:[],redpoint:0}),
 KZoneProfileCfg:rows({id:9001,name:'',signature:''}),KZoneMessageBoardCfg:rows({id:900101,roles:[9002,9001],content:'踩踩',isPrivate:0,round:30,reply:0,cond:[]},{id:1000000,roles:[9002,9001],content:'又来',isPrivate:0,round:31,reply:0,cond:[]}),
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const until=(f,arg)=>page.waitForFunction(f,arg),go=async(id,tab,row)=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await until(id=>DeskHost.page?.def0.id===id&&DeskHost.page.s,id);await page.evaluate(([tab,row])=>{const P=DeskHost.page;if(tab)P.showTab(tab);if(row)P.select(String(row));},[tab,row]);await page.waitForTimeout(120*PACE);},at=(t,id)=>page.evaluate(([t,id])=>DeskHost.page.s.get(t,id),[t,String(id)]),undo=()=>page.evaluate(()=>Desk.save.step(true));
 // Goods: two of three come in, whoever is the first of them.
 const shelf=async()=>Object.fromEntries(await page.evaluate(()=>Object.values(DeskHost.page.s.all('ShopCfg')).map(r=>[r.id,[r.group,r.probability]])));
 await go('shops','store',5001);await page.evaluate(()=>DeskHost.page.def.acts?DeskHost.page.def.acts['ware-solo']?.(DeskHost.page):DeskHost.page.def0.acts['ware-solo'](DeskHost.page));await page.evaluate(()=>{const P=DeskHost.page;if(P.s.get('ShopCfg','5001').group)P.def0.acts['ware-solo'](P);});assert.deepEqual(await shelf(),{5001:[0,1],5002:[5001,2],5003:[5001,0]});await undo();assert.deepEqual(await shelf(),{5001:[5001,2],5002:[5001,0],5003:[5001,0]});
 // A state keeps how long it lasts.
 await go('states',null,1500001);const kind=v=>page.click(`[data-do=put][data-at="PersonStateCfg|${'$'}{0}|hide"]`.replace('${0}',v[0])+`[data-v="${v[1]}"]`);await kind([1500001,1]);assert.equal((await at('PersonStateCfg',1500001)).duration,12);await kind([1500001,2]);assert.equal((await at('PersonStateCfg',1500001)).duration,-1);await kind([1500001,0]);assert.equal((await at('PersonStateCfg',1500001)).duration,12);
 await go('states',null,1500002);await kind([1500002,1]);assert.equal((await at('PersonStateCfg',1500002)).duration,0);
 // Cards without a name are still cards, and what a lover writes is not among them.
 await go('love','tree');const names=()=>page.evaluate(()=>[...DeskHost.page.root.querySelectorAll('.li strong')].map(n=>n.textContent));assert.deepEqual(await names(),['无署名','路人']);await go('love','lover');assert.deepEqual(await names(),['一直在一起']);
 // A talk that is taken off leaves nothing behind: the game gives no reward for a talk numbered 0. Two of them are for him and for her.
 await go('goals',null,1600001);const off=async i=>{await page.click(`[data-do=unpick][data-at="IntentCfg|1600001|finishTalk.${i}"]`);await page.waitForTimeout(250*PACE);},said=()=>page.evaluate(()=>[DeskHost.page.s.get('IntentCfg','1600001').finishTalk,[...DeskHost.page.root.querySelectorAll('.b-bd *')].filter(n=>!n.children.length&&/^完成对话/.test(n.textContent)).map(n=>n.textContent)]);
 assert.deepEqual(await said(),[[901001001,901001002],['完成对话（男主角）','完成对话（女主角）']]);await off(1);assert.deepEqual(await said(),[[901001001],['完成对话']]);await off(0);assert.deepEqual(await said(),[[],['完成对话']]);
 // Elsewhere each place has a meaning of its own, and stays: opening, success and failure of a negotiation, him and her for a gift.
 const cut=async(t,id,path)=>{await page.click(`[data-do=unpick][data-at="${t}|${id}|${path}"]`);await page.waitForTimeout(250*PACE);return (await at(t,id))[path.split('.')[0]];};
 await go('negotiation','mom',1500001);assert.deepEqual(await cut('NegotiationCfg',1500001,'talks.0'),[0,901001001,901001002]);assert.deepEqual(await cut('NegotiationCfg',1500001,'talks.1'),[0,0,901001002]);assert.deepEqual(await cut('NegotiationCfg',1500001,'talks.2'),[]);
 await go('external-dialogues','gift',1500001);assert.deepEqual(await cut('GiftEvtCfg',1500001,'talkId.0.0'),[[0,901001002],[901001001]]);assert.deepEqual(await cut('GiftEvtCfg',1500001,'talkId.1.0'),[[0,901001002],[]]);
 // Rows that are only looked up.
 assert.deepEqual(await page.evaluate(async()=>{const s=Desk.docStore(STUDIO_PROJECTS()[0]);await s.need('PersonStateCfg');const S=new Desk.Store(STUDIO_PROJECTS()[0]);await S.load([],['PersonCfg']);return [S.ref('PersonCfg','9001').id,S.ref('PersonCfg','9001').introduction];}),[9001,'爱看海。']);
 // Small tables open where they are written.
 const where=async(t,id)=>{await page.evaluate(([t,id])=>DeskShell.openRecord(t,id,''),[t,id]);await page.waitForTimeout(300*PACE);return page.evaluate(()=>[DeskHost.page.def0.id,DeskHost.page.table,String(DeskHost.page.id)]);};
 assert.deepEqual(await where('PersonGrowCfg','9002'),['persons','PersonCfg','9002']);assert.deepEqual(await where('KZoneMessageBoardCfg','900101'),['space','KZoneProfileCfg','9001']);assert.deepEqual(await where('KZoneMessageBoardCfg','1000000'),['space','KZoneProfileCfg','9001'],'its number says nothing about the host');
 // What is gone is said to be gone.
 for(const [t,id]of [['KZoneMessageBoardCfg','1999999'],['ItemCfg','1999999']]){await page.evaluate(()=>document.querySelectorAll('.toast').forEach(n=>n.remove()));await page.evaluate(([t,id])=>DeskShell.openRecord(t,id,''),[t,id]);await page.waitForFunction(()=>/未找到这条内容/.test(document.querySelector('#toast-region')?.textContent||''));}
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
