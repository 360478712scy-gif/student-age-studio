/* 细纲：大纲里的一章与写成它的事件放在一起看。剧本上方逐段列出本章剧情，写完一段做个记号，旁边是写到的那一句；
   事件设置里有同样的一行，大纲页显示各章写到哪里。剧情只有章里的 plot 一份，一行就是一段，别处改了这里跟着变。
   记号另存在章的 marks 里：{ key, text 这一段的文字, at 第几行, line 写在哪一句, say 那一句的文字 }，助手读不到它 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, toast, fail, menu } = D, T = 'StoryOutlineCfg', FD = 'EventFolderCfg', A = () => window.STUDIO_DOC, E = () => D.events, own = Object.hasOwn;
const num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [], bare = v => String(v ?? '').trim(), fresh = () => 'm' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

/* ── 段落与记号 ── */
const split = plot => String(plot ?? '').split('\n');
const twos = s => { const t = bare(s).replace(/\s+/g, ''), out = new Map(); for (let i = 1; i < t.length; i++) out.set(t.slice(i - 1, i + 1), (out.get(t.slice(i - 1, i + 1)) || 0) + 1); return out; };
/* 两段文字有多相近，0 到 1 */
function alike(a, b) { a = bare(a); b = bare(b); if (a === b) return 1; if (!a || !b) return 0; const x = twos(a), y = twos(b); let same = 0, all = 0; for (const v of x.values()) all += v; for (const [k, v] of y) { all += v; same += Math.min(v, x.get(k) || 0); } return Math.max(all ? 2 * same / all : 0, a.includes(b) || b.includes(a) ? .1 : 0); }
/* 新的每一行原来是第几行：两头没动的先对上，再认一字不差的，其余按先后或相近的对上；新写的是 -1 */
function follow(a, b) {
  const out = b.map(() => -1), used = new Set(), tie = (j, i) => { out[j] = i; used.add(i); }; let p = 0, s = 0;
  while (p < a.length && p < b.length && a[p] === b[p]) { tie(p, p); p++; }
  while (s < a.length - p && s < b.length - p && a[a.length - 1 - s] === b[b.length - 1 - s]) { tie(b.length - 1 - s, a.length - 1 - s); s++; }
  const old = () => a.map((_, i) => i).filter(i => i >= p && !used.has(i)), left = () => b.map((_, j) => j).filter(j => out[j] < 0);
  for (const j of left()) { const i = old().find(i => a[i] === b[j]); if (i !== undefined) tie(j, i); }
  const R = old(), N = left(); if (R.length === N.length) { R.forEach((i, k) => tie(N[k], i)); return out; }
  for (const [, i, j] of R.flatMap(i => N.map(j => [alike(a[i], b[j]), i, j])).filter(x => x[0] > 0).sort((x, y) => y[0] - x[0] || x[1] - y[1] || x[2] - y[2])) if (!used.has(i) && out[j] < 0) tie(j, i);
  return out;
}
/* 每一行上的记号。文字在别处改过的，认最相近的一段；认不出的留在 left 里，不丢 */
function seat(lines, marks) {
  const seats = lines.map(() => null), far = (i, m) => Math.abs(i - (m.at ?? i)), rest = arr(marks).filter(m => { let best = -1; lines.forEach((t, i) => { if (!seats[i] && bare(t) && bare(t) === bare(m.text) && (best < 0 || far(i, m) < far(best, m))) best = i; }); if (best >= 0) seats[best] = m; return best < 0; }), twin = m => lines.some(t => bare(t) === bare(m.text)), placed = new Set();   // 两处各标了同一段时，多出的一个不去认别的段落
  for (const [, i, m] of rest.filter(m => !twin(m)).flatMap(m => lines.map((t, i) => [seats[i] || !bare(t) ? 0 : alike(t, m.text), i, m])).filter(x => x[0] >= .45).sort((x, y) => y[0] - x[0] || far(x[1], x[2]) - far(y[1], y[2]))) if (!seats[i] && !placed.has(m)) { seats[i] = m; placed.add(m); }
  return { seats, left: rest.filter(m => !placed.has(m)) };
}
/* 剧情改动以后的记号：改过的一段换成新的文字，拆开的两段都有，并进来的归到一起，删掉的不留 */
function carry(was, now, marks) {
  marks = arr(marks); if (!marks.length || was === now) return marks; const a = split(was), b = split(now), { seats, left } = seat(a, marks), from = follow(a, b), out = b.map((t, j) => bare(t) && from[j] >= 0 ? seats[from[j]] : null), ends = (t, x, y) => bare(t).startsWith(bare(x)) && bare(t).endsWith(bare(y));
  for (let j = 1; j < b.length; j++) { const [x, y] = [j - 1, j]; if (!bare(b[x]) || !bare(b[y]) || (from[x] < 0) === (from[y] < 0)) continue; const i = Math.max(from[x], from[y]); if (seats[i] && !b.includes(a[i]) && ends(a[i], b[x], b[y])) for (const k of [x, y]) out[k] ||= { ...seats[i], key: fresh() }; }
  seats.forEach((m, i) => { if (!m || from.includes(i)) return; const j = b.findIndex((t, j) => !out[j] && bare(t).includes(bare(a[i]))); if (j >= 0) out[j] = m; });
  return [...out.flatMap((m, j) => m ? [{ ...m, text: bare(b[j]), at: j }] : []), ...left.slice(-60)];
}
/* 本章共几段，写到几段 */
const progress = c => { const lines = split(c?.plot), { seats } = seat(lines, c?.marks); return { all: lines.filter(bare).length, done: seats.filter(Boolean).length }; };

