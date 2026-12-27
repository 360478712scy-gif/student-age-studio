'use strict';
// Where a story leads after lines, options and branches were added, moved and removed with the editor's own commands.
// Beside the real document the random runs keep the script as its author sees it: a lane of lines, and one more lane
// for every option and every branch. After each command every line must lead where that picture says, so no line can
// lose its way in and no option its target. Made-up stories in memory only.
const assert=require('node:assert/strict'),vm=require('node:vm');
const T=require('../timeline.js'),B=require('../branches.js'),Owners=require('../event-ownership.js'),I=require('../indexed-talks.js'),{app}=require('./app-parts.cjs');
const Remote=globalThis.StudentAgeRemoteTalks=I.Remote,ids=v=>Array.isArray(v)?v.map(Number).filter(Number.isFinite):[];
const COMMANDS=app('displayMemo','displayKept','linkStamp','cacheEventDisplay','eventDisplay','syncOwnership','shownWith','talk','links','graphOrder','eventRoots','inOrder','visibleIds','freshLines',
 'mutate','blankLine','deadEnd','currentEndings','carryEndings','closeEnds','rowDelta','normalizeTalk','continuationTalk','applyTyped','conditionFolderIndex','branchBlock','blockEnd',
 'addTalk','addAfterBranches','folderDescription','takeFolder','addFolderTalk','addOption','deleteOption','deleteTalkChecked','deleteFolder',
 'reorderTalk','moveTalk','moveTalkToFolder','setFolderContinuation','setFolderFailure');
/* The table a large mod uses: lines are proxies over their JSON text. */
const segmented=rows=>Remote.create({version:1,generation:'g',ids:Object.keys(rows),summaries:Object.fromEntries(Object.entries(rows).map(([id,{content,...record}])=>[id,{record,fields:Object.keys(rows[id]),excerpt:content,hasText:!!content}]))},
 async(_,body)=>({generation:'g',revision:'r1',rows:body.ids.map(id=>[id,JSON.stringify(rows[id])]),remaining:[]}),'r1');

