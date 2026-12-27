/* 工作画面：助手每改一处，就把那件东西照游戏里的样子摆出来，改过的地方亮起来。
   对话直接在小舞台上演一遍，短信出现在手机里，人物立在光盘上；下面一排是走过的每一步，点哪一步看哪一步，也能从头回放 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, morph } = D, L = D.logic, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [], wait = ms => new Promise(r => setTimeout(r, ms));
const calm = () => D.state.get('motion', true) === false || matchMedia('(prefers-reduced-motion: reduce)').matches;
let host = null,api = null,S = null,store = null,storeFor = null,stage = null,steps = [],at = -1,follow = true,turn = 0,replay = false,scene = null;

/* ── 步骤 ── 对话里每个改过东西的操作算一步；一步里按内容分成几张画面 */
const VERB = { add: '新增', edit: '修改', cut: '删除' }, TALK = new Set(['TalkCfg', 'OptionCfg']), eventOf = r => r.table === 'EvtCfg' ? num(r.id) : Math.floor(num(r.id) / (r.table === 'OptionCfg' ? 100 : 1000));
const KIND = { EvtCfg: 'story', TalkCfg: 'story', OptionCfg: 'story', PersonCfg: 'person', PhoneMsgCfg: 'phone', KZoneContentCfg: 'post', KZoneCommentCfg: 'post', BgCfg: 'picture', CGCfg: 'picture', ModFaceCfg: 'picture', KZoneAvatarCfg: 'picture', AudioCfg: 'sound' }, ICON = { story: 'story', person: 'people', phone: 'phone', post: 'star', picture: 'image', sound: 'music', record: 'edit' };
function shots(item, i) {
  const out = [], by = new Map(); for (const r of item.work) { const kind = KIND[r.table] || 'record', key = kind === 'story' ? 'story' + eventOf(r) : kind === 'phone' || kind === 'post' ? kind : r.table + r.id; if (!by.has(key)) { by.set(key, { key: i + '.' + key, item: i, kind, rows: [], name: '' }); out.push(by.get(key)); } by.get(key).rows.push(r); }
  for (const s of out) { const main = s.rows.find(r => !TALK.has(r.table)) || s.rows[0]; s.main = main; s.verb = main.verb; s.event = s.kind === 'story' ? eventOf(s.rows[0]) : 0; s.name = s.kind === 'story' ? titleOf(s) : main.name || D.tableLabel(main.table); s.note = noteOf(s); }
  return out;
}
/* 只改了台词时，名字用所在事件的 */
const titles = new Map(), titleOf = s => { const e = s.rows.find(r => r.table === 'EvtCfg'); if (e?.name) titles.set(s.event, e.name); return titles.get(s.event) || window.DeskShell?.records?.find(r => r[0] === 'EvtCfg' && num(r[1]) === s.event)?.[2] || s.main.name || '对话'; };
const noteOf = s => { if (s.kind !== 'story') return VERB[s.verb] + (s.rows.length > 1 ? ' ' + s.rows.length + ' 项' : ''); const n = (t, v) => s.rows.filter(r => r.table === t && r.verb === v).length, bits = [[n('TalkCfg', 'add'), '新增', '句'], [n('TalkCfg', 'edit'), '修改', '句'], [n('TalkCfg', 'cut'), '删除', '句'], [n('OptionCfg', 'add'), '新增', '选项']].filter(x => x[0]); return bits.slice(0, 2).map(([k, v, u]) => u === '选项' ? `${k} 个选项` : `${v} ${k} ${u}`).join('，') || VERB[s.verb]; };
const collect = () => S.items.flatMap((x, i) => x.k === 'tool' && x.work?.length ? shots(x, i) : []);

