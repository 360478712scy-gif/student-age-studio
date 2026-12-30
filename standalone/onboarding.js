/* 启动画面与首次设置。能自动找到的都直接填好，首次只需确认一次；素材在后台继续准备 */
(() => {
'use strict';
const D = window.Desk,{ esc, ico } = D,Dive = window.DeskDive,root = document.getElementById('studio-onboarding'),pause = ms => new Promise(r => setTimeout(r, ms));
const api = async (path, data) => { const r = await fetch('/api/' + path, { method: data === undefined ? 'GET' : 'POST', headers: { 'X-Studio-Token': window.STUDIO_TOKEN, 'Content-Type': 'application/json' }, body: data === undefined ? undefined : JSON.stringify(data) }), v = await window.STUDIO_ANSWER(r); if (!r.ok) throw Error(v.error || '操作未完成。'); return v; };
/* 游戏找不到或配置读不出来时照常进入，本模组的内容仍可编辑；总览里说明情况 */
let trouble = null; window.STUDIO_GAME = { get trouble() { return trouble; }, async retry() { await api('game-prepare', {}); await window.STUDIO_RELOAD(); } };
let first = window.STUDIO_ONBOARDING_COMPLETE !== true,ready = false,L = null,C = null,state = null,working = false,note = '';

/* ── 素材准备 ── 编辑器可用后就放行，其余在角落继续显示进度 */
let running = null, last = null;
const tell = detail => window.dispatchEvent(new CustomEvent('desk-work', { detail }));
function corner(s) { last = s; const issue = s.status === 'error' || !!s.warnings?.length; first_(s, issue); if (s.showProgress !== true || s.status !== 'running' && !issue) return tell(null); tell({ percent: Math.max(0, Math.min(100, Math.floor(Number(s.percent) || 0))), label: issue ? '部分素材读取失败' : '正在准备素材', text: issue ? '查看详情' : s.phase || '' }); }
/* 首次读取原版素材要几分钟：用一张卡片说明在做什么、做到哪里，读完以后自己收起。可以先关掉，左下角仍有进度 */
let box = null, hidden = false;
function first_(s, issue) {
  if (s.showProgress !== true || hidden || root.hidden === false && !root.classList.contains('leaving')) return; const done = s.status !== 'running'; if (done && !box) return;
  if (!box) { box = document.createElement('aside'); box.className = 'work-card'; box.setAttribute('role', 'status'); box.onclick = e => { if (e.target.closest('[data-hide]')) { hidden = true; box.remove(); box = null; } }; document.body.append(box); }
  const at = done ? 100 : Math.max(0, Math.min(99, Math.floor(Number(s.percent) || 0))); D.morph(box, `<header><strong>${done ? issue ? '部分素材未能读取' : '原版素材已就绪' : '正在读取原版素材'}</strong><b class="num">${at}%</b></header><progress max="100" value="${at}"></progress><p>${done ? issue ? '其余内容不受影响。可在“工坊设置 › 素材”中重新读取。' : '以后启动时直接使用。游戏更新时只补充变化的部分。' : '首次使用时读取一次，约需 3 至 5 分钟，以后长期有效。期间可正常编辑，图片会陆续显示。'}</p><button type="button" class="quiet" data-hide>${done ? '关闭' : '收起'}</button>`);
  if (done) { const n = box; box = null; hidden = true; if (!issue) setTimeout(() => { n.classList.add('out'); setTimeout(() => n.remove(), 220); }, 4200); }
}
window.STUDIO_CACHE_DETAILS = at => { const s = last; if (!s) return; const issue = s.status === 'error' || !!s.warnings?.length; D.pop(at, `<div class="work-pop"><h3>${esc(s.phase || '正在准备素材')}</h3><p>${issue ? esc((s.warnings || []).map(x => window.STUDIO_WORDS(x, '部分素材未能读取。')).join('；')) : '可继续编辑，图片将在读取完成后显示。'}</p>${s.abandoned?.length ? `<p>${s.abandoned.length} 项素材多次读取失败，已跳过。</p>` : ''}${issue ? '<button type="button" class="primary" data-retry>重新准备</button>' : ''}</div>`, { width: 320, side: 'top', setup(n, close) { n.onclick = e => { if (e.target.closest('[data-retry]')) { close(); prepare(); } }; } }); };
function prepare() {
  if (running) return running; let go; running = new Promise(r => { go = r; }); const mine = running;
  (async () => { let gap = 60; try { let s = await api('startup-preparation', {}); while (true) { progress(s); corner(s); if (s.editorReady || s.status !== 'running') go(s); if (s.status !== 'running') break; await pause(gap); gap = Math.min(700, gap * 2); s = await api('startup-preparation'); } } catch (e) { const s = { status: 'error', editorReady: true, phase: '素材准备已中断', percent: state?.percent || 0, warnings: [window.STUDIO_TELL(e)], showProgress: state?.showProgress === true }; progress(s); corner(s); go(s); } finally { running = null; dispatchEvent(new Event('studio-originals-read')); } })();
  return mine;
}

/* ── 画面 ── */
const mark = '<div class="startup-brand"><i class="su-m"></i><h1>拾光工坊<b>2.1</b></h1><p>学生时代模组编辑器</p>', splash = () => { root.innerHTML = Dive.html(); root.classList.add('dive'); Dive.restore(); };
function progress(s) { state = s; if (root.classList.contains('dive') && !Dive.flying) Dive.say(s.phase, s.showProgress && s.total ? s.done / s.total * 100 : undefined); }
const line = (key, label, path, found, tip, busy) => `<div class="su-r${found ? ' ok' : ''}"><i${busy && !found ? ' class="spinner"' : ''}>${busy && !found ? '' : ico(found ? 'check' : 'warn')}</i><div><strong>${label}</strong><small title="${esc(path)}">${esc(path || tip)}</small></div><button type="button" data-pick="${key}" ${working ? 'disabled' : ''}>${path ? '更改' : '选择文件夹'}</button></div>`;
function form() {
  root.classList.remove('dive'); const game = L.active?.game || '', mods = L.modsStatus?.path || L.active?.mods || '', scan = L.status === 'running', own = L.modsStatus?.projectCount > 0, theme = window.STUDIO_THEME;
  D.morph(root, `<div class="su"><header>${mark}</div></header><section class="su-w"><h2>初始设置</h2>${line('game', '游戏文件夹', game, !!game, scan ? '正在查找已安装的游戏' : '未找到已安装的游戏', scan)}${!game && !scan && L.managed !== false ? '<div class="su-more"><button type="button" data-scan>重新查找</button><button type="button" class="quiet" data-deep>全盘查找</button></div>' : ''}${line('mods', '模组文件夹', mods, !!mods, '首次新建模组时自动创建')}${line('cache', '缓存位置', C.path || C.suggestedPath || '', !C.error, '用于保存素材缓存')}<div class="su-r"><i>${ico('sun')}</i><div><strong>主题</strong></div><span class="seg">${[['auto', '跟随系统'], ['day', '日间'], ['night', '夜间']].map(([v, l]) => `<button type="button" data-theme-v="${v}" aria-pressed="${theme === v}">${l}</button>`).join('')}</span></div><footer><p role="status">${esc(note || (!game && !scan && own ? '未选择游戏时，原版人物与素材暂不可用。' : '以上设置可在“工坊设置”中更改。'))}</p><button type="button" class="primary" data-start ${(game || own && !scan) && !working ? '' : 'disabled'}>${working ? '<i class="spinner"></i>正在准备' : '开始使用'}</button></footer></section></div>`);
}
const redraw = () => { if (first && !root.hidden) form(); };
async function watch() { while (L.status === 'running') { redraw(); await pause(900); L = await api('game-locations'); } if (!L.active && L.installations?.length) L = await choose('game', L.installations[0].game); redraw(); }
async function choose(key, path) { if (key === 'game') { await api('game-select', { game: path }); return api('game-locations'); } if (key === 'mods') { const s = await api('mods-select', { mods: path }); if (s.selectedProjectId) localStorage.setItem('studentAgeStudio.project', s.selectedProjectId); return api('game-locations'); } C = await api('cache-settings', { path }); return L; }
async function act(fn) { if (working) return; working = true; note = ''; redraw(); try { await fn(); } catch (e) { note = window.STUDIO_TELL(e); } finally { working = false; redraw(); } }
root.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b || b.disabled) return; const s = b.dataset;
  if (s.themeV) { window.STUDIO_SET_THEME(s.themeV).catch(() => {}); return redraw(); } if ('retry' in s) return boot();
  if ('scan' in s || 'deep' in s) return api('game-scan', { deep: 'deep' in s }).then(async () => { L = await api('game-locations'); return watch(); }).catch(x => { note = window.STUDIO_TELL(x); redraw(); });
  if (s.pick) return act(async () => { const now = { game: L.active?.game, mods: L.modsStatus?.path, cache: C.path || C.suggestedPath }[s.pick], v = await window.STUDIO_PICK_FOLDER(s.pick, now || ''); if (v && v !== now) L = await choose(s.pick, v); });
  if ('start' in s) act(async () => { await settle(); await prepare(); await api('display-settings', { onboardingComplete: true }); window.STUDIO_ONBOARDING_COMPLETE = true; first = false; splash(); await reveal(); });
});
/* 缓存位置没设过时直接使用建议的位置；游戏配置没读过时先读一遍 */
async function settle() { if (C.required) { C = await api('cache-settings', { path: C.path || C.suggestedPath }); if (C.required) throw Error(C.error || '缓存位置不可用，请选择其他文件夹。'); } if (!L.active) trouble = { kind: 'missing' }; else if (L.needsPreparation) { progress({ phase: '正在读取游戏配置' }); try { await api('game-prepare', {}); L = await api('game-locations'); } catch (e) { trouble = { kind: 'unread', message: window.STUDIO_TELL(e) }; } } }

