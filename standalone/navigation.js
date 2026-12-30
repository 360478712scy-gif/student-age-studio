/* 页面历史、保存与离开守卫。历史里只记“看的是哪儿”，从不保存旧数据。
   顶栏、导航轨、页签都在 desk-shell.js；这里状态一变就发 studio-nav-change，由外壳重画。 */
(()=>{
'use strict';
// 网页自带的快捷键（刷新、缩放、开发者工具）在编辑器里没有意义，还会丢草稿。
document.addEventListener('contextmenu',event=>event.preventDefault());
document.addEventListener('dragstart',event=>{if(event.target.closest('img,.scene-backdrop,.scene-cg-layer'))event.preventDefault();});
document.addEventListener('keydown',event=>{
 const key=event.key.toLowerCase(),command=event.ctrlKey||event.metaKey;
 const browserKey=['f5','f11'].includes(key)||(command&&['r','p','l','u','+','=','-','0'].includes(key))||(command&&event.shiftKey&&['i','j','c'].includes(key));
 if(browserKey){event.preventDefault();event.stopImmediatePropagation();}
 else if(key==='escape'&&!document.querySelector('dialog[open]'))event.preventDefault();
},true);
document.addEventListener('wheel',event=>{if(event.ctrlKey||event.metaKey)event.preventDefault();},{passive:false});
// 文件落在不接收它的位置时，网页会离开编辑器去打开这个文件
for(const name of ['dragover','drop'])window.addEventListener(name,event=>{if(!event.defaultPrevented&&[...event.dataTransfer?.types||[]].includes('Files')){event.preventDefault();event.dataTransfer.dropEffect='none';}});
const $=s=>document.querySelector(s),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
document.body.classList.add('studio-navigation');
const notice=document.createElement('div');notice.id='studio-navigation-notice';notice.hidden=true;notice.setAttribute('role','alert');document.body.append(notice);
const saving=document.createElement('div');saving.id='studio-saving';saving.hidden=true;saving.innerHTML='<div role="status">正在保存，请稍候…</div>';document.body.append(saving);
const entries=[];let cursor=-1,restoring=false,savePromise=null,backupPromise=null,transition=false,scheduled=null,autoSave=window.STUDIO_AUTO_SAVE===true,saveOnExit=window.STUDIO_SAVE_ON_EXIT===true,preferencePromise=null,leavePromise=null;
const wk=()=>window.STUDIO_WORKSHOP_NAV,story=()=>window.STUDIO_STORY_NAV;
const busy=()=>window.STUDIO_BOOTSTRAPPING||window.STUDIO_IDS?.busy||window.STUDIO_PREVIEW_ACTIVE?.()||restoring||transition||!!backupPromise||!!leavePromise||!!preferencePromise||wk()?.busy()||story()?.busy();
const scrollSelectors=['#editor-scroll','#talk-list'];
function scrolls(){return Object.fromEntries(scrollSelectors.map(s=>[s,$(s)?.scrollTop||0]));}
function base(){const project=window.STUDIO_CURRENT_PROJECT?.(),original=!!window.STUDIO_ORIGINAL_MODE?.();if(!project)return null;if(wk()?.isOpen())return {view:'workshop',project,original,state:wk().capture()};return {view:'story',project,original,state:story()?.capture()||{}};}
function capture(){const result=base();return result?{...result,scroll:result.view==='story'?scrolls():null}:null;}
function key(v){if(!v)return '';const s=v.state||{};return JSON.stringify([v.project,v.original,v.view,v.view==='workshop'?[s.mode,s.selected,s.special?.ui?.tab,s.special?.selected,s.special?.target,s.special?.source,s.special?.tab]:[s.event,s.selected,s.activeFolder,s.dialogue?.folder]]);}
function updateCurrent(){const value=capture();if(cursor>=0&&key(entries[cursor])===key(value))entries[cursor]=value;}
function record(){scheduled=null;if(busy())return;const value=capture();if(!value)return render();if(key(entries[cursor])===key(value))entries[cursor]=value;else{entries.splice(cursor+1);entries.push(value);if(entries.length>100)entries.shift();cursor=entries.length-1;}render();}
function changed(){if(scheduled)return;scheduled=setTimeout(record,90);}
function error(e){notice.hidden=true;window.STUDIO_REPORT_ERROR?.(e);}
// 一闪而过的忙碌不显示：换页、保存通常只有几十毫秒，按钮和提示跟着变一下再变回来就是闪动。持续久了才显示
const lags={};
function lag(name,on,ms){const l=lags[name]||={since:0,timer:0};if(!on){l.since=0;clearTimeout(l.timer);l.timer=0;return false;}l.since||=performance.now();const left=ms-(performance.now()-l.since);if(left<=0)return true;l.timer||=setTimeout(()=>{l.timer=0;render();},left+4);return false;}
// 外壳要画的全部状态都从这里取，一次算好。
let sent='';
function status(){
 const list=window.STUDIO_PROJECTS?.()||[],current=window.STUDIO_CURRENT_PROJECT?.(),project=list.find(p=>p.id===current),open=!!wk()?.isOpen();
 const desk=window.Desk?.save,past=current&&window.Desk?.Work?.of(current),S=window.STUDIO_DOC?.S,bar={dirty:!!desk?.dirty(),readOnly:open?!!wk().toolbar().readOnly:!!project?.readOnly,canUndo:!!(past?.past.length||S?.doc&&S.undo.length),canRedo:!!(past?.future.length||S?.doc&&S.redo.length)};
 const at=open?(wk().where||wk().capture)():null,blocked=lag('busy',!!busy(),450);
 return {busy:blocked,project,projects:list,dirty:!!bar.dirty,readOnly:!!bar.readOnly,saving:lag('saving',!!savePromise,300),
  canUndo:!blocked&&!bar.readOnly&&!!(bar.canUndo||window.STUDIO_IDS?.canUndo()),canRedo:!blocked&&!bar.readOnly&&!!(bar.canRedo||window.STUDIO_IDS?.canRedo()),canSave:!blocked&&!!current&&!!bar.dirty&&!bar.readOnly,
  canBack:!blocked&&cursor>0,canForward:!blocked&&cursor<entries.length-1,autoSave,original:!!window.STUDIO_ORIGINAL_MODE?.(),plugins:!!wk()?.pluginEditing?.(),
  view:!current?'none':open?(at.mode==='home'?'home':'page'):'story',page:!current?null:!open?window.STUDIO_DIALOGUE?.()?'external-dialogues':'story':at.mode==='home'?'home':at.feature||({manifest:'manifest',advanced:'advanced',resources:'resources'})[at.mode]||at.mode};
}
function render(){const value=status(),{projects,project,...rest}=value,sig=JSON.stringify([rest,project?.id,project?.name,projects.length]);if(sig===sent)return;sent=sig;window.dispatchEvent(new CustomEvent('studio-nav-change',{detail:value}));}
/* 一次保存写入全部页面的修改。返回 false 表示有内容没能写进磁盘，修改仍留在窗口和草稿里 */
async function saveAll(options){
 // 写入期间又改了内容、再次保存：等这一次写完，接着把新的也写下去
 if(savePromise)return savePromise.catch(()=>{}).then(ok=>window.Desk.save.dirty()?saveAll(options):ok!==false);
 savePromise=(async()=>{notice.hidden=true;return await window.Desk.save.run(options);})();render();
 try{return await savePromise;}finally{savePromise=null;render();}
}
async function backupAll(){
 if(backupPromise)return backupPromise;
 backupPromise=(async()=>{if(!await saveAll({quiet:true}))throw Error('部分修改尚未写入磁盘，请稍后再备份。');saving.firstElementChild.textContent='正在备份完整模组，请稍候…';saving.hidden=false;try{return await window.STUDIO_BACKUP_PROJECT();}finally{saving.hidden=true;saving.firstElementChild.textContent='正在保存，请稍候…';}})();
 try{return await backupPromise;}finally{backupPromise=null;render();}
}
// All automatic transitions share one policy; explicit Save never goes through it.
async function setAutoSave(value){
 if(preferencePromise)return preferencePromise;
 preferencePromise=(async()=>{const response=await fetch('/api/display-settings',{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Token':window.STUDIO_TOKEN},body:JSON.stringify({autoSave:!!value})});const result=await window.STUDIO_ANSWER(response);if(!response.ok||result.error)throw Error(result.error||'自动保存设置未能写入');autoSave=result.autoSave===true;window.STUDIO_AUTO_SAVE=autoSave;saveOnExit=result.saveOnExit===true;window.STUDIO_SAVE_ON_EXIT=saveOnExit;})();render();
 try{await preferencePromise;}finally{preferencePromise=null;render();}
}
async function setSaveOnExit(value){
 if(preferencePromise)await preferencePromise;
 preferencePromise=(async()=>{const r=await fetch('/api/display-settings',{method:'POST',headers:{'Content-Type':'application/json','X-Studio-Token':STUDIO_TOKEN},body:JSON.stringify({saveOnExit:!!value})});const v=await window.STUDIO_ANSWER(r);if(!r.ok)throw Error(v.error||'退出设置未能写入');saveOnExit=v.saveOnExit;window.STUDIO_SAVE_ON_EXIT=saveOnExit;})();
 try{await preferencePromise;}finally{preferencePromise=null;render();}
}
function askToLeave(closing){
 window.STUDIO_PAUSE_PREVIEW?.();
 return new Promise(resolve=>{
  const dialog=document.createElement('dialog');dialog.id='studio-unsaved';dialog.setAttribute('aria-labelledby','studio-unsaved-title');
  dialog.className='desk-ask';const ring=(v,icon,text)=>window.Desk.ring(v,icon,text,v==='save'?'primary-ring':'','data-leave');
  dialog.innerHTML='<form><h2 id="studio-unsaved-title">有未保存的修改</h2><p>'+(window.Desk.save.draftBad?'草稿未能写入磁盘，不保存将丢失这些修改。':'暂不保存时，修改将保留在草稿中，下次打开本模组时自动恢复。')+'</p><footer>'+ring('save','ring',closing?'保存并退出':'保存')+ring('keep','minus','暂不保存')+ring('cancel','x','取消')+'</footer></form>';
  const done=value=>{dialog.close();dialog.remove();resolve(value);};
  dialog.querySelector('form').onsubmit=event=>event.preventDefault();dialog.onclick=event=>{const button=event.target.closest('[data-leave]');if(button){event.preventDefault();done(button.dataset.leave);}};
  dialog.oncancel=event=>{event.preventDefault();done('cancel');};
  // Keep editor shortcuts from applying to a background document under this dialog.
  dialog.addEventListener('keydown',event=>event.stopPropagation());document.body.append(dialog);dialog.showModal();dialog.querySelector(window.Desk.save.draftBad?'[data-leave=cancel]':'[data-leave=save]').focus();
 });
}
/* 同一个模组里换页面不需要保存，修改一直都在。只有换模组和退出时才处理未保存的内容 */
async function prepareLeave(options={}){
 if(leavePromise)return leavePromise;
 leavePromise=(async()=>{
  const desk=window.Desk.save;await desk.park().catch(()=>{});
  if(!options.project&&!options.closing)return true;
  // 换模组时把剧情从内存里放下，草稿确实写好了才放
  const go=async()=>options.closing||await desk.leave()||(window.Desk.fail(Error('草稿未能写入，暂时无法离开本模组。请先保存，或检查磁盘空间。')),false);
  if(!desk.dirty())return go();
  if(options.must)return await desk.run({quiet:true})?go():(window.Desk.fail(Error('部分修改尚未写入磁盘，请稍后重试。')),false);
  const decision=(options.closing?saveOnExit:autoSave)?'save':await askToLeave(options.closing);
  if(decision==='cancel')return false;
  if(decision==='save'&&!await desk.run({quiet:true})){
   const lost=desk.draftBad;if(!await window.Desk.ask({title:'部分修改未能写入磁盘',text:lost?'草稿也未能写入，继续将丢失这些修改。':'未写入的内容已保留在草稿中，下次打开时自动恢复。',yes:options.closing?'退出':'继续',danger:!!lost}))return false;
   if(lost)return true;
  }
  return go();
 })();render();
 try{return await leavePromise;}finally{leavePromise=null;render();}
}
window.addEventListener('keydown',event=>{if($('#studio-unsaved')?.open){event.stopImmediatePropagation();if(event.key!=='Escape'&&(event.ctrlKey||event.metaKey))event.preventDefault();}},true);
window.STUDIO_REQUEST_CLOSE=async()=>{try{if(backupPromise)await backupPromise;if(preferencePromise)await preferencePromise;if(savePromise)await savePromise;return await prepareLeave({closing:true});}catch(e){error(e);throw e;}};
async function restoreBase(value){
 if(!value)return;
 if(window.STUDIO_CURRENT_PROJECT?.()!==value.project){if(!(window.STUDIO_PROJECTS?.()||[]).some(p=>p.id===value.project))throw Error('历史记录中的模组已不可用。');await window.STUDIO_SELECT_PROJECT(value.project);}
 if(!!window.STUDIO_ORIGINAL_MODE?.()!==!!value.original)await window.STUDIO_SET_ORIGINAL_MODE(!!value.original);
 window.STUDIO_LEAVE_DIALOGUE?.();
 if(value.view==='workshop')await wk().restore(value.state);
 else{await window.STUDIO_REFRESH_CURRENT_PROJECT?.(true);wk()?.hide();await story().restore(value.state);}
}
async function restore(value){await restoreBase(value);await new Promise(requestAnimationFrame);applyScroll(value);}
function applyScroll(value){for(const [selector,top]of Object.entries(value?.scroll||{}))$(selector)?.scrollTo({top,behavior:'instant'});}
async function travel(delta){
 if(busy())return;record();const index=cursor+delta;if(index<0||index>=entries.length)return;
 const before=capture(),target=entries[index];
 restoring=true;render();let saved=false;
 try{
  if(!await prepareLeave(target.project!==window.STUDIO_CURRENT_PROJECT?.()?{project:true}:{}))return;saved=true;await restore(target);
  cursor=index;entries[index]=capture();
 }catch(e){
  // A failed save leaves the live draft mounted; rebuilding can discard form input.
  if(saved){try{await restore(before);}catch{}}
  error(e);
 }finally{restoring=false;record();render();}
}
// 上一步还没做完时先排队，不丢掉这一次点击；连着换页时只去最后点的那一页
const queue=[];let draining=false;
async function go(fn){record();transition=true;notice.hidden=true;render();try{await fn();}catch(e){error(e);}finally{transition=false;record();render();}}
function run(fn,kind=''){
 if(!busy()&&!queue.length)return go(fn);if(window.STUDIO_PREVIEW_ACTIVE?.()||queue.length>24)return Promise.resolve();
 if(kind==='page')for(let i=queue.length;i--;)if(queue[i].kind==='page')queue.splice(i,1)[0].done();
 return new Promise(done=>{queue.push({fn,kind,done});drain();});
}
async function drain(){
 if(draining)return;draining=true;
 try{while(queue.length){for(let i=0;i<500&&busy();i++)await new Promise(r=>setTimeout(r,16));if(busy())break;const q=queue.shift();await go(q.fn);q.done();}}finally{draining=false;for(const q of queue.splice(0))q.done();}
}
// 换页、开模组、手动保存的那一刻，由外壳决定放不放动画。外壳可以让换页等一小会儿：碎片画上去以后才收走旧窗
const moment=async(name,page,mod=false)=>{const wait=[];window.dispatchEvent(new CustomEvent(name,{detail:{page,mod,wait}}));if(wait.length)await Promise.race([Promise.all(wait),new Promise(r=>setTimeout(r,160))]);};
async function home(){if(status().page==='home')return;if(!await prepareLeave())return;await moment('desk-leave','home');try{await wk().openFeature('home');}finally{moment('desk-arrive','home');}}
function confirmOriginalMode(){
 return new Promise(resolve=>{
  const dialog=document.createElement('dialog');dialog.id='studio-original-confirm';dialog.setAttribute('aria-labelledby','studio-original-confirm-title');
  const project=(window.STUDIO_PROJECTS?.()||[]).find(p=>p.id===window.STUDIO_CURRENT_PROJECT?.());
  dialog.className='desk-ask';dialog.innerHTML=`<form><h2 id="studio-original-confirm-title">修改原版资源</h2><p>开启后可以浏览并修改原版的事件、人物等内容。修改保存在“${esc(project?.name||'当前模组')}”中，用于覆盖原版效果，原版文件不会改动。</p><footer>${window.Desk.ring('yes','ring','开启','','data-original-enter')}${window.Desk.ring('no','x','取消','','data-original-cancel')}</footer></form>`;
  const done=value=>{dialog.close();dialog.remove();resolve(value);};
  dialog.querySelector('form').onsubmit=event=>{event.preventDefault();};dialog.onclick=event=>{if(event.target.closest('[data-original-enter]'))done(true);else if(event.target.closest('[data-original-cancel]'))done(false);};
  dialog.oncancel=event=>{event.preventDefault();done(false);};dialog.addEventListener('keydown',event=>event.stopPropagation());document.body.append(dialog);dialog.showModal();
 });
}
async function action(name){
 if(name==='save'&&savePromise)return saveAll();
 if(name==='back'||name==='forward')return travel(name==='back'?-1:1);
 return run(async()=>{
  if(name==='original'){if(!window.STUDIO_ORIGINAL_MODE()&&!await confirmOriginalMode())return;if(!await prepareLeave({project:true,must:true}))return;return window.STUDIO_SET_ORIGINAL_MODE(!window.STUDIO_ORIGINAL_MODE());}
  if(name==='publish'){if(!await prepareLeave({project:true,must:true}))return;const project=(window.STUDIO_PROJECTS?.()||[]).find(p=>p.id===window.STUDIO_CURRENT_PROJECT?.());return window.STUDIO_PUBLISH.open({project,prepare:async()=>{if(window.Desk.save.dirty()&&!await window.Desk.save.run({quiet:true}))throw Error('部分修改尚未写入磁盘，请稍后重试。');}});}
  if(name==='home')return home();
  if(name==='save'){if(await saveAll())moment('desk-saved-all');return;}
  if(name==='backup')return backupAll();
  if(name==='create'||name==='copy'){if(!await prepareLeave({project:true,must:name==='copy'}))return;window.STUDIO_NEW_PROJECT(name==='copy');return;}
  if(name==='refresh'){if(!await prepareLeave())return;return story().actions.refresh();}
  if(name==='undo'||name==='redo'){if(window.STUDIO_IDS?.[name==='undo'?'canUndo':'canRedo']())return window.STUDIO_IDS.history(name);return window.Desk.save.step(name==='undo');}
 });
}
document.addEventListener('click',()=>{if(!busy())record();changed();},true);
document.addEventListener('change',changed,true);document.addEventListener('input',changed,true);
let scrolled=0;document.addEventListener('scroll',event=>{if(scrolled||!scrollSelectors.some(s=>event.target.matches?.(s)))return;scrolled=setTimeout(()=>{scrolled=0;if(!busy())updateCurrent();},120);},true);
document.addEventListener('keydown',event=>{if(!saving.hidden){event.preventDefault();event.stopImmediatePropagation();return;}if(event.altKey&&!event.metaKey&&!event.ctrlKey&&['ArrowLeft','ArrowRight'].includes(event.key)&&!document.querySelector('dialog[open]')){event.preventDefault();travel(event.key==='ArrowLeft'?-1:1);}},true);
const observer=new MutationObserver(changed);for(const selector of ['#workshop','#editor-content','#talk-list'])if($(selector))observer.observe($(selector),{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','disabled']});
for(const event of ['studio-project-ready','studio-project-created'])window.addEventListener(event,changed);
// 打开某一页：先过离开守卫，再切过去。
async function openPage(id,then){
 const target=window.DeskMap?.resolve(id)||id,tab=window.DeskMap?.tabOf(id);
 if(target==='home'&&!then)return run(home,'page');
 return run(async()=>{
  const now=status();if(!then&&now.page===target&&now.view!=='story'){if(tab)window.DeskHost?.page?.showTab?.(tab);return;}
  if(!await prepareLeave())return;await moment('desk-leave',target);
  try{await wk().openFeature(target,tab?{tab}:{});await then?.();}finally{moment('desk-arrive',target);}
 },'page');
}
// 直接进剧情舞台（不经过事件列表）
const openStory=enter=>run(async()=>{if(!await prepareLeave())return;await moment('desk-leave','story');try{await enter();}finally{moment('desk-arrive','story');}});
const openProject=id=>{if(!id||id===window.STUDIO_CURRENT_PROJECT?.())return Promise.resolve();return run(async()=>{if(!await prepareLeave({project:true}))return;await moment('desk-leave','home',true);try{await window.STUDIO_SELECT_PROJECT(id);}finally{moment('desk-arrive','home',true);}});};
const togglePlugins=()=>run(()=>wk().togglePlugins());
document.addEventListener('keydown',event=>{
 if(event.altKey&&!event.metaKey&&!event.ctrlKey&&/^Digit[0-9]$/.test(event.code)&&!document.querySelector('dialog[open]')){const section=window.DeskMap?.sections[(Number(event.code.slice(5))+9)%10];if(section){event.preventDefault();window.DeskShell?.enter(section.id);}}
},true);
window.STUDIO_NAV={refresh:render,home:()=>run(home,'page'),back:()=>travel(-1),forward:()=>travel(1),changed,saveAll,prepareLeave,setAutoSave,setSaveOnExit,status,openPage,openStory,openProject,togglePlugins,action:name=>action(name).catch(error),get busy(){return !!busy();},get saveOnExit(){return saveOnExit;},get autoSave(){return autoSave;},capture,restore,get history(){return {entries:structuredClone(entries),cursor};}};
StudentAgeRecordLabels.apply();
changed();render();
})();
