"""What AI tools can do to a mod: whole events, people, messages, posts, records and assets in one step, and a rehearsal.

This speaks the way an author thinks, "after that event", "from grade 7 to 9", "her winter clothes", and turns it into
numbers, conditions and rows. A call does what its answer says, or it writes nothing and says what to do instead. What is
unfinished in the content is saved all the same and comes back as `problems` to be put right.
"""
from plain import clone
import difflib
import json
import re
import sys
import traceback
import uuid
from pathlib import Path

import event_callers
import save_all
import server
import studio_agent
import wording
from studio_agent import AXIS_NAMES, ENTRY, FACES, NARRATOR, NOTHING, PROTAGONIST, SEVERAL, AgentError, Draft, Unknown, acts, choices, ids, is_number, near, number, speaker_of
from studio_logic import ALWAYS, NEEDS_CONDITION, NEVER, WHEN, chance, is_time, kind_text, logic, round_text, season_of, span_text, time_rows, when
from studio_plot import AGAIN, unique

SIDE = ('SwitchNoteCfg', 'EventFolderCfg', 'EventNoteCfg', 'StoryOutlineCfg', 'PersonOutfitCfg', 'PersonRomanceCfg')
STATES = {'草稿': 'draft', '编写中': 'doing', '待修改': 'fix', '已完成': 'done'}
COLORS = ['#f0b053', '#5fa9dc', '#ef8fb4', '#8bbf6a', '#9a86d6', '#e8705f', '#57b8ab', '#9aa7b1']
WAITS = {'after': [3, 1], 'not_after': [3, -1], 'after_option': [3, 2], 'after_line': [3, 3]}  # what an event waits for, and the condition that says so
EVENT_KEYS = {'staging', 'key', 'title', 'when', 'who', 'place', 'time', *WAITS, 'favor', 'gender', 'condition', 'chance', 'times', 'lines', 'copy_of', 'replace', 'split_at', 'before', 'exclude', 'storyline', 'state', 'note', 'action', 'item', 'state_id', 'target', 'then'}
STORY = {'TalkCfg': 'talks', 'OptionCfg': 'options', 'EvtCfg': 'events'}
NO_PERSON = (62, 60, 30, 131)  # kinds of events whose `npc` is an item, a state, an object or a club
TEXT_LIMIT = 60_000  # characters of a raw file that may go into a conversation at once


OFF = ('0', '停用', '不再出现', '关闭', 'off')  # as `times`: the event never comes
LINES_SEEN = (3, -3, 30, -30)  # the conditions [3, …] that ask for a line


class Fault(str):
    """A remark that asks for something to be done."""


def listed(value):
    return value if isinstance(value, list) else [] if value is None else [value]