/* One event whose lines follow each other, and the editor's commands on it. */
async function story(words,store=rows=>rows){
 const texts=words.split(' '),none=()=>{};let line=100,option=1000;
 const talks=store(Object.fromEntries(texts.map((content,i)=>[i+1,{id:i+1,content,nextTalk:i+1<texts.length?[i+2]:[],nextTalk2:[],option:[],check:[],roleIds:[],roles:[]}])));
 if(Remote.info(talks))await Remote.ensure(talks);
 const S={project:{id:'local:a'},event:1,selected:1,activeFolder:null,folderOpen:{},branchFolders:{},premises:{},deleted:[],replacements:{},idMappings:{},localIds:{},undo:[],redo:[],search:'',
  order:texts.map((_,i)=>i+1),pinned:{talks:new Set(),options:new Set(),events:new Set()},
  doc:{talks,options:{},events:{1:{id:1,title:'事件',talkId:[1]},2:{id:2,title:'下一个',talkId:[]}},persons:{},backgrounds:{},talkOwners:Object.fromEntries(texts.map((_,i)=>[i+1,[1]])),audioCues:{sfx:{},bgm:[]}}};
 const box=vm.createContext({S,ids,Remote,IndexedTalks:I,Timeline:T,Branches:B,StudentAgeEventOwnership:Owners,StudentAgeScene:{preserveImplicitEntries:none},clone:I.clone,values:v=>Object.values(v||{}),
  MAPS:['talks','options','events'],externalSession:null,queueMicrotask,setTimeout:none,$:()=>({value:''}),window:{DeskStory:{},Desk:{events:{}}},STUDIO_IDS:{claim:()=>false},
  editable:()=>true,toast:none,fail(e){throw e;},savedState:()=>({doc:{talks:{},events:{}}}),newTalkId:()=>line++,nextId:()=>option++,eventForTalk:()=>1,
  currentStage:()=>({roles:{}}),stageAt:()=>({roles:{}}),phoneEvent:()=>null,premiseHolders:()=>new Set(),
  ...Object.fromEntries(['history','invalidateStageMemo','cleanLostPremises','removePremises','reconcileStoryClaims','updateDirty','render','scheduleRenumber','syncExternal','carryMusic','closeCGBeforeFollowing'].map(name=>[name,none]))});
 vm.runInContext(COMMANDS,box);
 const rows=()=>Object.values(S.doc.talks),helpers=()=>T.internals(S.branchFolders),at=id=>{S.selected=Number(id);S.activeFolder=B.ownedBy(S.branchFolders,S.selected);};
 const added=fn=>{const before=new Set(Object.keys(S.doc.talks));fn();return Number(Object.keys(S.doc.talks).find(id=>!before.has(id)));};
 const s={S,
  text:word=>rows().find(t=>t.content===word)?.id,
  shown:()=>box.visibleIds(),
  add(after,word){at(after);return added(()=>box.addTalk(false,{line:{text:word,role:null}}));},
  inside:(key,word)=>added(()=>box.addFolderTalk(key,false,null,{line:{text:word,role:null}})),
  option(parent,word){at(parent);return parent+':'+box.addOption(word);},
  // Branches with a lane of their own come from imported text and from older versions of the editor. Their
  // connecting rows stand at the end of the order, as they do once a mod has been opened again.
  branch(parent,n){let key;box.mutate('分支',()=>{const made=T.addCondition(S.doc,S.branchFolders,parent,()=>{S.order.push(line);return line++;});key=made.key;S.doc.talks[made.folder.routerId].check=[[100,10,n]];});return key;},
  remove:(...list)=>box.deleteTalkChecked(list),
  move(id,step){at(id);box.moveTalk(step);},
  reorder:(id,target,after)=>box.reorderTalk(id,target,after),
  drop:(id,key)=>box.moveTalkToFolder(id,key),
  close(key){if(S.branchFolders[key])return box.deleteFolder(key);const [parent,id]=key.split(':').map(Number);at(parent);box.deleteOption(id);},
  goOn:(key,value)=>box.setFolderContinuation(key,value),
  otherwise:(key,value)=>box.setFolderFailure(key,value),
  finish:()=>box.closeEnds(),
  /* The next real line on every way out of a line: {line: next}, {line:option: next} or [condition, met, not met].
     As in the game, an unmet condition without a way of its own goes on like a met one. */
  ways(){
   const hidden=helpers(),out={};
   const land=(id,deep=0)=>{const t=S.doc.talks[id];return !id?0:!t?'missing '+id:deep>40?'endless':hidden.has(Number(id))?way(t,deep+1):Number(id);};
   const way=(t,deep=0)=>t.check?.length?[t.check[0][2],land(ids(t.nextTalk)[0],deep),land(ids(t.nextTalk2)[0]||ids(t.nextTalk)[0],deep)]:land(ids(t.nextTalk)[0],deep);
   for(const t of rows()){if(hidden.has(t.id))continue;const options=B.choices(t);if(!options.length)out[t.id]=way(t);for(const o of options)out[t.id+':'+o]=land(ids(S.doc.options[o]?.talkId)[0]);}
   return out;
  },
  /* Every way through the event as a player meets it: [option], +condition met, -not met, ↺ back where one was before. */
  play(){
   const out=[],hidden=helpers();
   const walk=(id,seen,trail)=>{
    const t=S.doc.talks[id];if(!t)return out.push(trail.join(' '));if(seen.has(id))return out.push([...trail,'↺'].join(' '));
    const now=new Set(seen).add(id),here=hidden.has(t.id)?trail:[...trail,t.content||'(空白)'],options=B.choices(t),first=ids(t.nextTalk)[0];
    if(options.length)for(const o of options)walk(ids(S.doc.options[o]?.talkId)[0],now,[...here,'['+S.doc.options[o]?.content+']']);
    else if(t.check?.length){walk(first,now,[...here,'+'+t.check[0][2]]);walk(ids(t.nextTalk2)[0]||first,now,[...here,'-'+t.check[0][2]]);}
    else walk(first,now,here);
   };
   walk(ids(S.doc.events[1].talkId)[0],new Set(),[]);return out;
  },
  lost(){const played=s.play().join(' ').split(' '),hidden=helpers();return rows().filter(t=>!hidden.has(t.id)).map(t=>t.content||'(空白)').filter(word=>!played.includes(word));}};
 return s;
}

