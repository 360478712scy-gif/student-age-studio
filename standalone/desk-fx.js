/* 光效的前台：窗的碎裂与拼合、保存时的光片、全息像。怎么画在 desk-stage.js，这里只管何时画、画在哪。
   碎片用在这几处：打开和关闭弹窗、收起和展开面板、切换分区、保存。平时换页、选行、打字都不放。
   系统关了动画、没有显卡加速、或在设置里关掉动画时，一概不画，内容直接出现。 */
(() => {
'use strict';
const D = window.Desk, reduce = matchMedia('(prefers-reduced-motion: reduce)');
let send = null, worker = null, inPage = false, dead = false, age = 0, seq = 0, mark = 0;
const ears = new Set(), waits = new Map();
const calm = () => reduce.matches || D.state.get('motion', true) === false;

/* ── 与画面线程通话 ── */
function hear(m) {
  if (m.t === 'pong') { clearTimeout(mark); mark = 0; } else if (m.t === 'lit') { waits.get(m.n)?.(); waits.delete(m.n); } else if (m.t === 'oops') console.warn('画面', m.msg); else if (m.t === 'stuck') { stall(); return; }
  for (const f of [...ears]) f(m);
}
// 后台线程用不了：同一份代码改在页面里跑，画布都重新给一遍
function fallBack(why) {
  if (dead) return; dead = true; console.warn('画面改在页面里画', why || ''); clearTimeout(mark); mark = 0; worker?.terminate(); worker = send = null; age++;
  const s = document.createElement('script'); s.src = '/desk-stage.js?v=' + (window.STUDIO_BUILD || ''); s.onload = () => { for (const f of [...ears]) f({ t: 'again' }); }; document.head.append(s);
}
const stall = () => { if (!inPage && worker && !document.hidden) fallBack('没有新画面'); };
function port() {
  if (send) return send;
  if (!dead && typeof Worker === 'function' && typeof OffscreenCanvas === 'function' && HTMLCanvasElement.prototype.transferControlToOffscreen) try {
    worker = new Worker('/desk-stage.js?v=' + (window.STUDIO_BUILD || '')); worker.onmessage = e => hear(e.data); worker.onerror = e => { e.preventDefault?.(); fallBack(e.message); };
    inPage = false; mark = setTimeout(() => fallBack('没有回应'), 6000); send = (m, x) => worker?.postMessage(m, x || []); send({ t: 'ping' }); return send;
  } catch (e) { worker = null; fallBack(e?.message); }
  if (!window.DeskStageCore) return () => {};
  const run = window.DeskStageCore(m => queueMicrotask(() => hear(m)), f => requestAnimationFrame(f)); inPage = true; send = run; return send;
}
const tell = (m, x) => port()(m, x);
function give(m, c) { const p = port(); if (inPage || !worker) return p({ ...m, canvas: c }); const o = c.transferControlToOffscreen(); p({ ...m, canvas: o }, [o]); }
const listen = f => { ears.add(f); return () => ears.delete(f); };

/* 铺满整屏、盖在最上层、不挡操作的画布。到点自己淡掉，线程停住时也不会留在屏幕上 */
const byes = new WeakMap();
function sheet(t) {
  const c = document.createElement('canvas'); c.width = c.height = 1; c.setAttribute('aria-hidden', 'true'); c.setAttribute('popover', 'manual'); c.className = 'desk-sheet ' + t;
  document.body.append(c); give({ t }, c); return { c, age };
}
const keep = c => { byes.get(c)?.cancel(); byes.delete(c); };
const expire = (c, ms) => { keep(c); byes.set(c, c.animate([{ opacity: 1 }, { opacity: 1, offset: Math.max(0, 1 - 260 / ms) }, { opacity: 0 }], { duration: ms, fill: 'forwards' })); };
const show = c => { keep(c); try { if (c.matches(':popover-open')) c.hidePopover(); c.showPopover(); } catch { c.style.display = 'block'; } };
const hide = c => { try { if (c.matches(':popover-open')) c.hidePopover(); } catch { c.style.display = 'none'; } keep(c); };
const tone = () => ({ light: document.documentElement.dataset.theme === 'day', hoop: document.documentElement.dataset.theme === 'day' ? [236, 146, 24] : [240, 176, 83] });

/* ── 碎裂与光片 ── */
let bits = null, lastBits = 0, due = 0;
listen(m => { if (m.t === 'again') { bits?.c.remove(); bits = null; } if (m.t === 'shards-end' && m.n === lastBits && bits) { clearTimeout(due); hide(bits.c); } });
function draw(m) {
  if (!bits || bits.age !== age || !bits.c.isConnected) { bits?.c.remove(); bits = sheet('shards'); }
  show(bits.c); expire(bits.c, 2200); const n = lastBits = ++seq; clearTimeout(due); due = setTimeout(() => { bits?.c.remove(); bits = null; stall(); }, 2400);
  tell({ ...m, n, w: innerWidth, h: innerHeight, k: Math.min(1.5, devicePixelRatio || 1) });
  return new Promise(r => { waits.set(n, r); setTimeout(() => { waits.delete(n); r(); }, 60); });   // 第一笔画上去就回话，这时再收走窗，中间不会空一下
}
const plain = r => ({ left: r.left, top: r.top, width: r.width, height: r.height, round: !!r.round });
function shatter(rects, from, gain = 1) { if (calm() || broken || !rects.length) return Promise.resolve(); const t = tone(); return draw({ t: 'shatter', gain, rects: rects.map(plain), from, hoop: String(t.hoop), light: t.light }); }
function burst(el) { if (calm() || broken || !el) return; const r = el.getBoundingClientRect(); draw({ t: 'burst', r: { left: r.left, top: r.top, right: r.right, bottom: r.bottom }, hoop: String(tone().hoop) }); }

/* ── 拼合 ── 光从点的地方荡开，晶片飞过来拼成窗 */
let top = null, live = null, broken = false, standing = false;
listen(m => { if (m.t === 'formed' && live?.n === m.n) live.end(); else if (m.t === 'noform') { broken = true; live?.end(); } else if (m.t === 'again') { broken = false; top?.c.remove(); top = null; live = null; } });
const canvas = () => { if (!top || top.age !== age || !top.c.isConnected) { top?.c.remove(); top = sheet('formcanvas'); } return top.c; };
const box = r => [[r.left, r.top], [r.right, r.top], [r.right, r.bottom], [r.left, r.bottom]];
function run(m, c, n) {
  tell({ t: 'form', n, space: true, cell: 74, pace: 1.35, at: 0, thread: null, ...m, ...tone(), w: innerWidth, h: innerHeight, dpr: devicePixelRatio || 1 });
  live = { n, spark: !!m.spark, end(cut) { if (live?.n !== n) return; live = null; if (cut) tell({ t: 'unform' }); hide(c); } };
  expire(c, 3200); setTimeout(() => { if (live?.n === n) { live.end(true); stall(); } }, 4400);
}
function form(rects, from, opt = {}) {
  const joins = live?.spark ? live.n : 0; if (joins) live = null; else live?.end(true);
  if (calm() || broken || !rects.length) return false;
  const c = canvas(), n = ++seq; if (!joins && !standing) show(c); standing = false; run({ panes: rects.map(box), from, joins, ...opt }, c, n); return true;
}
// 点下去的一刻先让光走出去；页面还在读，光照走不误，读好以后 form 接着拼
function spark(from) { if (calm() || broken || live) return; const c = canvas(), n = ++seq; if (!standing) show(c); standing = false; run({ spark: true, panes: [], from }, c, n); }
// 趁空闲把显卡程序编好，第一次点就不用等
function warm() { if (calm() || dead) return; canvas(); tell({ t: 'warm' }); }

/* ── 弹窗 ── 碎片从点的地方聚拢成窗，内容在拼满的一刻淡出来；关的时候整扇碎开。
   各处照常写 showModal() 和 close()，由 ui-controls.js 在开合的那一刻叫到这里。窗由几块玻璃组成时给 .pane */
let tap = null;
addEventListener('pointerdown', e => { tap = { x: e.clientX, y: e.clientY, at: Date.now() }; }, { capture: true, passive: true });
const near = r => tap && Date.now() - tap.at < 900 ? { x: tap.x, y: tap.y } : { x: r.left + r.width / 2, y: r.top + r.height / 2 };
const panes = d => { const p = [...d.querySelectorAll('.pane')].map(e => e.getBoundingClientRect()).filter(r => r.width); return p.length ? p : [d.getBoundingClientRect()]; };
const cellOf = r => Math.max(38, Math.min(62, Math.sqrt(r.width * r.height) / 10));
/* data-form 一直留到关窗：on 时等着淡出来，done 以后不再有任何开场动画，撤掉标记也就不会从头再放一遍 */
function rise(d) {
  if (calm() || broken || document.hidden) return; d.dataset.form = 'on'; const over = () => { if (d.dataset.form === 'on') d.dataset.form = 'done'; };
  requestAnimationFrame(() => { if (!d.open) return; const r = d.getBoundingClientRect(), all = panes(d); if (!all[0].width || !form(all, near(r), { space: false, cell: cellOf(r), pace: 1.35 })) return over(); const a = d.getAnimations({ subtree: true }).filter(x => x.animationName === 'desk-dim'); Promise.allSettled(a.map(x => x.finished)).then(over); });
}
/* 碎片画上第一笔就回话，这时再收走窗，中间不会空一下 */
function fall(d) {
  if (calm() || broken || document.hidden) return null; const r = d.getBoundingClientRect(), all = panes(d); if (!all[0].width) return null; live?.end(true);
  const at = tap && Date.now() - tap.at < 600 && tap.x > r.left - 40 && tap.x < r.right + 40 && tap.y > r.top - 40 && tap.y < r.bottom + 40 ? { x: tap.x, y: tap.y } : { x: r.right - 32, y: r.top + 28 }; return shatter(all, at);
}

/* ── 全息像 ── 画完停在最后一帧，鼠标指上去才接着动；画不出来就放原图 */
function holo(mount, { onColor } = {}) {
  const id = ++seq, off = [], still = calm(); let url, gone = false, live_ = false, c = null, born = -1;
  const img = u => { live_ = false; const i = document.createElement('img'); i.alt = ''; i.src = u || '/icon.png'; mount.replaceChildren(i); mount.dataset.plain = ''; };
  function build() {
    born = age; c = document.createElement('canvas'); c.setAttribute('aria-hidden', 'true'); mount.replaceChildren(c); delete mount.dataset.plain; live_ = true;
    give({ t: 'holo', id, w: mount.clientWidth, h: mount.clientHeight, pale: tone().light, calm: still, lay: 1 }, c);
  }
  const say = (t, o) => { if (live_ && !gone) tell({ t, id, ...o }); };
  off.push(listen(m => {
    if (gone) return; if (m.t === 'again') { build(); const u = url; url = null; api.set(u); return; } if (m.id !== id) return;
    if (m.t === 'color') { onColor?.(m.c); if (/Apple/.test(navigator.vendor || '')) for (const t of [90, 500]) setTimeout(() => { if (!c.isConnected) return; c.style.display = 'none'; void c.offsetWidth; requestAnimationFrame(() => { c.style.display = ''; }); }, t); }   // Safari 要重新挂一下才露面
    else if (m.t === 'plain') img(url); else if (m.t === 'help') { const p = new Image(); p.onerror = () => say('none', { url: m.url }); p.onload = () => createImageBitmap(p).then(b => tell({ t: 'set', id, url: m.url, bmp: b }, inPage ? undefined : [b])).catch(() => say('none', { url: m.url })); p.src = m.url; }
  }));
  build();
  const size = new ResizeObserver(() => { const w = mount.clientWidth, h = mount.clientHeight; if (w && h) say('size', { w, h }); }); size.observe(mount); off.push(() => size.disconnect());
  const at = e => { const r = mount.getBoundingClientRect(); return { x: (e.clientX - r.left) / r.width * mount.clientWidth, y: (e.clientY - r.top) / r.height * mount.clientHeight }; };
  const move = e => { const p = at(e); say('spot', p); say('point', { x: p.x / mount.clientWidth * 2 - 1, y: p.y / mount.clientHeight * 2 - 1 }); }, leave = () => { say('leave'); say('point', { x: 0, y: 0 }); };
  mount.addEventListener('pointermove', move, { passive: true }); mount.addEventListener('pointerleave', leave);
  const recolor = () => { say('tone', { v: tone().light }); }; addEventListener('studio-theme-change', recolor); off.push(() => removeEventListener('studio-theme-change', recolor));
  const api = {
    set(u) { u = u ? new URL(u, location.href).href : ''; if (u === url) return; url = u; if (live_) say('set', { url: u }); else img(u); },
    replay() { say('again'); },
    stop() { if (gone) return; say('hend'); gone = true; off.forEach(f => f()); mount.removeEventListener('pointermove', move); mount.removeEventListener('pointerleave', leave); },
  };
  return api;
}

const idle = f => window.requestIdleCallback ? requestIdleCallback(f, { timeout: 6000 }) : setTimeout(f, 1500);
addEventListener('studio-startup-complete', () => setTimeout(() => idle(warm), 1200), { once: true });
window.DeskFx = { port: { say: tell, give, listen }, calm, get ready() { return !calm() && !broken; }, shatter, burst, form, spark, warm, rise, fall, holo, near };
})();
