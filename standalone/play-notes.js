/* 播放时左侧滑进来的提示，以及它们说什么 ── 好感、属性、物品变化，条件是否满足。样子、时间和措辞照原版。
   编辑器里没有存档，条件能从这次播放的路线看出来的直接判断，概率按概率掷，其余按预览菜单里的“条件判定”。 */
(() => {
'use strict';
const num = v => Number(v) || 0, esc = v => window.Desk.esc(String(v ?? '')), OUT = 'cubic-bezier(.333333,.666667,.666667,1)', LIFE = 4.4;

/* ── 一条条滑进来 ── 最多同时五条，多的排队；前面的走了，后面的往上补 */
class Notes {
  /* host() 给出放提示的那一层，rate() 是快进的倍率 */
  constructor({ host, rate = () => 1 }) { Object.assign(this, { host, rate }); this.queue = []; this.list = []; this.timers = new Set(); }
  push(items) { for (const it of items) if (it) this.queue.push(it); this.fill(); }
  later(seconds, run) { const t = setTimeout(() => { this.timers.delete(t); run(); }, seconds * 1000 / this.rate()); this.timers.add(t); }
  fill() {
    while (this.queue.length && this.list.length < 5) {
      const it = this.queue.shift(), n = document.createElement('div'), i = this.list.length, host = this.layer(); n.className = 'play-note'; n.innerHTML = `<div>${it.icon ? `<img src="${esc(it.icon)}" alt="">` : ''}<span>${it.html}</span></div>`; const img = n.querySelector('img'); if (img) img.onerror = () => img.remove();
      const row = { n, y: i * 100 }; this.list.push(row); host.append(n); this.move(row, [-400, (i + 1) * 120], [0, row.y], .2); this.later(LIFE - .2, () => this.move(row, [0, row.y], [-500, row.y], .2)); this.later(LIFE, () => this.drop(row));
    }
  }
  move(row, from, to, seconds) { const at = ([x, y]) => `calc(${x}px * var(--game-ui-scale)) calc(${y}px * var(--game-ui-scale))`; row.n.style.translate = at(to); row.play?.cancel(); row.play = row.n.animate([{ translate: at(from) }, { translate: at(to) }], { duration: Math.max(1, seconds * 1000 / this.rate()), easing: OUT }); }
  drop(row) { const i = this.list.indexOf(row); if (i < 0) return; this.list.splice(i, 1); row.n.remove(); this.list.forEach((r, k) => { const y = k * 100; if (r.y !== y) { this.move(r, [0, r.y], [0, y], (r.y - y) / 100 * .2); r.y = y; } }); this.fill(); }
  layer() { const host = this.host(); let n = host.querySelector(':scope>.play-notes'); if (!n) { n = document.createElement('div'); n.className = 'play-notes'; host.append(n); } return n; }
  clear() { for (const t of this.timers) clearTimeout(t); this.timers.clear(); this.queue = []; for (const r of this.list) r.n.remove(); this.list = []; }
}

/* ── 效果会弹出什么 ── 失去物品、直接设定的数值、长期加成等，原版不提示 */
const icon = n => `<span class="game-icon" style="background-position:${n % 8 / 7 * 100}% ${Math.floor(n / 8) / 7 * 100}%"></span>`, floor1 = v => Math.floor(v * 10 + 1e-6) / 10, amount = v => `<span class="${v > 0 ? 'up' : 'down'}">${v > 0 ? '+' : ''}${floor1(v)}</span>`;
/* 按学段倍数换算时，一倍是多少：以 AttrUnitCfg 为准，资料库里没有这张表时用原版的数值 */
const UNIT = { 0: [2, 4, 6], 1: [1, 2, 3], 2: [1, 2, 3], 3: [2, 3, 4], 4: [1, 2, 3], 7: [5, 10, 15], 10: [2, 4, 6], 11: [1, 1.5, 2], 30: [2, 4, 6], 100: [2, 4, 6], 300: [1, 5, 10], 301: [2, 3, 4], 302: [.5, 1, 1.5], 303: [2, 5, 10], 331: [1, 2, 3], 501: [4, 6, 8], 502: [4, 6, 8], 503: [4, 6, 8], 505: [4, 6, 8], 506: [4, 6, 8], 520: [2, 3, 4], 601: [2, 3, 5], 602: [5, 10, 20], 603: [3, 6, 10], 9006: [2, 4, 6], 9008: [10, 10, 10] };
const unit = (store, id, step) => num((store.ref('AttrUnitCfg', id)?.values || UNIT[id])?.[step] ?? 1), SILENT = new Set([321, 9010]), MOODS = { 1: '高兴', 2: '难过', 3: '愤怒', 4: '专注' };
/* ctx：store 取名字，persons 人物，grade 学段 0 1 2，asset(path) 图片地址 */
function attribute(id, value, { store }) { const row = store.ref('PersonAttrCfg', id), name = row?.name; if (row?.valueInUI === 'int') value = Math.trunc(value); if (!value || SILENT.has(id)) return []; const text = Array.isArray(name) ? name[0] : name || '属性 ' + id, s = Array.isArray(row?.sprite) ? row.sprite[0] : undefined, one = label => ({ html: (s === undefined || s === null ? '' : icon(s)) + esc(label) + amount(value) }); return id === 8 ? [one('精力恢复'), one('精力')] : [one(text)]; }
const face = (p, { asset, grade }) => { const url = (grade > 0 ? p?.url2 : p?.url)?.[0] || p?.url2?.[0] || p?.url?.[0]; return !url ? '' : asset(/^Mods/i.test(url) ? url + '_comic' : 'role_comic/' + url.split('/').pop()); };
function effects(rows, ctx) {
  const { store, persons, grade } = ctx, first = [], last = [], step = Math.max(0, Math.min(2, grade)), name = (t, id) => { const r = store.ref(t, id); return esc(Array.isArray(r?.name) ? r.name[0] : r?.name || r?.title || ''); };
  for (const r of Array.isArray(rows) ? rows : []) {
    const [a, b, c, d] = r.map(Number);
    if (a === 1 && (b === 1 || b === 22)) last.push(...attribute(c, b === 1 ? num(d) : num(d) * unit(store, c, step), ctx));
    else if (a === 20 && (b === 1 || b === 22)) { const v = b === 1 ? num(d) : num(d) * unit(store, 9006, step), p = persons[c]; if (v) first.push({ html: esc(c === -1 ? '已结识人物' : p?.name || '人物 ' + c) + '的好感' + amount(v), icon: c === -1 ? '' : face(p, ctx) }); }
    else if (a === 20 && b === 2) first.push({ html: `${esc(persons[c]?.name || '人物 ' + c)}成为你的${d === 520 ? '恋人' : name('OtherRelationCfg', d) || ['', '熟人', '朋友', '好友', '密友', '挚友', '至交'][d] || '朋友'}` });
    else if (a === 60 && (b === 1 || b === 2)) { const book = store.ref('BookCfg', c), it = book || store.ref('ItemCfg', c); if (it) first.push(book ? { html: '获得书籍' + name('BookCfg', c) } : { html: '获得物品' + esc(it.name || ''), icon: ctx.asset(it.icon || 'item/img_item') }); }   // 是物品还是书籍看编号，与写法无关（AddItem）
    else if (a === 6 && b === 1 && d) first.push({ html: name('SkillCfg', c) + '经验' + amount(d) }); else if (a === 90 && b === 3 && c === 2 && d) first.push({ html: '气氛' + amount(d) });
    else if (a === 70 && b === 1) first.push({ html: '新的目标：' + name('IntentCfg', c) });
    else if (a === 2 && b === 998 && c === 109 && d === 1) first.push({ html: MOODS[num(r[4])] ? '心态转变为' + MOODS[num(r[4])] : '' }); else if (a === 52 && b === 6) first.push({ html: '你和' + esc(window.StudentAgePreviewText?.fill('{521}', { persons, grade }) || '恋人') + '分手了' });
    else if (a === 7 && Math.abs(b) === 2) first.push({ html: `${b > 0 ? '获得' : '失去'}状态“${name('PersonStateCfg', c)}”` }); else if (a === 999 && b === 10) first.push({ html: name('TextCfg', c) });
  }
  return [...first, ...last].filter(n => n.html);
}

/* ── 条件 ── */
/* seen：这次播放经过的 events、options、talks，摆出来过的选项 offered，预览选定的主角性别 gender，以及此刻可能是哪些回合 rounds（所选学段内，事件自己的时间条件允许的）；mode：'yes' 按满足、'no' 按不满足、'ask' 逐次选择。返回 true、false，或 null（需要指定） */
const PAST = { 1: 'events', 2: 'options', 3: 'talks', 30: 'talks' };
function known(row, seen) {
  const [a, b, c, d, times] = row.map(Number); if (a === 999) return b === 1000 ? true : b === 999 ? false : null; if (a === 0 && b === 1) return Math.random() < c; if (a === 1 && b === 99 && seen.gender) return c === seen.gender;
  const time = seen.rounds?.length && window.Desk.when?.([row]); if (time?.timed) { const n = seen.rounds.filter(r => time.rounds.includes(r)).length; return n === seen.rounds.length ? true : n ? null : false; }
  const kind = a === 3 && PAST[Math.abs(b)]; if (!kind) return null;
  // 经过的算发生过；选项摆出来了却没有选，算没选过；其余这次播放里看不出来
  const each = (d > 0 ? [c, d] : [c]).map(id => seen[kind]?.has(id) ? kind === 'events' && times > 1 ? null : true : kind === 'options' && seen.offered?.has(id) ? false : null);
  return b > 0 ? each.includes(true) || (each.includes(null) ? null : false) : each.includes(false) || (each.includes(null) ? null : false);
}
function judge(rows, { seen, mode }) {
  const list = (Array.isArray(rows) ? rows : []).filter(Array.isArray), each = list.map(r => known(r, seen)); if (!list.length) return { ok: true, sure: true, each }; if (each.includes(false)) return { ok: false, sure: true, each: each.map(v => v !== false) }; if (!each.includes(null)) return { ok: true, sure: true, each };
  return { ok: mode === 'ask' ? null : mode !== 'no', sure: false, each: each.map(v => v ?? mode !== 'no'), open: each.map(v => v === null) };
}
/* 选定“满足”或“未满足”之后：看不出来的几条跟着选定的结果走 */
const settle = (verdict, ok) => ({ ...verdict, ok, each: verdict.ok === null ? verdict.each.map((v, i) => verdict.open?.[i] ? ok : v) : verdict.each });

/* ── 条件的文字 ── 一条条件对应 TextCfg 里的一句模板，编号和填入的次序照原版的判定代码；没有写在这里的，原版没有文字，那一行就不出现。
   填入的内容：数字是第几个参数，i 取整，p 写成百分比，u 是推荐值的倍数，k 是学习段位，= 后面是现成的文字；“表@几”是那张表里的名字，带 ! 的在原版里是蓝字，带 & 的还有属性图标 */
const A2 = 'PersonAttrCfg@2', A3 = 'PersonAttrCfg@3', LETTERS = 'F E D C B B+ A A+ S SS SSS'.split(' '), either = (up, down) => r => r[2] === 1 ? [up, 3] : r[2] === -1 ? [down, 3] : null;
const SAY = {
  '0,1': [2077, 'p2'], '333,2': [2077, 'p2'], '1,0': [2034, 'i2', 'i3'], '1,1': [2031, 'i2'], '1,2': [2032, 'i2'], '1,3': [2033, 'i2', 'i3'], '1,12': r => ({ 0: [2035, 'GradeCfg@3'], 1: [2036, 'GradeCfg@3'], '-1': [2037, 'GradeCfg@3'], 101: [2038, 'GradeCfg@3', 'GradeCfg@4'] })[r[2]],
  '2,1': [2058, 'i2'], '2,4': [2063, 'SeasonCfg@2'], '2,8': r => [r[2] === 1 ? 2131 : 2132], '2,10': [2060, 'i2'], '2,11': r => [2062, 'i2', r.length > 3 ? 'i3' : '=0'], '2,20': [2061, 'i2', 'i3'], '2,110': [2100, 'i2', 'i3'], '3,4': [2070, 'ValueviewCfg@2'], '3,-4': [2071, 'ValueviewCfg@2'],
  '4,1': [2039, A2, 3], '4,2': [2040, A2, 3], '4,3': [2041, 3, A2, 4], '4,4': [2042, 2], '4,10': [2039, 'OtherAttrCfg@2', 3], '4,-10': [2040, 'OtherAttrCfg@2', 3], '4,20': [2041, 3, 'OtherAttrCfg@2', 4], '4,11': [2043, A2, A3, 'i4'], '4,12': [2044, A2, A3, 'i4'], '4,21': [2045, A2, A3, 'i4'], '4,22': [2046, A2, A3, 'i4'],
  '4,30': r => r[2] && LETTERS[r[3]] ? [2124, A2 + '&', '=' + LETTERS[r[3]]] : null, '4,40': r => [r[2] > 0 ? 2127 : 2128, A3 + '&', 'PersonCfg@4'], '4,44': [2039, A2, 'u3'], '4,99': [2107, 'i2'], '4,100': [2051, A2, 'i3'], '4,102': [2047, A2, 'PersonCfg@3', A2], '4,300': [2096, A2, 'i3'],
  '4,101': r => r[2] === 1 ? r.length > 4 && r[4] !== -1 ? [2049, A3, 'PersonAttrCfg@4'] : [2048, A3] : r[2] === 2 ? [2050, A3] : null, '4,308': (r, name) => r.length > 4 && name(A2) ? [2039, '=' + Array(r.length - 4).fill(name(A2)).join('或'), 3] : null,
  '5,1': [2098, 'SkillCfg@2', 'i3'], '5,2': [2099, 'SkillCfg@2', 'i3'], '5,3': [2082, 'SkillCfg@2'], '5,-3': [2083, 'SkillCfg@2'], '5,8': r => r[2] === 1 ? [2102, 'AchievementCfg@3'] : r[2] === 10 ? [2103, 3] : null, '5,10': [2084, 2], '5,12': r => [r[2] === 1 ? 2134 : 2135, 'ExploreCfg@3!'],
  '6,0': [2055, 'PersonStateCfg@2'], '6,1': [2054, 'PersonStateCfg@2'], '6,8': r => r[2] === 1 ? [2056, 3] : r[2] === 4 ? [2057, A3, 'PersonAttrCfg@+3'] : null, '6,9': [2094, 'i2'], '6,11': [2097, 'i2'], '6,21': r => [2122, r[2] === -1 ? '=' : 'RenshengguanTypeCfg@2'], '6,22': [2123, 'i2'], '6,-22': [2136, 'i2'], '6,24': [2133, 'RenshengguanTypeCfg@2', 'i3'],
  '7,0': [139, 'PersonCfg@2', 'OtherRelationCfg@3'], '7,1': [2002, 'PersonCfg@2', 3], '7,-1': [2003, 'PersonCfg@2', 3], '7,5': (r, name) => name('PersonCfg@2') ? [2010, 'RelationCfg@2', 'i3'] : null, '7,7': [2007, 2], '7,8': [2008, 'i2'], '7,9': [2009], '7,10': [2006, 3], '7,22': [2027, 'PersonCfg@2'], '7,310': [2129, 'i3'],
  '8,1': [2085, 'PersonStateCfg@2!'], '8,-1': [2086, 'PersonStateCfg@2!'], '8,5': r => [r[2] === 1 ? 2087 : r[2] === 2 ? 2088 : 2089, 'i3'],
  '10,1': r => r[2] ? [2017, 'KnowledgeCfg@2', 3] : [2016, 3], '10,3': [2021, 'i2'], '10,-3': [2019, 'i2'], '10,4': [2022, 'i2'], '10,6': [2023, 'KnowledgeTreeCfg@2'], '10,-6': [2024, 'KnowledgeTreeCfg@2'], '10,7': [2143, 'KnowledgeTreeCfg@2'], '10,8': [2025, 'StudyMethodCfg@2'], '10,10': [2025, 'StudyMethodCfg@2'], '10,-8': [2140, 'StudyMethodCfg@2'], '10,9': [2093, 'i2'], '10,12': [2110, 'i2'], '10,50': [2018, 'i2'], '10,99': [2026, 'k2'], '10,100': [2109, 'k2'], '10,-100': [2020],
  '11,1': [2105], '12,1': (r, name, girl) => [2028, 'ActionCfg@' + (r.length > 4 && girl ? 4 : 2), 'i3'], '12,-1': (r, name, girl) => [2145, 'ActionCfg@' + (r.length > 4 && girl ? 4 : 2), 'i3'], '12,2': r => r[2] === 1 ? [2029, 'ActionCfg@3'] : null, '12,3': r => r[2] === 1 ? [2130, 'i3'] : r[2] === 2 ? [2141, 'ActionCfg@3'] : null, '12,4': [2137, 'i2', 'TextCfg@3!'], '12,5': r => r[3] === -1 ? [2139, 'i2'] : [2138, 'i2', 'i3'], '12,-5': r => r[3] === -1 ? [2154, 'i2'] : [2153, 'i2', 'i3'], '12,7': r => [r[2] === 1 ? 2146 : 2147, 'i3'],
  '13,1': [2079, 'i2'], '13,2': [2081, 'BookCfg@2'], '13,11': [2080, 'i2'], '13,12': [2142, 'i3', 'ItemTypeCfg@2'], '15,1': [2075, 'IntentCfg@2'], '15,-1': [2108, 'IntentCfg@2'], '22,101': either(2116, 2117), '22,104': either(2118, 2119), '22,203': either(2120, 2121), '31,1': r => r[2] === 2 ? [2076] : null,
  '34,4': r => r[2] === 1 ? [2074, 'i3'] : null, '35,1': r => r[2] === 1 ? [2091, 'i3'] : r[2] === 11 ? [2092, 'i3'] : null, '38,1': r => r[2] === 1 || r[2] === 2 ? [2064, 'i3'] : null, '38,2': [2065, 'ItemCfg@2'], '42,1': [2052, 'i2'], '42,2': r => [2053, (r[2] ? 'BasketballPlayerCfg' : 'PersonCfg') + '@2'], '42,3': [2095, 'i2'], '42,200': r => [2101, (r[2] ? 'BadmintonLevelCfg' : 'PersonCfg') + '@2'],
  '52,1': r => [r[2] === 1 ? 2112 : 2111], '52,2': r => [r[2] === 1 ? 2113 : 2114, 'PersonCfg@3'], '60,1': [2011, 'ItemCfg@2'], '60,-1': [2011, 'ItemCfg@2'], '60,2': [2011, 'BookCfg@2'], '60,-2': [2011, 'BookCfg@2'], '60,3': [2012, 'i2'], '60,4': [2013, 'i2'], '60,5': [2014, 'i2'], '60,7': [2152, 'ItemCfg@2!', 'i3'], '60,20': [2015, 'i2'], '60,40': [2115, 'ItemCfg/BookCfg@2', 'i3'],
  '100,1': [2039, 'OtherAttrCfg@2', 3], '100,2': [2040, 'OtherAttrCfg@2', 3], '100,3': [2041, 3, 'OtherAttrCfg@2', 4], '101,1': [2090, 'FuncCfg@2'], '200,1': [2104, 'HonorRankCfg@2!'], '200,15': [2144, 'i2', 'i3'], '999,2': r => [r[2] > 0 ? 2148 : 2150], '999,3': r => [r[2] > 0 ? 2149 : 2151], '999,999': [187]
};
/* 这几类在原版里不分满足与否，文字不变色；悬停说明里连 √ 和 × 也没有 */
const flat = r => [0, 42, 101, 333, 999].includes(r[0]) || r[0] === 1 && r[1] === 12;
/* 资料库里没有的表：年级、季节等写在这里，知识、学习方法、成就等取条件选单里列出的名字（“小学语文·拼音”只要后半截） */
const OWN = { GradeCfg: '幼儿园 一年级 二年级 三年级 四年级 五年级 六年级 初一 初二 初三 高一 高二 高三'.split(' '), SeasonCfg: ['', '春', '夏', '秋', '冬'], OtherAttrCfg: ['', '年级'] }, RANKS = '垫底 末游 下游 中游 上游 尖子 顶尖 卓越 学霸 学神 传奇'.split(' ');
const listed = (row, i) => { const L = window.Desk.logic, t = L?.find('cond', row), p = t && L.param(t, i), hit = [...(p?.suggest || []), ...(p?.options || [])].find(o => Array.isArray(o) && Number(o[0]) === Number(row[i])); return hit ? String(hit[1]).split('·').pop() : null; };
/* 推荐值每个回合不同（AttrUnitCondCfg），这里取各年级开学那个回合的。年级看事件前提里写的，没有写就是所选学段的第一年 */
const NORM = [10, 10, 21, 40, 63, 92, 124, 160, 240, 380, 570, 800, 1040], gradeOf = store => num((store.doc?.events?.[store.S?.event]?.condition || []).find(r => Number(r?.[0]) === 1 && Number(r[1]) === 12 && Number(r[2]) >= 0)?.[3]) || [1, 7, 10][store.S?.grade] || 7;
/* rich 为真时返回带蓝字和图标的网页片段，否则是纯文字 */
function phrase(row, store, rich) {
  const r = row.map(Number), pure = v => rich ? esc(v) : v;
  const name = key => { const [tables, spot] = key.replace(/[!&]$/, '').split('@'), i = Number(spot.replace('+', '')), id = num(r[i]) + (spot[0] === '+' ? 1 : 0); for (const table of tables.split('/')) { const x = store.ref(table, id), n = Array.isArray(x?.name) ? x.name[0] : x?.name || x?.title || x?.text || OWN[table]?.[id]; if (n) return String(n); } return OWN[tables] ? null : listed(row, i); };
  const put = v => {
    if (v[0] === '=') return pure(v.slice(1)); const [, how, at] = /^([ipuk]?)(\d)$/.exec(v) || [], n = r[at], g = at && gradeOf(store);
    if (at) return !Number.isFinite(n) ? null : how === 'i' ? String(Math.trunc(n)) : how === 'p' ? Math.round(n * 1000) / 10 + '%' : how === 'u' ? String(Math.floor(n * NORM[g])) : how === 'k' ? n <= (g < 7 ? 6 : g < 10 ? 8 : 10) ? RANKS[n] : null : String(n);
    const said = name(v); if (!said || !rich || !/[!&]$/.test(v)) return said && pure(said); const pic = v.endsWith('&') ? store.ref('PersonAttrCfg', r[v.split('@')[1][0]])?.sprite?.[0] : null; return (pic == null ? '' : icon(pic)) + `<span style="color:#0070ff">${esc(said)}</span>`;
  };
  const entry = SAY[r[0] + ',' + r[1]], want = typeof entry === 'function' ? entry(r, name, Number(store.doc?.protagonistGender) === 2) : entry, line = want && (x => x?.text || x?.name)(store.ref('TextCfg', want[0])); if (!line) return '';
  const values = want.slice(1).map(put); return values.some(v => v === null || v === undefined) ? '' : pure(line).replace(/\{(\d)\}/g, (all, i) => values[i] ?? all);
}
const say = (row, store) => Array.isArray(row) ? phrase(row, store, false) : '';
/* 悬停说明里的一行，没有文字时是 null */
const tip = (row, ok, store) => { const text = Array.isArray(row) ? phrase(row, store, true) : ''; return !text ? null : { html: flat(row.map(Number)) ? text : `<span style="color:${ok ? '#0d9300' : '#ff0000'}">${ok ? '√' : '×'}${text}</span>` }; };
/* 作者写的提示文字可以带颜色等标记 */
const styled = text => { const T = window.StudentAgePreviewText; if (!T || !/<|\n/.test(text)) return esc(text); const box = document.createElement('span'); T.render(box, text, { size: 32 }); return box.innerHTML; };
/* 判定之后弹出的提示：没有写提示文字时，只有属性、性格、状态、学习这几类会弹 */
function checks(rows, text, verdict, { store }) {
  const list = (Array.isArray(rows) ? rows : []).filter(Array.isArray), note = String(text ?? '').trim(), mark = (ok, html) => ({ html: `<span class="${ok ? 'up' : 'down'}">${ok ? '√' : '×'} ${html}</span>` });
  if (!list.length) return note && !/^x/.test(note) ? [{ html: styled(note) }] : []; if (/^x/.test(note)) return []; if (note && note !== '1') return [mark(verdict.ok, styled(note))];
  return list.flatMap((r, i) => { if (!note && ![4, 6, 8, 10].includes(Number(r[0]))) return []; const html = phrase(r, store, true), ok = verdict.each[i]; return !html ? [] : flat(r.map(Number)) ? [{ html: `<span class="${ok ? 'up' : 'down'}">${ok ? '√' : '×'} </span>${html}` }] : [mark(ok, html)]; });
}
/* 名字用得到的表，进预览时一次读好 */
const TABLES = ['TextCfg', 'PersonAttrCfg', 'AttrUnitCfg', 'ItemCfg', 'BookCfg', 'ItemTypeCfg', 'IntentCfg', 'ActionCfg', 'SkillCfg', 'ExploreCfg', 'FuncCfg', 'PersonStateCfg', 'RenshengguanTypeCfg', 'RelationCfg', 'OtherRelationCfg'];
window.StudentAgeNotes = { Notes, effects, attribute, judge, settle, checks, say, tip, icon, unit, TABLES };
})();
