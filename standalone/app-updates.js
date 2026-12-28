/* 启动后告知更新程序本次运行正常，并在后台检查、下载新版本。界面在“工坊设置 › 版本与反馈”。 */
(()=>{
'use strict';
async function api(action='',body){const r=await fetch('/api/updates'+action,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json','X-Studio-Token':window.STUDIO_TOKEN},body:body===undefined?undefined:JSON.stringify(body)});const data=await window.STUDIO_ANSWER(r);if(!r.ok)throw Error(data.error||data.message||'更新操作未完成');return data;}
window.addEventListener('load',()=>{
 api('/healthy',{}).catch(()=>{});
 // Download verified code in the background; activation still requires saving all drafts.
 setTimeout(async()=>{try{const status=await api();if(!status.managed)return;const s=await api('/check',{});if(s.status==='available'){await api('/download',{});window.STUDIO_NOTIFY?.('正在后台下载 '+(s.displayVersion||s.version)+'，完成后可在工坊设置 → 版本与反馈中保存并重启更新。');}}catch{}},12000);
},{once:true});
})();