/* ── 字段说成话 ── */
const LISTS = { condition: 'cond', cond: 'cond', demand: 'cond', precondition: 'cond', check: 'cond', unlock: 'cond', appearCond: 'cond', unlockCond: 'cond', interactCond: 'cond', effect: 'effect', effects: 'effect', reward: 'effect', effect2: 'effect', usingEffect: 'effect' };
const REFS = { npc: 'PersonCfg', roleId: 'PersonCfg', person: 'PersonCfg', bg: 'BgCfg', map: 'MapCfg', item: 'ItemCfg' };
function say(r, f, v) {
  if (v === undefined || v === null || v === '') return '（空）'; const list = LISTS[f];
  if (list && Array.isArray(v) && v.length && Array.isArray(v[0])) { try { return L.brief(store, list, v, 4) || '（空）'; } catch { /* 认不出的写法按原样显示 */ } }
  if (f === 'gender') return ['未设置', '男', '女'][num(v)] || '未设置';
  if (f === 'type' && r.table === 'EvtCfg') { const name = (t, id) => { t = t.split(' / ')[0]; store.need(t); return D.nameOf(store.ref(t, id)) || ''; }; try { return D.events.say({ s: { doc: { actionEvents: {}, actions: {}, giftEvents: {} } }, name }, r.row); } catch { return D.events.find(D.events.kindOf(r.row))[1][1]; } }
  if (REFS[f] && num(v) > 0) { store.need(REFS[f]); const n = store.ref(REFS[f], v); if (n) return D.nameOf(n); }
  if (Array.isArray(v)) return v.flat(3).filter(x => x !== '' && x !== null).slice(0, 12).join('、') || '（空）'; if (typeof v === 'object') return Object.keys(v).length + ' 项'; if (typeof v === 'boolean') return v ? '是' : '否'; return D.strip(String(v)).slice(0, 160);
}
const HIDE = new Set(['id', 'nextTalk', 'nextTalk2', 'talkId', 'studioLighting', 'metadata']), label = (r, f) => r.labels?.[f] || f;
function facts(r, max = 9) {
  const edit = r.verb === 'edit', list = (edit ? r.fields : Object.keys(r.row || {}).filter(f => { const v = r.row[f]; return !(v === null || v === '' || v === 0 || v === false || Array.isArray(v) && !v.flat(3).some(x => x !== '' && x !== null) || typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length); })).filter(f => !HIDE.has(f) && r.labels?.[f]);
  return list.slice(0, max).map((f, i) => `<div class="wk-f" style="--i:${i}"><span>${esc(label(r, f))}</span><p>${edit && r.was && f in r.was ? `<s>${esc(say(r, f, r.was[f]))}</s>` : ''}<b>${esc(say(r, f, r.row?.[f]))}</b></p></div>`).join('') + (list.length > max ? `<div class="wk-f"><span></span><p>另有 ${list.length - max} 项</p></div>` : '');
}

