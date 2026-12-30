'use strict';
// What an author typed is never lost: saves that fail or are never answered, answers that come late, drafts, a window
// that closes and two windows at once. The production store and save code run in windows without a screen, against a
// clock and a server made for this test. The server lays changes over its rows as save_all.py does; nothing is written.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {app}=require('./app-parts.cjs'),I=require('../indexed-talks.js');
const root=path.join(__dirname,'..'),copy=value=>JSON.parse(JSON.stringify(value)),same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const dice=seed=>n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return Math.floor(seed/256)%n;};

/* Time stands still until a test moves it on. */
class Clock{
 constructor(){this.now=1e6;this.jobs=[];this.count=0;}
 set(fn,ms=0,every=0){const job={id:++this.count,at:this.now+ms,fn,every};this.jobs.push(job);return job.id;}
 clear(id){this.jobs=this.jobs.filter(j=>j.id!==id);}
 async settle(){for(let i=0;i<3;i++){for(let k=0;k<12;k++)await null;await new Promise(setImmediate);}}
 async tick(ms=0){
  const end=this.now+ms;await this.settle();
  for(;;){
   const job=this.jobs.filter(j=>j.at<=end).sort((a,b)=>a.at-b.at||a.id-b.id)[0];if(!job)break;
   this.now=Math.max(this.now,job.at);if(job.every)job.at+=job.every;else this.clear(job.id);job.fn();await this.settle();
  }
  this.now=end;await this.settle();
 }
}

const merged=(base,mine,there)=>{if(!base||!there)return copy(mine);const out=copy(there);for(const k of new Set([...Object.keys(base),...Object.keys(mine)]))if(!same(base[k],mine[k])){if(k in mine)out[k]=copy(mine[k]);else delete out[k];}return out;};
const laid=(rows,{set={},remove=[],base={}})=>{const out={...rows};for(const [k,row]of Object.entries(set))out[k]=merged(base[k],row,rows[k]);for(const k of remove)delete out[k];return out;};
/* hold: these requests reach the server at once, only their answer waits for release(). lost: done, but nobody hears of it.
   broken: 'gone' no connection, 'garbled' an answer nobody can read, true an error. locked: tables that cannot be written. */
class Server{
 constructor(tables){this.disk=copy(tables);this.count=this.told=1;this.drafts=new Map();this.open=new Set();this.asked=[];this.waiting=[];this.versions=[];this.locked=new Set();this.hold=this.lost=this.broken=()=>false;}
 get revision(){return 'r'+this.count;}
 get saves(){return this.asked.filter(c=>c.name==='save-all');}
 get kept(){return [...this.drafts.values()];}
 write(table,rows){this.disk[table]=copy(rows);this.count++;if(table==='TalkCfg')this.told=this.count;}   // told: when the story last changed
 answer(name,q,data){
  if(name==='project-revision')return {revision:this.revision,unchangedStory:Number((q.get('revision')||'r0').slice(1))>=this.told};
  if(name==='manifest')return {revision:this.revision,manifest:copy(this.disk['@manifest'][0])};
  if(name==='bench'){
   const list=key=>(q.get(key)||'').split(',').filter(Boolean),rows=t=>copy(this.disk[t]||{});
   return {revision:this.revision,stamp:'s',tables:Object.fromEntries(list('tables').map(t=>[t,{local:rows(t),original:{},label:t,fields:[],warnings:[]}])),refs:Object.fromEntries(list('refs').map(t=>[t,rows(t)]))};
  }
  if(name==='draft')return data?.versions?{ok:true,versions:copy(this.versions=this.versions.filter(v=>data.versions.drop!=='all'&&!(data.versions.drop||[]).includes(v.id)))}:data?this.draft(data):this.found(q.get('window'));
  assert.equal(name,'save-all');return this.save(data);
 }
 // A window gets its own draft and those of windows that are gone.
 found(own){this.open.add(own);return {drafts:[...this.drafts].filter(([id])=>id===own||!this.open.has(id)).map(([window,data])=>({window,data:copy(data)})),versions:copy(this.versions)};}
 draft({window,closed,data,absorbed=[]}){
  if(closed)this.open.delete(window);else this.open.add(window);if(closed&&data===undefined)return {ok:true};
  if(data)this.drafts.set(window,copy(data));else this.drafts.delete(window);for(const id of absorbed)if(id!==window)this.drafts.delete(id);return {ok:true};
 }
 save({story,tables={},open,replaced=[]}){
  const out={failed:[],notes:[],tables:{}},aligned=open?.revision===this.revision;let wrote=false;
  if(story&&story.revision!==this.revision&&!story.force)return {ok:false,failed:[],notes:[],revision:this.revision,story:{rebase:true}};
  if(story&&this.locked.has('TalkCfg'))out.failed.push({table:'TalkCfg',story:true,message:'被占用'});
  else if(story){out.story=story.revision===this.revision?{}:{rebased:true};this.disk.TalkCfg=laid(this.disk.TalkCfg,story.rows.talks);wrote=true;}
  // A new row whose number something else has used meanwhile gets a free one, as in save_all.py.
  for(const [t,change]of Object.entries(tables))for(const [k,row]of Object.entries(change.set||{})){const there=this.disk[t]?.[k];if(!there||change.base?.[k]||same(there,row))continue;let free=Number(k);while(free in this.disk[t]||free in change.set)free++;delete change.set[k];change.set[free]={...row,id:free};((out.moved??={})[t]??={})[k]=free;}
  for(const [t,change]of Object.entries(tables))if(this.locked.has(t))out.failed.push({table:t,message:'被占用'});else{this.disk[t]=laid(this.disk[t]||{},change);out.tables[t]=copy(this.disk[t]);wrote=true;}
  for(const {table,id,path,other,kept}of replaced)if(out.tables[table]){const v={id:'v'+(this.versions.length+1),table,key:id,path,kept,others:[{value:other}],label:table,name:'',field:''};this.versions.push(v);(out.replaced??=[]).push(copy(v));}
  if(wrote)this.count++;if(out.story){out.story.revision=this.revision;this.told=this.count;}
  return {...out,ok:!out.failed.length,revision:this.revision,...(open&&(aligned||out.story&&!out.story.rebased)?{storyRevision:this.revision}:{})};
 }
 async fetch(url,options={}){
  const at=new URL(url,'http://127.0.0.1'),call={name:at.pathname.replace('/api/',''),data:options.body&&JSON.parse(options.body),query:at.searchParams,keepalive:!!options.keepalive},before=this.revision,how=this.broken(call);
  this.asked.push(call);if(how==='gone')throw TypeError('Failed to fetch');let status=200,value;
  try{if(how)throw Error('读写失败');value=this.answer(call.name,call.query,call.data);}catch(error){status=500;value={error:error.message};}
  const step=call.data&&before!==this.revision?[before,this.revision]:null;if(this.hold(call))await new Promise(go=>this.waiting.push(Object.assign(call,{go})));
  if(call.lost||this.lost(call))throw TypeError('Failed to fetch');return {ok:status===200,status,step,json:async()=>how==='garbled'?JSON.parse('<html>'):copy(value)};
 }
 release(){this.hold=()=>false;for(const call of this.waiting.splice(0))call.go();}
}

