/* 剧情大纲：按先后排列的章节卡片，每张写明触发时机、剧情、选项走向和收获，点开就地修改，拖动调整顺序。
   末尾的输入框连着添加章节，粘贴整段文字时拆成多章。编写对话时，对应的一章显示在剧本上方（story-plot.js），这里显示各章写到哪里。
   助手在对话里提交的大纲用的也是这些卡片（D.outline.mount），两处是同一份内容。
   字段与 create_events 相同：人物、地点等可以是编号，也可以是名称；章与章之间用 key 相互引用 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, calendar: C, menu, toast, fail, api, strip } = D, L = D.logic, T = 'StoryOutlineCfg', AGREED = '已确认', DRAFT = '草稿';
const arr = v => Array.isArray(v) ? v : [], listed = v => v === undefined || v === null || v === '' ? [] : Array.isArray(v) ? v : [v], text = v => String(v ?? '').trim(), num = v => Number(v) || 0;

/* ── 触发时机 ── [分组, [名称, 需要写明的对象]] */
const WHEN = [
  ['回合流程', [['新回合开始时'], ['回合结束时'], ['可选事件按钮'], ['必选事件按钮'], ['低精力必选按钮'], ['节日回合']]],
  ['人物互动', [['社交时', 'who'], ['交谈时', 'who'], ['打招呼时', 'who'], ['赠送生日礼物时', 'who']]],
  ['恋爱', [['谈论话题时', 'who'], ['与恋人社交时', 'who'], ['表白时', 'who']]],
  ['行动与物品', [['执行指定行动时', 'action'], ['使用物品时', 'item'], ['持有指定状态时', 'state_id'], ['点击场景物件时', 'target'], ['社团活动时', 'target'], ['查询成绩时']]],
  ['地点', [['进入地点时', 'place'], ['离开地点时', 'place'], ['遇到路人', 'who'], ['随机遇到路人', 'who']]],
  ['电话', [['接听来电时', 'who'], ['拨打电话时', 'who']]],
  ['特殊场合', [['生日派对'], ['漫展'], ['世博会'], ['考试'], ['学习'], ['高考']]],
  ['衔接', [['由其他剧情引出']]],
];
const wants = when => WHEN.flatMap(g => g[1]).find(k => k[0] === when)?.[1] || '';
const THING = { who: ['PersonCfg', '人物'], place: ['MapCfg', '地点'], item: ['ItemCfg / BookCfg', '物品'], state_id: ['PersonStateCfg', '状态'], action: ['ActionCfg', '行动'] };

/* ── 名称与编号 ── */
const books = new WeakMap(), byName = rows => { let m = books.get(rows); if (!m) { m = new Map(); for (const [k, r] of Object.entries(rows)) { const n = strip(D.nameOf(r)); if (n) m.set(n, m.has(n) ? null : k); } books.set(rows, m); } return m; };
/* 内容里写的编号或名称指的是哪一条；没有找到时原样显示 */
function seek(S, spec, v) {
  if (v && typeof v === 'object') v = v.action ?? v.event ?? v.id; if (v === undefined || v === null || v === '') return null; const tables = spec.split(' / '), plain = /^\d+$/.test(String(v)); S.need(...tables);
  for (const t of tables) { const rows = S.refRows(t), id = plain ? v : byName(rows).get(text(v)); if (id && rows[id]) return { t, id: Number(id), name: strip(D.nameOf(rows[id])) || '编号 ' + id }; }
  return { t: tables[0], id: plain ? Number(v) : 0, name: plain ? (Number(v) === 0 && spec === 'PersonCfg' ? '主角' : '编号 ' + v) : text(v), lost: tables.every(t => t in S.refs || t in S.now) };
}
/* 存名称，读起来清楚；重名的存编号 */
const named = (S, spec, id) => { for (const t of spec.split(' / ')) { const rows = S.refRows(t), n = rows[id] && strip(D.nameOf(rows[id])); if (n) return byName(rows).get(n) === String(id) ? n : Number(id); } return Number(id); };

/* 事件里的编号换成名称；两种写法指的是不是同一个 */
const words = (S, s) => Object.fromEntries(Object.entries(s).map(([f, v]) => [f, f in THING && typeof v === 'number' ? named(S, THING[f][0], v) : f === 'action' && typeof v?.action === 'number' ? { ...v, action: named(S, THING.action[0], v.action) } : v]));
const equal = (S, f, a, b) => a !== undefined && (f in THING ? seek(S, THING[f][0], a)?.id === seek(S, THING[f][0], b)?.id : f === 'time' ? String(rounds(a)) === String(rounds(b)) : JSON.stringify(a) === JSON.stringify(b));

/* ── 时间 ── */
const gradeNo = v => typeof v === 'number' ? v : /^\d+$/.test(v) ? Number(v) : C.grades.indexOf(v), SEASONS = ['春', '夏', '秋', '冬', '寒假', '暑假'];
/* 只认写得对的时间；外部工具存进来的无效数值按未设置处理 */
function timeOf(t) {
  if (!t || typeof t !== 'object') return null; const out = {}, g = listed(t.grade).filter(v => gradeNo(v) >= 0 && gradeNo(v) <= 12), whole = (v, low, high) => /^\d+$/.test(String(v ?? '').trim()) && Number(v) >= low && Number(v) <= high;
  if (g.length) out.grade = g; for (const k of ['round', 'from', 'to']) if (whole(t[k], 1, 61)) out[k] = Number(t[k]); if (whole(t.year, 2001, 2013)) out.year = Number(t.year); if (SEASONS.includes(t.season)) out.season = t.season; return Object.keys(out).length ? out : null;
}
function rounds(t) {
  t = timeOf(t); if (!t) return null; const out = [], g = listed(t.grade).map(gradeNo).sort((a, b) => a - b);
  for (let r = 1; r <= 61; r++) if ((!g.length || C.grade(r) >= g[0] && C.grade(r) <= g.at(-1)) && (t.round === undefined || r === Number(t.round)) && (t.from === undefined || r >= Number(t.from)) && (t.to === undefined || r <= Number(t.to)) && (t.year === undefined || C.at(r).year === Number(t.year)) && (!t.season || C.at(r).season === t.season)) out.push(r);
  return out;
}
function timeText(t) {
  t = timeOf(t); if (!t) return ''; const g = listed(t.grade).map(gradeNo).sort((a, b) => a - b), bits = [];
  if (g.length) bits.push(g[0] === g.at(-1) ? C.grades[g[0]] : `${C.grades[g[0]]} 到 ${C.grades[g.at(-1)]}`); if (t.round !== undefined) bits.push(C.text(Number(t.round)));
  if (t.from !== undefined || t.to !== undefined) bits.push(t.to === undefined ? C.text(Number(t.from)) + '起' : t.from === undefined ? '至 ' + C.text(Number(t.to)) : Number(t.from) === Number(t.to) ? C.text(Number(t.from)) : `${C.text(Number(t.from))} 到 ${C.text(Number(t.to))}`);
  if (t.year !== undefined) bits.push(t.year + '年' + (t.season || '')); else if (t.season) bits.push('每年' + t.season); return bits.join('，');
}
/* 拖出的一段：正好是整年级时按年级写 */
function spanOf(a, b) { if (a <= 1 && b >= 61) return undefined; const g = C.grade(a), h = C.grade(b); return a === C.ofGrade(g)[0] && b === Math.min(61, C.ofGrade(h)[1]) ? { grade: g === h ? C.grades[g] : [C.grades[g], C.grades[h]] } : a === b ? { round: a } : { from: a, to: b }; }
/* 这一章可能出现的回合：自己的时间，减去前置章最早发生之前的部分 */
const reached = new WeakMap();
function reach(row, e) {
  let all = reached.get(row); if (!all) reached.set(row, all = new Map()); if (all.has(e)) return all.get(e);
  const own = rounds(e.time), more = D.when(arr(e.condition)), set = (own || Array.from({ length: 61 }, (_, i) => i + 1)).filter(r => !more.timed || more.rounds.includes(r)), out = { set, timed: !!own || more.timed }; all.set(e, out);   // 先记下，前置首尾相接时不会一直找下去
  const early = Math.max(0, ...before(row, e).map(x => reach(row, x).set[0] || 0)); out.set = set.filter(r => r >= early); out.timed ||= early > 1; return out;
}

