/* 人生：结局、职业、相亲、珍贵记忆 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip } = D, L = D.logic, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [];
const PART = 'EndingPartCfg', OPT = 'EndingOptionCfg';

/* ── 结局 ── 游戏里一条故事就是一串连号的段落。作者只看到故事和段落，编号、阶段、衔接全部自动 */
const STAGE = [[2, '大学时期'], [3, '感情与婚姻'], [45, '三十岁'], [5, '三十五岁后'], [7, '附加阶段'], [8, '尾声'], [1, '职业开头'], [4, '职业中段'], [6, '职业后段'], [0, '分支故事']], stageName = v => STAGE.find(([k]) => k === num(v))?.[1] || '阶段 ' + v;
const isHead = (s, r) => num(r.step) > 0 || !s.get(PART, num(r.id) - 1);
const chain = (s, id) => { const out = [num(id)]; for (let n = num(id) + 1; ; n++) { const r = s.get(PART, n); if (!r || num(r.step)) return out; out.push(n); } };
const headOf = (s, id) => { let n = num(id); while (!num(s.get(PART, n)?.step) && s.get(PART, n - 1)) n--; return n; };
const partText = r => r ? strip(first(r.title) || '') || strip(first(r.desc) || '').slice(0, 26) || '空白段落' : '已删除的段落';
/* 找一段 60 个都空着的编号 */
function block(s) { let n = Math.floor(num(s.newId(PART)) / 100) * 100 + 1; const free = a => { for (let i = a - 1; i < a + 60; i++) if (s.get(PART, i)) return false; return true; }; while (!free(n)) n += 100; return n; }
/* 职业删除后，随它建出、还没写内容的开头故事一起退回。写过内容的留下，改归仍在使用它的职业 */
const unwritten = r => !strip(first(r.title) || '') && !strip(first(r.desc) || '') && !['texture', 'options', 'evt', 'effect', 'cond'].some(k => arr(r[k]).length);
const freeStory = (s, id) => { const ids = chain(s, id), used = [...Object.values(s.all(OPT)).flatMap(o => [o.part, o.part2]), ...Object.values(s.all('EndingDatingCfg')).map(d => d.jump)].map(num); if (s.mine(PART, id) && !s.native(PART, id) && !num(s.get(PART, id).step) && !s.get(PART, num(id) - 1) && !used.includes(num(id)) && ids.every(i => unwritten(s.get(PART, i)))) s.remove(PART, ids); };
function freeStories(s, jobs) {
  for (const r of Object.values(s.local(PART))) { if (num(r.step) !== 1 || !jobs.includes(num(r.job))) continue; const ids = chain(s, r.id), user = Object.values(s.all('JobCfg')).find(j => arr(j.result).some(x => num(x[1]) === num(r.id))); if (user) s.set(PART, r.id, 'job', num(user.id)); else if (!s.native(PART, r.id) && ids.every(i => unwritten(s.get(PART, i)))) s.remove(PART, ids); else s.set(PART, r.id, 'job', 0); }
}
/* 段落换了编号，指向它的选项、相亲、职业和条件一起改 */
function follow(s, map) {
  const to = v => map.get(num(v)) ?? v, mine = (t, fn) => { for (const [id, r] of Object.entries(s.local(t))) fn(id, r); };
  mine(OPT, (id, r) => { for (const k of ['part', 'part2']) if (map.has(num(r[k]))) s.set(OPT, id, k, to(r[k])); }); mine('EndingDatingCfg', (id, r) => { if (map.has(num(r.jump))) s.set('EndingDatingCfg', id, 'jump', to(r.jump)); });
  mine('JobCfg', (id, r) => arr(r.result).forEach((x, i) => { if (map.has(num(x[1]))) s.set('JobCfg', id, `result.${i}.1`, to(x[1])); }));
  mine(PART, (id, r) => { if (arr(r.cond).some(c => num(c[0]) === 200 && Math.abs(num(c[1])) === 5 && c.slice(2).some(v => map.has(num(v))))) s.set(PART, id, 'cond', r.cond.map(c => num(c[0]) === 200 && Math.abs(num(c[1])) === 5 ? [c[0], c[1], ...c.slice(2).map(to)] : c)); });
}
/* 把一串段落按新的顺序重新排号：第一段带阶段，后面都写 0 */
function relay(s, ids, rows, start = ids[0]) {
  const lead = s.get(PART, ids[0]), step = lead.step, map = new Map(); rows.forEach((r, i) => { if (r.id !== undefined) map.set(num(r.id), start + i); });
  s.remove(PART, ids); rows.forEach((r, i) => s.add(PART, { ...r, step: i ? 0 : step, type: lead.type, job: lead.job }, start + i)); follow(s, map); return map;
}
const blank = () => ({ title: '', date: [2016, 9], desc: '', texture: [], cond: [], effect: [], options: [], evt: [] });
/* 在故事末尾或中间加一段；后面的编号被占用时整串搬到新的位置 */
function insert(s, ids, at) { const rows = ids.map(i => s.get(PART, i)), prev = rows[at - 1]; rows.splice(at, 0, { ...blank(), date: prev?.date || [2016, 9] }); const room = ids.length + 1, ok = !s.get(PART, ids[0] + room - 1) || ids.includes(ids[0] + room - 1); const start = ok ? ids[0] : block(s); relay(s, ids, rows, start); return start + at; }
const newStory = (s, step, extra = {}) => { const id = block(s); s.add(PART, { ...blank(), step, type: [2, 3, 5].includes(step) ? 1 : 0, job: 0, ...extra }, id); return id; };
const target = (P, v) => num(v) ? partText(P.s.get(PART, v)) : '';
async function pickTarget(P, b, value, { dating = false } = {}) {
  const it = await D.menu(b, [{ label: '新建分支故事', icon: 'plus', v: 'new' }, { label: '选择已有段落', icon: 'story', v: 'pick' }, ...(dating ? [{ label: '打开相亲名单', icon: 'love', v: 'dating' }] : [])]); if (!it) return null;
  if (it.v === 'pick') return D.pickRecord(P.s, PART, { title: '选择段落', value }); return it.v;
}
const optRow = (P, oid, i, ro) => {
  const s = P.s, o = s.get(OPT, oid); if (!o) return ''; const F = P.form(OPT, oid, ro), judged = arr(o.cond).length || P.ui['judge' + oid], dating = !num(o.part) && arr(o.effect).some(e => num(e[0]) === 101);
  const go = (k, label, v) => `<div class="go"><span>${label}</span><button type="button" class="dp" data-do="ed-to" data-id="${oid}" data-k="${k}" ${ro ? 'disabled' : ''}>${ico('next')}<span>${esc(k === 'part' && dating ? '打开相亲名单' : target(P, v) || '未设置')}</span>${ico('down')}</button></div>`;
  return `<article class="card opt" data-key="o${oid}"><header><b class="num">${i + 1}</b><input data-set="${OPT}|${oid}|txt" data-kind="text" value="${esc(first(o.txt) || '')}" placeholder="按钮文字" aria-label="按钮文字" ${ro ? 'disabled' : ''}>${ro ? '' : `<button type="button" class="icon-button bare" data-do="ed-opt-cut" data-id="${oid}" aria-label="删除选项">${ico('trash')}</button>`}</header>${go('part', judged ? '满足时' : '播放', o.part)}${judged ? F.cond('cond', '判定条件') + go('part2', '不满足时', o.part2) : ro || dating ? '' : `<div class="opt-add"><button type="button" class="quiet" data-do="ed-judge" data-id="${oid}">${ico('plus')}判定条件</button></div>`}</article>`;
};
D.page('endings', {
  tables: [PART, OPT, 'EndingDatingCfg', 'JobCfg'], refs: ['PersonCfg', 'EvtCfg'], table: PART, nameKey: null, about: '毕业后按“大学时期、感情与婚姻、三十五岁后”的顺序播放结局故事，每条故事由若干段画面和文字组成。', owner: (P, t, id) => { if (t !== OPT) return null; const row = Object.values(P.s.all(PART)).find(r => arr(r.options).map(num).includes(num(id))); return row ? { ...P.def0.tabs[0], sel: String(headOf(P.s, row.id)) } : null; },
  list: { unit: '故事', add: '新建故事', glyph: 'life', name: r => partText(r), filter: (r, P) => isHead(P.s, r), group: r => stageName(r.step), note: (r, P) => [chain(P.s, r.id).length + ' 段', num(r.job) ? P.name('JobCfg', r.job) : ''].filter(Boolean).join(' · '), sort: (a, b) => STAGE.findIndex(([k]) => k === num(a.step)) - STAGE.findIndex(([k]) => k === num(b.step)) || num(a.id) - num(b.id),
    make: P => ({ ...blank(), step: 2, type: 1, job: 0, id: block(P.s) }), copyId: P => block(P.s), copied: (P, k, row) => { chain(P.s, row.id).slice(1).forEach((x, i) => P.s.add(PART, { ...P.s.get(PART, x), step: 0 }, num(k) + i + 1)); }, removed: (P, ids) => { for (const id of ids) for (let n = num(id) + 1; P.s.mine(PART, n) && !num(P.s.get(PART, n).step); n++) P.s.remove(PART, n); } },
  on: { step(P, id, v) { P.s.set(PART, id, 'type', [2, 3, 5].includes(num(v)) ? 1 : 0); } },
  head(P, r, F) { return `<h2 class="b-name">${esc(partText(r))}</h2><span class="tag">${esc(stageName(r.step))}</span>`; },
  edit(P, r, F) {
    const s = P.s, ids = chain(s, r.id), step = num(r.step), last = s.get(PART, ids.at(-1)), opts = arr(last.options), jumped = !step && [...Object.values(s.all(OPT)).flatMap(o => [o.part, o.part2]), ...Object.values(s.all('EndingDatingCfg')).map(d => d.jump), ...Object.values(s.all('JobCfg')).flatMap(j => arr(j.result).map(x => x[1]))].map(num).includes(num(r.id));
    const warn = F.ro ? '' : !step && !jumped ? '没有选项、相亲或职业指向该故事，不会播放。' : [4, 6].includes(step) && !num(r.job) ? '职业中段和后段优先播放原版各职业的故事，未限定职业的故事几乎不会播放。' : step === 1 && !Object.values(s.all('JobCfg')).some(j => arr(j.result).some(x => ids.includes(num(x[1])))) ? '职业开头由职业页的星级指定，目前没有职业使用该故事。' : '';
    return (warn ? `<div class="alert">${ico('warn')}<div>${warn}</div></div>` : '') + F.group(F.drop('step', '播放阶段', STAGE.filter(([k]) => k !== 0 || !step)), [1, 4, 6].includes(step) ? F.pick('job', '限定职业', 'JobCfg', { empty: '不限' }) : '')
      + `<div class="ed-line">${ids.map((id, i) => {
        const x = s.get(PART, id), f = P.form(PART, id, F.ro), more = P.ui['more' + id], open = arr(x.cond).length || arr(x.effect).length || arr(x.evt).length || more;
        return `<article class="ed-p${num(P.ui.seg) === id ? ' on' : ''}" data-key="p${id}" data-seg="${id}"><b class="num">${i + 1}</b>${f.image('texture.0', '', { w: 208, h: 117, prefix: 'cg/', shape: 'wide-pic', empty: i ? '沿用上一段' : '选择画面' })}<div class="ed-t"><div class="ed-h"><input data-set="${PART}|${id}|title" data-kind="text" value="${esc(first(x.title) || '')}" placeholder="标题，留空显示年份" aria-label="标题" ${F.ro ? 'disabled' : ''}><span class="nb"><input class="nb-i" data-set="${PART}|${id}|date.0" data-kind="num" value="${esc(arr(x.date)[0] ?? '')}" inputmode="numeric" aria-label="年份" ${F.ro ? 'disabled' : ''}><small>年</small></span><small class="num">${strip(first(x.desc) || '').length} 字</small>${F.ro ? '' : `<button type="button" class="icon-button bare" data-do="ed-menu" data-id="${id}" data-i="${i}" aria-label="更多">${ico('more')}</button>`}</div><textarea data-set="${PART}|${id}|desc" data-kind="text" rows="3" placeholder="输入本段文字" ${F.ro ? 'disabled' : ''}>${esc(first(x.desc) || '')}</textarea>${open ? f.cond('cond', '出现条件', { empty: '始终播放' }) + f.effect('effect', '显示时的效果') + (arr(x.evt).length || more ? f.pick('evt.0', '番外事件', 'EvtCfg', { empty: '无' }) : '') : ''}</div></article>`;
      }).join('')}</div>${F.ro ? '' : `<div class="row wrap"><button type="button" class="tb-add" data-do="ed-add">${ico('plus')}添加段落</button>${opts.length ? '' : `<button type="button" class="tb-add" data-do="ed-opt">${ico('plus')}添加玩家选项</button>`}</div>`}
      ${opts.length ? `<div class="sec">玩家选项</div><div class="ed-opts">${opts.map((o, i) => optRow(P, o, i, F.ro)).join('')}</div>${F.ro || opts.length >= 4 ? '' : `<button type="button" class="tb-add" data-do="ed-opt">${ico('plus')}添加选项</button>`}` : ''}`;
  },
  side(P, r) {
    const s = P.s, ids = chain(s, r.id), at = ids.includes(num(P.ui.seg)) ? num(P.ui.seg) : ids[0], x = s.get(PART, at), g = P.ui.girl ? 1 : 0; let pic = ''; for (let i = ids.indexOf(at); i >= 0 && !pic; i--) { const t = arr(s.get(PART, ids[i]).texture); pic = t[Math.min(g, t.length - 1)] || ''; }
    const text = strip(first(x.desc) || '').replace(/\{(\d+)\}/g, (m, k) => ({ 0: '林小满', 1: '林小满', 2: '林', 3: '小满', 200: '大学', 521: '恋人', 522: '家人' })[k] || m), opts = at === ids.at(-1) ? arr(x.options) : [];
    return `<header class="b-hd"><h2>画面预览</h2><span class="seg"><button type="button" data-do="ed-girl" data-v="" aria-pressed="${!g}">男主角</button><button type="button" data-do="ed-girl" data-v="1" aria-pressed="${!!g}">女主角</button></span></header><div class="b-bd"><div class="ed-stage">${pic ? D.img([pic], '', false) : ''}<h5>${esc(first(x.title) || (arr(x.date)[0] ? arr(x.date)[0] + '年' : ''))}</h5>${opts.length ? `<div class="ed-btns">${opts.map(o => `<span>${esc(first(s.get(OPT, o)?.txt) || '选项')}</span>`).join('')}</div>` : ''}<p>${esc(text)}</p></div><div class="ed-dots">${ids.map((id, i) => `<button type="button" data-do="ed-see" data-v="${id}" class="${id === at ? 'on' : ''}" aria-label="第 ${i + 1} 段"></button>`).join('')}</div>${num(r.step) === 0 ? '' : `<p class="fd-n solo">可用占位符：{0} 主角姓名，{521} 恋人名，{200} 大学名。</p>`}${arr(x.texture).length && !P.readOnly && s.mine(PART, at) ? P.form(PART, at).image('texture.1', '女主角画面', { w: 208, h: 117, prefix: 'cg/', shape: 'wide-pic', empty: '与男主角相同' }) : ''}</div>`;
  },
  bind(P) { P.root.addEventListener('focusin', e => { const n = e.target.closest('[data-seg]'); if (n && P.ui.seg !== Number(n.dataset.seg)) { P.ui.seg = Number(n.dataset.seg); P.root.querySelectorAll('.ed-p').forEach(x => x.classList.toggle('on', x === n)); P.paint(); } }); },
  acts: {
    'ed-see'(P, b) { P.ui.seg = Number(b.dataset.v); P.paint(); }, 'ed-girl'(P, b) { P.ui.girl = !!b.dataset.v; P.paint(); },
    'ed-add'(P) { const ids = chain(P.s, P.id); let id; P.s.edit('添加段落', () => { id = insert(P.s, ids, ids.length); }); const h = headOf(P.s, id); P.ui.seg = id; if (String(h) !== P.id) P.id = h; P.draw(); requestAnimationFrame(() => requestAnimationFrame(() => P.root.querySelector(`[data-set="${PART}|${id}|desc"]`)?.focus())); },
    'ed-menu'(P, b) {
      const i = Number(b.dataset.i), id = Number(b.dataset.id), ids = chain(P.s, P.id), order = (label, fn) => P.s.edit(label, () => { const rows = ids.map(x => P.s.get(PART, x)); fn(rows); const start = ids[0]; relay(P.s, ids, rows, start); });
      D.menu(b, [{ label: '在后方插入段落', icon: 'plus', run: () => { let n; P.s.edit('插入段落', () => { n = insert(P.s, ids, i + 1); }); P.id = headOf(P.s, n); P.ui.seg = n; P.draw(); } }, i ? { label: '上移', icon: 'up', run: () => order('移动段落', r => r.splice(i - 1, 0, r.splice(i, 1)[0])) } : null, i < ids.length - 1 ? { label: '下移', icon: 'down', run: () => order('移动段落', r => r.splice(i + 1, 0, r.splice(i, 1)[0])) } : null, '-', { label: '条件、效果和番外事件', icon: 'filter', run: () => { P.ui['more' + id] = true; P.paint(); } }, ids.length > 1 ? { label: '删除段落', icon: 'trash', danger: true, run: () => order('删除段落', r => r.splice(i, 1)) } : null].filter((x, k, a) => x && !(x === '-' && !a[k + 1])));
    },
    'ed-opt'(P) { const s = P.s, ids = chain(s, P.id), at = ids.at(-1); s.edit('添加选项', () => { const oid = Number(s.add(OPT, { txt: '', part: 0, cond: [], part2: 0, effect: [] })); const to = newStory(s, 0, { date: s.get(PART, at).date }); s.set(OPT, oid, 'part', to); s.set(PART, at, 'options', [...arr(s.get(PART, at).options), oid]); }); },
    'ed-opt-cut'(P, b) { const s = P.s, at = chain(s, P.id).at(-1), id = Number(b.dataset.id); s.edit('删除选项', () => { s.set(PART, at, 'options', arr(s.get(PART, at).options).filter(x => num(x) !== id)); if (s.mine(OPT, id)) s.remove(OPT, id); }); },
    'ed-judge'(P, b) { P.ui['judge' + b.dataset.id] = true; P.paint(); },
    async 'ed-to'(P, b) { const s = P.s, id = b.dataset.id, k = b.dataset.k, v = await pickTarget(P, b, s.value(OPT, id, k), { dating: k === 'part' }); if (!v) return; s.edit('设置跳转', () => { if (v === 'dating') { s.set(OPT, id, 'part', 0); s.set(OPT, id, 'effect', [[101, 101]]); return; } const to = v === 'new' ? newStory(s, 0) : v; s.set(OPT, id, k, to); if (k === 'part') s.set(OPT, id, 'effect', []); }); },
  },
});

