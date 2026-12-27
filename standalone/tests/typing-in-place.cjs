'use strict';
// What one is typing in stays where it is (desk-bench.js, desk-kit.css, desk-pages.css): unfinished entries are named by a mark in
// the title bar, which leads to them and leaves out the one on the screen. A new entry can be written at once. The line from the
// list ends at its row. The buttons beside the stage end above the panel (page-story.js, styles.css).
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r]));
const tables={
 NegotiationChatCfg:rows({id:1300001,desc:'最近功课忙吗？',cond:[]},{id:1300002,desc:'',cond:[]}),
 TripEffectCfg:rows({id:1400001,desc:['在{0}看日落'],star:1,effect:[]}),
 LoveVindicateCfg:rows({id:1,target:0,txt:'一',color:'#ff0000'},{id:2,target:.2,txt:'二',color:'#00ff00'},{id:3,target:.1,txt:'三',color:'#0000ff'}),
 PersonStateCfg:rows({id:1500001,name:'困倦',hide:0,attrId:0,effect:[],duration:4,desc:'',icon:null,mutex:[],rateType:0}),
 PersonAttrCfg:rows({id:1600001,name:['声望'],min:0,max:null,sprite:[26],order:0,desc:'',tag:10,onlyValueInUI:0,valueInUI:'int',consume:0,uiType:0,color:[],waysTxt:null}),
 ItemCfg:Object.fromEntries(Array.from({length:60},(_,i)=>[1200001+i,{id:1200001+i,name:'物品 '+(i+1),type:1,desc:'说明',effect:i%2?[]:[[1,1,1,5]],itemTag:[]}])),
 EvtCfg:rows({id:901001,title:'相遇',type:1,talkId:[901001001],condition:[]}),TalkCfg:rows({id:901001001,content:'第一句。',option:[90100101,90100102],nextTalk:[]}),OptionCfg:rows({id:90100101,content:'留下'},{id:90100102,content:'离开'}),
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const rest=(ms=250)=>page.waitForTimeout(ms),open=async(id,tab,row)=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await page.waitForFunction(id=>DeskHost.page?.def0?.id===id&&!!DeskHost.page.s,id,{polling:50});await page.evaluate(([tab,row])=>{const P=DeskHost.page;if(tab)P.showTab(tab);if(row)P.select(String(row));},[tab,row]);await rest();};
 const mark=()=>page.evaluate(()=>document.querySelector('.b-main .b-lack')?.innerText.trim()||''),now=()=>page.evaluate(()=>[DeskHost.page.ui.tab,DeskHost.page.id,document.activeElement?.dataset?.set||'']);
 const still=async(field,...words)=>{const at=`.b-main [data-set="${field}"]:not([type=range])`;await page.click(at);const y=()=>page.evaluate(f=>{const n=document.activeElement;return n?.dataset?.set===f?Math.round(n.getBoundingClientRect().top):null;},field),was=await y();assert.notEqual(was,null);for(const w of words){await page.keyboard.press(process.platform==='darwin'?'Meta+a':'Control+a');if(w)await page.keyboard.type(w);else await page.keyboard.press('Backspace');await rest(160);assert.equal(await y(),was,`${field} moved or was left at “${w}”`);}};
 // The entry on the screen is not spoken of, the other one is named, and the mark leads to what is missing in it.
 await open('negotiation','chat',1300002);assert.equal(await mark(),'');await still('NegotiationChatCfg|1300002|desc','甲','');await open('negotiation','chat',1300001);assert.match(await mark(),/尚未填写内容$/);await still('NegotiationChatCfg|1300001|desc','','乙');
 await page.click('.b-lack');await rest(400);assert.deepEqual(await now(),['chat','1300002','NegotiationChatCfg|1300002|desc']);assert.equal(await mark(),'');
 assert.equal(await page.evaluate(()=>{const P=DeskHost.page;P.id='1300001';const own=P.lacks().length;P.ui.source.chat='native';const native=P.lacks().length;P.ui.source.chat='mine';return own+'/'+native;}),'1/0','nothing is said beside the original contents');
 // Made and written at once; several unfinished ones are counted, the menu leads to each.
 const count=()=>page.evaluate(()=>Object.keys(DeskHost.page.s.local('NegotiationChatCfg')).length);await page.evaluate(()=>DeskHost.page.draw());await rest();await page.click('.b-lh [data-do=add]');await rest();const [,made,field]=await now();assert.equal(field,`NegotiationChatCfg|${made}|desc`);await page.keyboard.press('Enter');await rest();assert.equal(await count(),3);await page.keyboard.type('丙');await rest();
 await page.click('.b-lh [data-do=add]');await rest();await page.evaluate(()=>DeskHost.page.select('1300001'));await rest();assert.match(await mark(),/等 2 项未完成$/);await page.click('.b-lack');await rest();await page.locator('.menu button',{hasText:'1300002'}).click();await rest(400);assert.equal((await now())[1],'1300002');
 // A problem of a whole table names its place from the other tabs as well, and waits while a number is typed.
 await open('love','gate');assert.match(await mark(),/起始成功率须逐档递增$/);await page.click('.b-lack');await rest(400);assert.deepEqual(await now(),['words',null,'LoveVindicateCfg|3|target']);await page.keyboard.press(process.platform==='darwin'?'Meta+a':'Control+a');await page.keyboard.type('30');await rest();assert.notEqual(await mark(),'','kept while typing');await page.evaluate(()=>document.activeElement.blur());await rest();assert.equal(await mark(),'');
 // A message about a field stands below it; a field does not take itself away.
 await open('travel','news',1400001);await still('TripEffectCfg|1400001|desc','{','{0','');await open('states',null,1500001);await still('PersonStateCfg|1500001|duration','0','12');assert.equal(await page.evaluate(()=>DeskHost.page.s.get('PersonStateCfg',1500001).duration),12);
 // The flea market is ordered by price, and a price that is being typed does not send its row away.
 await open('shops','flea');{const seat=()=>page.evaluate(()=>[...document.querySelectorAll('.b-main input[data-set$="|sell"]')].findIndex(n=>n===document.activeElement));await page.locator('.b-main input[data-set$="|sell"]').nth(3).click();const was=await seat();await page.keyboard.press(process.platform==='darwin'?'Meta+a':'Control+a');await page.keyboard.type('95',{delay:40});await rest();assert.equal(await seat(),was);assert.equal(await page.evaluate(()=>document.activeElement.value),'95');}
 // Every kind of trigger can be chosen and stays chosen, also those that are bound to something first.
 await open('story',null,901001);{const press=t=>page.evaluate(t=>[...document.querySelectorAll('.b-main button')].find(b=>b.innerText.trim()===t&&b.offsetParent)?.click(),t);for(const [group,kind]of [['恋爱','约会时'],['恋爱','谈论话题时'],['人物互动','打招呼时'],['行动与物品','执行指定行动时'],['电话','接听来电时'],['恋爱','约会时'],['人物互动','社交时']]){await press(group);await rest(120);await press(kind);await rest(200);assert(await page.evaluate(k=>[...document.querySelectorAll('.b-main button.on,.b-main button[aria-pressed=true]')].some(b=>b.innerText.trim()===k),kind),kind);}}
 // No upper limit is a choice of its own.
 await open('attributes',null,1600001);assert.equal(await page.evaluate(()=>[...document.querySelectorAll('.b-main [data-at$="|max"][aria-pressed=true]')].map(b=>b.innerText).join()),'不限');
 // The line from the list, after a click far down, after coming back and after the list has become shorter.
 const off=()=>page.evaluate(()=>{const n=document.querySelector('.b-link').getBoundingClientRect(),o=document.querySelector('.li.on').getBoundingClientRect();return Math.abs(n.top+n.height/2-o.top-o.height/2);});
 await open('items',null,1200044);await rest(500);assert(await off()<2);await open('attributes');await open('items');await rest(500);assert(await off()<2,'after coming back');await page.setViewportSize({width:1240,height:760});await rest(500);assert(await off()<2,'in a smaller window');
 // The stage: the panel grows with the options, all buttons beside the stage can still be clicked.
 await page.evaluate(async()=>{await STUDIO_NAV.openPage('story');await STUDIO_ENTER_EVENT(901001);await STUDIO_SHOW_STAGE();const A=STUDIO_DOC;A.selectTalk(901001001);DeskStory.open('flow');});await rest(600);
 for(const more of [0,4,8]){await page.evaluate(n=>{for(let i=0;i<n;i++)STUDIO_DOC.addOption('选项'+i);},more);await rest(500);const hidden=await page.evaluate(()=>[...document.querySelectorAll('.stage-strip button')].filter(b=>{const r=b.getBoundingClientRect();return !b.contains(document.elementFromPoint((r.left+r.right)/2,(r.top+r.bottom)/2));}).map(b=>b.innerText||b.dataset.tip));assert.deepEqual(hidden,[],'covered by the panel');}
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
