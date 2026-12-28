/* 选择器：人物、物品、事件、地点……全站用同一个。搜索框直接打字，回车选第一个。 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, asset, matches, morph, state, api } = D;
/* 其他程序写坏的内容，名称可能不是文字：当作没有写 */
const strip = v => (typeof v === 'boolean' || v === Object(v) && !Array.isArray(v) ? '' : String(v ?? '')).replace(/<\/?(?:color|size|b|i|u|s|sup|sub|sprite|align|link)(?:[= ][^>]*)?>/gi, '');
const first = v => Array.isArray(v) ? v.find(x => typeof x === 'string' && x.trim()) || '' : typeof v === 'string' ? v : '';
const nameOf = r => { if (!r) return ''; for (const k of ['name', 'title', 'big', 'txt', 'text', 'content', 'desc', 'answer', 'username', 'msgTxt', 'dsc']) { const t = strip(first(r[k])).replace(/\s*\n\s*/g, ' ').trim(); if (t) return t; } return ''; };

/* ── 小图 ── 每种内容用哪张图、按什么顺序找 */
const mod = p => /^Mods[\\/]/i.test(p);
function headOf(r) { const base = first(r?.url2) || first(r?.url); if (!base) return []; if (mod(base)) { const m = base.match(/^(.*?)(\.[^./\\]+)?$/); return [m[1] + '_head' + (m[2] || ''), base]; } return ['role_head/' + base, base]; }
const PICS = {
  PersonCfg: headOf, ItemCfg: r => [first(r.icon)], BookCfg: r => [first(r.icon)], BgCfg: r => [first(r.url)], CGCfg: r => [first(r.urls)], KZoneAvatarCfg: r => [first(r.icon) || first(r.url)], PersonStateCfg: r => [first(r.icon)], ActionCfg: r => [first(r.icon)],
  PersonAttrCfg: (r, s) => { if (Number(r.tag) === 13) { const st = s?.ref('PersonStateCfg', r.order); if (st?.icon) return [st.icon]; } return Array.isArray(r.sprite) && r.sprite.length ? ['icon4/' + r.sprite[0]] : []; },
};
/* 开关的名称另存一份，原版开关的名称来自条件与效果目录 */
let toggles = null;
const switchName = (r, s, id) => {
  if (!toggles && D.logic?.templates('cond').length) { toggles = new Map(); for (const kind of ['effect', 'cond']) for (const t of D.logic.templates(kind)) for (const p of t.parameters || []) if (p.range?.table === 'ToggleCfg') for (const [k, text] of p.suggest || []) toggles.set(Number(k), text); }
  return strip(s?.ref('SwitchNoteCfg', id)?.name) || strip(r?.name) || toggles?.get(Number(id)) || (s?.native('ToggleCfg', id) ? '原版开关 ' : '开关 ') + id;
};
/* 商品和手工作品没有自己的名字和图，用同编号的物品 */
const itself = (r, s, id = r.id) => s?.ref('ItemCfg', id) || s?.ref('BookCfg', id);   // 引用数据里的一条不带编号，由调用处给出
const NAMES = { ShopCfg: (r, s, id) => nameOf(itself(r, s, id)), DIYCfg: (r, s, id) => nameOf(itself(r, s, id)), ToggleCfg: switchName };
PICS.ShopCfg = PICS.DIYCfg = (r, s, id) => [first(itself(r, s, id)?.icon)];
const titleOf = (t, r, s, id) => NAMES[t]?.(r, s, id) || nameOf(r);
const pathsOf = (store, spec, id) => { for (const t of String(spec).split(/\s*\/\s*/)) { const r = store?.ref(t, id); if (r && PICS[t]) return PICS[t](r, store, id).filter(Boolean); } return []; };
const img = (paths, cls = '', small = true) => { const list = paths.filter(Boolean); return list.length ? `<img class="${cls}" src="${esc(asset(list[0], small))}" ${list.length > 1 ? `data-next="${esc(JSON.stringify(list.slice(1)))}"` : ''} alt="" loading="lazy" decoding="async">` : ''; };
const pic = (store, spec, id, cls = '') => img(pathsOf(store, spec, id), cls);
document.addEventListener('error', e => { const n = e.target; if (n?.tagName !== 'IMG' || !n.isConnected) return; const next = n.dataset.next && JSON.parse(n.dataset.next); if (!n._all) n._all = [n.getAttribute('src'), next || []]; if (next?.length) { n.dataset.next = JSON.stringify(next.slice(1)); if (next.length === 1) delete n.dataset.next; if (!n.dataset.from) n.dataset.from = n.getAttribute('src'); n.src = asset(next[0], /thumbnail=face/.test(n.dataset.from) ? 'face' : true); } else n.setAttribute('data-live-lost', ''); }, true);
document.addEventListener('load', e => { if (e.target?.tagName === 'IMG') e.target.removeAttribute('data-live-lost'); }, true);
/* 原版素材还在读取时，没显示出来的图片隔几秒再试，读到哪里露到哪里；全部读完时再试一遍。不重画页面 */
let tried = 0;
function retry(all) { let n = 0; for (const i of document.querySelectorAll('img[data-live-lost]')) { if (!all && (!i.getClientRects().length || ++n > 80)) continue; const [src, next] = i._all || [i.getAttribute('src'), []]; if (next.length) i.dataset.next = JSON.stringify(next); i.src = src; } }
addEventListener('desk-work', e => { if (!e.detail) { if (tried) { tried = 0; setTimeout(() => retry(true), 400); } return; } const t = performance.now(); if (t - tried > 3000) { tried = t; retry(false); } });

