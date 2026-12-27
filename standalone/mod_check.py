"""One automatic health check for a whole mod: broken files, links that lead nowhere, content the game will never show.

The overview page runs it by itself, the AI tool `check_mod` returns the same list. It reads the mod's own files plus only
those original rows that are actually pointed at, so a mod with tens of thousands of lines is still checked quickly.
Every finding: {level: bad|warn, table, id, name, problem, fix?}. Without the game's own data, content that might be the
original's is never called missing.
"""
import collections
import os
import re
import threading

import references
from studio_logic import WHEN
from bench_api import LINKS, _reach, label
from original_dialogue import _ids

LIMIT = 300
_lock = threading.Lock()
_cache = {}


# The game's shared closing buttons (确定): always there, never part of a mod.
ENDINGS = {1, 10, 11, 12, -11}
NO_PERSON = (62, 60, 30, 131)  # kinds of events whose `npc` is an item, a state, an object or a club
SOCIAL = {WHEN[n][0]: n for n in ('社交时', '交谈时', '打招呼时', '谈论话题时', '表白时', '赠送生日礼物时', '与恋人社交时')}  # started from the panel only people one can meet have
ENDS = ('', '.png', '.jpg', '.jpeg', '.webp', '.ogg', '.mp3', '.wav')

def _numbers(value, out):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if float(value).is_integer() and value > 0:
            out.add(int(value))
    elif isinstance(value, list):
        for item in value:
            _numbers(item, out)
    elif isinstance(value, dict):
        for item in value.values():
            _numbers(item, out)


def _first(row, field, position):
    value = row.get(field)
    return value[position] if isinstance(value, list) and len(value) > position else None


# Things that load fine and then never appear, or break the screen they belong to. Each rule was read from the game's own code.
def _tv(row, ctx):
    if not row.get('cond'):
        yield 'bad', '未设置播放条件，该节目不会播出。'
    first = _first(row, 'effect', 0)
    if not isinstance(first, list) or len(first) < 3 or not ctx.has('PersonAttrCfg', first[2]):
        yield 'bad', '第一条效果须为属性变化，否则电视节目列表无法显示。'


def _movie(row, ctx):
    if not isinstance(row.get('attrs'), list):
        yield 'bad', '未设置电子屏属性，影院页面无法打开。'
    if str(row.get('name') or '').startswith('《'):
        yield 'warn', '片名无需书名号，游戏会自动添加。'
    year = row.get('year')
    if isinstance(year, (int, float)) and not 2003 <= year <= 2013:
        yield 'warn', '上映年份须在 2003 至 2013 年之间，否则不会上映。'


def _news(row, ctx):
    ident = int(row.get('id') or 0)
    if ident % 100 > 1 and not ctx.has('NewsCfg', ident - 1):
        yield 'bad', '同一回合的新闻编号须连续。前一条缺失，该新闻不会显示。'


def _list(value):
    return value if isinstance(value, list) else []


def _foe(row, ctx):
    if isinstance(row.get('npcId'), list):
        yield 'bad', '关联人物的格式有误，游戏会忽略该对手。'
    if any(not isinstance(row.get(k), list) for k in ('buff', 'randBuff')):
        yield 'bad', '缺少开局状态字段，舌战无法开始。'
    seconds = {i for team in ctx.every('NegotiationTeamCfg').values() for i in _list(team.get('npcIds'))[1:]}
    if (row.get('hp') or 0) <= 0 and row.get('id') not in seconds:
        yield 'bad', '心理防线为 0，舌战会在首回合结束。'


def _team(row, ctx):
    members = _list(row.get('npcIds'))
    if row.get('type') != 2 and (len(members) < (3 if row.get('grade') else 1) or any(not ctx.has('NegotiationPlayerCfg', i) for i in members)):
        yield 'bad', '队员不完整，辩论赛无法开始。'


def _topic(row, ctx):
    if not ctx.has('NegotiationBuffCfg', row.get('buff1')) or not ctx.has('NegotiationBuffCfg', row.get('buff2')):
        yield 'bad', '未设置双方状态，选择立场时游戏会报错。'


