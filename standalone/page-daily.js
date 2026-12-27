/* 日常：行动、探索、帮助同学 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip, calendar: C } = D, { gradesOf, gradeText } = D.bench, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [];
const COST = [[7, '精力'], [30, '零花钱'], [11, '热情'], [0, '心情'], [301, '动力'], [3, '信任']], costName = v => COST.find(([k]) => k === num(v))?.[1] || '资源';
const gains = r => arr(r).filter(e => num(e[0]) === 1 && [1, 11].includes(num(e[1])));
const icon = (P, id) => D.pic(P.s, 'PersonAttrCfg', id, 'tk-pic');

/* ── 行动 ── 地点里的一张行动卡：花什么、得到什么、会遇到什么剧情 */
const KIND = [[0, '普通'], [4, '兼职'], [3, '约会'], [1, '打开界面']], LABEL = [[0, '不分类'], [30001, '智力'], [30002, '情商'], [30003, '体魄'], [30004, '兼职'], [30005, '美食'], [30006, '恋爱'], [30099, '其他']];
const TIMES = [[0, '不限次数'], [1, '每回合 1 次'], [2, '每回合 2 次'], [3, '每回合 3 次'], [-2, '每 2 回合 1 次'], [-3, '每 3 回合 1 次'], [-4, '每 4 回合 1 次']];
const ANIME = [['', '显示行动图标'], ['zixi', '自习'], ['zazhi', '看杂志'], ['liaotian', '聊天'], ['changge', '唱歌'], ['paobu', '跑步'], ['pashan', '爬山'], ['youyong', '游泳'], ['liubing', '溜冰'], ['jiawu', '做家务']];
const OPEN = [[6, '小卖部'], [111, '书店'], [113, '电影'], [61, '游戏库'], [124, '服装店'], [125, '理发店'], [126, '旅行'], [127, '探索'], [53, '跳蚤市场'], [62, '看番'], [58, '上课'], [130, '钓鱼'], [65, '篮球练习'], [67, '羽毛球练习']];
const auto = r => { const t = arr(r.beginTime); return t.length > 1 && num(t[0]) < 2060; };
D.page('actions', {
  tables: ['ActionCfg', 'ActionEvtCfg'], refs: ['MapCfg', 'PersonAttrCfg', 'PersonStateCfg', 'EvtCfg'], table: 'ActionCfg', about: '行动是地点中可点击的卡片，消耗精力等资源并获得效果，执行时可能触发随机剧情。', namePh: '输入行动名称',
  list: { unit: '行动', add: '新建行动', glyph: 'steps', name: r => r.name, group: (r, P) => num(r.map) ? P.name('MapCfg', r.map) : '未放置', sort: (a, b) => num(a.map) - num(b.map) || num(a.id) - num(b.id), pic: r => D.img([first(r.icon)], 'li-pic icon'), note: (r, P) => [arr(r.cost).map(c => costName(c[0]) + ' ' + num(c[1])).join('、'), gains(r.effect).map(e => P.name('PersonAttrCfg', e[2]) + ' ' + D.logic.signed(e[3])).join('、')].filter(Boolean).join(' → '),
    make: () => ({ name: '新行动', type: 0, map: 2, cost: [[7, 10]], cnt: 1, effect: [[1, 1, 1, 2]], icon: 'action/img_star', evtId: 0, evtType: 0, minigameId: 0, funcId: 0, unlock: [], interactable: [], disableTxt: [], beginTime: [2001, 9], endTime: [], needExp: 0, expReward: [], next: 0, label: 30001, attrs: ['1'], bg: 0, tag: '', anime: '', audio: 0 }),
    copied(P, k, row) { const e = P.s.get('ActionEvtCfg', row.id); if (e) P.s.add('ActionEvtCfg', { evts: e.evts, rate: e.rate }, k); }, removed(P, ids) { for (const id of ids) if (P.s.mine('ActionEvtCfg', id)) P.s.remove('ActionEvtCfg', id); } },
  // 收益图标按效果自动填写。提示文字跟着各自的条件走：删除、移动条件时，其余条件的提示不变
  after(P, r) {
    if (!r || P.readOnly || !P.s.mine('ActionCfg', P.id)) return; const want = [...new Set(gains(r.effect).map(e => String(num(e[2]))))], rows = arr(r.interactable), tips = arr(r.disableTxt), was = P.tipsOf?.id === P.id && P.tipsOf.tips === r.disableTxt ? P.tipsOf : null;
    const next = rows.map((x, i) => { const k = was && (was.rows.length !== rows.length || was.rows.includes(x)) ? was.rows.indexOf(x) : i; return (k < 0 ? '' : tips[k]) || ''; }); P.tipsOf = { id: P.id, rows, tips: r.disableTxt };
    if (JSON.stringify(want) !== JSON.stringify(arr(r.attrs).map(String)) || JSON.stringify(next) !== JSON.stringify(tips)) { const id = P.id; queueMicrotask(() => P.follow('ActionCfg', id, { attrs: want, disableTxt: next })); }
  },
  edit(P, r, F) {
    const s = P.s, ev = s.get('ActionEvtCfg', r.id), E = ev ? P.form('ActionEvtCfg', r.id, F.ro) : null, panel = [1, 2].includes(num(r.type)), begin = auto(r) ? C.fromMonth(r.beginTime) : 0, end = arr(r.endTime).length ? C.fromMonth(r.endTime) - 1 : 60;
    const joined = begin || Object.values(s.all('ActionCfg')).some(x => num(x.next) === num(r.id)), home = num(r.map) === 1;
    return (num(r.map) || F.ro ? '' : `<div class="alert">${ico('warn')}<div>未选择地点，任何界面都不会显示该行动。</div></div>`) + (joined || F.ro ? '' : `<div class="alert soft">${ico('info')}<div>该行动不会自动出现，需要在剧情效果中使用“添加行动”加入。</div></div>`)
      + F.group(F.pick('map', '地点', 'MapCfg', { clear: false }), F.seg('type', '类型', KIND, { value: num(r.type) === 2 ? 1 : num(r.type) }), panel ? F.drop('funcId', '打开的界面', OPEN) : F.drop('cnt', '可执行次数', TIMES), F.drop('label', '分类标签', LABEL)) + F.image('icon', '图标', { w: 84, h: 84, prefix: 'action/' })
      + (panel ? '' : F.sec('花费与效果') + F.table('cost', '每次花费', [{ i: 0, label: '资源', options: COST }, { i: 1, label: '数量', min: 0 }], { add: '添加花费', blank: [30, 5], max: 3, pickFirst: false, empty: '无花费' }) + F.effect('effect', '执行后的效果'))
      + (panel ? '' : F.sec('剧情') + F.pick('evtId', '固定剧情', 'EvtCfg', { empty: '无', note: num(r.evtId) ? '每次执行都会播放，不再抽取随机剧情' : '' }) + (num(r.evtId) ? '' : ev ? E.num('rate', '随机剧情触发概率', { slider: true, pct: true, min: 0, max: 100, step: 5, unit: '%' }) + E.picks('evts', '随机剧情', 'EvtCfg', { note: '每段剧情每局仅触发一次' }) : F.ro ? '' : `<button type="button" class="tb-add" data-do="ac-evt">${ico('plus')}添加随机剧情</button>`))
      + F.sec('出现') + F.wrap('自动出现时间', (begin ? P.strip({ at: F.at('beginTime'), from: begin, to: Math.max(begin, end), ro: F.ro }) : '') + (F.ro ? begin ? '' : '不自动出现' : `<label class="tg"><input type="checkbox" data-ac-auto ${begin ? 'checked' : ''}><span><b>到达指定时间后自动出现</b></span></label>`), { cls: 'wide', note: begin ? `${C.full(begin)}${end < 60 ? ' 至 ' + C.full(end) : ' 起'}` : '' }) + F.cond('unlock', '显示条件', { empty: '始终显示' }) + (home ? '' : F.cond('interactable', '可执行条件', { empty: '始终可执行', note: '不满足时卡片变灰' }) + arr(r.interactable).map((_, i) => F.text('disableTxt.' + i, `第 ${i + 1} 条未满足时的提示`, { ph: '例如：开学后再来' })).join(''))
      + (panel ? '' : F.sec('精通') + F.group(F.drop('needExp', '精通所需次数', [[0, '无精通'], [5, '5 次'], [10, '10 次']]), num(r.needExp) ? F.pick('next', '精通后升级为', 'ActionCfg', { empty: '不升级', title: '选择行动' }) : '') + (num(r.needExp) ? F.effect('expReward', '精通奖励') : '') + F.sec('执行过程') + F.group(F.text('tag', '进度文字动词', { ph: '例如：吃', max: 4 }), F.drop('anime', '动画', ANIME)));
  },
  cal: { beginTime(P, a, b) { P.s.set('ActionCfg', P.id, 'beginTime', C.month(a)); P.s.set('ActionCfg', P.id, 'endTime', b >= 60 ? [] : C.month(b + 1)); } },
  bind(P) { P.root.addEventListener('change', e => { if (e.target.dataset?.acAuto === undefined) return; P.s.edit('修改出现时间', () => { P.s.set('ActionCfg', P.id, 'beginTime', e.target.checked ? [2001, 9] : []); P.s.set('ActionCfg', P.id, 'endTime', []); }); }); },
  side(P, r) {
    const ev = P.s.get('ActionEvtCfg', r.id), n = arr(ev?.evts).length, rate = num(ev?.rate);
    return `<header class="b-hd"><h2>行动卡</h2></header><div class="b-bd"><div class="acd${num(r.type) === 3 ? ' love' : ''}"><div class="acd-i">${D.img([first(r.icon)])}</div><strong>${esc(r.name || '')}</strong><p>${gains(r.effect).slice(0, 3).map(e => `<span>${icon(P, e[2])}<b class="num">${D.logic.signed(e[3])}</b></span>`).join('') || '&nbsp;'}</p><em>${arr(r.cost).map(c => `${icon(P, c[0])}<b class="num">${num(c[1])}</b>`).join(' ') || '免费'}</em></div><dl class="facts"><dt>进度文字</dt><dd>正在${esc(first(r.tag) || '')}${esc(r.name || '')}……</dd><dt>次数</dt><dd>${esc(TIMES.find(([k]) => k === num(r.cnt))?.[1] || num(r.cnt))}</dd>${n && !num(r.evtId) ? `<dt>随机剧情</dt><dd>${n} 段，执行 5 次至少触发 1 段的概率约 ${Math.round((1 - (1 - Math.min(1, rate)) ** 5) * 100)}%</dd>` : ''}</dl></div>`;
  },
  acts: { 'ac-evt': async P => { const v = await D.pickRecord(P.s, 'EvtCfg', { title: '选择随机剧情', many: true }); if (v?.length) P.s.add('ActionEvtCfg', { evts: v, rate: .7 }, P.id); } },
});

