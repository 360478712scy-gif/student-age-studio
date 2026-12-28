/* 夜与昼。跟随系统时，系统一变就跟着变。 */
(()=>{'use strict';
const light=matchMedia('(prefers-color-scheme: light)');
// 桌面窗口的底色、标题栏和程序坞（任务栏）图标也跟着换
function native(mode,shown){try{const mac=window.webkit?.messageHandlers?.studioTheme;if(mac)mac.postMessage({mode,shown});else window.pywebview?.api?.show_theme?.(shown);}catch{}}
// 选中的是哪一项立即记下：画面过渡要晚一帧才换，设置里的按钮不能等它
const apply=value=>{window.STUDIO_THEME=['night','day','auto'].includes(value)?value:'auto';const put=()=>change(value),D=window.Desk;D?.swap&&window.STUDIO_BOOTSTRAPPING===false?D.swap(put,{slow:true}):put();};
function change(value){
 const theme=['night','day','auto'].includes(value)?value:'auto',shown=theme==='auto'?(light.matches?'day':'night'):theme;
 window.STUDIO_THEME=theme;
 const root=document.documentElement,turned=root.dataset.theme!==shown;
 // 换色的这一刻关掉各处自己的过渡：否则文字还在从深变浅，底色已经换好，会有一瞬看不清
 if(turned){root.toggleAttribute('data-toning',true);root.dataset.theme=shown;}
 const meta=document.querySelector('meta[name="color-scheme"]');if(meta)meta.content=shown==='day'?'light':'dark';
 const icon=document.querySelector('link[rel="icon"]');if(icon)icon.href=shown==='day'?'/icon-day.png':'/icon.png';
 native(theme,shown);
 window.dispatchEvent(new Event('studio-theme-change'));
 if(turned){void root.offsetWidth;root.removeAttribute('data-toning');}
}
let pending=Promise.resolve();
window.STUDIO_SET_THEME=value=>{
 apply(value); // 先换再存，不等磁盘
 const task=pending.then(async()=>{const r=await fetch('/api/display-settings',{method:'POST',headers:{'X-Studio-Token':window.STUDIO_TOKEN,'Content-Type':'application/json'},body:JSON.stringify({theme:value})});const v=await window.STUDIO_ANSWER(r);if(!r.ok)throw Error(v.error||'外观保存失败');});
 pending=task.catch(()=>{});return task;
};
addEventListener('pywebviewready',()=>native(window.STUDIO_THEME,document.documentElement.dataset.theme));
light.addEventListener('change',()=>{if(window.STUDIO_THEME==='auto')apply('auto');});
change(window.STUDIO_THEME);
})();
