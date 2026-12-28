"""How events hang together: what one waits for and shuts out, what it hands over to, and what becomes of all that when an
event is divided, joined to another one, copied or taken away.

studio_author calls this with the Draft of one call; nothing here saves. Lines that move keep every word and everything they
carry. Whoever waited for something that moves or goes is told where to wait from now on, and what was changed comes back in
words, so that nothing of the author's changes without being named.
"""
import json
import re
import uuid

import references
import server
from plain import clone, same
from studio_agent import ENTRY, EXIT, AgentError, acts, choices, ids, speaker_of
from studio_logic import ALWAYS, NEEDS_CONDITION, NEVER, grade_of, is_time, season_of, span_text, when

STORY = {'TalkCfg': 'talks', 'OptionCfg': 'options', 'EvtCfg': 'events'}
SURE = {2, 20, 21, 22, 36, 37, 62, 520, 522, 523}  # kinds of events the game takes as soon as their condition holds: it never looks at their chance
OPENING = {2, 12, 14, 16, 30, 40, 61, 63, 71, 80, 90, 522, *range(801, 900), *range(901, 1000)}  # chosen once, when a round begins: what happens in that round comes too late for them
LIT = {0, 1, 10, 12, 14, 16, 30, 40, 50, 51, 60, 61, 63, 70, 71, 80, 90, 101, 102, *range(801, 900), *range(901, 1000)}  # what the end of another event can bring up; the player or the calendar starts the others
AGAIN = 2147483647  # how the editor writes “as often as you like”
LIGHTS = {(50, 1): (2, 4), (50, 100): (2, 3), (50, 4): (2, 3), (50, 10): (3, 4), (23, 100): (2, 3)}  # effects that bring an event up, and where they name it


# ── conditions ──
def asked(c):
    """(1 event | 2 option | 3 line | 30 line of this round, whether it has to have happened, [numbers]) of a condition about the story."""
    if isinstance(c, list) and len(c) > 2 and c[0] == 3 and type(c[1]) in (int, float) and abs(c[1]) in (1, 2, 3, 30):
        return int(abs(c[1])), c[1] > 0, [int(v) for v in c[2:4] if type(v) in (int, float) and v]
    return None


def favor(c):
    """Whether this row asks for a person's 好感."""
    return isinstance(c, list) and len(c) > 3 and c[:2] == [7, 1]


def luck(c):
    return isinstance(c, list) and len(c) == 3 and c[:2] == [0, 1]


def unique(rows):
    out = []
    for r in rows:
        if r not in out:
            out.append(r)
    return out


def gains(doc, event):
    """{person: (most, least)} of the 好感 one way through this event brings, going by the points a line or an option gives outright."""
    talks, options = doc['talks'], doc.get('options') or {}
    points = lambda rows, who: sum(e[3] for e in rows or [] if isinstance(e, list) and len(e) > 3 and e[:3] == [20, 1, who] and type(e[3]) in (int, float))
    numbers = lambda v: [int(t) for t in v or [] if type(t) in (int, float) and t]

    def ways(t):
        """[(option or line whose effects come on the way, which of its two effects, where it goes on)]."""
        row = talks[t]
        picks = [options[str(o)] for o in choices(row) if str(o) in options]
        if picks:
            return [(o, f, numbers(o.get(to))) for o in picks for f, to in (('effect', 'talkId'), *((('effect2', 'talkId2'),) if o.get('check') or o.get('miniGame') else ()))]
        return [({}, '', [n]) for n in numbers(row.get('nextTalk')) or [0]] + [({}, '', [n]) for n in (numbers(row.get('nextTalk2')) if row.get('check') or row.get('miniGame') else ())]

    def reach(start, who, pick):
        """The best (or the least) that can still come from here on, without going round in a circle."""
        known, open_, todo = {}, set(), [start]
        while todo:
            t = todo[-1]
            if t in known or t not in talks:
                todo.pop()
                continue
            on = [str(n) for _, _, to in ways(t) for n in to if n and str(n) in talks]
            fresh = [n for n in on if n not in known and n not in open_]
            if fresh and t not in open_:
                open_.add(t)
                todo += fresh
                continue
            known[t] = points(talks[t].get('effect'), who) + pick([points(o.get(f), who) + pick([known.get(str(n), 0) for n in to] or [0]) for o, f, to in ways(t)] or [0])
            todo.pop()
        return known.get(start, 0)
    starts = [str(t) for t in numbers((doc['events'].get(str(event)) or {}).get('talkId'))]
    inside, todo = set(), list(starts)
    while todo:
        t = todo.pop()
        if t in talks and t not in inside:
            inside.add(t)
            todo += [str(n) for _, _, to in ways(t) for n in to if n]
    people = {e[2] for t in inside for rows in [talks[t].get('effect'), *(o.get(f) for o, f, _ in ways(t) if f)] for e in rows or [] if isinstance(e, list) and len(e) > 3 and e[:2] == [20, 1]}
    return {who: (max(reach(t, who, max) for t in starts), min(reach(t, who, min) for t in starts)) for who in people}


# ── chance and repetition ──
def odds(row):
    """How likely the game takes an event in a round in which everything else holds."""
    code, rate = int(row.get('type') or 0), row.get('rate')
    share = next((c[2] for c in row.get('condition') or [] if luck(c)), 1)
    if code in SURE:
        return share
    spare = row.get('probability') or []
    base = rate if isinstance(rate, (int, float)) and rate > 0 else spare[0] if len(spare) == 1 else spare[1] if len(spare) == 2 and spare[0] == 1 else 0
    return base * share


def set_odds(row, share):
    """The chance where the game looks for it: some kinds never ask for `rate`, there it has to be one of the conditions."""
    rows, sure = [c for c in row.get('condition') or [] if not luck(c)], int(row.get('type') or 0) in SURE
    row['condition'] = [*[c for c in rows if not (sure and share < 1 and c == ALWAYS)], *([[0, 1, share]] if sure and share < 1 else [])]
    row['rate'] = 1 if sure else share


# ── actions that bring an event up ──
def actions(author, pid, doc, event):
    """[(table, row, "random" | "always")]: the actions during which this event comes up."""
    own, native = {'ActionEvtCfg': doc.get('actionEvents') or {}, 'ActionCfg': doc.get('actions') or {}}, author.store.catalog_rows
    return [(t, r, mode) for t, mode, has in (('ActionEvtCfg', 'random', lambda r: event in ids(r.get('evts'))), ('ActionCfg', 'always', lambda r: r.get('evtId') == event)) for r in {**native(t), **own[t]}.values() if isinstance(r, dict) and has(r)]


def unbind(author, draft, event, keep=None):
    """The event leaves the actions it was tied to, except `keep`. An action that is then as the game has it is the game's own again."""
    left = []
    for table, row, _ in actions(author, draft.id, draft.doc, event):
        key, ident = {'ActionEvtCfg': 'actionEvents', 'ActionCfg': 'actions'}[table], int(row['id'])
        if (table, ident) == keep:
            continue
        native, new = author.store.catalog_rows(table).get(str(ident)), clone(row)
        if table == 'ActionEvtCfg':
            new['evts'] = [i for i in ids(row.get('evts')) if i != event]
        else:
            new['evtId'] = (native or {}).get('evtId') or 0
        if native and same(native, new):
            draft.drop(key, ident)
        else:
            draft.put(key, ident, new)
        left.append(author.names(draft.id, draft.doc)[0]('ActionCfg', ident))
    return left


# ── what follows at once ──
def ends(doc, chain):
    """Where an event is over: [("talks", line) or ("options", an option that leads on to nothing)]."""
    out = []
    for t in chain:
        row = doc['talks'][str(t)]
        if choices(row):
            out += [('options', o) for o in choices(row) for r in [doc['options'].get(str(o))] if r is not None and not (ids(r.get('talkId')) or ids(row.get('nextTalk')) or r.get('nextEvtId') or r.get('miniGame'))]
        elif ids(row.get('option')) or not (ids(row.get('nextTalk')) or ids(row.get('nextTalk2')) or row.get('miniGame')):  # the closing button is the end whatever follows it
            out.append(('talks', t))
    return out


