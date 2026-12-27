'use strict';
const vm=require('node:vm'),assert=require('node:assert/strict');
const {app}=require('./app-parts.cjs');
const base=1000001000,rows=Object.fromEntries(Array.from({length:99},(_,i)=>[base+i+1,{id:base+i+1,audio:0}]));
const S={selected:base+1,order:Object.keys(rows).map(Number),doc:{talks:rows,audioCues:{bgm:[],sfx:{}}},audios:[{id:7,type:1},{id:8,type:2}]};
let notices=[],undo=[],scope=S.order;
const c={S,Set,Map,Number,Math,Date,JSON,$:()=>null,ids:v=>(v||[]).map(Number),visibleIds:()=>scope,toast:s=>notices.push(s),mutate:(_,fn)=>{undo.push(JSON.stringify(S.doc));fn();},warnAudioPlugin:()=>{}};
vm.createContext(c);
vm.runInContext(app('audioData','bgmDraft','preserveLegacyAudio','applyBgmDraft'),c);
// The page picks a first and a last line and hands over every line between them.
const range=(from,to,more={})=>{Object.assign(c.bgmDraft(),{ids:S.order.filter(id=>id>=base+from&&id<=base+to),start:base+from,end:base+to},more);c.applyBgmDraft();};
assert.equal(c.bgmDraft().ids.length,0);assert.equal(c.bgmDraft().track,0);assert.equal(c.bgmDraft().trackChosen,false);assert.equal(undo.length,0);
range(1,30,{track:7});assert.equal(S.doc.audioCues.bgm[0].talkIds.length,30);assert(Object.values(rows).every(r=>r.audio===0));
// A legacy unsaved range had written audio on every line. Shrinking clears it.
for(let i=11;i<=30;i++)rows[base+i].audio=7;
range(1,10);assert.equal(S.doc.audioCues.bgm[0].talkIds.length,10);assert(Object.values(rows).every(r=>r.audio===0));
range(1,99);assert.equal(S.doc.audioCues.bgm[0].talkIds.length,99);assert.equal(S.doc.audioCues.bgm.length,1);
Object.assign(c.bgmDraft(),{ids:[]});c.applyBgmDraft();assert.equal(S.doc.audioCues.bgm.length,0);
// The return of the season's music after the story is no piece: a range may cover its line.
rows[base+20].audio=-1;range(1,20,{track:7});assert.equal(rows[base+20].audio,-1);assert.equal(S.doc.audioCues.bgm[0].talkIds.length,20);rows[base+20].audio=0;Object.assign(c.bgmDraft(),{ids:[]});c.applyBgmDraft();assert.equal(S.doc.audioCues.bgm.length,0);
const before=JSON.stringify(S.doc);S.bgmDraft=null;Object.assign(c.bgmDraft(),{track:7,ids:[]});c.applyBgmDraft();assert.equal(JSON.stringify(S.doc),before);assert.match(notices.at(-1),/请先选择/);
S.order.push(1000002001);
// Editing a shared range through one event must preserve the other event.
S.doc.audioCues.bgm=[{id:'shared',audioId:7,talkIds:[base+1,1000002001],loop:true,volume:1}];S.bgmDraft=null;scope=[base+1];rows[1000002001]={id:1000002001,audio:7};
assert.equal(c.bgmDraft().ids.length,1);c.bgmDraft().track=0;c.applyBgmDraft();assert.equal(S.doc.audioCues.bgm.find(g=>g.id==='shared').talkIds[0],1000002001);assert.equal(rows[1000002001].audio,7);
console.log('BGM ranges: default, grow, shrink, clear, empty and shared ranges passed.');
// Starting a segmented preview must wait for the requested sentence, otherwise
// Player.select loads asynchronously and play() starts the previous scene/music.
(async()=>{
 let ready=false,resolve,started=0;const rows={},pending=new Promise(r=>resolve=r);
 const v={S:{doc:{talks:rows},selected:41,event:1,project:{id:'p'}},Remote:{info:()=>true,ready:()=>ready,ensure:()=>pending},storyPreviewOpenSequence:0,storyPreview:null,largeScene:null,talk:()=>null,toast:()=>started++,fail:e=>{throw e;}};
 vm.createContext(v);vm.runInContext(app('openStoryPreview','previewSwitch','startStoryPreview'),v);
 const opening=v.openStoryPreview();assert.equal(started,0);ready=true;resolve();await opening;assert.equal(started,1);
 ready=false;const second=v.openStoryPreview();v.S.selected=42;await second;assert.equal(started,1);
 console.log('Preview waits for its selected segmented sentence and ignores a stale opening.');
})().catch(e=>{console.error(e);process.exitCode=1;});