def _talks_with_mum(row, ctx):
    if not _list(row.get('effect1')):
        yield 'bad', '未设置成功效果，交涉成功后画面会停止响应。'
    if not (row.get('difficulty') or 0) > 0:
        yield 'bad', '消耗信任须大于 0，否则按钮没有反应。'


def _department(row, ctx):
    if row.get('attr') not in (1, 2, 4):
        yield 'bad', '未选择关键属性，推理社页面无法打开。'
    if not 0 < int(row.get('id') or 0) < 100:
        yield 'warn', '编号大于 99 时，部门效果不受部门效率影响。'
    if row.get('effectTips') == '':
        yield 'warn', '自定义效果说明为空，效果栏会显示空白。'


def _club_event(row, ctx):
    if not ctx.has('ClubDepartmentCfg', row.get('department')):
        yield 'bad', '未选择支援部门，举办活动时游戏会报错。'
    if not _list(row.get('effect')):
        yield 'bad', '未设置完成奖励，举办活动时游戏会报错。'


def _club_member(row, ctx):
    levels = _list(row.get('attrLv'))
    if len(levels) < 3 or any(not isinstance(v, (int, float)) or not 1 <= v <= 11 for v in levels[:3]):
        yield 'bad', '三项属性等级须为 1 至 11，否则名单无法显示。'


CONTENT = {9: 'PuzzleMinigameCfg', 10: 'BrickMinigameCfg', 24: 'PianoCfg', 26: 'BadmintonLevelCfg', 41: 'MusicMinigameCfg', 46: 'WeavingMinigameCfg', 48: 'DrawingMinigameCfg'}


def _level(row, ctx):
    ident = int(row.get('id') or 0)
    game, step = divmod(ident, 100)
    if step > 1 and not ctx.has('MinigameActionCfg', ident - 1):
        yield 'bad', '前一关缺失，该关卡不会出现。'
    if game in CONTENT and row.get('mode') and not ctx.has(CONTENT[game], row['mode']):
        yield 'bad', '关卡内容已不存在，无法开始游戏。'
    if game == 5 and not 1 <= (row.get('mode') or 0) <= 36:
        yield 'bad', '数独的空格数须为 1 至 36。'


def _paint(row, ctx):
    if row.get('npc') not in (3, 101, 102, 104, 201):
        yield 'bad', '画手须为参加派对的五位同学之一，否则该题不会出现。'
    if str(row.get('img') or '').lower().startswith('mods'):
        yield 'bad', '猜画仅支持原版画作，模组图片无法显示。'


def _text(row, ctx):
    base = ctx.store.catalog_rows('TextCfg').get(str(row.get('id')))
    if row.get('text') is None:
        yield 'bad', '文字内容为空，显示时游戏会报错。'
    elif base:
        lost = sorted(set(re.findall(r'\{\d\}', str(base.get('text') or ''))) - set(re.findall(r'\{\d\}', str(row['text']))))
        if lost:
            yield 'warn', f'缺少数值占位 {"、".join(lost)}，对应数值不会显示。'


RULES = {'TVCfg': _tv, 'MovieCfg': _movie, 'NewsCfg': _news, 'NegotiationPlayerCfg': _foe, 'NegotiationTeamCfg': _team, 'NegotiationTopicCfg': _topic, 'NegotiationCfg': _talks_with_mum,
         'ClubDepartmentCfg': _department, 'ClubActivityCfg': _club_event, 'ClubMemberCfg': _club_member, 'MinigameActionCfg': _level, 'BirthdayPaintCfg': _paint, 'TextCfg': _text}