def next_ones(author, doc, event):
    """The events this one hands over to when it is over."""
    return list(dict.fromkeys(int(e[2]) for key, ident in ends(doc, author._chain(doc, event)) for e in doc[key][str(ident)].get('effect') or [] if isinstance(e, list) and e[:2] == [50, 100] and len(e) > 2))


def led(doc, event):
    """Whether something in the story hands over to this event."""
    hands = lambda row: row.get('nextEvtId') == event or any(isinstance(e, list) and e[:2] in ([50, 100], [50, 1]) and event in e[2:4] for f in ('effect', 'effect2') for e in row.get(f) or [])
    return any(hands(r) for key in ('talks', 'options') for r in doc[key].values() if isinstance(r, dict))


def lit(doc, event):
    """[("talks" | "options", number)] of everything in the story that brings this event up, be it at once or as a button, a call or somebody to meet."""
    names = lambda e: isinstance(e, list) and len(e) > 2 and all(type(v) in (int, float) for v in e[:2]) and tuple(e[:2]) in LIGHTS and event in e[slice(*LIGHTS[tuple(e[:2])])]
    return [(key, int(i)) for key in ('talks', 'options') for i, r in doc[key].items() if isinstance(r, dict) and (r.get('nextEvtId') == event or any(map(names, [*(r.get('effect') or []), *(r.get('effect2') or [])])))]


def hand_over(author, draft, event, target, kept=False):
    """The event that is played as soon as this one is over, instead of the one before; None takes it away.
    Returns the events it handed over to until now."""
    doc, was = draft.doc, []
    found = ends(doc, author._chain(doc, event))
    if target and not found:
        raise AgentError('该事件还没有对话，不能设置结束后播放的事件。')
    for key, ident in found:
        old = doc[key][str(ident)].get('effect') or []
        was += [int(e[2]) for e in old if isinstance(e, list) and e[:2] == [50, 100] and len(e) > 2]
        new = [*[e for e in old if not (isinstance(e, list) and e[:2] == [50, 100])], *([[50, 100, target]] if target else [])]
        if new != old:
            draft.row(key, ident)['effect'] = new
    author._close(draft, [i for key, i in found if key == 'talks'])
    if target:
        author._follows(draft, target, event, kept=kept)
    return [t for t in dict.fromkeys(was) if t != target]


def unled(author, draft, event, sources=None):
    """Nothing hands over to this event any more, or only the lines of `sources` stop doing so. Returns the events that did."""
    doc, found, line, option = draft.doc, [], *homes(draft.doc)
    hands = lambda e: isinstance(e, list) and e[:2] == [50, 100] and event in e[2:3]
    for key, at in (('talks', line), ('options', option)):
        for ident in [i for i, r in doc[key].items() if isinstance(r, dict) and any(map(hands, r.get('effect') or [])) and author._own(doc, key, i)]:
            if sources is None or at(ident) in sources:
                row = draft.row(key, ident)
                row['effect'] = [e for e in row['effect'] if not hands(e)]
                found.append(at(ident))
    return list(dict.fromkeys(found))


# ── everybody who waits ──
def called(author, doc, table, key, row):
    """A record in words: “title” for an event, the kind and the first words for anything else."""
    if table == 'EvtCfg':
        return f'“{row.get("title") or key}”'
    if table in ('OptionCfg', 'TalkCfg'):
        event = next(iter(doc.get('talkOwners', {}).get(str(key) if table == 'TalkCfg' else next((k for k, t in doc['talks'].items() if int(key) in choices(t)), '')) or []), None)
        said = str(row.get('content') or '').strip()
        return f'“{(doc["events"].get(str(event)) or {}).get("title") or event}”' + (f'的“{said[:16]}”' if said else '中的条件分支')
    import bench_api
    try:
        label = author.store.table_schema(table).get('label') or table
    except server.ApiError:
        label = table
    return f'{label}“{bench_api.label(row)[:16] or key}”（{key}）'


def relink(author, draft, change, beside=True):
    """Every condition of the mod goes through `change(row)`, which answers with the rows that take its place, or None when it
    stays. Returns (the other tables that have changed, what was changed in words)."""
    doc, told, tables = draft.doc, [], {}

    def through(rows):
        out, hit = [], False
        for c in rows if isinstance(rows, list) else ():
            new = change(c) if asked(c) else None
            hit = hit or new is not None
            out += [c] if new is None else new
        return unique(out) if hit else None
    for table, key, fields in (('EvtCfg', 'events', ('condition',)), ('OptionCfg', 'options', ('precondition', 'check')), ('TalkCfg', 'talks', ('check',))):
        for ident in [i for i in doc[key] if author._own(doc, key, i) or (key, i) in draft.was]:
            for field in fields:
                new = through(doc[key][ident].get(field))
                if new is None:
                    continue
                row = draft.row(key, ident)
                row[field] = new
                if table == 'EvtCfg' and not new and int(row.get('type') or 0) in NEEDS_CONDITION:
                    row['condition'] = [list(ALWAYS)]
                if table == 'TalkCfg' and not new:  # nothing left to be judged: the passed side is the way
                    row['nextTalk2'] = []
                told.append((table, int(ident)))
    project = author.store.project(draft.id)
    for name in [f[:-5] for f in author.store.cfg_files(project) if f.endswith('Cfg.json') and f[:-5] not in STORY] if beside else ():
        rows = {k: r for k, r in author.store.editing_rows(project, name).items() if isinstance(r, dict)}
        for field, kind in references.commands(author.store.table_schema(name).get('fields', [])).items() if rows else ():
            for ident, row in rows.items() if kind == 'condition' else ():
                new = through(row.get(field))
                if new is not None:
                    part = tables.setdefault(name, {'set': {}, 'remove': [], 'base': {}})
                    part['base'].setdefault(ident, clone(row))
                    part['set'].setdefault(ident, clone(row))[field] = new
                    told.append((name, int(ident)))
    return tables, list(dict.fromkeys(told))


def without(events=(), options=(), lines=()):
    """For `relink`, when these are gone: “one of the two” goes on with the other one, “not that one” is true from now on. A condition that has
    nothing left to wait for stays, for somebody to decide about."""
    dead = {1: events, 2: options, 3: lines, 30: lines}

    def change(c):
        kind, wanted, found = asked(c)
        rest = [v for v in found if v not in dead[kind]]
        if len(rest) == len(found):
            return None
        return [] if not wanted else [[*c[:2], *rest, *([0, *c[4:]] if len(c) > 4 else [])]] if rest else None
    return change


def places(author, draft, told, tables=None):
    """These records in words, in the order in which they were found."""
    out = []
    for table, ident in told:
        row = (draft.doc[STORY[table]].get(str(ident)) if table in STORY else ((tables or {}).get(table) or {}).get('set', {}).get(str(ident)) or author.store.editing_rows(author.store.project(draft.id), table).get(str(ident))) or {}
        out.append(called(author, draft.doc, table, ident, row))
    return list(dict.fromkeys(out))