const checks=[],check=(promise,fn)=>checks.push([promise,fn]);
check('a line written behind a choice is reached from every option',async()=>{
 const s=await story('甲 乙 丙'),left=s.option(2,'左');s.option(2,'右');s.inside(left,'左一');
 assert.deepEqual(s.play(),['甲 乙 [左] 左一 丙','甲 乙 [右] 丙']);
 s.add(2,'新');assert.deepEqual(s.play(),['甲 乙 [左] 左一 新 丙','甲 乙 [右] 新 丙']);
 assert.deepEqual(s.shown().map(id=>s.S.doc.talks[id].content),['甲','乙','左一','新','丙']);
});
check('a line written behind a branch is reached whether the condition was met or not',async()=>{
 const s=await story('甲 乙'),key=s.branch(2,7);s.inside(key,'支一');s.add(2,'新');
 assert.deepEqual(s.play(),['甲 乙 +7 支一 新','甲 乙 -7 新']);
 s.branch(2,8);assert.deepEqual(s.play(),['甲 乙 +7 支一 新','甲 乙 -7 +8 新','甲 乙 -7 -8 新']);
});
check('a removed stretch closes up: at the beginning, in the middle, inside an option and at the end',async()=>{
 const s=await story('甲 乙 丙 丁 戊'),key=s.option(4,'左');for(const word of ['左一','左二','左三'])s.inside(key,word);
 await s.remove(1,2,s.text('左二'));assert.deepEqual(s.play(),['丙 丁 [左] 左一 左三 戊']);assert.deepEqual(ids(s.S.doc.events[1].talkId),[3]);
 await s.remove(s.text('左一'),s.text('左三'),5);assert.deepEqual(s.play(),['丙 丁 [左]']);assert.deepEqual(s.lost(),[]);
});
check('a removed option or branch takes its own lines along, nested ones too, and nothing else',async()=>{
 const s=await story('甲 乙 丙'),left=s.option(2,'左'),right=s.option(2,'右');
 s.inside(s.option(s.inside(left,'左一'),'深'),'深一');const branch=s.branch(s.inside(right,'右一'),7);s.inside(branch,'右支');
 s.close(left);assert.deepEqual(s.play(),['甲 乙 [右] 右一 +7 右支 丙','甲 乙 [右] 右一 -7 丙']);assert.equal(s.text('深一'),undefined);
 assert.deepEqual(s.lost(),[]);assert.deepEqual(Object.values(s.S.doc.options).map(o=>o.content),['右']);
 s.close(branch);assert.deepEqual(s.play(),['甲 乙 [右] 右一 丙']);assert.equal(Object.keys(s.S.doc.talks).length,4,'the connecting rows of the branch are gone as well');
});
check('a line moved within its lane or dropped into an option plays at the new place only',async()=>{
 const s=await story('甲 乙 丙 丁');s.move(3,-1);assert.deepEqual(s.play(),['甲 丙 乙 丁']);s.move(1,1);assert.deepEqual(s.play(),['丙 甲 乙 丁']);
 const key=s.option(4,'左');s.inside(key,'左一');s.drop(1,key);assert.deepEqual(s.play(),['丙 乙 丁 [左] 左一 甲']);
 s.move(1,-1);assert.deepEqual(s.play(),['丙 乙 丁 [左] 甲 左一']);
});
check('an option goes on, ends or leads to another line or event as chosen',async()=>{
 const s=await story('甲 乙 丙 丁'),left=s.option(2,'左'),last=s.inside(left,'左一'),waiting=()=>B.queuedEvent(s.S.doc.talks[last]);
 s.goOn(left,'talk:4');assert.deepEqual(s.play(),['甲 乙 [左] 左一 丁']);s.goOn(left,'end');assert.deepEqual(s.play(),['甲 乙 [左] 左一']);
 s.goOn(left,'event:2');assert.equal(waiting(),2);
 s.goOn(left,'talk:3');assert.deepEqual(s.play(),['甲 乙 [左] 左一 丙 丁']);assert.equal(waiting(),0,'the other event is no longer waiting');
});
check('a branch goes on, ends or leads elsewhere as chosen, and so does its unmet condition',async()=>{
 const s=await story('甲 乙 丙 丁'),one=s.branch(2,7),two=s.branch(2,8);s.inside(one,'支一');s.inside(two,'支二');
 s.goOn(one,'end');s.goOn(two,'talk:4');assert.deepEqual(s.play(),['甲 乙 +7 支一','甲 乙 -7 +8 支二 丁','甲 乙 -7 -8 丙 丁']);
 s.goOn(one,'following');s.otherwise(one,'4');assert.deepEqual(s.play(),['甲 乙 +7 支一 丙 丁','甲 乙 -7 丁']);
 s.otherwise(one,'end');assert.deepEqual(s.play(),['甲 乙 +7 支一 丙 丁','甲 乙 -7']);
 s.otherwise(one,'auto');assert.deepEqual(s.play(),['甲 乙 +7 支一 丙 丁','甲 乙 -7 +8 支二 丁','甲 乙 -7 -8 丙 丁'],'the branch that was passed over is back');
});

