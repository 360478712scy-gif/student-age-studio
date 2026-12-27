'use strict';
// The chapter of an outline beside the writing page: paragraphs, the marks on them and what happens to both when the text
// changes here, in another window or by an assistant; and how pasted text becomes chapters. No screen, made-up text only.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.join(__dirname,'..'),any=()=>new Proxy(function(){},{get:(_,k)=>k===Symbol.toPrimitive?()=>'':k===Symbol.iterator?function*(){}:k==='then'?undefined:any(),apply:any,construct:()=>any(),set:()=>true});
const heard={},works=new Map(),work=id=>{let w=works.get(id);if(!w)works.set(id,w={now:{},past:[],future:[],listeners:new Set(),edit(fn){fn();}});return w;};
const window={STUDIO_CURRENT_PROJECT:()=>'m',Desk:{esc:v=>String(v??''),ico:()=>'',strip:v=>String(v??''),page(){},logic:{},calendar:{grades:[]},Work:{of:work},debounce:f=>f}};
const names=new Proxy({window,addEventListener:(k,f)=>{(heard[k]??=[]).push(f);},document:new Proxy({getElementById:()=>null,addEventListener(){}},{get:(o,k)=>o[k]??any()})},{has:(o,k)=>k in o||!(k in globalThis),get:(o,k)=>k in o||typeof k==='symbol'?o[k]:any()});
for(const file of ['story-plot.js','page-outline.js'])vm.compileFunction('with(names){'+fs.readFileSync(path.join(root,file),'utf8')+'\n}',['names'],{filename:path.join(root,file)})(names);
const {split,follow,seat,carry,progress}=window.Desk.plot,{parse,changes,merged}=window.Desk.outline;
const PLOT=['放学后的走廊，办公室已经锁门。','她靠在窗边看操场，先开口问了一句。','她提议去天台看一眼。','两人看操场亮灯。'].join('\n'),mark=(n,more={})=>({key:'m'+n,text:split(PLOT)[n],at:n,line:5000+n,...more}),on=(plot,marks)=>seat(split(plot),marks).seats.map(m=>m?m.key[0]==='m'&&m.line?m.line-5000:'?':'-').join('');
const checks=[],check=(name,fn)=>checks.push([name,fn]);

check('a mark sits on its paragraph and counts',()=>{assert.equal(on(PLOT,[mark(1),mark(3)]),'-1-3');assert.deepEqual(progress({plot:PLOT+'\n\n',marks:[mark(1)]}),{all:4,done:1});assert.deepEqual(progress({}),{all:0,done:0});});
check('typing in a paragraph, clearing the others or writing between them leaves the marks where they were',()=>{
 let plot=PLOT,marks=[mark(0),mark(2)];const go=next=>{marks=carry(plot,next,marks);plot=next;};
 for(const c of '，声音很轻')go(plot.replace('一眼',c+'一眼'));assert.equal(on(plot,marks),'0-2-');assert.equal(marks[1].text,split(plot)[2]);
 go(plot.replace('\n两人','\n新的一段。\n两人'));assert.equal(on(plot,marks),'0-2--');go('开头。\n\n'+plot);assert.equal(on(plot,marks),'--0-2--');
 for(let t=split(plot)[2];t;t=t.slice(0,-1))go(plot.replace(t,t.slice(0,-1)));assert.equal(marks.length,1,'a paragraph that was emptied is no longer written');
});
check('split in two both halves are written, joined again it is one',()=>{const cut=PLOT.replace('窗边看','窗边\n看'),two=carry(PLOT,cut,[mark(1)]);assert.equal(on(cut,two),'-11--');assert.equal(new Set(two.map(m=>m.key)).size,2);const one=carry(cut,PLOT,two);assert.equal(on(PLOT,one),'-1--');assert.equal(one.length,1);assert.equal(on(PLOT.replace('。\n她靠','。她靠'),carry(PLOT,PLOT.replace('。\n她靠','。她靠'),[mark(1)])),'1--');});
check('a new paragraph is not taken for a part of a written one',()=>{const next=PLOT+'\n她';assert.equal(on(next,carry(PLOT,next,[mark(1)])),'-1---');});
check('moving paragraphs takes their marks along',()=>{const [a,b,c,d]=split(PLOT),next=[c,a,b,d].join('\n');assert.equal(on(next,carry(PLOT,next,[mark(0),mark(2)])),'20--');});
check('changed elsewhere, a mark finds the paragraph that is most like it, or waits',()=>{const next=['走廊尽头的灯坏了。',...split(PLOT)].join('\n').replace('先开口问了一句','轻声问了一句话').replace('两人看操场亮灯。','完全不同的结尾。'),{seats,left}=seat(split(next),[mark(1),mark(3)]);assert.equal(seats.findIndex(Boolean),2);assert.deepEqual(left.map(m=>m.key),['m3']);const later=carry(next,next+'\n再补一段。',[mark(1),mark(3)]);assert.equal(on(PLOT,later),'-1-3','the text came back');});
check('the same paragraph ticked off in two windows does not tick off another one',()=>assert.equal(on('天台的风很大。\n天台的风很小。',[{key:'ma',text:'天台的风很大。',line:5001},{key:'mb',text:'天台的风很大。',line:5002}]),'1-'));
check('two paragraphs of the same words keep their own mark',()=>assert.equal(on('……\n她笑了。\n……',[{key:'m',text:'……',at:2,line:5002}]),'--2'));
check('every line is followed once',()=>{for(let seed=1,r=n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return Math.floor(seed/256)%n;},k=0;k<4000;k++){const a=Array.from({length:r(7)},()=>'甲乙丙丁戊'.slice(0,r(5))),b=a.slice();for(let i=r(4);i>0;i--)r(2)?b.splice(r(b.length+1),0,'新'+r(3)):b.splice(r(b.length+1),1);const f=follow(a,b).filter(i=>i>=0);assert.equal(new Set(f).size,f.length);if(JSON.stringify(a)===JSON.stringify(b))assert.deepEqual(f,a.map((_,i)=>i));}});

