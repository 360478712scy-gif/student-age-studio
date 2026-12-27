/* Immutable JSON rows with copy-on-write drafts, also used for large reference
 * tables. Native JSON serialization is unchanged; history packs only changes. */
(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.StudentAgeIndexedTalks=api;})(typeof window==='object'?window:globalThis,()=>{
'use strict';
const tables=new WeakMap(),nodes=new WeakSet(),bases=new Map();let sequence=0;
const Remote=typeof module==='object'&&module.exports?require('./remote-talks.js'):globalThis.StudentAgeRemoteTalks;
const copy=v=>v===undefined?undefined:JSON.parse(JSON.stringify(v));
function create(rows){
 if(!Array.isArray(rows))throw Error('对话索引无法读取，请重新打开模组。');
 const seen=new Set();for(const pair of rows){if(!Array.isArray(pair)||pair.length!==2||typeof pair[0]!=='string'||Number(pair[0])>2147483647||!/^(0|[1-9][0-9]*)$/.test(pair[0])||typeof pair[1]!=='string'||seen.has(pair[0]))throw Error('对话索引编号重复或无效，请重新打开模组。');seen.add(pair[0]);}
 const base={id:'talk-base-'+(++sequence),rows:new Map(rows),canonical:new Map()};
 bases.set(base.id,base);return table(base,{});
}
function table(base,changes){
 let turn=0;const overlay=new Map(Object.entries(changes)),edited=new Map(),cache=new Map(),proxies=new Map(),buckets=new Map();
 // Proxy identity is retained while callers hold it; unused handles are expendable.
 // Finalization never owns row data or decides which edits are saved.
 const finalizer=typeof FinalizationRegistry==='function'?new FinalizationRegistry(({id,key,info})=>{
  if(buckets.get(id)?.get(key)!==info)return;
  buckets.get(id).delete(key);if(!buckets.get(id).size)buckets.delete(id);proxies.delete(key);
 }):null;
 function raw(id){return overlay.has(id)?overlay.get(id):base.rows.get(id);}
 function exists(id){return edited.has(id)||raw(id)!=null;}
 function read(id){
  if(edited.has(id))return edited.get(id);
  if(cache.has(id)){const row=cache.get(id);cache.delete(id);cache.set(id,row);return row;}
  const text=raw(id);if(text==null)return undefined;
  const row=JSON.parse(text);if(!row||typeof row!=='object'||Array.isArray(row)||row.id!==Number(id))throw Error('对话索引与记录编号不匹配，请重新打开模组。');cache.set(id,row);if(cache.size>64)cache.delete(cache.keys().next().value);return row;
 }
 function writable(id){turn++;if(!edited.has(id))edited.set(id,copy(read(id)));return edited.get(id);}
 const at=(row,path)=>path.reduce((v,k)=>v?.[k],row);
 function detach(id,path){
  const entries=buckets.get(id);if(!entries)return;
  let frozen,ready=false;
  for(const [key,info]of entries)if(path.every((v,i)=>info.path[i]===v)&&info.path.length>=path.length){
   if(!ready){frozen=copy(at(read(id),path));ready=true;}
   info.detached=()=>at(frozen,info.path.slice(path.length));entries.delete(key);proxies.delete(key);
  }
 }
 function node(id,path=[],array=false){
  // Nested proxy references resolve through the same row even after cache eviction.
  const key=JSON.stringify([id,path]),existing=proxies.get(key);if(existing){const live=existing.deref?existing.deref():existing;if(live)return live;}
  const info={path,detached:null},resolve=()=>info.detached?info.detached():at(read(id),path);
  const proxy=new Proxy(array?[]:{},{
   get(_,key){const value=resolve()?.[key];return value&&typeof value==='object'&&!info.detached?node(id,[...path,key],Array.isArray(value)):value;},
   set(_,key,value){
    const row=info.detached?info.detached():at(writable(id),path);if(!row)throw Error('对话记录已删除。');
    value=value&&nodes.has(value)?copy(value):value;
    if(!info.detached){
     if(row[key]&&typeof row[key]==='object')detach(id,[...path,key]);
     if(array&&key==='length'&&value<row.length)for(let i=value;i<row.length;i++)if(row[i]&&typeof row[i]==='object')detach(id,[...path,String(i)]);
    }
    row[key]=value;return true;
   },
   deleteProperty(_,key){const row=info.detached?info.detached():at(writable(id),path);if(row){if(!info.detached&&row[key]&&typeof row[key]==='object')detach(id,[...path,key]);delete row[key];}return true;},
   has(_,key){const row=resolve();return !!row&&key in row;},
   ownKeys(){return Reflect.ownKeys(resolve()||{});},
   getOwnPropertyDescriptor(_,key){const row=resolve(),d=row&&Object.getOwnPropertyDescriptor(row,key);return d?{...d,configurable:key==='length'&&array?false:true}:undefined;}
  });nodes.add(proxy);proxies.set(key,typeof WeakRef==='function'?new WeakRef(proxy):proxy);if(!buckets.has(id))buckets.set(id,new Map());buckets.get(id).set(key,info);finalizer?.register(proxy,{id,key,info});return proxy;
 }
 const proxy=new Proxy({}, {
  get(_,id){return typeof id==='string'&&exists(id)?node(id):undefined;},
  set(_,id,row){if(typeof id!=='string')return false;row=row&&nodes.has(row)?copy(row):row;turn++;detach(id,[]);edited.set(id,row);cache.delete(id);return true;},
  deleteProperty(_,id){turn++;detach(id,[]);edited.delete(id);cache.delete(id);overlay.set(id,null);return true;},
  has(_,id){return exists(id);},
  ownKeys(){return [...new Set([...base.rows.keys(),...overlay.keys(),...edited.keys()])].filter(exists).sort((a,b)=>Number(a)-Number(b));},
  getOwnPropertyDescriptor(_,id){return exists(id)?{configurable:true,enumerable:true,writable:true,value:undefined}:undefined;}
 });
 function state(){
  const out=new Map(overlay);
  for(const [id,row]of edited)out.set(id,JSON.stringify(row));
  for(const [id,value]of out){
   if(value===null&&!base.rows.has(id)){out.delete(id);continue;}
   if(value!==null&&base.rows.has(id)){
    if(!base.canonical.has(id))base.canonical.set(id,JSON.stringify(JSON.parse(base.rows.get(id))));
    if(value===base.canonical.get(id))out.delete(id);
   }
  }
  return Object.fromEntries([...out].sort(([a],[b])=>Number(a)-Number(b)));
 }
 function keysWithField(field){
  const token=JSON.stringify(String(field)),inherited=field in Object.prototype,escapedKey=/"(?:[^"\\]|\\.)*\\.(?:[^"\\]|\\.)*"\s*:/;
  return Reflect.ownKeys(proxy).filter(id=>{
   if(edited.has(id))return !!edited.get(id)?.[field];
   const text=raw(id);
   // An absent literal field cannot match unless a key uses a JSON escape.
   // Candidates still use normal decoded values, preserving truthiness and unknown fields.
   return (inherited||text.includes(token)||escapedKey.test(text))&&!!read(id)?.[field];
  });
 }
 // Plain rows for drawing: unchanged rows are read once per base, edited ones are the live rows themselves. Never write to them.
 let plain=null,plainTurn=-1;const rows=()=>{if(plainTurn===turn)return plain;plain={};const read0=base.read??=new Map();for(const id of Reflect.ownKeys(proxy)){if(edited.has(id)){plain[id]=edited.get(id);continue;}const text=raw(id);let hit=read0.get(id);if(hit?.text!==text)read0.set(id,hit={text,row:JSON.parse(text)});plain[id]=hit.row;}plainTurn=turn;return plain;};
 tables.set(proxy,{base,state,rows,keysWithField,stats:()=>({total:Reflect.ownKeys(proxy).length,decoded:cache.size,edited:edited.size,changes:Object.keys(state()).length}),raw,text:id=>edited.has(id)?JSON.stringify(edited.get(id)):raw(id),ids:()=>Reflect.ownKeys(proxy),peek:{base,ids:()=>Reflect.ownKeys(proxy),has:exists,row:id=>exists(id)?read(id):undefined,touched:()=>new Set([...overlay.keys(),...edited.keys()])}});return proxy;
}
const Owners=()=>globalThis.StudentAgeEventOwnership;
function pack(value){if(value===null||typeof value!=='object')return value;const remote=Remote?.pack(value);if(remote!==value)return remote;const owners=Owners()?.pack?.(value);if(owners&&owners!==value)return owners;const info=value&&tables.get(value);return info?{__studioIndexedTalks:info.base.id,changes:info.state()}:value;}
function revive(_,value){
 if(value===null||typeof value!=='object')return value;
 const remote=Remote?.revive(value);if(remote!==value)return remote;if(value?.__studioOwners)return Owners().revive(value);
 if(value&&typeof value==='object'&&/^talk-base-[0-9]+$/.test(value.__studioIndexedTalks)&&Object.keys(value).length===2&&Object.hasOwn(value,'changes')){
  const base=bases.get(value.__studioIndexedTalks);if(!base)throw Error('对话只读底稿已过期，不能恢复到错误的模组。');
  return table(base,value.changes);
 }
 return value;
}
function stringify(value){return JSON.stringify(value,(_,v)=>pack(v));}
/* 先按普通内容读入，再把其中的记号换回分页的表。逐个值调用 JSON.parse 的回调，几万个编号就要几十毫秒 */
function mend(value){
 if(value===null||typeof value!=='object')return value;
 if(Array.isArray(value)){for(let i=0;i<value.length;i++){const v=value[i];if(v!==null&&typeof v==='object')value[i]=mend(v);}return value;}
 for(const key of Object.keys(value)){const v=value[key];if(v!==null&&typeof v==='object'){const now=mend(v);if(now!==v)value[key]=now;}}return revive('',value);
}
function parse(text){const value=JSON.parse(text);return typeof text==='string'&&text.includes('"__studio')?mend(value):value;}
function clone(value){return parse(stringify(value));}
function delta(current,before){
 const remote=Remote?.delta(current,before);if(remote)return remote;
 const a=tables.get(current),b=tables.get(before);if(!a||!b||a.base!==b.base)return null;
 const now=a.state(),old=b.state(),upsert={},deleted=[];
 for(const id of new Set([...Object.keys(now),...Object.keys(old)])){
  const n=Object.hasOwn(now,id)?now[id]:a.base.rows.get(id),o=Object.hasOwn(old,id)?old[id]:a.base.rows.get(id);
  if(n===o)continue;if(n==null)deleted.push(Number(id));else upsert[id]=JSON.parse(n);
 }
 return {version:1,upsert,deleted};
}
/* 只由这几个字段决定的记号：改了别的内容，记号不变。没有分页的小表返回 null */
const picked=new Map();
function pick(text,fields){
 const key=fields.join()+'|'+text;let found=picked.get(key);if(found!==undefined)return found;
 const row=JSON.parse(text);found=JSON.stringify(fields.map(f=>row[f]??null));picked.set(key,found);if(picked.size>3000)picked.delete(picked.keys().next().value);return found;
}
function shape(value,fields){
 const info=tables.get(value);if(!info)return null;const out=[];
 for(const [id,text]of Object.entries(info.state())){const was=info.base.rows.get(id);if(text===null){out.push([id]);continue;}const now=pick(text,fields);if(was===undefined||now!==pick(was,fields))out.push([id,now]);}
 return info.base.id+JSON.stringify(out);
}
/* 内容文字符合条件的编号。直接看原文，不为每一行建代理；对话的正文不在其中 */
function matching(value,test,numbers=null){
 const remote=Remote?.matching(value,test,numbers);if(remote)return remote;
 const info=tables.get(value);return info?info.ids().filter(id=>test(info.text(id))):Object.keys(value||{}).filter(id=>test(JSON.stringify(value[id])));
}
/* 只读地看一张分页的表：哪几行动过，每行原来的样子，不建代理。小表返回 undefined */
/* 同上，几万句时分段进行。numbers 是要找的编号，给了就不必把每一行都写成文字 */
async function matchingSoon(value,test,numbers=null){return await Remote?.matchingSoon?.(value,test,numbers)??matching(value,test,numbers);}
function peek(value){return tables.get(value)?.peek;}
/* 画界面时用的普通对象：分页的表逐项经过代理很慢。只读，不能往里写 */
function rows(value){return tables.get(value)?.rows()??value;}
function stats(value){return Remote?.stats(value)||tables.get(value)?.stats();}
// Read-only scans need not allocate a Proxy and finalizer for every untouched row.
function keysWithField(value,field){
 const remote=Remote?.info(value);
 // Which original rows have a value there is looked up once per base; only edited rows are read again.
 if(remote&&field!=='content'&&remote.edited){
  const {base}=remote,seen=base.withField??=new Map(),num=(a,b)=>Number(a)-Number(b);let list=seen.get(field);if(!list)seen.set(field,list=[...base.ids].filter(id=>!!base.summaries[id].record[field]).sort(num));
  const edited=new Set(remote.edited()),out=edited.size?list.filter(id=>!edited.has(id)):list.slice(),from=out.length;for(const id of edited)if(remote.has(id)&&remote.read(id,field))out.push(id);return out.length>from?out.sort(num):out;
 }
 if(remote)return remote.keys().filter(id=>{
  const e=remote.stateFor(id);return Object.hasOwn(e.set,'content')?!!e.set.content:!e.remove.includes('content')&&!!remote.base.summaries[e.source]?.excerpt;
 });
 return tables.get(value)?.keysWithField(field)??Object.keys(value||{}).filter(id=>!!value[id]?.[field]);
}
function retain(value,related=[]){Remote?.retain(value);const keep=new Set([value,...related].map(v=>tables.get(v)?.base.id));for(const id of bases.keys())if(!keep.has(id))bases.delete(id);}
return {create,pack,stringify,parse,clone,delta,stats,shape,matching,matchingSoon,peek,rows,keysWithField,retain,Remote};
});