class Context:
    def __init__(self, store, project, api):
        self.store, self.project, self.api, self.local, self.numbers = store, project, api, {}, {}
        self.native = any(store.catalog_rows(t) for t in ('PersonCfg', 'EvtCfg'))  # whether the game's own data has been read

    def rows(self, name):
        if name not in self.local:
            from bench_api import _live
            self.local[name] = _live(self.store, self.project, name, self.api)
        return self.local[name]

    def names(self):
        if not hasattr(self, '_names'):
            from bench_api import _names_of
            self._names = _names_of(self.store, self.project, self.api)
        return self._names

    def load(self):
        """Read every table once. After that the check needs neither the mod's files nor the lock on them."""
        for name in {*self.names(), *RULES, 'TalkCfg', 'OptionCfg', 'EvtCfg', 'EndingPartCfg'}:
            self.rows(name)

    def every(self, name):
        return {**self.store.catalog_rows(name), **self.rows(name)}

    def known(self, table):
        """Every number of a table, or of two tables that share their numbers, in this mod and in the original."""
        found = self.numbers.get(table)
        if found is None:
            found = self.numbers[table] = {int(k) for t in re.split(r'\s*/\s*', table) for rows in (self.rows(t), self.store.catalog_rows(t)) for k in rows if str(k).lstrip('-').isdecimal()}
        return found

    def has(self, table, ident):
        if type(ident) is not int:
            try:
                ident = int(ident)
            except (TypeError, ValueError, OverflowError):
                return False
        return not self.native or ident in self.known(table)

    def missing(self, table, wanted):
        """Which of these lines or options exist neither in the mod nor in the original."""
        lost = [i for i in dict.fromkeys(wanted) if str(i) not in self.rows(table)]
        known = self.store.original_dialogue.rows(table, lost) if lost and self.native else {}
        return {i for i in lost if str(i) not in known} if self.native else set()

    def orders(self, table):
        """[(field, what it is called, condition or effect)] of a table."""
        found = self.__dict__.setdefault('_orders', {})
        if table not in found:
            fields = {f['name']: f for f in self.store.table_schema(table).get('fields', []) if isinstance(f, dict) and f.get('name')}
            found[table] = [(name, fields[name].get('label') or name, kind) for name, kind in references.commands(fields.values()).items()]
        return found[table]