/* ── 章与章 ── */
const chapter = (row, v) => arr(row.events).find(e => e.key === String(v)) || arr(row.events).find(e => e.title && e.title === text(v));
const optionOf = (row, v) => { const [key, ...rest] = String(v && typeof v === 'object' ? '' : v).split('.'), e = rest.length ? arr(row.events).find(x => x.key === key) : null; return e ? { e, c: arr(e.choices).find((c, i) => (c.key || String(i + 1)) === rest.join('.')) } : null; };
/* 助手可以用章名和选项文字指向别的章。改动之前先换成代号，改名或删除以后才接得上（studio_outline.py 的 keyed） */
function keyed(list) {
  const by = new Map(), back = [...arr(list)].reverse(), heads = e => [e.title, e.key].filter(Boolean);
  for (const e of back) for (const h of heads(e)) arr(e.choices).forEach((c, i) => { if (c.text) by.set(`${h}.${c.text}`, `${e.key}.${c.key || i + 1}`); });
  for (const e of back) for (const h of heads(e)) { arr(e.choices).forEach((c, i) => by.set(`${h}.${c.key || i + 1}`, `${e.key}.${c.key || i + 1}`)); by.set(h, e.key); }
  const turn = v => Array.isArray(v) ? v.map(turn) : typeof v === 'string' ? by.get(v.trim()) ?? v : v;
  for (const e of arr(list)) { for (const k of ['after', 'after_option', 'not_after', 'then']) if (e[k] !== undefined) e[k] = turn(e[k]); for (const c of arr(e.choices)) if (c.to) c.to = turn(c.to); if (Array.isArray(e.condition)) e.condition = e.condition.map(c => Array.isArray(c) && c[0] === 3 ? [...c.slice(0, 2), ...c.slice(2).map(turn)] : c); }
}
/* 章名改了：按原来的章名指向它的各处，趁还认得出来换成代号，与改名算同一步 */
function retitled(P, r) {
  const was = P.titled, list = arr(r?.events); P.titled = { id: P.id, by: new Map(list.map(e => [e.key, e.title])) }; if (!r || was?.id !== P.id || P.readOnly || !P.s.mine(T, P.id)) return;
  if (!list.some(e => was.by.get(e.key) && was.by.get(e.key) !== e.title)) return; const next = structuredClone(list); for (const e of next) if (was.by.get(e.key)) e.title = was.by.get(e.key); keyed(next); next.forEach((e, i) => { if (list[i].title === undefined) delete e.title; else e.title = list[i].title; });
  if (JSON.stringify(next) !== JSON.stringify(list)) { const id = P.id; queueMicrotask(() => P.follow(T, id, { events: next })); }
}
/* 没有代号的选项按次序引用（c1.2）。删掉其中一个之前先补上代号，其他章里的引用一起换，否则会指到后一个选项上 */
function fixKeys(list, e) {
  const was = arr(e.choices).map((c, i) => c.key || String(i + 1)), taken = new Set(arr(e.choices).map(c => c.key).filter(Boolean)), to = new Map();
  arr(e.choices).forEach((c, i) => { if (c.key) return; let n = i + 1; while (taken.has('o' + n)) n++; c.key = 'o' + n; taken.add(c.key); to.set(`${e.key}.${was[i]}`, `${e.key}.${c.key}`); });
  const turn = v => Array.isArray(v) ? v.map(turn) : typeof v === 'string' && to.has(v) ? to.get(v) : v; for (const x of list) for (const k of ['after_option', 'condition']) if (x[k] !== undefined) x[k] = turn(x[k]);
}
const before = (row, e) => [...listed(e.after).map(v => chapter(row, v)), ...listed(e.after_option).map(v => optionOf(row, v)?.e), ...arr(row.events).filter(x => listed(x.then).some(v => chapter(row, v) === e))].filter(x => x && x !== e);
/* 已经写成的事件；改动原版的章以原版编号为准 */
/* 事件只是新建好，还没有一句话 */
const blank = (P, e) => !eventOf(P.s, e) || !e.original && D.plot.count(eventOf(P.s, e)) === 0;
const eventOf = (S, e) => { const id = e.original ? seek(S, 'EvtCfg', e.original)?.id : num(e.link), doc = window.STUDIO_STORY?.window?.() && window.STUDIO_DOC?.S?.doc; return id && (doc ? doc.events?.[id] : S.own.EvtCfg?.has(String(id))) ? id : 0; };
const freshKey = (row, base = 'c') => { let n = arr(row.events).length + 1; const taken = new Set(arr(row.events).map(e => e.key)); while (taken.has(base + n)) n++; return base + n; };
/* 与 studio_outline.changes 相同：两份大纲相差哪些章、哪些项。对应哪个事件、写到哪里不算内容 */
const OWN = new Set(['link', 'marks']);
const WORD = { title: '名称', when: '触发时机', who: '人物', place: '地点', time: '时间', after: '前置', after_option: '前置选项', not_after: '互斥', then: '接续', condition: '条件', chance: '概率', times: '次数', action: '行动', item: '物品', state_id: '状态', target: '对象', plot: '剧情', choices: '选项', gains: '收获', staging: '演出', original: '原版事件', change: '改动', note: '备注', premise: '故事核心', tone: '基调', people: '人物', rules: '设定' };
function changes(a, b) {
  const old = new Map(arr(a.events).map(e => [e.key, e])), now = new Map(arr(b.events).map(e => [e.key, e])), same = (x, y) => JSON.stringify(x) === JSON.stringify(y), out = [];
  for (const [k, e] of now) if (!old.has(k)) out.push({ key: k, what: '新增', title: e.title }); else { const f = [...new Set([...Object.keys(old.get(k)), ...Object.keys(e)])].filter(x => !OWN.has(x) && !same(old.get(k)[x], e[x])); if (f.length) out.push({ key: k, what: '修改', title: e.title, fields: f }); }
  for (const [k, e] of old) if (!now.has(k)) out.push({ key: k, what: '移除', title: e.title }); if (!same([...old.keys()].filter(k => now.has(k)), [...now.keys()].filter(k => old.has(k)))) out.push({ what: '调整顺序' });
  const f = ['title', 'premise', 'tone', 'people', 'rules'].filter(x => !same(a[x] || '', b[x] || '')); if (f.length) out.push({ what: '修改', fields: f }); return out;
}
const changeText = c => c.key ? `${c.what}“${c.title || '未命名'}”${c.fields ? '：' + c.fields.map(f => WORD[f] || '其他内容').join('、') : ''}` : c.fields ? '修改' + c.fields.map(f => WORD[f] || '其他内容').join('、') : c.what;

/* 核对结果同时供助手阅读，带有字段与工具名称。显示给作者时换成界面上的说法，只对助手有用的句子略去 */
const plainly = t => { const out = text(t).replace('没有事件名称。', '尚未填写章节名称。').replace(/没有写明这一章发生什么（plot）。/, '尚未填写剧情。').replace(/自建人物可先用 save_person 设为可社交/, '自建人物可在人物页设为可社交').replace(/请至少写 time，例如 \{[^}]*\}/, '请填写时间').replace(/，?去掉 after，改写条件.*$/, '，可改用“其他条件”。').replace(/\b(?:original|after|after_option|then|who|place) 指向的/g, '').replace(/（[a-z_]+）/g, '').replace(/\s*[a-z_]+（([^）]+)）/g, '$1'); const kept = out.match(/[^。]+。?/g)?.filter(x => !/[a-z]{2,}|\[\d/.test(x.replace(/“[^”]*”/g, ''))).join('') || ''; return kept.trim() || '触发设置有误，请检查触发时机、对象与前后关系。'; };

/* ── 能否触发 ── 交给写入事件时的同一套规则核对，只在触发相关的内容变了以后再查 */
const checked = new Map(), events_ = () => window.STUDIO_STORY?.window?.() && window.STUDIO_DOC?.S?.doc?.events, bound = id => { const e = num(id) && events_()?.[id]; return e ? [e.type, e.npc, e.mapId, e.condition, e.maxcount] : 0; };
function trouble(P, row) {
  const key = P.s.project.id + '|' + row.id, json = JSON.stringify(arr(row.events).map(({ plot, gains, staging, note, change, choices, marks, ...e }) => [e, bound(e.link), !!text(plot) || !!text(change), arr(choices).map(c => [c.key, c.to, !!c.text])])), hit = checked.get(key); if (P.readOnly || hit?.json === json) return hit?.list || [];
  const job = { json, list: hit?.list || [], apart: hit?.apart || {}, ears: hit?.ears || new Set() }; clearTimeout(hit?.timer); job.ears.add(P); checked.set(key, job);
  job.timer = setTimeout(async () => { try { if (D.save.dirty()) await D.save.flush().catch(() => {}); const r = await api('outline-check', { projectId: P.s.project.id, outline: row }); if (checked.get(key) === job) { job.apart = r.apart || {}; job.list = r.problems.filter(x => !/^(尚未填写剧情|没有事件名称)。$/.test(x.problem)); for (const x of job.ears) x.dead || x.root?.isConnected === false ? job.ears.delete(x) : x.paint(); } } catch { if (checked.get(key) === job) checked.delete(key); } }, hit ? 700 : 80); return job.list;
}

