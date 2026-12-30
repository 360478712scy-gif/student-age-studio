/* 条件开关、全局文本、全部配置 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip, toast, fail, api } = D, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [];
const warn = (t, soft) => `<div class="alert${soft ? ' soft' : ''}">${ico('warn')}<div>${t}</div></div>`, side = (t, html, tools = '') => `<header class="b-hd"><h2>${t}</h2>${tools}</header><div class="b-bd">${html}</div>`;

/* ══ 条件开关 ══ 每个存档一份的开/关记录。名字存在模组的 StudentAgeStudio/switch-names.json */
const TG = 'ToggleCfg', SN = 'SwitchNoteCfg';
const uses = (P, id) => P.switches?.[id] || [], swName = (P, id) => D.titleOf(TG, P.s.get(TG, id), P.s, id);
/* 只有这些条件会在对应事情发生时触发检查（游戏调用 UpdateConditionData 时给出的代码，逐字比较），其余条件写进来也不会自动开启 */
const AUTO = new Set('1,12 3,1 3,2 3,3 4,100 4,300 5,8 5,10 6,9 6,22 6,23 7,0 7,7 7,8 7,10 7,310 10,1 10,-3 10,3 10,4 10,9 10,10 10,100 12,1 12,3 12,7 13,1 13,12 34,4 34,5 35,1 38,1 42,2 42,3 42,200 60,1 60,2 60,3 60,4 60,6 60,40 200,5'.split(' '));
const place = (u, i) => `<button type="button" class="sw-u" data-do="sw-go" data-i="${i}"><strong>${esc(u.label || D.tableLabel(u.table) + ' ' + u.id)}</strong><small>${esc([D.tableLabel(u.table) === u.table ? '' : D.tableLabel(u.table), u.field].filter(Boolean).join(' · '))}</small>${u.own ? '' : '<em class="tag">原版</em>'}</button>`;
const loadSwitches = P => api('bench-switches?projectId=' + encodeURIComponent(P.ctx.project.id)).then(r => { P.switches = r.uses; P.paint(); }).catch(fail);
D.page('switches', {
  tables: [TG, SN], refs: ['PersonCfg'], table: TG, nameKey: null, about: '记录剧情走向的标记。由效果开启或关闭，由条件判断状态。',
  async load(P) { await D.logic.ready(); await loadSwitches(P); },
  list: { unit: '开关', add: '新建开关', glyph: 'flag', name: (r, P) => swName(P, r.id), note: (r, P) => { const u = uses(P, r.id), a = u.filter(x => /on|off/.test(x.how)).length, b = u.length - a; return u.length ? `设置 ${a} 处，判断 ${b} 处` : arr(r.cond).length ? '自动开启' : '尚未使用'; }, sort: (a, b) => a.id - b.id, make: () => ({ cond: [] }), added: (P, id) => P.s.add(SN, { name: '新开关', note: '' }, id), removed: (P, id) => { if (P.s.mine(SN, id)) P.s.remove(SN, id); }, copied: (P, id, old) => P.s.add(SN, { ...(P.s.get(SN, old.id) || { note: '' }), name: swName(P, old.id) + '（副本）' }, id), empty: '新建开关后，可在效果中开启，在条件中判断。' },
  head: (P, r, F) => F.ro ? `<h2 class="b-name">${esc(swName(P, r.id))}</h2>` : `<input class="b-name" data-sw-name value="${esc(swName(P, r.id))}" placeholder="输入开关名称" aria-label="名称">`,
  edit(P, r, F) {
    const odd = arr(r.cond).filter(c => !AUTO.has(c.slice(0, 2).map(Number).join(','))), all = arr(r.cond).length && odd.length === arr(r.cond).length;
    return D.sr.all(D.sr('note', '备注', `<textarea rows="2" data-sw-note data-key="note${r.id}" placeholder="记录该开关的用途，仅在编辑器中显示" aria-label="备注" ${F.ro ? 'disabled' : ''}>${esc(P.s.get(SN, r.id)?.note || '')}</textarea>`),
      D.sr('cond', '自动开启', F.cond('cond', '', { empty: '未设置时，仅由效果开启' }), { tip: '全部条件满足时自动开启。由效果关闭后，条件再次满足时会重新开启。', bad: all ? ['当前条件不会触发自动检查。需至少添加一条事情发生时会检查的条件，例如“触发过事件”“选择过选项”“看过对话”“持有物品”或“累计行动次数”。'] : [] }));
  },
  side(P, r) {
    const u = uses(P, r.id), group = (t, how, none) => { const list = u.map((x, i) => [x, i]).filter(([x]) => how.includes(x.how)); return D.sr(how[0], t, list.map(([x, i]) => place(x, i)).join('') || `<p class="sr-say">${none}</p>`); };
    const auto = arr(r.cond).length, set = u.some(x => x.how === 'on'), read = u.some(x => x.how === 'is' || x.how === 'not');
    return side('引用位置', `<div class="sw-lamp"><span class="${auto || set ? 'on' : ''}"></span><div><strong>初始为关闭</strong><small>${auto && set ? '由条件或效果开启' : auto ? '满足条件时自动开启' : set ? '由效果开启' : '尚无开启方式'}</small></div></div>${!P.switches ? '<i class="spinner"></i>' : (read && !set && !auto ? warn('该开关始终为关闭，要求其已开启的内容不会出现。') : '') + D.sr.all(group('由此开启', ['on'], '暂无效果'), group('由此关闭', ['off'], '暂无效果'), group('须已开启', ['is'], '暂无条件'), group('须未开启', ['not'], '暂无条件'))}`);
  },
  bind(P) { P.root.addEventListener('change', e => { const n = e.target, key = n.dataset?.swName !== undefined ? 'name' : n.dataset?.swNote !== undefined ? 'note' : ''; if (!key) return; const v = n.value.trim(), id = P.id; P.s.edit(key === 'name' ? '重命名开关' : '修改备注', () => { P.s.mine(SN, id) ? P.s.set(SN, id, key, v) : P.s.add(SN, { name: key === 'name' ? v : swName(P, id), note: key === 'note' ? v : '' }, id); if (!P.s.mine(TG, id) && !P.s.native(TG, id)) P.s.add(TG, { cond: [] }, id); }); }); },
  acts: { 'sw-go'(P, b) { const u = uses(P, P.id)[num(b.dataset.i)]; if (u) window.DeskShell.openRecord(u.table, u.id, u.label); } },
});

