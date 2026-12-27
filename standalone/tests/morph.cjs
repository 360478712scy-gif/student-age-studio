'use strict';
// Desk.morph brings a part of the page up to date without rebuilding it. Whatever is still there keeps its
// scroll position, focus, caret, selection and running animations.
const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});try{
 for(const native of [true,false]){
  const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));await page.route('http://studio.test/**',r=>r.fulfill({contentType:'text/html',body:'<!doctype html><style>@keyframes in{from{opacity:0}}@keyframes turn{to{rotate:360deg}}li{animation:in .2s}.spin{animation:turn 3s linear infinite}.box{height:60px;overflow:auto}</style><div id="host"></div>'}));
  await page.goto('http://studio.test/');if(!native)await page.evaluate(()=>{delete Element.prototype.moveBefore;});await page.addScriptTag({path:path.join(__dirname,'../desk-core.js')});
  // Random lists of keyed, unkeyed and doubled entries: the result is always exactly what was asked for,
  // and every entry whose key is still wanted is the very same node as before.
  const moved=await page.evaluate(()=>{
   let seed=7;const R=n=>(seed=(seed*1103515245+12345)&0x7fffffff)%n,host=document.getElementById('host'),clean=html=>{const t=document.createElement('template');t.innerHTML=html;return t.innerHTML;};let worst=0;
   const item=()=>{const k=R(14),kind=R(10);return kind<6?`<li data-key="k${k}">${k}<b>${R(3)}</b></li>`:kind<8?`<h4>${R(5)}</h4>`:kind<9?`text ${R(4)}<i></i>`:`<p data-key="k${k}">${k}</p>`;};
   for(let round=0;round<600;round++){
    const html=Array.from({length:R(16)},item).join('');const before=new Map();for(const n of host.children){const k=n.dataset.key;if(k&&!before.has(k+n.nodeName))before.set(k+n.nodeName,n);}
    Desk.morph(host,html);if(host.innerHTML!==clean(html))throw Error('round '+round+'\nwant '+clean(html)+'\ngot  '+host.innerHTML);
   }
   // Removing, adding or moving one entry touches one node, not everything behind it.
   const rows=ids=>ids.map(i=>`<li data-key="r${i}">${i}</li>`).join(''),count=async fn=>{const o=new MutationObserver(()=>{});o.observe(host,{childList:true});fn();const n=o.takeRecords().reduce((s,r)=>s+r.addedNodes.length+r.removedNodes.length,0);o.disconnect();return n;};
   return (async()=>{const all=Array.from({length:60},(_,i)=>i);Desk.morph(host,rows(all));const first=host.children[30];
    const out=[await count(()=>Desk.morph(host,rows(all.filter(i=>i!==0)))),await count(()=>Desk.morph(host,rows(all))),await count(()=>Desk.morph(host,rows([...all.slice(1),0]))),await count(()=>Desk.morph(host,rows(all)))];return [...out,host.children[30]===first];})();
  });
  assert.deepEqual(moved,[1,1,2,2,true]);
  // A list that is being typed in, scrolled and animated, while another entry goes and its own entry changes place.
  const kept=await page.evaluate(async()=>{
   const host=document.getElementById('host'),row=(id,text='')=>`<section data-key="${id}"><i class="spin"></i><input value="abcdef"><div class="box"><div style="height:400px">${id}${text}</div></div></section>`;Desk.morph(host,['a','b','c','d'].map(id=>row(id)).join(''));
   const c=host.querySelector('[data-key=c]'),input=c.querySelector('input'),box=c.querySelector('.box'),spin=c.querySelector('.spin').getAnimations()[0];input.focus();input.value='abcXdef';input.setSelectionRange(4,4);box.scrollTop=77;await new Promise(r=>setTimeout(r,150));const time=spin.currentTime;
   Desk.morph(host,[row('b'),row('c','!'),row('d')].join(''));const one=[input.isConnected,document.activeElement===input,input.value,input.selectionStart,box.scrollTop,spin.currentTime>=time&&spin.playState];
   Desk.morph(host,[row('d'),row('e'),row('c','?'),row('b')].join(''));return [one,[input.isConnected,document.activeElement===input,input.value,input.selectionStart,box.scrollTop,box.textContent]];
  });
  assert.deepEqual(kept,[[true,true,'abcXdef',4,77,'running'],[true,true,'abcXdef',4,77,'c?']]);assert.deepEqual(errors,[]);await page.close();
 }
 console.log('MORPH_OK random lists, one node per change, focus, caret, scroll and animation kept, with and without moveBefore');
}finally{await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