class Named:
    """What a story calls its own. An event goes by its number, by its key in this call or in an outline, or by its title; an option or a
    line by its number, as “event.words”, by words that stand there only once, or as {"event", "text"}. Where several fit, all of them are named
    and none is picked. `coming`: {event: ([(line, words)], [(option, key, words, the line that asks, the first line behind it)])} for the
    events of a call that is still writing them. `loose`: what nobody knows yet is let through as 0."""
    BETWEEN = re.compile('[.．:：/]')

    def __init__(self, author, doc, known=None, picks=None, coming=None, loose=False):
        self.a, self.doc, self.known, self.picks, self.coming, self.loose, self.outlines = author, doc, known, picks or {}, {} if coming is None else coming, loose, None
        self.planned, self.digits = {}, frozenset()  # {event: {key of a choice: its words in the outline}}; keys of this call that look like numbers

    def seek(self, table, value, label):
        """For a condition or an effect: the number that belongs into it."""
        try:
            return self.event(value, label) if table == 'EvtCfg' else self.option(value, label) if table == 'OptionCfg' else self.line(value, label)
        except AgentError as error:
            if self.loose:
                return 0
            if table == 'EvtCfg' and isinstance(error, Unknown) and any(self._perhaps(str(value)[:m.start()].strip(), label) for m in self.BETWEEN.finditer(str(value))):
                raise AgentError(f'{label}：“{value}”不是事件。要求选过某个选项时写条件 [3, 2, …]，要求到达某句台词时写 [3, 3, …]。') from None
            raise

    def expect(self, draft, event, specs):
        """An event this call is going to write: from now on others can name its lines and options."""
        flat, (lines, marks) = self.a._flat(specs), self.a._reserved(draft.doc, event, specs)
        draft.kept[event] = lines, marks
        offered = [(marks[id(o)], str(o.get('key') or ''), o['text'].strip(), lines[id(s)], lines[id(o['lines'][0])] if o.get('lines') else 0) for s in flat for o in s.get('options') or []]
        twice = next((k for k in (o[1] for o in offered) if k and sum(o[1] == k for o in offered) > 1), None)
        if twice:
            raise AgentError(f'“{self._title(event)}”有多个选项的 key 为“{twice}”，请写不同的代号。')
        self.coming[event] = [(lines[id(s)], str(s.get('text') or '').strip()) for s in flat], offered

    def fresh(self):
        """{(table, number)} of everything that is still to be written."""
        return {pair for lines, offered in self.coming.values() for pair in (*(('TalkCfg', str(t)) for t, _ in lines), *(('OptionCfg', str(o[0])) for o in offered))}

    # ── one of them ──
    def event(self, value, label=''):
        return self.known(value, label) if self.known else self.a._event_id(self.doc, value, f'{label}{" " if label[-1:].isascii() else ""}指向的事件' if label else '事件')

    def option(self, value, label):
        if isinstance(value, dict):
            return self._one(str(next((value[k] for k in ('text', 'option', 'key') if value.get(k) not in NOTHING), '')).strip(), label, 2, self.event(value['event'], label) if value.get('event') not in NOTHING else None)
        if str(value) in self.picks:
            return self.picks[str(value)]
        if is_number(value) and self._there('options', 'OptionCfg', value):
            return int(value)
        if is_number(value) or not str(value).strip():
            raise AgentError(f'{label}：选项 {value} 不存在。写“事件.选项文字”、选项编号，或 {{"event": 事件, "text": 选项文字}}。')
        try:
            return self._parted(str(value).strip(), label, 2)
        except Unknown:
            if self._perhaps(str(value).strip(), label):
                raise AgentError(f'{label}：“{value}”是事件，不是选项。写“{value}.选项文字”；只要求触发过这个事件时用 after。') from None
            raise

    def line(self, value, label, begins=True):
        """A line. In a condition (`begins`) an event by itself stands for the line it begins with. An option stands for the first line that only
        comes after it: with [3, 3, a, b] an event can wait for either of two ways, one of which has no event of its own."""
        if isinstance(value, dict):
            return self._one(str(next((value[k] for k in ('text', 'line') if value.get(k) not in NOTHING), '')).strip(' “”"'), label, 3, self.event(value['event'], label) if value.get('event') not in NOTHING else None)
        text = str(value or '').strip()
        if is_number(value):
            if self._there('talks', 'TalkCfg', value):
                return int(value)
            raise AgentError(f'{label} 指向的对话 {value} 不存在。编号可能已经变化，请用 get_event 重新读取。')
        if text in self.picks:
            return self._behind((self.picks[text], '', text, 0, None), None, label)
        if begins and (event := self._perhaps(text, label)):
            line = self.coming[event][0][0][0] if event in self.coming else next(iter(ids((self.doc['events'].get(str(event)) or self.a.store.catalog_rows('EvtCfg').get(str(event)) or {}).get('talkId'))), 0)
            if line:
                return line
            raise AgentError(f'{label}：“{self._title(event)}”还没有对话，不能作为条件。')
        try:
            return self._parted(text.strip('“”"'), label, 3)
        except AgentError:
            if not begins and self._perhaps(text, label):
                raise AgentError(f'{label}：“{text}”是事件，不是台词。写“{text}.台词中的一段”；要求触发过这个事件时用 after。') from None
            raise

    # ── how they are found ──
    def _perhaps(self, text, label):
        """The event of this name, or None. Several of one name are no answer either way."""
        try:
            return self.event(text, label)
        except Unknown:
            return None

    def _there(self, key, table, value):
        ident = str(int(value))
        return ident in self.doc[key] or (table, ident) in self.fresh() or self.a.store.original_dialogue.available() and bool(self.a.store.original_dialogue.rows(table, [ident]))

    def _title(self, event):
        return (self.doc['events'].get(str(event)) or self.a.store.catalog_rows('EvtCfg').get(str(event)) or {}).get('title') or str(event)

    def _inside(self, event):
        """The lines and options of one event, as they stand in `coming`; the first line behind an option is None as long as nobody has looked."""
        if event in self.coming:
            return self.coming[event]
        doc = self._read(event)
        if self.outlines is None:
            import studio_outline
            pid = (self.doc.get('project') or {}).get('id')
            self.outlines = studio_outline.rows(self.a, pid) if pid else {}
        import studio_outline
        row, keys = doc['events'].get(str(event)) or {}, studio_outline.picks(self.outlines, self.doc, event)
        chain, text = self.a._chain(doc, event) if ids(row.get('talkId')) else [t for t in map(int, doc['talks']) if t // 1000 == event], lambda key, i: str((doc[key].get(str(i)) or {}).get('content') or '').strip()
        return [(t, text('talks', t)) for t in chain], [(o, keys.get(text('options', o), ''), text('options', o), t, None) for t in chain for o in choices(doc['talks'][str(t)])]

    def _read(self, event):
        """The story to read an event in: the mod, or the original."""
        return self.a._native(self.doc, event) if not ids((self.doc['events'].get(str(event)) or {}).get('talkId')) and str(event) in self.a.store.catalog_rows('EvtCfg') else self.doc

    def _everywhere(self):
        """The lines and options of the whole mod, those of this call included."""
        text, own = lambda key, i: str((self.doc[key].get(str(i)) or {}).get('content') or '').strip(), self.doc['_own']
        lines = [(int(t), text('talks', t)) for t in sorted(own.get('talks', ()), key=int)]
        offered = [(o, '', text('options', o), t, None) for t, _ in lines for o in choices(self.doc['talks'].get(str(t)))]
        return [*lines, *[l for found, _ in self.coming.values() for l in found]], [*offered, *[o for _, found in self.coming.values() for o in found]]

    def _parted(self, text, label, kind):
        """“event.words”, or the words alone."""
        lost = None
        for m in self.BETWEEN.finditer(text):
            head, tail = text[:m.start()].strip(), text[m.end():].strip()
            event = self._perhaps(head, label) if head and tail else None
            if event:
                try:
                    return self._one(tail, label, kind, event)
                except Unknown as error:
                    lost = lost or error
        try:
            return self._one(text, label, kind)
        except Unknown as error:
            raise lost or error from None

    def _one(self, words, label, kind, event=None):
        what, (lines, offered) = {2: '选项', 3: '台词'}[kind], self._inside(event) if event else self._everywhere()
        if not words:
            raise AgentError(f'{label}：没有写明{what}文字。')
        keyed = [o for o in offered if event and o[1] == words]  # a key means something inside its own event only
        hits = [o[0] for o in keyed] if keyed or kind == 2 else self._alike(lines, words)
        if not hits and (kind == 2 or event):
            hits = self._alike([(o[0], o[2]) for o in offered], words)
            keyed = [o for o in offered if o[0] in hits] if kind == 3 else keyed
        if len(hits) == 1:
            return hits[0] if kind == 2 or not keyed else self._behind(keyed[0], event, label)
        said, where = dict(lines), lambda t: self._title(next(iter(self.doc.get('talkOwners', {}).get(str(t)) or []), None) or int(t) // 1000)
        if hits:
            asked, new = {o[0]: o for o in offered}, {int(n) for _, n in self.fresh()}
            told = [('' if n in new else f'{n}') + (f'“{asked[n][2]}”（{where(asked[n][3])}，“{said.get(asked[n][3], "")[:12]}”之后）' if n in asked else f'“{said[n][:20]}”（{where(n)}）') for n in hits[:6]]
            raise AgentError(f'{label}：有 {len(hits)} {"个选项" if kind == 2 else "句台词"}符合“{words}”：{"；".join(told)}。' + ('请给选项写 key，以“事件.key”引用。' if kind == 2 and all(n in new for n in hits) else '请写编号' + (f'，或“事件.{what}文字”。' if not event else '，或写出更完整的文字。')))
        if event:
            there, planned = SEVERAL(f'“{o[2]}”' for o in offered[:8]), self.planned.get(event, {}).get(words) if kind == 2 else None
            line = next((t for t, text in lines if words in text), None) if kind == 2 else None
            raise Unknown(f'{label}：“{self._title(event)}”中没有{what}“{words}”。' + (f'大纲中它是“{planned}”：文字不同时，在对应的选项上写 key="{words}"。' if planned else '') + ('它是其中的一句台词，要求到达它时写条件 [3, 3, …] 或 after_line。' if line else '') + (f'该事件的选项：{there or "无"}。' if kind == 2 else near(words, [text for _, text in lines], 3, .3)))
        raise Unknown(f'{label}：没有包含“{words}”的{what}。写“事件.{what}文字”，事件用标题、编号或本次的 key。')

    @staticmethod
    def _alike(pairs, words):
        """The numbers of those that are called exactly so, else so apart from the marks, else of all that hold these words."""
        bare = lambda t: re.sub(r'<[^>]*>|[\W_]+', '', t)
        for fits in (lambda t: t == words, lambda t: bare(t) == bare(words) != '', lambda t: words in t):
            hits = list(dict.fromkeys(n for n, t in pairs if t and fits(t)))
            if hits:
                return hits
        return []

    def _behind(self, option, event, label):
        """The first line that only comes after this option."""
        ident, _, text, _, line = option
        if line is None:
            doc = self._read(event) if event else self.doc
            way = lambda o: self.a._walk(doc, ids((doc['options'].get(str(o)) or {}).get('talkId')))
            line, beside = next(iter(ids((doc['options'].get(str(ident)) or {}).get('talkId'))), 0), next((choices(r) for r in doc['talks'].values() if ident in choices(r)), ())
            line = 0 if any(line in way(o) for o in beside if o != ident) else line
        if line:
            return line
        raise AgentError(f'{label}：选项“{text}”之后没有单独的对话，无法判断是否选过这一项。请在该选项的 lines 中写至少一句；只要求选过它时写条件 [3, 2, …]。')


class Author(studio_agent.Studio):
    over, choices = {}, {}  # for create_events: {chapter: its event, which gives way to a new version}, {event that is gone: {words of a choice: [(its number, the line behind it)]}}

    # ── conditions and effects ──
    def names(self, pid, doc=None, new=(), story=None):
        """(name of a record, does a record exist) for conditions and effects. `new` holds records made in the same call, `story` what
        its events are called."""
        project, cache = self.store.project(pid), {}
        import bench_api

        def rows(table):
            if table not in cache:
                try:
                    cache[table] = {**self.store.catalog_rows(table), **{k: v for k, v in save_all.live(project, table, self.store.editing_rows(project, table), server).items() if isinstance(v, dict)}}
                except server.ApiError:
                    cache[table] = {}
            return cache[table]

        def find(table, ident):
            for one in re.split(r'\s*/\s*', table):
                key = str(int(ident)) if isinstance(ident, float) and ident == int(ident) else str(ident)
                hit = (doc or {}).get(STORY.get(one, ''), {}).get(key) if doc and one in STORY else None
                hit = hit or (None if one in ('TalkCfg', 'OptionCfg') else rows(one).get(key)) or ({} if (one, key) in new else None)
                if hit is None and one in ('TalkCfg', 'OptionCfg'):
                    hit = self.store.original_dialogue.rows(one, [key]).get(key) if self.store.original_dialogue.available() else None
                if hit is None and one == 'ToggleCfg':
                    hit = bench_api._known_switches(self.store).get(key) if hasattr(bench_api, '_known_switches') else None
                if hit is not None:
                    return one, hit
            return None, None

        def name(table, ident):
            if 'PersonCfg' in table and ident == 0:
                return '主角'
            one, hit = find(table, ident)
            if hit is None:
                return f'编号 {ident}'
            text = bench_api.label(hit) if isinstance(hit, dict) else str(hit)
            if one in ('TalkCfg', 'OptionCfg') and text and doc:  # “旧相机.买下来吧。”: whose line it is, in the form a condition can be written in
                event = next(iter(doc.get('talkOwners', {}).get(str(ident)) or []), None) if one == 'TalkCfg' else None
                there = next((r.get('title') for e in (event, int(ident) // (1000 if one == 'TalkCfg' else 100)) if e for r in [find('EvtCfg', e)[1]] if r), None)
                return f'{there}.{text[:36]}' if there else text[:40]
            if one == 'ToggleCfg':
                text = bench_api._switch_rows(self.store, project, {}, server).get(str(ident), {}).get('name') or text
            return (text or f'{ident}')[:40]
        # Switches and texts may be plain numbers the game accepts without a row. Of a table that cannot be read here
        # (knowledge, achievements) nothing is called missing.
        unread = lambda table: not any(one in ('TalkCfg', 'OptionCfg') or rows(one) for one in re.split(r'\s*/\s*', table))
        name.story = story or (Named(self, doc) if doc else None)
        name.seek = lambda kind, row, where, story=None: self._numbered(pid, doc, kind, row, where, story or name.story)
        return name, lambda table, ident: find(table, ident)[1] is not None or 'ToggleCfg' in table or 'PersonCfg' in table and ident == 0 or unread(table)

    def _checked(self, kind, rows, names, label, story=None):
        """Refuse rows the game cannot read, with the nearest correct form; the save itself would accept anything."""
        if isinstance(rows, str) and rows.strip()[:1] == '[':
            try:
                rows = json.loads(rows)
            except ValueError:
                pass
        if rows in (*NOTHING, []):
            return []
        if isinstance(rows, str) or isinstance(rows, list) and not isinstance(rows[0], (list, dict)) and (not isinstance(rows[0], str) or is_number(rows[0])):  # one command by itself
            rows = [rows]
        if isinstance(rows, list):
            rows = [self._worded(kind, r if isinstance(r, str) else r[0], names, label, story) if isinstance(r, str) or isinstance(r, list) and len(r) == 1 and isinstance(r[0], str) else r for r in rows]
        if isinstance(rows, list) and hasattr(names[0], 'seek'):  # [20, 1, "林未晚", 5]: names find their numbers
            digits = getattr(story or names[0].story, 'digits', ())
            rows = [names[0].seek(kind, r, label.strip(), story) if isinstance(r, list) and any(isinstance(v, (str, dict)) or digits and str(v) in digits for v in r) else r for r in rows]
        bad = logic().problems(kind, rows, names[1], names[0])
        if bad:
            raise AgentError(f'{label}有误：' + ' '.join(bad[:4]), code='invalid')
        return logic().guarded(kind, clone(rows)) if '短信' not in label else clone(rows)

    @staticmethod
    def _worded(kind, text, names, label, story=None):
        """The row for a sentence that says it the way the tools do: “「智力」达到 130”, “失去「雨伞」 ×1”. What one answer shows can be sent back."""
        lost, found, about = None, None, label.strip()
        for row in logic().read(kind, text):
            try:
                row = names[0].seek(kind, row, about, story) if any(isinstance(v, str) for v in row) else row
            except AgentError as error:
                lost = lost or error
                continue
            if not logic().problems(kind, [row], names[1], names[0]):
                return row
            found = found or row
        if found:
            return found
        other = {'condition': 'effect', 'effect': 'condition'}[kind]
        if not lost and (turned := logic().read(other, text)):
            raise AgentError(f'{about}“{text}”是{"条件" if other == "condition" else "效果"}，不能写在这里。' + logic().instead(kind, turned), code='invalid')
        close = '；'.join(f'{logic().shape({**r, "parameters": r["params"]})} {json.dumps(r["template"])}' for r in logic().guess(kind, text, 3))
        raise lost or AgentError(f'{about}“{text}”无法识别。写成数组，或照抄工具给出的文字，如{"“「智力」达到 130”" if kind == "condition" else "“「心情」 +5”"}。相近的写法：{close}。', code='invalid')

    def _numbered(self, pid, doc, kind, row, where, story=None):
        import studio_records
        sheet = studio_records.Sheet(self, {'id': pid}, doc or self._load(pid, True)[1])
        sheet.story = story or sheet.story
        return sheet.command(kind, row, where)

    # ── events ──
    def _once(self, draft, events, storyline, new):
        """The same call sent twice, because its answer was lost or a script ran again, must not leave every event in the mod twice.
        One that begins with the same words under the same title is the same; in another storyline it may well be meant."""
        doc, bare, twice, there = draft.doc, lambda v: re.sub(r'<[^>]*>|\W', '', str(v or '')), [], {}
        for key in doc['_own'].get('events', ()):
            if str(key) in doc['events'] and int(key) not in new:
                there.setdefault(str(doc['events'][str(key)].get('title') or '').strip(), []).append(int(key))
        line = {int(e): str(f.get('name') or '').strip() for f in self._side(draft.id, 'EventFolderCfg').values() for e in f.get('events') or []} if any(str(e['title']).strip() in there for e in events) else {}
        for e in events:
            for one in there.get(str(e['title']).strip(), ()) if isinstance(e.get('lines'), list) and e['lines'] else ():
                own = str(e.get('storyline') or storyline or '').strip().strip('《》')
                stop = next((n for n, s in enumerate(e['lines']) if s.get('options')), 2)  # up to the first choice the lines stand one behind another
                said = [(bare(s.get('text')), [bare(o.get('text')) for o in s.get('options') or []]) for s in e['lines'][:min(stop, 2) + 1]]
                rows = [doc['talks'][str(t)] for t in self._chain(doc, one)[:len(said)]]
                if not (own and line.get(one) and own != line[one]) and [(bare(r.get('content')), [bare((doc['options'].get(str(o)) or {}).get('content')) for o in choices(r)]) for r in rows] == said:
                    twice.append(f'“{str(e["title"]).strip()}”（{one}）')
                    break
        if twice:
            raise AgentError(f'{SEVERAL(twice)}已在模组中，开头的台词相同，没有重复新建，本次提交的内容均未写入。' + ('提交其余事件时去掉这几个。' if len(twice) < len(events) else '') +
                             '修改已有的事件用 update_event、add_lines 与 edit_line；需要第二份时写 copy_of。', code='exists')

    def create_events(self, mod, events, storyline=None, frame=False):
        """Several events at once. They may name each other, and each other's lines and options, by key or title before any number
        exists, and chapters of an outline that have been written before. An event is written (lines), a copy of another one (copy_of) or
        what follows from one line of an event on (split_at). `frame`: events whose lines somebody will write later, {place: (outline, chapter)}. A chapter gets
        the number it had, and is written into the event the outline page has prepared for it."""
        import studio_lines
        import studio_outline
        import studio_plot
        events = clone(events)  # what was asked for stays as it is: the call may be made again
        if not events:
            raise AgentError('events 至少需要一个事件。')
        draft = self._draft(mod)
        self._readable(draft.doc, 'talks', 'options', 'events')
        doc, numbers, keys, option_keys, outlines, prepared = draft.doc, {}, [], {}, studio_outline.rows(self, draft.id), {}
        given = [{*e} - {'key', 'title', 'lines', 'then', 'before', 'exclude', 'storyline', 'state', 'note', 'staging'} if isinstance(e, dict) else () for e in events]  # settings the call itself speaks of
        chapters = {} if frame else studio_outline.filled(self, outlines, [e for e in events if isinstance(e, dict)], storyline, doc)  # what the author has agreed to need not be written again
        filed, seats = {}, chapters or (frame if isinstance(frame, dict) else {})
        self._unmet(doc, outlines, chapters, [e for e in events if isinstance(e, dict)])
        for n, e in enumerate(events):
            if not isinstance(e, dict):
                raise AgentError(f'events 第 {n + 1} 项应为对象，至少写 title、when 与 lines。')
            wrong = sorted(set(e) - EVENT_KEYS)
            if wrong:
                raise AgentError(f'第 {n + 1} 个事件有无法识别的内容“{SEVERAL(wrong)}”。' + near(wrong[0], EVENT_KEYS, 1) + f'可用：{SEVERAL(sorted(EVENT_KEYS))}。')
            if not str(e.get('title') or '').strip():
                raise AgentError(f'第 {n + 1} 个事件没有 title（事件名称）。')
            e.update({'then': self._single(e['then'])} if isinstance(e.get('then'), list) else {})
            made_of = [k for k in ('copy_of', 'split_at') if e.get(k) not in NOTHING]
            if len(made_of) > 1 or made_of and e.get('lines'):
                raise AgentError(f'“{e["title"]}”的 lines、copy_of、split_at 只能写一项。复制或拆分后再用 edit_line、add_lines 修改台词。')
            if e.get('replace') not in (None, {}) and e.get('copy_of') in NOTHING:
                raise AgentError('replace 只与 copy_of 一起使用。替换已有事件中的文字用 batch_edit。')
            if not frame and not made_of:
                self._check_lines(e.get('lines'), f'“{e["title"]}”的 lines')
                names_ = {str(e.get('key') or ''), str(e['title'])}
                if e.get('when') in NOTHING and not any(str(v) in names_ for x in events if isinstance(x, dict) for v in [x.get('then'), *[o.get('next_event') for s in (self._flat(x['lines']) if isinstance(x.get('lines'), list) and all(isinstance(s, dict) for s in x['lines']) else ()) for o in s.get('options') or [] if isinstance(o, dict)]] if v not in NOTHING):
                    raise AgentError(f'“{e["title"]}”没有写 when（触发时机）。与人物有关的剧情写“社交时”，必须经历的写“必选事件按钮”。可用：{SEVERAL(WHEN)}。')
            key = str(e['key']) if e.get('key') not in (None, '') else f'#{n + 1}'
            if key in numbers:
                raise AgentError(f'key“{key}”重复，请为每个事件写不同的代号。')
            keys.append(key)
            numbers[key] = n in seats and self._seat(draft, outlines[seats[n][0]], seats[n][1], {*numbers.values()}, prepared) or self._new_event_id(draft)
            draft.put('events', numbers[key], {'id': numbers[key], 'title': str(e['title'])})
        for n, (of, _) in chapters.items():  # a chapter stands in the storyline of its outline, whether that was said or not
            if not storyline and not events[n].get('storyline') and (line := studio_outline.shelf(self, draft.id, doc, outlines[of])):
                events[n]['storyline'] = line
                filed.setdefault(line, []).append(str(events[n]['title']))
        for at, (_, chapter) in chapters.items():  # a chapter may be called by its own key even when this call has given it another one
            numbers.setdefault(chapter['key'], numbers[keys[at]])
        if not frame:
            self._once(draft, events, storyline, set(numbers.values()))
        titles, shelves = [str(e['title']).strip() for e in events], {str(v or '').strip().strip('《》') for v in (storyline, *(e.get('storyline') for e in events))}

        def known(value, label):  # a key of this call, the title of one of its events, a chapter of its outline, or an event that already exists
            text = str(value).strip()
            if text in numbers:
                return numbers[text]
            if is_number(value) or text not in titles:
                return not is_number(value) and studio_outline.number(outlines, doc, text, [k for k, r in outlines.items() if r['title'] in shelves]) or self._event_id(doc, value, f'{label} 指向的事件')
            if titles.count(text) > 1:
                raise AgentError(f'{label}：本次有 {titles.count(text)} 个名为“{text}”的事件。请为它们写不同的 key，以 key 引用。')
            return numbers[keys[titles.index(text)]]
        for spec in (s for e in events for s in self._flat(e.get('lines'))):
            for option in spec.get('options') or []:
                if option.get('next_event') not in NOTHING:
                    option['next_event'] = known(option['next_event'], 'next_event')
        story, made, out, queued, notes, tables, source, lost = Named(self, doc, known), {}, [], [], [], {}, {}, {}
        story.digits = frozenset(k for k in numbers if k.isdigit())
        story.planned = {numbers[keys[at]]: {c.get('key') or str(n): c.get('text') for n, c in enumerate(chapter.get('choices') or [], 1)} for at, (_, chapter) in chapters.items()}
        for key, e in zip(keys, events):
            if e.get('lines'):  # every line and option has its number before one of them is written: any event may ask for what another one offers
                story.expect(draft, numbers[key], e['lines'])
            draft.lit |= {t for t in (known(e['then'], 'then') if e.get('then') not in (*NOTHING, []) else 0, *(o.get('next_event') or 0 for s in self._flat(e.get('lines')) for o in s.get('options') or [])) if t}
        joined = [(b, o, i) for b, o, i in studio_outline.joins(self, doc, outlines, seats, [numbers[k] for k in keys]) if i not in prepared or not studio_plot.led(doc, i)]  # what the outline has said when there was nothing to join yet
        draft.lit |= {ident for _, _, ident in joined}
        names, waves = self.names(draft.id, doc, story.fresh(), story), self._waves(doc, keys, titles, events, numbers, source)
        for wave in waves:
            if wave is not waves[0]:  # what is copied now has to be complete
                studio_lines.settle(self, draft)
            for key, e in sorted(wave, key=lambda x: bool(x[1].get('lines'))):  # copies and parts first: the lines may ask for their options
                ident, mine = numbers[key], {}
                if e.get('copy_of') not in NOTHING:
                    row = studio_plot.copy(self, draft, source[key], ident, e.get('replace'))
                    made[key] = (ids(row.get('talkId'))[0], self._chain(doc, ident))
                    draft.row('events', ident)['title'] = str(e['title'])
                elif e.get('split_at') not in NOTHING:
                    source[key], first, gate = studio_plot.divide(self, draft, e['split_at'], ident)
                    old = doc['events'][str(source[key])]
                    here = lambda c, was=source[key]: [[*c[:2], *[ident if v == was else v for v in c[2:]]]] if studio_plot.asked(c)[:2] == (1, True) and was in studio_plot.asked(c)[2] else None
                    more, told = studio_plot.relink(self, draft, here)  # whoever came after the whole of it comes after its second part
                    tables.update(more)
                    if told:
                        notes.append(f'原来等“{old.get("title")}”的' + '、'.join(studio_plot.places(self, draft, told, more)) + f'改为等“{e["title"]}”。应接在前一部分之后的，请用 after 改回。')
                    draft.put('events', ident, {**self._bare(ident, e['title']), 'type': int(old.get('type') or 0), 'npc': old.get('npc') or 0, 'mapId': old.get('mapId') or 0, 'talkId': [first], 'condition': studio_plot.second_part(old, source[key], gate, int(old.get('type') or 0))})
                    made[key] = (first, self._chain(doc, ident))
                else:
                    doc['_term'] = self._term(e.get('time'))
                    made[key] = self._write(draft, ident, e['lines'], names, keys=mine)
                    doc['events'][str(ident)]['talkId'] = [made[key][0]]
                    draft.after(None, made[key][1])
                story.coming.setdefault(ident, story._inside(ident))
                option_keys.update({f'{name}.{k}': v for k, v in mine.items() for name in (key, *[c['key'] for at, (_, c) in chapters.items() if keys[at] == key])})
            for key, e in wave:
                (first, lines), ident = made[key], numbers[key]
                if key in source:
                    told = self._settle(draft, ident, {k: v for k, v in e.items() if k not in ('key', 'title', 'lines', 'then', 'before', 'storyline', 'state', 'note', 'copy_of', 'split_at', 'replace', 'staging')}, names, known, option_keys)
                    notes += told[1]
                    lost[key] = told[0] if e.get('copy_of') not in NOTHING else []
                    shelf = next((f.get('name') for f in self._side(draft.id, 'EventFolderCfg').values() if source[key] in ids(f.get('events'))), None)
                    if shelf and not e.get('storyline') and not storyline:
                        e['storyline'] = shelf
                    row = doc['events'][str(ident)]
                else:
                    row = {**(prepared[ident] if ident in prepared and not given[keys.index(key)] else self._trigger(draft, e, ident, names, known, option_keys, notes)), 'talkId': [first]}  # what somebody has set by hand stays
                    draft.put('events', ident, row)
                    if row['type'] in (70, 71):
                        notes += self._call_screen(draft, first, row['npc'], lines)
                    elif e.get('staging') != 'manual':
                        self._stand(doc, first, set(lines))
                    self._close(draft, lines)
                queued += [(o['next_event'], ident, draft.numbers[id(o)]) for s in self._flat(e.get('lines')) for o in s.get('options') or [] if o.get('next_event') not in NOTHING]
        asked = {numbers[key] for key, e in zip(keys, events) if e.get('when') not in NOTHING}  # their own trigger was asked for in so many words
        for key, e in zip(keys, events):  # when all of them are there: an event may hand over to one that comes later
            if e.get('then') not in (*NOTHING, []):
                notes += self._hands_over(draft, numbers[key], known(e['then'], 'then'), asked)
            if e.get('exclude') not in (*NOTHING, []):
                notes += self._exclude(draft, numbers[key], [known(v, 'exclude') for v in listed(e['exclude'])])
        for target, ident, option in queued:
            notes += self._leads(draft, target, ident, option, asked)
        for before, option, ident in joined:
            if option:
                row = draft.row('options', option)
                row['effect'] = unique([*(row.get('effect') or []), [50, 100, ident]])
            notes += self._leads(draft, ident, before, option, asked) if option else self._hands_over(draft, before, ident, asked)
            notes.append(f'“{doc["events"][str(ident)].get("title")}”已按大纲接在“{doc["events"][str(before)].get("title")}”' + (f'的选项“{doc["options"][str(option)].get("content")}”' if option else '') + '之后播放。')
        for n, (of, chapter) in chapters.items():  # written earlier, and over once this one has happened: it had no number yet when they were
            for event in {studio_outline.written(doc, x) for x in outlines[of]['events'] if self._shuts(x, chapter)} - {0, *numbers.values()}:
                if self._own(doc, 'events', event) and not any(c[:2] == [3, -1] and numbers[keys[n]] in c[2:] for c in doc['events'][str(event)].get('condition') or []):
                    row = draft.row('events', event)
                    row['condition'] = [*(row.get('condition') or []), [3, -1, numbers[keys[n]]]]
        for key, e in zip(keys, events):  # brought up by a plain effect: the queue asks for the condition once more, and one that says nothing of the way here lets the event come by itself as well
            row, ways = doc['events'][str(numbers[key])], [] if numbers[key] in draft.lit else studio_plot.lit(doc, numbers[key])
            own, kinds = [c for c in row.get('condition') or [] if c != ALWAYS], {k for k, _ in ways}
            if not ways or any(a and a[1] for a in map(studio_plot.asked, own)):
                continue
            if not int(row.get('type') or 0) and len(kinds) == 1 and len(ways) < 3 and (not own or e.get('when') == '由其他剧情引出'):
                row['condition'] = [*own, [3, 2 if kinds == {'options'} else 3, *(i for _, i in ways)]]
            elif own:
                notes.append(f'“{row["title"]}”由其他剧情的效果引出；自身条件（{"、".join(self._saying(draft, own))}）满足时也会自行出现。只应由该处引出时，改在那个选项写 next_event，或在那个事件写 then。')
        notes += [f'{"、".join(f"“{t}”" for t in titles_)}已归入剧情线“{line}”。' for line, titles_ in filed.items()]
        for key, e in zip(keys, events):
            if e.get('before') not in (*NOTHING, []):
                notes += self._between(draft, numbers[key], [known(v, 'before') for v in listed(e['before'])])
        idents, owners = [numbers[k] for k in keys], studio_plot.homes(doc)
        for key, ident in zip(keys, idents):
            row = doc['events'][str(ident)]
            less = [c for c in lost.get(key, ()) if c not in (row.get('condition') or [])]
            out.append({'key': key, 'id': ident, **self._told(draft, ident, names), **({'replaced': self._saying(draft, less)} if less else {}), 'lineIds': made[key][1]})
            notes += [*map(Fault, self._one_sided(row, f'“{row["title"]}”'))] + ([] if frame else self._unlike(draft, ident, names, owners))
        told = studio_outline.linked(clone(outlines), events, idents, storyline, chapters)
        plans = {of: studio_outline.called(self, doc, outlines, of, {c['key']: idents[n] for n, (o, c) in chapters.items() if o == of}, option_keys) for of in {o for o, _ in chapters.values()}}
        for at, (of, chapter) in chapters.items():
            apart = studio_outline.differing(self, draft, chapter, idents[at], outlines, plan=plans[of])
            for kind, part in ((Fault, [d for d in apart if d[0] != 'extra']), (str, [d for d in apart if d[0] == 'extra'])):  # what the outline is silent about is no mistake
                notes += [kind(studio_outline.sentence(chapter, part))] if part else []
        known_ = {r['title'] for r in outlines.values()}
        notes += [f'“{e["title"]}”不在大纲《{line}》中。应当列入时用 save_outline 加一章，写 link={ident}。' for n, (e, ident) in enumerate(zip(events, idents)) for line in [str(e.get('storyline') or storyline or '').strip().strip('《》')] if n not in chapters and line in known_ and not frame]
        met = lambda c, k: k == 'gains' and not re.sub(r'[^，,；;。]*好感\s*[+＋−-]\s*\d+|[\W_]+', '', c[k])  # 好感 has been compared above
        wishes = [{'title': c.get('title'), **{k: c[k] for k in ('gains', 'staging') if c.get(k) and c[k].strip('。 ') != '无' and not met(c, k)}} for _, c in chapters.values()]
        for e in events:  # put into the middle of a storyline without saying so: it stands there as well
            ahead = next((f.get('name') for f in self._side(draft.id, 'EventFolderCfg').values() if known(listed(e['before'])[0], 'before') in ids(f.get('events'))), None) if e.get('before') not in (*NOTHING, []) and not e.get('storyline') and not storyline else None
            if ahead:
                e['storyline'] = ahead
                notes.append(f'“{e["title"]}”已归入剧情线“{ahead}”。')
        states = self._side(draft.id, 'EventNoteCfg') if prepared else {}
        for e, ident in zip(events, idents):  # “草稿” was said of the empty event
            e.update({'state': '无'} if ident in prepared and not frame and not e.get('state') and (states.get(str(ident)) or {}).get('state') == STATES['草稿'] else {})
        ahead, later = {}, {}
        for at, (of, chapter) in chapters.items():  # chapters stand in the order of their outline
            all_ = [plans[of][1].get(c['key']) or 0 for c in outlines[of]['events']]
            place = next((i for i, c in enumerate(outlines[of]['events']) if c['key'] == chapter['key']), 0)
            ahead[idents[at]], later[idents[at]] = [n for n in all_[:place] if n], all_[place + 1:]
        shelf = self._shelve(draft.id, events, idents, storyline, [ahead.get(i) or studio_plot.direct(doc, i, owners) for i in idents], None,
                             [[known(v, 'before') for v in listed(e['before'])] if e.get('before') not in (*NOTHING, []) else later.get(i, []) for i, e in zip(idents, events)], {*doc.get('_choices', ())})
        stands = {i: f.get('name') for f in shelf['EventFolderCfg']['set'].values() for i in ids(f.get('events'))}
        for entry in out:
            entry.update({'storyline': stands[entry['id']]} if stands.get(entry['id']) else {})
        result = self._save(draft, {'events': out, **({'optionIds': option_keys} if option_keys else {}), **({'outline': [studio_outline.brief(k, r, doc) for k, r in told.items()]} if told else {}), **({'outlineAsks': found, 'outlineAsksNote': '大纲对以上各章的收获（gains）与演出（staging）另有要求，请核对对话的效果与演出是否已写入。'} if (found := [w for w in wishes if len(w) > 1]) else {})},
                            {**tables, **shelf, studio_outline.TABLE: {'set': {k: {**r, 'id': int(k)} for k, r in told.items()}, 'remove': [], 'base': {k: {**outlines[k], 'id': int(k)} for k in told}}})
        return {**self._noted(notes, result), **self._unfinished(draft.id, [] if frame else [i for i, e in zip(idents, events) if e.get('state') != '草稿'], storyline)}

    def _typed(self, doc, event):
        """The rows of an event that say something else in the window and are not saved yet: {(table, number): row, None for one that is gone}."""
        out = {}
        for table, key, size in (('EvtCfg', 'events', 1), ('TalkCfg', 'talks', 1000), ('OptionCfg', 'options', 100)):
            part = self.unsaved.get(table) or {}
            out.update({(key, k): row for k, row in [*(part.get('set') or {}).items(), *((k, None) for k in part.get('remove') or ())] if str(k).isdigit() and int(k) // size == event and row != doc[key].get(str(k))})
        return out

    def _seat(self, draft, outline, chapter, taken, prepared):
        """The number of a chapter that has had one: its event was taken back or deleted, or gives way to a new version (`over`), or nobody says anything in it yet
        (`prepared` keeps its settings). Whatever was written later waits for it and for its choices: those of the same words keep their numbers too. 0 when
        something else uses it."""
        import studio_outline
        import studio_plot
        doc, ident = draft.doc, int(chapter.get('link') or 0)
        lines, options = ([int(k) for k in doc[key] if ident and str(k).isdigit() and int(k) // size == ident] for key, size in (('talks', 1000), ('options', 100)))
        row, stays = doc['events'].get(str(ident)), self.over.get(chapter['key']) != ident
        if not ident or ident in taken or (stays and (not self._own(doc, 'events', ident) or studio_outline.voiced(doc, chapter)) if row else lines or options):
            return 0
        if self._typed(doc, ident):
            raise AgentError(f'“{chapter.get("title") or chapter["key"]}”的事件正在编辑器中修改，尚未保存。保存后再编写。', code='conflict')
        had, asked = {} if row else self.choices.get(ident) or self._awaited(doc, outline, chapter, ident), set()
        for o in options:
            had.setdefault(studio_outline._bare(doc['options'][str(o)].get('content')), []).append((o, next(iter(ids(doc['options'][str(o)].get('talkId'))), 0)))
        studio_plot.relink(self, draft, lambda c: asked.update(studio_plot.asked(c)[2] if studio_plot.asked(c)[0] > 1 else ()))
        doc['_choices'] = {**doc.get('_choices', {}), ident: (had, asked)}
        prepared.update({ident: clone(row)} if row and stays else {})
        cues = doc.get('audioCues') or {}
        if {*map(str, lines)} & {*(cues.get('sfx') or {})} or any({*lines} & {*ids(g.get('talkIds'))} for g in cues.get('bgm') or []):
            cues = self._silence(draft, lines)
            cues['sfx'] = {t: v for t, v in cues['sfx'].items() if not t.isdigit() or int(t) not in lines}
        for key, gone in (('talks', lines), ('options', options)):
            for i in gone:
                draft.drop(key, i)
        draft.redirect.update({str(t): [] for t in lines})
        doc['branchFolders'] = {k: f for k, f in doc['branchFolders'].items() if f.get('parentTalkId') not in lines}
        return ident

    @staticmethod
    def _awaited(doc, outline, chapter, event):
        """{words of a choice: [(its number, 0)]} of an event that is gone, as far as the outline tells which later chapter waits for which of its choices."""
        import studio_outline
        import studio_plot
        row, out = studio_outline.keyed(outline), {}
        words = {f'{chapter["key"]}.{c.get("key") or n}': studio_outline._bare(c.get('text')) for n, c in enumerate(chapter.get('choices') or [], 1)}
        for x in row['events']:
            own, there = studio_outline.reached(row, x), (doc['events'].get(str(studio_outline.written(doc, x))) or {}).get('condition') or []
            named = [v for w in [*listed(own.get('after_option')), *(c[2:] for c in listed(own.get('condition')) if isinstance(c, list) and c[:2] in ([3, 2], [3, -2]))] for v in listed(w) if isinstance(v, str) and v in words]
            have = [o for c in there for a in [studio_plot.asked(c)] if a and a[0] == 2 for o in a[2] if o // 100 == event]
            out.update({words[v]: [(o, 0)] for v, o in zip(named, have)} if len(named) == len(have) else {})
        return out

    def _reserved(self, doc, block, specs):
        """A choice that takes the place of one of the same words has its number, and so has the first line behind it when somebody waits for that. A number somebody waits
        for never goes to anything else: a condition that is not met any more is better than one that is met by the wrong thing."""
        import studio_outline
        lines, marks = super()._reserved(doc, block, specs)
        had, asked = doc.get('_choices', {}).get(block) or ({}, ())
        had, kept = {k: [*v] for k, v in had.items()}, {}
        for o in (o for s in self._flat(specs) for o in s.get('options') or []) if had else ():
            for number, first in [had[w].pop(0)] if had.get(w := studio_outline._bare(o['text'])) else ():
                kept.update({id(o): number, **({id(o['lines'][0]): first} if first in asked and o.get('lines') else {})})
        for key, got in (('talks', lines), ('options', marks)):
            mine = {i: kept[i] for i in got if i in kept}
            if mine or {*asked} & {*got.values()}:
                free = iter(self._free({**doc, key: {**doc[key], **dict.fromkeys(map(str, {*asked, *mine.values()}))}}, key, block, len(got) - len(mine)))
                got.update({i: mine[i] if i in mine else next(free) for i in got})
        return lines, marks

    @staticmethod
    def _shuts(chapter, other):
        """Whether a chapter must not happen any more once this other one has."""
        names = {other['key'], other.get('title')} - {None, ''}
        return any(v in names for v in [*listed(chapter.get('not_after')), *(v for c in listed(chapter.get('condition')) if isinstance(c, list) and c[:2] == [3, -1] for v in c[2:])] if isinstance(v, str))

    def _unmet(self, doc, outlines, chapters, events):
        """Chapters that exclude each other are mostly written one after the other. The first of them cannot name the second, which is no event yet: it does
        without that condition, and create_events adds it as soon as the second one is written."""
        import studio_outline
        for n, (at, chapter) in chapters.items():
            here = {c['key'] for o, c in chapters.values() if o == at}
            names = {w for x in outlines[at]['events'] if x['key'] not in here and not studio_outline.stands_for(doc, x) and self._shuts(chapter, x) for w in (x['key'], x.get('title')) if w}
            for field, about in (('not_after', lambda v: [v]), ('condition', lambda c: c[2:] if isinstance(c, list) and c[:2] == [3, -1] else [])) if names else ():
                rest = [v for v in listed(events[n].get(field)) if not any(isinstance(w, str) and w in names for w in about(v))]
                if len(rest) < len(listed(events[n].get(field))):
                    events[n][field] = rest

    def _unfinished(self, pid, events, storyline=None, added=()):
        """What events that have been saved still lack. They are saved: whatever goes wrong while looking at them is no reason to say otherwise."""
        import studio_craft
        try:
            return studio_craft.unfinished(self, pid, self._load(pid, True)[1], events, storyline, added) if events else {}
        except Exception:
            traceback.print_exc(file=sys.stderr)
            return {}

    def _waves(self, doc, keys, titles, events, numbers, source):
        """The events of one call in the order in which they can be made: a copy of one of them comes when that one is complete.
        `source`: {key: the event it is a copy of}, filled in here."""
        there, after = {**doc, 'events': {k: r for k, r in doc['events'].items() if int(k) not in numbers.values()}}, {}  # a new event of the same title is not what is copied
        for key, e in zip(keys, events):
            if e.get('copy_of') in NOTHING:
                continue
            text = str(e['copy_of']).strip()
            twin = text if text in keys and text != key else next((k for k, t in zip(keys, titles) if t == text and k != key), None)
            source[key] = numbers[twin] if twin else self._event_id(there, e['copy_of'], 'copy_of 指向的事件')
            if twin:
                after[key], first = twin, events[keys.index(twin)]
                e.update({k: first[k] for k in ('then', 'storyline') if first.get(k) and e.get(k) is None})
        waves, left = [], dict(zip(keys, events))
        while left:
            now = [(k, e) for k, e in left.items() if after.get(k) not in left]
            if not now:
                raise AgentError(f'{"、".join(f"“{e["title"]}”" for e in left.values())}互相复制，没有可以复制的内容。请给其中一个写 lines。')
            waves.append(now)
            left = {k: e for k, e in left.items() if (k, e) not in now}
        return waves

    @staticmethod
    def _bare(ident, title):
        return {'id': ident, 'title': str(title), 'type': 0, 'npc': 0, 'mapId': 0, 'talkId': [], 'rate': 1, 'maxcount': 1, 'effect': [], 'condition': [], 'displayType': 0, 'content': None, 'desc': None, 'maxoptions': 0, 'miniGame': [], 'options': [], 'probability': [], 'replace': [], 'weight': 0}

    def _told(self, draft, event, names=None):
        """The settings of an event as they are now, in words."""
        import studio_plot
        row, name = draft.doc['events'][str(event)], (names or self.names(draft.id, draft.doc))[0]
        code, times = int(row.get('type') or 0), row.get('maxcount')
        place = code - 900 if 900 < code < 1000 else code - 800 if 800 < code < 900 else row.get('mapId')
        share, by = studio_plot.odds(row), studio_plot.actions(self, draft.id, draft.doc, event) if code == 4 else ()
        whole = not {'talks', 'options'} & set(draft.doc.get('unreadableTables') or ())
        after = studio_plot.next_ones(self, draft.doc, event) if whole else ()
        by_others = event_callers.told(self.store, self.store.project(draft.id), server, {str(event): row}).get(str(event)) or {}
        return {'title': row.get('title') or '', 'when': '由其他剧情引出' if code == 0 and studio_plot.led(draft.doc, event) else kind_text(row), **by_others, **({'action': [name('ActionCfg', r['id']) for _, r, _ in by]} if by else {}),
                **({'who': name({62: 'ItemCfg / BookCfg', 60: 'PersonStateCfg'}.get(code, 'PersonCfg'), row['npc'])} if row.get('npc') else {}), **({'place': name('MapCfg', place)} if place else {}), 'time': span_text(row.get('condition')) or '不限',
                'condition': [logic().say('condition', r, name) for r in row.get('condition') or [] if isinstance(r, list) and not studio_plot.luck(r)], **({'chance': share} if share != 1 else {}), **({'times': '不限' if times >= 9999 else times} if isinstance(times, int) and times != 1 else {}), **({'then': [name('EvtCfg', t) for t in after]} if after else {})}

    def _unlike(self, draft, event, names, owners):
        """What the events around this one ask for and it does not: mostly it was forgotten."""
        import studio_outline
        import studio_plot
        doc, row = draft.doc, draft.doc['events'][str(event)]
        npc, rows = int(row.get('npc') or 0), row.get('condition') or []
        out, code = [], int(row.get('type') or 0)
        out += [f'{text}修复：{fix}。' for text, fix in studio_plot.less(self, doc, event, names, owners)]
        if npc > 0 and code == 2 and not any(studio_plot.favor(c) for c in rows):
            line = lambda r: next((c[3] for c in (r or {}).get('condition') or [] if studio_plot.favor(c) and c[2] == npc), None)
            before = [(r.get('title'), line(r)) for e in studio_plot.direct(doc, event, owners) for r in [doc['events'].get(str(e))] if line(r) is not None]
            after = [(r.get('title'), line(r)) for k, r in doc['events'].items() if isinstance(r, dict) and line(r) is not None and event in studio_plot.direct(doc, int(k), owners)]
            if before or after:
                out.append(f'“{row["title"]}”没有好感要求，' + '，'.join(f'{word}的“{t}”要求「{names[0]("PersonCfg", npc)}」好感 {v}' for word, found in (('前面', before[:1]), ('后面', after[:1])) for t, v in found) + '。需要时用 update_event 写 favor。')
        rounds, timed = when(rows)
        off = [r for r in rounds if '假' in season_of(r)[1]]
        if row.get('mapId') in studio_outline.SCHOOL and code in studio_outline.LESSONS and 0 < len(off) < len(rounds) and not re.search('假|补课|返校|集训', str(row.get('title'))):
            out.append(f'“{row["title"]}”在{studio_outline.SCHOOL[row["mapId"]]}，寒暑假也会触发，届时学校放假。只在上课期间出现时，time 写 holiday=false。')
        return out

    def _hands_over(self, draft, event, target, asked=()):
        """`then`: what is played as soon as this event is over, with a word about what that changes for the other one."""
        import studio_plot
        doc, notes = draft.doc, []
        there = doc['events'].get(str(target)) if target else None
        was = int((there or {}).get('type') or 0)
        for old in studio_plot.hand_over(self, draft, event, target, target in asked and was in studio_plot.LIT):
            row = doc['events'].get(str(old))
            if row and not int(row.get('type') or 0) and not studio_plot.led(doc, old):
                notes.append(Fault(f'“{row.get("title")}”不再由“{doc["events"][str(event)].get("title")}”引出，条件满足时会在新回合开始时自动播放。改用其他触发时机请写 when。'))
        return notes + (self._now_led(doc, target, was, f'“{doc["events"][str(event)].get("title")}”') if target else [])

    @staticmethod
    def _single(value):
        if isinstance(value, list) and len(value) > 1:
            raise AgentError('then 只写一个事件。几个事件依次播放时，在前一个上写 then 指向后一个；按选项分开时在选项上写 next_event。')
        return next(iter(value), None) if isinstance(value, list) else value

    def _leads(self, draft, target, event, option, asked=()):
        """`next_event`: an option after which another event is played as soon as this one is over, and what that changes for it."""
        import studio_plot
        doc, was = draft.doc, int((draft.doc['events'].get(str(target)) or {}).get('type') or 0)
        self._follows(draft, target, event, option, target in asked and was in studio_plot.LIT)
        return self._now_led(doc, target, was, f'“{(doc["events"].get(str(event)) or {}).get("title") or event}”的选项“{(doc["options"].get(str(option)) or {}).get("content")}”')

    @staticmethod
    def _now_led(doc, target, was, by):
        row = doc['events'].get(str(target))
        if not row:
            return [Fault(f'原版事件 {target} 保留自己的触发时机与条件，条件不满足时不会接着播放。需要时先用 adopt_original 放进模组。')]
        if not was:
            return []
        if int(row.get('type') or 0):
            return [f'“{row.get("title")}”保留触发时机“{kind_text(row)}”：由{by}引出，在该事件结束时亮出，等玩家触发。要当场直接播放时，when 写“由其他剧情引出”。']
        return [f'“{row.get("title")}”原为“{kind_text({"type": was})}”，现在只由{by}引出，结束后立即播放。']

    def _exclude(self, draft, event, others):
        """Only one of them ever happens: each of the two shuts the other one out."""
        doc, notes, title = draft.doc, [], draft.doc['events'][str(event)].get('title')
        for other in others:
            if other == event:
                raise AgentError('exclude 不能写事件自己。')
            for one, two in ((event, other), (other, event)):
                if str(one) not in doc['events'] or not (self._own(doc, 'events', one) or ('events', str(one)) in draft.was):
                    notes.append(Fault(f'原版事件 {one} 不在模组中，“{title}”发生后它仍会出现。需要互斥时先用 adopt_original 放进模组。'))
                    continue
                row = draft.row('events', one)
                row['condition'] = [c for c in [*(row.get('condition') or []), *([] if [3, -1, two] in (row.get('condition') or []) else [[3, -1, two]])] if c != ALWAYS]
            pair = [doc['events'].get(str(e)) or {} for e in (event, other)]
            if all(int(r.get('type') or 0) in (2, 522) for r in pair) and pair[0].get('npc') != pair[1].get('npc'):  # both are chosen before either has happened
                notes.append(f'“{title}”与“{pair[1].get("title")}”的互动人物不同，游戏在回合开始时就选定各人的剧情，同一回合内两段仍可能都发生。要完全避免，请让两段的时间不重叠。')
        return notes

    def _between(self, draft, event, others):
        """An event put in front of others: they wait for it now, and it waits for what they waited for."""
        import studio_plot
        doc, notes = draft.doc, []
        row = draft.row('events', event)
        for other in others:
            if str(other) not in doc['events'] or not self._own(doc, 'events', other) and ('events', str(other)) not in draft.was:
                raise AgentError(f'before 指向的 {other} 是原版事件。请先用 adopt_original 放进模组。')
            there = draft.row('events', other)
            story = [c for c in there.get('condition') or [] if studio_plot.asked(c) and studio_plot.asked(c)[1]]
            own = [c for c in row.get('condition') or [] if studio_plot.asked(c) and studio_plot.asked(c)[1]]
            if not own:
                row['condition'] = [c for c in row.get('condition') or [] if c != ALWAYS] + clone(story)
                own = story
            there['condition'] = [c for c in there.get('condition') or [] if c not in own and c != ALWAYS] + [[3, 1, event]]
            for before in studio_plot.direct(doc, event):  # what followed at once still does, by way of the new one
                if str(before) in doc['events'] and self._own(doc, 'events', before) and other in studio_plot.next_ones(self, doc, before):
                    studio_plot.hand_over(self, draft, before, event if not int(row.get('type') or 0) else None)
                    studio_plot.hand_over(self, draft, event, other)
            notes.append(f'“{there.get("title")}”改为等“{row.get("title")}”' + (f'，不再直接等' + '、'.join(self._saying(draft, own)) if story else '') + '。')
        return notes

    def _saying(self, draft, rows):
        name = self.names(draft.id, draft.doc)[0]
        return [logic().say('condition', c, name) for c in rows]

    @staticmethod
    def _noted(notes, result):
        """Remarks beside an answer: what asks for something to be done among the problems, everything else as notes."""
        faults, notes = [n for n in notes if isinstance(n, Fault)], [n for n in dict.fromkeys(notes) if not isinstance(n, Fault)]
        few = lambda rows, tail: rows if len(rows) < 13 else [*rows[:11], f'另有 {len(rows) - 11} {tail}']  # whoever reads twelve and no more takes them for all there are
        return {**result, **({'notes': few([*notes, *result.get('notes', [])], '条说明未列出。')} if notes else {}), **({'problems': few([*dict.fromkeys(faults), *result.get('problems', [])], '处问题未列出，用 check_mod 与 get_outline 查看全部。')} if faults else {})}

    def _call_screen(self, draft, first, npc, lines=()):
        """The phone on the screen: [4007, background of the caller, caller]. The protagonist has to be there first, and to
        speak or to be highlighted: only then the game shows them on the phone. The editor sets up a new call in the same way."""
        row, notes, talks = draft.row('talks', first), [], draft.doc['talks']
        begins = next((t for t in lines if (talks[str(t)].get('screenEffect') or [0])[0] == 4007), None)
        if not row.get('screenEffect'):
            import studio_craft
            row['bg'] = row.get('bg') or studio_craft.at_the_phone(draft.doc, [talks[str(t)] for t in lines or [first]])
            if not any(a[0] == PROTAGONIST and a[1] in ENTRY for a in acts(row)):
                row['roles'] = [[PROTAGONIST, 1002, 1, 2, 0], *(row.get('roles') or [])]
            if begins is None:  # a narrator who only tells that it rings comes before the call: the original begins it with the next line then
                text, after = str(row.get('content') or ''), next(iter(ids(row.get('nextTalk'))), None)
                begins = after if after and speaker_of(row) == NARRATOR != speaker_of(talks.get(str(after)) or {'roleIds': [-1]}) and re.search('铃|响|震|来电', text) and not re.search('接起|接通|拿起|按下', text) else first
                there = draft.row('talks', begins)
                there['screenEffect'] = [4007, studio_craft._home(draft.doc, npc, [talks[str(t)] for t in lines or [first]]), npc]
        for row in [draft.row('talks', t) for t in dict.fromkeys((first, begins or first))]:
            if speaker_of(row) != PROTAGONIST and PROTAGONIST not in (row.get('highlights') or []):
                row['highlights'] = [PROTAGONIST, *(row.get('highlights') or [])]
        if lines and not any((talks[str(t)].get('screenEffect') or [0])[0] == 4008 for t in lines):
            import studio_plot
            last = [t for key, t in studio_plot.ends(draft.doc, lines) if key == 'talks']
            told = [t for t in last if speaker_of(talks[str(t)]) == NARRATOR and not talks[str(t)].get('screenEffect')]
            for t in told:  # the original hangs up while the narrator speaks
                draft.row('talks', t)['screenEffect'] = [4008]
            if last and len(told) < len(last):
                notes.append('结尾不是旁白，未自动挂断。原版在最后一句旁白上写 screen="挂电话"，可用 add_lines 补一句。')
        return notes

    def _other_caller(self, draft, chain, was, npc):
        """Somebody else is on the other end of the line: the call goes to them, in the place the author has chosen. Only a picture that
        was the former caller's own home changes with the person."""
        import studio_craft
        talks, name, notes = draft.doc['talks'], self.names(draft.id, draft.doc)[0], []
        lines = [talks[str(t)] for t in chain]
        for t in [t for t in chain if (talks[str(t)].get('screenEffect') or [0])[0] == 4007]:
            place, on = (talks[str(t)]['screenEffect'] + [0, 0])[1], [int(v) for v in talks[str(t)]['screenEffect'][2:]]
            home = place in (0, studio_craft._home(draft.doc, was, lines), studio_craft._home(draft.doc, was))
            there = studio_craft._home(draft.doc, npc, lines) if home else place
            draft.row('talks', t)['screenEffect'] = [4007, there, *dict.fromkeys(npc if p == was else p for p in on or [npc])]
            notes.append(f'对方一侧的背景' + (f'由“{name("BgCfg", place)}”改为“{name("BgCfg", there)}”，与新的来电人物相符。' if there != place else f'仍为“{name("BgCfg", place)}”。') + '要换时在开始通话的一句写 screen 的 background。')
        said = [t for t in chain if was in ids(talks[str(t)].get('roleIds'))]
        if said:
            notes.append(Fault(f'通话对象已改为“{name("PersonCfg", npc)}”，而对话中仍有 {len(said)} 句由“{name("PersonCfg", was)}”说（{SEVERAL(map(str, said[:6]))}），通话画面中看不到说话人。请用 edit_line 改写 speaker 与台词。'))
        return notes

    def _follows(self, draft, target, source, option=None, kept=False):
        """An event another one hands over to is played by nothing else, and never before it. The game looks at its
        condition again when it comes out of the queue, and at the start of every round: it names the option that leads
        there, and with several ways in, any one of them is enough. `kept`: a button or a call that lights up then stays one."""
        doc = draft.doc
        if str(target) not in doc['events']:  # an original event keeps its own trigger
            return
        row = draft.row('events', target)
        row['type'] = row.get('type') if kept else 0
        rest = [c for c in row.get('condition') or [] if c != ALWAYS]
        if any(c[:2] == [3, 1] and source in c[2:] or option and c[:2] == [3, 2] and option in c[2:] for c in rest):
            row['condition'] = rest
            return
        hands = lambda found: any(isinstance(e, list) and e[:2] == [50, 100] and target in e[2:] for e in (found or {}).get('effect') or [])
        event = {o: int(t) // 1000 for t, r in doc['talks'].items() for o in choices(r)}
        mine = lambda c: c[:1] == [3] and len(c) < 5 and (c[1] == 2 and all(hands(doc['options'].get(str(o))) for o in c[2:]) or c[1] == 1 and all(any(hands(r) for t, r in doc['talks'].items() if int(t) // 1000 == e) or any(hands(doc['options'].get(str(o))) for o, at in event.items() if at == e) for e in c[2:]))
        before = next((c for c in rest if mine(c)), None)
        want = [3, 2, option] if option else [3, 1, source]
        if before:  # the game reads two numbers in one condition
            if before[1] == want[1] and len(before) == 3:
                want = [*before, want[2]]
            else:
                ways = list(dict.fromkeys([*(before[2:] if before[1] == 1 else [event.get(o, 0) for o in before[2:]]), source]))
                if len(ways) > 2:
                    raise AgentError(f'“{row.get("title")}”已由两处剧情引出，条件最多写两处。三处以上请用开关：create_switch 新建，各处写效果 [100, 10, 开关]，它的条件写 [100, 10, 开关]。', code='invalid')
                want = [3, 1, *ways]
        row['condition'] = [want if c is before else c for c in rest] if before else [*rest, want]

    def _kind(self, value):
        kind = str(value or '由其他剧情引出').strip()
        if kind not in WHEN:
            close = difflib.get_close_matches(kind, WHEN, 3, .3)
            raise AgentError(f'when“{kind}”无效。' + (f'是否应为：{SEVERAL(close)}？' if close else '') + f'可用：{SEVERAL(WHEN)}。')
        return kind

    def _object(self, draft, kind, given):
        """(type, npc, mapId) of a trigger: what `npc` means depends on the kind of event."""
        doc, pid, (code, needs, _) = draft.doc, draft.id, WHEN[kind]
        place, who = self._place(pid, given.get('place')), self._speaker(doc, given['who']) if given.get('who') not in NOTHING else 0
        if needs == 'person' and who <= 0:
            raise AgentError(f'“{kind}”需要写明 who（人物）。')
        if needs == 'item':
            item = given.get('item')
            if item in (None, ''):
                raise AgentError(f'“{kind}”需要写明 item（物品）。')
            return code, int(item) if is_number(item) and str(int(item)) in self._rows(pid, 'BookCfg') else self._named(pid, 'ItemCfg', item, '物品'), place
        if needs == 'state':
            if given.get('state_id') in (None, ''):
                raise AgentError(f'“{kind}”需要写明 state_id（状态）。')
            return code, self._named(pid, 'PersonStateCfg', given['state_id'], '状态'), place
        if needs in ('object', 'club'):
            if not is_number(given.get('target')):
                raise AgentError(f'“{kind}”需要在 target 写明编号，可用 find 查找同类原版事件参考。')
            return code, int(given['target']), place
        if needs == 'place':
            from mod_texts import DOORS
            if not place:
                raise AgentError(f'“{kind}”需要写明 place（地点）。')
            kinds = self._rows(pid, 'EvtTypeCfg')  # the game keeps a queue only for the kinds of events that stand there
            if str(code + place) not in kinds if kinds else place not in DOORS:
                raise AgentError(f'“{kind}”只在{SEVERAL(str((self._rows(pid, "MapCfg").get(str(p)) or {}).get("name") or p) for p in sorted(DOORS))}有效，在其他地点不会触发。改用“社交时”或“可选事件按钮”并写 place。')
            return code + place, max(0, who), 0
        return code, max(0, who), 0 if code in (22, 70, 71) else place  # a topic with a place never comes up, a call has none

    def _demands(self, draft, given, names, known, option_keys, what):
        """The condition rows of everything an author can ask for."""
        doc, rows = draft.doc, time_rows(given.get('time'))
        story = Named(self, doc, known, option_keys, names[0].story.coming if names[0].story else None)
        story.planned, story.digits = (names[0].story.planned, names[0].story.digits) if names[0].story else ({}, frozenset())
        rows += [[3, 1, *self._either(k, 'after', lambda v: story.event(v, 'after'))] for k in self._all_of(given.get('after'))]
        rows += [[3, -1, story.event(k, 'not_after')] for v in self._all_of(given.get('not_after')) for k in (v if isinstance(v, list) else [v])]
        rows += [[3, 2, *self._either(k, 'after_option', lambda v: story.option(v, 'after_option'))] for k in self._all_of(given.get('after_option'))]
        rows += [[3, 3, *self._either(k, 'after_line', lambda v: story.line(v, 'after_line', False))] for k in self._all_of(given.get('after_line'))]
        if given.get('gender') not in (None, '', '无', '不限'):
            sex = {'男': 1, '男生': 1, '男主角': 1, 'male': 1, '女': 2, '女生': 2, '女主角': 2, 'female': 2}.get(str(given['gender']).strip())
            if not sex:
                raise AgentError(f'gender 可写“男”或“女”（只在该性别的主角存档中出现）：{given["gender"]!r}。')
            rows.append([1, 99, sex])
        who = given.get('who')
        rows += self._liked(doc, given.get('favor'), 0 if who in NOTHING else self._speaker(doc, who))
        return rows + self._checked('condition', given.get('condition'), names, what + ' condition ', story)

    @staticmethod
    def _all_of(value):
        """What has to have happened, each entry by itself. An entry that is a list, or {"any": [...]}, is content with one of its own."""
        value = [value] if isinstance(value, dict) else listed(value)
        return [v['any'] if isinstance(v, dict) and isinstance(v.get('any'), list) else v for v in value if v not in (None, '', [])]

    @staticmethod
    def _either(value, label, find):
        ways = value if isinstance(value, list) else [value]
        if len(ways) > 2:  # the game reads two numbers in one condition
            raise AgentError(f'{label} 中“任一即可”最多写两项，这是游戏的限制。三项以上请用开关：create_switch 新建，各处结尾写效果 [100, 10, 开关]，condition 写 [[100, 10, 开关]]。')
        return list(dict.fromkeys(find(v) for v in ways))

    @staticmethod
    def _possible(title, condition):
        rounds, timed = when(condition)
        if timed and not rounds:
            raise AgentError(f'“{title}”的时间条件互相矛盾，永远不会触发。', code='invalid')

    def _trigger(self, draft, e, ident, names, known, option_keys, notes=None):
        import studio_plot
        kind = self._kind(e.get('when'))
        code, npc, place = self._object(draft, kind, e)
        condition = self._own_terms(code, npc, self._demands(draft, e, names, known, option_keys, f'“{e["title"]}”的'))
        if WHEN[kind][2] and not condition and not (code == 0 and e.get('before') not in (*NOTHING, [])) and ident not in draft.lit and not studio_plot.lit(draft.doc, ident):
            raise AgentError(f'“{e["title"]}”的触发时机为“{kind}”，没有条件时不会自动触发。请至少写 time，例如 {{"grade": "初一"}}。', code='invalid')
        self._possible(e['title'], condition)
        if WHEN[kind][1] == 'action':
            table, _ = self._bind_action(draft, ident, e.get('action'))
            if notes is not None and table == 'ActionCfg' and [c for c in condition if c != ALWAYS]:
                notes.append(Fault(f'“{e["title"]}”在每次执行行动时都会播放（mode=always），游戏不检查它的条件、概率与次数。需要条件时改用 mode=random。'))
        row = {**self._bare(ident, e['title']), 'type': code, 'npc': npc, 'mapId': place, 'maxcount': self._times(e['times']) if e.get('times') is not None else 1, 'condition': condition}
        if e.get('chance') is not None:
            studio_plot.set_odds(row, chance(e['chance']))
        if notes is not None and code == 4:
            notes += self._both_odds(draft, ident, row)
        if notes is not None and row['maxcount'] > 1 and code == 4:
            notes.append(f'“{e["title"]}”是行动中的随机剧情，每局只出现一次，次数设置不起作用。')
        return row

    def _beside(self, doc, event, lost):
        """Why an event cannot wait for these conditions [3, 1, …] as well, given when, for whom and after what it happens now; or nothing."""
        from studio_plot import OPENING
        native, memo = self.store.catalog_rows('EvtCfg'), {}
        row = lambda i: doc['events'].get(str(i)) or native.get(str(i)) or {}
        terms = lambda i, code: [[int(v) for v in c[2:4] if v] for c in row(i).get('condition') or [] if isinstance(c, list) and len(c) > 2 and c[:2] == [3, code]]
        gender = lambda i: next((int(c[2]) for c in row(i).get('condition') or [] if isinstance(c, list) and len(c) > 2 and c[:2] == [1, 99]), 0)

        def early(i):
            """The first round in which it can come; 99 when it waits for the event in question."""
            if i not in memo:
                memo[i] = 99 if i == event else 1
                rounds, timed = when(row(i).get('condition'))
                first = max([min(map(early, ways)) + (row(i).get('type') in OPENING) for ways in terms(i, 1)], default=1)
                memo[i] = 99 if first >= 99 else next((r for r in rounds if r >= first), 98) if timed else first
            return memo[i]
        rounds, timed = when(row(event).get('condition'))
        last = (rounds[-1] if timed and rounds else 61) - (row(event).get('type') in OPENING)
        for c in lost:
            ways = [int(v) for v in c[2:4] if v]
            name, first = '或'.join(f'“{row(i).get("title") or i}”' for i in ways), min(map(early, ways))
            if all(NEVER in (row(i).get('condition') or []) for i in ways):
                return f'{name}在本模组中已停用'
            if any(set(ways) & set(shut) for shut in terms(event, -1)):
                return f'本事件要求{name}未触发过'
            if first == 99:
                return f'{name}现在要等本事件先触发'
            if first > last:
                return f'{name}最早在{round_text(first)}触发，晚于本事件现在的时间（{span_text(row(event).get("condition"))}）' if first < 62 else f'{name}在本模组中不会触发'
            if gender(event) and all(gender(i) == 3 - gender(event) for i in ways):
                return f'{name}只在{"男" if gender(event) == 2 else "女"}主角的存档中出现'
            for other in {i for w in terms(event, 1) for i in w if len(w) == 1} - set(ways):
                if len(ways) == 1 and [ways[0]] in terms(other, -1) and [other] in terms(ways[0], -1):
                    return f'{name}与“{row(other).get("title") or other}”互斥，只会发生其中一个'
        return ''

    def _one_sided(self, row, called=None):
        """Many original events exist twice, once for each protagonist. A sequel to only one of them is lost for half of the players."""
        native, person = self.store.catalog_rows('EvtCfg'), self.store.catalog_rows('PersonCfg').get(str(row.get('npc') or '')) or {}
        gender = lambda r: next((int(c[2]) for c in (r or {}).get('condition') or [] if isinstance(c, list) and len(c) > 2 and c[:2] == [1, 99]), 0)
        if gender(row) or (person.get('init') or [0])[0] in (3, 4):
            return []
        out = []
        for c in row.get('condition') or []:
            if not (isinstance(c, list) and len(c) > 2 and c[:2] == [3, 1]):
                continue
            sides = {gender(native.get(str(int(v)))) for v in c[2:4]}
            if len(sides) == 1 and sides < {1, 2}:
                ident, side = int(c[2]), sides.pop()
                other = next((k for k in (str(ident + 400000), str(ident - 400000)) if gender(native.get(k)) == 3 - side and native[k].get('npc') == native[str(ident)].get('npc')), None)
                out.append(f'前置的原版事件“{native[str(ident)].get("title")}”（{ident}）只在{"男" if side == 1 else "女"}主角的存档中出现，{"女" if side == 1 else "男"}主角不会触发{called or "本事件"}。' + (f'男女都要触发时，不写 after，改写条件 [3, 1, {ident}, {other}]。' if other and len(c) == 3 else '只面向一种主角时，写条件 [1, 99, ' + str(side) + ']。'))
        return out

    @staticmethod
    def _own_terms(code, npc, condition):
        """What a kind of event cannot do without: the state it stands for, and a word for "at any time" where the player starts it."""
        if code == 60 and npc and not any(c[:2] == [8, 1] and npc in c[2:] for c in condition):
            return [[8, 1, npc], *condition]
        return condition or ([list(ALWAYS)] if code == 70 or 800 < code < 1000 else [])

    def _bind_action(self, draft, ident, given):
        given = given if isinstance(given, dict) else {'action': given}
        if given.get('action') in (None, ''):
            raise AgentError('“执行指定行动时”需要写明 action，例如 {"action": "图书馆自习", "mode": "random", "rate": 0.5}。')
        action = self._named(draft.id, 'ActionCfg', given['action'], '行动')
        key, table, empty = ('actions', 'ActionCfg', {}) if given.get('mode') == 'always' else ('actionEvents', 'ActionEvtCfg', {'id': action, 'evts': [], 'rate': 1})
        row = clone(draft.doc.get(key, {}).get(str(action)) or self.store.catalog_rows(table).get(str(action)) or empty)
        if key == 'actions':
            row.update(id=action, evtId=ident)
        else:
            row['evts'] = [*[i for i in ids(row.get('evts')) if i != ident], ident]
            if given.get('rate') is not None:
                row['rate'] = chance(given['rate'])
        draft.put(key, action, row)
        return table, action

    @staticmethod
    def _term(time):
        """小学 or 初中 when an event can only come then: people look, and pull faces, as they did at that age."""
        import craft
        try:
            some = craft.stages({'condition': time_rows(time)})
        except AgentError:  # said where the time itself is read
            return ''
        return '' if not some or '小学' in some and len(some) > 1 else some[0]

    def _both_odds(self, draft, ident, row):
        """ActionMgr.GetActionLoadingEvt rolls twice: whether the action brings up anything at all, then every event for itself."""
        own = float(row.get('rate') if row.get('rate') is not None else 1)
        for action, r in {**self.store.catalog_rows('ActionEvtCfg'), **draft.doc.get('actionEvents', {})}.items():
            first = float(r.get('rate') if isinstance(r, dict) and r.get('rate') is not None else 1)
            if own < 1 and first < 1 and isinstance(r, dict) and ident in ids(r.get('evts')):
                name = self.names(draft.id, draft.doc)[0]('ActionCfg', int(action))
                yield f'每次执行“{name}”碰上“{row.get("title")}”的机会为 {own * first:.0%}：先按 {first:.0%} 决定是否引出剧情（action 的 rate），再按 {own:.0%} 决定是否为本事件（chance）。只需其中一个时，另一个写 1。'

    def _said(self, doc, given, label, known=None):
        """A line by its number, as “event.words” or {"event", "text"}, or by words that are said only once in this mod."""
        return Named(self, doc, known).line(given, label, False)

    def _shelve(self, pid, events, numbers, storyline, preds, before=None, ahead=(), again=()):
        """Storylines and work states shown on the event page: new events stand behind the ones they follow and in front of those in
        `ahead`. `before`: the storylines as this call has changed them already. `again`: events that have been there before keep their place."""
        import studio_plot
        there, remarks = self._side(pid, 'EventFolderCfg'), self._side(pid, 'EventNoteCfg')
        folders, notes = clone(there), {}
        folders.update(clone((before or {}).get('set') or {}))

        def named(e):
            name = str(e.get('storyline') or storyline or '').strip().strip('《》')
            key = self._storyline(folders, name) if name else None
            return None if key and any(x is e and i in again and i in ids(folders[key].get('events')) for i, x in zip(numbers, events)) else key
        changed = studio_plot.shelve(folders, named, events, numbers, preds, ahead)
        for ident, e in zip(numbers, events):
            if e.get('state') or e.get('note') is not None and 'note' in e:
                old = remarks.get(str(ident)) or {}
                notes[str(ident)] = {'id': ident, 'state': self._state(e['state']) if e.get('state') else old.get('state') or '', 'note': str(e['note'] or '') if 'note' in e else old.get('note') or ''}
        return {'EventFolderCfg': {'set': changed, 'remove': [], 'base': {k: there[k] for k in changed if k in there}}, 'EventNoteCfg': {'set': notes, 'remove': [], 'base': {k: remarks[k] for k in notes if k in remarks}}}

    @staticmethod
    def _storyline(folders, name):
        key = next((k for k, f in folders.items() if f.get('name') == name), None)
        if key is None:
            key = str(max([int(k) for k in folders if str(k).isdigit()] or [0]) + 1)
            folders[key] = {'id': int(key), 'name': name, 'color': COLORS[(int(key) - 1) % len(COLORS)], 'order': int(key), 'note': '', 'events': []}
        return key

    @staticmethod
    def _state(value):
        if value in (None, '', '无'):
            return ''
        value = {'完成': '已完成', '写完': '已完成', '已写完': '已完成', '修改': '待修改', '需修改': '待修改', '写作中': '编写中', '进行中': '编写中'}.get(value, value)
        if value not in STATES and value not in STATES.values():
            raise AgentError(f'state 可写：{SEVERAL(STATES)}，写“无”取消。')
        return STATES.get(value, value)

    def add_lines(self, mod, event=None, lines=None, after=None, before=None, move=None):
        """New lines at the end of an event, where every way through it goes on to them, behind one line or in front of one; or lines that are there already, moved."""
        import studio_lines
        done = studio_lines.add(self, mod, event, lines, after, before, move)
        return {**done, **self._unfinished(self._project(mod)['id'], [done['eventId']], added=done['lineIds'])} if lines and len(done.get('lineIds') or ()) > 2 and done.get('eventId') else done

    def update_event(self, mod, event, unasked=None, **given):
        """When, where, to whom and how often an event happens, in the same words create_events uses; and what it follows, shuts out,
        hands over to or takes in. `unasked`(marks): those nobody has been asked about in this conversation, see _stranded."""
        import studio_plot
        draft = self._draft(mod)
        doc, given = draft.doc, dict(given)
        if isinstance(event, (list, dict)):
            raise AgentError('update_event 一次修改一个事件。整条线的先后用 order_events，整体推迟用 batch_edit，状态与剧情线用 organize_events。')
        event = self._event_id(doc, event)
        if set(given) - {'title', 'time', 'favor', 'gender', 'chance', 'times', 'state', 'note', 'storyline'}:  # the rest looks into the dialogue as well
            self._readable(doc, 'talks', 'options')
        if str(event) not in doc['events'] or not self._own(doc, 'events', event):
            raise AgentError('这是原版事件。请先用 adopt_original 放进模组再修改。')
        names, native = self.names(draft.id, doc), str(event) in self.store.catalog_rows('EvtCfg')
        planned = self._planned(draft, event) if set(given) - {'state', 'note', 'storyline'} else None
        merge, then, exclude, side = given.pop('merge', None), given.pop('then', None), given.pop('exclude', None), {k: given.pop(k) for k in ('state', 'note', 'storyline') if k in given}
        known = lambda v, label: self._event_id(doc, v, label + ' 指向的事件')
        gone, notes = self._settle(draft, event, given, names, known, {})
        if then is not None:
            then = self._single(then)
            notes += self._hands_over(draft, event, None if then in NOTHING else known(then, 'then'))
        if exclude is not None and exclude not in (*NOTHING, []):
            notes += self._exclude(draft, event, [known(v, 'exclude') for v in listed(exclude)])
        elif exclude is not None:  # both sides come free again
            for other in [i for c in clone(doc['events'][str(event)].get('condition') or []) if c[:2] == [3, -1] for i in c[2:4] if i != event and [3, -1, event] in ((doc['events'].get(str(i)) or {}).get('condition') or []) and self._own(doc, 'events', i)]:
                for one, two in ((event, other), (other, event)):
                    draft.row('events', one)['condition'] = [c for c in doc['events'][str(one)]['condition'] if c != [3, -1, two]]
        tables = {}
        for other in [known(v, 'merge') for v in listed(merge)] if merge not in (*NOTHING, []) else ():
            title, lines, terms = studio_plot.join(self, draft, event, other)
            folders, remarks = clone(self._side(draft.id, 'EventFolderCfg')), self._side(draft.id, 'EventNoteCfg')
            was = clone(folders)
            for f in folders.values():
                f['events'] = [e for e in ids(f.get('events')) if e != other]
            tables['EventFolderCfg'] = {'set': {k: f for k, f in folders.items() if f != was[k]}, 'remove': [], 'base': {k: f for k, f in was.items() if f != folders[k]}}
            said = '\n'.join(filter(None, [(remarks.get(str(event)) or {}).get('note') or '', (remarks.get(str(other)) or {}).get('note') or '']))
            if (remarks.get(str(other)) or {}).get('note'):
                side.setdefault('note', said)
            tables['EventNoteCfg'] = {'set': {}, 'remove': [str(other)] if str(other) in remarks else []}
            notes.append(f'“{title}”的 {len(lines)} 句已原样接在末尾，该事件不再单独存在，原来等它的剧情改等本事件。' + (f'它自己的触发条件随之取消：{"、".join(self._saying(draft, [c for c in terms if c != ALWAYS and not (studio_plot.asked(c) and event in studio_plot.asked(c)[2])]))}。' if terms else ''))
        lost = [c for c in gone if c[:2] == [3, 1] and all(str(int(v)) in self.store.catalog_rows('EvtCfg') for v in c[2:4] if v)] if native and 'after' in given else []
        if lost:  # what was asked for is done; whether the old one can stay beside it depends on everything else that was asked for
            why, both = self._beside(doc, event, lost), [v[0] if len(v) == 1 else v for c in lost for v in [[int(v) for v in c[2:4] if v]]]
            text = f'原版自带的前置{"、".join(self._saying(draft, lost))}已被替换。'
            notes.append(text + (f'{why}，不能一并保留。' if why else f'作者要求两者都满足时才需要一并保留：after 写数组 {json.dumps([*both, *listed(given["after"])], ensure_ascii=False)}。'))
        if 'after' in given and not {'after_line', 'after_option', 'condition'} & set(given):  # an old way of waiting that is easily overlooked
            line, option = studio_plot.homes(doc)
            fresh = {v for c in doc['events'][str(event)].get('condition') or [] for a in [studio_plot.asked(c)] if a and a[:2] == (1, True) for v in a[2]}
            for kind, word, home in ((3, 'after_line', line), (2, 'after_option', option)):
                still = [c for c in doc['events'][str(event)].get('condition') or [] for a in [studio_plot.asked(c)] if a and a[1] and a[0] in ((3, 30) if kind == 3 else (2,)) and not {home(v) for v in a[2]} & fresh]
                if still:
                    notes.append(f'除 after 外仍要求{"、".join(self._saying(draft, still))}。只按新的前置出现时，另写 {word}="无"。')
        if side:
            shelf = self._shelve(draft.id, [side], [event], None, [studio_plot.direct(doc, event)], tables.get('EventFolderCfg'))
            tables['EventFolderCfg'] = shelf['EventFolderCfg'] if side.get('storyline') else tables.get('EventFolderCfg') or shelf['EventFolderCfg']
            tables['EventNoteCfg'] = {**shelf['EventNoteCfg'], 'remove': (tables.get('EventNoteCfg') or {}).get('remove', [])}
        row, how = doc['events'][str(event)], {'when', 'who', 'place', 'time', 'favor', 'gender', 'chance', 'times', 'condition', 'add_condition', 'remove_condition', *WAITS} & set(given) or not all(v is None for v in (then, exclude, merge))
        if how:
            self._stranded(draft, unasked)
        notes += map(Fault, self._one_sided(row) if {'after', 'condition', 'add_condition'} & set(given) else ())
        notes += self._untimely(draft, [event]) if how else ()
        now = row.get('condition') or []
        dropped = [c for c in gone if c not in now and c != ALWAYS]
        remark = ((tables.get('EventNoteCfg') or {}).get('set') or {}).get(str(event)) or {}
        shown = {**({'storyline': side['storyline']} if side.get('storyline') else {}), **({'state': next((k for k, v in STATES.items() if v == remark['state']), remark['state'])} if remark.get('state') else {}), **({'note': remark['note']} if remark.get('note') else {})}
        if planned and (now_ := self._planned(draft, event)) and (new := [text for d in now_[2] if d not in planned[2] for text in d[1:]]):  # agreed with the author once: nobody finds out later by chance
            notes.append(f'与大纲《{now_[0][1]["title"]}》的“{now_[1]["key"]}”一章不同：{"；".join(new)}。以事件为准时，用 save_outline 写 outline={now_[0][0]} 改这一章。')
        result = self._save(draft, {'event': event, **self._told(draft, event, names), **shown, **({'replaced': self._saying(draft, dropped)} if dropped else {})}, tables)
        return self._noted(notes, self._mine_first(result, [row.get('title')]))

    def _untimely(self, draft, events):
        """What is still wrong with when these events come after somebody has changed it, as far as a call can mend it: half a repair is answered as one.
        What never comes at all is named by the check behind every save."""
        import studio_craft
        timely = lambda f: '触发设置' in f['where'] or any(w in f['problem'] for w in ('开头写着', '台词说现在是', '下一回合才出现'))
        found = [f for e in events if NEVER not in (draft.doc['events'][str(e)].get('condition') or []) for f in studio_craft._held(self, draft.id, draft.doc, e, set())[0] if f['weight'] > 4 and timely(f) and '{' in f['fix']]
        return [Fault(f"{f['where']}：{f['problem']}修复：{f['fix']}。作者要求如此的保留。") for f in found]

    def _planned(self, draft, event):
        """((number, outline), chapter, where the two differ) of an event that is a chapter of an outline."""
        import studio_outline
        found = studio_outline.rows(self, draft.id)
        k, e = next(((k, e) for k, r in found.items() for e in r['events'] if studio_outline.written(draft.doc, e) == event and e.get('original') in (None, '')), (None, None))
        return ((k, found[k]), e, studio_outline.differing(self, draft, e, event, found)) if e else None

    @staticmethod
    def _mine_first(result, titles):
        """What is wrong with the events that were just changed comes before what follows from it elsewhere."""
        if result.get('problems'):
            result['problems'] = sorted(result['problems'], key=lambda p: not any(p.startswith(f'事件 {t}：') or p.startswith(f'事件“{t}”') for t in titles))
        return result

    def _settle(self, draft, event, given, names, known, option_keys):
        """Everything about an event but its lines, in the words of create_events. Only what is given changes.
        Returns (the conditions it had before, remarks for whoever asked)."""
        import studio_plot
        doc, row, notes = draft.doc, draft.row('events', event), []
        had, likely, code, was = clone(row.get('condition') or []), studio_plot.odds(row), int(row.get('type') or 0), row.get('npc')
        if 'title' in given:
            row['title'] = str(given['title']).strip()
            if not row['title']:
                raise AgentError('title 不能为空。')
        given = {k: v for k, v in given.items() if not (k in ('action', 'item', 'state_id', 'target') and v in NOTHING)}  # “no action any more” follows from the new trigger
        if {'when', 'who', 'place', 'action', 'item', 'state_id', 'target'} & set(given):
            kind = self._kind(given['when']) if given.get('when') else kind_text(row)
            if kind not in WHEN:  # an unusual kind of the original: only what it stands on can change
                row.update({'npc': max(0, self._speaker(doc, given['who']))} if 'who' in given else {}, **({'mapId': self._place(draft.id, given['place'])} if 'place' in given else {}))
            else:
                same, needs = kind == kind_text(row), WHEN[kind][1]
                now = {'place': code - 900 if 900 < code < 1000 else code - 800 if 800 < code < 900 else row.get('mapId')}
                now.update({'item': row.get('npc'), 'state_id': row.get('npc'), 'target': row.get('npc')} if same else {})
                if row.get('npc') and (WHEN.get(kind_text(row)) or (0, None))[1] in (None, 'person', 'place'):
                    now['who'] = row['npc']
                if needs == 'action' and (not same or 'action' in given):
                    bound = self._bind_action(draft, event, given.get('action'))
                    studio_plot.unbind(self, draft, event, bound)
                elif needs != 'action' and (left := studio_plot.unbind(self, draft, event)):
                    notes.append(f'已从行动“{SEVERAL(left)}”的随机剧情中移出。')
                row['type'], row['npc'], row['mapId'] = self._object(draft, kind, {**now, **{k: v for k, v in given.items() if k != 'time'}})
                first = next((t for t in ids(row.get('talkId')) if str(t) in doc['talks']), None)
                calls, chain = row['type'] in (70, 71), self._chain(doc, event)
                if first and calls and (code not in (70, 71) or 'who' in given and row['npc'] != was):
                    notes += self._other_caller(draft, chain, was, row['npc']) if code in (70, 71) else []
                    if code not in (70, 71) or not any((doc['talks'][str(t)].get('screenEffect') or [0])[0] == 4007 for t in chain):
                        notes += self._call_screen(draft, first, row['npc'], chain)
                elif first and code in (70, 71) and not calls:
                    for t in chain:
                        if (doc['talks'][str(t)].get('screenEffect') or [0])[0] in (4007, 4008):
                            draft.row('talks', t)['screenEffect'] = []
                    line = draft.row('talks', first)
                    if was and not any(a[0] == was and a[1] in ENTRY for a in acts(line)):  # the call had brought them in
                        line['roles'] = [[was, 1002, 1, 1, 0], [was, 3007, 0], *(line.get('roles') or [])]
                if (row['type'] not in studio_plot.LIT and row['type'] != code or given.get('when') == '新回合开始时') and studio_plot.led(doc, event) and (by := studio_plot.unled(self, draft, event)):
                    notes.append(f'原来由{"、".join(f"“{(doc["events"].get(str(e)) or {}).get("title") or e}”" for e in by)}结束后接着播放，与“{kind}”不符，已去掉；仍在那之后才会出现。')
                if row['type'] == 0 and code and given.get('when') == '由其他剧情引出' and not studio_plot.led(doc, event):
                    notes.append(Fault(f'没有剧情引出“{row.get("title")}”，条件满足时会在新回合开始时自动播放。要紧接在某个事件之后播放，请对那个事件写 then。'))
        npc = int(row.get('npc') or 0) if (WHEN.get(kind_text(row)) or (0, None))[1] in (None, 'person', 'place') else 0
        if {'condition', 'time', 'gender', 'favor', *WAITS} & set(given):
            # What is given takes the place of what was there of the same kind: an old prerequisite left behind would hold the event back for ever.
            swept = [code_ for name, code_ in WAITS.items() if name in given]
            given = {**given, **{name: [] for name in WAITS if name in given and given[name] in NOTHING}}
            liked = [c[2] for c in self._liked(doc, given.get('favor'), npc, True)] if 'favor' in given else []
            holiday = isinstance(given.get('time'), dict) and 'holiday' in given['time']
            kept = [] if 'condition' in given else [c for c in row.get('condition') or [] if c != ALWAYS and c[:2] not in swept and not ('time' in given and is_time(c) and (holiday or c[:2] != [2, 8])) and not (studio_plot.favor(c) and c[2] in liked) and not ('gender' in given and c[:2] == [1, 99])]
            more = self._demands(draft, {**given, 'who': npc}, names, known, option_keys, '')
            if not when([*more, *kept])[0]:  # “not in the holidays” stays, unless the new time is one
                kept = [c for c in kept if c[:2] != [2, 8]]
            row['condition'] = [*[c for c in more if is_time(c) and c not in kept], *kept, *[c for c in more if not is_time(c) and c not in kept]]
            if 'not_after' in given:
                alone = [v for c in more if c[:2] == [3, -1] for v in c[2:4] if str(v) in doc['events'] and v != event and [3, -1, event] not in (doc['events'][str(v)].get('condition') or []) and event not in studio_plot.behind(doc, v)]
                notes += [f'只设置了一侧：“{doc["events"][str(v)].get("title")}”发生后本事件不再出现，反过来它仍会在本事件之后出现。两边只应发生一个时写 exclude。' for v in alone]
        if given.get('add_condition') or given.get('remove_condition'):
            story = Named(self, doc, known, option_keys, names[0].story.coming if names[0].story else None)
            more, less = [self._checked('condition', given.get(k), names, k + ' ', story) if given.get(k) else [] for k in ('add_condition', 'remove_condition')]
            strange = [c for c in less if c not in row['condition']]
            if strange:
                raise AgentError(f'remove_condition 中的“{"”“".join(self._saying(draft, strange))}”不在现有条件中。现有条件：{json.dumps(row["condition"], ensure_ascii=False)}。')
            row['condition'] = [c for c in row.get('condition') or [] if c not in less and c != ALWAYS] + [c for c in more if c not in (row.get('condition') or [])]
        if 'times' in given and (str(given['times']).strip() in OFF or NEVER in (row.get('condition') or [])):  # switched off: everything else it asks for stays written down
            stop = str(given['times']).strip() in OFF
            row['condition'] = [*([list(NEVER)] if stop else []), *[c for c in row.get('condition') or [] if c != NEVER]]
            notes.append(f'“{row.get("title")}”已停用，不再出现，原有的条件仍保留。恢复时写 times=1。' if stop else f'“{row.get("title")}”已恢复。')
        if 'times' in given and str(given['times']).strip() not in OFF:
            row['maxcount'] = self._times(given['times'])
            alone = [c for c in row.get('condition') or [] if studio_plot.asked(c) and studio_plot.asked(c)[:2] == (1, False) and studio_plot.asked(c)[2] == [event]]
            if row['maxcount'] > 1 and alone and 'condition' not in given:  # “has not happened yet” would keep it to once after all
                row['condition'] = [c for c in row['condition'] if c not in alone]
            if row['maxcount'] > 1 and int(row['type'] or 0) == 4:
                notes.append('行动中的随机剧情每局只出现一次，次数设置不起作用。')
        if 'chance' in given or int(row.get('type') or 0) != code and (likely < 1 or any(studio_plot.luck(c) for c in had)):
            studio_plot.set_odds(row, chance(given['chance']) if 'chance' in given else likely)
        if {'chance', 'action'} & set(given) and int(row.get('type') or 0) == 4:
            notes += self._both_odds(draft, event, row)
        if set(given) - {'title', 'times', 'who'}:
            kept = [c for c in row.get('condition') or [] if not (code == 60 and was != row.get('npc') and c == [8, 1, was])]  # another state than before
            row['condition'] = self._own_terms(int(row.get('type') or 0), row.get('npc'), kept)
        self._possible(row.get('title'), row['condition'])
        if any(r.get('evtId') == event for t, r, mode in studio_plot.actions(self, draft.id, doc, event) if mode == 'always') and [c for c in row['condition'] if c != ALWAYS]:
            notes.append(Fault('该事件在每次执行行动时都会播放（mode=always），游戏不检查它的条件、概率与次数。需要条件时改用 mode=random。'))
        return [c for c in had if c not in (row.get('condition') or [])], notes

    @staticmethod
    def _times(value):
        if str(value).strip() in ('不限', '无限', '不限次数', '反复', '多次', 'unlimited'):
            return AGAIN
        if is_number(value) and int(value) < 1:
            raise AgentError('times 为每局最多触发次数，至少为 1。可以反复触发时写“不限”，停用已有的事件用 update_event 写 0。')
        return number(value, 'times（最多触发次数）', 1)

    def _liked(self, doc, value, npc, blank=False):
        """[[7, 1, person, 好感]]: a number for whoever the event is about, {person: number} for others. `blank`: those as well who are only to lose the one they have (“无”)."""
        if value is None or value in ('', '无', 0) and not blank:
            return []
        if not isinstance(value, dict):
            if npc <= 0:
                raise AgentError('favor 需要互动人物。请写 who，或写成 {"人物": 好感}。')
            value = {npc: value}
        return [[7, 1, self._speaker(doc, p), v if v in ('', '无', 0) else number(v, 'favor（好感要求）', -100000, 100000)] for p, v in value.items() if blank or v not in (None, '', '无', 0)]

    def delete_event(self, mod, event_id):
        """An event of this mod with the lines only it plays; whoever waited for it waits for what it waited for. An original event
        comes back exactly as the game has it."""
        import studio_outline
        import studio_plot
        draft = self._draft(mod)
        self._readable(draft.doc, 'talks', 'options', 'events')
        doc, event = draft.doc, self._event_id(draft.doc, event_id)
        if not self._own(doc, 'events', event):
            raise AgentError(f'“{self._event_title(doc, event)}”（{event}）是原版事件，不能删除。不让它再出现，用 adopt_original 写 event_id={event}、off=true；已写了自己的版本时，写 instead=自己的事件，原来等它的原版剧情改等自己的事件。')
        title, chain = doc['events'][str(event)].get('title') or '', self._chain(doc, event)
        folders, remarks = self._side(draft.id, 'EventFolderCfg'), self._side(draft.id, 'EventNoteCfg')  # its place in the storylines and its remark go with it
        tables = {'EventFolderCfg': {'set': {k: {**f, 'events': [e for e in ids(f.get('events')) if e != event]} for k, f in folders.items() if event in ids(f.get('events'))}, 'remove': [], 'base': {k: f for k, f in folders.items() if event in ids(f.get('events'))}},
                  'EventNoteCfg': {'set': {}, 'remove': [str(event)] if str(event) in remarks else []}}
        noted = {'note': f'事件的备注一并删除：{remarks[str(event)]["note"]}'} if (remarks.get(str(event)) or {}).get('note') else {}
        chapters = [Fault(text) for text in studio_outline.orphaned(self, draft.id, {event})]
        if str(event) in self.store.catalog_rows('EvtCfg') and self.store.original_dialogue.available():
            native = self.store.catalog_rows('EvtCfg')[str(event)]
            talks, options = self.store.original_dialogue.reachable(native.get('talkId', []), native.get('options', []), set(), set())
            offered = [o for t in chain for o in choices(doc['talks'][str(t)])]
            draft.drop('events', event)
            for key, found in (('talks', talks), ('options', options)):
                for ident in found:
                    if self._own(doc, key, ident):
                        draft.drop(key, ident)
                        if key == 'talks':
                            draft.redirect[ident] = 'native'
            more = [t for t in chain if str(t) not in talks and self._own(doc, 'talks', t) and [int(e) for e in doc.get('talkOwners', {}).get(str(t)) or []] in ([], [event])]
            for t in more:  # what the mod had added belongs to nothing any more
                draft.drop('talks', t)
                draft.redirect[str(t)] = []
            for o in offered:
                if str(o) not in options and self._own(doc, 'options', o):
                    draft.drop('options', o)
            draft.doc['branchFolders'] = {k: f for k, f in draft.doc['branchFolders'].items() if f.get('parentTalkId') not in chain}
            return self._noted(chapters, self._save(draft, {'restoredEvent': event, 'title': title, **({'removedLines': len(more)} if more else {}), **noted}, tables))
        done, left, beside = studio_plot.release(self, draft, event)
        draft.drop('events', event)
        result = self._save(draft, {'deletedEvent': event, 'title': title, 'lines': len(chain), **({'relinked': done} if done else {}), **noted}, {**beside, **tables})
        return self._noted([*map(Fault, left), *chapters], result)

    def _event_title(self, doc, event):
        return (doc['events'].get(str(event)) or self.store.catalog_rows('EvtCfg').get(str(event)) or {}).get('title') or event

    def adopt(self, mod, event_id, off=False, instead=None):
        """Bring an original event into the mod so that it can be changed; the rest of the game keeps pointing at it. `off`: it never comes again;
        `instead`: an event of the mod has taken its place, and whatever of the original waited for it waits for that one."""
        project, doc = self._writable(mod)
        event = self._event_id(doc, event_id)
        if str(event) not in self.store.catalog_rows('EvtCfg'):
            raise AgentError(f'原版没有编号为 {event} 的事件。可用 find 查找，where 写 original。' + ('停用本模组的事件用 update_event 写 times=0。' if off or instead not in (*NOTHING, False) else ''))
        if off is True or instead not in (*NOTHING, False):
            import studio_plot
            return studio_plot.retire(self, mod, event, None if instead in (*NOTHING, False) else instead)
        self._call(self.store.restore_original_event, {'projectId': project['id'], 'revision': self.store.revision(self.store.project(project['id'])), 'eventId': event})
        return self.read_event(mod, event)

    # ── single lines ──
    def edit_line(self, mod, talk_id, expect=None, **given):
        """Words, speaker, movements, picture, sound, effect and way on of one line. Only what is given changes."""
        import studio_lines
        return studio_lines.edit(self, mod, talk_id, expect, **given)

    def set_options(self, mod, talk_id, options, rejoin_to=None):
        """Options behind a line. One with an id keeps what is not mentioned, one without is new, and those that are not listed stay."""
        import studio_lines
        return studio_lines.options(self, mod, talk_id, options, rejoin_to)

    def _meeting(self, doc, line, options):
        """The first line that every one of these options comes to."""
        ways = [self._walk(doc, ids((doc['options'].get(str(o)) or {}).get('talkId'))) for o in options]
        return next((t for t in ways[0] if all(t in w for w in ways[1:])), None) if len(ways) > 1 and all(ways) else None

    def _heard(self, pid, doc, lines):
        """{line: number of the music written on it}, from the editor's own ranges, the game's field and the editor's sound effects."""
        out, kinds = {}, self._rows(pid, 'AudioCfg')
        for group in (doc.get('audioCues') or {}).get('bgm') or []:
            for t in group.get('talkIds') or []:
                out.setdefault(int(t), group.get('audioId'))
        for t in lines:
            row = doc['talks'].get(str(t)) or {}
            audio = row.get('audio') or 0
            if t not in out and audio and (audio == -1 or (kinds.get(str(audio)) or {}).get('type', 1) == 1):
                out[t] = audio
            for e in row.get('effect') or []:
                if isinstance(e, list) and len(e) >= 3 and e[0] == 1163 and e[1] in (1, 2, 10, 20):
                    out.setdefault(t, e[2])
        return {t: out[t] for t in lines if t in out}

    @staticmethod
    def _silence(draft, lines):
        cues, lines = draft.cues(), {int(t) for t in lines}
        for group in cues['bgm']:
            group['talkIds'] = [t for t in group.get('talkIds', []) if int(t) not in lines]
        cues['bgm'] = [g for g in cues['bgm'] if g.get('talkIds')]
        return cues

    def set_music(self, mod, line_ids, music=None, loop=True, volume=1, replace=False):
        """Background music from these lines on, or over a stretch of them; music that is already there is only touched when that was asked for."""
        import studio_lines
        return studio_lines.set_music(self, mod, line_ids, music, loop, volume, replace)

    def _restore(self, draft, lines):
        """The season's music comes back the moment the story closes, instead of when the piece has run out. The game keeps
        this in the field that starts a piece or a sound, so it cannot stand on a line that starts one."""
        import scoring
        doc = draft.doc
        busy = [t for t in lines if (doc['talks'][str(t)].get('audio') or 0) > 0]
        if busy:
            raise AgentError(f'对话 {"、".join(map(str, busy[:4]))} 从本句起播放音乐或音效，不能同时写“{scoring.RESTORE}”。请改写在这一句之后、剧情结束之前的句子上。')
        for t in lines:
            draft.row('talks', t)['audio'] = -1
        cut = [t for t in lines if doc['talks'][str(t)].get('bg')]
        return self._save(draft, {'lines': lines, 'music': scoring.RESTORE, **({'note': f'对话 {"、".join(map(str, cut[:4]))} 换背景，写在这样的句子上时音乐会随转场停下。需要放到结尾时，请写在不换背景的句子上。'} if cut else {})})

    def _starts(self, pid, doc, chain, follows):
        """{line: piece} where music begins, from the editor's own ranges and from the game's field. A line between two stretches of
        one piece does not interrupt it: the game only starts another one where another one is named."""
        groups, kinds, own = [g for g in (doc.get('audioCues') or {}).get('bgm') or [] if g.get('talkIds')], self._rows(pid, 'AudioCfg'), {}
        for g in groups:
            own.update({int(t): (g.get('audioId'), g.get('loop', True), g.get('volume', 1)) for t in g['talkIds']})
        for t in chain:
            audio = (doc['talks'].get(str(t)) or {}).get('audio') or 0
            if t not in own and audio > 0 and (kinds.get(str(audio)) or {}).get('type', 1) == 1:
                own[t] = (audio, True, 1)
        before = {t: [] for t in chain}
        for t, after in follows.items():
            for x in after:
                before[x].append(t)
        heard = dict(own)
        for _ in range(len(chain)):  # what comes along to the lines nothing is written on
            more = {t: next(iter(came)) for t in chain if t not in heard and before[t] for came in [{heard.get(p) for p in before[t]}] if len(came) == 1 and None not in came}
            if not more:
                break
            heard.update(more)
        return {t: own[t][0] for t in chain if t in own and own[t][0] and (not before[t] or any(heard.get(p) != own[t] for p in before[t]))}

    def _scored(self, pid, doc, event):
        """(the story an event belongs to, its lines, {line: piece}), from the mod or from the original game."""
        import scoring
        if not self._own(doc, 'events', event):
            if str(event) not in self.store.catalog_rows('EvtCfg'):
                return doc, [], {}
            doc = self._native(doc, event)
        chain = self._chain(doc, event)
        return doc, chain, self._starts(pid, doc, chain, scoring.graph(doc['talks'], doc['options'], chain)) if chain else {}

    def _company(self, pid, doc, event, row):
        """(whether an event is a step of a longer story, the pieces of the events next to it, the other protagonist's version of it when that has music)."""
        import bench_api
        rows, npc = self._rows(pid, 'EvtCfg'), int(row.get('npc') or 0)
        lists = [ids(f.get('events')) for f in self._side(pid, 'EventFolderCfg').values() if isinstance(f, dict) and event in ids(f.get('events'))]
        try:
            links = bench_api.event_links(self.store, pid, server)['links']
        except server.ApiError:
            links = []
        mates = [l['from'] if l['to'] == event else l['to'] for l in links if event in (l['from'], l['to']) and l['kind'] != 'not']
        joined = any(len(l) > 1 for l in lists) or any(int((rows.get(str(m)) or {}).get('npc') or 0) == npc for m in mates if m != event)
        sex = lambda r: next((int(c[2]) for c in r.get('condition') or [] if isinstance(c, list) and c[:2] == [1, 99] and len(c) > 2), 0)
        bare = lambda r: re.sub(r'[（(]\s*[男女](?:主角?|生)?[版线]?\s*[）)]|[男女](?:主角?|生)?[版线]|[男女]$|\s', '', str(r.get('title') or ''))
        beside, twin = {'首': [], '中': []}, None
        for other in dict.fromkeys([*mates, *[x for l in lists for x in (*l[max(0, l.index(event) - 1):l.index(event)], *l[l.index(event) + 1:l.index(event) + 2])]]):
            if other != event and str(other) in rows and {sex(row), sex(rows[str(other)])} != {1, 2}:
                _, chain, starts = self._scored(pid, doc, other)
                for t, piece in starts.items():
                    beside['首' if t == chain[0] else '中'].append(piece)
        if len(bare(row).strip('？?')) > 1:
            for key, r in sorted(rows.items(), key=lambda x: not self._own(doc, 'events', x[0])):
                if key != str(event) and int(r.get('npc') or 0) == npc and {sex(row), sex(r)} == {1, 2} and bare(r) == bare(row):
                    story, chain, starts = self._scored(pid, doc, int(key))
                    if starts:
                        twin = (int(key), story, chain, starts)
                        break
        return joined, beside, twin

    def score_event(self, mod, event, beats, replace=False, always=False):
        """Music for an event the way the original does it: whether at all, from which line, which piece. Branches are kept apart."""
        import scoring
        draft = self._draft(mod)
        doc, pid = draft.doc, draft.id
        ident = self._event_id(doc, event)
        if not self._own(doc, 'events', ident):
            raise AgentError('只能给本模组的事件配乐。原版事件需先用 adopt_original 加入模组。')
        row, chain = doc['events'][str(ident)], self._chain(doc, ident)
        if not chain:
            raise AgentError('这个事件还没有对话。')
        given, spots = [], {}
        for n, b in enumerate(beats or [], 1):
            line = chain[0] if b.get('from') in NOTHING else self._line(doc, b['from']) if is_number(b['from']) else Named(self, doc).line({'event': ident, 'text': b['from']}, f'beats 第 {n} 段的 from')
            if line not in chain:
                raise AgentError(f'beats 第 {n} 段的 from（{line}）不在这个事件里。')
            strong = {'弱': 1, '平缓': 2, '中': 3, '中等': 3, '强': 4, '激烈': 4, '极强': 5}.get(str(b.get('strength')).strip(), b.get('strength') or 3)
            one = {'line': line, 'strength': max(1, min(5, number(strong, f'beats 第 {n} 段的 strength（强度，1 至 5）', -9, 99)))}
            for key, known, plain in (('mood', scoring.data()['moods'], '平淡'), ('scene', scoring.data()['scenes'], '日常闲聊')):
                one[key] = [str(v).strip() for v in listed(b.get(key)) if str(v).strip()][:2] or ([plain] if b.get('music') not in NOTHING else [])  # a piece that is named needs no reasons
                one[key] = [next(iter(like)) if v not in known and len(like := [k for k in known if v in k or k in v]) == 1 else v for v in one[key]]
                wrong = [v for v in one[key] if v not in known]
                if wrong or not one[key]:
                    raise AgentError(f'beats 第 {n} 段的 {key} ' + (f'没有“{wrong[0]}”' if wrong else '未填写') + f'。可用：{"、".join(known)}。')
            if b.get('music') not in NOTHING:
                one['track'] = self._music(self._sounds(pid), b['music'])['audioId']
            spots.setdefault(line, len(given))
            if spots[line] == len(given):
                given.append(one)
        if not given:
            raise AgentError('请把剧情按气氛分段写进 beats，每段写 from、mood、scene、strength。')
        at = {t: n for n, t in enumerate(chain)}
        given.sort(key=lambda b: at[b['line']])
        if 'track' not in given[0]:  # a piece that was named begins where it was asked for
            given[0]['line'] = chain[0]
        for b, after in zip(given, [*given[1:], None]):
            b['lines'] = max(1, (at[after['line']] if after else len(chain)) - at[b['line']])
        name, npc, code = self.names(pid, doc)[0], int(row.get('npc') or 0), int(row.get('type') or 0)
        there = self._heard(pid, doc, chain)
        music = {t: v for t, v in there.items() if v != -1}
        if music and replace is not True:
            return {'event': ident, 'music': [{'line': t, 'music': name('AudioCfg', v)} for t, v in list(music.items())[:6]], 'kept': True, 'note': '这个事件已有背景音乐，没有改动。作者要求重新配乐时写 replace=true。'}
        told, title = ''.join(logic().say('condition', r, name) for r in row.get('condition') or [] if isinstance(r, list)), str(row.get('title') or '')
        joined, beside, twin = self._company(pid, doc, ident, row)
        seen = scoring.about(row)
        sort = scoring.kind(row, lover=seen['lover'], linked=joined)
        cg = any((doc['talks'][str(t)].get('screenEffect') or [0])[0] == 4015 for t in chain)
        yes, why = scoring.decide(sort, given, code=code, who=npc, cg=cg, title=title, lover=seen['lover'], twin=bool(twin))
        if not yes and not (always and code not in scoring.SILENT) and not any('track' in b for b in given):
            return {'event': ident, 'music': [], 'reason': why + '。', 'note': '没有设置音乐，播放时由游戏随机播放。作者明确要求配乐时写 always=true。'}
        if not yes and not always:  # the original would leave this event alone: music only where a piece was named
            given = [b for b in given if 'track' in b]
        times = [w for w in ('春', '夏', '秋', '冬', '除夕', '圣诞节') if w in told or len(w) > 1 and w[:2] in title]
        follows, backs = scoring.graph(doc['talks'], doc['options'], chain), doc.get('backgrounds') or {}
        lights = {t: scoring.light(backs.get(str(b))) for t, b in scoring.shown(chain, follows, doc['talks']).items()}
        same = scoring.alike(chain, doc['talks'], twin[2], twin[1]['talks'], twin[3]) if twin and not any('track' in b for b in given) else None
        made = scoring.plan(chain, follows, given, name=sort, who=name('PersonCfg', npc) if npc > 0 else '', times=times, available={int(k) for k, r in self._sounds(pid).items() if r.get('type', 1) == 1}, lights=lights, beside=beside, twin=same, **seen)
        if not made:
            return {'event': ident, 'music': [], 'reason': '没有可用的曲目。'}
        old = self._starts(pid, doc, chain, follows)
        cues = self._silence(draft, chain)
        for t in there if music else ():  # replaced: the game's own field on these lines goes too
            if (doc['talks'][str(t)].get('audio') or 0) != 0:
                draft.row('talks', t)['audio'] = 0
        starts = {m['line']: m['track'] for m in made}
        heard = scoring.spread(chain, follows, starts)
        for track in dict.fromkeys(m['track'] for m in made):
            cues['bgm'].append({'id': 'ai-' + uuid.uuid4().hex[:16], 'audioId': track, 'loop': True, 'volume': 1, 'talkIds': [t for t in chain if heard.get(t) == track]})
        back = [t for t in scoring.endings(chain, follows, doc['talks'], starts, heard, scoring.restores) if not (doc['talks'][str(t)].get('audio') or 0)]
        for t in back:
            draft.row('talks', t)['audio'] = -1
        lost = [f'{name("AudioCfg", v)}（从 {t} 起）' for t, v in old.items() if starts.get(t) != v]
        return self._save(draft, {'event': ident, **({'replaced': f'原来的{SEVERAL(lost)}已取消。' + ('' if chain[0] in starts or chain[0] not in old else f'第一首从 {next(iter(starts))} 开始，之前由游戏随机播放；要保留开头的音乐，在 beats 中给首句写明 music。')} if lost else {}), 'kind': sort, 'reason': why + '。' if yes else '按作者要求配乐。', 'music': [{'line': m['line'], 'text': (doc['talks'][str(m['line'])].get('content') or '')[:24], 'music': name('AudioCfg', m['track']), 'id': m['track'], 'others': m['others']} for m in made], **({'twin': twin[0]} if same else {}), **({'after': f'剧情结束时立即{scoring.RESTORE}。', 'after_lines': back} if back else {})})

    def delete_lines(self, mod, talk_ids):
        """Delete lines and join what was before them to what comes after, so that the event goes on and nothing they carried gets lost."""
        import studio_lines
        return studio_lines.delete(self, mod, talk_ids)

    # ── reading a story ──
    def _described(self, doc, actions, row=None):
        out = []
        import studio_stage
        for action in actions or []:
            if isinstance(action, list) and len(action) > 1 and isinstance(action[1], (int, float)):
                out.append({'text': studio_stage.movement(self, doc, (doc.get('project') or {}).get('id'), action, row), 'raw': action})
        return out

    def _native(self, doc, event):
        """The story as the game has it, for reading an original event."""
        row = self.store.catalog_rows('EvtCfg')[str(event)]
        talks, options = self.store.original_dialogue.reachable(row.get('talkId', []), row.get('options', []), set(), set()) if self.store.original_dialogue.available() else ({}, {})
        return {**doc, 'events': {**doc['events'], str(event): row}, 'talks': {**talks, **{k: v for k, v in doc['talks'].items() if k in talks}}, 'options': {**options, **doc['options']}, 'audioCues': {}}

    def read_event(self, mod, event_id, start=0, limit=120):
        """An event as a script, from the mod or from the original game, with conditions and effects in words."""
        project, doc = self._load(mod)
        pid, event = project['id'], self._event_id(doc, event_id)
        own = str(event) in doc['events'] and self._own(doc, 'events', event)
        doc = doc if own else self._native(doc, event)
        row, chain = doc['events'][str(event)], self._chain(doc, event)
        name, _ = self.names(pid, doc)
        import studio_stage
        show, part = studio_stage.reader(self, pid, doc, chain, name), chain[start:start + limit]
        lines = [show(tid, next(iter(studio_stage.through(doc, chain[n + 1:n + 2])), None)) for n, tid in enumerate(part, start) if not studio_stage.bridge(doc['talks'][str(tid)])]
        import studio_plot
        told = self._told(Draft(project, {**doc}), event, (name, None))
        remark, back = self._side(pid, 'EventNoteCfg').get(str(event)) or {}, {v: k for k, v in STATES.items()}
        shelf = [f.get('name') for f in self._side(pid, 'EventFolderCfg').values() if event in ids(f.get('events'))]
        return {'id': event, 'title': told.pop('title'), 'source': '本模组' if own else '原版', **told, 'conditionRaw': row.get('condition') or [], 'chance': studio_plot.odds(row), 'times': told.get('times') or row.get('maxcount'),
                **({'storyline': shelf[0]} if shelf else {}), **({'outline': f'《{plan[0][1]["title"]}》（{plan[0][0]}）的“{plan[1]["key"]}”一章' + (f'，与大纲不同：{"；".join(text for _, text in plan[2])}' if plan[2] else '')} if (plan := self._planned(Draft(project, {**doc}), event)) else {}), **({'state': back.get(remark['state'], remark['state'])} if remark.get('state') else {}), **({'note': remark['note']} if remark.get('note') else {}), **self._links(pid, event), 'lineCount': len(chain), 'start': start, 'lines': lines, **self._loose(doc, event, chain, own)}

    def _loose(self, doc, event, chain, own):
        """Lines written for this event that no way through it reaches: they are in the file and never in the game."""
        there = set(chain)
        lost = [k for k in sorted(int(k) for k in doc['_own'].get('talks', ()) if k.isdigit() and int(k) // 1000 == event) if k not in there and str((doc['talks'].get(str(k)) or {}).get('content') or '').strip() and not [e for e in doc.get('talkOwners', {}).get(str(k)) or [] if int(e) != event]] if own else []
        return {'unreached': [{'id': k, 'speaker': self._person_name(doc, speaker_of(doc['talks'][str(k)])), 'text': doc['talks'][str(k)].get('content') or '', **({'next': on} if (on := ids(doc['talks'][str(k)].get('nextTalk'))) else {})} for k in lost[:60]],
                'unreachedNote': '以上台词属于本事件，但没有接入剧情，游戏中不会出现。用 edit_line 的 next 或 set_options 的 goto 接上。'} if lost else {}

    def _links(self, pid, event):
        import bench_api
        try:
            found = bench_api.event_links(self.store, pid, server)
        except server.ApiError:
            return {}
        titles = self._rows(pid, 'EvtCfg')
        word = {'after': '触发后', 'option': '选择选项后', 'line': '看过对话后', 'next': '结束时播放', 'switch': '开关开启后', 'record': '记录达成后', 'not': '互斥'}
        found['links'] = [l for l in found['links'] if l['kind'] == 'next' or not any(o['kind'] == 'next' and (o['from'], o['to']) == (l['from'], l['to']) for o in found['links'])]  # what is played at once waits for it all the same
        show = lambda i, l: f"{(titles.get(str(i)) or {}).get('title') or i}（{i}，{word[l['kind']]}{'：' + l['via'] if l.get('via') else ''}）"
        return {k: v for k, v in (('before', [show(l['from'], l) for l in found['links'] if l['to'] == event]), ('after', [show(l['to'], l) for l in found['links'] if l['from'] == event])) if v}

    def find(self, mod, text='', where='all', kind=None, person=None, event_type=None, limit=30, offset=0):
        """Search names, dialogue, options and records in this mod, the original game or both."""
        import bench_api
        import mod_texts
        project, doc = self._load(mod)
        pid, wanted, out = project['id'], str(text or '').strip().lower(), []
        who = self._speaker(doc, person) if person not in (None, '') else None
        code = None if event_type in (None, '') else int(event_type) if is_number(event_type) else WHEN[self._kind(event_type)][0]
        native, mine = self.store.catalog_rows('EvtCfg'), self.store.editing_rows(self.store.project(pid), 'EvtCfg')
        name, _ = self.names(pid, doc)
        by_others = event_callers.told(self.store, self.store.project(pid), server, mine)

        def event(k, row, source, lines=()):
            return {'table': 'EvtCfg', 'id': int(k), 'name': row.get('title') or '未命名事件', 'when': kind_text(row), **(by_others.get(str(k), {}) if source == '本模组' else {}), **({'who': name('PersonCfg', row['npc'])} if row.get('npc') and row.get('type') not in NO_PERSON else {}), 'time': span_text(row.get('condition')), 'source': source, **({'lines': lines[:6]} if lines else {}), **({'moreLines': len(lines) - 6} if len(lines) > 6 else {})}
        fits = lambda row: (who is None or row.get('npc') == who) and (code is None or row.get('type') == code or code in (800, 900) and code < int(row.get('type') or 0) < code + 100)
        said, elsewhere = mod_texts.search(self, pid, doc, wanted) if wanted and where != 'original' else ({}, [])  # every line with the word, also those no story leads to any more
        if kind in ('TalkCfg', 'OptionCfg', '对话', '台词', '选项'):
            option = kind in ('OptionCfg', '选项')
            if not wanted and who is not None and not option:  # everything one person says
                for k in sorted(doc['_own'].get('talks', ()), key=int):
                    if speaker_of(doc['talks'].get(k)) == who:
                        said.setdefault(str(next(iter(doc.get('talkOwners', {}).get(k) or []), None) or int(k) // 1000), []).append({'id': int(k), 'speaker': name('PersonCfg', who) if who > 0 else self._person_name(doc, who), 'text': (lambda text: text if len(text) <= 80 else text[:80].rstrip('…') + '…')(doc['talks'][k].get('content') or '')})
            found = [{'table': 'OptionCfg' if option else 'TalkCfg', 'event': (doc['events'].get(k) or {}).get('title') or k, **line} for k, lines in said.items() for line in lines if bool(line.get('option')) == option and (who is None or not option and speaker_of(doc['talks'].get(str(line['id']))) == who)]
            return self._excerpts({'total': len(found), 'offset': offset, 'results': [{k: v for k, v in r.items() if k != 'option'} for r in found[offset:offset + limit]]})
        if kind in (None, 'EvtCfg', '事件'):
            for source, rows in (('本模组', mine), ('原版', native)):
                if where == ('original' if source == '本模组' else 'mod'):
                    continue
                lines = said if source == '本模组' else {}
                for k, row in rows.items():
                    if isinstance(row, dict) and k.isdigit() and fits(row) and (not wanted or wanted in str(row.get('title') or '').lower() or k == wanted or k in lines) and not (source == '原版' and k in mine):
                        out.append(event(k, row, source, lines.get(k, ())))
                out += [{'table': 'TalkCfg', 'event': int(k), 'name': '不属于任何事件的对话', 'source': source, 'lines': found[:6]} for k, found in lines.items() if k not in rows and who is None and code is None]
            if wanted and where != 'mod' and self.store.original_dialogue.available() and who is None and code is None:
                seen = {r['id'] for r in out}
                for k, row in self.store.original_dialogue.search('TalkCfg', wanted, 60).items():
                    owner = str(int(k) // 1000)
                    if owner in native and int(owner) not in seen:
                        seen.add(int(owner))
                        out.append(event(owner, native[owner], '原版', [{'id': int(k), 'text': bench_api._plain(row.get('content'))[:60]}]))
        if wanted and kind not in ('EvtCfg', '事件') and who is None and code is None:
            index = bench_api.index(self.store, pid, server)['records'] if where != 'original' else []
            named = [(t, k, n, '') for t, k, n in index if t != 'EvtCfg' and (kind in (None, t)) and (wanted in str(n).lower() or k == wanted)]
            there, labels = {(t, k) for t, k, *_ in named}, {(t, k): n for t, k, n in index}
            named += [(t, k, labels.get((t, k)) or '', seen) for t, k, path, seen in elsewhere if kind in (None, t) and (t, k) not in there]  # the word stands in another field: a nickname, a description
            out += [{'table': t, 'id': int(k) if str(k).isdigit() else k, 'name': n, 'source': '本模组', **({'text': seen} if seen else {})} for t, k, n, seen in named]
            if where != 'mod':
                usual = ['PersonCfg', 'ItemCfg', 'BookCfg', 'IntentCfg', 'ActionCfg', 'MapCfg', 'PersonStateCfg', 'TraitsCfg', 'PersonAttrCfg', 'BgCfg', 'CGCfg', 'AudioCfg', 'PhoneMsgCfg', 'KZoneContentCfg']
                from gameplay_features import PACKED
                for table in [kind] if kind else [*usual, *[t for t in PACKED if t not in usual and t not in ('EvtCfg', 'TalkCfg', 'OptionCfg')]]:  # cards, levels, jobs, films as well
                    try:
                        out += [{'table': table, 'id': int(k), 'name': bench_api.label(r), 'source': '原版'} for k, r in self.store.catalog_rows(table).items() if isinstance(r, dict) and k.isdigit() and (wanted in bench_api.label(r).lower() or k == wanted)]
                    except server.ApiError:
                        continue
        import studio_lines
        out = [{**r, 'use': use} if r['table'] == 'MinigameCfg' and (use := studio_lines.playable(r['id'])) else r for r in out]
        if wanted:  # what is called exactly so comes before everything that only mentions it
            out.sort(key=lambda r: str(r.get('name') or '').strip('《》').lower() != wanted)
        return self._excerpts({'total': len(out), 'offset': offset, 'results': out[offset:offset + limit]})

    @staticmethod
    def _excerpts(found):
        """What shows only the surroundings of a word does not pass for the whole text: somebody would write it back."""
        part = [r for one in found['results'] for r in (one, *(one.get('lines') or ())) if isinstance(r, dict) and re.search('^…(?!…)|(?<!…)…$', str(r.get('text') or ''))]
        for r in part:
            r['excerpt'] = r.pop('text')
        return {**found, **({'note': 'excerpt 只是含有该词的一段，不是全文。改写之前先用 get_event 或 read_table 读出全文。'} if part else {})}

    def batch_edit(self, mod, replace=None, shift_years=None, keep=(), storyline=None, events=None, texts=True, apply=False, swap=None, records=None, since=None, amounts=None):
        """One change in many places: words, a person, a place or a piece of music in the stead of another, what the events give, or a storyline some years later. Shown first, written when it is asked for again."""
        import mod_texts
        import studio_batch
        tune = [k for k in swap if k in studio_batch.PIECE] if isinstance(swap, dict) else []
        if amounts is not None or tune:
            if records is not None or since is not None or [replace, shift_years].count(None) < 2 or amounts is not None and swap is not None or tune and len(swap) > 1:
                raise AgentError(('amounts（调整数值）' if amounts is not None else 'swap 的 music（换曲）') + '单独写一次，范围只写 storyline 或 events。')
            return studio_batch.amounts(self, mod, amounts, storyline, events, apply) if amounts is not None else studio_batch.music(self, mod, swap[tune[0]], storyline, events, apply)
        if (replace is None and swap is None) == (shift_years is None):
            raise AgentError('请写 replace（替换文字）、swap（换人物、地点、背景等）或 shift_years（整体推迟的年数）。前两种可以同时写，shift_years 单独写。')
        if shift_years is None:
            return mod_texts.replace(self, mod, replace, keep, storyline, events, apply, swap, records, since)
        if records is not None or since is not None:
            raise AgentError('shift_years 的范围只写 storyline 或 events，只等这些事件的短信与动态自动一起移动。')
        return mod_texts.shift(self, mod, shift_years, keep, storyline, events, texts, apply)

    def mods(self):
        return [{'id': r.get('id'), 'name': r.get('name'), 'readOnly': bool(r.get('readOnly')), 'source': r.get('source')} for r in self._projects()]

    def _found(self, pid, doc, names):
        """What the overview page of the editor lists as wrong, with the call that repairs it."""
        import mod_advice
        import mod_check
        labels, issues = {}, self._call(mod_check.run, self.store, pid, server)['issues']
        for table in {i['table'] for i in issues if i.get('table')}:
            try:
                labels[table] = self.store.table_schema(table).get('label') or table
            except server.ApiError:
                labels[table] = table
        return mod_advice.gather(issues, doc, self.store.project(pid).package, names, labels, lambda *at: self._room(doc, *at))

    def _room(self, doc, event, line, who=None):
        """The side of the stage that is free when this line is said."""
        there = self._stage_before(doc, event, line)[0]
        there.update({a[0]: a[3] for a in studio_agent.acts(doc['talks'].get(str(line))) if a[1] in ENTRY and len(a) > 3})
        taken = [side for p, side in there.items() if p != who]
        return AXIS_NAMES[next((side for side in (2, 3, 1) if side not in taken), 3)]

    def overview(self, mod):
        import bench_api
        project, doc = self._load(mod, True)
        pid = project['id']
        index, name = bench_api.index(self.store, pid, server), self.names(pid, doc)[0]
        folders, notes, events = self._side(pid, 'EventFolderCfg'), self._side(pid, 'EventNoteCfg'), {k: r for k, r in self.store.editing_rows(self.store.project(pid), 'EvtCfg').items() if isinstance(r, dict)}
        links, before, back = bench_api.event_links(self.store, pid, server), {}, {v: k for k, v in STATES.items()}
        led = {int(l['to']) for l in links['links'] if l['kind'] == 'next'}
        titled = lambda k: f"{(events.get(k) or self.store.catalog_rows('EvtCfg').get(k) or {}).get('title') or '未命名事件'}（{k}）"
        for l in links['links']:
            if l['kind'] != 'not' and titled(str(l['from'])) not in before.setdefault(str(l['to']), []):
                before[str(l['to'])].append(titled(str(l['from'])))
        room, used, lines = 120, set(), []
        by_others = event_callers.told(self.store, self.store.project(pid), server, events)

        def show(k):
            row, note = events[k], notes.get(k) or {}
            return {'id': int(k), 'title': row.get('title') or '未命名事件', 'when': '由其他剧情引出' if not row.get('type') and int(k) in led else kind_text(row), **by_others.get(str(k), {}), **({'who': name('PersonCfg', row['npc'])} if row.get('npc') and row.get('type') not in NO_PERSON else {}), 'time': '已停用，不会出现' if NEVER in (row.get('condition') or []) else span_text(row.get('condition')) or '不限', 'lines': links['lines'].get(k, 0), **({'after': before[k][:6]} if k in before else {}), **({'state': back.get(note['state'], note['state'])} if note.get('state') else {}), **({'note': note['note'][:80] + ('…' if len(note['note']) > 80 else '')} if note.get('note') else {})}
        for f in sorted(folders.values(), key=lambda f: f.get('order') or 0):
            rows = [str(i) for i in f.get('events') or [] if str(i) in events]
            used |= set(rows)
            shown, room = rows[:max(room, 3)], room - len(rows)
            lines.append({'name': f.get('name'), **({'note': f['note']} if f.get('note') else {}), 'events': [show(k) for k in shown], **({'moreEvents': len(rows) - len(shown)} if len(rows) > len(shown) else {})})
        rest = [k for k in events if k not in used]
        shown, problems = rest[:max(room, 10)], self._found(pid, doc, self.names(pid, doc))
        labels = {t: (self.store.table_schema(t).get('label') or t) for t in index['counts']}
        import studio_outline
        outlines = [studio_outline.brief(k, r, doc) for k, r in studio_outline.rows(self, pid).items()]
        damaged = {'damaged': '以下内容因文件格式错误读不出来，显示不完整：' + ' '.join(doc['unreadableTables'].values()) + ' 先用 json_file 写 repair=true 修复。'} if doc.get('unreadableTables') else {}
        return {'mod': {'id': pid, 'name': project.get('name'), 'readOnly': bool(project.get('readOnly'))}, **damaged, **({'outlines': outlines} if outlines else {}), 'counts': {labels[t]: n for t, n in index['counts'].items()}, 'words': index['words'], 'storylines': lines, 'otherEvents': [show(k) for k in shown], **({'moreEvents': len(rest) - len(shown)} if len(rest) > len(shown) else {}),
                'people': [{'id': int(k), 'name': n, **({'nickname': nick} if (nick := next(iter((doc['persons'].get(k) or {}).get('nicknames') or []), '')) else {}), **({'social': False} if ((doc['persons'].get(k) or {}).get('init') or [0])[0] not in (2, 3, 4) else {})} for t, k, n in index['records'] if t == 'PersonCfg'][:60],
                'problems': [{k: v for k, v in p.items() if k in ('table', 'id', 'file', 'where', 'problem')} for p in problems[:12]], 'problemCount': len(problems), **({'problemNote': '用 check_mod 查看全部问题与修复方法。'} if problems else {}), **({'note': '未列出的事件可用 find 查找。'} if room < len(rest) or room < 0 else {}), **({'unsaved': sorted(self.unsaved)} if self.unsaved else {})}

    def check(self, mod, event=None, offset=0):
        """Everything the editor would complain about, what the game cannot read, and what is likely to be a slip."""
        import mod_advice
        import references
        project, doc = self._load(mod, True)
        pid, name = project['id'], self.names(project['id'], doc)
        out, own = self._found(pid, doc, name), {k: sorted(v) for k, v in doc['_own'].items()}
        damaged = [p for p in out if p.get('file') and '不是有效 JSON' not in p['problem'] and re.search('第 .*行第 .*列|无法读取', p['problem'])]
        if damaged:  # everything else would only be said about what is left
            return {'ok': False, 'problems': damaged, 'total': len(damaged), 'note': '以上文件有格式错误，其中的内容还在，但游戏和工具都读不出来。先用 json_file 写 repair=true 修复，再检查一次。'}
        out += [{'problem': text} for text in doc.get('warnings') or []]
        owner = lambda key, ident: next(iter(doc.get('talkOwners', {}).get(ident) or []), None) or int(ident) // {'talks': 1000, 'options': 100}[key]
        asked = {str(o): k for k in own.get('talks', ()) for o in choices(doc['talks'].get(k))}
        # Rows of conditions and effects the game does not know. What they name and does not exist has been said already.
        for table in sorted({*self.store.cfg_files(self.store.project(pid)), 'TalkCfg.json', 'OptionCfg.json', 'EvtCfg.json'}):
            table, key = table.removesuffix('.json'), STORY.get(table.removesuffix('.json'))
            if not table.endswith('Cfg'):
                continue
            rows = {i: doc[key].get(i) or {} for i in own.get(key, ())} if key else self.store.editing_rows(self.store.project(pid), table)
            fields = {f['name']: f for f in self.store.table_schema(table).get('fields', []) if isinstance(f, dict) and f.get('name')} if rows else {}
            for field, kind in references.commands(fields.values()).items():
                for ident, row in rows.items():
                    given = row.get(field) if isinstance(row, dict) else None
                    for text in logic().problems(kind, given, name[1], name[0]) if given else ():
                        if '引用了不存在的' not in text:
                            out.append({'table': table, 'id': int(ident) if ident.isdigit() else ident, 'where': f'事件“{(doc["events"].get(str(owner(key, ident))) or {}).get("title") or owner(key, ident)}”' if key in ('talks', 'options') else str(row.get('title') or row.get('name') or ''), 'problem': f'“{fields[field].get("label") or field}”中的内容游戏无法识别：{text}', 'fix': mod_advice.where_to(table, int(ident) if ident.isdigit() else ident, asked.get(ident), fields[field].get('label') or field)})
        rows = {k: self._rows(pid, 'PersonCfg').get(k) for k in doc.get('persons', {})}
        hints = [{**{k: v for k, v in h.items() if k != 'text'}, 'where': f'事件“{(doc["events"].get(str(at)) or {}).get("title") or at}”的“{h["text"]}”'} for h in mod_advice.slips(doc, own, name, lambda p: rows.get(str(int(p))) or {}) for at in [owner('talks', str(h['id'])) if h['table'] == 'TalkCfg' else owner('options', str(h['id']))]]
        placed = lambda h: f'事件“{(doc["events"].get(str(h["event"])) or {}).get("title") or h["event"]}”的' if h.get('event') and h['table'] != 'EvtCfg' else ''
        import studio_records
        sheet = studio_records.Sheet(self, project, doc)
        titled = lambda h: name[0](h['table'], h['id']).split('.', 1)[-1] if h['table'] in STORY else str(sheet.called(h['table'], h['id']))
        hints += [{**{k: v for k, v in h.items() if k != 'event'}, 'where': placed(h) + f'“{titled(h)[:30]}”'} for h in mod_advice.contradictions(self, pid, doc, name)]
        if event is not None:  # one story of a big mod
            wanted = self._event_id(doc, event)
            mine = lambda p: p.get('id') == wanted and p.get('table') == 'EvtCfg' or p.get('table') in ('TalkCfg', 'OptionCfg') and owner({'TalkCfg': 'talks', 'OptionCfg': 'options'}[p['table']], str(p['id'])) == wanted or f'（{wanted}）' in p.get('problem', '')
            out, hints = [p for p in out if mine(p)], [h for h in hints if mine(h)]
        seen = list({json.dumps(r, ensure_ascii=False, sort_keys=True): r for r in out}.values())
        part, room = [], 16000  # a list that fills the conversation helps nobody: what is left comes after these are repaired
        for r in seen[offset:]:
            room -= len(json.dumps(r, ensure_ascii=False))
            if part and room < 0:
                break
            part.append(r)
        left = len(seen) - offset - len(part)
        return {'ok': not seen, 'problems': part, 'total': len(seen), **({'note': f'还有 {left} 处未列出：改好以上内容后再次检查，或写 offset={offset + len(part)} 继续查看。'} if left > 0 else {}),
                **({'hints': hints[:30], 'hintNote': '以上 hints 可以运行，但前后不一致，或与原版的常用写法相差较大。请逐条核对是否写错，写错的一并改好。'} if hints else {}),
                'scope': '这里检查能否运行。篇幅、背景、表情、动作与触发是否合乎原版，用 review_event 核对。'}

    def play(self, mod, event_id, picks=None, gender=None):
        """Walk through an event the way the game does and report who stands where, plus everything that looks wrong."""
        import studio_stage
        return studio_stage.play(self, mod, event_id, picks, gender)

    # ── lists to choose from ──
    def persons(self, mod, query=None, limit=100):
        project, doc = self._load(mod)
        rows = sorted(({'id': int(k), 'name': r.get('name') or '', **({'nickname': r['nicknames'][0]} if r.get('nicknames') and r['nicknames'][0] else {}), 'own': self._own(doc, 'persons', k)} for k, r in doc.get('persons', {}).items() if str(k).lstrip('-').isdigit()), key=lambda r: (not r['own'], r['id']))
        rows = [r for r in rows if not query or str(query).casefold() in r['name'].casefold() or str(query).casefold() in r.get('nickname', '').casefold() or str(query) == str(r['id'])]
        for r in rows if query else ():  # two people of one name: the game's own remark says which one it uses
            if sum(q['name'] == r['name'] for q in rows) > 1 and (note := (doc['persons'].get(str(r['id'])) or {}).get('note')):
                r['note'] = note
        if query and len(rows) == 1:  # one person: everything the page of the editor shows
            import studio_people
            rows[0]['detail'] = studio_people.profile(self, project, doc, rows[0]['id'])
        return {'total': len(rows), 'persons': rows[:limit], 'special': {'旁白': NARRATOR, '主角': PROTAGONIST}}

    def assets(self, mod, kind, query=None, person=None, limit=40):
        """Backgrounds, music, sounds, places, CGs or the expressions of a person, with the numbers lines refer to."""
        import asset_labels
        import bench_api
        project, doc = self._load(mod)
        pid, word = project['id'], str(query or '').strip().casefold()
        file = lambda r: str(r.get('url') or '').rsplit('/', 1)[-1]
        if kind == 'expressions':
            if person in (None, ''):
                raise AgentError('查看表情需要 person（人物名称或编号）。')
            import studio_craft
            return {'kind': kind, 'person': (who := self._speaker(doc, person)), **studio_craft.pictures(self, doc, who, word)}
        if kind == 'dialogue_uses':
            return {'kind': kind, 'items': self._uses()}
        if kind == 'files':
            return self._files(pid, word, limit)
        tables = {'backgrounds': ('BgCfg', lambda r: asset_labels.asset_name(r, 'background')), 'music': ('AudioCfg', lambda r: asset_labels.asset_name(r, 'audio')), 'sounds': ('AudioCfg', lambda r: asset_labels.asset_name(r, 'audio')), 'cgs': ('CGCfg', lambda r: asset_labels.asset_name(r, 'cg')), 'maps': ('MapCfg', bench_api.label)}
        table, title = tables[kind]
        rows = [{'id': int(k), 'name': title(r), **({'file': file(r)} if kind != 'maps' else {})} for k, r in self._rows(pid, table).items() if k.isdigit() and (table != 'AudioCfg' or r.get('type', 1) == (1 if kind == 'music' else 2))]
        rows = [r for r in rows if not word or word == str(r['id']) or word in str(r['name']).casefold() or word in r.get('file', '').casefold()]
        rows.sort(key=lambda r: (r['name'] == f"场景 {r['id']}", r['id']))  # named backgrounds first
        for item in rows[:limit] if kind == 'backgrounds' else ():  # an image path lets agents that read images look at the place
            try:
                item['image'] = str(self.store.asset(pid, doc['backgrounds'][str(item['id'])].get('url')))
            except Exception:
                pass
        note = {'backgrounds': '名称为“场景 编号”时，可从 file（拼音文件名，如 tiantai 天台、jiaoshi 教室）判断地点；有 image 时可直接查看图片。', 'cgs': '在对话上写 cg 显示，cg="end" 结束。'}.get(kind)
        if word and not rows:
            every = [{'id': int(k), 'name': title(r)} for k, r in self._rows(pid, table).items() if k.isdigit() and (table != 'AudioCfg' or r.get('type', 1) == (1 if kind == 'music' else 2))]
            close = [] if kind == 'maps' else [r for n in difflib.get_close_matches(word, {str(r['name']).casefold() for r in every}, 8, .4) for r in every if str(r['name']).casefold() == n]
            rows = every if kind == 'maps' else close
            note = f'没有名称含“{query}”的{"地点，以下为地图上的全部地点" if kind == "maps" else "素材" + ("，以下为相近的" if close else "")}。' + ('同一地点有多处背景：背景按场景命名，另用 kind="backgrounds" 查。' if kind == 'maps' else '')
        return {'kind': kind, 'total': len(rows), 'items': rows[:limit], **({'note': note} if note else {})}

    def _files(self, pid, word, limit):
        """The pictures and sounds in the folder of the mod, what shows or plays them, and how a record names them."""
        import mod_check
        import mod_texts
        project, used = self.store.project(pid), {}
        for table, rows in mod_texts.tables(self, pid, self._load(pid)[1], notes=False).items():
            for key, row in rows.items() if table not in ('TalkCfg', 'OptionCfg', 'EvtCfg') else ():
                for value in (v for f in row.values() for v in (f if isinstance(f, list) else [f]) if isinstance(v, str) and v[:4].lower() == 'mods'):
                    used.setdefault(value.replace('\\', '/').split('/', 2)[-1].casefold(), []).append(f'{table} {key}')
        found = [{'file': name, 'url': '\\'.join(['Mods', project.package, *name.split('/')]), **({'usedBy': at[:5]} if (at := used.get(low) or used.get(low.rsplit('.', 1)[0])) else {'unused': True})} for low, name in sorted(mod_check._media(project.path)[1].items()) if word in low]
        found.sort(key=lambda f: 'unused' not in f)
        return {'kind': 'files', 'total': len(found), 'items': found[:limit], 'note': 'unused 为没有被任何内容使用的文件。用 save_records 把 url 填入对应记录即可使用，如 {"BgCfg": {"编号": {"url": …}}}。'}

    def commands(self, mod, kind='condition', query=None, limit=24):
        import studio_records
        exact = studio_records.commands(self, mod, kind, query)  # with the number of what was named already filled in
        found = [*exact, *[t for t in logic().search(kind, query, limit) if not any(t['template'][:2] == e['template'][:2] and len(t['template']) == len(e['template']) for e in exact)]][:limit]
        time = kind == 'condition' and re.search('年级|[初高][一二三]|年份|季节|[春夏秋冬]|寒假|暑假|回合|时间|20\\d\\d', str(query or ''))
        chosen = '只为记住玩家选了哪一项时不必新建开关：条件直接写 [3, 2, "事件.选项文字"]，未选写 [3, -2, "事件.选项文字"]，同一次新建的事件写 key。' if re.search('开关|变量|标记|记住', str(query or '')) else None
        items, told = found or logic().guess(kind, query, min(limit, 12)), any(p.get('table') in ('EvtCfg', 'OptionCfg', 'TalkCfg') for t in found for p in t.get('params') or [])
        return {'kind': kind, 'items': items, **({'names': '编号处可写名称：事件写标题，选项写“事件.选项文字”，台词写“事件.台词中的一段”。'} if told else {}), **({} if found else {'note': f'没有完全符合“{query}”的写法，以上为相近或常用的写法。'}),
                **({'time': '事件的时间可以直接写在 create_events、update_event 的 time 中，如 {"grade": ["初二", "初三"]}、{"year": 2008, "season": "秋"}，不必写成条件。'} if time else {}), **({'hint': chosen} if chosen else {})}

    def explain(self, mod, kind, rows):
        project, doc = self._load(mod)
        (name, exists), out = self.names(project['id'], doc), []
        for r in rows if any(isinstance(r, list) for r in rows) or rows and isinstance(rows[0], str) else [rows]:
            try:
                r = self._worded(kind, r if isinstance(r, str) else r[0], (name, exists), '') if isinstance(r, str) or isinstance(r, list) and len(r) == 1 and isinstance(r[0], str) else name.seek(kind, r, '') if isinstance(r, list) and any(isinstance(v, (str, dict)) for v in r) else r
                out.append({'row': r, 'say': logic().say(kind, r, name) if isinstance(r, list) else '', 'problems': logic().problems(kind, [r], exists, name)})
            except AgentError as error:  # a name nobody knows
                out.append({'row': r, 'say': '', 'problems': [error.message.lstrip('：')]})
        return {'items': out}

    def switches(self, mod, query=None):
        import bench_api
        import mod_texts
        project, doc = self._load(mod, True)
        rows, notes = bench_api._switch_rows(self.store, self.store.project(project['id']), {}, server), self._side(project['id'], 'SwitchNoteCfg')
        uses, out, places = bench_api.switches(self.store, project['id'], server)['uses'], [], mod_texts.Places(self, project['id'], doc)
        hit = [(k, r) for k, r in rows.items() if not query or str(query) in str(r.get('name')) or str(query) == k]
        most, how = 6 if len(hit) > 3 else 400, {'on': '开启', 'off': '关闭', 'is': '要求已开启', 'not': '要求未开启'}

        def place(u):
            text = str(u['label'] or '')
            return f'{how[u["how"]]}：{places.say(u["table"], u["id"])}' + (f'“{text[:20]}{"…" if len(text) > 20 else ""}”' if text else '') + ('' if u['own'] else '，原版')
        mine = {k for k, _ in hit if k in notes or k in self.store.editing_rows(self.store.project(project['id']), 'ToggleCfg') or any(u['own'] for u in uses.get(k) or ())}
        if not query and mine and len(mine) < len(hit):  # the original's own are only named: whoever wants to know more asks for one of them
            brief = [{'id': int(k), 'name': r.get('name')} for k, r in hit if k not in mine]
            hit = [(k, r) for k, r in hit if k in mine]
        else:
            brief = []
        for k, r in hit:
            found = list(dict.fromkeys(map(place, uses.get(k) or ())))
            out.append({'id': int(k), 'name': r.get('name'), **({'note': notes[k]['note']} if (notes.get(k) or {}).get('note') else {}), 'uses': len(found), 'places': found[:most], **({'morePlaces': f'另有 {len(found) - most} 处未列出，写 query="{k}" 查看全部。'} if len(found) > most else {})})
        return {'switches': out[:120], **({'note': f'共 {len(out)} 个开关，只列出前 120 个，用 query 缩小范围。'} if len(out) > 120 else {}), **({'original': brief[:80], 'originalNote': '原版开关只列名称，写 query 查看开启与判断的位置。'} if brief else {}), 'write': '效果：开启 [100, 10, 编号]，关闭 [100, -10, 编号]。条件：已开启 [100, 10, 编号]，未开启 [100, -10, 编号]。', 'remove': '去掉开关：delete_records 写 remove={"ToggleCfg": [编号]} 与 switch_as="开启" 或 "关闭"，各处一次改好。'}

    def new_switch(self, mod, name, switch=None, note=None):
        """A switch with a name of the author's, or another name for one that is there."""
        import bench_api
        project = self._writable(mod)[0]
        pid, name = project['id'], str(name).strip()
        known = bench_api._switch_rows(self.store, self.store.project(pid), {}, server)
        if switch not in (None, ''):
            hits = [str(int(switch))] if is_number(switch) else [k for k, r in known.items() if r.get('name') == str(switch).strip()]
            if len(hits) != 1 or hits[0] not in known:
                raise AgentError(f'找不到开关“{switch}”。用 list_switches 查看。')
            ident, was = int(hits[0]), known[hits[0]].get('name')
            done = self._save_tables(pid, {'SwitchNoteCfg': {'set': {hits[0]: {**(self._side(pid, 'SwitchNoteCfg').get(hits[0]) or {}), 'id': ident, 'name': name, **({'note': str(note)} if note is not None else {})}}, 'remove': []}}, {'id': ident, 'name': name, 'was': was})
            return {k: v for k, v in done.items() if k != 'saved'}
        twin = next((k for k in self._side(pid, 'SwitchNoteCfg') if known.get(k, {}).get('name') == name), None)
        made = {'id': int(twin)} if twin else self._call(lambda p: bench_api.new_record(self.store, p, server), {'projectId': pid, 'revision': self.store.revision(self.store.project(pid)), 'table': 'ToggleCfg', 'name': name})
        if note and not twin:
            self._save_tables(pid, {'SwitchNoteCfg': {'set': {str(made['id']): {'id': made['id'], 'name': name, 'note': str(note)}}, 'remove': []}}, {})
        return {'id': made['id'], 'name': name, **({'note': '同名开关已存在，没有新建。'} if twin else {}), 'write': f'效果：开启 [100, 10, {made["id"]}]，关闭 [100, -10, {made["id"]}]。条件：已开启 [100, 10, {made["id"]}]，未开启 [100, -10, {made["id"]}]。'}

    # ── records of any table ──
    def _known_table(self, table):
        from gameplay_features import PACKED
        known = {**PACKED, **(self.store.catalog().get('schemas') or {})}
        if table in SIDE or table in known or self.store.catalog_rows(table):
            return table
        text, labels = str(table).strip(), {k: str(v.get('label') or '') for k, v in known.items() if isinstance(v, dict)}
        text = {'人物': 'PersonCfg', '台词': 'TalkCfg', '背景': 'BgCfg', '音乐': 'AudioCfg', '动态': 'KZoneContentCfg', '评论': 'KZoneCommentCfg'}.get(text, text)
        hits = [k for k in known if k.casefold() in (text.casefold(), text.casefold() + 'cfg')] or [k for k, v in labels.items() if v == text] or [k for k, v in labels.items() if text and text in v]
        if len(hits) == 1:
            return hits[0]
        raise AgentError(f'没有名为 {table} 的配置表。' + (f'是否为：{SEVERAL(f"{k}（{labels.get(k)}）" for k in hits[:6])}？' if hits else near(table, known, 3, .5) or '用 describe_table 查看全部。'))

    def _story_table(self, table, instead):
        found = self._known_table(table)
        if found in STORY:
            raise AgentError(f'{found} 请用剧情工具修改：{instead}。其他工具没有的字段用 json_file 的 set 修改。')
        return found

    def describe_table(self, mod, name=None):
        """Without a name: the tables the game reads. With one: what every field means and which table its numbers refer to."""
        if not name:
            from gameplay_features import PACKED
            schemas = {**PACKED, **(self.store.catalog().get('schemas') or {})}
            rows = [{'name': k, 'label': v.get('label'), 'category': v.get('category')} for k, v in schemas.items() if isinstance(v, dict)]
            return {'tables': sorted(rows, key=lambda r: (str(r['category'] or ''), r['name'])), 'note': '对话、选项、事件请用剧情工具；其他表用 read_table 读取、save_records 修改。'}
        import studio_records
        return studio_records.describe(self, mod, name)

    def table(self, mod, name, wanted=None, query=None, own_only=True, limit=50):
        import studio_records
        return studio_records.read(self, mod, name, wanted, query, own_only, limit)

    def usages(self, mod, table, ident):
        import bench_api
        project, doc = self._load(mod)
        pid, table = project['id'], self._known_table(table)
        if not is_number(ident):  # a name finds its number; without that the answer would be “nowhere”
            ident = self._event_id(doc, ident) if table == 'EvtCfg' else self._speaker(doc, ident) if table == 'PersonCfg' else self._named(pid, table, ident, '记录')
        elif table not in STORY and str(int(ident)) not in self._rows(pid, table):
            raise AgentError(f'{table} 中没有编号 {ident}。可用 find 查找。')
        import mod_texts
        found = self._call(bench_api.usages, self.store, pid, table, str(int(ident)), server)['usages']
        mine, kind = {}, next((k for k, (t, _) in mod_texts.SWAPS.items() if t == table), None)
        own = lambda u: u.get('table') and str(u['id']) in mine.setdefault(u['table'], self.store.editing_rows(self.store.project(pid), u['table']))
        ours = [u for u in found if own(u)]
        found = [*ours, *[{**u, 'source': '原版'} for u in found if u not in ours]]
        return {'table': table, 'id': int(ident), 'name': self.names(pid, doc)[0](table, int(ident)), 'total': len(found), **({'own': len(ours)} if len(ours) < len(found) else {}), 'usages': found[:120], **({'swap': f'全部改用另一个时：batch_edit 的 swap 写 {{"{kind}": {{"{int(ident)}": 换成的编号或名称}}}}，可用 storyline、events、records 限定范围。'} if kind and len(ours) > 2 else {}), **({'note': f'只列出前 120 处，另有 {len(found) - 120} 处{"以上" if len(found) >= 600 else ""}。处理后再查一次可看到其余位置。'} if len(found) > 120 else {} if found else {'note': '没有任何地方引用它。'})}

    def save_records(self, mod, records):
        """Rows of several tables in one save. New rows are written as "new:key" and may be referred to by that key."""
        import studio_records
        return studio_records.save(self, mod, records)

    @staticmethod
    def _fits(table, field, value, like, spec):
        kind, plain = str(spec.get('type') or '').lower(), lambda v: 'list' if isinstance(v, list) else 'text' if isinstance(v, str) else 'number' if isinstance(v, (int, float)) and not isinstance(v, bool) else 'other'
        wanted = 'list' if kind.startswith('list') else 'text' if kind == 'string' else 'number' if kind in ('int', 'float', 'double', 'long') else plain(like) if like is not None else None
        if value is not None and wanted in ('list', 'text', 'number') and plain(value) != wanted:
            raise AgentError(f'{table}.{field} 的类型不对，应为{ {"list": "数组", "text": "文字", "number": "数字"}[wanted] }' + (f'，例如 {json.dumps(like, ensure_ascii=False)[:120]}' if like not in (None, '', []) else '') + '。')

    def delete_records(self, mod, remove, switch_as=None):
        """Records of the mod. A switch the story still asks for is not simply gone: every place goes on as if it were always on, or always off."""
        import studio_records
        import studio_switch
        wanted = {t: listed(v) for t, v in remove.items() if self._known_table(t) == 'ToggleCfg'} if isinstance(remove, dict) else {}
        values = [v for found in wanted.values() for v in found]
        project = self._writable(mod)[0]
        try:
            found = studio_switch.find(self, project, values) if values else {}
        except AgentError:
            if switch_as not in NOTHING:
                raise
            found = {}
        used = studio_switch.places(self, project, found) if found else []
        if switch_as not in NOTHING and not found:
            raise AgentError('switch_as 用于删除开关，请在 remove 中写 {"ToggleCfg": [开关的名称或编号]}。')
        if used and switch_as in NOTHING:
            name = SEVERAL(f'“{n}”' for n in found.values())
            raise AgentError(f'{name}仍在 {len(used)} 处使用，没有删除：{"；".join(used[:30])}。写 switch_as="开启" 时，各处按一直开启改好；写 switch_as="关闭" 时，按一直关闭改好。不会再出现的对话、选项、事件、动态与短信随之删除，先取得用户同意。', code='still_used')
        if found and switch_as not in NOTHING:
            if len(remove) > len(wanted):
                raise AgentError('写 switch_as 时只删除开关，其他配置另行删除。')
            return studio_switch.settle(self, mod, values, switch_as)
        return studio_records.remove(self, mod, remove)

    # ── pictures and sounds ──
    def import_assets(self, mod, items):
        """Files on this computer into the mod, each to where it belongs. One bad file does not stop the others."""
        if not items:
            raise AgentError('items 至少需要一个文件。')
        project, doc = self._writable(mod)
        out = []
        for item in items:
            try:
                out.append({'file': Path(str(item.get('file'))).name, **self._import(project['id'], doc, item)})
            except (AgentError, server.ApiError, OSError, ValueError) as error:
                wording.keep(error, '导入素材')
                out.append({'file': str(item.get('file')), 'error': wording.told(error, '文件未能导入。详细原因已写入错误日志。')})
        return {'items': out}

    def _import(self, pid, doc, item):
        import base64
        import art_kit
        path, kind = Path(str(item.get('file') or '')).expanduser(), str(item.get('as') or 'picture')
        if not path.is_file():
            raise AgentError(f'找不到文件：{path}')
        if kind == 'video':
            raise AgentError('视频请在“素材 › 视频”页导入。')
        name, call = str(item.get('name') or path.stem)[:60], lambda fn, **more: self._call(fn, {'projectId': pid, 'revision': self.store.revision(self.store.project(pid)), 'data': base64.b64encode(raw).decode(), **more})
        raw, into = path.read_bytes(), item.get('into') if kind != 'portrait' else None
        spot = self._spot(pid, doc, into) if into else None  # looked up before anything is copied into the mod
        if kind == 'icon' and spot and spot.table == 'BookCfg':  # a cover is a whole picture, not a figure cut out of one
            kind = 'picture'

        def placed(got, value):
            if spot:
                self._save_tables(pid, spot(value), {})
                got.update(into=spot.said, **({'replaced': spot.was} if spot.was not in (None, '', 0, []) else {}), **({'also': spot.also} if spot.also else {}))
            return got
        if kind in ('music', 'sound', 'ambient'):
            got = call(self.store.audio_import, fileName=path.name, name=name, type=1 if kind == 'music' else 2)
            return placed({'as': kind, 'id': got.get('id'), 'name': name, 'reused': bool(got.get('reused'))}, got.get('id'))
        try:
            raw = art_kit.icon_file(raw, kind) if kind in ('icon', 'action_icon') else art_kit.fitted(raw, (2560, 1440) if kind in ('background', 'cg') else None, kind == 'portrait' if item.get('cut_out') is None else item['cut_out'])
        except ValueError as error:
            wording.keep(error, '导入素材')
            raise AgentError(wording.told(error, '图片未能处理。详细原因已写入错误日志。')) from error
        size = lambda got: {'url': got['url'], 'size': [got['width'], got['height']]}
        if kind in ('background', 'cg'):
            got = call(self.store.import_image, kind=kind, name=name)
            ident = got.get('id') or got.get('bgId') or got.get('cgId') or got.get('recordId')
            return placed({'as': kind, 'id': ident, 'name': name, **size(got)}, ident)
        if kind == 'portrait':
            person = self._speaker(doc, item['person']) if item.get('person') not in (None, '') else None
            face, has = item.get('expression'), {} if person is None else self._faces(doc, person)[0]
            slot = 0 if face in (None, '') else number(face, '表情编号', 0, 99) if is_number(face) else next((n for n, v in has.items() if v == face), FACES.index(face) if face in FACES else None)
            if slot is None:  # an expression with a name of its own
                slot = next(n for n in range(len(FACES), 100) if n not in has)
            outfit, got = self._outfit(pid, person, item['outfit']) if person and item.get('outfit') not in (None, '') else 0, {}
            grades = {'小学': [1], '中学': [2]}.get(item.get('stage'), [1, 2])
            row = {} if person is None else self._rows(pid, 'PersonCfg').get(str(person)) or {}
            moving = [g for g in grades if row.get('l2d' if g == 1 else 'l2d2')]
            if moving and (slot or outfit):  # the game shows either the model or pictures: one more picture would take the model and every face it has
                raise AgentError(f'“{self._person_name(doc, person)}”使用动态立绘，游戏无法为其追加表情或服装图片，没有导入。编辑器内的助手可用 prepare_portrait 制作同名的静态人物；整个人物改用静态立绘时，先导入 expression=0 的默认立绘。')
            for grade in grades:
                got = call(self.store.import_image, kind='portrait', name=str(face) if slot and not is_number(face) else FACES[slot] if slot and slot < len(FACES) else name, personId=person, faceId=slot, cloth=outfit, grade=grade, gender={'男': 1, '女': 2}.get(item.get('gender'), 2))
                person = int(got.get('personId') or person)
            doc.pop('_faces', None)
            return {'as': kind, 'person': person, 'expression': slot, 'outfit': outfit, **size(got), **({'note': '该人物原为动态立绘，现已改用这张静态立绘，原有的动作与表情不再显示。请告知作者。'} if moving else {})}
        got = {'as': kind, **size(call(self.store.import_field_image))}
        if kind == 'avatar':
            got['avatarId'] = int(self.store.record_ids.allocate('KZoneAvatarCfg', self._rows(pid, 'KZoneAvatarCfg')))
            tables = {'KZoneAvatarCfg': {'set': {str(got['avatarId']): {'id': got['avatarId'], 'type': 0, 'state': 0, 'name': name, 'icon': got['url']}}, 'remove': []}}
            if item.get('person') not in (None, ''):  # the picture of this person everywhere on the telephone
                who = str(self._speaker(doc, item['person']))
                for table, field in (('PersonCfg', 'kzoneHeadId'), ('KZoneProfileCfg', 'icon')):
                    if who in self._rows(pid, table):
                        tables[table] = {'set': {who: {**clone(self._rows(pid, table)[who]), field: got['avatarId']}}, 'remove': []}
                got['person'] = self._person_name(doc, int(who))
            self._save_tables(pid, tables, {})
            return placed(got, got['avatarId'])
        return placed(got, got['url'])

    def _spot(self, pid, doc, into):
        """Where in a record a picture or a sound belongs, e.g. field "url.0". Checked before the file is copied into the mod."""
        import studio_records
        if not isinstance(into, dict) or not into.get('table') or into.get('id') in (None, ''):
            raise AgentError('into 应为 {"table", "id", "field"}，例如 {"table": "ItemCfg", "id": 物品编号或名称, "field": "icon"}。')
        table, steps, sheet = self._known_table(str(into['table'])), str(into.get('field') or '').split('.'), studio_records.Sheet(self, {'id': pid}, doc)
        rows, known = sheet.rows(table), sheet.schema(table)
        ident = str(int(into['id'])) if is_number(into['id']) else str(sheet.seek([table], into['id'], 'into 的 id'))
        if table in STORY:
            raise AgentError('对话的背景、CG 与声音请用 edit_line 设置。')
        if ident not in rows:
            raise AgentError(f'into 无效：{table} 中没有编号 {ident}。')
        if steps[0] not in known and steps[0] not in rows[ident]:
            raise AgentError(f'into 无效：{table} 没有字段 {steps[0] or "（未填写 field）"}。' + near(steps[0], known, 3, .3))

        def put(value):
            row = clone(self._rows(pid, table)[ident])
            spot = row
            for step in steps[:-1]:
                spot = spot[int(step)] if isinstance(spot, list) else spot.setdefault(step, {})
            last = steps[-1]
            if isinstance(spot, list):
                spot += [''] * (int(last) + 1 - len(spot))
                put.was, spot[int(last)] = spot[int(last)], value
            elif isinstance(spot.get(last), list):
                put.was, spot[last] = next(iter(spot[last]), None), [value, *spot[last][1:]]
            else:
                put.was, spot[last] = spot.get(last), [value] if str((known.get(last) or {}).get('type') or '').startswith('list') else value
            tables = {table: {'set': {ident: row}, 'remove': []}}
            made = self.store.editing_rows(self.store.project(pid), 'DIYCfg').get(ident) if (table, last) == ('ItemCfg', 'icon') else None
            if made and made.get('icon') in (None, '', put.was):  # the thing and the craft it is made by show the same picture
                tables['DIYCfg'], put.also = {'set': {ident: {**clone(made), 'icon': value}}, 'remove': []}, '手工作品的图片已一并设置。'
            return tables
        put.table, put.was, put.also = table, None, None
        put.said = f'{sheet.titled(table)}“{sheet.called(table, ident, rows[ident])[:24]}”的{(known.get(steps[0]) or {}).get("label") or steps[0]}'
        return put

    # ── people ──
    PERSON = {'id': 0, 'note': '', 'name': '新人物', 'nicknames': ['', ''], 'init': [0], 'birthday': [1995, 9, 1], 'gender': 2, 'introduction': '', 'telephone': '', 'clickAudio': 0, 'kzoneHeadId': 0, 'url': [], 'urlParm': [], 'bubbleParm': [], 'url2': [], 'urlParm2': [], 'bubbleParm2': [], 'l2d': [], 'l2dParm': [], 'l2d2': [], 'l2dParm2': []}
    GROWTH = {'attr': [15, 15, 15], 'grow': [[2 + i, 2 + i, 1 + round(i / 2)] for i in range(12)], 'personalitys': [10, 0, 10, 0, 10, 0, 0, 10], 'speciality': 0, 'trait': 0, 'minigame': 0, 'state': [], 'focusAttrId': 1, 'order': 0, 'className': [-1, -1, -1, -1], 'studyRank': [3, 15, 25], 'ItemPref': [[i + 1, 0] for i in range(11)], 'examRank': [], 'items': []}
    def save_person(self, mod, person=None, **given):
        """A character with everything the person page holds, in one call. What is not mentioned stays."""
        import studio_people
        return studio_people.person(self, mod, person, **given)

    # ── phone ──
    def save_messages(self, mod, sender=None, messages=None, condition=None, root=None, add=None):
        import studio_people
        return studio_people.messages(self, mod, sender, messages, condition, root, add)

    def save_post(self, mod, by=None, text=None, post=None, **given):
        import studio_people
        return studio_people.post(self, mod, by, text, post, **given)

    # ── order in the workshop ──
    def order_events(self, mod, events, fit=False):
        """One after the other: each event waits for the one before it, and no longer for others of this list. School years and 好感
        come along when that is wanted (fit) or written beside an event; the storyline lists them in the same order."""
        import studio_plot
        draft = self._draft(mod)
        self._readable(draft.doc, 'events')
        doc, given = draft.doc, {}
        chain = []
        for e in listed(events):
            if isinstance(e, dict):
                wrong = sorted(set(e) - {'event', 'id', 'title', 'time', 'favor'})
                if wrong:
                    raise AgentError(f'events 中的对象只能写 event、time、favor，没有“{SEVERAL(wrong)}”。其他设置用 update_event。')
                ident = self._event_id(doc, e.get('event') or e.get('id') or e.get('title'))
                given[ident] = {k: e[k] for k in ('time', 'favor') if k in e}
            else:
                ident = self._event_id(doc, e)
            chain.append(ident)
        if len(chain) < 2 or len(set(chain)) != len(chain):
            twice = next((e for e in chain if chain.count(e) > 1), None)
            raise AgentError('events 按先后写至少两个不同的事件。' + (f'“{(doc["events"].get(str(twice)) or {}).get("title") or twice}”写了两次。' if twice else ''))
        alien = [e for e in chain if str(e) not in doc['events'] or not self._own(doc, 'events', e)]
        if alien:
            raise AgentError(f'{SEVERAL(map(str, alien))} 是原版事件。请先用 adopt_original 放进模组，或只排列本模组的事件。')
        names, inside, notes, replaced = self.names(draft.id, doc), set(chain), [], []
        whole = not {'talks', 'options'} & set(doc.get('unreadableTables') or ())
        for before, event in zip([None, *chain], chain) if whole else ():  # what is played at once after another one goes with the new order as well
            by = studio_plot.unled(self, draft, event, inside - {before})
            if by and not int(doc['events'][str(event)].get('type') or 0) and not studio_plot.led(doc, event):
                notes.append(Fault(f'“{doc["events"][str(event)].get("title")}”原来由“{doc["events"][str(by[0])].get("title")}”结束后接着播放，与新的先后不符，已去掉；现在会在新回合开始时自动播放。请用 update_event 写 when，或对它前一个事件写 then。'))
        title, known = (lambda e: doc['events'][str(e)].get('title')), lambda v, label: self._event_id(doc, v, label + ' 指向的事件')
        for before, event in zip([None, *chain], chain):
            row = draft.row('events', event)
            had = row.get('condition') or []
            rows = [c for c in had if c != ALWAYS and not (studio_plot.asked(c) and studio_plot.asked(c)[0] == 1 and inside & set(studio_plot.asked(c)[2]))]
            wider = [c for c in had if c not in rows and studio_plot.asked(c) and set(studio_plot.asked(c)[2]) - inside]
            if wider:
                replaced.append(f'“{title(event)}”原来的条件{"、".join(self._saying(draft, wider))}')
            row['condition'] = [*rows, *([[3, 1, before]] if before else [])]
            if given.get(event):
                notes += self._settle(draft, event, given[event], names, known, {})[1]
            code = int(row.get('type') or 0)
            if code in NEEDS_CONDITION and not [c for c in row['condition'] if c != ALWAYS]:
                row['condition'] = [list(ALWAYS)]
                notes.append(Fault(f'“{title(event)}”没有其他触发条件，已设为随时可触发，请用 update_event 补上 time。'))
            row['condition'] = self._own_terms(code, row.get('npc'), row['condition'])
        now, kinds = [clone(doc['events'][str(e)]['condition']) for e in chain], [int(doc['events'][str(e)].get('type') or 0) for e in chain]
        fitted, stuck = studio_plot.fitted(now, kinds)
        changes = studio_plot.differences(now, fitted, [title(e) for e in chain], names[0])
        if fit is True:
            for event, condition in zip(chain, fitted):
                draft.row('events', event)['condition'] = condition
            if stuck is not None:
                notes.append(Fault(f'“{title(chain[stuck])}”（{span_text(fitted[stuck])}）仍排不进这个先后：它前面的事件在此之前放不下。它的日期由作者写明，没有改动，请确认日期或先后。'))
        if fit is True or not changes:  # else the next call puts years and 好感 in order first
            notes += self._untimely(draft, [e for e, was, is_ in zip(chain, now, fitted) if given.get(e) or fit is True and span_text(was) != span_text(is_)])
        import studio_outline
        folders = self._side(draft.id, 'EventFolderCfg')
        lists = studio_plot.lined_up(folders, chain)
        result = self._save(draft, {'order': [{'id': e, 'title': title(e), 'time': span_text(doc['events'][str(e)]['condition']) or '不限', **({'favor': f} if (f := {names[0]('PersonCfg', c[2]): c[3] for c in doc['events'][str(e)]['condition'] if studio_plot.favor(c)}) else {})} for e in chain],
                                    **({'adjusted': changes} if changes and fit is True else {}), **({'replaced': replaced} if replaced else {}), **({'storylines': [f['name'] for f in lists.values()]} if lists else {})},
                            {'EventFolderCfg': {'set': lists, 'remove': [], 'base': {k: folders[k] for k in lists}}})
        for k, r in studio_outline.rows(self, draft.id).items():
            planned = [studio_outline.written(doc, e) for e in r['events'] if studio_outline.written(doc, e) in chain]
            if len(planned) > 1 and planned != [e for e in chain if e in planned]:
                notes.append(f'与大纲《{r["title"]}》的先后不同。以现在的先后为准时，用 save_outline 写 outline={k}，在 order 中列出各章，并改各章的 after。')
        if changes and fit is not True:
            result['unfit'] = changes
            result['unfitNote'] = '前置已改好，但年级或好感要求与新的先后不一致。以上为理顺后的数值，写明季节、月份的事件不动；同意时加 fit=true 再调用一次，也可在 events 中为单个事件写 {"event", "time", "favor"}。'
        return self._noted(notes, result)

    @staticmethod
    def _added(note, more):
        """A remark with something written behind it."""
        note = str(note or '')
        return note + ('' if not note or note[-1] in '。！？；…\n' else '。') + str(more)

    def organize(self, mod, storylines=None, events=None, order=None):
        """Storylines get the named events added; `only` makes the list complete, `remove` takes the storyline away and leaves
        its events. States and notes change one by one."""
        project, doc = self._writable(mod)
        pid, tables, notes = project['id'], {}, []
        there = self._side(pid, 'EventFolderCfg')
        folders, touched = clone(there), []
        name_of = lambda e: (doc['events'].get(str(e)) or self.store.catalog_rows('EvtCfg').get(str(e)) or {}).get('title') or str(e)

        def existing(name):
            key = next((k for k, f in folders.items() if f.get('name') == name), None)
            if key is None:
                raise AgentError(f'没有名为“{name}”的剧情线。' + (near(name, [f.get('name') for f in folders.values()], 3, .3) or f'现有：{SEVERAL(str(f.get("name")) for f in folders.values()) or "无"}。'))
            return key
        for line in storylines or []:
            line = {'name': line} if isinstance(line, str) else line
            if not isinstance(line, dict) or not str(line.get('name') or '').strip():
                raise AgentError('storylines 每项应为 {"name": 剧情线名称, "events": [事件]}。')
            wrong = sorted(set(line) - {'name', 'events', 'only', 'note', 'add_note', 'rename', 'color', 'remove'})
            if wrong:
                raise AgentError(f'剧情线没有“{SEVERAL(wrong)}”这一项。可用：name、events、only（只保留这些事件）、rename、note（替换备注）、add_note（补写在原备注后）、color、remove（删除剧情线，其中的事件保留）。')
            name = str(line['name']).strip().strip('《》')
            if line.get('remove'):
                key = existing(name)
                loose = [e for e in ids(folders[key].get('events')) if str(e) in doc['events'] and not any(e in ids(f.get('events')) for k, f in folders.items() if k != key)]
                del folders[key]
                notes += [f'剧情线“{name}”已删除，其中的' + '、'.join(f'“{name_of(e)}”' for e in loose[:8]) + ('等' if len(loose) > 8 else '') + '现在不属于任何剧情线。'] if loose else []
                notes += [f'剧情线“{name}”的备注一并删除：{there[key]["note"]}'] if (there.get(key) or {}).get('note') else []
                continue
            key = existing(name) if line.get('rename') or not {'events', 'note', 'color'} & set(line) else self._storyline(folders, name)
            f = folders[key]
            touched.append(key)
            if line.get('add_note'):
                line = {**line, 'note': self._added(line['note'] if 'note' in line else f.get('note'), line['add_note'])}
            elif 'note' in line and f.get('note') and str(f['note']) not in str(line['note'] or ''):
                notes.append(f'剧情线“{name}”原来的备注已被替换：{str(f["note"])[:200]}')
            if 'events' in line:
                wanted = list(dict.fromkeys(self._event_id(doc, e) for e in listed(line['events'])))
                for other in folders.values():
                    other['events'] = [e for e in other.get('events') or [] if e not in wanted or other is f]
                had = [e for e in f.get('events') or []]
                turn = iter(wanted)  # events that stand there already change places among themselves, new ones come to the end
                f['events'] = wanted if line.get('only') else [next(turn) if e in wanted else e for e in had] if set(wanted) <= set(had) else [*[e for e in had if e not in wanted], *wanted]
                out = [e for e in had if e not in f['events'] and str(e) in doc['events']]
                notes += ['、'.join(f'“{name_of(e)}”' for e in out) + f'已移出“{name}”，现在不属于任何剧情线。'] if out else []
            f.update({a: line[a] for a in ('note', 'color') if a in line})
            if line.get('rename'):
                new = str(line['rename']).strip().strip('《》')
                same = next((k for k, o in folders.items() if o.get('name') == new and k != key), None)
                if same:  # two storylines of one name are one
                    folders[same]['events'] = [*ids(folders[same].get('events')), *[e for e in ids(f.get('events')) if e not in ids(folders[same].get('events'))]]
                    folders[same]['note'] = '\n'.join(dict.fromkeys(filter(None, (folders[same].get('note'), f.get('note')))))
                    del folders[key]
                    touched.append(same)
                    notes.append(f'已有名为“{new}”的剧情线，“{name}”的事件已并入其中。')
                else:
                    f['name'] = new
        if order is not None:
            first = [existing(str(n).strip().strip('《》')) for n in listed(order)]
            for n, key in enumerate([*dict.fromkeys(first), *sorted((k for k in folders if k not in first), key=lambda k: folders[k].get('order') or 0)], 1):
                folders[key]['order'] = n
        changed = {k: f for k, f in folders.items() if f != there.get(k)}
        if changed or len(folders) < len({**there, **folders}):
            tables['EventFolderCfg'] = {'set': changed, 'remove': [k for k in there if k not in folders], 'base': {k: there[k] for k in changed if k in there}}
        marked = []
        if events:
            now, remarks = self._side(pid, 'EventNoteCfg'), {}
            for key, given in events.items():
                given = {'state': given} if isinstance(given, str) else given
                if not isinstance(given, dict) or set(given) - {'state', 'note', 'add_note'}:
                    raise AgentError('events 应为 {事件: {"state", "note", "add_note"}}。note 替换备注，add_note 在原备注后补写。')
                ident = self._event_id(doc, key)
                old = remarks.get(str(ident)) or now.get(str(ident)) or {}
                note = str(given['note'] or '') if 'note' in given else old.get('note') or ''
                if given.get('add_note'):
                    note = self._added(note, given['add_note'])
                remarks[str(ident)] = {**old, 'id': ident, **({'state': self._state(given['state'])} if 'state' in given else {}), **({'note': note} if {'note', 'add_note'} & set(given) else {})}
                back = {v: k for k, v in STATES.items()}
                marked.append({'event': name_of(ident), 'state': back.get(remarks[str(ident)].get('state'), '无'), **({'note': remarks[str(ident)]['note']} if remarks[str(ident)].get('note') else {})})
                if 'note' in given and old.get('note') and old['note'] not in note:
                    notes.append(f'“{name_of(ident)}”原来的备注已被替换：{old["note"][:200]}')
            tables['EventNoteCfg'] = {'set': remarks, 'remove': [], 'base': {k: now[k] for k in remarks if k in now}}
        if not tables:
            if storylines or events or order is not None:
                return {'saved': True, 'note': '内容与原来相同，没有需要保存的修改。'}
            raise AgentError('请写明 storylines、events 或 order。')
        listing = sorted(folders.items(), key=lambda x: x[1].get('order') or 0)
        seen = [{'name': f['name'], **({'note': f['note']} if f.get('note') and f.get('note') != (there.get(k) or {}).get('note') else {}), 'events': [name_of(e) for e in ids(f.get('events')) if str(e) in doc['events']]} for k, f in listing if k in touched or k in changed and order is None]
        answer = {**({'storylines': seen} if seen else {}), **({'order': [f['name'] for _, f in listing]} if order is not None or len(folders) != len(there) else {}), **({'marked': marked} if marked else {})}
        return self._noted(notes, self._save_tables(pid, tables, answer))

    # ── dialogues outside events (gifts, idle chats, minigame openings, CG memories…) ──
    def external_dialogues(self, mod):
        import studio_outside
        return studio_outside.listing(self, mod)

    def _uses(self):
        import studio_outside
        return studio_outside.uses()

    def create_external_dialogue(self, mod, name, lines, uses=None):
        """Lines that belong to no event, together with the places where the game plays them."""
        import studio_outside
        return studio_outside.create(self, mod, name, lines, uses)

    # ── whole mods ──
    def create_mod(self, name, copy_from=None):
        """A new empty local mod, or a local copy of an existing one (subscribed mods included)."""
        made = self._call(self.store.duplicate, self._project(copy_from)['id'], str(name).strip()) if copy_from else self._call(self.store.create, str(name).strip())
        return {'created': True, 'mod': {'id': made.get('id'), 'name': made.get('name')}}

    def backup(self, mod):
        result = self._call(self.store.backups.create, {'projectId': self._project(mod)['id'], 'kind': 'manual', 'requestId': uuid.uuid4().hex})
        return {'backup': result.get('path'), 'createdAt': result.get('createdAt')}

    def _mend(self, pid):
        """Commas that are missing and paths that still name an old package, everywhere at once and with a backup."""
        import config_doctor
        found = self._call(config_doctor.check, self.store, {'projectId': pid}, server)
        done = self._call(config_doctor.repair, self.store, {'projectId': pid, 'revision': found['revision'], 'scanToken': found['scanToken']}, server)
        fixed, left = [{'path': path} for path in done['fixed']], []
        for i in done['issues']:
            source = self._call(self.store.json_source, {'projectId': pid, 'path': i['path']})
            whole, steps = (None, []) if source['analysis'].get('valid') else config_doctor.mend(source['text'], server)
            if whole is not None:
                self._call(self.store.json_save, {'projectId': pid, 'path': i['path'], 'text': whole, 'revision': source['revision'], 'bom': source.get('bom')})
                fixed.append({'path': i['path'], 'steps': steps[:8]})
                continue
            error = next(iter(source['analysis'].get('errors') or []), None)
            at = error['pos'] if error else 0
            left.append({'path': i['path'], 'problem': i['message'], **({'near': source['text'][max(0, at - 90):at] + '【此处】' + source['text'][at:at + 60]} if error else {}), 'fix': '用 json_file 写 path 与 replace={"出错处的原文片段": "改好的片段"} 修改，再检查一次。'})
        return {'repaired': fixed, **({'left': left} if left else {}), 'note': '已修复，原文件已备份。请再用 check_mod 检查。' if fixed else '没有可以自动修复的格式错误。'}

    def _patch_text(self, pid, path, change):
        """One place in the text of a file, given as it stands there."""
        source = self._call(self.store.json_source, {'projectId': pid, 'path': path})
        text = source['text']
        for old, new in change.items() if isinstance(change, dict) else ():
            if text.count(old) != 1:
                raise AgentError(f'replace 的原文片段在文件中出现了 {text.count(old)} 次，应恰好出现一次：{old[:80]}。请写得更长或更准确。')
            text = text.replace(old, str(new))
        if text == source['text']:
            raise AgentError('replace 应为 {"原文片段": "新片段"}。')
        result = self._call(self.store.json_save, {'projectId': pid, 'path': path, 'text': text, 'revision': source['revision'], 'bom': source.get('bom'), 'force': not source['analysis'].get('valid')})
        wrong = result['analysis'].get('errors') or []
        return {'saved': True, 'path': path, 'valid': result['analysis'].get('valid'), **({'problems': [f'第 {e["line"]} 行第 {e["col"]} 列：{e["message"]}' for e in wrong[:3]]} if wrong else {})}

    def _set_fields(self, mod, path, fields):
        """{record: {field: value}}: only these fields change, in any table, story included."""
        if not isinstance(fields, dict) or not fields:
            raise AgentError('set 应为 {编号: {字段: 值}}，例如 {"1640101": {"title": "天台"}}。')
        table = path.rsplit('/', 1)[-1].removesuffix('.json')
        if path != f'Cfgs/zh-cn/{table}.json':
            raise AgentError('set 只用于 Cfgs/zh-cn 下的配置表。其他文件请读出原文，改好后用 text 写回。')
        if table not in STORY:
            return self.save_records(mod, {table: fields})
        draft, key = self._draft(mod), STORY[table]
        schema = {f['name']: f for f in self.store.table_schema(table).get('fields', []) if isinstance(f, dict) and f.get('name')}
        names, written = self.names(draft.id, draft.doc), {}
        for ident, given in fields.items():
            if not isinstance(given, dict) or not given or 'id' in given:
                raise AgentError(f'{table} 的 {ident} 应为 {{字段: 值}}，编号本身不能修改。')
            if str(ident) not in draft.doc[key] or not self._own(draft.doc, key, ident):
                raise AgentError(f'{table} 中没有本模组的记录 {ident}。新建内容请用 create_events、add_lines、set_options；修改原版事件先用 adopt_original。')
            row = draft.doc[key][str(ident)]
            wrong = [f for f in given if f not in schema and f not in row]
            if wrong:
                raise AgentError(f'{table} 没有字段 {SEVERAL(wrong)}。' + near(wrong[0], schema, 3, .3) + f'全部字段：{SEVERAL(schema)}。')
            written[str(ident)] = {}
            for field, value in given.items():
                self._fits(table, field, value, None, schema.get(field) or {})
                editor = (schema.get(field) or {}).get('editorType')
                written[str(ident)][field] = self._checked(editor.lower(), value, names, f'{table} {ident} 的 {field} ') if editor in ('Condition', 'Effect') else value  # names have become numbers there
            draft.row(key, ident).update(clone(written[str(ident)]))
        return self._save(draft, {'path': path, 'changed': written})

    def json_file(self, mod, path=None, text=None, confirm_overwrite=False, start=0, set=None, repair=False, replace=None):
        """Last resort for anything the other tools do not cover: list and read the mod's JSON files, change single fields of
        their records, mend what is written wrongly, or replace a whole file."""
        project = self._project(mod)
        if repair:
            return self._mend(project['id'])
        if not path:
            return self._call(self.store.json_files, project['id'])
        path = str(path).replace('\\', '/')
        table = path.removesuffix('.json')
        path = f'Cfgs/zh-cn/{table}.json' if '/' not in path and table.endswith('Cfg') else path  # a table is known by its name alone
        if set is not None:
            return self._set_fields(mod, path, set)
        if replace is not None:
            return self._patch_text(self._writable(mod)[0]['id'] if self._load(mod, True)[0].get('readOnly') else project['id'], path, replace)
        source = self._call(self.store.json_source, {'projectId': project['id'], 'path': path})
        if text is None:
            whole = source['text']
            return {'path': source['path'], 'text': whole[start:start + TEXT_LIMIT], 'valid': source['analysis'].get('valid'), **({'start': start, 'length': len(whole), 'note': f'文件较长，只返回了从 {start} 起的 {TEXT_LIMIT} 个字符。继续读取请写 start={start + TEXT_LIMIT}；查看部分内容用 read_table 或 get_event 更合适。'} if start or len(whole) > TEXT_LIMIT else {})}
        if confirm_overwrite is not True:
            raise AgentError('写入会整体替换这个文件。确认内容完整无误后，传 confirm_overwrite=true 再执行。', code='confirm_required')
        result = self._call(self.store.json_save, {'projectId': project['id'], 'path': path, 'text': str(text), 'revision': source['revision'], 'bom': source.get('bom')})
        return {'saved': True, 'path': result['path'], 'valid': result['analysis'].get('valid')}