/* ── 收起的卡片 ── */
const chip = (html, attr = '', cls = '') => attr ? `<button type="button" class="chip ol-k ${cls}" ${attr}>${html}</button>` : `<span class="chip ol-k ${cls}">${html}</span>`;
function link(P, row, v, say) {
  const c = chapter(row, v); if (c) return chip(`${ico('link')}${esc(say(c.title || '未命名'))}`, `data-do="ol-goto" data-k="${esc(c.key)}"`); const e = seek(P.s, 'EvtCfg', v);
  return e?.lost ? chip(`${ico('warn')}${esc(say(e.name))}`, '', 'bad') : chip(`${ico('link')}${esc(say(e.name))}`, e.id ? `data-do="ol-event" data-id="${e.id}"` : '');
}
function relations(P, row, e) {
  const out = listed(e.after).map(v => link(P, row, v, n => `“${n}”之后`));
  for (const v of listed(e.after_option)) { const o = optionOf(row, v); out.push(o ? chip(`${ico('branch')}${esc(`选择“${o.c?.text || '未命名选项'}”之后`)}`, `data-do="ol-goto" data-k="${esc(o.e.key)}"`, o.c ? '' : 'bad') : chip(`${ico('branch')}${esc(v && typeof v === 'object' ? `选择“${v.text || ''}”之后` : `选择过选项 ${v}`)}`)); }
  return [...out, ...listed(e.then).map(v => link(P, row, v, n => `结束后播放“${n}”`)), ...listed(e.not_after).map(v => link(P, row, v, n => `触发过“${n}”后不再出现`))];
}
/* 条件里的章与选项可以写大纲中的代号，尚未写成事件时按名称显示 */
const inPlan = (row, v) => { if (typeof v !== 'string' || /^-?\d+$/.test(v.trim())) return ''; const o = v.includes('.') ? optionOf(row, v) : null, c = o ? null : chapter(row, v); return o ? `选择“${o.c?.text || '未命名选项'}”` : c ? `“${c.title || '未命名'}”` : ''; };
function facts(P, e, row) {
  const S = P.s, rows = arr(e.condition).filter(Array.isArray), miss = L.tables('cond', rows).filter(t => !['TalkCfg', 'OptionCfg'].includes(t)); if (miss.length) S.need(...miss);
  return [...rows.map(r => { const near = Number(r[0]) === 3 ? r.slice(2, 4).map(v => inPlan(row, v)).filter(Boolean) : []; return chip(esc(near.length ? near.join(Number(r[1]) < 0 ? '与' : '或') + (Number(r[1]) < 0 ? (near.length > 1 ? '未全部发生' : '未发生') : '之后') : L.sentence('cond', r, S, { plain: true }))); }), ...(e.chance !== undefined && Number(e.chance) !== 1 ? [chip(`概率 ${Math.round(Number(e.chance) * 100)}%`)] : []), ...(Number(e.times) > 1 ? [chip(Number(e.times) >= 9999 ? '次数不限' : `最多 ${num(e.times)} 次`)] : [])];
}
function face(P, e) { const who = seek(P.s, 'PersonCfg', e.who); return who?.id ? D.pic(P.s, 'PersonCfg', who.id, 'ol-face') : ''; }
const things = (P, e) => ['who', 'place', 'item', 'state_id', 'action'].map(k => seek(P.s, THING[k][0], e[k])?.name).filter(Boolean);
/* 已写成事件的章，写完的段落前有对勾 */
function plot(e, id) { if (!id || !e.marks?.length) return `<p class="ol-p" data-f="plot">${esc(e.plot)}</p>`; const lines = D.plot.split(e.plot), { seats } = D.plot.seat(lines, e.marks); return `<div class="ol-p ol-ps" data-f="plot">${lines.map((t, i) => text(t) ? `<p${seats[i] ? ' class="done"' : ''}>${seats[i] ? ico('check') : ''}${esc(t)}</p>` : '').join('')}</div>`; }
function closed(P, row, e, o) {
  const S = P.s, org = e.original ? seek(S, 'EvtCfg', e.original) : null, t = timeText(e.time), rel = [...relations(P, row, e), ...facts(P, e, row)];
  return `${org ? `<p class="ol-w"><em>修改原版事件</em><b>${esc(org.name)}</b></p>` : `<p class="ol-w">${face(P, e)}${e.when ? `<b>${esc(e.when)}</b>` : '<b class="none">未设置触发时机</b>'}${things(P, e).map(n => `<span>${esc(n)}</span>`).join('')}${t ? `<time>${esc(t)}</time>` : ''}</p>`}${rel.length ? `<div class="chips ol-r">${rel.join('')}</div>` : ''}`
    + (text(e.change) ? `<p class="ol-p ol-chg" data-f="change">${esc(e.change)}</p>` : '') + (text(e.plot) ? plot(e, eventOf(S, e)) : org || o.ro ? '' : '<p class="ol-p none" data-f="plot">尚未填写剧情</p>')
    + (arr(e.choices).length ? `<ul class="ol-o">${e.choices.map(c => { const to = c.to ? chapter(row, c.to) : null; return `<li><b>${esc(c.text || '未命名选项')}</b>${c.leads ? `<span>${esc(c.leads)}</span>` : ''}${to ? `<button type="button" data-do="ol-goto" data-k="${esc(to.key)}">${ico('next')}${esc(to.title || '未命名')}</button>` : ''}</li>`; }).join('')}</ul>` : '')
    + (text(e.gains) || text(e.staging) || text(e.note) ? `<dl class="ol-x">${[['gains', '收获'], ['staging', '演出'], ['note', '备注']].map(([k, l]) => text(e[k]) ? `<dt>${l}</dt><dd>${esc(e[k])}</dd>` : '').join('')}</dl>` : '');
}

/* ── 展开的卡片 ── */
function thing(P, F, i, e, k, o = {}) {
  const [spec, label] = THING[k], v = seek(P.s, spec, e[k]); return F.wrap(o.label || label, `<span class="pk"><button type="button" class="pk-b" data-do="ol-pick" data-i="${i}" data-k="${k}">${v?.id ? D.pic(P.s, v.t, v.id, 'pk-pic') : ''}<span>${esc(v ? v.name : o.empty || '点击选择')}</span></button>${v && !o.must ? `<button type="button" class="icon-button bare" data-do="ol-clear" data-i="${i}" data-k="${k}" aria-label="清除">${ico('x')}</button>` : ''}</span>`, { note: v?.lost ? '未找到同名内容，请重新选择' : '' });
}
function opened(P, row, e, i, F) {
  const p = k => `events.${i}.${k}`, S = P.s, org = 'original' in e, need = wants(e.when), t = rounds(e.time), drop = (label, v, does) => F.wrap(label, `<button type="button" class="dp" data-do="${does}" data-i="${i}"><span>${esc(v)}</span>${ico('down')}</button>`), cut = (k, n) => `<button type="button" data-do="ol-cut" data-i="${i}" data-k="${k}" data-n="${n}" aria-label="移除">${ico('x')}</button>`;
  const name = v => { const c = chapter(row, v); return c ? c.title || '未命名' : seek(S, 'EvtCfg', v)?.name || ''; }, tie = (k, say) => listed(e[k]).map((v, n) => `<span class="chip ol-k">${esc(say(v))}${cut(k, n)}</span>`).join(''), opt = v => { const o = optionOf(row, v); return o ? `选择“${o.c?.text || '未命名选项'}”之后` : `选择过选项 ${typeof v === 'object' ? v.text : v}`; };
  const kind = F.wrap('', `<span class="seg">${[[false, '新事件'], [true, '修改原版事件']].map(([v, l]) => `<button type="button" data-do="ol-kind" data-i="${i}" data-v="${v ? 1 : ''}" aria-pressed="${v === org}">${l}</button>`).join('')}</span>`);
  const sr = D.sr, tail = [sr('gains', '收获', F.area(p('gains'), '', { rows: 1, ph: '例如：信任 +1 份' })), sr('staging', '演出要求', F.area(p('staging'), '', { rows: 1, ph: '例如：晚霞背景，结尾停两秒' })), sr('note', '备注', F.area(p('note'), '', { rows: 1, ph: '例如：遥控器在第三章还会用到' }))];
  if (org) return `<div class="ol-f">${sr.all(sr('kind', '类型', sr.in(kind, F.wrap('原版事件', `<span class="pk"><button type="button" class="pk-b" data-do="ol-pick" data-i="${i}" data-k="original"><span>${esc(e.original ? seek(S, 'EvtCfg', e.original).name : '点击选择')}</span></button></span>`))), sr('change', '改动内容', F.area(p('change'), '', { rows: 3, ph: '修改的句子、添加的内容、保留的部分与接回的位置' })), sr('plot', '剧情', F.area(p('plot'), '', { rows: 2, ph: '改动后的剧情' })), tail)}</div>`;
  const more = P.ui.more === spot(P, e.key) || e.chance !== undefined || e.times !== undefined;
  /* 与收起的卡片同一次序：何时与谁、什么时间、接在哪一章之后，再写剧情、选项与收获 */
  return `<div class="ol-f">${sr.all(sr('kind', '类型', sr.in(kind)), sr('when', '触发时机', sr.in(drop('', e.when || '点击选择', 'ol-when'), need && need !== 'target' && need !== 'who' && need !== 'place' ? thing(P, F, i, e, need, { must: true }) : '', need === 'target' ? F.num(p('target'), '对象编号', { min: 0 }) : '', thing(P, F, i, e, 'who', { empty: need === 'who' ? '点击选择' : '不指定' }), thing(P, F, i, e, 'place', { empty: need === 'place' ? '点击选择' : '不限地点' }))),
    sr('time', '触发时间', P.strip({ at: i + '|time', from: t?.[0] || 0, to: t?.at(-1) || 0 }) + `<p class="ol-t">${t ? `${esc(timeText(e.time))}<button type="button" class="text-button" data-do="ol-clear" data-i="${i}" data-k="time">不限时间</button>` : '拖动选择时间段，单击选择一个回合'}</p>`),
    sr('tie', '前后关系', `<span class="chips">${tie('after', v => `“${name(v)}”之后`)}${tie('after_option', opt)}${tie('then', v => `结束后播放“${name(v)}”`)}${tie('not_after', v => `触发过“${name(v)}”后不再出现`)}<button type="button" class="chip add" data-do="ol-tie" data-i="${i}">${ico('plus')}添加关系</button></span>`), sr('cond', '其他条件', F.cond(p('condition'), '', { empty: '无其他条件' })),
    sr('plot', '剧情', F.area(p('plot'), '', { rows: 3, ph: '每行一段：起因、场面、转折与结尾' })), sr('choices', '选项', `<div class="tb ol-ch">${arr(e.choices).length ? '<div class="tb-h"><span style="flex:1.4">选项文字</span><span style="flex:1.6">走向与结果</span><span style="flex:1">仅由此引出的章</span><span class="tb-x"></span></div>' : ''}${arr(e.choices).map((c, n) => { const to = c.to ? chapter(row, c.to) : null, at = k => esc(F.at(`events.${i}.choices.${n}.${k}`)); return `<div class="tb-r" data-key="${esc(c.key || 'o' + n)}"><span style="flex:1.4"><textarea class="ol-g" rows="1" data-set="${at('text')}" data-kind="text" placeholder="选项文字" aria-label="选项文字">${esc(c.text)}</textarea></span><span style="flex:1.6"><textarea class="ol-g" rows="1" data-set="${at('leads')}" data-kind="text" placeholder="走向与结果" aria-label="走向与结果">${esc(c.leads)}</textarea></span><span style="flex:1"><button type="button" class="dp" data-do="ol-to" data-i="${i}" data-n="${n}"><span>${esc(to ? to.title || '未命名' : '无')}</span>${ico('down')}</button></span><span class="tb-x">${cut('choices', n)}</span></div>`; }).join('')}<button type="button" class="tb-add quiet" data-do="ol-choice" data-i="${i}">${ico('plus')}添加选项</button></div>`, { cls: 'full' }), tail,
    more ? sr('more', '触发概率', sr.in(F.num(p('chance'), '', { pct: true, min: 0, max: 100, step: 10, unit: '%', zero: 1 }), F.num(p('times'), '每局触发次数', { min: 1, unit: '次', zero: 1 }))) : '')}${more ? '' : `<button type="button" class="quiet ol-more" data-do="ol-more" data-k="${esc(e.key)}">更多设置</button>`}</div>`;
}