/* ── 剧情 ── 小舞台加剧本。舞台用的是编辑器里同一套演出 */
async function data() { const p = api.project(); if (storeFor !== p?.id || !store) { storeFor = p?.id; store = await D.Store.open(p, [], ['PersonCfg', 'BgCfg', 'CGCfg', 'ModFaceCfg']); store.onChange = () => { if (at < 0 || !host) return; if (steps[at]?.kind !== 'story') return paint(); const v = host.querySelector('.wk-v'); if (scene && v.querySelector('.wk-story')) morph(v, storyHTML(steps[at], scene, num(v.querySelector('.wk-l.on')?.dataset.line))); }; } return store; }
const who = t => arr(t.roleIds).filter(x => num(x) >= 0), nameOf = id => num(id) === 0 ? '主角' : D.nameOf(store.ref('PersonCfg', id)) || '人物 ' + id, speaker = t => t.roleName || who(t).map(nameOf).join('、') || '旁白';
function order(sc) { const out = [], seen = new Set(), go = id => { id = num(id); while (id && sc.talks[id] && !seen.has(id)) { seen.add(id); out.push(id); const t = sc.talks[id]; for (const o of arr(t.option)) for (const k of [...arr(sc.options[o]?.talkId), ...arr(sc.options[o]?.talkId2)]) go(k); for (const k of arr(t.nextTalk2)) go(k); id = num(arr(t.nextTalk)[0]); } }; for (const id of arr(sc.event?.talkId)) go(id); for (const id of Object.keys(sc.talks).map(Number).sort((a, b) => a - b)) go(id); return out; }
function lines(shot, sc, now) {
  const lit = new Map(shot.rows.map(r => [r.table + r.id, r.verb]));
  return sc.order.map((id, n) => { const t = sc.talks[id], v = lit.get('TalkCfg' + id); return `<div class="wk-l${v ? ' lit' : ''}${id === now ? ' on' : ''}" data-key="l${id}" data-line="${id}"><i class="num">${n + 1}</i>${who(t)[0] >= 0 ? D.pic(store, 'PersonCfg', who(t)[0], 'li-pic round') || '<i class="li-pic round"></i>' : '<i class="li-pic round"></i>'}<p><strong>${esc(speaker(t))}</strong>${esc(D.strip(t.content || '') || (num(arr(t.screenEffect)[0]) === 4015 ? 'CG 画面' : '……'))}</p></div>${arr(t.option).map(o => sc.options[o] ? `<div class="wk-o${lit.has('OptionCfg' + o) ? ' lit' : ''}" data-key="o${o}">${ico('branch')}<span>${esc(D.strip(sc.options[o].content || ''))}</span>${arr(sc.options[o].effect).length ? `<small>${esc(L.brief(store, 'effect', sc.options[o].effect, 2))}</small>` : ''}</div>` : '').join('')}`; }).join('');
}
function storyHTML(shot, sc, now) {
  const e = sc.event, r = shot.rows.find(x => x.table === 'EvtCfg'), gone = shot.rows.filter(x => x.verb === 'cut');
  return `<div class="wk-story"><div class="wk-set" data-keep data-key="set"></div><div class="wk-s"><header><strong>${esc(D.strip(e?.title || '') || shot.name)}</strong>${e ? `<small>${esc(say({ table: 'EvtCfg', row: e }, 'type', e.type))}${arr(e.condition).length ? ' · ' + esc(L.brief(store, 'cond', e.condition, 3)) : ''}</small>` : ''}</header>${r?.verb === 'edit' ? `<div class="wk-fs">${facts(r, 5)}</div>` : ''}<div class="wk-ls">${lines(shot, sc, now)}</div>${gone.length ? `<p class="wk-cut">已删除 ${gone.length} 项</p>` : ''}</div></div>`;
}
/* 台词一个字一个字出来；赶进度时直接显示完 */
async function type(my) { const total = stage?.size || 0; if (!total || calm()) return; const step = Math.max(1, Math.round(total / 26)); for (let i = 0; i < total; i += step) { if (my !== turn) return; stage.type(i); await wait(26); } if (my === turn) stage?.type(null); }
async function act(shot, my) {
  await data(); if (my !== turn) return; const got = await api.call('/scene?' + new URLSearchParams({ session: S.sid, event: shot.event })).catch(() => null); if (my !== turn) return;
  const sc = scene = got?.talks ? got : { event: null, talks: {}, options: {} }; for (const r of shot.rows) if (r.table === 'TalkCfg' && r.verb !== 'cut' && !sc.talks[r.id]) sc.talks[r.id] = r.row; sc.order = order(sc); await Promise.all([L.ready(), store.need('PersonCfg', 'BgCfg', 'CGCfg', 'ModFaceCfg')]); if (my !== turn) return;
  morph(host.querySelector('.wk-v'), storyHTML(shot, sc, 0)); const box = host.querySelector('.wk-set'), changed = new Set(shot.rows.filter(r => r.table === 'TalkCfg' && r.verb !== 'cut').map(r => num(r.id))); let play = sc.order.filter(id => changed.has(id)); if (!play.length) play = sc.order.slice(0, 1);
  // 舞台放在里面一层：外层会随页面重画，里层不动
  if (box && window.STUDIO_SIDE_STAGE && (!stage || stage.host !== box)) { stage?.dispose(); const inner = document.createElement('div'); inner.className = 'wk-stage'; box.replaceChildren(inner); stage = window.STUDIO_SIDE_STAGE(inner); stage.host = box; }
  const doc = { talks: sc.talks, options: sc.options, events: sc.event ? { [shot.event]: sc.event } : {}, persons: store.refRows('PersonCfg'), backgrounds: store.refRows('BgCfg'), cgs: store.refRows('CGCfg'), faces: store.refRows('ModFaceCfg'), branchFolders: {}, papers: {}, protagonistGender: 1 };
  for (const [i, id] of play.entries()) {
    if (my !== turn) return; const t = sc.talks[id]; morph(host.querySelector('.wk-ls'), lines(shot, sc, id)); host.querySelector('.wk-l.on')?.scrollIntoView({ block: 'nearest', behavior: calm() ? 'auto' : 'smooth' }); stage?.draw(doc, id, { event: sc.event, animate: !calm(), first: !i }); type(my);
    const rush = play.length > 12 || at < steps.length - 1 && follow; if (i < play.length - 1) await wait(calm() ? 500 : rush ? 420 : Math.min(2100, 900 + D.strip(t.content || '').length * 26));
  }
}

