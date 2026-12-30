/* 合并模组：选几个模组，生成一个新模组，原模组不动。左边选模组，右边列出编号相同而内容不同的地方，逐条或整体决定保留哪一份 */
(() => {
'use strict';
window.STUDIO_MERGE_MODS = async () => {
  const D = window.Desk, { esc, ico, api, morph, matches } = D, all = (window.STUDIO_PROJECTS?.() || []).filter(p => String(p.id).startsWith('local:') && !p.readOnly && !p.readonly);
  if (all.length < 2) return D.toast('至少需要两个可编辑的模组。', 'note'); if (!await window.STUDIO_NAV.prepareLeave()) return;
  const d = document.createElement('dialog'), picked = [], keep = {}; d.className = 'pick mg fw'; d.setAttribute('aria-label', '合并模组'); let q = '', report = null, turn = 0, busy = false;
  d.innerHTML = `<header class="pane w-hd"><h2>合并模组</h2><label class="pick-find">${ico('search')}<input type="search" placeholder="搜索模组" aria-label="搜索模组"></label><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><div class="pane mg-l"></div><div class="pane mg-r"></div><footer class="pane w-ft"><span class="note"></span><span class="sp"></span><button type="button" data-x>取消</button><button type="button" class="primary" data-go>合并</button></footer>`;
  const left = d.querySelector('.mg-l'), right = d.querySelector('.mg-r'), note = d.querySelector('.w-ft .note'), go = d.querySelector('[data-go]'), name = id => all.find(p => p.id === id)?.name || '', end = () => { turn++; d.close(); d.remove(); }, KIND = [['event', '事件'], ['person', '人物'], ['record', '其他内容'], ['file', '素材文件']];
  const row = c => { const key = `${c.kind}:${c.table}:${c.id}`, now = keep[key] || c.options[0].projectId, title = c.options.map(o => o.name).find(Boolean); return `<div class="mg-c" data-key="${esc(key)}"><p><strong>${esc(title || c.label)}</strong><small>${esc(title ? c.label + ' ' + c.id : c.id)}</small></p><span class="seg">${c.options.map(o => `<button type="button" data-keep="${esc(key)}" data-v="${esc(o.projectId)}" aria-pressed="${now === o.projectId}" data-tip="${esc(o.name || '')}">${esc(o.projectName)}</button>`).join('')}</span></div>`; };
  const empty = (icon, title, text) => `<div class="empty">${ico(icon)}<h3>${title}</h3><p>${text}</p></div>`;
  const draw = () => {
    const rows = all.filter(p => !q || matches(q, p.name)); morph(left, rows.map(p => { const i = picked.indexOf(p.id); return `<button type="button" data-id="${esc(p.id)}" data-key="${esc(p.id)}" aria-pressed="${i >= 0}"><i>${i >= 0 ? i + 1 : ''}</i><span>${esc(window.STUDIO_PROJECT_LABEL?.(p, all) || p.name)}</span></button>`; }).join('') || '<p class="note">未找到模组</p>');
    const n = report?.conflicts.length || 0; go.disabled = busy || picked.length < 2 || !report; note.textContent = picked.length < 2 ? '至少选择两个模组。内容相同的部分只保留一份，原模组不改动。' : busy ? '正在合并…' : !report ? '正在检查…' : `共 ${report.summary.records} 条内容、${report.summary.files} 个素材${n ? `，${n} 处需要选择` : '，没有冲突'}`;
    if (picked.length < 2) return morph(right, empty('merge', '选择要合并的模组', '按选择顺序排列，出现重复时默认保留排在前面的模组。')); if (!report) return morph(right, '<div class="b-wait"><i class="spinner"></i></div>');
    const groups = KIND.map(([k, l]) => { const set = report.conflicts.filter(c => (c.kind === 'record' && c.table === 'EvtCfg' ? 'event' : c.kind) === k); return set.length ? `<div class="sec">${l}<small class="num">${set.length}</small></div>${set.slice(0, 300).map(row).join('')}${set.length > 300 ? `<p class="note">另有 ${set.length - 300} 处，按“全部保留”的设置处理。</p>` : ''}` : ''; }).join('');
    const said = [...(report.drafts || []).filter(id => id !== window.STUDIO_CURRENT_PROJECT?.()).map(id => `“${name(id)}”有未保存的修改，不会并入。请先打开该模组并保存。`), ...report.problems];
    morph(right, (said.length ? `<div class="alert">${ico('warn')}<div>${said.map(esc).join('<br>')}</div></div>` : '') + (n ? `<div class="mg-all"><span>全部保留</span><span class="seg">${picked.map(id => `<button type="button" data-all="${esc(id)}">${esc(name(id))}</button>`).join('')}</span></div>${groups}` : empty('check', '没有冲突', '所选模组的内容可以直接合并。')));
  };
  const check = async () => { const mine = ++turn; report = null; draw(); if (picked.length < 2) return; try { const r = await api('mods/merge-preview', { projectIds: picked }); if (mine === turn) report = r; } catch (e) { if (mine !== turn) return; report = { conflicts: [], problems: ['检查未完成：' + window.STUDIO_TELL(e)], summary: { records: 0, files: 0 } }; } draw(); };
  d.onclick = async e => {
    const b = e.target.closest('button'); if (e.target === d || b?.hasAttribute('data-x')) return busy ? null : end(); if (!b || busy) return;
    if (b.dataset.id) { const i = picked.indexOf(b.dataset.id); i < 0 ? picked.push(b.dataset.id) : picked.splice(i, 1); return check(); } if (b.dataset.keep) { keep[b.dataset.keep] = b.dataset.v; return draw(); }
    if (b.dataset.all) { for (const c of report.conflicts) if (c.options.some(o => o.projectId === b.dataset.all)) keep[`${c.kind}:${c.table}:${c.id}`] = b.dataset.all; return draw(); }
    if (!b.hasAttribute('data-go')) return; busy = true; draw();
    try {
      // 合并读的是磁盘上的文件：正在编辑的模组也在其中时，先把未保存的修改写下去
      if (picked.includes(window.STUDIO_CURRENT_PROJECT?.()) && D.save.dirty() && !await D.save.run({ quiet: true })) throw Error('部分修改尚未写入磁盘，请稍后重试。');
      const r = await api('mods/merge', { projectIds: picked, choices: keep }); busy = false; end(); await window.STUDIO_REFRESH_PROJECTS?.(); D.toast(`已生成“${r.name}”。${r.problems?.length ? '合并时发现的问题可在总览中查看。' : ''}`); await window.STUDIO_NAV.openProject(r.id); } catch (x) { busy = false; draw(); D.fail(x); }
  };
  d.querySelector('input').oninput = e => { q = e.target.value.trim(); draw(); }; d.oncancel = e => { e.preventDefault(); if (!busy) end(); }; d.addEventListener('keydown', e => e.stopPropagation()); document.body.append(d); d.showModal(); draw();
};
})();