/* ── 章与事件 ── */
const pid = () => window.STUDIO_CURRENT_PROJECT?.() || '', work = () => D.Work.of(pid()), rows = () => work().now[T] || {}, project = () => (window.STUDIO_PROJECTS?.() || []).find(p => String(p.id) === String(pid()));
const outlines = () => Object.values(rows()).sort((a, b) => num(a.order) - num(b.order) || num(a.id) - num(b.id));
/* 事件 → 对应的章。大纲改动时整张表换新的，按表记住 */
const maps = new WeakMap();
function table() { const t = work().now[T]; if (!t) return new Map(); let m = maps.get(t); if (!m) { m = new Map(); for (const o of outlines()) arr(o.events).forEach((c, i) => { const k = num(c.original) || (c.original ? bare(c.original) : num(c.link)); if (k) (m.get(k) || m.set(k, []).get(k)).push({ o: o.id, k: c.key, n: i + 1, c, title: bare(o.title) || '未命名大纲' }); }); maps.set(t, m); } return m; }
/* 改动原版的章可以只写原版事件的名称 */
const native = id => !!project() && D.docStore(project()).native('EvtCfg', id), at = (id, title = '') => { const same = title && table().get(bare(D.strip(title))); return [...table().get(num(id)) || [], ...same && native(id) ? same : []]; };
const chapter = (o, k) => arr(rows()[o]?.events).find(c => c.key === k), named = c => bare(c?.title) || '未命名';
/* 大纲与其他页面共用一份修改：一起撤销、保存、留草稿。label 为 null 时不进撤销记录 */
const tell = () => window.DeskHost?.page?.s?.onChange?.(true);
const where = () => ({ page: window.STUDIO_WORKSHOP_NAV?.isOpen?.() && window.DeskHost?.feature || 'story' });
function change(label, key, fn) { const w = work(); w.edit(() => { const t = { ...w.now[T] }; fn(t); w.now = { ...w.now, [T]: t }; }, label, key, where()); tell(); }
const each = (row, fn) => ({ ...row, events: arr(row.events).map(fn) });
const put = (o, k, label, key, fn) => change(label, key, t => { if (t[o]) t[o] = each(t[o], c => { if (c.key !== k) return c; const next = { ...c }; fn(next); if (!next.marks?.length) delete next.marks; return next; }); });
const setPlot = (o, k, plot, label, key) => put(o, k, label, key, c => { c.marks = carry(c.plot, plot, c.marks); c.plot = plot; });
/* 这些事件之外，还没有写成事件的章 */
const there = id => !!id && !!A()?.S?.doc?.events?.[id], idle = () => outlines().flatMap(o => arr(o.events).flatMap((c, i) => c.original || there(num(c.link)) ? [] : [{ o: o.id, k: c.key, n: i + 1, c, title: bare(o.title) || '未命名大纲' }]));

/* ── 句子 ── */
const lines = id => A().S.doc.events[id] ? E().linesOf(null, { id }) : [], said = id => { const a = A(), t = a.S.doc.talks[id]; return t && a.Remote.ready(a.S.doc.talks, id) ? bare(a.talkText(t)).slice(0, 80) : ''; };
/* 记号所在的那一句。编号由下面的监听跟着换；别处改过号的，凭当时的文字找回来 */
function spot(m, ids) { if (!m) return 0; const say = bare(m.say); if (m.line && ids.includes(m.line) && (!say || said(m.line) === say)) return m.line; if (say.length > 3) { const same = ids.filter(id => said(id) === say); if (same.length === 1) return same[0]; } return m.line && ids.includes(m.line) ? m.line : 0; }
/* 每个事件有几句：剧本已读入时现数，否则用后端的统计 */
let sums = { of: '', lines: {} }; const loaded = () => !!window.STUDIO_STORY?.window?.(), count = id => loaded() && there(num(id)) ? lines(num(id)).filter(i => A().Remote.hasText(A().S.doc.talks[i])).length : sums.of === pid() ? sums.lines[id] ?? 0 : null;
const refresh = async () => { if (loaded()) return; const id = pid(), r = await D.api('bench-event-links?projectId=' + encodeURIComponent(id)); if (id === pid()) sums = { of: id, lines: r.lines || {} }; };

/* 对话换了编号，记号跟着换，撤销记录里的也一样。删掉的句子空出的编号给了别的句子时，记号还在，不再指向那一句 */
addEventListener('studio-lines-renumbered', e => {
  const to = e.detail, taken = new Set(Object.values(to).map(Number)), w = work(), turn = c => !c.marks?.some(m => m.line && (own(to, m.line) || taken.has(m.line))) ? c : { ...c, marks: c.marks.map(m => { if (own(to, m.line)) return { ...m, line: Number(to[m.line]) }; if (!taken.has(m.line)) return m; const { line, ...rest } = m; return rest; }) };
  const move = r => { if (!arr(r?.events).some(c => c.marks)) return r; const next = arr(r.events).map(turn); return next.some((c, i) => c !== r.events[i]) ? { ...r, events: next } : r; };
  for (const steps of [w.past, w.future]) for (const s of steps) for (const r of s.rows) if (r[0] === T) for (const i of [2, 3]) r[i] = move(r[i]);
  const t = w.now[T]; if (!t) return; const next = Object.fromEntries(Object.entries(t).map(([k, r]) => [k, move(r)])); if (Object.keys(t).some(k => next[k] !== t[k])) w.edit(() => { w.now = { ...w.now, [T]: next }; }, null);
});

/* 章与事件的名称相同时，改了一边另一边跟着换，撤销、别处的修改也一样；各取各的名称以后互不影响。跟着换的一边不单独算一步 */
/* 事件换编号时，剧情线、备注和章节先后跟着换，其间不比较；换完以后重新记下两边的名称。由 app.js 在发出换号的消息之前调用 */
const hold = () => { pairing = true; setTimeout(() => { pairing = false; pairs = new Map(); pair(); }); };
let pairs = new Map(), pairsOf = '', pairing = false, renames = new Map(), book = null;   // book：大纲页读到的事件名称
const called = id => { const doc = loaded() && A()?.S?.doc, rows = doc ? doc.events : String(book?.project.id) === String(pid()) ? book.refs.EvtCfg : null, e = rows?.[id]; return renames.get(id)?.[1] ?? (e ? bare(doc ? e.title : D.nameOf(e)) : null); };
/* 剧情还没有读入时，先读入再改 */
async function rename() { await window.STUDIO_REFRESH_CURRENT_PROJECT(true, true); const doc = A().S.doc, list = [...renames]; renames.clear(); for (const [id, [from, to]] of list) if (doc?.events?.[id] && bare(doc.events[id].title) === from) doc.events[id].title = to; if (list.length) A().updateTextDirty(); }
function pair(S) {
  if (S?.refs?.EvtCfg) book = S; const w = work(), doc = loaded() && A()?.S?.doc; if (pairing || !own(w.now, T)) return; if (pairsOf !== w) { pairsOf = w; pairs = new Map(); renames.clear(); } const next = new Map(), names = [], titles = [];
  for (const [id, list] of table()) { const title = typeof id === 'number' && list.length === 1 ? called(id) : null; if (title === null) continue; const { o, k, c } = list[0], was = pairs.get(id), now = [bare(c.title), title]; if (was && was[0] === was[1] && now[0] !== now[1]) { if (now[1] === was[1]) { titles.push([id, now[0], now[1]]); now[1] = now[0]; } else if (now[0] === was[0]) { names.push([o, k, now[1]]); now[0] = now[1]; } } next.set(id, now); }
  pairs = next; if (locked() || !names.length && !titles.length) return; pairing = true;
  try { if (titles.length && doc) { for (const [id, v] of titles) doc.events[id].title = v; A().updateTextDirty(); } else if (titles.length) { const first = !renames.size; for (const [id, v, from] of titles) renames.set(id, [renames.get(id)?.[0] ?? from, v]); if (first) rename().catch(fail); } if (names.length) { w.edit(() => { const t = { ...w.now[T] }; for (const [o, k, v] of names) t[o] = each(t[o], c => c.key === k ? { ...c, title: v } : c); w.now = { ...w.now, [T]: t }; }, null); tell(); } } finally { pairing = false; }
}

