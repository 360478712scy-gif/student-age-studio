/* 剧情文档（事件、对话、选项……）按编辑台的数据接口读写。底层还是 app.js 的那份文档，撤销和保存共用。 */
(() => {
'use strict';
const D = window.Desk, A = () => window.STUDIO_DOC, own = Object.hasOwn;
const KEYS = { EvtCfg: 'events', TalkCfg: 'talks', OptionCfg: 'options', PersonCfg: 'persons', ModFaceCfg: 'faces', BgCfg: 'backgrounds', CGCfg: 'cgs', PaperCfg: 'papers', ActionCfg: 'actions', ActionEvtCfg: 'actionEvents', InteractCfg: 'interactions', GiftEvtCfg: 'giftEvents', MinigameActionCfg: 'minigameActions' };
class DocStore extends D.Store {
  constructor(project) { super(project); this.tables = []; this.nest = 0; }
  /* 事件页和右侧设置会同时听着同一份文档 */
  set onChange(fn) { this.pageChange = fn; } get onChange() { return quiet => { this.pageChange?.(quiet); this.panels?.forEach(f => f(quiet)); }; }
  get doc() { return A().S.doc || {}; }
  get S() { return A().S; }
  rowsOf(t) { return this.doc[KEYS[t]] || null; }
  mine(t, id) { const rows = this.rowsOf(t); return !!rows && String(id) in rows && !(t === 'EvtCfg' && false); }
  native(t, id) { return t === 'EvtCfg' ? own(this.orig.EvtCfg || {}, String(id)) || !!this.S.catalogAll?.events?.has(String(id)) : own(this.refs[t] || {}, String(id)) && !this.own[t]?.has(String(id)); }
  nativeCount(t) { return t === 'EvtCfg' && !this.orig.EvtCfg ? Math.max(0, Object.keys(this.refs.EvtCfg || {}).length - (this.own.EvtCfg?.size || 0) + (this.S.catalogAll?.events?.size || 0)) : super.nativeCount(t); }
  get(t, id) { return this.rowsOf(t)?.[id] ?? this.orig[t]?.[id] ?? this.refs[t]?.[id] ?? null; }
  local(t) { return this.rowsOf(t) || {}; }
  all(t) { return { ...this.refs[t], ...this.rowsOf(t) }; }
  value(t, id, path) { return D.dig(this.get(t, id), D.parts(path)); }
  /* 物品、属性等不在剧本里的表，以其他页面尚未保存的内容为准 */
  ref(t, id) { return t === 'TalkCfg' ? null : this.alias?.[t]?.[id] ?? this.rowsOf(t)?.[id] ?? (own(this.w.now, t) ? this.w.now[t][id] ?? this.w.orig[t]?.[id] : this.refs[t]?.[id]); }
  refRows(t) { return { ...(own(this.w.now, t) ? { ...this.w.orig[t], ...this.w.now[t] } : this.refs[t]), ...(t === 'TalkCfg' ? {} : this.rowsOf(t)) }; }
  need(...tables) { const have = new Set(['PersonCfg', 'BgCfg', 'CGCfg'].filter(t => this.rowsOf(t))); return super.need(...tables.filter(t => !have.has(t))); }
  edit(label, key, fn) {
    if (typeof key === 'function') { fn = key; key = null; } if (this.nest) return fn(this); if (this.readOnly) throw Error('订阅模组仅供查看，创建副本后可编辑。');
    let out; this.nest++; try { if (A().mutate(label, () => { out = fn(this); }, key, this.live?.() ?? false) === false) return; } finally { this.nest--; } this.onChange(); return out;
  }
  /* 连续打字只记一步，也不重算整份文档 */
  set(t, id, path, value, opt = {}) {
    const keys = D.parts(path), rows = this.rowsOf(t); if (!rows) throw Error('该内容不在当前剧本中。');
    const write = () => { let row = rows[id]; if (!row) { const base = this.orig[t]?.[id] || this.refs[t]?.[id]; if (!base) throw Error('该内容已不存在。'); row = rows[id] = structuredClone(base); } const top = keys[0], next = keys.length > 1 ? D.put(row[top], keys.slice(1), value) : value; if (next === undefined) delete row[top]; else row[top] = next; };
    if (this.nest) return write(); const key = opt.key === undefined ? t + '|' + id + '|' + keys.join('.') : opt.key;
    if (key && typeof value !== 'object') { if (!A().editable()) return; A().history(opt.label || '修改', key); write(); A().updateTextDirty(); this.live?.(t, id, path); this.onChange(); return; }
    return this.edit(opt.label || '修改', key, write);
  }
  add(t, row, id = null) { const key = String(id ?? row.id ?? this.newId(t)); this.edit('新增', () => { this.rowsOf(t)[key] = { ...structuredClone(row), id: Number(key) }; const list = this.S.localIds[KEYS[t]] ??= []; if (!list.map(String).includes(key)) list.push(Number(key)); }); return key; }
  remove(t, ...list) { return this.edit('删除', () => { for (const id of list.flat()) delete this.rowsOf(t)[id]; }); }
  newId(t, owner) { return window.STUDIO_IDS.allocate(t, this.all(t), owner); }
  get past() { return A()?.S.undo || []; }
  get future() { return A()?.S.redo || []; }
  undo() { const e = this.past.at(-1); if (!e) return null; A().undo(); this.onChange(); return { label: e.label }; }
  redo() { const e = this.future.at(-1); if (!e) return null; A().redo(); this.onChange(); return { label: e.label }; }
  get dirty() { return !!A()?.S.dirty; }
  get revision() { return A()?.S.revision; } set revision(v) { if (v && A()) A().S.revision = v; }
  discard() { window.STUDIO_DISCARD_STORY?.(); this.onChange(); }
}
let shared = null;
/* 同一个模组只建一份，右侧设置和事件页共用已经取到的名字和图标 */
D.docStore = project => { if (!shared || shared.project.id !== project.id) shared = new DocStore(project); shared.readOnly = !!(project.readOnly || project.readonly); return shared; };
D.DocStore = DocStore;
})();
