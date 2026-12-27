'use strict';
// Nothing the author is looking at may jump back: scroll positions, the chosen entry, the caret and what is being
// typed survive saving, changes made by another program, page changes, folding, themes, windows and undo.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),{launch,entered}=require('./editor-server.cjs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const items=Object.fromEntries(Array.from({length:60},(_,i)=>[1200001+i,{id:1200001+i,name:'物品 '+(i+1),desc:'第 '+(i+1)+' 件物品的说明。',prize:i}]));
const lines=Object.fromEntries(Array.from({length:40},(_,i)=>[901001001+i,{id:901001001+i,content:'第 '+(i+1)+' 句。',nextTalk:i<39?[901001002+i]:[]}]));
(async()=>{let server,browser;try{
 server=await launch({ItemCfg:items,EvtCfg:{901001:{id:901001,title:'长事件',type:1,talkId:[901001001],condition:[]}},TalkCfg:lines,OptionCfg:{},PersonCfg:{9001:{id:9001,name:'新同学',sex:2}}});
 browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1280,height:760}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const calm=async()=>{await page.waitForFunction(()=>!STUDIO_WORKSHOP_NAV.busy()&&!Desk.save.busy);await page.waitForTimeout(420);},open=async id=>{await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await calm();};
 const elsewhere=async(name,change)=>{const file=path.join(server.folder,name+'.json'),rows=JSON.parse(fs.readFileSync(file,'utf8'));change(rows);fs.writeFileSync(file,JSON.stringify(rows));await page.evaluate(()=>dispatchEvent(new Event('focus')));await page.waitForTimeout(900);};
 const everywhere={
  saving:()=>page.evaluate(()=>STUDIO_NAV.saveAll()),
  'a change by another program':()=>elsewhere('ShopCfg',rows=>{rows[Date.now()%1e6+1]={id:1};}).catch(()=>{}),
  'the other theme':async()=>{await page.evaluate(()=>STUDIO_SET_THEME('day'));await page.waitForTimeout(600);await page.evaluate(()=>STUDIO_SET_THEME('night'));await page.waitForTimeout(600);},
  'folding both sides and back':async()=>{await page.evaluate(()=>Desk.fold.all());await page.waitForTimeout(900);await page.evaluate(()=>Desk.fold.all());await page.waitForTimeout(900);},
  'a smaller window':async()=>{await page.setViewportSize({width:1200,height:720});await page.waitForTimeout(250);await page.setViewportSize({width:1280,height:760});},
 };
 // An entry in the middle of a long list, its form scrolled, the caret inside its text.
 await open('items');await page.click('.li[data-row="1200031"]');await calm();
 const look=()=>page.evaluate(()=>{const f=document.activeElement;return {id:DeskHost.page.id,list:document.querySelector('.li-box').scrollTop,form:document.querySelector('.b-main .b-bd').scrollTop,focus:f===window.box,text:f.value,caret:f.selectionStart};});
 const settle=()=>page.evaluate(()=>{document.querySelector('.li-box').scrollTop=700;const b=[...document.querySelectorAll('.b-main textarea')].find(n=>n.value.includes('说明'));window.box=b;b.focus({preventScroll:true});b.setSelectionRange(3,3);document.querySelector('.b-main .b-bd').scrollTop=60;});
 for(const [name,run]of Object.entries(everywhere)){await settle();if(name==='saving')await page.keyboard.type('改');const before=await look();assert(before.focus&&before.list===700,name);await run();await calm();assert.deepEqual(await look(),before,'items, '+name);}
 // Another page and back: the page is as it was left, without reading it again.
 await settle();const left=await look();await open('persons');await open('home');await open('items');const back=await look();assert.deepEqual([back.id,back.list,back.form],[left.id,left.list,left.form]);
 // The stage: a line in the middle, the list scrolled, a tab of the panel chosen.
 await open('story');await page.evaluate(async()=>{await STUDIO_ENTER_EVENT(901001);STUDIO_WORKSHOP_NAV.hide();});await calm();await page.evaluate(()=>{STUDIO_DOC.selectTalk(901001020);document.querySelector('#story-side-tabs [data-side=flow]').click();});await calm();
 const stage=()=>page.evaluate(()=>({line:STUDIO_DOC.S.selected,list:document.querySelector('#talk-list').scrollTop,tab:document.querySelector('#story-side-tabs [aria-pressed=true]').dataset.side,same:window.scene===document.querySelector('#large-scene').firstElementChild}));
 everywhere['another line changed elsewhere']=()=>elsewhere('TalkCfg',rows=>{rows[901001039].content='别处改过。';});
 everywhere['undo and redo']=async()=>{await page.evaluate(()=>{const A=STUDIO_DOC;A.mutate('改对话',()=>{A.S.doc.talks[901001003].content+='。';});});await page.evaluate(()=>STUDIO_NAV.action('undo'));await page.waitForTimeout(300);await page.evaluate(()=>STUDIO_NAV.action('redo'));await page.waitForTimeout(300);};
 for(const [name,run]of Object.entries(everywhere)){await page.evaluate(()=>{document.querySelector('#talk-list').scrollTop=500;window.scene=document.querySelector('#large-scene').firstElementChild;});await page.waitForTimeout(120);const before=await stage();assert.equal(before.list,500);await run();await calm();assert.deepEqual(await stage(),before,'stage, '+name);}
 assert.equal(await page.evaluate(()=>STUDIO_DOC.S.doc.talks[901001039].content),'别处改过。');
 // Saving puts new numbers in order: the option being typed, its opened conditions and the lines picked for removal stay.
 await page.evaluate(()=>{const A=STUDIO_DOC;A.selectTalk(901001005);A.addTalk(false,{line:{text:'插入的一句。',role:null}});A.selectTalk(901001040);DeskStory.open('flow');});await calm();
 await page.click('[data-do=st-how][data-v=pick]');await page.waitForTimeout(250);await page.keyboard.type('留下');await page.click('.fw-r [data-do=st-part][data-k=p]');await page.waitForTimeout(250);await page.evaluate(()=>{const n=document.querySelector('.fw-r>input');window.box=n;n.focus();n.setSelectionRange(1,1);});
 const option=()=>page.evaluate(()=>({same:document.activeElement===window.box,caret:window.box.selectionStart,text:window.box.value,open:!!document.querySelector('.fw-d .lg-add'),line:STUDIO_DOC.S.doc.talks[STUDIO_DOC.S.selected].content})),before=await option(),old=await page.evaluate(()=>window.box.dataset.set);assert(before.same&&before.open);await page.evaluate(()=>STUDIO_NAV.saveAll());await calm();assert.deepEqual(await option(),before,'an option after its number changed');assert.notEqual(await page.evaluate(()=>window.box.dataset.set),old);
 await page.click('.fw-r [data-do=st-opt-line]');await page.waitForTimeout(250);await page.keyboard.type('分支里的一句。');assert.equal(await page.evaluate(()=>{const A=STUDIO_DOC,f=A.S.branchFolders[A.S.activeFolder];return f?.talkIds.length===1&&A.talk().content;}),'分支里的一句。');
 await page.evaluate(()=>{STUDIO_DOC.selectTalk(901001002);STUDIO_DOC.addTalk(false,{line:{text:'再插入一句。',role:null}});});await calm();await page.click('[data-dialogue-select=open]');await page.click('#talk-list .talk-card:has-text("第 8 句")');const picked=()=>page.evaluate(()=>[...document.querySelectorAll('.dialogue-batch-selected .talk-snippet')].map(n=>n.textContent)),chosen=await picked();assert.equal(chosen.length,1);await page.evaluate(()=>STUDIO_NAV.saveAll());await calm();assert.deepEqual(await picked(),chosen,'lines picked for removal');await page.click('[data-dialogue-select=close]');
 // Leaving for the settings of the event and coming back shows the line that was left, a preview from there starts at the first one.
 await page.click('#talk-list .talk-card:has-text("第 9 句")');await open('story');await page.evaluate(()=>STUDIO_ENTER_EVENT(901001).then(()=>STUDIO_SHOW_STAGE()));await calm();assert.equal(await page.evaluate(()=>STUDIO_DOC.talk().content),'第 9 句。');
 // Saving during a preview: the story goes on from the line on the screen, and leaving shows the line it was started from.
 await page.evaluate(()=>{const A=STUDIO_DOC;A.selectTalk(A.visibleIds()[3]);A.addTalk(false,{line:{text:'预览前插入。',role:null}});});await calm();await page.click('#talk-list .talk-card:has-text("第 11 句")');await page.click('[data-action=preview-story]');await page.waitForFunction(()=>STUDIO_PREVIEW_ACTIVE()&&document.querySelector('#large-scene .scene-dialogue p').textContent.includes('第 11 句。'));await page.keyboard.press('Meta+s');await page.waitForFunction(()=>!STUDIO_DOC.S.dirty&&!Desk.save.busy);await page.waitForTimeout(300);await page.mouse.click(600,200);await page.waitForFunction(()=>document.querySelector('#large-scene .scene-dialogue p').textContent.includes('第 12 句。'));await page.keyboard.press('Escape');await page.click('.play-menu [data-go=leave]');await page.waitForFunction(()=>!STUDIO_PREVIEW_ACTIVE());await calm();assert.equal(await page.evaluate(()=>STUDIO_DOC.talk().content),'第 11 句。');
 // Clicking quickly through the sections ends where the last click went, and nothing is lost on the way.
 await page.evaluate(()=>{for(const id of ['home','persons','items','goals','messages'])STUDIO_NAV.openPage(id);});await page.waitForFunction(()=>DeskHost.feature==='messages'&&!STUDIO_NAV.busy,null,{timeout:15000});
 assert.deepEqual(errors,[]);console.log('NO_RESET_OK list, form, caret and typing on a page; line, list, tab and scene on the stage; '+Object.keys(everywhere).join(', '));
}finally{await browser?.close();await server?.stop();}
})().catch(error=>{console.error(error);process.exitCode=1;});
