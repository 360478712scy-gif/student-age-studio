/* 编辑台的数据：一个模组的全部修改只有一份，每个页面打开时读写的都是它，所以换页面不用保存，一次保存写入全部。
   行数据从不就地修改，每次改动复制出新的一行；撤销按行退回，中途从磁盘读到新内容也不受影响。 */
(() => {
'use strict';
const D = window.Desk, { api } = D;
const own = Object.hasOwn;
const originals = { stamp: '', tables: {} };   // 原版行在这个窗口里只取一次

function put(row, path, value) {
  if (!path.length) return value;
  const [head, ...rest] = path, copy = Array.isArray(row) ? row.slice() : row && typeof row === 'object' ? { ...row } : /^\d+$/.test(head) ? [] : {};
  copy[head] = put(copy[head], rest, value); return copy;
}
const dig = (row, path) => path.reduce((v, k) => v === null || v === undefined ? undefined : v[k], row);
const parts = path => Array.isArray(path) ? path.map(String) : String(path).split('.');
const same = (a, b) => a === b || JSON.stringify(a) === JSON.stringify(b);
/* 同一行两边都改过时按字段合并：自己改过的字段用自己的，其余用新读到的 */
const plain = v => !!v && typeof v === 'object' && !Array.isArray(v);
function merge(base, mine, fresh) {
  if (!plain(base) || !plain(mine) || !plain(fresh) || same(base, fresh)) return mine; const out = { ...fresh };
  for (const k of new Set([...Object.keys(base), ...Object.keys(mine)])) if (!same(mine[k], base[k])) { if (k in mine) out[k] = meet(k, base[k], mine[k], fresh[k]); else delete out[k]; } return answers(base, mine, fresh, out);
}
/* 一个字段两边都改过：带 key 的列表按项合并，对象逐项合并，条数没变的文字列表逐条合并，其余以自己的为准（与 save_all.py 的 _meet 相同） */
function meet(k, a, b, c) {
  if (same(a, c) || same(b, c)) return b; if (keyed(a, b, c)) return weave(a, b, c); if (WOVEN.has(k) && listed(a, b, c)) return weave(...[a, b, c].map(v => v.map(x => ({ key: JSON.stringify(x) })))).map(x => JSON.parse(x.key));
  return plain(a) && plain(b) && plain(c) ? merge(a, b, c) : paired(a, b, c) ? b.map((x, i) => same(x, a[i]) ? c[i] : meet('', a[i], x, c[i])) : b;
}
/* 写给玩家或作者看的文字，不含素材路径、颜色和编号 */
const CODE = /^(#[\da-f]{3,8}|[-+\d.,:\s]+|https?:\S+|(?=\S*(\d|_|[/\\]\S*[/\\]))[\w.()-]+([/\\][\w.()-]+)+|\S+\.(png|jpe?g|webp|gif|bmp|mp3|ogg|wav|m4a|aac|flac|mp4|webm|json|txt|bytes))$/i;
const worded = v => typeof v === 'string' ? !!v.trim() && !CODE.test(v.trim()) : Array.isArray(v) ? v.some(worded) : plain(v) && Object.values(v).some(worded);
const paired = (...lists) => lists.every(v => Array.isArray(v) && v.length === lists[0].length) && lists.some(worded);
/* 合并时以 mine 为准，fresh 里因此没有留下的文字：[[位置, 那一版], …]。各章等带 key 的内容，位置里写它的 key（与 save_all.py 的 overlaps 相同） */
function overlaps(base, mine, fresh, path = []) {
  const out = [], look = (a, b, c, at) => {
    if (same(a, b) || same(a, c) || same(b, c) || !worded(c)) return;
    if (Array.isArray(a) && keyed(a, b, c)) { for (const x of c) { const [y, z] = [b, a].map(v => v.find(o => o.key === x.key)); if (y && z) out.push(...overlaps(z, y, x, [...at, x.key])); } return; }
    if (plain(a) && plain(b) && plain(c)) out.push(...overlaps(a, b, c, at)); else if (paired(a, b, c)) c.forEach((x, i) => look(a[i], b[i], x, [...at, i])); else out.push([at, c]);
  };
  if (plain(mine) && plain(fresh)) for (const k of Object.keys(fresh)) look(base?.[k], mine[k], fresh[k], [...path, k]); return out;
}
const step = (v, k) => Array.isArray(v) && typeof k === 'string' ? v.find(x => x?.key === k) : v?.[k], spot = (row, path) => path.reduce(step, row);
/* 同样的位置换成另一段内容，返回新的一份；位置已经不在时原样返回 */
function setSpot(v, [k, ...rest], value) { if (k === undefined) return value; const at = Array.isArray(v) && typeof k === 'string' ? v.findIndex(x => x?.key === k) : k, copy = Array.isArray(v) ? v.slice() : { ...v }; if (at === -1 || Array.isArray(v) && at >= v.length) return v; copy[at] = setSpot(copy[at], rest, value); return copy; }
/* 对话的选项：两边新增的都保留。最后一句保存时会自动补上“确定”，它不是作者写的选项，另一边在这一句后面接了内容时让位（与 save_all.py 的 _answers 相同） */
const CLOSING = new Set([1, 10, 11, 12, -11]), choices = r => Array.isArray(r.option) ? r.option.filter(id => !CLOSING.has(Number(id))) : [];
function answers(base, mine, fresh, out) {
  if (!Array.isArray(mine.option) || !Array.isArray(fresh.option) || same(mine.option, fresh.option)) return out; const [a, b, c] = [base, mine, fresh].map(choices); if (!listed(a, b, c)) return out;
  const all = weave(...[a, b, c].map(v => v.map(x => ({ key: JSON.stringify(x) })))).map(x => JSON.parse(x.key)); if (all.length || out.nextTalk?.length) out.option = all; return out;
}
/* 每一项都带 key 的列表（大纲的各章）按项合并：谁改了哪一章都保留，顺序以挪动过的一边为准（与 save_all.py 的 _woven 相同） */
const keyed = (...lists) => lists.every(v => Array.isArray(v) && v.every(x => plain(x) && x.key) && new Set(v.map(x => x.key)).size === v.length);
/* 剧情线里的事件、动态下的评论、行动触发的事件、对话夹里的对话同理：两边各自加入、移出的都算数（与 save_all.py 的 WOVEN 相同） */
const WOVEN = new Set(['events', 'comments', 'evts', 'talkIds']);
const listed = (...lists) => lists.every(v => Array.isArray(v) && v.every(x => typeof x === 'number' || Array.isArray(x)) && new Set(v.map(x => JSON.stringify(x))).size === v.length);
function weave(base, mine, fresh) {
  const [old, mineBy, now] = [base, mine, fresh].map(v => new Map(v.map(x => [x.key, x]))), parts = new Map();
  for (const [k, x] of now) if (mineBy.has(k) || !same(x, old.get(k))) parts.set(k, x);
  for (const [k, x] of mineBy) if (!old.has(k) || !same(x, old.get(k))) parts.set(k, old.has(k) && now.has(k) ? merge(old.get(k), x, now.get(k)) : x);
  const moved = !same([...old.keys()].filter(k => mineBy.has(k)), [...mineBy.keys()].filter(k => old.has(k))), [first, second] = moved ? [mineBy, now] : [now, mineBy], order = [...first.keys()].filter(k => parts.has(k));
  for (const keys of [[...second.keys()], [...parts.keys()]]) keys.forEach((k, n) => { if (!parts.has(k) || order.includes(k)) return; const before = keys.slice(0, n).findLast(x => order.includes(x)); order.splice(before === undefined ? 0 : order.indexOf(before) + 1, 0, k); });
  return order.map(k => parts.get(k));
}
/* 底下换成新读到的内容，自己改过的行仍然留在上面。lost(行, 几处文字)：与别处改了同一段文字、没有留下的那一版 */
function rebase(base = {}, mine = {}, fresh = {}, orig = {}, lost = null) {
  if (base === mine) return fresh; const out = { ...fresh };
  for (const k of Object.keys(mine)) if (mine[k] !== base[k] && !same(mine[k], base[k])) { const old = base[k] || orig[k]; if (lost && old && k in fresh) lost(k, overlaps(old, mine[k], fresh[k])); out[k] = k in fresh ? merge(old, mine[k], fresh[k]) : mine[k]; }
  for (const k of Object.keys(base)) if (!(k in mine)) delete out[k]; return joined(base, mine, fresh, out);
}
/* 短信：两边都在同一句后面接了新内容时，这里写的在前，另一处的接在它后面（与 save_all.py 的 _joined 相同） */
const after = r => Array.isArray(r?.next) ? r.next.map(Number) : [];
function joined(base, mine, fresh, out) {
  for (const k of Object.keys(mine)) {
    const old = base[k], a = mine[k], b = fresh[k]; if (!old || !b || a === old || !Array.isArray(a.next) || same(after(old), after(a)) || same(after(old), after(b)) || same(after(a), after(b)) || !after(a).length || !after(b).length) continue;
    const seen = new Set(); for (let id = after(a)[0]; out[id] && !seen.has(id); id = after(out[id])[0]) { seen.add(id); if (after(b).includes(id)) break; const next = after(out[id]); if (!next.length || same(next, after(old))) { out[id] = { ...out[id], next: b.next.slice() }; break; } }
  }
  return out;
}
const lay = (rows, patch) => { const out = { ...rows }; for (const [k, v] of Object.entries(patch.set || {})) out[k] = patch.base?.[k] && rows?.[k] ? merge(patch.base[k], v, rows[k]) : v; for (const k of patch.remove || []) delete out[k]; return out; };

const works = new Map();
/* 编辑器自己的说明：不进入游戏，提到的编号由各自的页面处理。BESIDE 里的与所属内容编号相同 */
const NOTES = new Set(['EventFolderCfg', 'EventNoteCfg', 'SwitchNoteCfg', 'StoryOutlineCfg', 'PersonOutfitCfg', 'PersonRomanceCfg']), BESIDE = { ToggleCfg: ['SwitchNoteCfg'], PersonCfg: ['PersonOutfitCfg', 'PersonRomanceCfg'] };
/* 跟着所属内容走的行：编号相同的，和编号由它推出的（所属编号 × 几 + 序号）。与 record_ids.py 的 CHILDREN、DERIVED 相同 */
const SAME = { PersonCfg: ['PersonGrowCfg', 'KZoneProfileCfg', 'BirthdayPaintGuessCfg', 'LoveVindicateRateCfg', 'LoveBadmintonCfg', ...BESIDE.PersonCfg], ActionCfg: ['ActionEvtCfg'], ItemCfg: ['ShopCfg', 'DIYCfg'], BookCfg: ['ShopCfg'], ToggleCfg: BESIDE.ToggleCfg }, UNDER = { KZoneContentCfg: [['KZoneCommentCfg', 100]], PersonCfg: [['ModFaceCfg', 1000], ['LoveDrawCfg', 100], ['LoveRibbonCfg', 100]] };
const UNDER_OF = Object.fromEntries(Object.values(UNDER).flat());
/* 行里提到的编号由后端改写，剧本里还没保存的句子也一样 */
async function refer(project, w, moved) {
  const ids = [...new Set(Object.values(moved).flatMap(m => Object.keys(m)))]; if (!ids.length) return; const pattern = new RegExp('(?<![0-9])(' + ids.join('|') + ')(?![0-9])'), rows = w.referring(pattern);
  if (rows.length) (await api('ids/loose', { projectId: project.id, mappings: moved, loose: rows.map(([t, r]) => [t, r]) })).loose.forEach((v, i) => rows[i][2](v)); if (String(window.STUDIO_CURRENT_PROJECT?.()) === w.id) await window.STUDIO_STORY?.refer?.(moved, pattern);
}
/* 上次读取之后换过的编号，逐次补上 */
async function follow(project, w, count) {
  if (count < w.moves) { w.moves = count; return; }   // 服务重新启动过，从头计数
  for (const moved of (await api('ids/moves?' + new URLSearchParams({ projectId: project.id, after: w.moves }))).moves) {
    const aside = w.aside(moved); if (Object.keys(aside).length) { w.carry(aside); await refer(project, w, aside); }
    w.carry(moved); w.moves++; await refer(project, w, moved);
  }
}
class Work {
  constructor(id) { this.id = id; this.revision = null; this.base = {}; this.now = {}; this.orig = {}; this.meta = {}; this.past = []; this.future = []; this.depth = 0; this.cache = {}; this.listeners = new Set(); this.unreadable = new Set(); this.saves = 0; this.doubt = null; this.lost = new Map(); }
  static of(id) { let w = works.get(String(id)); if (!w) works.set(String(id), w = new Work(String(id))); return w; }
  static drop(id) { works.delete(String(id)); }
  /* 从磁盘读到一张表 */
  take(t, rows, sent = {}) {
    if (!own(this.now, t)) { this.now = { ...this.now, [t]: rows }; this.base = { ...this.base, [t]: rows }; return; }
    const mine = this.now[t], old = this.base[t] || {}; this.follow(t, old, old, rows); this.now = { ...this.now, [t]: rebase(old, mine, rows, this.orig[t], this.miss(t)) }; this.base = { ...this.base, [t]: this.apart(t, rows, mine, k => !(k in old) && !(k in sent)) };
  }
  /* 别处把 from 改成了 now：撤销记录里没有动过的字段跟着换。这样退回这里的一步时，回到别处现在的内容，不是它改之前的。
     换过以后前后相同的一步已经没有可以退回的内容，不再留着，否则撤销只报一声却没有变化 */
  follow(t, was, from, now) {
    if (from === now) return; const idle = new Set(); for (const e of [...this.past, ...this.future]) for (const r of e.rows) {
      const k = r[1], old = r[0] === t && (was[k] || this.orig[t]?.[k]), a = from[k] || old, b = now[k]; if (!old || !b || a === b || same(a, b)) continue;
      for (const i of [2, 3]) if (r[i]) { const x = r[i] = { ...r[i] }; for (const f of new Set([...Object.keys(a), ...Object.keys(b)])) if (!same(a[f], b[f])) { const v = same(x[f], old[f]) ? b[f] : meet(f, old[f], x[f], b[f]); if (v === undefined) delete x[f]; else x[f] = v; } }
      if (r[2] && r[3] && same(r[2], r[3])) idle.add(r);
    }
    if (idle.size) for (const steps of [this.past, this.future]) for (let i = steps.length; i--;) { const e = steps[i], left = e.rows.filter(r => !idle.has(r)); if (left.length) e.rows = left; else if (e.rows.length) steps.splice(i, 1); }
  }
  /* ── 另一版 ── 与别处改了同一段文字、还没有保存的地方。保存时一起交给后端留存；改回去了就不算 */
  miss(t) { return (k, list) => { for (const [path, other] of list) this.lost.set([t, k, JSON.stringify(path)].join('|'), { t, k, path, other }); }; }
  replaced() {
    return [...this.lost].flatMap(([key, x]) => { const row = this.now[x.t]?.[x.k], old = this.base[x.t]?.[x.k] || this.orig[x.t]?.[x.k], kept = spot(row, x.path); return !row || !old || same(kept, spot(old, x.path)) || same(kept, x.other) ? [] : [{ key, table: x.t, id: x.k, path: x.path, other: x.other, kept: kept ?? '' }]; });
  }
  /* 已保存的内容换了编号（在本窗口或另一个窗口改的）：底稿、未保存的行和撤销记录都换到新编号上，免得旧内容写回原来的编号，或写到互换过来的另一条上 */
  carry(moved) {
    const all = { ...moved }; for (const [t, more] of Object.entries(BESIDE)) if (moved[t]) for (const x of more) all[x] = moved[t];
    const to = (t, k) => own(all, t) && own(all[t], k) ? String(all[t][k]) : k, made = new Map(), turn = (t, k, r) => { if (!r || to(t, k) === k) return r; if (!made.has(r)) made.set(r, { ...r, id: Number(to(t, k)) }); return made.get(r); };
    const shift = tables => Object.fromEntries(Object.entries(tables).map(([t, rows]) => [t, own(all, t) ? Object.fromEntries(Object.entries(rows).map(([k, r]) => [to(t, k), turn(t, k, r)])) : rows]));
    this.now = shift(this.now); this.base = shift(this.base); this.cache = {}; if (this.doubt) this.doubt = shift(this.doubt);
    if (this.lost.size) this.lost = new Map([...this.lost.values()].map(x => { x.k = to(x.t, x.k); return [[x.t, x.k, JSON.stringify(x.path)].join('|'), x]; }));
    const page = window.DeskHost?.page, t = page?.def?.table; if (page?.s?.w === this && t && page.id != null && to(t, String(page.id)) !== String(page.id)) page.id = typeof page.id === 'number' ? Number(to(t, String(page.id))) : to(t, String(page.id));
    for (const e of [...this.past, ...this.future]) for (const r of e.rows) { const k = r[1]; r[1] = to(r[0], k); for (const i of [2, 3]) r[i] = turn(r[0], k, r[i]); }
  }
  /* 别处改号的去处，可能正被这里新写、还没保存的一条占着，或在撤销记录里占着。先给这里的另取空号，连同属于它的各行一起，两边才都留得下 */
  aside(moved) {
    const out = {}, steps = [...this.past, ...this.future], child = new Set([...Object.values(SAME).flat(), ...Object.values(UNDER).flat().map(([t]) => t)]);
    const held = t => new Set([...Object.keys(this.now[t] || {}), ...Object.keys(this.base[t] || {}), ...steps.flatMap(e => e.rows.filter(r => r[0] === t).map(r => r[1]))].filter(k => /^[0-9]+$/.test(k)).map(Number));
    const set = (t, a, b) => { (out[t] ??= {})[a] = b; };
    for (const t of Object.keys(moved).sort((a, b) => child.has(a) - child.has(b))) {
      const from = new Set(Object.keys(moved[t]).map(Number)), into = new Set(Object.values(moved[t]).map(Number)), mine = held(t), clash = [...mine].filter(k => into.has(k) && !from.has(k) && !own(out[t] || {}, k)); if (!clash.length) continue;
      const used = new Set([...mine, ...from, ...into, ...Object.values(out[t] || {}), ...Object.keys(this.orig[t] || {}).map(Number)]), size = UNDER_OF[t] || 0;
      if (t === 'PhoneMsgCfg') for (const block of new Set(clash.map(k => Math.floor(k / 1000)))) {   // 一段短信整段换
        const taken = new Set([...used].map(k => Math.floor(k / 1000))); let to = block + 1; while (taken.has(to)) to++; for (const k of mine) if (Math.floor(k / 1000) === block && !from.has(k)) { set(t, k, to * 1000 + k % 1000); used.add(to * 1000 + k % 1000); }
      } else if (t === 'EndingPartCfg') for (const k of clash.sort((a, b) => a - b)) {   // 一个结局的各段编号相连，整段换到后面
        if (own(out[t] || {}, k)) continue; const part = n => mine.has(n) && !from.has(n); let first = k, last = k; while (part(first - 1)) first--; while (part(last + 1)) last++; const start = Math.floor(Math.max(...used) / 100) * 100 + 101; for (let n = first; n <= last; n++) { set(t, n, start + n - first); used.add(start + n - first); }
      } else for (const k of clash) { let to = k + 1; while (used.has(to) || size && Math.floor(to / size) !== Math.floor(k / size)) { if (size && Math.floor(to / size) !== Math.floor(k / size)) to = Math.floor(k / size) * size; to++; if (to === k) throw Error('没有可用的编号。'); } used.add(to); set(t, k, to); }
      for (const c of SAME[t] || []) for (const k of held(c)) if (own(out[t], k)) set(c, k, out[t][k]);
      for (const [c, n] of UNDER[t] || []) for (const k of held(c)) if (own(out[t], Math.floor(k / n))) set(c, k, out[t][Math.floor(k / n)] * n + k % n);
    }
    return out;
  }
  /* 未保存的行和撤销记录里提到这些编号的行，连同放回去的办法。其间又改过的不再放回 */
  referring(pattern) {
    const out = [], add = (t, row, put) => { if (row && /Cfg$/.test(t) && !NOTES.has(t) && pattern.test(JSON.stringify(row))) out.push([t, row, put]); };
    for (const [t, c] of Object.entries(this.patch())) for (const [k, row] of Object.entries(c.set)) add(t, row, v => { if (this.now[t]?.[k] === row) this.now = { ...this.now, [t]: { ...this.now[t], [k]: v } }; });
    for (const e of [...this.past, ...this.future]) for (const r of e.rows) for (const i of [2, 3]) { const row = r[i]; add(r[0], row, v => { if (r[i] === row) r[i] = v; }); }
    return out;
  }
  /* 这里新增、还没保存的行，编号恰好被别处新增的另一行占用：它仍算新增，保存时由后端改用空号，两边都保留。内容相同也是两行 */
  apart(t, rows, mine, fresh) { const hit = Object.keys(mine).filter(k => k in rows && !this.orig[t]?.[k] && fresh(k)); if (!hit.length) return rows; const out = { ...rows }; for (const k of hit) delete out[k]; return out; }
  /* 草稿里的修改接到刚读入的内容上。草稿中没有原样可比、名称也不同的，是两处各自新增的内容 */
  /* 草稿里新增的一条与磁盘上的编号、名称都相同：是同一条，两边写进列表里的内容都留下 */
  lay(t, patch) {
    const rows = this.base[t] || {}, set = { ...patch.set }; for (const k of Object.keys(set)) if (!patch.base?.[k] && plain(rows[k]) && plain(set[k]) && D.nameOf(set[k]) === D.nameOf(rows[k])) set[k] = merge(Object.fromEntries(Object.keys(set[k]).filter(f => Array.isArray(set[k][f]) && Array.isArray(rows[k][f])).map(f => [f, []])), set[k], rows[k]);
    for (const [k, base] of Object.entries(patch.base || {})) if (set[k] && this.now[t]?.[k]) this.miss(t)(k, overlaps(base, set[k], this.now[t][k]));
    this.now = { ...this.now, [t]: lay(this.now[t], { ...patch, set }) }; if (/Cfg$/.test(t)) this.base = { ...this.base, [t]: this.apart(t, rows, set, k => !patch.base?.[k] && D.nameOf(set[k]) !== D.nameOf(rows[k])) }; }
  /* 后端给新增的行换了编号：当前内容、送出的内容和撤销记录一起换 */
  renumber(moved, sent) {
    const shift = (t, rows) => rows && Object.fromEntries(Object.entries(rows).map(([k, r]) => own(moved[t], k) ? [String(moved[t][k]), { ...r, id: moved[t][k] }] : [k, r])), out = { ...sent }; this.now = { ...this.now };
    for (const t of Object.keys(moved)) { this.now[t] = shift(t, this.now[t]); out[t] = shift(t, sent[t]); }
    for (const e of [...this.past, ...this.future]) for (const r of e.rows) if (own(moved[r[0]] || {}, r[1])) { const id = moved[r[0]][r[1]]; r[1] = String(id); for (const i of [2, 3]) if (r[i]) r[i] = { ...r[i], id }; }
    return out;
  }
  /* 这张表还没保存的改动：{ set: { 编号: 行 }, remove: [编号], base: { 编号: 改之前的行 } }，没有就是 null。
     有了改之前的行，别处同时改了同一条时才知道该保留哪些字段 */
  changes(t) {
    const a = this.base[t] || {}, b = this.now[t] || {}, hit = this.cache[t]; if (a === b) return null; if (hit && hit.a === a && hit.b === b) return hit.out;
    const set = {}, remove = []; for (const k of Object.keys(b)) if (a[k] !== b[k] && !same(a[k], b[k])) set[k] = b[k]; for (const k of Object.keys(a)) if (!(k in b)) remove.push(k);
    const old = {}; for (const k of Object.keys(set)) if (a[k]) old[k] = a[k]; const out = remove.length || Object.keys(set).length ? { set, remove, base: old } : null; this.cache[t] = { a, b, out }; return out;
  }
  patch() { const out = {}; for (const t of Object.keys(this.now)) { const c = this.changes(t); if (c) out[t] = c; } return out; }
  get dirty() { return Object.keys(this.now).some(t => this.changes(t)); }
  tell() { if (this.lost.size) { const left = new Set(this.replaced().map(x => x.key)); for (const key of [...this.lost.keys()]) if (!left.has(key)) this.lost.delete(key); } for (const f of this.listeners) f(this); }
  edit(fn, label, key, where) {
    if (this.depth) return fn(); const before = this.now; let out; this.depth++;
    try { out = fn(); } catch (e) { this.now = before; throw e; } finally { this.depth--; }
    if (this.now === before) return out; const rows = [];
    for (const t of Object.keys(this.now)) { const a = before[t] || {}, b = this.now[t]; if (a === b) continue; for (const k of Object.keys(b)) if (a[k] !== b[k]) rows.push([t, k, a[k], b[k]]); for (const k of Object.keys(a)) if (!(k in b)) rows.push([t, k, a[k], undefined]); }
    if (rows.length && label !== null) {
      const last = this.past.at(-1), time = Date.now();
      if (key && last?.key === key && time - last.time < 1200 && !this.future.length) { for (const [t, k, a, b] of rows) { const old = last.rows.find(r => r[0] === t && r[1] === k); if (old) old[3] = b; else last.rows.push([t, k, a, b]); } last.time = time; }
      else { this.past.push({ rows, label, key, where, time }); if (this.past.length > 200) this.past.shift(); } this.future = []; const S = window.STUDIO_DOC?.S; if (S && String(S.project?.id) === this.id && !where?.join) S.redo = [];
    }
    this.tell(); return out;
  }
  /* 剧情里的一步是在别的页面上做的：这里留一个位置，撤销和重做时在那一页上一起动 */
  tie(label, where) { this.past.push({ rows: [], label, key: null, where, time: Date.now() }); if (this.past.length > 200) this.past.shift(); this.future = []; this.tell(); }
  step(back) {
    const from = back ? this.past : this.future, to = back ? this.future : this.past, e = from.pop(); if (!e) return null; const now = { ...this.now }, fresh = new Set();
    // 只退回这一步改过的字段：之后别处填进来的内容不会一起消失
    for (const [t, k, a, b] of e.rows) { if (!fresh.has(t)) { now[t] = { ...now[t] }; fresh.add(t); } const v = back ? a : b, from = back ? b : a, at = now[t][k]; if (v === undefined) delete now[t][k]; else now[t][k] = at && from && !same(at, from) ? merge(from, v, at) : v; }
    this.now = now; e.key = null; to.push(e); this.tell(); return e;
  }
  /* 磁盘已写好：把写下去的内容当作新的底，保存期间继续改的仍算未保存 */
  settle(sent, tables, revision) { this.saves++; for (const [t, rows] of Object.entries(tables)) { for (const [key, x] of [...this.lost]) if (x.t === t) this.lost.delete(key); if (sent[t]) this.follow(t, this.base[t] || {}, sent[t], rows); this.now = { ...this.now, [t]: rebase(sent[t], this.now[t], rows, {}, this.miss(t)) }; this.base = { ...this.base, [t]: rows }; } if (revision) this.revision = revision; this.tell(); }
  /* 送出过、但没有得到答复的行：磁盘上与送出的相同就是写好了 */
  wrote(t, sent, disk) { const base = { ...this.base[t] }; for (const k of Object.keys(sent)) if (sent[k] !== base[k] && k in disk && Object.keys(sent[k]).every(f => same(sent[k][f], disk[k][f]))) base[k] = disk[k]; this.saves++; this.base = { ...this.base, [t]: base }; this.take(t, disk, sent); this.tell(); }
  discard() { this.now = { ...this.base }; this.past = []; this.future = []; this.lost.clear(); this.tell(); }
}

class Store {
  constructor(project) { this.project = project; this.w = Work.of(project.id); this.refs = {}; this.own = {}; this.warnings = []; this.wait = new Map(); this.readOnly = !!(project.readOnly || project.readonly); this.onChange = () => {}; this.talkNames = {}; }
  get now() { return this.w.now; } set now(v) { this.w.now = v; }
  get base() { return this.w.base; } set base(v) { this.w.base = v; }
  get orig() { return this.w.orig; } get meta() { return this.w.meta; }
  get past() { return this.w.past; } get future() { return this.w.future; }
  get revision() { return this.w.revision; } set revision(v) { this.w.revision = v; }
  get depth() { return this.w.depth; }
  static async open(project, tables, refs = []) { const s = new Store(project); await s.load(tables, refs); return s; }
  async load(tables, refs = []) {
    const known = originals.stamp ? originals.stamp + ':' + Object.keys(originals.tables).join(',') : '', saves = this.w.saves;
    const data = await api('bench?' + new URLSearchParams({ projectId: this.project.id, tables: tables.join(','), refs: refs.filter(r => !tables.includes(r)).join(','), known })); if (this.w.saves !== saves) return this.load(tables, refs);   // 读取期间保存过，读到的可能是保存前的内容
    if (this.w.moves === undefined) this.w.moves = data.moves ?? 0; else if (this.w.following || (data.moves ?? 0) !== this.w.moves) { await (this.w.following ||= follow(this.project, this.w, data.moves ?? 0).finally(() => { this.w.following = null; })); return this.load(tables, refs); }
    if (originals.stamp !== data.stamp) { originals.stamp = data.stamp; originals.tables = {}; }
    this.revision = data.revision; this.tables = tables; this.warnings = [];
    for (const [t, d] of Object.entries(data.tables)) {
      if (d.original) originals.tables[t] = d.original; d.unreadable ? this.w.unreadable.add(t) : this.w.unreadable.delete(t);
      this.orig[t] = originals.tables[t] || {}; this.w.take(t, d.local); this.meta[t] = { label: d.label, fields: d.fields, fixed: d.editExistingOnly, hidden: new Set(d.hidden || []) }; this.warnings.push(...d.warnings);
    }
    D.save?.link?.();   // 剧情里刚改过、还没保存的行接到这一页上，之后只在这里改
    this.takeRefs(data.refs); dispatchEvent(new CustomEvent('desk-read', { detail: { project: this.project.id, tables } }));
  }
  takeRefs(refs) {
    for (const [t, rows] of Object.entries(refs)) {
      if (t.endsWith(':own')) { this.own[t.slice(0, -4)] = new Set(rows); continue; }
      const live = window.STUDIO_STORY?.changes?.(t); this.refs[t] = live ? lay(rows, live) : rows; if (live) this.own[t] = new Set([...(this.own[t] || []), ...Object.keys(live.set)]);
    }
  }
  /* 名字、图标等引用数据：第一次用到才读，读完重画 */
  need(...tables) {
    const miss = tables.filter(t => t && t !== 'TalkCfg' && !own(this.refs, t) && !own(this.now, t) && !this.wait.has(t)); if (!miss.length) return Promise.all(tables.map(t => this.wait.get(t)));
    const task = api('bench?' + new URLSearchParams({ projectId: this.project.id, tables: '', refs: miss.join(','), known: '' })).then(d => { this.takeRefs(d.refs); for (const t of miss) if (!own(this.refs, t)) this.refs[t] = {}; this.onChange(true); }).finally(() => miss.forEach(t => this.wait.delete(t)));
    miss.forEach(t => this.wait.set(t, task)); return task;
  }
  /* ── 读 ── */
  mine(t, id) { return own(this.now[t] || {}, String(id)); }
  native(t, id) { return own(this.orig[t] || {}, String(id)); }
  nativeCount(t) { return Object.keys(this.orig[t] || {}).length; }
  get(t, id) { return this.now[t]?.[id] ?? this.orig[t]?.[id] ?? null; }
  all(t) { const keep = this.merged ||= {}, hit = keep[t]; if (hit && hit.now === this.now[t] && hit.orig === this.orig[t]) return hit.rows; const rows = { ...this.orig[t], ...this.now[t] }; keep[t] = { now: this.now[t], orig: this.orig[t], rows }; return rows; }
  local(t) { return this.now[t] || {}; }
  value(t, id, path) { return dig(this.get(t, id), parts(path)); }
  /* alias：还没有编号的内容，例如大纲里用代号相互引用的章 */
  ref(t, id) { return this.alias?.[t]?.[id] || (own(this.now, t) ? this.get(t, id) : this.refs[t]?.[id]); }
  refRows(t) { return own(this.now, t) ? this.all(t) : this.refs[t] || {}; }
  /* ── 改 ── 写在一个 edit 里的都算一步；label 为 null 时不进撤销记录 */
  edit(label, key, fn) {
    if (typeof key === 'function') { fn = key; key = null; }
    if (this.readOnly) throw Error('订阅模组仅供查看，创建副本后可编辑。');
    const before = this.now, out = this.w.edit(() => fn(this), label, key, this.where?.()); if (!this.depth && this.now !== before) this.onChange(); return out;
  }
  /* 改原版的一行时，先把整行放进模组：游戏按编号整行替换 */
  set(t, id, path, value, opt = {}) {
    const keys = parts(path); id = String(id);
    return this.edit(opt.label || '修改', opt.key === undefined ? t + '|' + id + '|' + keys.join('.') : opt.key, () => {
      if (this.w.unreadable.has(t)) throw Error('该配置文件存在格式错误，修复后才能编辑。');
      const row = this.get(t, id); if (!row) throw Error('该内容已不存在。'); if (same(dig(row, keys), value) && this.mine(t, id)) return;
      let next = put(row, keys, value); if (value === undefined) { next = { ...next }; delete next[keys[0]]; }
      this.now = { ...this.now, [t]: { ...this.now[t], [id]: next } };
    });
  }
  patch(t, id, values, label) { return this.edit(label || '修改', () => { for (const [k, v] of Object.entries(values)) this.set(t, id, k, v); }); }
  add(t, row, id = null) { return this.edit('新增', () => { const key = String(id ?? row.id ?? this.newId(t)); this.now = { ...this.now, [t]: { ...this.now[t], [key]: { ...structuredClone(row), id: Number(key) } } }; return key; }); }
  remove(t, ...ids) { return this.edit('删除', () => { const rows = { ...this.now[t] }; for (const id of ids.flat()) delete rows[id]; this.now = { ...this.now, [t]: rows }; }); }
  newId(t, owner) { return window.STUDIO_IDS.allocate(t, { ...this.orig[t], ...this.now[t] }, owner); }
  /* 连续编号的表：从 from 起找第一个空号 */
  freeId(t, from, to = 2147483647) { for (let i = from; i <= to; i++) if (!this.get(t, i)) return i; throw Error('该段编号已用完。'); }
  /* 就地改列表 */
  list(t, id, path, fn, label) { const v = this.value(t, id, path), next = Array.isArray(v) ? v.slice() : []; const out = fn(next); this.set(t, id, path, next, { key: null, label }); return out; }
  undo() { const e = this.w.step(true); if (e) this.onChange(); return e; }
  redo() { const e = this.w.step(false); if (e) this.onChange(); return e; }
  /* 后端已经写好的一行直接并进来，不算未保存的修改 */
  absorb(t, row, revision) { const id = String(row.id); this.base = { ...this.base, [t]: { ...this.base[t], [id]: row } }; this.now = { ...this.now, [t]: { ...this.now[t], [id]: row } }; if (revision) this.revision = revision; this.w.tell(); this.onChange(true); }
  get dirty() { return this.w.dirty; }
  save() { return D.save.run(); }
  discard() { this.w.discard(); this.onChange(); }
}
Object.assign(window.Desk, { Store, Work, dig, parts, put, spot, setSpot, layRows: lay, mergeRow: merge, overlaps });

/* ── 游戏日历 ── 回合、年份季节和年级互相换算（RoundCfg / SeasonCfg） */
const S1 = ['春', '夏', '秋', '冬'], S2 = ['秋', '冬', '寒假', '春', '夏', '暑假'], GRADE = ['学前', '一年级', '二年级', '三年级', '四年级', '五年级', '六年级', '初一', '初二', '初三', '高一', '高二', '高三'];
const calendar = {
  first: 1, last: 60, grades: GRADE,
  grade: r => r < 3 ? 0 : r < 27 ? Math.floor((r - 3) / 4) + 1 : Math.min(12, 7 + Math.floor((r - 27) / 6)),
  at(r) { if (r < 27) return { year: 2001 + Math.floor((r - 1) / 4), season: S1[(r - 1) % 4], grade: this.grade(r) }; const i = (r - 27) % 6, y = 2007 + Math.floor((r - 27) / 6); return { year: i > 1 ? y + 1 : y, season: S2[i], grade: this.grade(r) }; },
  text(r) { if (!((r = Math.floor(r)) >= 1)) return '开局前'; if (r > 61) return '毕业后'; const a = this.at(r); return a.year + '年' + a.season; },
  full(r) { return this.text(r = Math.floor(r)) + (r >= 1 && r <= 61 ? ' · ' + GRADE[this.grade(r)] : ''); },
  ofGrade: g => g < 1 ? [1, 2] : g < 7 ? [4 * g - 1, 4 * g + 2] : [27 + 6 * (g - 7), 32 + 6 * (g - 7)],
  ofYear(y) { const list = []; for (let r = 1; r <= 61; r++) if (this.at(r).year === y) list.push(r); return list; },
  stage: r => r < 27 ? 0 : r < 45 ? 1 : 2,
  /* 每个回合对应的年月：游戏按季节的第一个月比较 */
  month(r) { const a = this.at(r); return [a.year, { 春: 3, 夏: 6, 秋: 9, 冬: 12, 寒假: 1, 暑假: 7 }[a.season]]; },
  fromMonth(d) { if (!Array.isArray(d) || d.length < 2) return 0; const v = Number(d[0]) * 12 + Number(d[1]); for (let r = 1; r <= 61; r++) { const m = this.month(r); if (m[0] * 12 + m[1] >= v) return r; } return 99; },
};
window.Desk.calendar = calendar;

/* ── 条件里的时间 ── 逐个回合代进去算，得到“哪些回合可能出现”。认不出的条件（好感、属性……）不影响时间 */
const MONTHS = { 春: [3, 4, 5], 秋: [9, 10, 11] }, months = (r, s) => MONTHS[s] || (r < 27 ? { 夏: [6, 7, 8], 冬: [12, 1, 2] } : { 夏: [6], 暑假: [7, 8], 冬: [12], 寒假: [1, 2] })[s] || [];
const age = r => { const [y, m] = calendar.month(r); return m < 3 ? y - 1996 + (10 + m) / 12 : y - 1995 + (m - 2) / 12; };
const SEASONS = { 1: ['春'], 2: ['夏'], 3: ['秋'], 4: ['冬'], 5: ['寒假'], 6: ['暑假'], 201: ['夏', '暑假'], 401: ['冬', '寒假'], 501: ['寒假', '暑假'] }, ROUNDS = 61;
const TIME = {
  '1|12': (x, r) => { const g = calendar.grade(r), [k, a, b] = x.slice(2); return k === 0 ? g === a : k === 1 ? g >= a : k === -1 ? g <= a : k === 101 ? g >= a && g <= b : true; },
  '1|20': (x, r) => x[2] === 1 ? r < 27 : r >= 27, '1|1': (x, r) => age(r) >= x[2], '1|2': (x, r) => age(r) <= x[2], '1|3': (x, r) => age(r) >= x[2] && age(r) <= x[3], '1|0': (x, r) => { const a = calendar.at(r); return a.year === 1995 + x[2] && months(r, a.season).includes((x[3] + 1) % 12 + 1); },
  '2|0': (x, r) => r === x[2], '2|100': (x, r) => r >= x[2], '2|-100': (x, r) => r < x[2], '2|8': (x, r) => /假/.test(calendar.at(r).season) === (x[2] > 0), '2|4': (x, r) => (SEASONS[x[2]] || []).includes(calendar.at(r).season),
  '2|3': (x, r) => calendar.at(r).year === x[2] && (SEASONS[x[3]] || []).includes(calendar.at(r).season), '2|10': (x, r) => calendar.at(r).year === x[2], '2|20': (x, r) => calendar.at(r).year >= x[2] && calendar.at(r).year <= x[3],
  '2|11': (x, r) => calendar.at(r).year === x[2] && months(r, calendar.at(r).season).includes(x[3]), '2|-4': (x, r) => !(SEASONS[x[2]] || []).includes(calendar.at(r).season), '2|12': (x, r) => Math.abs(x[2] % 2) === calendar.at(r).year % 2, '2|1': (x, r) => months(r, calendar.at(r).season).includes(x[2]),
  '2|110': (x, r) => { const [y, m] = calendar.month(r); return y * 12 + m >= x[2] * 12 + x[3]; }, '2|30': (x, r) => { const [y, m] = calendar.month(r), s = { 5: 1, 1: 3, 2: 6, 6: 7, 3: 9, 4: 12 }[x[3]] || 1; return y * 12 + m >= x[2] * 12 + s; },
};
/* 返回 { rounds: 可能出现的回合, timed: 是否写了时间 } */
window.Desk.when = cond => {
  const rows = (Array.isArray(cond) ? cond : []).filter(x => Array.isArray(x) && TIME[Number(x[0]) + '|' + Number(x[1])]).map(x => x.map(Number)), rounds = [];
  for (let r = 1; r <= ROUNDS; r++) if (rows.every(x => TIME[x[0] + '|' + x[1]](x, r))) rounds.push(r); return { rounds, timed: rows.length > 0 };
};
})();
