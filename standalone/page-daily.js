/* 日常：行动、探索、帮助同学 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip, calendar: C, sr } = D, { gradesOf, gradeText } = D.bench, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [];
const COST = [[7, '精力'], [30, '零花钱'], [11, '热情'], [0, '心情'], [301, '动力'], [3, '信任']], costName = v => COST.find(([k]) => k === num(v))?.[1] || '资源';
const gains = r => arr(r).filter(e => num(e[0]) === 1 && [1, 11].includes(num(e[1])));
const icon = (P, id) => D.pic(P.s, 'PersonAttrCfg', id, 'tk-pic');
const note = t => `<span class="note">${t}</span>`, plus = (...list) => list.map(([l, a, v]) => [l, [1, 1, a, v]]);

/* ── 行动 ── 地点里的一张行动卡：花什么、得到什么、会遇到什么剧情 */
const KIND = [[0, '普通'], [4, '兼职'], [3, '约会'], [1, '打开界面']], LABEL = [[0, '不分类'], [30001, '智力'], [30002, '情商'], [30003, '体魄'], [30004, '兼职'], [30005, '美食'], [30006, '恋爱'], [30099, '其他']];
const TIMES = [[0, '不限次数'], [1, '每回合 1 次'], [2, '每回合 2 次'], [3, '每回合 3 次'], [-2, '每 2 回合 1 次'], [-3, '每 3 回合 1 次'], [-4, '每 4 回合 1 次']];
const ANIME = [['', '显示行动图标'], ['zixi', '自习'], ['zazhi', '看杂志'], ['liaotian', '聊天'], ['changge', '唱歌'], ['paobu', '跑步'], ['pashan', '爬山'], ['youyong', '游泳'], ['liubing', '溜冰'], ['jiawu', '做家务'], ['chonglang', '上网'], ['tushu', '整理图书'], ['baifang', '摆放货物'], ['paifa', '派发传单'], ['jiezhang', '结账'], ['tuixiao', '推销'], ['banyan', '扮演人偶'], ['yanjiang', '演讲'], ['canguan', '参观'], ['beike', '捡贝壳']];
const OPEN = [[6, '小卖部'], [111, '书店'], [113, '电影'], [61, '游戏库'], [124, '服装店'], [125, '理发店'], [126, '旅行'], [127, '探索'], [53, '跳蚤市场'], [62, '看番'], [58, '上课'], [130, '钓鱼'], [65, '篮球练习'], [67, '羽毛球练习'], [129, '哲学思辨']], OTHER = { 7: '交涉', 64: '写日记', 105: '反思', 108: '座右铭', 112: '社交圈', 116: '请求', 118: '新年计划', 121: '收藏', 131: '社团', 401: '企鹅空间', 402: '打电话', 403: '看电视', 63: '做手工' };
/* 原版中另有少数写法，列表里没有时按含义显示，不出现内部编号 */
const listed = (list, v, name) => !v || list.some(([k]) => k === v) ? list : [...list, [v, name]];
const auto = r => { const t = arr(r.beginTime); return t.length > 1 && num(t[0]) < 2060; };
/* 原版中最常用的效果与条件，点一下就加上，数值在句子里改 */
const GAIN = { 0: plus(['智力', 1, 2], ['情商', 2, 2], ['体魄', 4, 2], ['零花钱', 30, 5], ['心情', 0, 5]), 4: plus(['零花钱', 30, 20], ['智力', 1, 5], ['情商', 2, 5], ['体魄', 4, 5]), 3: plus(['亲密度', 520, 5], ['心情', 0, 10], ['情商', 2, 5], ['体魄', 4, 5]) };
const SHOW = [['指定年级', [1, 12, 1, 7]], ['寒暑假', [2, 8, 1]], ['有恋人', [52, 1, 1]]], ABLE = [['主角属性', [4, 1, 1, 100]], ['心情', [4, 1, 0, 10]], ['上学期间', [2, 8, -1]]];
/* 每条执行条件的右侧是它未满足时显示的提示 */
const hinted = F => i => `<input class="ac-hint" data-set="${esc(F.at('disableTxt.' + i))}" data-kind="text" value="${esc(first(arr(F.row.disableTxt)[i]) || '')}" placeholder="未满足时的提示" aria-label="第 ${i + 1} 条未满足时的提示" ${F.ro ? 'disabled' : ''}>`;
D.page('actions', {
  tables: ['ActionCfg', 'ActionEvtCfg'], refs: ['MapCfg', 'PersonAttrCfg', 'PersonStateCfg', 'EvtCfg'], table: 'ActionCfg', about: '行动是地点中可点击的卡片，消耗精力等资源并获得效果，执行时可能触发随机剧情。', namePh: '输入行动名称',
  list: { unit: '行动', add: '新建行动', glyph: 'steps', name: r => r.name, group: (r, P) => num(r.map) ? P.name('MapCfg', r.map) : '未放置', sort: (a, b) => num(a.map) - num(b.map) || num(a.id) - num(b.id), pic: r => D.img([first(r.icon)], 'li-pic icon') || `<i class="li-pic icon blank">${ico('steps')}</i>`, note: (r, P) => [arr(r.cost).map(c => costName(c[0]) + ' ' + num(c[1])).join('、'), gains(r.effect).map(e => P.name('PersonAttrCfg', e[2]) + ' ' + D.logic.signed(e[3])).join('、')].filter(Boolean).join(' → '),
    make: () => ({ name: '新行动', type: 0, map: 2, cost: [[7, 10]], cnt: 1, effect: [[1, 1, 1, 2]], icon: 'action/img_star', evtId: 0, evtType: 0, minigameId: 0, funcId: 0, unlock: [], interactable: [], disableTxt: [], beginTime: [2001, 9], endTime: [], needExp: 0, expReward: [], next: 0, label: 30001, attrs: ['1'], bg: 0, tag: '', anime: '', audio: 0 }),
    copied(P, k, row) { const e = P.s.get('ActionEvtCfg', row.id); if (e) P.s.add('ActionEvtCfg', { evts: e.evts, rate: e.rate }, k); }, removed(P, ids) { for (const id of ids) if (P.s.mine('ActionEvtCfg', id)) P.s.remove('ActionEvtCfg', id); } },
  // 收益图标按效果自动填写。提示文字跟着各自的条件走：删除、移动条件时，其余条件的提示不变
  after(P, r) {
    if (!r || P.readOnly || !P.s.mine('ActionCfg', P.id)) return; const want = [...new Set(gains(r.effect).map(e => String(num(e[2]))))], rows = arr(r.interactable), tips = arr(r.disableTxt), was = P.tipsOf?.id === P.id && P.tipsOf.tips === r.disableTxt ? P.tipsOf : null;
    const next = rows.map((x, i) => { const k = was && (was.rows.length !== rows.length || was.rows.includes(x)) ? was.rows.indexOf(x) : i; return (k < 0 ? '' : tips[k]) || ''; }); P.tipsOf = { id: P.id, rows, tips: r.disableTxt };
    if (JSON.stringify(want) !== JSON.stringify(arr(r.attrs).map(String)) || JSON.stringify(next) !== JSON.stringify(tips)) { const id = P.id; queueMicrotask(() => P.follow('ActionCfg', id, { attrs: want, disableTxt: next })); }
  },
  edit(P, r, F) {
    const s = P.s, ev = s.get('ActionEvtCfg', r.id), E = ev ? P.form('ActionEvtCfg', r.id, F.ro) : null, panel = [1, 2].includes(num(r.type)), begin = auto(r) ? C.fromMonth(r.beginTime) : 0, end = arr(r.endTime).length ? C.fromMonth(r.endTime) - 1 : 60, dis = F.ro ? 'disabled' : '', needs = [0, 5, 10, ...[0, 5, 10].includes(num(r.needExp)) ? [] : [num(r.needExp)]];
    const from = Object.values(s.all('ActionCfg')).find(x => num(x.next) === num(r.id)), gained = from ? note(`精通“${esc(strip(from.name))}”后出现`) : F.ro ? '' : note('需要在剧情效果中使用“添加行动”加入');
    return sr.all({ key: 'form' }, sr.top(F.image('icon', '', { w: 86, h: 86, prefix: 'action/' }), F.seg('type', '', KIND, { value: num(r.type) === 2 ? 1 : num(r.type) }), [F.pick('map', '地点', 'MapCfg', { clear: false, empty: '选择地点' }), F.drop('label', '分类标签', LABEL, { def: 0 })], num(r.map) || F.ro ? '' : '<p class="note bad" data-key="nowhere">未选择地点，任何界面都不会显示该行动。</p>'),
      panel ? sr('open', '打开的界面', F.drop('funcId', '', listed(OPEN, num(r.funcId), OTHER[num(r.funcId)] || '其他界面'), { ph: '选择界面' })) : [
        sr('cost', '每次花费', F.table('cost', '', [{ i: 0, options: COST }, { i: 1, min: 0 }], { add: '添加花费', blank: [30, 5], max: 3, pickFirst: false, empty: '无花费' })), sr('cnt', '执行次数', F.drop('cnt', '', listed(TIMES, num(r.cnt), num(r.cnt) < 0 ? `每 ${-num(r.cnt)} 回合 1 次` : `每回合 ${num(r.cnt)} 次`), { def: 0 })),
        sr('effect', '执行效果', F.effect('effect', '', { quick: GAIN[num(r.type)] || GAIN[0] })),
        sr('random', '随机剧情', [num(r.evtId) ? note(arr(ev?.evts).length ? `已指定固定剧情，不抽取这 ${ev.evts.length} 段随机剧情` : '已指定固定剧情') : ev && (arr(ev.evts).length || !F.ro) ? E.picks('evts', '', 'EvtCfg', { cls: 'grow' }) + E.num('rate', '概率', { pct: true, min: 0, max: 100, step: 5, unit: '%' }) : F.ro ? note('无') : `<button type="button" class="tb-add" data-do="ac-evt">${ico('plus')}添加随机剧情</button>`], { tip: '每次执行时按概率抽取，每段剧情每局仅触发一次' }),
        sr('fixed', '固定剧情', F.pick('evtId', '', 'EvtCfg', { empty: '不指定' }), { tip: '每次执行都会播放，不再抽取随机剧情' })],
      sr('time', '出现方式', [`<span class="seg" role="group" aria-label="出现方式"><button type="button" data-do="ac-auto" data-v="1" aria-pressed="${!!begin}" ${dis}>按时间自动出现</button><button type="button" data-do="ac-auto" data-v="0" aria-pressed="${!begin}" ${dis}>由剧情添加</button></span>${begin ? note(`${C.full(begin)}${end < 60 ? ' 至 ' + C.full(end) : ' 起'}`) : gained}${begin ? `<div class="fd wide" data-key="beginTime" data-hot="${esc(F.at('beginTime'))}"><div class="fd-c">${P.strip({ at: F.at('beginTime'), from: begin, to: Math.max(begin, end), ro: F.ro })}</div></div>` : ''}`]),
      sr('show', '显示条件', F.cond('unlock', '', { empty: '始终显示', quick: SHOW })), num(r.map) === 1 ? '' : sr('able', '执行条件', F.cond('interactable', '', { empty: '始终可执行', quick: ABLE, beside: hinted(F) }), { tip: '不满足时卡片变灰，并显示右侧的提示' }),
      panel ? '' : [sr('need', '精通', [F.seg('needExp', '', needs.map(n => [n, n ? n + ' 次' : '无'])), num(r.needExp) ? num(r.next) < 0 ? F.pick('next', '精通后升级为', 'ActionCfg', { title: '选择行动', clear: false, nojump: true }).replace(esc(P.name('ActionCfg', r.next)), '不升级') : F.pick('next', '精通后升级为', 'ActionCfg', { empty: '不升级', title: '选择行动' }) : ''], { tip: '执行达到所选次数后获得精通奖励' }), num(r.needExp) ? sr('reward', '精通奖励', F.effect('expReward', '', { quick: GAIN[num(r.type)] || GAIN[0] })) : '',
        sr('run', '执行过程', [F.wrap('', `<label class="ac-say">正在<input data-set="${esc(F.at('tag'))}" data-kind="text" value="${esc(first(r.tag) || '')}" placeholder="动词" maxlength="4" aria-label="进度文字动词" ${dis}><span>${esc(strip(r.name) || '')}……</span></label>`, { path: 'tag' }), F.drop('anime', '动画', listed(ANIME, first(r.anime), '自定义动画'), { def: '' })], { tip: '执行时显示的进度文字与动画' })]);
  },
  /* 逐条填写提示：回车到下一条 */
  bind(P) { P.root.addEventListener('keydown', e => { if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229 || !e.target.matches?.('.ac-hint')) return; const all = [...P.root.querySelectorAll('.ac-hint')]; all[all.indexOf(e.target) + 1]?.focus(); }); },
  cal: { beginTime(P, a, b) { P.s.set('ActionCfg', P.id, 'beginTime', C.month(a)); P.s.set('ActionCfg', P.id, 'endTime', b >= 60 ? [] : C.month(b + 1)); } },
  side(P, r) {
    const ev = P.s.get('ActionEvtCfg', r.id), n = arr(ev?.evts).length, rate = num(ev?.rate);
    return `<header class="b-hd"><h2>行动卡</h2></header><div class="b-bd"><div class="acd${num(r.type) === 3 ? ' love' : ''}"><div class="acd-i">${D.img([first(r.icon)])}</div><strong>${esc(r.name || '')}</strong><p>${gains(r.effect).slice(0, 3).map(e => `<span>${icon(P, e[2])}<b class="num">${D.logic.signed(e[3])}</b></span>`).join('') || '&nbsp;'}</p><em>${arr(r.cost).map(c => `${icon(P, c[0])}<b class="num">${num(c[1])}</b>`).join(' ') || '免费'}</em></div><dl class="facts"><dt>进度文字</dt><dd>正在${esc(first(r.tag) || '')}${esc(r.name || '')}……</dd><dt>次数</dt><dd>${esc(TIMES.find(([k]) => k === num(r.cnt))?.[1] || num(r.cnt))}</dd>${n && !num(r.evtId) ? `<dt>随机剧情</dt><dd>${n} 段，执行 5 次至少触发 1 段的概率约 ${Math.round((1 - (1 - Math.min(1, rate)) ** 5) * 100)}%</dd>` : ''}</dl></div>`;
  },
  acts: {
    /* 改为由剧情添加后再改回，原来的起止时间仍在 */
    'ac-auto'(P, b) { const id = P.id, r = P.s.get('ActionCfg', id), on = b.dataset.v === '1', kept = P.times ||= {}; if (on === auto(r)) return; if (!on) kept[id] = [r.beginTime, arr(r.endTime)]; const [a, z] = on ? kept[id] || [[2001, 9], []] : [[], []]; P.s.edit('修改出现时间', () => { P.s.set('ActionCfg', id, 'beginTime', a); P.s.set('ActionCfg', id, 'endTime', z); }); },
    'ac-evt': async P => { const v = await D.pickRecord(P.s, 'EvtCfg', { title: '选择随机剧情', many: true }); if (v?.length) P.s.add('ActionEvtCfg', { evts: v, rate: .7 }, P.id); },
  },
});

