/* 条件与效果：每一条就是一句话，句子里有底色的词可以直接点改。
   句式、分类和短名写在 condition-templates.json / effect-templates.json 里，AI 工具用的是同一份。 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, menu, pop, matches } = D;
const T = { cond: null, effect: null }, index = {}; let loading = null;
const FILES = { cond: 'condition-templates.json', effect: 'effect-templates.json' };
/* 句子里能一键换成的近义说法：不低于／低于、已／未…… */
const FAMILY = { cond: [[0, 1, 2], [4, 10], [5, 12, 25, 27], [6, 11], [8, 9], [21, 22], [23, 24], [29, 31], [30, 32], [37, 38, 39], [40, 42, 41], [46, 47, 48], [51, 52], [53, 54], [55, 56], [58, 59], [60, 61, 62, 63], [67, 68, 69], [70, 71], [72, 73], [74, 75], [76, 77], [88, 89], [95, 96], [103, 104], [105, 106], [108, 109], [111, 112]], effect: [[2, 3, 8, 51], [4, 5], [6, 7], [9, 10, 11], [13, 14], [20, 22, 25], [28, 29, 30, 31], [32, 33], [35, 36], [39, 40], [47, 48]] };
function ready() {
  return loading ||= Promise.all(Object.entries(FILES).map(async ([k, f]) => { const rows = await fetch('/' + f + '?v=' + (window.STUDIO_BUILD || '')).then(r => { if (!r.ok) throw Error('条件目录读取失败。'); return r.json(); }); T[k] = rows.map((t, i) => ({ ...t, i, kind: k, group: t.group || '其他', short: t.short || t.label, say: t.say || t.label + (t.parameters || []).map(p => ' {' + p.index + '}').join('') })); index[k] = new Map(); for (const t of T[k]) { const a = Number(t.template[0]); if (!index[k].has(a)) index[k].set(a, []); index[k].get(a).push(t); } })).catch(e => { loading = null; throw e; });
}
const match = (row, t) => Array.isArray(row) && (row.length === t.template.length || Number.isInteger(t.repeatFrom) && row.length >= t.template.length) && Object.entries(t.match || {}).every(([i, v]) => Number(row[i]) === Number(v));
/* 匹配得越具体越优先 */
const seen = new WeakMap();
function find(kind, row) {
  if (!Array.isArray(row) || !T[kind]) return null; const c = seen.get(row); if (c?.kind === kind) return c.t;
  let best = null; for (const t of index[kind].get(Number(row[0])) || []) if (match(row, t) && (!best || Object.keys(t.match || {}).length > Object.keys(best.match || {}).length)) best = t; seen.set(row, { kind, t: best }); return best;
}
const param = (t, i) => (t.parameters || []).find(p => p.index === (i >= t.template.length && Number.isInteger(t.repeatFrom) ? t.repeatFrom : i));
const copy = v => JSON.parse(JSON.stringify(v));   // 剧本里的行是代理对象，structuredClone 复制不了
function tables(kind, rows) { const out = new Set(); for (const row of Array.isArray(rows) ? rows : []) { const t = find(kind, row); for (const p of t?.parameters || []) if (p.range?.table) p.range.table.split(/\s*\/\s*/).forEach(x => out.add(x)); } if (out.has('ShopCfg') || out.has('DIYCfg')) out.add('ItemCfg').add('BookCfg'); return [...out]; }   // 商品没有自己的名称，取同编号的物品