def _story(ctx, found):
    talks, options, events = ctx.rows('TalkCfg'), ctx.rows('OptionCfg'), ctx.rows('EvtCfg')
    links, choices, sources = {}, {}, []
    people, natives = ctx.rows('PersonCfg'), ctx.store.catalog_rows('PersonCfg')
    for key, row in talks.items():  # tens of thousands of lines, most fields of most of them empty: ask only for what is there
        value = row.get
        after, other = _ids(value('nextTalk')), _ids(value('nextTalk2')) if value('nextTalk2') else ()
        for target in after:
            links.setdefault(target, []).append(('TalkCfg', key, '下一句'))
        for target in other:
            links.setdefault(target, []).append(('TalkCfg', key, '下一句'))
        roles, offered = _list(value('roles')), _ids(value('option')) if value('option') else ()
        if offered:  # the game leaves such a line before it would show them
            for target in offered:
                choices.setdefault(target, []).append(key)
            if not str(value('content') or '').strip():
                found('bad', 'TalkCfg', key, '没有台词的对话会被游戏跳过，这一句的选项不会出现。')
            elif any(isinstance(a, list) and len(a) > 1 and a[1] == 5001 for a in roles):
                found('bad', 'TalkCfg', key, '本句带有纸条，关闭纸条后直接进入下一句，选项不会出现。请将选项移到下一句。')
        elif other and not after:
            found('bad', 'TalkCfg', key, '未设置条件满足时的下一句，剧情在此结束，不会进入未满足的一支。')
        for speaker in _ids(value('roleIds')):
            if not ctx.has('PersonCfg', speaker):
                found('bad', 'TalkCfg', key, f'说话人物 {speaker} 已不存在。')
        for person in dict.fromkeys(a[0] for a in roles if isinstance(a, list) and a and isinstance(a[0], int) and a[0] > 0) if roles else ():
            if not ctx.has('PersonCfg', person):
                found('bad', 'TalkCfg', key, f'登场人物 {person} 已不存在。')
        screen = _list(value('screenEffect'))
        for table, ident, word in (('BgCfg', value('bg'), '背景'), ('AudioCfg', value('audio'), '背景音乐'), ('CGCfg', screen[1] if len(screen) > 1 and screen[0] == 4015 else 0, 'CG')):
            if ident and isinstance(ident, int) and ident > 0 and not ctx.has(table, ident):
                found('bad', 'TalkCfg', key, f'{word} {ident} 已不存在。')
    for key, row in options.items():
        for field in ('talkId', 'talkId2'):
            for target in _ids(row.get(field)):
                links.setdefault(target, []).append(('OptionCfg', key, '选择后'))
        if isinstance(row.get('nextEvtId'), int) and row['nextEvtId'] > 0 and not ctx.has('EvtCfg', row['nextEvtId']):
            found('bad', 'OptionCfg', key, f'接续的事件 {row["nextEvtId"]} 已不存在。')
    for key, row in events.items():
        starts, picks = _ids(row.get('talkId')), _ids(row.get('options'))
        if not starts and not picks and row.get('type') not in (-2, -24):
            found('warn', 'EvtCfg', key, '尚未编写对话，触发后没有内容。')
        for target in starts:
            links.setdefault(target, []).append(('EvtCfg', key, '首句对话'))
        if row.get('type') not in NO_PERSON and isinstance(row.get('npc'), int) and row['npc'] > 0:
            person = {**(natives.get(str(row['npc'])) or {}), **(people.get(str(row['npc'])) or {})}
            if not ctx.has('PersonCfg', row['npc']):
                found('bad', 'EvtCfg', key, f'互动人物 {row["npc"]} 已不存在。')
            elif isinstance(row.get('type'), int) and row['type'] in SOCIAL and (_first(person, 'init', 0) or 0) not in (2, 3, 4):
                found('bad', 'EvtCfg', key, f'“{person.get("name") or row["npc"]}”是不可社交的人物，没有人物面板，触发时机“{SOCIAL[row["type"]]}”不会出现。')
        if row.get('type') == WHEN['谈论话题时'][0] and row.get('mapId'):
            found('bad', 'EvtCfg', key, '“谈论话题时”不使用地点，设置地点后不会触发。')
        if row.get('type') == WHEN['接听来电时'][0] and starts:  # only the speaker and the highlighted people of the first line are on the phone
            first = talks.get(str(starts[0])) or {}
            if first and 0 not in _list(first.get('roleIds')) and 0 not in _list(first.get('highlights')):
                found('warn', 'EvtCfg', key, '来电的首句没有主角，通话中不会显示主角。可在首句高亮主角，或重新选择来电人物。')
    for word, table, path in LINKS.values():
        for key, row in ctx.rows(table).items():
            for target in _reach(row, path):
                links.setdefault(target, []).append((table, key, word + '时播放'))
    for target in ctx.missing('TalkCfg', links):
        for table, key, where in links[target][:3]:
            found('bad', table, key, f'{where}指向的对话 {target} 已不存在。' if not where.endswith('播放') else f'{where}的对话 {target} 已不存在。')
    for target in ctx.missing('OptionCfg', [o for o in choices if o not in ENDINGS]):
        found('bad', 'TalkCfg', choices[target][0], f'选项 {target} 已不存在。')
    # A line is reachable from an event, from an original line that was overridden, or from any other table that names it.
    elsewhere = set()
    for name in ctx.names():
        if name not in ('TalkCfg', 'OptionCfg'):
            asks = {'id', *(n for n, _, kind in ctx.orders(name) if kind == 'condition')}  # a condition waits for a line, it does not play it
            _numbers([{k: v for k, v in row.items() if k not in asks} for row in ctx.rows(name).values()], elsewhere)
    try:
        folders = ctx.api.read_json(ctx.api.safe_path(ctx.project.path, 'StudentAgeStudio/external-dialogues.json'), {})
        _numbers(folders, elsewhere)
    except ctx.api.ApiError:
        pass
    queue = [t for row in events.values() for t in _ids(row.get('talkId'))] + [i for i in elsewhere if str(i) in talks]
    queue += [t for row in events.values() for o in _ids(row.get('options')) for f in ('talkId', 'talkId2') for t in _ids((options.get(str(o)) or {}).get(f))]
    queue += [int(k) for k in ctx.store.original_dialogue.rows('TalkCfg', [k for k in talks if k.isdigit()])] if talks else []
    seen = set()
    while queue:
        current = queue.pop()
        if current in seen or str(current) not in talks:
            continue
        seen.add(current)
        row = talks[str(current)]
        queue += _ids(row.get('nextTalk'))
        if row.get('nextTalk2'):
            queue += _ids(row['nextTalk2'])
        for option in _ids(row['option']) if row.get('option') else ():
            queue += _ids((options.get(str(option)) or {}).get('talkId')) + _ids((options.get(str(option)) or {}).get('talkId2'))
    orphans = sorted(int(k) for k in talks if k.isdigit() and int(k) not in seen)
    if orphans and len(talks) < 400 or len(orphans) > 0 and events:
        found('warn', 'TalkCfg', orphans[0], f'{len(orphans)} 句对话没有播放入口，不会在游戏中出现。', count=len(orphans), ids=orphans[:50])


