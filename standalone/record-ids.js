/* IDs preserve the game's parent/child blocks. All known projects share the registry. */
(()=>{
'use strict';
const derived={TalkCfg:['EvtCfg',1000],OptionCfg:['EvtCfg',100],KZoneCommentCfg:['KZoneContentCfg',100],ModFaceCfg:['PersonCfg',1000]};
const linked={LoveVindicateRateCfg:'PersonCfg',LoveBadmintonCfg:'PersonCfg',DIYCfg:'ItemCfg',BirthdayPaintGuessCfg:'PersonCfg',PersonGrowCfg:'PersonCfg',KZoneProfileCfg:'PersonCfg',ModFaceCfg:'PersonCfg',ActionEvtCfg:'ActionCfg',ShopCfg:'ItemCfg / BookCfg'};
const token=window.STUDIO_TOKEN&&window.STUDIO_TOKEN!=='__STUDIO_TOKEN__'?window.STUDIO_TOKEN:location.hash.slice(1).replace(/^token=/,'');
let registry=null,used=null,blocks={},reserved=new Set(),working=false,undoEntry=null,redoEntry=null;
async function api(url,data){const response=await fetch(url,{method:data?'POST':'GET',headers:{'Content-Type':'application/json','X-Studio-Token':token},body:data?JSON.stringify(data):undefined});const value=await window.STUDIO_ANSWER(response);if(!response.ok)throw Error(value.error||'编号操作失败');return value;}
// 已占用的编号按连续的段存着：十万个编号只有几千段。查一个编号用二分，新用掉的另外记
class Taken{
 constructor(tables,extra){const pairs=[];for(const runs of Object.values(tables))for(let i=0;i<runs.length;i+=2)pairs.push([runs[i],runs[i]+runs[i+1]]);pairs.sort((a,b)=>a[0]-b[0]);const from=[],to=[];for(const [a,b]of pairs)if(to.length&&a<=to[to.length-1]){if(b>to[to.length-1])to[to.length-1]=b;}else{from.push(a);to.push(b);}this.from=Float64Array.from(from);this.to=Float64Array.from(to);this.more=new Set(extra.map(Number));}
 has(value){const id=Number(value);if(this.more.has(id))return true;let low=0,high=this.from.length-1;while(low<=high){const mid=low+high>>1;if(this.from[mid]>id)high=mid-1;else if(this.to[mid]<=id)low=mid+1;else return true;}return false;}
 add(value){this.more.add(Number(value));return this;}
}
used=new Taken({},[]);
function configure(data){
 const runs=data.runs||{},each=(table,step,then)=>{const list=runs[table]||[];for(let i=0;i<list.length;i+=2)for(let n=Math.floor(list[i]/step),end=Math.floor((list[i]+list[i+1]-1)/step);n<=end;n++)then(n);};
 registry=data;used=new Taken(runs,data.reservedIds||[]);blocks={};for(const [child,[parent,factor]]of Object.entries(derived)){blocks[parent]||=new Set();each(child,factor,n=>blocks[parent].add(n));}blocks.PhoneMsgCfg=new Set();each('PhoneMsgCfg',1000,n=>blocks.PhoneMsgCfg.add(n*1000+1));
}
let registryProject=null,registryPromise=null;
async function ensure(projectId){if(registry&&registryProject===projectId)return registry;if(registryPromise?.projectId===projectId)return registryPromise.promise;const promise=refresh(projectId).finally(()=>{if(registryPromise?.promise===promise)registryPromise=null;});registryPromise={projectId,promise};return promise;}
async function refresh(projectId=window.STUDIO_CURRENT_PROJECT?.()){if(!projectId)return;const data=await api('/api/ids?projectId='+encodeURIComponent(projectId));configure(data);registryProject=projectId;return data;}
function rule(table,id,owner){if(derived[table]){const [parent,factor]=derived[table];owner=Number(owner??Math.floor(Number(id)/factor));return {min:1,max:2147483647,start:owner*factor+1,end:Math.min(2147483647,owner*factor+factor-1),owner,parent,factor,step:1};}return {min:1,max:2147483647,start:table==='BookCfg'?3000000:1000000,end:table==='BookCfg'?3999999:1999999,step:table==='PhoneMsgCfg'?1000:1};}
function allocate(table,rows={},owner){if(!registry)throw Error('编号目录尚未读取完成，请稍后再试。');const r=rule(table,0,owner),low=r.start+(r.step===1000?1:0),count=Math.floor((r.end-low)/r.step)+1;if(!Number.isSafeInteger(count)||count<=0)throw Error('所属内容的编号超出可用范围。');const rand=new Uint32Array(1);crypto.getRandomValues(rand);const start=table==='TalkCfg'?0:rand[0]%count;
 const free=id=>!used.has(id)&&!reserved.has(id)&&!rows[id]&&!blocks[table]?.has(id);
 for(let n=0;n<count;n++){const id=low+(start+n)%count*r.step;if(free(id)){reserved.add(id);return id;}}
 for(let id=r.end+r.step;id<Math.min(2147483647,r.end+r.step+100000*r.step);id+=r.step)if(free(id)){reserved.add(id);return id;}
 throw Error('这类内容的可用编号已用尽。');}
const project=()=>window.STUDIO_CURRENT_PROJECT?.(),revision=()=>window.STUDIO_CURRENT_REVISION?.();
// Adopt a scaffold's existing entry only when the shared registry knows it is free.
function claim(table,id,rows={}){
 if(!registry)throw Error('编号目录尚未读取完成，请稍后再试。');
 id=Number(id);if(!Number.isInteger(id)||id<1||id>2147483647||used.has(id)||reserved.has(id)||rows[id]||blocks[table]?.has(id))return false;
 reserved.add(id);return true;
}
// Release only explicit caller-owned draft claims; disk/server reservations remain in used.
function release(ids){for(const id of ids)reserved.delete(Number(id));}
function commitClaims(ids){for(const id of ids){used.add(Number(id));reserved.delete(Number(id));}}
function canHistory(kind){const entry=kind==='undo'?undoEntry:redoEntry;return !!entry&&entry.projectId===project()&&entry.revision===revision()&&!window.STUDIO_HAS_UNSAVED_CHANGES?.()&&!window.STUDIO_WORKSHOP_NAV?.dirty();}
let inlineSession=null;
function inline(anchor,{oldId,commit}){
 if(!anchor?.isConnected||working||inlineSession)return;
 const original=anchor.innerHTML,input=document.createElement('input'),error=document.createElement('span');
 input.type='text';input.inputMode='numeric';input.autocomplete='off';input.spellcheck=false;input.value=String(oldId);input.className='record-id-inline-input';input.setAttribute('aria-label','编辑编号');input.title='按回车确认，按 Esc 取消';
 error.className='record-id-inline-error';error.setAttribute('role','alert');anchor.replaceChildren(input,error);anchor.classList.add('record-id-editing');let closed=false,busy=false;
 const finish=()=>{if(closed)return;closed=true;if(anchor.isConnected){anchor.innerHTML=original;anchor.classList.remove('record-id-editing');}inlineSession=null;};
 inlineSession={finish};
 const submit=async()=>{if(closed||busy)return;const text=input.value.trim(),id=Number(text);if(!/^\d+$/.test(text)||!Number.isSafeInteger(id)||id<1||id>2147483647){error.textContent='请输入 1–2147483647 的整数';input.setAttribute('aria-invalid','true');input.focus();return;}if(id===Number(oldId)){finish();return;}busy=true;working=true;input.readOnly=true;
  try{const result=await commit(id);if(result===false)throw Error('内容已变化，请重试');finish();}catch(e){if(anchor.isConnected){error.textContent=window.STUDIO_TELL(e,'编号修改失败');input.setAttribute('aria-invalid','true');input.focus();}else finish();}finally{busy=false;working=false;input.readOnly=false;window.STUDIO_NAV?.changed();}
 };
 input.onkeydown=e=>{e.stopPropagation();if(e.key==='Escape'){e.preventDefault();if(!busy)finish();}else if(e.key==='Enter'){e.preventDefault();submit();}};
 input.oninput=()=>{error.textContent='';input.removeAttribute('aria-invalid');};input.onblur=()=>{if(!closed&&!busy)submit();};
 input.onclick=e=>e.stopPropagation();input.ondblclick=e=>e.stopPropagation();input.focus();input.select();
}
/* 改已有内容的编号：先写下全部修改，再由后端把模组里引用它的地方一起换掉。能撤销一次 */
async function rename(table,oldId,newId){
 if(linked[table])throw Error('此编号与所属内容绑定，请在所属内容中修改。');
 if(working)throw Error('正在修改编号，请稍候。');const projectId=project();working=true;
 try{if(await window.Desk.save.run({quiet:true})===false)throw Error('部分修改尚未写入磁盘，编号未修改。');
  const fresh=await refresh(projectId),result=await api('/api/ids/rename',{projectId,revision:fresh.revision,table,oldId:Number(oldId),newId:Number(newId)});
  await window.Desk.save.sync();undoEntry=entry(projectId,result,table,oldId,newId);redoEntry=null;return result;
 }finally{working=false;window.STUDIO_NAV?.changed();}
}
const entry=(projectId,result,table,back,to)=>({projectId,revision:revision(),token:result.undoToken,table,back:String(back),to:String(to)});
async function history(kind){
 if(!canHistory(kind))return;working=true;const last=kind==='undo'?undoEntry:redoEntry;
 try{const result=await api('/api/ids/undo',{projectId:last.projectId,token:last.token}),next=entry(last.projectId,result,last.table,last.to,last.back);await window.Desk.save.sync();next.revision=revision();if(kind==='undo'){undoEntry=null;redoEntry=next;}else{redoEntry=null;undoEntry=next;}await window.STUDIO_WORKSHOP_NAV?.select?.(last.table,last.back);window.STUDIO_TOAST?.(kind==='undo'?'已撤销：修改编号':'已重做：修改编号');}
 finally{working=false;window.STUDIO_NAV?.changed();}
}
window.STUDIO_IDS={inline,refresh,ensure,allocate,claim,release,commitClaims,rename,history,canUndo:()=>canHistory('undo'),canRedo:()=>canHistory('redo'),get busy(){return working;}};
})();