/* 知识、学习方法、价值观和成就不在游戏的数据表里，名称取自目录（p.options） */
/* 取值由游戏写死的几张表：只列目录里的几种，名称也以目录为准（“不认识”“朋友及以上”），其余的编号写了也不起作用 */
const CLOSED = new Set(['OtherRelationCfg', 'RelationCfg', 'SeasonTypeCfg', 'ItemTypeCfg']);
const nameOf = (store, table, id, p) => { const fixed = CLOSED.has(table) && p && optionOf(p, id); if (fixed) return fixed[1]; for (const t of table.split(/\s*\/\s*/)) { const r = store.ref(t, id); if (r) return D.titleOf(t, r, store, id) || '未命名'; } const known = p && optionOf(p, id); if (known) return known[1]; if (table.includes('TalkCfg') || table.includes('OptionCfg')) return store.talkNames[table + id] || (Number(id) ? '#' + id : '请选择'); return Number(id) ? (table.split(/\s*\/\s*/).every(t => store.refs[t] || store.now[t]) ? '已删除的内容 ' + id : '…') : table === 'PersonCfg' ? '主角' : '请选择'; };
const fix = v => String(Math.round(Number(v) * 1e4) / 1e4);
const signed = v => (Number(v) > 0 ? '+' : Number(v) < 0 ? '−' : '') + fix(Math.abs(Number(v) || 0));
const optionOf = (p, v) => (p.options || []).map(o => Array.isArray(o) ? o : [o.value, o.label]).find(o => Number(o[0]) === Number(v));

/* 一句话，plain=true 时只要文字。能列出多个地点、片段的条件，每一个都写出来，可以增减 */
function sentence(kind, row, store, { path = '', plain = false, ro = false } = {}) {
  const t = find(kind, row), off = ro ? 'disabled' : '';
  if (!t) return plain ? '自定义指令 ' + JSON.stringify(row) : `<span class="lg-raw">自定义指令 <input class="tk-t" data-set="${esc(path)}" data-kind="nums" value="${esc(Array.isArray(row) ? row.join(', ') : JSON.stringify(row ?? ''))}" ${off} aria-label="指令数值"></span>`;
  const token = (i, fmt) => {
    const p = param(t, i) || {}, v = row[i];
    if (p.range?.table) { const n = nameOf(store, p.range.table, v, p); return plain ? '「' + n + '」' : `<button type="button" class="tk" ${off} data-do="lg-pick" data-at="${esc(path)}" data-i="${i}">${D.pic(store, p.range.table, v, 'tk-pic')}${esc(n)}</button>`; }
    const opt = optionOf(p, v); if (p.options?.length) { const n = opt ? opt[1] : v; return plain ? n : `<button type="button" class="tk" ${off} data-do="lg-option" data-at="${esc(path)}" data-i="${i}">${esc(n)}</button>`; }
    const text = fmt === '+' ? signed(v) : fmt === '%' ? signed(Number(v) * 100) + '%' : fix(v ?? 0); if (plain) return ' ' + text + ' ';
    const tone = fmt ? (Number(v) > 0 ? ' up' : Number(v) < 0 ? ' down' : '') : '';
    return `<input class="tk-n${tone}" data-set="${esc(path + '.' + i)}" data-kind="${fmt === '%' ? 'pct' : 'num'}" ${fmt ? 'data-sign' : ''} value="${esc(text.replace('%', ''))}" style="width:${Math.max(2, text.replace('%', '').length) + 1.2}ch" ${off} inputmode="decimal" aria-label="${esc(p.label || '数值')}" data-tip="${esc([p.label, p.note].filter(Boolean).join('：'))}">${fmt === '%' ? '%' : ''}`;
  };
  return t.say.split(/(\{\d+(?::[^}]*)?\})/).map(piece => {
    const m = piece.match(/^\{(\d+)(?::([^}]*))?\}$/); if (!m) return plain ? piece : esc(piece); const i = Number(m[1]), fmt = m[2] || '';
    if (i !== t.repeatFrom) return token(i, fmt); const more = Array.from({ length: Math.max(0, row.length - t.template.length) }, (_, k) => t.template.length + k), and = kind === 'cond' ? '或' : '、', name = (param(t, i).label || '').replace(/（.*?）|编号/g, '');
    if (plain) return [i, ...more].map(k => token(k, fmt)).join(and);
    return token(i, fmt) + more.map(k => and + token(k, fmt) + (ro ? '' : `<button type="button" class="tk-x" data-do="lg-less" data-at="${esc(path)}" data-i="${k}" aria-label="移除此${esc(name)}">${ico('x')}</button>`)).join('') + (ro ? '' : `<button type="button" class="tk-x add" data-do="lg-also" data-at="${esc(path)}" aria-label="增加${esc(name)}" data-tip="增加${esc(name)}">${ico('plus')}</button>`);
  }).join('');
}
/* 一项的名称：说明收在提示里，small 是名称后的小字。表单的每一行都用它 */
const tag = (name, { tip = '', small = '' } = {}) => `<div class="fd-l"${tip ? ` data-tip="${esc(tip)}"` : ''}>${name}${small ? `<small>${small}</small>` : ''}${tip ? '<i class="fd-q">?</i>' : ''}</div>`;
/* 一组条件或效果。at 是 表|编号|字段。写好的每条占一行；下面一行依次为：尚无内容时的说明、添加、常用的几种，整组操作在右端。
   quick 是 [[名称, 内容]]，列出时不再写“无效果”这类说明，写明实际结果的（例如“始终可触发”）照常显示。
   tip 收在名称的提示里，note 是名称后的小字，beside(i) 放在第 i 条的右侧。skip 是已由别的控件显示的那一条（例如年级按钮），这里不再写成句子，整组操作也不动它 */