/* ── 表情 ── 人物实际拥有哪些表情。动态立绘的表情由游戏模型决定，向后端问一次并记住；画好一张露出一张 */
const sets = new Map(), female = () => Number(window.STUDIO_DOC?.S?.doc?.protagonistGender) === 2;
function faceSet(id, grade, cloth, changed) {
  const pid = window.STUDIO_CURRENT_PROJECT?.(), g = Number(id) === 0 && female() ? 2 : 1, k = [pid, id, grade, cloth, g].join('|'); let hit = sets.get(k); if (hit) { if (changed) hit.ears.add(changed); return hit; }
  hit = { faces: [], ready: new Set(), busy: true, ears: new Set(changed ? [changed] : []), path: f => `portrait-cache/${Number(id) === 0 && g === 2 ? '0-female' : id}-${grade}-${cloth}-${f}.png` }; sets.set(k, hit); let n = 0;
  const ask = async () => { if (window.STUDIO_CURRENT_PROJECT?.() !== pid) { sets.delete(k); return; } try { const r = await api('portraits', { projectId: pid, role: Number(id), grade: Number(grade), cloth: Number(cloth), face: 0, gender: g }), same = new Set((r.sameAsDefault || []).map(Number)), before = hit.faces.length + '|' + hit.ready.size + '|' + hit.busy; hit.faces = (r.faces || []).map(Number).filter(f => !same.has(f)); hit.ready = new Set((r.available || []).map(Number)); hit.busy = !!r.active; if (before !== hit.faces.length + '|' + hit.ready.size + '|' + hit.busy) for (const f of [...hit.ears]) f(); if (r.active || r.status === 'error' && n < 6) setTimeout(ask, Math.min(4000, 900 + 260 * n++)); } catch { hit.busy = false; for (const f of [...hit.ears]) f(); } }; ask(); return hit;
}
const LABEL = { PersonCfg: '人物', ItemCfg: '物品', BookCfg: '书籍', EvtCfg: '事件', TalkCfg: '对话', OptionCfg: '选项', PersonAttrCfg: '属性', PersonStateCfg: '状态', MapCfg: '地点', IntentCfg: '目标', ActionCfg: '行动', SkillCfg: '技能', KZoneContentCfg: '动态', PhoneMsgCfg: '短信', BgCfg: '背景', CGCfg: 'CG', AudioCfg: '声音', TraitsCfg: '特质', KZoneAvatarCfg: '头像', EndingPartCfg: '结局段落', ShopCfg: '商品', TextCfg: '文本', ToggleCfg: '开关', FuncCfg: '功能', KnowledgeTreeCfg: '知识',
  InteractCfg: '社交文本', EndingOptionCfg: '结局选项', ActionEvtCfg: '行动事件', KZoneCommentCfg: '动态评论', KZoneProfileCfg: '企鹅空间资料', ModFaceCfg: '表情', PersonGrowCfg: '成长与喜好', OtherRelationCfg: '关系分组', RenshengguanMemoryCfg: '珍贵记忆', PaperCfg: '纸条', CmdCfg: '指令', ModClothesCfg: '服装', ClothCfg: '服装', EventFolderCfg: '剧情线', EventNoteCfg: '事件备注', StoryOutlineCfg: '剧情大纲', SwitchNoteCfg: '开关备注', ItemTagCfg: '物品分类', ConditionTypeCfg: '条件指令', EffectTypeCfg: '效果指令', EffectConstCfg: '效果组合', RelationCfg: '人物关系', KZoneMessageBoardCfg: '企鹅留言', GiftEvtCfg: '送礼对话', MovieCfg: '电影', EndingDatingCfg: '相亲', JobCfg: '职业', NegotiationPlayerCfg: '辩论对手', FriendRequestCfg: '帮助同学', ExploreCfg: '探索', NegotiationSkillCfg: '交涉技能', NegotiationBuffCfg: '交涉状态', NewsCfg: '新闻', NewsCommentCfg: '新闻评论', NewsTypeCfg: '新闻分类', AnimationCfg: '番剧', AnimationTypeCfg: '番剧类型', AnimationCostCfg: '搜番消耗', AnimationRankCfg: '追番等级', AnimationWifeCfg: '本命角色', AnimeConCfg: '漫展活动', AnimeConExpCfg: '漫展等级', AnimeKzoneContentCfg: '追番动态', AnimeMarkCntCfg: '追番标记', TalkAnimeCfg: '聊番话题', FishCfg: '鱼类', FishTypeCfg: '鱼类等级', FishBaitCfg: '鱼饵', FishDiffCfg: '钓鱼手感', TripSpotCfg: '旅游景点', TripTypeCfg: '景点类型', TripLevelCfg: '旅游等级', TripEffectCfg: '旅游奖励', ExpoSiteCfg: '世博展馆', ExpoAttrCfg: '世博积分', ExpoEvtCfg: '世博事件', ClubActivityCfg: '社团活动', ClubMemberCfg: '社团成员', ClubDepartmentCfg: '社团部门', ClubDailyCfg: '社团日常', ClueRumorCfg: '线索与传闻', ClubMemeberCntCfg: '社团人数', ClubFundsCfg: '社团经费', DIYCfg: '手工作品', DIYRankCfg: '手工评级', HandicraftMiniGameCfg: '手工拼装', BirthdayPaintCfg: '生日猜画', BirthdayPaintGuessCfg: '猜画人物反应', BirthdayRewardCfg: '生日奖励', BirthdayLvCfg: '派对等级', BirthdayScoreCfg: '派对加分', LineMatchMinigameCfg: '生日连线', NegotiationTeamCfg: '交涉队伍', NegotiationTeammateCfg: '可招募队友', NegotiationTopicCfg: '辩论话题', NegotiationMiniGameCardCfg: '普通牌组', NegotiationMiniGameCardTypeCfg: '牌型与克制', NegotiationUniqueCardCfg: '特殊卡牌', NegotiationMiniGameCfg: '对局规则', NegotiationInvolvedCfg: '交涉投入', NegotiationCfg: '交涉行动', NegotiationChatCfg: '交涉闲聊', NegotiationTalkCfg: '交涉用语', MomPowerCfg: '妈妈的牌组', JobUnlockCfg: '职业解锁', MinigameCfg: '小游戏总配置', TVCfg: '电视节目', LovePhotoboothCfg: '大头贴相框', MinigameActionCfg: '社交关卡参数', LoveVindicateCfg: '表白结果', LoveVindicateRateCfg: '表白成功率', LoveActionCfg: '约会行动', LoveBadmintonCfg: '羽毛球对话', LoveBreakfastCfg: '爱心早餐', LoveDrawCfg: '情侣画', LoveRibbonCfg: '祈福飘带', LoveGreetingCfg: '早安问候', WishCfg: '许愿', PuzzleMinigameCfg: '拼图', BrickMinigameCfg: '砖块布局', PianoCfg: '钢琴曲目', BadmintonLevelCfg: '羽毛球对手', WeavingMinigameCfg: '针织花样', DrawingMinigameCfg: '连线图', MusicMinigameCfg: '音游曲谱',
  EvtTypeCfg: '触发时机', SeasonTypeCfg: '季节', RenshengguanTypeCfg: '人生观', ItemTypeCfg: '物品类型', KZoneColorCfg: '空间配色', KZoneFontCfg: '签名字体', NpcActivityCfg: '人物活动', TalkInputMinigameCfg: '输入答案' };
