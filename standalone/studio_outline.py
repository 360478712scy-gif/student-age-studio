"""Outlines: what a storyline tells, chapter by chapter, and what sets each chapter off in the game.

An outline lives beside the mod (StudentAgeStudio/outlines.json), so the author can read, reorder and rewrite it in the
editor, and whoever writes the chapters later works from the version the author agreed to. A chapter uses the same
fields as create_events. Once it is written it carries the number of its event.

{id: {title, state, premise, tone, people, rules, events, next?}} — `next` is a changed version of a confirmed outline
that waits for the author's yes; until then the confirmed one stays in force.
"""
import functools
import json
import re

TABLE, FILE = 'StoryOutlineCfg', 'StudentAgeStudio/outlines.json'
DRAFT, AGREED = '草稿', '已确认'
TEXT = {'key': 40, 'title': 200, 'when': 40, 'plot': 200000, 'gains': 200000, 'staging': 200000, 'change': 200000, 'note': 200000}  # nothing an author can write is ever cut
ANY = ('who', 'place', 'time', 'after', 'after_option', 'not_after', 'condition', 'chance', 'times', 'action', 'item', 'state_id', 'target', 'then', 'original')
TRIGGER = ('when', 'who', 'place', 'time', 'after', 'after_option', 'not_after', 'condition', 'chance', 'times', 'action', 'item', 'state_id', 'target')
HEAD = {'title': 200, 'premise': 200000, 'tone': 200000}
EMPTY = (None, '', [], {})


def _text(value, limit):
    return str(value if value is not None else '').strip()[:limit]


def _plain(value, depth=0):
    """JSON as it came, without anything that could not be stored again."""
    if isinstance(value, dict) and depth < 6:
        return {str(k)[:60]: _plain(v, depth + 1) for k, v in list(value.items())[:60]}
    if isinstance(value, list) and depth < 6:
        return [_plain(v, depth + 1) for v in value[:200]]
    return value[:200000] if isinstance(value, str) else value if isinstance(value, (int, float, bool)) or value is None else str(value)[:400]


def _choice(value):
    value = value if isinstance(value, dict) else {'text': value}
    return {k: _text(value.get(k), n) for k, n in (('key', 40), ('text', 2000), ('leads', 200000), ('to', 80)) if value.get(k) not in EMPTY}


def chapter(value, taken=()):
    """One chapter in the form it is kept in. Every chapter gets a key of its own."""
    value = value if isinstance(value, dict) else {'title': value}
    out = {k: _text(value.get(k), n) for k, n in TEXT.items() if value.get(k) not in EMPTY}
    out.update({k: _plain(value[k]) for k in ANY if value.get(k) not in EMPTY})
    choices = [c for c in map(_choice, value.get('choices') or [] if isinstance(value.get('choices'), list) else []) if c]
    if choices:
        out['choices'] = choices[:60]
    link = value.get('link')
    if isinstance(link, (int, float)) and link > 0:
        out['link'] = int(link)
    key, n = re.sub(r'[\s.，,]+', '-', out.get('key') or '') or 'c1', 1
    while key in taken:
        n += 1
        key = f"{out.get('key') or 'c'}{n}"
    out['key'] = key
    return out


def clean(row, ident=0):
    """A whole outline. Whatever the page or a program sends, what is stored can be read again."""
    row, events, taken = row if isinstance(row, dict) else {}, [], set()
    for value in row.get('events') or [] if isinstance(row.get('events'), list) else []:
        one = chapter(value, taken)
        taken.add(one['key'])
        events.append(one)
    people = [{k: _text(p.get(k), n) for k, n in (('who', 60), ('part', 200000)) if p.get(k)} for p in row.get('people') or [] if isinstance(p, dict)] if isinstance(row.get('people'), list) else []
    out = {**{k: _text(row.get(k), n) for k, n in HEAD.items()}, 'state': AGREED if row.get('state') == AGREED else DRAFT, 'people': [p for p in people if p][:400],
           'rules': [_text(r, 200000) for r in (row.get('rules') if isinstance(row.get('rules'), list) else [])][:600], 'events': events[:2000]}  # an empty line stays: somebody is about to write in it
    out['title'] = out['title'] or '未命名大纲'
    out['order'] = row.get('order') if isinstance(row.get('order'), (int, float)) and not isinstance(row.get('order'), bool) else int(ident or 0)
    if isinstance(row.get('next'), dict):
        out['next'] = {k: v for k, v in clean({**row['next'], 'next': None}).items() if k not in ('state', 'order')}
    return out


