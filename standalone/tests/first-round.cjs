'use strict';
// The school stage of the preview: an event is shown as of the first round in which it can come, by its own conditions and by every story it waits for, those of the
// original included, whether the condition names an event, an option or a line. What the author has chosen always counts. Made-up rows in memory only; how the rounds
// of the original are worked out is tested in test_stage_picture.py.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const Branches=require('../branches.js'),I=require('../indexed-talks.js'),{app}=require('./app-parts.cjs');
const file=path.join(__dirname,'..','desk-store.js'),window={Desk:{api:async()=>({}),nameOf:r=>r?.title||'',save:{}}};
vm.compileFunction(fs.readFileSync(file,'utf8'),['window','dispatchEvent','CustomEvent'],{filename:file})(window,()=>true,class{});
const Remote=globalThis.StudentAgeRemoteTalks=I.Remote,CODE=app('firstRound','storiesBefore','eventStage','currentEventGrade');
const line=(id,...option)=>({id,content:'一句',nextTalk:[],option}),segmented=rows=>Remote.create({version:1,generation:'g',ids:Object.keys(rows),summaries:Object.fromEntries(Object.entries(rows).map(([id,{content,...record}])=>[id,{record,fields:Object.keys(rows[id]),excerpt:content,hasText:true}]))},async()=>({}),'r');
/* natives: {original event: the first round in which it can come}, as the server sends it with the mod */
function opened(events,{natives={},talks={},owners={},grades={}}={}){
 const S={project:{id:'local:a'},event:'all',nativeRounds:natives,doc:{events:Object.fromEntries(Object.entries(events).map(([id,[condition,type=2,npc=0]])=>[id,{id:Number(id),type,npc,condition}])),talks,options:Object.fromEntries(Object.values(talks).flatMap(t=>Branches.ids(t.option)).map(o=>[o,{id:o}])),talkOwners:owners,eventGrades:grades}};
 const box=vm.createContext({S,window,Branches,Remote,ids:Branches.ids,values:v=>Object.values(v||{}),externalSession:null,eventGradeOverrides:new Map()});vm.runInContext(CODE,box);
 return {S,round:id=>box.firstRound(id),grade(id){S.event=id;return box.currentEventGrade();}};
}
const HIGH=501234,EARLY=300100,natives={[HIGH]:45,[EARLY]:5};
let checks=0;const test=(name,fn)=>{fn();checks++;console.log('PASS '+name);};

test('接在原版高中事件之后的一章按高中显示，不论条件写的是事件、选项还是对话',()=>{
 const s=opened({901001:[[[3,1,HIGH]]],901002:[[[3,2,HIGH*100+1]]],901003:[[[3,3,HIGH*1000+7]]],901004:[[[3,30,HIGH*1000+7]]],901005:[[[3,1,901001]]],901006:[[[3,1,EARLY]]]},{natives});
 assert.deepEqual([901001,901002,901003,901004,901005].map(s.round),[45,45,45,45,45],'后面的章接在前一章之后，也算在内');
 assert.deepEqual([901001,901005,901006].map(s.grade),[1,1,0]);
});
test('以作者选过的学段为准',()=>{
 const s=opened({901001:[[[3,1,HIGH]]],901002:[[[3,1,EARLY]]]},{natives,grades:{901001:0,901002:1}});assert.deepEqual([901001,901002].map(s.grade),[0,1]);
});
test('两件事发生其一即可时取较早的；要求没有发生过的、已不存在的不算',()=>{
 const s=opened({901001:[[[3,1,HIGH,EARLY]]],901002:[[[3,-1,HIGH]]],901003:[[[3,1,777]]],901004:[[[3,1,777,HIGH]]],901005:[[[3,1,HIGH,0]]]},{natives});
 assert.deepEqual([901001,901002,901003,901004,901005].map(s.round),[5,1,1,45,45]);
});
test('模组改写过的原版事件按改写后的条件',()=>{
 const s=opened({[HIGH]:[[[2,100,3]]],901001:[[[3,1,HIGH]]]},{natives});assert.equal(s.round(901001),3);
});
test('从本模组的选项或对话接过来的一章，也不早于那一章',()=>{
 const events={901001:[[[1,12,1,10]]],901002:[[[3,2,90100101]]],901003:[[[3,2,77]]],901004:[[[3,3,901001001]]],901005:[[[3,3,55]]]},talks={901001001:line(901001001,90100101,77),55:line(55)},owners={901001001:[901001],55:[901001]};
 for(const rows of [talks,segmented(talks)]){const s=opened(events,{talks:rows,owners});assert.deepEqual([901002,901003,901004,901005].map(s.round),Array(4).fill(s.round(901001)));assert.equal(s.grade(901003),1);}
});
test('初一才认识的人物，事件按初一显示；自身的时间只在小学的除外',()=>{
 const met=Object.entries(JSON.parse(fs.readFileSync(path.join(__dirname,'..','craft.json'),'utf8')).times.persons),at=(npc,...conditions)=>opened({901001:[conditions,2,Number(npc)]}).round(901001);
 assert.deepEqual(met.map(([npc])=>[npc,at(npc),at(npc,[1,99,1])]),met.map(([npc,{fromRound:n}])=>[npc,...Array(2).fill(n<27?1:27)]),'与分镜所用的资料一致');
 assert.deepEqual([at(103,[2,0,5]),at(204,[1,12,-1,6]),at(103,[2,4,1]),at(103,[1,12,1,8])],[5,1,27,33]);
 const s=opened({901001:[[[2,0,5]],101,103],901002:[[[3,1,901001]]],901003:[[],0,204],901004:[[[3,1,901003]]]});assert.deepEqual([901001,901002,901003,901004].map(s.grade),[0,0,1,1],'接在后面的一章随之');
});
console.log(checks+' checks passed');
