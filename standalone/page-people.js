/* 人物：资料、成长、喜好、服装与表情、立绘大小、恋爱；以及特质、状态与性格、属性 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip, calendar: C, sr } = D, tag = (label, tip) => D.logic.tag(label, { tip }), num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [];
const MOD = p => /^(Mods|Textures|StudentAgeStudio)[\\/]/i.test(p || ''), full = p => !p ? '' : MOD(p) ? p : 'role_full/' + p;
const FACE = 'ModFaceCfg', GROW = 'PersonGrowCfg', faceId = (pid, slot, f) => num(pid) * 1000 + slot * 100 + f;
const GAMES = [[0, '无'], [3, '占卜'], [5, '数独'], [9, '拼图'], [10, '打砖块'], [20, '戳指缝'], [24, '弹钢琴'], [26, '羽毛球'], [28, '卖货'], [46, '神秘'], [48, '简笔画']];
const RANKS = ['垫底', '学渣', '末游', '下游', '中游', '上游', '尖子', '顶尖', '卓越', '学霸', '学神', '传奇'], RANK = [['垫底', '末游', '下游', '中游', '上游', '尖子', '顶尖'].map((l, i) => [i, l]), RANKS.slice(0, 10).map((l, i) => [11 + i, l]), RANKS.map((l, i) => [21 + i, l])];
const SOCIAL = [[0, '普通人物'], [2, '可社交'], [3, '仅男主角可社交'], [4, '仅女主角可社交']], social = r => [2, 3, 4].includes(num(arr(r.init)[0]));
const PAIRS = [['外向', '内向', 'E', 'I'], ['开放', '务实', 'N', 'S'], ['感性', '理性', 'F', 'T'], ['随性', '上进', 'P', 'J']];
const blankGrow = () => ({ attr: [15, 15, 15], grow: Array.from({ length: 12 }, (_, i) => [2 + i, 2 + i, 1 + Math.round(i / 2)]), personalitys: [10, 0, 10, 0, 10, 0, 0, 10], speciality: 0, trait: 0, minigame: 0, state: [], focusAttrId: 1, order: 0, className: [-1, -1, -1, -1], studyRank: [3, 15, 25], ItemPref: Array.from({ length: 11 }, (_, i) => [i + 1, 0]), examRank: [], items: [] });
const ofPerson = (s, table, id) => Object.values(s.all(table)).filter(f => Math.floor(num(f.id) / 1000) === num(id));
const outfits = (s, id) => { const names = s.get('PersonOutfitCfg', id)?.slots || {}, slots = new Set([0, ...Object.keys(names).map(Number), ...ofPerson(s, FACE, id).map(f => Math.floor(num(f.id) % 1000 / 100))]); return [...slots].sort((a, b) => a - b).map(k => [k, names[k]?.name || (k ? '服装 ' + k : '默认服装')]); };
const outfitRow = (s, id) => s.get('PersonOutfitCfg', id) || (s.add('PersonOutfitCfg', { slots: {} }, id), s.get('PersonOutfitCfg', id));

/* ── 立绘预览 ── 用哪张图与游戏的取法一致（RoleMgr.GetExpressionIcon）；原版人物的动态立绘由后端画好一张，没画好就等 */
const FACE_NAMES = () => window.StudentAgeExpressions?.names || [];
/* 游戏在这个学段读表情的哪一格：只有一套立绘的人物，两个学段读的是同一格 */
const iconAt = (p, grade) => (grade ? !arr(p.url2).length : arr(p.url).length > 0) ? 'icon_xx' : 'icon';
function artOf(s, id, grade, slot, f) {
  const p = s.get('PersonCfg', id), path = window.StudentAgeScene.portraitSource({ persons: { [id]: p }, faces: s.all(FACE) }, { id: num(id), grade, cloth: slot, face: f }).path, model = arr(p[grade ? 'l2d2' : 'l2d'])[0], native = model && Object.values(s.orig.PersonCfg || {}).find(r => arr(r[grade ? 'l2d2' : 'l2d']).includes(model));
  if (!native) return path ? { path: full(path) } : null;
  return { path: `portrait-cache/${native.id}-${grade}-${slot}-${f}.png`, ask: { role: native.id, grade, cloth: slot, face: f, gender: num(p.gender) === 2 ? 2 : 1 }, back: full(path) };
}
function showArt(P, box, art) {
  const key = art ? art.path : ''; if (box.dataset.liveArt === key) return; box.dataset.liveArt = key; box.replaceChildren(); if (!art) return; const img = new Image(), seq = box.liveSeq = (box.liveSeq || 0) + 1, live = () => box.isConnected && box.liveSeq === seq; img.alt = ''; let tries = 0;
  img.onerror = async () => { if (!live() || !art.ask) return; try { const r = await D.api('portraits', { projectId: P.s.project.id, ...art.ask }); if (!live()) return; if (r.status === 'ready') { img.onerror = () => { if (art.back) img.src = D.asset(art.back, false); }; img.src = D.asset(art.path, false) + '&v=' + Date.now(); } else if (r.status === 'rendering' && tries++ < 60) setTimeout(() => img.onerror(), 1000); else if (art.back) { img.onerror = null; img.src = D.asset(art.back, false); } } catch { if (art.back) { img.onerror = null; img.src = D.asset(art.back, false); } } };
  img.src = D.asset(art.path, false); box.append(img);
}
const view = P => P.ui.view ||= { grade: 1, slot: 0, face: 0 };

/* ── 逐年成长 ── 三条线，拖点就是改每回合加多少。选中的一条在最前面，各年级的数值列在年级下方，可以直接输入 */
const LINE = [['智力', 'var(--c1)'], ['情商', 'var(--c2)'], ['体魄', 'var(--c4)']];
const CURVE = 158, yearly = g => Array.from({ length: 12 }, (_, i) => arr(g.grow)[i] || arr(g.grow).at(-1) || [0, 0, 0]), grown = (g, k) => num(arr(g.attr)[k]) + yearly(g).reduce((n, r, i) => n + num(r[k]) * (i < 6 ? 4 : 6), 0);
function curve(P, id, ro) {
  const g = P.s.get(GROW, id), rows = yearly(g), now = P.ui.line || 0, top = Math.max(20, Math.ceil(Math.max(...rows.flat().map(num)) / 10) * 10), W = 560, H = CURVE, x = i => 26 + i * (W - 48) / 11, y = v => H - 22 - num(v) / top * (H - 40);
  return `<div class="cv" data-top="${top}" data-id="${id}"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="每回合成长">${[0, .5, 1].map(k => `<line x1="26" x2="${W - 16}" y1="${y(top * k)}" y2="${y(top * k)}" class="cv-g"/><text x="18" y="${y(top * k) + 4}" text-anchor="end">${top * k}</text>`).join('')}${C.grades.slice(1).map((l, i) => `<text x="${x(i)}" y="${H - 4}" text-anchor="middle">${l}</text>`).join('')}${LINE.map((l, k) => [l, k]).sort((a, b) => (a[1] === now) - (b[1] === now)).map(([[, c], k]) => `<g data-key="l${k}" class="${k === now ? 'on' : ''}"><polyline points="${rows.map((r, i) => x(i) + ',' + y(r[k])).join(' ')}" style="stroke:${c}"/>${rows.map((r, i) => `<circle cx="${x(i)}" cy="${y(r[k])}" r="5.5" style="fill:${c}" ${k === now && i === P.ui.year ? 'class="at"' : ''} ${ro ? '' : `data-pt="${i},${k}"`}><title>${C.grades[i + 1]} ${LINE[k][0]} 每回合 +${num(r[k])}</title></circle>`).join('')}</g>`).join('')}</svg><div class="cv-n">${rows.map((r, i) => `<input class="nb-i" data-grow="${i}" value="${D.bench.plainNum(r[now])}" inputmode="decimal" aria-label="${C.grades[i + 1]}每回合增加的${LINE[now][0]}" ${ro ? 'disabled' : ''}>`).join('')}</div></div>`;
}
/* 改某一年级的数值。资料不足十二个年级时，缺少的按最后一个年级补齐 */
function setYear(P, id, i, k, v) { const rows = yearly(P.s.get(GROW, id)).map(r => Array.from({ length: Math.max(3, arr(r).length) }, (_, n) => num(r[n]))); if (rows[i][k] === v) return; rows[i][k] = v; P.s.set(GROW, id, 'grow', rows, { key: 'grow' + id + i + k, label: '调整成长' }); }
/* 下一次修改另算一步撤销 */
const settled = P => { const p = P.s?.past.at(-1); if (p) p.key = null; };
/* 换一条线之前先离开正在写的格子：光标所在的框不随重画更新，会留着上一条线的数值 */
const leave = P => { P.let(); if (document.activeElement?.dataset?.grow !== undefined) document.activeElement.blur(); };
const year = (P, i) => { const n = P.root.querySelector(`[data-grow="${i}"]`); n?.focus({ preventScroll: true }); n?.select(); };

/* ── 恋爱规则 ── 由第三方的拾光工坊恋爱扩展读取，原版游戏不使用。只在插件编辑模式开启，或模组里已有这类配置时显示。
   扩展的算法：年级、关系、好感均达到下限且满足全部前提才能表白；成功率 = 比例 × log2(1 + 数值 ÷ 100)，两项相加后最高 90% */