function field(store, kind, at, label, { rows, note = '', tip = '', empty, add, ro = store.readOnly, quick = [], skip = -1, beside } = {}) {
  const list = Array.isArray(rows) ? rows : [], seen = list.map((row, i) => [row, i]).filter(x => x[1] !== skip), hide = skip < 0 ? '' : `data-skip="${skip}"`, miss = tables(kind, list).filter(t => !['TalkCfg', 'OptionCfg'].includes(t)); if (!T[kind]) { ready().then(() => store.onChange(true)).catch(D.fail); } else if (miss.length) store.need(...miss);
  D.talkNames?.(store, kind, list);
  const said = empty || (kind === 'cond' ? '始终成立' : '无效果'), none = seen.length || !ro && quick.length && /^(无|暂无)[^，。]*$/.test(said) ? '' : `<span class="lg-none">${esc(said)}</span>`, more = seen.length || !ro ? `<button type="button" class="lg-more" data-do="lg-set" data-at="${esc(at)}" data-kind="${kind}" ${hide} ${ro ? 'data-ro' : ''} aria-label="整组操作" data-tip="复制、粘贴或存为常用组合">${ico('more')}</button>` : '';
  return `<div class="lg" data-hot="${esc(at)}" data-key="${esc(at.split('|').slice(2).join('|') || at)}">${label || note ? tag(esc(label), { tip, small: esc(note) }) : ''}<div class="fd-c">${seen.length ? `<div class="lg-list">${seen.map(([row, i]) => `<div class="lg-row" data-key="${i}"><span class="lg-say">${T[kind] ? sentence(kind, row, store, { path: at + '.' + i, ro }) : '…'}</span>${beside?.(i) || ''}${ro ? '' : `<button type="button" class="lg-more" data-do="lg-more" data-at="${esc(at)}" data-i="${i}" data-kind="${kind}" ${hide} aria-label="更多">${ico('more')}</button>`}</div>`).join('')}</div>` : ''}${ro ? none + more : `<div class="lg-add" data-key="add">${none}<button type="button" data-do="lg-add" data-at="${esc(at)}" data-kind="${kind}">${ico('plus')}${esc(add || (kind === 'cond' ? '添加条件' : '添加效果'))}</button>${quick.map(q => `<button type="button" class="quiet" data-do="lg-quick" data-at="${esc(at)}" data-row="${esc(JSON.stringify(q[1]))}">${esc(q[0])}</button>`).join('')}${more}</div>`}</div></div>`;
}
/* 纯文字的一行说明，用在列表和预览里 */
function brief(store, kind, rows, max = 3) { const list = Array.isArray(rows) ? rows : []; if (!T[kind]) return ''; const miss = tables(kind, list).filter(t => !['TalkCfg', 'OptionCfg'].includes(t)); if (miss.length) store.need(...miss); return list.slice(0, max).map(r => sentence(kind, r, store, { plain: true }).replace(/\s+/g, ' ').trim()).join('，') + (list.length > max ? '，等 ' + list.length + ' 条' : ''); }

