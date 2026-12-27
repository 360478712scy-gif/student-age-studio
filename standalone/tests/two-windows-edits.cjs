'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// Windows of one browser, as in life: a page with a browser context of its own takes its last message along when it is closed.
let shared;const newPage=async browser=>(await (shared||=browser.newContext({viewport:{width:1440,height:900}}))).newPage();
// What two windows can do to the same event at once besides writing lines: change its number, delete, undo, close and open
// again. Every step is waited for, so each case is the same every time.
const assert=require('node:assert/strict'),{launch,entered}=require('./editor-server.cjs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const line=(id,content,next=[])=>({id,content,nextTalk:next,roleIds:[],option:[]});
const tables=()=>({EvtCfg:{901001:{id:901001,title:'傍晚',type:1,talkId:[901001001],condition:[]}},TalkCfg:Object.fromEntries([1,2,3,4,5].map(n=>[901001000+n,line(901001000+n,'原'+n+'。',n<5?[901001001+n]:[])])),OptionCfg:{},PersonCfg:{}});
async function window_(browser,url,errors){
 const page=await newPage(browser);page.on('pageerror',error=>errors.push(error.stack||error.message));await page.goto(url);await entered(page);
 await page.evaluate(async()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());await STUDIO_NAV.openPage('story');await STUDIO_ENTER_EVENT(Object.values(STUDIO_DOC.S.doc.events)[0].id);await STUDIO_SHOW_STAGE();
  window.at=text=>{const S=STUDIO_DOC.S,id=Object.keys(S.doc.talks).find(id=>STUDIO_DOC.Remote.summary(S.doc.talks[id]).startsWith(text));STUDIO_DOC.selectTalk(Number(id));return Number(id);};
  // A line that is still being read cannot be changed. No step may be left out without a word.
  window.ready=async()=>{while(STUDIO_DOC.S.segmentLoading)await new Promise(r=>setTimeout(r,20));};window.write=async(after,text)=>{const n=()=>Object.keys(STUDIO_DOC.S.doc.talks).length,was=n();at(after);await ready();STUDIO_DOC.addTalk(false,{line:{text,role:null}});if(n()!==was+1)throw Error('not written: '+text);};window.retext=async(from,to)=>{const id=at(from),S=STUDIO_DOC.S;await STUDIO_DOC.Remote.ensure(S.doc.talks,[id]);await ready();if(!STUDIO_DOC.mutate('修改正文',()=>{S.doc.talks[id].content=to;}))throw Error('not changed: '+to);};});return page;
}
const save=async page=>{const ok=await page.evaluate(()=>Desk.save.run({quiet:true}));assert.equal(ok,true);assert.deepEqual(await page.evaluate(()=>[Desk.save.dirty(),Desk.save.failed.map(f=>f.message)]),[false,[]]);},sync=page=>page.evaluate(()=>Desk.save.sync());
const story=server=>{const talks=server.read('TalkCfg'),events=Object.values(server.read('EvtCfg'));assert.equal(events.length,1);const out=[],seen=new Set();let id=events[0].talkId[0];while(id&&!seen.has(id)){seen.add(id);out.push(talks[id].content);id=talks[id].nextTalk?.[0];}assert.deepEqual(Object.values(talks).filter(t=>!seen.has(t.id)).map(t=>t.content),[],'lines nothing leads to');return [events[0].id,out.join(' ')];};
const cases={
 // Saving puts the numbers in order. A step from before that must not carry the old text of every line that got another number.
 async 'undo leaves what the other window changed'(one,two,server){
  await two.evaluate(()=>write('原1','乙写。'));await save(two);await sync(one);await one.evaluate(()=>retext('原3','原3，甲改过。'));await save(one);await sync(two);
  await two.evaluate(()=>STUDIO_DOC.undo());await save(two);assert.deepEqual(story(server),[901001,'原1。 原2。 原3，甲改过。 原4。 原5。']);
  await two.evaluate(()=>STUDIO_DOC.redo());await save(two);assert.deepEqual(story(server),[901001,'原1。 乙写。 原2。 原3，甲改过。 原4。 原5。']);
 },
 async 'a new number for the event takes along what the other window wrote'(one,two,server){
  await two.evaluate(()=>STUDIO_DOC.renameEvent(901001,901555));await one.evaluate(async()=>{await write('原2','甲写。');await retext('原4','原4，甲改过。');});await save(one);
  await two.evaluate(()=>write('原5','乙写。'));await save(two);assert.deepEqual(story(server),[901555,'原1。 原2。 甲写。 原3。 原4，甲改过。 原5。 乙写。']);await sync(one);assert.equal(await one.evaluate(()=>STUDIO_DOC.S.event),901555);
 },
 // The number of the deleted line goes to the next one. The change made here still belongs to the deleted line.
 async 'a line changed here while it was deleted there keeps its place'(one,two,server){
  await one.evaluate(()=>{at('原2');window.dispatchEvent(new KeyboardEvent('keydown'));document.querySelector('#talk-list .talk-card.selected').focus();});await one.keyboard.press('Delete');await save(one);assert.deepEqual(story(server),[901001,'原1。 原3。 原4。 原5。']);
  await two.evaluate(()=>retext('原2','原2，乙改过。'));await save(two);assert.deepEqual(story(server),[901001,'原1。 原2，乙改过。 原3。 原4。 原5。']);
 },
 async 'a step taken while a save is under way knows its numbers'(one,two,server){
  await one.route('**/api/save-all',async route=>{await new Promise(r=>setTimeout(r,500));await route.continue();});await one.evaluate(()=>write('原1','甲写。'));const saving=save(one).catch(()=>{});await one.waitForFunction(()=>STUDIO_DOC.S.saving);
  await one.evaluate(()=>{at('原3');STUDIO_DOC.addOption('选项');});await saving;await one.evaluate(()=>STUDIO_DOC.undo());assert.deepEqual(await one.evaluate(()=>STUDIO_DOC.S.idMappings),{});
  await two.evaluate(()=>retext('原4','原4，乙改过。'));await save(two);await save(one);assert.deepEqual(story(server),[901001,'原1。 甲写。 原2。 原3。 原4，乙改过。 原5。']);
 },
 // The same words written twice are two options and two lines, although both windows give them the same number. New options get a number by chance.
 async 'the same words in both windows are two options and two lines'(one,two,server){
  const option=(page,after)=>page.evaluate(async after=>{at(after);await ready();STUDIO_DOC.addOption('好的');},after);for(const page of[one,two]){await page.evaluate(()=>{const real=crypto.getRandomValues.bind(crypto);crypto.getRandomValues=a=>a instanceof Uint32Array?a.fill(0):real(a);});await option(page,'原2');await page.evaluate(()=>write('原5','嗯。'));}
  const numbers=page=>page.evaluate(()=>Object.keys(STUDIO_DOC.S.doc.options));assert.deepEqual(await numbers(one),await numbers(two));await save(one);await save(two);await save(one);const talks=server.read('TalkCfg'),options=server.read('OptionCfg'),at=Object.values(talks).find(t=>t.content==='原2。');
  assert.deepEqual(at.option.map(id=>options[id].content),['好的','好的']);assert.equal(new Set(at.option).size,2);assert.equal(Object.keys(options).length,2);assert.equal(Object.values(talks).filter(t=>t.content==='嗯。').length,2);
  // Once more after the answer of a save got lost: what this window has written itself does not come twice.
  await one.route('**/api/save-all',async route=>{await route.fetch();await route.abort();},{times:1});await option(one,'原3');await one.evaluate(()=>Desk.save.run({quiet:true}));await save(one);
  const after=server.read('TalkCfg');assert.equal(Object.values(after).find(t=>t.content==='原3。').option.length,1);assert.equal(Object.keys(server.read('OptionCfg')).length,3);
 },
 // Both windows write other words into the same line. The later save counts; the other words can be read, put back, taken away again, and are there after a restart.
 async 'the same line changed in both windows'(one,two,server,open){
  await one.evaluate(()=>retext('原3','原3，甲写。'));await two.evaluate(()=>retext('原3','原3，乙写。'));await save(one);await save(two);assert.deepEqual(story(server),[901001,'原1。 原2。 原3，乙写。 原4。 原5。']);
  const kept=page=>page.evaluate(()=>Desk.save.replaced().map(x=>[x.label,x.name,x.field,x.kept,x.others.map(o=>o.value)]));assert.deepEqual(await kept(two),[['对话','傍晚','正文','原3，乙写。',['原3，甲写。']]]);assert.match(await two.textContent('#toast-region'),/^对话“傍晚”的正文在别处也有修改，已采用本窗口的内容/);
  // A line in front moves the number on. The list is open while the words are put back.
  await two.evaluate(()=>write('原1','乙插入。'));await save(two);await two.click('#studio-save-state');await two.waitForSelector('.sv-pop article');assert.match(await two.innerText('.sv-pop article'),/原3，乙写。[^]*原3，甲写。/);
  await two.click('.sv-pop [data-use]');await two.waitForFunction(()=>Desk.save.dirty());const now=()=>two.evaluate(()=>STUDIO_DOC.Remote.summary(STUDIO_DOC.S.doc.talks[901001004]));assert.equal(await now(),'原3，甲写。');assert.match(await two.innerText('.sv-pop article'),/当前\s*原3，甲写。[^]*原3，乙写。/);
  await two.evaluate(()=>Desk.closePop());await two.evaluate(()=>Desk.save.step(true));assert.equal(await now(),'原3，乙写。');await two.evaluate(()=>Desk.save.step(false));assert.equal(await now(),'原3，甲写。');await save(two);assert.deepEqual(story(server),[901001,'原1。 乙插入。 原2。 原3，甲写。 原4。 原5。']);
  // The other window hears of it as well, and so does one that is opened later.
  await sync(one);await one.waitForFunction(()=>Desk.save.replaced().length);for(const page of[one,two])await page.close();const again=await open();assert.deepEqual((await kept(again))[0].slice(3),['原3，乙写。',['原3，甲写。']]);
  await again.waitForFunction(()=>!document.querySelector('#studio-save-state').disabled);await again.click('#studio-save-state');await again.waitForSelector('.sv-pop article');assert.match(await again.innerText('.sv-pop article'),/当前\s*原3，甲写。[^]*原3，乙写。/);await again.click('.sv-pop [data-forget]');await again.waitForFunction(()=>!Desk.save.replaced().length);
  assert.equal((await again.evaluate(()=>Desk.api('draft?'+new URLSearchParams({projectId:STUDIO_CURRENT_PROJECT(),window:'nobody'})))).versions.length,0);
 },
 // The other words came in before this window was closed without saving. Neither the draft nor its words may be lost.
 async 'the same line changed in both windows, one of them closed before it saved'(one,two,server,open){
  await two.evaluate(()=>retext('原3','原3，乙写。'));await one.evaluate(()=>retext('原3','原3，甲写。'));await save(one);await sync(two);await two.evaluate(()=>write('原3','乙写。'));await two.evaluate(()=>Desk.save.flush());await two.close();
  const again=await open();await again.waitForFunction(()=>Desk.save.dirty(),null,{timeout:20000*PACE});await again.evaluate(()=>Desk.save.run({quiet:true}));await save(again);assert.deepEqual(story(server),[901001,'原1。 原2。 原3，乙写。 乙写。 原4。 原5。']);assert.deepEqual(await again.evaluate(()=>Desk.save.replaced().map(x=>x.others.map(o=>o.value))),[['原3，甲写。']]);
 },
 // Words this window took back, or that turned out the same, replace nothing.
 async 'nothing is reported that was not replaced'(one,two,server){
  await one.evaluate(()=>retext('原3','原3，甲写。'));await save(one);await two.evaluate(async()=>{await retext('原3','原3，乙写。');await retext('原4','原4，乙写。');});await sync(two);await two.evaluate(()=>retext('原3','原3，甲写。'));await save(two);assert.deepEqual(await two.evaluate(()=>Desk.save.replaced()),[]);
  await two.evaluate(()=>retext('原3','原3，又改。'));await save(two);assert.deepEqual(await two.evaluate(()=>Desk.save.replaced()),[],'the window knew these words');assert.deepEqual(story(server),[901001,'原1。 原2。 原3，又改。 原4，乙写。 原5。']);
 },
 // A dialogue outside the events is joined as a whole as well: written in between, moved and removed at the same time.
 async 'a dialogue outside the events'(one,two,server){
  const zh=server.folder,fs=require('node:fs'),path=require('node:path'),talks=server.read('TalkCfg');for(const n of[1,2,3,4,5])talks[800000+n]=line(800000+n,'外'+n+'。',n<5?[800001+n]:[]);fs.writeFileSync(path.join(zh,'TalkCfg.json'),JSON.stringify(talks));
  const enter=page=>page.evaluate(async()=>{await Desk.save.sync();if(!await STUDIO_ENTER_DIALOGUE(800001,{name:'送礼'}))throw Error('the dialogue did not open');await ready();}),out=()=>{const t=server.read('TalkCfg'),s=JSON.parse(fs.readFileSync(path.join(zh,'../../StudentAgeStudio/editor-state.json'),'utf8')),groups=Object.values(s.externalDialogueFolders),said=[];let id=800001;while(id&&!said.includes(id)){said.push(id);id=t[id].nextTalk?.[0];}return {text:said.map(id=>t[id].content).join(' '),groups:groups.map(g=>g.talkIds.length)};};
  await enter(one);await one.evaluate(()=>write('外5','完。'));await save(one);await enter(two);
  await one.evaluate(()=>write('外2','甲一。'));await one.evaluate(()=>write('甲一','甲二。'));await two.evaluate(()=>write('外2','乙一。'));await two.evaluate(async()=>{at('外4');await ready();window.dispatchEvent(new KeyboardEvent('keydown'));document.querySelector('#talk-list .talk-card.selected').focus();});await two.keyboard.press('Delete');await two.evaluate(()=>retext('外3','外3，乙改过。'));
  await save(one);await save(two);assert.deepEqual(out(),{text:'外1。 外2。 乙一。 甲一。 甲二。 外3，乙改过。 外5。 完。',groups:[8]});await save(one);await sync(one);assert.equal(await one.evaluate(()=>STUDIO_DOC.visibleIds().length),8);
 },
 // A name of an item, a remark and a chapter of an outline.
 async 'the same words changed in both windows on other pages'(one,two,server){
  const page=(w,fn,arg=null)=>w.evaluate(`(async()=>{const s=window.st||=await Desk.Store.open(STUDIO_PROJECTS().find(p=>p.id===STUDIO_CURRENT_PROJECT()),['ItemCfg','StoryOutlineCfg','EventNoteCfg']);await (${fn})(s,${JSON.stringify(arg)});})()`);
  const outline=(plot,title)=>({id:1,title:'主线',state:'草稿',rules:['一','二'],events:[{key:'c1',title,plot},{key:'c2',title:'第二章',plot:'旧'}]});await page(one,(s,row)=>{s.add('ItemCfg',{id:7001,name:'伞',desc:'旧'});s.add('StoryOutlineCfg',row);},outline('旧','第一章'));await save(one);await sync(two);await page(two,s=>s.load(['ItemCfg','StoryOutlineCfg','EventNoteCfg']));
  const write=(w,who)=>page(w,(s,who)=>{s.set('ItemCfg',7001,'desc',who+'写的说明');s.set('ItemCfg',7001,who==='甲'?'prize':'type',5);const o=structuredClone(s.get('StoryOutlineCfg',1));o.events[0].plot=who+'写的剧情';o.events[who==='甲'?0:1].title=who+'改的标题';o.rules[who==='甲'?0:1]=who+'改的设定';s.edit('改',()=>{s.now={...s.now,StoryOutlineCfg:{...s.now.StoryOutlineCfg,1:o}};});s.add('EventNoteCfg',{id:901001,note:who+'的备注'},901001);},who);
  await write(one,'甲');await write(two,'乙');await save(one);await save(two);const item=server.read('ItemCfg')['7001'];assert.deepEqual([item.desc,item.prize,item.type],['乙写的说明',5,5]);
  const side=JSON.parse(require('node:fs').readFileSync(require('node:path').join(server.folder,'../../StudentAgeStudio/outlines.json'),'utf8'))[1];assert.deepEqual([side.rules,side.events.map(e=>[e.title,e.plot])],[['甲改的设定','乙改的设定'],[['甲改的标题','乙写的剧情'],['乙改的标题','旧']]]);
  const found=await two.evaluate(()=>Desk.save.replaced().map(x=>[x.table,x.field,x.others.map(o=>o.value).join()]).sort());assert.deepEqual(found.map(x=>[x[0],x[2]]),[['EventNoteCfg','甲的备注'],['ItemCfg','甲写的说明'],['StoryOutlineCfg','甲写的剧情']]);assert.equal(found[2][1],'剧情');
  assert.equal(await two.evaluate(async()=>{const x=Desk.save.replaced().find(x=>x.table==='StoryOutlineCfg');return Desk.save.adopt(x,x.others[0].value);}),true);await save(two);assert.equal(JSON.parse(require('node:fs').readFileSync(require('node:path').join(server.folder,'../../StudentAgeStudio/outlines.json'),'utf8'))[1].events[0].plot,'甲写的剧情');
 },
 async 'a window closed with a new event number and opened again'(one,two,server,open){
  await two.evaluate(()=>STUDIO_DOC.renameEvent(901001,901555));await two.evaluate(()=>write('原1','乙写。'));await two.evaluate(()=>Desk.save.flush());await two.close();
  await one.evaluate(()=>write('原3','甲写。'));await save(one);const again=await open();await again.waitForFunction(()=>Desk.save.dirty(),null,{timeout:20000*PACE});await again.evaluate(()=>Desk.save.run({quiet:true}));await save(again);assert.deepEqual(story(server),[901555,'原1。 乙写。 原2。 原3。 甲写。 原4。 原5。']);
 },
};
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})}),wanted=process.argv[2];let failed=0;try{
 const left=Object.entries(cases).filter(([name])=>!wanted||name.includes(wanted)),one=async([name,run])=>{const server=await launch(tables()),errors=[],open=()=>window_(browser,server.url,errors);try{const [one,two]=await Promise.all([open(),open()]);await run(one,two,server,open);assert.deepEqual(errors,[]);console.log('ok '+name);}catch(error){failed++;console.error('✗ '+name+'\n'+(error.stack||error)+'\n'+String(server.log||'').slice(-300));}finally{await server.stop();}};
 // Each case has two windows of its own: a build machine cannot draw them all at once.
 await Promise.all(Array.from({length:process.env.CI?3:left.length},async()=>{for(let next;(next=left.shift());)await one(next);}));
}finally{await browser.close();}
if(failed)process.exitCode=1;else console.log('TWO_WINDOWS_EDITS_OK');})().catch(error=>{console.error(error);process.exitCode=1;});
