/* 外壳：顶栏、左侧圆钮、页签、底部提示、⌘K 搜索，以及窗后面的“世界”。
   只画界面；去哪一页、保存、撤销都交给 STUDIO_NAV。 */
(() => {
'use strict';
const { esc, $, ico, morph, menu, pop, ask, state, matches, key, fail, asset, api } = window.Desk, Map_ = window.DeskMap, nav = () => window.STUDIO_NAV;
const el = (tag, id, cls = '') => { const n = document.createElement(tag); n.id = id; if (cls) n.className = cls; return n; };
const world = el('div', 'desk-world'), bar = el('header', 'studio-toolbar', 'desk-bar'), rail = el('nav', 'desk-rail'), point = el('i', 'desk-point'), tabs = el('nav', 'desk-tabs'), hints = el('footer', 'desk-hints');
world.setAttribute('aria-hidden', 'true'); bar.setAttribute('aria-label', '顶栏'); rail.setAttribute('aria-label', '分区'); tabs.setAttribute('aria-label', '页面');
document.body.prepend(world, bar, rail, point, tabs); point.setAttribute('aria-hidden', 'true'); document.body.append(hints);
let now = null, info = { counts: {}, features: [] }, records = null, recordsFor = '', recordsAt = 0;

/* ── 世界 ── 每个分区对着浮城的一处场景。窗里透出来的那层玻璃是事先糊好的小图，不用实时模糊 */
let worldAt = '', worldSeq = 0; const far = document.head.appendChild(document.createElement('style')), glass = document.head.appendChild(document.createElement('style'));   // 只写给用到它的几处：写在根节点上，每换一次场景整页都要重算
const lit = () => document.documentElement.dataset.theme === 'day' ? 'day' : 'night', scenery = at => { const img = new Image(); img.alt = ''; img.src = `/scene/${at}.webp?v=${window.STUDIO_BUILD || ''}`; return img; };
/* 同一场景的另一种光线提前备好（twin）：换主题时背景、窗口与身后的虚景在同一帧换好，随整个画面一起渐变，位置和大小都不动 */
let worldName = '', twin = null; const fars = new Map();
function setWorld(name) {
  const at = name + '-' + lit(); if (at === worldAt) return;
  const same = name === worldName, was = worldAt, seq = ++worldSeq, ready = twin?.at === at ? twin.img : null, img = ready || scenery(at); worldAt = at; worldName = name;
  const put = () => {
    if (seq !== worldSeq) return; const old = [...world.children]; img.className = !old.length || ready ? '' : same ? 'desk-tone' : 'desk-arrive'; world.append(img);
    glass.textContent = `.w,.fold-t span,.b-tabs>button,.desk-find,#desk-hints kbd,.stage-strip>div,#desk-ai[data-shape=page],.su-w,.studio-layer-shield{--glass:url("/scene/${at}-glass.webp?v=${window.STUDIO_BUILD || ''}")}`;
    if (ready) { old.forEach(n => n.remove()); twin = same && old.length ? { at: was, img: old.at(-1) } : null; } else setTimeout(() => old.forEach(n => n.remove()), 950);
    if (fars.has(at)) distant(img, at); else setTimeout(() => distant(img, at).catch(() => {}), 1100);
    setTimeout(() => prepare(name, at).catch(() => {}), 2600);
  };
  if (ready) put(); else img.decode().then(put, put);
}
async function prepare(name, at) {
  const other = name + (at.endsWith('-day') ? '-night' : '-day'); if (worldAt !== at || twin?.at === other) return;
  const img = scenery(other), pane = new Image(); pane.src = `/scene/${other}-glass.webp?v=${window.STUDIO_BUILD || ''}`; await Promise.all([img.decode(), pane.decode().catch(() => {})]); if (worldAt !== at) return; twin = { at: other, img }; await distant(img, other);
}
/* 大窗口身后的那一片：场景缩成小图再放大，等于对焦在窗上、远处虚掉。每个场景趁空做一次，之后只是一张静止的图 */
async function distant(img, at) {
  if (!fars.has(at)) {
    const c = document.createElement('canvas'), g = c.getContext('2d'), s = document.createElement('canvas'), t = s.getContext('2d'), bmp = await createImageBitmap(await (await fetch(img.src)).blob(), { resizeWidth: 224, resizeHeight: 126, resizeQuality: 'medium' });
    s.width = 224; s.height = 126; t.drawImage(bmp, 0, 0); c.width = 560; c.height = 315; g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high'; g.drawImage(s, 0, 0, 560, 315); bmp.close?.();
    const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', .86)); if (!blob) return; fars.set(at, URL.createObjectURL(blob));
  }
  if (at === worldAt) far.textContent = `.studio-layer-shield{--far:url("${fars.get(at)}")}`;
}
setWorld('hall');
function camera(to) { const c = world.style; if (!to) { c.removeProperty('--cam'); return; } const W = innerWidth, H = innerHeight, k = Math.max(W / 2560, H / 1441), top = (H - 1441 * k) / 2, y0 = top + 1441 * k * to.fy, zoom = Math.max(1, (to.y - top) / Math.max(1, y0 - top)); c.setProperty('--cam', `translate(${Math.round(to.x - W / 2)}px,${Math.round(to.y - (top + (y0 - top) * zoom))}px) scale(${zoom.toFixed(3)})`); c.setProperty('--cam-at', `50% ${Math.round(top)}px`); }

/* ── 顶栏 ── */
const LOGO = '<svg class="desk-logo" viewBox="0 0 32 32" aria-hidden="true"><path d="M16 2.6 24.4 15.4 16 29.4 7.6 15.4ZM7.6 15.4 14.6 17.6 24.4 15.4M16 2.6 14.6 17.6 16 29.4"/></svg>';
const act = (name, icon, tip, on) => `<button class="desk-act" data-nav="${name}" aria-label="${tip}" data-tip="${tip}" ${on ? '' : 'disabled'}>${ico(icon)}</button>`;
/* 作者订阅了自己发布的模组：打开的是订阅的那一份，本地那一份才能编辑 */
const mine = p => p && window.STUDIO_PROJECTS?.().find(x => !x.readOnly && x.packageId && x.packageId === p.packageId);
function paintBar() {
  const s = now, p = s.project, own = s.readOnly && mine(p);
  morph(bar, `<button class="desk-brand" data-go="home" aria-label="返回总览">${LOGO}<span>拾光工坊<b>2.1</b></span></button>
<button class="desk-mod" data-do="mods" aria-haspopup="dialog" ${s.busy && !p ? 'disabled' : ''}><span class="desk-mod-name">${p ? esc(p.name) : '选择模组'}</span>${s.readOnly && p ? '<span class="tag">只读</span>' : ''}${s.original ? '<span class="tag hot">原版修改</span>' : ''}${s.plugins ? '<span class="tag hot">插件</span>' : ''}${ico('down')}</button>${!s.readOnly || !p ? '' : own ? `<button class="desk-fork" data-key="fork" data-own="${own.id}" data-tip="当前打开的是订阅版本，仅供查看。本地有同一模组，可直接编辑">打开本地版本</button>` : '<button class="desk-fork" data-key="fork" data-nav="copy" data-tip="订阅模组仅供查看。创建副本后可编辑，原模组保持不变">创建副本</button>'}
<span class="desk-steps">${act('back', 'left', '后退 ' + key('Alt+') + '←', s.canBack)}${act('forward', 'right', '前进 ' + key('Alt+') + '→', s.canForward)}</span>
<label class="desk-find" data-key="find">${ico('search')}<input id="desk-q" type="search" role="combobox" placeholder="搜索页面与内容" aria-label="搜索页面与内容" aria-controls="desk-drop" autocomplete="off" spellcheck="false" ${p ? '' : 'disabled'}><kbd>${key('Ctrl+')}K</kbd></label>
<span class="desk-steps">${act('undo', 'undo', '撤销 ' + key('Ctrl+') + 'Z', s.canUndo)}${act('redo', 'redo', '重做 ' + key('Ctrl+Shift+') + 'Z', s.canRedo)}</span>
<button class="desk-save ${s.canSave ? 'primary' : ''}" data-nav="save" ${s.canSave ? '' : 'disabled'} data-tip="${key('Ctrl+')}S">${s.saving ? '正在保存' : s.dirty && !s.readOnly ? '保存' : '已保存'}</button>
<button class="desk-act" data-do="ai" aria-label="AI 助手" aria-pressed="false" data-tip="AI 助手 ${key('Ctrl+')}J" ${p ? '' : 'disabled'}>${ico('spark')}</button>
<button class="desk-act" data-do="guide" aria-label="引导与操作说明" data-tip="引导与操作说明" aria-haspopup="menu" ${p ? '' : 'disabled'}>${ico('help')}</button>
<button class="desk-act" data-do="tools" aria-label="工具与设置" data-tip="工具与设置" aria-haspopup="menu">${ico('gear')}</button>`);
}

/* ── 导航轨和页签 ── */
const FEATURE_TABLES = { story: ['EvtCfg'], persons: ['PersonCfg'], 'external-dialogues': [], 'idle-chats': ['InteractCfg'], posts: ['KZoneContentCfg'], 'flea-market': [], explorations: ['ExploreCfg'], minigames: ['MinigameActionCfg'], jobs: ['JobCfg'], 'negotiation-teams': ['NegotiationTeamCfg', 'NegotiationPlayerCfg'], endings: ['EndingPartCfg', 'EndingOptionCfg'] };
/* 合并过的页面把几个旧功能的数量加在一起 */
const countOf = id => { const seen = new Set(); for (const m of Map_.membersOf(id)) { const f = info.features.find(f => f.id === m); if (f) for (const t of FEATURE_TABLES[m] || f.tables || []) seen.add(t); } let n = 0; for (const t of seen) n += info.counts[t] || 0; return n; };
/* 插件关卡只在插件编辑模式中列出 */
const usable = id => id === 'plugins' ? !!now?.plugins : ['home', 'manifest', 'advanced', 'images', 'videos', 'story'].includes(id) || !info.features.length || Map_.membersOf(id).some(m => info.features.some(f => f.id === m));
function paintRail() {
  const at = Map_.sectionOf(now.page || 'home')?.id;
  morph(rail, Map_.sections.map((s, i) => `<button class="desk-stop${s.id === at ? ' on' : ''}" data-section="${s.id}" ${now.project ? '' : 'disabled'} ${s.id === at ? 'aria-current="page"' : ''} title="${key('Alt+')}${(i + 1) % 10}"><i>${ico(s.icon)}</i><span>${s.label}</span></button>`).join(''));
  const section = Map_.sectionOf(now.page || 'home');
  setWorld(section?.world || 'hall'); aim();
  if (!section || !now.project) { morph(tabs, ''); return; }
  morph(tabs, `<h1><b>${String(Map_.sections.indexOf(section) + 1).padStart(2, '0')}</b>${section.label}</h1>` + section.pages.filter(usable).map(id => { const n = id === 'home' ? 0 : countOf(id), on = id === Map_.resolve(now.page || ''); return `<button data-page="${id}" class="${on ? 'on' : ''}" ${on ? 'aria-current="page"' : ''}>${esc(Map_.label(id))}${n ? `<small class="num">${n}</small>` : ''}</button>`; }).join('') + '<span class="sp"></span><span id="desk-tab-tools" data-keep></span>');
}
// 小尖角停在亮着的圆钮旁边
/* 圆钮的位置只随窗口大小变化，量过一次就记下，换页时不再为它强制排版 */
const spots = new Map();
function aim() {
  const put = y => { point.style.opacity = ''; point.style.transform = `translateY(${y}px)`; }, on = rail.querySelector('.on'); if (!on || !now?.project) { point.style.opacity = 0; return; } const at = on.dataset.section; if (spots.has(at)) return put(spots.get(at));
  requestAnimationFrame(() => { for (const b of rail.querySelectorAll('[data-section]')) { const i = b.querySelector('i'); if (i.offsetHeight) spots.set(b.dataset.section, Math.round(rail.offsetTop + b.offsetTop + i.offsetTop + i.offsetHeight / 2 - 8)); } const y = spots.get(rail.querySelector('.on')?.dataset.section); if (y !== undefined) put(y); });
}
addEventListener('resize', () => { spots.clear(); aim(); });

/* ── 底部提示 ── 左边是状态，右边是这一页的快捷键 */
const pageHints = new Map(); let music = null, work = null;
function paintHints() {
  const s = now, say = s.busy ? '正在处理…' : !s.project ? '' : s.readOnly ? '订阅模组仅供查看，创建副本后可编辑' : s.dirty ? `${window.Desk.save.count() || ''} 处修改未保存`.trim() : '已保存';
  const keys = [...(pageHints.get(Map_.resolve(s.page || '')) || []), [key('Alt+') + '1–9', '切换分区'], [key('Ctrl+') + 'K', '搜索']];
  morph(hints, `<div class="hint-l"><button type="button" id="studio-save-state" ${say ? '' : 'hidden'} class="${s.dirty && !s.readOnly ? 'hot' : ''}" data-do="changes" ${s.dirty && !s.readOnly ? '' : 'disabled'}>${say}</button>${work ? `<button data-do="work" data-tip="${esc(work.text)}" data-tip-side="top"><span>${esc(work.label)}</span><progress max="100" value="${work.percent}"></progress></button>` : ''}</div><div class="hint-k">${keys.map(([k, t]) => `<span class="desk-key">${String(k).split(' ').map(x => `<kbd>${esc(x)}</kbd>`).join('')}${esc(t)}</span>`).join('')}</div><div class="hint-r">${music ? `<button data-do="music" data-tip="背景音乐" data-tip-side="top">${ico('music')}<span>${esc(music.playing ? music.name : '音乐已暂停')}</span></button>` : ''}</div>`);
}
function paint() { if (!now) return; paintBar(); paintRail(); paintHints(); document.body.dataset.view = now.view; document.body.dataset.page = now.page || ''; }

/* ── 记录索引 ── 计数和搜索共用；存过盘以后再取一次 */
const refreshIndex = window.Desk.debounce(async () => {
  const id = window.STUDIO_CURRENT_PROJECT?.(), began = Date.now(); if (!id) return;
  try { const data = await api('bench-index?projectId=' + encodeURIComponent(id)); if (window.STUDIO_CURRENT_PROJECT?.() !== id) return; records = data.records; recordsFor = id; recordsAt = began; info.counts = data.counts; const f = window.STUDIO_WORKSHOP_NAV?.features?.(); if (f?.length) info.features = f; if (now) paintRail(); window.dispatchEvent(new CustomEvent('desk-index', { detail: data })); } catch { /* 计数只是提示，取不到就不显示 */ }
}, 260);

/* ── 模组窗 ── */
function mods() {
  const list = now.projects, own = list.filter(p => !p.readOnly), sub = list.filter(p => p.readOnly), cur = now.project?.id; let q = '';
  const rows = set => set.filter(p => !q || matches(q, p.name)).map(p => `<button data-mod="${esc(p.id)}" class="${p.id === cur ? 'on' : ''}" title="${esc(p.path || '')}"><strong>${esc(window.STUDIO_PROJECT_LABEL ? window.STUDIO_PROJECT_LABEL(p, list) : p.name)}</strong>${p.id === cur ? ico('check') : ''}</button>`).join('');
  const body = () => `${own.length ? `<div class="sec">我的模组 <span class="num">${own.length}</span></div>${rows(own)}` : ''}${sub.length ? `<div class="sec">订阅模组（只读） <span class="num">${sub.length}</span></div>${rows(sub)}` : ''}` || '<p class="note">暂无模组。</p>';
  pop($('[data-do=mods]', bar), `<div class="desk-mods"><label>${ico('search')}<input type="search" placeholder="搜索模组" aria-label="搜索模组"></label><div class="desk-mods-list">${body()}</div><footer><button class="primary" data-a="create">${ico('plus')}新建模组</button><button data-a="copy" ${cur && !now.original ? '' : 'disabled'}>${ico('copy')}创建副本</button><button data-a="merge">${ico('merge')}合并</button><button data-a="refresh" class="icon-button" data-tip="重新读取模组列表">${ico('refresh')}</button></footer></div>`, { width: 380, setup(node, close) {
    const input = node.querySelector('input'); input.focus({ preventScroll: true }); input.oninput = () => { q = input.value; morph(node.querySelector('.desk-mods-list'), body()); };
    node.onclick = e => { const m = e.target.closest('[data-mod]'), a = e.target.closest('[data-a]')?.dataset.a; if (m) { close(); nav().openProject(m.dataset.mod); } else if (a) { close(); if (a === 'merge') window.STUDIO_MERGE_MODS().catch(fail); else nav().action(a); } };
    input.onkeydown = e => { if (e.key === 'Enter') node.querySelector('[data-mod]')?.click(); };
  } });
}

/* ── 工具菜单 ── 原来右下角那一排没有名字的圆钮都收在这里 */
const extra = [];
window.STUDIO_CORNER_TOOLS = { add(button) { extra.push(button); } };
const theme = () => window.STUDIO_THEME;
/* AI 助手和引导不随外壳加载，用到或空闲时才读 */
const ai = () => window.Desk.need('ai').then(() => window.DeskAI.show()).catch(fail);
const guide = what => window.Desk.need('guide').then(() => window.DeskGuide[what]()).catch(fail);
function tools(at) {
  const s = now, p = !!s.project, ro = s.readOnly;
  menu(at, [
    { label: '工坊设置', icon: 'gear', run: () => window.STUDIO_OPEN_SETTINGS?.() },
    { label: '本页引导', icon: 'help', disabled: !p, run: () => guide('start') },
    { label: '操作说明', icon: 'info', run: () => guide('index') }, '-',
    ...extra.map(b => ({ label: b.title || b.getAttribute('aria-label'), icon: b.dataset.icon || 'code', disabled: b.disabled || b.hidden, on: b.getAttribute('aria-pressed') === 'true', run: () => b.click() })),
    { label: '背景音乐', icon: 'music', run: () => window.STUDIO_MUSIC_TOGGLE?.() }, '-',
    { label: '修改原版资源', icon: 'edit', on: s.original, note: s.original ? '已开启' : '', disabled: !p || ro, run: () => nav().action('original') },
    { label: '插件编辑模式', icon: 'plug', on: s.plugins, note: s.plugins ? '已开启' : '', disabled: !p, run: () => nav().togglePlugins() }, '-',
    { label: '备份模组', icon: 'box', disabled: !p || ro, run: () => nav().action('backup') },
    { label: '发布到创意工坊', icon: 'upload', disabled: !p || ro, run: () => nav().action('publish') }, '-',
    { label: '自动保存', icon: 'save', on: s.autoSave, note: s.autoSave ? '开' : '关', run: () => nav().setAutoSave(!s.autoSave) },
    { label: '显示编号', icon: 'code', on: window.StudentAgeRecordLabels?.visible, note: window.StudentAgeRecordLabels?.visible ? '开' : '关', run: () => window.StudentAgeRecordLabels.setVisible(!window.StudentAgeRecordLabels.visible) },
    { label: '外观', icon: theme() === 'day' ? 'sun' : 'moon', note: ({ night: '夜', day: '昼', auto: '跟随系统' })[theme()] || '', run: () => window.STUDIO_SET_THEME({ night: 'day', day: 'auto', auto: 'night' }[theme()] || 'night') },
  ], { cls: 'desk-tools' });
}

/* ── ⌘K ── 一个入口找页面、记录和操作 */
const TABLE_PAGE = { EvtCfg: 'story', StoryOutlineCfg: 'outline', PersonCfg: 'persons', ItemCfg: 'items', BookCfg: 'items', ShopCfg: 'shops', IntentCfg: 'goals', PhoneMsgCfg: 'messages', KZoneContentCfg: 'posts', KZoneProfileCfg: 'profiles', InteractCfg: 'idle-chats', EndingOptionCfg: 'endings', JobUnlockCfg: 'jobs', BgCfg: 'backgrounds', CGCfg: 'cgs', AudioCfg: 'audio', KZoneAvatarCfg: 'avatars' };
const pageOfTable = t => TABLE_PAGE[t] || info.features.find(f => f.primaryTable === t)?.id || info.features.find(f => (f.tables || []).includes(t))?.id;
function remember(item) { const list = state.get('recent', []).filter(r => r.k !== item.k); state.set('recent', [item, ...list].slice(0, 24)); }
/* 最近编辑的内容。已删除的不再列出；索引每类最多列 3000 条，超出时无法判断，照常保留 */
function recent(pid, count) {
  const list = state.get('recent', []).filter(r => r.p === pid); if (recordsFor !== pid || !records) return list.slice(0, count);
  const have = new Set(records.map(r => r[0] + ':' + r[1])), patch = window.Desk.Work.of(pid).patch();
  return list.filter(r => r.at > recordsAt || (info.counts[r.table] || 0) > 3000 || (have.has(r.table + ':' + r.id) || patch[r.table]?.set?.[r.id]) && !patch[r.table]?.remove?.includes(r.id)).slice(0, count);
}
/* 打开一句对话：属于事件的进那个事件，事件外的直接上舞台，原版的只能看 */
async function openTalk(table, id) {
  const from = now?.page, project = window.STUDIO_CURRENT_PROJECT?.(), own = (await api('bench-owner?' + new URLSearchParams({ projectId: project, table, id }))).owner;
  if (!own?.mine) return window.Desk.readTalk(project, own?.id || id, own?.title);
  return nav().openStory(async () => { if (await window.STUDIO_OPEN_TALK(table, Number(id), { from }) === false) throw Error('该对话已不存在。'); });
}
/* 没有自己一页的小表：在所属的内容里修改。[所属的表, 编号除以几] */
const WITHIN = { PersonGrowCfg: ['PersonCfg', 1], ModFaceCfg: ['PersonCfg', 1000], KZoneCommentCfg: ['KZoneContentCfg', 100], ActionEvtCfg: ['ActionCfg', 1], NewsCommentCfg: ['NewsCfg', 100] };
async function openRecord(table, id, name) {
  if (table === 'KZoneMessageBoardCfg') { const s = new window.Desk.Store(window.STUDIO_PROJECTS().find(p => p.id === window.STUDIO_CURRENT_PROJECT())); await s.load([table]); const host = s.get(table, String(id))?.roles?.[1]; if (!host) return window.Desk.toast('未找到这条内容，它可能已被删除。', 'note'); table = 'KZoneProfileCfg'; id = host; }   // 留言写在主人的空间里，编号不含主人
  if (WITHIN[table]) { const [home, n] = WITHIN[table]; table = home; id = Math.floor(Number(id) / n); }
  if (table === 'TalkCfg' || table === 'OptionCfg') return openTalk(table, id);
  const page = pageOfTable(table); if (!page) return;
  remember({ k: table + ':' + id, p: window.STUDIO_CURRENT_PROJECT?.(), table, id: String(id), name, page, at: Date.now() });
  if (table === 'EvtCfg') return nav().openPage('story', async () => { const ok = await window.STUDIO_ENTER_EVENT(Number(id)); if (ok !== false) await window.STUDIO_SHOW_STAGE(); });
  return nav().openPage(page, async () => { if (await window.STUDIO_WORKSHOP_NAV.select?.(table, String(id)) === false) window.Desk.toast('未找到这条内容，它可能已被删除。', 'note'); });
}
/* 功能目录里的名称和说明，按旧版的叫法也搜得到 */
const called = id => { const f = info.features.find(f => f.id === id); return f ? f.label + ' ' + (f.description || '') : ''; };
function commands() {
  const s = now, ro = s.readOnly;
  return [
    ...(ro ? [] : [['新建事件', 'story', 'plus', () => nav().openPage('story', () => window.STUDIO_CREATE_EVENT({}))]]),
    ['保存模组', '', 'save', () => nav().saveAll().catch(fail)], ['手动备份', '', 'box', () => nav().action('backup')], ['发布到创意工坊', '', 'upload', () => nav().action('publish')], ['新建模组', '', 'plus', () => nav().action('create')], ['创建模组副本', '', 'copy', () => nav().action('copy')],
    ['工坊设置', '', 'gear', () => window.STUDIO_OPEN_SETTINGS?.()], ['本页引导', '', 'help', () => guide('start')], ['操作说明', '帮助 快捷键', 'info', () => guide('index')], ['AI 助手', '智能 生成 Codex Claude', 'spark', ai], ['切换夜与昼', '外观 主题 深色 浅色', 'moon', () => window.STUDIO_SET_THEME(document.documentElement.dataset.theme === 'day' ? 'night' : 'day')], ['显示或隐藏编号', 'ID', 'code', () => window.StudentAgeRecordLabels.setVisible(!window.StudentAgeRecordLabels.visible)],
    ...extra.map(b => [b.title || b.getAttribute('aria-label'), '', b.dataset.icon || 'code', () => b.click()]),
    ['合并模组', '', 'merge', () => window.STUDIO_MERGE_MODS()], ['重新读取模组列表', '刷新', 'refresh', () => nav().action('refresh')], ...(ro ? [] : [['修改原版资源', '原版资源修改 覆盖 返回模组编辑', 'edit', () => nav().action('original')], ['插件编辑模式', 'UP 补丁 视频 插件关卡 校园小游戏', 'plug', () => nav().togglePlugins()]]), ['背景音乐', '播放器 播放列表', 'music', () => window.STUDIO_MUSIC_TOGGLE?.()],
    ['导出全部剧情', 'TXT 文本 台词', 'download', () => nav().openPage('story', () => window.STUDIO_DOC.exportAllStories(Object.keys(window.STUDIO_DOC.S.doc.events).map(Number)))],
    ...(window.STUDIO_SETTING_GROUPS || []).map(([id, label, icon, words]) => ['设置：' + label, words, icon, () => window.STUDIO_OPEN_SETTINGS(id)]),
  ].map(([label, words, icon, run]) => ({ kind: '操作', label, words, icon, run }));
}
/* 直接在顶栏里打字，结果从搜索框下面垂下来。焦点始终留在搜索框里，点到别处、按 Esc 或再按一次快捷键就收起 */
let drop = null;
function find() { const q = $('#desk-q', bar); if (drop) return drop.end(); if (q && !q.disabled) q.focus({ preventScroll: true }); }
function dropDown(input) {
  if (drop || !now?.project) return; window.Desk.closePop();
  const d = document.createElement('div'), box = input.closest('.desk-find'); d.id = 'desk-drop'; d.className = 'desk-pop desk-drop';
  d.innerHTML = `<div class="desk-find-list" role="listbox" aria-label="搜索结果"></div><footer><span class="desk-key"><kbd>↑</kbd><kbd>↓</kbd>选择</span><span class="desk-key"><kbd>回车</kbd>打开</span><span class="sp"></span><span class="desk-key"><kbd>Esc</kbd>关闭</span></footer>`;
  const list = d.querySelector('.desk-find-list'); let shown = [], more = 0, at = 0;
  const pid = window.STUDIO_CURRENT_PROJECT?.(), pages = Object.keys(Map_.pages).filter(usable).map(id => ({ kind: '页面', label: Map_.label(id), note: Map_.sectionOf(id)?.label, words: Map_.pages[id].words + ' ' + called(id), icon: Map_.sectionOf(id)?.icon, run: () => nav().openPage(id) })).concat(Object.entries(Map_.alias).filter(([id, a]) => a[2] && usable(a[0])).map(([id, a]) => ({ kind: '页面', label: a[2], note: Map_.sectionOf(id)?.label + ' · ' + Map_.label(a[0]), words: called(id), icon: Map_.sectionOf(id)?.icon, run: () => nav().openPage(id) }))), ops = commands();
  const rec = r => ({ kind: '内容', label: r[2] || '未命名', note: Map_.label(pageOfTable(r[0]) || '') + '　' + r[1], id: r[1], words: r[1], icon: Map_.sectionOf(pageOfTable(r[0]) || 'home')?.icon, run: () => openRecord(r[0], r[1], r[2]) });
  // 还没保存的内容也搜得到：新建的加进来，改过名的用新名字，删掉的不再列出
  const patch = window.Desk.Work.of(pid).patch(), names = r => window.Desk.nameOf?.(r) || '', live = new Map((recordsFor === pid && records || []).map(r => [r[0] + ':' + r[1], r]));
  for (const [t, c] of Object.entries(patch)) { for (const [id, r] of Object.entries(c.set)) { const k = t + ':' + id, name = names(r); if (live.has(k) || name) live.set(k, [t, id, name || live.get(k)?.[2]]); } for (const id of c.remove) live.delete(t + ':' + id); }
  const all = [...live.values()].filter(r => pageOfTable(r[0])).map(rec);
  const score = (x, q) => x.label === q || x.id === q ? 0 : x.label.startsWith(q) ? 1 : x.label.includes(q) ? 2 : 3;
  function run(q) {
    more = 0; if (!q) { const last = recent(pid, 6).map(r => ({ ...rec([r.table, r.id, live.get(r.table + ':' + r.id)?.[2] || r.name]), kind: '最近打开' })); shown = [...last, ...pages.slice(0, 40)]; }
    else { const hit = set => set.filter(x => matches(q, x.label, x.words || '')).sort((a, b) => score(a, q) - score(b, q)); const found = hit(all); more = Math.max(0, found.length - 60); const least = set => Math.min(9, ...set.slice(0, 1).map(x => score(x, q)));
      // 名称对得上的一组排在前面，只靠别名对上的排后
      shown = [hit(pages).slice(0, 8), found.slice(0, 60), hit(ops).slice(0, 8)].sort((a, b) => least(a) - least(b)).flat(); const best = shown.findIndex(x => score(x, q) === 0); if (best > 0) shown.unshift(...shown.splice(best, 1)); }
    at = 0; draw();
  }
  function draw() { let kind = ''; morph(list, shown.map((x, i) => `${x.kind !== kind ? `<div class="desk-menu-head">${kind = x.kind}</div>` : ''}<button role="option" data-i="${i}" class="${i === at ? 'on' : ''}" aria-selected="${i === at}">${ico(x.icon || 'next')}<span>${esc(x.label)}</span><small>${esc(x.note || '')}</small></button>`).join('') + (more ? `<p class="note">另有 ${more} 项匹配，可补充关键词缩小范围。</p>` : '') || '<div class="empty"><p>未找到匹配项，可更换关键词或输入编号。</p></div>'); list.querySelector('.on')?.scrollIntoView({ block: 'nearest' }); }
  const off = [], hear = (n, e, f, o) => { n.addEventListener(e, f, o); off.push(() => n.removeEventListener(e, f, o)); }, place = () => { const r = box.getBoundingClientRect(), w = Math.min(Math.max(r.width, 620), innerWidth - 32); d.style.width = w + 'px'; d.style.left = Math.round(Math.max(16, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 16))) + 'px'; d.style.top = Math.round(r.bottom + 7) + 'px'; };
  const end = () => { if (!drop) return; drop = null; off.forEach(f => f()); box.removeAttribute('data-live-open'); input.removeAttribute('aria-expanded'); input.value = ''; if (document.activeElement === input) input.blur(); d.classList.add('out'); setTimeout(() => d.remove(), window.Desk.calm() ? 0 : 110); }, go = i => { const x = shown[i]; if (!x) return; end(); Promise.resolve(x.run()).catch(fail); };
  hear(input, 'input', e => { if (!e.isComposing) run(input.value.trim()); }); hear(input, 'compositionend', () => run(input.value.trim()));
  hear(input, 'keydown', e => { if (!(e.metaKey || e.ctrlKey)) e.stopPropagation(); if (e.isComposing) return; if (e.key === 'Escape') { e.preventDefault(); return end(); } if (e.key === 'Tab') return end(); if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at = Math.max(0, Math.min(shown.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1))); draw(); } else if (e.key === 'Enter') { e.preventDefault(); go(at); } });
  list.onclick = e => { const b = e.target.closest('[data-i]'); if (b) go(+b.dataset.i); }; list.onpointermove = e => { const b = e.target.closest('[data-i]'); if (b && +b.dataset.i !== at) { at = +b.dataset.i; list.querySelector('.on')?.classList.remove('on'); b.classList.add('on'); } };
  // 在结果里按下鼠标不抢走焦点；点到搜索框与结果以外的地方就收起
  hear(d, 'pointerdown', e => e.preventDefault()); hear(d, 'mousedown', e => e.preventDefault()); hear(window, 'pointerdown', e => { if (!d.contains(e.target) && !box.contains(e.target)) end(); }, true); hear(input, 'blur', () => setTimeout(() => { if (drop && document.hasFocus() && document.activeElement !== input) end(); })); hear(window, 'resize', place);
  drop = { end }; document.body.append(d); place(); box.dataset.liveOpen = ''; input.setAttribute('aria-expanded', 'true'); window.DeskSound?.play('drop'); run(input.value.trim());
}
bar.addEventListener('focusin', e => { if (e.target.id === 'desk-q') dropDown(e.target); }); bar.addEventListener('pointerdown', e => { if (e.target.id === 'desk-q' && !drop) dropDown(e.target); });