def _demands(ctx, found):
    """Conditions and effects that name something gone, and conditions that can never come true."""
    from studio_logic import when
    wanted = {'TalkCfg': {}, 'OptionCfg': {}}  # looked up in the original together, at the end
    called = {'EvtCfg': '事件', 'PersonCfg': '人物', 'ItemCfg': '物品', 'BookCfg': '书籍', 'TalkCfg': '对话', 'OptionCfg': '选项', 'IntentCfg': '目标', 'MapCfg': '地点', 'ActionCfg': '行动', 'PhoneMsgCfg': '短信', 'PersonStateCfg': '状态', 'TraitsCfg': '特质', 'CGCfg': 'CG'}

    judged = {}  # a mod writes the same few thousand commands again and again: each is judged once

    def gone(kind, row):
        """[(table, number)] this command names: dialogue is looked up later, of the rest only what does not exist."""
        places = {}
        for place, target in references.named(kind, row):
            places.setdefault(place, []).append(target)
        for place, targets in places.items():
            value = row[place]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0 or {'ToggleCfg', 'TextCfg'} & set(targets):
                continue  # switches and texts may be plain numbers the game accepts without a record
            if targets[0] in wanted or not ctx.has(' / '.join(targets), value):
                yield targets[0], int(value)

    def look(kind, table, key, field, rows):
        for row in rows if isinstance(rows, list) else ():
            mark = (kind, *row) if type(row) is list and all(type(v) in (int, float) for v in row) else None
            lost = judged.get(mark) if mark else None
            if lost is None:
                lost = tuple(gone(kind, row))
                if mark:
                    judged[mark] = lost
            for target, value in lost:
                where = f'“{field}”引用的{called.get(target, "内容")} {value} 已不存在。'
                if target in wanted:
                    wanted[target].setdefault(value, []).append((table, key, where))
                else:
                    found('bad', table, key, where)
    for table in ctx.names():
        for name, title, kind in ctx.orders(table):
            for key, row in ctx.rows(table).items():
                if row.get(name):
                    look(kind, table, key, title, row[name])
    for table, idents in wanted.items():
        for ident in ctx.missing(table, idents):
            for place in idents[ident][:3]:
                found('bad', *place)
    for key, row in ctx.rows('EvtCfg').items():
        rows = [r for r in _list(row.get('condition')) if isinstance(r, list) and len(r) > 2]
        rounds, timed = when(rows)
        after, never = ({tuple(r[2:4]) for r in rows if r[0] == 3 and r[1] == sign} for sign in (1, -1))
        if timed and not rounds:
            found('bad', 'EvtCfg', key, '时间条件互相矛盾，不会触发。')
        elif any(len(a) == 1 and str(a[0]) == key for a in after):
            found('bad', 'EvtCfg', key, '触发条件要求本事件已经发生，不会触发。')
        elif after & never:
            found('bad', 'EvtCfg', key, '触发条件同时要求同一事件已发生和未发生，不会触发。')