/* ── 一张卡片 ── */
/* 展开的是哪一份大纲的哪一章：各份大纲里的代号都从 c1 数起 */
const spot = (P, k) => k ? P.id + '/' + k : '', shownKey = P => { const [id, ...k] = String(P.ui.open || '').split('/'); return id === String(P.id) ? k.join('/') : ''; };
const titleOf = (S, id) => { const e = events_()?.[id]; return text(e ? strip(e.title) : seek(S, 'EvtCfg', id)?.name); };
/* 时间按年级说得更短 */
const differs = (e, x) => x.span ? `触发时间：大纲为${timeText(e.time) || '不限'}，事件为${timeText(spanOf(...x.span)) || '不限'}` : x.text;
/* 已写成的章与它的事件：名称不同时写明是哪个事件，触发设置不同时选择以哪一边为准 */
function drift(P, row, e, id, o) {
  if (!id || e.original) return ''; const name = titleOf(P.s, id), list = o.apart?.[e.key] || [], other = name && name !== text(e.title);
  return (other ? `<p class="ol-ev" data-key="event">${ico('story')}<span>对应事件“${esc(name)}”</span></p>` : '') + (list.length ? `<div class="ol-dr" data-key="apart"><span>${esc(list.map(x => differs(e, x)).join('；'))}</span>${o.ro || o.small ? '' : `<span><button type="button" class="quiet" data-do="ol-push" data-k="${esc(e.key)}" data-tip="事件改为大纲中的设置">更新事件设置</button><button type="button" class="quiet" data-do="ol-pull" data-k="${esc(e.key)}" data-tip="大纲改为事件现在的设置">更新大纲</button></span>`}</div>` : '');
}
/* 写到哪里：标记过的段落与对话的句数 */
function written(e, id) { const { all, done } = D.plot.progress(e), n = D.plot.count(id), bits = [all ? `<b class="num">${done}/${all}</b> 段` : '', n === null ? '' : `<b class="num">${n}</b> 句`].filter(Boolean); return bits.length ? `<span class="ol-far${all && done === all ? ' all' : ''}">${bits.join('<i></i>')}</span>` : ''; }
function card(P, row, e, i, o) {
  const open = !o.ro && shownKey(P) === e.key, id = eventOf(P.s, e), bad = o.bad.filter(x => x.key === e.key), mark = o.marks?.get(e.key), F = open ? P.form(T, row.id, false) : null;
  const right = (id ? `${written(e, id)}<button type="button" class="ol-go" data-do="ol-event" data-id="${id}" data-tip="打开剧本，细纲显示在对话上方">编写对话${ico('jump')}</button>` : o.ro || o.small ? '' : `<button type="button" class="quiet ol-do" data-do="ol-do" data-k="${esc(e.key)}">编写${ico('down')}</button>`) + (open ? `<button type="button" class="quiet" data-do="ol-open" data-k="">${ico('up')}收起</button>` : '');
  const notes = bad.map((x, n) => `<p class="ol-bad" data-key="bad${n}">${ico('warn')}<span>${esc(plainly(x.problem))}</span></p>`).join('') + drift(P, row, e, id, o);   // 展开时写在下方，正在填写的框不会移动
  return `<article class="ol-c${open ? ' open' : ''}${id ? ' made' : ''}${e.original ? ' org' : ''}${bad.length ? ' bad' : ''}${mark ? ' mk-' + ({ 新增: 'new', 修改: 'edit', 移除: 'cut' })[mark] : ''}" data-key="ch-${esc(e.key)}" data-ch="${esc(e.key)}" ${open || o.ro ? '' : `tabindex="0" data-do="ol-open" data-k="${esc(e.key)}"`}><header class="ol-h"><span class="ol-n num" ${o.ro ? '' : 'data-grip data-tip="拖动调整顺序"'}>${i + 1}</span>${open ? `<input class="b-name" data-set="${esc(F.at(`events.${i}.title`))}" data-kind="text" value="${esc(e.title)}" placeholder="输入章节名称" aria-label="章节名称">` : `<h3>${esc(e.title || '未命名')}</h3>`}${mark ? `<em class="tag hot">${mark}</em>` : ''}<span class="sp"></span>${right}${o.ro ? '' : `<button type="button" class="icon-button bare" data-do="ol-menu" data-k="${esc(e.key)}" aria-label="更多操作">${ico('more')}</button>`}</header>${open ? opened(P, row, e, i, F) + notes : notes + closed(P, row, e, o)}</article>`;
}
function cards(P, row, o = {}) {
  o = { ro: P.readOnly, bad: o.ro ? [] : trouble(P, row), ...o }; o.apart = o.ro ? {} : checked.get(P.s.project.id + '|' + row.id)?.apart || {}; const list = arr(row.events); P.s.alias = { EvtCfg: Object.fromEntries(list.map(e => [e.key, { title: e.title || '未命名' }])) };   // 条件里可以写章的代号
  return `<div class="ol${o.small ? ' small' : ''}" data-ol="${esc(row.id)}">${list.map((e, i) => card(P, row, e, i, o)).join('')}${list.length || o.ro ? '' : `<p class="ol-none" data-key="none">输入第一章的名称后按回车，继续输入下一章。粘贴多行文本时，每行或每个带编号的标题成为一章。</p>`}${o.gone?.length ? `<p class="ol-gone">移除的章：${o.gone.map(e => esc(e.title || '未命名')).join('、')}</p>` : ''}${o.ro ? '' : `<label class="ol-add" data-key="add"><span class="ol-n num">${list.length + 1}</span><input data-newch placeholder="输入章节名称，按回车添加" aria-label="新章节"></label>`}</div>`;
}
/* 已确认的大纲收到修改：先看改了什么，再决定采用 */
const merged = row => { const now = new Map(arr(row.events).map(c => [c.key, c])), events = arr(row.next?.events || row.events).map(c => { const was = now.get(c.key); if (!was) return c; const { link, marks, ...rest } = c; return { ...rest, ...(was.link ? { link: was.link } : {}), ...(was.marks ? { marks: was.marks } : {}) }; }); return { ...row, ...row.next, events, id: row.id, state: row.state, next: undefined }; };
function waiting(P, row) {
  const list = changes(row, merged(row)); return `<section class="ol-next" data-key="next"><header>${ico('spark')}<strong>收到对大纲的修改</strong><span class="sp"></span><span class="seg">${[[0, '当前版本'], [1, '修改后']].map(([v, l]) => `<button type="button" data-do="ui" data-k="next" data-v="${v}" aria-pressed="${num(P.ui.next) === v}">${l}</button>`).join('')}</span></header><ul>${list.slice(0, 12).map(c => `<li>${esc(changeText(c))}</li>`).join('')}${list.length > 12 ? `<li>另有 ${list.length - 12} 处</li>` : ''}</ul><footer><button type="button" class="primary" data-do="ol-take">采用修改</button><button type="button" data-do="ol-refuse">不采用</button></footer></section>`;
}
function shown(P, row, o = {}) {
  if (!row.next || !num(P.ui.next)) return cards(P, row, o); const to = merged(row), list = changes(row, to), marks = new Map(list.filter(c => c.key).map(c => [c.key, c.what]));
  return cards(P, to, { ...o, ro: true, marks, gone: arr(row.events).filter(e => marks.get(e.key) === '移除') });
}

/* ── 右侧：整条线在游戏里的时间，以及整体设定 ── */
function chart(P, row) {
  const pct = r => (r - 1) / 61 * 100, list = arr(row.events).filter(e => !e.original); if (!list.length) return '';
  return `<div class="ol-cal"><div class="ol-cal-h">${[[1, 27, '小学'], [27, 45, '初中'], [45, 62, '高中']].map(([a, b, l]) => `<span style="left:${pct(a)}%;width:${pct(b) - pct(a)}%">${l}</span>`).join('')}</div>${list.map(e => { const { set, timed } = reach(row, e), n = arr(row.events).indexOf(e) + 1, runs = []; for (const r of set) { const last = runs.at(-1); if (last && last[1] === r - 1) last[1] = r; else runs.push([r, r]); } return `<button type="button" data-key="${esc(e.key)}" data-do="ol-goto" data-k="${esc(e.key)}" class="${timed ? '' : 'any'}" data-tip="${esc(`${e.title || '未命名'}：${!set.length ? '没有可触发的回合' : timed ? `${C.text(set[0])} 到 ${C.text(set.at(-1))}` : '不限时间'}`)}"><b class="num">${n}</b><i>${runs.map(([a, b]) => `<s style="left:${pct(a)}%;width:${(b - a + 1) / 61 * 100}%"></s>`).join('')}</i></button>`; }).join('')}</div>`;
}
function whole(P, row, F) {
  const ro = F.ro, off = ro ? 'disabled' : '', people = arr(row.people);
  return `${chart(P, row)}${F.area('premise', '故事核心', { rows: 3 })}${F.area('tone', '基调', { rows: 2 })}${F.wrap('人物', `<div class="tb">${people.map((x, i) => { const who = seek(P.s, 'PersonCfg', x.who); return `<div class="tb-r ol-who" data-key="p${i}"><span style="flex:none"><button type="button" class="pk-b" data-do="ol-who" data-n="${i}" ${off}>${who?.id ? D.pic(P.s, 'PersonCfg', who.id, 'pk-pic') : ''}<span>${esc(who?.name || '选择人物')}</span></button></span><span style="flex:1"><textarea class="ol-g" rows="1" data-set="${esc(F.at(`people.${i}.part`))}" data-kind="text" placeholder="作用与变化" aria-label="作用与变化" ${off}>${esc(x.part)}</textarea></span>${ro ? '' : `<span class="tb-x"><button type="button" class="icon-button bare" data-do="ol-person-cut" data-n="${i}" aria-label="移除">${ico('x')}</button></span>`}</div>`; }).join('')}${ro ? '' : `<button type="button" class="tb-add quiet" data-do="ol-who" data-n="${people.length}">${ico('plus')}添加人物</button>`}</div>`, { cls: 'wide' })}${F.lines('rules', '必须成立的设定', { ph: '例如：只预设认识罗晓纯', add: '添加设定' })}`;
}

