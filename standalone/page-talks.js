/* 事件外对话：游戏不经过事件、直接播放的对话。闲聊和送礼各有自己的触发设置；
   其余的由小游戏、目标、物品等内容带出，这里统一列出来。 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip, api, toast } = D, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [];
const pane = (t, html, tools = '') => `<header class="b-hd"><h2>${t}</h2>${tools}</header><div class="b-bd">${html}</div>`;
const who = (P, id) => num(id) ? P.name('PersonCfg', id) : '主角', same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const pickPerson = (P, title, filter) => D.pickRecord(P.s, 'PersonCfg', { title, filter: (r, id) => id > 0 && (!filter || filter(id)) });

/* ── 闲聊 ── 点“社交”后，没有待触发的社交事件时，从符合条件的闲聊里随机播一条 */
const rivals = (P, r) => Object.values(P.s.all('InteractCfg')).filter(x => num(x.npc) === num(r.npc) && (!arr(x.map).length || !arr(r.map).length || arr(x.map).some(m => arr(r.map).includes(m))));
const chat = {
  id: 'chat', label: '闲聊', about: '与人物社交时，若没有待触发的社交事件，则从符合条件的闲聊中随机播放一条。', table: 'InteractCfg', nameKey: null,
  list: { unit: '闲聊', add: '新建闲聊', glyph: 'chat', name: r => strip(r.text) || '未填写进度文字', pic: (r, P) => D.pic(P.s, 'PersonCfg', r.npc, 'li-pic round'), group: (r, P) => num(r.npc) ? who(P, r.npc) : '未选择人物', sort: (a, b) => num(a.npc) - num(b.npc) || num(a.id) - num(b.id), note: (r, P) => arr(r.map).length ? arr(r.map).slice(0, 3).map(m => P.name('MapCfg', m)).join('、') + (arr(r.map).length > 3 ? '等' : '') : '不限地点',
    async make(P) { const last = P.s.get('InteractCfg', P.id), npc = num(last?.npc) && P.s.mine('InteractCfg', P.id) ? num(last.npc) : await pickPerson(P, '选择闲聊人物'); return npc ? { npc, name: who(P, npc), text: `正在和${who(P, npc)}聊天`, map: [], talkId: 0, cond: [], effect: [] } : null; } },
  on: { npc(P, id, v) { P.s.set('InteractCfg', id, 'name', who(P, v)); } }, head: (P, r) => `<h2 class="b-name">和${esc(who(P, r.npc))}闲聊</h2>`,
  /* 先定与谁闲聊、进度条上写什么，再写对话；限定地点与条件、额外效果排在后面 */
  edit: (P, r, F) => D.sr.all(
    D.sr('who', '人物', D.sr.in(F.pick('npc', '', 'PersonCfg', { clear: false }), F.text('text', '进度文字', { ph: '例如：正在和某人散步', cls: 'grow' })), { bad: num(r.npc) ? [] : ['尚未选择人物，该闲聊不会触发。'] }),
    D.sr('talk', '对话', F.talk('talkId', '', { who: num(r.npc), name: () => `闲聊：${strip(r.text)}`, note: num(r.talkId) ? '' : '未设置对话时仅显示进度条。' }), { tip: '进度条结束后播放' }),
    D.sr('map', '触发地点', F.picks('map', '', 'MapCfg', { empty: '不限地点', filter: (x, id) => id > 0 && num(x.type) !== 2 })), D.sr('cond', '触发条件', F.cond('cond', '', { empty: '始终可触发', quick: D.usual(r.cond, { who: num(r.npc) }) })), D.sr('effect', '额外效果', F.effect('effect', '', { quick: D.gains(num(r.npc)) }), { tip: '社交自带的好感自动计算，无需在此设置' })),
  side(P, r) { const list = rivals(P, r); return pane('社交进度', `<div class="soc">${D.pic(P.s, 'PersonCfg', r.npc)}<div><p>${esc(strip(r.text)) || '&nbsp;'}</p><i></i></div></div><dl class="facts"><dt>触发时机</dt><dd>在人物面板点击“社交”</dd><dt>触发次数</dt><dd>可重复触发</dd><dt>同时可选</dt><dd>${list.length} 条闲聊，每次随机播放一条</dd></dl><p class="fd-n solo">存在待触发的社交事件时，优先播放该事件。社交事件在“事件”页中创建。</p>`); },
};

