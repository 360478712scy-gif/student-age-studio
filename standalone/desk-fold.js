/* 收到边上：点抬头外侧的箭头，整扇窗原地淡出，旁边的内容让开；原处留一道细线和竖排的名字，点一下重新展开。哪几扇收着按页面记住。
   窗本身带 data-pane="键"，按钮和标签带 data-fold="键"；真正的排版由各页看着 Desk.fold.is(键) 自己决定 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, state, key: hot, mac } = D, ARROW = { l: 'left', r: 'right', b: 'down' };
// 各栏的宽高只有外框自己用得到。不往下传，收起、换列数、拖边线时就不必把里面几千个元素的样式重算一遍
for (const name of ['--l', '--s', '--list', '--deck', '--list-w', '--deck-h']) try { CSS.registerProperty({ name, syntax: '*', inherits: false }); } catch { /* 旧内核照常往下传 */ }
const is = k => !!state.get('fold', {})[k];
const button = (k, name, side) => `<button type="button" class="fold-x at-${side}" data-fold="${esc(k)}" data-side="${side}" aria-label="收起${esc(name)}" data-tip="收起${esc(name)}">${ico(ARROW[side])}</button>`;
const tab = (k, name, side) => `<button type="button" class="fold-t at-${side}" data-fold="${esc(k)}" data-side="${side}" aria-label="展开${esc(name)}"><span>${esc(name)}</span></button>`;
const pane = k => document.querySelector(`[data-pane="${CSS.escape(k)}"]`), rect = k => { const r = pane(k)?.getBoundingClientRect(); return r && r.width > 40 && r.height > 40 ? r : null; };
const edge = (r, side) => side === 'b' ? { x: r.left + r.width / 2, y: r.bottom } : { x: side === 'r' ? r.right : r.left, y: r.top + r.height * .4 };
const sideOf = k => document.querySelector(`button[data-fold="${CSS.escape(k)}"]`)?.dataset.side || 'l';
/* 照原样留一份：换样子之前垫在（或盖在）原处，换好以后再淡掉，代替会停住画面的整页快照。
   正在演的动作停在这一刻，滚动位置、输入的文字和画布的内容一起带过来。ids 为真时保留编号，按编号写的样式才对得上；这时只能放在原件之后 */