/* The dialogue side as the save code sees it: lines, what was read last, and the steps of one save. */
class Story{
 constructor(server,open=true){
  Object.assign(this,{server,steps:[],sending:false,base:null,now:null,revision:null});if(open)this.read();for(const name of ['dirty','begin','patch','apply','rebase','window','advance','wrote'])this[name]=this[name].bind(this);
  Object.assign(this,{flush(){},adopt(){},hand:()=>null,changes:()=>null,list:()=>[]});
 }
 read(){this.base=copy(this.server.disk.TalkCfg);this.now=copy(this.base);this.revision=this.server.revision;}
 changed(){
  if(!this.base)return null;const set={},base={},remove=Object.keys(this.base).filter(k=>!(k in this.now));
  for(const [k,row]of Object.entries(this.now))if(!same(row,this.base[k])){set[k]=copy(row);if(this.base[k])base[k]=copy(this.base[k]);}return remove.length||Object.keys(set).length?{rows:{talks:{set,remove,base}}}:null;
 }
 dirty(){return this.sending||!!this.changed();}
 async patch(){return this.changed();}
 window(){return this.base&&{revision:this.revision,generation:''};}
 advance(revision){this.revision=revision;}
 wrote(before,after){if(this.revision===before)this.revision=after;}
 async begin(){
  const change=this.changed(),sent=copy(this.now);if(!change)return null;if(this.trouble)throw Error('正文读取失败');this.sending=true;
  const talks=change.rows.talks,fresh=Object.keys(talks.set).some(id=>!talks.base?.[id]);  // only a save that makes new lines carries a name of its own
  return {plain:!Object.keys(change.rows.talks.set).some(k=>!change.rows.talks.base[k])&&!change.rows.talks.remove.length,patch:{...change,...(fresh?{id:'save'}:{}),revision:this.revision},done:(data,revision)=>{this.steps.push('done');this.sending=false;this.base=sent;this.revision=revision??data.revision;},back:async again=>{this.steps.push(again?'again':'back');this.sending=false;}};
 }
 async apply(change){await this.slow;this.now=laid(this.now,change.rows.talks);}
 async rebase(){const change=this.changed();this.read();this.now=laid(this.now,change?.rows.talks||{});}
}

// A name of the browser that is not handed in is a stand-in that accepts everything, so the page may use more of it later.
const any=()=>new Proxy(function(){},{get:(_,k)=>k===Symbol.toPrimitive?()=>'':k===Symbol.iterator?function*(){}:k==='then'?undefined:any(),apply:any,construct:()=>any(),set:()=>true});
const besides=own=>new Proxy(own,{has:(own,k)=>k in own||!(k in globalThis),get:(own,k)=>k in own||typeof k==='symbol'?own[k]:any()});
const load=(file,names)=>vm.compileFunction('with(names){'+fs.readFileSync(path.join(root,file),'utf8')+'\n}',['names'],{filename:path.join(root,file)})(besides(names));
class Happening{constructor(type,init){Object.assign(this,{type},init);}}
/* A window of the editor. `session` is what the browser keeps for a window that is opened again. */
async function open(server,clock,{story=null,auto=false,readOnly=false,starting=false,session=new Map(),tables=['ItemCfg','ShopCfg']}={}){
 const ears=new Map(),told=[],project={id:'local:a',name:'模组',readOnly};let alive=true;
 const on=(type,fn)=>ears.set(type,[...(ears.get(type)||[]),fn]),emit=event=>{for(const fn of ears.get(event.type)||[])fn(event);},live=fn=>()=>{if(alive)fn();};
 const document=besides({hidden:false,visibilityState:'visible',activeElement:null,dialog:null,querySelector:()=>document.dialog,querySelectorAll:()=>[],addEventListener:on});
 const window={STUDIO_TOKEN:'t',addEventListener:on,STUDIO_BOOTSTRAPPING:starting,STUDIO_CURRENT_PROJECT:()=>project.id,STUDIO_PROJECTS:()=>[project],STUDIO_NAV:{changed(){},autoSave:auto},STUDIO_IDS:{refresh:async()=>{}},STUDIO_TOAST(){},STUDIO_REPORT_ERROR:error=>told.push(error.message),
  STUDIO_STORY:story,STUDIO_DOC:story&&{S:{project,doc:story.base?{}:null,undo:[],redo:[]}}};
 // app.js reports every write of its own to the save code before the answer is used, so does this.
 const fetch=async(url,options)=>{const result=await server.fetch(url,options);if(!alive)await new Promise(()=>{});if(result.step)window.Desk.save.wrote(project.id,...result.step);return result;};
 const names={window,document,fetch,addEventListener:on,removeEventListener(){},dispatchEvent:emit,Event:Happening,CustomEvent:Happening,Date:{now:()=>clock.now},console:{error(){},warn(){}},
  setTimeout:(fn,ms)=>clock.set(live(fn),ms),setInterval:(fn,ms)=>clock.set(live(fn),ms,ms),clearTimeout:id=>clock.clear(id),sessionStorage:{getItem:k=>session.get(k)??null,setItem:(k,v)=>session.set(k,v)}};
 load('desk-words.js',names);for(const file of ['desk-core.js','desk-store.js','desk-save.js']){load(file,names);Object.assign(window.Desk,{ask:async()=>true,strip:v=>String(v??''),nameOf:r=>r?.name||'',tableLabel:t=>t});}
 const D=window.Desk,w={window,document,told,D,save:D.save,s:null,emit:type=>emit(new Happening(type)),
  async load(...names){w.s=await D.Store.open(project,names);},item:id=>w.s.get('ItemCfg',id),type(id,field,value){w.s.set('ItemCfg',id,field,value);},
  async run(){const done=D.save.run();await clock.tick(0);return done;},
  hide(){document.hidden=true;document.visibilityState='hidden';w.emit('visibilitychange');},
  async close(){w.hide();await clock.settle();w.emit('pagehide');await clock.settle();alive=false;}};
 w.emit('studio-project-ready');await clock.tick(0);if(tables.length)await w.load(...tables);await clock.tick(0);window.STUDIO_BOOTSTRAPPING=false;return w;
}
const ITEM={id:5001,name:'草莓',desc:'很甜',prize:3,future:{keep:[1,2]}},NEW={id:5003,name:'新物品'};
const DISK={ItemCfg:{5001:ITEM,5002:{...ITEM,id:5002,name:'樱桃'}},ShopCfg:{1:{id:1,item:[5001,1]}},TalkCfg:{1:{id:1,content:'第一句',next:2},2:{id:2,content:'第二句'}},'@manifest':{0:{title:'旧标题',future:1}}};
const checks=[],check=(promise,fn)=>checks.push([promise,()=>fn(new Server(DISK),new Clock())]);

