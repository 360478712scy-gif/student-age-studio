/* 恋爱：表白，以及由亲密度开放的约会、共同绘画、祈福、早餐、友谊赛、大头贴 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip, sr } = D, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [], clamp = (v, a, b) => Math.min(b, Math.max(a, v)), pct = v => Math.round(v * 1000) / 10 + '%';
const warn = (t, soft) => `<div class="alert${soft ? ' soft' : ''}">${ico('warn')}<div>${t}</div></div>`, pane = (t, html, tools = '') => `<header class="b-hd"><h2>${t}</h2>${tools}</header><div class="b-bd">${html}</div>`;
const who = (P, id) => num(id) ? P.name('PersonCfg', id) : '主角', head = (P, id) => `<h2 class="b-name">${esc(who(P, id))}</h2>`, same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
/* 还没有出现条件时给出原版最常用的几种 */
const often = r => arr(r.cond).length ? [] : [['指定季节', [2, 4, 1]], ['上学期间', [2, 8, -1]], ['主角生日', [2, 101, 1]]];
/* 选一位人物，作为某张表的新一行 */
const pickPerson = (P, title, filter) => D.pickRecord(P.s, 'PersonCfg', { title, filter: (r, id) => id > 0 && (!filter || filter(id)) });
/* 恋人台词、画作、留言都按“人物编号 × 100 + 序号”存放，中间不能断号 */
const chain = (P, t, npc) => { const out = []; for (let i = num(npc) * 100 + 1; P.s.get(t, i); i++) out.push(i); return out; };
function closeGap(P, t, ids) { for (const id of ids.map(Number).sort((a, b) => b - a)) for (let i = id; P.s.get(t, i + 1); i++) { const { id: _, ...row } = P.s.get(t, i + 1); P.s.remove(t, i); P.s.add(t, row, i); P.s.remove(t, i + 1); } }

