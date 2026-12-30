/* 电视、电影、新闻、看番 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, calendar: C, first, strip, sr } = D;
/* 新条目没有名称可填时，光标直接落在要写的第一处 */
const caret = (P, at) => requestAnimationFrame(() => requestAnimationFrame(() => P.root.querySelector(at)?.focus()));
const page = (title, body) => `<header class="b-hd"><h2 class="b-name">${title}</h2></header><div class="b-bd">${body}</div>`;

/* ── 电视 ── 播放条件平时就是“几年级播”，用一排年级按钮代替指令 */
const TV_TURN = [1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 23, 25, 27, 30, 33, 36, 39, 42, 45, 48, 51, 54, 57, 60];
const { gradeRow, gradesOf, gradeText } = D.bench;
const yearRow = r => Number(r?.[0]) === 2 && Number(r[1]) === 20;
/* 一个换台回合里能不能抽到：只算得出年级和年份，其余条件交给作者看 */
const passes = (cond, turn) => (cond || []).length > 0 && cond.every(r => gradeRow(r) ? gradesOf([r]).includes(C.grade(turn)) : yearRow(r) ? C.at(turn).year >= r[2] && C.at(turn).year <= r[3] : true);
D.page('television', {
  tables: ['TVCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg'], table: 'TVCfg', about: '家中电视每回合可观看一个节目，每年春季和秋季更新，每次从符合年级的节目中随机播出三个。',
  list: { unit: '节目', add: '新建节目', glyph: 'tv', name: r => r.name, note: r => [r.sub, gradeText(gradesOf(r.cond))].filter(Boolean).join(' · '), pic: (r, P) => D.pic(P.s, 'PersonAttrCfg', r.effect?.[0]?.[2], 'li-pic icon'), group: r => r.groupName || '其他', make: () => ({ name: '《新节目》', sub: '', groupName: '综合频道', cond: [[1, 12, 101, 1, 6]], effect: [[1, 1, 1, 2], [1, 1, 10, 1]], talks: [''] }) },
  edit(P, r, F) {
    const channels = [...new Set(Object.values(P.s.all('TVCfg')).map(x => x.groupName).filter(Boolean))];
    return sr.all(F.text('sub', '本集标题', { ph: '鼠标悬停在节目上时显示，可留空' }), F.drop('groupName', '频道', [...channels.map(c => [c, c]), ['-', '-'], ['@new', '自定义…']], { set: async (Q, id, v) => { if (v !== '@new') return Q.s.set('TVCfg', id, 'groupName', v, { key: null }); setTimeout(async () => { const n = await D.ask({ title: '频道名称', input: { placeholder: '例如：校园频道', max: 12 }, yes: '使用' }); if (n) Q.s.set('TVCfg', id, 'groupName', String(n).trim(), { key: null }); }); } }),
      F.grades('cond', '播放年级', { note: (r.cond || []).length ? '' : '<span class="bad">未选择年级，该节目不会播出。</span>' }),
      F.effect('effect', '观看后', { tip: '节目右侧图标取第一项', add: '添加属性', empty: '无属性变化', quick: (r.effect || []).length || F.ro ? [] : [['心情', [1, 1, 0, 2]], ['阅历', [1, 1, 10, 1]], ['智力', [1, 1, 1, 2]]] }), F.lines('talks', '主角台词', { tip: '观看后每次随机显示一句', ph: '输入观看后的感想', add: '添加台词' }));
  },
  side(P, r) {
    const turns = TV_TURN.filter(t => t >= 9), all = Object.values(P.s.all('TVCfg')), on = turns.filter(t => passes(r.cond, t)); let one = 1; const n = t => all.filter(x => passes(x.cond, t)).length; for (const t of on) one *= 1 - Math.min(1, 3 / Math.max(1, n(t)));
    return `<header class="b-hd"><h2>播出时段</h2></header><div class="b-bd"><div class="tv-say"><strong class="num">${on.length ? Math.round((1 - one) * 100) + '%' : '0%'}</strong><span>${on.length ? '单局内至少播出一次的概率' : '当前条件下无法被抽中'}</span></div><div class="turns">${turns.map(t => { const ok = on.includes(t), k = n(t); return `<div class="${ok ? 'on' : ''}"><span>${C.full(t)}</span><i style="--w:${ok ? Math.min(100, 300 / Math.max(1, k)) : 0}%"></i><b class="num">${ok ? Math.round(Math.min(1, 3 / k) * 100) + '%' : ''}</b></div>`; }).join('')}</div><p class="fd-n solo">每次更新节目时，有 9 至 13 个原版节目参与抽取。二年级春季前电视尚未开放。</p></div>`;
  },
});