/* ── 探索 ── 探索树的一个项目，花探索点点亮 */
D.page('explorations', {
  tables: ['ExploreCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg', 'PersonCfg', 'EvtCfg'], table: 'ExploreCfg', nameKey: 'title', about: '探索项目由玩家花费探索点点亮，提供永久加成、新功能或一段新剧情。', namePh: '输入项目名称',
  list: { unit: '探索项目', add: '新建项目', glyph: 'target', name: r => r.title, group: r => `第 ${num(r.lv)} 层`, sort: (a, b) => num(a.lv) - num(b.lv) || num(a.id) - num(b.id), pic: (r, P) => first(r.icon) ? D.img([first(r.icon)], 'li-pic icon') : D.pic(P.s, 'PersonCfg', r.roleId, 'li-pic round'), note: (r, P) => first(r.effectDesc) || P.brief('effect', r.effect, 2), make: () => ({ title: '新项目', lv: 1, appearCond: [], unlockCond: [], need: 1, btn: '尝试', desc: '', effect: [[1, 11, 1, 2]], effectDesc: '', icon: 'action/img_star', roleId: 0 }) },
  edit(P, r, F) {
    const story = arr(r.effect).some(e => [50, 101, 40].includes(num(e[0]))), face = !first(r.icon);
    return F.seg('lv', '层级', [[1, '第 1 层'], [2, '第 2 层'], [3, '第 3 层']], { note: ['玩家至少花费 1 点即可点亮', '需先点亮上方 2 个项目，玩家至少花费 3 点', '需先点亮上方 2 个第 2 层项目，玩家至少花费 7 点'][num(r.lv) - 1] || '' }) + F.group(F.num('need', '消耗探索点', { min: 0, max: 9 }), F.text('btn', '按钮文字', { max: 4, ph: '例如：尝试' }))
      + F.group(F.image('icon', '图标', { w: 84, h: 84, prefix: 'action/', empty: '使用头像' }), face ? F.pick('roleId', '显示的头像', 'PersonCfg') : '') + F.area('desc', '说明', { rows: 2, note: '鼠标悬停时显示' })
      + F.effect('effect', '点亮后的效果') + F.text('effectDesc', '效果说明', { ph: story ? '建议填写，此类效果没有自动说明' : '留空时自动生成' }) + F.cond('appearCond', '出现条件', { empty: '始终显示' }) + F.cond('unlockCond', '可点亮条件', { empty: '无限制', note: '不满足时显示但不可点亮' });
  },
  side(P, r) {
    const lv = num(r.lv), all = Object.values(P.s.all('ExploreCfg')); return `<header class="b-hd"><h2>探索树</h2></header><div class="b-bd"><div class="tree">${[1, 2, 3].map(k => `<div class="${k === lv ? 'on' : ''}"><span>第 ${k} 层</span><i>${Array.from({ length: Math.min(12, all.filter(x => num(x.lv) === k).length) }, () => '<u></u>').join('')}</i><b class="num">${all.filter(x => num(x.lv) === k).length}</b></div>`).join('')}</div><div class="ex-r"><span>${first(r.icon) ? D.img([first(r.icon)]) : D.pic(P.s, 'PersonCfg', r.roleId)}</span><div><strong>${esc(r.title || '')}</strong><small>${esc(first(r.effectDesc) || P.brief('effect', r.effect, 3))}</small></div><em>${esc(first(r.btn) || '')}</em></div></div>`;
  },
});