/* ── Saving ── */
check('one save writes every page at once and goes on with what the disk now holds',async(server,clock)=>{
 const w=await open(server,clock);await w.save.manifest('local:a');w.type(5001,'name','奶油草莓');w.s.remove('ItemCfg',5002);w.s.add('ItemCfg',NEW);w.s.set('ShopCfg',1,'price',5);w.s.set('@manifest',0,'title','新标题');
 server.write('ShopCfg',{1:{id:1,item:[5001,1],theirs:7},2:{id:2}});assert.equal(await w.run(),true);assert.equal(server.saves.length,1);
 assert.deepEqual(server.saves[0].data.tables.ItemCfg,{set:{5001:{...ITEM,name:'奶油草莓'},5003:NEW},remove:['5002'],base:{5001:ITEM}});
 assert.deepEqual(server.disk,{...DISK,ItemCfg:{5001:{...ITEM,name:'奶油草莓'},5003:NEW},ShopCfg:{1:{id:1,item:[5001,1],price:5,theirs:7},2:{id:2}},'@manifest':{0:{title:'新标题',future:1}}});
 assert.deepEqual(w.s.now.ShopCfg,server.disk.ShopCfg);assert.equal(w.save.dirty(),false);await clock.tick(2000);assert.equal(server.drafts.size,0);
});
check('undoing something that is saved is a change like any other, and nothing changed is nothing sent',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','奶油草莓');await w.run();w.s.undo();assert.equal(w.save.dirty(),true);assert.equal(await w.run(),true);assert.deepEqual(server.disk.ItemCfg[5001],ITEM);
 w.s.redo();w.s.undo();assert.equal(w.save.dirty(),false);assert.equal(await w.run(),true);assert.equal(server.saves.length,2);
});
const only=how=>call=>call.name==='save-all'&&how;
for(const [what,broken]of Object.entries({'no connection':only('gone'),'an error':only(true),'an answer nobody can read':only('garbled'),'nothing works, not even the draft':()=>'gone'}))
 check('a save that fails keeps everything and is tried again by itself: '+what,async(server,clock)=>{
  const w=await open(server,clock);w.type(5001,'name','奶油草莓');server.broken=broken;assert.equal(await w.run(),false);await clock.tick(1500);
  assert.equal(w.item(5001).name,'奶油草莓');assert.equal(w.save.dirty(),true);assert.equal(w.save.failed.length,1);assert.equal(w.told.length,1);
  if(broken({name:'draft'}))assert(w.save.draftBad);else assert.equal(server.kept[0].tables.ItemCfg.set[5001].name,'奶油草莓');
  w.type(5001,'desc','接着写');server.broken=()=>false;await clock.tick(30000);assert.deepEqual(server.disk.ItemCfg[5001],{...ITEM,name:'奶油草莓',desc:'接着写'});
  assert.equal(w.save.dirty(),false);assert.equal(w.save.draftBad,null);assert.equal(server.drafts.size,0);assert.equal(w.told.length,1,'later tries stay quiet');
 });
