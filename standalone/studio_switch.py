"""A switch is taken out of a story. Every place that asked for it goes on as if it had always been on, or always off.

What is only there for the other case goes with it: lines, options, whole events, posts and messages. Everything else stays as
it was written, and the answer names what has changed and what is gone. All of it is one save.
"""
import references
import server
from plain import clone
from studio_agent import SEVERAL, AgentError, choices, ids, is_number
from studio_logic import ALWAYS, NEEDS_CONDITION, NEVER
from studio_plot import STORY, asked, called, homes, release, unique

STATES = {'开启': True, '已开启': True, 'on': True, '关闭': False, '未开启': False, 'off': False}
SHOWN_ON_ITS_OWN = ('KZoneContentCfg', 'PhoneMsgCfg')  # a post or a message that can never come is nothing; goods, goals and the like stay in their lists


def find(author, project, values):
    """{number: name} of the switches somebody means, all of them the mod's own."""
    import bench_api
    known, own, out = bench_api._switch_rows(author.store, author.store.project(project['id']), {}, server), author.store.editing_rows(author.store.project(project['id']), 'ToggleCfg'), {}
    for value in values:
        hits = [str(int(value))] if is_number(value) else [k for k, r in known.items() if r.get('name') == str(value).strip()]
        if len(hits) != 1 or hits[0] not in known and hits[0] not in own:
            raise AgentError(f'找不到开关“{value}”。用 list_switches 查看。' if not hits or hits[0] not in known else f'名为“{value}”的开关有多个，请写编号：{SEVERAL(hits)}。')
        if hits[0] not in own:
            raise AgentError(f'“{known[hits[0]].get("name") or value}”是原版开关，原版剧情仍在使用，不能去掉。')
        out[int(hits[0])] = (known.get(hits[0]) or {}).get('name') or hits[0]
    return out


def places(author, project, found):
    """In how many places of the mod these switches are asked for or turned, and which."""
    out = [p for n in found for s in author.switches(project['id'], str(n))['switches'] if s['id'] == n for p in s['places'] if not p.endswith('，原版')]
    return list(dict.fromkeys(out))