/* 选人和常见内容时的分组 */
const GROUPS = {
  PersonCfg: r => Number(r.init?.[0]) > 1 ? '有好感' : '无好感',
  ItemCfg: r => ({ 1: '消耗品', 2: '珍视物品', 4: '工具', 6: '服装', 7: '发型' })[r.type] || '其他',
  PersonAttrCfg: r => ({ 11: '主要属性', 10: '基础', 12: '性格倾向', 13: '品格' })[r.tag] || '其他',
  MapCfg: r => Number(r.type) === 2 ? '楼层' : '地点',
};
const WIDE = new Set(['EvtCfg', 'TextCfg', 'KZoneContentCfg', 'PhoneMsgCfg', 'EndingPartCfg', 'IntentCfg', 'OptionCfg', 'FuncCfg', 'KnowledgeTreeCfg', 'ActionCfg', 'SkillCfg', 'PersonAttrCfg', 'PersonStateCfg', 'TraitsCfg', 'MapCfg', 'ShopCfg']);

/* 开关和提示文字没有别的来处，选择时可以当场新建，立即写入模组 */
const NEW = { ToggleCfg: ['新建开关', '开关名称', '例如：已收到邀请函'], TextCfg: ['新建文本', '显示文字', '输入显示在游戏中的文字'] };
async function createIn(store, table, start) {
  const [title, label, ph] = NEW[table], name = String(await D.ask({ title, text: label, input: { value: start || '', placeholder: ph, max: table === 'TextCfg' ? 500 : 60 }, yes: '新建' }) || '').trim(); if (!name) return null;
  try { const r = await api('bench-new', { projectId: store.project.id, revision: store.revision, table, name }); store.revision = r.revision; if (store.refs) { store.refs[table] = { ...store.refs[table], [r.id]: { name } }; (store.own[table] ||= new Set()).add(String(r.id)); } store.onChange(true); return r.id; } catch (e) { D.fail(e); return null; }
}
/* 同一个选择窗只开一个：第一次还在读取或已经开着时，再点一下得到的是同一个窗 */
const openNow = new Map(), once = (key, open) => { const had = openNow.get(key); if (had) return had; const task = open().finally(() => openNow.delete(key)); openNow.set(key, task); return task; };
function pickRecord(store, spec, opt = {}) { return once('record ' + spec + (opt.title || ''), () => pickRecord_(store, spec, opt)); }
function pickRecord_(store, spec, { title, value, many = false, filter = null, allowZero = false, none = false, off = 0, max = 0, extra = null } = {}) {
  const tables = String(spec).split(/\s*\/\s*/); if (tables[0] === 'TalkCfg') return pickTalk(store, { title, value }); if (tables[0] === 'OptionCfg') return pickTalk(store, { title, value, option: true });
  return new Promise((done, no) => {
    const d = document.createElement('dialog'); d.className = 'pick fw'; const nameOf = (r, id) => titleOf(at, r, store, id), name = title || '选择' + tables.map(t => LABEL[t] || '内容').join('或'); d.setAttribute('aria-label', name);
    const chosen = new Set((many ? value || [] : value !== undefined && value !== null && value !== '' ? [value] : []).map(String)); let q = '', at = tables.find(t => [...chosen].some(id => store.ref(t, id))) || tables[0], group = '', shown = [];
    const recentKey = 'pick:' + tables.join('/');
    d.innerHTML = `<header class="pane w-hd"><h2>${esc(name)}</h2><label class="pick-find">${ico('search')}<input type="search" placeholder="搜索名称或编号" autocomplete="off" spellcheck="false"></label>${tables.length > 1 ? `<span class="seg pick-tabs">${tables.map(t => `<button type="button" data-t="${t}">${esc(LABEL[t] || '内容')}</button>`).join('')}</span>` : ''}${NEW[tables[0]] && !store.readOnly ? `<button type="button" class="primary" data-new>${ico('plus')}${NEW[tables[0]][0]}</button>` : ''}<button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><nav class="pane pick-groups"></nav><div class="pane pick-list"></div>${many || none ? `<footer class="pane w-ft"><span class="note"></span><span class="sp"></span>${none ? `<button type="button" data-none>${typeof none === 'string' ? esc(none) : '不设置'}</button>` : ''}${many ? '<button type="button" class="primary" data-ok>确定</button>' : ''}</footer>` : ''}`;
    const input = d.querySelector('input'), list = d.querySelector('.pick-list'), nav = d.querySelector('.pick-groups');
    const end = v => { d.close(); d.remove(); if (v !== null && v !== undefined && !many) state.set(recentKey, [String(v), ...state.get(recentKey, []).filter(x => x !== String(v))].slice(0, 12)); done(v); };
    /* 每张表只整理一次：名称、分组、是否属于本模组；本模组的排在前面。编号 0 多表示没有选择，是否列出由调用处决定（例如主角）；属性的 0 是心情，始终列出 */
    const tidy = new Map(), feed = D.feed(list), sorted = () => {
      let t = tidy.get(at); if (t) return t; const rows = store.refRows(at), mine = store.own[at] || new Set(Object.keys(store.now[at] || {})), of = GROUPS[at] || (() => ''), all = [], size = new Map(); let own = 0;
      for (const id in rows) { const r = rows[id]; if (!allowZero && at !== 'PersonAttrCfg' && Number(id) === 0 || filter && !filter(r, Number(id), at)) continue; const x = { id, r, n: nameOf(r, id), g: of(r), own: mine.has(id) }; if (x.g) size.set(x.g, (size.get(x.g) || 0) + 1); if (x.own) own++; all.push(x); }
      t = { all: own && own < all.length ? [...all.filter(x => x.own), ...all.filter(x => !x.own)] : all, by: new Map(all.map(x => [x.id, x])), size, own }; tidy.set(at, t); return t;
    };
    const cell = x => { const { id, r, n } = x, wide = WIDE.has(at), note = extra?.(r, id, at) ?? (r.desc && !wide ? '' : strip(first(r.desc || r.content)).slice(0, 60)); return `<button type="button" data-id="${esc(id)}" data-key="${at}${esc(id)}" class="${chosen.has(id) ? 'on' : ''}">${img((PICS[at] || (() => []))(r, store), 'pick-pic') || (wide ? '' : `<i class="pick-pic">${esc((n || '？').slice(0, 1))}</i>`)}<span><strong>${esc(n || '未命名')}</strong>${note && note !== n ? `<small>${esc(note)}</small>` : ''}</span><small class="num id">${esc(id)}</small></button>`; };
    const count = () => { const say = d.querySelector('footer .note'); if (say) say.textContent = many ? `已选 ${chosen.size} 个${max ? '，最多 ' + max + ' 个' : ''}` : ''; };
    function draw(open = false) {
      const t = sorted(), used = state.get(recentKey, []).map(id => t.by.get(id)).filter(Boolean); let all = t.all, show = -1;
      const tabs = [['', '全部', all.length], ...(t.own ? [['@mine', '本模组', t.own]] : []), ...(used.length ? [['@used', '最近使用', used.length]] : []), ...[...t.size].map(([g, n]) => [g, g, n])];
      morph(nav, tabs.length > 1 ? tabs.map(([v, l, n]) => `<button type="button" data-g="${esc(v)}" class="${group === v ? 'on' : ''}">${esc(l)}<small>${n}</small></button>`).join('') : '');
      if (group === '@mine') all = all.filter(x => x.own); else if (group === '@used') all = used; else if (group) all = all.filter(x => x.g === group);
      if (q) { const score = x => x.id === q || x.n === q ? 0 : x.n.startsWith(q) ? 1 : x.n.includes(q) ? 2 : 3; all = all.filter(x => matches(q, x.n, x.id)).map(x => [score(x), x]).sort((a, b) => a[0] - b[0]).map(x => x[1]); }
      else if (open && chosen.size) show = all.findIndex(x => chosen.has(x.id));   // 打开时停在已选的一项
      shown = all; d.toggleAttribute('data-flat', !nav.children.length); list.className = 'pick-list' + (WIDE.has(at) ? ' wide' : '');
      feed.set(all, cell, { blank: '<div class="empty"><p>未找到匹配项，可更换关键词或输入编号。</p></div>', show, top: !open }); count(); d.querySelectorAll('[data-t]').forEach(b => b.classList.toggle('on', b.dataset.t === at));
    }
    d.onclick = e => {
      if (e.target === d || e.target.closest('[data-x]')) return end(null); const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.t) { at = b.dataset.t; group = ''; draw(); } else if (b.dataset.g !== undefined) { group = b.dataset.g; draw(); } else if (b.hasAttribute('data-none')) end(many ? [] : off); else if (b.hasAttribute('data-ok')) end([...chosen].map(Number)); else if (b.hasAttribute('data-new')) return createIn(store, tables[0], q).then(v => { if (v) end(v); });
      else if (b.dataset.id !== undefined) { if (!many) return end(Number(b.dataset.id)); if (chosen.has(b.dataset.id)) chosen.delete(b.dataset.id); else if (!max || chosen.size < max) chosen.add(b.dataset.id); b.classList.toggle('on', chosen.has(b.dataset.id)); count(); }
    };
    const find = () => { q = input.value.trim(); if (done_) draw(); }; input.oninput = e => { if (!e.isComposing && done_) find(); }; input.addEventListener('compositionend', find);
    d.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter' && e.target === input && !e.isComposing) { e.preventDefault(); if (many && !q) { if (chosen.size) end([...chosen].map(Number)); } else if (!many && !q && chosen.size) end(null); else if (shown[0]) { const id = shown[0].id; if (many) { if (chosen.has(id) || !max || chosen.size < max) chosen.add(id); input.value = q = ''; draw(); } else end(Number(id)); } } });   // 多选时，搜索框为空再按回车即为确定
    d.oncancel = e => { e.preventDefault(); end(null); };
    // 点下去立刻开窗，内容边读边来：等读完才出现的话，会以为没点到，再点一次
    let done_ = false; document.body.append(d); d.showModal(); input.focus(); setTimeout(() => { if (!done_ && d.isConnected) list.innerHTML = '<div class="empty"><i class="spinner"></i></div>'; }, 80);
    store.need(...tables, ...(tables.includes('PersonAttrCfg') ? ['PersonStateCfg'] : []), ...(tables.some(t => NAMES[t]) ? ['ItemCfg', 'BookCfg'] : [])).then(() => { done_ = true; if (!d.isConnected) return; at = tables.find(t => [...chosen].some(id => store.ref(t, id))) || at; q = input.value.trim(); draw(true); }, e => { done_ = true; if (d.isConnected) { d.close(); d.remove(); } no(e); });
  });
}