/* ── 送礼反应 ── 收礼人、对话、去向是三个对齐的数组，一起增删 */
const giftOf = (P, id) => P.s.ref('ItemCfg', id) || P.s.ref('BookCfg', id);
const gift = {
  id: 'gift', label: '送礼', about: '向指定人物赠送指定物品时，播放专属对话。', table: 'GiftEvtCfg', nameKey: null,
  list: { unit: '送礼反应', add: '新建反应', glyph: 'gift', name: (r, P) => P.name('ItemCfg / BookCfg', r.item), pic: (r, P) => D.pic(P.s, 'ItemCfg / BookCfg', r.item, 'li-pic icon'), note: (r, P) => arr(r.npc).map(i => who(P, i)).join('、') || '未选择收礼人',
    async make(P) { const item = await D.pickRecord(P.s, 'ItemCfg / BookCfg', { title: '选择礼物', filter: x => num(x.value) >= 0 && num(x.type) !== 6 && num(x.type) !== 7 }); if (!item) return null; const npc = await pickPerson(P, '选择收礼人'); return npc ? { item, npc: [npc], talkId: [[]], type: [0], cond: [], redpoint: 0 } : null; } },
  head: (P, r) => `<h2 class="b-name">赠送${esc(P.name('ItemCfg / BookCfg', r.item))}</h2>`,
  edit(P, r, F) {
    const it = giftOf(P, r.item), clash = i => Object.values(P.s.all('GiftEvtCfg')).find(x => num(x.id) !== num(r.id) && num(x.item) === num(r.item) && arr(x.npc).map(num).includes(num(i)) && (P.s.native('GiftEvtCfg', x.id) || num(x.id) < num(r.id)) && !arr(x.cond).length);
    /* 每位收礼人一项：收下或退回，播放哪一段对话。对话只露出第一句，点开整段编辑 */
    const say = (path, i, npc, label) => {
      const v = num(F.get(path)), at = F.at(path), o = { who: num(npc), favor: num(npc), name: () => `赠送${P.name('ItemCfg / BookCfg', r.item)}：${who(P, npc)}${label === '女主' ? '（女主）' : ''}`, add: '新建反应对话' }; P.drops.set(at, { spec: 'TalkCfg', ...o }); const k = v ? D.peekTalk(P.s, v) : {}, top = k.rows?.find(x => x.text);
      return `<div class="gf-d" data-hot="${esc(at)}" data-key="${label}">${label === '对话' ? '' : `<small>${label}</small>`}${v ? `<p>${top ? `<b>${esc(top.who)}</b>${esc(top.text)}` : k.rows ? '对话已删除或尚未编写。' : '正在读取…'}</p><button type="button" data-do="talk-open" data-id="${v}">${F.ro ? '查看对话' : '编辑对话'}</button>${F.ro ? '' : `<button type="button" class="quiet" data-do="pick" data-at="${esc(at)}">更换</button><button type="button" class="quiet" data-do="unpick" data-at="${esc(at)}">移除</button>`}` : F.ro ? '<span class="note">无</span>' : `<button type="button" data-do="talk-new" data-at="${esc(at)}">${ico('plus')}新建反应对话</button><button type="button" class="quiet" data-do="pick" data-at="${esc(at)}">选择已有对话</button>`}</div>`;
    };
    return D.sr.all(
      D.sr('item', '礼物', D.sr.in(F.pick('item', '', 'ItemCfg / BookCfg', { clear: false }), `<label class="fd" data-hot="${esc(F.at('redpoint'))}" data-key="redpoint"><input type="checkbox" data-set="${esc(F.at('redpoint'))}" data-kind="flag" data-on="1" data-off="0" ${num(r.redpoint) ? 'checked' : ''} ${F.ro ? 'disabled' : ''}><span class="fd-l" data-tip="未播放过该对话时，赠送按钮显示红点">显示红点提示</span></label>`) + (it && num(it.value) < 0 ? `<p class="sr-bad">${ico('warn')}该物品不可赠送。<button type="button" class="text-button" data-do="jump" data-table="ItemCfg / BookCfg" data-id="${r.item}">修改物品</button></p>` : '')),
      D.sr('npc', '收礼人', arr(r.npc).map((npc, i) => { const pair = arr(r.talkId?.[i]).length > 1; return `<div class="gf-r" data-key="n${i}"><header>${D.pic(P.s, 'PersonCfg', npc, 'li-pic round')}<strong>${esc(who(P, npc))}</strong><span class="seg">${[[0, '收下礼物'], [1, '退回礼物']].map(([k, l]) => `<button type="button" data-do="gf-type" data-i="${i}" data-v="${k}" aria-pressed="${(num(r.type?.[i]) ? 1 : 0) === k}" ${F.ro ? 'disabled' : ''}>${l}</button>`).join('')}</span><span class="sp"></span>${F.ro ? '' : `<button type="button" class="quiet" data-do="gf-pair" data-i="${i}">${pair ? '合并男女主对话' : '区分男女主对话'}</button>`}${F.ro || arr(r.npc).length < 2 ? '' : `<button type="button" class="icon-button bare" data-do="gf-cut" data-i="${i}" aria-label="移除收礼人">${ico('x')}</button>`}</header>${say(`talkId.${i}.0`, i, npc, pair ? '男主' : '对话')}${pair ? say(`talkId.${i}.1`, i, npc, '女主') : ''}${clash(npc) ? `<p class="sr-bad">${ico('warn')}已有相同礼物和收礼人的反应，优先播放编号较小的一条。</p>` : ''}</div>`; }).join('') + (F.ro ? '' : `<button type="button" class="tb-add" data-do="gf-add">${ico('plus')}添加收礼人</button>`)),
      D.sr('cond', '触发条件', F.cond('cond', '', { empty: '始终可触发', quick: D.usual(r.cond) }), { tip: '对全部收礼人生效' }));
  },
  side(P, r) { const it = giftOf(P, r.item), v = Math.max(0, num(it?.value)); return pane('普通送礼结果', `<div class="it"><div class="it-p">${D.pic(P.s, 'ItemCfg / BookCfg', r.item)}</div><div><strong>${esc(P.name('ItemCfg / BookCfg', r.item))}</strong><p>${esc(first(it?.desc))}</p></div></div><dl class="facts">${[['非常喜欢', 1.5], ['喜欢', 1.25], ['普通', 1], ['不喜欢', .75]].map(([l, k]) => `<dt>${l}</dt><dd>好感 +${Math.round(v * k * 10) / 10}</dd>`).join('')}</dl><p class="fd-n solo">设置专属反应后不再获得普通送礼的好感，需在对话效果中单独设置。退回的礼物可再次赠送。</p>`); },
  acts: {
    'gf-type'(P, b) { const i = num(b.dataset.i), r = P.s.get('GiftEvtCfg', P.id), t = arr(r.npc).map((_, k) => num(r.type?.[k])); t[i] = num(b.dataset.v); P.s.set('GiftEvtCfg', P.id, 'type', t, { key: null, label: '修改礼物去向' }); },
    async 'gf-add'(P) { const r = P.s.get('GiftEvtCfg', P.id), v = await pickPerson(P, '选择收礼人', i => !arr(r.npc).map(num).includes(i)); if (!v) return; P.s.edit('添加收礼人', () => { const n = arr(r.npc).length; P.s.set('GiftEvtCfg', P.id, 'npc', [...arr(r.npc), v]); P.s.set('GiftEvtCfg', P.id, 'talkId', [...Array.from({ length: n }, (_, i) => arr(r.talkId?.[i])), []]); P.s.set('GiftEvtCfg', P.id, 'type', [...Array.from({ length: n }, (_, i) => num(r.type?.[i])), 0]); }); },
    'gf-cut'(P, b) { const i = num(b.dataset.i), r = P.s.get('GiftEvtCfg', P.id); P.s.edit('移除收礼人', () => { for (const k of ['npc', 'talkId', 'type']) P.s.set('GiftEvtCfg', P.id, k, arr(r[k]).filter((_, x) => x !== i)); }); },
    'gf-pair'(P, b) { const i = num(b.dataset.i), t = arr(P.s.get('GiftEvtCfg', P.id).talkId?.[i]); P.s.set('GiftEvtCfg', P.id, 'talkId.' + i, t.length > 1 ? t.slice(0, 1) : [t[0] || 0, 0], { key: null, label: '修改对话' }); },
  },
};

