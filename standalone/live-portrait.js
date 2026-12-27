/* 动态立绘 ── 舞台与预览里的 Live2D 人物按原版的待机方式活动：呼吸、眨眼，头发与衣物随之摆动，表情立即切换。
   数据由后端按人物与服装备好（portrait_motion.py），绘制在单独的线程里（live-portrait-worker.js），这里负责取用、摆放和替换。
   静态图一直在下面：动态画面的第一帧画好之后才盖上去，姿势与它相同，看不出替换。换服装时另备一块画布，画好再换，动作接着原来的往下走。
   数据没有备好、显卡不可用时，仍显示静态图；系统设为减弱动态效果时停在原位。 */
(() => {
'use strict';
const SHARP = 1.2, TALLEST = 2600, SPARE = 3, RETRY = 60000, LOOK = 400, AHEAD = 60, HAIR = 100000, MOTION = 1000;
const units = new Map(), spare = [], counted = [], kept = new Set(), broken = new Map(), calm = matchMedia('(prefers-reduced-motion: reduce)');
let dead = !(typeof Worker === 'function' && typeof DecompressionStream === 'function' && typeof OffscreenCanvas === 'function' && 'transferControlToOffscreen' in HTMLCanvasElement.prototype), worker = null, count = 0, timer = 0;
const twice = run => requestAnimationFrame(() => requestAnimationFrame(run)), art = node => node.firstElementChild, still = node => art(node).querySelector(':scope>img');
/* 只在离开画面时停下；停住时保持当时的姿势，回来后接着动 */
const sight = typeof IntersectionObserver === 'function' ? new IntersectionObserver(list => { for (const e of list) { const u = e.target._unit; if (u) { u.seen = e.isIntersecting; settle(u); } } }) : null;
const sizes = new ResizeObserver(list => { for (const { target: c } of list) { const u = c._unit; if (!u?.node) continue; clearTimeout(u.late); u.late = setTimeout(() => { if (u.node && c.clientWidth) tell(u, { ...pixels(u, c.clientWidth * devicePixelRatio) }); }, 160); } });

function tell(u, change) { const news = {}; for (const [k, v] of Object.entries(change)) if (u.sent[k] !== v) news[k] = u.sent[k] = v; if (Object.keys(news).length) worker.postMessage({ t: 'set', id: u.id, ...news }); }
/* 画布的点数：按屏幕上的实际大小，不超过贴图本身的精细程度 */
function pixels(u, wide) { const w = Math.min(wide, u.full.w * SHARP, TALLEST * u.full.w / u.full.h); return { w: Math.max(2, Math.round(w)), h: Math.max(2, Math.round(w * u.full.h / u.full.w)) }; }
function settle(u) { if (!u.node) return; tell(u, { on: u.seen && !u.covered, still: calm.matches }); }

function start() {
  worker = new Worker('/live-portrait-worker.js?v=' + encodeURIComponent(window.STUDIO_BUILD || '') + (window.STUDIO_LIVE_SOFTWARE ? '&software' : '')); worker.onerror = e => { e.preventDefault?.(); end(); };
  worker.onmessage = ({ data: m }) => { if (m.t === 'dead') return end(); if (m.t === 'count') { counted.splice(0).forEach(f => f(m.list.map(v => ({ ...v, role: units.get(v.id)?.node?.dataset.role })))); return; } const u = units.get(m.id); if (!u) return; if (m.t === 'fail') { broken.set(u.url, Date.now()); drop(u); } else if (m.t === 'shown' && m.seq === u.seq) arrive(u); };
}
/* 这台电脑画不了：全部退回静态图 */
function end() { if (dead) return; dead = true; for (const u of [...units.values()]) leave(u); units.clear(); spare.length = 0; clearInterval(timer); worker?.terminate(); worker = null; }

function take(url) {
  const at = Math.max(0, spare.findIndex(u => u.url === url)); let u = spare.length && (spare[at].url === url || spare.length >= SPARE) ? spare.splice(at, 1)[0] : null; if (u) return u;
  const canvas = document.createElement('canvas'); canvas.className = 'scene-live'; canvas.setAttribute('aria-hidden', 'true'); u = { id: ++count, canvas, sent: {}, seq: 0 }; canvas._unit = u; units.set(u.id, u); const off = canvas.transferControlToOffscreen(); worker.postMessage({ t: 'new', id: u.id, canvas: off }, [off]); return u;
}
/* 从人物身上取下来。画布和显卡里的数据留一会儿，同一个人再登场时马上能用 */
function leave(u) { const { node } = u; clearTimeout(u.late); sight?.unobserve(u.canvas); sizes.unobserve(u.canvas); u.canvas.remove(); u.canvas.style.opacity = ''; u.node = null; if (!node) return; const own = node.live; if (own.now === u) { own.now = null; art(node).classList.remove('moving'); } if (own.next === u) own.next = null; }
function release(u) { if (!u) return; leave(u); if (dead) return; tell(u, { on: false }); spare.push(u); while (spare.length > SPARE) drop(spare.shift()); }
function drop(u) { leave(u); units.delete(u.id); const i = spare.indexOf(u); if (i >= 0) spare.splice(i, 1); worker?.postMessage({ t: 'drop', id: u.id }); }

/* 人物框对应模型里的哪一块。静态图按它自己的服装与学段裁切，动态画面照同一套坐标摆进去 */
function bounds(node) { const S = window.StudentAgeScene, path = still(node)?.dataset.scenePath || node.livePath || ''; return S.portraitFrames.get(S.portraitCacheKey(path)?.key); }
function place(u) {
  const frame = bounds(u.node), [x, y, w, h] = u.view, b = frame?.bounds; if (!b) return false; const part = v => Math.round(v * 1e6) / 1e4 + '%', at = { left: part((x - b[0]) / b[2]), bottom: part((y - b[1]) / b[3]), width: part(w / b[2]), height: part(h / b[3]) };
  for (const k in at) if (u.canvas.style[k] !== at[k]) u.canvas.style[k] = at[k]; return true;
}
function begin(stage, node, role, url, key, motion) {
  if (!worker) start(); const own = node.live, u = take(url), b = bounds(node).bounds, unit = stage.artBox(node, role).width / b[2]; Object.assign(u, { node, url, key, view: motion.view, seen: true, covered: false, full: { w: motion.view[2] * unit, h: motion.view[3] * unit } }); own.next = u; u.quick = kept.has(url); kept.add(url); place(u);
  art(node).append(u.canvas); sight?.observe(u.canvas); sizes.observe(u.canvas); const breath = node.breath && Number(node.breath.currentTime) / 1000 || 0;
  u.sent = { ...pixels(u, u.full.w * stage.unit * (role.scale || 1) * devicePixelRatio), face: role.face, on: true, still: calm.matches, fade: 1 }; worker.postMessage({ t: 'show', id: u.id, seq: ++u.seq, url: new URL(url, document.baseURI).href, from: own.now?.id, time: breath, ...u.sent }); if (!timer) timer = setInterval(look, LOOK);
}
/* 第一帧画好了：先盖上，再等两帧收起下面的那一张 */
function arrive(u) {
  const { node } = u; if (!node || node.live.next !== u) return; const own = node.live, old = own.now; own.now = u; own.next = null; u.canvas.style.opacity = '1';
  twice(() => { if (old) release(old); if (own.now !== u) return; art(node).classList.add('moving'); node.breath?.cancel(); node.breath = null; });
}
/* 登场与退场时由画布自己逐层淡入淡出，外面的透明度就不再变化。数据已经读进内存的人物，等画布画好再出现，不先露出静态图 */
function fade(node, motion) {
  const own = node.live, u = own?.now || own?.next; if (dead || !u || !own.now && !u.quick) return false; own.fading = true; worker.postMessage({ t: 'set', id: u.id, fades: { at: performance.timeOrigin + (motion.began ??= performance.now()), list: motion.frames.map(f => [f.t, f.alpha]) } });
  if (!own.now) { art(node).classList.add('moving'); setTimeout(() => { if (own.next === u) art(node).classList.remove('moving'); }, 400); } return true;
}
/* 被 CG 盖住、所在的页面收起时，画面还在原处，要另外查看 */
function look() {
  for (const u of units.values()) { if (!u.node) continue; if (!u.canvas.isConnected) { release(u); continue; } const layer = u.node.parentElement; u.covered = document.hidden || layer.checkVisibility?.({ opacityProperty: true, visibilityProperty: true }) === false; settle(u); }
  if (![...units.values()].some(u => u.node)) { clearInterval(timer); timer = 0; }
}

/* ── 提前备好 ── 顺着剧情往后看几十句，之后要出场的人有空时逐个读取，登场时立即能动。只要动态的数据，不画静态图；眼前的人物由页面自己读取 */
const name = (doc, role, cloth = role.cloth) => `${window.StudentAgeScene.portraitIdentity(doc, role.id)}-${role.grade}-${cloth}`, dressed = role => role.hair > 0 ? role.hair * HAIR + role.cloth : role.cloth;
const looked = new WeakMap(), wishes = [], idle = window.requestIdleCallback ? f => requestIdleCallback(f, { timeout: 2000 }) : f => setTimeout(() => { const until = performance.now() + 8; f({ timeRemaining: () => until - performance.now() }); }, 60); let planned = 0, asking = false;
function wish(stage, role, cloth, front) { const S = window.StudentAgeScene, key = name(stage.doc, role, cloth); if (S.portraitFrames.get(key)?.motion || wishes.some(w => w.key === key)) return; wishes[front ? 'unshift' : 'push']({ stage, key, tries: 0, ask: { projectId: window.STUDIO_CURRENT_PROJECT?.(), role: role.id, grade: role.grade, cloth, face: MOTION, gender: role.id === 0 ? S.protagonistGender(stage.doc) : 1 } }); if (!asking) ask(); }
async function ask() {
  const S = window.StudentAgeScene; asking = true;
  while (wishes.length && !dead) {
    const w = wishes[0]; let got = null; if (w.stage.disposed || w.ask.projectId !== window.STUDIO_CURRENT_PROJECT?.()) { wishes.splice(wishes.indexOf(w), 1); continue; }
    try { got = await window.Desk.api('portraits', w.ask); } catch { /* 稍后再试，或者留给登场时读取 */ }
    if (got?.frame) S.portraitFrames.set(w.key, got.frame); if (got?.frame?.motion || got && !got.active || ++w.tries > 60) { wishes.splice(wishes.indexOf(w), 1); if (got?.frame?.motion) { if (!worker && !dead) start(); kept.add(source(w.stage, got.frame.motion)); worker?.postMessage({ t: 'keep', url: new URL(source(w.stage, got.frame.motion), document.baseURI).href }); if (!w.stage.disposed && w.stage.state) w.stage.refreshPortraits(); } continue; }
    await new Promise(r => setTimeout(r, 1000));
  }
  asking = false;
}
function plan(stage) {
  if (dead) return; clearTimeout(planned); planned = setTimeout(() => {
    const S = window.StudentAgeScene, R = window.StudentAgeRemoteTalks, { doc, state } = stage; if (dead || stage.disposed || !state?.talkId || !doc?.talks) return; const done = looked.get(doc) || new Set(); looked.set(doc, done); const line = [[state.talkId, state]]; let left = AHEAD;
    const step = pause => {
      try { while (line.length && left > 0 && pause.timeRemaining() > 3) {
        const [id, before] = line.shift(), talk = doc.talks[id]; if (!talk || R?.info?.(doc.talks) && !R.ready(doc.talks, id)) continue; left--;
        for (const route of S.routes(doc, talk, { allBranches: true })) { const next = Number(route.id), row = doc.talks[next]; if (!(next > 0) || done.has(next) || !row || R?.info?.(doc.talks) && !R.ready(doc.talks, next)) continue; done.add(next); const after = S.apply(doc, before, row, stage.options.grade?.() ?? 1, false); for (const role of Object.values(after.roles)) if (role.visible && !S.flatFigure(doc, role)) wish(stage, role, dressed(role)); line.push([next, after]); }
      } } catch { return; }
      if (line.length && left > 0 && !stage.disposed) idle(step);
    }; idle(step);
  }, 900);
}

/* 舞台每次画人物时调用。返回真：由动态画面负责，不再给静态图加呼吸 */
const source = (stage, motion) => stage.options.assetUrl(motion.path) + '&v=' + motion.stamp;
function show(stage, node, role) {
  if (dead) return false; const S = window.StudentAgeScene, { doc } = stage, own = node.live ??= { now: null, next: null }, plain = name(doc, role), full = name(doc, role, dressed(role));
  /* 换了发型的一套另外准备，备好之前先用原来的发型 */
  if (full !== plain && node.classList.contains('live') && !S.portraitFrames.get(full)?.motion) wish(stage, role, dressed(role), true);
  const key = S.portraitFrames.get(full)?.motion ? full : plain, frame = S.portraitFrames.get(key), motion = frame?.motion, picture = still(node), shown = S.portraitCacheKey(picture?.dataset.scenePath)?.key;
  if (own.next && own.next.key !== key) release(own.next);
  if (own.fading && !node.motion) { own.fading = false; for (const u of [own.now, own.next]) if (u) { u.sent.fade = 1; worker.postMessage({ t: 'set', id: u.id, fades: null, fade: 1 }); } }
  /* 模组给这个人换了图片，或者这一套只有图片 */
  if (!node.classList.contains('live') || !S.portraitCandidates(doc, role)[0]?.startsWith('portrait-cache/') || picture && !shown) { release(own.next); release(own.now); return false; }
  if (!motion) { if (own.now && shown === plain && own.now.key !== key) release(own.now); return !!own.now; }
  const url = source(stage, motion);
  if (own.now?.url === url) { release(own.next); place(own.now); tell(own.now, { face: role.face }); return true; }
  if (own.next?.url === url) { place(own.next); tell(own.next, { face: role.face }); return true; }
  if (Date.now() - (broken.get(url) || -RETRY) < RETRY) return !!own.now;
  /* 静态图还没有画好时，动态画面先单独出场 */
  if (!picture && node.livePath !== `portrait-cache/${key}-0.png`) { node.livePath = `portrait-cache/${key}-0.png`; stage.position(node, role, stage.state.reference); }
  if (bounds(node)?.model !== frame.model) return !!own.now;
  release(own.next); begin(stage, node, role, url, key, motion); return true;
}
calm.addEventListener?.('change', () => { for (const u of units.values()) settle(u); });
/* 动态画面只是锦上添花，无论哪里出错，舞台都要照常画出来 */
const safe = (run, other) => (...args) => { try { return run(...args); } catch (error) { console.warn('动态立绘已停用', error); try { end(); } catch { dead = true; } return other; } };
window.StudentAgeLive = { show: safe(show, false), plan: safe(plan), fade: safe(fade, false), count: () => new Promise(done => { if (!worker) return done([]); counted.push(done); worker.postMessage({ t: 'count' }); }), stats: () => ({ dead, units: units.size, shown: [...units.values()].filter(u => u.node?.live.now === u).length, spare: spare.length }) };
})();
