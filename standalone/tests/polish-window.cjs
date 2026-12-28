'use strict';
// The window for polishing: the author's text changes only with “采用”, in one step that undo takes back whole; a line changed
// meanwhile is not overwritten, a broken connection goes on where it was, and closing asks only when something would be lost.
// Every line stands in its place, one line starts by itself, and what a stop has left can be gone on with.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const E=901001,L=n=>E*1000+n,O=n=>E*100+n,line=(n,content,next=[],option=[],who=[])=>({id:L(n),content,nextTalk:next.map(L),nextTalk2:[],roleIds:who,option,roles:[],check:[],effect:[],effect2:[]});
const TEXT=['铃声拖的很长。','你也还没走啊。','门锁了。','明天我来开门。'],MODEL={id:'own-1',name:'测试',kind:'api',status:'ready',models:[{id:'m1',name:'甲'},{id:'m2',name:'乙',default:true}]};
(async()=>{let server,browser;try{
 server=await launch({
  EvtCfg:{[E]:{id:E,title:'放学后',type:1,npc:0,mapId:0,rate:1,maxcount:1,talkId:[L(1)],condition:[],effect:[],options:[]}},PersonCfg:{3:{id:3,name:'小满',introduction:'话不多。',nicknames:[],init:[2],gender:2,birthday:[1995,9,1],url:[],url2:[]}},
  TalkCfg:{[L(1)]:line(1,TEXT[0],[2]),[L(2)]:line(2,TEXT[1],[],[O(1),O(2)],[3]),[L(3)]:line(3,TEXT[2],[4]),[L(4)]:line(4,TEXT[3],[],[1],[3])},
  OptionCfg:{[O(1)]:{id:O(1),content:'那走吧。',talkId:[L(3)],talkId2:[],effect:[],effect2:[],check:[],precondition:[]},[O(2)]:{id:O(2),content:'再等等。',talkId:[L(4)],talkId2:[],effect:[],effect2:[],check:[],precondition:[]}},
  PhoneMsgCfg:{1573001:{id:1573001,role:3,content:'到家了吗',next:[1573002],option:null,cond:[],effect:[]},1573002:{id:1573002,role:0,content:'刚到',next:[],option:null,cond:[],effect:[]}},
 });
 browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1280,height:760}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));
 // The service behind the window, line by line as the test wants it. No AI tool of this computer is looked for.
 let ways={links:[],last:{}},runs=[],script=()=>[];const parts=[];
 await page.route('**/api/assistant/polish**',async route=>{
  const q=route.request(),url=new URL(q.url()),json=v=>route.fulfill({contentType:'application/json',body:JSON.stringify(v)});
  if(q.method()==='POST'){const body=q.postDataJSON();if(body.stop){runs.at(-1).stopped=true;return json({ok:true});}runs.push(body);parts.length=0;parts.push(...script(body));return json({id:'job'+runs.length,count:body.rows.filter(r=>r.ask).length});}
  if(!url.searchParams.has('id'))return json(ways);const after=Number(url.searchParams.get('after')),part=parts.find(p=>p.some(e=>e.n>after));
  if(!part)return new Promise(()=>{});return route.fulfill({contentType:'application/x-ndjson',body:part.map(e=>JSON.stringify(e)+'\n').join('')+'{"t":"beat"}\n'}).catch(()=>{});
 });
 const number=list=>list.map((e,i)=>({...e,n:i+1})),row=(key,text)=>({t:'row',key,text}),same=key=>({t:'same',key}),end=(more={})=>({t:'end',error:'',stopped:false,...more}),T=n=>'TalkCfg|'+L(n);
 await page.goto(server.url);await entered(page);await page.evaluate(async e=>{Desk.state.set('guide',{welcome:1,off:true});Desk.state.set('motion',false);document.querySelectorAll('dialog[open]').forEach(d=>d.close());await STUDIO_NAV.openPage('story');await STUDIO_ENTER_EVENT(e);await STUDIO_SHOW_STAGE();},E);
 const texts=()=>page.evaluate(()=>{const S=STUDIO_DOC.S.doc;return [...STUDIO_DOC.visibleIds().map(i=>S.talks[i].content),...Object.values(S.options).map(o=>o.content)];}),open=()=>page.waitForSelector('dialog.po[open]'),shut=()=>page.waitForFunction(()=>!document.querySelector('dialog.po[open]')),
  list=()=>page.evaluate(()=>[...document.querySelectorAll('.po-r:not(.po-p)')].map(r=>[r.querySelector('.po-w').innerText,r.querySelector('.po-a').textContent,r.querySelector('textarea')?.value??r.querySelector('.po-q').innerText])),foot=()=>page.locator('.po .w-ft').innerText().then(t=>t.replace(/\s+/g,' ').trim()),over=()=>page.waitForFunction(()=>!document.querySelector('.po [data-stop]')),
  lines=()=>page.evaluate(()=>[...document.querySelectorAll('.po-l>*')].map(n=>n.matches('details')?n.querySelector('summary').innerText:(n.querySelector('.num').innerText||'-')+' '+(n.matches('.po-p')?n.className.replace(/po-[rp]|busy/g,'').trim()+(n.querySelector('.po-e').innerText?' '+n.querySelector('.po-e').innerText:''):'new'))),go=()=>page.locator('.po-go').innerText().then(t=>t.split(/\s+/)),changed_=()=>page.locator('.po-r:not(.po-p)');
 await page.waitForFunction(()=>{const S=STUDIO_DOC.S.doc;try{return STUDIO_DOC.visibleIds().every(i=>S.talks[i].content!==undefined);}catch{return false;}}); // the words of a line may come after the line
 const before=await texts();

 // Without an AI the window says so and leads to the settings.
 await page.click('#event-more');await page.getByText('润色对话',{exact:true}).click();await open();await page.waitForSelector('.po [data-set]');assert.match(await page.locator('.po-l').innerText(),/尚未连接 AI 工具/);assert(await page.locator('.po [data-start]').isDisabled());
 ways={links:[MODEL],last:{link:'own-1',model:'m1',effort:'low'}};await page.waitForSelector('.po [data-start]:not(:disabled)');assert.match(await page.locator('.po [data-model]').innerText(),/测试 · 甲/);
 assert.deepEqual(await lines(),['1 idle','2 idle','- idle','- idle','3 idle','4 idle'],'the text stands there before anything starts');assert.deepEqual(await go(),['开始润色']);assert.match(await page.locator('.po [data-degree=near]').innerText(),/旁白改用“你”/);

 // Row by row, over a connection that breaks in between.
 script=()=>{const all=number([same(T(3)),row(T(1),'铃声拖得很长。'),row(T(2),'你也没走呀。'),row('OptionCfg|'+O(1),'走吧。'),{t:'bad',key:T(4),why:'返回的结果改动了占位符'},same('OptionCfg|'+O(2)),end()]);return [all.slice(0,3),all.slice(3)];};
 await page.click('.po [data-degree=mend]');await page.fill('.po [data-wish]','保留方言');await page.click('.po [data-start]');await over();
 const sent=runs[0];assert.deepEqual([sent.link,sent.model,sent.effort,sent.degree,sent.wish,sent.about],['own-1','m1',undefined,'mend','保留方言',{小满:'话不多。'}]);assert.deepEqual(sent.rows.map(r=>[r.key,r.who,r.text,r.ask]),[[T(1),'旁白',TEXT[0],true],[T(2),'小满',TEXT[1],true],['OptionCfg|'+O(1),'选项','那走吧。',true],['OptionCfg|'+O(2),'选项','再等等。',true],[T(3),'旁白',TEXT[2],true],[T(4),'小满',TEXT[3],true]]);assert.match(sent.scene,/放学后/);
 assert.deepEqual(await list(),[['旁白',TEXT[0],'铃声拖得很长。'],['小满',TEXT[1],'你也没走呀。'],['选项','那走吧。','走吧。'],['小满',TEXT[3],'返回的结果改动了占位符，已保留原文。']]);assert.deepEqual(await lines(),['1 new','2 new','- new','- same 无需修改','3 same 无需修改','4 new'],'in the order of the event');assert.equal(await foot(),'已完成，3 项有修改。 采用 3 处修改');
 assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll('.po-r:not(.po-p)')].slice(0,2).map(r=>[...r.querySelectorAll('del,ins')].map(n=>n.tagName+n.textContent).join())),['DEL的,INS得','DEL还,DEL啊,INS呀']);assert.deepEqual(await texts(),before,'nothing is written before the author agrees');

 // One line keeps the author's words, one gets words of their own, one has been changed elsewhere meanwhile.
 await changed_().nth(1).locator('[data-take="0"]').click();await changed_().nth(2).locator('textarea').fill('走，回家。');await page.evaluate(id=>STUDIO_DOC.mutate('别处改动',()=>{STUDIO_DOC.S.doc.talks[id].content='铃声停了。';}),L(1));
 await page.waitForFunction(()=>/原文已有改动/.test(document.querySelector('.po-r').innerText));assert.equal(await foot(),'已完成，3 项有修改。 采用 1 处修改');assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll('.po-n')].map(n=>[n.children[0].offsetHeight===n.children[1].offsetHeight,n.children[0].textContent.slice(0,-1)===n.children[1].value])),[[true,true],[true,true]],'the marks lie under the letters');
 // That line once more, and only that one.
 script=()=>[number([row(T(1),'铃声停下了。'),end()])];await page.locator('.po-r').first().locator('[data-again]').click();await over();assert.deepEqual(runs[1].rows.filter(r=>r.ask).map(r=>[r.key,r.text]),[[T(1),'铃声停了。']]);assert.equal((await list())[2][2],'走，回家。','what was typed into another line stays');

 // Closing asks, because two changes would be lost; taking them over is one step.
 await page.keyboard.press('Escape');await page.click('.desk-ask [data-v=no]');const steps=await page.evaluate(()=>STUDIO_DOC.S.undo.length),changed=await texts();await page.click('.po [data-ok]');await shut();
 assert.deepEqual(await texts(),['铃声停下了。',...before.slice(1,4),'走，回家。','再等等。']);assert.deepEqual(await page.evaluate(()=>[STUDIO_DOC.S.undo.length,STUDIO_DOC.S.undo.at(-1).label]),[steps+1,'润色对话']);await page.evaluate(()=>STUDIO_DOC.undo());assert.deepEqual(await texts(),changed);

 // The bar over several lines: they are there at once with the lines around them, and it begins by itself with the degree kept from last time.
 script=()=>[number([row(T(2),'你也没走呀。')])];await page.click('[data-dialogue-select=open]');for(const n of [2,4])await page.locator(`#talk-list .talk-card[data-id="${L(n)}"]`).click().catch(()=>{});const picked=await page.evaluate(()=>document.querySelectorAll('.dialogue-batch-selected').length);await page.click('[data-dialogue-select=polish]');await open();await page.waitForSelector('.po-r:not(.po-p)');
 assert.equal((await page.locator('.po [data-range][aria-pressed=true]').innerText()).replace(/\s+/g,' '),`所选 ${picked} 句 2 个选项`);assert.equal(await page.locator('.po [data-degree][aria-pressed=true]').getAttribute('data-degree'),'mend');assert.equal(await page.inputValue('.po [data-wish]'),'保留方言','the request is kept with the mod');
 assert.deepEqual(runs[2].rows.filter(r=>r.ask).map(r=>r.key),[T(2),'OptionCfg|'+O(1),'OptionCfg|'+O(2),...picked>1?[T(4)]:[]],'the options go with the line they belong to');assert.equal((await lines())[0],'1 side');assert(await page.locator('.po [data-ok]').isDisabled());
 // Stopped: what has arrived stays, and only the rest is asked about when it goes on. One of these alone works as well.
 await page.click('.po [data-stop]');await over();assert.equal(runs[2].stopped,true);assert.match(await foot(),/已停止，其余 \d 项未处理/);assert.deepEqual(await go(),['继续润色','重新润色']);assert.equal((await lines())[2],'- idle 未处理');
 script=b=>[number([...b.rows.filter(r=>r.ask).map(r=>same(r.key)),end()])];await page.locator('.po-p').nth(1).hover();await page.locator('.po-p').nth(1).locator('[data-again]').click();await over();assert.deepEqual(runs[3].rows.filter(r=>r.ask).map(r=>r.key),['OptionCfg|'+O(1)]);
 await page.click('.po [data-rest]');await over();assert.deepEqual(runs[4].rows.filter(r=>r.ask).map(r=>r.key),['OptionCfg|'+O(2),...picked>1?[T(4)]:[]]);assert.deepEqual(await go(),['重新润色']);assert.equal((await list()).length,1);
 // An error keeps what is there as well. With nothing left to lose the window closes without a word.
 script=()=>[number([end({error:'额度已用完或请求过于频繁，请稍后重试或更换模型。'})])];await page.click('.po [data-start]');await over();assert.match(await foot(),/^额度已用完.*保留/);assert.equal((await list()).length,1);await changed_().first().locator('[data-take="0"]').click();await page.keyboard.press('Escape');await shut();assert.equal(await page.locator('.desk-ask[open]').count(),0);await page.click('[data-dialogue-select=close]');

 // One line, and an option by its own menu: nothing to press. The request of the author can be taken from the assistant's memory.
 await page.evaluate(()=>Desk.api('assistant/memory',{action:'add',text:'台词不用省略号',scope:'all'}));script=b=>[number([...b.rows.filter(r=>r.ask).map(r=>row(r.key,'改过。')),end()])];await page.locator(`#talk-list .talk-card[data-id="${L(1)}"]`).click({button:'right'});await page.locator('.desk-menu button',{hasText:'润色本句'}).click();await open();await page.waitForSelector('.po-r:not(.po-p)');await over();assert.deepEqual(runs.at(-1).rows.filter(r=>r.ask).map(r=>r.key),[T(1)]);assert.deepEqual((await lines()).slice(0,3),['1 new','2 side','- side']);
 await page.click('.po [data-rules]');await page.locator('.desk-menu button',{hasText:'台词不用省略号'}).click();await page.waitForFunction(()=>document.querySelector('.po [data-wish]').value==='保留方言\n台词不用省略号');await page.click('.po [data-rules]');await page.locator('.desk-menu button.on').click();await page.waitForFunction(()=>document.querySelector('.po [data-wish]').value==='保留方言');await page.click('.po [data-ok]');await shut();assert.equal((await texts())[0],'改过。');await page.evaluate(()=>STUDIO_DOC.undo());
 await page.locator('#talk-list .branch-folder-title').first().click({button:'right'});await page.locator('.desk-menu button',{hasText:'润色本项'}).click();await open();await page.waitForSelector('.po-r:not(.po-p)');await over();assert.deepEqual(runs.at(-1).rows.filter(r=>r.ask).map(r=>r.key),['OptionCfg|'+O(1)]);assert.equal(await page.locator('.po [data-range]').first().innerText(),'本项');await page.click('.po [data-all="0"]').catch(()=>{});await changed_().first().locator('[data-take="0"]').click();await page.keyboard.press('Escape');await shut();

 // A long text: what needs no change folds where it stands, the line before and after each change stays to be read.
 script=()=>[number([...Array.from({length:40},(_,i)=>i===9||i===10||i===30?row('x'+(i+1),`第${i+1}句改过。`):same('x'+(i+1))),end()])];await page.evaluate(()=>{const rows=Array.from({length:40},(_,i)=>({key:'x'+(i+1),no:i+1,name:'旁白',who:'旁白',text:`第${i+1}句。`}));Desk.polish.open({name:'长篇',at:'all',ranges:[{id:'all',label:'整个事件',keys:rows.map(r=>r.key)}],lines:rows,rows:async()=>rows,read:k=>rows.find(r=>r.key===k)?.text,write(){}});});await open();await page.waitForSelector('.po [data-start]:not(:disabled)');assert.match(await page.locator('.po-l').innerText(),/尚未开始/);
 await page.click('.po [data-start]');await over();assert.deepEqual(await lines(),['第 1–8 句无需修改','9 same 无需修改','10 new','11 new','12 same 无需修改','第 13–29 句无需修改','30 same 无需修改','31 new','32 same 无需修改','第 33–40 句无需修改']);await page.locator('.po-z>summary').first().click();assert.equal(await page.locator('.po-z[open] .po-r').count(),8);await page.click('.po [data-all="0"]');await page.keyboard.press('Escape');await shut();

 // Told in 我: the degree says beforehand what becomes of it. A line done once more is shown its neighbours as they will be, and taking only a part over is pointed out.
 script=b=>[number([...b.rows.filter(r=>r.ask).map(r=>r.text.includes('我')?row(r.key,r.text.replace('我','你')):same(r.key)),end()])];await page.evaluate(()=>{const rows=['我停好车。','天亮了。','我没有理他。'].map((text,i)=>({key:'y'+i,no:i+1,name:'旁白',who:'旁白',text}));Desk.polish.open({name:'第一人称',at:'all',told:true,ranges:[{id:'line',label:'本句',keys:['y2']},{id:'all',label:'整个事件',keys:rows.map(r=>r.key)}],lines:rows,rows:async()=>rows,read:k=>rows.find(r=>r.key===k)?.text,write(){}});});await open();await page.waitForSelector('.po [data-start]:not(:disabled)');
 await page.click('.po [data-degree=near]');assert.match(await page.locator('.po [data-degree=near]').innerText(),/旁白改用“你”/);await page.click('.po [data-range=line]');assert.match(await page.locator('.po [data-degree=near]').innerText(),/人称与前后文一致/);await page.click('.po [data-range=all]');await page.click('.po [data-start]');await over();assert.doesNotMatch(await foot(),/同时出现/);await changed_().first().locator('[data-take="0"]').click();assert.match(await foot(),/旁白同时出现“我”与“你”/);await changed_().first().locator('[data-take="1"]').click();
 await changed_().nth(1).locator('[data-again]').click();await over();assert.deepEqual(runs.at(-1).rows.map(r=>[r.text,r.ask]),[['你停好车。',false],['天亮了。',false],['我没有理他。',true]]);await page.click('.po [data-all="0"]');await page.keyboard.press('Escape');await shut();

 // Messages on the phone page go through the same window.
 await page.evaluate(()=>STUDIO_NAV.openPage('messages'));await page.waitForSelector('[data-do=ms-polish]');script=b=>[number([...b.rows.map(r=>row(r.key,r.text+'～')),end()])];await page.click('[data-do=ms-polish]');await page.waitForSelector('.po [data-start]:not(:disabled)');assert.match(await page.locator('.po [data-range=all]').innerText(),/2 条/);await page.click('.po [data-start]');await over();assert.match(await foot(),/已完成，2 条有修改/);await page.click('.po [data-ok]');await shut();
 const sms=()=>page.evaluate(()=>Object.values(DeskHost.page.s.local('PhoneMsgCfg')).map(r=>r.content));assert.deepEqual(await sms(),['到家了吗～','刚到～']);assert.equal(await page.evaluate(()=>DeskHost.page.s.past.at(-1).label),'润色对话');await page.evaluate(()=>DeskHost.page.undo());assert.deepEqual(await sms(),['到家了吗','刚到']);
 assert.deepEqual(errors,[]);console.log('POLISH_WINDOW_OK');
}finally{await browser?.close();await server?.stop();}})().catch(e=>{console.error(e);process.exit(1);});