/* ══ 全局文本 ══ 游戏界面里的固定文字，按编号取用 */
const TX = 'TextCfg', ZONE = [[1, 1285, '界面与提示'], [2001, 2154, '条件说明'], [3001, 3307, '效果说明'], [4000, 4751, '店主台词'], [5001, 5017, '剧情提示'], [5101, 5106, '效果提示'], [8000, 8999, '创意工坊标签'], [10000, 10047, '日志']];
/* 游戏从这些区间随机取一句，区间里不同的话少于五句时会卡在进店画面 */
const POOL = [[4000, 4011, '商店招呼'], [4300, 4310, '书店招呼'], [4600, 4609, '服装店招呼']];
const zone = id => ZONE.find(([a, b]) => id >= a && id <= b)?.[2] || (id > 999999 ? '新增文本' : '其他'), holes = t => [...new Set(String(t || '').match(/\{\d+\}/g) || [])].sort(), rich = t => { const box = document.createElement('div'); box.textContent = String(t || ''); return box.innerHTML.replace(/&lt;color=(#[\da-f]{3,8}|[a-z]+)&gt;/gi, '<span style="color:$1">').replace(/&lt;\/color&gt;/gi, '</span>').replace(/&lt;(\/?)b&gt;/gi, '<$1b>').replace(/&lt;[^&]*&gt;/g, '').replace(/\n/g, '<br>'); };
D.page('global-text', {
  tables: [TX], table: TX, fixed: true, nameKey: null, about: '游戏界面、提示、店主台词等固定文字。搜索原文后可直接修改。',
  list: { unit: '文本', add: '新建文本', name: r => strip(r.text).replace(/\s+/g, ' ') || '空白文本', note: r => `编号 ${r.id}`, group: r => zone(num(r.id)), sort: (a, b) => a.id - b.id, make: () => ({ text: '新文本', icon: null }) },
  head: (P, r) => `<h2 class="b-name">${esc(zone(num(r.id)))}</h2>`,
  edit(P, r, F) {
    const base = P.s.orig[TX]?.[r.id], lost = base ? holes(base.text).filter(h => !holes(r.text).includes(h)) : [], extra = base ? holes(r.text).filter(h => !holes(base.text).includes(h)) : [], pool = POOL.find(([a, b]) => r.id >= a && r.id <= b), few = pool && new Set(Object.values(P.s.all(TX)).filter(x => x.id >= pool[0] && x.id <= pool[1]).map(x => strip(x.text))).size < 5;
    return D.sr.all({ key: 'form' }, F.area('text', '显示文字', { rows: 5 }), holes(base?.text).length && !F.ro ? D.sr('holes', '数值占位', `<div class="chips">${holes(base.text).map(h => `<button type="button" class="mk${lost.includes(h) ? '' : ' on'}" data-do="tx-hole" data-v="${h}">${h}</button>`).join('')}</div>`, { cls: 'tx-h', tip: '显示时替换为对应的数值' }) : '',
      first(base?.icon) ? F.image('icon', '标题图片', { w: 220, h: 80, prefix: 'result/', title: '选择标题图片', note: '结算窗口显示此图片，修改文字不会改变图片内容' }) : '') + (lost.length ? warn(`缺少占位 ${lost.join('、')}，对应数值将不会显示。`) : '') + (extra.length ? warn(`占位 ${extra.join('、')} 没有对应数值，将原样显示。`) : '') + (few ? warn(`${pool[2]}至少需要 5 句不同的台词，否则进入店铺时游戏会停止响应。`) : '') + (!base ? '<p class="fd-n solo">新增文本需由效果“显示提示文字”等引用后才会出现。</p>' : '');
  },
  side: (P, r) => { const base = P.s.orig[TX]?.[r.id]; return side('显示效果', `<div class="tx-now">${rich(r.text) || '&nbsp;'}</div>${base && P.s.mine(TX, r.id) ? `<div class="sec">原文</div><div class="tx-old">${rich(base.text)}</div>` : ''}`); },
  flaw: r => r.text === null || r.text === undefined ? ['尚未填写内容', 'text'] : '',
  /* 正在编辑的那一组由表单里的提示说明 */
  check(P) { const own = Object.keys(P.s.local(TX)).map(Number), at = POOL.find(([a, b]) => !(num(P.id) >= a && num(P.id) <= b) && own.some(i => i >= a && i <= b) && new Set(Object.values(P.s.all(TX)).filter(x => x.id >= a && x.id <= b).map(x => strip(x.text))).size < 5); return at ? { name: at[2], say: '至少需要 5 句不同的台词', id: own.find(i => i >= at[0] && i <= at[1]), path: 'text' } : ''; },
  acts: { 'tx-hole'(P, b) { const n = P.root.querySelector('textarea[data-set]'), v = b.dataset.v; if (!n) return; if (n.value.includes(v)) { n.focus(); const i = n.value.indexOf(v); n.setSelectionRange(i, i + v.length); return; } const i = document.activeElement === n ? n.selectionStart : n.value.length; P.s.set(TX, P.id, 'text', n.value.slice(0, i) + v + n.value.slice(i), { key: null, label: '插入占位' }); } },
});

/* ══ 全部配置 ══ 任意一张配置表，按字段定义自动生成表单，右侧同步显示 JSON */
/* 模组自带的表和字段没有中文名称：表按“其他配置”列出并附文件名，字段的原名写在引号里 */
const at = { table: 'ItemCfg' }, tables = ['ItemCfg'], HAN = /[\u3400-\u9fff]/, label = f => HAN.test(f.label) ? strip(f.label).replace(/\s+/g, ' ') : `字段“${f.name}”`, called = t => HAN.test(t?.label) ? t.label : '其他配置';
const choose = async P => {
  const all = (await D.api('workshop-tables?projectId=' + encodeURIComponent(P.s.project.id))).tables.filter(t => t.count || t.hasLocal), d = document.createElement('dialog'); d.className = 'pick fw'; d.setAttribute('aria-label', '选择配置表'); let q = '', group = '';
  const groups = [...new Set(all.map(t => t.category).filter(Boolean))], v = await new Promise(done => {
    d.innerHTML = `<header class="pane w-hd"><h2>选择配置表</h2><label class="pick-find">${ico('search')}<input type="search" placeholder="搜索名称或文件名" autocomplete="off" spellcheck="false"></label><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><nav class="pane pick-groups"></nav><div class="pane pick-list"></div>`;
    const end = v => { d.close(); d.remove(); done(v); }, draw = () => { D.morph(d.querySelector('.pick-groups'), [['', '全部', all.length], ['@mine', '本模组', all.filter(t => t.localCount).length], ...groups.map(g => [g, g, all.filter(t => t.category === g).length])].map(([k, l, n]) => `<button type="button" data-g="${esc(k)}" class="${group === k ? 'on' : ''}">${esc(l)}<small>${n}</small></button>`).join('')); const list = all.filter(t => (!group || (group === '@mine' ? t.localCount : t.category === group)) && (!q || D.matches(q, called(t), t.name + '.json'))); D.morph(d.querySelector('.pick-list'), list.map(t => `<button type="button" data-t="${t.name}" data-key="${t.name}" class="${t.name === at.table ? 'on' : ''}"><i class="pick-pic">${ico('doc')}</i><span><strong>${esc(called(t))}</strong><small>${esc(t.name)}.json</small></span><small class="num id">${t.localCount ? `${t.localCount} / ` : ''}${t.count}</small></button>`).join('') || '<div class="empty"><h3>未找到配置表</h3></div>'); };
    d.onclick = e => { if (e.target === d || e.target.closest('[data-x]')) return end(null); const b = e.target.closest('button'); if (b?.dataset.t) end(b.dataset.t); else if (b?.dataset.g !== undefined) { group = b.dataset.g; draw(); } }; d.querySelector('input').oninput = e => { q = e.target.value.trim(); draw(); }; d.oncancel = e => { e.preventDefault(); end(null); }; d.addEventListener('keydown', e => e.stopPropagation()); document.body.append(d); d.showModal(); draw(); d.querySelector('input').focus();
  });
  if (v && v !== at.table) await openTable(P, v);
};
async function openTable(P, name, id) { if (P.s?.dirty && !await window.STUDIO_NAV.prepareLeave({ dirty: () => P.s.dirty, save: async () => { await P.save(); return !P.s.dirty; }, discard: () => P.s.discard() })) return false; at.table = tables[0] = name; P.ui.sel.main = id === undefined ? null : String(id); P.ui.q = ''; P.ui.source = {}; await P.load(); return true; }
const control = (F, f) => {
  const o = { note: strip(f.description).replace(/\s+/g, ' ').slice(0, 90) }, t = String(f.type || ''), name = f.name, ref = f.range?.table, v = F.get(name), l = label(f);
  if (f.editorType === 'Condition' || /^cond/.test(name) && t.startsWith('list<list')) return F.cond(name, l); if (f.editorType === 'Effect' && t.startsWith('list<list')) return F.effect(name, l);
  if (ref && t === 'int') return F.pick(name, l, ref, o); if (ref && t === 'list<int>') return F.picks(name, l, ref, o); if (f.options?.length && t === 'int') return F.drop(name, l, f.options.map(x => Array.isArray(x) ? x : [x.value ?? x.id, x.label]), o);
  if (f.editorType === 'Image' && t === 'string') return F.image(name, l, { ...o, w: 96, h: 96 }); if (f.editorType === 'Color') return F.colour(name, l, o);
  if (t === 'int' || t === 'float' || t === 'double') return F.num(name, l, o); if (t === 'string') return String(v || '').length > 28 || /\n/.test(v || '') ? F.area(name, l, { ...o, rows: 3 }) : F.text(name, l, o);
  if (t === 'list<int>' || t === 'list<float>' || t === 'list<double>') return F.text(name, l, { ...o, kind: 'nums', note: o.note || '多个数值用逗号分隔' });
  return F.wrap(l, `<textarea rows="2" class="code" data-raw="${esc(name)}" ${F.ro ? 'disabled' : ''}>${v === undefined || v === null ? '' : esc(JSON.stringify(v))}</textarea>`, { ...o, cls: 'wide' });
};
D.page('advanced', {
  tables, about: '全部配置表的通用编辑器。已有专用页面的内容建议在对应页面编辑。',
  owner: (P, t) => { at.table = t; return P.def0.tabs[0]; },
  tabs: [{
    id: 'main', get table() { return at.table; }, open: false, nameKey: null,
    list: { unit: '条目', add: '新建条目', name: r => strip(D.nameOf(r)) || '编号 ' + r.id, note: r => '编号 ' + r.id, tools: P => `<div class="li-tool"><button type="button" class="dp" data-do="ad-table"><span>${esc(called(P.s.meta[at.table]))}</span>${ico('down')}</button></div>`, make: P => { const row = {}; for (const f of P.s.meta[at.table].fields || []) if (f.name !== 'id') row[f.name] = structuredClone(f.default ?? (String(f.type).startsWith('list') ? [] : f.type === 'string' ? '' : 0)); return row; } },
    edit(P, r, F) { const page = window.DeskShell.pageOfTable(at.table), fields = (P.s.meta[at.table].fields || []).filter(f => f.name !== 'id'), seen = new Set(fields.map(f => f.name)), more = Object.keys(r).filter(k => k !== 'id' && !seen.has(k)).map(k => ({ name: k, label: k, type: 'any' })); return (page && page !== 'advanced' ? `<div class="ad-to"><span>该内容可在“${esc(window.DeskMap.label(page))}”页面编辑。</span><button type="button" class="quiet" data-do="ad-page" data-v="${page}">${ico('jump')}打开页面</button></div>` : '') + D.sr.all({ name: 120 }, [...fields, ...more].map(f => control(F, f))); },
    side: (P, r, F) => side('JSON', `<textarea class="code ad-json" spellcheck="false" data-json ${F.ro ? 'readonly' : ''}>${esc(JSON.stringify(r, null, 2))}</textarea><p class="fd-n solo">${F.ro ? '' : '修改后点击文本框外部即可应用。'}</p>`, `<button type="button" class="quiet" data-do="ad-file">${ico('code')}编辑整个文件</button>`),
  }],
  bind(P) {
    const put = (n, fn) => { try { fn(n.value.trim() ? JSON.parse(n.value) : null); n.classList.remove('bad'); } catch (e) { n.classList.add('bad'); toast('修改尚未应用：' + window.STUDIO_TELL(e), 'note'); } };
    P.root.addEventListener('change', e => { const n = e.target; if (n.dataset?.raw) put(n, v => P.s.set(at.table, P.id, n.dataset.raw, v)); else if (n.dataset?.json !== undefined && !n.readOnly) put(n, v => { if (!v || typeof v !== 'object' || Array.isArray(v)) throw Error('内容须为 JSON 对象。'); if (num(v.id) !== num(P.id)) throw Error('编号不能在此修改。'); P.s.edit('编辑 JSON', () => { P.s.now = { ...P.s.now, [at.table]: { ...P.s.now[at.table], [P.id]: v } }; }); }); });
  },
  acts: { 'ad-table': P => choose(P), 'ad-page': (P, b) => window.STUDIO_NAV.openPage(b.dataset.v, () => window.STUDIO_WORKSHOP_NAV.select?.(at.table, P.id)), 'ad-file': () => window.STUDIO_JSON_EDITOR.open(at.table + '.json') },
});
window.DeskTables = { open: async (table, id) => { await window.STUDIO_NAV.openPage('advanced'); const P = window.DeskHost.page; return openTable(P, table, id); } };
})();