/* ── 表白 ── */
const share = (p, v) => num(p?.[0]) * Math.log10(num(p?.[1]) * v + num(p?.[3])) / Math.log10(num(p?.[2]) + num(p?.[4])), LEVEL = [['容易', .3, .3], ['适中', .2, .2], ['困难', .16, .12]];
const chance = (r, favor, attr) => clamp((share(r.favorParms, favor) || 0) + (share(r.attrParms, attr) || 0), 0, .9), grades = P => Object.values(P.s.all('LoveVindicateCfg')).sort((a, b) => num(a.id) - num(b.id)), gradeAt = (P, v) => { let hit = null; for (const g of grades(P)) { if (v < num(g.target)) break; hit = g; } return hit; };
const needAttr = (r, favor) => { for (let a = 0; a <= 1000; a += 5) if (chance(r, favor, a) >= .7) return a; return null; }, focusOf = (P, id) => num(P.s.ref('PersonGrowCfg', id)?.focusAttrId);
const confess = { tabs: [
    { id: 'rate', label: '表白', about: '关系达到密友且成功率达到 70% 时可以表白。成功率由好感和人物欣赏的属性决定。', table: 'LoveVindicateRateCfg', nameKey: null, nodup: true, list: { unit: '人物', add: '添加人物', glyph: 'love', name: (r, P) => who(P, r.id), pic: (r, P) => D.pic(P.s, 'PersonCfg', r.id, 'li-pic round'), note: (r, P) => { const a = needAttr(r, 300), f = focusOf(P, r.id); return a === null ? '好感 300 时无法表白' : `好感 300 时，${f ? P.name('PersonAttrCfg', f) : '欣赏的属性'}需达到 ${a}`; },
        async make(P) { const id = await pickPerson(P, '选择可表白的人物', i => !P.s.get('LoveVindicateRateCfg', i)); return id ? { id, favorParms: [.2, .01, 1, 1, 1], attrParms: [focusOf(P, id) > 500 ? .3 : .12, .01, 1, 1, 1] } : null; } },
      head: (P, r) => head(P, r.id),
      edit(P, r, F) {
        const f = focusOf(P, r.id), evs = Object.entries(P.s.refRows('EvtCfg')).filter(([, e]) => num(e.type) === 520 && num(e.npc) === num(r.id)), bad = arr(r.favorParms).length < 5 || arr(r.attrParms).length < 5;
        /* 先定难度，再细调两项影响，最后写表白的事件 */
        return sr.all(bad ? warn('成功率参数不完整，进入人物面板时会出错。请重新选择难度。') : '', F.wrap('难度', `<span class="seg" role="group">${LEVEL.map(([l, a, b]) => `<button type="button" data-do="lv-level" data-a="${a}" data-b="${b}" aria-pressed="${same([num(r.favorParms?.[0]), num(r.attrParms?.[0])], [a, b])}" ${F.ro ? 'disabled' : ''}>${l}</button>`).join('')}</span>`),
          F.num('favorParms.0', '好感影响', { slider: true, pct: true, min: 0, max: 60, unit: '%', tip: '好感为 100 时提供的成功率，300 时为 2 倍，700 时为 3 倍' }), F.num('attrParms.0', f ? P.name('PersonAttrCfg', f) + '影响' : '属性影响', { slider: true, pct: true, min: 0, max: 60, unit: '%', tip: '人物欣赏的属性为 100 时提供的成功率' }),
          f ? '' : sr('focus', '欣赏的属性', F.ro ? '<span class="note">未设置，属性影响不生效</span>' : [`<button type="button" class="tb-add" data-do="jump" data-table="PersonCfg" data-id="${r.id}">${ico('jump')}设置欣赏的属性</button>`, '<span class="note">未设置，属性影响不生效</span>']),
          sr('event', '表白事件', [evs.length ? `<div class="chips">${evs.map(([id, e]) => `<button type="button" class="chip" data-do="jump" data-table="EvtCfg" data-id="${id}">${esc(strip(first(e.title)) || '未命名事件')}${ico('jump')}</button>`).join('')}</div>` : '', P.readOnly ? '' : `<button type="button" class="tb-add" data-do="lv-event">${ico('plus')}新建表白事件</button>`, evs.length ? '' : '<span class="note bad">尚无表白事件，表白按钮保持不可用</span>'], { tip: '表白结果由事件中的选项决定，成功的对话须带有效果“成为恋人”' }));
      },
      side(P, r) { const f = P.ui.favor ?? 300, a = P.ui.attr ?? 200, v = chance(r, f, a), g = gradeAt(P, v), need = needAttr(r, f), fa = focusOf(P, r.id), name = fa ? P.name('PersonAttrCfg', fa) : '欣赏的属性'; return pane('成功率预览', `<div class="tv-say"><strong>${pct(v)}</strong><span style="color:${esc(g?.color || 'inherit')}">${esc(g?.txt || '')}</span></div><canvas class="heat" width="500" height="250" data-keep></canvas><div class="heat-l"><span>好感 0</span><span>500</span></div>${[['favor', '好感', 500, f], ['attr', name, 1000, a]].map(([k, l, m, x]) => `<div class="fd"><div class="fd-l">${esc(l)}<b class="num">${x}</b></div><span class="sl"><input type="range" min="0" max="${m}" step="5" value="${x}" data-ui="${k}" style="--at:${x / m * 100}%"></span></div>`).join('')}<p class="fd-n solo">${need === null ? `好感为 ${f} 时，成功率无法达到 70%。` : `好感为 ${f} 时，${esc(name)}达到 ${need} 即可表白。`}表白消耗心情 ${Math.round(100 * (1 - v))}、信任 ${Math.round(50 * (1 - v))}。</p>`); },
      after(P, r) { const c = P.root.querySelector('canvas.heat'); if (!c || !r) return; const g = c.getContext('2d'), W = 500, H = 250, gs = grades(P), n = 50, m = 25; for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) { const v = chance(r, i / n * 500 + 5, j / m * 1000 + 20); let hit = gs[0]; for (const x of gs) { if (v < num(x.target)) break; hit = x; } g.fillStyle = hit?.color || '#888'; g.globalAlpha = v >= .7 ? .95 : .42; g.fillRect(i * W / n, H - (j + 1) * H / m, W / n, H / m); } g.globalAlpha = 1; const x = (P.ui.favor ?? 300) / 500 * W, y = H - (P.ui.attr ?? 200) / 1000 * H; g.strokeStyle = '#fff'; g.lineWidth = 2; g.beginPath(); g.arc(clamp(x, 6, W - 6), clamp(y, 6, H - 6), 6, 0, 7); g.stroke(); } },
    { id: 'words', label: '表白评语', list: false, edit(P) { const gs = grades(P); return `<header class="b-hd"><h2 class="b-name">表白评语</h2></header><div class="b-bd"><div class="lv-bar">${gs.map((g, i) => `<span style="flex:${Math.max(.01, (gs[i + 1] ? num(gs[i + 1].target) : .9) - num(g.target))};background:${esc(g.color || '#888')}">${esc(g.txt || '')}</span>`).join('')}</div>${P.grid('LoveVindicateCfg', [{ k: 'target', label: '起始成功率', pct: true, min: 0, max: 90, unit: '%' }, { k: 'txt', label: '评语', kind: 'text', flex: 2 }, { k: 'color', label: '颜色', colour: true, flex: .5 }], { remove: false, note: '成功率显示在表白按钮的说明中，最高为 90%。起始成功率须逐档递增，第一档须为 0。' })}</div>`; } },
  ],
  acts: {
    'lv-level'(P, b) { P.s.edit('设置难度', () => { const r = P.s.get('LoveVindicateRateCfg', P.id); for (const [k, v] of [['favorParms', num(b.dataset.a)], ['attrParms', num(b.dataset.b)]]) P.s.set('LoveVindicateRateCfg', P.id, k, [v, ...arr(r[k]).length === 5 ? r[k].slice(1) : [.01, 1, 1, 1]]); }); },
    'lv-event'(P) { const npc = num(P.id), title = '表白：' + who(P, npc); return window.STUDIO_NAV.openPage('story', () => window.STUDIO_CREATE_EVENT({ type: 520, npc, title })); },
  },
  check(P) { const g = grades(P), high = g.length && num(g[0].target) > 0, bad = high ? g[0] : g.find((x, i) => i && num(x.target) <= num(g[i - 1].target)); return bad ? { tab: 'words', say: high ? '第一档评语的起始成功率须为 0' : '评语的起始成功率须逐档递增', table: 'LoveVindicateCfg', id: bad.id, path: 'target' } : ''; },
};

