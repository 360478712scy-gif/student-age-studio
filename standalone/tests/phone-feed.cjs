'use strict';
// The preview of a post follows the game's own clock: it looks every ten seconds, shows everything that is due at once
// and counts a reply from the comment above it. Also here: whom a comment names, picture tags in messages, and fields
// that only show where the game reads them (goals drawn from a pool, new-year plans, the rules of the romance extension).
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),{launch,entered}=require('./editor-server.cjs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r])),P=700001,n=k=>P*100+k;
const note=(id,roles,content,more)=>({id,roles,parent:0,content,comments:[],options:[],effect:[],condition:[],personality:[],...more}),post=(id,more)=>({id,role:9001,title:'',content:'晚霞',imgs:[],thumbs:[],comments:[],options:[],cond:[],thumbCnt:0,visitCnt:0,...more});
const goal=(id,name,more)=>({id,name,group:999,reward:[],before:0,condition:[],desc:null,demand:[],weight:0,next:0,round:0,fail:[],finishTalk:[],failTalk:[],tag:1,finishType:0,npc:9001,targetRound:0,...more});
(async()=>{let server,browser;try{
 server=await launch({
  PersonCfg:rows({id:9001,name:'林小满',init:[2],gender:2},{id:9002,name:'周同学',init:[2],gender:1},{id:9003,name:'许同学',init:[2],gender:1}),PersonGrowCfg:rows({id:9001,attr:[1,1,1],grow:[[1,1,1]],personalitys:[]}),
  KZoneContentCfg:rows(post(P,{thumbs:[[9002,0],[9003,11]],comments:[[n(1),0],[n(2),3],[n(3),12]],options:[n(4),n(5)]}),post(700002)),
  KZoneCommentCfg:rows(note(n(1),[9002,9001],'好看',{comments:[[n(6),2]]}),note(n(2),[9003],'下次叫我',{options:[n(7)]}),note(n(3),[9002],'真的吗',{condition:[[1,12,0,9]]}),note(n(4),[0],'发给我'),note(n(5),[0],'早点回家'),note(n(6),[9001,9002],'谢谢',{parent:n(1)}),note(n(7),[0,9003],'一起',{parent:n(2)})),
  PhoneMsgCfg:rows({id:880101,role:9001,content:'到了吗<sprite=12>',next:[880102],option:null,cond:[],effect:[]},{id:880102,role:0,content:'到了<sprite=60>',next:[],option:null,cond:[],effect:[]}),
  IntentCfg:rows(goal(1300001,'打扫',{next:1300002}),goal(1300002,'买锁',{group:1300002,weight:1}),goal(1300003,'早起',{group:100,tag:2}),goal(1300004,'独立')),
 });
 browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1280,height:760}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const rest=(ms=250)=>page.waitForTimeout(ms),open=async(id,row)=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await page.waitForFunction(id=>DeskHost.page?.def0?.id===id&&!!DeskHost.page.s,id,{polling:50});await page.evaluate(row=>DeskHost.page.select(String(row)),row);await rest();};
 const state=()=>page.evaluate(()=>{const f=DeskHost.page.feed;return {at:f.now,shown:f.list().map(i=>i%100),likes:f.likes,soon:Number.isFinite(f.soon())?f.soon():null};}),hold=()=>page.evaluate(()=>{const f=DeskHost.page.feed;f.beat=()=>{};}),roles=id=>page.evaluate(id=>DeskHost.page.s.get('KZoneCommentCfg',id).roles,id),fields=()=>page.evaluate(()=>[...document.querySelectorAll('.b-main [data-hot]')].map(n=>n.dataset.hot.split('|').at(-1)));

 // What is due by the tenth second comes with it; a reply counts from the comment it answers and waits for the next look.
 await open('space',P);await page.click('[data-do=kz-play]');await hold();let s=await state();assert.deepEqual([s.shown,s.likes],[[1],[9002]]);
 const pass=t=>page.evaluate(t=>{const f=DeskHost.page.feed;f.pass(t);DeskHost.page.draw();},t);await pass(9.5);assert.deepEqual((await state()).shown,[1],'three seconds have long passed, but the game has not looked yet');
 await pass(.6);s=await state();assert.deepEqual([s.shown,s.likes],[[1,6,2],[9002]]);await pass(9);assert.deepEqual((await state()).shown,[1,6,2]);await pass(1);s=await state();assert.deepEqual([s.shown,s.likes,s.soon],[[1,6,2,3],[9002,9003],null]);
 // The lead's own comment is there at once; each post and each comment can be answered once.
 await page.click('[data-do=kz-again]');await hold();await page.click('.kg-hit');assert.equal(await page.locator('.kg-o').count(),2);await page.click('.kg-o >> nth=1');assert.deepEqual((await state()).shown,[1,5]);assert.equal(await page.locator('.kg-b').count(),0);
 await page.click('[data-do=kz-skip]');assert.equal((await state()).at,10);await page.click('.kg-c.can');await page.click('.kg-o');assert((await state()).shown.includes(7));assert.equal(await page.locator('.kg-c.can').count(),0);
 // An unmet condition keeps its comment out.
 await page.click('.kz-if .sw');await hold();for(let i=0;i<4;i++)if(await page.locator('[data-do=kz-skip]:not([disabled])').count())await page.click('[data-do=kz-skip]');assert(!(await state()).shown.includes(3));await page.click('.kz-if .sw');await hold();
 // Saving, the other theme, folding and a smaller window leave the running preview alone.
 await page.click('[data-do=kz-skip]');const mark=()=>page.evaluate(()=>{window.kept=[...document.querySelectorAll('.kg-c')];document.querySelector('.b-main .b-bd').scrollTop=40;}),same=()=>page.evaluate(()=>[window.kept.length,[...document.querySelectorAll('.kg-c')].every((n,i)=>n===window.kept[i]),document.querySelector('.b-main .b-bd').scrollTop]);
 for(const [name,run]of Object.entries({saving:()=>page.evaluate(()=>STUDIO_NAV.saveAll()),theme:async()=>{await page.evaluate(()=>STUDIO_SET_THEME('day'));await rest(700);await page.evaluate(()=>STUDIO_SET_THEME('night'));await rest(700);},folding:async()=>{await page.evaluate(()=>Desk.fold.all());await rest(800);await page.evaluate(()=>Desk.fold.all());await rest(800);},'another page':async()=>{await page.evaluate(()=>STUDIO_NAV.openPage('messages'));await rest(700);await page.evaluate(()=>STUDIO_NAV.openPage('space'));await rest(700);}})){await mark();const before=[await state(),await same()];await run();assert.deepEqual([await state(),await same()],before,name);}
 await page.evaluate(()=>DeskHost.page.select('700002'));await rest();assert.equal(await page.evaluate(()=>DeskHost.page.feed),null,'another post ends the preview');

 // A comment on the post names no one, a reply names whom it answers, and both follow when a person is exchanged.
 const choose=id=>page.evaluate(id=>{Desk.pickRecord=async()=>id;},id),now=()=>page.evaluate(()=>DeskHost.page.ui.note);
 await choose(9002);await page.click('.kz>.row [data-do=kz-reply]');await rest();const a=await now();assert.deepEqual(await roles(a),[9002]);await choose(9003);await page.click(`.kz-c[data-note="${a}"] [data-do=kz-reply]`);await rest();const b=await now();assert.deepEqual(await roles(b),[9003,9002]);
 await page.click(`.kz-c[data-note="${a}"] p`);await rest();await choose(9001);await page.click('[data-do=kz-author]');await rest();assert.deepEqual([await roles(a),await roles(b)],[[9001],[9003,9001]]);await choose(9002);await page.click('[data-do=kz-role]');await rest();assert.deepEqual(await roles(b),[9003,9002]);
 await page.evaluate(()=>STUDIO_NAV.saveAll());await rest(900);assert.deepEqual(server.read('KZoneCommentCfg')[a].roles,[9001]);
 // Text boxes are as tall as what is in them.
 await page.evaluate(()=>DeskHost.page.s.set('KZoneContentCfg',700002,'content','一\n二\n三'));await rest();assert(await page.evaluate(()=>{const n=document.querySelector('.kz-p .kz-t');return n.clientHeight>=n.scrollHeight&&n.clientHeight>60;}));

 // Messages know the attribute icons only, and the list of replies prints the tag as it is written.
 await open('messages',880101);await page.click('[data-do=ms-play]');await rest();assert.equal(await page.locator('.ms.play .game-icon').count(),1);assert.equal(await page.locator('.ms-pick button').innerText(),'到了<sprite=60>');await page.click('[data-do=ms-play]');
 await page.click('[data-do=ms-plain]');await rest();assert.equal(await page.evaluate(()=>DeskHost.page.s.get('PhoneMsgCfg',880101).content),'到了吗');assert.equal(await page.locator('[data-do=ms-plain]').count(),0);

 // Goals: a goal to finish first and the weight matter in a pool that something leads to, the outlook only for new-year plans.
 for(const [id,want]of [[1300001,[]],[1300002,['before','weight']],[1300003,['renshengguan']],[1300004,[]]]){await open('goals',id);assert.deepEqual((await fields()).filter(f=>['before','weight','renshengguan'].includes(f)),want,String(id));}

 // The rules of the romance extension show once a mod has them, and go with the switch.
 const love=async()=>{await page.evaluate(()=>{DeskHost.page.ui.part='love';DeskHost.page.draw();});await rest();return page.locator('.love-own').count();};await open('persons',9001);assert.equal(await love(),0);
 await page.evaluate(()=>DeskHost.page.s.add('PersonRomanceCfg',{enabled:true,male:true,female:false,minGrade:8,minRelation:5,minFavor:50,favorWeight:.2,attrWeight:.3,conditions:[]},9002));await rest();assert.equal(await love(),1);assert.equal((await fields()).includes('minGrade'),false,'someone else has them');
 await page.click('.love-own .tg');await rest();assert((await fields()).includes('minGrade'));await page.evaluate(()=>STUDIO_NAV.saveAll());await rest(900);
 const saved=(await server.api('bench?projectId='+encodeURIComponent(await page.evaluate(()=>STUDIO_CURRENT_PROJECT()))+'&tables=PersonRomanceCfg&refs=&known=')).tables.PersonRomanceCfg.local;assert.deepEqual([saved[9001].minGrade,saved[9001].male,saved[9002].minGrade],[7,true,8]);
 // The guide of the page stops at these rules when they are there and puts the page back afterwards.
 await page.evaluate(()=>{DeskGuide.start('persons');});const met=[];for(let i=0;i<9;i++){await page.waitForFunction(()=>DeskGuide.live&&!DeskGuide.live.busy,null,{timeout:9000});const at=await page.evaluate(()=>DeskGuide.live);if(at.mid)break;met.push(at.step);await page.evaluate(()=>{DeskGuide.next();});await rest(150);}assert(met.includes('love'),met.join());await page.evaluate(()=>DeskGuide.stop());await rest();assert.equal(await page.locator('.love-own').count(),1);
 await page.click('.love-own .tg >> nth=0');await rest();assert.equal(await page.evaluate(()=>DeskHost.page.s.mine('PersonRomanceCfg',9001)),false);await page.evaluate(()=>DeskHost.page.undo());await rest();assert.equal(await page.evaluate(()=>DeskHost.page.s.mine('PersonRomanceCfg',9001)),true);
 // A damaged file of these rules hides them; the people page opens all the same and the file stays as it is.
 const file=path.join(server.folder,'../../StudentAgeStudio/character-romance.json');fs.writeFileSync(file,'{"9001": [');await page.reload();await entered(page);await open('persons',9001);assert.equal(await love(),0);assert(await page.locator('.love-r').count()>0);assert.equal(fs.readFileSync(file,'utf8'),'{"9001": [');
 assert.deepEqual(errors,[]);console.log('phone and rule fields ok');
}finally{await browser?.close();await server?.stop();}})().catch(e=>{console.error(e);process.exitCode=1;});
