'use strict';
/* 当前模组的 JSON 原文，停靠在右侧，与页面双向同步。语法错误标在原文里，缺少的逗号可以补上。
   没写完的文本随草稿保留，保存时只写入语法正确的部分。 */
(()=>{
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const injected=window.STUDIO_TOKEN,fragment=location.hash.slice(1);
const token=injected&&injected!=='__STUDIO_TOKEN__'?injected:(fragment.startsWith('token=')?fragment.slice(6):fragment);
async function api(path,body){const response=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Studio-Token':token},body:body?JSON.stringify(body):undefined});const data=await window.STUDIO_ANSWER(response);if(data.code==='save_warnings'&&window.STUDIO_SAVE_REVIEW)return STUDIO_SAVE_REVIEW.retry(data,path,body,api);if(!response.ok){const error=new Error(data.error||'请求失败');error.code=data.code;throw error;}return data;}
const LIVE_LIMIT=2*1024*1024;
let corner=null,bug=null,dialog=null,state=null,lastFile='',timer=null;
// Long lines always wrap visually; the text keeps its real line breaks.
const wrapLines=true;
const drafts=new Map();
/* 还没写入模组的文本：随草稿保留，⌘S 时把语法正确的一并写入。已经交给页面的内容归页面保存，loaded 随之更新，不再算在内：
   否则在页面上撤销或继续修改之后，保存时会被这里的旧文本盖掉。对话按段编辑，每段各留一份（segmentKey） */
function changedTexts(){const id=projectId(),out={},live=dialog&&state?.path?dialog.querySelector('textarea').value:null;if(live!==null)state.current=live;for(const s of new Set([...drafts.values(),...(state?.path?[state]:[])]))if(s.id===id&&s.current!==s.loaded)out[s.segmented?s.path+'|'+s.segmentKey:s.path]={text:s.current,loaded:s.loaded,bom:!!s.bom,virtual:!!s.virtual,...(s.segmented?{segment:s.segmentKey,visual:s.visual}:{})};return out;}
let held=false;
function holdTexts(){
 const desk=window.Desk?.save;if(held||!desk?.hold)return;held=true;
 desk.hold('json',{get(){const out=changedTexts();return Object.keys(out).length?out:null;},write:writeTexts,drop(){for(const [key,s]of drafts)if(s.id===projectId())drafts.delete(key);if(state)state.current=state.loaded;}});
}
async function writeTexts(){
 const id=projectId();if(readOnly())return;if(dialog&&state?.pending)await checkNow?.();
 for(const s of new Set([...drafts.values(),...(state?.path?[state]:[])])){
  if(s.id!==id||s.segmented||s.busy||s.current===s.loaded)continue;const a=await api('/api/json-analyze',{text:s.current,parse:true});if(!a.valid||!validRows(table(s.path),a.value))continue;
  let text=s.current,revision=s.revision;const disk=s.virtual?null:await api('/api/json-source',{projectId:id,path:s.path});
  if(disk){revision=disk.revision;if(disk.text!==s.loaded){const [was,now]=await Promise.all([s.loaded,disk.text].map(t=>api('/api/json-analyze',{text:t,parse:true})));if(!was.valid||!now.valid)continue;text=JSON.stringify(mergeDraft(was.value,a.value,now.value),null,2)+'\n';}}
  const r=await api('/api/json-save',{projectId:id,path:s.path,text,revision,bom:s.bom,force:false,create:!!s.virtual});s.loaded=s.current=text;s.revision=r.revision;s.virtual=false;if(s===state&&dialog&&dialog.querySelector('textarea').value!==text)dialog.querySelector('textarea').value=text;
 }
}
let checkNow=null,syncDrawer=null,closeDrawer=null,opening=false,locateInDrawer=null;
function layout(){const top=document.querySelector('#studio-toolbar')?.getBoundingClientRect().bottom||0;document.body.style.setProperty('--json-drawer-top',Math.max(0,top)+'px');}
function provider(name,disk){const wk=window.STUDIO_WORKSHOP_NAV;if(wk?.isOpen?.()&&wk.jsonRead?.(name,disk)!=null)return {read:()=>wk.jsonRead(name,disk),write:rows=>wk.jsonWrite(name,rows,disk),saved:(rows,rev)=>wk.jsonSaved(name,rows,rev)};const story=window.STUDIO_STORY_JSON;if(!wk?.isOpen?.()&&story?.read(name,disk)!=null)return {read:()=>story.read(name,disk),write:rows=>story.write(name,rows,disk),saved:(rows,rev)=>story.saved(name,rows,rev)};return null;}
const table=path=>path.split('/').pop().replace(/\.json$/i,'');
// Disk-backed story tables (large TalkCfg) are edited one segment at a time through the story draft.
function segmentFor(name){const wk=window.STUDIO_WORKSHOP_NAV;if(wk?.isOpen?.())return null;return window.STUDIO_STORY_JSON?.segment?.(name)||null;}
function mergeDraft(base,next,current){if(JSON.stringify(base)===JSON.stringify(next))return current;if(!base||!next||!current||[base,next,current].some(v=>typeof v!=='object'||Array.isArray(v)))return next;const out={...current};for(const key of new Set([...Object.keys(base),...Object.keys(next)])){if(!(key in next))delete out[key];else out[key]=mergeDraft(base[key],next[key],current[key]);}return out;}
const validRows=(name,rows)=>rows&&typeof rows==='object'&&!Array.isArray(rows)&&(name==='manifest'||Object.values(rows).every(row=>row&&typeof row==='object'&&!Array.isArray(row)));
function projectId(){return window.STUDIO_CURRENT_PROJECT?.()||null;}
function readOnly(){const id=projectId();return !!(window.STUDIO_PROJECTS?.()||[]).find(p=>String(p.id)===String(id))?.readOnly;}
function hint(){const c=window.STUDIO_WORKSHOP_NAV?.isOpen?.()?window.STUDIO_WORKSHOP_NAV.capture?.():null;return c?c.table?c.table+'.json':c.feature==='manifest'||c.feature==='home'?'manifest.json':lastFile||'EvtCfg.json':'TalkCfg.json';}
function ensureCorner(){
 if(corner)return corner;const make=(title,icon,run)=>{const b=document.createElement('button');b.type='button';b.title=title;b.dataset.icon=icon;b.hidden=true;b.onclick=run;window.STUDIO_CORNER_TOOLS?.add(b);return b;};
 corner=make('JSON 编码','code',()=>(dialog?closeDrawer():open()).catch(e=>window.STUDIO_NOTIFY?.(e,true)));bug=make('检查配置文件','tool',()=>window.STUDIO_CONFIG_DOCTOR.open());return corner;
}
function tick(){const button=ensureCorner();const show=!!projectId()&&!window.STUDIO_PREVIEW_ACTIVE?.()&&!document.querySelector('#studio-onboarding:not([hidden])');if(button.hidden===show)button.hidden=!show;if(bug)bug.hidden=!show;if(dialog){layout();syncDrawer?.().catch(e=>window.STUDIO_NOTIFY?.(e,true));}}
setInterval(tick,700);document.addEventListener('DOMContentLoaded',tick);

async function open(preferred){
 if(dialog||opening)return;opening=true;const id=projectId();if(!id)throw Error('请先打开模组。');
 let list;try{list=await api('/api/json-files?projectId='+encodeURIComponent(id));}finally{opening=false;}
 holdTexts();const parked=window.Desk?.save?.take?.('json');for(const [name,v]of Object.entries(parked||{}))if(!drafts.has(id+'|'+name))drafts.set(id+'|'+name,{id,path:v.segment?name.slice(0,-1-v.segment.length):name,...(v.segment?{segmented:true,segmentKey:v.segment,visual:v.visual}:{}),loaded:v.loaded,current:v.text,bom:v.bom,virtual:v.virtual,revision:null,history:[],future:[],lastPush:0,errors:[],valid:true,busy:false,analysis:0,disk:{}});
 dialog=document.createElement('dialog');dialog.className='json-editor-dialog';dialog.id='json-editor';
 const {ico}=window.Desk,tool=(attr,icon,tip,off='')=>`<button type="button" class="icon-button bare" ${attr} data-tip="${tip}" aria-label="${tip}" ${off}>${ico(icon)}</button>`;
 dialog.innerHTML=`<header class="w-hd"><h2>JSON 编码</h2><span class="sp"></span>${tool('data-json-undo','undo','撤销')}${tool('data-json-redo','redo','重做')}${tool('data-json-search','search','查找')}<button type="button" class="icon-button bare" data-x data-json-close aria-label="关闭">${ico('x')}</button></header><div class="je-file"><select data-json-file aria-label="JSON 文件" data-search="always">${list.files.map(f=>`<option value="${esc(f.path)}">${esc(f.name)}${f.config?'':' · 模组根目录'}</option>`).join('')}</select></div><div class="je-find" data-json-find hidden><input data-find-input type="search" placeholder="查找文本" aria-label="查找文本"><span class="num" data-find-count></span>${tool('data-find-prev','up','上一处')}${tool('data-find-next','down','下一处')}${tool('data-find-close','x','关闭查找')}</div><div class="je-part" data-json-segment hidden><span data-json-segment-label></span>${tool('data-json-segment-prev','left','上一段')}<span class="num" data-json-segment-page></span>${tool('data-json-segment-next','right','下一段')}</div><div class="je-bad" data-json-errors hidden></div><div class="je-body"><div class="json-editor-gutter" aria-hidden="true"></div><div class="json-editor-code"><div class="json-editor-mirror" aria-hidden="true"></div><textarea class="json-editor-text" spellcheck="false" autocomplete="off" autocapitalize="off" wrap="off" aria-label="JSON 文本"></textarea></div></div><footer class="w-ft"><span class="note" data-json-status role="status" aria-live="polite"></span><span class="sp"></span><button type="button" data-json-check>检查语法</button><button type="button" class="primary" data-json-fix>补全缺少的逗号</button></footer>`;
 document.body.append(dialog);
 const q=s=>dialog.querySelector(s),select=q('[data-json-file]'),text=q('textarea'),mirror=q('.json-editor-mirror'),gutter=q('.json-editor-gutter'),errorsBox=q('[data-json-errors]'),status=q('[data-json-status]');
 dialog.classList.toggle('json-wrap',wrapLines);text.wrap=wrapLines?'soft':'off';
 state={id,path:'',loaded:'',current:'',bom:false,revision:null,history:[],future:[],lastPush:0,errors:[],valid:true,busy:false,analysis:0};
 let context=id+'|'+hint()+'|'+(window.STUDIO_WORKSHOP_NAV?.isOpen?.()?'':window.STUDIO_STORY_JSON?.segmentKey?.()||''),loadSequence=0;
 const wanted=preferred||hint();ensureFile(wanted);const match=list.files.find(f=>f.name===wanted||f.path===wanted||f.path==='Cfgs/zh-cn/'+wanted)||list.files.find(f=>f.path===lastFile)||list.files[0];
 const setStatus=(message,error=false)=>{status.textContent=message;status.classList.toggle('error',!!error);};
 const lineCount=()=>text.value.length?text.value.split('\n').length:1;
 const dirty=()=>text.value!==state.loaded;
 // The mirror repeats the text with the textarea's exact metrics (invisible glyphs),
 // so each logical line's on-screen top/height is measured by the browser even when
 // a long line wraps visually. Gutter numbers and error bands follow the mirror.
 let mirrorText=null,mirrorWidth=0,mirrorFrame=null;
 // Search term (marks every match) and the lines of the record/field the visual editor is focused on.
 const find={term:'',matches:[],index:-1,focusLines:new Set()};
 function markLine(line){if(!find.term)return esc(line);const lower=line.toLowerCase(),term=find.term.toLowerCase();let out='',from=0,at;while((at=lower.indexOf(term,from))>=0){out+=esc(line.slice(from,at))+'<span class="json-mark">'+esc(line.slice(at,at+term.length))+'</span>';from=at+term.length;}return out+esc(line.slice(from));}
 function syncMirrorGeometry(){const width=text.clientWidth;if(width!==mirrorWidth){mirrorWidth=width;mirror.style.width=width+'px';}}
 function buildMirror(){mirrorFrame=null;if(!state||!dialog)return;const value=text.value;syncMirrorGeometry();const cacheKey=value+'\u0000'+find.term;if(cacheKey!==mirrorText){mirrorText=cacheKey;const lines=value.split('\n');let html='';for(const line of lines)html+='<div class="json-line">'+(line?markLine(line):'\u200b')+'</div>';mirror.innerHTML=html;}
  const bad=new Map();for(const e of state.errors){bad.set(e.line,'json-line-error');if(e.fixLine!==e.line&&!bad.has(e.fixLine))bad.set(e.fixLine,'json-line-fix');}
  const children=mirror.children;for(let i=0;i<children.length;i++){const cls='json-line'+(bad.has(i+1)?' '+bad.get(i+1):'')+(find.focusLines.has(i+1)?' json-line-focus':'');if(children[i].className!==cls)children[i].className=cls;}
  mirror.style.transform=`translate(${-text.scrollLeft}px,${-text.scrollTop}px)`;paintGutter();}
 function scheduleMirror(){if(mirrorFrame)return;mirrorFrame=requestAnimationFrame(buildMirror);}
 function lineTop(n){const node=mirror.children[n-1];return node?node.offsetTop:0;}
 function paintGutter(){const children=mirror.children,total=children.length;if(!total){gutter.innerHTML='';return;}const top=text.scrollTop,bottom=top+text.clientHeight;
  // Binary search the first line whose bottom edge is inside the viewport.
  let lo=0,hi=total-1;while(lo<hi){const mid=(lo+hi)>>1;if(children[mid].offsetTop+children[mid].offsetHeight<top)lo=mid+1;else hi=mid;}
  const bad=new Set(state.errors.map(e=>e.line));let html='';for(let i=Math.max(0,lo-1);i<total;i++){const node=children[i];if(node.offsetTop>bottom+40)break;html+=`<span class="${bad.has(i+1)?'json-line-error':''}" style="top:${node.offsetTop-top}px">${i+1}</span>`;}
  // Spans are offset by the scroll position; the gutter box itself stays inside the body and clips.
  gutter.innerHTML=html;gutter.style.height='';gutter.style.transform='';}
 function paintErrors(){scheduleMirror();
  errorsBox.hidden=!state.errors.length;errorsBox.innerHTML=state.errors.map((e,i)=>`<button data-json-goto="${i}"><strong>第 ${e.line} 行第 ${e.col} 列</strong>${esc(window.STUDIO_WORDS(e.message,'写法不正确'))}${e.fixLine!==e.line||e.fixCol!==e.col?`<em>应在第 ${e.fixLine} 行第 ${e.fixCol} 列补全</em>`:''}</button>`).join('');
  q('[data-json-fix]').hidden=readOnly()||!state.errors.some(e=>e.fixable);paintGutter();}
 function applyAnalysis(a){state.errors=a.errors||[];state.valid=!!a.valid;paintErrors();}
 // Undo history keeps the text before each burst of typing; quick successive keystrokes merge into one step.
 function push(){const now=Date.now();if(text.value===state.current)return;if(now-state.lastPush<700&&state.history.length){state.current=text.value;state.lastPush=now;return;}state.history.push(state.current);if(state.history.length>200)state.history.shift();state.current=text.value;state.future=[];state.lastPush=now;refreshButtons();}
 function refreshButtons(){q('[data-json-undo]').disabled=!state.history.length;q('[data-json-redo]').disabled=!state.future.length;q('[data-json-check]').hidden=text.value.length<=LIVE_LIMIT;q('[data-json-fix]').hidden=readOnly()||!state.errors.some(e=>e.fixable);q('[data-json-fix]').disabled=state.busy;text.readOnly=readOnly();}
 function setValue(value){state.history.push(state.current);state.future=[];text.value=value;state.current=value;state.lastPush=0;refreshButtons();scheduleMirror();scheduleCheck(0);}
 function scheduleCheck(delay=600){clearTimeout(timer);if(text.value.length>LIVE_LIMIT){setStatus('文件较大，修改后需手动检查语法。');return;}timer=setTimeout(check,delay);}
 function stash(){if(!state?.path)return;const key=state.id+'|'+state.path+(state.segmented?'|'+state.segmentKey:'');state.current=text.value;state.scrollTop=text.scrollTop;state.scrollLeft=text.scrollLeft;if(state.segmented&&state.current===state.loaded)drafts.delete(key);else drafts.set(key,state);}
 function ensureFile(name){if(!list.files.some(f=>f.path===name||f.path==='Cfgs/zh-cn/'+name)){const path=name==='manifest.json'?name:'Cfgs/zh-cn/'+name;list.files.push({path,name,virtual:true});select.add(new Option(name,path));}}
 function bridge(){return provider(table(state.path),state.disk||{});}
 function syncVisual(){if(!state.path||state.busy||state.pending)return;const source=bridge(),rows=source?.read();if(rows==null)return;const signature=JSON.stringify(rows);if(signature===state.visual)return;
  if(!state.valid){if(state.visual===undefined)state.visual=signature;setStatus('存在语法错误，暂停与页面同步',true);return;}
  state.visual=signature;let parsed;try{parsed=JSON.parse(text.value);}catch{}if(JSON.stringify(parsed)!==signature){const start=text.selectionStart,end=text.selectionEnd,scroll=text.scrollTop;setValue(JSON.stringify(rows,null,2)+'\n');text.setSelectionRange(Math.min(start,text.value.length),Math.min(end,text.value.length));text.scrollTop=scroll;}refreshButtons();
 }
 async function check(){const current=state,seq=++current.analysis,value=text.value;current.pending=true;try{const a=await api('/api/json-analyze',{text:value,parse:true});if(current!==state||seq!==state.analysis||!dialog||text.value!==value)return;applyAnalysis(a);
  if(a.valid&&validRows(table(state.path),a.value)&&!readOnly()){const source=bridge();if(source){const signature=JSON.stringify(source.read());if(state.visual!==undefined&&signature!==state.visual){a.value=mergeDraft(JSON.parse(state.visual),a.value,source.read());text.value=state.current=JSON.stringify(a.value,null,2)+'\n';}const submittedText=text.value;if(JSON.stringify(a.value)!==JSON.stringify(source.read()))await source.write(a.value);if(current!==state||seq!==state.analysis||!dialog||text.value!==submittedText)return;const canonical=source.read();state.visual=JSON.stringify(canonical);if(JSON.stringify(a.value)!==state.visual){a.value=canonical;setValue(JSON.stringify(canonical,null,2)+'\n');}state.loaded=state.current=text.value;}state.parsed=a.value;}
  state.pending=false;setStatus(a.valid?`语法正确 · ${lineCount()} 行`:`${a.errors.length} 处语法错误，文本已保留在草稿中`,!a.valid);
 }catch(e){if(current===state&&seq===state.analysis){state.pending=false;setStatus(window.STUDIO_TELL(e),true);}}}
 function paintSegment(segment){const bar=q('[data-json-segment]');bar.hidden=!segment;if(!segment)return;q('[data-json-segment-label]').textContent=`${segment.label}，共 ${segment.total} 条`;q('[data-json-segment-page]').textContent=(segment.page+1)+' / '+segment.pages;q('[data-json-segment-prev]').disabled=segment.page<=0||state.busy;q('[data-json-segment-next]').disabled=segment.page>=segment.pages-1||state.busy;}
 async function loadSegment(path,newId,seq){const name=table(path),story=window.STUDIO_STORY_JSON;await story.prepare(name);if(!dialog||seq!==loadSequence)return;const segment=segmentFor(name),rows=story.read(name,{});if(!segment||rows==null)throw Error('对话正文尚未读取，请稍后重试。');const value=JSON.stringify(rows,null,2)+'\n';Object.assign(state,{path,loaded:value,current:value,bom:false,revision:null,segmented:true,segmentKey:segment.key,disk:{}});state.visual=JSON.stringify(rows);const kept=drafts.get(newId+'|'+path+'|'+segment.key);if(kept&&kept.current!==kept.loaded)Object.assign(state,{current:kept.current,visual:kept.visual||state.visual,history:kept.history,future:kept.future});drafts.delete(newId+'|'+path+'|'+segment.key);text.value=state.current;applyAnalysis({valid:true,errors:[]});paintSegment(segment);}
 async function load(path,newId=projectId()){stash();clearTimeout(timer);const seq=++loadSequence;state={id:newId,path:'',loaded:'',current:'',bom:false,revision:null,history:[],future:[],lastPush:0,errors:[],valid:true,busy:true,analysis:0};text.value='';refreshButtons();setStatus('正在读取…');paintSegment(null);try{const saved=drafts.get(newId+'|'+path);if(segmentFor(table(path))){await loadSegment(path,newId,seq);if(!dialog||seq!==loadSequence)return;}else if(saved&&saved.current!==saved.loaded){state=saved;state.busy=false;state.pending=false;text.value=state.current;}else{const file=list.files.find(f=>f.path===path);const data=file?.virtual?{text:'{}',revision:list.revision,analysis:{valid:true,errors:[]}}:await api('/api/json-source',{projectId:newId,path});if(!dialog||seq!==loadSequence)return;Object.assign(state,{path,loaded:data.text,current:data.text,bom:data.bom,revision:data.revision,virtual:!!file?.virtual});text.value=data.text;if(saved?.current===data.text)Object.assign(state,{history:saved.history,future:saved.future,scrollTop:saved.scrollTop,scrollLeft:saved.scrollLeft});applyAnalysis(data.analysis);const parsed=await api('/api/json-analyze',{text:data.text,parse:true});if(!dialog||seq!==loadSequence)return;state.disk=parsed.valid?parsed.value:{};}
  select.value=path;lastFile=path;state.busy=false;text.scrollTop=state.scrollTop||0;text.scrollLeft=state.scrollLeft||0;paintErrors();syncVisual();scheduleCheck(0);
 }catch(e){setStatus(window.STUDIO_TELL(e),true);}finally{if(seq===loadSequence){state.busy=false;refreshButtons();}}}
 syncDrawer=async()=>{if(state.busy)return;const current=projectId()+'|'+hint()+'|'+(window.STUDIO_WORKSHOP_NAV?.isOpen?.()?'':window.STUDIO_STORY_JSON?.segmentKey?.()||'');if(context!==current){context=current;const newId=projectId();if(!newId)return;if(newId!==state.id){list=await api('/api/json-files?projectId='+encodeURIComponent(newId));select.innerHTML=list.files.map(f=>`<option value="${esc(f.path)}">${esc(f.name)}</option>`).join('');}ensureFile(hint());await load(list.files.find(f=>f.path===hint()||f.path==='Cfgs/zh-cn/'+hint()).path,newId);}else syncVisual();};
 async function fix(){if(state.busy)return;state.busy=true;refreshButtons();setStatus('正在修复…');try{const a=await api('/api/json-analyze',{text:text.value,repair:true});if(!dialog)return;if(a.fixes?.length){setValue(a.text);applyAnalysis(a);state.keepStatus=true;setStatus(a.valid?`已补全 ${a.fixes.length} 处逗号，语法正确`:`已补全 ${a.fixes.length} 处逗号，另有 ${a.errors.length} 处需手动修改`,!a.valid);}else{applyAnalysis(a);setStatus(a.valid?'语法正确':'其余错误需手动修改',!a.valid);}}catch(e){setStatus(window.STUDIO_TELL(e),true);}finally{state.busy=false;refreshButtons();}}
 async function save(){if(state.busy||readOnly())return;await check();if(!dialog)return;const bad=!state.valid;await window.STUDIO_NAV.saveAll();if(!dialog)return;refreshButtons();setStatus(bad?'其他修改已保存。本文件存在语法错误，暂未写入模组。':'已保存。',bad);}
 // --- Find (Ctrl/Cmd+F while the drawer has focus) ---
 const findBar=q('[data-json-find]'),findInput=q('[data-find-input]'),findCount=q('[data-find-count]');
 const lineOf=pos=>{let n=1;for(let i=0;i<pos;i++)if(text.value.charCodeAt(i)===10)n++;return n;};
 function revealLine(line){buildMirror();text.scrollTop=Math.max(0,lineTop(line)-text.clientHeight/3);}
 function runFind(direction=0,fromCaret=false){const term=findInput.value;find.term=term;find.matches=[];if(term){const hay=text.value.toLowerCase(),needle=term.toLowerCase();let at=-1;while((at=hay.indexOf(needle,at+1))>=0){find.matches.push(at);if(find.matches.length>5000)break;}}
  const total=find.matches.length;if(!total){find.index=-1;findCount.textContent=term?'无结果':'';mirrorText=null;buildMirror();return;}
  if(fromCaret||find.index<0){const caret=text.selectionStart||0;find.index=Math.max(0,find.matches.findIndex(m=>m>=caret));if(find.index<0)find.index=0;}
  else find.index=(find.index+direction+total)%total;
  const start=find.matches[find.index];findCount.textContent=(find.index+1)+' / '+total;mirrorText=null;text.setSelectionRange(start,start+term.length);revealLine(lineOf(start));}
 function openFind(){findBar.hidden=false;const selected=text.value.slice(text.selectionStart,text.selectionEnd);if(selected&&!selected.includes('\n')&&selected.length<200)findInput.value=selected;findInput.focus();findInput.select();if(findInput.value)runFind(0,true);}
 function closeFind(){findBar.hidden=true;find.term='';find.matches=[];find.index=-1;findCount.textContent='';mirrorText=null;buildMirror();text.focus();}
 findInput.addEventListener('input',()=>{find.index=-1;runFind(0,true);});
 findInput.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();runFind(e.shiftKey?-1:1);}else if(e.key==='Escape'){e.preventDefault();closeFind();}});
 q('[data-find-next]').onclick=()=>runFind(1);q('[data-find-prev]').onclick=()=>runFind(-1);q('[data-find-close]').onclick=closeFind;
 // --- Locate: scroll to the record/field the visual editor is working on ---
 function findPath(src,path){let i=0;const n=src.length,ws=()=>{while(i<n&&' \t\r\n'.includes(src[i]))i++;};
  const readString=()=>{const s=i;i++;while(i<n){const c=src[i];if(c==='\\')i+=2;else if(c==='"'){i++;break;}else i++;}try{return JSON.parse(src.slice(s,i));}catch{return src.slice(s+1,i-1);}};
  const skipValue=()=>{ws();const c=src[i];if(c==='"')readString();else if(c==='{'||c==='['){let depth=0;do{const d=src[i];if(d==='"')readString();else{if(d==='{'||d==='[')depth++;else if(d==='}'||d===']')depth--;i++;}}while(i<n&&depth>0);}else{while(i<n&&!',}]'.includes(src[i])&&!' \t\r\n'.includes(src[i]))i++;}};
  function descend(level,keyStart){ws();if(level>=path.length){const start=i;skipValue();return {keyStart,start,end:i};}
   const c=src[i];if(c==='{'){i++;for(;;){ws();if(src[i]==='}'||i>=n)return null;if(src[i]!=='"')return null;const ks=i,key=readString();ws();if(src[i]!==':')return null;i++;if(key===String(path[level]))return descend(level+1,ks);skipValue();ws();if(src[i]===',')i++;}}
   if(c==='['){i++;const want=Number(path[level]);if(!Number.isInteger(want))return null;for(let index=0;;index++){ws();if(src[i]===']'||i>=n)return null;if(index===want)return descend(level+1,i);skipValue();ws();if(src[i]===',')i++;}}
   return null;}
  try{return descend(0,0);}catch{return null;}}
 function highlight(span){find.focusLines.clear();if(span){const first=lineOf(span.keyStart??span.start),last=lineOf(span.end);for(let l=first;l<=Math.min(last,first+400);l++)find.focusLines.add(l);buildMirror();revealLine(first);}else buildMirror();}
 async function locate(target){if(!target||!dialog||state.busy)return false;const wanted=target.file;const file=list.files.find(f=>f.name===wanted||f.path===wanted||f.path==='Cfgs/zh-cn/'+wanted);if(!file)return false;
  if(file.path!==state.path){await check();await load(file.path);if(!dialog||state.path!==file.path)return false;}
  const span=findPath(text.value,target.path||[]);highlight(span);return !!span;}
 locateInDrawer=locate;
 function goto(index){const e=state.errors[index];if(!e)return;const lines=text.value.split('\n');let pos=0;for(let n=1;n<e.fixLine&&n<=lines.length;n++)pos+=lines[n-1].length+1;pos+=Math.max(0,e.fixCol-1);text.focus();text.setSelectionRange(pos,pos);buildMirror();text.scrollTop=Math.max(0,lineTop(e.fixLine)-text.clientHeight/2);paintErrors();}
 function undo(){if(!state.history.length)return;state.future.push(state.current);state.current=text.value=state.history.pop();state.lastPush=0;refreshButtons();scheduleMirror();scheduleCheck(0);}
 function redo(){if(!state.future.length)return;state.history.push(state.current);state.current=text.value=state.future.pop();state.lastPush=0;refreshButtons();scheduleMirror();scheduleCheck(0);}
 async function close(){if(state.busy)return;await check();stash();clearTimeout(timer);window.STUDIO_LAYERING?.release(dialog);dialog.close();dialog.remove();dialog=null;state=null;checkNow=null;syncDrawer=null;closeDrawer=null;locateInDrawer=null;document.body.classList.remove('json-drawer-open');window.STUDIO_STORY_JSON?.finish?.();window.dispatchEvent(new Event('resize'));}
 closeDrawer=close;checkNow=check;
 text.addEventListener('input',()=>{state.pending=true;push();window.Desk?.save?.nudge?.();refreshButtons();scheduleMirror();scheduleCheck(180);});
 text.addEventListener('scroll',()=>{mirror.style.transform=`translate(${-text.scrollLeft}px,${-text.scrollTop}px)`;paintGutter();});
 if(typeof ResizeObserver==='function'){const observer=new ResizeObserver(()=>{if(dialog&&state)buildMirror();});observer.observe(text);}
 text.addEventListener('keydown',e=>{const mod=e.ctrlKey||e.metaKey;if(mod&&!e.altKey&&(e.key==='z'||e.key==='Z')){e.preventDefault();e.shiftKey?redo():undo();}else if(mod&&(e.key==='y'||e.key==='Y')){e.preventDefault();redo();}else if(mod&&(e.key==='s'||e.key==='S')){e.preventDefault();save();}else if(e.key==='Tab'){e.preventDefault();const s=text.selectionStart,en=text.selectionEnd;text.setRangeText('  ',s,en,'end');push();refreshButtons();scheduleCheck();}});
 dialog.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;if(b.hasAttribute('data-json-close'))close();else if(b.hasAttribute('data-json-fix'))fix();else if(b.hasAttribute('data-json-check')){setStatus('正在检查…');check();}else if(b.hasAttribute('data-json-undo'))undo();else if(b.hasAttribute('data-json-redo'))redo();else if(b.hasAttribute('data-json-search'))openFind();else if(b.dataset.jsonGoto!==undefined)goto(Number(b.dataset.jsonGoto));else if(b.hasAttribute('data-json-segment-prev')||b.hasAttribute('data-json-segment-next'))turnSegment(b.hasAttribute('data-json-segment-next')?1:-1);});
 async function turnSegment(step){if(state.busy||!state.segmented)return;await check();if(!state.valid){setStatus('请先修正本段的语法错误，再切换段落。',true);return;}const segment=segmentFor(table(state.path));if(!segment)return;window.STUDIO_STORY_JSON.setSegmentPage(segment.page+step);context=projectId()+'|'+hint()+'|'+window.STUDIO_STORY_JSON.segmentKey();await load(state.path);text.scrollTop=0;}
 select.addEventListener('change',async()=>{const path=select.value;await check();load(path);});
 dialog.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&!e.altKey&&(e.key==='f'||e.key==='F')){e.preventDefault();e.stopPropagation();openFind();}else if(e.key==='Escape'&&!findBar.hidden){e.preventDefault();closeFind();}});
 dialog.addEventListener('cancel',e=>e.preventDefault());
 document.body.classList.add('json-drawer-open');layout();try{const saved=Number(localStorage.getItem('studio-json-drawer-width'));if(saved>=300)document.body.style.setProperty('--json-drawer-width',Math.min(saved,Math.floor(innerWidth*.7))+'px');}catch{}
 // Drag the left edge to give long lines more room; the width is remembered on this machine.
 const grip=document.createElement('div');grip.className='json-editor-grip';dialog.append(grip);
 grip.addEventListener('pointerdown',e=>{e.preventDefault();grip.setPointerCapture(e.pointerId);const startX=e.clientX,startW=dialog.getBoundingClientRect().width;const move=ev=>{const w=Math.max(300,Math.min(Math.floor(innerWidth*.7),Math.round(startW+(startX-ev.clientX))));document.body.style.setProperty('--json-drawer-width',w+'px');};const up=()=>{grip.removeEventListener('pointermove',move);grip.removeEventListener('pointerup',up);grip.removeEventListener('pointercancel',up);try{localStorage.setItem('studio-json-drawer-width',String(Math.round(dialog.getBoundingClientRect().width)));}catch{}window.dispatchEvent(new Event('resize'));};grip.addEventListener('pointermove',move);grip.addEventListener('pointerup',up);grip.addEventListener('pointercancel',up);});
 if(window.STUDIO_LAYERING&&dialog.showPopover){window.STUDIO_LAYERING.keepOnTop(dialog);dialog.setAttribute('open','');}else dialog.show();window.dispatchEvent(new Event('resize'));if(match){select.value=match.path;await load(match.path);}else setStatus('本模组暂无 JSON 文件。');
}
function resolveFocus(el){
 if(!(el instanceof Element)||!dialog||dialog.contains(el))return null;const at=el.closest('[data-set],[data-at]');
 if(at){const [table,id,path='']=(at.dataset.set||at.dataset.at).split('|');return id===undefined?null:{file:table+'.json',path:[id,...path.split('.').filter(Boolean)]};}
 if(el.id==='scene-dialogue-content'){const id=window.STUDIO_DOC?.S.selected;return id?{file:'TalkCfg.json',path:[String(id),'content']}:null;}return null;
}
let locateTimer=null;
document.addEventListener('focusin',e=>{if(!dialog||!locateInDrawer)return;clearTimeout(locateTimer);const target=resolveFocus(e.target);if(!target)return;locateTimer=setTimeout(()=>{locateInDrawer?.(target).catch(()=>{});},120);});
window.STUDIO_JSON_EDITOR={open:file=>open(file),isOpen:()=>!!dialog,close:()=>closeDrawer?.(),hint,locate:target=>locateInDrawer?locateInDrawer(target):Promise.resolve(false)};
})();