/* ── 进入编辑器 ── */
window.STUDIO_VACANT = () => { if (entered) vacant(); };
let entered = false;
async function enter() {
  if (entered) return; let bad = null; try { await window.STUDIO_INITIALIZE(); } catch (e) { bad = e; } entered = true; if (window.STUDIO_CURRENT_PROJECT?.()) return window.STUDIO_OPEN_WORKSHOP(); vacant(bad);
}
/* 没有模组时的画面。编辑中删除了最后一个模组时也显示 */
function vacant(bad = null) {
  if (document.querySelector('#studio-empty-home')) return; const n = document.createElement('section'); n.id = 'studio-empty-home'; n.innerHTML = `<div class="empty">${ico(bad ? 'warn' : 'plus')}<h3>${bad ? '模组读取失败' : '暂无模组'}</h3><p>${esc(bad ? window.STUDIO_TELL(bad) : '新建模组后即可开始编辑。已有模组时，可在“工坊设置”中选择模组文件夹。')}</p><div class="row">${bad ? '<button type="button" class="primary" data-again>重新读取</button>' : `<button type="button" class="primary" data-new>${ico('plus')}新建模组</button>`}<button type="button" data-game-location>工坊设置</button></div></div>`;
  n.onclick = e => { if (e.target.closest('[data-new]')) window.STUDIO_NEW_PROJECT(false); if (e.target.closest('[data-again]')) location.reload(); }; document.body.append(n); window.addEventListener('studio-project-ready', () => n.remove(), { once: true });
}
/* 先起飞，再打开模组；界面在幕后完整画过一遍以后才开门 */
const painted = () => new Promise(r => { const t = setTimeout(r, 900); requestAnimationFrame(() => requestAnimationFrame(() => { clearTimeout(t); r(); })); });
async function reveal() { Dive.ok('mind'); const land = Dive.go(); await enter(); window.STUDIO_BOOTSTRAPPING = false; document.documentElement.removeAttribute('data-booting'); await painted(); Dive.shown(); if (await land) root.hidden = true; else { root.classList.add('leaving'); await pause(D.state.get('motion', true) === false || matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 240); root.hidden = true; } root.classList.remove('leaving', 'dive', 'go'); root.replaceChildren(); delete document.documentElement.dataset.dive; window.STUDIO_NAV?.changed(); window.dispatchEvent(new CustomEvent('studio-startup-complete', { detail: { first } })); if (C?.movedFrom) setTimeout(() => D.toast('缓存已移出模组文件夹，新位置可在“工坊设置”中查看。'), 1600); if (C?.editorInMods) setTimeout(() => D.toast('编辑器位于模组文件夹内，游戏会将其当作模组读取。请将编辑器移至其他文件夹。', 'note'), 2600); }
async function boot() {
  splash(); Dive.start(root);
  try {
    [L, C] = await Promise.all([api('game-locations'), api('cache-settings')]); window.STUDIO_MODS_STATUS = L.modsStatus; ready = true; Dive.ok('voice');
    if (!L.active && L.managed !== false) { if (!L.modsStatus?.projectCount) first = true; if (L.status !== 'running') { await api('game-scan', { deep: false }); L = await api('game-locations'); } if (first) { form(); await watch(); if (L.active && !working) redraw(); return; } progress({ phase: '正在查找游戏' }); await Promise.race([watch(), pause(8000)]); }
    if (first) return form();
    await settle(); await prepare(); await reveal();
  } catch (e) { ready = true; root.classList.remove('dive'); root.innerHTML = mark + `<p class="su-bad" role="alert">${esc(window.STUDIO_TELL(e))}</p><div class="row"><button type="button" class="primary" data-retry>重新启动</button><button type="button" data-game-location>工坊设置</button></div></div>`; }
}
window.STUDIO_CACHE_TASKS = { update() {}, finish() {} };
D.state.ready ? D.state.ready.then(boot, boot) : boot();
})();