/* ── 约会 ── 一个门槛分别写在解锁表、行动条件和属性说明里，改动时一起改 */
const PLAY = [[601, 52001, '友谊赛', '学校操场', 'love-badminton'], [602, 52002, '看电影', '达万影城', 'story'], [603, 52003, '共同绘画', '长隆游乐园', 'love-draw'], [604, 0, '情侣头像', '企鹅空间', 'profiles'], [605, 52004, '共同祈福', '祈福树', 'love-wish'], [606, 52005, '拍大头贴', '3 楼娱乐区', null], [607, 0, '爱心早餐', '教学楼走廊', 'love-breakfast']];
const gateRow = (P, f) => Object.values(P.s.all('LoveActionCfg')).filter(r => num(r.funcId) === f).sort((a, b) => num(b.id) - num(a.id))[0], gate = (P, f) => { const r = gateRow(P, f); return r ? num(r.id) : null; };
function setGate(P, f, value) {
  const s = P.s, play = PLAY.find(x => x[0] === f), old = gateRow(P, f); let v = value === null ? null : clamp(Math.round(value), 0, 520); if (old && v === num(old.id)) return;
  const taken = k => { const r = s.get('LoveActionCfg', k); return r && num(r.funcId) && num(r.funcId) !== f; }; while (v !== null && taken(v)) v++;
  s.edit('调整开放亲密度', () => {
    if (old) s.native('LoveActionCfg', old.id) ? s.set('LoveActionCfg', old.id, 'funcId', 0) : s.remove('LoveActionCfg', old.id);
    if (v !== null) { const was = s.orig.LoveActionCfg?.[v]; if (was && num(was.funcId) === f) s.remove('LoveActionCfg', v); else s.add('LoveActionCfg', { name: play[2], funcId: f }, v); }
    if (play[1] && s.get('ActionCfg', play[1])) { const rows = arr(s.get('ActionCfg', play[1]).unlock).filter(r => !(num(r?.[0]) === 4 && num(r?.[2]) === 520)); s.set('ActionCfg', play[1], 'unlock', v ? [...rows, [4, 1, 520, v]] : rows); if (same(s.get('ActionCfg', play[1]), s.orig.ActionCfg?.[play[1]])) s.remove('ActionCfg', play[1]); }
    const list = PLAY.map(x => [gate(P, x[0]), x]).filter(x => x[0] !== null).sort((a, b) => a[0] - b[0]), changed = Object.keys(s.local('LoveActionCfg')).length; if (s.get('PersonAttrCfg', 520)) changed ? s.set('PersonAttrCfg', 520, 'desc', list.map(([n, x]) => `${n}-解锁${x[2]}（${x[3]}）`).join('\n')) : s.native('PersonAttrCfg', 520) && s.remove('PersonAttrCfg', 520);
  });
}
const FRAME_ART = { 2: 3, 3: 2, 4: 2, 5: 2, 6: 1 };
const dates = { tabs: [
    { id: 'gate', label: '约会', list: false,
      edit(P) { const top = Math.max(120, ...PLAY.map(x => gate(P, x[0]) || 0)); return `<header class="b-hd"><h2 class="b-name">开放亲密度</h2></header><div class="b-bd"><div class="gate">${PLAY.map(([f, a, l]) => { const v = gate(P, f); return v === null ? '' : `<i style="left:${v / top * 100}%"><b>${esc(l)}</b><em class="num">${v}</em></i>`; }).join('')}</div>${PLAY.map(([f, a, l, place, page]) => { const v = gate(P, f); return `<div class="gate-r" data-key="${f}"><strong>${l}<small>${place}</small></strong><button type="button" class="sw" role="switch" aria-checked="${v !== null}" aria-label="开放${l}" data-do="lv-gate" data-f="${f}" data-v="${v === null ? 50 : ''}" ${P.readOnly ? 'disabled' : ''}></button>${v === null ? '<span class="note">不开放</span>' : `<span class="sl"><input type="range" min="0" max="${top}" value="${v}" data-gate="${f}" style="--at:${v / top * 100}%" ${P.readOnly ? 'disabled' : ''}><input class="nb-i" data-gate="${f}" value="${v}" inputmode="numeric" ${P.readOnly ? 'disabled' : ''}></span>`}${page ? `<button type="button" class="quiet" data-do="lv-page" data-v="${page}">编辑内容${ico('jump')}</button>` : `<button type="button" class="quiet" data-do="tab" data-tab="booth">编辑内容${ico('jump')}</button>`}</div>`; }).join('')}</div>`; },
      side: () => pane('亲密度', '<dl class="facts"><dt>初始</dt><dd>成为恋人时为 5</dd><dt>约会</dt><dd>每次 +5，消耗 10 点精力</dd><dt>自然减少</dt><dd>每回合减去恋爱的整年数</dd><dt>上限</dt><dd>520</dd></dl><p class="fd-n solo">同一亲密度只能开放一项内容，数值重复时自动顺延 1 点。</p>') },
    { id: 'booth', label: '大头贴边框', table: 'LovePhotoboothCfg', fixed: true, list: { unit: '边框', name: r => strip(r.name) || '边框 ' + r.id, pic: r => D.img(['photobooth/img_photobooth_type_' + r.id], 'li-pic wide'), note: r => arr(r.itemPos).length ? arr(r.itemPos).length + ' 张贴纸' : FRAME_ART[r.id] ? '无默认贴纸' : '无可用贴纸' }, namePh: '输入边框名称',
      edit(P, r, F) { const n = FRAME_ART[r.id] || 0; return `<div class="booth" data-keep-size>${D.img(['photobooth/img_photobooth_' + r.id], 'booth-f', false)}${arr(r.itemPos).map((p, i) => `<button type="button" class="booth-s${P.ui.sticker === i ? ' on' : ''}" data-sticker="${i}" data-key="${i}" style="left:${(618.5 + num(p[1])) / 12.37}%;top:${(390 - num(p[2])) / 7.8}%" ${F.ro ? 'disabled' : ''}>${D.img([`photobooth/img_photobooth_${r.id}_${p[0]}`], '', false)}</button>`).join('')}</div>${n ? `<div class="row booth-t">${Array.from({ length: n }, (_, i) => `<button type="button" data-do="booth-add" data-v="${i + 1}" ${F.ro ? 'disabled' : ''}>${D.img([`photobooth/img_photobooth_${r.id}_${i + 1}`])}添加贴纸</button>`).join('')}<span class="sp"></span>${arr(r.itemPos)[P.ui.sticker] ? '<button type="button" class="quiet" data-do="booth-cut">移除所选贴纸</button>' : ''}</div>` : F.note('该边框没有配套贴纸。')}${F.note('拖动贴纸调整默认位置，方向键可微调。拍照时仍可自由移动。')}`; } },
  ],
  acts: {
    'lv-gate'(P, b) { setGate(P, num(b.dataset.f), b.dataset.v === '' ? null : num(b.dataset.v)); }, 'lv-page'(P, b) { return window.STUDIO_NAV.openPage(b.dataset.v); },
    'booth-add'(P, b) { P.s.list('LovePhotoboothCfg', P.id, 'itemPos', l => { l.push([num(b.dataset.v), 0, 0]); P.ui.sticker = l.length - 1; }, '添加贴纸'); }, 'booth-cut'(P) { P.s.list('LovePhotoboothCfg', P.id, 'itemPos', l => l.splice(P.ui.sticker, 1), '移除贴纸'); P.ui.sticker = null; },
  },
  bind(P) {
    P.root.addEventListener('change', e => { const f = e.target.dataset?.gate; if (!f) return; const v = Number(e.target.value); if (Number.isFinite(v)) setGate(P, num(f), v); P.paint(); });
    P.root.addEventListener('pointerdown', e => { const b = e.target.closest('[data-sticker]'); if (!b || b.disabled) return; e.preventDefault(); b.focus(); const i = num(b.dataset.sticker), box = b.parentNode.getBoundingClientRect(); P.ui.sticker = i; const start = arr(P.s.get('LovePhotoboothCfg', P.id).itemPos[i]).map(num), x0 = e.clientX, y0 = e.clientY; const move = ev => { const x = Math.round(clamp(start[1] + (ev.clientX - x0) / box.width * 1237, -618, 618)), y = Math.round(clamp(start[2] - (ev.clientY - y0) / box.height * 780, -390, 390)); P.s.edit('移动贴纸', 'sticker' + i, () => P.s.set('LovePhotoboothCfg', P.id, 'itemPos.' + i, [start[0], x, y])); }, up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up); P.paint(); }; addEventListener('pointermove', move); addEventListener('pointerup', up); P.paint(); });
    P.root.addEventListener('keydown', e => { const b = e.target.closest?.('[data-sticker]'), d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key]; if (!b || !d) return; e.preventDefault(); e.stopPropagation(); const i = num(b.dataset.sticker), p = arr(P.s.get('LovePhotoboothCfg', P.id).itemPos[i]).map(num), k = e.shiftKey ? 10 : 1; P.s.set('LovePhotoboothCfg', P.id, 'itemPos.' + i, [p[0], p[1] + d[0] * k, p[2] + d[1] * k]); });
  },
};

