/* 润色对话 ── 作者写好的文字，由助手所用的连接逐句给出修改，采用哪些由作者决定。
   打开窗口和生成修改都不改动模组；点击“采用”后一次写入，在撤销记录里是一步。剧本、短信和企鹅动态共用这一个窗口。
   各处交来的 o：{ name 名称, title 窗口与撤销记录的名称, unit 句或条, told 含有旁白, ranges [{ id, label, note, keys }], at 先选中的范围, scene 前后文说明, about 人物介绍, rows() 按顺序的全部文字 [{ key, no, name, who, text }], lines 打开时的全部文字,
   read(key) 此刻的文字（已删除为 undefined，正文尚未读入为 null）, write([[key, 新文字]]) 写入, lit(keys) 标出改过的句子, watch(fn) 文字有变化时叫一声，返回取消的方法 } */
(() => {
'use strict';
const D = window.Desk, { esc, ico, morph, menu, ask, toast, fail, state } = D, call = data => D.api('assistant/polish', data);
const DEGREE = [['mend', '校正', '只改错别字、标点与写错的称呼'], ['smooth', '通顺', '理顺拗口与重复，保留原意和语气'], ['near', '贴近原版', '句长、口吻与品牌写法贴近原版，情节不变']];
let V = null;   // 同时只开一个

/* ── 逐字比较 ── 占位符、标签、数字和英文单词各算一个整体；夹在两处标记之间的单个字一并标记，免得支离破碎 */
const cells = t => String(t).match(/\{\d+\}|<[^<>\n]*>|[A-Za-z0-9]+|[\s\S]/gu) || [];
function compare(before, after) {
  const x = cells(before), y = cells(after), runs = []; let s = 0, e = 0; const add = (k, v) => { if (!v.length) return; const last = runs.at(-1); if (last?.[0] === k) last[1].push(...v); else runs.push([k, v]); };
  while (s < x.length && s < y.length && x[s] === y[s]) s++; while (e < x.length - s && e < y.length - s && x.at(-1 - e) === y.at(-1 - e)) e++;
  const p = x.slice(s, x.length - e), q = y.slice(s, y.length - e), n = p.length, m = q.length; add(0, x.slice(0, s));
  if (n * m > 6e6) { add(-1, p); add(1, q); } else {
    const w = m + 1, len = new Uint16Array((n + 1) * w); for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) len[i * w + j] = p[i] === q[j] ? len[(i + 1) * w + j + 1] + 1 : Math.max(len[(i + 1) * w + j], len[i * w + j + 1]);
    for (let i = 0, j = 0; i < n || j < m;) if (i < n && j < m && p[i] === q[j]) { add(0, [p[i]]); i++; j++; } else if (j >= m || i < n && len[(i + 1) * w + j] >= len[i * w + j + 1]) add(-1, [p[i++]]); else add(1, [q[j++]]);
  }
  add(0, x.slice(x.length - e)); const old = [], now = [], put = (list, k, v) => { const last = list.at(-1); if (last?.[0] === k) last[1] += v; else list.push([k, v]); };
  const near = (i, step, kind) => { for (let k = i + step; runs[k]?.[0]; k += step) if (runs[k][0] === kind) return true; return false; }, lone = (i, kind) => runs[i][1].length < 2 && near(i, -1, kind) && near(i, 1, kind);
  runs.forEach(([k, v], i) => { const text = v.join(''); if (k <= 0) put(old, k < 0 || lone(i, -1), text); if (k >= 0) put(now, k > 0 || lone(i, 1), text); });
  const html = (list, tag) => list.map(([k, v]) => k ? `<${tag}>${esc(v)}</${tag}>` : esc(v)).join(''); return [html(old, 'del'), html(now, 'ins')];
}

/* 文字没变时沿用上一次比较的结果 */
const marks = r => { if (r.seen?.[0] !== r.was || r.seen[1] !== r.text) r.seen = [r.was, r.text, compare(r.was, r.text)]; return r.seen[2]; };

/* ── 一句的现状 ── 送出之后原文又有改动的，不再覆盖 */
const now = (v, r) => v.o.read(r.key), fits = (v, r) => { const t = r.state === 'new' ? now(v, r) : undefined; return t === null || t === r.was; }, chosen = v => [...v.rows.values()].filter(r => fits(v, r) && r.take && r.text.trim() && r.text !== r.was);
const range = v => v.o.ranges.find(r => r.id === v.at) || v.o.ranges[0], ready = v => (v.links || []).filter(l => l.status === 'ready'), unit = v => v.o.unit || '句', counted = (v, keys) => { const set = new Set(keys); return v.lines.some(x => !x.no && set.has(x.key)) ? '项' : unit(v); };
/* 已有结果的句子；判为无需修改之后又有改动的，按未处理计 */
const settled = (v, r) => !!r && (r.state === 'new' || r.state === 'bad' || r.state === 'same' && [null, r.was].includes(now(v, r))), rest = v => range(v).keys.filter(k => !settled(v, v.rows.get(k)));
/* 使用的模型：默认与 AI 助手一致，也可以单独指定一个。思考强度由服务端按程度选定 */
function way(v) {
  const list = ready(v), own = state.get('polish', {}), last = v.last || {}, live = window.DeskAI?.link?.(), of = (id, model, extra) => { const l = list.find(x => x.id === id); return l && { link: l, model: l.models?.find(m => m.id === model) || l.models?.find(m => m.default) || l.models?.[0], ...extra }; };
  return own.link && of(own.link, own.model, { own: true }) || of(live, window.DeskAI?.model?.()) || of(last.link, last.model) || list[0] && of(list[0].id) || null;
}

/* ── 画 ── */
const part = (name, html, tool = '') => `<section data-key="${name}"><h4>${name}${tool}</h4>${html}</section>`;
function side(v) {
  const off = v.job ? 'disabled' : '', w = way(v), n = range(v).keys.length, left = rest(v).length, can = w && n ? '' : 'disabled', lead = chosen(v).length ? '' : 'primary';
  return part('范围', `<div class="po-o">${v.o.ranges.map(r => `<button type="button" data-range="${r.id}" aria-pressed="${r.id === v.at}" ${off}><strong>${esc(r.label)}</strong>${r.note ? `<small>${esc(r.note)}</small>` : ''}</button>`).join('')}</div>`)
    + part('程度', `<div class="po-o">${DEGREE.map(([id, l, note]) => `<button type="button" data-degree="${id}" aria-pressed="${id === v.degree}" ${off}><strong>${l}</strong><small>${id === 'near' && v.o.told ? range(v).id === 'all' ? '旁白改用“你”，结尾议论收短，' : '旁白人称与前后文一致，' : ''}${note}</small></button>`).join('')}</div>`)
    + part('补充要求', `<textarea rows="2" data-wish maxlength="1000" placeholder="可选，例如：${v.degree === 'near' && mine(v) ? '旁白保留“我”' : '保留方言'}" aria-label="补充要求" ${off}>${esc(v.wish)}</textarea>`, v.rules.length ? `<button type="button" class="quiet" data-rules aria-haspopup="menu" data-tip="助手记忆中的规矩" data-tip-side="top" ${off}>选用规矩${ico('down')}</button>` : '')
    + part('模型', `<button type="button" class="dp" data-model aria-haspopup="menu" ${off || !w ? 'disabled' : ''}><span>${w ? esc(w.link.name + (w.model ? ' · ' + w.model.name : '')) : v.links && !v.links.some(l => l.status === 'wait') ? '尚未连接' : '正在查找'}</span>${ico('down')}</button>`)
    + `<div class="po-go" data-key="go">${v.job ? `<button type="button" data-stop>${ico('stop')}停止</button>` : (left && left < n ? `<button type="button" class="${lead}" data-rest data-tip="处理尚无结果的 ${left} ${counted(v, rest(v))}" data-tip-side="top" ${can}>${ico('play_')}继续润色</button>` : '') + `<button type="button" class="${left && left < n ? '' : lead}" data-start ${can}>${ico(left < n ? 'refresh' : 'spark')}${left < n ? '重新润色' : '开始润色'}</button>`}</div>`;
}
/* 旁白以“我”讲述：引号里的不算。只采用一部分修改时，“我”与“你”可能并存 */
const self = t => /我/.test(t.replace(/[“"][^”"]*[”"]/g, '')), mine = v => v.lines.some(x => x.who === '旁白' && self(x.text));
function mixed(v) { const on = new Map(chosen(v).map(r => [r.key, r])), told = v.lines.filter(x => x.who === '旁白'); return told.some(x => on.has(x.key) && self(on.get(x.key).was) && !self(on.get(x.key).text)) && told.some(x => self(on.get(x.key)?.text ?? x.text)); }
/* 助手记忆里的规矩：点选后写入补充要求，再次点选移除 */
async function recall(v) { const id = v.mod, got = await D.api('assistant/memory?' + new URLSearchParams({ project: id })); v.rules = got.on ? got.rows.filter(r => r.kind === 'rule' && r.on && (r.scope === 'all' || r.scope === id)).map(r => r.text) : []; if (V === v) paint(v); }
async function rules(v, at) {
  await recall(v); if (V !== v) return; const has = t => v.wish.split('\n').some(x => x.trim() === t), it = await menu(at, [...v.rules.map(t => ({ label: t, on: has(t), v: t })), '-', { label: '管理助手记忆', set: true }], { cls: 'dp-menu po-m-rules', width: 300 }); if (!it || V !== v) return; if (it.set) return settings(v, 'memory');
  wish(v, has(it.v) ? v.wish.split('\n').filter(x => x.trim() !== it.v).join('\n') : (v.wish.trim() ? v.wish.trimEnd() + '\n' : '') + it.v); paint(v);
}
/* 补充要求随模组记住，下次打开时沿用 */
const wish = (v, text) => { v.wish = text; v.auto = false; state.set('polish:' + v.mod, text); };
function one(v, r) {
  const text = now(v, r), live = fits(v, r), [a, b] = live ? marks(r) : [esc(text ?? r.was), ''], what = r.no || !/^OptionCfg/.test(r.key) ? unit(v) : '项', why = text === undefined ? `该${what}已删除。` : r.state === 'bad' && text === r.was ? r.why + '，已保留原文。' : '原文已有改动，未作覆盖。';
  return `<b class="num">${r.no || ''}</b><span class="po-w" ${r.name.length > 5 ? `data-tip="${esc(r.name)}"` : ''}>${esc(r.name)}</span><div class="po-t"><p class="po-a">${a}</p>${live ? `<div class="po-n"><p aria-hidden="true">${b}\u200b</p><textarea rows="1" data-new spellcheck="false" aria-label="润色后的文字">${esc(r.text)}</textarea></div>` : `<p class="po-q">${ico('info')}${esc(why)}</p>`}</div>`
    + (live ? `<span class="seg po-s" role="group" aria-label="${r.no ? `第 ${r.no} ${unit(v)}` : esc(r.name)}"><button type="button" data-take="1" aria-pressed="${r.take}">采用</button><button type="button" data-take="0" aria-pressed="${!r.take}">保留原文</button></span>` : '<i class="po-s"></i>')
    + (text === undefined ? '<i></i>' : `<button type="button" class="icon-button bare" data-again data-tip="重新润色本${what}" aria-label="重新润色本${what}" ${v.job ? 'disabled' : ''}>${r === v.front ? '<i class="spinner"></i>' : ico('refresh')}</button>`);
}
/* 没有修改的一句：原文，行尾注明结果，指到时可单独润色；k 为 side 的是范围以外的前后句，只供对照 */
function plain(v, x, k) {
  const what = x.no || !/^OptionCfg/.test(x.key) ? unit(v) : '项', busy = !!x.r?.busy, say = (k === 'same' ? '重新润色本' : '润色本') + what;
  return `<b class="num">${x.no || ''}</b><span class="po-w" ${x.name.length > 5 ? `data-tip="${esc(x.name)}"` : ''}>${esc(x.name)}</span><div class="po-t"><p class="po-a">${esc(v.o.read(x.key) ?? x.text)}</p></div><span class="po-s po-e">${busy || k === 'side' ? '' : k === 'same' ? '无需修改' : v.rows.size ? '未处理' : ''}</span>`
    + (k === 'side' ? '<i></i>' : `<button type="button" class="icon-button bare" data-again data-tip="${say}" aria-label="${say}" ${v.job || !way(v) ? 'disabled' : ''}>${busy && x.r === v.front ? '<i class="spinner"></i>' : ico(k === 'same' ? 'refresh' : 'spark')}</button>`);
}
const skin = (v, r) => 'po-r' + (fits(v, r) && !r.take ? ' off' : '') + (r.busy ? ' busy' : '');
/* ── 右侧的次序 ── 与剧本一致，改过的句子连同上下文一起读。二十余句以内逐句列出，只润色其中几句时另附前后各两句；
   更长的只列修改及其前后各一句，其余在原处折叠 */
const FEW = 24, BESIDE = 2, kind = (v, x) => !x.r ? x.on ? 'idle' : 'side' : x.r.state === 'new' || x.r.state === 'bad' ? 'row' : x.r.state === 'wait' ? 'wait' : settled(v, x.r) ? 'same' : 'idle';
function items(v) {
  const want = new Set(range(v).keys), all = v.lines.map(x => ({ ...x, r: v.rows.get(x.key), on: want.has(x.key) })), known = new Set(v.lines.map(x => x.key)), own = x => x.on || !!x.r;
  for (const r of v.rows.values()) if (!known.has(r.key)) all.splice(Math.min(r.at, all.length), 0, { ...r, text: r.was, r, on: true });   // 期间删除的句子留在原处并注明
  return all.filter((x, i) => own(x) || range(v).id !== 'all' && x.text.trim() && all.slice(Math.max(0, i - BESIDE), i + BESIDE + 1).some(own));
}
const cell = (v, x) => { const k = kind(v, x); return `<article class="${k === 'row' ? skin(v, x.r) : `po-r po-p ${k}${x.r?.busy ? ' busy' : ''}`}" data-key="${esc(x.key)}">${k === 'row' ? one(v, x.r) : plain(v, x, k)}</article>`; };
const span = (v, list) => { const n = list.map(x => x.no).filter(Boolean), a = n[0], b = n.at(-1); return !n.length ? `${list.length} 个选项` : b - a + 1 !== n.length ? `${n.length} ${unit(v)}` : a === b ? `第 ${a} ${unit(v)}` : `第 ${a}–${b} ${unit(v)}`; };
function fold(v, list) {   // 结果相同的连续几句合成一行，展开后逐句可见
  const groups = []; for (const x of list) { const k = kind(v, x); if (groups.at(-1)?.k === k) groups.at(-1).list.push(x); else groups.push({ k, list: [x] }); }
  return groups.map(g => g.list.length < 2 ? cell(v, g.list[0]) : `<details class="po-z" data-key="z|${esc(g.list[0].key)}"><summary>${span(v, g.list)}${g.k === 'same' ? '无需修改' : '未处理'}</summary>${g.list.map(x => cell(v, x)).join('')}</details>`).join('');
}
function blank(v, all) {   // 没有可列的句子时，说明现状与下一步
  const got = all.filter(x => settled(v, x.r)), wait = !v.links || v.links.some(l => l.status === 'wait'), few = all.length <= FEW, box = (icon, title, text, more = '') => `<div class="empty" data-key="none">${icon}<h3>${title}</h3>${text ? `<p>${text}</p>` : ''}${more}</div>`, turning = '<i class="spinner"></i>';
  if (v.job) return few || got.length ? '' : box(turning, '正在润色'); if (got.length) return few || got.some(x => x.r.state !== 'same') || rest(v).length ? '' : box(ico('check'), '无需修改', `已检查 ${got.length} ${counted(v, got.map(x => x.key))}，均保持原文。`); if (v.error) return box(ico('warn'), '润色未能完成', esc(v.error));
  if (way(v)) return few ? '' : box(ico('edit'), '尚未开始', '修改逐句列在此处，采用后才会写入。'); if (wait) return few ? '' : box(turning, '正在查找 AI 工具');
  return box(ico('plug'), '尚未连接 AI 工具', '润色需要已登录的 Codex、Claude Code、Antigravity 等工具，或自行填写的模型接口。', `<div class="row"><button type="button" data-find>重新查找</button><button type="button" class="primary" data-set>${ico('gear')}打开设置</button></div>`);
}
function list(v) {
  const all = items(v), none = blank(v, all); v.front = v.job && all.find(x => x.r?.busy)?.r; v.blank = !!none; if (none) return none; if (all.length <= FEW) return all.map(x => cell(v, x)).join('');
  let out = '', run = [], some = false; const flush = end => { const a = some ? 1 : 0, b = end ? 0 : 1, mid = run.slice(a, run.length - b || undefined); out += run.length <= a + b ? run.map(x => cell(v, x)).join('') : run.slice(0, a).map(x => cell(v, x)).join('') + fold(v, mid) + (b ? cell(v, run.at(-1)) : ''); run = []; };
  for (const x of all) { const k = kind(v, x); if (k === 'wait' || k === 'side') continue; if (k !== 'row') { run.push(x); continue; } flush(false); out += cell(v, x); some = true; } flush(true);
  return out + (v.job && v.all > 1 ? `<p class="po-m" data-key="more"><i class="spinner"></i>正在处理其余${unit(v) === '句' ? '句子' : '内容'}</p>` : '');
}
function foot(v) {
  const n = chosen(v).length, made = [...v.rows.values()].filter(r => r.state === 'new').length, say = v.d.querySelector('.w-ft>.note'), bar = v.d.querySelector('progress'), take = v.d.querySelector('[data-ok]');
  say.textContent = v.job ? `${v.busy ? '模型正在思考，' : ''}已完成 ${v.done} / ${v.all} ${v.u}${v.note ? '，' + v.note : ''}` : v.blank ? '' : (v.error || v.note) + (mixed(v) ? '采用后，旁白同时出现“我”与“你”。' : ''); say.classList.toggle('error', !v.job && !!v.error); bar.hidden = !v.job; bar.max = v.all || 1; bar.value = v.done;
  take.disabled = !n || !!v.job; take.innerHTML = n ? `采用 <span class="num">${n}</span> 处修改` : '采用修改'; const rows = [...v.rows.values()].filter(r => fits(v, r)), on = rows.filter(r => r.take).length, both = v.d.querySelector('.po-h'); both.hidden = made < 2; if (!both.hidden) for (const b of both.children) b.setAttribute('aria-pressed', b.dataset.all === '1' ? on === rows.length : !on);
}
/* 逐句到达时每帧只画一次 */
const soon = v => { v.due ||= requestAnimationFrame(() => paint(v)); };
function paint(v) { cancelAnimationFrame(v.due); v.due = 0; if (V !== v) return; morph(v.d.querySelector('.po-side'), side(v)); morph(v.d.querySelector('.po-l'), list(v)); foot(v); }

/* ── 连接 ── 还在查找，或作者正在设置里登录时，隔一会儿再看一次 */
async function find(v, fresh = false) {
  clearTimeout(v.timer); if (fresh) { v.links = null; paint(v); await D.api('assistant?refresh=1'); } const got = await call(); if (V !== v) return; Object.assign(v, { links: got.links, last: got.last }); paint(v); if (!v.led && way(v)) { v.led = true; if (v.auto) start(v).catch(fail); else if (!document.activeElement?.closest('.po-side')) v.d.querySelector('[data-start]')?.focus({ preventScroll: true }); }   // 打开后按回车即可开始
  if (!ready(v).length || got.links.some(l => l.status === 'wait')) v.timer = setTimeout(() => find(v).catch(() => {}), 1500);
}
async function models(v, at) {
  const got = await call(); if (V !== v) return; Object.assign(v, { links: got.links, last: got.last }); const w = way(v), it = await menu(at, [{ label: '与 AI 助手相同', on: !w?.own, v: null }, ...ready(v).sort((a, b) => (b === w?.link) - (a === w?.link)).flatMap(l => [{ head: l.name }, ...(l.models || []).map(m => ({ label: m.name, on: !!w?.own && w.link.id === l.id && w.model?.id === m.id, v: [l.id, m.id] }))]), '-', { label: '管理连接', set: true }], { cls: 'dp-menu', width: 260 }); if (!it) return;
  if (it.set) return settings(v); const { link, model, ...own } = state.get('polish', {}); state.set('polish', it.v ? { ...own, link: it.v[0], model: it.v[1] } : own); paint(v);
}
const settings = (v, at = 'ai') => { window.STUDIO_OPEN_SETTINGS(at); clearTimeout(v.timer); v.timer = setTimeout(() => find(v).catch(() => {}), 1500); };

/* 此刻的全部文字；序号与说话人随之更新 */
async function load(v) { const rows = await v.o.rows(); v.lines = rows; rows.forEach((x, i) => { const r = v.rows.get(x.key); if (r) Object.assign(r, { at: i, no: x.no, name: x.name }); }); return rows; }

/* ── 一次润色 ── 逐句到达；上一次的结果留到新的一句到来为止。only 只处理其中几句 */
async function start(v, only = null) {
  if (v.job) return; const w = way(v); if (!w) return; const want = new Set(only || range(v).keys), typed = [...v.rows.values()].filter(r => want.has(r.key) && r.typed && r.state === 'new').length;
  if (typed && !await ask({ title: '重新润色', text: `其中 ${typed} ${unit(v)}已手动修改，重新润色后将替换为新的结果。`, yes: '重新润色' }) || V !== v || v.job) return;
  const job = v.job = { cut: new AbortController(), sent: new Map() }; Object.assign(v, { error: '', note: '', done: 0, all: want.size, busy: false, auto: false, u: counted(v, want) }); state.set('polish', { ...state.get('polish', {}), degree: v.degree });
  try {
    const rows = await load(v); if (v.job !== job) return; v.all = 0;
    rows.forEach((x, i) => { const r = v.rows.get(x.key); if (!want.has(x.key) || !x.text.trim()) return; v.all++; job.sent.set(x.key, x.text); if (r) r.busy = true; else v.rows.set(x.key, { key: x.key, at: i, no: x.no, name: x.name, was: x.text, state: 'wait', take: true, busy: true }); }); paint(v);
    const ahead = new Map(chosen(v).map(r => [r.key, r.text]));   // 前后文按将要采用的文字给出，单独重做的一句才能与其余结果一致
    const got = await call({ link: w.link.id, model: w.model?.id || null, degree: v.degree, wish: v.wish.trim(), scene: v.o.scene || '', about: v.o.about || {}, rows: rows.map(x => ({ key: x.key, who: x.who, text: job.sent.has(x.key) ? x.text : ahead.get(x.key) ?? x.text, ask: job.sent.has(x.key) })) });
    job.id = got.id; if (v.job !== job) return void call({ stop: got.id }).catch(() => {}); await listen(v, job);
  } catch (e) { if (v.job === job) over(v, { error: e }); }
}
/* 一条长连接收到底；断开后从上次的位置接上 */
async function listen(v, job) {
  let after = 0, lost = 0;
  while (v.job === job) {
    try {
      const r = await fetch('/api/assistant/polish?' + new URLSearchParams({ id: job.id, after }), { headers: { 'X-Studio-Token': window.STUDIO_TOKEN }, signal: job.cut.signal }); if (!r.ok) throw Object.assign(Error(), { gone: r.status === 404 });
      const reader = r.body.getReader(), text = new TextDecoder(); let rest = '';
      for (;;) { const { done, value } = await reader.read(); if (done) break; rest += text.decode(value, { stream: true }); const lines = rest.split('\n'); rest = lines.pop(); for (const l of lines) { const e = l && JSON.parse(l); if (!e || !e.n || v.job !== job) continue; after = e.n; lost = 0; hear(v, job, e); } }
    } catch (e) { if (v.job !== job) return; if (e.gone || ++lost > 5) return over(v, { error: '与编辑器的连接已中断。' }); await new Promise(ok => setTimeout(ok, 500 * lost)); }
  }
}
function hear(v, job, e) {
  if (e.t === 'end') return over(v, e); v.busy = e.t === 'busy'; if (v.busy) return foot(v); if (e.t === 'note') { v.note = e.text.replace(/。$/, ''); return foot(v); } const r = v.rows.get(e.key); if (!r) return;
  v.done++; Object.assign(r, { was: job.sent.get(e.key), busy: false, typed: false, state: e.t === 'row' ? 'new' : e.t, why: e.why || '', text: e.text || '', take: true }); soon(v);
}
function over(v, { error = '', stopped = false } = {}) {
  v.job = null; let left = 0; for (const r of [...v.rows.values()]) { if (r.busy) left++; r.busy = false; if (r.state === 'wait') v.rows.delete(r.key); } const made = [...v.rows.values()].filter(r => r.state === 'new').length;
  v.error = error && window.STUDIO_TELL(error) + (left && v.rows.size ? `已完成的 ${v.rows.size} ${v.u}保留。` : ''); v.note = error ? '' : stopped ? left ? `已停止，其余 ${left} ${v.u}未处理。` : '已停止。' : made ? `已完成，${made} ${v.u}有修改。` : '已完成，无需修改。'; paint(v);
}
function stop(v) { const job = v.job; if (!job) return; if (job.id) call({ stop: job.id }).catch(() => {}); over(v, { stopped: true }); job.cut.abort(); }

/* ── 采用 ── 写入前再对照一遍原文，期间改过的句子不动 */
async function take(v) {
  if (v.job) return; await v.o.rows(); const list = chosen(v); if (V !== v || !list.length) return paint(v); if (v.o.write(list.map(r => [r.key, r.text])) === false) return; const keys = list.map(r => r.key); end(v); requestAnimationFrame(() => requestAnimationFrame(() => v.o.lit?.(keys))); toast(`已采用 ${keys.length} 处修改，可撤销。`);
}
function end(v) { if (V !== v) return; if (v.job) stop(v); V = null; clearTimeout(v.timer); v.off?.(); v.d.close(); v.d.remove(); }
async function leave(v) { const n = chosen(v).length; if (n && !await ask({ title: '关闭' + title(v.o), text: `${n} 处修改尚未采用，关闭后不保留。`, yes: '关闭', danger: true })) return; end(v); }

const title = o => o.title || '润色对话';
function open(o) {
  if (V?.d.open) return; if (V) end(V); const d = document.createElement('dialog'); d.className = 'pick po fw'; d.setAttribute('aria-label', title(o)); const kept = state.get('polish', {}), mod = window.STUDIO_CURRENT_PROJECT?.() || '';
  const v = V = { o, d, at: o.ranges.some(r => r.id === o.at) ? o.at : o.ranges[0].id, degree: DEGREE.some(x => x[0] === kept.degree) ? kept.degree : 'smooth', mod, wish: state.get('polish:' + mod, ''), rules: [], auto: o.at !== 'all' && !!kept.degree, lines: o.lines || [], rows: new Map(), links: null, last: {}, job: null, done: 0, all: 0, error: '', note: '' };
  d.innerHTML = `<header class="pane w-hd"><h2>${title(o)}</h2><span class="sp"></span><span class="seg po-h" hidden><button type="button" data-all="1">全部采用</button><button type="button" data-all="0">全部保留原文</button></span><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><div class="pane pb-side po-side"></div><div class="pane po-l"></div><footer class="pane w-ft"><progress hidden></progress><span class="note" role="status"></span><span class="sp"></span><button type="button" class="primary" data-ok disabled>采用修改</button></footer>`;
  const row = n => v.rows.get(n.closest('.po-r')?.dataset.key), again = r => { const n = [...d.querySelectorAll('.po-r')].find(x => x.dataset.key === r.key); if (n) { n.className = skin(v, r); morph(n, one(v, r)); } foot(v); };
  d.onclick = e => {
    if (e.target === d) return v.job ? null : leave(v).catch(fail); const b = e.target.closest('button'); if (!b || b.disabled) return; const s = b.dataset, run = f => Promise.resolve(f).catch(fail);
    if (b.closest('.po-side')) v.auto = false; if ('x' in s) run(leave(v)); else if (s.range) { v.at = s.range; paint(v); } else if ('rules' in s) run(rules(v, b)); else if ('rest' in s) run(start(v, rest(v))); else if (s.degree) { v.degree = s.degree; state.set('polish', { ...state.get('polish', {}), degree: v.degree }); paint(v); } else if ('model' in s) run(models(v, b)); else if ('start' in s) run(start(v)); else if ('stop' in s) stop(v); else if ('find' in s) run(find(v, true)); else if ('set' in s) settings(v); else if ('ok' in s) run(take(v));
    else if (s.all) { for (const r of v.rows.values()) r.take = s.all === '1'; paint(v); } else if (s.take) { const r = row(b); r.take = s.take === '1'; again(r); morph(d.querySelector('.po-side'), side(v)); } else if ('again' in s) run(start(v, [b.closest('.po-r').dataset.key]));
  };
  d.oninput = e => { const n = e.target; if ('wish' in n.dataset) wish(v, n.value); else if ('new' in n.dataset) { const r = row(n); Object.assign(r, { text: n.value, typed: true, take: true }); again(r); } };
  d.addEventListener('close', () => end(v)); d.oncancel = e => { e.preventDefault(); leave(v).catch(fail); }; d.addEventListener('keydown', e => e.stopPropagation()); document.body.append(d); d.showModal(); const h = d.querySelector('.deck-r>.w-hd h2'); if (h) { h.className = 'now'; h.textContent = o.name; }
  v.off = o.watch?.(D.debounce(() => { if (V === v) load(v).then(() => { if (V === v) paint(v); }).catch(fail); }, 160)); paint(v); recall(v).catch(() => {}); find(v).catch(e => { if (V === v) { v.links = []; v.error = window.STUDIO_TELL(e); paint(v); } });
}

/* ── 剧本 ── at：line 本句、option 一个选项、some 多选的几句连同所带的选项、all 整个事件；picked 为所选的编号 */
const A = () => window.STUDIO_DOC, called = (ids, name) => ids.map(id => id ? name(id) : '主角').join('、') || '旁白';
async function story(at = 'all', picked = []) {
  const a = A(), S = a.S, id_ = S.project?.id, out = window.STUDIO_DIALOGUE?.(), e = !out && S.doc.events?.[S.event], here = Number(S.selected), spot = key => { const [t, id] = key.split('|'); return (t === 'OptionCfg' ? S.doc?.options : S.doc?.talks)?.[id]; };
  /* 序号与剧本栏一致，不受搜索影响；选项跟在所属的一句后面。正文没有全部放在内存里，先读齐 */
  const lines = () => { const q = S.search; S.search = ''; try { return a.visibleIds(); } finally { S.search = q; } }, talkers = t => a.ids(t.roleIds).filter(id => id >= 0), load = async () => { const list = lines(); await a.Remote.ensure(S.doc.talks, list); return list; };
  const rows = async () => (await load()).flatMap((id, i) => { const t = S.doc.talks[id]; return [{ key: 'TalkCfg|' + id, no: i + 1, name: a.speaker(t), who: called(talkers(t), a.personName), text: t.content || '' }, ...a.Branches.choices(t).filter(o => S.doc.options[o]).map(o => ({ key: 'OptionCfg|' + o, of: id, no: 0, name: '选项', who: '选项', text: S.doc.options[o].content || '' }))]; });
  const all = await rows(); if (S.project?.id !== id_) return; const full = all.filter(r => r.text.trim()).map(r => r.key), chose = new Set(picked.map(Number)), some = at === 'some' ? all.filter(r => full.includes(r.key) && chose.has(Number(r.of ?? r.key.split('|')[1]))).map(r => r.key) : [], line = 'TalkCfg|' + here, one = 'OptionCfg|' + picked[0]; if (!full.length) return toast('暂无可以润色的文字。', 'note');
  const about = {}; for (const id of new Set(all.flatMap(r => r.key[0] === 'T' ? talkers(spot(r.key)) : []))) { const p = S.doc.persons?.[id]; if (id > 0 && p?.introduction) about[a.personName(id)] = String(p.introduction); }
  const when = e && D.events?.span ? D.events.span(D.events.when(e)) : '', title = out ? out.name || '未命名对话' : D.strip(e?.title) || '未命名事件', sum = (keys, k) => keys.filter(x => x[0] === k).length, choices = sum(full, 'O'), told = all.some(r => r.who === '旁白');
  if (at === 'option' && !full.includes(one)) return toast('该选项尚未填写文字。', 'note');
  open({ name: title, at, about, rows, lines: all, told, scene: `${out ? '事件外对话' : '事件'}“${title}”${when ? '，时间为' + when : ''}，主角处于${S.grade ? '中学' : '小学'}阶段。`,
    ranges: [at === 'option' ? { id: 'option', label: '本项', keys: [one] } : full.includes(line) && { id: 'line', label: '本句', keys: [line] }, some.length && { id: 'some', label: sum(some, 'T') ? `所选 ${sum(some, 'T')} 句` : '所选选项', note: sum(some, 'O') ? `${sum(some, 'O')} 个选项` : '', keys: some }, { id: 'all', label: out ? '整段对话' : '整个事件', note: `${sum(full, 'T')} 句${choices ? `，${choices} 个选项` : ''}`, keys: full }].filter(Boolean),
    read(key) { const row = S.project?.id === id_ ? spot(key) : undefined; if (!row) return undefined; try { return row.content || ''; } catch { return null; } },
    write: list => a.mutate('润色对话', () => { for (const [key, text] of list) spot(key).content = text; }),
    watch(fn) { const on = () => load().then(fn, fn); addEventListener('studio-story-change', on); return () => removeEventListener('studio-story-change', on); },
    lit: keys => glow(keys.flatMap(key => { const [t, id] = key.split('|'); return t === 'TalkCfg' ? [document.querySelector(`#talk-list .talk-card[data-id="${id}"]`)] : [...document.querySelectorAll(`#talk-list .branch-folder-title[data-folder-key$=":${id}"],[data-set="OptionCfg|${id}|content"]`)]; })) });
}
/* 刚改过的句子亮一下 */
function glow(nodes) { nodes.filter(Boolean).forEach((n, i) => { n.style.setProperty('--lit', Math.min(12, i) * 50 + 'ms'); n.classList.add('po-lit'); setTimeout(() => { n.classList.remove('po-lit'); n.style.removeProperty('--lit'); }, 2600); }); }

D.polish = { open, story, glow, called, compare };
})();
