'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),{performance}=require('node:perf_hooks');
const I=require('../indexed-talks.js'),root=path.join(__dirname,'..'),app=fs.readFileSync(path.join(root,'app.js'),'utf8');
let proxies=0,requests=0;
function CountedProxy(target,handler){proxies++;return new Proxy(target,handler);}CountedProxy.revocable=Proxy.revocable;
const remoteBox={module:{exports:{}},Proxy:CountedProxy,TextEncoder};vm.runInNewContext(fs.readFileSync(path.join(root,'remote-talks.js'),'utf8'),remoteBox);const R=remoteBox.module.exports;
const ids=value=>Array.isArray(value)?value.map(Number).filter(Number.isFinite):[],take=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b));
const orderExpression=app.match(/const storedOrder=([^;]+);/)[1],graphSource=take('function links(t)', '// One render pass');
const plain=value=>JSON.parse(JSON.stringify(value));
function make(rows){return R.create({version:1,generation:'load-order',ids:Object.keys(rows),summaries:Object.fromEntries(Object.entries(rows).map(([id,row])=>[id,{record:row,fields:Object.keys(row),excerpt:'摘要 '+id,hasText:true}]))},()=>{requests++;throw Error('order/reference mount must not request bodies');},'r');}
function box(talks){const value={S:{doc:{talks,options:{7:{id:7,talkId:[3],talkId2:[4]}},events:{1:{id:1,talkId:[1]}}}},Remote:R,ids,values:value=>Object.values(value||{}),eventRoots:event=>ids(event.talkId),Proxy:CountedProxy};vm.createContext(value);vm.runInContext(graphSource,value);return value;}
const small={1:{id:1,nextTalk:[2],option:[7]},2:{id:2,nextTalk:[3]},3:{id:3,nextTalk:[1]},4:{id:4,nextTalk:[]}};
for(const talks of [plain(small),I.create(Object.entries(small).map(([id,row])=>[id,JSON.stringify(row)])),make(small)]){
 const b=box(talks);assert.deepEqual(Array.from(b.graphOrder([1,1,999])),[1,2,3,4]);
 b.data={order:[1,999,4,2]};assert.deepEqual(Array.from(vm.runInContext(orderExpression,b)),[1,4,2]);
 if(R.info(talks)){talks[2].nextTalk=[4];delete talks[3];assert.deepEqual(Array.from(b.graphOrder([1])),[1,2,4]);}
}
// Reproduce the old production storedOrder check, then execute the current
// production expression and complete initialOrder traversal on a true 500k
// Remote directory. Counting Proxy constructions observes retained handles
// without adding a production debug API.
const size=500000,fields=['id','nextTalk','content'],keys=[],summaries={};
for(let id=1;id<=size;id++){keys.push(String(id));summaries[id]={record:{id,nextTalk:id<size?[id+1]:[]},fields,excerpt:'摘要',hasText:true};}
const descriptor={version:1,generation:'large-load-order',ids:keys,summaries},makeLarge=()=>R.create(descriptor,()=>{requests++;throw Error('body read');},'r');
let baselineTable=makeLarge(),baseline=box(baselineTable);baseline.data={order:Array.from({length:size},(_,i)=>i+1).concat(size+1)};global.gc?.();proxies=0;
const baselineMemory=process.memoryUsage().heapUsed,startBaseline=performance.now(),oldOrder=vm.runInContext('ids(data.order).filter(id=>S.doc.talks[id])',baseline);
assert.equal(oldOrder.length,size);assert.equal(proxies,size);assert.throws(()=>assert.equal(proxies,0),'the old expression fails the zero-handle regression');
const old={proxyConstructions:proxies,ms:Number((performance.now()-startBaseline).toFixed(2)),heapGrowthWithinSynchronousCallMiB:Number(((process.memoryUsage().heapUsed-baselineMemory)/1048576).toFixed(2))};baseline=null;baselineTable=null;global.gc?.();
const table=makeLarge(),current=box(table);current.data={order:Array.from({length:size},(_,i)=>i+1).concat(size+1)};global.gc?.();proxies=0;
const memory=process.memoryUsage().heapUsed,start=performance.now(),ordered=vm.runInContext(orderExpression,current);assert.equal(ordered.length,size);assert.equal(proxies,0);
const initial=current.initialOrder();assert.equal(initial.length,size);assert.equal(initial[0],1);assert.equal(initial[size-1],size);assert.equal(proxies,1,'only the metadata routing view is allocated');
const newOrder={proxyConstructions:proxies,ms:Number((performance.now()-start).toFixed(2)),heapGrowthWithinSynchronousCallMiB:Number(((process.memoryUsage().heapUsed-memory)/1048576).toFixed(2))};
assert.equal(requests,0);
console.log('REMOTE_LOAD_ORDER_OK '+JSON.stringify({rows:size,...newOrder}));