class Settled:
    """What the conditions and effects of one save become once these switches are always on, or always off."""

    def __init__(self, author, draft, found, on):
        self.a, self.draft, self.found, self.on = author, draft, found, on
        self.changed, self.gone, self.lines, self.options, self.beside, self.ordered = [], [], set(), [], set(), []
        doc, (line, option) = draft.doc, homes(draft.doc)
        flips = lambda r: any(self.about(e) and (e[1] > 0) == on for f in ('effect', 'effect2') for e in r.get(f) or [])
        self.turned = list(dict.fromkeys(home(int(i)) for key, home in (('talks', line), ('options', option)) for i, r in doc[key].items() if isinstance(r, dict) and author._own(doc, key, i) and flips(r)))  # the events in which it was turned

    def instead(self, rows, had, event=0):
        """What waited for the switch alone waited for the story that turned it. Without that it would come from the very beginning."""
        turned = [e for e in self.turned if str(e) in self.draft.doc['events'] and e != event]
        if not turned or len(turned) > 2 or event in self.turned or any(asked(c) and asked(c)[1] for c in rows) or not any(self.about(c) and c[1] > 0 for c in had):
            return rows
        self.ordered.append('或'.join(f'“{self.draft.doc["events"][str(e)].get("title") or e}”' for e in turned))
        return [[3, 1, *turned], *rows]

    def about(self, c):
        return isinstance(c, list) and len(c) > 2 and c[0] == 100 and type(c[1]) in (int, float) and abs(c[1]) == 10 and c[2] in self.found

    def judged(self, rows):
        """(the conditions that are left, whether they can still hold), or None when they say nothing about the switch."""
        if not isinstance(rows, list) or not any(map(self.about, rows)):
            return None
        return [c for c in rows if not self.about(c)], all((c[1] > 0) == self.on for c in rows if self.about(c))

    def quiet(self, rows):
        return [e for e in rows if not self.about(e)] if isinstance(rows, list) and any(map(self.about, rows)) else None

    # ── the story ──
    def leave(self, starts):
        """This way is never taken again."""
        self.beside |= set(self.a._walk(self.draft.doc, [t for t in starts if t]))

    def story(self):
        import studio_lines
        doc, draft, own = self.draft.doc, self.draft, self.a._own
        for table, key in STORY.items():
            for ident in [i for i in doc[key] if own(doc, key, i)]:
                for field in ('effect', 'effect2'):
                    left = self.quiet(doc[key][ident].get(field))
                    if left is not None:
                        draft.row(key, ident)[field] = left
                        self.changed.append((table, int(ident)))
        for ident in [i for i in doc['talks'] if own(doc, 'talks', i)]:
            got = self.judged(doc['talks'][ident].get('check'))
            if got is None:
                continue
            row, (left, holds) = draft.row('talks', ident), got
            self.leave(ids(row.get('nextTalk')) if not holds else ids(row.get('nextTalk2')) if not left else ())
            if not holds:
                row['nextTalk'] = list(ids(row.get('nextTalk2')))
            row.update({'check': left if holds else [], **({} if holds and left else {'nextTalk2': []})})
            for f in list(doc['branchFolders'].values()):  # a branch that is kept by its condition has none any more
                if f.get('kind') == 'condition' and int(ident) in (f.get('routerId'), f.get('exitId'), f.get('endId')):
                    parent = f.get('parentTalkId')
                    for other in [k for k, g in doc['branchFolders'].items() if g.get('kind') == 'condition' and g.get('parentTalkId') == parent]:
                        doc['branchFolders'].pop(other)
            self.changed.append(('TalkCfg', int(ident)))
            if not studio_lines.spoken(row) and not row['check'] and not any(row.get(k) for k in ('effect', 'roles', 'bg', 'screenEffect', 'option')) and ids(row.get('nextTalk')):  # it was only there to judge
                studio_lines.steer(draft, {int(ident): ids(row['nextTalk'])})
                draft.redirect[ident] = ids(row['nextTalk'])
                draft.drop('talks', ident)
            else:
                self.a._close(draft, [int(ident)])
        asker = {}
        for t, r in doc['talks'].items():
            for o in choices(r):
                asker.setdefault(o, []).append(int(t))
        for ident in [i for i in doc['options'] if own(doc, 'options', i)]:
            got = self.judged(doc['options'][ident].get('precondition'))
            if got and not got[1]:
                self.option(int(ident), asker.get(int(ident), ()))
                continue
            if got:
                draft.row('options', ident)['precondition'] = got[0]
                self.changed.append(('OptionCfg', int(ident)))
            got = self.judged(doc['options'][ident].get('check'))
            if got:
                row, (left, holds) = draft.row('options', ident), got
                if not holds:
                    self.leave(ids(row.get('talkId')))
                    row.update(talkId=list(ids(row.get('talkId2'))), effect=clone(row.get('effect2') or []))
                elif not left and not row.get('miniGame'):
                    self.leave(ids(row.get('talkId2')))
                row.update({'check': left if holds else [], **({} if holds and left or row.get('miniGame') else {'talkId2': [], 'effect2': []})})
                self.changed.append(('OptionCfg', int(ident)))

    def option(self, ident, lines):
        """An option nobody can choose any more."""
        import studio_lines
        doc, draft = self.draft.doc, self.draft
        row = doc['options'][str(ident)]
        self.options.append((ident, called(self.a, doc, 'OptionCfg', ident, row)))
        for t in lines:
            line = draft.row('talks', t)
            left = [o for o in ids(line.get('option')) if o != ident]
            meet = studio_lines._meeting(self.a, draft, t) if not left else None
            line['option'] = left
            if not left and not ids(line.get('nextTalk')) and meet:
                line['nextTalk'] = [meet]
            doc['branchFolders'].pop(f'{t}:{ident}', None)
            self.a._close(draft, [t])
        self.leave([*ids(row.get('talkId')), *ids(row.get('talkId2'))])
        draft.drop('options', ident)

    def unheard(self):
        """Of the ways that are closed now, the lines nobody comes to by any other way."""
        from studio_lines import arrivals
        doc = self.draft.doc
        mine = {t for t in self.beside if str(t) in doc['talks'] and self.a._own(doc, 'talks', t) and doc.get('talkOwners', {}).get(str(t))}  # what begins outside the events is known elsewhere
        leads, asked = arrivals(doc), {o: t for t in mine for o in choices(doc['talks'][str(t)])}
        within = lambda k, i: k == 'talks' and i in mine or k == 'options' and i in asked
        kept = set(self.a._walk(doc, [t for t in mine if any(not within(k, i) for k, i, _ in leads.get(t, ()))]))
        for t in [t for t in self.a._read_in_order(doc, sorted(mine - kept)) if t in mine - kept]:
            row = doc['talks'][str(t)]
            self.gone.append(called(self.a, doc, 'TalkCfg', t, row))
            self.lines.add(t)
            for o in choices(row):
                if not any(o in choices(r) for k, r in doc['talks'].items() if int(k) not in mine - kept):
                    self.draft.drop('options', o)
            self.draft.drop('talks', t)
            self.draft.redirect[str(t)] = []
        if self.lines:
            cues = self.draft.cues() if (doc.get('audioCues') or {}) else None
            for t in self.lines if cues else ():
                cues['sfx'].pop(str(t), None)
            for g in list(cues['bgm']) if cues else ():
                g['talkIds'] = [t for t in ids(g.get('talkIds')) if t not in self.lines]
            if cues:
                cues['bgm'][:] = [g for g in cues['bgm'] if g['talkIds']]
            for name, f in list(doc['branchFolders'].items()):
                if f.get('parentTalkId') in self.lines:
                    doc['branchFolders'].pop(name)
                elif any(t in self.lines for t in ids(f.get('talkIds'))):
                    f['talkIds'] = [t for t in ids(f['talkIds']) if t not in self.lines]