const RULE = 'PersonRomanceCfg', ruled = P => !!window.STUDIO_WORKSHOP_NAV?.pluginEditing?.() || Object.keys(P.s.local(RULE)).length > 0, NEW_RULE = { enabled: true, male: true, female: true, minGrade: 7, minRelation: 4, minFavor: 0, favorWeight: .18, attrWeight: .3, conditions: [] };
function rules(P, r, F) {
  if (!ruled(P)) return ''; const id = num(r.id), own = P.s.get(RULE, id), G = P.form(RULE, id, F.ro), flag = { on: true, off: false };
  return `<div class="love-own">${F.sec('恋爱规则', '由恋爱扩展读取，玩家同样需要安装')}<label class="fd tg"><input type="checkbox" data-do="pp-rule" ${own ? 'checked' : ''} ${F.ro ? 'disabled' : ''}><span><b>单独配置恋爱规则</b><small>${own ? '安装扩展后替代原版的表白规则，不限制人物性别' : '未配置时沿用原版规则'}</small></span></label>${!own ? '' : G.toggle('enabled', '可恋爱', { ...flag, note: '关闭后无法向该人物表白' }) + (own.enabled !== true ? '' : sr.all(sr('who', '适用主角', [G.toggle('male', '男主角', flag), G.toggle('female', '女主角', flag), own.male || own.female ? '' : '<span class="note bad">尚未选择适用的主角，无法向该人物表白</span>']),
      G.seg('minGrade', '最早年级', [7, 8, 9, 10, 11, 12].map(g => [g, C.grades[g]]), { tip: '到达该年级后才能表白' }), G.group(G.seg('minRelation', '最低关系', [[4, '密友'], [5, '挚友']]), G.num('minFavor', '最低好感', { min: 0, max: 100000, step: 10 })), G.cond('conditions', '表白前提', { empty: '无额外前提' }),
      G.num('favorWeight', '好感影响', { slider: true, pct: true, unit: '%', tip: '好感达到 100 时提供的成功率。成功率随好感和属性增长，增幅逐渐放缓，两项与表白经验相加，最高 90%' }), G.num('attrWeight', '属性影响', { slider: true, pct: true, unit: '%', tip: '欣赏的属性达到 100 时提供的成功率' })))}</div>`;
}

const CLASS = [[-1, '同班', '与主角相同'], ...Array.from({ length: 20 }, (_, i) => [i + 1, i + 1 + ' 班'])], classOf = v => v === undefined || CLASS.some(([k]) => k === num(v)) ? CLASS : [...CLASS, [v, num(v) + ' 班']];