def waiting(events, links, begun=()):
    """{event: why it can never come}: events that wait for each other, and those whose own time is over before what they wait for.

    events: {key: row}, links: what bench_api.event_links found, begun: events that something starts directly, whatever they ask for."""
    from studio_logic import round_text, when
    asks, users = {}, {}
    for l in links:
        to = str(l['to'])
        if l['kind'] not in ('after', 'option', 'line') or to not in events or str(l['from']) == to:
            continue
        for at in _list(l.get('at')):  # every place where it is written
            if at.get('t') == 'EvtCfg' and at.get('x'):
                asks.setdefault(to, {}).setdefault(repr(at['x']), set()).add(str(l['from']))
                users.setdefault(str(l['from']), set()).add(to)
    if not asks:
        return {}
    begun = {str(b) for b in begun} | {str(l['to']) for l in links if l['kind'] == 'next'}
    first, title = {}, lambda k: '“' + str((events.get(k) or {}).get('title') or '未命名事件') + '”'
    spans = {k: when(r.get('condition') if isinstance(r, dict) and isinstance(r.get('condition'), list) else []) for k, r in events.items()}

    def known(froms):
        """The first round in which one of these has come; events of the original game are taken to come."""
        return min((1 if f not in events else first[f] for f in froms if f not in events or f in first), default=None)

    queue = collections.deque(events)
    while queue:
        key = queue.popleft()
        rounds, timed = spans[key]
        needs = [] if key in begun else [known(froms) for froms in asks.get(key, {}).values()]
        if None in needs:
            continue
        got = 1 if key in begun else next((r for r in (rounds if timed else range(1, 62)) if r >= max(needs, default=1)), None)
        if got and got < first.get(key, 99):
            first[key] = got
            queue.extend(users.get(key, ()))
    lost = {k: [froms for froms in asks[k].values() if known(froms) is None] for k in asks if k not in first and (spans[k][0] or not spans[k][1])}
    holds = {k: {f for froms in steps for f in froms} for k, steps in lost.items()}

    def behind(key):
        seen, todo = set(), [key]
        while todo:
            for f in holds.get(todo.pop(), ()):
                if f not in seen:
                    seen.add(f)
                    todo.append(f)
        return seen
    reach, out = {k: behind(k) for k in list(holds)[:400]}, {}
    for key in reach:
        ring = [k for k in reach[key] if k != key and key in reach.get(k, ())]
        if ring:
            out[key] = '与' + '、'.join(map(title, sorted(ring, key=lambda k: k not in holds[key])[:3])) + '互相等待，都不会触发。'
        elif lost[key]:
            out[key] = '要等' + '或'.join(map(title, sorted(lost[key][0])[:3])) + '先发生，而该事件不会触发。'
        else:
            late = max(asks[key].values(), key=lambda froms: known(froms))
            out[key] = '要等' + '或'.join(map(title, sorted(late)[:3])) + f'先发生，最早在{round_text(known(late))}，晚于本事件的触发时间，不会触发。'
    return out


def _started(ctx):
    """Events that an effect starts directly: [50, 100, event], in any table."""
    for table in ctx.names():
        for name, _, kind in ctx.orders(table):
            if kind == 'effect':
                for row in ctx.rows(table).values():
                    for step in _list(row.get(name)) if isinstance(row, dict) else ():
                        if isinstance(step, list) and step[:2] == [50, 100] and len(step) > 2:
                            yield step[2]


def _waiting(ctx, links):
    events = {k: r for k, r in ctx.rows('EvtCfg').items() if isinstance(r, dict)}
    return waiting(events, links, _started(ctx)) if waiting(events, links) else {}