check('marks follow the numbers of their lines, in what can be undone as well',()=>{
 const w=work('m'),row=marks=>({events:[{key:'a',marks},{key:'b'}]});w.now={StoryOutlineCfg:{1:row([{key:'m1',text:'一',line:7001},{key:'m2',text:'二',line:7002},{key:'m3',text:'三',line:8001}])}};w.past=[{rows:[['StoryOutlineCfg','1',undefined,row([{key:'m1',text:'一',line:7003}])],['ItemCfg','1',{id:1},{id:1}]]}];
 for(const f of heard['studio-lines-renumbered'])f({detail:{7001:7000,7003:7002}});
 assert.deepEqual(w.now.StoryOutlineCfg[1].events[0].marks.map(m=>m.line),[7000,undefined,8001],'the number of a line that is gone went to another one');assert.equal(w.past[0].rows[0][3].events[0].marks[0].line,7002);
});

check('names, one on each line',()=>{assert.equal(parse('天台的风\n雨天借伞\n\n值日生\n毕业').length,4,'an empty line between names');assert.deepEqual(parse('天台的风\n2、雨天借伞\n\n- 值日生').map(c=>c.title),['天台的风','雨天借伞','值日生']);assert.deepEqual(parse('10:30 集合\n11:00 出发').map(c=>c.title),['10:30 集合','11:00 出发']);assert.deepEqual([...parse('天台的风：放学后遇到她，她说风很好。')],[{title:'天台的风',plot:'放学后遇到她，她说风很好。'}]);});
check('a sentence is no name: its first clause is, and all of it stays in the plot',()=>{assert.deepEqual([...parse('1. 主角在门口看见一线光，敲门以后才知道她还没走。\n2. 两人一起找螺丝。\n3. 再见，夏天\n4. 你是谁？')],[{title:'主角在门口看见一线光',plot:'主角在门口看见一线光，敲门以后才知道她还没走。'},{title:'两人一起找螺丝',plot:'两人一起找螺丝。'},{title:'再见，夏天',plot:''},{title:'你是谁？',plot:''}]);});
check('numbered headings with text between them',()=>{const got=parse('《天台篇》大纲\n第一章 天台的风\n1. 开场\n2. 转折\n\n第二章：雨天借伞\n共用一把伞。\n第三章\n值日生的秘密\n黑板上有一行字。');assert.equal(got.name,'《天台篇》大纲');assert.deepEqual([...got],[{title:'天台的风',plot:'1. 开场\n2. 转折'},{title:'雨天借伞',plot:'共用一把伞。'},{title:'值日生的秘密',plot:'黑板上有一行字。'}]);});
check('blocks between empty lines, and long lines whose words are all kept',()=>{assert.deepEqual([...parse('天台的风\n在天台遇到她。\n\n雨天借伞\n共用一把伞。\n没有说话。')],[{title:'天台的风',plot:'在天台遇到她。'},{title:'雨天借伞',plot:'共用一把伞。\n没有说话。'}]);const long='放学后的走廊里，主角抱着投影仪的遥控器，办公室已经锁门，两个人站在窗边说了几句话。';assert.deepEqual([...parse(long)],[{title:'放学后的走廊里',plot:long}]);});
check('which event a chapter became and what is ticked off is no change of the outline, and a version that waits does not turn it back',()=>{
 const now={id:1,title:'线',state:'已确认',events:[{key:'a',plot:'一',link:7,marks:[{key:'m',text:'一'}]}],next:{title:'线',events:[{key:'a',plot:'一\n二',link:6},{key:'b',plot:'三'}]}},all=merged(now);
 assert.deepEqual(all.events,[{key:'a',plot:'一\n二',link:7,marks:[{key:'m',text:'一'}]},{key:'b',plot:'三'}]);assert.deepEqual(changes(now,{...now,events:[{key:'a',plot:'一'}]}),[]);
});
for(const [name,fn]of checks)try{fn();}catch(error){console.error('✗ '+name);throw error;}
console.log(checks.length+' checks passed');