/* ── 探索 ── 探索树的一个项目，花探索点点亮 */
D.page('explorations', {
  tables: ['ExploreCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg', 'PersonCfg', 'EvtCfg'], table: 'ExploreCfg', nameKey: 'title', about: '探索项目由玩家花费探索点点亮，提供永久加成、新功能或一段新剧情。', namePh: '输入项目名称',
  list: { unit: '探索项目', add: '新建项目', glyph: 'target', name: r => r.title, group: r => `第 ${num(r.lv)} 层`, sort: (a, b) => num(a.lv) - num(b.lv) || num(a.id) - num(b.id), pic: (r, P) => first(r.icon) ? D.img([first(r.icon)], 'li-pic icon') : D.pic(P.s, 'PersonCfg', r.roleId, 'li-pic round'), note: (r, P) => first(r.effectDesc) || P.brief('effect', r.effect, 2), make: () => ({ title: '新项目', lv: 1, appearCond: [], unlockCond: [], need: 1, btn: '尝试', desc: '', effect: [[1, 11, 1, 2]], effectDesc: '', icon: 'action/img_star', roleId: 0 }) },
  edit(P, r, F) {
    const story = arr(r.effect).some(e => [50, 101, 40].includes(num(e[0]))), face = !first(r.icon), image = F.image('icon', '', { w: 86, h: 86, prefix: 'action/', empty: '选择图标' });
    return sr.all({ key: 'form' }, sr.top(face && num(r.roleId) ? image.replace(/<span>.*?<\/span>/, () => D.pic(P.s, 'PersonCfg', r.roleId)) : image, F.seg('lv', '', [[1, '第 1 层', '玩家至少花费 1 点即可点亮'], [2, '第 2 层', '需先点亮上方 2 个项目，玩家至少花费 3 点'], [3, '第 3 层', '需先点亮上方 2 个第 2 层项目，玩家至少花费 7 点']]), F.area('desc', '', { rows: 2, ph: '项目说明，悬停时显示' })),
      face ? sr('face', '显示头像', F.pick('roleId', '', 'PersonCfg', { empty: '选择人物' }), { tip: '未选择图标时显示人物头像' }) : '',
      sr('need', '消耗点数', [F.num('need', '', { min: 0, max: 9, unit: '探索点' }), F.text('btn', '按钮文字', { max: 4, ph: '例如：尝试', cls: 'w4' })]),
      sr('effect', '点亮效果', F.effect('effect', '', { quick: [['精力恢复', [1, 1, 8, 10]], ['每回合信任', [1, 11, 3, 3]], ['每回合智力', [1, 11, 1, 5]], ['解锁功能', [101, 1, 53]]] })), sr('say', '效果说明', F.text('effectDesc', '', { cls: 'wide', ph: story ? '建议填写，此类效果没有自动说明' : '留空时自动生成' })),
      sr('appear', '出现条件', F.cond('appearCond', '', { empty: '始终显示', quick: [['指定年级', [1, 12, 101, 7, 12]], ['文科', [1, 98, 1]], ['理科', [1, 98, 2]]] })), sr('gate', '点亮条件', F.cond('unlockCond', '', { empty: '无限制' }), { tip: '不满足时显示但不可点亮' }));
  },
  side(P, r) {
    const lv = num(r.lv), all = Object.values(P.s.all('ExploreCfg')); return `<header class="b-hd"><h2>探索树</h2></header><div class="b-bd"><div class="tree">${[1, 2, 3].map(k => `<div class="${k === lv ? 'on' : ''}"><span>第 ${k} 层</span><i>${all.filter(x => num(x.lv) === k).sort((a, b) => num(a.id) - num(b.id)).map(x => `<button type="button" data-do="ex-go" data-id="${x.id}" data-key="${x.id}"${String(x.id) === P.id ? ' class="now"' : ''} data-tip="${esc(strip(x.title) || '未命名')}" aria-label="${esc(strip(x.title) || '未命名')}"></button>`).join('')}</i><b class="num">${all.filter(x => num(x.lv) === k).length}</b></div>`).join('')}</div><div class="ex-r"><span>${first(r.icon) ? D.img([first(r.icon)]) : D.pic(P.s, 'PersonCfg', r.roleId)}</span><div><strong>${esc(r.title || '')}</strong><small>${esc(strip(first(r.effectDesc)) || P.brief('effect', r.effect, 3))}</small></div><em>${esc(first(r.btn) || '')}</em></div></div>`;
  },
  acts: { 'ex-go'(P, b) { const id = b.dataset.id; if (id === P.id) return; P.ui.q = ''; P.ui.source.main = P.s.mine('ExploreCfg', id) ? 'mine' : 'native'; P.select(id); } },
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
    const n = strip(first(r.desc) || '').length;
    return sr.all({ key: 'form' }, sr('who', '求助人物', F.pick('npc', '', 'PersonCfg', { clear: false })),
      sr('ask', `求助内容<small class="${n > 18 ? 'bad' : ''}">${n} / 18 字</small>`, F.area('desc', '', { rows: 2, ph: '纸条上的内容，建议不超过 18 字' })), sr('reply', '按钮文字', [F.text('txt', '', { max: 4, ph: '帮忙', cls: 'w4' }), F.text('resultTxt', '帮助后的回应', { cls: 'grow', ph: '留空则不显示' })]),
      sr('pay', '付出与回报', [`<span class="sr-p">${F.drop('cost.0.2', '', PAY)}${F.num('cost.0.3', '', { neg: true, min: 0, max: 100 })}</span>`, F.num('effect', '获得信任', { min: -50, max: 100, step: 5 })]), sr('able', '帮助条件', F.cond('interactCond', '', { quick: [['主角属性', [4, 1, 2, 100]], ['已学会知识', [10, 6, 1106]], ['已持有物品', [60, 1, 1]]] }), { tip: '自动检查资源是否足够' }),
      F.grades('appearCond', '出现年级'), sr('weight', '出现权重', [F.num('weight', '', { slider: true, min: 1, max: 50, cls: 'wide' }), num(r.weight) > 0 ? '' : `<p class="sr-bad">${ico('warn')}出现权重必须大于 0，否则可能导致游戏停止响应。</p>`], { tip: '原版均为 10，数值越高越容易出现' }));
  },
  side(P, r) { const set = gradesOf(r.appearCond) || [], all = Object.values(P.s.all('FriendRequestCfg')), g = set[Math.floor(set.length / 2)] ?? 7, pool = all.filter(x => gradesOf(x.appearCond)?.includes(g)).reduce((n, x) => n + num(x.weight), 0) || 1; return `<header class="b-hd"><h2>求助纸条</h2></header><div class="b-bd"><div class="fr"><div class="fr-h">${D.pic(P.s, 'PersonCfg', r.npc)}</div><p>${esc(first(r.desc) || '')}</p><em>${esc(first(r.txt) || '')}</em></div>${first(r.resultTxt) ? `<div class="fr-b">${esc(first(r.resultTxt))}<span>信任 ${D.logic.signed(r.effect)}</span></div>` : ''}<p class="fd-n solo">${set.length ? `${C.grades[g]}时抽中该求助的概率约 ${Math.max(.1, Math.round(num(r.weight) / pool * 1000) / 10)}%` : '未设置出现年级'}</p></div>`; },
});
})();
