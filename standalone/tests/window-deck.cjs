'use strict';
// A large window stands in two parts, name and groups to the left, the rest to the right. Its content may be written anew
// while it is open (the asset library does so with every source): it is put together again before anything is drawn.
const assert=require('node:assert/strict'),path=require('node:path'),{chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
 try{
  const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('http://studio.test/**',r=>r.fulfill({contentType:'text/html; charset=utf-8',body:'<body></body>'}));await page.goto('http://studio.test/');
  for(const file of ['desk-core.js','ui-controls.js'])await page.addScriptTag({path:path.join(__dirname,'..',file)});
  const seen=await page.evaluate(async()=>{
   const write=(d,word)=>{d.innerHTML=`<header class="pane w-hd"><h2>${word}</h2></header><nav class="pane pick-groups"><button class="on">${word}</button></nav><section class="pane body">${word}</section>`;},out=[];
   const look=d=>out.push([d.dataset.deck,[...d.children].map(n=>n.className.split(' ').at(-1)).filter(c=>c.startsWith('deck')).sort().join(),d.querySelectorAll(':scope>.w-hd,:scope>nav,:scope>section').length,d.querySelector('.deck-l nav')?.innerText,d.querySelector('.deck-r .body')?.innerText]);
   const d=document.createElement('dialog');d.className='pick fw';write(d,'甲');document.body.append(d);d.showModal();look(d);
   for(const word of ['乙','丙']){write(d,word);let painted=false;requestAnimationFrame(()=>{painted=true;});await Promise.resolve();await 0;look(d);if(painted)out.push('late');}
   return out;
  });
  assert.deepEqual(seen,['甲','乙','丙'].map(w=>['two','deck-l,deck-r',0,w,w]));assert.deepEqual(errors,[]);console.log('WINDOW_DECK_OK');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
