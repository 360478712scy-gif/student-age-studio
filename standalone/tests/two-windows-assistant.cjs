'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// An AI program works on the event the author has open. It writes through studio_mcp.py, a process of its own that the
// editor knows nothing about, while the window holds changes that are not saved yet. Nobody's words may get lost.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),{spawn,execFileSync}=require('node:child_process'),{launch,entered}=require('./editor-server.cjs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright'),PYTHON=process.env.STUDIO_PYTHON||(process.platform==='win32'?'python':'python3'),root=path.join(__dirname,'..'),wait=ms=>new Promise(r=>setTimeout(r,ms));
const line=(id,content,next=[],option=[])=>({id,content,nextTalk:next,roleIds:[],option}),LINES=Number(process.env.ASSISTANT_LINES||12);
const tables=()=>({EvtCfg:{901001:{id:901001,title:'傍晚',type:1,talkId:[901001001],condition:[]}},TalkCfg:Object.fromEntries([1,2,3,4,5].map(n=>[901001000+n,line(901001000+n,'原'+n+'。',n<5?[901001001+n]:[])])),OptionCfg:{},PersonCfg:{}});
// A game of nothing but a schema: enough for the tools to know what an event is.
const GAME=`import json,sys
from pathlib import Path
import original_dialogue
from storage_paths import game_cache
here,game=Path(original_dialogue.__file__).parent,Path(sys.argv[1]);game.mkdir(parents=True,exist_ok=True);cache=game_cache(game);cache.mkdir(parents=True,exist_ok=True)
tables={'AudioCfg':{'10':{'id':10,'name':'心动','url':'bgm/xindong','type':1}},'EvtCfg':{},'PersonCfg':{'0':{'id':0,'name':'白雨'}}}
(cache/'game-catalog.json').write_text(json.dumps({'schemas':json.loads((here/'catalog-schema.json').read_text(encoding='utf-8'))['schemas'],'tables':tables,'baseTalkIds':[]},ensure_ascii=False),encoding='utf-8')
original_dialogue.write(game,{},{})`;
async function assistant(temp){
 const env={...process.env,PYTHONPATH:root,PYTHONDONTWRITEBYTECODE:'1',STUDIO_USER_DATA_ROOT:path.join(temp,'User'),STUDIO_CACHE_ROOT:path.join(temp,'Cache'),STUDIO_BACKUP_ROOT:path.join(temp,'Backups')};execFileSync(PYTHON,['-B','-c',GAME,path.join(temp,'Game')],{env});
 const child=spawn(PYTHON,['-B',path.join(root,'studio_mcp.py'),'--mods',path.join(temp,'Mods'),'--game',path.join(temp,'Game'),'--workshop',path.join(temp,'Workshop')],{env,stdio:['pipe','pipe','pipe']}),waiting=new Map();let text='',log='',n=0;child.stderr.on('data',d=>log+=d);
 child.stdout.on('data',d=>{text+=d;for(let i;(i=text.indexOf('\n'))>=0;text=text.slice(i+1)){const answer=JSON.parse(text.slice(0,i)||'{}');waiting.get(answer.id)?.(answer);waiting.delete(answer.id);}});
 const ask=(method,params)=>new Promise((ok,no)=>{const id=++n,late=setTimeout(()=>no(Error(method+' got no answer: '+log.slice(-600))),30000);waiting.set(id,answer=>{clearTimeout(late);ok(answer);});child.stdin.write(JSON.stringify({jsonrpc:'2.0',id,method,params})+'\n');});
 await ask('initialize',{protocolVersion:'2025-06-18',capabilities:{}});const list=(await ask('tools/call',{name:'list_mods',arguments:{}})).result.structuredContent,mod=(list.mods||list.items||list)[0].id;
 /* One call, once: {wrong, …answer}. */
 const once=async(name,given,read)=>{const r=(await ask('tools/call',{name,arguments:{mod,...given}})).result,found={wrong:r.isError,...(r.structuredContent||{error:r.content[0].text})};
  return found.code==='read_first'&&!read?once(name,given,true):found;}; // what has to be known comes with the first call that would write, which is then made again
 /* As an assistant would: when somebody has saved in the same moment it tries again. */
 const call=async(name,given)=>{for(let k=0;;k++){const r=await once(name,given);if(!r.wrong)return r;if(r.code!=='conflict'||k>40)throw Error(name+': '+r.error);await wait(20+Math.random()*60);}};
 return {once,call,stop:()=>new Promise(r=>{child.once('exit',r);child.kill();})};
}
async function window_(browser,url,errors){
 const page=await browser.newPage({viewport:{width:1440,height:900}});page.on('pageerror',error=>errors.push(error.stack||error.message));await page.goto(url);await entered(page);
 await page.evaluate(async()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());await STUDIO_NAV.openPage('story');await STUDIO_ENTER_EVENT(901001);await STUDIO_SHOW_STAGE();
  window.at=text=>{const S=STUDIO_DOC.S,id=Object.keys(S.doc.talks).find(id=>STUDIO_DOC.Remote.summary(S.doc.talks[id]).startsWith(text));STUDIO_DOC.selectTalk(Number(id));return Number(id);};
  // A line that is still being read cannot be changed. No step may be left out without a word.
  window.ready=async()=>{while(STUDIO_DOC.S.segmentLoading)await new Promise(r=>setTimeout(r,20));};window.write=async(after,text)=>{const n=()=>Object.keys(STUDIO_DOC.S.doc.talks).length,was=n();at(after);await ready();STUDIO_DOC.addTalk(false,{line:{text,role:null}});if(n()!==was+1)throw Error('not written: '+text);};window.retext=async(from,to)=>{const id=at(from),S=STUDIO_DOC.S;await STUDIO_DOC.Remote.ensure(S.doc.talks,[id]);await ready();if(!STUDIO_DOC.mutate('修改正文',()=>{S.doc.talks[id].content=to;}))throw Error('not changed: '+to);};});return page;
}
const save=async page=>{assert.equal(await page.evaluate(()=>Desk.save.run({quiet:true})),true);assert.deepEqual(await page.evaluate(()=>[Desk.save.dirty(),Desk.save.failed.map(f=>f.message)]),[false,[]]);},lost=page=>page.evaluate(()=>Desk.save.replaced().map(x=>[x.table,x.kept,...x.others.map(o=>o.value)]));
/* The main line from the first line on. Lines in options are followed too; nothing may be left that nobody reaches. */
const story=server=>{const talks=server.read('TalkCfg'),options=server.read('OptionCfg'),out=[],seen=new Set();let id=server.read('EvtCfg')[901001].talkId[0];while(id&&!seen.has(id)){seen.add(id);const t=talks[id];out.push(t.content);const ways=(t.option||[]).filter(o=>options[o]);id=ways.length?null:t.nextTalk?.[0];
  if(ways.length){const met=ways.map(o=>{const path=[];let x=options[o].talkId?.[0];while(x&&!path.includes(x)){path.push(x);x=talks[x].nextTalk?.[0];}return path;});id=met[0].find(x=>met.every(p=>p.includes(x)))||null;for(const p of met)for(const x of p.slice(0,id?p.indexOf(id):undefined))seen.add(x);}}
 assert.deepEqual(Object.values(talks).filter(t=>!seen.has(t.id)).map(t=>t.content),[],'lines nothing leads to, the event begins at '+server.read('EvtCfg')[901001].talkId);return out.join(' ');};