# ── numbers ──
def renumber(author, draft, moved):
    """Lines, options and events get other numbers in one step, everywhere in the story; the save does the same in every other table."""
    doc, moved = draft.doc, {t: {str(a): int(b) for a, b in m.items() if int(a) != int(b)} for t, m in moved.items() if m}
    marks = {a for m in moved.values() for a in m}
    if not marks:
        return
    named = re.compile(r'(?<![\d.])(?:' + '|'.join(marks) + r')(?:\.0)?(?![\d.])')
    for table, key in STORY.items():
        rows = {i: r for i, r in doc[key].items() if isinstance(r, dict) and (author._own(doc, key, i) or (key, i) in draft.was) and (i in moved.get(table, {}) or named.search(json.dumps(r)))}
        for ident, row in author.store.record_ids.rewrite(table, rows, moved).items():
            to = str(moved.get(table, {}).get(ident, ident))
            if to != ident:
                draft.drop(key, ident)
                draft.redirect.pop(int(ident), None)
            if to != ident or not same(row, doc[key].get(ident)):
                draft.put(key, to, {**row, 'id': int(to)} if to != ident else row)
    line, option = (lambda v: moved.get('TalkCfg', {}).get(str(v), v)), (lambda v: moved.get('OptionCfg', {}).get(str(v), v))
    if moved.get('TalkCfg') or moved.get('OptionCfg'):
        import up_audio
        cues = draft.cues()
        cues.update({k: v for k, v in up_audio.remap(cues, moved.get('TalkCfg', {})).items() if k != 'upAudio'})
        folders = {}
        for name, f in draft.doc['branchFolders'].items():
            f = clone(f)
            f.update({k: [line(t) for t in f[k]] if isinstance(f[k], list) else line(f[k]) for k in ('parentTalkId', 'routerId', 'exitId', 'endId', 'talkIds', 'baseNext', 'failureNext') if f.get(k)})
            if f.get('optionId'):
                f['optionId'] = option(f['optionId'])
            way = f.get('continuation') or {}
            f['continuation'] = {**way, **({'talkId': line(way['talkId'])} if way.get('talkId') else {}), **({'targets': [line(t) for t in way['targets']]} if way.get('targets') else {})}
            at, _, by = name.partition(':')
            folders[f'{line(at)}:{option(by)}' if by.isdigit() else f'{line(at)}:{by}' if by else str(line(at))] = f
        draft.doc['branchFolders'] = folders
        draft.order = [line(t) for t in draft.order]
    for table, m in moved.items():
        draft.moved.setdefault(table, {}).update(m)


# ── one event becomes two ──
def _way(doc, starts, line=None, without=None):
    """The lines one comes to from these without passing `line`, or without choosing the option `without`."""
    seen, todo = {}, list(starts)
    while todo:
        t = todo.pop(0)
        row = doc['talks'].get(str(t))
        if row is None or t in seen or t == line:
            continue
        seen[t] = True
        todo += [*ids(row.get('nextTalk')), *ids(row.get('nextTalk2')), *[x for o in choices(row) if o != without for r in [doc['options'].get(str(o)) or {}] for f in ('talkId', 'talkId2') for x in ids(r.get(f))]]
    return list(seen)


def words(row, size=18):
    text = re.sub(r'<[^>]*>|\s+', ' ', str((row or {}).get('content') or '')).strip()
    return f'“{text[:size]}{"…" if len(text) > size else ""}”'


def second_part(row, event, gate, code):
    """The conditions of what was the second part of an event: those of the whole, and that the first part has happened."""
    rows = [c for c in row.get('condition') or [] if not asked(c) and c != ALWAYS]
    if code in OPENING and len(_span(rows)) < 2:  # chosen when a round begins: the one round there is has begun already
        rows = [c for c in rows if not is_time(c) or c[:2] == [2, 8]]
    return [*rows, [3, 2, gate] if gate else [3, 1, event]]


def divide(author, draft, given, ident):
    """Everything from one line on becomes the content of event `ident`; the event it belonged to ends in front of it.
    Returns (that event, the first line, the option nobody gets here without, or nothing)."""
    doc = draft.doc
    line = author._said(doc, given, 'split_at')
    owners = [e for e in ids(doc.get('talkOwners', {}).get(str(line)))]
    if len(owners) != 1 or not author._own(doc, 'events', owners[0]):
        raise AgentError(f'对话 {line} ' + ('同时属于多个事件' if len(owners) > 1 else '不属于本模组的事件') + '，不能从这里拆分。')
    event = owners[0]
    if str(event) in author.store.catalog_rows('EvtCfg'):
        raise AgentError('不能拆分原版事件，原版的其他剧情引用着其中的对话。可先用 create_events 的 copy_of 另建一份。')
    starts = ids(doc['events'][str(event)].get('talkId'))
    if line in starts:
        raise AgentError(f'{words(doc["talks"][str(line)])}是第一句，从这里拆分后原事件没有对话。请写第二部分开头的一句。')
    before, after = _way(doc, starts, line), author._walk(doc, [line])
    shared = next((t for t in after if t in before), None)
    if shared:
        raise AgentError(f'{words(doc["talks"][str(line)])}在选项的一个分支中，之后的{words(doc["talks"][str(shared)])}其他分支也会经过，不能从这里拆分。可从各分支汇合的一句拆分：split_at={shared}。')
    gate = next((o for t in reversed(before) if len(choices(doc['talks'][str(t)])) > 1 for o in choices(doc['talks'][str(t)]) if line not in _way(doc, starts, without=o)), None)
    _carry(author, draft, event, line)
    for t in before:
        row = doc['talks'][str(t)]
        if line in [*ids(row.get('nextTalk')), *ids(row.get('nextTalk2'))]:
            row = draft.row('talks', t)
            row.update({f: [x for x in ids(row.get(f)) if x != line] for f in ('nextTalk', 'nextTalk2')})
            author._onward(draft, t, 0)
        for o in choices(row):
            found = doc['options'].get(str(o)) or {}
            if line in [*ids(found.get('talkId')), *ids(found.get('talkId2'))]:
                found = draft.row('options', o)
                found.update({f: [x for x in ids(found.get(f)) if x != line] for f in ('talkId', 'talkId2')})
    author._close(draft, before)
    for f in draft.doc['branchFolders'].values():  # a branch that went on to this line is over now
        if (f.get('continuation') or {}).get('talkId') == line and f.get('parentTalkId') in before:
            f['continuation'] = {'kind': 'end'}
        if any(t in after for t in ids(f.get('talkIds'))) and f.get('parentTalkId') in before:
            f['talkIds'] = [t for t in ids(f.get('talkIds')) if t not in after]
    offered = list(dict.fromkeys(o for t in after for o in choices(doc['talks'][str(t)]) if str(o) in doc['options'] and author._own(doc, 'options', o)))
    lines = [t for t in after if author._own(doc, 'talks', t)]
    fresh = dict(zip(map(str, lines), author._free(doc, 'talks', ident, len(lines))))
    renumber(author, draft, {'TalkCfg': fresh, 'OptionCfg': dict(zip(map(str, offered), author._free(doc, 'options', ident, len(offered)))) if offered else {}})
    return event, fresh.get(str(line), line), gate


def _carry(author, draft, event, line):
    """What was there when this line began has to be there when an event begins with it: the picture, whoever stood on the
    stage with the face they made, and the music."""
    import scoring
    doc, pid = draft.doc, draft.id
    present, background = author._stage_before(doc, event, line)
    chain = author._chain(doc, event)
    follows = scoring.graph(doc['talks'], doc['options'], chain)
    row, faces, came, todo = doc['talks'][str(line)], {}, dict.fromkeys(ids(doc['events'][str(event)].get('talkId'))), ids(doc['events'][str(event)].get('talkId'))
    while todo and line not in came:
        at = todo.pop(0)
        fresh = [t for t in author._following(doc, at) if t not in came]
        came.update(dict.fromkeys(fresh, at))
        todo += fresh
    way = [came.get(line)]
    while way[-1]:
        way.append(came.get(way[-1]))
    for t in reversed([t for t in way if t]):  # one way to this line, the same that tells who stands there
        for a in acts(doc['talks'][str(t)]):
            if a[1] == 3000 and len(a) > 2:
                faces[int(a[0])] = int(a[2])
            elif a[1] in EXIT:
                faces.pop(int(a[0]), None)
    shown = row.get('bg') or 0
    clears = shown == -1 or shown > 0 and shown != background
    if not clears and (present or background):
        row = draft.row('talks', line)
        row['bg'] = shown or background
        mine = {int(a[0]) for a in acts(row) if a[1] in ENTRY}
        speaker = speaker_of(row)
        if present and not acts(row) and speaker >= 0 and speaker not in present:
            present[speaker] = None  # a line without movements brings its speaker in by itself, one with movements does not
        enter = []
        for person, side in present.items():
            person = int(person)
            if person not in mine:
                taken = {a[3] for a in enter if a[1] in ENTRY} | {s for s in present.values() if s}
                side = int(side) if side else next((x for x in (2, 3, 1) if x not in taken), 3)
                enter += [[person, 1002, 1, side, 0], *([[person, 3007, 0]] if side == 1 else []), *([[person, 3000, faces[person]]] if faces.get(person) and not any(int(a[0]) == person and a[1] == 3000 for a in acts(row)) else [])]
        row['roles'] = [*enter, *(row.get('roles') or [])]
    after = set(author._walk(doc, [line]))
    piece = scoring.spread(chain, follows, author._starts(pid, doc, chain, follows)).get(line)
    cues = (doc.get('audioCues') or {}).get('bgm') or []
    for group in list(cues):
        inside = [t for t in ids(group.get('talkIds')) if t in after]
        if inside and len(inside) < len(ids(group.get('talkIds'))):  # one stretch of music over both parts: each gets its own
            now = draft.cues()['bgm']
            mine = next(g for g in now if g.get('id') == group.get('id'))
            mine['talkIds'] = [t for t in ids(mine['talkIds']) if t not in after]
            now.append({**clone(group), 'id': 'ai-' + uuid.uuid4().hex[:16], 'talkIds': inside})
    covered = {t for g in (doc.get('audioCues') or {}).get('bgm') or [] for t in ids(g.get('talkIds'))}
    if piece and line not in covered and not row.get('audio'):
        draft.row('talks', line)['audio'] = piece