/* ══ 剧本上方的一栏 ══ wait 是刚分出来、还没有写字的段落，只在这里显示，写了字才进大纲 */
const BLANK = () => ({ at: '', ids: [], texts: [], wait: new Set(), tail: 0, focus: 0, field: '' }); let view = BLANK(), last = 0, due = false, chosen = {}, now = null, raf = 0, hooked = null, moving = false;
const host = () => document.getElementById('story-plot'), kept = () => ({ open: true, h: 0, ...D.state.get('story-plot', {}) }), keep = v => D.state.set('story-plot', { ...kept(), ...v }), locked = () => !!project()?.readOnly || !!project()?.readonly;
const paint = () => { raf ||= requestAnimationFrame(() => { raf = 0; draw(); }); };
/* 每一行对应的节点：文字在别处改过、段落有增减时，正在写的一段仍是原来的节点，还没有写字的一段仍排在原来的位置 */
function sync(key, texts) {
  if (view.at !== key) { view = { ...BLANK(), at: key, texts, ids: texts.map(() => ++last), tail: ++last }; return; } const at = stored(), was = at.map(i => view.texts[i]); if (texts.length === was.length && texts.every((t, i) => t === was[i])) return;
  const rest = [...view.wait].map(id => [id, view.ids.slice(0, view.ids.indexOf(id)).findLast(x => !view.wait.has(x))]), ids = follow(was, texts).map(i => i < 0 ? ++last : view.ids[at[i]]); texts = texts.slice(); for (const [id, before] of rest) { const i = ids.indexOf(before) + 1; ids.splice(i, 0, id); texts.splice(i, 0, ''); } view.ids = ids; view.texts = texts;
}
/* 大纲里的各行在 view 中的位置 */
const stored = () => view.ids.flatMap((id, i) => view.wait.has(id) ? [] : [i]);
const grown = (attr, text, ph = '', off = '') => `<span class="so-g" data-t="${esc(text)}"><textarea rows="1" ${attr} placeholder="${esc(ph)}" ${off}>${esc(text)}</textarea></span>`;
const goes = (id, n) => `<button type="button" class="so-n num" data-so="go" data-id="${id}" data-tip="转到第 ${n} 句" aria-label="转到第 ${n} 句">${n}</button>`;
const far = c => { const p = progress(c); return p.all ? `${p.done}/${p.all}` : ''; };
/* 本事件里已有的选项：文字 → 所在的句子 */
const offered = ids => { const { S, Branches: B } = A(), out = new Map(); for (const id of ids) for (const o of B.choices(S.doc.talks[id])) { const t = bare(D.strip(S.doc.options[o]?.content)); if (t && !out.has(t)) out.set(t, id); } return out; };
function draw() {
  const n = host(), a = A(), S = a?.S; if (!n || moving) return; const e = S?.doc && !window.STUDIO_DIALOGUE?.() && S.event !== 'all' ? S.doc.events?.[S.event] : null, w = work(); if (hooked !== w) { hooked?.listeners.delete(paint); hooked = w; w.listeners.add(paint); }
  if (!e || !own(w.now, T)) { n.hidden = true; now = null; return; }
  const ro = locked(), list = at(e.id, e.title), x = now = list.find(x => x.o + '|' + x.k === chosen[e.id]) || list[0] || null, { open, h } = kept(), old = document.getElementById('talk-list'); n.hidden = ro && !x; if (n.hidden) return; if (old) top0 = old.scrollTop;
  n.classList.toggle('open', !!x && open); n.style.setProperty('--so-h', h ? h + 'px' : ''); if (!h) n.style.removeProperty('--so-h');
  if (!x) { view = BLANK(); return D.morph(n, `<header class="so-h" data-key="none"><b>细纲</b><span class="sp"></span><button type="button" class="quiet" data-so="add" data-id="${e.id}">${ico('plus')}添加细纲</button></header>`); }
  const c = x.c, texts = split(c.plot), off = ro ? 'disabled' : '', key = x.o + '|' + x.k; if (view.at !== key || !n.querySelector('.so-b')) due = true; sync(key, texts); let html = `<header class="so-h" data-key="head"><button type="button" class="so-t" data-so="fold" aria-expanded="${open}">${ico('down')}<b>细纲</b><span>第 ${x.n} 章 ${esc(named(c))}</span><small class="num"${far(c) && !open ? ` data-tip="已写 ${far(c).replace('/', ' 段，共 ')} 段"` : ''}>${far(c)}</small></button>${ro ? '' : `<button type="button" class="icon-button bare" data-so="menu" data-id="${e.id}" aria-label="更多操作" aria-haspopup="menu">${ico('more')}</button>`}</header>`;
  if (open) {
    const all = lines(num(e.id)), no = id => all.indexOf(id) + 1, { seats } = seat(texts, c.marks), has = arr(c.choices).length ? offered(all) : null, some = [], on = new Map(stored().map((i, k) => [view.ids[i], seats[k]])), first = view.ids.find((id, i) => bare(view.texts[i]) && !on.get(id));
    const para = (id, t, m) => { const line = spot(m, all); return `<div class="so-p${m ? ' done' : ''}" data-key="p${id}" data-p="${id}">${ro && !m ? '<i class="so-m"></i>' : `<button type="button" class="so-m" data-so="mark" aria-pressed="${!!m}" aria-label="标记为已写" data-tip="${m ? '取消标记' : '标记为已写'}${id === first ? `（${KEY}）` : ''}，拖动调整顺序" ${off}>${m ? ico('check') : ''}</button>`}${grown('data-so-i aria-label="段落"', t, '', off)}${line ? goes(line, no(line)) : ''}</div>`; };
    const field = (k, label) => bare(c[k]) || view.field === k ? `<div class="so-r" data-key="r${k}"><h5>${label}</h5>${grown(`data-so-f="${k}" aria-label="${label}"`, c[k] || '', '', off)}</div>` : '';
    some.push(field('change', '改动内容'), `<div class="so-l" data-key="list">${view.texts.map((t, i) => bare(t) || view.ids[i] === view.focus ? para(view.ids[i], t, on.get(view.ids[i])) : '').join('')}${ro ? '' : `<div class="so-p tail" data-key="p${view.tail}" data-p="${view.tail}"><button type="button" class="so-m" tabindex="-1" aria-hidden="true" disabled></button>${grown('data-so-i aria-label="新段落"', '', texts.some(bare) ? '输入新段落' : '输入本章剧情，按回车分段')}</div>`}</div>`);
    if (arr(c.choices).some(o => bare(o.text)) || view.field === 'choice') some.push(`<div class="so-r" data-key="rchoices"><h5>选项</h5><ul>${arr(c.choices).map((o, i) => { const t = bare(o.text), id = has.get(t); return t ? `<li data-key="o${esc(o.key || i)}"><p>${esc(t)}${o.leads ? `<small>${esc(o.leads)}</small>` : ''}</p>${id ? goes(id, no(id)) : ro ? '' : `<button type="button" class="icon-button bare" data-so="option" data-i="${i}" data-tip="添加为本句的选项" aria-label="添加为本句的选项">${ico('plus')}</button>`}</li>` : ''; }).join('')}${view.field === 'choice' ? `<li class="new" data-key="onew">${grown('data-so-o aria-label="新选项"', '', '输入选项文字，按回车添加')}</li>` : ''}</ul></div>`);
    some.push(field('gains', '收获'), field('staging', '演出要求'), field('note', '备注'));
    html += `<div class="so-b" data-key="body">${some.join('')}<button type="button" class="quiet so-open" data-key="open" data-so="open" data-o="${x.o}" data-k="${esc(x.k)}">在大纲页打开${ico('jump')}</button></div><i class="so-d" data-key="edge" data-so-edge aria-hidden="true"></i>`;
  }
  D.morph(n, html); if (due) seek();
}
/* 进入事件或展开细纲时，从第一段还没有写的看起，前一段的末行留在上面。还没有露面时等露面以后再对 */
function seek() { const b = host()?.querySelector('.so-b'); if (!b?.clientHeight) return; due = false; const p = b.querySelector('.so-p:not(.done)'), before = p?.previousElementSibling; b.scrollTop += p && before ? p.getBoundingClientRect().top - b.getBoundingClientRect().top - 26 : -b.scrollTop; }
/* 栏的高度变化时，下面的句子留在屏幕上原来的位置；正选中的一句不会被盖住。剧本变高时浏览器已经把滚动位置截到新的末尾，
   所以从变化之前的位置 top0 算起 */
