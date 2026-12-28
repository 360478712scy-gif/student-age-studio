/* 人生：结局、职业、相亲、珍贵记忆 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip, sr } = D, L = D.logic, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [];
/* 新条目没有名称可填时，光标直接落在要写的第一处 */
const caret = (P, at) => requestAnimationFrame(() => requestAnimationFrame(() => { const n = P.root.querySelector(at); n?.focus(); n?.select?.(); }));
const brief = (P, kind, rows, n) => { D.talkNames?.(P.s, kind, rows); return P.brief(kind, rows, n); };
const PART = 'EndingPartCfg', OPT = 'EndingOptionCfg';

/* ── 结局 ── 游戏里一条故事就是一串连号的段落。作者只看到故事和段落，编号、阶段、衔接全部自动 */
const STAGE = [[2, '大学时期'], [3, '感情与婚姻'], [45, '三十岁'], [5, '三十五岁后'], [7, '附加阶段'], [8, '尾声'], [1, '职业开头'], [4, '职业中段'], [6, '职业后段'], [0, '分支故事']], stageName = v => STAGE.find(([k]) => k === num(v))?.[1] || '阶段 ' + v;
const isHead = (s, r) => num(r.step) > 0 || !s.get(PART, num(r.id) - 1);
const chain = (s, id) => { const out = [num(id)]; for (let n = num(id) + 1; ; n++) { const r = s.get(PART, n); if (!r || num(r.step)) return out; out.push(n); } };
const headOf = (s, id) => { let n = num(id); while (!num(s.get(PART, n)?.step) && s.get(PART, n - 1)) n--; return n; };
const partText = r => strip(first(r?.title) || '') || strip(first(r?.desc) || '').slice(0, 26);
/* 还没写内容的故事按它的去处称呼：哪个选项的分支、职业的几星、与谁相亲成功。列表与下拉里的几条空白故事才分得清 */
const optText = (s, o) => { const t = strip(first(o.txt) || ''), at = t ? null : Object.values(s.all(PART)).find(p => arr(p.options).map(num).includes(num(o.id))); return t ? t.length > 16 ? t.slice(0, 15) + '…' : t : at ? `${partText(at) || stageName(s.get(PART, headOf(s, at.id)).step)}，选项 ${arr(at.options).map(num).indexOf(num(o.id)) + 1}` : '未填写的选项'; };
function place(s, id) {
  const head = headOf(s, id), r = s.get(PART, head); if (head !== num(id)) return `${storyName(s, head, '')}，第 ${num(id) - head + 1} 段`;
  for (const j of Object.values(s.all('JobCfg'))) { const x = arr(j.result).find(x => num(x[1]) === head); if (x) return `${strip(j.name) || '未命名职业'} ${num(x[2])} 星`; }
  for (const o of Object.values(s.all(OPT))) if ([o.part, o.part2].map(num).includes(head)) return `分支：${optText(s, o)}${num(o.part) === head ? '' : '，不满足判定时'}`;
  const d = Object.values(s.all('EndingDatingCfg')).find(d => num(d.jump) === head); return d ? `${strip(d.name) || '未命名对象'}，相亲成功后` : num(r.job) ? `${strip(s.all('JobCfg')[r.job]?.name) || '职业'}，${stageName(r.step)}` : stageName(r.step);
}
const storyName = (s, id, mark = '（未编写）') => { const r = s.get(PART, id); return r ? partText(r) || place(s, id) + (unwritten(r) ? mark : '') : '已删除的段落'; };
D.NAMES[PART] = (r, s, id) => s.now[PART] ? storyName(s, id ?? r.id) : '';
/* 找一段 60 个都空着的编号 */
function block(s) { let n = Math.floor(num(s.newId(PART)) / 100) * 100 + 1; const free = a => { for (let i = a - 1; i < a + 60; i++) if (s.get(PART, i)) return false; return true; }; while (!free(n)) n += 100; return n; }
/* 职业删除后，随它建出、还没写内容的开头故事一起退回。写过内容的留下，改归仍在使用它的职业 */
const unwritten = r => !strip(first(r.title) || '') && !strip(first(r.desc) || '') && !['texture', 'options', 'evt', 'effect', 'cond'].some(k => arr(r[k]).length);
const freeStory = (s, id) => { const ids = chain(s, id), used = [...Object.values(s.all(OPT)).flatMap(o => [o.part, o.part2]), ...Object.values(s.all('EndingDatingCfg')).map(d => d.jump), ...Object.values(s.all('JobCfg')).flatMap(j => arr(j.result).map(x => x[1]))].map(num); if (s.mine(PART, id) && !s.native(PART, id) && !num(s.get(PART, id).step) && !s.get(PART, num(id) - 1) && !used.includes(num(id)) && ids.every(i => unwritten(s.get(PART, i)))) s.remove(PART, ids); };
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
  const lead = s.get(PART, ids[0]), step = lead.step, map = new Map(), end = s.get(PART, ids.at(-1)), last = rows.length - 1; if (arr(end?.options).length && num(rows[last]?.id) !== num(end.id)) rows = rows.map((r, i) => i === last ? { ...r, options: [...arr(r.options), ...arr(end.options)] } : num(r.id) === num(end.id) ? { ...r, options: [] } : r);   // 故事末尾的选项跟着移到新的最后一段，留在中间会让故事提前结束
  rows.forEach((r, i) => { if (r.id !== undefined) map.set(num(r.id), start + i); });
  s.remove(PART, ids); rows.forEach((r, i) => s.add(PART, { ...r, step: i ? 0 : step, type: lead.type, job: lead.job }, start + i)); follow(s, map); return map;
}
const blank = () => ({ title: '', date: [2016, 9], desc: '', texture: [], cond: [], effect: [], options: [], evt: [] });
/* 在故事末尾或中间加一段；后面的编号被占用时整串搬到新的位置 */
function insert(s, ids, at) { const rows = ids.map(i => s.get(PART, i)), prev = rows[at - 1]; rows.splice(at, 0, { ...blank(), date: prev?.date || [2016, 9] }); const room = ids.length + 1, ok = !s.get(PART, ids[0] + room - 1) || ids.includes(ids[0] + room - 1); const start = ok ? ids[0] : block(s); relay(s, ids, rows, start); return start + at; }
const newStory = (s, step, extra = {}) => { const id = block(s); s.add(PART, { ...blank(), step, type: [2, 3, 5].includes(step) ? 1 : 0, job: 0, ...extra }, id); return id; };
/* 选项自己的分支就在它的右边，不必再写一遍选项文字 */
const target = (P, v, o) => num(v) ? storyName(P.s, v).replace(partText(P.s.get(PART, v)) ? '' : `分支：${optText(P.s, o)}`, m => m && '分支故事') : '';
async function pickTarget(P, b, value, { dating = false } = {}) {
  const it = await D.menu(b, [{ label: '新建分支故事', icon: 'plus', v: 'new' }, { label: '选择已有段落', icon: 'story', v: 'pick' }, ...(dating ? [{ label: '打开相亲名单', icon: 'love', v: 'dating' }] : [])]); if (!it) return null;
  if (it.v === 'pick') return D.pickRecord(P.s, PART, { title: '选择段落', value }); return it.v;
}
/* 选项一行一个：文字、去向、判定从左到右对齐，判定点开后在这一行下面设置 */
const optRow = (P, oid, i, ro) => {
  const s = P.s, o = s.get(OPT, oid); if (!o) return ''; const F = P.form(OPT, oid, ro), dis = ro ? 'disabled' : '', n = arr(o.cond).length, open = P.ui.part === oid + 'j', dating = !num(o.part) && arr(o.effect).some(e => num(e[0]) === 101);
  const go = (k, v) => `<button type="button" class="dp" data-do="ed-to" data-id="${oid}" data-k="${k}" data-tip="${k === 'part' ? '选择后播放的故事' : '不满足时播放的故事'}" ${dis}>${ico('next')}<span>${esc(k === 'part' && dating ? '打开相亲名单' : target(P, v, o) || '未设置')}</span>${ico('down')}</button>`;
  return `<div class="ed-o" data-key="o${oid}"><b class="num">${i + 1}</b><input data-set="${OPT}|${oid}|txt" data-kind="text" value="${esc(first(o.txt) || '')}" placeholder="选项文字" aria-label="选项 ${i + 1}" ${dis}>${go('part', o.part)}<button type="button" class="lf-b${n ? ' set' : ''}" data-do="ed-part" data-id="${oid}" data-k="j" aria-expanded="${open}" ${dating || ro && !n ? 'disabled' : ''}>判定<b class="num">${n || ''}</b></button>${ro ? '<i></i>' : `<button type="button" class="icon-button bare" data-do="ed-opt-cut" data-id="${oid}" aria-label="删除选项">${ico('trash')}</button>`}</div>`
    + (n && !open ? `<button type="button" class="lf-s ed-x" data-key="s${oid}" data-do="ed-part" data-id="${oid}" data-k="j">${esc('判定：' + brief(P, 'cond', o.cond, 2) + '，不满足时播放' + (target(P, o.part2, o) || '（未设置）'))}</button>` : '')
    + (open ? `<div class="lf-d ed-x" data-key="d${oid}">${F.cond('cond', '满足以下条件时播放上方的故事', { empty: '始终满足' })}<div class="go"><span>不满足时</span>${go('part2', o.part2)}</div></div>` : '');
};
/* 新选项连同它接续的分支故事一起建好 */
function option(P, txt) { const s = P.s, at = chain(s, P.id).at(-1); s.edit('添加选项', () => { const oid = Number(s.add(OPT, { txt, part: 0, cond: [], part2: 0, effect: [] })), to = newStory(s, 0, { date: s.get(PART, at).date }); s.set(OPT, oid, 'part', to); s.set(PART, at, 'options', [...arr(s.get(PART, at).options), oid]); }); P.draw(); }
D.page('endings', {
  tables: [PART, OPT, 'EndingDatingCfg', 'JobCfg'], refs: ['PersonCfg', 'EvtCfg'], table: PART, nameKey: null, about: '毕业后按“大学时期、感情与婚姻、三十五岁后”的顺序播放结局故事，每条故事由若干段画面和文字组成。', owner: (P, t, id) => { if (t !== OPT) return null; const row = Object.values(P.s.all(PART)).find(r => arr(r.options).map(num).includes(num(id))); return row ? { ...P.def0.tabs[0], sel: String(headOf(P.s, row.id)) } : null; },
  list: { unit: '故事', add: '新建故事', glyph: 'life', name: (r, P) => storyName(P.s, r.id, ''), filter: (r, P) => isHead(P.s, r), group: r => stageName(r.step), note: (r, P) => { const ids = chain(P.s, r.id); return [ids.length + ' 段', ids.every(i => unwritten(P.s.get(PART, i))) ? '未编写' : num(r.job) ? P.name('JobCfg', r.job) : ''].filter(Boolean).join(' · '); }, sort: (a, b) => STAGE.findIndex(([k]) => k === num(a.step)) - STAGE.findIndex(([k]) => k === num(b.step)) || num(a.job) - num(b.job) || num(a.id) - num(b.id),
    make: P => ({ ...blank(), step: 2, type: 1, job: 0, id: block(P.s) }), added: P => caret(P, '.ed-h>input'), copyId: P => block(P.s), copied: (P, k, row) => { chain(P.s, row.id).slice(1).forEach((x, i) => P.s.add(PART, { ...P.s.get(PART, x), step: 0 }, num(k) + i + 1)); }, removed: (P, ids) => { for (const id of ids) for (let n = num(id) + 1; P.s.mine(PART, n) && !num(P.s.get(PART, n).step); n++) P.s.remove(PART, n); } },
  on: { step(P, id, v) { P.s.set(PART, id, 'type', [2, 3, 5].includes(num(v)) ? 1 : 0); } },
  head(P, r, F) { return `<h2 class="b-name">${esc(storyName(P.s, r.id, ''))}</h2><span class="tag">${esc(stageName(r.step))}</span>`; },
  edit(P, r, F) {
    const s = P.s, ids = chain(s, r.id), step = num(r.step), last = s.get(PART, ids.at(-1)), opts = arr(last.options), jumped = !step && [...Object.values(s.all(OPT)).flatMap(o => [o.part, o.part2]), ...Object.values(s.all('EndingDatingCfg')).map(d => d.jump), ...Object.values(s.all('JobCfg')).flatMap(j => arr(j.result).map(x => x[1]))].map(num).includes(num(r.id));
    const warn = F.ro ? '' : !step && !jumped ? '没有选项、相亲或职业指向该故事，不会播放。' : [4, 6].includes(step) && !num(r.job) ? '职业中段和后段优先播放原版各职业的故事，未限定职业的故事几乎不会播放。' : step === 1 && !Object.values(s.all('JobCfg')).some(j => arr(j.result).some(x => ids.includes(num(x[1])))) ? '职业开头由职业页的星级指定，目前没有职业使用该故事。' : '';
    const dis = F.ro ? 'disabled' : '', part = id => {
      const x = s.get(PART, id), f = P.form(PART, id, F.ro), i = ids.indexOf(id), open = String(P.ui.part || '').startsWith(id) ? P.ui.part.slice(String(id).length) : '', n = { c: arr(x.cond).length, e: arr(x.effect).length, v: arr(x.evt).filter(num).length }, on = num(P.ui.seg) === id;
      const said = [n.c && '出现条件：' + brief(P, 'cond', x.cond, 2), n.e && '效果：' + brief(P, 'effect', x.effect, 2), n.v && '番外事件：' + P.name('EvtCfg', x.evt[0])].filter(Boolean).join('　');
      return `<article class="ed-p${on ? ' on' : ''}" data-key="p${id}" data-seg="${id}"><b class="num">${i + 1}</b>${f.image('texture.0', '', { w: 192, h: 108, prefix: 'cg/', shape: 'wide-pic', empty: i ? '沿用上一段' : '选择画面' })}<div class="ed-t"><div class="ed-h"><input data-set="${PART}|${id}|title" data-kind="text" value="${esc(first(x.title) || '')}" placeholder="标题，留空显示年份" aria-label="标题" ${dis}><span class="nb"><input class="nb-i" data-set="${PART}|${id}|date.0" data-kind="num" value="${esc(arr(x.date)[0] ?? '')}" inputmode="numeric" aria-label="年份" ${dis}><small>年</small></span></div><textarea data-set="${PART}|${id}|desc" data-kind="text" rows="3" placeholder="输入本段文字" ${dis}>${esc(first(x.desc) || '')}</textarea>
<div class="ed-b">${[['c', '条件'], ['e', '效果'], ['v', '番外事件']].map(([k, l]) => `<button type="button" class="lf-b${n[k] ? ' set' : ''}" data-do="ed-part" data-id="${id}" data-k="${k}" aria-expanded="${open === k}" ${F.ro && !n[k] ? 'disabled' : ''}>${l}<b class="num">${n[k] || ''}</b></button>`).join('')}<small class="num">${strip(first(x.desc) || '').length} 字</small>${F.ro ? '' : `<button type="button" class="icon-button bare" data-do="ed-menu" data-id="${id}" data-i="${i}" aria-label="更多">${ico('more')}</button>`}</div>${said && !open ? `<button type="button" class="lf-s" data-do="ed-part" data-id="${id}" data-k="${n.c ? 'c' : n.e ? 'e' : 'v'}">${esc(said)}</button>` : ''}${open ? `<div class="lf-d" data-key="d${open}">${open === 'c' ? f.cond('cond', '满足以下条件时播放本段', { empty: '始终播放' }) : open === 'e' ? f.effect('effect', '播放本段时的效果') : f.pick('evt.0', '番外事件', 'EvtCfg', { empty: '选择事件' })}</div>` : ''}</div></article>`;
    };
    return `${sr.all({ key: 'when' }, sr('when', '播放阶段', [F.drop('step', '', STAGE.filter(([k]) => k !== 0 || !step)), [1, 4, 6].includes(step) ? F.pick('job', '限定职业', 'JobCfg', { empty: '不限' }) : ''], { bad: warn ? [warn] : [] }))}
<div class="ed-line" data-key="line">${ids.map((id, i) => part(id) + (id !== ids.at(-1) && arr(s.get(PART, id).options).length ? `<div class="ed-mid" data-key="m${id}"><div class="sec">玩家选项<small>第 ${i + 1} 段结束后显示，之后的段落仅由选项播放</small></div>${arr(s.get(PART, id).options).map((o, n) => optRow(P, o, n, F.ro)).join('')}</div>` : '')).join('')}</div>${F.ro ? '' : `<div class="row wrap" data-key="add"><button type="button" class="tb-add" data-do="ed-add">${ico('plus')}添加段落</button>${opts.length ? '' : `<button type="button" class="tb-add" data-do="ed-opt" data-tip="最后一段结束后由玩家选择">${ico('plus')}添加玩家选项</button>`}</div>`}
${opts.length ? `<div class="sec" data-key="opts">玩家选项<small>最后一段结束后显示</small></div><div data-key="list">${opts.map((o, i) => optRow(P, o, i, F.ro)).join('')}${F.ro || opts.length >= 4 ? '' : `<div class="ed-o new" data-key="new"><b class="num">${opts.length + 1}</b><input data-newopt placeholder="输入新选项，按回车键添加" aria-label="新选项"></div>`}</div>` : ''}`;
  },
  side(P, r) {
    const s = P.s, ids = chain(s, r.id), at = ids.includes(num(P.ui.seg)) ? num(P.ui.seg) : ids[0], x = s.get(PART, at), g = P.ui.girl ? 1 : 0; let pic = ''; for (let i = ids.indexOf(at); i >= 0 && !pic; i--) { const t = arr(s.get(PART, ids[i]).texture); pic = t[Math.min(g, t.length - 1)] || ''; }
    const text = strip(first(x.desc) || '').replace(/\{(\d+)\}/g, (m, k) => ({ 0: '林小满', 1: '林小满', 2: '林', 3: '小满', 200: '大学', 521: '恋人', 522: '家人' })[k] || m), opts = arr(x.options);
    return `<header class="b-hd"><h2>画面预览</h2><span class="seg"><button type="button" data-do="ed-girl" data-v="" aria-pressed="${!g}">男主角</button><button type="button" data-do="ed-girl" data-v="1" aria-pressed="${!!g}">女主角</button></span></header><div class="b-bd"><div class="ed-stage">${pic ? D.img([pic], '', false) : ''}<h5>${esc(first(x.title) || (arr(x.date)[0] ? arr(x.date)[0] + '年' : ''))}</h5>${opts.length ? `<div class="ed-btns">${opts.map(o => `<span>${esc(first(s.get(OPT, o)?.txt) || '选项')}</span>`).join('')}</div>` : ''}<p>${esc(text)}</p></div><div class="ed-dots">${ids.map((id, i) => `<button type="button" data-do="ed-see" data-v="${id}" class="${id === at ? 'on' : ''}" aria-label="第 ${i + 1} 段"></button>`).join('')}</div>${num(r.step) === 0 ? '' : `<p class="fd-n solo">可用占位符：{0} 主角姓名，{521} 恋人名，{200} 大学名。</p>`}${arr(x.texture).length && !P.readOnly && s.mine(PART, at) ? P.form(PART, at).image('texture.1', '女主角画面', { w: 208, h: 117, prefix: 'cg/', shape: 'wide-pic', empty: '与男主角相同' }) : ''}</div>`;
  },
  bind(P) {
    /* 选项中回车到下一个，最后一行输入即新增；标题中回车到正文 */
    const put = n => { const v = n.value.trim(); if (!v) return false; n.value = ''; option(P, v); return true; };
    P.root.addEventListener('keydown', e => { const n = e.target; if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229) return; if (n.matches?.('.ed-h>input')) { e.preventDefault(); n.closest('.ed-t').querySelector('textarea').focus(); } else if (n.matches?.('.ed-o>input')) { e.preventDefault(); if (n.matches('[data-newopt]')) { if (put(n)) requestAnimationFrame(() => requestAnimationFrame(() => (P.root.querySelector('[data-newopt]') || [...P.root.querySelectorAll('.ed-o>input')].at(-1))?.focus())); return; } const all = [...P.root.querySelectorAll('.ed-o>input')]; all[all.indexOf(n) + 1]?.focus(); } });
    P.root.addEventListener('focusout', e => { if (e.target.matches?.('[data-newopt]') && document.activeElement !== e.target) put(e.target); });
    P.root.addEventListener('studio-take', e => { if (!e.target.matches('[data-newopt]')) return; const held = document.activeElement === e.target; if (put(e.target) && held) requestAnimationFrame(() => requestAnimationFrame(() => P.root.querySelector('[data-newopt]')?.focus())); });
    P.root.addEventListener('focusin', e => { const n = e.target.closest('[data-seg]'); if (n && P.ui.seg !== Number(n.dataset.seg)) { P.ui.seg = Number(n.dataset.seg); P.root.querySelectorAll('.ed-p').forEach(x => x.classList.toggle('on', x === n)); P.paint(); } }); },
  acts: {
    'ed-see'(P, b) { P.ui.seg = Number(b.dataset.v); P.paint(); }, 'ed-girl'(P, b) { P.ui.girl = !!b.dataset.v; P.paint(); },
    'ed-add'(P) { const ids = chain(P.s, P.id); let id; P.s.edit('添加段落', () => { id = insert(P.s, ids, ids.length); }); const h = headOf(P.s, id); P.ui.seg = id; if (String(h) !== P.id) P.id = h; P.draw(); requestAnimationFrame(() => requestAnimationFrame(() => P.root.querySelector(`[data-set="${PART}|${id}|desc"]`)?.focus())); },
    'ed-menu'(P, b) {
      const i = Number(b.dataset.i), id = Number(b.dataset.id), ids = chain(P.s, P.id), order = (label, fn) => P.s.edit(label, () => { const rows = ids.map(x => P.s.get(PART, x)); fn(rows); const start = ids[0]; relay(P.s, ids, rows, start); });
      D.menu(b, [{ label: '在后方插入段落', icon: 'plus', run: () => { let n; P.s.edit('插入段落', () => { n = insert(P.s, ids, i + 1); }); P.id = headOf(P.s, n); P.ui.seg = n; P.draw(); } }, i ? { label: '上移', icon: 'up', run: () => order('移动段落', r => r.splice(i - 1, 0, r.splice(i, 1)[0])) } : null, i < ids.length - 1 ? { label: '下移', icon: 'down', run: () => order('移动段落', r => r.splice(i + 1, 0, r.splice(i, 1)[0])) } : null, '-', ids.length > 1 ? { label: '删除段落', icon: 'trash', danger: true, run: () => order('删除段落', r => r.splice(i, 1)) } : null].filter((x, k, a) => x && !(x === '-' && !a[k + 1])));
    },
    'ed-part'(P, b) { const k = b.dataset.id + b.dataset.k; P.ui.part = P.ui.part === k ? '' : k; P.draw(); },
    'ed-opt'(P) { option(P, ''); [...P.root.querySelectorAll('.ed-o:not(.new)>input')].at(-1)?.focus(); },
    'ed-opt-cut'(P, b) { const s = P.s, id = Number(b.dataset.id), at = chain(s, P.id).find(x => arr(s.get(PART, x).options).map(num).includes(id)); s.edit('删除选项', () => { s.set(PART, at, 'options', arr(s.get(PART, at).options).filter(x => num(x) !== id)); if (s.mine(OPT, id)) s.remove(OPT, id); }); },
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
  tables: ['JobCfg', 'JobUnlockCfg', PART, OPT, 'EndingDatingCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg'], table: 'JobCfg', about: '毕业时从已解锁的职业中选择。职业潜力决定星级，星级决定播放的职业故事。', owner: (P, t, id) => t === 'JobUnlockCfg' ? { ...P.def0.tabs[0], sel: String(P.s.get(t, id)?.job) } : null,
  list: { unit: '职业', add: '新建职业', glyph: 'flag', name: r => r.name, note: r => (arr(r.result).map(x => num(x[0])).filter(Boolean).join(' / ') || '0') + ' 潜力', make: P => { const s = P.s, parts = [1, 2, 3].map(() => newStory(s, 1)); return { name: '新职业', unlock: 0, needAttrs: [[1, 1], [2, 1], [4, 0]], scoreRate: 8, result: [[0, parts[0], 1], [3000, parts[1], 2], [5500, parts[2], 3]], scoreRankLv: 7, weight: [300, 1500, 2000], effect: [], effectTips: '' }; }, added(P, id) { for (const x of arr(P.s.get('JobCfg', id).result)) P.s.set(PART, x[1], 'job', Number(id)); }, copied(P, id, row) { for (const u of Object.values(P.s.all('JobUnlockCfg')).filter(u => num(u.job) === num(row.id))) { const c = structuredClone(u); delete c.id; P.s.add('JobUnlockCfg', { ...c, job: Number(id) }); } }, removed(P, ids) { P.s.remove('JobUnlockCfg', Object.values(P.s.local('JobUnlockCfg')).filter(u => ids.map(num).includes(num(u.job))).map(u => u.id)); freeStories(P.s, ids.map(num)); },
    // 随职业一起删除的空白故事不算引用
    along: (P, ids) => Object.values(P.s.local(PART)).filter(r => ids.map(num).includes(num(r.job))).map(r => chain(P.s, r.id)).filter(c => c.every(i => unwritten(P.s.get(PART, i)))).flat().map(i => PART + '|' + i) },
  after(P, r) { if (!r || P.readOnly || !P.s.mine('JobCfg', P.id)) return; const want = needOf(r); if (JSON.stringify(want) !== JSON.stringify(r.needAttrs)) { const id = P.id; queueMicrotask(() => P.follow('JobCfg', id, { needAttrs: want })); } },
  edit(P, r, F) {
    const s = P.s, ways = Object.values(s.all('JobUnlockCfg')).filter(u => num(u.job) === num(r.id)), need = needOf(r), auto = num(r.unlock) === -1, sorted = arr(r.result).every((x, i, a) => !i ? num(x[0]) === 0 : num(x[0]) > num(a[i - 1][0]));
    const dis = F.ro ? 'disabled' : '', cell = (path, tail = '') => `<input class="nb-i" data-set="${esc(F.at(path))}" data-kind="num" data-min="0" value="${num(s.value('JobCfg', r.id, path))}" inputmode="numeric" ${dis}>${tail}`;
    /* 星级一行一个：所需潜力、职业故事、职业竞争力在每一行上对齐 */
    const star = (x, i) => { const n = num(x[2]), at = `result.${i}.1`, to = s.get(PART, x[1]); P.drops.set(F.at(at), { spec: PART, filter: y => isHead(s, y), title: '选择职业故事' }); return `<div class="jb-r" data-key="${i}"><span>${cell(`result.${i}.2`)}星</span><span>${cell(`result.${i}.0`)}</span><button type="button" class="dp" data-do="pick" data-at="${esc(F.at(at))}" ${dis}>${ico('story')}<span>${esc(to ? storyName(s, x[1]).replace(`${strip(r.name) || '未命名职业'} ${n} 星（未编写）`, '未编写') : '选择职业故事')}</span>${ico('down')}</button><span>${n >= 1 && n <= 3 ? cell('weight.' + (n - 1)) : ''}</span>${F.ro ? '<i></i>' : `<button type="button" class="icon-button bare" data-do="cut" data-at="${esc(F.at('result'))}" data-i="${i}" aria-label="删除星级">${ico('x')}</button>`}</div>`; };
    return ''
      /* 毕业时先看是否解锁，再算潜力，最后按星级播放故事：编辑区也按这个次序 */
      + '<div class="sec" data-key="s-lock">解锁</div>' + sr.all({ key: 'lock' }, F.seg('unlock', '适用主角', [[0, '不限'], [1, '仅男主角'], [2, '仅女主角'], [-1, '自动解锁']])) + (auto ? '' : ways.map((u, i) => { const f = P.form('JobUnlockCfg', u.id, F.ro); return sr.all({ key: 'u' + u.id, cls: 'jb-w' }, f.cond('cond', '途径 ' + (i + 1), { empty: '未设置条件，不会解锁' }), sr('tips', '解锁提示', [f.text('tips', '', { ph: '例如：精通 5 个兼职类行动', cls: 'grow' }), F.ro || !s.mine('JobUnlockCfg', u.id) ? '' : `<button type="button" class="icon-button bare" data-do="job-cut" data-id="${u.id}" data-tip="${s.native('JobUnlockCfg', u.id) ? '恢复原版' : '删除该途径'}" aria-label="${s.native('JobUnlockCfg', u.id) ? '恢复原版' : '删除途径'}">${ico(s.native('JobUnlockCfg', u.id) ? 'undo' : 'trash')}</button>`])); }).join('') + (F.ro ? ways.length ? '' : sr.all({ key: 'way', cls: 'jb-w' }, sr('way', '解锁途径', '<span class="note">无</span>')) : sr.all({ key: 'way', cls: 'jb-w' }, sr('way', ways.length ? '' : '解锁途径', [`<button type="button" class="tb-add" data-do="job-way">${ico('plus')}添加解锁途径</button>`, ways.length ? '' : '<span class="note bad">未设置解锁途径，结局中无法选择该职业。</span>']))))
      + '<div class="sec" data-key="s-rate">职业潜力</div>' + sr.all({ key: 'rate', cls: 'jb-a' }, NEED.map(([a, l], i) => F.ro ? sr('need' + a, l + '系数', `<p class="sr-say"><b class="num">${need[i][1]}</b></p>`) : F.num(`needAttrs.${i}.1`, l + '系数', { slider: true, min: 0, max: 2.5, step: .1, tip: i ? '' : '原版各职业三项系数之和为 2' })), F.num('scoreRate', '成绩倍率', { slider: true, min: 0, max: 15, step: 1, tip: '超过 550 分后，每高 1 分增加的潜力' }))
      + `<div class="sec" data-key="s-star">星级</div><div class="jb" data-key="star" data-hot="${esc(F.at('result'))}"><div class="jb-h"><span>星级</span><span>所需潜力</span><span>职业故事</span><span>职业竞争力</span></div>${arr(r.result).map(star).join('')}${sorted || F.ro ? '' : `<p class="sr-bad" data-key="bad">${ico('warn')}所需潜力须从 0 开始并逐级升高，否则结局界面无法打开或高星级无法达到。</p>`}${F.ro || arr(r.result).length >= 3 ? '' : `<button type="button" class="tb-add" data-key="add" data-do="grow" data-at="${esc(F.at('result'))}" data-row="${esc(JSON.stringify([7000, 0, arr(r.result).length + 1]))}">${ico('plus')}添加星级</button>`}</div>`
      + sr.all({ key: 'form' }, F.drop('scoreRankLv', '3 星段位', RANK, { tip: '达到 3 星所需的总成绩段位' }), F.effect('effect', '2 星奖励', { empty: '无奖励', quick: arr(r.effect).length || F.ro ? [] : [['添加行动', [40, 1, 2001]], ['获得状态', [7, 2, 10]], ['商店上架商品', [61, 2, 44]]] }), F.text('effectTips', '奖励文字', { ph: '例如：解锁行动“摆摊”' }));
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
  tables: ['EndingDatingCfg', PART, OPT, 'JobCfg'], refs: ['KZoneAvatarCfg'], table: 'EndingDatingCfg', nameKey: null, about: '主角三十岁仍单身并接受相亲时，最多显示 10 张符合条件的异性名片。',
  list: { unit: '相亲对象', add: '新建对象', glyph: 'love', name: r => r.name, note: r => `${num(r.age)} 岁 · ${r.job || '无职业'}`, group: r => num(r.gender) === 1 ? '男性' : '女性', pic: (r, P) => D.pic(P.s, 'KZoneAvatarCfg', r.icon, 'li-pic round'), make: P => { const id = newStory(P.s, 0, { date: [2033, 5] }); return { name: '新对象', gender: 2, age: 30, job: '', personal: '无车无房', motto: '', icon: 9, cond: [], attrs: [[2, 1000]], jump: id, momTalk: '', fix: 1 }; }, added: P => caret(P, '.dt-n input'), removed(P, ids, gone) { for (const id of gone.map(r => num(r?.jump)).filter(Boolean)) freeStory(P.s, id); } },
  /* 名片上有的直接在名片上写，名片不显示的（出现条件、成功后的故事、妈妈的评价）放在右侧 */
  edit(P, r, F) {
    const want = arr(r.attrs)[0], at = esc(F.at('icon')), dis = F.ro ? 'disabled' : ''; P.drops.set(F.at('icon'), { spec: 'KZoneAvatarCfg', title: '选择头像' });
    return `<div class="dt${F.ro ? ' ro' : ''}" data-key="card"><div class="dt-h"><button type="button" class="dt-pic" data-do="pick" data-at="${at}" data-hot="${at}" data-tip="${F.ro ? '' : '更换头像'}" aria-label="更换头像" ${dis}>${D.pic(P.s, 'KZoneAvatarCfg', r.icon)}</button><div>${F.text('name', '', { ph: '输入姓名', cls: 'dt-n' })}<div class="dt-l">${F.num('age', '', { min: 18, max: 60, unit: '岁' })}${F.seg('gender', '', [[2, '女'], [1, '男']])}</div></div></div>
<dl><dt>职业</dt><dd>${F.text('job', '', { max: 8, ph: '输入职业' })}</dd><dt>条件</dt><dd>${F.drop('personal', '', ['有车有房', '有车无房', '无车有房', '无车无房'].map(v => [v, v]))}</dd><dt>宣言</dt><dd>${F.text('motto', '', { max: 20, ph: '输入爱心宣言' })}</dd></dl>
${want ? `<div class="dt-r" data-key="want">要求${F.drop('attrs.0.0', '', WANT)}达到${F.num('attrs.0.1', '', { min: 0, max: 2500, step: 50 })}${F.ro ? '' : `<button type="button" class="icon-button bare" data-do="cut" data-at="${esc(F.at('attrs'))}" data-i="0" data-tip="移除要求" aria-label="移除要求">${ico('x')}</button>`}</div>` : F.ro ? '' : `<button type="button" class="dt-r" data-key="add" data-do="put" data-at="${esc(F.at('attrs'))}" data-v="[[2,1000]]">${ico('plus')}添加对主角的要求</button>`}</div>`;
  },
  sideName: '设置',
  side(P, r, F) { const pool = Object.values(P.s.all('EndingDatingCfg')).filter(x => num(x.gender) === num(r.gender)).length; return `<header class="b-hd"><h2>相亲设置</h2></header><div class="b-bd">${F.cond('cond', '出现条件', { empty: '始终参与抽取', quick: arr(r.cond).length || F.ro ? [] : [['已触发剧情', [3, 1, 0]], ['人生观', [6, 21, 1]]] })}${F.pick('jump', '成功后播放', PART, { filter: x => isHead(P.s, x), title: '选择故事', clear: false, tip: '相亲成功后播放的结局故事' }).replace(`>${esc(strip(r.name) || '未命名对象')}，相亲成功后（未编写）<`, '>成功后的故事（未编写）<')}${F.area('momTalk', '妈妈的评价', { rows: 2, max: 24, ph: '例如：看着挺老实', tip: '鼠标悬停在名片上时显示' })}<p class="fd-n solo dt-p">${num(r.gender) === 1 ? '男性' : '女性'}名单共 ${pool} 人，符合条件的人数超过 10 人时随机显示 10 人。</p></div>`; },
  bind(P) { P.root.addEventListener('keydown', e => { if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229 || !e.target.matches?.('.dt input')) return; const all = [...P.root.querySelectorAll('.dt input')], n = all[all.indexOf(e.target) + 1]; n?.focus(); n?.select(); }); },
});