def stuck(store, project_id, api):
    """The same for one mod as it is saved now."""
    import bench_api
    links = bench_api.event_links(store, project_id, api)['links']
    with store.lock, store.catalog_scope():
        ctx = Context(store, store.project(project_id), api)
        ctx.load()
        return _waiting(ctx, links)


def _values(ctx, files):
    """Everything that shows only in the values themselves, in one pass over all of them: (whole numbers written with a
    fraction, pictures and sounds of this mod that a record names and the folder does not hold)."""
    package, there, broken, lost = {ctx.project.package.casefold(), ctx.project.path.name.casefold()}, {}, [], []

    def part(value):
        if type(value) is float:
            return value
        if type(value) is list:
            for item in value:
                if type(item) in (float, list):
                    got = part(item)
                    if got is not None:
                        return got
        return None

    def missing(text):
        parts = text.replace('\\', '/').split('/', 2)
        if len(parts) < 3 or parts[0].casefold() != 'mods' or parts[1].casefold() not in package:
            return False
        name = parts[2]
        if name not in there:  # the listing of the folders answers at once; only what is not in it is looked up on the disk
            there[name] = any(name.casefold() + end in files for end in ENDS) or any((ctx.project.path / (name + end)).is_file() for end in ENDS)
        return not there[name]
    for table in ctx.names():
        rows = ctx.rows(table)
        fields = {f['name']: f.get('label') or f['name'] for f in ctx.store.table_schema(table).get('fields', []) if isinstance(f, dict) and re.fullmatch(r'(list<)*int>*', str(f.get('type')))} if rows else {}
        for key, row in rows.items():
            for name, value in row.items():
                if not value:
                    continue
                kind = type(value)
                if kind is str:
                    if value[:4].lower() == 'mods' and missing(value):
                        lost.append((table, key, value))
                elif kind is list:
                    for item in value:
                        if type(item) is str and item[:4].lower() == 'mods' and missing(item):
                            lost.append((table, key, item))
                    if name in fields and (got := part(value)) is not None:
                        broken.append((table, key, fields[name], got))
                elif kind is float and name in fields:
                    broken.append((table, key, fields[name], value))
    return broken, lost


def _references(ctx, found):
    """Fields that name another record, read from the game's own table definitions."""
    for key, row in ctx.rows('InteractCfg').items():
        if isinstance(row.get('npc'), int) and row['npc'] > 0 and not ctx.has('PersonCfg', row['npc']):
            found('bad', 'InteractCfg', key, f'闲聊人物 {row["npc"]} 已不存在。')
    for table in ctx.names():
        if table in ('TalkCfg', 'OptionCfg'):
            continue
        rows = ctx.rows(table)
        if not rows:
            continue
        for field in ctx.store.table_schema(table).get('fields', []):
            target = (field.get('range') or {}).get('table') if isinstance(field, dict) else None
            if not target or target in ('TalkCfg', 'OptionCfg') or field['name'] == 'id':
                continue
            target = 'ItemCfg / BookCfg' if target == 'ItemCfg' else target  # a book is an item: 肖清雅 owns number 3308
            if not ctx.native or not any(ctx.store.catalog_rows(t) or ctx.rows(t) for t in re.split(r'\s*/\s*', target)):
                continue
            for key, row in rows.items():
                value = row.get(field['name'])
                for item in value if isinstance(value, list) else [value]:
                    if isinstance(item, (int, float)) and not isinstance(item, bool) and item > 0 and not ctx.has(target, item):
                        found('bad', table, key, f'“{field.get("label") or field["name"]}”指向的内容 {int(item)} 已不存在。')


def run(store, project_id, api):
    """Reading happens under the lock, thinking outside it: pages open and saves go through while a big mod is examined.
    Several windows that ask for the same state of a mod share one examination."""
    import save_all
    from bench_api import at_once
    for last in (False, False, True):
        try:
            project = store.project(project_id)
            return at_once(('check', project_id, store.revision(project), save_all.live_stamp(project)), lambda: _run(store, project_id, api), store.lock)
        except api.ApiError as error:  # saved in the meantime: look at the new state
            if last or error.code != 'conflict':
                raise


