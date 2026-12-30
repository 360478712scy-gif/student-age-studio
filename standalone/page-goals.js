/* 目标：怎样获得、怎样完成、完成或失败后得到什么 */
(() => {
'use strict';
const D = window.Desk, { esc, ico, first, strip, calendar: C, api, sr } = D, num = v => Number(v) || 0, arr = v => Array.isArray(v) ? v : [];
const TAG = [[1, '主线'], [0, '支线'], [2, '新年计划']], PLAN = 100, STORY = 999, tagOf = r => r.tag === null || r.tag === undefined ? 0 : num(r.tag);
/* 目标组决定怎么获得：999 由剧情发放，100 是新年计划，其余的组从组内抽一个 */
const peers = (P, g) => Object.values(P.s.all('IntentCfg')).filter(r => num(r.group) === num(g)), pooled = r => ![STORY, PLAN, -1].includes(num(r.group)) && num(r.group) > 0;
const limit = r => num(r.targetRound) ? 'at' : num(r.round) ? 'for' : '';
/* 目标专用的头像图片存成隐藏人物，不出现在人物列表里 */
const own = (P, id) => P.s.refs['PersonCfg:goal']?.[id], face = (P, id, cls = '') => own(P, id) ? D.img(D.headOf(own(P, id)), cls) : D.pic(P.s, 'PersonCfg', id, cls);
/* 前置目标与权重只在抽取时起作用（IntentData.GetRandomIntentId），人生观只用于新年计划（CheckNewYearIntent、ChangeNewYearIntent），其余目标上不显示 */
/* 哪些内容会发放这个目标：读一次，读完重画 */
function givers(P, id) { const all = P.s.givers ||= {}; if (all[id]) return all[id]; all[id] = { list: null }; api('bench-usages?' + new URLSearchParams({ projectId: P.s.project.id, table: 'IntentCfg', id })).then(r => { all[id] = { list: r.usages.filter(u => u.table !== 'IntentCfg') }; P.paint(); }).catch(() => { all[id] = { list: [] }; }); return all[id]; }
const nextOf = (P, r) => num(r.next) ? peers(P, r.next) : [];
/* 写有两段时，第一段用于男主角，第二段用于女主角。留下 0 时那位主角领不到奖励，所以移除一段后由另一段共用 */
const said = (F, r, field, what) => { const two = arr(r[field]).length > 1, one = (i, label) => F.talk(`${field}.${i}`, label, { shift: true, who: num(r.npc), name: () => `目标${what}：${strip(r.name)}` }); return two ? one(0, `${what}对话（男主角）`) + one(1, `${what}对话（女主角）`) : one(0, `${what}对话`); };
D.page('goals', {
  tables: ['IntentCfg'], refs: ['PersonCfg', 'PersonAttrCfg', 'PersonStateCfg', 'ItemCfg', 'BookCfg', 'EvtCfg', 'ActionCfg', 'RenshengguanTypeCfg'], table: 'IntentCfg', about: '目标显示在详情页的“目标”中，可由剧情发放，也可在满足条件时自动出现。', namePh: '输入目标名称',
  list: { unit: '目标', add: '新建目标', glyph: 'flag', name: r => strip(r.name), pic: (r, P) => face(P, r.npc, 'li-pic round'), group: r => TAG.find(([k]) => k === tagOf(r))?.[1] || '其他', sort: (a, b) => TAG.findIndex(([k]) => k === tagOf(a)) - TAG.findIndex(([k]) => k === tagOf(b)) || num(a.id) - num(b.id), note: (r, P) => strip(first(r.desc)) || P.brief('cond', r.demand, 1),
    make: (P, hint) => ({ name: '新目标', group: STORY, reward: [[1, 1, 100, 5]], before: 0, condition: hint.cond || [], desc: null, demand: [], weight: 0, next: 0, round: 0, fail: [], finishTalk: [], failTalk: [], tag: 1, finishType: 0, npc: hint.npc || 0, targetRound: 0 }),
    copied(P, id) { if (num(P.s.get('IntentCfg', id).group) === num(P.s.get('IntentCfg', id).id)) P.s.set('IntentCfg', id, 'group', STORY); } },
  on: { desc(P, id, v) { if (v === '') P.s.set('IntentCfg', id, 'desc', null); }, tag(P, id, v) { const g = num(P.s.get('IntentCfg', id).group); if (v === 2) P.s.set('IntentCfg', id, 'group', PLAN); else if (g === PLAN) P.s.set('IntentCfg', id, 'group', STORY); } },
  edit(P, r, F) {
    const plan = tagOf(r) === 2, how = limit(r), from = P.s.mine('IntentCfg', r.id) ? givers(P, r.id).list : null, after = nextOf(P, r), before = Object.values(P.s.all('IntentCfg')).filter(x => num(x.next) && num(x.next) === num(r.group) && num(r.group) !== STORY), none = !arr(r.condition).length && !before.length && !pooled(r) && !plan && from && !from.length;
    /* 先写是什么目标，再定怎样获得、怎样完成、得到什么，最后才是期限 */
    const npc = num(r.npc) || 101, ways = [none ? `<p class="fd-n solo bad">尚无内容发放该目标。可设置自动出现条件，或在剧情中添加效果“添加目标”。</p>` : '', from?.length ? `<div class="chips">${from.slice(0, 12).map(u => `<button type="button" class="chip" data-do="jump" data-table="${u.table}" data-id="${u.id}">${esc(D.useName(u))}${ico('jump')}</button>`).join('')}</div>` : '', before.length ? F.note(`完成“${esc(before.slice(0, 3).map(x => strip(x.name)).join('”“'))}”后获得。`) : '', pooled(r) ? F.note(`该目标属于抽取组，组内共 ${peers(P, r.group).length} 个目标，每次抽取一个。${before.length ? '没有符合条件的目标时，每回合重新抽取。' : ''}`) : ''].join('');
    return sr.all({ name: 108 }, sr('tag', '分类', [F.seg('tag', '', TAG), F.wrap('头像', `<span class="pk"><button type="button" class="pk-b" data-do="gl-face" ${F.ro ? 'disabled' : ''}>${face(P, r.npc, 'pk-pic')}<span>${own(P, r.npc) ? '自定义图片' : esc(P.name('PersonCfg', r.npc))}</span></button>${F.ro ? '' : '<button type="button" class="quiet" data-do="gl-image">自定义图片</button>'}</span>`)]), F.area('desc', '描述', { rows: 2, ph: '留空时显示完成要求' }), ways && sr('ways', '获得方式', ways),
      plan ? F.cond('condition', '候选条件', { empty: '每年均可抽取', tip: '每年寒假从符合条件的计划中抽取 4 项' }) + F.drop('renshengguan', '人生观', [[0, '不限'], ...Object.entries(P.s.refRows('RenshengguanTypeCfg')).map(([id, t]) => [num(id), t.name])], { def: 0, tip: '主角的人生观相符时，每年优先抽取其中一项。更换计划时不会抽到' }) : F.cond('condition', '自动出现条件', { empty: pooled(r) ? '随所在抽取组出现' : '不自动出现', tip: '每回合开始时检查，每局只出现一次' }),
      pooled(r) && before.length ? F.group(F.pick('before', '前置目标', 'IntentCfg', { empty: '选择目标', filter: (x, id) => num(id) !== num(r.id), tip: '完成该目标后才能被抽取' }), F.num('weight', '抽取权重', { min: 0, tip: '数值越大，被抽取的概率越高' })) : '',
      F.cond('demand', '完成要求', { tip: '须全部满足', empty: num(r.finishType) === 2 ? '由剧情结束' : F.ro ? '尚未设置完成要求' : '未设置，目标无法完成', quick: num(r.finishType) === 2 || arr(r.demand).length ? [] : [['主角属性', [4, 1, 1, 50]], ['学习段位', [10, 100, 2]], ['执行行动', [12, 1, 8104, 1]], ['已触发剧情', [3, 1, 0]]] }),
      F.seg('finishType', '完成方式', [[0, '手动领取', '达成后点击“完成”领取奖励，并播放完成对话'], [1, '自动完成', '达成后立即获得奖励，不播放对话'], [2, '由剧情结束', '仅能通过剧情效果“移除目标”结束']]), F.effect('reward', '完成奖励', { quick: arr(r.reward).length ? [] : [['主角属性', [1, 1, 0, 5]], ['人物好感', [20, 1, npc, 10]], ['获得物品', [60, 1, 1, 1]], ['添加目标', [70, 1, 101]]] }), num(r.finishType) === 1 ? '' : said(F, r, 'finishTalk', '完成'),
      F.wrap('接续目标', `<span class="pk"><button type="button" class="pk-b" data-do="gl-next" ${F.ro ? 'disabled' : ''}><span>${after.length ? esc(after.slice(0, 2).map(x => strip(x.name)).join('、')) + (after.length > 2 ? ` 等 ${after.length} 个，随机抽取一个` : '') : F.ro ? '无' : '选择目标'}</span></button>${after.length && !F.ro ? `<button type="button" class="icon-button bare" data-do="gl-next-cut" aria-label="清除">${ico('x')}</button>` : ''}</span>`, { tip: '完成后立即获得' }),
      sr('limit', '期限', [`<span class="seg">${[['', '不限'], ['for', '持续回合'], ['at', '截止回合']].map(([k, l]) => `<button type="button" data-do="gl-limit" data-v="${k}" aria-pressed="${how === k}" ${F.ro ? 'disabled' : ''}>${l}</button>`).join('')}</span>`, how === 'for' ? F.num('round', '', { min: 1, max: 60, unit: '回合' }) : how === 'at' ? `<span class="note">${C.full(num(r.targetRound))}</span>` : '']), how === 'at' ? F.wrap('截止回合', P.strip({ at: 'deadline', from: num(r.targetRound), to: num(r.targetRound), ro: F.ro, single: true })) : '',
      how ? F.effect('fail', '失败效果', { empty: '无惩罚' }) + said(F, r, 'failTalk', '失败') : '');
  },
  cal: { deadline(P, a) { P.s.set('IntentCfg', P.id, 'targetRound', a); } },
  side(P, r) {
    const how = limit(r), rows = arr(r.demand), done = P.ui.goal || 0; return `<header class="b-hd"><h2>目标预览</h2></header><div class="b-bd"><div class="seg">${[[0, '进行中'], [1, '已完成'], ...how ? [[2, '已失败']] : []].map(([k, l]) => `<button type="button" data-do="ui" data-k="goal" data-v="${k}" aria-pressed="${k === done}">${l}</button>`).join('')}</div><div class="goal s${done}">${face(P, r.npc) || '<i></i>'}<div><small>${TAG.find(([k]) => k === tagOf(r))?.[1] || ''}</small><strong>${esc(strip(r.name)) || '未命名目标'}</strong><p>${esc(strip(first(r.desc))) || esc(P.brief('cond', rows, 3)) || '&nbsp;'}</p></div>${rows.length ? `<ul>${rows.map(x => `<li>${ico(done === 1 ? 'check' : 'target')}${esc(P.brief('cond', [x], 1))}</li>`).join('')}</ul>` : ''}<footer>${how === 'for' ? `剩余 ${num(r.round)} 回合` : how === 'at' ? '截止 ' + C.text(num(r.targetRound)) : '无期限'}<b>${done === 1 ? num(r.finishType) === 0 ? '完成' : '' : done === 2 ? '已失败' : ''}</b></footer></div><dl class="facts"><dt>奖励</dt><dd>${esc(P.brief('effect', r.reward, 4)) || '无'}</dd>${how ? `<dt>失败</dt><dd>${esc(P.brief('effect', r.fail, 3)) || '无惩罚'}</dd>` : ''}</dl></div>`;
  },
  menu: P => { const r = P.s.get('IntentCfg', P.id); return !P.s.mine('IntentCfg', P.id) || P.readOnly || !pooled(r) ? [] : [{ label: '移出抽取组', icon: 'undo', run: () => P.s.set('IntentCfg', P.id, 'group', STORY, { key: null, label: '移出抽取组' }) }]; },
  acts: {
    async 'gl-face'(P) { const v = await D.pickRecord(P.s, 'PersonCfg', { title: '选择头像', value: P.s.get('IntentCfg', P.id).npc, allowZero: true }); if (v !== null && v !== undefined) P.s.set('IntentCfg', P.id, 'npc', v, { key: null, label: '更换头像' }); },
    /* 图片要和目标一起写入，否则会被当成没人用的图片清掉 */
    async 'gl-image'(P) {
      const path = await D.pickImage(P.s, { title: '选择头像图片' }); if (!path) return; const s = P.s, blob = await (await fetch(D.asset(path, false))).blob(), data = await new Promise((ok, no) => { const f = new FileReader(); f.onload = () => ok(String(f.result).split(',')[1]); f.onerror = no; f.readAsDataURL(blob); });
      const id = window.STUDIO_IDS.allocate('PersonCfg', { ...s.refRows('PersonCfg'), ...s.refs['PersonCfg:goal'] }); s.set('IntentCfg', P.id, 'npc', id, { key: null, label: '更换头像' }); const now = strip(s.get('IntentCfg', P.id).name), r = await api('goals-save', { projectId: s.project.id, revision: s.revision, partial: true, rows: { [P.id]: { ...(s.base.IntentCfg?.[P.id] || s.get('IntentCfg', P.id)), npc: id } }, images: [{ id, name: now, data }] });
      s.w.take('IntentCfg', r.rows); s.refs['PersonCfg:goal'] = { ...s.refs['PersonCfg:goal'], [id]: r.people[id] }; P.draw(); P.state(); D.toast('头像已更换。');
    },
    'gl-limit'(P, b) { const v = b.dataset.v; P.s.edit('修改期限', () => { P.s.set('IntentCfg', P.id, 'round', v === 'for' ? num(P.s.get('IntentCfg', P.id).round) || 4 : 0); P.s.set('IntentCfg', P.id, 'targetRound', v === 'at' ? num(P.s.get('IntentCfg', P.id).targetRound) || 44 : 0); }); },
    /* 原版用“目标组”表示接续：完成后从指定的组里抽一个。这里直接选目标，组由编辑器分配 */
    async 'gl-next'(P) {
      const r = P.s.get('IntentCfg', P.id), v = await D.pickRecord(P.s, 'IntentCfg', { title: '选择接续目标', many: true, value: nextOf(P, r).map(x => num(x.id)), filter: (x, id) => id !== num(P.id) }); if (!v) return;
      P.s.edit('设置接续目标', () => {
        if (!v.length) return P.s.set('IntentCfg', P.id, 'next', 0); const native = v.find(i => !P.s.mine('IntentCfg', i)); if (native && v.length === 1 && pooled(P.s.get('IntentCfg', native))) return P.s.set('IntentCfg', P.id, 'next', num(P.s.get('IntentCfg', native).group));
        if (native) throw Error('原版目标需先加入本模组，才能设为接续目标。'); const now = num(r.next), g = now && !peers(P, now).some(x => !P.s.mine('IntentCfg', x.id)) ? now : v[0]; for (const x of peers(P, g)) if (P.s.mine('IntentCfg', x.id) && !v.includes(num(x.id))) P.s.set('IntentCfg', x.id, 'group', STORY); for (const i of v) { P.s.set('IntentCfg', i, 'group', g); if (!(num(P.s.get('IntentCfg', i).weight) > 0)) P.s.set('IntentCfg', i, 'weight', 1); } P.s.set('IntentCfg', P.id, 'next', g);
      });
    }, 'gl-next-cut'(P) { P.s.set('IntentCfg', P.id, 'next', 0, { key: null, label: '清除接续目标' }); },
  },
});
})();
