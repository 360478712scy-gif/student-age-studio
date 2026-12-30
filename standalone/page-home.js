/* 总览、模组信息 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, morph, api, state, fail, toast, asset, calendar: C } = D, M = window.DeskMap;
const nav = () => window.STUDIO_NAV, go = id => nav().openPage(id);
const cover = (id, v = '') => '/api/publish-preview?' + new URLSearchParams({ projectId: id, path: 'preview.jpg', token: window.STUDIO_TOKEN, v });
const ago = t => { const m = Math.round((Date.now() - t) / 6e4); return m < 1 ? '刚刚' : m < 60 ? m + ' 分钟前' : m < 1440 ? Math.round(m / 60) + ' 小时前' : Math.round(m / 1440) + ' 天前'; };

/* ── 总览 ── 模组加了什么、在游戏的哪个时期出现。左边接着上次的编辑，中间按年级铺开，下面是检查结果 */
const KINDS = { EvtCfg: ['事件', 'story'], InteractCfg: ['闲聊', 'chat'], GiftEvtCfg: ['送礼', 'gift'], IntentCfg: ['目标', 'flag'], PhoneMsgCfg: ['短信', 'phone'], KZoneContentCfg: ['企鹅动态', 'image'], NewsCfg: ['新闻', 'doc'], TVCfg: ['电视', 'tv'], MovieCfg: ['电影', 'film'] };
const NEW = [['story', '事件'], ['persons', '人物'], ['items', '物品'], ['messages', '短信'], ['goals', '目标'], ['posts', '企鹅动态']];
const ROUNDS = 61, GUTTER = 128, LOOSE = 168, ROW = 30, SHOW = 6;
/* 把每条内容放到它最早能出现的回合；没写时间但有前置事件的，跟在前置事件后面 */
function schedule(rows) {
  const byId = new Map(rows.filter(r => r.t === 'EvtCfg').map(r => [r.id, r])), spans = l => { const out = []; for (const r of l) { const last = out.at(-1); last && last[1] === r - 1 ? last[1] = r : out.push([r, r]); } return out; };
  for (const r of rows) {
    const w = D.when(r.cond); r.rounds = r.at ? r.at <= ROUNDS ? [r.at] : [] : r.year ? w.rounds.filter(x => [r.year, r.year + 1].includes(C.at(x).year)) : w.rounds; r.timed = w.timed || !!(r.at && r.at <= ROUNDS) || !!r.year; r.never = r.timed && !r.rounds.length; r.start = r.timed && r.rounds.length ? r.rounds[0] : 0; r.spans = r.timed ? spans(r.rounds) : []; r.from = [...new Set([...r.after, ...(r.queued || [])])].filter(x => x !== r.id && byId.has(x));
  }
  /* 写了时间也有前置事件的，不早于前置事件 */
  const done = new Set(), at = (r, seen = new Set()) => { if (done.has(r) || !r.from.length || seen.has(r)) return r.start; seen.add(r); const s = Math.max(0, ...r.from.map(x => at(byId.get(x), seen))); if (s && !r.start && !r.never) { r.start = s; r.led = true; } else if (s > r.start && r.rounds.some(x => x >= s)) { r.rounds = r.rounds.filter(x => x >= s); r.start = r.rounds[0]; r.spans = spans(r.rounds); } r.deep = 1 + Math.max(...r.from.map(x => byId.get(x).deep || 0)); done.add(r); return r.start; }; for (const r of rows) at(r);
  return rows;
}
const span = r => r.never ? '条件冲突，不会出现' : !r.timed ? r.led ? '在前置事件之后' : '不限时间' : r.spans.length > 3 ? C.full(r.rounds[0]) + '起，共 ' + r.rounds.length + ' 个回合' : r.spans.map(([a, b]) => a === b ? C.full(a) : C.full(a) + ' 至 ' + C.full(b)).join('；');
D.page('home', { create(node, ctx) {
  const id = ctx.project.id, ro = !!(ctx.project.readOnly || ctx.project.readonly), key = 'hub:' + id; let index = null, check = null, checking = false, dead = false, asleep = false, map = null, view = { by: 'who', off: [], open: [], ...state.get(key, {}) }, width = 0, watch = null;
  const n = v => (v || 0).toLocaleString('zh-CN'), has = () => index && Object.values(index.counts).some(Boolean), keep = () => state.set(key, { by: view.by, off: view.off });
  const create = async (page, hint = {}) => { if (page === 'story') return nav().openPage('story', () => window.STUDIO_CREATE_EVENT(hint)); await go(page); await window.DeskHost.page?.add?.(hint); };
  const recent = () => window.DeskShell?.recent(id, 12) || [];
  /* 打开时记下的名称可能已经改过，以现在的名称为准 */
  const called = r => { const S = window.STUDIO_DOC?.S, now = r.table === 'EvtCfg' && S?.project?.id === id && S.doc?.events?.[r.id]?.title; return D.strip(now || window.DeskShell?.records?.find(x => x[0] === r.table && String(x[1]) === String(r.id))?.[2] || r.name || '') || '未命名'; };

  /* ── 左 ── */
  function left() {
    const c = index?.counts || {}, facts = index ? [['EvtCfg', '个事件'], ['TalkCfg', '句对话'], ['', '字', index.words], ['PersonCfg', '个人物'], ['ItemCfg', '件物品', (c.ItemCfg || 0) + (c.BookCfg || 0)]].map(([t, l, v]) => [v ?? c[t] ?? 0, l]).filter(x => x[0]).slice(0, 3) : [], list = recent(), art = index?.cover ? cover(id, index.stamp || '') : '';
    return `<div class="hub-mod"><button type="button" class="hub-pic" data-go="manifest" data-tip="模组信息">${ico('image')}<span>设置封面</span>${art ? `<img src="${esc(art)}" alt="">` : index?.lead ? `<img class="who" src="${esc(asset(`portrait-cache/${index.lead}-1-0-0.png`, false))}" alt="">` : ''}</button><h1>${esc(ctx.project.name || '未命名模组')}</h1><p class="home-facts">${facts.map(([v, l]) => `<span><b class="num">${n(v)}</b>${l}</span>`).join('') || `<span>${index ? '暂无内容' : '正在统计…'}</span>`}</p>
<div class="hub-act">${ro ? '<button type="button" class="primary" data-nav="copy">创建副本后编辑</button>' : `${list.length ? '<button type="button" class="primary" data-row="0">继续编辑</button>' : '<button type="button" class="primary" data-new="story">新建事件</button>'}<button type="button" data-nav="publish">发布</button>`}</div></div>
<div class="li-g">${list.length ? '最近编辑' : '暂无编辑记录'}</div><div class="li-box">${list.map((r, i) => `<button type="button" class="li" data-row="${i}" data-key="${esc(r.table + r.id)}"><span class="li-t"><strong>${esc(called(r))}</strong><small>${esc(M.label(r.page))}</small></span><span class="home-when num">${ago(r.at)}</span></button>`).join('')}</div>
${ro ? '' : `<div class="hub-new"><span>新建</span>${NEW.map(([k, l]) => `<button type="button" data-new="${k}">${ico(M.sectionOf(k)?.icon)}${l}</button>`).join('')}</div>`}`;
  }

  /* ── 中 ── 时间线。每条内容是一枚标记，横线表示可以出现的时间 */
  const label = r => (r.name || '未命名').slice(0, 9), wide = r => 30 + [...label(r)].reduce((w, c) => w + (c.charCodeAt(0) > 255 ? 13 : 7.4), 0);
  function lanes(rows) {
    const out = new Map(), put = (k, name, pic, r) => { if (!out.has(k)) out.set(k, { key: k, name, pic, rows: [] }); out.get(k).rows.push(r); };
    for (const r of rows) if (view.by === 'type') put(r.t, KINDS[r.t][0], ico(KINDS[r.t][1]), r); else if (r.who.length) for (const w of r.who.slice(0, 3)) put('p' + w, map.people[w]?.name || '人物 ' + w, D.img(D.headOf(map.people[w] || {})), r); else put('all', '不限人物', ico('people'), r);
    return [...out.values()].sort((a, b) => view.by === 'type' ? Object.keys(KINDS).indexOf(a.key) - Object.keys(KINDS).indexOf(b.key) : (a.key === 'all') - (b.key === 'all') || b.rows.length - a.rows.length);
  }
  function board() {
    const w = Math.max(640, width), cw = (w - GUTTER - LOOSE - 14) / ROUNDS, x = r => GUTTER + LOOSE + (r - 1) * cw, shown = map ? map.rows.filter(r => !view.off.includes(r.t)) : [], kinds = map ? Object.keys(KINDS).filter(k => map.rows.some(r => r.t === k)) : []; spots.clear();
    const grade = C.grades.map((g, i) => { const [a, b] = C.ofGrade(i), z = i === 12 ? 61 : b; return `<i class="${i % 2 ? 'odd' : ''}${i === 7 || i === 10 ? ' cut' : ''}" style="left:${x(a)}px;width:${(z - a + 1) * cw}px"><b>${i ? (b - a + 1) * cw < 42 ? g.replace('年级', '') : g : ''}</b></i>`; }).join(''), step = (C.ofYear(2002)[0] - C.ofYear(2001)[0]) * cw < 40 ? 2 : 1, years = Array.from({ length: 13 }, (_, i) => i % step ? '' : `<em class="num" style="left:${x(C.ofYear(2001 + i)[0])}px">${2001 + i}</em>`).join('');
    let top = 0; const body = lanes(shown).map(l => {
      const loose = l.rows.filter(r => !r.start), timed = l.rows.filter(r => r.start).sort((a, b) => a.start - b.start || (a.deep || 0) - (b.deep || 0) || a.id - b.id), ends = [], wideOpen = view.open.includes(l.key), place = [];
      for (const r of timed) { const px = Math.min(x(r.start), w - wide(r) - 6); let k = ends.findIndex(e => e + 10 <= px); if (k < 0) { k = ends.length; ends.push(0); } ends[k] = px + wide(r); place.push([r, px, k]); } loose.forEach((r, k) => place.push([r, GUTTER + 6, k]));
      const need = Math.max(1, ends.length, loose.length), rows = wideOpen ? need : Math.min(need, SHOW), hidden = place.filter(p => p[2] >= rows).length, h = rows * ROW + 14 + (hidden || wideOpen && need > SHOW ? 24 : 0), y0 = top; top += h;
      return `<div class="tl-l" data-key="${esc(l.key)}" data-lane="${esc(l.key)}" style="height:${h}px"><div class="tl-w"><span>${l.pic}</span><strong>${esc(l.name)}</strong></div>${place.filter(p => p[2] < rows).map(([r, px, k]) => { const y = 7 + k * ROW, at = r.t + r.id; if (!spots.has(at)) spots.set(at, [px + 9, y0 + y + ROW / 2]); return r.spans.map(([a, b]) => b > a ? `<i class="tl-s" style="left:${x(a)}px;width:${(b - a + 1) * cw}px;top:${y + ROW - 5}px"></i>` : '').join('') + `<button type="button" class="tl-n k-${r.t}${r.led ? ' led' : ''}${r.never ? ' never' : ''}" data-open="${at}" data-key="${esc(l.key + at)}" style="left:${px}px;top:${y}px;--in:${Math.round(px / w * 420)}ms" data-tip="${esc([KINDS[r.t][0] + '：' + (r.name || '未命名'), span(r), r.lines ? r.lines + ' 句对话' : '', r.from.length ? '前置：' + r.from.map(f => map.rows.find(q => q.t === 'EvtCfg' && q.id === f)?.name || f).join('、') : ''].filter(Boolean).join('\n'))}"><i></i>${esc(label(r))}</button>`; }).join('')}${hidden || wideOpen && need > SHOW ? `<button type="button" class="tl-m" data-lane-open="${esc(l.key)}">${wideOpen ? '收起' : '展开其余 ' + hidden + ' 项'}</button>` : ''}</div>`;
    }).join('');
    const line = (a, b) => { const p = spots.get('EvtCfg' + a), q = spots.get('EvtCfg' + b); return p && q ? `<path data-a="EvtCfg${a}" data-b="EvtCfg${b}" d="M${p[0]} ${p[1]}C${p[0] + 40} ${p[1]} ${q[0] - 40} ${q[1]} ${q[0]} ${q[1]}"/>` : ''; };
    return `<header class="w-hd"><h2>时间线</h2><span class="seg">${[['who', '按人物'], ['type', '按类型']].map(([v, l]) => `<button type="button" data-by="${v}" aria-pressed="${view.by === v}">${l}</button>`).join('')}</span><span class="sp"></span>${kinds.length > 1 ? `<span class="tl-k">${kinds.map(k => `<button type="button" class="k-${k}${view.off.includes(k) ? ' off' : ''}" data-kind="${k}" aria-pressed="${!view.off.includes(k)}"><i></i>${KINDS[k][0]}<b class="num">${map.rows.filter(r => r.t === k).length}</b></button>`).join('')}</span>` : ''}</header>
<div class="tl" style="--w:${w}px"><div class="tl-h"><span class="tl-free" style="left:${GUTTER}px;width:${LOOSE}px">不限时间</span>${years}${grade}<u class="tl-at"><b></b></u></div><div class="tl-b"><div class="tl-g">${grade}</div><svg class="tl-e" width="${w}" height="${top}">${shown.flatMap(r => r.t === 'EvtCfg' ? r.from.map(f => line(f, r.id)) : []).join('')}</svg>${body}<u class="tl-at line"></u>${map && !shown.length ? `<div class="tl-none"><h3>${map.rows.length ? '当前筛选下没有内容' : '模组内容将按出现时间显示在此处'}</h3>${ro || map.rows.length ? '' : '<p>点击时间线上的任意位置，可在对应回合新建事件。</p>'}</div>` : !map ? '<div class="tl-none"><i class="spinner"></i></div>' : ''}</div></div>`;
  }
  const spots = new Map();

  /* ── 下 ── */
  function foot() {
    const c = index ? M.sections.filter(s => s.id !== 'home').flatMap(s => s.pages.flatMap(p => { const k = window.DeskShell.countOf(p); return k ? [[p, k]] : []; })) : [];
    return `<div class="hub-c"><header><h3>检查</h3><button type="button" class="icon-button bare" data-check data-tip="重新检查" aria-label="重新检查" ${checking ? 'disabled' : ''}>${ico('refresh')}</button></header><div class="hub-i">${noticeHTML()}${checkHTML()}</div></div><div class="hub-c"><header><h3>模组内容</h3></header><div class="hub-p">${c.map(([p, k]) => `<button type="button" data-go="${p}">${esc(M.label(p))}<b class="num">${n(k)}</b></button>`).join('') || `<p class="note">${index ? '暂无内容' : '正在统计…'}</p>`}</div></div>`;
  }
  /* 游戏数据的状况、上次保存时的提示，排在检查结果前面 */
  function noticeHTML() {
    const t = window.STUDIO_GAME?.trouble, said = (D.save.notes || []).slice(0, 8), row = (title, text, act = '') => `<div class="hub-note"><i></i><span><strong>${title}</strong><small>${text}</small></span>${act}</div>`;
    return (t ? row(t.kind === 'missing' ? '未找到游戏' : '游戏配置读取失败', '原版人物、素材与效果列表暂不可用，本模组的内容可正常编辑。', t.kind === 'missing' ? '<button type="button" data-game-location>选择文件夹</button>' : '<button type="button" data-reread>重新读取</button>') : '') + said.map(x => row('保存提示', esc(window.STUDIO_WORDS(x.message || x, '内容需要检查。')))).join('');
  }
  function checkHTML() {
    if (!check) return `<p class="home-ok"><i class="spinner"></i>正在检查本模组…</p>`; if (check.error) return `<p class="note">${esc(check.error)}</p>`; if (!check.issues.length) return `<p class="home-ok good">${ico('check')}未发现问题</p><p class="note">对话衔接、内容引用及配置文件格式均正常。</p>`;
    const fix = check.issues.filter(i => i.repairable).length; return `<div class="home-issues">${check.issues.slice(0, 40).map((x, i) => `<button type="button" data-issue="${i}" class="${x.level}"><i></i><span><strong>${esc(x.name || x.file || (x.table === 'EvtCfg' ? '未命名事件' : D.tableLabel(x.table)))}</strong><small>${esc(x.problem)}</small></span></button>`).join('')}</div>${fix ? `<button type="button" class="primary" data-doctor>修复 ${fix} 个文件</button>` : ''}${check.issues.length > 40 ? `<p class="note">另有 ${check.issues.length - 40} 处问题。</p>` : ''}`;
  }
  let queued = false; const paint = () => { if (queued || asleep) return; queued = true; requestAnimationFrame(() => { queued = false; draw(); }); };
  function draw() {
    if (dead || asleep) return; if (!node.firstChild) node.innerHTML = `<div class="hub"><section class="w hub-l" data-pane="home.list"></section><section class="w hub-m"></section><section class="w hub-b" data-pane="home.foot"></section>${D.fold.tab('home.list', '模组概况', 'l')}${D.fold.tab('home.foot', '检查与统计', 'b')}</div>`; const hub = node.firstChild, [l, m, b] = hub.children, fold = (D.fold.is('home.list') ? 'l' : '') + (D.fold.is('home.foot') ? 'b' : ''); fold ? hub.dataset.folded = fold : delete hub.dataset.folded; width = m.clientWidth - 2; morph(l, left() + D.fold.button('home.list', '模组概况', 'l')); morph(m, board()); morph(b, foot() + D.fold.button('home.foot', '检查与统计', 'b'));
  }
  /* 时间线第一次出现时逐条展开，之后只更新变了的部分 */
  function times() { api('bench-timeline?projectId=' + encodeURIComponent(id)).then(r => { const first = !map; map = { rows: schedule(r.rows), people: r.people }; if (first) { node.classList.add('tl-in'); setTimeout(() => node.classList.remove('tl-in'), 1100); } paint(); }).catch(fail); }
  async function inspect() { checking = true; try { check = await api('bench-check?projectId=' + encodeURIComponent(id)); } catch (e) { check = { error: window.STUDIO_TELL(e) }; } checking = false; paint(); }
  const onIndex = e => { index = e.detail; paint(); };
  /* 光标下的回合：一条竖线和顶上的年份 */
  const roundAt = e => { const t = node.querySelector('.tl'); if (!t) return 0; const r = t.getBoundingClientRect(), cw = (Math.max(640, width) - GUTTER - LOOSE - 14) / ROUNDS, k = Math.floor((e.clientX - r.left + t.scrollLeft - GUTTER - LOOSE) / cw) + 1; return k >= 1 && k <= ROUNDS ? k : 0; };
  node.addEventListener('pointermove', e => { const t = e.target.closest('.tl'); if (!t) { node.classList.remove('tl-on'); return; } const r = roundAt(e); node.classList.toggle('tl-on', !!r); if (!r) return; const cw = (Math.max(640, width) - GUTTER - LOOSE - 14) / ROUNDS, px = GUTTER + LOOSE + (r - .5) * cw; for (const u of t.querySelectorAll('.tl-at')) u.style.transform = `translateX(${px}px)`; t.querySelector('.tl-at b').textContent = C.full(r); });
  node.addEventListener('pointerover', e => { const b = e.target.closest('.tl-n'), at = b?.dataset.open; for (const p of node.querySelectorAll('.tl-e path')) p.classList.toggle('on', !!at && (p.dataset.a === at || p.dataset.b === at)); });
  node.addEventListener('click', async e => {
    const b = e.target.closest('button');
    if (!b) { const lane = e.target.closest('.tl-l,.tl-b'); if (!lane || ro || !map) return; const r = roundAt(e), who = Number(lane.dataset.lane?.match(/^p(\d+)$/)?.[1]) || 0, name = who ? map.people[who]?.name || '' : '', when = r ? [[2, 100, r]] : [], it = await D.menu({ x: e.clientX, y: e.clientY }, [{ head: r ? C.full(r) : '不限时间' }, { label: '新建回合事件', note: '新回合开始时触发', icon: 'story', v: { type: 0, npc: who, condition: r ? [[2, 0, r]] : [] } }, who ? { label: '新建社交事件', note: '与' + name + '社交时触发', icon: 'chat', v: { type: 2, npc: who, condition: when } } : null, { label: '新建目标', icon: 'flag', page: 'goals' }, who ? { label: '新建短信', icon: 'phone', page: 'messages' } : null, who ? { label: '新建企鹅动态', icon: 'image', page: 'posts' } : null].filter(Boolean)); if (!it) return; try { await (it.v ? create('story', it.v) : create(it.page, { npc: who, cond: when })); } catch (x) { fail(x); } return; }
    const s = b.dataset;
    if (s.open) { const r = map.rows.find(q => q.t + q.id === s.open); window.DeskShell.openRecord(r.t, r.id, r.name); } else if (s.row !== undefined) { const l = recent(), r = l.find(x => x.table + x.id === s.key) || l[0]; if (r) window.DeskShell.openRecord(r.table, r.id, r.name); } else if (s.by) { view.by = s.by; keep(); draw(); } else if (s.kind) { view.off = view.off.includes(s.kind) ? view.off.filter(k => k !== s.kind) : [...view.off, s.kind]; keep(); draw(); } else if (s.laneOpen) { view.open = view.open.includes(s.laneOpen) ? view.open.filter(k => k !== s.laneOpen) : [...view.open, s.laneOpen]; draw(); }
    else if (s.go) go(s.go); else if (s.nav) nav().action(s.nav); else if (s.new) create(s.new).catch(fail); else if ('check' in s) { check = null; paint(); inspect(); } else if ('doctor' in s) window.STUDIO_CONFIG_DOCTOR.open(); else if ('reread' in s) { b.disabled = true; window.STUDIO_GAME.retry().catch(x => { b.disabled = false; fail(x); }); }
    else if (s.issue !== undefined) { const x = check.issues[Number(s.issue)]; if (x.file) window.STUDIO_JSON_EDITOR.open(x.file).catch(fail); else window.DeskShell.openRecord(x.table, x.id, x.name); }
  });
  // 助手或其他程序改过模组：时间线与检查结果跟着更新
  const onSync = () => { if (!asleep && !dead) { times(); inspect(); } };
  return { async load() { watch?.disconnect(); window.addEventListener('desk-synced', onSync); window.addEventListener('desk-index', onIndex); window.addEventListener('desk-saved', paint); window.addEventListener('desk-fold', draw); draw(); watch = new ResizeObserver(() => { if (Math.abs((node.querySelector('.hub-m')?.clientWidth || 0) - 2 - width) > 3) paint(); }); watch.observe(node); window.DeskShell?.hints('home', []); window.DeskShell?.refreshIndex(); times(); setTimeout(() => { if (!dead && !asleep) inspect(); }, 400); },
    sleep(on) { asleep = on; if (on) return; draw(); window.DeskShell?.refreshIndex(); times(); inspect(); },
    destroy() { dead = true; watch?.disconnect(); window.removeEventListener('desk-synced', onSync); window.removeEventListener('desk-index', onIndex); window.removeEventListener('desk-saved', paint); window.removeEventListener('desk-fold', draw); }, dirty: () => false, save: async () => {}, navigation: { capture: () => ({ view }), restore(v) { if (v?.view) view = { ...view, ...v.view }; draw(); } } };
} });

