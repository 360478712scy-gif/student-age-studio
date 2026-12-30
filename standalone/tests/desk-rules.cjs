'use strict';
// The rules of the new pages that need no screen: merging and undoing rows, the game's calendar and the rounds a
// condition allows, the map of pages, picture lists, conditions and effects, and how events hang together.
// The production files run in this process with the few names of a browser they use. Made-up rows in memory only.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const T=require('../timeline.js'),B=require('../branches.js'),I=require('../indexed-talks.js'),{app}=require('./app-parts.cjs');
const root=path.join(__dirname,'..'),read=file=>fs.readFileSync(path.join(root,file),'utf8'),json=file=>JSON.parse(read(file)),copy=value=>JSON.parse(JSON.stringify(value));
const range=(a,b)=>Array.from({length:b-a+1},(_,i)=>a+i),pairs=(a,b)=>a.flatMap(x=>b.map(y=>[x,y])),settle=async()=>{for(let i=0;i<25;i++)await null;};
const dice=seed=>n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return Math.floor(seed/256)%n;},clock={now:1e6};
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),unesc=html=>html.replace(/&(amp|lt|gt|quot|#39);/g,(_,n)=>({amp:'&',lt:'<',gt:'>',quot:'"','#39':"'"}[n]));

// A name of the browser that is not handed in is a stand-in that accepts everything, so the pages may use more of it later.
const any=()=>new Proxy(function(){},{get:(_,k)=>k===Symbol.toPrimitive?()=>'':k===Symbol.iterator?function*(){}:k==='then'?undefined:any(),apply:any,construct:()=>any(),set:()=>true});
const besides=own=>new Proxy(own,{has:(own,k)=>k in own||!(k in globalThis),get:(own,k)=>k in own||typeof k==='symbol'?own[k]:any()});
const load=(file,names)=>vm.compileFunction('with(names){'+read(file)+'\n}',['names'],{filename:path.join(root,file)})(besides(names));
function desk(files,own={},names={}){
 const Desk={esc,ico:()=>'',strip:v=>String(v??''),fail(e){throw e;},toast(){},morph(){},matches:()=>true,pic:()=>'',nameOf:r=>r?.name||r?.title||'',titleOf:(t,r)=>r?.name||r?.title||'',state:{get:(_,d)=>d,set(){}},api:async()=>({}),...own};
 const window={Desk,STUDIO_IDS:{allocate:(_,rows)=>Math.max(0,...Object.keys(rows).map(Number))+1},addEventListener(){}},fetch=async url=>({ok:true,json:async()=>json(url.slice(1).split('?')[0])});
 for(const file of files)load(file,{window,document:besides({addEventListener(){}}),addEventListener(){},requestAnimationFrame(){},CSS:{escape:s=>s},Date:{now:()=>clock.now},fetch,...names});
 return window;
}
const checks=[],check=(promise,fn)=>checks.push([promise,fn]),D=desk(['desk-store.js']).Desk;

/* ── Rows ── */
const ITEM={id:5001,name:'草莓',desc:'很甜',prize:3,future:{keep:[1,2]}};
check('a row changed in two places keeps both changes, field by field',()=>{
 assert.deepEqual(D.mergeRow(ITEM,{...ITEM,name:'奶油草莓',tags:[7]},{...ITEM,prize:9,future:{keep:[1,2,3]}}),{id:5001,name:'奶油草莓',desc:'很甜',prize:9,future:{keep:[1,2,3]},tags:[7]});
 const {desc,...bare}=ITEM,{prize,...free}=ITEM;
 assert.deepEqual(D.mergeRow(ITEM,bare,{...ITEM,prize:9}),{...bare,prize:9},'removed here');
 assert.deepEqual(D.mergeRow(ITEM,{...ITEM,name:'改名'},free),{...free,name:'改名'},'removed there');
 // The rule written out once more, over rows nobody would think of.
 const random=dice(3),fields=['name','desc','prize','future','new'],value=()=>[random(5),'字'+random(9),{a:random(3)},[random(3)],null,'',false][random(7)];
 for(let n=0;n<4000;n++){
  const base=Object.fromEntries(fields.filter(()=>random(3)).map(f=>[f,value()])),mine=copy(base),there=copy(base);
  for(const side of [mine,there])for(let k=random(4);k>0;k--){const f=fields[random(5)];if(random(4))side[f]=value();else delete side[f];}
  const want=copy(there);for(const f of fields)if(f in mine!==f in base||JSON.stringify(mine[f])!==JSON.stringify(base[f])){if(f in mine)want[f]=mine[f];else delete want[f];}
  assert.deepEqual(copy(D.mergeRow(base,mine,there)),want,JSON.stringify({base,mine,there}));
 }
});
check('changes laid over a newer table touch their own rows only',()=>{
 const rows={1:{id:1,name:'一',theirs:5},2:{id:2,name:'二'},3:{id:3,name:'三'}},five={id:5,name:'已在别处删除'};
 const laid=D.layRows(rows,{set:{1:{id:1,name:'改'},4:{id:4,name:'四'},5:five},remove:['3'],base:{1:{id:1,name:'一'},5:{id:5,name:'五'}}});
 assert.deepEqual(laid,{1:{id:1,name:'改',theirs:5},2:rows[2],4:{id:4,name:'四'},5:five});assert.equal(laid[2],rows[2]);assert.equal(rows[1].name,'一');
 assert.deepEqual(D.layRows(undefined,{set:{1:ITEM}}),{1:ITEM});
});
const store=(rows,original={})=>{const s=new D.Store({id:'m'+(++clock.now)});s.w.take('T',rows);s.orig.T=original;return s;};
check('undo walks back through every step and redo returns to the last one',()=>{
 for(let seed=1;seed<=80;seed++){
  const random=dice(seed),s=store({1:{id:1,name:'一'},2:{id:2,deep:[{x:1}]}},{9:{id:9,name:'原版'}}),states=[copy(s.now)];
  for(let k=0;k<30;k++){
   clock.now+=random(3)?2000:100;const id=[1,2,3,9][random(4)],steps=s.past.length,was=JSON.stringify(s.now);
   if(!s.get('T',id)||!random(6))s.add('T',{name:'新'+k},id);else if(!random(6))s.remove('T',id);else s.set('T',id,['name','n','deep.0.x','deep.1.y'][random(4)],random(4));
   if(JSON.stringify(s.now)!==was){if(s.past.length===steps)states.pop();states.push(copy(s.now));}
  }
  const steps=s.past.length;assert.equal(steps,states.length-1);
  for(let k=steps;k>0;k--){s.undo();assert.deepEqual(copy(s.now),states[k-1],'seed '+seed+' step '+k);}
  assert.equal(s.undo(),null);assert.equal(s.dirty,false);for(let k=0;k<steps;k++)s.redo();assert.deepEqual(copy(s.now),states.at(-1));
 }
});
check('undo takes back its own fields only, not what came in from elsewhere since',()=>{
 const s=store({1:{...ITEM,id:1}}),there={1:{...ITEM,id:1,prize:9},2:{id:2}};s.set('T',1,'name','改名');s.w.take('T',there);
 assert.deepEqual(s.get('T',1),{...there[1],name:'改名'});s.undo();assert.deepEqual(s.now.T,there);assert.equal(s.dirty,false);
});
check('typing in one field is one step until a pause',()=>{
 const s=store({1:{id:1,name:''}});for(const text of ['我','我们','我们走']){s.set('T',1,'name',text);clock.now+=300;}clock.now+=2000;s.set('T',1,'name','我们走吧');
 s.undo();assert.equal(s.get('T',1).name,'我们走');s.undo();assert.equal(s.get('T',1).name,'');
});
check('a change that fails half-way leaves nothing behind',()=>{
 const s=store({1:{id:1,name:'好'}}),before=s.now;
 assert.throws(()=>s.edit('两处一起',()=>{s.set('T',1,'name','写到一半');s.set('T',404,'name','不存在');}));assert.equal(s.now,before);assert.equal(s.past.length,0);
 s.set('T',1,'name','还能改');assert.equal(s.get('T',1).name,'还能改');
});
check('changing an original row puts the whole row into the mod and leaves the original alone',()=>{
 const original={9:{...ITEM,id:9}},s=store({},original);s.set('T',9,'future.keep.1',5);assert.deepEqual(s.now.T,{9:{...ITEM,id:9,future:{keep:[1,5]}}});assert.deepEqual(original[9],{...ITEM,id:9});
 s.readOnly=true;assert.throws(()=>s.set('T',9,'name','订阅的模组'));
});

/* ── Time ── The 61 rounds as the guide for conditions describes them: a round of primary school has three months, later
   the holidays are rounds of their own. Season 1 spring, 2 summer, 3 autumn, 4 winter, 5 winter break, 6 summer break. */
const ROUNDS=[null],add=(grade,year,season,...months)=>ROUNDS.push({grade,year,season,months});add(0,2001,1,3,4,5);add(0,2001,2,6,7,8);
for(let g=1;g<=6;g++){add(g,2000+g,3,9,10,11);add(g,2000+g,4,12,1,2);add(g,2001+g,1,3,4,5);add(g,2001+g,2,6,7,8);}
for(let g=7;g<=12;g++){add(g,2000+g,3,9,10,11);add(g,2000+g,4,12);add(g,2001+g,5,1,2);add(g,2001+g,1,3,4,5);add(g,2001+g,2,6);if(g<12)add(g,2001+g,6,7,8);}
const TOGETHER={201:[2,6],401:[4,5],501:[5,6]},YEAR=[5,1,2,6,3,4],inSeason=(r,s)=>(TOGETHER[s]||[s]).includes(r.season),month=r=>r.year*12+r.months[0],age=r=>(month(r)-(1995*12+3)+1)/12;
const RULES={
 '1|12':(r,k,a,b)=>k===0?r.grade===a:k===1?r.grade>=a:k===-1?r.grade<=a:r.grade>=a&&r.grade<=b,'1|20':(r,s)=>s===1?r.grade<7:r.grade>=7,
 '1|1':(r,a)=>age(r)>=a,'1|2':(r,a)=>age(r)<=a,'1|3':(r,a,b)=>age(r)>=a&&age(r)<=b,'1|0':(r,a,m)=>r.year===1995+a&&r.months.includes((m+1)%12+1),
 '2|0':(r,n)=>ROUNDS.indexOf(r)===n,'2|100':(r,n)=>ROUNDS.indexOf(r)>=n,'2|-100':(r,n)=>ROUNDS.indexOf(r)<n,
 '2|4':inSeason,'2|-4':(r,s)=>!inSeason(r,s),'2|3':(r,y,s)=>r.year===y&&inSeason(r,s),'2|8':(r,v)=>r.season>4===(v===1),
 '2|10':(r,y)=>r.year===y,'2|20':(r,a,b)=>r.year>=a&&r.year<=b,'2|1':(r,m)=>r.months.includes(m),'2|11':(r,y,m)=>r.year===y&&r.months.includes(m),
 '2|110':(r,y,m)=>month(r)>=y*12+m,'2|30':(r,y,s)=>r.year>y||r.year===y&&YEAR.indexOf(r.season)>=YEAR.indexOf(s),
};
const allowed=list=>range(1,61).filter(n=>list.every(x=>RULES[x[0]+'|'+x[1]]?.(ROUNDS[n],...x.slice(2))??true));
const GRADES=range(0,12),YEARS=range(2000,2014),MONTHS=range(1,12),AGES=range(5,19),SEASONS=[1,2,3,4,5,6,201,401,501],with_=(head,list)=>list.map(p=>[...head,...[p].flat()]);
const opens=([a,m])=>allowed([[1,0,a,m]]).every(n=>ROUNDS[n].months[0]===(m+1)%12+1);   // the other months stand further down
const SINGLE=[...with_([1,12],pairs([0,1,-1],GRADES)),...with_([1,12,101],pairs(GRADES,GRADES)),...with_([1,20],[1,2]),...with_([1,1],AGES),...with_([1,2],AGES),...with_([1,3],pairs(AGES,AGES)),...with_([1,0],pairs(AGES,MONTHS).filter(opens)),
 ...[0,100,-100].flatMap(k=>with_([2,k],range(0,63))),...with_([2,4],SEASONS),...with_([2,-4],SEASONS),...with_([2,3],pairs(YEARS,SEASONS)),...with_([2,8],[1,-1]),...with_([2,10],YEARS),...with_([2,20],pairs(YEARS,YEARS)),
 ...with_([2,1],MONTHS),...with_([2,11],pairs(YEARS,MONTHS)),...with_([2,110],pairs(YEARS,MONTHS)),...with_([2,30],pairs(YEARS,[1,2,3,4,5,6]))];
check('the calendar has the 61 rounds of the guide, under the names the conditions use',()=>{
 const C=D.calendar,named=json('condition-templates.json').find(t=>t.template[0]===2&&t.template[1]===0).parameters[0].options;assert.equal(ROUNDS.length,62);assert.equal(named.length,61);
 for(const [n,label]of named){
  const r=ROUNDS[n],[a,b]=C.ofGrade(r.grade);assert.deepEqual([C.at(n).year,C.grade(n),C.month(n)],[r.year,r.grade,[r.year,r.months[0]]],label);
  assert.equal(C.text(n),label.split('（')[0]);if(r.grade)assert(label.includes(C.grades[r.grade]),label);
  assert(a<=n&&n<=b);assert.equal(C.fromMonth([r.year,r.months[0]]),n);assert(C.ofYear(r.year).includes(n));
 }
 for(const n of [-1,0,62,99])assert.equal(typeof C.full(n),'string');
});
check('every kind of time condition allows exactly the rounds of the guide',()=>{
 assert(SINGLE.length>1500);for(const x of SINGLE)assert.deepEqual(D.when([x]),{rounds:allowed([x]),timed:true},JSON.stringify(x));
});
check('several conditions must all hold, contradictions leave no round, others say nothing about time',()=>{
 const random=dice(11),other=[[7,1,3,30],[3,1,901001],[999,1000],[4,1,101,50],[8,1,1],[2,101,1]];let none=0;
 for(let n=0;n<3000;n++){
  const list=[...range(0,random(3)).map(()=>SINGLE[random(SINGLE.length)]),...other.filter(()=>!random(4))].sort(()=>random(3)-1),want=allowed(list);if(!want.length)none++;
  assert.deepEqual(D.when(random(2)?list:list.map(x=>x.map(String))),{rounds:want,timed:true},JSON.stringify(list));
 }
 assert(none>500);assert.deepEqual(D.when(other),{rounds:range(1,61),timed:false});assert.deepEqual(D.when([[1,12,1,10],[1,20,1]]).rounds,[]);
});
check('damaged conditions never stop the schedule',()=>{
 for(const odd of [null,undefined,'2,0,5',5,{},[],[null],[5],['文'],[[]],[[2]],[[2,0]],[[2,4]],[[2,3,2001]],[{0:2}],[2,0,5]])assert(D.when(odd).rounds.every(n=>n>=1&&n<=61),JSON.stringify(odd));
 assert.equal(D.when([2,0,5]).timed,false);
});
check('an age and month in the middle of a season give the round that contains it',()=>{for(const x of with_([1,0],pairs(AGES,MONTHS)))assert.deepEqual(D.when([x]).rounds,allowed([x]),JSON.stringify(x));});

/* ── Pages ── */
/* The pages only announce their tabs here. */
function tabsOf(M,packs,ids){
 const tabs={},Desk=new Proxy({page:(id,def)=>{tabs[id]=(def.tabs||[]).map(t=>t.id);}},{get:(own,k)=>k in own?own[k]:any(),set:()=>true});
 for(const file of new Set(ids.flatMap(id=>packs[M.packOf(id)].js)))load(file,{window:{Desk,DeskMap:M,addEventListener(){}}});return tabs;
}
check('every page has one place and one pack, and every old page number still opens a tab that exists',()=>{
 const M=desk(['desk-map.js']).DeskMap,packs=json('desk-packs.json'),listed=M.sections.flatMap(s=>s.pages),features=json('workshop-features.json');
 assert.deepEqual(listed.slice().sort(),Object.keys(M.pages).sort());assert.equal(new Set(listed).size,listed.length);
 for(const id of listed)assert(packs[M.packOf(id)||'core'].js.some(file=>read(file).includes(`D.page('${id}'`)),id+' is defined in its pack');
 for(const f of features.features||features)assert(M.pages[M.resolve(f.id)],f.id);
 const old=Object.entries(M.alias).filter(([id,to])=>to[1]&&id!=='expressions'),tabs=tabsOf(M,packs,old.map(([,to])=>to[0]));assert(old.length>20);
 for(const [id,[page,tab]]of old){assert(tabs[page].includes(tab),id+' opens '+page+' › '+tab);assert.equal(M.tabOf(id),tab);assert(M.membersOf(page).includes(id));}
});
check('the old page of faces opens its tab',()=>{const M=desk(['desk-map.js']).DeskMap,[page,tab]=M.alias.expressions;assert(tabsOf(M,json('desk-packs.json'),[page])[page].includes(tab));});
check('every file a pack names is there',()=>{for(const [name,pack]of Object.entries(json('desk-packs.json')))for(const file of [...(pack.js||[]),...(pack.css||[])])assert(file==='search-pinyin.js'||fs.existsSync(path.join(root,file)),name+' needs '+file);});   // the dictionary of pronunciations is not part of every checkout
const PICTURES={ItemCfg:{1:{id:1,icon:'糖'}},BookCfg:{2:{id:2,icon:['','书']}},ShopCfg:{1:{id:1},2:{id:2},3:{id:3}},PersonCfg:{1:{url:['小'],url2:['大']},2:{url:['Mods/a/肖"雅".png']},3:{url:null,url2:5}},
 PersonAttrCfg:{1:{tag:13,order:7},2:{sprite:[4]},3:{sprite:[]}},PersonStateCfg:{7:{icon:'状态'}},CGCfg:{1:{urls:['甲','乙']}}};
check('a picture list starts with the best picture of a row and survives odd ones',()=>{
 const rows=copy(PICTURES),s={ref:(t,id)=>rows[t]?.[id]},P=desk(['desk-pick.js']).Desk;
 for(const [spec,id,want]of [['ItemCfg / BookCfg',1,['糖']],['ItemCfg / BookCfg',2,['书']],['ShopCfg',2,['书']],['ShopCfg',3,[]],['PersonCfg',1,['role_head/大','大']],['PersonCfg',2,['Mods/a/肖"雅"_head.png','Mods/a/肖"雅".png']],['PersonCfg',3,[]],
  ['PersonAttrCfg',1,['状态']],['PersonAttrCfg',2,['icon4/4']],['PersonAttrCfg',3,[]],['CGCfg',1,['甲']],['EvtCfg',1,[]],['ItemCfg',404,[]]])assert.deepEqual(P.pathsOf(s,spec,id),want,spec+' '+id);
 for(const odd of [null,5,'字',{},{url:{}},{url:[null,5]},{icon:[[]]}])for(const table of Object.keys(P.PICS)){rows[table]={8:odd};assert(Array.isArray(P.pathsOf(s,table,8)),table+' '+JSON.stringify(odd));}
});
check('a picture that is missing gives way to the next one of its list',()=>{
 const ears={},P=desk(['desk-pick.js'],{asset:p=>p},{document:{addEventListener:(type,fn)=>{ears[type]=fn;}}}).Desk,html=P.img(['Mods/a/肖"雅"_head.png','次','末']),attr=name=>unesc(html.match(new RegExp(name+'="([^"]*)"'))?.[1]||'');
 const picture={tagName:'IMG',isConnected:true,dataset:{next:attr('data-next')},src:attr('src'),getAttribute:()=>picture.src,setAttribute(k){picture[k]=true;}},seen=[picture.src];
 for(let n=0;n<2;n++){ears.error({target:picture});seen.push(picture.src);}assert.deepEqual(seen,['Mods/a/肖"雅"_head.png','次','末']);assert(!picture['data-live-lost']);
 ears.error({target:picture});assert(picture['data-live-lost'],'the last one was missing as well');assert.equal(P.img([null,'']),'');
});

/* ── Conditions and effects ── Menus are pressed by icon, so the wording of their items may change. */
let wanted=()=>null,offered=null;const troubles=[],trouble=e=>troubles.push(e.message);
const W=desk(['desk-store.js','desk-doc.js','desk-logic.js'],{fail:trouble,talkNames(){},ask:async()=>'一组',pickRecord:async(_,spec,o)=>{offered={spec,...o};return 77;},
 menu:async(_,items)=>{const it=wanted(items.filter(Boolean));try{await it?.run?.();}catch(e){trouble(e);}return it;}}),L=W.Desk.logic;
const page=rows=>{const s=new W.Desk.Store({id:'l'+(++clock.now)});s.w.take('T',rows);return {s,def:{},root:{querySelector:()=>null}};};
const press=async(P,act,at,kind,icon,i=0,nth=0)=>{wanted=items=>items.filter(x=>x.icon===icon)[nth];await L.acts[act](P,{dataset:{at,kind,i:String(i)},hasAttribute:()=>false,closest:()=>null});await settle();};
const names={ref:()=>null,refs:{},now:{},talkNames:{},readOnly:false,need(){},onChange(){}},say=(row,options)=>L.sentence('cond',row,names,options);
check('every command is recognised, and said without stopping whatever stands in its parameters',()=>{
 for(const kind of ['cond','effect']){
  const list=L.templates(kind);assert(list.length>150);
  for(const t of list){
   assert.deepEqual(L.find(kind,t.template)?.template,t.template,t.label);
   for(const odd of [null,undefined,'字',NaN,1e12,{},[1],true])for(let k=2;k<t.template.length;k++)for(const words of [true,false])
    assert.equal(typeof L.sentence(kind,t.template.with(k,odd),names,{plain:words,path:'T|1|c.0'}),'string',t.label+' '+k+' '+odd);
  }
 }
});
check('what the game has under the number 0 can be chosen: the mood, a stranger, the start of a round',async()=>{
 const P=page({1:{id:1,c:[]}});P.s.all=()=>({0:{},1:{}});P.s.need=async()=>{};const zero={},pressed=async(kind,t,p)=>{offered=null;let listed=null;P.s.set('T',1,'c',[t.template.slice()]);wanted=items=>{listed=items.map(x=>x.v);return null;};
   await L.acts['lg-pick'](P,{dataset:{at:'T|1|c.0',i:String(p.index)},closest:()=>({querySelector:at=>at.includes('cond')&&kind!=='cond'?null:{dataset:{kind}}})});return {offered,listed};};
 for(const kind of ['cond','effect'])for(const t of L.templates(kind))for(const p of t.parameters||[]){
  if(!p.range?.table||/TalkCfg|OptionCfg/.test(p.range.table))continue;const got=await pressed(kind,t,p),start=p.range.startId;
  if(got.listed){assert.deepEqual([...got.listed].map(Number),p.options.map(o=>Number(Array.isArray(o)?o[0]:o.value)),t.label);if(got.listed.map(Number).includes(0))zero[t.label]=1;continue;}
  assert.equal(!!got.offered.allowZero,start===undefined?p.range.table!=='PersonCfg'||kind==='cond':start===0,t.label+' '+p.label);
  if(start>1)assert.deepEqual([start-1,start].map(id=>got.offered.filter({},id)),[false,true]);if(got.offered.allowZero)zero[t.label]=1;
 }
 for(const label of ['增减属性','按学段单位增加属性','属性 ≥ 不低于','人物关系','设置人物关系','按类型立即检查事件','生日派对积分变化','指定来源赠送物品'])assert(zero[label],label);
 for(const label of ['认识人物','获得状态（使用状态默认时长）','增减人物好感'])assert(!zero[label],label);
});
check('a command nobody knows stays readable and editable as it is',()=>{
 for(const row of [[9999,1,2.5,-3],[7,1,3,30,9],[7,1],[]]){
  const html=say(row,{path:'T|1|c.0'}),value=unesc(html.match(/value="([^"]*)"/)[1]);assert.deepEqual(value.split(/[,，\s]+/).filter(Boolean).map(Number),row);
  assert(html.includes('data-set="T|1|c.0"'));assert(say(row,{plain:true}).includes(JSON.stringify(row)));
 }
 for(const rows of [null,undefined,'字',5,{},[],[null],[[]],[[9999,'字',{a:1}]]])assert.equal(typeof L.field(names,'cond','T|1|c','条件',{rows}),'string',JSON.stringify(rows));
 assert.equal(L.brief(names,'cond',null),'');
});
check('an entry that is no list at all is shown like an unknown command',()=>{for(const rows of [[7,1,3,30],['字'],[{0:7}],[true]])assert.equal(typeof L.field(names,'cond','T|1|c','条件',{rows}),'string',JSON.stringify(rows));});
check('changing one entry leaves the others and its own unknown parameters alone',async()=>{
 const rows=()=>[[7,101,3,1,2,3],[9999,'字',{a:[1]}],[4,1,101,50],[7,1,3,30,'备注',9]],P=page({1:{id:1,c:rows(),future:{keep:1}}}),now=()=>P.s.get('T',1).c;
 const change=async(what,...same)=>{const before=now();await what();for(const [to,from]of same)assert.equal(now()[to],before[from]);return before;},menu=(icon,i)=>()=>press(P,'lg-more','T|1|c','cond',icon,i);
 await change(()=>P.s.set('T',1,'c.3.3',45),[0,0],[1,1],[2,2]);assert.deepEqual(now()[3],[7,1,3,45,'备注',9]);
 await change(()=>L.acts['lg-pick'](P,{dataset:{at:'T|1|c.0',i:'2'},closest:()=>({querySelector:()=>({dataset:{kind:'cond'}})})}),[1,1],[2,2],[3,3]);assert.deepEqual(now()[0],[7,101,77,1,2,3]);
 const before=await change(menu('copy',1),[0,0],[1,1],[3,2],[4,3]);assert.deepEqual(now()[2],before[1]);assert.notEqual(now()[2],before[1]);
 await change(menu('up',4),[4,3],[3,4]);await change(menu('down',0),[1,0],[0,1]);await change(menu('trash',1),[0,0],[1,2],[2,3],[3,4]);assert.equal(now().length,4);
 const at=now().findIndex(x=>x[0]===4);await change(menu('refresh',at),...range(0,3).filter(i=>i!==at).map(i=>[i,i]));assert.deepEqual(now()[at],[4,2,101,50]);
 assert.deepEqual(P.s.get('T',1).future,{keep:1});assert.deepEqual(troubles.splice(0),[]);while(P.s.undo());assert.deepEqual(now(),rows());
});
check('a condition that is an error without a phone comes with the one that asks for the phone, once and before it',()=>{
 const sent=L.templates('cond').filter(t=>t.needs);assert.deepEqual(sent.map(t=>t.template.slice(0,2)),[[3,5],[3,-5]]);const list=[[1,12,0,10]];
 assert.deepEqual([L.put('EvtCfg',list,sent[0],[3,5,1]),L.put('EvtCfg',list,sent[1],[3,-5,2]),JSON.stringify(list)],[2,3,'[[1,12,0,10],[101,1,46],[3,5,1],[3,-5,2]]']);
 const own=[];L.put('PhoneMsgCfg',own,sent[0],[3,5,1]);assert.equal(JSON.stringify(own),'[[3,5,1]]');
});
check('“change to” offers the same command in other words and carries people, things and places over',async()=>{
 let offers=0;
 for(const kind of ['cond','effect'])for(const t of L.templates(kind)){
  const row=t.template.map((v,i)=>i<2||t.match?.[i]!==undefined?v:7000+i);if(L.find(kind,row)!==t)continue;
  for(let nth=0;;nth++){
   const P=page({1:{id:1,c:[[1],row,[2]]}});await press(P,'lg-more','T|1|c',kind,'refresh',1,nth);const [first,next,last]=P.s.get('T',1).c;if(next===row)break;
   const to=L.find(kind,next),what=t.label+' → '+to?.label;offers++;assert(to&&to!==t,what);assert.equal(Number(to.template[0]),Number(t.template[0]),what);assert.deepEqual([first,last],[[1],[2]]);
   for(const p of t.parameters.filter(p=>p.range?.table)){const same=to.parameters.find(x=>x.range?.table===p.range.table);assert(same,what+' keeps '+p.label);assert.equal(next[same.index],row[p.index],what);}
  }
 }
 assert(offers>120,offers+' offers');assert.deepEqual(troubles.splice(0),[]);
});
check('a condition with several alternatives says all of them and keeps them when changed',async()=>{
 const words=L.sentence('cond',[7,101,3,11,12,13],{...names,ref:(_,id)=>({name:'地点'+id})},{plain:true});for(const id of [11,12,13])assert(words.includes('地点'+id),words);
 const P=page({1:{id:1,c:[[200,10,11,12,13]]}});await press(P,'lg-more','T|1|c','cond','refresh');assert.deepEqual(P.s.get('T',1).c,[[200,-10,11,12,13]]);
});
check('a copied group is added behind what is there, as a copy of its own, conditions and effects apart',async()=>{
 const group=[[7,1,3,30,'备注'],[9999,{a:1}]],gift=[[60,1,5,1]],P=page({1:{id:1,c:group,e:gift},2:{id:2,c:[[4,1,101,50]],e:[]},3:{id:3}}),copied=(at,kind)=>press(P,'lg-set',at,kind,'copy'),paste=(at,kind)=>press(P,'lg-set',at,kind,'clip');
 await copied('T|1|e','effect');await copied('T|1|c','cond');P.s.set('T',1,'c.0.3',99);await paste('T|2|c','cond');assert.deepEqual(P.s.get('T',2).c,[[4,1,101,50],...group],'as it was when it was copied');
 await paste('T|3|c','cond');P.s.set('T',2,'c.1.3',1);assert.deepEqual(P.s.get('T',3).c,group,'also where there was no list yet');await paste('T|2|e','effect');assert.deepEqual(P.s.get('T',2).e,gift);
 await press(P,'lg-set','T|2|c','cond','trash');assert.deepEqual(P.s.get('T',2).c,[]);P.s.undo();assert.equal(P.s.get('T',2).c.length,3);assert.deepEqual(troubles.splice(0),[]);
});
/* A line of the script: its lists are proxies over the text of the segmented dialogue table. */
function script(lines){
 const talks=I.create(Object.entries(lines).map(([id,row])=>[id,JSON.stringify(row)]));W.STUDIO_DOC={S:{doc:{talks},undo:[],redo:[],localIds:{}},editable:()=>true,history(){},updateTextDirty(){},mutate(_,fn){fn();return true;}};
 return {P:{s:W.Desk.docStore({id:'story'}),def:{},root:{querySelector:()=>null}},row:id=>copy(talks[id])};
}
const LINES={1:{id:1,content:'甲',effect:[[1,1,101,2],[60,1,5,1],[9999,'字']],future:{keep:1}},2:{id:2,content:'乙',effect:[]}};
check('effects of a dialogue line are moved, changed, removed and pasted like any others',async()=>{
 const {P,row}=script(LINES),at='TalkCfg|1|effect',other=page({1:{id:1,e:[[1,1,101,9]]}});await press(P,'lg-more',at,'effect','down',0);P.s.set('TalkCfg',1,'effect.0.3',4);await press(P,'lg-more',at,'effect','trash',2);
 assert.deepEqual(row(1),{...LINES[1],effect:[[60,1,5,4],[1,1,101,2]]});await press(other,'lg-set','T|1|e','effect','copy');await press(P,'lg-set','TalkCfg|2|effect','effect','clip');assert.deepEqual(row(2).effect,[[1,1,101,9]]);assert.deepEqual(troubles.splice(0),[]);
});
check('effects of a dialogue line can be copied as well',async()=>{
 const {P,row}=script(LINES);await press(P,'lg-set','TalkCfg|1|effect','effect','copy');await press(P,'lg-set','TalkCfg|2|effect','effect','clip');await press(P,'lg-more','TalkCfg|1|effect','effect','copy',1);
 assert.deepEqual(troubles.splice(0),[]);assert.deepEqual(row(2).effect,LINES[1].effect);assert.deepEqual(row(1).effect,[[1,1,101,2],[60,1,5,1],[60,1,5,1],[9999,'字']]);
});

/* ── Events ── The page of events around made-up rows. `links` is what the server reads out of them. */
async function events(rows,{links=[],folders={},talks={},options={},width=1000}={}){
 const timers=[],doc={events:rows,talks,options},ids=v=>Array.isArray(v)?v.map(Number):[],hasText=t=>!!t.content;let choose=()=>null,answer=()=>true,target=0;
 const lines=vm.createContext({S:{doc},ids,Branches:B,Remote:{hasText,routingTable:t=>t}});vm.runInContext(app('blankLine','deadEnd','links','graphOrder','eventRoots'),lines);
 const own={menu:async(_,items)=>{const it=choose(items.filter(Boolean));await it?.run?.();return it;},ask:async o=>answer(o),save:{flush:async()=>{}},api:async()=>({links,who:{},lines:{},names:{}}),
  // The window that picks an event: the wanted one is clicked at once.
  pop:(_,__,{setup})=>new Promise(close=>{const node={querySelector:()=>({focus(){},querySelector:()=>null})};setup(node,close);node.onclick({target:{closest:()=>({dataset:{id:String(target)}})}});})};
 const window=desk(['desk-store.js','page-flow.js'],own,{setTimeout:fn=>timers.push(fn),clearTimeout(){},document:besides({addEventListener(){},getElementById:()=>null})}),E=window.Desk.events,w=window.Desk.Work.of('m');
 w.take('EventFolderCfg',folders);w.take('EventNoteCfg',{});
 window.STUDIO_DOC={S:{doc,branchFolders:{},order:[],undo:[],project:{id:'m'}},Timeline:T,Branches:B,ids,eventRoots:lines.eventRoots,graphOrder:lines.graphOrder,deadEnd:lines.deadEnd,Remote:{ensure:async()=>{},hasText},
  deleteEvents(list,{before}){before();for(const id of list)delete rows[id];}};
 Object.assign(E,{release(){},linesOf:(_,e)=>[...lines.graphOrder(ids(e?.talkId))],trouble:()=>[],passive:()=>null,chanceOf:e=>e.rate,say:()=>'',kindOf:()=>0,find:()=>['round',[0,''],'']});
 const s={doc,w,native:()=>false,onChange(){},edit:(_,fn)=>fn(s)},root={clientWidth:width,querySelector:()=>({clientWidth:width}),querySelectorAll:()=>Object.keys(rows).map(ev=>({dataset:{ev}}))};
 const P={s,ui:{},id:null,ctx:{project:{id:'m'}},root,source:()=>'mine',name:(_,id)=>'#'+id,paint(){},draw(){},select(id){P.id=id;}};E.refresh(P,0);timers.splice(0).forEach(fn=>fn());await settle();
 return {E,P,D:window.Desk,lines:()=>w.now.EventFolderCfg,
  async link(from,to,kind){P.id=String(from);target=to;choose=items=>items.find(x=>x.v===kind);await E.acts['fl-link'](P,{dataset:{v:'after'}});await settle();},
  async act(name,data,pick,reply){choose=pick||(()=>null);answer=reply||(()=>true);await E.acts[name](P,{dataset:data});await settle();}};
}
const event=(id,more={})=>({id,title:'事件'+id,talkId:[],condition:[],...more}),after=(x,from,to)=>({from,to,kind:'after',at:[{t:'EvtCfg',id:String(to),f:'condition',x:copy(x),v:String(from)}]});
check('removing a relation takes out exactly that part and keeps the other event of the same entry',async()=>{
 for(const [x,gone,left]of [[[3,1,1],1,[]],[[3,1,1,2],1,[[3,1,2]]],[[3,1,1,2],2,[[3,1,1]]],[[3,1,1,1],1,[]],[[3,-1,2],2,[]]]){
  const rows={1:event(1),2:event(2),3:event(3,{condition:[[7,1,3,30],x,[3,1,9]],future:1})},p=await events(rows,{links:[after(x,gone,3)]});
  await p.act('fl-cut',{i:'0'});assert.deepEqual(rows[3],event(3,{condition:[[7,1,3,30],...left,[3,1,9]],future:1}),JSON.stringify(x)+' without '+gone);
 }
 const talks={1:{id:1,content:'末句',effect:[[1,1,101,2],[50,100,2],[50,100,3]]}},options={5:{id:5,nextEvtId:2},6:{id:6,nextEvtId:3}};
 const at=[{t:'TalkCfg',id:'1',f:'effect',x:[50,100,2],v:'2'},...['5','6'].map(id=>({t:'OptionCfg',id,f:'nextEvtId',v:'2'}))],p=await events({1:event(1,{talkId:[1]}),2:event(2),3:event(3)},{talks,options,links:[{from:1,to:2,kind:'next',at}]});
 await p.act('fl-cut',{i:'0'});assert.deepEqual(talks[1].effect,[[1,1,101,2],[50,100,3]]);assert.deepEqual([options[5].nextEvtId,options[6].nextEvtId],[0,3]);
});
check('deleting an event frees the ones that waited for it and takes it out of its story line',async()=>{
 const rows={1:event(1),2:event(2,{condition:[[3,1,1],[7,1,3,30]]}),3:event(3)},p=await events(rows,{folders:{1:{id:1,name:'线',events:[1,2,3]}},links:[after([3,1,1],1,2)]});
 await p.E.erase(p.P,[1]);assert.deepEqual(rows,{2:event(2,{condition:[[7,1,3,30]]}),3:event(3)});assert.deepEqual(p.lines()[1].events,[2,3]);
});
check('an empty second place and a number of times are no events',async()=>{
 for(const [x,left]of [[[3,1,1,0],[]],[[3,1,0,1],[]],[[3,1,1,0,2],[]],[[3,1,1,2,3],[[3,1,2,0,3]]]]){
  const rows={1:event(1),2:event(2),3:event(3,{condition:[x]})},p=await events(rows,{links:[after(x,1,3)]});await p.act('fl-cut',{i:'0'});assert.deepEqual(rows[3].condition,left,JSON.stringify(x));
 }
});
check('an event that is to follow another is queued at every end of it, and only there',async()=>{
 const queue=[50,100,2],line=(id,content,more={})=>({id,content,nextTalk:[],...more}),gives=[1,1,101,2];
 const talks={1:line(1,'问',{option:[110,111,112]}),2:line(2,'有下文',{nextTalk:[3]}),3:line(3,'末句',{effect:[gives]}),4:line(4,'后面只有空白',{nextTalk:[5]}),5:line(5,''),6:line(6,'判定',{check:[[7,1,3,30]],nextTalk:[3],nextTalk2:[4]})};
 const options={110:{id:110,talkId:[6]},111:{id:111,talkId:[],effect:[gives]},112:{id:112,talkId:[2]}},rows={1:event(1,{talkId:[1]}),2:event(2,{type:2,npc:3,condition:[[999,1000],[7,1,3,30]]}),3:event(3)};
 const p=await events(rows,{talks,options});await p.link(1,2,'next');await p.link(1,2,'next');
 assert.deepEqual([talks[3].effect,talks[4].effect,options[111].effect],[[gives,queue],[queue],[gives,queue]],'once each');assert.deepEqual([talks[3].option,talks[4].option],[[1],[1]],'the game goes on from the closing mark');
 for(const row of [talks[1],talks[2],talks[5],talks[6],options[110],options[112]])assert.equal(row.effect,undefined,JSON.stringify(row));
 assert.deepEqual([rows[2].type,rows[2].npc,rows[2].condition],[0,0,[[3,1,1],[7,1,3,30]]]);await p.link(3,2,'after');assert.deepEqual(rows[2].condition,[[3,1,1],[7,1,3,30],[3,1,3]]);
});
check('settings taken over by other events never make one wait for itself',async()=>{
 const rows={1:event(1,{condition:[[3,1,2],[7,1,3,30]],mapId:4}),2:event(2,{condition:[[2,0,5]]}),3:event(3,{mapId:9})},p=await events(rows);p.P.id='1';p.P.ui.pick=[1,2,3];
 await p.act('fl-batch',{},items=>items.find(x=>x.icon==='copy'),o=>o.collect({elements:{condition:{checked:true}}}));
 assert.deepEqual([rows[2].condition,rows[3].condition,rows[3].mapId],[[[7,1,3,30]],[[3,1,2],[7,1,3,30]],9]);rows[3].condition[1][3]=99;assert.equal(rows[1].condition[1][3],30,'every event has conditions of its own');
});
check('a chosen span becomes exactly these rounds, every other condition stays',async()=>{
 const keep=[[7,1,3,30],[3,1,9],[9999,'字']],rows={1:event(1),2:event(2)},p=await events(rows);p.P.ui.pick=[1,2];
 for(const [a,b]of pairs(range(1,61),range(1,61)).filter(([a,b])=>a===b||(a+b)%7===0)){
  rows[1].condition=[keep[0],[2,10,2005],keep[1],[1,20,2],keep[2]];rows[2].condition=[];
  await p.act('fl-batch',{},items=>items.find(x=>x.icon==='daily'),o=>o.collect({elements:{a:{value:String(a)},b:{value:String(b)}}}));
  for(const id of [1,2])assert.deepEqual(p.D.when(rows[id].condition).rounds,range(Math.min(a,b),Math.max(a,b)),a+' to '+b);assert.deepEqual(rows[1].condition.filter(x=>!p.D.when([x]).timed),keep);
 }
});
check('an event is in one story line at a time, wherever a selection is moved',async()=>{
 const random=dice(23),folders={1:{id:1,name:'甲',order:1,events:[1,2,3],note:'留'},2:{id:2,name:'乙',order:2,events:[4,5]},3:{id:3,name:'丙',order:3,events:[]}},p=await events(Object.fromEntries(range(1,12).map(id=>[id,event(id)])),{folders});
 for(let n=0;n<120;n++){
  const pick=range(1,12).filter(()=>!random(4)),to=random(4),others=f=>f.events.filter(id=>!pick.includes(id));if(!pick.length)continue;p.P.ui.pick=pick;const before=copy(p.lines());
  await p.act('fl-moveto',{},items=>items.find(x=>x.v===to&&!x.disabled));const all=Object.values(p.lines()).flatMap(f=>f.events);assert.equal(new Set(all).size,all.length);
  for(const f of Object.values(p.lines())){assert.deepEqual(others(f),others(before[f.id]),'the others keep their order');if(f.id===to)assert.deepEqual(f.events.filter(id=>pick.includes(id)),pick);}
  if(to)for(const id of pick)assert(p.lines()[to].events.includes(id));assert.equal(p.lines()[1].note,'留');
 }
});
check('the map shows each event once and apart from the others, causes to the left of what follows, circles marked',async()=>{
 for(let seed=1;seed<=80;seed++){
  const random=dice(seed),n=1+random(30),rows=Object.fromEntries(range(1,n).map(id=>[id,event(id)])),folders={},free=new Set(range(1,n));
  const links=range(1,random(n*2)).map(()=>({from:1+random(n),to:1+random(n),kind:['after','next','option','switch','not'][random(5)],at:[]})).filter(l=>l.from!==l.to);
  for(const f of range(1,random(4))){const own=[...free].filter(()=>!random(3));own.forEach(id=>free.delete(id));folders[f]={id:f,name:'线'+f,order:f,events:own};}
  const p=await events(rows,{links,folders,width:500+random(1500)}),html=p.E.map(p.P),{pos,loop,bands,edges,w,h}=p.P.flow,at=[...pos.values()];
  assert.deepEqual([...pos.keys()].sort((a,b)=>a-b),range(1,n));assert(!/NaN|undefined/.test(html));assert.equal(bands.reduce((sum,b)=>sum+b.n,0),n);
  at.forEach(([x,y],i)=>{assert(x>=0&&y>=0&&x+204<=w&&y+62<=h,'inside');for(const [a,b]of at.slice(i+1))assert(Math.abs(a-x)>=204||Math.abs(b-y)>=62,'apart, seed '+seed);});
  const causes=id=>links.filter(l=>l.kind!=='not'&&l.to===id).map(l=>l.from),circle=id=>{const seen=new Set(),go=causes(id);while(go.length){const x=go.pop();if(x===id)return true;if(!seen.has(x)){seen.add(x);go.push(...causes(x));}}return false;};
  assert.deepEqual([...loop].sort((a,b)=>a-b),range(1,n).filter(circle));for(const l of edges)if(l.kind!=='not'&&!loop.has(l.from)&&!loop.has(l.to))assert(pos.get(l.from)[0]<pos.get(l.to)[0]);
 }
 const long=await events(Object.fromEntries(range(1,1000).map(id=>[id,event(id)])),{links:range(1,999).map(id=>({from:id,to:id+1,kind:'after',at:[]}))});long.E.map(long.P);assert.equal(long.P.flow.pos.size,1000);
});

/* ── Words ── */
check('a ready-made condition or effect has one name on every page',()=>{
 // An attribute goes by the general name or by its own (主角属性, 智力). 60,1 is an item received as well as an item held.
 const general={'1,1':'主角属性','4,1':'主角属性','1,10':'属性获取率','1,11':'每回合属性'},names={};
 for(const file of fs.readdirSync(root).filter(name=>/^page-.*\.js$/.test(name)))for(const [,name,a,b,c]of read(file).matchAll(/\['([^'\[\]]+)', \[(\d+), (-?\d+)(?:, (-?\d+))?/g)){
  const kind=a+','+b;if(name!==general[kind])(names[kind in general||kind==='2,8'||kind==='1,98'?kind+','+c:kind]||=new Map()).set(name,file);
 }
 assert(Object.keys(names).length>25);for(const [kind,list]of Object.entries(names))if(kind!=='60,1')assert.equal(list.size,1,kind+' is called '+[...list].map(([name,file])=>name+' ('+file+')').join(', '));
});

(async()=>{
 let failed=0;await L.ready();
 for(const [promise,fn]of checks)try{await fn();}catch(error){failed++;console.error('✗ '+promise+'\n'+String(error.stack||error).split('\n').slice(0,40).join('\n'));}
 if(failed)process.exitCode=1;else console.log('DESK_RULES_OK '+checks.length+' promises');
})();