function pickTalk(store, opt = {}) { return once('talk ' + (opt.title || '') + !!opt.option, () => pickTalk_(store, opt)); }
function pickTalk_(store, { title, value, option = false } = {}) {
  return new Promise(done => {
    const d = document.createElement('dialog'); d.className = 'pick pick-talk fw'; d.setAttribute('aria-label', title || '选择对话'); let q = '', event = null, rows = [], note = '', seq = 0;
    d.innerHTML = `<header class="pane w-hd"><h2>${esc(title || (option ? '选择选项' : '选择对话'))}</h2><label class="pick-find">${ico('search')}<input type="search" placeholder="搜索对话，或输入编号"></label><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><div class="pane pick-list wide" data-events></div><div class="pane pick-list wide" data-lines></div>`;
    const input = d.querySelector('input'), left = d.querySelector('[data-events]'), right = d.querySelector('[data-lines]'), end = v => { d.close(); d.remove(); done(v); };
    const feed = D.feed(left); let events = null, drawn = null;
    const paint = () => {
      if (!events) { const mine = store.own.EvtCfg || new Set(); events = Object.entries(store.refRows('EvtCfg')).map(([id, r]) => [id, nameOf(r)]).sort((a, b) => mine.has(b[0]) - mine.has(a[0])); }
      if (drawn !== q) { drawn = q; feed.set(q ? events.filter(([id, n]) => matches(q, n, id)) : events, ([id, n]) => `<button type="button" data-ev="${id}" data-key="${id}" class="${String(event) === id ? 'on' : ''}"><span><strong>${esc(n || '未命名')}</strong></span><small class="num id">${id}</small></button>`, { blank: '<p class="note">无匹配事件</p>', top: true }); }
      else for (const b of left.querySelectorAll('.on,[data-ev="' + event + '"]')) b.classList.toggle('on', b.dataset.ev === String(event));
      morph(right, rows.map(r => `<button type="button" data-id="${r.id}" class="${Number(value) === Number(r.id) ? 'on' : ''}"><span><small>${esc(r.who || '')}</small><strong>${esc(r.text || '空白对话')}</strong></span><small class="num id">${r.id}</small></button>`).join('') || `<div class="empty"><p>${esc(note || '请在左侧选择事件，或直接搜索对话。')}</p></div>`);
    };
    async function look(params) { const n = ++seq; note = '正在读取…'; rows = []; paint(); try { const r = await api('bench-talks?' + new URLSearchParams({ projectId: store.project.id, kind: option ? 'option' : 'talk', ...params })); if (n !== seq) return; rows = r.rows; note = '未找到匹配项。'; } catch (e) { note = window.STUDIO_TELL(e); } paint(); }
    const search = D.debounce(() => { paint(); if (q.length > 1 || /^\d+$/.test(q)) look({ q }); }, 220);
    input.oninput = () => { q = input.value.trim(); search(); }; d.oncancel = e => { e.preventDefault(); end(null); }; d.addEventListener('keydown', e => e.stopPropagation());
    d.onclick = e => { if (e.target === d || e.target.closest('[data-x]')) return end(null); const ev = e.target.closest('[data-ev]'), t = e.target.closest('[data-id]'); if (ev) { event = Number(ev.dataset.ev); look({ event }); } else if (t) { const r = rows.find(x => String(x.id) === t.dataset.id); store.talkNames[(option ? 'OptionCfg' : 'TalkCfg') + r.id] = (r.who ? r.who + '：' : '') + (r.text || '空白对话').slice(0, 24); end(Number(r.id)); } };
    document.body.append(d); d.showModal(); input.focus(); store.need('EvtCfg').then(() => { if (!d.isConnected) return; paint(); if (Number(value)) look({ near: value }); }).catch(e => { end(null); D.fail(e); });
  });
}
/* 一段对话的开头几句，供页面直接显示 */
function peekTalk(store, id) {
  const all = store.talkPeek ||= {}; if (all[id]) return all[id]; all[id] = { rows: null };
  api('bench-talks?' + new URLSearchParams({ projectId: store.project.id, near: id, limit: 8 })).then(r => { all[id] = { rows: r.rows }; store.onChange(true); }).catch(() => { all[id] = { rows: [] }; }); return all[id];
}
/* 游戏自带的小表情，动态、短信和头顶气泡共用 */
function pickEmoji(value) {
  const M = window.StudentAgeSocialMedia, url = '/api/social-emojis?token=' + encodeURIComponent(window.STUDIO_TOKEN); return new Promise(done => {
    const d = document.createElement('dialog'); d.className = 'pick pick-emoji fw'; d.dataset.flat = ''; d.setAttribute('aria-label', '选择表情'); d.innerHTML = `<header class="pane w-hd"><h2>选择表情</h2><span class="sp"></span><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><div class="pane pick-list emoji">${M.glyphs.map((_, i) => `<button type="button" data-e="${i}" class="${i === value ? 'on' : ''}">${M.emoji(i, url)}</button>`).join('') || '<div class="empty"><p>表情图尚未加载。</p></div>'}</div>`;
    const end = v => { d.close(); d.remove(); done(v); }; d.onclick = e => { const b = e.target.closest('[data-e]'); if (e.target === d || e.target.closest('[data-x]')) end(null); else if (b) end(Number(b.dataset.e)); }; d.oncancel = e => { e.preventDefault(); end(null); }; document.body.append(d); d.showModal();
  });
}
/* 只看不改的整段对话：原版的，或别处引用的 */
async function readTalk(project, id, title = '') {
  const d = document.createElement('dialog'); d.className = 'pick tw fw'; d.setAttribute('aria-label', title || '原版对话'); d.innerHTML = `<header class="pane w-hd"><h2>${esc(title || '原版对话')}</h2><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><div class="pane tw-b"><p class="note">正在读取…</p></div>`;
  const end = () => { d.close(); d.remove(); }; d.onclick = e => { if (e.target === d || e.target.closest('[data-x]')) end(); }; d.oncancel = e => { e.preventDefault(); end(); }; d.addEventListener('keydown', e => e.stopPropagation()); document.body.append(d); d.showModal();
  const r = await api('bench-talks?' + new URLSearchParams({ projectId: project, near: id })); d.querySelector('.tw-b').innerHTML = r.rows.length ? `<div class="ev-script read">${r.rows.map(x => `<div><b>${esc(x.who)}</b><p>${esc(x.text || '（无对话）')}</p></div>`).join('')}</div>` : '<p class="note">该对话已不存在。</p>';
}
/* 就地写一段短对话：回车换下一句，说话人自动在两人之间轮换。写完立即存成事件外对话，返回第一句的编号 */
function writeTalk(store, opt = {}) { return once('write ' + (opt.title || ''), () => writeTalk_(store, opt)); }
function writeTalk_(store, { title = '新建对话', name = '', who = 0, favor = 0 } = {}) {
  return new Promise(done => {
    const d = document.createElement('dialog'); d.className = 'pick tw fw'; d.setAttribute('aria-label', title); const key = ['talk', title, who].join('|'), old = D.save.take(key), lines = old?.lines?.length ? old.lines : [{ role: Number(who) || 0, text: '' }]; let gain = Number(old?.gain) || 0, busy = false;
    // 没写完时关掉编辑器，下次从这里打开仍能接着写
    const release = D.save.hold(key, { get: () => lines.some(l => l.text.trim()) ? { lines, gain } : null }), end = v => { release(); d.close(); d.remove(); done(v); }, call = r => r === -1 ? '旁白' : r === 0 ? '主角' : nameOf(store.ref('PersonCfg', r)) || '人物 ' + r;
    d.innerHTML = `<header class="pane w-hd"><h2>${esc(title)}</h2><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><div class="pane tw-b"></div><footer class="pane w-ft">${favor ? `<span class="tw-g">结束时好感<input class="nb-i" inputmode="numeric" value="${gain}" aria-label="好感变化"></span>` : '<span class="note">保存后可在完整编辑中设置背景、表情和选项。</span>'}<span class="sp"></span><button type="button" data-x>取消</button><button type="button" class="primary" data-ok>完成</button></footer>`;
    const body = d.querySelector('.tw-b'), fit = n => { n.style.height = 'auto'; n.style.height = Math.max(36, n.scrollHeight) + 'px'; };
    const draw = at => { body.innerHTML = lines.map((l, i) => `<div class="tw-r"><button type="button" class="tw-w" data-who="${i}">${l.role > 0 ? pic(store, 'PersonCfg', l.role, 'tw-p') || `<i class="tw-p">${esc(call(l.role).slice(0, 1))}</i>` : `<i class="tw-p">${call(l.role).slice(0, 1)}</i>`}<span>${esc(call(l.role))}</span>${ico('down')}</button><textarea rows="1" data-i="${i}" placeholder="输入对话，按回车添加下一句">${esc(l.text)}</textarea>${lines.length > 1 ? `<button type="button" class="icon-button bare" data-cut="${i}" aria-label="删除本句">${ico('x')}</button>` : ''}</div>`).join(''); body.querySelectorAll('textarea').forEach(fit); if (at !== undefined) body.querySelector(`textarea[data-i="${at}"]`)?.focus(); };
    d.querySelector('.tw-g input')?.addEventListener('input', e => { gain = Number(e.target.value) || 0; });
    body.oninput = e => { D.save.nudge(); const n = e.target; if (n.dataset.i !== undefined) { lines[Number(n.dataset.i)].text = n.value; fit(n); } };
    body.addEventListener('keydown', e => { const n = e.target; if (n.dataset.i === undefined || e.isComposing) return; const i = Number(n.dataset.i); if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); if (e.metaKey || e.ctrlKey) return save(); const now = lines[i].role, other = lines.slice(0, i).reverse().find(l => l.role !== now)?.role ?? (now === 0 ? Number(who) || -1 : 0); lines.splice(i + 1, 0, { role: other, text: '' }); draw(i + 1); } else if (e.key === 'Backspace' && !n.value && lines.length > 1) { e.preventDefault(); lines.splice(i, 1); draw(Math.max(0, i - 1)); } });
    async function save() { if (busy) return; const list = lines.filter(l => l.text.trim()); if (!list.length) { body.querySelector('textarea').focus(); return D.toast('请至少填写一句对话。'); } busy = true; gain = Number(d.querySelector('.tw-g input')?.value) || 0; try { const r = await api('bench-talk-new', { projectId: store.project.id, revision: store.revision, name: name || title, lines: list.map(l => ({ role: l.role, text: l.text.trim() })), effect: favor && gain ? [[20, 1, Number(favor), gain]] : [] }); store.revision = r.revision; end(r.talkId); store.onChange(true); } catch (e) { busy = false; D.fail(e); } }
    d.onclick = async e => { if (e.target === d || e.target.closest('[data-x]')) { if (lines.some(l => l.text.trim()) && !await D.ask({ title: '放弃未完成的对话', text: '已填写的对话不会保留。', yes: '放弃', danger: true })) return; return end(null); } const b = e.target.closest('button'); if (!b) return; if (b.hasAttribute('data-ok')) return save(); if (b.dataset.cut !== undefined) { lines.splice(Number(b.dataset.cut), 1); return draw(); }
      if (b.dataset.who !== undefined) { const i = Number(b.dataset.who), known = [...new Set([Number(who) || 0, 0, -1, ...lines.map(l => l.role)])], it = await D.menu(b, [...known.map(r => ({ label: call(r), on: r === lines[i].role, v: r })), '-', { label: '选择其他人物', icon: 'people', v: 'more' }]); if (!it) return; const v = it.v === 'more' ? await pickRecord(store, 'PersonCfg', { title: '选择说话人' }) : it.v; if (v === null || v === undefined) return; lines[i].role = v; draw(i); } };
    d.oncancel = e => { e.preventDefault(); d.querySelector('[data-x]').click(); }; d.addEventListener('keydown', e => e.stopPropagation());
    store.need('PersonCfg').then(() => { document.body.append(d); d.showModal(); draw(0); });
  });
}
/* 条件里引用的对话和选项：按编号取一小段台词当名字 */
D.talkNames = (store, kind, rows) => {
  const want = { TalkCfg: new Set(), OptionCfg: new Set() }; for (const row of rows) { const t = D.logic.find(kind, row); for (const p of t?.parameters || []) if (want[p.range?.table] && Number(row[p.index]) && !(p.range.table + row[p.index] in store.talkNames)) want[p.range.table].add(row[p.index]); }
  for (const [table, ids] of Object.entries(want)) if (ids.size) { for (const id of ids) store.talkNames[table + id] = '…'; api('bench-talks?' + new URLSearchParams({ projectId: store.project.id, kind: table === 'OptionCfg' ? 'option' : 'talk', ids: [...ids].join(',') })).then(r => { for (const id of ids) store.talkNames[table + id] = '#' + id; for (const x of r.rows) store.talkNames[table + x.id] = (x.who ? x.who + '：' : '') + (x.text || '空白对话').slice(0, 24); store.onChange(true); }).catch(() => {}); }
};
Object.assign(D, { titleOf, pickEmoji, peekTalk, writeTalk, readTalk, strip, first, nameOf, pic, img, pathsOf, headOf, faceSet, pickRecord, pickTalk, NAMES, tableLabel: (t, other = '其他配置') => LABEL[t] || (t ? other : ''), useName: u => u.label || (u.table ? `未命名的${LABEL[u.table] || '内容'} ${u.id}` : String(u.text || '').replace(/ #(?=\d)/g, ' ')), PICS });
})();