/* Random commands, compared with the picture of lanes. `only` names the commands to draw from. */
async function wander(seed,steps,only,{store,listed=true}={}){
 const random=n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return Math.floor(seed/256)%n;},any=list=>list[random(list.length)];
 const s=await story('一 二 三',store),line=id=>({id,options:[],branches:[]}),main=[1,2,3].map(line),trail=[];let count=3;
 const each=(fn,lane=main,exit=0)=>lane.forEach((l,i)=>{const follow=lane[i+1]?.id??exit;fn(l,lane,i,follow);for(const f of [...l.options,...l.branches])each(fn,f.lane,follow);});
 const all=()=>{const out=[];each((l,lane,i,follow)=>out.push({l,lane,i,follow}));return out;},folders=()=>all().flatMap(({l})=>[l.options,l.branches].flatMap(of=>of.map(f=>({f,l,of}))));
 const plain=l=>!l.options.length&&!l.branches.length,open=f=>!f.lane.length||plain(f.lane.at(-1));
 const picture=()=>{
  const out={};each((l,_,i,follow)=>{const first=f=>f.lane[0]?.id??follow;for(const f of l.options)out[f.key]=first(f);if(!l.options.length)out[l.id]=l.branches.reduceRight((other,f)=>[f.n,first(f),other],follow);});return out;
 };
 const commands={
  add(){const x=any(all().filter(x=>x.lane===main&&x.l.options.every(open)));if(!x)return;x.lane.splice(x.i+1,0,line(s.add(x.l.id,'新'+ ++count)));return x.l.id;},
  inside(){const x=any(all().filter(x=>x.lane!==main&&plain(x.l)));if(!x)return;x.lane.splice(x.i+1,0,line(s.add(x.l.id,'新'+ ++count)));return x.l.id;},
  fill(){const x=any(folders().filter(x=>open(x.f)));if(!x)return;x.f.lane.push(line(s.inside(x.f.key,'新'+ ++count)));return x.f.key;},
  choose(){const x=any(all().filter(x=>plain(x.l)));if(!x)return;for(let n=1+random(3);n>0;n--)x.l.options.push({key:s.option(x.l.id,'选'+ ++count),lane:[]});return x.l.id;},
  branch(){const x=any(all().filter(x=>!x.l.options.length&&x.l.branches.length<3)),n=++count;if(!x)return;x.l.branches.push({key:s.branch(x.l.id,n),n,lane:[]});return x.l.id;},
  close(){const x=any(folders().filter(x=>x.of===x.l.branches||x.of.length>1));if(!x)return;s.close(x.f.key);x.of.splice(x.of.indexOf(x.f),1);return x.f.key;},
  async cut(){
   const list=all().filter(x=>plain(x.l)&&random(4)===0);if(!list.length||list.length>all().length-2)return;
   await s.remove(...list.map(x=>x.l.id));for(const x of list)x.lane.splice(x.lane.indexOf(x.l),1);return list.map(x=>x.l.id);
  },
  move(){
   const x=any(all().filter(x=>x.lane.length>1)),to=x&&random(x.lane.length);if(!x||to===x.i||x.lane.slice(Math.min(to,x.i),Math.max(to,x.i)+1).some(l=>l.options.length))return;
   s.reorder(x.l.id,x.lane[to].id,to>x.i);x.lane.splice(x.i,1);x.lane.splice(to,0,x.l);return x.l.id;
  },
  drop(){
   const to=any(folders().filter(x=>open(x.f))),x=to&&any(all().filter(x=>plain(x.l)&&x.l!==to.l&&x.lane!==to.f.lane&&(x.lane!==main||main.length>1)));if(!x)return;
   s.drop(x.l.id,to.f.key);x.lane.splice(x.i,1);to.f.lane.push(x.l);return [x.l.id,to.f.key];
  },
  finish(){s.finish();return 'as when saving';},
 };
 for(let step=0;step<steps;step++){
  const name=any(only),done=await commands[name]();if(done===undefined)continue;trail.push(name+' '+done);const where='after '+trail.slice(-6).join(' | ');
  assert.deepEqual(s.ways(),picture(),where);
  assert.deepEqual(Object.keys(B.cleanup(s.S.doc,s.S.branchFolders)),Object.keys(s.S.branchFolders),'saving takes no branch apart, '+where);
  for(const {l,follow}of all())if(B.ending(s.S.doc.talks[l.id]))assert(plain(l)&&!follow,'the closing mark is on the last line of its way, '+where);
  const shown=s.shown();assert.deepEqual(shown.slice().sort((a,b)=>a-b),all().map(x=>x.l.id).sort((a,b)=>a-b),'every line is in the script, '+where);
  if(listed)for(const lane of [main,...folders().map(x=>x.f.lane)]){const own=lane.map(l=>l.id);assert.deepEqual(shown.filter(id=>own.includes(id)),own,'listed in the order they play, '+where);}
 }
}
check('options: whatever is added, moved, dropped and removed, every line leads where the script shows',async()=>{
 const all=['add','add','inside','fill','fill','choose','close','cut','move','drop','finish'];
 for(let seed=1;seed<=60;seed++)await wander(seed,40,all);for(let seed=1;seed<=6;seed++)await wander(seed,30,all,{store:segmented});
});
check('branches with lanes, also inside options: the same while they are written and taken away',async()=>{
 const all=['add','add','inside','fill','fill','choose','branch','close','finish'];
 for(let seed=1;seed<=60;seed++)await wander(seed,40,all,{listed:false});for(let seed=1;seed<=6;seed++)await wander(seed,30,all,{store:segmented,listed:false});
});

