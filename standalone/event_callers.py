"""Who plays an event that does not come by itself.

An event without conditions is never picked when a round begins, and yet the original has more than five hundred of them: an
action, a trip or an ending starts them, another event's dialogue runs on into them, or small talk, gifts, goals and small games
play their lines. The list of events, the check of the whole mod and the tools for AI ask here before they call one unfinished.

leads() -> {event: {'by': [{'how', 't', 'id', 'text', 'from'?, 'via'?}], 'plays': bool}}
"""
import re

import references

START, QUEUE, LINES = 'start', 'queue', 'lines'  # shown whatever it asks for · put in line, where its conditions are asked once more · only its dialogue is played
STEPS = {(50, 1): (START, 2, 4), (50, 4): (START, 2, 3), (50, 10): (QUEUE, 3, 4), (50, 100): (QUEUE, 2, 3), (23, 100): (START, 2, 3)}
# CommonEvtMgr.AddEvt: buttons, calls, things in a room and passers-by wait to be clicked and are not asked again. A new round and
# the places have a queue that drops whatever has no condition. Every other kind is put into a queue nobody empties.
CLICKED = {1, 10, 12, 14, 16, 30, 40, 41, 50, 51, 60, 61, 63, 70, 71, 80, 101, 102}
# Tables that name the event itself although the game's definitions call it a mere number.
NAMED = {'AnimeConCfg': ('evtId',), 'TripSpotCfg': ('evtId',), 'ExpoSiteCfg': ('evt',), 'ExpoEvtCfg': ('evtId',)}
UNUSED = {'LoveGreetingCfg', 'NpcActivityCfg'}  # declared, and never read by the game
STORY = ('TalkCfg', 'OptionCfg', 'EvtCfg')


def _ids(value):
    if isinstance(value, list):
        return [i for v in value for i in _ids(v)]
    return [int(value)] if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 1 and float(value).is_integer() else []


def queued(kind, condition):
    """Whether an event that is put in line is played: it may be clicked, or its queue finds the conditions fulfilled."""
    return kind in CLICKED or (kind == 0 or 800 < kind < 1000) and bool(condition)


def _plain(value):
    return re.sub(r'<[^>]*>|\s+', ' ', str(value or '')).strip()


def _said(table, key, field, row, name, talk=None):
    """The record in the words of somebody who plays the game."""
    called = lambda *fields: next((f'“{text[:24]}”' for f in fields if (text := _plain(row.get(f)))), '')
    if table in ('ActionCfg', 'ActionEvtCfg'):
        return f'执行“{name("ActionCfg", key) or key}”时' + ('随机播放' if table == 'ActionEvtCfg' else '')
    if table == 'InteractCfg':
        return '与' + (name('PersonCfg', next(iter(_ids(row.get('npc'))), 0)) or '人物') + '闲聊' + called('text', 'name') + '后'
    if table == 'GiftEvtCfg':
        who, lines = _ids(row.get('npc')), row.get('talkId') if isinstance(row.get('talkId'), list) else []
        at = next((n for n, v in enumerate(lines) if talk in _ids(v)), 0)
        return f'向{name("PersonCfg", who[min(at, len(who) - 1)]) if who else "人物"}赠送{name(references.ANY_ITEM, row.get("item")) or "礼物"}时'
    if table == 'IntentCfg':
        return f'目标{called("name", "desc")}' + ({'finishTalk': '完成时', 'failTalk': '失败时'}.get(field, '完成后'))
    if table == 'MinigameActionCfg':
        return '小游戏' + {'startTalk': '开场', 'winTalk': '胜利后', 'loseTalk': '失败后'}.get(field, '结束后')
    ways = {'ItemCfg': ('使用', '时'), 'CGCfg': ('回忆', '开场'), 'NegotiationCfg': ('交涉', '时'), 'LoveDrawCfg': ('获得画作', '时'), 'EndingPartCfg': ('结局', '中'), 'AnimeConCfg': ('漫展', '中'),
            'TripSpotCfg': ('游览', '时'), 'ExpoSiteCfg': ('参观', '时'), 'ExploreCfg': ('探索', '后'), 'PhoneMsgCfg': ('短信', '后')}
    if table in ways:
        return ways[table][0] + called('name', 'title', 'content', 'text') + ways[table][1]
    return {'ExpoEvtCfg': '世博会中', 'TalkInputMinigameCfg': '填写答案后'}.get(table) or ''