/* ── 位置变化 ── 卡片展开、收起、增减、换位时，其余卡片从原处滑到新位置，正在看的那张留在原地 */
const boxOf = P => P.root.closest('.ai-list') || P.root.querySelector('.b-bd:has(.ol)') || P.root.querySelector('.b-bd') || P.root;
function glide(P, change, { hold = '', from = null } = {}) {
  const was = from || new Map([...P.root.querySelectorAll('.ol>[data-key]')].map(n => [n.dataset.key, n.getBoundingClientRect()])), box = boxOf(P), out = change(); P.queued = false; P.draw();
  const key = hold, old = key && was.get(key), node = key && P.root.querySelector(`.ol>[data-key="${CSS.escape(key)}"]`); if (old && node) { box.scrollTop += node.getBoundingClientRect().top - old.top; if (key === 'add') box.scrollTop += Math.max(0, node.getBoundingClientRect().bottom - box.getBoundingClientRect().bottom + 16); } if (D.calm()) return out;
  for (const n of P.root.querySelectorAll('.ol>[data-key]')) { const a = was.get(n.dataset.key), b = n.getBoundingClientRect(); if (!a) { n.animate([{ opacity: 0, transform: 'translateY(10px)' }, { opacity: 1, transform: 'none' }], { duration: 220, easing: 'cubic-bezier(.2,.7,.2,1)' }); continue; } const y = a.top - b.top; if (Math.abs(y) > .5 && Math.abs(y) < 4000) n.animate([{ transform: `translateY(${y}px)` }, { transform: 'none' }], { duration: 240, easing: 'cubic-bezier(.2,.7,.2,1)' }); if (n.dataset.key === key && b.height > a.height + 4) n.querySelector('.ol-f')?.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: 'ease-out' }); }
  return out;
}
const rowOf = P => P.s.get(T, P.id), put = (P, label, fn, opt) => glide(P, () => P.s.edit(label, () => { const row = structuredClone(rowOf(P)); keyed(row.events); const out = fn(row.events, row); P.s.set(T, P.id, 'events', row.events, { key: null }); return out; }), opt);
/* 把一章移到新的位置。原来与其他章首尾相接的，前置跟着改；互不相干的、由选项引出的、有多个前置的，只改排列 */
function moveTo(list, i, to) {
  const e = list[i], alone = x => !listed(x.after_option).length && listed(x.after).length < 2, prior = x => String(listed(x.after)[0] ?? ''), tie = (x, v) => { if (v === undefined || v === '') delete x.after; else x.after = v; }, within = v => list.some(x => x.key === String(v)), was = new Map(list.map(x => [x, JSON.stringify(x.after)]));
  const up = listed(e.after)[0], next = list.filter(x => x !== e && alone(x) && prior(x) === e.key), chained = alone(e) && (within(up) || next.length > 0); if (chained) for (const x of next) tie(x, up);
  list.splice(i, 1); list.splice(to, 0, e); if (!chained) return []; const a = list[to - 1], b = list[to + 1];
  if (b && alone(b) && (a ? prior(b) === a.key : !within(prior(b)))) { tie(e, listed(b.after)[0]); tie(b, e.key); } else if (a) tie(e, a.key); else if (within(up)) tie(e);
  return list.filter(x => JSON.stringify(x.after) !== was.get(x));
}
function reorder(P, i, to, from) {
  const notes = put(P, '调整章节顺序', list => moveTo(list, i, to).map(e => [e.title, chapter({ events: list }, listed(e.after)[0])?.title]), { from }); const said = notes.filter(n => n[1]).slice(0, 2).map(([a, b]) => `“${a}”改在“${b}”之后`); if (said.length) toast(`前置事件同步更新：${said.join('，')}${notes.length > 2 ? ' 等' : ''}。`);
}
/* 按住编号拖动：其余卡片让出位置，松开后落定 */
function drag(P, e, node) {
  const row = rowOf(P), list = [...node.parentElement.querySelectorAll(':scope>.ol-c')], i = list.indexOf(node), rect = list.map(n => n.getBoundingClientRect()), box = boxOf(P), y = e.clientY, s = box.scrollTop, step = rect[i].height + (list[1] ? rect[1].top - rect[0].bottom : 14), mid = rect.map(r => r.top + r.height / 2); let to = i, on = false, last = e, raf = 0;
  const lay = () => { raf = 0; const b = box.getBoundingClientRect(), dy = last.clientY - y + box.scrollTop - s; if (on) { const edge = last.clientY < b.top + 46 ? -1 : last.clientY > b.bottom - 46 ? 1 : 0; if (edge) { box.scrollTop += edge * 9; raf = requestAnimationFrame(lay); } } if (!on) { if (Math.abs(dy) < 5) return; on = true; node.classList.add('lift'); node.parentElement.classList.add('moving'); }
    const at = (dy > 0 ? rect[i].bottom : rect[i].top) + dy; to = list.filter((_, n) => n !== i && mid[n] < at).length; node.style.transform = `translateY(${dy}px)`; list.forEach((n, k) => { if (k !== i) n.style.transform = k > i && k <= to ? `translateY(${-step}px)` : k < i && k >= to ? `translateY(${step}px)` : ''; }); };
  const move = ev => { last = ev; if (!ev.buttons) return end(ev, true); if (!raf) raf = requestAnimationFrame(lay); }, key = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); end(ev, true); } };
  const end = (_, drop) => {
    removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', stop); removeEventListener('blur', stop); removeEventListener('keydown', key, true); cancelAnimationFrame(raf); if (!on) return;
    const from = new Map([...node.parentElement.querySelectorAll(':scope>[data-key]')].map(n => [n.dataset.key, n.getBoundingClientRect()])); node.classList.remove('lift'); node.parentElement.classList.remove('moving'); for (const n of list) n.style.transform = '';
    if (drop || to === i || rowOf(P) !== row) return glide(P, () => {}, { from }); reorder(P, i, to, from);
  }, up = ev => end(ev, false), stop = ev => end(ev, true);
  addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', stop); addEventListener('blur', stop); addEventListener('keydown', key, true);
}
function goto(P, key) { const n = P.root.querySelector(`[data-ch="${CSS.escape(key)}"]`); if (!n) return; n.scrollIntoView({ block: 'center', behavior: D.calm() ? 'auto' : 'smooth' }); n.classList.remove('flash'); void n.offsetWidth; n.classList.add('flash'); setTimeout(() => n.classList.remove('flash'), 1300); }
function open(P, key, field = '') {
  const old = shownKey(P); if (old === key) return; D.commit(); glide(P, () => { P.ui.open = spot(P, key); }, { hold: 'ch-' + (key || old) }); if (!key) { P.root.querySelector(`[data-ch="${CSS.escape(old)}"]`)?.focus({ preventScroll: true }); return; }
  const at = arr(rowOf(P).events).findIndex(e => e.key === key), n = P.root.querySelector(`[data-ch="${CSS.escape(key)}"]`), f = n?.querySelector(`[data-set$="|events.${at}.${field || 'title'}"]`); if (f && (field || !text(rowOf(P).events[at]?.title))) f.focus({ preventScroll: true });
}

/* ── 连着添加章节 ── 粘贴的文字先看有没有带编号的标题：标题之间的文字是这一章的剧情，最前面单独的一行是大纲的名称。
   没有标题时，空行分开、含有成句文字的每一块是一章，否则每行一章。一行里写着“名称：剧情”的拆成两处；写成句子的或过长的一行取第一小句作名称，原文留在剧情里 */