/* Not kept yet. Each of these has been seen to fail; take the comment marks away once the place named above it is put right. */
check('the last line of a branch can go and the branch still leads on',async()=>{
 const s=await story('甲 乙 丙'),key=s.branch(2,7);s.inside(key,'支一');await s.remove(s.inside(key,'支二'));
 assert.deepEqual(s.play(),['甲 乙 +7 支一 丙','甲 乙 -7 丙']);
});
check('taking away the line behind a branch, or the only line in one, keeps every branch',async()=>{
 const s=await story('甲 乙 丙'),key=s.branch(2,7);s.inside(key,'支一');await s.remove(3);
 assert.deepEqual(s.play(),['甲 乙 +7 支一','甲 乙 -7']);assert.deepEqual(Object.keys(s.S.branchFolders),[key]);assert.equal(s.shown().length,3,'no blank lines appear');
 const t=await story('甲 乙 丙'),one=t.branch(2,7);t.inside(t.branch(2,8),'支二');await t.remove(t.inside(one,'支一'));
 assert.deepEqual(t.play(),['甲 乙 +7 丙','甲 乙 -7 +8 支二 丙','甲 乙 -7 -8 丙']);
});
check('a line can be moved to the place behind a branch and away from it',async()=>{
 const s=await story('甲 乙 丙 丁'),key=s.branch(2,7);s.inside(key,'支一');s.move(4,-1);assert.deepEqual(s.play(),['甲 乙 +7 支一 丁 丙','甲 乙 -7 丁 丙']);
 const t=await story('甲 乙 丙');t.inside(t.branch(2,7),'支一');t.drop(3,t.option(1,'左'));
 assert.deepEqual(t.play(),['甲 [左] 丙 乙 +7 支一','甲 [左] 丙 乙 -7'],'the branch stays closed while its condition is not met');
});
check('a line with options is moved together with its ways on, or not at all',async()=>{
 for(const step of [1,-1]){
  const s=await story('甲 乙 丙 丁');s.option(2,'左');try{s.move(2,step);}catch{}
  assert(!s.play().join().includes('↺'),s.play().join());assert.deepEqual(s.lost(),[]);
 }
});
check('without its last option a line goes on where the options led',async()=>{
 const s=await story('甲 乙'),key=s.option(2,'左');s.add(2,'之后');s.close(key);assert.deepEqual(s.play(),['甲 乙 之后']);
 const t=await story('甲 乙 丙'),other=t.option(2,'左');t.inside(other,'左一');t.add(2,'之后');t.close(other);assert.deepEqual(t.play(),['甲 乙 之后 丙']);
});
check('an option added later leads to the same line as the others',async()=>{
 const s=await story('甲 乙 丙');s.option(2,'左');s.add(2,'之后');s.option(2,'右');assert.deepEqual(s.play(),['甲 乙 [左] 之后 丙','甲 乙 [右] 之后 丙']);
});
check('a removed line with options or a branch leaves no line behind that can never play',async()=>{
 const s=await story('甲 乙 丙');s.inside(s.option(2,'左'),'左一');s.inside(s.option(2,'右'),'右一');await s.remove(2);assert.deepEqual(s.lost(),[]);
 const t=await story('甲 乙 丙');t.inside(t.branch(2,7),'支一');await t.remove(2);assert.deepEqual(t.lost(),[]);
});
check('a removed line hands on the ways of both protagonists',async()=>{
 const s=await story('甲 乙 男线 女线 尾');s.S.doc.talks[2].nextTalk=[3,4];s.S.doc.talks[3].nextTalk=[5];await s.remove(2);assert.deepEqual(ids(s.S.doc.talks[1].nextTalk),[3,4]);
});
check('a line written behind a branch is listed where it plays',async()=>{
 const texts=s=>s.shown().map(id=>s.S.doc.talks[id].content),s=await story('甲 乙 丙');s.branch(2,7);s.add(2,'新');
 assert.deepEqual(s.play(),['甲 乙 +7 新 丙','甲 乙 -7 新 丙']);assert.deepEqual(texts(s),['甲','乙','新','丙']);
 const t=await story('甲 乙 丙');t.inside(t.branch(2,7),'支一');t.move(2,-1);t.add(2,'新');
 assert.deepEqual(t.play(),['乙 +7 支一 新 甲 丙','乙 -7 新 甲 丙']);assert.deepEqual(texts(t),['乙','支一','新','甲','丙']);
});
check('all commands together, with options and branches in one story',async()=>{
 for(let seed=1;seed<=60;seed++)await wander(seed,40,['add','add','inside','fill','fill','choose','branch','close','cut','move','drop','finish']);
});

(async()=>{
 let failed=0;
 for(const [promise,fn]of checks)try{await fn();}catch(error){failed++;console.error('✗ '+promise+'\n'+String(error.stack||error).split('\n').slice(0,40).join('\n'));}
 if(failed)process.exitCode=1;else console.log('BRANCH_PATHS_OK '+checks.length+' promises, 132 random stories');
})();