def stored(rows):
    """The file as it is written."""
    return {str(k): clean(v, k) for k, v in (rows.items() if isinstance(rows, dict) else ()) if str(k).isdigit() and isinstance(v, dict)}


def patched(row, given):
    """`given` laid over an outline: chapters are matched by key, `remove` takes chapters out, `order` puts them in order."""
    out = {**row, **{k: given[k] for k in (*HEAD, 'people', 'rules') if k in given}}
    events = {e['key']: e for e in row.get('events') or []}
    if given.get('events') is not None:
        if given.get('whole'):
            links = {k: e.get('link') for k, e in events.items()}
            events = {}
            for value in given['events']:
                one = chapter(value, events)
                events[one['key']] = {**({'link': links[one['key']]} if links.get(one['key']) else {}), **one}
        else:
            for value in given['events']:
                key = str((value if isinstance(value, dict) else {}).get('key') or '')
                if key in events:
                    merged = {**events[key], **value}
                    events[key] = {**chapter({k: v for k, v in merged.items() if v not in EMPTY}, ()), 'key': key}
                else:
                    one = chapter(value, events)
                    events[one['key']] = one
    for key in given.get('remove') or []:
        events.pop(str(key), None)
    order = [str(k) for k in given.get('order') or []]
    out['events'] = [events[k] for k in order if k in events] + [e for k, e in events.items() if k not in order]
    return clean(out, row.get('order') or 0)


def changes(before, after):
    """What differs between two versions, in words for the assistant and the card."""
    old, new, out = {e['key']: e for e in before.get('events') or []}, {e['key']: e for e in after.get('events') or []}, []
    out += [{'key': k, 'title': e.get('title', ''), 'what': '新增'} for k, e in new.items() if k not in old]
    out += [{'key': k, 'title': e.get('title', ''), 'what': '移除'} for k, e in old.items() if k not in new]
    for key in [k for k in new if k in old]:
        fields = [f for f in {**old[key], **new[key]} if f != 'link' and old[key].get(f) != new[key].get(f)]
        if fields:
            out.append({'key': key, 'title': new[key].get('title', ''), 'what': '修改', 'fields': fields})
    if [k for k in old if k in new] != [k for k in new if k in old]:
        out.append({'what': '调整顺序', 'order': list(new)})
    out += [{'what': '修改', 'fields': [f]} for f in ('title', 'premise', 'tone', 'people', 'rules') if before.get(f) != after.get(f)]
    return out


def told(row, keys=None, doc=None):
    """An outline as the assistant reads it: only what is filled in, and which event a chapter has become."""
    events, there = [e for e in row.get('events') or [] if keys is None or e['key'] in keys], (lambda e: written(doc, e)) if doc else (lambda e: e.get('link'))
    row = {**row, 'rules': [r for r in row.get('rules') or [] if r]}
    return {**{k: row[k] for k in ('title', 'state', 'premise', 'tone', 'people', 'rules') if row.get(k) not in EMPTY}, 'events': [{**{k: v for k, v in e.items() if k != 'link'}, **({'written_as': there(e)} if there(e) else {})} for e in events]}


# ── the outlines of one mod ──
def rows(author, pid):
    return {k: clean(v, k) for k, v in author._side(pid, TABLE).items()}


def pick(found, wanted):
    """One outline by number or title; without either, the only one there is."""
    from studio_agent import AgentError
    text = str(wanted if wanted is not None else '').strip().strip('《》')
    if not text:
        return next(iter(found)) if len(found) == 1 else None
    hits = [text] if text in found else [k for k, r in found.items() if r['title'] == text]
    if len(hits) != 1:
        raise AgentError((f'有多份名为“{text}”的大纲，请写编号。' if hits else f'没有“{text}”这份大纲。') + ('本模组的大纲：' + '、'.join(f"《{r['title']}》（{k}）" for k, r in found.items()) if found else '本模组还没有大纲。'))
    return hits[0]