/* ── 羽毛球 ── */
const TALKS = [['faqiu', '发球前', '发球时 50% 概率'], ['hit', '回球', '回球时 50% 概率'], ['heavyHit', '起跳扣杀', '扣杀时 50% 概率'], ['opHit', '称赞对方', '对方打出好球后 50% 概率'], ['score', '得分', '每次得分'], ['loseScore', '失分', '每次失分']];
const badminton = {
  id: 'badminton', label: '友谊赛', about: '友谊赛中双方头顶气泡显示的台词。', table: 'LoveBadmintonCfg', nameKey: null, nodup: true,
  list: { unit: '人物', add: '添加人物', glyph: 'chat', name: (r, P) => who(P, r.id), pic: (r, P) => D.pic(P.s, 'PersonCfg', r.id, 'li-pic round'), sort: (a, b) => num(a.id) - num(b.id), note: r => TALKS.reduce((n, [k]) => n + arr(r[k]).filter(Boolean).length, 0) + ' 句台词', async make(P) { const id = await pickPerson(P, '选择参加友谊赛的人物', i => !P.s.get('LoveBadmintonCfg', i)); return id ? { id, faqiu: ['看球！'], hit: ['接到了！'], heavyHit: ['扣杀！'], opHit: ['好球！'], score: ['得分！'], loseScore: ['再来！'] } : null; } },
  head: (P, r) => head(P, r.id), edit: (P, r, F) => sr.all(TALKS.map(([k, l, tip]) => F.lines(k, l, { tip: tip + (num(r.id) ? '' : '。主角的台词在与任意恋人比赛时使用'), ph: '建议不超过 24 字' }))),
  side(P, r) { const k = P.ui.say || 'faqiu', other = num(r.id) ? P.s.get('LoveBadmintonCfg', 0) : null, line = (row, f) => arr(row?.[f]).filter(Boolean)[0] || ''; return pane('台词预览', `<div class="seg tri">${TALKS.map(([v, l]) => `<button type="button" data-do="ui" data-k="say" data-v='"${v}"' aria-pressed="${v === k}">${l}</button>`).join('')}</div><div class="court"><div><p>${esc(k === 'loseScore' ? line(other, 'score') : k === 'score' ? line(other, 'loseScore') : '') || '&nbsp;'}</p>${D.pic(P.s, 'PersonCfg', 0) || '<i>主</i>'}<b>主角</b></div><div><p class="on">${esc(line(r, k)) || '无台词'}</p>${D.pic(P.s, 'PersonCfg', r.id) || '<i></i>'}<b>${esc(who(P, r.id))}</b></div></div><p class="fd-n solo">先得 5 分且领先 2 分者获胜。未设置台词的人物在比赛中不说话。</p>`); },
};

