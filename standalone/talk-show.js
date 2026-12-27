/* 全屏预览时的对话界面 ── 状态、按键和节奏都照原版（NewTalkView）来。
   文字逐字出现：第一下点击补全，第二下才到下一句；人物动作没做完时点了也不翻页。
   纸条在点击之后出现，关掉才继续；限时选项点一下后开始倒计时，到 0 之后再过一秒自动选。
   按键：回车、空格、滚轮向下是下一句；Tab、滚轮向上是日志；Shift 自动；Ctrl 快进；\ 隐藏对话；Esc 菜单；F5 记录位置，F8 返回。
   日志和菜单打开时剧情照常往下走，与原版一样。预览期间按键只归这里管，编辑器的快捷键一概不响应；离开预览只能在菜单里选。 */
(() => {
'use strict';
const SPEEDS = [10, 20, 40, 0], SPANS = [2, 1, .5, .1], FAST = 20;
const FULL = ['log', 'auto', 'fast', 'menu', 'next', 'hide', 'save', 'load'];

class Show {
  /* ctx：paint(scene, {animate, fast}) 画出一句；type(n) 显示前 n 个字，size() 是总字数；cover(kind, scene, done, rate) 换场；
     lasts(scene) 人物动作的秒数；noted(scene) 有没有纸条；forked() 有没有选项，limit(scene) 是限时的秒数；choose(秒) 显示选项，clock(秒, 总秒) 走时，timeout() 到时自动选；
     effect(scene) 弹出这一句的效果；pace(rate) 让正在做的动作跟着变快；next() 往下走；paper(on)、tools(list)、sound(name) 是界面和声音；refuse() 不能快进时的提示；setting() 给出 {speed, span} */
  constructor(ctx, { now = () => performance.now(), frame = f => requestAnimationFrame(f), drop = id => cancelAnimationFrame(id) } = {}) { Object.assign(this, { ctx, now, frame, drop }); this.reset(); }
  reset() { this.clear(); Object.assign(this, { scene: null, state: 'idle', auto: false, fast: false, open: false, moving: 0 }); }
  clear() { this.drop(this.tick); clearTimeout(this.timer); this.tick = this.timer = null; this.curtain?.cancel(); this.curtain = null; this.ctx.clock(null); }
  after(seconds, run) { clearTimeout(this.timer); this.timer = setTimeout(run, seconds * 1000); }
  get rate() { return this.fast ? FAST : 1; }
  get cg() { return !!(this.scene?.cg || this.scene?.nativeComic); }

  /* ── 一句的开始 ── */
  enter(scene, { first = false } = {}) {
    this.clear(); this.scene = scene; this.open = false; this.moving = 0; if (this.cg) { this.auto = false; this.fast = false; }
    if (!String(scene.content || '').trim()) { this.state = 'cover'; this.ctx.tools([]); this.after(0, () => { this.ctx.effect(scene); this.ctx.next(true); }); return; }   // 空白对话直接略过，选项也不会出现，效果照常生效
    const kind = first ? null : scene.transition?.kind, later = Number(scene.screen?.command?.[0]) === 4006; this.set('cover');
    const begin = () => later ? this.close('later', scene, () => this.begin()) : this.begin(); kind ? this.close(kind, scene, begin) : begin();
  }
  close(kind, scene, then) { this.curtain = this.ctx.cover(kind, scene, () => { this.curtain = null; then(); }, this.rate); }
  begin() {
    this.moving = this.now() + this.ctx.lasts(this.scene) * 1000 / this.rate; this.ctx.paint(this.scene, { animate: !this.fast, fast: this.fast }); this.ctx.type(0); this.open = true; this.set('type'); this.write(0);
  }
  /* 从第 n 个字往下写。中途开关快进时，接着已经写到的地方按新的速度继续 */
  write(n) {
    this.drop(this.tick); const speed = SPEEDS[this.ctx.setting().speed] ?? 20, rate = this.fast ? (speed || 40) * FAST : speed; if (!rate) return this.finish(); this.at = n;
    let last = this.now(); const total = this.ctx.size(), step = () => { const t = this.now(); this.at += (t - last) / 1000 * rate; last = t; if (this.at >= total) return this.finish(); this.ctx.type(Math.round(this.at)); this.tick = this.frame(step); }; this.tick = this.frame(step);
  }
  /* 文字出完之后：先弹出效果，再看有没有纸条、选项 */
  finish() {
    if (this.state !== 'type') return; this.drop(this.tick); this.ctx.type(Infinity); this.ctx.effect(this.scene);
    if (this.ctx.noted(this.scene)) this.set('note');
    else if (this.ctx.forked()) { if (!(this.ctx.limit(this.scene) > 0) || this.fast || this.auto) return this.choose(); this.set('count'); }
    else this.set('end');
    this.go();
  }
  /* 自动和快进：到点自己点一下。动作没做完就等做完再算 */
  go() { if (!(this.fast || this.auto) || !['end', 'note', 'count'].includes(this.state)) return; const rest = this.state === 'end' ? Math.max(0, this.moving - this.now()) / 1000 : 0; this.after(this.fast ? rest : rest + (SPANS[this.ctx.setting().span] ?? 1), () => this.click(true)); }
  click(self = false) {
    if (!self && !this.open) return;
    if (this.state === 'type') this.finish();
    else if (this.state === 'end') { this.ctx.sound('next'); if (this.moving - this.now() > 2) { if (self) this.go(); return; } this.leave(); }   // 动作没做完：自己点的不翻页，自动和快进等做完再来
    else if (this.state === 'count') this.choose();
    else if (this.state === 'note') { this.calm(); this.set('paper'); this.ctx.paper(true); }
    else if (this.state === 'paper') { this.ctx.sound('tap'); this.ctx.paper(false); this.leave(true); }   // 原版关掉纸条后直接到下一句，同一句上的选项不会出现
  }
  /* 出现纸条、选项时，自动和快进都停下，点击重新有效 */
  calm() { clearTimeout(this.timer); if (this.fast) { this.moving = this.now() + Math.max(0, this.moving - this.now()) * FAST; this.ctx.pace?.(1); } this.fast = this.auto = false; this.open = true; }
  leave(plain = false) { this.state = 'cover'; this.clear(); this.ctx.next(plain); }
  /* 选项。限时的从点开起倒数，数字走到 0 后再停一秒，按第一个能选的自动选 */
  choose() {
    this.fast = false; clearTimeout(this.timer); this.set('option'); const total = this.ctx.limit(this.scene); this.ctx.choose(total); if (!(total > 0)) return;
    let left = total, last = this.now(); const step = () => { const t = this.now(); left -= (t - last) / 1000; last = t; if (this.state !== 'option') return this.ctx.clock(null); if (left <= -1) { this.ctx.clock(null); return this.ctx.timeout(); } this.ctx.clock(left, total); this.tick = this.frame(step); }; this.tick = this.frame(step);
  }

  /* ── 开关 ── */
  /* 关掉自动时，已经排好的那一次翻页照常发生，与原版一样 */
  setAuto(on) { this.auto = on; this.open = !on; this.show(); if (on && ['end', 'note', 'count'].includes(this.state)) this.click(true); }
  setFast(on) {
    if (this.cg) on = false; if (on === this.fast) return; const rest = Math.max(0, this.moving - this.now()); this.fast = on; this.moving = this.now() + (on ? rest / FAST : rest * FAST); this.ctx.pace?.(this.rate); if (!on) clearTimeout(this.timer); this.open = !on; this.show();
    if (on && ['end', 'note', 'count'].includes(this.state)) this.go(); else if (this.state === 'type') this.write(this.at || 0);
  }
  set(state) { this.state = state; this.show(); }
  /* 此刻能用的操作，和原版右下角显示的一致 */
  get keys() {
    if (['cover', 'idle', 'paper', 'over'].includes(this.state) || this.cg) return [];
    if (this.fast) return ['fast']; if (this.auto) return ['auto']; return this.state === 'option' ? ['log', 'menu', 'save', 'load'] : FULL;
  }
  show() { this.ctx.tools(this.keys, { auto: this.auto, fast: this.fast }); }
  key(name) {
    if (!this.keys.includes(name)) { if (name === 'fast' && !this.fast && !['idle', 'over', 'option', 'paper'].includes(this.state) && this.ctx.more?.() !== false) this.ctx.refuse(); return false; }
    if (name === 'next') this.click(); else if (name === 'auto') this.setAuto(!this.auto); else if (name === 'fast') this.setFast(!this.fast); else this.ctx[name](); return true;
  }
  /* 剧情播完 */
  over() { this.clear(); this.fast = this.auto = false; this.set('over'); }
  stop() { this.reset(); this.ctx.paper(false); this.ctx.clock(null); this.ctx.tools([]); }
}

/* ── 按键 ── 原版在松开时响应，所以这里也看松开；Shift、Ctrl 只有单独按过才算，和别的键组合时不触发 */
const MAC = /Mac|iPhone|iPad/.test(navigator.platform), KEYS = { Enter: 'next', NumpadEnter: 'next', Space: 'next', Tab: 'log', ShiftLeft: 'auto', ShiftRight: 'auto', ControlLeft: 'fast', ControlRight: 'fast', Backslash: 'hide', IntlBackslash: 'hide', Escape: 'menu', F5: 'save', F8: 'load' };
class Keys {
  /* host：on() 是否在预览；top() 最上面的一层 'talk' | 'log' | 'menu'；run(name) 执行；scroll(方向, 距离) 翻日志；back() 右键 */
  constructor(host) { this.host = host; this.down = null; this.wheelAt = 0; this.sum = 0; for (const t of ['keydown', 'keyup', 'wheel', 'contextmenu', 'pointerdown']) window.addEventListener(t, e => { if (host.on()) this[t](e); }, { capture: true, passive: false }); window.addEventListener('blur', () => { this.down = null; }); }
  keydown(e) {
    const save = (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.code === 'KeyS'; if (save) return; e.stopImmediatePropagation();
    const name = KEYS[e.code], top = this.host.top(), dialog = top === 'menu' && ['Enter', 'NumpadEnter', 'Space'].includes(e.code); if (top === 'menu' && ['Tab', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.code)) this.host.move(e.code === 'Tab' ? e.shiftKey ? -1 : 1 : /Left|Up/.test(e.code) ? -1 : 1); if (!dialog && (name || /^F\d+$/.test(e.code) || ['Backspace', 'Slash', 'Quote', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown', 'Home', 'End'].includes(e.code) || (e.ctrlKey || e.metaKey) && !['KeyQ', 'KeyW', 'KeyH', 'KeyM', 'KeyC'].includes(e.code))) e.preventDefault();
    if (!e.repeat) this.from = top; if (e.repeat) { if (top === 'log') this.log(e.code); return; } const alone = !(e.metaKey || e.altKey || (e.ctrlKey && !/^Control/.test(e.code)) || (e.shiftKey && !/^Shift/.test(e.code))); this.down = alone && !this.down && name ? e.code : 'other'; if (top === 'log') this.log(e.code);
  }
  keyup(e) {
    e.stopImmediatePropagation(); const code = this.down; if (!e.metaKey && !e.altKey && !e.ctrlKey && !e.shiftKey) this.down = null; if (code !== e.code) return; this.down = null; const name = KEYS[code], top = this.host.top(); if (top !== this.from) return;   // 按下时还在菜单里，松开时菜单已经关了：这一下不归剧情
    if (top === 'menu') { if (name === 'menu') this.host.back(); } else if (top === 'log') { if (name === 'log' || name === 'menu') this.host.back(); } else this.host.run(name);
  }
  log(code) { const by = { ArrowUp: -90, ArrowDown: 90, PageUp: -innerHeight * .8, PageDown: innerHeight * .8, Home: -1e7, End: 1e7 }[code]; if (by) this.host.scroll(by, false, null); }
  /* 触控板的一次滑动、鼠标滚轮的一格都只算一次。慢慢滚的鼠标一格只有很小的数值，前后都没有别的滚动时也算一格 */
  wheel(e) {
    if (e.ctrlKey || this.host.top() === 'menu') return; e.stopImmediatePropagation(); e.preventDefault(); if (!e.deltaY) return; const y = e.deltaY * (e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? innerHeight : 1), t = e.timeStamp, fresh = t - this.wheelAt > 140 || Math.sign(y) !== Math.sign(this.sum); this.wheelAt = t;
    const ticks = Math.abs(e.wheelDeltaY || 0), notch = !e.deltaX && (MAC ? ticks >= 120 && ticks % 120 === 0 : Math.abs(y) >= 100 && (Math.abs(y) % 100 < 1 || Math.abs(y) % 120 < 1)), run = () => { this.used = true; this.usedAt = t; this.host.run(y > 0 ? 'next' : 'log'); };
    if (this.host.top() === 'log') { this.host.scroll(y, fresh, notch); this.sum = y; this.used = this.held = true; return; } if (fresh) { this.sum = 0; this.used = this.held = false; } if (this.held) return; this.sum += y; clearTimeout(this.lone);
    if (!this.used && Math.abs(this.sum) >= 12 || notch && this.used && t - this.usedAt > 60) run(); else if (!this.used && Math.abs(this.sum) >= 1) this.lone = setTimeout(() => { if (!this.used && this.host.on() && this.host.top() === 'talk') run(); }, 90);
  }
  contextmenu(e) { e.preventDefault(); e.stopImmediatePropagation(); this.host.back(true); }
  pointerdown() { this.down = this.down ? 'other' : null; document.body.classList.add('pressing'); addEventListener('pointerup', () => document.body.classList.remove('pressing'), { once: true, capture: true }); }
}
/* ── 菜单 ── 继续、从头播放、退出，以及文字速度、自动间隔、音量（与游戏设置里的几档相同）和条件判定。
   over 是播完之后的窗口；note 说明为什么停在这里；paths 是逐次选择条件分支时列出的去向 */
function menu({ over = false, note = '', paths = null, setting, change, run }) {
  const D = window.Desk, d = document.createElement('dialog'), seg = (k, label, list) => `<div class="play-f"><span>${label}</span><span class="seg" role="group">${list.map(([v, l]) => `<button type="button" data-k="${k}" data-v="${v}" aria-pressed="${setting[k] === v}">${l}</button>`).join('')}</span></div>`, title = paths ? '选择条件分支' : over ? '剧情播放完毕' : '预览菜单';
  d.className = 'desk-ask play-menu'; d.setAttribute('aria-label', title);
  const sets = `<div class="play-set">${seg('speed', '文字速度', [[0, '慢'], [1, '中'], [2, '快'], [3, '瞬间']])}${seg('span', '自动播放间隔', [[0, '2 秒'], [1, '1 秒'], [2, '0.5 秒'], [3, '0.1 秒']])}${seg('judge', '条件判定', [['yes', '满足'], ['no', '不满足'], ['ask', '逐次选择']])}<label class="play-f"><span>音量</span><input type="range" min="0" max="10" step="1" value="${setting.volume}" data-volume aria-label="音量"></label></div>`;
  d.innerHTML = `<form><h2>${title}</h2>${paths ? `<p>${note || '该处条件无法在预览中判定。'}</p><div class="play-paths">${paths.map((t, i) => `<button type="button" data-path="${i}">${D.esc(t)}</button>`).join('')}</div>` : over ? `<p>${note || '已播放至剧情结尾。'}</p>` : sets}<footer>${over || paths ? '' : D.ring('keep', 'play_', '继续预览', 'primary-ring', 'data-go')}${paths ? '' : D.ring('again', 'loop', '从头播放', over ? 'primary-ring' : '', 'data-go') + D.ring('leave', 'x', '退出预览', '', 'data-go')}</footer></form>`;
  const end = go => { if (!d.isConnected || d._over) return; d._over = true; d.close(); d.remove(); run(go); };
  d.onclick = e => { const b = e.target.closest('button'); if (!b) return; e.preventDefault(); if (b.dataset.path) return end(Number(b.dataset.path)); if (b.dataset.go) return end(b.dataset.go); const k = b.dataset.k, v = k === 'judge' ? b.dataset.v : Number(b.dataset.v); change(k, v); for (const n of d.querySelectorAll(`[data-k=${k}]`)) n.setAttribute('aria-pressed', n === b); };
  d.oninput = e => { if (e.target.matches('[data-volume]')) change('volume', Number(e.target.value)); };
  d.querySelector('form').onsubmit = e => e.preventDefault(); d.oncancel = e => e.preventDefault(); document.body.append(d); d.showModal(); document.activeElement?.blur?.();
  return { node: d, end, move(by) { const all = [...d.querySelectorAll('button')], i = all.indexOf(document.activeElement); all[(i < 0 ? by > 0 ? 0 : all.length - 1 : i + by + all.length) % all.length].focus(); } };
}
window.StudentAgeShow = { Show, Keys, KEYS, menu };
})();