def written(doc, e):
    """The number of the event a chapter has become, or 0."""
    if e.get('link') and str(e['link']) in doc['events']:
        return e['link']
    original = e.get('original')
    return int(original) if str(original or '').isdigit() and str(original) in doc['_own'].get('events', ()) else 0


def brief(key, row, doc):
    done = sum(1 for e in row['events'] if written(doc, e))
    return {'id': int(key), 'title': row['title'], 'state': row['state'], 'chapters': len(row['events']), 'written': done, **({'waiting': True} if row.get('next') else {})}


def get(author, mod, outline=None):
    """get_outline: one outline in full, or the list of them."""
    project, doc = author._load(mod)
    found = rows(author, project['id'])
    key = pick(found, outline)
    if key is None:
        return {'outlines': [brief(k, r, doc) for k, r in sorted(found.items(), key=lambda x: x[1]['order'])], **({} if found else {'note': '本模组还没有大纲。'})}
    row = found[key]
    return {**brief(key, row, doc), **told(row, doc=doc), **({'waiting': changes(row, row['next'])} if row.get('next') else {})}


def fields(value):
    """A field nobody knows would be lost without a word: name it instead."""
    from studio_agent import AgentError, near
    known, head = {*TEXT, *ANY, 'choices', 'link', 'written_as'}, {*HEAD, 'people', 'rules', 'events', 'remove', 'order'}
    wrong = sorted(set(value) - head)
    if wrong:
        raise AgentError(f'大纲没有“{"、".join(wrong)}”这一项。' + near(wrong[0], head, 1) + f'可用：{"、".join(sorted(head))}。')
    for n, e in enumerate(value.get('events') or [], 1):
        if not isinstance(e, dict):
            raise AgentError(f'events 第 {n} 项应为对象，至少写 key、title、when 与 plot。')
        wrong = sorted(set(e) - known)
        if wrong:
            raise AgentError(f'第 {n} 章有无法识别的内容“{"、".join(wrong)}”。' + near(wrong[0], known, 1) + f'可用：{"、".join(sorted(known - {"link"}))}。')


def whole(ident, given):
    """Models put the outline itself, as JSON, where the number of an existing one or a plain text belongs. It is read there as well."""
    given, text = {k: v for k, v in given.items() if k != 'text'}, given.get('text')
    for source in (ident, text):
        if not isinstance(source, str) or source.lstrip()[:1] not in ('{', '['):
            continue
        try:
            value = json.loads(source)
        except ValueError:
            continue
        value = value if isinstance(value, dict) else {'events': value}
        value = value['outline'] if isinstance(value.get('outline'), dict) else value
        if value.get('events'):
            given, ident = {**{k: v for k, v in value.items() if v is not None}, **given}, None if source is ident else ident
    return ident, given


def laid(author, pid, given, ident=None):
    """(number, version before, version after) of what someone wants to save. Nothing is written yet."""
    from studio_agent import AgentError
    ident, given = whole(ident, given)
    fields(given)
    found = rows(author, pid)
    if not found and ident not in EMPTY and given.get('events'):  # there is none to change yet: it is the name of this one
        ident, given = None, {'title': str(ident).strip().strip('《》'), **given}
    key = pick(found, ident) if ident not in EMPTY else None
    if key is None:
        if not given.get('events'):
            raise AgentError('没有收到章节，大纲尚未提交。请把每一章写成 events 中的一项，至少写 key、title、when 与 plot，不要写成一段文字；大纲的标题写在 title 中。' + ('修改已有大纲时在 outline 中写明编号。' if found else ''), code='bad_argument')
        given = {**given, 'title': str(given.get('title') or '').strip() or '未命名大纲'}
        key = str(max([int(k) for k in found] or [0]) + 1)
        return key, None, clean(given, key)
    before = found[key]
    return key, before, patched({**before, **before['next']} if before.get('next') else before, given)


def put(author, pid, key, before, row, **more):
    """Write one outline, on top of what others may have changed in it meanwhile."""
    return author._save_tables(pid, {TABLE: {'set': {key: {**row, 'id': int(key)}}, 'remove': [], **({'base': {key: {**before, 'id': int(key)}}} if before else {})}}, more)