function stay(n, { z = 0, ids = false } = {}) {
  const r = n?.getBoundingClientRect(), w = n?.offsetWidth, h = n?.offsetHeight; if (!(r?.width > 0 && w > 0)) return null;
  const c = n.cloneNode(true), each = x => [x, ...x.querySelectorAll('*')], a = each(n), b = each(c), at = new Map(a.map((x, i) => [x, i])), scale = r.width / w, shade = getComputedStyle(n).boxShadow, moved = [];
  for (const m of n.getAnimations?.({ subtree: true }) || []) { const i = m.effect?.pseudoElement ? undefined : at.get(m.effect?.target); if (!i) continue; const s = getComputedStyle(a[i]); for (const k of ['transform', 'translate', 'scale', 'opacity', 'filter', 'clipPath']) b[i].style[k] = s[k]; b[i].style.transition = 'none'; }
  a.forEach((x, i) => { const y = b[i], tag = x.nodeName; if (!ids) y.removeAttribute('id'); if (x.scrollTop || x.scrollLeft) moved.push([y, x.scrollTop, x.scrollLeft]); if (tag === 'TEXTAREA' || tag === 'SELECT') y.value = x.value; else if (tag === 'IMG') y.decoding = 'sync'; else if (tag === 'CANVAS' && x.width && x.height) y.getContext('2d')?.drawImage(x, 0, 0); });
  c.inert = true; c.setAttribute('aria-hidden', 'true'); c.removeAttribute('data-pane'); Object.assign(c.style, { position: 'fixed', inset: 'auto', left: r.left + 'px', top: r.top + 'px', width: w + 'px', height: h + 'px', maxHeight: 'none', margin: '0', zIndex: String(z), opacity: '1', translate: 'none', scale: 'none', transform: scale === 1 ? 'none' : `scale(${scale})`, transformOrigin: '0 0', boxShadow: shade, animation: 'none', transition: 'none', pointerEvents: 'none' });
  return { node: c, rect: r, scale, width: w, put(where = document.body) { where.append(c); for (const [y, top, left] of moved) { y.scrollTop = top; y.scrollLeft = left; } } };
}
D.stay = stay;
/* 窗变宽变窄：旁边几扇窗的旧样子垫在下面，新的排好以后盖在上面淡入，旧的再淡掉。左边的列表不受影响，不必留 */
const frame = () => new Promise(done => { const late = setTimeout(done, 60); requestAnimationFrame(() => setTimeout(() => { clearTimeout(late); done(); }, 0)); });
async function change(keys, put, tidy) {
  const shut = new Set(keys.map(pane).filter(Boolean)), room = () => [...new Set(keys.flatMap(k => [...(pane(k)?.parentElement?.children || [])]))].filter(n => n.matches('.w,.editor-column') && n.getClientRects().length), root = page();
  const olds = D.calm() || document.hidden || !root ? [] : room().filter(n => !shut.has(n) && !/\.list$/.test(n.dataset.pane || '')).map(n => stay(n, { ids: true })).filter(Boolean); if (!olds.length) { put(); tidy(); dispatchEvent(new Event('resize')); return; }
  const box = document.createElement('div'); box.className = root.className; box.dataset.page = root.dataset.page || ''; box.style.cssText = 'position:static;display:contents;visibility:visible;transition:none'; box.inert = true; document.body.append(box); for (const o of olds) o.put(box); const over = root.style.zIndex; root.style.zIndex = '1';
  await frame(); put(); for (const n of room()) n.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 190, easing: 'ease-out' });
  Promise.allSettled(olds.map(o => o.node.animate([{ opacity: 1 }, { opacity: 1, offset: .45 }, { opacity: 0 }], { duration: 220, easing: 'ease-in', fill: 'both' }).finished)).then(() => { box.remove(); root.style.zIndex = over; });
  await frame(); tidy(); await frame(); dispatchEvent(new Event('resize'));   // 排好版以后再读滚动位置，这时新的一层还没显出来
}
let busy = false; const waiting = [], rolled = new Map(), page = () => document.querySelector('#workshop:not([hidden])') || document.querySelector('.workspace');
/* keys 可以一次给几扇；on 为真是收起。上一次还没做完时先记着，做完接着做 */
async function set(keys, on) {
  keys = [].concat(keys).filter(k => is(k) !== !!on); if (!keys.length) return; if (busy) { waiting.push([keys, on]); return; } busy = true;
  const Fx = window.DeskFx, before = D.roll.take(page()), put = () => {
    const all = { ...state.get('fold', {}) }; for (const k of keys) if (on) all[k] = 1; else delete all[k]; state.set('fold', all); dispatchEvent(new CustomEvent('desk-fold', { detail: { keys, on: !!on } }));
  }, tidy = () => {
    // 窗变宽变窄会让别处的滚动跟着挪：展开后，凡是这期间没有动过的位置都回到收起之前
    if (on) { const after = D.roll.take(page()); for (const k of keys) rolled.set(k, { before, after }); return; }
    const back = {}, now = D.roll.take(page()); for (const k of keys) { const r = rolled.get(k); rolled.delete(k); for (const [n, at] of Object.entries(r?.before || {})) if (String(before[n] || '') === String(r.after[n] || '') && String(now[n] || '') !== String(at)) back[n] = at; } D.roll.put(page(), back, true);
  };
  try {
    await change(keys, put, tidy);
  } finally { busy = false; while (!busy && waiting.length) set(...waiting.shift()); }
}
const seen = () => [...document.querySelectorAll('button[data-fold]')].filter(n => n.getClientRects().length);
/* 全部收起；再按一次，刚才收起的那几扇回来 */
let last = [];
function all() { const now = [...new Set(seen().map(n => n.dataset.fold))], open = now.filter(k => !is(k)); if (open.length) { last = open; return set(open, true); } return set(last.filter(k => now.includes(k)).length ? last : now, false); }
document.addEventListener('click', e => { const b = e.target.closest?.('button[data-fold]'); if (b && !b.disabled) set(b.dataset.fold, !is(b.dataset.fold)); });
document.addEventListener('keydown', e => {
  if (!(mac ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey) || e.altKey || document.querySelector('dialog[open]')) return; const k = e.key.toLowerCase(); if (k !== 'b' && k !== '\\' && k !== '|') return;
  const list = seen(); if (!list.length) return; e.preventDefault(); e.stopPropagation(); if (k !== 'b') return all(); const b = list.find(n => e.shiftKey ? n.dataset.side !== 'l' : n.dataset.side === 'l'); if (b) set(b.dataset.fold, !is(b.dataset.fold));
}, true);
D.fold = { is, set, all, button, tab, hint: [hot('Ctrl+') + '\\', '收起两侧'] };
})();
