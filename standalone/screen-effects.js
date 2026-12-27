/* 画面特效 ── TalkCfg.screenEffect，每句最多一条。样子、时间和层次都照原版：公式和数值来自游戏的着色器、预制体与代码。
   长度以 2560×1440 为准，用 --game-ui-scale 换算；时间是秒。 */
(() => {
'use strict';
const entries = [
  { id: 4001, g: '镜头', name: '屏幕抖动', value: .15, label: '持续秒数', min: .01, max: 5, step: .01 },
  { id: 4012, g: '镜头', name: '闪白', value: 1, label: '次数（0 为单次且不抖动）', min: 0, max: 10, step: 1 },
  { id: 4011, g: '镜头', name: '闭眼与睁眼', value: 1, label: '闭合程度（0 为睁开）', min: 0, max: 1, step: .01 },
  { id: 4002, g: '镜头', name: '背景模糊' }, { id: 4009, g: '镜头', name: '旧照片色调' }, { id: 4010, g: '镜头', name: '背景反色' }, { id: 4003, g: '镜头', name: '清除背景效果' },
  { id: 4013, g: '镜头', name: '彩纸飘落' }, { id: 4006, g: '镜头', name: '稍后转场' },
  { id: 4004, g: '展示', name: '展示物品', table: 'ItemCfg / BookCfg', label: '物品或书籍' }, { id: 4018, g: '展示', name: '展示图片', table: 'BgCfg', label: '图片' }, { id: 4014, g: '展示', name: '留言桌面', table: 'ItemCfg / BookCfg', label: '物品或书籍', more: 10501 },
  { id: 4019, g: '插画', name: '小图插画', table: 'CGCfg', label: '插画' }, { id: 4016, g: '插画', name: '漫画', table: 'CGCfg', label: '漫画', more: 1, comic: true }, { id: 4017, g: '插画', name: '收起插画与漫画' },
  { id: 4005, g: '人物', name: '统一表情', face: true, label: '全体人物的表情' },
  { id: 4007, g: '通话', name: '打电话' }, { id: 4008, g: '通话', name: '挂电话' }
];
/* CG 另有自己的入口 */
const PLAYED = new Set([...entries.map(e => e.id), 4015]), known = code => PLAYED.has(Number(code));
const OUT = 'cubic-bezier(.333333,.666667,.666667,1)', BACK = 'cubic-bezier(.333333,1.567193,.666667,1)', out = p => p * (2 - p), u = n => `calc(${n}px * var(--game-ui-scale))`, wait = ms => new Promise(r => setTimeout(r, ms));

function videoCommand(talk) { return Array.isArray(talk?.effect) ? talk.effect.findLast(row => Array.isArray(row) && Number(row[0]) === 1164) || null : null; }
function applyVideoCommand(talk, action, id) {
  if (!talk) return; if (!['play', 'stop', 'remove'].includes(action)) throw Error('视频操作无效。');
  if (action === 'play' && (!Number.isInteger(Number(id)) || Number(id) <= 0)) throw Error('请选择有效视频。');
  if (action === 'remove' && !Array.isArray(talk.effect)) return;
  const rows = (Array.isArray(talk.effect) ? talk.effect : []).filter(row => !Array.isArray(row) || Number(row[0]) !== 1164);
  if (action === 'play') rows.push([1164, 1, Number(id)]); else if (action === 'stop') rows.push([1164, 0]); talk.effect = rows;
}

/* ── 一句之后仍然保留的状态 ── 模糊与色调可以叠加，真正换了背景才清掉；闭眼一直保留到睁开，闪白会把它一起收掉 */
function state(prior, talk, changed) {
  const row = talk.screenEffect || [], code = Number(row[0]), s = { blur: !changed && !!prior?.blur, tone: changed ? '' : prior?.tone || '', eyes: prior?.eyes || 0, lid: prior?.lid || 0, command: row.slice(), previousEyes: prior?.eyes || 0, previousLid: prior?.lid || 0 };
  if (code === 4002) s.blur = true; if (code === 4009) s.tone = 'sepia'; if (code === 4010) s.tone = 'nega'; if (code === 4003) { s.blur = false; s.tone = ''; }
  if (code === 4011) s.eyes = s.lid = Math.max(0, Math.min(1, Number(row[1]) || 0)); if (code === 4012) s.eyes = 0; return s;
}
function tones() {   // 旧照片：先取亮度，再染成棕黄
  if (document.getElementById('game-sepia')) return; const box = document.createElement('div'); box.setAttribute('aria-hidden', 'true'); box.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden';
  box.innerHTML = '<svg width="0" height="0"><filter id="game-sepia" color-interpolation-filters="sRGB" x="0" y="0" width="100%" height="100%"><feColorMatrix values=".2354 .75649 .07597 0 0 .1628 .52318 .05254 0 0 .0946 .30401 .03053 0 0 0 0 0 1 0"/></filter></svg>'; document.body.append(box);
}
/* 滤镜写在背景外框的变量里，由图片继承。换背景时新图要过一会儿才装进来：这之前旧图保持原样，装进来的同时换成新的滤镜，模糊的大小按新图的宽度算 */
function backdrop(renderer, screen) {
  const box = renderer.container.querySelector('.scene-backdrop'), img = box.querySelector('img'), load = renderer.imageLoads?.get(box), list = []; if (!box._watch) { box._watch = new MutationObserver(() => backdrop(renderer, renderer.state?.screen)); box._watch.observe(box, { childList: true }); }
  if (img && load && load.img !== img && load.install !== null) return;
  if (screen?.blur) list.push(`blur(calc(${(2.934 * 2560 / (img?.naturalWidth || 2048)).toFixed(2)}px * var(--game-ui-scale)))`); if (screen?.tone === 'sepia') { tones(); list.push('url(#game-sepia)'); } if (screen?.tone === 'nega') list.push('invert(1)');
  const look = list.join(' ') || 'none'; if (box._look !== look) box.style.setProperty('--look', box._look = look); const under = screen?.blur && img ? `url("${img.src}")` : ''; if (box._under !== under) { box._under = under; box.style.backgroundImage = under; }
}
/* ── 闭眼 ── 上下两片柔边的弧形眼睑，闭到一半以上时中间也跟着变暗 */
function lids(canvas, closed) {
  const W = canvas.width = 128, H = canvas.height = 72, g = canvas.getContext('2d'), img = g.createImageData(W, H), F = 1 - closed, smooth = v => { v = Math.max(0, Math.min(1, v)); return v * v * (3 - 2 * v); };
  const h = F * (.5 + .5 * F), w = .2 * F + .2, m = 1 - Math.min(F / (1 - .5 * F), 1);
  for (let x = 0; x < W; x++) { const q = ((x + .5) / W - .5) ** 2, lo = .5 - h + .5 * F * q, hi = .5 + h - .5 * F * q; for (let y = 0; y < H; y++) { const v = (y + .5) / H; let a = m; if (v < Math.min(lo + w, .5)) a = Math.min(Math.max(m, smooth(1 - (v - lo) / w)), 1); if (v > Math.max(hi - w, .5)) a = Math.min(Math.max(m, smooth(1 - (hi - v) / w)), 1); img.data[(y * W + x) * 4 + 3] = Math.round(a * 255); } }
  g.putImageData(img, 0, 0);
}
function blink(renderer, from, to, animate) {
  const root = renderer.view, old = root.querySelector('.scene-lids'); cancelAnimationFrame(renderer.lidFrame); if (!from && !to) return old?.remove();
  const canvas = old || Object.assign(document.createElement('canvas'), { className: 'scene-lids' }); if (!old) root.append(canvas); if (!animate || from === to) { if (canvas._at !== to) { canvas._at = to; lids(canvas, to); } if (!to) canvas.remove(); return; }
  const start = performance.now(), step = () => { if (renderer.disposed) return; const p = Math.min(1, (performance.now() - start) / 400), at = canvas._at = from + (to - from) * out(p); lids(canvas, at); if (p < 1) renderer.lidFrame = requestAnimationFrame(step); else if (!to) canvas.remove(); }; step();
}
/* ── 抖动 ── 整个画面每 1/45 秒跳到一个新位置，中间没有过渡。预览时按键提示不在画面里，要跟着一起跳 */
function shake(renderer, seconds) {
  const n = Math.max(1, Math.ceil(seconds * 45)), at = () => `calc(${(Math.random() - .5) * 38.4}px * var(--game-ui-scale)) calc(${(Math.random() - .5) * 21.6}px * var(--game-ui-scale))`, frames = Array.from({ length: n }, () => ({ translate: at(), easing: 'steps(1,end)' })); frames.push({ translate: '0 0' });
  const keys = renderer.container.id === 'large-scene' ? document.querySelector('.story-fullscreen .play-keys') : null; return [renderer.view, keys].filter(Boolean).map(node => node.animate(frames, { duration: seconds * 1000 }));
}

/* ── 彩纸 ── 每秒 35 片，连续 5 秒；从画面上方落下，各自翻转 */
const RAINBOW = [[0, '#ff0000'], [.244, '#ff6200'], [.441, '#ffd100'], [.647, '#0eff00'], [.844, '#00b7ff'], [1, '#dc00ff']].map(([t, c]) => [t, [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16))]);
function rainbow(t) { let i = 1; while (i < RAINBOW.length - 1 && RAINBOW[i][0] < t) i++; const [a, x] = RAINBOW[i - 1], [b, y] = RAINBOW[i], p = (t - a) / (b - a); return `rgb(${x.map((v, k) => Math.round(v + (y[k] - v) * p))})`; }
function confetti(renderer) {
  sweep(renderer); const canvas = document.createElement('canvas'), g = canvas.getContext('2d'), list = [], began = performance.now(); let last = began, made = 0, live = true; canvas.className = 'scene-confetti'; renderer.view.append(canvas); const size = () => { const k = Math.min(1.5, devicePixelRatio || 1), box = renderer.view; canvas.width = Math.max(1, Math.round(box.clientWidth * k)); canvas.height = Math.max(1, Math.round(box.clientHeight * k)); }; size();
  const shape = new Path2D(); shape.roundRect ? shape.roundRect(-.5, -.5, 1, 1, .16) : shape.rect(-.5, -.5, 1, 1);
  const spawn = born => { const spin = () => (Math.random() - .5) * 1000 * Math.PI / 180; list.push({ born, x: (Math.random() - .5) * 2880, y: 1440, vy: 0, vz: 720 + Math.random() * 720, a: [0, 0, (Math.random() - .5) * 1800 * Math.PI / 180], w: [spin(), spin(), spin()], c: rainbow(Math.random()), n: Math.random() * 9 }); };
  const step = now => {
    if (!live) return; const dt = Math.min(.05, (now - last) / 1000), t = (now - began) / 1000; last = now; while (made < 175 && made / 35 <= t) spawn(made++ / 35);
    const k = canvas.width / 2560, W = canvas.width / 2, H = canvas.height / 2; g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, canvas.width, canvas.height);
    for (let i = list.length - 1; i >= 0; i--) {
      const p = list[i], age = t - p.born; if (age > 5) { list.splice(i, 1); continue; } p.vz -= .2 * p.vz * dt; p.vy -= (720 + .2 * p.vy) * dt; p.y += p.vy * dt; p.x += Math.sin(t * 1.9 + p.n) * 18 * dt; for (let j = 0; j < 3; j++) p.a[j] += p.w[j] * dt; if (p.y > 800 || p.y < -800) continue;
      const s = age < .107 ? age / .107 : age > 4 ? 5 - age : 1, [cx, sx, cy, sy, cz, sz] = [Math.cos(p.a[0]), Math.sin(p.a[0]), Math.cos(p.a[1]), Math.sin(p.a[1]), Math.cos(p.a[2]), Math.sin(p.a[2])], w = 21.6 * s * k, h = 72 * s * k;
      g.setTransform((cy * cz + sy * sx * sz) * w, -(cx * sz) * w, (-cy * sz + sy * sx * cz) * h, -(cx * cz) * h, W + p.x * k, H - p.y * k); g.fillStyle = p.c; g.fill(shape);
    }
    if (t < 10 && (made < 175 || list.length)) frame = requestAnimationFrame(step); else stop();
  };
  let frame = requestAnimationFrame(step); const stop = () => { live = false; cancelAnimationFrame(frame); canvas.remove(); if (renderer.confetti?.stop === stop) renderer.confetti = null; }; renderer.confetti = { stop, size };
}
const sweep = renderer => renderer.confetti?.stop();

