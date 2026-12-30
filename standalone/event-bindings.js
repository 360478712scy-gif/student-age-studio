/* Native ActionEvtCfg / ActionCfg and InteractCfg bindings, edited beside event types. */
(()=>{'use strict';const copy=v=>window.StudentAgeIndexedTalks?StudentAgeIndexedTalks.clone(v):JSON.parse(JSON.stringify(v));
const socialKinds={2:'favor',22:'topic',11:'date',521:'date',20:'relation',[-24]:'minigame'};
function displayType(e){return e?.studioSocial?.kind==='talk'?-2:e?.studioSocial?.kind==='date'||Number(e?.type)===521?11:Number(e?.type)||0;}
function socialDraft(event={}){const old=event.studioSocial||{},kind=old.kind||socialKinds[event.type];return {...old,kind,text:old.text||'',favor:old.favor??event.condition?.find(r=>r[0]===7&&r[1]===1&&r[2]===event.npc)?.[3]??0,title:event.title||'',maxcount:event.maxcount??1,repeat:(event.maxcount??1)>1,intimacy:old.intimacy??event.effect?.find(r=>r[0]===1&&r[1]===520)?.[2]??0,actionId:old.actionId||0,level:old.level||1};}
function removedKeys(owned,current,remembered=[]){const present=new Set((current||[]).map(JSON.stringify)),keys=new Set(remembered);for(const row of owned||[])if(Array.isArray(row)&&!present.has(JSON.stringify(row)))keys.add(row.slice(0,2).join(':'));return keys;}
function socialCommands(event,draft,npc){
 const previous=event.studioSocial||{},same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 // An event of the original, of a tool or of another mod has no note of its own yet: the favour it asks for is the one shown and changed here.
 const before=!event.studioSocial&&draft.kind==='favor'?(event.condition||[]).filter(r=>r[0]===7&&r[1]===1&&[Number(npc),Number(draft.wasNpc)].includes(Number(r[2]))):[];delete draft.wasNpc;
 const condition=(event.condition||[]).filter(r=>!before.includes(r)&&!([...(previous.conditions||[]),...(previous.entryConditions||[])]).some(v=>same(v,r))),effect=(event.effect||[]).filter(r=>!(previous.effects||[]).some(v=>same(v,r)));
 const disabled=removedKeys([...(previous.conditions||[]),...(previous.entryConditions||[])],event.condition,[...(previous.disabledConditions||[]),...(draft.disabledConditions||[])]);
 const disabledEffects=removedKeys(previous.effects,event.effect,[...(previous.disabledEffects||[]),...(draft.disabledEffects||[])]);
 const generatedConditions=[],generatedEffects=[];
 if(draft.kind==='favor'&&Number(npc)>0)generatedConditions.push([7,1,npc,Number(draft.favor)||0]);
 if(['topic','loveTalk','date'].includes(draft.kind)&&Number(npc)>0)generatedConditions.push([7,0,npc,520]);
 if(draft.kind==='topic'&&Number(draft.intimacy))generatedEffects.push([1,520,Number(draft.intimacy)]);
 for(let i=generatedConditions.length-1;i>=0;i--)if(disabled.has(generatedConditions[i].slice(0,2).join(':')))generatedConditions.splice(i,1);
 for(let i=generatedEffects.length-1;i>=0;i--)if(disabledEffects.has(generatedEffects[i].slice(0,2).join(':')))generatedEffects.splice(i,1);
 for(const r of generatedConditions)if(!condition.some(v=>same(v,r)))condition.push(r);
 for(const r of generatedEffects)if(!effect.some(v=>same(v,r)))effect.push(r);
 return {condition,effect,studioSocial:{...draft,disabledConditions:[...disabled],disabledEffects:[...disabledEffects],entryConditions:[],conditions:generatedConditions,effects:generatedEffects}};
}
// Talk-based native events execute TalkCfg effects, not EvtCfg.effect.
// Keep owned native links current, including when dialogue roots change outside the event form.
// The game runs an event's own effect when it has no dialogue, for notices (50/51) and state events (60 or displayType 1),
// and when the 漫展 (36), 生日派对 (37) or 上海世博会 (38) page opens the event, with or without dialogue.
function canEditEventEffects(event){return !event.studioGiftBindings?.length&&Number(event.type)!==110&&(!!event.content||[36,37,38,50,51,60].includes(Number(event.type))||Number(event.displayType)===1||(!event.talkId?.length&&!event.studioSocial));}
function syncSocialEffects(doc){
 for(const event of Object.values(doc.events||{})){
  if(event.studioSocial?.kind==='favor')syncSocialEntry(event);

  if(event.studioGiftBindings?.length){
   const desired=giftsForEvent(doc,event).filter(r=>(event.studioGiftBindings||[]).some(v=>Number(v.id)===r.id&&Number(v.index)===r.index));
   applyGifts(doc,event,desired,desired,rows=>{let id=Math.max(1000000,...Object.keys(rows).map(Number))+1;while(rows[id])id++;return id;});
  }
 }
 const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b),talks=doc.talks||{};
 // Respect deletions from the dialogue editor before relocating owned effects.
 for(const id of StudentAgeIndexedTalks.keysWithField(talks,'studioSocialEffects')){
  const t=talks[id];for(const [eventId,owned] of Object.entries(t.studioSocialEffects||{})){
   const e=doc.events?.[eventId],social=e?.studioSocial;if(!social)continue;
   const removed=(owned||[]).filter(r=>(social.effects||[]).some(v=>same(v,r))&&!(t.effect||[]).some(v=>same(v,r)));
   if(!removed.length)continue;
   social.disabledEffects=[...new Set([...(social.disabledEffects||[]),...removed.map(r=>r.slice(0,2).join(':'))])];
   social.effects=(social.effects||[]).filter(r=>!removed.some(v=>same(v,r)));
   e.effect=(e.effect||[]).filter(r=>!removed.some(v=>same(v,r)));
  }
 }

 for(const id of StudentAgeIndexedTalks.keysWithField(talks,'studioSocialEffects')){const t=talks[id];
  for(const [eventId,rows] of Object.entries(t.studioSocialEffects))for(const r of rows){const event=doc.events?.[eventId],manual=(event?.effect||[]).some(v=>same(v,r))&&!(event?.studioSocial?.effects||[]).some(v=>same(v,r));if(manual)continue;const i=(t.effect||[]).findIndex(v=>same(v,r));if(i>=0)t.effect.splice(i,1);}t.studioSocialEffects={};
 }
 const append=(t,eventId,rows)=>{if(!t)return;t.effect??=[];t.studioSocialEffects??={};const added=rows.filter(r=>!t.effect.some(v=>same(v,r)));t.effect.push(...copy(added));t.studioSocialEffects[eventId]??=[];t.studioSocialEffects[eventId].push(...copy(added));};
 for(const e of Object.values(doc.events||{})){
  const gift=e.studioGiftBindings?.length;
  // GiftEvtCfg enters ShowTalk directly: count entry, not completion, just like native ShowEvent.
  if(gift)for(const id of new Set(e.talkId||[]))append(talks[id],e.id,[[50,2,e.id,e.studioGiftCounterSlot,1]]);
  const effects=e.studioSocial?.effects||[];if(!effects?.length||e.content&&!gift)continue;
  const seen=new Set(),todo=[...(e.talkId||[])];while(todo.length){const id=todo.pop(),t=talks[id];if(!t||seen.has(id))continue;seen.add(id);
   const next=[...(t.nextTalk||[]),...(t.nextTalk2||[])].filter(v=>v>0),opts=(t.option||[]).map(id=>doc.options?.[id]).filter(Boolean);
   for(const o of opts)next.push(...(o.talkId||[]),...(o.talkId2||[]));
   if(!next.length&&!opts.length)append(t,e.id,effects);
   todo.push(...next.filter(v=>v>0));
  }
 }
}
function syncSocialEntry(event){
 const old=event.studioSocial.entryConditions||[],same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const disabled=removedKeys([...(event.studioSocial.conditions||[]),...old],event.condition,event.studioSocial.disabledConditions||[]);event.studioSocial.disabledConditions=[...disabled];
 event.condition=(event.condition||[]).filter(r=>!old.some(v=>same(v,r)));
 // mapId (and InteractCfg.map for chat) sets the event location. A 7/101
 // condition instead requires the NPC to already be there and can block entry.
 // The owned rows above also retire location checks generated by older versions.
 const rows=[];
 if(Number.isFinite(event.rate)&&event.rate<1)rows.push([0,1,event.rate<=0?-1:event.rate]);
 const added=rows.filter(r=>!disabled.has(r.slice(0,2).join(':'))&&!event.condition.some(v=>same(v,r)));event.condition.push(...added);event.studioSocial.entryConditions=copy(added);
}
function syncChat(doc,event){
 syncSocialEntry(event);
 event.type=2;event.maxcount=1;event.studioSocial.maxcount=1;
 const id=event.studioSocial.interactionId;if(!id)return;
 doc.interactions??={};
 doc.interactions[id]={...(doc.interactions[id]||{}),id,npc:event.npc,name:event.title,text:event.studioSocial.text||'',map:event.mapId?[event.mapId]:[],talkId:0,cond:[...copy((event.condition||[]).filter(r=>!(event.studioSocial.entryConditions||[]).some(v=>JSON.stringify(v)===JSON.stringify(r)))),[3,1,event.id,0,1]],effect:[]};
}
function giftConditions(doc,event){
 if(!Number.isInteger(event.studioGiftCounterSlot)){
  // Native event values are a dictionary; reserve an unused negative slot, independent of premise slots.
  const used=new Set();const visit=value=>{if(Array.isArray(value)){if((value[0]===111||value[0]===50&&[2,20].includes(value[1]))&&value[2]===event.id)used.add(value[3]);for(const v of value)visit(v);}else if(value&&typeof value==='object')for(const v of Object.values(value))visit(v);};for(const [key,value] of Object.entries(doc))if(key==='talks')for(const row of Object.values(value||{}))visit(window.StudentAgeRemoteTalks?.projection?.(row)||row);else visit(value);
  let slot=-1;while(used.has(slot))slot--;event.studioGiftCounterSlot=slot;
 }
 const rows=copy(event.condition||[]),count=Math.max(0,Number(event.maxcount)||0);
 rows.push([111,-1,event.id,event.studioGiftCounterSlot,count-1]);
 if(Number.isFinite(event.rate)&&event.rate<1)rows.push([0,1,event.rate<=0?-1:event.rate]);
 return rows;
}
function clearSocialBindings(doc,event,keep={}){const old=event.studioSocial||{};
 if(old.interactionId&&keep.kind!=='talk')delete doc.interactions?.[old.interactionId];
 if(old.unlockedActionId&&(keep.kind!=='relation'||keep.actionId!==old.actionId))delete doc.actions?.[old.unlockedActionId];
 if(old.minigameActionId&&(keep.kind!=='minigame'||keep.minigameActionId!==old.minigameActionId)){const row=doc.minigameActions?.[old.minigameActionId];if(row&&event.talkId?.includes(row.startTalk))row.startTalk=old.previousStartTalk||0;}
}
function applySocial(doc,event,state,refs,allocate){const r=state.social,previous=event.studioSocial;
 const miniId=r?.kind==='minigame'?Number(refs.PersonGrowCfg[event.npc].minigame)*100+Number(r.level):0;
 clearSocialBindings(doc,event,{...r,minigameActionId:miniId});
 if(!r){Object.assign(event,socialCommands(event,{},event.npc));return;}
 const chosen=copy(r);if(r.kind==='relation'&&!r.actionId)delete chosen.unlockedActionId;Object.assign(event,socialCommands(event,chosen,event.npc));
 if(r.kind==='talk'){
  const id=previous?.interactionId||allocate('InteractCfg',doc.interactions);event.studioSocial.interactionId=id;syncChat(doc,event);
 }
 if(r.kind==='date'){
  // 尚未选择约会行动时先记作行动触发，选定后再接到行动上
  const a=doc.actions[r.actionId]||refs.ActionCfg?.[r.actionId],pooled=!!a&&Number(a.evtType)>0&&!Number(a.minigameId)&&!Number(a.evtId);event.type=pooled?Number(a.evtType):4;if(a)event.studioSocial.nativeTrigger=pooled?'date-pool':'date-action';else delete event.studioSocial.nativeTrigger;
 }
 if(r.kind==='relation'&&r.actionId){
  const same=previous?.actionId===r.actionId,id=same&&previous.unlockedActionId||allocate('ActionCfg',doc.actions),source=copy(doc.actions[r.actionId]||refs.ActionCfg[r.actionId]);
  doc.actions[id]={...source,id,unlock:[],effect:[...(source.effect||[]),[40,-1,id]]};event.studioSocial.unlockedActionId=id;
  const unlock=[40,1,id];event.effect.push(unlock);event.studioSocial.effects.push(unlock);
 }
 if(r.kind==='minigame'){
  event.type=4;const id=refs.PersonGrowCfg[event.npc].minigame*100+r.level;
  event.studioSocial.minigameActionId=id;event.studioSocial.nativeTrigger='social-minigame';
 }
 if(previous?.interactionId&&r.kind!=='talk')delete doc.interactions[previous.interactionId];
}

function giftsForEvent(doc,event){
 const roots=new Set((event.talkId||[]).map(Number));
 const owned=event.studioGiftBindings||[];
 return Object.values(doc.giftEvents||{}).flatMap(row=>(row.npc||[]).flatMap((npc,index)=>{
  const note=owned.find(v=>Number(v.id)===Number(row.id)&&Number(v.index)===index&&(!v.npc||Number(v.npc)===Number(npc)));
  if(!note&&!(row.talkId?.[index]||[]).some(id=>roots.has(Number(id))))return [];
  return [{id:Number(row.id),index,npc:Number(npc),item:Number(row.item),type:Number(row.type?.[index])||0,itemName:note?.itemName,sourceName:note?.sourceName,itemTable:note?.itemTable}];
 }));
}
function resolveGiftSlots(doc,event,before,desired){
 before=[...before];desired=desired.map(r=>({...r}));
 // Native gift lookup takes the first matching recipient/item slot. Reuse an
 // existing unowned slot instead of appending a shadowed second entry.
 for(const r of desired)if(!r.id){const matches=Object.values(doc.giftEvents||{}).flatMap(row=>Number(row.item)===r.item?(row.npc||[]).flatMap((npc,index)=>Number(npc)===r.npc?[{id:Number(row.id),index}]:[]):[]);if(matches.length){if(matches.length>1||Object.values(doc.events||{}).some(e=>e!==event&&(e.studioGiftBindings||[]).some(b=>matches.some(m=>m.id===Number(b.id)&&m.index===Number(b.index)))))throw Error('这个人物和礼物已有送礼事件，请修改已有事件或选择其他礼物，避免游戏只触发其中一条。');Object.assign(r,matches[0]);before.push({...r});}}
 return {before,desired};
}
function applyGifts(doc,event,before,desired,allocate){
 ({before,desired}=resolveGiftSlots(doc,event,before,desired));doc.giftEvents??={};
 const conditions=desired.length?giftConditions(doc,event):[],original=copy(doc.giftEvents),groups=new Map();
 for(const r of before){const key=String(r.id);if(!groups.has(key))groups.set(key,new Set());groups.get(key).add(r.index);}
 for(const [id,indices]of groups){const row=doc.giftEvents[id];if(!row)continue;
  // Slot indexes belong to all events sharing this native row.
  for(const other of Object.values(doc.events||{})){if(other===event||!other.studioGiftBindings)continue;other.studioGiftBindings=other.studioGiftBindings.filter(v=>String(v.id)!==id||!indices.has(Number(v.index))).map(v=>String(v.id)===id?{...v,index:Number(v.index)-[...indices].filter(i=>i<Number(v.index)).length}:v);}
  for(const field of ['npc','talkId','type'])row[field]=(row[field]||[]).filter((_,i)=>!indices.has(i));}
 const owned=[];
 for(const r of desired){
  let row=doc.giftEvents[r.id];
  if(!row||row.npc.length&&(Number(row.item)!==r.item||JSON.stringify(row.cond||[])!==JSON.stringify(conditions))){
   const id=allocate(doc.giftEvents);row={...(original[r.id]||{}),id,npc:[],talkId:[],type:[],redpoint:original[r.id]?.redpoint??1};doc.giftEvents[id]=row;
  }
  row.item=r.item;row.cond=copy(conditions);const index=row.npc.length;
  while(row.type.length<index)row.type.push(0);
  row.npc.push(r.npc);row.talkId.push(copy(event.talkId||[]));row.type.push(r.type||0);
  owned.push({id:row.id,index,npc:r.npc,itemName:r.itemName,sourceName:r.sourceName,itemTable:r.itemTable});
 }
 for(const id of groups.keys())if(doc.giftEvents[id]&&!doc.giftEvents[id].npc?.length)delete doc.giftEvents[id];
 event.studioGiftBindings=owned;
}
window.StudentAgeEventBindings={canEditEventEffects,socialKinds,displayType,socialDraft,socialCommands,applySocial,clearSocialBindings,syncSocialEffects,syncChat,giftsForEvent,applyGifts,resolveGiftSlots};})();