/* ── 爱心早餐 ── */
const SEASON = ['春', '夏', '秋', '冬'], inSeason = (r, s) => arr(r.cond).every(c => num(c[0]) !== 2 || num(c[1]) !== 4 || num(c[2]) === s);
const breakfast = {
  id: 'breakfast', label: '爱心早餐', about: '亲密度达到 100 后，每回合有 50% 概率在教学楼走廊收到恋人的早餐。', table: 'LoveBreakfastCfg', nameKey: null,
  list: { unit: '早餐', add: '新建早餐', glyph: 'gift', name: r => first(r.msgTxt).split('\n')[0] || '空白便利贴', pic: (r, P) => D.pic(P.s, 'ItemCfg', r.item, 'li-pic icon'), group: (r, P) => num(r.npc) ? who(P, r.npc) : '任意恋人', sort: (a, b) => num(a.npc) - num(b.npc) || num(a.id) - num(b.id), note: (r, P) => P.name('ItemCfg', r.item), make: P => ({ npc: num(P.s.get('LoveBreakfastCfg', P.id)?.npc), item: 52019, msgTxt: '', msgIcon: null, cond: [], weight: 1 }) },
  head: () => '<h2 class="b-name">早餐</h2>',
  edit: (P, r, F) => sr.all(F.group(F.pick('npc', '赠送人', 'PersonCfg', { empty: '任意恋人' }), F.pick('item', '早餐', 'ItemCfg', { clear: false, filter: x => [1, 2, 4].includes(num(x.type)) })), F.area('msgTxt', '便利贴', { rows: 4, ph: '输入留言，可换行' }), F.cond('cond', '出现条件', { quick: often(r) }), F.num('weight', '出现权重', { slider: true, min: 0, max: 100, tip: '与同时满足条件的其他早餐比较。权重为 0 时仅能通过剧情效果获得' })),
  side(P, r) { const all = Object.values(P.s.all('LoveBreakfastCfg')).filter(x => !num(r.npc) || !num(x.npc) || num(x.npc) === num(r.npc)); return pane('便利贴预览', `<div class="note-c">${D.pic(P.s, 'ItemCfg', r.item)}<p>${esc(first(r.msgTxt)).replace(/\n/g, '<br>') || '&nbsp;'}</p></div>${SEASON.map((s, i) => { const set = all.filter(x => inSeason(x, i + 1)), sum = set.reduce((n, x) => n + num(x.weight), 0) || 1, v = inSeason(r, i + 1) ? .5 * num(r.weight) / sum : 0; return `<div class="mem-n"><span>${s}季</span><i style="width:${Math.min(100, v * 200)}%;background:var(--fill)"></i><b class="num">${pct(v)}</b></div>`; }).join('')}<p class="fd-n solo">每回合收到此早餐的概率。每份早餐只能领取一次。</p>`); },
};

