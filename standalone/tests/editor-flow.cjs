'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// Windows of one browser, as in life: a page with a browser context of its own takes its last message along when it is closed.
let shared;const newPage=async browser=>(await (shared||=browser.newContext({viewport:{width:1440,height:900}}))).newPage();
// The whole editor in a browser, against its real server and a small made-up mod, without the game:
// every page opens, a line can be written and saved, two windows keep each other's changes, and work
// that was never saved is back after the window was closed.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
let server,browser;const errors=[],read=name=>server.read(name);
const tables={
 EvtCfg:{901001:{id:901001,title:'午后的相遇',type:1,talkId:[901001001],condition:[],future:{keep:[1]}}},
 TalkCfg:{901001001:{id:901001001,content:'第一句。',nextTalk:[901001002],future:{keep:true}},901001002:{id:901001002,content:'第二句。',nextTalk:[]}},
 OptionCfg:{},PersonCfg:{9001:{id:9001,name:'新同学',sex:2}},
};
async function open(){
 const page=await newPage(browser);page.on('pageerror',error=>errors.push(error.stack||error.message));await page.goto(server.url);await entered(page);
 await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});return page;
}
const enter=page=>page.evaluate(async()=>{await STUDIO_NAV.openPage('story');await STUDIO_ENTER_EVENT(901001);STUDIO_WORKSHOP_NAV.hide();});
const save=page=>page.evaluate(async()=>[await Desk.save.run(),Desk.save.dirty(),Desk.save.failed]);
(async()=>{try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});let one=await open();
 assert.equal(await one.evaluate(()=>STUDIO_GAME.trouble?.kind),'unread');
 // Every page and each of its tabs.
 const pages=await one.evaluate(()=>Object.keys(DeskMap.pages));assert(pages.length>30);
 for(const id of pages){
  await one.evaluate(id=>STUDIO_NAV.openPage(id),id);await one.waitForFunction(id=>DeskHost.feature===id&&!STUDIO_WORKSHOP_NAV.busy(),id,{timeout:20000});
  for(const tab of await one.evaluate(()=>DeskHost.page?.def0?.tabs?.map(t=>t.id)||[])){await one.evaluate(tab=>DeskHost.page.showTab?.(tab),tab);await one.waitForTimeout(PACE*40);}
  assert.deepEqual(errors,[],'page '+id);
 }
 // What goes wrong is said in Chinese, and the original is kept in the error log: a fault of the code, an English answer, one that is no answer.
 const logs=async()=>(await server.api('game-locations')).errorLogs.count,had=await logs(),plain='操作未完成，请重试。详细原因已写入错误日志。';
 await one.evaluate(()=>STUDIO_NAV.openStory(1));assert.equal(await one.locator('#toast-region').innerText(),plain);
 for(const [answer,said] of [[{status:500,json:{error:'x is not defined'}},plain],[{contentType:'text/html',body:'<!doctype html>'},'本地服务返回了无法读取的结果。']]){await one.route('**/api/updates',route=>route.fulfill(answer));await one.evaluate(()=>STUDIO_OPEN_SETTINGS('about'));await one.waitForFunction(said=>document.querySelector('.st-b .empty p')?.innerText===said,said);await one.unroute('**/api/updates');}
 await one.locator('dialog.st [data-x]').click();for(let i=0;await logs()<had+3;i++){assert(i<PACE*50,'the originals are in the log');await one.waitForTimeout(100);}
 // A file that falls beside the places for files does not take the window away from the editor.
 assert.equal(await one.evaluate(()=>{const files=new DataTransfer();files.items.add(new File(['x'],'x.txt'));return document.body.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:files}));}),false);
 // Write the next line at the bottom of the script and save. Fields the editor does not know stay.
 await enter(one);await one.click('#talk-list .talk-card[data-id="901001002"]');await one.fill('#write-text','写在最后的一句。');await one.press('#write-text','Enter');await one.waitForFunction(()=>document.querySelectorAll('#talk-list .talk-card').length===3);
 assert.deepEqual(await save(one),[true,false,[]]);let talks=read('TalkCfg');const added=Object.values(talks).find(t=>t.content==='写在最后的一句。');assert(added);assert.deepEqual(talks[901001002].nextTalk,[added.id]);assert.deepEqual(talks[901001001].future,{keep:true});
 // Two windows: each saves its own change, both arrive on disk and in the other window.
 let two=await open();await enter(two);
 await one.evaluate(()=>{const A=STUDIO_DOC;A.mutate('改对话',()=>{A.S.doc.talks[901001001].content='一号窗口。';});});await two.evaluate(()=>{const A=STUDIO_DOC;A.mutate('改标题',()=>{A.S.doc.events[901001].title='二号窗口';});});
 assert.deepEqual(await save(one),[true,false,[]]);assert.deepEqual(await save(two),[true,false,[]]);assert.equal(read('TalkCfg')[901001001].content,'一号窗口。');assert.equal(read('EvtCfg')[901001].title,'二号窗口');assert.deepEqual(read('EvtCfg')[901001].future,{keep:[1]});
 await two.waitForFunction(()=>STUDIO_DOC.S.doc.talks[901001001].content==='一号窗口。',null,{timeout:20000});await one.waitForFunction(()=>STUDIO_DOC.S.doc.events[901001].title==='二号窗口',null,{timeout:45000});await two.close();
 // Closed without saving: the disk is untouched and the next window has the work again.
 await one.evaluate(()=>{const A=STUDIO_DOC;A.mutate('改对话',()=>{A.S.doc.talks[901001002].content='还没保存。';});});await one.waitForTimeout(PACE*2500);await one.close();assert.equal(read('TalkCfg')[901001002].content,'第二句。');
 one=await open();await one.waitForFunction(()=>Desk.save.dirty(),null,{timeout:20000});await enter(one);assert.equal(await one.evaluate(()=>STUDIO_DOC.S.doc.talks[901001002].content),'还没保存。');assert.deepEqual(await save(one),[true,false,[]]);assert.equal(read('TalkCfg')[901001002].content,'还没保存。');
 assert.deepEqual(errors,[]);console.log('EDITOR_FLOW_OK '+pages.length+' pages without the game, writing, saving, two windows, recovery after closing');
}finally{await browser?.close();await server?.stop();}
})().catch(error=>{console.error(error);if(server?.log)console.error(server.log.slice(-2000));process.exitCode=1;});