const CN = '[\\d零〇一二两三四五六七八九十百]+', HEADS = [`(?:#{1,6}\\s*)?第\\s*${CN}\\s*[章节回幕集话场]`, '#\\s', '##\\s', '#{3,6}\\s', '[一二三四五六七八九十]{1,3}\\s*[、.．]', '[\\d０-９]{1,3}\\s*[.．、)）:：](?![\\d０-９])', `[（(]\\s*${CN}\\s*[)）]`].map(r => RegExp('^\\s*' + r)), ANY = RegExp('^\\s*(?:' + [...HEADS.map(r => r.source.slice(4)), '[-*•·]\\s'].join('|') + ')');
const shed = t => { let out = text(t); for (let k = 0; k < 2; k++) out = text(out.replace(ANY, '').replace(/^[\s:：—\-·.．、]+/, '')); return out.replace(/^《(.*)》$/, '$1').replace(/^\*\*(.*)\*\*$/, '$1'); };
function oneLine(t) {
  const line = shed(t) || text(t), cut = /^([^:：]{1,24})(?:[:：](?!\d)|\s*——\s*|\t+)\s*(\S.*)$/s.exec(line); if (cut) return { title: text(cut[1]), plot: text(cut[2]) }; const parts = line.split(/[，。！？；,!?;…]+/).filter(text), said = /[。；;]$/.test(line) || parts.length > 1 && line.length > 14;   // “再见，夏天”仍是名称
  if (line.length <= 30 && !said) return { title: line, plot: '' }; const name = text((said ? parts : line.split(/[，。！？；：、,.!?;:…]/))[0]); return { title: name.slice(0, 24) || line.slice(0, 24), plot: line };
}
function parse(source) {
  let lines = String(source ?? '').replace(/\r\n?/g, '\n').split('\n'), full = lines.filter(text), name = ''; const kind = HEADS.find(r => full.filter(t => r.test(t)).length > 1), out = list => Object.assign(list, { name });
  if (kind && !kind.test(full[0]) && kind.test(full[1])) { name = shed(full[0]) || text(full[0]); lines = lines.slice(lines.indexOf(full[0]) + 1); full = full.slice(1); }
  const one = (head, body) => { const c = oneLine(head), at = body.findIndex(text); if (!shed(head) && at >= 0 && text(body[at]).length <= 30) { c.title = text(body[at]); body = body.slice(at + 1); } return { title: c.title, plot: [c.plot, body.join('\n').trim()].filter(Boolean).join('\n') }; };
  if (kind && !full.every(t => kind.test(t))) { const parts = []; for (const t of lines) if (kind.test(t) || !parts.length && text(t)) parts.push([t]); else parts.at(-1)?.push(t); return out(parts.map(([h, ...body]) => one(h, body))); }
  const blocks = lines.join('\n').split(/\n\s*\n/).map(b => b.split('\n').filter(text)).filter(b => b.length); if (!kind && blocks.length > 1 && blocks.some(b => b.slice(1).some(t => /[，。！？；,!?;]/.test(t) || t.length > 30))) return out(blocks.map(([h, ...body]) => one(h, body)));
  return out(full.map(oneLine));
}
/* 接在最后一章之后；触发时机、人物与时间先沿用上一章 */
function append(P, items) {
  if (!items.length) return; if (items.name && !/^(新大纲|未命名大纲)?$/.test(text(rowOf(P).title))) items = [{ title: items.name, plot: '' }, ...items]; const { name } = items;
  put(P, items.length > 1 ? `添加 ${items.length} 章` : '添加章节', (list, row) => { if (name) P.s.set(T, P.id, 'title', name, { key: null }); for (const x of items) { const last = list.at(-1), like = last && !last.original ? last : {}; list.push({ key: freshKey(row), title: x.title, ...(like.when ? { when: like.when } : {}), ...(like.who ? { who: like.who } : {}), ...(like.time ? { time: structuredClone(like.time) } : {}), ...(last ? { after: last.key } : {}), plot: x.plot }); } }, { hold: 'add' });
}
const taking = n => { const v = text(n.value); if (!v) return false; n.value = ''; return v; };

/* ── 与其他部分 ── */
const byAI = (row, e) => `按大纲《${row.title}》编写第 ${row.events.indexOf(e) + 1} 章“${e.title || '未命名'}”。`;
const helper = async words => { await D.need('ai'); return window.DeskAI.ask(words); };
/* 确认：以眼前这一版为准，写入磁盘后，正在对话中等待的助手随即继续 */
async function agree(store, id) {
  store = store.w ? store : new D.Store(store); if (!store.get(T, id)) await store.load([T]); const now = store.get(T, id); if (!now) return false; if (now.state !== AGREED || now.next) store.edit('确认大纲', () => { const { next, ...rest } = now.next ? merged(now) : now; store.now = { ...store.now, [T]: { ...store.now[T], [id]: { ...rest, id: Number(id), state: AGREED } } }; });
  await D.save.run({ quiet: true }); if (store.w.changes(T)) throw Error('大纲未能写入磁盘，请稍后再试。'); return true;
}
/* 手动编写：按大纲备好事件，直接打开剧本。前置章还没有事件时一并新建，触发条件才能指向它。后端只算出内容，由这里写入：
   事件、剧情线与对应关系是一步，撤销时一起退回，也不会顺带保存其他修改 */
const FD = 'EventFolderCfg', NT = 'EventNoteCfg', plan = async (P, more) => { D.commit(); await D.save.flush(); try { return await api('outline-events', { projectId: P.s.project.id, outline: P.id, ...more }); } catch (e) { throw Error(plainly(window.STUDIO_TELL(e))); } };
async function make(P, key = null) {
  const r = await plan(P, { keys: key && [key] }), w = P.s.w, made = r.events, ids = made.map(e => e.id), wait = [FD, NT].filter(t => !(t in w.now)); if (wait.length) await new D.Store(P.s.project).load(wait);
  for (const id of r.adopt) { if (!events_()) await window.STUDIO_REFRESH_CURRENT_PROJECT(true, true); if (await window.STUDIO_OVERRIDE_ORIGINAL_EVENT(id) === false) return; }
  if (ids.length) {
    const label = ids.length > 1 ? `新建 ${ids.length} 个事件` : '新建事件', join = await window.STUDIO_DOC.layWritten(label, r.story); if (!join) return;
    w.edit(() => {
      const row = w.now[T][P.id], next = { ...row, events: row.events.map(c => { const x = made.find(m => m.key === c.key); if (!x) return c; const { marks, ...rest } = c; return { ...rest, link: x.id }; }) }, shelf = { ...w.now[FD] }, first = arr(row.events).find(c => text(c.title)), title = text(row.title); D.plot.shelve(shelf, next, !title || title === '未分组' ? text(first?.title) || '新剧情线' : title, new Set(ids));
      w.now = { ...w.now, [T]: { ...w.now[T], [P.id]: next }, [FD]: shelf, [NT]: { ...w.now[NT], ...Object.fromEntries(ids.map(id => [id, { ...w.now[NT]?.[id], id, state: 'draft' }])) } };
    }, label, null, { page: 'outline', join });
  }
  await refresh(P.s).catch(() => {}); D.events.refresh(P, 60); const all = arr(rowOf(P).events), mine = made.map(m => all.find(c => c.key === m.key)).filter(Boolean), bare = mine.filter(c => !c.when).length, picks = mine.some(c => arr(c.choices).some(o => text(o.text))), filled = [bare < mine.length ? '触发设置' : '', picks ? '选项' : ''].filter(Boolean).join('与'), n = ids.length + r.adopt.length, id = key && (made.find(m => m.key === key)?.id || r.adopt.at(-1) || ids.at(-1));
  toast((key && n > 1 ? `已新建事件，前置的 ${n - 1} 章一并新建。` : key && !ids.length ? '已将原版事件加入模组。' : (n > 1 ? `已新建 ${n} 个事件` : '已新建事件') + (filled ? `，${filled}已按大纲填写。` : '。')) + (bare ? mine.length === 1 ? '尚未设置触发时机。' : bare === mine.length ? '均未设置触发时机。' : `其中 ${bare} 个尚未设置触发时机。` : '')); return id ? D.plot.stage(id) : P.paint();
}
/* 触发设置以哪一边为准 */
async function push(P, k) { const r = await plan(P, { adjust: k }); if (!r.story?.rows) return toast('事件设置与大纲一致。'); const join = await window.STUDIO_DOC.layWritten('更新事件设置', r.story); if (!join) return; P.s.w.tie('更新事件设置', { page: 'outline', join }); P.paint(); toast('已按大纲更新事件设置，可撤销。'); }
async function pull(P, k) { D.commit(); if (!events_()) await window.STUDIO_REFRESH_CURRENT_PROJECT(true, true); D.plot.adopt(P.id, k); P.paint(); }
/* 事件增减以后重新读一次名称，读到之前先用原来的 */
const refresh = async S => { const d = await api('bench?' + new URLSearchParams({ projectId: S.project.id, tables: '', refs: 'EvtCfg', known: '' })); S.takeRefs(d.refs); S.onChange(true); };

/* 已经写好的事件对应到这一章；已对应其他章的不列出 */
async function tieEvent(P, k) { const v = await D.pickRecord(P.s, 'EvtCfg', { title: '关联已有事件', filter: (_, id) => P.s.own.EvtCfg?.has(String(id)) && !D.plot.at(id).length }); if (v) await D.plot.link(Number(v), P.id, k); }

