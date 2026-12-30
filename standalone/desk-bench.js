/* 编辑台：左边选一条，中间改它，右边看效果和关联。每个功能页只写“列表显示什么、有哪些设置”，
   存盘、撤销、搜索、照着原版改、键盘操作都在这里统一做。 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, morph, menu, pop, ask, toast, fail, matches, strip, nameOf, dig, parts, calendar } = D, L = D.logic;
const defs = new Map();
D.page = (id, def) => { defs.set(id, { id, ...def, tabs: def.tabs || [{ id: 'main', ...def }] }); };
D.pageDef = id => defs.get(id);
const split = at => { const [t, id, ...rest] = String(at).split('|'); return [t, id, rest.join('|')]; };
const arr = v => Array.isArray(v) ? v : [];
/* 游戏把这些字段读成整数，写进小数时整条内容都读不出来。按字段在游戏里的类型取整 */
const whole = (s, t, path) => { const f = String(path).split('.')[0]; return /^(list<)*int>*$/.test((s.meta[t]?.fields || []).find?.(x => x.name === f)?.type || ''); };
/* 空着的选择框：可以编辑时写动作，例如“选择物品”；只供查看时写“无”。“不限”“与当前相同”这类说明照常显示 */
const blank = (text, ro) => ro && /^(选择|添加|点击)/.test(text) ? '无' : text;
/* 随内容增高的文本框。支持 field-sizing 的内核由样式处理，较旧的内核画完和输入时各量一次 */
const TALL = window.CSS?.supports?.('field-sizing', 'content') ? '' : '.ln textarea,.ta';   // 浏览器能随文字撑开的就不必测量
const plainNum = v => v === null || v === undefined || v === '' || Number.isNaN(Number(v)) ? '' : String(Math.round(Number(v) * 1e4) / 1e4);

const gradeRow = r => Array.isArray(r) && Number(r[0]) === 1 && Number(r[1]) === 12 && [0, 1, -1, 101].includes(Number(r[2]));
/* 条件里写的是哪几个年级；没写年级时返回 null */
function gradesOf(cond) { const r = arr(cond).find(gradeRow); if (!r) return null; const [, , k, a, b] = r.map(Number), set = []; for (let g = 0; g <= 12; g++) if (k === 0 ? g === a : k === 1 ? g >= a : k === -1 ? g <= a : g >= a && g <= b) set.push(g); return set; }
const gradeText = set => !set ? '' : !set.length ? '' : set.length === 13 ? '全程' : set.length === 1 ? calendar.grades[set[0]] : calendar.grades[set[0]] + ' 到 ' + calendar.grades[set.at(-1)];

/* ── 一项一行 ── 全部页面的表单都由这里排，样式是 desk-kit.css 的 .sr。
   sr(键, 名称, 内容, 其他)：名称在左侧固定的一栏，内容从同一条竖线开始；内容写成数组时，各项排在同一行。tip 收在名称的提示里，more 是名称后的小字，bad 是这一行还缺的内容，hot 是对应的字段。
   sr.in 把同一件事的几项排在一行，sr.top 是图片在名称位置的首行，sr.all 把各行合成一张表单，也接受 F 的字段；第一项可以是 { name: 名称栏的宽度, key, cls } */
const sr = D.sr = (key, name, html, { tip = '', cls = '', more = '', bad = [], hot = '' } = {}) => `<section class="sr-r${cls ? ' ' + cls : ''}" data-key="sr-${key}"${hot ? ` data-hot="${esc(hot)}"` : ''}>${L.tag(name, { tip, small: more })}<div class="sr-c">${Array.isArray(html) ? sr.in(...html) : html}${bad.map(t => `<p class="sr-bad">${ico('warn')}${esc(t)}</p>`).join('')}</div></section>`;
sr.in = (...items) => `<div class="sr-in">${items.flat(9).filter(Boolean).join('')}</div>`;
sr.top = (image, ...rows) => `<section class="sr-r it-top" data-key="sr-top">${image}<div class="sr-c">${rows.filter(Boolean).map(x => Array.isArray(x) ? sr.in(...x) : x).join('')}</div></section>`;
sr.all = (...rows) => { const o = rows[0] && typeof rows[0] === 'object' && !Array.isArray(rows[0]) ? rows.shift() : {}; return `<div class="sr${o.cls ? ' ' + o.cls : ''}"${o.key ? ` data-key="${esc(o.key)}"` : ''}${o.name ? ` style="--name:${o.name}px"` : ''}>${rows.flat(9).filter(Boolean).join('')}</div>`; };

