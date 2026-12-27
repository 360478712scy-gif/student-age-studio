'use strict';
// 2.0 is another generation of the editor: it is offered at every start, taken only after a yes, and quiet once the author says so.
const assert=require('node:assert/strict'),path=require('node:path'),{chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
 async function start({available=true,quiet=false,busy=false,unsaved=false}={}){
  const page=await browser.newPage(),calls=[],errors=[];let status='current';page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://studio.test/**',async route=>{
   const name=new URL(route.request().url()).pathname;if(name==='/')return route.fulfill({contentType:'text/html; charset=utf-8',body:'<body><script src="/app-updates.js"></script>'});
   if(name==='/app-updates.js')return route.fulfill({path:path.join(__dirname,'../app-updates.js'),contentType:'text/javascript; charset=utf-8'});
   const what=route.request().method()+' '+name.replace('/api/updates','');calls.push(what);let body={managed:true,status,progress:40,currentVersion:'1.5.9'};
   if(name.endsWith('/next'))body={available,quiet,version:'v2.0.0',displayVersion:'2.0.0',notes:'说明<b>'};
   else if(name.endsWith('/next-quiet')||name.endsWith('/next-remind')){quiet=name.endsWith('-quiet');body={quiet};}
   else if(name.endsWith('/next-download')){status='downloading';body={...body,status};setTimeout(()=>{status='ready';},700);}
   else if(name.endsWith('/restart')){status='activating';body={...body,status};}
   return route.fulfill({contentType:'application/json',body:JSON.stringify(body)});
  });
  await page.addInitScript(([busy,unsaved])=>{window.STUDIO_BOOTSTRAPPING=busy;window.saves=0;window.STUDIO_NAV={saveAll:async()=>{window.saves++;return !unsaved;}};window.STUDIO_HAS_UNSAVED_CHANGES=()=>unsaved;},[busy,unsaved]);
  await page.goto('http://studio.test/');return {page,calls,errors,dialog:page.locator('.update-next')};
 }
 try{
  let f=await start();await f.dialog.waitFor();assert.match(await f.dialog.innerText(),/拾光工坊 2\.0 已发布/);assert(!f.calls.includes('POST /next-download'),'nothing is fetched before a yes');assert.equal(await f.page.locator('.update-next b').count(),0,'notes are text');
  await f.page.locator('[data-next-get]').click();await f.page.locator('.update-next progress').waitFor();await f.page.locator('[data-next-restart]').click();
  await f.page.waitForFunction(()=>window.saves===1);assert(f.calls.includes('POST /restart'),'saved first, then started again');assert.deepEqual(f.errors,[]);await f.page.close();
  f=await start();await f.dialog.waitFor();await f.page.locator('[data-next-quiet]').check();await f.page.locator('[data-next-close]').click();await f.dialog.waitFor({state:'detached'});assert(f.calls.includes('POST /next-quiet'));await f.page.close();
  for(const given of [{quiet:true},{available:false}]){f=await start(given);await f.page.waitForTimeout(700);assert.equal(await f.dialog.count(),0,JSON.stringify(given));await f.page.close();}
  f=await start({busy:true});await f.page.waitForTimeout(900);assert.equal(await f.dialog.count(),0,'not while the editor opens');await f.page.evaluate(()=>{window.STUDIO_BOOTSTRAPPING=false;});await f.dialog.waitFor({timeout:3000});await f.page.close();
  f=await start({unsaved:true});await f.dialog.waitFor();await f.page.locator('[data-next-get]').click();await f.page.locator('[data-next-restart]').click();await f.page.waitForTimeout(300);assert(!f.calls.includes('POST /restart'),'unsaved work keeps the editor open');assert.match(await f.dialog.innerText(),/尚未保存/);await f.page.close();
  console.log('UPDATE_OFFER_OK');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