/* ── 五个部分 ── */
const PART = {
  info: ['资料', (P, r, F) => {
    const b = arr(r.birthday), av = num(r.kzoneHeadId);
    /* 姓名在标题处修改。先定是谁，再定怎么称呼，然后才是在游戏里的位置和手机上的资料 */
    return sr.all(F.group(F.seg('gender', '性别', [[1, '男'], [2, '女']]), F.wrap('生日', b.length === 3 ? `<span class="pp-day">${[['年', 1980, 2010], ['月', 1, 12], ['日', 1, 31]].map(([l, a, z], i) => `<span class="nb"><input class="nb-i" data-set="${esc(F.at('birthday.' + i))}" data-kind="num" data-min="${a}" data-max="${z}" value="${num(b[i])}" inputmode="numeric" aria-label="${l}" ${F.ro ? 'disabled' : ''}><small>${l}</small></span>`).join('')}</span>` : F.ro ? '<span class="note">未设置</span>' : `<button type="button" class="tb-add" data-do="put" data-at="${esc(F.at('birthday'))}" data-v="[1995,9,1]">${ico('plus')}设置生日</button>`)),
      F.area('introduction', '介绍', { rows: 2 }), F.group(F.text('nicknames.0', '昵称'), F.text('nicknames.1', '恋爱昵称', { tip: '成为恋人后的称呼' })), num(r.id) === 0 ? '' : F.seg('init.0', '社交', SOCIAL, { value: social(r) ? num(r.init[0]) : 0, tip: '可社交的人物会出现在社交名单中，并可设置性格、成长、喜好与恋爱' }),
      F.group(F.wrap('企鹅头像', `<span class="pk"><button type="button" class="pk-b" data-do="pp-avatar" ${F.ro ? 'disabled' : ''}>${av ? D.pic(P.s, 'KZoneAvatarCfg', av, 'pk-pic') : D.pic(P.s, 'PersonCfg', r.id, 'pk-pic')}<span>${av ? '头像 ' + av : '人物大头照'}</span></button><button type="button" class="icon-button bare" data-do="pp-space" data-tip="打开企鹅空间设置" aria-label="打开企鹅空间设置">${ico('jump')}</button></span>`), F.text('telephone', '电话号码', { max: 20 })), F.text('note', '备注', { tip: '仅在编辑器中显示' }));
  }],
  grow: ['性格与成长', (P, r, F) => {
    const g = P.s.get(GROW, r.id); if (!g) return `<div class="empty"><p>可社交人物需要成长资料。</p>${F.ro ? '' : `<button type="button" class="primary" data-do="pp-grow">添加成长资料</button>`}</div>`; const f = P.form(GROW, r.id, F.ro), pv = arr(g.personalitys), code = PAIRS.map((p, i) => num(pv[i * 2]) >= num(pv[i * 2 + 1]) ? p[2] : p[3]).join('');
    return sr.all(sr('nature', '性格', `<div class="pr">${PAIRS.map(([a, b], i) => { const v = num(pv[i * 2]) - num(pv[i * 2 + 1]); return `<div><span class="${v >= 0 ? 'on' : ''}">${a}</span><input type="range" min="-20" max="20" step="1" value="${-v}" data-pair="${i}" aria-label="${a}与${b}" ${F.ro ? 'disabled' : ''}><span class="${v < 0 ? 'on' : ''}">${b}</span><b class="num">${Math.abs(v)}</b></div>`; }).join('')}</div>`, { more: `<b class="num">${code}</b>` }),
      `<div class="pg" data-key="grow">${LINE.map(([l, c], i) => `<div class="pg-a" data-key="a${i}">${f.num('attr.' + i, '初始' + l, { slider: true, min: 0, max: 200, step: 5 })}<span class="pg-t"><i style="background:${c}"></i>高考时<b class="num">${Math.round(grown(g, i))}</b></span></div>`).join('')}<div class="pg-c" data-key="curve"><div>${tag('每回合成长', F.ro ? '' : '各年级每回合增加的数值。在年级下方输入，或拖动圆点；左右方向键切换年级')}<div class="cv-l" role="group" aria-label="每回合成长的能力">${LINE.map(([l, c], k) => `<button type="button" data-do="pp-line" data-v="${k}" aria-pressed="${k === (P.ui.line || 0)}"><i style="background:${c}"></i>${l}</button>`).join('')}</div>${F.ro ? '' : `<button type="button" class="text-button" data-do="pp-like" data-tip="套用原版人物的初始值与各年级的成长">套用原版</button>`}</div><div>${curve(P, r.id, F.ro)}</div></div></div>`,
      f.group(f.pick('speciality', '初始特性', 'TraitsCfg', { empty: '选择特质', tip: '关系达到挚友时生效' }), f.pick('trait', '至交特质', 'TraitsCfg', { empty: '选择特质', tip: '关系达到至交时获得' })), f.group(f.pick('focusAttrId', '欣赏的属性', 'PersonAttrCfg', { empty: '选择属性', filter: x => [10, 11, 12, 13].includes(num(x.tag)), tip: '主角该属性越高，表白成功率越高' }), f.drop('minigame', '共同游玩', GAMES.some(([k]) => k === num(g.minigame)) ? GAMES : [...GAMES, [num(g.minigame), '插件小游戏 ' + num(g.minigame)]], { tip: '可与主角共同游玩的小游戏' })),
      `<div class="pg pg-m" data-key="study"><i></i>${['小学', '初中', '高中', '分科后'].map(l => `<small>${l}</small>`).join('')}${tag('成绩')}${RANK.map((o, i) => f.drop('studyRank.' + i, '', o)).join('')}<small>与高中相同</small>${tag('班级')}${[0, 1, 2, 3].map(i => f.drop('className.' + i, '', classOf(arr(g.className)[i]), { ph: '未设置' })).join('')}</div>`);
  }],
  like: ['喜好', (P, r, F) => {
    const g = P.s.get(GROW, r.id); if (!g) return PART.grow[1](P, r, F); const f = P.form(GROW, r.id, F.ro), tags = P.s.refRows('ItemTagCfg'), pref = new Map(arr(g.ItemPref).map(x => [num(x[0]), num(x[1])]));
    return sr.all(sr('gift', '礼物喜好', `<div class="gift">${Array.from({ length: 11 }, (_, i) => i + 1).map(t => `<div data-key="t${t}"><span>${esc(D.nameOf(tags[t]) || '分类 ' + t)}</span><span class="seg">${[[2, '最爱'], [1, '喜欢'], [0, '普通'], [-1, '不喜欢']].map(([v, l]) => `<button type="button" data-do="pp-gift" data-t="${t}" data-v="${v}" aria-pressed="${(pref.get(t) ?? 0) === v}" ${F.ro ? 'disabled' : ''}>${l}</button>`).join('')}</span></div>`).join('')}</div>`), f.picks('items', '携带物品', 'ItemCfg / BookCfg', { empty: F.ro ? '无' : '添加物品', tip: '显示在社交页，主角不能重复赠送同一物品' }), f.picks('state', '初始状态', 'PersonStateCfg', { empty: F.ro ? '无' : '添加状态' }));
  }],
  wear: ['服装与表情', (P, r, F) => {
    const s = P.s, v = view(P), list = outfits(s, r.id); if (!list.some(([k]) => k === v.slot)) v.slot = 0; const faces = ofPerson(s, FACE, r.id).filter(f => Math.floor(num(f.id) % 1000 / 100) === v.slot).sort((a, b) => a.id - b.id), live = arr(r.l2d).length || arr(r.l2d2).length;
    const box = (f, g) => { const id = f ? num(f.id) % 100 : 0, path = first(f?.[g ? 'icon' : 'icon_xx']) || (id || v.slot ? '' : first(r[g ? 'url2' : 'url'])); return `<button type="button" class="im-b" data-do="pp-img" data-face="${id}" data-g="${g}" ${F.ro ? 'disabled' : ''}>${path ? D.img([full(path)]) : `<span>${ico('image')}${F.ro ? '' : '选择图片'}</span>`}<small>${g ? '中学' : '小学'}</small></button>`; };
    const card = f => { const id = f ? num(f.id) % 100 : 0; return `<article class="fc${v.face === id ? ' on' : ''}" data-key="f${id}" data-do="pp-see" data-face="${id}"><div class="fc-i">${box(f, 0)}${box(f, 1)}</div><div class="fc-n">${f ? `<input data-set="${FACE}|${f.id}|name" data-kind="text" value="${esc(f.name || '')}" placeholder="表情名称" aria-label="表情名称" ${F.ro ? 'disabled' : ''}>` : '<b>默认立绘</b>'}${id && !F.ro ? `<button type="button" class="icon-button bare" data-do="pp-face-cut" data-id="${f.id}" aria-label="删除">${ico('trash')}</button>` : ''}</div></article>`; };
    const said = v.slot === 1 ? '在学校教学楼和操场互动时穿着该服装，剧情中可通过动作“更换服装”切换。' : v.slot ? '仅在剧情中通过动作“更换服装”切换。' : '在学校以外的地点互动时穿着默认服装。', shown = [...faces.some(f => num(f.id) % 100 === 0) ? [] : [null], ...faces];
    /* 先选服装，再逐个放表情。添加的按钮在标题行右端，表情再多也不用滚到底部 */
    return sr.all(sr('wear', '服装', [`<div class="wear grow">${list.map(([k, n]) => `<button type="button" data-do="pp-slot" data-v="${k}" class="${k === v.slot ? 'on' : ''}">${esc(n)}</button>`).join('')}${F.ro || list.length > 9 || num(r.id) === 0 ? '' : `<button type="button" class="chip add" data-do="pp-wear">${ico('plus')}添加服装</button>`}</div>`, F.ro ? '' : `<span class="pp-do"><button type="button" class="icon-button bare" data-do="pp-wear-name" data-tip="重命名当前服装" aria-label="重命名当前服装">${ico('edit')}</button>${v.slot ? `<button type="button" class="icon-button bare" data-do="pp-wear-cut" data-tip="删除当前服装" aria-label="删除当前服装">${ico('trash')}</button>` : ''}</span>`], { tip: said }),
      `<div class="pg" data-key="faces"><div class="pp-fh">${tag('表情')}<span class="num">${shown.length}</span><span class="sp"></span>${F.ro ? '' : `<button type="button" class="tb-add" data-do="pp-face">${ico('plus')}添加表情</button><button type="button" class="tb-add" data-do="pp-bulk" data-tip="一次导入多张图片，按文件名对应服装和表情">${ico('upload')}批量导入</button>`}</div>${live ? `<div class="alert soft">${ico('info')}<div>该人物使用动态立绘。设置图片后改为显示静态图片。</div></div>` : ''}<div class="fcs">${shown.map(card).join('')}</div></div>`);
  }],
  size: ['立绘大小', () => '<div class="character-workspace" data-keep data-key="size"></div>'],
  love: ['恋爱', (P, r, F) => {
    const s = P.s, id = num(r.id), T = ['LoveVindicateRateCfg', 'LoveDrawCfg', 'LoveRibbonCfg', 'LoveBadmintonCfg', 'LoveBreakfastCfg', 'EvtCfg']; s.need(...T);
    const run = t => { let n = 0; while (s.ref(t, id * 100 + n + 1)) n++; return n; }, ev = k => Object.entries(s.refRows('EvtCfg')).filter(([, e]) => num(e.type) === k && num(e.npc) === id), gifts = Object.values(s.refRows('LoveBreakfastCfg')).filter(x => num(x.npc) === id).length, focus = num(s.get(GROW, id)?.focusAttrId);
    /* [名称, 数量, 原版每位恋人的数量, 缺少时的后果, 去处] */
    const row = (label, n, usual, lack, table, at, unit = '条') => `<div class="love-r${n ? '' : lack ? ' bad' : ''}">${ico(n ? 'check' : lack ? 'warn' : 'plus')}<strong>${label}</strong><span>${n ? n + ' ' + unit : '未设置'}</span><small>${n || !lack ? '' : `<span>${esc(lack)}</span>`}${usual ? `<em>原版每人 ${usual} ${unit}</em>` : ''}</small><button type="button" class="quiet" data-do="pp-love" data-table="${table}" data-id="${at || ''}">${n ? '查看' : '添加'}${ico('jump')}</button></div>`;
    if (!id) return `<div class="empty">${ico('love')}<h3>主角无需设置恋爱内容</h3></div>`;
    return F.sec('表白') + row('表白成功率', s.ref('LoveVindicateRateCfg', id) ? 1 : 0, '', '未设置时使用罗晓纯的成功率', 'LoveVindicateRateCfg', id, '项') + `<div class="love-r${focus ? '' : ' bad'}">${ico(focus ? 'check' : 'warn')}<strong>欣赏的属性</strong><span>${focus ? esc(P.name('PersonAttrCfg', focus)) : '未设置'}</span><small>${focus ? '' : '不计入表白成功率'}</small><button type="button" class="quiet" data-do="pp-part" data-v="grow">设置${ico('jump')}</button></div>` + row('表白事件', ev(520).length, '1–2', '缺少时无法表白', 'EvtCfg', ev(520)[0]?.[0] || '520', '个')
      + F.sec('约会') + row('共同绘画', run('LoveDrawCfg'), '5–9', '缺少时共同绘画会出错', 'LoveDrawCfg', id * 100 + 1, '张') + row('恋人留言', run('LoveRibbonCfg'), '5–8', '缺少时共同祈福会显示其他人物的留言', 'LoveRibbonCfg', id * 100 + 1) + row('友谊赛台词', s.ref('LoveBadmintonCfg', id) ? 1 : 0, '', '缺少时双方在比赛中无台词', 'LoveBadmintonCfg', id, '组') + row('看电影剧情', ev(521).length, '9–10', '', 'EvtCfg', ev(521)[0]?.[0] || '521', '个') + row('爱心早餐', gifts, '9–11', '', 'LoveBreakfastCfg', Object.entries(s.refRows('LoveBreakfastCfg')).find(([, x]) => num(x.npc) === id)?.[0], '份')
      + F.sec('日常') + row('话题', ev(22).length, '27–36', '', 'EvtCfg', ev(22)[0]?.[0] || '22', '个') + row('打招呼', ev(21).length, '0–22', '', 'EvtCfg', ev(21)[0]?.[0] || '21', '个') + (s.get(RULE, id) ? '' : F.note('自定义人物须与主角为异性才能成为恋人。')) + rules(P, r, F);
  }],
};
/* 立绘大小的画面在 character-model.js，这里给它接上数据。同一页里换人物、换学段、撤销都只更新，不重搭 */
let sizer = null;
function mountSize(P) {
  const host = P.root.querySelector('.character-workspace'); if (!host) return;
  if (sizer?.host === host && sizer.page === P) { if (P.ui.size !== sizer.state) P.ui.size = Object.assign(sizer.state, P.ui.size); return sizer.update(); }
  sizer?.stop(); const S = {
    get selected() { return P.id; }, get grade() { return view(P).grade; }, set grade(x) { view(P).grade = x; P.paint(); }, get cloth() { return view(P).slot; }, get previewFace() { return view(P).face; }, get revision() { return P.s.revision; }, set revision(x) { P.s.revision = x; }, busy: false, tables: null,
    data: { tables: { PersonCfg: { get referenceRows() { return P.s.orig.PersonCfg; } }, [FACE]: { get referenceRows() { return P.s.orig[FACE]; } }, KZoneAvatarCfg: { get referenceRows() { return P.s.orig.KZoneAvatarCfg; } } } },
  };
  const person = () => S.tables?.PersonCfg?.[P.id] || P.s.get('PersonCfg', P.id), at = () => host.querySelector('.sz-bar [data-model-image]') || host;
  const change = (fn, key) => { const s = P.s; S.tables = Object.fromEntries(['PersonCfg', FACE, 'KZoneAvatarCfg'].map(t => [t, { ...s.now[t] }])); S.tables.PersonCfg[P.id] = structuredClone(s.get('PersonCfg', P.id)); try { fn(); s.edit('调整立绘', key || null, () => { s.now = { ...s.now, ...S.tables }; }); } finally { S.tables = null; } };
  sizer = window.StudentAgeCharacterModel.create({ S, host, person, change, state: P.ui.size ||= {}, all: t => ({ ...P.s.all(t), ...S.tables?.[t] }), readonly: () => P.readOnly || !P.s.mine('PersonCfg', P.id), imageURL: p => D.asset(p, false), notify: () => sizer?.update(), options: { project: P.s.project, token: D.token(), api: (path, data) => D.api(path, data), status: (t, bad) => D.toast(t, bad ? 'error' : '') }, pickMedia: (k, g, sex) => setImage(P, view(P).face, g, { at: at(), sex }), pickAvatar: () => avatar(P, at()) });
  sizer.page = P; sizer.update();
}
/* 把图片放到指定的服装、学段和表情上，几张都算一步，只动选定的那一格。
   默认表情同时写进人物本身；该学段用了静态图就不再用动态立绘。主角的动态立绘由服装决定，清掉后游戏里会没有画面，所以保留 */