/* ── 其他对话 ── */
const KIND = [['mini-start', '小游戏开场', 'MinigameActionCfg'], ['mini-win', '小游戏胜利', 'MinigameActionCfg'], ['mini-lose', '小游戏失败', 'MinigameActionCfg'], ['goal-finish', '目标完成', 'IntentCfg'], ['goal-fail', '目标失败', 'IntentCfg'], ['item', '使用物品', 'ItemCfg'], ['cg', 'CG 回忆', 'CGCfg']];
const refresh = async P => { const s = P.s, r = await api('bench-dialogues?' + new URLSearchParams({ projectId: s.project.id })); if (P.s !== s) return; const rows = Object.fromEntries(r.groups.filter(g => !g.uses.length || g.uses.some(u => u.kind !== 'chat' && u.kind !== 'gift')).map(g => [g.id, g])); s.meta.TalkGroupCfg = { fields: [], hidden: new Set() }; s.orig.TalkGroupCfg = {}; s.w.take('TalkGroupCfg', rows); };
const reload = async (P, id) => { await refresh(P); P.id = id && P.s.get('TalkGroupCfg', id) ? id : P.rowsOf(P.def, 'mine')[0]?.[0] ?? null; P.draw(); };
const other = {
  id: 'other', label: '其他对话', about: '由小游戏、目标、物品等内容播放的对话。', table: 'TalkGroupCfg', nameKey: null, mineOnly: true, count: false, noUsageCheck: true, fixedId: true,
  list: { unit: '对话', name: r => r.name, note: r => `${r.count} 句 · ${r.who}：${r.text}`, group: r => r.uses[0]?.label || '未使用', sort: (a, b) => !a.uses.length - !b.uses.length || a.id - b.id, add: '新建对话', async make(P) { await P.def0.acts['dg-new'](P); return null; }, empty: '暂无事件外的对话' }, nodup: true,
  head: (P, r) => `<h2 class="b-name">${esc(r.name)}</h2><button type="button" class="primary" data-do="talk-open" data-id="${r.id}">${ico('edit')}编辑对话</button>`,
  edit(P, r) { const k = D.peekTalk(P.s, r.id); return D.sr.all(D.sr('use', '触发位置', `<div class="chips">${r.uses.map(u => `<button type="button" class="chip" data-do="jump" data-table="${u.table}" data-id="${u.id}">${esc(u.label)}${u.name ? '：' + esc(u.name) : ''}${ico('jump')}</button>`).join('')}${P.readOnly ? '' : `<button type="button" class="chip add" data-do="dg-link">${ico('plus')}关联触发位置</button>`}</div>`, { bad: r.uses.length ? [] : ['该对话尚未关联任何内容，游戏中不会播放。'] }), D.sr('script', '对话', k.rows?.length ? `<div class="ev-script read">${k.rows.map(x => `<div><b>${esc(x.who)}</b><p>${esc(x.text || '（无台词）')}</p></div>`).join('')}</div>` : `<p class="sr-say">${k.rows ? '对话已删除或尚未编写。' : '正在读取…'}</p>`, { more: r.count + ' 句' })); },
  menu: P => P.readOnly ? [] : [{ label: '重命名', icon: 'edit', run: () => P.def0.acts['dg-name'](P) }],
  async dropRow(P) { const r = P.s.get('TalkGroupCfg', P.id); if (!await D.ask({ title: '删除对话', text: `将删除“${r.name}”的 ${r.count} 句对话${r.uses.length ? '，并清除关联的触发位置' : ''}。此操作立即生效，无法撤销。`, yes: '删除', danger: true })) return; const v = await api('bench-dialogue', { projectId: P.s.project.id, revision: P.s.revision, folder: r.folder, talkIds: [r.id], delete: true }); P.s.revision = v.revision; await reload(P); toast('已删除对话。'); },
};