def save(author, mod, outline, ident=None, confirmed=False):
    """save_outline. An outline the author has agreed to is not changed behind their back: the new version waits beside it."""
    project = author._writable(mod)[0]
    pid = project['id']
    key, before, row = laid(author, pid, outline, ident)
    problems = check(author, pid, row)
    waits = bool(before and before['state'] == AGREED and not confirmed)
    if waits:
        row = {**before, 'next': {k: v for k, v in row.items() if k not in ('state', 'order', 'next')}}
    else:
        row = {**{k: v for k, v in row.items() if k != 'next'}, 'state': AGREED if confirmed else DRAFT}
    out = put(author, pid, key, before, row, id=int(key), title=row['title'], state=row['state'], **({'waiting': True} if waits else {}))
    return {**out, **({'problems': problems} if problems else {}), 'next': '这份大纲已经确认过，修改内容在大纲页等待作者确认，确认前仍以原来的版本为准。' if waits else '作者确认后再开始编写。' if not confirmed else '按这份大纲编写，每章写好后自动对应到大纲。'}


def linked(found, events, numbers, storyline=''):
    """Chapters that have just been written get the number of their event. Returns the outlines that changed."""
    out, taken = {}, set()
    for key, row in found.items():
        for part in (row, row.get('next') or {}):
            for e in part.get('events') or []:
                hits = [n for n, x in enumerate(events) if n not in taken and (str(x.get('title') or '').strip() == e.get('title') or str(x.get('key') or '') == e['key'] and (len(found) == 1 or str(x.get('storyline') or storyline or '') == row['title']))]
                if hits and e.get('link') != numbers[hits[0]] and not e.get('original'):
                    e['link'] = numbers[hits[0]]
                    taken.add(hits[0])
                    out[key] = row
    return out


def number(found, value):
    """The event a chapter of any outline has become, by its key or title; None when that is not one, or not yet."""
    text = str(value).strip()
    hits = {e['link'] for r in found.values() for e in r['events'] if e.get('link') and text in (e['key'], e.get('title'))}
    return next(iter(hits)) if len(hits) == 1 else None


def option(found, value):
    """“chapter.choice” of a written chapter, as the event and the words of the option."""
    key, _, choice = str(value).partition('.')
    for r in found.values():
        for e in r['events']:
            if e['key'] == key and e.get('link'):
                text = next((c.get('text') for c in e.get('choices') or [] if c.get('key') == choice), None)
                if text:
                    return {'event': e['link'], 'text': text}
    return None


def frame(author, mod, outline, keys=None):
    """Events for chapters an author wants to write by hand: everything that sets them off is filled in, the choices are
    there, and the plot stands in the event's remark. The dialogue is one empty line."""
    from studio_agent import AgentError
    from studio_author import EVENT_KEYS, LINES_SEEN
    project, doc = author._writable(mod)
    found = rows(author, project['id'])
    row, events, adopted = found[pick(found, outline)], [], []
    asked = {v for e in row['events'] for c in e.get('condition') or [] if isinstance(c, list) and len(c) > 2 and c[0] == 3 and c[1] in LINES_SEEN for v in c[2:]}  # these ways need a line of their own
    for e in row['events']:
        if keys is not None and e['key'] not in keys or written(doc, e):
            continue
        if e.get('original') not in EMPTY:
            adopted.append(author._event_id(doc, e['original']))
            continue
        choices = [{'text': c['text'], **({'key': c['key']} if c.get('key') else {}), **({'lines': [{'text': ''}]} if f"{e['key']}.{c.get('key')}" in asked else {})} for c in e.get('choices') or [] if c.get('text')]
        note = '\n'.join([e.get('plot') or '', *[f"{c['text']}：{c['leads']}" for c in e.get('choices') or [] if c.get('text') and c.get('leads')], *[f'{label}：{e[k]}' for k, label in (('gains', '收获'), ('staging', '演出')) if e.get(k)]]).strip()
        events.append({**{k: v for k, v in e.items() if k in EVENT_KEYS and k not in ('staging', 'note', 'state')}, 'lines': [{'text': '', **({'options': choices} if choices else {})}], 'state': DRAFT, 'note': note})
    if not events and not adopted:
        raise AgentError('这些章都已写成事件。')
    for ident in adopted:
        author.adopt(mod, event_id=ident)
    made = author.create_events(mod, events, storyline=row['title'], frame=True)['events'] if events else []
    return {'events': [e['id'] for e in made] + adopted}