/* ── 电影 ── 上映年份就是一切：当年和次年在映，前一年预告 */
const price = y => y <= 2001 ? 5 : y <= 2003 ? 8 : y <= 2005 ? 10 : y >= 2013 ? 25 : 12 + (y - 2006) * 2;
D.page('movies', {
  tables: ['MovieCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg'], table: 'MovieCfg', about: '电影院于 2004 年夏季开业。每部电影在上映当年及次年均可观看，前一年将在预告中展示。',
  list: { unit: '电影', add: '新建电影', glyph: 'film', name: r => r.name, note: r => `${Number(r.year) || 0} 年上映 · ￥${Number(r.prize) || 0}`, sort: (a, b) => a.year - b.year || a.id - b.id, group: r => (Number(r.year) || 0) + ' 年', make: () => ({ name: '新电影', year: 2010, prize: price(2010), effects: [[1, 1, 0, 20]], attrs: [0], cond: [], talks: [], icon: '' }) },
  on: { year(P, id, v) { const r = P.s.get('MovieCfg', id), old = Object.values(P.s.orig.MovieCfg).find(x => x.prize === r.prize); if (old) P.s.set('MovieCfg', id, 'prize', price(Number(v))); }, name(P, id, v) { if (/^《.*》$/.test(v)) P.s.set('MovieCfg', id, 'name', v.slice(1, -1)); } },
  after(P, r) { if (!r || P.readOnly || !P.s.mine('MovieCfg', P.id)) return; const want = [...new Set((r.effects || []).filter(e => Number(e[0]) === 1 && Number(e[1]) === 1).map(e => Number(e[2])))]; if (JSON.stringify(want) !== JSON.stringify((r.attrs || []).map(Number))) { const id = P.id; queueMicrotask(() => P.follow('MovieCfg', id, { attrs: want })); } },
  edit(P, r, F) {
    const y = Number(r.year) || 0, mates = Object.values(P.s.all('MovieCfg')).filter(x => Number(x.year) === y && x.id !== r.id);
    return sr.all(sr('year', '上映年份', `<div class="yr-b">${Array.from({ length: 12 }, (_, i) => 2003 + i).map(v => `<button type="button" data-do="put" data-at="${esc(F.at('year'))}" data-v="${v}" class="${v === y ? 'on' : v === y + 1 ? 'next' : v === y - 1 ? 'pre' : ''}" ${F.ro ? 'disabled' : ''}><b class="num">${v}</b><small>${v === y ? '首映' : v === y + 1 ? '在映' : v === y - 1 ? '预告' : ''}</small></button>`).join('')}</div>${mates.length > 1 ? `<p class="fd-n bad">该年份已有 ${mates.length} 部电影。售票处屏幕最多同时显示四部在映、两部预告，超出部分将无法展示。</p>` : y < 2003 ? `<p class="fd-n">当前上映年份为 ${y} 年，影院开业时已经下映。</p>` : ''}`, { cls: 'yr', hot: F.at('year') }),
      F.num('prize', '票价', { min: 0, step: 1, unit: '元', after: `<small>该年份原版票价为 ${price(y)} 元</small>` }),
      F.effect('effects', '观看后', { tip: '售票处屏幕将自动显示这些属性', empty: '无属性变化', quick: (r.effects || []).length || F.ro ? [] : [['心情', [1, 1, 0, 10]], ['阅历', [1, 1, 10, 10]], ['智力', [1, 1, 1, 10]]] }), F.cond('cond', '附加条件', { empty: '仅按年份上映' }));
  },
  side(P, r) {
    const y = Math.max(2004, Math.min(2013, P.ui.movieYear ?? Number(r.year))), all = Object.values(P.s.all('MovieCfg')), now = all.filter(x => x.year === y || x.year === y - 1), soon = all.filter(x => x.year === y + 1), line = (x, last) => `<div class="${x.id === r.id ? 'me' : ''}"><span>${esc(x.name)}</span><span>${esc((x.attrs || []).map(e => P.name('PersonAttrCfg', e) + '+').join('、'))}</span><span class="num">￥${x.prize}</span><span class="num">${last}</span></div>`;
    return `<header class="b-hd"><h2>售票处屏幕</h2></header><div class="b-bd"><div class="seg wrap">${Array.from({ length: 10 }, (_, i) => 2004 + i).map(v => `<button type="button" data-do="movie-year" data-v="${v}" aria-pressed="${v === y}">${v}</button>`).join('')}</div><div class="screen"><h4>正在热映</h4>${now.map(x => line(x, x.year === y ? '映至次年' : '当年下映')).join('') || '<p>暂无在映电影</p>'}<h4>即将上映</h4>${soon.map(x => line(x, x.year + ' 年')).join('') || '<p>暂无预告</p>'}</div></div>`;
  },
  acts: { 'movie-year'(P, b) { P.ui.movieYear = Number(b.dataset.v); P.paint(); } },
});