/* ── 字段 ── 每个方法返回一段 HTML，读写都走 表|编号|字段 */
function form(P, table, id, ro) {
  const S = P.s, row = S.get(table, id) || {}, at = path => table + '|' + id + '|' + path, get = path => dig(row, parts(path)), off = ro ? 'disabled' : '';
  const wrap = (label, body, { note = '', cls = '', path = '', tip = '' } = {}) => `<div class="fd ${cls}" ${path ? `data-hot="${esc(at(path))}" data-key="${esc(path)}"` : ''}>${label ? L.tag(esc(label), { tip }) : ''}<div class="fd-c">${body}</div>${note ? `<p class="fd-n">${note}</p>` : ''}</div>`;
  const F = {
    row, at, get, ro, wrap,
    sec: (title, note = '', tools = '') => `<div class="sec">${esc(title)}${note ? `<small>${esc(note)}</small>` : ''}${tools}</div>`,
    group(...html) { const body = html.flat().filter(Boolean).join(''), k = body.match(/data-key="([^"]*)"/)?.[1]; return `<div class="fg" ${k ? `data-key="g-${k}"` : ''}>${body}</div>`; },
    text: (path, label, o = {}) => wrap(label, `<input data-set="${esc(at(path))}" data-kind="${o.kind || 'text'}" value="${esc(o.kind === 'nums' ? arr(get(path)).join('，') : D.first(get(path)) || (typeof get(path) === 'number' ? get(path) : ''))}" ${o.array ? 'data-array' : ''} placeholder="${esc(o.ph || '')}" ${o.max ? `maxlength="${o.max}"` : ''} ${off}>`, { ...o, path }),
    area: (path, label, o = {}) => wrap(label, `<textarea class="ta" style="--n:${o.rows || 3}" data-set="${esc(at(path))}" data-kind="text" ${o.array ? 'data-array' : ''} rows="${o.rows || 3}" placeholder="${esc(o.ph || '')}" ${o.max ? `maxlength="${o.max}"` : ''} ${off}>${esc(D.first(get(path)))}</textarea>`, { cls: 'wide', ...o, path }),
    num(path, label, o = {}) {
      const v = o.zero !== undefined && !Number(get(path)) ? o.zero : get(path), scale = (o.pct ? 100 : 1) * (o.neg ? -1 : 1), kind = o.neg ? 'neg' : o.pct ? 'pct' : 'num', shown = v === undefined || v === null ? '' : plainNum(Number(v) * scale + 0);
      if (o.slider) return wrap(label, `<span class="sl"><input type="range" min="${o.min ?? 0}" max="${o.max ?? 100}" step="${o.step || 1}" value="${shown || 0}" data-set="${esc(at(path))}" data-kind="${kind}" style="--at:${((shown || 0) - (o.min ?? 0)) / ((o.max ?? 100) - (o.min ?? 0)) * 100}%" ${off}><input class="nb-i" data-set="${esc(at(path))}" data-kind="${kind}" value="${shown}" inputmode="decimal" ${off}>${o.unit ? `<small>${esc(o.unit)}</small>` : ''}</span>`, { ...o, path });
      return wrap(label, `<span class="nb"><button type="button" tabindex="-1" data-do="nudge" data-at="${esc(at(path))}" data-by="${-(o.step || 1) / scale}" ${o.min !== undefined ? `data-${o.neg ? 'max' : 'min'}="${o.min / scale}"` : ''} ${off} aria-label="减少">${ico('minus')}</button><input class="nb-i" data-set="${esc(at(path))}" data-kind="${kind}" ${o.min !== undefined ? `data-${o.neg ? 'max' : 'min'}="${o.min / scale}"` : ''} ${o.max !== undefined ? `data-${o.neg ? 'min' : 'max'}="${o.max / scale}"` : ''} value="${shown}" placeholder="${esc(o.ph || '')}" inputmode="decimal" ${off}><button type="button" tabindex="-1" data-do="nudge" data-at="${esc(at(path))}" data-by="${(o.step || 1) / scale}" ${o.max !== undefined ? `data-${o.neg ? 'min' : 'max'}="${o.max / scale}"` : ''} ${off} aria-label="增加">${ico('plus')}</button>${o.unit ? `<small>${esc(o.unit)}</small>` : ''}</span>${o.after || ''}`, { ...o, path });
    },
    seg: (path, label, options, o = {}) => { const v = o.value !== undefined ? o.value : get(path); return wrap(label, `<span class="seg" role="group">${options.map(([k, l, tip]) => `<button type="button" data-do="${o.do || 'put'}" data-at="${esc(at(path))}" data-v="${esc(JSON.stringify(k))}" aria-pressed="${JSON.stringify(k) === JSON.stringify(v ?? (options.some(x => x[0] === null) ? null : o.def ?? 0))}" ${tip ? `data-tip="${esc(tip)}"` : ''} ${off}>${esc(l)}</button>`).join('')}</span>`, { ...o, path }); },
    drop(path, label, options, o = {}) { const v = o.value !== undefined ? o.value : get(path), hit = options.find(([k]) => JSON.stringify(k) === JSON.stringify(v ?? o.def)); P.drops.set(at(path), { options, ...o }); return wrap(label, `<button type="button" class="dp" data-do="drop" data-at="${esc(at(path))}" ${off}>${o.pic?.(v) || ''}<span>${esc(hit ? hit[1] : o.ph || strip(v) || '请选择')}</span>${ico('down')}</button>`, { ...o, path }); },
    toggle: (path, label, o = {}) => { const v = get(path), on = JSON.stringify(v) === JSON.stringify(o.on ?? 1); return `<label class="fd tg" data-hot="${esc(at(path))}" data-key="${esc(path)}"><input type="checkbox" data-set="${esc(at(path))}" data-kind="flag" data-on="${esc(JSON.stringify(o.on ?? 1))}" data-off="${esc(JSON.stringify(o.off ?? 0))}" ${on ? 'checked' : ''} ${label ? '' : `aria-label="${esc(o.name || o.note || '')}"`} ${off}><span>${label ? `<b${o.tip ? ` data-tip="${esc(o.tip)}"` : ''}>${esc(label)}${o.tip ? '<i class="fd-q">?</i>' : ''}</b>` : ''}${o.note ? `<small>${esc(o.note)}</small>` : ''}</span></label>`; },
    /* 选一条别处的内容 */
    pick(path, label, spec, o = {}) {
      const v = get(path), has = v !== undefined && v !== null && v !== '' && !(Number(v) === 0 && !o.zero), tables = spec.split(/\s*\/\s*/); S.need(...tables.filter(t => !['TalkCfg', 'OptionCfg'].includes(t)), ...(tables.includes('PersonAttrCfg') ? ['PersonStateCfg'] : [])); if (has && /TalkCfg|OptionCfg/.test(spec)) P.talkName(spec, v);
      P.drops.set(at(path), { spec, ...o });
      return wrap(label, `<span class="pk"><button type="button" class="pk-b" data-do="pick" data-at="${esc(at(path))}" ${off}>${has ? D.pic(S, spec, v, 'pk-pic') : ''}<span>${esc(has ? P.name(spec, v) : blank(o.empty || '点击选择', ro))}</span></button>${has && !ro && o.clear !== false ? `<button type="button" class="icon-button bare" data-do="unpick" data-at="${esc(at(path))}" aria-label="清除">${ico('x')}</button>` : ''}${has && !o.nojump ? `<button type="button" class="icon-button bare" data-do="jump" data-table="${esc(spec)}" data-id="${esc(v)}" data-tip="打开该内容" aria-label="打开">${ico('jump')}</button>` : ''}</span>`, { ...o, path });
    },
    /* 一段对话：没有时就地新写或选已有的，有时直接显示开头几句 */
    talk(path, label, o = {}) {
      const v = Number(get(path)) || 0; P.drops.set(at(path), { spec: 'TalkCfg', ...o }); if (!v) return wrap(label, ro ? `<span class="note">${esc(o.empty || '无')}</span>` : `<span class="row"><button type="button" data-do="talk-new" data-at="${esc(at(path))}">${ico('plus')}${esc(o.add || '新建对话')}</button><button type="button" class="quiet" data-do="pick" data-at="${esc(at(path))}">选择已有对话</button></span>`, { cls: 'wide', ...o, path });
      S.need('PersonCfg'); const k = D.peekTalk(S, v), rows = k.rows || []; return wrap(label, `<div class="dg"><div class="dg-b">${rows.slice(0, 5).map(r => `<p><b>${esc(r.who)}</b>${esc(r.text || '（无对话）')}</p>`).join('') || `<p class="note">${k.rows ? '对话已删除或尚未编写。' : '正在读取…'}</p>`}${rows.length > 5 ? '<p class="note">…</p>' : ''}</div><div class="dg-f"><button type="button" data-do="talk-open" data-id="${v}">${ro ? '查看对话' : '编辑对话'}${ico('jump')}</button>${ro ? '' : `<button type="button" class="quiet" data-do="pick" data-at="${esc(at(path))}">更换</button><button type="button" class="quiet" data-do="unpick" data-at="${esc(at(path))}">移除</button>`}</div></div>`, { cls: 'wide', ...o, path });
    },
    picks(path, label, spec, o = {}) {
      const list = arr(get(path)); S.need(...spec.split(/\s*\/\s*/).filter(t => !['TalkCfg', 'OptionCfg'].includes(t)), ...(spec.includes('PersonAttrCfg') ? ['PersonStateCfg'] : [])); P.drops.set(at(path), { spec, ...o });
      return wrap(label, `<span class="chips">${list.map((v, i) => `<span class="chip">${D.pic(S, spec, v, 'pk-pic')}${esc(P.name(spec, v))}${ro ? '' : `<button type="button" data-do="cut" data-at="${esc(at(path))}" data-i="${i}" aria-label="移除">${ico('x')}</button>`}</span>`).join('')}${ro ? list.length ? '' : `<span class="note">${esc(blank(o.empty || '无', ro))}</span>` : `<button type="button" class="chip add" data-do="picks" data-at="${esc(at(path))}">${ico('plus')}${esc(list.length ? '' : o.empty || '选择')}</button>`}</span>`, { ...o, path });
    },
    /* 几句话里随机说一句：回车加下一句 */
    lines: (path, label, o = {}) => { const list = arr(get(path)).length ? arr(get(path)) : ['']; return wrap(label, `<div class="ln">${list.map((t, i) => `<div class="ln-r" data-key="${i}">${o.who ? `<i>${esc(o.who)}</i>` : ''}<textarea rows="1" data-set="${esc(at(path + '.' + i))}" data-kind="text" data-line="${esc(at(path))}" data-i="${i}" placeholder="${esc(o.ph || '')}" ${off}>${esc(t)}</textarea>${!ro && list.length > 1 ? `<button type="button" class="icon-button bare" data-do="cut" data-at="${esc(at(path))}" data-i="${i}" aria-label="删除本句">${ico('x')}</button>` : ''}</div>`).join('')}${ro ? '' : `<button type="button" class="quiet ln-add" data-do="line" data-at="${esc(at(path))}">${ico('plus')}${esc(o.add || '添加一句')}</button>`}</div>`, { cls: 'wide', ...o, path }); },
    /* 图片：点图换图 */
    image(path, label, o = {}) { const v = D.first(get(path)); P.drops.set(at(path), { image: true, ...o }); return wrap(label, `<div class="im" style="--w:${o.w || 120}px;--h:${o.h || 120}px"><button type="button" class="im-b" data-do="image" data-at="${esc(at(path))}" ${off}>${v ? D.img([v], '', o.small !== false) : `<span>${ico('image')}${esc(blank(o.empty || '选择图片', ro))}</span>`}</button>${v && !ro ? `<button type="button" class="quiet" data-do="unimage" data-at="${esc(at(path))}">移除</button>` : ''}</div>`, { ...o, path }); },
    colour: (path, label, o = {}) => { const v = String(get(path) || '').replace(/^#?/, '#').slice(0, 7); return wrap(label, `<span class="cl"><input type="color" data-set="${esc(at(path))}" data-kind="colour" data-hash="${o.hash === false ? 0 : 1}" value="${/^#[\da-f]{6}$/i.test(v) ? v : '#ffffff'}" ${off}><input data-set="${esc(at(path))}" data-kind="text" value="${esc(get(path) || '')}" maxlength="9" ${off}></span>`, { ...o, path }); },
    cond: (path, label, o = {}) => L.field(S, 'cond', at(path), label, { rows: get(path), ro, ...o }),
    /* 一排年级按钮，其下是其余的条件；两行属于同一件事 */
    grades(path, label, o = {}) {
      const cond = arr(get(path)), set = gradesOf(cond), shown = cond.findIndex(gradeRow);
      return wrap(label, `<div class="gr">${calendar.grades.map((g, i) => `<button type="button" data-do="grade" data-at="${esc(at(path))}" data-g="${i}" class="${set?.includes(i) ? 'on' : ''}" ${off}>${g}</button>`).join('')}</div>`, { cls: 'wide', path, note: o.note || '', tip: ro ? '' : '单击选择单个年级，按住 Shift 并单击另一年级可选中连续区间' }) + (o.rest === false || ro && cond.length < (shown < 0 ? 1 : 2) ? '' : L.field(S, 'cond', at(path), o.rest || '其他条件', { rows: get(path), ro, skip: shown, empty: '无其他条件' }));
    },
    effect: (path, label, o = {}) => L.field(S, 'effect', at(path), label, { rows: get(path), ro, ...o }),
    /* 数组里每一项是一小行：[物品, 数量] 这种 */
    table(path, label, cols, o = {}) {
      const list = arr(get(path));
      return wrap(label, `<div class="tb">${list.length ? `<div class="tb-h">${cols.map(c => `<span style="flex:${c.flex || 1}">${esc(c.label || '')}</span>`).join('')}<span class="tb-x"></span></div>` : ''}${list.map((r, i) => `<div class="tb-r" data-key="${i}">${cols.map(c => `<span style="flex:${c.flex || 1}">${cellHTML(P, table, id, path + '.' + i + (c.i === undefined ? '' : '.' + c.i), c, ro)}</span>`).join('')}<span class="tb-x">${ro ? '' : `<button type="button" class="icon-button bare" data-do="cut" data-at="${esc(at(path))}" data-i="${i}" aria-label="删除">${ico('x')}</button>`}</span></div>`).join('') || `<p class="lg-none">${esc(o.empty || '暂无内容')}</p>`}${ro || o.max && list.length >= o.max ? '' : `<button type="button" class="tb-add" data-do="grow" data-at="${esc(at(path))}" data-row="${esc(JSON.stringify(o.blank ?? cols.map(c => c.def ?? 0)))}" ${cols[0].spec && o.pickFirst !== false ? `data-spec="${esc(cols[0].spec)}"` : ''}>${ico('plus')}${esc(o.add || '添加一行')}</button>`}</div>`, { cls: 'wide', ...o, path });
    },
    /* 一组可多选的标签，值存成编号数组 */
    marks: (path, label, options, o = {}) => { const list = arr(get(path)).map(Number); return wrap(label, `<span class="chips">${options.map(([v, l]) => `<button type="button" class="mk${list.includes(Number(v)) ? ' on' : ''}" data-do="mark" data-at="${esc(at(path))}" data-v="${esc(v)}" aria-pressed="${list.includes(Number(v))}" ${off}>${esc(l)}</button>`).join('')}</span>`, { cls: 'wide', ...o, path }); },
    /* 关闭时写固定值（通常是 -1），开启后才显示数值 */
    maybe(path, label, o = {}) { const none = o.none ?? -1, v = get(path), on = v !== undefined && v !== null && Number(v) !== none; return wrap(label, `<span class="mb"><button type="button" class="sw" role="switch" aria-checked="${on}" aria-label="${esc(label)}" data-do="maybe" data-at="${esc(at(path))}" data-v="${on ? none : o.def ?? 1}" ${off}></button>${on ? `<input class="nb-i" data-set="${esc(at(path))}" data-kind="num" data-min="${o.min ?? 0}" value="${plainNum(v)}" inputmode="decimal" ${off}>${o.unit ? `<small>${esc(o.unit)}</small>` : ''}` : `<small>${esc(o.no || '无')}</small>`}</span>`, { ...o, path }); },
    note: html => `<p class="fd-n solo">${html}</p>`,
    raw: html => html,
  };
  if (S.meta[table]) return F; return F;
}
/* 表格里的一格 */
function cellHTML(P, table, id, path, c, ro) {
  const S = P.s, a = table + '|' + id + '|' + path, v = S.value(table, id, path), off = ro ? 'disabled' : '';
  if (c.html) return c.html(S.get(table, id), P); if (c.spec) { P.drops.set(a, { spec: c.spec, ...c }); S.need(...c.spec.split(/\s*\/\s*/).filter(t => !['TalkCfg', 'OptionCfg'].includes(t)), ...(c.spec.includes('PersonAttrCfg') ? ['PersonStateCfg'] : [])); const has = v !== undefined && v !== null && !(Number(v) === 0 && !c.zero); return `<button type="button" class="pk-b" data-do="pick" data-at="${esc(a)}" ${off}>${has ? D.pic(S, c.spec, v, 'pk-pic') : ''}<span>${esc(has ? P.name(c.spec, v) : blank(c.empty || '选择', ro))}</span></button>`; }
  if (c.options) { P.drops.set(a, { options: c.options }); const hit = c.options.find(([k]) => JSON.stringify(k) === JSON.stringify(v)); return `<button type="button" class="dp" data-do="drop" data-at="${esc(a)}" ${off}><span>${esc(hit ? hit[1] : strip(v))}</span>${ico('down')}</button>`; }
  if (c.colour) return `<input type="color" data-set="${esc(a)}" data-kind="colour" data-hash="1" value="${esc(/^#[\da-f]{6}/i.test(v) ? v.slice(0, 7) : '#ffffff')}" ${off}>`;
  if (c.flag) return `<input type="checkbox" data-set="${esc(a)}" data-kind="flag" data-on="1" data-off="0" ${Number(v) ? 'checked' : ''} ${off}>`;
  const num = c.kind !== 'text'; return `<input class="${num ? 'nb-i' : ''}" data-set="${esc(a)}" data-kind="${c.pct ? 'pct' : num ? 'num' : 'text'}" value="${esc(num ? plainNum(Number(v ?? 0) * (c.pct ? 100 : 1)) : D.first(v) || '')}" ${c.array ? 'data-array' : ''} placeholder="${esc(c.ph || '')}" ${num ? 'inputmode="decimal"' : ''} ${c.min !== undefined ? `data-min="${c.min}"` : ''} ${c.max !== undefined ? `data-max="${c.max}"` : ''} ${off}>${c.unit ? `<small>${esc(c.unit)}</small>` : ''}`;
}
/* 写入列表的第几项。前面还空着时先补上空值，不留空洞，也不把列表写成别的形状 */
function put(s, t, id, path, v, opt) {
  const keys = parts(path), at = Number(keys.at(-1)); if (keys.length < 2 || !Number.isInteger(at)) return s.set(t, id, path, v, opt); const up = keys.slice(0, -1).join('.'), list = s.value(t, id, up); if (Array.isArray(list) ? list.length >= at : list !== undefined && list !== null) return s.set(t, id, path, v, opt);
  const next = Array.from({ length: at + 1 }, (_, i) => arr(list)[i] ?? (typeof v === 'string' ? '' : Array.isArray(v) ? [] : 0)); next[at] = v; return put(s, t, id, up, next, opt);
}
/* 整张小表直接当表格改：等级、门槛、概率这类 */
function grid(P, table, cols, { ids, ro = P.s.readOnly, add = '', make = null, remove = true, head = '', note = '', mark = null } = {}) {
  const S = P.s, list = ids || Object.keys(S.all(table)).sort((a, b) => a - b), peak = {}; for (const c of cols) if (c.bar) peak[c.k] = Math.max(1, ...list.map(i => Math.abs(Number(S.value(table, i, c.k)) || 0)));
  return `<div class="gd">${head ? `<div class="sec">${esc(head)}</div>` : ''}${note ? `<p class="fd-n solo">${note}</p>` : ''}<div class="gd-t" role="table"><div class="gd-h" role="row">${cols.map(c => `<span style="flex:${c.flex || 1}" ${c.tip ? `data-tip="${esc(c.tip)}"` : ''}>${esc(c.label)}</span>`).join('')}<span class="tb-x"></span></div>${list.map(id => { const mine = S.mine(table, id), base = S.native(table, id); return `<div class="gd-r${mine && base ? ' edited' : ''}${mark?.(S.get(table, id), id) ? ' on' : ''}" role="row" data-key="${id}">${cols.map(c => `<span style="flex:${c.flex || 1}${c.bar ? `;--bar:${Math.abs(Number(S.value(table, id, c.k)) || 0) / peak[c.k] * 100}%` : ''}" class="${c.bar ? 'bar' : ''}">${c.show ? c.show(S.get(table, id), id, P) : cellHTML(P, table, id, c.k, c, ro)}</span>`).join('')}<span class="tb-x">${ro || !mine || !remove && !add && !base ? '' : `<button type="button" class="icon-button bare" data-do="gdcut" data-table="${table}" data-id="${id}" data-tip="${base ? '恢复原版' : '删除'}" aria-label="${base ? '恢复原版' : '删除'}">${ico(base ? 'undo' : 'x')}</button>`}</span></div>`; }).join('')}</div>${add && !ro ? `<button type="button" class="tb-add" data-do="gdadd" data-table="${table}">${ico('plus')}${esc(add)}</button>` : ''}</div>`;
}

/* ── 日历条 ── 61 个回合一条，拖出起止 */
function strip60(P, { at, from, to, marks = [], ro, labels = true, single = false } = {}) {
  let out = ''; for (let r = 1; r <= 61; r++) { const on = r >= from && r <= to; out += `<i data-r="${r}" class="${on ? 'on' : ''}${marks.includes(r) ? ' mk' : ''}${r === 27 || r === 45 ? ' cut' : ''}" data-tip="第 ${r} 回合 · ${calendar.full(r)}"></i>`; }
  return `<div class="cal${ro ? ' ro' : ''}" ${at ? `data-cal="${esc(at)}"` : ''} ${single ? 'data-single' : ''}><div class="cal-b">${out}</div>${labels ? `<div class="cal-l"><span style="flex:26">小学 2001–2007</span><span style="flex:18">初中 2007–2010</span><span style="flex:17">高中 2010–2013</span></div>` : ''}</div>`;
}

/* 上方出现或收起提示时，标题栏和内容区按名字对应，正在输入的框不会被换掉 */
const inBar = (html, mark) => mark && html ? html.replace('</header>', () => mark + '</header>') : html, keyed = html => html.replace(/<header class="b-hd">/, '<header class="b-hd" data-key="b-hd">').replace(/<div class="b-bd">/, '<div class="b-bd" data-key="b-bd">');

/* ── 长列表 ── 每一项是一段 HTML（可以是现算的函数）。眼前的几项当场画好，其余趁两帧之间的空闲一批批补上，不停住画面；内容没变的项一概不碰。
   items：[[键, HTML]]；first(i) 指出哪几项要当场画；rank(i) 小的先补；halt 在没画完就被收走时调用 */
const poured = new WeakMap(), mould = document.createElement('template');
function pour(box, items, { first = () => true, rank = null, halt = () => {} } = {}) {
  let st = poured.get(box); if (!st) poured.set(box, st = { have: new Map(), turn: 0 }); const turn = ++st.turn, { have } = st, keys = items.map(x => x[0]), want = new Set(keys);
  for (const [k, x] of have) if (!want.has(k) || x.el.parentNode !== box) { x.el.remove(); have.delete(k); }
  const known = new Set([...have.values()].map(x => x.el)); for (const n of [...box.childNodes]) if (!known.has(n) && !n.classList?.contains('ev-drop')) n.remove();
  let prev = null; for (const k of keys) { const el = have.get(k)?.el; if (!el) continue; const at = prev ? prev.nextElementSibling : box.firstElementChild; if (at !== el) { if (box.moveBefore && el.isConnected) box.moveBefore(el, at); else box.insertBefore(el, at); } prev = el; }   // 先后变了的才挪
  const make = i => {
    const [k, html] = items[i], text = typeof html === 'function' ? html() : html, x = have.get(k); if (x?.text === text) return; mould.innerHTML = text; const b = mould.content.firstElementChild; mould.innerHTML = '';
    if (x) { for (const { name, value } of [...b.attributes]) if (x.el.getAttribute(name) !== value) x.el.setAttribute(name, value); for (const { name } of [...x.el.attributes]) if (!b.hasAttribute(name) && !name.startsWith('data-live')) x.el.removeAttribute(name); morph(x.el, b.innerHTML); x.text = text; return; }
    let next = null; for (let j = i + 1; j < keys.length && !next; j++) next = have.get(keys[j])?.el; box.insertBefore(b, next || null); have.set(k, { el: b, text });
  };
  const rest = []; items.forEach((_, i) => { if (first(i)) make(i); else rest.push(i); }); if (rank) { const at = new Map(rest.map(i => [i, rank(i)])); rest.sort((a, b) => at.get(a) - at.get(b)); } let n = 0; const soon = f => window.requestIdleCallback ? requestIdleCallback(f, { timeout: 200 }) : setTimeout(f, 24);
  const step = spare => { if (st.turn !== turn) return; if (!box.isConnected) return halt(); const until = performance.now() + Math.max(2, Math.min(6, spare?.timeRemaining?.() ?? 5)); do make(rest[n++]); while (n < rest.length && performance.now() < until); if (n < rest.length) soon(step); }; if (rest.length) soon(step);
}
D.pour = pour;

/* ── 一页 ── */
class Page {
  constructor(def, host, ctx) {
    this.def0 = def; this.host = host; this.ctx = ctx; this.ui = { tab: def.tabs[0].id, source: {}, q: '', sel: {}, group: {} }; this.drops = new Map(); this.html = {}; this.names = {}; this.root = document.createElement('div'); this.root.className = 'bench'; host.replaceChildren(this.root); this.bind(); def.bind?.(this);
  }
  get def() { return this.def0.tabs.find(t => t.id === this.ui.tab) || this.def0.tabs[0]; }
  get table() { return this.def.table; }
  get id() { return this.ui.sel[this.ui.tab] ?? null; }
  set id(v) { const to = v === null || v === undefined ? null : String(v); if (to !== this.id) this.let(); this.ui.sel[this.ui.tab] = to; }
  /* 换到别的条目前，先把正在填写的框交出去。框会留给下一条使用，晚一步就会把字写到下一条里 */
  let() { const n = document.activeElement; if (n?.dataset?.set && this.root?.contains(n)) n.blur(); }
  get readOnly() { return this.s.readOnly; }
  /* 第一次读取时显示等待；再次读取时原来的内容留着，读完就地更新 */
  async load() {
    const again = !!this.s; if (!again) this.root.innerHTML = '<div class="b-wait"><i class="spinner"></i></div>';
    const [store] = await Promise.all([this.def0.store ? this.def0.store(this.ctx) : D.Store.open(this.ctx.project, this.def0.tables, this.def0.refs || []), L.ready(), window.STUDIO_IDS?.ensure(this.ctx.project.id)]);
    if (this.dead) return; const old = this.s; this.s = store; store.where = () => ({ page: this.def0.id, tab: this.ui.tab, sel: this.id }); if (this.def0.before && !store.readOnly) D.save.chore(this.def0.id, () => this.def0.before(this)); store.onChange = quiet => { if (this.s !== store) return; this.paint(); if (!quiet) this.state(); else this.state(); };
    if (old) store.talkNames = old.talkNames; for (const t of this.def0.tabs) if (t.table && !this.exists(t, this.ui.sel[t.id])) this.ui.sel[t.id] = this.firstOf(t);
    await this.def0.load?.(this); if (this.dead) return; this.seen = store.revision; if (again) this.paint(); else { this.html = {}; this.root.innerHTML = ''; await this.begin(); if (this.dead) return; } this.state(); if (store.warnings.length) toast(store.warnings.slice(0, 3).join('\n'), 'note');
  }
  /* 离开时整页收着，不再重画；回来时先原样露出，内容变过才更新 */
  /* gently：还在后面准备、没有露面时，要重画的分几帧画，返回画完的时刻 */
  sleep(on, gently = false) {
    if (on) { this.asleep = { now: this.s?.now }; return; } const was = this.asleep; this.asleep = null; if (this.dead || !this.s) return; const same = this.s.w === D.Work.of(this.ctx.project.id);
    for (const t of this.def0.tabs) if (t.table && !this.exists(t, this.ui.sel[t.id])) this.ui.sel[t.id] = this.firstOf(t);
    const after = () => { if (this.dead || this.asleep) return; this.state(); if (this.thread?.isConnected) this.trace(); if (!same || this.seen !== this.s.revision) this.load().catch(fail); };
    if (!was || was.stale || was.now !== this.s.now) { if (gently) return this.begin().then(after); this.draw(); } after();
  }
  exists(t, id) { return id !== null && id !== undefined && !!this.s.get(t.table, id); }
  fixed(t = this.def) { return t.fixed ?? !!this.s.meta[t.table]?.fixed; }
  showTab(id) { if (!this.def0.tabs.some(t => t.id === id) || this.ui.tab === id) return; if (!this.s) { this.ui.tab = id; return; } acts.tab(this, { dataset: { tab: id } }); }
  /* 模组里有就先看自己的，没有就摆一条原版的当样子 */
  firstOf(t) { const mine = this.rowsOf(t, 'mine')[0]?.[0]; if (mine !== undefined) { this.ui.source[t.id] = 'mine'; return mine; } this.ui.source[t.id] = this.fixed(t) ? 'all' : 'mine'; return this.fixed(t) ? this.rowsOf(t, 'all')[0]?.[0] ?? null : null; }
  source(t = this.def) { return this.ui.source[t.id] || (this.fixed(t) ? 'all' : 'mine'); }
  rowsOf(t, source) {
    const s = this.s, rows = source === 'mine' ? s.local(t.table) : source === 'native' ? s.orig[t.table] : s.all(t.table), list = t.list || {};
    const hidden = s.meta[t.table]?.hidden; let out = Object.entries(rows || {}).filter(([id, r]) => r && !hidden?.has(id) && (!list.filter || list.filter(r, this))); const sort = list.sort || ((a, b) => Number(a.id) - Number(b.id)); return out.sort((a, b) => sort(a[1], b[1], this));
  }
  rowsAll() { const list = this.def.list, keep = list.filter; list.filter = null; try { return this.rowsOf(this.def, this.source() === 'changed' ? 'mine' : this.source()).map(x => x[1]); } finally { list.filter = keep; } }
  title(r, t = this.def) { return strip(t.list?.name ? t.list.name(r, this) : nameOf(r)) || '未命名'; }
  /* 没有填写的编号在游戏里等于 0 */
  name(spec, id) { id ??= 0; for (const t of String(spec).split(/\s*\/\s*/)) { const r = this.s.ref(t, id); if (r) return D.titleOf(t, r, this.s, id) || D.tableLabel(t) + ' ' + id; } if (/TalkCfg|OptionCfg/.test(spec)) return this.s.talkNames[spec + id] || '#' + id; return Number(id) === 0 ? spec === 'PersonCfg' ? '主角' : '未选择' : this.s.wait.size ? '…' : '已删除的内容' + (/^-?[\d.]+$/.test(id) ? ' ' + id : ''); }
  talkName(spec, id) { if (spec + id in this.s.talkNames) return; const s = this.s; s.talkNames[spec + id] = '…'; D.api('bench-talks?' + new URLSearchParams({ projectId: s.project.id, kind: spec === 'OptionCfg' ? 'option' : 'talk', ids: id })).then(r => { const x = r.rows[0]; s.talkNames[spec + id] = x ? (x.who ? x.who + '：' : '') + (x.text || '空白对话').slice(0, 40) : '已删除的对话 ' + id; s.onChange(true); }).catch(() => {}); }
  form(table, id, ro) { return form(this, table, id, ro ?? (this.readOnly || !this.editable(table, id))); }
  editable(table, id) { return !this.readOnly && (this.s.mine(table, id) || (table === this.table ? this.fixed() : !!this.s.meta[table]?.fixed) || this.def.open === true); }
  grid(table, cols, o) { return grid(this, table, cols, o); }
  strip(o) { return strip60(this, o); }
  brief(kind, rows, max) { return L.brief(this.s, kind, rows, max); }
  /* ── 画 ── */
  paint() { if (this.asleep) { this.asleep.stale = true; return; } if (this.dead || this.queued || !this.s) return; this.queued = true; const go = () => { if (!this.queued) return; this.queued = false; if (!this.dead) this.asleep ? this.asleep.stale = true : this.draw(); }; requestAnimationFrame(go); setTimeout(go, 60); }
  region(name, html, cls) { let n = this.root.querySelector(':scope > .' + name); if (html === null) { n?.remove(); this.html[name] = null; return null; } if (!n) { n = document.createElement(name === 'b-tabs' ? 'nav' : 'section'); n.className = name + (cls ? ' ' + cls : ''); const order = ['b-tabs', 'b-list', 'b-main', 'b-side'], after = order.slice(order.indexOf(name) + 1).map(c => this.root.querySelector(':scope > .' + c)).find(Boolean); this.root.insertBefore(n, after || null); this.html[name] = undefined; } if (this.html[name] !== html) { this.html[name] = html; morph(n, html); } return n; }
  /* 第一次画：页面还在后面排版，没有露面。慢的电脑上每个区域各占一帧，画完才切换过来，眼前的旧页面一直不卡 */
  async begin() { this.draw(true); while (this.rest?.length && !this.dead) { await new Promise(done => { const late = setTimeout(done, 40); requestAnimationFrame(() => { clearTimeout(late); done(); }); }); this.rest?.shift()?.(); } this.rest = null; }
  draw(first = false) {
    const t = this.def, s = this.s; this.drops.clear(); this.fills = {}; this.drawn = performance.now(); this.rest = null;
    const list = t.list === false ? null : t.tree ? t.tree(this) : this.listHTML(t), row = t.table && this.id !== null ? s.get(t.table, this.id) : null;
    const F = row ? this.form(t.table, this.id) : null, main = t.board?.(this, row) ?? (t.edit ? row || !t.table || t.list === false ? this.mainHTML(t, row, F) : this.emptyHTML(t) : ''), side = t.side && (row || t.list === false) ? t.side(this, row, F) : null;
    this.root.dataset.cols = (list === null ? '' : 'l') + 'm' + (side ? 's' : ''); this.root.dataset.page = this.def0.id; const fk = this.def0.id, fl = list !== null && main !== '' && D.fold.is(fk + '.list'), fs = !!side && D.fold.is(fk + '.side'); if (fl || fs) this.root.dataset.folded = (fl ? 'l' : '') + (fs ? 's' : ''); else delete this.root.dataset.folded; this.sides = { l: list !== null && main !== '', r: !!side }; if (t.wideList) this.root.dataset.wide = '1'; else delete this.root.dataset.wide;
    const steps = [() => { this.region('b-tabs', this.def0.tabs.length > 1 ? this.def0.tabs.map(x => { const n = x.count === false ? 0 : x.table && !this.fixed(x) ? x.list?.filter ? this.countOf(x, 'mine') : Object.keys(s.local(x.table)).length : 0; return `<button type="button" data-do="tab" data-tab="${x.id}" aria-pressed="${x.id === t.id}">${esc(x.label)}${n ? `<small class="num">${n}</small>` : ''}</button>`; }).join('') : t.strip?.(this) ?? null);
    this.region('b-list', list && main !== '' ? list + D.fold.button(fk + '.list', '列表', 'l') : list, 'w'); this.pour('b-list'); }, () => { this.region('b-main', main && this.problem() + keyed(main), 'w'); this.pour('b-main'); for (const n of this.root.querySelectorAll('input[type=range]')) D.paintRange(n); }, () => { this.region('b-side', side && side + D.fold.button(fk + '.side', t.sideName || '预览', 'r'), 'w'); }, () => {
    this.edges(fl, fs); for (const [c, k] of [['b-list', 'list'], ['b-side', 'side']]) { const n = this.root.querySelector(':scope > .' + c); if (n) n.dataset.pane = fk + '.' + k; }
    if (side) for (const n of this.root.querySelectorAll('.b-side input[type=range]')) D.paintRange(n); for (const n of TALL ? this.root.querySelectorAll(TALL) : []) grow(n);   // 侧栏定下后，文本框才有最终的宽度
    if (list !== null && main) this.link(); else this.thread?.remove();
    if (this.scrollTo) { this.root.querySelector('.li.on')?.scrollIntoView({ block: 'nearest' }); this.scrollTo = false; } t.after?.(this, row); }];
    if (first && performance.now() - this.drawn > 2) this.rest = steps; else for (const step of steps) step();
  }
  /* 很长的列表不写进那一整段 HTML，由画它的地方记在 fills 里：{ at: 容器, items, first } */
  pour(name) { const f = this.fills?.[name], box = f && this.root.querySelector(':scope > .' + name + ' ' + f.at); if (!box) return; f.before?.(); pour(box, f.items, { first: f.first, rank: f.rank, halt: () => { if (this.asleep) this.asleep.stale = true; } }); }
  /* 收起的一侧在边上留一条竖排的名字 */
  edges(fl, fs) { const t = this.def; for (const [k, on, at, name] of [['list', fl, 'l', this.def0.tabs.length > 1 && t.label || '列表'], ['side', fs, 'r', t.sideName || '预览']]) { let n = this.root.querySelector(':scope > .fold-t.at-' + at); if (!on) n?.remove(); else if (!n) { n = document.createElement('div'); n.innerHTML = D.fold.tab(this.def0.id + '.' + k, name, at); n = n.firstChild; at === 'l' ? this.root.prepend(n) : this.root.append(n); } } }
  /* 收起或展开侧栏：内容没有变，只换排法 */
  refold() {
    if (!this.sides || this.rest?.length || this.asleep) return this.paint(); const k = this.def0.id, l = this.sides.l && D.fold.is(k + '.list'), r = this.sides.r && D.fold.is(k + '.side');
    if (l || r) this.root.dataset.folded = (l ? 'l' : '') + (r ? 's' : ''); else delete this.root.dataset.folded; this.edges(l, r); if (this.fills?.['b-main']?.reflow) this.draw(); else if (this.sides.l) this.link();   // 剧情线图每行放几个随宽度变
  }
  /* 从选中的那一行牵一根线到编辑窗。列表滚动时跟着走，行滚出去就收起来 */
  link() {
    const n = this.thread ||= Object.assign(document.createElement('i'), { className: 'b-link' }), box = this.root.querySelector('.li-box'); if (!n.isConnected) this.root.append(n);
    if (box && !box.dataset.liveLink) { box.dataset.liveLink = '1'; const go = () => this.trace(); box.addEventListener('scroll', go, { passive: true }); if (window.ResizeObserver) new ResizeObserver(go).observe(box); }
    this.trace();
  }
  /* 列表里没露过面的行按估计的高度占位，露面后才有实际高度，选中行的位置还会再变几次；回到这一页时滚动位置也是稍后才放回。所以一直量到停稳为止。
     换了一行时线滑过去，同一行挪动时直接跟上 */
  trace() {
    this.calm = 0; if (this.tracing) return; const step = () => {
      const n = this.thread, box = this.root.querySelector('.li-box'); this.tracing = 0; if (this.dead || !n?.isConnected) return; const on = box?.querySelector('.li.on'), r = this.root.getBoundingClientRect(), b = box?.getBoundingClientRect(), o = on?.getBoundingClientRect(), y = o ? o.top + o.height / 2 : 0, seen = !!on && y > b.top + 6 && y < b.bottom - 6, to = seen ? `translate(${Math.round(b.left + box.clientWidth - r.left)}px,${Math.round(y - r.top)}px)` : '', k = this.ui.tab + '|' + this.id;
      if (k !== this.tied) { this.glide = this.tied === undefined ? 0 : performance.now() + 340; this.tied = k; }
      if (to !== this.aimed) { this.aimed = to; this.calm = 0; n.style.transition = performance.now() < this.glide ? '' : 'opacity .16s'; if (seen) n.style.transform = to; n.style.opacity = seen ? '' : 0; } else this.calm++;
      if (this.calm < 8) this.tracing = requestAnimationFrame(step);
    }; this.tracing = requestAnimationFrame(step);
  }
  /* 列表带筛选时的条数，数据没变就不重算 */
  countOf(t, k) { const s = this.s, key = t.id + t.table + k, now = k === 'mine' ? s.local(t.table) : s.orig[t.table], c = (this.sizes ||= {})[key]; if (c && c.now === now) return c.n; const n = Object.values(now || {}).filter(r => r && t.list.filter(r, this)).length; this.sizes[key] = { now, n }; return n; }
  listHTML(t) {
    const L0 = t.list || {}, s = this.s, src = this.source(t), fixed = this.fixed(t), q = this.ui.q, nMine = Object.keys(s.local(t.table)).filter(k => !s.meta[t.table]?.hidden?.has(k)).length;
    let rows = this.rowsOf(t, src === 'changed' ? 'mine' : src); if (q) rows = rows.filter(([id, r]) => matches(q, this.title(r, t), strip(L0.note?.(r, this) || ''), id));
    const size = k => k === 'native' && !s.orig[t.table] || !L0.filter ? (k === 'mine' ? nMine : s.nativeCount(t.table)) : this.countOf(t, k), limit = this.ui.limit || 300, tabs = t.mineOnly ? [] : fixed ? [['all', '全部', L0.filter ? Object.values(s.all(t.table)).filter(r => L0.filter(r, this)).length : Object.keys(s.all(t.table)).length], ['changed', '已修改', L0.filter ? size('mine') : nMine]] : s.project.originalMode ? [] : [['mine', '本模组', size('mine')], ['native', '原版', size('native')]];
    let group = null, html = ''; const cat = L0.group ? new Map() : null; if (cat) for (const [id, r] of rows) { const k = L0.group(r, this) || '其他'; if (!cat.has(k)) cat.set(k, []); cat.get(k).push([id, r]); }
    const line = ([id, r]) => { const note = strip(L0.note?.(r, this) || ''), pic = L0.pic?.(r, this) ?? '', mine = s.mine(t.table, id), over = mine && s.native(t.table, id); return `<button type="button" class="li${id === this.id ? ' on' : ''}" data-row="${esc(id)}" data-key="${esc(id)}" ${id === this.id ? 'aria-current="true"' : ''}>${pic}<span class="li-t"><strong>${esc(this.title(r, t))}</strong>${note ? `<small>${esc(note)}</small>` : ''}</span>${L0.badge?.(r, this) || ''}${over ? '<em class="tag hot">已修改</em>' : ''}</button>`; };
    let count = 0; if (cat) for (const [k, set] of cat) { if (count >= limit) break; html += `<div class="li-g">${esc(k)}<small class="num">${set.length}</small></div>`; for (const x of set) { if (count++ >= limit) break; html += line(x); } } else html = rows.slice(0, limit).map(line).join('');
    if (rows.length > limit) html += `<button type="button" class="quiet li-more" data-do="more">显示更多，共 ${rows.length} 条</button>`;
    if (!rows.length) html = q ? `<p class="li-none">未找到“${esc(q)}”</p>` : src === 'mine' || src === 'changed' ? `<p class="li-none">${fixed ? '尚未修改原版内容' : esc(L0.empty || '本模组暂无' + (L0.unit || '内容'))}</p>` : '<p class="li-none">原版无此类内容</p>';
    return `<header class="b-lh">${tabs.length ? `<span class="seg">${tabs.map(([v, l, n]) => `<button type="button" data-do="source" data-v="${v}" aria-pressed="${v === src}">${l}<small class="num">${n}</small></button>`).join('')}</span>` : `<h2>${esc(t.label || '')}</h2>`}<span class="sp"></span>${L0.add && !this.readOnly && !this.s.w.unreadable.has(t.table) ? `<button type="button" class="primary b-add" data-do="add" aria-label="${esc(L0.add)}">${ico('plus')}${esc(L0.add)}</button>` : ''}</header><label class="b-find">${ico('search')}<input type="search" data-find placeholder="搜索${esc(L0.unit || '')}" value="${esc(q)}" aria-label="搜索"></label>${L0.tools?.(this) || ''}<div class="li-box" data-list>${html}</div>`;
  }
  mainHTML(t, row, F) {
    if (t.list === false || !t.table) return inBar(t.edit(this, row, F), this.lackHTML());
    const s = this.s, id = this.id, mine = s.mine(t.table, id), base = s.native(t.table, id), fixed = this.fixed(t), nameKey = t.nameKey === undefined ? ['name', 'title'].find(k => k in row) : t.nameKey, showId = window.StudentAgeRecordLabels?.visible;
    const head = t.head ? t.head(this, row, F) : `${t.icon ? t.icon(row, this) : ''}${nameKey ? `<input class="b-name" data-set="${esc(F.at(nameKey))}" data-kind="text" ${Array.isArray(row[nameKey]) ? 'data-array' : ''} value="${esc(D.first(row[nameKey]))}" placeholder="${esc(t.namePh || '输入名称')}" aria-label="名称" ${F.ro ? 'disabled' : ''}>` : `<h2 class="b-name">${esc(this.title(row, t))}</h2>`}`;
    const bar = `<header class="b-hd">${head}<span class="sp"></span>${this.lackHTML()}${showId && !t.noId ? t.fixedId || this.readOnly || fixed || !mine || base ? `<span class="tag num" data-tip="编号">${esc(id)}</span>` : `<button type="button" class="tag num" data-do="rename-id" data-tip="编号，点击修改">${esc(id)}</button>` : ''}${mine && base ? '<span class="tag hot">修改自原版</span>' : ''}<button type="button" class="icon-button bare" data-do="record-menu" aria-label="更多操作" aria-haspopup="menu">${ico('more')}</button></header>`;
    const native = !mine && base && !this.readOnly && !fixed && !s.project.originalMode && t.open !== true ? `<div class="b-native"><span>原版内容仅供查看。</span>${t.nodup ? '' : '<button type="button" class="primary" data-do="dup">复制为新条目</button>'}<button type="button" ${t.nodup ? 'class="primary"' : ''} data-do="adopt" data-tip="保存后覆盖游戏中的原版内容">修改原版</button></div>` : '';
    return bar + native + `<div class="b-bd">${t.edit(this, row, F)}</div>`;
  }
  emptyHTML(t) { const L0 = t.list || {}, n = L0.filter ? this.countOf(t, 'native') : Object.keys(this.s.orig[t.table] || {}).length; return `<div class="empty b-empty">${ico(t.glyph || 'plus')}<h3>${esc(t.emptyTitle || '暂无' + (L0.unit || '内容'))}</h3><p>${esc(t.about || this.def0.about || '')}</p><div class="row">${L0.add && !this.readOnly && !this.s.w.unreadable.has(t.table) ? `<button type="button" class="primary" data-do="add">${ico('plus')}${esc(L0.add)}</button>` : ''}${n && !this.fixed(t) ? `<button type="button" data-do="source" data-v="native">查看原版的 ${n} 条</button>` : ''}${this.readOnly ? '' : t.emptyTools?.(this) || ''}</div>${this.lackHTML()}</div>`; }
  /* ── 操作 ── */
  select(id, scroll = true) { const other = String(id) !== String(this.id); if (other) D.commit(); this.id = id; this.scrollTo = scroll; this.draw(); const b = this.root.querySelector('.b-bd'); if (b && other) b.scrollTop = 0; window.STUDIO_NAV?.changed(); const r = this.s.get(this.table, id); if (r && this.s.mine(this.table, id)) window.DeskShell?.remember({ k: this.table + ':' + id, p: this.ctx.project.id, table: this.table, id: String(id), name: this.title(r), page: this.def0.id, at: Date.now() }); }
  /* 文件读不出来时不能往里添加：内容写不进去，添加后也无法修改 */
  sound() { if (this.s.w.unreadable.has(this.table)) throw Error('该配置文件存在格式错误，修复后才能编辑。'); }
  async add(hint = {}) { if (!this.s?.w) return; this.sound(); const t = this.def, s = this.s, mark = s.past.at(-1), made = await (t.list.make ? t.list.make(this, hint) : {}); if (!made) return; const { id: want, ...row } = made; const id = s.edit('新增' + (t.list.unit || ''), () => { const k = s.add(t.table, row, want ?? s.newId(t.table)); t.list.added?.(this, k); return k; }); this.bundle(mark); this.ui.source[t.id] = this.fixed(t) ? 'all' : 'mine'; this.ui.q = ''; this.select(id); requestAnimationFrame(() => this.start()); }
  /* 新建后直接输入：先是名称；没有名称的页面是表单里第一个能填的框，再没有就停在第一个控件上，按回车不会再建一条 */
  start() {
    const main = this.root.querySelector('.b-main'), free = s => [...main?.querySelectorAll(s) || []].find(n => !n.disabled && n.offsetParent), n = free('input.b-name') || free('.b-bd :is(textarea,input:not([type=range],[type=checkbox],[type=color],[type=file],[type=search]))') || free('.b-bd :is(button,input,select)'); if (!n) return; n.focus(); if (n.matches('input')) n.select(); else if (n.matches('textarea')) n.setSelectionRange(n.value.length, n.value.length);   // 正文里可能带着 {0} 这样的占位，接在后面写
  }
  /* 新建时连带建出的内容（职业的三段故事等）与新条目算同一步，撤销一次全部退回 */
  bundle(mark) { const past = this.s.past, at = mark ? past.indexOf(mark) + 1 : 0; if (mark && !at || past.length - at < 2) return; const set = past.splice(at), e = set.at(-1), rows = []; for (const [t, k, a, b] of set.flatMap(x => x.rows)) { const old = rows.find(r => r[0] === t && r[1] === k); old ? old[3] = b : rows.push([t, k, a, b]); } e.rows = rows; past.push(e); this.state(); }
  dup() { const t = this.def, s = this.s, row = s.get(t.table, this.id); if (!row) return; this.sound(); const id = s.edit('复制', () => { const copy = structuredClone(row); delete copy.id; const k = s.add(t.table, copy, t.list?.copyId ? t.list.copyId(this, row) : s.newId(t.table)); t.list?.copied?.(this, k, row); return k; }); if (!this.fixed(t)) this.ui.source[t.id] = 'mine'; this.select(id); toast('已复制为新条目，可直接编辑。'); }
  async drop(ids = [this.id]) {
    if (this.def.dropRow) return this.readOnly || !this.s.mine(this.table, this.id) ? null : this.def.dropRow(this, ids);
    const t = this.def, s = this.s, mine = ids.filter(i => s.mine(t.table, i)); if (!mine.length) return; const restore = mine.every(i => s.native(t.table, i));
    if (!restore && !this.def.noUsageCheck) { try { const u = (await D.api('bench-usages?' + new URLSearchParams({ projectId: s.project.id, table: t.table, id: mine[0] }))).usages.filter(x => !t.list?.along?.(this, mine).includes(`${x.table}|${x.id}`)); if (u.length && !await ask({ title: '该内容正在被引用', html: `<ul class="use">${u.slice(0, 6).map(x => `<li>${esc((D.useName(x) || '') + (x.field ? ' · ' + x.field : ''))}</li>`).join('')}${u.length > 6 ? `<li>另有 ${u.length - 6} 处</li>` : ''}</ul>`, text: '删除后相关引用将失效。', yes: '仍然删除', danger: true })) return; } catch { /* 查不到引用时按普通删除处理 */ } }
    const order = this.rowsOf(t, this.source(t)).map(x => x[0]), at = order.indexOf(String(mine[0])), next = order.slice(at + 1).find(x => !mine.includes(x)) ?? order.slice(0, Math.max(0, at)).reverse().find(x => !mine.includes(x));
    s.edit(restore ? '恢复原版' : '删除' + (t.list?.unit || ''), () => { const gone = mine.map(i => s.get(t.table, i)); s.remove(t.table, mine); t.list?.removed?.(this, mine, gone); }); if (!restore || !s.get(t.table, this.ui.sel[t.id])) this.ui.sel[t.id] = next ?? null; this.draw(); toast(restore ? '已恢复为原版。' : '已删除，可撤销。');
  }
  state() { const s = this.s; if (s) this.ctx.onState({ revision: s.revision, busy: false, readOnly: s.readOnly, canUndo: s.past.length > 0, canRedo: s.future.length > 0 }); }
  back(e) { if (!e) return; const at = e.where; if (at?.page === this.def0.id && this.def0.tabs.some(t => t.id === at.tab)) { this.ui.tab = at.tab; if (this.def.table && at.sel !== null && this.s.get(this.def.table, at.sel)) this.id = at.sel; } const t = this.def; if (t.table && !this.exists(t, this.id)) this.id = this.firstOf(t); this.scrollTo = true; this.draw(); }
  undo() { const e = this.s.undo(); this.back(e); if (e) toast('已撤销：' + e.label); }
  redo() { const e = this.s.redo(); this.back(e); if (e) toast('已重做：' + e.label); }
  save() { return D.save.run(); }
  /* 跟着别的字段自动填写的内容：并进引起它的那一步，撤销时一起退回，也不影响重做 */
  follow(t, id, values) {
    const s = this.s, before = s.now[t]?.[id]; if (this.dead || s.readOnly || !before) return; const same = (a, b) => JSON.stringify(a) === JSON.stringify(b); if (Object.entries(values).every(([k, v]) => same(before[k], v))) return;
    const row = s.past.at(-1)?.rows.find(r => r[0] === t && r[1] === String(id)); s.edit(null, null, () => { for (const [k, v] of Object.entries(values)) s.set(t, id, k, v); }); if (row && row[3] && same(row[3], before)) row[3] = s.now[t][id];
  }
  /* 会影响游戏的问题只提示，不妨碍保存。配置文件读不出来时在上方写明 */
  problem() {
    const broken = [...this.s.w.unreadable].filter(t => this.s.tables?.includes(t)); if (broken.length) return `<div class="alert b-bad" data-key="b-bad">${ico('warn')}<div>“${esc(broken.map(t => D.tableLabel(t)).join('”“'))}”的配置文件存在格式错误，修复前仅供查看。</div><button type="button" data-do="fix-file" data-table="${broken[0]}">查看文件</button></div>`; return ''; }
  /* ── 未完成的内容 ── 标题栏里的一枚标记，点名还没写完的条目，点击前往。标题栏高度固定，标记出现与收起都不挪动表单。
     正在填写的这一条不算，正在输入时不更新，原版内容不检查。
     各页写 flaw(内容, P)：返回缺少的部分，或 [缺少的部分, 字段, 界面状态]；整页的问题写 check(P)：返回一句话，或 { name, say, tab, table, id, path, ui } */
  lacks() {
    const t = this.def, out = []; if (this.readOnly || !this.s || this.source() === 'native') return out; const add = x => { for (const v of [x].flat()) if (v) out.push(typeof v === 'string' ? { say: v } : v); };
    try {
      if (t.flaw) for (const [id, r] of this.rowsOf(t, 'mine')) { if (id === this.id) continue; const [say, path, ui] = [t.flaw(r, this)].flat(); if (say) add({ name: this.called(r, t), say, id, path, ui }); }
      for (const f of new Set([this.def0.check, t.check])) if (f) add(f.call(t, this));
    } catch (e) { console.error(e); } return out;
  }
  called(r, t = this.def) { const n = this.title(r, t), u = t.list?.unit || '内容'; return n === '未命名' ? n + '的' + u : `${u}“${n.length > 15 ? n.slice(0, 14) + '…' : n}”`; }
  lackHTML() {
    if (!this.writing?.isConnected || !this.lack) { this.writing = null; this.lack = this.lacks(); } const [x, ...more] = this.lack; if (!x) return '';
    const text = more.length ? x.name ? `${x.name}等 ${more.length + 1} 项未完成` : `${more.length + 1} 项待修改` : (x.name || '') + x.say, body = ico('warn') + `<span>${esc(text)}</span>`, to = more.length || x.id !== undefined || x.tab; return to ? `<button type="button" class="b-lack" data-key="b-lack" data-do="lack" data-tip="${esc(text)}" ${more.length ? 'aria-haspopup="menu"' : ''}>${body}${ico(more.length ? 'down' : 'jump')}</button>` : `<span class="b-lack" data-key="b-lack" data-tip="${esc(text)}">${body}</span>`;
  }
  /* 前往未完成的条目，停在缺少的那一项上 */
  lead(x) {
    if (x.tab && x.tab !== this.ui.tab) acts.tab(this, { dataset: { tab: x.tab } }); if (x.ui) Object.assign(this.ui, x.ui); const t = this.def; if (this.source(t) === 'native') this.ui.source[t.id] = 'mine';
    if (x.id !== undefined && t.table && t.list !== false) { this.ui.q = ''; this.select(String(x.id)); } else this.draw(); if (x.path) this.focusField(`${x.table || t.table}|${x.id}|${x.path}`);
  }
  focusField(at) { const s = CSS.escape(at), n = this.root.querySelector(`.b-main [data-hot="${s}"]`) || this.root.querySelector(`[data-hot="${s}"],[data-set="${s}"]`); if (!n) return; n.scrollIntoView({ block: 'center', behavior: 'smooth' }); n.classList.add('flash'); setTimeout(() => n.classList.remove('flash'), 1200); (n.matches('input,textarea') ? n : n.querySelector('input,textarea,button'))?.focus({ preventScroll: true }); }

  /* ── 事件 ── 全部挂在根上 */
  bind() {
    const root = this.root, P = this;
    root.addEventListener('click', e => {
      const b = e.target.closest('[data-do],[data-row]'); if (!b || b.disabled || !root.contains(b)) return; if (b.dataset.row !== undefined && !b.dataset.do) { if (b.dataset.row !== P.id) P.select(b.dataset.row, false); return; }
      const name = b.dataset.do, act = P.def.acts?.[name] || P.def0.acts?.[name] || L.acts[name] || acts[name]; if (!act) return; try { Promise.resolve(act(P, b, e)).catch(fail); } catch (error) { fail(error); }
    });
    root.addEventListener('contextmenu', e => { const r = e.target.closest('.li'); if (!r) return; e.preventDefault(); if (r.dataset.row !== P.id) P.select(r.dataset.row, false); acts['record-menu'](P, { x: e.clientX, y: e.clientY }); });
    const read = (el, final) => {
      const kind = el.dataset.kind || 'text', [t, id, path] = split(el.dataset.set); let v; if (!P.s?.get(t, id)) return;
      if (kind === 'num' || kind === 'pct' || kind === 'neg') { const raw = el.value.trim().replace('−', '-').replace('＋', '+').replace(/[,，]/g, ''), n = Number(raw === '' ? NaN : raw); if (!Number.isFinite(n)) { if (final && raw === '') v = 0; else { if (final) el.setAttribute('aria-invalid', 'true'); return; } } else v = kind === 'pct' ? Math.round(n * 1e4) / 1e6 : kind === 'neg' ? 0 - Math.abs(n) : n; if (final) { if (el.dataset.min !== undefined) v = Math.max(Number(el.dataset.min), v); if (el.dataset.max !== undefined) v = Math.min(Number(el.dataset.max), v); } if (whole(P.s, t, path)) v = Math.round(v); el.removeAttribute('aria-invalid'); }
      else if (kind === 'flag') v = JSON.parse(el.checked ? el.dataset.on : el.dataset.off); else if (kind === 'nums') { const list = el.value.split(/[,，\s]+/).filter(Boolean).map(Number); if (list.some(n => !Number.isFinite(n))) { el.setAttribute('aria-invalid', 'true'); return; } el.removeAttribute('aria-invalid'); v = whole(P.s, t, path) ? list.map(Math.round) : list; }
      else if (kind === 'colour') v = el.dataset.hash === '1' ? el.value : el.value.slice(1); else v = el.value;
      if (el.hasAttribute('data-array')) { const old = P.s.value(t, id, path); v = Array.isArray(old) ? [v, ...old.slice(1)] : [v]; }
      const hook = P.def.on?.[path] || P.def0.on?.[path]; try { P.s.edit('修改', t + '|' + id + '|' + path, () => { put(P.s, t, id, path, v); hook?.(P, id, v, t); }); } catch (error) { fail(error); }
    };
    root.addEventListener('input', e => { const el = e.target; if (el.dataset?.ui) { P.ui[el.dataset.ui] = el.type === 'range' || el.type === 'number' ? Number(el.value) : el.value; if (el.type === 'range') D.paintRange(el); P.paint(); return; } if (el.hasAttribute?.('data-find')) { if (!D.composing.has(el)) { P.ui.q = el.value.trim(); P.ui.limit = 0; P.paint(); } return; } if (TALL && el.matches?.(TALL)) grow(el); if (el.dataset?.set && !['checkbox', 'range', 'color'].includes(el.type)) P.writing = el; if (el.dataset?.set && !D.composing.has(el) && el.type !== 'checkbox') read(el, false); });
    root.addEventListener('compositionend', e => { setTimeout(() => { if (e.target.hasAttribute?.('data-find')) { P.ui.q = e.target.value.trim(); P.paint(); } else if (e.target.dataset?.set) read(e.target, false); }); });
    root.addEventListener('change', e => { if (e.target.dataset?.set) { P.writing = null; read(e.target, true); if (e.target.type !== 'range') P.paint(); } });
    root.addEventListener('toggle', e => { const k = e.target.dataset?.uiOpen; if (k) P.ui[k] = e.target.open; }, true);   // 展开着的一栏，重画后仍然展开
    root.addEventListener('focusout', e => { if (e.target.dataset?.set) { P.writing = null; const p = P.s?.past.at(-1); if (p) p.key = null; P.paint(); } });
    root.addEventListener('pointerover', e => { const h = e.target.closest?.('[data-hot]')?.dataset.hot; if (h === P.hot) return; root.querySelectorAll('[data-hot].hot').forEach(n => n.classList.remove('hot')); P.hot = h; if (h) root.querySelectorAll(`[data-hot="${CSS.escape(h)}"]`).forEach(n => n.classList.add('hot')); });
    root.addEventListener('keydown', e => {
      const el = e.target; if (e.isComposing) return;
      if (el.dataset?.line && e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); const [t, id, path] = split(el.dataset.line), i = Number(el.dataset.i); P.s.list(t, id, path, l => { if (!l.length) l.push(el.value); l.splice(i + 1, 0, ''); }); requestAnimationFrame(() => requestAnimationFrame(() => root.querySelector(`[data-line="${CSS.escape(el.dataset.line)}"][data-i="${i + 1}"]`)?.focus())); return; }
      if (el.dataset?.line && e.key === 'Backspace' && !el.value) { const [t, id, path] = split(el.dataset.line), i = Number(el.dataset.i), l = arr(P.s.value(t, id, path)); if (l.length > 1) { e.preventDefault(); P.s.list(t, id, path, x => x.splice(i, 1)); requestAnimationFrame(() => requestAnimationFrame(() => root.querySelector(`[data-line="${CSS.escape(el.dataset.line)}"][data-i="${Math.max(0, i - 1)}"]`)?.focus())); } return; }
      if (el.matches?.('input.nb-i,input.tk-n') && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) { e.preventDefault(); const step = (e.shiftKey ? 10 : 1) * (e.key === 'ArrowUp' ? 1 : -1), n = Number(el.value.replace('−', '-')) || 0; el.value = String(Math.round((n + step) * 1e4) / 1e4); read(el, true); return; }
      if (el.matches?.('input[data-set]:not([type=range])') && e.key === 'Enter') { e.preventDefault(); el.blur(); return; }
      const box = el.closest?.('.li-box') || el.hasAttribute?.('data-find'); if (box && ['ArrowUp', 'ArrowDown'].includes(e.key)) { e.preventDefault(); const list = [...root.querySelectorAll('.li')], i = list.findIndex(n => n.classList.contains('on')), n = list[Math.max(0, Math.min(list.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))]; if (n) { P.select(n.dataset.row); if (!el.hasAttribute('data-find')) root.querySelector('.li.on')?.focus({ preventScroll: true }); } }
    });
    /* 日历条：按住拖出一段 */
    root.addEventListener('pointerdown', e => {
      const c = e.target.closest('.cal[data-cal]:not(.ro)'), cell = e.target.closest('i[data-r]'); if (!c || !cell) return; e.preventDefault(); const key = c.dataset.cal, start = Number(cell.dataset.r), hook = P.def.cal?.[key] || P.def0.cal?.[key.split('|').at(-1)] || P.def0.cal?.[key]; if (!hook) return; const box = c.querySelector('.cal-b').getBoundingClientRect(); let last = 0;
      const move = ev => { const r = Math.max(1, Math.min(61, Math.ceil((ev.clientX - box.left) / box.width * 61))); if (r === last) return; last = r; const a = c.hasAttribute('data-single') ? r : Math.min(start, r), b = c.hasAttribute('data-single') ? r : Math.max(start, r); try { P.s.edit('调整时间', 'cal' + key, () => hook(P, a, b, key)); } catch (x) { fail(x); } P.paint(); };
      const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); }; addEventListener('pointermove', move); addEventListener('pointerup', up); move(e);
    });
  }
  destroy() { this.dead = true; this.root.remove(); }
}
/* 随文字撑开。测量时要先收起，滚动位置可能被带偏，量完放回 */
function grow(n) { if (!TALL && getComputedStyle(n).fieldSizing === 'content') return; const box = n.closest('.b-bd'), at = box?.scrollTop; n.style.height = 'auto'; n.style.height = Math.max(34, n.scrollHeight) + 'px'; if (box && box.scrollTop !== at) box.scrollTop = at; }

