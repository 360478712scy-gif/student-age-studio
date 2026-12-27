'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// The empty row at the end of a list takes a new line, comment or option. What stands in it is saved with everything else,
// also when nobody has pressed Enter yet, and the empty row does not keep undo for itself.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r]));
const tables={
 PersonCfg:rows({id:9001,name:'新同学',sex:2,init:[2]},{id:9002,name:'同桌',sex:1,init:[2]}),
 PhoneMsgCfg:rows({id:900101,role:9001,content:'在吗？',next:[],cond:[],effect:[],option:null}),
 KZoneContentCfg:rows({id:9101,role:9001,content:'说说',comments:[],options:[],thumbs:[],cond:[],imgs:[]}),KZoneProfileCfg:rows({id:9001,name:'新同学',icon:0,desc:'',theme:1,font:101,fontColor:201,fontSize:40}),
 NewsCfg:rows({id:4801,round:48,big:'新闻',type:0,content:'正文',img:'',comments:[],cond:[],effects:[]}),
 EndingPartCfg:rows({id:900001,step:2,title:'第一段',date:[2016,9],desc:'开头。',texture:[],cond:[],effect:[],options:[9000011],evt:[],type:1,job:0}),EndingOptionCfg:rows({id:9000011,txt:'留下',part:0,part2:0,cond:[],effect:[]}),
 EvtCfg:rows({id:901001,title:'相遇',type:1,talkId:[901001001],condition:[[2,0,5]]}),TalkCfg:rows({id:901001001,content:'第一句。',roleIds:[9001],option:[90100101],nextTalk:[]}),OptionCfg:rows({id:90100101,content:'已有的选项'}),
};
(async()=>{let server,browser;try{
 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());});
 const all=()=>fs.readdirSync(server.folder).map(n=>fs.readFileSync(path.join(server.folder,n),'utf8')).join('\n')+(()=>{try{return fs.readFileSync(path.join(server.folder,'../../StudentAgeStudio/outlines.json'),'utf8');}catch{return'';}})();
 // [what it is, how to get there, the empty row]
 const places=[
  ['短信',async()=>{await page.evaluate(()=>STUDIO_NAV.openPage('messages'));},'[data-say]'],
  ['评论',async()=>{await page.evaluate(()=>STUDIO_NAV.openPage('posts'));},'[data-remark]'],
  ['留言',async()=>{await page.evaluate(async()=>{await STUDIO_NAV.openPage('profiles');DeskHost.page.select('9001');});},'[data-board=new]'],
  ['新闻评论',async()=>{await page.evaluate(()=>STUDIO_NAV.openPage('news'));},'[data-newsay]'],
  ['结局选项',async()=>{await page.evaluate(()=>STUDIO_NAV.openPage('endings'));},'[data-newopt]'],
  ['气泡台词',async()=>{await page.evaluate(async()=>{await STUDIO_NAV.openPage('negotiation');const P=DeskHost.page;P.showTab(P.def0.tabs.find(t=>t.label==='舌战规则').id);P.ui.part='talk';P.draw();});},'[data-nd-say]'],
  ['大纲章节',async()=>{await page.evaluate(async()=>{await STUDIO_NAV.openPage('outline');if(!Object.keys(DeskHost.page.s.w.now.StoryOutlineCfg||{}).length)await DeskHost.page.add();});},'[data-newch]'],
  ['选项',async()=>{await page.evaluate(async()=>{await STUDIO_NAV.openPage('story');await STUDIO_ENTER_EVENT(901001);await STUDIO_SHOW_STAGE();STUDIO_DOC.selectTalk(901001001);DeskStory.open('flow');});},'.fw [data-newopt]'],
 ];
 for(const [name,go,row]of places){
  await go();const box=page.locator(row).last();await box.waitFor();await box.click();const words='空行里的'+name;await page.keyboard.type(words);
  await page.evaluate(()=>STUDIO_NAV.saveAll());assert(all().includes(words),name+'：保存后没有写入文件');
  assert.equal(await page.locator(row).last().inputValue(),'',name+'：写入后空行应清空');
 }
 // Another tab of the same page takes it over as well, and what is said about it follows the word that it was saved.
 await page.evaluate(()=>STUDIO_NAV.openPage('posts'));const told=()=>page.evaluate(()=>document.querySelector('#toast-region').textContent),left=t=>page.evaluate(t=>Object.values(DeskHost.page.s.local('KZoneCommentCfg')).some(r=>r.content===t),t);
 await page.locator('[data-remark]').fill('换页签以前');await page.evaluate(()=>DeskHost.page.showTab('profile'));assert.equal(await left('换页签以前'),true);await page.evaluate(()=>DeskHost.page.showTab('post'));
 await page.locator('[data-remark]').fill('保存以前');await page.keyboard.press(process.platform==='darwin'?'Meta+s':'Control+s');await page.waitForFunction(()=>/^已保存/.test(document.querySelector('#toast-region').textContent));assert.match(await told(),/^已保存。尚未选择评论人/);
 // Undo works from the empty row, where the cursor is after Enter.
 await page.evaluate(async()=>{await STUDIO_NAV.openPage('messages');});const count=()=>page.evaluate(()=>Object.keys(DeskHost.page.s.local('PhoneMsgCfg')).length),before=await count();
 await page.locator('[data-say]').click();await page.keyboard.type('再来一条');await page.keyboard.press('Enter');await page.waitForTimeout(150);assert.equal(await count(),before+1);await page.keyboard.press(process.platform==='darwin'?'Meta+z':'Control+z');await page.waitForTimeout(150);assert.equal(await count(),before,'空行里按撤销');
 // The options of an ending stay behind its last segment, whatever happens to the segments before.
 await page.evaluate(()=>STUDIO_NAV.openPage('endings'));const ending=()=>page.evaluate(()=>{const s=DeskHost.page.s,ids=Object.keys(s.local('EndingPartCfg')).map(Number).filter(i=>s.get('EndingPartCfg',i).type===1).sort((a,b)=>a-b);return ids.map(i=>(s.get('EndingPartCfg',i).options||[]).length);});const had=(await ending()).at(-1);assert(had>=2);
 await page.click('[data-do=ed-add]');await page.waitForTimeout(200);assert.deepEqual(await ending(),[0,had]);assert.equal(await page.locator('.ed-o:not(.new)').count(),had);
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
