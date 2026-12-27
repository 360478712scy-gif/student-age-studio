'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// Two windows write into the same event without a pause while both keep saving. Every line must be on disk at the
// end, once, and reachable from the first line. Several pairs run side by side, because what goes wrong here is timing.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const LINES=Number(process.env.TWO_WINDOWS_LINES||16),PAIRS=Number(process.env.TWO_WINDOWS_PAIRS||3),wait=ms=>new Promise(r=>setTimeout(r,ms));
const line=(id,content,next=[],more={})=>({id,content,nextTalk:next,roleIds:[],option:[],...more});
const tables=()=>({
 EvtCfg:{901001:{id:901001,title:'傍晚',type:1,talkId:[901001001],condition:[]}},
 TalkCfg:{901001001:line(901001001,'第一句。',[901001002]),901001002:line(901001002,'去不去？',[],{option:[90100101]}),901001003:line(901001003,'去了。')},
 OptionCfg:{90100101:{id:90100101,content:'去',talkId:[901001003]}},PersonCfg:{},
});
async function window_(browser,url,errors){
 const page=await browser.newPage({viewport:{width:1440,height:900}});page.on('pageerror',error=>errors.push(error.stack||error.message));await page.goto(url);await entered(page);
 await page.evaluate(async()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());await STUDIO_NAV.openPage('story');await STUDIO_ENTER_EVENT(901001);await STUDIO_SHOW_STAGE();});await page.waitForSelector('#write-text');return page;
}
const anywhere=page=>page.evaluate(()=>{const l=STUDIO_DOC.visibleIds();STUDIO_DOC.selectTalk(l[Math.floor(Math.random()*l.length)]);}),save=page=>page.evaluate(()=>Desk.save.run({quiet:true}));
async function pair(browser,number){
 const server=await launch(tables()),errors=[];try{
  const [one,two]=await Promise.all([window_(browser,server.url,errors),window_(browser,server.url,errors)]),texts=[];let stop=false;
  const other=(async()=>{for(let n=1;!stop;n++){const text='乙'+n+'。';await anywhere(two);await wait(60);await two.fill('#write-text',text);await two.press('#write-text','Enter');await wait(100);texts.push(text);await save(two);await wait(200);}})();
  const saver=(async()=>{while(!stop){await wait(300);await save(one).catch(()=>{});}})();
  for(let n=1;n<=LINES;n++){const text='甲'+n+'。';await one.locator('#write-text').pressSequentially(text,{delay:8});await one.press('#write-text','Enter');texts.push(text);await wait(40+Math.random()*120);if(n%7===0){await anywhere(one);await one.focus('#write-text');}}
  stop=true;await other;await saver;await wait(400);for(let round=0;round<2;round++){await save(one);await save(two);}
  const talks=server.read('TalkCfg'),options=server.read('OptionCfg'),all=Object.values(talks).map(t=>t.content||''),count=text=>all.filter(t=>t.includes(text)).length;
  assert.deepEqual(texts.filter(t=>count(t)!==1).map(t=>t+count(t)),[],`pair ${number}: lost or doubled`);
  const seen=new Set(),go=[...server.read('EvtCfg')[901001].talkId];while(go.length){const id=go.pop();if(!talks[id]||seen.has(id))continue;seen.add(id);go.push(...(talks[id].nextTalk||[]));for(const o of talks[id].option||[])go.push(...(options[o]?.talkId||[]));}
  assert.deepEqual(Object.values(talks).filter(t=>!seen.has(t.id)).map(t=>t.content),[],`pair ${number}: cut off from the story`);
  for(const page of[one,two])assert.deepEqual(await page.evaluate(()=>[Desk.save.dirty(),Desk.save.failed.map(f=>f.message)]),[false,[]]);assert.deepEqual(errors,[]);return texts.length;
 }catch(error){error.message+='\n'+String(server.log||'').slice(-600);throw error;}finally{await server.stop();}
}
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});try{
 const counts=await Promise.all(Array.from({length:PAIRS},(_,i)=>pair(browser,i+1)));console.log('TWO_WINDOWS_OK '+counts.join(', ')+' lines from two windows each, none lost');
}finally{await browser.close();}})().catch(error=>{console.error(error);process.exitCode=1;});
