/* Updates only editor code. Save all drafts before the managed host restarts. */
(()=>{
'use strict';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(action='',body){const r=await fetch('/api/updates'+action,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json','X-Studio-Token':window.STUDIO_TOKEN},body:body===undefined?undefined:JSON.stringify(body)});const data=await r.json();if(!r.ok)throw Error(data.error||data.message||'更新操作未完成');return data;}
async function restart(){
 if(!window.STUDIO_NAV?.saveAll)throw Error('当前页面尚未准备好，请稍后重试。');
 const saved=await window.STUDIO_NAV.saveAll();if(saved===false)throw Error('草稿尚未保存，已取消重启。');
 if(window.STUDIO_HAS_UNSAVED_CHANGES?.())throw Error('仍有未保存的内容，已取消重启。');
 return api('/restart',{});
}
// 2.0 是另一代界面，由作者决定是否更新：每次启动时提示一次，勾选“不再提示”后只在设置中保留入口。
function offer(n){
 if(document.querySelector('.update-next'))return;
 const d=document.createElement('dialog');d.className='save-review-dialog update-next';d.setAttribute('aria-labelledby','update-next-title');
 let state=null,busy=false,timer;
 const paint=()=>{
  const s=state?.status,ready=s==='ready',loading=s==='downloading',open=d.querySelector('details')?.open;
  d.innerHTML=`<h2 id="update-next-title">拾光工坊 2.0 已发布</h2><p>2.0 重新设计了界面与操作方式，并新增 AI 助手、剧情大纲等功能。模组内容与设置保持不变，更新后可在“工坊设置 › 版本与反馈”中回退到 1.x。</p>${n.notes?`<details ${open?'open':''}><summary>版本说明</summary><p style="overflow-wrap:anywhere;max-height:240px;overflow:auto">${esc(n.notes)}</p></details>`:''}${s?`<p role="status">${esc(ready?'2.0 已下载，保存并重启后生效。':loading?'正在下载，期间可继续编辑。':state.message||'')}</p>`:''}${loading?`<progress max="100" value="${Number(state.progress)||0}" aria-label="下载进度" style="width:100%"></progress>`:''}<footer style="align-items:center"><label style="margin-right:auto;display:inline-flex;align-items:center;gap:8px;cursor:pointer"><input type="checkbox" data-next-quiet ${n.quiet?'checked':''}>不再提示</label><button type="button" data-next-close>${ready?'稍后重启':loading?'后台下载':'暂不更新'}</button>${ready?'<button type="button" class="primary" data-next-restart>保存并重启</button>':'<button type="button" class="primary" data-next-get>更新到 2.0</button>'}</footer>`;
  if(busy||loading)d.querySelectorAll('footer button.primary').forEach(b=>b.disabled=true);
 };
 const close=()=>{clearTimeout(timer);d.close();d.remove();};
 const poll=()=>{clearTimeout(timer);timer=setTimeout(async()=>{if(!d.isConnected)return;try{const was=state?.status;state=await api();if(state.status===was&&d.querySelector('progress'))d.querySelector('progress').value=Number(state.progress)||0;else paint();}catch(e){state={status:'error',message:e.message};paint();}if(state.status==='downloading')poll();},600);};
 d.onclick=async e=>{
  const b=e.target.closest('button');if(!b||busy)return;if(b.hasAttribute('data-next-close'))return close();
  busy=true;paint();
  try{if(b.hasAttribute('data-next-get')){state=await api('/next-download',{});poll();}else{state={...state,status:'ready'};await restart();return;}}
  catch(error){state={status:'error',message:error.message};}
  busy=false;paint();
 };
 d.onchange=async e=>{if(!e.target.matches('[data-next-quiet]'))return;n.quiet=e.target.checked;try{await api(n.quiet?'/next-quiet':'/next-remind',{});}catch(error){window.STUDIO_NOTIFY?.(error.message);}};
 d.oncancel=e=>{e.preventDefault();close();};
 paint();document.body.append(d);d.showModal();
}
async function remind(){
 const status=await api();if(!status.managed)return;const n=await api('/next',{});if(!n.available||n.quiet)return;
 // 启动、预览或其他对话框进行中时等待，不打断当前操作
 while(window.STUDIO_BOOTSTRAPPING||window.STUDIO_PREVIEW_ACTIVE?.()||document.querySelector('dialog[open]'))await new Promise(done=>setTimeout(done,800));
 offer(n);
}
function mount(host){
 let state=null,next=null,busy=false,timer,requestId=0;
 function paint(){
  if(!host.isConnected){clearTimeout(timer);return;}
  host.innerHTML=`<h3>版本更新</h3><p>当前版本：${esc(state?.currentDisplayVersion||state?.currentVersion||'读取中…')}${state?.version?' → '+esc(state.displayVersion||state.version):''}</p><p class="location-help" role="status">${esc(state?.message||'正在读取更新状态…')}</p>${state?.notice?`<p class="location-help">${esc(state.notice)}</p>`:''}${state?.status==='downloading'?`<progress max="100" value="${Number(state.progress)||0}" aria-label="更新下载进度"></progress>`:''}${state?.notes?`<details><summary>版本说明</summary><p style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto">${esc(state.notes)}</p></details>`:''}<div class="location-path-row"><button data-update-check ${busy?'disabled':''}>检查更新</button>${state?.managed&&state.status==='available'?'<button class="primary" data-update-download>下载更新</button>':''}${state?.managed&&state.status==='ready'?'<button class="primary" data-update-restart>保存并重启更新</button>':''}${state?.managed&&state.canRollback?'<button data-update-rollback>恢复上一版本</button>':''}${next?.available?'<button data-update-next>更新到 2.0</button>':''}</div><p class="location-help">${state?.managed?'联网后自动检查并下载 GitHub 轻量更新，下载期间可继续编辑。更新不会替换模组、素材缓存或偏好设置。':'当前为源码预览。在线安装需要带更新功能的客户端。'}</p>`;
  if(busy)host.querySelectorAll('button').forEach(b=>b.disabled=true);
 }
 function active(){const dialog=host.closest('dialog');return host.isConnected&&(!dialog||dialog.open);}
 function poll(delay=600){clearTimeout(timer);if(active()&&['checking','downloading'].includes(state?.status))timer=setTimeout(refresh,delay);}
 async function refresh(initial=false){
  if(!host.isConnected||!initial&&!active()){clearTimeout(timer);return;}
  const request=++requestId;
  try{const next=await api();if(request!==requestId)return;state=next;paint();poll();}
  catch(e){if(request!==requestId)return;state={...state,message:e.message};paint();}
 }
 host.onclick=async e=>{
  const button=e.target.closest('button');if(!button||busy)return;if(button.hasAttribute('data-update-next')){offer(next);return;}
  const action=button.hasAttribute('data-update-check')?'/check':button.hasAttribute('data-update-download')?'/download':button.hasAttribute('data-update-restart')?'/restart':button.hasAttribute('data-update-rollback')?'/rollback':null;if(!action)return;
  clearTimeout(timer);requestId++;busy=true;paint();
  try{
   if(action==='/restart'){state=await restart();paint();return;}
   if(action==='/rollback'){
    if(!window.STUDIO_NAV?.saveAll)throw Error('当前页面尚未准备好，请稍后重试。');
    const saved=await window.STUDIO_NAV.saveAll();if(saved===false)throw Error('草稿尚未保存，已取消重启。');
    if(window.STUDIO_HAS_UNSAVED_CHANGES?.())throw Error('仍有未保存的内容，已取消重启。');
   }
   state=await api(action,{});
   if(state.status==='activating'){paint();return;}
  }catch(e){state={...state,message:e.message};}
  finally{if(state?.status!=='activating')busy=false;paint();}
  poll(300);
 };
 paint();refresh(true);api('/next',{}).then(n=>{next=n;paint();}).catch(()=>{});
}
window.STUDIO_UPDATES={mount};
window.addEventListener('load',()=>{
 api('/healthy',{}).catch(()=>{});
 remind().catch(()=>{});
 // Download verified code in the background; activation still requires saving all drafts.
 setTimeout(async()=>{try{const status=await api();if(!status.managed)return;const s=await api('/check',{});if(s.status==='available'){await api('/download',{});window.STUDIO_NOTIFY?.('正在后台下载 '+(s.displayVersion||s.version)+'，完成后可在工坊设置 → 版本与反馈中保存并重启更新。');}}catch{}},12000);
},{once:true});
})();
