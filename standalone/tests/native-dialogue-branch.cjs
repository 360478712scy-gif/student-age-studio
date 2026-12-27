'use strict';
// Execute the production entry point; all edits stay in synthetic in-memory docs.
const assert=require('assert/strict'),vm=require('vm');
const T=require('../timeline.js'),B=require('../branches.js'),R=require('../remote-talks.js');
const {app}=require('./app-parts.cjs'),entry=app('addConditionalBranch');
function fixture(mode=false){
 const row={id:311001003,content:'已有对白',bg:113,roleIds:[111],roles:[[111,1002,0,1,0]],screenEffect:[4001],effect:[[1163,8,1]],nextTalk:[311001004],nextTalk2:[],check:[],future:{keep:true}};
 const d={talks:{[row.id]:row,311001004:{id:311001004,content:'成功对白'},311001005:{id:311001005,content:'失败对白'}},options:{},events:{}};
 const calls=[],b={S:{selected:row.id,doc:d,branchFolders:{},folderOpen:{},project:{originalMode:mode}},Timeline:T,Branches:B,ids:v=>Array.isArray(v)?v:[],editable:()=>true,talk:()=>row,openConditionSettings:(...args)=>calls.push(args),toast:m=>calls.push(m)};vm.runInNewContext(entry,b);return {b,row,d,calls};
}
for(const mode of [false,true]){
 const {b,row,d,calls}=fixture(mode),before=JSON.stringify(d);b.addConditionalBranch();b.addConditionalBranch();assert.equal(JSON.stringify(d),before);assert.equal(Object.keys(b.S.branchFolders).length,0);assert.equal(calls.length,2);assert.equal(calls[0][1],row.id);assert.equal(calls[0][2],'check');
 row.check=[[7,1,111,20]];row.nextTalk2=[311001005];const configured=JSON.stringify(d);b.addConditionalBranch();assert.equal(JSON.stringify(d),configured);assert.equal(calls.at(-1)[1],row.id);assert.equal(Object.keys(d.talks).length,3);
 const reopened=JSON.parse(configured);assert.deepEqual(reopened.talks[row.id],row);assert.equal(reopened.talks[row.id].future.keep,true);
}
{
 const {b,row,d,calls}=fixture();let id=900000001;const f=T.addCondition(d,b.S.branchFolders,row.id,()=>id++);const before=JSON.stringify(d),folders=JSON.stringify(b.S.branchFolders);b.addConditionalBranch();assert.equal(JSON.stringify(d),before);assert.equal(JSON.stringify(b.S.branchFolders),folders);assert.equal(calls[0][1],f.folder.routerId);
}
for(const field of ['option','miniGame']){const {b,row,d,calls}=fixture();row[field]=[100];const before=JSON.stringify(d);b.addConditionalBranch();assert.equal(JSON.stringify(d),before);assert.equal(typeof calls[0],'string');}
{
 const {b,calls}=fixture();b.editable=()=>false;b.addConditionalBranch();assert.equal(calls.length,0);
}
// The condition of a line is set in the panel under the stage: select that line, open the panel, write nothing.
{
 const {b,row,d}=fixture(),shown=[];b.selectTalk=id=>{b.S.selected=id;};b.window={DeskStory:{reveal:(kind,id)=>shown.push([kind,id])}};vm.runInNewContext(app('openConditionSettings'),b);const before=JSON.stringify(d);
 b.S.selected=311001004;b.openConditionSettings('talks',row.id,'check');assert.equal(b.S.selected,row.id);assert.deepEqual(shown,[['j',row.id]]);assert.equal(JSON.stringify(d),before);
 row.option=[100];b.openConditionSettings('options',100,'precondition');b.openConditionSettings('options',100,'check');assert.deepEqual(shown.slice(1),[['p',100],['c',100]]);
}
// A line can lead somewhere else for each protagonist. Changing one side keeps the other.
{
 const b={ids:v=>Array.isArray(v)?v:[]};vm.runInNewContext(app('aimed'),b);const aimed=(...v)=>[...b.aimed(...v)];
 assert.deepEqual(aimed([1,2],3,0),[3,2]);assert.deepEqual(aimed([1,2],3,1),[1,3]);assert.deepEqual(aimed([1,2],0,1),[1,0]);assert.deepEqual(aimed([1,2],1,1),[1]);assert.deepEqual(aimed([1],5),[5]);assert.deepEqual(aimed([1],0),[]);
}
assert(!entry.includes('Timeline.addCondition('));assert(!entry.includes('newTalkId'));
console.log('NATIVE_DIALOGUE_BRANCH_OK: original/mod; repeat/cancel/read-only; native existing conditions; legacy preservation; gender targets; no generated rows');