const acts = {
  'ol-open'(P, b, e) { const t = e?.target; if (b.matches('.ol-c') && (t.closest('[data-grip]') || String(getSelection()))) return; open(P, b.dataset.k, t?.closest?.('[data-f]')?.dataset.f || ''); },
  'ol-goto'(P, b) { goto(P, b.dataset.k); }, 'ol-event': (P, b) => D.plot.stage(b.dataset.id),
  'ol-more'(P, b) { P.ui.more = spot(P, b.dataset.k); P.draw(); }, 'ol-push': (P, b) => push(P, b.dataset.k), 'ol-pull': (P, b) => pull(P, b.dataset.k),
  async 'ol-menu'(P, b) {
    const k = b.dataset.k, row = rowOf(P), i = row.events.findIndex(e => e.key === k), e = row.events[i], id = eventOf(P.s, e); await menu(b, [...(id ? [{ label: '编写对话', icon: 'edit', run: () => D.plot.stage(id) }, { label: '事件设置', icon: 'gear', run: () => window.STUDIO_NAV.openPage('story', () => window.STUDIO_WORKSHOP_NAV.select?.('EvtCfg', String(id))) }, blank(P, e) ? { label: '由 AI 助手编写', icon: 'spark', run: () => helper(byAI(row, e)) } : null, e.original ? null : { label: '解除关联', icon: 'x', note: '事件与章节均保留', run: () => D.plot.unlink(P.id, k) }, '-'] : e.original ? [] : [{ label: '关联已有事件', icon: 'link', run: () => tieEvent(P, k) }, '-']),
      { label: '上移', icon: 'up', disabled: !i, run: () => reorder(P, i, i - 1) }, { label: '下移', icon: 'down', disabled: i === row.events.length - 1, run: () => reorder(P, i, i + 1) }, { label: '复制章节', icon: 'copy', run: () => { const key = put(P, '复制章节', (list, r) => { const { link, marks, ...copy } = structuredClone(e); copy.key = freshKey(r); copy.title = (e.title || '未命名') + '（副本）'; list.splice(i + 1, 0, copy); return copy.key; }); goto(P, key); } }, '-',
      { label: '删除章节', icon: 'trash', danger: true, run: () => { put(P, '删除章节', list => { list.splice(i, 1); for (const x of list) { if (listed(x.after).some(v => String(v) === k)) { const rest = [...listed(x.after).filter(v => String(v) !== k), ...listed(e.after)]; if (rest.length) x.after = rest.length === 1 ? rest[0] : [...new Set(rest)]; else delete x.after; } for (const f of ['after_option', 'then', 'not_after']) if (x[f] !== undefined) { const rest = listed(x[f]).filter(v => String(v) !== k && String(v).split('.')[0] !== k); if (rest.length) x[f] = rest.length === 1 ? rest[0] : rest; else delete x[f]; } for (const c of arr(x.choices)) if (c.to === k) delete c.to; } }); toast('已删除章节，可撤销。'); } }]);
  },
  async 'ol-do'(P, b) {
    const row = rowOf(P), e = row.events.find(x => x.key === b.dataset.k), rest = row.events.filter(x => !eventOf(P.s, x));
    await menu(b, [{ label: '手动编写', icon: 'edit', note: e.original ? '原版事件加入模组，打开剧本' : '新建事件，打开剧本', run: () => make(P, e.key) }, { label: '由 AI 助手编写', icon: 'spark', run: () => helper(byAI(row, e)) }, ...(rest.length > 1 ? ['-', { label: `为未编写的 ${rest.length} 章新建事件`, icon: 'steps', run: () => make(P) }] : [])]);
  },
  'ol-write': P => helper(`按大纲《${rowOf(P).title}》编写尚未写成的章节。`), 'ol-draft': () => helper('设计一条剧情线，先给出思路：'),
  async 'ol-agree'(P) { D.commit(); if (await agree(P.s, P.id)) { P.draw(); toast('大纲已确认，后续编写以此为准。'); await window.DeskAI?.agreed?.(P.id, 'only'); } },
  'ol-reopen'(P) { P.s.set(T, P.id, 'state', DRAFT, { key: null, label: '改回草稿' }); },
  async 'ol-state'(P, b) { await menu(b, [{ label: '改回草稿', icon: 'edit', note: '停止作为编写依据', run: () => acts['ol-reopen'](P) }]); },
  async 'ol-take'(P) { P.ui.next = 0; await acts['ol-agree'](P); }, 'ol-refuse'(P) { P.ui.next = 0; P.s.edit('不采用修改', () => { const { next, ...row } = rowOf(P); P.s.now = { ...P.s.now, [T]: { ...P.s.now[T], [P.id]: row } }; }); window.DeskAI?.agreed?.(P.id, 'no'); },
  async 'ol-when'(P, b) { const i = num(b.dataset.i), now = rowOf(P).events[i].when, it = await menu(b, WHEN.flatMap(([g, list]) => [{ head: g }, ...list.map(([v]) => ({ label: v, v, on: v === now }))]), { width: 220, cls: 'dp-menu' }); if (!it) return; put(P, '修改触发时机', list => { const e = list[i], old = wants(e.when), next = wants(it.v); e.when = it.v; if (old !== next && !['who', 'place', ''].includes(old)) delete e[old]; }); },
  'ol-kind'(P, b) { const i = num(b.dataset.i), e = rowOf(P).events[i]; if (b.dataset.v) return e.original ? null : acts['ol-pick'](P, { dataset: { i, k: 'original' } }); if (e.original) put(P, '修改类型', list => { delete list[i].original; delete list[i].change; list[i].when ||= '社交时'; }); },
  async 'ol-pick'(P, b) {
    const i = num(b.dataset.i), k = b.dataset.k, spec = k === 'original' ? 'EvtCfg' : THING[k][0], now = seek(P.s, spec, rowOf(P).events[i][k]), v = await D.pickRecord(P.s, spec, { title: k === 'original' ? '选择原版事件' : '选择' + THING[k][1], value: now?.id, ...(k === 'original' ? { filter: (_, id) => !P.s.own.EvtCfg?.has(String(id)) || num(id) === now?.id } : {}) });
    if (v !== null && v !== undefined) put(P, '修改章节', list => { list[i][k] = k === 'original' ? Number(v) : k === 'action' && list[i].action && typeof list[i].action === 'object' ? { ...list[i].action, action: named(P.s, spec, v) } : named(P.s, spec, v); if (k === 'original' && !text(list[i].title)) list[i].title = seek(P.s, 'EvtCfg', v).name; });
  },
  'ol-clear'(P, b) { put(P, '清除', list => { delete list[num(b.dataset.i)][b.dataset.k]; }); },
  'ol-cut'(P, b) { const { k, n } = b.dataset; put(P, '移除', list => { const e = list[num(b.dataset.i)]; if (k === 'choices') fixKeys(list, e); const rest = listed(e[k]).filter((_, j) => j !== num(n)); if (k === 'choices') { const c = e.choices[num(n)], to = c.to && chapter({ events: list }, c.to); if (to) { const left = listed(to.after_option).filter(v => v !== `${e.key}.${c.key}`); if (left.length) to.after_option = left.length === 1 ? left[0] : left; else delete to.after_option; } } if (rest.length) e[k] = k === 'choices' || rest.length > 1 ? rest : rest[0]; else delete e[k]; }); },
  'ol-choice'(P, b) { const i = num(b.dataset.i); put(P, '添加选项', list => { const c = arr(list[i].choices), taken = new Set(c.map(x => x.key)); let n = c.length + 1; while (taken.has('o' + n)) n++; list[i].choices = [...c, { key: 'o' + n, text: '', leads: '' }]; }); [...P.root.querySelectorAll('.ol-ch textarea')].at(-2)?.focus({ preventScroll: true }); },
  async 'ol-to'(P, b) {
    const i = num(b.dataset.i), n = num(b.dataset.n), row = rowOf(P), me = row.events[i], c = me.choices[n], it = await menu(b, [{ label: '无', v: '', on: !c.to }, '-', ...row.events.filter(e => e !== me && !e.original).map(e => ({ label: e.title || '未命名', v: e.key, note: '第 ' + (row.events.indexOf(e) + 1) + ' 章', on: chapter(row, c.to) === e }))], { width: Math.max(200, b.offsetWidth), cls: 'dp-menu' }); if (!it) return;
    put(P, '设置选项走向', list => { const e = list[i], o = e.choices[n], ref = () => `${e.key}.${o.key}`, taken = new Set(e.choices.map(x => x.key)); if (!o.key) { let k = n + 1; while (taken.has('o' + k)) k++; o.key = 'o' + k; } const was = chapter({ events: list }, o.to); if (was) { const rest = listed(was.after_option).filter(v => v !== ref()); if (rest.length) was.after_option = rest.length === 1 ? rest[0] : rest; else delete was.after_option; } if (!it.v) { delete o.to; return; } o.to = it.v; const to = chapter({ events: list }, it.v); if (!listed(to.after_option).includes(ref())) { to.after_option = listed(to.after_option).length ? [...listed(to.after_option), ref()] : ref(); if (listed(to.after).length === 1 && String(listed(to.after)[0]) === e.key) delete to.after; } });
  },
  async 'ol-tie'(P, b) {
    const i = num(b.dataset.i), row = rowOf(P), me = row.events[i], kind = await menu(b, [{ label: '在某一章或事件之后', icon: 'link', v: 'after' }, { label: '选择某个选项之后', icon: 'branch', v: 'after_option', disabled: !row.events.some(e => e !== me && arr(e.choices).length) }, { label: '结束后直接播放', icon: 'next', v: 'then' }, { label: '触发过某事件后不再出现', icon: 'x', v: 'not_after' }], { width: 240 }); if (!kind) return; await new Promise(r => setTimeout(r, 0));
    const items = kind.v === 'after_option' ? row.events.filter(e => e !== me && arr(e.choices).length).flatMap(e => [{ head: e.title || '未命名' }, ...e.choices.map((c, n) => ({ label: c.text || '未命名选项', v: `${e.key}.${c.key || n + 1}` }))]) : [...row.events.filter(e => e !== me && !listed(me[kind.v]).includes(e.key)).map(e => ({ label: e.title || '未命名', note: '第 ' + (row.events.indexOf(e) + 1) + ' 章', v: e.key })), '-', { label: '选择原版或本模组事件', icon: 'search', v: '' }];
    const it = await menu(b.isConnected ? b : P.root.querySelector('.ol-c.open .chip.add') || P.root, items, { width: 240, cls: 'dp-menu' }); if (!it) return; const v = it.v || await D.pickRecord(P.s, 'EvtCfg', { title: '选择事件' }); if (!v) return; put(P, '设置前后关系', list => { const e = list[i], now = listed(e[kind.v]); if (!now.map(String).includes(String(v))) e[kind.v] = now.length && kind.v !== 'then' ? [...now, v] : v; });
  },
  async 'ol-who'(P, b) { const n = num(b.dataset.n), row = rowOf(P), v = await D.pickRecord(P.s, 'PersonCfg', { title: '选择人物', value: seek(P.s, 'PersonCfg', arr(row.people)[n]?.who)?.id }); if (v === null || v === undefined) return; P.s.set(T, P.id, 'people', n < arr(row.people).length ? row.people.map((x, i) => i === n ? { ...x, who: named(P.s, 'PersonCfg', v) } : x) : [...arr(row.people), { who: named(P.s, 'PersonCfg', v), part: '' }], { key: null, label: '修改人物' }); },
  'ol-person-cut'(P, b) { P.s.set(T, P.id, 'people', arr(rowOf(P).people).filter((_, i) => i !== num(b.dataset.n)), { key: null, label: '移除人物' }); },
};
const cal = { time(P, a, b, key) { const v = spanOf(a, b), i = num(key.split('|')[0]), row = rowOf(P), list = row.events.slice(); list[i] = { ...list[i] }; if (v) list[i].time = v; else delete list[i].time; P.s.set(T, P.id, 'events', list); } };
function bind(P) {
  P.root.addEventListener('pointerdown', e => { const g = e.target.closest('[data-grip]'), n = g?.closest('.ol-c'); if (!n || e.button || P.readOnly) return; e.preventDefault(); drag(P, e, n); });
  P.root.addEventListener('keydown', e => {
    const n = e.target.closest?.('.ol-c'); if (!n || e.isComposing) return; if (e.key === 'Escape' && shownKey(P) === n.dataset.ch) { e.preventDefault(); e.stopPropagation(); open(P, ''); return; }
    if (e.target !== n) return; if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(P, n.dataset.ch); } if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown') && !P.readOnly) { e.preventDefault(); e.stopPropagation(); const list = rowOf(P).events, i = list.findIndex(x => x.key === n.dataset.ch), to = i + (e.key === 'ArrowUp' ? -1 : 1); if (to >= 0 && to < list.length) { reorder(P, i, to); P.root.querySelector(`[data-ch="${CSS.escape(n.dataset.ch)}"]`)?.focus({ preventScroll: true }); } }
  });
  P.root.addEventListener('input', e => { if (e.target.matches?.('.ol-f textarea,.ol-g')) D.bench.grow(e.target); });
  /* 写入之前先记下原来的剧情，写到哪里的记号跟着文字走 */
  for (const k of ['input', 'compositionend', 'change']) P.root.addEventListener(k, e => { const at = e.target.dataset?.set?.split('|'); if (at?.[0] === T && PLOT.test(at[2])) P.plotWas = P.s.value(T, at[1], at[2]); }, true);
  /* 大纲名称写完按回车，接着写第一章；章节名称按回车添加，光标留在框里 */
  P.root.addEventListener('keydown', e => { if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229) return; const n = e.target; if (n.matches?.('.b-hd .b-name')) { e.preventDefault(); P.root.querySelector('[data-newch]')?.focus(); } else if (n.matches?.('[data-newch]')) { e.preventDefault(); const v = taking(n); if (v) append(P, [oneLine(v)]); }
    else if (n.matches?.('.ol-ch textarea')) { e.preventDefault(); const box = n.closest('.ol-ch'), all = [...box.querySelectorAll('textarea')], next = all[all.indexOf(n) + 1]; if (next) next.focus(); else if (all.slice(-2).some(x => text(x.value))) box.querySelector('[data-do=ol-choice]').click(); else n.blur(); } });
  /* 选项的两格都是一行文字，粘贴进来的换行改成空格 */
  P.root.addEventListener('input', e => { const n = e.target; if (!n.matches?.('.ol-ch textarea') || !n.value.includes('\n')) return; const one = t => t.replace(/\s*\n\s*/g, ' '), at = one(n.value.slice(0, n.selectionStart)).length; n.value = one(n.value); n.setSelectionRange(at, at); }, true);
  P.root.addEventListener('paste', e => { const t = e.clipboardData?.getData('text/plain') || ''; if (!e.target.matches?.('[data-newch]') || !/\S\s*\n\s*\S/.test(t)) return; e.preventDefault(); const rows = parse(text(e.target.value) ? e.target.value + t : t); e.target.value = ''; append(P, rows); toast(`已添加 ${rows.length} 章，可撤销。`); });
  for (const k of ['focusout', 'studio-take']) P.root.addEventListener(k, e => { if (e.target.matches?.('[data-newch]')) { const v = taking(e.target); if (v) append(P, [oneLine(v)]); } });
}
const PLOT = /^events\.(\d+)\.plot$/, on = new Proxy({}, { get: (_, path) => { const i = PLOT.exec(String(path))?.[1]; return i === undefined ? undefined : P => { const c = rowOf(P)?.events?.[i]; if (c?.marks && P.plotWas !== undefined) P.s.set(T, P.id, `events.${i}.marks`, D.plot.carry(P.plotWas, c.plot, c.marks)); }; } });
const settle = P => { for (const n of P.root.querySelectorAll('.ol-f textarea,.ol-g')) D.bench.grow(n); };

