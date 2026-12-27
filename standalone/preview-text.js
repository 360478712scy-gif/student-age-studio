/* 播放时的文字 ── 富文本、占位符和断行都照原版的文字组件（TextMeshPro）来，不依赖浏览器自己的断行。
   内容只当文字处理，绝不当作网页代码。 */
(() => {
'use strict';
const NAMED = { black: '#000', blue: '#00f', green: '#0f0', orange: '#ff8000', purple: '#a020f0', red: '#f00', white: '#fff', yellow: '#ffeb04', grey: '#808080', lightblue: '#add8e6' };
const colour = v => /^#(?:[\da-f]{3}|[\da-f]{4}|[\da-f]{6}|[\da-f]{8})$/i.test(v) ? v : NAMED[v.toLowerCase()] || null;
const amount = v => { const m = /^([+-]?\d+(?:\.\d+)?)(px|em|%)?$/.exec(v); return m && Math.abs(Number(m[1])) <= 10000 ? { n: Number(m[1]), unit: m[2] || 'px' } : null; };

/* ── 拆成一个个字和它的样式 ── 不认识的标签按原文显示；认识的闭合标签即使没有开头也不显示 */
const KNOWN = new Set(['color', 'mark', 'b', 'i', 'u', 's', 'strikethrough', 'size', 'sub', 'sup', 'uppercase', 'allcaps', 'lowercase', 'smallcaps', 'cspace', 'voffset', 'alpha', 'nobr', 'align', 'font', 'font-weight', 'link', 'noparse']);
function parse(content) {
  const out = [], stack = []; let literal = false, style = {}; const push = text => { for (const ch of text) out.push({ ch, style }); }, set = more => { style = { ...style, ...more }; };
  for (const token of String(content ?? '').replace(/\r\n?/g, '\n').split(/(<[^<>\n]*>)/g)) {
    if (!token) continue; if (literal) { if (/^<\/noparse>$/i.test(token)) literal = false; else push(token); continue; }
    const m = /^<(\/)?([a-z][a-z0-9-]*|#[\da-f]{3,8})(?:=(?:"([^"]*)"|'([^']*)'|([^<>]*)))?\s*>$/i.exec(token); if (!m) { push(token); continue; }
    let name = m[2].toLowerCase(); const value = (m[3] ?? m[4] ?? m[5] ?? '').trim();
    if (m[1]) { if (!KNOWN.has(name)) { push(token); continue; } const i = stack.map(s => s.name).lastIndexOf(name); if (i >= 0) { style = stack[i].style; stack.splice(i); } continue; }
    if (name === 'noparse') { literal = true; continue; } if (name === 'br') { push('\n'); continue; } if (name === 'nbsp') { push('\u00a0'); continue; } if (name === 'page') continue;
    if (name === 'sprite') { const n = Number(/\d+/.exec(value || token)?.[0]); if (Number.isInteger(n)) { out.push({ ch: '\ufffc', style, sprite: n }); continue; } push(token); continue; }
    const before = style; let more = null;
    if (name[0] === '#') { more = colour(name) ? { color: name } : null; name = 'color'; }
    else if (name === 'color' || name === 'mark') { const v = colour(value); if (v) more = { [name]: v }; }
    else if (name === 'b' || name === 'i' || name === 'u') more = { [name]: true }; else if (name === 's' || name === 'strikethrough') more = { s: true };
    else if (name === 'size') { const v = amount(value); if (v && (v.n > 0 || /^[+-]/.test(value))) more = { size: v.unit === 'px' ? /^[+-]/.test(value) ? base => base + v.n : () => v.n : base => base * (v.unit === 'em' ? v.n : v.n / 100) }; }
    else if (name === 'sub' || name === 'sup') more = { script: name }; else if (name === 'uppercase' || name === 'allcaps') more = { up: 'upper' }; else if (name === 'lowercase') more = { up: 'lower' }; else if (name === 'smallcaps') more = { up: 'small' };
    else if (name === 'cspace' || name === 'voffset') { const v = amount(value); if (v) more = { [name]: v }; }
    else if (name === 'alpha' && /^#[\da-f]{2}$/i.test(value)) more = { alpha: parseInt(value.slice(1), 16) / 255 };
    else if (KNOWN.has(name)) more = {};
    if (!more || stack.length > 128) { push(token); continue; } stack.push({ name, style: before }); set(more);
  }
  return out;
}
const sizeOf = (s, base) => (s.size ? Math.max(1, s.size(base)) : base) * (s.script ? .5 : 1);
/* 字与字之间多出的距离：<cspace> 写明的，加上粗体每个字多占的 0.07 个基准字号 */
const spacing = (s, size, base) => (s.cspace ? s.cspace.unit === 'em' ? s.cspace.n * size : s.cspace.n : 0) + (s.b ? .07 * base : 0);
const plain = content => parse(content).map(c => c.sprite === undefined ? c.ch : '').join('');

/* ── 量字宽 ── 原版不做字距微调，每个字的宽度就是字形的步进。省略号在几种字体里都是整整一格，Safari 的画布会换成另一个字形，不去量它 */
const measure = (() => {
  let ctx = null; const memo = new Map(), inks = new Map();
  function width(ch, font, weight = 400) { if (ch === '…') return 1; ctx ||= document.createElement('canvas').getContext('2d', { willReadFrequently: true }); const key = font + '|' + weight + '|' + ch; let v = memo.get(key); if (v === undefined) { ctx.font = `${weight} 200px ${font}`; if ('fontKerning' in ctx) ctx.fontKerning = 'none'; memo.set(key, v = ctx.measureText(ch).width / 200); if (memo.size > 6000) memo.delete(memo.keys().next().value); } return v; }
  /* 字的墨迹到哪里为止。各浏览器报的字形边界不一致，画出来数最可靠 */
  function ink(ch, font, weight = 400) {
    if (ch === '…') return .905;
    const key = font + '|' + weight + '|' + ch; let v = inks.get(key); if (v !== undefined) return v; width(ch, font, weight); const c = ctx.canvas, w = c.width = 130, h = c.height = 120; ctx.font = `${weight} 80px ${font}`; ctx.textBaseline = 'alphabetic'; ctx.fillText(ch, 10, 90); const data = ctx.getImageData(0, 0, w, h).data; v = 0;
    for (let x = w - 1; x > 10 && !v; x--) for (let y = 0; y < h; y++) if (data[(y * w + x) * 4 + 3] > 60) { v = (x + 1 - 10) / 80; break; } inks.set(key, v ||= width(ch, font, weight)); return v;
  }
  return { width, ink, clear() { memo.clear(); inks.clear(); } };
})();
const LEAD = new Set('([｛〔〈《「『【〘〖〝‘“｟«$—…‥〳〴〵\\［（{£¥"々〇＄￥￦ #'), FOLLOW = new Set(')]｝〕〉》」』】〙〗〟’”｠»ヽヾーァィゥェォッャュョヮヵヶぁぃぅぇぉっゃゅょゎゕゖㇰㇱㇲㇳㇴㇵㇶㇷㇸㇹㇺㇻㇼㇽㇾㇿ々〻‐゠–〜?!‼⁇⁈⁉・、%,.:;。！？］）：；＝}¢°"†‡℃〆％，．');
const cjk = ch => { const o = ch.codePointAt(0); return o > 11904 && o < 40959 || o > 63744 && o < 64255 || o > 65072 && o < 65103 || o > 65280 && o < 65519; };

/* 全角空格、制表符等都是空白：行尾放不下也不换行，后面可以断开；不换行空格后面不断开 */
const white = ch => ch === '\u200b' || ch === '\u00ad' || ch === '\u0085' || ch !== '\ufeff' && /\s/.test(ch), firm = ch => '\u00a0\u2007\u2011\u202f\u2060'.includes(ch);
/* 字体的上沿、下沿和行高，以字号为 1：对话是思源黑体，CG、漫画和选项是思源宋体 */
const SANS = { up: .88, down: .12, line: 1.5 }, SERIF = { up: 1.151, down: .286, line: 1.437 }, faceOf = font => /StudentAge sans/.test(font) ? SANS : SERIF;

/* ── 断行 ── 与原版逐字相同：标点不出现在行首，起始括号不留在行尾；没有断点可退时从当前字断开。
   行与行之间是上一行最大字的下沿、固定的空隙、这一行最大字的上沿；空隙只看基准字号，不随 <size> 变。
   lines 不为 0 时高度以对话框的文本区为限（高 210，基准字号正好三行），放不下的以“…”收尾。wide 量一个字的宽度，face 是字体的上下沿。
   返回每行的字和位置：base 是基线到整段顶端的距离，width 不含行尾的空白；height 是整段的高度，reach 只算到最后一个看得见的字，broken 表示有一个词比整行还宽 */
function layout(chars, { font, weight, size, width, lines = 0, face = faceOf(font), gap = face.line - 1, wide = ch => measure.width(ch, font, weight) }) {
  const n = chars.length, tallOf = v => v * (face.up + face.down), lead = (1 + gap) * size - tallOf(size), room = lines ? 5.25 * size : Infinity, dots = lines ? wide('…') : 0, sizes = chars.map(c => sizeOf(c.style, size));
  const adv = (c, s) => c.sprite !== undefined ? s * face.up * 1.2 : wide(c.style.up === 'upper' ? c.ch.toUpperCase() : c.ch) * s, extra = (c, s) => spacing(c.style, s, size);
  /* 一行有多高看这一行最大的字，空白只有在行首才算 */
  const peak = (a, b) => { let v = 0; for (let k = a; k < n && (k < b || k === a); k++) if (k === a || !white(chars[k].ch)) v = Math.max(v, sizes[k]); return v || size; };
  const rows = []; let from = 0, x = 0, save = -1, first = true, i = 0, above = 0, tall = 0, spot = null, cut = false, broken = false;
  const end = (to, next) => { const v = peak(from, to); rows.push({ from, to, tall: v }); above += tallOf(v) + lead; from = next; x = tall = 0; save = -1; first = true; };
  while (i < n) {
    const c = chars[i], ch = c.ch, s = sizes[i], w = adv(c, s), blank = white(ch), start = i === from; if (start || !blank) tall = Math.max(tall, s);
    const over = above + tallOf(tall) > room + .0001; if (over && !blank) { cut = true; break; }
    if (!blank && !start && x + w > width + .001) { broken ||= first; const at = save > from ? save : i; end(at, at); i = at; continue; }
    if (lines && !over && x + dots * s <= width) spot = { row: rows.length, from, to: i };   // “…”可以接在这里
    if (ch === '\n') { end(i, i + 1); i++; continue; }
    x += w + extra(c, s); i++; const next = chars[i]?.ch;
    if ((blank || ch === '-') && !firm(ch)) { save = i; first = false; }
    else if (cjk(ch) && !LEAD.has(ch)) { if (next === undefined || !FOLLOW.has(next)) { save = i; first = false; } else if (first) save = i; }
    else if (cjk(ch)) { if (first && start) save = i; }
    else if (first) save = i;
  }
  if (cut) { rows.length = Math.min(rows.length, spot?.row ?? 0); if (spot) rows.push({ from: spot.from, to: spot.to, tall: peak(spot.from, spot.to + 1), cut }); }   // 被“…”替掉的那个字仍算在行高里
  else if (from < n || !rows.length) rows.push({ from, to: n, tall: peak(from, n) });
  let base = 0, before = null;
  for (const row of rows) {
    row.chars = chars.slice(row.from, row.to); if (row.cut) row.chars.push({ ch: '…', style: chars[row.to]?.style || {} });
    row.base = base += (before ? face.down * before.tall + lead : 0) + face.up * row.tall; before = row; let at = 0; row.last = null; row.width = 0;
    row.spots = row.chars.map(c => { const s = sizeOf(c.style, size), spot = { c, s, x: at }, w = adv(c, s); if (c.sprite !== undefined || !white(c.ch)) { row.last = spot; row.width = at + w; } at += w + extra(c, s); return spot; });
    if (row.last) rows.reach = base + face.down * row.tall;
  }
  rows.height = before ? base + face.down * before.tall : 0; rows.broken = broken; return rows;
}
/* 自动字号：从最大的开始每次折半，精确到 0.05，直到高度放得下；有一个词比整行还宽时也会缩小 */
function fit(chars, spec, { height, min = 18, max = 50 }) {
  let low = min, high = max, size = max, rows; const round = v => Math.floor(v * 20 + .5) / 20;
  for (let k = 0; k < 100; k++) {
    rows = layout(chars, { ...spec, size });
    if (rows.reach > height + .0001 || rows.broken) { if (size <= min) break; high = size; size = Math.max(min, round(size - Math.max((size - low) / 2, .05))); }
    else { if (size >= max || high - low <= .051) break; low = size; size = Math.min(max, round(size + Math.max((high - size) / 2, .05))); }
  }
  return { size, rows };
}

/* ── 排到画面上 ── 每行一个绝对定位的块，坐标按基线算。只改有变化的行，逐字出现时其余行不动 */
const u = n => `calc(${Math.round(n * 1000) / 1000}px * var(--game-ui-scale))`;
function run(chars, base, sprite, face) {
  const box = document.createDocumentFragment(), pic = face.up * 1.2; let node = null, style = null;
  for (const c of chars) {
    if (c.sprite !== undefined) { const s = sizeOf(c.style, base), n = document.createElement('span'); n.className = 'tx-pic'; Object.assign(n.style, { width: u(s * pic), height: u(s * pic), marginBottom: u(-s * pic / 4) }); if (sprite) { n.style.backgroundImage = sprite; n.style.backgroundPosition = `${c.sprite % 8 / 7 * 100}% ${Math.floor(c.sprite / 8) / 7 * 100}%`; } box.append(n); node = null; continue; }
    /* 破折号每个字单独一块，免得两个连成另一种字形 */
    if (!node || style !== c.style || c.ch === '—' || node.className) {
      style = c.style; node = document.createElement('span'); if (c.ch === '—') node.className = 'tx-d'; const s = node.style;
      if (style.size || style.script) s.fontSize = u(sizeOf(style, base)); if (style.color) s.color = style.color; if (style.mark) s.backgroundColor = style.mark; if (style.alpha !== undefined) s.opacity = style.alpha; if (style.b) s.webkitTextStroke = '.016em'; if (style.i) s.fontStyle = 'italic';
      if (style.u || style.s) s.textDecoration = [style.u && 'underline', style.s && 'line-through'].filter(Boolean).join(' '); if (style.script) s.verticalAlign = style.script === 'sub' ? 'sub' : 'super'; if (style.up) style.up === 'small' ? s.fontVariant = 'small-caps' : s.textTransform = style.up === 'upper' ? 'uppercase' : 'lowercase';
      const gap = spacing(style, sizeOf(style, base), base); if (gap) s.letterSpacing = u(gap); if (style.voffset) { s.position = 'relative'; s.top = u(-(style.voffset.unit === 'em' ? style.voffset.n * base : style.voffset.n)); }
      box.append(node); node.append('');
    }
    node.lastChild.data += c.ch;
  }
  return box;
}
/* spec：字体、字号、区域宽、是否截断、行距（行高比字号多出几倍）、对齐；top 是基准字号时首行的基线，有 middle 时整段垂直居中，centre 是只有一行时的基线。都从容器上边算起 */
class Block {
  constructor(target, spec) { this.target = target; target.style?.removeProperty('font-size'); this.spec = spec; this.most = spec.size; this.chars = []; this.key = null; this.shown = Infinity; }
  set(content) { if (content === this.key) return this; this.key = content; this.chars = parse(content); this.shown = null; if (this.spec.auto) this.shrink(); return this.show(Infinity); }
  /* 一行放不下时换行并缩小字号，直到放进规定的高度 */
  shrink() { const { over, height, min } = this.spec.auto, spec = { ...this.spec, size: this.most }, rows = this.chars.length ? layout(this.chars, { ...spec, width: 1e6 }) : [], size = rows.length > 1 || rows[0]?.width > over ? fit(this.chars, spec, { height, min, max: this.most }).size : this.most; this.spec = { ...spec, size }; this.target.style.fontSize = size === this.most ? '' : u(size); }
  /* 字数按不含标签的字符算，换行也算一个 */
  get size() { return this.chars.length; }
  show(n) { n = Math.max(0, Math.min(this.chars.length, Math.floor(n))); if (n === this.shown) return this; this.shown = n; this.draw(); return this; }
  /* 最后一个看得见的字右边缘和基线的位置，纸飞机停在那里 */
  get tail() { const { font, weight = 400, width, align } = this.spec, row = this.rows?.findLast(r => r.last), end = row?.last; return end ? { x: (align === 'center' ? (width - row.width) / 2 : 0) + end.x + (end.c.sprite !== undefined ? faceOf(font).up * 1.2 : measure.ink(end.c.ch, font, weight)) * end.s, y: this.lift + row.base } : { x: 0, y: this.spec.top || 0 }; }
  again() { this.target.replaceChildren(); this.draw(); }
  draw() {
    const { font, size, width, top, align = 'left', middle, sprite } = this.spec, face = faceOf(font), chars = this.shown >= this.chars.length ? this.chars : this.chars.slice(0, this.shown), rows = chars.length ? layout(chars, this.spec) : [];
    this.lift = middle ? middle.centre - (face.up - face.down) / 2 * size - (rows.height || 0) / 2 : top - face.up * size;
    rows.forEach((row, i) => {
      let n = this.target.children[i]; const text = row.chars.map(c => c.sprite ?? c.ch).join('|') + '|' + row.chars.map(c => c.style).filter((s, k, a) => s !== a[k - 1]).length; if (!n) { n = document.createElement('span'); n.className = 'tx-l'; this.target.append(n); }
      if (n._text !== text || n._chars !== row.chars[0]?.style) { n._text = text; n._chars = row.chars[0]?.style; n.replaceChildren(document.createElement('i'), run(row.chars, size, sprite, face)); n.firstChild.className = 'tx-0'; } const y = u(this.lift + row.base); if (n._y !== y) n.style.top = n._y = y; const x = u(align === 'center' ? (width - row.width) / 2 : 0); if (n._x !== x) n.style.left = n._x = x;
    });
    while (this.target.children.length > rows.length) this.target.lastElementChild.remove();
    this.rows = rows;
  }
}

/* ── 占位符 ── {0} 主角姓名、{5} 他或她、{93104} 人物全名、{95104} 昵称……没有存档可查的，用一局刚开始时的值 */
function fill(text, { persons = {}, gender = 1, grade = 1, item, now = new Date() } = {}) {
  const me = persons[0]?.name || '主角', girl = Number(gender) === 2, young = grade === 0, pick = (a, b) => girl ? b : a;
  const fixed = { 0: me, 1: me, 2: [...me][0] || '', 3: [...me].slice(1).join('') || me, 4: me, 5: pick('他', '她'), 6: pick('她', '他'), 15: pick('他', '她'), 16: pick('她', '他'), 25: pick('他的', '她的'), 26: pick('她的', '他的'), 7: pick('儿子', '囡囡'), 8: pick('孙子', '孙女'), 9: pick('小子', '丫头'), 10: young ? '小朋友' : pick('小伙子', '小姑娘'), 11: '星河电影院', 12: '百乐门游戏厅', 13: young ? '她' : '他', 17: young ? '她' : '他', 27: young ? '她的' : '他的', 14: '梁老师',
    50: `${now.getFullYear()}年${now.getMonth() + 1}月${now.getDate()}日`, 106: '50', 200: '鹅城学院', 201: String(Math.max(0, grade - 1)), 202: grade === 2 ? '5' : '1', 520: persons[101]?.name || '罗晓纯', 521: '你的恋人', 522: '家人', 525: '他', 2000: '2007', 2001: '9', 4001: '0', 4002: '0', 5001: '孟怀安', 5002: '薛诗蕾', 5003: '欧阳智', 5004: '古莉莉', 5005: '胡雪韵' };
  for (let i = 100; i < 106; i++) fixed[i] = '90';
  return String(text ?? '').replace(/[{｛](.*?)[}｝]/g, (whole, key) => {
    const k = key.trim(); if (/^\d+$/.test(k)) { const id = Number(k); if (id in fixed) return fixed[id]; if (id >= 90000 && id < 100000) { const p = persons[id % 1000]; return p ? Math.floor(id / 1000) % 10 === 5 ? p.nicknames?.[0] || p.name || '' : p.name || '' : ''; } return ''; }
    const goods = /^(\d+)\s*,\s*(\d+)$/.exec(k); if (goods) { const row = item?.(Number(goods[1])); return row?.name ? `<color=#0070FF>${row.name}x${goods[2]}</color>` : ''; } return '';
  });
}

/* 选项等由浏览器自己排版的地方：只处理富文本 */
function render(target, content, { size = 40 } = {}) { const box = document.createDocumentFragment(), chars = parse(content); let from = 0; for (let i = 0; i <= chars.length; i++) if (i === chars.length || chars[i].ch === '\n') { box.append(run(chars.slice(from, i), size, 'var(--game-icons)', SERIF)); if (i < chars.length) box.append(document.createElement('br')); from = i + 1; } target.replaceChildren(box); return target.textContent; }
window.StudentAgePreviewText = { parse, plain, layout, fit, Block, fill, render, measure };
})();