/* ── 其他内容 ── */
const lit = (r, f) => r.verb === 'add' || r.fields?.includes(f) ? ' lit' : '';
const VIEW = {
  person: s => { const r = s.main, p = r.row || {}; return `<div class="wk-p"><div class="wk-disc">${D.pic({ ref: (t, id) => t === 'PersonCfg' && String(id) === String(r.id) ? p : store.ref(t, id) }, 'PersonCfg', r.id, 'wk-face') || ico('people')}</div><div><h3 class="${lit(r, 'name')}">${esc(D.nameOf(p) || s.name)}</h3>${r.verb === 'add' ? '' : `<p>${esc(D.strip(p.introduction || ''))}</p>`}${facts(r)}</div></div>`; },
  phone: s => { const list = s.rows.filter(r => r.row); store.need('PersonCfg'); const npc = list.map(r => num(r.row.role)).find(x => x > 0); return `<div class="wk-phone"><header>${npc ? D.pic(store, 'PersonCfg', npc, 'li-pic round') + `<strong>${esc(nameOf(npc))}</strong>` : '<strong>短信</strong>'}</header><div>${list.map((r, i) => `<p class="${num(r.row.role) === 0 ? 'me' : ''}" style="--i:${i}">${esc(D.strip([].concat(r.row.content || r.name || '')[0] || ''))}</p>`).join('')}</div></div>`; },
  post: s => { const r = s.rows.find(x => x.table === 'KZoneContentCfg') || s.main, p = r.row || {}, by = num(p.role); store.need('PersonCfg'); return `<div class="wk-post"><header>${by ? D.pic(store, 'PersonCfg', by, 'li-pic round') + `<strong>${esc(nameOf(by))}</strong>` : '<strong>企鹅动态</strong>'}</header><p>${esc(D.strip([].concat(p.content || p.txt || r.name || '')[0] || ''))}</p>${s.rows.filter(x => x !== r && x.row).slice(0, 8).map((x, i) => `<blockquote style="--i:${i}">${esc(x.name || D.strip([].concat(x.row.content || x.row.txt || '')[0] || ''))}</blockquote>`).join('')}</div>`; },
  picture: s => { const r = s.main, path = [].concat(r.row?.url || r.row?.urls || r.row?.icon || r.row?.path || '')[0]; return `<figure class="wk-pic">${path ? D.img([path], '', false) : ico('image')}<figcaption><strong>${esc(s.name)}</strong><small>${esc(D.tableLabel(r.table))}</small></figcaption></figure>`; },
  sound: s => `<div class="wk-snd">${ico('music')}<div>${Array.from({ length: 42 }, (_, i) => `<i style="--h:${22 + Math.round(Math.abs(Math.sin(i * 1.7) * 58 + Math.cos(i * .6) * 20))}%;--i:${i}"></i>`).join('')}</div><strong>${esc(s.name)}</strong></div>`,
  record: s => { const r = s.main; return `<div class="wk-r">${D.pic(store, r.table, r.id, 'wk-ico')}<header><small>${esc(D.tableLabel(r.table))}</small><h3>${esc(s.name || '未命名')}</h3></header>${r.verb === 'cut' ? '<p class="wk-cut">已删除</p>' : facts(r)}</div>`; },
};

