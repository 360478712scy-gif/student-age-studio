/* 界面音效，移植自「浮城」：窗口拼合与碎开、换页、选中、开关、滑杆、撤销、报错各有一声。
   声音用浮城的合成代码事先录好（desk-sound.json），按名字单独取，浏览器在后台解码；放一声只接三个节点，不占主线程。
   以下情况不出声：全屏预览时（那里只有原版游戏自己的声音）、语音输入收音时、窗口不在前台时 */
(() => {
'use strict';
const D = window.Desk, tapes = new Map(), busy = new Map(), QUICK = { move: 45, step: 45 }; let ctx = null, out = null, device = null, rest = 0, said = 0, ready = false; const last = {};
const on = () => D.state.get('sound', true) !== false, volume = () => Math.max(0, Math.min(100, Number(D.state.get('sound-volume', 60)))) / 100;
const quiet = () => !on() || document.hidden || document.body.classList.contains('story-fullscreen') || !!window.DeskVoice?.now;

/* ── 设备 ── 直接打开会让页面停一两百毫秒：先问一句有哪些设备，声音服务在后台起来以后再打开就很快。二十秒没有声音就让它休息 */
const rouse = async () => { try { await Promise.race([navigator.mediaDevices?.enumerateDevices?.(), new Promise(r => setTimeout(r, 600))]); } catch {} };
const start = () => device ??= rouse().then(() => { const C = window.AudioContext || window.webkitAudioContext; if (!C) throw new Error('没有声音设备'); ctx = new C(); out = ctx.createGain(); out.gain.value = volume(); out.connect(ctx.destination); doze(); });
const doze = () => { clearTimeout(rest); rest = setTimeout(() => ctx?.suspend?.().catch(() => {}), 20000); };
/* 压缩格式开头会多出一小段空白，各家浏览器去掉的长短不同：从第一个听得见的地方放起，点下去才跟手 */
const lead = b => { const a = b.getChannelData(0), n = Math.min(a.length, b.sampleRate * .12 | 0); let i = 0; while (i < n && Math.abs(a[i]) < .0015) i++; return i < n ? Math.max(0, i / b.sampleRate - .002) : 0; };
function load(name) {
  if (tapes.has(name)) return Promise.resolve(); if (!busy.has(name)) busy.set(name, start().then(() => fetch(`/sound/${name}.mp3?v=${window.STUDIO_BUILD || ''}`)).then(r => { if (!r.ok) throw new Error(name); return r.arrayBuffer(); }).then(b => ctx.decodeAudioData(b)).then(b => { tapes.set(name, { b, at: lead(b) }); }).catch(() => {}).finally(() => busy.delete(name)));
  return busy.get(name);
}
const arm = names => Promise.all(names.map(load)), wake = () => ctx && ctx.state !== 'running' ? Promise.race([ctx.resume().catch(() => {}), new Promise(r => setTimeout(r, 300))]) : Promise.resolve();

/* ── 放一声 ── v：滑杆的位置 0–1；gain：轻一点；from：从第几秒开始；force：进场音效另有开关，不看总开关。返回能中途收住的把手 */
function play(name, { v = null, gain = 1, from = 0, force = false } = {}) {
  if (force ? document.hidden : quiet()) return null; const now = performance.now(); if (now - (last[name] ?? -1e9) < (QUICK[name] || 60)) return null; last[name] = said = now;
  const t = tapes.get(name); if (!t) { load(name).then(() => { if (tapes.has(name) && performance.now() - now < 260) { last[name] = -1e9; play(name, { v, gain, from, force }); } }); return null; }
  try {
    if (ctx.state !== 'running') ctx.resume?.().catch(() => {}); doze(); const s = ctx.createBufferSource(), g = ctx.createGain(); s.buffer = t.b; g.gain.value = gain; s.connect(g);
    // 滑杆越往右音越高，声音也跟着往右；移动时两个音里挑一个，听多了不腻
    if (name === 'step' && v !== null) { const at = Math.max(0, Math.min(1, v)); s.playbackRate.value = 2 ** (([0, 3, 5, 7, 10, 12, 15, 17, 19, 22, 24][Math.round(at * 10)] - 12) / 12); const p = ctx.createStereoPanner?.(); if (p) { p.pan.value = at * .8 - .4; g.connect(p).connect(out); } else g.connect(out); } else { if (name === 'move' && Math.random() < .5) s.playbackRate.value = 1.122; g.connect(out); }
    s.start(0, t.at + from); return { stop(len = .16) { try { const n = ctx.currentTime; g.gain.setValueAtTime(g.gain.value, n); g.gain.linearRampToValueAtTime(0, n + len); s.stop(n + len + .03); } catch {} } };
  } catch { return null; }
}

/* ── 什么时候响 ── 开窗、关窗、菜单、换页在各自的地方叫；这里管点按钮、拨开关、拖滑杆。只认用户自己的操作，程序改的不响。
   同一下点击里别处已经响过（开了窗、垂下菜单）就不再加一声 */
const HIT = 'button,[role=button],[role=tab],[role=switch],[role=option],[role=menuitem],summary,.li', PAGE = '[data-section],[data-page]';
addEventListener('click', e => {
  if (!e.isTrusted || quiet()) return; const b = e.target.closest?.(HIT); if (!b || b.disabled || b.getAttribute('aria-disabled') === 'true') return; if (b.matches(PAGE)) { if (!b.hasAttribute('aria-current')) play('page'); return; }
  const at = performance.now(), state = b.getAttribute('role') === 'switch' ? b.getAttribute('aria-checked') : b.hasAttribute('data-fold') ? null : b.getAttribute('aria-expanded'), row = b.closest('.li');
  setTimeout(() => { if (said < at) play(state ? state === 'true' ? 'off' : 'on' : row === b ? 'move' : 'pick'); });
}, true);
addEventListener('change', e => { if (!e.isTrusted) return; const t = e.target; if (t.type === 'checkbox') play(t.checked ? 'on' : 'off'); else if (t.type === 'radio' || t.tagName === 'SELECT') play('pick'); }, true);
let knob = null, notch = -1; addEventListener('input', e => { const t = e.target; if (!e.isTrusted || t.type !== 'range') return; const u = (t.value - (t.min || 0)) / (((t.max || 100) - (t.min || 0)) || 1), n = Math.round(u * 20); if (t !== knob) { knob = t; notch = n; return; } if (n !== notch) { notch = n; play('step', { v: u }); } }, true);
// 点页签时按下就响，页面真正换掉时不再响第二遍；从搜索、快捷键换页时在这里响
addEventListener('desk-leave', e => { if (!ready) return; if (performance.now() - (last.page ?? -1e9) > 1500) play('page'); });
addEventListener('desk-fold', e => play(e.detail.on ? 'off' : 'on')); addEventListener('desk-saved-all', () => play('on'));
/* 右下角的提示：报错是另一种低声，撤销与重做往下落三个音 */
const note = (text, type) => { if (type === 'error') play('bad'); else if (/^已(撤销|重做)/.test(text || '')) play('undo'); };

/* 进场以后趁空闲把声音备齐：先备最常响的 */
addEventListener('studio-startup-complete', () => setTimeout(async () => { ready = true; for (const n of ['pick', 'move', 'window', 'shut', 'page', 'drop', 'on', 'off', 'step', 'undo', 'bad', 'open', 'close', 'gather', 'win']) { if (!on()) return; await new Promise(r => window.requestIdleCallback ? requestIdleCallback(r, { timeout: 2500 }) : setTimeout(r, 160)); await load(n); } }, 1400), { once: true });
// 普通浏览器规定：没有点过、按过键的页面不许出声
for (const k of ['pointerdown', 'keydown']) addEventListener(k, () => { if (ctx && ctx.state === 'suspended' && on()) { ctx.resume().catch(() => {}); doze(); } }, { capture: true, passive: true });
window.DeskSound = { play, arm, wake, note, get on() { return on(); }, get volume() { return Math.round(volume() * 100); }, get live() { return ctx?.state === 'running'; }, set(v) { D.state.set('sound', !!v); if (v) load('on').then(() => play('on')); }, level(v) { D.state.set('sound-volume', Math.max(0, Math.min(100, Math.round(v)))); if (out) out.gain.value = volume(); }, has: n => tapes.has(n) };
})();
