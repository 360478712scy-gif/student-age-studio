/* Window layering. Secondary windows (dialogs) are shown as manual popovers instead of true modals: they still
   sit in the browser's top layer with a backdrop, but the page is not made inert, so the corner tools and the
   JSON drawer can be kept above them and stay usable. Browsers without the Popover API keep native modals. */
(()=>{
'use strict';
if(typeof HTMLDialogElement==='undefined'||!HTMLElement.prototype.showPopover)return;
const proto=HTMLDialogElement.prototype,nativeShowModal=proto.showModal,nativeClose=proto.close,stack=[],pinned=[];
function raise(){for(const el of pinned){if(!el.isConnected)continue;try{if(el.matches(':popover-open'))el.hidePopover();void el.getBoundingClientRect();el.showPopover();void el.getBoundingClientRect();}catch{}}}
function layered(d){return d.hasAttribute('data-studio-layered');}
proto.showModal=function(){
 this._studioLeave?.();if(this.open||this.matches(':popover-open'))return;
 window.Desk?.dress?.(this);
 this._studioReturnFocus=document.activeElement;
 // The shield under the window dims the page and swallows clicks meant for it, as a modal backdrop would.
 const shield=document.createElement('div');shield.className='studio-layer-shield'+(this.classList.contains('fw')&&!stack.length?' world':'');const veil=getComputedStyle(this).getPropertyValue('--veil');if(veil)shield.style.setProperty('--veil',veil);shield.setAttribute('popover','manual');shield.setAttribute('aria-hidden','true');
 // Top-layer insertions are applied at the next style update; flushing layout between the two shows keeps
 // the shield strictly below the window (otherwise the two can land in the top layer in the wrong order).
 try{document.body.append(shield);shield.showPopover();void shield.getBoundingClientRect();this.setAttribute('popover','manual');this.setAttribute('data-studio-layered','');this.showPopover();void this.getBoundingClientRect();this.setAttribute('open','');this._studioShield=shield;}
 catch{shield.remove();this.removeAttribute('popover');this.removeAttribute('data-studio-layered');nativeShowModal.call(this);window.DeskSound?.play('window');return void (this.dataset.plain===undefined&&window.DeskFx?.rise(this));}
 stack.push(this);if(this.dataset.plain===undefined){window.DeskSound?.play('window');window.DeskFx?.rise(this);}
 const target=this.querySelector('[autofocus]')||this.querySelector('input:not([type=hidden]):not([disabled]),select:not([disabled]),textarea:not([disabled]),button:not([disabled]),[tabindex]:not([tabindex="-1"])');
 try{(target||this).focus({preventScroll:true});}catch{}
 raise();
 // A pinned drawer (the JSON panel) is shown again by raise() and would cover this menu.
 if(this.classList.contains('uc-popup')){try{if(this.matches(':popover-open'))this.hidePopover();void this.getBoundingClientRect();this.showPopover();void this.getBoundingClientRect();}catch{}}
};
proto.close=function(value){
 if(layered(this)){
  const i=stack.indexOf(this),shield=this._studioShield;if(i>=0)stack.splice(i,1);this._studioShield=null;this.removeAttribute('data-studio-layered');
  // The window stays where it is until the first shards cover it, or until it has faded out; the shield always fades.
  // Opening the window again ends both at once.
  if(this.isConnected&&this.dataset.plain===undefined)window.DeskSound?.play('shut');
  const still=!this.isConnected||this.dataset.plain!==undefined||window.Desk?.calm?.()!==false,burst=still?null:window.DeskFx?.fall(this),timers=[],hide=el=>{try{if(el?.matches(':popover-open'))el.hidePopover();}catch{}};
  const gone=()=>{if(this._studioLeave!==end)return;hide(this);this.removeAttribute('popover');this.removeAttribute('data-burst');delete this.dataset.form;},end=()=>{if(this._studioLeave!==end)return;gone();this._studioLeave=null;timers.forEach(clearTimeout);hide(shield);shield?.remove();};
  this._studioLeave=end;shield?.classList.add('out');if(still)end();else{timers.push(setTimeout(end,200));if(burst){this.setAttribute('data-burst','');burst.then(gone);}}
 }else delete this.dataset.form;
 const result=nativeClose.call(this,value);const focus=this._studioReturnFocus;this._studioReturnFocus=null;if(focus?.isConnected&&!focus.closest('dialog:not([open])'))try{focus.focus({preventScroll:true});}catch{}return result;
};
// Dynamic feature pages may remove an open dialog; do not leave its shield behind.
new MutationObserver(()=>{for(const d of [...stack])if(!d.isConnected)d.close();}).observe(document.body,{childList:true,subtree:true});
// Escape closes the topmost layered window after a cancelable 'cancel' event, exactly like a native modal.
document.addEventListener('keydown',e=>{
 if(e.key!=='Escape'||e.defaultPrevented||e.isComposing||e.keyCode===229)return;
 const top=stack.filter(d=>d.isConnected&&d.open).at(-1);if(!top)return;
 // A pinned drawer owns its search/confirmation Escape; it must not close an unrelated dialog.
 if(pinned.some(el=>el.contains(e.target)))return;
 e.preventDefault();e.stopImmediatePropagation();if(top.dispatchEvent(new Event('cancel',{cancelable:true})))top.close();
},true);
window.addEventListener('keydown',e=>{
 const top=stack.filter(d=>d.isConnected&&d.open).at(-1);if(!top||pinned.some(el=>el.contains(e.target)))return;
 if((e.ctrlKey||e.metaKey)&&!top.classList.contains('uc-popup')){if(e.key.toLowerCase()==='s')e.preventDefault();e.stopImmediatePropagation();return;}
 if(e.key==='Tab'){
  const nodes=[...top.querySelectorAll('button,input,select,textarea,a[href],[tabindex]')].filter(el=>!el.disabled&&el.tabIndex>=0&&el.getClientRects().length);
  const at=nodes.indexOf(document.activeElement);if(!nodes.length){e.preventDefault();top.focus();return;}
  if(at<0||e.shiftKey&&at===0||!e.shiftKey&&at===nodes.length-1){e.preventDefault();nodes[e.shiftKey?nodes.length-1:0].focus();}
 }
},true);
// Clicking the backdrop of a layered window reaches the dialog element itself; nothing behind it.
window.STUDIO_LAYERING={keepOnTop(el){if(!pinned.includes(el))pinned.push(el);try{el.setAttribute('popover','manual');if(!el.matches(':popover-open'))el.showPopover();}catch{}raise();},release(el){const i=pinned.indexOf(el);if(i>=0)pinned.splice(i,1);try{if(el.matches(':popover-open'))el.hidePopover();}catch{}},raise,topmost:()=>stack.filter(d=>d.isConnected&&d.open).at(-1)||null};
})();
/* 选择文件夹：Mac 和 Windows 的壳各有自己的窗口，页面统一走这一个入口。 */
(()=>{
'use strict';
function connectWindowsFolders(){
 if(!window.STUDIO_CHOOSE_ASSET_FOLDER&&window.pywebview?.api?.choose_folder)
  window.STUDIO_CHOOSE_ASSET_FOLDER=kind=>window.pywebview.api.choose_folder(kind);
}
connectWindowsFolders();window.addEventListener('pywebviewready',connectWindowsFolders);
})();
