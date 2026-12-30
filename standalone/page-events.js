/* 事件页：左边事件列表，右边直接改“什么时候发生”，下面能看到剧本开头。改了就生效，随时撤销。 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, strip, calendar: C, menu, toast, fail, api, sr } = D, B = () => window.StudentAgeEventBindings, A = () => window.STUDIO_DOC;
/* 按“什么时候”分组。[类型, 说法, 一句解释, 对象, 还要地点] */
const WHEN = [
  ['round', '回合流程', [[0, '新回合开始时', '进入新回合时自动播放'], [3, '回合结束时', '点击“下一回合”后自动播放'], [1, '可选事件按钮', '主界面显示事件按钮，可选择是否触发'], [101, '必选事件按钮', '未处理时无法进入下一回合'], [102, '低精力必选按钮', '精力剩余 20 及以下时显示按钮，必须处理'], [90, '节日回合', '点击家中的日历后播放，每回合仅取一个']]],
  ['people', '人物互动', [[2, '社交时', '点击“社交”时优先于闲聊播放，按钮显示红点', 'PersonCfg'], [20, '交谈时', '满足触发条件后，人物面板出现“交谈”', 'PersonCfg'], [21, '打招呼时', '进入恋人所在地点时，由恋人发起，每回合一次', 'PersonCfg', 1], [523, '赠送生日礼物时', '恋人生日当月赠礼时播放', 'PersonCfg']]],
  ['love', '恋爱', [[22, '谈论话题时', '恋人面板中的“话题”，每回合一次', 'PersonCfg'], [11, '约会时', '选择约会行动并与恋人同行时触发'], [522, '与恋人社交时', '点击“社交”时最先播放', 'PersonCfg'], [520, '表白时', '成功率达标并点击表白后触发', 'PersonCfg']]],
  ['do', '行动与物品', [[4, '执行指定行动时', '例如打工、逛街、前往图书馆'], [62, '使用物品时', '在背包中点击使用物品时触发', 'ItemCfg'], [30, '点击场景物件时', '例如家中的电视、书桌', 'SceneItem'], [60, '持有指定状态时', '状态图标亮起，点击后播放', 'PersonStateCfg'], [131, '社团活动时', '观影、招新、聚餐等日常活动', 'ClubDailyCfg'], [41, '查询成绩时', '考试结束后、放榜前']]],
  ['place', '地点', [[-900, '进入地点时', '进入指定地点时检查触发条件', 'MapCfg'], [-800, '离开地点时', '离开指定地点时检查触发条件', 'MapCfg'], [61, '遇到路人', '路人出现在地图上，点击后播放', 'PersonCfg', 1], [63, '随机遇到路人', '每回合检查一次，满足触发条件后出现', 'PersonCfg', 1]]],
  ['phone', '电话', [[71, '接听来电时', '手机响铃，接通后播放', 'PersonCfg'], [70, '拨打电话时', '对方需已加入通讯录', 'PersonCfg']]],
  ['special', '特殊场合', [[110, '送礼对话', '由送礼反应播放，不会自行触发'], [37, '生日派对'], [36, '漫展'], [38, '世博会'], [40, '考试'], [42, '学习'], [500, '高考'], [50, '弹出通知', '仅显示一段文字，不含对话'], [51, '仅执行效果', '后台执行，不显示画面'], [80, '新闻'], [10, '不弹窗，必须处理'], [104, '捣蛋事件'], [200, '人生轨迹'], [12, '篮球主线，自动'], [13, '篮球主线，由剧情引出'], [14, '羽毛球主线，自动'], [15, '羽毛球主线，由剧情引出'], [16, '长跑主线，自动'], [17, '长跑主线，由剧情引出'], [750, '学习流程']]],
];
/* 旧版本写下的两种触发方式，只在用到时出现 */
const OLD = { [-2]: ['people', [-2, '闲聊时', '与人物闲聊时播放一次', 'PersonCfg'], '人物互动'], [-24]: ['people', [-24, '社交小游戏时', '与人物进行社交小游戏时播放', 'PersonCfg'], '人物互动'] };
/* 自己不发生，只由别处播放。游戏里没有对应的类型：回合开始的事件没有条件时就是如此 */
const CALLED = ['called', '由其他剧情引出', '不会自行发生，由选项、效果、行动、闲聊、送礼等内容播放'];
const kindOf = e => { if (e.studioSocial?.kind === 'minigame') return -24; const t = Number(B().displayType(e)); return t > 900 && t < 1000 ? -900 : t > 800 && t < 900 ? -800 : t; };
const find = k => { if (OLD[k]) return OLD[k]; for (const [g, label, items] of WHEN) { const it = items.find(i => i[0] === k); if (it) return [g, it, label]; } return ['special', [k, '其他触发时机（类型 ' + k + '）', '保留原有设置'], '特殊场合']; };
const mapOf = e => { const t = Number(e.type); return t > 900 && t < 1000 ? t - 900 : t > 800 && t < 900 ? t - 800 : 0; };
const nm = (P, t, id) => t === 'ClubDailyCfg' ? window.StudentAgeEventReferences.ClubDailyCfg[id]?.name || '未选择' : Number(id) ? P.name(t, id) : '';
/* 一句话说清什么时候发生 */
function say(P, e) {
  const via = passive(P, e); if (via) return via.length ? via[0].text + (via.length > 1 ? `，共 ${via.length} 处` : '') : '由其他剧情引出';
  const k = kindOf(e), who = nm(P, 'PersonCfg', e.npc), at = Number(e.mapId) && k !== 37 ? nm(P, 'MapCfg', e.mapId) : '', it = find(k)[1], place = at ? '在' + at : '';
  const text = { '-2': `与${who || '某人'}闲聊时`, '-24': `与${who || '某人'}进行小游戏时`, 2: `与${who || '某人'}社交时`, 21: `与${who || '某人'}打招呼时`, 20: `与${who || '某人'}交谈时`, 22: `与${who || '恋人'}谈论话题时`, 522: `与恋人${who || ''}社交时`, 520: `向${who || '某人'}表白时`, 523: `向${who || '某人'}赠送生日礼物时`, 71: `${who || '某人'}来电`, 70: `向${who || '某人'}拨打电话时`, 61: `遇到${who || '路人'}`, 63: `随机遇到${who || '路人'}`, '-900': `进入${nm(P, 'MapCfg', mapOf(e)) || '某地'}时`, '-800': `离开${nm(P, 'MapCfg', mapOf(e)) || '某地'}时`, 62: `使用${nm(P, 'ItemCfg / BookCfg', e.npc) || '物品'}时` }[k];
  if (k === 110) { const g = B().giftsForEvent(P.s.doc, e)[0]; return g ? `向${nm(P, 'PersonCfg', g.npc)}赠送${g.itemName || nm(P, 'ItemCfg / BookCfg', g.item)}时` : '赠礼时（未选择礼物）'; }
  if (k === 4 || k === 11) { const list = actionsOf(P, e), one = list[0]; return one ? `${k === 11 ? '约会' : ''}${nm(P, 'ActionCfg', one.id)}时${list.length > 1 ? '，等 ' + list.length + ' 种行动' : ''}` : it[1] + '（未选择行动）'; }
  return (place && ![21, 61, 63].includes(k) ? place + '，' : '') + (text || it[1]) + (place && [21, 61, 63].includes(k) ? '，' + place : '');
}
function actionsOf(P, e) {
  const doc = P.s.doc, id = Number(e.id); if (e.studioSocial?.kind === 'date' && e.studioSocial.actionId) return [{ id: Number(e.studioSocial.actionId), mode: 'date' }];
  return [...poolsOf(P, id).map(r => ({ id: Number(r.id), mode: 'pool', rate: r.rate ?? 1, others: r.evts.length - 1 })), ...directOf(P, id).map(r => ({ id: Number(r.id), mode: 'direct' }))];
}
/* 哪些行动会带出这个事件。原版的随机事件池也算在内，查一次按事件记住，内容变了再重算 */
let pools = null; addEventListener('studio-story-change', () => { pools = null; });
function index(P) { const doc = P.s.doc; if (pools?.doc === doc && pools.full === P.full) return pools; const pool = new Map(), direct = new Map(), put = (m, k, r) => { if (!m.has(k)) m.set(k, []); m.get(k).push(r); }; for (const r of Object.values({ ...P.full?.ActionEvtCfg, ...doc.actionEvents })) for (const e of r.evts || []) put(pool, Number(e), r); for (const r of Object.values({ ...P.full?.ActionCfg, ...doc.actions })) if (Number(r.evtId)) put(direct, Number(r.evtId), r); return pools = { doc, full: P.full, pool, direct }; }
const poolsOf = (P, id) => index(P).pool.get(id) || [], directOf = (P, id) => index(P).direct.get(id) || [];
/* 这类事件没有条件就永远不会自己发生 */
const needsCondition = e => { if (Number(e.type) > 800 && Number(e.type) < 1000 || [36, 70].includes(Number(e.type))) return true; const t = window.StudentAgeEventTypes[Number(e.type)]; return t && !t.emptyIsTrue && (t.type || []).length > 0; };
/* 游戏只对这些触发时机读取地点：人物站立的位置、打招呼的地点、路人与比赛 */
const PLACED = [2, 20, 21, 522, 61, 63, 36, 12, 13, 14, 15, 16, 17];
/* 由人物、物品或特定玩法直接取用的事件，游戏不计算触发概率 */
const noRate = e => [2, 20, 21, 22, 36, 37, 62, 520, 522, 523].includes(Number(e.type));
/* 触发概率。rate 大于 0 时按它；否则看旧的写法 probability，原版大半事件这样写（CommonEvtMgr.IsMatchProbability） */
const chanceOf = e => { const r = Number(e.rate) || 0, p = Array.isArray(e.probability) ? e.probability.map(Number) : []; return r > 0 ? r : p.length === 1 ? p[0] || 0 : p.length === 2 && p[0] === 1 ? p[1] || 0 : 0; };
const trouble = (P, e) => faults(P, e).map(x => x[1]);
/* 自己不会发生、由别处播放的事件：选项和效果接过来的，行动、行程、结局带出的，对话被闲聊、送礼、目标等取用的。返回由谁带出，不属于此类时为 null。
   原版事件没有逐个去查，按同一规则归入此类。作者也可以自行指定（called），例如由插件播放的事件 */
