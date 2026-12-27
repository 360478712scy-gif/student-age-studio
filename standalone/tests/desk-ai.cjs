'use strict';
// The assistant's window puts a conversation together from what it reads and what is pushed meanwhile: nothing twice,
// nothing missing, and a draft with its files stays where it is. The production script runs without a screen.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../desk-ai.js'),'utf8').replace('window.DeskAI = {','window.inside = { load, onEvent, send }; window.DeskAI = {');
const settle=()=>new Promise(setImmediate);
function open(reply){
  const asked=[],store={},window={STUDIO_CURRENT_PROJECT:()=>window.at,STUDIO_PROJECTS:()=>[{id:'m1'},{id:'m2'}],at:'m1',DeskMap:{sectionOf:()=>null,label:()=>''}};
  window.Desk={esc:String,ico:()=>'',toast(){},fail(e){throw e;},menu(){},ask(){},morph(){},key:k=>k,tableLabel:t=>t,state:{get:(k,v)=>v,set(){}},save:{dirty:()=>false},api:async(url,data)=>{asked.push([url,data]);return reply(url,data);}};
  vm.runInNewContext(source,{window,document:{hidden:false,querySelector:()=>null,querySelectorAll:()=>[]},sessionStorage:store,addEventListener(){},dispatchEvent(){},setInterval(){},setTimeout(){},clearTimeout(){},requestAnimationFrame(){},fetch:()=>new Promise(()=>{}),URL,URLSearchParams,TextDecoder,AbortController,Event,CustomEvent,console});
  const S=window.DeskAI.state;Object.assign(S,{ready:true,links:[{id:'l',name:'l',status:'ready',models:[{id:'m'}]}],settings:{last:{link:'l',model:'m'}}});
  window.inside.load(null);return{...window.inside,S,asked,window,store};
}
(async()=>{
  // Pushed again although it was read, pushed while it was being read, and a gap.
  let let_go,rows=[{k:'user',text:'写'},{k:'text',id:'t',text:'一二😀'}];
  const read=text=>({id:'a',running:true,items:[rows[0],{...rows[1],text}]});
  let w=open(url=>url==='assistant/session'?new Promise(ok=>{let_go=text=>ok(read(text));}):{});
  let loading=w.load('a');await settle();w.onEvent({s:'a',i:1,at:4,add:'三'});w.onEvent({s:'a',i:1,at:5,add:'四'});let_go('一二😀三');await loading;
  assert.equal(w.S.items[1].text,'一二😀三四');
  w.onEvent({s:'a',i:1,at:1,add:'二😀'});assert.equal(w.S.items[1].text,'一二😀三四','what is there already is not added again');
  w.onEvent({s:'a',i:1,at:5,add:'四五'});assert.equal(w.S.items[1].text,'一二😀三四五');
  w.onEvent({s:'a',i:1,at:20,add:'末'});await settle();let_go('一二😀三四五六');await settle();assert.equal(w.S.items[1].text,'一二😀三四五六','a gap is read again');
  // The conversation chosen last is the one that shows.
  const waiting={};w=open((url,data)=>url==='assistant/session'?new Promise(ok=>{waiting[data.id]=()=>ok({id:data.id,running:false,items:[{k:'user',text:data.id}]});}):{});
  const first=w.load('a'),second=w.load('b');await settle();waiting.b();await second;waiting.a();await first;assert.equal(w.S.sid,'b');
  // An answer that is over before the message is confirmed; a retry leaves the draft alone.
  let confirm;w=open((url,data)=>url==='assistant/send'?new Promise(ok=>{confirm=()=>ok({id:'n',running:true});}):{rows:[]});
  w.S.files=[{id:'f',name:'草稿.png',size:1}];w.S.text='写到一半';const sent=w.send('再来一次',true);await settle();
  w.onEvent({t:'state',s:'n',running:true});w.onEvent({s:'n',i:0,item:{k:'user',text:'再来一次'}});w.onEvent({s:'n',i:1,item:{k:'text',id:'x',text:'好'}});w.onEvent({s:'n',i:1,at:1,add:'的'});w.onEvent({t:'state',s:'n',running:false});confirm();await sent;
  assert.deepEqual([w.S.sid,w.S.running,w.S.items.map(i=>i.text).join()],['n',false,'再来一次,好的']);
  assert.deepEqual([w.S.text,w.S.files.length,w.asked.find(x=>x[0]==='assistant/send')[1].files.length,w.asked.find(x=>x[0]==='assistant/send')[1].again],['写到一半',1,0,true]);
  assert.deepEqual(JSON.parse(w.store['studio-ai-talk']),{m1:'n'});
  console.log('desk-ai: ok');
})().catch(e=>{console.error(e);process.exit(1);});