/* ── 画出一句的特效 ── */
function draw(renderer, doc, scene, animate) {
  const root = renderer.view, screen = scene.screen || {}, fx = screen.command || [], code = Number(fx[0]) || 0; for (const a of renderer.shakes || []) a.cancel(); renderer.shakes = [];
  backdrop(renderer, screen); blink(renderer, code === 4011 ? screen.previousLid || 0 : screen.eyes, screen.eyes, animate && code === 4011);
  root.querySelector('.scene-flash')?.remove(); if (animate && code === 4012) { const n = fx.length > 1 ? Math.max(0, Math.trunc(Number(fx[1]) || 0)) : 1, flash = document.createElement('div'); flash.className = 'scene-flash'; root.append(flash); flash.animate([{ opacity: 0 }, { opacity: 1, offset: .5 }, { opacity: 0 }], { duration: 200, iterations: n || 1 }).finished.then(() => flash.remove(), () => {}); if (n) renderer.shakes.push(...shake(renderer, .2 * n)); }
  if (animate && code === 4001) renderer.shakes.push(...shake(renderer, Number(fx[1]) > 0 ? Number(fx[1]) : .15));
  if (code === 4003 || scene.cleared) sweep(renderer); if (animate && code === 4013) confetti(renderer);
  show(renderer, doc, code, fx, animate); board(renderer, code, fx);
}
/* 展示物品或图片：弹出后上下轻轻浮动，下一句开始时直接收起 */
function show(renderer, doc, code, fx, animate) {
  const root = renderer.view, key = [4004, 4018].includes(code) ? code + ':' + fx[1] : ''; let card = root.querySelector('.scene-item'); if (!key) return card?.remove(); const record = code === 4004 ? renderer.options.itemOf?.(fx[1]) : doc.backgrounds?.[fx[1]], path = code === 4004 ? record?.icon || (record ? 'item/img_item' : null) : record?.url;
  if (card?.dataset.key !== key + path) { card?.remove(); card = document.createElement('div'); card.className = 'scene-item' + (code === 4018 ? ' picture' : ''); card.dataset.key = key + path; const box = document.createElement('div'); card.append(box); if (path) { const img = document.createElement('img'); img.src = renderer.options.assetUrl(path); img.alt = record.name || ''; box.append(img); } else box.textContent = record?.name || ''; root.append(card); }
  if (!animate) return; card.animate([{ transform: 'scale(0)' }, { transform: 'scale(1)' }], { duration: 200, easing: BACK });
  const ease = 'cubic-bezier(.333333,0,.666667,1)'; card.firstChild.animate([{ translate: '0 0', easing: ease }, { translate: `0 ${u(-10)}`, easing: 'cubic-bezier(.333333,0,.666667,.666667)' }, { translate: '0 0', easing: 'cubic-bezier(.333333,.333333,.666667,1)' }, { translate: `0 ${u(10)}`, easing: ease }, { translate: '0 0' }], { duration: 4000, iterations: Infinity });
}
/* 留言桌面：桌面、物品和一张写着字的纸 */
function board(renderer, code, fx) {
  const root = renderer.view, key = code === 4014 ? fx[1] + ':' + fx[2] : ''; let box = root.querySelector('.scene-desk'); if (!key) return box?.remove(); if (box?.dataset.key === key) return; box?.remove(); box = document.createElement('div'); box.className = 'scene-desk'; box.dataset.key = key;
  const icon = renderer.options.itemOf?.(fx[1])?.icon, src = icon ? renderer.options.assetUrl(icon) : ''; box.innerHTML = '<i></i>'; for (const cls of ['shade', 'thing']) if (src) { const img = document.createElement('img'); img.className = cls; img.src = src; img.alt = ''; box.append(img); }
  const n = Math.trunc(Number(fx[2]) || 0); if (n) { const page = document.createElement('div'); page.className = 'page'; page.style.backgroundImage = `var(--game-msg-${n})`; box.append(page); } root.append(box);
}

