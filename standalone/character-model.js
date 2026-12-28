/* 立绘大小：正在编辑的人物与原版人物按游戏坐标并排对照，拖动、滚轮、滑杆和数字改的是同一组参数。
   参数含义取自 CfgExtension.GetUrlParm / GetBubblePos 与 RoleMgr.GetRoleL2dParm。
   画面只搭一次，之后任何变化（换学段、换人物、撤销、别处修改）都由 update() 就地更新。 */
(() => {
'use strict';
const esc = StudentAgeCharacterUI.esc, copy = v => structuredClone(v), Kinds = () => window.StudentAgeCharacterImages;
/* 以游戏屏幕下沿为 0：框里显示它以上 1400、以下 700 个单位，两个框同一比例、同一条线 */
const UP = 1400, DOWN = 700, TALL = UP + DOWN;

/* ── 参数 ── */
function effectiveMode(p, grade, mode, gender = 1) { return mode === 'live' && !p?.[grade ? 'l2d2' : 'l2d']?.[p.id === 0 && gender === 2 ? 1 : 0] ? 'static' : mode; }
function geometry(p, grade, mode, gender = 1) {
  mode = effectiveMode(p, grade, mode, gender);
  const female = p.id === 0 && gender === 2, index = female ? 1 : 0, young = mode === 'live' ? grade === 0 : (grade === 0 ? !!p.url?.length : !p.url2?.length);
  const key = (mode === 'live' ? 'l2dParm' : 'urlParm') + (young ? '' : '2'), offset = female ? 3 : 0, row = mode === 'live' ? p[key]?.[index] : p[key]?.slice(offset, offset + 3);
  return { key, index, offset, scale: Number(row?.[mode === 'live' ? 0 : 2] ?? (mode === 'live' ? 1500 : 1)), x: Number(row?.[mode === 'live' ? 1 : 0] ?? 0), y: Number(row?.[mode === 'live' ? 2 : 1] ?? 0), flip: mode === 'live' && row?.[3] === 1 };
}
/* 主角的两种性别共用一个数组，游戏按固定位置读取，缺一半会出错，所以总是写满 */
function writeGeometry(p, grade, mode, gender, value) {
  mode = effectiveMode(p, grade, mode, gender);
  const g = geometry(p, grade, mode, gender), row = mode === 'live' ? [value.scale, value.x, value.y, value.flip ? 1 : 0] : [value.x, value.y, value.scale];
  if (!row.every(Number.isFinite) || !(value.scale > 0)) throw Error('大小须大于零，位置须为有效数字。');
  if (mode === 'live') { const rows = copy(p[g.key] || []); while (rows.length < Math.max(g.index + 1, p.id === 0 ? 2 : 0)) rows.push([1500, 0, 0, 0]); rows[g.index] = [...row, ...rows[g.index].slice(4)]; p[g.key] = rows; }
  else { const list = copy(p[g.key] || []); while (list.length < Math.max(g.offset + 3, p.id === 0 ? 6 : 0)) list.push(list.length % 3 === 2 ? 1 : 0); list.splice(g.offset, 3, ...row); p[g.key] = list; }
}
function bubbleKey(p, grade) { if (grade === 0) { if (p.url?.length) return 'bubbleParm'; if (p.url2?.length) return 'bubbleParm2'; return 'bubbleParm'; } if (p.url2?.length) return 'bubbleParm2'; if (p.url?.length) return 'bubbleParm'; return p.bubbleParm2?.length ? 'bubbleParm2' : 'bubbleParm'; }
const lift = (p, grade, gender) => StudentAgeScene.bubbleY(p, grade, p.id === 0 && gender === 2);
function writeBubble(p, grade, gender, height) { if (!Number.isFinite(height)) throw Error('气泡高度须为有效数字。'); const key = bubbleKey(p, grade), index = p.id === 0 && gender === 2 ? 1 : 0, list = copy(p[key] || []); while (list.length <= index) list.push(StudentAgeScene.bubbleY(p, grade, false)); list[index] = height; p[key] = list; }
function referenceRows(rows, grade, mode = 'live') { const key = mode === 'live' ? (grade ? 'l2d2' : 'l2d') : (grade ? 'url2' : 'url'); return Object.values(rows).flatMap(p => { const paths = mode === 'live' ? (p[key]?.length ? p[key] : (p[grade ? 'url2' : 'url']?.length ? p[grade ? 'url2' : 'url'] : p[grade ? 'url' : 'url2'])) : (p[key]?.length ? p[key] : p[grade ? 'url' : 'url2']); return p.id === 0 ? [1, 2].filter(g => paths?.[g - 1]).map(g => ({ person: p, gender: g, label: g === 1 ? '男主 · 白雨' : '女主 · 白雨' })) : paths?.[0] ? [{ person: p, gender: p.gender, label: p.name }] : []; }); }
/* 动态立绘用后端画好的静态画面显示，边界和参数与剧情预览相同，本页不创建实时模型 */
function modelSource(p, grade, gender, rows) {
  const key = grade ? 'l2d2' : 'l2d', index = p?.id === 0 && gender === 2 ? 1 : 0, name = p?.[key]?.[index]; if (!name) return null;
  const source = rows?.[p.id]?.[key]?.[index] === name ? p : Object.values(rows || {}).find(r => r[key]?.includes(name)); if (!source) return null;
  return { role: source.id, gender: source.id === 0 && source[key].indexOf(name) === 1 ? 2 : 1 };
}
/* 图片在画面里占的位置：x 是中线，y 是下沿。翻转的模型连同左右偏移一起镜像 */
function placed(g, mode, art) {
  if (mode !== 'live') return { x: g.x, y: 50 + g.y - art.size[1] * g.scale / 2, w: art.size[0] * g.scale, h: art.size[1] * g.scale };
  const [x, y, w, h] = art.bounds; return { x: (g.flip ? -1 : 1) * (g.x + (x + w / 2) * g.scale), y: g.y + y * g.scale, w: w * g.scale, h: h * g.scale };
}
/* 复位到的数值：改自原版的人物用原版数值，沿用原版模型的人物用该模型的数值，其余用游戏默认值 */
function restValues(p, grade, mode, gender, rows) {
  mode = effectiveMode(p, grade, mode, gender); const from = mode === 'live' ? modelSource(p, grade, gender, rows) : rows?.[p.id] ? { role: p.id, gender } : null, base = from && rows?.[from.role];
  if (!base) return { native: false, scale: mode === 'live' ? 1500 : 1, x: 0, y: 0, flip: false, bubble: 1080 };
  const { scale, x, y, flip } = geometry(base, grade, mode, from.gender); return { native: true, scale, x, y, flip, bubble: lift(base, grade, from.gender) };
}
/* 把人物的轮廓对到参考上。seen 是轮廓：x 头部中线、top 头顶、h 高度；all 连大小一起改，否则只移动 */
function matched(g, mode, art, seen, goal, what) {
  const v = { ...g }, side = mode === 'live' && g.flip ? -1 : 1; if (what === 'all') v.scale = g.scale * goal.h / seen(placed(g, mode, art)).h;
  const now = seen(placed(v, mode, art)); if (what !== 'top') v.x += side * (goal.x - now.x); if (what !== 'middle') v.y += goal.top - now.top; return v;
}
function comparisonScale(stages) {
  const ready = stages.filter(s => s.ready); if (!ready.length) return 0;
  return Math.min(...ready.map(s => (s.node.clientHeight - 60) / Math.max(...ready.map(t => t.size[1]))), ...ready.map(s => (s.node.clientWidth - 60) / Math.max(...ready.map(t => t.size[0]))));
}
/* 图片中的人物：头部的中线、头顶、最低处，以图片宽高的比例表示。手臂和衣摆常伸向一侧，所以中线取头部的 */
function outline(img) {
  const W = img.naturalWidth, H = img.naturalHeight, h = Math.min(480, H), w = Math.max(1, Math.round(W * h / H)), c = document.createElement('canvas'); c.width = w; c.height = h; const pen = c.getContext('2d', { willReadFrequently: true }); pen.drawImage(img, 0, 0, w, h);
  const a = pen.getImageData(0, 0, w, h).data; let t = h, b = -1, sum = 0, n = 0; for (let y = 0, i = 3; y < h; y++) for (let x = 0; x < w; x++, i += 4) if (a[i] > 24) { if (y < t) t = y; b = y; }
  if (b < 0) return [.5, 0, 1]; for (let y = t; y <= t + (b - t) * .14; y++) for (let x = 0; x < w; x++) if (a[(y * w + x) * 4 + 3] > 24) { sum += x + .5; n++; } return [sum / n / w, t / h, (b + 1) / h];
}

/* ── 对照画面 ── */
const FIELDS = [['scale', '大小'], ['x', '左右'], ['y', '上下'], ['bubble', '气泡高度']], SPAN = { x: [-800, 800, 1], y: [-600, 1000, 1], bubble: [300, 1300, 1] }, span = (k, live) => k === 'scale' ? live ? [400, 3000, 10] : [.05, 2, .01] : SPAN[k];
const shownNumber = v => String(Math.round(v * 1000) / 1000), tidy = (live, g) => ({ ...g, scale: live ? Math.max(1, Math.round(g.scale)) : Math.max(.01, Math.round(g.scale * 1000) / 1000), x: Math.round(g.x), y: Math.round(g.y) });
const NOTES = { portrait: '拖动人物或气泡可调整位置，拖动右上角或滚动滚轮可调整大小。', booth: '大头贴使用剧情立绘的大小与位置，虚线框为合影范围示意。', half: '半身照按图片的实际尺寸与原版对照。', comic: 'Q 版人物按图片的实际尺寸与原版对照。', head: '人物头像在游戏中以固定大小显示。', comicHead: 'Q 版人物头像在游戏中以固定大小显示。', photoButton: '用作拍照界面的表情按钮，未设置时显示人物头像。', avatar: '企鹅头像在游戏中以固定大小显示。' };
const SAME_BOX = ['head', 'comicHead', 'photoButton', 'avatar'], LEADS = { 1: 202, 2: 105 }, wait = ms => new Promise(r => setTimeout(r, ms));

function create(ctx) {
  const D = window.Desk, { ico } = D, { S, host, person, change, options, imageURL, readonly } = ctx, V = ctx.state || {}, off = new AbortController();
  for (const [k, v] of Object.entries({ kind: 'portrait', gender: 1, reference: null, referenceGender: 2, emoji: 11 })) V[k] ??= v;
  const kind = () => Kinds().kinds.find(k => k.id === V.kind), adjustable = () => !!kind()?.adjust, native = () => S.data?.tables.PersonCfg.referenceRows || {}, refs = () => referenceRows(native(), S.grade, 'static');
  const talkUi = { manifest: '/api/talk-ui?' + new URLSearchParams({ token: options.token }), resource: name => '/api/talk-ui?' + new URLSearchParams({ resource: name, token: options.token }) };
  let dead = false, drag = null, resize = null;

  const frame = own => `<section class="sz-f"><header></header><div class="sz-s" data-model-stage="${own ? 'own' : 'reference'}"><div class="model-art" ${own ? 'data-model-drag="move"' : ''}><img alt="" draggable="false">${own ? '<i class="model-size-handle" data-model-drag="size"></i>' : ''}</div><i class="sz-line"><small>画面以外</small></i><div class="scene-actor-emoji" ${own ? 'data-model-drag="bubble"' : ''} hidden></div><i class="sz-booth" hidden></i><div class="sz-say" role="status"></div></div></section>`;
  host.innerHTML = `<div class="sz-bar"></div><div class="sz-pair">${frame(true)}${frame(false)}</div><div class="sz-set"><div class="sz-v">${FIELDS.map(([k, l]) => `<div><span>${l}</span><input type="range" data-model-value="${k}" aria-label="${l}"><input class="nb-i" data-model-number="${k}" aria-label="${l}数值" inputmode="decimal" autocomplete="off" spellcheck="false"></div>`).join('')}</div><div class="sz-do"><span class="sz-flip"><button type="button" class="sw" role="switch" aria-label="翻转" data-model-flip></button><span>翻转</span></span><button type="button" data-model-emoji-open data-tip="仅用于对照，不写入剧情">${ico('smile')}更换气泡表情</button><span class="sp"></span><button type="button" data-model-align aria-haspopup="menu">与参考对齐${ico('down')}</button><button type="button" data-model-reset>${ico('undo')}复位</button></div></div><p class="fd-n solo sz-note"></p>`;
  const q = s => host.querySelector(s), bar = q('.sz-bar'), pair = q('.sz-pair'), sets = q('.sz-set'), note = q('.sz-note');
  const stages = [true, false].map((own, i) => { const node = host.querySelectorAll('.sz-s')[i], art = node.querySelector('.model-art'); return { own, node, art, img: art.querySelector('img'), head: node.previousElementSibling, say: node.querySelector('.sz-say'), key: null, turn: 0, state: 'none', note: '', shown: null, next: null, rect: null, slow: 0 }; }), [mine, other] = stages;

  /* ── 取图 ── 该显示的图变了才去读。读取期间保留原图，读好后一次换上 */
  function wanted(s) {
    const p = s.p; if (!p) return null; const cloth = s.own ? S.cloth || 0 : 0, face = s.own ? S.previewFace || 0 : 0;
    if (s.mode === 'live') { const from = modelSource(p, S.grade, s.gender, native()); return { key: ['live', from.role, from.gender, S.grade, cloth, face].join('|'), ask: { ...from, grade: S.grade, cloth, face } }; }
    const rows = t => s.own ? ctx.all(t) : S.data?.tables[t]?.referenceRows, path = Kinds().path(p, V.kind, S.grade, s.gender, rows('ModFaceCfg'), rows('KZoneAvatarCfg'), cloth, face); return path ? { key: 'still|' + path, path } : null;
  }
  function look(s) {
    const w = wanted(s), key = w?.key || ''; if (s.key === key) return; s.key = key; s.turn++; s.next = null; clearTimeout(s.slow); s.note = '';
    if (!w) { s.state = 'none'; s.shown = null; return settle(); } if (s.shown?.key === key) { s.state = 'ok'; return settle(); }
    s.state = 'wait'; s.late = false; s.slow = setTimeout(() => { s.late = true; tell(s); }, 180); load(s, w, s.turn);
  }
  async function load(s, w, turn) {
    const here = () => !dead && s.turn === turn; try {
      const got = { key: w.key, mode: w.ask ? 'live' : 'static' }; let src = w.path;
      if (w.ask) for (;;) {
        const r = await options.api('/api/portraits', { projectId: options.project.id, ...w.ask }); if (!here()) return; const b = r.frame?.bounds, have = r.available || [], face = w.ask.face;
        if (Array.isArray(b) && b.length === 4 && b.every(Number.isFinite) && b[2] > 0 && b[3] > 0 && have.length && (have.includes(face) || !r.active)) { got.bounds = b; src = `portrait-cache/${w.ask.role === 0 && w.ask.gender === 2 ? '0-female' : w.ask.role}-${w.ask.grade}-${w.ask.cloth}-${have.includes(face) ? face : have.includes(0) ? 0 : have[0]}.png`; break; }
        if (!r.active) throw Error('原版人物的立绘未能读取'); s.note = '正在读取原版人物的立绘'; tell(s); await wait(1000); if (!here()) return;
      }
      const img = new Image(), own = /^(Mods|Textures|StudentAgeStudio)[\\/]/i.test(src); img.alt = ''; img.draggable = false; await new Promise((ok, no) => { img.onload = ok; img.onerror = () => no(Object.assign(Error('图片读取失败'), { missing: true })); img.src = imageURL(src); }); await img.decode?.().catch(() => {}); if (!here()) return;
      /* 模组图片按本身的像素显示；原版的全身和半身图导出时缩过，实际尺寸由后端在后台测量，没有量好就过一会儿再问 */
      if (!w.ask && !own) for (let n = 0; n < (/^role_(full|half)\//.test(src) ? 15 : 1) && !StudentAgeScene.portraitSizes.has(src); n++) { if (n) { s.note = '正在读取原版图片的尺寸'; tell(s); await wait(800); if (!here()) return; } const sizes = await options.api('/api/portrait-dimensions', { projectId: options.project.id, paths: [src] }); if (!here()) return; for (const [k, v] of Object.entries(sizes)) StudentAgeScene.portraitSizes.set(k, v); }
      Object.assign(got, { img, path: src, size: w.ask || own ? [img.naturalWidth, img.naturalHeight] : StudentAgeScene.staticPortraitSize(img, src) }); s.next = got;
    } catch (e) { if (!here()) return; clearTimeout(s.slow); s.state = adjustable() || !e.missing ? 'fail' : 'none'; s.note = window.STUDIO_TELL(e); s.shown = null; }   // 配套图片按固定的文件名去找，找不到就是没有设置
    settle();
  }
  /* 剧情立绘按游戏坐标显示，哪边先读好就先换上；其余图片按两张图共同的比例显示，要一起换 */
  function settle() {
    if (!adjustable() && stages.some(s => s.state === 'wait' && !s.next)) return stages.forEach(tell);
    for (const s of stages) if (s.next) { clearTimeout(s.slow); s.shown = s.next; s.next = null; s.state = 'ok'; s.note = ''; s.img.replaceWith(s.shown.img); s.img = s.shown.img; s.rect = null; }
    paintAll(); stages.forEach(tell); values();
  }

  /* ── 画 ── */
  const now = s => s.draft || geometry(s.p, S.grade, s.mode, s.gender), size = (n, v) => { if (n.style[v[0]] !== v[1]) n.style[v[0]] = v[1]; };
  function paint(s) {
    const H = s.node.clientHeight, W = s.node.clientWidth, n = s.shown; if (dead || !H) return; s.unit = H / TALL; const fits = n && n.key === s.key && s.p; s.node.dataset.state = s.state === 'wait' && n ? s.late ? 'late' : 'ok' : s.state;
    if (fits) {
      if (adjustable()) { const g = now(s), b = placed(g, n.mode, n); s.rect = [b.x / TALL, (UP - b.y - b.h) / TALL, b.w / TALL, b.h / TALL]; size(n.img, ['transform', g.flip ? 'scaleX(-1)' : '']); }
      else { const u = SAME_BOX.includes(V.kind) ? Math.min(W - 60, H - 60) / Math.max(...n.size) : comparisonScale(stages.map(t => ({ node: t.node, ready: !!t.shown && t.shown.key === t.key, size: t.shown?.size }))); s.rect = [0, (H - n.size[1] * u) / 2 / H, n.size[0] * u / H, n.size[1] * u / H]; size(n.img, ['transform', '']); }
    }
    if (n && s.rect) { const [x, y, w, h] = s.rect; for (const v of [['width', w * H + 'px'], ['height', h * H + 'px'], ['transform', `translate(${W / 2 + (x - w / 2) * H}px,${y * H}px)`], ['visibility', 'visible']]) size(s.art, v); } else size(s.art, ['visibility', 'hidden']);
    const bubble = s.node.querySelector('.scene-actor-emoji'); if (!n || !adjustable()) { bubble.hidden = true; return; } if (!fits) return;
    const p = s.lift === undefined ? s.p : copy(s.p); if (s.lift !== undefined) writeBubble(p, S.grade, s.gender, s.lift);
    s.renderer ??= { options: { talkUi }, drawVersion: 0, drawOptions: { animate: false }, state: true, refreshPortraits: paintAll }; s.renderer.artBox = () => ({ x: 0, bottom: -DOWN, width: W / s.unit, height: TALL }); s.renderer.doc = { persons: { [p.id]: p }, protagonistGender: s.gender, playerGender: s.gender };
    StudentAgeScene.Renderer.prototype.positionEmoji.call(s.renderer, s.node, { id: p.id, grade: S.grade, emoji: V.emoji });
  }
  function paintAll() { if (!dead) for (const s of stages) paint(s); }
  /* 框里的说明：没有图片、读取中、读取失败 */
  function tell(s) {
    if (dead) return; const name = kind().name, html = s.state === 'none' ? `<div class="empty">${ico('image')}<h3>${s.p ? '暂无' + (/^\w/.test(name) ? ' ' : '') + name : '暂无原版参考'}</h3>${s.own && !readonly() ? '<button type="button" data-model-image>选择图片</button>' : ''}</div>` : s.state === 'fail' ? `<div class="empty">${ico('warn')}<h3>${esc(s.note.replace(/。$/, ''))}</h3><button type="button" data-model-again="${s.own ? 0 : 1}">重新读取</button></div>` : s.state === 'wait' && s.late ? `<p class="dk-load"><i class="spinner"></i>${esc(s.note || '正在读取图片')}</p>` : '';
    if (s.said !== html) { s.said = html; D.morph(s.say, html); } paint(s);
  }
  function tools() {
    const p = person(), ro = readonly(), seg = (label, key, list, at) => `<span class="seg" role="group" aria-label="${label}">${list.map(([v, l]) => `<button type="button" data-model-${key}="${v}" aria-pressed="${at === v}">${l}</button>`).join('')}</span>`;
    D.morph(bar, seg('学段', 'grade', [[0, '小学'], [1, '中学']], S.grade) + (p.id === 0 ? seg('主角性别', 'gender', [[1, '男主'], [2, '女主']], V.gender) : '') + `<button type="button" class="dp" data-model-kind aria-haspopup="menu" aria-label="图片类型"><span>${esc(kind().name)}</span>${ico('down')}</button>${ro ? '' : `<button type="button" data-model-image ${S.busy ? 'disabled' : ''}>${ico('image')}选择图片</button>`}`);
    D.morph(mine.head, `<strong>${esc(p.name || '未命名')}</strong><span class="tag${ro ? '' : ' hot'}">${ro ? '仅供查看' : '编辑中'}</span>`); D.morph(other.head, `<strong>${esc(other.label || '无')}</strong><span class="tag">原版参考</span><span class="sp"></span>${other.label ? '<button type="button" class="quiet" data-model-reference>更换参考</button>' : ''}`);
    for (const s of stages) s.node.querySelector('.sz-booth').hidden = V.kind !== 'booth'; host.toggleAttribute('data-lock', ro || !adjustable()); host.toggleAttribute('data-plain', !adjustable()); sets.hidden = !adjustable(); const [here, there] = S.grade ? ['中学', '小学'] : ['小学', '中学'], shared = adjustable() && mine.mode === 'static' && !p[S.grade ? 'url2' : 'url']?.length && p[S.grade ? 'url' : 'url2']?.length;
    note.textContent = shared ? `${here}阶段沿用${there}的立绘，两个学段共用大小与位置。` : ro && V.kind === 'portrait' ? '立绘按游戏中的实际比例显示。' : NOTES[V.kind] || '';
  }
  /* 正在输入的数字框不改写，其余一律对到当前数值 */
  function values() {
    if (dead || !mine.p) return; const g = now(mine), live = mine.mode === 'live', side = g.flip ? -1 : 1, at = { scale: g.scale, x: side * g.x || 0, y: g.y, bubble: mine.lift ?? lift(mine.p, S.grade, V.gender) }, lock = readonly() || S.busy || mine.state === 'none';
    for (const [k] of FIELDS) {
      const line = q(`[data-model-value="${k}"]`), box = q(`[data-model-number="${k}"]`), [a, z, step] = span(k, live), v = at[k];
      if (!mine.slide) { line.min = Math.min(a, Math.floor(v)); if (k === 'scale' && !live) line.min = Math.min(a, v); line.max = Math.max(z, Math.ceil(v)); line.step = step; } if (mine.slide !== k) line.value = v; D.paintRange(line); line.disabled = box.disabled = lock;
      if (box !== document.activeElement || !mine.typing) { const text = shownNumber(v); if (box.value !== text) box.value = text; box.removeAttribute('aria-invalid'); }
    }
    const flip = q('[data-model-flip]'); flip.setAttribute('aria-checked', String(!!g.flip)); flip.disabled = lock || !live; const why = live ? '' : '静态图片的朝向由剧情动作控制'; why ? flip.parentElement.dataset.tip = why : delete flip.parentElement.dataset.tip;
    sets.toggleAttribute('data-off', mine.state === 'none'); const ro = readonly(), rest = restValues(mine.p, S.grade, mine.mode, V.gender, native()), still = ['scale', 'x', 'y'].every(k => rest[k] === g[k]) && rest.flip === !!g.flip && rest.bubble === at.bubble, reset = q('[data-model-reset]'), align = q('[data-model-align]');
    reset.hidden = align.hidden = ro; reset.disabled = lock || still; reset.dataset.tip = rest.native ? '恢复原版数值' : '恢复默认数值'; align.disabled = lock || mine.state !== 'ok' || other.state !== 'ok';
  }
  function update() {
    if (dead || !person()) return; const p = person(); if (p.id !== 0 && V.gender !== 1) V.gender = 1; const list = refs(), girl = p.id === 0 ? V.gender === 2 : p.gender === 2, auto = LEADS[girl ? 2 : 1], ref = list.find(r => r.person.id === V.reference && r.gender === V.referenceGender) || list.find(r => r.person.id === auto) || list.find(r => r.person.id === 105) || list[0];
    const mode = (who, gender) => adjustable() && modelSource(who, S.grade, gender, native()) ? 'live' : 'static'; if (drag && mine.p?.id !== p.id) cancel();
    Object.assign(mine, { p, gender: V.gender, mode: mode(p, V.gender) }); Object.assign(other, { p: ref?.person, gender: ref?.gender, label: ref?.label || '', mode: ref ? mode(ref.person, ref.gender) : 'static' });
    tools(); for (const s of stages) look(s); paintAll(); stages.forEach(tell); values();
  }

  /* ── 改 ── 拖动期间只动画面，放手时写一次，撤销也只有一步 */
  const steady = () => adjustable() && !readonly() && !S.busy && mine.state === 'ok' && mine.shown?.key === mine.key, mark = name => ['model', name, S.selected, S.grade, V.gender].join(':');
  function put({ g, up, key = null }) {
    mine.draft = mine.lift = undefined; try { change(() => { const p = person(); if (g) writeGeometry(p, S.grade, mine.mode, V.gender, g); if (up !== undefined) writeBubble(p, S.grade, V.gender, up); }, key); } catch (e) { options.status?.(window.STUDIO_TELL(e), true); }
    mine.p = person(); paint(mine); values();
  }
  function cancel() { drag = null; delete mine.node.dataset.drag; mine.draft = mine.lift = undefined; paint(mine); values(); }
  const field = (k, v) => { const g = now(mine); return k === 'bubble' ? { up: Math.max(0, v) } : { g: { ...g, [k]: k === 'x' && g.flip ? -v : v } }; };
  const listen = (n, type, fn, more = {}) => n.addEventListener(type, fn, { signal: off.signal, ...more });
  listen(host, 'click', async e => {
    const b = e.target.closest('button'), d = b?.dataset; if (!b || b.disabled) return; try {
      if ('modelGrade' in d) { S.grade = Number(d.modelGrade); update(); } else if ('modelGender' in d) { V.gender = Number(d.modelGender); update(); }
      else if ('modelKind' in d) { const it = await D.menu(b, Kinds().kinds.map(k => ({ label: k.name, v: k.id, on: k.id === V.kind })), { width: Math.max(180, b.offsetWidth), cls: 'dp-menu' }); if (it && !dead) { V.kind = it.v; update(); } }
      else if ('modelImage' in d) { await Kinds().select(ctx, V.kind, V.gender); update(); } else if ('modelAgain' in d) { const s = stages[Number(d.modelAgain)]; s.key = null; look(s); tell(s); }
      else if ('modelReference' in d) await chooseReference(); else if ('modelEmojiOpen' in d) { const v = await D.pickEmoji(V.emoji); if (v !== null) { V.emoji = v; paintAll(); } }
      else if ('modelFlip' in d) { const g = now(mine), { bounds } = mine.shown || {}; put({ g: { ...g, flip: !g.flip, x: bounds ? Math.round(-g.x - 2 * (bounds[0] + bounds[2] / 2) * g.scale) : -g.x } }); }   // 原地镜像：人物的中线不动
      else if ('modelReset' in d) { const { bubble, ...g } = restValues(mine.p, S.grade, mine.mode, V.gender, native()); put({ g, up: bubble }); }
      else if ('modelAlign' in d) { const it = await D.menu(b, [{ label: '全部对齐', note: '大小、位置与气泡', v: 'all' }, '-', { label: '头顶高度', v: 'top' }, { label: '左右中线', v: 'middle' }, { label: '气泡高度', v: 'bubble' }]); if (it && !dead) align(it.v); }
    } catch (error) { options.status?.(window.STUDIO_TELL(error), true); }
  });
  function align(what) {
    if (!steady() || other.state !== 'ok') return; const seen = s => { const [x, t, b] = s.shown.outline ||= outline(s.img), side = now(s).flip ? -1 : 1; return box => ({ x: box.x + side * (x - .5) * box.w, top: box.y + box.h * (1 - t), h: box.h * (b - t) }); }, goal = seen(other)(placed(now(other), other.shown.mode, other.shown)), up = lift(other.p, S.grade, other.gender);
    if (what === 'bubble') return put({ up }); const live = mine.mode === 'live', g = tidy(live, matched(now(mine), mine.mode, mine.shown, seen(mine), goal, what)); put({ g, up: what === 'all' ? up : undefined });
  }
  async function chooseReference() {
    const id = S.selected, grade = S.grade, rows = refs().map(r => ({ ...r.person, id: r.person.id + ':' + r.gender, recordId: r.person.id, gender: r.gender, name: r.label, source: 'original' }));
    const row = await STUDIO_ASSET_PICKER.pickRecords('portrait', { title: '选择原版参考', rows, projectId: options.project.id, selected: other.p?.id + ':' + other.gender, image: r => '/api/space-head?' + new URLSearchParams({ projectId: options.project.id, personId: r.recordId, gender: r.gender, token: options.token }) });
    if (row && !dead && S.selected === id && S.grade === grade) { V.reference = row.recordId; V.referenceGender = row.gender; update(); }
  }
  /* 滑杆与数字 */
  listen(host, 'input', e => {
    const k = e.target.dataset.modelValue, n = e.target.dataset.modelNumber; if (k) { mine.slide = k; const f = field(k, Number(e.target.value)); if (f.g) mine.draft = f.g; else mine.lift = f.up; paint(mine); values(); return; }
    if (!n) return; mine.typing = true; const v = Number(e.target.value.normalize('NFKC').replace('−', '-').trim() || NaN), bad = !Number.isFinite(v) || n === 'scale' && v <= 0; if (bad) { e.target.setAttribute('aria-invalid', 'true'); return; } e.target.removeAttribute('aria-invalid'); put({ ...field(n, v), key: mark(n) });
  });
  listen(host, 'change', e => { const k = e.target.dataset.modelValue; if (k) { mine.slide = null; put({ ...field(k, Number(e.target.value)), key: mark(k) }); } else if (e.target.dataset.modelNumber) { mine.typing = false; values(); } });
  listen(host, 'focusout', e => { if (e.target.dataset.modelNumber) { mine.typing = false; values(); } });
  listen(host, 'keydown', e => {
    const n = e.target.dataset?.modelNumber; if (!n || e.isComposing) return; if (e.key === 'Enter') { e.preventDefault(); e.target.blur(); return; } if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return;
    e.preventDefault(); e.stopPropagation(); mine.typing = false; const live = mine.mode === 'live', step = (n === 'scale' ? live ? 10 : .01 : 1) * (e.shiftKey ? 10 : 1) * (e.key === 'ArrowUp' ? 1 : -1), v = Math.round(((Number(e.target.value.replace('−', '-')) || 0) + step) * 1000) / 1000; if (n !== 'scale' || v > 0) put({ ...field(n, v), key: mark(n) });
  });
  /* 拖动人物、右上角的大小点和气泡 */
  listen(mine.node, 'pointerdown', e => {
    const t = e.target.closest('[data-model-drag]'); if (!t || e.button || drag || !steady()) return; e.preventDefault(); if (host.contains(document.activeElement)) document.activeElement.blur();
    const g = now(mine), b = placed(g, mine.mode, mine.shown), side = g.flip ? -1 : 1, root = mine.mode === 'live' ? [side * g.x, g.y] : [g.x, 50 + g.y]; drag = { kind: t.dataset.modelDrag, x: e.clientX, y: e.clientY, g, side, up: lift(mine.p, S.grade, V.gender), arm: [b.x + b.w / 2 - root[0], b.y + b.h - root[1]] }; mine.node.setPointerCapture(e.pointerId); mine.node.dataset.drag = drag.kind;
  });
  listen(mine.node, 'pointermove', e => {
    if (!drag) return; const dx = (e.clientX - drag.x) / mine.unit, dy = -(e.clientY - drag.y) / mine.unit, { g, arm: [ax, ay] } = drag, live = mine.mode === 'live'; if (!dx && !dy && !mine.draft && mine.lift === undefined) return;
    if (drag.kind === 'bubble') mine.lift = Math.max(0, Math.round(drag.up + dy)); else mine.draft = tidy(live, drag.kind === 'move' ? { ...g, x: g.x + drag.side * dx, y: g.y + dy } : { ...g, scale: g.scale * Math.max(.02, 1 + (dx * ax + dy * ay) / (ax * ax + ay * ay || 1)) }); paint(mine); values();
  });
  listen(mine.node, 'pointerup', () => { if (!drag) return; const { draft: g, lift: up } = mine; drag = null; delete mine.node.dataset.drag; if (g || up !== undefined) put({ g, up }); });
  listen(mine.node, 'pointercancel', () => { if (drag) cancel(); });
  listen(window, 'keydown', e => { if (drag && e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); cancel(); } }, { capture: true });
  /* 触控板每次只滚一点，取整后剩下的零头记到下一次 */
  let rolled = { exact: 0, shown: 0, at: 0 };
  listen(mine.node, 'wheel', e => {
    if (!e.target.closest('.model-art') || !steady() || drag) return; e.preventDefault(); const g = now(mine), from = rolled.shown === g.scale && e.timeStamp - rolled.at < 600 ? rolled.exact : g.scale, exact = from * Math.exp(-e.deltaY * (e.deltaMode ? 16 : 1) * .001), next = tidy(mine.mode === 'live', { ...g, scale: exact });
    rolled = { exact, shown: next.scale, at: e.timeStamp }; if (next.scale !== g.scale) put({ g: { ...g, scale: next.scale }, key: mark('wheel') });
  }, { passive: false });
  let due = 0; resize = new ResizeObserver(() => { cancelAnimationFrame(due); due = requestAnimationFrame(() => { if (dead) return; pair.toggleAttribute('data-stack', host.clientWidth > 0 && host.clientWidth < 470); paintAll(); }); }); resize.observe(host); for (const s of stages) resize.observe(s.node);

  function stop() { if (dead) return; dead = true; off.abort(); resize.disconnect(); for (const s of stages) { s.turn++; clearTimeout(s.slow); if (s.renderer) { s.renderer.disposed = true; StudentAgeScene.releaseBubbleAssets(s.renderer.bubbleReady); } } host.replaceChildren(); }
  return { update, render: update, stop, state: V, host };
}
window.StudentAgeCharacterModel = { effectiveMode, create, geometry, writeGeometry, bubbleKey, writeBubble, referenceRows, modelSource, placed, restValues, matched, comparisonScale };
})();
