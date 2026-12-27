'use strict';
// Two windows change the order of the same event: insert, move, delete, add options with their own lines. What one of
// them holds is laid over what the other has saved, with the functions of app.js. Afterwards every line is there once,
// can be reached from the first line, the story ends, and options stand at the line and lead to the lines they were given.
// Every pair also runs on a dialogue outside the events: there the first line is written down with each use of it.
const assert=require('node:assert/strict'),vm=require('node:vm'),{app,reader}=require('./app-parts.cjs');
const I=require('../indexed-talks.js'),Branches=require('../branches.js'),Timeline=require('../timeline.js');
const ids=v=>Array.isArray(v)?v.map(Number).filter(Number.isFinite):[],plain=v=>JSON.parse(JSON.stringify(v)),same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const store=vm.createContext({});vm.runInContext(reader('desk-store.js')('same','plain','merge','meet','CLOSING','answers','keyed','WOVEN','listed','weave','CODE','worded','paired','overlaps')+';this.api={merge,overlaps};',store);const {merge:mergeRow,overlaps}=store.api;
const box=vm.createContext({console,IndexedTalks:I,Remote:I.Remote,Branches,Timeline,clone:v=>I.clone(v),ids,values:v=>Object.values(v||{}),MAPS:['talks','events','options'],Desk:{mergeRow,overlaps},S:{doc:null}});
const NAMES=['STORY_TABLES','sameValue','plainFolders','hasMapping','rowDelta','layMap','oldRows','layRows','byId','composeMappings','storyDiff','layCues','movedMusic','layMusic','stretchMusic','outsideOf','outsideStarts','laneMap','sameStarts','changedParents','lanesOf','movedLines','reconnect','joinOrder','onlyLinks','layOn'];
vm.runInContext(app(...NAMES)+';this.api={storyDiff,lanesOf,layOn,laneMap,stretchMusic};',box);const {storyDiff,lanesOf,layOn,stretchMusic}=box.api;
const line=(id,content,next=[],option=[])=>({id,content,nextTalk:next,nextTalk2:[],option,roleIds:[]});
let outside=false;const NEXT=8,group=T=>T.doc.externalDialogueFolders.g,entry=T=>outside?group(T).uses[0].entryId:ids(T.doc.events[9].talkId)[0],owned=()=>outside?[]:[9];
function start(){
 const talks={},n=7,events={[NEXT]:{id:NEXT,title:'夜里',talkId:[]}};for(let i=1;i<=n;i++)talks[i]=line(i,'原'+i,i<n?[i+1]:[]);if(!outside)events[9]={id:9,title:'傍晚',talkId:[1]};
 return {doc:{talks,events,options:{},talkOwners:Object.fromEntries(Object.keys(talks).map(id=>[id,owned()])),audioCues:{version:1,sfx:{},bgm:[]},...(outside?{externalDialogueIds:[1,2,3,4,5,6,7],externalDialogueFolders:{g:{name:'送礼',talkIds:[1,2,3,4,5,6,7],uses:[{id:'u',kind:'gift',entryId:1}],sequence:false}}}:{})},order:Object.keys(talks).map(Number),deleted:[],replacements:{},premises:{},branchFolders:{},pinned:{talks:new Set(),options:new Set(),events:new Set()},idMappings:{},localIds:{talks:[],options:[],events:[]}};
}
const copy=T=>({...plain({...T,pinned:0}),pinned:{talks:new Set(),options:new Set(),events:new Set()}});
const dice=seed=>{let a=seed*2654435761>>>0;return n=>{a|=0;a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)%n;};};
/* One window: the same steps the editor takes, with numbers and names of its own */
function editor(T,who,first,random){
 let next=first;const {doc,branchFolders:folders}=T,made={lines:[],options:{},gone:[]},main=()=>T.order.filter(id=>doc.talks[id]&&!Timeline.owner(folders,id)),pick=a=>a[random(a.length)];
 const steps={
  insert(){const at=pick(main()),row=line(next++,who+next);made.lines.push(row.content);
   if(Branches.choices(doc.talks[at]).length){const own=ids(doc.talks[at].option).map(o=>folders[Branches.key(at,o)]),to=own.find(f=>f.continuation.kind==='talk')?.continuation.talkId;row.nextTalk=to?[to]:[];doc.talks[row.id]=row;for(const f of own)if(f.continuation.kind!=='event')Timeline.setContinuation(doc,folders,f,{kind:'talk',talkId:row.id});}
   else{row.nextTalk=Timeline.next(doc,folders,at);Timeline.setNext(doc,folders,at,[row.id]);doc.talks[row.id]=row;}
   let i=T.order.indexOf(at);for(const f of Object.values(folders))if(f.parentTalkId===at)for(const t of f.talkIds)i=Math.max(i,T.order.indexOf(t));T.order.splice(i+1,0,row.id);doc.talkOwners[row.id]=owned();},
  move(){const list=main(),i=random(list.length-1);try{T.order=Timeline.reorder(doc,folders,T.order,list[i],list[i+1],true);}catch{/* a line whose options lead elsewhere stays */}},
  option(){const at=pick(main()),id=next++,row=doc.talks[at],to=ids(row.option).map(o=>folders[Branches.key(at,o)]?.continuation).find(c=>c?.kind==='talk')?.talkId||ids(row.nextTalk)[0];doc.options[id]={id,content:who+'选'+id,talkId:[],talkId2:[]};row.option=[...ids(row.option),id];const f=Branches.create(doc,folders,at,id);if(to)Timeline.setContinuation(doc,folders,f,{kind:'talk',talkId:to});made.options[doc.options[id].content]=row.content;},
  inside(){const f=pick(Object.values(folders));if(!f)return;const row=line(next++,who+next);made.lines.push(row.content);Timeline.insert(doc,folders,f,row,null);T.order.splice(T.order.indexOf(f.talkIds.at(-2)??f.parentTalkId)+1,0,row.id);doc.talkOwners[row.id]=owned();},
  // An option that goes on with another event instead of coming back. The first one of a line always comes back.
  follow(){const f=pick(Object.values(folders).filter(f=>f.continuation.kind!=='event'&&ids(doc.talks[f.parentTalkId].option)[0]!==f.optionId));if(!f)return;const last=doc.talks[f.talkIds.at(-1)];if(last&&Branches.choices(last).length)return;Timeline.setContinuation(doc,folders,f,{kind:'event',eventId:NEXT});},
  // A piece of music from one line to another, as the page sets it, or none any more.
  music(){const cues=doc.audioCues,old=pick([0,...cues.bgm]);if(old){cues.bgm=cues.bgm.filter(g=>g!==old);return;}const list=T.order.slice(),i=random(list.length),part=list.slice(i,i+1+random(list.length-i));cues.bgm=cues.bgm.map(g=>({...g,talkIds:g.talkIds.filter(id=>!part.includes(id))})).filter(g=>g.talkIds.length);cues.bgm.push({id:who+next++,audioId:7,talkIds:part,loop:true,volume:1});},
  remove(){const list=main().filter(id=>!ids(doc.talks[id].option).length);if(list.length<4)return;const id=pick(list.slice(1)),to=ids(doc.talks[id].nextTalk);made.gone.push(doc.talks[id].content);delete doc.talks[id];delete doc.talkOwners[id];Timeline.replaceMany(doc,folders,{[id]:to});T.order=T.order.filter(x=>x!==id);T.deleted.push(id);T.replacements[id]=to;},
 };
 /* What the editor does after every step: “确定” and the event that follows stay at the end of a way, and a dialogue outside the events knows its lines and where it begins. */
 const tails=()=>Object.values(folders).filter(f=>f.continuation.kind==='event'&&f.talkIds.length).map(f=>[f,f.talkIds.at(-1)]);
 return {made,run(name){
  const before=tails(),known=new Set(Object.keys(doc.talks));steps[name]();doc.audioCues.bgm=doc.audioCues.bgm.map(g=>({...g,talkIds:g.talkIds.filter(id=>doc.talks[id])})).filter(g=>g.talkIds.length);stretchMusic(doc.audioCues,new Set(Object.keys(doc.talks).filter(id=>!known.has(id)).map(Number)),T.order);for(const [f,id]of before){const was=doc.talks[id],last=doc.talks[f.talkIds.at(-1)],waits=Branches.queuedEvent(was);if(!was||was===last||f.continuation.kind!=='event')continue;was.option=[];last.option=[1];if(waits){Branches.queueEvent(was,NEXT,false);Branches.queueEvent(last,NEXT);}last.nextTalk=[];}
  if(outside){const g=group(T),all=Object.keys(doc.talks).map(Number),led=new Set(Object.values(doc.talks).flatMap(t=>[...ids(t.nextTalk),...ids(t.option).flatMap(o=>ids(doc.options[o]?.talkId))]));g.talkIds=[...g.talkIds.filter(id=>doc.talks[id]),...all.filter(id=>!g.talkIds.includes(id))];doc.externalDialogueIds=g.talkIds.slice();g.uses[0].entryId=main().find(id=>!led.has(id));}
 }};
}
const music=(T,id)=>T.doc.audioCues.bgm.find(g=>g.talkIds.includes(Number(id)))?.id;
/* What this window changed about the music of a line counts, everything else is as the other window has it. */
function heard(base,mine,theirs,T,label){
 const cut=new Set(base.doc.audioCues.bgm.map(g=>g.id).filter(id=>!mine.doc.audioCues.bgm.some(g=>g.id===id)));
 for(const id of Object.keys(T.doc.talks)){const [b,m,t,now]=[base,mine,theirs,T].map(x=>x.doc.talks[id]?music(x,id):null);if(b===null||m===null||t===null)continue;const want=m!==b?m:cut.has(t)?undefined:t;if(now!==want&&!(now===b&&m===b&&!theirs.doc.audioCues.bgm.some(g=>g.id===b)))assert.fail(label+': '+T.doc.talks[id].content+' has the music '+now+' instead of '+want);}
}
function check(T,sides,label){
 const {doc,branchFolders:folders}=T,texts=Object.values(doc.talks).map(t=>t.content),gone=new Set(sides.flatMap(s=>s.gone)),fail=text=>assert.fail(label+': '+text);
 for(const s of sides)for(const c of s.lines)if(!gone.has(c)&&texts.filter(t=>t===c).length!==1)fail(c+' is there '+texts.filter(t=>t===c).length+' times');
 const seen=new Set(),walk=(id,path)=>{if(!id)return;const t=doc.talks[id];if(!t)fail('a line leads to the missing '+id);if(path.has(id))fail('the story turns in a circle at '+t.content);if(seen.has(id))return;const on=new Set(path).add(id),choices=ids(t.option).filter(o=>doc.options[o]);
  if(choices.length)for(const o of choices){const to=ids(doc.options[o].talkId)[0];if(to)walk(to,on);}else walk(ids(t.nextTalk)[0],on);seen.add(id);};walk(entry(T),new Set());
 for(const t of Object.values(doc.talks))if(!seen.has(t.id))fail(t.content+' cannot be reached');
 for(const s of sides)for(const [o,parent]of Object.entries(s.options)){if(gone.has(parent))continue;const id=Object.keys(doc.options).find(k=>doc.options[k].content===o),at=Object.values(doc.talks).filter(t=>ids(t.option).includes(Number(id))).map(t=>t.content);if(!same(at,[parent]))fail(o+' stands at '+at+' instead of '+parent);}
 for(const [key,f]of Object.entries(folders)){let id=ids(doc.options[f.optionId]?.talkId)[0];for(const t of f.talkIds){if(id!==t)fail('the lines of option '+key+' are out of step');id=ids(doc.talks[t].nextTalk)[0];}
  const to=f.continuation.kind==='talk'?f.continuation.talkId:0;if((id||0)!==to)fail('option '+key+' is said to go on at '+doc.talks[to]?.content+' and goes on at '+doc.talks[id]?.content);
  // The event that follows is started once, by the option or by the last line of its way, and a way that goes on in the dialogue starts none.
  const row=doc.options[f.optionId],own=f.talkIds.map(t=>doc.talks[t]),waits=[row,...own].filter(r=>Branches.queuedEvent(r)),middle=own.slice(0,-1).filter(r=>Branches.ending(r)||Branches.queuedEvent(r));if(middle.length||waits.length!==(f.continuation.kind==='event'?1:0))fail('option '+key+' ('+f.continuation.kind+') has the next event at '+waits.map(r=>r.content));}
 if(outside){const g=group(T);assert.deepEqual(plain(g.talkIds).sort((a,b)=>a-b),Object.keys(doc.talks).map(Number).sort((a,b)=>a-b),label+': the lines of the dialogue');assert.deepEqual(plain(doc.externalDialogueIds).sort((a,b)=>a-b),plain(g.talkIds).sort((a,b)=>a-b),label+': the lines outside the events');}
 assert.deepEqual(plain(T.order).slice().sort((a,b)=>a-b),Object.keys(doc.talks).map(Number).sort((a,b)=>a-b),label+': the list of lines');
 const heard=doc.audioCues.bgm.flatMap(g=>g.talkIds);if(new Set(heard).size!==heard.length||heard.some(id=>!doc.talks[id])||doc.audioCues.bgm.some(g=>!g.talkIds.length))fail('music without a line, or two pieces for one');
 // The list shows the main line in the order it is played.
 const at=new Map(T.order.map((id,i)=>[id,i]));let id=entry(T),before=-1;while(id){if(at.get(id)<before)fail('the list shows '+doc.talks[id].content+' too early');before=at.get(id);const t=doc.talks[id],own=ids(t.option).map(o=>folders[Branches.key(id,o)]?.continuation).find(c=>c?.kind==='talk');id=ids(t.option).length?own?.talkId:ids(t.nextTalk)[0];}
}
function merged(base,mine,theirs){const patch=storyDiff(mine,base),lanes=lanesOf(mine,base,patch);if(lanes)patch.lanes=plain(lanes);for(const key of ['talks','options']){const d=patch.rows[key];if(d?.remove.length)d.gone=plain(Object.fromEntries(d.remove.filter(id=>base.doc[key][id]).map(id=>[id,base.doc[key][id]])));}layOn(theirs,plain(patch));return theirs;}
const both=(name,one,two)=>{const base=start(),mine=copy(base),theirs=copy(base);const a=editor(mine,'甲',101,dice(1)),b=editor(theirs,'乙',201,dice(2));one(mine,a);two(theirs,b);const was=copy(theirs),T=merged(base,mine,theirs);check(T,[a.made,b.made],name);heard(base,mine,was,T,name);return T;};
const said=T=>{const out=[];let id=entry(T);while(id){out.push(T.doc.talks[id].content);id=ids(T.doc.talks[id].nextTalk)[0];}return out.join(' ');};
const put=(T,at,id,text)=>{const {talks,talkOwners}=T.doc;talks[id]=line(id,text,ids(talks[at].nextTalk));talks[at].nextTalk=[id];talkOwners[id]=owned();T.order.splice(T.order.indexOf(at)+1,0,id);if(outside){group(T).talkIds.push(id);T.doc.externalDialogueIds.push(id);}},cut=(T,id)=>{const to=ids(T.doc.talks[id].nextTalk);delete T.doc.talks[id];delete T.doc.talkOwners[id];Timeline.replaceMany(T.doc,T.branchFolders,{[id]:to});T.order=T.order.filter(x=>x!==id);T.deleted.push(id);T.replacements[id]=to;if(outside){const g=group(T);g.talkIds=g.talkIds.filter(x=>x!==id);T.doc.externalDialogueIds=g.talkIds.slice();if(g.uses[0].entryId===id)g.uses[0].entryId=to[0];}},move=(T,a,b,after)=>{T.order=Timeline.reorder(T.doc,T.branchFolders,T.order,a,b,after);};
for(outside of [false,true]){
// Moves that cross each other used to close a circle or drop what stood between them.
let T;T=both('crossing moves',t=>move(t,2,5,true),t=>move(t,6,3,false));assert.equal(said(T),'原1 原6 原3 原4 原5 原2 原7');
T=both('a move and an insertion in between',t=>move(t,2,4,true),t=>put(t,2,201,'乙1'));assert.equal(said(T),'原1 原3 原4 原2 乙1 原5 原6 原7');
// The line behind which one window writes is deleted in the other: it stays deleted, the new line does not.
T=both('written behind a line that is gone',t=>put(t,3,101,'甲1'),t=>cut(t,3));assert.equal(said(T),'原1 原2 甲1 原4 原5 原6 原7');
T=both('deleted while something was written behind it',t=>cut(t,3),t=>put(t,3,201,'乙1'));assert.equal(said(T),'原1 原2 乙1 原4 原5 原6 原7');
// Its text was changed in the other window meanwhile: the line stays where it was.
T=both('deleted while its text was changed',t=>cut(t,3),t=>{t.doc.talks[3].content='原3改';});assert.equal(said(T),'原1 原2 原3改 原4 原5 原6 原7');
T=both('changed while it was deleted',t=>{t.doc.talks[3].content='原3改';},t=>cut(t,3));assert.equal(said(T),'原1 原2 原3改 原4 原5 原6 原7');
// Both go on after the same line: what this window wrote comes first.
T=both('both at one place',t=>{put(t,4,101,'甲1');put(t,101,102,'甲2');},t=>{put(t,4,201,'乙1');put(t,201,202,'乙2');});assert.equal(said(T),'原1 原2 原3 原4 甲1 甲2 乙1 乙2 原5 原6 原7');
// An option that starts another event stays with it, although the other window goes on behind the line and takes all options along.
{
 const base=start(),{doc,branchFolders:folders}=base;for(const o of[51,52]){doc.options[o]={id:o,content:'选'+o,talkId:[],talkId2:[]};doc.talks[7].option.push(o);Branches.create(doc,folders,7,o);}
 const follow=T=>Timeline.setContinuation(T.doc,T.branchFolders,T.branchFolders['7:52'],{kind:'event',eventId:NEXT}),goOn=T=>{put(T,7,201,'乙1');T.doc.talks[7].nextTalk=[];for(const o of[51,52])Timeline.setContinuation(T.doc,T.branchFolders,T.branchFolders['7:'+o],{kind:'talk',talkId:201});};
 for(const [one,two]of [[follow,goOn],[goOn,follow]]){const mine=copy(base),theirs=copy(base);one(mine);two(theirs);const T=merged(base,mine,theirs);check(T,[],'an option with an event of its own');assert.deepEqual(plain([51,52].map(o=>[T.doc.options[o].talkId,T.branchFolders['7:'+o].continuation.kind,Branches.queuedEvent(T.doc.options[o])])),[[[201],'talk',0],[[],'event',NEXT]]);}
}
// The first line of the story: written before it, or removed, while the other window goes on elsewhere.
T=both('the first line is gone',t=>cut(t,1),t=>put(t,1,201,'乙1'));assert.equal(said(T),'乙1 原2 原3 原4 原5 原6 原7');
// Music that plays to the end goes on through what either window writes there, and stays away once it is taken out.
const play=(T,from,to,id='曲')=>T.doc.audioCues.bgm.push({id,audioId:7,talkIds:T.order.slice(T.order.indexOf(from),T.order.indexOf(to)+1),loop:true,volume:1}),range=(T,id='曲')=>(T.doc.audioCues.bgm.find(g=>g.id===id)?.talkIds||[]).map(id=>T.doc.talks[id].content).join(' '),on=(T,at,id,text)=>{put(T,at,id,text);stretchMusic(T.doc.audioCues,new Set([id]),T.order);};
const scored=(name,one,two)=>{const base=start();play(base,5,7);const mine=copy(base),theirs=copy(base);one(mine);two(theirs);const was=copy(theirs),T=merged(base,mine,theirs);check(T,[],name);heard(base,mine,was,T,name);return T;};
T=both('music set while the other window goes on',t=>play(t,5,7),t=>{put(t,7,201,'乙1');put(t,201,202,'乙2');});assert.equal(range(T),'原5 原6 原7 乙1 乙2');
T=both('music that stops before the end',t=>play(t,3,5),t=>{put(t,5,201,'乙1');put(t,7,202,'乙2');});assert.equal(range(T),'原3 原4 原5');
T=scored('both go on under the same music',t=>on(t,7,101,'甲1'),t=>{on(t,5,201,'乙1');on(t,7,202,'乙2');});assert.equal(range(T),'原5 乙1 原6 原7 甲1 乙2');
T=scored('louder here, longer there',t=>{t.doc.audioCues.bgm[0].volume=.5;},t=>on(t,7,201,'乙1'));assert.equal(range(T),'原5 原6 原7 乙1');assert.equal(T.doc.audioCues.bgm[0].volume,.5);
T=scored('taken out there while this window goes on',t=>on(t,7,101,'甲1'),t=>{t.doc.audioCues.bgm=[];});assert.equal(T.doc.audioCues.bgm.length,0);
}
const STEPS=['insert','insert','move','option','inside','remove','follow','music'];
function round(seed){
 const random=dice(seed),base=start(),before=editor(base,'前',51,random);for(let n=random(4);n--;)before.run(STEPS[[0,1,2,3,4,7][random(6)]]);
 const mine=copy(base),theirs=copy(base),a=editor(mine,'甲',101,random),b=editor(theirs,'乙',301,random);for(let n=1+random(6);n--;)a.run(STEPS[random(8)]);for(let n=1+random(6);n--;)b.run(STEPS[random(8)]);
 for(const [side,T]of [[a,mine],[b,theirs]])check(T,[side.made],`seed ${seed} before`);const was=copy(theirs),T=merged(base,mine,theirs);check(T,[before.made,a.made,b.made],'seed '+seed);heard(base,mine,was,T,'seed '+seed);
}
let rounds=0;for(outside of [false,true])for(let seed=1;seed<=Number(process.env.STORY_MERGE_SEEDS||1500);seed++){round(seed);rounds++;}
console.log('STORY_MERGE_OK '+rounds+' pairs of windows: nothing lost, doubled, cut off or going in circles');