/* ── 整组 ── 复制到别处，或存成常用组合反复取用。常用组合属于作者本人，不随模组 */
const clip = {}, sets = {}, SETS = '常用组合', NOUN = { cond: '条件', effect: '效果' };
const loadSets = kind => sets[kind] ||= D.api('condition-presets?kind=' + kind).then(r => r.entries || []).catch(e => { delete sets[kind]; throw e; });
const putSets = async (kind, body) => { const r = await D.api('condition-presets', { kind, ...body }); sets[kind] = Promise.resolve(r.entries || []); return r.entries || []; };
async function saveSet(kind, rows, store) {
  const name = await D.ask({ title: '存为常用组合', text: `将这 ${rows.length} 条${NOUN[kind]}存为一组，之后可在“添加${NOUN[kind]}”中整组取用。`, input: { value: brief(store, kind, rows, 2).slice(0, 40), max: 120, placeholder: '组合名称' }, yes: '保存' });
  if (name === false) return; await putSets(kind, { action: 'save', title: name, rows }); D.toast('已存为常用组合。');
}

/* ── 添加 ── 左边分类，右边说法；最近用过的排最前 */
const recent = kind => D.state.get('logic:' + kind, []);
function chooseTemplate(anchor, kind, only, store) {
  let mine = [];
  const set = (T[kind] || []).filter(t => t.say && !t.displayOnly && !/未实现/.test(t.label) && (!only || only(t))), groups = [...new Set(set.map(t => t.group))], used = recent(kind).map(i => set.find(t => t.i === i)).filter(Boolean);
  let g = used.length ? '最近' : groups[0], q = ''; const words = t => t.say.replace(/\{\d+(?::[^}]*)?\}/g, m => { const p = param(t, Number(m.match(/\d+/)[0])); return ' ' + (p?.label || '').replace(/（.*?）/g, '') + ' '; });
  const kept = () => (q ? mine.filter(s => matches(q, s.title, s.say)) : g === SETS ? mine : []).map(s => `<div class="lg-kept"><button type="button" data-set-key="${esc(s.key)}"><strong>${esc(s.title)}</strong><small>${esc(s.say)}</small></button><button type="button" class="icon-button bare" data-set-cut="${esc(s.key)}" aria-label="删除组合" data-tip="删除组合">${ico('trash')}</button></div>`).join('');
  const list = () => (g === SETS && !q ? [] : q ? set.filter(t => matches(q, t.short, t.label, t.group, words(t))) : g === '最近' ? used : set.filter(t => t.group === g).sort((a, b) => (b.usedInGame || 0) - (a.usedInGame || 0) || a.i - b.i)).slice(0, 120);
  const body = () => `<nav>${(used.length ? ['最近'] : []).concat(mine.length || g === SETS ? [SETS] : [], groups).map(x => `<button type="button" data-g="${esc(x)}" class="${!q && x === g ? 'on' : ''}">${esc(x)}</button>`).join('')}</nav><div class="lg-menu-list">${kept() + list().map(t => `<button type="button" data-t="${t.i}"><strong>${esc(t.short)}</strong><small>${esc(words(t))}</small></button>`).join('') + (q || g === '其他' || g === groups.at(-1) ? `<button type="button" data-raw><strong>自定义指令</strong><small>按游戏内格式填写数字，用于插件或目录中没有的指令</small></button>` : '') || `<p class="note">${g === SETS && !q ? '暂无常用组合。' : '未找到匹配项，请更换关键词。'}</p>`}</div>`;
  return pop(anchor, `<div class="lg-menu"><label>${ico('search')}<input type="search" placeholder="${kind === 'cond' ? '搜索条件，例如：好感、年级、物品' : '搜索效果，例如：好感、属性、解锁'}"></label><div class="lg-menu-body">${body()}</div></div>`, { width: 560, setup(node, close) {
    const input = node.querySelector('input'), paint = () => D.morph(node.querySelector('.lg-menu-body'), body()); input.focus({ preventScroll: true });
    if (store) { const fill = rows => { mine = rows.filter(s => s.rows?.length && (!only || s.rows.every(r => { const t = find(kind, r); return t && only(t); }))).map(s => ({ ...s, say: brief(store, kind, s.rows, 4) })); if (node.isConnected) paint(); }; loadSets(kind).then(fill).catch(() => {}); node.addEventListener('click', async e => { const cut = e.target.closest('[data-set-cut]'); if (!cut) return; e.stopPropagation(); try { fill(await putSets(kind, { action: 'delete', key: cut.dataset.setCut })); } catch (error) { D.fail(error); } }, true); }
    input.oninput = () => { q = input.value.trim(); paint(); }; input.onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); node.querySelector('[data-set-key],[data-t]')?.click(); } };
    node.onclick = e => { const b = e.target.closest('[data-g]'), t = e.target.closest('[data-t]'), whole = e.target.closest('[data-set-key]'); if (e.target.closest('[data-raw]')) return close({ raw: true }); if (whole) return close({ rows: mine.find(s => s.key === whole.dataset.setKey).rows }); if (b) { g = b.dataset.g; q = input.value = ''; paint(); input.focus(); } else if (t) { const found = set.find(x => x.i === Number(t.dataset.t)); D.state.set('logic:' + kind, [found.i, ...recent(kind).filter(i => i !== found.i)].slice(0, 12)); close(found); } };
  } });
}
/* 写进一条，返回它的位置。须先成立的条件（needs）一并写在前面：没有手机时查询短信，游戏会报错。短信自身的条件由手机判断，不需要 */
const put = (table, list, t, row) => { for (const need of table === 'PhoneMsgCfg' ? [] : t.needs || []) if (!list.some(r => String(r) === String(need))) list.push(copy(need)); return list.push(row) - 1; };
/* 编辑台把 data-do="lg-*" 的点击转到这里。at = 表|编号|字段路径 */
const split = at => { const [t, id, ...rest] = at.split('|'); return [t, id, rest.join('|')]; };
async function pickParam(store, t, at, i, p, anchor) {
  const [table, id, path] = split(at), now = store.value(table, id, path + '.' + i), from = p.range?.table?.split(/\s*\/\s*/) || []; if (from.length && p.options?.length) await store.need(...from);
  /* startId 是能选的最小编号；没有写的，编号 0 也是正式内容（心情、回合开始触发）。效果里的人物例外：0 是主角，只在写明 startId 为 0 的几种里能选 */
  const start = p.range?.startId;
  if (from.length && !(p.options?.length && from.every(t => CLOSED.has(t) || !Object.keys(store.all(t) || {}).length))) { const v = await D.pickRecord(store, p.range.table, { title: '选择' + p.label.replace(/（.*?）/g, ''), value: now, allowZero: start === undefined ? p.range.table !== 'PersonCfg' || t.kind === 'cond' : !start, filter: start > 1 ? (r, id) => id >= start : null }); if (v !== undefined && v !== null) store.set(table, id, path + '.' + i, Number(v), { key: null }); return v; }
  if (p.options?.length) { const it = await menu(anchor, p.options.map(o => Array.isArray(o) ? o : [o.value, o.label]).map(([v, l]) => ({ label: l, on: Number(v) === Number(now), v }))); if (it) store.set(table, id, path + '.' + i, Number(it.v), { key: null }); return it?.v; }
}
const acts = {
  async 'lg-add'(P, b) {
    await ready(); const kind = b.dataset.kind, at = b.dataset.at, [table, id, path] = split(at), only = P.def.logicOnly?.[path], t = await chooseTemplate(b, kind, x => (!x.goal || table === 'IntentCfg' && path === 'demand') && (!only || only(x)), P.s); if (!t) return;
    if (t.raw) { const v = await D.ask({ title: '自定义指令', text: '数字以逗号分隔，与游戏内格式一致。', input: { placeholder: kind === 'cond' ? '例如：2, 0, 9' : '例如：1, 1, 100, 5', max: 400 }, yes: '添加' }); if (!v) return; const row = String(v).replace(/[[\]]/g, '').split(/[,，\s]+/).filter(Boolean).map(Number); if (!row.length || row.some(n => !Number.isFinite(n))) throw Error('指令须为以逗号分隔的数字。'); return P.s.list(table, id, path, l => { l.push(row); }, '添加自定义指令'); }
    if (t.rows) return P.s.list(table, id, path, l => { l.push(...copy(t.rows)); }, '添加' + SETS);
    const first = (t.parameters || []).find(p => p.range?.table), row = t.template.slice(); if (first) await P.s.need(...first.range.table.split(/\s*\/\s*/).filter(x => !['TalkCfg', 'OptionCfg'].includes(x)));
    const n = P.s.list(table, id, path, list => put(table, list, t, row), '添加' + (kind === 'cond' ? '条件' : '效果'));
    if (first) { const v = await pickParam(P.s, t, at + '.' + n, first.index, first, b); if (v === undefined || v === null) return; }
    requestAnimationFrame(() => { const box = P.root.querySelector(`[data-hot="${CSS.escape(at)}"] .lg-row[data-key="${n}"] .tk-n`); box?.focus(); box?.select?.(); });
  },
  /* 标题右边的整组操作。只读的原版内容也能复制走 */
  'lg-set'(P, b) {
    const kind = b.dataset.kind, [t, id, path] = split(b.dataset.at), skip = Number(b.dataset.skip ?? -1), rows = (P.s.value(t, id, path) || []).filter((_, i) => i !== skip), ro = b.hasAttribute('data-ro'), held = clip[kind], n = NOUN[kind];
    menu(b, [rows.length ? { label: `复制全部${n}`, note: rows.length + ' 条', icon: 'copy', run: () => { clip[kind] = copy(rows); D.toast(`已复制 ${rows.length} 条${n}，可粘贴到其他条目。`); } } : null, held && !ro ? { label: `粘贴${n}`, note: held.length + ' 条', icon: 'clip', run: () => P.s.list(t, id, path, l => { l.push(...copy(held)); }, '粘贴' + n) } : null,
      rows.length ? { label: '存为常用组合', icon: 'star', run: () => saveSet(kind, rows, P.s) } : null, rows.length && !ro ? '-' : null, rows.length && !ro ? { label: `清空${n}`, icon: 'trash', danger: true, run: () => P.s.list(t, id, path, l => { l.splice(0, l.length, ...l.filter((_, i) => i === skip)); }, '清空' + n) } : null,
      !rows.length && !held ? { label: `暂无可粘贴的${n}`, disabled: true } : null], { side: 'left' });
  },
  'lg-quick'(P, b) { const [t, id, path] = split(b.dataset.at); const at = b.dataset.at, row = b.dataset.row, first = !b.closest('.lg').querySelector('.lg-row'), n = P.s.list(t, id, path, l => l.push(JSON.parse(row)) - 1, '添加'); requestAnimationFrame(() => requestAnimationFrame(() => { const box = P.root.querySelector(`[data-hot="${CSS.escape(at)}"]`), a = document.activeElement; if (a === document.body || a === b && (first || b.dataset.row !== row)) (box?.querySelector(`.lg-row[data-key="${n}"] button,.lg-row[data-key="${n}"] input`) || box?.querySelector('[data-do=lg-add]'))?.focus({ preventScroll: true }); })); },
  'lg-pick'(P, b) { const at = b.dataset.at, [t, id, path] = split(at), row = P.s.value(t, id, path), tpl = find('cond', row) && b.closest('.lg')?.querySelector('[data-kind=cond]') ? find('cond', row) : find(kindOf(b), row), i = Number(b.dataset.i); return pickParam(P.s, tpl, at, i, param(tpl, i), b); },
  'lg-option'(P, b) { return acts['lg-pick'](P, b); },
  /* 能并列写多个的条件：再加一个，或去掉一个 */
  async 'lg-also'(P, b) {
    const at = b.dataset.at, [t, id, path] = split(at), row = P.s.value(t, id, path), tpl = find(kindOf(b), row), p = param(tpl, tpl.repeatFrom); let v;
    if (p.range?.table) v = await D.pickRecord(P.s, p.range.table, { title: '选择' + p.label.replace(/（.*?）|编号/g, '') }); else v = (await menu(b, p.options.map(o => Array.isArray(o) ? o : [o.value, o.label]).filter(([x]) => !row.slice(tpl.repeatFrom).map(Number).includes(Number(x))).map(([x, label]) => ({ label, v: x }))))?.v;
    if (v !== undefined && v !== null && !row.slice(tpl.repeatFrom).map(Number).includes(Number(v))) P.s.list(t, id, path, l => l.push(Number(v)), '修改条件');
  },
  'lg-less'(P, b) { const [t, id, path] = split(b.dataset.at); P.s.list(t, id, path, l => l.splice(Number(b.dataset.i), 1), '修改条件'); },
  'lg-more'(P, b) {
    const kind = b.dataset.kind, i = Number(b.dataset.i), skip = Number(b.dataset.skip ?? -1), up = i - 1 === skip ? i - 2 : i - 1, down = i + 1 === skip ? i + 2 : i + 1, [t, id, path] = split(b.dataset.at), rows = P.s.value(t, id, path), row = rows[i], tpl = find(kind, row), kin = tpl && (FAMILY[kind].find(f => f.includes(tpl.i)) || tpl.kin && T[kind].filter(t => t.kin === tpl.kin).map(t => t.i)), S = P.s;
    const swap = to => { const next = to.template.slice(), names = new Map((tpl.parameters || []).map(p => [p.range?.table || p.label, row[p.index]])); let nums = (tpl.parameters || []).filter(p => !p.range).map(p => row[p.index]); for (const p of to.parameters || []) next[p.index] = p.range ? names.get(p.range.table) ?? next[p.index] : nums.length ? nums.shift() : next[p.index]; if (Number.isInteger(to.repeatFrom) && Number.isInteger(tpl.repeatFrom)) next.push(...row.slice(tpl.template.length)); S.set(t, id, path + '.' + i, next, { key: null, label: '更换类型' }); };
    menu(b, [...(kin ? kin.filter(k => k !== tpl.i).map(k => T[kind][k]).filter(Boolean).map(k => ({ label: '改为：' + k.short, icon: 'refresh', run: () => swap(k) })).concat(['-']) : []),
      { label: '复制此项', icon: 'copy', run: () => S.list(t, id, path, l => l.splice(i + 1, 0, copy(l[i]))) }, up >= 0 ? { label: '上移', icon: 'up', run: () => S.list(t, id, path, l => l.splice(up, 0, l.splice(i, 1)[0])) } : null, down < rows.length ? { label: '下移', icon: 'down', run: () => S.list(t, id, path, l => l.splice(down, 0, l.splice(i, 1)[0])) } : null, '-', { label: '删除', icon: 'trash', danger: true, run: () => S.list(t, id, path, l => l.splice(i, 1), '删除' + (kind === 'cond' ? '条件' : '效果')) }], { side: 'left' });
  },
};
const kindOf = b => b.closest('.lg')?.querySelector('[data-kind]')?.dataset.kind || 'effect';
window.Desk.logic = { ready, find, sentence, field, tag, brief, tables, chooseTemplate, acts, put, param, signed, fix, templates: kind => T[kind] || [] };
})();
