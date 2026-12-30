"""Which field of which table names a record of another one, beyond what the game's own definitions declare.

Three things rely on it: a new number takes every link along (record_ids), a deletion says what still points at the record
(server.deletion_references), and the check of the whole mod finds what points at nothing (mod_check).
"""
import functools
import json
import re
from pathlib import Path

ANY_ITEM = 'ItemCfg / BookCfg'  # goods and books share their numbers wherever something is given, sold or asked for
POINTS = {
    'TalkCfg': {'nextTalk': 'TalkCfg', 'nextTalk2': 'TalkCfg', 'option': 'OptionCfg', 'roleIds': 'PersonCfg', 'highlights': 'PersonCfg', 'bg': 'BgCfg', 'audio': 'AudioCfg', 'vocals': 'AudioCfg'},
    'OptionCfg': {'talkId': 'TalkCfg', 'talkId2': 'TalkCfg', 'nextEvtId': 'EvtCfg'},
    'EvtCfg': {'talkId': 'TalkCfg', 'options': 'OptionCfg', 'npc': 'PersonCfg', 'mapId': 'MapCfg'},
    'ActionCfg': {'evtId': 'EvtCfg', 'next': 'ActionCfg', 'audio': 'AudioCfg', 'bg': 'BgCfg'}, 'ActionEvtCfg': {'evts': 'EvtCfg'},
    'InteractCfg': {'npc': 'PersonCfg', 'talkId': 'TalkCfg', 'map': 'MapCfg'}, 'GiftEvtCfg': {'npc': 'PersonCfg', 'item': ANY_ITEM, 'talkId': 'TalkCfg'},
    'IntentCfg': {'npc': 'PersonCfg', 'before': 'IntentCfg', 'finishTalk': 'TalkCfg', 'failTalk': 'TalkCfg'}, 'PhoneMsgCfg': {'role': 'PersonCfg', 'next': 'PhoneMsgCfg'},
    'KZoneContentCfg': {'role': 'PersonCfg', 'options': 'KZoneCommentCfg'}, 'KZoneCommentCfg': {'roles': 'PersonCfg', 'options': 'KZoneCommentCfg', 'parent': 'KZoneCommentCfg'},
    'KZoneMessageBoardCfg': {'roles': 'PersonCfg', 'reply': 'KZoneMessageBoardCfg'}, 'KZoneProfileCfg': {'icon': 'KZoneAvatarCfg', 'bgm': 'AudioCfg'},
    'PersonCfg': {'kzoneHeadId': 'KZoneAvatarCfg', 'clickAudio': 'AudioCfg'}, 'PersonGrowCfg': {'focusAttrId': 'PersonAttrCfg', 'trait': 'TraitsCfg', 'speciality': 'TraitsCfg', 'state': 'PersonStateCfg', 'minigame': 'MinigameCfg'},
    'PersonStateCfg': {'mutex': 'PersonStateCfg', 'attrId': 'PersonAttrCfg'}, 'PersonAttrCfg': {'order': 'PersonStateCfg'},
    'ItemCfg': {'talkId': 'TalkCfg', 'itemTag': 'ItemTagCfg'}, 'BookCfg': {'itemTag': 'ItemTagCfg'}, 'ShopCfg': {'next': 'ShopCfg / ' + ANY_ITEM}, 'LoveBreakfastCfg': {'item': ANY_ITEM}, 'FishCfg': {'item': ANY_ITEM},
    'BgCfg': {'audio': 'AudioCfg', 'gaozhongUrl': 'BgCfg'}, 'MapCfg': {'bg': 'BgCfg', 'bg2': 'BgCfg'}, 'CGCfg': {'startTalks': 'TalkCfg'}, 'AudioCfg': {'uiType': 'PersonCfg'},
    'EndingPartCfg': {'evt': 'EvtCfg'}, 'EndingOptionCfg': {'part': 'EndingPartCfg', 'part2': 'EndingPartCfg'}, 'EndingDatingCfg': {'jump': 'EndingPartCfg'},
    'MinigameActionCfg': {'startTalk': 'TalkCfg', 'winTalk': 'TalkCfg', 'loseTalk': 'TalkCfg'}, 'NegotiationCfg': {'talks': 'TalkCfg', 'talks2': 'TalkCfg'}, 'TalkInputMinigameCfg': {'talkId': 'TalkCfg', 'jumps': 'TalkCfg'},
    'LoveDrawCfg': {'talkId': 'TalkCfg'}, 'LoveGreetingCfg': {'talkId': 'TalkCfg'}, 'NpcActivityCfg': {'talkId': 'TalkCfg'}, 'ClubMemberCfg': {'headId': 'PersonCfg'}, 'RenshengguanMemoryCfg': {'npcId': 'PersonCfg', 'sceneId': 'BgCfg'},
}
# Lists of small lists, in which only one place is a number of a record: {field: [(place, table)]}
PAIRS = {
    'TalkCfg': {'roles': [(0, 'PersonCfg')]}, 'KZoneContentCfg': {'thumbs': [(0, 'PersonCfg')], 'comments': [(0, 'KZoneCommentCfg')]}, 'KZoneCommentCfg': {'comments': [(0, 'KZoneCommentCfg')]},
    'PersonGrowCfg': {'ItemPref': [(0, 'ItemTagCfg')]}, 'EndingDatingCfg': {'attrs': [(0, 'PersonAttrCfg')]}, 'JobCfg': {'needAttrs': [(0, 'PersonAttrCfg')], 'result': [(1, 'EndingPartCfg')]},
}
GIVING = {'effect', 'effect1', 'effect2', 'effects', 'usingEffect', 'reward', 'expReward', 'fail', 'win', 'cost', 'pressure'}
ASKING = {'condition', 'conditions', 'cond', 'check', 'precondition'}
# What the `npc` of an event stands for depends on the kind of the event.
EVENT_OBJECT = {62: ANY_ITEM, 60: 'PersonStateCfg', 30: None, 131: 'ClubDailyCfg'}