function passive(P, e) {
  const own = lacking(P, e).filter(x => x[0] !== 'when'); if (!own.length) return null; if (P.source() !== 'mine' || !P.s.mine('EvtCfg', e.id)) return needsCondition(e) && !(e.condition || []).length ? [] : null;
  const by = Flow().led(Number(e.id)); return by?.plays ? by.by : Flow().remark(P, e.id).called ? by?.by || [] : null;
}
/* 还缺什么。关系还没有读到时不作判断 */
function faults(P, e) {
  const own = lacking(P, e); if (!own.length || !P.s.mine('EvtCfg', e.id)) return own; const by = Flow().led(Number(e.id)); if (by === undefined || passive(P, e)) return own.filter(x => x[0] === 'when');
  return by ? own.map(x => x[0] === 'cond' && !(e.condition || []).length ? ['cond', `${by.by[0].text}时仍需要触发条件，未设置时不会播放。没有要求时可添加“始终满足”。`] : x) : own;
}
/* 按事件自身的设置，还缺什么：[写在哪一行, 说明] */
function lacking(P, e) {
  const k = kindOf(e), out = [], param = find(k)[1][3], who_ = t => out.push(['who', t]), cond = t => out.push(['cond', t]);
  if (e.studioEventBindingDraft) out.push(['when', '触发时机设置不完整，当前不会生效。']); if (param === 'PersonCfg' && !Number(e.npc)) who_('尚未选择人物。'); if ([2, 20, 21, 22, 520, 522, 523].includes(k) && Number(e.npc) > 0) { const who = P.s.doc.persons?.[e.npc] || P.s.ref('PersonCfg', e.npc); if (who && ![2, 3, 4].includes(Number(who.init?.[0]))) who_('该人物不可社交，没有人物面板，此类事件不会触发。'); } if (param === 'ItemCfg' && !Number(e.npc)) who_('尚未选择物品。'); const lack = { PersonStateCfg: '尚未选择状态。', ClubDailyCfg: '尚未选择活动类型。', SceneItem: '尚未选择场景物件。' }[param]; if (lack && !Number(e.npc)) who_(lack); if ([-900, -800].includes(k) && !mapOf(e)) who_('尚未选择地点。');
  if (k === 22 && Number(e.mapId)) who_('“谈论话题时”不使用地点，设置地点后该事件不会触发。'); if (k === 110 && !B().giftsForEvent(P.s.doc, e).length) who_('尚未选择收礼人和礼物。'); if ((k === 4 || k === 11) && !actionsOf(P, e).length) who_('尚未选择行动。'); if ((e.condition || []).some(r => Number(r[0]) === 999 && Number(r[1]) === 999)) cond('触发条件包含“始终不满足”，该事件已停用。'); if (needsCondition(e) && !(e.condition || []).length) cond('未设置触发条件，也没有其他内容引出，该事件不会触发。没有要求时可添加“始终满足”。'); if (chanceOf(e) <= 0 && !noRate(e)) out.push(['rate', '触发概率为 0，事件不会触发。']);
  return out;
}
const linesOf = (P, e) => { const a = A(), shown = a.shownWith(Number(e.id)), inner = a.Timeline.internals(a.S.branchFolders); return (a.inOrder ? a.inOrder(shown) : a.S.order.filter(id => shown.has(id))).filter(id => !inner.has(Number(id)) && a.S.doc.talks[id]); };

