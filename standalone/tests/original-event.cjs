'use strict';
const PACE=process.env.CI?4:1; // a shared build machine is several times slower than a desk
// An event of the original is taken into a mod, changed or not, and given back: nothing of it is left behind, above all no empty lines, which would silence it in the game.
const assert=require('node:assert/strict'),path=require('node:path'),{execFileSync}=require('node:child_process'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// A made-up original, as extract_catalog leaves it.
const ORIGINAL=`
import json,sys
sys.path.insert(0,sys.argv[1])
import server,original_dialogue
from storage_paths import game_cache
game=server.Path(sys.argv[2]);cache=game_cache(game);cache.mkdir(parents=True,exist_ok=True)
lines={str(1001000+n):{**server.inert_talk(1001000+n,[1001001+n] if n<4 else []),'content':'原版第%d句'%n} for n in range(1,5)}
event={'id':1001,'title':'原版事件','type':0,'npc':0,'mapId':0,'rate':1,'maxcount':1,'talkId':[1001001],'condition':[[2,100,3]],'effect':[],'options':[]}
schemas=json.loads((server.Path(sys.argv[1])/'catalog-schema.json').read_text(encoding='utf-8'))['schemas']
(cache/'game-catalog.json').write_text(json.dumps({'schemas':schemas,'baseTalkIds':list(lines),'tables':{'EvtCfg':{'1001':event}}}),encoding='utf-8')
original_dialogue.write(game,lines,{})
`;
(async()=>{let server,browser;try{
 server=await launch({EvtCfg:{}});const temp=path.resolve(server.folder,'../../../..'),root=path.join(__dirname,'..');
 execFileSync(process.env.STUDIO_PYTHON||(process.platform==='win32'?'python':'python3'),['-B','-c',ORIGINAL,root,path.join(temp,'Game')],{env:{...process.env,STUDIO_USER_DATA_ROOT:path.join(temp,'User'),STUDIO_CACHE_ROOT:path.join(temp,'Cache'),STUDIO_BACKUP_ROOT:path.join(temp,'Backups')}});
 browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(15000*PACE);
 await page.goto(server.url);await entered(page);await page.evaluate(()=>{Desk.state.set('guide',{welcome:1,off:true});document.querySelectorAll('dialog[open]').forEach(d=>d.close());STUDIO_NAV.openPage('story');});await page.waitForFunction(()=>DeskHost.page?.def0.id==='story'&&DeskHost.page.s);
 const take=()=>page.evaluate(()=>STUDIO_OVERRIDE_ORIGINAL_EVENT(1001)),give=()=>page.evaluate(()=>STUDIO_RESTORE_ORIGINAL_EVENT(1001)),save=()=>page.evaluate(()=>Desk.save.run()),read=name=>{try{return server.read(name);}catch{return {};}},rest=()=>page.waitForTimeout(300*PACE);
 const change=(id,text)=>page.evaluate(([id,text])=>{const S=STUDIO_DOC.S;DeskHost.page.s.edit('改一句',()=>{S.doc.talks[id]={...S.doc.talks[id],content:text};});},[id,text]),cut=async id=>{await page.evaluate(async id=>{await STUDIO_ENTER_EVENT(1001);await STUDIO_SHOW_STAGE();STUDIO_DOC.S.selected=id;STUDIO_DOC.render();},id);await rest();await page.evaluate(a=>{const b=document.createElement('button');b.dataset.action=a;document.querySelector('.workspace').append(b);b.click();b.remove();},'delete-talk');await page.waitForFunction(id=>!STUDIO_DOC.S.doc.talks[id],id);};
 for(const [what,work]of [['unchanged',async()=>{}],['one line changed',()=>change(1001001,'改过')],['one line deleted',()=>cut(1001002)]]){
  await take();await rest();await work();await rest();assert.equal(await save(),true,what);await rest();if(what==='one line deleted')assert.equal(read('TalkCfg')['1001002'].content,'');
  await give();await rest();assert.equal(await save(),true,what);await rest();
  assert.deepEqual([read('TalkCfg'),read('EvtCfg')],[{},{}],what);
 }
 assert.deepEqual(errors,[]);console.log('ok');
}finally{await browser?.close();await server?.stop?.();}})().catch(e=>{console.error(e);process.exit(1);});