D.page('external-dialogues', {
  tables: ['InteractCfg', 'GiftEvtCfg'], refs: ['PersonCfg', 'MapCfg', 'ItemCfg', 'BookCfg', 'PersonAttrCfg', 'PersonStateCfg', 'EvtCfg', 'IntentCfg'], about: '不经过事件、由游戏直接播放的对话。', tabs: [chat, gift, other], load: refresh,
  owner: (P, t) => t === 'TalkCfg' ? other : null,
  acts: {
    async 'dg-new'(P) { const id = await D.writeTalk(P.s, { title: '新建对话', name: '新对话' }); if (id) await reload(P, String(id)); },
    async 'dg-name'(P) { const r = P.s.get('TalkGroupCfg', P.id), name = await D.ask({ title: '重命名对话', input: { value: r.name, max: 120 }, yes: '确定' }); if (!name) return; const v = await api('bench-dialogue', { projectId: P.s.project.id, revision: P.s.revision, folder: r.folder, talkIds: [r.id], name }); P.s.revision = v.revision; await reload(P, P.id); },
    async 'dg-link'(P, b) {
      const r = P.s.get('TalkGroupCfg', P.id), it = await D.menu(b, [{ label: '闲聊', v: 'chat' }, { label: '送礼', v: 'gift' }, '-', ...KIND.map(([v, label]) => ({ label, v }))]); if (!it) return;
      if (it.v === 'chat') { const npc = await pickPerson(P, '选择闲聊人物'); if (!npc) return; const id = P.s.edit('新增闲聊', () => P.s.add('InteractCfg', { npc, name: who(P, npc), text: `正在和${who(P, npc)}聊天`, map: [], talkId: r.id, cond: [], effect: [] })); P.ui.tab = 'chat'; P.ui.source.chat = 'mine'; return P.select(id); }
      if (it.v === 'gift') { const made = await gift.list.make(P); if (!made) return; const id = P.s.edit('新增送礼反应', () => P.s.add('GiftEvtCfg', { ...made, talkId: [[r.id]] })); P.ui.tab = 'gift'; P.ui.source.gift = 'mine'; return P.select(id); }
      const [, label, table] = KIND.find(k => k[0] === it.v), id = await D.pickRecord(P.s, table, { title: '选择' + label + '的内容' }); if (!id) return; const link = replace => api('bench-link', { projectId: P.s.project.id, revision: P.s.revision, kind: it.v, id, talkId: r.id, replace }); let v; try { v = await link(false); } catch (e) { if (e.code !== 'occupied') throw e; if (!await D.ask({ title: '替换已关联的对话', text: window.STUDIO_TELL(e), yes: '替换' })) return; v = await link(true); } P.s.revision = v.revision; await reload(P, P.id); toast('已关联至' + label + '。');
    },
  },
  before(P) { for (const [id, r] of Object.entries(P.s.local('GiftEvtCfg'))) { const t = arr(r.talkId).map(x => { const v = arr(x).map(num); return v.length > 1 && (!v[0] || !v[1]) ? [v[0] || v[1]].filter(Boolean) : v.filter(Boolean); }); if (!same(t, r.talkId)) P.s.set('GiftEvtCfg', id, 'talkId', t, { key: null }); } },
});
})();