/* ── 画 ── */
function paint() {
  const s = steps[at]; if (!s || s.kind === 'story') return; const v = host.querySelector('.wk-v'); morph(v, `<div class="wk-c" data-key="${s.key}">${VIEW[s.kind](s)}</div>`);
}
async function show(i) {
  if (!host || !steps[i]) return; const my = ++turn; at = i; const s = steps[i]; strip(); head();
  try { if (s.kind === 'story') { await act(s, my); } else { stage?.dispose(); stage = null; await data(); await L.ready(); if (my !== turn) return; paint(); } } catch (e) { console.error(e); }
  if (my !== turn) return; if (replay || follow && at < steps.length - 1) { await wait(replay ? 900 : 260); if (my !== turn) return; if (at < steps.length - 1) return show(at + 1); replay = false; head(); }
}
function head() {
  const n = host.querySelector('.wk-hd'), s = steps[at], last = S.items.findLast(x => x.k === 'tool'), live = S.running; if (!n) return;
  morph(n, `<h2>工作画面</h2><p>${live && (!last || last.status === 'run' || !s) ? `<i class="spinner"></i><span>${esc(last ? api.op(last)[1] : '正在思考')}</span>` : s ? `<em class="${s.verb}">${esc(s.note)}</em><span>${esc(s.name)}</span>` : ''}</p>${s && s.verb !== 'cut' ? `<button type="button" data-wk="open" data-tip="在编辑器中打开">${ico('jump')}打开</button>` : ''}${steps.length > 1 ? `<button type="button" data-wk="replay" aria-pressed="${replay}" data-tip="从第一步依次播放">${ico(replay ? 'stop' : 'play_')}${replay ? '停止' : '回放'}</button>` : ''}`);
}
function strip() {
  const n = host.querySelector('.wk-t'); if (!n) return; const near = n.scrollWidth - n.scrollLeft - n.clientWidth < 80 || follow;
  morph(n, steps.map((s, i) => `<button type="button" data-step="${i}" data-key="${s.key}" class="${i === at ? 'on' : ''}" aria-pressed="${i === at}"><i>${ico(ICON[s.kind])}</i><span>${esc(s.name || '未命名')}</span><small class="${s.verb}">${esc(s.note)}</small></button>`).join('')); if (near || replay) n.querySelector('.on')?.scrollIntoView({ block: 'nearest', inline: 'center' });
}
const empty = () => { host.querySelector('.wk-v').innerHTML = `<div class="wk-0"><i></i>${ico('spark')}<p>${S.running ? '修改内容后，此处实时显示画面' : '助手的每一步修改将在此处显示'}</p></div>`; };

window.DeskWork = {
  /* 装进对话界面右侧的一栏 */
  mount(node, state, ways) {
    host = node; S = state; api = ways; turn++; at = -1; scene = null; stage?.dispose(); stage = null; follow = true; replay = false;
    host.innerHTML = '<header class="wk-hd"></header><div class="wk-v"></div><nav class="wk-t" aria-label="步骤"></nav>'; empty(); head();
    host.onclick = e => { const b = e.target.closest('[data-step]'), k = e.target.closest('[data-wk]')?.dataset.wk; if (b) { replay = false; const i = num(b.dataset.step); follow = i === steps.length - 1; return void show(i); } if (k === 'open') { const s = steps[at]; return api.open(s.kind === 'story' ? 'EvtCfg' : s.main.table, s.kind === 'story' ? s.event : s.main.id); } if (k === 'replay') { if (replay) { replay = false; turn++; return head(); } replay = true; follow = false; return void show(0); } const l = e.target.closest('[data-line]'); if (l && scene) { turn++; replay = false; const id = num(l.dataset.line), doc = { talks: scene.talks, options: scene.options, events: scene.event ? { [scene.event.id]: scene.event } : {}, persons: store.refRows('PersonCfg'), backgrounds: store.refRows('BgCfg'), cgs: store.refRows('CGCfg'), faces: store.refRows('ModFaceCfg'), branchFolders: {}, papers: {}, protagonistGender: 1 }; stage?.draw(doc, id, { event: scene.event, animate: !calm(), first: true }); morph(host.querySelector('.wk-ls'), lines(steps[at], scene, id)); } };
    this.update();
  },
  update() {
    if (!host?.isConnected) return; const before = steps.length, next = collect(); steps = next; if (!steps.length) { at = -1; turn++; stage?.dispose(); stage = null; empty(); head(); return strip(); }
    if (at < 0 || at >= steps.length) return void show(steps.length - 1); strip(); head(); if (follow && next.length > before && !replay && at === before - 1) show(before);
  },
  leave() { turn++; stage?.dispose(); stage = null; host = null; steps = []; at = -1; },
};
})();
