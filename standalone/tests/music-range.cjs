'use strict';
// Background music that plays to the last line goes on when the author keeps writing there.
const assert=require('node:assert/strict'),vm=require('node:vm'),{app}=require('./app-parts.cjs'),Timeline=require('../timeline.js');
const S={event:9,order:[1,2,3,4,5],branchFolders:{},audios:[{id:7,type:1},{id:8,type:1},{id:9,type:2}],doc:{talks:Object.fromEntries([1,2,3,4,5].map(id=>[id,{id,audio:0}])),audioCues:{sfx:{},bgm:[{id:'a',audioId:7,talkIds:[3,4,5]}]}}};
let shown=()=>S.order,external=null;const box=vm.createContext({S,Timeline,ids:v=>Array.isArray(v)?v.map(Number):[],shownWith:()=>new Set(shown()),externalScope:()=>external});box.externalSession=null;
vm.runInContext(app('stretchMusic','carryMusic')+';this.carryMusic=carryMusic;',box);
const write=(id,after,row={})=>{const before=new Set(Object.keys(S.doc.talks));S.doc.talks[id]={id,audio:0,...row};S.order.splice(S.order.indexOf(after)+1,0,id);box.carryMusic(before);},range=(id='a')=>S.doc.audioCues.bgm.find(g=>g.id===id).talkIds.join(' ');
write(6,5);write(7,6);assert.equal(range(),'3 4 5 6 7','written on behind the last line');
write(8,3);assert.equal(range(),'3 8 4 5 6 7','written in between');
write(9,2);assert.equal(range(),'3 8 4 5 6 7','written before the music starts');
write(10,7,{audio:8});assert.equal(range(),'3 8 4 5 6 7','a line that comes with other music');assert.equal(S.doc.talks[10].audio,8);delete S.doc.talks[10];S.order.pop();
write(11,7,{audio:9});assert.equal(range(),'3 8 4 5 6 7 11','a line that comes with a sound');
write(12,3,{audio:7});assert.equal(range(),'3 12 8 4 5 6 7 11','a copy of the line the music starts with');assert.equal(S.doc.talks[12].audio,0);
// The author let the music end before the story does: a line behind it stays without.
S.doc.audioCues.bgm[0].talkIds=[3,12];write(13,12);assert.equal(range(),'3 12');
S.doc.audioCues.bgm.push({id:'b',audioId:8,talkIds:[11]});write(14,11);write(15,14);assert.equal(range('b'),'11 14 15');assert.equal(range(),'3 12');
// Two pieces that follow each other: what is written between them belongs to neither.
S.doc.audioCues.bgm=[{id:'a',audioId:7,talkIds:S.order.slice(0,4)},{id:'b',audioId:8,talkIds:S.order.slice(4)}];const was=range();write(16,S.order[3]);assert.equal(range(),was);
// A dialogue outside the events.
box.externalSession={};S.event='all';external=[21,22];for(const id of external)S.doc.talks[id]={id,audio:0};S.order.push(...external);S.doc.audioCues.bgm=[{id:'x',audioId:7,talkIds:[21,22]}];external=[21,22,23];write(23,22);assert.equal(range('x'),'21 22 23');
console.log('MUSIC_RANGE_OK');
