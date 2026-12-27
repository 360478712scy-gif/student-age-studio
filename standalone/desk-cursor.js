/* 鼠标光标：一枚切开的晶石，平时是冰色，指到可点击的地方变成琥珀色。图样取自「浮城」。
   打包样式时，各处的 cursor 都换成 --cur-* 变量（见 web_assets.py），这里只负责把当前主题的图放进变量；图没读到时仍是系统光标 */
(() => {
'use strict';
const D = window.Desk, root = document.documentElement, WORD = { default: 'default', pointer: 'pointer', text: 'text', grab: 'grab', grabbing: 'grabbing', ew: 'ew-resize', ns: 'ns-resize', nwse: 'nwse-resize', nesw: 'nesw-resize', no: 'not-allowed', cross: 'crosshair', help: 'help', progress: 'progress' };
if (!matchMedia('(hover:hover) and (pointer:fine)').matches || !CSS.supports('cursor', 'image-set(url("a.png") 1x) 1 1,auto')) return;
let data = null; const made = {}, blob = b => URL.createObjectURL(new Blob([Uint8Array.from(atob(b), c => c.charCodeAt(0))], { type: 'image/png' }));
const faces = t => made[t] ||= Object.entries(data[t]).map(([n, [x, y, a, b]]) => ['--cur-' + n, `image-set(url("${blob(a)}") 1x,url("${blob(b)}") 2x) ${x} ${y},${WORD[n]}`]);
async function wear() {
  if (D.state.get('cursor', true) === false) { for (const n in WORD) root.style.removeProperty('--cur-' + n); return; }
  data ||= await (await fetch('/desk-cursors.json?v=' + (window.STUDIO_BUILD || ''))).json(); for (const [k, v] of faces(root.dataset.theme === 'day' ? 'day' : 'night')) root.style.setProperty(k, v);
}
const go = () => wear().catch(() => {}); go(); addEventListener('studio-theme-change', go); window.DeskCursor = { refresh: go };
})();
