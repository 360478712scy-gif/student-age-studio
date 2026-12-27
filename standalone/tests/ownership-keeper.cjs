'use strict';
// A large mod works out only the pieces of the story an edit touched. After every random edit the kept answer must be
// what the full calculation gives: who owns each line, which lines are shown beside each event, and the order they come in.
const assert=require('node:assert/strict'),R=require('../remote-talks.js'),I=require('../indexed-talks.js'),O=require('../event-ownership.js');
globalThis.StudentAgeRemoteTalks=R;globalThis.StudentAgeIndexedTalks=I;globalThis.StudentAgeEventOwnership=O;const usual={...O.LEAST};Object.assign(O.LEAST,{lines:0,now:true});
const plain=v=>JSON.parse(JSON.stringify(v)),rounds=Number(process.env.OWNERSHIP_ROUNDS)||260;
let seed=1;const rnd=()=>(seed=(seed*1103515245+12345)%2147483648)/2147483648,int=n=>Math.floor(rnd()*n),pick=a=>a[int(a.length)],some=(p,k,from)=>rnd()<p?Array.from({length:1+int(k)},()=>rnd()<.92?pick(from):5000+int(4)):[];
const remote=rows=>R.create(plain({version:1,generation:'keeper-'+seed,ids:Object.keys(rows),summaries:Object.fromEntries(Object.entries(rows).map(([id,{content,...record}])=>[id,{record,fields:Object.keys(rows[id]),excerpt:content,hasText:!!content}]))}),()=>{throw Error('no text is needed');},'r');
// The plain rules of app.js before lines were indexed by event.
const shown=(doc,display,owners,want)=>{const allowed=new Set(),take=(id,l)=>{if(want===null?l.some(e=>doc.events[e]):l.includes(want))allowed.add(Number(id));};for(const [id,l]of Object.entries(display))take(id,l);for(const [id,l]of Object.entries(owners))take(id,l);return [...allowed];};
// Reading order as app.js walks it: next line, the other way, then where each option leads. Folders are not followed.
const walk=(doc,starts)=>{const seen=new Set(),out=[],stack=starts.slice().reverse(),ids=v=>(v||[]).map(Number);while(stack.length){const id=stack.pop(),t=doc.talks[id];if(seen.has(id)||!t)continue;seen.add(id);out.push(id);const next=[...ids(t.nextTalk),...ids(t.nextTalk2)];for(const o of ids(t.option)){const row=doc.options[o];if(row)next.push(...ids(row.talkId),...ids(row.talkId2));}stack.push(...next.reverse());}return out;};
let steps=0;
for(let round=1;round<=rounds;round++){
 seed=round*7919;const EV=Array.from({length:5},(_,i)=>1000+i),events=EV.filter(()=>rnd()<.7),lineId=()=>rnd()<.85?pick(EV)*1000+1+int(9):1+int(40),optId=()=>rnd()<.85?pick(EV)*100+1+int(6):7+int(9),pool=[...new Set(Array.from({length:4+int(26)},lineId))],opts=[...new Set(Array.from({length:int(9)},optId))];
 const line=id=>({id,content:'句',nextTalk:some(.7,2,pool),nextTalk2:some(.12,1,pool),option:opts.length?some(.25,2,opts):[]}),rows=Object.fromEntries(pool.map(id=>[id,line(id)]));
 const wide=rnd()<.4,table=o=>wide?I.create(Object.entries(o).map(([id,row])=>[id,JSON.stringify(row)])):o;
 let doc={talks:remote(rows),options:table(Object.fromEntries(opts.map(id=>[id,{id,talkId:some(.7,2,pool),talkId2:some(.2,1,pool)}]))),events:table(Object.fromEntries(events.map(id=>[id,{id,talkId:some(.85,2,pool),options:opts.length&&rnd()<.2?[pick(opts)]:[]}]))),talkOwners:Object.fromEntries(pool.filter(()=>rnd()<.2).map(id=>[id,[pick(EV)]]))},folders={},current=pick(EV);
 const past=[],check=(fresh,name)=>{
  const {talks,...rest}=doc,text=plain(rest),full={talks:null,options:text.options,events:text.events,talkOwners:{}};full.talks=Object.fromEntries(Object.keys(doc.talks).map(id=>[id,{nextTalk:plain(doc.talks[id].nextTalk||[]),nextTalk2:plain(doc.talks[id].nextTalk2||[]),option:plain(doc.talks[id].option||[])}]));
  const previous={...text.talkOwners},anchor=doc.events[current]&&fresh?fresh.map(Number):[];for(const id of anchor)previous[id]=[current];const owners=O.ownership(full,folders,previous,anchor),display=O.display(full,folders),report={};
  const keeper=O.sync(doc,folders,current,fresh?{fresh,has:id=>!fresh.includes(id)}:undefined,report);assert.equal(typeof keeper.shownWith,'function');
  const at=`round ${round}, ${name}`;assert.deepEqual(plain(doc.talkOwners),plain(owners),at+': owners');assert.deepEqual(plain(keeper.display()),plain(display),at+': display');for(const want of [...EV,null])assert.deepEqual([...keeper.shownWith(want,doc.talkOwners)],shown(full,display,owners,want),at+': lines of '+want);
  const from=Object.values(full.events).flatMap(e=>(e.talkId||[]).map(Number));assert.deepEqual(keeper.walk(from),walk(full,from),at+': reading order');
  assert.equal(report.anchored,anchor.length);assert.deepEqual(Object.keys(doc.talkOwners).length,Object.keys(owners).length);steps++;
 };
 check(null,'first');
 for(let step=0;step<14;step++){
  const info=R.info(doc.talks),mark=info.linkLog.length,keys=Object.keys(doc.talks);let name='',fresh=[];const kind=int(15);
  if(kind<3&&keys.length){const t=doc.talks[pick(keys)];name='link';t[pick(['nextTalk','nextTalk2'])]=some(.8,2,pool);}
  else if(kind===3&&keys.length&&opts.length){name='options of a line';doc.talks[pick(keys)].option=some(.7,2,opts);}
  else if(kind<6){const id=lineId();name='new line '+id;pool.push(id);doc.talks[id]=line(id);}
  else if(kind===6&&keys.length){const id=pick(keys);name='deleted '+id;delete doc.talks[id];}
  else if(kind===7){const id=optId();name='option '+id;opts.push(id);doc.options[id]={id,talkId:some(.8,2,pool),talkId2:some(.2,1,pool)};}
  else if(kind===8&&opts.length){name='option gone';delete doc.options[pick(opts)];}
  else if(kind===9){const id=pick(EV);name='event '+id;doc.events[id]={id,talkId:some(.8,2,pool),options:opts.length&&rnd()<.3?[pick(opts)]:[]};}
  else if(kind===10){const id=pick(EV);name='event gone '+id;delete doc.events[id];}
  else if(kind===11&&keys.length){name='folder';folders={...folders,['f'+int(4)]:{parentTalkId:pick(pool),talkIds:some(.8,3,pool),...(rnd()<.4?{kind:'condition',routerId:pick(pool),exitId:pick(pool),endId:pick(pool)}:{})}};}
  else if(kind===12){name='folder gone';folders={...folders};delete folders['f'+int(4)];}
  else if(kind===13&&past.length){const p=pick(past);name='undo';doc=I.clone(p.doc);folders=plain(p.folders);}
  else if(keys.length){name='several at once';for(let i=0;i<3;i++){const id=pick(keys);if(doc.talks[id])doc.talks[id].nextTalk=some(.8,2,pool);}current=pick(EV);const id=lineId();if(!doc.talks[id]){pool.push(id);doc.talks[id]=line(id);}}
  const now=R.info(doc.talks);if(now===info)fresh=info.born(mark);
  // sometimes the answer is read before ownership is worked out again, as drawing the list does
  if(rnd()<.3)O.keeperOf(doc).update(doc,folders);if(rnd()<.12)doc.talkOwners=plain(doc.talkOwners);
  check(rnd()<.85?fresh:null,'step '+step+' '+name);if(rnd()<.4)past.push({doc:I.clone(doc),folders:plain(folders)});
 }
}
// Versions stay apart: writing to one, or to a copy, leaves the others alone.
{const doc={talks:remote({1001:{id:1001,content:'a',nextTalk:[1002]},1002:{id:1002,content:'b',nextTalk:[]}}),options:{},events:{1:{id:1,talkId:[1001]}},talkOwners:{}};O.sync(doc,{});const first=doc.talkOwners;doc.talks[1003]={id:1003,content:'c',nextTalk:[]};doc.talks[1002].nextTalk=[1003];O.sync(doc,{},1,{fresh:['1003'],has:id=>id!=='1003'});assert.notEqual(doc.talkOwners,first);assert.deepEqual([plain(first),plain(doc.talkOwners)],[{1001:[1],1002:[1]},{1001:[1],1002:[1],1003:[1]}]);
 assert.deepEqual(O.delta(doc.talkOwners,first),{set:{1003:[1]},remove:[]});assert.deepEqual(O.delta(first,doc.talkOwners),{set:{},remove:['1003']});assert.equal(O.delta(first,I.clone(first)),null);assert.equal(O.delta(first,{}),undefined);assert.equal(O.same(first,I.clone(first)),true);
 const copy=I.clone(doc).talkOwners;copy[1001]=[9];delete copy[1002];assert.deepEqual([doc.talkOwners[1001],doc.talkOwners[1002],copy[1001],copy[1002],'1002'in copy],[[1],[1],[9],undefined,false]);
 const kept=doc.talkOwners,steady=O.sync(doc,{},1,{fresh:[],has:()=>true});assert(steady);assert.equal(doc.talkOwners,kept,'nothing changed: the same version');
 const named=O.rename(kept,{talks:{1001:1002,1002:1001},events:{1:7}},e=>e===1?7:e);assert.deepEqual(plain(named),{1001:[7],1002:[7],1003:[7]});assert.equal(O.rename(kept,{talks:{1001:1003}},e=>e),null,'a number still in use is left to the slow way');}