check('a table that cannot be written holds nothing else back and follows later',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','奶油草莓');w.s.set('ShopCfg',1,'price',5);server.locked.add('ShopCfg');assert.equal(await w.run(),false);assert.equal(server.disk.ItemCfg[5001].name,'奶油草莓');
 assert.deepEqual(Object.keys(w.s.w.patch()),['ShopCfg']);assert.deepEqual(Object.keys(server.kept[0].tables),['ShopCfg']);
 server.locked.clear();await clock.tick(13000);assert.equal(server.disk.ShopCfg[1].price,5);assert.equal(w.save.dirty(),false);
});
check('a save that was done but never answered does no harm',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','奶油草莓');w.s.add('ItemCfg',NEW);server.lost=c=>c.name==='save-all';assert.equal(await w.run(),false);server.lost=()=>false;
 server.write('ItemCfg',{...server.disk.ItemCfg,5001:{...server.disk.ItemCfg[5001],prize:9}});w.type(5001,'name','更甜的草莓');await clock.tick(13000);
 assert.deepEqual(server.disk.ItemCfg,{...DISK.ItemCfg,5001:{...ITEM,name:'更甜的草莓',prize:9},5003:NEW});assert.equal(w.save.dirty(),false);
});
check('going back to the old text after a lost answer is a change as well',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','不要了');server.lost=c=>c.name==='save-all';await w.run();server.lost=()=>false;w.type(5001,'name','草莓');
 await clock.tick(60000);assert.equal(w.item(5001).name,'草莓');assert.equal(server.disk.ItemCfg[5001].name,'草莓');
});
check('typing goes on during a save and the answer overwrites none of it',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','甲');server.write('ItemCfg',{...server.disk.ItemCfg,5001:{...ITEM,theirs:1}});server.hold=c=>c.name==='save-all';const done=w.save.run();await clock.tick(0);assert.equal(w.save.busy,true);
 w.type(5001,'name','甲乙');w.type(5001,'prize',8);w.s.remove('ItemCfg',5002);w.s.add('ItemCfg',NEW);await clock.tick(1500);assert.equal(server.kept[0].tables.ItemCfg.set[5001].name,'甲乙','the draft does not wait for the answer');
 server.release();assert.equal(await done,true);await clock.tick(0);const now={...ITEM,name:'甲乙',prize:8,theirs:1};assert.deepEqual(w.item(5001),now);
 assert.deepEqual(w.s.w.patch().ItemCfg,{set:{5001:now,5003:NEW},remove:['5002'],base:{5001:{...ITEM,name:'甲',theirs:1}}});assert.equal(await w.run(),true);assert.deepEqual(server.disk.ItemCfg,{5001:now,5003:NEW});
});
check('saves never overlap: one asked for meanwhile follows with the newer text',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','甲');server.hold=c=>c.name==='save-all';const first=w.save.run();await clock.tick(0);w.type(5001,'name','甲乙');const second=w.save.run(),third=w.save.run();
 await clock.tick(3000);assert.equal(server.saves.length,1);server.release();await clock.tick(0);assert.deepEqual([await first,await second,await third],[true,true,true]);
 assert.equal(server.saves.length,2);assert.equal(server.disk.ItemCfg[5001].name,'甲乙');assert.equal(w.save.dirty(),false);
});
check('changes made elsewhere come in by themselves and leave unsaved work alone; undo goes back to them',async(server,clock)=>{
 const w=await open(server,clock);await clock.tick(1000);w.type(5001,'name','没保存');const there={5001:{...ITEM,name:'别处的名字',prize:9},5003:NEW},mine={...there,5001:{...ITEM,name:'没保存',prize:9}};
 server.write('ItemCfg',there);w.emit('focus');await clock.tick(1000);assert.deepEqual(w.s.now.ItemCfg,mine);
 w.s.undo();assert.deepEqual(w.item(5001),there[5001]);assert.equal(w.save.dirty(),false);w.s.redo();assert.equal(await w.run(),true);assert.deepEqual(server.disk.ItemCfg,mine);
});
check('the same words written here and elsewhere under the same number are still two rows',async(server,clock)=>{
 const w=await open(server,clock),row={id:5003,name:'一样的'};await clock.tick(1000);w.s.add('ItemCfg',row);server.write('ItemCfg',{...DISK.ItemCfg,5003:row});w.emit('focus');await clock.tick(1000);assert.deepEqual(w.s.w.patch().ItemCfg,{set:{5003:row},remove:[],base:{}},'the back end finds a free number for it');
});
check('something new here and something new elsewhere under the same number are both kept',async(server,clock)=>{
 const w=await open(server,clock),mine={id:5003,name:'这里新增'},theirs={id:5003,name:'别处新增'};await clock.tick(1000);w.s.add('ItemCfg',mine);w.type(5003,'desc','写了几句');
 server.write('ItemCfg',{...DISK.ItemCfg,5003:theirs});w.emit('focus');await clock.tick(1000);assert.equal(w.item(5003).name,'这里新增');assert.deepEqual(w.s.w.patch().ItemCfg.base,{},'still new, not a change of the other one');
 assert.equal(await w.run(),true);assert.deepEqual(server.disk.ItemCfg,{...DISK.ItemCfg,5003:theirs,5004:{id:5004,name:'这里新增',desc:'写了几句'}});assert.equal(w.save.dirty(),false);
 w.s.undo();assert.equal(w.item(5004).desc,undefined);w.s.undo();assert.equal(w.item(5004),null);assert.deepEqual(w.item(5003),theirs,'taking back the own one leaves the other alone');
});
check('a draft with something new keeps it beside what was made under the same number since',async(server,clock)=>{
 const session=new Map(),w=await open(server,clock,{session});w.s.add('ItemCfg',{id:5003,name:'草稿里的'});await clock.tick(1500);await w.close();const theirs={id:5003,name:'后来新增'};server.write('ItemCfg',{...DISK.ItemCfg,5003:theirs});
 const next=await open(server,clock,{session});assert.equal(await next.run(),true);assert.deepEqual(server.disk.ItemCfg,{...DISK.ItemCfg,5003:theirs,5004:{id:5004,name:'草稿里的'}});
});
check('numbers both sides put into one list and messages both sides went on with stay together',async(server,clock)=>{
 const line=(id,next)=>({id,content:'句'+id,next}),before={EventFolderCfg:{1:{id:1,name:'线',events:[5,6]}},PhoneMsgCfg:{1001:line(1001,[])}};for(const [t,rows]of Object.entries(before))server.write(t,rows);
 const w=await open(server,clock,{tables:Object.keys(before)});await clock.tick(1000);w.s.set('EventFolderCfg',1,'events',[6,8]);w.s.set('PhoneMsgCfg',1001,'next',[1002]);w.s.add('PhoneMsgCfg',line(1002,[]));
 server.write('EventFolderCfg',{1:{id:1,name:'线',events:[5,6,7]}});server.write('PhoneMsgCfg',{1001:line(1001,[1009]),1009:line(1009,[])});w.emit('focus');await clock.tick(1000);
 assert.deepEqual(w.s.now.EventFolderCfg[1].events.slice().sort(),[6,7,8]);assert.deepEqual([1001,1002,1009].map(id=>w.s.now.PhoneMsgCfg[id].next),[[1002],[1009],[]]);
});
check('a change made elsewhere right after opening is noticed as well',async(server,clock)=>{
 const w=await open(server,clock,{starting:true});server.write('ItemCfg',{5001:{...ITEM,name:'别处的名字'}});await clock.tick(45000);assert.equal(w.item(5001).name,'别处的名字');
});
check('a read that crossed a save does not bring the old text back',async(server,clock)=>{
 const w=await open(server,clock);await clock.tick(1000);server.write('ShopCfg',{1:{id:1,theirs:1}});server.hold=c=>c.name==='bench';w.emit('focus');await clock.tick(500);assert.equal(server.waiting.length,1);
 w.type(5001,'name','奶油草莓');assert.equal(await w.run(),true);server.release();await clock.tick(60000);assert.equal(w.item(5001).name,'奶油草莓');assert.equal(w.s.get('ShopCfg',1).theirs,1);
});
check('saving by itself waits for a pause in the typing and stays quiet',async(server,clock)=>{
 const w=await open(server,clock,{auto:true});for(const text of ['我','我们','我们走','我们走吧']){w.type(5001,'name',text);await clock.tick(1000);}
 assert.equal(server.saves.length,0);await clock.tick(3000);assert.equal(server.disk.ItemCfg[5001].name,'我们走吧');assert.equal(server.saves.length,1);assert.deepEqual(w.told,[]);
});
check('saving by itself is made up for once the dialog is closed',async(server,clock)=>{
 const w=await open(server,clock,{auto:true});w.type(5001,'name','奶油草莓');w.document.dialog={};await clock.tick(5000);w.document.dialog=null;await clock.tick(30000);assert.equal(server.disk.ItemCfg[5001].name,'奶油草莓');
});
check('a subscribed mod is never changed, saved or drafted',async(server,clock)=>{
 const w=await open(server,clock,{auto:true,readOnly:true});assert.throws(()=>w.type(5001,'name','不行'));assert.equal(await w.run(),true);await clock.tick(5000);assert.equal(server.saves.length+server.drafts.size,0);
});

