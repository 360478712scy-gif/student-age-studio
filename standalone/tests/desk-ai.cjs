'use strict';
// The assistant's window puts a conversation together from what it reads and what is pushed meanwhile: nothing twice,
// nothing missing, and a draft with its files stays where it is. The production script runs without a screen.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../desk-ai.js'),'utf8').replace('window.DeskAI = {','window.inside = { load, onEvent, send, visit, take, op, told, later, side: () => { root = { querySelector: () => null }; side(); root = null; return window.html; } }; window.DeskAI = {');
const settle=()=>new Promise(setImmediate);
function open(reply){
  const asked=[],store={},window={STUDIO_CURRENT_PROJECT:()=>window.at,STUDIO_PROJECTS:()=>window.mods,mods:[{id:'m1',name:'天台'},{id:'m2',name:'晚自习'}],at:'m1',STUDIO_NAV:{openProject:async id=>{window.at=window.stays?window.at:id;}},DeskMap:{sectionOf:()=>null,label:()=>''}};
  window.Desk={esc:String,ico:()=>'',toast(){},fail(e){throw e;},menu(){},ask(){},morph:(_,html)=>{window.html=html;},key:k=>k,tableLabel:t=>t,state:{get:(k,v)=>v,set(){}},save:{dirty:()=>false},api:async(url,data)=>{asked.push([url,data]);return reply(url,data);}};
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
  // Earlier conversations: nothing is claimed to be missing before the answer has come, and those of other mods are named.
  const none='暂无历史对话',talk=(id,project,projectName)=>({id,project,projectName,title:'对话'+id,updated:1}),said=html=>[...html.matchAll(/<h4>([^<]*)<\/h4>|<span>([^<]*)<\/span>/g)].map(m=>m[1]||m[2]).slice(-3).join('、');
  w=open(()=>({}));w.S.ready=false;assert.ok(!w.side().includes(none));w.S.ready=true;assert.ok(w.side().includes(none));
  w.take({links:w.S.links,settings:{},keys:[],sessions:[talk('x','m2','晚自习')]});assert.ok(!w.side().includes(none));assert.equal(said(w.side()),'其他模组、对话x');
  w.S.sessions=[talk('y','m1','天台'),talk('x','m2','晚自习')];assert.equal(said(w.side()),'对话y、其他模组、对话x');
  // A folder that was renamed gives the mod another number: its conversations are known by the name. One without a mod can still be read.
  w.S.sessions=[talk('z','old','天台')];assert.ok(!w.side().includes('其他模组'));assert.equal(said(w.side()).split('、').at(-1),'对话z');
  // A conversation of another mod is continued in that mod, never while a different one is on the screen.
  w=open((url,data)=>url==='assistant/session'?{id:data.id,running:false,items:[]}:{});w.S.sessions=[talk('x','m2','晚自习'),talk('gone','m9','旧模组')];
  await w.visit('x');assert.deepEqual([w.window.at,JSON.parse(w.store['studio-ai-talk']).m2,w.S.sid],['m2','x',null],'the mod is opened first; the conversation follows as the one last seen there');
  w=open((url,data)=>url==='assistant/session'?{id:data.id,running:false,items:[]}:{});w.S.sessions=[talk('x','m2','晚自习'),talk('gone','m9','旧模组')];w.window.stays=true;
  await w.visit('x');assert.deepEqual([w.window.at,JSON.parse(w.store['studio-ai-talk']).m2,w.S.sid],['m1',undefined,null],'staying because of unsaved changes leaves everything as it was');
  await w.visit('gone');assert.deepEqual([w.window.at,w.S.sid],['m1','gone']);
  // A step says how many lines it has written, also when they came as a script. As long as that is not known it names no number.
  const add=(input,result)=>w.op({name:'add_lines',input,result})[1],ids=l=>JSON.stringify({saved:true,eventId:1,lineIds:l,now:[]}).replace(/([:,])/g,'$1 ');
  assert.deepEqual([add({script:'甲。\n乙。'}),add({script:'甲。\n乙。'},ids([11,12,13])),add({lines:[{},{}]}),add({move:[11]},ids([11]))],['添加对话','添加 3 句对话','添加 2 句对话','移动 1 句对话']);
  assert.deepEqual([[{}],'[{"title": "一瓶汽水"}]'].map(events=>w.op({name:'create_events',input:{events}})[1]),['新建 1 个事件','新建事件']);
  // Somebody has gone over an event by its pictures: the row leads to the event, and says line by line what was changed.
  const looks=(answer,input={event:'一桌人欠的'})=>{const i={k:'tool',name:'direct_event',ours:true,status:'ok',input,result:JSON.stringify(answer,null,1)+'\n<handbook>…</handbook>'};return [w.op(i)[1],w.op(i)[2][1],w.told(i)];};
  assert.deepEqual(looks({event:1849391,changed:2,done:['第 12 句“说\"好\"？”：薛诗蕾起身。','另有 1 处。'],left:['第 3 句“好”：两人重叠']}),['看画面排演出','1849391','第 12 句“说"好"？”：薛诗蕾起身。\n另有 1 处。\n\n仍需留意：\n第 3 句“好”：两人重叠']);
  assert.deepEqual(looks({event:1849391,changed:0},{event:1849391}),['看画面排演出',1849391,'画面与文字相符，没有改动。']);
  assert.equal(looks({event:1849391,changed:0,unmet:['第 3 句，主角坐下：这一句刚刚有修改，保持原样。']})[2],'提出的调整都没有执行。\n第 3 句，主角坐下：这一句刚刚有修改，保持原样。');
  // A call the tools have sent back is no fault of the author's, and says what it was for.
  assert.deepEqual([['尚未生成。请先按以下画风资料核对提示词。','read_first'],['尚未写入。剧情模式下，由你构思的剧情需要作者先同意。','not_agreed'],['参数 lines 应为数组。','bad_argument']].map(([error,code])=>w.told({ours:true,status:'bad',result:`{"error": "${error}", "code": "${code}"}`})),['已先向助手提供所需资料，由助手核对后重新提交。','剧情尚未确认，没有写入内容。','内容不完整或格式有误，已退回助手补正。']);
  // A card nobody waits for any more: the answer is kept with it, then the assistant is told in words the service knows.
  const late=async(card,v)=>{w=open(url=>url==='assistant/send'?{id:'n',running:true}:{});Object.assign(w.S,{sid:'n',items:[{k:'ask',id:'q',answer:'',...card}]});await w.later(w.S.items[0],v);return [w.S.items[0].answer,...w.asked.filter(x=>x[1]&&x[0]!=='assistant/stream').map(([url,d])=>[url.slice(10),d.value||d.text])];};
  assert.deepEqual(await late({form:'plan',kind:'方案',title:'面摊'},'yes'),['yes',['answer','yes'],['send','确认方案《面摊》，开始编写。']]);assert.deepEqual(await late({form:'plan',kind:'思路',title:'思路'},'yes'),['yes',['answer','yes'],['send','确认思路，开始拟定大纲。']]);
  assert.deepEqual(await late({form:'plan',kind:'方案',title:'面摊'},'短一点'),['短一点',['answer','短一点'],['send','对方案《面摊》的修改意见：短一点']]);assert.deepEqual(await late({form:'plan',kind:'方案',title:'面摊'},'no'),['no',['answer','no']]);
  console.log('desk-ai: ok');
})().catch(e=>{console.error(e);process.exit(1);});