/* ── 新闻 ── 编号就是“第几回合的第几条”，断号就读不到，所以排号全部自动 */
const NTYPE = [[0, '热门'], [2, '明星'], [3, '影视'], [4, '科技'], [5, '体育'], [6, '游戏'], [7, '动漫'], [8, '国际']], roundOf = id => Math.floor(Number(id) / 100);
const newsIds = (s, r) => { const out = []; for (let i = r * 100 + 1; s.get('NewsCfg', i); i++) out.push(i); return out; };
/* 搬家：换编号时评论的编号也跟着走 */
function moveNews(s, from, to) { const row = structuredClone(s.get('NewsCfg', from)); s.remove('NewsCfg', from); row.comments = (row.comments || []).map((c, i) => { const old = s.get('NewsCommentCfg', c); if (!old || !s.mine('NewsCommentCfg', c) || roundOf(c) !== Number(from)) return c; const id = to * 100 + i + 1; s.remove('NewsCommentCfg', c); s.add('NewsCommentCfg', old, id); return id; }); row.id = to; row.round = roundOf(to); s.add('NewsCfg', row, to); }
/* 中间空出来的号补上，后面的往前挪 */
function closeGap(s, r) { const mine = Object.keys(s.local('NewsCfg')).map(Number).filter(i => roundOf(i) === r && !s.native('NewsCfg', i)).sort((a, b) => a - b); for (const id of mine) { const free = newsIds(s, r).length + r * 100 + 1; if (free < id) moveNews(s, id, free); } }
D.page('news', {
  /* 评论中回车到下一条，最后一行输入即新增 */
  bind(P) { P.root.addEventListener('studio-take', e => { if (!e.target.matches('[data-newsay]')) return; const held = document.activeElement === e.target; P.def.acts['news-comment'](P); if (held) P.root.querySelector('[data-newsay]')?.focus(); }); P.root.addEventListener('keydown', e => { const n = e.target; if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229 || !n.matches?.('.cm textarea')) return; e.preventDefault(); if (n.matches('[data-newsay]')) { if (n.value.trim()) P.root.querySelector('[data-do=news-comment]').click(); return; } const all = [...P.root.querySelectorAll('.cm textarea')]; all[all.indexOf(n) + 1]?.focus(); }); },
  tables: ['NewsCfg', 'NewsCommentCfg', 'NewsTypeCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg'], table: 'NewsCfg', about: '每回合均有一条热门新闻。高一冬季前通过报纸查看，购买智能手机后改为在手机上查看，并支持显示配图与评论。',
  tabs: [{
    id: 'news', label: '新闻', table: 'NewsCfg', nameKey: 'big', namePh: '新闻标题', noUsageCheck: true,
    list: { unit: '新闻', add: '撰写新闻', name: r => r.big, note: r => [NTYPE.find(t => t[0] === Number(r.type))?.[1], strip(r.content || '').slice(0, 30)].filter(Boolean).join(' · '), group: r => C.full(roundOf(r.id)), sort: (a, b) => a.id - b.id, make(P) { const r = P.id ? roundOf(P.id) : 46, s = P.s; return { id: r * 100 + newsIds(s, r).length + 1, round: r, big: '', type: 0, content: '', img: '', comments: [], cond: [], effects: [[1, 22, 10, 1]] }; }, copyId: (P, r) => { const n = roundOf(r.id); return n * 100 + newsIds(P.s, n).length + 1; }, copied(P, id) { P.s.set('NewsCfg', id, 'comments', []); }, removed(P, ids) { for (const i of ids) closeGap(P.s, roundOf(i)); const kept = new Set(Object.values(P.s.all('NewsCfg')).flatMap(r => r.comments || [])); for (const c of Object.keys(P.s.local('NewsCommentCfg'))) if (!kept.has(Number(c)) && ids.some(i => roundOf(c) === Number(i))) P.s.remove('NewsCommentCfg', c); } },
    edit(P, r, F) {
      const round = roundOf(r.id), paper = round < 46, n = strip(r.content || '').length, imgs = P.names.imgs; if (!imgs) { P.names.imgs = []; D.api('bench-art?prefix=news_img').then(v => { P.names.imgs = v.names.map(x => x.split('/').pop()); P.paint(); }).catch(() => {}); }
      const dis = F.ro ? 'disabled' : '', mark = [P.brief('cond', r.cond, 2) || '始终刊登', (r.effects || []).length && '阅读后' + P.brief('effect', r.effects, 2)].filter(Boolean).join('，');
      const say = (c, i) => { const G = P.form('NewsCommentCfg', c, F.ro), x = P.s.get('NewsCommentCfg', c); return x ? `<div class="cm" data-key="c${i}"><input data-set="${esc(G.at('username'))}" data-kind="text" value="${esc(x.username || '')}" placeholder="网名" aria-label="网名" ${dis}><textarea rows="1" data-set="${esc(G.at('content'))}" data-kind="text" placeholder="输入评论内容" ${dis}>${esc(x.content || '')}</textarea><span class="nb"><input class="nb-i" data-set="${esc(G.at('thumbs'))}" data-kind="num" value="${x.thumbs ?? 0}" aria-label="点赞数" ${dis}><small>赞</small></span>${F.ro ? '<i></i>' : `<button type="button" class="icon-button bare" data-do="news-uncomment" data-i="${i}" aria-label="删除">${ico('x')}</button>`}</div>` : ''; };
      return sr.all({ key: 'form' }, sr('round', '刊登回合', `<div class="nw-t"><b>${C.full(round)}</b>${P.strip({ at: F.ro ? '' : 'round', from: round, to: round, single: true, ro: F.ro })}</div>`), F.seg('type', '版面', NTYPE, { tip: '热门新闻必定显示，同一回合存在多条时随机抽取一条；其他版面仅限在手机中订阅了该分类的玩家可见', note: paper && Number(r.type) ? '<span class="bad">当前回合玩家尚未拥有手机，无法查看分类新闻，需改为热门版面或调整至第 47 回合之后。</span>' : '' }),
        F.area('content', '正文', { rows: 4, ph: paper ? '报纸新闻建议两至三句' : '输入新闻正文', note: paper && n > 80 ? `<span class="bad">${n} 字，报纸版面空间有限，超过 80 字会导致字号大幅缩小。</span>` : `${n} 字` }),
        paper ? '' : sr('img', '配图', `<div class="nimg"><button type="button" data-do="news-img" data-v="" class="${r.img ? '' : 'on'}" ${dis}>无配图</button>${(imgs || []).map(k => `<button type="button" data-do="news-img" data-v="${esc(k)}" class="${r.img === k ? 'on' : ''}" ${dis}>${D.img(['news_img/' + k])}</button>`).join('')}</div>`, { tip: '仅支持使用原版图片，自定义图片无法在游戏中显示' }))
        + (paper ? '' : `<div class="sec" data-key="s-say">评论<small>${(r.comments || []).length} 条</small></div><div data-key="say">${(r.comments || []).map(say).join('')}${F.ro ? '' : `<div class="cm new" data-key="new"><button type="button" class="tb-add" data-do="news-comment">${ico('plus')}添加评论</button><textarea rows="1" data-ui="news${r.id}" data-newsay placeholder="输入评论内容，按回车键添加" aria-label="下一条评论">${esc(P.ui['news' + r.id] || '')}</textarea></div>`}</div>`)
        + `<details class="raw" data-key="more" data-ui-open="newsMore" ${P.ui.newsMore ?? (r.cond || []).length ? 'open' : ''}><summary>刊登条件和阅读奖励<small>${esc(mark)}</small></summary>${sr.all(F.cond('cond', '刊登条件', { empty: '始终刊登' }), F.effect('effects', '阅读奖励', { tip: '需玩家获得“新闻爱好者”后方可生效' }))}</details>`;
    },
    side(P, r) { const round = roundOf(r.id), paper = round < 46, hot = newsIds(P.s, round).filter(i => Number(P.s.get('NewsCfg', i).type) === 0).length; return `<header class="b-hd"><h2>${paper ? '报纸' : '手机'}</h2></header><div class="b-bd">${paper ? `<div class="paper"><small>${C.text(round)}</small><h4>${esc(r.big || '新闻标题')}</h4><p>${esc(r.content || '')}</p></div>` : `<div class="phone"><h4>${esc(r.big || '新闻标题')}</h4>${r.img ? D.img(['news_img/' + r.img], '', false) : ''}<p>${esc(r.content || '')}</p>${(r.comments || []).length ? '<h5>热门评论</h5>' : ''}${(r.comments || []).map(c => P.s.get('NewsCommentCfg', c)).filter(Boolean).map(x => `<div><b>${esc(x.username)}</b><i class="num">${x.thumbs}</i><span>${esc(x.content)}</span></div>`).join('')}</div>`}${Number(r.type) === 0 ? `<p class="fd-n solo">${hot > 1 ? `本回合共有 ${hot} 条热门新闻，每条出现概率为 ${Math.round(100 / hot)}%。若需确保必定显示，可直接修改对应的原版条目。` : '本回合仅有此条热门新闻，必定显示。'}</p>` : ''}</div>`; },
    acts: {
      'news-img'(P, b) { P.s.set('NewsCfg', P.id, 'img', b.dataset.v, { key: null }); },
      'news-comment'(P) { const s = P.s, id = Number(P.id), box = P.root.querySelector('[data-newsay]'), content = (box?.value || '').trim(); if (box) box.value = P.ui['news' + id] = ''; s.edit('添加评论', () => { let c = id * 100 + 1; while (s.get('NewsCommentCfg', c)) c++; s.add('NewsCommentCfg', { username: ['路过的', '小透明', '吃瓜群众', '夜猫子', '同桌的你', '隔壁班'][c % 6], content, thumbs: 300 + c % 7 * 130 }, c); s.list('NewsCfg', id, 'comments', l => l.push(c)); }); requestAnimationFrame(() => requestAnimationFrame(() => (content ? P.root.querySelector('[data-newsay]') : [...P.root.querySelectorAll('.cm:not(.new) textarea')].at(-1))?.focus())); },
      'news-uncomment'(P, b) { const s = P.s, id = P.id, c = s.value('NewsCfg', id, 'comments')[Number(b.dataset.i)]; s.edit('删除评论', () => { s.list('NewsCfg', id, 'comments', l => l.splice(Number(b.dataset.i), 1)); if (s.mine('NewsCommentCfg', c)) s.remove('NewsCommentCfg', c); }); },
    },
    cal: { round(P, a) { const s = P.s, from = Number(P.id), old = roundOf(from); if (a === old || s.native('NewsCfg', from)) return; const to = a * 100 + newsIds(s, a).length + 1; moveNews(s, from, to); closeGap(s, old); P.id = to; } },
  }, {
    id: 'types', label: '订阅分类', table: 'NewsTypeCfg', fixed: true, count: false, list: false,
    edit: P => page('订阅分类', P.grid('NewsTypeCfg', [{ k: 'title', label: '分类', kind: 'text' }, { k: 'effect', label: '订阅后每回合效果', flex: 2, show: (r, id) => Number(id) === 0 ? '<span class="note">固定显示，无加成</span>' : gain(P, 'NewsTypeCfg', id, 'effect', [1, 11]) }], { note: '玩家最多订阅三个分类。原版每回合增幅为 0.5 至 1，不宜设置过高。列表左侧竖牌为含字图片，修改名称后图片文字不会随之变更。', remove: false })),
  }],
});
/* 小表格里的“属性 + 数值”：只允许一种效果写法 */
function gain(P, t, id, path, head) { const list = P.s.value(t, id, path) || [], ro = P.readOnly; return `<span class="chips">${list.map((e, i) => `<span class="chip"><button type="button" class="tk" data-do="gain-attr" data-at="${t}|${id}|${path}.${i}" ${ro ? 'disabled' : ''}>${D.pic(P.s, 'PersonAttrCfg', e[2], 'tk-pic')}${esc(P.name('PersonAttrCfg', e[2]))}</button><input class="tk-n up" data-set="${t}|${id}|${path}.${i}.3" data-kind="${head[1] === 10 ? 'pct' : 'num'}" value="${head[1] === 10 ? D.logic.fix(e[3] * 100) : D.logic.fix(e[3])}" style="width:6ch" ${ro ? 'disabled' : ''}>${head[1] === 10 ? '%' : ''}${ro || list.length < 2 ? '' : `<button type="button" data-do="cut" data-at="${t}|${id}|${path}" data-i="${i}" aria-label="移除">${ico('x')}</button>`}</span>`).join('')}${ro ? '' : `<button type="button" class="chip add" data-do="gain-add" data-at="${t}|${id}|${path}" data-head="${head.join(',')}">${ico('plus')}</button>`}</span>`; }
Object.assign(D.bench.acts, {
  async 'gain-attr'(P, b) { const [t, id, path] = D.bench.split(b.dataset.at), v = await D.pickRecord(P.s, 'PersonAttrCfg', { value: P.s.value(t, id, path + '.2') }); if (v !== null && v !== undefined) P.s.set(t, id, path + '.2', v, { key: null }); },
  async 'gain-add'(P, b) { const [t, id, path] = D.bench.split(b.dataset.at), head = b.dataset.head.split(',').map(Number), v = await D.pickRecord(P.s, 'PersonAttrCfg', {}); if (v !== null && v !== undefined) P.s.list(t, id, path, l => l.push([...head, v, head[1] === 10 ? .1 : 1])); },
});
D.gain = gain;

