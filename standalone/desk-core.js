/* 界面运行时：增量更新、按需加载、图标、小弹层、本机状态。
   页面只管把当前数据写成一段 HTML，morph() 只改动真正变了的节点，正在输入的框不会丢焦点。 */
(() => {
'use strict';
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const $ = (s, root = document) => root.querySelector(s), $$ = (s, root = document) => [...root.querySelectorAll(s)];
const token = () => window.STUDIO_TOKEN || '';

/* ── 图标 ── 32 格线描，方头直角 */
const RING = 'M16 5A11 11 0 1 0 16.01 5';
const GLYPH = {
  home: 'M4.6 15 16 5.4 27.4 15M8 12.6V26.6H24V12.6M13.4 26.6V18.4H18.6V26.6',
  story: 'M16 8.4C12.6 5.8 8.6 5.6 4.6 6.6V24.8C8.6 23.8 12.6 24.2 16 26.8 19.4 24.2 23.4 23.8 27.4 24.8V6.6C23.4 5.6 19.4 5.8 16 8.4ZM16 8.4V26.8',
  people: 'M6 27.4Q6.6 20.6 16 20.6T26 27.4M16 5A5.4 5.4 0 1 0 16.01 5',
  things: 'M6.4 11H25.6L27 27H5ZM11 14.6V9.6A5 5 0 0 1 21 9.6V14.6',
  phone: 'M9 4.6H23V27.4H9ZM13.6 23.4H18.4M9 8.6H23',
  daily: 'M5 8H27V27H5ZM5 13.4H27M11 4.6V10M21 4.6V10M10.6 18.6H14M18 18.6H21.4M10.6 22.8H14',
  love: 'M16 26.4C8 21 4.8 16.8 4.8 12.4 4.8 6.4 12.6 4.8 16 10.4 19.4 4.8 27.2 6.4 27.2 12.4 27.2 16.8 24 21 16 26.4Z',
  play: 'M9.4 10H22.6A6 6 0 0 1 28.4 16.4L27.4 22.6A3.4 3.4 0 0 1 21.4 24L19 20.6H13L10.6 24A3.4 3.4 0 0 1 4.6 22.6L3.6 16.4A6 6 0 0 1 9.4 10ZM11 13.4V17.4M9 15.4H13M20 15.4H20.02M23 15.4H23.02',
  life: 'M7 27.4V5.4H22.4L18.6 10.4 22.4 15.4H7M12 27.4H27',
  assets: 'M9 9H28V24H9ZM23 24V28H4V13H9M9 21 14.4 15.6 19 20.2 22 17.2 28 23.2',
  search: 'M13.8 5.4A8.4 8.4 0 1 0 13.81 5.4M20 20 27 27', plus: 'M16 5.4V26.6M5.4 16H26.6', minus: 'M5.4 16H26.6', x: 'M7.4 7.4 24.6 24.6M24.6 7.4 7.4 24.6', check: 'M5 17 12.4 24.4 27 8.6',
  doc: 'M7 4.6H19.6L25 10V27.4H7ZM19 4.8V10.4H25M11 15.4H21M11 20.6H21', smile: 'M16 4.6A11.4 11.4 0 1 0 16.01 4.6M10.8 19Q16 24.6 21.2 19M12 12.4V13.6M20 12.4V13.6', heart: 'M16 26.4C8 21 4.8 16.8 4.8 12.4 4.8 6.4 12.6 4.8 16 10.4 19.4 4.8 27.2 6.4 27.2 12.4 27.2 16.8 24 21 16 26.4Z',
  grid: 'M5.4 5.4H13.6V13.6H5.4ZM18.4 5.4H26.6V13.6H18.4ZM5.4 18.4H13.6V26.6H5.4ZM18.4 18.4H26.6V26.6H18.4Z', book: 'M6 9Q6 5.4 9.6 5.4H26V26.6H9.6Q6 26.6 6 23ZM6 23Q6 19.6 9.6 19.6H26', shop: 'M5 12.4 7 5.4H25L27 12.4M5 12.4Q7.8 16 10.6 12.4 13.2 16 16 12.4 18.8 16 21.4 12.4 24.2 16 27 12.4M7 15.4V27H25V15.4M13 27V19.6H19V27',
  tool: 'M20.4 5.2A6.4 6.4 0 0 0 13.4 13.6L5 22 10 27 18.4 18.6A6.4 6.4 0 0 0 26.8 11.6L22.6 15.8 17.2 14.8 16.2 9.4Z',
  ring: 'M16 6.4A9.6 9.6 0 1 0 16.01 6.4', save: 'M5 5H21.8L27 10.2V27H5ZM10.6 5V12H19.6V5M10 27V18.6H22V27', undo: 'M6 5V12.6H13.6M6.8 12A10.6 10.6 0 1 1 6 19.6', redo: 'M26 5V12.6H18.4M25.2 12A10.6 10.6 0 1 0 26 19.6',
  trash: 'M4.6 8.6H27.4M12 8.6V4.8H20V8.6M7.8 8.6 9.2 27.4H22.8L24.2 8.6M13.2 13.4V22.6M18.8 13.4V22.6', edit: 'M4.8 27.2 6.6 20.4 21.6 5.4 26.6 10.4 11.6 25.4ZM18 9 23 14', copy: 'M11 11H27.2V27.2H11ZM21 11V4.8H4.8V21H11',
  down: 'M6 11.6 16 21.6 26 11.6', up: 'M6 20.4 16 10.4 26 20.4', left: 'M20.4 6 10.4 16 20.4 26', right: 'M11.6 6 21.6 16 11.6 26', back: 'M27.4 16H5M12.6 8.4 5 16 12.6 23.6', next: 'M4.6 16H27M19.4 8.4 27 16 19.4 23.6',
  play_: 'M8.6 5 26.6 16 8.6 27Z', pause: 'M10.6 5.6V26.4M21.4 5.6V26.4', stop: 'M7.6 7.6H24.4V24.4H7.6Z', prev: 'M23.4 6 11.4 16 23.4 26ZM7.6 6V26', skip: 'M8.6 6 20.6 16 8.6 26ZM24.4 6V26', loop: 'M6 13.4V10H24.4M20.4 5.6 24.8 10 20.4 14.4M26 18.6V22H7.6M11.6 26.4 7.2 22 11.6 17.6',
  gear: 'M16 11.4A4.6 4.6 0 1 0 16.01 11.4M16 4.6V8M16 24V27.4M4.6 16H8M24 16H27.4M7.9 7.9 10.3 10.3M21.7 21.7 24.1 24.1M24.1 7.9 21.7 10.3M10.3 21.7 7.9 24.1', help: RING + 'M12.4 13C12.4 8.4 19.8 8.6 19.6 13C19.5 15.6 16 15.6 16 18.6M16 22.4V22.6', info: RING + 'M16 14.6V22.6M16 10V10.2',
  warn: 'M16 4.8 28.6 27H3.4ZM16 12.8V19M16 22.6V22.8', more: 'M7 16H7.02M16 16H16.02M25 16H25.02', grip: 'M11.5 7.5H11.52M20.5 7.5H20.52M11.5 16H11.52M20.5 16H20.52M11.5 24.5H11.52M20.5 24.5H20.52', eye: 'M3 16Q9 7.4 16 7.4T29 16Q23 24.6 16 24.6T3 16ZM16 12A4 4 0 1 0 16.01 12',
  expand: 'M12 5H5V12M20 5H27V12M12 27H5V20M20 27H27V20', shrink: 'M5 12H12V5M27 12H20V5M5 20H12V27M27 20H20V27', mic: 'M16 4A4 4 0 0 0 12 8V15A4 4 0 0 0 20 15V8A4 4 0 0 0 16 4M7.4 14.8A8.6 8.6 0 0 0 24.6 14.8M16 23.4V28M11 28H21', eyes: 'M6 7V25M12 11V21M18 4V28M24 10V22',
  link: 'M13 19 19 13M14.2 9.2 17.6 5.8A5.8 5.8 0 0 1 26.2 14.4L22.8 17.8M17.8 22.8 14.4 26.2A5.8 5.8 0 0 1 5.8 17.6L9.2 14.2', jump: 'M13 6H6V26H26V19M17 5H27V15M27 5 14 18', image: 'M4 6H28V26H4ZM4 22.4 11.4 15 17 20.6 21 16.6 28 23.6M21 10.4H21.02', music: 'M11 24.4V7L25.4 4.6V21.4M11 24.4A3.6 3.2 0 1 1 11 24.3M25.4 21.4A3.6 3.2 0 1 1 25.4 21.3',
  sun: 'M16 10.4A5.6 5.6 0 1 0 16.01 10.4M16 3.6V6.4M16 25.6V28.4M3.6 16H6.4M25.6 16H28.4M7.2 7.2 9.2 9.2M22.8 22.8 24.8 24.8M24.8 7.2 22.8 9.2M9.2 22.8 7.2 24.8', moon: 'M25.6 19.4A10.8 10.8 0 1 1 12.6 6.4 8.6 8.6 0 0 0 25.6 19.4Z', merge: 'M8 4.6V12A5 5 0 0 0 13 17H19A5 5 0 0 1 24 22V27.4M24 4.6V12A5 5 0 0 1 19 17',
  upload: 'M16 20.6V5.2M9.4 11.6 16 5 22.6 11.6M5 21.6V27H27V21.6', download: 'M16 4.6V20M9.4 13.6 16 20.2 22.6 13.6M5 21.6V27H27V21.6', box: 'M4.6 9H27.4V27H4.6ZM3.4 4.6H28.6V9H3.4ZM12 14.6H20', plug: 'M11 4.6V11M21 4.6V11M7.4 11H24.6V15.4A8.6 8.6 0 0 1 7.4 15.4ZM16 24V28', code: 'M11 8 3.6 16 11 24M21 8 28.4 16 21 24M18.4 5.4 13.6 26.6', refresh: 'M26.4 13.4A10.8 10.8 0 0 0 6.8 11M6.4 4.6V11.4H13.2M5.6 18.6A10.8 10.8 0 0 0 25.2 21M25.6 27.4V20.6H18.8',
  star: 'M16 4.2 19.5 12.2 28.2 13 21.7 18.8 23.6 27.3 16 22.9 8.4 27.3 10.3 18.8 3.8 13 12.5 12.2Z', clock: RING + 'M16 9.4V16.4L20.8 19.4', flag: 'M7 28V5H25L20.6 11.4 25 17.8H7', chat: 'M4.6 6H27.4V22H15L8.6 27.4V22H4.6ZM10 12H22M10 16.4H18', gift: 'M5 13H27V27H5ZM3.6 8.4H28.4V13H3.6ZM16 8.4V27M16 8.4C10 8.4 8.6 3.4 12 3.4 15 3.4 16 8.4 16 8.4 16 8.4 17 3.4 20 3.4 23.4 3.4 22 8.4 16 8.4', steps: 'M4.6 27H11.4V20.6H18.2V14.2H25V7.8', branch: 'M9 4.6V27.4M9 12C9 17 22.6 14 22.6 21M22.6 4.8A3 3 0 1 0 22.61 4.8M22.6 10.8V13', filter: 'M4.6 6.6H27.4L19 16.6V26L13 23V16.6Z', target: RING + 'M16 11A5 5 0 1 0 16.01 11M16 2.6V7M16 25V29.4M2.6 16H7M25 16H29.4', film: 'M4.6 6.6H27.4V25.4H4.6ZM10 6.6V25.4M22 6.6V25.4M4.6 12.8H10M4.6 19.2H10M22 12.8H27.4M22 19.2H27.4', tv: 'M4.6 10H27.4V26.6H4.6ZM11 4.6 16 10 21 4.6', heartbeat: 'M3.6 17H9.4L12.6 9 18 24.4 21.4 17H28.4', dice: 'M6 6H26V26H6ZM11.4 11.4H11.42M20.6 11.4H20.62M11.4 20.6H11.42M20.6 20.6H20.62M16 16H16.02', bolt: 'M18 3.6 7.4 18H15.4L13.4 28.4 24.6 13.4H16.6Z', map: 'M4.6 8 12 5.4 20 8.4 27.4 5.6V24L20 26.6 12 23.6 4.6 26.4ZM12 5.4V23.6M20 8.4V26.6', table: 'M4.4 6H27.6V26H4.4ZM4.4 12.6H27.6M4.4 19.2H27.6M12.4 12.6V26', switch: 'M10.6 9.4H21.4A6.6 6.6 0 0 1 21.4 22.6H10.6A6.6 6.6 0 0 1 10.6 9.4M21.4 13.2A2.8 2.8 0 1 1 21.39 13.2', spark: 'M16 3.6 19 13 28.4 16 19 19 16 28.4 13 19 3.6 16 13 13ZM25.6 4.4V9.2M23.2 6.8H28', clip: 'M21.8 9.4 12 19.2A2.9 2.9 0 0 0 16.1 23.3L26 13.4A5.6 5.6 0 0 0 18.1 5.5L7.8 15.8A8.3 8.3 0 0 0 19.5 27.5L27.4 19.6', folder: 'M4.4 8.4H12.2L15 11.6H27.6V25.2H4.4ZM16 15.2V21.6M12.8 18.4H19.2', lock: 'M6.6 14H25.4V27.2H6.6ZM10.8 14V10A5.2 5.2 0 0 1 21.2 10V14',
};
const ico = (name, cls = '') => `<svg class="ico${cls ? ' ' + cls : ''}" viewBox="0 0 32 32" aria-hidden="true"><path d="${GLYPH[name] || GLYPH.more}"/></svg>`;

/* ── 增量更新 ── */
const keyOf = n => n.nodeType === 1 ? n.getAttribute('data-key') || n.id || null : null;
const composing = new WeakSet();
document.addEventListener('compositionstart', e => composing.add(e.target), true);
document.addEventListener('compositionend', e => composing.delete(e.target), true);
function syncField(a, b) {
  const tag = a.nodeName;
  if (tag === 'INPUT') {
    if (a.type === 'checkbox' || a.type === 'radio') { const on = b.hasAttribute('checked'); if (a.checked !== on) a.checked = on; return; }
    if (a === document.activeElement || a.type === 'file') return;
    const v = b.getAttribute('value') ?? ''; if (a.value !== v) a.value = v;
  } else if (tag === 'TEXTAREA') { if (a !== document.activeElement && a.value !== b.textContent) a.value = b.textContent; }
}
function patchNode(a, b) {
  if (a.nodeType === 3 || a.nodeType === 8) { if (a.nodeValue !== b.nodeValue) a.nodeValue = b.nodeValue; return; }
  if (a.hasAttribute('contenteditable')) return;      // 正在画面上改字
  if (a.nodeName === 'IMG' && a.dataset.from === b.getAttribute('src')) b.setAttribute('src', a.getAttribute('src')), b.setAttribute('data-from', a.dataset.from), a.dataset.next ? b.setAttribute('data-next', a.dataset.next) : b.removeAttribute('data-next');
  for (const { name, value } of [...b.attributes]) if (a.getAttribute(name) !== value) a.setAttribute(name, value);
  for (const { name } of [...a.attributes]) if (!b.hasAttribute(name) && !name.startsWith('data-live') && !(name === 'open' && a.nodeName === 'DETAILS' && !b.dataset.uiOpen)) a.removeAttribute(name);   // 作者展开的说明保持展开
  if (a.hasAttribute('data-keep')) return;           // 里面挂着别的组件，整块不动
  if (a.nodeName !== 'TEXTAREA') patchChildren(a, b);
  syncField(a, b);
  if (a.nodeName === 'SELECT') { const pick = b.querySelector('option[selected]'); const v = pick ? pick.value : a.options[0]?.value; if (v !== undefined && a !== document.activeElement && a.value !== v) a.value = v; }
}
/* 同级节点按 data-key 对应。位置没变的一律不动：节点离开再放回，里面的滚动、焦点和进行到一半的动画都会重来 */
function shift(parent, node, before) {
  if (node.moveBefore && node.isConnected) { try { parent.moveBefore(node, before); return; } catch { /* 旧内核没有原样移动，改用下面的办法 */ } }
  const on = node.contains(document.activeElement) ? document.activeElement : null, at = on && 'selectionStart' in on ? [on.selectionStart, on.selectionEnd] : null, rolled = [node, ...node.querySelectorAll('*')].filter(n => n.scrollTop || n.scrollLeft).map(n => [n, n.scrollTop, n.scrollLeft]);
  parent.insertBefore(node, before); for (const [n, y, x] of rolled) { n.scrollTop = y; n.scrollLeft = x; }
  if (on) { on.focus({ preventScroll: true }); if (at?.[0] != null) try { on.setSelectionRange(...at); } catch { /* 数字框没有光标位置 */ } }
}
/* 两边从某一处开始对不上时，先排好谁留在原位（最长的一串次序不变的节点）、谁要移动、谁不再需要 */
function arrange(a, b) {
  const nth = c => n => { const k = keyOf(n); if (k === null) return null; const i = (c.get(k) || 0) + 1; c.set(k, i); return i > 1 ? k + '\u0000' + i : k; }, was = nth(new Map()), is = nth(new Map()), old = new Map(), pos = new Map(), want = new Map(), line = [];
  for (let n = a; n; n = n.nextSibling) { const k = was(n); if (k !== null) { old.set(k, n); pos.set(n, pos.size); } }
  for (let n = b; n; n = n.nextSibling) { const k = is(n), o = k === null ? null : old.get(k); if (o && o.nodeName === n.nodeName) { want.set(n, o); line.push(o); } }
  const tails = [], prev = new Map(); for (const o of line) { const p = pos.get(o); let lo = 0, hi = tails.length; while (lo < hi) { const m = lo + hi >> 1; pos.get(tails[m]) < p ? lo = m + 1 : hi = m; } prev.set(o, tails[lo - 1]); tails[lo] = o; }
  const stay = new Set(); for (let o = tails.at(-1); o; o = prev.get(o)) stay.add(o); return { want, kept: new Set(line), stay };
}
function patchChildren(from, to) {
  let a = from.firstChild, plan = null; const step = () => { const n = a; a = a.nextSibling; return n; };
  for (let b = to.firstChild, nextB; b; b = nextB) {
    nextB = b.nextSibling; const key = keyOf(b); if (!plan && a && keyOf(a) !== key) plan = arrange(a, b);
    if (plan) {
      const o = plan.want.get(b);
      if (o && a !== o) { if (!plan.stay.has(o)) { shift(from, o, a); patchNode(o, b); continue; } while (a !== o) { const n = step(); if (!plan.kept.has(n)) n.remove(); } }
      if (key === null) while (a && keyOf(a) !== null && !plan.stay.has(a)) { const n = step(); if (!plan.kept.has(n)) n.remove(); }
      if (key !== null && !o) { from.insertBefore(b, a); continue; }
    }
    if (a && a.nodeType === b.nodeType && a.nodeName === b.nodeName && keyOf(a) === key) { patchNode(step(), b); continue; }
    from.insertBefore(b, a);
  }
  while (a) step().remove();
}
const stage = document.createElement('template');
function morph(host, html) { stage.innerHTML = html; patchChildren(host, stage.content); stage.innerHTML = ''; }
/* ── 长列表 ── 只画看得见的几行，上下各留一点余量，滚动时一行一行地换：几万项和几十项一样快。
   列表本身就是滚动的网格，每行等高，行高写在样式的 grid-auto-rows 里；没画出来的行由首尾两块看不见的格子占住，滚动条始终准确。
   set(各项, 一项的写法, { blank 空列表的写法, show 要露出来的第几项, top 回到开头 })；内容没换、只是样子变了时再叫一次 set 即可 */
const EXTRA = 3;
function feed(list) {
  let items = [], cell = null, cols = 1, step = 60, gap = 0, pad = 0, view = 0, wide = 0, from = 0, to = 0, job = 0; list.style.overflowAnchor = 'none';
  const measure = () => { const s = getComputedStyle(list); pad = parseFloat(s.paddingTop) || 0; gap = parseFloat(s.rowGap) || 0; cols = Math.max(1, s.gridTemplateColumns.split(' ').length); step = (parseFloat(s.gridAutoRows) || 60) + gap; view = list.clientHeight; wide = list.clientWidth; };
  const rows = () => Math.ceil(items.length / cols), html = (a, b) => items.slice(a, b).map(cell).join(''), ends = c => `<i class="feed-a" data-key=" a"></i>${c}<i class="feed-z" data-key=" z"></i>`;
  const hold = () => { const a = from / cols * step, z = (rows() - Math.ceil(to / cols)) * step - gap, h = list.firstElementChild, t = list.lastElementChild; h.style.display = a ? '' : 'none'; list.style.gridTemplateRows = a ? a - gap + 'px' : ''; t.style.display = z > 0 ? '' : 'none'; t.style.height = Math.max(0, z) + 'px'; };
  const span = (top, more) => { const a = Math.max(0, Math.floor((top - pad) / step) - more), b = Math.min(rows(), Math.ceil((top - pad + view) / step) + more); return [Math.min(a, b) * cols, Math.min(items.length, b * cols)]; };
  const put = (code, before) => { stage.innerHTML = code; before ? list.firstElementChild.after(stage.content) : list.lastElementChild.before(stage.content); };
  const run = () => {
    job = 0; if (!cell || !list.isConnected || !items.length) return; const top = list.scrollTop, [n0, n1] = span(top, 1); if (n0 >= from && n1 <= to) return; const [a, b] = span(top, EXTRA);
    if (a >= to || b <= from) { list.innerHTML = ends(html(a, b)); from = a; to = b; return hold(); }
    // 先接上缺的，再收走已经滚远的
    if (b > to) { put(html(to, b), false); to = b; } if (a < from) { put(html(a, from), true); from = a; }
    const [k0, k1] = span(top, EXTRA * 2); while (from < k0) { list.firstElementChild.nextElementSibling.remove(); from++; } while (to > k1) { list.lastElementChild.previousElementSibling.remove(); to--; } hold();
  }, go = () => { job ||= requestAnimationFrame(run); };
  const bare = () => { from = to = 0; list.style.gridTemplateRows = ''; delete list.dataset.feed; };
  list.addEventListener('scroll', go, { passive: true });
  new ResizeObserver(() => { if (!cell || !items.length || list.clientHeight === view && list.clientWidth === wide) return; const was = cols; measure(); if (cols !== was) { [from, to] = span(list.scrollTop, 1); morph(list, ends(html(from, to))); hold(); } go(); }).observe(list);
  return {
    set(next, write, { blank = '', show = -1, top = false } = {}) {
      items = next; cell = write; if (!items.length) { bare(); morph(list, blank); return; }
      list.dataset.feed = ''; measure(); const most = Math.max(0, rows() * step - gap + pad * 2 - view), at = show >= 0 ? Math.min(most, Math.max(0, pad + Math.floor(show / cols) * step - (view - step) / 2)) : top ? 0 : Math.min(list.scrollTop, most);
      [from, to] = span(at, 1); morph(list, ends(html(from, to))); hold(); if (Math.abs(list.scrollTop - at) > 1) list.scrollTop = at; go();
    }, stop() { cell = null; items = []; bare(); }, get shown() { return [from, to]; },
  };
}

/* ── 不打断 ── 保存、换页、收起面板都不许动作者正在看的位置和正在写的字 */
/* 正在输入的框：把没登记的内容记下，焦点和光标留在原处；拼音没选完字时不碰 */
const entry = new WeakMap(), noted = e => { if (e.target && 'value' in e.target) entry.set(e.target, e.target.value); };
document.addEventListener('focusin', noted, true); document.addEventListener('change', noted, true);
/* 列表末尾的空行。写好还没有按回车的内容，在保存、换页、换一条之前交给所在的页面收下（studio-take） */
const BLANK = '[data-say],[data-newopt],[data-nd-say],[data-newch],[data-newsay],[data-remark],[data-board=new]', unused = n => !!n?.matches?.(BLANK) && !n.value;
/* 收下时要告诉作者的话由页面放进 detail.say：保存时接在“已保存”后面，其他时候直接显示 */
const commit = held => { const say = [], a = document.activeElement; if (a && entry.has(a) && entry.get(a) !== a.value && !composing.has(a)) a.dispatchEvent(new Event('change', { bubbles: true })); for (const n of document.querySelectorAll(BLANK)) if (n.value.trim() && !composing.has(n)) n.dispatchEvent(new CustomEvent('studio-take', { bubbles: true, detail: { say } })); if (!held) for (const s of say) toast(s); return say; };
/* 一块界面里各处滚动到哪儿：按位置的名字记，内容重画过也能对上。only 限定只放回哪几处 */
const seatName = (n, top) => { const out = []; for (let x = n; x && x !== top; x = x.parentElement) out.unshift(x.id || x.getAttribute('data-key') || x.getAttribute('data-pane') || [...x.classList].filter(c => c !== 'on' && c !== 'w').slice(0, 2).join('.') || x.nodeName); return out.join('>'); };
/* 滚动时就记下位置，离开一页时直接取用，不必为读位置把整页重新排版 */
const rolled = new WeakMap();
document.addEventListener('scroll', e => { const n = e.target; if (n.nodeType === 1) rolled.set(n, [n.scrollTop, n.scrollLeft]); }, { capture: true, passive: true });
const roll = {
  of: n => n && rolled.get(n)?.[0] || 0,
  take(top) { const out = {}; if (top) for (const n of [top, ...top.querySelectorAll('*')]) if (n.scrollTop || n.scrollLeft) out[seatName(n, top)] = [n.scrollTop, n.scrollLeft]; return out; },
  /* 同上，但只取滚动时记下的位置。内容刚改过、还没排版时与实际可能不同，只用于离开一页的时候 */
  recall(top) { const out = {}; if (top) for (const n of [top, ...top.querySelectorAll('*')]) { const at = rolled.get(n); if (at?.[0] || at?.[1]) out[seatName(n, top)] = at; } return out; },
  /* wait：内容还在陆续到达时，继续对到位为止；作者自己一动就停手 */
  put(top, kept, wait = false) {
    const set = () => { const left = new Set(Object.keys(kept || {})); if (!top || !left.size) return true; for (const n of [top, ...top.querySelectorAll('*')]) { const k = seatName(n, top); if (!left.has(k)) continue; n.scrollTop = kept[k][0]; n.scrollLeft = kept[k][1]; if (Math.abs(n.scrollTop - kept[k][0]) < 2) left.delete(k); if (!left.size) break; } return !left.size; };
    if (set() || !wait) return; const acts = ['wheel', 'pointerdown', 'keydown', 'touchstart'], end = () => { seen.disconnect(); clearTimeout(timer); for (const a of acts) removeEventListener(a, end, true); }, seen = new MutationObserver(() => { if (set()) end(); }), timer = setTimeout(end, 4000);
    seen.observe(top, { childList: true, subtree: true }); for (const a of acts) addEventListener(a, end, { capture: true, passive: true });
  },
};

/* ── 与本机服务通信 ── */
async function api(path, data) {
  const r = await fetch('/api/' + path.replace(/^\/?(api\/)?/, ''), { method: data === undefined ? 'GET' : 'POST', headers: { 'X-Studio-Token': token(), ...(data === undefined ? {} : { 'Content-Type': 'application/json' }) }, body: data === undefined ? undefined : JSON.stringify(data) });
  const v = await window.STUDIO_ANSWER(r);
  if (v.code === 'save_warnings' && window.STUDIO_SAVE_REVIEW) return window.STUDIO_SAVE_REVIEW.retry(v, path, data, (p, d) => api(p, d));
  if (!r.ok || v.error) throw Object.assign(Error(v.error || '操作未完成'), { code: v.code, status: r.status });
  return v;
}
const fail = e => (window.STUDIO_REPORT_ERROR || (x => { console.error(x); window.STUDIO_KEEP(x); toast(window.STUDIO_WORDS(x), 'error'); }))(e);
const toast = (text, kind = '') => window.STUDIO_TOAST ? window.STUDIO_TOAST(text, kind) : undefined;
const asset = (path, small = true) => '/api/assets?' + new URLSearchParams({ projectId: window.STUDIO_CURRENT_PROJECT?.() || '', path: path || '', ...(small ? { thumbnail: small === 'face' ? 'face' : '1' } : {}), token: token() });

/* ── 本机状态 ── 端口每次启动都会变，localStorage 留不住，所以存在用户目录里 */
const stateData = window.STUDIO_DESK_STATE && typeof window.STUDIO_DESK_STATE === 'object' ? window.STUDIO_DESK_STATE : {};
let statePending = {}, stateTimer = 0;
const state = {
  get: (k, d) => Object.hasOwn(stateData, k) ? stateData[k] : d,
  set(k, v) { if (JSON.stringify(stateData[k]) === JSON.stringify(v)) return; stateData[k] = v; statePending[k] = v; clearTimeout(stateTimer); stateTimer = setTimeout(state.flush, 500); },
  async flush() { clearTimeout(stateTimer); if (!Object.keys(statePending).length) return; const send = statePending; statePending = {}; try { await api('desk-state', { set: send }); } catch { statePending = { ...send, ...statePending }; } },
};
addEventListener('pagehide', () => { if (Object.keys(statePending).length) navigator.sendBeacon?.('/api/desk-state?token=' + encodeURIComponent(token()), new Blob([JSON.stringify({ set: statePending })], { type: 'application/json' })); });

/* ── 换画面 ── 从眼前这一帧淡到改好的那一帧：位置没变的地方纹丝不动，其余交叉淡入，中间不会空一下。
   上一次还没淡完就接在后面；系统关了动画、窗口在后台、内核不支持时直接换。
   slow 用在换主题这种整屏的变化；morph 返回一块换了大小或位置的内容，它从原来的地方连续变到新的地方；zoom 表示连里面的画面一起缩放 */
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches || state.get('motion', true) === false;
let fade = null, shutAt = -1e9; const wait = ms => new Promise(r => setTimeout(r, ms));
async function swap(change, { slow = false, morph: piece = null, zoom = false } = {}) {
  if (calm() || document.hidden || !document.startViewTransition || document.documentElement.hasAttribute('data-booting')) return change();
  for (;;) { const rest = 175 - (performance.now() - shutAt); if (fade) await fade.finished.catch(() => {}); else if (rest > 0) await wait(rest); else break; }   // 刚关上的窗先淡完
  return new Promise((ok, no) => {
    let ran = false, held = piece?.() || null; const tag = zoom ? 'desk-zoom' : 'desk-morph', name = v => { if (held) held.style.viewTransitionName = v; }, go = () => { if (ran) return; ran = true; try { const v = change(); name(''); held = piece?.() || null; name(tag); ok(v); } catch (e) { no(e); } };
    name(tag); document.documentElement.toggleAttribute('data-slow', slow); const mine = fade = document.startViewTransition(go); mine.ready.catch(() => {}); mine.updateCallbackDone.catch(() => {});
    const late = setTimeout(() => { if (!ran) { go(); mine.skipTransition(); } }, 300); mine.finished.catch(() => {}).then(() => { clearTimeout(late); go(); name(''); if (fade === mine) fade = null; });
  });
}
/* 关上的窗先淡完再拿走。各处照常写 close() 和 remove() */
const away = Element.prototype.remove, shut = HTMLDialogElement.prototype.close;
HTMLDialogElement.prototype.close = function (...a) { if (this.open) shutAt = performance.now(); return shut.apply(this, a); };
HTMLDialogElement.prototype.remove = function () { if (!this.isConnected || this.open || this.inert || calm() || !CSS.supports('transition-behavior', 'allow-discrete')) return away.call(this); this.inert = true; setTimeout(() => away.call(this), 190); };

/* ── 按需加载 ── 打开哪一页才取哪一页的脚本和样式 */
const packs = window.STUDIO_PACKS || {}, loading = new Map();
/* 读不到时再问一次，分清是服务已经断开还是缺少文件；是哪个文件写进错误日志 */
function addScript(src) { return new Promise((ok, no) => { const s = document.createElement('script'); s.src = src; s.async = false; s.onload = ok; s.onerror = () => { window.STUDIO_KEEP('Failed to load ' + src); fetch(src).then(r => no(Error(r.ok ? '页面文件读取失败，请重试。' : '页面文件缺失，请重新安装或更新编辑器。')), no); }; document.head.append(s); }); }
function need(name) {
  if (loading.has(name)) return loading.get(name);
  const pack = packs[name];
  const task = !pack ? Promise.resolve() : (async () => {
    for (const other of pack.needs || []) await need(other);
    const tag = '?v=' + encodeURIComponent(window.STUDIO_BUILD || '');
    await Promise.all([...(pack.css ? [new Promise(ok => { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/pack/' + name + '.css' + tag; l.onload = l.onerror = ok; document.head.append(l); })] : []), ...(pack.js ? [addScript('/pack/' + name + '.js' + tag)] : [])]);
  })();
  loading.set(name, task); task.catch(() => loading.delete(name));
  return task;
}

/* ── 小弹层 ── 从哪儿点的就从哪儿展开；点外面、按 Esc 都收 */
let popNow = null;
function closePop(value) { const p = popNow; if (!p) return; popNow = null; if (calm()) p.node.remove(); else { p.node.inert = true; p.node.classList.add('out'); setTimeout(() => p.node.remove(), 110); } removeEventListener('pointerdown', p.outside, true); removeEventListener('keydown', p.keys, true); removeEventListener('resize', p.drop); p.done(value); const back = n => { if (n && document.activeElement === document.body) n.focus({ preventScroll: true }); }; if (p.seat?.isConnected) back(p.seat);
  // 选完以后原来的按钮可能随内容一起换新，焦点落到同一位置的新按钮上
  const d = p.seat?.dataset, same = d && ['do', 'at', 'i', 'k', 'id', 'field'].filter(k => d[k] !== undefined).map(k => `[data-${k}="${CSS.escape(d[k])}"]`).join(''); if (same) setTimeout(() => { if (!p.seat.isConnected) back(document.querySelector(same)); }, 140); }
/* 带立体效果的窗口里，fixed 以窗口为准而不是屏幕：先量出这一处的原点，摆放时减去 */
function origin(host) { const p = document.createElement('i'); p.style.cssText = 'position:fixed;inset:0 auto auto 0;width:0;height:0;margin:0;border:0;padding:0;transform:none;visibility:hidden'; host.append(p); const r = p.getBoundingClientRect(); p.remove(); return [r.left, r.top]; }
function place(node, at, { side = 'bottom', gap = 6 } = {}) {
  const r = at instanceof Element ? at.getBoundingClientRect() : { left: at.x, right: at.x, top: at.y, bottom: at.y, width: 0, height: 0 }, w = node.offsetWidth, h = node.offsetHeight, m = 8;
  let x = side === 'right' ? r.right + gap : side === 'left' ? r.left - gap - w : r.left, y = side === 'bottom' ? r.bottom + gap : side === 'top' ? r.top - gap - h : r.top;
  if (side === 'bottom' && y + h > innerHeight - m && r.top - gap - h > m) y = r.top - gap - h;
  if (side === 'right' && x + w > innerWidth - m && r.left - gap - w > m) x = r.left - gap - w;
  x = Math.round(Math.max(m, Math.min(x, innerWidth - w - m))); y = Math.round(Math.max(m, Math.min(y, innerHeight - h - m)));
  const [ox, oy] = origin(node.parentNode); node.style.left = x - ox + 'px'; node.style.top = y - oy + 'px'; return y;
}
/* 再点一次打开它的按钮就是关上：按下时已经收起，随后的那次点击不能又把它打开 */
let press = null; addEventListener('pointerdown', e => { const n = e.button === 0 && e.target.closest?.('button,[role=button],[data-do],[data-key]'); press = n ? { n, r: n.getBoundingClientRect(), t: performance.now() } : null; }, true);
function swallow(own) { const f = e => { removeEventListener('click', f, true); if (own(e)) { e.preventDefault(); e.stopImmediatePropagation(); } }; addEventListener('click', f, true); setTimeout(() => removeEventListener('click', f, true), 700); }
function pop(at, html, { cls = '', side, setup, width } = {}) {
  closePop();
  return new Promise(done => {
    const node = document.createElement('div'); node.className = 'desk-pop ' + cls; if (width) node.style.width = typeof width === 'number' ? width + 'px' : width; node.innerHTML = html;
    // 有弹窗开着时要挂进弹窗所在的顶层，不然会被压在下面
    (at instanceof Element && at.closest('dialog[open]') || [...document.querySelectorAll('dialog[open]')].at(-1) || document.body).append(node);
    // 按坐标打开的（时间线上的点、画布上的节点），认刚才按下的那一个；它随内容重画过也按位置认得
    const from = !(at instanceof Element) && press && performance.now() - press.t < 900 ? press : null, own = e => at instanceof Element ? at.contains(e.target) : !!from && (from.n.contains(e.target) || e.clientX >= from.r.left && e.clientX <= from.r.right && e.clientY >= from.r.top && e.clientY <= from.r.bottom);
    const p = popNow = { node, done, seat: document.activeElement, outside: e => { if (node.contains(e.target)) return; if (own(e) && e.button === 0) swallow(own); closePop(); }, keys: e => { if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); closePop(); } }, drop: () => closePop() };
    const top = place(node, at, { side }); if (node.scrollHeight > node.clientHeight + 1) node.classList.add('long'); if (at instanceof Element && top < at.getBoundingClientRect().top) node.dataset.side = 'top'; window.DeskSound?.play('drop');
    addEventListener('pointerdown', p.outside, true); addEventListener('keydown', p.keys, true); addEventListener('resize', p.drop);
    setup?.(node, closePop);
  });
}
/* 菜单：[{label, icon, note, on, danger, disabled, run}]，'-' 是分隔线 */
function menu(at, items, opt = {}) {
  const list = items.filter(Boolean);
  const beads = list.some(it => it.icon && !it.tag); let n = 0;   // 有图标的菜单串成一根线，图标是线上的圆钮
  return pop(at, `<div class="desk-menu${beads ? ' beads' : ''}" role="menu"><i class="cursor"></i>${list.map((it, i) => it === '-' ? '<hr>' : it.head ? `<div class="desk-menu-head">${esc(it.head)}</div>` : `<button role="menuitem" data-i="${i}" style="--n:${Math.min(n++, 12)}" class="${it.danger ? 'danger' : ''}${it.on ? ' on' : ''}" ${it.disabled ? 'disabled' : ''}>${it.tag ? `<em>${esc(it.tag)}</em>` : beads ? `<i class="bead">${it.icon ? ico(it.icon) : ''}</i>` : ''}<span>${esc(it.label)}</span>${it.note ? `<small>${esc(it.note)}</small>` : ''}</button>`).join('')}</div>`, { ...opt, cls: 'menu ' + (opt.cls || ''), setup(node, close) {
    glide(node.firstElementChild, 'button:not(:disabled)');
    const buttons = [...node.querySelectorAll('button:not(:disabled)')]; buttons[0]?.focus({ preventScroll: true });
    node.onclick = e => { const b = e.target.closest('[data-i]'); if (!b || b.disabled) return; const it = list[+b.dataset.i]; close(it); Promise.resolve().then(() => it.run?.()).catch(fail); };
    node.onkeydown = e => { const i = buttons.indexOf(document.activeElement); if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); buttons.at((i + (e.key === 'ArrowDown' ? 1 : -1)) % buttons.length)?.focus(); } };
  } });
}
/* 光标 ── 琥珀色的一条，比窗宽出一截，指到哪一行就滑到哪一行。hover 为假时只跟着选中的那一行走 */
function glide(host, rows, { hover = true, list = host } = {}) {
  const bar = host.querySelector(':scope>.cursor') || host.appendChild(Object.assign(document.createElement('i'), { className: 'cursor' })); let on = null;
  const go = row => { on?.removeAttribute('data-live-at'); on = row; bar.toggleAttribute('data-on', !!row); if (!row) return; row.setAttribute('data-live-at', ''); const top = row.offsetTop - (list === host ? 0 : list.scrollTop); bar.toggleAttribute('data-halt', row.classList.contains('danger')); bar.style.height = row.offsetHeight + 'px'; bar.style.transform = `translateY(${top}px)`; };
  if (hover) { host.addEventListener('pointermove', e => { const r = e.target.closest?.(rows); if (r && r !== on) go(r); }); host.addEventListener('pointerleave', () => go(host.contains(document.activeElement) && document.documentElement.dataset.input === 'keys' ? document.activeElement.closest(rows) : null)); host.addEventListener('focusin', e => { if (document.documentElement.dataset.input === 'keys') go(e.target.closest(rows)); }); return go; }
  const follow = () => go(list.querySelector('.on')); new MutationObserver(follow).observe(list, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] }); list.addEventListener('scroll', follow, { passive: true }); follow(); return follow;
}
/* 大窗口 ── 左右两块玻璃朝着人微微围拢：左边是名称和分组，右边是抬头、内容和底栏；没有分组时就是一整块。
   各处照旧写“抬头、分组、内容、底栏”四段，打开时在这里装配；整窗重画以后要再叫一次 */
const watched = new WeakSet();
function dress(d) {
  if (!d.classList.contains('fw')) return; const box = d.querySelector(':scope>form>.w-hd') ? d.querySelector(':scope>form') : d, hd = box.querySelector(':scope>.w-hd'); if (!hd) return; const nav = box.querySelector(':scope>.pick-groups,:scope>[data-events],:scope>.pb-side,:scope>.mg-l'), rest = [...box.children].filter(n => n !== nav), right = document.createElement('div'); right.className = 'pane deck-r';
  for (const n of [...rest, nav]) n?.classList.remove('pane'); const mid = rest.filter(n => n !== hd && !n.matches('.w-ft')); if (mid.length > 1) { const m = document.createElement('div'); m.className = 'deck-m'; mid[0].before(m); m.append(...mid); rest.splice(rest.indexOf(mid[0]), mid.length, m); }
  right.append(...rest); if (!right.querySelector(':scope>.w-ft')) right.insertAdjacentHTML('beforeend', `<footer class="w-ft deck-f"><span class="sp"></span>${d.querySelector('.pick-find') ? '<span class="desk-key"><kbd>回车</kbd>选择首项</span>' : ''}<span class="desk-key"><kbd>Esc</kbd>关闭</span></footer>`);
  if (nav) { const left = document.createElement('div'), h = hd.querySelector('h2'); left.className = 'pane deck-l'; left.innerHTML = '<header class="w-hd"></header>'; if (h) left.firstElementChild.append(h.cloneNode(true)); left.append(nav); box.append(left); if (nav.matches('.pick-groups')) glide(left, 'button', { hover: false, list: nav }); }
  box.append(right); d.dataset.deck = nav ? 'two' : 'one'; if (d.open) lean();
  // 内容整窗重写时（素材库换来源就是这样）在画出来之前重新装配
  if (!watched.has(d)) { watched.add(d); new MutationObserver(() => { if (d.open) dress(d); }).observe(d, { childList: true }); }
}
/* 视差 ── 玻璃随鼠标轻轻漂移，左右两块的幅度不同。只在大窗口开着、鼠标在动的时候算 */
let leanX = 0, leanY = 0, goX = 0, goY = 0, leaning = 0;
for (const name of ['--mx', '--my']) try { CSS.registerProperty({ name, syntax: '<number>', inherits: false, initialValue: '0' }); } catch { /* 旧内核没有登记这一步，效果一样 */ }
const slabs = () => document.querySelectorAll('dialog.fw[open]>.pane');
const lean = () => { leaning ||= requestAnimationFrame(function step() { leanX += (goX - leanX) * .16; leanY += (goY - leanY) * .16; const far = Math.abs(goX - leanX) + Math.abs(goY - leanY) > .004, all = slabs(); for (const n of all) { n.style.setProperty('--mx', leanX.toFixed(3)); n.style.setProperty('--my', leanY.toFixed(3)); } leaning = far && all.length ? requestAnimationFrame(step) : 0; }); };
addEventListener('pointermove', e => { if (e.pointerType === 'touch' || !document.querySelector('dialog.fw[open]') || calm()) return; goX = e.clientX / innerWidth * 2 - 1; goY = e.clientY / innerHeight * 2 - 1; lean(); }, { passive: true });
/* 询问窗 ── 一块玻璃，底下两枚圆钮：圈是确定，叉是取消 */
const ring = (v, icon, text, cls = '', attr = 'data-v') => `<button type="${v === 'yes' ? 'submit' : 'button'}" ${attr}="${v}" class="ask-b ${cls}"><i>${ico(icon)}</i><span>${esc(text)}</span></button>`;
function ask({ title, text = '', html = '', yes = '确定', no = '取消', danger = false, third = null, input = null, collect = null, safe = false }) {
  return new Promise(done => {
    const d = document.createElement('dialog'); d.className = 'desk-ask'; d.setAttribute('aria-label', title);
    d.innerHTML = `<form method="dialog"><h2>${esc(title)}</h2>${text ? `<p>${esc(text)}</p>` : ''}${html}${input ? `<input name="v" value="${esc(input.value || '')}" placeholder="${esc(input.placeholder || '')}" maxlength="${input.max || 200}">` : ''}<footer>${ring('yes', danger ? 'check' : 'ring', yes, danger ? 'danger-button' : '')}${third ? ring('third', 'minus', third) : ''}${ring('no', 'x', no)}</footer></form>`;
    const end = v => { d.close(); d.remove(); done(v); };
    d.onclick = e => { const b = e.target.closest('[data-v]'); if (b && b.type === 'button') end(b.dataset.v === 'third' ? 'third' : false); };
    d.querySelector('form').onsubmit = e => { e.preventDefault(); const f = d.querySelector('input[name=v]'); end(collect ? collect(e.target) : f ? f.value : true); };
    d.oncancel = e => { e.preventDefault(); end(false); }; d.addEventListener('keydown', e => e.stopPropagation());
    document.body.append(d); d.showModal(); (d.querySelector('input[name=v]') || d.querySelector(safe ? '[data-v=no]' : '[data-v=yes]')).focus(); d.querySelector('input[name=v]')?.select();
  });
}
/* 一般窗口 ── 抬头、内容、底栏三块玻璃。buttons：[{label, primary, danger, run}]，run 返回 false 时窗口留着；
   返回 { d, body, end, say, lock, done }，done 在关闭后给出 end 的值 */
function win({ title, html = '', cls = '', tools = '', buttons = [], note = '', shut = true }) {
  const d = document.createElement('dialog'); d.className = 'win fw ' + cls; d.setAttribute('aria-label', title); let finish, busy = false; const done = new Promise(r => { finish = r; });
  d.innerHTML = `<header class="pane w-hd"><h2>${esc(title)}</h2><span class="sp"></span>${tools}${shut ? `<button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button>` : ''}</header><div class="pane w-bd">${html}</div>${buttons.length || note ? `<footer class="pane w-ft"><span class="note" role="status">${esc(note)}</span><span class="sp"></span>${buttons.map((b, i) => `<button type="button" data-b="${i}" class="${b.danger ? 'danger-button' : b.primary ? 'primary' : ''}">${b.icon ? ico(b.icon) : ''}${esc(b.label)}</button>`).join('')}</footer>` : ''}`;
  const say = (text, bad = false) => { const n = d.querySelector('.w-ft>.note'); if (n) { n.textContent = text || ''; n.classList.toggle('error', bad); } }, lock = on => { busy = on; for (const b of d.querySelectorAll('.w-ft button,.w-hd [data-x]')) b.disabled = on; };
  const end = v => { if (!d.isConnected) return; d.close(); d.remove(); finish(v); };
  d.addEventListener('click', async e => { if (busy) return; if (e.target.closest('[data-x]')) return end(null); const b = e.target.closest('.w-ft>[data-b]'), it = b && buttons[+b.dataset.b]; if (!it) return; if (!it.run) return end(null); lock(true); try { const v = await it.run(); if (v !== false && d.isConnected) { busy = false; end(v ?? true); } } catch (error) { say(window.STUDIO_TELL(error), true); } finally { if (d.isConnected) lock(false); } });
  d.oncancel = e => { e.preventDefault(); if (!busy) end(null); }; d.addEventListener('keydown', e => e.stopPropagation());
  document.body.append(d); d.showModal(); return { d, body: d.querySelector('.w-bd'), end, say, lock, done };
}
/* 看大图、听声音 ── tools 是抬头里的按钮，点击时把 data-act 交给 run */
function look(src, name, { tools = '', run = null, note = '', audio = false } = {}) {
  const w = win({ title: name, cls: 'look', tools, note, html: audio ? `<audio controls autoplay src="${esc(src)}"></audio>` : `<img src="${esc(src)}" alt="${esc(name)}">` });
  w.d.addEventListener('click', e => { const b = e.target.closest('[data-act]'); if (b) run?.(b.dataset.act, w.end); else if (e.target === w.d) w.end(null); }); w.done.then(() => w.d.querySelector('audio')?.pause()); return w;
}

/* ── 悬停小签 ── data-tip */
let tipNode = null, tipTimer = 0, tipAt = null;   // 小签跟着的那个控件；页面换掉以后控件不在了，小签也要收
const hideTip = () => { clearTimeout(tipTimer); tipNode?.remove(); tipNode = null; };
document.addEventListener('pointerover', e => { const t = e.target.closest?.('[data-tip],.b-add'); if (!t) { if (tipNode && !tipAt?.isConnected) hideTip(); return; } hideTip(); tipAt = t; tipTimer = setTimeout(() => { const said = t.dataset.tip || (parseFloat(getComputedStyle(t).fontSize) ? '' : t.getAttribute('aria-label')); if (!t.isConnected || !said) return; tipNode = document.createElement('div'); tipNode.className = 'desk-tip'; tipNode.textContent = said; ([...document.querySelectorAll('dialog[open]')].at(-1) || document.body).append(tipNode); place(tipNode, t, { side: t.dataset.tipSide || 'bottom' }); }, 380); });
document.addEventListener('pointerout', hideTip); document.addEventListener('keydown', hideTip, true); document.addEventListener('pointerdown', hideTip, true); document.addEventListener('scroll', hideTip, true);

/* 键盘还是鼠标：只有键盘走到的才画焦点框 */
addEventListener('pointerdown', () => { document.documentElement.dataset.input = 'pointer'; }, true);
addEventListener('keydown', e => { if (e.key === 'Tab') document.documentElement.dataset.input = 'keys'; }, true);
/* 滑杆的已填部分 */
const paintRange = el => el.style.setProperty('--at', ((el.value - (el.min || 0)) / ((el.max || 100) - (el.min || 0)) * 100 || 0) + '%');
document.addEventListener('input', e => { if (e.target.type === 'range') paintRange(e.target); }, true);

const matches = (q, ...parts) => window.StudentAgeSearch ? window.StudentAgeSearch.matches(q, ...parts) : parts.join(' ').toLowerCase().includes(String(q).trim().toLowerCase());
const mac = /Mac|iPhone|iPad/.test(navigator.platform), key = s => mac ? s.replace('Ctrl+', '⌘').replace('Shift+', '⇧').replace('Alt+', '⌥') : s;
const debounce = (fn, ms = 150) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
window.Desk = { ring, esc, $, $$, ico, morph, feed, commit, unused, roll, swap, calm, api, fail, toast, asset, state, need, pop, closePop, place, glide, dress, menu, ask, win, look, matches, key, mac, debounce, paintRange, composing, token };
})();