# ── one more like this ──
def whole(v):
    return [whole(x) for x in v] if isinstance(v, list) else {k: whole(x) for k, x in v.items()} if isinstance(v, dict) else int(v) if isinstance(v, float) and v == int(v) else v


def copy(author, draft, source, ident, swap=None):
    """The event once more, word for word, under numbers of its own: lines, options, effects, staging, sounds, music and
    everything it waits for. `swap` is {word: the word that takes its place}. Returns its row."""
    import up_audio
    doc = draft.doc
    story = doc if str(source) in doc['events'] and (author._own(doc, 'events', source) or ('events', str(source)) in draft.was) else author._native(doc, source)
    chain, row = author._chain(story, source), story['events'][str(source)]
    if not chain:
        raise AgentError(f'“{row.get("title") or source}”没有对话，无法复制。')
    offered = list(dict.fromkeys(o for o in [*ids(row.get('options')), *[o for t in chain for o in choices(story['talks'][str(t)])]] if str(o) in story['options']))
    moved = {'TalkCfg': dict(zip(map(str, chain), author._free(doc, 'talks', ident, len(chain)))), 'OptionCfg': dict(zip(map(str, offered), author._free(doc, 'options', ident, len(offered)))) if offered else {}, 'EvtCfg': {str(source): ident}}
    talks, cues = {str(t): clone(story['talks'][str(t)]) for t in chain}, story.get('audioCues') or {}
    covered = {t for g in cues.get('bgm') or [] for t in ids(g.get('talkIds'))}
    up_audio.remove_effects(talks, cues.get('upAudio') or {})  # what the save has written for the editor's own sounds is written again
    for key, talk in talks.items():
        if int(key) in covered:
            talk['audio'] = (cues.get('nativeAudio') or {}).get(key) or 0
    done = set()

    def swapped(found, fields):
        for f in fields:
            for old, new in (swap or {}).items():
                if isinstance(found.get(f), str) and str(old) in found[f]:
                    found[f] = found[f].replace(str(old), str(new))
                    done.add(old)
        return found
    rewrite, order = author.store.record_ids.rewrite, []
    for table, key, rows, fields in (('TalkCfg', 'talks', talks, ('content', 'roleName', 'showTxt')), ('OptionCfg', 'options', {str(o): story['options'][str(o)] for o in offered}, ('content', 'showTxt'))):
        for old, new in rewrite(table, rows, moved).items():
            to = moved[table][old]
            draft.put(key, to, {**swapped(whole(new), fields), 'id': to})
            order += [to] if table == 'TalkCfg' else []
    lost = [str(w) for w in swap or {} if w not in done]
    if lost:
        raise AgentError(f'“{row.get("title") or source}”的台词与选项中没有“{"”“".join(lost)}”，无法替换。请核对 replace 中的原词。')
    if cues:
        mine = draft.cues()
        mine['sfx'].update({str(moved['TalkCfg'][k]): clone(v) for k, v in (cues.get('sfx') or {}).items() if k in moved['TalkCfg']})
        for g in list(cues.get('bgm') or []):
            inside = [moved['TalkCfg'][str(t)] for t in ids(g.get('talkIds')) if str(t) in moved['TalkCfg']]
            if inside:
                mine['bgm'].append({**clone(g), 'id': 'ai-' + uuid.uuid4().hex[:16], 'talkIds': inside})
    line, option = (lambda v: moved['TalkCfg'].get(str(v), v)), (lambda v: moved['OptionCfg'].get(str(v), v))
    for f in list(doc['branchFolders'].values()) if story is doc else ():
        if str(f.get('parentTalkId')) in moved['TalkCfg'] and str(f.get('optionId')) in moved['OptionCfg']:
            way = f.get('continuation') or {}
            draft.doc['branchFolders'][f'{line(f["parentTalkId"])}:{option(f["optionId"])}'] = {**clone(f), 'parentTalkId': line(f['parentTalkId']), 'optionId': option(f['optionId']), 'talkIds': [line(t) for t in ids(f.get('talkIds'))], 'continuation': {**way, **({'talkId': line(way['talkId'])} if way.get('talkId') else {})}}
    draft.after(chain[-1] if story is doc else None, order)
    new = whole({k: v for k, v in rewrite('EvtCfg', {str(source): row}, moved)[str(source)].items() if not k.startswith('studio') or k == 'studioPhoneBackground'})
    draft.put('events', ident, {**new, 'id': ident})
    for target, by in dict.fromkeys((int(e[2]), i if key == 'options' else None) for key, rows in (('talks', order), ('options', [option(o) for o in offered])) for i in rows for e in draft.doc[key][str(i)].get('effect') or [] if isinstance(e, list) and e[:2] == [50, 100] and len(e) > 2):
        if int((draft.doc['events'].get(str(target)) or {}).get('type') or 0) == 0:  # a button it only lights up keeps its own condition
            author._follows(draft, target, ident, by)
    for table, bound, mode in actions(author, draft.id, doc, source) if int(new.get('type') or 0) == 4 else ():
        if mode == 'random':
            draft.put('actionEvents', bound['id'], {**clone(bound), 'evts': [*ids(bound.get('evts')), ident]})
    return draft.doc['events'][str(ident)]


