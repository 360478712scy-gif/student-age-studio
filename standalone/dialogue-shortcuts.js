/* Dialogue stepping is a selection operation; the editor owns order and draft safety. */
(()=>{
'use strict';
const defaults={previous:'Alt+ArrowUp',next:'Alt+ArrowDown'},labels={previous:'上一句',next:'下一句'};
const isMac=/Mac|iPhone|iPad/.test(navigator.platform),reservedMod=new Set(['KeyA','KeyC','KeyV','KeyX','KeyZ','KeyY','KeyS','KeyF','KeyR','KeyP','KeyL','KeyU','KeyW','KeyQ','KeyT','KeyN','KeyH','KeyJ','KeyK','KeyI','KeyB','Digit0','Equal','Minus']);
let bindings={...defaults,...window.STUDIO_DIALOGUE_SHORTCUTS},stepping=false,composing=false;
const names={ArrowUp:'↑',ArrowDown:'↓',ArrowLeft:'←',ArrowRight:'→',PageUp:'Page Up',PageDown:'Page Down',Equal:'=',Minus:'−',...(isMac?{Mod:'⌘',Alt:'⌥',Shift:'⇧'}:{Mod:'Ctrl'})};
const display=value=>value?value.split('+').map(v=>names[v]||v.replace(/^(Key|Digit)/,'')).join(' + '):'已禁用';
function chord(e){if(e.ctrlKey&&e.metaKey||e.getModifierState?.('AltGraph'))return '';return [e.ctrlKey||e.metaKey?'Mod':'',e.altKey?'Alt':'',e.shiftKey?'Shift':'',e.code].filter(Boolean).join('+');}
function invalid(value){if(!/^(?:Mod\+)?(?:Alt\+)?(?:Shift\+)?(?:Arrow(?:Up|Down|Left|Right)|Key[A-Z]|Digit[0-9]|F(?:[1-9]|1[0-2])|Home|End|PageUp|PageDown|Equal|Minus)$/.test(value)||!value.includes('+'))return '请使用 Ctrl / ⌘、Alt 或 Shift 加方向键、字母、数字等组合。';const parts=value.split('+'),key=parts.at(-1);if((parts.includes('Mod')&&reservedMod.has(key))||key==='F5'||key==='F11'||parts.includes('Alt')&&(['ArrowLeft','ArrowRight','F4'].includes(key)||!parts.includes('Mod')&&key.startsWith('Digit')))return '此组合已用于编辑器、系统或浏览器操作，请换一个。';return '';}
function conflict(value,action,choices=bindings){return value&&(invalid(value)||Object.keys(labels).some(k=>k!==action&&choices[k]===value)&&'上一句和下一句不能使用相同的快捷键。')||'';}
document.addEventListener('compositionstart',()=>composing=true,true);document.addEventListener('compositionend',()=>composing=false,true);window.addEventListener('blur',()=>composing=false);
// Record before global browser-command blockers; settings keystrokes never reach editing actions.
window.addEventListener('keydown',e=>e.target._studioRecordShortcut?.(e),true);
document.addEventListener('keydown',async e=>{
 if(e.defaultPrevented||e.repeat||e.isComposing||e.keyCode===229||composing||stepping||document.querySelector('dialog[open]'))return;
 if(e.target.closest?.('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="combobox"]'))return;
 const value=chord(e),action=Object.keys(labels).find(k=>bindings[k]&&bindings[k]===value);if(!action||typeof window.STUDIO_STEP_DIALOGUE!=='function')return;
 // Claim matching keys while a selection is pending, preventing browser scrolling.
 e.preventDefault();stepping=true;try{await window.STUDIO_STEP_DIALOGUE(action==='previous'?-1:1);}catch(error){window.STUDIO_REPORT_ERROR?.(error);}finally{stepping=false;}
});
const send=async next=>{const r=await fetch('/api/display-settings',{method:'POST',headers:{'X-Studio-Token':window.STUDIO_TOKEN,'Content-Type':'application/json'},body:JSON.stringify({dialogueShortcuts:next})}),data=await window.STUDIO_ANSWER(r);if(!r.ok)throw Error(data.error||'快捷键保存失败。');bindings={...data.dialogueShortcuts};window.STUDIO_DIALOGUE_SHORTCUTS={...bindings};};
/* 设置窗口点一下按键后等待新的组合键；Esc 或移开焦点取消 */
const record=(button,action)=>new Promise((done,fail)=>{
 const text=button.textContent,end=()=>{button.classList.remove('on');delete button._studioRecordShortcut;button.removeEventListener('blur',quit);},quit=()=>{end();button.textContent=text;done(false);};
 button.classList.add('on');button.textContent='按下组合键';button.focus();button.addEventListener('blur',quit);
 button._studioRecordShortcut=e=>{e.stopImmediatePropagation();e.preventDefault();if(e.key==='Escape')return quit();if(e.repeat||e.isComposing||e.keyCode===229||['Control','Meta','Alt','Shift'].includes(e.key))return;const value=chord(e),bad=conflict(value,action);if(bad){window.Desk.toast(bad,'note');return;}end();send({...bindings,[action]:value}).then(()=>done(true),fail);};
});
window.STUDIO_DIALOGUE_KEYS={list:()=>Object.keys(labels).map(id=>({id,label:labels[id],value:bindings[id],text:display(bindings[id])})),record,clear:id=>send({...bindings,[id]:''}),reset:()=>send({...defaults})};
})();