def settle(author, mod, values, state):
    """Take switches out of a mod. `state`: “开启” or “关闭”, as which they count everywhere from now on."""
    import studio_lines
    import studio_records
    on = STATES.get(str(state).strip())
    if on is None:
        raise AgentError('switch_as 写“开启”（各处按一直开启处理）或“关闭”（按一直关闭处理）。')
    draft = author._draft(mod)
    doc, pid = draft.doc, draft.id
    author._readable(doc, 'talks', 'options', 'events')
    found = find(author, draft.project, values)
    work, native = Settled(author, draft, found, on), author.store.catalog_rows('EvtCfg')
    tables, folders, remarks = {}, author._side(pid, 'EventFolderCfg'), author._side(pid, 'EventNoteCfg')
    work.story()
    work.unheard()
    over, notes = [], []
    for ident in [i for i in doc['events'] if author._own(doc, 'events', i)]:
        got = work.judged(doc['events'][ident].get('condition'))
        if not got:
            continue
        if not got[1] and ident not in native:
            over.append(int(ident))
            continue
        row = draft.row('events', ident)
        got = work.instead(got[0], row['condition'], int(ident)) if got[1] else got[0], got[1]
        row['condition'] = got[0] or ([list(ALWAYS)] if int(row.get('type') or 0) in NEEDS_CONDITION else []) if got[1] else [list(NEVER), *got[0]]
        work.changed.append(('EvtCfg', int(ident)))
        notes += [] if got[1] else [f'“{row.get("title")}”是修改过的原版事件，已停用，不再出现。']
    told = [called(author, doc, table, ident, doc[STORY[table]].get(str(ident)) or {}) for table, ident in dict.fromkeys(work.changed) if str(ident) in doc[STORY[table]] and not (table == 'EvtCfg' and ident in over)]
    names = {e: doc['events'][str(e)].get('title') or str(e) for e in over}
    count = {e: len(author._chain(doc, e)) for e in over}
    for event in over:
        done, left, beside = release(author, draft, event)
        draft.drop('events', event)
        notes += [*done, *map(studio_lines.fault, left)]
        for name, part in beside.items():
            mine = tables.setdefault(name, {'set': {}, 'remove': [], 'base': {}})
            mine['set'].update(part['set']), mine['base'].update(part['base'])
    if over:
        import studio_outline
        notes += map(studio_lines.fault, studio_outline.orphaned(author, pid, set(over)))
        tables['EventFolderCfg'] = {'set': {k: {**f, 'events': [e for e in ids(f.get('events')) if e not in over]} for k, f in folders.items() if set(over) & set(ids(f.get('events')))}, 'remove': [], 'base': {k: f for k, f in folders.items() if set(over) & set(ids(f.get('events')))}}
        tables['EventNoteCfg'] = {'set': {}, 'remove': [str(e) for e in over if str(e) in remarks]}
    # what stands in other tables
    store, away, sheet = author.store.project(pid), [], studio_records.Sheet(author, {'id': pid}, doc)
    for name in [f[:-5] for f in author.store.cfg_files(store) if f.endswith('Cfg.json') and f[:-5] not in STORY and f[:-5] != 'ToggleCfg']:
        rows = {**author.store.editing_rows(store, name), **(tables.get(name) or {}).get('set', {})}
        orders = references.commands(author.store.table_schema(name).get('fields', [])) if rows else {}
        for ident, row in [(i, r) for i, r in rows.items() if isinstance(r, dict)]:
            new = clone(row)
            for field, kind in orders.items():
                got = work.judged(row.get(field)) if kind == 'condition' else None
                left = work.quiet(row.get(field)) if kind == 'effect' else work.instead(got[0], row[field]) if got and got[1] else [list(NEVER), *got[0]] if got else None
                if got and not got[1] and name in SHOWN_ON_ITS_OWN:
                    away.append((name, ident))
                elif left is not None:
                    new[field] = left
                    notes += [f'{called(author, doc, name, ident, row)}不会再出现，内容仍保留。不再需要时用 delete_records 删除。'] if got and not got[1] else []
            if new != row and (name, ident) not in away:
                part = tables.setdefault(name, {'set': {}, 'remove': [], 'base': {}})
                part['base'].setdefault(ident, clone(author.store.editing_rows(store, name).get(ident) or row))
                part['set'][ident] = new
                told.append(called(author, doc, name, ident, row))
    also = [part for t, i in away for part in studio_records._belonging(sheet, t, i)]
    also += [('PhoneMsgCfg', k) for t, i in away if t == 'PhoneMsgCfg' and int(i) % 100 == 1 for k in author.store.editing_rows(store, t) if k.isdigit() and int(k) // 100 == int(i) // 100]  # the answers and what is sent after them
    for name, ident in [*away, *[p for p in also if p not in away]]:
        part = tables.setdefault(name, {'set': {}, 'remove': [], 'base': {}})
        part['set'].pop(ident, None)
        if ident not in part['remove']:
            part['remove'].append(ident)
    notes += [f'原来只等开关的内容，改为等开启它的剧情（{"、".join(dict.fromkeys(work.ordered))}），先后不变。'] if work.ordered else []
    waits = [*(studio_lines._waiting(author, draft, 3, work.lines) if work.lines else ()), *(studio_lines._waiting(author, draft, 2, {o for o, _ in work.options}) if work.options else ())]
    notes += [studio_lines.fault(f'{w}要求选过或听过已去掉的内容，不会再成立，请改写条件。') for w in dict.fromkeys(waits)]
    tables['ToggleCfg'] = {'set': {}, 'remove': [str(s) for s in found]}
    tables['SwitchNoteCfg'] = {'set': {}, 'remove': [str(s) for s in found if str(s) in author._side(pid, 'SwitchNoteCfg')]}
    gone = {'事件': [f'“{names[e]}”（{count[e]} 句）' for e in over], '选项': [text for _, text in work.options], '对话': work.gone, '其他': unique([called(author, doc, t, i, author.store.editing_rows(store, t).get(i) or {}) for t, i in away])}
    summary = {'deleted': [{'table': 'ToggleCfg', 'id': s, 'name': name} for s, name in found.items()], 'as': '一直开启' if on else '一直关闭', 'changed': list(dict.fromkeys(told)), 'removed': {k: v for k, v in gone.items() if v}}
    result = author._save(draft, summary, {k: v for k, v in tables.items() if v['set'] or v['remove']})
    import bench_api
    left = [u for s in found for u in bench_api.switches(author.store, pid, server)['uses'].get(str(s)) or () if u.get('own')]
    if result.get('problems'):  # one table is looked at before the next one is written: only what the files say in the end counts
        result['problems'] = [p for p in result['problems'] if not p.startswith('以下位置仍引用被删除的内容')] or None
        result = {k: v for k, v in result.items() if v is not None}
    if left:
        notes.append(studio_lines.fault('以下位置仍提到已删除的开关，请改写：' + '；'.join(f'{u["table"]} {u["id"]}' for u in left[:20]) + '。'))
    return author._noted(list(dict.fromkeys(notes)), result)