const faceName = f => f ? FACE_NAMES()[f] || '表情 ' + f : '默认';
function putImages(P, id, label, list, more = null) {
  const s = P.s, lead = num(id) === 0; s.edit(label, () => {
    more?.(); for (const { slot, grade: g, face: f, url, name, sex = 1 } of list) {
      const fid = faceId(id, slot, f), old = s.get(FACE, fid), at = g ? 'icon' : 'icon_xx', key = g ? 'url2' : 'url', p = s.get('PersonCfg', id);
      if (lead && !f && !slot) { const own = [...arr(p[key])]; while (own.length < 2) own.push(own[0] || url); own[sex - 1] = url; s.set('PersonCfg', id, key, own); if (old?.[at]) s.set(FACE, fid, at, ''); continue; }   // 男主和女主各有一张，表情那一行两人共用，不能写
      const single = !arr(p[g ? 'url' : 'url2']).length || JSON.stringify(p.url) === JSON.stringify(p.url2), both = slot && !f && single ? url : '';   // 只有一套立绘时，服装的默认立绘两个学段都写上，缺少的表情才会退回到这套服装
      const row = { name: name || faceName(f), icon: both, icon_xx: both, photobooth: '', ...old, [at]: url }; delete row.id; s.add(FACE, row, fid);
      if (!f && !slot) s.set('PersonCfg', id, key, [url, ...arr(p[key]).slice(1)]); else if (!f && !arr(p.url).length && !arr(p.url2).length) s.set('PersonCfg', id, key, [url]);
      if (!lead) s.set('PersonCfg', id, g ? 'l2d2' : 'l2d', []); const w = outfitRow(s, id); if (!w.slots[slot]) s.set('PersonOutfitCfg', id, 'slots.' + slot, { name: slot ? '服装 ' + slot : '默认服装' });
    }
  });
}
/* 游戏按默认立绘决定读哪个学段的图：某个学段没有默认立绘时，该学段的其他图片不会显示。动态立绘在导入后停用，不能算数 */
function unseen(p, list) {
  const none = !arr(p.url).length && !arr(p.url2).length, miss = [0, 1].filter(g => num(p.id) && !arr(p[g ? 'url2' : 'url']).length && list.some(x => x.grade === g) && !list.some(x => x.grade === g && !x.face && (!x.slot || none)));
  return miss.length ? `${miss.map(g => g ? '中学' : '小学').join('和')}阶段尚无默认立绘，添加后其他图片才会显示。` : '';
}
const LIVE = id => num(id) === 0 ? '主角穿着带动态立绘的服装时仍显示动态立绘，图片仅用于其余服装。' : '该人物目前使用动态立绘。设置图片后，该学段改为显示静态图片。';
/* 换一张立绘 */
async function setImage(P, f, g, { at = null, sex = 1 } = {}) {
  const s = P.s, id = P.id, v = view(P), slot = v.slot, url = await chooseImage(P, f ? '选择表情图片' : '选择立绘', at); if (!url || P.id !== id) return;
  if (arr(s.get('PersonCfg', id)[g ? 'l2d2' : 'l2d']).length && !await D.ask({ title: '改用静态图片', text: LIVE(id), yes: '继续' })) return;
  place(P, id, { slot, grade: g, face: f, url, sex });
}
function place(P, id, at) { const say = unseen(P.s.get('PersonCfg', id), [at]); putImages(P, id, '更换立绘', [at]); Object.assign(view(P), { grade: at.grade, face: at.face }); P.paint(); if (say) D.toast(say, 'note'); }
async function chooseImage(P, title, at) {
  const b = at || P.root.querySelector('[data-do=pp-img]:focus') || P.root.querySelector('.fcs') || P.root, it = await D.menu(b, [{ label: '从本地或本模组选择', icon: 'image', v: 'own' }, { label: '使用原版人物的立绘', icon: 'people', v: 'native' }]); if (!it) return null;
  if (it.v === 'own') return D.pickImage(P.s, { title, shape: 'square' }); const r = await window.StudentAgeCharacterUI.media({ mode: 'expression', title, projectId: P.s.project.id, revision: () => P.s.revision }); if (!r) return null; P.s.revision = r.revision; P.s.onChange(true); return r.url || r.assetPath;
}

/* ── 批量导入 ── 先按文件名列出每张图的位置，核对后一次写入。
   位置分三种：undefined 是文件名没写，跟随上方的设置；null 是写了但认不出，等作者选择；其余是认出或选定的 */