/* 选择一个已安装的模组，返回包标识。装了几十个时可以输入名称查找 */
const pickMod = (at, list) => new Promise(done => { let q = '', value = null; D.pop(at, `<div class="ev-jump"><label class="b-find">${ico('search')}<input type="search" placeholder="搜索模组" aria-label="搜索模组" autocomplete="off" spellcheck="false"></label><div></div></div>`, { width: 320, setup(n, close) {
  const box = n.querySelector('.ev-jump>div'), input = n.querySelector('input'), draw = () => morph(box, list.filter(p => !q || D.matches(q, p.name)).map(p => `<button type="button" data-id="${esc(p.packageId)}" data-key="${esc(p.id)}"><span>${esc(p.name)}</span></button>`).join('') || '<p class="note">未找到模组</p>'); draw(); input.focus();
  input.oninput = () => { q = input.value.trim(); draw(); }; input.onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) { const b = box.querySelector('button'); if (b) { value = b.dataset.id; close(); } } }; n.onclick = e => { const b = e.target.closest('[data-id]'); if (b) { value = b.dataset.id; close(); } };
} }).then?.(() => done(value)); });

/* ── 模组信息 ── 左边填写，右边是创意工坊里看到的样子 */
const TAGS = ['剧情', '其他'];   // 创意工坊只有这两类，与 workshop_publish.py 的 WORKSHOP_TAGS 相同
D.page('manifest', { create(node, ctx) {
  const id = ctx.project.id, ro = !!(ctx.project.readOnly || ctx.project.readonly), W = D.Work.of(id); let now = {}, stamp = Date.now(), item = '0';
  const tell = () => ctx.onState({ revision: W.revision, readOnly: ro, busy: false, canUndo: W.past.length > 0, canRedo: W.future.length > 0 }), meta = () => now.metadata || {};
  const edit = fn => { const next = structuredClone(now); fn(next); W.edit(() => { W.now = { ...W.now, '@manifest': { 0: next } }; }, '修改模组信息', 'manifest', { page: 'manifest' }); draw(); tell(); };
  function draw() {
    now = W.now['@manifest']?.[0] || {}; const dis = ro ? 'disabled' : '', deps = (now.dependencies || []).map(String), others = (window.STUDIO_PROJECTS?.() || []).filter(p => p.id !== id && p.packageId), nameOf = v => others.find(p => String(p.packageId) === v || p.id === 'workshop:' + v)?.name || v;
    morph(node, `<div class="bench" data-cols="ms"><section class="b-main w"><header class="b-hd"><h2 class="b-name">模组信息</h2><span class="sp"></span>${item !== '0' ? `<span class="tag ok">已发布 ${esc(item)}</span>` : '<span class="tag">尚未发布</span>'}</header><div class="b-bd">${D.sr.all(
      D.sr('title', '标题', `<input data-k="title" value="${esc(now.title || '')}" maxlength="120" aria-label="标题" ${dis}>`), D.sr('text', '介绍', `<textarea data-k="description" rows="9" placeholder="填写本模组的剧情概要与新增内容" aria-label="介绍" ${dis}>${esc(now.description || '')}</textarea>`, { tip: '该介绍将显示在创意工坊页面' }),
      D.sr('tags', '标签', `<span class="chips">${(now.tags || []).map((t, i) => `<span class="chip">${esc(t)}${ro ? '' : `<button type="button" data-untag="${i}" aria-label="移除">${ico('x')}</button>`}</span>`).join('')}${ro ? '' : TAGS.filter(t => !(now.tags || []).includes(t)).map(t => `<button type="button" class="chip add" data-tag="${t}">${ico('plus')}${t}</button>`).join('')}</span>`),
      D.sr('version', '版本', D.sr.in(`<input class="mf-v" data-m="version" value="${esc(meta().version || '')}" placeholder="1.0.0" aria-label="版本" ${dis}>`, `<div class="fd"><div class="fd-l">可见范围</div><span class="seg">${[[0, '公开'], [1, '仅好友'], [2, '私密']].map(([v, l]) => `<button type="button" data-visible="${v}" aria-pressed="${Number(now.visible ?? 2) === v}" ${dis}>${l}</button>`).join('')}</span></div>`)),
      D.sr('deps', '依赖模组', `<span class="chips">${deps.map((d, i) => `<span class="chip">${esc(nameOf(d))}${ro ? '' : `<button type="button" data-undep="${i}" aria-label="移除">${ico('x')}</button>`}</span>`).join('')}${ro ? deps.length ? '' : '<span class="note">暂无依赖</span>' : `<button type="button" class="chip add" data-dep>${ico('plus')}添加依赖模组</button>`}</span>`, { tip: '玩家需先订阅所列模组，本模组才能正常使用' }),
      D.sr('tools', '管理', `<div class="home-tools">${ro ? '' : `<button type="button" data-nav="publish">${ico('upload')}发布到创意工坊</button><button type="button" data-nav="backup">${ico('box')}备份</button>`}<button type="button" data-nav="copy">${ico('copy')}创建副本</button><button type="button" data-doctor>${ico('check')}检查配置文件</button><button type="button" class="danger-text" data-remove>${ico('trash')}${ro ? '从列表移除' : '删除模组'}</button></div>`))}</div></section>
<aside class="b-side w"><header class="b-hd"><h2>创意工坊预览</h2></header><div class="b-bd"><div class="ws"><button type="button" class="ws-pic" ${dis} data-cover><img src="${esc(cover(id, stamp))}" alt=""><span>${ico('image')}设置封面</span></button><h3>${esc(now.title || '未命名模组')}</h3><div class="ws-tags">${(now.tags || []).filter(t => TAGS.includes(t)).map(t => `<span class="tag">${esc(t)}</span>`).join('')}</div><p>${esc(now.description || '')}</p></div><p class="fd-n solo">封面建议使用正方形图片，在工坊列表中将裁切为缩略图。</p></div></aside><input type="file" accept="image/*" hidden></div>`);
  }
  node.addEventListener('input', e => { const s = e.target.dataset; if (s.k) edit(m => { m[s.k] = e.target.value; }); else if (s.m) edit(m => { m.metadata = { ...m.metadata, [s.m]: e.target.value }; }); });
  node.addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return; const s = b.dataset;
    try {
      if (s.nav) nav().action(s.nav); else if ('doctor' in s) window.STUDIO_CONFIG_DOCTOR.open(); else if (s.untag) edit(m => { m.tags = m.tags.filter((_, i) => i !== Number(s.untag)); }); else if (s.undep) edit(m => { m.dependencies = m.dependencies.filter((_, i) => i !== Number(s.undep)); }); else if (s.visible) edit(m => { m.visible = Number(s.visible); });
      else if (s.tag) edit(m => { m.tags = [...new Set([...(m.tags || []), s.tag])]; });
      else if ('dep' in s) { const list = (window.STUDIO_PROJECTS?.() || []).filter(p => p.id !== id && p.packageId && !(now.dependencies || []).map(String).includes(String(p.packageId))); if (!list.length) await D.menu(b, [{ head: '暂无其他已安装模组' }]); else { const it = await pickMod(b, list); if (it) edit(m => { m.dependencies = [...(m.dependencies || []), it]; }); } }
      else if ('cover' in s) node.querySelector('input[type=file]').click();
      else if ('remove' in s) await window.STUDIO_REMOVE_PROJECT(ctx.project);
    } catch (x) { fail(x); }
  });
  node.addEventListener('change', async e => { if (e.target.type !== 'file') return; const f = e.target.files[0]; e.target.value = ''; if (!f) return; try { const bmp = await createImageBitmap(f), k = Math.min(1, 1024 / Math.max(bmp.width, bmp.height)), c = document.createElement('canvas'); c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k); const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(bmp, 0, 0, c.width, c.height); const r = await api('manifest-cover', { projectId: id, data: c.toDataURL('image/jpeg', .88).split(',')[1] }); W.revision = r.revision; stamp = Date.now(); tell(); draw(); toast('封面已更新。'); } catch (x) { fail(x); } });
  const back = v => { const e = W.step(v); draw(); tell(); if (e) toast((v ? '已撤销：' : '已重做：') + e.label); };
  const bound = e => { if (e.detail.project === id) { item = String(e.detail.id || 0); draw(); } }; addEventListener('studio-published', bound);
  return { async load() { item = String((await D.save.manifest(id)).publishedFileId || 0); draw(); tell(); }, sleep(on) { if (!on) { draw(); tell(); } }, destroy() { removeEventListener('studio-published', bound); }, dirty: () => W.dirty, save: () => D.save.run(), undo: () => back(true), redo: () => back(false), page: { def0: { id: 'manifest' }, s: { onChange: () => { draw(); tell(); }, now: W.now } }, navigation: { capture: () => ({}), restore() {} },
    jsonRead: n => n === 'manifest' ? structuredClone(W.now['@manifest']?.[0]) : null, jsonWrite(n, v) { if (n !== 'manifest') return false; edit(m => { for (const k of Object.keys(m)) delete m[k]; Object.assign(m, structuredClone(v)); }); return true; }, jsonSaved(n, v, r) { if (n === 'manifest') { W.settle({ '@manifest': { 0: v } }, { '@manifest': { 0: structuredClone(v) } }, r); draw(); tell(); } } };
} });
})();