/* ── 帮助同学 ── 教室里贴出的求助纸条 */
const PAY = [[7, '精力'], [301, '动力'], [11, '热情'], [0, '心情'], [30, '零花钱']];
D.page('friend-requests', {
  tables: ['FriendRequestCfg'], refs: ['PersonCfg', 'PersonAttrCfg', 'PersonStateCfg', 'ItemCfg', 'BookCfg'], table: 'FriendRequestCfg', nameKey: null, about: '同学会在教室贴出求助。主角付出资源提供帮助后获得信任。',
  list: { unit: '求助', add: '新建求助', glyph: 'chat', name: r => first(r.desc), group: (r, P) => P.name('PersonCfg', r.npc), sort: (a, b) => num(a.npc) - num(b.npc) || num(a.id) - num(b.id), pic: (r, P) => D.pic(P.s, 'PersonCfg', r.npc, 'li-pic round'), note: r => [gradeText(gradesOf(r.appearCond)), '信任 ' + D.logic.signed(r.effect)].filter(Boolean).join(' · '), make: () => ({ npc: 101, desc: '', txt: '帮忙', resultTxt: '谢谢你！', cost: [[1, 1, 7, -10]], effect: 10, interactCond: [[4, 1, 7, 10]], appearCond: [[1, 12, 101, 7, 9]], weight: 10 }) },
  head: (P, r) => `<h2 class="b-name">${esc(P.name('PersonCfg', r.npc))}的求助</h2>`,
  // 资源是否足够要写进条件，游戏不会自动检查。只管自动写入的那一条，另外添加的资源条件保持原样
  after(P, r) {
    if (!r || P.readOnly || !P.s.mine('FriendRequestCfg', P.id)) return; const c = arr(r.cost)[0], want = c ? [4, 1, num(c[2]), Math.abs(num(c[3]))] : null, was = P.payOf?.id === P.id ? P.payOf.want : null, same = (a, b) => JSON.stringify(a) === JSON.stringify(b), rows = arr(r.interactCond); P.payOf = { id: P.id, want };
    let next = was && !same(was, want) ? rows.filter(x => !same(arr(x).map(num), was)) : rows; if (want && !next.some(x => num(x[0]) === 4 && num(x[1]) === 1 && num(x[2]) === want[2] && num(x[3]) >= want[3])) next = [want, ...next];
    if (!same(next, rows)) { const id = P.id; queueMicrotask(() => P.follow('FriendRequestCfg', id, { interactCond: next })); }
  },
  edit(P, r, F) {
    const n = strip(first(r.desc) || '').length, len = strip(first(r.resultTxt) || '').length; return (num(r.weight) > 0 ? '' : `<div class="alert">${ico('warn')}<div>出现权重必须大于 0，否则可能导致游戏停止响应。</div></div>`) + F.pick('npc', '求助人物', 'PersonCfg', { clear: false }) + F.area('desc', '求助内容', { rows: 2, note: `${n} 字，建议不超过 18 字` }) + F.group(F.text('txt', '按钮文字', { max: 4 }), F.text('resultTxt', '帮助后的回应', { note: `${len} 字，留空则不显示` }))
      + F.sec('付出与回报') + F.group(F.drop('cost.0.2', '付出的资源', PAY), F.num('cost.0.3', '数量', { neg: true, min: 0, max: 100 }), F.num('effect', '获得信任', { min: -50, max: 100, step: 5 })) + F.cond('interactCond', '可帮助条件', { note: '自动检查资源是否足够' }) + F.sec('出现') + F.grades('appearCond', '出现年级') + F.num('weight', '出现权重', { slider: true, min: 1, max: 50, note: '原版均为 10，数值越高越容易出现' });
  },
  side(P, r) { const set = gradesOf(r.appearCond) || [], all = Object.values(P.s.all('FriendRequestCfg')), g = set[Math.floor(set.length / 2)] ?? 7, pool = all.filter(x => gradesOf(x.appearCond)?.includes(g)).reduce((n, x) => n + num(x.weight), 0) || 1; return `<header class="b-hd"><h2>求助纸条</h2></header><div class="b-bd"><div class="fr"><div class="fr-h">${D.pic(P.s, 'PersonCfg', r.npc)}</div><p>${esc(first(r.desc) || '')}</p><em>${esc(first(r.txt) || '')}</em></div>${first(r.resultTxt) ? `<div class="fr-b">${esc(first(r.resultTxt))}<span>信任 ${D.logic.signed(r.effect)}</span></div>` : ''}<p class="fd-n solo">${set.length ? `${C.grades[g]}时抽中该求助的概率约 ${Math.max(.1, Math.round(num(r.weight) / pool * 1000) / 10)}%` : '未设置出现年级'}</p></div>`; },
});
})();
