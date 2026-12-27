/* 前置插件：进入插件编辑前选定本模组依赖的插件。依赖关系自动勾选。 */
(() => {
'use strict';
async function prerequisites(data, api, project) {
  const D = window.Desk, { esc, ico } = D, on = new Set(data.enabled), ro = !!data.readOnly;
  const w = D.win({ title: '选择前置插件', cls: 'plug', note: '自建关卡和参数覆盖需要支持这些功能的新版 UP 插件，玩家同样需要安装。', buttons: [{ label: '取消' }, { label: '进入插件编辑', primary: true, run: async () => { const enabled = data.plugins.map(p => p.id).filter(id => on.has(id)); if (ro || JSON.stringify(enabled) === JSON.stringify(data.enabled)) return data; return api('/api/plugins', { projectId: project.id, revision: data.revision, enabled, groups: data.groups }); } }] }), go = w.d.querySelector('.w-ft .primary');
  const draw = () => { D.morph(w.body, data.plugins.map(p => `<button type="button" class="dl-r two${on.has(p.id) ? ' on' : ''}" data-id="${esc(p.id)}" data-key="${esc(p.id)}" aria-pressed="${on.has(p.id)}" ${ro ? 'disabled' : ''}><i>${on.has(p.id) ? ico('check') : ''}</i><span><b>${esc(p.name)}</b><small>${esc(p.description)}</small></span></button>`).join('')); go.disabled = !on.size; };
  w.body.onclick = e => { const id = e.target.closest('[data-id]')?.dataset.id; if (!id || ro) return; if (on.has(id)) { on.delete(id); for (const p of data.plugins) if (p.requires?.includes(id)) on.delete(p.id); } else { on.add(id); for (const x of data.plugins.find(p => p.id === id).requires || []) on.add(x); } draw(); };
  draw(); const v = await w.done; return v && typeof v === 'object' ? v : null;
}
window.StudentAgePluginMode = { prerequisites };
})();