/* ── 情侣画 ── */
const sketch = r => 'paint/' + first(r.img), videoOf = (P, img) => Object.values(P.s.orig.LoveDrawCfg || {}).find(r => first(r.img) === img)?.video || null, drawer = r => Math.floor(num(r.id) / 100);
const draw = { tabs: [
    { id: 'art', label: '共同绘画', about: '共同绘画时，从该恋人的画作中抽取一张进行涂色。', table: 'LoveDrawCfg', count: false, fixed: false, namePh: '输入画作名称', list: { unit: '画作', add: '新建画作', glyph: 'image', filter: r => num(r.id) > 100, name: r => strip(r.name) || '未命名', pic: r => first(r.img) ? D.img([sketch(r)], 'li-pic wide') : '', group: (r, P) => who(P, drawer(r)), sort: (a, b) => num(a.id) - num(b.id), note: r => ({ 1: '仅男主', 2: '仅女主' })[num(arr(r.cond).find(c => num(c[0]) === 1 && num(c[1]) === 99)?.[2])] || '',
        async make(P) { const last = P.s.get('LoveDrawCfg', P.id), npc = await pickPerson(P, '选择绘画对象'); if (!npc) return null; const n = chain(P, 'LoveDrawCfg', npc).length + 1; if (n > 99) throw Error('每位恋人最多 99 张画作。'); return { id: npc * 100 + n, name: '新画作', img: 'img_paint', video: videoOf(P, 'img_paint'), cond: [], talkId: [] }; }, copyId: (P, r) => { const npc = drawer(r); return npc * 100 + chain(P, 'LoveDrawCfg', npc).length + 1; } },
      dropRow(P) { const id = P.id; if (P.s.native('LoveDrawCfg', id)) { P.s.remove('LoveDrawCfg', id); return P.draw(); } P.s.edit('删除画作', () => { P.s.remove('LoveDrawCfg', id); closeGap(P, 'LoveDrawCfg', [id]); }); if (!P.s.get('LoveDrawCfg', id)) P.id = P.rowsOf(P.def, 'mine')[0]?.[0] ?? null; P.draw(); },
      edit(P, r, F) { const g = arr(r.cond).find(c => num(c[0]) === 1 && num(c[1]) === 99), v = num(g?.[2]); return sr.all(F.wrap('底稿', `<button type="button" class="im-b art" data-do="lv-art" ${F.ro ? 'disabled' : ''}>${first(r.img) ? D.img([sketch(r)], '', false) : `<span>${ico('image')}选择底稿</span>`}</button>`, { tip: '仅支持原版图片', note: first(r.img) ? '' : '<span class="bad">未选择底稿，进入共同绘画时会出错。</span>' }), F.wrap('主角性别', `<span class="seg">${[[0, '不限'], [1, '男主'], [2, '女主']].map(([k, l]) => `<button type="button" data-do="lv-sex" data-v="${k}" aria-pressed="${k === v}" ${F.ro ? 'disabled' : ''}>${l}</button>`).join('')}</span>`), F.cond('cond', '出现条件'), F.talk('talkId.0', '作画后对话', { who: drawer(r), name: () => `共同绘画：${strip(r.name)}`, empty: '无', note: first(r.img) && !r.video ? '该底稿没有作画过程视频，对话不会播放。' : '' })); },
      side(P, r) { const npc = drawer(r), list = chain(P, 'LoveDrawCfg', npc); return pane(`${esc(who(P, npc))}的画作`, `<div class="arts">${list.map(i => { const x = P.s.get('LoveDrawCfg', i); return `<button type="button" data-do="lv-pic" data-id="${i}" class="${String(i) === P.id ? 'on' : ''}">${first(x.img) ? D.img([sketch(x)]) : ''}<b>${esc(strip(x.name) || '未命名')}</b></button>`; }).join('')}</div><p class="fd-n solo">每次绘画从未画过的作品中抽取，全部画过后随机重复。</p>`); } },
    { id: 'pen', label: '画笔颜色', list: false, edit: P => `<header class="b-hd"><h2 class="b-name">画笔颜色</h2></header><div class="b-bd">${P.grid('LoveDrawCfg', [{ k: 'id', label: '画笔', show: (r, id) => `${D.img(['paint/img_pen' + id], 'gd-p')}<span>${id} 号画笔</span>`, flex: 2 }, { k: 'color', label: '颜色', colour: true }, { k: 'color', label: '色值', kind: 'text' }], { ids: Array.from({ length: 11 }, (_, i) => String(i + 1)), remove: false, note: '画笔外形由编号决定，仅可修改涂色颜色。' })}</div>` },
  ],
  acts: {
    'lv-pic'(P, b) { P.select(String(b.dataset.id)); },
    async 'lv-art'(P) { const v = await D.pickImage(P.s, { prefix: 'paint/', value: sketch(P.s.get('LoveDrawCfg', P.id)), title: '选择底稿', only: n => !/img_pen\d|img_aiyingsitan|img_konglong$/.test(n), nativeOnly: true }); if (!v) return; if (/^Mods/i.test(v)) throw Error('底稿仅支持原版图片。'); const img = v.split('/').pop(); P.s.edit('更换底稿', () => { P.s.set('LoveDrawCfg', P.id, 'img', img); P.s.set('LoveDrawCfg', P.id, 'video', videoOf(P, img)); }); },
    'lv-sex'(P, b) { const v = num(b.dataset.v), rows = arr(P.s.get('LoveDrawCfg', P.id).cond).filter(c => !(num(c[0]) === 1 && num(c[1]) === 99)); P.s.set('LoveDrawCfg', P.id, 'cond', v ? [[1, 99, v], ...rows] : rows, { key: null, label: '修改主角性别' }); },
  },
};

