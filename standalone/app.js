'use strict';

(() => {
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
const h = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const IndexedTalks=window.StudentAgeIndexedTalks,Remote=IndexedTalks.Remote;
const clone = v => IndexedTalks.clone(v);
const ids = v => Array.isArray(v) ? v.map(Number).filter(Number.isFinite) : [];
const values = map => Object.values(map || {});
const Timeline=window.StudentAgeTimeline;
const Branches=window.StudentAgeBranches,HistoryExport=window.StudentAgeHistory;
const previewHistories=new Map(),eventGradeOverrides=new Map();
let externalSession=null;
const MAPS = ['talks','events','options','persons','faces','backgrounds','cgs','papers','actions','actionEvents','interactions','giftEvents','minigameActions'];
const fragment = decodeURIComponent(location.hash.slice(1));
const injected = window.STUDIO_TOKEN;
const token = injected && injected !== '__STUDIO_TOKEN__' ? injected : (fragment.startsWith('token=') ? fragment.slice(6) : fragment);
const S = {projects:[],project:null,doc:null,revision:null,localIds:{},catalogAvailable:false,selected:null,event:'all',
  order:[],premises:{},pinned:{talks:new Set(),options:new Set(),events:new Set()},catalogAll:{},branchFolders:{},folderOpen:{},activeFolder:null,undo:[],redo:[],coalesce:null,saved:'',savedOwners:null,dirty:false,saving:false,deleted:[],replacements:{},search:'',listStart:0,listAnchor:null,
  previewRole:null,face:0,cloth:0,grade:0,previewCG:false,connected:false,audios:[],audioLoading:false,bgmDraft:null,catalogIds:{},idMappings:{},autoRenumber:true,nativeRounds:{}};
try { localStorage.removeItem('studentAgeStudio.settings'); } catch (_) {}
const originalFetch=window.fetch.bind(window);
window.fetch=async function(input,options){
 const url=new URL(typeof input==='string'?input:input.url,location.href),write=url.origin===location.origin&&url.pathname.startsWith('/api/')&&String(options?.method||'GET').toUpperCase()==='POST',info=write&&Remote.info(S.doc?.talks),id=window.STUDIO_CURRENT_PROJECT?.();
 if(info){const headers=new Headers(options?.headers);headers.set('X-Studio-Talk-Generation',info.base.token);options={...options,headers};}
 const response=await originalFetch(input,options).catch(error=>{throw error?.name==='AbortError'||url.origin!==location.origin?error:Error('与编辑器服务的连接已中断，请稍后重试。');});
 if(info&&response.ok&&response.headers.get('X-Studio-Talk-Generation')===info.base.token){const epoch=Number(response.headers.get('X-Studio-Talk-Epoch'));if(epoch>(info.base.epoch||0)){info.base.epoch=epoch;info.base.revision=response.headers.get('X-Studio-Talk-Revision');}}
 const step=write&&response.headers.get('X-Studio-Write')?.split(':');if(step)window.Desk?.save?.wrote(id,step[0],step[1],url.pathname==='/api/save-all'?[]:(response.headers.get('X-Studio-Tables')||'').split(',').filter(Boolean));
 return response;
};


async function api(path, body) {
  const response = await fetch(path, {method:body === undefined ? 'GET' : 'POST',headers:{'X-Studio-Token':token,...(body === undefined ? {} : {'Content-Type':'application/json'})},body:body === undefined ? undefined : JSON.stringify(body)});
  const data = await window.STUDIO_ANSWER(response);
if(data.code==='save_warnings'&&window.STUDIO_SAVE_REVIEW)return STUDIO_SAVE_REVIEW.retry(data,path,body,api);  if (!response.ok || data.error) {const error=new Error(typeof data.error === 'string' ? data.error : data.message || '操作未完成，请重试。');error.code=data.code;error.status=response.status;throw error;}
  return data;
}
/* 没有名称的素材要翻遍整张表找同一张图的名称，查过的记下来；内容一改就重新查 */
const assetNames=new Map(),assetSeen=new Map();let assetTurn=0;window.addEventListener('studio-story-change',()=>{assetTurn++;});
function assetName(row,kind){
 const map={background:'backgrounds',cg:'cgs',portrait:'persons'}[kind],rows=kind==='audio'?S.audios:S.doc?.[map],id=row?.id,key=kind+':'+id,mark=id==null?null:[row.name,row.title,row.url].join('|');
 // 改过内容后，这张表真的变了才重新查
 const seen=assetSeen.get(kind);if(seen?.rows!==rows||map&&seen.turn!==assetTurn){const text=map?IndexedTalks.stringify(rows||null):'';if(seen?.rows!==rows||seen.text!==text)for(const k of [...assetNames.keys()])if(k.startsWith(kind+':'))assetNames.delete(k);assetSeen.set(kind,{rows,text,turn:assetTurn});}
 const hit=mark===null?null:assetNames.get(key);if(hit&&hit.mark===mark)return hit.name;
 const name=window.StudentAgeAssetNames.name(row,kind,IndexedTalks.rows?.(rows)??rows);if(mark!==null)assetNames.set(key,{mark,name});return name;
}
function assetUrl(path, projectId = S.project && S.project.id) {
  return '/api/assets?projectId='+encodeURIComponent(projectId || '')+'&path='+encodeURIComponent(path || '')+'&token='+encodeURIComponent(token);
}
function toast(message, type = '') {
  message=window.STUDIO_TELL(message);
  window.DeskSound?.note(message,type);
  const region=$('#toast-region'),last=region.firstElementChild,same=last&&last.className==='toast '+type&&last.textContent===String(message);
  const node = same ? last : document.createElement('div');clearTimeout(toast.timer);if(!same){node.className='toast '+type;node.textContent=message;region.replaceChildren(node);}
  // A modal <dialog> sits in the top layer above the page; a popover shown after it lands above the dialog.
  if(!same&&region.showPopover){try{if(region.matches(':popover-open'))region.hidePopover();region.showPopover();}catch{}}
  toast.timer=setTimeout(()=>{const gone=()=>{if(node.isConnected&&region.firstElementChild===node&&node.classList.contains('out')){node.remove();if(region.matches?.(':popover-open'))try{region.hidePopover();}catch{}}};node.classList.add('out');setTimeout(gone,240);}, type === 'error' ? 6500 : 2600);
}
function fail(error) {console.error(error); window.STUDIO_KEEP(error); toast(error,'error');}
window.STUDIO_REPORT_ERROR=error=>{(window.Desk.troubles||=[]).push({at:Date.now(),text:String(error?.message||error).slice(0,300)});window.Desk.troubles.splice(0,Math.max(0,window.Desk.troubles.length-20));return fail(error);};window.STUDIO_TOAST=(message,type='note')=>toast(message,type);
window.STUDIO_NOTIFY=(message,error=false)=>toast(message,error?'error':'');
let projectLoadSequence=0;
function projectBusy(value){S.projectOpening=value;document.querySelector('.workspace').inert=value;const main=$('#wk-main');if(main)main.inert=value;if(!value)storySelection.render();}
function projectFeedback(message,error=false,copyId=null){let node=$('#project-load-status');if(message===null){if(node)node.hidden=true;return;}if(!node){node=document.createElement('div');node.id='project-load-status';node.setAttribute('role','status');node.setAttribute('aria-live','polite');document.body.append(node);}node.hidden=false;node.dataset.state=error?'error':'loading';node.innerHTML=`<span>${h(message)}</span>${error&&copyId?'<button data-load-copy class="primary">创建副本后编辑</button>':''}${error?'<button data-load-close aria-label="关闭载入提示">关闭</button>':''}`;node.querySelector('[data-load-close]')?.addEventListener('click',()=>projectFeedback(null));node.querySelector('[data-load-copy]')?.addEventListener('click',()=>newProject(true,copyId));}
function talk() {return S.doc && S.doc.talks[S.selected] || null;}
function personName(id) {const p=S.doc && S.doc.persons[id];return p && p.name || (Number(id) === 0 ? '主角' : '人物 '+id);}
/* 游戏跳过没有文字的一句，它后面的选项也不出现：要写在选项前面的那一句单独写明 */
const blankText=t=>Branches.choices(t).length?'选项前的一句，尚未填写':'空白对话';
function speaker(t) {const speaking=ids(t.roleIds).filter(id=>id>=0);return t.roleName || (speaking.length ? speaking.map(personName).join('、') : '旁白');}
function talkText(row){return Remote.summary(row);}
function talkLabel(id) {const t=S.doc && S.doc.talks[id];return t ? speaker(t)+' · '+(talkText(t) || '空白对话').replace(/\n/g,' ').slice(0,35) : '外部对话 · '+id;}
window.addEventListener('studio-premise-created',e=>{const v=e.detail;if(S.project?.id!==v.projectId||!S.doc)return;S.premises[v.premise.id]=clone(v.premise);for(const entry of [...S.undo,...S.redo]){entry.premises??={};entry.premises[v.premise.id]=clone(v.premise);}if(S.saved){const saved=IndexedTalks.parse(S.saved);saved[4]??={};saved[4][v.premise.id]=clone(v.premise);S.saved=signatureFromParts(saved);}updateDirty();});
/* 先后里有几万个编号，多数改动碰不到它：与上次用过的逐个比较，没变就沿用写好的文字 */
function signatureFromParts(parts) {const doc=parts[0]?{...parts[0]}:null;if(doc)delete doc.talkOwners;const list=parts[1]||[],kept=signatureFromParts.kept||=[];let line=kept.find(k=>{if(k.list.length!==list.length)return false;for(let i=0;i<list.length;i++)if(k.list[i]!==list[i])return false;return true;});if(!line){kept.unshift(line={list:list.slice(),text:JSON.stringify(list)});kept.length=Math.min(kept.length,3);}const body=doc?'{'+Object.keys(doc).filter(k=>doc[k]!==undefined).map(k=>JSON.stringify(k)+':'+(k==='talks'||IndexedTalks.peek?.(doc[k])?IndexedTalks.stringify(doc[k]):JSON.stringify(doc[k]))).join(',')+'}':'null';return '['+[body,line.text,JSON.stringify(parts[2]||[]),JSON.stringify(parts[3]||{}),JSON.stringify(parts[4]||{}),JSON.stringify(parts[5]||{}),JSON.stringify(parts[6]||{talks:[],options:[],events:[]})].join(',')+']';}
function currentSignature() {return signatureFromParts([S.doc,S.order,S.deleted,S.replacements,S.premises,Object.fromEntries(Object.entries(S.branchFolders).map(([key,{collapsed,...folder}])=>[key,folder])),pinnedSnapshot()]);}
function pinnedSnapshot(){return {talks:[...S.pinned.talks].sort((a,b)=>a-b),options:[...S.pinned.options].sort((a,b)=>a-b),events:[...S.pinned.events].sort((a,b)=>a-b)};}
// Undo keeps up to 60 snapshots. On large mods the ownership map, local-id lists, reading order and
// person table are megabytes each, and one edit changes only a few entries of them. A snapshot keeps a
// shared base copy plus just the entries (or the array segment) that differ; restoring rebuilds a copy.
const snapshotBases=new Map(),DELTA_LIMIT=4000;
function sameValue(a,b){if(a===b)return true;if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;if(Array.isArray(a)){if(a.length!==b.length)return false;for(let i=0;i<a.length;i++)if(!sameValue(a[i],b[i]))return false;return true;}const keys=Object.keys(a);if(keys.length!==Object.keys(b).length)return false;for(const k of keys)if(!Object.hasOwn(b,k)||!sameValue(a[k],b[k]))return false;return true;}
function plainValue(value){return !!value&&typeof value==='object'&&!IndexedTalks.stats(value);}
function rebase(key,value){const base=Array.isArray(value)?value.slice():clone(value);snapshotBases.set(key,base);return base;}
function objectDelta(key,value){
 if(!plainValue(value)||Array.isArray(value))return {whole:clone(value)};
 let base=snapshotBases.get(key);if(!base||Array.isArray(base))return {base:rebase(key,value),changed:{},removed:[]};
 if(value===base)return {base,changed:{},removed:[]};
 const changed={},removed=[];let count=0;
 for(const k of Object.keys(value))if(!Object.hasOwn(base,k)||!sameValue(value[k],base[k])){changed[k]=clone(value[k]);if(++count>DELTA_LIMIT)break;}
 if(count<=DELTA_LIMIT)for(const k of Object.keys(base))if(!Object.hasOwn(value,k)){removed.push(k);if(++count>DELTA_LIMIT)break;}
 return count>DELTA_LIMIT?{base:rebase(key,value),changed:{},removed:[]}:{base,changed,removed};
}
function objectRestore(d){if(d.map)return clone(d.map);if(Object.hasOwn(d,'whole'))return clone(d.whole);const out=clone(d.base);for(const k of d.removed)delete out[k];for(const [k,v]of Object.entries(d.changed))out[k]=clone(v);return out;}
function arrayDelta(key,value){
 if(!Array.isArray(value)||value.some(v=>v&&typeof v==='object'))return {whole:clone(value)};
 let base=snapshotBases.get(key);if(!Array.isArray(base))base=rebase(key,value);
 const max=Math.min(base.length,value.length);let head=0;while(head<max&&base[head]===value[head])head++;
 let tail=0;while(tail<max-head&&base[base.length-1-tail]===value[value.length-1-tail])tail++;
 if(value.length-head-tail>DELTA_LIMIT||base.length-head-tail>DELTA_LIMIT){base=rebase(key,value);head=base.length;tail=0;}
 return {base,head,tail,middle:value.slice(head,value.length-tail)};
}
function arrayRestore(d){if(Object.hasOwn(d,'whole'))return clone(d.whole);return d.base.slice(0,d.head).concat(d.middle,d.base.slice(d.base.length-d.tail));}
function idsDelta(value){if(!plainValue(value)||Array.isArray(value))return {whole:clone(value)};return {lists:Object.fromEntries(Object.entries(value).map(([k,v])=>[k,arrayDelta('localIds.'+k,v)]))};}
function idsRestore(d){if(Object.hasOwn(d,'whole'))return clone(d.whole);return Object.fromEntries(Object.entries(d.lists).map(([k,v])=>[k,arrayRestore(v)]));}
let ownersSnapshotRef=null,ownersSnapshotDelta=null;
function seedOwnershipSnapshot(value){snapshotBases.set('doc.talkOwners',value);ownersSnapshotRef=value;ownersSnapshotDelta={base:value,changed:{},removed:[]};}
function ownershipSnapshotDelta(value){if(globalThis.StudentAgeEventOwnership?.isChart?.(value))return {map:value};if(value===ownersSnapshotRef&&ownersSnapshotDelta)return ownersSnapshotDelta;const delta=objectDelta('doc.talkOwners',value);ownersSnapshotRef=value;ownersSnapshotDelta=delta;return delta;}
// entry.doc keeps its usual shape (history scans read its tables); only the ownership map is a delta.
function unownedDoc(){if(!S.doc)return S.doc;const rest={...S.doc};delete rest.talkOwners;return rest;}
function restoredDoc(entry){const doc=entry.doc;if(entry.talkOwners)doc.talkOwners=objectRestore(entry.talkOwners);return doc;}
function snapshot(label,time=Date.now()) {const text=IndexedTalks.stringify(unownedDoc()),entry={label,time,externalFolder:externalSession?.folder,doc:null,talkOwners:S.doc&&Object.hasOwn(S.doc,'talkOwners')?ownershipSnapshotDelta(S.doc.talkOwners):null,order:arrayDelta('order',S.order),premises:clone(S.premises),branchFolders:clone(S.branchFolders),activeFolder:S.activeFolder,selected:S.selected,event:S.event,deleted:S.deleted.slice(),replacements:clone(S.replacements),pinnedIds:pinnedSnapshot(),idMappings:clone(S.idMappings||{}),localIds:idsDelta(S.localIds)};
 // 写成文字很快，拆回对象要慢几倍：真的要撤销、要对照时再拆
 Object.defineProperty(entry,'doc',{configurable:true,enumerable:true,get(){const doc=IndexedTalks.parse(text);Object.defineProperty(entry,'doc',{configurable:true,enumerable:true,writable:true,value:doc});return doc;},set(value){Object.defineProperty(entry,'doc',{configurable:true,enumerable:true,writable:true,value});}});return entry;}
function history(label, key) {
  invalidateStageMemo();
  stopLinePlayback(false);
  if(scenePlayer?.playing)scenePlayer.pause();if(scenePlayer)scenePlayer.historyStarted=false;
  stageAudio?.stop();
  if (key && key === S.coalesce) return;
  S.undo.push(snapshot(label)); if(S.undo.length>60) S.undo.shift();S.redo=[];S.coalesce=key || null;const other=window.Desk?.Work?.of(S.project?.id);if(other)other.future=[];
}
function editable() {
  if(S.segmentLoading){toast('正在读取该对话，请稍候。','note');return false;}
  if(S.projectOpening){toast('正在打开模组，请稍候。','note');return false;}
  if (!S.project) {toast('请先打开或新建模组。','note');return false;}
  if (!availableProject(S.project.id)||!isLocalProject(S.project)) {toast('订阅模组可以查看和预演；复制为本地副本后即可编辑。','note');return false;}
  return true;
}
function premisePair(row,writer=false){return Array.isArray(row)&&row.length>=5&&(Number(row[0])===50&&[2,20].includes(Number(row[1]))||!writer&&Number(row[0])===111)?Number(row[2])+':'+Number(row[3]):null;}
function premiseWriters(value,result=new Set()){if(Remote.nodeInfo(value))value=Remote.projection(value);const pair=premisePair(value,true);if(pair)result.add(pair);else if(value&&typeof value==='object')for(const child of Object.values(value))premiseWriters(child,result);return result;}
// A premise created on a dialogue line is held by that line itself (the game records reached talks natively);
// legacy premises are held by their [50,2,event,slot,1] effect rows.
function premiseHolders(value){
 const definitions=values(S.premises);if(!definitions.length)return new Set();
 // Reached-line premises need an ID lookup; only legacy effect-based premises need a deep scan.
 const result=definitions.some(p=>!Number.isInteger(p?.talkId))?premiseWriters(value):new Set();
 for(const p of definitions)if(Number.isInteger(p?.talkId)&&(value?.talks?Object.hasOwn(value.talks,String(p.talkId)):Number(value?.id)===p.talkId))result.add(p.eventId+':'+p.slot);
 return result;
}
function stripPremise(value,pairs){if(!pairs.size)return value;if(Remote.nodeInfo(value)){for(const child of Object.values(Remote.projection(value)))stripPremise(child,pairs);return value;}if(Array.isArray(value)){for(let i=value.length-1;i>=0;i--)if(pairs.has(premisePair(value[i])))value.splice(i,1);else stripPremise(value[i],pairs);}else if(value&&typeof value==='object')for(const child of Object.values(value))stripPremise(child,pairs);return value;}
window.STUDIO_STRIP_PREMISES=stripPremise;
function removePremises(keys){const pairs=new Set();for(const key of keys){const p=S.premises[key];if(p){pairs.add(p.eventId+':'+p.slot);delete S.premises[key];}}stripPremise(S.doc,pairs);return pairs;}
function cleanLostPremises(before){const after=premiseHolders(S.doc);removePremises(Object.keys(S.premises).filter(key=>{const p=S.premises[key],pair=p.eventId+':'+p.slot;return (!Number.isInteger(p.talkId)&&!S.doc.events[p.eventId])||before.has(pair)&&!after.has(pair);}));}
async function deletePremise(rowOrId){
 if(!editable())return false;await Remote.ensure(S.doc.talks);const p=Array.isArray(rowOrId)?values(S.premises).find(p=>premisePair(rowOrId)===p.eventId+':'+p.slot):S.premises[rowOrId];if(!p)throw Error('只能删除本模组创建的前提。');
 const response=await api('/api/premises/references',{projectId:S.project.id,eventId:p.eventId,slot:p.slot,talkId:p.talkId,...Object.fromEntries(MAPS.map(k=>[k,S.doc[k]]))});
 const accepted=await window.Desk.ask({title:'删除前提',text:(response.references.length?response.references.join('、')+' 引用了前提“'+p.name+'”。\n':'')+'前提“'+p.name+'”及对应的条件与效果将一并移除。',yes:'删除',danger:true});if(!accepted)return false;
 // Flush other editors first, then atomically save definition and all references.
 if(!await window.STUDIO_NAV.saveAll())return false;
 const key=Object.keys(S.premises).find(k=>S.premises[k].eventId===p.eventId&&S.premises[k].slot===p.slot);if(key===undefined)return true;
 mutate('删除前提',()=>removePremises([key]));if(!await save())return false;
 window.dispatchEvent(new CustomEvent('studio-premises-removed',{detail:{pairs:[p.eventId+':'+p.slot],revision:S.revision,projectId:S.project.id}}));return true;
}
window.STUDIO_DELETE_PREMISE=deletePremise;
/* 这一步新写了哪几句。整份换过（撤销、调整先后）时，与换之前的那一份比较 */
function freshLines(info,mark){const now=Remote.info(S.doc.talks);return !now?[]:now===info?info.born(mark):[...now.edited()].filter(id=>now.has(id)&&!info.existed(id,mark));}
function eventRoots(e,doc=S.doc){return [...ids(e.talkId),...ids(e.options).flatMap(id=>[...ids(doc.options[id]?.talkId),...ids(doc.options[id]?.talkId2)])];}
function mutate(label, fn, key=null, redraw=true) {
 if(!editable())return false;
 history(label,key);
 displayMemo=null;
 const writers=premiseHolders(S.doc);
 const info=Remote.info(S.doc.talks),mark=info?.linkLog.length,beforeKeys=info?null:Object.keys(S.doc.talks),beforeStamp=linkStamp();
 const endsBefore=currentEndings();
 const entryBefore=talk()&&!talk().roles?.length?{...talk(),roles:[],roleIds:[...(talk().roleIds||[])]}:null;
 fn();
 displayMemo=null;
 if(entryBefore&&talk()?.id===entryBefore.id&&talk().roles?.length){const beforeDoc={...S.doc,talks:{...S.doc.talks,[entryBefore.id]:entryBefore}};StudentAgeScene.preserveImplicitEntries(entryBefore,talk(),currentStage(false,beforeDoc));}
 const afterStamp=linkStamp(),fresh=info?freshLines(info,mark):null;
 carryEndings(endsBefore);
 const newLines=info?fresh.length>0:true,linksChanged=info?beforeStamp!==afterStamp:true;
 const beforeIds=info?((newLines||linksChanged)?{fresh,has:id=>!fresh.includes(String(id))}:null):new Set(beforeKeys);
 syncOwnership(beforeIds);
 syncExternal(beforeIds);
 if(beforeIds)carryMusic(beforeIds,fresh);
 cleanLostPremises(writers);
 reconcileStoryClaims();
 // 连着写几句时由 writeLine 一起重画，是否与已保存的相同也等停下来再逐字对照
 if(mutate.held){invalidateStageMemo();updateTextDirty();if(redraw)mutate.due=true;}else{updateDirty();if(redraw)render();}
 if(linksChanged||newLines)scheduleRenumber();
 return true;
}
/* ── 结尾 ── 每条路径的最后一句挂着游戏共用的“确定”。没有它，同一回合排在后面的事件不会接着播放。
   作者不用管：后面加了新内容，“确定”自动移到新的最后一句；保存时给缺少的补上 */
const blankLine=t=>!Remote.hasText(t)&&!t.effect?.length&&!t.check?.length&&!t.miniGame?.length&&!Branches.choices(t).length;
function deadEnd(id,seen=new Set()){const t=S.doc.talks[id];if(!t||seen.has(Number(id)))return true;seen.add(Number(id));if(Branches.choices(t).length||t.miniGame?.length||t.check?.length)return false;return [...ids(t.nextTalk),...ids(t.nextTalk2)].every(n=>!(n>0)||!S.doc.talks[n]||blankLine(S.doc.talks[n])&&deadEnd(n,seen));}
function currentEndings(){if(!S.doc||S.event==='all'&&!externalSession)return [];const out=[],info=Remote.info(S.doc.talks);for(const id of externalSession?externalScope():shownWith(S.event)){const list=info?info.read(String(id),'option'):S.doc.talks[id]?.option;if(list?.length){const end=Branches.ending({option:list});if(end)out.push([Number(id),end]);}}return out;}
function carryEndings(before){for(const [id,end]of before){const t=S.doc.talks[id];if(!t||!Branches.ending(t)||deadEnd(id))continue;t.option=Branches.choices(t);let at=id;const seen=new Set();while(!seen.has(at)){seen.add(at);const next=ids(S.doc.talks[at].nextTalk).find(n=>S.doc.talks[n]&&!blankLine(S.doc.talks[n]));if(!next||Branches.choices(S.doc.talks[at]).length)break;at=next;}const last=S.doc.talks[at];if(at!==id&&!ids(last.option).length&&deadEnd(at)){last.option=[end];const go=Branches.queuedEvent(t);if(go){Branches.queueEvent(t,go,false);Branches.queueEvent(last,go);}}}}
function closeEnds(){
 const before=savedState().doc,touched=new Set();for(const id of Remote.info(S.doc.talks)?Remote.changed(S.doc.talks,before.talks):Object.keys(rowDelta(S.doc.talks,before.talks)?.set||{}))for(const e of ids(S.doc.talkOwners?.[id]))touched.add(e);for(const id of Object.keys(rowDelta(S.doc.events,before.events)?.set||{}))touched.add(Number(id));
 for(const id of touched){
  const e=S.doc.events[id];if(!e||S.catalogAll?.events?.has(String(id))||S.catalogIds?.events?.has(String(id)))continue;
  // 游戏把缺少的数字当作 0：次数为 0 的事件永远不会触发
  for(const [k,v]of [['type',0],['npc',0],['mapId',0],['rate',1],['maxcount',1]])if(e[k]===undefined)e[k]=v;for(const k of ['talkId','condition','effect'])if(!Array.isArray(e[k]))e[k]=[];
  if([30,50,51].includes(Number(e.type)))continue;for(const tid of graphOrder(eventRoots(e))){const t=S.doc.talks[tid];if(!t||S.catalogTalkIds?.has(Number(tid))||ids(t.option).length||t.check?.length||t.miniGame?.length||!Remote.hasText(t)||!deadEnd(tid))continue;t.option=[1];}
 }
}
/* 写完一步，新句子接进所在的背景音乐范围。带着别的音乐的不接 */
function carryMusic(before,keys=Object.keys(S.doc.talks)){
 if(!S.doc.audioCues?.bgm?.length||!externalSession&&S.event==='all')return;const hidden=Timeline.internals(S.branchFolders),fresh=new Set((keys||Object.keys(S.doc.talks)).filter(id=>!before.has(String(id))).map(Number).filter(id=>!hidden.has(id)));if(!fresh.size)return;
 const scope=externalSession?new Set(externalScope()):shownWith(S.event);stretchMusic(S.doc.audioCues,fresh,S.order.filter(id=>scope.has(id)&&!hidden.has(id)&&S.doc.talks[id]),(id,_,g)=>{
  const t=S.doc.talks[id],audio=Number(t.audio);if(!audio||Number(S.audios.find(a=>Number(a.id)===audio)?.type)===2)return true;if(audio!==Number(g.audioId))return false;t.audio=0;return true;});
}
let textDirtyTimer=null,textSearchTimer=null;
function updateTextDirty(){
 // Input changes the live row immediately. Full-document comparison waits for a pause.
 S.dirty=true;renderChrome();clearTimeout(textDirtyTimer);window.dispatchEvent(new Event('studio-story-change'));
 textDirtyTimer=setTimeout(()=>{textDirtyTimer=null;updateDirty();},600);
}
function ownersDiffer(){if(!S.doc)return false;const a=S.doc.talkOwners||null,b=S.savedOwners||null;return a!==b&&!(globalThis.StudentAgeEventOwnership?.same?.(a,b)??sameValue(a,b));}
function updateDirty() {if(S.replaced?.length&&!inflight){const left=new Set(replacedNow().map(r=>r.x));S.replaced=S.replaced.filter(x=>left.has(x));}queueMicrotask(()=>window.dispatchEvent(new Event('studio-story-change')));clearTimeout(textDirtyTimer);textDirtyTimer=null;invalidateStageMemo();S.dirty=S.doc !== null && (currentSignature() !== S.saved||ownersDiffer()||Object.values(S.idMappings||{}).some(m=>Object.keys(m).length));renderChrome();}
function restore(entry) {
 const between=t=>{const was=S.idMappings?.[t]||{},to=entry.idMappings?.[t]||{},out={};for(const k of new Set([...Object.keys(was),...Object.keys(to)])){const a=Number(was[k]??k),b=Number(to[k]??k);if(a!==b)out[a]=b;}return out;},moved=between('EvtCfg'),lines=between('TalkCfg');
 if(externalSession&&entry.externalFolder!==undefined)externalSession.folder=entry.externalFolder;S.doc=restoredDoc(entry);seedOwnershipSnapshot(S.doc?.talkOwners||{});S.order=arrayRestore(entry.order);S.premises=entry.premises||{};S.branchFolders=entry.branchFolders||{};S.activeFolder=entry.activeFolder||null;S.selected=entry.selected;S.event=entry.event;S.deleted=entry.deleted;S.replacements=entry.replacements;S.pinned=Object.fromEntries(['talks','options','events'].map(k=>[k,new Set(entry.pinnedIds?.[k]||[])]));S.idMappings=clone(entry.idMappings||{});if(entry.localIds)S.localIds=idsRestore(entry.localIds);S.coalesce=null;
 if(Object.keys(moved).length){window.Desk?.plot?.hold?.();window.dispatchEvent(new CustomEvent('studio-events-renumbered',{detail:moved}));}if(Object.keys(lines).length)window.dispatchEvent(new CustomEvent('studio-lines-renumbered',{detail:lines}));reconcileStoryClaims();updateDirty();render();
}
function undo() {if(!S.undo.length||S.saving||rebasing)return;const e=S.undo.pop();S.redo.push(snapshot(e.label,e.time));restore(e);toast('已撤销：'+e.label);}
function redo() {if(!S.redo.length||S.saving||rebasing)return;const e=S.redo.pop();S.undo.push(snapshot(e.label,e.time));restore(e);toast('已重做：'+e.label);}
/* 大模组打开以后，趁空闲一点一点备好归属索引；备好之前照旧整份重算，之后每次修改只算变了的几句 */
let keptBase=null;
async function prepareOwners(){
  const base=Remote.info(S.doc?.talks)?.base,O=StudentAgeEventOwnership;if(!base||base===keptBase)return;keptBase=base;const start=S.doc.talkOwners,job=O.prepare?.(S.doc,S.branchFolders);if(!job)return;
  for(let step=null;;){
    await new Promise(done=>window.requestIdleCallback?requestIdleCallback(done,{timeout:250}):setTimeout(done,30));if(keptBase!==base)return;if(Remote.info(S.doc?.talks)?.base!==base){keptBase=null;return;}
    const from=performance.now();while(!step?.done&&performance.now()-from<5)step=job.next();if(!step?.done||S.saving||rebasing)continue;
    const same=new Map([[start,step.value]]),turn=o=>{if(!o||O.isChart(o))return o;if(!same.has(o))same.set(o,O.redraw(step.value,o));return same.get(o);};S.doc.talkOwners=turn(S.doc.talkOwners);S.savedOwners=turn(S.savedOwners);displayMemo=displayKept=ownersSynced=null;return;
  }
}
for(const event of ['studio-project-ready','studio-story-change'])window.addEventListener(event,()=>void prepareOwners().catch(error=>console.error(error)));
function links(t) {
  const out=[...ids(t.nextTalk),...ids(t.nextTalk2)];
  for(const oid of ids(t.option)){const o=S.doc.options[oid];if(o)out.push(...ids(o.talkId),...ids(o.talkId2));}
  return out;
}
function graphOrder(starts,doc=S.doc) {
  const quick=globalThis.StudentAgeEventOwnership?.order?.(doc,starts);if(quick)return quick;
  const seen=new Set(),out=[],stack=starts.slice().reverse(),talks=Remote.routingTable(doc.talks);
  while(stack.length){const id=Number(stack.pop());if(seen.has(id))continue;const row=talks[id];if(!row)continue;seen.add(id);out.push(id);stack.push(...links(row).reverse());}
  return out;
}
function initialOrder(doc=S.doc) {
  const roots=values(doc.events).flatMap(e=>eventRoots(e,doc));
  const ordered=graphOrder(roots,doc),set=new Set(ordered);
  for(const id of (Remote.info(doc.talks)?.keys()||Object.keys(doc.talks)).map(Number).sort((a,b)=>a-b))if(!set.has(id))ordered.push(id);
  return ordered;
}
// One render pass asks for the same ownership map several times; reuse it until the current task ends.
// The map follows links only: which lines exist, where they and the options lead, event entries and folders.
// While those agree it is also kept across tasks, so selecting a line or opening an event does not walk the
// whole mod again. In-place edits are invisible to an identity check, hence the stamp (segmented tables only).
let displayMemo=null;
let displayKept=null,ownersSynced=null;
function linkStamp(){
  const info=Remote.info(S.doc?.talks);if(!info)return null;
  const links=(table,fields)=>{const kept=IndexedTalks.shape(table,fields);if(kept!==null)return kept;const out={};for(const [id,row]of Object.entries(table||{}))out[id]=fields.map(f=>ids(row?.[f]));return out;};
  return info.linkVersion+'|'+JSON.stringify([links(S.doc.events,['talkId','options']),links(S.doc.options,['talkId','talkId2']),Object.entries(S.branchFolders).map(([key,{collapsed,...folder}])=>[key,folder])]);
}
function cacheEventDisplay(value,stamp=linkStamp()){
  const shown=displayKept&&displayKept.value===value&&displayKept.shown||new Map(),memo={doc:S.doc,folders:S.branchFolders,value,shown};displayMemo=memo;displayKept=stamp===null?null:{talks:S.doc.talks,stamp,value,shown};
  queueMicrotask(()=>{if(displayMemo===memo)displayMemo=null;});return value;
}
function eventDisplay(){
  if(displayMemo?.doc===S.doc&&displayMemo.folders===S.branchFolders)return displayMemo.value;
  const keeper=StudentAgeEventOwnership.keeperOf?.(S.doc);if(keeper){keeper.update(S.doc,S.branchFolders);return cacheEventDisplay(keeper,null);}   // 大模组只重算变了的那几片
  const stamp=linkStamp();
  if(stamp!==null&&displayKept?.talks===S.doc.talks&&displayKept.stamp===stamp)return cacheEventDisplay(displayKept.value,stamp);
  return cacheEventDisplay(StudentAgeEventOwnership.display(S.doc,S.branchFolders),stamp);
}
// Ownership follows the same links, and recomputing it from its own result changes nothing unless the edit
// added lines (a new line is anchored to the current event once). An edit that leaves links alone, such as a
// speaker, staging or effect change, therefore keeps the map of the previous edit.
function syncOwnership(beforeIds){
  if(StudentAgeEventOwnership.keeperOf?.(S.doc))return cacheEventDisplay(StudentAgeEventOwnership.sync(S.doc,S.branchFolders,S.event,beforeIds||undefined),null);
  const stamp=linkStamp(),kept=ownersSynced;
  if(stamp!==null&&kept&&kept.talks===S.doc.talks&&kept.owners===S.doc.talkOwners&&kept.stamp===stamp&&displayKept?.talks===S.doc.talks&&displayKept.stamp===stamp)return cacheEventDisplay(displayKept.value,stamp);
  const report={},display=StudentAgeEventOwnership.sync(S.doc,S.branchFolders,S.event,beforeIds,report);
  ownersSynced=stamp===null||report.anchored?null:{talks:S.doc.talks,owners:S.doc.talkOwners,stamp};
  return cacheEventDisplay(display,stamp);
}
function seedOwnershipDisplay(shown){
  const stamp=linkStamp();
  ownersSynced=stamp===null?null:{talks:S.doc.talks,owners:S.doc.talkOwners,stamp};
  displayKept=stamp===null?null:{talks:S.doc.talks,stamp,value:shown};
}
function shownWith(eventId){
  const display=eventDisplay(),want=eventId==='all'?null:Number(eventId),memo=displayMemo,owners=S.doc.talkOwners,key=String(want);
  const cached=memo?.shown?.get(key);if(cached?.owners===owners)return new Set(cached.allowed);
  const quick=typeof display.shownWith==='function'?display.shownWith(want,owners):null;if(quick){if(memo)(memo.shown??=new Map()).set(key,{owners,allowed:quick});return new Set(quick);}
  // 几万句的表逐项列出很慢，按编号逐个取快得多；先后与逐项列出时相同
  const info=Remote.info(S.doc.talks);if(info&&typeof display.shownWith!=='function'){const mine=owners||{},fits=want===null?l=>l.some(e=>S.doc.events[e]):l=>l.includes(want),beside=[],rest=[];for(const key of info.keys()){const a=display[key],b=mine[key];if(a&&fits(a))beside.push(Number(key));else if(b&&fits(b))rest.push(Number(key));}const all=new Set([...beside,...rest]);if(memo)(memo.shown??=new Map()).set(key,{owners,allowed:all});return new Set(all);}
  const allowed=new Set();
  const take=(id,owners)=>{if(want===null?owners.some(e=>S.doc.events[e]):owners.includes(want))allowed.add(Number(id));};
  for(const [id,owners] of Object.entries(typeof display.shownWith==='function'?display.display():display))take(id,owners);
  for(const [id,owners] of Object.entries(S.doc.talkOwners||{}))take(id,owners||[]);
  if(memo)(memo.shown??=new Map()).set(key,{owners,allowed});
  return new Set(allowed);
}
/* 按整份剧本的先后排好给定的几句。一个事件的句子通常连成一段：找到一句再向两边延伸，不必逐个看过几万句 */
function inOrder(wanted,order=S.order){
 if(wanted.size*16>order.length)return order.filter(id=>wanted.has(id));const left=new Set(wanted),runs=[];
 for(const id of wanted){if(!left.has(id))continue;left.delete(id);const at=order.indexOf(id);if(at<0)continue;if(runs.length>40)return order.filter(id=>wanted.has(id));let a=at,b=at;while(a>0&&left.delete(order[a-1]))a--;while(b+1<order.length&&left.delete(order[b+1]))b++;runs.push([a,b+1]);}
 return runs.sort((x,y)=>x[0]-y[0]).flatMap(([a,b])=>order.slice(a,b));
}
function visibleIds() {
  if(externalSession){const hidden=Timeline.internals(S.branchFolders);return externalScope().filter(id=>!hidden.has(id)&&(!S.search||StudentAgeSearch.matches(S.search,id,speaker(S.doc.talks[id]),talkText(S.doc.talks[id]))));}
  const hidden=Timeline.internals(S.branchFolders),allowed=shownWith(S.event);let list=inOrder(allowed).filter(id=>!hidden.has(id)&&S.doc?.talks[id]);
  if(S.search){if(Remote.info(S.doc.talks)){requestTalkSearch();list=list.filter(id=>S.segmentSearch?.has(String(id)));}else{const q=S.search.toLocaleLowerCase();list=list.filter(id=>{const t=S.doc.talks[id];return StudentAgeSearch.matches(q,id,speaker(t),t.content);});}}
  return list;
}
let searchSequence=0,searchStamp='';
function requestTalkSearch(){
 const rows=S.doc.talks,info=Remote.info(rows);if(!info)return;
 const query=S.search,stamp=IndexedTalks.stringify([rows,query,S.doc.persons]);if(stamp===searchStamp)return;searchStamp=stamp;
 const sequence=++searchSequence,project=S.project.id;
 (async()=>{const found=await Remote.contentSearch(rows,query);
 for(const id of Object.keys(rows))if(StudentAgeSearch.matches(query,id,speaker(rows[id])))found.add(id);
 if(sequence!==searchSequence||S.doc?.talks!==rows)return;S.segmentSearch=found;renderList();
 })().catch(error=>{if(sequence===searchSequence){searchStamp='';fail(error);}});
}
/* 选中的一句总是完整露在剧本栏里 */
let shownTalk=null;
function seatSelectedTalk(){const n=document.querySelector('#talk-list .talk-card.selected');if(!n)return false;const l=$('#talk-list'),a=l.getBoundingClientRect(),b=n.getBoundingClientRect();if(b.top<a.top+4)l.scrollTop-=a.top+4-b.top;else if(b.bottom>a.bottom-12)l.scrollTop+=Math.min(b.bottom-a.bottom+12,b.top-a.top-4);return true;}
/* 没有画出来的卡片先按估计的高度占位，画出来以后再对一次 */
function showSelectedTalk(){if(shownTalk===S.selected||!seatSelectedTalk())return;const id=shownTalk=S.selected;let left=2;const again=()=>requestAnimationFrame(()=>{if(S.selected!==id)return;seatSelectedTalk();if(--left)again();});again();}
function updateSelectedTalkView(){if(typeof document.querySelectorAll!=='function')return false;const next=document.querySelector('#talk-list .talk-card[data-id="'+S.selected+'"]');if(!next?.classList)return false;for(const card of document.querySelectorAll('#talk-list .talk-card.selected')){card.classList.remove('selected');card.setAttribute('aria-pressed','false');}next.classList.add('selected');next.setAttribute('aria-pressed','true');for(const node of document.querySelectorAll('#talk-list .branch-folder.active-folder'))node.classList.remove('active-folder');if(S.activeFolder)for(const node of document.querySelectorAll('#talk-list .branch-folder'))if(node.dataset.folder===S.activeFolder){node.classList.add('active-folder');break;}S.listAnchor=S.selected;showSelectedTalk();renderChrome();renderEditor();renderPreview();storySelection.render();const editor=$('#editor-scroll');if(editor.scrollTop)editor.scrollTo({top:0});return true;}
function selectTalk(id) {
  enteredAt=null;
  stopLinePlayback(false);
  stageAudio?.stop();
  if(scenePlayer)scenePlayer.historyStarted=false;S.selected=Number(id);S.activeFolder=Branches.ownedBy(S.branchFolders,S.selected);if(S.activeFolder)S.folderOpen[S.activeFolder]=true;S.coalesce=null;const t=talk();if(t){const role=ids(t.roleIds).find(x=>x>=0);if(role!==undefined)S.previewRole=role;else if(Array.isArray(t.roles)&&t.roles.length)S.previewRole=Number(t.roles[0][0]);syncFaceFromTalk();}if(S.segmentLoading||!Remote.ready(S.doc?.talks,S.selected)||!updateSelectedTalkView()){render();$('#editor-scroll').scrollTo({top:0});}else Remote.pin(S.doc.talks,S.selected);
}
function syncFaceFromTalk() {const actor=currentStage().roles[S.previewRole];S.face=actor?.face??0;S.cloth=actor?.cloth??0;S.previewCG=false;}

const storyClaims=new Map();
function reconcileStoryClaims(){
 for(const [id,claim]of storyClaims){if(claim.project!==S.project?.id){STUDIO_IDS.release([id]);storyClaims.delete(id);}else if(!S.doc?.[claim.key]?.[id]){STUDIO_IDS.release([id]);if(claim.key==='talks'){S.deleted=S.deleted.filter(v=>Number(v)!==id);delete S.replacements[id];}}}
}
function trackStoryClaim(id,key){storyClaims.set(id,{project:S.project?.id,key});return id;}
/* 磁盘上还在用的编号不能给新内容，否则会被当成改了原来那一条 */
function nextId(map, base) {const table=map===S.doc.events?'EvtCfg':map===S.doc.options?'OptionCfg':'TalkCfg',deleted=new Set(S.deleted),saved=savedDoc()?.[map===S.doc.events?'events':map===S.doc.options?'options':'talks']||{},occupied=new Proxy(map,{get:(rows,id)=>deleted.has(Number(id))||typeof id==='string'&&id in saved||Reflect.get(rows,id)});return trackStoryClaim(STUDIO_IDS.allocate(table,occupied,table==='EvtCfg'?undefined:Math.floor(base/(table==='TalkCfg'?1000:100))),table==='EvtCfg'?'events':table==='OptionCfg'?'options':'talks');}
function eventForTalk() {if(externalSession)return 900000;if(S.event!=='all')return Number(S.event);const e=values(S.doc.events).find(x=>graphOrder(ids(x.talkId)).includes(S.selected));return e?e.id:900000;}
function newTalkId() {let base=eventForTalk()*1000+1;if(base>2147483000)base=900000001;return nextId(S.doc.talks,base);}
function normalizeTalk(t) {for(const k of ['nextTalk','nextTalk2','roleIds','roles','option','check','effect','effect2','highlights','replace','screenEffect'])if(!Array.isArray(t[k]))t[k]=[];return t;}
function continuationTalk(id,previous,stage,blank=false) {
  // Actors keep their preceding state in the game; copying actions would move them twice.
  return normalizeTalk({id,content:'',audio:0,roleIds:blank?[]:ids(previous?.roleIds),roleName:blank?null:previous?.roleName||null,
    bg:0,highlights:[],roles:[],screenEffect:[]});
}
// 剧本栏里直接写的一句：文字和说话人跟着新对话一次写入，撤销也只算一步。
function applyTyped(item,options){if(!options?.line)return item;item.content=options.line.text;item.roleIds=options.line.role===null?[]:[Number(options.line.role)];item.roleName='';return item;}
function stageAt(id) {
  return Number(id)===S.selected?currentStage():StudentAgeScene.reconstruct({...S.doc,talks:Remote.sceneTable(S.doc.talks,null),branchFolders:S.branchFolders},Number(id),sceneContext());
}
function closeCGBeforeFollowing(row,folder=null) {
  const transitions=[],replacements=new Map();
  const internal=Timeline.internals(S.branchFolders);
  for(const id of ids(row.nextTalk)){
    const following=S.doc.talks[id];if(!following||replacements.has(id)||internal.has(Number(id)))continue;
    const code=Number(following.screenEffect?.[0])||0;
    if([4015,4016,4017,4018].includes(code))continue;
    const shared=values(S.doc.talks).some(t=>Number(t.id)!==Number(row.id)&&[...ids(t.nextTalk),...ids(t.nextTalk2)].includes(id))||
      values(S.doc.options).some(o=>[...ids(o.talkId),...ids(o.talkId2)].includes(id))||values(S.doc.events).some(e=>ids(e.talkId).includes(id));
    if(!code&&!shared){following.screenEffect=[4017];continue;}
    // A shared destination belongs to its other routes too. Close this CG on
    // its own edge, retaining any screen effect already set on the destination.
    const transition=normalizeTalk({id:newTalkId(),content:'',roleIds:[],roleName:'',bg:0,screenEffect:[4017],nextTalk:[id]});
    S.doc.talks[transition.id]=transition;transitions.push(transition.id);replacements.set(id,transition.id);
  }
  if(!transitions.length)return;
  row.nextTalk=ids(row.nextTalk).map(id=>replacements.get(id)||id);
  S.order.splice(S.order.indexOf(Number(row.id))+1,0,...transitions);
  if(folder)folder.talkIds.splice(folder.talkIds.indexOf(Number(row.id))+1,0,...transitions);
}
function addTalk(duplicate=false,options={}) {
  if(!externalSession&&(S.event==='all'||!S.doc?.events[S.event])){window.STUDIO_NAV.openPage('story',()=>window.STUDIO_CREATE_EVENT({}));return;}
  if(!editable())return;if(duplicate&&Branches.choices(talk()).length){toast('带有选项的对话不能单独创建副本。','note');return;}if(S.activeFolder)return addFolderTalk(S.activeFolder,duplicate,S.selected,options);const current=talk();if(!duplicate&&Branches.choices(current).length){if(current.miniGame?.length){toast('本句包含小游戏，请在对应对话夹中添加后续内容。','note');return;}return addAfterBranches(current,options);}
  const previousStage=current?currentStage():null;
  mutate(options.cgId?'添加 CG':options.blank?'添加空白对话':duplicate?'复制对话':'添加对话',()=>{
    const roots=!current?ids(S.doc.events[S.event]?.talkId).filter(id=>id>0):[],entry=roots[0];
    const adopted=entry!==undefined&&!S.deleted.includes(entry)&&!roots.some(id=>S.doc.talks[id])&&STUDIO_IDS.claim('TalkCfg',entry,S.doc.talks);
    const id=adopted?trackStoryClaim(entry,'talks'):newTalkId(),item=duplicate&&current?normalizeTalk(clone(current)):applyTyped(continuationTalk(id,current,previousStage,options.blank),options);item.id=id;if(options.cgId){item.screenEffect=[4015,Number(options.cgId)];item.roleIds=[];item.roleName='';item.highlights=[];}
    if(roots.length)S.pinned.talks.add(id);
    if(duplicate && current){item.check=[];item.nextTalk2=[];item.option=[];for(const oid of Branches.choices(current)){const old=S.doc.options[oid];if(!old)continue;const newId=nextId(S.doc.options,eventForTalk()*100+1);S.doc.options[newId]={...clone(old),id:newId};item.option.push(newId);}}
    item.nextTalk=current?Timeline.next(S.doc,S.branchFolders,current.id):[];
    if(current)Timeline.setNext(S.doc,S.branchFolders,current.id,[id]);
    else if(S.event!=='all'&&S.doc.events[S.event]){const e=S.doc.events[S.event];e.talkId=adopted?[...new Set(roots)]:[id,...ids(e.talkId).filter(old=>old>0&&old!==id)];}
    S.doc.talks[id]=item;if(phoneEvent()&&ids(phoneEvent().talkId)[0]===id)configurePhone(phoneEvent());const index=current?blockEnd(current.id):S.order.indexOf(S.selected);S.order.splice(index<0?S.order.length:index+1,0,id);if(options.cgId)closeCGBeforeFollowing(item);S.selected=id;S.search='';$('#talk-search').value='';
  });
  if(!options.line)setTimeout(()=>window.DeskStory.focusText(),0);
}
/* 后端按编辑器的规则算好的几行写进剧本（按大纲新建事件、更新事件设置），算可以撤销的一步。返回这一步的时间，剧情线与大纲里的改动凭它连成同一步 */
async function layWritten(label,story){
 if(!S.doc||S.deferredProject)await window.STUDIO_REFRESH_CURRENT_PROJECT(true,true);const rows=story?.rows||{},at=[S.event,S.selected,S.activeFolder];await Remote.ensure(S.doc.talks,[...Object.keys(rows.talks?.base||{}),S.selected].filter(id=>id!=null&&id in S.doc.talks));
 const done=mutate(label,()=>{
  for(const [key,d]of Object.entries(rows))for(const [id,row]of Object.entries(d.set||{})){
   const map=S.doc[key]??={},now=map[id],old=d.base?.[id];map[id]=now&&old?clone(window.Desk.mergeRow(old,row,now)):clone(row);if(now)continue;if(key==='talks'){normalizeTalk(map[id]);S.order.push(Number(id));}
   if(NEW_ROWS.some(([,k])=>k===key))trackStoryClaim(Number(id),key);const mine=S.localIds[key]??=[];if(!mine.map(Number).includes(Number(id)))mine.push(Number(id));
  }
  for(const [key,f]of Object.entries(story?.maps?.branchFolders?.set||{}))S.branchFolders[key]=clone(f);S.event='all';   // 新写的句子只归自己的事件，不算进正在看的这一个
 });[S.event,S.selected,S.activeFolder]=at;if(done===false)return 0;renderEvents();return S.undo.at(-1).time;
}
// Every line reached through a talk's option folders and condition branches (recursively), in reading order.
function conditionFolderIndex(){
 const index=new Map();for(const entry of Object.entries(S.branchFolders))if(entry[1].kind==='condition'){const id=Number(entry[1].parentTalkId);if(!index.has(id))index.set(id,[]);index.get(id).push(entry);}
 for(const rows of index.values())rows.sort((a,b)=>a[1].branchId-b[1].branchId);return index;
}
function branchBlock(parent,seen=new Set(),conditionsByParent=conditionFolderIndex()){
  const out=[];const visit=id=>{if(seen.has(id)||!S.doc.talks[id])return;seen.add(id);out.push(id);
    const conditions=(conditionsByParent.get(Number(id))||[]);
    for(const [,f]of conditions){for(const g of [f.routerId])if(S.doc.talks[g]&&!seen.has(g)){seen.add(g);out.push(g);}for(const t of ids(f.talkIds))visit(t);if(S.doc.talks[f.exitId]&&!seen.has(f.exitId)){seen.add(f.exitId);out.push(f.exitId);}}
    if(conditions.length){const end=conditions[0][1].endId;if(S.doc.talks[end]&&!seen.has(end)){seen.add(end);out.push(end);}}
    for(const oid of ids(S.doc.talks[id].option)){const f=S.branchFolders[id+':'+oid];for(const t of ids(f?.talkIds))visit(t);}};
  seen.add(Number(parent));
  const conditions=(conditionsByParent.get(Number(parent))||[]);
  for(const [,f]of conditions){if(S.doc.talks[f.routerId]&&!seen.has(f.routerId)){seen.add(f.routerId);out.push(f.routerId);}for(const t of ids(f.talkIds))visit(t);if(S.doc.talks[f.exitId]&&!seen.has(f.exitId)){seen.add(f.exitId);out.push(f.exitId);}}
  if(conditions.length){const end=conditions[0][1].endId;if(S.doc.talks[end]&&!seen.has(end)){seen.add(end);out.push(end);}}
  for(const oid of ids(S.doc.talks[parent]?.option)){const f=S.branchFolders[parent+':'+oid];for(const t of ids(f?.talkIds))visit(t);}
  return out;
}
function blockEnd(parent){const hidden=Timeline.internals(S.branchFolders);let index=S.order.indexOf(Number(parent));for(const id of branchBlock(parent))if(!hidden.has(Number(id)))index=Math.max(index,S.order.indexOf(id));return index;}   // 分支的连接行排在整份剧本的最后，不算在内
/* 判定失败后的第一句。与成功的一路分开写，写完接回原来的去向：选项接到分支结束后的位置，对话接到满足时的那一句 */
function addFailureTalk(oid=0){
 if(!editable())return;const parent=talk(),o=oid?S.doc.options[oid]:null;if(!parent||oid&&!o)return;const stage=currentStage();
 mutate(oid?'添加失败后的对话':'添加不满足时的对话',()=>{
  const id=newTalkId(),row=continuationTalk(id,parent,stage,true),f=oid?S.branchFolders[Branches.key(parent.id,oid)]:null,c=f?.continuation;
  row.nextTalk=ids(f?.talkIds).length?c?.kind==='talk'&&S.doc.talks[c.talkId]?[Number(c.talkId)]:[]:ids(o?o.talkId:parent.nextTalk);
  S.doc.talks[id]=row;if(o)o.talkId2=[id];else parent.nextTalk2=[id];const at=blockEnd(parent.id);S.order.splice(at<0?S.order.length:at+1,0,id);
  S.activeFolder=S.branchFolders[S.activeFolder]&&ids(S.branchFolders[S.activeFolder].talkIds).includes(id)?S.activeFolder:null;S.selected=id;S.search='';$('#talk-search').value='';
 });
 setTimeout(()=>window.DeskStory.focusText(),0);
}
// A new line added right after a choice becomes the place every option folder continues to.
function addAfterBranches(current,options={}){
  const previousStage=currentStage();
  let skipped=0;
  mutate(options.cgId?'在分支后添加 CG':options.blank?'在分支后添加空白对话':'在分支后添加对话',()=>{
    const id=newTalkId(),item=applyTyped(continuationTalk(id,current,previousStage,options.blank),options);item.id=id;
    if(options.cgId){item.screenEffect=[4015,Number(options.cgId)];item.roleIds=[];item.roleName='';item.highlights=[];}
    const folders=[];
    for(const oid of ids(current.option)){
      const key=current.id+':'+oid;let folder=S.branchFolders[key];
      try{if(!folder)folder=takeFolder(key).folder;}catch(error){skipped++;continue;}
      if(folder)folders.push([key,folder]);
    }
    const targets=new Map();
    for(const [,f]of folders)if(f.continuation?.kind==='talk'){const t=Number(f.continuation.talkId);targets.set(t,(targets.get(t)||0)+1);}
    const common=[...targets.entries()].sort((a,b)=>b[1]-a[1])[0]?.[0];
    item.nextTalk=common?[common]:[];
    S.doc.talks[id]=item;
    for(const [key,f]of folders){
      const kind=f.continuation?.kind||'end';if(kind!=='end'&&kind!=='talk')continue;
      try{Timeline.setContinuation(S.doc,S.branchFolders,f,{kind:'talk',talkId:id});}catch(error){skipped++;}
    }
    // 判定失败的一路没有写明去向时，也接到这一句；这一句排在失败的一路之后
    let index=blockEnd(current.id);
    for(const oid of ids(current.option)){let t=S.doc.talks[ids(S.doc.options[oid]?.talkId2)[0]];const seen=new Set();
      while(t&&t.id!==id&&!seen.has(t.id)&&!Branches.choices(t).length&&!t.check?.length&&!t.miniGame?.length&&!Branches.queuedEvent(t)&&!Timeline.entries(S.branchFolders,t.id).length){
        seen.add(t.id);index=Math.max(index,S.order.indexOf(Number(t.id)));const next=ids(t.nextTalk)[0];if(next&&next!==common){t=S.doc.talks[next];continue;}
        if(Branches.ending(t)>=0&&Branches.ending(t)<=1){t.option=[];t.nextTalk=[id];}break;}}
    S.order.splice(index<0?S.order.length:index+1,0,id);
    if(options.cgId)closeCGBeforeFollowing(item);
    S.activeFolder=null;S.selected=id;S.search='';$('#talk-search').value='';
  });
  if(skipped)toast('有 '+skipped+' 个选项的去向无法自动更新为新对话，请在对话夹的“对话夹结束后”中手动选择。','note');
  else toast('已在分支后添加对话，各选项对话夹结束后均会衔接至本句。');
  if(!options.line)setTimeout(()=>window.DeskStory.focusText(),0);
}
// ---- Automatic dialogue numbering: IDs of a mod event follow reading order
// (a choice's options first, then each option's lines) after every edit. ----
let renumberPending=false;const renumberWarned=new Set();
// 编辑时编号保持不变，保存前才按顺序整理。这样别处同时改了同一段剧情时，两边说的是同一句话
const renumberDue=new Set();
function scheduleRenumber(){if(S.autoRenumber===false||!S.doc||S.event==='all'||S.deferredProject)return;renumberDue.add(Number(S.event));}
async function tidyNumbers(){if(globalThis.STUDIO_PREVIEW_ACTIVE?.())return;   // 预览时正按编号往下走，退出后再整理
 for(const id of [...renumberDue]){renumberDue.delete(id);if(!S.doc?.events?.[id])continue;try{await renumberEvent(id);}catch(error){console.error(error);}}}
function composeMappings(base,next){
  const out={};for(const table of new Set([...Object.keys(base||{}),...Object.keys(next||{})])){
    const a=base?.[table]||{},b=next?.[table]||{},m={},covered=new Set();
    for(const [k,v]of Object.entries(a)){const to=b[String(v)];m[k]=to===undefined?v:to;covered.add(String(v));}
    for(const [k,v]of Object.entries(b))if(!covered.has(k)&&m[k]===undefined)m[k]=v;
    for(const k of Object.keys(m))if(String(m[k])===k)delete m[k];
    if(Object.keys(m).length)out[table]=m;
  }return out;
}
function eventTraversal(eventId){
  const owners=S.doc.talkOwners||{},owned=id=>{const o=ids(owners[id]);return o.length===1&&o[0]===eventId&&!S.catalogTalkIds?.has(Number(id))&&!S.catalogAll?.talks?.has(String(id));};
  // 大模组有几万句，只看属于这个事件的，和带着对话夹、可能牵出它们的那几句
  const near=globalThis.StudentAgeEventOwnership?.keeperOf?.(S.doc)?.mineOf(eventId,owners)?.filter(owned);if(near?!near.length:!S.order.some(owned))return [];
  const hidden=Timeline.internals(S.branchFolders),folderTalks=new Set(values(S.branchFolders).flatMap(f=>ids(f.talkIds))),conditionsByParent=conditionFolderIndex(),seen=new Set(),out=[];
  const mine=near&&new Set(near),heads=near&&new Set([...near,...conditionsByParent.keys(),...Object.keys(S.branchFolders).map(k=>parseInt(k,10)).filter(id=>id>=0)]);
  for(const id of near?inOrder(heads):S.order){if(seen.has(id)||folderTalks.has(Number(id))||hidden.has(id)||!S.doc.talks[id])continue;seen.add(id);out.push(id);for(const t of branchBlock(id,seen,conditionsByParent))out.push(t);}
  for(const id of near?inOrder(mine):S.order)if(!seen.has(id)&&S.doc.talks[id]){seen.add(id);out.push(id);}
  return out.filter(owned);
}
// Every dialogue's option list, read as raw fields so a segmented table allocates no row proxies.
function talkOptionLists(){const info=Remote.info(S.doc.talks);return IndexedTalks.keysWithField(S.doc.talks,'option').map(id=>[Number(id),ids(info?info.read(id,'option'):S.doc.talks[id].option)]);}
function localStoryIds(key,list=false){let local=null;const mine=n=>(local??=new Set((S.localIds?.[key]||[]).map(Number))).has(n),rows=S.doc?.[key]||{},catalog=S.catalogIds?.[key],out=[];for(const id of Remote.info(rows)?.keys()||IndexedTalks.peek?.(rows)?.ids()||Object.keys(rows)){const n=Number(id);if(!catalog?.has(id)||mine(n))out.push(n);}return list?out:new Set(out);}
function renumberPlan(eventId){
  // Overrides are local for saving, but remain original IDs for automatic numbering.
  if(!S.doc?.events?.[eventId]||S.catalogAll?.events?.has(String(eventId))||S.catalogIds?.events?.has(String(eventId))||S.project?.originalMode||eventId*1000>2147483647)return null;
  const talksInOrder=eventTraversal(eventId);if(!talksInOrder.length)return null;
  const localOptions=localStoryIds('options');
  // Hand-set IDs are never touched; sequential numbers skip anything a pinned row or another local row holds.
  // An original (catalogue) row with the same number is allowed: the mod row overrides it and the card says so.
  const missingEntries=values(IndexedTalks.rows?.(S.doc.events)||S.doc.events).flatMap(e=>ids(e.talkId)).filter(id=>id>0&&!(id in S.doc.talks));
  const talkMap={},domain=new Set(talksInOrder),reservedTalks=new Set([...S.pinned.talks,...missingEntries]),takenTalks={has:id=>reservedTalks.has(id)||!domain.has(id)&&String(id) in S.doc.talks};
  // A pinned line still occupies its position in the sequence, so the lines around it keep their numbers.
  let n=0;for(const id of talksInOrder){if(S.pinned.talks.has(id)){n++;continue;}let fresh;do{n++;fresh=eventId*1000+n;}while(takenTalks.has(fresh)&&fresh!==id);
    if(n>999||fresh>2147483647){if(!renumberWarned.has(eventId)){renumberWarned.add(eventId);toast('本事件对话超过 999 句，无法继续自动编号。','note');}return null;}
    if(fresh!==id)talkMap[id]=fresh;}
  const optionMap={},candidates=[];const seenOptions=new Set();
  for(const id of talksInOrder)for(const oid of ids(S.doc.talks[id]?.option)){if(seenOptions.has(oid))continue;seenOptions.add(oid);const row=S.doc.options[oid];if(!row||!localOptions.has(oid)||S.catalogAll?.options?.has(String(oid))||S.pinned.options.has(oid))continue;candidates.push(oid);}
  // Only an event with options of its own needs to know which of them dialogue elsewhere also lists.
  const foreignOptions=new Set();if(candidates.length)for(const [id,list]of talkOptionLists())if(!domain.has(id))for(const oid of list)foreignOptions.add(oid);
  const optionOrder=candidates.filter(oid=>!foreignOptions.has(oid));
  const optionDomain=new Set(optionOrder),takenOptions=new Set([...S.pinned.options,...Object.keys(S.doc.options).map(Number).filter(id=>!optionDomain.has(id))]);
  let j=0;for(const oid of optionOrder){let fresh;do{j++;fresh=eventId*100+j;}while(takenOptions.has(fresh)&&fresh!==oid);if(j>99)break;if(fresh!==oid)optionMap[oid]=fresh;}
  if(!Object.keys(talkMap).length&&!Object.keys(optionMap).length)return null;
  return {TalkCfg:talkMap,OptionCfg:optionMap};
}
async function renameEvent(oldId,newId,label='修改事件编号'){
  oldId=Number(oldId);newId=Number(newId);
  if(!editable()||!S.doc?.events?.[oldId]||oldId===newId)return false;
  if(!Number.isInteger(newId)||newId<=0||newId>2147483647)throw Error('事件编号应为 1 到 2147483647 之间的整数。');
  const localEvents=localStoryIds('events'),otherLocal=S.doc.events[newId]&&localEvents.has(newId)?newId:null;
  const plan={EvtCfg:otherLocal?{[oldId]:newId,[newId]:oldId}:{[oldId]:newId},TalkCfg:{},OptionCfg:{}};
  // Each renamed event's automatically numbered lines and options move into its new range together, so a
  // swap between two local events is one simultaneous permutation and nothing collides.
  const ranges=[[oldId,newId],...(otherLocal?[[newId,oldId]]:[])];
  const localTalks=localStoryIds('talks'),localOptions=localStoryIds('options'),optionLists=talkOptionLists();
  const groups=ranges.map(([from,to])=>{
    const traversal=eventTraversal(from),domain=new Set(traversal);
    const talks=traversal.filter(id=>!S.pinned.talks.has(id));
    const options=[...new Set(traversal.flatMap(id=>ids(S.doc.talks[id]?.option)))].filter(oid=>
      localOptions.has(oid)&&!S.pinned.options.has(oid)&&optionLists.every(([id,list])=>!list.includes(oid)||domain.has(id)));
    return {to,talks,options};
  });
  const movingTalks=new Set(groups.flatMap(g=>g.talks)),movingOptions=new Set(groups.flatMap(g=>g.options));
  const sequence=(rows,to,factor,limit,taken,moving,map)=>{
    if(to*factor>=2147483647)return;let index=0;
    for(const id of rows){let fresh;do{fresh=to*factor+(++index);}while(index<=limit&&taken.has(fresh)&&!moving.has(fresh));
      if(index>limit||fresh>2147483647)break;if(fresh!==id)map[id]=fresh;
    }
  };
  for(const group of groups){
    sequence(group.talks,group.to,1000,999,localTalks,movingTalks,plan.TalkCfg);
    sequence(group.options,group.to,100,99,localOptions,movingOptions,plan.OptionCfg);
  }
  const ok=await runRenumber(plan,label);
  if(ok&&label){if(otherLocal)toast('事件编号已与原 ['+newId+'] 事件交换，对话与选项编号已同步。');else toast('事件编号已改为 '+newId+'，对话与选项编号已同步。'+(S.catalogAll.events?.has(String(newId))?' 该编号与原版事件相同，游戏中会覆盖原版。':''));}
  return ok;
}
async function renumberEvent(eventId){
  if(renumberPending||!editable())return false;
  const plan=renumberPlan(eventId);if(!plan)return false;
  return runRenumber(plan);
}
async function runRenumber(plan,label=null){
  if(!editable())return false;const preparationStamp=currentSignature();
  const oldIds=[...Object.keys(plan.TalkCfg||{}),...Object.keys(plan.OptionCfg||{}),...Object.keys(plan.EvtCfg||{})];if(!oldIds.length)return false;
  const pattern=new RegExp('(?<![0-9])('+oldIds.join('|')+')(?![0-9])'),numbers=new Set(oldIds.map(String));
  const tables={};
  for(const [table,key]of Object.entries(jsonStoryKeys)){
    let local=null;const base=S.catalogIds?.[key],mine=id=>(local??=localStoryIds(key)).has(id),hit=await (IndexedTalks.matchingSoon||IndexedTalks.matching)(S.doc[key],text=>pattern.test(text),numbers);if(!S.doc)return false;const domain=table==='TalkCfg'?plan.TalkCfg:table==='OptionCfg'?plan.OptionCfg:table==='EvtCfg'?plan.EvtCfg:null,rows={};
    for(const id of new Set([...Object.keys(domain||{}),...hit])){if(!(id in (S.doc[key]||{}))||base?.has(String(id))&&!mine(Number(id)))continue;rows[id]=S.doc[key][id];}
    if(Object.keys(rows).length)tables[table]=rows;
  }
  await Remote.ensure(S.doc.talks,Object.keys(tables.TalkCfg||{}));if(currentSignature()!==preparationStamp){scheduleRenumber();return false;}
  const stamp=currentSignature();if(renumberPending)return false;renumberPending=true;
  const loose=window.Desk?.save?.loose?.(pattern)||{rows:[],put(){}};
  let result;try{result=await api('/api/story/renumber',{projectId:S.project.id,mappings:plan,tables,loose:loose.rows});}finally{renumberPending=false;}
  if(!S.doc||currentSignature()!==stamp||!label&&globalThis.STUDIO_PREVIEW_ACTIVE?.()){scheduleRenumber();return false;}
  if(label)history(label);
  applyRenumber(result);loose.put(result.loose||[]);
  return true;
}
function applyRenumber(result){
  const m=idMapper(result.mappings),{mt,mo,me}=m,tm=result.mappings.TalkCfg||{},om=result.mappings.OptionCfg||{},em=result.mappings.EvtCfg||{};
  const previousLocal=Object.fromEntries(['talks','options','events'].map(k=>[k,localStoryIds(k,true)]));
  for(const [table,rows]of Object.entries(result.tables||{})){const key=jsonStoryKeys[table];if(!key||!S.doc[key])continue;const map=table==='TalkCfg'?tm:table==='OptionCfg'?om:table==='EvtCfg'?em:null;if(map)for(const old of Object.keys(map))delete S.doc[key][old];Object.assign(S.doc[key],rows);}
  S.premises=Object.fromEntries(Object.entries(S.premises||{}).map(([k,p])=>[k,m.premise(p)]));
  if(Object.keys(em).length){if(S.event!=='all')S.event=me(S.event);if(S.doc.eventGrades)S.doc.eventGrades=Object.fromEntries(Object.entries(S.doc.eventGrades).map(([k,v])=>[k==='all'?k:String(me(k)),v]));renumberWarned.clear();window.Desk?.plot?.hold?.();window.dispatchEvent(new CustomEvent('studio-events-renumbered',{detail:{...em}}));}if(Object.keys(tm).length)window.dispatchEvent(new CustomEvent('studio-lines-renumbered',{detail:{...tm}}));
  if(S.doc.externalDialogueIds){S.doc.externalDialogueIds=S.doc.externalDialogueIds.map(mt);S.doc.externalDialogueFolders=Object.fromEntries(Object.entries(S.doc.externalDialogueFolders||{}).map(([k,f])=>[k,m.external(f)]));}
  S.order=S.order.map(mt);S.branchFolders=Object.fromEntries(Object.entries(S.branchFolders).map(([key,f])=>[m.key(key),m.folder(f)]));if(S.doc.audioCues)m.cues(S.doc.audioCues);
  if(S.doc.talkOwners)S.doc.talkOwners=globalThis.StudentAgeEventOwnership?.rename?.(S.doc.talkOwners,{talks:tm,events:em},me)||Object.fromEntries(Object.entries(S.doc.talkOwners).map(([id,v])=>[String(mt(id)),Array.isArray(v)?v.map(me):v]));
  S.localIds.talks=previousLocal.talks.map(mt);S.localIds.options=previousLocal.options.map(mo);S.localIds.events=previousLocal.events.map(me);
  S.pinned={talks:new Set([...S.pinned.talks].map(mt)),options:new Set([...S.pinned.options].map(mo)),events:new Set([...S.pinned.events].map(me))};
  // 删掉的句子也跟着换号：退回改号以后，它原来的号码才不会被新写的句子用上而当成同一句
  S.deleted=[...new Set(S.deleted.map(mt))].filter(id=>!(id in S.doc.talks));
  S.replacements=Object.fromEntries(Object.entries(S.replacements).map(([id,v])=>[mt(id),m.all(v)]).filter(([id])=>!(id in S.doc.talks)));
  // 只是换了编号：列表里的节点跟着改名，滚动和正在看的那一句都不动
  const was=S.selected;S.selected=was==null?null:mt(was);if(shownTalk===was)shownTalk=S.selected;for(const n of document.querySelectorAll('#talk-list [data-key]')){const k=n.dataset.key,to=k[0]==='t'?'t'+mt(k.slice(1)):k[0]==='f'?'f'+m.key(k.slice(1)):k;if(to!==k)n.dataset.key=to;}window.DeskStory?.renumber?.(m);
  S.activeFolder=m.key(S.activeFolder);S.folderOpen=Object.fromEntries(Object.entries(S.folderOpen).map(([k,v])=>[m.key(k),v]));
  for(const [id,claim]of [...storyClaims]){const mapped=({talks:tm,options:om,events:em})[claim.key]?.[id];if(claim.project===S.project?.id&&mapped!==undefined&&STUDIO_IDS.claim(({talks:'TalkCfg',options:'OptionCfg',events:'EvtCfg'})[claim.key],mapped))trackStoryClaim(Number(mapped),claim.key);}
  S.idMappings=composeMappings(S.idMappings,result.mappings);storySelection.keep(mt);const kept=[...lastLines];lastLines.clear();for(const [event,line]of kept)lastLines.set(me(event),mt(line));enteredAt=enteredAt===null?null:mt(enteredAt);if(S.codesDraft)S.codesDraft.id=mt(S.codesDraft.id);S.coalesce=null;
  reconcileStoryClaims();invalidateStageMemo();updateDirty();render();
}
// ---- Double-click an ID to open the shared draft-aware number editor. ----
function inlineIdEdit(prefix,commit){
  const oldId=prefix.textContent.replace(/[\[\]\s]/g,'');
  window.STUDIO_IDS.inline(prefix,{oldId,commit});
}
// A hand-typed number is taken literally and pinned: it is never renumbered automatically. Another local row
// already holding that number swaps IDs with this one; an original row's number may be taken (override).
function idInput(raw){const n=Number(String(raw).trim());if(!Number.isInteger(n)||n<=0||n>2147483647)throw Error('请输入 1 到 2147483647 之间的整数编号。');return n;}
async function setTalkId(id,raw){
  id=Number(id);const n=idInput(raw);if(n===id)return;if(!editable())return;if(!S.doc.talks[id])throw Error('该对话已变化，请关闭窗口后重新选择。');
  const other=S.doc.talks[n]&&localStoryIds('talks').has(n)?n:null;
  const ok=await runRenumber({TalkCfg:other?{[id]:n,[n]:id}:{[id]:n}},'修改对话编号');
  if(!ok)throw Error('内容正在变化，编号尚未修改，请再次应用。');
  S.pinned.talks.add(n);updateDirty();renderList();
  toast(other?'对话编号已与原 ['+n+'] 交换，两句的前后连接保持不变。':S.catalogAll.talks?.has(String(n))?'对话编号已改为 '+n+'，与原版对话相同，游戏中会覆盖原版。':'对话编号已改为 '+n+'，不会再被自动整理。','note');
  return true;
}
async function setOptionId(parent,oid,raw){
  oid=Number(oid);const n=idInput(raw);if(n===oid)return;if(!editable())return;if(!S.doc.options[oid])throw Error('该选项已变化，请关闭窗口后重新选择。');
  const other=S.doc.options[n]&&localStoryIds('options').has(n)?n:null;
  const ok=await runRenumber({OptionCfg:other?{[oid]:n,[n]:oid}:{[oid]:n}},'修改选项编号');
  if(!ok)throw Error('内容正在变化，编号尚未修改，请再次应用。');
  S.pinned.options.add(n);updateDirty();renderList();renderEditor();
  toast(other?'选项编号已与原 ['+n+'] 交换。':'选项编号已改为 '+n+'，不会再被自动整理。','note');
  return true;
}
// Conflict/pin notes shown under a record: an ID shared with an original row (the mod overrides it in
// the game) and a hand-set ID that automatic numbering leaves alone.
function idConflict(kind,id){if(S.project?.originalMode)return '';if(!S.catalogAll?.[kind]?.has(String(id))||!(S.localIds?.[kind]||[]).map(String).includes(String(id)))return '';const label={talks:'对话',options:'选项',events:'事件'}[kind];return `<span class="id-conflict" title="同编号的原版内容在游戏中会被本模组的该条目覆盖">覆盖原版${label} [${id}]</span>`;}
function idPinNote(kind,id){return kind!=='events'&&S.pinned?.[kind]?.has(Number(id))?'<span class="id-pinned" title="手动指定的编号，不会自动整理；右键可恢复自动编号">固定编号</span>':'';}
function unpinId(kind,id){if(S.pinned[kind].has(Number(id)))history('恢复自动编号');if(S.pinned[kind].delete(Number(id))){updateDirty();renderList();scheduleRenumber();toast('已恢复自动编号。','note');}}
// The second click of a double-click is caught in the capture phase: the first click may
// already have re-rendered the list (select / toggle), so the native dblclick never fires.
document.addEventListener('click',e=>{
  const prefix=e.target.closest('.record-id-prefix');if(!prefix||prefix.querySelector('input'))return;
  // The number itself is not a button: a single click on it must not open the event, select the line or
  // toggle the folder — otherwise the first half of a double-click would already navigate away.
  if(prefix.closest('button,a,summary,label,[role="button"],[data-action]')){e.preventDefault();e.stopPropagation();}
  if(e.detail<2||!S.doc||S.project?.readOnly)return;
  const card=prefix.closest('#talk-list .talk-card');if(card){inlineIdEdit(prefix,v=>setTalkId(Number(card.dataset.id),v));return;}
  const title=prefix.closest('#talk-list .branch-folder-title');
  if(title){if(title.closest('.conditional-folder'))return;const key=title.dataset.folderKey;inlineIdEdit(prefix,v=>{const [parent,oid]=String(key).split(':');return setOptionId(Number(parent),Number(oid),v);});return;}
},true);
async function askTalkId(id){const v=await window.Desk.ask({title:'修改对话编号',text:'相关跳转与条件同步更新。手动指定的编号不再自动整理。',input:{value:String(id),max:10},yes:'应用'});if(v===false)return;await setTalkId(Number(id),v);}
function renumberableEvent(){return S.event!=='all'&&S.doc?.events?.[S.event]&&!S.catalogAll?.events?.has(String(S.event))&&!S.catalogIds?.events?.has(String(S.event))&&!S.project?.originalMode?Number(S.event):null;}
// ---- Speakers: several people may speak one line; a custom name replaces the joined names. ----
function addSpeaker(id){if(!editable()||!talk())return;mutate('添加说话人',()=>{const t=talk();const list=ids(t.roleIds).filter(v=>v>=0);if(!list.includes(Number(id)))list.push(Number(id));t.roleIds=list;S.previewRole=Number(id);});}
function removeSpeaker(id){if(!editable()||!talk())return;mutate('移除说话人',()=>{const t=talk();t.roleIds=ids(t.roleIds).filter(v=>v!==Number(id));});}
function updateOptionTextCard(oid,text){const value=text||'未载入选项';for(const node of document.querySelectorAll('#talk-list .branch-folder')){const key=node.dataset.folder,folder=S.branchFolders[key],optionId=folder?.optionId??(/^\d+:\d+$/.test(key)?key.split(':')[1]:null);if(Number(optionId)!==Number(oid))continue;const title=node.querySelector('.branch-folder-title strong');if(title)title.innerHTML=StudentAgeRecordLabels.html(oid,value);}}
function setSpeakerName(value){if(!editable()||!talk())return;const t=talk();history('设置说话人名称','speaker-name:'+t.id);t.roleName=value.trim();updateTextDirty();updateTalkTextCard(true);updatePreviewText();}
async function openSpeakerPicker(){
 const t=talk(),project=S.project?.id;if(!t||!editable())return;
 const picked=await window.Desk.pickRecord(window.Desk.docStore(S.project),'PersonCfg',{title:'选择说话人',value:ids(t.roleIds).filter(id=>id>=0),many:true,allowZero:true,none:'旁白',filter:r=>!S.goalImageIds?.includes(String(r.id))});
 if(picked&&S.project?.id===project&&talk()===t)mutate('设置说话人',()=>{t.roleIds=picked;});
}

function openCGMenu(x,y){
  const t=talk();if(!t||!editable()||!currentStage().cg)return;const own=Number(t.screenEffect?.[0])===4015;
  window.Desk.menu({x,y},[own?{label:'更换 CG',icon:'image',run:()=>openAssetPicker('cg',{intent:'replace-cg'})}:null,{label:own?'移除 CG':'从本句起关闭 CG',icon:'x',danger:true,run:()=>mutate(own?'移除 CG':'关闭 CG',()=>{talk().screenEffect=own?[]:[4017];})}]);
}
async function openJumpPicker(fromId){
 await Remote.ensure(S.doc.talks);const t=S.doc.talks[fromId];if(!t||!editable())return;
 const target=await window.DeskStory.pickLine({title:'本句结束后继续播放',value:ids(Timeline.next(S.doc,S.branchFolders,fromId))[0]||0,exclude:Number(fromId),end:'剧情结束'});
 if(target===null||S.doc.talks[fromId]!==t)return;mutate('设置下一句',()=>Timeline.setNext(S.doc,S.branchFolders,fromId,target?[target]:[]));
}
// ---- Option with its settings in one dialog ----
function addOptionWithSettings(){
  const t=talk();if(!t||!editable())return;
  if(Timeline.entries(S.branchFolders,t.id).length){toast('本句已有条件分支，请在分支内的对话上添加玩家选项。','note');return;}
  window.DeskStory.reveal('option');
}
function deleteTalk(requested){return deleteTalkChecked(Array.isArray(requested)?requested:[S.selected]).catch(error=>{fail(error);return false;});}
async function deleteTalkChecked(requested) {
  if(!S.doc||!editable())return false;
  const hidden=Timeline.internals(S.branchFolders),selected=[...new Set(requested.map(Number))].filter(id=>S.doc.talks[id]&&!hidden.has(id));
  if(!selected.length)return false;
  // Lines inside the options and branches of a removed line go with it: nothing else leads to them.
  const removed=new Set(selected),folderKeys=new Set(),successors={},skip=new Set(values(S.branchFolders).filter(f=>f.kind==='condition').flatMap(f=>[Number(f.routerId),Number(f.endId)]));
  for(const id of selected)for(const inner of Timeline.family(S.doc,S.branchFolders,id))if(S.doc.talks[inner])removed.add(inner);
  // Where the story goes on behind a line: behind its branches, where its options meet, or its next line. Two next lines are the ways of the two protagonists.
  const onward=id=>{
    const t=S.doc.talks[id];if(Timeline.entries(S.branchFolders,id).length)return ids(Timeline.next(S.doc,S.branchFolders,id));
    const options=Branches.choices(t),folder=o=>S.branchFolders[Branches.key(id,o)];if(!options.length)return ids(t.nextTalk);
    const meet=options.map(o=>folder(o)?.continuation).find(c=>c?.kind==='talk');if(meet)return [Number(meet.talkId)];
    return options.filter(o=>!folder(o)).flatMap(o=>ids(S.doc.options[o]?.talkId)).slice(0,1);
  };
  for(const id of [...removed]){
    const group=Timeline.entries(S.branchFolders,id);successors[id]=onward(id).filter(n=>n!==id&&!skip.has(n)).slice(0,2);
    for(const [key,f]of Object.entries(S.branchFolders))if(Number(f.parentTalkId)===id)folderKeys.add(key);
    for(const [,f]of group)for(const generated of [f.routerId,f.exitId,f.endId])if(S.doc.talks[generated]){removed.add(Number(generated));successors[generated]=successors[id];}
  }
  // Walk across all removed lines first, so neighbours and cycles never leave dangling destinations.
  const resolve=(start,seen=new Set())=>{if(!removed.has(start))return S.doc.talks[start]?[start]:[];if(seen.has(start))return [];const on=new Set(seen).add(start),to=(successors[start]||[]).map(id=>resolve(id,on)[0]).filter(Boolean);return to.length===2&&to[0]===to[1]?[to[0]]:to;};
  const replacements=Object.fromEntries([...removed].map(id=>[id,resolve(id)]));
  // The rest of the mod is searched for other holders only when the removed lines create a premise at all.
  const project=S.project.id,created=premiseHolders({talks:Object.fromEntries([...removed].map(id=>[id,S.doc.talks[id]]))}),remaining=created.size?premiseHolders({...S.doc,talks:Object.fromEntries(Object.entries(S.doc.talks).filter(([id])=>!removed.has(Number(id))))}):new Set();
  const removedPremises=Object.entries(S.premises).filter(([,p])=>created.has(p.eventId+':'+p.slot)&&!remaining.has(p.eventId+':'+p.slot));
  if(removedPremises.length){
    const signature=currentSignature(),references=await Promise.all(removedPremises.map(async([key,p])=>({key,p,...await api('/api/premises/references',{projectId:project,eventId:p.eventId,slot:p.slot,talkId:p.talkId,...Object.fromEntries(MAPS.map(k=>[k,S.doc[k]]))})})));
    const used=references.filter(r=>r.references.length);
    if(used.length&&!await window.Desk.ask({title:'删除对话及其前提',text:used.map(r=>r.references.join('、')+' 引用了该对话的前提“'+r.p.name+'”。').join('\n')+'\n这些前提和对应的条件将一并移除，其他条件保留。',yes:'删除',danger:true}))return false;
    if(project!==S.project.id||signature!==currentSignature())throw Error('对话内容已变化，未执行删除，请重试。');
  }
  return mutate(selected.length>1?'批量删除 '+selected.length+' 句对话':'删除对话',()=>{
    removePremises(removedPremises.map(([key])=>key));
    const index=Math.max(0,S.order.indexOf(selected[0])),optionIds=new Set([...removed].flatMap(id=>ids(S.doc.talks[id]?.option)));
    for(const id of removed){delete S.doc.talks[id];delete S.doc.audioCues.sfx[id];if(S.doc.audioCues.nativeAudio)delete S.doc.audioCues.nativeAudio[id];}
    S.order=S.order.filter(id=>!removed.has(id));S.deleted=[...new Set([...S.deleted,...removed])];
    for(const [id,targets]of Object.entries(S.replacements))if(Array.isArray(targets))S.replacements[id]=targets.flatMap(n=>removed.has(Number(n))?replacements[n]:[n]);
    Object.assign(S.replacements,replacements);Timeline.replaceMany(S.doc,S.branchFolders,replacements);
    S.doc.audioCues.bgm=S.doc.audioCues.bgm.map(g=>({...g,talkIds:ids(g.talkIds).filter(id=>!removed.has(id))})).filter(g=>g.talkIds.length);
    for(const key of folderKeys){delete S.branchFolders[key];delete S.folderOpen[key];}
    // The connecting rows of the remaining branches are renewed before anything judges whether they are still whole.
    for(const f of values(S.branchFolders))if(ids(f.talkIds).some(id=>removed.has(id)))f.talkIds=ids(f.talkIds).filter(id=>!removed.has(id));
    Timeline.syncAll(S.doc,S.branchFolders);
    if(optionIds.size){const usedOptions=new Set([...Branches.optionParentCounts(S.doc).keys(),...values(S.doc.events).flatMap(e=>ids(e.options))]);
    for(const oid of optionIds)if(!usedOptions.has(oid))delete S.doc.options[oid];}
    S.branchFolders=Branches.cleanup(S.doc,S.branchFolders,S.replacements);Timeline.syncAll(S.doc,S.branchFolders);
    const visible=visibleIds();S.selected=visible.includes(S.selected)?S.selected:(replacements[selected[0]]?.find(id=>visible.includes(id))||visible[Math.min(index,visible.length-1)]||null);S.activeFolder=Branches.ownedBy(S.branchFolders,S.selected);
  });
}

function deleteFolder(key){
 if(!editable())return;
 const doc=clone(S.doc),folders=clone(S.branchFolders),result=Timeline.removeFolder(doc,folders,key),removed=new Set(result.deleted);
 mutate('删除分支或对话夹',()=>{
  S.doc=doc;S.branchFolders=folders;S.order=S.order.filter(id=>!removed.has(id));S.deleted=[...new Set([...S.deleted,...result.deleted])];Object.assign(S.replacements,result.replacements);
  for(const id of removed){delete S.doc.audioCues.sfx[id];if(S.doc.audioCues.nativeAudio)delete S.doc.audioCues.nativeAudio[id];}
  S.doc.audioCues.bgm=S.doc.audioCues.bgm.map(g=>({...g,talkIds:ids(g.talkIds).filter(id=>!removed.has(id))})).filter(g=>g.talkIds.length);
  for(const id of Object.keys(S.folderOpen))if(!folders[id])delete S.folderOpen[id];
  S.selected=result.parentId;S.activeFolder=Timeline.owner(folders,S.selected);
 });
 toast('已删除分支或对话夹，可以撤销。');
}

function reorderTalk(source,target,after=false){
  if(!editable())return;
  // Validate on copies before adding an undo entry or touching the document.
  const doc=clone(S.doc),folders=clone(S.branchFolders),order=Timeline.reorder(doc,folders,S.order,source,target,after);
  if(JSON.stringify(order)===JSON.stringify(S.order))return;
  mutate('调整对话顺序',()=>{S.doc=doc;S.branchFolders=folders;S.order=order;S.selected=Number(source);S.activeFolder=Timeline.owner(folders,source);});
  toast('对话顺序与播放顺序已更新。');
}
function moveTalkToFolder(source,key){
 if(!editable())return;
 const doc=clone(S.doc),folders=clone(S.branchFolders);
 if(!folders[key]){const [parent,option]=key.split(':').map(Number);Branches.create(doc,folders,parent,option);}
 const order=Timeline.moveToFolder(doc,folders,S.order,source,key);
 if(Timeline.owner(S.branchFolders,source)===key)return;
 mutate('移入对话夹',()=>{S.doc=doc;S.branchFolders=folders;S.order=order;S.selected=Number(source);S.activeFolder=key;S.folderOpen[key]=true;});
 toast('已移入对话夹，播放连接已同步更新。');
}
function moveTalk(direction){const list=visibleIds().filter(id=>Timeline.owner(S.branchFolders,id)===S.activeFolder),at=list.indexOf(S.selected),other=list[at+direction];if(other!==undefined)reorderTalk(S.selected,other,direction>0);}
function addConditionalBranch(){
 const row=talk();if(!editable()||!row)return;
 // Native TalkCfg owns one condition group on the spoken line itself. Opening
 // its editor must not allocate router/exit/end records or change the graph.
 const previous=Timeline.entries(S.branchFolders,row.id);
 if(previous.length){
  const [key,folder]=previous[0];S.folderOpen[key]=true;
  openConditionSettings('talks',folder.routerId,'check');return;
 }
 if(Branches.choices(row).length||row.miniGame?.length){toast('本句已有玩家选项或小游戏，请在对应路线的对话上设置条件分支。','note');return;}
 openConditionSettings('talks',row.id,'check','本句分支判定');
}
/* 条件都在“走向”里设置：选中所属的那一句，展开对应的一栏 */
function openConditionSettings(scope,id,field){
 id=Number(id);let line=id;
 if(scope==='options')line=Number(Object.values(S.doc.talks).find(t=>ids(t.option).includes(id))?.id);else{const f=Object.values(S.branchFolders).find(f=>Number(f.routerId)===id);if(f)line=Number(f.parentTalkId);}
 if(line&&line!==Number(S.selected))selectTalk(line);window.DeskStory.reveal(scope==='options'?field==='precondition'?'p':'c':line===id?'j':null,id);
}
function addOption(content='新选项') {
  const t=talk();if(!t)return;if(Timeline.entries(S.branchFolders,t.id).length){toast('本句已有条件分支，请在分支内的对话上添加玩家选项。','note');return;}let created=null;mutate('添加对话选项',()=>{const id=nextId(S.doc.options,eventForTalk()*100+1);S.doc.options[id]={id,content:typeof content==='string'?content:'新选项',talkId:[],talkId2:[],effect:[],effect2:[],check:[],precondition:[]};const rejoin=ids(t.option).map(o=>S.branchFolders[Branches.key(t.id,o)]?.continuation).find(v=>v?.kind==='talk')?.talkId||ids(t.nextTalk)[0];t.option=[...ids(t.option),id];Branches.create(S.doc,S.branchFolders,t.id,id);if(rejoin&&S.doc.talks[rejoin])try{Timeline.setContinuation(S.doc,S.branchFolders,S.branchFolders[Branches.key(t.id,id)],{kind:'talk',talkId:Number(rejoin)});}catch{}S.folderOpen[Branches.key(t.id,id)]=true;created=id;});return created;
}
function deleteOption(oid) {
  const t=talk();if(!t)return;const way=S.branchFolders[Branches.key(t.id,oid)],landing=way?way.continuation?.kind==='talk'&&Number(way.continuation.talkId):ids(S.doc.options[oid]?.talkId)[0];
  mutate('删除对话选项',()=>{t.option=ids(t.option).filter(x=>x!==oid);if(landing&&S.doc.talks[landing]&&!Branches.choices(t).length)t.nextTalk=[landing];if(!Branches.optionParents(S.doc,oid).length&&!values(S.doc.events).some(x=>ids(x.options).includes(oid)))delete S.doc.options[oid];S.branchFolders=Branches.cleanup(S.doc,S.branchFolders);if(S.activeFolder&&!S.branchFolders[S.activeFolder])S.activeFolder=null;});
}

function previewHistory(){const id=S.project?.id;if(!previewHistories.has(id))previewHistories.set(id,new HistoryExport.Recorder());return previewHistories.get(id);}
/* 日志里的人像是半身像，只看第一位说话人，与表情和是否在场无关 */
/* 日志里的半身像：按说话时穿的服装取图，没有这套的用平常的；不认识的人物只有一个剪影 */
function historyScene(scene){
 if(!scene)return scene;const id=scene.speakerIds?.[0],person=S.doc.persons?.[id],dress=window.Desk.docStore(S.project).ref('ClothTypeCfg',scene.roles?.[id]?.cloth??scene.roleCloths?.[id]??scene.useCloth?.[0]??0),girl=id===0&&protagonistGender()===2,urls=person?(S.grade>0?person.url2:person.url)||[]:[],url=urls[girl&&urls.length>1?1:0]||person?.url2?.[0]||person?.url?.[0];
 const base='role_half/'+String(url||'').split('/').pop(),paths=!url?id>=0?['role_half/role_unknown']:[]:/^Mods/i.test(url)?[url+'_half',url]:[...(dress?.name&&(dress.roles||[]).map(Number).includes(Number(id))?[base+'_'+dress.name]:[]),base,'role_half/role_unknown'],content=StudentAgePreviewText.fill(scene.content,{persons:S.doc.persons,gender:protagonistGender(),grade:S.grade,item:noteItem});
 return {...scene,content,speakerGender:scene.logGender,portraits:paths.length?[{id,name:person?.name||scene.speaker,paths,projectId:S.project.id}]:[]};
}
const noteItem=id=>{const store=window.Desk.docStore(S.project);return store.ref('ItemCfg',id)||store.ref('BookCfg',id);};
function recordPreviewHistory(event){if(!S.project)return;const recorder=previewHistory();if(event.kind==='start')recorder.begin(S.doc,event.talkId,{title:S.doc.events[S.event]?.title||S.project.name,reason:event.reason,scene:historyScene(event.scene)});else if(event.kind==='line'){recorder.visit(S.doc,event.talkId,historyScene(event.scene));if($('#story-history').open)fillHistory();}else if(event.kind==='choice')recorder.choice(event.route);else if(event.kind==='end')recorder.finish();}
function exportDialogueRows(){
 const doc=externalSession?{...S.doc,events:{},talks:Object.fromEntries(externalScope().map(id=>[id,S.doc.talks[id]]))}:S.doc;
 return HistoryExport.dialogueRows(doc,S.event,externalSession?externalScope():S.order,S.branchFolders,{Timeline,Branches,encode:StudentAgeDialogueText.encode});
}
async function exportAllStories(eventIds){
 if(!S.project||!S.doc)throw Error('请先打开模组。');
 const project=S.project,doc=S.doc,stamp=currentSignature(),folders=S.branchFolders,order=S.order;
 const current=()=>{if(S.project!==project||S.doc!==doc||currentSignature()!==stamp)throw Error('导出期间内容发生变化，请重新导出。');};
 const content=await HistoryExport.allStories(doc,eventIds,{order,branchFolders:folders,Timeline,Branches,text:StudentAgeDialogueText,
  load:async keys=>{current();await Remote.ensure(doc.talks,keys);current();await new Promise(resolve=>setTimeout(resolve,0));},
  progress:(done,total)=>projectFeedback(`正在导出剧情 ${done} / ${total}`)
 }).finally(()=>projectFeedback(null));current();
 const result=await api('/api/export',{projectId:project.id,format:'txt',filename:project.name+'-全部剧情.txt',content});
 await exported(result,`已将 ${eventIds.length} 个事件导出为一个 TXT 文件。`);
}
async function exported(result,text){toast(text);await api('/api/open-export',{name:result.name}).catch(()=>toast('文件已保存至“'+result.path+'”。'));}
async function showHistoryExport(){
 if(!S.project)return;await Remote.ensure(S.doc.talks);stopLinePlayback();scenePlayer?.pause();
 const rows=exportDialogueRows();if(!rows.length){toast('当前事件暂无对话。','note');return;}let content=StudentAgeDialogueText.serialize(rows);
 const w=window.Desk.win({title:'导出对话',cls:'dlg-text',note:`共 ${rows.length} 句，每句一行。分支条件、动作与素材不包含在文本中。`,html:`<div class="fd"><div class="fd-l">分隔符</div><span class="seg" role="group">${[[' ','空格'],['：','中文冒号'],[':','英文冒号']].map(([v,l],i)=>`<button type="button" data-sep="${v}" aria-pressed="${!i}">${l}</button>`).join('')}</span></div><textarea id="dialogue-export-text" readonly rows="16" spellcheck="false">${h(content)}</textarea>`,buttons:[
  {label:'复制文本',run:async()=>{await navigator.clipboard.writeText(content);toast('已复制全部对话。');return false;}},
  {label:'导出 TXT',primary:true,run:async()=>exported(await api('/api/export',{projectId:S.project.id,format:'txt',filename:HistoryExport.filename(S.doc.events[S.event]?.title||S.project.name,'full-story','txt'),content}),`已导出 ${rows.length} 句对话。`)}]});
 w.body.onclick=e=>{const b=e.target.closest('[data-sep]');if(!b)return;content=StudentAgeDialogueText.serialize(rows,b.dataset.sep);w.body.querySelector('textarea').value=content;for(const n of w.body.querySelectorAll('[data-sep]'))n.setAttribute('aria-pressed',n===b);};
}
function importDialogueRows(rows){
 if(!editable()||!rows.length)return [];
 if(rows.length>2000)throw Error('一次最多导入 2000 句对话。');
 if(rows.some(row=>row.roleIds===null))throw Error('请先匹配所有说话人物。');
 if(!externalSession&&!S.doc.events[S.event])throw Error('请先选择剧情事件，再导入对话。');
 if(Branches.choices(talk()).length&&!S.activeFolder)throw Error('本句包含选项，请先选择左侧的选项对话夹再导入。');
 const created=[],prior=snapshot('导入前'),undoBefore=S.undo.slice(),redoBefore=S.redo.slice();let state=talk()?currentStage():StudentAgeScene.blank(S.referenceResolution);
 try{mutate('导入对话',()=>{
  const descriptor=S.activeFolder?takeFolder(S.activeFolder):null,folder=descriptor?.folder;
  if(descriptor)S.activeFolder=descriptor.key;
  let previous=talk(),insertion=S.selected;
  if(folder&&!ids(folder.talkIds).includes(insertion)){insertion=ids(folder.talkIds).at(-1)||null;previous=S.doc.talks[insertion||folder.parentTalkId];state=stageAt(previous.id);}
  const mainPrevious=previous,states=new Map(),made=new Map(),sectionFolders=new Map();
  const sections=rows.sections||[],sectionParents=new Set(sections.map(s=>s.parent));
  function ensureSection(index){
   if(sectionFolders.has(index))return sectionFolders.get(index);
   const spec=sections[index],parent=spec.parent<0?mainPrevious:S.doc.talks[created[spec.parent]];
   if(!parent)throw Error('选项或分支前需要有一句对话。');
   let f,key;
   if(spec.kind==='option'){
    if(Timeline.entries(S.branchFolders,parent.id).length)throw Error('同一句不能同时导入选项和条件分支。');
    const optionId=nextId(S.doc.options,eventForTalk()*100+1);
    S.doc.options[optionId]={id:optionId,content:spec.title,talkId:[],talkId2:[],effect:[],effect2:[],check:[],precondition:[]};parent.option=[...ids(parent.option),optionId];
    f=Branches.create(S.doc,S.branchFolders,parent.id,optionId);key=Branches.key(parent.id,optionId);
   }else{
    const result=Timeline.addCondition(S.doc,S.branchFolders,parent.id,newTalkId);f=result.folder;key=result.key;
    if(spec.number!==null){if(Timeline.entries(S.branchFolders,parent.id).some(([k,g])=>k!==key&&g.branchId===spec.number))throw Error('同一句下的分支编号重复。');delete S.branchFolders[key];f.branchId=spec.number;key=parent.id+':branch:'+spec.number;S.branchFolders[key]=f;Timeline.sync(S.doc,S.branchFolders,parent.id,true);}
   }
   S.folderOpen[key]=true;sectionFolders.set(index,f);states.set(index,states.get('row:'+spec.parent)||stageAt(parent.id));return f;
  }
  for(const [rowIndex,imported] of rows.entries()){
   sections.forEach((spec,index)=>{if(spec.start===rowIndex)ensureSection(index);});
   const section=imported.section,branch=section!==undefined?ensureSection(section):null;
   const rowPrevious=branch?S.doc.talks[made.get(section)||branch.parentTalkId]:previous,rowState=branch?states.get(section):state;
   const id=newTalkId(),row=continuationTalk(id,rowPrevious,rowState);row.content=imported.content;row.roleIds=imported.roleIds.slice();row.roleName=row.roleIds.length&&row.roleIds.map(personName).join('、')!==imported.speaker?imported.speaker:'';row.screenEffect=rowState.cg?[4017]:[];
   let occupied=values(rowState.roles).filter(role=>role.visible);
   for(const roleId of row.roleIds)if(!rowState.roles[roleId]?.visible){const axis=occupied.length===0?1:!occupied.some(role=>role.axis===2)?2:3;row.roles.push([roleId,1002,1,axis,0]);occupied.push({id:roleId,axis});}
   function insertInto(f,after){const savedOptions=rowPrevious?.option;if(created.includes(rowPrevious?.id))rowPrevious.option=[];try{Timeline.insert(S.doc,S.branchFolders,f,row,after);}finally{if(rowPrevious&&savedOptions!==undefined)rowPrevious.option=savedOptions;}}
   if(branch)insertInto(branch,made.get(section)||null);
   else if(folder)insertInto(folder,insertion);
   else{row.nextTalk=previous?Timeline.next(S.doc,S.branchFolders,previous.id):[];if(previous)Timeline.setNext(S.doc,S.branchFolders,previous.id,[id]);else if(!externalSession)S.doc.events[S.event].talkId=[id];S.doc.talks[id]=row;}
   const index=S.order.indexOf(rowPrevious?.id);S.order.splice(index<0?S.order.length:index+1,0,id);created.push(id);
   const nextState=StudentAgeScene.apply(S.doc,rowState,row,S.grade,false);if(sectionParents.has(rowIndex))states.set('row:'+rowIndex,nextState);
   if(branch){made.set(section,id);states.set(section,nextState);}else{state=nextState;previous=row;insertion=id;}
  }
  sections.forEach((_,i)=>ensureSection(i));
  for(const f of sectionFolders.values()){
   const last=S.doc.talks[ids(f.talkIds).at(-1)],savedOptions=last?.option;if(last)last.option=[];
   try{Timeline.setContinuation(S.doc,S.branchFolders,f,{kind:'following'});}finally{if(last&&savedOptions!==undefined)last.option=savedOptions;}
  }
  // An outer folder can set the continuation of a nested option's parent.
  for(const f of [...sectionFolders.values()].reverse())if(f.kind!=='condition'&&f.talkIds.length)Timeline.setNext(S.doc,S.branchFolders,f.talkIds.at(-1),Timeline.next(S.doc,S.branchFolders,f.parentTalkId));
  if(folder){folder.collapsed=false;S.folderOpen[S.activeFolder]=true;}S.search='';$('#talk-search').value='';S.selected=created.at(-1);
 },null,false);
 }catch(error){S.undo=undoBefore;S.redo=redoBefore;restore(prior);throw error;}
 scenePlayer?.dispose();scenePlayer=null;render();return created;
}
function showDialogueImport(){
 if(!editable())return;stopLinePlayback();const project=S.project.id,anchor=S.selected,folder=S.activeFolder,bindings={};let parsed={rows:[],errors:[],unmatched:[]};
 const w=window.Desk.win({title:'导入对话',cls:'dlg-text wide',tools:`<button type="button" data-file>${window.Desk.ico('upload')}读取 TXT 文件</button><input type="file" accept=".txt,text/plain" hidden>`,html:`<div class="im-cols"><div><textarea id="dialogue-import-text" rows="18" spellcheck="false" placeholder="白雨 今天去哪里？&#10;梁超杰 去操场吧。&#10;两个人走出教室。"></textarea></div><div><div class="sec">人物</div><div id="dialogue-import-match"></div><div class="sec">格式</div><dl class="im-help"><dt>人物 对话内容</dt><dd>空格、中文冒号或英文冒号均可分隔。未写人物的行作为旁白。</dd><dt>选项 名称</dt><dd>添加玩家选项，其后各行归入该选项。</dd><dt>分支</dt><dd>添加条件分支，也可写作“分支1”。</dd><dt>。</dt><dd>单独一行句号，结束当前选项或分支。</dd><dt>\\n</dt><dd>在一句对话内换行。</dd></dl></div></div>`,note:' ',buttons:[{label:'取消'},{label:'导入对话',primary:true,run:()=>{
  if(S.project.id!==project||S.selected!==anchor||S.activeFolder!==folder)throw Error('导入位置已变化，请重新打开导入窗口。');refresh();if(parsed.errors.length||parsed.unmatched.length||!parsed.rows.length)throw Error('请检查文本格式并匹配人物。');
  const count=parsed.rows.length;importDialogueRows(parsed.rows);toast('已导入 '+count+' 句对话。');}}]});
 const area=w.body.querySelector('textarea'),match=w.body.querySelector('#dialogue-import-match'),go=w.d.querySelector('.w-ft .primary'),where=anchor?'导入至当前所选对话之后':'导入至事件开头',options=new Map();
 function refresh(){parsed=StudentAgeDialogueText.parse(area.value,S.doc.persons,bindings);const speakers=[...new Set(parsed.rows.map(row=>row.speaker))];options.clear();
  window.Desk.morph(match,speakers.filter(name=>name&&name!=='旁白').map(name=>{const row=parsed.rows.find(row=>row.speaker===name),known=row.roleIds!==null,who=known&&row.roleIds.length?row.roleIds[0]:null;return `<div class="im-who" data-key="${h(name)}"><span>${h(name)}</span><button type="button" class="dp${known?'':' miss'}" data-who="${h(name)}">${who===null?'':window.Desk.pic(window.Desk.docStore(S.project),'PersonCfg',who,'pk-pic')}<span>${h(known?who===null?'旁白':personName(who):row.candidates.length>1?'存在同名人物':'未匹配')}</span>${window.Desk.ico('down')}</button></div>`;}).join('')||'<p class="note">输入文本后显示其中的人物。</p>');
  const bad=parsed.errors.length>0;w.say(bad?parsed.errors.slice(0,3).map(error=>(error.line?'第 '+error.line+' 行：':'')+window.STUDIO_WORDS(error)).join('；'):parsed.rows.length?`${where}，共 ${parsed.rows.length} 句`+(parsed.unmatched.length?`，${parsed.unmatched.length} 个人物待匹配`:''):where,bad);go.disabled=!parsed.rows.length||bad||!!parsed.unmatched.length;
 }
 match.onclick=async e=>{const b=e.target.closest('[data-who]');if(!b)return;const name=b.dataset.who,v=await window.Desk.pickRecord(window.Desk.docStore(S.project),'PersonCfg',{title:'匹配“'+name+'”',value:bindings[name]&&bindings[name]!=='narrator'?Number(bindings[name]):undefined,allowZero:true,none:'作为旁白',off:'narrator',filter:r=>!S.goalImageIds?.includes(String(r.id))});if(v===null||!w.d.isConnected)return;bindings[name]=String(v);refresh();};
 area.oninput=refresh;w.d.querySelector('[data-file]').onclick=()=>w.d.querySelector('input[type=file]').click();w.d.querySelector('input[type=file]').onchange=async event=>{const file=event.target.files[0];event.target.value='';if(!file)return;try{if(file.size>2*1024*1024)throw Error('对话文件不能超过 2 MB。');const bytes=await file.arrayBuffer();let text;try{text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);}catch{text=new TextDecoder('gb18030').decode(bytes);}if(!area.isConnected)return;area.value=text;refresh();}catch(error){fail(error);}};refresh();area.focus();
}
function folderDescription(key){const folder=S.branchFolders[key];if(folder?.kind==='condition')return {key,folder,managed:true,parentTalkId:folder.parentTalkId,option:{content:'分支'+folder.branchId},talkIds:ids(folder.talkIds),references:[]};const [parent,option]=key.split(':').map(Number);return Branches.describe(S.doc,S.branchFolders,parent,option);}
function takeFolder(key){
  let d=folderDescription(key);if(d.folder)return d;
  Branches.initialContinuation(d.option);
  if(d.shared){const newId=nextId(S.doc.options,eventForTalk()*100+1);S.doc.options[newId]={...clone(d.option),id:newId};S.doc.talks[d.parentTalkId].option=ids(S.doc.talks[d.parentTalkId].option).map(id=>id===d.optionId?newId:id);d=Branches.describe(S.doc,S.branchFolders,d.parentTalkId,newId);}
  Branches.create(S.doc,S.branchFolders,d.parentTalkId,d.optionId);return folderDescription(d.key);
}
function addFolderTalk(key,duplicate=false,after=null,options={}){
  if(!editable())return;let d=folderDescription(key);if(!d.option)return;
  const original=duplicate?talk():null;
  mutate(options.cgId?'在选项对话夹添加 CG':options.blank?'在选项对话夹添加空白对话':duplicate?'在选项对话夹复制对话':'在选项对话夹添加对话',()=>{
    d=takeFolder(key);const folder=d.folder,id=newTalkId();
    const insertion=ids(folder.talkIds).includes(Number(after))?Number(after):null;
    const previous=S.doc.talks[insertion||ids(folder.talkIds).at(-1)]||S.doc.talks[d.parentTalkId];
    const row=duplicate&&original?normalizeTalk(clone(original)):applyTyped(continuationTalk(id,previous,stageAt(previous.id),options.blank),options);row.id=id;row.option=[];if(options.cgId){row.screenEffect=[4015,Number(options.cgId)];row.roleIds=[];row.roleName='';row.highlights=[];}
    Timeline.insert(S.doc,S.branchFolders,folder,row,insertion);
    const predecessor=insertion||folder.talkIds[folder.talkIds.indexOf(id)-1],parent=Number(d.parentTalkId),listed=ids(S.doc.talks[parent]?.option);
    // 空分支的第一句：同一句的前几个选项或条件分支已有内容时，排在那些内容之后
    const before=predecessor?[]:folder.kind==='condition'?Timeline.entries(S.branchFolders,parent).map(x=>x[1]).filter(f=>f.branchId<folder.branchId):listed.slice(0,Math.max(0,listed.indexOf(Number(folder.optionId)))).map(o=>S.branchFolders[Branches.key(parent,o)]);
    const index=predecessor?blockEnd(predecessor):Math.max(S.order.indexOf(parent),...before.flatMap(f=>ids(f?.talkIds)).map(blockEnd));S.order.splice(index+1,0,id);
    if(options.cgId)closeCGBeforeFollowing(row,folder);
    S.activeFolder=d.key;S.folderOpen[d.key]=true;folder.collapsed=false;S.selected=id;S.search='';$('#talk-search').value='';
  });
  if(!options.line)setTimeout(()=>window.DeskStory.focusText(),0);
}
function setFolderFailure(key,value){
 if(!editable())return;
 mutate('设置分支判定失败去向',()=>{if(key.endsWith(':legacy')){const row=S.doc.talks[Number(key.split(':')[0])];if(value!=='auto'&&(!S.doc.talks[Number(value)]||Number(value)===row.id))throw Error('请选择有效的失败对话');row.nextTalk2=value==='auto'?[]:[Number(value)];}else{const f=S.branchFolders[key];Timeline.setFailure(S.doc,S.branchFolders,f,value==='auto'?null:value==='end'?[]:[Number(value)]);}S.folderOpen[key]=true;});
}
function setFolderContinuation(key,value){
  if(!editable())return;const [kind,id]=value.split(':'),continuation=kind==='talk'?{kind,talkId:Number(id)}:kind==='event'?{kind,eventId:Number(id)}:kind==='following'?{kind:'following'}:{kind:'end'};
  mutate('设置选项对话夹结束去向',()=>{const d=takeFolder(key);if(continuation.kind==='event')window.Desk?.events?.asFollower?.(continuation.eventId,S.event,Number(d.folder.optionId)||0);Timeline.setContinuation(S.doc,S.branchFolders,d.folder,continuation);S.activeFolder=d.key;S.folderOpen[d.key]=true;});
}
function toggleFolder(key){const d=key.endsWith(':legacy')?{}:folderDescription(key);S.folderOpen[key]=!(S.folderOpen[key]??!(d.folder?.collapsed??true));if(d.folder)d.folder.collapsed=!S.folderOpen[key];renderList();}
async function refreshProjects(preferredId=null,lazy=false) {
  const data=await api('/api/projects');S.projects=(Array.isArray(data)?data:data.projects||[]).filter(isReadableProject);S.connected=true;
  const last=availableProject(preferredId)?preferredId:localStorage.getItem('studentAgeStudio.project');if(last&&!availableProject(last))localStorage.removeItem('studentAgeStudio.project');
  if(S.project&&!availableProject(S.project.id)){
    if(S.dirty){renderProjects();renderChrome();toast('当前项目已不在模组列表中。未保存的草稿仍保留在窗口内，请处理草稿后再切换。','note');return;}
    scenePlayer?.dispose();scenePlayer=null;stageAudio?.stop();stopAudition();S.project=null;S.doc=null;S.selected=null;S.previewRole=null;S.revision=null;S.order=[];S.undo=[];S.redo=[];S.saved='';S.event='all';S.audios=[];S.premises={};S.branchFolders={};S.folderOpen={};S.activeFolder=null;
  }
  renderProjects();renderChrome();
  if(!S.project&&S.projects.length){const id=availableProject(last)?last:S.projects[0].id;if(lazy){S.project=availableProject(id);S.deferredProject=true;renderProjects();renderChrome();}else await selectProjectHome(id);}
  else if(!S.projects.length){render();if(!S.project){window.STUDIO_WORKSHOP_NAV?.vacate?.();window.STUDIO_VACANT?.();}}
}
function isLocalProject(project){return !!project&&String(project.id).startsWith('local:')&&!project.readOnly&&!project.readonly&&(!project.source||project.source==='local');}
function isReadableProject(project){return isLocalProject(project)||!!project&&String(project.id).startsWith('workshop:')&&project.source==='workshop'&&project.readOnly===true;}
function availableProject(id){return S.projects.find(project=>String(project.id)===String(id)&&isReadableProject(project));}
// Only mods sharing a name get their folder name appended; the option keeps the full path for the long-hover tip.
function projectLabel(p,list){const dup=list.filter(o=>String(o.name||'')===String(p.name||'')).length>1,folder=String(p.path||'').replace(/[\\/]+$/,'').split(/[\\/]/).pop();return String(p.name||'')+(dup&&folder?'（'+folder+'）':'');}
window.STUDIO_PROJECT_LABEL=projectLabel;
function renderProjects() {document.body.classList.toggle('original-edit-mode',!!window.STUDIO_ORIGINAL_MODE?.());}
// Original-resource mode loads an original event's dialogue the first time it is opened (per session),
// so the whole game's dialogue is never loaded at once.
function originalEvents(projectId){const key='studentAgeStudio.originalEvents:'+projectId;let ids=[];try{ids=JSON.parse(sessionStorage.getItem(key)||'[]');}catch(error){ids=[];}return new Set(ids.map(Number).filter(Number.isInteger));}
function rememberOriginalEvent(projectId,eventId){const set=originalEvents(projectId);set.add(Number(eventId));try{sessionStorage.setItem('studentAgeStudio.originalEvents:'+projectId,JSON.stringify([...set]));}catch(error){}}
async function ensureOriginalDialogue(eventId){
  const e=S.doc?.events?.[eventId];if(!e||!window.STUDIO_ORIGINAL_MODE()||!S.project)return;
  const projectId=S.project.id;if(originalEvents(projectId).has(Number(eventId)))return;
  const entries=ids(e.talkId).filter(id=>id>0);if(!entries.length)return;
  rememberOriginalEvent(projectId,eventId);
  if(S.doc)await rebaseStory();else await loadProject(projectId,true);
}
const projectData=id=>api('/api/project?id='+encodeURIComponent(id)+'&talkStorage='+(new URLSearchParams(location.search).get('talkStorage')==='indexed'?'indexed':'segmented')+(window.STUDIO_ORIGINAL_MODE()&&originalEvents(id).size?'&originalEvents='+[...originalEvents(id)].join(','):''));
/* 读到的各张表：几百行以上的按行保存文字，用到哪行拆哪行 */
function readTables(id,data){
  const doc={protagonistGender:data.protagonistGender===2?2:1,eventGrades:data.eventGrades||{}};for(const k of MAPS){const rows=data[k]||{};doc[k]=k!=='talks'&&Object.keys(rows).length>500?IndexedTalks.create(Object.entries(rows).map(([id,row])=>[id,JSON.stringify(row)])):rows;}
  if(data.indexedTalks)doc.talks=IndexedTalks.create(data.indexedTalks.rows);if(data.segmentedTalks)doc.talks=Remote.create(data.segmentedTalks,(path,body)=>api(path,{...body,projectId:id}),data.revision);return doc;
}
/* 打开大模组时，最费时的几步先在一旁分段做好，做完才换上，等待的画面不会停住 */
async function readAhead(id,data){
  if((data.segmentedTalks?.ids?.length||0)<1500)return;const made={doc:readTables(id,data)};await Remote.breathe();made.doc.talkOwners=data.talkOwners||{};made.shown=StudentAgeEventOwnership.sync(made.doc,clone(data.branchFolders||{}));await Remote.breathe();made.order=initialOrder(made.doc);data.made=made;await Remote.breathe();
}
/* 把读到的内容放进 S。只做同步的事，不画界面 */
function installProject(id,data,preserve,oldSelection,oldEvent){
  S.project=data.project;S.deferredProject=false;S.referenceResolution=data.referenceResolution||[2560,1440];S.revision=data.revision;S.localIds=data.localIds||{};S.catalogAvailable=!!data.catalogAvailable;S.nativeRounds=data.nativeRounds||{};
  S.goalImageIds=data.goalImageIds||[];const made=data.made||{doc:readTables(id,data)};S.doc=made.doc;
  S.premises=clone(data.premises||{});S.branchFolders=clone(data.branchFolders||{});S.folderOpen={};S.activeFolder=null;if(!made.shown){S.doc.talkOwners=data.talkOwners||{};made.shown=StudentAgeEventOwnership.sync(S.doc,S.branchFolders);}const shownOwners=made.shown;seedOwnershipSnapshot(S.doc.talkOwners);S.savedOwners=S.doc.talkOwners;seedOwnershipDisplay(shownOwners);S.doc.audioCues=data.audioCues||{version:1,sfx:{},bgm:[]};
  const computedOrder=made.order||initialOrder();const storedOrder=ids(data.order).filter(id=>id in S.doc.talks);S.order=[...new Set([...storedOrder,...computedOrder])];S.event=preserve&&(oldEvent==='all'||S.doc.events[oldEvent])?oldEvent:(values(S.doc.events)[0]?.id || 'all');
  searchStamp='';++searchSequence;S.segmentSearch=null;
  S.pinned={talks:new Set((data.pinnedIds?.talks||[]).map(Number)),options:new Set((data.pinnedIds?.options||[]).map(Number)),events:new Set((data.pinnedIds?.events||[]).map(Number))};S.catalogAll=Object.fromEntries(MAPS.map(k=>[k,new Set((data.catalogIds?.[k]||[]).map(String))]));
  const every=Remote.info(S.doc.talks)?.keys()||Object.keys(S.doc.talks),localTalkIds=new Set((S.localIds.talks||[]).map(Number));S.catalogTalkIds=new Set(every.map(Number).filter(id=>!localTalkIds.has(id)));S.catalogIds=Object.fromEntries(MAPS.map(k=>{const local=new Set((S.localIds[k]||[]).map(String));return [k,new Set((k==='talks'?every:Object.keys(S.doc[k]||{})).filter(id=>!local.has(String(id))))];}));S.idMappings={};S.deleted=[];S.buried=(data.deletedIds||[]).map(Number);S.replacements={};S.undo=[];S.redo=[];S.coalesce=null;S.replaced=[];S.saved=currentSignature();S.dirty=false;S.saves=data.saves||[];S.saveCount=S.saves.at(-1)?.n||0;
}
async function loadProject(id,preserve=false,quiet=false) {
  if(externalSession&&(!preserve||String(S.project?.id)!==String(id)))window.STUDIO_LEAVE_DIALOGUE();
  if(!id)return false;if(S.project?.id!==id)window.STUDIO_ORIGINAL_SOURCE.set(null);if(!availableProject(id))throw Error('该模组已不在列表中，请刷新模组列表。');const request=++projectLoadSequence,oldSelection=S.selected,oldEvent=S.event;let previous=null;
  projectBusy(true);if(!quiet)projectFeedback('正在打开模组：'+availableProject(id).name+'…');
  try{
  if(window.STUDIO_AUTO_BACKUP===true&&!preserve&&(S.deferredProject||String(S.project?.id)!==String(id))&&isLocalProject(availableProject(id))&&!availableProject(id).originalMode){projectFeedback('正在备份模组：'+availableProject(id).name+'…');let backup;try{backup=await api('/api/backup',{projectId:id,kind:'automatic',requestId:crypto.randomUUID()});}catch(error){error.message='自动备份未完成：'+window.STUDIO_TELL(error);throw error;}if(backup.warning)toast(backup.warning,'note');if(request!==projectLoadSequence)return false;}
  const data=await projectData(id);await STUDIO_IDS.refresh(id);if(request!==projectLoadSequence)return false;await readAhead(id,data);if(request!==projectLoadSequence)return false;previous={...S};
  if(!isReadableProject(data.project)||String(data.project.id)!==String(id))throw Error('读取的项目与当前选择不符，请重新打开。');
  if(S.project&&String(S.project.id)!==String(data.project.id)){scenePlayer?.dispose();scenePlayer=null;StudentAgeScene.portraitSizes.clear();portraitSizeRequests.clear();portraitSizePending.clear();portraitSizeAttempts.clear();reconcileStoryClaims();}installProject(id,data,preserve,oldSelection,oldEvent);S.search='';$('#talk-search').value='';S.bgmDraft=null;S.audios=[];stageAudio?.stop();S.selected=preserve&&S.doc.talks[oldSelection]?oldSelection:(visibleIds()[0]||null);
  if(S.previewRole===null||!S.doc.persons[S.previewRole])S.previewRole=values(S.doc.persons).filter(p=>!S.goalImageIds?.includes(String(p.id)))[0]?.id??null;
  await Remote.ensure(S.doc.talks,S.selected==null?[]:[S.selected],{pin:true});if(request!==projectLoadSequence)return false;const t=talk();if(t&&ids(t.roleIds).length)S.previewRole=ids(t.roleIds)[0];syncFaceFromTalk();
  localStorage.setItem('studentAgeStudio.project',String(id));renderProjects();render();if(data.warnings?.length||data.project?.warnings?.length)toast((data.warnings||data.project.warnings)[0],'note');
  projectBusy(false);await window.Desk?.save?.land?.(id);if(request!==projectLoadSequence)return false;projectFeedback(null);
  loadAudioCatalog().catch(error=>{if(request===projectLoadSequence)toast(error,'note')});IndexedTalks.retain(S.doc.talks,MAPS.map(k=>S.doc[k]));window.dispatchEvent(new CustomEvent('studio-project-ready'));return true;
  }catch(error){error.projectId=id;if(request!==projectLoadSequence)return false;if(previous){Object.assign(S,previous);renderProjects();render();}projectBusy(false);projectFeedback('无法打开“'+(availableProject(id)?.name||id)+'”：'+window.STUDIO_TELL(error),true,id);throw error;}
}
async function newProject(copy=false,sourceId=null) {
  const source=availableProject(sourceId||S.project?.id);if(copy&&(!source||S.projectOpening))return;
  for(let name=copy?source.name+' · 副本':'';;){
    name=await window.Desk.ask({title:copy?'创建副本':'新建模组',text:copy?'剧情、配置与素材将复制到新模组，原模组保持不变。':'模组将创建在游戏的本地模组目录中。',yes:'创建',input:{value:name,placeholder:'模组名称',max:80}});if(name===false)return;
    try{
      if(copy&&S.project?.id===source.id&&S.dirty&&!(await save()))return;
      const data=await api(copy?'/api/copy':'/api/create',copy?{projectId:source.id,name:name.trim()||'未命名模组'}:{name:name.trim()||'未命名模组'}),id=data.project?.id||data.id||data.projectId;
      await refreshProjects(id);if(id)await selectProjectHome(id);window.dispatchEvent(new CustomEvent('studio-project-created'));toast(copy?'已创建副本。':'已创建模组。');if(data.warnings?.length)projectFeedback(window.STUDIO_WORDS(data.warnings.join('；'),'部分内容需要检查。'),true);return;
    }catch(error){fail(error);}
  }
}
/* ── 剧情的改动 ── 保存、草稿、接上别处的修改用的是同一种格式：只含改过的行和改之前的样子，
   写入时由后端接到磁盘此刻的内容上，谁也不会整张覆盖谁 */
const STORY_TABLES={EvtCfg:'events',TalkCfg:'talks',OptionCfg:'options',PersonCfg:'persons',ModFaceCfg:'faces',BgCfg:'backgrounds',CGCfg:'cgs',PaperCfg:'papers',ActionCfg:'actions',ActionEvtCfg:'actionEvents',InteractCfg:'interactions',GiftEvtCfg:'giftEvents',MinigameActionCfg:'minigameActions'},STORY_OWN=['talks','events','options','papers'],CUE_MAPS=['sfx','nativeAudio','nativeSnapshot'];
const FIELDS=['doc','order','deleted','replacements','premises','branchFolders','pinned','idMappings','localIds'];
const plainFolders=folders=>Object.fromEntries(Object.entries(folders||{}).map(([key,{collapsed,...folder}])=>[key,folder]));
const hasMapping=m=>Object.values(m||{}).some(x=>Object.keys(x).length);
function rowDelta(value,before){const o=globalThis.StudentAgeEventOwnership?.delta?.(value,before);if(o!==undefined)return o;const d=IndexedTalks.delta(value,before);if(d)return Object.keys(d.upsert).length||d.deleted.length?{set:d.upsert,remove:d.deleted.map(String)}:null;const a=before||{},b=value||{},set={},remove=[];for(const id of Object.keys(b))if(!Object.hasOwn(a,id)||a[id]!==b[id]&&JSON.stringify(b[id])!==JSON.stringify(a[id]))set[id]=b[id];for(const id of Object.keys(a))if(!(id in b))remove.push(id);return Object.keys(set).length||remove.length?{set,remove}:null;}
const layMap=(value,d)=>{const out={...value,...clone(d.set)};for(const id of d.remove)delete out[id];return out;};
/* 对话夹和事件外对话的分组：两边改过同一个时逐项合并，不整个换成这里的那一份 */
const oldRows=(d,before)=>Object.fromEntries([...Object.keys(d.set),...d.remove].filter(id=>before?.[id]).map(id=>[id,before[id]]));
const layRows=(value,d)=>{const out=layMap(value,d);for(const [id,base]of Object.entries(d.base||{}))if(value?.[id]&&d.set[id])out[id]=clone(Desk.mergeRow(base,d.set[id],value[id]));return out;};
/* 磁盘上那一份，只用来对照，不能改。读一遍要拆整份内容，存过之后才重新读 */
function savedParts(){if(savedParts.text!==S.saved){savedParts.all=IndexedTalks.parse(S.saved);savedParts.text=S.saved;}return savedParts.all;}
const savedDoc=()=>savedParts()[0];
const byId=list=>Object.fromEntries((list||[]).map(g=>[String(g.id),g]));
const savedState=()=>{const [doc,order,deleted,replacements,premises,branchFolders,pinned]=savedParts();if(doc)doc.talkOwners=S.savedOwners;return {doc,order,deleted,replacements,premises,branchFolders,pinned:pinned||{talks:[],options:[],events:[]}};};
/* 从 before 到 now 改了什么。两边的正文都已读入时才能调用 */
function storyDiff(now,before){
 const out={rows:{},maps:{},values:{}};
 for(const key of MAPS){const d=rowDelta(now.doc[key],before.doc[key]);if(!d)continue;d.base={};for(const id of Object.keys(d.set))if(before.doc[key]?.[id])d.base[id]=before.doc[key][id];out.rows[key]=JSON.parse(JSON.stringify(d));}
 for(const [key,value]of Object.entries(now.doc)){if(MAPS.includes(key)||key==='talkOwners')continue;
  if(key==='externalDialogueFolders'||key==='eventGrades'){const d=rowDelta(value,before.doc[key]);if(d)out.maps[key]=clone(key==='eventGrades'?d:{...d,base:oldRows(d,before.doc[key])});}
  else if(key==='audioCues'){const old=before.doc[key]||{},cues={};for(const part of CUE_MAPS){const d=rowDelta(value?.[part]||{},old[part]||{});if(d)cues[part]=clone(d);}const d=rowDelta(byId(value?.bgm),byId(old.bgm));if(d)cues.bgm=clone({...d,base:oldRows(d,byId(old.bgm))});if(Object.keys(cues).length)out.cues=cues;}
  else if(key==='externalDialogueIds'){const a=new Set(ids(before.doc[key])),b=new Set(ids(value)),add=[...b].filter(id=>!a.has(id)),remove=[...a].filter(id=>!b.has(id));if(add.length||remove.length)out.external={add,remove};}
  else if(!sameValue(value,before.doc[key]))out.values[key]=clone(value);}
 for(const [key,value,old]of [['premises',now.premises,before.premises],['branchFolders',plainFolders(now.branchFolders),plainFolders(before.branchFolders)],['talkOwners',now.doc.talkOwners,before.doc.talkOwners]]){const d=rowDelta(value,old);if(d)out.maps[key]=clone(key==='branchFolders'?{...d,base:oldRows(d,old)}:d);}
 if(!sameValue(now.order,before.order))out.order=now.order.slice();if(!sameValue(now.deleted,before.deleted))out.deleted=now.deleted.slice();if(!sameValue(now.replacements,before.replacements))out.replacements=clone(now.replacements);
 const pins={add:{},remove:{}};for(const k of ['talks','options','events']){const a=new Set(before.pinned[k]||[]),b=[...now.pinned[k]||[]];const add=b.filter(id=>!a.has(id)),gone=[...a].filter(id=>!b.includes(id));if(add.length)pins.add[k]=add;if(gone.length)pins.remove[k]=gone;}
 if(Object.keys(pins.add).length||Object.keys(pins.remove).length)out.pins=pins;if(hasMapping(now.idMappings))out.idMappings=clone(now.idMappings);
 return out;
}
const emptyPatch=p=>!p||!Object.keys(p.rows).length&&!Object.keys(p.maps).length&&!Object.keys(p.values).length&&!p.cues&&!p.external&&!p.order&&!p.deleted&&!p.replacements&&!p.pins&&!p.idMappings;
/* 没保存的改动 */
let inflight=null;
/* 尚未得到回复的写入：编号 → {id, 那次的改号, 那次新增的行}。回复丢了也能从磁盘上的记录看出其实写成了 */
const attempts=new Map(),ownSaves=new Set();
async function storyPatch(){
 if(!S.doc||S.deferredProject)return null;if(textDirtyTimer!==null)updateDirty();if(!S.dirty&&!inflight)return null;
 for(;;){const signature=currentSignature(),before=savedState().doc.talks,changed=Remote.changed(S.doc.talks,before);await Remote.ensure(S.doc.talks,changed);await Remote.ensure(before,changed.filter(id=>id in before));if(!S.doc)return null;if(currentSignature()===signature)break;}
 const saved=savedState(),out=storyDiff(S,saved),lanes=lanesOf(S,saved,out);if(lanes)out.lanes=lanes;for(const key of ['talks','options']){const d=out.rows[key];if(d?.remove.length)d.gone=clone(Object.fromEntries(d.remove.filter(id=>saved.doc[key][id]).map(id=>[id,saved.doc[key][id]])));}if(inflight){const all=composeMappings(inflight,S.idMappings);if(hasMapping(all))out.idMappings=all;else delete out.idMappings;}
 out.at={event:S.event,selected:S.selected};out.seen=S.saveCount||0;if(attempts.size)out.tries=[...attempts.values()];if(S.replaced?.length)out.replaced=clone(S.replaced);return out;
}
/* 音效按句、背景音乐按范围各自合并；一句话只属于一个范围 */
function layCues(cues,d,written=new Set()){const out={version:1,sfx:{},bgm:[],...cues};for(const part of CUE_MAPS)if(d[part])out[part]=layMap(out[part]||{},d[part]);if(d.bgm)out.bgm=layMusic(out.bgm||[],d.bgm,written);return out;}
/* 这里换过范围的句子：编号 → 现在的范围，没有就是 undefined */
function movedMusic({set,base}){
 const by=rows=>new Map(Object.entries(rows||{}).flatMap(([g,row])=>ids(row.talkIds).map(id=>[id,g]))),was=by(base),now=by(set);return new Map([...was.keys(),...now.keys()].filter(id=>was.get(id)!==now.get(id)).map(id=>[id,now.get(id)]));
}
/* 同一个范围两边都改过时，各自加入、移出的句子都算数，曲目、音量等逐项合并（与 save_all.py 的 _music 相同）。
   written 是这里新写的句子：别处撤掉了音乐，这里只是接着往下写，音乐不再回来 */
function layMusic(there,d,written){
 const moved=movedMusic(d),out=new Map(),bare=g=>({...clone(g),talkIds:0});
 for(const g of there){const id=String(g.id),mine=d.set[id],base=d.base?.[id];if(d.remove.includes(id))continue;out.set(id,{...(mine?base?Desk.mergeRow(bare(base),bare(mine),bare(g)):clone(mine):g),talkIds:ids(g.talkIds).filter(t=>!moved.has(t))});}
 for(const [id,g]of Object.entries(d.set)){const base=d.base?.[id];if(!out.has(id)&&base&&sameValue(bare(base),bare(g))&&ids(base.talkIds).every(t=>ids(g.talkIds).includes(t))&&ids(g.talkIds).every(t=>ids(base.talkIds).includes(t)||written.has(t)))continue;const kept=out.get(id)?.talkIds||[],taken=new Set([...out].flatMap(([k,x])=>k===id?[]:x.talkIds));out.set(id,{...(out.get(id)||clone(g)),talkIds:joinOrder(ids(g.talkIds).filter(t=>moved.has(t)||kept.includes(t)||!out.has(id)&&!taken.has(t)),kept)});}
 return [...out.values()].filter(g=>g.talkIds.length);
}
/* 范围跟着新写的句子走：写在范围中间的、接在最后一句后面的，与前一句同属一个范围。list 是这一段的阅读顺序，fits(新句, 前一句, 范围) 可以不接 */
function stretchMusic(cues,fresh,list,fits=()=>true){
 const groups=cues?.bgm;if(!groups?.length||!fresh.size)return;const of=new Map(groups.flatMap(g=>ids(g.talkIds).map(id=>[id,g])));
 list.forEach((id,i)=>{
  const before=list[i-1],g=of.get(before);if(!g||!fresh.has(id)||of.has(id))return;const next=list.slice(i+1).find(x=>!fresh.has(x)||of.has(x));if(next!==undefined&&of.get(next)!==g||!fits(id,before,g))return;
  g.talkIds=ids(g.talkIds);g.talkIds.splice(g.talkIds.indexOf(before)+1,0,id);of.set(id,g);
 });
}
/* ── 走向 ── 事件的主线、每个选项、每条另外的去向各是一串对话：位置 → [编号, 接到哪一句, 从哪一句分出来]。
   两边都插入、移动或删除过对话时，逐句比较“下一句”会接成一圈或漏掉几句，所以整串合并以后再重新接上。
   事件外的一段对话同样处理，在这里记作“@分组”：每个用途从哪一句进入，相当于事件的第一句 */
const outsideOf=e=>String(e)[0]==='@'?String(e).slice(1):'',laneOwner=(T,e)=>outsideOf(e)?T.doc.externalDialogueFolders?.[outsideOf(e)]:T.doc.events?.[e];
/* 分组里没有别处通向的几句排在前面，然后是从中间进入的用途 */
function outsideStarts(T,folder,talks){
 const own=ids(folder.talkIds).filter(id=>talks[id]),entries=(folder.uses||[]).map(u=>Number(u.entryId)).filter(id=>own.includes(id)),led=new Set();
 for(const id of own)for(const n of [...ids(talks[id].nextTalk),...ids(talks[id].nextTalk2),...ids(talks[id].option).flatMap(o=>[...ids(T.doc.options?.[o]?.talkId),...ids(T.doc.options?.[o]?.talkId2)])])if(n!==id)led.add(n);
 const roots=[...entries,...own].filter(id=>!led.has(id));return [...new Set([...roots,...entries,...(roots.length?[]:own.slice(0,1))])];
}
function laneMap(T,event,like=null){
 const doc=T.doc,talks=Remote.routingTable(doc.talks),folders=T.branchFolders||{},out={},seen=new Set(),todo=[],e=laneOwner(T,event),inside=outsideOf(event)&&e?new Set(ids(e.talkIds)):null;if(!e)return out;const groups=new Map();for(const [k,f]of Object.entries(folders))if(f?.kind==='condition'){const id=Number(f.parentTalkId);groups.set(id,[...(groups.get(id)||[]),[k,f]]);}
 const option=(o,parent)=>{for(const field of ['talkId','talkId2'])ids(doc.options?.[o]?.[field]).forEach((id,i)=>{if(id>0||!i)todo.push(['options|'+o+'|'+field+'|'+i,id,parent]);});if(doc.options?.[o]&&!ids(doc.options[o].talkId).length)todo.push(['options|'+o+'|talkId|0',0,parent]);};
 if(inside)outsideStarts(T,e,talks).forEach((id,i)=>todo.push(['external|'+i,id,0]));else{(ids(e.talkId).length?ids(e.talkId):[0]).forEach((id,i)=>todo.push(['events|'+event+'|talkId|'+i,id,0]));for(const o of ids(e.options))option(o,0);}
 for(let n=0;n<todo.length;n++){
  const [key,start,parent]=todo[n],list=[];if(key in out)continue;let id=start;
  while(id>0&&talks[id]&&!seen.has(id)&&(!inside||inside.has(id))){
   seen.add(id);list.push(id);const t=talks[id],group=groups.get(id),choices=Branches.choices(t),next=ids(t.nextTalk);
   ids(t.nextTalk2).forEach((to,i)=>{if(!group)todo.push(['talks|'+id+'|nextTalk2|'+i,to,id]);});for(const o of choices)option(o,id);
   if(group){for(const [k,f]of group){const own=ids(f.talkIds).filter(x=>talks[x]&&!seen.has(x));for(const x of own){seen.add(x);for(const o of Branches.choices(talks[x]))option(o,x);}out['folders|'+k]=[own,0,id];}id=ids(group[0][1].baseNext)[0]||0;}
   else if(choices.length){const count=new Map();for(const o of choices){const c=folders[Branches.key(id,o)]?.continuation;if(c?.kind==='talk')count.set(Number(c.talkId),(count.get(Number(c.talkId))||0)+1);}id=[...count].sort((a,b)=>b[1]-a[1])[0]?.[0]||0;}
   else{next.slice(1).forEach((to,i)=>todo.push(['talks|'+id+'|nextTalk|'+(i+1),to,id]));id=next[0]||0;}
  }
  const c=key.startsWith('options|')&&key.includes('|talkId|')&&folders[Branches.key(parent,key.split('|')[1])]?.continuation;out[key]=[list,id>0?id:c?.kind==='event'?-Number(c.eventId):0,parent];   // 接续另一个事件的，记作负的事件编号
 }
 return inside&&like?sameStarts(out,like):out;
}
/* 事件外对话的开头没有固定的位置：和原来的哪一串相同的句子最多，就是哪一串 */
function sameStarts(lanes,like){
 const outer=k=>k.startsWith('external|'),left=new Set(Object.keys(like).filter(outer)),names={},share=([list,to],[was,there])=>list.length||was.length?list.filter(id=>was.includes(id)).length:to===there?1:0;
 for(const k of Object.keys(lanes).filter(outer)){const best=[...left].map(n=>[n,share(lanes[k],like[n])]).filter(x=>x[1]).sort((a,b)=>b[1]-a[1])[0]?.[0];if(best){left.delete(best);names[k]=best;}}
 return Object.fromEntries(Object.entries(lanes).map(([k,l])=>[!outer(k)?k:names[k]||'external|+'+(l[0][0]||l[1]),l]));
}
/* 只改了选项或对话夹的，算在所属的那一句上 */
function changedParents(now,before,p){
 const folders=p.maps.branchFolders||{},out=new Set(Object.values({...folders.base,...folders.set}).map(f=>Number(f?.parentTalkId)).filter(Boolean)),left=new Set([...Object.keys(p.rows.options?.set||{}),...(p.rows.options?.remove||[])].map(Number));
 for(const T of [now,before])for(const f of Object.values(T.branchFolders||{}))if(left.has(Number(f?.optionId))){out.add(Number(f.parentTalkId));left.delete(Number(f.optionId));}
 if(left.size)for(const T of [now,before]){const rows=Remote.routingTable(T.doc.talks);for(const id of IndexedTalks.keysWithField(T.doc.talks,'option'))if(ids(rows[id]?.option).some(o=>left.has(o)))out.add(Number(id));}
 return out;
}
/* 改动里涉及的事件，改之前和改之后的走向；没有动过先后的事件只记一份 */
function lanesOf(now,before,p,known=new Map()){
 const events=new Set(Object.keys(p.rows.events?.set||{}).map(Number)),d=p.rows.talks,out={};const touched=new Set([...Object.keys(d?.set||{}),...(d?.remove||[]),...changedParents(now,before,p),...Object.values(p.cues?.bgm?.set||{}).flatMap(g=>ids(g.talkIds))].map(Number));for(const id of touched)for(const T of [now,before])for(const e of ids(T.doc.talkOwners?.[id]))events.add(e);
 for(const key of Object.keys(p.maps.externalDialogueFolders?.set||{}))events.add('@'+key);for(const T of [now,before])for(const [key,f]of Object.entries(T.doc.externalDialogueFolders||{}))if(ids(f?.talkIds).some(id=>touched.has(id)))events.add('@'+key);
 for(const e of events){if(!laneOwner(now,e)||!laneOwner(before,e))continue;if(!known.has(e))known.set(e,laneMap(before,e));const base=known.get(e),mine=laneMap(now,e,base);out[e]=sameValue(mine,base)?{mine}:{mine,base};}
 return Object.keys(out).length?out:null;
}
/* 没有动过前后关系的那些句子以外，被挪动过的句子：在两串里都有、但先后变了，或换到了另一串 */
function movedLines(base,side){
 const at=new Map(),out=new Set();for(const [key,[list]]of Object.entries(base))list.forEach((id,i)=>at.set(id,[key,i]));
 for(const [key,[list]]of Object.entries(side)){
  const same=list.filter(id=>at.has(id)&&(at.get(id)[0]===key||(out.add(id),false))),best=[],from=new Map();   // 最长的一段仍按原来的先后，其余就是挪动过的
  for(const id of same){const v=at.get(id)[1];let a=0,b=best.length;while(a<b){const m=a+b>>1;if(at.get(best[m])[1]<v)a=m+1;else b=m;}from.set(id,best[a-1]);best[a]=id;}
  const stay=new Set();for(let id=best.at(-1);id!==undefined;id=from.get(id))stay.add(id);for(const id of same)if(!stay.has(id))out.add(id);
 }
 return out;
}
function reconnect(T,{event,mine,base,theirs}){
 const doc=T.doc,talks=doc.talks,folders=T.branchFolders,W={},at=new Map(),known=side=>new Set(Object.values(side).flatMap(l=>l[0])),old=known(base),there=known(theirs);
 const alive=key=>{const [table,id,field,i]=key.split('|');if(table==='external')return true;if(table==='folders')return !!folders[id];const row=doc[table]?.[id];return !!row&&(table!=='options'||!!parentOf(key)||ids(doc.events[event]?.options).includes(Number(id)))&&(table!=='talks'||ids(row[field]).length>Number(i));};
 const parentOf=key=>{const [,id]=key.split('|');for(const side of [mine,theirs]){const p=side[key]?.[2];if(p&&talks[p]&&(!key.startsWith('options')||ids(talks[p].option).includes(Number(id))))return p;}return 0;};
 const keys=[...new Set([...Object.keys(mine),...Object.keys(theirs)])].filter(alive),main=keys.find(k=>/^(events|external)\|/.test(k));if(!main)return;
 for(const key of keys)W[key]=[];for(const key of keys)for(const id of mine[key]?.[0]||[])if(talks[id]&&!at.has(id)){at.set(id,key);W[key].push(id);}
 const fresh=id=>!old.has(id)&&!there.has(id),insert=(key,i,id)=>{const list=W[key];while(i<list.length&&fresh(list[i]))i++;list.splice(i,0,id);at.set(id,key);};
 const mineMoved=movedLines(base,mine),theirMoved=movedLines(base,theirs),seat=(side,key,index,id,skip=null)=>{   // 挪动过的句子以没有挪动的那一句为准
  for(let i=index-1;i>=0;i--){const p=side[key][0][i];if(p!==id&&at.has(p)&&!skip?.has(p))return insert(at.get(p),W[at.get(p)].indexOf(p)+1,id);}
  if(W[key])return insert(key,0,id);const parent=side[key][2];if(parent&&at.has(parent))return insert(at.get(parent),W[at.get(parent)].indexOf(parent)+1,id);
  if(parent)for(const [k,[list]]of Object.entries(side)){const i=list.indexOf(parent);if(i>=0&&k!==key)return seat(side,k,i,id);}return insert(main,W[main].length,id);
 };
 for(const [key,[list]]of Object.entries(theirs))list.forEach((id,i)=>{if(!talks[id]||at.has(id)&&(!theirMoved.has(id)||mineMoved.has(id)))return;const moved=at.has(id);if(moved){const own=W[at.get(id)];own.splice(own.indexOf(id),1);at.delete(id);}seat(theirs,key,i,id,moved?mineMoved:null);});
 for(const [key,[list]]of Object.entries(mine))list.forEach((id,i)=>{if(talks[id]&&!at.has(id))seat(mine,key,i,id);});
 // 接到哪一句：原来接着“分出来的那一句的下一句”的，合并后仍接着下一句
 const where=(side,id)=>Object.values(side).find(l=>l[0].includes(id)),after=(side,id,depth=0)=>{const l=id&&where(side,id);if(!l||depth>40)return 0;return l[0][l[0].indexOf(id)+1]||Math.max(0,l[1]);},ends=new Map();
 const leaves=(key,parent)=>{const [table,id]=key.split('|');return table==='options'&&folders[Branches.key(parent,id)]?.continuation?.kind==='event';};   // 选项接续另一个事件，不再回到这一段
 const end=(key,depth=0)=>{
  if(ends.has(key))return ends.get(key);ends.set(key,0);const own=mine[key]&&(!theirs[key]||!base[key]||mine[key][1]!==base[key][1])?mine:theirs,to=own[key][1],parent=parentOf(key);let v=to;
  if(to<0||leaves(key,parent))v=0;else if(parent&&to===after(own,own[key][2])){const k=at.get(parent),i=W[k].indexOf(parent);v=W[k][i+1]||(depth>40?0:end(k,depth+1));}
  else if(to&&!talks[to]){const next=ids(T.replacements?.[to]).find(id=>talks[id]);v=next||(parent?W[at.get(parent)]?.[W[at.get(parent)].indexOf(parent)+1]||0:0);}
  ends.set(key,v);return v;
 };
 const put=(row,field,value)=>{if(row&&!sameValue(ids(row[field]),value))row[field]=value;},go=(id,next)=>{
  const t=talks[id];if(Timeline.entries(folders,id).length)return Timeline.setNext(doc,folders,id,next?[next]:[]);const list=ids(t.nextTalk);
  if(list.length>1)return put(t,'nextTalk',next?[next,...list.slice(1)]:list);if(Branches.choices(t).length){if(list.length)put(t,'nextTalk',next?[next]:[]);return;}put(t,'nextTalk',next?[next]:[]);
 };
 const entered=new Set();for(const key of keys){
  const [table,id,field,i]=key.split('|'),list=W[key],to=end(key),row=doc[table]?.[id];
  if(table==='folders'){const f=folders[id];f.talkIds=list;list.forEach((x,n)=>go(x,list[n+1]||f.exitId));Timeline.sync(doc,folders,f.parentTalkId,true);continue;}
  list.forEach((x,n)=>go(x,list[n+1]||to));
  // “确定”和接续的事件只留在最后一句上
  if(list.length>1||to)for(const x of to?list:list.slice(0,-1)){
   const t=talks[x],last=talks[list.at(-1)],v=Branches.ending(t),queued=Branches.queuedEvent(t),event=[mine,theirs].some(side=>side[key]?.[0].at(-1)===x)&&queued,open=!to&&!Branches.choices(last).length;if(Branches.choices(t).length||!event&&(!v||queued))continue;
   t.option=[];if(event)Branches.queueEvent(t,event,false);if(open&&(v!==1||event)&&!ids(last.option).length)last.option=[v||1];if(open&&event&&!Branches.queuedEvent(last))Branches.queueEvent(last,event);
  }
  const first=list[0]||to,f=table==='options'&&folders[Branches.key(parentOf(key),id)];
  // 事件外的对话：从这一串开头进入的用途，跟着换到合并后的第一句
  if(table==='external'){const was=[mine,theirs,base].map(side=>side[key]&&(side[key][0][0]||side[key][1]));if(first)for(const u of doc.externalDialogueFolders[outsideOf(event)].uses||[])if(!entered.has(u)&&was.includes(Number(u.entryId))){u.entryId=first;entered.add(u);}continue;}
  if(f&&field==='talkId'){f.talkIds=list;if(to)f.continuation={kind:'talk',talkId:to};else if(f.continuation?.kind==='talk')f.continuation={kind:'end'};
   const event=f.continuation?.kind==='event'&&Branches.queuedEvent(row);if(event&&list.some(x=>Branches.queuedEvent(talks[x])))Branches.queueEvent(row,event,false);}   // 两边都接续了事件：只排一次
  const now=ids(row[field]),want=now.slice();if(first)want[Number(i)]=first;else if(table!=='events'||!list.length&&want[i]&&!talks[want[i]])want.splice(Number(i),1);put(row,field,want);
 }
 // 剧本栏里的先后与播放的先后一致，选项里的对话跟在所属的一句后面
 const inner=new Map(),placed=new Set(T.order),flat=key=>W[key].flatMap(id=>[id,...(inner.get(id)||[]).flatMap(flat)]);for(const key of keys){const p=parentOf(key);if(p&&(key.startsWith('folders|')||folders[Branches.key(p,key.split('|')[1])]&&key.includes('|talkId|')))inner.set(p,[...(inner.get(p)||[]),key]);}
 const nested=new Set([...inner.values()].flat());for(const key of keys){if(nested.has(key))continue;const list=flat(key).filter(id=>placed.has(id)),set=new Set(list);let n=0;if(list.length>1)T.order=T.order.map(id=>set.has(id)?list[n++]:id);}
}
/* 缺少的编号补在它前面那一句的后面 */
function joinOrder(first,second){const have=new Set(first),after=new Map();let before=null;for(const id of second){if(have.has(id)){before=id;continue;}if(!after.has(before))after.set(before,[]);after.get(before).push(id);}return after.size?[...(after.get(null)||[]),...first.flatMap(id=>[id,...(after.get(id)||[])])]:first;}
/* 只是接续变了，内容没有改 */
const onlyLinks=(a,b)=>{const strip=r=>{const c={...clone(r)};delete c.nextTalk;delete c.nextTalk2;c.option=Branches.choices(c);return c;};return sameValue(strip(a),strip(b));};
/* 把一份改动铺到一份剧情上（当前的，或撤销记录里的）。两边改过同一段文字时以这份改动为准，别处的那一版记进 lost */
function layOn(T,p,lost=null){
 const all=Object.entries(p.lanes||{}).filter(([e])=>laneOwner(T,e)).map(([e,l])=>({event:outsideOf(e)?e:Number(e),mine:l.mine,base:l.base||l.mine,theirs:laneMap(T,e,l.base||l.mine)})),plans=all.filter(x=>x.mine!==x.base&&!sameValue(x.theirs,x.base)),covered=new Set(all.flatMap(x=>[x.mine,x.theirs].flatMap(l=>Object.entries(l).flatMap(([key,[list]])=>[key,...list]))));
 const forks=[];for(const [id,row]of Object.entries(p.rows?.talks?.set||{})){if(covered.has(Number(id)))continue;const base=p.rows.talks.base?.[id],now=T.doc.talks[id];if(base&&now&&!sameValue(ids(base.nextTalk),ids(row.nextTalk))&&!sameValue(ids(base.nextTalk),ids(now.nextTalk))&&!sameValue(ids(now.nextTalk),ids(row.nextTalk)))forks.push([ids(row.nextTalk),ids(now.nextTalk),ids(base.nextTalk)]);}
 // 选项和事件的第一句同理：两边各自在同一处插入了内容，接成一串
 for(const [key,field]of [['talks','nextTalk2'],['options','talkId'],['options','talkId2'],['events','talkId']])for(const [id,row]of Object.entries(p.rows?.[key]?.set||{})){if(covered.has(key+'|'+id+'|'+field+'|0'))continue;const base=p.rows[key].base?.[id],now=T.doc[key]?.[id],[a,b,c]=[row,now,base].map(r=>ids(r?.[field]));if(base&&now&&a.length===1&&b.length===1&&c.length<2&&!sameValue(a,b)&&!sameValue(a,c)&&!sameValue(b,c))forks.push([a,b,c]);}
 const stay=[];for(const [key,d]of Object.entries(p.rows||{})){const rows=T.doc[key]??={};for(const id of d.remove)if(!(d.gone?.[id]&&rows[id]&&!(key==='talks'?onlyLinks(d.gone[id],rows[id]):sameValue({...d.gone[id],talkId:0,talkId2:0},{...rows[id],talkId:0,talkId2:0}))))delete rows[id];else if(key==='talks')stay.push(id);for(const [id,row]of Object.entries(d.set)){if(key==='talks'&&d.base?.[id]&&!rows[id]&&all.length){if(onlyLinks(d.base[id],row))continue;stay.push(id);}if(lost&&d.base?.[id]&&rows[id])for(const [path,other]of Desk.overlaps(d.base[id],row,rows[id]))lost.push({t:key,id:Number(id),path,other:clone(other)});rows[id]=clone(d.base?.[id]&&rows[id]?Desk.mergeRow(d.base[id],row,rows[id]):row);const list=T.localIds[key]??=[];if(!list.map(Number).includes(Number(id)))list.push(Number(id));}}
 // 这里删掉的句子别处刚改过内容：留下，只去掉已经不在的选项
 for(const id of stay){const t=T.doc.talks[id],list=ids(t.option).filter(o=>Branches.ending({option:[o]})||T.doc.options[o]);if(list.length!==ids(t.option).length)t.option=list;}
 // 两边都在同一句后面加了新内容：窗口里的在前，另一处的接在它后面
 for(const [mine,theirs,old]of forks){let id=mine[0];const seen=new Set();while(id&&T.doc.talks[id]&&!seen.has(id)&&!theirs.includes(id)){seen.add(id);const next=ids(T.doc.talks[id].nextTalk);if(!next.length||sameValue(next,old)){if(theirs.length&&!theirs.includes(id))T.doc.talks[id].nextTalk=theirs.slice();break;}id=next[0];}}
 for(const [key,value]of Object.entries(p.values||{}))T.doc[key]=clone(value);if(p.cues)T.doc.audioCues=layCues(T.doc.audioCues,p.cues,new Set(Object.keys(p.rows?.talks?.set||{}).filter(id=>!p.rows.talks.base?.[id]).map(Number)));const maps=p.maps||{};if(T.doc.audioCues?.bgm?.some(g=>ids(g.talkIds).some(id=>!(id in T.doc.talks))))T.doc.audioCues.bgm=T.doc.audioCues.bgm.map(g=>({...g,talkIds:ids(g.talkIds).filter(id=>id in T.doc.talks)})).filter(g=>g.talkIds.length);
 for(const key of ['externalDialogueFolders','eventGrades','talkOwners'])if(maps[key])T.doc[key]=layRows(T.doc[key]||{},maps[key]);if(maps.premises)T.premises=layMap(T.premises,maps.premises);if(maps.branchFolders){
  // 别处让选项接续另一个事件，这里的去向只是随前后的句子变过：仍然接续那个事件
  const d=maps.branchFolders,kind=f=>f?.continuation?.kind,events=Object.keys(d.set).filter(k=>kind(T.branchFolders[k])==='event'&&![d.base?.[k],d.set[k]].some(f=>kind(f)==='event')).map(k=>[k,T.branchFolders[k].continuation]);
  T.branchFolders=Object.fromEntries(Object.entries(layRows(T.branchFolders,d)).filter(([key,f])=>!(key in d.set)||T.doc.talks[f.parentTalkId]));for(const [k,c]of events)if(T.branchFolders[k])T.branchFolders[k].continuation=clone(c);
 }
 if(p.external){const gone=new Set(p.external.remove);T.doc.externalDialogueIds=[...new Set([...ids(T.doc.externalDialogueIds),...p.external.add])].filter(id=>!gone.has(id));}
 // 事件外对话里留下来的句子仍在原来的分组里
 for(const id of stay.map(Number))for(const {event,mine,base}of all){const f=outsideOf(event)&&[mine,base].some(side=>Object.values(side).some(l=>l[0].includes(id)))&&laneOwner(T,event);if(!f)continue;if(!ids(f.talkIds).includes(id))f.talkIds=[...ids(f.talkIds),id];if(!ids(T.doc.externalDialogueIds).includes(id))T.doc.externalDialogueIds=[...ids(T.doc.externalDialogueIds),id];}
 if(p.deleted)T.deleted=[...new Set([...T.deleted,...p.deleted])];if(p.replacements)T.replacements={...T.replacements,...clone(p.replacements)};
 const pins=p.pins||(p.pinned?{add:p.pinned,remove:{}}:null);if(pins)T.pinned=Object.fromEntries(['talks','options','events'].map(k=>{const gone=new Set(pins.remove[k]||[]);return [k,new Set([...(T.pinned[k]||[]),...(pins.add[k]||[])].filter(id=>!gone.has(id)))];}));if(p.idMappings)T.idMappings=composeMappings(T.idMappings,p.idMappings);
 const known=new Set(Object.keys(T.doc.talks).map(Number));T.order=p.order?joinOrder(p.order.filter(id=>known.has(id)),T.order.filter(id=>known.has(id))):T.order.filter(id=>known.has(id));for(const id of Object.keys(p.rows?.talks?.set||{}).map(Number))if(known.has(id)&&!T.order.includes(id))T.order.push(id);
 for(const plan of stay.length?all:plans)try{reconnect(T,plan);}catch(error){console.error(error);}
 // 这里设置了播放范围，别处同时在范围的末句后面接着写：范围延长到那几句。同一范围里的句子按阅读顺序排
 if(p.cues?.bgm){
  const moved=movedMusic(p.cues.bgm),lines=side=>Object.values(side).flatMap(l=>l[0]),at=new Map(T.order.map((id,i)=>[id,i]));
  for(const {base,theirs}of all){const old=new Set(lines(base)),fresh=new Set(lines(theirs).filter(id=>!old.has(id)&&!moved.has(id))),scope=new Set([...lines(theirs),...old,...moved.keys()]);stretchMusic(T.doc.audioCues,fresh,T.order.filter(id=>scope.has(id)&&T.doc.talks[id]),(_,before)=>moved.get(before)||fresh.has(before));}
  for(const g of T.doc.audioCues.bgm)if(g.id in p.cues.bgm.set)g.talkIds.sort((a,b)=>at.get(a)-at.get(b));
 }
}
/* ── 另一版 ── 与别处改了同一段文字、还没有保存的地方：[{t, id, path, other}]，编号是已保存内容里的编号。保存时一起交给后端留存 */
const replacedKey=x=>x.t+'|'+x.id+'|'+JSON.stringify(x.path),joinReplaced=(old,more)=>[...new Map([...old,...more].map(x=>[replacedKey(x),x])).values()];
/* 这几处现在的样子；作者改回去了、或改得与别处一样的不算 */
function replacedNow(){
 if(!S.replaced?.length)return [];const before=savedDoc();return S.replaced.flatMap(x=>{
  const table=Object.keys(STORY_TABLES).find(t=>STORY_TABLES[t]===x.t),id=Number(S.idMappings?.[table]?.[x.id]??x.id),row=S.doc[x.t]?.[id],old=before?.[x.t]?.[x.id];if(!row||!old)return [];
  let kept,was;try{kept=Desk.spot(row,x.path);was=Desk.spot(old,x.path);}catch{return [{x,table,id,path:x.path,other:x.other,kept:''}];}   // 正文没有读入时无从比较，先留着
  return sameValue(kept,was)||sameValue(kept,x.other)?[]:[{x,table,id,path:x.path,other:x.other,kept:clone(kept??'')}];});
}
/* 合并要用到两边的正文，先读入再铺上去 */
const needText=(patches,talks)=>Remote.ensure(talks,[...new Set(patches.flatMap(p=>Object.keys({...p?.rows?.talks?.base,...p?.rows?.talks?.gone})))].filter(id=>id in talks));
async function layStory(p){
 if(!p||!S.doc)return;await needText([p],S.doc.talks);const lost=[];layOn(S,p,lost);S.replaced=joinReplaced([...S.replaced||[],...p.replaced||[]],lost);
 if(p.at&&(p.at.event==='all'||S.doc.events[p.at.event]))S.event=p.at.event;if(p.at&&S.doc.talks[p.at.selected])S.selected=p.at.selected;
 StudentAgeEventOwnership.sync(S.doc,S.branchFolders);updateDirty();render();
}
/* 临时换成另一份剧情做一步同步计算 */
function withState(state,fn){const live=Object.fromEntries([...FIELDS,'event','selected','activeFolder'].map(k=>[k,S[k]]));Object.assign(S,state);try{return fn();}finally{Object.assign(S,live);}}

/* ── 编号被别处整理过 ── 把还没保存的改动换成新的编号 */
function idMapper(mappings){
 const pick=t=>{const by=new Map(Object.entries(mappings[t]||{}).map(([a,b])=>[Number(a),Number(b)]));return id=>{const n=Number(id),v=by.get(n);return v===undefined?n:v;};},mt=pick('TalkCfg'),mo=pick('OptionCfg'),me=pick('EvtCfg'),all=arr=>arr==='native'?arr:ids(arr).map(mt);
 const key=k=>{if(!k)return k;const parts=String(k).split(':');parts[0]=String(mt(parts[0]));if(parts.length===2&&/^\d+$/.test(parts[1]))parts[1]=String(mo(parts[1]));return parts.join(':');};
 const folder=f=>{const g=clone(f);for(const field of ['parentTalkId','routerId','exitId','endId'])if(g[field]!==undefined)g[field]=mt(g[field]);for(const field of ['talkIds','baseNext','failureNext'])if(Array.isArray(g[field]))g[field]=all(g[field]);if(g.optionId!==undefined)g.optionId=mo(g.optionId);if(g.continuation?.kind==='talk')g.continuation.talkId=mt(g.continuation.talkId);if(g.continuation?.kind==='event')g.continuation.eventId=me(g.continuation.eventId);if(g.continuation?.kind==='targets')g.continuation.targets=all(g.continuation.targets);return g;};
 const external=f=>{const g=clone(f);g.talkIds=all(g.talkIds);if(g.giftEventId)g.giftEventId=me(g.giftEventId);for(const u of g.uses||[])u.entryId=mt(u.entryId);return g;};
 const premise=p=>{const q=clone(p);if(Number.isInteger(q.talkId))q.talkId=mt(q.talkId);for(const f of ['eventId','event'])if(q[f]!==undefined)q[f]=me(q[f]);return q;};
 const cues=c=>{for(const part of CUE_MAPS)if(c[part]&&typeof c[part]==='object')c[part]=Object.fromEntries(Object.entries(c[part]).map(([id,v])=>[String(mt(id)),v]));if(Array.isArray(c.bgm))c.bgm=c.bgm.map(g=>({...g,talkIds:all(g.talkIds)}));return c;};
 return {mt,mo,me,all,key,folder,external,premise,cues,row:{talks:mt,options:mo,events:me}};
}
async function remapPatches(list,mappings,own=true){
 if(own)asideMoved=composeMappings(asideMoved,mappings);
 const m=idMapper(mappings),table=key=>Object.keys(STORY_TABLES).find(t=>STORY_TABLES[t]===key),loose=[],seats=[];
 for(const p of list)for(const [key,d]of Object.entries(p.rows))for(const side of [d.set,d.base||{},d.gone||{}])for(const [id,row]of Object.entries(side)){loose.push([table(key),row]);seats.push([side,id]);}
 if(loose.length){const r=await api('/api/story/renumber',{projectId:S.project.id,mappings,tables:{},loose});r.loose.forEach(([,row],i)=>{const [side,id]=seats[i];side[id]=row;});}
 for(const p of list){
  for(const [key,d]of Object.entries(p.rows)){const to=m.row[key];if(!to)continue;for(const side of d.gone?['set','base','gone']:['set','base'])d[side]=Object.fromEntries(Object.entries(d[side]||{}).map(([id,row])=>[String(to(id)),{...row,id:to(id)}]));d.remove=d.remove.map(id=>String(to(id)));}
  const map=(name,key,value)=>{const d=p.maps[name];if(d){for(const side of d.base?['set','base']:['set'])d[side]=Object.fromEntries(Object.entries(d[side]).map(([k,v])=>[String(key(k)),value(v)]));d.remove=d.remove.map(k=>String(key(k)));}};
  map('branchFolders',m.key,m.folder);map('externalDialogueFolders',k=>k,m.external);map('premises',k=>k,m.premise);map('talkOwners',m.mt,v=>Array.isArray(v)?v.map(m.me):v);map('eventGrades',k=>k==='all'?k:m.me(k),v=>v);
  if(p.cues){for(const part of CUE_MAPS)if(p.cues[part]){p.cues[part].set=Object.fromEntries(Object.entries(p.cues[part].set).map(([id,v])=>[String(m.mt(id)),v]));p.cues[part].remove=p.cues[part].remove.map(id=>String(m.mt(id)));}if(p.cues.bgm)for(const side of ['set','base'])for(const g of Object.values(p.cues.bgm[side]||{}))g.talkIds=m.all(g.talkIds);}
  for(const x of p.replaced||[])if(m.row[x.t])x.id=m.row[x.t](x.id);
  if(p.external)p.external={add:m.all(p.external.add),remove:m.all(p.external.remove)};if(p.order)p.order=p.order.map(m.mt);if(p.deleted)p.deleted=p.deleted.map(m.mt);if(p.replacements)p.replacements=Object.fromEntries(Object.entries(p.replacements).map(([id,v])=>[String(m.mt(id)),m.all(v)]));
  for(const side of Object.values(p.pins||{}))for(const k of Object.keys(side))side[k]=side[k].map(m.row[k]);if(p.at){if(p.at.event!=='all')p.at.event=m.me(p.at.event);if(p.at.selected!=null)p.at.selected=m.mt(p.at.selected);}
  if(p.lanes){const slot=key=>{const [t,...rest]=key.split('|');return t==='external'?key:t==='folders'?t+'|'+m.key(rest.join('|')):[t,m.row[t](rest[0]),...rest.slice(1)].join('|');},side=l=>Object.fromEntries(Object.entries(l).map(([key,[list,to,parent]])=>[slot(key),[m.all(list),to<0?-m.me(-to):to&&m.mt(to),parent&&m.mt(parent)]]));p.lanes=Object.fromEntries(Object.entries(p.lanes).map(([e,l])=>[outsideOf(e)?e:String(m.me(e)),l.base?{mine:side(l.mine),base:side(l.base)}:{mine:side(l.mine)}]));}
  // 自己还没写下去的改号，起点也换成新的编号
  if(p.idMappings)p.idMappings=Object.fromEntries(Object.entries(p.idMappings).map(([t,x])=>[t,Object.fromEntries(Object.entries(x).map(([a,b])=>[String(mappings[t]?.[a]??a),b]))]));
 }
}
/* 让一份改动适合刚读到的内容：已经写成的那部分不再重复，别处整理过的编号跟着换，被别处占用的新编号改用空号 */
/* 两个号码换成同一个时，只有原来在内容里的那一个算数 */
function singleMappings(m){const out={};for(const [t,x]of Object.entries(m||{})){const there=savedDoc()?.[STORY_TABLES[t]]||{},by=new Map();for(const [a,b]of Object.entries(x))if(!by.has(b)||!(by.get(b)in there)&&a in there)by.set(b,a);out[t]=Object.fromEntries([...by].map(([b,a])=>[a,b]));}return out;}
async function fitPatches(list,{seen=0,tries=[],T=S}={}){
 asideMoved={};const log=T.saves||[],reached=new Set(log.map(s=>s.id).filter(Boolean)),mine=new Set(),known=new Set([...ownSaves,...tries.map(t=>t.id)]);
 for(const a of tries)if(reached.has(a.id)){for(const p of list)if(p.idMappings)p.idMappings=composeMappings(inverse(a.mappings),p.idMappings);for(const [t,made]of Object.entries(a.made))for(const id of made)mine.add(t+'|'+id);}
 // 自己新写的行还没有写下去，它们的编号与别处改号无关：先挪到一边，别处的改号铺完再放回，放回时避开已被占用的编号
 const foreign=log.filter(s=>s.n>seen&&!known.has(s.id)&&hasMapping(s.mappings)),fresh={},aside={},home={};let spare=2147000000;
 for(const [t,key]of NEW_ROWS)for(const p of list){const d=p.rows[key];for(const [id,row]of Object.entries(d?.set||{}))if(!d.base?.[id]&&!mine.has(t+'|'+id)&&!fresh[t]?.[id]){(fresh[t]??={})[id]=row;(aside[t]??={})[id]=++spare;}}
 const some=Object.keys(fresh).length;if(foreign.length&&some)await remapPatches(list,aside);
 // 别处删掉的句子，编号随后又给了另一句：这里还指着它的改动不能落到新的那一句上
 const gone={};for(const s of foreign){const m=singleMappings(s.mappings);for(const [t,x]of Object.entries(m))for(const b of Object.values(x))if(!(b in x)){x[b]=++spare;(gone[t]??={})[spare]=b;}await remapPatches(list,m);}
 for(const [t,key]of NEW_ROWS)for(const p of list){const d=p.rows[key];if(!d||!gone[t])continue;d.remove=d.remove.filter(id=>!(id in gone[t]));for(const id of Object.keys(d.set))if(id in gone[t]&&d.base?.[id]&&(key==='talks'?onlyLinks(d.base[id],d.set[id]):key==='options')){delete d.set[id];delete d.base[id];}}
 // 要接上的是刚读到的这一份，磁盘此刻可能又被改过号：这一份里已经用掉的编号一起带去，以它为准
 // 内容相同不代表是同一条：两处可能各写了一句“好的”。只有作者指定的编号，或保存记录已经不全、无从对证时，才按内容认
 const lost=tries.some(t=>!reached.has(t.id))&&(log[0]?.n??1)>seen+1,given=key=>new Set(list.flatMap(p=>p.pins?.add?.[key]||[]).map(String)),equal={};
 const FACTOR={EvtCfg:0,TalkCfg:1000,OptionCfg:100},used={},clash={};await Remote.ensure(T.doc.talks,Object.keys(fresh.TalkCfg||{}).filter(id=>id in T.doc.talks));
 for(const [t,key]of NEW_ROWS){const rows=fresh[t],there=T.doc[key];if(!rows)continue;const block=id=>FACTOR[t]?Math.floor(id/FACTOR[t]):0,blocks=new Set(Object.keys(rows).map(id=>block(Number(id))));used[t]=Object.keys(there).map(Number).filter(id=>blocks.has(block(id)));const pins=given(key);equal[t]=Object.keys(rows).filter(id=>lost||pins.has(id));clash[t]=Object.keys(rows).filter(id=>id in there&&!(equal[t].includes(id)&&Object.entries(rows[id]).every(([k,v])=>sameValue(there[id][k],v))));}
 // 对方删掉、这里又改过内容的句子留下来，换一个空号
 const back={};for(const [t,key]of NEW_ROWS)for(const p of list)for(const [id,row]of Object.entries(p.rows[key]?.set||{}))if(gone[t]?.[id])(back[t]??={})[gone[t][id]]=[id,row];
 for(const [t,rows]of Object.entries(back)){const there=T.doc[STORY_TABLES[t]],lines=Object.fromEntries(Object.entries(rows).map(([b,[,row]])=>[b,row])),x=(await api('/api/story/taken',{projectId:S.project.id,rows:{[t]:lines},clash:{[t]:Object.keys(lines)},used:{[t]:[...Object.keys(there),...Object.keys(fresh[t]||{})].map(Number)}})).mappings?.[t]||{},to={};for(const [b,[id]]of Object.entries(rows)){to[id]=Number(x[b]);(used[t]??=[]).push(Number(x[b]));}await remapPatches(list,{[t]:to});}
 if(!some||!foreign.length&&!Object.values(clash).some(x=>x.length))return;
 const r=await api('/api/story/taken',{projectId:S.project.id,rows:fresh,used,clash,equal});if(!foreign.length){if(hasMapping(r.mappings))await remapPatches(list,r.mappings);return;}
 for(const [t,x]of Object.entries(aside))home[t]=Object.fromEntries(Object.entries(x).map(([id,n])=>[n,Number(r.mappings?.[t]?.[id]??id)]));await remapPatches(list,home);
}
const NEW_ROWS=[['EvtCfg','events'],['TalkCfg','talks'],['OptionCfg','options']];

/* ── 接上别处的修改 ── 读入磁盘上的新内容，再把没保存的改动和撤销记录铺回去。
   铺回去之前那份改动一直算“未保存”，中途失败时窗口里的内容保持原样 */
const inverse=m=>Object.fromEntries(Object.entries(m||{}).map(([t,x])=>[t,Object.fromEntries(Object.entries(x).map(([a,b])=>[String(b),Number(a)]))]));
let rebasing=null;
let namesAside=null;
function rebaseStory(){return rebasing??=(async()=>{namesAside=null;movedTo={};try{return await doRebase();}finally{const names=namesAside;namesAside=null;if(names)await giveNames(names).catch(error=>console.error(error));}})().finally(()=>{rebasing=null;});}
/* 作者改过、还没有保存的编号。改号以后每一行都像是新写的，直接去接别处的修改会盖掉对方在原编号上的内容，
   所以先退回原来的编号，接好以后再改一次 */
async function setNamesAside(){
 if(!S.doc||!hasMapping(S.idMappings)||!isLocalProject(S.project))return;await storyQuiet();const load=projectLoadSequence,named={events:[],talks:[],options:[]};
 for(let i=0;i<80;i++){
  if(textDirtyTimer!==null)updateDirty();const all=S.idMappings=currentMappings();if(!hasMapping(all))return;
  const keep=(t,key)=>Object.entries(all[t]||{}).filter(([a,b])=>S.doc[key][b]&&(key==='events'||S.pinned[key].has(Number(b)))).map(([a,b])=>({row:S.doc[key][b],from:Number(a),to:Number(b)}));named.events=keep('EvtCfg','events');named.talks=keep('TalkCfg','talks');named.options=keep('OptionCfg','options');
  owed=all;if(await untidy(1)){for(const e of renumberDue)if(named.events.some(x=>x.to===e)){renumberDue.delete(e);renumberDue.add(named.events.find(x=>x.to===e).from);}for(const key of Object.keys(named))named[key]=[...(namesAside?.[key]||[]).filter(x=>!named[key].some(y=>y.from===x.from)),...named[key]];namesAside=named;return;}
  owed=null;await new Promise(r=>setTimeout(r,25));if(load!==projectLoadSequence||!S.doc)return;
 }
 throw Object.assign(Error('剧情仍在编辑，稍后自动重试。'),{later:true});
}
let asideMoved={},movedTo={};   // 接别处修改时，本窗口里的编号换到了哪里；没有接成时窗口里的编号没有变
async function giveNames(named){
 const now=(t,id)=>Number(movedTo[t]?.[id]??id),load=projectLoadSequence;
 for(const [key,t,give]of [['events','EvtCfg',(a,b)=>renameEvent(a,b,null)],['talks','TalkCfg',(a,b)=>runRenumber({TalkCfg:S.doc.talks[b]?{[a]:b,[b]:a}:{[a]:b}})],['options','OptionCfg',(a,b)=>runRenumber({OptionCfg:S.doc.options[b]?{[a]:b,[b]:a}:{[a]:b}})]])
  for(const {from,to}of named[key])for(let i=0;i<80;i++){if(load!==projectLoadSequence||!S.doc)return;const [,moved]=key==='events'?[]:[0,Object.entries(S.idMappings?.[t]||{}).find(([a])=>Number(a)===now(t,from))?.[1]],id=Number(moved??now(t,from));if(id===to||!S.doc[key][id])break;if(await give(id,to).catch(()=>false)){if(key!=='events')S.pinned[key].add(to);break;}await new Promise(r=>setTimeout(r,25));}
 updateDirty();
}
/* 只换内容，正在看的位置、选中的对话和输入焦点都不动 */
const CONTENT=['project','referenceResolution','revision','localIds','catalogAvailable','nativeRounds','goalImageIds','doc','premises','branchFolders','savedOwners','order','segmentSearch','pinned','catalogAll','catalogTalkIds','catalogIds','idMappings','deleted','replacements','saved','saves','saveCount'];
let touched=0,catalogTimer=null;addEventListener('studio-story-change',()=>{touched++;});
async function doRebase(){
 const id=S.project?.id;if(!id||!S.doc)return;await storyQuiet();const load=projectLoadSequence,same=()=>S.doc&&S.project?.id===id&&projectLoadSequence===load;
 // 读取期间可以继续编辑；新内容先摆在一旁
 const groups=!!S.doc.externalDialogueFolders,[data,outside]=await Promise.all([projectData(id),groups?externalGroups(id):null]);await STUDIO_IDS.refresh(id);if(!same())return;
 const live={...S};let T;try{installProject(id,data,true,S.selected,S.event);if(outside)putGroups(S,outside);S.saved=currentSignature();T={...S};}finally{Object.assign(S,live);}
 for(let turn=0;;turn++){
  if(textDirtyTimer!==null)updateDirty();await setNamesAside();if(!same())return;await null;const at=touched,patch=await storyPatch(),steps=await undoPatches();if(!same())return;
  // 没保存的改动先调整到适合新内容，用得到的正文先读好
  const list=[patch,...steps.map(x=>x.patch)].filter(Boolean);if(list.length)await fitPatches(patch?list:[{rows:{},maps:{},values:{}},...list],{seen:patch?.seen??steps.seen,tries:[...attempts.values()],T});
  await needText(list,T.doc.talks);const want=[S.selected,...visibleIds().slice(0,40)].filter(x=>x!=null&&x in T.doc.talks);await Remote.ensure(T.doc.talks,want,{pin:true});if(!same())return;
  if(touched!==at){if(turn>60)throw Object.assign(Error('剧情仍在编辑，稍后自动重试。'),{later:true});await new Promise(r=>setTimeout(r,Math.min(200*(turn+1),900)));if(!same())return;continue;}
  // 换上：从这里开始没有等待，界面不会停顿
  const writing=document.activeElement,range=writing&&'selectionStart'in writing?[writing.selectionStart,writing.selectionEnd]:null;
  const kept={...S};for(const k of CONTENT)S[k]=T[k];S.undo=[];S.redo=[];S.coalesce=null;invalidateStageMemo();displayMemo=null;
  // 铺不上去时窗口里的内容原样留着，不能只剩下磁盘上的那一份
  try{const lost=[];if(patch)layOn(S,patch,lost);S.replaced=joinReplaced(patch?.replaced||[],lost);}catch(error){Object.assign(S,kept);invalidateStageMemo();displayMemo=null;throw error;}attempts.clear();movedTo=asideMoved;if(S.event!=='all'&&!S.doc.events[S.event])S.event=values(S.doc.events)[0]?.id||'all';if(!(S.selected in S.doc.talks))S.selected=null;
  StudentAgeEventOwnership.sync(S.doc,S.branchFolders);relayUndo(steps);updateDirty();if(S.selected===null)S.selected=visibleIds()[0]??null;
  IndexedTalks.retain(S.doc.talks,MAPS.map(k=>S.doc[k]));render();if(S.selected!=null&&!Remote.ready(S.doc.talks,S.selected))selectTalk(S.selected);
  if(writing?.isConnected&&document.activeElement!==writing){writing.focus({preventScroll:true});if(range)try{writing.setSelectionRange(...range);}catch{}}
  clearTimeout(catalogTimer);catalogTimer=setTimeout(()=>{if(!same())return;loadAudioCatalog().catch(()=>{});},2500);return true;
 }
}
/* 事件外对话的分组不在剧情数据里，单独读一次 */
const externalGroups=id=>api('/api/external-dialogues?'+new URLSearchParams({projectId:id,metadata:'1'}));
function putGroups(T,data){const folders=clone(data.folders||{});for(const f of Object.values(folders))if(f)f.sequence=false;T.doc.externalDialogueFolders=folders;T.doc.externalDialogueIds=(data.talkIds||[]).map(Number).filter(id=>id in T.doc.talks);}
async function readExternal(){
 const data=await externalGroups(S.project.id),parts=IndexedTalks.parse(S.saved),T={doc:{talks:S.doc.talks}};putGroups(T,data);parts[0].externalDialogueFolders=clone(T.doc.externalDialogueFolders);parts[0].externalDialogueIds=T.doc.externalDialogueIds.slice();Object.assign(S.doc,{externalDialogueFolders:T.doc.externalDialogueFolders,externalDialogueIds:T.doc.externalDialogueIds});S.saved=signatureFromParts(parts);updateDirty();
}
/* 写进草稿的一份。作者改过、还没保存的编号单独记下，内容仍用原来的编号：重新打开时先接到磁盘此刻的内容上，再改一次编号 */
async function draftPatch(){
 for(let turn=0;;turn++){
  const p=await storyPatch();if(!p||!hasMapping(p.idMappings))return p;const all=p.idMappings,names={events:[],talks:[],options:[]};
  for(const [t,key]of NEW_ROWS)for(const [a,b]of Object.entries(all[t]||{}))if(S.doc[key][b]&&(key==='events'||S.pinned[key].has(Number(b))))names[key].push({from:Number(a),to:Number(b)});if(!Object.values(names).some(x=>x.length))return p;
  const signature=currentSignature(),saved=savedState(),state={doc:{...S.doc},order:S.order.slice(),deleted:S.deleted.slice(),replacements:clone(S.replacements),premises:clone(S.premises),branchFolders:clone(S.branchFolders),pinned:pinnedSnapshot(),idMappings:clone(all),localIds:clone(S.localIds)},m=await inSavedNumbers(state);
  if(!S.doc)return null;if(!m||currentSignature()!==signature){if(turn<3)continue;return p;}
  const out=storyDiff(state,saved),lanes=lanesOf(state,saved,out);if(lanes)out.lanes=lanes;const {event,selected}=p.at;out.at={event:event==='all'?event:m.me(event),selected:selected==null?selected:m.mt(selected)};out.seen=p.seen;if(p.tries)out.tries=p.tries;if(p.replaced)out.replaced=p.replaced;out.names=names;return out;
 }
}
/* 草稿里的剧情部分 */
async function applyDraft(p){if(!S.doc)return;if(p.maps?.externalDialogueFolders||p.external||Object.keys(p.lanes||{}).some(outsideOf))await readExternal();await fitPatches([p],{seen:p.seen??S.saveCount,tries:p.tries||[]});await layStory(p);if(p.names){movedTo=asideMoved;await giveNames(p.names);}}
/* 撤销记录用的是当时的编号。保存时整理过编号的话，要先换成已保存内容的编号再比较，否则换过号的句子都像是删掉重写的，
   撤销一步就会盖掉别处对它们的修改 */
async function inSavedNumbers(state){
 const live=singleMappings(Object.fromEntries(Object.entries(state.idMappings||{}).map(([t,x])=>[t,Object.fromEntries(Object.entries(x).filter(([,b])=>state.doc[STORY_TABLES[t]]?.[b]))])));if(!hasMapping(live))return null;
 // 当时还在、后来删掉的句子，它的号码可能已经给了别的句子
 const back=inverse(live);let spare=2146000000;for(const [t,m]of Object.entries(back)){const rows=state.doc[STORY_TABLES[t]];for(const id of Object.values(m))if(!(id in m)&&id in rows)m[id]=++spare;}
 const pattern=new RegExp('(?<![0-9])('+Object.values(back).flatMap(m=>Object.keys(m)).join('|')+')(?![0-9])'),loose=[],seats=[],tables={};
 for(const [t,key]of Object.entries(STORY_TABLES)){const rows=state.doc[key];if(!rows)continue;const hit=[...new Set([...Object.keys(back[t]||{}).filter(id=>id in rows),...IndexedTalks.matching(rows,text=>pattern.test(text))])];if(!hit.length)continue;tables[key]=clone(rows);if(key==='talks')await Remote.ensure(rows,hit);for(const id of hit){loose.push([t,rows[id]]);seats.push([key,id,back[t]?.[id]??Number(id)]);}}
 if(!loose.length)return null;const r=await api('/api/story/renumber',{projectId:S.project.id,mappings:back,tables:{},loose:JSON.parse(JSON.stringify(loose))}),m=idMapper(back),same=o=>Object.fromEntries(Object.entries(o||{}));
 for(const [key,id]of seats)delete tables[key][id];r.loose.forEach(([,row],i)=>{const [key,,id]=seats[i];tables[key][id]={...row,id};});
 state.doc={...state.doc,...tables};state.order=state.order.map(m.mt);state.deleted=state.deleted.map(m.mt);state.premises=Object.fromEntries(Object.entries(state.premises).map(([k,p])=>[k,m.premise(p)]));state.branchFolders=Object.fromEntries(Object.entries(state.branchFolders).map(([k,f])=>[m.key(k),m.folder(f)]));
 state.replacements=Object.fromEntries(Object.entries(same(state.replacements)).map(([id,v])=>[String(m.mt(id)),m.all(v)]));if(state.doc.audioCues)state.doc.audioCues=m.cues(clone(state.doc.audioCues));if(state.doc.talkOwners)state.doc.talkOwners=Object.fromEntries(Object.entries(state.doc.talkOwners).map(([id,v])=>[String(m.mt(id)),Array.isArray(v)?v.map(m.me):v]));
 if(state.doc.externalDialogueIds)state.doc.externalDialogueIds=state.doc.externalDialogueIds.map(m.mt);if(state.doc.externalDialogueFolders)state.doc.externalDialogueFolders=Object.fromEntries(Object.entries(state.doc.externalDialogueFolders).map(([k,f])=>[k,m.external(f)]));
 state.pinned=Object.fromEntries(['talks','options','events'].map(k=>[k,(state.pinned?.[k]||[]).map(m.row[k])]));state.localIds={...state.localIds,talks:(state.localIds?.talks||[]).map(m.mt),options:(state.localIds?.options||[]).map(m.mo),events:(state.localIds?.events||[]).map(m.me)};if(state.doc.eventGrades)state.doc.eventGrades=Object.fromEntries(Object.entries(state.doc.eventGrades).map(([k,v])=>[k==='all'?k:String(m.me(k)),v]));state.idMappings={};return m;
}
/* 撤销记录存成“那一刻比已保存的内容多了什么”，读入新内容后再还原，别处的修改不会被撤销带走 */
async function undoPatches(){
 const out=[];out.seen=S.saveCount||0;if(!S.doc||!S.saved||!S.undo.length&&!S.redo.length)return out;const saved=savedState(),known=new Map();
 for(const [name,list]of [['undo',S.undo.slice(-30)],['redo',S.redo.slice(-30)]])for(const entry of list){try{
  const state=entryState(entry),m=await inSavedNumbers(state);if(m&&entry.label==='修改事件编号'&&Object.keys(entry.idMappings?.EvtCfg||{}).length)continue;   // 换过的事件编号已经写下去，别处也已用上，不再退回
  const changed=Remote.changed(state.doc.talks,saved.doc.talks);await Remote.ensure(state.doc.talks,changed);await Remote.ensure(saved.doc.talks,changed.filter(id=>id in saved.doc.talks));const patch=storyDiff(state,saved),lanes=lanesOf(state,saved,patch,known);if(lanes)patch.lanes=lanes;patch.at={event:entry.event==='all'||!m?entry.event:m.me(entry.event),selected:entry.selected==null||!m?entry.selected:m.mt(entry.selected)};out.push({name,entry,patch});}catch(error){console.warn(error);}}
 return out;
}
const entryState=e=>({doc:{...e.doc,...(e.talkOwners?{talkOwners:objectRestore(e.talkOwners)}:{})},order:arrayRestore(e.order),deleted:e.deleted,replacements:e.replacements,premises:e.premises||{},branchFolders:e.branchFolders||{},pinned:e.pinnedIds,idMappings:e.idMappings||{},localIds:e.localIds?idsRestore(e.localIds):S.localIds});
function relayUndo(steps){
 if(!steps.length||!S.doc)return;const saved=savedState();
 for(const {name,entry,patch}of steps)try{
  const state={doc:clone(saved.doc),order:saved.order.slice(),deleted:saved.deleted.slice(),replacements:clone(saved.replacements),premises:clone(saved.premises),branchFolders:clone(saved.branchFolders),pinned:Object.fromEntries(['talks','options','events'].map(k=>[k,new Set(saved.pinned[k]||[])])),idMappings:{},localIds:clone(S.localIds)};
  layOn(state,patch);for(const id of Object.keys(patch.rows.talks?.set||{})){const t=state.doc.talks[id];for(const f of ['nextTalk','nextTalk2'])if(t&&ids(t[f]).some(n=>n>0&&!state.doc.talks[n]))t[f]=[...new Set(ids(t[f]).flatMap(n=>n>0&&!state.doc.talks[n]?ids(state.replacements?.[n]).filter(x=>state.doc.talks[x]):[n]))];}const at=patch.at,step=withState({...state,event:at.event==='all'||state.doc.events[at.event]?at.event:S.event,selected:state.doc.talks[at.selected]?at.selected:null,activeFolder:state.branchFolders[entry.activeFolder]?entry.activeFolder:null},()=>snapshot(entry.label,entry.time));step.externalFolder=entry.externalFolder;S[name].push(step);
 }catch(error){console.warn(error);}
}

/* ── 保存 ── 先取出改动交给 Desk.save 一起写，写好了再记账；期间继续改的内容仍算未保存 */
/* 退回保存前整理的编号。整理时腾出来的号码，作者紧接着写的新句子可能已经用上，先换成空号，否则两句会落到同一个编号。
   一直在写时可能退不成：欠着的整理记在 owed 里，下一次一起退，不能带着一半的编号去接别处的修改 */
let owed=null;
async function untidy(tries=80){
 const key={EvtCfg:'events',TalkCfg:'talks',OptionCfg:'options'},load=projectLoadSequence;
 for(let i=0;i<tries;i++){
  const plan=inverse(owed);
  for(const [table,m]of Object.entries(plan)){
   const rows=S.doc[key[table]],back=new Set(Object.values(m).map(Number)),saved=savedDoc()?.[key[table]]||{},taken=new Proxy(rows,{get:(r,id)=>back.has(Number(id))||typeof id==='string'&&id in saved||S.deleted.includes(Number(id))||Reflect.get(r,id)});
   for(const id of [...back])if(id in rows&&!(id in m)){const free=trackStoryClaim(STUDIO_IDS.allocate(table,taken,table==='EvtCfg'?undefined:Math.floor(id/(table==='TalkCfg'?1000:100))),key[table]);back.add(free);m[id]=free;}
  }
  if(await runRenumber(plan).catch(()=>false)){owed=null;return true;}
  if(tries===1)return false;await new Promise(r=>setTimeout(r,25));if(load!==projectLoadSequence||!S.doc){owed=null;return;}
 }
 throw Object.assign(Error('剧情仍在编辑，稍后自动重试。'),{later:true});
}
const storyQuiet=async()=>{for(let i=0;i<600&&(S.segmentLoading||S.projectOpening||S.saving||renumberPending);i++)await new Promise(r=>setTimeout(r,50));if(S.segmentLoading||S.projectOpening||S.saving)throw Error('剧情仍在读取，稍后自动重试。');};
/* 改过号以后又删掉的句子不再占着它的新号码：留着的话会有两个号码换成同一个，退回时换错 */
function currentMappings(){const out={};for(const [t,x]of Object.entries(singleMappings(Object.fromEntries(Object.entries(S.idMappings||{}).map(([t,x])=>[t,Object.fromEntries(Object.entries(x).filter(([,b])=>S.doc[STORY_TABLES[t]]?.[b]))])))))if(Object.keys(x).length)out[t]=x;return out;}
/* 写进磁盘、告诉别处的只有原来就在的内容；还没写下去的新句子换过几次号，别处不需要知道。撤销记录仍用完整的一份 */
function liveMappings(m){const before=savedDoc(),out={};for(const [t,x]of Object.entries(m||{})){const key=STORY_TABLES[t],rows=Object.entries(x).filter(([a,b])=>before[key]?.[a]&&S.doc[key]?.[b]);if(rows.length)out[t]=Object.fromEntries(rows);}return out;}
async function beginSave(){
 if(!S.doc||S.deferredProject||!S.project||!isLocalProject(S.project))return null;if(rebasing)await rebasing;await storyQuiet();if(textDirtyTimer!==null)updateDirty();if(!S.dirty)return null;
 S.idMappings=currentMappings();const before=S.idMappings,due=[...renumberDue];await tidyNumbers();S.idMappings=currentMappings();const tidied=composeMappings(inverse(before),S.idMappings);
 StudentAgeEventBindings.syncSocialEffects(S.doc);for(const e of values(S.doc.events))if(e?.studioSocial?.kind==='talk'&&e.studioSocial.interactionId)StudentAgeEventBindings.syncChat(S.doc,e);closeEnds();
 S.branchFolders=Branches.cleanup(S.doc,S.branchFolders,S.replacements);if(S.activeFolder&&!S.branchFolders[S.activeFolder])S.activeFolder=null;
 for(const id of Timeline.internals(S.branchFolders)){const t=S.doc.talks[id];if(!t)continue;if(Remote.hasText(t)||t.roles?.length||t.option?.length||t.effect?.length||t.screenEffect?.length){t.content='';t.roles=[];t.option=[];t.effect=[];t.screenEffect=[];}}
 updateDirty();const patch=await storyPatch();if(emptyPatch(patch)){S.savedOwners=S.doc.talkOwners||null;S.saved=currentSignature();updateDirty();return null;}
 const signature=currentSignature(),owners=S.doc.talkOwners||null,mappings=S.idMappings,live=liveMappings(mappings),project=S.project.id,made={};if(hasMapping(live))patch.idMappings=live;else delete patch.idMappings;
 for(const [table,key]of [['EvtCfg','events'],['TalkCfg','talks'],['OptionCfg','options']]){const list=Object.keys(patch.rows[key]?.set||{}).filter(id=>!patch.rows[key].base?.[id]);if(list.length)made[table]=list;}
 // 只改了原有对话的内容，前后关系、编号和行数都没有动：一直有人在写时可以由后端直接合并
 const seen=patch.seen,plain=!Object.values(patch.lanes||{}).some(l=>l.base)&&!patch.order&&!hasMapping(mappings)&&!Object.keys(made).length&&!Object.values(patch.rows).some(d=>d.remove.length);const replaced=replacedNow().map(({x,...found})=>found);for(const k of ['at','seen','tries','lanes','replaced'])delete patch[k];for(const d of Object.values(patch.rows))delete d.gone;Object.assign(patch,storyWindow());if(Object.keys(made).length||hasMapping(mappings)){patch.id=crypto.randomUUID();attempts.set(patch.id,{id:patch.id,mappings,made});ownSaves.add(patch.id);}
 const earlier=new Set([...S.undo,...S.redo]);S.saving=true;inflight=mappings;S.idMappings={};storySelection.keep();renderChrome();const end=()=>{S.saving=false;inflight=null;renderChrome();storySelection.render();};
 return {patch,plain,seen,replaced,
  done(data,revision){if(S.project?.id!==project||!S.doc)return end();
   for(const [id,claim]of storyClaims)if(claim.project===project&&patch.rows[claim.key]?.set[id]){STUDIO_IDS.commitClaims([id]);storyClaims.delete(id);}
   attempts.clear();owed=null;S.replaced=[];if(patch.id)S.saveCount=(S.saveCount||0)+1;advanceStory(revision??data.revision);
   // 写入期间记下的步骤已经是整理后的编号，只有之前的步骤需要换算
   const back=inverse(mappings);for(const entry of [...S.undo,...S.redo])if(earlier.has(entry))entry.idMappings=composeMappings(back,entry.idMappings||{});
   const unchanged=currentSignature()===signature;if(unchanged){if(data.branchFolders)S.branchFolders=clone(data.branchFolders);if(data.premises)S.premises=clone(data.premises);}
   // 文件读不出来的表没有写入，仍算未保存
   const old=savedState(),parts=IndexedTalks.parse(unchanged?currentSignature():signature);for(const key of data.unwritten||[])parts[0][key]=old.doc[key];S.savedOwners=owners;S.saved=signatureFromParts(parts);S.dirty=currentSignature()!==S.saved||ownersDiffer()||hasMapping(S.idMappings);end();dispatchEvent(new Event('studio-story-change'));},
  /* 没写成：改号还给下一次；需要先接上别处的修改时，把这次整理的编号也退回去 */
  async back(rebase){for(const entry of [...S.undo,...S.redo])if(!earlier.has(entry))entry.idMappings=composeMappings(mappings,entry.idMappings||{});S.idMappings=composeMappings(mappings,S.idMappings);storySelection.keep();end();updateDirty();if(!rebase)return;attempts.delete(patch.id);for(const id of due)renumberDue.add(id);owed=composeMappings(owed,tidied);if(hasMapping(owed))await untidy();}};
}
const storyWindow=()=>S.doc&&!S.deferredProject&&S.revision?{revision:S.revision,generation:Remote.info(S.doc.talks)?.base.token||''}:null;
function advanceStory(revision){if(!revision||!S.doc)return;S.revision=revision;Remote.advance(S.doc.talks,revision);}
async function save(){return window.Desk.save.run();}
window.STUDIO_STORY={
 /* 一处文字此刻的样子：剧情没有读入时是 undefined，内容已删除时是 null */
 spot(x){const rows=!S.deferredProject&&S.doc?.[STORY_TABLES[x.table]];if(!rows)return undefined;const row=rows[S.idMappings?.[x.table]?.[x.key]??x.key];if(!row)return null;try{return Desk.spot(row,x.path)??'';}catch{return undefined;}},
 /* 把一处文字换成另一版，算可以撤销的一步 */
 async swap(x,value){
  if(!S.doc||S.deferredProject)await window.STUDIO_REFRESH_CURRENT_PROJECT(true,true);const key=STORY_TABLES[x.table],id=S.idMappings?.[x.table]?.[x.key]??x.key;if(key==='talks'&&S.doc.talks[id])await Remote.ensure(S.doc.talks,[id]);
  return !!S.doc[key]?.[id]&&mutate('采用另一版',()=>{const row=S.doc[key][id],[head,...rest]=x.path;row[head]=Desk.setSpot(clone(row[head]),rest,clone(value));});
 },
 /* 物品、人物等别的表换了编号：还没保存的句子、选项和事件里提到它们的地方跟着换。剧情自己的编号由 rebase 处理 */
 async refer(mappings,pattern){
  const m=Object.fromEntries(Object.entries(mappings).filter(([t])=>!STORY_OWN.includes(STORY_TABLES[t])));if(!Object.keys(m).length||!S.doc||S.deferredProject||!S.dirty)return;const project=S.project.id,rows=(await storyPatch())?.rows||{},loose=[],seats=[];
  for(const [t,key]of Object.entries(STORY_TABLES))if(STORY_OWN.includes(key))for(const [id,row]of Object.entries(rows[key]?.set||{}))if(pattern.test(JSON.stringify(row))){loose.push([t,row]);seats.push([key,id]);}
  if(!loose.length)return;const back=(await api('/api/ids/loose',{projectId:project,mappings:m,loose})).loose;if(S.project?.id!==project||!S.doc)return;
  back.forEach((row,i)=>{const [key,id]=seats[i];if(S.doc[key][id]&&sameValue(JSON.parse(JSON.stringify(S.doc[key][id])),loose[i][1]))S.doc[key][id]=row;});updateDirty();render();
 },
 dirty:()=>!!S.doc&&(!!S.dirty||!!inflight),begin:beginSave,patch:draftPatch,apply:applyDraft,rebase:rebaseStory,window:storyWindow,advance:advanceStory,flush(){if(textDirtyTimer!==null)updateDirty();},
 get revision(){return S.doc&&!S.deferredProject?S.revision:null;},wrote(before,after){if(S.doc&&S.revision===before)advanceStory(after);},
 changes(table){const key=STORY_TABLES[table];if(!key||!S.doc||!S.dirty||key==='talks')return null;return rowDelta(S.doc[key],savedDoc()[key]);},
 /* 人物、背景这类两边都会改的表：交给打开它的那一页，剧情里以此为准不再另存一份 */
 hand(table){const key=STORY_TABLES[table];if(!key||STORY_OWN.includes(key)||!S.doc||!S.dirty)return null;const before=savedDoc()[key],d=rowDelta(S.doc[key],before);if(!d)return null;const parts=IndexedTalks.parse(S.saved);const base={};for(const id of Object.keys(d.set))if(before?.[id])base[id]=before[id];const out=JSON.parse(JSON.stringify({...d,base}));parts[0][key]=IndexedTalks.clone(S.doc[key]);S.saved=signatureFromParts(parts);updateDirty();return out;},
 /* 其他页面里的人物、背景等，剧情和它的撤销记录都跟着换成最新的；剧情自己改过的字段保留 */
 adopt(changes){
  if(!S.doc||!S.saved)return;let parts=null;
  for(const [table,{rows,orig}]of Object.entries(changes)){
   const key=STORY_TABLES[table];if(!key||STORY_OWN.includes(key))continue;const old=(parts?.[0]||savedDoc())[key]||{},set={},remove=[];
   for(const [id,row]of Object.entries(rows))if(!sameValue(old[id],row))set[id]=row;for(const id of Object.keys(old))if(!(id in rows)){if(orig?.[id]){if(!sameValue(old[id],orig[id]))set[id]=orig[id];}else remove.push(id);}
   if(!Object.keys(set).length&&!remove.length)continue;parts??=IndexedTalks.parse(S.saved);const was=clone(Object.fromEntries([...Object.keys(set),...remove].filter(id=>old[id]).map(id=>[id,old[id]])));
   for(const target of [S.doc,...S.undo.map(e=>e.doc),...S.redo.map(e=>e.doc)]){
    const now=target[key]??={};for(const id of remove)if(sameValue(now[id],was[id]))delete now[id];
    for(const [id,row]of Object.entries(set)){if(!now[id]&&was[id])continue;now[id]=clone(now[id]&&was[id]&&!sameValue(now[id],was[id])?Desk.mergeRow(was[id],now[id],row):row);}
   }
   const kept=parts[0][key]??={};for(const id of remove)delete kept[id];for(const [id,row]of Object.entries(set))kept[id]=clone(row);S.localIds[key]=[...new Set([...(S.localIds[key]||[]).map(Number).filter(id=>String(id)in rows),...Object.keys(rows).map(Number)])];
  }
  if(parts){S.saved=signatureFromParts(parts);updateDirty();if(!$('.workspace').hidden)render();}},
 list(){if(!S.doc||!S.dirty)return [];const before=savedDoc(),out=[],names={EvtCfg:'事件',TalkCfg:'对话',OptionCfg:'选项'},name=(row,id)=>String(row?.title||row?.name||talkText(row)||'').replace(/<[^>]*>/g,'').slice(0,40)||'编号 '+id;
  for(const [table,key]of Object.entries(STORY_TABLES)){const label=names[table]||Desk.tableLabel(table),talks=key==='talks'&&Remote.info(S.doc.talks);if(talks){for(const id of Remote.changed(S.doc.talks,before.talks))out.push({story:true,t:table,k:id,label,verb:!(id in S.doc.talks)?'删除':id in before.talks?'修改':'新增',name:name(S.doc.talks[id]||before.talks[id],id)});continue;}const d=rowDelta(S.doc[key],before[key]);if(!d)continue;for(const id of Object.keys(d.set))out.push({story:true,t:table,k:id,verb:before[key]?.[id]?'修改':'新增',label,name:name(d.set[id],id)});for(const id of d.remove)out.push({story:true,t:table,k:id,verb:'删除',label,name:name(before[key]?.[id],id)});}
  return out.length?out:[{story:true,t:'EvtCfg',k:S.event,verb:'修改',label:'剧情',name:'剧情顺序与分支'}];}
};
function phoneEvent(){const e=S.doc?.events[S.event];return e&&[70,71].includes(Number(e.type))?e:null;}
function phoneHome(id){
 const name=S.doc?.persons[id]?.name||'';
 return Number(values(S.doc?.backgrounds).find(r=>name&&String(r.name||'').includes(name)&&/家|卧室/.test(r.name))?.id)||100;
}
/* 选中的一句正是来电（屏幕效果 4007）时，换背景、换人才是改通话；挂断之后的各句按普通句子处理 */
function callHere(){const e=phoneEvent();return e&&Number(talk()?.screenEffect?.[0])===4007?e:null;}
function configurePhone(e,caller=Number(e.npc)||0,bg=e.studioPhoneBackground||phoneHome(caller),line=ids(e.talkId)[0]){
 if(Number(line)===ids(e.talkId)[0]){e.npc=caller;e.studioPhoneBackground=bg;}
 const entry=S.doc.talks[line];if(!entry)return;
 // Configure only the entry. Never erase subsequent speakers, actions, backgrounds or hang-ups.
 if(!entry.bg)entry.bg=S.doc.backgrounds[201011]?201011:100;
 entry.roles||=[];
 if(!entry.roles.some(r=>Number(r[0])===0&&[1001,1002,1003].includes(Number(r[1]))))entry.roles.unshift([0,1002,1,2,0]);
 entry.screenEffect=[4007,bg,...(caller>0?[caller]:[])];
 if(!ids(entry.roleIds).length)entry.roleIds=[0];
 // 首句的说话人或高亮中有主角时，游戏才会把主角放进通话画面；由对方先开口的来电也按原版写成高亮
 if(!ids(entry.highlights).includes(0))entry.highlights=[0,...ids(entry.highlights)];
}
/* 未指定学段时按最早可能出现的回合推算：时间条件与前置剧情取较晚的一个，恋爱与高中的事件不早于初一。第 27 回合起为初中。
   陈心慈与谢辰晖初一才认识，两人的事件同样不早于初一，自身时间只在小学的除外。推算规则与 craft.begins 一致。
   原版各事件的最早回合由后端算好，随模组一起读入（nativeRounds） */
function firstRound(id,memo=new Map()){
 if(memo.has(id))return memo.get(id);const e=S.doc?.events?.[id];if(!e)return S.nativeRounds?.[id]||1;memo.set(id,1);const rows=(e.condition||[]).filter(Array.isArray),w=window.Desk?.when?.(rows),own=w?.timed?w.rounds:[];let at=own[0]||1;
 if([11,21,22,42,500,520,521,522,523].includes(Number(e.type))||[103,204].includes(Number(e.npc))&&!(own.at(-1)<27))at=Math.max(at,27);
 for(const r of rows)if(Number(r[0])===3){const from=storiesBefore(r,memo);if(from.length)at=Math.max(at,Math.min(...from.map(x=>firstRound(x,memo))));}
 memo.set(id,at);return at;
}
/* 一条条件要求先发生的事件，本模组与原版的都算。条件可以写事件、选项或对话，后两种的编号以事件编号开头；
   本模组中编号不合这一规律的，按对话归属和引出选项的对话查找，一次推算只整理一遍 */
function storiesBefore(r,memo){
 const kind=Number(r[1]),events=S.doc.events,line=t=>ids(S.doc.talkOwners?.[t]).find(x=>events[x])||Math.floor(t/1000);if(![1,2,3,30].includes(kind))return [];
 const asker=o=>(memo.askers??=(()=>{const rows=S.doc.talks||{},remote=Remote.info(rows),out=new Map(),add=(t,list)=>{for(const x of ids(list))if(!out.has(x))out.set(x,Number(t));};if(remote)for(const t of remote.keys())add(t,remote.read(t,'option'));else for(const t of values(rows))add(t.id,t.option);return out;})()).get(o);
 const option=o=>{const by=Math.floor(o/100),t=S.doc.options?.[o]&&!events[by]?asker(o):0;return t?line(t):by;};
 return ids(r.slice(2)).map(kind===1?x=>x:kind===2?option:line).filter(x=>events[x]||S.nativeRounds?.[x]);
}
const eventStage=id=>firstRound(Number(id))>=27?1:0;
function currentEventGrade(){if(externalSession)return externalSession.grade??S.doc?.externalDialogueFolders?.[externalSession.folder]?.grade??0;return eventGradeOverrides.get(S.project?.id+':'+S.event)??S.doc?.eventGrades?.[S.event]??eventStage(S.event);}
function setEventGrade(value){
 value=Number(value);if(![0,1].includes(value)||!S.doc)return;
 stopLinePlayback(false);scenePlayer?.pause();
 if(externalSession){externalSession.grade=value;S.grade=value;invalidateStageMemo();render();return;}
 if(S.project?.readOnly){eventGradeOverrides.set(S.project.id+':'+S.event,value);S.grade=value;invalidateStageMemo();render();}
 else mutate('设置整个事件的学段',()=>{S.doc.eventGrades||={};S.doc.eventGrades[S.event]=value;S.grade=value;});
 scenePlayer?.select(S.selected);prepareSceneExpressions(currentStage());
}
/* 每个事件上次写到哪一句：改完事件设置再回来，仍停在那一句 */
const lastLines=new Map();let enteredAt=null;
function enterEvent(id) {
  const from=externalSession?null:S.event;if(from!==null&&from!=='all'&&S.selected)lastLines.set(Number(from),S.selected);
  window.STUDIO_LEAVE_DIALOGUE();
  if(!S.doc?.events[id])throw Error('该事件已不存在。');
  scenePlayer?.dispose();scenePlayer=null;stageAudio?.stop();S.event=Number(id);S.selected=null;S.activeFolder=null;S.search='';S.listStart=0;S.listAnchor=null;S.coalesce=null;$('#talk-search').value='';
  const list=visibleIds(),last=lastLines.get(Number(id));enteredAt=list[0]||null;S.selected=list.includes(last)?last:enteredAt;S.activeFolder=S.selected?Branches.ownedBy(S.branchFolders,S.selected):null;if(S.activeFolder)S.folderOpen[S.activeFolder]=true;
  sceneMode='edit';syncFaceFromTalk();if(stageHidden()){stageStale=true;S.grade=currentEventGrade();renderEvents();}else render();$('#editor-scroll').scrollTo({top:0});return true;   // 从页面进来时，那一页马上要收走，不必再画一遍
}
function deleteEvents(eventIds,{before=null}={}) {
 if(!editable())return false;const selected=eventIds.map(Number).filter(id=>S.doc.events[id]);if(!selected.length)return false;
 StudentAgeEventOwnership.sync(S.doc,S.branchFolders);
 const local=Object.keys(S.doc.talks).map(Number).filter(id=>!(S.catalogTalkIds||new Set()).has(id));
 const {talks:owned,options:ownOptions}=StudentAgeEventOwnership.plan(S.doc,S.branchFolders,selected,local);
 const references=[];for(const o of values(S.doc.options))if(!ownOptions.has(Number(o.id))&&selected.includes(Number(o.nextEvtId)))references.push(o.content?'“'+o.content+'”':'选项');
 for(const f of values(S.branchFolders))if(!owned.has(Number(f.parentTalkId))&&f.continuation?.kind==='event'&&selected.includes(Number(f.continuation.eventId)))references.push('对话夹');
  // Deleting is never refused: dangling jumps are reported so they can be adjusted afterwards.
 if(references.length&&!before)toast('已删除的事件仍被引用：'+[...new Set(references)].join('、')+'。这些跳转已指向不存在的事件，请手动调整。','note');
 mutate('删除事件及专属对话',()=>{before?.();
  removePremises(Object.keys(S.premises).filter(k=>selected.includes(Number(S.premises[k].eventId))));for(const id of selected){StudentAgeEventBindings.clearSocialBindings(S.doc,S.doc.events[id]);delete S.doc.events[id];delete S.doc.eventGrades?.[id];}
  for(const row of values(S.doc.actionEvents))if(ids(row.evts).some(value=>selected.includes(value)))row.evts=ids(row.evts).filter(value=>!selected.includes(value));for(const row of values(S.doc.actions))if(selected.includes(Number(row.evtId)))row.evtId=0;for(const row of values(S.doc.interactions))if(owned.has(Number(row.talkId)))row.talkId=0;
  const replacements={},owners={...S.doc.talkOwners};for(const tid of owned){delete S.doc.talks[tid];delete owners[tid];S.deleted.push(tid);replacements[tid]=[];delete S.doc.audioCues.sfx[tid];if(S.doc.audioCues.nativeAudio)delete S.doc.audioCues.nativeAudio[tid];}if(owned.size)S.doc.talkOwners=owners;
  // Repair links in one pass that leaves untouched rows alone. A pass per deleted line rewrote every dialogue each
  // time, which froze large mods and left the whole table marked as edited for every later edit.
  Object.assign(S.replacements,replacements);Timeline.replaceMany(S.doc,S.branchFolders,replacements);
  // plan() keeps any option that a remaining dialogue or event still lists, so no remaining row needs rewriting.
  for(const oid of ownOptions)delete S.doc.options[oid];
  S.order=S.order.filter(t=>!owned.has(t));S.branchFolders=Branches.cleanup(S.doc,S.branchFolders,S.replacements);S.doc.audioCues.bgm=S.doc.audioCues.bgm.map(g=>({...g,talkIds:ids(g.talkIds).filter(t=>!owned.has(t))})).filter(g=>g.talkIds.length);
  if(selected.includes(Number(S.event))){S.event=values(S.doc.events)[0]?.id||'all';S.selected=null;S.activeFolder=null;}
 });window.STUDIO_EVENTS?.refresh();return true;
}


function syncTalkActionCodes(){const box=$('#talk-action-codes');if(box&&Number(box.dataset.talkId)===Number(S.selected)&&document.activeElement!==box&&S.codesDraft?.id!==S.selected)box.value=(talk()?.roles||[]).map(row=>Array.isArray(row)?row.join(','):String(row)).join(';');}
function renderChrome() {syncTalkActionCodes();}
let renderSequence=0,stageStale=false;
/* 其他页面开着时舞台看不见：只记下要重画，等它露出来再画，字体和立绘也到那时才读 */
const stageHidden=()=>!window.STUDIO_STAGING&&!!window.STUDIO_WORKSHOP_NAV?.isOpen?.();
/* 从页面进剧本：先在看不见的地方一帧画一块，画好了再整体换过去，换的那一帧不用再算。
   期间去了别处就作罢，下次进来时重画 */
const nextFrame=()=>new Promise(done=>document.hidden?setTimeout(done,0):requestAnimationFrame(()=>setTimeout(done,0)));
window.STUDIO_SHOW_STAGE=async()=>{
 const nav=window.STUDIO_WORKSHOP_NAV,page=window.DeskHost?.feature,rows=S.doc?.talks,event=S.event;if(!nav.isOpen()){render();window.STUDIO_NAV.changed();return true;}
 if(rows&&S.selected!=null&&!Remote.ready(rows,S.selected)){await Remote.ensure(rows,[S.selected],{pin:true});syncFaceFromTalk();}
 window.Desk.save.link();await nextFrame();
 const same=()=>nav.isOpen()&&window.DeskHost?.feature===page&&S.doc?.talks===rows&&S.event===event;if(!same())return false;
 window.STUDIO_STAGING=true;document.body.dataset.staging='1';let ready=false;
 try{
  S.segmentLoading=false;$('#large-scene').inert=false;$('#editor-content').inert=false;Remote.pin(rows,S.selected);S.grade=currentEventGrade();
  for(const part of [()=>{renderChrome();externalSession?.renderFolders?.();},renderList,renderEditor,renderPreview]){part();await nextFrame();if(!same())return false;}
  stageStale=false;ready=true;if(rows)warmLines(rows);
 }finally{window.STUDIO_STAGING=false;if(!ready){stageStale=true;delete document.body.dataset.staging;}}
 // 露出：剧本在原来那页的上面淡入，淡完再收走那页。只改透明度，不停住画面拍快照；改可见性会让整个舞台重算一遍样式
 const room=$('.workspace'),gentle=!window.Desk.calm()&&!document.hidden&&document.body.dataset.passing!=='out';room.style.transition='none';
 if(gentle){room.style.zIndex='1';const fade=room.animate([{opacity:0},{opacity:1}],{duration:190,easing:'ease-out'});fade.finished.catch(()=>{}).then(()=>{room.style.zIndex='';});}
 nav.hide({gentle});delete document.body.dataset.staging;window.STUDIO_NAV.changed();requestAnimationFrame(()=>requestAnimationFrame(()=>{room.style.transition='';}));return true;
};
window.addEventListener('studio-stage-shown',()=>queueMicrotask(()=>{if(stageStale)render();}));
/* 预览的贴图和两套大字体等到第一次进剧本才读，会卡住换页。模组打开后趁空闲先读好，几步之间都让出时间 */
{let begun=false;const spare=ms=>new Promise(done=>setTimeout(()=>window.requestIdleCallback?requestIdleCallback(()=>done(),{timeout:4000}):done(),ms));
window.addEventListener('studio-project-ready',async()=>{if(begun)return;begun=true;await spare(1200);await window.StudentAgePreviewUI?.load();for(const step of window.StudentAgeScene?.warm?.()||[]){await spare(40);step();}});}
window.addEventListener('studio-story-change',()=>{if(stageHidden())stageStale=true;});
/* 进入事件后，趁空闲把其余对话的正文也读进来，换到下一句时不必再等 */
let warmRows=null,warmEvent=null;
function warmLines(rows){if(rows===warmRows&&S.event===warmEvent||!Remote.info(rows))return;warmRows=rows;warmEvent=S.event;(window.requestIdleCallback||(f=>setTimeout(f,60)))(()=>{if(S.doc?.talks===rows)Remote.ensure(rows,visibleIds().slice(0,600)).catch(()=>{});});}
function render() {
 const sequence=++renderSequence,rows=S.doc?.talks,selected=S.selected;
 if(stageHidden()){stageStale=true;S.grade=currentEventGrade();renderEvents();if(externalSession)externalSession.renderFolders?.();else window.STUDIO_EVENTS?.refresh();return;}
 stageStale=false;
 if(rows&&!Remote.ready(rows,selected)){
  S.segmentLoading=true;$('#large-scene').inert=true;$('#editor-content').inert=true;
  Remote.ensure(rows,[selected],{pin:true}).then(()=>{if(sequence!==renderSequence||S.doc?.talks!==rows)return;S.segmentLoading=false;$('#large-scene').inert=false;$('#editor-content').inert=false;syncFaceFromTalk();render();}).catch(error=>{if(sequence===renderSequence){S.segmentLoading=false;fail(error);}});renderChrome();renderList();return;
 }
 S.segmentLoading=false;$('#large-scene').inert=false;$('#editor-content').inert=false;Remote.pin(rows,selected);if(rows)warmLines(rows);
 S.grade=currentEventGrade();renderChrome();renderEvents();renderList();renderEditor();renderPreview();if(externalSession)externalSession.renderFolders?.();else window.STUDIO_EVENTS?.refresh();
}
/* 写完一句要重画剧本、舞台、设置和后续事件：剧本当场画，其余每帧画一块。期间有了别的重画，就以那一次为准 */
function renderInTurns(){
 const rows=S.doc?.talks,selected=S.selected;if(stageHidden()||rows&&!Remote.ready(rows,selected)||stillStage())return render();
 const turn=++renderSequence;stageStale=false;S.segmentLoading=false;$('#large-scene').inert=false;$('#editor-content').inert=false;Remote.pin(rows,selected);S.grade=currentEventGrade();renderChrome();renderList();
 (async()=>{for(const part of [renderPreview,renderEditor,renderEvents,()=>externalSession?externalSession.renderFolders?.():window.STUDIO_EVENTS?.refresh()]){await nextFrame();if(turn!==renderSequence||S.doc?.talks!==rows||S.selected!==selected)return;part();}})().catch(fail);
}
function renderEvents() {if(!externalSession)window.dispatchEvent(new Event('studio-event-shown'));else{const next=$('#story-next');if(next)next.hidden=true;window.Desk.plot?.draw();}}   // 事件外对话没有后续事件，也没有细纲
let dialogueListState=null;
// Match the card tree: only expanded folders contribute selectable children.
function expandedDialogueOrder(root,list){
 const result=[],seen=new Set(),stack=[root],rows=Remote.routingTable(S.doc.talks);
 while(stack.length){const id=stack.pop();if(seen.has(id)||!list.allowed.has(id)||!(id in S.doc.talks))continue;seen.add(id);result.push(id);
  if(!list.parents.has(id))continue;const row=rows[id],children=[];
  const folders=ids(row.option).map(option=>[Branches.key(id,option),S.branchFolders[Branches.key(id,option)]]).concat(Timeline.entries(S.branchFolders,id));
  for(const [key,folder]of folders)if(folder&&(S.folderOpen[key]??!(folder.collapsed??true)))children.push(...ids(folder.talkIds));
  for(let index=children.length-1;index>=0;index--)stack.push(children[index]);
 }
 return result;
}
function stepDialogue(direction){
 if(direction!==-1&&direction!==1)return false;
 if(!S.doc||!S.project||S.preview||S.projectOpening||S.saving||S.segmentLoading||storyPreview||sceneMode!=='edit'||externalSession||window.STUDIO_BOOTSTRAPPING||window.STUDIO_IDS?.busy||window.STUDIO_WORKSHOP_NAV?.isOpen()||document.querySelector('dialog[open]'))return false;
 const workspace=document.querySelector('.workspace'),list=dialogueListState;if(!workspace?.getClientRects().length||!list||list.doc!==S.doc||list.event!==S.event||list.search!==S.search)return false;
 let root=S.selected;const seen=new Set();while(list.owners.has(root)&&!seen.has(root)){seen.add(root);const parent=S.branchFolders[list.owners.get(root)]?.parentTalkId;if(!list.allowed.has(parent))break;root=parent;}
 const rootIndex=list.positions.get(root);if(rootIndex===undefined)return false;
 const order=expandedDialogueOrder(root,list),index=order.indexOf(S.selected);if(index<0)return false;
 let next=order[index+direction];if(next===undefined){const adjacent=list.roots[rootIndex+direction];if(adjacent===undefined)return false;next=direction===1?adjacent:expandedDialogueOrder(adjacent,list).at(-1);}
 if(next===undefined||next===S.selected)return false;
 selectTalk(next);document.querySelector('#talk-list .talk-card[data-id="'+next+'"]')?.scrollIntoView({block:'nearest'});return S.selected===next;
}
window.STUDIO_STEP_DIALOGUE=stepDialogue;
let renderVisible=null;
const storySelection=StudentAgeDialogueSelection.create({host:document.querySelector('.workspace'),selector:'#talk-list .talk-card',attribute:'data-id',toolbar:()=>document.querySelector('#talk-count')?.parentElement,scope:()=>[S.project?.id,S.event,S.search,JSON.stringify(S.idMappings||{})].join('|'),allowed:()=>renderVisible||(S.doc?visibleIds():[]),editable:()=>!!S.project&&!S.project.readOnly&&!S.projectOpening&&!S.saving,busy:()=>!!S.project&&!S.project.readOnly&&S.saving,signature:currentSignature,remove:deleteTalk,polish:list=>window.DeskStory.polish('some',list),error:fail,draggable:true});
let optionCountsCache=null;
function optionParentCountsFor(doc){const info=Remote.info(doc.talks);if(!info)return Branches.optionParentCounts(doc);if(optionCountsCache&&optionCountsCache.talks===doc.talks&&optionCountsCache.version===info.linkVersion)return optionCountsCache.counts;const counts=Branches.optionParentCounts(doc);optionCountsCache={talks:doc.talks,version:info.linkVersion,counts};return counts;}
function renderList() {
  clearTimeout(textSearchTimer);textSearchTimer=null;
  if(!S.doc){dialogueListState=null;$('#talk-list').innerHTML='<div class="small-empty">请打开或新建模组。</div>';return;}
  const visible=visibleIds(),allowed=new Set(visible),owners=new Map();for(const [key,f]of Object.entries(S.branchFolders))for(const id of ids(f.talkIds))owners.set(id,key);
  if(S.search){for(const start of visible){let id=start;const seen=new Set();while(owners.has(id)&&!seen.has(id)){seen.add(id);const f=S.branchFolders[owners.get(id)];allowed.add(f.parentTalkId);S.folderOpen[owners.get(id)]=true;id=f.parentTalkId;}}}
  $('#talk-count').textContent=visible.length+' 句';const rendered=new Set();let parentCounts=null,whole=visible;
  // 序号是每句在整段剧本中的位置，与各处的“第 N 句”一致，不受收起的分支、翻页和搜索影响
  if(S.search){const term=S.search;S.search='';try{whole=visibleIds();}finally{S.search=term;}}const places=new Map(whole.map((id,index)=>[id,index]));
  function card(id,depth=0){if(!S.doc.talks[id]||rendered.has(id)||!allowed.has(id))return '';rendered.add(id);const t=S.doc.talks[id],restoreScene=Number(t.screenEffect?.[0])===4017&&!Remote.hasText(t),name=restoreScene?'恢复场景':Number(t.screenEffect?.[0])===4015?'CG · '+assetName(S.doc.cgs[t.screenEffect[1]]||{name:'插画'},'cg'):speaker(t),index=places.get(id)??0;
    const descriptions=Branches.choices(t).map(oid=>Branches.describe(S.doc,S.branchFolders,id,oid,parentCounts??=optionParentCountsFor(S.doc)));
    descriptions.push(...Timeline.entries(S.branchFolders,id).map(([key])=>folderDescription(key)));
    if(t.check?.length&&!Timeline.entries(S.branchFolders,id).length)descriptions.push({key:id+':legacy',legacy:true,parentTalkId:id,option:{content:'本句分支'},talkIds:[],references:[...new Set([...ids(t.nextTalk),...ids(t.nextTalk2)])]});
    const folders=descriptions.map(d=>renderFolder(d,depth,card)).join('');const personId=ids(t.roleIds).find(id=>id>=0),person=S.doc.persons[personId],gender=personId===0?S.doc.protagonistGender:Number(person?.gender);
    const effect=Number(t.screenEffect?.[0])||0,cues=S.doc.audioCues?.sfx?.[id]?.length||0,marks=[];
    if(Number(t.bg)>0)marks.push(['image','切换场景：'+(S.doc.backgrounds[t.bg]?assetName(S.doc.backgrounds[t.bg],'background'):t.bg)]);else if(Number(t.bg)<0)marks.push(['image','黑屏过渡']);
    if(effect===4015)marks.push(['film','显示 CG']);else if(effect&&effect!==4017)marks.push(['bolt','屏幕效果']);if(t.roles?.length)marks.push(['people',t.roles.length+' 个动作']);if(cues||Number(t.audio))marks.push(['music','含声音']);if(t.effect?.length)marks.push(['star',t.effect.length+' 个效果']);
    return `<div class="talk-tree-node" data-key="t${id}"><button class="talk-card ${id===S.selected?'selected':''}" data-speaker-gender="${gender===1?'male':gender===2?'female':'neutral'}" data-action="select-talk" data-id="${id}" draggable="${!S.project?.readOnly}" aria-pressed="${id===S.selected}"><span class="talk-index num">${index+1}</span><span class="talk-body"><strong>${StudentAgeRecordLabels.html(id,name)}</strong><span class="talk-snippet">${h(talkText(t)||(restoreScene?'退出 CG 后继续下一句':effect===4015?'CG 画面':blankText(t)))}</span>${(n=>n?`<span class="id-notes">${n}</span>`:'')(idConflict('talks',id)+idPinNote('talks',id))}</span>${marks.length?`<span class="talk-marks">${marks.map(([icon,tip])=>`<i data-tip="${h(tip)}">${window.Desk.ico(icon)}</i>`).join('')}</span>`:''}</button>${folders}</div>`;
  }
  const internalTalks=Timeline.internals(S.branchFolders);
  const topLevel=(S.search?inOrder(allowed):visible).filter(id=>!internalTalks.has(id)&&(!owners.has(id)||!allowed.has(S.branchFolders[owners.get(id)]?.parentTalkId)));
  const positions=new Map();topLevel.forEach((id,index)=>positions.set(id,index));
  dialogueListState={doc:S.doc,event:S.event,search:S.search,roots:topLevel,positions,allowed,owners,parents:new Set(Object.values(S.branchFolders).map(folder=>Number(folder.parentTalkId)))};
  const pageSize=100;
  if(S.listAnchor!==S.selected){
    let root=S.selected;const seen=new Set();while(owners.has(root)&&!seen.has(root)){seen.add(root);root=S.branchFolders[owners.get(root)]?.parentTalkId;}
    S.listStart=Math.floor(Math.max(0,topLevel.indexOf(root))/pageSize)*pageSize;S.listAnchor=S.selected;
  }
  S.listStart=Math.min(S.listStart||0,Math.floor(Math.max(0,topLevel.length-1)/pageSize)*pageSize);
  let html=topLevel.slice(S.listStart,S.listStart+pageSize).map(id=>card(id)).join('');
  if(topLevel.length>pageSize)html+=`<div class="talk-pagination"><button data-action="talk-page" data-start="${Math.max(0,S.listStart-pageSize)}" ${S.listStart===0?'disabled':''}>上一页</button><span>${Math.floor(S.listStart/pageSize)+1} / ${Math.ceil(topLevel.length/pageSize)}</span><button data-action="talk-page" data-start="${S.listStart+pageSize}" ${S.listStart+pageSize>=topLevel.length?'disabled':''}>下一页</button></div>`;
  window.Desk.morph($('#talk-list'),html||`<div class="small-empty">${S.search?'未找到该对话。':'暂无对话。<br>在下方输入第一句对话，按回车添加。'}</div>`);
  Remote.observeLabels($('#talk-list'),S.doc.talks,'.talk-snippet',node=>node.closest('[data-id]')?.dataset.id);showSelectedTalk();
  renderVisible=visible;try{storySelection.render();}finally{renderVisible=null;}
}
function welcome() {
  if(S.project)return `<div class="empty">${window.Desk.ico('story')}<h3>当前剧情暂无对话</h3><p>在左侧输入第一句对话，按回车添加。按 Tab 切换说话人，粘贴多行文本时将自动拆分为多句。</p><button class="primary" data-action="write-first">${window.Desk.ico('plus')}输入第一句</button></div>`;
  return `<div class="empty-state"><span class="empty-symbol">✧</span><h2>${S.project?'添加对话':'打开模组'}</h2><p>${S.project?'添加对话、设置人物动作和分支。所有修改都可以撤销。':'选择本地或订阅模组，或创建一个新模组。保存后即可在游戏中继续预览。'}</p>${S.project?'<button class="primary" data-action="add-talk">＋ 添加对话</button>':'<button class="primary" data-action="create-project">＋ 新建模组</button><button data-game-location>选择本地模组目录</button>'}${S.project?`<div class="stat-row"><div class="stat-tile"><strong>${values(S.doc.events).length}</strong><span>剧情事件</span></div><div class="stat-tile"><strong>${values(S.doc.persons).filter(p=>!S.goalImageIds?.includes(String(p.id))).length}</strong><span>可用人物</span></div><div class="stat-tile"><strong>${values(S.doc.backgrounds).length+values(S.doc.cgs).length}</strong><span>场景与 CG</span></div></div>`:''}</div>`;
}
function renderEditor() {
  $('#scene-panel').hidden=!talk();
  const container=$('#editor-content'),empty=$('#story-empty'),side=$('.preview-column');side.hidden=!talk();empty.hidden=!!talk();
  if(!S.project){empty.innerHTML=welcome();return;}
  const banner=(S.project.readOnly?'<div class="read-only-banner">订阅模组可以查看、预演。<button data-action="copy-project">创建副本后编辑</button></div>':'')+(!availableProject(S.project.id)?'<div class="read-only-banner">当前项目已不在模组列表中。已有草稿保留在窗口内。</div>':'');
  if(!talk()){empty.innerHTML=banner+welcome();renderWriter();return;}
  const note=$('#side-banner');note.innerHTML=banner;note.hidden=!banner;window.DeskStory.render();renderWriter();
}
// ---- 剧本栏底部：写一句、回车、再写一句。Tab 在旁白、主角、在场人物和最近说过话的人之间换。 ----
let writeRole;
function writeCast(){const seen=[null,0],add=id=>{id=Number(id);if(id>0&&S.doc?.persons[id]&&!seen.includes(id))seen.push(id);};for(const r of presentRoles())add(r.id);const at=S.order.indexOf(S.selected);for(let i=at;i>=0&&i>at-12;i--)for(const id of ids(S.doc?.talks[S.order[i]]?.roleIds))add(id);return seen.slice(0,9);}
/* 写到一半的一句留在它自己的事件里：换到别的事件时收起，回来时放回，重开编辑器后仍在 */
let writeAt=null,writeHeld=false;const writeKept=new Map();
function keepWriting(){
 const box=$('#write-text'),save=window.Desk?.save,at=S.project?.id+'|'+(externalSession?externalSession.folder:S.event);
 if(!writeHeld&&save?.hold){writeHeld=true;save.hold('line',{get(){const here=$('#write-text'),mine=S.project?.id+'|',list=Object.fromEntries([...writeKept].filter(([k])=>k.startsWith(mine)));if(here?.value.trim()&&writeAt?.startsWith(mine))list[writeAt]={role:writeRole,text:here.value};return Object.keys(list).length?{list}:null;}});}
 if(at===writeAt)return;const old=save?.take?.('line');for(const [k,v]of Object.entries(old?.list||(old?.at?{[old.at]:old}:{})))if(!writeKept.has(k))writeKept.set(k,{role:v.role,text:v.text});
 if(box&&writeAt)box.value.trim()?writeKept.set(writeAt,{role:writeRole,text:box.value}):writeKept.delete(writeAt);
 writeAt=at;const next=writeKept.get(at);writeKept.delete(at);if(!box)return;box.value=next?.text||'';if(box.style)box.style.height='';if(next)writeRole=next.role;
}
function renderWriter(){
 const form=$('#story-write');if(!form)return;keepWriting();const usable=!!S.doc&&(!!externalSession||S.event!=='all')&&isLocalProject(S.project);form.hidden=!usable;if(!usable)return;
 if(writeRole===undefined||writeRole!==null&&!S.doc.persons[writeRole])writeRole=ids(talk()?.roleIds).find(id=>id>=0)??null;
 $('#write-who').textContent=writeRole===null?'旁白':personName(writeRole);
}
/* 选中的一句还是空白时，写下的文字就是这一句。大纲里的选项先挂在事件开头的一句空白对话上，开场写在它前面，选项留在最后 */
function writeInto(line){
 const t=talk();if(!t||Remote.hasText(t)||t.effect?.length||t.check?.length||t.miniGame?.length||t.screenEffect?.length&&!phoneEvent())return false;const e=S.doc.events[S.event],id=Number(t.id);
 if(!Branches.choices(t).length||!e||!ids(e.talkId).includes(id))return mutate('编辑对话文字',()=>applyTyped(talk(),{line}));
 return mutate('添加对话',()=>{const holder=talk(),item=applyTyped(normalizeTalk({id:newTalkId(),content:'',audio:0,bg:0}),{line});for(const k of ['bg','audio','roles','highlights','screenEffect']){item[k]=holder[k]??item[k];holder[k]=Array.isArray(item[k])?[]:0;}
  item.nextTalk=[id];S.doc.talks[item.id]=item;e.talkId=ids(e.talkId).map(v=>v===id?item.id:v);const at=S.order.indexOf(id);S.order.splice(at<0?S.order.length:at,0,item.id);S.selected=item.id;S.search='';$('#talk-search').value='';});
}
function nextWriteRole(step=1){const cast=writeCast(),at=cast.indexOf(writeRole);writeRole=cast[(at+step+cast.length)%cast.length];renderWriter();}
async function writeLine(){
 // 刚换到的一句还在读：等读完再添加，写好的内容留在框里
 for(const rows=S.doc?.talks;S.segmentLoading&&rows&&S.selected;){await Remote.ensure(rows,[S.selected]);await new Promise(done=>setTimeout(done,16));if(S.doc?.talks!==rows)return;}
 const box=$('#write-text'),text=box.value.trim();if(!text||!editable())return;
 // 一次粘进多行：每行一句，“名字：台词”会认出说话人。
 const lines=text.split(/\r?\n/).map(v=>v.trim()).filter(Boolean),people=Object.values(S.doc.persons),said=line=>{const m=line.match(/^([^：:]{1,12})[：:]\s*(.+)$/),name=m?.[1].trim();if(!m)return {text:line,role:writeRole};if(['旁白','独白'].includes(name))return {text:m[2],role:null};if(name==='主角')return {text:m[2],role:0};const person=people.find(p=>p.name===name);return person?{text:m[2],role:Number(person.id)}:{text:line,role:writeRole};};
 box.value='';box.style.height='';delete box.dataset.typed;const before=writeRole;   // 框已空，之后的撤销归剧本
 // 没能添加的几行放回输入框
 mutate.held=true;mutate.due=false;try{for(const [i,line]of lines.entries()){if(writeInto(said(line)))continue;const at=S.selected;addTalk(false,{line:said(line)});if(S.selected===at){box.value=lines.slice(i).join('\n');box.dispatchEvent(new Event('input'));break;}}}finally{mutate.held=false;if(mutate.due)renderInTurns();}
 writeRole=before;renderWriter();box.focus();
}
$('#story-write').addEventListener('submit',e=>{e.preventDefault();writeLine().catch(fail);});
$('#write-text').addEventListener('keydown',e=>{if(e.isComposing)return;if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();e.stopPropagation();const tick=e.metaKey||e.ctrlKey;writeLine().then(()=>tick&&window.Desk.plot?.tick()).catch(fail);}else if(e.key==='Tab'){e.preventDefault();nextWriteRole(e.shiftKey?-1:1);}});
$('#write-text').addEventListener('input',e=>{window.Desk?.save?.nudge();e.target.style.height='auto';e.target.style.height=Math.min(120,e.target.scrollHeight)+'px';});
$('#write-who').addEventListener('click',e=>window.Desk.menu(e.currentTarget,writeCast().map(id=>({label:id===null?'旁白':personName(id),on:id===writeRole,run:()=>{writeRole=id;renderWriter();$('#write-text').focus();}})).concat(['-',{label:'其他人物…',icon:'people',run:async()=>{const picked=await STUDIO_ASSET_PICKER.pickRecords('portrait',{title:'选择说话人',projectId:S.project.id,rows:values(S.doc.persons).filter(r=>!S.goalImageIds?.includes(String(r.id)))});const row=Array.isArray(picked)?picked[0]:picked;if(row){writeRole=Number(row.id);renderWriter();}$('#write-text').focus();}}]),{side:'top'}));
function renderFolder(d,depth,card){
 const f=d.folder,conditional=f?.kind==='condition'||d.legacy,open=d.legacy||(S.folderOpen[d.key]??!(f?.collapsed??true)),row=S.doc.talks[d.parentTalkId],ro=!!S.project?.readOnly,icon=window.Desk.ico;
 const goal=(label,target,attrs,end='剧情结束')=>`<button class="fold-go" ${attrs} ${ro?'disabled':''}><small>${label}</small>${icon(target?'next':'stop')}<span>${h(target?(typeof target==='object'?target.text:talkLabel(target)):end)}</span></button>`;
 if(d.legacy)return `<section class="branch-folder conditional-folder" data-folder="${d.key}" data-key="f${d.key}"><div class="fold-check">${goal('满足时',ids(row.nextTalk)[0],`data-fold-next="nextTalk" data-id="${row.id}"`)}${goal('不满足时',ids(row.nextTalk2)[0]||ids(row.nextTalk)[0],`data-fold-next="nextTalk2" data-id="${row.id}"`)}</div></section>`;
 const c=f?.continuation||{},event=c.kind==='event'&&S.doc.events[c.eventId],to=c.kind==='talk'?Number(c.talkId):event?{text:'事件：'+(event.title||event.id)}:c.kind==='following'?{text:'继续后续对话'}:0;
 return `<section class="branch-folder ${conditional?'conditional-folder':''} ${S.activeFolder===d.key?'active-folder':''}" data-folder="${d.key}" data-key="f${d.key}"><button class="branch-folder-title" data-action="toggle-folder" data-folder-key="${d.key}" aria-expanded="${open}"><i class="${open?'open':''}">${icon('right')}</i><strong>${StudentAgeRecordLabels.html(conditional?null:d.option?.id,d.option?.content||'未填写文字的选项')}</strong><small>${d.talkIds.length?d.talkIds.length+' 句':''}</small>${conditional?'':(n=>n?`<span class="id-notes">${n}</span>`:'')(idConflict('options',d.option?.id)+idPinNote('options',d.option?.id))}</button>${open?`<div class="branch-folder-body">${d.talkIds.map(child=>card(child,depth+1)).join('')}${!d.managed&&d.references?.length?d.references.map(target=>goal('后续',target,`data-action="select-talk" data-id="${target}"`)).join(''):''}<div class="fold-end">${ro||!d.option?'':`<button class="quiet" data-action="folder-add" data-folder-key="${d.key}">${icon('plus')}添加对话</button>`}${d.managed&&d.talkIds.length?goal('之后',to,`data-fold-to="${d.key}"`):''}</div>${conditional?goal('不满足时',f.failureNext?.[0]||{text:Array.isArray(f.failureNext)?'剧情结束':'转至下一分支'},`data-fold-fail="${d.key}"`):d.option?.check?.length&&ids(d.option.talkId2)[0]?goal('失败后',ids(d.option.talkId2)[0],`data-action="select-talk" data-id="${ids(d.option.talkId2)[0]}"`):''}</div>`:''}</section>`;
}
document.addEventListener('click',async e=>{
 const to=e.target.closest('[data-fold-to]'),fail2=e.target.closest('[data-fold-fail]'),next=e.target.closest('[data-fold-next]');if(!to&&!fail2&&!next)return;
 try{
  if(next){const id=Number(next.dataset.id),field=next.dataset.foldNext,row=S.doc.talks[id],v=await window.DeskStory.pickLine({title:field==='nextTalk'?'满足时继续播放':'不满足时继续播放',value:ids(row[field])[0],exclude:id,end:field==='nextTalk'?'剧情在此结束':'与满足时相同'});if(v!==null)mutate('设置去向',()=>{row[field]=v?[v]:[];});return;}
  const key=(to||fail2).dataset[to?'foldTo':'foldFail'],f=S.branchFolders[key],v=await window.DeskStory.pickLine({title:to?'本分支结束后':'不满足时继续播放',value:to?f?.continuation?.talkId:f?.failureNext?.[0],exclude:f?.parentTalkId,end:to?(f?.kind==='condition'?'继续后续对话':'剧情在此结束'):'转至下一分支',event:!!to});if(v===null)return;
  if(to)setFolderContinuation(key,v?.event?'event:'+v.event:v?'talk:'+v:f?.kind==='condition'?'following':'end');else setFolderFailure(key,v?String(v):'auto');
 }catch(error){fail(error);}
});
const videoEditing=()=>!!window.STUDIO_WORKSHOP_NAV?.pluginEditing?.();
function setTalkVideo(action,id){if(!editable()||!talk()||!videoEditing())return;mutate(action==='remove'?'移除本句视频效果':action==='stop'?'停止视频':'设置视频',()=>StudentAgeScreenEffects.applyVideoCommand(talk(),action,id));}
async function openVideoLibrary(){
 if(!videoEditing())return null;if(!window.StudentAgeVideoLibrary)throw Error('视频素材库尚未加载，请重新打开编辑器。');
 return StudentAgeVideoLibrary.open({projectId:S.project.id,api,token,selectedId:Number(StudentAgeScreenEffects.videoCommand(talk())?.[2])||null,getContext:()=>window.STUDIO_PICKER_CONTEXT(),onCommitted:result=>window.STUDIO_USE_PICKED_ASSET(result,{intent:'library'})});
}
function applyExpression() {
  const t=talk();if(!t||S.previewRole===null||!currentStage().roles[S.previewRole]?.visible)return;mutate('设置人物表情',()=>setRoleCommand(t,Number(S.previewRole),3000,[S.face]));
}

let largeScene=null,scenePlayer=null,sceneMode='edit',sceneSyncing=false,stageAudio=null;
let linePlayback=null,storyPreview=null,storyPreviewOpenSequence=0;
function playMark(on){const b=$('.stage-play [data-scene="play"]');if(!b)return;b.setAttribute('aria-pressed',on);b.lastElementChild.textContent=on?'停止':'播放';}
function stopLinePlayback(redraw=true){
 window.StudentAgeAudioFocus?.set('story-line',false);
 if(!linePlayback)return;clearTimeout(linePlayback.timer);linePlayback.cover?.cancel();linePlayback=null;
 largeScene?.container.getAnimations?.({subtree:true}).forEach(a=>a.cancel());stageAudio?.stop();sceneMode='edit';
 playMark(false);if(redraw)renderPreview();
}
function playCurrentLine(){
 if(!talk())return;stopLinePlayback(false);ensureScene();scenePlayer.pause();stageAudio.stop();
 const before=currentStage(true),after=currentStage();prepareSceneExpressions(before);prepareSceneExpressions(after);
 sceneMode='clip';const playback=linePlayback={};window.StudentAgeAudioFocus?.set('story-line',true);
 playMark(true);const kind=after.transition?.kind||(Number(after.screen?.command?.[0])===4006?'later':null);
 const run=()=>{
  if(linePlayback!==playback)return;playback.cover=null;largeScene.draw(S.doc,after,{edit:false,animate:true,fromState:before});stageAudio.place(after.background);stageAudio.enter(after.talkId,after.trace);
  const finish=()=>{if(linePlayback!==playback)return;if(stageAudio.busy){playback.timer=setTimeout(finish,200);return;}stopLinePlayback();};playback.timer=setTimeout(finish,Math.max(1500,StudentAgeScreenEffects.duration(after),castTime(after)*1000+150));
 };
 if(!kind)return run();largeScene.draw(S.doc,before,{edit:false});playback.cover=coverScene(kind,after,run);
}
/* 人物动作一共多久（秒） */
const castTime=scene=>StudentAgeScene.castLength(scene);
/* 换场：一开始对话框就收起；遮严时换成只有场景的画面，揭开后人物和对话才出来 */
function coverScene(kind,scene,done,rate=1){
 const root=largeScene.container,later=kind==='later',path=later?null:StudentAgeScene.backgroundPath(S.doc,{background:scene.background,roles:scene.roles,grade:scene.grade});if(!later)root.classList.add('scene-bare');
 const bare=()=>{stageAudio?.place(scene.background);largeScene.draw(S.doc,{...scene,roles:clone(scene.motionStarts||{}),motions:[],cg:null,nativeComic:null,paperId:0,cleared:scene.cleared,screen:{...scene.screen,command:[]}},{edit:false});};
 const cover=StudentAgeScreenEffects.cover(largeScene,kind,path?assetUrl(path):null,later?null:bare,()=>{root.classList.remove('scene-bare');done();},{rate});
 return {cancel(){cover.cancel();root.classList.remove('scene-bare');}};
}
/* 右下角的按键提示，随状态出现，也可以直接点 */
const PREVIEW_TOOLS=[['log','tab','日志'],['auto','shift','自动','结束自动'],['fast','ctrl','快进','停止快进'],['menu','esc','菜单']];
/* 日志、菜单盖在上面时，提示全部收起 */
function previewTools(keys,on={}){const bar=$('#story-preview-controls .play-keys');if(playMenu||$('#story-history').open)keys=[];if(bar)window.Desk.morph(bar,PREVIEW_TOOLS.filter(t=>keys.includes(t[0])).map(([name,icon,text,stop])=>`<button type="button" tabindex="-1" data-play="${name}" data-key="${name}" aria-label="${on[name]?stop:text}"><i class="k-${icon}" data-cap="${icon[0].toUpperCase()+icon.slice(1)}" aria-hidden="true"></i><span>${on[name]?stop:text}</span></button>`).join(''));}
const previewSetting=()=>({speed:1,span:1,judge:'yes',volume:5,...window.Desk.state.get('play-setting',{})});
let show=null,playMenu=null,savedSpot=null,notes=null,choice=null;
/* 名字、图标和换算都从资料库里取；读好之前弹出的提示先用编号 */
const noteContext=()=>{const store=window.Desk.docStore(S.project);return {store,persons:S.doc.persons||{},grade:S.grade,asset:path=>assetUrl(path)};};
/* 这次播放经过的事件、选项和对话，用来判断“已触发”“已选择”一类的条件 */
const seenSoFar=()=>{const trace=scenePlayer.trace;const young=S.grade===0,stage=Array.from({length:61},(_,i)=>i+1).filter(r=>r<27===young),own=window.Desk.when(S.doc.events[S.event]?.condition).rounds.filter(r=>r<27===young);return {events:storyPreview.events,options:storyPreview.options,offered:storyPreview.offered,talks:new Set(trace),gender:protagonistGender(),rounds:own.length?own:stage};};
/* 按主角性别取出的下一句；没有就是 0，原版到这里直接结束 */
const onward=row=>{const next=ids(row?.nextTalk);return next[protagonistGender()===2&&next.length>1?1:0]||0;};
const judged=rows=>StudentAgeNotes.judge(rows,{seen:seenSoFar(),mode:previewSetting().judge});
function ensureShow(){
 if(show)return show;const {Show,Keys}=window.StudentAgeShow;
 notes=new StudentAgeNotes.Notes({host:()=>largeScene.view,rate:()=>show?.rate||1});
 show=new Show({
  paint(scene,{animate,fast}){
   prepareSceneExpressions(scene);largeScene.draw(S.doc,scene,{edit:false,animate});largeScene.paperClosed=scene.talkId;largeScene.drawPaper(scene,S.doc);largeScene.showOptions([]);stageAudio.place(scene.background);
   const call=Number(scene.screen?.command?.[0]);if(call===4007&&scene.phone)stageAudio.tap(42035);if(call===4008&&storyPreview.phoning)stageAudio.tap(42036);storyPreview.phoning=!!scene.phone;stageAudio.enter(scene.talkId,scene.trace);warmAhead(scene);
  },
  type:n=>largeScene.type(n),size:()=>largeScene.textSize,lasts:castTime,noted:scene=>!!(scene.paperId&&S.doc.papers?.[scene.paperId]),
  cover(kind,scene,done,rate){if(kind!=='later')stageAudio.hush(scene.talkId);return coverScene(kind,scene,done,rate);},
  forked:()=>!!playOptions().length,limit:scene=>playOptions().length?Number(S.doc.talks[scene.talkId]?.time)||0:0,
  choose(time){largeScene.showOptions(playOptions(),{time,pick:item=>pickOption(item)});},clock:(left,total)=>largeScene?.clock(left,total),
  timeout(){const list=playOptions(),item=list.find(o=>!o.off)||list[0];if(!item)return;largeScene.showOptions([]);pickOption(item,true);},
  effect(scene){gain(S.doc.talks[scene.talkId]?.effect);},
  next:stepStory,
  paper(on){if(!largeScene)return;largeScene.paperClosed=on?null:largeScene.state?.talkId;if(on)largeScene.drawPaper(largeScene.state,S.doc);else largeScene.container.querySelector('.scene-paper-overlay').hidden=true;},
  pace:rate=>largeScene?.pace(rate),more:()=>onward(S.doc.talks[scenePlayer?.scene?.talkId])>0,tools:previewTools,sound:name=>stageAudio.tap(name==='next'?41007:20101),setting:previewSetting,refuse(){notes.push([{html:'没有可跳过的已读文本，若想跳过所有文本，请在设置中调整'}]);},
  log:openStoryHistory,menu:()=>openPlayMenu(),hide(){const box=largeScene.dialogue,hidden=box.classList.toggle('scene-unseen');box.setAttribute('aria-hidden',hidden);},
  save(){savedSpot={trace:scenePlayer.trace.slice(),routeInfo:scenePlayer.routeInfo,talk:scenePlayer.scene.talkId,events:new Set(storyPreview.events),options:new Set(storyPreview.options),offered:new Set(storyPreview.offered)};toast('已记录当前位置，按 F8 返回此处。');},
  load(){if(!savedSpot||!S.doc.talks[savedSpot.talk])return toast('尚未记录位置，按 F5 记录。','note');const m=savedSpot;clearStage();storyPreview.direct=true;storyPreview.events=new Set(m.events);storyPreview.options=new Set(m.options);storyPreview.offered=new Set(m.offered);scenePlayer.select(m.talk,m.trace,m.routeInfo);stageAudio.prime(m.trace.slice(0,-1));scenePlayer.play({initial:true});},
 });
 new Keys({
  on:()=>!!storyPreview,top:()=>playMenu?'menu':$('#story-history').open?'log':'talk',run:name=>show.key(name),
  back(){if(playMenu){if(!playMenu.over)playMenu.end('quiet');}else if($('#story-history').open)closeStoryHistory();},move:by=>playMenu?.move(by),scroll:scrollHistory,
 });
 return show;
}
/* 效果：左侧的提示，加上飞向属性栏的图标 */
function gain(rows){if(!rows?.length)return;const context=noteContext();notes.push(StudentAgeNotes.effects(rows,context));StudentAgeFly.fly(rows,{host:largeScene.view,store:context.store,unit:id=>StudentAgeNotes.unit?.(context.store,id,Math.max(0,Math.min(2,S.grade)))??1,rate:show?.rate||1,sound:id=>stageAudio.tap(id)});}
function clearStage(){show.reset();notes?.clear();StudentAgeFly.clear(largeScene?.view);choice=null;stageAudio.stop();largeScene.showOptions([]);largeScene.zooming?.cancel();largeScene.zooming=largeScene.zoomed=null;StudentAgeScreenEffects.sweep(largeScene);largeScene.dialogue.classList.remove('scene-unseen');}
/* 此刻的选项：一个选项一个按钮，文字就是原文。数量超过上限时随机抽几个，离开这一句之前保持不变 */
const optionRow=id=>S.doc.options?.[id]||(Branches.ENDINGS.has(Number(id))?{id:Number(id),content:'确定'}:null);
function playOptions(kept=null){
 const scene=scenePlayer?.scene,row=S.doc?.talks?.[scene?.talkId];if(!storyPreview||!row)return [];if(choice?.scene===scene)return choice.list;
 const routes=previewRoutes(scene).filter(r=>r.optionId!==undefined);let picks=[...new Set(routes.map(r=>r.optionId))].filter(id=>optionRow(id));const most=Number(row.maxoptions)||0;
 if(kept)picks=kept;else if(most>0&&picks.length>most){const mixed=[];for(const id of picks)mixed.splice(Math.floor(Math.random()*(mixed.length+1)),0,id);picks=mixed.slice(0,most);}
 const store=noteContext().store,list=picks.map(id=>{
  const o=optionRow(id),need=o.precondition||[],met=need.length?judged(need):{ok:true,each:[]},mood=Array.isArray(o.pressure?.[0])?store.ref('PersonAttrCfg',o.pressure[0][0])?.name:null,fit=previewSetting().judge!=='no',tips=need.map((r,i)=>StudentAgeNotes.tip(r,met.each[i]!==false,store)).filter(Boolean);
  if(!need.length&&mood&&!fit)tips.push({html:`不符合你的人格，选择后${StudentAgeNotes.icon(6)}<span style="color:#0070ff">心情</span><span style="color:#ff0000">-2</span>`});
  return {id,option:o,text:o.content||'',off:met.ok===false,tag:mood?{name:Array.isArray(mood)?mood[0]:mood,fit}:null,tips,routes:routes.filter(r=>r.optionId===id)};
 });for(const o of list)storyPreview.offered.add(Number(o.id));choice={scene,list};return list;
}
/* 选定之后：先判定，再弹提示，最后走对应的去向 */
function pickOption(item,auto=false){
 if(!auto)stageAudio.tap(20101);const o=item.option,verdict=judged(o.check),ways=item.routes,go=ok=>{
  const context=noteContext(),game=ways.find(r=>r.game),out=[...StudentAgeNotes.checks(o.check,o.showTxt,StudentAgeNotes.settle(verdict,ok),context),...StudentAgeNotes.effects(ok?o.effect:o.effect2,context)];if(item.tag&&!item.tag.fit)out.push(...StudentAgeNotes.attribute(0,-2,context));notes.push(out);StudentAgeFly.fly(ok?o.effect:o.effect2,{host:largeScene.view,store:context.store,unit:id=>StudentAgeNotes.unit?.(context.store,id,Math.max(0,Math.min(2,S.grade)))??1,rate:show?.rate||1,sound:id=>stageAudio.tap(id)});
  storyPreview.options.add(Number(item.id));travel(game||ways.find(r=>!!r.failed===!ok)||(ok?ways[0]:{end:true,available:true,optionId:item.id,optionText:item.text}));
 };
 if(verdict.ok===null&&ways.some(r=>r.failed))return askPath(['条件满足','条件未满足'],i=>go(i===0));go(verdict.ok!==false);
}
/* 离开一句：条件分支按判定自动走，画面上不出现按钮。plain 是纸条关掉之后，选项不再出现 */
function stepStory(plain=false){
 const scene=scenePlayer.scene,row=S.doc.talks[scene?.talkId];if(!row)return;const all=previewRoutes(scene),routes=all.filter(r=>r.optionId===undefined);if(!plain&&playOptions().length)return show.choose();
 const branches=routes.filter(r=>r.type==='branch'),other=routes.find(r=>r.type==='alternate'&&r.branchId===undefined)||routes.find(r=>r.type==='alternate'),straight=routes.filter(r=>r.type!=='branch'&&r.type!=='alternate');
 if(branches.length){
  const folders=values(S.branchFolders).filter(f=>f.kind==='condition'&&Number(f.parentTalkId)===Number(row.id)),rule=r=>S.doc.talks[folders.find(f=>Number(f.branchId)===Number(r.branchId))?.routerId]||{};
  for(const r of branches){const t=rule(r),verdict=judged(t.check),own=routes.find(x=>x.type==='alternate'&&x.branchId!==undefined&&x.branchId===r.branchId);if(verdict.ok===null)return askPath([...branches.map(b=>b.label),...(other?['不进入分支，继续']:[])],i=>travel(i<branches.length?branches[i]:other));notes.push(StudentAgeNotes.checks(t.check,t.showTxt,verdict,noteContext()));if(verdict.ok)return travel(r);if(own)return travel(own);}   // 单独指定了不满足时的去向：不再看后面的分支
  return travel(other||{end:true,available:true});
 }
 if(other){const verdict=judged(row.check),go=ok=>{notes.push(StudentAgeNotes.checks(row.check,row.showTxt,StudentAgeNotes.settle(verdict,ok),noteContext()));travel(ok?straight[0]||{end:true,available:true}:other);};return verdict.ok===null?askPath(['条件满足','条件未满足'],i=>go(i===0)):go(verdict.ok);}
 if(row.showTxt&&onward(row)>0)notes.push(StudentAgeNotes.checks([],row.showTxt,{ok:true},noteContext()));const way=straight[0]||(plain?{end:true,available:true}:null);travel(way||{end:true,available:true});
}
/* 走到下一句；后面是小游戏、原版事件弹窗或没有载入的内容时停下来说明 */
function travel(route){
 choice=null;if(!route.available&&!route.end){show.over();return openPlayMenu(true,route.type==='external'&&/小游戏/.test(route.label||'')?'后续为小游戏，需在游戏内运行。':'后续内容不在当前模组内，需在游戏内运行。');}
 if(route.eventId)storyPreview.events.add(Number(route.eventId));scenePlayer.choose(route.available?route:{...route,available:true});
}
/* 改了条件判定：选项已经摆出来时，抽中的和次序不变，只更新能不能选、人格标签和说明 */
function rejudge(){
 if(show.state!=='option'||!choice){choice=null;return;}const order=choice.list.map(o=>o.id);choice=null;const fresh=new Map(playOptions(order).map(o=>[o.id,o]));choice.list=order.map(id=>fresh.get(id)).filter(Boolean);largeScene.refreshOptions(choice.list);
}
function askPath(paths,done){if(playMenu){playMenu.node.close?.();playMenu.node.remove();playMenu=null;}show.set('option');playMenu=window.StudentAgeShow.menu({paths,setting:previewSetting(),change:()=>{},run(i){playMenu=null;if(storyPreview){$('#large-scene').focus({preventScroll:true});done(Number(i));}}});playMenu.over=true;}
/* 离开预览只能在这里选；开着时剧情照常往下走 */
function openPlayMenu(over=false,note=''){
 if(!storyPreview)return;if(playMenu){if(!over)return;playMenu.node.remove();playMenu=null;}
 playMenu={over,...window.StudentAgeShow.menu({over,note,setting:previewSetting(),change(k,v){window.Desk.state.set('play-setting',{...previewSetting(),[k]:v});if(k==='volume')stageAudio.retune();if(k==='judge')rejudge();},run(go){
  playMenu=null;if(!storyPreview)return;if(go!=='quiet')stageAudio.tap(go==='keep'?41014:20101);if(go==='leave')return leaveStoryPreview();if(go==='again')return replayStory();$('#large-scene').focus({preventScroll:true});show.show();
 }})};show.show();
}
function replayStory(){clearStage();storyPreview.direct=false;storyPreview.events=startedEvents();storyPreview.options=new Set();storyPreview.offered=new Set();scenePlayer.reset();scenePlayer.play({initial:true});$('#large-scene').focus({preventScroll:true});}
/* 接下来几句要用的图先读好：背景、电话另一头、CG、漫画的每一格 */
function warmAhead(scene){
 const seen=new Set(),queue=[scene.talkId],keep=[],want=path=>{if(path)keep.push(assetUrl(path));};let left=6;
 while(queue.length&&left>0){
  const row=S.doc.talks[queue.shift()];if(!row||seen.has(row.id))continue;seen.add(row.id);left--;
  const fx=row.screenEffect||[],code=Number(fx[0]),bg=id=>want(S.doc.backgrounds?.[id]&&StudentAgeScene.backgroundPath(S.doc,{background:Number(id),roles:scene.roles,grade:scene.grade}));if(Number(row.bg)>0)bg(row.bg);if(code===4007||code===4018)bg(fx[1]);
  if(code===4015||code===4019||code===4016){const cg=S.doc.cgs?.[fx[1]],url=cg?.urls?.[protagonistGender()===2&&cg.urls.length>1?1:0];if(code!==4016)want(url);else if(url)for(let i=1;i<=(cg.comic?.[Number(fx[2])-1]||0);i++)want(`comic/${url}/${fx[2]}-${i}`);}
  for(const id of [...ids(row.nextTalk),...ids(row.nextTalk2),...ids(row.option).flatMap(o=>[...ids(S.doc.options?.[o]?.talkId),...ids(S.doc.options?.[o]?.talkId2)])])if(id>0&&Remote.ready(S.doc.talks,id))queue.push(id);
 }
 warmed=[...new Set(keep)].map(src=>{const old=warmed.find(i=>i.dataset.src===src);if(old)return old;const img=new Image();img.dataset.src=src;img.decoding='async';img.src=src;return img;});
}
let warmed=[];
const startedEvents=()=>new Set(Number(S.event)?[Number(S.event)]:[]);
function previewRoutes(scene){
 if(!storyPreview)return scene.routeChoices||[];
 const routes=StudentAgeScene.routes({...S.doc,branchFolders:S.branchFolders},S.doc.talks[scene.talkId],{allBranches:true,playing:true});let index=0;
 return routes.filter(route=>!route.gender||route.gender===protagonistGender()).map(route=>route.genderOnly?{...route,conditional:false,label:route.label.replace(/ · [男女]主角/g,'')}:route).map(route=>route.type==='branch'?{...route,label:'分支'+route.branchId}:route.type==='alternate'&&route.label.startsWith('所有分支')?{...route,label:'不进入分支，继续'}:route.conditional&&route.optionId===undefined&&!route.eventId?{...route,label:'分支'+(++index)}:route.type==='option'?{...route,label:route.label.replace(/ · 结束$/,'')}:route);
}
function openStoryPreview(){
 const rows=S.doc?.talks,selected=S.selected,project=S.project?.id,event=S.event;
 if(rows&&Remote.info(rows)&&!Remote.ready(rows,selected)){
  const sequence=++storyPreviewOpenSequence;
  return Remote.ensure(rows,[selected],{pin:true}).then(()=>{
   if(sequence===storyPreviewOpenSequence&&S.doc?.talks===rows&&S.project?.id===project&&S.event===event&&S.selected===selected&&!storyPreview)return openStoryPreview();
  }).catch(fail);
 }
 if(largeScene){largeScene.paperClosed=null;largeScene.paperSignature=null;}
 if(!talk()){toast('请先选择包含对话的事件。','note');return;}if(storyPreview||previewSwitch)return;
 if(stillStage())return startStoryPreview();previewSwitch=true;return growStage().catch(error=>{gliding?.end();fail(error);}).finally(()=>{previewSwitch=false;});
}
/* ── 舞台放大到整屏、再缩回去 ── 换之前的样子照原样留一份盖在原处，真正的舞台在它下面一帧一步地搬动、重画，
   都准备好再一起动：新的从原来的位置连续变过去，旧的跟着变、同时淡掉。只动变形和透明度，不停住画面拍快照 */
let previewSwitch=false,gliding=null;
const stillStage=()=>!window.Desk?.calm||window.Desk.calm()||document.hidden,GLIDE={duration:280,easing:'cubic-bezier(.22,.8,.24,1)',fill:'both'};
const stageCopy=stage=>{const old=window.Desk.stay?.(stage,{z:2101});return old&&{...old,to:box=>`translate(${box.left-old.rect.left}px,${box.top-old.rect.top}px) scale(${box.width/old.width})`};};
/* 一次放大或缩回：到点收走留下的那一份；中途被打断时立刻收拾干净 */
function beginGlide(nodes,undo=()=>{}){
 gliding?.end();const run={anims:[],end(){if(gliding!==run)return;gliding=null;for(const n of nodes)n.remove();for(const a of run.anims)a.cancel();undo();},play(list){run.anims=list;Promise.allSettled(list.map(a=>a.finished)).then(()=>run.end());}};
 gliding=run;for(const n of nodes)if(!n.isConnected)document.body.append(n);return run;
}
async function growStage(){
 const stage=$('#large-scene'),old=stageCopy(stage);if(!old)return startStoryPreview();
 const bars=[...document.querySelectorAll('.desk-bar,#desk-rail,#desk-tabs,#desk-hints')],run=beginGlide([old.node],()=>{stage.style.opacity='';for(const n of bars)n.style.visibility='';}),asked=storyPreviewOpenSequence;
 await nextFrame();if(gliding!==run)return;if(asked!==storyPreviewOpenSequence||stageHidden())return run.end();stage.style.opacity='0';for(const n of bars)n.style.visibility='visible';   // 外壳等黑底盖满再收起
 const dark=document.body.animate([{opacity:0},{opacity:1}],{duration:190,easing:'ease-out',pseudoElement:'::before'});dark.pause();run.anims=[dark];if(!seatPreview())return run.end();
 await nextFrame();if(gliding!==run||!storyPreview)return;rollPreview();
 const w=Math.min(innerWidth,innerHeight*2560/1440),h=w*1440/2560,full={left:(innerWidth-w)/2,top:(innerHeight-h)/2,width:w},s=old.rect.width/w,x=old.rect.left+old.rect.width/2-innerWidth/2-(1-s)*w/2,y=old.rect.top+old.rect.height/2-innerHeight/2-(1-s)*h/2;   // 整屏时舞台本身带着 translate(-50%,-50%)
 stage.style.opacity='';dark.play();const keys=$('#story-preview-controls .play-keys');
 run.play([dark,stage.animate([{translate:`${x}px ${y}px`,scale:String(s)},{translate:'0px 0px',scale:'1'}],{...GLIDE,fill:'none'}),old.node.animate([{transform:`scale(${old.scale})`},{transform:old.to(full)}],GLIDE),old.node.animate([{opacity:1},{opacity:0}],{duration:200,easing:'ease-out',fill:'both'}),...(keys?[keys.animate([{opacity:0},{opacity:1}],{duration:190,easing:'ease-out'})]:[])]);
}
async function shrinkStage(){
 const stage=$('#large-scene'),old=stageCopy(stage);if(!old)return closeStoryPreview();
 const dark=document.createElement('div');dark.style.cssText='position:fixed;inset:0;z-index:2100;background:#000;pointer-events:none';const run=beginGlide([dark,old.node]);
 await nextFrame();const rest=endPreview()||[];await nextFrame();for(const step of rest){step();await nextFrame();}
 if(gliding!==run)return;const box=stage.getBoundingClientRect(),there=box.width>0&&stage.checkVisibility?.()!==false;
 run.play([dark.animate([{opacity:1},{opacity:0}],{duration:190,easing:'ease-out',fill:'both'}),...(there?[old.node.animate([{transform:`scale(${old.scale})`},{transform:old.to(box)}],GLIDE)]:[]),old.node.animate(there?[{opacity:1},{opacity:1,offset:.45},{opacity:0}]:[{opacity:1},{opacity:0}],{duration:there?280:190,easing:'ease-out',fill:'both'})]);
}
function startStoryPreview(){if(seatPreview())rollPreview();}
function seatPreview(){
 if(!talk()||storyPreview)return false;stopLinePlayback(false);ensureScene();scenePlayer.pause();stageAudio.stop();
 storyPreview={selected:S.selected,event:S.event,activeFolder:S.activeFolder,folderOpen:clone(S.folderOpen),previewRole:S.previewRole,scroll:$('#editor-scroll').scrollTop,trace:scenePlayer.trace.slice(),routeInfo:scenePlayer.scene?.routeInfo,events:startedEvents(),options:new Set(),offered:new Set()};
 const stage=$('#large-scene'),controls=$('#story-preview-controls');storyPreview.portals=[stage,controls].map(node=>{const marker=document.createComment('preview-return');node.before(marker);document.body.append(node);return {node,marker};});
 document.activeElement?.blur();window.getSelection()?.removeAllRanges();ensureShow();clearStage();savedSpot=null;noteContext().store.need(...StudentAgeNotes.TABLES,'ClothTypeCfg').catch(()=>{});window.Desk.logic?.ready().catch(()=>{});
 controls.innerHTML=`<div class="play-keys"></div><button type="button" class="play-leave" tabindex="-1" data-play="leave" aria-label="预览菜单" data-tip="预览菜单" data-tip-side="left">${window.Desk.ico('x')}</button>`;
 document.body.classList.add('story-fullscreen');largeScene.resized();controls.hidden=false;sceneMode='play';return true;
}
function rollPreview(){
 const id=S.selected;scenePlayer.select(id,storyPreview.trace.at(-1)===id?storyPreview.trace:null,scenePlayer.scene?.routeInfo);stageAudio.prime(scenePlayer.trace.slice(0,-1));prepareSceneExpressions(scenePlayer.scene);scenePlayer.play({initial:true});$('#large-scene').focus({preventScroll:true});
}
/* ── 日志 ── 每条固定一格，旧的在上、停在最新一条；打开时剧情照常往下走，新的一句会接着出现在底部 */
let historySeen=0,historyPull=0,historyPullTimer=0;
function historyEntry(entry){
 const n=document.createElement('article'),T=StudentAgePreviewText,pic=entry.portraits?.[0],name=entry.narration&&!entry.named?'':entry.speaker;n.className='story-history-line';n.dataset.speakerGender=entry.speakerGender===1?'male':entry.speakerGender===2?'female':'neutral';n.dataset.aside=String(!pic);
 n.innerHTML='<div class="story-history-text"></div><p></p>';
 if(name){const b=document.createElement('strong'),wide=[...name].reduce((v,c)=>v+T.measure.width(c,"'StudentAge serif','Source Han Serif CN',serif",900),0)||1;b.textContent=name;b.style.setProperty('--fit',Math.max(3,Math.min(30,Math.floor(150/wide))));n.append(b);}
 if(pic){
  const box=document.createElement('div'),img=new Image();let i=0;box.className='story-history-portrait';img.alt=pic.name||'';img.decoding='async';img.loading='lazy';
  img.onerror=()=>{if(++i<pic.paths.length)img.src=assetUrl(pic.paths[i],pic.projectId);else img.hidden=true;};img.src=assetUrl(pic.paths[0],pic.projectId);box.append(img);n.prepend(box);
 }
 n._text=entry.content;return n;
}
function fillHistory(){
 const list=$('#story-history-entries'),rows=(previewHistory().current?.entries||[]).filter(e=>e.kind==='dialogue'&&String(e.content||'').trim()),low=list.scrollTop+list.clientHeight>=list.scrollHeight-2;
 for(const e of rows.slice(historySeen)){const n=historyEntry(e);list.append(n);new StudentAgePreviewText.Block(n.querySelector('p'),{font:"'StudentAge sans','Source Han Sans CN',sans-serif",weight:500,size:30,width:1150,lines:0,gap:.7,top:0,middle:{centre:211.4},sprite:'var(--game-icons)'}).set(n._text);}
 historySeen=rows.length;if(low)list.scrollTop=list.scrollHeight;
}
function closeStoryHistory(restoreFocus=true){const panel=$('#story-history');if(!panel.open)return;stopGlide();document.body.classList.remove('play-log');panel.close();$('#story-history-entries').replaceChildren();historySeen=historyPull=0;if(restoreFocus){$('#large-scene')?.focus({preventScroll:true});show?.show();}}
function openStoryHistory(){
 if(!storyPreview||playMenu)return;const panel=$('#story-history'),list=$('#story-history-entries');if(panel.open)return;
 if(!panel.querySelector('.story-history-close')){const b=document.createElement('button');b.type='button';b.className='story-history-close';b.tabIndex=-1;b.setAttribute('aria-label','关闭日志');b.onclick=()=>{stageAudio?.tap(20101);closeStoryHistory();};panel.append(b);}
 list.replaceChildren();list.style.translate='';historySeen=historyPull=0;document.body.classList.add('play-log');panel.showModal();show.show();fillHistory();list.scrollTop=list.scrollHeight;list.focus({preventScroll:true});
}
/* 滚到最底还继续往下滚：内容跟着往上抬一点再弹回，抬过一段就关闭日志 */
function scrollHistory(by,fresh=false,notch=false){
 const list=$('#story-history-entries'),unit=largeScene?.unit||1,step=notch?Math.sign(by)*48*unit:by,room=list.scrollHeight-list.clientHeight-list.scrollTop;stopGlide();list.scrollTop+=step;const over=step-room;
 // 鼠标滚轮一格固定走 48；触控板跟手。只有滚到底之后多出来的部分才算数，键盘翻到底不会关闭
 if(notch===null||step<=0||over<=1)return;
 historyPull+=over/unit*(notch?1:.48);if(historyPull>140)return closeStoryHistory();list.style.transition='none';list.style.translate=`0 ${-historyPull*unit}px`;clearTimeout(historyPullTimer);historyPullTimer=setTimeout(()=>{historyPull=0;list.style.transition='translate .25s cubic-bezier(.2,.8,.3,1)';list.style.translate='';},120);
}
/* 按住日志拖动，松手后带着惯性慢慢停下 */
let glideFrame=0;const stopGlide=()=>{cancelAnimationFrame(glideFrame);glideFrame=0;};
$('#story-history-entries').addEventListener('pointerdown',e=>{
 if(e.button||e.offsetX>e.currentTarget.clientWidth)return;const list=e.currentTarget;let y=e.clientY,at=performance.now(),speed=0;stopGlide();
 const move=m=>{const t=performance.now(),d=y-m.clientY;list.scrollTop+=d;speed=t>at?.6*speed+.4*d/(t-at)*1000:speed;y=m.clientY;at=t;},up=()=>{removeEventListener('pointermove',move,true);removeEventListener('pointerup',up,true);removeEventListener('pointercancel',up,true);if(performance.now()-at>90)return;let last=performance.now();const run=t=>{const dt=Math.min(.05,(t-last)/1000);last=t;speed*=Math.pow(.135,dt);list.scrollTop+=speed*dt;if(Math.abs(speed)>8)glideFrame=requestAnimationFrame(run);};glideFrame=requestAnimationFrame(run);};
 addEventListener('pointermove',move,true);addEventListener('pointerup',up,true);addEventListener('pointercancel',up,true);
});
$('#story-history').addEventListener('cancel',event=>{event.preventDefault();closeStoryHistory();});
function leaveStoryPreview(){return storyPreview&&!stillStage()?shrinkStage().catch(error=>{gliding?.end();fail(error);}):closeStoryPreview();}
function closeStoryPreview(){if(storyPreview)gliding?.end();for(const step of endPreview()||[])step();}
/* 返回还没做的几步：回到原来那句、重画界面、放回焦点和滚动位置 */
function endPreview(){
 storyPreviewOpenSequence++;
 window.StudentAgeAudioFocus?.set('story-preview',false);
 if(!storyPreview)return;const prior=storyPreview;storyPreview=null;playMenu?.end('keep');playMenu=null;closeStoryHistory(false);show.stop();clearStage();largeScene.type(null);largeScene.paperClosed=null;scenePlayer?.pause();stageAudio?.stop();largeScene?.container.getAnimations?.({subtree:true}).forEach(a=>a.cancel());
 for(const {node,marker} of prior.portals||[]){marker.replaceWith(node);}
 document.body.classList.remove('story-fullscreen');largeScene?.resized?.();$('#story-preview-controls').hidden=true;sceneMode='edit';
 Object.assign(S,{selected:prior.selected,event:prior.event,activeFolder:prior.activeFolder,folderOpen:prior.folderOpen,previewRole:prior.previewRole});
 const here=()=>!storyPreview&&S.selected===prior.selected&&S.event===prior.event;
 return [()=>{if(here())scenePlayer?.select(S.selected,prior.trace,prior.routeInfo);},()=>{sceneSyncing=here();try{render();}finally{sceneSyncing=false;}},()=>{if(!here())return;$('[data-action="preview-story"]')?.focus({preventScroll:true});$('#editor-scroll').scrollTo({top:prior.scroll,behavior:'instant'});requestAnimationFrame(()=>{if(here())$('#editor-scroll').scrollTo({top:prior.scroll,behavior:'instant'});});}];
}
window.STUDIO_PREVIEW_ACTIVE=()=>!!storyPreview;
document.addEventListener('click',event=>{
 if(!storyPreview||playMenu||$('#story-history').open)return;const tool=event.target.closest('[data-play]')?.dataset.play;
 if(tool){if(tool!=='leave')stageAudio.tap(20101);return tool==='leave'?openPlayMenu():show.key(tool);}
 if(event.target.closest('#large-scene')&&!event.target.closest('.scene-route-overlay'))show.click();
});
// 右上角的菜单按钮只在移动鼠标时出现，不遮挡画面
let leaveTimer=0;document.addEventListener('pointermove',()=>{if(!storyPreview)return;const b=$('#story-preview-controls .play-leave');b?.classList.add('on');clearTimeout(leaveTimer);leaveTimer=setTimeout(()=>b?.classList.remove('on'),1800);},{passive:true});
function sceneContext() {
  if(externalSession){const scope=externalScope(),set=new Set(scope),targets=new Set(scope.flatMap(id=>[...ids(S.doc.talks[id]?.nextTalk),...ids(S.doc.talks[id]?.nextTalk2),...ids(S.doc.talks[id]?.option).flatMap(i=>[...ids(S.doc.options[i]?.talkId),...ids(S.doc.options[i]?.talkId2)])]).filter(id=>set.has(id))),roots=scope.filter(id=>!targets.has(id));return {roots:roots.length?roots:scope.slice(0,1),grade:S.grade,reference:S.referenceResolution||[2560,1440]};}
  const entries=e=>{const targets=ids(e?.talkId);return targets.length>1?[targets[protagonistGender()-1]||targets[0]]:targets;};
  const roots=S.event==='all'?values(S.doc?.events).flatMap(entries):entries(S.doc?.events[S.event]);
  return {roots,event:S.doc?.events[S.event],grade:S.grade,reference:S.referenceResolution||[2560,1440]};
}
let stageMemo=[],stageMemoQueued=false;
function invalidateStageMemo(){stageMemo=[];}
function currentStage(before=false,doc=S.doc) {
  if(!doc||!S.selected||!window.StudentAgeScene)return {roles:{},trace:[],warnings:[]};
  const playerTrace=scenePlayer?.historyStarted&&scenePlayer.scene?.talkId===S.selected?scenePlayer.trace:null;
  const cached=stageMemo.find(row=>row.doc===doc&&row.selected===S.selected&&row.event===S.event&&row.grade===S.grade&&row.before===before&&row.trace===playerTrace&&row.length===playerTrace?.length);
  if(cached)return cached.state;
  const context=sceneContext(),model={...doc,talks:Remote.ready(doc.talks,S.selected)?doc.talks:Remote.sceneTable(doc.talks,null),branchFolders:S.branchFolders},routeInfo=playerTrace?scenePlayer.scene.routeInfo:StudentAgeScene.pathTo({...model,talks:Remote.routingTable(doc.talks)},S.selected,context.roots,{authoring:true,authoringTalks:doc.talks}),trace=playerTrace?playerTrace.slice():routeInfo.path.slice();
  if(before)trace.pop();
  const state=before&&!trace.length?StudentAgeScene.blank(context.reference):StudentAgeScene.reconstruct(model,trace[trace.length-1]||S.selected,{...context,trace,routeInfo});
  stageMemo.push({doc,selected:S.selected,event:S.event,grade:S.grade,before,trace:playerTrace,length:playerTrace?.length,state});
  // Reuse work within a single UI update, never across asynchronous edits.
  if(!stageMemoQueued){stageMemoQueued=true;queueMicrotask(()=>{stageMemoQueued=false;invalidateStageMemo();});}
  return state;
}
function presentRoles(){return values(currentStage().roles).filter(r=>r.visible);}
function setRoleCommand(row,roleId,code,args) {
  row.roles=row.roles||[];const first=row.roles.findIndex(r=>Number(r[0])===roleId&&Number(r[1])===code);
  row.roles=row.roles.filter(r=>!(Number(r[0])===roleId&&Number(r[1])===code));
  row.roles.splice(first<0?row.roles.length:Math.min(first,row.roles.length),0,[roleId,code,...args]);
}
function selectStageRole(id) {
  const actor=currentStage().roles[Number(id)];if(!actor?.visible)return;
  S.previewRole=Number(id);S.face=actor.face;S.cloth=actor.cloth;
  largeScene?.setSelected(S.previewRole);if(document.body.dataset.staging||document.body.dataset.view==='story')window.DeskStory.render();
}
function initialEntry(roleId,state=currentStage()){
 return StudentAgeScene.roleEntry(S.doc,state,Number(roleId));
}
function setInitialPosition(roleId,axis){
 roleId=Number(roleId);axis=Number(axis);if(![1,2,3].includes(axis)||!isLocalProject(S.project)||storyPreview)return;
 stopLinePlayback();const entry=initialEntry(roleId);if(!entry||entry.axis===axis)return;
 const row=S.doc.talks[entry.talkId];if(!row)return;
 mutate('调整'+personName(roleId)+'的初始站位',()=>StudentAgeScene.setRoleEntry(row,entry,axis));
}
function commitSceneDrag(roleId,dx,dy,context=null) {
  if(context&&(Number(context.talkId)!==Number(S.selected)||context.doc!==S.doc))return;
  const selected=talk(),state=currentStage();if(!selected||!state.roles[roleId]?.visible)return;
  const target={x:Math.round((context?.x??state.roles[roleId].x)+dx),y:Math.round((context?.y??state.roles[roleId].y)+dy)};
  try{
    const commands=StudentAgeScene.planSceneDrag(selected,state,Number(roleId),target,roles=>currentStage(false,{...S.doc,talks:{...S.doc.talks,[S.selected]:{...selected,roles}}}));
    mutate('拖动人物位置',()=>{selected.roles=commands;});
  }catch(error){toast(error,'note');render();}

}
function enterSceneRole(id,appearance={}) {
  id=Number(id);if(!talk()||!S.doc?.persons[id])return;
  if(callHere()){if(id!==0)mutate('更换通话对象',()=>{configurePhone(callHere(),id,phoneHome(id),S.selected);if(appearance.cloth!=null)setRoleCommand(talk(),id,3006,[Number(appearance.cloth)]);});selectStageRole(id);return;}
  if(currentStage().roles[id]?.visible){selectStageRole(id);return;}
  const occupied=presentRoles(),axis=occupied.length===0?1:!occupied.some(r=>r.axis===2)?2:3;
  S.previewRole=id;mutate('人物登场',()=>{talk().roles=(talk().roles||[]).filter(r=>!(Number(r[0])===id&&[1001,1002,1003,2001,2002].includes(Number(r[1]))));talk().roles.push([id,1002,1,axis,0]);if(Number.isInteger(appearance.cloth)&&appearance.cloth>=0&&appearance.cloth<=9)setRoleCommand(talk(),id,3006,[appearance.cloth]);});
  selectStageRole(id);
}
function removeStageRole(id) {
  id=Number(id);if(!talk())return;if(callHere()){if(id===0)return;mutate('移除通话对象',()=>configurePhone(callHere(),0,Number(talk().screenEffect[1])||undefined,S.selected));return;}const inherited=currentStage(true).roles[id]?.visible;
  mutate('移除舞台人物',()=>{const row=talk();row.roles=(row.roles||[]).filter(r=>Number(r[0])!==id);if(inherited)row.roles.push([id,2002,0]);row.roleIds=ids(row.roleIds).filter(x=>x!==id);row.highlights=ids(row.highlights).filter(x=>x!==id);});
}
function flipStageRole(id,code=3005) {
  id=Number(id);const now=currentStage().roles[id];if(!now?.visible)return;
  const baseDoc=clone(S.doc);baseDoc.talks[S.selected].roles=(talk().roles||[]).filter(r=>!(Number(r[0])===id&&[3005,3007].includes(Number(r[1]))));
  const base=currentStage(false,baseDoc).roles[id];const desired=!now.flip;
  mutate('翻转人物',()=>{talk().roles=baseDoc.talks[S.selected].roles;if(desired!==!!base?.flip)talk().roles.push([id,code,0]);});
}
function renderSceneWarnings(assetWarnings=[]) {S.assetWarnings=assetWarnings;}
function openActorMenu(id,x,y) {
  if(S.project?.readOnly||sceneMode!=='edit')return;selectStageRole(id);
  const state=currentStage(),speaking=state.speakerIds.includes(id),lit=state.highlightIds.includes(id),axis=Number(initialEntry(id)?.axis);
  window.Desk.menu({x,y},[{head:personName(id)},speaking?{label:'取消说话人',icon:'chat',run:()=>removeSpeaker(id)}:{label:'添加为说话人',icon:'chat',run:()=>addSpeaker(id)},speaking?null:{label:lit?'取消高光':'设为高光',icon:'sun',run:()=>lightRole(id,!lit)},'-',{head:'登场站位'},...[[1,'左侧'],[3,'中间'],[2,'右侧']].map(([v,label])=>({label,on:v===axis,run:()=>setInitialPosition(id,v)})),'-',{label:'转身',icon:'loop',run:()=>flipStageRole(id,3005)},{label:'立即转身',icon:'loop',run:()=>flipStageRole(id,3007)},callHere()&&Number(id)===0?null:'-',callHere()&&Number(id)===0?null:{label:'从本句移除',icon:'x',danger:true,run:()=>removeStageRole(id)}]);
}
function lightRole(id,on){mutate('设置人物高光',()=>{const row=talk();row.studioLighting||={};row.studioLighting[id]=on;row.highlights=ids(row.highlights).filter(v=>v!==id);if(on)row.highlights.push(id);});}
function scenePlayerRender(state,flags) {
 window.StudentAgeAudioFocus?.set('story-preview',!!storyPreview&&!flags.ended);
  if(!state||!largeScene)return;
  if(storyPreview){if(flags.ended){show.over();stageAudio.finale();openPlayMenu(true);}else if(flags.animate)show.enter(state,{first:!state.transition&&show.state==='idle'});else if(show.scene?.talkId===state.talkId&&show.state!=='cover')largeScene.draw(S.doc,state,{edit:false});return;}
  $('#scene-panel').hidden=!talk();
  largeScene.draw(S.doc,state,{edit:sceneMode==='edit'&&!S.project?.readOnly,textEffects:sceneMode!=='edit',animate:flags.animate});largeScene.showOptions([]);
  const visible=values(state.roles).filter(r=>r.visible);
  if(!state.roles[S.previewRole]?.visible)S.previewRole=visible[0]?.id??null;
  if(S.previewRole!==null){S.face=state.roles[S.previewRole].face;S.cloth=state.roles[S.previewRole].cloth;}
  largeScene.setSelected(S.previewRole);
  // Fullscreen playback keeps the authoring panels hidden until exit.
  $('#scene-enter-button').dataset.tip='选择登场人物';$('#scene-action-button').dataset.tip='设置移动、表情与特效'+(talk()?.roles?.length?'，本句已有 '+talk().roles.length+' 个动作':'');$('#scene-cg-button').dataset.tip='插入 CG';$('#scene-effect-button').dataset.tip='设置黑屏、纸条与道具';
  const shownBackground=state.phone?.left||state.background,inheritedBackground=!state.phone&&!Number(talk()?.bg),backgroundName=S.doc.backgrounds[shownBackground]?assetName(S.doc.backgrounds[shownBackground],'background'):'';
  $('#scene-background-button').dataset.tip=backgroundName?(inheritedBackground?'沿用上一句的背景：':'当前背景：')+backgroundName:'选择背景图片';
  playMark(!!scenePlayer?.playing);
  for(const id of ['scene-enter-button','scene-background-button','scene-action-button','scene-effect-button','scene-cg-button'])$('#'+id).disabled=!!S.project?.readOnly;
  renderSceneWarnings([...largeScene.assetWarnings.values()]);renderInspector();prepareSceneExpressions(state);
  if(flags.ended)stageAudio?.stop();else if(sceneMode==='play'&&flags.animate)stageAudio?.enter(state.talkId,state.trace);
}
const sceneOptions=more=>({grade:()=>S.grade,portraitGeometryPending:path=>portraitSizePending.has(S.project?.id+':'+path),portraitModelPending:scenePortraitModelPending,itemOf:id=>{const store=window.Desk.docStore(S.project),row=noteItem(id);if(!row&&!store.refs.ItemCfg)store.need('ItemCfg','BookCfg').then(()=>{if(largeScene?.state&&!storyPreview)largeScene.draw(S.doc,largeScene.state,{edit:largeScene.edit});}).catch(()=>{});return row;},assetUrl,emojiAtlas:'/api/social-emojis?token='+encodeURIComponent(token),talkUi:{manifest:'/api/talk-ui?token='+encodeURIComponent(token),resource:name=>'/api/talk-ui?resource='+encodeURIComponent(name)+'&token='+encodeURIComponent(token)},...more});
/* 人物能换的服装：原版的取自服装表 ClothTypeCfg（名称见 outfits.py），模组自己的在人物页建立。[{id,name,on}]，on 为假表示当前学段没有这一套。
   动态立绘看 blend，小学取第一个数，中学取第二个，不大于 0 的仍是平常的样子；静态立绘换成带服装后缀的图片。规则与 outfits.py 的 worn 相同 */
function outfits(id){
 id=Number(id);const store=window.Desk.docStore(S.project),person=S.doc.persons?.[id]||{},named=store.ref('PersonOutfitCfg',id)?.slots||{},out=new Map([[0,{id:0,name:'默认服装',on:true}]]);
 const live=g=>((g?person.l2d2:person.l2d)||[]).some(Boolean),worn=(row,g)=>{
  const model=live(g),stage=model||person.url?.length?g:1,blend=ids(row.blend),still=String((stage?person.url2:person.url)?.[0]||'').replaceAll('\\','/');if(!model&&(!still||/^(mods|textures|studentagestudio)\//i.test(still)))return false;
  return blend.length?(stage&&blend.length>1?blend[1]:blend[0])>0:id!==0&&!model&&!!row.name;};
 for(const [key,row] of Object.entries(store.refRows('ClothTypeCfg'))){if(!ids(row.roles).includes(id)||id===0&&row.sex&&row.sex!==protagonistGender())continue;const now=S.grade===0?0:1;if(worn(row,now)||worn(row,1-now))out.set(Number(key),{id:Number(key),name:row.label,on:worn(row,now)});}
 if(id===0)return [...out.values()].map(o=>({...o,name:named[o.id]?.name||o.name})).sort((a,b)=>a.id-b.id);   // 主角只能穿服装表里的，其余编号会使游戏出错
 for(const key of Object.keys(S.doc.faces||{}))if(Math.floor(Number(key)/1000)===id){const k=Math.floor(Number(key)/100)%10;if(!out.has(k))out.set(k,{id:k,name:'服装 '+k,on:true});}
 for(const [k,v] of Object.entries(named))out.set(Number(k),{id:Number(k),name:v?.name||out.get(Number(k))?.name||'服装 '+k,on:true});
 return [...out.values()].sort((a,b)=>a.id-b.id);
}
const outfitName=(id,n)=>outfits(id).find(o=>o.id===Number(n))?.name||window.Desk.docStore(S.project).ref('ClothTypeCfg',n)?.label||(Number(n)?'服装 '+n:'默认服装');
/* 服装的名字第一次用到才读，读好之后只换立绘 */
StudentAgeScene.clothOf=id=>{
 if(!S.project)return null;const store=window.Desk.docStore(S.project),row=store.ref('ClothTypeCfg',id);if(row||store.refs.ClothTypeCfg)return row;
 store.need('ClothTypeCfg').then(()=>{for(const v of [largeScene,...sideStages])if(v?.state){prepareSceneExpressions(v.state,v.doc);v.refreshPortraits();}}).catch(()=>{});return null;
};
/* 另开一块只看的舞台：助手的工作画面用它演出刚写好的对话。文档由对方给，不碰当前选中的事件 */
window.STUDIO_SIDE_STAGE=host=>{
 window.StudentAgePreviewUI?.load();const view=new StudentAgeScene.Renderer(host,sceneOptions({canEditDialogue:()=>false,onBeforeInteract:()=>false}));let last=null;sideStages.add(view);
 return {draw(doc,id,{event,animate=true,first=false}={}){const roots=ids(event?.talkId),options={roots:roots.length?roots:[Number(Object.keys(doc.talks)[0])],event,grade:S.grade,reference:[2560,1440]},route=StudentAgeScene.pathTo(doc,Number(id),options.roots,{authoring:true,authoringTalks:doc.talks}),trace=route.path?.length?route.path.slice():[Number(id)],state=StudentAgeScene.reconstruct(doc,Number(id),{...options,trace,routeInfo:route});prepareSceneExpressions(state,doc);view.draw(doc,state,{edit:false,animate,textEffects:true,fromState:first?null:last});last=state;},type:n=>view.type(n),get size(){return view.textSize;},dispose(){sideStages.delete(view);try{view.dispose();}catch{/* 已经收掉 */}host.replaceChildren();}};
};
function ensureScene() {
  if(!stageAudio)stageAudio=new StudentAgeSound.AudioPlayer({getCues:()=>S.doc?.audioCues,getUrl:audioUrl,getInfo:id=>S.audios.find(a=>Number(a.id)===Number(id)),getRow:id=>S.doc?.talks?.[id],getScene:id=>S.doc?.backgrounds?.[id],getGroup:()=>S.audios.filter(a=>Number(a.type)===1&&!Number(a.disable)&&ids(a.group).includes(2)).map(a=>Number(a.id)),volume:()=>previewSetting().volume,rate:()=>storyPreview?show?.rate||1:1,loading:()=>S.audioLoading,onWarning:m=>toast(m,'note')});
  if(!largeScene)largeScene=new StudentAgeScene.Renderer($('#large-scene'),sceneOptions({onPaperClose:()=>{if(storyPreview)show.click();else scenePlayer?.schedule();},onBeforeInteract:()=>{if(storyPreview||!isLocalProject(S.project))return false;if(linePlayback)stopLinePlayback();return sceneMode==='edit';},onDrag:commitSceneDrag,onSelectRole:selectStageRole,onContextMenu:openActorMenu,onCGContextMenu:openCGMenu,onAssetStatus:renderSceneWarnings,canEditDialogue:()=>sceneMode==='edit'&&isLocalProject(S.project)&&!!talk(),onChooseSpeaker:event=>window.DeskStory.speaker(event.currentTarget)}));
  if(!scenePlayer)scenePlayer=new StudentAgeScene.Player({loadTalk:id=>Remote.ensure(S.doc.talks,[id],{pin:true}),getDoc:()=>({...S.doc,branchFolders:S.branchFolders}),onHistory:recordPreviewHistory,getContext:sceneContext,manual:()=>!!largeScene?.paperVisible,hold:()=>!!storyPreview,getChoices:previewRoutes,opens:scene=>!!storyPreview&&!storyPreview.direct&&scene.trace.length===1&&ids(sceneContext().roots).includes(Number(scene.talkId)),onRender:scenePlayerRender,onSelect:id=>{S.selected=id;S.activeFolder=Branches.ownedBy(S.branchFolders,id);if(S.activeFolder)S.folderOpen[S.activeFolder]=true;S.coalesce=null;if(!storyPreview){renderChrome();renderList();renderEditor();}},onWarning:m=>toast(m,'note')});
}
function renderPreview() {
  if(stageHidden()){stageStale=true;return;}
  if(S.doc)window.StudentAgePreviewUI?.load();
  if(S.doc&&talk())prepareSceneExpressions(currentStage());
  $('#scene-panel').hidden=!talk();
  if(!S.doc||!talk()){renderInspector();return;}
  if(sceneMode!=='edit'){largeScene?.refreshPortraits();if(!storyPreview)renderInspector();return;}
  if(!sceneSyncing){ensureScene();sceneSyncing=true;try{if(scenePlayer.historyStarted&&scenePlayer.scene?.talkId===S.selected)scenePlayer.refresh();else {const state=currentStage();scenePlayer.select(S.selected,state.trace,state.routeInfo);}}finally{sceneSyncing=false;}}
}
document.addEventListener('click',event=>{
  if(event.target.closest('[data-scene=play]')){if(linePlayback)stopLinePlayback();else playCurrentLine();}
});

function audioData(){return S.doc?.audioCues||{version:1,sfx:{},bgm:[]};}
function audioName(id){const row=S.audios.find(a=>Number(a.id)===Number(id));return row?assetName(row,'audio'):'声音 '+id;}
function audioUrl(id){const row=S.audios.find(a=>Number(a.id)===Number(id));return row&&row.available!==false&&(row.assetPath||row.url)?assetUrl(row.assetPath||row.url):null;}
async function loadAudioCatalog() {
  if(!S.project)return;const projectId=S.project.id;S.audioLoading=true;
  try{const data=await api('/api/audio?projectId='+encodeURIComponent(projectId));if(S.project?.id!==projectId)return;S.audios=data.audios||[];if(storyPreview&&!scenePlayer?.ended&&show?.state!=='cover'||linePlayback)stageAudio?.enter(S.selected,scenePlayer?.trace);}
  finally{if(S.project?.id===projectId){S.audioLoading=false;if(storyPreview&&show?.scene&&show.state!=='cover')stageAudio.enter(show.scene.talkId,show.scene.trace);}}
}
function bgmDraft() {
  const cues=audioData(),stamp=JSON.stringify(cues),group=cues.bgm.find(g=>ids(g.talkIds).includes(S.selected));
  if(!S.bgmDraft||S.bgmDraft.talk!==S.selected||S.bgmDraft.stamp!==stamp){const groupIds=new Set(ids(group?.talkIds)),members=group?visibleIds().filter(id=>groupIds.has(id)):[];S.bgmDraft={talk:S.selected,stamp,groupId:group?.id||null,track:group?Number(group.audioId):0,trackChosen:!!group,start:members[0]??null,end:members.at(-1)??null,loop:group?.loop??true,volume:group?.volume??1,ids:members};}
  return S.bgmDraft;
}
function audioMusicCanReach(target,cues){
 // Read only graph/audio fields in this event. Large segmented dialogue bodies
 // remain on disk; music on another branch is not treated as arriving here.
 const rows=S.doc?.talks;if(!rows)return false;
 const owners=S.doc.talkOwners?.[target]||[],roots=S.event==='all'
  ?(owners.length?owners.flatMap(id=>ids(S.doc.events[id]?.talkId)):currentStage().trace)
  :sceneContext().roots;
 const table=Remote.routingTable(rows),info=Remote.info(rows),types=new Map(S.audios.map(a=>[Number(a.id),Number(a.type)])),music=new Set();
 for(const group of cues.bgm)if(Number(group.audioId)>0)for(const id of ids(group.talkIds))music.add(id);
 for(const [id,audio]of Object.entries(cues.nativeAudio||{}))if(Number(audio)>0)music.add(Number(id));
 const queue=roots.map(id=>[Number(id),false]),seen=new Map();
 for(let index=0;index<queue.length;index++){
  const [id,incoming]=queue[index],row=table[id];if(!row)continue;
  const audio=info?info.read(String(id),'audio'):rows[id]?.audio,effects=(info?info.read(String(id),'effect'):rows[id]?.effect)||[];
  const playing=incoming||music.has(id)||types.get(Number(audio))===1||Array.isArray(effects)&&effects.some(e=>Array.isArray(e)&&Number(e[0])===1163&&[1,2,10,20].includes(Number(e[1])));
  const bit=playing?2:1;if((seen.get(id)||0)&bit)continue;seen.set(id,(seen.get(id)||0)|bit);
  if(id===Number(target)&&playing)return true;
  for(const next of links(row))queue.push([Number(next),playing]);
 }
 return false;
}
function audioNeedsPlugin(talkIds=[S.selected]){
 const cues=audioData();
 return talkIds.some(id=>{
  const group=cues.bgm.find(g=>ids(g.talkIds).includes(Number(id))),effects=cues.sfx[id]||[],legacy=S.audios.find(a=>Number(a.id)===Number(S.doc?.talks[id]?.audio));
  const effectIds=new Set(effects.map(c=>Number(c.audioId)));if(Number(legacy?.type)===2)effectIds.add(Number(legacy.id));
  const music=(group&&Number(group.audioId)>0)||Number(cues.nativeAudio?.[id])||Number(legacy?.type)===1;
  return effectIds.size>1||effectIds.size>0&&(!!music||Number(S.doc?.talks[id]?.audio)===-1||audioMusicCanReach(id,cues))||effects.some(c=>(c.volume??1)!==1)||group&&Number(group.audioId)>0&&(group.loop===false||(group.volume??1)!==1);
 });
}
function warnAudioPlugin(talkIds){if(!window.STUDIO_WORKSHOP_NAV?.pluginEditing?.()&&audioNeedsPlugin(talkIds))toast('同时播放背景音乐和音效等设置需要玩家加入并启用 UP 非官方补丁。','note');}
function addSfx(id) {
  id=Number(id);if(!id||!talk())return;
  mutate('设置本句音效',()=>{preserveLegacyAudio(S.selected,false);const cues=S.doc.audioCues,rows=cues.sfx[S.selected]||[];if(!rows.some(c=>Number(c.audioId)===id))rows.push({audioId:id,volume:1});cues.sfx[S.selected]=rows;if(Number(talk().audio)!==-1)talk().audio=0;});
  warnAudioPlugin();
}
function preserveLegacyAudio(talkId,replacingBgm) {
  const cues=S.doc.audioCues,row=S.doc.talks[talkId],old=S.audios.find(a=>Number(a.id)===Number(row?.audio));
  if(old&&Number(old.type)===2){const list=cues.sfx[talkId]||[];if(!list.some(c=>Number(c.audioId)===Number(old.id)))list.push({audioId:Number(old.id),volume:1});cues.sfx[talkId]=list;}
  if(old&&Number(old.type)===1&&!replacingBgm){cues.nativeAudio=cues.nativeAudio||{};cues.nativeAudio[talkId]=Number(old.id);}
  if(replacingBgm&&cues.nativeAudio)delete cues.nativeAudio[talkId];
}
function applyBgmDraft() {
  const current=bgmDraft();current.trackChosen=true;
  const draft={...current},allowed=new Set(visibleIds()),members=(draft.ids||[]).filter(id=>allowed.has(id));
  if(draft.track===null)return;
  if(draft.rangeInvalid){toast('请填写有效的开始和结束编号，或重新勾选对话。','note');return;}
  if(!members.length&&!draft.groupId){toast('请先选择需要设置背景音乐的对话。','note');return;}
  const covered=new Set(members),previousGroup=audioData().bgm.find(g=>g.id===draft.groupId),shared=ids(previousGroup?.talkIds).some(id=>!allowed.has(id)),groupId=(!shared&&draft.groupId)||'bgm-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,7);
  mutate('设置范围背景音乐',()=>{
    const cues=S.doc.audioCues,previous=cues.bgm.find(g=>g.id===draft.groupId);
    // Clear directives left by the old range, including edits not saved yet.
    for(const id of ids(previous?.talkIds))if(allowed.has(id)&&!covered.has(id)&&S.doc.talks[id]&&Number(S.doc.talks[id].audio)===Number(previous.audioId))S.doc.talks[id].audio=0;
    cues.bgm=cues.bgm.map(g=>({...g,talkIds:ids(g.talkIds).filter(id=>g.id===draft.groupId?!allowed.has(id):!covered.has(id))})).filter(g=>g.talkIds.length);
    if(members.length)cues.bgm.push({id:groupId,audioId:Number(draft.track),talkIds:members,loop:!!draft.loop,volume:Number(draft.volume)});
    // The native exporter writes only entry/change boundaries. Do not leave a
    // replay directive on every line in the live draft or a shortened range.
    for(const id of members)if(S.doc.talks[id]){preserveLegacyAudio(id,true);if(Number(S.doc.talks[id].audio)!==-1)S.doc.talks[id].audio=0;}  // -1: what follows the story, not a piece
    S.bgmDraft={...draft,groupId:members.length?groupId:null,ids:members,stamp:JSON.stringify(cues)};
  });
  warnAudioPlugin(members);
}
async function previewAudio(id) {
  const url=audioUrl(id);if(!url){toast('该声音尚未读取到本地，请刷新声音资源。','note');return;}
  const player=$('#audio-audition');player.pause();player.src=url;player.controls=true;player.hidden=false;player.loop=false;player.volume=1;
  try{await player.play();}catch(error){window.STUDIO_KEEP(error);toast('声音未能播放，请检查素材。','note');}
}
function stopAudition(){const player=$('#audio-audition');player.pause();player.hidden=true;}
let silentBgmPending=false;
async function setSilentBgm(){
  if(!editable()||silentBgmPending)return;
  const projectId=S.project.id,selected=S.selected,event=S.event,draft=clone(bgmDraft());
  if(draft.rangeInvalid||!draft.ids?.length){toast('请先选择需要静音的对话。','note');return;}
  silentBgmPending=true;
  try{
    const result=await api('/api/audio-silence',{projectId,revision:S.revision});
    if(S.project?.id!==projectId)return;
    mergeImportedAssets(result);await loadAudioCatalog();
    if(S.project?.id!==projectId||S.selected!==selected||S.event!==event)return;
    if(JSON.stringify(bgmDraft())!==JSON.stringify(draft)){toast('静音素材已就绪，请按新范围重新选择静音。','note');return;}
    S.bgmDraft={...draft,track:Number(result.id),loop:true,volume:1,stamp:JSON.stringify(audioData())};applyBgmDraft();
  }finally{silentBgmPending=false;}
}

const protagonistGender=()=>StudentAgeScene.protagonistGender(S.doc||{});
const portraitIdentity=id=>StudentAgeScene.portraitIdentity(S.doc||{},id);
const portraitMetadataKey=(id,grade,cloth)=>[S.project?.id,portraitIdentity(id),grade,cloth].join(':');
function setProtagonistGender(value){
 if(!S.doc||![1,2].includes(value)||value===protagonistGender())return;
 stopLinePlayback();scenePlayer?.pause();S.face=0;
 if(S.project?.readOnly){S.doc.protagonistGender=value;invalidateStageMemo();renderPreview();}
 else mutate('设置主角预览性别',()=>{S.doc.protagonistGender=value;});
}
const portraitRequests=new Map(),portraitAvailability=new Map(),scenePortraitRequests=new Set(),scenePortraitStamps=new Map();
function refreshSceneAssets(){
  invalidateStageMemo();
  largeScene?.invalidateAssets();
  // A background cache response must not replace an in-progress movement with its final pose.
  if(sceneMode!=='edit'){largeScene?.refreshPortraits();if(!storyPreview)renderInspector();return;}
  // 上一次画的是静止的画面时没有动作在演，不必问（问一次就要重算一遍样式）
  const animations=largeScene?.drawOptions?.animate&&largeScene.container.getAnimations?.({subtree:true}).filter(a=>a.playState==='running')||[];
  if(animations.length){
    const scene=scenePlayer?.scene;
    Promise.allSettled(animations.map(a=>a.finished)).then(()=>{if(sceneMode==='edit'&&scenePlayer?.scene===scene)renderPreview();});
    renderInspector();return;
  }
  renderPreview();
}
const portraitSizeRequests=new Set(),portraitSizePending=new Set(),portraitSizeAttempts=new Map();
// The service answers from what it has already measured and keeps measuring in the
// background, so an unanswered path is asked again a few times instead of never.
const PORTRAIT_SIZE_ATTEMPTS=12;
function scenePortraitModelPending(role){
 const person=S.doc?.persons[role.id];
 if(!(role.grade===0?person?.l2d:person?.l2d2)?.length)return false;
 const info=portraitAvailability.get(portraitMetadataKey(role.id,role.grade,role.cloth));
 return !info||info.status!=='error'&&!!(info.active||info.available);
}
const sideStages=new Set();
function prepareSceneExpressions(state,doc=S.doc){if(!doc)return;
 const project=S.project?.id,paths=[...new Set(values(state?.roles).filter(r=>r.visible).flatMap(r=>StudentAgeScene.portraitCandidates(doc,r)))].filter(p=>p&&!p.startsWith('portrait-cache/')&&!portraitSizeRequests.has(project+':'+p));
 if(paths.length){
  paths.forEach(p=>{portraitSizeRequests.add(project+':'+p);portraitSizePending.add(project+':'+p);});
  api('/api/portrait-dimensions',{projectId:project,paths}).then(sizes=>{
   if(S.project?.id!==project)return;
   for(const [path,size] of Object.entries(sizes))StudentAgeScene.portraitSizes.set(path,size);
   for(const p of paths){if(sizes[p])continue;const key=project+':'+p,used=(portraitSizeAttempts.get(key)||0)+1;portraitSizeAttempts.set(key,used);if(used<PORTRAIT_SIZE_ATTEMPTS)portraitSizeRequests.delete(key);}
     }).catch(()=>paths.forEach(p=>portraitSizeRequests.delete(project+':'+p))).finally(()=>{
   if(S.project?.id!==project)return;
   paths.forEach(p=>portraitSizePending.delete(project+':'+p));largeScene?.refreshPortraits();for(const v of sideStages)v.refreshPortraits();
  });
 }

 for(const role of values(state?.roles)){
  const person=doc.persons[role.id];if(!role.visible||!(role.grade===0?person?.l2d:person?.l2d2)?.length)continue;
  const project=S.project?.id,gender=role.id===0?protagonistGender():1,metadataKey=portraitMetadataKey(role.id,role.grade,role.cloth),key=metadataKey+':'+role.face;
  if(scenePortraitRequests.has(key))continue;scenePortraitRequests.add(key);let attempts=0;
  const current=()=>S.project?.id===project&&(role.id!==0||gender===protagonistGender());
  async function check(){
   if(!current()){scenePortraitRequests.delete(key);return;}
   if(attempts&&!sideStages.size&&largeScene?.state){const shown=largeScene.state.roles[role.id];if(!shown?.visible||shown.cloth!==role.cloth||shown.grade!==role.grade||shown.face!==role.face){scenePortraitRequests.delete(key);return;}}
   try{
    const result=await api('/api/portraits',{projectId:project,role:role.id,grade:role.grade,cloth:role.cloth,face:role.face,gender});if(!current()){scenePortraitRequests.delete(key);return;}
    const stamp=JSON.stringify([result.available,result.faces,result.sameAsDefault,result.frame,result.status]);portraitAvailability.set(metadataKey,result);
    if(result.frame)StudentAgeScene.portraitFrames.set(`${portraitIdentity(role.id)}-${role.grade}-${role.cloth}`,result.frame);
    if(stamp!==scenePortraitStamps.get(metadataKey)){scenePortraitStamps.set(metadataKey,stamp);refreshSceneAssets();}
    if(result.status==='error'&&largeScene){largeScene.assetWarnings.set(role.id,personName(role.id)+'：'+window.STUDIO_WORDS(result.message,'立绘读取失败').replace(/。$/,'')+'；稍后自动重试。');renderSceneWarnings([...largeScene.assetWarnings.values()]);}
    if(result.active||result.status==='error'){attempts++;setTimeout(check,result.status==='error'?Math.max(3,result.retryAfter||15)*1000:Math.min(4000,1000+250*attempts));}
    else scenePortraitRequests.delete(key);
   }catch{attempts++;if(current())setTimeout(check,Math.min(15000,1000*Math.pow(2,Math.min(attempts,4))));else scenePortraitRequests.delete(key);}
  }check();
 }
}

function prepareOriginalExpressions() {
  const person=S.doc?.persons[S.previewRole];if(!person||!(S.grade===0?person.l2d:person.l2d2)?.length)return;
  const selected=[S.project?.id,S.previewRole,S.grade,S.cloth,S.face,Number(S.previewRole)===0?protagonistGender():1],key=selected.join(':');
  if(portraitRequests.has(key))return;portraitRequests.set(key,true);
  let attempts=0,previous='';
  async function check(){
    if(selected.join(':')!==[S.project?.id,S.previewRole,S.grade,S.cloth,S.face,Number(S.previewRole)===0?protagonistGender():1].join(':')){portraitRequests.delete(key);return;}
    try{
      const result=await api('/api/portraits',{projectId:selected[0],role:Number(selected[1]),grade:selected[2],cloth:selected[3],face:selected[4],gender:selected[5]});
      if(selected.join(':')!==[S.project?.id,S.previewRole,S.grade,S.cloth,S.face,Number(S.previewRole)===0?protagonistGender():1].join(':')){portraitRequests.delete(key);return;}
      const available=result.available||[],stamp=JSON.stringify([available,result.active,result.faces,result.sameAsDefault,result.frame]);portraitAvailability.set(portraitMetadataKey(Number(selected[1]),selected[2],selected[3]),result);if(result.frame)StudentAgeScene.portraitFrames.set(`${portraitIdentity(Number(selected[1]))}-${selected[2]}-${selected[3]}`,result.frame);
      if(previous!==stamp){previous=stamp;refreshSceneAssets();}
      if(available.includes(S.face)&&!result.active)return;
      if(result.active)setTimeout(check,Math.min(4000,1000+250*attempts++));else portraitRequests.delete(key);
    }catch{portraitRequests.delete(key);}
  }
  check();
}
function renderInspector() {
  for(const button of $$('[data-action=set-grade]'))button.setAttribute('aria-pressed',String(Number(button.dataset.value)===S.grade));
  for(const button of $$('[data-action=set-protagonist-gender]'))button.setAttribute('aria-pressed',String(Number(button.dataset.value)===protagonistGender()));
  if(!S.doc||stageHidden())return;prepareOriginalExpressions();if(talk()&&!storyPreview)window.DeskStory.render();
}
function updatePreviewText() {
  const t=talk();if(!t)return;const name=speaker(t),content=t.content||'',scene=scenePlayer?.scene,turned=scene?.talkId===S.selected&&!String(scene.content||'').trim()!==!content.trim();
  for(const state of [largeScene?.state,scenePlayer?.scene])if(state?.talkId===S.selected){state.content=content;state.speaker=name;}
  if(turned&&!storyPreview&&!stageHidden())window.DeskStory?.render();
  for(const node of $$('#large-scene .scene-speaker-name strong,.preview-caption strong'))node.textContent=name;
  for(const node of $$('.preview-caption p'))node.textContent=content||'输入对话内容';
  for(const node of $$('#line-text,#scene-dialogue-content'))if(node!==document.activeElement&&node.value!==content)node.value=content;
}
function updateTalkTextCard(speakerChanged=false){
  // Text is already in the live row. Search across the entire mod only after a pause.
  if(S.search){clearTimeout(textSearchTimer);textSearchTimer=setTimeout(renderList,600);}
  const card=$('#talk-list .talk-card[data-id="'+S.selected+'"]');if(!card)return;const t=talk(),name=speaker(t);
  card.querySelector('.talk-snippet').textContent=t.content||blankText(t);if(speakerChanged)card.querySelector('strong').innerHTML=StudentAgeRecordLabels.html(t.id,name);
}


const actions={
  'create-project':()=>window.STUDIO_NAV.action('create'),'copy-project':()=>window.STUDIO_NAV.action('copy'),
  'talk-page':b=>{S.listStart=Number(b.dataset.start);renderList();$('#talk-list').scrollTop=0;},
  'select-talk':b=>selectTalk(b.dataset.id),'write-first':()=>{window.Desk.fold.set('stage.list',false);$('#write-text').focus();},'add-talk':()=>addTalk(false),'duplicate-talk':()=>addTalk(true),'delete-talk':()=>storySelection.active?storySelection.remove():deleteTalk(),'move-up':()=>moveTalk(-1),'move-down':()=>moveTalk(1),
  'toggle-folder':b=>toggleFolder(b.dataset.folderKey),'folder-add':b=>addFolderTalk(b.dataset.folderKey),
  'preview-story':openStoryPreview,'actor-action':b=>window.DeskStory.action(b),
  'event-list':()=>externalSession?window.STUDIO_NAV.openPage(externalSession.from||'external-dialogues'):window.STUDIO_OPEN_EVENTS(),
  'pick-person':()=>pickScenePerson(),'pick-background':()=>openAssetPicker('background',{intent:'background'}),'add-cg':()=>openAssetPicker('cg',{intent:'add-cg'}),'screen-effect':b=>window.DeskStory.screen(b),
  'set-protagonist-gender':b=>setProtagonistGender(Number(b.dataset.value)),'set-grade':b=>setEventGrade(b.dataset.value)
};
document.addEventListener('click',event=>{
  const button=event.target.closest('[data-action]');if(!button||button.disabled)return;
  const action=actions[button.dataset.action];if(action)Promise.resolve().then(()=>action(button)).catch(fail);
});
let talkDrag=null;
/* 剧本里的右键菜单：对话、选项分支 */
document.addEventListener('contextmenu',event=>{
 const title=event.target.closest('#talk-list .branch-folder-title'),card=title?null:event.target.closest('#talk-list .talk-card');if(!title&&!card)return;event.preventDefault();if(S.project?.readOnly)return;
 const at={x:event.clientX,y:event.clientY},{menu}=window.Desk;
 if(title){
  const key=title.dataset.folderKey,conditional=!!title.closest('.conditional-folder'),legacy=key.endsWith(':legacy'),f=S.branchFolders[key];
  menu(at,[conditional&&(f||legacy)?{label:'触发条件',icon:'switch',run:()=>f?openConditionSettings('talks',f.routerId,'check','分支'+f.branchId+' · 触发条件'):openConditionSettings('talks',Number(key.split(':')[0]),'check','本句分支判定')}:null,legacy?null:{label:'添加对话',icon:'plus',run:()=>addFolderTalk(key)},conditional?null:{label:'润色本项',icon:'spark',run:()=>window.DeskStory.polish('option',[Number(key.split(':')[1])])},'-',{label:conditional?'删除分支':'删除选项分支',icon:'trash',danger:true,run:()=>deleteFolder(key)}]);return;
 }
 selectTalk(card.dataset.id);const id=Number(S.selected);
 menu(at,[{label:'添加选项',icon:'branch',run:addOptionWithSettings},{label:'添加条件分支',icon:'switch',run:addConditionalBranch},{label:'设置去向',icon:'jump',run:()=>openJumpPicker(id)},{label:'创建副本',icon:'copy',run:()=>addTalk(true)},{label:'润色本句',icon:'spark',run:()=>window.DeskStory.polish('line')},'-',renumberableEvent()?null:{label:'修改编号',icon:'edit',run:()=>askTalkId(id)},S.pinned.talks.has(id)?{label:'恢复自动编号',icon:'undo',run:()=>unpinId('talks',id)}:null,{label:'删除对话',icon:'trash',danger:true,run:()=>deleteTalk()}]);
});
document.addEventListener('input',e=>{if(e.target.matches('[data-speaker-name]'))setSpeakerName(e.target.value);});
function clearTalkDrop(){document.querySelectorAll('.talk-drop-before,.talk-drop-after,.talk-drop-folder').forEach(n=>n.classList.remove('talk-drop-before','talk-drop-after','talk-drop-folder'));}
document.addEventListener('dragstart',e=>{const card=e.target.closest('#talk-list .talk-card');if(!card||S.project?.readOnly)return;talkDrag=Number(card.dataset.id);e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain',String(talkDrag));card.classList.add('talk-dragging');});
document.addEventListener('dragover',e=>{
 if(talkDrag===null)return;const card=e.target.closest('#talk-list .talk-card'),folder=e.target.closest('#talk-list .branch-folder-title');clearTalkDrop();if(folder){if(!folder.dataset.folderKey.endsWith(':legacy')){e.preventDefault();e.dataTransfer.dropEffect='move';folder.classList.add('talk-drop-folder');}return;}if(!card||Number(card.dataset.id)===talkDrag)return;e.preventDefault();e.dataTransfer.dropEffect='move';const rect=card.getBoundingClientRect();card.classList.add(e.clientY>rect.top+rect.height/2?'talk-drop-after':'talk-drop-before');
 const list=$('#talk-list'),bounds=list.getBoundingClientRect();if(e.clientY<bounds.top+45)list.scrollTop-=18;else if(e.clientY>bounds.bottom-45)list.scrollTop+=18;
});
document.addEventListener('drop',e=>{if(talkDrag===null)return;e.preventDefault();const card=e.target.closest('#talk-list .talk-card'),folder=e.target.closest('#talk-list .branch-folder-title'),source=talkDrag;talkDrag=null;const after=card?.classList.contains('talk-drop-after');clearTalkDrop();try{if(folder&&!folder.dataset.folderKey.endsWith(':legacy'))moveTalkToFolder(source,folder.dataset.folderKey);else if(card)reorderTalk(source,Number(card.dataset.id),after);}catch(error){fail(error);}});
document.addEventListener('dragend',()=>{talkDrag=null;clearTalkDrop();document.querySelectorAll('.talk-dragging').forEach(n=>n.classList.remove('talk-dragging'));});
document.addEventListener('input',event=>{
  const e=event.target;
  if(e.id==='talk-search'){S.search=e.value;S.listStart=0;S.listAnchor=S.selected;renderList();return;}
  if(e.dataset.edit&&e.tagName!=='SELECT'&&talk()){
    // 空白的一句写上文字后才算剧情的一部分：前一句的结束标记随之移到最后一句，否则游戏会停在前一句
    if(!editable())return;const ends=e.dataset.edit==='content'&&!Remote.hasText(talk())?currentEndings():null;history('编辑对话文字','text:'+S.selected+':'+e.dataset.edit);talk()[e.dataset.edit]=e.value;if(ends&&Remote.hasText(talk()))carryEndings(ends);updateTextDirty();updateTalkTextCard(e.dataset.edit!=='content');updatePreviewText();if(e.dataset.edit==='content'){const count=$('#character-count');if(count)count.textContent=e.value.length+' 字';}return;
  }
});
document.addEventListener('change',event=>{
  const e=event.target;
  if(e.id==='talk-action-codes'){
    if(!editable()||Number(e.dataset.talkId)!==S.selected)return;
    const text=e.value.trim();let rows;
    try{rows=text?text.split(/[;；\r\n]+/).filter(row=>row.trim()).map(row=>row.split(/[,，]/).map(value=>{const v=value.trim();if(!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(v)||!Number.isFinite(Number(v)))throw Error('动作指令应为数字；用逗号分隔参数、分号分隔多条指令。原动作已保留。');return Number(v);})):[];}
    catch(error){S.codesDraft={id:S.selected,text:e.value};fail(error);return;}   // 写错的内容留在框里，改对之后再生效
    S.codesDraft=null;
    if(JSON.stringify(rows)!==JSON.stringify(talk().roles||[])){mutate('编辑动作指令',()=>talk().roles=rows,null,false);renderPreview();renderInspector();}return;
  }S.coalesce=null;
});
document.addEventListener('focusout',event=>{if(event.target.matches('input,textarea')){S.coalesce=null;delete event.target.dataset.typed;}});
document.addEventListener('input',event=>{if(event.target.matches('#scene-dialogue-content,#line-text,#write-text'))event.target.dataset.typed='1';},true);
document.addEventListener('keydown',event=>{
  if(event.target.closest('#json-editor'))return;
  if(storyPreview){if((event.metaKey||event.ctrlKey)&&!event.altKey&&!event.shiftKey&&event.key.toLowerCase()==='s'){event.preventDefault();save().catch(fail);}return;}
  if(window.STUDIO_WORKSHOP_NAV?.isOpen?.())return;   // 页面淡出的那一小会儿，按键已经归剧本
  const command=event.metaKey||event.ctrlKey,key=event.key.toLowerCase(),editing=event.target.matches('input,textarea,[contenteditable=true]')&&!(command&&window.Desk.unused(event.target));
  if(event.target.closest('#large-scene')&&!editing&&!event.target.closest('button,select,[role=combobox]')){
    if(key===' '){event.preventDefault();$('[data-scene="play"]').click();return;}
  }
  if(command&&key==='s'){event.preventDefault();save().catch(fail);return;}
  if(command&&key==='f'){event.preventDefault();$('#talk-search').focus();$('#talk-search').select();return;}
  const untouched=event.target.matches('#scene-dialogue-content,#line-text,#write-text')&&!event.target.dataset.typed;
  if(command&&key==='z'&&(!editing||untouched)){event.preventDefault();window.Desk.save.step(!event.shiftKey).catch(fail);return;}   // 细纲、剧情线等另有记录，与按钮一样退回最近的一步
  if(command&&key==='y'&&(!editing||untouched)){event.preventDefault();window.Desk.save.step(false).catch(fail);return;}
  if(!editing&&!document.querySelector('dialog[open]')&&(key==='delete'||key==='backspace')&&talk()){if(event.target.closest('#large-scene')&&S.previewRole!==null){event.preventDefault();removeStageRole(S.previewRole);}else if(storySelection.active){event.preventDefault();storySelection.remove();}else if(event.target.closest('#talk-list .talk-card')){event.preventDefault();deleteTalk();$('#talk-list .talk-card.selected')?.focus({preventScroll:true});toast('已删除本句，可以撤销。');}}
});
// 离开网页时的提示由浏览器按系统的语言显示，编辑器改不了它的文字。自行重新载入之前先写好草稿，不触发这个提示
let reloading=false;window.STUDIO_RELOAD=async()=>{await window.Desk.save?.flush().catch(()=>{});reloading=!window.Desk.save?.draftBad;location.reload();};
window.addEventListener('beforeunload',event=>{if(S.dirty&&!reloading){event.preventDefault();event.returnValue='当前模组存在未保存的修改。';}});
// 剧情文档的内部入口：事件页和右侧设置用同一套“表|编号|字段”读写，撤销、归属、改号都仍走这里。
/* 去向可以按主角性别分成两条：[男, 女]。只改其中一条，另一条保留 */
function aimed(old,value,sex=0){const list=ids(old),v=Number(value)||0;if(list.length<2)return v?[v]:[];const next=list.slice();next[sex]=v;return next.some(x=>x>0)?next[0]===next[1]?[next[0]]:next:[];}
window.STUDIO_DOC={S,Remote,Timeline,Branches,idMapper,deadEnd,eventRoots,links,sameValue,values,ids,firstRound,mutate,history,updateTextDirty,undo,redo,save,editable,render,talk,talkText,speaker,personName,deleteEvents,normalizeTalk,renameEvent,configurePhone,phoneHome,exportAllStories,graphOrder,openStoryPreview:()=>{if(enteredAt&&enteredAt!==S.selected&&S.doc.talks[enteredAt])selectTalk(enteredAt);return openStoryPreview();},shownWith,
 visibleIds,inOrder,selectTalk,addTalk,layWritten,writeCast,openSpeakerPicker,setSpeakerName,setSpeakers(list){mutate('设置说话人',()=>{const t=talk();t.roleIds=list;t.roleName='';if(list.length)S.previewRole=list[0];});},currentStage:(...v)=>currentStage(...v),presentRoles,selectStageRole,initialEntry,setInitialPosition,pickScenePerson,
 addOption,addFolderTalk,addFailureTalk,deleteOption,deleteFolder,addConditionalBranch,setFolderContinuation,
 audioData,audioName,previewAudio,bgmDraft,applyBgmDraft,setSilentBgm,openAssetPicker,setTalkVideo,openVideoLibrary,showHistoryExport,showDialogueImport,audioNeedsPlugin,
 /* 只列人物当前服装实际拥有的表情；画好的带上缩略图 */
 faces(id){const person=S.doc.persons[id],metadata=portraitAvailability.get(portraitMetadataKey(id,S.grade,S.cloth)),ready=new Set(metadata?.available||[]);return StudentAgeExpressions.choices({person,faces:S.doc.faces,roleId:id,grade:S.grade,cloth:S.cloth,metadata}).map(f=>({...f,path:f.path||(ready.has(f.id)?'portrait-cache/'+portraitIdentity(id)+'-'+S.grade+'-'+S.cloth+'-'+f.id+'.png':null)}));},
 facesBusy(id){const person=S.doc.persons[id],metadata=portraitAvailability.get(portraitMetadataKey(id,S.grade,S.cloth));return !!(S.grade===0?person?.l2d:person?.l2d2)?.length&&(!metadata||!!metadata.active);},
 outfits,outfitName,
 setFace(face){S.face=Number(face);S.previewCG=false;if(S.project?.readOnly)renderInspector();else applyExpression();},setCloth(cloth){S.cloth=Number(cloth);if(S.project?.readOnly){renderInspector();return;}mutate('更换服装',()=>{if(cloth<0){const row=talk();row.roles=(row.roles||[]).filter(r=>!(Number(r[0])===Number(S.previewRole)&&Number(r[1])===3006));}else setRoleCommand(talk(),Number(S.previewRole),3006,[Number(cloth)]);});},
 liveText(table,id,path){if(table==='TalkCfg'&&Number(id)===Number(S.selected)){updateTalkTextCard(path!=='content');updatePreviewText();}else if(table==='OptionCfg'&&path==='content')updateOptionTextCard(Number(id),S.doc.options[id].content);},
 setOptionTarget(oid,field,value,sex=0){mutate('设置选项去向',()=>{const o=S.doc.options[oid];o[field]=aimed(o[field],value,sex);if(field==='talkId'){o.nextEvtId=0;const go=Branches.queuedEvent(o);if(go)Branches.queueEvent(o,go,false);}if(field==='talkId')for(const f of Object.values(S.branchFolders))if(Number(f.optionId)===Number(oid)&&!f.talkIds?.length)f.continuation=value?{kind:'talk',talkId:Number(value)}:{kind:'end'};});},
 setNext(field,value,sex=0){mutate('设置下一句',()=>{const t=talk();t[field]=aimed(t[field],value,sex);if(field==='nextTalk'){if(value)t.option=Branches.choices(t);const go=Branches.queuedEvent(t);if(go)Branches.queueEvent(t,go,false);}const folder=S.branchFolders[Branches.ownedBy(S.branchFolders,t.id)];if(field==='nextTalk'&&folder&&ids(folder.talkIds).at(-1)===t.id)folder.continuation=value?{kind:'talk',talkId:Number(value)}:{kind:'end'};});},
 /* 本句或选项结束后接着播放另一个事件 */
 setLineEvent(id){mutate('设置接续事件',()=>{const t=talk();window.Desk.events.asFollower(id,S.event);t.nextTalk=[];t.option=[Branches.ending(t)||1];Branches.queueEvent(t,id);const folder=S.branchFolders[Branches.ownedBy(S.branchFolders,t.id)];if(folder&&ids(folder.talkIds).at(-1)===t.id)folder.continuation={kind:'event',eventId:Number(id)};});},
 setOptionEvent(oid,id){mutate('设置接续事件',()=>{const o=S.doc.options[oid];window.Desk.events.asFollower(id,S.event,oid);o.talkId=[];o.nextEvtId=0;Branches.queueEvent(o,id);for(const f of Object.values(S.branchFolders))if(Number(f.optionId)===Number(oid)&&!f.talkIds?.length)f.continuation={kind:'event',eventId:Number(id)};});},
 setEnding(v){mutate('设置结束时的亲密度',()=>{const t=talk();t.option=[...Branches.choices(t),Number(v)];});},
 warnings(){const t=talk(),blank=t&&!Remote.hasText(t);return [...new Set([...(blank?['本句没有文字，播放时将直接跳过，'+(Branches.choices(t).length?'选项不会显示。':'背景、登场与屏幕效果均不执行。')]:[]),...(scenePlayer?.scene?.warnings||[]).filter(w=>!w.startsWith('本句没有文字')),...(S.assetWarnings||[])])];}};
window.STUDIO_CURRENT_PROJECT=()=>S.project?.id||null;
window.STUDIO_BACKUP_PROJECT=async()=>{if(!editable())throw Error('请先打开可编辑的本地模组。');const result=await api('/api/backup',{projectId:S.project.id,kind:'manual',requestId:crypto.randomUUID()});toast(result.warning||'手动备份已完成，可在工坊设置中查看备份文件夹。',result.warning?'note':undefined);return result;};
window.STUDIO_PROJECTS=()=>S.projects;
window.STUDIO_REFRESH_PROJECTS=()=>refreshProjects();
window.STUDIO_NEW_PROJECT=copy=>newProject(!!copy);
window.STUDIO_PAUSE_PREVIEW=()=>{stopLinePlayback();closeStoryPreview();scenePlayer?.pause();stageAudio?.stop();stopAudition();};
async function selectProjectHome(id,keepSource=false){
 const project=availableProject(id);if(!project)throw Error('模组已不在列表中，请刷新。');
 if(!keepSource)window.STUDIO_ORIGINAL_SOURCE.set(null);
 window.STUDIO_PAUSE_PREVIEW?.();scenePlayer?.dispose();scenePlayer=null;
 ++projectLoadSequence;StudentAgeScene.portraitSizes.clear();portraitSizeRequests.clear();portraitSizePending.clear();portraitSizeAttempts.clear();reconcileStoryClaims();S.project=project;S.doc=null;reconcileStoryClaims();S.localIds={};S.deferredProject=true;S.selected=null;S.event='all';S.revision=null;S.undo=[];S.redo=[];S.saved='';S.savedOwners=null;ownersSnapshotRef=null;ownersSnapshotDelta=null;S.order=[];S.premises={};S.branchFolders={};S.conditionsLoading=false;
 localStorage.setItem('studentAgeStudio.project',String(id));renderProjects();renderChrome();
 S.dirty=false;await window.STUDIO_OPEN_WORKSHOP();window.dispatchEvent(new CustomEvent('studio-project-ready'));return true;
}
window.STUDIO_SELECT_PROJECT=selectProjectHome;
window.STUDIO_SET_ORIGINAL_MODE=async value=>{
 const id=S.project?.id;if(!id||!isLocalProject(availableProject(id)))throw Error('请先选择可编辑的本地模组。');
 const before=window.STUDIO_ORIGINAL_MODE();window.STUDIO_ORIGINAL_SOURCE.set(value?id:null);
 try{await selectProjectHome(id,true);}catch(error){window.STUDIO_ORIGINAL_SOURCE.set(before?id:null);await selectProjectHome(id,true);throw error;}
};
window.STUDIO_OPEN_EVENTS=()=>{if(!S.project)return false;window.STUDIO_PAUSE_PREVIEW();window.STUDIO_EVENTS.open();return true;};
window.STUDIO_SELECT_TALK=id=>{if(S.doc?.talks[id])selectTalk(id);};
// 从检查结果、条件引用直接跳到某一句
window.STUDIO_OPEN_TALK=async(table,id,options={})=>{window.STUDIO_LEAVE_DIALOGUE();await window.STUDIO_REFRESH_CURRENT_PROJECT(true);let talkId=Number(id);if(table==='OptionCfg')talkId=Number(IndexedTalks.keysWithField(S.doc.talks,'option').find(t=>ids(S.doc.talks[t].option).includes(Number(id)))||0);const owner=values(S.doc.events).find(e=>shownWith(e.id).has(talkId))||values(S.doc.events).find(e=>ids(e.talkId).includes(talkId));if(!owner)return window.STUDIO_ENTER_DIALOGUE(talkId,options);await window.STUDIO_ENTER_EVENT(owner.id);if(S.doc.talks[talkId])selectTalk(talkId);await window.STUDIO_SHOW_STAGE();};
window.STUDIO_OVERRIDE_ORIGINAL_EVENT=async id=>{
 if(!editable())throw Error('请先打开可编辑的本地模组。');const projectId=S.project.id;
 if(!await save())return false;
 if(S.project?.id!==projectId)throw Error('模组已切换，请重新选择。');
 await api('/api/restore-original-event',{projectId,revision:S.revision,eventId:id});
 await loadProject(projectId,true);
 window.STUDIO_EVENTS?.refresh();return true;
};
window.STUDIO_RESTORE_ORIGINAL_EVENT=async id=>{
 if(!editable())throw Error('请先打开可编辑的本地模组。');const projectId=S.project.id;
 const data=await api('/api/table?'+new URLSearchParams({projectId,name:'EvtCfg'}));
 if(S.project?.id!==projectId||!data.referenceRows?.[id])throw Error('原版事件已变化，请重新选择。');
 // 只属于这个事件的对话和选项一起恢复：原版有的去掉修改，原版没有的是作者加进来的，一并移除。与其他已修改事件共用的保留
 const lines=[...shownWith(id)].filter(t=>S.doc.talks[t]&&ids(S.doc.talkOwners?.[t]).every(e=>Number(e)===Number(id)||!S.doc.events[e])),mine=new Set(lines.map(Number)),options=[...new Set(lines.flatMap(t=>Branches.choices(S.doc.talks[t])))].filter(o=>S.doc.options[o]&&!talkOptionLists().some(([t,list])=>!mine.has(Number(t))&&list.includes(o)));
 // 这次或以前删掉的原版句子也要回来，它们已经不在剧本里
 const cut=[...new Set([...S.deleted,...S.buried||[]].map(Number))].filter(t=>Math.floor(t/1000)===Number(id)&&!mine.has(t)&&!S.doc.talks[t]);
 const kept=new Set((S.localIds?.talks||[]).map(Number));if(sameValue(S.doc.events[id],data.referenceRows[id])&&!lines.some(t=>kept.has(Number(t)))&&!cut.length)return 'same';
 const native=new Set((await api('/api/story/native',{projectId,talks:[...lines,...cut],options:[]})).talks.map(Number));if(S.project?.id!==projectId)return false;
 mutate('恢复原版',()=>{
  const owners={...S.doc.talkOwners};for(const t of mine){delete S.doc.talks[t];delete owners[t];delete S.doc.audioCues.sfx?.[t];delete S.doc.audioCues.nativeAudio?.[t];if(!S.deleted.includes(t))S.deleted.push(t);S.replacements[t]=native.has(t)?'native':[];}for(const t of cut)if(native.has(t))S.replacements[t]='native';S.doc.talkOwners=owners;for(const o of options)delete S.doc.options[o];
  for(const [k,f]of Object.entries(S.branchFolders))if(mine.has(Number(f.parentTalkId)))delete S.branchFolders[k];S.doc.audioCues.bgm=S.doc.audioCues.bgm.map(g=>({...g,talkIds:ids(g.talkIds).filter(t=>!mine.has(t))})).filter(g=>g.talkIds.length);S.order=S.order.filter(t=>!mine.has(t));
  delete S.doc.events[id];delete S.doc.eventGrades?.[id];if(Number(S.event)===Number(id)){S.event=values(S.doc.events)[0]?.id||'all';S.selected=null;S.activeFolder=null;}
 });
 window.STUDIO_EVENTS?.refresh();return true;
};
window.STUDIO_ENTER_EVENT=async id=>{await ensureOriginalDialogue(id);return enterEvent(id);};
window.STUDIO_SAVE_EVENT_CHANGES=async()=>{const result=await save();window.STUDIO_EVENTS?.refresh();return result;};
window.STUDIO_DEFER_PROJECT_REFRESH=()=>{if(S.project)S.projectRefreshPending=true;};
window.STUDIO_REFRESH_CURRENT_PROJECT=async(force=false,quiet=false)=>{
 if(externalSession||!S.project||S.deferredProject&&!force)return;
 const id=S.project.id;
 if(S.doc&&!S.deferredProject){const generation=Remote.stats(S.doc.talks)?.generation||'',asked=S.revision,current=await api('/api/project-revision?'+new URLSearchParams({id,generation,revision:asked}));if(S.project?.id!==id)return;if(S.revision===asked&&(current.unchangedStory||!generation&&current.revision===asked)){S.revision=current.revision;Remote.advance(S.doc.talks,current.revision);S.projectRefreshPending=false;return;}await rebaseStory();S.projectRefreshPending=false;return;}
 await loadProject(id,!S.deferredProject,quiet);S.projectRefreshPending=false;
};
window.STUDIO_REUSE_CONTEXT=()=>({project:S.project,revision:(S.deferredProject?window.STUDIO_WORKSHOP_NAV?.assetContext?.(S.project?.id)?.revision:S.revision)??S.revision,selected:S.selected,previewRole:S.previewRole,grade:S.grade,cloth:S.cloth,face:S.face});
window.STUDIO_PREPARE_ASSET_REUSE=async()=>{
 if(!editable())return null;
 const docs=[S.doc,...S.undo.map(v=>v.doc),...S.redo.map(v=>v.doc)],reserved=new Set();
 for(const doc of docs)for(const key of MAPS)for(const id of Object.keys(doc?.[key]||{})){const n=Number(id);if(Number.isInteger(n)&&n>=0){reserved.add(n);if(key==='faces')reserved.add(Math.floor(n/1000));}}
 return {...window.STUDIO_REUSE_CONTEXT(),reservedIds:[...reserved],reservedCgIds:[...new Set(docs.flatMap(doc=>Object.keys(doc?.cgs||{})).map(Number).filter(id=>id>0))]};
};
function mergeImportedAssets(result){
 if(result.projectId&&result.projectId!==S.project?.id||!S.doc)return;
 if(!result.importDelta)return;
 const aliases={PersonCfg:'persons',ModFaceCfg:'faces',BgCfg:'backgrounds',CGCfg:'cgs',PaperCfg:'papers',ItemCfg:'items',BookCfg:'books'};
 const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const plans=[];
 function plan(doc,saved=false){if(!doc)return;const edits=[];for(const [table,delta] of Object.entries(result.importDelta)){
   const key=aliases[table];if(!key)continue;
   for(const [id,row]of Object.entries(delta.after||{})){
    const before=delta.before?.[id],draft=doc[key]?.[id];
    if(before==null&&draft&&!same(draft,row)&&!saved)continue;
    let merged=clone(row);
    if(!saved&&draft&&before){merged=clone(draft);for(const [field,value]of Object.entries(row))if(!same(value,before[field])&&(same(draft[field],before[field])||!Object.hasOwn(draft,field)))merged[field]=clone(value);}
    // Preserve a deliberately deleted draft row; saved state still learns the import.
    if(!saved&&before&&!draft)continue;
    edits.push({key,id,row:merged});
   }
  }plans.push({doc,edits});}
 const saved=S.saved?IndexedTalks.parse(S.saved):null;
 plan(S.doc);for(const entry of [...S.undo,...S.redo])plan(entry.doc);if(saved)plan(saved[0],true);
 for(const {doc,edits}of plans)for(const {key,id,row}of edits){doc[key]??={};doc[key][id]=row;}
 if(saved)S.saved=IndexedTalks.stringify(saved);
 for(const [table,delta]of Object.entries(result.importDelta)){
  const key=aliases[table];if(key)S.localIds[key]=[...new Set([...(S.localIds[key]||[]),...Object.keys(delta.after).map(Number)])];
 }
 updateDirty();
}
if(window.webkit?.messageHandlers?.studioAssetFolder){
  const requests=new Map();
  window.STUDIO_CHOOSE_ASSET_FOLDER=kind=>new Promise((resolve,reject)=>{
    if(!['portrait','background','cg','audio','social','avatar','video','mods','game','cache',...(window.STUDIO_NATIVE_CAPABILITIES?.moreFolders?['item','backup','comfyui']:[])].includes(kind)){reject(Error('未知文件夹类型。'));return;}
    const id=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);requests.set(id,resolve);
    // Lightweight updates also run in older Mac hosts whose picker lacks video.
    const nativeKind=kind==='video'&&window.STUDIO_NATIVE_CAPABILITIES?.videoFolder!==true?'audio':kind;
    window.webkit.messageHandlers.studioAssetFolder.postMessage({id,kind:nativeKind});
  });
  window.STUDIO_ASSET_FOLDER_CHOSEN=({id,path})=>{const resolve=requests.get(id);if(resolve){requests.delete(id);resolve(typeof path==='string'?path:null);}};
}
window.STUDIO_PICKER_CONTEXT=()=>({...window.STUDIO_REUSE_CONTEXT(),doc:S.doc,localIds:S.localIds,event:S.event,folderKey:S.activeFolder});
function openAssetPicker(kind,options={}) {
  if(!editable())return;
  if(options.intent==='add-cg'&&!externalSession&&!S.doc?.events[S.event]){toast('请先选择事件，再添加 CG。','note');return;}
  if(options.intent!=='add-cg'&&!talk()){toast('请先添加或选择一句对话。','note');return;}
  return window.STUDIO_ASSET_PICKER.open(kind,{...(kind==='background'&&!callHere()?{selectDialogues:selectBackgroundDialogues}:{}),...options,selected:S.selected,event:S.event,folderKey:options.folderKey??S.activeFolder});
}
/* 一次给多句换背景：先选句子，再回到素材窗选背景 */
async function selectBackgroundDialogues(previous=[]){
 const D=window.Desk,scope=externalSession?externalScope():(shown=>S.order.filter(id=>shown.has(id)))(shownWith(S.event)),hidden=Timeline.internals(S.branchFolders),all=scope.filter(id=>!hidden.has(id)&&S.doc.talks[id]),chosen=new Set(previous.filter(id=>all.includes(id)));if(!all.length)return null;
 let shown=0,busy=false,last=0;const w=D.win({title:'选择更换背景的对话',cls:'dlg-lines',tools:'<button type="button" class="quiet" data-all>全选</button><button type="button" class="quiet" data-none>清空</button>',note:' ',buttons:[{label:'取消'},{label:'选择背景',primary:true,run:()=>[...chosen]}]}),go=w.d.querySelector('.w-ft .primary');
 const draw=()=>{D.morph(w.body,all.slice(0,shown).map((id,i)=>{const t=S.doc.talks[id];return `<button type="button" class="dl-r${chosen.has(id)?' on':''}" data-id="${id}" data-key="${id}" aria-pressed="${chosen.has(id)}"><i>${chosen.has(id)?D.ico('check'):''}</i><small class="num">${i+1}</small><b>${h(speaker(t))}</b><span>${h(talkText(t)||'空白对话')}</span></button>`;}).join('')+(shown<all.length?'<div class="dl-end" data-key="end"><i class="spinner"></i></div>':''));w.say(chosen.size?`已选 ${chosen.size} 句，共 ${all.length} 句`:`共 ${all.length} 句，按住 Shift 可连续选择。`);go.disabled=!chosen.size;const end=w.body.querySelector('.dl-end');if(end)watch.observe(end);};
 const more=async()=>{if(busy||shown>=all.length)return;busy=true;const next=all.slice(shown,shown+120);try{await Remote.ensure(S.doc.talks,next);if(w.d.isConnected){shown+=next.length;draw();}}catch(error){w.say(window.STUDIO_TELL(error),true);}finally{busy=false;}},watch=new IntersectionObserver(hits=>{if(hits.some(x=>x.isIntersecting))void more();},{root:w.body,rootMargin:'300px'});
 w.body.onclick=e=>{const id=Number(e.target.closest('[data-id]')?.dataset.id);if(!id)return;const on=!chosen.has(id),i=all.indexOf(id),from=e.shiftKey?last:i;for(const x of all.slice(Math.min(i,from),Math.max(i,from)+1))on?chosen.add(x):chosen.delete(x);last=i;draw();};
 w.d.querySelector('[data-all]').onclick=()=>{for(const id of all)chosen.add(id);draw();};w.d.querySelector('[data-none]').onclick=()=>{chosen.clear();draw();};
 await more();const picked=await w.done;watch.disconnect();return Array.isArray(picked)?picked:null;
}
async function pickScenePerson(){
 if(!editable()||!talk())return;
 const selected=S.selected,projectId=S.project.id,here=presentRoles().map(r=>Number(r.id));
 const picked=await window.Desk.pickRecord(window.Desk.docStore(S.project),'PersonCfg',{title:'选择登场人物',value:[],many:true,allowZero:true,filter:r=>!S.goalImageIds?.includes(String(r.id))&&!here.includes(Number(r.id))});
 if(!picked?.length||S.project?.id!==projectId||S.selected!==selected)return;
 for(const id of picked)if(S.doc.persons[id]){enterSceneRole(id);syncFaceFromTalk();}
}
window.STUDIO_USE_PICKED_ASSET=async(result,options={})=>{
  if(!S.project||String(S.project.id)!==String(result.projectId))throw Error('当前模组已切换。素材已导入原模组时，可在原模组的自添加目录中找到。');
  if(options.intent==='library'){if(result.imported)mergeImportedAssets(result);return true;}
  if(options.selected!==undefined&&S.selected!==options.selected)throw Error('当前对话已变化，请重新选择素材。');
  const selected=S.selected,event=S.event,folder=options.folderKey??S.activeFolder,
    pendingBgm=result.kind==='audio'&&Number(options.audioType||result.row?.type)===1?clone(bgmDraft()):null;
  if(result.imported)mergeImportedAssets(result);
  // Merge only committed resource rows; insertion remains part of the draft.
  S.selected=selected;S.event=event;S.activeFolder=folder&&S.branchFolders[folder]?folder:null;
  if(pendingBgm)S.bgmDraft={...pendingBgm,stamp:JSON.stringify(audioData())};
  const kind=result.kind,id=Number(result.personId??result.id);if(!Number.isFinite(id)||id<0)throw Error('素材编号无效。');
  if(kind==='portrait'){
    if(!S.doc.persons[id])throw Error('人物尚未载入，请重新打开素材目录。');
    if(result.grade!=null&&externalSession)externalSession.grade=Math.max(0,Math.min(1,Number(result.grade)-1));
    if(result.grade!=null&&!externalSession){S.doc.eventGrades||={};S.doc.eventGrades[S.event]=Math.max(0,Math.min(1,Number(result.grade)-1));S.grade=S.doc.eventGrades[S.event];}
    S.previewRole=id;enterSceneRole(id,{cloth:result.cloth==null?undefined:Number(result.cloth)});syncFaceFromTalk();
  }else if(kind==='background'){
    if(!S.doc.backgrounds[id])throw Error('场景尚未载入，请重新打开素材目录。');
    if(options.backgroundTalkIds?.length){const targets=[...new Set(options.backgroundTalkIds)],allowed=new Set(externalSession?externalScope():(shown=>S.order.filter(t=>shown.has(t)))(shownWith(S.event)));if(targets.some(t=>!allowed.has(t)||!S.doc.talks[t]))throw Error('所选对话已变化，请重新选择。');await Remote.ensure(S.doc.talks,targets);mutate('批量更换背景',()=>{for(const t of targets)S.doc.talks[t].bg=id;});return true;}
    mutate('设置场景',()=>{const call=callHere(),t=talk();if(!call){t.bg=id;return;}t.screenEffect=[4007,id,...t.screenEffect.slice(2)];if(Number(t.id)===ids(call.talkId)[0])call.studioPhoneBackground=id;});
  }else if(kind==='cg'){
    if(!S.doc.cgs[id])throw Error('CG 尚未载入，请重新打开素材目录。');
    if(options.intent==='add-cg'){
      if(folder){const description=folderDescription(folder);if(!description.option)throw Error('选项对话夹已变化，请重新选择。');addFolderTalk(folder,false,selected,{cgId:id});}
      else addTalk(false,{cgId:id});
    }else mutate('更换 CG',()=>talk().screenEffect=[4015,id]);
  }else if(kind==='audio'){
    await loadAudioCatalog();
    if(Number(options.audioType||result.row?.type)===1){const draft=bgmDraft();S.bgmDraft={...draft,track:id};applyBgmDraft();}else addSfx(id);
  }
  sceneMode='edit';render();if(S.selected!==selected)$('#editor-scroll').scrollTo({top:0});
};

window.STUDIO_DISCARD_STORY=()=>{
 if(!S.dirty)return;
 const [doc,order,deleted,replacements,premises,branchFolders,pinnedIds]=IndexedTalks.parse(S.saved);doc.talkOwners=S.savedOwners||{};
 S.undo=[];S.redo=[];restore({doc,order:{whole:order},deleted,replacements,premises,branchFolders,pinnedIds,selected:doc.talks[S.selected]?S.selected:order[0]||null,event:S.event==='all'||doc.events[S.event]?S.event:'all'});window.STUDIO_EVENTS?.refresh();
};
window.STUDIO_BEFORE_WORKSHOP=async()=>{if(!S.project)return false;window.STUDIO_LEAVE_DIALOGUE();return true;};
window.STUDIO_STORY_NAV={
 capture:()=>({event:S.event,selected:S.selected,activeFolder:S.activeFolder,folderOpen:clone(S.folderOpen),search:S.search,listStart:S.listStart,previewRole:S.previewRole,dialogue:window.STUDIO_DIALOGUE()}),
 busy:()=>S.projectOpening||S.saving,
 restore:state=>{if(state.dialogue)return window.STUDIO_ENTER_DIALOGUE(state.selected,{from:state.dialogue.from});window.STUDIO_LEAVE_DIALOGUE();scenePlayer?.dispose();scenePlayer=null;stageAudio?.stop();sceneMode='edit';S.event=state.event==='all'||S.doc.events[state.event]?state.event:'all';S.search=state.search||'';$('#talk-search').value=S.search;S.listStart=state.listStart||0;S.folderOpen=clone(state.folderOpen||{});S.activeFolder=S.branchFolders[state.activeFolder]?state.activeFolder:null;S.selected=S.doc.talks[state.selected]?Number(state.selected):visibleIds()[0]||null;S.previewRole=state.previewRole;syncFaceFromTalk();render();},
 actions:{save,undo,redo,refresh:refreshProjects}
};
// Exposed pure/data operations make graph integrity checkable without a running game.
const jsonStoryKeys={TalkCfg:'talks',EvtCfg:'events',OptionCfg:'options',PersonCfg:'persons',ModFaceCfg:'faces',BgCfg:'backgrounds',CGCfg:'cgs',PaperCfg:'papers',ActionCfg:'actions',ActionEvtCfg:'actionEvents',InteractCfg:'interactions',GiftEvtCfg:'giftEvents',MinigameActionCfg:'minigameActions'};
// Segmented (disk-backed) talk tables are shown in the JSON drawer one scope at a time: the lines of the
// event being edited, or pages of the whole table. Only that scope is read from disk.
const jsonSegmentState={page:0,scope:null,size:200};
function jsonSegment(name){
 if(name!=='TalkCfg'||!S.doc?.talks||!Remote.info(S.doc.talks)||S.deferredProject)return null;
 let all,label;
 if(externalSession){all=externalScope().filter(id=>S.doc.talks[id]);label='当前对话夹';}
 else if(S.event!=='all'&&S.doc.events[S.event]){const shown=shownWith(S.event);all=S.order.filter(id=>shown.has(id)&&S.doc.talks[id]);label='事件 '+S.event+' 的对话';}
 else{all=Object.keys(S.doc.talks).map(Number).sort((a,b)=>a-b);label='全部对话';}
 const scope=S.project?.id+'|'+(externalSession?'external:'+externalSession.folder:S.event);
 if(scope!==jsonSegmentState.scope){jsonSegmentState.scope=scope;jsonSegmentState.page=0;}
 const size=jsonSegmentState.size,pages=Math.max(1,Math.ceil(all.length/size)),page=Math.min(Math.max(0,jsonSegmentState.page),pages-1);jsonSegmentState.page=page;
 return {ids:all.slice(page*size,page*size+size).map(String),label,page,pages,total:all.length,key:scope+'|'+page};
}
window.STUDIO_STORY_JSON={
 segment:name=>jsonSegment(name),
 segmentKey:()=>jsonSegment('TalkCfg')?.key||'',
 setSegmentPage(page){jsonSegmentState.page=Math.max(0,Number(page)||0);},
 // Whole-table reads stay available for small, fully loaded tables; segmented tables load only the visible scope.
 async prepare(name='TalkCfg'){if(!S.doc?.talks)return;const info=Remote.info(S.doc.talks);if(!info)return;info.base.compatibility=true;const segment=jsonSegment(name);try{await Remote.ensure(S.doc.talks,segment?segment.ids:[]);}catch(error){info.base.compatibility=false;throw error;}},
 finish(){const info=Remote.info(S.doc?.talks);if(info){info.base.compatibility=false;Remote.pin(S.doc.talks,S.selected);}},
 read(name,disk={}){const key=jsonStoryKeys[name];if(!key||!S.doc?.[key]||S.deferredProject)return null;
  const segment=jsonSegment(name);if(segment){const present=segment.ids.filter(id=>S.doc.talks[id]);if(present.some(id=>!Remote.ready(S.doc.talks,id)))return null;return Object.fromEntries(present.map(id=>[id,clone(S.doc.talks[id])]));}
  const baseline=S.saved?IndexedTalks.parse(S.saved)[0]?.[key]||{}:{},rows=S.doc[key],keys=new Set([...Object.keys(disk),...(S.localIds[key]||[]).map(String)]);for(const [id,row]of Object.entries(rows))if(JSON.stringify(row)!==JSON.stringify(baseline[id]))keys.add(id);return Object.fromEntries([...keys].filter(id=>rows[id]).map(id=>[id,clone(rows[id])]));},
 async write(name,rows,disk={}){const key=jsonStoryKeys[name];if(!key||!S.doc?.[key]||S.deferredProject)return false;if(!editable())throw Error('当前模组不可编辑。');const previous=this.read(name,disk);if(JSON.stringify(previous)===JSON.stringify(rows))return true;
  rows=clone(rows);const map={};if(['talks','options','events'].includes(key))for(const [id,row]of Object.entries(rows)){const next=Number(row?.id);if(Number.isInteger(next)&&next>0&&next<=2147483647&&String(next)!==id){map[id]=next;row.id=Number(id);}}
  for(const [id,next]of Object.entries({...map}))if((rows[next]||S.doc[key][next])&&localStoryIds(key).has(Number(next))&&map[next]===undefined)map[next]=Number(id);
  if(new Set(Object.values(map)).size!==Object.keys(map).length)throw Error('多条记录指向同一个编号，请逐条修改编号。');
  history('编辑 JSON');const graphChanged=['talks','options','events'].includes(key),beforeIds=graphChanged?new Set(Object.keys(S.doc.talks)):null;for(const id of Object.keys(previous))if(!rows[id])delete S.doc[key][id];for(const [id,row]of Object.entries(clone(rows)))if(JSON.stringify(row)!==JSON.stringify(previous[id]))S.doc[key][id]=row;
  if(key==='talks'){S.order=S.order.filter(id=>S.doc.talks[id]);for(const id of Object.keys(rows).map(Number))if(!S.order.includes(id))S.order.push(id);}
  // Rows typed into the JSON carry the numbers the author chose: keep them out of automatic renumbering.
  if(key==='talks'||key==='options')for(const id of Object.keys(rows))if(!previous[id]&&Number.isInteger(Number(id)))S.pinned[key].add(Number(id));
  // Keep the left-hand list live: talks added in the JSON belong to the event being edited, renamed/removed
  // talks leave stale folders behind, and ownership decides what the current event lists.
  if(graphChanged){for(const [k,f] of Object.entries(S.branchFolders))if(f.kind!=='condition'&&!S.doc.talks[f.parentTalkId]&&!S.catalogTalkIds?.has(Number(f.parentTalkId)))delete S.branchFolders[k];
  S.branchFolders=Branches.cleanup(S.doc,S.branchFolders,S.replacements);StudentAgeEventOwnership.sync(S.doc,S.branchFolders);
  // A new talk that no event reaches yet belongs to the event being edited; one linked from an event (e.g. an
  // imported event together with its lines) keeps just that event.
  if(S.doc.events[S.event]){const owners={...S.doc.talkOwners};let anchored=false;for(const id of Object.keys(S.doc.talks))if(!beforeIds.has(id)&&!(owners[id]||[]).length){owners[id]=[Number(S.event)];anchored=true;}if(anchored)S.doc.talkOwners=owners;}syncExternal(beforeIds);}
  if(key==='talks'&&!S.doc.talks[S.selected])S.selected=visibleIds()[0]||S.order[0]||null;
  updateDirty();render();
  if(Object.keys(map).length){const ok=await runRenumber({[name]:map});if(!ok)throw Error('编号同步尚未完成，请再次检查 JSON。');if(key!=='events')for(const id of Object.values(map))S.pinned[key].add(Number(id));updateDirty();render();}
  window.STUDIO_EVENTS?.refresh();return true;},
 saved(name,rows){const key=jsonStoryKeys[name];if(!key||!S.doc||!S.saved)return;const saved=IndexedTalks.parse(S.saved);const kept=clone(S.doc[key]);for(const id of Object.keys(kept))if(!(id in rows))delete kept[id];for(const [id,row]of Object.entries(rows))if(!sameValue(kept[id],row))kept[id]=clone(row);saved[0][key]=kept;if(key==='talks')saved[1]=S.order.slice();S.saved=signatureFromParts(saved);S.localIds[key]=Object.keys(rows).map(Number);updateDirty();renderChrome();
 }
};
window.STUDIO_CURRENT_REVISION=()=>window.Desk?.save?.revision||S.revision;
function externalScope(){
 if(!externalSession||!S.doc)return [];
 const all=new Set((S.doc.externalDialogueIds||[]).filter(id=>S.doc.talks[id]));
 const groups=S.doc.externalDialogueFolders||{},folder=groups[externalSession.folder];
 const assigned=new Set(Object.values(groups).flatMap(f=>f.talkIds||[]));
 const selected=new Set(folder?(folder.talkIds||[]):[...all].filter(id=>!assigned.has(id)));
 return [...new Set([...S.order.filter(id=>all.has(id)&&selected.has(id)),...[...selected].filter(id=>all.has(id))])];
}
function syncExternal(beforeIds){
 if(!externalSession||!S.doc)return;
 const groups=S.doc.externalDialogueFolders||{},folder=groups[externalSession.folder],known=new Set(S.doc.externalDialogueIds||[]);
 for(const id of (beforeIds?.fresh||Object.keys(S.doc.talks)).map(Number))if(beforeIds&&!beforeIds.has(String(id))){known.add(id);if(folder&&!folder.talkIds.includes(id))folder.talkIds.push(id);}
 S.doc.externalDialogueIds=[...known].filter(id=>S.doc.talks[id]);
 for(const f of Object.values(groups)){f.talkIds=f.talkIds.filter(id=>S.doc.talks[id]);f.sequence=false;for(const u of f.uses||[])if(!f.talkIds.includes(u.entryId)&&f.talkIds.length)u.entryId=f.talkIds[0];if(!f.talkIds.length)f.uses=[];}
 if(externalSession.folder&&!groups[externalSession.folder])externalSession.folder='';
}
/* 事件外的一段对话在同一个舞台上编辑：只换范围，不搬动界面。返回 false 表示这段不在本模组里。 */
window.STUDIO_DIALOGUE=()=>externalSession?{folder:externalSession.folder,name:S.doc?.externalDialogueFolders?.[externalSession.folder]?.name||'',from:externalSession.from}:null;
window.STUDIO_LEAVE_DIALOGUE=()=>{if(!externalSession)return;externalSession=null;delete document.body.dataset.dialogue;scenePlayer?.dispose();scenePlayer=null;stageAudio?.stop();S.event=values(S.doc?.events)[0]?.id||'all';S.selected=null;S.activeFolder=null;S.search='';$('#talk-search').value='';S.undo=[];S.redo=[];invalidateStageMemo();if(S.doc)S.selected=visibleIds()[0]??null;};
window.STUDIO_ENTER_DIALOGUE=async(id,{name='',from=''}={})=>{
 id=Number(id);window.STUDIO_LEAVE_DIALOGUE();await window.STUDIO_REFRESH_CURRENT_PROJECT(true);if(!S.doc?.talks||!(id in S.doc.talks))return false;
 const owner=ids(S.doc.talkOwners?.[id]).find(e=>S.doc.events[e]);
 if(owner){await window.STUDIO_ENTER_EVENT(owner);if(S.doc.talks[id])selectTalk(id);await window.STUDIO_SHOW_STAGE();return true;}
 const data=await api('/api/external-dialogues?'+new URLSearchParams({projectId:S.project.id,metadata:'1'}));
 const folders=clone(S.doc.externalDialogueFolders&&S.dirty?{...data.folders,...S.doc.externalDialogueFolders}:data.folders||{});for(const f of Object.values(folders))f.sequence=false;
 let key=Object.keys(folders).find(k=>ids(folders[k].talkIds).includes(id));
 if(!key){key=crypto.randomUUID();const taken=new Set(Object.values(folders).flatMap(f=>ids(f.talkIds)));folders[key]={name:name||'未命名对话',talkIds:graphOrder([id]).filter(t=>t in S.doc.talks&&!taken.has(t)&&!ids(S.doc.talkOwners?.[t]).length),uses:[],sequence:false};}
 const known=new Set([...(data.talkIds||[]).map(Number),...ids(folders[key].talkIds)]);
 const parts=IndexedTalks.parse(S.saved);parts[0].externalDialogueFolders=clone(data.folders||{});for(const f of Object.values(parts[0].externalDialogueFolders))f.sequence=false;parts[0].externalDialogueIds=(data.talkIds||[]).map(Number).filter(t=>t in S.doc.talks);
 S.doc.externalDialogueFolders=folders;S.doc.externalDialogueIds=[...known].filter(t=>t in S.doc.talks);if(!S.dirty){parts[0].externalDialogueFolders=clone(folders);parts[0].externalDialogueIds=S.doc.externalDialogueIds.slice();}
 externalSession={folder:key,grade:1,from,projectId:S.project.id,renderFolders(){const n=$('#dialogue-name');if(n)n.textContent=S.doc?.externalDialogueFolders?.[externalSession?.folder]?.name||'未命名对话';}};
 document.body.dataset.dialogue='1';S.event='all';S.activeFolder=null;S.folderOpen={};S.search='';$('#talk-search').value='';S.listAnchor=null;S.listStart=0;S.undo=[];S.redo=[];S.saved=signatureFromParts(parts);updateDirty();invalidateStageMemo();
 S.selected=externalScope().includes(id)?id:externalScope()[0]??null;sceneMode='edit';syncFaceFromTalk();renderEvents();await window.STUDIO_SHOW_STAGE();$('#editor-scroll').scrollTo({top:0});return true;
};

window.STUDIO_INITIALIZE=async()=>{const preferences=await api('/api/project-preferences?startup=1');await refreshProjects(preferences.defaultProjectId||null,true);};
})();
