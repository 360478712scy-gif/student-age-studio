(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.StudentAgeEventOwnership=api;})(typeof window==='object'?window:globalThis,()=>{
'use strict';const ids=v=>Array.isArray(v)?v.map(Number).filter(Number.isFinite):[];
/* 事件、选项、对话之间的走向整理成按序号排列的图。大模组有几万句，每改一次关系都要重算，所以每句只看一遍，
   归属用数组记：绝大多数句子只属于一个事件。没有事件能走到的句子才需要往回找 */
function graph(doc,folders){
 const remote=globalThis.StudentAgeRemoteTalks?.info?.(doc.talks),keys=remote?remote.keys():Object.keys(doc.talks),at=new Map(),num=[];
 for(const key of keys){const id=Number(key);if(String(id)===key){at.set(id,num.length);num.push(id);}}
 const targets=new Map(),optionTo=o=>{let to=targets.get(o);if(!to){const row=doc.options?.[o];to=row?[...ids(row.talkId),...ids(row.talkId2)]:[];targets.set(o,to);}return to;};
 const n=num.length,out=new Array(n),put=(list,id)=>{const k=at.get(id);if(k!==undefined)list.push(k);};
 for(let i=0;i<n;i++){
  const id=num[i],row=remote?remote.plain?.(String(id)):doc.talks[id],read=row?k=>row[k]:k=>remote.read(String(id),k),list=[];
  const next=read('nextTalk'),other=read('nextTalk2'),option=read('option');
  if(next?.length)for(const t of ids(next))put(list,t);if(other?.length)for(const t of ids(other))put(list,t);if(option?.length)for(const o of ids(option))for(const t of optionTo(o))put(list,t);
  out[i]=list;
 }
 for(const f of Object.values(folders||{})){const k=at.get(Number(f.parentTalkId));if(k===undefined)continue;for(const t of ids(f.talkIds))put(out[k],t);for(const v of [f.routerId,f.exitId,f.endId])if(v!=null)put(out[k],Number(v));}
 const events=Object.entries(doc.events).map(([key,e])=>({id:Number(key),starts:[...ids(e.talkId),...ids(e.options).flatMap(optionTo)]}));
 return {at,num,out,events,optionTo,n};
}
/* 每句属于哪些事件 */
class Owners{
 constructor(n){this.one=new Int32Array(n).fill(-1);this.more=new Map();}
 has(i,k){return this.one[i]===k||this.one[i]>=0&&!!this.more.get(i)?.includes(k);}
 add(i,k){const o=this.one[i];if(o===k)return;if(o<0){this.one[i]=k;return;}const list=this.more.get(i);if(!list)this.more.set(i,[k]);else if(!list.includes(k))list.push(k);}
 copy(){const c=new Owners(0);c.one=this.one.slice();for(const [i,list]of this.more)c.more.set(i,list.slice());return c;}
 list(G){
  // 同一个事件的句子共用一份名单；外面只读，不在原处改
  const out={},single=G.events.map(e=>[e.id]);
  for(let i=0;i<G.n;i++){const o=this.one[i];if(o<0)continue;const more=this.more.get(i);out[G.num[i]]=more?[...new Set([G.events[o].id,...more.map(k=>G.events[k].id)])].sort((a,b)=>a-b):single[o];}
  return out;
 }
}
/* 从事件的入口往前走，走得到的句子都属于它 */
function forward(G){
 const owners=new Owners(G.n),mark=new Int32Array(G.n).fill(-1),members=[];
 G.events.forEach((e,k)=>{const todo=[],mine=[];for(const t of e.starts){const i=G.at.get(t);if(i!==undefined)todo.push(i);}
  while(todo.length){const i=todo.pop();if(mark[i]===k)continue;mark[i]=k;owners.add(i,k);mine.push(i);for(const j of G.out[i])if(mark[j]!==k)todo.push(j);}
  members.push(mine);});
 return {owners,members};
}
/* 显示在事件旁边的句子，不等于归属：事件外的对话仍在各自的列表里 */
function shown(doc,G,{owners:reached,members},optionKeys=Object.keys(doc.options||{})){
 const owners=reached.copy(),loose=i=>reached.one[i]<0,mark=new Int32Array(G.n).fill(-1);let turn=0;
 const walk=(todo,visit)=>{turn++;while(todo.length){const i=todo.pop();if(mark[i]===turn)continue;mark[i]=turn;if(visit(i))for(const j of G.out[i])if(mark[j]!==turn)todo.push(j);}};
 // 走不到、但会接进来的句子：往回找，再顺着走一遍
 const back=new Map();for(let i=0;i<G.n;i++)if(loose(i))for(const j of G.out[i]){const list=back.get(j);if(list)list.push(i);else back.set(j,[i]);}
 if(back.size)members.forEach((mine,k)=>{
  const seen=new Set(),fresh=[];let todo=[];for(const i of mine)if(back.has(i))todo.push(i);if(!todo.length)return;
  while(todo.length)for(const prev of back.get(todo.pop())||[]){if(seen.has(prev))continue;seen.add(prev);owners.add(prev,k);todo.push(prev);fresh.push(prev);}
  walk(fresh,i=>{if(!loose(i)&&!owners.has(i,k))return false;owners.add(i,k);return true;});
 });
 // 编号属于这个事件的句子和选项
 const byId=new Map();G.events.forEach((e,k)=>{if(e.id)byId.set(e.id,k);});const seeds=new Map(),seed=(k,i)=>{const list=seeds.get(k);if(list)list.push(i);else seeds.set(k,[i]);};
 for(let i=0;i<G.n;i++){const k=byId.get(Math.floor(G.num[i]/1000));if(k!==undefined&&!(reached.one[i]>=0&&reached.has(i,k)))seed(k,i);}
 for(const key of optionKeys){const k=byId.get(Math.floor(Number(key)/100));if(k!==undefined)for(const t of G.optionTo(Number(key))){const i=G.at.get(t);if(i!==undefined&&!(reached.one[i]>=0&&reached.has(i,k)))seed(k,i);}}
 for(const [k,list]of [...seeds].sort((a,b)=>a[0]-b[0]))walk(list,i=>{if(loose(i)){owners.add(i,k);return true;}const had=owners.has(i,k);owners.add(i,k);return had&&!reached.has(i,k);});
 return owners;
}
function display(doc,folders){const G=graph(doc,folders);return shown(doc,G,forward(G)).list(G);}
function ownership(doc,folders,previous=doc.talkOwners||{},anchor=[],analysis=null){
 const G=graph(doc,folders),first=forward(G),beside=shown(doc,G,first),result=first.owners.copy(),anchored=new Set(anchor.map(Number)),byId=new Map(G.events.map((e,k)=>[e.id,k]));if(analysis)analysis.display=beside.list(G);
 // 走不到的句子沿用原来的归属；只因为挨着才显示出来的不算
 const kept=new Map();for(let i=0;i<G.n;i++)if(first.owners.one[i]<0&&(beside.one[i]<0||anchored.has(G.num[i])))for(const e of ids(previous[G.num[i]])){const k=byId.get(e);if(k!==undefined){const list=kept.get(k);if(list)list.push(i);else kept.set(k,[i]);}}
 const mark=new Int32Array(G.n).fill(-1);
 for(const [k,todo]of kept)while(todo.length){const i=todo.pop();if(mark[i]===k||first.owners.one[i]>=0)continue;mark[i]=k;result.add(i,k);for(const j of G.out[i])todo.push(j);}
 for(const id of anchored){const i=G.at.get(id);if(i!==undefined)for(const e of ids(previous[id])){const k=byId.get(e);if(k!==undefined)result.add(i,k);}}
 return result.list(G);
}
// `report.anchored` tells the caller how many new lines were tied to the current event by this call.
function sync(doc,folders,currentEvent,beforeIds,report=null){
 const keeper=keeperOf(doc);if(keeper)return keeper.sync(doc,folders,currentEvent,beforeIds,report);
 const anchor=[],analysis={};let previous=doc.talkOwners||{};
 if(beforeIds&&doc.events[currentEvent]){for(const t of Object.keys(doc.talks))if(!beforeIds.has(t))anchor.push(Number(t));if(anchor.length){previous={...previous};for(const t of anchor)previous[t]=[Number(currentEvent)];}}
 if(report)report.anchored=anchor.length;
 doc.talkOwners=ownership(doc,folders,previous,anchor,analysis);return analysis.display;
}
/* 从几句开始往下走，经过的先后。直接读目录里的原样，不为每一句建代理；不是分段读取的表时返回 null */
function order(doc,starts){
 const remote=globalThis.StudentAgeRemoteTalks?.info?.(doc.talks);if(!remote?.plain||!remote.has)return null;const seen=new Set(),out=[],stack=starts.slice().reverse(),goals=new Map(),goal=o=>{let to=goals.get(o);if(!to){const row=doc.options?.[o];goals.set(o,to=row?[...ids(row.talkId),...ids(row.talkId2)]:[]);}return to;};
 while(stack.length){const id=Number(stack.pop());if(seen.has(id))continue;const key=String(id);if(!remote.has(key))continue;seen.add(id);out.push(id);const row=remote.plain(key),read=row?k=>row[k]:k=>remote.read(key,k),next=read('nextTalk'),other=read('nextTalk2'),option=read('option');if(option?.length){const to=ids(option).flatMap(goal);for(let i=to.length-1;i>=0;i--)stack.push(to[i]);}if(other?.length){const to=ids(other);for(let i=to.length-1;i>=0;i--)stack.push(to[i]);}if(next?.length){const to=ids(next);for(let i=to.length-1;i>=0;i--)stack.push(to[i]);}}
 return out;
}
function interactionTalks(doc){const found=new Set(),todo=Object.values(doc.interactions||{}).map(r=>Number(r.talkId)).filter(Boolean);while(todo.length){const id=todo.pop(),r=doc.talks[id];if(!r||found.has(id))continue;found.add(id);todo.push(...ids(r.nextTalk),...ids(r.nextTalk2),...ids(r.option).flatMap(o=>[...ids(doc.options?.[o]?.talkId),...ids(doc.options?.[o]?.talkId2)]));}return found;}
function plan(doc,folders,eventIds,localIds){const owners=ownership(doc,folders),removed=new Set(eventIds.map(Number)),local=new Set((localIds||[]).map(Number)),idle=interactionTalks(doc);
 const talks=new Set(Object.keys(doc.talks).map(Number).filter(t=>(owners[t]||[]).length&&(owners[t]||[]).every(e=>removed.has(e))));
 const options=new Set([...eventIds.flatMap(e=>ids(doc.events[e]?.options)),...[...talks].flatMap(t=>ids(doc.talks[t]?.option))]);
 // Events without options have nothing to keep. Otherwise read only the option field, as links() does.
 if(options.size){const remote=globalThis.StudentAgeRemoteTalks?.info?.(doc.talks),field=remote?t=>remote.read(t,'option'):t=>doc.talks[t].option;
  for(const id of Object.keys(doc.talks))if(!talks.has(Number(id)))for(const o of ids(field(id)))options.delete(o);for(const [id,row]of Object.entries(doc.events))if(!removed.has(Number(id)))for(const o of ids(row.options))options.delete(o);}
 return {talks,options};
}

/* ── 归属表 ── 几万句的归属，每改一次就整份复制太慢：各个版本共用同一份底子，只各自记下与底子不同的几句。
   外面看仍是一个普通的对象，可以按编号取、展开、逐项列出，改写其中一份也不影响别的版本 */
const charts=new WeakMap(),named=new Map(),sameList=(a,b)=>a===b||!!a&&!!b&&a.length===b.length&&a.every((v,i)=>v===b[i]);let serial=0;
function chart(root,over=new Map()){
 const value=k=>over.has(k)?over.get(k)??undefined:root.get(k),map=new Proxy({},{
  get:(_,k)=>typeof k==='string'?value(k):undefined,has:(_,k)=>typeof k==='string'&&value(k)!==undefined,
  set(_,k,v){over.set(k,v);return true;},deleteProperty(_,k){over.set(k,null);return true;},
  ownKeys(){const out=[];for(const k of root.keys())if(!over.has(k))out.push(k);for(const [k,v]of over)if(v!=null)out.push(k);return out;},
  getOwnPropertyDescriptor(_,k){const v=typeof k==='string'?value(k):undefined;return v===undefined?undefined:{value:v,configurable:true,enumerable:true,writable:true};}
 });charts.set(map,{root,over,value,id:0});return map;
}
/* 改掉几句，得到新的一份；与底子相同的不必记 */
function redraw(map,changes){const {root,over}=charts.get(map),next=new Map(over);for(const [k,v]of changes){const was=root.get(k);if(v==null?was===undefined:sameList(was,v))next.delete(k);else next.set(k,v??null);}return chart(root,next);}
/* 两份归属表不同的编号；底子不同、或不是归属表时返回 null */
function apart(a,b){const x=charts.get(a),y=charts.get(b);if(!x||!y||x.root!==y.root)return null;const out=[];for(const k of x.over.keys())if(!sameList(x.value(k),y.value(k)))out.push(k);for(const k of y.over.keys())if(!x.over.has(k)&&!sameList(x.value(k),y.value(k)))out.push(k);return out;}
const same=(a,b)=>{if(a===b)return true;const d=apart(a,b);return d?!d.length:null;};
function delta(now,before){const keys=apart(now,before);if(!keys)return undefined;const set={},remove=[];for(const k of keys){const v=now[k];if(v===undefined)remove.push(k);else set[k]=v;}return keys.length?{set,remove}:null;}
/* 复制整份文档时只写下名字，取回时还是原来那一份的副本 */
function pack(value){const c=value&&typeof value==='object'&&charts.get(value);if(!c)return value;c.id||=++serial;named.set(c.id,new WeakRef(value));if(named.size>400)for(const [k,r]of named)if(!r.deref())named.delete(k);return {__studioOwners:c.id};}
function revive(value){if(!value||typeof value.__studioOwners!=='number')return value;const from=named.get(value.__studioOwners)?.deref();if(!from)throw Error('归属底稿已过期，无法恢复。');const {root,over}=charts.get(from);return chart(root,new Map(over));}
/* 换编号：只动改过号的几句。新编号上已经有别的句子时返回 null，由调用者逐句换 */
function rename(map,moved,event){
 const c=charts.get(map);if(!c)return null;const changes=new Map(),put=[];for(const [a,b]of Object.entries(moved.talks||{})){const v=c.value(a);if(v!==undefined)put.push([String(b),v]);changes.set(a,null);}
 for(const [k,v]of put){if(!changes.has(k)&&c.value(k)!==undefined||changes.get(k))return null;changes.set(k,v);}
 if(Object.keys(moved.events||{}).length)for(const k of new Set([...c.root.keys(),...c.over.keys(),...changes.keys()])){const v=changes.has(k)?changes.get(k):c.value(k);if(v?.some(e=>event(e)!==e))changes.set(k,v.map(event));}
 return redraw(map,changes);
}

/* ── 只重算变了的那一片 ── 改一句话，没有必要把几万句的归属重新走一遍。有连线的句子归为一片，片与片互不影响；
   连线变了的句子在哪几片里，就只算那几片，其余沿用上次的结果。算法就是上面那一份，只是交给它的图小了。
   只用于分段读取的大表；tests/ownership-keeper.cjs 用随机改动与整份重算逐一对照 */
const LEAST={lines:1500,now:false},NONE=[],R=()=>globalThis.StudentAgeRemoteTalks,keepers=new WeakMap(),add=(m,k,v)=>{const s=m.get(k);if(s===undefined)m.set(k,v);else if(typeof s==='number'){if(s!==v)m.set(k,new Set([s,v]));}else s.add(v);},drop=(m,k,v)=>{const s=m.get(k);if(s===v||typeof s==='object'&&s.delete(v)&&!s.size)m.delete(k);},all=s=>s===undefined?NONE:typeof s==='number'?[s]:s;   // 大多只有一个，单独的一个直接记数
function keeperOf(doc){const info=R()?.info?.(doc?.talks);if(!info?.linkLog)return null;const k=keepers.get(info.base);if(k)return k;if(!LEAST.now||info.keys().length<LEAST.lines)return null;const fresh=new Keeper();keepers.set(info.base,fresh);return fresh;}
/* 打开大模组时先照旧整份算一遍，索引随后分段备好，每段只做一小会儿；备好以前仍用整份重算的办法。
   返回生成器，走完时给出与当时那份归属相同的归属表。小模组、已经备好的返回 null */
function prepare(doc,folders){const info=R()?.info?.(doc?.talks);if(!info?.linkLog||keepers.get(info.base)||info.keys().length<LEAST.lines)return null;return new Keeper().ready(doc,folders,info);}
/* 小表里与走向有关的几个字段：记住上次看到的，再看时只报变了的几行 */
class Watch{
 constructor(read){this.read=read;this.rows=new Map();this.base=null;this.odd=new Set();}
 look(table){
  const peek=globalThis.StudentAgeIndexedTalks?.peek?.(table),out=[],check=id=>{const row=peek?peek.row(id):table[id],now=row?this.read(row,id):null,was=this.rows.get(id)||null;if(now&&was&&now.every((v,i)=>sameList(v,was[i]))||!now&&!was)return;now?this.rows.set(id,now):this.rows.delete(id);out.push([id,was,now]);};
  if(peek&&peek.base===this.base){const odd=peek.touched();for(const id of new Set([...odd,...this.odd]))check(id);this.odd=odd;return out;}
  const has=peek?peek.has:id=>Object.hasOwn(table||{},id);for(const id of peek?peek.ids():Object.keys(table||{}))check(id);for(const id of [...this.rows.keys()])if(!has(id)){out.push([id,this.rows.get(id),null]);this.rows.delete(id);}
  this.base=peek?.base||null;this.odd=peek?peek.touched():new Set();return out;
 }
}
class Keeper{
 constructor(){this.clear();}
 clear(){
  this.talks=null;this.info=null;this.at=0;this.touched=new Set();this.node=new Map();this.into=new Map();this.listed=new Map();this.inner=new Map();
  this.options=new Watch(o=>[[...ids(o.talkId),...ids(o.talkId2)]]);this.events=new Watch(e=>[ids(e.talkId),ids(e.options)]);this.folders=new Watch(f=>[[Number(f.parentTalkId)],[...ids(f.talkIds),...[f.routerId,f.exitId,f.endId].filter(v=>v!=null).map(Number)]]);
  this.starts=new Map();this.startOf=new Map();this.asked=new Map();this.optionInto=new Map();this.reach=new Map();this.show=new Map();this.with=new Map();this.one=new Map();this.pending=new Set();this.last=null;this.index=null;this.mine=new Map();
 }
 goal(o){return this.options.rows.get(String(o))?.[0]||NONE;}
 single(e){let s=this.one.get(e);if(!s)this.one.set(e,s=[e]);return s;}
 /* 哪几句的连线可能变了：同一张表看记录，换了一张（撤销、复制过）就比较改动过的几句 */
 changed(info){
  if(info===this.info){const out=new Set();for(let i=this.at;i<info.linkLog.length;i++)out.add(info.linkLog[i][0]);this.at=info.linkLog.length;for(const id of out)this.touched.add(id);return out;}
  const out=this.info?new Set([...this.touched,...info.edited()]):new Set(info.keys());for(const id of info.edited())this.touched.add(id);this.info=info;this.at=info.linkLog.length;return out;
 }
 update(doc,folders){
  const info=R().info(doc.talks),first=!this.info,dirty=new Set(),relink=new Set();
  const come=this.tables(doc,folders,dirty,relink);if(first){this.info=info;this.at=info.linkLog.length;this.touched=new Set(info.edited());for(const key of info.keys())this.set(key,info);}
  else{for(const key of this.changed(info)){const id=Number(key);if(String(id)===key)relink.add(id);}for(const id of relink)this.place(id,info,dirty);}
  come(first);this.talks=doc.talks;const area=first?[...this.node.keys()]:[...this.closure(dirty)];if(area.length)this.measure(area);
 }
 /* 选项、事件、对话夹变了哪几条。返回的函数在句子接好以后再调用，它用得到选项的新去向 */
 tables(doc,folders,dirty,relink){
  const restart=new Set(),near=list=>{for(const t of list)dirty.add(t);};
  for(const [key,was,now]of this.folders.look(folders||{})){if(was){const p=was[0][0],m=this.inner.get(p);m?.delete(key);if(m&&!m.size)this.inner.delete(p);relink.add(p);}if(now){const p=now[0][0];let m=this.inner.get(p);if(!m)this.inner.set(p,m=new Map());m.set(key,now[1]);relink.add(p);}}
  for(const [key,was,now]of this.options.look(doc.options||{})){const o=Number(key),e=Math.floor(o/100);for(const t of was?.[0]||NONE){drop(this.optionInto,t,o);dirty.add(t);}for(const t of now?.[0]||NONE){add(this.optionInto,t,o);dirty.add(t);}for(const id of all(this.listed.get(o)))relink.add(id);for(const e of all(this.asked.get(o)))restart.add(e);}
  return first=>{const came=new Set();for(const [key,was,now]of this.events.look(doc.events||{})){const e=Number(key);if(!was!==!now)came.add(e);for(const o of was?.[1]||NONE)drop(this.asked,o,e);for(const o of now?.[1]||NONE)add(this.asked,o,e);restart.add(e);if(!now)for(const id of all(this.mine.get(e)))this.pending.add(id);}
  for(const e of restart){const row=this.events.rows.get(String(e)),old=this.starts.get(e)||NONE,now=row?[...row[0],...row[1].flatMap(o=>this.goal(o))]:NONE;for(const t of old)drop(this.startOf,t,e);for(const t of now)add(this.startOf,t,e);near(old);near(now);row?this.starts.set(e,now):this.starts.delete(e);}
  if(came.size&&!first){for(const id of this.node.keys())if(came.has(Math.floor(id/1000)))dirty.add(id);for(const key of this.options.rows.keys())if(came.has(Math.floor(Number(key)/100)))near(this.goal(key));}
  };
 }
 /* 第一次接上一句，不必登记变化 */
 set(key,info){const id=Number(key);if(String(id)!==key)return;const now=this.read(id,key,info);this.node.set(id,now);for(const o of now.opts)add(this.listed,o,id);for(const t of now.out)add(this.into,t,id);}
 *ready(doc,folders,info){
  const owners=doc.talkOwners||{},mark=info.linkLog.length,keys=info.keys();this.touched=new Set(info.edited());const come=this.tables(doc,folders,new Set(),new Set());yield;
  for(let i=0;i<keys.length;i++){if(info.has(keys[i]))this.set(keys[i],info);if(i%400===399)yield;}come(true);yield;
  const seen=new Set();let area=[];for(const id of this.node.keys()){if(seen.has(id))continue;const part=this.closure([id]);for(const x of part){seen.add(x);area.push(x);}if(area.length>=400){this.measure(area);area=[];yield;}}if(area.length)this.measure(area);yield;
  // 当时那份归属就是上一次算出的结果；走不到的、与走向对不上的几句下次再核对
  const root=new Map(),pending=new Set();let n=0;for(const k of Object.keys(owners)){const l=owners[k];if(l?.length){root.set(k,l);for(const e of l)add(this.mine,e,Number(k));}if(++n%800===0)yield;}n=0;for(const id of this.node.keys()){const r=this.reach.get(id);if(!r||!sameList(r,root.get(String(id))))pending.add(id);if(++n%1500===0)yield;}
  for(let i=mark;i<info.linkLog.length;i++)this.touched.add(info.linkLog[i][0]);this.info=info;this.at=mark;this.pending=pending;this.last=this.index=chart(root);keepers.set(info.base,this);return this.last;
 }
 read(id,key,info){const row=info.plain(key),read=row?k=>row[k]:k=>info.read(key,k),next=read('nextTalk'),other=read('nextTalk2'),option=read('option'),opts=option?.length?ids(option):NONE,inner=this.inner.get(id);let own=next?.length?ids(next):NONE;if(other?.length)own=[...own,...ids(other)];if(opts.length)own=[...own,...opts.flatMap(o=>this.goal(o))];return {own,opts,out:inner?[...own,...[...inner.values()].flat()]:own};}
 /* 重新接上这一句的去向：自己写的、选项的和对话夹的 */
 place(id,info,dirty){
  const key=String(id),was=this.node.get(id),now=info.has(key)?this.read(id,key,info):null;
  if(was&&now&&sameList(was.out,now.out)&&sameList(was.own,now.own)&&sameList(was.opts,now.opts))return;
  for(const o of was?.opts||NONE)drop(this.listed,o,id);for(const o of now?.opts||NONE)add(this.listed,o,id);for(const t of was?.out||NONE){drop(this.into,t,id);dirty.add(t);}for(const t of now?.out||NONE){add(this.into,t,id);dirty.add(t);}
  dirty.add(id);if(!was!==!now)for(const s of all(this.into.get(id)))dirty.add(s);if(now){this.node.set(id,now);return;}
  this.node.delete(id);this.pending.add(id);this.reach.delete(id);for(const e of this.show.get(id)||NONE)drop(this.with,e,id);this.show.delete(id);
 }
 /* 与这几句相连的整片 */
 closure(from){const seen=new Set(),todo=[];for(const id of from)if(this.node.has(id)&&!seen.has(id)){seen.add(id);todo.push(id);}while(todo.length){const id=todo.pop();for(const side of [this.node.get(id).out,all(this.into.get(id))])for(const t of side)if(!seen.has(t)&&this.node.has(t)){seen.add(t);todo.push(t);}}return seen;}
 has(e){return this.events.rows.has(String(e));}
 measure(area){
  const num=area,at=new Map(),n=num.length,out=new Array(n),near=new Set(),keys=new Set();for(let i=0;i<n;i++)at.set(num[i],i);let block=NaN;
  for(let i=0;i<n;i++){const id=num[i],list=[];for(const t of this.node.get(id).out){const k=at.get(t);if(k!==undefined)list.push(k);}out[i]=list;for(const e of all(this.startOf.get(id)))near.add(e);const e=Math.floor(id/1000);if(e!==block){block=e;if(this.has(e))near.add(e);}for(const o of all(this.optionInto.get(id))){const e=Math.floor(o/100);if(this.has(e)){near.add(e);keys.add(o);}}}
  const events=[...near].sort((a,b)=>a-b).map(id=>({id,starts:this.starts.get(id)||NONE})),G={at,num,out,events,optionTo:o=>this.goal(o),n},first=forward(G),beside=shown(null,G,first,[...keys]),names=(o,i)=>{const a=o.one[i];if(a<0)return null;const more=o.more.get(i);return more?[...new Set([events[a].id,...more.map(k=>events[k].id)])].sort((x,y)=>x-y):this.single(events[a].id);};
  for(let i=0;i<n;i++){const id=num[i],r=names(first.owners,i),s=names(beside,i),was=this.show.get(id);r?this.reach.set(id,r):this.reach.delete(id);if(!sameList(was,s)){for(const e of was||NONE)drop(this.with,e,id);for(const e of s||NONE)add(this.with,e,id);}s?this.show.set(id,s):this.show.delete(id);this.pending.add(id);}
 }
 /* fresh 是这一步新写的句子，先算作当前事件的 */
 sync(doc,folders,current,beforeIds,report){
  this.update(doc,folders);const before=doc.talkOwners||{},whole=!this.last||!charts.has(before)||charts.get(before).root!==charts.get(this.last).root,news=beforeIds&&doc.events[current]?beforeIds.fresh||this.info.keys().filter(k=>!beforeIds.has(k)):NONE,anchored=new Set(news.map(Number));if(report)report.anchored=anchored.size;
  const from=whole?this.node.keys():[...this.pending,...anchored,...before===this.last?NONE:apart(before,this.last).map(Number)],lost=whole?NONE:[...from].filter(id=>!this.node.has(id)),area=whole?new Set(from):this.closure(from),now=new Map(),prev=id=>anchored.has(id)?[Number(current)]:ids(before[id]),mine=id=>now.get(id)||this.reach.get(id),give=(id,e)=>{const l=mine(id);if(!l)now.set(id,this.single(e));else if(!l.includes(e))now.set(id,[...l,e].sort((a,b)=>a-b));},todo=new Map();
  for(const id of area)if(!this.reach.has(id)&&(!this.show.has(id)||anchored.has(id))){for(const e of prev(id))if(this.has(e)){const l=todo.get(e);if(l)l.push(id);else todo.set(e,[id]);}}
  for(const [e,list]of todo){const seen=new Set();while(list.length){const id=list.pop();if(seen.has(id)||this.reach.has(id))continue;seen.add(id);give(id,e);for(const t of this.node.get(id).out)if(this.node.has(t))list.push(t);}}
  for(const id of anchored)if(this.node.has(id))for(const e of prev(id))if(this.has(e))give(id,e);
  // 别处改写过整张表：重算以后仍接在原来的底子上，之后与已保存的那一份比较才不用逐句看
  if(whole&&this.last){const at=charts.get(this.last),changes=[];for(const id of area){const l=mine(id);if(l&&!sameList(at.value(String(id)),l))changes.push([String(id),l]);}for(const k of new Set([...at.root.keys(),...at.over.keys()]))if(at.value(k)!==undefined&&!mine(Number(k)))changes.push([k,null]);doc.talkOwners=redraw(this.last,changes);}
  else if(whole){const root=new Map();this.mine=new Map();for(const id of area){const l=mine(id);if(l){root.set(String(id),l);for(const e of l)add(this.mine,e,id);}}this.index=doc.talkOwners=chart(root);}
  else{const changes=[];for(const id of lost)if(before[id]!==undefined)changes.push([String(id),null]);for(const id of area){const k=String(id),l=mine(id);if(!sameList(before[k],l))changes.push([k,l??null]);}if(changes.length)doc.talkOwners=redraw(before,changes);}
  this.pending=anchored;this.last=doc.talkOwners;this.point(doc.talkOwners);return this;
 }
 /* 每个事件有哪几句：跟着归属表的版本走 */
 point(map){
  if(map===this.index)return true;const keys=this.index&&apart(map,this.index);if(!charts.has(map))return false;
  if(keys)for(const k of keys){const id=Number(k);for(const e of this.index[k]||NONE)drop(this.mine,e,id);for(const e of map[k]||NONE)add(this.mine,e,id);}
  else{this.mine=new Map();const {root,over,value}=charts.get(map);for(const k of new Set([...root.keys(),...over.keys()]))for(const e of value(k)||NONE)add(this.mine,e,Number(k));}
  this.index=map;return true;
 }
 /* 显示在事件旁边的句子，加上归它所有的。want 为 null 时是所有仍在的事件 */
 shownWith(want,owners){
  if(owners&&!this.point(owners))return null;const out=[],seen=new Set(),take=m=>{const part=[];for(const e of want===null?[...m.keys()].filter(e=>this.has(e)):[want])for(const id of all(m.get(e)))if(!seen.has(id)){seen.add(id);part.push(id);}out.push(...part.sort((a,b)=>a-b));};take(this.with);if(owners)take(this.mine);return new Set(out);
 }
 display(){return Object.fromEntries(this.show);}
 /* 从这几句开始往下走，经过的先后：下一句、另一条去向、各选项的去向，走过的不再走。不含对话夹 */
 walk(starts){const seen=new Set(),out=[],stack=starts.slice().reverse();while(stack.length){const id=Number(stack.pop());if(seen.has(id))continue;const n=this.node.get(id);if(!n)continue;seen.add(id);out.push(id);for(let i=n.own.length-1;i>=0;i--)stack.push(n.own[i]);}return out;}
 /* 只属于这一个事件的句子也在其中，次序不定 */
 mineOf(event,owners){return this.point(owners)?[...all(this.mine.get(Number(event)))]:null;}
}
return {ownership,display,sync,plan,order,interactionTalks,keeperOf,prepare,same,delta,redraw:(map,rows)=>{const c=charts.get(map);if(!c)return rows;const changes=[];for(const k of Object.keys(rows))if(!sameList(c.value(k),rows[k]))changes.push([k,rows[k]]);for(const k of new Set([...c.root.keys(),...c.over.keys()]))if(c.value(k)!==undefined&&!rows[k])changes.push([k,null]);return redraw(map,changes);},pack,revive,rename,isChart:v=>charts.has(v),LEAST};});