let tall = 0, tallOf = '', top0 = 0;
function settle() {
  const n = host(), list = document.getElementById('talk-list'), S = A()?.S; if (!n || !list?.clientHeight) return; if (due) seek(); const h = n.hidden ? 0 : n.offsetHeight, d = h - tall, same = tallOf === pid() + '|' + S?.event; tall = h; tallOf = pid() + '|' + S?.event; if (!d) return;
  const was = Math.max(top0, list.scrollTop), cut = was - list.scrollTop, on = list.querySelector('.talk-card.selected'), box = list.getBoundingClientRect(), r = on?.getBoundingClientRect(), seen = r && r.bottom - cut > box.top - d + 4 && r.top - cut < box.bottom - 4; if (same) list.scrollTop = was + d; top0 = list.scrollTop; if (!on || same && !seen) return;
  const show = () => { const a = list.getBoundingClientRect(), b = on.getBoundingClientRect(); if (b.top < a.top) list.scrollTop -= a.top - b.top + 4; else if (b.bottom > a.bottom) list.scrollTop += Math.min(b.bottom - a.bottom + 12, b.top - a.top - 4); top0 = list.scrollTop; }; show(); requestAnimationFrame(() => { if (on.isConnected && on.classList.contains('selected')) show(); });
}

/* ── 逐段编辑 ── */
const node = id => host()?.querySelector(`[data-p="${id}"] textarea`), mine = n => num(n.closest('[data-p]')?.dataset.p);
/* 正在写的框不随重画换字，拆分与合并后直接写进去 */
const fill = (n, v, s) => { if (!n) return; n.value = v; n.parentElement.dataset.t = v; if (s !== undefined) { n.focus({ preventScroll: true }); n.setSelectionRange(s, s); n.closest('.so-p').scrollIntoView({ block: 'nearest' }); } };
function store(texts, ids, label, key = null) { view.texts = texts; view.ids = ids; for (const id of view.wait) { const i = ids.indexOf(id); if (i < 0 || bare(texts[i])) view.wait.delete(id); } const plot = stored().map(i => texts[i]).join('\n'); if (plot !== String(chapter(now.o, now.k)?.plot || '')) setPlot(now.o, now.k, plot, label, key); }
/* 末尾的空行不留：在最后的空框里写下的字接在最后一段后面 */
const trimmed = () => { const t = view.texts.slice(), i = view.ids.slice(); while (t.length && !bare(t.at(-1))) { t.pop(); i.pop(); } return [t, i]; };
function typed(n) {
  if (!n.isConnected || !now || locked()) return; const id = mine(n), v = n.value.replace(/\r/g, ''); let [t, ids] = [view.texts.slice(), view.ids.slice()], i = ids.indexOf(id);
  if (i < 0) { if (id !== view.tail || !bare(v)) return; [t, ids] = trimmed(); i = t.length; t.push(''); ids.push(id); view.tail = ++last; }
  const parts = v.split('\n'), s = n.selectionStart; if (t[i] === v) return; if (parts.length === 1) { t[i] = v; if (!bare(v)) view.wait.add(id); store(t, ids, '修改细纲', `plot|${view.at}|${id}`); return draw(); }
  // 粘贴了多行：一行一段，空行不算，光标仍在粘贴内容之后
  let q = 0, left = s; while (q < parts.length - 1 && left > parts[q].length) { left -= parts[q].length + 1; q++; } const put = parts.map((v, k) => [v, k === q ? id : ++last]).filter(([v, k]) => bare(v) || k === id); if (!bare(parts[q])) view.wait.add(id); t.splice(i, 1, ...put.map(p => p[0])); ids.splice(i, 1, ...put.map(p => p[1])); store(t, ids, '粘贴细纲'); draw(); fill(node(id), parts[q], left);
}
/* 没有写字的一段，离开以后收起 */
function tidy(id) { const i = view.ids.indexOf(id); if (!view.wait.delete(id) || i < 0) return; view.texts = view.texts.filter((_, k) => k !== i); view.ids = view.ids.filter((_, k) => k !== i); }
const shown = () => [...view.ids.filter((id, i) => bare(view.texts[i]) || id === view.focus), view.tail];
function enter(n) {
  const id = mine(n), i = view.ids.indexOf(id), v = n.value, a = v.slice(0, n.selectionStart), b = v.slice(n.selectionEnd); if (i < 0 || !bare(v)) return; const t = view.texts.slice(), ids = view.ids.slice(), next = ++last;
  if (bare(a) && bare(b)) { t.splice(i, 1, a.trimEnd(), b.trimStart()); ids.splice(i + 1, 0, next); store(t, ids, '拆分段落'); fill(n, a.trimEnd()); draw(); return fill(node(next), b.trimStart(), 0); }
  if (!bare(b) && !t.slice(i + 1).some(bare)) return node(view.tail)?.focus();   // 后面没有别的段落，直接到最后的空框里写
  t.splice(bare(b) ? i : i + 1, 0, ''); ids.splice(bare(b) ? i : i + 1, 0, next); view.wait.add(next); view.focus = next; view.texts = t; view.ids = ids; draw(); fill(node(next), '', 0);
}
/* 并到前一段；光标停在接口处 */
function join(id, back) {
  const all = shown(), k = all.indexOf(id), a = back ? all[k - 1] : id, b = back ? id : all[k + 1], i = view.ids.indexOf(a), j = view.ids.indexOf(b); if (a === undefined || b === undefined || i < 0) return; const x = view.texts[i], y = j < 0 ? '' : view.texts[j];
  if (j >= 0) { const t = view.texts.slice(), ids = view.ids.slice(); t[i] = x + y; t.splice(j, 1); ids.splice(j, 1); view.focus = a; store(t, ids, bare(y) ? '合并段落' : null); } const n = node(a); fill(n, x + y, x.length); draw();
}
function toggle(id) {
  const S = A().S; if (!now) return; const c = chapter(now.o, now.k), texts = split(c.plot), { seats, left } = seat(texts, c.marks), i = stored().findIndex(i => view.ids[i] === id); if (i < 0) return; const on = !!seats[i], line = lines(num(S.event)).includes(num(S.selected)) ? num(S.selected) : 0, say = line && said(line); seats[i] = on ? null : { key: fresh(), text: bare(texts[i]), at: i, ...(line ? { line } : {}), ...(say ? { say } : {}) };
  put(now.o, now.k, on ? '取消标记' : '标记为已写', null, x => { x.marks = [...seats.flatMap((m, j) => m ? [{ ...m, text: bare(texts[j]), at: j }] : []), ...left]; }); draw();
}
/* 在输入框里做记号：第一段还没有写的，写到刚才的一句 */
const KEY = D.mac ? '⌘ 回车' : 'Ctrl+回车', undone = () => host()?.querySelector('.so-p:not(.done):not(.tail)');
function tick() {
  const n = host(); if (!n || n.hidden || !now || locked()) return; if (!kept().open) { const { seats } = seat(view.texts, now.c.marks), i = view.texts.findIndex((t, i) => bare(t) && !seats[i]); return i < 0 ? toast('本章各段均已标记。', 'note') : toggle(view.ids[i]); }
  draw(); const p = undone(); if (!p) return toast('本章各段均已标记。', 'note'); toggle(num(p.dataset.p)); (undone() || host().querySelector('.so-p.tail'))?.scrollIntoView({ block: 'nearest' });
}
function shift(id, to) { const i = view.ids.indexOf(id); if (i < 0) return; const t = view.texts.slice(), ids = view.ids.slice(), [x] = t.splice(i, 1); ids.splice(i, 1); const k = to === view.tail || to === undefined ? t.length : ids.indexOf(to); t.splice(k, 0, x); ids.splice(k, 0, id); if (ids.some((v, j) => v !== view.ids[j])) store(t, ids, '调整段落顺序'); draw(); }
/* 按住记号拖动：其余段落让出位置，松开后落定，期间不重画；只是点一下仍是做记号 */
let dragged = 0;
function drag(e, row) {
  const id = num(row.dataset.p), box = host().querySelector('.so-b'), y = e.clientY, from = box.scrollTop; let on = false, list = [], rect = [], mid = [], i = -1, to = -1, last = e, raf = 0; if (row.classList.contains('tail')) return;
  const lay = () => { raf = 0; const b = box.getBoundingClientRect(), dy = last.clientY - y + box.scrollTop - from; if (!on) { if (Math.abs(dy) < 5) return; document.activeElement?.blur?.(); draw(); list = [...row.parentElement?.querySelectorAll(':scope>.so-p:not(.tail)') || []]; i = to = list.indexOf(row); if (i < 0) return end(true); rect = list.map(n => n.getBoundingClientRect()); mid = rect.map(r => r.top + r.height / 2); on = moving = true; row.classList.add('lift'); row.parentElement.classList.add('moving'); } const edge = last.clientY < b.top + 24 ? -1 : last.clientY > b.bottom - 24 ? 1 : 0; if (edge) { box.scrollTop += edge * 6; raf = requestAnimationFrame(lay); }
    const lead = (dy > 0 ? rect[i].bottom : rect[i].top) + dy; to = list.filter((_, n) => n !== i && mid[n] < lead).length; row.style.transform = `translateY(${dy}px)`; list.forEach((n, k) => { if (k !== i) n.style.transform = k > i && k <= to ? `translateY(${-rect[i].height}px)` : k < i && k >= to ? `translateY(${rect[i].height}px)` : ''; }); };
  const move = ev => { last = ev; if (!ev.buttons) return end(true); raf ||= requestAnimationFrame(lay); }, esc_ = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); end(true); } }, up = () => end(false), stop = () => end(true);
  const end = off => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', stop); removeEventListener('blur', stop); removeEventListener('keydown', esc_, true); cancelAnimationFrame(raf); if (!on) return; dragged = Date.now(); row.classList.remove('lift'); row.parentElement?.classList.remove('moving'); for (const n of list) n.style.transform = ''; moving = false; if (off || to === i) return draw(); const ids = list.map(n => num(n.dataset.p)).filter(v => v !== id); shift(id, ids[to]); };
  addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', stop); addEventListener('blur', stop); addEventListener('keydown', esc_, true);
}
/* 拖动下沿调整高度，双击恢复 */
function stretch(e) { const n = host(), room = n.parentElement.clientHeight, y = e.clientY, h = n.offsetHeight; let to = 0; e.preventDefault(); n.classList.add('dragging'); const move = ev => { top0 = document.getElementById('talk-list')?.scrollTop || 0; to = Math.round(Math.min(Math.max(96, h + ev.clientY - y), room / 2)); n.style.setProperty('--so-h', to + 'px'); }, up = () => { n.classList.remove('dragging'); removeEventListener('pointermove', move); removeEventListener('pointerup', up); removeEventListener('pointercancel', up); if (to) keep({ h: to }); }; addEventListener('pointermove', move); addEventListener('pointerup', up); addEventListener('pointercancel', up); }