def tables(name):
    """'ItemCfg / BookCfg' names two tables, 'Cfg.ItemCfg' one."""
    return [part.split('.')[-1] for part in re.split(r'\s*/\s*', str(name or '')) if part]


def points(table, field, row=None):
    """The tables a field points at."""
    if table == 'EvtCfg' and field == 'npc' and row and isinstance(row.get('type'), int) and row['type'] in EVENT_OBJECT:
        return tables(EVENT_OBJECT[row['type']])
    return tables(POINTS.get(table, {}).get(field))


def commands(fields):
    """{field: 'condition' | 'effect'} of a table's definition. The game keeps both as lists of numbers."""
    out = {}
    for f in fields:
        if isinstance(f, dict) and f.get('name') and not f.get('itemFields'):  # lists of small lists of another kind: what an action costs is [attribute, amount]
            name, kind, editor = f['name'], str(f.get('type') or ''), str(f.get('editorType') or '').lower()
            if kind and not kind.startswith(('list<list', 'array', 'list<unknown')) and kind != 'list':
                continue
            if editor in ('condition', 'effect') or kind == 'list<list<double>>' or name in ASKING | GIVING and kind in ('', 'array', 'list<list<float>>'):
                out[name] = editor if editor in ('condition', 'effect') else 'effect' if name in GIVING else 'condition'
    return out


@functools.lru_cache(None)
def templates():
    """{kind: {first number: [template]}} from the editor's own catalogue. Do not change what comes back."""
    out = {}
    for kind in ('condition', 'effect'):
        found = out[kind] = {}
        for row in json.loads(Path(__file__).with_name(kind + '-templates.json').read_text(encoding='utf-8')):
            if row.get('template'):
                found.setdefault(row['template'][0], []).append(row)
    return out


def commanded(extra=None):
    """Every table that a condition or an effect can name."""
    return _commanded() | _listed(extra or {})


def _listed(found):
    return {table for kind in found.values() for rows in kind.values() for t in rows for p in t.get('parameters') or [] for table in tables((p.get('range') or {}).get('table'))}


@functools.lru_cache(None)
def _commanded():
    return frozenset({'EvtCfg', 'ActionCfg', 'PersonCfg', 'MapCfg'} | _listed(templates()))


def named(kind, command, extra=()):
    """[(place, table)] of the numbers of records in one condition or effect."""
    if not isinstance(command, list) or not command or not isinstance(command[0], (int, float)):
        return []
    if not extra and all(type(v) in (int, float) for v in command):  # a mod writes the same few thousand again and again
        return list(_named(kind, tuple(command)))
    return _places(kind, command, extra)


@functools.lru_cache(8192)
def _named(kind, command):
    return tuple(_places(kind, command, ()))


def _places(kind, command, extra):
    out, head = {}, command[1] if len(command) > 1 else None
    for t in [*templates()[kind].get(command[0], ()), *extra]:
        size, more = len(t['template']), t.get('repeatFrom')
        if len(command) != size and not (isinstance(more, int) and len(command) >= size):
            continue
        if not all(int(i) < len(command) and command[int(i)] == v for i, v in (t.get('match') or {}).items()):
            continue
        for p in t.get('parameters') or []:
            for table in tables((p.get('range') or {}).get('table')):
                for place in range(p['index'], len(command)) if p['index'] == more else [p['index']]:
                    out.setdefault((place, table))
    # Older spellings, and rows with more numbers than the catalogue shows: one event for each gender, several places.
    if len(command) > 2:
        if command[0] == 111 or command[0] == 50 and head in (1, 2, 4, 20, 100) or kind == 'condition' and command[0] == 3 and head in (1, -1):
            out.setdefault((2, 'EvtCfg'))
            if head == 1 and command[0] in (3, 50) and len(command) > 3:
                out.setdefault((3, 'EvtCfg'))
        elif command[0] == 40 and head in (1, -1, 10):
            out.setdefault((2, 'ActionCfg'))
        elif command[0] == 7 and head in (0, 1, -1, 101, 9001, 9002, 9003, 9004, 9005, 9006):
            out.setdefault((2, 'PersonCfg'))
            if head == 101:
                out.update(dict.fromkeys((n, 'MapCfg') for n in range(3, len(command))))
    return [(place, table) for place, table in out if place < len(command)]


def screen(value):
    """[(place, table)] of a screen effect: CG, phone call, picture or thing that is shown."""
    if not isinstance(value, list) or len(value) < 2 or not isinstance(value[0], (int, float)):
        return []
    return {4015: [(1, 'CGCfg')], 4016: [(1, 'CGCfg')], 4019: [(1, 'CGCfg')], 4018: [(1, 'BgCfg')], 4004: [(1, 'ItemCfg'), (1, 'BookCfg')], 4014: [(1, 'ItemCfg'), (1, 'BookCfg')], 4007: [(1, 'BgCfg'), *((n, 'PersonCfg') for n in range(2, len(value)))]}.get(value[0], [])