/* ── 珍贵记忆 ── 一张照片、一句感想，获得时给对应人生观加 1 点 */
const MEM = [[1, '进步', '#76ff64'], [2, '陪伴', '#ff8fc9'], [3, '责任', '#72dcfe'], [4, '洒脱', '#be89ff']], memColor = v => MEM.find(([k]) => k === num(v))?.[2] || '#fff';
D.page('memories', {
  tables: ['RenshengguanMemoryCfg', 'RenshengguanTypeCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg', 'JobCfg'], about: '满足条件时获得记忆，并为对应的人生观增加 1 点。某一类达到 3 点后可选择该人生观。',
  tabs: [
    { id: 'memory', label: '记忆', table: 'RenshengguanMemoryCfg', nameKey: null, list: { unit: '记忆', add: '新建记忆', glyph: 'image', name: r => r.title, note: r => first(r.desc), group: r => MEM.find(([k]) => k === num(r.type))?.[1] || '其他', badge: r => `<i class="dot" style="background:${memColor(r.type)}"></i>`, make: () => ({ title: '新记忆', type: 1, cond: [], desc: '', url: [], npcId: [], sceneId: 0 }), added: P => caret(P, '.mem-t input') },
      /* 照片、标题与感想就在记忆卡上写，卡片不显示的放在右侧 */
      edit(P, r, F) { const n = strip(first(r.desc) || '').length; return `<div class="mem${F.ro ? ' ro' : ''}" style="--mem:${memColor(r.type)}" data-key="card"><div class="mem-p">${F.image('url.0', '', { w: 356, h: 222, prefix: 'cg/', shape: 'wide-pic', small: false, empty: '选择照片' })}</div>${F.text('title', '', { ph: '照片标题', cls: 'mem-t' })}${F.area('desc', '', { rows: 2, ph: '输入获得这段记忆时的感想', cls: 'mem-d' })}</div><p class="fd-n solo mem-c" data-key="count"><span class="${n > 47 ? 'bad' : ''}">${n} 字${n > 47 ? '，超过 47 字时总结卡可能显示不全' : ''}</span>${F.ro ? '' : '<span>照片建议比例 356 × 222</span>'}</p>`; },
      sideName: '设置',
      side(P, r, F) { const all = Object.values(P.s.all('RenshengguanMemoryCfg')), top = Math.max(...MEM.map(([k]) => all.filter(x => num(x.type) === k).length), 1); return `<header class="b-hd"><h2>记忆设置</h2></header><div class="b-bd">${F.seg('type', '人生观', MEM.map(([k, l]) => [k, l]), { tip: '获得记忆时，对应的人生观增加 1 点' })}${F.cond('cond', '获得条件', { empty: '不会自动获得', quick: arr(r.cond).length || F.ro ? [] : [['已到达对话', [3, 3, 0]], ['已触发剧情', [3, 1, 0]], ['恋人关系', [52, 2, 1, 101]]] })}${arr(r.cond).length || F.ro ? '' : F.note('也可在剧情效果中添加“获得人生回忆”。')}${arr(r.url)[0] ? F.image('url.1', '女主角照片', { w: 208, h: 130, prefix: 'cg/', shape: 'wide-pic', empty: '与男主角相同' }) : ''}<div class="sec">各类记忆数量</div>${MEM.map(([k, l, c]) => { const n = all.filter(x => num(x.type) === k).length; return `<div class="mem-n"><span>${l}</span><i style="width:${n / top * 100}%;background:${c}"></i><b class="num">${n}</b></div>`; }).join('')}</div>`; } },
    { id: 'type', label: '人生观', table: 'RenshengguanTypeCfg', fixed: true, nameKey: 'title', list: { unit: '人生观', name: r => r.title, note: r => first(r.desc) }, edit(P, r, F) { return sr.all(F.area('desc', '宣言', { rows: 1 }), F.effect('effect', '开启效果', { empty: '至少保留一项，否则无法开启' }), F.area('effectTxt', '效果说明', { rows: 2, tip: '选择界面显示的文字，不会随实际效果自动更新' }), sr('colour', '配色', [F.colour('colors.0', '主色'), F.colour('colors.1', '副色')])); } },
  ],
});
})();