/* ── 职业 ── 潜力怎么算、几分几星、每个星级播哪条故事 */
const NEED = [[1, '智力'], [2, '情商'], [4, '体魄']], RANK = [[0, '不限'], [5, '尖子，550 分'], [6, '顶尖，575 分'], [7, '卓越，610 分'], [8, '学霸，650 分'], [9, '学神，690 分'], [10, '传奇，725 分']], RANKS = [[5, 550], [6, 575], [7, 610], [8, 650], [9, 690], [10, 725]];
const needOf = r => NEED.map(([a]) => [a, num(arr(r.needAttrs).findLast?.(x => num(x[0]) === a)?.[1] ?? 0)]);
const potential = (r, st) => Math.max(0, needOf(r).reduce((n, [a, k]) => n + Math.trunc(st[a] * k), 0) + Math.max(0, Math.trunc((st.score - 550) * num(r.scoreRate))) + Math.trunc(st.exp));
const rankOf = score => RANKS.filter(([, s]) => score >= s).at(-1)?.[0] || 0;
const starOf = (r, v, score) => { let star = 0; for (const x of arr(r.result)) { if (v < num(x[0]) || num(x[2]) >= 3 && rankOf(score) < num(r.scoreRankLv)) break; star = num(x[2]); } return star; };
D.page('jobs', {
  tables: ['JobCfg', 'JobUnlockCfg', PART], refs: ['PersonAttrCfg', 'PersonStateCfg'], table: 'JobCfg', about: '毕业时从已解锁的职业中选择。职业潜力决定星级，星级决定播放的职业故事。', owner: (P, t, id) => t === 'JobUnlockCfg' ? { ...P.def0.tabs[0], sel: String(P.s.get(t, id)?.job) } : null,
  list: { unit: '职业', add: '新建职业', glyph: 'flag', name: r => r.name, note: r => (arr(r.result).map(x => num(x[0])).filter(Boolean).join(' / ') || '0') + ' 潜力', make: P => { const s = P.s, parts = [1, 2, 3].map(() => newStory(s, 1)); return { name: '新职业', unlock: 0, needAttrs: [[1, 1], [2, 1], [4, 0]], scoreRate: 8, result: [[0, parts[0], 1], [3000, parts[1], 2], [5500, parts[2], 3]], scoreRankLv: 7, weight: [300, 1500, 2000], effect: [], effectTips: '' }; }, added(P, id) { for (const x of arr(P.s.get('JobCfg', id).result)) P.s.set(PART, x[1], 'job', Number(id)); }, copied(P, id, row) { for (const u of Object.values(P.s.all('JobUnlockCfg')).filter(u => num(u.job) === num(row.id))) { const c = structuredClone(u); delete c.id; P.s.add('JobUnlockCfg', { ...c, job: Number(id) }); } }, removed(P, ids) { P.s.remove('JobUnlockCfg', Object.values(P.s.local('JobUnlockCfg')).filter(u => ids.map(num).includes(num(u.job))).map(u => u.id)); freeStories(P.s, ids.map(num)); } },
  after(P, r) { if (!r || P.readOnly || !P.s.mine('JobCfg', P.id)) return; const want = needOf(r); if (JSON.stringify(want) !== JSON.stringify(r.needAttrs)) { const id = P.id; queueMicrotask(() => P.follow('JobCfg', id, { needAttrs: want })); } },
  edit(P, r, F) {
    const s = P.s, ways = Object.values(s.all('JobUnlockCfg')).filter(u => num(u.job) === num(r.id)), need = needOf(r), auto = num(r.unlock) === -1, sorted = arr(r.result).every((x, i, a) => !i ? num(x[0]) === 0 : num(x[0]) > num(a[i - 1][0]));
    return (sorted || F.ro ? '' : `<div class="alert">${ico('warn')}<div>所需潜力须从 0 开始并逐级升高，否则结局界面无法打开或高星级无法达到。</div></div>`) + (!auto && !ways.length && !F.ro ? `<div class="alert">${ico('warn')}<div>未设置解锁途径，结局中无法选择该职业。</div></div>` : '')
      + F.sec('潜力构成', '原版各职业三项系数之和为 2') + F.group(NEED.map(([a, l], i) => F.ro ? F.wrap(l + '系数', `<b class="num">${need[i][1]}</b>`) : F.num(`needAttrs.${i}.1`, l + '系数', { slider: true, min: 0, max: 2.5, step: .1 })), F.num('scoreRate', '成绩倍率', { slider: true, min: 0, max: 15, step: 1, note: '超过 550 分后，每高 1 分增加的潜力' }))
      + F.sec('星级') + F.table('result', '', [{ i: 2, label: '星级', flex: .6 }, { i: 0, label: '所需潜力', flex: .9, min: 0 }, { i: 1, label: '职业故事', flex: 2, spec: PART, filter: x => isHead(s, x), title: '选择职业故事' }], { add: '添加星级', blank: [7000, 0, arr(r.result).length + 1], pickFirst: false, max: 3 }) + F.group(F.drop('scoreRankLv', '3 星所需段位', RANK), ...[0, 1, 2].map(i => F.num('weight.' + i, `${i + 1} 星职业竞争力`, { min: 0, step: 100 })))
      + F.sec('达到 2 星的奖励') + F.effect('effect', '奖励') + F.text('effectTips', '奖励文字', { ph: '例如：解锁行动“摆摊”' })
      + F.sec('解锁') + F.group(F.seg('unlock', '适用主角', [[0, '不限'], [1, '仅男主角'], [2, '仅女主角'], [-1, '自动解锁']])) + (auto ? '' : ways.map((u, i) => { const f = P.form('JobUnlockCfg', u.id, F.ro); return `<article class="card" data-key="u${u.id}"><header><strong>途径 ${i + 1}</strong><span class="sp"></span>${F.ro ? '' : `<button type="button" class="icon-button bare" data-do="job-cut" data-id="${u.id}" aria-label="删除途径">${ico('trash')}</button>`}</header>${f.cond('cond', '解锁条件', { empty: '未设置条件，不会解锁' })}${f.text('tips', '解锁提示', { ph: '例如：精通 5 个兼职类行动' })}</article>`; }).join('') + (F.ro ? '' : `<button type="button" class="tb-add" data-do="job-way">${ico('plus')}添加解锁途径</button>`));
  },
  side(P, r) {
    const st = P.ui.pupil ||= { 1: 1000, 2: 1000, 4: 600, score: 600, exp: 300 }, v = potential(r, st), star = starOf(r, v, st.score), top = num(arr(r.result).at(-1)?.[0]) || 1, row = (k, l, max, step) => `<div class="fd"><div class="fd-l">${l}</div><span class="sl"><input type="range" min="0" max="${max}" step="${step}" value="${st[k]}" data-pupil="${k}" aria-label="${l}"><b class="num">${st[k]}</b></span></div>`;
    return `<header class="b-hd"><h2>潜力试算</h2></header><div class="b-bd"><div class="tv-say"><strong class="num">${v}</strong><span>${star ? star + ' 星' : '未达到 1 星'}</span></div><div class="job-bar"><i style="width:${Math.min(100, v / top * 100)}%"></i>${arr(r.result).map(x => `<b style="left:${Math.min(100, num(x[0]) / top * 100)}%"><em>${num(x[2])} 星</em></b>`).join('')}</div>${row(1, '智力', 2000, 50)}${row(2, '情商', 2000, 50)}${row(4, '体魄', 2000, 50)}${row('score', '总成绩', 750, 5)}${row('exp', '职业经历', 2000, 50)}<p class="fd-n solo">人生观和文理分科另有 ±20% 加成，未计入试算。</p></div>`;
  },
  bind(P) { P.root.addEventListener('input', e => { const k = e.target.dataset?.pupil; if (k) { P.ui.pupil[k] = Number(e.target.value); P.paint(); } }); },
  acts: { 'job-way'(P) { P.s.add('JobUnlockCfg', { job: Number(P.id), cond: [], tips: '' }); }, 'job-cut'(P, b) { P.s.remove('JobUnlockCfg', b.dataset.id); } },
});