async function bulk(P, files) {
  const I = window.StudentAgeCharacterImages, id = P.id, s0 = P.s, person = s0.get('PersonCfg', id), all = [...files], list = all.filter(I.isPicture); if (!list.length) { if (all.length) D.toast('请选择 PNG、JPG、WebP、BMP 或 TGA 图片。', 'note'); return; }
  const v = view(P), mine = ofPerson(s0, FACE, id), slots = new Map(outfits(s0, id)), names = new Map(FACE_NAMES().map((n, i) => [i, n])), alias = [...names]; for (const f of mine) { const k = num(f.id) % 100, n = strip(f.name || '').trim(); if (k && n) { alias.push([k, n]); if (!names.has(k)) names.set(k, n); } if (!names.has(k)) names.set(k, '表情 ' + k); }
  if (arr(person[v.grade ? 'l2d2' : 'l2d']).length) for (const k of D.faceSet(id, v.grade, v.slot).faces) if (!names.has(k)) { names.set(k, '表情 ' + k); alias.push([k, '表情 ' + k]); }   // 动态立绘自带的表情编号不能被新表情占用
  const def = { slot: v.slot, grade: v.grade }, words = { outfits: [...slots], faces: alias, skip: [person.name, ...arr(person.nicknames)], person: num(id) }, fresh = { slot: new Set(), face: new Set() };
  const rows = list.sort((a, b) => a.name.localeCompare(b.name, 'zh-CN', { numeric: true })).map((file, i) => ({ i, file, src: URL.createObjectURL(file), own: {}, url: null, error: '' })), read = () => { for (const r of rows) Object.assign(r, I.recognise(r.file.name, words), r.own); }, clear = r => r.slot !== null && r.face !== null && r.grade !== null; read(); rows.sort((a, b) => clear(a) - clear(b));   // 认不全的排在最前，之后次序不再变
  const slotOf = r => r.slot === undefined ? def.slot : r.slot, gradeOf = r => r.grade === undefined ? def.grade : r.grade, where = r => [slotOf(r), gradeOf(r), r.face], ready = r => where(r).every(x => x !== null), placeOf = r => where(r).join('|');
  /* 该位置在本模组或原版中已有的图片 */
  const present = (slot, g, face) => { if (slot === null || g === null || face === null) return ''; const f = P.s.get(FACE, faceId(id, slot, face)), k = g ? 'icon' : 'icon_xx'; return first(f?.[k]) || (!slot && !face ? first(P.s.get('PersonCfg', id)[g ? 'url2' : 'url']) : ''); };
  const w = D.win({ title: '批量导入图片', cls: 'wide bulk', buttons: [{ label: '移除未设置的图片', run: () => { for (const r of rows.filter(r => !ready(r))) drop(r); draw(); return false; } }, { label: '取消' }, { label: '导入', primary: true, run }] }), [cut, , go] = w.d.querySelectorAll('.w-ft>[data-b]'), seg = [[0, '小学'], [1, '中学']];
  w.body.innerHTML = '<div class="bulk-top"></div><div class="bulk-list"></div>'; const top = w.body.firstChild, box = w.body.lastChild, drop = r => { URL.revokeObjectURL(r.src); rows.splice(rows.indexOf(r), 1); };
  const dp = (r, k, text, miss) => `<button type="button" class="dp${text ? '' : ' miss'}" data-set-${k}="${r.i}" aria-haspopup="menu"><span>${esc(text || miss)}</span>${ico('down')}</button>`;
  function draw() {
    const count = new Map(); for (const r of rows) if (ready(r)) count.set(placeOf(r), [...count.get(placeOf(r)) || [], r]); const open = rows.filter(r => !ready(r)).length, twice = [...count.values()].filter(x => x.length > 1).flat().length, over = rows.filter(r => ready(r) && present(...where(r))).length, live = [0, 1].filter(g => arr(P.s.get('PersonCfg', id)[g ? 'l2d2' : 'l2d']).length && rows.some(r => gradeOf(r) === g));
    D.morph(top, `<p>文件名可使用表情名、表情编号或“服装名_表情名”，例如“冬季校服_高兴.png”。<em>${live.length ? num(id) === 0 ? LIVE(id) : `该人物的${live.map(g => seg[g][1]).join('和')}阶段使用动态立绘，导入后改为显示静态图片。` : ''}${unseen(P.s.get('PersonCfg', id), rows.filter(ready).map(r => ({ slot: slotOf(r), grade: gradeOf(r), face: r.face })))}</em></p><label>未注明的学段<span class="seg" role="group">${seg.map(([k, l]) => `<button type="button" data-def-grade="${k}" aria-pressed="${def.grade === k}">${l}</button>`).join('')}</span></label><label>未注明的服装<button type="button" class="dp" data-def-slot aria-haspopup="menu"><span>${esc(slots.get(def.slot))}</span>${ico('down')}</button></label>`);
    D.morph(box, `<div class="bulk-h"><span>图片</span><span>文件名</span><span>服装</span><span>表情</span><span>学段</span><span>现有图片</span><span></span></div>` + rows.map(r => {
      const [slot, g, face] = where(r), old = present(slot, g, face), twin = count.get(placeOf(r))?.find(x => x !== r), miss = [slot === null && '服装', face === null && '表情', g === null && '学段'].filter(Boolean), say = r.error ? [r.error, 'bad'] : miss.length ? ['未识别出' + miss.join('和'), 'bad'] : twin ? [`与“${twin.file.name}”位置相同`, 'bad'] : old ? ['替换现有图片', 'hot'] : [fresh.slot.has(slot) ? '新增服装与图片' : fresh.face.has(face) ? '新增表情' : '新增图片', ''];
      return `<div class="bulk-r" data-key="${r.i}"><span class="bulk-p"><img src="${esc(r.src)}" alt=""></span><span class="bulk-n"><strong data-tip="${esc(r.file.name)}">${esc(r.file.name)}</strong><small class="${say[1]}">${esc(say[0])}</small></span>${dp(r, 'slot', slot === null ? '' : slots.get(slot), '选择服装')}${dp(r, 'face', face === null ? '' : names.get(face), '选择表情')}${dp(r, 'grade', g === null ? '' : seg[g][1], '选择')}<span class="bulk-p">${old ? D.img([full(old)]) : ''}</span><button type="button" class="icon-button bare" data-drop="${r.i}" aria-label="移除">${ico('x')}</button></div>`;
    }).join(''));
    w.say(open ? `${open} 张图片的位置尚未设置，设置或移除后可导入。` : twice ? `${twice} 张图片的位置重复，调整后可导入。` : rows.length ? `共 ${rows.length} 张图片${over ? `，其中 ${over} 张替换现有图片` : ''}，导入后可撤销。` : '列表中没有图片。', !!(open || twice)); cut.hidden = !open; go.textContent = rows.length ? `导入 ${rows.length} 张图片` : '导入'; go.disabled = !rows.length || !!open || !!twice;
  }
  const note = (slot, g, face) => present(slot, g, face) ? '已有图片' : '', same = r => r.rest.join(' ');
  /* 记下作者的选择。文件名里认不出的词相同的，其余几张跟着填上 */
  const choose = (r, k, value) => { r.own[k] = value; r.error = ''; if (same(r)) for (const x of rows) if (x !== r && x[k] === null && same(x) === same(r)) { x.own[k] = value; x.error = ''; } read(); draw(); };
  /* 认不出的词里哪一个是服装、哪一个是表情：文件名已写明表情时都算服装；没写明时最后一个是表情，前面的才是服装 */
  const told = r => r.number !== null || r.face !== null && !('face' in r.own), outfitWord = r => r.rest.length > (told(r) ? 0 : 1) ? r.rest[0] : '', faceWord = r => told(r) ? '' : r.rest.at(-1) || '';
  async function pickSlot(at, r) {
    const now = r ? slotOf(r) : def.slot, guess = r ? outfitWord(r) : '', free = [1, 2, 3, 4, 5, 6, 7, 8, 9].find(k => !slots.has(k)), it = await D.menu(at, [...[...slots].map(([k, n]) => ({ label: n, on: k === now, note: r ? note(k, gradeOf(r), r.face) : '', v: k })), ...(free ? ['-', { label: guess ? `新建服装“${guess}”` : '新建服装', icon: 'plus', v: 'new' }] : [])], { width: Math.max(246, at.offsetWidth), cls: 'dp-menu' }); if (!it) return undefined;
    if (it.v !== 'new') { if (guess) words.outfits.push([it.v, guess]); return it.v; }   // 这个词从此指选定的服装，含有它的文件名重新认一遍
    const name = guess || String(await D.ask({ title: '新建服装', input: { value: r && !told(r) && r.rest[0] || '', placeholder: '例如：冬季校服', max: 40 }, yes: '新建' }) || '').trim(); if (!name) return undefined; const old = [...slots].find(([, n]) => n === name); if (old) return old[0]; slots.set(free, name); fresh.slot.add(free); words.outfits.push([free, name]); return free;
  }
  async function pickFace(at, r) {
    const guess = faceWord(r), free = Array.from({ length: 99 }, (_, i) => i + 1).find(k => k >= FACE_NAMES().length && !names.has(k)), it = await D.menu(at, [...[...names].sort((x, y) => x[0] - y[0]).map(([k, n]) => ({ label: n, on: k === r.face, note: note(slotOf(r), gradeOf(r), k), v: k })), ...(free ? ['-', { label: guess ? `新建表情“${guess}”` : '新建表情', icon: 'plus', v: 'new' }] : [])], { width: Math.max(246, at.offsetWidth), cls: 'dp-menu' }); if (!it) return undefined; if (it.v !== 'new') return it.v;
    const name = guess || String(await D.ask({ title: '新建表情', input: { placeholder: '例如：大笑', max: 24 }, yes: '新建' }) || '').trim(); if (!name) return undefined; const old = [...names].find(([, n]) => n === name); if (old) return old[0]; names.set(free, name); fresh.face.add(free); words.faces.push([free, name]); return free;
  }
  w.d.addEventListener('click', async e => {
    const b = e.target.closest('button'), d = b?.dataset; if (!b || b.disabled || w.body.inert) return; const row = k => rows.find(r => r.i === Number(d[k]));
    if ('defGrade' in d) { def.grade = Number(d.defGrade); draw(); } else if ('drop' in d) { drop(row('drop')); draw(); }
    else if ('defSlot' in d) { const k = await pickSlot(b, null); if (k === undefined) return; def.slot = k; for (const r of rows) if (r.slot === null) r.own.slot = undefined; read(); draw(); }
    else if ('setSlot' in d) { const r = row('setSlot'), k = await pickSlot(b, r); if (k !== undefined) choose(r, 'slot', k); }
    else if ('setFace' in d) { const r = row('setFace'), k = await pickFace(b, r); if (k !== undefined) choose(r, 'face', k); }
    else if ('setGrade' in d) { const r = row('setGrade'), it = await D.menu(b, seg.map(([k, l]) => ({ label: l, on: k === gradeOf(r), note: note(slotOf(r), k, r.face), v: k }))); if (it) { r.own.grade = it.v; r.error = ''; read(); draw(); } }
  });
  async function run() {
    if (!rows.length || rows.some(r => !ready(r))) return false; const s = P.s; let bad = 0;
    w.body.inert = true; try { for (const [n, r] of rows.entries()) { if (r.url) continue; w.say(`正在导入 ${n + 1} / ${rows.length}`); try { r.url = await D.sendImage(s, r.file); r.error = ''; } catch (error) { r.error = window.STUDIO_TELL(error); bad++; } } } finally { w.body.inert = false; }
    if (bad) { draw(); w.say(`${bad} 张图片导入失败，可再次导入或移除。`, true); return false; } if (!w.d.isConnected) return; if (!P.s.get('PersonCfg', id)) throw Error('该人物已不存在。');
    const used = new Set(rows.map(slotOf)); putImages(P, id, '批量导入图片', rows.map(r => ({ slot: slotOf(r), grade: gradeOf(r), face: r.face, url: r.url, name: fresh.face.has(r.face) ? names.get(r.face) : '' })), () => { for (const k of fresh.slot) if (used.has(k)) { outfitRow(P.s, id); P.s.set('PersonOutfitCfg', id, 'slots.' + k, { name: slots.get(k) }); } });
    const at = view(P), lead = rows[0]; if (P.id === id) { if (!rows.some(r => slotOf(r) === at.slot && gradeOf(r) === at.grade)) Object.assign(at, { slot: slotOf(lead), grade: gradeOf(lead), face: lead.face }); P.paint(); } D.toast(`已导入 ${rows.length} 张图片。`); return true;
  }
  draw(); await w.done; for (const r of rows) URL.revokeObjectURL(r.src);
}
async function avatar(P, at) {
  const s = P.s, id = P.id, cur = num(s.get('PersonCfg', id).kzoneHeadId), b = at || P.root.querySelector('[data-do=pp-avatar]') || P.root, it = await D.menu(b, [{ label: '人物大头照', icon: 'people', on: !cur, v: 0 }, { label: '选择头像', icon: 'image', v: 'pick' }, { label: '从本地导入', icon: 'upload', v: 'file' }]); if (!it) return; let v = it.v;
  if (v === 'pick') v = await D.pickRecord(s, 'KZoneAvatarCfg', { title: '选择头像', value: cur }); else if (v === 'file') { const url = await D.pickImage(s, { title: '导入头像' }); if (!url) return; v = s.edit('导入头像', () => Number(s.add('KZoneAvatarCfg', { type: 0, state: 0, name: '', icon: url }))); }
  if (v === null || v === undefined) return; s.edit('更换头像', () => { s.set('PersonCfg', id, 'kzoneHeadId', v); if (s.get('KZoneProfileCfg', id)) s.set('KZoneProfileCfg', id, 'icon', v); });
}
D.page_people = { avatar };
/* 图片拖入“服装与表情”：一张放在某一格上就换这一格，其余情况列出来核对 */
function dropImages(P) {
  const root = P.root, takes = e => [...(e.dataTransfer?.types || [])].includes('Files') && P.ui.part === 'wear' && P.id !== null && !P.readOnly && P.s?.mine('PersonCfg', P.id); let depth = 0; const end = () => { depth = 0; delete root.dataset.drop; };
  root.addEventListener('dragenter', e => { if (takes(e)) { depth++; root.dataset.drop = '1'; } }); root.addEventListener('dragover', e => { if (!takes(e)) return; e.preventDefault(); if (e.target.closest?.('.im-b[data-face]')) delete root.dataset.drop; else root.dataset.drop = '1'; }); root.addEventListener('dragleave', e => { if (depth && --depth <= 0) end(); });
  root.addEventListener('drop', e => {
    if (!takes(e)) return end(); e.preventDefault(); end(); const files = [...e.dataTransfer.files], b = e.target.closest?.('.im-b[data-face]'); b?.classList.remove('over'); if (!b || files.length !== 1) return bulk(P, files).catch(D.fail);
    const id = P.id, v = view(P), at = { slot: v.slot, grade: Number(b.dataset.g), face: Number(b.dataset.face) }; D.sendImage(P.s, files[0]).then(async url => { if (!url || P.id !== id) return; if (arr(P.s.get('PersonCfg', id)[at.grade ? 'l2d2' : 'l2d']).length && !await D.ask({ title: '改用静态图片', text: LIVE(id), yes: '继续' })) return; place(P, id, { ...at, url }); }).catch(D.fail);
  });
}