/* ── 添加、关联与解除 ── */
/* 剧情线对应的大纲：名称相同的，或已写着这条线里其他事件的。不在剧情线里的事件，大纲以事件命名 */
function home(id) { const f = E().folderOf({ s: { w: work() } }, id), mates = new Set(arr(f?.events).map(num)), all = outlines(), title = bare(f?.name) || bare(D.strip(A().S.doc?.events?.[id]?.title)) || '新大纲'; return { folder: f, title, row: all.find(o => bare(o.title) === title) || f && all.find(o => arr(o.events).some(c => mates.has(num(c.link)))) || null }; }
/* 从事件现有的设置得出一章的触发时机、人物、地点、时间与前置 */
function settings(e, row) {
  const [, it] = E().find(E().kindOf(e)), kind = E().kindOf(e), out = {}, conds = arr(e.condition).filter(Array.isArray), when = D.outline?.WHEN.flatMap(g => g[1]).some(k => k[0] === it[1]); if (!when) return out; out.when = it[1]; const npc = num(e.npc), place = { '-900': num(e.type) - 900, '-800': num(e.type) - 800, 37: 0 }[kind] ?? num(e.mapId);
  if (npc) out[{ PersonCfg: 'who', ItemCfg: 'item', PersonStateCfg: 'state_id' }[it[3]] || 'target'] = npc; if (place > 0) out.place = place; if (kind === 4) { const r = E().actionsOf({ s: { doc: A().S.doc } }, e)[0]; if (r) out.action = { action: r.id, ...(r.mode === 'direct' ? { mode: 'always' } : {}) }; }
  const w = D.when(conds), run = w.rounds, whole = w.timed && run.length && run.at(-1) - run[0] === run.length - 1; if (whole) { const t = D.outline.spanOf(run[0], run.at(-1)); if (t) out.time = t; }
  const after = [], rest = conds.filter(r => { if (whole && D.when([r]).timed || num(r[0]) === 999 && num(r[1]) === 1000) return false; if (num(r[0]) !== 3 || num(r[1]) !== 1 || r.length !== 3) return true; const c = arr(row?.events).find(c => num(c.link) === num(r[2])); after.push(c ? c.key : num(r[2])); return false; });
  if (after.length) out.after = after.length === 1 ? after[0] : after; if (rest.length) out.condition = structuredClone(rest); if (num(e.maxcount) > 1) out.times = num(e.maxcount); return out;
}
/* 人物、地点等存名称，读起来清楚 */
const worded = s => D.outline?.words ? D.outline.words(D.docStore(project()), s) : s;
/* 按大纲新建的事件归入剧情线：与大纲同名的，或放着其中几章的；都没有时新建一条。不在剧情线里的前几章一起放进来，次序同大纲 */
function shelve(t, o, title, fresh) {
  const made = arr(o.events).map(c => num(c.link)).filter(there), of = id => Object.values(t).find(f => arr(f.events).some(x => num(x) === id)); let f = Object.values(t).find(f => bare(f.name) === title) || made.map(of).find(Boolean);
  if (!f) { const all = Object.values(t), id = Math.max(0, ...all.map(x => num(x.id))) + 1; f = { id, name: title, color: E().COLOR[all.length % E().COLOR.length], order: Math.max(0, ...all.map(x => num(x.order))) + 1, note: '', events: [] }; }
  const list = arr(f.events).map(num); for (const id of made) if (!list.includes(id) && (fresh.has(id) || !of(id))) { const i = made.indexOf(id), a = made.slice(0, i).findLast(x => list.includes(x)), b = made.slice(i + 1).find(x => list.includes(x)); list.splice(a !== undefined ? list.indexOf(a) + 1 : b !== undefined ? list.indexOf(b) : list.length, 0, id); } t[f.id] = { ...f, events: list };
}
/* 新的一章排在同一条剧情线里前一个事件的章之后 */
function place(events, mates, id) { const i = mates.indexOf(id), find = list => list.map(x => events.findIndex(c => num(c.link) === x)).find(n => n >= 0), a = find(mates.slice(0, Math.max(0, i)).reverse()), b = find(mates.slice(i + 1)); return a !== undefined ? a + 1 : b !== undefined ? b : events.length; }
async function create(id) {
  await D.need('outline').catch(() => {}); const e = A().S.doc.events[id]; if (!e) return; const { folder, title, row } = home(id), o = row?.id || Math.max(0, ...Object.keys(rows()).map(Number)) + 1, events = arr(row?.events).slice(), taken = new Set(events.map(c => c.key)); let n = events.length + 1; while (taken.has('c' + n)) n++;
  const c = { key: 'c' + n, title: bare(D.strip(e.title)), ...(native(id) ? { original: num(id) } : { link: num(id), ...worded(settings(e, row)) }), plot: '' }; events.splice(place(events, arr(folder?.events).map(num), num(id)), 0, c);
  change('添加细纲', null, t => { t[o] = row ? { ...row, events } : { id: o, title, state: '草稿', order: Math.max(0, ...outlines().map(r => num(r.order))) + 1, premise: '', tone: '', people: [], rules: [], events }; }); chosen[id] = o + '|' + c.key; toast(row ? `已添加到大纲《${bare(row.title) || '未命名大纲'}》。` : `已新建大纲《${title}》并添加本章。`); return { o, k: c.key };
}
/* 一个事件只对应一章，换到另一章时原来的一章不再对应。这一章还没有填的设置以事件为准 */
async function link(id, o, k) {
  await D.need('outline').catch(() => {}); if (!loaded()) await window.STUDIO_REFRESH_CURRENT_PROJECT(true, true); const e = A().S.doc.events[id], was = chapter(o, k), s = e ? worded(settings(e, rows()[o])) : {}, alike = !was?.when || was.when === s.when, empty = v => v === undefined || v === null || v === '' || Array.isArray(v) && !v.length;
  const more = Object.fromEntries(Object.entries(s).filter(([f]) => empty(was?.[f]) && (alike || ['time', 'after'].includes(f)) && !(['after', 'condition'].includes(f) && (!empty(was?.after_option) || !empty(was?.not_after))))); if (e && !bare(was?.title)) more.title = bare(D.strip(e.title));
  change('关联章节', null, t => { for (const [key, r] of Object.entries(t)) t[key] = each(r, c => { const here = String(key) === String(o) && c.key === k; if (here && num(c.link) === num(id) || !here && num(c.link) !== num(id)) return c; const { link, marks, ...rest } = c; return here ? { ...rest, ...more, link: num(id) } : rest; }); }); chosen[id] = o + '|' + k; toast(`“${named(chapter(o, k))}”已关联到事件“${bare(D.strip(e?.title)) || '未命名事件'}”。`);
}
/* 更新大纲：这一章的触发设置换成事件现在的 */
function adopt(o, k) {
  const c = chapter(o, k), e = A().S.doc.events[num(c?.link)]; if (!e) return; const s = worded(settings(e, rows()[o])), codes = arr(e.condition).filter(Array.isArray).map(r => num(r[0]) === 3 ? num(r[1]) : 0); if (!s.when) return toast('该事件的触发时机不适用于大纲，请在大纲中修改。', 'note');
  put(o, k, '更新大纲', null, x => { for (const f of ['when', 'who', 'place', 'item', 'state_id', 'target', 'action', 'time', 'times', 'after', 'condition']) if (f in s) { if (!D.outline.equal(D.docStore(project()), f, x[f], s[f])) x[f] = s[f]; } else delete x[f]; for (const [f, n] of [['after_option', 2], ['not_after', -1]]) if (x[f] !== undefined) { if (!codes.includes(n)) delete x[f]; else if (x.condition) { x.condition = x.condition.filter(r => !(num(r[0]) === 3 && num(r[1]) === n)); if (!x.condition.length) delete x.condition; } } });
}
function unlink(o, k) { put(o, k, '解除关联', null, c => { delete c.link; delete c.marks; }); toast('已解除关联，本章内容保留在大纲中。'); }
/* 选一章：左边是各份大纲，右边是还没有写成事件的章 */
function pick(id) {
  const all = idle(), by = outlines().filter(o => all.some(x => x.o === o.id)); return new Promise(done => {
    const d = document.createElement('dialog'), like = home(id).row?.id; d.className = 'pick pick-talk fw'; d.setAttribute('aria-label', '关联已有章节'); let q = '', o = by.some(x => x.id === like) ? like : by[0]?.id; const close = v => { d.close(); d.remove(); done(v); };
    d.innerHTML = `<header class="pane w-hd"><h2>关联已有章节</h2><label class="pick-find">${ico('search')}<input type="search" placeholder="搜索章节"></label><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><div class="pane pick-list wide" data-ev data-events></div><div class="pane pick-list wide" data-lines></div>`;
    const input = d.querySelector('input'), left = d.querySelector('[data-ev]'), right = d.querySelector('[data-lines]'), list = () => all.filter(x => q ? D.matches(q, named(x.c), x.c.plot || '') : x.o === o);
    const paint = () => { D.morph(left, by.map(x => `<button type="button" data-o="${x.id}" class="${!q && x.id === o ? 'on' : ''}"><span><strong>${esc(bare(x.title) || '未命名大纲')}</strong></span></button>`).join('')); D.morph(right, list().map(x => `<button type="button" data-c="${x.o}|${esc(x.k)}"><span><small>${q ? esc(x.title) + '　' : ''}第 ${x.n} 章${bare(x.c.plot) ? '　' + esc(bare(x.c.plot).slice(0, 60)) : ''}</small><strong>${esc(named(x.c))}</strong></span></button>`).join('') || '<div class="empty"><p>未找到章节</p></div>'); };
    const take = v => { const i = v.indexOf('|'); close({ o: v.slice(0, i), k: v.slice(i + 1) }); }; d.onclick = e => { if (e.target === d || e.target.closest('[data-x]')) return close(null); const b = e.target.closest('button'); if (b?.dataset.o) { o = num(b.dataset.o); q = input.value = ''; paint(); right.scrollTop = 0; } else if (b?.dataset.c) take(b.dataset.c); };
    input.oninput = D.debounce(() => { q = input.value.trim(); paint(); }, 160); d.oncancel = e => { e.preventDefault(); close(null); }; d.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter' && !e.isComposing) { const x = list()[0]; if (q && x) take(x.o + '|' + x.k); } }); document.body.append(d); d.showModal(); paint(); input.focus();
  });
}
async function add(id, b) {
  let way = 'new'; const { title, row } = home(id); if (idle().length) { const it = await menu(b, [{ label: '新建章节', icon: 'plus', note: row ? `归入大纲《${bare(row.title) || '未命名大纲'}》` : `新建大纲《${title}》`, v: 'new' }, { label: '关联已有章节', icon: 'link', v: 'pick' }]); if (!it) return; way = it.v; await new Promise(r => setTimeout(r, 0)); }
  const x = way === 'pick' ? await pick(id) : await create(id); if (!x) return; if (way === 'pick') await link(id, x.o, x.k); if (host()?.offsetParent) { keep({ open: true }); draw(); node(view.tail)?.focus({ preventScroll: true }); } else setTimeout(() => document.querySelector(`[data-so-plot="${CSS.escape(x.o + '|' + x.k + '|plot')}"]`)?.focus(), 120);
}
const openOutline = async (o, k) => { await window.DeskShell.openRecord('StoryOutlineCfg', String(o), ''); window.Desk.outline?.goto(k); };
/* 在栏里补一项：先显示空的一栏，光标停在里面，没有写就离开时收起 */
const write = f => setTimeout(() => { keep({ open: true }); view.field = f; draw(); const n = host()?.querySelector(f === 'choice' ? '[data-so-o]' : `[data-so-f="${f}"]`); n?.focus({ preventScroll: true }); n?.closest('.so-r').scrollIntoView({ block: 'nearest' }); });
function pickUp(n) { const text = bare(n.value).replace(/\s*\n\s*/g, ' '); n.value = ''; n.parentElement.dataset.t = ''; if (!text || !now || locked()) return; put(now.o, now.k, '添加选项', null, c => { const all = arr(c.choices), taken = new Set(all.map(x => x.key)); let i = all.length + 1; while (taken.has('o' + i)) i++; c.choices = [...all, { key: 'o' + i, text }]; }); draw(); }
async function more(id, b) {
  const list = at(id, A().S.doc.events[id]?.title), x = list.find(x => x.o + '|' + x.k === chosen[id]) || list[0]; if (!x) return; const others = list.filter(y => y !== x), free = idle().length, lacks = host()?.contains(b) ? [['choice', '添加选项', 'branch'], ['gains', '添加收获', 'star'], ['staging', '添加演出要求', 'film'], ['note', '添加备注', 'edit']].filter(([f]) => f === 'choice' || !bare(x.c[f])) : [];
  await menu(b, [...lacks.map(([f, label, icon]) => ({ label, icon, run: () => write(f) })), lacks.length ? '-' : null, ...others.map(y => ({ label: `《${y.title}》第 ${y.n} 章 ${named(y.c)}`, icon: 'steps', run: () => { chosen[id] = y.o + '|' + y.k; paint(); } })), others.length ? '-' : null, { label: '在大纲页打开', icon: 'jump', run: () => openOutline(x.o, x.k) }, x.c.original ? null : { label: '更换章节', icon: 'link', disabled: !free, run: async () => { const y = await pick(id); if (y) await link(id, y.o, y.k); } }, x.c.original ? null : { label: '解除关联', icon: 'x', note: '章节内容保留', run: () => unlink(x.o, x.k) }]);
}
/* 从大纲页进入剧本，细纲展开着。刚建好的事件还在读入时先等它读完 */
const stage = async id => { keep({ open: true }); D.fold.set('stage.list', false); for (let k = 0; k < 200 && (D.save.syncing || D.save.busy); k++) await new Promise(r => setTimeout(r, 40)); const out = await window.DeskShell.openRecord('EvtCfg', String(id), ''), box = document.getElementById('write-text'); if (box?.offsetParent && !window.STUDIO_WORKSHOP_NAV.isOpen()) box.focus({ preventScroll: true }); return out; };