/* ── Words changed in two places ── the later save counts, what it replaced goes along with it */
const OTHER={table:'ItemCfg',id:'5001',path:['desc'],other:'别处写的',kept:'这里写的'};
check('words that give way to this window are handed over with the save, once',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'desc','这里写的');w.type(5001,'name','奶油草莓');server.write('ItemCfg',{5001:{...ITEM,desc:'别处写的',prize:9}});await w.save.sync();assert.equal(w.item(5001).desc,'这里写的');assert.equal(w.item(5001).prize,9);
 assert.equal(await w.run(),true);assert.deepEqual(server.saves[0].data.replaced,[OTHER]);assert.deepEqual(w.save.replaced().map(x=>[x.kept,x.others[0].value]),[['这里写的','别处写的']]);
 w.type(5001,'desc','又改了');await w.run();assert.equal(server.saves[1].data.replaced,undefined,'this window knew these words');
 // Put back in one step that can be taken back, and offered the other way round then.
 const [x]=w.save.replaced();assert.equal(await w.save.adopt(x,'别处写的'),true);assert.equal(w.item(5001).desc,'别处写的');assert.equal(w.s.past.at(-1).label,'采用另一版');w.s.undo();assert.equal(w.item(5001).desc,'又改了');w.s.redo();await w.run();assert.equal(server.disk.ItemCfg[5001].desc,'别处写的');
});
check('a list of replaced words that was read before a save does not hide what the save has replaced',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'desc','这里写的');server.write('ItemCfg',{5001:{...ITEM,desc:'别处写的'}});server.hold=c=>c.name==='draft'&&!!c.data?.versions;await w.save.sync();assert.equal(await w.run(),true);assert.equal(w.save.replaced().length,1);server.release();await clock.tick(0);assert.equal(w.save.replaced().length,1);
});
check('a save that did not get through keeps the replaced words for the next one',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'desc','这里写的');server.write('ItemCfg',{5001:{...ITEM,desc:'别处写的'}});await w.save.sync();server.locked.add('ItemCfg');assert.equal(await w.run(),false);assert.equal(server.versions.length,0);
 server.locked.clear();await clock.tick(13000);assert.equal(server.disk.ItemCfg[5001].desc,'这里写的');assert.deepEqual(server.saves.at(-1).data.replaced,[OTHER]);
});
check('replaced words wait in the draft of a window that closes, and are listed when the mod is opened again',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'desc','这里写的');server.write('ItemCfg',{5001:{...ITEM,desc:'别处写的'}});await w.save.sync();await w.close();
 const next=await open(server,clock);assert.equal(next.item(5001).desc,'这里写的');assert.equal(await next.run(),true);assert.deepEqual(server.saves.at(-1).data.replaced,[OTHER]);await next.close();
 const later=await open(server,clock);assert.deepEqual(later.save.replaced().map(x=>x.others[0].value),['别处写的']);
});
check('nothing is replaced where this window took its words back or wrote the same',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'desc','这里写的');w.type(5002,'desc','一样的');w.type(5002,'name','新名');server.write('ItemCfg',{5001:{...ITEM,desc:'别处写的'},5002:{...ITEM,id:5002,name:'樱桃',desc:'一样的'}});await w.save.sync();
 w.s.undo();w.s.undo();w.s.undo();assert.equal(w.item(5001).desc,'别处写的');w.type(5001,'desc','重新写的');assert.equal(await w.run(),true);assert.equal(server.saves[0].data.replaced,undefined);
});
/* ── Drafts ── */
check('work is in the draft within a second, while typing on every few seconds, and at once when the window is hidden',async(server,clock)=>{
 const w=await open(server,clock),name=()=>server.kept[0].tables.ItemCfg.set[5001].name;w.type(5001,'name','一');await clock.tick(1000);assert.equal(name(),'一');let last=clock.now,seen=name(),longest=0;
 for(let i=0;i<60;i++){w.type(5001,'name','连续地写'+i);await clock.tick(300);if(name()!==seen){longest=Math.max(longest,clock.now-last);last=clock.now;seen=name();}}assert(last>1e6+15000&&longest<=6000,'the draft lagged '+longest+' ms behind');
 w.type(5001,'name','最后一个字');w.hide();await clock.settle();assert.equal(name(),'最后一个字');assert.equal(server.disk.ItemCfg[5001].name,'草莓','a draft is no save');
 w.emit('pagehide');await clock.settle();const {name:route,data,keepalive}=server.asked.at(-1);assert.deepEqual([route,data.closed,keepalive],['draft',true,true],'the server hears that the window is gone');
});
check('the last words are in the draft even when the window goes without being hidden first',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','最后一个字');w.emit('pagehide');assert.equal(server.asked.at(-1).data.data?.tables.ItemCfg.set[5001].name,'最后一个字','sent before the page is gone');
});
check('the next window goes on where a closed one stopped',async(server,clock)=>{
 const w=await open(server,clock);await w.save.manifest('local:a');w.type(5001,'name','没保存');w.s.set('@manifest',0,'title','新标题');w.s.remove('ItemCfg',5002);await w.close();
 const next=await open(server,clock,{tables:[]});assert.equal(next.save.dirty(),true);assert.equal(next.save.count(),3);await next.load('ItemCfg');assert.equal(next.item(5001).name,'没保存');assert.equal(next.item(5002),null);
 assert.equal(server.drafts.size,1,'taken over, not kept twice');assert.equal(await next.run(),true);assert.deepEqual(server.disk,{...DISK,ItemCfg:{5001:{...ITEM,name:'没保存'}},'@manifest':{0:{title:'新标题',future:1}}});
 await clock.tick(1000);assert.equal(server.drafts.size,0);
});
check('half-written text waits in the draft until somebody goes on with it',async(server,clock)=>{
 const text={at:'某处',text:'写到一半'},w=await open(server,clock);w.save.hold('line',{get:()=>text});w.save.hold('empty',{get:()=>null});await w.close();assert.deepEqual(server.kept[0].loose,{line:text});
 const next=await open(server,clock);assert.equal(next.save.dirty(),false,'it is no change of the mod');next.type(5001,'name','物品');assert.equal(await next.run(),true);assert.deepEqual(server.kept[0].loose,{line:text},'saving does not end it');
 assert.deepEqual(next.save.take('line'),text);assert.equal(next.save.take('line'),null);assert.equal(next.save.take('empty'),null);const release=next.save.hold('line',{get:()=>text});await clock.tick(1000);assert.deepEqual(server.kept[0].loose,{line:text});
 release();await clock.tick(1000);assert.equal(server.drafts.size,0);
});
check('a half-written line waits for its own event',async(server,clock)=>{
 const writer=w=>{const box={value:''},b=vm.createContext({S:{project:{id:'local:a'},event:1},window:{Desk:w.D},externalSession:null,writeRole:null,$:()=>box});vm.runInContext(app('writeAt','keepWriting'),b);return {box,show(event){b.S.event=event;b.keepWriting();}};};
 const w=await open(server,clock),one=writer(w);one.show(5);one.box.value='写到一半';await w.close();const two=writer(await open(server,clock));two.show(1);await clock.tick(1000);two.show(5);assert.equal(two.box.value,'写到一半');
});
check('a draft that cannot be read is neither lost nor written over',async(server,clock)=>{
 const session=new Map(),w=await open(server,clock,{session});w.type(5001,'name','上次的');await w.close();server.broken=c=>c.name==='draft'&&!c.data;const next=await open(server,clock,{session});
 await clock.tick(2000);next.type(5002,'name','这次的');await clock.tick(1000);assert.deepEqual(server.kept.map(d=>Object.values(d.tables.ItemCfg.set)[0].name),['上次的','这次的']);
 server.broken=()=>false;await next.close();const third=await open(server,clock);assert.deepEqual([third.item(5001).name,third.item(5002).name],['上次的','这次的']);
});
check('the part of a draft whose table cannot be read stays in the draft until it can',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','物品');w.s.set('ShopCfg',1,'price',5);await w.close();server.broken=c=>c.name==='bench'&&c.query.get('tables').includes('ShopCfg');
 const next=await open(server,clock,{tables:['ItemCfg']});assert.equal(next.item(5001).name,'物品');assert.equal(await next.run(),true);await clock.tick(1000);assert.deepEqual(Object.keys(server.kept[0].tables),['ShopCfg']);
 server.broken=()=>false;await next.close();const third=await open(server,clock);assert.equal(third.s.get('ShopCfg',1).price,5);assert.equal(await third.run(),true);assert.equal(server.disk.ShopCfg[1].price,5);assert.equal(server.drafts.size,0);
});
check('two windows keep each other\'s changes and drafts',async(server,clock)=>{
 const one=await open(server,clock),two=await open(server,clock);one.type(5001,'name','一号');two.type(5001,'prize',9);two.type(5002,'name','二号');await clock.tick(1000);assert.equal(server.drafts.size,2);
 assert.equal(await one.run(),true);assert.equal(server.drafts.size,1);assert.equal(await two.run(),true);assert.deepEqual(server.disk.ItemCfg,{5001:{...ITEM,name:'一号',prize:9},5002:{...ITEM,id:5002,name:'二号'}});
 await clock.tick(25000);for(const w of [one,two])assert.deepEqual(w.s.now.ItemCfg,server.disk.ItemCfg);
});
check('what two closed windows left behind comes together in the next one',async(server,clock)=>{
 const one=await open(server,clock),two=await open(server,clock);one.type(5001,'desc','一号写的');await clock.tick(1000);two.type(5001,'prize',10);await one.close();await two.close();assert.equal(server.drafts.size,2);
 const three=await open(server,clock);assert.deepEqual(three.item(5001),{...ITEM,desc:'一号写的',prize:10});await clock.tick(1000);assert.equal(server.drafts.size,1);
});
check('giving up all changes empties the window and the draft, also of what came from a closed window',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','不要了');w.save.hold('line',{get:()=>'写到一半'});await w.close();const next=await open(server,clock);next.type(5002,'name','也不要了');
 assert.deepEqual(next.save.list().map(x=>[x.t,x.k]),[['ItemCfg','5001'],['ItemCfg','5002']]);assert.equal(server.drafts.size,1);const gone=next.save.drop();await clock.tick();await gone;assert.equal(server.drafts.size,0);await clock.tick(5000);assert.equal(server.drafts.size,0);
 assert.deepEqual(next.s.now.ItemCfg,DISK.ItemCfg);assert.equal(next.save.dirty(),false);assert.equal(next.save.take('line'),null);assert.equal(next.s.undo(),null);assert.deepEqual(server.disk,DISK);
});

