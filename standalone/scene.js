'use strict';

// Stateful scene reconstruction follows story links, never the editor's sorted list.
(() => {
const copy = value => JSON.parse(JSON.stringify(value));
const list = value => Array.isArray(value) ? value.map(Number).filter(Number.isFinite) : [];
const unique = values => [...new Set(values)];
const label = (doc,id) => doc.persons?.[id]?.name || (Number(id)===0?'主角':'人物 '+id);
const protagonistGender=doc=>Number(doc.protagonistGender)===2?2:1;
const portraitIdentity=(doc,id)=>Number(id)===0&&protagonistGender(doc)===2?'0-female':String(id);
// 3010、3011 本身没有效果，但写了它的人和写了别的动作的人一样参与明暗和排序
const supported = new Set([1001,1002,1003,2001,2002,3000,3001,3002,3003,3004,3005,3006,3007,3008,3009,3010,3011,3012,3013,3014]);

// Retained API for callers; native durations are authored data, never repaired.
function normalizeNativeMoves(talk){return talk;}
/* playing：按播放的规则来 ── 选项表里写了几个就是几个（包括“确定”），带小游戏的也照常出现，点了之后才停下 */
function routes(doc,talk,{allBranches=false,playing=false}={}) {
  if(!talk)return [];
  const result=[],all=playing?list(talk.option):[];
  if(talk.miniGame?.length&&!all.length)return [{id:null,label:'先进行小游戏（请在游戏内预演）',type:'external',available:false}];
  function add(target,text,type,conditional=false,reset=false,extra={},seen=new Set()){
    target=Number(target);if(seen.has(target))return;seen=new Set([...seen,target]);
    const all=Object.values(doc.branchFolders||{}),exit=all.find(f=>f.kind==='condition'&&Number(f.exitId)===target),end=all.some(f=>f.kind==='condition'&&Number(f.endId)===target);
    const completed=all.find(f=>f.kind==='condition'&&!list(f.baseNext).some(id=>id>0)&&(Number(f.endId)===target||(Number(f.exitId)===target&&f.continuation?.kind==='following')));
    const outer=completed&&all.find(f=>f.kind!=='condition'&&list(f.talkIds).at(-1)===Number(completed.parentTalkId)&&f.continuation?.kind==='event');
    if(outer){eventExit(outer.continuation.eventId,text,type,conditional);return;}
    if(end){target=0;}
    if(exit){
      if(exit.continuation?.kind==='event'){eventExit(exit.continuation.eventId,text,type,conditional);return;}
      const dest=list(doc.talks[target]?.nextTalk);if(dest.length){dest.forEach(id=>add(id,text,type,conditional,reset,extra,seen));return;}target=0;
    }
    if(target===0){result.push({id:null,label:text+' · 结束',type,conditional,end:true,available:true,...extra});return;}
    result.push({id:target,label:text,type,conditional,reset,available:!!doc.talks?.[target],...extra});
  }
  function exits(targets,text,type,conditional=false,reset=false,extra={}){const values=list(targets);if(!values.length)return;values.forEach((target,index)=>add(target,text+(values.length>1?(index===0?' · 男主角':index===1?' · 女主角':' · 保留的额外目标'):''),type,conditional||values.length>1,reset,{...extra,...(values.length>1?{gender:index===0?1:index===1?2:null,genderOnly:!conditional}: {})}));}
  function eventExit(eventId,text,type,conditional=false){const event=doc.events?.[eventId];if(event&&list(event.talkId).length)exits(event.talkId,text+' · 接续剧情「'+(event.title||'未命名剧情')+'」（预演）',type,conditional,true,{eventId:Number(eventId)});else result.push({id:null,label:text+' · 未载入后续剧情',available:false,type:'external',eventId:Number(eventId)});}
  const B=globalThis.StudentAgeBranches,options=playing?all:B?B.choices(talk):list(talk.option),queued=B?.queuedEvent(talk)||0;
  for(const id of options){const optionRouteStart=result.length;const option=doc.options?.[id]||(playing&&B?.ENDINGS?.has(id)?{id,content:'确定'}:null);if(!option){result.push({id:null,label:'外部选项 '+id,type:'external',available:false});continue;}
    if(playing&&(option.miniGame?.length||talk.miniGame?.length)){result.push({id:null,label:(option.content||'选择')+' · 先进行小游戏（游戏内预演）',type:'external',available:false,game:true,optionId:id,optionText:option.content||'未命名选择'});continue;}
    if(option.miniGame?.length){result.push({id:null,label:(option.content||'选择')+' · 先进行小游戏（游戏内预演）',type:'external',available:false});continue;}
    const managedFolder=doc.branchFolders?.[Number(talk.id)+':'+id];
    const managed=managedFolder?.continuation?.kind==='event'&&!list(managedFolder.talkIds).length&&Number(managedFolder.continuation.eventId)===Number(option.nextEvtId);
    function optionEvent(text){if(managed)eventExit(option.nextEvtId,text,'option',true);else result.push({id:null,label:text+' · 原版事件弹窗（游戏内预演）',type:'external',available:false,eventId:Number(option.nextEvtId)});}
    const check=!!option.check?.length,conditional=!!(check||option.precondition?.length),name=option.content||'未命名选择';
    if(list(option.talkId).length)exits(option.talkId,name+(check?' · 条件满足':''),'option',conditional);
    else if(option.nextEvtId)optionEvent(name);
    else if(B?.queuedEvent(option)||queued)eventExit(B?.queuedEvent(option)||queued,name,'option',conditional);
    else result.push({id:null,label:name+(check?' · 条件满足':'')+' · 结束',type:'option',available:true,end:true,conditional});
    if(check){const from=result.length;if(list(option.talkId2).length)exits(option.talkId2,name+' · 条件未满足','option',true);else if(option.nextEvtId)optionEvent(name+' · 条件未满足');else result.push({id:null,label:name+' · 条件未满足 · 结束',type:'option',available:true,end:true,conditional:true});for(const r of result.slice(from))r.failed=true;}
    for(const route of result.slice(optionRouteStart)){route.optionId=id;route.optionText=option.content||'未命名选择';}
  }
  const branches=Object.values(doc.branchFolders||{}).filter(f=>f.kind==='condition'&&Number(f.parentTalkId)===Number(talk.id)).sort((a,b)=>a.branchId-b.branchId);
  if(branches.length){
    let fallback=true;
    for(const f of branches){const check=doc.talks[f.routerId]?.check?.length;add(list(f.talkIds)[0]||f.exitId,'分支'+f.branchId+(check?' · 条件满足':' · 无限制'),'branch',!!check,false,{branchId:f.branchId});if(!check){fallback=false;if(!allBranches)break;}else if(Array.isArray(f.failureNext)){(list(f.failureNext).length?list(f.failureNext):[f.endId]).forEach(id=>add(id,'分支'+f.branchId+' · 判定失败','alternate',true,false,{branchId:f.branchId}));fallback=false;if(!allBranches)break;}}
    if(fallback){const next=list(branches[0].baseNext);(next.length?next:[branches[0].endId]).forEach(id=>add(id,'所有分支条件均不满足','alternate',true));}
    return result;
  }
  const conditional=!!talk.check?.length,normal=list(talk.nextTalk),alternate=list(talk.nextTalk2);
  if(conditional){const fallback=!alternate.length||alternate[0]===0?normal:alternate;normal.forEach((target,index)=>{const gender=normal.length>1?(index===0?' · 男主角':' · 女主角'):'';if(!target){add(0,'普通出口为空'+gender,'next',false);return;}add(target,'条件满足'+gender,'next',true,false,{gender:normal.length>1?index+1:null});const other=fallback.length>1?fallback[index]:fallback[0];add(other||0,'条件未满足'+(!alternate.length||alternate[0]===0?' · 沿用普通出口':'')+gender,'alternate',true,false,{gender:normal.length>1?index+1:null});});}
  else exits(normal,options.length?'不选选项，继续对话':'下一句','next',false);
  if(queued&&!options.length&&!conditional){result.length=0;eventExit(queued,'本句结束','event',false);}
  else if(!normal.some(id=>id>0)&&!alternate.some(id=>id>0)&&!options.length){
    const folder=Object.values(doc.branchFolders||{}).find(f=>list(f.talkIds).at(-1)===Number(talk.id)&&f.continuation?.kind==='event');
    if(folder){result.length=0;eventExit(folder.continuation.eventId,'对话夹结束','event',conditional);}
  }
  return result;
}
function pathTo(doc,target,roots,{authoring=false,authoringTalks=null}={}) {
  target=Number(target);
  // Playback follows active exits. Editing may still inspect an earlier route
  // hidden by an unconditional branch; only use its retained authoring links
  // after the active route fails, without changing any saved or playback edge.
  let authoringDoc=null;
  function links(talk,editing=false){
    const model=editing?authoringDoc:doc,result=routes(model,talk,{allBranches:editing});
    if(editing)for(const folder of Object.values(model.branchFolders||{})){
      if(folder.kind!=='condition'||Number(folder.parentTalkId)!==Number(talk.id))continue;
      for(const id of list(folder.baseNext))if(doc.talks?.[id]&&!result.some(r=>r.id===id))result.push({id,available:true});
    }
    return result;
  }
  function search(starts,editing=false){
    const queue=[],parents=new Map();
    for(const root of unique(list(starts)))if(doc.talks?.[root]){queue.push(root);parents.set(root,null);}
    for(let index=0;index<queue.length&&index<20000;index++){
      const id=queue[index];if(id===target){const path=[];for(let node=id;node!==null;node=parents.get(node))path.push(node);path.reverse();return {path,found:true};}
      for(const route of links(doc.talks[id],editing))if(route.id!==null&&route.available&&!parents.has(route.id)){parents.set(route.id,id);queue.push(route.id);}
    }
    return null;
  }
  const explicit=search(roots);if(explicit)return explicit;
  if(authoring&&window.StudentAgeBranches?.conditionKeys){
    const valid=window.StudentAgeBranches.conditionKeys(authoringTalks?{...doc,talks:authoringTalks}:doc,doc.branchFolders),folders=Object.fromEntries(Object.entries(doc.branchFolders||{}).filter(([key,f])=>f.kind!=='condition'||valid.has(key)));
    authoringDoc={...doc,branchFolders:folders};
    const retained=search(roots,true);if(retained)return {...retained,authoring:true};
  }
  // A new mod can contain a connected draft before an event entry is assigned.
  // Recover only real predecessors of this dialogue, never its sidebar neighbours.
  const incoming=new Map();
  for(const talk of Object.values(doc.talks||{}))for(const route of routes(doc,talk))if(route.id!==null&&route.available&&doc.talks[route.id]){
    if(!incoming.has(route.id))incoming.set(route.id,new Set());incoming.get(route.id).add(Number(talk.id));
  }
  const ancestors=[target],seen=new Set(ancestors),starts=[];
  for(let index=0;index<ancestors.length&&index<20000;index++){
    const id=ancestors[index],previous=incoming.get(id);
    if(!previous?.size)starts.push(id);
    else for(const parent of previous)if(!seen.has(parent)){seen.add(parent);ancestors.push(parent);}
  }
  const draft=search(starts);if(draft)return {...draft,inferred:true};
  return {path:doc.talks?.[target]?[target]:[],found:false};
}
function blank(reference=[2560,1440]) {return {background:0,cg:0,paperId:0,phone:null,phoneEvent:null,roles:{},roleCloths:{},motionStarts:{},talkId:null,speaker:'',speakerIds:[],speakerGender:0,highlightIds:[],content:'',warnings:[],motions:[],reference,trace:[],routeChoices:[],talkingAxis:2,useCloth:null,cells:[],spare:[],seats:{},cast:[],order:[],left:[]};}
// Match the native List<T>.Sort introsort, including its unstable equal-key
// ordering. JavaScript Array.sort is stable and produces different cast slots.
function nativeRoleOrder(input){
 const a=input.map(r=>r.slice()),cmp=(x,y)=>x[0]!==y[0]?0:x[1]>=1001&&x[1]<=1003?-1:y[1]>=1001&&y[1]<=1003?1:0;
 const swap=(i,j)=>{[a[i],a[j]]=[a[j],a[i]];},order=(i,j)=>{if(i!==j&&cmp(a[i],a[j])>0)swap(i,j);};
 function heap(lo,n){function down(i,count){const d=a[lo+i-1];while(i<=Math.floor(count/2)){let child=2*i;if(child<count&&cmp(a[lo+child-1],a[lo+child])<0)child++;if(cmp(d,a[lo+child-1])>=0)break;a[lo+i-1]=a[lo+child-1];i=child;}a[lo+i-1]=d;}
  for(let i=Math.floor(n/2);i>=1;i--)down(i,n);for(let i=n;i>1;i--){swap(lo,lo+i-1);down(1,i-1);}}
 function sort(lo,hi,depth){while(hi>lo){const n=hi-lo+1;if(n<=16){if(n===2){order(lo,hi);return;}if(n===3){order(lo,hi-1);order(lo,hi);order(hi-1,hi);return;}for(let i=lo;i<hi;i++){const t=a[i+1];let j=i;while(j>=lo&&cmp(t,a[j])<0){a[j+1]=a[j];j--;}a[j+1]=t;}return;}
  if(depth--===0){heap(lo,n);return;}const mid=lo+Math.floor((hi-lo)/2);order(lo,mid);order(lo,hi);order(mid,hi);const pivot=a[mid];swap(mid,hi-1);let left=lo,right=hi-1;while(left<right){while(left<hi&&cmp(a[++left],pivot)<0){}while(right>lo&&cmp(pivot,a[--right])<0){}if(left>=right)break;swap(left,right);}if(left!==hi-1)swap(left,hi-1);sort(left+1,hi,depth);hi=left-1;}}
 if(a.length>1)sort(0,a.length-1,2*(Math.floor(Math.log2(a.length))+1));return a;
}
// Forward Sequence evaluation follows the bundled DOTween implementation:
// stable insertion order, lazy start capture and whole-position writes, including
// overlapping tweens which can overwrite one another after a shorter one ends.
function nativePositionPlayer(track){
 const f=Math.fround,items=track.steps.map((s,index)=>({...s,index,at:f(s.at),duration:f(s.duration),end:f(s.at+s.duration),from:null})).sort((a,b)=>a.at-b.at||a.index-b.index);
 let point={x:f(track.start.x),y:f(track.start.y)},previous=-1;
 return {get point(){return {...point};},advance(time){const now=f(time);if(now<previous)throw Error('Position playback must advance forwards');
  for(const s of items){if(s.at>now||s.end<=previous)continue;
   if(s.set){point={x:f(s.x),y:f(s.y)};continue;}
   if(!s.from)s.from={...point};const p=now>=s.end?1:s.duration>0?Math.min(1,Math.max(0,f(f(now-s.at)/s.duration))):1;if(p===1){point={x:f(s.x),y:f(s.y)};continue;}
   const ease=f(f(-p)*f(p-2));point={x:f(s.from.x+f(f(s.x-s.from.x)*ease)),y:f(s.from.y+f(f(s.y-s.from.y)*ease))};
  }previous=now;return {...point};}};
}
function nativePositionFrames(track){
 const duration=Math.max(0,...track.steps.map(s=>s.at+s.duration)),player=nativePositionPlayer(track),frames=[];
 // Dense linear samples avoid substituting CSS ease-out for native OutQuad.
 // Cap sampling for long delays; retain all command boundaries independently.
 const count=Math.max(1,Math.min(7200,Math.ceil(duration*120))),times=new Set([0,duration]);
 for(let i=1;i<count;i++)times.add(i*duration/count);
 for(const s of track.steps){times.add(s.at);times.add(s.at+s.duration);}
 for(const time of [...times].sort((a,b)=>a-b))frames.push({time,...player.advance(time)});
 return {duration,frames};
}
function nativePositionEnd(track){
 const player=nativePositionPlayer(track);for(const time of [...new Set(track.steps.flatMap(s=>[s.at,s.at+s.duration]))].sort((a,b)=>a-b))player.advance(time);return player.point;
}
/* 立绘的明暗：说话的人正常，旁听的人压到三成，黑影全黑。原版从立绘此刻的颜色判断是否高亮，所以颜色要随人物记下来 */
const DIM=.3,toneOf=(role,lit=[])=>role.tone??(role.shadow?0:lit.includes(role.id)?1:DIM);
/* 用图片的人物明暗有 0.4 秒过渡，Live2D 人物立即变化 */
const flatFigure=(doc,role)=>!((role.grade===0?doc.persons?.[role.id]?.l2d:doc.persons?.[role.id]?.l2d2)||[]).some(v=>typeof v==='string'&&v.trim());
/* 人物的先后、站位、动作和明暗，照原版 NewTalkView 一步步执行（ShowCurTxt、PlayScreenEffect、CheckRoleAction、PlayRoleEffect）。
   cells、spare 是原版用字典记人物的枚举次序：离开的人空出的位置，后空的先用；seats 是左中右三处的位置表，走的时候没有释放的位置一直占着；
   cast 是人物建立的先后，决定 Live2D 人物的前后；left 是上一句退场的人，到下一句开始才真正拿掉。
   每个人：axis 现在的站位，home 要去的站位，layer 所在的层，nativeTarget* 要去的位置，x y depth 这一句结束时的位置 */
const POST={1:-800,3:0,2:800},MOVES=new Set([1001,1002,1003,2001,2002,3001,3002,3003,3004,3005,3007,3008,3009]);
/* 几个人的名字连成一句：A、B和C */
const together=names=>names.length<2?names[0]||'':names.slice(0,-1).join('、')+'和'+names.at(-1);
function apply(doc,prior,talk,grade=1,recordTrace=true) {
  if(globalThis.StudentAgeRemoteTalks?.nodeInfo(talk))talk=StudentAgeRemoteTalks.sceneRecord(talk);
  const state=copy({...prior,trace:[]}),half=(state.reference?.[0]||2560)/2;state.motions=[];state.positionTracks={};state.acts={};state.boxShakes=[];state.warnings=[];state.paperId=0;state.talkId=talk.id;state.grade=grade;state.trace=recordTrace?[...prior.trace,talk.id]:[];
  // NewTalkView 单独记着换过的服装（roleCloths），退场、换背景后再登场仍穿着：登场那一句换的都记；在台上换的，只有动态立绘的人物才记。
  // 没有记下的，每次登场都按背景重新决定
  state.roleCloths??={};state.cells??=[];state.spare??=[];state.seats??={};state.cast??=[];state.order??=[];
  const drop=id=>{const at=state.cells.indexOf(id);if(at>=0){state.cells[at]=null;state.spare.push(at);}state.cast=state.cast.filter(v=>v!==id);state.order=state.order.filter(v=>v!==id);delete state.roles[id];};
  for(const id of state.left||[])drop(id);state.left=[];
  for(const role of Object.values(state.roles)){if(!role.visible&&!role.away){drop(role.id);continue;}delete role.emoji;delete role.emojiMirror;if(!state.cells.includes(role.id))state.cells.push(role.id);if(!state.cast.includes(role.id))state.cast.push(role.id);}
  state.motionStarts=copy(state.roles);
  state.speakerIds=list(talk.roleIds).filter(id=>id>=0);state.speaker=talk.roleName||together(state.speakerIds.map(id=>label(doc,id)))||'旁白';state.content=talk.content||'';
  // 对话框的颜色只看单独说话的人物；主角、多人同时说话和旁白都用中性色。日志另按第一位说话人的性别
  const single=state.speakerIds.length===1&&state.speakerIds[0]!==0?doc.persons?.[state.speakerIds[0]]:null,first=state.speakerIds[0];
  state.speakerGender=single?(Number(single.gender)===2?2:1):0;
  state.logGender=first===undefined?0:first===0?protagonistGender(doc):[1,2].includes(Number(doc.persons?.[first]?.gender))?Number(doc.persons[first].gender):0;
  // NewTalkView.RefreshTalk -> OnBlackBg clears the previous cast before
  // applying this line's actions. bg=0/same background inherits; -2 retains
  // actors across a black transition. CG/comic mode bypasses this clear.
  const bg=Number(talk.bg)||0,changesScene=bg===-1||bg===-2||(bg!==prior.background&&!!doc.backgrounds?.[bg]),covered=!!(prior.cg||prior.nativeComic);
  // 第一次出现背景、黑场、换成同一张图时用黑幕，其余用圆点或菱形
  state.transition=!covered&&changesScene?{kind:!prior.background||bg<=0||backgroundPath(doc,{background:bg,roles:prior.roles,grade})===backgroundPath(doc,prior)?'wipe':'mosaic',from:prior.background,...(prior.talkId==null?{opening:true}:{})}:null;
  state.screen=window.StudentAgeScreenEffects?.state(prior.screen,talk,bg>0&&bg!==prior.background&&!!doc.backgrounds?.[bg]);state.cleared=changesScene&&bg!==-2&&!covered;
  if(state.cleared){Object.assign(state,{roles:{},motionStarts:{},cells:[],spare:[],seats:{},cast:[],order:[],talkingAxis:2});}
  // 通话中换了背景：另一半画面收起，通话还没有结束，之后登场的人都不显示，直到挂断
  if(state.phone&&bg>0&&changesScene)state.phone={...state.phone,hidden:true};
  if(bg>0&&doc.backgrounds?.[bg])state.background=bg;   // 编号不存在时不换，原来的画面和人物都留着
  // 服装在第一句有文字的话时定下来：那时有背景就看背景，没有就是平常的，之后不再跟着背景变（RefreshCloth）
  if(bg>=0&&!state.useCloth?.length){state.useCloth=list(doc.backgrounds?.[state.background]?.cloth);if(!state.useCloth.length)state.useCloth=[0];}
  // Character-page outfits are chosen by the map place where the player meets a character, never by a dialogue background:
  // in dialogue the game only follows explicit outfit changes and the event's own background rules, so the preview does too.
  const defaultCloth=id=>{if(state.roleCloths[id]!=null)return state.roleCloths[id];if(!state.useCloth?.length)state.useCloth=[0];const special=id===1?1:id===5?2:0;if(special&&doc.backgrounds?.[state.background])return list(doc.backgrounds[state.background].cloth)[special]||0;return state.useCloth[0]||0;};
  const screen=talk.screenEffect||[],effect=Number(screen[0])||0;
  // 插画和漫画没有收起就互相接着出现时，先出现过的那一层在下面，文字归刚出现的那一层
  const panel=[4015,4019].includes(effect)?'cg':effect===4016?'comic':'';if(panel){state.panel=panel;state.panels=unique([...(state.panels||[]),panel]);}
  if(effect===4015||effect===4019){state.cg=Number(screen[1]);state.cgMini=effect===4019;}else if(effect===4017){state.cg=0;state.cgMini=false;state.nativeComic=null;}
  else if(effect===4016)state.nativeComic={id:Number(screen[1]),page:Number(screen[2])||1};
  else if(effect===4007&&!(talk.roleIds||[]).length)state.warnings.push('本句没有说话人，原版不会启动电话。');
  else if(effect&&effect!==4007&&effect!==4008&&!window.StudentAgeScreenEffects?.known(effect))state.warnings.push('这段包含额外屏幕效果，最终效果请在游戏中确认。');
  if(talk.effect?.length||talk.effect2?.length||talk.miniGame?.length)state.warnings.push('此段的数值变化、奖励或小游戏交由游戏执行。');

  // ── 这一句有哪些人、各自要做什么 ──
  const ids=list(talk.roleIds),written=(talk.roles||[]).some(r=>Array.isArray(r)&&r.length),silent=!(ids.length&&(ids.length>1||ids[0]!==-1)),known=id=>id>=0&&!!doc.persons?.[id],here=new Set(Object.keys(state.roles).map(Number)),cells={};if(silent)state.talkingAxis=2;
  const defaultAxis=state.talkingAxis===3?1:state.talkingAxis%2+1,fresh=new Set();
  for(const role of Object.values(state.roles)){const sx=role.sx??(role.flip?-1:1)*role.scale;cells[role.id]={x:role.x,y:role.y,z:role.depth||0,sx,sy:role.sy??role.scale,alpha:role.alpha??1,tone:toneOf(role,prior.highlightIds)};role.nativeTargetX??=role.x;role.nativeTargetY??=role.y;role.nativeTargetZ??=role.depth||0;role.home??=role.axis;role.hl??=0;}
  const make=id=>{let role=state.roles[id];if(role||!known(id))return role||null;role=state.roles[id]={id,unborn:true,visible:false,x:0,y:0,depth:0,nativeTargetX:0,nativeTargetY:0,nativeTargetZ:0,axis:-1,home:defaultAxis,layer:1,face:0,cloth:defaultCloth(id),hair:0,scale:1,flip:false,shadow:false,hl:0,grade,entryTalkId:talk.id,entryImplicit:!written,entryBlock:null};
    fresh.add(id);if(state.spare.length)state.cells[state.spare.pop()]=id;else state.cells.push(id);return role;};
  const show=role=>{if(cells[role.id])return;cells[role.id]={x:-10000,y:0,z:-10*state.cast.length,sx:1,sy:1,alpha:0,tone:ids.includes(role.id)?role.shadow?0:1:DIM};state.cast.push(role.id);state.order=state.order.filter(v=>v!==role.id);state.order.push(role.id);};
  const inOrder=()=>state.cells.filter(id=>id!==null&&state.roles[id]).map(id=>state.roles[id]),lit=role=>cells[role.id].tone===(role.shadow?0:1);
  let talkers=silent?[]:ids.map(make).filter(Boolean);for(const role of talkers)role.hl=1;
  const actions=[],implicit=new Set(),auto=row=>{implicit.add(row);actions.push(row);};
  if(written){const entered=new Set();
    for(const row of nativeRoleOrder(talk.roles.filter(r=>Array.isArray(r)&&r.length))){const id=Number(row[0]),code=Number(row[1]||0);
      if(code===5001){state.paperId=Number(row[2])||0;continue;}
      if(!Number.isFinite(id)||id<0||Math.trunc(code/1000)===2&&!state.roles[id])continue;
      const role=make(id);if(!role)continue;
      if(code!==0&&!supported.has(code))state.warnings.push(label(doc,id)+' 有一个扩展动作（'+code+'），当前预览保留它但不模拟。');
      if(code>=1001&&code<=1003){entered.add(id);if(row.length>3)role.home=Math.trunc(Number(row[3])||0);}
      else if(!here.has(id)&&[3006,3007,3012,3013,3014].includes(code)){   // 刚建立的人物：换装、转身、黑影是登场前就定好的样子
        if(code===3006){role.cloth=Number(row[2])||0;state.roleCloths[id]=role.cloth;state.explicitCloths=unique([...(state.explicitCloths||[]),id]);}
        else if(code===3007){role.turn=0;}else if(code===3014)role.hair=Number(row[2])||0;else{role.shadow=code===3012;role.shade=true;}
        if(!entered.has(id)){entered.add(id);auto([id,1001]);}continue;
      }
      actions.push(row);
    }
  }else for(const id of ids)if(id!==-1&&!here.has(id)&&state.roles[id])auto([id,1001]);
  // Implicit rows are remembered together with the record they create: a scene change, an
  // exit or a branch reset deletes that record, so the editor must edit the entry that
  // still governs the staging on screen, never a superseded one from an earlier scene.
  if(!written){const block=ids.filter(id=>fresh.has(id)).map(id=>[id,1001,1,defaultAxis,0]);for(const id of fresh)state.roles[id].entryBlock=block;}
  const lights=new Set(list(talk.highlights));for(const [id,on]of Object.entries(talk.studioLighting||{}))if(on)lights.add(Number(id));else lights.delete(Number(id));
  for(const role of inOrder()){if(lights.has(role.id))role.hl=1;else if(cells[role.id]&&!role.hl&&lit(role))role.hl=!silent&&ids.includes(role.id)?1:-1;if(!actions.some(r=>Number(r[0])===role.id))actions.push([role.id]);show(role);}
  if(effect===4005)for(const role of inOrder())role.face=Number(screen[1])||0;

  // ── 电话 ── 对方站到主角的另一侧；本来就在场的，从现在的位置走过去
  if(effect===4007&&ids.length){
    const anchor=state.roles[list(talk.highlights).length?list(talk.highlights)[0]:0],side=anchor?anchor.home===1?2:anchor.home===2?1:anchor.axis===1?2:anchor.axis===2?1:2:2,remote=screen.slice(2).map(Number);
    if(!anchor)state.warnings.push(`通话开始时${list(talk.highlights).length?'设为高亮的人物':'主角'}不在场，游戏会停在这一句。请先安排登场，或在高亮中填写在场的人物。`);
    for(const id of [...ids,...list(talk.highlights)])if(state.roles[id])state.roles[id].call=1;
    for(const id of remote){const role=make(id);if(!role)continue;show(role);role.call=2;role.axis=-1;role.home=side;(state.callers??=[]).push(id);auto([id,1001]);}
    state.phone={left:Number(screen[1])||100,right:state.background||201011,caller:Number(screen[2])||0,remote:unique([...(prior.phone?.remote||[]),...remote]),local:unique([...(prior.phone?.local||[]),...list(talk.highlights),...ids].filter(id=>id>=0&&!remote.includes(id))),localRight:side===1};
  }
  if(effect===4008&&state.phone){state.phone=null;
    for(const id of state.callers||[]){const role=state.roles[id];if(!role)continue;if(talkers.includes(role)){talkers=[];state.talkingAxis=2;}for(let i=actions.length-1;i>=0;i--)if(Number(actions[i][0])===id)actions.splice(i,1);const seat=state.seats[role.axis]?.indexOf(id)??-1;if(seat>=0)state.seats[role.axis][seat]=-1;drop(id);delete state.motionStarts[id];}
    state.callers=[];for(const role of Object.values(state.roles)){delete role.call;role.away=false;}
  }
  // 名牌跟着说话的人走：取几位说话人的平均位置，左右各不超过 470；没有人说话时不变
  // 插画、漫画盖住对话框时名牌不动，收起的那一句也还没有动
  const plate=()=>{if(!talkers.length||covered||state.cg||state.nativeComic)return;state.talkingAxis=talkers[0].home;state.plateX=Math.max(-470,Math.min(470,talkers.reduce((n,r)=>n+r.nativeTargetX,0)/talkers.length));};plate();

  // ── 站位 ── 同一处来第二个人时向旁边错开；离得近的 Live2D 人物，后站过来的在前面
  function place(role,layer,out){
    const y=layer===-1?-850:0,cell=cells[role.id],from=role.axis,to=role.home,edge=s=>({x:s*(half+500*cell.sx),y,z}),row=state.seats[from];let z=cell.z;
    if(from!==-1&&row){const at=row.indexOf(role.id);if(at>=0)row[at]=-1;}
    if(to===-1)return edge(from===1?-1:1);if(out&&(to===1||to===2))return edge(to===1?-1:1);
    if(!(to in POST))state.warnings.push(label(doc,role.id)+' 的站位编号 '+to+' 无效，游戏会停在这一句。');
    const seats=state.seats[to]??=[];let n=seats.indexOf(-1);if(n<0){n=seats.length;seats.push(role.id);}else seats[n]=role.id;const x=(POST[to]??0)+(n===0?0:(n%2?-1:1)*Math.trunc((n+1)/2)*300);
    for(const id of state.cast){const other=state.roles[id];if(id===role.id||!other)continue;if(Math.abs(other.nativeTargetX-x)<=500&&other.nativeTargetZ<=z)z=other.nativeTargetZ-10;}return {x,y,z};
  }
  const ranks=[],starts={},inits={},gone=[],AT={1001:4,1002:4,1003:4,2001:3,2002:2,3001:3,3002:3,3003:3,3004:3,3005:2,3007:2,3008:3,3009:3};
  // 一条指令改了这个人的什么（CheckRoleAction）
  function check(role,code,row){
    const id=role.id,has=i=>row.length>i+2,p=i=>Number(row[i+2])||0,cell=cells[id];let dx=0,dy=0,grow=1,layer=role.layer;if(AT[code]&&row.length>AT[code])role.delay=Number(row[AT[code]])||0;
    if(code>=1001&&code<=1003){role.show=1;layer=has(0)?Math.trunc(p(0))||role.layer:1;
      if(code!==1001||has(0)){const axis=has(1)?Math.trunc(p(1)):0;role.home=axis||role.axis;if(code===1001){if(has(3))role.inAxis=Math.trunc(p(3));if(has(4))role.unrest=p(4);}}
      if(!implicit.has(row))Object.assign(role,{entryTalkId:talk.id,entryImplicit:false,entryBlock:null});}
    else if(code===2001){role.show=0;const axis=has(0)?Math.trunc(p(0)):0;role.home=axis&&axis!==role.axis?axis:-1;}
    else if(code===2002){role.show=0;role.home=-1;}
    else if(code===3000)role.face=Math.trunc(p(0));
    else if(code===3001){role.jump={count:Math.max(1,Math.trunc(p(0))||1),power:has(2)?Math.max(1,p(2)):1};role.hl=1;}
    else if(code===3002){role.tremble=true;role.unrest=has(0)?p(0):.4;role.hl=1;}
    // Native: 0 hides, anything else is 1.1×. The UP patch (plugin editing mode) multiplies by the parameter.
    else if(code===3003){const by=has(0)?Number(row[2]):NaN;grow=window.STUDIO_WORKSHOP_NAV?.pluginEditing?.()&&Number.isFinite(by)?Math.max(0,by):by===0?0:1.1;role.hl=1;}
    else if(code===3004||code===3008){if(code===3004)dx=p(0);else dy=p(0);if(has(2))role.unrest=p(2);if(code===3004&&has(3))role.moveTime=p(3);role.hl=1;}
    else if(code===3005){role.turn=.05;role.hl=1;}else if(code===3007)role.turn=0;
    else if(code===3006){const now=role.cloth;role.cloth=p(0);role.manualCloth=true;if(now!==role.cloth&&!flatFigure(doc,role))state.roleCloths[id]=role.cloth;state.explicitCloths=unique([...(state.explicitCloths||[]),id]);}
    else if(code===3014){role.hair=p(0);state.warnings.push(label(doc,id)+' 的发型变更仅在动态立绘中显示，静态立绘不含该发型。');}
    else if(code===3009)role.emoji=Math.trunc(p(0));
    else if(code===3012||code===3013){role.shadow=code===3012;role.shade=true;}
    if(role.axis!==role.home||role.layer!==layer){
      const to=place(role,layer,Math.trunc(code/1000)===2);role.nativeTargetX=to.x;role.nativeTargetY=to.y;role.nativeTargetZ=to.z;role.scale=layer===-1?2:1;   // 站位或层一变，缩放也回到这一层的原大小
      if(role.axis===-1){const side=code===1001?role.inAxis||role.home:3;inits[id]={x:side===1?-half-500*cell.sx:side===2?half+500*cell.sx:to.x,y:side===1||side===2?0:code===1003?to.y-(state.reference?.[1]||1440):to.y};}
      role.axis=role.home;role.layer=layer;
    }
    if(code===2002){role.nativeTargetX=cell.x;role.nativeTargetY=cell.y;role.nativeTargetZ=cell.z;}
    role.nativeTargetX+=dx;role.nativeTargetY+=dy;role.scale*=grow;
  }
  // ── 逐条执行 ── 每条都从此刻的真实状态出发，按各自的延迟排进这一句的时间线（PlayRoleEffect）
  for(const row of actions){const id=Number(row[0]),code=Number(row[1]||0),role=state.roles[id];if(!role)continue;
    if(state.phone&&!role.call){const {x,y,z,...rest}=cells[id];Object.assign(role,{x,y,depth:z,...rest,away:true,visible:false});continue;}role.away=false;   // 通话中，没有参与的人都不显示，也不执行动作
    const cell=cells[id],act=state.acts[id]??={start:{sx:cell.sx,sy:cell.sy,alpha:cell.alpha,bub:0},steps:[]},{steps}=act,track=state.positionTracks[id]??={start:{x:cell.x,y:cell.y},steps:[]};
    if(row.length>1)check(role,code,row);const at=Math.max(0,role.delay||0);role.delay=0;
    if(role.unborn){delete role.unborn;const from=inits[id]||{x:0,y:0};track.start={x:-10000,y:0};track.steps.push({set:true,at,duration:0,...from});state.motionStarts[id]=copy({...role,x:role.nativeTargetX,y:role.nativeTargetY,visible:false});if(!code)state.motions.push({id,code:1002,delay:at});}
    if(MOVES.has(code))state.motions.push({id,code,delay:at,...(code===3004||code===3008?{duration:code===3004&&role.moveTime>0?role.moveTime:.4}:code===3001?role.jump:code===3002?{duration:role.unrest}:{})});
    if(Math.abs(cell.x-role.nativeTargetX)>.01||Math.abs(cell.y-role.nativeTargetY)>.01||Math.abs(cell.z-role.nativeTargetZ)>.01){track.steps.push({at,duration:role.moveTime>0?role.moveTime:.4,x:role.nativeTargetX,y:role.nativeTargetY,z:role.nativeTargetZ,code});(starts[id]??=[]).push(at);role.moveTime=0;}
    if(role.turn!==undefined){const now=Math.abs(cell.sx)===Math.abs(cell.sy)?cell.sx:(cell.sx<0?-1:1)*cell.sy;steps.push({at,dur:role.turn,to:{sx:-now}});delete role.turn;}
    if(Math.abs(cell.sy-role.scale)>1e-6)steps.push({at,dur:.4,to:{sx:role.scale,sy:role.scale}});
    // 说话、设为高光的人亮起，其余亮着的人暗下去；跳动、抖动、移动、转身也会让人亮起。图片人物有 0.4 秒过渡，Live2D 人物立即变化
    if(role.hl<0&&lit(role)||role.hl>0&&!lit(role)||role.shade){
      if(role.shadow)cell.tone=0;else if(role.hl){const to=role.hl>0?1:DIM,flat=flatFigure(doc,role);cell.tone=flat?1+DIM-to:to;if(flat)steps.push({at,dur:.4,to:{tone:to}});}
    }
    role.hl=0;delete role.shade;
    if((role.show??1)!==cell.alpha)steps.push({at,dur:.15,ease:'linear',to:{alpha:role.show??1}});
    if(role.jump){steps.push({at,dur:.4,jump:role.jump});delete role.jump;}
    if(role.tremble){if(role.unrest>0){steps.push({at,dur:role.unrest,shake:100});if(talkers.includes(role))state.boxShakes.push({at,dur:role.unrest});}delete role.tremble;delete role.unrest;}
    if(role.emoji>=0){role.emojiFrom=cell.sx<0;steps.push({at,dur:.5,ease:'back',to:{bub:1}});}
    ranks.push([role.layer,lit(role),id]);if(code===2001||code===2002)gone.push(id);
  }
  // 前后遮挡：同层里亮着的在前；远处的层先画，特写最后画
  {let order=state.order,at=0;const layers=new Map();for(const [layer,on,id]of ranks){const row=layers.get(layer)||[];on?row.push(id):row.unshift(id);layers.set(layer,row);}
    for(const layer of [...layers.keys()].sort((a,b)=>b-a))for(const id of layers.get(layer)){order=order.filter(v=>v!==id);order.splice(Math.min(at++,order.length),0,id);}state.order=order;}
  plate();
  // 登场、移动附带的抖动在第一次移动开始时发作，不计入这一句的时间线；没有移动就留到下一次
  for(const [id,at]of Object.entries(starts)){const role=state.roles[id];if(!(role.unrest>0))continue;const from=Math.min(...at);state.acts[id].steps.push({at:from,dur:role.unrest,shake:100,after:true});if(talkers.includes(role))state.boxShakes.push({at:from,dur:role.unrest,after:true});delete role.unrest;}
  // ── 这一句结束时的样子 ──
  for(const [id,act]of Object.entries(state.acts)){const role=state.roles[id],cell=cells[id],track=state.positionTracks[id];if(!role)continue;act.start.tone=cell.tone;
    const end=act.steps.length?globalThis.window?.StudentAgeMotion?.end(act)||act.start:act.start;Object.assign(role,{sx:end.sx,sy:end.sy,alpha:end.alpha,tone:end.tone,flip:end.sx<0,visible:true,away:false});
    if(track.steps.length){const point=nativePositionEnd(track);role.x=point.x;role.y=point.y;const last=track.steps.filter(s=>!s.set).reduce((a,b)=>!a||b.at+b.duration>=a.at+a.duration?b:a,null);if(last)role.depth=last.z;}
    if(role.emoji>=0){role.emojiMirror=role.flip!==!!role.emojiFrom;role.emojiDelay=state.motions.filter(m=>m.id===role.id&&m.code===3009).at(-1)?.delay||0;for(const m of state.motions)if(m.id===role.id&&m.code===3009)m.duration=.5;}delete role.emojiFrom;
  }
  for(const id of unique(gone)){const role=state.roles[id];role.visible=false;state.left.push(id);if(talkers.includes(role)){talkers=[];state.talkingAxis=2;}}
  state.highlightIds=Object.values(state.roles).filter(r=>r.visible&&r.tone===(r.shadow?0:1)).map(r=>r.id);
  state.routeChoices=routes(doc,talk);state.warnings=unique(state.warnings);return state;
}
// “初始站位”只改决定当前画面站位的那一条登场：人物记录会因换场景、退场或分支复位而重建，
// 重建之前的登场指令对当前画面已经无效，改它只会让预览不动并连带改动上一幕。
function roleEntry(doc,state,roleId){
 roleId=Number(roleId);const role=state?.roles?.[roleId];if(!role?.visible)return null;
 const talk=doc.talks?.[role.entryTalkId];
 if(talk){
  const rows=talk.roles||[];
  if(!role.entryImplicit)for(let j=rows.length-1;j>=0;j--){const command=rows[j];if(Number(command[0])===roleId&&[1001,1002,1003].includes(Number(command[1])))return {roleId,talkId:talk.id,index:j,axis:Number(command[3])||role.axis};}
  return {roleId,talkId:talk.id,index:-1,axis:role.axis,layer:role.layer,implicit:role.entryBlock||null};
 }
 // Legacy snapshots lack provenance. Replay native transitions once to recover
 // the live entry; guessed background cutoffs lose boundary-line or CG entries.
 let scene=blank(state.reference);
 for(const id of state.trace||[]){const row=doc.talks?.[id];if(row)scene=apply(doc,scene,row,role.grade,false);}
 if(scene.roles[roleId]?.entryTalkId!=null)return roleEntry(doc,scene,roleId);
 return null;
}
// Adding the first action disables native speaker auto-entry. Materialize only
// the entries that were visible before this edit, without overriding explicit exits.
function preserveImplicitEntries(before,after,state){
 if(!before||!after||before.id!==after.id||before.roles?.length||!after.roles?.length)return false;
 const added=[];
 for(const id of list(before.roleIds)){
  if(!list(after.roleIds).includes(id))continue;
  const role=state?.roles?.[id];
  if(!role?.visible||!role.entryImplicit||Number(role.entryTalkId)!==Number(before.id))continue;
  if(after.roles.some(r=>Number(r[0])===id&&[1001,1002,1003,2001,2002].includes(Number(r[1]))))continue;
  added.push([id,1001,role.layer||1,role.axis||3,0]);
 }
 if(!added.length)return false;
 after.roles=[...added,...after.roles];return true;
}
function setRoleEntry(talk,entry,axis){
 axis=Number(axis);if(!talk||!entry||![1,2,3].includes(axis))return false;
 if(entry.index>=0){const command=(talk.roles||[])[entry.index];if(!command)return false;while(command.length<4)command.push(0);command[3]=axis;return true;}
 if(entry.implicit?.length){talk.roles=entry.implicit.map(command=>{const copy=command.slice();if(Number(copy[0])===Number(entry.roleId))copy[3]=axis;return copy;});return true;}
 if(!Array.isArray(talk.roles))talk.roles=[];talk.roles.unshift([Number(entry.roleId),1001,entry.layer||1,axis,0]);return true;
}
// Plan against the FINAL native action order: adding even one command can
// redistribute slots. Keep all existing actions/timing and compensate positions
// only when native ordering actually moves an unrelated actor.
function planSceneDrag(selected,before,roleId,target,evaluate){
 const commands=copy(selected.roles||[]),desired=new Map([[roleId,target]]);
 const visible=Object.values(before.roles).filter(r=>r.visible);
 // 每条动作都会按自己的延迟把人往当时的目标带一次，最后一段说了算。补上的移动要与最晚的一段同时结束，才不会被盖掉
 const slot={1001:4,1002:4,1003:4,3001:3,3002:3,3003:3,3004:3,3005:2,3007:2,3008:3,3009:3},late=row=>Math.max(0,Number(row[slot[Number(row[1])]])||0),length=row=>Number(row[1])===3004&&Number(row[5])>0?Number(row[5]):.4;
 function ensure(id){const mine=commands.filter(r=>Number(r[0])===id),done=Math.max(.4,...mine.map(r=>late(r)+length(r))),wait=Math.max(0,Math.round((done-.4)*1000)/1000);for(const code of [3004,3008])if(!mine.some(r=>Number(r[1])===code&&late(r)+length(r)>=done-1e-6))commands.push(code===3004?[id,code,0,wait,0,.4]:[id,code,0,wait,0]);}
 function adjust(state){const ordered=nativeRoleOrder(commands);for(const [id,want] of desired)for(const [axis,code]of [['x',3004],['y',3008]]){
   const delta=want[axis]-state.roles[id][axis];if(Math.abs(delta)<.01)continue;
   const first=ordered.filter(r=>Number(r[0])===id&&Number(r[1])===code).sort((a,b)=>late(b)+length(b)-late(a)-length(a))[0],key=JSON.stringify(first),row=commands.find(r=>JSON.stringify(r)===key);
   row[2]=Math.round(((Number(row[2])||0)+delta)*1000)/1000;
 }}
 ensure(roleId);
 for(let pass=0;pass<8;pass++){
   const state=evaluate(commands);let expanded=false;
   for(const role of visible){const actual=state.roles[role.id];if(!actual?.visible)throw Error('拖动会改变人物登场状态，已保留原位置。');
    if(role.id!==roleId&&!desired.has(role.id)&&(Math.abs(actual.x-role.x)>.01||Math.abs(actual.y-role.y)>.01)){
     // Reserve both axes for every actor once, so later corrections never change
     // the list length (and therefore never trigger another sorting boundary).
     for(const r of visible){desired.set(r.id,r.id===roleId?target:{x:r.x,y:r.y});ensure(r.id);}const groups=new Map();for(const row of commands){const key=Number(row[0]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(row);}commands.splice(0,commands.length,...[...groups.values()].flat());
     expanded=true;break;
    }
   }
   if(expanded)continue;
   if([...desired].every(([id,p])=>Math.abs(state.roles[id].x-p.x)<.05&&Math.abs(state.roles[id].y-p.y)<.05))return commands;
   adjust(state);
 }
 throw Error('当前动作组合无法安全调整位置，已保留原指令。');
}
/* 这一句的动作要多久（秒）：时间线里最晚结束的一段。登场、移动附带的抖动不拖住翻页 */
function castLength(state){let end=0;for(const t of Object.values(state?.positionTracks||{}))for(const s of t.steps)end=Math.max(end,s.at+s.duration);for(const a of Object.values(state?.acts||{}))for(const s of a.steps)if(!s.after)end=Math.max(end,(s.at||0)+(s.dur||0));return end;}
const diskStageCaches=new WeakMap();
/* 这一句有没有文字。没有文字的句子，游戏只执行效果就走下一句 */
const spoken=talk=>{const R=globalThis.StudentAgeRemoteTalks;if(typeof talk?.said==='boolean')return talk.said;return !talk||!('content' in talk)&&!R?.nodeInfo(talk)||(R?.nodeInfo(talk)?R.hasText(talk):!!String(talk.content??'').trim());};
/* 接续事件沿用同一个窗口（OnRefreshTalk）：背景、人物、换过的服装和插画都留着，只有事件的默认服装重新决定 */
const carried=(doc,state,route)=>{const event=doc.events?.[route.eventId];return {...state,useCloth:null,phoneEvent:event&&[70,71].includes(Number(event.type))?copy(event):null};};
function reconstruct(doc,target,options={}) {
  const remote=globalThis.StudentAgeRemoteTalks?.info(doc.talks),source=doc.talks;
  if(remote)doc={...doc,talks:StudentAgeRemoteTalks.sceneTable(doc.talks,target)};
  const roots=options.roots?.length?options.roots:Object.values(doc.events||{}).flatMap(e=>list(e.talkId));
  const route=options.trace?{found:true,...options.routeInfo,path:options.trace}:pathTo(doc,target,roots);
  // 每 64 句存一个中途的状态，路线不到 64 句时用不上，也就不必为核对它把人物、场景等整张表写成文字
  const long=remote&&route.path.length>=64,cacheKey=long?(globalThis.StudentAgeIndexedTalks?.stringify||JSON.stringify)([remote.graphVersion,options.grade,options.reference,options.roots,options.event,doc.protagonistGender,doc.persons,doc.faces,doc.backgrounds,doc.options,doc.branchFolders]):null;
  let state=blank(options.reference||[2560,1440]),trace=[],start=0;
  const event=options.event||Object.values(doc.events||{}).find(e=>list(e.talkId).includes(route.path[0]));
  if(event&&[70,71].includes(Number(event.type)))state.phoneEvent=copy(event);
  let cache=long?diskStageCaches.get(source):null;
  if(long&&cache?.key!==cacheKey){cache={key:cacheKey,path:[],points:[],bytes:0};diskStageCaches.set(source,cache);}
  if(cache){let common=0;while(common<Math.min(cache.path.length,route.path.length)&&cache.path[common]===route.path[common])common++;const checkpoint=cache.points.filter(p=>p.index<=common&&p.index<route.path.length).at(-1);if(checkpoint){start=checkpoint.index;state=copy(checkpoint.state);trace=checkpoint.trace.slice();}cache.points=cache.points.filter(p=>p.index<=start);cache.bytes=cache.points.reduce((n,p)=>n+p.bytes,0);cache.path=route.path.slice();}
  for(let index=start;index<route.path.length;index++){const id=route.path[index],talk=doc.talks?.[id];if(talk){const next=state.talkId!==null&&routes(doc,doc.talks[state.talkId]).find(r=>r.id===Number(id)&&r.reset);if(next)state=carried(doc,state,next);if(index<route.path.length-1&&!spoken(talk))state={...state,talkId:talk.id,content:''};else state=apply(doc,state,talk,options.grade??1,false);trace.push(talk.id);}
    if(cache&&(index+1)%64===0){const point={index:index+1,state:copy(state),trace:trace.slice()};point.state.content='';point.bytes=JSON.stringify(point).length*2;cache.points.push(point);cache.bytes+=point.bytes;while(cache.points.length>64||cache.bytes>4*1024*1024){const old=cache.points.shift();cache.bytes-=old.bytes;}}
  }
  state.trace=trace;state.routeInfo={found:route.found,...(route.inferred?{inferred:true}:{}),...(route.authoring?{authoring:true}:{})};
  if(route.authoring)state.warnings.push('当前句被前面的分支绕过，编辑画面按保留的原路线还原；实际播放仍按分支条件进行。');
  if(route.inferred)state.warnings.push('这段尚未设置事件入口，按已连接的前后对话还原。');
  if(state.talkId!==null&&!spoken(doc.talks?.[state.talkId]))state.warnings.push('本句没有文字，播放时将直接跳过，背景、登场与屏幕效果均不执行。');
  if(!route.found&&state.talkId!==null)state.warnings.push('找不到通向这句的事件入口。这里只能从这句开始还原，前一幕状态未知。');
  if(!options.trace&&route.path.some((id,index)=>index<route.path.length-1&&routes(doc,doc.talks[id]).filter(r=>r.available).length>1))state.warnings.push('这句之前有分支；当前按可到达的路线还原。播放时可选择另一条路线。');
  return state;
}
/* 没有动态的立绘换装后用另一张图：原来的文件名加上服装的名字，只限服装表里列出的人物，模组自己的图不加（CfgExtension.GetRoleUrlName）。
   服装表里的一行 { name, roles } 由 app.js 提供（clothOf） */
const dressedName=(role,url)=>{const cloth=window.StudentAgeScene.clothOf(role.cloth);return url&&!url.startsWith('Mods')&&cloth?.name&&list(cloth.roles).includes(Number(role.id))?url+'_'+cloth.name:null;};
function portraitSource(doc,role) {
  const person=doc.persons?.[role.id];if(!person)return {path:null,exact:false,missing:false};
  const index=Number(role.id)===0?protagonistGender(doc)-1:0;
  const young=(role.grade===0&&person.url?.length)||(role.grade===1&&!person.url2?.length);
  const face=doc.faces?.[role.id*1000+role.cloth*100+role.face],base=doc.faces?.[role.id*1000+role.cloth*100];
  // Match RoleMgr.GetExpressionIcon exactly: an existing row with an empty
  // grade image goes straight to PersonCfg. Its missing-row fallback uses
  // the opposite grade field; do not silently substitute a different image.
  const exact=face&&(young?face.icon_xx:face.icon),expression=face?exact:base&&(young?base.icon:base.icon_xx);
  const models=role.grade===0?person.l2d:person.l2d2,hasModel=!!models?.some(value=>typeof value==='string'&&value.trim());
  const plain=(young?person.url?.[index]:person.url2?.[index])||null;
  return {path:expression||plain,dressed:hasModel||expression?null:dressedName(role,plain),exact:!!exact,hasModel,missing:!hasModel&&!exact&&(!!face||!!base||role.face!==0)};
}
function portraitCandidates(doc,role) {
  const person=doc.persons?.[role.id];if(!person)return [];
  const source=portraitSource(doc,role),image=source.path;
  if(!source.hasModel)return unique([source.dressed,image].filter(Boolean));
  const cache=`portrait-cache/${portraitIdentity(doc,role.id)}-${role.grade}-${role.cloth}-${role.face}.png`;
  return unique(image&&/^(Mods|Textures|StudentAgeStudio)[\\/]/i.test(image)?[image,cache]:[cache,`portrait-cache/${portraitIdentity(doc,role.id)}-${role.grade}-${role.cloth}-0.png`,...(image?[image]:[])]);
}
function backgroundPath(doc,state) {
  const bg=doc.backgrounds?.[state.background];if(!bg)return null;
  // 台上没有人时按这一段剧情的学段
  const grade=Object.values(state.roles).find(r=>r.visible)?.grade??state.grade??1;
  return grade>0&&bg.gaozhongUrl&&doc.backgrounds[bg.gaozhongUrl]?.url||bg.url;
}

// Original Cell_NewTalkRoleItem uses a bottom-centred actor origin; artwork
// retains its own model/image pivot and PersonCfg transform in canvas units.
// Native bubble resources are shared; every renderer waiting for them is notified.
const bubbleAssetStates=new Map();
function bubbleAssets(urls,onReady){
 let state=bubbleAssetStates.get(urls.manifest);
 if(!state){state={manifest:null,image:'',emoji:'',failed:false,listeners:new Set(),pending:false,retryAt:0};bubbleAssetStates.set(urls.manifest,state);}
 if(onReady&&!state.manifest)state.listeners.add(onReady);
 if(!state.manifest&&!state.pending&&Date.now()>=state.retryAt){state.pending=true;
  fetch(urls.manifest,{headers:urls.headers||{}}).then(r=>r.ok?r.json():Promise.reject(new Error(String(r.status)))).then(async manifest=>{
   const image=urls.resource('bubble.png'),emoji=urls.resource('emoji.png');
   await Promise.all([image,emoji].map(src=>new Promise((resolve,reject)=>{const img=new Image();img.onload=resolve;img.onerror=reject;img.src=src;})));
   state.manifest=manifest;state.image=image;state.emoji=emoji;state.failed=false;
  }).catch(()=>{state.failed=true;state.retryAt=Date.now()+3000;}).finally(()=>{state.pending=false;for(const fn of state.listeners)fn();state.listeners.clear();});
 }
 return state;
}
// A closed preview must not be retained by an unfinished/failed shared request.
function releaseBubbleAssets(onReady){if(onReady)for(const state of bubbleAssetStates.values())state.listeners.delete(onReady);}
// CfgExtension.GetBubblePos + TalkRoleItem.SetData; missing female slot is 1080, not the male slot.
function bubbleY(person,grade,female){
 if(!person.bubbleParm?.length&&!person.bubbleParm2?.length)return 1150;
 let p=grade===0?person.bubbleParm:(person.bubbleParm2?.length?person.bubbleParm2:person.bubbleParm);
 if(grade===0){if(person.url?.length)p=person.bubbleParm;else if(person.url2?.length)p=person.bubbleParm2;}
 else if(person.url2?.length)p=person.bubbleParm2;else if(person.url?.length)p=person.bubbleParm;
 return Number.isFinite(p?.[female?1:0])?p[female?1:0]:1080;
}
function bubbleGlyph(manifest,index){
 const e=manifest.emoji,c=e?.characters?.[index],g=e?.glyphs?.find(g=>g.m_Index===c?.m_GlyphIndex);if(!g)return null;
 const f=e.fontFace,s=e.spriteFace,fontScale=e.fontSize/f.m_PointSize*f.m_Scale,metrics=g.m_Metrics;
 const scale=c.m_Scale*g.m_Scale*(s.m_PointSize>0?e.fontSize/s.m_PointSize*s.m_Scale:f.m_AscentLine/metrics.m_Height*fontScale);
 return {rect:g.m_GlyphRect,scale,width:metrics.m_Width*scale,height:metrics.m_Height*scale,advance:metrics.m_HorizontalAdvance*scale,bearingX:metrics.m_HorizontalBearingX*scale,bottom:(metrics.m_HorizontalBearingY-metrics.m_Height)*scale,ascender:s.m_PointSize>0?s.m_AscentLine*scale:f.m_AscentLine*fontScale,descender:s.m_PointSize>0?s.m_DescentLine*scale:f.m_DescentLine*fontScale};
}
// TalkRoleItem.OnCellCreate selects NativeSize. Use original texture metadata,
// because cached preview pixels may be smaller than the native sprite.
// SetPosY operates on anchoredPosition; icon_role anchors at the centre of a
// 100-unit cell with bottom pivot, so both portrait and bubble gain 50 units.
const portraitFrames=new Map(),portraitSizes=new Map();
function staticPortraitSize(img,path=''){return portraitSizes.get(path)||[img?.naturalWidth||1,img?.naturalHeight||1];}
// A cached portrait path names the exact identity/grade/cloth it was rendered
// for. While a replacement (new cloth, grade or gender) is still rendering, the
// retained image must keep the geometry of the set it belongs to.
function portraitCacheKey(path){const m=/^portrait-cache\/((?:[0-9]+|0-female))-([0-9]+)-([0-9]+)-([0-9]+)\.png$/.exec(path||'');return m?{identity:m[1],grade:Number(m[2]),cloth:Number(m[3]),face:Number(m[4]),female:m[1]==='0-female',key:`${m[1]}-${m[2]}-${m[3]}`}:null;}
function portraitBox(doc,role,img,path=''){
  const person=doc.persons?.[role.id]||{},cached=portraitCacheKey(path);
  const female=cached?cached.female:Number(role.id)===0&&protagonistGender(doc)===2;
  const grade=cached?cached.grade:role.grade;
  const frame=portraitFrames.get(cached?cached.key:`${portraitIdentity(doc,role.id)}-${role.grade}-${role.cloth}`);
  const models=grade===0?person.l2d:person.l2d2;
  const params=(grade===0?person.l2dParm:person.l2dParm2)?.[female?1:0];
  const bounds=frame?.bounds;
  if(cached&&models?.length&&Array.isArray(params)&&Array.isArray(bounds)&&bounds.length===4&&bounds.every(Number.isFinite)&&bounds[2]>0&&bounds[3]>0){
    const scale=Number(params[0]),flip=Number(params[3])===1?-1:1;
    if(Number.isFinite(scale)&&scale>0)return {x:flip*((Number(params[1])||0)+(bounds[0]+bounds[2]/2)*scale),bottom:(Number(params[2])||0)+bounds[1]*scale,width:bounds[2]*scale,height:bounds[3]*scale,flip};
  }
  if(img?.naturalWidth&&!cached){
    const young=role.grade===0?person.url?.length:!person.url2?.length;
    const values=(young?person.urlParm:person.urlParm2)||[],offset=female&&values.length>=6?3:0;
    const scale=Number.isFinite(Number(values[offset+2]))?Number(values[offset+2]):1;
    const [width,height]=staticPortraitSize(img,path);
    return {x:Number(values[offset])||0,bottom:50+(Number(values[offset+1])||0)-height*scale/2,width:width*scale,height:height*scale,flip:1};
  }
  // Only while a model's geometry is being read, retain the previous fallback.
  const height=1152,width=img?.naturalWidth?height*img.naturalWidth/img.naturalHeight:500;
  return {x:0,bottom:0,width,height,flip:1,fallback:true};
}

/* 换上图片。动态立绘的画布留在原处，不跟着换 */
const hang=(parent,...nodes)=>{for(const n of [...parent.childNodes])if(!n.classList?.contains('scene-live'))n.remove();parent.prepend(...nodes);};
const OUT_QUAD='cubic-bezier(.333333,.666667,.666667,1)',SMOOTH='cubic-bezier(.333333,0,.666667,1)';
/* Live2D 人物待机时的呼吸：上身起伏多少（画面单位），取自各模型；没有列出的用中间值 */
const BREATH={boy:3.2,boy2:6.3,girl:5.9,girl2:12.7,xiaochen2:16,xiaocheng:11.4,xiaocheng2:24.5,xiaochun:6.4,xiaochun2:5.4,xiaojie:8,xiaojie2:14,xiaojun:10.8,xiaojun2:8.8,xiaolei:5,xiaolei2:5.2,xiaolin:4.8,xiaolin2:17.4,xiaomeng:3.6,xiaomeng2:10.3,xiaoxie2:7.8,xiaoya:5.2,xiaoya2:7.4};
const SANS="'StudentAge sans','Source Han Sans CN','Source Han Sans SC',sans-serif",SERIF="'StudentAge serif','Source Han Serif CN','Source Han Serif SC',serif",BOLD="'StudentAge CG body','StudentAge serif','Source Han Serif CN',serif";
/* 三种文字框：普通对话、CG、漫画。首行基线从各自的框顶算起 */
const TEXT={talk:{font:SANS,weight:500,size:40,width:1260,lines:3,gap:.8,top:95.2},cg:{font:BOLD,weight:400,size:50,width:2360,lines:0,gap:.437,top:0,align:'center',middle:{centre:421.6}},comic:{font:BOLD,weight:400,size:50,width:2560,lines:0,gap:.437,top:0,align:'center',middle:{centre:79},auto:{over:2500,height:115,min:18}}};
class Renderer {
  constructor(container,options={}){
    this.container=container;this.options=options;this.actors=new Map();this.assetWarnings=new Map();this.drag=null;this.state=null;this.imageLoads=new WeakMap();this.assetEpoch=0;this.pendingDraw=null;this.drawVersion=0;this.leaving=new Map();this.listeners=[];this.disposed=false;this.size={width:0,height:0};
    container.classList.add('story-scene');container.innerHTML='<div class="scene-view"><div class="scene-backdrop"></div><div class="scene-phone-backdrop" hidden></div><div class="scene-phone-divider" hidden></div><div class="scene-background-label"></div><div class="scene-actors"></div><div class="scene-cg-layer" hidden><div class="cg-pic"></div></div><div class="scene-comic" hidden></div><div class="scene-empty-cast">当前无登场人物</div><div class="scene-dialogue"><button type="button" class="scene-speaker-name" data-scene-choose-speaker><strong></strong></button><p></p><i class="scene-plane" hidden></i><textarea class="scene-dialogue-content" data-edit="content" aria-label="当前对话内容" placeholder="在这里输入对话…" rows="3" hidden></textarea></div><div class="scene-route-overlay" hidden></div><div class="scene-guides"><span>左侧</span><span>中间</span><span>右侧</span></div><div class="scene-paper-overlay" hidden><canvas aria-label="纸条"></canvas></div></div>';
    this.view=container.firstElementChild;this.actorLayer=container.querySelector('.scene-actors');
    this.resizeObserver=new ResizeObserver(()=>{const before=this.size.width;this.measure();this.steady=true;if(this.state&&this.size.width!==before)for(const [id,node] of [...this.actors,...this.leaving]){const role=this.state.roles[id];if(role)this.position(node,role,this.state.reference);}});this.resizeObserver.observe(container);
    this.dialogue=container.querySelector('.scene-dialogue');this.dialogueInput=this.dialogue.querySelector('textarea');this.speakerButton=this.dialogue.querySelector('.scene-speaker-name');this.plane=this.dialogue.querySelector('.scene-plane');this.paragraph=this.dialogue.querySelector('p');
    if(container.id==='large-scene')this.dialogueInput.id='scene-dialogue-content';
    // Content writes belong to the application's delegated input listener. The
    // renderer keeps these nodes stable, including while IME text is composing.
    this.dialogueInput.addEventListener('input',()=>this.seatComic());
    this.dialogueInput.addEventListener('compositionstart',()=>{this.dialogueComposing=true;});
    this.dialogueInput.addEventListener('compositionend',()=>{this.dialogueComposing=false;});
    this.speakerButton.addEventListener('click',event=>{if(this.dialogueEditable)this.options.onChooseSpeaker?.(event);});
    const listen=(target,type,handler)=>{target.addEventListener(type,handler);this.listeners.push(()=>target.removeEventListener(type,handler));};
    listen(container,'pointerdown',e=>this.pointerDown(e));
    listen(window,'pointermove',e=>this.pointerMove(e));listen(window,'pointerup',e=>this.pointerUp(e));
    listen(window,'pointercancel',e=>{if(this.drag?.pointer===e.pointerId&&!this.drag.node.hasPointerCapture?.(e.pointerId))this.cancelDrag();});
    listen(window,'lostpointercapture',e=>{if(this.drag?.pointer===e.pointerId&&!this.drag.node.hasPointerCapture?.(e.pointerId))this.cancelDrag();});
    listen(window,'blur',()=>this.cancelDrag());listen(window,'resize',()=>this.cancelDrag());
    listen(document,'visibilitychange',()=>{if(document.hidden)this.cancelDrag();});
    listen(container,'contextmenu',e=>this.contextMenu(e));
    // 游戏字体读好之后，字宽变了，按新的重新排一次
    if(document.fonts)listen(document.fonts,'loadingdone',()=>{window.StudentAgePreviewText?.measure.clear();this.block?.again();this.seatPlane();});
  }
  image(parent,paths,className,alt,onFailure,onSuccess,canInstall){
    const previous=parent.querySelector('img'),keep=!!(previous?.complete&&previous.naturalWidth>0);
    const epoch=this.assetEpoch,img=document.createElement('img'),load={img};this.imageLoads.set(parent,load);
    const current=()=>!this.disposed&&this.imageLoads.get(parent)===load;
    const failure=()=>{if(!current())return;const retained=keep&&parent.classList.contains('scene-actor-art');if(!retained)hang(parent);parent.classList.add('asset-missing');onFailure?.(retained);};
    if(!paths.length){failure();return;}
    const firstUrl=this.options.assetUrl(paths[0]);
    if(keep&&previous.dataset.sceneAssetEpoch===String(epoch)&&previous.src===new URL(firstUrl,document.baseURI).href){load.install=()=>{if(!current()||canInstall&&!canInstall(previous,paths[0]))return;load.install=null;previous.dataset.scenePath=paths[0];parent.classList.remove('asset-missing');onSuccess?.(paths[0]);};load.install();return;}
    img.dataset.sceneAssetEpoch=String(epoch);img.className=className;img.alt=alt;img.draggable=false;let index=0;
    // Keep the last decoded portrait until the replacement is ready. Late callbacks
    // from superseded face/cache requests must never clear the current image.
    img.onload=async()=>{if(!current())return;try{await img.decode?.();}catch{if(!img.naturalWidth){img.onerror();return;}}if(!current())return;
      img.dataset.scenePath=paths[index];
      // A bitmap may finish before its native bounds. Keep the previous image
      // until both are ready, then install and position in the same task.
      load.install=()=>{if(!current()||canInstall&&!canInstall(img,paths[index]))return;load.install=null;hang(parent,img);parent.classList.remove('asset-missing');onSuccess?.(paths[index]);};load.install();
    };
    img.onerror=()=>{if(!current())return;if(++index<paths.length)img.src=this.options.assetUrl(paths[index]);else failure();};img.src=firstUrl;
  }


  draw(doc,state,{edit=false,animate=false,fromState=null,textEffects=!edit}={}) {
    if(this.disposed)return;
    if(this.doc&&this.doc!==doc)this.invalidateAssets(true);
    if(this.drag){const role=state.roles[this.drag.role.id];
      if(doc===this.doc&&state.talkId===this.drag.talkId&&edit&&role?.visible&&['x','y','scale'].every(key=>role[key]===this.drag.role[key])){this.pendingDraw={doc,state,options:{edit,animate}};return;}
      this.cancelDrag(false);
    }
    this.pendingDraw=null;this.drawVersion++;this.doc=doc;const previous=fromState||this.state;this.state=state;this.edit=edit;this.drawOptions={edit,animate};if(!this.steady||!this.size.width||!this.size.height)this.measure();else this.scale();
    for(const id of [...this.leaving.keys()])if(!animate||state.roles[id]?.visible||previous?.talkId!==state.talkId)this.dismiss(id);
    this.container.classList.toggle('scene-editing',edit);this.container.classList.toggle('scene-playing',animate);
    this.view.querySelector('.scene-guides').hidden=!edit||!!state.phone;
    this.drawPlace(doc,state,previous,animate);const cast=this.drawCast(doc,state,previous,animate);
    this.view.querySelector('.scene-empty-cast').hidden=cast>0||!!state.cg||!!state.nativeComic;
    this.drawDialogue(state,edit,textEffects);this.drawPaper(state,doc);window.StudentAgeScreenEffects?.draw(this,doc,state,animate);
    if(animate)for(const s of state.boxShakes||[])this.rock(s);window.StudentAgeLive?.plan(this);
    this.options.onAssetStatus?.([...this.assetWarnings.values()]);this.options.onStatus?.(state);return state;
  }
  /* 背景、电话的另一半画面、CG 和漫画 */
  drawPlace(doc,state,previous,animate){
    const find=s=>this.view.querySelector(s),bgPath=backgroundPath(doc,state),backdrop=find('.scene-backdrop'),bgLabel=find('.scene-background-label'),effect=Number(state.screen?.command?.[0])||0;
    if(bgPath!==this.background){this.background=bgPath;bgLabel.textContent='';this.image(backdrop,bgPath?[bgPath]:[],'',doc.backgrounds?.[state.background]?.name||'背景',()=>{bgLabel.textContent=state.background?(doc.backgrounds?.[state.background]?.name||'场景')+' · 素材尚未导出':'未设置场景背景';});}
    const call=state.phone?.hidden?null:state.phone,was=this.phoneSide,phone=find('.scene-phone-backdrop'),line=find('.scene-phone-divider');this.container.classList.toggle('scene-phone',!!call);
    const shut={left:'inset(0 100% 0 0)',right:'inset(0 0 0 100%)'},open={left:'inset(0 50% 0 0)',right:'inset(0 0 0 50%)'},edge={left:'calc(-1280px * var(--game-ui-scale))',right:'calc(1280px * var(--game-ui-scale))'};
    if(call){
      const side=call.localRight===false?'right':'left',path=backgroundPath(doc,{...state,background:call.left});this.phoneLeave?.cancel();this.phoneLeave=null;phone.hidden=line.hidden=false;phone.style.clipPath=open[side];if(path!==this.phoneBackground){this.phoneBackground=path;this.image(phone,path?[path]:[],'','通话对象的场景');}
      if(animate&&!was){phone.animate([{clipPath:shut[side]},{clipPath:open[side]}],{duration:400,easing:OUT_QUAD});line.animate([{translate:edge[side]},{translate:'0'}],{duration:400,easing:OUT_QUAD});}this.phoneSide=side;
    }else if(was){
      this.phoneSide=null;if(animate){line.animate([{translate:'0'},{translate:edge[was]}],{duration:250,easing:OUT_QUAD,fill:'forwards'});this.phoneLeave=phone.animate([{clipPath:open[was]},{clipPath:shut[was]}],{duration:250,easing:OUT_QUAD,fill:'forwards'});const mine=this.phoneLeave;mine.finished.then(()=>{if(this.phoneLeave===mine){phone.hidden=line.hidden=true;mine.cancel();line.getAnimations().forEach(a=>a.cancel());}},()=>{});}else phone.hidden=line.hidden=true;
    }else if(!this.phoneLeave)phone.hidden=line.hidden=true;
    const urls=doc.cgs?.[state.cg]?.urls||[],cgPath=urls[protagonistGender(doc)===2&&urls.length>1?1:0],layer=find('.scene-cg-layer'),pic=layer.firstElementChild;
    if(state.cg){
      this.cgLeave?.cancel();this.cgLeave=null;layer.hidden=false;layer.classList.toggle('mini',!!state.cgMini);
      if(cgPath!==this.cg){this.cg=cgPath;this.image(pic,cgPath?[cgPath]:[],'',doc.cgs?.[state.cg]?.name||'CG',()=>{const text=document.createElement('span');text.textContent=(doc.cgs?.[state.cg]?.name||'CG')+' · 素材尚未导出';pic.append(text);});}
      if(animate&&(effect===4015||effect===4019))layer.animate([{opacity:0},{opacity:1}],{duration:250,easing:OUT_QUAD});this.zoom(pic,animate&&effect===4015,!this.edit&&!state.cgMini);
    }else if(!layer.hidden&&!this.cgLeave){if(animate){this.cgLeave=layer.animate([{opacity:1},{opacity:0}],{duration:500,easing:OUT_QUAD,fill:'forwards'});const mine=this.cgLeave;mine.finished.then(()=>{if(this.cgLeave===mine){layer.hidden=true;mine.cancel();this.cgLeave=null;this.cg=undefined;pic.replaceChildren();}},()=>{});}else{layer.hidden=true;this.cg=undefined;pic.replaceChildren();}}
    this.actorLayer.classList.toggle('covered',!!state.cgMini||!!state.cg&&effect!==4015);this.drawComic(doc,state,animate&&effect===4016,animate);
  }
  /* CG 在三十秒里慢慢放大到 1.2 倍，换下一张时接着当前的大小继续，不回到原大 */
  zoom(pic,fresh,on){
    if(!on){this.zooming?.cancel();this.zooming=null;return;}const z=this.zoomed??={from:1,at:performance.now()},now=()=>z.from+(1.2-z.from)*Math.min(1,(performance.now()-z.at)/30000);if(fresh&&this.zooming){z.from=now();z.at=performance.now();this.zooming.cancel();this.zooming=null;}
    if(!this.zooming){z.from=now();z.at=performance.now();this.zooming=pic.animate([{scale:String(z.from)},{scale:'1.2'}],{duration:30000,fill:'forwards'});}
  }
  /* 漫画：一格一张整屏的图，一层层叠上去；翻页后前面的都留着，直到换一部或收起 */
  drawComic(doc,state,fresh,animate){
    const box=this.view.querySelector('.scene-comic'),row=state.nativeComic&&doc.cgs?.[state.nativeComic.id],page=state.nativeComic?.page||0,counts=row?.comic||[];
    if(!row||page>counts.length){clearInterval(this.comicTimer);if(!box.hidden&&!box._out){const end=()=>{box._out=null;box.hidden=true;box.replaceChildren();box._id=null;};if(animate){box._out=box.animate([{opacity:1},{opacity:0}],{duration:row?100:500,easing:OUT_QUAD,fill:'forwards'});const mine=box._out;mine.finished.then(()=>{if(box._out===mine){mine.cancel();end();}},()=>{});}else end();}return;}
    const under=state.panels?.[1]==='cg';if(box.classList.contains('under')!==under)box.classList.toggle('under',under);
    box._out?.cancel();box._out=null;box.hidden=false;if(box._id!==row.id){clearInterval(this.comicTimer);box.replaceChildren();box._id=row.id;}
    const name=row.urls?.[protagonistGender(doc)===2&&row.urls.length>1?1:0],add=(p,i,move)=>{const key=p+'-'+i;if(box.querySelector(`[data-key="${key}"]`))return;const img=document.createElement('img');img.dataset.key=key;img.alt='';img.src=this.options.assetUrl(`comic/${name}/${key}`);box.append(img);if(!animate)return;img.animate([{opacity:0},{opacity:1}],{duration:500,easing:OUT_QUAD});const from={1:'-50% 0',2:'50% 0',3:'0 50%',4:'0 -50%'}[move];if(from)img.animate([{translate:from},{translate:'0 0'}],{duration:400,easing:OUT_QUAD});};
    for(let p=1;p<page;p++)for(let i=1;i<=counts[p-1];i++)add(p,i,0);const total=counts[page-1];if(!fresh){if(!animate||!box.querySelector(`[data-key="${page}-1"]`))for(let i=1;i<=total;i++)add(page,i,0);return;}
    clearInterval(this.comicTimer);let i=1;add(page,1,(row.move||[]).includes(page)?row.move[page-1]:0);if(total>1)this.comicTimer=setInterval(()=>{add(page,++i,0);if(i>=total)clearInterval(this.comicTimer);},500);
  }
  drawCast(doc,state,previous,animate){
    const visible=Object.values(state.roles).filter(r=>r.visible);
    const going=animate?(state.left||[]).map(id=>state.roles[id]).filter(r=>r&&!r.away):[];
    const rendered=[...visible,...going],ids=new Set(rendered.map(r=>r.id)),live=rendered.filter(r=>!flatFigure(doc,r)).sort((a,b)=>(b.depth||0)-(a.depth||0)).map(r=>r.id),order=state.order||[];
    for(const [id,node] of this.actors)if(!ids.has(id)){this.assetWarnings.delete(id);this.actors.delete(id);node.remove();}
    for(const role of rendered){let node=this.actors.get(role.id);
      if(!node){node=document.createElement('div');node.className='scene-actor';node.dataset.role=String(role.id);node.innerHTML='<div class="scene-actor-art"></div><span class="scene-actor-emoji" hidden></span><span class="scene-actor-name"></span><span class="scene-drag-tag">拖动位置</span><span class="scene-asset-note"></span>';node.born=performance.now();this.actorLayer.append(node);this.actors.set(role.id,node);}
      const art=node.firstElementChild,rank=live.indexOf(role.id),lit=role.tone===(role.shadow?0:1);
      node.querySelector('.scene-actor-name').textContent=label(doc,role.id);node.classList.toggle('scene-speaker',lit);node.classList.toggle('live',rank>=0);
      // 编辑时显示这一句结束时的样子；播放时从这一句开始时的样子演起，与上一次画到哪里无关
      for(const a of node.motion?.all||[])a.cancel();node.motion=null;
      this.position(node,role,state.reference);node.style.zIndex=String(rank>=0?100+rank:Math.max(1,order.indexOf(role.id)+1));
      const tone=role.tone??1;art.style.filter=tone===1?'':`brightness(${tone})`;this.updateActorImage(doc,role,node);
      this.breathe(node,role);if(animate)this.perform(node,role,state);
    }
    // 退场的人演完自己的动作再离开，之后同一个人重新登场时是新的一份
    for(const role of going){const id=role.id,node=this.actors.get(id);if(!node)continue;this.actors.delete(id);this.leaving.set(id,node);Promise.all((node.motion?.all||[]).map(a=>a.finished.catch(()=>{}))).then(()=>{if(this.leaving.get(id)===node)this.dismiss(id);});}
    return rendered.length;
  }
  dismiss(id){const node=this.leaving.get(id);if(!node)return;this.leaving.delete(id);for(const a of node.motion?.all||[])a.cancel();node.remove();}
  /* 把这一句的时间线交给浏览器播放：整个人的位置、大小和透明度，立绘自己的明暗和跳动，头上的气泡 */
  perform(node,role,state){
    const M=window.StudentAgeMotion,track=state.positionTracks?.[role.id],act=state.acts?.[role.id];if(!M||!track&&!act)return;
    const steps=[...(track?.steps||[]).map(s=>s.set?{at:s.at,set:{x:s.x,y:s.y}}:{at:s.at,dur:s.duration,to:{x:s.x,y:s.y}}),...(act?.steps||[])];if(!steps.length)return;
    const start={x:track?.start.x??role.x,y:track?.start.y??role.y,...act?.start};
    const {long,frames}=M.frames({start,steps});if(!(long>0))return;node.motion={long,frames,role,all:[]};this.compose(node);
  }
  compose(node){
    const {long,frames,role,all}=node.motion,unit=this.unit,S=role.scale||1,F=role.flip?-1:1,r=v=>Math.round(v*1000)/1000,art=node.firstElementChild,bubble=node.querySelector('.scene-actor-emoji'),mirror=role.emojiMirror?-1:1,varies=(...keys)=>frames.some(f=>keys.some(k=>Math.abs(f[k]-frames.at(-1)[k])>1e-6)),live=varies('alpha')&&window.StudentAgeLive?.fade(node,node.motion);
    const tracks=[
      [node,varies('x','y','sx','sy'),f=>({transform:`translate(calc(-50% + ${r((f.x-role.x)*unit)}px),${r((role.y-f.y)*unit)}px) scale(${r(f.sx/(S*F))},${r(f.sy/S)})`})],
      [node,varies('alpha')||!role.visible,f=>({opacity:live?+(f.alpha>0):r(f.alpha)})],
      [art,varies('ox','oy'),f=>({translate:`${r(f.ox*S*unit)}px ${r(-f.oy*S*unit)}px`})],
      [art,varies('tone'),f=>({filter:`brightness(${r(f.tone)})`})],
      [bubble,role.emoji>=0&&varies('bub'),f=>({transform:`scale(${r(f.bub*mirror)},${r(f.bub)})`})]
    ];
    tracks.forEach(([target,on,frame],i)=>{if(!on)return;const keys=frames.map(f=>({...frame(f),offset:Math.min(1,f.t/long)}));if(all[i])all[i].effect.setKeyframes(keys);else all[i]=target.animate(keys,{duration:long*1000,fill:role.visible?'none':'forwards'});});node.motion.unit=unit;node.motion.all=all.filter(Boolean);
  }
  /* 快进时，正在做的动作也跟着变快 */
  pace(rate){for(const node of [...this.actors.values(),...this.leaving.values()])for(const a of node.motion?.all||[])a.playbackRate=rate;if(this.rocking)this.rocking.playbackRate=rate;for(const a of this.shakes||[])a.playbackRate=rate;}
  /* 待机时的呼吸，只在播放时有；换表情不会从头开始 */
  breathe(node,role){
    if(window.StudentAgeLive?.show(this,node,role)){if(node.live.now&&node.breath){node.breath.cancel();node.breath=null;}return;}
    const img=node.querySelector('.scene-actor-art img'),on=!this.edit&&node.classList.contains('live')&&img&&!matchMedia('(prefers-reduced-motion: reduce)').matches;if(node.breath&&(!on||node.breath.effect.target!==img)){node.breath.cancel();node.breath=null;}if(!on||node.breath)return;
    const models=role.grade===0?this.doc.persons?.[role.id]?.l2d:this.doc.persons?.[role.id]?.l2d2,name=String(models?.[protagonistGender(this.doc)===2&&models.length>1&&Number(role.id)===0?1:0]||'').split('/').pop(),high=this.artBox(node,role).height||1500,rise=(BREATH[name]||7)/high,at=(t,v)=>({transform:`scaleY(${1+rise*v})`,offset:t/7.967});
    node.breath=img.animate([at(0,0),at(1,.8),at(3,0),at(5,1),at(7,0),at(7.967,0)],{duration:7967,iterations:Infinity});node.breath.currentTime=(performance.now()-node.born)%7967;
  }
  /* 说话的人抖动时，对话框跟着一起抖 */
  rock({at,dur}){const path=window.StudentAgeMotion?.shakePath(dur);if(!path?.length)return;const long=dur*1000,u=this.unit,keys=[{translate:'0 0',offset:0},...path.map(s=>({translate:`${s.x*u}px ${-s.y*u}px`,offset:Math.min(1,(s.at+s.dur)/dur)}))];this.rocking?.cancel();this.rocking=this.dialogue.animate(keys,{duration:long,delay:at*1000});}
  get paperVisible(){return !!this.state?.paperId&&this.paperClosed!==this.state.talkId;}
  dismissPaper(){if(!this.paperVisible)return false;this.paperClosed=this.state.talkId;this.container.querySelector('.scene-paper-overlay').hidden=true;return true;}
  drawPaper(state,doc){
    if(this.paperTalk!==state.talkId){this.paperTalk=state.talkId;this.paperClosed=null;}
    const overlay=this.container.querySelector('.scene-paper-overlay');overlay.hidden=!this.paperVisible;
    if(!this.paperVisible)return;
    const paper=doc.papers?.[state.paperId];if(!paper){overlay.hidden=true;this.paperClosed=state.talkId;return;}
    overlay.onclick=e=>{e.stopPropagation();this.dismissPaper();this.options.onPaperClose?.();};
    const shown={...paper,content:this.fill(paper.content),name:this.fill(paper.name)},signature=JSON.stringify(shown);if(this.paperSignature===signature)return;this.paperSignature=signature;
    const canvas=overlay.querySelector('canvas'),scale=Math.max(1,Number(paper.scale)||1);
    canvas.style.width=`calc(${554*scale}px * var(--game-ui-scale))`;canvas.style.height=`calc(${558*scale}px * var(--game-ui-scale))`;
    window.StudentAgePreviewUI?.drawPaper(canvas,shown,doc);
  }
  /* 正文里的 {0}、{5}、{93104} 等换成实际的称呼 */
  fill(text){return window.StudentAgePreviewText?.fill?window.StudentAgePreviewText.fill(text,{persons:this.doc?.persons,gender:protagonistGender(this.doc||{}),grade:this.options.grade?.()??1,item:this.options.itemOf}):String(text??'');}
  updateActorImage(doc,role,node){
    const art=node.querySelector('.scene-actor-art'),key=[role.id,role.grade,role.cloth,role.face,Number(role.id)===0?protagonistGender(doc):0,portraitCandidates(doc,role).join('|')].join('-');
      if(node.dataset.asset!==key){node.dataset.asset=key;this.assetWarnings.delete(role.id);node.querySelector('.scene-asset-note').textContent='';
        const retry=()=>{if(this.disposed||this.actors.get(role.id)!==node||node.dataset.asset!==key)return;node.dataset.asset='';const latest=this.state?.roles[role.id];if(latest?.visible)this.updateActorImage(this.doc,latest,node);};
        const scheduleRetry=()=>{const note=node.querySelector('.scene-asset-note');note.onclick=e=>{e.stopPropagation();node.sceneRetryCount=0;retry();};if((node.sceneRetryCount||0)<3){node.sceneRetryCount=(node.sceneRetryCount||0)+1;setTimeout(retry,1000*Math.pow(3,node.sceneRetryCount-1));}};
        const setAssetNote=(note,short)=>{if(node.dataset.asset!==key||(this.actors.get(role.id)!==node&&this.leaving.get(role.id)!==node))return;node.querySelector('.scene-asset-note').textContent=short||'';if(note)this.assetWarnings.set(role.id,note);else this.assetWarnings.delete(role.id);this.options.onAssetStatus?.([...this.assetWarnings.values()]);};
        // While a model's new cloth/grade renders, keep the retained Live2D frame
        // rather than swapping in the original static artwork with its own placement.
        let candidates=portraitCandidates(doc,role);const shown=art.querySelector('img'),person=doc.persons?.[role.id];
        if(shown?.complete&&shown.naturalWidth>0&&portraitCacheKey(shown.dataset.scenePath)&&(role.grade===0?person?.l2d:person?.l2d2)?.length)candidates=candidates.filter(p=>p.startsWith('portrait-cache/')||/^(Mods|Textures|StudentAgeStudio)[\\/]/i.test(p));
        this.image(art,candidates,'',label(doc,role.id),retained=>{scheduleRetry();if(retained){setAssetNote(label(doc,role.id)+' 的所选外观暂未读取，已保留原立绘。','点击重试');return;}const missing=document.createElement('div');missing.className='scene-missing-person';missing.textContent=label(doc,role.id)+'\n立绘未缓存';art.append(missing);setAssetNote(label(doc,role.id)+' 的立绘尚未读取，可以重试。','点击重试');},path=>{
          node.sceneRetryCount=0;node.querySelector('.scene-asset-note').onclick=null;
          const person=doc.persons?.[role.id],face=doc.faces?.[role.id*1000+role.cloth*100+role.face],young=(role.grade===0&&person?.url?.length)||(role.grade===1&&!person?.url2?.length),exact=face&&(young?face.icon_xx:face.icon);
          const source=portraitSource(doc,role),right=source.hasModel?exact:source.dressed||source.path;
          if(source.missing)setAssetNote(label(doc,role.id)+' 的所选服装或学段缺少这张表情图片，当前按游戏备用规则显示。','表情图片缺失');else if(!path.startsWith('portrait-cache/')&&path!==right&&(role.face!==0||role.cloth!==0))setAssetNote(label(doc,role.id)+' 当前显示默认立绘；正在读取所选表情或服装。','默认立绘');else setAssetNote('','');const current=this.state?.roles[role.id];if(current){this.position(node,current,this.state.reference);this.breathe(node,current);}
        },(img,path)=>{
          if(this.options.portraitGeometryPending?.(path))return false;
          // The fallback illustration and the Live2D frame have different native
          // geometry. Do not briefly display the illustration while the model
          // is still loading, then visibly resize it when the model arrives.
          if(!portraitCacheKey(path)&&! /^(Mods|Textures|StudentAgeStudio)[\\/]/i.test(path)&&this.options.portraitModelPending?.(role))return false;
          const cached=portraitCacheKey(path),person=doc.persons?.[role.id];
          const params=(cached?.grade===0?person?.l2dParm:person?.l2dParm2)?.[cached?.female?1:0];
          if(cached&&Number(params?.[0])>0&&portraitBox(doc,role,img,path).fallback)return false;
          // Retained artwork must keep its own grade/gender until its replacement installs.
          img.scenePortraitRole={...role};img.scenePortraitGender=protagonistGender(doc);return true;
        });
      }
      this.imageLoads.get(art)?.install?.();
  }
  refreshPortraits(){
    if(this.drag)return;
    if(this.disposed||!this.doc||!this.state)return;
    // Decoded images can arrive mid-motion. Replace only artwork, never redraw
    // positions or cancel the running Web Animations/exit lifecycle.
    for(const [id,node] of this.actors){const role=this.state.roles[id];if(role){this.updateActorImage(this.doc,role,node);this.position(node,role,this.state.reference);this.breathe(node,role);}}
    for(const [id,node] of this.leaving){const role=this.state.roles[id];if(role)this.updateActorImage(this.doc,role,node);}
  }
  drawDialogue(state,edit,textEffects){
    const editable=!!(edit&&state.talkId!==null&&this.options.canEditDialogue?.()),input=this.dialogueInput,box=this.dialogue,T=window.StudentAgePreviewText;
    const changedTalk=this.dialogueTalkId!==state.talkId,content=String(state.content||''),focused=document.activeElement===input,kind=state.cg&&state.nativeComic?state.panel||'cg':state.cg?'cg':state.nativeComic?'comic':'talk';
    this.dialogueEditable=editable;box.classList.toggle('scene-dialogue-editable',editable);
    box.dataset.cg=String(!!state.cg);box.dataset.kind=kind;if(kind!=='talk')window.StudentAgePreviewUI?.loadCG();
    this.container.classList.toggle('scene-showing-cg',kind!=='talk');
    box.dataset.narration=String(!(state.speakerIds||[]).length);
    box.dataset.speakerGender=state.speakerGender===1?'male':state.speakerGender===2?'female':'neutral';box.dataset.lead=String((state.speakerIds||[])[0]??-1);
    // 名牌跟着说话的人：几个人一起说时取中间，左右不超出对话框
    box.style.setProperty('--plate',String(Math.round((state.plateX??-470)*100)/100));
    const name=state.speakerIds?.length?state.speaker||'旁白':'旁白',strong=this.speakerButton.querySelector('strong');if(strong.textContent!==name)strong.textContent=name;
    if(T){const wide=[...name].reduce((n,c)=>n+T.measure.width(c,SERIF,900),0)||1;strong.style.setProperty('--fit',String(Math.max(3,Math.min(35,Math.floor(270/wide)))));}
    this.speakerButton.disabled=!editable||!this.options.onChooseSpeaker;
    this.speakerButton.setAttribute('aria-label',editable?name+'，点击选择说话人':name);
    const display=content||(state.talkId===null?'选择一句对话，开始预览。':'');this.paragraph.hidden=editable;input.hidden=!editable;
    if(!editable&&T?.Block){
      if(this.block?.kind!==kind){this.paragraph.replaceChildren();this.block=new T.Block(this.paragraph,{...TEXT[kind],sprite:'var(--game-icons)'});this.block.kind=kind;}
      this.block.set(textEffects&&!edit?this.fill(display):display);if(this.typed!=null)this.block.show(this.typed);
    }else if(!editable)this.paragraph.textContent=display;else if(this.block){this.block=null;this.paragraph.replaceChildren();}
    const next=this.doc?.talks?.[list(this.doc.talks?.[state.talkId]?.nextTalk)[0]];this.planeUseful=!edit&&!!content&&(kind==='talk'||Number(next?.screenEffect?.[0])===4017);this.seatPlane();
    if(changedTalk)this.dialogueComposing=false;
    if(input.value!==content&&(changedTalk||!this.dialogueComposing&&(!focused||content!==this.dialogueContent))){
      // 读滚动位置会逼着浏览器立刻排版，只在光标真的在里面时才读
      if(focused&&!changedTalk){const start=input.selectionStart,end=input.selectionEnd,direction=input.selectionDirection,scroll=input.scrollTop;input.value=content;input.setSelectionRange(Math.min(start,content.length),Math.min(end,content.length),direction);input.scrollTop=scroll;}else input.value=content;
    }
    this.dialogueTalkId=state.talkId;this.dialogueContent=content;this.seatComic();
  }
  /* 漫画里的一句排成一行居中，名字和引号贴在文字两边。直接在画面上改字时，也按写下的内容算宽度，太长就缩小 */
  seatComic(){
    const T=window.StudentAgePreviewText,box=this.dialogue;if(!this.dialogueEditable||box.dataset.kind!=='comic'||!T)return;
    const lines=this.dialogueInput.value.split('\n').map(line=>[...line].reduce((n,c)=>n+T.measure.width(c,BOLD,400),0)),wide=Math.max(0,...lines),size=Math.max(18,11/this.unitScale(),Math.min(44,2140/(wide||1))),rows=lines.reduce((n,w)=>n+Math.max(1,Math.ceil(w*size/2160)),0),set=(k,v)=>box.style.setProperty(k,String(Math.round(v*100)/100));
    set('--say',size);set('--half',Math.min(1080,wide*size/2));set('--lead',100/Math.min(3,rows));
  }
  /* 预览时逐字出现：n 是已经出现的字数。中途重画也按同样的进度接着显示，null 恢复成整句 */
  type(n){this.typed=n;if(!this.block)return;this.block.show(n??Infinity);this.dialogue.classList.toggle('typing',n!=null&&n<this.block.size);this.seatPlane();}
  get textSize(){return this.block?.size||0;}
  /* 纸飞机停在最后一个字的右边，字没出完、出现选项时收起 */
  seatPlane(){
    const p=this.plane,b=this.block;if(b?.kind==='comic')this.dialogue.style.setProperty('--half',String(Math.round((b.rows?.[0]?.width||0)*50)/100));
    const on=this.planeUseful&&b&&!this.edit&&!this.choosing&&!(this.typed!=null&&this.typed<b.size);if(p.hidden!==!on)p.hidden=!on;if(!on)return;
    const cg=b.kind==='cg',left=(cg?100:b.kind==='comic'?0:70)+b.tail.x+(b.kind==='comic'?71.3:21.04),bottom=b.tail.y+(cg?4.3:b.kind==='comic'?16.8:4.8);p.style.left=`calc(${Math.round(left*100)/100}px * var(--game-ui-scale))`;p.style.top=`calc(${Math.round((bottom-50)*100)/100}px * var(--game-ui-scale))`;
  }
  /* 大小由 ResizeObserver 报来，画的时候直接用，不为读大小逼着浏览器重新排版。刚改过大小、紧接着就要画时先说一声 resized */
  resized(){this.steady=false;}
  measure(){const box=this.container;this.size={width:box.clientWidth,height:box.clientHeight};this.scale();}
  scale(){const box=this.container,{width,height}=this.size,[w,h]=this.state?.reference||[2560,1440];this.unit=Math.min(width/w,height/h)||1;const v=String(this.unit);if(this.scaled!==v){this.scaled=v;box.style.setProperty('--game-ui-scale',v);}}
  stageRect(){return this.actorLayer.getBoundingClientRect();}
  unitScale(){return this.unit||1;}
  artBox(node,role){if(this.drag?.node===node&&this.drag.art)return this.drag.art;const img=node.querySelector('.scene-actor-art img');const sourceRole=img?.scenePortraitRole||role,sourceDoc=img?.scenePortraitGender?{...this.doc,protagonistGender:img.scenePortraitGender}:this.doc;const box=portraitBox(sourceDoc,sourceRole,img,img?.dataset.scenePath||node.livePath||'');
    // Geometry still loading: keep the last resolved box for this actor rather than jumping to the generic size.
    if(box.fallback){const last=node.sceneLastBox;if(last&&last.id===role.id)return last.box;return box;}
    node.sceneLastBox={id:role.id,box};return box;}
  layout(node,role){const {width,height}=this.size,unit=this.unit,art=this.artBox(node,role),flip=role.flip?-1:1,scale=role.scale||1;
    return {left:(50+(role.x+art.x*scale*flip)*unit/width*100)+'%',bottom:((role.y+art.bottom*scale)*unit/height*100)+'%',height:(art.height*scale*unit/height*100)+'%',width:(art.width*scale*unit/width*100)+'%',transformOrigin:(50-art.x*flip/art.width*100)+'% '+(100+art.bottom/art.height*100)+'%'};}
  position(node,role,reference){if(this.drag?.node===node)role={...role,x:this.drag.role.x+this.drag.dx,y:this.drag.role.y+this.drag.dy};Object.assign(node.style,this.layout(node,role,reference));const art=node.firstElementChild,transform=`scaleX(${this.artBox(node,role).flip*(role.flip?-1:1)})`;if(art.style.transform!==transform)art.style.transform=transform;node.classList.toggle('gone',role.scale===0);this.positionEmoji(node,role);if(node.motion&&node.motion.unit!==this.unit)this.compose(node);}
  // Native cell RectTransform + TMP single-sprite middle/centre layout, not a Unicode emoji.
  positionEmoji(node,role){
    const bubble=node.querySelector('.scene-actor-emoji');if(!bubble)return;
    const index=Number.isInteger(role.emoji)&&role.emoji>=0?role.emoji:-1;
    this.bubbleReady??=()=>{if(!this.disposed&&this.state)this.refreshPortraits();};
    const assets=index>=0&&this.options.talkUi?bubbleAssets(this.options.talkUi,this.bubbleReady):null;
    const glyph=assets?.manifest?bubbleGlyph(assets.manifest,index):null;
    if(!glyph){bubble.hidden=true;return;}
    const m=assets.manifest,b=m.bubble,person=this.doc?.persons?.[role.id]||{},art=this.artBox(node,role),flip=role.flip?-1:1;
    const cell=m.cell,cp=cell.pivot,cs=cell.sizeDelta,pivot=b.pivot,w=b.sizeDelta[0],h=b.sizeDelta[1];
    const px=(b.anchorMin[0]-cp[0])*cs[0],py=(b.anchorMin[1]-cp[1])*cs[1]+bubbleY(person,role.grade,role.id===0&&protagonistGender(this.doc)===2);
    if(!(w>0&&h>0&&art.width>0&&art.height>0)){bubble.hidden=true;return;}
    Object.assign(bubble.style,{left:((px-pivot[0]*w-art.x*flip+art.width/2)/art.width*100)+'%',bottom:((py-pivot[1]*h-art.bottom)/art.height*100)+'%',width:w/art.width*100+'%',height:h/art.height*100+'%',transformOrigin:pivot[0]*100+'% '+(1-pivot[1])*100+'%',backgroundImage:'url("'+assets.image+'")'});
    const e=m.emoji,a=e.anchorMin,z=e.anchorMax,p=e.pivot,ew=(z[0]-a[0])*w+e.sizeDelta[0],eh=(z[1]-a[1])*h+e.sizeDelta[1];
    const ex=(a[0]+(z[0]-a[0])*p[0])*w+e.anchoredPosition[0]-p[0]*ew,ey=(a[1]+(z[1]-a[1])*p[1])*h+e.anchoredPosition[1]-p[1]*eh;
    let cellNode=bubble.querySelector('.scene-actor-emoji-glyph');if(!cellNode){cellNode=document.createElement('span');cellNode.className='scene-actor-emoji-glyph';cellNode.append(document.createElement('img'));bubble.append(cellNode);}
    Object.assign(cellNode.style,{left:(ex+(ew-glyph.advance)/2+glyph.bearingX)/w*100+'%',bottom:(ey+eh/2-(glyph.ascender+glyph.descender)/2+glyph.bottom)/h*100+'%',width:glyph.width/w*100+'%',height:glyph.height/h*100+'%'});
    const img=cellNode.firstElementChild,rect=glyph.rect,[aw,ah]=e.atlasSize;
    if(img.getAttribute('src')!==assets.emoji)img.src=assets.emoji;
    Object.assign(img.style,{width:aw/rect.m_Width*100+'%',height:ah/rect.m_Height*100+'%',left:-rect.m_X/rect.m_Width*100+'%',top:-(ah-rect.m_Y-rect.m_Height)/rect.m_Height*100+'%'});
    bubble.hidden=false;const mirrored=role.emojiMirror?'scaleX(-1)':'';if(bubble.style.transform!==mirrored)bubble.style.transform=mirrored;
  }
  setSelected(id){this.selected=id;for(const [role,node] of this.actors)node.classList.toggle('scene-selected',role===id);}
  /* ── 选项 ── 整组以画面中线稍上方为中心竖排，限时条排在最前面一起居中；放不下时上下对称露出，不滚动也不缩小。
     每项 {text, off, tag:{name, fit}, tips:[{text, ok}]}：off 是前提不满足，变灰、不能选，悬停仍有说明 */
  showOptions(list,{time=0,pick}={}){
    const panel=this.view.querySelector('.scene-route-overlay'),T=window.StudentAgePreviewText;panel.replaceChildren();panel.hidden=!list.length;this.choosing=!!list.length;this.container.classList.toggle('scene-awaiting-choice',this.choosing);this.tip(null);this.veil(0);this.seatPlane();if(!list.length)return;
    if(time>0){const bar=document.createElement('div');bar.className='opt-time';bar.innerHTML='<i class="bg"></i><i class="fill"></i><i class="dial"></i><b></b><span>请尽快做出选择!</span>';panel.append(bar);this.clock(time,time);}
    for(const item of list){
      const b=document.createElement('button'),t=document.createElement('span'),rows=(T?T.plain(item.text):item.text).split('\n'),wide=Math.max(...rows.map(r=>[...r].reduce((n,c)=>n+(T?T.measure.width(c,SERIF,900):1),0)),.1),size=Math.max(10,Math.min(45,624/wide,92.78/(rows.length*1.437)));
      b.type='button';b.tabIndex=-1;b.className='opt';t.className='opt-t';const said=document.createElement('span');t.append(said);if(T)T.render(said,item.text,{size});else said.textContent=item.text;t.style.fontSize=`calc(${Math.round(size*100)/100}px * var(--game-ui-scale))`;b.append(t);
      if(item.tag){const tag=document.createElement('span');tag.className='opt-tag';tag.innerHTML='<b></b>';tag.firstChild.textContent=item.tag.name;b.append(tag);}
      b.onpointerenter=b.onpointermove=e=>this.tip(b._item.tips,e);b.onpointerleave=()=>this.tip(null);
      b.onclick=e=>{e.stopPropagation();if(b._item.off)return;const chosen=b._item;this.showOptions([]);pick?.(chosen);};panel.append(b);
    }
    this.refreshOptions(list);
  }
  /* 选项还是那几个，能不能选、标签和说明变了：就地更新，倒计时照走 */
  refreshOptions(list){[...this.view.querySelectorAll('.scene-route-overlay>.opt')].forEach((b,i)=>{const item=list[i];if(!item)return;b._item=item;b.toggleAttribute('aria-disabled',!!item.off);if(item.off)b.setAttribute('aria-disabled','true');b.querySelector('.opt-tag')?.classList.toggle('unfit',item.tag?.fit===false);});}
  /* 限时：浅色的进度从左往右走，右上角的钟面写着剩下的秒数，画面跟着暗下来 */
  clock(left,total){const bar=this.view.querySelector('.opt-time');if(!bar||left==null)return this.veil(0);const p=Math.max(0,Math.min(1,1-left/total)),n=String(Math.max(0,Math.ceil(left))),b=bar.querySelector('b');bar.style.setProperty('--p',p.toFixed(4));if(b.textContent!==n)b.textContent=n;this.veil(p*.8);}
  veil(alpha){let n=this.view.querySelector('.scene-veil');if(!alpha){n?.remove();return;}if(!n){n=document.createElement('div');n.className='scene-veil';this.view.append(n);}n.style.opacity=alpha;}
  /* 跟着鼠标走的说明：右下方离开一点，靠边时翻到另一侧 */
  tip(rows,event){
    let n=this.view.querySelector('.scene-tip');if(!rows?.length){n?.remove();return;}if(!n){n=document.createElement('div');n.className='scene-tip';this.view.append(n);}
    if(n._rows!==rows){n._rows=rows;n.classList.toggle('many',rows.length>1);n.replaceChildren(...rows.map(r=>{const p=document.createElement('p');if(r.html)p.innerHTML=r.html;else p.textContent=(r.ok===false?'×':'√')+r.text;if(!r.html)p.style.color=r.ok===false?'#ff0000':'#0d9300';return p;}));}
    const box=this.container.getBoundingClientRect(),u=this.unit,w=n.offsetWidth/u,h=n.offsetHeight/u,x=(event.clientX-box.left)/u,y=(event.clientY-box.top)/u,left=x+40+w>=2560?x-w:x+40,top=y+40+h>=1440?Math.max(y-h,40):y+40;n.style.translate=`${left*u}px ${top*u}px`;
  }
  contextMenu(event){
    const target=event.target.closest('.scene-actor');
    if(!target){if(this.state?.cg&&this.edit&&this.options.onBeforeInteract?.()!==false&&this.options.onCGContextMenu){event.preventDefault();event.stopPropagation();this.options.onCGContextMenu(event.clientX,event.clientY);}return;}
    this.cancelDrag();if(this.options.onBeforeInteract?.()===false||!this.edit)return;
    const id=Number(target.dataset.role);if(!this.state.roles[id]?.visible)return;
    event.preventDefault();event.stopPropagation();this.options.onContextMenu?.(id,event.clientX,event.clientY);
  }
  pointerDown(event){
    const target=event.target.closest('.scene-actor');if(!target)return;
    if(event.button===2||(event.button===0&&event.ctrlKey)){this.contextMenu(event);return;}
    if(event.button!==0)return;this.cancelDrag();if(this.options.onBeforeInteract?.()===false||!this.edit)return;
    const role=this.state.roles[target.dataset.role],node=this.actors.get(Number(target.dataset.role));if(!role?.visible||!node)return;
    event.preventDefault();const typing=document.activeElement;if(typing?.matches?.('input,textarea')){typing.blur();this.container.focus({preventScroll:true});}   // 光标离开文字，随后的撤销和删除才归人物
    const rect=this.stageRect();if(rect.width<=0||rect.height<=0)return;
    const art=copy(this.artBox(node,role));
    this.drag={node,art,role:copy(role),talkId:this.state.talkId,doc:this.doc,reference:this.state.reference.slice(),rect,startX:event.clientX,startY:event.clientY,pointer:event.pointerId,dx:0,dy:0,moved:false};
    for(const a of node.motion?.all||[])a.cancel();node.motion=null;this.drag.unit=this.unitScale(this.drag.reference);this.drag.bounds=this.dragBounds(this.drag);
    try{node.setPointerCapture(event.pointerId);}catch{ /* Window listeners still finish drags when WebKit rejects capture. */ }
    node.classList.add('dragging');this.options.onSelectRole?.(role.id);
  }
  dragBounds(d){
    const rect=d.rect,unit=d.unit||this.unitScale(d.reference),art=this.artBox(d.node,d.role),width=art.width*d.role.scale*unit,height=art.height*d.role.scale*unit;
    const dialogue=this.dialogue.getBoundingClientRect(),bottom=Math.min(rect.bottom,Math.max(rect.top,dialogue.top));
    const grab=Math.max(1,Math.min(72,rect.width*.075,width*.75,height*.4,(bottom-rect.top)*.4));
    const dx=art.x*d.role.scale*(d.role.flip?-1:1),dy=art.bottom*d.role.scale;
    return {left:(grab-width/2-rect.width/2)/unit-dx,right:(rect.width/2+width/2-grab)/unit-dx,bottom:(rect.bottom-bottom-height+grab)/unit-dy,top:(rect.height-grab)/unit-dy};
  }
  pointerMove(event){
    const d=this.drag;if(!d||event.pointerId!==d.pointer)return;
    if(event.buttons!==undefined&&!(event.buttons&1)){this.cancelDrag();return;}
    const px=event.clientX-d.startX,py=event.clientY-d.startY;if(!Number.isFinite(px)||!Number.isFinite(py))return;
    if(!d.moved&&Math.hypot(px,py)<3)return;d.moved=true;const bounds=d.bounds;
    const x=Math.max(bounds.left,Math.min(bounds.right,d.role.x+px/d.unit)),y=Math.max(bounds.bottom,Math.min(bounds.top,d.role.y-py/d.unit));
    d.dx=x-d.role.x;d.dy=y-d.role.y;if(d.frame==null)d.frame=requestAnimationFrame(()=>{d.frame=null;if(this.drag===d)this.position(d.node,{...d.role,x:d.role.x+d.dx,y:d.role.y+d.dy},d.reference);});
  }
  releaseDrag(d){
    if(d.frame!=null)cancelAnimationFrame(d.frame);d.frame=null;d.node.classList.remove('dragging');try{if(d.node.hasPointerCapture?.(d.pointer))d.node.releasePointerCapture(d.pointer);}catch{}
  }
  pointerUp(event){
    const d=this.drag;if(!d||event.pointerId!==d.pointer||event.button!==0)return;
    this.drag=null;this.releaseDrag(d);const pending=this.pendingDraw;this.pendingDraw=null;const version=this.drawVersion;
    try{if(d.moved)this.options.onDrag?.(d.role.id,Math.round(d.dx),Math.round(d.dy),{talkId:d.talkId,doc:d.doc,x:d.role.x,y:d.role.y});}
    finally{if(this.drawVersion===version){const frame=pending||{doc:this.doc,state:this.state,options:{...this.drawOptions,animate:false}};this.draw(frame.doc,frame.state,frame.options);}}
  }
  cancelDrag(redraw=true){
    const d=this.drag;if(!d)return;this.drag=null;this.releaseDrag(d);this.position(d.node,d.role,d.reference);const pending=this.pendingDraw;this.pendingDraw=null;
    if(redraw&&pending)this.draw(pending.doc,pending.state,pending.options);
  }

  invalidateAssets(force=false){if(force)this.assetEpoch++;this.background=undefined;this.cg=undefined;this.assetWarnings.clear();for(const node of this.actors.values())node.dataset.asset='';}
  dispose(){releaseBubbleAssets(this.bubbleReady);this.cancelDrag(false);this.disposed=true;clearInterval(this.comicTimer);cancelAnimationFrame(this.lidFrame);window.StudentAgeScreenEffects?.sweep(this);for(const id of [...this.leaving.keys()])this.dismiss(id);this.resizeObserver?.disconnect();for(const remove of this.listeners)remove();this.container.innerHTML='';this.actors.clear();}
}

class Player {
  constructor(options){this.options=options;this.trace=[];this.playing=false;this.timer=null;this.scene=null;this.ended=false;this.historyStarted=false;}
  get doc(){return this.options.getDoc();}
  select(id,trace=null,routeInfo=null){
    if(this.options.loadTalk&&globalThis.StudentAgeRemoteTalks?.info(this.doc.talks)&&!StudentAgeRemoteTalks.ready(this.doc.talks,id)){this.pause();const sequence=this.loadSequence=(this.loadSequence||0)+1,doc=this.doc.talks;this.options.loadTalk(id).then(()=>{if(sequence===this.loadSequence&&doc===this.doc.talks)this.select(id,trace,routeInfo);}).catch(error=>this.options.onWarning?.(error));return;}
    this.loadSequence=(this.loadSequence||0)+1;this.pause();this.ended=false;this.historyStarted=false;this.routeInfo=routeInfo;this.scene=reconstruct(this.doc,id,{...this.options.getContext(),trace:trace||undefined,routeInfo});this.trace=this.scene.trace.slice();this.render(false);}
  refresh(){if(this.trace.length){this.scene=reconstruct(this.doc,this.trace[this.trace.length-1],{...this.options.getContext(),trace:this.trace,routeInfo:this.routeInfo});this.render(false);}}
  choices(){return this.options.getChoices?.(this.scene)??this.scene.routeChoices??[];}
  render(animate,initial=false){this.options.onRender(initial&&!(this.scene.transition?.opening&&this.options.opens?.(this.scene))?{...this.scene,transition:null}:this.scene,{animate,playing:this.playing,ended:this.ended});}
  recordStart(reason='play'){if(this.historyStarted||!this.scene?.talkId)return;this.historyStarted=true;this.options.onHistory?.({kind:'start',talkId:this.scene.talkId,reason,scene:copy(this.scene)});}
  play({initial=false}={}){if(!this.scene?.talkId)return;this.recordStart();this.ended=false;this.playing=true;this.resumeAfterChoice=false;this.render(true,initial);this.schedule();}
  pause(){this.playing=false;this.resumeAfterChoice=false;clearTimeout(this.timer);this.timer=null;this.options.onPlaying?.(false);}
  schedule(){clearTimeout(this.timer);if(!this.playing||this.options.hold?.())return;const choices=this.choices();
    if(choices.length>1||choices.some(c=>c.conditional||c.type==='option'||c.type==='branch')){this.resumeAfterChoice=true;this.playing=false;this.options.onPlaying?.(false);this.options.onChoices?.(choices);return;}
    if(this.options.manual?.())return;
    const motionTime=Math.max(0,...(this.scene.motions||[]).map(m=>(Math.max(0,m.delay||0)+Math.max(.4,m.duration||0,m.shake||0))*1000));
    this.timer=setTimeout(()=>this.next(),Math.max(window.StudentAgeScreenEffects?.duration(this.scene)||0,motionTime,Math.min(10000,Math.max(2000,(this.scene.content||'').length*75+1100))));
  }
  next(){clearTimeout(this.timer);if(!this.scene)return;this.recordStart('next');const choices=this.choices();
    if(!choices.length){this.ended=true;this.pause();this.options.onHistory?.({kind:'end'});this.render(false);return;}
    if(choices.length>1||choices.some(c=>c.conditional||c.type==='option'||c.type==='branch')){const resume=this.playing;this.pause();this.resumeAfterChoice=resume;this.options.onChoices?.(choices);return;}
    if(!choices[0].available){this.pause();this.options.onChoices?.(choices);this.options.onWarning?.('下一句属于当前模组之外，载入对应内容后才能继续预览。');return;}
    this.choose(choices[0]);
  }
  async choose(route){if(!route.available)return;
    if(this.options.loadTalk&&!route.end){const sequence=this.loadSequence=(this.loadSequence||0)+1,scene=this.scene;try{await this.options.loadTalk(route.id);}catch(error){this.pause();this.options.onWarning?.(error);return;}if(sequence!==this.loadSequence||scene!==this.scene)return;}
this.recordStart('choice');if(route.optionId!==undefined||route.conditional||route.type==='alternate')this.options.onHistory?.({kind:'choice',route:copy(route)});if(route.end){this.ended=true;this.pause();this.options.onHistory?.({kind:'end'});this.render(false);return;}
    if(this.trace.length>=2000){this.pause();this.options.onWarning?.('这次预览已经经过很多句，请重置后继续。');return;}
    if(route.reset)this.routeInfo=null;if(this.resumeAfterChoice){this.playing=true;this.resumeAfterChoice=false;}this.trace.push(route.id);this.scene=reconstruct(this.doc,route.id,{...this.options.getContext(),trace:this.trace,routeInfo:this.routeInfo});
    this.options.onHistory?.({kind:'line',talkId:route.id,scene:copy(this.scene)});this.options.onSelect?.(route.id);this.render(true);if(this.playing)this.schedule();
  }
  back(){this.pause();this.ended=false;if(this.trace.length<2)return;this.trace.pop();this.scene=reconstruct(this.doc,this.trace[this.trace.length-1],{...this.options.getContext(),trace:this.trace,routeInfo:this.routeInfo});this.options.onSelect?.(this.scene.talkId);this.render(false);}
  reset(){this.pause();this.ended=false;const roots=this.options.getContext().roots||[],id=roots[0]||this.trace[0];if(id){this.select(id);this.recordStart('replay');this.options.onSelect?.(id);}}
  dispose(){this.pause();}
}
/* 每种大字体第一次量字、第一次画字都要十几毫秒。趁空闲各量一个，进剧本和开始预览时就不必再等 */
const warm=()=>{const T=window.StudentAgePreviewText;return T?[()=>T.measure.width('字',SERIF,900),()=>T.measure.width('字',SANS,500),()=>T.measure.ink('。',SANS,500)]:[];};
window.StudentAgeScene={warm,together,castLength,flatFigure,preserveImplicitEntries,planSceneDrag,nativePositionPlayer,nativePositionFrames,nativeRoleOrder,normalizeNativeMoves,staticPortraitSize,bubbleAssets,releaseBubbleAssets,bubbleY,bubbleGlyph,portraitBox,portraitCacheKey,portraitFrames,portraitSizes,protagonistGender,portraitIdentity,routes,pathTo,blank,apply,reconstruct,roleEntry,setRoleEntry,portraitSource,portraitCandidates,backgroundPath,clothOf:()=>null,Renderer,Player};
})();