/* ── 事件设置里的一行 ── */
function row(P, e) {
  const id = num(e.id), list = own(work().now, T) ? at(id, e.title) : [], ro = P.readOnly, tip = { tip: '对应大纲中的一章，编写对话时显示在剧本上方' }; if (!list.length) return ro ? '' : D.sr('plot', '细纲', `<button type="button" class="chip add" data-so="add" data-id="${id}">${ico('plus')}添加细纲</button>`, tip);
  return D.sr('plot', '细纲', list.map(x => { const k = `${x.o}|${x.k}|`, box = (f, ph) => grown(`data-so-plot="${esc(k + f)}" aria-label="${ph}"`, x.c[f] || '', ph, ro ? 'disabled' : ''); return `<div class="so-set" data-key="so${esc(k)}">${x.c.original ? box('change', '改动内容') : ''}${box('plot', '本章剧情，每行一段')}<div><button type="button" class="quiet" data-so="open" data-o="${x.o}" data-k="${esc(x.k)}"><span>《${esc(x.title)}》第 ${x.n} 章</span>${ico('jump')}</button>${far(x.c) ? `<small data-tip="已写的段落"><b class="num">${far(x.c)}</b> 段</small>` : ''}${ro ? '' : `<button type="button" class="icon-button bare" data-so="menu" data-id="${id}" aria-label="更多操作" aria-haspopup="menu">${ico('more')}</button>`}</div></div>`; }).join(''), tip);
}