/* ── The story ── */
check('the story is saved together with the pages; changed elsewhere, it is read again first',async(server,clock)=>{
 const story=new Story(server),w=await open(server,clock,{story});story.now[1].content='我写的';w.type(5001,'name','物品');server.write('TalkCfg',{1:{id:1,content:'第一句',next:9},2:{id:2,content:'别处写的'}});
 assert.equal(await w.run(),true);assert.deepEqual(story.steps,['again','done']);assert.deepEqual(server.disk.TalkCfg,{1:{id:1,content:'我写的',next:9},2:{id:2,content:'别处写的'}});assert.deepEqual(story.now,server.disk.TalkCfg);
 assert.equal(server.disk.ItemCfg[5001].name,'物品');assert.equal(w.save.dirty(),false);
});
check('what another window writes while this one is still reading is not passed off as read',async(server,clock)=>{
 const story=new Story(server),w=await open(server,clock,{story}),read=story.rebase,line=(id,content)=>({id,content});let again=1;
 story.rebase=async()=>{await read();if(again-->0)server.write('TalkCfg',{...server.disk.TalkCfg,4:line(4,'别处第二次')});};server.write('TalkCfg',{...server.disk.TalkCfg,3:line(3,'别处第一次')});
 await w.save.sync();assert.equal(story.base[3].content,'别处第一次');assert.ok(story.revision!==server.revision||story.base[4],'the window calls itself up to date without having read the last lines');
 await clock.tick(2000);assert.equal(story.base[4].content,'别处第二次','noticed a moment later');assert.equal(story.revision,server.revision);
});
check('a page saved elsewhere moves the story on without reading it again',async(server,clock)=>{
 const story=new Story(server),w=await open(server,clock,{story});let reads=0;const read=story.rebase;story.rebase=async()=>{reads++;await read();};server.write('ItemCfg',{...server.disk.ItemCfg,5009:{id:5009,name:'别处的物品'}});
 await w.save.sync(['ItemCfg']);assert.equal(reads,0);assert.equal(story.revision,server.revision);assert.equal(w.item(5009).name,'别处的物品');
});
check('someone who keeps writing cannot keep a save away for ever',async(server,clock)=>{
 const story=new Story(server),w=await open(server,clock,{story}),save=server.save;let others=0;server.save=function(data){if(others++<9)this.write('PaperCfg',{1:{others}});return save.call(this,data);};
 story.now[1].content='我写的';assert.equal(await w.run(),true);assert.equal(server.disk.TalkCfg[1].content,'我写的');assert(others<=4);assert.equal(story.revision,server.revision);
});
check('new lines are never pushed through by force: their numbers may be taken by then',async(server,clock)=>{
 const story=new Story(server),w=await open(server,clock,{story}),save=server.save;let others=0;const forced=[];server.save=function(data){if(data.story)forced.push(!!data.story.force);if(others++<9)this.write('PaperCfg',{1:{others}});return save.call(this,data);};
 story.now[7]={id:7,content:'新的一句'};const done=w.save.run();await clock.tick(20000);assert.equal(await done,true);assert.equal(server.disk.TalkCfg[7].content,'新的一句');assert(forced.length>4&&!forced.includes(true));
});
check('story and pages do not hold each other back when one of them cannot be written',async(server,clock)=>{
 const story=new Story(server),w=await open(server,clock,{story});story.now[1].content='我写的';w.type(5001,'name','物品');story.trouble=true;assert.equal(await w.run(),false);assert.equal(server.disk.ItemCfg[5001].name,'物品');
 assert.equal(story.now[1].content,'我写的');assert.equal(w.save.dirty(),true);story.trouble=false;server.locked.add('TalkCfg');w.type(5001,'desc','说明');assert.equal(await w.run(),false);assert.equal(server.disk.ItemCfg[5001].desc,'说明');
 assert.equal(story.steps.at(-1),'back');assert.equal(server.kept[0].story.rows.talks.set[1].content,'我写的');
 server.locked.clear();await clock.tick(13000);assert.equal(server.disk.TalkCfg[1].content,'我写的');assert.equal(w.save.dirty(),false);assert.equal(server.drafts.size,0);
});
/* A window closed with an unsaved line, and the next one, whose story is not open yet. */
async function reopened(server,clock){
 const first=new Story(server),w=await open(server,clock,{story:first});first.now[1].content='上次写的';w.emit('studio-story-change');await w.close();const story=new Story(server,false),next=await open(server,clock,{story});
 next.window.STUDIO_REFRESH_CURRENT_PROJECT=async()=>{if(story.base)return;if(story.trouble)throw Error('读取失败');story.read();next.window.STUDIO_DOC.S.doc={};await next.save.land('local:a');};return {story,next};
}
const waiting=server=>server.kept[0]?.story?.rows.talks.set[1].content;
check('story changes of a closed window wait in the draft until the story is opened or saved',async(server,clock)=>{
 const {story,next}=await reopened(server,clock);assert.equal(next.save.dirty(),true);assert.equal(next.save.count(),1);next.type(5001,'name','物品');await clock.tick(2000);assert.equal(waiting(server),'上次写的');assert.equal(server.kept[0].tables.ItemCfg.set[5001].name,'物品');
 assert.equal(await next.run(),true);assert.equal(story.now[1].content,'上次写的');assert.equal(server.disk.TalkCfg[1].content,'上次写的');assert.equal(server.disk.ItemCfg[5001].name,'物品');
 assert.equal(next.save.dirty(),false);await clock.tick(1000);assert.equal(server.drafts.size,0);
});
check('recovered story changes stay in the draft until the story has them',async(server,clock)=>{
 const {story,next}=await reopened(server,clock);let go;story.slow=new Promise(r=>go=r);next.window.STUDIO_REFRESH_CURRENT_PROJECT();await clock.tick(3000);assert.equal(next.save.dirty(),true);await next.close();assert.equal(waiting(server),'上次写的');go();
});
check('a save that had to leave recovered story changes out does not call itself complete',async(server,clock)=>{
 const {story,next}=await reopened(server,clock);story.trouble=true;next.type(5001,'name','物品');assert.equal(await next.run(),false);assert.equal(server.disk.ItemCfg[5001].name,'物品');assert.equal(waiting(server),'上次写的');
});
check('another mod can be opened once the work is in the draft, and it is all there on coming back',async(server,clock)=>{
 const story=new Story(server),w=await open(server,clock,{story});story.now[1].content='没保存';server.broken=c=>c.name==='draft';await w.save.park().catch(()=>{});assert.equal(await w.save.leave(),false,'the draft could not be written');assert.equal(story.now[1].content,'没保存');
 server.broken=()=>false;w.type(5001,'name','也没保存');await w.save.park();assert.equal(await w.save.leave(),true);assert.equal(w.D.Work.of('local:a').now.ItemCfg,undefined);
 await w.save.begin('local:a');await clock.tick(0);await w.load('ItemCfg');assert.equal(w.item(5001).name,'也没保存');assert.equal(w.save.dirty(),true);
});
check('a mod is not let go while its changes are in no draft',async(server,clock)=>{
 const w=await open(server,clock);w.type(5001,'name','没保存');server.broken=c=>c.name==='draft';await w.save.park().catch(()=>{});assert.equal(await w.save.leave(),false);assert.equal(w.s.now.ItemCfg[5001].name,'没保存');
});

