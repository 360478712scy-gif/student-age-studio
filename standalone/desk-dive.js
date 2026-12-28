/* 进场：打开编辑器时的加载画面，移植自「浮城」的潜入。身后是飞行的光柱（desk-stage.js 画），这里管正中的标志和五样感官的校准。
   五样都对应真事：视觉＝画面就绪，听觉＝音效就绪，语言＝设置读完，记忆＝素材与原版配置就绪，触觉＝模组已打开。
   冲过去的那一段和打开模组同时进行：准备一完成就起飞，界面在幕后画好了才开门，不让人干等，也不会露出半截。
   关闭动画、没有显卡加速时只有静态画面，准备好就直接进入 */
(() => {
'use strict';
const D = window.Desk, FX = window.DeskFx, { say: tell, give, listen } = FX.port, root = document.documentElement;
const I = s => `<svg viewBox="0 0 32 32" aria-hidden="true">${s}</svg>`, P = d => `<path d="${d}"/>`;
const SENSE = [
  ['eye', '视觉', I(P('M3.5 16Q16 5 28.5 16Q16 27 3.5 16Z') + '<circle cx="16" cy="16" r="4"/>')],
  ['ear', '听觉', I(P('M5.5 13.5V18.5M10.7 9.5V22.5M16 5V27M21.3 9.5V22.5M26.5 13.5V18.5'))],
  ['hand', '触觉', I('<circle cx="16" cy="17" r="2.6" class="f"/>' + P('M10.7 22.3A7.5 7.5 0 1 1 21.3 22.3M6.8 26.2A13 13 0 1 1 25.2 26.2'))],
  ['mind', '记忆', I(P('M11 4H21L27 10V22L21 28H11L5 22V10ZM11 4 12.6 9H19.4L21 4M27 10 22.4 12.4V19.6L27 22M21 28 19.4 23H12.6L11 28M5 22 9.6 19.6V12.4L5 10'))],
  ['voice', '语言', I(P('M4.5 6H27.5V21.5H15.5L9 27V21.5H4.5ZM10 11.5H22M10 16H18'))],
];
const html = () => `<div class="dv"><div class="dv-c"><i></i><b></b></div><h1>拾光工坊<em>2.1</em></h1><ol>${SENSE.map(([k, n, s]) => `<li data-s="${k}">${s}<b>${n}</b><em></em></li>`).join('')}</ol><div class="dv-s"><span class="dv-p"><i></i></span><p role="status">正在同步感官</p></div></div>`;
const calm = () => FX.calm();

/* ── 声音 ── 五样感官各一声，冲过去一长声。软件窗口允许直接出声；在普通浏览器里打开时，没点过页面就保持安静 */
const Sound = window.DeskSound, heard = () => D.state.get('dive-sound', true) !== false && !calm();
const arm = async () => { if (heard()) { await Sound.arm(['sense1', 'sense2', 'sense3', 'sense4', 'sense5', 'dive']); await Sound.wake(); } };
// 准备得比声音设备还快时，灯和起飞等它一小会儿，最多 0.9 秒：画面和声音同时开始。准备得慢的电脑上设备早已就绪，不用等
let tuning = false; const tuned = () => { if (!tuning) return; tuning = false; pump(); if (flying && live) fly(); };
const play = (name, from = 0) => heard() && Sound.live && Sound.has(name) ? Sound.play(name, { from, force: true }) : null;

/* ── 画面 ── */
let host = null, sky = null, live = false, flying = false, flew = false, ready = false, over = false, up = 0, wait = 0, born = 0, roar = null, late = false, land = null, landed = null; const got = new Set(), line = [], off = [];
const eye = () => Number(getComputedStyle(root).getPropertyValue('--eye')) || .46, q = s => host?.querySelector(s), full = () => ({ w: innerWidth, h: innerHeight, k: devicePixelRatio || 1, day: root.dataset.theme === 'day', eye: eye() });
// 从第一刻起就把画布铺上；画出第一帧之前先看到同色的静态底
function start(at) {
  host = at; if (sky || over) return; tuning = heard(); setTimeout(tuned, 900); arm().catch(() => {}).then(() => { tuned(); ok('ear'); }); if (calm()) return ok('eye');
  sky = document.createElement('canvas'); sky.id = 'desk-sky'; sky.width = sky.height = 1; sky.setAttribute('aria-hidden', 'true'); document.body.append(sky); give({ t: 'dive', ...full() }, sky);
}
off.push(listen(m => {
  if (over) return; if (m.t === 'dive-lit') { live = true; requestAnimationFrame(() => requestAnimationFrame(() => { if (live && !over) root.dataset.dive = 'live'; })); ok('eye'); tell({ t: 'dive-at', v: up / SENSE.length }); if (flying) fly(); } else if (m.t === 'dive-none' || m.t === 'again') { live = false; delete root.dataset.dive; sky?.remove(); sky = null; ok('eye'); if (flying && ready) finish(); }
  else if (m.t === 'dive-held') { late = true; roar?.stop(); } else if (m.t === 'dive-open') { if (late) play('dive', .70); } else if (m.t === 'dive-landed') finish();
}));
const size = () => live && tell({ t: 'dive-size', ...full() }), tone = () => live && tell({ t: 'dive-tone', v: root.dataset.theme === 'day' }); addEventListener('resize', size); addEventListener('studio-theme-change', tone); off.push(() => removeEventListener('resize', size), () => removeEventListener('studio-theme-change', tone));
// 一样一样亮：同时就绪也隔一小拍，看得清、听得清。起飞以后剩下的快快亮完
function ok(k) { if (got.has(k) || over) return; got.add(k); line.push(k); if (!wait) pump(); }
function pump() { wait = 0; if (tuning || !line.length || over) return; const e = q(`[data-s="${line.shift()}"]`); up++; if (e) { e.classList.add('on'); e.querySelector('em').textContent = '正常'; play('sense' + up); } if (live) tell({ t: 'dive-at', v: up / SENSE.length }); wait = setTimeout(pump, flying ? 55 : calm() ? 0 : 110); }
/* 换了内容（初始设置、报错）以后重新画出进度画面：已经亮过的照样亮着 */
function restore() { for (const e of host?.querySelectorAll('.dv li') || []) if (got.has(e.dataset.s) && !line.includes(e.dataset.s)) { e.classList.add('on'); e.querySelector('em').textContent = '正常'; } }
function say(text, part) { const p = q('.dv-s p'), bar = q('.dv-p'); if (p && text) p.textContent = text; if (bar) { bar.toggleAttribute('data-on', part !== undefined && part < 100); if (part !== undefined) bar.firstElementChild.style.width = part + '%'; } }

/* ── 起飞 ── 界面这时还没画好，先飞着；shown() 以后约定一个时刻开门：门、声音、界面的入场都按它来，主线程再忙也不会错开 */
function go() {
  if (land) return land; land = new Promise(r => { landed = r; }); for (const [k] of SENSE) if (k !== 'hand') ok(k); say('同步完成', 100); flying = true;
  // 画布还没画出第一帧：等它一小会儿，实在出不来就直接进入
  if (live) fly(); else if (sky) setTimeout(() => { if (!flew && ready) finish(); }, 1600 + (tuning ? 900 : 0)); return land;
}
function fly() { if (tuning || flew || over) return; flew = true; born = performance.now(); host.classList.add('go'); roar = play('dive'); tell({ t: 'dive-go' }); if (ready) appoint(); }
function shown() {
  if (ready) return; ok('hand'); ready = true; if (!sky || calm()) return finish(); if (flew) appoint(); setTimeout(finish, 5000);
}
function appoint() {
  const at = performance.timeOrigin + Math.max(performance.now() + 130, born + 720); tell({ t: 'dive-free', at }); arrive(at - performance.timeOrigin);
}
/* 界面从门的那一头迎面过来 */
function arrive(at) {
  const cx = innerWidth / 2, cy = innerHeight * eye(), delay = Math.max(0, at - performance.now()) + 60;
  for (const e of document.body.children) { if (e === host || e === sky || e.id === 'desk-world' || e.matches('dialog,script,canvas,[popover]')) continue; const r = e.getBoundingClientRect(); if (!r.width || !r.height) continue; e.animate([{ opacity: 0, transform: `translate(${((cx - r.left - r.width / 2) * .16).toFixed(1)}px,${((cy - r.top - r.height / 2) * .16).toFixed(1)}px) scale(.84)` }, { opacity: 1, offset: .45 }, { opacity: 1, transform: 'none' }], { duration: 820, delay, easing: 'cubic-bezier(.16,.84,.24,1)', fill: 'backwards' }); }
}
function finish() { if (over) return; over = true; clearTimeout(wait); for (const f of off) f(); const s = sky; if (s) { if (live) tell({ t: 'dive-end' }); s.remove(); sky = null; } landed?.(live); }
/* 点一下或按任意键：界面已经好了还在飞的，直接到 */
for (const k of ['pointerdown', 'keydown']) { const f = e => { if (over || !flying || !ready || /^(F\d+|Meta|Control|Alt|Shift|CapsLock)$/.test(e.key || '') || e.metaKey || e.ctrlKey) return; e.preventDefault(); e.stopPropagation(); finish(); }; addEventListener(k, f, true); off.push(() => removeEventListener(k, f, true)); }
window.DeskDive = { html, start, ok, say, restore, go, shown, quit: finish, get flying() { return flying && !over; } };
})();