/* ── 看番 ── */
const ATYPE = P => [1, 2, 3, 4].map(i => [i, P.s.get('AnimationTypeCfg', i)?.name || '类型 ' + i]);
D.page('anime', {
  tables: ['AnimationCfg', 'AnimationWifeCfg', 'AnimeConCfg', 'AnimeKzoneContentCfg', 'AnimationTypeCfg', 'AnimationRankCfg', 'AnimationCostCfg', 'AnimeMarkCntCfg', 'AnimeConExpCfg'], refs: ['PersonAttrCfg', 'PersonStateCfg', 'EvtCfg'], about: '初一后通过探索解锁看番功能。每观看一集消耗 10 点精力，观看后提升二次元浓度。',
  tabs: [{
    id: 'anime', label: '番剧', table: 'AnimationCfg',
    list: { unit: '番剧', add: '新建番剧', name: r => r.name, note: (r, P) => `${ATYPE(P).find(t => t[0] === Number(r.type))?.[1] || '无类型'} · ${Number(r.time) || 0} 年起`, badge: r => Number(r.level) === 3 ? '<em class="tag hot">神作</em>' : '', group: (r, P) => ATYPE(P).find(t => t[0] === Number(r.type))?.[1], make: () => ({ name: '新番', type: 1, level: 1, time: 2007, weight: 10, effect: [[1, 1, 10, 4]] }) },
    on: { name(P, id, v) { if (/^《.*》$/.test(v)) P.s.set('AnimationCfg', id, 'name', v.slice(1, -1)); } },
    edit(P, r, F) { return sr.all(F.seg('type', '类型', ATYPE(P), { tip: '海报按类型自动匹配，与玩家喜欢的类型一致时更易搜到' }), F.seg('level', '级别', [[1, '普通，两集'], [3, '神作，三集，奖励翻倍']], { value: Number(r.level) === 3 ? 3 : 1 }), F.num('time', '开放年份', { slider: 1, min: 2007, max: 2013, tip: '从该年份起可搜索到' }), F.num('weight', '搜索权重', { slider: 1, min: 1, max: 30, tip: '原版均为 10' }), F.effect('effect', '看完奖励', { empty: '无奖励', quick: (r.effect || []).length || F.ro ? [] : [['动力', [1, 1, 301, 4]], ['心情', [1, 1, 0, 4]], ['智力', [1, 1, 1, 4]]] })); },
    side(P, r) { const all = Object.values(P.s.all('AnimationCfg')).filter(x => Number(x.time) <= 2013), pool = y => all.filter(x => Number(x.time) <= y), w = Number(r.weight) || 0; return `<header class="b-hd"><h2>搜索概率</h2></header><div class="b-bd"><div class="turns">${[2007, 2008, 2009, 2010, 2011, 2012, 2013].map(y => { const p = pool(y), sum = p.reduce((n, x) => n + (Number(x.weight) || 0), 0), ok = y >= r.time; return `<div class="${ok ? 'on' : ''}"><span>${y} 年，池中共 ${p.length} 部</span><i style="--w:${ok ? Math.min(100, w / sum * 100 * 8) : 0}%"></i><b class="num">${ok && sum ? (w / sum * 100).toFixed(1) + '%' : ''}</b></div>`; }).join('')}</div><p class="fd-n solo">每次搜索可获得两至三部，看过的番剧不再出现，搜索概率随之逐步提高。</p></div>`; },
  }, {
    id: 'con', label: '漫展展区', table: 'AnimeConCfg', about: '二次元浓度达到 5 级后，寒暑假期间可参加一次漫展，单日最多游览六个展区。',
    list: { unit: '展区', add: '新建展区', name: r => r.name, note: (r, P) => P.name('EvtCfg', r.evtId), make: () => ({ name: '新展区', evtId: 0 }) },
    edit: (P, r, F) => sr.all(F.pick('evtId', '播放的事件', 'EvtCfg', { empty: '选择事件', clear: false, note: '触发时机需选择“特殊场合 › 漫展”且不设触发条件，否则会自动触发。末句对话需包含离开选项，否则会循环播放该句。游览展区增减的体力与印象需配置在各句对话的效果中。' })),
  }, {
    id: 'wife', label: '本命性格', table: 'AnimationWifeCfg', list: { unit: '性格', add: '新建性格', name: r => r.name, note: (r, P) => P.brief('effect', r.effect, 2), make: () => ({ name: '新性格', effect: [[1, 10, 1, .1]] }) },
    edit: (P, r, F) => sr.all(F.effect('effect', '永久加成', { tip: '玩家为本命角色选定性格后不可更改，对应加成永久生效。原版为单项属性获取 +10%，或每回合 +5', empty: '无加成', quick: (r.effect || []).length || F.ro ? [] : [['属性获取率', [1, 10, 1, .1]], ['每回合属性', [1, 11, 1, 5]]] })),
  }, {
    id: 'share', label: '安利文案', table: 'AnimeKzoneContentCfg', nameKey: null, list: { unit: '文案', add: '新建文案', name: r => strip(r.txt), note: (r, P) => `${ATYPE(P).find(t => t[0] === Number(r.type))?.[1] || '无类型'} · 情商 ${Number(r.eqLvl) || 0} 级`, group: r => '情商 ' + (Number(r.eqLvl) || 0) + ' 级起', sort: (a, b) => a.eqLvl - b.eqLvl || a.type - b.type, make: () => ({ eqLvl: 6, type: 1, txt: '强烈推荐《{0}》！', thumbCnt: [10, 15], thumb: [], comments: [] }), added: P => caret(P, '[data-set$="|txt"]') },
    edit: (P, r, F) => sr.all(F.area('txt', '文案内容', { rows: 4, tip: '{0} 将替换为番剧名称，可多次使用，书名号需手动填写' }), F.seg('type', '番剧类型', ATYPE(P)), F.seg('eqLvl', '所需情商', [6, 7, 8, 9, 10].map(n => [n, n + ' 级']), { tip: '等级越高文笔越佳，生效时自动选用玩家满足条件的最高档位' }), sr('thumbs', '点赞数', [F.num('thumbCnt.0', '最低', { min: 1 }), F.num('thumbCnt.1', '最高', { min: 2 })], { tip: '点赞数越多，心情与热情增幅越高' }), F.picks('thumb', '点赞人物', 'PersonCfg', { max: 5, empty: '选择人物，最多显示五位' }), F.picks('comments', '初始评论', 'KZoneCommentCfg', { empty: '选择评论' })),
  }, {
    id: 'grow', label: '成长数值', list: false, count: false, fixed: true,
    edit(P) {
      const four = Number(P.s.value('AnimationRankCfg', 4, 'target')) || 130;
      return page('成长数值', P.grid('AnimationTypeCfg', [{ k: 'name', label: '类型', kind: 'text' }, { k: 'effect', label: '单集观看效果', flex: 2, show: (r, id) => gain(P, 'AnimationTypeCfg', id, 'effect', [1, 1]) }], { head: '四种类型', note: '神作按两倍计算，若为玩家喜欢的类型则额外增加一半。', remove: false })
        + P.grid('AnimationRankCfg', [{ k: 'id', label: '等级', flex: .5, show: r => r.id + ' 级' }, { k: 'id', label: '解锁', flex: 1.6, show: r => ['', '选择喜欢的类型', '重温神作', '设定本命角色', '标记和安利神作', '参加漫展'][r.id] || '' }, { k: 'target', label: '所需二次元浓度', bar: 1 }], { head: '二次元浓度', note: '普通番剧看完后 +5，神作 +10。每级所需数值须至少高于上一级 10。', remove: false })
        + P.grid('AnimeMarkCntCfg', [{ k: 'id', label: '次数', flex: .6, show: r => '第 ' + r.id + ' 次' }, { k: 'need', label: '超出 4 级的数值', bar: 1 }, { k: 'id', label: '合计浓度', show: r => `<span class="num">${four + (Number(r.need) || 0)}</span>` }], { head: '神作标记次数', add: '添加标记机会', remove: false })
        + P.grid('AnimationCostCfg', [{ k: 'id', label: '搜番次数', flex: .8, show: r => '第 ' + r.id + ' 次' }, { k: 'costs.0', label: '寻求安利的信任消耗' }, { k: 'cnts.0', label: '获取部数', flex: .7 }, { k: 'costs.1', label: '搜索番剧的精力消耗' }, { k: 'cnts.1', label: '获取部数', flex: .7 }], { head: '搜番消耗', note: '寻求安利的第二部必为神作，因此至少填写 2。寒暑假期间精力消耗重新计算。', add: '添加档位', remove: false })
        + P.grid('AnimeConExpCfg', [{ k: 'name', label: '评价', kind: 'text' }, { k: 'target', label: '所需印象', bar: 1 }, { k: 'effect', label: '离场奖励', flex: 2, show: (r, id) => gain(P, 'AnimeConExpCfg', id, 'effect', [1, 1]) }], { head: '漫展评价', note: '第一档须为 0，仅按最终达到的档位发放奖励。', remove: false }));
    },
    grow: { AnimeMarkCntCfg(P) { const ids = Object.keys(P.s.all('AnimeMarkCntCfg')).map(Number), n = Math.max(...ids); return { id: n + 1, need: Number(P.s.value('AnimeMarkCntCfg', n, 'need')) + 30 }; }, AnimationCostCfg(P) { const n = Math.max(...Object.keys(P.s.all('AnimationCostCfg')).map(Number)), r = P.s.get('AnimationCostCfg', n); return { id: n + 1, costs: r.costs.map(x => x + 10), cnts: r.cnts.slice() }; } },
  }],
});
})();
