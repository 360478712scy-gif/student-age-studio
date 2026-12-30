/* 保存：一次写入所有页面的修改。内容有问题时照常写入，再把问题列出来；磁盘写不进去时修改仍在窗口里，
   并且随时留有一份本机草稿，编辑器意外关闭后再次打开会自动接上。 */
(() => {
'use strict';
const D = window.Desk, { api, toast, fail, esc, ico } = D, own = Object.hasOwn, story = () => window.STUDIO_STORY, pid = () => window.STUDIO_CURRENT_PROJECT?.() || null;
const project = id => (window.STUDIO_PROJECTS?.() || []).find(p => String(p.id) === String(id)), fixed = p => !!(p?.readOnly || p?.readonly), locked = id => { const p = project(id); return !p || fixed(p); }, work = id => D.Work.of(id);
const tell = () => { window.STUDIO_NAV?.changed(); dispatchEvent(new Event('desk-save-change')); };
const wait = ms => new Promise(r => setTimeout(r, ms)), modal = () => !!document.querySelector('dialog[open]:not(#json-editor)');

/* ── 还没提交的输入 ── 写到一半的对话、JSON 文本等。它们不算修改，但同样要进草稿，重开后能接着写。
   get 返回要留的内容（没有就返回 null），write 在保存时把能写的写下去 */
const loose = new Map(), kept = new Map();   // 键 → { get, write, label }；模组 → { 键: 上次留下的内容 }
const texts = id => { const out = { ...kept.get(id) }; for (const [key, h] of loose) { const v = h.get(); if (v !== null && v !== undefined && v !== '') out[key] = v; } return out; };
function hold(key, h) { loose.set(key, h); soon(); return () => { if (loose.get(key) === h) { loose.delete(key); soon(); } }; }
/* 上次没写完的内容，取走后由调用者继续保管 */
function take(key, fits) { const id = pid(), all = kept.get(id), v = all?.[key]; if (v === undefined || fits && !fits(v)) return null; delete all[key]; return v; }
const pending = () => Object.keys(texts(pid())).length;
const dirty = (id = pid()) => !!id && !!(work(id).dirty || story()?.dirty() || held(id) || [...loose.values()].some(h => h.write && h.get()));

/* ── 共用的表 ── 人物、背景、行动等，剧情和其他页面都会改。以页面那一份为准：剧情里新改的先交过来，再让剧情换成最新的 */
const SHARED = ['PersonCfg', 'ModFaceCfg', 'BgCfg', 'CGCfg', 'ActionCfg', 'ActionEvtCfg', 'InteractCfg', 'GiftEvtCfg', 'MinigameActionCfg'];
function link() {
  const id = pid(), s = story(); if (!id || !s?.window?.()) return; const w = work(id), out = {};
  for (const t of SHARED) { if (!own(w.now, t)) continue; const moved = s.hand(t); if (moved) w.edit(() => { w.now = { ...w.now, [t]: D.layRows(w.now[t], moved) }; }, null); out[t] = { rows: w.now[t], orig: w.orig[t] }; }
  if (Object.keys(out).length) s.adopt(out);
}
const reload = async (id, tables) => { if (tables.length) { await new D.Store(project(id)).load(tables); const page = window.DeskHost?.page; if (page?.s && pid() === id) page.s.onChange(true); } };

/* ── 写入 ── */
let running = null, failed = [], notes = [], retry = 0;
/* 保存前要补齐的内容，例如把拼图零件画成图片。由打开过的页面登记，每次保存都会再问一次 */
const chores = new Map();
function run(options = {}) {
  const id = pid(); if (!id) return Promise.resolve(true);
  if (running) return running.then(() => pid() === id && dirty(id) ? run(options) : !failed.length);
  const p = project(id); if (!p) { if (!dirty(id)) return Promise.resolve(true); fail(Error('当前无法访问模组所在的文件夹，修改暂存在草稿中。')); return Promise.resolve(false); } if (fixed(p)) return Promise.resolve(true);
  clearTimeout(retry); running = go(id, options); const mine = running; mine.finally(() => { running = null; tell(); soon(); }).catch(() => {}); return mine;
}
async function go(id, { quiet = false }) {
  tell(); const taken = quiet ? [] : D.commit(true); story()?.flush?.();
  if (away(id)) { const rest = leftover.get(id); if (!rest.landing) { rest.held ||= rest.story; rest.story = null; } try { await window.STUDIO_REFRESH_CURRENT_PROJECT?.(true, true); await land(id); } catch { /* 剧情读不到时，其他内容照常写入 */ } }
  const bad = away(id) ? [{ table: 'EvtCfg', message: '上次未保存的剧情修改暂时无法读入，仍保留在草稿中。', story: true }] : [], said = [], more = [], w = work(id); if (w.doubt) await settle(id, w).catch(() => {});
  for (const [key, c] of [...chores]) { if (c.project !== id) { chores.delete(key); continue; } try { await c.fn(); } catch (e) { said.push({ message: window.STUDIO_TELL(e) }); } }
  for (const h of loose.values()) if (h.write && h.get()) try { await h.write(); } catch (e) { said.push({ message: window.STUDIO_TELL(e) }); }
  for (let k = 0; pid() === id; k++) {
    link(); let job = null; try { job = await story()?.begin?.(); } catch (e) { bad.push({ table: 'EvtCfg', message: window.STUDIO_TELL(e), story: true }); }
    const sent = w.now, tables = w.patch(), some = Object.keys(tables).length; if (!job && !some) break; const over = [...job?.replaced || [], ...w.replaced().map(({ key, ...x }) => x)];
    // 新写的内容先留草稿：写入成功却没收到回复时，重开后能认出哪些已经写好
    if (job?.patch.id) await keep(true).catch(() => {});
    let r; try { r = await api('save-all', { projectId: id, window: alone, open: story()?.window?.() || null, ...(job ? { story: { ...job.patch, seen: job.seen || 0, force: k > 2 && !!job.plain } } : {}), ...(some ? { tables } : {}), ...(w.moves === undefined ? {} : { moves: w.moves }), ...(over.length ? { replaced: over } : {}), ...(k ? { again: k } : {}) }); } catch (e) { await job?.back(false); if (some) w.doubt = sent; bad.push({ table: '', message: window.STUDIO_TELL(e) }); break; }
    // 别处改过编号：先换成新编号再写，否则会写回原编号，或写到换过来的另一条上
    if (r.follow) { await job?.back(true); if (k > 8) { bad.push({ table: '', message: '内容编号正在被其他窗口修改，稍后自动重试。' }); break; } try { await new D.Store(project(id)).load(Object.keys(w.base).filter(t => /Cfg$/.test(t))); window.DeskHost?.page?.s?.onChange?.(true); if (job) await story().rebase(); continue; } catch (e) { bad.push({ table: '', message: window.STUDIO_TELL(e) }); break; } }
    // 文件在此期间被别处改过：先读入新内容，把修改接在上面再写。一直有人在写时，只改过原有内容的改由后端直接合并；
    // 有新写的内容、动过先后或整理过编号的不能这样合并：会盖掉那边的内容或接错。重接过一次仍没赶上时，后端让其他窗口和助手稍等，
    // 这里先写完（save_all.py 的“轮流”）；错开片刻再接一次。别处整理过编号时后端同样要求重接
    if (r.story?.rebase) { try { await job.back(true); if (k > 2 && !job.plain) await wait(Math.random() * 100 * Math.min(k, 6)); if (k > 24) throw Error('剧情正在被其他窗口或程序持续修改，稍后自动重试。'); await story().rebase(); window.DeskHost?.page?.s?.onChange?.(true); continue; } catch (e) { bad.push({ table: 'EvtCfg', message: window.STUDIO_TELL(e), story: true }); if (!some) break; await write(id, w, sent, tables, bad, said, over.filter(x => own(tables, x.table)), more); break; } }
    if (job) { if (r.story) { job.done(r.story, r.storyRevision); renumbered(id, job.patch.idMappings); } else await job.back(false); } else if (r.storyRevision) story().advance(r.storyRevision);
    if (r.tables) settled(w, sent, r); w.revision = r.revision; bad.push(...r.failed); said.push(...r.notes); more.push(...r.replaced || []); link();
    if (r.story?.rebased || r.moved && job) await story().rebase().catch(() => {});
    // 编号整理过：其他页面里引用它们的内容已在磁盘上改好，重新读入
    if (job?.patch.idMappings && r.story) await reload(id, Object.keys(w.base).filter(t => /Cfg$/.test(t) && !own(r.tables || {}, t))).catch(() => {});
    break;
  }
  failed = bad; notes = said; await keep(true).catch(() => {}); const told = replacedBy(id, more, !bad.length);
  if (bad.length) { again(id); if (!quiet) fail(Error((draftBad ? '部分修改尚未写入磁盘，草稿也未能写入。请保持编辑器开启，正在继续尝试。\n' : '部分修改尚未写入磁盘，已保留在草稿中，稍后自动重试。\n') + [...new Set(bad.map(x => x.message))].slice(0, 3).join('\n'))); }
  else if (!quiet && !told) toast('已保存。' + taken.join('') + (said.length ? `${said.length} 处内容需要检查，可在总览中查看。` : ''), said.length || taken.length ? 'note' : undefined);
  dispatchEvent(new CustomEvent('desk-saved', { detail: { project: id, notes: said, failed: bad } })); return !bad.length;
}
/* 新增的行与别处同时新增的撞了编号，后端已换成空号：正在看的那一条也跟着换 */
function settled(w, sent, r) {
  if (r.moved) { const page = window.DeskHost?.page, id = r.moved[page?.def?.table]?.[page?.id]; sent = w.renumber(r.moved, sent); if (id) page.id = typeof page.id === 'number' ? id : String(id); }
  w.settle(sent, r.tables || {}, r.revision); if (r.moved) window.DeskHost?.page?.s?.onChange?.(true);
}
/* 上一次保存没有得到答复：可能已经写好。重新读入，与送出内容相同的行就是磁盘上的新底稿，这之后改回去的也算修改 */
async function settle(id, w) {
  const sent = w.doubt, names = Object.keys(sent).filter(t => /Cfg$/.test(t) && w.now[t] && sent[t] !== w.base[t]); if (!names.length) { w.doubt = null; return; }
  const { tables } = await api('bench?' + new URLSearchParams({ projectId: id, tables: names.join(','), refs: '', known: '' })); w.doubt = null; for (const t of names) if (tables[t]) w.wrote(t, sent[t], tables[t].local); tell();
}
/* 剧情暂时写不了时，其他页面的内容照常写 */
async function write(id, w, sent, tables, bad, said, over, more) { try { const r = await api('save-all', { projectId: id, window: alone, tables, ...(over.length ? { replaced: over } : {}) }); settled(w, sent, r); bad.push(...r.failed); said.push(...r.notes); more.push(...r.replaced || []); } catch (e) { bad.push({ table: '', message: window.STUDIO_TELL(e) }); } }
function again(id) { clearTimeout(retry); retry = setTimeout(() => { if (!failed.length || pid() !== id || !dirty(id) && !work(id).doubt) return; if (modal()) return again(id); run({ quiet: true }); }, 12000); }

/* ── 草稿 ── 每个窗口一份。写不进去时如实说明，并一直重试 */
const NAME = (() => { try { const v = sessionStorage.getItem('studio-window') || crypto.randomUUID().slice(0, 13); sessionStorage.setItem('studio-window', v); return v; } catch { return crypto.randomUUID().slice(0, 13); } })();
let timer = 0, first = 0, draftBad = null, writing = Promise.resolve(), autoTimer = 0, alone = NAME; const sent = new Map(), leftover = new Map(), absorbed = new Map(), lastStory = new Map();
/* 上次没保存的剧情改动：打开剧情或保存时才读入整份剧情并接上，启动不用等它 */
const held = id => leftover.get(id)?.held || null, away = id => leftover.get(id)?.held || leftover.get(id)?.story;
function land(id) {
  const rest = leftover.get(id), patch = rest?.held; if (!patch || rest.landing) return rest?.landing;
  return rest.landing = (async () => {
    try { await story().apply(patch); } catch (e) { console.error(e); window.STUDIO_KEEP(e); rest.story = patch; toast('上次未保存的剧情修改暂时无法恢复，仍保留在草稿中。', 'note'); }
    rest.held = rest.landing = null; if (!rest.story && !Object.keys(rest.tables || {}).length) leftover.delete(id); tell(); soon();
  })();
}
const heldList = id => Object.entries(held(id)?.rows || {}).flatMap(([key, d]) => { const label = { events: '事件', talks: '对话', options: '选项', persons: '人物' }[key] || '剧情素材', t = { events: 'EvtCfg', talks: 'TalkCfg', options: 'OptionCfg' }[key], name = r => D.strip(r?.title || r?.name || r?.content || '').slice(0, 40) || label; return [...Object.entries(d.set || {}).map(([k, r]) => ({ t, k, story: true, name: name(r), label, verb: d.base?.[k] ? '修改' : '新增' })), ...(d.remove || []).map(k => ({ t, k, story: true, name: name(d.base?.[k]), label, verb: '删除' }))]; });
const layPatch = (a, b) => { const out = { ...a }; for (const [t, d] of Object.entries(b || {})) { const o = out[t]; out[t] = o ? { set: { ...Object.fromEntries(Object.entries(o.set).filter(([k]) => !d.remove.includes(k))), ...d.set }, remove: [...new Set([...o.remove.filter(k => !(k in d.set)), ...d.remove])], base: { ...d.base, ...o.base } } : d; } return out; };
async function collect(id) {
  const rest = leftover.get(id) || {}, tables = layPatch(rest.tables, work(id).patch()), more = texts(id); let s = null, trouble = null;
  if (pid() === id && story()?.dirty() && !rest.landing) try { s = await story().patch(); lastStory.set(id, s); } catch (e) { s = lastStory.get(id) || null; trouble = e; } else lastStory.delete(id);
  s ||= rest.held || rest.story || null; const over = work(id).replaced(); return { data: Object.keys(tables).length || s || Object.keys(more).length ? { version: 2, tables, story: s, loose: more, ...(over.length ? { replaced: over } : {}) } : null, trouble };
}
function keep(now = false) {
  clearTimeout(timer); first = 0; const id = pid(); if (!id || fixed(project(id)) || !restored.has(id)) return Promise.resolve();
  writing = writing.catch(() => {}).then(async () => {
    const { data, trouble } = await collect(id), text = data ? JSON.stringify(data) : '', gone = absorbed.get(id) || []; if (text === (sent.get(id) || '') && !gone.length && !draftBad) return;
    try { await api('draft', { projectId: id, window: alone, data, absorbed: gone }); sent.set(id, text); absorbed.delete(id); if (draftBad) { draftBad = null; tell(); } } catch (e) { sent.delete(id); if (!draftBad) { draftBad = e; tell(); } clearTimeout(timer); timer = setTimeout(() => keep().catch(() => {}), 5000); throw e; }
    if (trouble) console.warn(trouble);
  }); return writing;
}
function soon() {
  const id = pid(); if (!id || fixed(project(id))) return; const t = Date.now(); first ||= t; clearTimeout(timer); timer = setTimeout(() => keep().catch(() => {}), t - first > 4000 ? 0 : 900);
  clearTimeout(autoTimer); if (saves() && dirty(id)) autoTimer = setTimeout(auto, 2600);
}
/* 编辑器逐章编写期间也随手保存：下一章以作者刚改过的内容为准 */
const saves = () => window.STUDIO_NAV?.autoSave || window.DeskAI?.writing;
/* 有窗口开着时不打断，关上以后补存 */
function auto() { if (!saves() || !dirty()) return; if (modal()) { autoTimer = setTimeout(auto, 1500); return; } run({ quiet: true }); }
const restored = new Set(), joining = new Map();
function restore(id) { if (!joining.has(id)) joining.set(id, join(id).finally(() => joining.delete(id))); return joining.get(id); }
async function join(id) {
  if (restored.has(id) || !project(id) || fixed(project(id))) return; let found = [];
  for (let k = 0; ; k++) try { const r = await api('draft?' + new URLSearchParams({ projectId: id, window: NAME })); found = r.drafts || []; if (versions.has(id)) readVersions(id); else versions.set(id, r.versions || []); break; } catch (e) { if (k < 2) { await wait(400); continue; } console.error(e); window.STUDIO_KEEP(e); alone = crypto.randomUUID().slice(0, 13); toast('草稿暂时无法读取，草稿文件已保留。', 'note'); break; }   // 读不到时换一份文件写，不盖掉原来的
  if (pid() !== id) return; const w = work(id), rest = { tables: {}, story: null }, later = !window.STUDIO_DOC?.S?.doc && found.filter(x => x.data.story).length === 1; let any = false;
  for (const { data: d } of found) {
    const names = Object.keys(d.tables || {}); for (const x of d.replaced || []) w.miss(x.table)(x.id, [[x.path, x.other]]);
    for (const t of names) try { if (t === '@manifest') { if (!own(w.base, t)) await manifest(id); } else if (!own(w.base, t)) await new D.Store(project(id)).load([t]); w.edit(() => w.lay(t, d.tables[t]), null); any = true; } catch (e) { console.error(e); window.STUDIO_KEEP(e); rest.tables = layPatch(rest.tables, { [t]: d.tables[t] }); }
    if (d.story && later) { rest.held = d.story; any = true; } else if (d.story) try { await window.STUDIO_REFRESH_CURRENT_PROJECT?.(true, true); await story().apply(d.story); any = true; } catch (e) { console.error(e); window.STUDIO_KEEP(e); rest.story = d.story; }
    if (d.loose && Object.keys(d.loose).length) kept.set(id, { ...kept.get(id), ...d.loose });
  }
  if (pid() !== id) return; restored.add(id); offer(); const parts = Object.keys(rest.tables).length + (rest.story ? 1 : 0); if (parts || rest.held) leftover.set(id, rest); else leftover.delete(id);
  absorbed.set(id, found.map(x => x.window).filter(x => x !== alone)); if (!absorbed.get(id).length) absorbed.delete(id); sent.set(id, found.length === 1 && found[0].window === alone && !parts ? JSON.stringify(found[0].data) : ' ');
  if (found.length) { const page = window.DeskHost?.page; if (page?.s) page.s.onChange(true); const text = parts ? `已恢复上次未保存的修改，其中 ${parts} 部分暂时无法读取，仍保留在草稿中。` : any && dirty(id) ? '已恢复上次未保存的修改。' : ''; if (text) { const say = () => toast(text, parts ? 'note' : undefined); window.STUDIO_BOOTSTRAPPING ? addEventListener('studio-startup-complete', () => setTimeout(say, 500), { once: true }) : say(); } }
  keep().catch(() => {});
}
/* 模组信息也当作一张只有一行的表，和其他内容一起撤销、保存、留草稿 */
async function manifest(id) { const r = await api('manifest?projectId=' + encodeURIComponent(id)), w = work(id); w.take('@manifest', { 0: r.manifest }); w.revision = r.revision; return r; }

/* ── 撤销 ── 剧情和其他页面各有记录，按发生的先后一步步退回，必要时先回到那一页 */
async function step(back) {
  const id = pid(); if (!id || locked(id)) return; if (running) await running.catch(() => {}); if (syncing) await syncing.catch(() => {});   // 正在接别处的修改时剧情不能退回，接好再退
  const box = document.activeElement, w = work(id), S = window.STUDIO_DOC?.S, mine = w[back ? 'past' : 'future'], theirs = S?.doc ? S[back ? 'undo' : 'redo'] : [];
  while (mine.at(-1)?.where?.join && !theirs.some(e => e.time === mine.at(-1).where.join)) mine.pop();   // 剧情重新读入过，连在一起的另一半已经不在，只退这一半会对不上
  const a = mine.at(-1), b = theirs.at(-1); if (!a && !b) return; box?.blur?.();   // 正在输入的框也要换成退回后的内容，换好以后光标还给它
  const again = () => requestAnimationFrame(() => requestAnimationFrame(() => { if (box?.isConnected && document.activeElement === document.body && box.matches('input,textarea')) box.focus({ preventScroll: true }); }));
  // 舞台上的步骤在舞台上直接退，不离开舞台；其他页面的步骤先回到那一页
  const host = window.DeskHost, stage = !window.STUDIO_WORKSHOP_NAV.isOpen(), away = page => page && (stage ? page !== 'story' : host.feature !== page);
  // 同一步写在两处的（例如新建事件并放进剧情线），一起退回或重做
  if (a && b && a.where?.join && a.where.join === b.time) { const page = a.where.page || 'story'; if (away(page)) await window.STUDIO_WORKSHOP_NAV.openFeature(page); window.STUDIO_DOC[back ? 'undo' : 'redo'](); w.step(back); window.DeskHost.page?.s?.onChange?.(true); link(); tell(); soon(); again(); return; }
  const useStory = !a || b && (back ? (b.time || 0) > a.time : (b.time || 0) < a.time), page = useStory ? 'story' : a.where?.page;
  if (away(page) && !(useStory && host.feature === 'external-dialogues')) await window.STUDIO_WORKSHOP_NAV.openFeature(page);
  if (!useStory && (page === 'story' || !page)) { const e = w.step(back); host.page?.s?.onChange?.(true); if (e) toast((back ? '已撤销：' : '已重做：') + e.label); } else host.step?.(back); link(); tell(); soon(); again();
}

/* ── 另一版 ── 两处改过同一段文字时采用后保存的一版。没有留下的那一版由后端留存，在保存明细中查看、换回，重启后仍在 */
const versions = new Map(); let versionStep = 0; const STORY = new Set(['TalkCfg', 'OptionCfg', 'EvtCfg', 'PaperCfg']);
const wording = v => typeof v === 'string' ? v : Array.isArray(v) ? v.map(wording).filter(Boolean).join('\n') : v && typeof v === 'object' ? Object.values(v).map(wording).filter(Boolean).join('\n') : '';
/* 这一处此刻的文字。没有读入时以保存时留下的为准，内容已删除时是 null */
function current(x) { const w = work(pid()), v = own(w.now, x.table) ? (w.now[x.table][x.key] ? D.spot(w.now[x.table][x.key], x.path) ?? '' : null) : STORY.has(x.table) ? story()?.spot?.(x) : undefined; return v === undefined ? x.kept : v; }
/* 换回以后，原来采用的那一版就成了另一版 */
const others = x => { const now = JSON.stringify(current(x)), all = x.others.map(o => o.value), list = all.some(v => JSON.stringify(v) === now) ? [...all, x.kept] : all; return list.filter((v, i) => JSON.stringify(v) !== now && list.findIndex(o => JSON.stringify(o) === JSON.stringify(v)) === i && wording(v)); };
const replaced = (id = pid()) => id && !fixed(project(id)) ? (versions.get(id) || []).filter(x => others(x).length).reverse() : [];
function replacedBy(id, more, say) {
  if (!more.length) return false; versionStep++; const fresh = new Map(more.map(x => [x.id, x])); versions.set(id, [...(versions.get(id) || []).filter(x => !fresh.has(x.id)), ...fresh.values()]);
  if (pid() !== id || !say) return false; const x = [...fresh.values()].at(-1), n = fresh.size, text = (n > 1 ? `${n} 处文字` : `${called(x)}的${x.field || '文字'}`) + '在别处也有修改，已采用本窗口的内容。另一版保留在保存明细中。';
  toast(text, 'note'); for (const ms of [2400, 4800]) setTimeout(() => { if (document.querySelector('#toast-region')?.textContent === text) toast(text, 'note'); }, ms); return true;   // 这句话比较长，多留一会儿
}
/* 这次保存整理过编号：留存的记录跟着换，后端存的那一份也已换好 */
function renumbered(id, maps) { const list = versions.get(id); if (!maps || !list?.length) return; versionStep++; versions.set(id, list.map(x => ({ ...x, key: String(maps[x.table]?.[x.key] ?? x.key) }))); }
const called = x => x.label + (x.name ? `“${x.name}”` : '');
/* 读取期间保存过或移除过记录的，读到的已经过时，再读一次 */
async function readVersions(id) { for (let k = 0; k < 5; k++) { const at = versionStep, r = await api('draft', { projectId: id, versions: {} }).catch(() => null); if (!r?.versions) return; if (at !== versionStep) continue; versions.set(id, r.versions); return tell(); } }
async function forgetVersions(ids) { versionStep++; const id = pid(), r = await api('draft', { projectId: id, versions: { drop: ids } }); versions.set(id, r.versions || []); tell(); }
async function adopt(x, value) {
  const id = pid(); if (locked(id)) return false; if (running) await running.catch(() => {});
  // 别处可能刚整理过编号：先与磁盘对齐，再按最新的编号找到这一处
  await sync().catch(() => {}); await readVersions(id); x = pid() === id && (versions.get(id) || []).find(v => v.id === x.id); if (!x) return false;
  if (STORY.has(x.table)) return !!await story()?.swap?.(x, value);
  const w = work(id); if (!own(w.base, x.table)) x.table === '@manifest' ? await manifest(id) : await new D.Store(project(id)).load([x.table]); const row = w.now[x.table]?.[x.key]; if (!row) return false;
  w.edit(() => { w.now = { ...w.now, [x.table]: { ...w.now[x.table], [x.key]: D.setSpot(row, x.path, structuredClone(value)) } }; }, '采用另一版', null, { page: window.DeskShell?.pageOfTable?.(x.table) || window.DeskHost?.feature }); window.DeskHost?.page?.s?.onChange?.(); return true;
}
/* 没有未保存的修改时，底部的保存状态同样可以点开 */
function offer() { const b = document.getElementById('studio-save-state'), n = b?.disabled && b.textContent === '已保存' ? replaced().length : 0; if (n) { b.disabled = false; b.textContent = `已保存 · ${n} 处文字有另一版`; } }
addEventListener('studio-nav-change', () => {
  const bar = document.getElementById('desk-hints'); if (bar) new MutationObserver(offer).observe(bar, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['disabled'] }); offer();
  // 按下到松开之间底栏重画过时，Safari 的内核不再发出点击，在松开时补上
  bar?.addEventListener('pointerup', e => { const b = e.target.closest?.('#studio-save-state'); if (!b || !replaced().length) return; let hit = false; const heard = () => { hit = true; }; addEventListener('click', heard, { capture: true, once: true }); setTimeout(() => { removeEventListener('click', heard, true); if (!hit && !document.querySelector('.sv-pop')) show(b); }, 0); });
}, { once: true }); addEventListener('desk-save-change', offer);

/* ── 未保存的修改 ── */
const verb = (w, t, k, kind) => kind === 'remove' ? w.orig[t]?.[k] ? '恢复原版' : '删除' : w.base[t]?.[k] ? '修改' : w.orig[t]?.[k] ? '修改原版' : '新增';
const LABEL = { '@manifest': '模组信息', EventFolderCfg: '剧情线', EventNoteCfg: '事件备注' }, HIDDEN = new Set(['SwitchNoteCfg']);
function list(id = pid()) {
  if (!id) return []; const w = work(id), out = [];
  for (const [t, c] of Object.entries(w.patch())) { const label = LABEL[t] || D.tableLabel(t); if (HIDDEN.has(t)) continue; const name = (r, k) => t === '@manifest' ? '模组信息' : t === 'EventNoteCfg' ? D.strip(D.nameOf(window.STUDIO_DOC?.S?.doc?.events?.[k])) || `事件 ${k}` : D.strip(D.nameOf(r)) || `${label === t ? '条目' : label} ${k}`; for (const [k, r] of Object.entries(c.set)) out.push({ t, k, name: name(r, k), label: w.meta[t]?.label || label, verb: verb(w, t, k) }); for (const k of c.remove) out.push({ t, k, name: name(w.base[t][k], k), label: w.meta[t]?.label || label, verb: verb(w, t, k, 'remove') }); }
  for (const x of held(id) ? heldList(id) : story()?.list() || []) out.push(x); return out;
}
/* 改动条数，界面随时显示，所以剧情部分只在内容变了以后重算 */
let storyCount = 0, stale = true; addEventListener('studio-story-change', () => { stale = true; });
function count(id = pid()) { if (!id) return 0; let n = 0; for (const [t, c] of Object.entries(work(id).patch())) if (!HIDDEN.has(t)) n += Object.keys(c.set).length + c.remove.length; if (held(id)) return n + (heldList(id).length || 1); if (!story()?.dirty()) return n; if (stale) { try { storyCount = story().list().length; } catch { storyCount = 1; } stale = false; } return n + storyCount; }
function revert(t, k) {
  const w = work(pid()); w.edit(() => {
    const rows = { ...w.now[t] }, back = w.base[t]?.[k]; if (back) rows[k] = back; else delete rows[k];
    // 一个事件只属于一条剧情线：退回其中一条时，从其他剧情线里移出
    if (t === 'EventFolderCfg' && back) for (const [x, r] of Object.entries(rows)) if (x !== k && r.events?.some(e => back.events?.includes(e))) rows[x] = { ...r, events: r.events.filter(e => !back.events.includes(e)) };
    w.now = { ...w.now, [t]: rows };
  }, '放弃修改', null, { page: window.DeskHost?.feature }); window.DeskHost?.page?.s?.onChange?.();
}
function show(at) {
  let rows = [], seen = []; const word = { 新增: 'new', 删除: 'cut' }, html = () => { rows = list(); seen = replaced(); const n = rows.length; return (n || !seen.length ? `<h3>未保存的修改<small class="num">${n}</small></h3>${failed.length ? `<p class="bad">上次保存时有内容未能写入磁盘，将自动重试。</p>` : ''}${draftBad ? '<p class="bad">草稿未能写入，关闭编辑器将丢失未保存的修改。</p>' : ''}<div>${rows.slice(0, 120).map((x, i) => `<button type="button" data-i="${i}"><em class="${word[x.verb] || ''}">${x.verb}</em><strong>${esc(x.name)}</strong><small>${esc(x.label)}</small>${x.t && !x.story ? `<i data-back="${i}" role="button" aria-label="放弃此项">${ico('undo')}</i>` : ''}</button>`).join('') || '<p class="note">没有未保存的修改。</p>'}${n > 120 ? `<p class="note">另有 ${n - 120} 处修改。</p>` : ''}</div>` : '') + (seen.length ? `<section><h3>另一版<small class="num">${seen.length}</small><span class="sp"></span>${seen.length > 1 ? '<button type="button" class="quiet" data-forget="all">移除全部记录</button>' : ''}</h3><p class="note">同一处文字在别处也有修改，已采用后保存的一版。</p>${seen.slice(0, 40).map((x, i) => { const now = current(x); return `<article data-key="${x.id}"><header><strong>${esc(called(x))}</strong><small>${esc(x.field)}</small><button type="button" class="icon-button bare" data-forget="${x.id}" aria-label="移除记录">${ico('x')}</button></header>${now === null ? '<p class="note">所在内容已删除。</p>' : `<div><em>当前</em><p>${esc(wording(now)) || '<i>空白</i>'}</p></div>`}${others(x).map((v, k) => `<div><em class="new">另一版</em><p>${esc(wording(v))}</p><button type="button" ${now === null ? 'data-copy' : 'data-use'}="${i}" data-n="${k}">${now === null ? '复制文字' : '采用此版'}</button></div>`).join('')}</article>`; }).join('')}</section>` : '') + (n ? `<footer><button type="button" class="quiet danger-text" data-drop>放弃全部修改</button><span class="sp"></span><button type="button" class="primary" data-save>保存</button></footer>` : ''); };
  D.pop(at, `<div class="sv-pop">${html()}</div>`, { width: 380, side: 'top', setup(node, close) { const box = node.firstElementChild, edge = node.getBoundingClientRect(), draw = () => D.morph(box, html()); node.style.top = 'auto'; node.style.bottom = Math.max(8, innerHeight - edge.bottom) + 'px'; if (seen.length) readVersions(pid()).then(() => { if (node.isConnected && !node.inert) draw(); }); node.onclick = async e => {
    const cut = e.target.closest('[data-forget]'); if (cut) { const id = cut.dataset.forget; if (id === 'all' && !await D.ask({ title: '移除全部记录', text: `将移除 ${seen.length} 处另一版文字，无法撤销。`, yes: '移除', danger: true })) return; await forgetVersions(id === 'all' ? 'all' : [id]).catch(fail); return seen.length > (id === 'all' ? seen.length : 1) || rows.length ? draw() : close(); }
    const copy = e.target.closest('[data-copy]'); if (copy) { await navigator.clipboard.writeText(wording(others(seen[copy.dataset.copy])[copy.dataset.n])); return toast('已复制文字。'); }
    const use = e.target.closest('[data-use]'); if (use) { const x = seen[use.dataset.use]; try { if (await adopt(x, others(x)[use.dataset.n])) { toast('已采用另一版，可以撤销。'); draw(); } else toast('所在内容正在读取或已变化，请稍后重试。', 'note'); } catch (error) { fail(error); } return; }
    const back = e.target.closest('[data-back]'); if (back) { const x = rows[Number(back.dataset.back)]; revert(x.t, x.k); return close(); }
    if (e.target.closest('[data-save]')) { close(); return run(); } if (e.target.closest('[data-drop]')) { close(); if (await D.ask({ title: '放弃全部修改', text: `将放弃 ${rows.length} 处未保存的修改，无法撤销。`, yes: '放弃', danger: true })) await drop(); return; }
    const b = e.target.closest('[data-i]'); if (b) { const x = rows[Number(b.dataset.i)]; close(); if (x.t === '@manifest') window.STUDIO_NAV.openPage('manifest'); else if (['EventFolderCfg', 'EventNoteCfg'].includes(x.t)) window.STUDIO_NAV.openPage('story'); else if (x.verb !== '删除') window.DeskShell.openRecord(x.t, x.k, x.name); }
  }; } });
}
async function drop() {
  const id = pid(); if (running) await running.catch(() => {}); await window.STUDIO_DISCARD_STORY?.(); await wait(0); work(id).discard(); link();   // 剧情退回原来的编号时，剧情线、备注和大纲会跟着换号，等它们换完再退回
  failed = []; notes = []; kept.delete(id); leftover.delete(id); for (const h of loose.values()) h.drop?.();
  await keep(true).catch(() => {}); await window.DeskHost?.reload?.(); tell();
}
/* 换模组或关闭窗口前：修改都进草稿 */
async function park() { D.commit(); story()?.flush?.(); if (running) await Promise.race([running.catch(() => {}), wait(10000)]); await keep(true); }   // 保存迟迟没有答复时先留草稿，不拖住关闭
/* 离开这个模组：剧情不再留在内存里，下次打开从草稿接上。草稿没写成时不能离开 */
async function leave() { const id = pid(); if (!id || locked(id)) return true; await writing.catch(() => {}); if (dirty(id)) { await keep(true).catch(() => {}); if (draftBad) return false; } restored.delete(id); sent.delete(id); D.Work.drop(id); kept.delete(id); leftover.delete(id); return true; }

/* ── 版本 ── 窗口自己写的每一次都知道写之前和写之后的版本，剩下的就是别处的修改 */
let known = null;
function wrote(id, before, after, tables = []) {
  if (id !== pid()) return; if (known === before) known = after; else if (known !== after) setTimeout(look, 400);
  if (tables.some(t => ['EvtCfg', 'TalkCfg', 'OptionCfg'].includes(t))) setTimeout(() => sync(tables).catch(() => {}), 0); else story()?.wrote?.(before, after); const w = work(id); if (w.revision === before) w.revision = after; const open = tables.filter(t => own(w.base, t)); if (open.length) reload(id, open).catch(() => {});
}

/* ── 别处的修改 ── AI 助手、游戏或其他程序改过模组文件时读入新内容，未保存的修改仍留在上面 */
const NARRATIVE = new Set(['EvtCfg', 'TalkCfg', 'OptionCfg', 'PaperCfg', 'AudioCfg', 'editor-state', 'audio-cues', 'deleted-talks']);
let syncing = null, more = null;
async function sync(tables = null) {
  if (syncing) { more = tables && more !== true ? [...(more || []), ...tables] : true; return syncing; }
  syncing = (async () => {
    if (running) await running.catch(() => {}); const id = pid(); if (!id || !project(id)) return; const seen = (await api('project-revision?' + new URLSearchParams({ id })).catch(() => null))?.revision || null; if (pid() !== id) return; const w = work(id), plain = tables && tables.every(t => /Cfg$/.test(t)), names = Object.keys(w.base).filter(t => /Cfg$/.test(t) && (!plain || tables.includes(t)));
    if (w.doubt) await settle(id, w).catch(() => {});
    const s = story(), S = window.STUDIO_DOC?.S, need = s?.window?.() ? SHARED.filter(t => !tables || tables.includes(t)).filter(t => !names.includes(t)) : [];
    // 人物、背景等只换掉变了的行；事件和对话要重新接一次
    // 接上之前先留好草稿：新写的对话若与别处的撞了编号，后端按草稿里的全部新内容挑选空号
    if (s?.window?.() && (!tables || tables.some(t => NARRATIVE.has(t)))) { if (s.dirty()) await keep(true).catch(() => {}); await s.rebase(); } else if (need.length) names.push(...need);
    if (names.length) await new D.Store(project(id)).load([...new Set(names)]); if (w.base['@manifest'] && (!tables || tables.includes('manifest'))) await manifest(id); if (pid() !== id) return; link();
    // 读取期间对方可能又写了一次：版本停在读之前的那一版，下一次查看时再读。剧情的版本只有后端确认内容没有变过才往前走，否则旧底稿会被当成最新，保存时盖掉对方刚写的句子
    const open = S?.doc && s?.window?.() || null; known = seen; try { const r = await api('project-revision?' + new URLSearchParams({ id, ...open })); if (open && r.unchangedStory && s.revision === open.revision) s.advance(r.revision); if (r.revision !== seen) setTimeout(look, 400); } catch { known = null; }
    await window.STUDIO_IDS?.refresh?.(id); const page = window.DeskHost?.page; if (page?.s) page.s.onChange(true); readVersions(id); tell(); dispatchEvent(new CustomEvent('desk-synced', { detail: { project: id, tables } }));
  })(); try { await syncing; } catch (e) { if (e.later) setTimeout(() => sync(tables).catch(() => {}), 4000); else throw e; } finally { syncing = null; const next = more; more = null; if (next) await sync(next === true ? null : next); }
}
let seenAt = 0;
async function look() {
  const id = pid(); if (!id || !project(id) || running || syncing || document.hidden || window.STUDIO_BOOTSTRAPPING || window.STUDIO_PREVIEW_ACTIVE?.() || Date.now() - seenAt < 300) return; seenAt = Date.now(); const before = known;
  try { const r = await api('project-revision?' + new URLSearchParams({ id })); if (pid() !== id || running || syncing) return; if (known === before && r.revision !== known) { const read = known ?? story()?.revision ?? work(id).revision; if (!read || read === r.revision) known = r.revision; else await sync(); } } catch { /* 下次再看 */ }
}
addEventListener('focus', () => setTimeout(look, 200)); setInterval(look, 20000);
/* 改号时，把其他页面里还没保存的行和撤销记录里的行一起交给后端改写 */
function looseRows(pattern) {
  const w = work(pid()), rows = [], seats = [], add = (t, row, put) => { if (row && /Cfg$/.test(t) && !SHARED.includes(t) && !['EventFolderCfg', 'EventNoteCfg', 'SwitchNoteCfg', 'StoryOutlineCfg'].includes(t) && pattern.test(JSON.stringify(row))) { rows.push([t, row]); seats.push(put); } };
  for (const [t, c] of Object.entries(w.patch())) for (const [k, row] of Object.entries(c.set)) add(t, row, v => { w.now = { ...w.now, [t]: { ...w.now[t], [k]: v } }; });
  for (const steps of [w.past, w.future]) for (const e of steps) for (const r of e.rows) for (const i of [2, 3]) add(r[0], r[i], v => { r[i] = v; });
  return { rows, put(values) { values.forEach(([, v], i) => seats[i](v)); if (values.length) w.tell(); } };
}

/* 事件换了编号，大纲里指向它和它的选项的章节跟着换；撤销换号时也会收到同样的消息。磁盘上的大纲由后端在保存剧情时一起改 */
let optionMap = {}; addEventListener('studio-story-change', () => { optionMap = window.STUDIO_DOC?.S?.idMappings?.OptionCfg || {}; });
addEventListener('studio-events-renumbered', e => {
  const events = e.detail, was = optionMap, w = work(pid()), T = 'StoryOutlineCfg';
  queueMicrotask(() => {
    const to = window.STUDIO_DOC?.S?.idMappings?.OptionCfg || {}, options = {}; if (!own(w.now, T)) return; for (const k of new Set([...Object.keys(was), ...Object.keys(to)])) { const a = Number(was[k] ?? k), b = Number(to[k] ?? k); if (a !== b) options[a] = b; }
    const put = (m, v) => Array.isArray(v) ? v.map(x => put(m, x)) : typeof v === 'number' && own(m, v) ? Number(m[v]) : v, both = { ...options, ...events }, part = p => !p?.events ? p : { ...p, events: p.events.map(c => {
      const out = { ...c }; for (const k of ['link', 'original', 'after', 'not_after', 'then']) if (k in out) out[k] = put(events, out[k]); if ('after_option' in out) out.after_option = put(options, out.after_option);
      if (Array.isArray(out.condition)) out.condition = out.condition.map(x => Array.isArray(x) ? [...x.slice(0, 2), ...put(both, x.slice(2))] : x); return out;
    }) };
    const turn = r => { if (!r) return r; const next = { ...part(r), ...(r.next ? { next: part(r.next) } : {}) }; return JSON.stringify(next) === JSON.stringify(r) ? r : next; }, rows = Object.fromEntries(Object.entries(w.now[T]).map(([k, r]) => [k, turn(r)]));
    for (const steps of [w.past, w.future]) for (const s of steps) for (const r of s.rows) if (r[0] === T) for (const i of [2, 3]) r[i] = turn(r[i]);   // 撤销记录里的也一样，退回时不会指回原来的编号
    if (Object.keys(rows).some(k => rows[k] !== w.now[T][k])) w.edit(() => { w.now = { ...w.now, [T]: rows }; }, null);
  });
});

const watch = id => { const w = work(id); if (w.watched) return; w.watched = true; w.listeners.add(() => { if (pid() === id) { tell(); soon(); } }); };
/* 打开模组时先接上草稿，再显示页面 */
const begin = async id => { if (begin.id !== id) { begin.id = id; known = null; failed = []; notes = []; } watch(id); await restore(id); if (known === null) look(); };
addEventListener('studio-project-ready', () => { const id = pid(); if (id) begin(id); }); addEventListener('studio-story-change', () => { tell(); soon(); });
addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') keep(true).catch(() => {}); });
addEventListener('pagehide', () => {
  const id = pid(); if (!id) return; const over = work(id).replaced(), said = { projectId: id, window: alone, closed: true }, rest = leftover.get(id) || {}; let body = JSON.stringify(said);
  // 离开的瞬间等不了剧情整理修改，其他页面和没提交的输入可以直接带上；超出浏览器允许的大小时，以刚才的草稿为准
  if (restored.has(id) && !fixed(project(id))) try { const tables = layPatch(rest.tables, work(id).patch()), more = texts(id), s = lastStory.get(id) || rest.held || rest.story || null; if (Object.keys(tables).length || s || Object.keys(more).length) { const full = JSON.stringify({ ...said, data: { version: 2, tables, story: s, loose: more, ...(over.length ? { replaced: over } : {}) } }); if (full !== body && new Blob([full]).size < 60000) body = full; } } catch { /* 至少说明窗口已关闭 */ }
  fetch('/api/draft', { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json', 'X-Studio-Token': window.STUDIO_TOKEN }, body }).catch(() => {});
});
const forget = () => { const id = pid(); D.Work.drop(id); restored.delete(id); sent.delete(id); };
/* 模组已删除：放下它的全部内容，不再询问保存 */
const abandon = () => { const id = pid(), S = window.STUDIO_DOC?.S; if (S) { S.dirty = false; S.doc = null; } forget(); kept.delete(id); leftover.delete(id); failed = []; tell(); };
D.save = { run, begin, replaced, adopt, land, dirty, count, forget, abandon, list, show, step, park, leave, drop, manifest, sync, link, wrote, hold, take, nudge: soon, loose: looseRows, chore: (key, fn) => chores.set(key, { fn, project: pid() }), get busy() { return !!running; }, get syncing() { return !!syncing; }, get failed() { return failed; }, get notes() { return notes; }, get draftBad() { return draftBad; }, get pending() { return pending(); }, get revision() { return story()?.revision || work(pid())?.revision; }, flush: () => keep(true), restored: id => restored.has(id) };
})();