def _media(folder):
    """(a mark that changes with the names, sizes and times of the pictures and sounds, so that a file that was just added
    counts at the next look; their names inside the mod in small letters)."""
    out, todo = [], [str(folder / name) for name in ('Textures', 'Audios')]
    while todo:
        try:
            with os.scandir(todo.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        todo.append(entry.path)
                    else:
                        state = entry.stat(follow_symlinks=False)
                        out.append((entry.path, state.st_size, state.st_mtime_ns))
        except OSError:
            continue
    skip = len(str(folder)) + 1
    return hash(tuple(sorted(out))), {path[skip:].replace('\\', '/').casefold() for path, _, _ in out}


def _run(store, project_id, api):
    import save_all
    media, files = _media(store.project(project_id).path)
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        revision = store.revision(project)
        stamp = (project_id, revision, str(store.table_stamp()), save_all.live_stamp(project), media)
        with _lock:
            if stamp in _cache:
                return _cache[stamp]
        ctx = Context(store, project, api)
        ctx.load()
    issues, seen = [], set()

    def found(level, table, ident, problem, **more):
        key = (table, str(ident), problem)
        if key in seen or len(issues) >= LIMIT:
            return
        seen.add(key)
        issues.append({'level': level, 'table': table, 'id': str(ident), 'name': label(ctx.rows(table).get(str(ident)) or {}), 'problem': problem, **more})

    with store.catalog_scope():
        import config_doctor
        report, _ = config_doctor.inspect(store, project_id, api)
        for item in report['issues']:
            issues.append({'level': 'bad', 'file': item['path'], 'name': item['path'].rsplit('/', 1)[-1], 'problem': item['message'], 'repairable': bool(item.get('fixable'))})
        for path in [p for p in getattr(api, 'damaged_notes', {}) if str(project.path) in p]:
            issues.append({'level': 'warn', 'file': 'StudentAgeStudio/' + re.split(r'[\\/]', path)[-1], 'name': re.split(r'[\\/]', path)[-1], 'problem': '编辑记录已损坏，已按空内容处理。原文件保存在 StudentAgeStudio/Backups/damaged。', 'repairable': False})
        _story(ctx, found)
        _references(ctx, found)
        broken, lost = _values(ctx, files)
        for table, key, field, got in broken:  # the game drops the whole row then, 5.0 included
            found('bad', table, key, f'“{field}”应为整数，当前写作 {got}，游戏会忽略整条内容。')
        _demands(ctx, found)
        import bench_api
        for key, text in _waiting(ctx, bench_api.event_links(store, project_id, api)['links']).items():
            found('bad', 'EvtCfg', key, text)
        for table, key, text in lost:
            name = re.split(r'[\\/]', text)[-1]
            found('bad', table, key, f'文件“{name}”不在模组中，游戏中无法显示或播放。')
        for table, rule in RULES.items():
            for key, row in ctx.rows(table).items():
                try:
                    for level, problem in rule(row, ctx):
                        found(level, table, key, problem)
                except (TypeError, ValueError, AttributeError, KeyError, IndexError):
                    found('bad', table, key, '数据格式有误，游戏可能无法读取。')
        if ctx.rows('EndingPartCfg'):
            import ending_rules
            try:
                notes = ending_rules.check(store, {'projectId': project_id, 'rows': ctx.rows('EndingPartCfg')}, api)['notes']
            except api.ApiError:  # one of the tables it reads is damaged and already named above
                notes = []
            for note in notes:
                found('warn', 'EndingPartCfg', note['id'], note['problem'], **({'fix': note['fix']} if 'fix' in note else {}))
        issues.sort(key=lambda i: i['level'] != 'bad')
        result = {'revision': revision, 'issues': issues, 'bad': sum(i['level'] == 'bad' for i in issues), 'warn': sum(i['level'] != 'bad' for i in issues), 'more': len(issues) >= LIMIT}
        with _lock:
            _cache.clear()
            _cache[stamp] = result
        return result
