'use strict';
// Fields that stand in one place only. The growth of a person has a typed number for every grade, a card is written on
// the card itself, a setting shown by buttons is not repeated beside them, stories without a word in them can be told
// apart, and nothing moves away from the cursor while notes are added.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r])),part=(id,step,more={})=>({id,step,type:step===2?1:0,job:0,title:'',date:[2016,9],desc:'',texture:[],cond:[],effect:[],options:[],evt:[],...more});
const tables={
 PersonCfg:rows({id:9001,name:'新同学',gender:2,init:[2],nicknames:['',''],birthday:[1995,9,1]}),
 PersonGrowCfg:rows({id:9001,attr:[15,15,15],grow:[[1,2,3],[2,3,4],[3,4,5]],personalitys:[10,0,10,0,10,0,0,10],state:[],items:[],ItemPref:[],className:[-1,-1,-1,-1],studyRank:[3,15,25]}),
 EndingPartCfg:rows(part(910001,2,{title:'毕业那天',options:[9100011,9100012]}),part(910101,0),part(910201,0),part(910301,1,{job:9200001}),part(910401,1,{job:9200001}),part(910501,0)),
 EndingOptionCfg:rows({id:9100011,txt:'留下',part:910101,part2:0,cond:[],effect:[]},{id:9100012,txt:'',part:910201,part2:0,cond:[],effect:[]}),
 JobCfg:rows({id:9200001,name:'宇航员',unlock:0,needAttrs:[[1,1],[2,1],[4,0]],scoreRate:8,result:[[0,910301,1],[3000,910401,2]],scoreRankLv:7,weight:[300,1500,2000],effect:[],effectTips:''}),
 EndingDatingCfg:rows({id:9300001,name:'许知秋',gender:2,age:30,job:'教师',personal:'无车无房',motto:'',icon:0,cond:[],attrs:[[2,1000]],jump:910501,momTalk:'',fix:1}),
 RenshengguanMemoryCfg:rows({id:9400001,title:'晚霞',type:1,cond:[],desc:'',url:[],npcId:[],sceneId:0}),
 PersonAttrCfg:rows({id:0,name:['心情'],tag:10,order:0,sprite:[6]},{id:1,name:['智力'],tag:11,order:1,sprite:[1]}),
 TVCfg:rows({id:9500001,name:'节目',sub:'',groupName:'综合频道',cond:[[1,12,101,1,6],[2,4,1]],effect:[],talks:['']}),
 EvtCfg:rows({id:901001,title:'相遇',type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId:[],condition:[[2,0,5]],effect:[]}),
 MinigameCfg:rows({id:24,name:'弹钢琴',bgm:0}),MinigameActionCfg:rows({id:2401,mode:9600001,needRelation:3,cost:5,effect:[],startTalk:0,winTalk:0,loseTalk:0}),PianoCfg:rows({id:9600001,name:'曲子',time:.6,datas:[[8,1]],words:[]}),
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(process.env.CI?60000:15000);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const rest=()=>page.waitForTimeout(process.env.CI?400:160),open=async(id,row,ui={})=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await page.waitForFunction(id=>DeskHost.page?.def0?.id===id&&!!DeskHost.page.s,id,{polling:50});await page.evaluate(([row,ui])=>{const P=DeskHost.page;Object.assign(P.ui,ui);P.select(String(row));},[row,ui]);await rest();assert((await columns()).length<2,id+': the names of the rows stand in one column and look the same, '+(await columns()).join(' and '));};
 // Where the content of each row of the form starts, and how its name is written.
 const columns=()=>page.evaluate(()=>[...new Set([...DeskHost.page.root.querySelectorAll('.b-main .sr>:is(.sr-r,.fd,.lg):not(.full,.it-top)')].filter(n=>n.offsetHeight&&n.querySelector(':scope>.fd-l')).map(n=>{const c=n.querySelector(':scope>:is(.sr-c,.fd-c)'),s=getComputedStyle(n.querySelector(':scope>.fd-l'));return [Math.round(c.getBoundingClientRect().left-n.getBoundingClientRect().left)+' px',s.fontWeight,s.fontSize].join(' ');}))]);
 const value=(t,id,path)=>page.evaluate(a=>DeskHost.page.s.value(...a),[t,id,path]),focus=()=>page.evaluate(()=>{const a=document.activeElement;return a.dataset.grow??a.dataset.set?.split('|').slice(2).join('|')??a.nodeName;}),count=s=>page.locator(s).count();

 // Every grade has its number. Only the chosen ability of that grade changes; grades that were missing are filled up with the last one, not with zeros.
 await open('persons',9001,{part:'grow'});assert.equal(await count('[data-grow]'),12);await page.click('.cv-l [data-v="1"]');await rest();assert.deepEqual(await page.$$eval('[data-grow]',l=>l.slice(0,4).map(n=>n.value)),['2','3','4','4']);
 await page.click('[data-grow="4"]');await page.evaluate(()=>document.activeElement.select());await page.keyboard.type('12.5');await rest();assert.equal(await focus(),'4','typing goes on in the same field');let grow=await value('PersonGrowCfg','9001','grow');
 assert.equal(grow.length,12);assert.deepEqual([grow[0],grow[2],grow[3],grow[4],grow[11]],[[1,2,3],[3,4,5],[3,4,5],[3,12.5,5],[3,4,5]]);
 await page.keyboard.press('ArrowRight');assert.equal(await focus(),'5');await page.keyboard.type('8');await page.keyboard.press('Enter');assert.equal(await focus(),'6');await page.evaluate(()=>{DeskHost.page.undo();DeskHost.page.undo();});await rest();assert.deepEqual(await value('PersonGrowCfg','9001','grow'),tables.PersonGrowCfg[9001].grow,'one step of undo for each number');
 // A point of another ability takes its number into the field, also when the cursor is in the field of the same grade already.
 await page.click('[data-grow="2"]');await page.evaluate(()=>{document.querySelector('[data-pt="2,0"]').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));dispatchEvent(new PointerEvent('pointerup'));});await rest();assert.deepEqual([await focus(),await page.inputValue('[data-grow="2"]')],['2','3']);

 // A card is the only place where its fields are written.
 await open('dating',9300001);for(const [k,text]of[['name','许知夏'],['job','医生'],['motto','平平淡淡才是真。']]){const s=`[data-set="EndingDatingCfg|9300001|${k}"]`;assert.equal(await count(s),1,k);await page.fill('.dt '+s,text);await rest();assert.equal(await value('EndingDatingCfg','9300001',k),text);}
 assert.equal(await count('.dt [data-set$="|attrs.0.1"]'),1);
 await open('memories',9400001);for(const [k,text]of[['title','天台的晚霞'],['desc','风还在吹。']]){const s=`[data-set="RenshengguanMemoryCfg|9400001|${k}"]`;assert.equal(await count(s),1,k);await page.fill('.mem '+s,text);await rest();assert.equal(await value('RenshengguanMemoryCfg','9400001',k),text);}

 // Stories nobody has written yet carry the name of the place they are played at.
 await open('endings',910001);const names=await page.evaluate(()=>[...DeskHost.page.root.querySelectorAll('.li strong')].map(n=>n.textContent));assert.equal(new Set(names).size,6,names.join('、'));for(const name of['分支：留下','分支：毕业那天，选项 2','宇航员 1 星','宇航员 2 星','许知夏，相亲成功后'])assert(names.includes(name),name+' 不在 '+names.join('、'));
 // What is missing for a new occupation is said beside the button that adds it.
 await open('jobs',9200001);assert(await page.evaluate(()=>{const b=document.querySelector('[data-do=job-way]');return /无法选择该职业/.test(b.parentNode.textContent)&&b.getBoundingClientRect().bottom<innerHeight;}));

 // The grades stand on the buttons; the sentences show the other conditions, and clearing those keeps the grades.
 // The mood has the number 0 and stands in the list of attributes like any other, on the way every effect is added.
 await open('television',9500001);await page.click('.lg[data-hot="TVCfg|9500001|effect"] [data-do=lg-add]');await page.waitForSelector('.lg-menu input');await page.fill('.lg-menu input','增减属性');await rest();await page.locator('.lg-menu [data-t]').first().click();
 await page.waitForFunction(()=>document.querySelector('dialog[open].pick button[data-id="0"]'),null,{timeout:15000});assert.match(await page.$eval('dialog[open].pick button[data-id="0"]',n=>n.innerText),/心情/);await page.evaluate(()=>document.querySelector('dialog[open].pick button[data-id="0"]').click());await rest();
 assert.deepEqual((await value('TVCfg',9500001,'effect')).map(r=>r.slice(0,3)),[[1,1,0]]);assert.match(await page.$eval('.lg[data-hot="TVCfg|9500001|effect"] .lg-row',n=>n.innerText),/心情/);await page.evaluate(()=>DeskHost.page.s.set('TVCfg',9500001,'effect',[]));await rest();
 await open('television',9500001);assert.deepEqual(await page.$$eval('.lg[data-hot="TVCfg|9500001|cond"] .lg-row',l=>l.map(n=>n.dataset.key)),['1']);await page.click('.lg[data-hot="TVCfg|9500001|cond"] [data-do=lg-set]');await page.locator('.desk-menu button').filter({hasText:'清空条件'}).click();await rest();assert.deepEqual(await value('TVCfg','9500001','cond'),[[1,12,101,1,6]]);
 // How often an event happens: a number is asked for only when a number is wanted, and stays while “12” is typed.
 await open('story',901001,{view:'set'});const box='[data-set="EvtCfg|901001|maxcount"]';assert.equal(await count(box),0);await page.click('[data-do=ev-times][data-v="0"]');await rest();assert.equal(await focus(),'maxcount');await page.keyboard.type('1');await rest();assert.equal(await count(box),1);await page.keyboard.type('2');await rest();assert.equal(await page.evaluate(()=>DeskHost.page.s.get('EvtCfg',901001).maxcount),12);

 // The keys of the piano stay under the cursor while the score grows line by line.
 await open('minigames',24);await page.evaluate(()=>document.querySelector('.keys').scrollIntoView({block:'end'}));await rest();const y=()=>page.evaluate(()=>Math.round(document.querySelector('.keys').getBoundingClientRect().top)),was=await y();for(let i=0;i<30;i++)await page.click('.keys [data-v="9"]');assert(await page.evaluate(()=>document.querySelector('.score').clientHeight>120));assert(Math.abs(await y()-was)<=1);
 assert.deepEqual(errors,[]);console.log('PAGE_FIELDS_OK');
}finally{await browser?.close();await server?.stop();}})().catch(e=>{console.error(e);process.exitCode=1;});
