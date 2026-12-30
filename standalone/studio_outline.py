"""Outlines: what a storyline tells, chapter by chapter, and what sets each chapter off in the game.

An outline lives beside the mod (StudentAgeStudio/outlines.json), so the author can read, reorder and rewrite it in the
editor, and whoever writes the chapters later works from the version the author agreed to. A chapter uses the same
fields as create_events. Once it is written it carries the number of its event (`link`); `marks` are the paragraphs of its
plot the author has ticked off beside the writing page, each with the line it begins in. Both are the editor's own business.

{id: {title, state, premise, tone, people, rules, events, next?}} — `next` is a changed version of a confirmed outline
that waits for the author's yes; until then the confirmed one stays in force.
"""
import contextlib
import functools
import json
import re
import sys
import traceback

TABLE, FILE = 'StoryOutlineCfg', 'StudentAgeStudio/outlines.json'
DRAFT, AGREED = '草稿', '已确认'
TEXT = {'key': 40, 'title': 200, 'when': 40, 'plot': 200000, 'gains': 200000, 'staging': 200000, 'change': 200000, 'note': 200000}  # nothing an author can write is ever cut
ANY = ('who', 'place', 'time', 'after', 'after_option', 'not_after', 'condition', 'chance', 'times', 'action', 'item', 'state_id', 'target', 'then', 'original')
TRIGGER = ('when', 'who', 'place', 'time', 'after', 'after_option', 'not_after', 'condition', 'chance', 'times', 'action', 'item', 'state_id', 'target')
HEAD = {'title': 200, 'premise': 200000, 'tone': 200000}
OWN = ('link', 'marks')  # an outline reads the same with or without them
READ_ONLY = ('written_as', 'differs', 'condition_says', 'time_says')  # what get_outline adds: it may come back and means nothing then
EMPTY = (None, '', [], {})


def _text(value, limit):
    if isinstance(value, (list, dict)):  # ["好感 +5", "信任 +1 份"], {"第一场": "……"}; an effect as an array stays one
        plain = not any(isinstance(v, (list, dict)) for v in (value.values() if isinstance(value, dict) else value))
        value = json.dumps(value, ensure_ascii=False) if not plain else '\n'.join(map(str, value) if isinstance(value, list) else (f'{k}：{v}' for k, v in value.items()))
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
    value = {**value, 'to': value['to'][0]} if isinstance(value.get('to'), list) and len(value['to']) == 1 else value
    return {k: _text(value.get(k), n) for k, n in (('key', 40), ('text', 2000), ('leads', 200000), ('to', 80)) if value.get(k) not in EMPTY}


def _marks(value):
    """[{key, text of the paragraph, at: its place, line: the dialogue it begins in, say: what that line said}]"""
    out, whole = {}, lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
    for m in value if isinstance(value, list) else ():
        if isinstance(m, dict) and _text(m.get('text'), 1) and _text(m.get('key'), 40):
            out.setdefault(_text(m['key'], 40), {'key': _text(m['key'], 40), 'text': _text(m['text'], 200000), **{k: int(m[k]) for k in ('at', 'line') if whole(m.get(k))}, **({'say': _text(m['say'], 80)} if m.get('say') else {})})
    return list(out.values())[:2000]


def chapter(value, taken=()):
    """One chapter in the form it is kept in. Every chapter gets a key of its own."""
    value = value if isinstance(value, dict) else {'title': value}
    out = {k: _text(value.get(k), n) for k, n in TEXT.items() if value.get(k) not in EMPTY}
    out.update({k: _plain(value[k]) for k in ANY if value.get(k) not in EMPTY})
    out.update({'then': out['then'][0]} if isinstance(out.get('then'), list) and len(out['then']) == 1 else {})
    choices = [c for c in map(_choice, value.get('choices') or [] if isinstance(value.get('choices'), list) else []) if c]
    if choices:
        out['choices'] = choices[:60]
    link = value.get('link')
    if isinstance(link, (int, float)) and link > 0:
        out['link'] = int(link)
    marks = _marks(value.get('marks'))
    if marks:
        out['marks'] = marks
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
    if row.get('helped'):  # an assistant has worked on it: only then the author is asked to agree to it
        out['helped'] = True
    if isinstance(row.get('next'), dict):
        out['next'] = {k: v for k, v in clean({**row['next'], 'next': None}).items() if k not in ('state', 'order', 'helped')}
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
            was, events = events, {}
            for value in given['events']:
                one = chapter(value, events)  # what has been written meanwhile counts, not what had been when this version was made
                events[one['key']] = {**{k: v for k, v in one.items() if k not in OWN}, **{k: was[one['key']][k] for k in OWN if was[one['key']].get(k)}} if one['key'] in was else one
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
        fields = [f for f in {**old[key], **new[key]} if f not in OWN and old[key].get(f) != new[key].get(f)]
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
    return {**{k: row[k] for k in ('title', 'state', 'premise', 'tone', 'people', 'rules') if row.get(k) not in EMPTY}, 'events': [{**{k: v for k, v in e.items() if k not in OWN}, **({'written_as': there(e)} if there(e) else {})} for e in events]}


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