def api(store, name, payload, lock, errors):
    """The outline page: is this version playable, and make events of these chapters."""
    from studio_agent import AgentError
    import studio_author
    author = studio_author.Author.around(store)
    try:
        if name == 'check':
            return {'problems': check(author, payload.get('projectId'), clean(payload.get('outline')))}
        with lock:
            return frame(author, payload.get('projectId'), payload.get('outline'), payload.get('keys'))
    except AgentError as error:
        raise errors(error.message) from None


# ── can the game play it? ──
# The school is open on the map all year round (MapCfg names no season), and in the holidays there are no lessons
# (RoundMgr.IsHoliday). Of the original's events there that may fall into junior or senior high, 96 of 100 leave the
# holidays out; tasks one is given in a talk (交谈时) do not.
SCHOOL, LESSONS = {2: '学校教学楼', 3: '学校操场'}, (1, 2, 101, 522)


def forks(events, titles, rows, needs):
    """[(chapter, problem)] where one side of a choice has chapters of its own and the other has none. The chapter in which
    the two ways meet has to wait for both: after the choice alone it may come before the chapters of the one side, after
    those chapters alone it never comes on the other."""
    from studio_logic import when
    many = lambda v: v if isinstance(v, list) else [] if v in EMPTY else [v]
    keys, name = {e['key'] for e in events}, lambda e: e.get('title') or e['key']
    real = lambda v: str(v) if str(v) in keys else titles.get(str(v))
    single = lambda e, code: [c[2] for c in e.get('condition') or [] if isinstance(c, list) and c[:2] == [3, code] and len(c) == 3]
    waits = {e['key']: [k for k in map(real, [*many(e.get('after')), *single(e, 1)]) if k] for e in events}
    either = {e['key']: {real(str(v).split('.', 1)[0]) for c in e.get('condition') or [] if isinstance(c, list) and c[:1] == [3] and len(c) > 3 and c[1] in (1, 2, 3) for v in c[2:]} - {None} for e in events}  # one of two is enough
    picked = {e['key']: [str(v) for v in [*many(e.get('after_option')), *single(e, 2)]] for e in events}

    @functools.lru_cache(None)
    def past(key):
        """Every chapter that has happened before this one."""
        out, queue = set(), [key]
        while queue:
            now = queue.pop()
            fresh = {*waits.get(now, ()), *either.get(now, ()), *[v.split('.', 1)[0] for v in picked.get(now, ()) if '.' in v]} - out - {key}
            out |= fresh
            queue += fresh
        return out

    def starts(key):
        """What a chapter and those before it ask for that comes with time: {who or what: how much}, the first round."""
        got, first = {}, 0
        for row in (rows.get(k) or [] for k in {key, *past(key)}):
            first = max(first, next(iter(when(row)[0]), 0))
            for c in row:
                if isinstance(c, list) and len(c) > 3 and c[:2] in ([7, 1], [4, 1]):
                    got[tuple(c[:3])] = max(got.get(tuple(c[:3]), 0), c[3])
        return got, first

    def later(key, than):
        (mine, first), (theirs, other) = starts(key), starts(than)
        return all(mine.get(k, 0) >= v for k, v in theirs.items()) and (first > other or any(v > theirs.get(k, 0) for k, v in mine.items()))
    out = []
    for fork in events:
        ways = {str(c.get('key') or n): c for n, c in enumerate(fork.get('choices') or [], 1)}
        behind = {o: [e for e in events if (fork['key'], o) in needs(e['key'])] for o in ways}
        busy = [o for o in ways if behind[o]]
        rest = [o for o in ways if not behind[o]]
        if len(busy) != 1 or not rest or any(re.search('结束|到此|终止|收尾|不再', str(ways[o].get('leads') or '')) for o in rest):
            continue
        branch, said = behind[busy[0]], lambda o: ways[o].get('text') or o
        inside, others = {e['key'] for e in branch}, '”或“'.join(map(said, rest))
        waited = {k for e in branch for k in past(e['key'])}
        last = next((e for e in reversed(branch) if e['key'] not in waited), branch[-1])
        row = lambda way: f'[3, 3, "{fork["key"]}.{rest[0]}", "{way}"]'
        onward = [e for e in events if e['key'] not in inside and fork['key'] in past(e['key'])]
        meets = next((e for e in branch if set(waits[e['key']]) & inside and (not onward or any(real(ways[o].get('to')) == e['key'] for o in rest))), None)
        if meets:
            before = next(k for k in waits[meets['key']] if k in inside)
            out.append((meets, f'前一章“{name(next(e for e in events if e["key"] == before))}”只在“{name(fork)}”中选择“{said(busy[0])}”后发生，选择“{others}”时不会出现这一章及其后的剧情。' + (f'两种走法都要继续时，去掉 after，改写条件 {row(before)}。' if len(rest) == 1 else '各种走法都要继续时，在每一支的末尾打开同一个开关，以开关为条件。')))
        if last.get('when') != '由其他剧情引出':
            out += [(e, f'“{name(fork)}”中选择“{said(busy[0])}”后还有“{name(last)}”一章，这一章没有等待该章，可能抢先播放。请把好感线或最早时间定在“{name(last)}”之后。' + (f'也可以不写 after，在 condition 写 {row(last["key"])}。' if len(rest) == 1 else ''))
                    for e in onward if fork['key'] in waits[e['key']] and e.get('when') != '由其他剧情引出' and e['key'] in rows and last['key'] in rows and not later(e['key'], last['key'])]
    return out