/* ── 事件 ── 两处共用 */
const acts = {
  fold() { keep({ open: !kept().open }); draw(); }, add: b => add(num(b.dataset.id), b), menu: b => more(num(b.dataset.id), b), open: b => openOutline(b.dataset.o, b.dataset.k), mark: b => toggle(mine(b)),
  go(b) { const a = A(), box = document.getElementById('talk-search'); if (a.S.search) { a.S.search = ''; if (box) box.value = ''; } a.selectTalk(num(b.dataset.id)); },
  option(b) { const a = A(), o = arr(now?.c.choices)[num(b.dataset.i)]; if (!a.talk()) return toast('请先选择一句对话。', 'note'); if (o) a.addOption(bare(o.text)); },
};
document.addEventListener('click', e => { const b = e.target.closest?.('[data-so]'); if (!b || b.disabled) return; if (b.dataset.so === 'mark' && Date.now() - dragged < 80) return; try { Promise.resolve(acts[b.dataset.so]?.(b)).catch(fail); } catch (x) { fail(x); } });
document.addEventListener('pointerdown', e => { if (e.button || locked()) return; if (e.target.closest?.('[data-so-edge]')) return stretch(e); const m = e.target.closest?.('button.so-m'); if (m) drag(e, m.closest('.so-p')); });
document.addEventListener('dblclick', e => { if (e.target.closest?.('[data-so-edge]')) { keep({ h: 0 }); draw(); } });
/* 事件设置里整段编辑，剧本上方逐段编辑；拼音没选完字时不写入 */
function wrote(n) {
  if (n.dataset.soO !== undefined) return; if (n.dataset.soI !== undefined) return typed(n); if (locked()) return; if (n.dataset.soF && now) { const f = n.dataset.soF, v = n.value; return put(now.o, now.k, '修改细纲', `${f}|${now.o}|${now.k}`, c => { c[f] = v; }); }
  if (n.dataset.soPlot) { const [o, ...rest] = n.dataset.soPlot.split('|'), f = rest.pop(), k = rest.join('|'); f === 'plot' ? setPlot(o, k, n.value, '修改细纲', 'plot|' + o + '|' + k) : put(o, k, '修改细纲', f + '|' + o + '|' + k, c => { c[f] = n.value; }); }
}
/* 退回以后正在写的一段不在了，光标到前一段的末尾 */
const reseat = id => { let left = 4; const go = () => requestAnimationFrame(() => { if (--left) return go(); const p = document.activeElement === document.body && node(id); if (p) fill(p, p.value, p.value.length); }); go(); };
const box = e => e.target.closest?.('.so-g>textarea');
document.addEventListener('input', e => { const n = box(e); if (!n) return; n.parentElement.dataset.t = n.value; if (!D.composing.has(n)) wrote(n); });
document.addEventListener('compositionend', e => { const n = box(e); if (n) setTimeout(() => { n.parentElement.dataset.t = n.value; wrote(n); }); });
document.addEventListener('focusin', e => { const n = box(e); if (!n) return; if (n.dataset.soI !== undefined) view.focus = mine(n); if (n.dataset.soF) view.field = n.dataset.soF; if (n.dataset.soO !== undefined) view.field = 'choice'; });
document.addEventListener('focusout', e => { const n = box(e); if (!n) return; const last = work().past.at(-1); if (last) last.key = null; if (n.dataset.soO !== undefined) pickUp(n); if (n.dataset.soF || n.dataset.soO !== undefined) view.field = ''; if (n.dataset.soI !== undefined) { const id = mine(n); if (view.focus === id) view.focus = 0; tidy(id); } paint(); });
document.addEventListener('keydown', e => {
  const n = box(e); if (!n || e.isComposing || e.keyCode === 229) return; const s = n.selectionStart, z = n.selectionEnd, cmd = e.metaKey || e.ctrlKey, key = e.key.toLowerCase(), stop = () => { e.preventDefault(); e.stopPropagation(); };
  if (e.key === 'Escape') { stop(); return n.blur(); } if (n.dataset.soO !== undefined && e.key === 'Enter') { stop(); return bare(n.value) ? pickUp(n) : n.blur(); } if (n.dataset.soI === undefined) return;
  const id = mine(n), all = shown(), i = all.indexOf(id);
  if (cmd && (key === 'z' || key === 'y')) { stop(); return void D.save.step(!e.shiftKey && key === 'z').then(() => reseat(all[i - 1] ?? all[i + 1])).catch(fail); } if (cmd || e.altKey) return;
  if (e.key === 'Enter') { stop(); enter(n); } else if (e.key === 'Backspace' && !s && !z && i > 0) { stop(); join(id, true); } else if (e.key === 'Delete' && s === z && s === n.value.length && view.ids.includes(all[i + 1])) { stop(); join(id, false); }
  else if (e.key === 'ArrowUp' && !s && !z && i > 0) { stop(); const p = node(all[i - 1]); fill(p, p.value, p.value.length); } else if (e.key === 'ArrowDown' && s === z && s === n.value.length && i < all.length - 1) { stop(); const p = node(all[i + 1]); fill(p, p.value, 0); }
});

