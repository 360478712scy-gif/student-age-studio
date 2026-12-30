"""One change in many places: where a word stands, a name that becomes another one everywhere, a storyline that happens a year later.

An AI tool that has to touch every line of a mod by itself forgets some and gets others wrong. Here the whole mod is gone
through in one step. What would be changed is shown first and written only when it is asked for a second time.
"""
import collections
import re

import save_all
import server
from plain import clone
from studio_agent import AgentError, SEVERAL, choices, is_number, speaker_of
from studio_logic import GRADES, is_time, round_text, season_of, span_text, when

STORY = {'TalkCfg': 'talks', 'OptionCfg': 'options', 'EvtCfg': 'events'}
SAID = {'TalkCfg': ('content', 'roleName', 'showTxt'), 'OptionCfg': ('content', 'showTxt'), 'EvtCfg': ('title', 'content', 'desc')}
UNSEEN = {'url', 'urls', 'url2', 'icon', 'img', 'imgs', 'gaozhongUrl', 'l2d', 'l2d2', 'key', 'state', 'color'}  # names of files and marks, never words
BESIDE = {'EventFolderCfg': '剧情线', 'EventNoteCfg': '事件备注', 'StoryOutlineCfg': '剧情大纲', 'PersonOutfitCfg': '服装名称', 'SwitchNoteCfg': '开关名称'}
SHOWN = 80
SMALL = set('的地得是不在了和与跟也就都把被让给对说有没会要能这那你我他她它们很还又才再着过吗吧呢啊')  # what follows a name in any sentence makes no other word of it


# ── every text of a mod ──
def _in(value, path=()):
    if isinstance(value, str):
        if save_all.worded(value):
            yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            if k not in UNSEEN:
                yield from _in(v, (*path, k))
    elif isinstance(value, list):
        for n, v in enumerate(value):
            yield from _in(v, (*path, n))


def _put(row, path, text):
    for step in path[:-1]:
        row = row[step]
    row[path[-1]] = text


def tables(author, pid, doc, notes=True, ordered=True):
    """{table: {number: row}} of everything the mod itself holds."""
    keys = lambda key: sorted(doc['_own'].get(key, ()), key=lambda k: (len(k), k)) if ordered else doc['_own'].get(key, ())
    out = {t: {k: doc[key][k] for k in keys(key) if isinstance(doc[key].get(k), dict)} for t, key in STORY.items()}
    project = author.store.project(pid)
    for name in author.store.cfg_files(project):
        name = name.removesuffix('.json')
        if name.endswith('Cfg') and name not in out:
            out[name] = {k: r for k, r in author.store.editing_rows(project, name).items() if isinstance(r, dict)}
    return {**out, **({t: author._side(pid, t) for t in BESIDE} if notes else {})}


def words(rows):
    """(table, number, place in the row, text) of everything somebody reads."""
    for table, found in rows.items():
        for key, row in found.items():
            if table in SAID:
                for field in SAID[table]:
                    if row.get(field) and isinstance(row[field], str):
                        yield table, key, (field,), row[field]
            else:
                yield from ((table, key, path, text) for path, text in _in(row))


class Places:
    """What a place is called: the story of a line, the name of a record."""

    def __init__(self, author, pid, doc):
        self.author, self.doc, self.labels = author, doc, dict(BESIDE)
        self.asked = {str(o): k for k in doc['_own'].get('talks', ()) for o in choices(doc['talks'].get(k))}

    def event(self, table, key):
        """The event a line, an option or a remark belongs to."""
        if table in ('EvtCfg', 'EventNoteCfg'):
            return int(key)
        line = self.asked.get(key) if table == 'OptionCfg' else key if table == 'TalkCfg' else None
        if line is None:
            return int(key) // 100 if table == 'OptionCfg' and str(key).isdigit() else None
        return next(iter(self.doc.get('talkOwners', {}).get(line) or []), None) or int(line) // 1000

    def label(self, table):
        if table not in self.labels:
            try:
                self.labels[table] = self.author.store.table_schema(table).get('label') or table
            except server.ApiError:
                self.labels[table] = table
        return self.labels[table]

    def say(self, table, key, path=()):
        event = self.event(table, key)
        if event is not None and table != 'EvtCfg':
            title = (self.doc['events'].get(str(event)) or {}).get('title')
            what = {'TalkCfg': '显示名称' if path[:1] == ('roleName',) else '对话', 'OptionCfg': '选项', 'EventNoteCfg': '备注'}[table]
            return f'事件“{title or event}”的{what} {key}' if table != 'EventNoteCfg' else f'事件“{title or event}”的备注'
        return f'{self.label(table)} {key}'


def _cut(text, at, size, room=16):
    a, b = max(0, at - room), at + size + room
    return ('…' if a else '') + text[a:b].replace('\n', ' ') + ('…' if b < len(text) else '')


def search(author, pid, doc, wanted):
    """({event: [its lines and options with the word]}, [other records with the word])."""
    place, lines, others = Places(author, pid, doc), {}, {}
    for table, key, path, text in words(tables(author, pid, doc)):
        at = text.casefold().find(wanted)
        if at < 0:
            continue
        seen = _cut(text, at, len(wanted), 24)
        if table in ('TalkCfg', 'OptionCfg'):
            row = doc[STORY[table]][key]
            lines.setdefault(str(place.event(table, key)), []).append({'id': int(key), **({'speaker': author._person_name(doc, speaker_of(row))} if table == 'TalkCfg' else {'option': True}), ('displayName' if path == ('roleName',) else 'text'): seen})
        elif table != 'EvtCfg':
            others.setdefault((table, key), (path, seen))
    return lines, [(table, key, path, seen) for (table, key), (path, seen) in others.items()]