/* ── 改触发方式 ── 换类型时，把旧方式留下的绑定一起清掉 */
function setKind(P, e, k) {
  const s = P.s, now = kindOf(e), called = Flow().remark(P, e.id).called, drop = () => called && Flow().noted(P, e.id, { called: 0 }); if (now === k) return called ? Flow().mark(P, [Number(e.id)], { called: 0 }, '修改触发时机') : undefined; const old = Number(e.type), [, it] = find(k), oldIt = find(now)[1];
  s.edit('修改触发时机', () => {
    const doc = s.doc, row = doc.events[e.id]; unbind(P, row, k); if ([70, 71].includes(old) && ![70, 71].includes(k)) hangUp(row);
    if (k !== 110) delete row.studioGiftBindings; if (!B().socialKinds[k]) B().applySocial(doc, row, { social: null }, refs(P), alloc);
    row.type = k === -900 ? 901 : k === -800 ? 801 : k === 11 ? 4 : k; if (it[3] !== oldIt[3]) row.npc = 0; if (it[3] === 'MapCfg') row.npc = 0; if (k === 37 || now === 37) row.mapId = 0;
    if ([-900, -800, 70].includes(k) && !(row.condition || []).length) row.condition = [[999, 1000]];   // 游戏跳过没有条件的进出地点与去电事件
    if ([2, 11, 20, 22].includes(k)) social(P, row, { kind: B().socialKinds[k] }); if ([70, 71].includes(k) && row.npc) A().configurePhone(row, Number(row.npc)); delete row.studioEventBindingDraft;
  }); drop();
}
/* 改为只由其他内容播放。有条件时它会在新回合开始时自己出现，先由作者移除条件 */
function call(P, e) {
  if ((e.condition || []).length) throw Error('由其他剧情引出的事件不使用触发条件，移除全部条件后可更改。'); const mark = { called: 1 };
  if (kindOf(e) === 0) return Flow().mark(P, [Number(e.id)], mark, '修改触发时机'); setKind(P, e, 0); Flow().noted(P, e.id, mark);
}
/* 游戏不核对事件写的状态，要靠条件里的“具有该状态” */
function holding(row, id, old) { if (row) row.condition = [[8, 1, id], ...(row.condition || []).filter(x => !(Number(x[0]) === 8 && Number(x[1]) === 1 && [id, old].includes(Number(x[2]))) && !(Number(x[0]) === 999 && Number(x[1]) === 1000))]; }
const alloc = (table, rows) => window.STUDIO_IDS.allocate(table, rows || {});
const refs = P => { const s = P.s, r = {}; for (const t of ['ActionCfg', 'PersonGrowCfg', 'MinigameActionCfg']) r[t] = { ...(P.full?.[t] || s.refs[t]) }; return r; };
function unbind(P, row, k) {
  const doc = P.s.doc, id = Number(row.id), pools = { ...P.full?.ActionEvtCfg, ...doc.actionEvents }; for (const [k, r] of Object.entries(pools)) if ((r.evts || []).map(Number).includes(id)) (doc.actionEvents ??= {})[k] = { ...structuredClone(r), evts: r.evts.map(Number).filter(v => v !== id) };
  for (const [k, r] of Object.entries({ ...P.full?.ActionCfg, ...doc.actions })) if (Number(r.evtId) === id) (doc.actions ??= {})[k] = { ...structuredClone(r), evtId: 0 };
  if (k !== 110) { const g = B().giftsForEvent(doc, row); if (g.length) B().applyGifts(doc, row, g, [], rows => alloc('GiftEvtCfg', rows)); }
}
function hangUp(row) { const doc = A().S.doc, caller = Number(row.npc) || 0; for (const id of A().graphOrder(row.talkId || [])) { const t = doc.talks[id]; if (Number(t.screenEffect?.[0]) === 4007) { t.bg = row.studioPhoneBackground || 100; t.screenEffect = []; if (caller > 0) (t.roles ||= []).push([caller, 1002, 1, 1, 0]); } else if (Number(t.screenEffect?.[0]) === 4008) t.screenEffect = []; } delete row.studioPhoneBackground; }
function social(P, row, change) { const doc = P.s.doc, draft = { ...B().socialDraft(row), ...change }; B().applySocial(doc, row, { social: draft }, refs(P), alloc); }
/* 触发需要一句对话时，自动备好第一句 */
function firstLine(P, row) { if ((row.talkId || [])[0]) return; const doc = P.s.doc, id = window.STUDIO_IDS.allocate('TalkCfg', doc.talks, row.id); doc.talks[id] = A().normalizeTalk({ id, content: '', bg: 0, roleIds: [] }); row.talkId = [id]; A().S.order.push(id); }

/* ── 新建和复制 ── */
function create(P, o = {}) {
  const s = P.s, type = Number.isInteger(o.type) ? o.type : 0, id = s.newId('EvtCfg'); s.edit('新建事件', () => { const S = A().S; S.doc.events[id] = { id, title: o.title || '', type, npc: Number(o.npc) || 0, mapId: 0, talkId: o.entry ? [o.entry] : [], rate: 1, maxcount: 1, effect: [], condition: o.condition || [] }; if (B().socialKinds[type] && type !== 11) social(P, S.doc.events[id], { kind: B().socialKinds[type] }); (S.localIds.events ??= []).push(id); S.event = id; S.selected = null; S.activeFolder = null; });
  P.ui.source.main = 'mine'; P.ui.q = ''; P.ui.filter = ''; Flow().reveal(P, id); P.select(String(id)); requestAnimationFrame(() => P.root.querySelector('input.b-name')?.focus()); return id;
}
/* 复制事件：对话、选项、分支、演出、音乐一起复制，副本内部的引用都指向副本自己。原版事件复制后是一个新事件，不影响原版 */
async function duplicate(P, e) {
  const s = P.s, a = A(), S = a.S, doc = S.doc, mine = a.shownWith(Number(e.id)), lines = S.order.filter(id => mine.has(id) && doc.talks[id]).map(Number), opts = [...new Set([...a.ids(e.options).filter(o => o > 0), ...lines.flatMap(id => a.Branches.choices(doc.talks[id]))])].filter(o => doc.options[o]);
  await a.Remote.ensure(doc.talks, lines); const id = Number(s.newId('EvtCfg')), map = {}, omap = {}, used = new Set(Object.keys(doc.talks).map(Number)), taken = new Set(Object.keys(doc.options).map(Number));
  let n = 0, k = 0; for (const old of lines) { do n++; while (used.has(id * 1000 + n)); map[old] = id * 1000 + n; } for (const old of opts) { do k++; while (taken.has(id * 100 + k)); omap[old] = id * 100 + k; }
  const mappings = { EvtCfg: { [e.id]: id }, TalkCfg: map, OptionCfg: omap }, m = a.idMapper(mappings), plain = r => JSON.parse(JSON.stringify(r)), row = plain(doc.events[e.id]); for (const x of ['studioGiftBindings', 'studioSocial', 'studioEventBindingDraft', 'studioGiftCounterSlot']) delete row[x];
  const loose = [['EvtCfg', row], ...lines.map(i => ['TalkCfg', plain(doc.talks[i])]), ...opts.map(i => ['OptionCfg', plain(doc.options[i])])], out = (await api('story/renumber', { projectId: s.project.id, mappings, tables: {}, loose })).loose.map(x => x[1]);
  s.edit('复制事件', () => {
    const [head, ...rest] = out; doc.events[id] = { ...head, id, title: (strip(row.title) || '未命名事件') + '（副本）' }; lines.forEach((old, i) => { doc.talks[map[old]] = { ...rest[i], id: map[old] }; }); opts.forEach((old, i) => { doc.options[omap[old]] = { ...rest[lines.length + i], id: omap[old] }; });
    for (const [key, f] of Object.entries(S.branchFolders)) if (map[f.parentTalkId]) S.branchFolders[m.key(key)] = m.folder(f);
    const cue = doc.audioCues || {}; for (const part of ['sfx', 'nativeAudio', 'nativeSnapshot']) for (const [t, v] of Object.entries(cue[part] || {})) if (map[t]) cue[part][map[t]] = plain(v); if (Array.isArray(cue.bgm)) for (const g of cue.bgm.slice()) { const own = a.ids(g.talkIds).filter(t => map[t]); if (own.length) cue.bgm.push({ ...plain(g), id: crypto.randomUUID(), talkIds: own.map(t => map[t]) }); }
    for (const [list, ids] of [['events', [id]], ['talks', Object.values(map)], ['options', Object.values(omap)]]) (S.localIds[list] ??= []).push(...ids); S.order.push(...Object.values(map)); if (doc.eventGrades?.[e.id] !== undefined) doc.eventGrades[id] = doc.eventGrades[e.id]; doc.talkOwners = { ...doc.talkOwners, ...Object.fromEntries(Object.values(map).map(t => [t, [id]])) };
  });
  Flow().adopted(P, id, Number(e.id)); P.ui.source.main = 'mine'; Flow().reveal(P, id); P.ui.pick = [id]; P.select(String(id)); toast(`已复制事件及 ${lines.length} 句对话。`);
}
const enter = (P, id, then) => { window.STUDIO_ENTER_EVENT(Number(id)).then(ok => { if (ok === false) return; return window.STUDIO_SHOW_STAGE().then(() => then?.()); }).catch(fail); };