/* ── 何时重画 ── */
let asked = ''; async function ensure() { const p = project(); if (!p || own(work().now, T) && own(work().now, FD) || asked === p.id) return; asked = p.id; try { await new D.Store(p).load([FD, T].filter(t => !own(work().now, t))); } catch (e) { console.error(e); } finally { asked = ''; } draw(); }
addEventListener('studio-event-shown', () => { if (!A()?.S?.doc || !project()) return; draw(); ensure(); }); addEventListener('studio-story-change', D.debounce(() => { if (host()?.offsetParent) paint(); }, 300)); addEventListener('desk-synced', paint);
/* 名称跟着换：大纲和剧情任一处变了就对一次 */
let heard = null; const hear = () => { const w = pid() && work(); if (!w) return; if (heard !== w) { heard?.listeners.delete(pair); heard = w; w.listeners.add(pair); } pair(); };
for (const k of ['studio-project-ready', 'studio-event-shown', 'studio-story-change', 'desk-synced', 'desk-read']) addEventListener(k, () => hear());
if (host()) { new ResizeObserver(settle).observe(host()); document.getElementById('talk-list')?.addEventListener('scroll', e => { top0 = e.target.scrollTop; }, { passive: true }); }
D.plot = { split, alike, follow, seat, carry, progress, at, chapter, idle, count, refresh, spot, draw, row, stage, create, link, unlink, adopt, shelve, settings, setPlot, tick, pair, hold, get view() { return { ...view, now }; } };
})();