def count(author, pid, word):
    """In how many places of a mod a word stands."""
    return sum(word in text for *_, text in words(tables(author, pid, author._load(pid, True)[1])))


# ── which events ──
def _scope(author, pid, doc, storyline, events):
    """Numbers of the events a change is limited to, or nothing for the whole mod."""
    if storyline in (None, '') and events is None:
        return None
    chosen = [author._event_id(doc, e) for e in (events if isinstance(events, list) else [events])] if events is not None else []
    if storyline not in (None, ''):
        folders = author._side(pid, 'EventFolderCfg')
        found = next((f for f in folders.values() if f.get('name') == str(storyline).strip()), None)
        if not found:
            raise AgentError(f'没有名为“{storyline}”的剧情线。现有：{SEVERAL(f.get("name") or "" for f in folders.values()) or "无"}。')
        chosen += [int(e) for e in found.get('events') or [] if author._own(doc, 'events', e)]  # an original event that was given back may still be listed
    alien = next((e for e in chosen if not author._own(doc, 'events', e)), None)
    if alien:
        raise AgentError(f'{alien} 是原版事件。请先用 adopt_original 放进模组，或只写本模组的事件。')
    if not chosen:
        raise AgentError('没有选中任何事件。')
    return set(chosen)


def _mates(rows, table, key):
    """What goes with a record: the answers of a message, the comments under a post."""
    block = lambda t, n: [(t, k) for k in rows.get(t, {}) if k.isdigit() and int(k) // 100 == n]
    return block(table, int(key) // 100) if table == 'PhoneMsgCfg' and key.isdigit() else [(table, key), *(block('KZoneCommentCfg', int(key)) if table == 'KZoneContentCfg' and key.isdigit() else ())]


def _records(author, pid, doc, rows, given):
    """{(table, number)} of the records beside the events that a change is meant for as well."""
    import studio_records
    if not isinstance(given, dict):
        raise AgentError('records 应为 {表: [编号或名称]}，例如 {"ActionCfg": ["晨跑"], "PhoneMsgCfg": [1200001]}。')
    sheet, out = studio_records.Sheet(author, {'id': pid}, doc), set()
    for table, wanted in given.items():
        table = author._known_table(table)
        if table in STORY:
            raise AgentError('事件与对话的范围写 storyline 或 events，records 只写其他表。')
        for value in studio_records.listed(wanted):
            hits = [str(int(value))] if is_number(value) else [k for k, r in rows.get(table, {}).items() if studio_records.bare(sheet.called(table, k, r)) == studio_records.bare(value)]
            if len(hits) > 1:
                raise AgentError(f'{table} 中有多条记录名为“{value}”，请写编号：{SEVERAL(hits[:8])}。')
            key = next(iter(hits), None)
            if key not in rows.get(table, {}):
                raise AgentError(f'{table} 中没有本模组的记录“{value}”。编号可用 find 查找。')
            out.update(_mates(rows, table, key))
    return out


class Course:
    """What comes before a turn of the story and what comes after it: by the events that wait for each other, else by the time."""

    def __init__(self, author, doc, event):
        import studio_plot
        self.doc, self.event, self.plot, self.asks, self.author = doc, event, studio_plot, {}, author
        self.owners = studio_plot.homes(doc)
        self.known, self.turn = {event: None}, self.span((doc['events'].get(str(event)) or {}).get('condition'))
        self.before = studio_plot.behind(doc, event)

    @staticmethod
    def span(condition):
        rounds, timed = when(condition)
        return (min(rounds), max(rounds)) if timed and rounds else None

    def after(self, event):
        """True: only after the turn. False: before it. None: it may come on either side, or it is the turn itself."""
        if event not in self.known:
            self.known[event] = None  # events that wait for each other in a ring
            row = self.doc['events'].get(str(event)) or {}
            self.known[event] = False if event in self.before else self.asked(row.get('condition'))
        return self.known[event]

    def asked(self, condition):
        """The same of a list of conditions."""
        line, option = self.owners
        waits = [{v if sort == 1 else option(v) if sort == 2 else line(v) for v in them} for got in map(self.plot.asked, condition or []) if got and got[1] for sort, _, them in [got]]
        if any(all(e == self.event or self.after(e) for e in one) for one in waits if one):
            return True
        mine = self.span(condition)
        if mine and self.turn and (mine[0] > self.turn[1] or mine[0] >= self.turn[0] and self.turn[0] == self.turn[1]):
            return True
        return False if mine and self.turn and mine[1] < self.turn[0] or waits and all(any(self.after(e) is False for e in one) for one in waits if one) and not mine else None

    def record(self, table, key, rows):
        """The same of a record: an ending comes after everything, an answer goes with the message it belongs to."""
        import references
        if table in ('EndingPartCfg', 'EndingOptionCfg', 'EndingDatingCfg'):
            return True
        if table not in self.asks:
            fields = {f['name']: f for f in self.author.store.table_schema(table).get('fields', []) if isinstance(f, dict) and f.get('name')}
            self.asks[table] = [f for f, kind in references.commands(fields.values()).items() if kind == 'condition' and f not in ('demand', 'interactable')]
        head = str(int(key) // 100 * 100 + 1) if table == 'PhoneMsgCfg' and key.isdigit() else str(int(key) // 100) if table == 'KZoneCommentCfg' and key.isdigit() else key
        if table == 'KZoneCommentCfg':
            return self.record('KZoneContentCfg', head, rows)
        row = rows.get(table, {}).get(head) or {}
        found = [self.asked(row.get(f)) for f in self.asks[table] if row.get(f)]
        return True if True in found else False if False in found else None


# ── a word that becomes another one ──
LETTER = re.compile('[\u4e00-\u9fff]')
OFTEN = 500  # so many times in the original makes a pair of letters one of the commonest words: 一点, 一个, 今天
MEASURES = '条张把间座栋层所家本册支枝根块片朵棵株头匹辆架台部件套双对副幅篇首封份顿场阵届名口扇盏面颗粒滴杯瓶碗盒包袋盘箱桶罐串束团堆排行列段道股丝声句页笔门节堂期处'
MEASURE = re.compile('(?:[这那哪每某几两半整一二三四五六七八九十]|\\d)([' + MEASURES + '])(?:[\u4e00-\u9fff]{1,8}的|[大小新旧老空破])?$')
INSIDE = '里上中内'  # one of them goes with a place: 教室里, 天台上


class Borders:
    """Whether a word that is found in a text is meant there, or only shares its letters with others: “小夏” in “小夏令营”, “天台” in
    “今天台上”. The dialogue of the original game says how firmly letters belong together. A pair that never stands by itself (“室里”,
    always behind 教 or 办公) proves nothing, nor do the names of people, and a word the game uses itself needs more to be an accident."""

    def __init__(self, author, pid, old):
        self.people = {str(r.get('name') or '') for r in author._rows(pid, 'PersonCfg').values()} - {''}
        said, ends = author.store.original_dialogue.prose(), {c for w in old for c in (w[:1], w[-1:])}
        for name in sorted(self.people, key=len, reverse=True):
            said = said.replace(name, '　') if len(name) > 1 and ends & set(name) else said
        self.said, self.counts, self.alone, self.measured, self.longer = said, {}, {}, {}, {w: [n for n in self.people if w in n and not n.endswith(w) and len(n) < 4] for w in old if len(w) > 1}  # 林晚晴 is somebody else than 林晚, 程良妈妈 is called after 程良
        self.whole = set()  # those that are a line of their own from the first letter to the full stop

    def count(self, text):
        if not self.counts and self.said:  # every letter and every pair at once: a name may stand on thousands of lines
            self.counts = {**collections.Counter(self.said), **collections.Counter(map(''.join, zip(self.said, self.said[1:])))}
        if text not in self.counts:
            self.counts[text] = self.said.count(text) if len(text) > 2 else 0
        return self.counts[text]

    def tie(self, a, b, word=''):
        """How often the rarer of two pieces stands beside the other, 0 to 1. Where one of them is the edge of `word` itself it says nothing."""
        found = self.count(a + b) / max(1, min(self.count(a), self.count(b)))
        if word and found >= .02 and self.count(word):
            last, own = a == word[-1:], self.count(word)
            found = (self.count(a + b) - self.count(word + b if last else a + word)) / max(1, min(self.count(a) - own * last, self.count(b) - own * (not last)))
        return found

    def free(self, pair, front):
        """Whether a sentence or a clause can begin (or end) with these letters, as it can with a word."""
        if (pair, front) not in self.alone:
            beside = [self.said[m.start() - 1:m.start()] if front else self.said[m.end():m.end() + 1] for m, _ in zip(re.finditer(re.escape(pair), self.said), range(400))]
            self.alone[pair, front] = len(beside) < 5 or sum(not LETTER.match(c) or c in SMALL for c in beside) >= .1 * len(beside)
        return self.alone[pair, front]

    def other(self, text, start, end):
        """The word that stands there instead of the one that was looked for, or nothing."""
        word, before, behind = text[start:end], text[max(0, start - 1):start], text[end:end + 2]
        if word in self.whole and LETTER.match(before):  # “好。” is a line, and not the end of “我写不好。”
            return re.split('[，。！？；：、…]', text[:start])[-1] + word
        name = next((n for n in self.longer.get(word, ()) for at in [text.find(n, max(0, start - len(n)), end + len(n))] if at >= 0 and at <= start and end <= at + len(n)), None)
        if name or len(word) < 2 or not self.said:
            return name
        known, found, left, right = self.count(word) >= 5, [], 0, 0
        bar = .3 if known else .1
        if LETTER.match(behind) and behind[0] not in SMALL:
            pair, more = word[-1] + behind[0], len(behind) > 1 and LETTER.match(behind[1])
            right = self.tie(word[-1], behind[0], word) if self.free(pair, True) else 0
            right = 0 if more and self.tie(*behind) > right else right  # “见面” holds together better than “台见”
            if more and 0 < self.count(behind) <= 50 and self.count(word[-1] + behind) == self.count(behind) and 2 * self.count(behind) >= self.count(pair) and text not in self.said:
                found.append((1, word[-1] + behind))  # 令营 is said nowhere without 夏
            if right >= bar or right >= .1 and self.count(pair) >= OFTEN:
                found.append((right, pair))
        elif LETTER.match(behind) and self.count(word[-1] + behind[0]) >= 20 and self.free(word[-1] + behind[0], True):  # 记得, 除了, 现在 are words of their own and begin a clause; nothing does with the end of a name and 的
            right = self.tie(word[-1], behind[0], word)
            if right >= (.3 if known else .2):
                found.append((right, word[-1] + behind[0]))
        if LETTER.match(before) and before not in SMALL:
            left = self.tie(before, word[0], word) if self.free(before + word[0], False) else 0
            if left >= bar or left >= .1 and self.count(before + word[0]) >= OFTEN:
                found.append((left, before + word[0]))
        if not found and min(left, right) >= (.04 if known else .02):  # both ends hang on something else: “登陆鸣笛”
            found.append((left + right, f'{before}{word[0]}、{word[-1]}{behind[0]}'))
        return max(found)[1] if found else None

    def suits(self, text, start, old, new):
        """What stands around a new word and does not go with it, as the original writes: “这间天台”, “天台里”. [(what, what is usual)]"""
        out, found, behind = [], MEASURE.search(text[max(0, start - 14):start]), text[start + len(new):start + len(new) + 2]
        if not self.said or old[-1:] == new[-1:]:
            return out
        if found:
            if new not in self.measured:
                self.measured[new] = re.findall(f'[这那哪每某几两半整一二三四五六七八九十]([个{MEASURES}])(?={re.escape(new)})', self.said)
            used = sorted(set(self.measured[new]), key=lambda m: -self.measured[new].count(m))
            if found[1] not in used:
                out.append((found[0] + new, [found[0].replace(found[1], m, 1) + new for m in used[:3]]))
        if behind[:1] in tuple(INSIDE) and behind[1:] not in tuple('面边头来去课学班车楼方'):
            best = sorted(INSIDE, key=lambda m: -self.count(new + m))
            if self.count(new + best[0]) >= max(3, 10 * self.count(new + behind[0])):
                out.append((new + behind[0], [new + m for m in best[:2] if self.count(new + m)]))
        return out


def _swap(text, change, keep, borders=None):
    """(new text, [(place that was left alone, what was looked for, the word that stands there)], [(place in the new text, old word, new word)])."""
    held, left, put, moved = [m.span() for k in keep for m in re.finditer(re.escape(k), text)] if keep else [], [], [], [0]

    def one(m):
        if any(a < m.end() and m.start() < b for a, b in held):
            return m[0]
        other = borders and not any(k in m[0] and k != m[0] for k in change) and borders.other(text, *m.span())  # a longer phrase was written down on purpose
        if other:
            left.append((m.start(), m[0], other))
            return m[0]
        put.append((m.start() + moved[0], m[0], change[m[0]]))
        moved[0] += len(change[m[0]]) - len(m[0])
        return change[m[0]]
    return re.sub('|'.join(map(re.escape, sorted(change, key=len, reverse=True))), one, text), left, put


def _write(author, draft, rows, changed, summary):
    """These texts, everything in one save."""
    tables_ = {}
    for (table, key), new in changed.items():
        if table in STORY:
            draft.row(STORY[table], key).update(new)
        else:
            part = tables_.setdefault(table, {'set': {}, 'remove': [], 'base': {}})
            part['set'][key], part['base'][key] = new, clone(rows[table][key])
    return author._save(draft, summary, tables_)


def _answer(author, draft, rows, changed, listed, apply, more):
    count = {}
    for table, _ in changed:
        count[table] = count.get(table, 0) + 1
    names = Places(author, draft.id, draft.doc)
    said = {'places': len(changed), 'in': {names.label(t): n for t, n in count.items()}, **more}
    if not changed:
        return {**said, 'note': '没有需要修改的内容。'}
    if apply is not True:
        return {'preview': True, **said, 'changes': listed[:SHOWN], **({'moreChanges': f'另有 {len(listed) - SHOWN} 处未列出，用 storyline 或 events 分批查看。'} if len(listed) > SHOWN else {}), 'note': '尚未写入。逐条核对后，加上 apply=true 再次调用即写入；不应改动的词写进 keep。'}
    return _write(author, draft, rows, changed, {**said, 'changes': listed[:SHOWN]})


# ── one thing in the place of another ──
SWAPS = {'background': ('BgCfg', '背景'), 'place': ('MapCfg', '地点'), 'person': ('PersonCfg', '人物'), 'item': ('ItemCfg', '物品'), 'cg': ('CGCfg', 'CG'), 'action': ('ActionCfg', '行动'), 'state': ('PersonStateCfg', '状态')}
HOUR = re.compile('（(夕|夜|雨|阴)）$')  # the same scene at another time of the day
DOORS = {1, 2, 3, 4, 5, 6, 7, 8, 11, 17}  # the only places where the game looks for a story when somebody comes in or goes


def _scenes(author, doc, old, new, notes):
    """{background: the one in its place}. A scene is meant with its evening and its night, unless one of them is named."""
    import asset_labels
    title = {int(k): asset_labels.asset_name(r, 'background') for k, r in doc.get('backgrounds', {}).items() if str(k).isdigit() and isinstance(r, dict)}
    bare = lambda name: HOUR.sub('', name)
    hour = lambda name: (HOUR.search(name) or ['', ''])[1]
    scene = lambda value: {} if is_number(value) or HOUR.search(str(value)) else {k: hour(n) for k, n in title.items() if bare(n) == str(value).strip()}
    mine, theirs = scene(old), {}
    for k, at in sorted(scene(new).items()):
        theirs.setdefault(at, k)
    if not mine or not theirs:
        one = author._background(doc, new)
        return dict.fromkeys(mine or [author._background(doc, old)], one)
    spare = theirs.get('', next(iter(theirs.values())))
    lost = sorted({at for at in mine.values() if at not in theirs})
    notes += [f'“{str(new).strip()}”没有（{"、".join(lost)}）的版本，这些句子改用“{title[spare]}”。'] if lost and any(lost) else []
    return {k: theirs.get(at, spare) for k, at in mine.items()}


def _exchange(author, pid, doc, given):
    """({table: {number: the one in its place}}, remarks) of what an author wants to see exchanged."""
    import studio_records
    out, notes, sheet = {}, [], studio_records.Sheet(author, {'id': pid}, doc)
    if not isinstance(given, dict) or not given or any(not isinstance(v, dict) or not v for v in given.values()):
        raise AgentError('swap 应为 {类别: {原来的: 换成的}}，例如 {"background": {"中学操场": "黄金海滩"}, "place": {"学校操场": "黄金海滩"}}。类别：' + '、'.join(f'{k} {title}' for k, (_, title) in SWAPS.items()) + '。')
    for kind, pairs in given.items():
        found = next(((k, t, title) for k, (t, title) in SWAPS.items() if kind in (k, t, title)), None)
        if not found:
            raise AgentError(f'swap 没有类别“{kind}”。可用：' + '、'.join(f'{k} {title}' for k, (_, title) in SWAPS.items()) + '。' + ('换曲用 set_music 或 score_event。' if kind in ('music', '音乐', 'AudioCfg') else ''))
        kind, table, title = found
        for old, new in pairs.items():
            if kind == 'background':
                turned = _scenes(author, doc, old, new, notes)
            else:
                seek = lambda v: author._place(pid, v) if kind == 'place' else author._speaker(doc, v) if kind == 'person' else int(v) if is_number(v) and str(int(v)) in sheet.rows(table) else sheet.seek([table], v, f'swap 的{title}')
                turned = {seek(old): seek(new)}
                if kind == 'person' and any(v < 1 for v in (*turned, *turned.values())):
                    raise AgentError('主角与旁白不能这样替换。逐句改写用 edit_line 的 speaker。')
            out.setdefault(table, {}).update({str(int(a)): int(b) for a, b in turned.items() if a != b})
    if not any(out.values()):
        raise AgentError('swap 中原来的与换成的相同。')
    return out, notes


def _once_each(table, row, before):
    """Two people have become one: nobody is named twice in one place."""
    if table == 'TalkCfg':
        for field in ('roleIds', 'highlights'):
            if isinstance(row.get(field), list):
                row[field] = list(dict.fromkeys(row[field]))
        # The same movement twice stays with one and the same person, who may go there and back. Of two who have become one, one is enough.
        was, roles, first, kept = before.get('roles'), row.get('roles'), {}, []
        if isinstance(roles, list) and isinstance(was, list) and len(was) == len(roles):
            for old, new in zip(was, roles):
                if isinstance(new, list) and len(new) > 1 and isinstance(old, list) and old and first.setdefault((new[0], new[1]), old[0]) != old[0]:
                    continue
                kept.append(new)
            row['roles'] = kept
    if table == 'KZoneContentCfg' and isinstance(row.get('thumbs'), list):
        first = {}
        for like in row['thumbs']:
            if isinstance(like, list) and like and (like[0] not in first or like[1:] < first[like[0]][1:]):
                first[like[0]] = like
        row['thumbs'] = list(first.values())
    return row


def _put_in(author, pid, doc, rows, changed, mapping, fits, place, listed):
    """Every record in the range that names one of these gets the other one."""
    name, titles, wanted = author.names(pid, doc)[0], {t: title for t, title in SWAPS.values()}, tuple(old for found in mapping.values() for old in found)
    ids, moved = author.store.record_ids, {int(k): v for k, v in mapping.get('MapCfg', {}).items()}
    for table, found in rows.items():
        if table in BESIDE:
            continue
        mine = {k: changed.get((table, k)) or r for k, r in found.items() if fits(table, k) is True and any(old in text for text in [str(r)] for old in wanted)}
        turned = ids.rewrite(table, mine, mapping) if mine else {}
        for key, row in turned.items():
            told = [f'{titles[t]}“{name(t, int(old))}” → “{name(t, new)}”' for t, pairs in mapping.items() for old, new in pairs.items() if _names(mine[key], row, int(old), new)]
            code = row.get('type') if table == 'EvtCfg' else 0
            if moved and isinstance(code, int) and 800 < code < 1000 and code % 100 in moved:  # coming into a place, leaving one: the kind of the event names it
                to = moved[code % 100]
                if to not in DOORS:
                    raise AgentError(f'“{row.get("title")}”的触发时机为{"进入" if code > 900 else "离开"}“{name("MapCfg", code % 100)}”，“{name("MapCfg", to)}”没有这种时机。先用 update_event 改写它的 when，或不把它列入范围。')
                row['type'] = code - code % 100 + to
                told.append(f'触发地点“{name("MapCfg", code % 100)}” → “{name("MapCfg", to)}”')
            if told:
                changed[table, key] = _once_each(table, row, mine[key]) if mapping.get('PersonCfg') else row
                said = next((re.sub(r'\s+', ' ', row[f])[:16] for f in ('content', 'name', 'text', 'desc') if isinstance(row.get(f), str) and row[f].strip()), '')
                listed.append({'where': place.say(table, key) if table != 'EvtCfg' else f'事件“{row.get("title") or key}”', **({'of': said} if said and table != 'EvtCfg' else {}), 'text': '；'.join(told)})


def _names(before, now, old, new):
    """Whether this number stood somewhere in a record and the other one stands there now."""
    if isinstance(before, dict) and isinstance(now, dict):
        return any(_names(v, now.get(k), old, new) for k, v in before.items())
    if isinstance(before, list) and isinstance(now, list):
        return any(_names(a, b, old, new) for a, b in zip(before, now))
    return before == old and now == new and before != now


def _bindings(author, draft, changed, mapping):
    """The editor keeps in words of its own where a dialogue outside the events is played: those follow the records."""
    import external_dialogues
    from external_usages import KINDS
    ids = author.store.record_ids
    turn = lambda value, *tables_: ids.remap(value, {a: b for t in tables_ for a, b in mapping.get(t, {}).items()})
    for key, folder in author._call(external_dialogues.load, author.store, draft.id, server, True)['folders'].items():
        uses = clone(folder.get('uses') or []) if isinstance(folder, dict) else []
        for use in uses:
            kind = KINDS.get(use.get('kind')) if isinstance(use, dict) else None
            if not kind or (kind['table'], str(use.get('recordId'))) not in changed:
                continue
            for field, tables_ in (('npc', ('PersonCfg',)), ('item', ('ItemCfg',))):
                if field in use:
                    use[field] = turn(use[field], *tables_)
            for field in ('params', 'baseParams'):
                if isinstance(use.get(field), dict):
                    use[field] = ids.rewrite(kind['table'], {'0': use[field]}, mapping)['0']
        if uses != (folder.get('uses') if isinstance(folder, dict) else None) and uses:
            draft.outside[key] = {**clone(folder), 'uses': uses}


# ── the range of a change ──
def _range(author, pid, doc, rows, place, storyline, events, records, since):
    """fits(table, number): True where a change is meant for, False where it is not, None where nobody can tell on which side of the turn it lies."""
    inside, beside = _scope(author, pid, doc, storyline, events), _records(author, pid, doc, rows, records) if records else set()
    course = Course(author, doc, author._event_id(doc, since)) if since not in (None, '') else None
    if inside is None and not beside and not course:
        return lambda table, key: True, False
    known = {}

    def fits(table, key):
        if (table, key) in beside:
            return True
        if (table, key) not in known:
            event = place.event(table, key)
            told = event is not None and str(event) in doc['events']
            if inside is not None and (event is None or event not in inside):
                known[table, key] = False
            elif course:
                known[table, key] = course.after(event) if told else None if table in STORY or table in BESIDE else course.record(table, key, rows)
            else:
                known[table, key] = inside is not None
        return known[table, key]
    return fits, True


def replace(author, mod, change=None, keep=(), storyline=None, events=None, apply=False, swap=None, records=None, since=None):
    """Words that become others wherever somebody reads them, and people, places and pictures that take the place of others."""
    draft = author._draft(mod)
    doc, pid = draft.doc, draft.id
    if change is not None and (not isinstance(change, dict) or not change or any(not str(k).strip() or not isinstance(v, (str, int)) for k, v in change.items())):
        raise AgentError('replace 应为 {原词: 新词}，例如 {"沈知夏": "沈念初", "小夏": "小初"}。较长的词先匹配。')
    change, keep = {str(k): str(v) for k, v in (change or {}).items()}, [str(k) for k in (keep if isinstance(keep, list) else [keep]) if str(k or '').strip()]
    keep += [new for old, new in change.items() if old in new and new not in change]  # whatever has the longer name already, as a person renamed before, does not get it twice
    rows, place = tables(author, pid, doc), Places(author, pid, doc)
    mapping, notes = _exchange(author, pid, doc, swap) if swap is not None else ({}, [])
    fits, limited = _range(author, pid, doc, rows, place, storyline, events, records, since)
    hits = [(t, k, path, text) for t, k, path, text in words(rows) if any(w in text for w in change)] if change else []
    found, borders = [h for h in hits if fits(h[0], h[1]) is True], Borders(author, pid, change)
    borders.whole = {text for *_, text in found if text in change and text[-1] in '。！？…—”'}
    changed, listed, left, odd = {}, [], [], []
    for table, key, path, text in found:
        new, spared, put = _swap(text, change, keep, borders)
        left += [{'where': place.say(table, key, path), 'text': _cut(text, at, len(old)), 'word': word, 'near': text[max(0, at - 1):at + len(old) + 1].strip()} for at, old, word in spared]
        odd += [f'{place.say(table, key, path)}：{_cut(new, at, len(word))}（“{what}”' + (f'，原版写作{"、".join(f"“{u}”" for u in usual)}' if usual else '，原版没有可参照的用法') + '）' for at, was, word in put for what, usual in borders.suits(new, at, was, word)]
        if new != text:
            row = changed.setdefault((table, key), clone(rows[table][key]))
            _put(row, path, new)
            at = next((n for n, (a, b) in enumerate(zip(text, new)) if a != b), 0)
            listed.append({'where': place.say(table, key, path), 'text': _cut(new, at, 6)})
    if mapping:
        _put_in(author, pid, doc, rows, changed, mapping, fits, place, listed)
        _bindings(author, draft, changed, mapping)
    about = server.read_json(author.store.project(pid).path / 'manifest.json', {})
    more = {**({'left': left[:40], 'leftNote': ('' if len(left) <= 40 else f'共 {len(left)} 处，只列出前 40 处。') + 'left 中的位置属于另一个词（word），没有替换。确实要改时，把连同前后文字的说法也写进 replace，如 {"' + left[0]['near'] + '": …}。'} if left else {}),
            **({'check': {'以下句子的量词或方位词可能与新词不搭配，未自动修改，写入后用 edit_line 等改好': odd[:40] + ([f'另有 {len(odd) - 40} 处。'] if len(odd) > 40 else [])}} if odd else {}),
            **(_outside(author, pid, doc, rows, place, fits, hits, mapping, since) if limited else {}), **({'notes': notes} if notes else {}),
            **({'about': '模组名称或简介中也有这些词，需要由作者在“模组信息”中修改。'} if not limited and any(w in str(about.get(k) or '') for w in change for k in ('title', 'description')) else {})}
    return _answer(author, draft, rows, changed, listed, apply, more)


def _outside(author, pid, doc, rows, place, fits, hits, mapping, since):
    """What has the same words or names the same things and was not in the range: the action, the message and the post that go with a storyline
    lie in tables of their own, and whoever is not told of them forgets them."""
    import studio_records
    wanted, sheet, spots = tuple(old for found in mapping.values() for old in found), studio_records.Sheet(author, {'id': pid}, doc), {}
    for table, key, _, text in hits:
        spots.setdefault((table, key), text)
    for table, found in rows.items() if mapping else ():
        mine = {} if table in BESIDE else {k: r for k, r in found.items() if fits(table, k) is not True and any(old in text for text in [str(r)] for old in wanted)}
        for k, r in (author.store.record_ids.rewrite(table, mine, mapping) if mine else {}).items():
            if r != mine[k]:
                spots.setdefault((table, k), '')
    apart = {k: fits(*k) for k in spots if fits(*k) is not True}
    if not apart:
        return {}
    turn, stories, others, before, itself = author._event_id(doc, since) if since not in (None, '') else None, {}, {}, 0, 0
    for (table, key), side in apart.items():
        event = place.event(table, key)
        title = (doc['events'].get(str(event)) or {}).get('title') if event is not None else None
        if turn and event == turn:
            itself += 1
        elif turn and side is False:
            before += 1
        elif title:
            stories[f'{title}（{event}）'] = stories.get(f'{title}（{event}）', 0) + 1
        else:
            others.setdefault(table, {})[key] = (spots[table, key] or str(sheet.called(table, key, rows[table][key])) or place.say(table, key))[:40]
    said = '没有写明发生在前还是在后' if turn else '在范围之外'
    out = {**({'events': dict(list(stories.items())[:40])} if stories else {}), **({'records': {t: dict(list(found.items())[:20]) for t, found in others.items()}} if others else {})}
    return {**({'outside': out, 'outsideNote': f'以上内容{said}，没有改动。需要一起改时，事件写进 events，其他记录按编号写进 records，如 ' + '{"' + (next(iter(others), 'ActionCfg')) + '": [' + next(iter(next(iter(others.values()), {'编号': ''}))) + ']}。'} if out else {}),
            **({'beforeNote': '，'.join([*([f'该事件本身有 {itself} 处'] if itself else []), *([f'发生在它之前的有 {before} 处'] if before else [])]) + '，没有改动。'} if itself or before else {})}


# ── a storyline that happens some years later ──
HAN = '〇一二三四五六七八九'
YEAR = re.compile(r'(?<![\d.])(200[1-9]|201[0-3])(?=\s*(?:年|[春夏秋冬]|[./-]\d))|([二2][〇零○0][〇零○0一][〇零○0一二三四五六七八九])(?=年)|(?<!\d)(0[1-9])(?=年(?![前后来间]))')
CLASS = re.compile('(?<![大正腊年月])(' + '|'.join(GRADES[1:]) + ')')


def later(row, years):
    """A condition about time, moved by whole years; one without a year stays as it is."""
    row, at = list(row), (row[0], row[1])

    def rounds(r):  # the same season of another year; from 2007 on a year has six rounds instead of four
        year, season = season_of(min(r, 61))
        for wanted in (season, {'寒假': '冬', '暑假': '夏', '冬': '冬', '夏': '夏'}.get(season, season)):
            found = next((n for n in range(1, 62) if season_of(n) == (year + years, wanted)), None)
            if found:
                return found + (r - min(r, 61))
        return 62 if year + years > 2012 else 0
    if at == (1, 12):
        row[3:] = [v + years for v in row[3:]]
    elif at in ((2, 0), (2, 100), (2, -100)):
        row[2] = rounds(int(row[2]))
    elif at in ((2, 3), (2, 10), (2, 11), (2, 110), (2, 30)):
        row[2] += years
    elif at == (2, 20):
        row[2:4] = [v + years for v in row[2:4]]
    elif at in ((1, 1), (1, 2), (1, 0)):
        row[2] += years
    elif at == (1, 3):
        row[2:4] = [v + years for v in row[2:4]]
    elif at == (2, 12):
        row[2] = (row[2] + years) % 2
    return row


STAGES = re.compile('小学|初中|高中|中考|高考|小升初')


def _aged(text, years, keep):
    """Years between 2001 and 2013 and school years in a text, moved along; a year of another age is part of the story."""
    held = [m.span() for k in keep for m in re.finditer(re.escape(k), text)]
    free = lambda m: not any(a < m.end() and m.start() < b for a, b in held)

    def year(m):
        if not free(m):
            return m[0]
        if m[2]:
            digits = ''.join(str(HAN.index(c)) if c in HAN else {'零': '0', '○': '0'}.get(c, c) for c in m[2])
            if not digits.isdigit() or not 2001 <= int(digits) <= 2013:
                return m[0]
            zero = next((c for c in m[2] if c in '〇零○'), '〇')
            return ''.join(zero if d == '0' else HAN[int(d)] for d in str(int(digits) + years))
        return f'{int(m[3]) + years:02d}' if m[3] else str(int(m[1]) + years)

    def grade(m):
        to = GRADES.index(m[1]) + years
        return GRADES[to] if free(m) and 0 < to < len(GRADES) else m[0]
    return CLASS.sub(grade, YEAR.sub(year, text))


def shift(author, mod, years, keep=(), storyline=None, events=None, texts=True, apply=False):
    """The events of a storyline some years later (or earlier), with the messages that wait for them and the years they speak of."""
    draft = author._draft(mod)
    doc, pid = draft.doc, draft.id
    if not isinstance(years, int) or isinstance(years, bool) or not years or abs(years) > 12:
        raise AgentError('shift_years 应为整数，例如 1 为推迟一年，-1 为提前一年。')
    inside = _scope(author, pid, doc, storyline, events)
    if inside is None:
        raise AgentError('shift_years 需要写明 storyline（剧情线）或 events（事件）。')
    keep, rows, place = [str(k) for k in (keep if isinstance(keep, list) else [keep]) if str(k or '').strip()], tables(author, pid, doc), Places(author, pid, doc)
    import references
    changed, listed, moved, lost, beside = {}, [], [], [], set()  # beside: posts and messages that come only after these events

    def story(value):
        """The events of the mod that a list of conditions speaks of."""
        out = set()
        for c in value if isinstance(value, list) else ():
            if isinstance(c, list) and len(c) > 2 and c[0] == 3 and abs(c[1]) in (1, 2, 3, 30):
                table, factor = {1: ('EvtCfg', 1), 2: ('OptionCfg', 100), 3: ('TalkCfg', 1000)}.get(abs(c[1]), ('TalkCfg', 1000))
                out |= {place.event(table, str(int(v))) if table != 'EvtCfg' else int(v) for v in c[2:4] if isinstance(v, (int, float)) and v}
        return out
    for table, found in rows.items():
        if table in BESIDE or not found:
            continue
        fields = {f['name']: f for f in author.store.table_schema(table).get('fields', []) if isinstance(f, dict) and f.get('name')}
        asks = [f for f, kind in references.commands(fields.values()).items() if kind == 'condition']
        for key, row in found.items():
            mine = place.event(table, key) in inside if table in STORY else None
            for field in asks:
                now = row.get(field)
                told = story(now) if mine is None else set()
                if told and told <= inside:
                    beside.add((table, key))
                if not isinstance(now, list) or not any(is_time(c) for c in now):
                    continue
                if mine is None:
                    if (table, key) not in beside:
                        continue
                elif not mine:
                    continue
                new = [later(c, years) if is_time(c) else c for c in now]
                if new == now:
                    continue
                before, after = when(now)[0], when(new)[0]
                if before and not after or any(is_time(c) and c[0] == 1 and c[1] == 12 and not all(0 < v <= 12 for v in c[3:]) for c in new):
                    lost.append(f'{place.say(table, key)}（{span_text(now)}）' if table != 'EvtCfg' else f'“{row.get("title")}”（{span_text(now)}）')
                    continue
                changed.setdefault((table, key), clone(row))[field] = new
                name = f'“{row.get("title")}”（{key}）' if table == 'EvtCfg' else place.say(table, key) + ('“' + str(row.get('content') or row.get('name') or '')[:14] + '”' if table not in STORY else '')
                moved.append({'what': name, 'from': span_text(now), 'to': span_text(new)})
    # An entry of a guestbook names the round it appears in beside its condition, and its answers come with it.
    board, waiting = rows.get('KZoneMessageBoardCfg') or {}, {k for t, k in beside if t == 'KZoneMessageBoardCfg'}
    while more := {k for k, r in board.items() if k not in waiting and str(r.get('reply') or 0) in waiting}:
        waiting |= more
    for key in sorted(waiting, key=int):
        at = board[key].get('round') or 0
        to = later([2, 100, at], years)[2] if at else 0
        if at and not 1 <= to <= 61:
            lost.append(f'{place.say("KZoneMessageBoardCfg", key)}（{round_text(at)}）')
        elif at:
            changed.setdefault(('KZoneMessageBoardCfg', key), clone(board[key]))['round'] = to
            moved.append({'what': place.say('KZoneMessageBoardCfg', key) + '“' + str(board[key].get('content') or '')[:14] + '”', 'from': round_text(at), 'to': round_text(to)})
    if lost:
        raise AgentError(f'移动 {years} 年后超出游戏的时间范围（2001 至 2013 年），没有修改：' + '、'.join(lost[:6]) + '。')
    if texts is not False:
        root = lambda t, k: (t, k) if not str(k).isdigit() else ('KZoneContentCfg', str(int(k) // 100)) if t == 'KZoneCommentCfg' else (t, str(int(k) // 100 * 100 + 1)) if t == 'PhoneMsgCfg' else (t, k)  # comments go with their post, answers with the message they follow
        for table, key, path, text in words({t: r for t, r in rows.items() if t in STORY or t == 'EventNoteCfg' or t in {b for b, _ in beside} | {'KZoneCommentCfg'}}):
            if (place.event(table, key) in inside if table in STORY or table == 'EventNoteCfg' else root(table, key) in beside) and (new := _aged(text, years, keep)) != text:
                _put(changed.setdefault((table, key), clone(rows[table][key])), path, new)
                listed.append({'where': place.say(table, key, path), 'from': text[:80], 'to': new[:80]})
    # 初中 and 高中 are no grades: whether “上了初中” moves along with three years is for the author to say, but nobody should overlook it
    stage = lambda rounds: {0 if r < 27 else 1 if r < 45 else 2 for r in rounds}
    crossed = any(stage(when(rows['EvtCfg'].get(k, {}).get('condition'))[0]) != stage(when(changed[t, k]['condition'])[0]) for t, k in changed if t == 'EvtCfg' and 'condition' in changed[t, k])
    speak = [f'{place.say(table, key, path)}：{text[:60]}' for table, key, path, text in words({t: r for t, r in rows.items() if t in STORY}) if STAGES.search(text) and place.event(table, key) in inside] if crossed and texts is not False else []
    return _answer(author, draft, rows, changed, listed, apply, {'times': moved, **({'check': {'以下内容提到学段，未自动修改': speak[:40]}} if speak else {})})