D.page('persons', {
  tables: ['PersonCfg', GROW, FACE, 'KZoneAvatarCfg', 'KZoneProfileCfg', 'PersonOutfitCfg', RULE], refs: ['PersonAttrCfg', 'PersonStateCfg', 'TraitsCfg', 'ItemCfg', 'BookCfg', 'ItemTagCfg'], table: 'PersonCfg', about: '人物可作为剧情中的说话人登场。设为可社交后，还会出现在社交名单中。', namePh: '输入姓名',
  list: { unit: '人物', add: '新建人物', glyph: 'people', name: r => r.name, group: r => social(r) ? '可社交' : '普通人物', sort: (a, b) => social(b) - social(a) || num(a.id) - num(b.id), note: (r, P) => first(r.introduction) || r.note || '', pic: (r, P) => D.pic(P.s, 'PersonCfg', r.id, 'li-pic round') || '<i class="li-pic round"></i>',
    make: () => ({ note: '', name: '新人物', nicknames: ['', ''], init: [0], birthday: [1995, 9, 1], gender: 1, introduction: '', telephone: '', clickAudio: 0, kzoneHeadId: 0, url: [], urlParm: [], bubbleParm: [], url2: [], urlParm2: [], bubbleParm2: [], l2d: [], l2dParm: [], l2d2: [], l2dParm2: [] }),
    copied(P, k, row) { const s = P.s, to = num(k), from = num(row.id); s.set('PersonCfg', to, 'name', row.name + ' 副本'); for (const t of [GROW, 'KZoneProfileCfg', 'PersonOutfitCfg', RULE]) { const r = s.get(t, from); if (r) { const c = structuredClone(r); delete c.id; s.add(t, c, to); } } for (const f of ofPerson(s, FACE, from)) { const c = structuredClone(f); delete c.id; s.add(FACE, c, to * 1000 + num(f.id) % 1000); } },
    removed(P, ids) { for (const id of ids) { for (const t of [GROW, 'KZoneProfileCfg', 'PersonOutfitCfg', RULE]) if (P.s.mine(t, id)) P.s.remove(t, id); P.s.remove(FACE, ofPerson(P.s, FACE, id).filter(f => P.s.mine(FACE, f.id)).map(f => f.id)); } } },
  on: { 'init.0'(P, id, v) { if (num(v) && !P.s.get(GROW, id)) P.s.add(GROW, blankGrow(), id); } },
  edit(P, r, F) {
    const at = PART[P.ui.part] ? P.ui.part : 'info', shown = Object.entries(PART).filter(([k]) => social(r) || !['grow', 'like', 'love'].includes(k) || P.s.get(GROW, r.id) && k !== 'love'), now = shown.some(([k]) => k === at) ? at : 'info'; P.ui.part = now;
    return `<nav class="b-part">${shown.map(([k, [l]]) => `<button type="button" data-do="pp-part" data-v="${k}" aria-pressed="${k === now}">${l}</button>`).join('')}</nav>` + PART[now][1](P, r, F);
  },
  side(P, r) {
    const v = view(P), s = P.s, list = outfits(s, r.id), names = FACE_NAMES(), have = ofPerson(s, FACE, r.id).filter(f => Math.floor(num(f.id) % 1000 / 100) === v.slot), live = arr(r[v.grade ? 'l2d2' : 'l2d']).length, real = live ? D.faceSet(r.id, v.grade, v.slot, P.ear ||= () => P.paint()) : null, own = new Map(have.map(f => [num(f.id) % 100, f])), icon = iconAt(r, v.grade), pathOf = k => { const f = own.get(k), at = first(f?.[icon]) || (k || v.slot ? '' : first(r[icon === 'icon' ? 'url2' : 'url'])); return at ? full(at) : real?.ready.has(k) ? real.path(k) : ''; };
    const faces = [...new Set([0, ...(real?.faces || []), ...have.filter(f => first(f[icon])).map(f => num(f.id) % 100)])].sort((a, b) => a - b).map(k => [k, own.get(k)?.name || names[k] || '表情 ' + k, pathOf(k)]);
    return `<header class="b-hd"><h2>立绘</h2><span class="seg">${[[0, '小学'], [1, '中学']].map(([k, l]) => `<button type="button" data-do="pp-grade" data-v="${k}" aria-pressed="${v.grade === k}">${l}</button>`).join('')}</span></header><div class="b-bd pp-side"><div class="pp-art" data-keep></div>${list.length > 1 ? `<span class="seg wrap">${list.map(([k, n]) => `<button type="button" data-do="pp-slot" data-v="${k}" aria-pressed="${k === v.slot}">${esc(n)}</button>`).join('')}</span>` : ''}${faces.length > 1 ? `<div class="faces big">${faces.map(([k, n, at]) => `<button type="button" data-do="pp-see" data-face="${k}" class="${k === v.face ? 'on' : ''}">${at ? D.img([at], '', 'face') : ''}<span>${esc(n)}</span></button>`).join('')}</div>` : ''}${real?.busy ? '<p class="fd-n solo dk-load"><i class="spinner"></i>正在读取该人物的表情</p>' : ''}</div>`;
  },
  after(P, r) { P.root.dataset.part = r ? P.ui.part : ''; if (!r) { if (sizer?.page === P) { sizer.stop(); sizer = null; } return; } const v = view(P), box = P.root.querySelector('.pp-art'); if (box) showArt(P, box, artOf(P.s, r.id, v.grade, v.slot, v.face)); if (P.ui.part === 'size') mountSize(P); else if (sizer) { sizer.stop(); sizer = null; } },
  bind(P) {
    dropImages(P); const off = P.destroy; P.destroy = () => { if (sizer?.page === P) { sizer.stop(); sizer = null; } off.call(P); };
    P.root.addEventListener('input', e => { const i = e.target.dataset?.pair; if (i === undefined) return; const g = P.s.get(GROW, P.id), v = Number(e.target.value), list = Array.from({ length: 8 }, (_, k) => num(arr(g.personalitys)[k])); list[i * 2] = v <= 0 ? -v : 0; list[i * 2 + 1] = v > 0 ? v : 0; P.s.set(GROW, P.id, 'personalitys', list, { key: 'pair' + P.id + i, label: '调整性格' }); });
    P.root.addEventListener('pointerdown', e => {
      const c = e.target.closest?.('[data-pt]'); if (!c || e.button) return; e.preventDefault(); const [i, k] = c.dataset.pt.split(',').map(Number), box = c.closest('.cv'), svg = box.querySelector('svg'), top = Number(box.dataset.top), r = svg.getBoundingClientRect(), H = CURVE, id = P.id; leave(P); P.ui.line = k; P.draw();
      /* 松开后光标落在该年级的数值上，可以接着输入 */
      const move = ev => { const y = (ev.clientY - r.top) / r.height * H; setYear(P, id, i, k, Math.max(0, Math.min(99, Math.round((H - 22 - y) / (H - 40) * top * 2) / 2))); }, up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); settled(P); if (P.id !== id) return; P.draw(); year(P, i); }; addEventListener('pointermove', move); addEventListener('pointerup', up);
    });
    /* 逐年输入：回车与左右方向键换年级，上下方向键增减 */
    const typed = (n, final) => { const t = n.value.trim().replace(/[，。]/g, '.'), v = Number(t); if (!P.s?.get(GROW, P.id) || t === '' && !final || !Number.isFinite(v)) return; setYear(P, P.id, Number(n.dataset.grow), P.ui.line || 0, Math.max(0, Math.min(99, Math.round(v * 100) / 100))); };
    P.root.addEventListener('input', e => { if (e.target.dataset?.grow) typed(e.target, false); }); P.root.addEventListener('change', e => { if (e.target.dataset?.grow) { typed(e.target, true); settled(P); P.paint(); } });
    P.root.addEventListener('focusin', e => { const i = e.target.dataset?.grow; if (i !== undefined && P.ui.year !== Number(i)) { P.ui.year = Number(i); P.paint(); } }); P.root.addEventListener('focusout', e => { if (e.target.dataset?.grow !== undefined) { P.ui.year = null; settled(P); P.paint(); } });
    P.root.addEventListener('keydown', e => {
      const n = e.target, i = Number(n.dataset?.grow), all = n.selectionStart === 0 && n.selectionEnd === n.value?.length; if (n.dataset?.grow === undefined || e.isComposing) return;
      const to = e.key === 'Enter' || e.key === 'ArrowRight' && (all || n.selectionStart === n.value.length) ? i + 1 : e.key === 'ArrowLeft' && n.selectionStart === 0 ? i - 1 : null, by = { ArrowUp: .5, ArrowDown: -.5 }[e.key];
      if (to === null && !by) return; e.preventDefault(); e.stopImmediatePropagation(); if (by) { n.value = D.bench.plainNum(Math.max(0, Math.min(99, num(n.value) + by * (e.shiftKey ? 10 : 1)))); return typed(n, true); } if (to > 11 && e.key === 'Enter') n.blur(); else if (to >= 0 && to < 12) year(P, to);
    }, true);
  },
  acts: {
    'pp-part'(P, b) { P.ui.part = b.dataset.v; P.draw(); const n = P.root.querySelector('.b-main .b-bd'); if (n) n.scrollTop = 0; }, 'pp-grade'(P, b) { view(P).grade = Number(b.dataset.v); P.paint(); }, 'pp-slot'(P, b) { const v = view(P); v.slot = Number(b.dataset.v); v.face = 0; P.paint(); }, 'pp-see'(P, b) { view(P).face = Number(b.dataset.face); P.paint(); },
    'pp-line'(P, b) { leave(P); P.ui.line = Number(b.dataset.v); P.paint(); }, 'pp-avatar': P => avatar(P), 'pp-space': P => window.STUDIO_NAV.openPage('profiles', () => window.STUDIO_WORKSHOP_NAV.select?.('KZoneProfileCfg', String(P.id))),
    'pp-grow'(P) { P.s.add(GROW, blankGrow(), P.id); }, 'pp-rule'(P) { const on = P.s.mine(RULE, P.id); P.s.edit(on ? '移除恋爱规则' : '配置恋爱规则', () => on ? P.s.remove(RULE, P.id) : P.s.add(RULE, NEW_RULE, P.id)); },
    async 'pp-like'(P, b) { const list = Object.values(P.s.orig[GROW] || {}).filter(g => arr(g.grow).length); const it = await D.menu(b, list.map(g => ({ label: P.s.get('PersonCfg', g.id)?.name || g.id, v: g }))); if (it) P.s.edit('套用成长', () => { P.s.set(GROW, P.id, 'attr', it.v.attr); P.s.set(GROW, P.id, 'grow', it.v.grow); }); },
    'pp-gift'(P, b) { const m = new Map(arr(P.s.get(GROW, P.id).ItemPref).map(x => [num(x[0]), num(x[1])])); for (let i = 1; i < 12; i++) if (!m.has(i)) m.set(i, 0); m.set(Number(b.dataset.t), Number(b.dataset.v)); P.s.set(GROW, P.id, 'ItemPref', [...m].sort((x, y) => y[1] - x[1] || x[0] - y[0]), { key: null, label: '修改喜好' }); },
    'pp-img': (P, b, e) => { e.stopPropagation(); return setImage(P, Number(b.dataset.face), Number(b.dataset.g), { at: b }); }, 'pp-bulk': async P => bulk(P, await window.StudentAgeCharacterImages.choose(true)),
    async 'pp-face'(P, b) { const s = P.s, v = view(P), used = new Set(ofPerson(s, FACE, P.id).filter(f => Math.floor(num(f.id) % 1000 / 100) === v.slot).map(f => num(f.id) % 100)), names = FACE_NAMES(), it = await D.menu(P.root.querySelector('[data-do=pp-face]'), [...names.map((n, i) => [i, n]).filter(([i]) => i && !used.has(i)).slice(0, 24).map(([i, n]) => ({ label: n, v: i })), { label: '其他表情', v: Array.from({ length: 99 }, (_, i) => i + 1).find(i => !used.has(i) && i >= names.length) || 40 }], { cls: 'dp-menu' }); if (it) await setImage(P, it.v, v.grade, { at: b }); },
    'pp-face-cut'(P, b, e) { e.stopPropagation(); P.s.remove(FACE, b.dataset.id); view(P).face = 0; },
    async 'pp-wear'(P) { if (num(P.id) === 0) return D.toast('主角只能穿原版服装表中的服装，不能添加。', 'note'); const s = P.s, n = await D.ask({ title: '添加服装', text: '名称包含“校服”时，在学校的场景中自动换上。', input: { placeholder: '例如：冬季便服', max: 40 }, yes: '添加' }); if (n === false) return; const taken = outfits(s, P.id).map(([x]) => x), slot = (/校服/.test(n) ? [1, 2, 3, 4, 5, 6, 7, 8, 9] : [2, 3, 4, 5, 6, 7, 8, 9, 1]).find(k => !taken.includes(k)); s.edit('添加服装', () => { outfitRow(s, P.id); s.set('PersonOutfitCfg', P.id, 'slots.' + slot, { name: String(n).trim() || '服装 ' + slot }); }); view(P).slot = slot; view(P).face = 0; P.paint(); },
    async 'pp-wear-name'(P) { const s = P.s, v = view(P), old = outfits(s, P.id).find(([k]) => k === v.slot)[1], n = await D.ask({ title: '重命名服装', input: { value: old, max: 40 }, yes: '确定' }); if (n) s.edit('重命名服装', () => { outfitRow(s, P.id); s.set('PersonOutfitCfg', P.id, 'slots.' + v.slot, { name: String(n).trim() }); }); },
    async 'pp-wear-cut'(P) { const s = P.s, v = view(P), rows = ofPerson(s, FACE, P.id).filter(f => Math.floor(num(f.id) % 1000 / 100) === v.slot); if (!await D.ask({ title: '删除服装', text: `该服装的 ${rows.length} 张表情图片将一并删除，可以撤销。`, yes: '删除', danger: true })) return; s.edit('删除服装', () => { s.remove(FACE, rows.map(f => f.id)); const w = s.get('PersonOutfitCfg', P.id); if (w) { const slots = { ...w.slots }; delete slots[v.slot]; s.set('PersonOutfitCfg', P.id, 'slots', slots); } }); v.slot = 0; v.face = 0; P.paint(); },
    /* 已有内容直接打开；没有时到对应的页面新建，事件则带上人物和触发时机 */
    'pp-love'(P, b) { const { table: t, id } = b.dataset, npc = num(P.id), nav = window.STUDIO_NAV; if (t === 'EvtCfg' && num(id) < 1000) return nav.openPage('story', () => window.STUDIO_CREATE_EVENT({ type: num(id), npc })); if (id && P.s.ref(t, id)) return window.DeskShell.openRecord(t, id, P.title(P.s.get('PersonCfg', npc))); return nav.openPage({ LoveVindicateRateCfg: 'love-confession', LoveDrawCfg: 'love-draw', LoveRibbonCfg: 'love-lover', LoveBadmintonCfg: 'love-badminton', LoveBreakfastCfg: 'love-breakfast' }[t]); },
  },
});

