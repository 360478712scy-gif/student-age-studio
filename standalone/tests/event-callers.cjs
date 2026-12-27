'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// Dialogue that something else plays (an option, small talk) is no unfinished event: the list says who plays it, the settings
// lead there, and an author may say so for one nobody here can find. Only what can never come keeps the mark.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const event=(id,title,more={})=>({id,title,type:0,npc:0,mapId:0,rate:1,maxcount:1,talkId:[id*1000+1],condition:[],...more}),line=(id,more={})=>({id,content:'第一句。',roleIds:[9001],nextTalk:[],option:[],...more});
const tables={
 EvtCfg:Object.fromEntries([event(901001,'闲聊开场',{type:2,npc:9001,condition:[[7,1,9001,20]]}),event(901002,'聊电影'),event(901003,'聊新歌'),event(901004,'没人带出'),event(901005,'排队的')].map(e=>[e.id,e])),
 TalkCfg:Object.fromEntries([line(901001001,{option:[90100101,90100102]}),line(901002001),line(901003001),line(901004001),line(901005001)].map(t=>[t.id,t])),
 OptionCfg:{90100101:{id:90100101,content:'聊电影',nextEvtId:901002},90100102:{id:90100102,content:'以后再说',effect:[[50,100,901005]]}},
 InteractCfg:{1:{id:1,npc:9001,name:'新同学',text:'正在聊新歌',map:[],talkId:901003001,cond:[],effect:[]}},PersonCfg:{9001:{id:9001,name:'新同学',sex:2,init:[2]}},
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});await page.evaluate(()=>STUDIO_NAV.openPage('story'));
 const said=()=>page.evaluate(()=>Object.fromEntries([...document.querySelectorAll('.li.ev')].map(n=>[n.querySelector('strong').textContent,[n.querySelector('small').textContent,/未完成/.test(n.querySelector('.ev-m').textContent)]]))),until=async(f,arg)=>page.waitForFunction(f,arg);
 await until(()=>[...document.querySelectorAll('.li.ev small')].some(n=>n.textContent.includes('引出')));
 assert.deepEqual(await said(),{闲聊开场:['与新同学社交时',false],聊电影:['由“闲聊开场”引出',false],聊新歌:['与新同学闲聊“正在聊新歌”后',false],没人带出:['新回合开始时',true],排队的:['新回合开始时',true]});
 // The settings say so too, without what such an event has no use for, and lead to the place.
 await page.evaluate(()=>DeskHost.page.select('901003'));await until(()=>document.querySelector('.ev-kinds .on')?.dataset.v==='called');
 assert.deepEqual(await page.evaluate(()=>[document.querySelector('[data-do=ev-led]').textContent,!!document.querySelector('[data-key=sr-rate]'),/始终满足/.test(document.querySelector('[data-key=sr-cond]').textContent)]),['与新同学闲聊“正在聊新歌”后',false,false]);
 // What is put in line is asked for its conditions once more.
 await page.evaluate(()=>DeskHost.page.select('901005'));await until(()=>/由“闲聊开场”引出时仍需要触发条件/.test(document.querySelector('[data-key=sr-cond]')?.textContent));
 // The author's own word counts, is one step back, and stands aside for conditions already written.
 await page.evaluate(()=>DeskHost.page.select('901004'));await until(()=>document.querySelector('.ev-kinds .on')?.dataset.v==='0');await page.click('.ev-kinds [data-v=called]');await until(()=>document.querySelector('.ev-kinds .on')?.dataset.v==='called');assert.deepEqual((await said())['没人带出'],['由其他剧情引出',false]);
 await page.keyboard.press(process.platform==='darwin'?'Meta+z':'Control+z');await until(()=>document.querySelector('.ev-kinds .on')?.dataset.v==='0');assert.equal((await said())['没人带出'][1],true);
 await page.click('.ev-kinds [data-v=called]');await until(()=>document.querySelector('.ev-kinds .on')?.dataset.v==='called');await page.evaluate(()=>Desk.save.run());assert.deepEqual(server.read('../../StudentAgeStudio/event-notes')['901004'],{called:1});
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
