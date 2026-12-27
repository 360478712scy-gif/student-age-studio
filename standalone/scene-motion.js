/* 一句对话里人物动作的时间线 ── 原版把每条指令变成若干段补间，排进同一个序列（DOTween）同时播放，这里照同样的规则求值：
   按开始时间先后计算，同时开始的按写入顺序；一段补间开始的那一刻才记下起点；同一个量被几段同时改时，后算的覆盖先算的。
   时间以秒计，距离以 2560×1440 的画面单位计，y 向上。
   一段：{ at, dur, ease, to:{量:值} } 渐变；{ at, set:{…} } 立即改变；{ at, dur, jump:{count, power} } 点头；{ at, dur, shake:力度 } 抖动。
   量：x y 位置，sx sy 缩放（sx 为负是转身），alpha 透明度，tone 明暗，bub 气泡大小，ox oy 立绘在自己格子里的偏移。 */
(() => {
'use strict';
const f = Math.fround, EASE = { linear: p => p, out: p => p * (2 - p), back: p => 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2 };
const REST = { x: 0, y: 0, sx: 1, sy: 1, alpha: 1, tone: 1, bub: 1, ox: 0, oy: 0 };

/* DOShakeAnchorPos：每秒 10 次，方向每次大致反过来，幅度逐次减小，时间逐次变长，最后回到原位；每一段都是匀速 */
function shakePath(duration, strength = 100, vibrato = 10, spread = 90, random = Math.random) {
  const n = Math.max(2, Math.trunc(vibrato * duration)), sum = n * (n + 1) / 2, range = (a, b) => a + (b - a) * random(), out = []; let angle = range(0, 360), power = strength, at = 0;
  for (let i = 0; i < n; i++) { const dur = duration * (i + 1) / sum; let x = 0, y = 0; if (i < n - 1) { if (i > 0) angle += range(-spread, spread) - 180; const r = angle * Math.PI / 180; x = power * Math.cos(r); y = power * Math.sin(r); power -= strength / n; } out.push({ at, dur, x, y }); at += dur; }
  return out;
}
function shaken(path, t) {
  let from = { x: 0, y: 0 }; for (const s of path) { if (t < s.at + s.dur) { const p = Math.max(0, (t - s.at) / s.dur); return { x: from.x + (s.x - from.x) * p, y: from.y + (s.y - from.y) * p }; } from = s; } return { x: 0, y: 0 };
}
/* DOJumpAnchorPos：整段先按 OutQuad 走，里面来回 count 次，每次半程也是 OutQuad。原版的力度是负的，所以是向下点一下再回来 */
function jumped({ count = 1, power = 1 }, p) { const k = EASE.out(p) * count * 2, i = Math.min(count * 2 - 1, Math.floor(k)), q = Math.min(1, k - i); return -10 * power * EASE.out(i % 2 ? 1 - q : q); }

/* 只能向前推进的求值器 */
function player(track, random) {
  const items = track.steps.map((s, index) => ({ ...s, index, at: f(Math.max(0, s.at || 0)), dur: f(s.dur || 0), end: f(Math.max(0, s.at || 0) + (s.dur || 0)), from: null, path: s.shake ? shakePath(s.dur, s.shake === true ? 100 : s.shake, 10, 90, random) : null })).sort((a, b) => a.at - b.at || a.index - b.index);
  const now = { ...REST, ...track.start }; let last = -1;
  return { get value() { return { ...now }; }, advance(time) {
    const t = f(time); if (t < last) throw Error('时间线只能向前推进');
    for (const s of items) {
      // 放完的不再参与：原版每帧推进，不会正好停在终点上再算一遍
      if (s.at > t || s.end <= last) continue; if (s.set) { Object.assign(now, s.set); continue; }
      const p = t >= s.end ? 1 : s.dur > 0 ? Math.min(1, Math.max(0, f(f(t - s.at) / s.dur))) : 1;
      if (s.jump) { now.oy = jumped(s.jump, p); if (p === 1) now.oy = 0; continue; } if (s.path) { const o = shaken(s.path, t - s.at); now.ox = o.x; now.oy = o.y; continue; }
      s.from ||= Object.fromEntries(Object.keys(s.to).map(k => [k, now[k]])); const e = p === 1 ? 1 : EASE[s.ease || 'out'](p); for (const k in s.to) now[k] = e === 1 ? s.to[k] : s.from[k] + (s.to[k] - s.from[k]) * e;
    }
    last = t; return { ...now };
  } };
}
/* 序列多长：这段时间里点击不会翻到下一句。after 是序列之外自己抖完的部分，不拖住翻页 */
const length = track => Math.max(0, ...track.steps.filter(s => !s.after).map(s => Math.max(0, s.at || 0) + (s.dur || 0)));
const total = track => Math.max(0, ...track.steps.map(s => Math.max(0, s.at || 0) + (s.dur || 0)));
/* 每一段的起止时刻。只在这些时刻求值就足以得到准确的终点，不必逐帧推进 */
const marks = track => [...new Set(track.steps.flatMap(s => [Math.max(0, s.at || 0), Math.max(0, s.at || 0) + (s.dur || 0)]))].sort((a, b) => a - b);
/* 最后停在哪里 */
function end(track) { const p = player(track, () => 0); for (const t of marks(track)) p.advance(t); return p.value; }
/* 展开成等距的关键帧，供浏览器在合成线程上播放。没有变化的时段只留两端 */
function frames(track, { rate = 60, random = Math.random } = {}) {
  const long = total(track), times = new Set([0, long]), spans = track.steps.filter(s => s.dur > 0).map(s => [Math.max(0, s.at || 0), Math.max(0, s.at || 0) + s.dur]);
  for (const s of track.steps) { const a = Math.max(0, s.at || 0); times.add(a); times.add(a + (s.dur || 0)); if (s.shake) for (const q of shakePath(s.dur, 1, 10, 0, () => 0)) times.add(a + q.at); }
  for (const [a, b] of spans) for (let i = Math.ceil(a * rate); i < b * rate; i++) times.add(i / rate);
  const list = [...times].filter(t => t <= long + 1e-9).sort((a, b) => a - b), p = player(track, random), out = []; let prev = -1;
  for (const t of list) { if (t - prev < 1e-4) continue; prev = t; out.push({ t, ...p.advance(t) }); } return { long, frames: out };
}
window.StudentAgeMotion = { EASE, REST, player, frames, end, marks, length, total, shakePath, shaken, jumped };
})();
