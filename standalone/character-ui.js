/* 立绘库：从原版、其他模组或素材文件夹里选一张立绘或表情，选中后图片复制到本模组。 */
(() => {
'use strict';
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const api = async (path, data) => { const r = await fetch('/api/' + path, { method: data === undefined ? 'GET' : 'POST', headers: { 'X-Studio-Token': STUDIO_TOKEN, 'Content-Type': 'application/json' }, body: data === undefined ? undefined : JSON.stringify(data) }), v = await window.STUDIO_ANSWER(r); if (!r.ok) { const error = Error(v.error || '读取失败'); error.status = r.status; throw error; } return v; };
const SOURCES = [['original', '原版'], ['mod', '其他模组'], ['custom', '素材文件夹']], PEOPLE = [['', '全部人物'], ['yes', '有好感'], ['no', '无好感']], CLOTHES = [['', '全部服装'], ['夏季校服', '夏季校服'], ['冬季校服', '冬季校服'], ['日常服', '日常服'], ['其他', '其他']], wait = ms => new Promise(r => setTimeout(r, ms));
function media({ mode = 'expression', title = '', projectId, revision }) {
  const D = window.Desk, { ico, morph } = D;
  return new Promise(done => {
    const q = { source: 'original', sourceProjectId: '', affection: '', clothingCategory: '', q: '' }, d = document.createElement('dialog'), name = title || (mode === 'expression' ? '选择表情' : '选择立绘'); let items = [], total = 0, page = 0, turn = 0, busy = false, projects = null, note = '', timer = 0;
    d.className = 'pick fw'; d.setAttribute('aria-label', name);
    d.innerHTML = `<header class="pane w-hd"><h2>${esc(name)}</h2><label class="pick-find">${ico('search')}<input type="search" placeholder="搜索人物、服装或表情" autocomplete="off" spellcheck="false"></label><button type="button" class="icon-button bare" data-x aria-label="关闭">${ico('x')}</button></header><nav class="pane pick-groups"></nav><div class="pane pick-list pics"></div><footer class="pane w-ft"><span class="note" role="status"></span><span class="sp"></span><button type="button" data-folder hidden>选择素材文件夹</button><button type="button" class="dp" data-from hidden></button></footer>`;
    const list = d.querySelector('.pick-list'), nav = d.querySelector('.pick-groups'), input = d.querySelector('input'), say = (text, bad) => { const n = d.querySelector('.note'); n.textContent = text; n.classList.toggle('error', !!bad); };
    /* 预览要现取，没取好时后端答 425，过一会儿再要 */
    const seen = new IntersectionObserver(hits => { for (const h of hits) if (h.isIntersecting) { seen.unobserve(h.target); load(h.target); } }, { root: list, rootMargin: '240px' });
    async function load(img) {
      for (let i = 0; i < 40 && img.isConnected && d.open; i++) {
        const r = await fetch(img.dataset.src, { headers: { 'X-Studio-Token': STUDIO_TOKEN } }).catch(() => null); if (r?.status === 425) { await wait(700); continue; } if (!r?.ok) break;
        const url = URL.createObjectURL(await r.blob()); img.onload = img.onerror = () => URL.revokeObjectURL(url); img.src = url; img.removeAttribute('data-wait'); return;
      }
      img.dataset.wait = 'no';
    }
    const end = v => { turn++; clearTimeout(timer); seen.disconnect(); d.close(); d.remove(); done(v); };
    const group = (label, key, rows) => `<div class="sec">${label}</div>${rows.map(([v, l]) => `<button type="button" data-k="${key}" data-v="${v}" class="${q[key] === v ? 'on' : ''}">${l}</button>`).join('')}`;
    function draw() {
      morph(nav, group('来源', 'source', SOURCES) + group('人物', 'affection', PEOPLE) + group('服装', 'clothingCategory', CLOTHES));
      const from = d.querySelector('[data-from]'); from.hidden = q.source !== 'mod'; from.innerHTML = `<span>${esc(projects?.find(p => p.id === q.sourceProjectId)?.name || '全部模组')}</span>${ico('down')}`; d.querySelector('[data-folder]').hidden = q.source !== 'custom';
      morph(list, items.map((it, i) => `<button type="button" data-i="${i}" data-key="${esc(it.assetId + '|' + (it.sourceProjectId || ''))}"><img data-src="${esc(it.previewUrl + '&token=' + encodeURIComponent(STUDIO_TOKEN))}" data-wait="1" alt="" decoding="async"><small>${esc(it.name)}${mode === 'expression' && it.expressionName ? ' · ' + esc(it.expressionName) : ''}</small></button>`).join('') + (items.length < total ? `<button type="button" class="quiet pick-more" data-more>显示更多，共 ${total} 张</button>` : '') || `<div class="empty">${busy ? '<i class="spinner"></i>' : ico('image') + `<h3>${esc(note || '未找到匹配的立绘')}</h3>`}</div>`);
      for (const img of list.querySelectorAll('img[data-wait="1"]')) if (!img.src) seen.observe(img);
    }
    async function read(more = false) {
      const at = ++turn; busy = true; note = ''; if (!more) { page = 0; items = []; total = 0; list.scrollTop = 0; } draw(); say('');
      try { const r = await api('asset-catalog?' + new URLSearchParams({ projectId, revision: revision(), kind: 'portrait', variantMode: mode, page, pageSize: 60, ...q })); if (at !== turn) return; items = more ? items.concat(r.items) : r.items; total = r.total; say(r.warnings?.length ? window.STUDIO_WORDS(r.warnings.join('；'), '部分素材未能读取。') : (total ? `共 ${total} 张，单击即可使用。` : '')); } catch (error) { if (at !== turn) return; note = window.STUDIO_TELL(error); } finally { if (at === turn) { busy = false; draw(); } }
    }
    async function use(it) {
      const at = turn; list.inert = true; say('正在导入图片…'); try { const url = new URL(it.previewUrl, location.href); for (let i = 0; i < 60 && d.open; i++) { try { const r = await api('character-image', { ...Object.fromEntries(url.searchParams), projectId, revision: revision() }); if (at === turn) end({ ...r, item: it }); return; } catch (error) { if (error.status !== 425 || i === 59) throw error; await wait(1000); } } } catch (error) { say(window.STUDIO_TELL(error), true); } finally { list.inert = false; }
    }
    d.onclick = async e => {
      if (e.target === d || e.target.closest('[data-x]')) return end(null); const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.k) { q[b.dataset.k] = b.dataset.v; read(); } else if (b.hasAttribute('data-more')) { page++; read(true); } else if (b.dataset.i) use(items[Number(b.dataset.i)]);
      else if (b.hasAttribute('data-from')) { projects ||= (await api('projects').catch(() => ({ projects: [] }))).projects; const it = await D.menu(b, [{ label: '全部模组', id: '', on: !q.sourceProjectId }, ...projects.filter(p => p.id !== projectId).map(p => ({ label: p.name, id: p.id, on: p.id === q.sourceProjectId }))]); if (it) { q.sourceProjectId = it.id; read(); } }
      else if (b.hasAttribute('data-folder')) { const path = await window.STUDIO_CHOOSE_ASSET_FOLDER?.('portrait'); if (path) { const now = await api('asset-folders'); await api('asset-folders', { kind: 'portrait', path, settingsRevision: now.revision }); read(); } }
    };
    list.oncontextmenu = e => { const it = items[Number(e.target.closest('[data-i]')?.dataset.i)]; if (q.source !== 'custom' || !it) return; e.preventDefault(); D.menu({ x: e.clientX, y: e.clientY }, [{ label: '删除素材', icon: 'trash', danger: true, run: async () => { if (await remove(it, { projectId, source: 'custom', kind: 'portrait' })) read(); } }]); };
    input.oninput = () => { q.q = input.value.trim(); clearTimeout(timer); timer = setTimeout(read, 180); }; d.oncancel = e => { e.preventDefault(); end(null); }; d.addEventListener('keydown', e => e.stopPropagation()); document.body.append(d); d.showModal(); input.focus(); read();
  });
}
/* 从素材文件夹移走，不真正删除 */
async function remove(item, params) {
  if (!await window.Desk.ask({ title: '删除素材', text: `“${item.name || '所选素材'}”将从素材库移除。` + (item.origin === 'imported' ? '' : '\n原文件移至所在文件夹的 .StudentAgeStudioDeleted 目录。'), yes: '删除', danger: true })) return false;
  if (!await window.STUDIO_NAV.saveAll()) return false; const now = await api('project?id=' + encodeURIComponent(params.projectId));
  const r = await api('asset-catalog-delete', { ...params, revision: now.revision, sourceRevision: now.revision, assetId: item.rawAssetId || item.assetId, assetRevision: item.mediaRevision });
  await window.STUDIO_REFRESH_CURRENT_PROJECT?.(); await window.STUDIO_WORKSHOP_NAV?.refreshAssets?.(); window.dispatchEvent(new CustomEvent('studio-assets-removed', { detail: { projectId: params.projectId, revision: r.revision } })); return true;
}
window.StudentAgeCharacterUI = { esc, api, media, remove };
})();
