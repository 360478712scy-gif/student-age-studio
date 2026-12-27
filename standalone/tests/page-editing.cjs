'use strict';
// Editing on the content pages: typing is never cut off by a notice, one undo takes one step back, numbers fit what
// the game reads, and what is filled in automatically leaves the author's own entries alone.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r]));
(async()=>{let server,browser;try{
 server=await launch({
  ItemCfg:rows({id:1200001,name:'风铃',type:1,maxcount:10,value:2,sell:2,effect:[],itemTag:[]}),
  JobCfg:rows({id:1300001,name:'店长',unlock:-1,needAttrs:[[1,1],[2,1],[4,0]],scoreRate:8,result:[[0,0,1],[3000,0,2]],scoreRankLv:7,weight:[300,1500,2000],effect:[],effectTips:''}),
  MovieCfg:rows({id:1400001,name:'夏天',year:2010,prize:20,effects:[[1,1,0,20]],attrs:[0],cond:[],talks:[],icon:''}),
  ActionCfg:rows({id:1500001,name:'浇花',type:0,map:2,cost:[],cnt:1,effect:[],icon:'',interactable:[[1,20,1],[2,10,2008]],disableTxt:['小学时可用','2008 年可用'],attrs:[],unlock:[],beginTime:[2001,9],endTime:[],expReward:[]}),
  FriendRequestCfg:rows({id:1600001,npc:101,desc:'搬书',txt:'帮忙',resultTxt:'',cost:[[1,1,7,-10]],effect:10,interactCond:[[4,1,7,10],[4,1,30,50]],appearCond:[],weight:10}),
  TVCfg:rows({id:1700001,name:'节目',sub:'',groupName:'综合频道',cond:[],effect:[]}),
  NewsCfg:rows({id:4601,round:46,big:'新闻',type:0,content:'正文',img:'',comments:[],cond:[],effects:[[1,22,10,1]]}),
 });
 browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1280,height:760}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const rest=()=>page.waitForTimeout(250),open=async(id,row)=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await page.waitForFunction(id=>DeskHost.page?.def0?.id===id&&!!DeskHost.page.s,id,{polling:50});await page.evaluate(row=>DeskHost.page.select(String(row)),row);await rest();};
 const row=(t,id)=>page.evaluate(([t,id])=>DeskHost.page.s.get(t,id),[t,id]),set=async(t,id,path,v)=>{await page.evaluate(a=>DeskHost.page.s.set(...a,{key:null}),[t,id,path,v]);await rest();},undo=async()=>{await page.evaluate(()=>DeskHost.page.undo());await rest();},redo=async()=>{await page.evaluate(()=>DeskHost.page.redo());await rest();};
 const type=async(selector,text)=>{await page.click(selector);await page.evaluate(()=>{window.box=document.activeElement;window.box.select?.();});for(const c of text){await page.keyboard.type(c);await page.waitForTimeout(110);assert(await page.evaluate(()=>document.activeElement===window.box),'the caret left '+selector+' after “'+c+'”');}};
 // A notice that comes or goes while a number is typed does not take the field away.
 await open('jobs',1300001);await type('[data-set="JobCfg|1300001|result.0.0"]','120');assert.equal((await row('JobCfg',1300001)).result[0][0],120);
 // A new occupation brings three stories along: one undo takes all of them back, and so does deleting it.
 const stories=()=>page.evaluate(()=>Object.keys(DeskHost.page.s.local('EndingPartCfg')).length),steps=await page.evaluate(()=>DeskHost.page.s.past.length);await page.evaluate(()=>DeskHost.page.add());await rest();assert.equal(await stories(),3);assert.equal(await page.evaluate(()=>DeskHost.page.s.past.length),steps+1);await undo();assert.equal(await stories(),0);
 await page.evaluate(()=>DeskHost.page.add());await rest();await page.evaluate(()=>DeskHost.page.drop());await rest();assert.equal(await stories(),0);
 // What is in the field while another entry comes up belongs to the entry it was typed for.
 await page.evaluate(()=>DeskHost.page.add());await rest();await page.fill('input.b-name','甲');await page.evaluate(()=>{const n=document.querySelector('input.b-name');n.focus();n.value='乙';DeskHost.page.select('1300001');});await rest();assert.equal((await row('JobCfg',1300001)).name,'店长');assert(await page.evaluate(()=>Object.values(DeskHost.page.s.local('JobCfg')).some(r=>r.name==='乙')));
 // An opened part stays open while something in it is edited.
 await open('news',4601);await page.click('details.raw summary');await rest();await type('[data-hot$="|effects"] .tk-n','2');await rest();assert(await page.evaluate(()=>document.querySelector('details.raw').open));
 // Whole numbers where the game reads whole numbers: it drops an entry with a fraction there.
 await open('items',1200001);for(const [field,want]of[['maxcount',4],['value',3.6]]){await page.evaluate(field=>{const n=document.querySelector(`input[data-set="ItemCfg|1200001|${field}"]`);n.value='3.6';n.dispatchEvent(new Event('change',{bubbles:true}));},field);assert.equal((await row('ItemCfg',1200001))[field],want,field);}
 // A first line typed into a list that is not there yet makes a list.
 await open('television',1700001);await type('[data-set="TVCfg|1700001|talks.0"]','好看');assert.deepEqual((await row('TVCfg',1700001)).talks,['好看']);
 // What follows from another field goes back with it, and undoing again reaches the step before.
 await open('movies',1400001);const first=await row('MovieCfg',1400001);await set('MovieCfg','1400001','name','秋天');await set('MovieCfg','1400001','effects',[[1,1,2,20]]);assert.deepEqual((await row('MovieCfg',1400001)).attrs,[2]);const last=await row('MovieCfg',1400001);
 await undo();assert.deepEqual((await row('MovieCfg',1400001)).effects,[[1,1,0,20]]);await undo();assert.deepEqual(await row('MovieCfg',1400001),first);await redo();await redo();assert.deepEqual(await row('MovieCfg',1400001),last);
 // The hint of a condition stays with its condition.
 await open('actions',1500001);await page.evaluate(()=>DeskHost.page.s.list('ActionCfg','1500001','interactable',l=>l.splice(0,1)));await rest();assert.deepEqual((await row('ActionCfg',1500001)).disableTxt,['2008 年可用']);await undo();assert.deepEqual((await row('ActionCfg',1500001)).disableTxt,['小学时可用','2008 年可用']);
 // The check of the price follows the price; other conditions about resources belong to the author.
 await open('friend-requests',1600001);await set('FriendRequestCfg','1600001','cost.0.3',-20);assert.deepEqual((await row('FriendRequestCfg',1600001)).interactCond,[[4,1,7,20],[4,1,30,50]]);
 // Something made a moment ago can be searched before it is saved, by its present name.
 await open('items',1200001);await set('ItemCfg','1200001','name','夜光风铃');await page.keyboard.press('Control+k');await page.waitForSelector('#desk-drop:not(.out)');await page.keyboard.type('夜光');await page.waitForFunction(()=>/夜光风铃/.test(document.querySelector('.desk-find-list').textContent));
 // Closing and opening again at once works; the words do not land in the page behind it.
 await page.keyboard.press('Escape');await page.keyboard.press('Control+k');assert(await page.evaluate(()=>!!document.querySelector('#desk-drop:not(.out)')&&document.activeElement.id==='desk-q'));await page.keyboard.press('Escape');
 assert.deepEqual(errors,[]);console.log('PAGE_EDITING_OK');
}finally{await browser?.close();await server?.stop();}
})().catch(error=>{console.error(error);process.exitCode=1;});
