/* 检查配置文件：语法、编号结构，以及更换编辑器后残留的旧素材路径。能确定的可以自动修复，修复前先备份。 */
(() => {
'use strict';
let win = null;
async function open() {
  const D = window.Desk, { esc, ico, morph } = D, projectId = window.STUDIO_CURRENT_PROJECT?.(); if (win || !projectId) return; let state = null;
  const w = win = D.win({ title: '检查配置文件', cls: 'doctor', note: '正在检查…', buttons: [{ label: '重新检查', run: () => check() }, { label: '备份并修复', primary: true, run: () => repair() }] }), fix = w.d.querySelector('.w-ft .primary');
  w.done.then(() => { win = null; });
  function draw() {
    if (!w.d.isConnected) return; fix.hidden = !state?.repairable || state.readOnly;
    morph(w.body, state?.issues.length ? state.issues.map((x, i) => `<div class="doc-r" data-key="${i}">${ico('warn', x.fixable ? 'fix' : '')}<div><strong>${esc(x.path)}</strong><p>${esc(window.STUDIO_WORDS(x.message, '该文件无法读取。'))}</p><small>${esc(x.action || (x.fixable ? '可自动修复' : '需手动修改'))}</small></div><button type="button" class="quiet" data-file="${esc(x.path)}">打开 JSON</button></div>`).join('') : state ? `<div class="empty">${ico('check')}<h3>未发现问题</h3><p>已检查全部配置文件的语法、编号结构与素材路径。</p></div>` : '<div class="empty"><i class="spinner"></i></div>');
  }
  const sum = () => `已检查 ${state.filesChecked} 个文件，${state.issues.length} 个问题` + (state.repairable ? `，其中 ${state.repairable} 个可自动修复` : '');
  async function check() { state = await D.api('config-check', { projectId }); draw(); w.say(sum() + (window.STUDIO_HAS_UNSAVED_CHANGES?.() ? '。检查对象为已保存的内容。' : '')); return false; }
  async function repair() {
    const kept = window.STUDIO_HAS_UNSAVED_CHANGES?.() || window.STUDIO_WORKSHOP_NAV?.dirty?.(); if (kept) { if (!await window.STUDIO_NAV.saveAll()) return false; await check(); if (!state.repairable) return false; }
    const r = state = await D.api('config-repair', { projectId, revision: state.revision, scanToken: state.scanToken }); await window.STUDIO_REFRESH_CURRENT_PROJECT?.(); await window.STUDIO_WORKSHOP_NAV?.refreshAssets?.(); draw(); w.say(`已修复 ${r.fixed.length} 个文件，修改前的内容已备份。`); return false;
  }
  w.d.addEventListener('click', e => { const b = e.target.closest('[data-file]'); if (!b) return; w.end(null); window.STUDIO_JSON_EDITOR.open(b.dataset.file).catch(D.fail); });
  draw(); w.lock(true); try { await check(); } catch (error) { w.say(window.STUDIO_TELL(error), true); } finally { if (w.d.isConnected) w.lock(false); }
}
window.STUDIO_CONFIG_DOCTOR = { open };
})();