const cases={
 async 'both write behind the same line'(page,ai,server){
  await page.evaluate(()=>write('原3','窗一。'));await page.evaluate(()=>write('窗一','窗二。'));await ai.call('add_lines',{event:901001,after:901001003,lines:[{text:'助一。'},{text:'助二。'}]});assert.equal(story(server),'原1。 原2。 原3。 助一。 助二。 原4。 原5。');
  await save(page);assert.equal(story(server),'原1。 原2。 原3。 窗一。 窗二。 助一。 助二。 原4。 原5。');assert.deepEqual(await lost(page),[]);
 },
 async 'the assistant goes on at the end while the window does the same, under one piece of music'(page,ai,server){
  await ai.call('set_music',{line_ids:[901001004,901001005],music:'心动'});await page.evaluate(()=>Desk.save.sync());await page.evaluate(()=>write('原5','窗一。'));await ai.call('add_lines',{event:901001,after:901001005,lines:[{text:'助一。'}]});
  await save(page);assert.equal(story(server),'原1。 原2。 原3。 原4。 原5。 窗一。 助一。');const cues=JSON.parse(fs.readFileSync(path.join(server.folder,'../../StudentAgeStudio/audio-cues.json'),'utf8')),talks=server.read('TalkCfg');assert.deepEqual(cues.bgm.map(g=>g.talkIds.map(id=>talks[id].content).slice(0,3)),[['原4。','原5。','窗一。']]);
 },
 async 'both change the words of one line'(page,ai,server){
  await page.evaluate(()=>retext('原3','原3，窗改。'));const r=await ai.call('edit_line',{talk_id:901001003,expect:'原3',text:'原3，助改。'});assert.equal(r.saved,true);assert.equal(server.read('TalkCfg')[901001003].content,'原3，助改。');
  await save(page);assert.equal(server.read('TalkCfg')[901001003].content,'原3，窗改。');assert.deepEqual(await lost(page),[['TalkCfg','原3，窗改。','原3，助改。']]);
  // The author's words are on the disk now: an assistant that still means the old ones is told so.
  const late=await ai.once('edit_line',{talk_id:901001003,expect:'原3，助改',text:'原3，助又改。'});assert.equal(late.wrong,true);assert.match(late.error,/原3，窗改/);assert.equal(server.read('TalkCfg')[901001003].content,'原3，窗改。');
 },
 async 'the assistant works on the movements while the window changes the words'(page,ai,server){
  await page.evaluate(()=>retext('原3','原3，窗改。'));await ai.call('edit_line',{talk_id:901001003,speaker:'白雨',displayName:'他'});await save(page);const t=server.read('TalkCfg')[901001003];assert.deepEqual([t.content,t.roleIds,t.roleName],['原3，窗改。',[0],'他']);assert.deepEqual(await lost(page),[]);
 },
 async 'both add an option with the same words to one line'(page,ai,server){
  await page.evaluate(async()=>{at('原2');await ready();STUDIO_DOC.addOption('好的');});await ai.call('set_options',{talk_id:901001002,options:[{text:'好的',lines:[{text:'助答。'}]},{text:'算了'}]});await save(page);
  const talks=server.read('TalkCfg'),options=server.read('OptionCfg'),at=Object.values(talks).find(t=>t.content==='原2。');assert.deepEqual(at.option.map(o=>options[o].content).sort(),['好的','好的','算了'].sort());assert.equal(new Set(at.option).size,3);assert.equal(story(server),'原1。 原2。 原3。 原4。 原5。');
 },
 async 'the assistant removes a line the window has changed'(page,ai,server){
  await page.evaluate(()=>retext('原3','原3，窗改。'));await ai.call('delete_lines',{talk_ids:[901001003,901001004]});assert.equal(story(server),'原1。 原2。 原5。');await save(page);assert.equal(story(server),'原1。 原2。 原3，窗改。 原5。');
 },
 async 'the window has moved lines and given numbers of its own'(page,ai,server){
  await page.evaluate(async()=>{await write('原1','窗一。');at('原5');await ready();});await page.click('[data-action=move-up]');await ai.call('add_lines',{event:901001,after:901001002,lines:[{text:'助一。'}]});await ai.call('edit_line',{talk_id:901001005,text:'原5，助改。'});await save(page);
  const text=story(server);for(const t of['原1。','窗一。','原2。','助一。','原3。','原4。','原5，助改。'])assert.equal(text.split(t).length,2,t+' in '+text);assert(text.startsWith('原1。 窗一。 原2。 助一。 原3。'),text);
 },
 async 'both change one chapter of an outline'(page,ai,server){
  await ai.call('save_outline',{title:'主线',events:[{key:'c1',title:'第一章',plot:'旧。',when:'社交时'}]});await page.evaluate(async()=>{const s=window.st=await Desk.Store.open(STUDIO_PROJECTS().find(p=>p.id===STUDIO_CURRENT_PROJECT()),['StoryOutlineCfg']),id=Object.keys(s.now.StoryOutlineCfg)[0],o=structuredClone(s.now.StoryOutlineCfg[id]);o.events[0].plot='窗写。';s.edit('改',()=>{s.now={...s.now,StoryOutlineCfg:{[id]:o}};});});
  await ai.call('save_outline',{outline:'主线',events:[{key:'c1',plot:'助写。',staging:'黄昏'}]});await save(page);const o=Object.values(JSON.parse(fs.readFileSync(path.join(server.folder,'../../StudentAgeStudio/outlines.json'),'utf8')))[0];
  const now=o.next?.events?.[0]||o.events[0];assert.equal(o.events[0].plot,'窗写。');assert.equal(now.staging,'黄昏');if(!o.next)assert.deepEqual(await lost(page),[['StoryOutlineCfg','窗写。','助写。']]);
 },
 // Without a pause: the window writes and saves, the assistant adds lines wherever it finds one, and both read what the other has written.
 async 'both write without a pause'(page,ai,server){
  const texts=[],refused=[];let stop=false;const other=(async()=>{for(let n=1;!stop;n++){const have=Object.values(server.read('TalkCfg')),at=have[Math.floor(Math.random()*have.length)],text='助'+n+'。';const r=await ai.once('add_lines',{event:901001,after:at.id,lines:[{text}]});if(!r.wrong)texts.push(text);else{refused.push(r.error);assert(r.code==='conflict'||/找不到对话|不属于/.test(r.error),JSON.stringify(r));}await wait(500+Math.random()*500);}})();
  for(let n=1;n<=LINES;n++){const text='窗'+n+'。';await page.evaluate(()=>{const l=STUDIO_DOC.visibleIds();STUDIO_DOC.selectTalk(l[Math.floor(Math.random()*l.length)]);});await page.evaluate(()=>ready());await page.locator('#write-text').pressSequentially(text,{delay:6});await page.press('#write-text','Enter');texts.push(text);await wait(30);if(n%2)await page.evaluate(()=>Desk.save.run({quiet:true}));}
  stop=true;await other;await save(page);const all=Object.values(server.read('TalkCfg')).map(t=>t.content),count=t=>all.filter(x=>x===t).length;assert.deepEqual(texts.filter(t=>count(t)!==1).map(t=>t+count(t)),[],'lost or doubled');story(server);assert(texts.some(t=>t[0]==='助'),'the assistant never got a word in: '+refused.join(' | '));
 },
};
(async()=>{const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})}),wanted=process.argv[2],list=Object.entries(cases).filter(([name])=>!wanted||name.includes(wanted));let failed=0;
 const one=async([name,run])=>{const server=await launch(tables()),errors=[];let ai=null;try{ai=await assistant(path.join(server.folder,'../../../..'));const page=await window_(browser,server.url,errors);await run(page,ai,server);assert.deepEqual(errors,[]);console.log('ok '+name);}catch(error){failed++;console.error('✗ '+name+'\n'+(error.stack||error)+'\n'+String(server.log||'').slice(-300));}finally{await ai?.stop();await server.stop();}};
 try{const queue=list.slice();await Promise.all(Array.from({length:3},async()=>{while(queue.length)await one(queue.shift());}));}finally{await browser.close();}
 if(failed)process.exitCode=1;else console.log('TWO_WINDOWS_ASSISTANT_OK '+list.length);
})().catch(error=>{console.error(error);process.exitCode=1;});