// A large mod opens with the plain calculation and the index is built a little at a time while editing goes on.
O.LEAST.now=false;let built=0;for(let round=1;round<=120;round++){
 seed=round*15485863;const EV=[1000,1001,1002,1003],pool=[...new Set(Array.from({length:30+int(500)},()=>pick(EV)*1000+1+int(300)))],line=id=>({id,content:'句',nextTalk:some(.8,1,pool),nextTalk2:some(.1,1,pool),option:rnd()<.05?[pick(EV)*100+int(5)]:[]}),doc={talks:remote(Object.fromEntries(pool.map(id=>[id,line(id)]))),options:Object.fromEntries(EV.flatMap(e=>[0,1,2].map(i=>[e*100+i,{id:e*100+i,talkId:some(.7,2,pool)}]))),events:Object.fromEntries(EV.slice(int(2)).map(id=>[id,{id,talkId:some(.9,2,pool)}])),talkOwners:{}};let folders={};
 const edit=()=>{const k=int(6),id=pick(pool),fresh=[];if(k<2&&doc.talks[id])doc.talks[id].nextTalk=some(.8,1,pool);else if(k===2){const n=pick(EV)*1000+301+int(90);if(!doc.talks[n]){pool.push(n);doc.talks[n]=line(n);fresh.push(String(n));}}else if(k===3)delete doc.talks[id];else if(k===4){const o=pick(EV)*100+int(5);doc.options[o]={id:o,talkId:some(.8,2,pool)};}else folders={...folders,['f'+int(3)]:{parentTalkId:id,talkIds:some(.9,3,pool)}};return fresh;},set=()=>{const info=R.info(doc.talks),mark=info.linkLog.length;edit();const fresh=info.born(mark);O.sync(doc,folders,1001,{fresh,has:id=>!fresh.includes(id)});return fresh;};
 O.sync(doc,folders);const saved=doc.talkOwners;for(let i=int(3);i>0;i--)set();assert.equal(O.keeperOf(doc),null);const start=doc.talkOwners,job=O.prepare(doc,folders);let end;for(;;){const step=job.next();if(step.done){end=step.value;break;}if(rnd()<.25)set();}
 assert(O.isChart(end));assert.deepEqual(plain(end),plain(start),'round '+round+': the kept version is the one it started from');doc.talkOwners=doc.talkOwners===start?end:O.redraw(end,doc.talkOwners);assert.deepEqual(plain(O.redraw(end,saved)),plain(saved));assert(O.keeperOf(doc));
 for(let i=0;i<4;i++){const before=plain(doc.talkOwners),fresh=set(),full={talks:Object.fromEntries(Object.keys(doc.talks).map(id=>[id,{nextTalk:plain(doc.talks[id].nextTalk||[]),nextTalk2:plain(doc.talks[id].nextTalk2||[]),option:plain(doc.talks[id].option||[])}])),options:doc.options,events:doc.events,talkOwners:{}};for(const id of doc.events[1001]?fresh:[])before[id]=[1001];assert.deepEqual(plain(doc.talkOwners),plain(O.ownership(full,folders,before,doc.events[1001]?fresh.map(Number):[])),'round '+round+': after the index is ready');assert.deepEqual(plain(O.keeperOf(doc).display()),plain(O.display(full,folders)));built++;}
}
Object.assign(O.LEAST,usual);console.log('ownership keeper: '+(steps+built)+' edits agree with the full calculation');