# ── two events become one ──
def join(author, draft, event, other):
    """Everything of `other` comes behind the end of `event`, as it was written. Whoever waited for it, chose something in it or
    was sent after it now finds all that in `event`. Returns (its title, the numbers of its lines, the conditions that went with it)."""
    doc = draft.doc
    if other == event:
        raise AgentError('不能把事件并入它自己。')
    if not author._own(doc, 'events', other) or str(other) in author.store.catalog_rows('EvtCfg'):
        raise AgentError('原版事件不能并入其他事件。可先用 create_events 的 copy_of 复制一份。')
    row, chain, more = doc['events'][str(other)], author._chain(doc, event), author._chain(doc, other)
    first, found = ids(row.get('talkId')), ends(doc, chain)
    if chain and more and not found:
        raise AgentError('该事件没有结尾，无法在其后接上另一个事件的对话。')
    unbind(author, draft, other)
    away = lambda rows: [e for e in rows or [] if not (isinstance(e, list) and e[:2] in ([50, 100], [50, 1]) and other in e[2:4])]
    for key, ident in found if more else ():
        part = draft.row(key, ident)
        part['effect'] = away(part.get('effect'))
        if key == 'talks':
            part['nextTalk'], part['option'] = list(first), []
            author._onward(draft, ident, first[0])
        else:
            part['talkId'] = list(first)
            for f in draft.doc['branchFolders'].values():
                if f.get('optionId') == ident and not ids(f.get('talkIds')):
                    f['continuation'] = {'kind': 'talk', 'talkId': first[0]}
    if more and not chain:
        draft.row('events', event)['talkId'] = list(first)
    lines = [t for t in more if t // 1000 == other and author._own(doc, 'talks', t) and t not in chain]
    offered = [o for o in dict.fromkeys(o for t in lines for o in choices(doc['talks'][str(t)])) if o // 100 == other and str(o) in doc['options'] and author._own(doc, 'options', o)]
    moved = {'EvtCfg': {str(other): event}}
    try:
        moved.update(TalkCfg=dict(zip(map(str, lines), author._free(doc, 'talks', event, len(lines)))) if lines else {}, OptionCfg=dict(zip(map(str, offered), author._free(doc, 'options', event, len(offered)))) if offered else {})
    except AgentError:  # no room for that many: they keep the numbers they have
        pass
    title, terms = row.get('title') or str(other), clone(row.get('condition') or [])
    draft.drop('events', other)
    renumber(author, draft, moved)
    for ident in [i for i in doc['events'] if author._own(doc, 'events', i) or ('events', i) in draft.was]:
        rows = doc['events'][ident].get('condition') or []
        clean = unique([c for c in rows if not (int(ident) == event and asked(c) and asked(c)[0] == 1 and set(asked(c)[2]) == {event})])
        clean = [[*c[:2], event] if asked(c) and asked(c)[0] == 1 and asked(c)[2] == [event, event] else c for c in clean]
        if clean != rows:
            draft.row('events', ident)['condition'] = clean or ([list(ALWAYS)] if int(doc['events'][ident].get('type') or 0) in NEEDS_CONDITION else [])
    return title, [moved.get('TalkCfg', {}).get(str(t), t) for t in more], terms


# ── what comes before what ──
def homes(doc):
    """(line → its event, option → its event)."""
    listed = doc.get('talkOwners') or {}
    line = lambda t: next((int(e) for e in listed.get(str(t)) or () if str(e) in doc['events']), int(t) // 1000)
    asker = {o: int(t) for t, r in doc['talks'].items() if isinstance(r, dict) and r.get('option') for o in choices(r)}
    return line, lambda o: line(asker[o]) if o in asker else int(o) // 100


def direct(doc, event, owners=None):
    """The events this one waits for itself."""
    line, option = owners or homes(doc)
    return list(dict.fromkeys(v if found[0] == 1 else option(v) if found[0] == 2 else line(v) for c in (doc['events'].get(str(event)) or {}).get('condition') or [] for found in [asked(c)] if found and found[1] for v in found[2]))


def behind(doc, event):
    """Every event that has happened before this one can come."""
    owners, out, todo = homes(doc), set(), [event]
    while todo:
        fresh = set(direct(doc, todo.pop(), owners)) - out
        out |= fresh
        todo += fresh
    return out


# ── how well the two know each other, from chapter to chapter ──
def liked(row, who):
    """The 好感 an event asks for with this person, 0 when it asks for none."""
    return max([c[3] for c in (row or {}).get('condition') or [] if favor(c) and c[2] == who and type(c[3]) in (int, float)], default=0)


def ordered(events, waits):
    """The events and everything they wait for, `waits(event)`, each behind what it waits for. A ring of events ends where it closes."""
    out, path = {}, {}
    for first in events:
        if first not in out:
            path[first] = iter(waits(first))
        while path:
            more = next((x for x in next(reversed(path.values())) if x not in out and x not in path), None)
            if more is None:
                out[path.popitem()[0]] = 0
            else:
                path[more] = iter(waits(more))
    return list(out)


def rivals(doc, owners=None):
    """A function that says whether only one of two events can happen in one game: each protagonist has one of them, they shut each other out,
    or they, or chapters they cannot do without, hang on different answers to the same question."""
    line, option = owners or homes(doc)
    asker, known = {o: int(t) for t, r in doc['talks'].items() if isinstance(r, dict) and r.get('option') for o in choices(r)}, {}
    rows = lambda e: (doc['events'].get(str(e)) or {}).get('condition') or []

    def needs(e):
        """[(event, the option taken in it or 0)] it cannot do without: “one of the two” leaves open which one it was."""
        return [(v if a[0] == 1 else option(v) if a[0] == 2 else line(v), v if a[0] == 2 else 0) for c in rows(e) for a in [asked(c)] if a and a[1] and len(set(a[2])) == 1 for v in a[2][:1]]

    def facts(event):
        """(the answers it needs, {question: option}, the protagonist, the events it shuts out)"""
        for e in [] if event in known else ordered([event], lambda e: [x for x, _ in needs(e) if x not in known]):
            before = needs(e)
            picked, sex = {asker[o]: o for _, o in before if o in asker}, next((c[2] for c in rows(e) if isinstance(c, list) and c[:2] == [1, 99] and len(c) == 3), 0)
            for mine, theirs, _ in [known[x] for x, _ in before if x in known]:
                picked, sex = {**mine, **picked}, sex or theirs
            known[e] = picked, sex, {v for c in rows(e) for a in [asked(c)] if a and a[:2] == (1, False) for v in a[2]}
        return known[event]

    def apart(a, b):
        (mine, sex, shut), (theirs, other, out) = facts(a), facts(b)
        return bool(sex and other and sex != other or b in shut and a in out or any(theirs.get(q, o) != o for q, o in mine.items()))
    return apart


def climb(rows, who, ask=(), before=None, still=(), apart=lambda a, b: False, loose=(), most=None):
    """{event: 好感} of the chapters of one person that have to ask for another number, or for one at all (`ask`), so that the storyline can be
    played in its order: none asks for less than an earlier one, none for more than can be there when it closes (`most`). `rows`: [(event, its row)]
    in their order; `before`: {event: those it comes after}, else all in front of it that are not `apart`, two of which only one ever happens;
    `still`: numbers that cannot change, `loose`: numbers that have to. Of the author's own as few as possible do. A new one is what is wished for
    (`ask` as {event: 好感}) or what most players have by then, and 10 more than the one before; where there is no room for one the chapter is
    left out. 0: the number has to go, but where it is the only condition."""
    import craft
    own, open_ = {e: liked(r, who) for e, r in rows}, {e: craft.rounds(r) for e, r in rows}
    line = [e for e, _ in rows if own[e] or e in ask]
    most = {e: v for e in line if e not in still for v in [craft.reachable(who, open_[e]) if most is None else most.get(e)] if v is not None}
    limit, loose = {e: v // 10 * 10 for e, v in most.items()}, {e for e in line if own[e] and (e in loose or e in most and own[e] > most[e])}
    shut = {e for e in limit if limit[e] < 5 and (own[e] > most[e] or not own[e])}  # over before they can know each other
    line = [e for e in line if e not in shut]
    front, behind_ = {e: [x for x in line[:n] if (not apart(x, e) if before is None else x in before.get(e, ()))] for n, e in enumerate(line)}, {e: [] for e in line}
    for e in line:
        for x in front[e]:
            behind_[x].append(e)
    grade = {e: craft.data()['times']['rounds'][max((open_[x] or [1])[0] for x in (e, *front[e]))][4] for e in line}
    wish = {e: min(isinstance(ask, dict) and ask.get(e) or craft.asks(who, grade[e]), limit.get(e, 999)) for e in line}
    while True:  # which numbers cannot stay
        odd = dict.fromkeys(line, 0)
        for e in line:
            for x in front[e]:
                if own[e] and own[x] and x not in loose and (own[x] >= limit.get(e, own[x] + 1) if e in loose else own[x] > own[e]):
                    odd[x] += 1
                    odd[e] += e not in loose
                elif own[e] and x in loose and e not in loose and 2 * own[e] < wish[x]:  # a slip that would drag down what comes before it
                    odd[e] += 1
        worst = max(reversed([e for e in line if e not in still]), key=odd.get, default=None)  # the one most others contradict, of two the later one
        if worst is None or not odd[worst]:
            break
        loose.add(worst)
    kept, best = {e for e in line if own[e] and e not in loose}, None
    for step, push in ((10, True), (10, False), (5, True), (5, False), (0, True), (0, False)):  # closer together where there is little room
        top, out = {}, {}
        for e in reversed(line):  # `push`: what changes anyway makes room for new chapters as well
            top[e] = min([*((own[x] if x in kept else top[x]) - step for x in behind_[e] if (own[x] or push or not own[e]) and (x in kept or x in top)), *([limit[e]] if e in limit else [])], default=None)
            if top[e] is None:
                del top[e]
        for e in line:
            least = max((out[x] for x in front[e]), default=0)
            least = max(5, -(-(least + step) // 5) * 5) if least else 5
            beside = next((own[x] for x in line if x in kept and open_[x] == open_[e] and apart(x, e)), 0)  # two endings side by side ask for the same
            wanted = own[e] if e in kept else min(max(own[e] or beside or wish[e], least), top.get(e, 9999) // 5 * 5)
            out[e] = wanted if e in kept or wanted >= least and (step or own[e]) else 0
        lost = [sum(1 for e in line if not out[e] and bool(own[e]) is mine) for mine in (True, False)]
        if best is None or lost < best[0]:
            best = lost, out
    least = {e: 5 for e, r in rows if own[e] and all(favor(c) for c in r['condition'])}  # without any condition a button or a call never comes
    return {e: int(v) for e, _ in rows for v in [(0 if e in shut else best[1].get(e, own[e]) if best else own[e]) or least.get(e, 0)] if v != own[e]}


def connected(events, waits):
    """These events with everything that waits for one of them or is waited for: `waits` as {event: those it waits for}."""
    after, out, todo = {}, set(), list(events)
    for e, some in waits.items():
        for x in some:
            after.setdefault(x, []).append(e)
    while todo:
        e = todo.pop()
        if e in waits and e not in out:
            out.add(e)
            todo += [*waits[e], *after.get(e, ())]
    return out


def risen(doc, line, who, ask=(), owners=None, rows=None, free=True, still=()):
    """What `climb` says about these chapters, which follow one another as they stand here, together with everything that waits for one of them or is
    waited for. `rows`: chapters that are about to change, as they will be; `free`: whether what is not in `line` may change as well, but for `still`."""
    import craft
    owners, native = owners or homes(doc), craft.data()['times']['events']
    waits = {int(k): set(direct(doc, k, owners)) for k, r in doc['events'].items() if isinstance(r, dict)}
    around = connected(line, waits)
    there = {e: (rows or {}).get(e) or doc['events'][str(e)] for e in around}
    still = set(still) if free else around - set(line) | set(still)
    for e in {x for e in around for x in waits[e]} - set(waits):  # the original's own chapters cannot give way
        if native.get(e) and native[e][1] == who and native[e][5]:
            there[e], waits[e] = {'id': e, 'condition': [[7, 1, who, native[e][5]]]}, set()
            still.add(e)

    first = sorted(there, key=lambda e: ((craft.rounds(there[e]) or [99])[0], e))

    def pasts():
        """{event: everything that has happened before it}, those that come first in front."""
        past = {}
        for e in ordered(first, lambda e: [x for x in waits[e] if x in there]):
            past[e] = {y for x in waits[e] if x in past for y in (x, *past[x])}
        return past
    sure, apart, own = pasts(), rivals(doc, owners), {e: liked(r, who) for e, r in there.items()}
    for n, e in enumerate(line):
        waits[e] = waits[e] | {x for x in line[:n] if e not in sure[x]}
    past = pasts()
    # A chapter that asks for less than one that only stands in front of it in the list was written like that: its number is no mistake, and says
    # nothing about the others in front of it. Two meetings with the same number and nothing else between them would be drawn in any order.
    count = {e for e in past if own[e] or e in ask}
    astray = {e for e in count for x in past[e] & count - sure[e] if own[x] > own[e] > 0 and not apart(x, e)}
    before = {e: {x for x in past[e] & count if not apart(x, e) and (x in sure[e] or e not in astray)} for e in count}
    met = lambda e: there[e].get('type') in (2, 522) and set(craft.rounds(there[e]))
    level = {e for e in line if e in count for x in before[e] - sure[e] if x in line and own[x] and 0 <= own[e] - own[x] < 5 and met(e) and met(x) and met(e) & met(x)}
    most, open_ = {}, {e: craft.rounds(there[e]) for e in there}
    for e in there:  # what waits for a chapter closes as well
        reach = craft.reachable(who, open_[e])
        for x in {e, *sure[e]} if reach is not None else ():
            if x == e or open_[x] and open_[x][0] <= open_[e][-1]:
                most[x] = min(reach, most.get(x, reach))
    return climb([(e, there[e]) for e in past], who, ask, before, still, apart, level - still, most)


def asked_for(doc, favors, who, name):
    """{event: {'favor': …}} as update_event and save_outline take it: a number for whoever the event is about, else by name."""
    return {e: {'favor': (v or '无') if (doc['events'].get(str(e)) or {}).get('npc') == who else {name: v or '无'}} for e, v in favors.items()}


def lower(doc, event, name, owners=None):
    """[(what is wrong, about whom)]: a chapter that asks for less 好感 than the one it waits for asks for nothing. Of 135 such pairs in the
    original four do; the others ask for 5 to 20 more."""
    row, out, before = doc['events'].get(str(event)) or {}, [], [doc['events'].get(str(e)) or {} for e in direct(doc, event, owners)]
    for c in [c for c in row.get('condition') or [] if favor(c)]:
        most, title = max(((liked(there, c[2]), there.get('title')) for there in before), default=(0, ''), key=lambda v: v[0])
        if type(c[3]) in (int, float) and c[3] < most:
            out.append((f'“{row.get("title")}”要求「{name(c[2])}」好感 {c[3]:g}，它之前的“{title}”已要求 {most:g}，这一要求不起作用。原版后一章多比前一章高 10 至 15', c[2]))
    return out


def less(author, doc, event, names, owners=None):
    """[(what is wrong, the calls that mend it)] of `lower`."""
    import mod_advice
    owners, name = owners or homes(doc), lambda who: names[0]('PersonCfg', who)
    return [(what + '。', '；'.join(mod_advice.call('update_event', event=e, **given) for e, given in asked_for(doc, risen(doc, [event], who, owners=owners), who, name(who)).items())) for what, who in lower(doc, event, name, owners)]


# ── an event goes ──
def release(author, draft, event):
    """Before an event is taken away: whoever waited for it waits for what it waited for itself, and whatever handed over to it
    hands over to what it handed over to. Returns (what was changed, what somebody has to decide, both in words, and the other tables that have changed)."""
    doc, row = draft.doc, clone(draft.doc['events'][str(event)])
    chain = author._chain(doc, event)
    lines, offered = set(chain), {o for t in chain for o in choices(doc['talks'][str(t)])}
    name, title = author.names(draft.id, doc)[0], row.get('title') or event
    mine = lambda found: event in found[2] if found[0] == 1 else any(v in (offered if found[0] == 2 else lines) for v in found[2])
    own = [c for c in row.get('condition') or [] if asked(c) and asked(c)[1]]
    onward = list(dict.fromkeys(int(e[2]) for key, ident in ends(doc, chain) for e in doc[key][str(ident)].get('effect') or [] if isinstance(e, list) and e[:2] == [50, 100] and len(e) > 2))
    done, left, forks = [], [], {}
    for ident in [i for i in doc['events'] if i != str(event) and author._own(doc, 'events', i)]:
        rows, new, hit = doc['events'][ident].get('condition') or [], [], False
        for c in rows:
            found = asked(c)
            if not found or not mine(found):
                new.append(c)
                continue
            hit = True
            rest = [v for v in found[2] if v != event] if found[0] == 1 else [v for v in found[2] if v not in (offered if found[0] == 2 else lines)]
            if found[1] and rest:  # one of two was enough: the other one is still there
                new.append([*c[:2], *rest])
            elif found[1]:
                forks.setdefault(tuple(found[2]) if found[0] == 2 else (), []).append(ident)
                new += own
        if hit:
            here = draft.row('events', ident)
            here['condition'] = [c for c in rows if not (asked(c) and mine(asked(c)))]
            before = behind(doc, int(ident))
            spare = [c for c in own if c in new and all(v in before for v in asked(c)[2]) and asked(c)[0] == 1]  # it waits for that already, by another way
            here['condition'] = unique([c for c in new if c not in spare or c in rows]) or ([list(ALWAYS)] if int(here.get('type') or 0) in NEEDS_CONDITION else [])
            now = [c for c in here['condition'] if asked(c) and asked(c)[1]]
            done.append(f'“{here.get("title") or ident}”改为等' + '、'.join('或'.join(f'“{str(name({1: "EvtCfg", 2: "OptionCfg"}.get(asked(c)[0], "TalkCfg"), v))[:36]}”' for v in asked(c)[2]) for c in now) if now else f'“{here.get("title") or ident}”不再等待其他剧情')
    beside, eased = relink(author, draft, without({event}, offered, lines))  # lines, options and what stands in other tables
    eased = places(author, draft, [t for t in eased if t[0] not in STORY or t[1] not in (event, *lines, *offered)], beside)
    done += [f'{"、".join(eased)}的条件中去掉了被删除的内容，其余不变'] if eased else []
    if len([k for k in forks if k]) > 1:
        left.append('、'.join(f'“{doc["events"][i].get("title")}”' for k, v in forks.items() if k for i in v) + f'原来分别接在“{title}”的不同选项之后，现在都会出现。只应出现其中之一时，请用 update_event 的 exclude 设为互斥。')
    hands = lambda e: isinstance(e, list) and e[:2] in ([50, 100], [50, 1]) and event in e[2:4]
    for key in ('talks', 'options'):
        for ident in [i for i, r in doc[key].items() if isinstance(r, dict) and author._own(doc, key, i) and int(i) not in (lines if key == 'talks' else offered) and (r.get('nextEvtId') == event or any(map(hands, [*(r.get('effect') or []), *(r.get('effect2') or [])])))]:
            here = draft.row(key, ident)
            for f in ('effect', 'effect2'):
                if any(map(hands, here.get(f) or [])):
                    here[f] = [e for e in here[f] if not hands(e)] + [[50, 100, t] for t in onward if [50, 100, t] not in here[f]]
            if here.get('nextEvtId') == event:
                here['nextEvtId'] = onward[0] if onward else 0
            at = int(ident) // 1000 if key == 'talks' else next((int(t) // 1000 for t, r in doc['talks'].items() if int(ident) in choices(r)), 0)
            for target in onward:
                author._follows(draft, target, at, int(ident) if key == 'options' else None)
            done.append(f'“{(doc["events"].get(str(at)) or {}).get("title") or at}”结束后' + (f'改为播放{"、".join(f"“{name("EvtCfg", t)}”" for t in onward)}' if onward else '不再接续其他事件'))
    # What sits in other tables speaks of this very event: a post about it, a message after it. That is for the author to decide.
    for table, ident in _waiting_beside(author, draft, mine, beside):
        left.append(f'{called(author, doc, table, ident, author.store.editing_rows(author.store.project(draft.id), table).get(str(ident)) or {})}接在“{title}”之后，不会再出现。一并删除用 delete_records {{"{table}": [{ident}]}}，保留则用 {"save_post" if table == "KZoneContentCfg" else "save_messages" if table == "PhoneMsgCfg" else "save_records"} 改写条件。')
    left += _switches(author, draft, event, lines, offered)
    return list(dict.fromkeys(done)), left, beside


def _waiting_beside(author, draft, mine, changed=None):
    project = author.store.project(draft.id)
    for name in [f[:-5] for f in author.store.cfg_files(project) if f.endswith('Cfg.json') and f[:-5] not in STORY]:
        rows = {k: r for k, r in {**author.store.editing_rows(project, name), **((changed or {}).get(name) or {}).get('set', {})}.items() if isinstance(r, dict)}
        asks = [f for f, kind in references.commands(author.store.table_schema(name).get('fields', [])).items() if kind == 'condition'] if rows else ()
        for ident, row in rows.items():
            if any(asked(c) and asked(c)[1] and mine(asked(c)) for f in asks for c in (row.get(f) if isinstance(row.get(f), list) else ())):
                yield name, int(ident)


def _switches(author, draft, event, lines, offered):
    """Switches that only this event turns on, and who waits for them."""
    doc, turned = draft.doc, {}
    for key in ('talks', 'options'):
        for ident, row in doc[key].items():
            for e in [*(row.get('effect') or []), *(row.get('effect2') or [])] if isinstance(row, dict) else ():
                if isinstance(e, list) and e[:2] == [100, 10] and len(e) > 2:
                    turned.setdefault(int(e[2]), set()).add(int(ident) in (lines if key == 'talks' else offered))
    name, own = author.names(draft.id, doc)[0], {int(k) for k in author.store.editing_rows(author.store.project(draft.id), 'ToggleCfg')}
    for switch in [s for s, inside in turned.items() if inside == {True} and s in own]:
        users = [f'“{r.get("title")}”' for i, r in doc['events'].items() if i != str(event) and isinstance(r, dict) and [100, 10, switch] in [c[:3] for c in r.get('condition') or [] if isinstance(c, list)]]
        if users:
            yield f'开关“{name("ToggleCfg", switch)}”只在被删除的事件中开启，以它为条件的{"、".join(users[:4])}不会再触发。请改由其他剧情开启，或去掉这一条件。'


# ── an event of the original steps back ──
def retire(author, mod, event, instead=None):
    """An event of the original never comes again. Whatever else of the original waited for it would stop with it: that waits for `instead`,
    an event of the mod, or is named. Only the settings of these events are taken into the mod; their lines stay the game's own."""
    draft = author._draft(mod)
    doc, native = draft.doc, author.store.catalog_rows('EvtCfg')
    heir = author._event_id(doc, instead, 'instead 指向的事件') if instead is not None else None
    if heir is not None and (heir == event or not author._own(doc, 'events', heir)):
        raise AgentError('instead 应为本模组中代替它的事件。' + ('' if heir == event else f'“{author._event_title(doc, heir)}”是原版事件。'))
    talks, options = author.store.original_dialogue.reachable(native[str(event)].get('talkId', []), native[str(event)].get('options', []), set(), set())
    title = lambda i: f'“{author._event_title(doc, i)}”（{i}）'

    def mine(ident):
        if not author._own(doc, 'events', ident):
            draft.put('events', ident, {**whole(clone(native[str(ident)])), 'studioOverride': True})
        return draft.row('events', ident)
    row = mine(event)
    row['condition'] = [list(NEVER), *[c for c in row.get('condition') or [] if c not in (NEVER, ALWAYS)]]
    moved, stopped, inside, tables, early = [], [], [], {}, next(iter(when(native[str(event)].get('condition'))[0]), 1)

    def turned(rows):
        """(the conditions with the heir in the place of the event, whether they waited for it, whether for something said or chosen in it)"""
        out, waits, deep = [], False, False
        for c in rows if isinstance(rows, list) else ():
            found = asked(c)
            here = found and found[0] == 1 and event in found[2]
            waits = waits or bool(here and found[1] and len(set(found[2])) == 1)
            deep = deep or bool(found and found[1] and found[0] != 1 and found[2] and all(str(v) in (options if found[0] == 2 else talks) for v in found[2]))
            out.append([*whole(c[:2]), *[heir if v == event else v for v in whole(c[2:4])], *whole(c[4:])] if here and heir else c)
        return out, waits, deep
    for ident in dict.fromkeys([*native, *doc['events']]):
        there = doc['events'].get(ident) or native.get(ident)
        if int(ident) in (event, heir) or not isinstance(there, dict) or NEVER in (there.get('condition') or []):
            continue
        rows, waits, deep = turned(there.get('condition'))
        if deep:
            inside.append(title(ident))
        elif waits and heir:
            moved.append(title(ident))
        elif waits:
            stopped.append(title(ident))
        if heir and rows != (there.get('condition') or []):
            mine(ident)['condition'] = unique(rows)
    project = author.store.project(draft.id)
    for name, spec in (author.store.catalog().get('schemas') or {}).items():
        asks = [f for f, kind in references.commands((spec or {}).get('fields') or []).items() if kind == 'condition'] if name not in STORY else ()
        for ident, there in author._rows(draft.id, name).items() if asks else ():
            for field in asks:
                if (when(there.get(field))[0] or [0])[-1] < early:  # over before the event could be: the original never shows it
                    continue
                rows, waits, deep = turned(there.get(field))
                if deep or waits and not heir:
                    (inside if deep else stopped).append(called(author, doc, name, ident, there))
                elif heir and rows != (there.get(field) or []):
                    own = author.store.editing_rows(project, name).get(ident)
                    part = tables.setdefault(name, {'set': {}, 'remove': [], 'base': {}})
                    part['set'].setdefault(ident, clone(there))[field] = rows
                    if own:
                        part['base'].setdefault(ident, clone(own))
                    moved.append(called(author, doc, name, ident, there))
    fault, own = _fault, []
    if heir:  # what takes the place of an event cannot come after it
        of = lambda a: {event} if a[0] == 1 else {int(v) for v in (options if a[0] == 2 else talks)}
        had = doc['events'][str(heir)].get('condition') or []
        own = [c for c in had if (a := asked(c)) and a[1] and set(a[2]) <= of(a)]
        if own:
            row = draft.row('events', heir)
            row['condition'] = [c for c in had if c not in own] or ([list(ALWAYS)] if int(row.get('type') or 0) in NEEDS_CONDITION else [])
    notes = [f'“{author._event_title(doc, heir)}”原来要求触发过被代替的剧情，已去掉这一条件。'] if own else []
    notes += [f'{"、".join(moved)}原来等{title(event)}，改等“{author._event_title(doc, heir)}”。'] if moved else []
    if stopped:
        notes.append(fault(f'{"、".join(dict.fromkeys(stopped))}要求触发过它，也不会再出现。有自己的事件代替它时，再次调用并写 instead=该事件；不必等它时，先用 adopt_original 放进模组，再用 update_event 去掉这一条件。'))
    if inside:
        notes.append(fault(f'{"、".join(dict.fromkeys(inside))}要求选过或听过其中的内容，不会再出现，需要改写条件。'))
    result = author._save(draft, {'off': event, 'title': author._event_title(doc, event), **({'instead': heir} if heir else {}), 'restore': f'恢复原版：delete_event，event_id={event}' + ('，改接过的原版剧情同样处理。' if moved else '。')}, tables)
    return author._noted(notes, result)


def _fault(text):
    from studio_author import Fault
    return Fault(text)


# ── storylines ──
def shelve(folders, storyline_of, events, numbers, preds, ahead=()):
    """New events in the lists of their storylines: behind the event they follow or in front of those in `ahead`, in the order
    in which they were written."""
    changed, placed = {}, {}
    for ident, e, before, front in zip(numbers, events, preds, ahead or [()] * len(events)):
        key = storyline_of(e)
        if key is None:
            continue
        listed_ = [x for x in folders[key].get('events') or [] if x != ident]
        fresh = placed.setdefault(key, [])
        anchor = max((listed_.index(p) for p in before if p in listed_ and p not in fresh), default=None)
        ends_at = min((listed_.index(f) for f in front if f in listed_), default=None)
        at = anchor + 1 if anchor is not None else ends_at if ends_at is not None else listed_.index(fresh[-1]) + 1 if fresh and fresh[-1] in listed_ else len(listed_)
        while anchor is not None and at < len(listed_) and listed_[at] in fresh:
            at += 1
        listed_[at:at] = [ident]
        folders[key]['events'], changed[key] = listed_, folders[key]
        fresh.append(ident)
    return changed


def lined_up(folders, chain):
    """The storylines in which these events stand, with the events in this order; everything else keeps its place."""
    changed = {}
    for key, f in folders.items():
        there = [e for e in ids(f.get('events'))]
        inside = [e for e in chain if e in there]
        if len(inside) > 1 and inside != [e for e in there if e in inside]:
            new = iter(inside)
            changed[key] = {**f, 'events': [next(new) if e in inside else e for e in there]}
    return changed


# ── years and 好感 that go with an order ──
YEARS = ((1, 12), (1, 20))


def dated(rows):
    """Whether the author has said more about the time than the school years: a season, a month, a round."""
    return any(is_time(c) and (c[0], c[1]) not in (*YEARS, (2, 8)) for c in rows)


def _span(rows):
    rounds, timed = when(rows)
    return rounds if timed else list(range(1, 62))


def schedule(rows, kinds):
    """The first round in which each of these events can come when they follow one another, or the place of the first one that cannot."""
    out, now = [], 0
    for n, (condition, kind) in enumerate(zip(rows, kinds)):
        got = next((r for r in _span(condition) if r >= now + (1 if n and kind in OPENING else 0)), None)
        if got is None:
            return out, n
        out.append(got)
        now = got
    return out, None


def fitted(rows, kinds):
    """The conditions of a chain of events with school years and 好感 that rise along it. Events with a date of their own keep it,
    and the others change only where they would come too late or too early. Returns (conditions, the place that cannot be helped)."""
    rows = [clone(r) for r in rows]
    free = [n for n, r in enumerate(rows) if any((c[0], c[1]) in YEARS for c in r if is_time(c)) and not dated(r)]
    if free:
        spans = [s for r in rows for s in [_span(r)] if when(r)[1] and s]
        low, high = min((s[0] for s in spans), default=1), max((s[-1] for s in spans), default=61)
        fixed, target = [n for n, r in enumerate(rows) if dated(r)], {}
        edges = [(-1, low - 1), *[(n, None) for n in fixed], (len(rows), high + 1)]
        begun = low - 1
        for (a, _), (b, end) in zip(edges, edges[1:]):
            inside = [n for n in free if a < n < b]
            until = end if end is not None else next(iter(reversed(_span(rows[b]))), high)
            lessons = any([2, 8, -1] in rows[n] for n in inside)
            rounds = [r for r in range(begun + 1, until) if not (lessons and '假' in season_of(r)[1])]
            for k, n in enumerate(inside):
                if rounds:
                    first = grade_of(rounds[min(k * len(rounds) // len(inside), len(rounds) - 1)])
                    target[n] = (first, max(first, min(grade_of(rounds[-1]), first + 1)))
            if b < len(rows):
                begun = next((r for r in _span(rows[b]) if r > begun), until)

        def years(n, pair):
            put = [1, 12, 0, pair[0]] if pair[0] == pair[1] else [1, 12, 101, *pair]
            at = next(i for i, c in enumerate(rows[n]) if is_time(c) and (c[0], c[1]) in YEARS)
            return [put if i == at else c for i, c in enumerate(rows[n]) if i == at or not (is_time(c) and (c[0], c[1]) in YEARS)]
        ideal = [years(n, target[n]) if n in target else r for n, r in enumerate(rows)]
        floor = 0
        for n, r in enumerate(rows):
            span = _span(r)
            if n in target:
                begins = grade_of(span[0]) if span else 0
                beyond = next((grade_of(_span(rows[f])[-1] - 1) for f in fixed if f > n and _span(rows[f])), 12)
                if begins < floor or begins > beyond or schedule([*rows[:n + 1], *ideal[n + 1:]], kinds)[1] is not None:
                    rows[n] = ideal[n]
            floor = max(floor, grade_of(_span(rows[n])[0]) if when(rows[n])[1] and _span(rows[n]) else floor)
    for person in {c[2] for r in rows for c in r if favor(c)}:
        at = [(n, i) for n, r in enumerate(rows) for i, c in enumerate(r) if favor(c) and c[2] == person]
        asks = [rows[n][i][3] for n, i in at]
        for (n, i), value in zip(at, sorted(asks)):  # the author's own numbers, from low to high
            rows[n][i] = [*rows[n][i][:3], value, *rows[n][i][4:]]
    return rows, schedule(rows, kinds)[1]


def differences(before, after, titles, name):
    """What `fitted` has changed, in words."""
    out = []
    for title, old, new in zip(titles, before, after):
        if span_text(old) != span_text(new):
            out.append(f'“{title}”：时间由 {span_text(old) or "不限"} 改为 {span_text(new)}')
        was = {c[2]: c[3] for c in old if favor(c)}
        out += [f'“{title}”：「{name("PersonCfg", c[2])}」好感要求由 {was[c[2]]} 改为 {c[3]}' for c in new if favor(c) and was.get(c[2]) != c[3]]
    return out
