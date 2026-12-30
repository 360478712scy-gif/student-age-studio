/* 页面宿主：管“现在开着哪一页”，把保存、撤销、历史、JSON 编辑接到那一页上。
   每一页都由 D.page 注册，代码包用到时才读。 */
(() => {
'use strict';
const D = window.Desk, { api, fail, esc, ico } = D;
const host = document.createElement('section'); host.id = 'workshop'; host.hidden = true; document.body.append(host);
const W = { project: null, info: null, feature: null, page: null, node: null, key: '', state: {}, busy: false, opening: false, revision: null, front: false };   // front：页面在前，舞台在后
const clean = v => String(v || '').startsWith('/api/') ? v : v;
const legacyApi = (path, data) => api(clean(path), data);
const status = (text, error) => { if (error && text) window.STUDIO_NOTIFY?.(text, true); };
const projects = () => (window.STUDIO_PROJECTS?.() || []).filter(p => p && /^(local|workshop):/.test(String(p.id)));
const available = id => projects().find(p => String(p.id) === String(id));
const readOnly = () => !!W.state.readOnly || !!(W.project?.readOnly || W.project?.readonly);
const changed = () => window.STUDIO_NAV?.changed();
const features = () => (W.info?.features || []).filter(f => f.native !== false);

function context() {
  return { project: W.project, info: W.info, api: legacyApi, token: window.STUDIO_TOKEN, status, home: () => window.STUDIO_NAV.openPage('home'), onState(v) { W.state = v; if (v.revision) W.revision = v.revision; changed(); }, async onSaved() { if (W.info) W.info.revision = W.revision; window.STUDIO_DEFER_PROJECT_REFRESH?.(); } };
}
/* 看过的页面整页留着：回来时原样露出，数据变过再就地更新，选中的条目、滚动、展开的内容都不重来。
   最多留 8 页，更早的只记住看到哪儿；换模组时全部放掉。places 记每一页离开时的位置 */
const kept = new Map(), places = new Map(), KEEP = 8, spot = id => W.project?.id + '|' + id;
const release = page => { try { page?.destroy?.(); } catch (e) { console.error(e); } }, clear = () => { for (const r of kept.values()) release(r.page); kept.clear(); };
/* seen 是眼前显示着的那一页；W 里的可能是正在后面准备的下一页 */
let seen = null; const veil = Object.assign(document.createElement('div'), { className: 'page-veil' }), now = () => ({ page: W.page, node: W.node, key: W.key, state: W.state, feature: W.feature });
function leave(r = seen) { if (r?.page && r.node?.isConnected && W.front) try { places.set(r.key, { nav: r.page.navigation?.capture?.(), roll: D.roll.recall(r.node) }); } catch (e) { console.error(e); } }
function settle() { const p = places.get(W.key); if (!p) return; try { if (p.nav) W.page.navigation?.restore?.(p.nav); D.roll.put(W.node, p.roll, true); } catch (e) { console.error(e); } }
function putAway(r, keep = true, gentle = false) {
  if (!r?.page) return; leave(r); const stay = keep && r.page.sleep, end = () => { r.node.classList.remove('going'); r.node.remove(); if (!stay) release(r.page); }; if (gentle) { r.node.classList.add('going'); r.node.fading = setTimeout(end, 210); } else end(); if (!stay) return;
  r.page.sleep(true); kept.set(r.key, r); if (kept.size > KEEP) { const [k, old] = kept.entries().next().value; kept.delete(k); release(old.page); }
}
function unmount() { if (W.page) window.Desk.commit(); putAway(seen, false); if (W.node !== seen?.node) release(W.page); seen = null; Object.assign(W, { page: null, node: null, key: '', state: {} }); host.replaceChildren(); }
async function readInfo(project) { const info = await api('workshop?projectId=' + encodeURIComponent(project.id)); W.project = info.project || project; W.info = info; W.revision = info.revision; if (info.warnings?.length) window.STUDIO_TOAST?.(info.warnings.slice(0, 3).join('\n'), 'note'); return info; }
/* 打开一页。同一页重复打开时原样留着，不重新读 */
let sequence = 0, opened = false;
/* 新的一页先在后面备好，原来的留在眼前，备好了再换上，中间不会空一下。读了 .4 秒还没好时先换过去显示等待 */
async function mount(id, options = {}) {
  const mine = ++sequence; W.busy = true; changed();
  try {
    let def = D.pageDef(id); const pack = window.DeskMap.packOf(id); if (!def && pack) { await D.need(pack); def = D.pageDef(id); } if (mine !== sequence) return;
    if (!def) throw Error('页面尚未就绪：' + window.DeskMap.label(id));
    await window.STUDIO_IDS?.ensure(W.project.id); if (mine !== sequence) return;
    if (W.node && W.node !== seen?.node) { release(W.page); W.node.remove(); }   // 上一次要去的页还没露面，不用了
    if (seen && !seen.key.startsWith(W.project.id + '|')) { putAway(seen, false); seen = null; clear(); }
    const key = spot(id), old = seen, same = old?.key === key, had = same ? old : kept.get(key), still = () => document.body.dataset.passing === 'out' || D.calm() || document.hidden || W.front && seen?.node === node, go = async f => { if (document.body.dataset.passing === 'out') return f(); if (still()) return D.swap(f); gentle = true; if (!W.front) { document.body.dataset.linger = '1'; setTimeout(() => { delete document.body.dataset.linger; }, 230); } return f(); }; let gentle = false; kept.delete(key); if (!W.front) seen?.node.classList.add('coming'); clearTimeout(hiding); hiding = 0; host.hidden = false;   // 从舞台过来时先在后面排好版，换上的那一刻才露面
    const node = had?.node || document.createElement('div'); if (!had) node.className = 'page page-' + id;
    const reveal = () => { if (mine !== sequence) return; clearTimeout(node.fading); if (seen && seen.node !== node) putAway(seen, true, gentle); node.classList.remove('coming', 'going'); if (gentle && (!W.front || seen?.node !== node)) { node.classList.add('fresh'); setTimeout(() => node.classList.remove('fresh'), 230); } veil.remove(); if (!node.isConnected) host.append(node); host.dataset.page = id; seen = { ...now(), node }; const was = W.front; W.front = true; if (was) requestAnimationFrame(() => window.STUDIO_NAV?.refresh()); else window.STUDIO_NAV?.refresh(); };   // 换页时顶栏晚一帧更新，不和新页面挤在一起
    if (seen && !same) { if (seen.node.contains(document.activeElement)) document.activeElement.blur(); host.append(veil); } W.feature = id; W.key = key; W.node = node;
    if (had) { W.page = had.page; W.state = had.state; const wake = gently => { if (options.tab) W.page.page?.showTab?.(options.tab); const done = W.page.sleep?.(false, gently), seat = () => D.roll.put(node, places.get(key)?.roll); return done?.then ? done.then(seat) : seat(); };
      if (!still()) { clearTimeout(node.fading); node.classList.remove('going', 'fresh'); node.classList.add('coming'); if (!node.isConnected || !same) host.append(node); await wake(true); if (mine !== sequence) return; await new Promise(done => { const late = setTimeout(done, 60); requestAnimationFrame(() => { clearTimeout(late); done(); }); }); if (mine !== sequence) return; await go(reveal); }
      else await go(() => { reveal(); wake(); });
      if (id === 'story') lend(); return; }
    node.classList.add('coming'); host.append(node); W.state = {}; W.page = def.create ? def.create(node, context()) : D.createPage(def, node, context());
    if (options.tab && W.page.page?.def0?.tabs.some(t => t.id === options.tab)) W.page.page.ui.tab = options.tab;
    const slow = setTimeout(() => go(reveal), 400);
    try { await W.page.load(); } catch (e) { clearTimeout(slow); if (mine === sequence && old && seen === old) { release(W.page); node.remove(); Object.assign(W, old); veil.remove(); if (!W.front) host.hidden = true; } throw e; }
    clearTimeout(slow); if (mine !== sequence) return; const ready = () => { reveal(); if (!Object.keys(options).length) settle(); }; seen?.node === node ? ready() : await go(ready); if (id === 'story') lend();
  } finally { if (mine === sequence) { W.busy = false; changed(); } }
}
/* 从别处切过来：先确认剧情页没有没存的东西 */
async function open(id = 'home', options = {}) {
  if (W.opening) return; W.opening = opened = true;
  try {
    if (!W.front) { if (id !== 'story' && !window.STUDIO_BOOTSTRAPPING && window.STUDIO_BEFORE_WORKSHOP && !await window.STUDIO_BEFORE_WORKSHOP()) return false; window.STUDIO_PAUSE_PREVIEW?.(); }
    else if (!await guard()) return false;
    const now = window.STUDIO_CURRENT_PROJECT?.(), project = available(typeof now === 'object' ? now?.id : now); if (!project) { fail(Error('请先选择一个模组。')); return false; }
    const info = await readInfo(project); if (info.project && !available(info.project.id)) throw Error('模组已切换，请重新打开。'); await D.save.begin(project.id); await mount(id, options); return true;
  } finally { W.opening = false; changed(); }
}
async function openFeature(id, options = {}) {
  if (window.DeskMap.tabOf(id)) options = { tab: window.DeskMap.tabOf(id), ...options }; id = window.DeskMap.resolve(id); if (id === 'story' && W.feature === 'story' && W.page && W.project?.id === window.STUDIO_CURRENT_PROJECT?.()) { const P = W.page.page, now = String(window.STUDIO_DOC.S.event); if (P?.s && !W.front) { if (P.s.doc.events?.[now]) P.id = now; P.scrollTo = true; if (P.asleep) P.asleep.stale = true; } await mount(id); P?.def0.shown?.(P); changed(); return true; }
  if (!W.front || W.project?.id !== window.STUDIO_CURRENT_PROJECT?.()) return open(id, options);
  if (W.feature === id && W.page && options.tab && W.page.page?.showTab) { W.page.page.showTab(options.tab); return true; } if (W.feature === id && W.page && !Object.keys(options).length) return true; if (!await guard()) return false; await mount(id, options); return true;
}
/* gentle：剧本在这一页上面淡入，这一页留到淡完再收走 */
let hiding = 0;
function hide({ gentle = false } = {}) {
  W.page?.pause?.(); lend(); if (!W.front) return; leave(); const r = seen; r?.page.sleep?.(true); W.front = false; clearTimeout(hiding); hiding = 0;
  if (gentle && r?.node) { r.node.classList.add('going'); hiding = setTimeout(() => { hiding = 0; host.hidden = true; r.node.classList.remove('going'); }, 225); } else host.hidden = true;
  window.STUDIO_NAV?.refresh(); dispatchEvent(new Event('studio-stage-shown'));
}
/* 模组列表已空：页面全部放掉，回到没有模组时的样子 */
function vacate() { unmount(); clear(); places.clear(); clearTimeout(hiding); hiding = 0; Object.assign(W, { project: null, info: null, feature: null, revision: null, front: false }); host.hidden = true; changed(); }
/* 人物、背景等几张表，剧情和其他页面用的是同一份：进出剧情时对齐一次 */
const lend = () => D.save.link();

/* ── 存与离开 ── 换页面不用保存：修改都在 D.save 那一份里 */
const dirty = () => D.save.dirty(),flush = () => D.save.run({ quiet: true }),discard = () => D.save.drop();
async function guard() { while (W.busy) await new Promise(r => setTimeout(r, 30)); document.activeElement?.blur?.(); return true; }
window.STUDIO_HAS_UNSAVED_CHANGES = dirty;
/* 退回一步：当前显示的是舞台就退剧情，否则退这一页 */
const step = back => !W.front ? window.STUDIO_DOC[back ? 'undo' : 'redo']() : W.page?.[back ? 'undo' : 'redo']?.();

async function action(name) {
  if (name === 'save') return window.STUDIO_NAV.action('save'); if (name === 'undo' || name === 'redo') return window.STUDIO_NAV.action(name); if (name === 'delete') return W.page?.remove?.();
  if (name === 'home') return openFeature('home'); if (name === 'story') return openFeature('story'); return openFeature(name);
}
/* 插件编辑模式：模组依赖 UP 插件时才有的那些功能 */
async function togglePlugins() {
  if (!await window.STUDIO_NAV.prepareLeave({ project: true, must: true })) return; const id = window.STUDIO_CURRENT_PROJECT?.(); if (!id) return; const project = available(id), data = await api('plugins?projectId=' + encodeURIComponent(id));
  if (!data.editing && !await window.StudentAgePluginMode.prerequisites(data, legacyApi, project)) return; await api('plugins', { projectId: id, editing: !data.editing });
  if (W.front) { await readInfo(project); const at = W.feature; unmount(); clear(); await mount(at); } else await window.STUDIO_REFRESH_CURRENT_PROJECT?.(true); changed();
}
/* 重新读取这一页。原来的内容留到新的读完，再就地换上 */
async function reload() { clear(); if (!W.front || !W.page) return; await readInfo(available(W.project.id) || W.project); await W.page.load(); }

/* ── 快捷键 ── */
document.addEventListener('keydown', e => {
  if (!W.front || e.target.closest('#json-editor') || document.querySelector('dialog[open]')) return; const command = e.metaKey || e.ctrlKey, key = e.key.toLowerCase(), typing = !!e.target.closest('input,textarea,select,[contenteditable]') && !window.Desk.unused(e.target); let want = null;
  if (command && key === 's') want = 'save'; else if (command && key === 'z' && !typing) want = e.shiftKey ? 'redo' : 'undo'; else if (command && key === 'y' && !typing) want = 'redo'; else if (command && key === 'f') { e.preventDefault(); e.stopImmediatePropagation(); W.page?.focusSearch?.(); return; }
  else if (['delete', 'backspace'].includes(key) && e.target.closest('.li') && W.feature !== 'story') want = 'delete'; if (!want) return; e.preventDefault(); e.stopImmediatePropagation(); Promise.resolve(action(want)).catch(fail);
}, true);

window.STUDIO_WORKSHOP_NAV = {
  open, openFeature, hide, vacate, action, togglePlugins, discard, flush, dirty, reload, isOpen: () => W.front, busy: () => W.busy || W.opening || !!W.state.busy, pluginEditing: () => !!W.info?.pluginEditing && W.project?.id === window.STUDIO_CURRENT_PROJECT?.(),
  toolbar: () => ({ dirty: dirty(), readOnly: readOnly(), canUndo: !!W.state.canUndo, canRedo: !!W.state.canRedo }),
  features,
  where: () => ({ mode: W.feature || 'home', feature: W.feature }),
  capture: () => ({ mode: W.feature || 'home', feature: W.feature, table: W.page?.primary?.table || null, selected: W.page?.primary?.id ?? null, special: W.page?.navigation?.capture?.() || null }),
  async restore(v) { const id = window.DeskMap.resolve(v.feature || v.mode || 'home'); if (!W.front || W.project?.id !== window.STUDIO_CURRENT_PROJECT?.()) { if (!await open(id)) throw Error('页面未打开。'); } else if (W.feature !== id) await mount(id); if (v.special) W.page?.navigation?.restore?.(v.special); },
  async select(table, id) { if (W.page?.select) { const P = W.page.page; if (P?.def0?.originals && !P.s?.mine(table, String(id))) await P.def0.originals(P); return W.page.select(table, String(id)); } const nav = W.page?.navigation; if (!nav) return false; const v = nav.capture?.() || {}; if (table === 'PhoneMsgCfg') v.root = String(id); v.selected = String(id); v.source = 'local'; if (v.editor) v.editor = { ...v.editor, table, id: String(id) }; nav.restore?.(v); return true; },
  jsonRead: (name, disk) => !W.front ? null : W.page?.jsonRead?.(name, disk) ?? null, jsonWrite: (name, rows) => !W.front ? false : W.page?.jsonWrite?.(name, rows) || false, jsonSaved(name, rows, revision) { W.revision = revision; W.page?.jsonSaved?.(name, rows, revision); changed(); },
  assetContext: id => W.project?.id === id ? { revision: W.revision } : null, refreshAssets: reload, async invalidateIds() { unmount(); clear(); places.clear(); W.feature = null; if (W.project) await readInfo(W.project); },
};
window.STUDIO_OPEN_WORKSHOP = () => open();
window.DeskHost = { step, get page() { return W.page?.page || W.page; }, get project() { return W.project; }, get info() { return W.info; }, get feature() { return W.feature; }, get revision() { return W.revision; }, set revision(v) { W.revision = v; }, reload, readInfo };
window.StudentAgeWorkshopTest = { W, open };
const auto = () => { if (window.STUDIO_BOOTSTRAPPING || opened || !window.STUDIO_CURRENT_PROJECT?.()) return; opened = true; open().catch(fail); };
addEventListener('studio-project-ready', auto); addEventListener('studio-project-created', () => { opened = true; open().catch(fail); }); auto();
})();