/* ── 触发方式的细节 ── 同属一种触发方式的几项排在一行，主要的一项写在左侧的名称里 */
const fd = (label, body, tip = '') => `<div class="fd">${D.logic.tag(label, { tip })}${body}</div>`;
/* 现在要求的好感：没有本编辑器记录的事件看触发条件 */
const favour = e => Number(e.studioSocial?.favor ?? (e.condition || []).find(r => r[0] === 7 && r[1] === 1 && Number(r[2]) === Number(e.npc))?.[3] ?? 0);
function details(P, e, F, bad) {
  const k = kindOf(e), table = find(k)[1][3], s = P.s, doc = s.doc, ro = F.ro, dis = ro ? 'disabled' : '', row = (name, ...items) => sr('who', name, sr.in(...items), { bad }), dp = (act, text) => `<button type="button" class="dp" data-do="${act}" ${dis}><span>${esc(text)}</span>${ico('down')}</button>`;
  const at = label => table !== 'MapCfg' && k !== 37 && (PLACED.includes(k) || Number(e.mapId) && ![110, 4, 11, 50, 51].includes(k)) ? F.pick('mapId', label, 'MapCfg', { empty: '不限地点', nojump: true, ...(PLACED.includes(k) ? {} : { note: '该触发时机不使用地点，建议清除。' }) }) : '';
  if (k === 4) {
    const list = actionsOf(P, e); return sr('who', '触发行动', list.map((r, i) => `<div class="ev-act" data-key="a${r.id}${r.mode}"><button type="button" class="dp" data-do="ev-action" data-i="${i}" ${dis}><span>${esc(nm(P, 'ActionCfg', r.id))}</span>${ico('down')}</button><span class="seg"><button type="button" data-do="ev-mode" data-i="${i}" data-v="pool" aria-pressed="${r.mode === 'pool'}" data-tip="与该行动的原有事件共同参与随机触发，每局最多触发一次" ${dis}>随机触发</button><button type="button" data-do="ev-mode" data-i="${i}" data-v="direct" aria-pressed="${r.mode === 'direct'}" data-tip="每次执行该行动时播放，不检查触发条件、次数与概率" ${dis}>每次触发</button></span><span class="row">${r.mode === 'pool' ? `<span class="nb"><input class="nb-i" data-evrate="${r.id}" value="${Math.round(r.rate * 1000) / 10}" inputmode="decimal" aria-label="触发概率" ${dis}><small>%</small></span>${r.others ? `<small>与另外 ${r.others} 个事件共享</small>` : ''}` : ''}</span>${ro ? '' : `<button type="button" class="icon-button bare" data-do="ev-action-cut" data-i="${i}" aria-label="删除">${ico('x')}</button>`}</div>`).join('') + (ro ? '' : `<button type="button" class="tb-add" data-do="ev-action" data-i="${list.length}">${ico('plus')}${list.length ? '添加行动' : '选择行动'}</button>`), { bad });
  }
  if (k === 110) {
    const g = B().giftsForEvent(doc, e), one = (r, i, key, spec, text) => `<button type="button" class="pk-b" data-do="ev-gift" data-i="${i}" data-k="${key}" ${dis}>${D.pic(s, spec, r[key], 'pk-pic')}<span>${esc(text)}</span></button>`;
    return sr('who', '赠礼组合', g.map((r, i) => `<div class="ev-gf" data-key="g${i}">${one(r, i, 'npc', 'PersonCfg', nm(P, 'PersonCfg', r.npc))}${one(r, i, 'item', 'ItemCfg / BookCfg', r.itemName || nm(P, 'ItemCfg / BookCfg', r.item))}${ro ? '' : `<button type="button" class="icon-button bare" data-do="ev-gift-cut" data-i="${i}" aria-label="删除">${ico('x')}</button>`}</div>`).join('') + `<div class="sr-in">${ro ? '' : `<button type="button" class="tb-add" data-do="ev-gift-add">${ico('plus')}${g.length ? '添加赠礼组合' : '选择收礼人和礼物'}</button>`}<button type="button" class="quiet" data-do="ev-gifts">在送礼反应中编辑${ico('jump')}</button></div>`, { bad });
  }
  if (k === 11) { const r = actionsOf(P, e)[0]; return row('约会行动', dp('ev-date', r ? nm(P, 'ActionCfg', r.id) : '选择约会行动'), F.pick('npc', '互动人物', 'PersonCfg', { empty: '选择恋人', clear: false, nojump: true })); }
  if (table === 'MapCfg') return row('触发地点', dp('ev-place', nm(P, 'MapCfg', mapOf(e)) || '选择地点'));
  if (table === 'ItemCfg') return row('触发物品', F.pick('npc', '', 'ItemCfg / BookCfg', { empty: '选择物品', clear: false }), at('触发地点'));
  if (table === 'PersonStateCfg') return row('触发状态', F.pick('npc', '', 'PersonStateCfg', { empty: '选择状态', clear: false, nojump: true, set: (P, id, v) => holding(P.s.doc.events[id], Number(v), Number(e.npc)) }), at('触发地点'));
  if (table === 'ClubDailyCfg') return row('活动类型', F.drop('npc', '', Object.values(window.StudentAgeEventReferences.ClubDailyCfg).map(r => [r.id, r.name]), { ph: '选择活动类型' }), at('触发地点'));
  if (table === 'SceneItem') { P.def0.originals(P)?.catch(() => {}); const items = {}; for (const r of Object.values(s.orig.EvtCfg || {})) if (Number(r.type) === 30 && r.npc) items[r.npc] ??= r.title; return row('场景物件', F.drop('npc', '', Object.entries(items).map(([v, l]) => [Number(v), l]), { ph: '选择场景物件' }), at('触发地点')); }
  if (k === 37) return row('派对阶段', F.seg('mapId', '', [[0, '不限'], [1, '开场'], [2, '派对中']]));
  if (table !== 'PersonCfg') { const place = at(''); return place ? row('触发地点', place) : ''; }
  const extra = []; if (k === 2) P.favour = { id: String(e.id), npc: Number(e.npc), value: favour(e) };
  if (k === 2) extra.push(fd('好感要求', `<span class="nb"><button type="button" data-do="ev-favor" data-by="-10" aria-label="减少" ${dis}>${ico('minus')}</button><input class="nb-i" data-evfavor value="${favour(e)}" inputmode="decimal" aria-label="好感要求" ${dis}><button type="button" data-do="ev-favor" data-by="10" aria-label="增加" ${dis}>${ico('plus')}</button></span>`));
  if (k === -2) extra.push(fd('闲聊标题', `<input data-evchat value="${esc(e.studioSocial?.text || '')}" placeholder="例如：正在看书" aria-label="闲聊标题" ${dis}>`, '显示在人物面板的闲聊按钮上。'));
  if (k === 22) extra.push(fd('闲聊后亲密度', `<span class="nb"><input class="nb-i" data-evintimacy value="${Number(e.studioSocial?.intimacy ?? 0)}" inputmode="decimal" aria-label="闲聊后亲密度" ${dis}></span>`));
  if (k === 20) { const id = e.studioSocial?.actionId; extra.push(fd('结束后添加的行动', `<span class="pk"><button type="button" class="pk-b" data-do="ev-unlock" ${dis}><span>${esc(id ? nm(P, 'ActionCfg', id) : '不添加')}</span></button>${id && !ro ? `<button type="button" class="icon-button bare" data-do="ev-unlock-cut" aria-label="清除">${ico('x')}</button>` : ''}</span>`, '例如关系推进后添加一次“一起回家”，执行后移除。')); }
  if ([70, 71].includes(k)) extra.push(fd('对方所在场景', `<span class="pk"><button type="button" class="pk-b" data-do="ev-phone-bg" ${dis}><span>${esc(nm(P, 'BgCfg', e.studioPhoneBackground || A().phoneHome(Number(e.npc))) || '自动')}</span></button></span>`));
  return row({ 71: '来电人物', 70: '拨打对象', 61: '目标路人', 63: '目标路人', 523: '收礼人物', 520: '表白对象' }[k] || '互动人物', F.pick('npc', '', 'PersonCfg', { empty: '选择人物', clear: false, nojump: true }), at('触发地点'), extra);
}
/* 由谁播放：点开那一处。剧情之间“结束后播放”的关系已列在“前后事件”里，不重复 */
function brought(P, e, via) {
  const list = (Flow().led(Number(e.id))?.by || []).filter(b => via || !b.from || b.how === 'lines'); if (!list.length) return '';
  return sr('led', '引出方式', `<span class="chips">${list.slice(0, 12).map(b => { const text = esc(b.text + (b.via ? '：' + b.via : '')); return b.how === 'start' && b.t === 'EvtCfg' && Number(b.id) === Number(e.id) || !b.from && !window.DeskShell.pageOfTable(b.t) ? `<span class="chip">${text}</span>` : `<button type="button" class="chip" data-do="ev-led" data-t="${esc(b.t)}" data-id="${esc(b.id)}">${text}${ico('jump')}</button>`; }).join('')}${list.length > 12 ? `<span class="note">另有 ${list.length - 12} 处</span>` : ''}</span>`, { tip: kindOf(e) === 4 ? '以下内容引出本事件。随机触发的行动会检查触发条件与概率，其余直接播放' : '以下内容直接播放本事件的对话，不检查本事件的触发条件与概率' });
}
/* 最常用的几种效果与条件，点一下就加上，数值在句子里改。已经写过的条件不再列出；need 是没有条件就不会触发的内容 */
const gains = D.gains = who => [['人物好感', [20, 1, who > 0 ? who : 101, 10]], ['主角属性', [1, 1, 101, 1]], ['获得状态', [7, 2, 10]], ['获得物品', [60, 1, 1, 1]], ['认识人物', [20, 2, who > 0 ? who : 101]], ['添加目标', [70, 1, 101]]];
const usual = D.usual = (rows, { who = 0, need = false } = {}) => {
  rows = Array.isArray(rows) ? rows : []; const has = (a, b) => rows.some(r => Number(r[0]) === a && (b === undefined || Number(r[1]) === b)), g = D.bench.gradesOf(rows), from = C.ofGrade(g?.length && g[0] ? g[0] : 7)[0];
  return [need && !rows.length && ['始终满足', [999, 1000]], !has(1, 12) && ['指定年级', [1, 12, 101, 7, 9]], !has(2) && ['指定回合', [2, 0, from]], !has(2) && ['从指定回合起', [2, 100, from]], !has(2, 4) && ['指定季节', [2, 4, 1]], who > 0 && !has(7, 1) && ['人物好感', [7, 1, Number(who), 50]], !has(4, 1) && ['主角属性', [4, 1, 101, 50]]].filter(Boolean);
};
D.events = Object.assign(D.events || {}, { WHEN, release, kindOf, find, say, trouble, passive, chanceOf, create, duplicate, enter: (P, id) => enter(P, id), linesOf, actionsOf });
const Flow = () => D.events;
D.page('story', {
  store: async ctx => { await window.STUDIO_REFRESH_CURRENT_PROJECT?.(true); const s = D.docStore(ctx.project); await s.need('EvtCfg', 'MapCfg', 'ItemCfg', 'BookCfg', 'PersonStateCfg', 'ActionCfg', 'PersonAttrCfg'); return s; },
  async load(P) {
    const [by, sort] = D.state.get('ev-by', []); P.ui.by ||= by; P.ui.sort ||= sort; P.ui.view ||= D.state.get('ev-view', 'set'); await new D.Store(P.ctx.project).load(Flow().tables); Flow().refresh(P, 0);
    const id = String(A().S.event); if (P.s.doc.events?.[id] && !P.began) P.id = id; P.began = true; const s = P.s;   // 重新读取时不改变正在看的事件
    if (P.source() !== 'mine' || P.id && !s.mine('EvtCfg', P.id)) await this.originals(P);
    if (!P.full) Promise.all(['ActionCfg', 'ActionEvtCfg', 'PersonGrowCfg', 'MinigameActionCfg'].map(n => api('table?' + new URLSearchParams({ projectId: s.project.id, name: n })).then(r => [n, r.referenceRows || r.rows]))).then(v => { P.full = Object.fromEntries(v); P.paint(); }).catch(() => {});
  },
  /* 写剧情时这一页在后面，关系图等回来再读 */
  shown(P) { if (P.behind) { P.behind = false; Flow().refresh(P, 0); } },
  /* 原版的全部事件：看“原版”或场景物品时才取 */
  originals(P) { const s = P.s; return s.orig.EvtCfg ? null : this.asked ||= api('bench?' + new URLSearchParams({ projectId: s.project.id, tables: 'EvtCfg', refs: '', known: '' })).then(r => { s.orig.EvtCfg = r.tables.EvtCfg.original || {}; P.paint(); }).finally(() => { this.asked = null; }); },
  tables: [], table: 'EvtCfg', tree: P => Flow().tree(P), strip: P => Flow().strip(P), side: (P, e, F) => Flow().quick(P, e, F),
  board: P => P.source() !== 'mine' ? null : P.ui.view === 'map' ? Flow().map(P) : P.ui.view === 'plan' ? Flow().plan(P) : null, about: '每段剧情均由事件触发，需先设置触发时机，再编写对话。', emptyTitle: '新建第一个事件',
  nameKey: 'title', namePh: '输入事件名称',
  list: { unit: '事件', add: '新建事件', name: e => e.title || '未命名事件', note: (e, P) => say(P, e), badge: (e, P) => P.s.mine('EvtCfg', e.id) && P.source() === 'mine' && trouble(P, e).length ? '<em class="tag bad">未完成</em>' : '', filter: (e, P) => !P.ui.filter || find(kindOf(e))[0] === P.ui.filter, sort: (a, b, P) => P.ui.sort === 'name' ? String(a.title || '').localeCompare(String(b.title || ''), 'zh') : a.id - b.id,
    tools: P => `<div class="ev-filter">${[['', '全部'], ...WHEN.filter(w => P.rowsAll().some(e => find(kindOf(e))[0] === w[0]))].map(([k, l]) => `<button type="button" data-do="ev-filter" data-v="${k}" aria-pressed="${(P.ui.filter || '') === k}">${l}</button>`).join('')}</div>` },
  head: (P, e, F) => `<input class="b-name" data-set="${esc(F.at('title'))}" data-kind="text" value="${esc(e.title || '')}" placeholder="输入事件名称" aria-label="事件名称" ${F.ro ? 'disabled' : ''}>${P.s.mine('EvtCfg', e.id) ? `<button type="button" class="primary" data-do="ev-write">${ico('edit')}编写对话</button><button type="button" data-do="ev-play">${ico('play_')}预览</button>` : ''}`,
  /* 按设置事件的先后排列：何时触发、与谁、需要哪些条件、几次；其后是前后事件、归类与剧本 */
  edit(P, e, F) {
    const k = kindOf(e), via = passive(P, e), [group, it, label] = via ? ['round', CALLED, '回合流程'] : find(k), mine = P.s.mine('EvtCfg', e.id), bad = mine ? faults(P, e) : [], miss = at => bad.filter(x => x[0] === at).map(x => x[1]), g = WHEN.find(w => w[0] === (P.ui.when?.id === P.id ? P.ui.when.g : group)), here = g[0] === group;
    const rate = chanceOf(e), many = Number(e.maxcount) >= 9999, dis = F.ro ? 'disabled' : '', lines = (e.talkId || []).length, direct = B().canEditEventEffects(e) && (!lines || [36, 37, 38, 50, 51, 60].includes(k)), told = direct && (k === 50 || e.content), alone = [36, 37, 38, 50, 51, 60].includes(k);
    const kinds = g[2].filter(x => x[0] !== 110 || k === 110).concat(here && !via && !g[2].includes(it) && !g[2].some(x => x[0] === k) ? [it] : [], g[0] === 'round' ? [CALLED] : []), effect = direct ? sr('effect', '触发效果', F.effect('effect', '', { quick: gains(Number(e.npc)) }), { tip: '不含对话的事件将直接执行以下效果' }) : (e.effect || []).length && !(e.studioSocial?.effects || []).length ? sr('effect', '旧效果', `<p class="sr-say">事件本身存在 ${(e.effect || []).length} 条旧效果，含对话的事件不会执行这些效果，需移至对话中才会生效。${F.ro ? '' : `<button type="button" class="text-button" data-do="put" data-at="${esc(F.at('effect'))}" data-v="[]">清除</button>`}</p>`) : '';
    /* 次数只在“指定次数”时填写。填到 1 时框仍留着，换到别的事件再回来才显示为“一次” */
    const count = Number(e.maxcount ?? 1), own = !many && (count !== 1 || P.ui.times === P.id), times = `<div class="fd" data-hot="${esc(F.at('maxcount'))}"><span class="seg">${[[1, '一次', !many && !own], [2147483647, '不限', many], [0, '指定次数', own]].map(([v, l, on]) => `<button type="button" data-do="ev-times" data-v="${v}" aria-pressed="${on}" ${dis}>${l}</button>`).join('')}</span>${own ? `<span class="nb"><input class="nb-i" data-set="${esc(F.at('maxcount'))}" data-kind="num" data-min="1" value="${count}" placeholder="次数" inputmode="decimal" aria-label="每局触发次数" ${dis}><small>次</small></span>` : ''}</div>`;
    const chance = `<div class="fd ev-rate" data-hot="${esc(F.at('rate'))}"><div class="fd-l">触发概率</div>${noRate(e) ? '<span class="note">满足条件即触发</span>' : `<span class="sl"><input type="range" min="0" max="100" value="${Math.round(rate * 100)}" data-set="${esc(F.at('rate'))}" data-kind="pct" style="--at:${Math.min(100, rate * 100)}%" aria-label="触发概率" ${dis}><input class="nb-i" data-set="${esc(F.at('rate'))}" data-kind="pct" value="${Math.round(rate * 1000) / 10}" inputmode="decimal" aria-label="触发概率" ${dis}><small>%</small></span>`}</div>`;
    return sr.all(
      sr('when', '触发时机', F.ro ? `<p class="sr-say"><b>${label} · ${it[1]}</b>${it[2] || ''}</p>` : `<div class="seg ev-when">${WHEN.map(([id, l]) => `<button type="button" data-do="ev-group" data-v="${id}" aria-pressed="${id === g[0]}">${l}</button>`).join('')}</div><div class="ev-kinds">${kinds.map(x => `<button type="button" data-do="ev-kind" data-v="${x[0]}" class="${x[0] === (via ? CALLED[0] : k) ? 'on' : ''}" ${x[2] ? `data-tip="${esc(x[2])}"` : ''}>${x[1]}</button>`).join('')}</div><p class="sr-say">${here ? it[2] || `在“${it[1]}”中触发` : `当前为“${it[1]}”`}</p>`, { bad: miss('when') }),
      brought(P, e, via), via ? '' : details(P, e, F, miss('who')),
      via ? sr('cond', '触发条件', F.cond('condition', '', { empty: '无需触发条件', add: '添加条件' }), k === 0 ? { tip: '添加条件后，事件会在新回合开始时自行出现' } : {}) : sr('cond', '触发条件', F.cond('condition', '', { empty: needsCondition(e) ? '暂无触发条件' : '无其他条件', add: '添加条件', quick: usual(e.condition, { need: needsCondition(e), who: k !== 2 && it[3] === 'PersonCfg' ? Number(e.npc) : 0 }) }), { bad: miss('cond') }),
      via ? '' : sr('rate', '每局次数', sr.in(times, chance), { bad: miss('rate') }),
      told ? sr('content', '通知文字', F.area('content', '', { ph: '弹窗中显示的文本', rows: 2 })) : '', alone ? effect : '', mine ? [Flow().ties(P, e), Flow().meta(P, e)] : '', !lines && [50, 51].includes(k) ? '' : script(P, e), alone ? '' : effect);
  },
  after: P => { for (const n of P.root.querySelectorAll('.ev-memo')) D.bench.grow(n); },
  /* 改编号：对话、选项、条件、剧情线和备注里的引用一起换 */
  rename: (P, n) => A().renameEvent(Number(P.id), n).then(ok => { if (ok) { P.id = String(n); P.ui.pick = [n]; P.draw(); } return ok; }), nodup: true,
  acts: {
    add: P => Flow().add(P, P.ui.view === 'map' ? Number(P.ui.focus) || 0 : 0),
    ...Object.fromEntries(['view', 'by', 'only', 'shut', 'all', 'cap', 'new', 'add', 'none', 'moveto', 'batch', 'state', 'note', 'gmenu', 'focus', 'zoom', 'go', 'cut', 'follow', 'link', 'chapter'].map(k => ['fl-' + k, (P, b, e) => Flow().acts['fl-' + k](P, b, e)])),
    'ev-filter'(P, b) { P.ui.filter = b.dataset.v; P.draw(); }, 'ev-group'(P, b) { P.ui.when = { id: P.id, g: b.dataset.v }; P.draw(); }, 'ev-kind'(P, b) { P.ui.when = null; const e = P.s.get('EvtCfg', P.id); if (b.dataset.v !== CALLED[0]) return setKind(P, e, Number(b.dataset.v)); if (!passive(P, e)) call(P, e); },
    'ev-times'(P, b) { const v = Number(b.dataset.v), n = Number(P.s.get('EvtCfg', P.id).maxcount ?? 1); P.ui.times = v ? null : P.id; if (v || n <= 1 || n >= 9999) P.s.set('EvtCfg', P.id, 'maxcount', v || 2, { key: null, label: '修改每局次数' }); P.draw(); if (!v) { const f = P.root.querySelector('[data-set$="|maxcount"]'); f?.focus(); f?.select(); } },
    'ev-led': (P, b) => window.DeskShell.openRecord(b.dataset.t, b.dataset.id, ''),
    'ev-write': P => enter(P, P.id), 'ev-play': P => enter(P, P.id, () => window.STUDIO_DOC.openStoryPreview()), 'ev-line'(P, b) { const id = Number(b.dataset.id); enter(P, P.id, () => window.STUDIO_SELECT_TALK?.(id)); },
    async 'ev-place'(P) { const e = P.s.get('EvtCfg', P.id), k = kindOf(e), v = await D.pickRecord(P.s, 'MapCfg', { title: k === -900 ? '进入地点' : '离开地点', value: mapOf(e), filter: (r, id) => Number(r.type || 0) === 0 && id > 0 && id < 100 }); if (v) P.s.set('EvtCfg', P.id, 'type', (k === -900 ? 900 : 800) + v, { key: null, label: '选择地点' }); },
    'ev-favor'(P, b) { const e = P.s.get('EvtCfg', P.id), v = Math.max(0, favour(e) + Number(b.dataset.by)); P.s.edit('修改好感要求', 'favor' + P.id, () => social(P, P.s.doc.events[P.id], { favor: v })); },
    async 'ev-gift'(P, b) { const e = P.s.get('EvtCfg', P.id), list = B().giftsForEvent(P.s.doc, e), r = { ...list[Number(b.dataset.i)] }, v = b.dataset.k === 'npc' ? await D.pickRecord(P.s, 'PersonCfg', { title: '收礼人物', value: r.npc }) : await D.pickRecord(P.s, 'ItemCfg / BookCfg', { title: '选择礼物', value: r.item }); if (!v) return; saveGifts(P, list, list.map((x, i) => i === Number(b.dataset.i) ? { ...x, id: null, itemName: undefined, sourceName: undefined, [b.dataset.k]: v } : x)); },
    async 'ev-gift-add'(P) { const npc = await D.pickRecord(P.s, 'PersonCfg', { title: '收礼人物' }); if (!npc) return; const item = await D.pickRecord(P.s, 'ItemCfg / BookCfg', { title: '选择礼物' }); if (!item) return; const list = B().giftsForEvent(P.s.doc, P.s.get('EvtCfg', P.id)); saveGifts(P, list, [...list, { id: null, index: 0, npc, item, type: 0 }]); },
    async 'ev-from'(P, b) { const a = A(), e = P.s.get('EvtCfg', P.id), i = Number(b.dataset.i), now = a.ids(e.talkId)[i], ids = linesOf(P, e); await a.Remote.ensure(a.S.doc.talks, ids.slice(0, 300)); const it = await menu(b, ids.slice(0, 300).map((id, n) => ({ label: `${n + 1}　${a.speaker(a.S.doc.talks[id])}：${(a.talkText(a.S.doc.talks[id]) || '空白对话').slice(0, 26)}`, on: id === now, v: id })), { width: 380, cls: 'dp-menu' }); if (it && it.v !== now) P.s.edit('修改开始对话', () => { const row = P.s.doc.events[P.id], next = a.ids(row.talkId); next[i] = it.v; row.talkId = next; }); },
    'ev-gifts': () => window.STUDIO_NAV.openPage('gift-events'),
    'ev-gift-cut'(P, b) { const list = B().giftsForEvent(P.s.doc, P.s.get('EvtCfg', P.id)); saveGifts(P, list, list.filter((_, i) => i !== Number(b.dataset.i))); },
    async 'ev-action'(P, b) { const e = P.s.get('EvtCfg', P.id), old = actionsOf(P, e)[Number(b.dataset.i)], v = await D.pickRecord(P.s, 'ActionCfg', { title: '触发行动', value: old?.id }); if (v && !P.full) throw Error('行动资料正在读取，请稍后再试。'); if (v) P.s.edit('选择行动', () => { if (old) bindAction(P, old, false); bindAction(P, { id: v, mode: old?.mode || 'pool' }, true); }); },
    'ev-action-cut'(P, b) { const r = actionsOf(P, P.s.get('EvtCfg', P.id))[Number(b.dataset.i)]; P.s.edit('移除行动', () => bindAction(P, r, false)); },
    'ev-mode'(P, b) { const r = actionsOf(P, P.s.get('EvtCfg', P.id))[Number(b.dataset.i)]; if (r.mode === b.dataset.v) return; const row = P.s.doc.actions[r.id] || P.full?.ActionCfg?.[r.id]; if (b.dataset.v === 'direct' && Number(row?.evtId) && Number(row.evtId) !== Number(P.id)) throw Error('该行动已绑定固定播放的剧情，仅可使用随机触发。'); P.s.edit('修改触发时机', () => { bindAction(P, r, false); bindAction(P, { id: r.id, mode: b.dataset.v }, true); }); },
    async 'ev-date'(P) { const e = P.s.get('EvtCfg', P.id), v = await D.pickRecord(P.s, 'ActionCfg', { title: '约会类型', value: e.studioSocial?.actionId, filter: (r, id) => Number((P.full?.ActionCfg?.[id] || r).type) === 3 }); if (v) P.s.edit('选择约会', () => social(P, P.s.doc.events[P.id], { kind: 'date', actionId: v })); },
    async 'ev-unlock'(P) { const e = P.s.get('EvtCfg', P.id), v = await D.pickRecord(P.s, 'ActionCfg', { title: '结束后添加的行动', value: e.studioSocial?.actionId }); if (v) P.s.edit('选择行动', () => social(P, P.s.doc.events[P.id], { kind: 'relation', actionId: v })); }, 'ev-unlock-cut'(P) { P.s.edit('不添加行动', () => social(P, P.s.doc.events[P.id], { kind: 'relation', actionId: 0 })); },
    async 'ev-phone-bg'(P) { const e = P.s.get('EvtCfg', P.id), v = await D.pickRecord(P.s, 'BgCfg', { title: '对方所在场景', value: e.studioPhoneBackground }); if (v) P.s.edit('选择场景', () => A().configurePhone(P.s.doc.events[P.id], Number(e.npc), v)); },
    async adopt(P) { const id = Number(P.id); await window.STUDIO_OVERRIDE_ORIGINAL_EVENT(id); P.s.stampKey = null; P.ui.source.main = 'mine'; P.select(String(id)); toast('已加入本模组，可修改对话内容与触发条件。'); },
    dup(P) { const e = P.s.get('EvtCfg', P.id); if (P.s.mine('EvtCfg', P.id)) return duplicate(P, e); return P.def.acts.adopt(P); },
  },
  on: { rate(P, id) { if (P.s.get('EvtCfg', id)?.probability?.length) P.s.set('EvtCfg', id, 'probability', []); },   // 改过概率后只按 rate，否则调到 0 时又会按旧的写法触发
    npc(P, id, v) { const row = P.s.doc.events[id], k = kindOf(row); const was = k === 2 && !row.studioSocial && P.favour?.id === String(id) ? P.favour : null; if ([2, 20, 22, 11].includes(k)) social(P, row, was ? { favor: was.value, wasNpc: was.npc } : {}); if ([70, 71].includes(k)) A().configurePhone(row, Number(v), A().phoneHome(Number(v))); } },
  menu: P => P.s.mine('EvtCfg', P.id) && !P.readOnly ? [{ label: '复制事件和对话', icon: 'copy', run: () => duplicate(P, P.s.get('EvtCfg', P.id)) }, { label: '导出全部剧情', icon: 'download', run: () => A().exportAllStories(Object.keys(P.s.doc.events).map(Number)) }] : [{ label: '导出全部剧情', icon: 'download', run: () => A().exportAllStories(Object.keys(P.s.doc.events).map(Number)) }],
  dropRow(P) { const id = P.id, s = P.s; if (s.native('EvtCfg', id)) return window.STUDIO_RESTORE_ORIGINAL_EVENT(Number(id)).then(v => { if (v === 'same') return toast('该原版事件没有修改，无需恢复。', 'note'); P.id = P.firstOf(P.def); P.draw(); toast('已恢复为原版，可撤销。'); }); return Flow().erase(P, [Number(id)]); },
  bind(P) {
    Flow().bind(P); addEventListener('studio-story-change', P.watch = () => { if (P.dead) return removeEventListener('studio-story-change', P.watch); if (window.STUDIO_WORKSHOP_NAV.isOpen()) Flow().refresh(P, 1500); else P.behind = true; });
    P.root.addEventListener('change', e => { const el = e.target, id = P.id; if (!id || P.def0.id !== 'story') return; const row = P.s.doc.events?.[id]; if (!row) return; const n = Number(String(el.value).replace('−', '-'));
      if (el.dataset.evfavor !== undefined && Number.isFinite(n)) P.s.edit('修改好感要求', () => social(P, row, { favor: Math.max(0, n) })); else if (el.dataset.evchat !== undefined) P.s.edit('修改闲聊标题', () => social(P, row, { text: el.value.trim() })); else if (el.dataset.evrepeat !== undefined) P.s.edit('修改重复设置', () => social(P, row, { repeat: el.checked })), P.s.set('EvtCfg', id, 'maxcount', el.checked ? 2147483647 : 1, { key: null }); else if (el.dataset.evintimacy !== undefined && Number.isFinite(n)) P.s.edit('修改亲密度', () => social(P, row, { intimacy: n })); else if (el.dataset.evrate !== undefined && Number.isFinite(n)) P.s.edit('修改触发概率', () => { const k = el.dataset.evrate, rows = P.s.doc.actionEvents ??= {}; rows[k] = structuredClone(rows[k] || P.full?.ActionEvtCfg?.[k]); rows[k].rate = Math.max(0, Math.min(100, n)) / 100; }); });
  },
});
function saveGifts(P, before, after) { P.s.edit('设置赠礼', () => { const doc = P.s.doc, row = doc.events[P.id]; if (after.length) firstLine(P, row); B().applyGifts(doc, row, before, after, rows => alloc('GiftEvtCfg', { ...P.s.refs.GiftEvtCfg, ...rows })); }); }
/* 事件的触发方式整个交给别处时，先解除原有的绑定 */
function release(row) { const P = { s: { doc: A().S.doc, refs: {} }, full: window.DeskHost?.page?.full }; unbind(P, row, 0); if ([70, 71].includes(Number(row.type))) hangUp(row); delete row.studioGiftBindings; delete row.studioEventBindingDraft; if (row.studioSocial) B().applySocial(P.s.doc, row, { social: null }, refs(P), alloc); }
function bindAction(P, r, on) {
  const doc = P.s.doc, id = Number(P.id), full = P.full; doc.actionEvents ??= {}; doc.actions ??= {}; if (!full) throw Error('行动资料正在读取，请稍后再试。');
  const put = (rows, t, row) => { const orig = full[t]?.[r.id]; if (orig && A().sameValue(orig, row)) delete rows[r.id]; else rows[r.id] = row; };
  if (r.mode === 'direct') { const base = doc.actions[r.id] || structuredClone(full.ActionCfg?.[r.id]); if (!base) throw Error('该行动已不存在。'); return put(doc.actions, 'ActionCfg', { ...base, evtId: on ? id : 0 }); }
  const row = structuredClone(doc.actionEvents[r.id] || full.ActionEvtCfg?.[r.id] || { id: Number(r.id), evts: [], rate: 1 }); row.evts = on ? [...new Set([...(row.evts || []).map(Number), id])] : (row.evts || []).map(Number).filter(v => v !== id); row.rate ??= 1; put(doc.actionEvents, 'ActionEvtCfg', row);
}
/* 剧本开头：看得到写了什么，点一句就跳过去 */
function script(P, e) {
  const a = A(), mine = P.s.mine('EvtCfg', e.id); if (!mine) { const key = 'preview' + e.id; if (!(key in P.names)) { P.names[key] = null; api('bench-talks?' + new URLSearchParams({ projectId: P.s.project.id, event: e.id, kind: 'talk' })).then(r => { P.names[key] = r.rows; P.paint(); }).catch(() => {}); } const rows = P.names[key]; return sr('script', '剧本', rows ? rows.length ? `<div class="ev-script read">${rows.slice(0, 40).map(r => `<div><b>${esc(r.who)}</b><p>${esc(r.text)}</p></div>`).join('')}</div>${rows.length > 40 ? '<p class="sr-say">仅显示开头部分。</p>' : ''}` : '<p class="sr-say">该事件暂无对话。</p>' : '<p class="sr-say">正在读取…</p>'); }
  const ids = linesOf(P, e), doc = a.S.doc, roots = a.ids(e.talkId), from = (v, i) => { const n = ids.indexOf(Number(v)); return `<button type="button" class="dp" data-do="ev-from" data-i="${i}" ${P.readOnly ? 'disabled' : ''}><span>${n < 0 ? '已删除的对话' : `第 ${n + 1} 句 ` + esc(a.speaker(doc.talks[v])) + '：' + esc((a.talkText(doc.talks[v]) || '空白对话').slice(0, 24))}</span>${ico('down')}</button>`; }, heads = [...new Set(ids.slice(0, 200).flatMap(id => a.ids(doc.talks[id].roleIds)).filter(id => id > 0))].slice(0, 10);
  if (!ids.length) return sr('script', '剧本', P.readOnly ? '<p class="sr-say">尚未编写对话。</p>' : `<button type="button" class="sr-new" data-do="ev-write">编写第一句对话</button>`);
  return sr('script', '剧本', `<div class="ev-cast">${heads.map(id => `<span data-tip="${esc(a.personName(id))}">${D.pic(P.s, 'PersonCfg', id, 'li-pic round')}</span>`).join('')}${ids.length > 1 ? roots.slice(0, 2).map((v, i) => fd(`${roots.length > 1 ? (i ? '女主角' : '男主角') : ''}开始对话`, from(v, i))).join('') : ''}</div><div class="ev-script">${ids.slice(0, 14).map(id => { const t = doc.talks[id]; return `<button type="button" data-do="ev-line" data-id="${id}" data-key="t${id}"><b>${esc(a.speaker(t))}</b><p>${esc(a.talkText(t) || '空白对话')}</p></button>`; }).join('')}</div>${ids.length > 14 ? `<button type="button" class="quiet" data-do="ev-write">打开完整剧本，其余 ${ids.length - 14} 句${ico('next')}</button>` : ''}`, { more: ids.length + ' 句' });
}
/* 旧入口都转到这一页 */
const page = () => window.DeskHost?.feature === 'story' ? window.DeskHost.page : null;
window.STUDIO_EVENTS = { open: () => window.STUDIO_WORKSHOP_NAV.openFeature('story'), refresh: () => page()?.paint?.() };
window.STUDIO_CREATE_EVENT = o => { const p = page(); if (p?.s) return create(p, o); };
window.DeskEvents = { say, find, kindOf, WHEN };
})();
