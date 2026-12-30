"""Lines for AI tools: written, put in between, moved, given to somebody else and taken away, with everything that hangs on them.

A line carries more than its words. People come in on it, the picture changes, a thing is handed over, another event waits for
it, it asks a question or divides the story. Whatever a call does to a line, the lines around it look and work as they did
before, and the answer shows what is there now and names everything else that was changed.
"""
import json
import re
import uuid

import craft
import server
from plain import clone
from studio_agent import CHOICE_LIMITS, ENTRY, EXIT, NOTHING, OPTION_KEYS, PROTAGONIST, SEVERAL, SHOW, AgentError, acts, choices, ids, is_number, number, shortened
from studio_stage import BRINGS, TINTS, Scene, beginnings, first_choice, leaving, movement, moves, over, quoted, reader, seen, spoken, through

WAYS = (('talks', ('nextTalk', 'nextTalk2')), ('options', ('talkId', 'talkId2')), ('events', ('talkId',)))
STAYS = {4007: '打电话', 4008: '挂电话', 4015: '显示 CG', 4016: '漫画', 4017: '结束 CG', 4019: '显示 CG'}  # screen effects the lines behind it depend on
AGAIN = ('恢复', '回到原来', '原来的场景', '返回')  # as a background: the picture and the people from before it was changed
END = (*NOTHING, '0', 'end', '结束')
BOTH = {'男': 0, '男主': 0, '男主角': 0, '男生': 0, '女': 1, '女主': 1, '女主角': 1, '女生': 1}
SEX = {'男': 1, '男生': 1, '男主': 1, '男主角': 1, 'male': 1, '女': 2, '女生': 2, '女主': 2, '女主角': 2, 'female': 2}


def listed(value):
    return value if isinstance(value, list) else [] if value is None else [value]


# ── ways from line to line ──
def arrivals(doc):
    """{line: [(table, number, field)]}: everything that leads to it."""
    out = {}
    for key, fields in WAYS:
        for ident, row in doc[key].items():
            if isinstance(row, dict) and not (key == 'talks' and row.get('option')):  # behind a button the game never looks at the next line
                for field in fields:
                    for t in ids(row.get(field)) if row.get(field) else ():
                        if t:
                            out.setdefault(t, []).append((key, int(ident), field))
    return out


def led(value, change):
    """The targets of a field once these lines lead elsewhere: one for both protagonists, or one for him and one for her. None when it stays."""
    found = ids(value)
    if not any(t in change for t in found):
        return None
    pick = lambda t, sex: t if t not in change else (change[t][min(sex, len(change[t]) - 1)] if change[t] else 0)
    his, hers = pick(found[0], 0), pick(found[-1], 1)
    return [t for t in ([his] if his == hers else [his, hers]) if t or his != hers]


def steer(draft, change, keep=()):
    """Whatever led to these lines leads on to `change` instead: {line: [next]}, {line: [his, hers]} or {line: []}. The rows in
    `keep` stay as they are. Returns the lines that lead elsewhere now."""
    doc, touched = draft.doc, []
    for key, fields in WAYS:
        for ident, row in list(doc[key].items()):
            if not isinstance(row, dict) or key == 'talks' and int(ident) in keep or (key, int(ident)) in keep:
                continue
            for field in fields:
                new = led(row.get(field), change) if row.get(field) else None
                if new is not None:
                    draft.row(key, ident)[field] = new
                    touched += [int(ident)] if key == 'talks' else []
    for f in doc['branchFolders'].values():
        way = f.get('continuation') or {}
        if f.get('parentTalkId') in keep:
            continue
        if way.get('kind') == 'talk' and way.get('talkId') in change:
            to = next((t for t in change[way['talkId']] if t), 0)
            f['continuation'] = {'kind': 'talk', 'talkId': to} if to else {'kind': 'end'}
        for part, field in ((f, 'baseNext'), (f, 'failureNext'), (way, 'targets')):
            new = led(part[field], change) if isinstance(part.get(field), list) else None
            if new is not None:
                part[field] = new
    return touched


def node(author, draft, block, to=(), failed=(), check=()):
    """A line without words. The game passes over it, but judges its condition on the way: the editor builds branches with such lines."""
    ident, = author._free(draft.doc, 'talks', block, 1)
    draft.put('talks', ident, {**server.inert_talk(ident, list(to)), 'nextTalk2': list(failed), 'check': clone(list(check))})
    draft.after(next((t for t in to if t in draft.order), None), [ident])
    return ident


