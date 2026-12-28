'use strict';
// Everything an author can read is Chinese. Every page with its tabs and a new entry of each kind, the settings, menus,
// windows, the stage, the guide and the window of the AI tools are opened one after another. Every text, placeholder,
// hint and value on the screen is read, and so are the names in the data files the pages are built from. A text may hold
// what is on the short list FINE. Whatever else has two Latin letters in a row is a word nobody translated, the name of
// a table or a field, “undefined” or the like, and is reported with the place it was seen at.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),{launch,entered}=require('./editor-server.cjs');const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const root=path.join(__dirname,'..'),PACE=process.env.CI?3:1,FINE=new RegExp([
 'https?://\\S+|[\\w.-]+@[\\w.-]+','(?<!\\w)(?:~|[A-Z]:|Mods)?[/\\\\][\\w.~/\\\\-]+','(?:[\\w.-]+[/\\\\])*[\\w-]+\\.(?:json|toml|txt|png|exe|dll)','\\bStudentAge_Data\\b','#[0-9a-f]{6}', // addresses, folders and names of files
 '\\b(?:Codex|Claude(?: Code)?|Antigravity|Gemini(?: CLI)?|Kimi(?: CLI)?|Cursor|DeepSeek(?: Harness)?|OpenAI|ElevenLabs|ComfyUI|Steam|Windows|macOS|QQ|GPT-[\\w.-]+)\\b', // products
 '\\b(?:King Gnu|Gymnopedie No|FFVII REMAKE|Test)\\b', // the music of the editor, and the made-up mod
 '\\b(?:MP3|MP4|WAV|OGG|FLAC|M4A|AAC|WebM|MOV|MKV|PNG|JPE?G|WebP|GIF|JSON|KB|MB|GB)\\b','\\b(?:Esc|Tab|Shift|Ctrl|Alt|Delete|Home|End|Page (?:Up|Down))\\b', // formats, units and keys
 '\\b(?:AI|CG|BGM|UP|ACP|[EI][NS][FT][PJ]|SSS?|I{2,3}|IV|DNA)\\b','“int”'].join('|'),'gi'),left=text=>String(text).replace(FINE,' '),foreign=text=>/[A-Za-z]{2}/.test(left(text)),HAN=/[\u3400-\u9fff]/;