/* ── 祈福 ── 编号除以 100 是某位人物的，是这位恋人的留言；其余是路人祈福牌，可以没有署名 */
const lovers = (r, P) => !!P.s.ref('PersonCfg', Math.floor(num(r.id) / 100));
const signed = r => arr(r.names).filter(Boolean).length, seen = w => { const p = 1 - Math.exp(-(num(w) || 1) * 9 / 265); return Math.min(1, p); };
const wish = { tabs: [
    { id: 'tree', label: '祈福牌', about: '祈福树上可以翻看路人的祈福牌，也可以与恋人共同悬挂祈福牌。', table: 'LoveRibbonCfg', count: false, nameKey: null, list: { unit: '祈福牌', add: '新建祈福牌', glyph: 'flag', filter: (r, P) => !lovers(r, P), name: r => arr(r.names).filter(Boolean).join('、') || '无署名', note: r => strip(r.content), group: r => signed(r) > 1 ? '双人' : '单人', sort: (a, b) => signed(a) - signed(b) || num(a.id) - num(b.id), make: () => ({ names: ['路人'], content: '', content2: '', weight: 20, cond: [] }) },
      head: () => '<h2 class="b-name">祈福牌</h2>',
      edit(P, r, F) { const two = signed(r) > 1 || arr(r.names).length > 1; return sr.all(F.wrap('类型', `<span class="seg"><button type="button" data-do="lv-two" data-v="0" aria-pressed="${!two}" ${F.ro ? 'disabled' : ''}>单人</button><button type="button" data-do="lv-two" data-v="1" aria-pressed="${two}" ${F.ro ? 'disabled' : ''}>双人</button></span>`), F.group(F.text('names.0', two ? '左侧署名' : '署名', { max: 12 }), two ? F.text('names.1', '右侧署名', { max: 12 }) : ''), F.area('content', two ? '左侧内容' : '内容', { rows: 3 }), two ? F.area('content2', '右侧内容', { rows: 3 }) : '', F.num('weight', '出现权重', { slider: true, min: 0, max: 200, unit: '每回合约 ' + pct(seen(r.weight)), tip: '权重越大，每回合翻到该祈福牌的概率越高' }), F.cond('cond', '出现条件', { quick: often(r) })); },
      side: (P, r) => pane('祈福牌预览', plaque(r) + '<p class="fd-n solo">{1} 显示为主角姓名，{521} 显示为恋人姓名。每回合可翻看 3 次，每次 3 块。</p>') },
    { id: 'lover', label: '恋人留言', table: 'LoveRibbonCfg', count: false, nameKey: null, list: { unit: '留言', add: '新建留言', glyph: 'love', filter: lovers, name: r => strip(r.content) || '空白留言', group: (r, P) => who(P, Math.floor(num(r.id) / 100)), sort: (a, b) => num(a.id) - num(b.id), note: () => '',
        async make(P) { const npc = await pickPerson(P, '选择留言的恋人'); if (!npc) return null; const n = chain(P, 'LoveRibbonCfg', npc).length + 1; if (n > 99) throw Error('每位恋人最多 99 条留言。'); return { id: npc * 100 + n, names: [], content: '', content2: '', weight: 0, cond: [] }; }, copyId: (P, r) => { const npc = Math.floor(num(r.id) / 100); return npc * 100 + chain(P, 'LoveRibbonCfg', npc).length + 1; } },
      dropRow(P) { const id = P.id; if (P.s.native('LoveRibbonCfg', id)) { P.s.remove('LoveRibbonCfg', id); return P.draw(); } P.s.edit('删除留言', () => { P.s.remove('LoveRibbonCfg', id); closeGap(P, 'LoveRibbonCfg', [id]); }); if (!P.s.get('LoveRibbonCfg', id)) P.id = P.rowsOf(P.def, 'mine')[0]?.[0] ?? null; P.draw(); },
      head: (P, r) => head(P, Math.floor(num(r.id) / 100)), edit: (P, r, F) => sr.all(F.area('content', '留言', { rows: 4, ph: '共同祈福时显示在左侧' }), F.cond('cond', '出现条件', { quick: often(r) })),
      side: (P, r) => pane('祈福牌预览', plaque({ names: [who(P, Math.floor(num(r.id) / 100)), '主角'], content: r.content, content2: '玩家输入的内容' }) + '<p class="fd-n solo">每位恋人至少需要 1 条留言，否则会显示其他人物的留言。</p>') },
  ],
  acts: { 'lv-two'(P, b) { const n = arr(P.s.get('LoveRibbonCfg', P.id).names); P.s.set('LoveRibbonCfg', P.id, 'names', num(b.dataset.v) ? [n[0] || '路人', n[1] || '路人'] : [n[0] || '路人'], { key: null, label: '修改类型' }); } },
};
function plaque(r) { const two = arr(r.names).length > 1; return `<div class="plaque${two ? ' two' : ''}"><p>${esc(strip(r.content)) || '&nbsp;'}</p>${two ? `<b>${esc(r.names[0])}<br>${esc(r.names[1])}</b><p>${esc(strip(r.content2)) || '&nbsp;'}</p>` : `<b>${esc(arr(r.names)[0] || '')}</b>`}</div>`; }

