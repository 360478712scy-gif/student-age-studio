'use strict';
// What a save sends, and what stays unsaved while it is on its way. The production functions run
// against all three dialogue stores; nothing is written anywhere.
const assert=require('node:assert/strict'),vm=require('node:vm'),I=require('../indexed-talks.js'),R=I.Remote,{app}=require('./app-parts.cjs');
const copy=value=>JSON.parse(JSON.stringify(value));
const rows={1:{id:1,content:'原文',nextTalk:[2],future:{keep:true}},2:{id:2,content:'后续',nextTalk:[]},3:{id:3,content:'独立句',nextTalk:[]}};
const factories={
 plain:()=>copy(rows),
 indexed:()=>I.create(Object.entries(rows).map(([id,row])=>[id,JSON.stringify(row)])),
 remote:()=>R.create({version:1,generation:'save-state',ids:Object.keys(rows),summaries:Object.fromEntries(Object.entries(rows).map(([id,{content,...record}])=>[id,{record,fields:Object.keys(rows[id]),excerpt:content,hasText:true}]))},async(_,body)=>({generation:'save-state',revision:'r1',rows:body.ids.map(id=>[id,JSON.stringify(rows[id])]),remaining:[]}),'r1'),
};
async function harness(kind,load=[1,2,3]){
 const talks=factories[kind]();await R.ensure(talks,load);
 const S={project:{id:'isolated'},revision:'r1',event:1,selected:1,doc:{talks,events:{1:{id:1,talkId:[1],title:'事件'}},options:{},persons:{30:{id:30,name:'人物'}},talkOwners:{1:[1],2:[1]}},order:[1,2,3],deleted:[],replacements:{},premises:{},branchFolders:{},pinned:{talks:new Set(),options:new Set(),events:new Set()},idMappings:{},undo:[],redo:[],dirty:false,saving:false,saves:[],saveCount:0};S.savedOwners=S.doc.talkOwners;
 const box={S,MAPS:['talks','events','options','persons'],IndexedTalks:I,Remote:R,clone:I.clone,crypto:{randomUUID:()=>'save-1'},Event:class{},dispatchEvent(){},setTimeout,ids:v=>Array.isArray(v)?v.map(Number).filter(Number.isFinite):[],values:v=>Object.values(v||{}),editable:()=>true,isLocalProject:()=>true,
  Timeline:require('../timeline.js'),Branches:require('../branches.js'),StudentAgeEventBindings:{syncSocialEffects(){}},STUDIO_IDS:{commitClaims(){}},closeEnds(){},renderChrome(){},storySelection:{render(){},keep(){}},storyClaims:new Map(),textDirtyTimer:null,rebasing:null};
 vm.createContext(box);vm.runInContext(app('renumberPending','renumberDue','tidyNumbers','composeMappings','signatureFromParts','currentSignature','pinnedSnapshot','sameValue','ownersDiffer','STORY_TABLES','plainFolders','hasMapping','rowDelta','byId','savedParts','savedDoc','savedState','oldRows','storyDiff','outsideOf','outsideStarts','laneMap','sameStarts','changedParents','lanesOf','replacedNow','emptyPatch','inflight','attempts','storyPatch','inverse','singleMappings','currentMappings','liveMappings','storyQuiet','beginSave','storyWindow','advanceStory')+"function updateDirty(){S.dirty=currentSignature()!==S.saved||ownersDiffer()||hasMapping(S.idMappings);}",box);
 S.saved=box.currentSignature();return {S,box,edit(fn){fn(S.doc);box.updateDirty();}};
}
(async()=>{
 for(const kind of Object.keys(factories)){
  // Only the edited row travels, together with the state it was edited from.
  let {S,box,edit}=await harness(kind);assert.equal(await box.beginSave(),null);
  edit(doc=>{doc.talks[1].content='提交的正文';});let job=await box.beginSave();
  assert.deepEqual(copy(job.patch.rows),{talks:{set:{1:{...rows[1],content:'提交的正文'}},remove:[],base:{1:rows[1]}}});assert.equal(job.patch.revision,'r1');assert.equal(job.patch.generation,kind==='remote'?'save-state':'');for(const key of ['order','deleted','maps','values'])assert(!job.patch[key]||!Object.keys(job.patch[key]).length,key);
  // Typing goes on during the request. What was sent counts as saved, the rest stays unsaved.
  assert.equal(S.saving,true);const live=S.doc;edit(doc=>{doc.talks[1].content='保存中继续编辑';});S.premises={7:{name:'新前提'}};job.done({revision:'r2',premises:{stale:true},branchFolders:{stale:true}});
  assert.equal(S.saving,false);assert.equal(S.dirty,true);assert.equal(S.doc,live);assert.equal(S.doc.talks[1].content,'保存中继续编辑');assert.equal(I.parse(S.saved)[0].talks[1].content,'提交的正文');assert.deepEqual(copy(S.premises),{7:{name:'新前提'}});assert.equal(S.branchFolders.stale,undefined);assert.equal(S.revision,'r2');
  job=await box.beginSave();assert.equal(job.patch.rows.talks.base[1].content,'提交的正文');assert.equal(job.patch.revision,'r2');job.done({revision:'r3'});assert.equal(S.dirty,false);assert.equal(await box.beginSave(),null);

  // A failed request changes nothing: same content, still unsaved, renumbering handed back in one step.
  ({S,box,edit}=await harness(kind));edit(doc=>{doc.talks[1].content='写不进去';});S.idMappings={TalkCfg:{1:2}};const saved=S.saved;job=await box.beginSave();
  assert.deepEqual(copy(job.patch.idMappings),{TalkCfg:{1:2}});assert.equal(job.patch.id,'save-1');assert.deepEqual(copy(S.idMappings),{});S.idMappings={TalkCfg:{2:3}};await job.back(false);
  assert.deepEqual(copy(S.idMappings),{TalkCfg:{1:3}});assert.equal(S.saved,saved);assert.equal(S.dirty,true);assert.equal(S.saving,false);assert.equal(S.doc.talks[1].content,'写不进去');assert.equal(S.revision,'r1');

  // One table that could not be written stays unsaved without holding back the others.
  ({S,box,edit}=await harness(kind));edit(doc=>{doc.talks[2].content='写成';doc.persons[30].name='没写成';});job=await box.beginSave();job.done({revision:'r2',unwritten:['persons']});
  assert.equal(S.dirty,true);const rest=await box.beginSave();assert.deepEqual(copy(rest.patch.rows),{persons:{set:{30:{id:30,name:'没写成'}},remove:[],base:{30:{id:30,name:'人物'}}}});rest.done({revision:'r3'});assert.equal(S.dirty,false);

  // Removing a row and undoing an edit by hand.
  ({S,box,edit}=await harness(kind));edit(doc=>{delete doc.talks[3];S.order=[1,2];});job=await box.beginSave();assert.deepEqual(copy(job.patch.rows.talks.remove),['3']);assert.deepEqual(copy(job.patch.order),[1,2]);job.done({revision:'r2'});assert.equal(S.dirty,false);
  edit(doc=>{doc.talks[1].content='改';});edit(doc=>{doc.talks[1].content='原文';});assert.equal(await box.beginSave(),null);assert.equal(S.dirty,false);
 }
 // A line whose text cannot be read is never sent half: the save stops, nothing is lost.
 const {S,box,edit}=await harness('remote');edit(doc=>{doc.talks[1].content='提交的正文';});box.Remote={...R,ensure:async()=>{throw Error('模拟正文读取失败');}};
 await assert.rejects(box.beginSave(),/模拟正文读取失败/);assert.equal(S.saving,false);assert.equal(S.dirty,true);assert.equal(S.doc.talks[1].content,'提交的正文');
 console.log('SAVE_PAYLOAD_STATE_OK plain, indexed and remote: only changed rows, edits during a save, failed save, unwritten table, removal, unreadable text');
})().catch(error=>{console.error(error);process.exitCode=1;});
