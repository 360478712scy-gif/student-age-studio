(function(root,factory){const api=factory(typeof module==='object'&&module.exports?require('./branches.js'):root.StudentAgeBranches);if(typeof module==='object'&&module.exports)module.exports=api;else root.StudentAgeTimeline=api;})(typeof window==='object'?window:globalThis,Branches=>{
'use strict';
const ids=v=>Array.isArray(v)?v.map(Number).filter(Number.isFinite):[],copy=v=>JSON.parse(JSON.stringify(v));
const branchApi=()=>Branches||globalThis.StudentAgeBranches;
const entries=(folders,parent)=>Object.entries(folders||{}).filter(([,f])=>f.kind==='condition'&&Number(f.parentTalkId)===Number(parent)).sort((a,b)=>a[1].branchId-b[1].branchId);
const internals=folders=>new Set(Object.values(folders||{}).filter(f=>f.kind==='condition').flatMap(f=>[f.routerId,f.exitId,f.endId]).map(Number));
const owner=(folders,id)=>Object.entries(folders||{}).find(([,f])=>ids(f.talkIds).includes(Number(id)))?.[0]||null;
const next=(doc,folders,id)=>ids(entries(folders,id)[0]?.[1]?.baseNext??doc.talks[id]?.nextTalk);
function targets(doc,c){
 if(c?.kind==='talk')return [Number(c.talkId)];
 if(c?.kind==='targets')return ids(c.targets);
 return [];
}
function reconcile(doc,folders){
 const kept=branchApi().cleanup(doc,folders),removed=[];
 for(const key of Object.keys(folders))if(!Object.hasOwn(kept,key)){delete folders[key];removed.push(key);}return removed;
}
function sync(doc,folders,parent,trusted=false){
 if(!trusted)reconcile(doc,folders);
 else for(const [key,f]of entries(folders,parent))if(!branchApi().conditionIntact(doc,f))delete folders[key];
 const group=entries(folders,parent);if(!group.length)return;
 const first=group[0][1],base=ids(first.baseNext),row=doc.talks[parent];if(!row)return;
 row.nextTalk=[first.routerId];row.nextTalk2=[];row.check=[];
 group.forEach(([,f],i)=>{
  f.baseNext=base.slice();f.endId=first.endId;
  const router=doc.talks[f.routerId],exit=doc.talks[f.exitId];
  router.nextTalk=[ids(f.talkIds)[0]||f.exitId];
  router.nextTalk2=Array.isArray(f.failureNext)?(ids(f.failureNext).length?ids(f.failureNext):[f.endId]):i+1<group.length?[group[i+1][1].routerId]:base.length?base.slice():[f.endId];
  exit.nextTalk=f.continuation?.kind==='following'?base.slice():targets(doc,f.continuation);
 });
}
function setFailure(doc,folders,folder,value){
 if(folder.kind!=='condition')throw Error('请选择条件分支。');
 if(value!==null&&(!Array.isArray(value)||ids(value).some(id=>!doc.talks[id]||id===Number(folder.parentTalkId)||internals(folders).has(id))))throw Error('请选择有效的失败对话。');
 folder.failureNext=value===null?null:ids(value);sync(doc,folders,folder.parentTalkId,true);
}
function setNext(doc,folders,id,value){
 const group=entries(folders,id);
 if(group.length){for(const [,f]of group)f.baseNext=ids(value);sync(doc,folders,id,true);}
 else doc.talks[id].nextTalk=ids(value);
}
const blank=id=>({id,content:'',roleIds:[],roles:[],option:[],check:[],effect:[],effect2:[],nextTalk:[],nextTalk2:[],highlights:[],screenEffect:[]});
function addCondition(doc,folders,parent,allocate){
 reconcile(doc,folders);
 const row=doc.talks[parent];if(!row)throw Error('请先选择一句对话。');
 if(branchApi().choices(row).length||row.miniGame?.length)throw Error('本句已有玩家选项或小游戏，请在对应对话夹内添加条件分支。');
 let group=entries(folders,parent);
 const make=(check,continuation,base,endId)=>{
  const branchId=Math.max(0,...entries(folders,parent).map(([,f])=>f.branchId))+1;
  const routerId=allocate();doc.talks[routerId]=blank(routerId);doc.talks[routerId].check=copy(check||[]);
  const exitId=allocate();doc.talks[exitId]=blank(exitId);
  const f={kind:'condition',parentTalkId:Number(parent),branchId,routerId,exitId,endId,baseNext:base.slice(),talkIds:[],continuation,collapsed:false};
  const key=parent+':branch:'+branchId;folders[key]=f;return {key,folder:f};
 };
 let endId,base;
 if(group.length){endId=group[0][1].endId;base=ids(group[0][1].baseNext);}
 else {
  base=ids(row.nextTalk);endId=allocate();doc.talks[endId]=blank(endId);
  if(row.check?.length){const success=base.slice();base=ids(row.nextTalk2);if(!base.length||!base[0])base=success.slice();make(row.check,{kind:'targets',targets:success},base,endId);}
 }
 const result=make([],{kind:'following'},base,endId);sync(doc,folders,parent,true);return result;
}
function insert(doc,folders,folder,row,after=null){
 const members=ids(folder.talkIds),index=after===null?members.length-1:members.indexOf(Number(after));
 if(after!==null&&index<0)throw Error('本句不属于当前对话夹。');
 const previous=doc.talks[members[index]],option=doc.options[folder.optionId];
 if(!folder.kind&&branchApi().optionParents(doc,folder.optionId).length>1)throw Error('该选项被多句共用，请先制作独立选项。');
 if(previous&&(branchApi().choices(previous).length||previous.miniGame?.length||(!entries(folders,previous.id).length&&(previous.check?.length||ids(previous.nextTalk2).length))))throw Error('请在本句的子分支中添加对话。');
 row.nextTalk=previous?next(doc,folders,previous.id):folder.kind==='condition'?[folder.exitId]:ids(option?.talkId);
 if(!row.nextTalk.length&&folder.continuation?.kind==='talk')row.nextTalk=targets(doc,folder.continuation);
 if(previous)setNext(doc,folders,previous.id,[row.id]);else if(option){option.talkId=[row.id];option.nextEvtId=0;}
 doc.talks[row.id]=row;members.splice(index+1,0,row.id);folder.talkIds=members;
 if(folder.kind==='condition')sync(doc,folders,folder.parentTalkId,true);
}
function setContinuation(doc,folders,folder,c){
 const B=branchApi(),members=ids(folder.talkIds),last=members.at(-1),tail=last?doc.talks[last]:null,option=doc.options?.[folder.optionId],dest=targets(doc,c),before=folder.continuation;
 if(dest.some(id=>members.includes(id)||id===folder.parentTalkId||!doc.talks[id]))throw Error('请选择对话夹以外的有效接续对话。');
 if(c.kind==='event'&&!doc.events[c.eventId])throw Error('后续事件不存在。');
 if(c.kind==='event'&&folder.kind==='condition'&&!tail)throw Error('请先在该分支中添加一句对话，再设置接续事件。');
 if(tail&&(folder.kind!=='condition'||c.kind==='event')&&(B.choices(tail).length||tail.miniGame?.length||(!entries(folders,last).length&&(tail.check?.length||ids(tail.nextTalk2).length))))throw Error('末句已有子分支，请设置子分支的接续。');
 if(before?.kind==='event')for(const row of [tail,option])if(row)B.queueEvent(row,before.eventId,false);
 if(option)option.nextEvtId=0;
 if(c.kind==='event'){
  if(tail){if(folder.kind!=='condition')setNext(doc,folders,last,[]);tail.option=[B.ending(tail)||1];B.queueEvent(tail,c.eventId);}
  else {option.talkId=[];B.queueEvent(option,c.eventId);}
 }else if(folder.kind!=='condition'){
  const to=c.kind==='following'?next(doc,folders,folder.parentTalkId):dest;
  if(tail){if(to.length&&B.ending(tail))tail.option=[];setNext(doc,folders,last,to);}else option.talkId=to;
 }else if(tail&&B.ending(tail)&&(dest.length||c.kind==='following'&&next(doc,folders,folder.parentTalkId).length))tail.option=[];
 folder.continuation=copy(c);if(folder.kind==='condition')sync(doc,folders,folder.parentTalkId,true);
}
function replace(doc,folders,from,to,except=new Set()){
 // Only rows that point at `from` are rewritten. Writing every row marks the whole table as edited, and
 // each later history snapshot and unsaved-change check then has to compare all of them.
 const repair=(r,key)=>{const old=r[key];if(Array.isArray(old)&&old.some(id=>Number(id)===from))r[key]=ids(old).flatMap((id,i)=>id!==from?[id]:old.length>1&&to.length>1?[ids(to)[i]??ids(to)[0]]:ids(to));};
 for(const t of Object.values(doc.talks))if(!except.has(Number(t.id))){repair(t,'nextTalk');repair(t,'nextTalk2');}
 for(const table of [doc.options,doc.events])for(const r of Object.values(table||{})){repair(r,'talkId');repair(r,'talkId2');}
 // 事件外的对话从用途里写的那一句开始播放：那一句换了位置，入口跟着换成新的第一句
 const first=Number(ids(to)[0])||0;if(first)for(const f of Object.values(doc.externalDialogueFolders||{}))for(const u of f?.uses||[])if(Number(u.entryId)===from)u.entryId=first;
 for(const f of Object.values(folders)){if(f.kind==='condition'){repair(f,'baseNext');repair(f,'failureNext');}if(f.continuation?.kind==='talk'&&Number(f.continuation.talkId)===from)f.continuation=to.length?{kind:'talk',talkId:to[0]}:{kind:'end'};if(f.continuation?.kind==='targets')repair(f.continuation,'targets');}
}
/* Options go on by themselves, each with its own lane, and meet again behind the line. Only those that do are led on when
   the line moves: an option that ends, starts another event or jumps elsewhere keeps its way. */
function ways(doc,folders,id){
 const B=branchApi(),list=B.choices(doc.talks[id]).map(o=>folders[B.key(id,o)]);
 if(list.some(f=>!f))throw Error('该段对话的选项直接指向其他对话，无法调整顺序。');return list;
}
const talkTo=f=>f.continuation?.kind==='talk'?Number(f.continuation.talkId):0;
function leadsTo(doc,folders,id,to){
 const own=ways(doc,folders,id);if(own.length)return own.some(f=>talkTo(f)===to);
 const n=next(doc,folders,id);return n.length===1&&n[0]===to;
}
/* Where the story goes on behind the last line of a stretch; `listed` is the line that stands there. */
function following(doc,folders,id,listed){
 const own=ways(doc,folders,id);if(!own.length)return next(doc,folders,id);
 const to=[...new Set(own.map(talkTo).filter(Boolean))];if(to.includes(listed))return [listed];
 if(to.length>1)throw Error('该段对话的选项接向不同位置，请先调整选项的接续。');return to;
}
function goOn(doc,folders,id,from,to){
 const own=ways(doc,folders,id);if(!own.length)return setNext(doc,folders,id,to);
 doc.talks[id].nextTalk=ids(to);
 for(const f of own){
  if(from?talkTo(f)!==from:f.continuation?.kind!=='end')continue;
  const last=ids(f.talkIds).at(-1),c=to.length?{kind:'talk',talkId:Number(to[0])}:{kind:'end'};
  if(last&&branchApi().choices(doc.talks[last]).length){goOn(doc,folders,last,from,to);f.continuation=c;}else setContinuation(doc,folders,f,c);
 }
}
/* A line with everything in its options and branches, in the order it is listed. */
function family(doc,folders,id,seen=new Set()){
 if(seen.has(Number(id)))return seen;seen.add(Number(id));
 for(const f of Object.values(folders))if(Number(f.parentTalkId)===Number(id))for(const t of ids(f.talkIds))family(doc,folders,t,seen);return seen;
}
const syncAll=(doc,folders)=>{for(const id of new Set(Object.values(folders).filter(f=>f.kind==='condition').map(f=>f.parentTalkId)))sync(doc,folders,id,true);};
// Apply already-resolved deletion destinations in one pass; untouched rows stay lazy.
function replaceMany(doc,folders,replacements){
 // Two ways on belong to the two protagonists: each takes its own when the line behind had two as well.
 const to=id=>Object.hasOwn(replacements,Number(id))?replacements[Number(id)]:[id];
 const repair=(r,key)=>{const old=r[key];if(!Array.isArray(old)||!old.some(id=>Object.hasOwn(replacements,Number(id))))return;const both=old.length>1&&old.every(id=>to(id).length);r[key]=old.flatMap((id,i)=>both&&to(id).length>1?[to(id)[i]??to(id)[0]]:to(id));};
 for(const t of Object.values(doc.talks)){repair(t,'nextTalk');repair(t,'nextTalk2');}
 for(const table of [doc.options,doc.events])for(const r of Object.values(table||{})){repair(r,'talkId');repair(r,'talkId2');}
 for(const f of Object.values(doc.externalDialogueFolders||{}))for(const u of f?.uses||[]){const at=Number(u.entryId);if(Object.hasOwn(replacements,at)&&Number(ids(to(at))[0]))u.entryId=Number(ids(to(at))[0]);}
 for(const f of Object.values(folders)){
  repair(f,'baseNext');repair(f,'failureNext');
  const c=f.continuation;if(c?.kind==='talk'&&Object.hasOwn(replacements,Number(c.talkId))){const to=replacements[Number(c.talkId)];f.continuation=to.length?{kind:'talk',talkId:to[0]}:{kind:'end'};}
  else if(c?.kind==='targets')repair(c,'targets');
 }
}
function reorder(doc,folders,order,source,target,after=false){
 source=Number(source);target=Number(target);if(source===target)return order.slice();
 const lane=owner(folders,source);if(lane!==owner(folders,target))throw Error('请在同一个对话夹内拖动；分支会跟随所属对话。');
 const hidden=internals(folders),all=order.filter(id=>doc.talks[id]&&!hidden.has(id)&&owner(folders,id)===lane);
 const start=all.indexOf(source),end=all.indexOf(target);if(start<0||end<0)throw Error('对话已变化。');
 let dest=end+(after?1:0);if(dest>start)dest--;if(dest===start)return order.slice();
 const lo=Math.min(start,dest),hi=Math.max(start,dest),segment=all.slice(lo,hi+1),last=segment.at(-1);
 for(let i=0;i<segment.length;i++){
  const t=doc.talks[segment[i]];
  if(!entries(folders,t.id).length&&(t.check?.length||ids(t.nextTalk2).length)||t.miniGame?.length)throw Error('该段对话存在原有条件出口，请先整理为左侧条件分支。');
  if(i<segment.length-1&&!leadsTo(doc,folders,t.id,segment[i+1]))throw Error('所选对话属于不同播放路线，无法合并排序。');
 }
 const tail=following(doc,folders,last,all[hi+1]);if(tail.some(id=>segment.includes(id)))throw Error('该段对话存在循环连接，无法直接排序。');
 const sorted=segment.slice();sorted.splice(sorted.indexOf(source),1);sorted.splice(dest-lo,0,source);
 // Internal links are rebuilt below. Outside entries keep pointing at the first
 // position of this sequence; references to other lines keep their identities.
 replace(doc,folders,segment[0],[sorted[0]],new Set([...segment,...hidden]));
 const before=new Map(segment.map((id,i)=>[id,segment[i+1]||tail[0]||0]));
 for(let i=0;i<sorted.length;i++)goOn(doc,folders,sorted[i],before.get(sorted[i]),i+1<sorted.length?[sorted[i+1]]:tail);
 if(lane){const f=folders[lane],a=f.talkIds.indexOf(segment[0]);f.talkIds.splice(a,segment.length,...sorted);if(f.kind==='condition')sync(doc,folders,f.parentTalkId,true);else doc.options[f.optionId].talkId=[f.talkIds[0]];}
 syncAll(doc,folders);
 // What is in the options and branches of a line moves along in the list.
 const place=new Map(order.map((id,i)=>[Number(id),i])),moved=sorted.flatMap(id=>[...family(doc,folders,id)].filter(t=>place.has(t)).sort((a,b)=>a===id?-1:b===id?1:place.get(a)-place.get(b))),set=new Set(moved);let at=0;
 return order.map(id=>set.has(Number(id))?moved[at++]:id);
}
// Move a simple authored line between lanes without changing its identity.
// Validate on the caller's private draft before committing an undoable edit.
function moveToFolder(doc,folders,order,source,key){
 source=Number(source);const row=doc.talks[source],folder=folders[key],lane=owner(folders,source);
 if(!row||!folder||internals(folders).has(source))throw Error('对话或对话夹已变化，请重新选择。');
 if(lane===key)return order.slice();
 if(source===Number(folder.parentTalkId))throw Error('无法将对话移入其所属的对话夹。');
 if(branchApi().choices(row).length||entries(folders,source).length||row.miniGame?.length||row.check?.length||ids(row.nextTalk2).length||ids(row.nextTalk).length>1)throw Error('本句带有分支出口，无法单独移入；可拖动分支中的普通对话。');
 if(ids(doc.talkOwners?.[source]).length>1)throw Error('本句被多个事件共用，无法单独移入对话夹。');
 for(const f of [folder,folders[lane]].filter(Boolean))if(f.kind!=='condition'&&branchApi().optionParents(doc,f.optionId).length>1)throw Error('该选项被多句共用，请先制作独立选项。');
 const following=next(doc,folders,source);
 if(following.includes(source))throw Error('本句存在循环连接，无法直接移动。');
 replace(doc,folders,source,following,new Set([source]));
 if(lane){const old=folders[lane];old.talkIds=ids(old.talkIds).filter(id=>id!==source);if(old.kind==='condition')sync(doc,folders,old.parentTalkId,true);}
 insert(doc,folders,folder,row);syncAll(doc,folders);
 const result=order.filter(id=>Number(id)!==source),previous=folder.talkIds.at(-2)??folder.parentTalkId;
 result.splice(result.indexOf(Number(previous))+1,0,source);
 folder.collapsed=false;return result;
}
function removeFolder(doc,folders,key){
 const removed=reconcile(doc,folders);
 const parentId=Number(key.split(':')[0]);
 if(removed.includes(key)||(key.includes(':branch:')&&!folders[key]))return {parentId,deleted:[],replacements:{}};
 const parent=doc.talks[parentId];
 if(!parent)throw Error('所属对话已不存在。');
 if(key.endsWith(':legacy')){parent.nextTalk=ids(parent.nextTalk2).filter(id=>id>0).length?ids(parent.nextTalk2):ids(parent.nextTalk);parent.nextTalk2=[];parent.check=[];return {parentId,deleted:[],replacements:{}};}
 const root=folders[key],conditional=root?.kind==='condition',optionId=Number(key.split(':')[1]);
 if(!root&&!ids(parent.option).includes(optionId))throw Error('该对话夹已不存在。');
 // Without its last option the line goes on where the options led; what it led to before it had any may be out of date.
 const landing=conditional?0:root?talkTo(root):ids(doc.options[optionId]?.talkId)[0]||0;
 const base=conditional?ids(root.baseNext):landing?[landing]:next(doc,folders,parentId),removedKeys=new Set([key]),dead=new Set(),optionIds=new Set();
 if(!conditional){parent.option=ids(parent.option).filter(id=>id!==optionId);optionIds.add(optionId);}
 const sharedOption=id=>branchApi().optionParents(doc,id).some(t=>!dead.has(t))||Object.values(doc.events||{}).some(e=>ids(e.options).includes(id));
 const collect=f=>{for(const id of ids(f.talkIds))dead.add(id);if(f.kind==='condition'){dead.add(Number(f.routerId));dead.add(Number(f.exitId));}else optionIds.add(Number(f.optionId));};
 if(root&&(conditional||!sharedOption(optionId)))collect(root);
 let changed=true;
 while(changed){changed=false;for(const [id,f]of Object.entries(folders))if(!removedKeys.has(id)&&dead.has(Number(f.parentTalkId))){removedKeys.add(id);collect(f);changed=true;}}
 // Sibling conditions share one end marker; retain it until the last branch is removed.
 for(const id of removedKeys){const f=folders[id];if(f?.kind==='condition'&&!Object.entries(folders).some(([other,g])=>!removedKeys.has(other)&&g.kind==='condition'&&g.endId===f.endId))dead.add(Number(f.endId));}
 for(const id of dead)for(const oid of ids(doc.talks[id]?.option))optionIds.add(oid);
 for(const id of removedKeys)delete folders[id];
 const continuation=base.filter(id=>!dead.has(id)),replacements={};
 for(const id of dead){delete doc.talks[id];replacements[id]=continuation.slice();}
 replaceMany(doc,folders,replacements);
 for(const oid of optionIds)if(!sharedOption(oid))delete doc.options[oid];
 if(conditional&&!entries(folders,parentId).length){parent.nextTalk=continuation;parent.nextTalk2=[];parent.check=[];}
 if(landing&&doc.talks[landing]&&!branchApi().choices(parent).length)parent.nextTalk=[landing];
 syncAll(doc,folders);
 return {parentId,deleted:[...dead],replacements};
}

return {ids,entries,internals,owner,next,setNext,setFailure,reconcile,sync,syncAll,family,blank,addCondition,insert,setContinuation,replace,replaceMany,reorder,moveToFolder,removeFolder};
});