def _open_ends(author, draft, lines):
    """Lines that judge something and of which one side leads nowhere since what followed there is gone. The game never looks at the condition
    of a line without a next one, and a failed side that is empty has nowhere to go: a line without words is the end there."""
    for t in lines:
        row = draft.doc['talks'].get(str(t))
        if not row or not row.get('check') or choices(row):
            continue
        on, off = ids(row.get('nextTalk')), ids(row.get('nextTalk2'))
        if not on and not off:
            draft.row('talks', t)['check'] = []
        elif not on or not off:
            draft.row('talks', t)['nextTalk2' if on else 'nextTalk'] = [node(author, draft, t // 1000)]


def _group(draft, parent):
    """The branches with a condition the editor keeps behind this line."""
    return [(k, f) for k, f in draft.doc['branchFolders'].items() if f.get('kind') == 'condition' and f.get('parentTalkId') == parent]


def _forks(draft, line):
    """Whether it depends on something which line follows on this one."""
    row = draft.doc['talks'][str(line)]
    return bool(row.get('check') or ids(row.get('nextTalk2')) or len(ids(row.get('nextTalk'))) > 1 or _group(draft, line))


def _hand_on(draft, old, new):
    """Where one line led to, conditions and all, the other one leads now."""
    a, b = draft.row('talks', old), draft.row('talks', new)
    b.update(nextTalk=list(ids(a.get('nextTalk'))), nextTalk2=list(ids(a.get('nextTalk2'))), check=clone(a.get('check') or []))
    a.update(nextTalk=[], nextTalk2=[], check=[])
    for key, f in _group(draft, old):
        draft.doc['branchFolders'][f'{new}:branch:{f.get("branchId")}'] = {**draft.doc['branchFolders'].pop(key), 'parentTalkId': new}


def _until(author, doc, starts, stop=()):
    """The lines behind these up to the ones in `stop`, and whether one of those was met."""
    out, met, todo = [], False, [t for t in starts if t]
    while todo:
        t = todo.pop(0)
        met = met or t in stop
        if t not in stop and t not in out and str(t) in doc['talks']:
            out.append(t)
            todo[:0] = author._following(doc, t)
    return out, met


def _starts_of(doc, option):
    row = doc['options'].get(str(option)) or {}
    return [*ids(row.get('talkId')), *ids(row.get('talkId2'))]


def _returning(author, doc, line, picks):
    """The options after which the player stands before the same question again."""
    return [o for o in picks if _until(author, doc, _starts_of(doc, o), {line})[1]]


def _branch(author, doc, line, option):
    """(the lines of one option alone, the line they go on to): what the editor folds under it, or else everything up to where its way
    meets that of another option."""
    way = (doc['branchFolders'].get(f'{line}:{option}') or {}).get('continuation') or {}
    on = way.get('talkId') if way.get('kind') == 'talk' else None
    mine = _until(author, doc, _starts_of(doc, option), {line})[0]
    if on == line or on in mine or on in _starts_of(doc, option):
        after = set(_until(author, doc, [on], {line})[0]) if on != line else ()
    else:
        on, after = None, {t for o in choices(doc['talks'][str(line)]) if o != option for t in _until(author, doc, _starts_of(doc, o), {line})[0]}
    return [t for t in mine if t not in after], on


def _meeting(author, draft, line, picks=None):
    """The line where the branches of a choice come together again: the one all of them reach, or else the one the main line goes on with.
    Options that only lead back to the question have no say in it."""
    doc = draft.doc
    picks = choices(doc['talks'][str(line)]) if picks is None else picks
    back = _returning(author, doc, line, picks)
    picks = [o for o in picks if o not in back]
    if len(picks) < 2:  # a single option is a button to go on with: behind it, or behind the lines folded under it, is the main line
        return next((t for o in picks for t in [_branch(author, doc, line, o)[1] if f'{line}:{o}' in doc['branchFolders'] else next(iter(_starts_of(doc, o)), None)] if t), None)
    after = lambda t: set(_until(author, doc, [t], {line})[0])
    for t in _until(author, doc, _starts_of(doc, picks[0]), {line})[0]:  # every way comes to it, and none goes past it
        ways = [_until(author, doc, [x for x in _starts_of(doc, o) if x != t], {t, line}) for o in picks]
        if all(met or t in _starts_of(doc, o) for o, (_, met) in zip(picks, ways)) and not any(set(w) & after(t) for w, _ in ways):
            return t
    ways = [ids((doc['options'].get(str(o)) or {}).get('talkId')) for o in picks]
    if all(ways) and len({tuple(w) for w in ways}) == 1:
        return ways[0][0]
    noted = [f['continuation']['talkId'] for o in picks for f in [doc['branchFolders'].get(f'{line}:{o}')] if f and (f.get('continuation') or {}).get('kind') == 'talk' and str(f['continuation'].get('talkId')) in doc['talks']]
    if noted:
        return max(noted, key=noted.count)
    ways = [author._walk(doc, w) for w in ways]
    return next((t for w in ways for t in w if sum(t in other for other in ways) > 1), None)


def fault(text):
    """A remark that asks for something to be done."""
    from studio_author import Fault
    return Fault(text)


def owner_of(doc, line):
    return next(iter(doc.get('talkOwners', {}).get(str(line)) or []), None)


def _where(doc, event):
    return f'“{(doc["events"].get(str(event)) or {}).get("title") or event}”'


def _named(doc, line):
    return f'{quoted(doc["talks"].get(str(line)))}（{line}）' if line else '结束'


def _offered(doc, line):
    """The options of a line with the first line behind each, for somebody who has to choose where to write."""
    out = []
    for o in choices(doc['talks'][str(line)]):
        row = doc['options'].get(str(o)) or {}
        on = next(iter(through(doc, row.get('talkId'))), 0)
        out.append(f'“{row.get("content") or o}”' + (f'的第一句是 {on}' if on else '之后没有对话'))
    return '；'.join(out)


# ── what is to be seen stays as it was ──
def follow(author, doc, starts):
    """{line: (the scene before it, the scene while it is shown)}, on the first way that leads to it."""
    out, todo = {}, [(t, None) for t in starts if str(t) in doc['talks']]
    while todo:
        t, before = todo.pop(0)
        if t in out:
            continue
        before = before.copy() if before else Scene()
        scene = before.copy()
        scene.step(doc, doc['talks'][str(t)])
        out[t] = before, scene
        todo += [(x, scene) for x in author._following(doc, t) if x not in out and str(x) in doc['talks']]
    return out


def _bring(row, person, want, have):
    """The movements that make a person look on this line the way they did."""
    out = []
    if not have or have['side'] != want['side']:
        out.append([person, 1002, 1, want['side'] or 3, 0])
        have = {**(have or {'flip': False, 'face': 0, 'outfit': None, 'shadow': False}), 'x': (have or {}).get('x', 0) if (have or {}).get('side') is None else 0, 'y': (have or {}).get('y', 0) if (have or {}).get('side') is None else 0}
    out += [[person, 3007, 0]] if have['flip'] != want['flip'] else []
    out += [[person, 3006, want['outfit']]] if want['outfit'] is not None and have['outfit'] != want['outfit'] else []
    out += [[person, 3012 if want['shadow'] else 3013]] if have['shadow'] != want['shadow'] else []
    out += [[person, code, want[key] - have[key], 0] for key, code in (('x', 3004), ('y', 3008)) if have[key] != want[key]]
    return out + ([[person, 3000, want['face']]] if have['face'] != want['face'] else [])


def _whom(row, but=()):
    """Whoever has to be there on a line: they speak, move or are lit. For those in `but` as (0, person) light alone is no reason."""
    active = [*ids(row.get('roleIds')), *[a[0] for a in acts(row) if a[1] != 5001]]
    return list(dict.fromkeys(p for p in [*active, *[p for p in ids(row.get('highlights')) if (0, p) not in but]] if p >= 0))


def mend(author, draft, owner, was, whole=(), line=None, but=()):
    """After a change: whoever could be seen on a line and is needed there comes back in with the side, face and clothes they
    had. On the lines in `whole` everything is as it was, the picture and what lies over it included; nothing is touched on the
    lines in `but`, nor for a person in it as (line, person); (0, person) come back only to speak or act. Returns what was changed, in words."""
    start = beginnings(author, draft.doc, owner, line)
    doc, told, done, todo = draft.doc, [], set(), [(t, None) for t in start]
    name = lambda p: author._person_name(doc, p)
    while todo:
        t, base = todo.pop(0)
        if t in done or str(t) not in doc['talks']:
            continue
        done.add(t)
        base = base.copy() if base else Scene()
        row = doc['talks'][str(t)]
        if t in was and t not in but and spoken(row):
            before, want = was[t]
            twice = [p for p in dict.fromkeys(a[0] for a in acts(row) if a[1] in ENTRY) if (base.people.get(p) or {}).get('side') == want.people.get(p, {}).get('side') and p in base.people and p not in base.leaving and p not in before.people]
            shown = row.get('bg') or 0
            if twice and not (shown == -1 or shown > 0 and shown != base.bg):  # they came in on a line that stands before this one now
                always = [p for p in twice if _stands(author, doc, start, t, p, True)]
                draft.row('talks', t)['roles'] = [a for a in acts(row) if not (a[0] in always and a[1] in ENTRY or a[0] in twice and a[1] == 3007)]
                row = doc['talks'][str(t)]
            have = base.copy()
            have.step(doc, row)
            if t in whole and want.bg != have.bg and not row.get('bg'):
                draft.row('talks', t)['bg'] = want.bg or 0
                row, have = doc['talks'][str(t)], base.copy()
                have.step(doc, row)
                told.append(f'{_named(doc, t)}接过原来的背景。')
            needed = list(want.people) if t in whole else [p for p in _whom(row, but) if p in want.people]
            for p in needed:
                there, now = want.people[p], have.people.get(p)
                if (t, p) in but or not there['side'] or there['phone'] or p in want.leaving and p not in base.people and t not in whole:
                    continue
                if now and now['side'] and p in before.people and p not in base.people and not acts(row):
                    now = None  # the game would bring them in by itself, somewhere else than they stood
                if t not in whole and now and now['side'] or now and all(now[k] == there[k] for k in there):
                    continue
                more = _bring(row, p, there, now)
                if more and p in have.leaving and t not in whole:
                    continue
                opens = (row.get('bg') or 0) not in (0, -2, base.bg)  # another picture has sent everybody off
                if not opens and any(a[1] == 3007 for a in more) and any(a[1] in ENTRY for a in more) and _stands(author, doc, start, t, p):
                    more = [a for a in more if a[1] != 3007]  # on another way they stand here already and would turn their back
                if more:
                    mine = draft.row('talks', t)
                    first = [a for a in more if a[1] != 3000]
                    mine['roles'] = [*first, *acts(mine), *[a for a in more if a[1] == 3000]]
                    if not acts(row) and not first:
                        mine['roles'] = more
                    if any(a[1] in ENTRY for a in more):
                        told.append(f'{name(p)}在{_named(doc, t)}登场（{ {1: "左", 2: "右", 3: "中"}[there["side"]] }）。')
                    row = doc['talks'][str(t)]
            if t in whole:
                gone = [p for p, r in have.people.items() if p not in want.people and p not in have.leaving and r['side'] and p not in _whom(row)]
                if gone:
                    draft.row('talks', t)['roles'] = [*acts(row), *[[p, 2002, 0] for p in gone]]
                    told.append(f'{SEVERAL(map(name, gone))}在{_named(doc, t)}退场。')
                need = _screen_for(want, have)
                if need and not row.get('screenEffect'):
                    draft.row('talks', t)['screenEffect'] = need
                    if need[0] == 4007:
                        draft.row('talks', t)['highlights'] = [want.call['holder'], *[p for p in ids(row.get('highlights')) if p != want.call['holder']]]
                    told.append(f'{_named(doc, t)}接过原来的屏幕效果“{SHOW.get(need[0], need[0])}”。')
                elif need:
                    told.append(f'原来的屏幕效果“{SHOW.get(need[0], need[0])}”没有地方放，已随之取消。')
                row = doc['talks'][str(t)]
            have = base.copy()
        else:
            have = base.copy()
        have.step(doc, doc['talks'][str(t)])
        todo += [(x, have) for x in author._following(doc, t) if x not in done]
    return told + _rejoined(author, draft, start, was, but)


def _rejoined(author, draft, start, was, but=()):
    """Where branches meet, whoever is needed has to be there whichever way the player came: they come in on the last line of the
    branch that lacks them."""
    doc, told, now = draft.doc, [], follow(author, draft.doc, start)
    lead = {}
    for x in now:
        for t in author._following(doc, x):
            lead.setdefault(t, []).append(x)
    there = lambda scene, p: bool((scene.people.get(p) or {}).get('side')) and p not in scene.leaving
    cut = lambda t: (doc['talks'][str(t)].get('bg') or 0) not in (0, -2, now[t][0].bg) if t in now else True

    def needed(t):
        """Whoever speaks, moves or is lit from this line on, up to the next picture, without coming in there first."""
        out, entered, seen_, todo = [], set(), set(), [t]
        while todo:
            x = todo.pop(0)
            if x in seen_ or x not in now or cut(x):
                continue
            seen_.add(x)
            row = doc['talks'][str(x)]
            entered |= {a[0] for a in acts(row) if a[1] in ENTRY}
            out += [p for p in _whom(row, but) if p not in entered and p not in out]
            todo += author._following(doc, x)
        return out
    for t in [t for t in now if t in was and len(lead.get(t, ())) > 1 and not cut(t)]:
        for p in needed(t):
            if not there(was[t][0], p):
                continue
            lacking = [x for x in lead[t] if (x, p) not in but and not there(now[x][1], p) and there(was.get(x, was[t])[1], p) and not choices(doc['talks'][str(x)]) and spoken(doc['talks'][str(x)])]
            for x in lacking if len(lacking) < len(lead[t]) else ():
                mine = draft.row('talks', x)
                own = acts(mine)
                for w in ids(mine.get('roleIds')) if not own else ():  # with a movement on it the line brings its speaker in no more
                    if w >= 0 and w != p and (cut(x) or w not in now[x][0].people) and (now[x][1].people.get(w) or {}).get('side'):
                        old = was[x][1].people.get(w) if x in was and there(was[x][1], w) else now[x][1].people[w]
                        own += _bring(mine, w, {**old, 'face': 0}, None)
                mine['roles'] = [*_bring(mine, p, {**was[t][0].people[p], 'face': 0}, None), *own]
                told.append(f'{author._person_name(doc, p)}在{_named(doc, x)}登场（{ {1: "左", 2: "右", 3: "中"}[was[t][0].people[p]["side"]] }）。')
    return told


def _stands(author, doc, start, line, person, everywhere=False):
    """Whether this person is on the stage already on one of the ways that lead to a line, or on all of them."""
    there = [bool((scene.people.get(person) or {}).get('side')) and person not in scene.leaving for t, (_, scene) in follow(author, doc, start).items() if line in author._following(doc, t)]
    return all(there) and bool(there) if everywhere else any(there)


def _screen_for(want, have):
    """The one screen effect that makes what lies over the picture as it was."""
    if want.cg != have.cg:
        return [4017] if want.cg is None else [4015, want.cg]
    if bool(want.call) != bool(have.call):
        return [4007, want.call['bg'], *want.call['who']] if want.call else [4008]
    if want.dark != have.dark:
        return [4011, want.dark]
    if set(want.tint) != set(have.tint):
        return [next(k for k, v in TINTS.items() if v == want.tint[-1])] if want.tint else [4003]
    return None


# ── lines that only come under a condition ──
def dress(author, draft, spec, row, names, said):
    """What a line may carry besides its words and movements: a note to open, people in the light."""
    doc = draft.doc
    if spec.get('paper') not in NOTHING:
        row['roles'] = [*(row.get('roles') or []), [PROTAGONIST, 5001, note(author, draft, spec['paper'])]]
    if spec.get('highlights') not in (*NOTHING, []):
        row['highlights'] = [author._speaker(doc, p) for p in listed(spec['highlights'])]


def usual_name(doc, event, whom, line=0):
    """The name that stands over everything these people say in an event (“摊主”), when it is always the same one."""
    found = {str(r.get('roleName') or '') for k, r in doc['talks'].items() if int(k) // 1000 == event and int(k) != line and whom[0] > 0 and ids(r.get('roleIds')) == whom and spoken(r)}
    return next(iter(found)) if len(found) == 1 else None


def timed(spec):
    """{"seconds": 8, "choose": "先找手电"} on a new line: the game takes the first option when the time is up."""
    limit = spec['time_limit']
    spec['time_limit'], taken = next((limit[k] for k in ('seconds', 'time', 'value') if k in limit), 0), next((limit[k] for k in ('choose', 'then', 'default', 'option') if limit.get(k) not in NOTHING), None)
    if taken is not None:
        hit = next((o for o in spec.get('options') or [] if str(taken).strip() in (str(o.get('text')).strip(), str(o.get('key') or ''))), None)
        if not hit:
            raise AgentError(f'time_limit 中的“{taken}”不是这句的选项。可写：{SEVERAL(str(o.get("text")) for o in spec.get("options") or []) or "无"}。')
        spec['options'] = [hit, *[o for o in spec['options'] if o is not hit]]


def terms(author, spec, names, said):
    """The condition of a line, with `gender` as a short way to write the most common one."""
    rows = author._checked('condition', spec.get('condition') if spec.get('condition') not in NOTHING else [], names, f'{said}的 condition ')
    if spec.get('gender') not in (*NOTHING, '不限'):
        sex = SEX.get(str(spec['gender']).strip())
        if not sex:
            raise AgentError(f'{said}的 gender 可写“男”或“女”，表示只对该性别的主角出现。')
        rows = [[1, 99, sex], *rows]
    return rows


def note(author, draft, given):
    """The number of a paper the player opens: an existing one, or a new one from its words."""
    doc = draft.doc
    if is_number(given):
        if str(int(given)) not in doc.get('papers', {}):
            raise AgentError(f'纸条 {given} 不存在。新纸条写 paper={{"text": 内容, "name": 落款}}。')
        return int(given)
    given = {'text': given} if isinstance(given, str) else given
    text = next((str(given[k]) for k in ('text', 'content', '内容') if given.get(k)), '') if isinstance(given, dict) else ''
    if not text.strip():
        raise AgentError('paper 写 {"text": 纸条内容, "name": 落款}，或已有纸条的编号。')
    ident = int(author.store.record_ids.allocate('PaperCfg', {**doc.get('papers', {}), **draft.tables.get('PaperCfg', {}).get('set', {})}))
    row = {'id': ident, 'content': text, 'name': str(next((given[k] for k in ('name', 'sign', '落款') if given.get(k)), '')), 'type': int(given.get('type') or 0), 'scale': given.get('scale') or 0, 'alignment': int(given.get('alignment') or 0)}
    draft.tables.setdefault('PaperCfg', {'set': {}, 'remove': []})['set'][str(ident)] = row
    doc.setdefault('papers', {})[str(ident)] = row
    return ident


def home(doc, line):
    """The event a line belongs to, also one that is written in this very call."""
    return owner_of(doc, line) or (line // 1000 if str(line // 1000) in doc['events'] else None)


def settle(author, draft):
    """What can only be decided when every line of a call is in its place: who comes back after a scene in between, calls, conditions."""
    doc = draft.doc
    for line in draft.again:
        scene = _before_cut(author, doc, home(doc, line), line)
        if not scene:
            raise AgentError('background="恢复"用于回到换背景之前的场景，而这句之前没有换过背景。请写明背景。')
        draft.row('talks', line)['bg'] = scene.bg
        _again(draft, line, scene, True)
        _once(author, draft, line)
    draft.again = []
    rings, draft.rings = draft.rings, []
    for line in rings:
        row = draft.row('talks', line)
        row['screenEffect'] = _ring(author, draft, line, row['screenEffect'], home(doc, line), draft.remarks)
    opened, draft.opened = draft.opened, []
    for line in opened:
        draft.remarks += _unfinished(author, doc, line)
    if draft.gates:
        gates(author, draft)


def _unfinished(author, doc, line):
    """A black screen, a CG or a call that begins on this line and is never over."""
    code = lambda t: [int(v) if isinstance(v, float) and v == int(v) else v for v in doc['talks'][str(t)].get('screenEffect') or [0]]
    here, behind = code(line), author._walk(doc, author._following(doc, line))
    if here[0] == 4011 and here[1:2] != [0] and len(behind) > 1 and not any(code(t)[0] == 4011 and code(t)[1:2] == [0] for t in behind):  # a story may well end with closed eyes
        return [fault(f'画面从{_named(doc, line)}起全黑，之后没有亮回来。在亮起的一句写 screen="睁眼"。')]
    if here[0] == 4015 and behind and not any(code(t)[0] == 4017 for t in behind):
        return [fault(f'CG 从{_named(doc, line)}起一直显示，之后没有收掉。在收掉的一句写 cg="end"。')]
    if here[0] == 4007 and not any(code(t)[0] == 4008 for t in behind):
        last = _hang_up(author, doc, line, here[2:])
        return [fault('通话没有挂断。在挂断的一句写 screen="挂电话"' + (f'，例如{_named(doc, last)}' if last else '，通常是一句旁白') + '。')]
    return []


def _once(author, draft, line):
    """Whoever is back on this line does not come in once more on the next ones."""
    doc, there, todo, seen = draft.doc, {a[0]: a[3] for a in acts(draft.doc['talks'][str(line)]) if a[1] in ENTRY and len(a) > 3}, author._following(draft.doc, line), {line}
    while todo:
        t = todo.pop()
        row = doc['talks'].get(str(t))
        if row is None or t in seen or row.get('bg'):
            continue
        seen.add(t)
        twice = {a[0] for a in acts(row) if a[1] in ENTRY and len(a) > 3 and there.get(a[0]) == a[3]}
        if twice:
            draft.row('talks', t)['roles'] = [a for a in acts(row) if not (a[0] in twice and (a[1] in ENTRY or a[1] == 3007))]
        todo += author._following(doc, t)


def opposite(a, b):
    """Two conditions of which always exactly one holds."""
    if len(a) != 1 or len(b) != 1 or len(a[0]) != 3 or len(b[0]) != 3:
        return False
    a, b = a[0], b[0]
    return a[:2] == b[:2] == [1, 99] and {a[2], b[2]} == {1, 2} or a[0] == b[0] and a[1] == -b[1] and a[2] == b[2]


def gates(author, draft):
    """Lines that were written with a condition: what leads to them judges it first, and who does not meet it goes on behind them.
    The game judges a condition when a line is over, so it belongs on the line before; where that one is taken a line without words does it."""
    doc, runs, before = draft.doc, [], None
    for check, line, after in draft.gates:
        if runs and runs[-1][0] == check and runs[-1][2] == line:
            runs[-1][1].append(line)
            runs[-1][2] = after
        else:
            runs.append([check, [line], after])
    draft.gates = []
    for check, lines, after in runs:
        first, last = lines[0], doc['talks'][str(lines[-1])]
        behind = ids(last.get('nextTalk')) if not choices(last) else [after] if after else []
        came = arrivals(doc).get(first, [])
        if before and opposite(before[0], check) and before[2] == first:  # “if … else …”: the other side of the same question
            line = draft.row('talks', before[1])
            line.update(nextTalk=list(behind), option=[] if behind else line.get('option') or [])
            author._close(draft, [before[1]])
            before = None
            continue
        alone = len(came) == 1 and came[0][0] == 'talks' and came[0][2] == 'nextTalk'
        lead = doc['talks'][str(came[0][1])] if alone else None
        failed = behind or [node(author, draft, first // 1000)]  # with no other way the game would play the line after all
        if alone and not choices(lead) and not _forks(draft, came[0][1]):
            draft.row('talks', came[0][1]).update(check=clone(check), nextTalk=[first], nextTalk2=list(failed), option=[])
        else:
            judge = node(author, draft, first // 1000, [first], failed, check)
            steer(draft, {first: [judge]}, keep={judge})
        before = check, lines[-1], next(iter(behind), None)


# ── music ──
def score(author, draft, chain, given, spec):
    """From each of these lines on this piece plays, until the next one begins or the story is over. None takes the piece away that
    begins there. Returns what plays where now, in words."""
    import scoring
    doc, pid = draft.doc, draft.id
    follows, name = scoring.graph(doc['talks'], doc['options'], chain), author.names(pid, doc)[0]
    cues = draft.cues()
    of = {t: g for g in cues['bgm'] for t in ids(g.get('talkIds'))}
    kinds = author._rows(pid, 'AudioCfg')
    native = lambda t: a if t not in of and (a := doc['talks'][str(t)].get('audio') or 0) > 0 and (kinds.get(str(a)) or {}).get('type', 1) == 1 else 0
    signs, plain = {}, lambda g: (g.get('audioId'), g.get('loop', True), g.get('volume', 1))
    mark = lambda s: signs.setdefault(s, len(signs) + 1)
    started = {t: mark(plain(of[t]) if t in of else (native(t), True, 1)) for t in author._starts(pid, doc, chain, follows)}
    for t in given:
        started.pop(t, None)
        if spec:
            started[t] = mark(plain(spec))
    now, spots = scoring.spread(chain, follows, started), set(given)
    reached = set(author._walk(doc, given))
    sign = {n: s for s, n in signs.items()}
    fresh = {}
    for t in [t for t in chain if t in reached]:  # what comes before the first of these lines is not touched
        group, new = of.get(t), sign.get(now.get(t))
        if group is not None and new == plain(group) and t not in spots:
            continue
        if group is not None:
            group['talkIds'] = [x for x in ids(group['talkIds']) if x != t]
        audio = doc['talks'][str(t)].get('audio') or 0
        if audio > 0 and (kinds.get(str(audio)) or {}).get('type', 1) == 1:
            draft.row('talks', t)['audio'] = 0
        if new:
            fresh.setdefault(new, []).append(t)
    for (audio, loop, volume), lines in fresh.items():
        cues['bgm'].append({'id': 'ai-' + uuid.uuid4().hex[:16], 'audioId': audio, 'loop': loop, 'volume': volume, 'talkIds': lines})
    cues['bgm'] = [g for g in cues['bgm'] if g.get('talkIds')]
    return [f'{_named(doc, t)}起：{name("AudioCfg", piece)}' for t, piece in author._starts(pid, doc, chain, follows).items()]


def _in_range(draft, old, new, behind=True):
    """Lines that were put beside this one belong to the same stretch of music."""
    for group in (draft.doc.get('audioCues') or {}).get('bgm') or []:
        if old in ids(group.get('talkIds')):
            cues = draft.cues()
            mine = next(g for g in cues['bgm'] if g.get('id') == group.get('id') and old in ids(g.get('talkIds')))
            taken = {t for g in cues['bgm'] for t in ids(g.get('talkIds'))}
            at = mine['talkIds'].index(old) + behind
            mine['talkIds'][at:at] = [t for t in new if t not in taken]
            return


# ── putting lines in ──
def _spot(author, draft, value, chain, event):
    line = author._line(draft.doc, value)
    if line not in chain:
        other = owner_of(draft.doc, line)
        raise AgentError(f'对话 {line} 不在{_where(draft.doc, event)}中' + (f'，它属于{_where(draft.doc, other)}（{other}）' if other and other != event else '，也没有接入剧情') + '。请先用 get_event 查看当前编号。')
    return line


def _ends(author, draft, chain):
    """(lines, options) where an event is over, and those that end by themselves while the main line goes on: new lines do not belong behind them."""
    doc = draft.doc
    lines = [t for t in chain if not ids(doc['talks'][str(t)].get('nextTalk')) and not choices(doc['talks'][str(t)])]
    loose = [o for t in chain for o in choices(doc['talks'][str(t)]) if str(o) in doc['options'] and not ids(doc['options'][str(o)].get('talkId'))]  # options that end the event at once
    inside = {t for f in doc['branchFolders'].values() if f.get('kind') != 'condition' for t in ids(f.get('talkIds'))}
    ways = [set(author._walk(doc, ids((doc['options'].get(str(o)) or {}).get('talkId')))) for t in chain if len(choices(doc['talks'][str(t)])) > 1 for o in choices(doc['talks'][str(t)])]
    reached = {t: sum(t in way for way in ways) for t in lines}
    main = [t for t in lines if t not in inside and not (reached[t] < 2 and max(reached.values()) > 1)]
    if main and ways:
        return main, [], [*[quoted(doc['talks'][str(t)]) for t in lines if t not in main], *[f'选项“{doc["options"][str(o)].get("content")}”' for o in loose]]
    return lines, loose, []


def _open(draft, old, new, first):
    """Lines put in front of the first one: the picture is there from the start, and so is everybody who was."""
    doc = draft.doc
    if any(doc['talks'][str(t)].get('bg') for t in new):  # another scene comes first
        return
    there, here = draft.row('talks', old), draft.row('talks', first)
    here['bg'], there['bg'] = there.get('bg') or 0, 0
    mine, came = {a[0] for t in new for a in acts(doc['talks'][str(t)]) if a[1] in ENTRY}, {a[0] for a in acts(there) if a[1] in ENTRY}
    moved = [a for a in acts(there) if a[0] in came and (a[1] in ENTRY or a[1] in BRINGS)]
    here['roles'] = [*[a for a in moved if a[0] not in mine], *acts(here)]
    there['roles'] = [a for a in acts(there) if a not in moved]


def _place(draft, new, spot, behind):
    """New lines in the list beside this one, and in the branch it belongs to."""
    folders = draft.doc['branchFolders'].values()
    for f in folders:
        if spot in ids(f.get('talkIds')):
            at = f['talkIds'].index(spot) + behind
            f['talkIds'][at:at] = [t for t in new if not any(t in ids(g.get('talkIds')) for g in folders)]
            break
    draft.order = [t for t in draft.order if t not in new]
    at = draft.order.index(spot) + behind if spot in draft.order else len(draft.order)
    draft.order[at:at] = new


def add(author, mod, event=None, lines=None, after=None, before=None, move=None):
    """New lines, or lines that are there already (`move`), at the end of an event, behind one line or in front of one."""
    if (lines is None) == (move is None):
        raise AgentError('lines（新写的对话）与 move（要移动的已有对话编号）写其中一项。')
    if after not in (None, '') and before not in (None, ''):
        raise AgentError('after（插在这句之后）与 before（插在这句之前）只写一项。')
    if lines is not None:
        lines = clone(lines)
        author._check_lines(lines)
    draft = author._draft(mod)
    doc = draft.doc
    opening = after in (0, '0', '开头', 'start') or before in (0, '0', '开头', 'start')
    after, before = (None if opening or v in (None, '') else v for v in (after, before))
    stretch = isinstance(move, dict)
    if move is not None:
        move, source = _stretch(author, doc, move)
    known = next((v for v in (after, before, *listed(move)) if v is not None), None)
    owner = author._event_id(doc, event) if event not in (None, '') else owner_of(doc, author._line(doc, known)) if known is not None else None
    if owner is None and known is None:
        raise AgentError('请写明 event（事件），或用 after、before 指定插入的位置。')
    if owner is not None:
        row, chain, outside = author._event_row(doc, owner), author._chain(doc, owner), None
        if not author._own(doc, 'events', owner):
            raise AgentError(f'事件 {owner} 是原版事件。请先用 adopt_original 放进模组。')
        doc['_term'] = _age(doc, owner)
    else:
        chain, outside = author._read_in_order(doc, beginnings(author, doc, None, author._line(doc, known))), _outside(author, draft, author._line(doc, known))
    names, was = author.names(draft.id, doc), follow(author, doc, beginnings(author, doc, owner, known))
    spot = _spot(author, draft, after if after is not None else before, chain, owner) if after is not None or before is not None else None
    if opening:
        before, spot = chain[0] if chain else None, chain[0] if chain else None
        opening = bool(chain)
    if spot is not None and spot in (ids(doc['events'].get(str(owner), {}).get('talkId')) if owner else chain[:1]) and before is not None:
        opening = True
    notes, asked_for = [], clone(lines or [])
    if move is None and spot is not None and owner and not opening:
        spot, behind_ = _other_side(author, draft, owner, spot, after is not None, lines, notes)
        after, before = (spot, None) if behind_ else (None, spot)
    if after is not None and choices(doc['talks'][str(spot)]):
        raise AgentError(f'{_named(doc, spot)}之后是选项，新句不能插在它与选项之间。放在提问之前写 before={spot}；放进某个选项写 before=该选项的第一句：{_offered(doc, spot)}。选项还没有对话时用 set_options 的 lines。')
    if move is not None and (source != owner or any(_forks(draft, t) or _gate(doc, {t}, t)[0] != [] for t in move)):
        return _transfer(author, draft, source, owner, move, spot, after is not None, opening, was, notes, stretch)
    if move is not None:
        order = _shift(author, draft, owner, chain, move, spot, after is not None, opening, notes)
        asks = False
    else:
        base = was.get(spot, (Scene(), Scene())) if spot is not None else (Scene(), was[chain[-1]][1]) if chain else (Scene(), Scene())
        base = base[0] if before is not None else base[1]
        again = _returns(author, doc, lines, base)
        stage = {p: r['side'] for p, r in base.people.items() if r['side'] and p not in base.leaving}, base.bg
        ends, loose, apart = _ends(author, draft, chain) if spot is None else ([], [], [])
        skipped = _skip(draft, spot, lines) if after is not None else []
        asks, then, fork = bool(lines[-1].get('options')), None, after is not None and _forks(draft, spot)
        block = owner or author._line(doc, known) // 1000
        if before is not None:
            then = spot
        elif after is not None and not fork:
            then = next(iter(ids(doc['talks'][str(spot)].get('nextTalk'))), None)
        elif fork and asks:  # the question on the way needs a line to stand on, options are none
            then = node(author, draft, block)
            _hand_on(draft, spot, then)
            fork = False
        first, order = author._write(draft, block, lines, names, then=then, stage=(dict(stage[0]), stage[1]))
        if fork:
            _hand_on(draft, spot, order[-1])
        if after is not None:
            link = draft.row('talks', spot)
            link['nextTalk'], link['option'] = [first], []
            author._onward(draft, spot, first)
            for line, field in skipped:
                draft.row('talks', line)[field] = [first]
        elif before is not None:
            steer(draft, {t: [first] for t in (ids(doc['events'][str(owner)]['talkId']) if opening and owner else [spot])}, keep=set(order))
            if opening and owner and len(both := ids(draft.was.get(('events', str(owner)), {}).get('talkId'))) > 1 and not asks:
                draft.row('talks', order[-1])['nextTalk'] = both  # his first line and hers
        for end in ends:
            link = draft.row('talks', end)
            link['nextTalk'], link['option'] = [first], []
            author._onward(draft, end, first)
        for option in loose:
            draft.row('options', option)['talkId'] = [first]
            for f in doc['branchFolders'].values():
                if f.get('optionId') == option and not ids(f.get('talkIds')):
                    f['continuation'] = {'kind': 'talk', 'talkId': first}
        if owner and not chain:
            draft.row('events', owner)['talkId'] = [first]
        if apart:
            notes.append(f'{SEVERAL(apart)}的分支原来单独结束，没有接到新的对话。需要接上时，对其末句用 edit_line 写 next={first}。')
        if opening:
            _open(draft, spot, order, first)
        at = spot if spot is not None else ends[-1] if ends else chain[-1] if chain else None
        _place(draft, order, at, before is None)
        if opening or after is not None or ends:
            _in_range(draft, at, order, before is None)
            audio = (doc['talks'].get(str(at)) or {}).get('audio') or 0
            if opening and audio > 0 and not any(at in ids(g.get('talkIds')) for g in (doc.get('audioCues') or {}).get('bgm') or []) and (author._rows(draft.id, 'AudioCfg').get(str(audio)) or {}).get('type', 1) == 1:
                draft.row('talks', first)['audio'], draft.row('talks', at)['audio'] = audio, 0
        if owner is None or row.get('type') not in (70, 71):
            for t, everybody in again:
                _again(draft, order[t], base, everybody)
            author._stand(doc, first, set(order), None if opening else (dict(stage[0]), stage[1]))
        author._close(draft, order)
    if outside:
        key, folder = outside
        draft.outside[key] = {**folder, 'talkIds': [t for t in author._read_in_order(doc, beginnings(author, doc, None, order[0]))], 'uses': [{**u, 'entryId': order[0]} if opening and u.get('entryId') == spot else u for u in folder.get('uses') or []]}
    if move is None:
        notes += [w for bg in dict.fromkeys(doc['talks'][str(t)].get('bg') or 0 for t in order) for w in _grades(doc, bg)]
    also = mend(author, draft, owner, was, line=order[0], but=set(order) if move is None else ())
    told = _aftermath(author, draft, owner, was, order, move is not None)
    return _answer(author, draft, owner, {**({'eventId': owner} if owner else {}), 'lineIds': order}, order, [*notes, *told, *_one_sided(author, draft, owner, order, asked_for)], also)


def _met_by(author, doc, owner, line, sex):
    """The lines of an event one of the two protagonists can come to."""
    seen_, todo = [], beginnings(author, doc, owner, line)[sex - 1:sex] or beginnings(author, doc, owner, line)[:1]
    while todo:
        t = todo.pop()
        row = doc['talks'].get(str(t))
        if row is None or t in seen_:
            continue
        seen_.append(t)
        asked = next((c[2] == sex for c in row.get('check') or [] if c[:2] == [1, 99]), None) if len(row.get('check') or []) == 1 else None
        fields = [row.get('nextTalk')] if asked else [row.get('nextTalk2')] if asked is False else [row.get('nextTalk'), row.get('nextTalk2')]
        fields = fields if not choices(row) else [(doc['options'].get(str(o)) or {}).get(f) for o in choices(row) for f in ('talkId', 'talkId2')]
        todo += [way[min(sex, len(way)) - 1] for way in map(ids, fields) if way]
    return seen_


def _meant_for(spec):
    """1 or 2 when a new line is only for him or only for her."""
    return SEX.get(str(spec.get('gender')).strip()) or next((c[2] for c in spec.get('condition') or [] if isinstance(c, list) and c[:2] == [1, 99] and len(c) == 3), None) if isinstance(spec.get('condition') or [], list) else SEX.get(str(spec.get('gender')).strip())


def _other_side(author, draft, owner, spot, behind, lines, notes):
    """Lines for one protagonist beside a line only the other one hears would never be seen: they go to the same place on their own side.
    Returns (the line they go to, whether behind it)."""
    doc, sexes = draft.doc, {_meant_for(s) for s in lines}
    if len(sexes) != 1 or None in sexes:
        return spot, behind
    sex = sexes.pop()
    theirs = _met_by(author, doc, owner, spot, sex)
    if spot in theirs or not theirs:
        return spot, behind
    meet = next((t for t in author._walk(doc, [spot]) if t in theirs), None)
    if not meet:
        raise AgentError(f'{_named(doc, spot)}只有{"女" if sex == 1 else "男"}主角会看到，写给{"男" if sex == 1 else "女"}主角的句子放在这里不会出现。请写{"男" if sex == 1 else "女"}主角那一支的句子编号，见 get_event 的 next。')
    others = set(_met_by(author, doc, owner, spot, 3 - sex))
    own = [t for t in theirs if t not in others and any(meet in ids(doc['talks'][str(t)].get(f)) for f in ('nextTalk', 'nextTalk2')) and not choices(doc['talks'][str(t)]) and not _forks(draft, t)]
    new = (own[0], True) if behind and len(own) == 1 else (meet, False)
    if new[1]:  # only they come this way: no condition is needed
        for s in lines:
            s.pop('gender', None)
            if s.get('condition'):
                s['condition'] = [c for c in s['condition'] if c[:2] != [1, 99]]
    notes.append(f'{_named(doc, spot)}只有{"女" if sex == 1 else "男"}主角会看到，新句已放到{"男" if sex == 1 else "女"}主角的一支：{_named(doc, new[0])}之{"后" if new[1] else "前"}。')
    return new


def _one_sided(author, draft, owner, order, specs):
    """New lines that only one of the two protagonists comes to, when nobody has asked for that."""
    doc = draft.doc
    if any(s.get('gender') not in NOTHING or [1, 99] in [c[:2] for c in s.get('condition') or [] if isinstance(c, list)] for s in specs):
        return []
    his, hers = (_met_by(author, doc, owner, order[0], sex) for sex in (1, 2))
    if (order[0] in his) == (order[0] in hers):
        return []
    mine, other = (his, set(hers)) if order[0] in his else (hers, set(his))
    behind = author._walk(doc, [order[0]])
    meet = next((t for t in behind if t in other), None)
    return [fault(f'新的位置只有{"男" if order[0] in his else "女"}主角会走到，{"女" if order[0] in his else "男"}主角看不到。' + (f'两种主角都要看到时，改用 before={meet}（两支汇合的一句）。' if meet else ''))]


def _age(doc, owner):
    """The school stage at which an event is told, when its conditions say so: people pull other faces as children."""
    try:
        some = craft.stages(doc['events'].get(str(owner)) or {})
    except (IndexError, KeyError):
        return ''
    return '' if not some or '小学' in some and len(some) > 1 else some[0]


def _outside(author, draft, line):
    """(key, folder) of a dialogue outside events that this line belongs to."""
    import external_dialogues
    folders = author._call(external_dialogues.load, author.store, draft.id, server, True)['folders']
    found = next(((k, f) for k, f in folders.items() if line in ids(f.get('talkIds'))), None)
    if not found and not draft.doc['_own'].get('talks'):
        raise AgentError(f'对话 {line} 不属于任何事件。')
    return (found[0], clone(found[1])) if found else None


def _skip(draft, line, lines):
    """Behind a line that only comes under a condition: whoever does not get it gets the new ones too. Lines with the same condition stay with it."""
    doc = draft.doc
    on = ids(doc['talks'][str(line)].get('nextTalk'))
    if len(on) != 1:
        return []
    out = []
    for key, ident, field in arrivals(doc).get(on[0], ()):
        judge = doc['talks'].get(str(ident)) if key == 'talks' and field == 'nextTalk2' else None
        at, way = next(iter(ids((judge or {}).get('nextTalk'))), 0) if judge and judge.get('check') else 0, set()
        while at and at != on[0] and at not in way and str(at) in doc['talks'] and not _forks(draft, at) and not choices(doc['talks'][str(at)]):
            way.add(at)
            last, at = at, next(iter(ids(doc['talks'][str(at)].get('nextTalk'))), 0)
        if way and at == on[0] and last == line and not all(judge['check'] == s.get('condition') for s in lines):
            out.append((ident, field))
    return out


def _returns(author, doc, lines, base):
    """[(number of the line, whether everybody comes back)]: the new lines that go back to the picture from before."""
    out, away = [], False
    for n, spec in enumerate(lines):
        given = spec.get('background')
        if given in NOTHING:
            continue
        if given in AGAIN:
            if not base.bg:
                raise AgentError('background="恢复"用于回到插入之前的场景，而插入的位置之前没有设置背景。请写明背景。')
            spec['background'] = base.bg
            if not away:  # nothing has changed yet: a cut to black and back to the same picture
                spec['background'] = -1
            out.append((n, True))
        elif away and author._background(doc, given) == base.bg:
            out.append((n, not (spec.get('cast') or spec.get('enter'))))
        away = spec['background'] == '黑屏' or author._background(doc, spec['background']) != base.bg
    return [(n, everybody) for n, everybody in out if everybody]


def _again(draft, line, base, everybody):
    """Everybody stands on this line where they stood before the lines that took the story elsewhere."""
    row = draft.row('talks', line)
    mine = {a[0] for a in acts(row) if a[1] in ENTRY}
    row['roles'] = [*[a for p, r in base.people.items() if r['side'] and p not in mine and p not in base.leaving and not r['phone'] for a in _bring(row, p, {**r, 'face': 0 if any(x[0] == p and x[1] == 3000 for x in acts(row)) else r['face']}, None)], *acts(row)]


def _shift(author, draft, owner, chain, move, spot, behind, opening, notes):
    """Lines that are there already go to another place, with everything they carry; a question takes its branches along."""
    doc = draft.doc
    moved = list(dict.fromkeys(_spot(author, draft, t, chain, owner) for t in listed(move)))
    if not moved:
        raise AgentError('move 写要移动的对话编号，按移动后的先后排列，如 [1234567005, 1234567006]。')
    family, on = {}, {}
    for t in moved:
        row = doc['talks'][str(t)]
        if choices(row):
            meet = _meeting(author, draft, t)
            if not meet:
                raise AgentError(f'{_named(doc, t)}带有选项，各分支没有共同的后续，不能移动。请先用 set_options 让分支接回同一句。')
            inner = _inside(author, doc, t, meet)
            family[t], on[t] = inner, [meet]
        elif _forks(draft, t):
            raise AgentError(f'{_named(doc, t)}之后按条件分成几支，不能单独移动。可以移动它前后的句子，或先用 edit_line 写 check="无" 取消条件。')
        else:
            family[t], on[t] = set(), ids(row.get('nextTalk'))
    inner = set().union(*family.values())
    if spot in moved or spot in inner:
        raise AgentError(f'移动的位置 {_named(doc, spot)} 就在要移动的对话之中。请另写一句作为位置。')
    moved = [t for t in moved if t not in inner]
    if spot is None:
        ends, loose, _ = _ends(author, draft, chain)
        ends = [t for t in ends if t not in moved and t not in inner]
        if not ends and not loose:
            raise AgentError('请用 after 或 before 写明移动到哪一句的后面或前面。')

    def onward(t):
        seen = set()
        while t in on and t not in seen:
            seen.add(t)
            t = next(iter(on[t]), 0)
        return t
    change = {t: [x] if (x := onward(t)) else [] for t in moved}
    keep = set(moved) | inner
    keep |= {('options', o) for t in keep for o in choices(doc['talks'][str(t)])}
    for t in moved:  # the picture and whoever was there with it belong to the scene, not to the words of its first line
        heir = doc['talks'].get(str(next(iter(change[t]), 0)))
        if doc['talks'][str(t)].get('bg') and heir and spoken(heir) and not heir.get('bg') and t != spot and next(iter(change[t])) not in inner:
            here, there = draft.row('talks', t), draft.row('talks', change[t][0])
            there['bg'], here['bg'] = here['bg'], 0
            came, own = {a[0] for a in acts(here) if a[1] in ENTRY}, {a[0] for a in acts(there) if a[1] in ENTRY}
            opened = [a for a in acts(here) if a[0] in came and (a[1] in ENTRY or a[1] in BRINGS)]
            here['roles'], there['roles'] = [a for a in acts(here) if a not in opened], [*[a for a in opened if a[0] not in own], *acts(there)]
            notes.append(f'{_named(doc, t)}上的背景与开场登场留给了{_named(doc, change[t][0])}。')
    touched = steer(draft, change, keep)
    row = doc['talks'][str(spot)] if spot is not None else None
    if spot is not None and behind:
        if choices(row):
            raise AgentError(f'{_named(doc, spot)}之后是选项，对话不能移到它与选项之间。放在提问之前写 before={spot}；放进某个选项写 before=该选项的第一句：{_offered(doc, spot)}。')
        fork, last = _forks(draft, spot), moved[-1]
        if fork and family[last]:
            last = None
        then = ids(row.get('nextTalk'))
        if fork:
            stand = last or node(author, draft, spot // 1000)
            _hand_on(draft, spot, stand)
            then = [stand] if not last else None
        mine = draft.row('talks', spot)
        mine['nextTalk'], mine['option'] = [moved[0]], []
        author._onward(draft, spot, moved[0])
    elif spot is not None:
        then = [spot]
        steer(draft, {spot: [moved[0]]}, keep)
    else:
        then = []
        for t in ends:
            draft.row('talks', t).update(nextTalk=[moved[0]], option=[])
            author._onward(draft, t, moved[0])
        for o in loose:
            draft.row('options', o)['talkId'] = [moved[0]]
    for t, following in zip(moved, [*[[x] for x in moved[1:]], then]):
        if following is None:
            continue
        if family[t]:  # the branches go on to the line behind the question
            meet = on[t][0]
            for x in [*family[t]]:
                new = {f: led(doc['talks'][str(x)].get(f), {meet: following}) for f in ('nextTalk', 'nextTalk2')}
                if any(v is not None for v in new.values()):
                    draft.row('talks', x).update({f: v for f, v in new.items() if v is not None})
                    author._close(draft, [x])
            for o in [o for x in [t, *family[t]] for o in choices(doc['talks'][str(x)])]:
                for f in ('talkId', 'talkId2'):
                    new = led((doc['options'].get(str(o)) or {}).get(f), {meet: following})
                    if new is not None:
                        draft.row('options', o)[f] = new
            for f in doc['branchFolders'].values():
                if f.get('parentTalkId') in (t, *family[t]) and (f.get('continuation') or {}).get('talkId') == meet:
                    f['continuation'] = {'kind': 'talk', 'talkId': following[0]} if following else {'kind': 'end'}
        else:
            mine = draft.row('talks', t)
            mine['nextTalk'], mine['option'] = list(following), []
            author._onward(draft, t, next(iter(following), 0))
    for f in doc['branchFolders'].values():
        f['talkIds'] = [t for t in ids(f.get('talkIds')) if t not in moved] if any(t in moved for t in ids(f.get('talkIds'))) else f.get('talkIds') or []
    whole = [x for t in moved for x in [t, *[c for c in chain if c in family[t]]]]
    draft.order = [t for t in draft.order if t not in whole]
    _place(draft, whole, spot if spot is not None else ends[-1] if ends else chain[-1], spot is None or behind)
    if opening:
        _open(draft, spot, moved, moved[0])
    author._close(draft, [*moved, *touched])
    return moved


def _stretch(author, doc, move):
    """(the lines somebody wants moved, in the order in which they will stand; the event they are in): a list of them, or
    {"from": the first, "to": the last} with everything that is read in between."""
    if isinstance(move, dict):
        first, last = [author._line(doc, v) if v not in NOTHING else None for v in (next((move[k] for k in keys if k in move), None) for keys in (('from', 'first', 'start'), ('to', 'last', 'end')))]
        if first is None:
            raise AgentError('move 写要移动的对话编号，如 [1234567005, 1234567006]；连续的一段写 {"from": 首句编号, "to": 末句编号}。')
        chain = author._read_in_order(doc, beginnings(author, doc, home(doc, first), first))
        if last is not None and (last not in chain or chain.index(last) < chain.index(first)):
            raise AgentError(f'{_named(doc, last)}不在{_named(doc, first)}之后，move 的 from 与 to 应为同一事件中先后两句。')
        move = [t for t in chain[chain.index(first):(chain.index(last) if last is not None else chain.index(first)) + 1] if spoken(doc['talks'][str(t)])]
    lines = list(dict.fromkeys(author._line(doc, t) for t in listed(move)))
    if not lines:
        raise AgentError('move 写要移动的对话编号，按移动后的先后排列，如 [1234567005, 1234567006]。')
    homes = list(dict.fromkeys(home(doc, t) for t in lines))
    if len(homes) > 1:
        raise AgentError(f'要移动的句子分属{SEVERAL(_where(doc, e) for e in homes)}，请每个事件各调用一次。')
    return lines, homes[0]


def _regions(author, draft, lines):
    """[(lines that can only go together, the first of them, the line behind them or 0)]: a question takes its branches along, and
    what lies between the two sides of a condition stays between them."""
    doc, left, out = draft.doc, list(lines), []
    following = lambda t: [x for x in author._following(doc, t) if str(x) in doc['talks']]

    def behind(mine):
        return list(dict.fromkeys(x for t in author._walk(doc, [mine[0]]) if t in mine for x in following(t) if x not in mine))
    while left:
        mine, first = [], left[0]
        came = [doc['talks'][str(i)] for k, i, _ in arrivals(doc).get(first, ()) if k == 'talks' and doc['talks'][str(i)].get('check')]
        beside, todo = {x for r in came for f in ('nextTalk', 'nextTalk2') for x in through(doc, r.get(f)) if x != first}, [first]  # where those go on who do not get these lines
        while todo:
            t = todo.pop()
            inner = () if not choices(doc['talks'][str(t)]) else _inside(author, doc, t, meet) if (meet := _meeting(author, draft, t)) else author._walk(doc, following(t))
            mine += [x for x in (t, *inner) if x not in mine]
            left, ways = [x for x in left if x not in mine], behind(mine)
            end = lambda x: not spoken(doc['talks'][str(x)]) and not doc['talks'][str(x)].get('check') and not following(x) and all(k == 'talks' and i in mine and all(y in mine or y == x for y in following(i)) for k, i, _ in arrivals(doc).get(x, ()))
            todo = left[:1] if left and left[0] in ways and left[0] not in beside else [x for x in ways if end(x)][:1]  # a line without words that is only the end of these
        last = [t for t in mine if len(ways) > 1 and _forks(draft, t) and any(x in ways for x in following(t))]
        if len(last) == 1 and not choices(doc['talks'][str(last[0])]):  # it judges what comes behind it: that stays where it is
            judge = node(author, draft, last[0] // 1000)
            _hand_on(draft, last[0], judge)
            draft.row('talks', last[0])['nextTalk'] = [judge]
            ways = behind(mine)
        if len(ways) > 1:
            raise AgentError(f'这一段之后按条件或选项分别接到{SEVERAL(_named(doc, x) for x in ways[:3])}，单独移走后走向会断开。请把其中只属于这一段的句子一并写进 move。')
        out.append((mine, first, next(iter(ways), 0)))
    return out


def _gate(doc, mine, first):
    """The condition under which alone this stretch is played, as rows; and the line that judges it."""
    came = [(k, i, f) for k, i, f in arrivals(doc).get(first, []) if not (k == 'talks' and i in mine)]
    if not came or any(k != 'talks' or f != came[0][2] for k, _, f in came):
        return [], []
    from studio_logic import opposite as other
    rows = [doc['talks'][str(i)] for _, i, _ in came]
    if rows[0].get('check') and all(r.get('check') == rows[0]['check'] for r in rows) and ids(rows[0].get('nextTalk')) != ids(rows[0].get('nextTalk2')):
        check = rows[0]['check'] if came[0][2] == 'nextTalk' else [x] if len(rows[0]['check']) == 1 and (x := other(rows[0]['check'][0])) else None
        return check, [i for _, i, _ in came]
    pair = ids(rows[0].get(came[0][2]))
    return ([[1, 99, pair.index(first) + 1]], []) if len(pair) > 1 and len(set(pair)) > 1 else ([], [])


def _beside_of(doc, regions):
    """Lines that are the other side of a condition: they follow on the first side without being reached from it."""
    return {x for _, first, _ in regions for k, i, f in arrivals(doc).get(first, ()) if k == 'talks' and f == 'nextTalk' and doc['talks'][str(i)].get('check') for x in through(doc, doc['talks'][str(i)].get('nextTalk2'))}


def _transfer(author, draft, source, target, lines, spot, behind, opening, was, notes, one=False):
    """A stretch of lines goes to another place, in the same event or in another one, with everything on it: movements, options with
    their branches, effects, sounds, conditions. The gap closes behind it, and whoever waits for one of these lines still does."""
    import scoring
    import studio_plot
    doc, pid = draft.doc, draft.id
    if source is None or target is None:
        raise AgentError('事件外对话与事件之间不能移动句子。请在目标处用 add_lines 的 lines 新写。')
    away, native = source != target, author.store.catalog_rows('EvtCfg')
    if away and (str(source) in native or not author._own(doc, 'events', source)):
        raise AgentError(f'{_where(doc, source)}是原版事件，原版的其他剧情引用着其中的对话，不能把句子移走。可先用 create_events 的 copy_of 另建一份。')
    regions = _regions(author, draft, lines)
    if one and any(on != nxt[1] for (_, _, on), nxt in zip(regions, regions[1:]) if nxt[1] not in _beside_of(doc, regions)):
        raise AgentError(f'从{_named(doc, lines[0])}到{_named(doc, lines[-1])}跨过了选项的不同分支。请从提问的一句开始（各分支随之移动），或把要移动的句子逐句列在 move 中。')
    moved = [t for mine, _, _ in regions for t in mine]
    taken, offered = set(moved), [o for t in moved for o in choices(doc['talks'][str(t)])]
    start = beginnings(author, doc, source, lines[0])
    chain = author._read_in_order(doc, start)
    if spot in taken:
        raise AgentError(f'移动的位置 {_named(doc, spot)} 就在要移动的对话之中。请另写一句作为位置。')
    if away and all(t in taken for t in chain if spoken(doc['talks'][str(t)])):
        raise AgentError(f'这些是{_where(doc, source)}的全部对话。把整个事件接到另一事件末尾，用 update_event 写 event={target}、merge={source}。')
    old, follows = {**was, **follow(author, doc, start)}, scoring.graph(doc['talks'], doc['options'], chain)
    begin = author._starts(pid, doc, chain, follows)
    heard = scoring.spread(chain, follows, begin)
    gates_ = [_gate(doc, mine, first) for mine, first, _ in regions]
    waits = [*_waiting(author, draft, 3, taken), *_waiting(author, draft, 2, offered)]
    if away:
        rows = lambda table, i: author.store.editing_rows(author.store.project(pid), table).get(str(i)) or {}
        waits += [studio_plot.called(author, doc, t, i, rows(t, i)) for t, i in studio_plot._waiting_beside(author, draft, lambda c: any(v in (offered if c[0] == 2 else taken) for v in c[2]) and c[0] != 1)]
    mine_ = f'“{(doc["events"].get(str(source)) or {}).get("title") or source}”的“'
    inside = {('options', o) for o in offered}
    leads = arrivals(doc)
    # ── out of the old place ──
    after = {t: on for mine, _, on in regions for t in mine}

    def onward(t):
        while t in after:
            t = after[t]
        return t
    alone = {t for _, _, on in regions for t in [onward(on)] if t and all((k, i) in {('talks', x) for x in taken} | inside for k, i, _ in leads.get(t, ()))}
    touched = steer(draft, {t: [x] if (x := onward(on)) else [] for mine, _, on in regions for t in mine}, taken | inside)
    for (check, judges), (_, _, on) in zip(gates_, regions):
        for j in judges:
            line = draft.row('talks', j)
            if through(doc, line.get('nextTalk')) == through(doc, line.get('nextTalk2')) or not ids(line.get('nextTalk')) and not onward(on):  # nothing is left to be judged
                line.update(check=[], nextTalk2=[])
                line['nextTalk'] = [x for x in [onward(on)] if x]
    for f in doc['branchFolders'].values():
        if f.get('parentTalkId') not in taken and any(t in taken for t in ids(f.get('talkIds'))):
            f['talkIds'] = [t for t in ids(f['talkIds']) if t not in taken]
    _open_ends(author, draft, [t for t in touched if t not in taken])
    author._close(draft, [t for t in touched if str(t) in doc['talks']])
    # ── into the new one ──
    there = author._chain(doc, target)
    if spot is not None and behind:
        row = doc['talks'][str(spot)]
        if _forks(draft, spot):
            then = node(author, draft, target)
            _hand_on(draft, spot, then)
        else:
            then = next(iter(ids(row.get('nextTalk'))), 0)
        draft.row('talks', spot).update(nextTalk=[lines[0]], option=[])
        author._onward(draft, spot, lines[0])
    elif spot is not None:
        then = spot
        steer(draft, {spot: [lines[0]]}, taken | inside)
    else:
        then, (ends, loose, _) = 0, _ends(author, draft, there)
        for t in [t for t in ends if t not in taken]:
            draft.row('talks', t).update(nextTalk=[lines[0]], option=[])
            author._onward(draft, t, lines[0])
        for o in loose:
            draft.row('options', o)['talkId'] = [lines[0]]
        if not there:
            draft.row('events', target)['talkId'] = [lines[0]]
    for (mine, _, on), following in zip(regions, [*[r[1] for r in regions[1:]], then]):
        to, ways = [following] if following else [], [('talks', t, f) for t in mine for f in ('nextTalk', 'nextTalk2')] + [('options', o, f) for t in mine for o in choices(doc['talks'][str(t)]) for f in ('talkId', 'talkId2')]
        for key, ident, f in ways:
            row = doc[key].get(str(ident)) or {}
            new = led(row.get(f), {on: to}) if on else None
            if new is not None:
                draft.row(key, ident)[f] = new
            elif not on and following and not ids(row.get(f)) and (key == 'options' and f == 'talkId' and not row.get('nextEvtId') and not row.get('miniGame') or key == 'talks' and f == 'nextTalk' and not choices(row) and not row.get('miniGame')):
                draft.row(key, ident).update({f: list(to), **({'option': []} if key == 'talks' else {})})
        for f in doc['branchFolders'].values():
            way = f.get('continuation') or {}
            if f.get('parentTalkId') in mine and (way.get('talkId') == on if on else way.get('kind') == 'end'):
                f['continuation'] = {'kind': 'talk', 'talkId': following} if following else {'kind': 'end'}
        _open_ends(author, draft, mine)
        author._close(draft, mine)
    whole_ = [t for mine, _, _ in regions for t in chain if t in mine]
    draft.order = [t for t in draft.order if t not in taken]
    _place(draft, whole_, spot if spot is not None else there[-1] if there else 0, spot is None or behind)
    # ── numbers of the new event ──
    number_ = lambda t: t
    if away:
        lines_, options_ = [t for t in whole_ if author._own(doc, 'talks', t)], [o for o in dict.fromkeys(offered) if str(o) in doc['options']]
        moves_ = {'TalkCfg': dict(zip(map(str, lines_), author._free(doc, 'talks', target, len(lines_)))), 'OptionCfg': dict(zip(map(str, options_), author._free(doc, 'options', target, len(options_)))) if options_ else {}}
        _apart(draft, taken, begin)
        studio_plot.renumber(author, draft, moves_)
        number_ = lambda t: moves_['TalkCfg'].get(str(t), t)
        own = [c for c in doc['events'][str(target)].get('condition') or [] if studio_plot.asked(c) and studio_plot.asked(c)[0] != 1 and set(studio_plot.asked(c)[2]) & {*moves_['TalkCfg'].values(), *moves_['OptionCfg'].values()}]
        if own:  # it would wait for itself
            row = draft.row('events', target)
            row['condition'] = [c for c in row['condition'] if c not in own] or [[3, 1, source]]
            notes.append(f'{_where(doc, target)}原来要求“{SEVERAL(author._saying(draft, own))}”，这些内容现在就在该事件中，要求已去掉' + ('，改为在' + _where(doc, source) + '之后。' if row['condition'] == [[3, 1, source]] else '。'))
    order = [number_(t) for t in whole_]
    for (check, _), (mine, first, _) in zip(gates_, regions):
        at, seen_ = number_(first), set()
        if check is None:
            notes.append(fault(f'{_named(doc, at)}原来只在条件不成立时出现，移动后总会出现。仍需限制时给它写 condition。'))
        while check and at in map(number_, mine) and at not in seen_:
            seen_.add(at)
            on = _meeting(author, draft, at) if choices(doc['talks'][str(at)]) else next(iter(ids(doc['talks'][str(at)].get('nextTalk'))), None)
            draft.gates.append((clone(check), at, on))
            at = on
    now_first = number_(lines[0])
    if draft.gates:
        gates(author, draft)
    elif opening and spot is not None:  # the picture is there from the start
        _open(draft, spot, order, now_first)
    # ── what is to be seen ──
    seen_was = {**old, **{number_(t): old[t] for t in taken if t in old}}
    also = [f'{w}仍等着同一句，编号已随之更新。' for w in waits if away and not w.startswith(mine_)]
    if not away:
        also += mend(author, draft, target, seen_was, whole=alone, line=now_first)
    else:
        for t in taken:
            seen_was.pop(t, None)
        behind_ = {x for x in through(doc, [then])} if then else set()
        next_ = {t for t in behind_ if spoken(doc['talks'].get(str(t))) and t in old}
        left, base = follow(author, doc, beginnings(author, doc, source, chain[0])), old[lines[0]][0]
        cut = lambda a, b: a.bg != b.bg or a.cg != b.cg or a.dark != b.dark or bool(a.call) != bool(b.call) or set(a.tint) != set(b.tint)
        whole = {t for t in alone if t in left and t in old and cut(left[t][1], old[t][1])}  # the scene had changed on the way
        for t in alone - whole:  # faces somebody made on lines that are gone go with them
            for p, r in old[t][1].people.items() if t in old else ():
                r['face'] = base.people[p]['face'] if p in base.people and not any(a[0] == p and a[1] == 3000 for a in acts(doc['talks'][str(t)])) else r['face']
        also += mend(author, draft, source, {t: v for t, v in seen_was.items() if t in old}, whole=whole, line=next(iter(alone), None))
        _seated(draft, order, seen_was, was[spot][1 if behind or opening else 0] if spot is not None and spot in was else was[there[-1]][1] if there and there[-1] in was else Scene())
        also += mend(author, draft, target, seen_was, whole=next_, line=now_first)
        now = follow(author, doc, beginnings(author, doc, target, now_first))
        for t in next_:  # a face from one of the branches is not taken along either
            row, before = doc['talks'][str(t)], [now[x][1] for x in now if t in through(doc, author._following(doc, x))]
            other = [p for p, r in seen_was[t][1].people.items() if any(p in s.people and s.people[p]['face'] != r['face'] for s in before) and not any(a[0] == p and a[1] in (3000, *EXIT) for a in acts(row))]
            if other and (acts(row) or all(p in s.people for s in before for p in ids(row.get('roleIds')) if p >= 0)):
                draft.row('talks', t)['roles'] = [*acts(row), *[[p, 3000, seen_was[t][1].people[p]['face']] for p in other]]
        _heard_on(author, draft, source, {t: heard.get(t) for t in alone})
    if opening and spot is not None:
        _in_range(draft, spot, order, False)
    elif spot is not None and behind:
        _in_range(draft, spot, order)
    now = follow(author, doc, beginnings(author, doc, target, now_first)).get(now_first)
    before = seen_was.get(now_first)
    if now and before and now[1].bg != before[1].bg:
        name = author.names(pid, doc)[0]
        notes.append(f'移来的句子现在的背景是“{name("BgCfg", now[1].bg) if now[1].bg else "无"}”，原来是“{name("BgCfg", before[1].bg) if before[1].bg else "无"}”。要保留原来的场景时，在{_named(doc, now_first)}写 background 与 cast，并在之后的一句写 background="恢复"。')
    stay = [t for t in author._chain(doc, source) if any(studio_plot.asked(c) and set(studio_plot.asked(c)[2]) & set(order) for o in [doc['talks'][str(t)], *[doc['options'].get(str(o)) or {} for o in choices(doc['talks'][str(t)])]] for f in ('check', 'precondition') for c in o.get(f) or [])] if away else []
    if stay:
        notes.append(fault(f'{_where(doc, source)}中{SEVERAL(_named(doc, t) for t in stay[:3])}的条件仍要求已移到{_where(doc, target)}的句子或选项。请核对是否仍然成立。'))
    return _answer(author, draft, target, {'eventId': target, **({'from': source} if away else {}), 'lineIds': order}, order, notes, also)


def _apart(draft, taken, begin):
    """Music over lines of which some go elsewhere: a piece that begins on one of them goes along, any other stays where it was."""
    for group in list((draft.doc.get('audioCues') or {}).get('bgm') or []):
        inside = [t for t in ids(group.get('talkIds')) if t in taken]
        if inside and len(inside) < len(ids(group.get('talkIds'))):
            now = draft.cues()['bgm']
            mine = next(g for g in now if g.get('id') == group.get('id'))
            mine['talkIds'] = [t for t in ids(mine['talkIds']) if t not in taken]
            if any(t in begin for t in inside):
                now.append({**clone(group), 'id': 'ai-' + uuid.uuid4().hex[:16], 'talkIds': inside})


def _seated(draft, lines, was, base):
    """Lines that came from another scene: whoever is here already keeps their place, and the others take one that is free. Where the two
    sides are the other way round here, they are so for everybody."""
    doc, here = draft.doc, {p: r for p, r in base.people.items() if r['side'] and p not in base.leaving}
    new = next((n for n, t in enumerate(lines) if (doc['talks'][str(t)].get('bg') or 0) not in (0, -2, base.bg)), len(lines))  # from another picture on nobody is here
    came = [(t, *was[t]) for t in lines[:new] if t in was]
    turned = any(p in here and {r['side'], here[p]['side']} == {1, 2} for _, _, scene in came[:1] for p, r in scene.people.items())
    places = {}

    def place(p, side):
        if p in here:
            return here[p]['side']
        if (p, side) not in places:
            want = {1: 2, 2: 1}.get(side, side) if turned else side
            taken = {r['side'] for r in here.values()} | {v for (q, _), v in places.items() if q != p}
            places[p, side] = want if want not in taken else next((x for x in (2, 1, 3) if x not in taken), want)
        return places[p, side]
    for t, before, scene in came:
        for r_ in (before, scene):
            for p, r in r_.people.items():
                if r['side'] and not r['phone']:
                    side = place(p, r['side'])
                    r.update({'side': side, 'flip': (here[p]['flip'] if p in here else side == 1)} if side != r['side'] else {})
        row = doc['talks'][str(t)]
        if any(a[1] in ENTRY and len(a) > 3 and place(a[0], a[3]) != a[3] for a in acts(row)):
            out = []
            for a in acts(row):
                if a[1] in ENTRY and len(a) > 3 and place(a[0], a[3]) != a[3]:
                    side = place(a[0], a[3])
                    out += [[*a[:3], side, *a[4:]], *([[a[0], 3007, 0]] if side == 1 else [])]
                elif not (a[1] == 3007 and any(b[0] == a[0] and b[1] in ENTRY and len(b) > 3 and place(b[0], b[3]) != b[3] for b in acts(row))):
                    out.append(a)
            draft.row('talks', t)['roles'] = out


def _heard_on(author, draft, event, lines):
    """The music that ran on to these lines from the ones that are gone begins on them."""
    doc, covered = draft.doc, {t for g in (draft.doc.get('audioCues') or {}).get('bgm') or [] for t in ids(g.get('talkIds'))}
    import scoring
    chain = author._chain(doc, event)
    follows = scoring.graph(doc['talks'], doc['options'], chain)
    now = scoring.spread(chain, follows, author._starts(draft.id, doc, chain, follows))
    for t, piece in lines.items():
        if piece and str(t) in doc['talks'] and t not in covered and now.get(t) != piece and not doc['talks'][str(t)].get('audio'):
            draft.row('talks', t)['audio'] = piece


def _inside(author, doc, line, meet):
    """The lines in the branches of a question, up to where they meet."""
    out, todo = set(), [t for o in choices(doc['talks'][str(line)]) for f in ('talkId', 'talkId2') for t in ids((doc['options'].get(str(o)) or {}).get(f))]
    while todo:
        t = todo.pop()
        if t in out or t in (meet, line) or str(t) not in doc['talks']:
            continue
        out.add(t)
        todo += author._following(doc, t)
    return out


def _aftermath(author, draft, owner, was, order, moved):
    """What new lines have left behind for the old ones: another picture, a black screen, a call that goes on."""
    doc, now, out = draft.doc, follow(author, draft.doc, beginnings(author, draft.doc, owner, order[0])), []
    name = author.names(draft.id, doc)[0]
    family = {x for t in order if moved and choices(doc['talks'][str(t)]) for x in _inside(author, doc, t, _meeting(author, draft, t))}
    behind = next((t for t in author._read_in_order(doc, beginnings(author, doc, owner, order[0])) if t not in order and t not in family and t in was and t in now and (moved and was[t][1].bg != now[t][1].bg or any(t in author._following(doc, x) for x in order))), None)
    if behind is None or not spoken(doc['talks'][str(behind)]):
        return out
    old, new = was[behind][1], now[behind][1]
    if old.bg != new.bg and old.bg:
        out.append(f'之后的{_named(doc, behind)}现在的背景是“{name("BgCfg", new.bg) if new.bg else "无"}”，原来是“{name("BgCfg", old.bg)}”。要回到原来的场面，' + ('在那一句写 background 与 cast。' if moved else '在新写的最后一句写 background="恢复"，背景与站位会一起恢复。'))
    over_new, over_old = over(author, doc, draft.id, new, name), over(author, doc, draft.id, old, name)
    if over_new != over_old and old.bg == new.bg:
        out.append(f'之后的{_named(doc, behind)}' + (f'仍带有屏幕效果：{SEVERAL(over_new)}。' if over_new else '不再有原来的屏幕效果。') + '需要恢复时写 screen（清除背景效果、睁眼、挂电话）或 cg="end"。')
    return out


def _answer(author, draft, owner, summary, lines, notes=(), also=(), room=6, tables=None):
    """Save, and show the lines as they are now, with whoever is to be seen on them."""
    doc, pid = draft.doc, draft.id
    settle(author, draft)
    start = beginnings(author, doc, owner, lines[0] if lines else None)
    chain, now = author._read_in_order(doc, start), follow(author, doc, start)
    name = author.names(pid, doc)[0]
    show, shown = reader(author, pid, doc, chain, name), []
    for t in lines[:room]:
        behind = chain[chain.index(t) + 1:][:1] if t in chain else []
        line = show(t, next(iter(behind), None))
        shown.append({**line, **({k: v for k, v in seen(author, doc, pid, now[t][1], name).items() if k not in line} if t in now and spoken(doc['talks'][str(t)]) else {})})
    result = author._save(draft, {**summary, **({'now': shown} if shown else {}), **({'nowNote': f'只列出前 {room} 句。'} if len(lines) > room else {}), **({'also': list(dict.fromkeys(also))} if also else {})}, tables)
    return author._noted(list(dict.fromkeys(notes)), result) if notes else result


# ── one line ──
def edit(author, mod, talk_id, expect=None, **given):
    """Words, speaker, movements, picture, sound, effect, condition and way on of one line. Only what is given changes."""
    draft = author._draft(mod)
    doc = draft.doc
    author._readable(doc, 'talks')
    if is_number(talk_id) and str(int(talk_id)) not in doc['talks'] and str(int(talk_id)) in doc['options']:
        return _edit_option(author, mod, draft, int(talk_id), expect, given)
    tid = author._line(doc, talk_id)
    row, names, pid = draft.row('talks', tid), author.names(draft.id, doc), draft.id
    text, seen_text = str(row.get('content') or ''), given.pop('seen', None)
    if 'text' in given and seen_text is not None and seen_text != text and not (expect and str(expect).strip() == text.strip()):
        raise AgentError(f'对话 {tid} 在读取之后已由作者改为“{text[:200]}”，没有写入。请以现在的文字为准，确有必要时先用 get_event 重新读取，再修改。', code='changed')
    if expect and str(expect).strip()[:20] not in text:
        raise AgentError(f'对话 {tid} 现在的文字是“{text[:60]}”，与 expect 不符。编号可能已变化，请重新读取事件。', code='changed')
    for old, new in (('display_name', 'displayName'), ('highlight', 'highlights')):
        if old in given:
            given.setdefault(new, given.pop(old))
    owner, replaced, notes, also, tables = owner_of(doc, tid), [], [], [], None
    start = beginnings(author, doc, owner, tid)
    was = follow(author, doc, start)
    base = was.get(tid, (Scene(), Scene()))[0]
    if given.get('gender') not in (*NOTHING, '不限') and 'gender' in given:
        tid, row = _for_one(author, draft, tid, given.pop('gender'), notes)
    given.pop('gender', None)
    if 'text' in given:
        if not str(given['text'] or '').strip():
            raise AgentError('没有文字的句子会被游戏跳过，写在上面的演出与选项都不会出现。不要这一句时用 delete_lines。')
        whole = _pieced(text, expect, given['text'])
        row['content'] = whole or str(given['text'])
        if whole:
            notes.append(f'expect 只是这句的一段，已只改这一段，其余文字保留。现在全句为“{whole}”。')
        elif shortened(text, row['content'], 24):
            notes.append(fault(f'原文有一部分没有保留。确实要缩短时不必理会，否则请补全后再写一次。原文：{text}'))
    if 'speaker' in given:
        _give(author, draft, tid, given, base, was, replaced, notes, also)
    if 'displayName' in given:
        row['roleName'] = None if given['displayName'] in NOTHING else str(given['displayName'])
        if row['roleName'] and not [p for p in ids(row.get('roleIds')) if p >= 0]:
            raise AgentError(f'旁白没有名称框，“{row["roleName"]}”不会显示。请把 speaker 写成一位人物，再用 displayName 改显示的名称。')
    elsewhere = _picture(author, draft, tid, given, owner, replaced, notes)
    left = {a[0] for a in acts(row) if a[1] in EXIT}
    away = _staging(author, draft, tid, given, base, was, replaced, notes) if {'background', 'enter', 'expression', 'exit', 'actions', 'cast', 'expressions', 'outfit', 'paper'} & set(given) else ()
    if 'highlights' in given:
        row['highlights'] = [] if given['highlights'] in (*NOTHING, []) else [author._speaker(doc, p) for p in listed(given['highlights'])]
    _choice(author, draft, tid, given, notes)
    if 'effect' in given:
        old = [e for e in row.get('effect') or [] if not _logic().sound(e)]
        kept = [e for e in row.get('effect') or [] if _logic().sound(e)]
        new = author._checked('effect', [] if given['effect'] in NOTHING else given['effect'], names, 'effect ')
        row['effect'] = [*new, *kept]
        lost = [e for e in old if e not in new]
        if lost:
            replaced.append(f'原有效果“{SEVERAL(_logic().say("effect", e, names[0]) for e in lost)}”已去掉。要一并保留时写 effect={json.dumps([*lost, *new], ensure_ascii=False)}。')
    _onward(author, draft, tid, given, names, notes)
    if 'sound' in given:
        values = [v for v in listed(given['sound']) if v not in NOTHING]
        if values:
            sounds = author._sounds(pid)
            draft.cues()['sfx'][str(tid)] = [{'audioId': author._audio(sounds, v, 'sound'), 'volume': 1} for v in values]
        else:
            draft.cues()['sfx'].pop(str(tid), None)
            if (row.get('audio') or 0) > 0 and (author._rows(pid, 'AudioCfg').get(str(row['audio'])) or {}).get('type', 1) == 2:
                row['audio'] = 0
    if 'music' in given:
        also += _music(author, draft, owner, tid, given['music'])
    author._close(draft, [tid])
    if 'condition' in given:
        if not _only_if(author, draft, tid, terms(author, {'condition': given['condition']}, names, _named(doc, tid))) and given['condition'] in (*NOTHING, []) and row.get('check') and 'check' not in given:
            notes.append('这句没有出现条件。它带有的 check 在说完之后判断接到哪句，改写或去掉用 check。')
        carried = [w for w, on in (('背景', row.get('bg')), ('登场', any(a[1] in ENTRY for a in acts(row))), ('屏幕效果', row.get('screenEffect'))) if on] if given['condition'] not in (*NOTHING, []) else []
        if carried:
            notes.append(fault(f'条件不成立时，这句上的{SEVERAL(carried)}也不会出现，之后的对话会缺少它们。请把{SEVERAL(carried)}写在之前总会出现的一句上' + ('；这是第一句，可先用 add_lines 写 after=0 加一句开头。' if tid in start else '。')))
    if set(given) - {'condition'}:
        gone = {a[0] for a in acts(row) if a[1] in EXIT} - left  # sent off here: they come back to speak or act, not because the narrator goes on about them
        also += mend(author, draft, owner, was, line=tid, but={*((t, p) for p in away for t in (0, tid)), *((0, p) for p in gone)})
    lines = [tid, *elsewhere]
    now = follow(author, doc, beginnings(author, doc, owner, tid)).get(tid)
    if now and 'background' in given and set(was.get(tid, (Scene(), Scene()))[1].people) - set(now[1].people):
        lost = [p for p in was[tid][1].people if p not in now[1].people]
        lost = SEVERAL(author._person_name(doc, p) for p in lost)
        also.insert(0, f'“黑屏”只在转场时黑一下，随后仍显示原来的背景，{lost}随之退场。要让画面一直全黑，改写 background="无"、screen="闭眼"，亮回来的一句写 screen="睁眼"，人物不会退场。' if row.get('bg') == -1 else f'换背景后{lost}退场。仍在场的人在这句写 cast。')
    result = _answer(author, draft, owner, {'lineId': tid, **({'replaced': replaced} if replaced else {})}, lines, notes, also)
    return result


def _logic():
    from studio_logic import logic
    return logic()


def _pieced(text, part, new):
    """The whole line with one piece of it changed. Whoever names a piece of a line as what stands there now, and writes that piece anew,
    means the piece: taken for the whole line, the rest would be gone. None when the new words are the whole line."""
    import difflib
    part, new = str(part or '').strip(), str(new or '').strip()
    if not part or not new or part == text.strip() or part not in text or not .5 <= len(new) / len(part) <= 2:
        return None
    rest, match = text.replace(part, '', 1).strip(), lambda a: difflib.SequenceMatcher(None, a, new, autojunk=False)
    held = match(rest).find_longest_match(0, len(rest), 0, len(new)).size  # the rest is there as well: it is the whole line
    return text.replace(part, new, 1) if match(part).ratio() >= .5 and held < max(3, .6 * len(rest)) else None


def _edit_option(author, mod, draft, option, expect, given):
    """The words of a choice, changed the same way as a line."""
    doc = draft.doc
    asker = next((int(k) for k, r in doc['talks'].items() if option in choices(r)), None)
    if not asker:
        raise AgentError(f'选项 {option} 不在任何一句对话之后。')
    text = str(doc['options'][str(option)].get('content') or '')
    if expect and str(expect).strip()[:20] not in text:
        raise AgentError(f'选项 {option} 现在的文字是“{text[:60]}”，与 expect 不符。', code='changed')
    given = {**given, **({'text': whole} if (whole := _pieced(text, expect, given.get('text'))) else {})}
    known = {'text': 'text', 'effect': 'effect', 'check': 'check', 'condition': 'condition', 'next': 'goto', 'next_if_failed': 'goto_if_failed'}
    wrong = [k for k in given if k not in known and k != 'seen']
    if wrong:
        raise AgentError(f'{option} 是{_named(doc, asker)}之后的选项，没有 {SEVERAL(wrong)}。选项可改：{SEVERAL(known)}；演出写在选项之后的对话上。')
    return options(author, mod, asker, [{'id': option, **{known[k]: v for k, v in given.items() if k in known}}])


def _give(author, draft, tid, given, base, was, replaced, notes, also):
    """Somebody else says it: face, bubble and movements are theirs now, and whoever only came in to say it comes in when they are needed."""
    doc, row = draft.doc, draft.row('talks', tid)
    old, (new, shown) = [p for p in ids(row.get('roleIds')) if p >= 0], author._says(doc, given['speaker'])
    if new == (ids(row.get('roleIds')) or [-1]) and not shown:
        return
    row['roleIds'] = new
    if shown and 'displayName' not in given:
        given['displayName'] = shown
    elif row.get('roleName') and 'displayName' not in given:
        replaced.append(f'显示名称“{row["roleName"]}”属于原来的说话人，已去掉。')
        row['roleName'] = None
    if not row.get('roleName') and 'displayName' not in given:
        row['roleName'] = usual_name(doc, tid // 1000, new, tid) or None
    now = [p for p in new if p >= 0]
    if len(old) != 1 or not now or old[0] in now:
        return
    who, him = now[0], old[0]
    name, stay, mine, moved = lambda p: author._person_name(doc, p), [], [], []
    came = any(a[0] == him and a[1] in ENTRY for a in acts(row)) and him not in base.people
    taken = {a[1] for a in acts(row) if a[0] == who}
    for a in acts(row):
        if a[0] != him or a[1] == 5001:
            stay.append(a)
        elif a[1] in (*ENTRY, *EXIT, *BRINGS):
            if not came:
                stay.append(a)
            elif a[1] in ENTRY:
                moved.append(a)
        elif a[1] == 3000:
            has, certain = author._faces(doc, who)
            if certain and int(a[2]) not in has:
                notes.append(f'{name(who)}没有“{author._faces(doc, him)[0].get(int(a[2])) or int(a[2])}”这个表情，本句没有设置表情。可用：{SEVERAL(has[n] for n in sorted(has))}。')
            elif 3000 not in taken:
                mine.append([who, *a[1:]])
        else:
            mine.append([who, *a[1:]])
    if mine:
        also.append(f'{SEVERAL(movement(author, doc, draft.id, a).split(" ", 1)[1] for a in mine)}改由{name(who)}做出。')
    needed = came and next((t for t in author._walk(doc, author._following(doc, tid)) if him in _whom(doc['talks'][str(t)])), None)
    if who not in base.people and moved and not needed and not any(a[0] == who and a[1] in ENTRY for a in stay) and 'enter' not in given:  # nobody comes back to that place
        side = moved[0][3] if len(moved[0]) > 3 else 3
        stay = [[who, *moved[0][1:]], *([[who, 3007, 0]] if side == 1 else []), *stay]
    elif needed and who not in base.people and 'enter' not in given and not any(a[0] == who and a[1] in ENTRY for a in stay):
        taken = {*[r['side'] for p, r in base.people.items() if p not in base.leaving], *[a[3] for a in [*stay, *moved] if a[1] in ENTRY and len(a) > 3]}
        side = next((x for x in (2, 3, 1) if x not in taken), 3)
        stay = [[who, 1002, 1, side, 0], *([[who, 3007, 0]] if side == 1 else []), *stay]
    row['roles'] = [*stay, *mine]
    if came:
        also.append(f'{name(him)}原来在这句登场，现在不再登场。' if not needed else f'{name(him)}不在这句登场，到需要时再登场。')


def _picture(author, draft, tid, given, owner, replaced, notes):
    """The one effect a line can have on the screen. A second one goes to the next line where that is free, so that neither gets lost."""
    doc, row = draft.doc, draft.row('talks', tid)
    if not {'cg', 'screen'} & set(given):
        return []
    was, here, more = list(row.get('screenEffect') or []), None, None
    cg = author._cg(doc, given['cg']) if 'cg' in given else None
    screen = ([] if given['screen'] in NOTHING else author._screen(doc, draft.id, given['screen'])) if 'screen' in given else None
    if screen and screen[0] == 4007 and len(screen) < 3 or screen and screen[0] == 4007:
        screen = _ring(author, draft, tid, screen, owner, notes)
    if cg and screen:
        here, more = cg, screen
    elif screen and was and int(was[0]) in STAYS and int(screen[0]) != int(was[0]) and int(screen[0]) not in STAYS:
        here, more = was, screen
    else:
        here = screen if screen is not None and (screen or not cg) else cg
        if cg == [] and screen is None and was and int(was[0]) not in (4015, 4016, 4017, 4019):
            here = was  # “no CG” leaves the other effects alone
    label = lambda e: SHOW.get(int(e[0]), str(e)) if not (int(e[0]) == 4011 and e[1:2] == [0]) else '睁眼'
    if more:
        on = ids(row.get('nextTalk'))
        nxt = doc['talks'].get(str(on[0])) if len(on) == 1 and not choices(row) and not row.get('check') else None
        if not nxt or not spoken(nxt) or nxt.get('screenEffect'):
            raise AgentError(f'一句只能有一个屏幕效果。“{label(here)}”与“{label(more)}”请分别写在两句上' + (f'；下一句{_named(doc, on[0])}已有“{label(nxt["screenEffect"])}”' if nxt and nxt.get('screenEffect') else '') + '。')
        draft.row('talks', on[0])['screenEffect'] = more
        notes.append(f'一句只能有一个屏幕效果：“{label(here)}”在这句，“{label(more)}”放在了下一句{_named(doc, on[0])}。')
    if was and here is not None and list(here) != was and not (more and here == was):
        replaced.append(f'原有屏幕效果“{label(was)}”已' + ('换成“' + label(here) + '”。' if here else '去掉。'))
    row['screenEffect'] = here if here is not None else was
    if here:
        notes += _unfinished(author, doc, tid)
    if here and int(here[0]) == 4008:
        came = follow(author, doc, beginnings(author, doc, owner, tid)).get(tid)
        call = came and came[0].call
        if not call:
            notes.append(fault('这句之前没有正在进行的通话，挂电话不起作用。开始通话的一句写 screen={"effect": "打电话", "who": 人物, "background": 对方的背景}。'))
        else:
            row['roles'] = [a for a in acts(row) if not (a[0] in call['who'] and a[1] in EXIT)]
    return [on[0]] if more else []


def _hang_up(author, doc, tid, who):
    """The first line of the narrator behind the last words from the other end."""
    way = author._walk(doc, author._following(doc, tid))
    last = max((n for n, t in enumerate(way) if set(ids(doc['talks'][str(t)].get('roleIds'))) & set(who)), default=-1)
    return next((t for t in way[last + 1:] if last >= 0), None)


def _ring(author, draft, tid, screen, owner, notes):
    """A call begins on this line: the protagonist is on the stage, whoever is on the other end comes onto the screen with the call."""
    doc, row = draft.doc, draft.row('talks', tid)
    way = [tid]
    for t in author._walk(doc, author._following(doc, tid)):
        if int((doc['talks'][str(t)].get('screenEffect') or [0])[0]) in (4007, 4008):
            way.append(t)
            break
        way.append(t)
    who = [int(v) for v in screen[2:]] or list(dict.fromkeys(p for t in way for p in ids(doc['talks'][str(t)].get('roleIds')) if p > 0))[:1]
    if not who:
        raise AgentError('请写明与谁通话：screen={"effect": "打电话", "who": 人物, "background": 对方的背景}。')
    name = (doc['persons'].get(str(who[0])) or {}).get('name') or ''
    pictures = doc.get('backgrounds', {})
    import studio_craft
    back = int(screen[1]) if len(screen) > 1 and screen[1] else studio_craft._home(doc, who[0], [doc['talks'][str(t)] for t in way])
    if not (len(screen) > 1 and screen[1]):
        shown = author.names(draft.id, doc)[0]('BgCfg', back)
        notes.append(f'没有写对方的背景，用了{"普通客厅" if back == 100 else f"“{shown}”"}。对方在别处时写 screen 的 background。')
    base = follow(author, doc, beginnings(author, doc, owner, tid)).get(tid, (Scene(), Scene()))[1]
    row['roleIds'] = ids(row.get('roleIds')) or [-1]
    if not (base.people.get(PROTAGONIST) or {}).get('side'):
        row['roles'] = [[PROTAGONIST, 1002, 1, 1, 0], [PROTAGONIST, 3007, 0], *acts(row)]
    row['highlights'] = [PROTAGONIST, *[p for p in ids(row.get('highlights')) if p != PROTAGONIST]]
    for t in way:  # the call brings them in, and they are gone with it
        if any(a[0] in who and (a[1] in ENTRY or a[1] == 3007) for a in acts(doc['talks'][str(t)])):
            mine = draft.row('talks', t)
            mine['roles'] = [a for a in acts(mine) if not (a[0] in who and (a[1] in ENTRY or a[1] == 3007))]
    return [4007, back, *who]


def _staging(author, draft, tid, given, base, was, replaced, notes):
    doc, pid, row = draft.doc, draft.id, draft.row('talks', tid)
    speakers = [p for p in ids(row.get('roleIds')) if p >= 0]
    who = speakers[0] if speakers else -1
    name = lambda p: author._person_name(doc, p)
    present = {p: r for p, r in base.people.items() if p not in base.leaving}
    roles = acts(row)
    if 'background' not in given and (row.get('bg') == -1 or int(row.get('bg') or 0) > 0 and row['bg'] != base.bg):  # the line has changed the scene all along
        present = {}
    if 'background' in given:
        if given['background'] in AGAIN:
            scene = _before_cut(author, doc, owner_of(doc, tid), tid)
            if not scene:
                raise AgentError('background="恢复"用于回到换背景之前的场景，而这句之前没有换过背景。请写明背景。')
            row['bg'], present = scene.bg, {}
            _again(draft, tid, scene, True)
            roles = acts(row)
        else:
            row['bg'] = 0 if given['background'] in NOTHING else author._background(doc, given['background'])
            if row['bg'] and row['bg'] == base.bg:
                notes.append('背景与上一句相同，游戏不会转场，人物也不退场。要黑屏后回到同一背景时写 background="黑屏"。')
            elif row['bg'] == -1 or row['bg'] > 0:
                present = {}
            notes += _grades(doc, row['bg'])
    if 'actions' in given:  # entrances, faces, clothes and exits have words of their own and stay unless they are named here
        new = moves(author, doc, pid, given['actions'], present, notes) if given['actions'] not in (*NOTHING, []) else []
        kind = lambda a: 1 if a[1] in ENTRY else 2 if a[1] in EXIT else a[1]
        named = {(a[0], kind(a)) for a in new} | {(a[0], 3007) for a in new if a[1] in ENTRY}
        own = (*ENTRY, *EXIT, 3000, 3006, 3007)
        kept = [a for a in roles if a[1] in own and (a[0], kind(a)) not in named or a[1] == 5001 and not any(b[1] == 5001 for b in new)]
        lost = [a for a in roles if a not in kept and a not in new]
        if lost:
            replaced.append(f'原有动作“{SEVERAL(movement(author, doc, pid, a, row) for a in lost)}”已去掉。')
        elif not new and kept and not {'enter', 'cast', 'expression', 'expressions', 'exit', 'outfit', 'paper'} & set(given):  # somebody wants to be rid of what has a word of its own
            word = lambda a: 'exit="无"' if a[1] in EXIT else 'paper="无"' if a[1] == 5001 else next((f'{alone}="无"' if a[0] == who and alone else f'{others}={{"{name(a[0])}": "无"}}' for code, alone, others in ((3000, 'expression', 'expressions'), (3006, '', 'outfit'), (0, 'enter', 'cast')) if a[1] == code or not code and a[1] in ENTRY), '')
            notes.append('actions 只包括跳跃、摇晃、移动、转身与气泡，这句没有这些动作，没有改动。这句的' + '；'.join(f'“{movement(author, doc, pid, a, row)}”用 {word(a)} 去掉' for a in kept if word(a)) + '。')
        entering = {a[0] for a in kept if a[1] in ENTRY}
        roles = [*[a for a in kept if a[1] in (*ENTRY, 3007) or a[0] in entering and a[1] in BRINGS], *[a for a in new if a[1] in ENTRY], *[a for a in kept if not (a[1] in (*ENTRY, 3007) or a[0] in entering and a[1] in BRINGS)], *[a for a in new if a[1] not in ENTRY]]
    people = lambda key, like, own: [*[(author._speaker(doc, p), v) for p, v in (author._by_name(given[key], key, like) if given.get(key) not in (*NOTHING, {}) else ())], *([(who, given[own])] if own in given and who >= 0 else [])]
    if 'enter' in given and who < 0 and given['enter'] not in (*NOTHING, False):
        raise AgentError('旁白没有立绘。让人物在这句登场写 cast={"人物": "左"}。')
    away = set()  # whoever is not to come in here
    for person, side in people('cast', '"左"', 'enter'):
        flipped = sum(a[0] == person and a[1] in (3005, 3007) for a in roles) % 2 == 1
        roles = [a for a in roles if not (a[0] == person and a[1] in (*ENTRY, 3007))]
        if side in (*NOTHING, False):
            away.add(person)
            continue
        axis, there = author._axis(side), present.get(person)
        if there and there['side'] == axis and _stands(author, doc, beginnings(author, doc, owner_of(doc, tid), tid), tid, person, True):
            notes.append(f'{name(person)}已经站在{ {1: "左", 2: "右", 3: "中"}[axis] }侧，不必再登场。')
            continue
        facing = bool(there and there['flip'])
        turn = axis == 1 and not facing or axis == 2 and facing
        roles = [[person, 1002, 1, axis, 0], *([[person, 3007, 0]] if turn or axis == 3 and flipped and not there else []), *roles]
    for person, value in people('expressions', '"高兴"', 'expression'):
        roles = [a for a in roles if not (a[0] == person and a[1] == 3000)]
        if value not in ('', '无', None):
            roles.append([person, 3000, author._expression(doc, person, value)])
    for person, value in people('outfit', '"校服"', ''):
        roles = [a for a in roles if not (a[0] == person and a[1] == 3006)]
        if value not in ('', '无', None):
            roles.append([person, 3006, author._outfit(pid, person, value, doc)])
            _clothes(author, draft, tid, person, roles, present, notes)
    if 'exit' in given:
        if given['exit'] in (*NOTHING, [], False):
            roles = [a for a in roles if a[1] not in EXIT]
        else:
            for person, *how in leaving(author, doc, given['exit'], who):
                if how[0] == 2001:  # to a side: the way of leaving that was there goes
                    roles = [a for a in roles if not (a[0] == person and a[1] in EXIT)]
                if person not in present and not any(a[0] == person and a[1] in ENTRY for a in roles) and person not in speakers:
                    notes.append(f'{name(person)}此时不在场上，退场不起作用。')
                elif not any(a[0] == person and a[1] in EXIT for a in roles):
                    roles.append([person, *how])
    if 'paper' in given:
        roles = [a for a in roles if a[1] != 5001]
        if given['paper'] not in NOTHING:
            if choices(row):
                raise AgentError(f'这句带有选项。关闭纸条后游戏直接进入下一句，选项不会出现。请先用 add_lines 写 before={tid}，新写递出纸条的一句并带上 paper，这句只留引出选项的话。')
            roles.append([PROTAGONIST, 5001, note(author, draft, given['paper'])])
    for person in speakers if [a for a in roles if a[1] != 5001] else ():  # a line with movements brings nobody in by itself
        if person not in present and person not in away and not any(a[0] == person and a[1] in ENTRY for a in roles):
            seat = (was.get(tid, (None, Scene()))[1].people.get(person) or {}).get('side') if not present else None
            taken = {*[r['side'] for r in present.values()], *[a[3] for a in roles if a[1] in ENTRY and len(a) > 3]}
            axis = seat if seat and seat not in taken else next((x for x in (2, 3, 1) if x not in taken), 3)
            roles = [[person, 1002, 1, axis, 0], *([[person, 3007, 0]] if axis == 1 else []), *roles]
    if any(a[1] == 5001 for a in roles) and choices(row) and not any(a[1] == 5001 for a in acts(row)):
        raise AgentError(f'这句带有选项。关闭纸条后游戏直接进入下一句，选项不会出现。请先用 add_lines 写 before={tid}，新写递出纸条的一句并带上 paper，这句只留引出选项的话。')
    row['roles'] = roles
    for person in away:
        if person in present:
            notes.append(f'{name(person)}在更早的句子已经登场，这句仍在场上。要离开写 exit。')
        elif person in speakers and not [a for a in roles if a[1] != 5001]:
            notes.append(f'这句由{name(person)}说话，没有写任何动作时，游戏会让说话人自动登场。不应出现时，把这句改由在场的人或旁白说。')
        elif any(a[0] == person and a[1] not in (*EXIT, 5001) for a in roles):
            notes.append(f'{name(person)}没有登场而写有表情或动作，立绘会直接出现在台上。不应出现时，一并去掉这些表情和动作。')
    return away


def _grades(doc, ident):
    """A place that looks different at another school: what is shown there, and the background that never changes."""
    import asset_labels
    row, label = doc['backgrounds'].get(str(ident)) or {}, lambda r: asset_labels.asset_name(r, 'background')
    later = doc['backgrounds'].get(str(row.get('gaozhongUrl') or ''))
    if not later:
        return []
    same = next((k for k, r in doc['backgrounds'].items() if k != str(ident) and isinstance(r, dict) and r.get('url') == row.get('url') and not r.get('gaozhongUrl')), None)
    return [f'背景“{label(row)}”随学段更换：小学存档中是这张图，初中与高中显示“{label(later)}”。' + (f'要始终显示这张图时改用“{label(doc["backgrounds"][same])}”（{same}）。' if same else '')]


def _clothes(author, draft, tid, person, roles, present, notes):
    """Clothes somebody changes into while they stand there are forgotten by the game when they come in the next time."""
    doc, figure = draft.doc, draft.doc['persons'].get(str(person)) or {}
    if person not in present or any(figure.get(k) for k in ('l2d', 'l2d2')) or any(a[0] == person and a[1] in ENTRY for a in roles):
        return
    later = next((t for t in author._walk(doc, author._following(doc, tid)) if any(a[0] == person and a[1] in ENTRY for a in acts(doc['talks'][str(t)])) and not any(a[0] == person and a[1] == 3006 for a in acts(doc['talks'][str(t)]))), None)
    if later:
        notes.append(f'{author._person_name(doc, person)}在{_named(doc, later)}重新登场时会换回原来的服装。要一直穿着，那句也写 outfit。')


def _before_cut(author, doc, owner, line):
    """The scene before the last change of the picture on the way to this line."""
    start = beginnings(author, doc, owner, line)
    parent, todo = dict.fromkeys(start), list(start)
    while todo and line not in parent:
        t = todo.pop(0)
        for x in author._following(doc, t):
            if x not in parent:
                parent[x] = t
                todo.append(x)
    way, at = [], parent.get(line)
    while at:
        way.append(at)
        at = parent.get(at)
    scene, old = Scene(), None
    for t in reversed(way):
        before = scene.copy()
        scene.step(doc, doc['talks'][str(t)])
        if before.bg and scene.bg != before.bg:
            for p in before.leaving:
                before.people.pop(p, None)
            old = before
    return old


def _choice(author, draft, tid, given, notes):
    """How long the player has, how many options are drawn, and what is taken when the time is up."""
    doc, row = draft.doc, draft.row('talks', tid)
    limit = given.get('time_limit')
    if isinstance(limit, dict):
        taken = next((limit[k] for k in ('choose', 'then', 'default', 'option') if limit.get(k) not in NOTHING), None)
        given['time_limit'] = next((limit[k] for k in ('seconds', 'time', 'value') if k in limit), 0)
        if taken is not None:
            offered = choices(row)
            hits = [o for o in offered if str(o) == str(taken)] or [o for o in offered if str((doc['options'].get(str(o)) or {}).get('content') or '').strip() == str(taken).strip()] or [o for o in offered if str(taken) in str((doc['options'].get(str(o)) or {}).get('content') or '')]
            if len(hits) != 1:
                raise AgentError(f'这句没有选项“{taken}”。现有选项：{SEVERAL(str((doc["options"].get(str(o)) or {}).get("content") or o) for o in offered) or "无"}。')
            row['option'] = [hits[0], *[o for o in ids(row['option']) if o != hits[0]]]  # the game takes the first one that can be chosen
    row.update({field: 0 if given[key] in NOTHING else number(given[key], key, 0, most) for key, field, most in CHOICE_LIMITS if key in given})
    if {'time_limit', 'max_options'} & set(given) and (row.get('time') or row.get('maxoptions')) and not choices(row):
        notes.append(fault('这句之后没有选项，限时与抽取数量不起作用。请写在带选项的句子上。'))
    if row.get('time') and 'time_limit' in given and choices(row):
        first = first_choice(doc, row) or {}
        notes.append(f'{row["time"]} 秒内未选时，游戏自动选第一个可选的选项，目前是“{first.get("content")}”。要换成别的，写 time_limit={{"seconds": {row["time"]}, "choose": 选项文字}}。') if not isinstance(limit, dict) or len(limit) < 2 else None


def targets(author, doc, value, now=()):
    """[line], [his, hers] or [] from whatever somebody wrote for “go on to”."""
    if isinstance(value, dict):
        sides = {BOTH[k]: v for k, v in value.items() if k in BOTH}
        if len(sides) != len(value) or not sides:
            raise AgentError(f'男女主角分别接到不同的句子时写 {{"男": 编号, "女": 编号}}：{value!r}。')
        now = ids(now) or [0]
        pair = [next(iter(targets(author, doc, sides[n])), 0) if n in sides else now[min(n, len(now) - 1)] for n in (0, 1)]
        return [] if pair == [0, 0] else pair[:1] if pair[0] == pair[1] else pair
    if isinstance(value, list):
        if len(value) > 2:
            raise AgentError('最多接到两句：第一句给男主角，第二句给女主角。')
        found = [next(iter(targets(author, doc, v)), 0) for v in value]
        return [] if not any(found) else found[:1] if len(set(found)) == 1 else found
    if value in END:
        return []
    if not is_number(value):
        return [author._said(doc, value, '要接到的对话')]
    return [author._line(doc, value)]


def named_line(author, doc, value, block=None, now=(), flat=(), numbers=None):
    """What an option goes on to, as `targets` answers it. Words are looked for in the lines of this very call first, then in the event the
    option belongs to, then everywhere."""
    if is_number(value) or isinstance(value, (dict, list)) or value in END:
        return targets(author, doc, value, now)
    from studio_author import Named
    hits = Named._alike([(numbers[id(s)], str(s.get('text') or '').strip()) for s in flat], str(value).strip(' “”"'))
    if len(hits) > 1:
        raise AgentError(f'这次写的对话中有 {len(hits)} 句符合“{value}”，请写出更完整的文字。')
    if not hits and str(block) in doc['events']:
        try:
            return [author._said(doc, {'event': block, 'text': value}, '要接到的对话')]
        except AgentError:
            pass
    return hits or targets(author, doc, value, now)


SIDES = (('lines', 'goto', 'talkId'), ('fail_lines', 'goto_if_failed', 'talkId2'))  # the two ways behind an option: written with it, or a line that is named, and where the game reads it


def ways_of(author, draft, block, option, flat=(), numbers=None, was=None):
    """{"lines" | "fail_lines": [the line this side goes on to]} for the sides of an option that name one."""
    return {part: named_line(author, draft.doc, option[key], block, (was or {}).get(field), flat, numbers) for part, key, field in SIDES if option.get(key) not in (None, '', [])}


def lead(draft, ident, option, ways):
    """Sides without words of their own go straight on to the line that was named."""
    for part, _, field in SIDES:
        if part in ways and not option.get(part):
            draft.row('options', ident)[field] = list(ways[part])


def _onward(author, draft, tid, given, names, notes):
    """Where the line leads to, and what is judged on the way."""
    doc, row = draft.doc, draft.row('talks', tid)
    if 'next' in given:
        if choices(row):
            raise AgentError(f'这句之后是选项，走向由选项决定。用 set_options 给选项写 goto 或 rejoin。现有选项：{_offered(doc, tid)}。')
        to = targets(author, doc, given['next'], row.get('nextTalk'))
        if tid in to:
            raise AgentError('next 不能写这句自己，剧情会停在这里。')
        if _group(draft, tid) and to:
            for _, f in _group(draft, tid):
                f['baseNext'] = list(to)
            _sync(draft, tid)
        else:
            for key, _ in _group(draft, tid):
                draft.doc['branchFolders'].pop(key)
            row['nextTalk'], row['option'] = to, []
        author._onward(draft, tid, next(iter(to), 0))
    if 'check' in given:
        rows = author._checked('condition', [] if given['check'] in NOTHING else given['check'], names, 'check ')
        if rows and choices(row):
            raise AgentError('这句之后是选项，游戏不会判断句子上的条件。选项自己的可选条件与成功判定用 set_options 的 condition 与 check 设置。')
        if rows and _group(draft, tid):
            raise AgentError('这句之后已有作者设置的条件分支。请修改判断条件的那一句，编号见 get_event。')
        row['check'] = rows
        row['nextTalk2'] = row.get('nextTalk2') if rows else []
    if 'next_if_failed' in given:
        row['nextTalk2'] = targets(author, doc, given['next_if_failed'], row.get('nextTalk2'))
        if row.get('check') and not row['nextTalk2'] and ids(row.get('nextTalk')):
            row['nextTalk2'] = [node(author, draft, tid // 1000)]  # an empty field would mean: go on as if it had been met
    if choices(row):
        return
    if row.get('check') and not ids(row.get('nextTalk2')):
        raise AgentError('设置了判定条件时，请同时用 next_if_failed 指定判定失败后跳到哪句（写“结束”为到此结束）。只想让某一句在条件成立时才出现，给那一句写 condition。')
    if row.get('check') and not ids(row.get('nextTalk')):  # without a next line the game closes the story here and never looks at the condition
        raise AgentError('这句是结尾，没有下一句时游戏直接结束，不会进行判定。请同时用 next 写明判定成立后接到哪句，或先用 add_lines 续写。')
    if {'check', 'next', 'next_if_failed'} & set(given) and row.get('check') and ids(row.get('nextTalk')) == ids(row.get('nextTalk2')):  # meant as: this line only comes when …
        raise AgentError('判定成立与不成立都接到同一句，判定没有作用。判定在这句说完之后进行。只想让这一句在条件成立时才出现，写 condition，不写 check。')
    if {'check', 'next_if_failed'} & set(given) and row.get('check'):
        row['option'] = []  # nor behind the closing button


def _sync(draft, parent):
    """The branches the editor keeps behind a line, linked the way timeline.js does it."""
    doc, group = draft.doc, sorted((f for _, f in _group(draft, parent)), key=lambda f: f.get('branchId') or 0)
    base = ids(group[0].get('baseNext'))
    draft.row('talks', parent).update(nextTalk=[group[0]['routerId']], nextTalk2=[], check=[])
    for n, f in enumerate(group):
        f['baseNext'], way = list(base), f.get('continuation') or {}
        failed = f['failureNext'] if isinstance(f.get('failureNext'), list) else None
        draft.row('talks', f['routerId']).update(nextTalk=[next(iter(ids(f.get('talkIds'))), f['exitId'])], nextTalk2=(ids(failed) or [f['endId']]) if failed is not None else [group[n + 1]['routerId']] if n + 1 < len(group) else list(base) or [f['endId']])
        draft.row('talks', f['exitId'])['nextTalk'] = list(base) if way.get('kind') == 'following' else [way['talkId']] if way.get('kind') == 'talk' else ids(way.get('targets'))


def _only_if(author, draft, tid, check):
    """This line only comes when the condition holds; otherwise the story goes on behind it. No condition: it always comes. Returns whether it had one."""
    doc, came = draft.doc, None
    row = doc['talks'][str(tid)]
    behind = ids(row.get('nextTalk')) if not choices(row) else [m] if (m := _meeting(author, draft, tid)) else []
    for key, ident, field in arrivals(doc).get(tid, ()):
        lead = doc['talks'].get(str(ident)) if key == 'talks' and field == 'nextTalk' else None
        if lead and lead.get('check') and ids(lead.get('nextTalk')) == [tid] and ids(lead.get('nextTalk2')) == behind and behind:
            came = ident  # it has a condition already
    if came:
        lead = draft.row('talks', came)
        if check:
            lead['check'] = check
        elif spoken(lead):
            lead.update(check=[], nextTalk2=[])
        else:
            steer(draft, {came: [tid]})
            draft.redirect[str(came)] = [tid]
            draft.drop('talks', came)
    elif check:
        if len(behind) > 1:
            behind = [node(author, draft, tid // 1000, behind)]
            draft.row('talks', tid)['nextTalk'] = behind
        draft.gates.append((check, tid, next(iter(behind), None)))
        gates(author, draft)
    return bool(came)


def _for_one(author, draft, tid, gender, notes):
    """The same line for one protagonist only: a copy with everything on it that only he, or only she, gets. Returns (its number, its row)."""
    doc, sex = draft.doc, SEX.get(str(gender).strip())
    if not sex:
        raise AgentError(f'gender 可写“男”或“女”，表示只改该性别的主角看到的这一句：{gender!r}。')
    row, ident = doc['talks'][str(tid)], author._free(doc, 'talks', tid // 1000, 1)[0]
    came = arrivals(doc).get(tid, [])
    if came and all(len(ids(doc[k][str(i)].get(f))) > 1 for k, i, f in came):
        mine = {min(ids(doc[k][str(i)][f]).index(tid), 1) + 1 for k, i, f in came}
        if mine == {sex}:  # only this protagonist gets it anyway
            return tid, draft.row('talks', tid)
        raise AgentError(f'{_named(doc, tid)}只有{"男" if mine == {1} else "女"}主角会看到。请修改另一句，编号见 get_event 的 next。')
    new = draft.put('talks', ident, {**clone(row), 'id': ident})
    for table, number_, field in came:
        found = ids(doc[table][str(number_)].get(field))
        pair = [found[0], found[-1]]
        if pair[sex - 1] == tid:
            pair[sex - 1] = ident
            draft.row(table, number_)[field] = pair
    cues = draft.cues()
    if str(tid) in cues['sfx']:
        cues['sfx'][str(ident)] = clone(cues['sfx'][str(tid)])
    _in_range(draft, tid, [ident])
    _place(draft, [ident], tid, True)
    if choices(row):  # each asks with options of its own
        fresh = author._free(doc, 'options', tid // 1000, len(choices(row)))
        for o, n in zip(choices(row), fresh):
            draft.put('options', n, {**clone(doc['options'][str(o)]), 'id': n})
        new['option'] = fresh
    notes.append(f'{_named(doc, tid)}现在分为两句：{"女" if sex == 1 else "男"}主角仍看到原句（{tid}），{"男" if sex == 1 else "女"}主角看到新句（{ident}），前后相同。')
    return ident, new


def _music(author, draft, owner, tid, value):
    """Music on one line plays from there on. What was there is only touched by set_music, which asks for it in so many words."""
    import scoring
    doc, pid = draft.doc, draft.id
    chain = author._read_in_order(doc, beginnings(author, doc, owner, tid))
    if value == scoring.RESTORE:
        if (doc['talks'][str(tid)].get('audio') or 0) > 0:
            raise AgentError(f'这句从本句起播放音乐或音效，不能同时写“{scoring.RESTORE}”。请写在之后、剧情结束之前的句子上。')
        draft.row('talks', tid)['audio'] = -1
        return []
    there, name = {t: v for t, v in author._heard(pid, doc, [tid]).items() if v != -1}, author.names(pid, doc)[0]
    if there:
        raise AgentError(f'这句已有背景音乐（{name("AudioCfg", there[tid])}），没有改动。作者要求更换时用 set_music 写 line_ids=[{tid}]、music=曲目、replace=true，从这句起换曲；整条剧情线的这一首都换掉时用 batch_edit 写 swap={{"music": {{原曲: 新曲}}}}。', code='has_music')
    return ['背景音乐：' + '；'.join(score(author, draft, chain, [tid], None if value in NOTHING else author._music(author._sounds(pid), value))) + '。']


def set_music(author, mod, line_ids, music=None, loop=True, volume=1, replace=False):
    """Background music. Lines of which none follows on another are places where it begins: it plays from there until the next piece begins or
    the story is over. A stretch of lines gets it for itself. Music that is there is only touched when that was asked for."""
    import scoring
    draft = author._draft(mod)
    doc, pid = draft.doc, draft.id
    chosen = list(dict.fromkeys(author._line(doc, t) for t in listed(line_ids)))
    if not chosen:
        raise AgentError('请指定要设置背景音乐的对话编号。')
    if music == scoring.RESTORE:
        return author._restore(draft, chosen)
    there, name = author._heard(pid, doc, chosen), author.names(pid, doc)[0]
    if there and replace is not True:
        raise AgentError(f'{SEVERAL(_named(doc, t) for t in list(there)[:3])}已有背景音乐（{SEVERAL(dict.fromkeys(scoring.RESTORE if v == -1 else name("AudioCfg", v) for v in there.values()))}），没有改动。作者要求更换或取消，或者更换本次对话中刚设置的音乐时，写 replace=true。', code='has_music')
    spec = None if music in NOTHING else author._music(author._sounds(pid), {'id': music, 'loop': loop, 'volume': volume})
    owners = list(dict.fromkeys(owner_of(doc, t) for t in chosen))
    chains = {o: author._read_in_order(doc, beginnings(author, doc, o, next(t for t in chosen if owner_of(doc, t) == o))) for o in owners}
    starts = not any(x in chosen for t in chosen for x in through(doc, author._following(doc, t)))
    if starts and not spec:
        begin = {t: v for o in owners for t, v in author._starts(pid, doc, chains[o], scoring.graph(doc['talks'], doc['options'], chains[o])).items()}
        idle = [t for t in chosen if t not in begin and (doc['talks'][str(t)].get('audio') or 0) != -1]
        if idle:
            raise AgentError(f'{_named(doc, idle[0])}没有开始新的音乐，取消不起作用。' + ('音乐从以下句子开始：' + '；'.join(f'{_named(doc, t)} {name("AudioCfg", v)}' for t, v in begin.items()) + '。对那一句取消即可。' if begin else '这个事件没有指定音乐。'))
    if starts:
        for t in chosen:
            if (doc['talks'][str(t)].get('audio') or 0) == -1:
                draft.row('talks', t)['audio'] = 0
        for o in owners:
            score(author, draft, chains[o], [t for t in chosen if owner_of(doc, t) == o], spec)
    else:
        cues = author._silence(draft, chosen)
        for t in there:  # what the game's own field says on these lines goes too
            if (doc['talks'][str(t)].get('audio') or 0) != 0:
                draft.row('talks', t)['audio'] = 0
        if spec:
            cues['bgm'].append({'id': 'ai-' + uuid.uuid4().hex[:16], **spec, 'talkIds': chosen})
    now = [f'{_named(doc, t)}起：{name("AudioCfg", v)}' for o in owners for t, v in author._starts(pid, doc, chains[o], scoring.graph(doc['talks'], doc['options'], chains[o])).items()]
    how = '从这些句子起播放，直到下一首开始或剧情结束。' if starts and spec else '只在列出的这一段播放。' if spec else ''
    return author._save(draft, {'lines': chosen, 'music': now or '没有指定音乐，由游戏随机播放。', **({'note': how} if how else {})})


# ── games ──
GAMES = {5: ('玩数独 数独', '空格数', '', [10], 0), 6: ('话术 舌战 辩论 吵架', '对手', 'NegotiationPlayerCfg', None, 0), 7: ('速算 口算 算术', '难度（1 至 3）', '', [1], 0), 8: ('成语 填字', '成语数', '', [6, .2], 0), 9: ('玩拼图 拼图', '图案', 'PuzzleMinigameCfg', [17], 0), 10: ('打砖块 砖块', '布局', 'BrickMinigameCfg', [6], 0),
         11: ('篮球 打篮球 投篮', '难度（1 至 6）', '', [0, 1, 1], 1), 13: ('造句', '题目（1 至 5）', '', [1], 0), 14: ('翻牌 记忆 单词', '单词数', '', [10, 2, 20], 0), 17: ('知识竞赛 抢答', '', '', [], 0), 18: ('辩论赛 辩论比赛', '', '', [], 0), 19: ('长跑 跨栏 赛跑', '难度（11 起）', '', [], 0), 20: ('戳指缝', '', '', [.15, .28, .9], 0),
         21: ('打架 战斗 打斗', '对手编号，原版用 6、7、101、301、601、607、609', '', [1, 6], 1), 22: ('手工 做手工', '', '', [], 0), 23: ('灵感 魔方', '颜色数（2 或 3）', '', [3, 60], 0), 26: ('打羽毛球 羽毛球', '对手', 'BadmintonLevelCfg', [0, 1, 1], 1), 27: ('跑步', '', '', [], 0),
         34: ('狂点蓄力 狂点 蓄力', '内容（1 至 11）', '', [1], 0), 41: ('音游 唱歌 节奏', '曲谱', 'MusicMinigameCfg', [1], 0), 46: ('编织 针织 神秘', '花样', 'WeavingMinigameCfg', [1], 0)}  # those an option can begin and that are won or lost: the game's own name and others for it, what the level is, its table, the numbers the original writes, which of them is the level


def game(author, pid, given):
    """The minigame an option begins, as the numbers the game reads: “打架”, {"game": "打羽毛球", "level": "谭梓君"} or [21, 1, 6]."""
    if given in (*NOTHING, [], {}, False):
        return []
    rows, called = author._rows(pid, 'MinigameCfg'), {n: g[0].split(' ') for n, g in GAMES.items()}
    usual = f'可写：{SEVERAL(names[0] for names in called.values())}；指定关卡时写 {{"game": 名称, "level": 关卡}}。'
    if isinstance(given, list):
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in given) or rows and str(int(given[0])) not in rows:
            raise AgentError(f'minigame {given!r} 无效。' + usual)
        return clone(given)
    spec = given if isinstance(given, dict) else {'game': given}
    said, wrong = str(spec.get('game') or spec.get('name') or '').strip(), sorted(set(spec) - {'game', 'name', 'level', 'params'})
    found = int(said) if is_number(said) else next((n for n, names in called.items() if said in names), None)
    if wrong or found not in GAMES:
        raise AgentError((f'minigame 有无法识别的内容“{SEVERAL(wrong)}”。' if wrong else f'小游戏“{said}”不能由选项开始，或没有胜负。') + usual)
    _, what, table, base, at = GAMES[found]
    if isinstance(spec.get('params'), list):
        return [found, *clone(spec['params'])]
    more, level = list(base or []), spec.get('level')
    if level in (None, ''):
        if base is None:
            raise AgentError(f'小游戏“{called[found][0]}”需要写明{what}：minigame={{"game": "{called[found][0]}", "level": {what}}}。' + _levels(author, pid, table))
        return [found, *more]
    there = author._rows(pid, table) if table else {}
    if not is_number(level):
        named = [int(k) for k, r in there.items() if str(level).strip() in _level_names(author, pid, r)]
        if len(named) != 1:
            raise AgentError(f'“{called[found][0]}”没有关卡“{level}”。level 为{what or "编号"}。' + _levels(author, pid, table))
        level = named[0]
    if there and str(int(level)) not in there:
        raise AgentError(f'“{called[found][0]}”没有关卡 {level}。' + _levels(author, pid, table))
    more += [0] * (at + 1 - len(more))
    more[at] = int(level)
    return [found, *more]


def playable(ident):
    """How an option of a story begins this minigame, in the words of the tools; nothing for one that cannot be won or lost."""
    if ident not in GAMES:
        return ''
    names, what, _, base, _ = GAMES[ident]
    return f'在剧情中玩：选项写 minigame={{"game": "{names.split(" ")[0]}"' + (f', "level": {what}' if what else '') + '}，' + (f'{what}可省略，' if what and base is not None else '') + '胜利接 lines 或 goto，失败接 fail_lines 或 goto_if_failed；已有的选项用 set_options。'


def _level_names(author, pid, row):
    """What a level is called: by itself, by whom one plays against or by the piece of music."""
    other = [author._rows(pid, t).get(str(row.get(f))) or {} for t, f in (('PersonCfg', 'npc'), ('AudioCfg', 'audio')) if row.get(f)]
    return [str(n).strip() for n in (row.get('name'), *[r.get('name') for r in other]) if n]


def _levels(author, pid, table):
    rows = author._rows(pid, table) if table else {}
    return f'可写：{SEVERAL(f"{next(iter(_level_names(author, pid, r)), "")}（{k}）" if _level_names(author, pid, r) else k for k, r in list(rows.items())[:16])}{"等" if len(rows) > 16 else ""}。' if rows else ''


def stakes(author, draft, block, option, given, back):
    """An option that begins a game. The game hands out the option's own effect before anybody has played, so what is won or lost stands on the
    first line of its side; and with nothing written on one side nothing would follow."""
    doc, notes = draft.doc, []
    if not doc['options'][str(option)].get('miniGame'):
        return notes
    row = draft.row('options', option)
    for field, gets, part, word in (('talkId', 'effect', 'lines', '胜利'), ('talkId2', 'effect2', 'fail_lines', '失败')):
        if not ids(row.get(field)):
            if not back:
                raise AgentError(f'选项“{row.get("content")}”开始小游戏，{word}之后没有对话，剧情会停在这里。请写 {part}（{word}后的对话）。')
            row[field] = [back]
            if part not in given:
                notes.append(f'选项“{row.get("content")}”没有写小游戏{word}后的对话，{word}后直接接到{_named(doc, back)}。需要时写 {part}。')
        goods = [e for e in row.get(gets) or [] if isinstance(e, list) and e[:2] not in ([50, 100], [50, 1])]
        if goods and not row.get('check'):
            row[gets] = [e for e in row[gets] if e not in goods]
            first, name = ids(row[field])[0], author.names(draft.id, doc)[0]
            if not given.get(part) and first == back or len(arrivals(doc).get(first, ())) > 1:  # others come here as well
                first = node(author, draft, block, ids(row[field]))
                row[field] = [first]
            line = draft.row('talks', first)
            line['effect'] = [*[e for e in goods if e not in (line.get('effect') or [])], *(line.get('effect') or [])]
            notes.append(f'小游戏{word}后的效果“{SEVERAL(_logic().say("effect", e, name) for e in goods)}”写在{word}一支的开头：选项自身的效果在小游戏开始前就会结算。')
    return notes


# ── choices ──
def options(author, mod, talk_id, given, rejoin_to=None):
    """The options behind a line. What is not listed stays as it is; one with `remove` goes."""
    draft, given = author._draft(mod), clone(listed(given))
    doc, tid = draft.doc, author._line(draft.doc, talk_id)
    owner, notes, also = owner_of(doc, tid), [], []
    doc['_term'] = _age(doc, owner)
    row, names, had = draft.row('talks', tid), author.names(draft.id, doc), choices(doc['talks'][str(tid)])
    was, words = follow(author, doc, beginnings(author, doc, owner, tid)), lambda o: str((doc['options'].get(str(o)) or {}).get('content') or '').strip()
    if not given:
        raise AgentError(f'options 至少写一个选项。删去选项写 {{"id": 编号, "remove": true}}。现有选项：{SEVERAL(f"{o} {words(o)}" for o in had) or "无"}。')
    if any(not isinstance(one, dict) for one in given):
        raise AgentError('options 的每一项应为对象，例如 {"text": "好", "lines": [{"text": "……"}]}。')
    claimed = {int(one['id']) for one in given if is_number(one.get('id'))}
    for one in given:
        if one.get('id') in NOTHING:
            one.pop('id', None)
            twin = [o for o in had if o not in claimed and words(o) == str(one.get('text') or '').strip()]
            if len(twin) == 1:  # called by its words instead of its number; a second one of the same words is another option
                one['id'] = twin[0]
                claimed.add(twin[0])
                notes += _overwritten(author, draft, twin[0], one, names)
        elif not is_number(one['id']) or int(one['id']) not in had:
            raise AgentError(f'选项 {one["id"]} 不属于这句对话。现有选项：{SEVERAL(f"{o} {words(o)}" for o in had) or "无"}。')
        if one.get('id') and one.get('text') in (None, ''):
            one['text'] = words(int(one['id'])) or str(one['id'])
        for key in ('goto', 'goto_if_failed'):
            if isinstance(one.get(key), list) and len(one[key]) < 2:
                one[key] = next(iter(one[key]), 0)
        author._check_option(one, OPTION_KEYS | {'id', 'remove'}, doc['options'].get(str(one.get('id'))))
        if one.get('next_event') not in NOTHING:
            one['next_event'] = author._event_id(doc, one['next_event'], 'next_event 指向的事件')
    kept = [int(o['id']) for o in given if o.get('id')]
    if len(set(kept)) < len(kept):
        raise AgentError('同一个选项编号写了两次。每个选项只列一次；新选项不写 id，文字可以与已有的相同。')
    gone = [int(o['id']) for o in given if o.get('remove') is True and o.get('id')]
    given = [o for o in given if o.get('remove') is not True]
    if any(a[1] == 5001 for a in acts(row)) and (given or had):
        raise AgentError('这句带有纸条。关闭纸条后游戏直接进入下一句，选项不会出现。请把选项写在下一句。')
    if not spoken(row):
        raise AgentError('这句没有文字，游戏会直接经过，选项不会出现。请写在有文字的句子上。')
    back = _way_back(author, draft, tid, had, rejoin_to, notes)
    block, stage, fresh, lines = owner or tid // 1000, was.get(tid, (Scene(), Scene()))[1], {}, []
    stage = {p: r['side'] for p, r in stage.people.items() if r['side'] and p not in stage.leaving}, stage.bg
    new = [o for o in given if not o.get('id')]
    kept_free = author._free(doc, 'options', block, len(new)) if new else []
    doc['_busy']['options'] = {*doc['_busy'].get('options', ()), *kept_free}  # a choice inside the lines of the first one must not take the number of the second
    numbers = iter(kept_free)

    def write(specs, on):
        first, order = author._write(draft, block, specs, names, then=on, stage=(dict(stage[0]), stage[1]))
        author._stand(doc, first, set(order), (dict(stage[0]), stage[1]))
        author._close(draft, order)
        lines.extend(order)
        return first
    order_ = []
    for one in given:
        old, ident = one.get('id') is not None, int(one['id']) if one.get('id') else next(numbers)
        start, on = len(lines), None if one.get('rejoin') is False else back
        before = clone(doc['options'].get(str(ident)) or {})
        ways = ways_of(author, draft, block, one, was=before)
        to = {key: ways[part] for part, key, _ in SIDES if part in ways}
        onto = lambda part, on=on, ways=ways: next(iter(ways[part]), None) if part in ways else on
        parts = iter([p for p in ('lines', 'fail_lines') if one.get(p)])
        author._option(draft, ident, one, on, names, lambda specs: write(specs, onto(next(parts))))
        mine = draft.row('options', ident)
        lead(draft, ident, one, ways)
        if one.get('lines') or one.get('fail_lines'):
            inner = {t for key, f in doc['branchFolders'].items() if key not in draft.folders_were and key != f'{tid}:{ident}' for t in ids(f.get('talkIds'))}
            own = [t for t in lines[start:] if t not in inner]
            behind = [t for t in ids((draft.folders_were.get(f'{tid}:{ident}') or {}).get('talkIds')) if any(t in ids(to.get(k)) for k in to)]
            if behind:  # new words in front of the ones that were there
                own += ids(draft.folders_were[f'{tid}:{ident}']['talkIds'])
            author._fold(draft, tid, ident, own, onto('lines' if one.get('lines') else 'fail_lines') if not behind else ((draft.folders_were[f'{tid}:{ident}'].get('continuation') or {}).get('talkId')))
            if old and not behind and (left := [t for t in ids(before.get('talkId')) if one.get('lines') and t != back and t not in ids(mine.get('talkId'))]):
                notes.append(f'选项“{one["text"]}”原来的对话（从{_named(doc, left[0])}起）不再接在它后面。要放在新句之后，写 goto={left[0]}。')
        elif old and ('rejoin' in one or rejoin_to is not None) and 'goto' not in to:
            if one.get('rejoin') is not False and not back:
                raise AgentError(f'选项“{one["text"]}”没有可以接回的句子：其他选项的分支也各自结束。请用 rejoin_to 写明接回哪一句。')
            _rejoin(author, draft, tid, ident, back if one.get('rejoin') is not False else None, also)
        if mine.get('check') and not one.get('fail_lines') and 'goto_if_failed' not in to and not ids(before.get('talkId2')) and not mine.get('miniGame'):
            notes.append(f'选项“{one["text"]}”没有写判定失败后的对话，失败时' + (f'直接接到{_named(doc, on)}' if on else '剧情在此结束') + '。需要对话时写 fail_lines。')
        if 'check' in one and not mine.get('check') and before.get('check') and not mine.get('miniGame') or 'minigame' in one and not mine.get('miniGame') and before.get('miniGame') and not mine.get('check'):
            mine['talkId2'] = []
        notes += stakes(author, draft, block, ident, one, on)
        order_.append(ident)
        fresh[ident] = old
        if one.get('next_event') not in NOTHING:
            notes += author._leads(draft, one['next_event'], block, ident)
    stay = [o for o in had if o not in gone]
    now = list(order_) if set(stay) <= set(order_) else [*stay, *[o for o in order_ if o not in stay]]  # another order needs all of them to be named
    names_gone, left_alone = [words(o) for o in gone], []
    for ident in gone:
        left_alone += [(words(ident), t) for t in ids(doc['options'][str(ident)].get('talkId'))[:1] if t != back]
        if not any(ident in ids(t.get('option')) for k, t in doc['talks'].items() if k != str(tid)):
            draft.drop('options', ident)
        doc['branchFolders'].pop(f'{tid}:{ident}', None)
    row['option'], row['nextTalk'] = now, [] if now or not back else [back]
    author._close(draft, [tid])
    draft.after(tid, lines)
    played = set(author._walk(doc, beginnings(author, doc, owner, tid))) if left_alone else ()
    notes += [f'选项“{text}”已移除，它的对话（从{_named(doc, t)}起）仍在模组中，但不会再播放。确定不要时用 delete_lines 删除。' for text, t in left_alone if t not in played]
    tables = None
    if gone:
        import studio_plot
        tables, eased = studio_plot.relink(author, draft, studio_plot.without(options=set(gone)))
        also += [f'{SEVERAL(studio_plot.places(author, draft, eased, tables))}的条件中去掉了已移除的选项，其余不变。'] if eased else []
        waits = _waiting(author, draft, 2, gone)
        notes += [fault(f'{w}要求选过已移除的选项，不会再成立。请用 update_event 的 after_option 或 condition 修改。') for w in waits]
    quiet = [words(o) for o in stay if o not in order_]
    notes += _alike(draft, tid, now) + (_given_again(author, draft, owner, tid, now) if rejoin_to is not None or any(o.get(k) not in (None, '', []) for o in given for k in ('goto', 'goto_if_failed')) else [])
    result = _answer(author, draft, owner, {'lineId': tid, 'optionIds': now, 'newLineIds': lines, **({'removedOptions': names_gone} if names_gone else {}), **({'kept': f'未列出的选项“{SEVERAL(quiet)}”保持不变。'} if quiet and new else {})}, [tid, *lines], notes, also, tables=tables)
    return result


def _overwritten(author, draft, option, given, names):
    """An option that was called by its words gets another condition than it had: whoever meant a second one of the same words has to hear of it."""
    was, terms = draft.doc['options'].get(str(option)) or {}, given.get('condition')
    if terms in (*NOTHING, []) or not was.get('precondition') or author._checked('condition', terms, names, 'condition ') == was['precondition']:
        return []
    return [f'“{was.get("content")}”是已有的选项，改的是它的可选条件，原来为“{SEVERAL(_logic().say("condition", c, names[0]) for c in was["precondition"])}”。要另加一个同名的选项，把已有的这个也列出，写 id={option}。']


def _given_again(author, draft, owner, tid, now):
    """Whoever comes back to the question gets what stands on it, and on the lines before it that are passed once more, a second time."""
    doc, backs = draft.doc, _returning(author, draft.doc, tid, now)
    if not backs:
        return []
    early, name = set(_until(author, doc, beginnings(author, doc, owner, tid), {tid})[0]), author.names(draft.id, doc)[0]
    again = dict.fromkeys([tid, *[t for o in backs for t in _until(author, doc, _starts_of(doc, o), {tid})[0] if t in early]])
    gives = {t: [e for e in doc['talks'][str(t)].get('effect') or [] if isinstance(e, list) and not _logic().sound(e) and e[:1] != [100]] for t in again}
    return [fault(f'{_named(doc, t)}上的效果“{SEVERAL(_logic().say("effect", e, name) for e in found)}”每次回到这里都会再结算一次。只给一次时，移到之前只经过一次的句子上。') for t, found in gives.items() if found]


def _alike(draft, tid, now):
    """Options of the same words on one line: the player sees both of them, one in grey."""
    said = [str((draft.doc['options'].get(str(o)) or {}).get('content') or '').strip() for o in now]
    twice = next((w for w in said if w and said.count(w) > 1), None)
    return [f'两个“{twice}”会同时显示，条件不满足的一个变灰。只想显示一个时，保留一个没有 check 的选项，在它后面的第一句写 check，按条件用 next、next_if_failed 接到不同的句子。'] if twice else []


def _way_back(author, draft, tid, had, rejoin_to, notes):
    """The line the branches of a choice come back to: named, or the line after this one, or where the present ones meet."""
    doc, row = draft.doc, draft.row('talks', tid)
    if rejoin_to is not None:
        to = targets(author, doc, rejoin_to)
        return next(iter(to), None)
    if had:
        if len(_returning(author, doc, tid, had)) * 2 > len(had):  # one looks at things here and comes back to the question
            return tid
        return _meeting(author, draft, tid, had)
    if _forks(draft, tid):  # the question on the way is judged when the branches are over
        judge = node(author, draft, tid // 1000)
        _hand_on(draft, tid, judge)
        notes.append('这句之后原来按条件分支，现在各选项的对话结束后再判断。')
        return judge
    return next(iter(ids(row.get('nextTalk'))), None)


def _rejoin(author, draft, tid, option, to, also):
    """A branch that is there already goes on to this line when it is over, or ends by itself. Only its own lines change: what comes
    behind the place where it met the others belongs to all of them."""
    doc, row = draft.doc, draft.row('options', option)
    text, (inside, on) = row.get('content') or option, _branch(author, doc, tid, option)
    mine, new, last = set(inside), [to] if to else [], []

    def turned(value):
        """The way out of the branch, as it is from now on; ways to other places the author has chosen stay."""
        away = [t for t in ids(value) if t and t not in mine and (on is None or t == on)]
        return led(value, {t: new for t in away}) if away else None
    for t in inside:
        line = doc['talks'][str(t)]
        for o in choices(line):
            for f in ('talkId', 'talkId2'):
                got = turned((doc['options'].get(str(o)) or {}).get(f))
                if got is not None:
                    draft.row('options', o)[f] = got
                    last.append(t)
        if choices(line):
            continue
        for f in ('nextTalk', 'nextTalk2'):
            got = turned(line.get(f))
            if got is not None:
                draft.row('talks', t)[f] = got or ([node(author, draft, tid // 1000)] if f == 'nextTalk2' and line.get('check') else [])
                last.append(t)
        if to and not ids(line.get('nextTalk')) and t not in last and not line.get('miniGame'):  # it ended here
            draft.row('talks', t).update(nextTalk=[to], option=[])
            last.append(t)
    straight = False
    for f in ('talkId', 'talkId2') if row.get('check') or ids(row.get('talkId2')) else ('talkId',):
        got = turned(row.get(f)) if ids(row.get(f)) else new
        if got is not None and got != ids(row.get(f)):
            row[f], straight = got, True
    author._close(draft, inside)
    folder = doc['branchFolders'].get(f'{tid}:{option}')
    if folder:
        folder['continuation'] = {'kind': 'talk', 'talkId': to} if to else {'kind': 'end'}
    ends = SEVERAL(_named(doc, t) for t in dict.fromkeys(last) if spoken(doc['talks'][str(t)]))
    if to:
        goes = '再回到提问的这句' if to == tid else f'接回{_named(doc, to)}'
        also.append(f'选项“{text}”' + (f'的分支在{ends}之后{goes}。' if ends else f'选择后直接{goes}。' if straight else f'的分支原来就{goes}。'))
    else:
        also.append(f'选项“{text}”的分支' + (f'在{ends or _named(doc, inside[-1])}结束。' if inside else '选择后直接结束。'))


def _waiting(author, draft, kind, gone):
    """Whatever waits for one of these lines (3) or options (2), in words."""
    import studio_plot
    found = lambda c: (lambda a: a and a[0] in ((3, 30) if kind == 3 else (2,)) and any(v in gone for v in a[2]))(studio_plot.asked(c))
    out = []

    def look(c):
        out.append(c) if found(c) else None
        return None
    told = []
    for table, key, fields in (('EvtCfg', 'events', ('condition',)), ('OptionCfg', 'options', ('precondition', 'check')), ('TalkCfg', 'talks', ('check',))):
        for ident in draft.doc[key]:
            if author._own(draft.doc, key, ident) and any(found(c) for f in fields for c in draft.doc[key][ident].get(f) or [] if isinstance(c, list)):
                told.append((table, int(ident)))
    return studio_plot.places(author, draft, told)


# ── taking lines away ──
def _twin(doc, leads, line, gone):
    """What is played exactly when this line is: [("talks", line)] behind or before it, [("options", option, field)], one of these for
    every way that leads here, or nothing."""
    at = line
    while at in gone:
        row = doc['talks'][str(at)]
        on = ids(row.get('nextTalk'))
        if choices(row) or row.get('check') or len(on) != 1 or not on[0] or {(k, i) for k, i, _ in leads.get(on[0], ())} != {('talks', at)}:
            at = None
            break
        at = on[0]
    if at:
        return [('talks', at)]
    out, todo, been = [], [line], set()
    while todo:
        at = todo.pop()
        if at in been:
            return []
        been.add(at)
        for key, ident, field in leads.get(at) or [('events', 0, '')]:
            row = {} if key == 'events' else doc[key][str(ident)]
            if key == 'events' or key == 'options' and len(ids(row.get(field))) != 1 or key == 'talks' and (row.get('check') or len(ids(row.get('nextTalk'))) != 1):
                return []
            if key == 'talks' and ident in gone:
                todo.append(ident)
            else:
                out.append((key, ident) if key == 'talks' else (key, ident, field))
    return out


def delete(author, mod, talk_ids):
    """Lines go, and what they carried goes on: the lines behind them look as they did, things that were given are still given, and
    whoever waited for one of them waits for the line that takes its place."""
    import studio_plot
    draft = author._draft(mod)
    doc = draft.doc
    gone = list(dict.fromkeys(author._line(doc, t) for t in listed(talk_ids)))
    if not gone:
        raise AgentError('请指定要删除的对话编号。')
    name, logic = author.names(draft.id, doc)[0], _logic()
    owners, notes, also = list(dict.fromkeys(owner_of(doc, t) for t in gone)), [], []
    was = {o: follow(author, doc, beginnings(author, doc, o, next(t for t in gone if owner_of(doc, t) == o))) for o in owners}
    onto = {t: author._following(doc, t) for t in gone}
    passed, fading = _pass_on(author, draft, gone, notes), []
    after = {}
    for t in gone:
        row = doc['talks'][str(t)]
        meet = _meeting(author, draft, t) if choices(row) else None
        after[t] = [meet] if meet else [] if choices(row) else ids(row.get('nextTalk'))

    def onward(t, sex, seen=()):
        return t if t not in after else 0 if t in seen or not after[t] else onward(after[t][min(sex, len(after[t]) - 1)], sex, (*seen, t))
    change = {t: [] if (pair := [onward(t, 0), onward(t, 1)]) == [0, 0] else pair[:1] if pair[0] == pair[1] else pair for t in gone}
    leads, taken, held = arrivals(doc), set(gone), [o for p in passed for o in choices(doc['talks'][str(p['to'])])]
    dead = [o for t in gone for o in choices(doc['talks'][str(t)]) if not any(o in ids(r.get('option')) for k, r in doc['talks'].items() if int(k) not in after)]
    twins, bare = {t: _twin(doc, leads, t, taken) for t in gone}, lambda t: re.sub(r'[\W_]+', '', str((doc['talks'].get(str(t)) or {}).get('content') or ''))
    for t in gone:  # two lines have been made one: the one whose words hold those of the other takes over what it did
        row, came = doc['talks'][str(t)], leads.get(t, [])
        beside = [i for k, i, _ in came if len(came) == 1 and k == 'talks' and i not in taken and not _forks(draft, i)] + [x for x in change[t] if len(change[t]) == 1 and x and len(leads.get(x, ())) == 1]
        heir = next((x for x in beside if bare(t) and bare(t) in bare(x) and ids(doc['talks'][str(x)].get('roleIds')) == ids(row.get('roleIds'))), None)
        if heir:
            to = draft.row('talks', heir)
            mine = [a for a in acts(row) if a[1] in (3000, 3001, 3002, 3004, 3005, 3008, 3009, 5001) and not any(b[0] == a[0] and b[1] == a[1] for b in acts(to))]
            to['roles'], twins[t] = [*acts(to), *mine], [('talks', heir)]
            if mine:
                also.append(f'{SEVERAL(movement(author, doc, draft.id, a, row) for a in mine)}移到了{_named(doc, heir)}。')
            if (doc.get('audioCues') or {}).get('sfx', {}).get(str(t)) and not doc['audioCues']['sfx'].get(str(heir)):
                draft.cues()['sfx'][str(heir)] = clone(doc['audioCues']['sfx'][str(t)])
    for t in gone:  # things given and music that starts
        row = doc['talks'][str(t)]
        gifts = [e for e in row.get('effect') or [] if isinstance(e, list) and not logic.sound(e)]
        close = [i for k, i, _ in leads.get(t, ()) if k == 'talks' and i not in taken] + [x for x in change[t] if x]
        for e in list(gifts):  # somebody has carried it over by hand before
            there = next((x for x in close if e in (draft.was.get(('talks', str(x))) or doc['talks'][str(x)]).get('effect') or []), None)
            if there:
                gifts.remove(e)
                notes.append(f'效果“{logic.say("effect", e, name)}”在{_named(doc, there)}上已有相同的一条，没有再移过去。两句各算一次时，用 edit_line 把数值改为合计。')
        if gifts and twins[t]:
            heirs = []
            for key, ident, *field in twins[t]:
                to, field = draft.row(key, ident), 'effect2' if field == ['talkId2'] else 'effect'
                to[field] = [*(to.get(field) or []), *gifts]
                heirs.append(_named(doc, ident) if key == 'talks' else f'选项“{to.get("content")}”')
            also.append(f'效果“{SEVERAL(logic.say("effect", e, name) for e in gifts)}”移到了{SEVERAL(heirs)}。')
        elif gifts:
            fading.append(fault(f'效果“{SEVERAL(logic.say("effect", e, name) for e in gifts)}”随{quoted(row)}一起删除，前后没有只在同一条走向上的句子可以接过它。需要保留时用 edit_line 的 effect 补上：{json.dumps(gifts, ensure_ascii=False)}。'))
        on = change[t][0] if change[t] else 0
        for group in list((doc.get('audioCues') or {}).get('bgm') or []):
            if t in ids(group.get('talkIds')) and on and not any(on in ids(g.get('talkIds')) for g in doc['audioCues']['bgm']) and all(x in taken for x in ids(group['talkIds'])):
                _in_range(draft, t, [on])  # the piece would have gone on in the game
        audio = row.get('audio') or 0
        if audio > 0 and on and twins[t] == [('talks', on)] and not (doc['talks'][str(on)].get('audio') or 0) and not any(t in ids(g.get('talkIds')) for g in (doc.get('audioCues') or {}).get('bgm') or []) and (author._rows(draft.id, 'AudioCfg').get(str(audio)) or {}).get('type', 1) == 1:
            draft.row('talks', on)['audio'] = audio
    waits = {t: twins[t] for t in gone}

    def swap(c):
        kind, _, found = studio_plot.asked(c)
        if kind not in (3, 30) or not any(v in taken for v in found):
            return None
        new = list(dict.fromkeys(n for v in found for n in (waits[v] if v in taken else [('talks', v)])))
        if not new and c[1] < 0:  # nobody hears it any more
            return []
        if not new or len(new) > (2 if c[1] > 0 else 1) or c[1] < 0 and any(not waits[v] for v in found if v in taken):
            return None
        if all(n[0] == 'talks' for n in new):
            return [[*c[:2], *[n[1] for n in new]]]
        return [[c[0], 2 if c[1] > 0 else -2, *[n[1] for n in new]]] if kind == 3 and all(n[0] == 'options' for n in new) else None
    tables, told = studio_plot.relink(author, draft, swap)
    lost = _waiting(author, draft, 3, [t for t in gone if not twins[t] or len(twins[t]) > 2])
    if told:
        line = '或'.join(next(([_named(doc, n[1]) if n[0] == 'talks' else f'选项“{doc["options"][str(n[1])].get("content")}”' for n in w] for w in waits.values() if w), []))
        also.append(SEVERAL(studio_plot.places(author, draft, told, tables)) + (f'原来等删除的句子，改为等{line}。' if line else '的条件中去掉了已删除的句子，其余不变。'))
    notes += [fault(f'{w}要求到达已删除的句子，不会再成立。请改等别的句子或事件。') for w in lost]
    relinked = steer(draft, change, keep=taken)
    _open_ends(author, draft, [t for t in relinked if t not in taken])
    for t in gone:
        draft.redirect[str(t)] = [x for x in change[t] if x]
        draft.drop('talks', t)
        if (doc.get('audioCues') or {}).get('sfx', {}).get(str(t)):
            draft.cues()['sfx'].pop(str(t), None)
    for o in dead:
        draft.drop('options', o)
    folders = doc['branchFolders']
    for key, f in list(folders.items()):
        if f.get('parentTalkId') in after or f.get('optionId') in dead:
            folders.pop(key)
        elif any(t in after for t in ids(f.get('talkIds'))):
            f['talkIds'] = [t for t in ids(f['talkIds']) if t not in after]
    for o in owners:
        behind = {x for t in gone if owner_of(doc, t) == o or t in was[o] for x in [*change[t], *onto[t]] if x and str(x) in doc['talks']}
        mine = {('talks', x) for x in [*taken, *[p['to'] for p in passed]]} | {('options', x) for x in [*dead, *held]}
        whole = {t for t in behind if {(k, i) for k, i, _ in leads.get(t, ())} <= mine}  # nobody comes there any other way
        for t in [t for t in gone if t in was[o] and (behind & {*change[t], *onto[t]}) - whole]:
            row = draft.was[('talks', str(t))]
            shown = [w for w, on in (('背景', row.get('bg')), ('登场', any(a[1] in ENTRY for a in acts(row))), ('退场', any(a[1] in EXIT for a in acts(row))), ('屏幕效果', (row.get('screenEffect') or [0])[0] in (*STAYS, 4011))) if on]
            if shown:
                notes.append(f'{quoted(row)}上的{SEVERAL(shown)}随之删除：之后的对话其他分支也会经过，不能移过去。需要时在前一句补上。')
        if (doc['events'].get(str(o)) or not o) and behind:
            also += mend(author, draft, o, was[o], whole=whole, line=next(iter(behind)))
    author._close(draft, relinked)
    left = [t for t in relinked if str(t) in doc['talks']]
    removed = [str((draft.was.get(('options', str(o))) or {}).get('content') or o) for o in dead]
    return _answer(author, draft, owners[0], {'deleted': gone, 'relinked': sorted(set(left)), **({'movedOptions': passed} if passed else {}), **({'removedOptions': removed} if removed else {})}, list(dict.fromkeys(x for t in gone for x in change[t] if x))[:2] or left[:1], [*fading, *notes], also, tables=tables)


def _pass_on(author, draft, gone, notes):
    """A line that asks something or divides the story is deleted while what it leads to stays: the line before it does that from now on."""
    doc, out, leads = draft.doc, [], arrivals(draft.doc)
    for t in gone:
        row = doc['talks'][str(t)]
        picks, fork = choices(row), bool(row.get('check') or _group(draft, t))
        if picks:
            meet = _meeting(author, draft, t, picks)
            onto = [x for o in picks for f in ('talkId', 'talkId2') for x in ids((doc['options'].get(str(o)) or {}).get(f))]
            if onto and not [x for x in onto if x not in gone and x != meet and str(x) in doc['talks']] and any(x in gone for x in onto):
                continue  # the branches go as well
            if not onto or all(x == meet for x in onto) and not any((doc['options'].get(str(o)) or {}).get(f) for o in picks for f in ('effect', 'effect2', 'check', 'nextEvtId', 'precondition')):
                continue
        elif not fork or all(x in gone for f in ('nextTalk', 'nextTalk2') for x in ids(row.get(f))):
            continue
        at, came = t, leads.get(t, [])
        while len(came) == 1 and came[0][0] == 'talks' and came[0][1] in gone and not _forks(draft, came[0][1]):
            at, came = came[0][1], leads.get(came[0][1], [])
        before = came[0][1] if len(came) == 1 and came[0][0] == 'talks' else None
        if before is None or before in gone or choices(doc['talks'][str(before)]) or _forks(draft, before) or not spoken(doc['talks'][str(before)]):
            what = f'选项“{SEVERAL((doc["options"].get(str(o)) or {}).get("content") or str(o) for o in picks)}”' if picks else '条件分支'
            raise AgentError(f'对话 {t} 带有{what}，单独删除后{"这些选项" if picks else "条件"}和之后的对话都会失效，没有删除。只想去掉这句文字时用 edit_line 改写；整段都不要时，把各分支的对话一并写进 talk_ids。')
        line = draft.row('talks', before)
        if picks:
            line.update({'option': list(row['option']), 'nextTalk': [], **{f: row[f] for f in ('maxoptions', 'time') if row.get(f)}})
            draft.row('talks', t)['option'] = []
            for o in picks:
                if f'{t}:{o}' in doc['branchFolders']:
                    doc['branchFolders'][f'{before}:{o}'] = {**doc['branchFolders'].pop(f'{t}:{o}'), 'parentTalkId': before}
        else:
            to = clone({f: row.get(f) or [] for f in ('nextTalk', 'nextTalk2', 'check')})
            _hand_on(draft, t, before)
            line.update(to)
        out.append({'to': before, 'text': (line.get('content') or '')[:40], **({'options': [(doc['options'].get(str(o)) or {}).get('content') or '' for o in picks]} if picks else {'condition': True})})
    return out