/* ── 相亲 ── 三十岁仍单身时名单上的一张名片 */
const WANT = [[1, '智力'], [2, '情商'], [4, '体魄'], [9000, '职业竞争力']];
D.page('dating', {
  tables: ['EndingDatingCfg', PART, OPT], refs: ['KZoneAvatarCfg'], table: 'EndingDatingCfg', about: '主角三十岁仍单身并接受相亲时，最多显示 10 张符合条件的异性名片。',
  list: { unit: '相亲对象', add: '新建对象', glyph: 'love', name: r => r.name, note: r => `${r.age} 岁 · ${r.job || '无职业'}`, group: r => num(r.gender) === 1 ? '男性' : '女性', pic: (r, P) => D.pic(P.s, 'KZoneAvatarCfg', r.icon, 'li-pic round'), make: P => { const id = newStory(P.s, 0, { date: [2033, 5] }); return { name: '新对象', gender: 2, age: 30, job: '', personal: '无车无房', motto: '', icon: 9, cond: [], attrs: [[2, 1000]], jump: id, momTalk: '', fix: 1 }; }, removed(P, ids, gone) { for (const id of gone.map(r => num(r?.jump)).filter(Boolean)) freeStory(P.s, id); } },
  edit(P, r, F) {
    const want = arr(r.attrs)[0];
    return F.group(F.seg('gender', '性别', [[2, '女'], [1, '男']]), F.num('age', '年龄', { min: 18, max: 60, unit: '岁' }), F.text('job', '职业', { max: 8 }), F.drop('personal', '经济条件', ['有车有房', '有车无房', '无车有房', '无车无房'].map(v => [v, v])), F.pick('icon', '头像', 'KZoneAvatarCfg', { clear: false, nojump: true })) + F.text('motto', '爱心宣言', { max: 20 }) + F.text('momTalk', '妈妈的评价', { max: 24, note: '鼠标悬停在名片上时显示' })
      + F.sec('出现与要求') + F.cond('cond', '出现条件', { empty: '始终参与抽取' }) + (want ? F.group(F.drop('attrs.0.0', '对主角的要求', WANT), F.num('attrs.0.1', '最低数值', { slider: true, min: 0, max: 2500, step: 50 })) : F.wrap('对主角的要求', F.ro ? '无' : `<button type="button" class="tb-add" data-do="put" data-at="${esc(F.at('attrs'))}" data-v="[[2,1000]]">${ico('plus')}添加要求</button>`))
      + F.sec('相亲成功后') + F.pick('jump', '播放的故事', PART, { filter: x => isHead(P.s, x), title: '选择故事', clear: false });
  },
  side(P, r) { const pool = Object.values(P.s.all('EndingDatingCfg')).filter(x => num(x.gender) === num(r.gender)).length; return `<header class="b-hd"><h2>名片预览</h2></header><div class="b-bd"><div class="dt"><div class="dt-h">${D.pic(P.s, 'KZoneAvatarCfg', r.icon, 'dt-pic')}<div><strong>${esc(r.name || '')}</strong><span>${esc(r.age)} 岁 · ${num(r.gender) === 1 ? '男' : '女'}</span></div></div><dl><dt>职业</dt><dd>${esc(r.job || '—')}</dd><dt>条件</dt><dd>${esc(r.personal || '—')}</dd><dt>宣言</dt><dd>${esc(r.motto || '—')}</dd></dl>${arr(r.attrs)[0] ? `<p>要求${esc(WANT.find(([k]) => k === num(r.attrs[0][0]))?.[1] || '')}达到 <b class="num">${num(r.attrs[0][1])}</b></p>` : ''}</div><p class="fd-n solo">${num(r.gender) === 1 ? '男性' : '女性'}名单共 ${pool} 人，符合条件的人数超过 10 人时随机显示 10 人。</p></div>`; },
});