def voiced(doc, e):
    """The same for a chapter that has words in it: 手动编写 on the outline page also makes the events of the chapters before the one it is about, and as long
    as nobody says anything in one of them it is still to be written, into that very event. `doc` needs the lines as well (`talks`); of a chapter that changes
    an original event `written` says enough."""
    event, says = written(doc, e), lambda t: bool(str((doc['talks'].get(str(t)) or {}).get('content') or '').strip())
    begins = (doc['events'].get(str(event)) or {}).get('talkId') if event else ()
    return event if event and (e.get('original') not in EMPTY or any(map(says, begins if isinstance(begins, list) else ())) or any(says(t) for t in doc['talks'] if str(t).isdigit() and int(t) // 1000 == event)) else 0


def orphaned(author, pid, events):
    """In words, the chapters whose events are being deleted."""
    return [f'大纲《{r["title"]}》中的“{e.get("title")}”一章仍在，会显示为尚未编写。不再需要时用 save_outline 写 outline={k}、remove=["{e["key"]}"]。' for k, r in rows(author, pid).items() for e in r['events'] if e.get('link') in events]


def brief(key, row, doc):
    done = sum(1 for e in row['events'] if voiced(doc, e))
    return {'id': int(key), 'title': row['title'], 'state': row['state'], 'chapters': len(row['events']), 'written': done, **({'waiting': True} if row.get('next') else {})}


def get(author, mod, outline=None, ahead=False):
    """get_outline: one outline in full, or the list of them. `ahead`: with what it takes to write the next chapter of an agreed one, for
    a program that writes them itself."""
    from studio_agent import AgentError
    project, doc = author._load(mod)
    found = rows(author, project['id'])
    key = pick(found, outline)
    if key is None:
        return {'outlines': [brief(k, r, doc) for k, r in sorted(found.items(), key=lambda x: x[1]['order'])], **({} if found else {'note': '本模组还没有大纲。'})}
    row = found[key]
    out = {**brief(key, row, doc), **told(row, doc=doc), **({'waiting': changes(row, row['next'])} if row.get('next') else {})}
    plan = called(author, doc, found, key)
    (apart_, around), say = _all_apart(author, project, doc, key, found, plan), _words(author, project['id'], plan)
    for e in out['events']:
        e.update({k: v for k, v in say(e).items() if v})
        if apart_.get(e['key']):
            e['differs'] = apart_[e['key']]
    left = next((e['key'] for e in row['events'] if not voiced(doc, e) and e.get('original') in EMPTY), None) if ahead and row['state'] == AGREED else None
    if left:
        import studio_chapter
        try:
            out['nextChapter'] = studio_chapter.pack(author, project['id'], key, left)
        except AgentError as error:  # its settings cannot be played: the check of the outline says so as well
            out['nextChapter'] = error.message
    done = any(e.get('written_as') for e in out['events'])
    return {**out, **({'differs': around} if around else {}), **({'note': ('differs 为写成的剧情与大纲不同的设置、选项与先后。以大纲为准时用 update_event、order_events 改事件；以事件为准时用 save_outline 写 from_events=true，一次更新全部章。' if around or any(apart_.values()) else '') + 'differs 不比较剧情梗概（plot、leads）与台词是否一致，需要读过事件后判断。'} if done else {})}


def _words(author, pid, plan):
    """What the numbers in a chapter say: its conditions and rounds in words."""
    from studio_agent import AgentError, Draft
    from studio_logic import logic, span_text, time_rows
    story, numbers, picks_ = plan
    names, draft = author.names(pid, story), Draft({'id': pid}, dict(story))
    know = lambda value, label: numbers[str(value).strip()] if str(value).strip() in numbers else author._event_id(story, value, label)

    def say(e):
        out, time = {}, e.get('time')
        try:
            out['condition_says'] = [logic().say('condition', c, names[0]) for c in author._demands(draft, {'condition': e.get('condition')}, names, know, picks_, '')]
            out['time_says'] = span_text(time_rows(time)) if isinstance(time, dict) and any(isinstance(time.get(k), int) for k in ('from', 'to', 'round')) else ''
        except AgentError:  # the check of the outline says what is wrong with it
            pass
        return out
    return say


def _all_apart(author, project, doc, key, found, plan=None):
    """({chapter: [where its event is another one than planned]}, [where the storyline as a whole is])."""
    from studio_agent import Draft
    draft, plan = Draft(project, {**doc}), plan or called(author, doc, found, key)
    return {e['key']: apart(author, draft, e, written(doc, e), found, plan=plan) for e in found[key]['events'] if written(doc, e) and e.get('original') in EMPTY}, _around(author, doc, project['id'], key, found)


def _bare(text):
    """“去看看” and “去看看。” are one choice."""
    return re.sub(r'<[^>]*>|[\W_]+', '', str(text or '')) or str(text or '').strip()


def called(author, doc, found, at, fresh=None, options=None):
    """How the chapters of one outline stand in the game: (the story, {key or title: event}, {“chapter.choice”: option}). A chapter that is no
    event yet and a choice the dialogue does not offer have a stand-in there, so that whatever hangs on them can be compared and named.
    `fresh`, `options`: {key: event} and {“key.choice”: option} of chapters that are being written in this very call."""
    from studio_agent import choices
    story, numbers, picks_ = {**doc, **{k: dict(doc[k]) for k in ('events', 'talks', 'options')}}, {}, {}

    def stand_in(table, base, row):
        ident = base + len(story[table])
        story[table][str(ident)] = {'id': ident, **row}
        return ident
    for k in [*[k for k in found if k != at], *[k for k in found if k == at]]:  # its own come last: every outline counts its chapters from c1
        for e in found[k]['events']:
            name, event = e.get('title') or e['key'], (fresh or {}).get(e['key'], 0) if k == at else 0
            event = event or stands_for(doc, e)
            if k == at:
                seen = doc if str(event) in doc['events'] else author._native(doc, event) if e.get('choices') and str(event) in author.store.catalog_rows('EvtCfg') else {}
                there = {_bare((seen['options'].get(str(o)) or {}).get('content')): o for t in author._chain(seen, event) for o in choices(seen['talks'][str(t)])} if e.get('choices') and seen else {}
                late = not event
                event = event or stand_in('events', 15 * 10 ** 8, {'title': f'{name}（尚未写成事件）', 'condition': [], 'talkId': [stand_in('talks', 2 * 10 ** 9, {'content': f'“{name}”的开头', 'roleIds': []})]})
                for n, c in enumerate(e.get('choices') or [], 1):
                    spelled = f"{e['key']}.{c.get('key') or n}"
                    o = (options or {}).get(spelled) or there.get(_bare(c.get('text'))) or stand_in('options', 10 ** 9, {'content': f'{name}.{c.get("text") or ""}（{"尚未写成事件" if late else "对话中没有"}）', 'talkId': [stand_in('talks', 2 * 10 ** 9, {'content': f'“{c.get("text") or ""}”之后', 'roleIds': []})]})
                    picks_.update({f'{head}.{tail}': o for head in (e['key'], e.get('title')) if head for tail in (c.get('text'), c.get('key') or str(n)) if tail})
            numbers.update({w: event for w in (e['key'], e.get('title')) if w and event})
    return story, numbers, picks_


def sentence(chapter, found):
    return f'“{chapter.get("title") or chapter["key"]}”与大纲不同：' + '；'.join(text for _, text in found) + '。'


def apart(author, draft, chapter, event, found, plan=None):
    """Where a written chapter is not what the outline says, in one sentence for the assistant."""
    out = differing(author, draft, chapter, event, found, plan)
    return [sentence(chapter, out)] if out else []


def differing(author, draft, chapter, event, found, plan=None):
    """[(which setting, what differs in words)]: its title, its settings, its choices and where they lead, what it gives. `extra`: what only the
    event has. `plan`: what `called` has found out about the outline of this chapter."""
    import studio_plot
    from studio_agent import NOTHING, AgentError, Draft, choices
    from studio_author import WHEN, listed
    from studio_logic import ALWAYS, chance, is_time, kind_text, logic, span_text, when
    doc, row = draft.doc, draft.doc['events'].get(str(event))
    if not row:
        return []
    at = next((k for same_ in (lambda e: e is chapter, lambda e: e == chapter) for k, r in found.items() if any(map(same_, r['events']))), None)
    story, numbers, picks_ = plan or called(author, doc, found, at, {chapter['key']: event})
    trial, names, out = Draft(draft.project, dict(story)), author.names(draft.id, story), []
    name, say = names[0], lambda rows_: '、'.join(logic().say('condition', c, names[0]) for c in rows_)
    know = lambda value, label: numbers[str(value).strip()] if str(value).strip() in numbers else author._event_id(story, value, label)

    def read(work):
        """What an unfinished outline does not say clearly is told by its own check."""
        try:
            return work()
        except AgentError:
            return None
    given = {k: chapter[k] for k in TRIGGER if chapter.get(k) not in EMPTY}
    if chapter.get('title') and str(row.get('title') or '').strip() not in ('', chapter['title'].strip()):
        out.append(('title', f'标题：大纲为“{chapter["title"]}”，事件为“{row["title"]}”'))
    # when, about whom, where
    kind, code, npc = given.get('when'), int(row.get('type') or 0), int(row.get('npc') or 0)
    led, place = not code and studio_plot.led(doc, event), code - 900 if 900 < code < 1000 else code - 800 if 800 < code < 900 else int(row.get('mapId') or 0)
    if kind in WHEN and kind_text({'type': WHEN[kind][0] + (code % 100 if WHEN[kind][0] in (800, 900) else 0)}) != kind_text(row):
        out.append(('when', f'触发时机：大纲为“{kind}”，事件为“{"由其他剧情引出" if led else kind_text(row)}”'))
    elif kind == '由其他剧情引出' and not led:
        out.append(('led', '触发时机：大纲为“由其他剧情引出”，目前没有剧情引出该事件'))
    elif kind == '新回合开始时' and led:
        out.append(('led', '触发时机：大纲为“新回合开始时”，事件由其他剧情引出'))
    needs = (WHEN.get(kind_text(row)) or (0, None))[1]
    if kind in WHEN and WHEN[kind][0] in (code, 800, 900) and needs in ('action', 'item', 'state', 'object', 'club'):
        label, table = {'action': ('行动', 'ActionCfg'), 'item': ('物品', 'ItemCfg / BookCfg'), 'state': ('状态', 'PersonStateCfg')}.get(needs, ('对象', ''))
        action = given.get('action')
        want = read(lambda: author._named(draft.id, 'ActionCfg', action.get('action') if isinstance(action, dict) else action, '行动') if needs == 'action' else author._object(trial, kind, given)[1])
        have = [r['id'] for _, r, _ in studio_plot.actions(author, draft.id, doc, event)] if needs == 'action' else [npc]
        if want and want not in have:
            out.append(('about', f'{label}：大纲为“{name(table, want) if table else want}”，事件为“{"、".join(str(name(table, v) if table else v) for v in have) or "未设置"}”'))
    elif given.get('who') not in EMPTY:
        want = read(lambda: author._speaker(story, given['who']))
        if want and want > 0 and want != npc:
            out.append(('who', f'人物：大纲为“{name("PersonCfg", want)}”，事件' + (f'为“{name("PersonCfg", npc)}”' if npc else '没有写')))
    elif npc and needs in (None, 'person', 'place'):
        out.append(('extra', f'人物：大纲没有写，事件为“{name("PersonCfg", npc)}”'))
    want = read(lambda: author._place(draft.id, given.get('place'))) if code not in (22, 70, 71) else place
    if want and want != place:
        out.append(('place', f'地点：大纲为“{name("MapCfg", want)}”，事件' + (f'为“{name("MapCfg", place)}”' if place else '没有写')))
    elif want == 0 and place and given.get('place') in EMPTY:
        out.append(('extra', f'地点：大纲没有写，事件为“{name("MapCfg", place)}”'))
    # what it waits for
    more_ = given.get('condition') if isinstance(given.get('condition'), list) else []
    parts = [{'time': given.get('time')}, *({k: [v]} for k in ('after', 'not_after', 'after_option') for v in listed(given.get(k))), *({'condition': [c]} for c in (more_ if any(isinstance(c, list) for c in more_) else [more_] if more_ else []))]
    theirs = [c for part in parts for c in read(lambda: author._demands(trial, {**part, 'who': given.get('who')}, names, know, picks_, '')) or []]
    mine = [c for c in row.get('condition') or [] if isinstance(c, list) and c]
    if when(mine)[0] != when(theirs)[0]:
        spans = [span_text(rows_) or '不限' for rows_ in (theirs, mine)]
        spans = spans if spans[0] != spans[1] else [say([c for c in rows_ if is_time(c)]) or '不限' for rows_ in (theirs, mine)]  # the same years, with and without the holidays
        out.append(('time', f'时间：大纲为{spans[0]}，事件为{spans[1]}'))
    own = [e for r in ([found[at]] if at else []) for e in r['events']]  # what other chapters say about the way here: `then` and `to`
    here = {w for w in (chapter['key'], chapter.get('title')) if w}
    options_ = {picks_.get(f"{e['key']}.{c.get('key') or n}") for e in own for n, c in enumerate(e.get('choices') or [], 1) if c.get('to') in here}
    ways = {numbers.get(e['key']) for e in own if any(t in here for t in _many(e.get('then')) if isinstance(t, str)) or any(c.get('to') in here for c in e.get('choices') or [])}
    alike = lambda c: (tuple(c[:2]), frozenset(c[2:])) if c[0] == 3 else tuple(c)
    rest = lambda rows_, than: [c for c in rows_ if not is_time(c) and c != ALWAYS and not studio_plot.luck(c) and not (code == 60 and c == [8, 1, npc]) and alike(c) not in {alike(x) for x in than}]
    behind = set(studio_plot.direct(doc, event))
    lack = [c for c in rest(theirs, mine) if not ((a := studio_plot.asked(c)) and (a[:2] == (1, True) and set(a[2]) & behind or a[:2] == (1, False) and not any(str(v) in doc['events'] for v in a[2])))]  # whoever waits for a choice in it waits for the event as well; a chapter that is no event yet shuts nothing out
    more = [c for c in rest(mine, theirs) if not ((a := studio_plot.asked(c)) and a[1] and set(a[2]) <= {1: ways, 2: options_}.get(a[0], set()))]
    for label, fits in (('前置', studio_plot.asked), ('好感', studio_plot.favor), ('条件', lambda c: not studio_plot.asked(c) and not studio_plot.favor(c))):
        less, plus = list(filter(fits, lack)), list(filter(fits, more))
        if less:
            instead = [c for c in filter(fits, rest(mine, theirs))]
            out.append(('condition', f'{label}：大纲为{say(less)}，事件' + (f'为{say(instead)}' if instead else '没有这一项')))
        elif plus:
            out.append(('extra', f'{label}：事件多出{say(plus)}'))
    share, odds = read(lambda: chance(given['chance'])) if 'chance' in given else None, studio_plot.odds(row)
    if share is not None and abs(share - odds) > 1e-6:
        out.append(('chance', f'概率：大纲为 {share * 100:g}%，事件为 {odds * 100:g}%'))
    elif 'chance' not in given and odds < 1:
        out.append(('extra', f'概率：大纲没有写，事件为 {odds * 100:g}%'))
    turns, has = read(lambda: author._times(given['times'])) if 'times' in given else None, row.get('maxcount')
    spelled = lambda n: '不限' if isinstance(n, int) and n >= 9999 else n
    if turns and turns != has:
        out.append(('times', f'次数：大纲为 {spelled(turns)}，事件为 {spelled(has)}'))
    elif 'times' not in given and isinstance(has, int) and has > 1:
        out.append(('extra', f'次数：大纲没有写，事件为 {spelled(has)}'))
    # its choices, and what comes after it
    chain = author._chain(doc, event)
    asks = {o: t for t in chain for o in choices(doc['talks'][str(t)])}
    offered, wanted = {o: doc['options'].get(str(o)) or {} for o in asks}, [c for c in chapter.get('choices') or [] if c.get('text')]
    known, texts = {_bare(c['text']) for c in wanted}, {_bare(r.get('content')) for r in offered.values()}
    lost, spot = [c['text'] for c in wanted if _bare(c['text']) not in texts], {asks[o] for o, r in offered.items() if _bare(r.get('content')) in known}
    new = [str(r.get('content') or o) for o, r in offered.items() if _bare(r.get('content')) not in known and (not wanted or asks[o] in spot or not spot)]
    quote = lambda texts_: '“' + '”“'.join(texts_[:6]) + '”'
    if lost and chain:
        out.append(('choices', f'选项：对话中没有大纲写明的{quote(lost)}' + (f'，另有{quote(new)}' if new else '')))
    elif new:
        out.append(('extra', f'选项：大纲没有写，对话中有{quote(new)}'))
    onward, real = studio_plot.next_ones(author, doc, event) if chain else [], lambda n: n and str(n) in doc['events']
    after = read(lambda: know(_many(chapter['then'])[0], '')) if chapter.get('then') not in (*NOTHING, []) else 0
    if real(after) and after not in onward:
        out.append(('then', f'结束后：大纲接着播放“{name("EvtCfg", after)}”，事件没有接上'))
    for e in own:  # said where it can be put right: at the event the choice of an earlier one should lead to
        for n, c in enumerate(e.get('choices') or [], 1):
            option = picks_.get(f"{e['key']}.{c.get('key') or n}")
            if c.get('to') in here and str(option) in doc['options'] and not _goes(author, doc, option, event):
                out.append(('leads', f'前置：大纲中由“{e.get("title") or e["key"]}”的选项“{c.get("text") or ""}”引出，事件没有等待这个选项'))
    loose = [t for t in onward if t != after and t not in {numbers.get(str(c.get('to') or '').strip()) for c in chapter.get('choices') or []}]
    if loose:
        out.append(('extra', f'结束后：大纲没有写，事件接着播放{quote([name("EvtCfg", t) for t in loose])}'))
    gives = [e for r in [*[doc['talks'][str(t)] for t in chain], *offered.values()] for f in ('effect', 'effect2') for e in r.get(f) or [] if isinstance(e, list) and len(e) > 3 and e[:2] in ([20, 1], [20, 22], [1, 1], [1, 22])]
    wanted = {(int(re.sub(r'[＋+\s]', '', v).replace('−', '-')), unit) for v, unit in re.findall(r'好感\s*([+＋−-]\s*\d+)\s*(份?)', chapter.get('gains') or '')}  # “+1 份” is as much as the grade gives
    short = sorted(v for v in wanted if v not in {(e[3], '份' if e[1] == 22 else '') for e in gives if e[0] == 20})
    if short:
        out.append(('gains', '收获：大纲写有好感 ' + '、'.join(f'{v:+d}' + f' {unit}' * bool(unit) for v, unit in short) + '，对话的效果中没有'))
    elif (chapter.get('gains') or '').strip().rstrip('。') == '无' and gives:
        out.append(('gains', f'收获：大纲写的是“无”，对话中有{"、".join(dict.fromkeys(logic().say("effect", e, name) for e in gives[:4]))}'))
    return out


def _goes(author, doc, option, target):
    """Whether an event comes because this option was chosen: it waits for it, for a line only heard behind it, or is brought up there."""
    import studio_plot
    from studio_agent import choices, ids
    way = lambda o: set(author._walk(doc, [t for f in ('talkId', 'talkId2') for t in ids((doc['options'].get(str(o)) or {}).get(f))]))
    beside = next((choices(r) for r in doc['talks'].values() if option in choices(r)), ())
    lines = way(option) - {t for o in beside if o != option for t in way(o)}
    waits = [a for c in doc['events'][str(target)].get('condition') or [] for a in [studio_plot.asked(c)] if a and a[1]]
    row = {'talks': {str(t): doc['talks'][str(t)] for t in lines}, 'options': {str(option): doc['options'][str(option)]}}
    return any(a[0] == 2 and option in a[2] or a[0] in (3, 30) and lines & set(a[2]) for a in waits) or bool(studio_plot.lit(row, target))


def _around(author, doc, pid, key, found):
    """Where a storyline as a whole is not what its outline says: another order, events without a chapter, chapters that have not been told their event."""
    from studio_agent import ids
    row, out, quote = found[key], [], lambda events: '、'.join(f'“{doc["events"][str(n)].get("title") or n}”' for n in events)
    mine, taken = [n for e in row['events'] for n in [written(doc, e)] if n], {written(doc, e) for r in found.values() for e in r['events']}
    line, stands = shelf(author, pid, doc, row), {n: f.get('name') for f in author._side(pid, 'EventFolderCfg').values() for n in ids(f.get('events'))}
    if any(stands.get(n) == line for n in mine):
        out += [f'“{doc["events"][str(n)].get("title") or n}”（{n}）不在剧情线“{line}”中' + (f'，目前在“{stands[n]}”' if n in stands else '') + '。用 organize_events 归入。' for n in mine if stands.get(n) != line]
    for f in author._side(pid, 'EventFolderCfg').values():
        there = [n for n in ids(f.get('events')) if str(n) in doc['events']]
        inside = [n for n in there if n in mine]
        if f.get('name') != row['title'] and (2 * len(inside) < max(len(there), 1) or any(r['title'] == f.get('name') for r in found.values())):
            continue
        if inside != [n for n in mine if n in inside]:
            out.append(f'先后：大纲为{quote([n for n in mine if n in inside])}，剧情线“{f.get("name")}”中为{quote(inside)}。')
        bare = {str(e.get('title') or '').strip(): e['key'] for e in row['events'] if not written(doc, e) and e.get('original') in EMPTY}
        for n in [n for n in there if n not in taken]:
            title = str(doc['events'][str(n)].get('title') or '').strip()
            out.append(f'“{title}”一章尚未对应到剧情线中的同名事件（{n}）。用 save_outline 写 events={json.dumps([{"key": bare[title], "link": n}], ensure_ascii=False)}。' if bare.get(title) else f'剧情线“{f.get("name")}”中的“{title or n}”（{n}）不在大纲中。应当列入时用 save_outline 加一章，写 link={n}。')
    return out


# ── an outline that follows what has been written ──
SCRIPT, SCRIPTS = 900, 9000  # letters of dialogue shown beside one chapter, and beside all of them


def _span_as_written(rows_):
    """(the time as a chapter says it, the rows about time it has no word for)."""
    from studio_logic import GRADES, grade_of, when
    seasons, holidays = {1: '春', 2: '夏', 3: '秋', 4: '冬', 5: '寒假', 6: '暑假'}, [c for c in rows_ if c[:2] == [2, 8]]
    dates = [c for c in rows_ if c not in holidays]
    rounds = when(dates)[0]
    if not dates or not rounds or len(rounds) == 61:
        return None, holidays
    if len(dates) == 1 and dates[0][:2] == [2, 3] and dates[0][3] in seasons:
        return {'year': dates[0][2], 'season': seasons[dates[0][3]]}, holidays
    first, last = grade_of(rounds[0]), grade_of(rounds[-1])
    if all(c[:2] == [1, 12] for c in dates) and rounds == [r for r in range(1, 62) if first <= grade_of(r) <= last]:
        return {'grade': [GRADES[first], GRADES[last]] if first != last else GRADES[first]}, holidays
    if rounds == list(range(rounds[0], rounds[-1] + 1)):
        return {'from': rounds[0], 'to': rounds[-1]}, holidays
    return None, rows_


def _as_written(author, doc, pid, event, e, keys, options):
    """The settings of a chapter as its event has them. `keys` {event: chapter}, `options` {option: “chapter.choice”} name what belongs to the same outline."""
    import studio_plot
    from studio_logic import ALWAYS, WHEN, is_time, kind_text
    row, name = doc['events'][str(event)], author.names(pid, doc)[0]
    code, npc, out = int(row.get('type') or 0), int(row.get('npc') or 0), {'title': str(row.get('title') or '').strip() or e.get('title')}
    kind = '由其他剧情引出' if not code and studio_plot.led(doc, event) else kind_text(row)
    if kind in WHEN:
        out['when'] = kind
    if (WHEN.get(kind) or (0, None))[1] in (None, 'person', 'place'):
        out['who'] = author._person_name(doc, npc) if npc > 0 else None
    place = code - 900 if 900 < code < 1000 else code - 800 if 800 < code < 900 else int(row.get('mapId') or 0)
    out['place'] = name('MapCfg', place) if place else None
    terms = [[int(v) if isinstance(v, float) and v == int(v) else v for v in c] for c in row.get('condition') or [] if isinstance(c, list) and c and c != ALWAYS and not studio_plot.luck(c) and not (code == 60 and c[:3] == [8, 1, npc])]
    out['time'], undated = _span_as_written([c for c in terms if is_time(c)])
    rest = []
    called_ = lambda n: keys.get(n) or (doc['events'].get(str(n)) or {}).get('title') or n
    waits = {'after': [], 'not_after': [], 'after_option': []}
    for c in [c for c in terms if not is_time(c)]:
        ask = studio_plot.asked(c)
        if ask and ask[0] == 1:
            found = [called_(n) for n in ask[2]]
            waits['after' if ask[1] else 'not_after'] += [found if len(found) > 1 else found[0]]
        elif ask and ask[:2] == (2, True) and len(ask[2]) == 1 and ask[2][0] in options:
            waits['after_option'].append(options[ask[2][0]])
        else:
            rest.append(c)
    out.update({k: (v[0] if len(v) == 1 and not isinstance(v[0], list) else v) if v else None for k, v in waits.items()}, condition=[*rest, *undated] or None)
    share, turns = studio_plot.odds(row), row.get('maxcount')
    out['chance'] = share if share < 1 else None
    out['times'] = None if not isinstance(turns, int) or turns < 2 else '不限' if turns >= 9999 else turns
    return out


def _choices_as_written(doc, chain, e):
    """The choices of a chapter with the words the dialogue has now; what the outline says about where they lead stays. Returns (choices, texts that are gone)."""
    from studio_agent import choices
    asks = {o: t for t in chain for o in choices(doc['talks'][str(t)])}
    text = {o: str((doc['options'].get(str(o)) or {}).get('content') or '').strip() for o in asks}
    said, taken = {}, set()
    for n, c in enumerate(e.get('choices') or []):
        hit = next((o for o in asks if o not in taken and _bare(text[o]) == _bare(c.get('text'))), None)
        if hit:
            said[n] = hit
            taken.add(hit)
    spot = {asks[o] for o in taken}
    left = [o for o in asks if o not in taken and (not spot or asks[o] in spot)]
    out, gone = [], []
    for n, c in enumerate(e.get('choices') or []):
        o = said.get(n) or (left.pop(0) if left else None)
        if o:
            out.append({**c, 'text': text[o]})
        else:
            gone.append(c.get('text') or c.get('key') or '')
    return [*out, *({'text': text[o]} for o in left)], gone


def followed(author, pid, given, ident):
    """`from_events`: the chapters (all that are written, or those named by key) say what their events say now, in the order of the storyline, and
    events of the storyline without a chapter get one. What is given beside it counts more. Returns (what to save, what was gone from the dialogue)."""
    from studio_agent import AgentError, choices, ids
    wanted = given.get('from_events')
    if wanted in (*EMPTY, False):
        return {k: v for k, v in given.items() if k != 'from_events'}, []
    doc, found = author._load(pid)[1], rows(author, pid)
    at = pick(found, ident if ident not in EMPTY else None)
    if at is None:
        raise AgentError('from_events 用于已有的大纲，请在 outline 中写明编号或标题。', code='bad_argument')
    base = found[at]
    row = patched({**base, **base['next']}, {'events': [], 'remove': given.get('remove') or []}) if base.get('next') else patched(base, {'events': [], 'remove': given.get('remove') or []})
    only, mine = None if wanted is True else [str(k) for k in _many(wanted)], {e['key']: e for e in row['events']}
    strange = [k for k in only or [] if k not in mine]
    if strange:
        raise AgentError(f'大纲中没有 key 为“{"、".join(strange)}”的章。现有：{"、".join(mine)}。', code='bad_argument')
    keys, taken = {written(doc, e): e['key'] for e in row['events'] if written(doc, e)}, {written(doc, e) for r in found.values() for e in r['events']}
    line = next((ids(f.get('events')) for f in author._side(pid, 'EventFolderCfg').values() if f.get('name') == shelf(author, pid, doc, row)), [])
    line = [n for n in line if str(n) in doc['events'] and author._own(doc, 'events', n)]
    if only is None:
        for n in [n for n in line if n not in taken]:
            key = next(k for i in range(1, 1000) for k in [f'c{i}'] if k not in mine and k not in keys.values())
            mine[key], keys[n] = {'key': key, 'link': n}, key
    chains = {n: author._chain(doc, n) for n in keys}
    options = {o: f'{keys[n]}.{c.get("key") or i}' for n in keys for texts in [{_bare((doc['options'].get(str(o)) or {}).get('content')): o for t in chains[n] for o in choices(doc['talks'][str(t)])}] for i, c in enumerate(_choices_as_written(doc, chains[n], mine[keys[n]])[0], 1) for o in [texts.get(_bare(c['text']))] if o}
    own, gone = {str(e.get('key')): e for e in given.get('events') or [] if isinstance(e, dict)}, []
    events = []
    for n, key in keys.items():
        if only is not None and key not in only:
            continue
        e = mine[key]
        picks_, lost = _choices_as_written(doc, chains[n], e)
        new = {'key': key, 'link': n, **_as_written(author, doc, pid, n, e, keys, options), 'choices': picks_ or None}
        gone += [f'“{new["title"]}”的选项“{w}”已不在对话中，从大纲去掉。' for w in lost]
        events.append({**new, **own.pop(key, {})})
    order = given.get('order')
    if not order and only is None:
        stands = {n: i for i, n in enumerate(line)}
        order = [keys[n] for n in sorted(keys, key=lambda n: stands.get(n, len(line)))]
        old = [e['key'] for e in row['events']]
        for i, key in enumerate(old):  # what is not written yet stays behind the chapter it stood behind
            if key not in order:
                order.insert(order.index(old[i - 1]) + 1 if i else 0, key)
    return {**{k: v for k, v in given.items() if k not in ('from_events', 'order')}, 'events': [*events, *own.values()], **({'order': order} if order else {})}, gone


def compared(author, doc, row, keys=None):
    """What each written chapter tells beside the lines of its event: only somebody who reads both can say whether they still fit."""
    from studio_agent import SEVERAL, choices, ids
    out, room = [], SCRIPTS
    for e in row['events']:
        event = written(doc, e)
        if not event or e.get('original') not in EMPTY or keys is not None and e['key'] not in keys:
            continue
        said = []
        for t in author._chain(doc, event):
            line = doc['talks'][str(t)]
            text = re.sub(r'<[^>]*>|\s+', ' ', str(line.get('content') or '')).strip()
            if text:
                said.append(f'{SEVERAL(author._person_name(doc, p) for p in ids(line.get("roleIds")) or [-1])}：{text}' + ''.join(f'【{(doc["options"].get(str(o)) or {}).get("content") or o}】' for o in choices(line)))
        script = '\n'.join(said)
        cut = min(SCRIPT, room)
        room -= min(len(script), cut)
        out.append({'key': e['key'], 'plot': e.get('plot') or '（未写）', **({'leads': {c.get('text') or '': c.get('leads') or '' for c in e['choices']}} if e.get('choices') else {}), 'script': script if len(script) <= cut else script[:cut] + f'……（共 {len(said)} 句，用 get_event 阅读全文）'})
    return out


# ── an outline in whatever form a program writes it ──
NOTHING_THERE = re.compile(r'\W*(?:无|没有|暂无|不设|none|null)(?:选项|选择|分支)?(?=\W|$)', re.I)
SAID_AS = {'who': ('name', 'person', '人物', '角色', '姓名', '名字'), 'part': ('role', 'arc', 'desc', 'description', 'change', '作用', '变化', '作用与变化'),  # what programs call the fields of the lists in an outline
           'text': ('option', 'choice', 'label', 'title', 'name', 'content', '选项', '文字'), 'leads': ('lead', 'result', 'outcome', 'consequence', 'desc', 'description', 'effect', '走向', '结果', '后果'), 'to': ('next', 'goto', 'next_event', '引出'), 'key': ('id', '代号')}
COUNTED = '[一二三四五六]|[1-6A-Fa-f①-⑥]'
MARKED = re.compile(f'(?:选项|选择|分支) ?(?:{COUNTED})(?: ?[（(]([^（()）]{{1,12}})[)）])? ?[：:] ?')  # “选项一（瞒）：”
LISTED = re.compile(MARKED.pattern.replace('[：:]', '[：:、.．，]?') + f'|(?:^|(?<=[\\s。；;，：:]))(?:(?:{COUNTED}) ?[.．、：:）)]|[①-⑥]|[-·•*](?= )) ?')  # “A.”, “- ” as well
OFFERS = re.compile('(选项|可选(?:项|择)?|(?<![他她它们]的)选择)(?:有|为|是|包括|分别)*(?:[两二三四2-4]个)?[：:] ?([^。\n]+)')
EITHER = re.compile('([^，。；！？\n]*?)(?:可以([^，。；]{1,16})，(?:你|玩家|主角)?(?:也|还|又)可以([^，。；]{1,16})|(?:选择?|决定)(?:是|要)?[“「]?([^，。；“”「」]{1,14}?)[”」]?，?(?:还是|或者?|或是)[“「]?([^，。；“”「」？]{1,14})[”」]?|要么([^，。；]{1,16})，要么([^，。；]{1,16}))(?=[，。；？\n]|$)')
PLAYER = re.compile('(?:(?:.{0,6}(?:你|玩家|主角))?(?:要|得|需要|必须|面临|来|去|自己|当场|这时|此时|最后|中途|结尾)*)')  # “他可以骑车，也可以走路” is no choice of the player


def _dealt(value, wanted):
    """An entry of a list as an object with these fields. What it calls by another name is found, what nobody knows stands with the words of the last field."""
    value, last = {**value}, wanted[-1]
    out = {k: next((value.pop(n) for n in (k, *SAID_AS[k]) if value.get(n) not in EMPTY), None) for k in wanted}
    more = [('' if k in SAID_AS[last] else f'{k}：') + _text(v, 2000) for k, v in value.items() if v not in EMPTY]
    out[last] = '；'.join([_text(out[last], 200000)] * bool(out[last]) + more)
    return {k: v for k, v in out.items() if v not in EMPTY}


def _choice_of(text, key=''):
    """“替她瞒着，关灯”: what stands on the option, and what comes of it. A single letter in front (“瞒：替她瞒着，关灯”) is what others call it by, a number is not."""
    clean_ = lambda t: re.sub(r'^[（(]([^（()）]*)[)）]$', r'\1', t.strip(' \n\t，,；;。、/／|'))
    text = clean_(text)
    if (mark := LISTED.match(text)) and text[mark.end():].strip():
        text, key = text[mark.end():], mark[1] or key
    hit = re.match(r'[“"「]?((?:.[，,])?[^：:，,。；;！？!?→（(”"」\n]+[！？!?]?)[”"」]?\s*(?:[：:，,。；;→\n]|——|->|(?=[（(])|$)\s*(.*)', text, re.S)
    head, rest = hit.groups() if hit else (text, '')
    if len(head.strip()) < 2 and rest:
        return _choice_of(rest, key or head.strip())
    return {**({'key': key.strip()} if key.strip() else {}), 'text': head.strip(), **({'leads': clean_(rest)} if clean_(rest) else {})}


def offered(text, signs=LISTED):
    """The choices a text tells of, as `choices` has them, or nothing where they cannot be told apart."""
    text = str(text or '').strip()
    marks, parts = list(signs.finditer(text)), []
    if len(marks) > 1:
        parts = [(text[m.end():n.start() if n else len(text)], m[1] or '') for m, n in zip(marks, [*marks[1:], None])]
        most = max(len([p for p in re.split('(?<=[。！？])', part) if p.strip()]) for part, _ in parts[:-1])  # behind the last one the plot may go on
        parts[-1] = ''.join(re.split('(?<=[。！？])', parts[-1][0].split('\n')[0])[:max(1, most)]), parts[-1][1]
    elif signs is LISTED:
        text = re.sub('^[^：:，。]{0,10}选[^：:，。]{0,6}[：:]', '', text).rstrip('。 ')
        ways = ('[\n；;]', '(?<=[）)]) ?[，,、]', ' ?(?:或者?|还是|/|／|[|]) ?', '、')
        parts = next((some for sign in ways for some in [[p for p in re.split(sign, text) if p.strip()]] if len(some) > 1 and (sign == ways[0] or all(len(p.strip()) < (9 if sign == '、' else 30 if '）' in p else 17) for p in some))), re.findall('[“「]([^“”「」]{1,20})[”」]', text))
        parts = [(p, '') for p in parts]
    out = [_choice_of(*part) for part in parts if part[0].strip(' \n，,；;。')]
    return out if 1 < len(out) < 7 and all(0 < len(c['text']) < 21 for c in out) else []


def hinted(plot):
    """([choices], the words nobody can read as such) of a plot that speaks of them: “选项：去修或卷回去”, “选项一……选项二……”, “可以替她瞒着，也可以劝她说开”."""
    plot, listed = str(plot or ''), None
    if found := offered(plot, MARKED):
        return found, ''
    for listed in OFFERS.finditer(plot):
        if found := offered(listed[2]):
            return found, ''
    hit = next((m for m in EITHER.finditer(plot) if PLAYER.fullmatch(m[1])), None)
    return ([_choice_of(re.sub('^(?:是|去选)', '', v)) for v in hit.groups()[1:] if v], '') if hit else ([], listed[2] if listed and listed[1] == '选项' else '')


def _lines(value):
    """Rules or people written as one text, one to a line, without the numbers in front of them."""
    some = [p.strip(' ；;') for p in str(value).split('\n') if p.strip(' ；;')]
    return [re.sub(r'^(?:[-·•*]|(?:\d{1,2}|[一二三四五六七八九十]{1,2})[.．、)）]|[①-⑳])\s*', '', p) for p in some] if len(some) > 1 else some


def worded(given):
    """What a program has sent for an outline, in the form it is kept in: lists that came as one text, objects that came as a sentence, fields under another
    name. Nothing it has written goes without a word: what cannot be read stays as it came, and `laid` or the check of the outline says so."""
    given = {**given}
    for k in ('people', 'rules', 'events', 'remove', 'order'):
        if isinstance(given.get(k), str) and given[k].strip()[:1] in ('[', '{'):
            with contextlib.suppress(ValueError):
                given[k] = json.loads(given[k])
    given.update({k: _text(given[k], 200000).replace('\n', '\n' if k == 'premise' else '、') for k in HEAD if isinstance(given.get(k), (list, dict))})
    if given.get('people') not in EMPTY:
        people = given['people']
        if isinstance(people, dict):
            people = [people] if {'who', *SAID_AS['who']} & set(people) else [{'who': k, 'part': v} for k, v in people.items()]
        people = [p for t in _lines(people) for p in re.split('[；;]', t) if p.strip()] if isinstance(people, str) else people
        said = lambda text: {k: v.strip(' ，,（()）') for k, v in zip(('who', 'part'), re.match(r'(?:\d{1,2}[.．、]|[-·•*]|[①-⑳])?\s*([^：:，,（(]*)[：:，,（(]?(.*)', text.strip(), re.S).groups()) if v.strip()}
        given['people'] = [_dealt(p, ('who', 'part')) if isinstance(p, dict) else said(str(p)) for p in people]
    if given.get('rules') not in EMPTY:
        rules = given['rules'] if isinstance(given['rules'], list) else [f'{k}：{_text(v, 200000)}' for k, v in given['rules'].items()] if isinstance(given['rules'], dict) else _lines(given['rules'])
        given['rules'] = [_text(r, 200000).replace('\n', '，') if isinstance(r, (dict, list)) else r for r in rules]
    given.update({k: [given[k]] for k in ('remove', 'order') if isinstance(given.get(k), (str, int))})
    if isinstance(given.get('events'), dict):
        given['events'] = [given['events']] if {'key', 'title', 'plot'} & set(given['events']) else [{'key': k, **v} if isinstance(v, dict) else {'key': k, 'plot': v} for k, v in given['events'].items()]
    if isinstance(given.get('events'), list):
        given['events'] = [_chapter_of(e) if isinstance(e, dict) else e for e in given['events']]
    return given


def _joined(row, keys):
    """What these chapters say about others, in names the check knows: “第一章”, “绞带、修机铺”, “绞带或修机铺”, and a choice by its words alone where only
    one chapter has it. What fits nothing stays as it is written, and the check names it."""
    import mod_advice
    events, bare_ = row['events'], lambda v: re.sub('^[《“"「]|[》”"」]$', '', v.strip())
    known, ways = {w: e['key'] for e in reversed(events) for w in (e.get('title'), e['key']) if w}, [(e['key'], str(n), c) for e in events for n, c in enumerate(e.get('choices') or [], 1)]

    def chapter_(text):
        hit = re.match('第 ?([0-9一二三四五六七八九十]{1,3}) ?章(?=$|[《“])', text)
        n = mod_advice.figure(hit[1]) if hit else 0
        return known.get(text) or (events[n - 1]['key'] if 0 < n <= len(events) else None)

    def choice_(text):
        head, tail = (text.split('.', 1) if '.' in text else re.fullmatch('(第 ?[0-9一二三四五六七八九十]{1,3} ?章|)[的中里]*(.*)', text).groups())
        n = re.match(f'(?:选项|选择|分支) ?({COUNTED})(?=$|[（(])', tail)
        n = n and str(next((s.index(n[1].lower()) + 1 for s in ('一二三四五六', '123456', 'abcdef', '①②③④⑤⑥') if n[1].lower() in s)))
        some = [(at, c.get('key') or i) for at, i, c in ways if (not head or at == chapter_(head)) and (i == n or tail in (c.get('text'), c.get('key')) or _bare(tail) == _bare(c.get('text')))]
        return '.'.join(some[0]) if len(some) == 1 else None

    def read(v, one):
        text = bare_(v)
        if text.isdigit() or text in known:
            return [v]
        if found := one(text):
            return [v if text.partition('.')[0] in known else found]
        for sign, any_ in (('或者?|/|／', True), ('[、，,；;]|以及|[和与及]', False)):
            parts = [one(bare_(p)) or bare_(p).isdigit() and bare_(p) for p in re.split(sign, v) if p.strip()]
            if len(parts) > 1 and all(parts):
                return [parts] if any_ else parts
        return [v]
    for e in [e for e in events if e['key'] in keys]:
        for k, one in (('after', chapter_), ('not_after', chapter_), ('then', chapter_), ('after_option', choice_)):
            now = [x for v in _many(e.get(k)) for x in (read(v, one) if isinstance(v, str) else [v])]
            if now != _many(e.get(k)):
                e[k] = now[0] if len(now) == 1 and isinstance(now[0], str) else now
        for c in e.get('choices') or []:
            c.update({'to': chapter_(bare_(c['to'])) or c['to']} if c.get('to') and c['to'] not in known else {})
    return row


def _chapter_of(e):
    """One chapter of `worded`."""
    e = {**e}
    if 'options' in e and 'choices' not in e:  # as create_events calls them
        e['choices'] = e.pop('options')
    e.update({k: None for k in (*ANY, 'exclude', 'after_line') if isinstance(e.get(k), str) and NOTHING_THERE.fullmatch(e[k])})
    e.update({k: e[k][0] for k in ('who', 'place', 'when') if isinstance(e.get(k), list) and len(e[k]) == 1})
    if isinstance(e.get('favor'), str) and (n := re.fullmatch('(?:好感度?|要求|达到|至少|不低于|大约|约|≥|>=|\\s)*(\\d{1,3})(?:分|点|左右|及?以上|\\s)*', e['favor'])):
        e['favor'] = int(n[1])
    if isinstance(e.get('times'), str) and re.fullmatch('(?:只|仅|每局|最多|触发|出现)*[一1] ?次', e['times'].strip()):
        e['times'] = None
    choices = e.get('choices')
    if choices in EMPTY:
        return e
    if isinstance(choices, dict):
        choices = [choices] if {'text', *SAID_AS['text']} & set(choices) else [{'text': k, **v} if isinstance(v, dict) else f'{k}：{_text(v, 2000)}' for k, v in choices.items()]
    if isinstance(choices, list) and len(choices) == 1 and isinstance(choices[0], str):
        choices = offered(choices[0]) or choices
    if isinstance(choices, str):
        choices = '无' if NOTHING_THERE.match(choices) else offered(choices) or choices
    e['choices'] = [_dealt(c, ('key', 'text', 'to', 'leads')) if isinstance(c, dict) else _choice_of(str(c)) for c in choices] if isinstance(choices, list) else choices
    return e


def fields(value):
    """A field nobody knows would be lost without a word: name it instead, those of all chapters at once."""
    from studio_agent import AgentError, near
    known, head = {*TEXT, *ANY, 'favor', 'gender', 'after_line', 'exclude', 'choices', 'link', *READ_ONLY}, {*HEAD, 'people', 'rules', 'events', 'remove', 'order', 'from_events'}
    wrong = sorted(set(value) - head)
    if wrong:
        raise AgentError(f'大纲没有“{"、".join(wrong)}”这一项。' + near(wrong[0], head, 1) + f'可用：{"、".join(sorted(head))}。')
    out = []
    for n, e in enumerate(value.get('events') or [], 1):
        if not isinstance(e, dict):
            raise AgentError(f'events 第 {n} 项应为对象，至少写 key、title、when 与 plot。')
        e.pop('storyline', None)  # the outline itself is the storyline
        wrong = sorted(set(e) - known)
        out += [f'第 {n} 章有无法识别的内容“{"、".join(wrong)}”。' + near(wrong[0], known, 1)] if wrong else []
    if out:
        raise AgentError(''.join(out) + f'可用：{"、".join(sorted(known - {*READ_ONLY}))}。')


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


def _tied(author, pid, e):
    """`link` as a number, a title or “无”."""
    from studio_agent import NOTHING, AgentError
    if 'link' not in e:
        return e
    if e['link'] in NOTHING:
        return {**e, 'link': None}
    doc = author._load(pid)[1]
    event = author._event_id(doc, e['link'], 'link 指向的事件')
    if not author._own(doc, 'events', event):
        raise AgentError(f'link 指向的“{e["link"]}”是原版事件。改写原版事件的一章写 original={event}。', code='bad_argument')
    return {**e, 'link': event}


def _spelled(author, pid, e):
    """Conditions in the words of the tools as rows. What asks for the story keeps its names: a chapter that is no event yet has nothing else."""
    from studio_agent import AgentError
    from studio_logic import logic
    names, out = author.names(pid, author._load(pid)[1]), []
    for c in e['condition'] if isinstance(e['condition'], list) else [e['condition']]:
        text = c if isinstance(c, str) else c[0] if isinstance(c, list) and len(c) == 1 and isinstance(c[0], str) else None
        try:
            out.append(c if text is None else next((r for r in logic().read('condition', text) if r[0] == 3), None) or author._worded('condition', text, names, 'condition '))
        except AgentError as error:
            raise AgentError(f'“{e.get("title") or e.get("key") or ""}”：{error.message}', code='bad_argument') from None
    return out


def usual(author, pid, e, doc=None):
    """One chapter in the words the outline page knows: 好感, sex, a line that was heard and unusual times become conditions there."""
    from studio_agent import AgentError, Draft
    from studio_logic import ANYTIME, time_rows, time_spec, when
    if isinstance(e, dict) and e.get('time') not in EMPTY and not isinstance(e['time'], dict):  # “初一” is a school year, not six rounds
        with contextlib.suppress(AgentError):  # one that contradicts itself stays as it is written: the check says so together with everything else
            e = {**e, 'time': None if str(e['time']).strip() in ANYTIME else time_spec(e['time'])}
    if isinstance(e, dict) and (isinstance(e.get('condition'), str) or isinstance(e.get('condition'), list) and any(isinstance(c, str) or isinstance(c, list) and len(c) == 1 and isinstance(c[0], str) for c in e['condition'])):
        e = {**e, 'condition': _spelled(author, pid, e)}
    page = lambda t: isinstance(t, dict) and bool(t) and set(t) <= {'grade', 'round', 'from', 'to', 'year', 'season'} and all(isinstance(t[k], int) for k in ('round', 'from', 'to') if k in t) and not any(isinstance(t.get(k), list) for k in ('season', 'year'))
    if not isinstance(e, dict) or not {'favor', 'gender', 'after_line', 'exclude'} & set(e) and (e.get('time') in EMPTY or page(e['time'])):
        return e
    e, more, doc = {**e}, [], doc or author._load(pid)[1]
    try:
        time, rows_ = e.get('time'), None
        with contextlib.suppress(AgentError):
            rows_ = time_rows(time) if time not in EMPTY and not page(time) else None
        if rows_ is not None:
            off = [r for r in rows_ if r[:2] == [2, 8]]
            rounds = when([r for r in rows_ if r not in off])[0]
            bare = {k: v for k, v in time.items() if k != 'holiday'} if isinstance(time, dict) else None
            e['time'] = bare if page(bare) else {'from': rounds[0], 'to': rounds[-1]} if rounds and rounds == list(range(rounds[0], rounds[-1] + 1)) else {}
            more += off if e['time'] else rows_
        for key in ('favor', 'gender', 'after_line'):
            if e.get(key) not in EMPTY:
                more += author._demands(Draft({'id': pid}, doc), {key: e[key], 'who': e.get('who')}, author.names(pid, doc), lambda v, label: author._event_id(doc, v, label), {}, '')
        if e.get('favor') not in EMPTY and e.get('condition'):  # “无” as well: the number that was there goes
            liked = [c[2] for c in author._liked(doc, e['favor'], author._speaker(doc, e.get('who')), True)]
            e['condition'] = [c for c in e['condition'] if not (isinstance(c, list) and c[:2] == [7, 1] and c[2:3] and c[2] in liked)]
        if e.get('exclude') not in EMPTY:
            e['not_after'] = [*(e.get('not_after') if isinstance(e.get('not_after'), list) else [e['not_after']] if e.get('not_after') not in EMPTY else []), *(e['exclude'] if isinstance(e['exclude'], list) else [e['exclude']])]
    except AgentError as error:
        raise AgentError(f'“{e.get("title") or e.get("key") or ""}”：{error.message}', code='bad_argument') from None
    for key in ('favor', 'gender', 'after_line', 'exclude'):
        e.pop(key, None)
    if e.get('time') == {}:  # all of it stands in the conditions now: whatever a chapter had here before goes
        e['time'] = None
    if more:
        e['condition'] = [*[c for c in e.get('condition') or [] if c not in more and not (isinstance(c, list) and c[:3] in [m[:3] for m in more if m[:2] == [7, 1]])], *more]
    return e


def beside(there, e):
    """A few fields for a chapter that exists, with whatever they are read together with: whom 好感 is about, and the conditions that stay."""
    from studio_logic import is_time
    if not there or not {'favor', 'gender', 'after_line', 'exclude', 'time'} & set(e):
        return e
    holiday = isinstance(e.get('time'), dict) and 'holiday' in e['time']
    kept = [c for c in there.get('condition') or [] if not ('time' in e and is_time(c) and (holiday or c[:2] != [2, 8]))]
    return {**{k: there[k] for k in ('who', 'not_after') if there.get(k) not in EMPTY}, 'condition': kept, **e}


def _heard(author, doc, there, e, heard):
    """What the words of one chapter hold: its person out of “罗晓纯（女主）” or “罗晓纯、梁超杰”, its choices out of the plot when nobody has listed them. `there`: the
    chapter as it is kept already, `heard`: takes what somebody should know about it."""
    from studio_agent import AgentError
    title = f'“{e.get("title") or there.get("title") or e.get("key") or ""}”'

    def person(name):
        with contextlib.suppress(AgentError):
            return author._speaker(doc, name) > 0
    if isinstance(e.get('who'), (str, list)) and not person(e['who']):
        some = [p for p in ([*e['who']] if isinstance(e['who'], list) else re.split('[、，,；;/（(]|[和与]', e['who'])) if str(p).strip() and person(p)]
        e = {**e, 'who': some[0]} if some else e
        heard += [f'{title}的 who 只能写一位，已取“{some[0]}”。'] if len(some) > 1 else []
    asked, new = e.get('choices'), not any(x.get(k) for x in (e, there) for k in ('link', 'original', 'choices'))  # a chapter that is written has the choices its dialogue has
    if isinstance(asked, str):  # “无” is an answer; anything else nobody could read goes to the plot, where whoever writes the chapter sees it and the check finds it
        return {**e, 'choices': None} if asked == '无' else {**{k: v for k, v in e.items() if k != 'choices'}, 'plot': '\n'.join(filter(None, (_text(e.get('plot') or there.get('plot'), 200000), '选项：' + asked)))}
    if new and e.get('plot') and (found := hinted(_text(e['plot'], 200000))[0]):
        heard.append(f'{title}的选项已按剧情中的文字写入 choices：{json.dumps(found, ensure_ascii=False)}。补上 leads；不是选项时写 choices="无"。')
        return {**e, 'choices': found}
    return e


def _strange(base, title, given):
    """Whether what is to be saved under the number of this outline is another one: another title, and not one of its chapters. Programs count their chapters from
    c1 every time, so the same key alone does not make it the same chapter."""
    import studio_chapter
    old = {e['key']: e for part in (base, base.get('next') or {}) for e in part.get('events') or []}
    name, told = lambda v: str(v or '').strip().strip('《》'), lambda e: studio_chapter.pairs(' '.join(_text(e.get(k), 4000) for k in ('title', 'plot', 'change')))
    if name(title) in ('', name(base['title']), name((base.get('next') or {}).get('title'))) or not old or not given.get('events') or {*map(str, given.get('remove') or [])} & {*old}:
        return False
    same = lambda e, o: not name(e.get('title')) or name(e.get('title')) == name(o.get('title')) or 3 * len(told(e) & told(o)) >= len(told(e))
    return not any(e.get('link') or (str(e.get('key') or '') in old and same(e, old[str(e['key'])])) or name(e.get('title')) and any(name(e['title']) == name(o.get('title')) for o in old.values()) for e in given['events'])


def laid(author, pid, given, ident=None):
    """(number, version before, version after) of what someone wants to save. Nothing is written yet."""
    from studio_agent import AgentError
    ident, given = whole(ident, given)
    given = worded(given)
    fields(given)
    given, found = followed(author, pid, given, ident)[0], rows(author, pid)
    apart_, heard = [(e.get('key') or e.get('title'), str(x)) for e in given.get('events') or [] for x in _many(e.get('exclude'))], []
    base = found[pick(found, ident)] if found and ident not in EMPTY else {}
    if given.get('events'):
        there, doc, done, wrong = {e['key']: e for e in (base.get('next') or base).get('events') or []}, author._load(pid)[1], [], []
        for e in given['events']:
            old = there.get(str(e.get('key') or ''), {})
            try:
                done.append(usual(author, pid, _tied(author, pid, beside(old, _heard(author, doc, old, e, heard))), doc))
            except AgentError as error:  # of all chapters at once
                wrong.append(error.message)
        if wrong:
            raise AgentError('\n'.join(wrong), code='bad_argument')
        given = {**given, 'events': done}
    if base and _strange(base, given.get('title'), given):
        raise AgentError(f'编号 {pick(found, ident)} 是已有的大纲《{base["title"]}》（{len(base["events"])} 章），与这次提交的《{given["title"]}》没有相同的章，没有保存，原来的大纲不变。新的一份大纲不写 outline，再次提交即可；要改写《{base["title"]}》时，各章沿用原来的 key 与标题，不要的章写进 remove。', code='exists')
    if not found and ident not in EMPTY and given.get('events'):  # there is none to change yet: it is the name of this one
        ident, given = None, {'title': str(ident).strip().strip('《》'), **given}
    key = pick(found, ident) if ident not in EMPTY else None
    if key is None:
        if not given.get('events'):
            raise AgentError('没有收到章节，大纲尚未提交。请把每一章写成 events 中的一项，至少写 key、title、when 与 plot，不要写成一段文字；大纲的标题写在 title 中。' + ('修改已有大纲时在 outline 中写明编号。' if found else ''), code='bad_argument')
        same_ = next((k for k, r in found.items() if str(given.get('title') or '').strip().strip('《》') == str(r.get('title') or '').strip().strip('《》') != ''), None)
        if same_:
            raise AgentError(f'已有大纲《{found[same_]["title"]}》（编号 {same_}），没有重复新建。修改它时写 outline={same_}；确实需要另一份时换一个标题。', code='exists')
        given = {**given, 'title': str(given.get('title') or '').strip() or '未命名大纲'}
        key = str(max([int(k) for k in found] or [0]) + 1)
        return key, None, _read_as(clean(given, key), {}, given, heard, apart_)
    before = found[key]
    now = {**before, **before['next']} if before.get('next') else before
    return key, before, _read_as(patched(now, {**given, 'order': None, 'remove': _called(now, given, 'remove')}), now, given, heard, apart_)


def _called(row, given, field):
    """The keys of the chapters `remove` or `order` names, by key or title. One that is not there is no slip to pass over."""
    from studio_agent import AgentError
    titles = {w: e['key'] for e in reversed(row['events']) for w in (e.get('title'), e['key']) if w}
    asked = [p for v in map(str, given.get(field) or []) for p in ([v] if v in titles else [p.strip('《》“”') for p in re.split('[、，,；;\\s]+', v) if p])]
    lost = [v for v in asked if v not in titles]
    if lost:
        raise AgentError(f'{field} 中的“{"、".join(lost)}”不是《{row["title"]}》的章。现有：{"、".join(f"“{e.get("title") or ""}”（{e["key"]}）" for e in row["events"])}。', code='bad_argument')
    return [titles[v] for v in asked]


def _read_as(row, before, given, heard, pairs):
    """`row` in the order that is wanted, with the chapters this call has written read as they are meant. What was `heard` in their words travels along until
    `tie` hands it on."""
    old, order = {e['key']: e for e in before.get('events') or []}, _called(row, given, 'order')
    row = patched(row, {'order': order}) if order else row
    row = _shut(_joined(row, {e['key'] for e in row['events'] if e != old.get(e['key'])}), pairs)
    return {**row, 'heard': heard} if heard else row


def _shut(row, pairs):
    """`exclude` between two chapters: each of them is over when the other one has happened."""
    by = {w: e for e in reversed(row['events']) for w in (e.get('title'), e['key']) if w}
    for a, b in pairs:
        if a in by and b in by and by[a] is not by[b] and not {by[a]['key'], by[a].get('title')} & {str(v) for v in _many(by[b].get('not_after'))}:
            by[b]['not_after'] = [*_many(by[b].get('not_after')), by[a]['key']]
    return row


def put(author, pid, key, before, row, **more):
    """Write one outline, on top of what others may have changed in it meanwhile."""
    return author._save_tables(pid, {TABLE: {'set': {key: {**row, 'id': int(key), 'helped': True}}, 'remove': [], **({'base': {key: {**before, 'id': int(key)}}} if before else {})}}, more)


def tie(author, doc, pid, at, row, before=None):
    """A new chapter whose event exists already is tied to it when there is only one of that title, in this storyline or in none. Returns (what was
    tied, how `laid` has read something and chapters somebody has to decide about), both in words."""
    from studio_agent import ids
    found, heard = rows(author, pid), row.pop('heard', [])
    old, shelf = {e['key'] for part in (before or {}, (before or {}).get('next') or {}) for e in part.get('events') or []}, {n: str(f.get('name') or '') for f in author._side(pid, 'EventFolderCfg').values() for n in ids(f.get('events'))}
    taken, titles = {e['link'] for r in (*found.values(), row) for e in r['events'] if e.get('link')}, {}
    for n in doc['_own'].get('events', ()):
        titles.setdefault(str((doc['events'].get(n) or {}).get('title') or '').strip(), []).append(int(n))
    there = {e['key']: [n for w in dict.fromkeys((str(e.get('title') or '').strip(), e['key'])) if w for n in titles.get(w, ()) if n not in taken] for e in row['events'] if not e.get('link') and e.get('original') in EMPTY}
    shelves = [shelf[n] for hits in there.values() for n in hits if n in shelf]
    mine = {row['title'], *(shelf[e['link']] for e in row['events'] if e.get('link') in shelf), *(s for s in shelves if shelves.count(s) > 1 and not any(r['title'] == s for k, r in found.items() if k != at))}  # a storyline may have another name than its outline
    tied, loose = [], []
    for e in row['events']:
        hits, title = there.get(e['key']) or [], e.get('title') or e['key']
        inside = [n for n in hits if shelf.get(n) in mine] or [n for n in hits if n not in shelf]
        if len(inside) == 1 and e['key'] not in old:
            e['link'] = inside[0]
            tied.append(f'“{title}”已对应到现有的事件（{inside[0]}）。')
        elif hits:
            where = '、'.join(f'{n}' + (f'（剧情线“{shelf[n]}”）' if n in shelf else '') for n in hits[:4])
            loose.append(f'“{title}”一章没有对应到事件，模组中有同名事件 {where}。是同一段剧情时写 events={json.dumps([{"key": e["key"], "link": inside[0] if len(inside) == 1 else hits[0]}], ensure_ascii=False)}。')
    return tied, heard + loose


def settled(before, row, agreed=False):
    """(an outline as it is kept, whether a new version of it waits beside it). What the author has agreed to is not changed behind their back;
    which event a chapter has become is no part of that."""
    if not before or before['state'] != AGREED or agreed:
        return {**{k: v for k, v in row.items() if k != 'next'}, 'state': AGREED if agreed else DRAFT}, False
    links, waits = {e['key']: e.get('link') for e in row['events']}, bool(changes(before, row))
    now = lambda e: links.get(e['key'], e.get('link'))
    same = [{**{k: v for k, v in e.items() if k != 'link' and (k != 'marks' or now(e) == e.get('link'))}, **({'link': now(e)} if now(e) else {})} for e in before['events']]
    return {**{k: v for k, v in before.items() if k != 'next'}, 'events': same, **({'next': {k: v for k, v in row.items() if k not in ('state', 'order', 'next')}} if waits else {})}, waits


def _onward(mod, key, row, doc, confirmed, problems, found):
    """The next step after an outline has been saved, with a call that can be made as it stands."""
    import mod_advice
    first = next((e for e in row['events'] if not voiced(doc, e) and e.get('original') in EMPTY), None)
    write = f'接着写第 {row["events"].index(first) + 1} 章：' + mod_advice.call('create_events', mod=mod, storyline=row['title'], events=[{'key': first['key'], 'script': '……'}]) if first else ''
    better = '，'.join([*['改好 problems 中的问题'] * bool(problems), *['照 fix 修改'] * any(fields for _, _, fields in found), *['改写 advice 中没有现成写法的几处，作者原话要求如此的保留'] * any(not fields for _, _, fields in found)])
    if confirmed:
        return '。'.join([*['先' + better] * bool(better), *[write or '各章都已写成事件'], '']) + ('每章写好后自动对应到大纲。' if write else '')
    return (f'先{better}，再请用户确认大纲。' if better else '请用户确认大纲，确认后再开始编写。') + (f'用户确认后，或已经要求直接写时：{mod_advice.call("save_outline", mod=mod, outline=int(key), confirmed=True)}，{write}。' if write else '')


def save(author, mod, outline, ident=None, confirmed=False, told=None):
    """save_outline. An outline the author has agreed to is not changed behind their back: the new version waits beside it. `told`: what an AI
    program has been given in this conversation; how the original would make the outline is said once for each."""
    import mod_advice
    project, doc = author._writable(mod)
    pid, follows = project['id'], (outline or {}).get('from_events') not in (*EMPTY, False)
    lost = followed(author, pid, *reversed(whole(ident, outline)))[1] if follows else []
    key, before, row = laid(author, pid, outline, ident)
    tied, loose = tie(author, doc, pid, key, row, before)
    asked = [str(e.get('key') or '') for e in whole(ident, outline)[1].get('events') or [] if isinstance(e, dict)]
    renamed = {e.get('title') or e['key']: e['key'] for e in row['events'] if e['key'] not in asked and not any(e['key'] == o['key'] for o in (before or {}).get('events') or [])}
    problems, mark, found = check(author, pid, row), f'大纲 {pid} {key}', []
    if not follows and mark not in (told or ()):
        try:
            found = habits(author, pid, row)
        except Exception:  # whatever goes wrong with a piece of advice is no reason not to save
            traceback.print_exc(file=sys.stderr)
        if found and told is not None:
            told.add(mark)
    row, waits = settled(before, keyed(row), confirmed)  # names of chapters become their keys: a chapter may be renamed later
    out = put(author, pid, key, before, row, id=int(key), title=row['title'], state=row['state'], **({'waiting': True} if waits else {}))
    project, doc = author._load(mod)
    apart_, around = ({}, []) if waits else _all_apart(author, project, doc, key, rows(author, pid))
    differs = [*[d for found in apart_.values() for d in found], *around]  # what is written already does not change by itself
    loose, seen = [*lost, *loose], confirmed and not asked  # nothing but a yes: the author has read these settings and agreed to them
    if follows:
        out['compare'] = compared(author, doc, {**row, **(row.get('next') or {})} if waits else row)
        out['compareNote'] = '设置、选项与先后已按写成的事件更新。plot、leads 与 premise、people、rules 不会自动改写：逐章对照 script（台词，【】为选项），把不符的写进 events 再保存一次，新加的章补写 plot。'
    return {**out, **({'keys': renamed} if renamed else {}), **({'linked': tied} if tied else {}), **({'problems': problems} if problems else {}), **({'notes': loose} if loose else {}), **({'differs': differs, 'differsNote': '已写成的事件不会随大纲改变。以大纲为准时用 update_event、order_events 改事件；以事件为准时写 from_events=true，一次更新大纲。'} if differs else {}),
            **({'advice': [what for _, what, _ in found]} if found else {}), **({'fix': mod_advice.call('save_outline', mod=mod, outline=int(key), events=fix, **({'confirmed': True} if confirmed and not waits and not seen else {}))} if (fix := patches(found, row)) else {}),  # “write it at once” holds for what is mended as well
            'next': '这份大纲已经确认过，修改内容在大纲页等待作者确认，确认前仍以原来的版本为准。' if waits else _onward(mod, key, row, doc, confirmed, problems, [] if seen else found) + ('作者确认的就是现有的设置，advice 供参考：照 fix 修改时，改动在大纲页等待作者确认。' if seen and found else '')}


def meant(found, e, storyline=''):
    """(outline, chapter) that an event which is being written stands for, or nothing. In the storyline of the outline its key
    or its title is enough; an event of another storyline may be called “letter” or “尾声” as well without being that chapter."""
    own, title, key = str(e.get('storyline') or storyline or '').strip().strip('《》'), str(e.get('title') or '').strip(), str(e.get('key') or '')
    hits = []
    for at, row in found.items():
        for part in (row, row.get('next') or {}):
            for c in part.get('events') or []:
                name, sign = bool(title) and title == c.get('title'), bool(key) and key == c['key']
                if name and sign or (name or sign) and (own == row['title'] or not own) or name and own not in {r['title'] for r in found.values()}:
                    hits.append((2 * name + sign + 4 * (own == row['title']), at, c))
    best = [h for h in hits if h[0] == max(x[0] for x in hits)]
    return best[0][1:] if len({(at, c['key']) for _, at, c in best}) == 1 else None


def _many(value):
    return value if isinstance(value, list) else [] if value in EMPTY else [value]


def keyed(row):
    """The chapters with every word on another one in one form: its key, and “key.choice” for what is chosen in it, whichever way it was called."""
    events, by = row.get('events') or [], {}
    for tails in (lambda e, c, n: (c.get('text'), f"{c.get('key') or n}"), None):  # keys and titles last: they say most
        for e in reversed(events):
            for head in (h for h in (e.get('title'), e['key']) if h):
                by.update({f'{head}.{t}': f"{e['key']}.{c.get('key') or n}" for n, c in enumerate(e.get('choices') or [], 1) for t in tails(e, c, n) if t} if tails else {head: e['key']})

    def turn(v):
        if isinstance(v, dict):
            return by.get(f'{v.get("event")}.{v.get("text")}', v)
        return by.get(v.strip(), v) if isinstance(v, str) else [turn(x) for x in v] if isinstance(v, list) else v
    return {**row, 'events': [{**e, **{k: turn(e[k]) for k in ('after', 'after_option', 'not_after', 'then') if e.get(k) not in EMPTY}, **({'condition': [[*c[:2], *map(turn, c[2:])] if isinstance(c, list) and c[:1] == [3] else c for c in e['condition']]} if isinstance(e.get('condition'), list) else {}),
                                **({'choices': [{**c, 'to': turn(c['to'])} if c.get('to') else c for c in e['choices']]} if e.get('choices') else {})} for e in events]}


def reached(row, e):
    """A chapter with the choices that lead to it: `to` at an earlier one says as much as its own `after_option`, as long as it does not
    name anything else that has to come before it."""
    here = {w for w in (e['key'], e.get('title')) if w}
    waits = e.get('after_option') not in EMPTY or any(isinstance(c, list) and c[:1] == [3] and len(c) > 2 and type(c[1]) in (int, float) and c[1] > 0 for c in _many(e.get('condition'))) or any(t in here for x in row['events'] for t in _many(x.get('then')) if isinstance(t, str))
    from_ = [] if waits else [(x, c.get('key') or str(n)) for x in row['events'] for n, c in enumerate(x.get('choices') or [], 1) if c.get('to') in here]
    if not 0 < len(from_) < 3 or any(v not in {w for x, _ in from_ for w in (x['key'], x.get('title'))} for v in _many(e.get('after')) if not isinstance(v, (list, dict))) or any(isinstance(v, (list, dict)) for v in _many(e.get('after'))):
        return e
    ways = [f'{x["key"]}.{c}' for x, c in from_]
    return {**e, 'after_option': [ways] if len(ways) > 1 else ways[0]}


def shelf(author, pid, doc, row):
    """The storyline the events of an outline stand in: the one that has most of them already, else one of its name."""
    from studio_agent import ids
    there = {written(doc, e) for e in row['events']} - {0}
    name, n = max(((f.get('name'), len(there & set(ids(f.get('events'))))) for f in author._side(pid, 'EventFolderCfg').values()), key=lambda x: x[1], default=('', 0))
    return name if n else row['title'] if row['title'] != '未命名大纲' else ''


def joins(author, doc, found, chapters, idents):
    """[(event, option or None, new event)]: chapters written earlier after which the outline plays one of those that are being made now."""
    import studio_plot
    from studio_agent import choices
    for n, (of, chapter) in chapters.items():
        here = {w for w in (chapter['key'], chapter.get('title')) if w}
        for x in found[of]['events']:
            event = written(doc, x)
            if not event or event in idents or not author._own(doc, 'events', event):
                continue
            chain = author._chain(doc, event)
            if any(t in here for t in _many(x.get('then')) if isinstance(t, str)) and chain and not {*studio_plot.next_ones(author, doc, event)} - {idents[n]}:
                yield event, None, idents[n]
            asked = {_bare((doc['options'].get(str(o)) or {}).get('content')): o for t in chain for o in choices(doc['talks'][str(t)])} if chapter.get('when') == '由其他剧情引出' else {}
            for c in x.get('choices') or []:
                option = asked.get(_bare(c.get('text'))) if c.get('to') in here else None
                if option and not any(isinstance(e, list) and e[:2] == [50, 100] and e[2:] != [idents[n]] for e in doc['options'][str(option)].get('effect') or []):
                    yield event, option, idents[n]


def placed(row, e, doc, coming=()):
    """The settings of a chapter with those chapters of its outline that are written already named by the number of their event,
    and their choices by event and words. Every outline counts its chapters from c1: outside of it a key says nothing.
    `coming`: the keys of chapters that are written in the same call."""
    row = keyed(row)
    e = next((x for x in row['events'] if x['key'] == e['key']), e)
    by = {k: c for c in reversed(row['events']) for k in (c.get('title'), c['key']) if k}

    def there(value):
        c = by.get(value) if isinstance(value, str) else None
        if c is None and isinstance(value, str) and '.' in value:
            head, choice = value.split('.', 1)
            c = by.get(head)
            text = next((o.get('text') for n, o in enumerate((c or {}).get('choices') or [], 1) if (o.get('key') or str(n)) == choice), None)
            return {'event': written(doc, c), 'text': text} if text and c['key'] not in coming and written(doc, c) else value
        return written(doc, c) or value if c and c['key'] not in coming else value
    out = json.loads(json.dumps(reached(row, e)))
    for k in ('after', 'after_option', 'not_after', 'then'):
        if out.get(k) not in EMPTY:
            out[k] = [[there(x) for x in v] if isinstance(v, list) else there(v) for v in out[k]] if isinstance(out[k], list) else there(out[k])
    if isinstance(out.get('condition'), list):
        out['condition'] = [[*c[:2], *map(there, c[2:])] if isinstance(c, list) and c[:1] == [3] else c for c in out['condition']]
    return out


def _unsaid(author, doc, own, given):
    """The conditions of a chapter without those the event itself has a word for: its own 好感 takes the place of the outline's."""
    from studio_agent import NOTHING, AgentError
    from studio_logic import is_time
    npc, liked = given.get('who') or own.get('who'), []
    try:
        liked = [c[2] for c in author._liked(doc, given.get('favor'), author._speaker(doc, npc) if npc not in NOTHING else 0, True)]
    except AgentError:  # said where the event is made
        pass
    off = isinstance(given.get('time'), dict) and 'holiday' in given['time']
    said = lambda c: isinstance(c, list) and (c[:2] == [7, 1] and c[2:3] and c[2] in liked or c[:2] == [1, 99] and given.get('gender') not in EMPTY or c[:2] == [3, 3] and given.get('after_line') not in EMPTY or given.get('time') not in EMPTY and is_time(c) and (off or c[:2] != [2, 8]))
    return [c for c in own.get('condition') or [] if not said(c)]


def filled(author, found, events, storyline, doc):
    """Events that are chapters of an outline get whatever sets them off from there, as far as it was not written again, and
    the keys of its choices. Returns {place in `events`: (outline, chapter)}."""
    out = {}
    for n, e in enumerate(events):
        hit = meant(found, e, storyline) if not e.get('copy_of') and not e.get('split_at') else None
        if not hit or hit[1].get('original') not in EMPTY:
            continue
        out[n] = hit
    for n, (at, chapter) in out.items():
        e, own = events[n], placed(found[at], chapter, doc, {c['key'] for a, c in out.values() if a == at})
        if isinstance(own.get('condition'), list):
            own['condition'] = _unsaid(author, doc, own, e)
        by = {k: c for c in reversed(found[at]['events']) for k in (c.get('title'), c['key']) if k}
        ready = lambda name: by.get(name) and (written(doc, by[name]) or any(c['key'] == by[name]['key'] for a, c in out.values() if a == at))
        if isinstance(own.get('then'), str) and own['then'] in by and not ready(own['then']):  # joined to this one as soon as it is written, see `joins`
            own.pop('then')
        e.update({k: own[k] for k in ('key', 'title', *TRIGGER, 'then') if e.get(k) in EMPTY and own.get(k) not in EMPTY})
        keys = {_bare(c['text']): (c.get('key') or str(k), c.get('to')) for k, c in enumerate(chapter.get('choices') or [], 1) if c.get('text')}
        there, said = set(), json.dumps([c for c in found[at]['events'] if c['key'] != chapter['key']], ensure_ascii=False)
        for line in e.get('lines') or [] if isinstance(e.get('lines'), list) else ():
            for option in line.get('options') or [] if isinstance(line, dict) else ():
                if isinstance(option, dict) and _bare(option.get('text')) in keys:
                    key, to = keys[_bare(option['text'])]
                    if key in there and not any(f'{name}.{word}' in said for name in (chapter['key'], chapter.get('title')) for word in (key, option['text'])):
                        continue  # the same choice in two places, for two kinds of players: the name is for the first, and no other chapter asks for it
                    there.add(key)
                    option['key'] = option.get('key') or key
                    if to in by and by[to].get('when') == '由其他剧情引出' and ready(to) and not option.get('next_event'):  # played at once: the option brings it up
                        option['next_event'] = written(doc, by[to]) or by[to]['key']
    return out


def linked(found, events, numbers, storyline='', chapters=None):
    """Chapters that have just been written get the number of their event. Returns the outlines that changed."""
    out = {}
    for n, x in enumerate(events):
        hit = (chapters or {}).get(n) or meant(found, x, storyline)
        for part in (found[hit[0]], found[hit[0]].get('next') or {}) if hit else ():
            for e in part.get('events') or []:
                if e['key'] == hit[1]['key'] and e.get('link') != numbers[n] and not e.get('original'):
                    e['link'] = numbers[n]
                    e.pop('marks', None)  # they lead into the event that was there before
                    out[hit[0]] = found[hit[0]]
    return out


def stands_for(doc, e):
    """The event other chapters mean by this one, or 0: the one it has become, or the original it changes."""
    return written(doc, e) or (int(e['original']) if str(e.get('original') or '').isdigit() else 0)


def number(found, doc, value, home=()):
    """The event of a chapter that has this key or title, in the outlines `home` before all others. None when there is none."""
    from studio_agent import AgentError
    for near_ in ([k for k in found if k in home], found):
        hits = {}
        for r in (found[k] for k in near_):
            hits.update({n: f'《{r["title"]}》的“{e.get("title") or e["key"]}”（{n}）' for e in r['events'] if value in (e['key'], e.get('title')) for n in [stands_for(doc, e)] if n})
        if len(hits) > 1:
            raise AgentError(f'“{value}”是多份大纲中的章，请写事件的标题或编号：{"；".join(hits.values())}。')
        if hits:
            return next(iter(hits))
    return None


def waiting(found, doc, value):
    """What to tell somebody who names a chapter that is no event yet."""
    hit = next(((r, e) for r in found.values() for e in r['events'] if value in (e['key'], e.get('title')) and not stands_for(doc, e)), None)
    return f'“{hit[1].get("title") or value}”是大纲《{hit[0]["title"]}》中尚未写成事件的一章。先用 create_events 写成事件，或在同一次调用中一起写。' if hit else None


def picks(found, doc, event):
    """{words of an option: its key} as the outline has them, for the chapter that has become this event."""
    return {c['text']: c.get('key') or str(n) for r in found.values() for e in r['events'] if e.get('choices') and stands_for(doc, e) == event for n, c in enumerate(e['choices'], 1) if c.get('text')}


def _along(row, keys, doc):
    """These chapters and, as far as they are not written yet, all those their settings name."""
    row = keyed(row)
    by = {k: e for e in reversed(row['events']) for k in (e.get('title'), e['key']) if k}
    out, queue = set(), [by[k] for k in keys if k in by]
    while queue:
        e = queue.pop()
        if e['key'] in out:
            continue
        out.add(e['key'])
        e = reached(row, e)
        named = [v for f in ('after', 'after_option', 'not_after', 'then') for v in (e[f] if isinstance(e.get(f), list) else [e.get(f)])] + [v for c in e.get('condition') or [] if isinstance(c, list) and c[:1] == [3] for v in c[2:]]
        queue += [x for v in named if isinstance(v, str) for x in [by.get(v) or by.get(v.split('.', 1)[0])] if x and not written(doc, x)]
    return out


class _Unsaved:
    """Mixed into the author's own rules for the editor window: the mod as it stands there, with what is not saved yet. Nothing
    is written. What a call would have saved is kept in `plan`; the window makes it one step of its own that can be undone."""
    plan = None

    def _load(self, mod, damaged=False):
        project, doc = super()._load(mod, damaged)
        for table, key in (('TalkCfg', 'talks'), ('OptionCfg', 'options'), ('EvtCfg', 'events')):
            patch = self.unsaved.get(table) or {}
            gone, fresh = {str(k) for k in patch.get('remove') or ()}, {str(k): v for k, v in (patch.get('set') or {}).items() if isinstance(v, dict)}
            if gone or fresh:
                doc[key] = {**{k: v for k, v in doc[key].items() if k not in gone}, **fresh}
                doc['_own'][key] = (doc['_own'].get(key, set()) - gone) | set(fresh)
        return project, doc

    def _live(self, pid, table, found):
        import save_all
        from studio_agent import server
        return save_all.live(self.store.project(pid), table, found, server)

    def _side(self, pid, name):
        return self._live(pid, name, super()._side(pid, name))

    def _rows(self, pid, table):
        return {k: r for k, r in self._live(pid, table, super()._rows(pid, table)).items() if isinstance(r, dict)}

    def _save(self, draft, summary, tables=None):
        import studio_lines
        studio_lines.settle(self, draft)
        self.plan = {k: v for k, v in (draft.changes() or {}).items() if k in ('rows', 'maps')}
        return {'saved': True, **summary}


def frame(author, mod, outline, keys=None):
    """Events for chapters an author wants to write by hand: everything that sets them off is filled in. The dialogue is for them to
    write; only choices stand on a line that is still empty. The plot stands beside the writing page. Chapters that have to
    happen first and are not written yet come along, because a condition can only name an event that exists."""
    from studio_agent import AgentError
    from studio_author import EVENT_KEYS, LINES_SEEN
    project, doc = author._writable(mod)
    found = rows(author, project['id'])
    at = pick(found, outline)
    row, events, adopted, seats = keyed(found[at]), [], [], {}
    asked = {v for e in row['events'] for c in e.get('condition') or [] if isinstance(c, list) and len(c) > 2 and c[0] == 3 and c[1] in LINES_SEEN for v in c[2:]}  # these ways need a line of their own
    if keys is not None:
        keys = _along(row, keys, doc)
    for e in row['events']:
        if keys is not None and e['key'] not in keys or written(doc, e):
            continue
        if e.get('original') not in EMPTY:
            adopted.append(author._event_id(doc, e['original']))
            continue
        seats[len(events)], at_once = (at, e), {x['key']: written(doc, x) or x['key'] for x in row['events'] if x.get('when') == '由其他剧情引出' and (written(doc, x) or keys is None or x['key'] in keys)}
        choices = [{'text': c['text'], 'key': c.get('key') or str(n), **({'next_event': at_once[c['to']]} if c.get('to') in at_once else {}), **({'lines': [{'text': ''}]} if f"{e['key']}.{c.get('key') or n}" in asked else {})} for n, c in enumerate(e.get('choices') or [], 1) if c.get('text')]
        events.append({**{k: v for k, v in placed(row, e, doc).items() if k in EVENT_KEYS and k not in ('staging', 'note', 'state')}, 'title': e.get('title') or f'第 {row["events"].index(e) + 1} 章', 'lines': [{'text': '', **({'options': choices} if choices else {})}], 'state': DRAFT})
    if not events and not adopted:
        raise AgentError('这些章都已写成事件。')
    made = author.create_events(mod, events, storyline=row['title'], frame=seats)['events'] if events else []
    story = author.plan if made else {}
    lines, there = (story.get('rows') or {}).get('talks', {}).get('set') or {}, (story.get('rows') or {}).get('events', {}).get('set') or {}
    asked = {v for r in there.values() for c in r.get('condition') or [] if isinstance(c, list) and c[:1] == [3] and c[1:2] and c[1] in LINES_SEEN for v in c[2:]}
    for e, given in zip(made, events):  # an ordinary new event has no line either: the first one typed is its beginning
        first = (there.get(str(e['id'])) or {}).get('talkId') or [0]
        if not given['lines'][0].get('options') and first[0] not in asked:
            lines.pop(str(first[0]), None)
            there[str(e['id'])]['talkId'] = []
    return {'events': [{'id': e['id'], 'key': e['key']} for e in made], 'adopt': adopted, 'story': story}


def adjust(author, mod, outline, key):
    """The settings of a written chapter put into its event, as far as the two differ. What only the event has stays."""
    from studio_agent import AgentError, Draft
    project, doc = author._writable(mod)
    found = rows(author, project['id'])
    at = pick(found, outline)
    row = found[at]
    e = next((e for e in row['events'] if e['key'] == str(key)), None)
    event = e and written(doc, e)
    if not event:
        raise AgentError('这一章尚未写成事件。')
    found = {at: row}
    named = {'when': 'when', 'who': 'when', 'place': 'when', 'time': 'time', 'condition': 'condition'}
    parts = {named[f] for f, _ in differing(author, Draft(project, {**doc}), e, event, found) if f in named}
    fields_ = {'when': ('when', 'who', 'place', 'action', 'item', 'state_id', 'target'), 'time': ('time',), 'condition': ('after', 'after_option', 'not_after', 'condition')}
    own, waits = placed(row, e, doc), {c['key']: c for c in row['events'] if not written(doc, c)}
    given = {k: own[k] for part in parts for k in fields_[part] if own.get(k) not in EMPTY}
    named_ = [v for k in ('after', 'after_option', 'not_after') if k in given for v in (given[k] if isinstance(given[k], list) else [given[k]])] + [v for c in given.get('condition') or [] if isinstance(c, list) and c[:1] == [3] for v in c[2:]]
    late = next((waits[str(v).split('.')[0]] for v in named_ if str(v).split('.')[0] in waits), None)
    if late:
        raise AgentError(f'“{late.get("title") or late["key"]}”尚未写成事件，无法设为触发条件。')
    if 'condition' in given:
        given['add_condition'] = given.pop('condition')
    if given:
        author.update_event(mod, event, **given)
    return {'event': event, 'story': author.plan or {}}


def _span(row):
    """[first, last round] in which an event may come, or nothing when they are not in one piece."""
    from studio_logic import when
    found = list(when(row.get('condition') or [])[0])
    return [found[0], found[-1]] if found and found == list(range(found[0], found[-1] + 1)) else None


def api(store, name, payload, lock, errors):
    """The outline page: is this version playable and are its events still what it says, make events of these chapters, and
    bring the event of one of them up to date."""
    from studio_agent import AgentError, Draft
    import studio_author
    author, pid = type('Window', (_Unsaved, studio_author.Author), {}).around(store), payload.get('projectId')
    try:
        if name == 'check':
            row = clean(payload.get('outline'))
            project, doc = author._load(pid)
            found = {str(payload['outline'].get('id') or 0): row}
            there, draft = [e for e in row['events'] if written(doc, e) and e.get('original') in EMPTY], Draft(project, {**doc})
            plan = called(author, doc, found, next(iter(found))) if there else None
            apart_ = {e['key']: [{'field': f, 'text': t, **({'span': _span(doc['events'][str(written(doc, e))])} if f == 'time' else {})} for f, t in differing(author, draft, e, written(doc, e), found, plan) if f in ('when', 'who', 'place', 'time', 'condition')] for e in there}
            return {'problems': [p for p in check(author, pid, row) if p.get('field') != 'choices'], 'apart': {k: v for k, v in apart_.items() if v}}  # whoever writes by hand sees the empty list of choices beside the plot
        with lock:
            return adjust(author, pid, payload.get('outline'), payload['adjust']) if payload.get('adjust') else frame(author, pid, payload.get('outline'), payload.get('keys'))
    except AgentError as error:
        raise errors(error.message) from None


# ── made the way the original makes it? ──
SAYS = re.compile(r'^(?:你?说|问|答(?!题)|告诉|劝|安慰|夸|鼓励|承认|否认|坦白|隐瞒|实话|解释|反驳|认同|质疑|支持|道歉|认个?错|先认错|回答|反问|调侃|讲|赞同|强调|质问|询问|直接问|请教)|[。！？~]$|^(?:我|你|他|她|没事|不许|不会|别|喜欢|好啊|好呀|好看|行)|，')
MUTE = re.compile(r'^(?:什么[都也]不说|不(?:接话|说话?|答|回答|吭声|作声|出声|问|解释)|没(?:说话|吭声|接话)|沉默|默不作声|装作?没听见|只?点了?点头|摇了?摇头)')  # the other side of a question is no deed either
DEED = re.compile(r'^(?:把|将|拿|接过|追|跟|帮|陪|翻|收|藏|撕|捡|递|抢|拉|推|抱|坐|站|跑|躲|送|留下[^来吧，]|[走去][^，。！吧]{2})')
SCENE = ('主角本来在忙什么，旁边还有谁', '主角先想错什么，过了半章由哪件事翻过来', '选项是哪两件不同的事', '谁的话最多，要说的是什么', '最后主角去做什么，或还有什么没想通')  # what has to be settled before anybody writes
THIN = 40  # letters of a plot nobody can write a chapter from
TERMS = {'小学': ('一年级', '六年级'), '初中': ('初一', '初三'), '高中': ('高一', '高三')}
IN_TERM = re.compile('(?<![从自比])(小学|初中|高中|[一二三四五六]年级|[初高][一二三])(?!生|同学|部|老师|校|门口|的?时候|时的|毕业|那|之前|以前|以后|之后|的?学[长姐弟妹])')


def _likely(time):
    """A time of a chapter; one that says two things at once by the year and the season in it. `check` asks which of the two is meant, and how well two people know each
    other by then can be said all the same."""
    from studio_agent import AgentError
    from studio_logic import time_rows
    for some in (time, *re.findall('\\d{4} ?年? ?(?:寒假|暑假|[春夏秋冬])?', json.dumps(time, ensure_ascii=False))[:1]):
        with contextlib.suppress(AgentError):
            time_rows(some)
            return some


def _stood(author, pid, row):
    """(the mod as it would be with the chapters of this outline that are no events yet, {event: such a chapter}, {event: person} for chapters that
    name nobody, the events of all chapters in their order). Nothing is written. Where a setting cannot be played the chapter stands there without
    it: `check` says what is wrong with it, and everything else about it can be said at the same time."""
    import craft
    import studio_craft
    from studio_agent import AgentError, Draft
    from studio_author import EVENT_KEYS, WHEN
    project, doc = author._load(pid)
    row = keyed(row)
    story, numbers, picks_ = called(author, doc, {'0': row}, '0')
    story.update(_own={**doc['_own'], 'events': set(doc['_own'].get('events', ()))}, talkOwners=dict(doc.get('talkOwners') or {}))
    events, by = [reached(row, e) for e in row['events'] if e.get('original') in EMPTY], {w: e['key'] for e in reversed(row['events']) for w in (e.get('title'), e['key']) if w}
    fresh, onward = {numbers[e['key']]: e for e in events if not written(doc, e)}, lambda v: [[50, 100, numbers[by[t]]] for t in map(str, _many(v)) if t in by]
    for n, e in fresh.items():  # one line that tells how it begins, and its choices below it
        first, offered = story['events'][str(n)]['talkId'][0], [picks_[f"{e['key']}.{c.get('key') or i}"] for i, c in enumerate(e.get('choices') or [], 1)]
        story['_own']['events'].add(str(n))
        story['events'][str(n)]['plot'] = e.get('plot')
        story['talkOwners'][str(first)] = [n]
        story['talks'][str(first)] = {'id': first, 'content': (re.split('(?<=[。！？])', e.get('plot') or '')[0])[:60], 'roleIds': [-1], 'option': offered, 'effect': onward(e.get('then'))}
        for o, c in zip(offered, e.get('choices') or []):
            if any(x['key'] == by.get(str(c.get('to'))) and x.get('when') == '由其他剧情引出' for x in events):
                story['options'][str(o)] = {**story['options'][str(o)], 'effect': onward(c['to'])}
    draft, names = Draft(project, story), author.names(pid, story)
    draft.lit |= {effect[2] for e in events for v in (e.get('then'), *(c.get('to') for c in e.get('choices') or [])) for effect in onward(v)}
    known = lambda value, label: numbers[str(value).strip()] if str(value).strip() in numbers else author._event_id(doc, value, label)
    for n, e in fresh.items():
        given, waits = {k: v for k in TRIGGER if k in EVENT_KEYS for v in [_likely(e.get(k)) if k == 'time' else e.get(k)] if v not in EMPTY}, ('place', 'after', 'after_option', 'not_after')
        for lost in ((), waits[:1], waits, ('place', 'condition'), (*waits, 'condition', 'time')):
            try:
                made = author._trigger(draft, {**{k: v for k, v in given.items() if k not in lost}, 'title': e.get('title') or e['key']}, n, names, known, picks_)
            except AgentError:
                continue
            story['events'][str(n)] = {**made, **{k: story['events'][str(n)][k] for k in ('talkId', 'plot')}}
            break
        else:  # a button without any condition: it is a button all the same
            some = author._namesakes(story, str(e.get('who') or ''))
            try:
                place = author._place(pid, e.get('place'))
            except AgentError:
                place = 0
            story['events'][str(n)].update(title=e.get('title') or e['key'], type=(WHEN.get(e.get('when')) or (0,))[0], npc=some[0] if len(some) == 1 else 0, mapId=place, rate=1, maxcount=1)
    people, whom, strangers = studio_craft._people(story), {}, studio_craft._mod(author, story)['strangers']
    lead, about = _lead(author, story, row, people, strangers)
    for e in [e for e in events if not craft.num(story['events'][str(numbers[e['key']])].get('npc'))]:  # of those the others are about, whoever its text speaks of most
        n, text = numbers[e['key']], _wording(e)
        said = {w: max((text.count(name) for name in people[w]['names']), default=0) for w in about}
        if lead and not any(w != lead and w > 0 and p.get('gender') == people[lead]['gender'] and any(name in text for name in p['names']) for w, p in people.items()):  # “she”, and nobody else it could be
            said[lead] += sum(map(text.count, {1: '他', 2: '她'}.get(people[lead]['gender'], '他她')))
        whom[n] = studio_craft._partner(author, story, n) if n not in fresh else max(said, key=lambda w: (said[w], w == lead)) if any(said.values()) else 0
    return story, fresh, whom, [numbers[e['key']] for e in events]


def _wording(e):
    return '。'.join(str(v) for v in (e.get('title'), e.get('plot'), *(c.get(k) for c in e.get('choices') or [] for k in ('text', 'leads'))) if v)


def _lead(author, doc, row, people, strangers):
    """(the one person an outline is about, or 0; everybody its chapters can be about), only people who can be met: whoever its chapters name; else the first in
    its list of people, or the only one its title and its story speak of, or two chapters of three. Somebody else who is named in half of the chapters, and in more of
    them, says no to it."""
    from studio_agent import AgentError

    def persons(names):
        out = []
        for name in map(str, filter(None, names)):
            for part in (name, re.split('[、，,/（( ]', name)[0]):  # “罗晓（女主）”
                with contextlib.suppress(AgentError):
                    out.append(author._speaker(doc, part))
                    break
        return [w for w in dict.fromkeys(out) if w > 0]
    can, given, listed = lambda some: [w for w in some if w in people and w not in strangers], persons(e.get('who') for e in row['events']), persons(p.get('who') for p in row.get('people') or [])
    head, chapters = f"{row.get('title')} {row.get('premise')}", [_wording(e) for e in row['events']]
    named = can(w for w, p in people.items() if w > 0 and p['names'] and p['names'][0] in head) or can(w for w, p in people.items() if w > 0 and 3 * sum(any(name in text for name in p['names']) for text in chapters) >= 2 * len(chapters))
    first = next((p['who'] for p in row.get('people') or [] if p.get('who') and p['who'] not in ('主角', '玩家')), '')  # who comes second in the list is not the one it is about
    lead = next(iter(can(given if len(given) == 1 else () if given else persons([first]) if first else named if len(named) == 1 else ())), 0)
    about = sorted({*can([*given, *listed]), *[lead] * bool(lead)})
    count = {w: sum(any(name in text for name in people[w]['names']) for text in chapters) for w in about}
    return 0 if any(2 * count[w] >= max(len(chapters), 2 * count[lead] + 1) for w in about if lead and w != lead) else lead, about


def _spread(author, doc, fresh, whom, line, spoken):
    """[(what, {event: its later beginning})] for a story of one person that goes through three grades and more while all chapters but one begin in the same one: they are
    played one after the other as soon as the two know each other well enough, and the years behind them are empty. Of the original's 36 lines of four chapters and more
    through three grades one is like that, a childhood (test_outline.Counted). `spoken`: what the title and the story say; “从初三到高三” counts as well."""
    import craft
    import studio_craft
    import studio_plot
    out, times, grades = [], craft.data()['times']['rounds'], list(craft.GRADES)
    for who, mine in studio_craft._storylines(author, doc, line, whom, studio_craft._mod(author, doc)['strangers'], studio_craft._lit(doc)):
        begins, first = {}, lambda e: (craft.rounds(doc['events'][str(e)]) or [1])[0]
        for e in mine:
            begins[e] = max([first(e), *(begins[x] for x in studio_plot.direct(doc, e) if x in begins)])
        words = re.search(f'({"|".join(grades)})[^，。；]{{0,6}}?(?:到|至|—|~)[^，。；]{{0,4}}?({"|".join(grades)})', spoken)
        said = [grades.index(w) + 1 for w in words.groups()] if words else [1, 0]
        if len(mine) < 4 or begins[mine[0]] < 3 and not words:  # nothing says when it begins
            continue
        at = [max(said[0], times[r][4]) for r in begins.values()]
        low, high, most = min(at), max(*at, said[1]), max(at, key=at.count)
        if high - low < 2 or at.count(most) < len(at) - 1:
            continue
        fields = {}
        for n, e in enumerate(mine):
            goal, open_, row = low + round(n * (high - low) / (len(mine) - 1)), craft.rounds(doc['events'][str(e)]), doc['events'][str(e)]
            if e not in fresh or goal <= at[n] or not open_ or times[open_[-1]][4] <= goal or studio_craft._kind(row) not in studio_craft.MEETS or any(r not in open_ and not times[r][5] for r in range(open_[0], open_[-1])):
                continue
            if any(True for _ in craft.dating(_wording(fresh[e]))) or studio_craft.DAY.search(_wording(fresh[e])):  # what tells of its own time stays in it
                continue
            fields[e] = {'time': {'grade': [grades[goal - 1], grades[times[open_[-1]][4] - 1]]}}
        if fields:
            out.append((f'“{author._person_name(doc, who)}”的线从{grades[low - 1]}写到{grades[high - 1]}，{len(mine)} 章里却有 {at.count(most)} 章在{grades[most - 1]}就能开始，好感一到便接连播完，其余几年没有剧情。原版 36 条这样的线里有 35 条把各章分到经过的年级。把每章最早的年级依次往后错开，截止的年级不变。', fields))
    return out


def _settings(author, doc, chapters, fresh, whom, line, spoken='', title=''):
    """What the settings of these chapters would be told once they are events, as `habits` gives it. Each piece of advice counts as followed from there
    on: the next one is said about what is left, until nothing is."""
    import craft
    import studio_craft
    import studio_plot
    from studio_logic import is_time
    listed, owners, about = lambda keys: '、'.join(f'“{chapters[k].get("title") or k}”' for k in keys), studio_plot.homes(doc), studio_craft._mod(author, doc)
    waits, still, told, alike, mend, name = {n: studio_plot.direct(doc, n, owners) for n in line}, {int(n) for n in doc['events'] if str(n).isdigit()} - set(fresh), {}, {}, {}, lambda who: author._person_name(doc, who)

    def follow(n, given):
        old = mend.setdefault(fresh[n]['key'], {})
        old.update(given, **({'add_condition': [*old.get('add_condition', []), *given['add_condition']]} if 'add_condition' in given else {}))
        liked = {'favor': {author._speaker(doc, w): v for w, v in given['favor'].items()}} if isinstance(given.get('favor'), dict) else {}
        doc['events'][str(n)] = studio_craft._turned({**doc['events'][str(n)], **({'npc': author._speaker(doc, given['who'])} if 'who' in given else {})}, {**given, **liked})
    span, dated = lambda n: craft.rounds(doc['events'].get(str(n)) or {}) or [1, 61], []
    for n, e in fresh.items():  # “初中连载，全班传看”, and nothing about when that is
        first = '，'.join(re.split('[，。！？；…]+', e.get('plot') or '')[:2])
        at = set(IN_TERM.findall(first)) if not re.search('[从自](?:小学|初|高)', first) else set()
        at -= set(TERMS) if len(at) > 1 else set()  # “小学三年级”
        if len(at) == 1 and not any(is_time(c) for c in doc['events'][str(n)].get('condition') or []):
            grades = TERMS.get(next(iter(at))) or tuple(at)
            time = {'grade': list(grades) if len(grades) > 1 else grades[0]}
            open_ = craft.rounds(studio_craft._turned(doc['events'][str(n)], {'time': time}))
            if all(span(x)[0] <= open_[-1] for x in waits[n]) and all(span(x)[-1] >= open_[0] for x in line if n in waits[x]):  # else the word is about another time
                dated.append(e['key'])
                follow(n, {'time': time})
    if dated:
        told[f'{listed(dated)}的剧情写明了学段或年级，却没有写 time，其他年级也会出现。按剧情写明年级，好感要求也以此为准。'] = dated
    bare = {}
    for turn in range(5):
        before = json.dumps(mend)
        for some, what, fields in studio_craft._met(author, doc, line, whom, still, {n: _wording(e) for n, e in fresh.items()}, title):
            for n, given in fields.items():
                follow(n, given)
            if not any(x.split('”')[0] == what.split('”')[0] for x in told):  # once for a person
                told[what] = [fresh[n]['key'] for n in some]
        for what, fields in _spread(author, doc, fresh, whom, line, spoken) if not turn else ():
            told[what] = [fresh[n]['key'] for n in fields]
            for n, given in fields.items():
                follow(n, given)
        for n in [n for n, who in whom.items() if n in fresh and who and not doc['events'][str(n)].get('npc') and studio_craft._kind(doc['events'][str(n)]) in studio_craft.PRESSED and 2 * sum(doc['events'][str(x)].get('npc') == who for x in line) >= len(line)]:
            bare.setdefault(whom[n], []).append(fresh[n]['key'])  # a button among the chapters of one person: only with a name it is looked at as one of them
            follow(n, {'who': name(whom[n])})
        for n in [n for n in reversed(line) if n in fresh and not {doc['events'][str(n)].get('npc') or None} & about['strangers']]:  # `check` says who cannot be met
            for bad, what, fields in studio_craft._when(author, doc, n, still, line):
                if bad > 1 and fields:
                    keys = alike.setdefault(what, [])
                    keys[:0] = [k for k in [fresh[n]['key']] if k not in keys]
                    for x, given in fields.items():
                        follow(x, given)
        if json.dumps(mend) == before:
            break
    told.update({f'{listed(keys)}没有写 who，主要是“{name(who)}”的戏。写明人物，按人物剧情核对。': keys for who, keys in bare.items()})
    for k, given in mend.items():  # as an outline takes it: a condition more stands behind those the chapter has
        more, own = given.pop('add_condition', None), chapters[k]
        if more:
            given['condition'] = [*((beside(own, {'time': given['time']}) if 'time' in given else own).get('condition') or []), *more]
        if given.get('when') == own.get('when'):
            given.pop('when', None)
        if 'time' in given and _likely(own.get('time')) != own.get('time'):  # `check` asks for it
            given.pop('time')
    mend = {k: given for k, given in mend.items() if given}
    out = [(keys, what, {k: mend.pop(k) for k in keys if k in mend}) for what, keys in told.items()] + [(keys, f'{listed(keys)}：{what}。', {k: mend.pop(k) for k in keys if k in mend}) for what, keys in alike.items()]
    if mend:  # chapters that have to give way to one of those
        out[-1][2].update(mend)
    return out


def _telling(chapters):
    """What these chapters lack before somebody can write them the way the original does: choices, and choices between two things to do; short words on
    them; a plot that says what happens."""
    import craft
    listed, said = lambda keys: '、'.join(f'“{chapters[k].get("title") or k}”' for k in keys), lambda c: c.get('text') or ''
    size, most, out = lambda text: len(re.sub(r'\W', '', text or '')), craft.data()['limits']['words'], []
    new = [k for k, e in chapters.items() if e.get('plot') or e.get('choices')]
    asks = [k for k in new if chapters[k].get('choices')]
    long_ = [(k, said(c)) for k in asks for c in chapters[k]['choices'] if size(said(c)) > most]
    if long_:
        out.append((list(dict.fromkeys(k for k, _ in long_)), f'选项文字过长：{"、".join(f"{listed([k])}的“{text}”（{size(text)} 字）" for k, text in long_[:6])}' + (f'，共 {len(long_)} 处' if len(long_) > 6 else '') + f'。原版 99% 不超过 {most} 个字，多为 4 个字。只写做什么，其余写进 leads。'))
    if len(new) > 2 and 2 * len(asks) < len(new):
        bare = [k for k in new if k not in asks]
        out.append((bare, (f'{len(new)} 章里只有 {len(asks)} 章有选项' if asks else f'{len(new)} 章都没有选项') + f'，原版每六章有五章让玩家选一次。可以加选项的有：{listed(bare[:4])}。'))
    words = lambda c: bool(SAYS.search(said(c)) or MUTE.search(said(c))) and not DEED.search(said(c))
    talk = [k for k in asks if len(chapters[k]['choices']) > 1 and all(map(words, chapters[k]['choices'])) and any(SAYS.search(said(c)) for c in chapters[k]['choices'])]
    if len(talk) > max(1, .3 * len(new)):  # two of five
        out.append((talk, f'{listed(talk[:3])}的选项只是选说哪句话，原版约七成是选做哪件事。作者没有指定这次选择的，改成当场能做的两件不同的事，如跟过去、留下来帮忙；其中一支可以两三句就结束，leads 写明只有选它才会看到什么。'))
    thin = [k for k in new if chapters[k].get('plot') and not chapters[k].get('change') and size(chapters[k]['plot']) < THIN]
    if thin:
        lacks = [w for w in SCENE if not (w == SCENE[2] and all(chapters[k].get('choices') for k in thin))]
        out.append((thin, f'{listed(thin)}的 plot 不到 {THIN} 字，写手看不到别的资料，写出来会很单薄。各写百字左右，把动笔前要定的事写明：{"；".join(lacks)}。'))
    return [(keys, what, {}) for keys, what in out]


def habits(author, pid, row):
    """[(chapters, what the original does differently, {chapter: {field: value}} that puts it right)] for an outline that can be played: said before
    anybody agrees to it, in the words and with the numbers the events themselves would be told. Once followed there is nothing left of it to say."""
    row = clean(row)
    doc, fresh, whom, line = _stood(author, pid, row)
    chapters = {e['key']: e for e in row['events']}
    return [*_settings(author, doc, chapters, fresh, whom, line, f"{row['title']}。{row['premise']}", row['title']), *_telling({e['key']: chapters[e['key']] for e in fresh.values()})]


def patches(found, row):
    """Everything that `habits` can put right by itself, one change for each chapter, in their order."""
    mend = {}
    for _, _, fields in found:
        for key, given in fields.items():
            mend.setdefault(key, {'key': key}).update(given)
    return [mend[e['key']] for e in row['events'] if e['key'] in mend]


def advice(author, pid, row):
    """{'advice': [what the original does differently], 'fix': [changes to chapters that put right whatever has only one way]}, or nothing."""
    row = clean(row)
    found = habits(author, pid, row)
    fix = patches(found, row)
    return {'advice': [what for _, what, _ in found], **({'fix': fix} if fix else {})} if found else {}


# ── can the game play it? ──
# The school is open on the map all year round (MapCfg names no season), and in the holidays there are no lessons
# (RoundMgr.IsHoliday). Of the original's events there that may fall into junior or senior high, 96 of 100 leave the
# holidays out; tasks one is given in a talk (交谈时) do not.
SCHOOL, LESSONS, HOLIDAYS = {2: '学校教学楼', 3: '学校操场'}, (1, 2, 101, 522), re.compile('假|补课|返校|集训')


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
        (mine, first), (theirs, other), over = starts(key), starts(than), when(rows.get(than) or [])[0]
        return bool(over) and over[-1] < first or all(mine.get(k, 0) >= v for k, v in theirs.items()) and (first > other or any(v > theirs.get(k, 0) for k, v in mine.items()))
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


def _faults(author, draft, given, names, known, options):
    """What is wrong with the settings of a chapter, each by itself: the rules for events stop at the first."""
    from studio_agent import AgentError
    from studio_logic import chance
    single = lambda k: lambda: author._demands(draft, {k: given[k], 'who': given.get('who')}, names, known, options, f'“{given["title"]}”的')
    for work in (lambda: author._object(draft, author._kind(given.get('when')), given), lambda: chance(given.get('chance', 1)), lambda: author._times(given.get('times', 1)), *(single(k) for k in ('time', 'after', 'after_option', 'not_after', 'condition') if k in given)):
        try:
            work()
        except AgentError as error:
            yield error.message


def check(author, mod, row):
    """Every chapter is run through the writer's own rules without writing anything. [{event, problem}]"""
    import craft
    from studio_agent import AgentError, is_number
    from studio_author import EVENT_KEYS
    from mod_check import SOCIAL
    from studio_logic import round_text, season_of, when
    from studio_plot import OPENING
    out, draft = [], author._draft(mod)
    people = author._rows(draft.id, 'PersonCfg')
    doc, numbers, options, rows, kinds = draft.doc, {}, {}, {}, {}
    row = keyed(row)
    events = [reached(row, e) for e in row['events']]
    say = lambda e, text, **more: out.append({'event': e.get('title') or e['key'], 'key': e['key'], 'problem': text, **more})
    lines = {}  # a chapter without dialogue still has a first line others may wait for

    def stand_in(name):
        lines[name] = 2 * 10 ** 9 + len(lines)
        return lines[name]
    for e in events:
        if not e.get('title'):
            say(e, '没有事件名称。')
        if not e.get('plot') and not e.get('change'):
            say(e, '尚未填写剧情。')
        elif not e.get('choices') and (words := hinted(e.get('plot'))[1]):
            say(e, f'选项写成了一段文字，没有读出各个选项：“{words[:80]}”。写成 choices：' + json.dumps([{'text': '四字左右的做法', 'leads': '只有选它才看到的内容'}, {'text': '……', 'leads': '……'}], ensure_ascii=False) + '，并从 plot 中去掉这一段；没有选项时写 choices="无"。', field='choices')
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
    for name in (t for e in events for t in (*_many(e.get('then')), *(c.get('to') for c in e.get('choices') or [])) if isinstance(t, str)):  # brought up by an earlier one: they need no condition of their own
        draft.lit |= {numbers[k] for k in (name, titles.get(name)) if k in numbers}
    for e in events:
        for c in e.get('choices') or []:
            if c.get('to') and c['to'] not in numbers and c['to'] not in titles:
                say(e, f"选项“{c.get('text', '')}”接往的“{c['to']}”不在大纲里。")
        if e['key'] not in numbers or e.get('original') not in EMPTY:
            continue
        try:
            given = {k: e[k] for k in TRIGGER if e.get(k) not in EMPTY and k in EVENT_KEYS}
            made = author._trigger(draft, {**given, 'title': e.get('title') or e['key']}, numbers[e['key']], names, known, options)
            rows[e['key']], kinds[e['key']] = made['condition'], made['type']
            for text in author._one_sided(made):
                say(e, text)
            if made['type'] == 90 and (taken := craft.festival(made, {int(k): r for k, r in doc['events'].items() if str(k).isdigit()})):
                say(e, f'{taken[1]}。改用必选事件按钮，时间不变。写法：when="必选事件按钮"。')
            rounds = when(made['condition'])[0]
            off = [r for r in rounds if '假' in season_of(r)[1]]
            if made.get('mapId') in SCHOOL and made.get('type') in LESSONS and 0 < len(off) < len(rounds) and not HOLIDAYS.search(f"{e.get('title')}{e.get('plot')}{e.get('time')}"):
                say(e, f'地点为“{SCHOOL[made["mapId"]]}”，寒暑假也会触发，届时学校放假。内容发生在上课期间时，应排除寒暑假。写法：在 condition 中加 [2, 8, -1]。')
            kind, npc = SOCIAL.get(made.get('type')), str(made.get('npc') or '')
            person = people.get(npc) or {}
            if kind and npc and ((person.get('init') or [0])[0] if isinstance(person.get('init'), list) else 0) not in (2, 3, 4):
                say(e, f"“{person.get('name') or npc}”不可社交，“{kind}”不会触发。可改用事件按钮、来电、进出地点或遇到路人；自建人物可先用 save_person 设为可社交。")
            elif kind and len(when(made['condition'])[0] or ()) == 1:
                say(e, f'只在{round_text(when(made["condition"])[0][0])}这一个回合可以触发，未与该人物社交就会错过。请放宽时间，或改用必选事件按钮。')
        except AgentError as error:
            for text in dict.fromkeys([error.message, *_faults(author, draft, {**given, 'title': e.get('title') or e['key']}, names, known, options)]):
                say(e, text)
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
                name = next(x.get('title') or x['key'] for x in events if x['key'] == key)
                if early and late and late[-1] < early[0]:
                    say(e, f"最晚在{round_text(late[-1])}触发，早于前置的“{name}”（最早{round_text(early[0])}），不会触发。")
                elif early and late and late[-1] == early[0] and kinds[e['key']] in OPENING and numbers[e['key']] not in draft.lit:
                    say(e, f"最晚在{round_text(late[-1])}触发，前置的“{name}”最早也在这一回合。“{e.get('when')}”在回合开始时判定，等不到前一章，不会触发。紧接着发生的，when 写“由其他剧情引出”，在“{name}”写 then；过些日子发生的，把 time 往后放宽。")
    return out