const data=name=>JSON.parse(fs.readFileSync(path.join(root,name),'utf8')),schemas=data('catalog-schema.json').schemas,rows=(...list)=>Object.fromEntries(list.map(r=>[r.id,r])),line=(id,content,more={})=>({id,content,roleIds:[],nextTalk:[],option:[],...more});
// Entries without a name show what a page falls back to. A file that is not the author's own is called file_… here: it may be a note, never a name.
const tables={
 EvtCfg:rows({id:901001,title:'天台',type:1,talkId:[901001001],condition:[[2,0,5]],effect:[[1,0,3]]},{id:901002,title:'',type:4,talkId:[901002001],condition:[]},{id:901003,title:'傍晚',type:0,npc:0,talkId:[],condition:[[3,1,901001]]},{id:901004,title:'远处',type:777,talkId:[],condition:[[987,1,2]],effect:[[987,1,2]]}),
 TalkCfg:rows(line(901001001,'第一句。',{roleIds:[9001],nextTalk:[901001002],effect:[[1,0,3]]}),line(901001002,'选哪个。',{option:[9010001,9010002]}),line(901001003,''),line(901002001,'')),OptionCfg:rows({id:9010001,content:'留下',nextTalk:901001003},{id:9010002,content:'',nextTalk:0}),
 PersonCfg:rows({id:9001,name:'新同学',gender:2}),ItemCfg:rows({id:1200001,name:'风铃',type:1},{id:1200002,name:'',type:2,effect:[[1,0,3]]}),PhoneMsgCfg:rows({id:1200101,npc:9001,content:'在吗。',next:[]}),
 BgCfg:rows({id:9100001,url:['bg/file_room']},{id:9100002,url:['Mods/Test/教室']}),CGCfg:rows({id:9200001,urls:['cg/file_rain']}),KZoneAvatarCfg:rows({id:9300001,icon:'kzone_head/file_cat'}),AudioCfg:rows({id:9400001,type:1,url:'bgm/file_song'},{id:9400002,type:2,url:'sound/file_door'},{id:9400003,type:3,url:'ambient/file_wind'}),
 OwnThingCfg:rows({id:1,power:3,words:['甲']}), // a table and fields only this mod has
};
for(const [t,s]of Object.entries(schemas)){tables[t]??={};tables[t][8880001]={id:8880001};tables[t][8880002]={...Object.fromEntries(s.fields.map(f=>[f.name,null])),id:8880002};} // and of every kind one in which nothing is written, and one in which nothing is filled in
// In the page: every text on the screen with the place it stands at. Commands, code and the contents of files are not the editor's words.
const READ=()=>{
 window.__read=()=>{const out=[],put=(text,n)=>{text=String(text).replace(/\s+/g,' ').trim();if(/[A-Za-z]{2}/.test(text))out.push([text,(function up(x,k){return !x||x===document.body||!k?'':up(x.parentElement,k-1)+'>'+x.localName+(x.id?'#'+x.id:x.classList.length?'.'+x.classList[0]:'');})(n,4).slice(1),n.localName==='strong']);};
  const w=document.createTreeWalker(document.body,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT);for(let n=w.currentNode;n;n=w.nextNode()){const e=n.nodeType===3?n.parentElement:n;if(!e||/^(SCRIPT|STYLE|TEMPLATE)$/.test(e.nodeName)||e.closest('pre,code,.code,.je-body,.page.going')||!(e.nodeName==='OPTION'?e.closest('select')||e:e).getClientRects().length)continue;
   if(n.nodeType===3){put(n.data,e);continue;}for(const a of['placeholder','aria-label','aria-valuetext','data-tip','title','alt','label'])if(n.hasAttribute(a))put(n.getAttribute(a),n);if(/^(INPUT|TEXTAREA)$/.test(n.nodeName)&&!/^(checkbox|radio|color|range|hidden|file)$/.test(n.type))put(n.value,n);}
  put(document.title,document.body);return out;};
};
// An AI tool that has done a bit of everything. The test answers for the service, so no real tool is started and nothing leaves the computer.
const now=Math.floor(Date.now()/1000),tool=(id,name,more={})=>({k:'tool',id,name,ours:false,title:'',status:'ok',input:{},result:'',...more}),own=(id,name,input={},more={})=>tool(id,name,{ours:true,input,...more}),SAID='使用工具 Update topic to: Planning';
const ITEMS=[{k:'user',text:'补一段雨戏'},{k:'think',id:'h',text:'先看看事件。'},own('a1','read_guide',{topic:'分支'}),own('a2','list_mods'),own('a3','get_event',{event:901001}),own('a4','read_table',{name:'EvtTypeCfg'}),own('a5','describe_table',{name:'OwnThingCfg'}),own('a6','not_in_the_list',{a:1}),own('a7','check_mod',{},{status:'bad',result:'{"error": "x is not defined"}'}),own('a8','create_event',{},{status:'bad',result:'{"error": "事件没有写明 when。TalkCfg #12 已不存在。"}'}),
 own('a9','save_records',{set:{KZoneFontCfg:{},ItemCfg:{}}},{work:[{table:'KZoneFontCfg',id:3,verb:'add',row:{id:3},fields:[],labels:{},name:''},{table:'ItemCfg',id:1200001,verb:'edit',row:{id:1200001,name:'风铃'},was:{name:''},fields:['name'],labels:{name:'名称'},name:'风铃'}]}),{k:'text',id:'t1',text:'已查看。'},
 tool('b1','command',{input:{command:'列出文件',description:'List all files'}}),tool('b2','read',{input:{file_path:'/x/a.txt',offset:1,limit:20}}),tool('b3','search',{input:{pattern:'雨',path:'.'}}),tool('b4','read_page',{input:{url:'https://example.com'}}),tool('b5','image',{input:{prompt:'雨'},status:'run'}),tool('b6','Update topic to: Planning',{title:SAID}),tool('b7','command',{status:'bad',input:{command:'运行'},result:'command not found'}),
 {k:'changes',turn:1,counts:{SeasonTypeCfg:{cut:1},KZoneFontCfg:{add:1},OwnThingCfg:{edit:1},'editor-state':{edit:1},manifest:{edit:1}},rows:[{table:'KZoneFontCfg',id:3,verb:'add',name:''}],also:[]},{k:'error',text:'stream disconnected before completion'},{k:'ask',id:'q1',title:SAID,detail:'',options:[{id:'allow',label:'允许'},{id:'deny',label:'拒绝'}]}];