/* 还没有效果时给出原版最常用的几种，点一下就加上，数值在句子里改 */
const common = r => arr(r.effect).length ? [] : [['每回合属性', [1, 11, 1, 1]], ['主角属性', [1, 1, 1, 5]], ['属性获取率', [1, 10, 1, .1]], ['学科效率', [4, 20, 1, .1]]];

/* ── 特质 ── */
D.page('traits', {
  tables: ['TraitsCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg', 'PersonCfg', GROW], table: 'TraitsCfg', about: '特质是由好友带给主角的一组效果。挚友时生效的称为特性，至交时获得的称为特质。',
  list: { unit: '特质', add: '新建特质', glyph: 'star', name: r => r.name, note: (r, P) => P.brief('effect', r.effect, 2), make: () => ({ name: '新特质', effect: [] }) },
  edit(P, r, F) {
    const who = Object.entries(P.s.refRows(GROW)).filter(([, g]) => num(g.speciality) === num(r.id) || num(g.trait) === num(r.id));
    return sr.all(F.effect('effect', '效果', { empty: '至少添加一项效果', quick: common(r) }), sr('who', '使用人物', who.length ? `<div class="chips">${who.map(([id, g]) => `<button type="button" class="chip" data-do="jump" data-table="PersonCfg" data-id="${id}">${D.pic(P.s, 'PersonCfg', id, 'pk-pic')}${esc(P.name('PersonCfg', id))}<small>${num(g.trait) === num(r.id) ? '至交特质' : '初始特性'}</small></button>`).join('')}</div>` : F.note('尚无人物使用。可在人物的“性格与成长”中设置，或在剧情效果中添加“发现人物的新特性”。')));
  },
});