/* ── 通用动作 ── */
const acts = {
  'fix-file': (P, b) => window.STUDIO_JSON_EDITOR.open(b.dataset.table + '.json'),
  lack(P, b) { const list = P.lack || []; if (list.length < 2) return list[0] && P.lead(list[0]); return menu(b, list.slice(0, 80).map(x => ({ label: (x.name || x.say) + (x.name && x.id !== undefined && list.some(y => y !== x && y.name === x.name) ? ' ' + x.id : ''), note: x.name ? x.say : '', disabled: x.id === undefined && !x.tab, run: () => P.lead(x) })), { cls: 'dp-menu' }); },
  ui(P, b) { P.ui[b.dataset.k] = JSON.parse(b.dataset.v); P.draw(); },
  mark(P, b) { const [t, id, path] = split(b.dataset.at), v = Number(b.dataset.v), hook = P.def.on?.[path] || P.def0.on?.[path]; P.s.edit('修改', () => { P.s.list(t, id, path, l => { const i = l.map(Number).indexOf(v); i < 0 ? l.push(v) : l.splice(i, 1); }); hook?.(P, id, P.s.value(t, id, path), t); }); },
  maybe(P, b) { const [t, id, path] = split(b.dataset.at); put(P.s, t, id, path, Number(b.dataset.v), { key: null }); },
  grade(P, b, e) { const [t, id, path] = split(b.dataset.at), g = Number(b.dataset.g), cond = arr(P.s.value(t, id, path)), set = gradesOf(cond) || []; let a = g, z = g; if (e.shiftKey && set.length) { a = Math.min(g, set[0]); z = Math.max(g, set.at(-1)); if (g > set[0] && g < set.at(-1)) z = g; } else if (set.length === 1 && set[0] === g) return; put(P.s, t, id, path, [a === z ? [1, 12, 0, a] : [1, 12, 101, a, z], ...cond.filter(x => !gradeRow(x))], { key: null, label: '修改年级' }); },
  tab(P, b) { P.let(); D.commit(); P.ui.tab = b.dataset.tab; P.ui.q = ''; P.ui.limit = 0; if (P.def.table && !P.exists(P.def, P.id)) P.id = P.firstOf(P.def); P.draw(); P.scrollTo = true; window.STUDIO_NAV?.changed(); },
  async source(P, b) { D.commit(); const to = b.dataset.v; if (to !== 'mine' && P.def0.originals) await P.def0.originals(P); P.ui.source[P.def.id] = to; P.ui.limit = 0; const rows = P.rowsOf(P.def, b.dataset.v === 'changed' ? 'mine' : b.dataset.v); if (!rows.some(([id]) => id === P.id)) P.id = rows[0]?.[0] ?? null; P.draw(); },
  more(P) { P.ui.limit = (P.ui.limit || 300) + 400; P.draw(); },
  add: P => P.add(), dup: P => P.dup(), remove: P => P.drop(),
  adopt(P) { P.sound(); const t = P.def, id = P.id, row = P.s.get(t.table, id); P.s.edit('修改原版', () => P.s.add(t.table, structuredClone(row), id)); P.ui.source[t.id] = 'mine'; P.select(id); toast('已加入本模组。保存后，游戏内将加载修改后的版本。'); },
  nudge(P, b) { const [t, id, path] = split(b.dataset.at); let v = Math.round(((Number(P.s.value(t, id, path)) || 0) + Number(b.dataset.by)) * 1e6) / 1e6; if (b.dataset.min !== undefined) v = Math.max(Number(b.dataset.min), v); if (b.dataset.max !== undefined) v = Math.min(Number(b.dataset.max), v); if (whole(P.s, t, path)) v = Math.round(v); const hook = P.def.on?.[path] || P.def0.on?.[path]; P.s.edit('修改', 'nudge' + b.dataset.at, () => { put(P.s, t, id, path, v); hook?.(P, id, v, t); }); },
  put(P, b) { const [t, id, path] = split(b.dataset.at), v = JSON.parse(b.dataset.v), hook = P.def.on?.[path] || P.def0.on?.[path]; P.s.edit('修改', () => { put(P.s, t, id, path, v, { key: null }); hook?.(P, id, v, t); }); },
  async drop(P, b) { const o = P.drops.get(b.dataset.at), [t, id, path] = split(b.dataset.at), now = JSON.stringify(P.s.value(t, id, path) ?? o.def); const it = await menu(b, o.options.map(([v, l, note]) => l === '-' ? '-' : { label: l, note, on: JSON.stringify(v) === now, v }), { width: Math.max(180, b.offsetWidth), cls: 'dp-menu' }); if (it) { const hook = o.set || P.def.on?.[path] || P.def0.on?.[path]; P.s.edit('修改', () => { if (!o.set) put(P.s, t, id, path, it.v, { key: null }); hook?.(P, id, it.v, t); }); } },
  async pick(P, b) { const o = P.drops.get(b.dataset.at), [t, id, path] = split(b.dataset.at), v = await D.pickRecord(P.s, o.spec, { title: o.title, value: P.s.value(t, id, path), filter: o.filter, allowZero: o.zero, extra: o.extra }); if (v === null || v === undefined) return; const hook = o.set || P.def.on?.[path] || P.def0.on?.[path]; P.s.edit('选择', () => { put(P.s, t, id, path, v, { key: null }); hook?.(P, id, v, t); }); },
  unpick(P, b) { const o = P.drops.get(b.dataset.at), [t, id, path] = split(b.dataset.at), hook = P.def.on?.[path] || P.def0.on?.[path], one = o?.spec === 'TalkCfg' && /^(.+)\.(\d+)$/.exec(path); P.s.edit('清除', () => {
    // 位置各有含义（男女主角、开场与结果），移除一段时留 0 占位；全部移除后写成空列表，只剩 0 时游戏仍当作有对话。shift：剩下的一段两位主角共用
    if (one) { const list = arr(P.s.value(t, id, one[1])), n = Number(one[2]), rest = o.shift ? list.filter((_, i) => i !== n) : list.map((v, i) => i === n ? 0 : v); P.s.set(t, id, one[1], rest.some(Boolean) ? rest : [], { key: null }); }
    else put(P.s, t, id, path, o?.none ?? 0, { key: null }); hook?.(P, id, o?.none ?? 0, t); }); },
  async picks(P, b) { const o = P.drops.get(b.dataset.at), [t, id, path] = split(b.dataset.at), v = await D.pickRecord(P.s, o.spec, { title: o.title, value: arr(P.s.value(t, id, path)), many: true, max: o.max, filter: o.filter }); if (v) { const hook = P.def.on?.[path] || P.def0.on?.[path]; P.s.edit('选择', () => { put(P.s, t, id, path, v, { key: null }); hook?.(P, id, v, t); }); } },
  cut(P, b) { const [t, id, path] = split(b.dataset.at), hook = P.def.on?.[path] || P.def0.on?.[path]; P.s.edit('移除', () => { P.s.list(t, id, path, l => l.splice(Number(b.dataset.i), 1)); hook?.(P, id, P.s.value(t, id, path), t); }); },
  async grow(P, b) { const [t, id, path] = split(b.dataset.at), row = JSON.parse(b.dataset.row); if (b.dataset.spec) { const v = await D.pickRecord(P.s, b.dataset.spec); if (v === null || v === undefined) return; if (Array.isArray(row)) row[0] = v; else if (typeof row === 'number') { P.s.list(t, id, path, l => l.push(v)); return; } else row[Object.keys(row)[0]] = v; } const hook = P.def.on?.[path] || P.def0.on?.[path]; P.s.edit('添加一行', () => { P.s.list(t, id, path, l => l.push(row)); hook?.(P, id, P.s.value(t, id, path), t); }); },
  async 'talk-new'(P, b) { const o = P.drops.get(b.dataset.at) || {}, [t, id, path] = split(b.dataset.at), v = await D.writeTalk(P.s, { title: o.newTitle || o.add || '新建对话', name: typeof o.name === 'function' ? o.name(P) : o.name, who: typeof o.who === 'function' ? o.who(P) : o.who, favor: typeof o.favor === 'function' ? o.favor(P) : o.favor }); if (!v) return; P.s.edit('新建对话', () => { put(P.s, t, id, path, v, { key: null }); (P.def.on?.[path] || P.def0.on?.[path])?.(P, id, v, t); }); },
  'talk-open'(P, b) { return window.DeskShell.openRecord('TalkCfg', b.dataset.id); },
  line(P, b) { const [t, id, path] = split(b.dataset.at); P.s.list(t, id, path, l => { if (!l.length) l.push(''); l.push(''); }); requestAnimationFrame(() => requestAnimationFrame(() => [...P.root.querySelectorAll(`[data-line="${CSS.escape(b.dataset.at)}"]`)].at(-1)?.focus())); },
  gdcut(P, b) { P.s.remove(b.dataset.table, b.dataset.id); },
  gdadd(P, b) { const t = b.dataset.table, make = P.def.grow?.[t] || P.def0.grow?.[t]; if (make) P.s.edit('添加一行', () => { const r = make(P); P.s.add(t, r, r.id); }); },
  jump(P, b) { const spec = b.dataset.table.split(/\s*\/\s*/), t = spec.find(x => P.s.ref(x, b.dataset.id)) || spec[0]; return window.DeskShell.openRecord(t, b.dataset.id, P.name(b.dataset.table, b.dataset.id)); },
  async image(P, b) { const o = P.drops.get(b.dataset.at) || {}, [t, id, path] = split(b.dataset.at); const v = await D.pickImage(P.s, { ...o, value: D.first(P.s.value(t, id, path)), onRevision: r => { P.s.revision = r; } }); if (v) { const old = P.s.value(t, id, path); put(P.s, t, id, path, Array.isArray(old) || o.array ? [v] : v, { key: null, label: '更换图片' }); } },
  unimage(P, b) { const [t, id, path] = split(b.dataset.at), old = P.s.value(t, id, path); put(P.s, t, id, path, Array.isArray(old) ? [] : '', { key: null, label: '移除图片' }); },
  'record-menu'(P, at) {
    const t = P.def, s = P.s, id = P.id, mine = s.mine(t.table, id), base = s.native(t.table, id), ro = P.readOnly, fixed = P.fixed(t);
    menu(at, [ro || fixed || t.nodup || t.list?.add === undefined && !t.list?.copyId ? null : { label: '复制条目', icon: 'copy', run: () => P.dup() }, !ro && !mine && base && !fixed ? { label: '修改原版条目', icon: 'edit', run: () => acts.adopt(P) } : null, t.noId ? null : { label: '引用位置', icon: 'link', run: () => usages(P, at) }, ...(t.menu?.(P) || []), t.noId ? null : { label: '复制编号', icon: 'code', note: id, run: () => navigator.clipboard.writeText(String(id)).then(() => toast('已复制编号 ' + id)) }, !t.noId && !t.fixedId && !ro && mine && !base && !fixed ? { label: '修改编号', icon: 'edit', run: () => acts['rename-id'](P) } : null, '-', !ro && mine ? { label: base ? '恢复原版' : '删除', icon: base ? 'undo' : 'trash', danger: true, run: () => P.drop() } : null].filter((x, i, a) => x && !(x === '-' && !a[i + 1])), {});
  },
  async 'rename-id'(P) {
    const t = P.def, s = P.s, id = P.id; if (P.readOnly || !s.mine(t.table, id) || s.native(t.table, id)) return;
    const v = await ask({ title: '修改编号', text: '本模组中引用此编号的内容同步更新，未保存的修改一并保存。内容发布后修改编号，玩家旧存档中的记录将无法匹配。', input: { value: id, max: 10 }, yes: '修改' }); if (v === false) return; const n = Number(String(v).trim());
    if (!Number.isInteger(n) || n < 1 || n > 2147483647) throw Error('编号须为 1 至 2147483647 之间的整数。'); if (String(n) === id) return; if (P.def0.rename) { if (await P.def0.rename(P, n)) toast('编号已修改为 ' + n + '。'); return; }
    const taken = s.get(t.table, n), mine = s.mine(t.table, n); if (taken && !await ask({ title: '编号已被使用', text: `编号 ${n} 属于${mine ? '本模组' : '原版'}内容“${P.name(t.table, n)}”。${mine ? '继续后，两者互换编号。' : '继续后，游戏以本条目覆盖原版内容。'}`, yes: '继续' })) return;
    await window.STUDIO_IDS.rename(t.table, id, n); P.select(String(n)); toast(mine ? `已与原 ${n} 号内容互换编号。` : '编号已修改为 ' + n + '。');
  },
};
async function usages(P, at) {
  const s = P.s, t = P.def; let u; try { u = (await D.api('bench-usages?' + new URLSearchParams({ projectId: s.project.id, table: t.table, id: P.id }))).usages; } catch (e) { return fail(e); }
  const anchor = at instanceof Element && at.isConnected ? at : P.root.querySelector('.b-hd [data-do=record-menu]') || P.root;
  pop(anchor, `<div class="use-pop"><h3>引用位置</h3>${u.length ? u.slice(0, 60).map((x, i) => `<button type="button" data-u="${i}" ${x.table ? '' : 'disabled'}><strong>${esc(D.useName(x))}</strong><small>${esc([D.tableLabel(x.table) === x.table ? '' : D.tableLabel(x.table), x.field].filter(Boolean).join(' · '))}</small></button>`).join('') : '<p class="note">本模组中暂无其他内容引用此项。</p>'}</div>`, { width: 320, setup(n, close) { n.onclick = e => { const b = e.target.closest('[data-u]'); if (!b) return; const x = u[Number(b.dataset.u)]; close(); window.DeskShell.openRecord(x.table, x.id, x.label); }; } });
}
/* 统一成宿主认得的接口 */
D.createPage = (def, host, ctx) => {
  const P = new Page(def, host, ctx);
  return { page: P, load: () => P.load(), sleep: (on, gently) => P.sleep(on, gently), destroy: () => P.destroy(), dirty: () => !!P.s?.dirty, snapshot: () => '', save: () => P.save(), discard: () => P.s?.discard(), undo: () => P.undo(), redo: () => P.redo(), remove: () => P.def.list === false ? null : P.drop(), focusSearch: () => P.root.querySelector('[data-find]')?.focus(),
    select(table, id) { const t = def.owner?.(P, table, id) || def.tabs.find(x => x.table === table); if (!t) return false; P.ui.tab = t.id; if (def.owner && t.sel) id = t.sel; if (!P.s.get(t.table, id)) return false; P.ui.source[t.id] = P.fixed(t) ? 'all' : P.s.mine(t.table, id) ? 'mine' : 'native'; P.ui.q = ''; P.select(String(id)); return true; },
    navigation: { capture: () => ({ ui: structuredClone(P.ui), scroll: D.roll.of(P.root.querySelector('.b-bd')) }), restore(v) { if (!v?.ui) return; Object.assign(P.ui, structuredClone(v.ui)); if (P.def.table && !P.exists(P.def, P.id)) P.id = P.firstOf(P.def); P.scrollTo = true; P.draw(); const b = P.root.querySelector('.b-bd'); if (b) b.scrollTop = v.scroll || 0; } },
    jsonRead: name => P.s && name in P.s.now ? structuredClone(P.s.now[name]) : null, jsonWrite(name, rows) { if (!P.s || !(name in P.s.now)) return false; P.s.edit('编辑 JSON', 'json', () => { P.s.now = { ...P.s.now, [name]: structuredClone(rows) }; }); if (P.def.table && !P.exists(P.def, P.id)) P.id = P.firstOf(P.def); P.draw(); return true; }, jsonSaved(name, rows, revision) { if (!P.s) return; P.s.revision = revision; if (name in P.s.now) { P.s.w.settle({ [name]: rows }, { [name]: structuredClone(rows) }, revision); P.s.checked = null; P.draw(); } P.state(); },
    get primary() { return { table: P.def.table, id: P.id }; } };
};
/* 不带列表的一块编辑区：剧情页右侧这种 */
D.panel = (root, def, store) => {
  const P = Object.create(Page.prototype); Object.assign(P, { def0: { id: def.id || 'panel', tabs: [def], ...def }, host: root, root, ui: { tab: undefined, sel: {}, source: {}, group: {} }, drops: new Map(), html: {}, names: {}, ctx: { project: store.project, onState() {} }, s: store });
  P.draw = () => { if (!P.s) return; P.drops.clear(); const html = def.html(P); if (html !== P.last) { P.last = html; morph(root, html); } for (const n of root.querySelectorAll('input[type=range]')) D.paintRange(n); for (const n of TALL ? root.querySelectorAll(TALL) : []) grow(n); def.after?.(P); };
  P.bind(); def.bind?.(P); return P;
};
addEventListener('desk-fold', () => { const P = window.DeskHost?.page; if (P?.root?.isConnected && P.s && !P.dead && P.draw) P.refold ? P.refold() : P.draw(); });
D.bench = { form, grid, acts, split, plainNum, grow, gradeRow, gradesOf, gradeText };
})();