/* ── 换场 ── wipe：黑幕从左往右铺满，换景后继续向右退出；dots：新背景从一格格整齐的圆点或菱形里露出来；later：黑屏上出现“一段时间后……”。
   swap 在旧画面被完全遮住时调用，done 在揭开之后调用，之后人物和对话才出来。新背景还没读好时多等一会儿，不露半截。rate 是快进的倍率 */
function cover(renderer, kind, url, swap, done, { rate = 1 } = {}) {
  const root = renderer.view, layer = document.createElement('div'), timers = []; let gone = false, frame = 0; layer.className = 'scene-cover'; root.append(layer);
  const after = (ms, run) => timers.push(setTimeout(() => { if (!gone) run(); }, ms / rate)), stop = () => { gone = true; cancelAnimationFrame(frame); for (const t of timers) clearTimeout(t); layer.remove(); }, end = () => { stop(); done(); }, play = (n, frames, ms, easing = OUT) => n.animate(frames, { duration: ms / rate, easing, fill: 'both' });
  const img = url ? new Image() : null, ready = img ? (img.src = url, (img.decode ? img.decode() : new Promise(r => { img.onload = r; img.onerror = r; })).catch(() => {})) : Promise.resolve(), loaded = () => Promise.race([ready, new Promise(r => timers.push(setTimeout(r, 1600)))]);
  if (kind === 'later') {
    const black = document.createElement('div'), text = document.createElement('p'), words = '一段时间后……'; black.className = 'cover-black'; layer.append(black); black.append(text); play(black, [{ opacity: 0 }, { opacity: 1 }], 400);
    after(400, () => { const start = performance.now(), step = () => { const p = Math.min(1, (performance.now() - start) * rate / 400); text.textContent = words.slice(0, Math.round(words.length * out(p))); if (p < 1 && !gone) frame = requestAnimationFrame(step); }; step(); }); after(2400, () => play(black, [{ opacity: 1 }, { opacity: 0 }], 400)); after(2800, end);
  } else if (kind === 'wipe') {
    const black = document.createElement('div'); black.className = 'cover-black'; layer.append(black); play(black, [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0 0 0)' }], 400);
    after(400, () => { swap?.(); const at = performance.now(); loaded().then(() => { if (gone) return; after(Math.max(0, 400 - (performance.now() - at) * rate), () => { play(black, [{ clipPath: 'inset(0 0 0 0)' }, { clipPath: 'inset(0 0 0 100%)' }], 400); after(400, end); }); }); });
  } else loaded().then(() => {
    if (gone) return; const c = document.createElement('canvas'), k = Math.min(1.5, devicePixelRatio || 1), W = c.width = Math.max(1, Math.round(root.clientWidth * k)), H = c.height = Math.max(1, Math.round(root.clientHeight * k)), g = c.getContext('2d'), cell = 160 * W / 2560, round = Math.random() < .5, back = Math.random() < .5, ok = img?.naturalWidth > 0; layer.append(c);
    const shapes = R => { g.beginPath(); for (let y = cell / 2; y < H + cell / 2; y += cell) for (let x = cell / 2; x < W + cell / 2; x += cell) if (round) { g.moveTo(x + R, y); g.arc(x, y, R, 0, 7); } else { g.moveTo(x, y - R); g.lineTo(x + R, y); g.lineTo(x, y + R); g.lineTo(x - R, y); g.closePath(); } }, picture = () => { if (ok) g.drawImage(img, 0, 0, W, H); else { g.fillStyle = '#000'; g.fillRect(0, 0, W, H); } }, start = performance.now();
    const step = () => {
      if (gone) return; const p = Math.min(1, (performance.now() - start) * rate / 500), R = (back ? 1 - p : p) * cell; g.globalCompositeOperation = 'source-over'; if (p === 1) { picture(); swap?.(); return after(250, end); } g.clearRect(0, 0, W, H);
      if (back) { picture(); g.globalCompositeOperation = 'destination-out'; shapes(R); g.fill(); } else if (R > 0) { g.save(); shapes(R); g.clip(); picture(); g.restore(); } frame = requestAnimationFrame(step);
    }; step();
  });
  return { cancel: stop };
}
/* 单独播放一句时，等特效演完再收 */
function duration(scene) { const row = scene?.screen?.command || [], id = Number(row[0]); return id === 4013 ? 6500 : id === 4001 ? (Number(row[1]) || .15) * 1000 : id === 4012 ? Math.max(1, Number(row[1]) || 1) * 200 : id === 4011 ? 400 : id === 4015 || id === 4019 ? 250 : 0; }
window.StudentAgeScreenEffects = { entries, known, state, draw, cover, duration, sweep, videoCommand, applyVideoCommand, OUT, BACK };
})();