/* 恋爱在游戏里是一整套系统：先表白，再由亲密度依次开放约会内容 */
const T = Object.fromEntries([...confess.tabs, ...dates.tabs, badminton, ...draw.tabs, ...wish.tabs, breakfast].map(t => [t.id, t]));
D.page('love', {
  tables: ['LoveVindicateRateCfg', 'LoveVindicateCfg', 'LoveActionCfg', 'ActionCfg', 'PersonAttrCfg', 'LovePhotoboothCfg', 'LoveBadmintonCfg', 'LoveBreakfastCfg', 'LoveDrawCfg', 'LoveRibbonCfg'], refs: ['FuncCfg', 'PersonCfg', 'PersonGrowCfg', 'ItemCfg', 'PersonStateCfg', 'EvtCfg'], about: '恋人的亲密度达到要求后，依次开放约会内容。',
  tabs: ['rate', 'gate', 'art', 'lover', 'breakfast', 'badminton', 'tree', 'booth', 'pen', 'words'].map(k => T[k]), acts: { ...confess.acts, ...dates.acts, ...draw.acts, ...wish.acts }, bind: dates.bind, check: confess.check,
  owner(P, t, id) { if (t === 'LoveRibbonCfg') { const r = P.s.get(t, id); return T[r && !signed(r) ? 'lover' : 'tree']; } return t === 'LoveDrawCfg' ? T[num(id) < 100 ? 'pen' : 'art'] : null; },
});
})();
