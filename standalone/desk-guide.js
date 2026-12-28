/* 引导：每个页面一份。其余画面压暗，取景框套住要看的地方，牵一根线到说明窗；有小任务的步骤，做完会自动打勾。
   这里只写目标和任务，文字在 desk-guide-text.json。模组里还没有内容时，借一条原版内容当样例，结束后恢复原来的选择 */
(() => {
'use strict';
const D = window.Desk, M = window.DeskMap, { esc, ico, toast, fail, morph } = D;
/* 少数页面（总览、模组信息）不用通用框架，给它们补一个同样形状的壳 */
const page = () => { const P = window.DeskHost?.page; return P && !P.root ? { root: document.querySelector('#workshop'), ui: {}, def: {}, def0: {}, plain: true } : P; }, all = (s, root = document) => [...root.querySelectorAll(s)];
/* 目标的写法：f 是表单里的字段，r 是本页里的一块，g 是整个窗口里的一块 */
const f = (...k) => P => all('.b-main [data-hot]', P.root).filter(n => { const a = n.dataset.hot.split('|').at(-1); return k.some(x => a === x || a.startsWith(x + '.')); });
/* 同样的控件有很多个时只取一个；前一种没有时取后一种 */
const one = (...k) => P => { for (const s of k) { const n = all(s, P.root).find(shown); if (n) return [n]; } return []; };
const r = s => P => all(s, P.root), g = s => () => all(s), any = (...fs) => P => fs.flatMap(x => x(P));
/* 小任务：值和刚进这一步时不同，就算做完 */
const tab = { mark: P => P.ui.tab }, on = s => ({ mark: () => all(s).findIndex(n => n.getAttribute('aria-pressed') === 'true') });
const side = r('.b-side'), tabs = r('.b-tabs button'), list = r('.b-list');

/* [编号, 目标, { tab: 所在页签, set: 进入时要做的准备, mark: 小任务, at: 说明窗放哪边 }] */
const G = {
  home: { next: 'story', steps: [['mod', g('.hub-mod,.hub-act')], ['time', g('.hub-m'), on('.hub-m [data-by]')], ['check', g('.hub-b')], ['rail', g('#desk-rail')], ['find', g('.desk-find')], ['save', g('.desk-save,#studio-save-state')]] },
  story: { next: 'stage', steps: [['tree', list], ['when', r('.ev-when,.ev-kinds'), { ...on('.ev-when button'), set: view('set') }], ['cond', f('condition'), { set: view('set') }], ['rel', r('.ev-rel'), { set: view('set') }], ['script', r('.ev-cast,.ev-script,.b-hd [data-do=ev-write]'), { set: view('set') }], ['views', tabs, { mark: P => P.ui.view || 'set' }]] },
  stage: { next: 'base', stage: true, steps: [['list', g('.dialogue-sidebar')], ['plot', g('#story-plot')], ['write', g('#story-write')], ['scene', g('.stage-frame')], ['line', g('.scene-dialogue')], ['dock', g('.stage-add')], ['panel', g('.preview-column'), on('#story-side-tabs button')], ['polish', g('#event-more')], ['play', g('.stage-play')]] },
  base: { page: 'goals', next: 'persons', title: '通用操作', steps: [['source', r('.b-lh .seg'), { mark: P => P.source() }], ['native', r('.b-native'), { set: native }], ['more', r('.b-hd [data-do=rename-id],.b-hd [data-do=record-menu]')], ['cond', f('demand', 'condition'), { set: native }], ['effect', f('reward'), { set: native }], ['draft', g('.desk-save,#studio-save-state')]] },

  manifest: { steps: [['info', r('.b-main')], ['view', side]] },
  'global-text': { steps: [['find', r('.b-find')], ['edit', any(f('text'), r('.tx-h'))]] },
  advanced: { steps: [['table', list], ['form', r('.b-bd')], ['json', side]] },
  'external-dialogues': { steps: [['tabs', tabs, tab], ['pair', any(f('item'), r('.gf-r'), r('.tb-add')), { tab: 'gift' }], ['chat', f('npc', 'text', 'talkId'), { tab: 'chat' }], ['odds', side, { tab: 'chat' }]] },
  goals: { steps: [['get', f('condition')], ['demand', f('demand', 'finishType')], ['reward', any(f('reward', 'finishTalk'), r('[data-do=gl-next]'))], ['view', side, { mark: P => P.ui.goal || 0 }],
    ['pool', f('before', 'weight'), { set: hunt((x, P) => Number(x.group) > 0 && ![100, 999].includes(Number(x.group)) && Object.values(P.s.all('IntentCfg')).some(y => Number(y.next) === Number(x.group))) }], ['plan', f('renshengguan'), { set: hunt(x => Number(x.group) === 100) }]] },
  outline: { steps: [['list', list], ['card', r('.ol-c'), { mark: P => P.ui.open || '' }], ['order', one('.ol-c .ol-n')], ['write', one('.ol-c .ol-do', '.ol-c .ol-go')], ['state', one('.b-hd [data-do=ol-agree]', '.b-hd [data-do=ol-state]', '.b-hd [data-do=ol-write]', '.b-hd [data-do=record-menu]')], ['whole', side]] },
  switches: { steps: [['list', list], ['auto', f('cond')], ['uses', side]] },
  persons: { next: 'messages', steps: [['parts', r('.b-part button'), { mark: P => P.ui.part || 'info' }], ['social', f('init'), { set: part('info') }], ['grow', r('.b-main .b-bd'), { set: part('grow') }], ['look', r('.b-main .b-bd'), { set: part('wear') }], ['size', r('.b-main .b-bd'), { set: part('size') }], ['love', r('.love-own'), { set: part('love') }], ['view', side]] },
  traits: { steps: [['effect', f('effect')], ['who', r('.b-bd .chips,.b-bd .fd-n')]] },
  states: { steps: [['kind', f('hide', 'desc')], ['time', f('duration', 'effect')], ['flow', side]] },
  attributes: { steps: [['kind', f('tag', 'desc')], ['range', f('min', 'max', 'valueInUI')], ['change', f('consume', 'uiType', 'onlyValueInUI')], ['view', side]] },
  love: { steps: [['tabs', tabs, tab], ['rate', f('favorParms', 'attrParms'), { tab: 'rate' }], ['event', r('.b-bd .chips,.b-bd [data-do=lv-event]'), { tab: 'rate' }], ['odds', side, { tab: 'rate' }], ['gate', r('.gate'), { tab: 'gate' }]] },
  messages: { steps: [['chat', r('.ms')], ['add', r('.ms-n')], ['send', side], ['play', r('.b-hd [data-do=ms-play]'), { mark: P => !!P.ui.play }]] },
  space: { steps: [['post', r('.kz'), { tab: 'post', set: feed(false) }], ['set', side, { tab: 'post', set: feed(false) }], ['play', r('.b-hd [data-do=kz-play]'), { tab: 'post', mark: P => !!P.ui.feed }], ['order', side, { tab: 'post', set: feed(true) }], ['tabs', tabs, { ...tab, tab: 'post', set: feed(false) }], ['home', any(f('desc', 'isVip', 'bgm'), side), { tab: 'profile' }]] },
  news: { steps: [['time', r('.b-bd .nw-t'), { tab: 'news' }], ['text', f('type', 'content'), { tab: 'news' }], ['paper', side, { tab: 'news' }], ['types', r('.gd'), { tab: 'types' }]] },
  items: { steps: [['card', r('.it-top'), { tab: 'item' }], ['use', f('usingEffect', 'effect', 'btn', 'talkId'), { tab: 'item' }], ['shop', r('.b-main [data-key=sr-shop],.b-main [data-key=sr-sell]'), { tab: 'item' }], ['gift', f('value', 'itemTag'), { tab: 'item' }], ['view', side, { tab: 'item' }]] },
  shops: { steps: [['tabs', tabs, tab], ['stock', f('price', 'discountRound', 'time'), { tab: 'store' }], ['group', r('.b-main [data-do=ware-solo],.b-main [data-do=ware-group],.b-main [data-do=ware]'), { tab: 'store' }], ['shelf', side, { tab: 'store' }], ['flea', r('.gd'), { tab: 'flea' }]] },
  crafts: { steps: [['work', f('lv', 'cost', 'unlock', 'demand'), { tab: 'work' }], ['kit', r('.b-bd'), { tab: 'kit' }], ['puzzle', r('.b-bd'), { tab: 'puzzle' }]] },
  actions: { steps: [['place', f('map', 'type', 'funcId')], ['show', f('unlock', 'interactable')], ['card', side]] },
  explorations: { steps: [['node', f('lv', 'need')], ['effect', f('effect', 'effectDesc')], ['cond', f('appearCond', 'unlockCond')], ['tree', side, { mark: P => P.id }]] },
  'friend-requests': { steps: [['ask', f('npc', 'desc', 'txt', 'resultTxt')], ['cost', f('cost', 'effect', 'interactCond')], ['when', f('appearCond', 'weight')], ['note', side]] },
  television: { steps: [['show', f('sub', 'groupName', 'cond')], ['after', f('effect', 'talks')], ['odds', side]] },
  movies: { steps: [['year', any(r('.yr'), f('year', 'prize'))], ['after', f('effects')], ['screen', side, { mark: P => P.ui.movieYear }]] },
  anime: { steps: [['book', f('type', 'level', 'time', 'weight', 'effect'), { tab: 'anime' }], ['odds', side, { tab: 'anime' }], ['con', r('.b-bd'), { tab: 'con' }], ['grow', r('.b-main'), { tab: 'grow' }]] },
  travel: { steps: [['spot', f('star', 'type', 'effect'), { tab: 'spot' }], ['news', f('star', 'desc', 'effect'), { tab: 'news' }], ['level', r('.gd'), { tab: 'level' }]] },
  fishing: { steps: [['fish', f('item', 'weights', 'weight'), { tab: 'fish' }], ['odds', side, { tab: 'fish' }], ['feel', side, { tab: 'feel' }]] },
  plugins: { steps: [['list', r('.vd-l')], ['level', r('.lvs')], ['make', r('[data-do=pg-new]')]] },
  minigames: { steps: [['list', list], ['level', r('.lvs'), { mark: P => JSON.stringify(P.ui.lv || {}) }], ['cost', f('needRelation', 'cost')], ['win', f('effect', 'startTalk', 'winTalk', 'loseTalk')]] },
  negotiation: { steps: [['tabs', tabs, tab], ['foe', f('hp', 'mp', 'skill'), { tab: 'player' }], ['odds', side, { tab: 'player' }], ['mom', any(r('.lvs'), f('difficulty', 'effect1', 'before')), { tab: 'mom' }], ['rule', r('.nd-parts,.nd-wall'), { tab: 'rule' }]] },
  'detective-club': { steps: [['dept', f('attr', 'effect'), { tab: 'dept' }], ['rate', side, { tab: 'dept' }], ['big', f('department', 'cost', 'effect'), { tab: 'big' }], ['daily', r('.b-bd [data-do=cb-ev],.b-bd [data-do=cb-new],.b-bd .chips'), { tab: 'daily' }]] },
  'birthday-party': { steps: [['tabs', tabs, tab], ['paint', any(r('.b-bd>:first-child'), f('tips', 'value')), { tab: 'paint' }], ['odds', side, { tab: 'paint' }], ['match', r('.bp-link'), { tab: 'match' }], ['prize', r('.bp-pod'), { tab: 'prize' }]] },
  expo: { steps: [['site', f('hour', 'points'), { tab: 'site' }], ['evt', f('evt'), { tab: 'site' }], ['view', side, { tab: 'site' }], ['days', r('.gd'), { tab: 'evt' }]] },
  endings: { steps: [['step', f('step')], ['line', r('.ed-line')], ['view', side, { mark: P => [P.ui.seg, !!P.ui.girl].join() }]] },
  jobs: { steps: [['unlock', any(f('unlock', 'cond', 'tips'), r('[data-do=job-way]'))], ['rate', r('.jb-a')], ['star', r('.jb')], ['try', side]] },
  dating: { steps: [['card', r('.dt')], ['need', r('.b-side [data-hot$="|cond"]')], ['after', r('.b-side [data-hot$="|jump"]')], ['view', r('.dt-p')]] },
  memories: { steps: [['photo', r('.mem'), { tab: 'memory' }], ['cond', r('.b-side [data-hot$="|type"],.b-side [data-hot$="|cond"]'), { tab: 'memory' }], ['view', r('.b-bd'), { tab: 'type' }]] },
  images: { steps: [['tabs', tabs, tab], ['add', r('.b-lh .b-add'), { tab: 'bg' }], ['set', f('url', 'audio', 'cloth', 'gaozhongUrl'), { tab: 'bg' }], ['uses', side, { tab: 'bg' }], ['files', r('.b-main'), { tab: 'item' }]] },
  audio: { steps: [['add', r('.b-lh .b-add'), { tab: 'music' }], ['set', f('volumn', 'group'), { tab: 'music' }], ['uses', side, { tab: 'music' }]] },
  videos: { steps: [['add', r('.b-hd [data-do=vd-add]')], ['use', r('.b-bd')]] },
  ai: { title: 'AI 助手', stage: true, steps: [['box', g('#desk-ai textarea')], ['way', g('#desk-ai .ai-way'), on('#desk-ai .ai-way button')], ['write', g('#desk-ai .ai-list')], ['chips', g('#desk-ai .ai-chip')], ['model', g('#desk-ai .ai-pick')], ['mic', g('#desk-ai .ai-in [data-mic]')], ['menu', g('#desk-ai .ai-title')], ['shape', g('#desk-ai .ai-hd')]] },
};
function view(v) { return P => { if (P.ui.view !== v && P.source() === 'mine') { P.ui.view = v; P.draw(); } }; }
function part(v) { return P => { if (P.ui.part !== v) { P.ui.part = v; P.draw(); } }; }
/* 开始或结束企鹅动态的预览 */
function feed(on) { return P => { if (!P.s || P.id === null || (Number(P.ui.feed) === Number(P.id) && !!P.ui.feed) === on) return; P.ui.feed = on ? Number(P.id) : null; P.draw(); }; }
/* 换到符合要求的一条内容，本模组没有时用原版的；都没有时不换，该步骤自动跳过 */
function hunt(test) { return P => { const t = P.def; if (!P.s || P.id !== null && test(P.s.get(t.table, P.id) || {}, P)) return; for (const from of ['mine', 'native']) { const row = P.rowsOf(t, from).find(([, x]) => test(x, P)); if (row) { P.ui.source[t.id] = from; P.select(row[0]); return; } } }; }
/* 换到原版内容，条件和效果都有现成的例子可看 */
function native(P) { const t = P.def; if (P.source() === 'native' && P.id && !P.s.mine(t.table, P.id)) return; const rows = P.rowsOf(t, 'native'), row = rows.find(([, x]) => x.condition?.length && x.reward?.length) || rows[0]; if (!row) return; P.ui.source[t.id] = 'native'; P.select(row[0]); }

let words = null, live = null;
const load = () => words ? Promise.resolve(words) : fetch('/desk-guide-text.json?v=' + encodeURIComponent(window.STUDIO_BUILD || '')).then(x => x.ok ? x.json() : {}).then(v => words = v, () => words = {});
const memo = () => D.state.get('guide', {}), note = v => D.state.set('guide', { ...memo(), ...v }), seen = id => memo().seen?.[id] || 0, passed = (id, n) => { if (seen(id) < n) note({ seen: { ...memo().seen, [id]: n } }); };
const label = id => G[id]?.title || (id === 'stage' ? '剧本' : M.label(id)), onStage = () => !!window.STUDIO_DOC?.S?.doc && window.STUDIO_WORKSHOP_NAV?.isOpen?.() === false && !document.querySelector('#studio-empty-home');
const here = () => onStage() ? 'stage' : window.DeskHost?.feature || 'home', pause = ms => new Promise(x => setTimeout(x, ms));

/* ── 显示 ── */
const shown = n => { const b = n.getBoundingClientRect(); return b.width > 3 && b.height > 3 && !n.closest('[hidden]') && getComputedStyle(n).visibility !== 'hidden'; };
function box(list_) {
  const m = 6; let x = 1e9, y = 1e9, X = -1e9, Y = -1e9; for (const n of list_) { let b = n.getBoundingClientRect(); const s = n.closest('.b-bd,.li-box,.st-b,.editor-scroll'), c = s && s !== n ? s.getBoundingClientRect() : { left: 0, top: 0, right: innerWidth, bottom: innerHeight }; const l = Math.max(b.left, c.left), t = Math.max(b.top, c.top), R = Math.min(b.right, c.right), B = Math.min(b.bottom, c.bottom); if (R - l < 3 || B - t < 3) continue; x = Math.min(x, l); y = Math.min(y, t); X = Math.max(X, R); Y = Math.max(Y, B); }
  if (X < x) return null; return { x: Math.max(m, x - m), y: Math.max(m, y - m), X: Math.min(innerWidth - m, X + m), Y: Math.min(innerHeight - m, Y + m) };
}
function build() {
  const n = document.createElement('div'); n.id = 'desk-guide'; n.innerHTML = '<div class="g-dim"></div><i class="g-ring"></i><svg class="g-line" aria-hidden="true"><path/><circle r="4"/><circle r="4"/></svg><section class="g-win" role="dialog" aria-live="polite"></section>'; document.body.append(n);
  try { n.setAttribute('popover', 'manual'); n.showPopover(); } catch { n.removeAttribute('popover'); } return n;
}
function place() {
  const L = live; if (!L || L.busy) return; const win = L.node.querySelector('.g-win'), dim = L.node.querySelector('.g-dim'), ring = L.node.querySelector('.g-ring'), line = L.node.querySelector('.g-line'); const b = L.mid ? null : box(L.find().filter(shown));
  const w = win.offsetWidth, h = win.offsetHeight, key = [b && [b.x, b.y, b.X, b.Y].map(Math.round).join(), w, h, innerWidth, innerHeight].join('|'); if (key === L.key) return; L.key = key;
  ring.hidden = !b; line.toggleAttribute('data-on', false); if (!b) { dim.style.clipPath = ''; win.style.transform = `translate(${Math.round((innerWidth - w) / 2)}px,${Math.round((innerHeight - h) * .46)}px)`; return; }
  dim.style.clipPath = `polygon(evenodd,0 0,100% 0,100% 100%,0 100%,0 0,${b.x}px ${b.y}px,${b.X}px ${b.y}px,${b.X}px ${b.Y}px,${b.x}px ${b.Y}px,${b.x}px ${b.y}px)`; Object.assign(ring.style, { transform: `translate(${b.x}px,${b.y}px)`, width: b.X - b.x + 'px', height: b.Y - b.y + 'px' });
  const gap = 40, m = 14, cx = (b.x + b.X) / 2, cy = (b.y + b.Y) / 2, clampX = v => Math.min(innerWidth - w - m, Math.max(m, v)), clampY = v => Math.min(innerHeight - h - m, Math.max(m, v));
  const way = { right: [b.X + gap, clampY(cy - h / 2), b.X + gap + w <= innerWidth - m], left: [b.x - gap - w, clampY(cy - h / 2), b.x - gap - w >= m], bottom: [clampX(cx - w / 2), b.Y + gap, b.Y + gap + h <= innerHeight - m], top: [clampX(cx - w / 2), b.y - gap - h, b.y - gap - h >= m] };
  const to = [L.at, 'right', 'left', 'bottom', 'top'].find(k => k && way[k]?.[2]); let [x, y] = to ? way[to] : [innerWidth - w - 28, innerHeight - h - 28]; win.style.transform = `translate(${Math.round(x)}px,${Math.round(y)}px)`; win.toggleAttribute('data-over', !to); if (!to) return;
  const mid = (a, A, c, C) => { const l = Math.max(a, c), R = Math.min(A, C); return l < R ? (l + R) / 2 : l > A ? A - 14 : a + 14; }, s = to === 'right' ? [b.X, 0, x, 0] : to === 'left' ? [b.x, 0, x + w, 0] : to === 'bottom' ? [0, b.Y, 0, y] : [0, b.y, 0, y + h];
  if (to === 'right' || to === 'left') { const v = mid(b.y, b.Y, y, y + h); s[1] = s[3] = Math.min(b.Y - 8, Math.max(b.y + 8, v)); s[3] = Math.min(y + h - 12, Math.max(y + 12, s[1])); } else { const v = mid(b.x, b.X, x, x + w); s[0] = s[2] = v; s[2] = Math.min(x + w - 12, Math.max(x + 12, v)); }
  const [x1, y1, x2, y2] = s.map(Math.round), c = line.querySelectorAll('circle'); line.querySelector('path').setAttribute('d', to === 'right' || to === 'left' ? `M${x1} ${y1}H${(x1 + x2) / 2}V${y2}H${x2}` : `M${x1} ${y1}V${(y1 + y2) / 2}H${x2}V${y2}`); c[0].setAttribute('cx', x1); c[0].setAttribute('cy', y1); c[1].setAttribute('cx', x2); c[1].setAttribute('cy', y2); requestAnimationFrame(() => line.toggleAttribute('data-on', true));
}
function card(L) {
  const [id] = L.steps[L.i], w = words[L.id]?.steps?.[id] || {}, n = L.steps.length, win = L.node.querySelector('.g-win'), last = L.i === n - 1; L.mid = false; delete win.dataset.mid; win.toggleAttribute('data-won', !!L.won);
  win.innerHTML = `<div class="g-in"><header><b>${String(L.i + 1).padStart(2, '0')}</b><h3>${esc(w.title || label(L.id))}</h3><button type="button" class="icon-button bare" data-g="stop" aria-label="退出引导">${ico('x')}</button></header><div class="g-bar">${L.steps.map((_, i) => `<i ${i < L.i ? 'data-ok' : i === L.i ? 'data-now' : ''}></i>`).join('')}</div><p>${esc(w.text || '')}</p>${w.task && L.steps[L.i][2]?.mark ? `<div class="g-task" ${L.won ? 'data-ok' : ''}><i></i><span>${esc(L.won ? w.good || '已完成' : w.task)}</span></div>` : ''}</div><footer>${L.i ? '<button type="button" class="quiet" data-g="back">上一步</button>' : '<button type="button" class="quiet" data-g="stop">退出引导</button>'}<button type="button" class="primary" data-g="next">${last ? '完成' : '下一步'}</button></footer>`;
}
function middle({ art = '', title, text, ways }) { const L = live, win = L.node.querySelector('.g-win'); L.mid = true; L.key = ''; win.dataset.mid = ''; win.removeAttribute('data-won'); win.innerHTML = `<div class="g-in">${art}<h3>${esc(title)}</h3><p>${esc(text)}</p></div><footer>${ways.map(([v, l, main]) => `<button type="button" class="${main ? 'primary' : ''}" data-g="${v}">${esc(l)}</button>`).join('')}</footer>`; place(); win.querySelector('.primary')?.focus({ preventScroll: true }); }

/* ── 走步 ── 目标不在的步骤自动跳过，例如只读模组里没有新建按钮 */
function sample(P) { const t = P.def; if (!t.table || t.list === false || P.id !== null && P.s.get(t.table, P.id)) return; const src = P.fixed(t) ? 'all' : 'native', row = P.rowsOf(t, src)[0]; if (row) { P.ui.source[t.id] = src; P.select(row[0]); } }
async function step(i, dir = 1) {
  const L = live; if (!L) return; L.busy = true; L.won = false; L.node.querySelector('.g-win').inert = true;
  try {
    while (i >= 0 && i < L.steps.length) {
      if (L.pages && L.pages[i] !== L.where) { L.where = L.pages[i]; L.node.hidden = true; const ok = await travel(L.where).catch(e => { fail(e); return false; }); if (live !== L) return; L.node.hidden = false; try { L.node.hidePopover(); L.node.showPopover(); } catch { /* 不支持弹出层的窗口不需要重排 */ } if (!ok) return stop(); }
      const [, at, o = {}] = L.steps[i], P = page(); if (L.free) sample(P?.def?.table ? P : { def: {} }); if (!L.stage && !P?.plain) { if (!P?.root) return stop(); if (o.tab && P.ui.tab !== o.tab) { P.showTab(o.tab); await pause(140); } o.set?.(P); sample(P); await pause(90); } if (live !== L) return;
      L.find = () => { try { return at(page()) || []; } catch { return []; } }; let now = L.find().filter(shown); for (let k = 0; k < 6 && !now.length; k++) { await pause(90); if (live !== L) return; now = L.find().filter(shown); }
      if (now.length || L.free) { L.i = i; L.at = o.at; now[0]?.scrollIntoView({ block: now[0].offsetHeight > innerHeight * .5 ? 'start' : 'center', behavior: 'instant' }); await pause(60); if (live !== L) return; L.was = o.mark ? o.mark(P) : null; L.key = ''; card(L); L.busy = false; const ring = L.node.querySelector('.g-ring'); ring.classList.remove('pop'); place(); void ring.offsetWidth; ring.classList.add('pop'); L.node.querySelector('[data-g=next]')?.focus({ preventScroll: true }); return; }
      i += dir;
    }
    if (i < 0) return step(L.i, 1); finish();
  } finally { if (live === L) { L.busy = false; L.node.querySelector('.g-win').inert = false; place(); } }
}
/* 助手现写的教程：每步写明页面，以及要看的地方——本页引导里的位置、字段名或按钮文字。找不到时说明窗停在中间 */
const said = n => (n.innerText || n.getAttribute('aria-label') || n.placeholder || n.dataset.tip || '').replace(/\s+/g, '').replace(/\d+$/, '');
function named(text) { const want = text.replace(/[\s“”"]+/g, ''), set = all('button,label,summary,input,textarea,.sec,h2,h3,h4,.fd-l').filter(n => !n.closest('#desk-guide,#desk-ai') && shown(n)); return [set.find(n => said(n) === want) || set.find(n => said(n).startsWith(want)) || set.find(n => said(n).includes(want) && said(n).length < want.length + 8)].filter(Boolean); }
const aim = s => P => { const hit = s.at && G[s.page]?.steps.find(x => x[0] === s.at)?.[1](P) || []; return hit.length ? hit : s.field && P?.root ? f(s.field)(P) : s.button ? named(s.button) : []; };
async function play(t, done) {
  const list = (t?.steps || []).filter(s => s.text && G[s.page]); hush(); stop(); if (!list.length) return done?.(); await load(); if (!memo().welcome) note({ welcome: 1 });
  words.live = { steps: Object.fromEntries(list.map((s, i) => [i, { title: s.title || label(s.page), text: s.text }])), done: { title: '教程完成', text: t.title || '' } }; G.live = { title: t.title, stage: true, steps: list.map((s, i) => [i, aim(s), {}]) };
  try { if (!await travel(list[0].page)) return done?.(); } catch (e) { done?.(); return fail(e); } stop(); open('live'); live.free = true; live.where = list[0].page; live.pages = list.map(s => s.page); live.done = done; step(0);
}
function check() { const L = live; if (!L || L.busy || L.mid) return; const o = L.steps[L.i][2]; if (!L.won && o?.mark) { let v; try { v = o.mark(page()); } catch { return; } if (v !== L.was) { L.won = true; card(L); L.key = ''; } } place(); }
function finish() { const L = live, next = G[L.id]?.next; if (!L.free) passed(L.id, 2); middle({ art: `<i class="g-disc">${ico('check')}</i>`, title: words[L.id]?.done?.title || '本页引导完成', text: words[L.id]?.done?.text || '可随时通过右上角的问号重新查看。', ways: next ? [['stop', '结束'], ['go:' + next, '继续：' + label(next), true]] : [['stop', '完成', true]] }); }
async function travel(id) {
  if (id === 'ai') { await D.need('ai'); await window.DeskAI.show(true); if (document.getElementById('desk-ai').dataset.shape !== 'float') window.DeskAI.turn('float'); await pause(260); return true; }
  if (id === 'stage') {
    if (onStage()) return true; if (window.DeskHost.feature !== 'story') await window.STUDIO_NAV.openPage('story'); for (let k = 0; k < 60 && !(page()?.def0?.id === 'story' && page().s); k++) await pause(80); const P = page(); const mine = Object.keys(P?.s?.doc?.events || {}); if (!mine.length) { toast('本模组暂无事件，新建事件后可查看剧本引导。', 'note'); return false; }
    if (!P.id || !P.s.mine('EvtCfg', P.id)) { P.ui.source.main = 'mine'; P.select(mine[0]); } await D.events.enter(P, Number(P.id)); for (let k = 0; k < 40 && !onStage(); k++) await pause(80); await pause(400); return onStage();
  }
  const to = G[id].page || id; if (onStage() || window.DeskHost.feature !== to) { await window.STUDIO_NAV.openPage(to); for (let k = 0; k < 90 && !(window.DeskHost.feature === to && !window.STUDIO_WORKSHOP_NAV.busy() && (page()?.plain || page()?.s)); k++) await pause(80); await pause(260); } return window.DeskHost.feature === to;
}
async function start(id) {
  id = id && G[id] ? id : here(); if (!G[id]) return index(); hush(); stop(); if (!memo().welcome) note({ welcome: 1 }); await load(); try { if (!await travel(id)) return; } catch (e) { return fail(e); } stop(); open(id); step(0);
}
function open(id) {
  const P = page(), u = P?.ui; live = { id, stage: !!G[id]?.stage || id === 'home' || id === 'welcome', steps: G[id]?.steps || [], i: 0, node: build(), find: () => [], back: u && !P.plain && !G[id]?.stage ? { P, tab: u.tab, source: { ...u.source }, sel: { ...u.sel }, view: u.view, part: u.part, feed: u.feed, play: u.play } : null }; document.documentElement.dataset.guide = id;
  live.timer = setInterval(check, 110); live.move = () => requestAnimationFrame(place); addEventListener('resize', live.move); addEventListener('scroll', live.move, true); addEventListener('keydown', keys, true); live.node.addEventListener('click', click);
}
/* 退出后，页签、来源和选中的内容都回到引导开始前的样子 */
function stop() {
  const L = live; if (!L) return; live = null; clearInterval(L.timer); removeEventListener('resize', L.move); removeEventListener('scroll', L.move, true); removeEventListener('keydown', keys, true); L.node.remove(); delete document.documentElement.dataset.guide; if (L.steps.length && !L.free) passed(L.id, 1); if (L.free) setTimeout(() => L.done?.(), 0);
  const b = L.back; if (b && !b.P.dead && page() === b.P && b.P.s) { Object.assign(b.P.ui, { source: b.source, sel: b.sel, view: b.view, part: b.part, feed: b.feed, play: b.play }); if (b.P.def0.tabs.some(t => t.id === b.tab)) b.P.ui.tab = b.tab; b.P.draw(); }
}
function keys(e) { if (!live) return; const typing = e.target.closest?.('input,textarea,[contenteditable]') && !live.node.contains(e.target); if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); return stop(); } if (typing || live.mid || live.busy || e.metaKey || e.ctrlKey || e.altKey) return; if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); e.stopImmediatePropagation(); act(e.key === 'ArrowRight' ? 'next' : 'back'); } }
function act(v) { const L = live; if (!L) return; if (v === 'stop') return stop(); if (v.startsWith('go:')) { const to = v.slice(3); stop(); return start(to); } if (!L.steps.length) return null; if (v === 'next') return step(L.i + 1, 1); if (v === 'back') return L.i ? step(L.i - 1, -1) : null; }
function click(e) { const b = e.target.closest('[data-g]'); if (b) return act(b.dataset.g); if (e.target.closest('.g-dim') && live && !live.mid) { const ring = live.node.querySelector('.g-ring'); ring.classList.remove('nudge'); void ring.offsetWidth; ring.classList.add('nudge'); } }

/* ── 首次提示 ── 第一次来到某一页时，右下角提示一次；开始、忽略之后不再出现 */
let tip = null, wait = 0;
function hush() { clearTimeout(wait); tip?.remove(); tip = null; }
async function offer(id) {
  hush(); if (!G[id] || memo().off || seen(id) || live) return; await load(); if (live || here() !== id || document.querySelector('dialog[open]')) return; const n = G[id].steps.length; tip = document.createElement('aside'); tip.className = 'g-tip'; tip.setAttribute('role', 'status');
  tip.innerHTML = `<strong>${ico('help')}${esc(label(id))}引导</strong><p>共 ${n} 步，介绍本页的主要功能。</p><div><button type="button" class="quiet" data-t="off">不再提示</button><span class="sp"></span><button type="button" data-t="skip">忽略</button><button type="button" class="primary" data-t="go">开始</button></div>`; document.body.append(tip);
  tip.onclick = e => { const t = e.target.closest('[data-t]')?.dataset.t; if (!t) return; if (t === 'go') return start(id); passed(id, 1); if (t === 'off') { note({ off: true }); toast('已关闭引导提示，可通过右上角的问号查看引导。'); } hush(); };
}
/* 首次使用时还没有模组，等第一个模组建好、回到总览后再显示欢迎窗 */
const arrive = () => { hush(); if (memo().welcome) wait = setTimeout(() => offer(here()), 1100); else if (here() === 'home') wait = setTimeout(() => here() === 'home' && welcome().catch(fail), 1100); };
addEventListener('desk-arrive', arrive); addEventListener('studio-project-ready', arrive);
/* 第一次打开 2.0 时先看总览的引导 */
async function welcome() {
  if (memo().welcome || live || !window.STUDIO_CURRENT_PROJECT?.() || document.querySelector('dialog[open]')) return; await load(); note({ welcome: 1 }); open('welcome'); live.steps = []; const w = words.welcome || {};
  middle({ art: '<img src="/icon.png" alt="">', title: w.title || '拾光工坊 2.1', text: w.text || '', ways: [['stop', w.no || '跳过'], ['go:home', w.yes || '开始引导', true]] });
}

/* ── 操作说明 ── 全部引导的文字版，可以搜索，也可以从任意一页开始引导 */
const KEYS = [['保存', '⌘S'], ['撤销', '⌘Z'], ['重做', '⇧⌘Z'], ['搜索页面与内容', '⌘K'], ['打开 AI 助手', '⌘J'], ['在当前列表中搜索', '⌘F'], ['切换分区', '⌥1 至 ⌥9'], ['后退与前进', '⌥← ⌥→'], ['删除列表中选中的内容', 'Delete'], ['多选事件', '⌘ 单击，⇧ 单击'], ['缩放剧情线图', '⌘ 滚动'], ['收起或展开左侧面板', '⌘B'], ['收起或展开右侧面板', '⇧⌘B'], ['收起全部面板，再按一次恢复', '⌘\\'], ['添加一句对话', '在底部输入框中按回车'], ['切换说话人', '在底部输入框中按 Tab'], ['标记细纲中已写的一段', '在底部输入框中按 ⌘ 回车'], ['完成舞台上的文字修改', '⌘ 回车'], ['按住说话，松开发送', '⇧⌘空格']];
/* 全屏预览时的按键与游戏相同，和编辑时的快捷键互不影响 */
const PLAY = [['下一句', '回车、空格、滚轮向下'], ['日志', 'Tab、滚轮向上'], ['自动播放', 'Shift'], ['快进', 'Ctrl'], ['隐藏或显示对话框', '\\'], ['预览菜单，可从头播放或退出', 'Esc'], ['记录当前位置', 'F5'], ['返回记录的位置', 'F8']];
const key = s => /Mac/.test(navigator.platform) ? s : s.replace(/⇧⌘/g, 'Ctrl+Shift+').replace(/⌘/g, 'Ctrl+').replace(/⌥/g, 'Alt+').replace(/⇧/g, 'Shift+');
async function index() {
  await load(); hush(); const d = document.createElement('dialog'); d.className = 'pick st fw g-all'; d.setAttribute('aria-label', '操作说明'); let at = onStage() ? 'story' : M.sectionOf(window.DeskHost?.feature || 'home')?.id || 'home', q = '';
  const groups = [...M.sections.map(s => [s.id, s.label, s.icon, s.id === 'home' ? ['home', 'base', ...s.pages.slice(1)] : s.pages.flatMap(p => p === 'story' ? ['story', 'stage'] : [p])]), ['ai', 'AI 助手', 'spark', ['ai']], ['keys', '快捷键', 'code', []]];
  d.innerHTML = `<header class="pane w-hd"><h2>操作说明</h2><span class="sp"></span><label class="b-find">${ico('search')}<input type="search" placeholder="搜索操作说明" aria-label="搜索操作说明"></label><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><nav class="pane pick-groups">${groups.map(([v, l, i]) => `<button type="button" data-s="${v}">${ico(i)}<span>${l}</span></button>`).join('')}</nav><div class="pane st-b"></div>`;
  const one = id => { const w = words[id]; if (!w || !G[id]) return ''; const rows = G[id].steps.map(([k]) => w.steps?.[k]).filter(x => x && (!q || D.matches(q, label(id), x.title, x.text))); if (!rows.length) return ''; return `<section class="g-doc" data-key="${id}"><header><h3>${esc(label(id))}</h3>${seen(id) > 1 ? `<small>${ico('check')}已完成</small>` : ''}<span class="sp"></span><button type="button" data-run="${id}">开始引导</button></header><dl>${rows.map(x => `<dt>${esc(x.title)}</dt><dd>${esc(x.text)}</dd>`).join('')}</dl></section>`; };
  const steps_ = (window.STUDIO_DIALOGUE_KEYS?.list() || []).filter(x => x.value).map(x => ['切换到' + x.label, x.text]);   // 可在设置中更改
  const keys_ = (id, title, list, plain) => { const rows = list.filter(([l, k]) => !q || D.matches(q, title, l, k)); return rows.length ? `<section class="g-doc" data-key="${id}"><header><h3>${title}</h3></header><dl class="g-keys">${rows.map(([l, k]) => `<dt>${esc(l)}</dt><dd><kbd>${esc(plain ? k : key(k))}</kbd></dd>`).join('')}</dl></section>` : ''; };
  const keyList = () => keys_('keys', '快捷键', [...KEYS.slice(0, 8), ...steps_, ...KEYS.slice(8)]) + keys_('play', '剧情预览', PLAY, true);
  const draw = () => { for (const b of all('nav button', d)) b.classList.toggle('on', !q && b.dataset.s === at); const box_ = d.querySelector('.st-b'); morph(box_, q ? groups.flatMap(x => x[3]).map(one).join('') + keyList() || `<div class="empty">${ico('search')}<h3>未找到“${esc(q)}”</h3></div>` : at === 'keys' ? keyList() : groups.find(x => x[0] === at)[3].map(one).join('')); };
  const end = () => { d.close(); d.remove(); }; d.oncancel = e => { e.preventDefault(); end(); }; d.addEventListener('keydown', e => e.stopPropagation()); d.oninput = e => { q = e.target.value.trim(); draw(); d.querySelector('.st-b').scrollTop = 0; };
  d.onclick = e => { const b = e.target.closest('button'); if (e.target === d || b?.hasAttribute('data-x')) return end(); if (b?.dataset.s) { at = b.dataset.s; q = ''; d.querySelector('input').value = ''; draw(); d.querySelector('.st-b').scrollTop = 0; } if (b?.dataset.run) { end(); start(b.dataset.run); } }; document.body.append(d); d.showModal(); draw();
}
window.DeskGuide = { start, play, stop, index, offer, welcome, has: id => !!G[id], ids: () => Object.keys(G), steps: id => G[id]?.steps.map(x => x[0]) || [], next: () => act('next'), get live() { return live && { id: live.id, step: live.steps[live.i]?.[0], mid: !!live.mid, won: !!live.won, busy: !!live.busy }; } };
if (!window.STUDIO_BOOTSTRAPPING) setTimeout(() => memo().welcome ? arrive() : welcome().catch(fail), 700);
})();