def check(author, mod, row):
    """Every chapter is run through the writer's own rules without writing anything. [{event, problem}]"""
    from studio_agent import AgentError, is_number
    from studio_author import EVENT_KEYS
    from mod_check import SOCIAL
    from studio_logic import round_text, season_of, when
    out, draft = [], author._draft(mod)
    people = author._rows(draft.id, 'PersonCfg')
    doc, numbers, options, rows = draft.doc, {}, {}, {}
    events = row.get('events') or []
    say = lambda e, text: out.append({'event': e.get('title') or e['key'], 'key': e['key'], 'problem': text})
    lines = {}  # a chapter without dialogue still has a first line others may wait for

    def stand_in(name):
        lines[name] = 2 * 10 ** 9 + len(lines)
        return lines[name]
    for e in events:
        if not e.get('title'):
            say(e, '没有事件名称。')
        if not e.get('plot') and not e.get('change'):
            say(e, '尚未填写剧情。')
        if e.get('original') not in EMPTY:
            try:
                numbers[e['key']] = author._event_id(doc, e['original'], '原版事件')
            except AgentError as error:
                say(e, error.message)
        elif e.get('link') and str(e['link']) in doc['events']:
            numbers[e['key']] = e['link']  # already written: what it is like now is checked with the mod itself
        else:
            numbers[e['key']] = 15 * 10 ** 8 + len(numbers)  # a stand-in: looking for a free number takes longer than the check
            draft.put('events', numbers[e['key']], {'id': numbers[e['key']], 'title': e.get('title') or e['key'], 'talkId': [stand_in(e['key'])]})
        for n, c in enumerate(e.get('choices') or [], 1):
            options[f"{e['key']}.{c.get('key') or n}"] = 10 ** 9 + len(options)
    titles = {e.get('title'): e['key'] for e in events}

    def known(value, label):
        text = str(value)
        return numbers[text] if text in numbers else numbers[titles[text]] if not is_number(value) and titles.get(text) in numbers else author._event_id(doc, value, label + ' 指向的事件')
    doc['options'].update({str(v): {'id': v, 'content': '', 'talkId': [stand_in(k)]} for k, v in options.items()})
    doc['talks'].update({str(v): {'id': v, 'content': ''} for v in lines.values()})
    names = author.names(draft.id, doc)
    for e in events:
        for c in e.get('choices') or []:
            if c.get('to') and c['to'] not in numbers and c['to'] not in titles:
                say(e, f"选项“{c.get('text', '')}”接往的“{c['to']}”不在大纲里。")
        if e['key'] not in numbers or e.get('original') not in EMPTY:
            continue
        try:
            given = {k: e[k] for k in TRIGGER if e.get(k) not in EMPTY and k in EVENT_KEYS}
            made = author._trigger(draft, {**given, 'title': e.get('title') or e['key']}, numbers[e['key']], names, known, options)
            rows[e['key']] = made['condition']
            for text in author._one_sided(made):
                say(e, text)
            rounds = when(made['condition'])[0]
            off = [r for r in rounds if '假' in season_of(r)[1]]
            if made.get('mapId') in SCHOOL and made.get('type') in LESSONS and 0 < len(off) < len(rounds) and not re.search('假|补课|返校|集训', f"{e.get('title')}{e.get('plot')}{e.get('time')}"):
                say(e, f'地点为“{SCHOOL[made["mapId"]]}”，寒暑假也会触发，届时学校放假。内容发生在上课期间时，应排除寒暑假。写法：在 condition 中加 [2, 8, -1]。')
            kind, npc = SOCIAL.get(made.get('type')), str(made.get('npc') or '')
            person = people.get(npc) or {}
            if kind and npc and ((person.get('init') or [0])[0] if isinstance(person.get('init'), list) else 0) not in (2, 3, 4):
                say(e, f"“{person.get('name') or npc}”不可社交，“{kind}”不会触发。可改用事件按钮、来电、进出地点或遇到路人；自建人物可先用 save_person 设为可社交。")
            elif kind and len(when(made['condition'])[0] or ()) == 1:
                say(e, f'只在{round_text(when(made["condition"])[0][0])}这一个回合可以触发，未与该人物社交就会错过。请放宽时间，或改用必选事件按钮。')
        except AgentError as error:
            say(e, error.message)
        if e.get('then') not in EMPTY:
            try:
                known(e['then'], 'then')
            except AgentError as error:
                say(e, error.message)
    ways = {}  # {chapter: {(chapter with a choice, option)}} it cannot happen without
    def needs(key, seen=()):
        e = next((x for x in events if x['key'] == key), None)
        if e is None or key in seen:
            return set()
        if key not in ways:
            given = [str(v) for v in (e.get('after_option') if isinstance(e.get('after_option'), list) else [e.get('after_option')]) if isinstance(v, str) and '.' in v]
            before = [x if x in numbers else titles.get(x) for x in map(str, e['after'] if isinstance(e.get('after'), list) else [e['after']] if e.get('after') not in EMPTY else [])]
            ways[key] = {tuple(v.split('.', 1)) for v in given} | {w for b in [*before, *[v.split('.', 1)[0] for v in given]] if b for w in needs(b, (*seen, key))}
        return ways[key]
    for e, text in forks(events, titles, rows, needs):
        say(e, text)
    for e in events:  # both sides of one choice never happen in the same game
        for at in {a for a, _ in needs(e['key'])}:
            picked = sorted({o for a, o in needs(e['key']) if a == at})
            if len(picked) > 1 and len(e.get('after') if isinstance(e.get('after'), list) else ()) > 1:
                fork, waits = next(x for x in events if x['key'] == at), [str(v) for v in e['after']]
                words = [next((c.get('text') or o for c in fork.get('choices') or [] if c.get('key') == o), o) for o in picked]
                say(e, f"前置章分别接在“{fork.get('title') or at}”的不同选项（{'、'.join(words)}）之后，同一存档只会发生其中一章，这一章不会触发。任意一章发生过即可时，去掉 after，改写条件 [3, 1, \"{waits[0]}\", \"{waits[1]}\"]。")
    for e in events:  # a chapter that can only happen before the one it waits for never happens
        for before in e['after'] if isinstance(e.get('after'), list) else [e['after']] if e.get('after') not in EMPTY else []:
            key = str(before) if str(before) in numbers else titles.get(str(before))
            if key in rows and e['key'] in rows:
                early, late = when(rows[key])[0], when(rows[e['key']])[0]
                if early and late and late[-1] < early[0]:
                    say(e, f"最晚在{round_text(late[-1])}触发，早于前置的“{next(x.get('title') or x['key'] for x in events if x['key'] == key)}”（最早{round_text(early[0])}），不会触发。")
    return out