/* ── 珍贵记忆 ── 一张照片、一句感想，获得时给对应人生观加 1 点 */
const MEM = [[1, '进步', '#76ff64'], [2, '陪伴', '#ff8fc9'], [3, '责任', '#72dcfe'], [4, '洒脱', '#be89ff']], memColor = v => MEM.find(([k]) => k === num(v))?.[2] || '#fff';
D.page('memories', {
  tables: ['RenshengguanMemoryCfg', 'RenshengguanTypeCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg', 'JobCfg'], about: '满足条件时获得记忆，并为对应的人生观增加 1 点。某一类达到 3 点后可选择该人生观。',
  tabs: [
    { id: 'memory', label: '记忆', table: 'RenshengguanMemoryCfg', nameKey: 'title', namePh: '照片标题', list: { unit: '记忆', add: '新建记忆', glyph: 'image', name: r => r.title, note: r => first(r.desc), group: r => MEM.find(([k]) => k === num(r.type))?.[1] || '其他', badge: r => `<i class="dot" style="background:${memColor(r.type)}"></i>`, make: () => ({ title: '新记忆', type: 1, cond: [], desc: '', url: [], npcId: [], sceneId: 0 }) },
      edit(P, r, F) { const n = strip(first(r.desc) || '').length; return (!arr(r.cond).length && !F.ro ? `<div class="alert soft">${ico('info')}<div>未设置获得条件时不会自动获得，可在剧情效果中添加“获得人生回忆”。</div></div>` : '') + F.seg('type', '人生观', MEM.map(([k, l]) => [k, l])) + `<div class="fg">${F.image('url.0', '照片', { w: 267, h: 166, prefix: 'cg/', shape: 'wide-pic', note: '建议比例 356 × 222' })}${arr(r.url)[0] || first(r.url) ? F.image('url.1', '女主角照片', { w: 267, h: 166, prefix: 'cg/', shape: 'wide-pic', empty: '与男主角相同' }) : ''}</div>` + F.area('desc', '感想', { rows: 3, note: `${n} 字${n > 47 ? '，超过 47 字时总结卡可能显示不全' : ''}` }) + F.cond('cond', '获得条件', { empty: '不会自动获得' }); },
      side(P, r) { const all = Object.values(P.s.all('RenshengguanMemoryCfg')), top = Math.max(...MEM.map(([k]) => all.filter(x => num(x.type) === k).length), 1); return `<header class="b-hd"><h2>照片预览</h2></header><div class="b-bd"><div class="mem" style="--mem:${memColor(r.type)}"><div class="mem-p">${first(r.url) ? D.img([first(r.url)], '', false) : ''}</div><strong>${esc(r.title || '')}</strong><p>${esc(first(r.desc) || '')}</p></div><div class="sec">各类记忆数量</div>${MEM.map(([k, l, c]) => { const n = all.filter(x => num(x.type) === k).length; return `<div class="mem-n"><span>${l}</span><i style="width:${n / top * 100}%;background:${c}"></i><b class="num">${n}</b></div>`; }).join('')}</div>`; } },
    { id: 'type', label: '人生观', table: 'RenshengguanTypeCfg', fixed: true, nameKey: 'title', list: { unit: '人生观', name: r => r.title, note: r => first(r.desc) }, edit(P, r, F) { return F.area('desc', '宣言', { rows: 2 }) + F.area('effectTxt', '开启效果说明', { rows: 3, note: '选择界面显示的文字，不会随实际效果自动更新' }) + F.group(F.colour('colors.0', '主色'), F.colour('colors.1', '副色')) + F.effect('effect', '开启效果', { empty: '至少保留一项，否则无法开启' }); } },
  ],
});
})();