def leads(events, tables, rows, owners, edges, name, schema=None, native=None, wanted=None):
    """`rows(table)`: the mod's records, `owners`: {line: events}, `edges`: {line: the lines after it}, `name(table, id)`: what a record
    is called, `schema(table)`: its definition, `native`: the original's events, `wanted`: only for these events."""
    out, keys = {}, {str(k) for k in events} if wanted is None else {str(k) for k in wanted} & {str(k) for k in events}
    if not keys:
        return {}
    first = {}
    for key in keys:
        for n, talk in enumerate(_ids((events.get(key) or {}).get('talkId'))):
            if not n or str(talk // 1000) == key or str(talk // 1000) not in events:  # the second entry is the girl's, and may be the first line of an event of its own
                first.setdefault(talk, []).append(key)
    talks, options = rows('TalkCfg'), rows('OptionCfg')
    title = lambda key: _plain((events.get(str(key)) or {}).get('title')) or (name('EvtCfg', key) if str(key) not in events else '') or '未命名事件'

    def add(event, how, table, key, text, source=None, via=''):
        event = str(event)
        if event not in keys or source is not None and str(source) == event:
            return
        found = out.setdefault(event, [])
        if all((f['how'], f['t'], f['text']) != (how, table, text) for f in found):
            found.append({'how': how, 't': table, 'id': int(key) if str(key).lstrip('-').isdigit() else key, 'text': text, **({'from': int(source)} if source is not None else {}), **({'via': via[:40]} if via else {})})

    def entered(talk):
        """The events whose dialogue begins with this line, or to whose numbers it belongs."""
        own = str(talk // 1000)
        return dict.fromkeys([*first.get(talk, ()), *([own] if own in keys and own in map(str, owners.get(str(talk), ())) else [])])

    # ── what a story does ──
    chooser = {}
    for key, row in talks.items():
        for o in _ids(row.get('option')) if isinstance(row, dict) else ():
            chooser.setdefault(o, []).append(key)
    holders = lambda table, key: [key] if table == 'EvtCfg' else owners.get(str(key), ()) if table == 'TalkCfg' else dict.fromkeys(e for t in chooser.get(int(key), ()) for e in owners.get(str(t), ())) if str(key).isdigit() else ()
    for table in STORY:
        for key, row in rows(table).items():
            if not isinstance(row, dict) or not (row.get('effect') or row.get('effect2') or row.get('nextEvtId')):
                continue
            goes = [(START, i) for i in _ids(row.get('nextEvtId'))] if table == 'OptionCfg' else []
            for step in (s for f in ('effect', 'effect2') for s in (row.get(f) if isinstance(row.get(f), list) else ())):
                if isinstance(step, list) and len(step) > 2 and (step[0], step[1]) in STEPS:
                    how, a, b = STEPS[step[0], step[1]]
                    goes += [(how, i) for i in _ids(step[a:b])]
            for how, event in goes:
                if str(event) in keys:
                    for source in holders(table, key):
                        add(event, how, table, key, f'由“{title(source)}”引出', source, _plain(row.get('content')) if table == 'OptionCfg' else '')
    for key, row in events.items():  # the original writes the girl's version as an event of its own and enters it from the boy's
        for talk in [*_ids(row.get('talkId')), *(i for o in _ids(row.get('options')) for f in ('talkId', 'talkId2') for i in _ids((options.get(str(o)) or {}).get(f)))] if isinstance(row, dict) else ():
            for event in entered(talk):
                add(event, LINES, 'EvtCfg', key, f'由“{title(key)}”播放', key)
    for key, after in edges.items():
        for talk in after:
            for event in entered(int(talk)) if str(talk).isdigit() else ():
                if event not in map(str, owners.get(str(key), ())):
                    for source in owners.get(str(key), ()):
                        add(event, LINES, 'TalkCfg', key, f'由“{title(source)}”的对话转入', source)
    # ── what everything else does ──
    for table in sorted(set(tables) - set(STORY) - UNUSED):
        found = rows(table)
        if not found:
            continue
        points = references.POINTS.get(table, {})
        starts, plays = [*NAMED.get(table, ()), *(f for f, t in points.items() if t == 'EvtCfg')], [f for f, t in points.items() if t == 'TalkCfg']
        definition = (schema(table) if schema else None) or {}
        orders = [f for f, kind in references.commands([f for f in definition.get('fields') or [] if isinstance(f, dict)]).items() if kind == 'effect'] or [f for f in references.GIVING if f in next(iter(found.values()), {})]
        for key, row in found.items():
            if not isinstance(row, dict):
                continue
            say = lambda field, talk=None: _said(table, key, field, row, name, talk) or (str(definition.get('label') or '其他内容') + (f'“{text[:24]}”' if (text := next((_plain(row.get(f)) for f in ('name', 'title', 'content', 'text') if _plain(row.get(f))), '')) else ''))
            for field in starts:
                for event in _ids(row.get(field)):
                    add(event, START, table, key, say(field))
            for field in plays:
                for talk in _ids(row.get(field)):
                    for event in entered(talk) or (owners.get(str(talk), ()) if len(owners.get(str(talk), ())) == 1 else ()):
                        add(event, LINES, table, key, say(field, talk))
            for field in orders:
                for step in row.get(field) if isinstance(row.get(field), list) else ():
                    if isinstance(step, list) and len(step) > 2 and type(step[0]) in (int, float) and type(step[1]) in (int, float) and (step[0], step[1]) in STEPS:
                        how, a, b = STEPS[step[0], step[1]]
                        for event in _ids(step[a:b]):
                            add(event, how, table, key, say(field))
    for key in keys & {str(k) for k in native or ()}:  # an original event that was taken over: whoever played it still does
        was, now = native.get(key) or {}, events.get(key) or {}
        if not was.get('condition') and not now.get('condition') and (was.get('type') or 0) == (now.get('type') or 0):
            add(key, START, 'EvtCfg', key, '沿用原版的引出方式')
    kind = lambda key: next(iter(v for v in [(events.get(key) or {}).get('type') or 0] if isinstance(v, (int, float))), 0)
    return {key: {'by': by, 'plays': any(b['how'] != QUEUE or queued(int(kind(key)), (events.get(key) or {}).get('condition')) for b in by)} for key, by in out.items()}


BOUND = {4, 11, 13, 15, 17, 110}  # actions, dates, the ends of a match, gifts: they come only by being named somewhere


def idle(row):
    """An event whose own trigger never fires: a new round, a button, a call or a place without any condition, or a kind that has to be named."""
    from studio_logic import NEEDS_CONDITION
    kind = row.get('type') or 0 if isinstance(row, dict) else None
    return kind in BOUND or kind in NEEDS_CONDITION and not row.get('condition')


def told(store, project, api, events):
    """{event: {'when', 'ledBy'}} for those of these events that only something else plays, in the words of the tools for AI."""
    wanted = [k for k, row in events.items() if idle(row)]
    return {k: {'when': '由其他剧情引出', 'ledBy': [b['text'] + (f'（{b["via"]}）' if b.get('via') else '') for b in found['by'][:6]]} for k, found in (of_mod(store, project, api, wanted) if wanted else {}).items()
            if found['plays'] and not ((events[k].get('type') or 0) in (4, 11) and any(b['t'] in ('ActionCfg', 'ActionEvtCfg') for b in found['by']))}


def of_mod(store, project, api, wanted=None):
    """leads() for a mod as the author sees it, with changes that are not saved yet."""
    import bench_api
    from event_ownership import _links
    stories, state, owners = bench_api._story(store, project, api)
    folders = state.get('branchFolders') if isinstance(state.get('branchFolders'), dict) else {}
    live = {}

    def rows(table):
        if table not in live:
            live[table] = stories[table] if table in stories else bench_api._live(store, project, table, api)
        return live[table]

    def name(tables, ident):
        for table in references.tables(tables):
            row = rows(table).get(str(ident)) or store.catalog_rows(table).get(str(ident))
            if row:
                return bench_api.label(row)
        return ''
    return leads(stories['EvtCfg'], bench_api._names_of(store, project, api), rows, owners, _links(stories['TalkCfg'], stories['OptionCfg'], folders), name, store.table_schema, store.catalog_rows('EvtCfg'), wanted)