/* ── People, backgrounds and other rows the story and the pages both change ── with the real hand-over of app.js */
const HANDOVER=app('STORY_TABLES','plainFolders','hasMapping','signatureFromParts','currentSignature','pinnedSnapshot','sameValue','ownersDiffer','rowDelta','savedParts','savedDoc','byId','emptyPatch','savedState','storyDiff','inverse','composeMappings','storyWindow','inflight','attempts','laneMap','lanesOf','NEW_ROWS','storyPatch','draftPatch','window.STUDIO_STORY')
 +'function updateDirty(){S.dirty=currentSignature()!==S.saved||ownersDiffer();}';
check('a person changed in the story and on the page of people stays one person with both changes',async()=>{
 const PEOPLE={9001:{id:9001,name:'新同学',sex:2,future:{keep:1}},9002:{id:9002,name:'老同学',sex:1}},none=()=>{};
 for(let seed=1;seed<=25;seed++){
  const random=dice(seed),clock=new Clock(),server=new Server({PersonCfg:PEOPLE}),doc={talks:{1:{id:1,content:'甲',nextTalk:[]}},events:{},options:{},persons:copy(PEOPLE),talkOwners:{}};
  const S={project:{id:'local:a'},revision:'r1',event:1,doc,savedOwners:doc.talkOwners,order:[1],deleted:[],replacements:{},premises:{},branchFolders:{},pinned:{talks:new Set(),options:new Set(),events:new Set()},idMappings:{},localIds:{},undo:[],redo:[]};
  const box=vm.createContext({S,window:{},Desk:{},MAPS:['talks','events','options','persons'],IndexedTalks:I,Remote:I.Remote,clone:I.clone,ids:v=>v||[],render:none,$:()=>({hidden:true}),textDirtyTimer:null,beginSave:async()=>null,applyDraft:none,rebaseStory:none,advanceStory(r){S.revision=r;}});
  vm.runInContext(HANDOVER,box);S.saved=box.currentSignature();const w=await open(server,clock,{story:box.window.STUDIO_STORY,tables:['PersonCfg']}),typed={};box.Desk=w.D;w.window.STUDIO_DOC={S};const page=()=>w.D.Work.of('local:a').now.PersonCfg;
  for(let n=1;n<=24;n++){
   const id=[9001,9002,9003][random(3)],field=['name','sex','desc'][random(3)],value='值'+n,there=doc.persons[id];
   if(!there&&random(2))w.s.add('PersonCfg',{id,[field]:value});else if(random(2)){doc.persons[id]={...(there||{id}),[field]:value};box.updateDirty();}else if(there)w.s.set('PersonCfg',id,field,value);else continue;
   (typed[id]??={})[field]=value;if(!random(6))await w.run();w.save.link();assert.deepEqual(copy(doc.persons),copy(page()),'seed '+seed);
   for(const [k,fields]of Object.entries(typed))for(const [f,v]of Object.entries(fields))assert.equal(page()[k][f],v,'seed '+seed+' '+k+'.'+f);
  }
  assert.equal(await w.run(),true);assert.deepEqual(server.disk.PersonCfg,copy(doc.persons));assert.equal(w.save.dirty(),false);
 }
});