/* ── 页面 ── */
const progress = (P, r) => { const all = arr(r.events), n = all.length, told = all.map(e => { const id = eventOf(P.s, e); return id ? D.plot.count(id) : 0; }), done = told.filter(Boolean).length; return !n ? '尚无章节' : told.includes(null) ? `共 ${n} 章` : done === n ? `共 ${n} 章，均已编写` : done ? `共 ${n} 章，已写 ${done} 章，${n - done} 章待编写` : `共 ${n} 章，待编写`; };
D.page('outline', {
  tables: [T], refs: ['EvtCfg', 'PersonCfg', 'MapCfg'], table: T, label: '大纲', bind, cal, acts, on, namePh: '输入大纲名称', noId: true, noUsageCheck: true, glyph: 'steps',
  about: '大纲列出一条剧情线的各章：触发时机、剧情、选项走向与收获。编写对话时，对应的一章显示在剧本上方，可逐段标记进度。', emptyTitle: '暂无大纲',
  load(P) { count(P); },
  emptyTools: () => `<button type="button" data-do="ol-draft">${ico('spark')}由 AI 助手起草</button>`,
  list: { unit: '大纲', add: '新建大纲', mineOnly: true, name: r => r.title, note: (r, P) => progress(P, r), sort: (a, b) => num(a.order) - num(b.order) || num(a.id) - num(b.id), badge: r => r.next ? '<em class="tag hot">有修改</em>' : r.state === AGREED ? '<em class="tag ok">已确认</em>' : '',
    make: P => { const id = Math.max(0, ...Object.keys(P.s.local(T)).map(Number)) + 1; return { id, title: '新大纲', state: DRAFT, order: id, premise: '', tone: '', people: [], rules: [], events: [] }; }, copyId: P => Math.max(0, ...Object.keys(P.s.local(T)).map(Number)) + 1,
    copied(P, id) { const row = structuredClone(P.s.get(T, id)); P.s.now = { ...P.s.now, [T]: { ...P.s.now[T], [id]: { ...row, title: row.title + '（副本）', state: DRAFT, order: num(id), next: undefined, events: row.events.map(({ link, marks, ...e }) => e) } } }; } },
  mineOnly: true, sideName: '整体',
  head: (P, r, F) => `<input class="b-name" data-set="${esc(F.at('title'))}" data-kind="text" value="${esc(r.title)}" placeholder="输入大纲名称" aria-label="大纲名称" ${F.ro ? 'disabled' : ''}>${r.state === AGREED ? `<button type="button" class="tag ok" data-do="ol-state" ${F.ro ? 'disabled' : ''}>${ico('check')}已确认</button>${F.ro || !arr(r.events).some(e => blank(P, e)) ? '' : `<button type="button" data-do="ol-write">${ico('spark')}由 AI 编写其余章节</button>`}` : F.ro || !r.helped || r.next ? '' : `<button type="button" data-do="ol-agree" data-tip="由助手编写时以确认后的大纲为准，助手对大纲的修改须经采用才会生效" ${arr(r.events).length ? '' : 'disabled'}>${ico('check')}确认大纲</button>`}`,
  /* 确认只对助手有意义：助手没有参与的大纲收在菜单里 */
  menu: P => { const r = rowOf(P); return P.readOnly || !r || r.helped || r.state === AGREED ? [] : [{ label: '确认大纲', icon: 'check', note: '由 AI 助手编写时以此为准', disabled: !arr(r.events).length, run: () => acts['ol-agree'](P) }]; },
  edit: (P, r) => (r.next ? waiting(P, r) : '') + shown(P, r),
  side: (P, r, F) => `<header class="b-hd"><h2>整体</h2></header><div class="b-bd">${whole(P, r.next && num(P.ui.next) ? merged(r) : r, F)}</div>`,
  after(P, r) { settle(P); retitled(P, r); },
});
/* 剧本没有读入时，各章的句数由后端统计 */
const count = P => { D.plot.pair(P.s); return D.plot.refresh().then(() => P.s && P.paint()).catch(() => {}); };
const front = fn => { const P = window.DeskHost?.page; if (P?.def0?.id === 'outline' && P.s) fn(P); };
addEventListener('desk-synced', () => front(P => { refresh(P.s).catch(() => {}); count(P); })); addEventListener('desk-arrive', () => front(count));

/* ── 对话里的大纲 ── 同一份内容，改动随时保存；整页大纲开着时两边一起变 */
async function mount(node, { project, id, small = true }) {
  const s = await D.Store.open(project, [T], ['EvtCfg', 'PersonCfg', 'MapCfg']); await L.ready();
  const P = D.panel(node, { id: 'outline-card', table: T, acts, cal, bind, on, html: P => { const r = rowOf(P); return !r ? '<p class="note">大纲已删除。</p>' : (r.next ? waiting(P, r).replace(/<footer>.*<\/footer>/s, '') : '') + shown(P, r, { small }); }, after: settle }, s); P.id = String(id); if (rowOf(P)?.next) P.ui.next = 1;
  const draw = () => { if (!node.isConnected) { s.w.listeners.delete(draw); P.dead = true; return; } P.paint(); }; s.onChange = draw; s.w.listeners.add(draw); P.draw(); return P;
}
D.outline = { goto(key, tries = 20) { const P = window.DeskHost?.page; if (P?.def0?.id === 'outline' && P.root.querySelector('.ol-c')) return goto(P, key); if (tries) setTimeout(() => D.outline.goto(key, tries - 1), 60); }, mount, agree, changes, changeText, parse, progress, timeText, rounds, spanOf, moveTo, reach, WHEN, merged, words, equal };
})();