/* ── 状态与性格 ── */
D.page('states', {
  tables: ['PersonStateCfg', 'PersonAttrCfg'], refs: [], table: 'PersonStateCfg', about: '状态是主角身上持续若干回合的效果。性格是一种常驻状态，由对应的性格属性达到 100 时获得。',
  list: { unit: '状态', add: '新建状态', glyph: 'heartbeat', name: r => r.name, group: r => ['普通状态', '不在列表中显示', '性格'][num(r.hide)] || '其他', sort: (a, b) => num(a.hide) - num(b.hide) || num(a.id) - num(b.id), note: (r, P) => [num(r.duration) > 0 ? r.duration + ' 回合' : '不限回合', P.brief('effect', r.effect, 1)].filter(Boolean).join(' · '), make: () => ({ name: '新状态', hide: 0, attrId: 0, effect: [], duration: 4, desc: '', icon: null, mutex: [], rateType: 0 }) },
  /* 只有性格写 -1。与性格互相切换时才改持续回合，换回来时恢复原来的数 */
  on: { hide(P, id, v) { const s = P.s, r = s.get('PersonStateCfg', id), n = num(r.duration), was = P.ui.lasted; if (num(v) === 2) { if (n >= 0) P.ui.lasted = { id, n }; s.set('PersonStateCfg', id, 'duration', -1); return; } if (n < 0) s.set('PersonStateCfg', id, 'duration', was?.id === id ? was.n : 4); if (num(r.attrId)) s.set('PersonStateCfg', id, 'attrId', 0); } },
  edit(P, r, F) {
    const nature = num(r.hide) === 2, forever = num(r.duration) <= 0 && P.writing?.dataset.set !== F.at('duration');   // 正在输入的框留着，先打出 0 时不会被收走
    return sr.all(F.seg('hide', '类型', [[0, '普通状态'], [1, '不在列表中显示', '获得时仍有提示'], [2, '性格']]), F.area('desc', '说明', { rows: 2, tip: '鼠标悬停时显示' }),
      nature ? [sr('attr', '性格属性', [F.pick('attrId', '', 'PersonAttrCfg', { empty: F.ro ? '未设置' : '选择属性', filter: x => num(x.tag) === 13 }), F.ro || num(r.attrId) ? '' : `<button type="button" class="tb-add" data-do="ps-attr">${ico('plus')}新建性格属性</button>`], { tip: '该属性达到 100 时获得此性格' }), F.picks('mutex', '互斥性格', 'PersonStateCfg', { empty: F.ro ? '无' : '添加性格', filter: x => num(x.hide) === 2 }), F.image('icon', '图标', { w: 96, h: 96, prefix: 'social/' })]
        : F.group(F.seg('duration', '持续时间', [[0, '不限回合'], [Math.max(1, num(r.duration)), '限定回合']], { value: forever ? 0 : num(r.duration) }), forever ? '' : F.num('duration', '回合数', { min: 1, max: 60, unit: '回合', tip: '获得的当回合计为第 1 回合' })),
      F.effect('effect', '效果', { empty: '仅作标记', quick: common(r) }));
  },
  side(P, r) {
    const n = num(r.duration), nature = num(r.hide) === 2, desc = strip(r.desc || ''); return `<header class="b-hd"><h2>${nature ? '性格进度' : '持续过程'}</h2></header><div class="b-bd"><div class="tipbox"><strong>${esc(r.name || '')}</strong>${desc ? `<p>${esc(desc)}</p>` : ''}<p class="on">${esc(P.brief('effect', r.effect, 6) || '无效果')}</p><small>${n > 0 ? `剩余 ${n} 回合` : ''}</small></div>${nature ? '<div class="job-bar"><i style="width:60%"></i></div><p class="fd-n solo">进度条读取对应属性，达到 100 时获得该性格。</p>' : `<ol class="flow">${(n > 0 ? [...Array(Math.min(n, 8)).keys()] : [0, 1, 2]).map(i => `<li class="${i ? '' : 'on'}"><b class="num">${i + 1}</b>${i ? '每回合效果结算' : '获得状态，效果生效'}</li>`).join('')}<li>${n > 8 ? `第 ${n} 回合后移除` : n > 0 ? '移除，持续效果收回' : '持续至被移除'}</li></ol>`}</div>`;
  },
  acts: { 'ps-attr'(P) { const s = P.s, id = P.id, r = s.get('PersonStateCfg', id); s.edit('新建性格属性', () => { const a = Number(s.add('PersonAttrCfg', { name: [r.name], min: 0, max: 100, sprite: [26], order: Number(id), desc: '', tag: 13, onlyValueInUI: 0, valueInUI: 'int', consume: 0, uiType: 0, color: [], waysTxt: null })); s.set('PersonStateCfg', id, 'attrId', a); }); } },
});

/* ── 属性 ── */
const ATTR_KIND = [[10, '显示在属性页'], [0, '隐藏数值'], [13, '性格']], SPRITES = Array.from({ length: 33 }, (_, i) => i);
D.page('attributes', {
  tables: ['PersonAttrCfg', 'PersonStateCfg'], refs: [], table: 'PersonAttrCfg', nameKey: 'name', about: '属性是可用于条件和效果的数值，例如声望、某项活动的计数。',
  list: { unit: '属性', add: '新建属性', glyph: 'heartbeat', name: r => first(r.name), pic: (r, P) => D.pic(P.s, 'PersonAttrCfg', r.id, 'li-pic icon'), group: r => ({ 10: '属性与资源', 11: '能力', 12: '人格', 13: '性格', 14: '需求', 15: '需求' })[num(r.tag)] || '隐藏数值', note: r => first(r.desc) || '', make: () => ({ name: ['新属性'], min: 0, max: null, sprite: [26], order: 0, desc: '', tag: 10, onlyValueInUI: 0, valueInUI: 'int', consume: 0, uiType: 0, color: [], waysTxt: null }) },
  edit(P, r, F) {
    const tag = num(r.tag), limited = r.max !== null && r.max !== undefined;
    return sr.all([11, 12, 14, 15].includes(tag) ? '' : F.seg('tag', '类型', ATTR_KIND), F.area('desc', '说明', { rows: 2, tip: '鼠标悬停时显示' }), F.wrap('图标', `<div class="spr">${SPRITES.map(i => `<button type="button" data-do="put" data-at="${esc(F.at('sprite'))}" data-v="[${i}]" class="${num(arr(r.sprite)[0]) === i && arr(r.sprite).length ? 'on' : ''}" ${F.ro ? 'disabled' : ''}>${D.img(['icon4/' + i])}</button>`).join('')}</div>`, { tip: '仅支持原版图标' }), tag === 13 ? F.pick('order', '获得性格', 'PersonStateCfg', { empty: '选择性格', filter: x => num(x.hide) === 2, tip: '该属性达到 100 时获得的性格' }) : '',
      F.group(F.seg('min', '下限', [[0, '不低于 0'], [-1, '可以为负数']]), F.drop('valueInUI', '显示格式', [['int', '整数'], [null, '保留一位小数'], ['{0:0.#%}', '百分比']], { def: null })), F.group(F.seg('max', '上限', [[null, '不限'], [limited ? num(r.max) : 100, '设定上限']], { value: limited ? num(r.max) : null, def: null }), limited ? F.num('max', '最高值', { min: 1, step: 10 }) : ''),
      sr('change', '变化', [F.toggle('consume', '会被消耗', { on: num(r.consume) || 1, off: 0, tip: '状态和特质中的“增加”变为一次性发放，移除时不收回' }), F.toggle('uiType', '变化时不提示', { on: -1, off: 0 }), F.toggle('onlyValueInUI', '不显示每回合变化量', { on: 1, off: 0 })]));
  },
  side(P, r) { const f = v => r.valueInUI === '{0:0.#%}' ? Math.round(v * 10) / 10 + '%' : r.valueInUI === 'int' ? Math.floor(v) : (Math.floor(v * 10) / 10).toFixed(1), v = Math.min(num(r.max) || 1e9, 36.5); return `<header class="b-hd"><h2>显示效果</h2></header><div class="b-bd">${num(r.tag) === 0 ? '<p class="fd-n solo">隐藏数值不显示在属性页，仅用于条件判断。</p>' : `<div class="attr-c">${D.pic(P.s, 'PersonAttrCfg', r.id, 'li-pic icon')}<span>${esc(first(r.name))}</span><b class="num">${f(v)}</b>${num(r.onlyValueInUI) ? '' : '<small class="num">+5</small>'}</div>`}<div class="tipbox"><strong>${esc(first(r.name))}</strong>${r.desc ? `<p>${esc(strip(first(r.desc)))}</p>` : ''}<p class="on">状态中设为“+5”时：${num(r.consume) ? '获得时发放一次，不收回' : '持续期间加成，结束后收回'}</p></div></div>`; },
});
})();