/* ── Anything in any order ── typing, saving, others writing, lost and late answers, failures and reopening */
check('whatever happens in between, the window shows what was typed last and the disk has it in the end',async()=>{
 for(let seed=1;seed<=45;seed++){
  const random=dice(seed),clock=new Clock(),server=new Server({ItemCfg:Object.fromEntries([1,2,3].map(i=>[i,{id:i,name:'物'+i,prize:i,future:{keep:i}}]))}),typed={},trail=[],start=()=>open(server,clock,{auto:!random(2),tables:['ItemCfg']});let w=await start(),down=false;
  const holds=(rows,why)=>{for(const [k,v]of Object.entries(typed)){const [id,f]=k.split('.');assert.equal(rows[id]?.[f],v,`seed ${seed}, ${why} ${k}: ${trail.slice(-8).join(' | ')}`);}};
  for(let n=1;n<=40;n++){
   const step=random(12),id=1+random(3);
   if(step<5){const f=['name','desc','prize'][random(3)];w.type(id,f,typed[id+'.'+f]='字'+n);trail.push('type '+id+'.'+f);}
   else if(step===5){w.save.run();trail.push('save');}
   else if(step===6){server.write('ItemCfg',{...server.disk.ItemCfg,[id]:{...server.disk.ItemCfg[id],theirs:n}});trail.push('others write '+id);}
   else if(step===7){down=!down;server.broken=()=>down&&'gone';trail.push(down?'down':'up');}
   else if(step===8){server.hold=c=>c.name==='save-all';trail.push('answers wait');}
   else if(step===9){for(const call of server.waiting)call.lost=!random(3);server.release();trail.push('answers come');}
   else if(step===10){w.emit('focus');trail.push('focus');}
   else if(!down&&!server.waiting.length){await w.close();server.release();w=await start();trail.push('reopened');}
   await clock.tick([0,50,1000,3000,13000,21000][random(6)]);holds(w.s.now.ItemCfg,'in the window');
  }
  server.broken=()=>false;server.release();await clock.tick(1000);for(let n=0;n<3;n++){w.save.run();await clock.tick(14000);}
  assert.equal(w.save.dirty(),false,'seed '+seed);holds(w.s.now.ItemCfg,'in the end');holds(server.disk.ItemCfg,'on disk');for(const i of [1,2,3])assert.deepEqual(server.disk.ItemCfg[i].future,{keep:i});assert.equal(server.drafts.size,0);
 }
});

process.exitCode=1;  // until every promise has been looked at: one that never settles would end the process quietly
(async()=>{
 let failed=0;
 for(const [promise,fn]of checks)try{await fn();}catch(error){failed++;console.error('✗ '+promise+'\n'+String(error.stack||error).split('\n').slice(0,40).join('\n'));}
 process.exitCode=failed?1:0;if(!failed)console.log('DESK_SAVE_OK '+checks.length+' promises');
})();