/* ── 进入分区 ── 回到上次在这个分区看的那一页 */
function enter(id) { const s = Map_.sections.find(s => s.id === id); if (!s || !now?.project) return; const last = state.get('last:' + id), page = s.pages.includes(last) && usable(last) ? last : s.pages.find(usable); nav().openPage(page); }

bar.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b || b.disabled) return;
  if (b.dataset.own) nav().openProject(b.dataset.own); else if (b.dataset.go) nav().openPage(b.dataset.go); else if (b.dataset.nav) nav().action(b.dataset.nav);
  else if (b.dataset.do === 'mods') mods(); else if (b.dataset.do === 'ai') ai(); else if (b.dataset.do === 'guide') menu(b, [{ label: '本页引导', icon: 'help', run: () => guide('start') }, { label: '操作说明', icon: 'info', run: () => guide('index') }]); else if (b.dataset.do === 'tools') tools(b);
});
hints.addEventListener('click', e => { const b = e.target.closest('[data-do]'); if (b?.dataset.do === 'music') window.STUDIO_MUSIC_TOGGLE?.(); else if (b?.dataset.do === 'work') window.STUDIO_CACHE_DETAILS?.(b); else if (b?.dataset.do === 'changes') window.Desk.save.show(b); });
window.addEventListener('desk-music', e => { music = e.detail; if (now) paintHints(); });
window.addEventListener('desk-work', e => { work = e.detail; if (now) paintHints(); });
rail.addEventListener('click', e => { const b = e.target.closest('[data-section]'); if (b && !b.disabled) enter(b.dataset.section); });
tabs.addEventListener('click', e => { const b = e.target.closest('button[data-page]'); if (b) nav().openPage(b.dataset.page); });
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k' && !document.querySelector('dialog[open]')) { e.preventDefault(); e.stopPropagation(); find(); } }, true);
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'j' && now?.project && !document.querySelector('dialog[open]')) { e.preventDefault(); e.stopPropagation(); window.Desk.need('ai').then(() => window.DeskAI.key()).catch(fail); } else if (e.code === 'Space' && e.shiftKey && (e.ctrlKey || e.metaKey) && !window.DeskVoice && now?.project) { e.preventDefault(); if (!e.repeat) window.Desk.need('ai').then(() => window.DeskVoice.begin(true)).catch(fail); } }, true);
window.addEventListener('studio-nav-change', e => {
  const before = now; now = e.detail; paint();
  if (now.page && (now.page !== before?.page || now.view !== before?.view)) { const s = Map_.sectionOf(now.page); if (s) state.set('last:' + s.id, Map_.resolve(now.page)); paintHints(); window.dispatchEvent(new CustomEvent('desk-page', { detail: { page: Map_.resolve(now.page), view: now.view } })); }
  if (now.project?.id !== before?.project?.id || before?.dirty && !now.dirty) refreshIndex();
});
window.addEventListener('studio-theme-change', () => { if (now) paint(); else setWorld('hall'); });
window.addEventListener('studio-startup-complete', () => { setTimeout(() => window.Desk.need('guide').catch(() => {}), 1500); if (window.Desk.state.get('ai-open', false)) window.Desk.need('ai').catch(() => {}); refreshIndex(); if (now) paint(); });

/* 换分区、换模组时，旧的一页淡去、新的一页淡入（desk-host.js），场景跟着慢慢换掉。碎片动画只用在弹窗上 */
const Fx = () => window.DeskFx;
window.DeskShell = { camera, enter, find, tools, mods, openRecord, remember, recent, pageOfTable, countOf, refreshIndex, hints(page, list) { pageHints.set(page, list || []); if (now) paintHints(); }, get now() { return now; }, get records() { return recordsFor === window.STUDIO_CURRENT_PROJECT?.() ? records : null; }, get counts() { return info.counts; }, get features() { return info.features; } };
window.addEventListener('desk-saved-all', () => Fx()?.burst(bar.querySelector('.desk-save')));
})();
