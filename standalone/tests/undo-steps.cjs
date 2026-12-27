'use strict';
// The record of steps that the pages share: a step somebody else has overtaken is dropped instead of announcing what it does not
// do, and a step of the story that was made on another page keeps its place there. No screen, made-up rows only.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const file=path.join(__dirname,'..','desk-store.js'),window={Desk:{api:async()=>({}),nameOf:r=>r?.title||'',save:{}}};
vm.compileFunction(fs.readFileSync(file,'utf8'),['window','dispatchEvent','CustomEvent'],{filename:file})(window,()=>true,class{});
const {Work}=window.Desk,T='StoryOutlineCfg',row=(...events)=>({1:{id:1,title:'线',events}});
const set=(w,rows,label,where)=>w.edit(()=>{w.now={...w.now,[T]:rows};},label,null,where);

{ // A chapter is added here; before it is taken back, its event is noted in it elsewhere.
 const w=Work.of('a'),a={key:'a',title:'甲'},b={key:'b',title:'乙'};w.take(T,row(a));set(w,row(a,b),'添加章节');set(w,{1:{...row(a,b)[1],title:'新名'}},'修改名称');
 w.settle({...w.now},{[T]:{1:{...row(a,b)[1],title:'新名'}}},'r1');w.take(T,{1:{...row(a,{...b,link:7})[1],title:'新名'}});
 assert.deepEqual(w.past.map(e=>e.label),['修改名称'],'the chapter stays whatever is taken back: there is no step for it any more');
 w.step(true);assert.equal(w.now[T][1].title,'线');assert.deepEqual(w.now[T][1].events.map(e=>[e.key,e.link||0]),[['a',0],['b',7]]);assert.equal(w.step(true),null);
}
{ // Events made from an outline: one step in both records. What is written elsewhere meanwhile stays when it is taken back.
 const w=Work.of('b'),a={key:'a',title:'甲',plot:'一'};w.take(T,row(a));set(w,row({...a,link:7}),'新建事件',{page:'outline',join:5});w.settle({...w.now},{[T]:row({...a,link:7})},'r1');w.take(T,row({...a,link:7,plot:'别处改过'}));
 const e=w.step(true);assert.deepEqual([e.where.join,w.now[T][1].events],[5,[{...a,plot:'别处改过'}]]);w.step(false);assert.equal(w.now[T][1].events[0].link,7);
}
{ // A step that has no rows of its own only marks the page it belongs to.
 const w=Work.of('c');w.take(T,row({key:'a'}));w.tie('更新事件设置',{page:'outline',join:9});w.take(T,row({key:'a',plot:'别处'}));assert.equal(w.past.length,1);const before=w.now[T],e=w.step(true);assert.deepEqual([e.where,w.now[T]],[{page:'outline',join:9},before]);assert.equal(w.future.length,1);
}
console.log('ok');