const LINKS=[{id:'codex',name:'Codex',kind:'codex',status:'ready',version:'0.79.0',models:[{id:'gpt',name:'GPT-6.3',default:true,efforts:['low','medium','adaptive','unheard-of'],effort:'unheard-of'}],auto:true,where:''},{id:'own',name:'本机接口',kind:'api',url:'http://127.0.0.1:1/v1',status:'failed',message:'connect ECONNREFUSED 127.0.0.1:1',models:[],auto:false,where:''}];
const AI={quota:{rows:[{name:'5 小时',left:12,resets:now+5000}]},'voice-state':{local:'download',size:1.6e8,settings:{source:'auto',send:true}},media:{now:{image:null,audio:null},image:[{id:'custom',name:'其他接口',models:[],refs:true}],audio:[],keys:[],comfyui:null},memory:{on:true,rows:[],over:[]},session:{running:false,items:ITEMS},polish:{running:false,items:[]}},STATE={links:LINKS,sessions:[{id:'s1',title:'补一段雨戏',project:'local:Test',link:'codex',updated:now}],settings:{mode:'ask',work:'story',last:{link:'codex'},voice:{send:true}},keys:[],seq:1};

(async()=>{let server,browser;const bad=new Map(),errors=[],named=(where,text,at)=>{const k=text.slice(0,120);if(!bad.has(k))bad.set(k,where+' — '+at);};try{
 // The names in the data files. A label that is nothing but the name of its field is a Latin word as well.
 const usages=data('external-usage-schema.json');for(const [t,s]of[...Object.entries(schemas),...Object.entries(usages.tables||usages)])for(const x of[s,...(s?.fields||[])])for(const k of['label','description','category'])if(typeof x?.[k]==='string'&&(foreign(x[k])||k==='label'&&!HAN.test(x[k])&&left(x[k]).trim()))named(t+'.'+(x===s?'':x.name),x[k],k);
 for(const f of['condition-templates.json','effect-templates.json'])for(const t of data(f))for(const x of[t,...(t.parameters||[])])for(const [k,v]of[...['label','short','say','group'].map(k=>[k,x[k]]),...(x.options||[]).map(o=>['options',o[1]])])if(foreign(v||''))named(f,String(v),k);
 (function walk(v){if(typeof v==='string'){if(foreign(v))named('desk-guide-text.json',v,'');}else if(v&&typeof v==='object')Object.values(v).forEach(walk);})(data('desk-guide-text.json'));

 server=await launch(tables);browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
 // A window of the editor of its own: several are read at the same time.
 const reader=async()=>{const page=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'});page.on('pageerror',e=>errors.push(e.stack||e.message));page.setDefaultTimeout(PACE*15000);await page.addInitScript(READ);
  await page.route('**/api/assistant**',r=>{const p=new URL(r.request().url()).pathname.replace(/^\/api\/assistant\/?/,'');return p==='stream'?new Promise(()=>{}):r.fulfill({json:AI[p]||STATE});});await page.goto(server.url);await entered(page);await page.evaluate(()=>Desk.state.set('guide',{welcome:1,off:true}));
  const rest=ms=>page.waitForTimeout(ms*PACE),read=async where=>{for(const [text,at,name]of await page.evaluate(()=>window.__read()))if(foreign(name?text:text.replace(/file_\w+/g,'')))named(where,text,at);};
  const shut=()=>page.evaluate(()=>{Desk.closePop?.();for(const d of[...document.querySelectorAll('dialog[open]')].reverse()){if(d.id==='asset-picker')STUDIO_ASSET_PICKER.close();else{d.close();if(!d.id)d.remove();}}document.querySelector('#toast-region')?.replaceChildren();});await shut();
  return {page,rest,read,shut,run:async(where,fn,arg,ms=160)=>{await page.evaluate(fn,arg);await rest(ms);await read(where);}};};

 // The pages: each tab as it is, its first entries, and a new entry.
 const pages=async(k,n)=>{const {page,rest,read,shut,run}=await reader(),all=await page.evaluate(()=>DeskMap.sections.flatMap(s=>s.pages));assert(all.length>35);
  for(const id of all.filter((_,i)=>i%n===k)){await page.evaluate(id=>STUDIO_NAV.openPage(id),id);await page.waitForFunction(id=>DeskHost.feature===id&&(!DeskHost.page?.def0||!!DeskHost.page.s),id,{polling:30}).catch(()=>{});await rest(110);await read(id);
   const tabs=await page.evaluate(()=>[...document.querySelectorAll('#workshop .page:not(.going) [data-tab]')].filter(n=>n.offsetParent).map(n=>n.dataset.tab));
   for(const tab of tabs.length?tabs:['']){const at=id+(tab?' '+tab:'');if(tab)await run(at,tab=>DeskHost.page?.showTab?.(tab),tab,60);
    for(const row of await page.evaluate(()=>[...document.querySelectorAll('#workshop .page:not(.going) .li[data-row]')].map(n=>n.dataset.row).sort((a,b)=>/^888/.test(b)-/^888/.test(a)).slice(0,4)))await run(at+' '+row,row=>{DeskHost.page.select?.(row);document.querySelectorAll('#workshop details').forEach(d=>{d.open=true;});},row,45);
    await run(at+' 新建',()=>{const P=DeskHost.page;if(P?.def?.list?.add&&P.add)void Promise.resolve(P.add()).catch(e=>Desk.fail(e));},null,130);await shut();await page.evaluate(()=>{const P=DeskHost.page;for(let i=0;i<4&&P?.s?.past?.length;i++)P.undo();});}}
  await page.close();};

 // The stage, the settings, menus, windows and the AI tools.
 const others=async()=>{const {page,rest,read,shut,run}=await reader();
  // A message of the browser never reaches the author as it is.
  assert(HAN.test(await page.evaluate(()=>{STUDIO_REPORT_ERROR(new TypeError('enter is not a function'));return document.querySelector('#toast-region').textContent;})));await rest(160);await read('消息');await shut();
  assert.deepEqual(await page.evaluate(list=>list.filter(t=>!Desk.tableLabel(t,'')),Object.keys(schemas)),[],'tables without a name on the pages');
  // The events in each order they can be listed in, then the stage with every panel: on a line with a speaker, one with options and an empty one.
  await page.evaluate(()=>STUDIO_NAV.openPage('story'));await rest(250);for(const by of['who','time','when','place','state','folder'])await run('story 按 '+by,by=>{const P=DeskHost.page;P.ui.by=by;P.draw();},by,60);
  await run('剧本',()=>STUDIO_NAV.openStory(async()=>{await STUDIO_ENTER_EVENT(901001);await STUDIO_SHOW_STAGE();}),null,400);
  for(const talk of await page.evaluate(()=>STUDIO_DOC.visibleIds().slice(0,3)))for(const side of await page.evaluate(id=>{STUDIO_DOC.selectTalk(id);return [...document.querySelectorAll('#story-side-tabs [data-side]')].map(b=>b.dataset.side);},talk))await run('剧本 '+side,side=>{const b=document.querySelector(`#story-side-tabs [data-side="${side}"]`);if(b?.getAttribute('aria-pressed')!=='true')b?.click();document.querySelectorAll('#editor-content details').forEach(d=>{d.open=true;});},side,60);
  await run('剧本 更多',()=>document.querySelector('#event-more').click());await shut();
  for(const g of['look','edit','game','assets','store','ai','memory','mcp','about']){await run('设置 '+g,g=>STUDIO_OPEN_SETTINGS(g),g);await run('设置 '+g,()=>document.querySelectorAll('dialog[open] details').forEach(d=>{d.open=true;}),null,20);}await shut();
  for(const s of['mods','tools','guide']){await run('菜单 '+s,s=>document.querySelector(`[data-do=${s}]`).click(),s);await shut();}
  for(const q of['','事件','天台']){await page.evaluate(()=>DeskShell.find());await page.fill('#desk-q',q);await rest(110);await read('搜索 '+q);await page.keyboard.press('Escape');}
  const windows={'配置检查':()=>{void STUDIO_CONFIG_DOCTOR.open();},'配置文件':()=>{void STUDIO_JSON_EDITOR.open().catch(Desk.fail);},'发布':()=>{void STUDIO_PUBLISH.open({project:STUDIO_PROJECTS()[0]});},'合并':()=>{void STUDIO_MERGE_MODS().catch(Desk.fail);},'新建模组':()=>{void STUDIO_NEW_PROJECT(false);},'创建副本':()=>{void STUDIO_NEW_PROJECT(true);},'插件':()=>{void STUDIO_NAV.togglePlugins();},
   '音乐':()=>{STUDIO_MUSIC_TOGGLE();document.querySelector('[data-music=playlist]')?.click();},'操作说明':()=>{void Desk.need('guide').then(()=>DeskGuide.index());}};
  for(const [name,open]of Object.entries(windows)){await run(name,open,null,330);await shut();}
  for(const kind of['background','cg','audio','avatar']){await run('素材库 '+kind,kind=>{void STUDIO_ASSET_PICKER.open(kind,{warehouse:true,getContext:()=>({project:STUDIO_PROJECTS()[0],revision:'x',doc:{},localIds:{}})}).catch(Desk.fail);},kind,300);await shut();}
  // A conversation with every step opened, the model menu, and the window as a page with its pictures.
  await page.evaluate(async()=>{sessionStorage['studio-ai-talk']=JSON.stringify({[STUDIO_CURRENT_PROJECT()]:'s1'});await Desk.need('ai');await DeskAI.show(true);});await page.waitForFunction(()=>DeskAI.state.items.length);await rest(150);await read('助手');
  await run('助手 步骤',()=>{for(const n of document.querySelectorAll('.ai-more'))n.click();for(const n of document.querySelectorAll('.ai-op>button:first-child'))n.click();});
  const steps=await page.evaluate(()=>[...document.querySelectorAll('.ai-op')].map(n=>[n.querySelector('button>span')?.textContent,n.querySelector('pre')?.textContent||'']));assert(steps.length>12,'the steps are open: '+steps.length);for(const [step,text]of steps)if(foreign(text))named('助手 步骤“'+step+'”',text,'pre');
  await run('助手 模型',()=>document.querySelector('.ai-pick').click(),null,250);await shut();await run('助手 整页',()=>document.querySelector('#desk-ai [data-a=page]').click(),null,500);await page.close();};

 await Promise.all([pages(0,2),pages(1,2),others()]);
 assert.deepEqual([...bad].map(([text,at])=>`${text}  （${at}）`),[],'English on the screen');assert.deepEqual([...new Set(errors)],[]);console.log('ONLY_CHINESE_OK');
}finally{await browser?.close();await server?.stop();}})().catch(e=>{console.error(e);process.exitCode=1;});
