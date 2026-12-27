"""What AI tools can do to a mod: whole events, people, messages, posts, records and assets in one step, and a rehearsal.

This speaks the way an author thinks, "after that event", "from grade 7 to 9", "her winter clothes", and turns it into
numbers, conditions and rows. A call does what its answer says, or it writes nothing and says what to do instead. What is
unfinished in the content is saved all the same and comes back as `problems` to be put right.
"""
from plain import clone
import difflib
import json
import re
import uuid
from pathlib import Path

import save_all
import server
import studio_agent
from studio_agent import ACTION_NAMES, AXIS_NAMES, CHOICE_LIMITS, ENTRY, EXIT, FACES, NARRATOR, NOTHING, OPTION_KEYS, PROTAGONIST, SEVERAL, SHOW, AgentError, Draft, acts, choices, ids, is_number, near, number, speaker_of
from studio_logic import ALWAYS, KIND, NEEDS_CONDITION, NO_LINES, WHEN, chance, is_time, kind_text, logic, span_text, time_rows, when

SIDE = ('SwitchNoteCfg', 'EventFolderCfg', 'EventNoteCfg', 'StoryOutlineCfg', 'PersonOutfitCfg', 'PersonRomanceCfg')
STATES = {'草稿': 'draft', '编写中': 'doing', '待修改': 'fix', '已完成': 'done'}
COLORS = ['#f0b053', '#5fa9dc', '#ef8fb4', '#8bbf6a', '#9a86d6', '#e8705f', '#57b8ab', '#9aa7b1']
WAITS = {'after': [3, 1], 'not_after': [3, -1], 'after_option': [3, 2]}  # what an event waits for, and the condition that says so
EVENT_KEYS = {'staging', 'key', 'title', 'when', 'who', 'place', 'time', 'after', 'after_option', 'not_after', 'condition', 'chance', 'times', 'lines', 'storyline', 'state', 'note', 'action', 'item', 'state_id', 'target', 'then'}
STORY = {'TalkCfg': 'talks', 'OptionCfg': 'options', 'EvtCfg': 'events'}
NO_PERSON = (62, 60, 30, 131)  # kinds of events whose `npc` is an item, a state, an object or a club
TEXT_LIMIT = 60_000  # characters of a raw file that may go into a conversation at once


LINES_SEEN = (3, -3, 30, -30)  # the conditions [3, …] that ask for a line


def listed(value):
    return value if isinstance(value, list) else [] if value is None else [value]


class Author(studio_agent.Studio):
    # ── conditions and effects ──
    def names(self, pid, doc=None, new=()):
        """(name of a record, does a record exist) for conditions and effects. `new` holds records made in the same call."""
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
            if one == 'ToggleCfg':
                text = bench_api._switch_rows(self.store, project, {}, server).get(str(ident), {}).get('name') or text
            return (text or f'{ident}')[:40]
        # Switches and texts may be plain numbers the game accepts without a row.
        return name, lambda table, ident: find(table, ident)[1] is not None or 'ToggleCfg' in table or 'PersonCfg' in table and ident == 0

    def _checked(self, kind, rows, names, label):
        """Refuse rows the game cannot read, with the nearest correct form; the save itself would accept anything."""
        if rows in (None, []):
            return []
        bad = logic().problems(kind, rows, names[1], names[0])
        if bad:
            raise AgentError(f'{label}有误：' + ' '.join(bad[:4]), code='invalid')
        return clone(rows)

    # ── events ──
    def create_events(self, mod, events, storyline=None, frame=False):
        """Several events at once. They may refer to each other by key before any number exists, and to chapters of an
        outline that have been written before. `frame`: events whose lines somebody will write later."""
        import studio_outline
        events = clone(events)  # what was asked for stays as it is: the call may be made again
        if not events:
            raise AgentError('events 至少需要一个事件。')
        draft = self._draft(mod)
        doc, numbers, keys, option_keys = draft.doc, {}, [], {}
        for n, e in enumerate(events):
            wrong = sorted(set(e) - EVENT_KEYS)
            if wrong:
                raise AgentError(f'第 {n + 1} 个事件有无法识别的内容“{SEVERAL(wrong)}”。' + near(wrong[0], EVENT_KEYS, 1) + f'可用：{SEVERAL(sorted(EVENT_KEYS))}。')
            if not str(e.get('title') or '').strip():
                raise AgentError(f'第 {n + 1} 个事件没有 title（事件名称）。')
            if not frame:
                self._check_lines(e.get('lines'), f'“{e["title"]}”的 lines')
            key = str(e['key']) if e.get('key') not in (None, '') else f'#{n + 1}'
            if key in numbers:
                raise AgentError(f'key“{key}”重复，请为每个事件写不同的代号。')
            keys.append(key)
            numbers[key] = self._new_event_id(draft)
            draft.put('events', numbers[key], {'id': numbers[key], 'title': str(e['title'])})
        titles, outlines = [str(e['title']) for e in events], studio_outline.rows(self, draft.id)

        def known(value, label):  # a key of this call, the title of one of its events, a written chapter, or an event that already exists
            text = str(value)
            if text in numbers or titles.count(text) == 1 and not is_number(value):
                return numbers.get(text) or numbers[keys[titles.index(text)]]
            written = None if is_number(value) else studio_outline.number(outlines, text)
            return written if str(written) in doc['events'] else self._event_id(doc, value, label + ' 指向的事件')
        for e in events:  # choices of chapters written earlier are called by their words
            if e.get('after_option') not in NOTHING:
                e['after_option'] = [v if str(v).split('.')[0] in numbers else studio_outline.option(outlines, v) or v for v in listed(e['after_option'])]
            if isinstance(e.get('condition'), list):
                e['condition'] = [[*c[:2], *[studio_outline.option(outlines, v) or v if isinstance(v, str) and v.split('.')[0] not in numbers else v for v in c[2:]]] if isinstance(c, list) and c[:1] == [3] and c[1:2] and c[1] in (2, -2, *LINES_SEEN) else c for c in e['condition']]
        for spec in (s for e in events for s in self._flat(e['lines'])):
            for option in spec.get('options') or []:
                if option.get('next_event') not in NOTHING:
                    option['next_event'] = known(option['next_event'], 'next_event')
        names, made, out, queued = self.names(draft.id, doc), {}, [], []
        for key, e in zip(keys, events):
            mine = {}
            made[key] = self._write(draft, numbers[key], e['lines'], names, keys=mine)
            doc['events'][str(numbers[key])]['talkId'] = [made[key][0]]
            draft.after(None, made[key][1])
            option_keys.update({f'{key}.{k}': v for k, v in mine.items()})
        for key, e in zip(keys, events):
            (first, lines), row = made[key], self._trigger(draft, e, numbers[key], names, known, option_keys)
            row['talkId'] = [first]
            draft.put('events', numbers[key], row)
            if row['type'] in (70, 71):
                self._call_screen(draft, first, row['npc'])
            elif e.get('staging') != 'manual':
                self._stand(doc, first, set(lines))
            follows = [known(e['then'], 'then')] if e.get('then') not in NOTHING else []
            for target in follows:  # wherever the event ends, the next one is queued
                for tid in lines:
                    line = doc['talks'][str(tid)]
                    if not any(line.get(k) for k in ('nextTalk', 'nextTalk2', 'option', 'miniGame', 'check')):
                        line['effect'] = [*(line.get('effect') or []), [50, 100, target]]
            self._close(draft, lines)
            queued += [(target, numbers[key], None) for target in follows] + [(o['next_event'], numbers[key], draft.numbers[id(o)]) for s in self._flat(e['lines']) for o in s.get('options') or [] if o.get('next_event') not in NOTHING]
            out.append({'key': key, 'id': numbers[key], 'title': row['title'], 'lineIds': lines, 'time': span_text(row['condition'])})
        for target, source, option in queued:  # when all of them are there: an event may hand over to one that comes later
            self._follows(draft, target, source, option)
        told = studio_outline.linked(clone(outlines), events, [numbers[k] for k in keys], storyline)
        notes = [n for k in keys for n in self._one_sided(doc['events'][str(numbers[k])], f'“{doc["events"][str(numbers[k])]["title"]}”')]
        return self._noted(notes, self._save(draft, {'events': out, **({'optionIds': option_keys} if option_keys else {}), **({'outline': [studio_outline.brief(k, r, doc) for k, r in told.items()]} if told else {})},
                          {**self._shelve(draft.id, events, [numbers[k] for k in keys], storyline), studio_outline.TABLE: {'set': {k: {**r, 'id': int(k)} for k, r in told.items()}, 'remove': [], 'base': {k: {**outlines[k], 'id': int(k)} for k in told}}}))

    @staticmethod
    def _noted(notes, result):
        return {**result, 'problems': [*notes, *result.get('problems', [])][:12]} if notes else result

    @staticmethod
    def _call_screen(draft, first, npc):
        """The phone on the screen: [4007, background of the caller, caller]. The protagonist has to be there first: without
        them the game stops at this line. The editor sets up a new call in the same way."""
        row = draft.row('talks', first)
        if row.get('screenEffect'):
            return
        pictures, name = draft.doc.get('backgrounds', {}), (draft.doc['persons'].get(str(npc)) or {}).get('name') or ''
        home = next((int(k) for k, r in pictures.items() if name and name in str((r or {}).get('name') or '') and re.search('家|卧室', r['name'])), 100)
        row['screenEffect'] = [4007, home, npc]
        row['bg'] = row.get('bg') or (201011 if '201011' in pictures else 100)
        if not any(a[0] == PROTAGONIST and a[1] in ENTRY for a in acts(row)):
            row['roles'] = [[PROTAGONIST, 1002, 1, 2, 0], *(row.get('roles') or [])]

    def _follows(self, draft, target, source, option=None):
        """An event another one hands over to is played by nothing else, and never before it. The game looks at its
        condition again when it comes out of the queue, and at the start of every round: it names the option that leads
        there, and with several ways in, any one of them is enough."""
        doc = draft.doc
        if str(target) not in doc['events']:  # an original event keeps its own trigger
            return
        row = draft.row('events', target)
        row['type'] = 0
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
        place, who = self._place(pid, given.get('place')), self._speaker(doc, given['who']) if given.get('who') not in (None, '') else 0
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
            if not place:
                raise AgentError(f'“{kind}”需要写明 place（地点）。')
            return code + place, max(0, who), 0
        return code, max(0, who), place

    def _demands(self, draft, given, names, known, option_keys, what):
        """The condition rows of everything an author can ask for."""
        rows = time_rows(given.get('time'))
        rows += [[3, 1, known(k, 'after')] for k in listed(given.get('after'))] + [[3, -1, known(k, 'not_after')] for k in listed(given.get('not_after'))]
        rows += [[3, 2, option_keys.get(str(k)) or self._option_id(draft.doc, k, known)] for k in listed(given.get('after_option'))]
        return rows + self._checked('condition', self._resolved(draft.doc, given.get('condition'), known, option_keys), names, what + ' condition ')

    def _resolved(self, doc, rows, known, option_keys):
        """[3, 1, "story", "quiet"]: chapters and options may be called by key before they have a number."""
        if not isinstance(rows, list):
            return rows
        out = []
        for row in rows:
            row = [(int(v) if re.fullmatch(r'-?\d+', v.strip()) else float(v)) if isinstance(v, str) and re.fullmatch(r'-?\d+(\.\d+)?', v.strip()) else v for v in row] if isinstance(row, list) else row
            if isinstance(row, list) and row[:1] == [3] and any(isinstance(v, (str, dict)) for v in row[2:]) and row[1] in (1, -1, 2, -2, *LINES_SEEN):
                row = [*row[:2], *[v if not isinstance(v, (str, dict)) else known(v, 'condition') if abs(row[1]) == 1 else option_keys.get(str(v)) or self._option_id(doc, v, known) if abs(row[1]) == 2 else self._first_line(doc, v, known, option_keys) for v in row[2:]]]
            out.append(row)
        return out

    def _first_line(self, doc, value, known, option_keys):
        """The line an event begins with (“story”), or the first one that only follows after one of its choices (“story.quiet”).
        With [3, 3, a, b] an event can wait for either of two ways, one of which has no event of its own."""
        if isinstance(value, dict) or '.' in str(value):
            option = option_keys.get(str(value)) or self._option_id(doc, value, known)
            line, asked = next(iter(ids((doc['options'].get(str(option)) or {}).get('talkId'))), 0), next((r for r in doc['talks'].values() if option in choices(r)), {})
            if line and not any(line in self._walk(doc, ids((doc['options'].get(str(o)) or {}).get('talkId'))) for o in choices(asked) if o != option):
                return line
            raise AgentError(f'选项“{value if not isinstance(value, dict) else value.get("text")}”之后没有单独的对话，无法判断是否选过这一项。请在该选项的 lines 中写至少一句。')
        event = known(value, 'condition')
        line = next(iter(ids((doc['events'].get(str(event)) or self.store.catalog_rows('EvtCfg').get(str(event)) or {}).get('talkId'))), 0)
        if not line:
            raise AgentError(f'“{value}”还没有对话，不能作为条件。')
        return line

    @staticmethod
    def _possible(title, condition):
        rounds, timed = when(condition)
        if timed and not rounds:
            raise AgentError(f'“{title}”的时间条件互相矛盾，永远不会触发。', code='invalid')

    def _trigger(self, draft, e, ident, names, known, option_keys):
        kind = self._kind(e.get('when'))
        code, npc, place = self._object(draft, kind, e)
        condition = self._own_terms(code, npc, self._demands(draft, e, names, known, option_keys, f'“{e["title"]}”的'))
        if WHEN[kind][2] and not condition:
            raise AgentError(f'“{e["title"]}”的触发时机为“{kind}”，没有条件时不会自动触发。请至少写 time，例如 {{"grade": "初一"}}。', code='invalid')
        self._possible(e['title'], condition)
        if WHEN[kind][1] == 'action':
            self._bind_action(draft, ident, e.get('action'))
        return {'id': ident, 'title': str(e['title']), 'type': code, 'npc': npc, 'mapId': place, 'talkId': [], 'rate': chance(e.get('chance', 1)), 'maxcount': number(e.get('times', 1), 'times（最多触发次数）', 1), 'effect': [], 'condition': condition,
                'displayType': 0, 'content': None, 'desc': None, 'maxoptions': 0, 'miniGame': [], 'options': [], 'probability': [], 'replace': [], 'weight': 0}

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

    def _option_id(self, doc, given, known=None):
        if isinstance(given, dict):
            event, text = (known or (lambda v, label: self._event_id(doc, v, label)))(given.get('event'), 'after_option'), str(given.get('text') or '')
            chain = self._chain(doc, event) if str(event) in doc['events'] and doc['events'][str(event)].get('talkId') else [t for t in map(int, doc['talks']) if t // 1000 == event]
            hits = [o for t in chain for o in choices(doc['talks'][str(t)]) if text and text in ((doc['options'].get(str(o)) or {}).get('content') or '')]
            if len(hits) == 1:
                return hits[0]
            raise AgentError(f'在该事件中找到 {len(hits)} 个包含“{text}”的选项，请写选项编号。')
        if str(given) in doc['options']:
            return int(given)
        raise AgentError(f'after_option“{given}”无效。写选项编号、“事件 key.选项 key”，或 {{"event": 事件, "text": 选项文字}}。')

    def _shelve(self, pid, events, numbers, storyline):
        """Storylines and work states shown on the event page."""
        folders, changed, notes = clone(self._side(pid, 'EventFolderCfg')), {}, {}
        for ident, e in zip(numbers, events):
            name = str(e.get('storyline') or storyline or '').strip()
            if name:
                key = self._storyline(folders, name)
                folders[key]['events'] = [*[x for x in folders[key].get('events') or [] if x != ident], ident]
                changed[key] = folders[key]
            if e.get('state') or e.get('note'):
                notes[str(ident)] = {'id': ident, 'state': self._state(e.get('state')), 'note': str(e.get('note') or '')}
        return {'EventFolderCfg': {'set': changed, 'remove': []}, 'EventNoteCfg': {'set': notes, 'remove': []}}

    @staticmethod
    def _storyline(folders, name):
        key = next((k for k, f in folders.items() if f.get('name') == name), None)
        if key is None:
            key = str(max([int(k) for k in folders if str(k).isdigit()] or [0]) + 1)
            folders[key] = {'id': int(key), 'name': name, 'color': COLORS[(int(key) - 1) % len(COLORS)], 'order': int(key), 'note': '', 'events': []}
        return key

    @staticmethod
    def _state(value):
        if value in (None, ''):
            return ''
        if value not in STATES and value not in STATES.values():
            raise AgentError(f'state 可写：{SEVERAL(STATES)}。')
        return STATES.get(value, value)

    def add_lines(self, mod, event, lines, after=None):
        """New lines at the end of an event, where every way through it goes on to them, or behind one line."""
        self._check_lines(lines)
        draft = self._draft(mod)
        doc = draft.doc
        event = self._event_id(doc, event)
        row, chain, names = self._event_row(doc, event), self._chain(doc, event), self.names(draft.id, doc)
        onward, ends = None, [t for t in chain if not ids(doc['talks'][str(t)].get('nextTalk')) and not choices(doc['talks'][str(t)])]
        loose = [o for t in chain for o in choices(doc['talks'][str(t)]) if str(o) in doc['options'] and not ids(doc['options'][str(o)].get('talkId'))]  # options that end the event at once
        if after is not None:
            ends, loose = [self._line(doc, after)], []
            if ends[0] not in chain:
                raise AgentError(f'对话 {after} 不在该事件中。请先用 get_event 查看当前编号。')
            if choices(doc['talks'][str(ends[0])]):
                raise AgentError(f'对话 {after} 之后是选项。请插在选项内的某句之后，或写在选项的 lines 中。')
            onward = next(iter(ids(doc['talks'][str(ends[0])].get('nextTalk'))), None)
        anchor = ends[-1] if ends else chain[-1] if chain else None
        stage = self._stage_before(doc, event, anchor, True)
        first, order = self._write(draft, event, lines, names, then=onward, stage=stage)
        for end in ends:
            link = draft.row('talks', end)
            link['nextTalk'], link['option'] = [first], []
            if after is None:
                self._onward(draft, end, first)
        for option in loose:
            draft.row('options', option)['talkId'] = [first]
        if not chain:
            draft.row('events', event)['talkId'] = [first]
        if row.get('type') not in (70, 71):
            self._stand(doc, first, set(order), stage)
        self._close(draft, order)
        for folder in draft.doc['branchFolders'].values():  # behind a line of a branch means inside that branch
            if after is not None and anchor in ids(folder.get('talkIds')):
                at = folder['talkIds'].index(anchor) + 1
                folder['talkIds'][at:at] = [t for t in order if not any(t in ids(f.get('talkIds')) for f in draft.doc['branchFolders'].values())]
        draft.after(anchor, order)
        return self._save(draft, {'eventId': event, 'lineIds': order})

    def update_event(self, mod, event, **given):
        """When, where, to whom and how often an event happens, in the same words create_events uses."""
        draft = self._draft(mod)
        doc = draft.doc
        event = self._event_id(doc, event)
        if str(event) not in doc['events'] or not self._own(doc, 'events', event):
            raise AgentError('这是原版事件。请先用 adopt_original 放进模组再修改。')
        row, names = draft.row('events', event), self.names(draft.id, doc)
        if 'title' in given:
            row['title'] = str(given['title'])
        code, was, objects = int(row.get('type') or 0), row.get('npc'), {'action', 'item', 'state_id', 'target'} & set(given)
        if {'when', 'who', 'place'} & set(given) or objects:
            kind = self._kind(given['when']) if 'when' in given else kind_text(row)
            if kind not in WHEN:  # an unusual kind of the original: only what it stands on can change
                row.update({'npc': max(0, self._speaker(doc, given['who']))} if 'who' in given else {}, **({'mapId': self._place(draft.id, given['place'])} if 'place' in given else {}))
            else:
                same, needs = kind == kind_text(row), WHEN[kind][1]
                now = {'place': code - 900 if 900 < code < 1000 else code - 800 if 800 < code < 900 else row.get('mapId')}
                now.update({'item': row.get('npc'), 'state_id': row.get('npc'), 'target': row.get('npc')} if same else {})
                if row.get('npc') and (WHEN.get(kind_text(row)) or (0, None))[1] in (None, 'person', 'place'):
                    now['who'] = row['npc']
                if needs == 'action' and (not same or 'action' in given):
                    self._bind_action(draft, event, given.get('action'))
                row['type'], row['npc'], row['mapId'] = self._object(draft, kind, {**now, **given})
                first = next((t for t in ids(row.get('talkId')) if str(t) in doc['talks']), None)
                if first and row['type'] in (70, 71) and (code not in (70, 71) or 'who' in given):
                    if (doc['talks'][str(first)].get('screenEffect') or [0])[0] == 4007:
                        draft.row('talks', first)['screenEffect'] = []
                    self._call_screen(draft, first, row['npc'])
                elif first and code in (70, 71) and row['type'] not in (70, 71) and (doc['talks'][str(first)].get('screenEffect') or [0])[0] == 4007:
                    line = draft.row('talks', first)
                    line['screenEffect'] = []
                    if was and not any(a[0] == was and a[1] in ENTRY for a in acts(line)):  # the call had brought them in
                        line['roles'] = [[was, 1002, 1, 1, 0], [was, 3007, 0], *(line.get('roles') or [])]
        if {'condition', 'time', 'after', 'not_after', 'after_option'} & set(given):
            # What is given takes the place of what was there of the same kind: an old prerequisite left behind would hold the event back for ever.
            swept = [code_ for name, code_ in WAITS.items() if name in given]
            given = {**given, **{name: [] for name in WAITS if name in given and given[name] in NOTHING}}
            kept = [] if 'condition' in given else [c for c in row.get('condition') or [] if c != ALWAYS and c[:2] not in swept and not ('time' in given and is_time(c) and c[:2] != [2, 8])]
            more = self._demands(draft, given, names, lambda v, label: self._event_id(doc, v, label + ' 指向的事件'), {}, '')
            if not when([*more, *kept])[0]:  # “not in the holidays” stays, unless the new time is one
                kept = [c for c in kept if c[:2] != [2, 8]]
            row['condition'] = [*[c for c in more if is_time(c) and c not in kept], *kept, *[c for c in more if not is_time(c) and c not in kept]]
            self._possible(row.get('title'), row['condition'])
        if set(given) - {'title', 'chance', 'times', 'who'}:
            kept = [c for c in row.get('condition') or [] if not (code == 60 and was != row.get('npc') and c == [8, 1, was])]  # another state than before
            row['condition'] = self._own_terms(int(row.get('type') or 0), row.get('npc'), kept)
        if 'chance' in given:
            row['rate'] = chance(given['chance'])
        if 'times' in given:
            row['maxcount'] = number(given['times'], 'times（最多触发次数）', 1)
        result = self._save(draft, {'event': event, 'title': row.get('title'), 'when': kind_text(row), 'time': span_text(row.get('condition')) or '不限', 'condition': [logic().say('condition', r, names[0]) for r in row.get('condition') or []]})
        if int(row.get('type') or 0) in NEEDS_CONDITION and not row.get('condition'):
            result['problems'] = ['没有触发条件，不会自动触发。', *result.get('problems', [])]
        if {'condition', 'time', *WAITS} & set(given):
            self._stuck(draft.id, [event], result)
        return self._noted(self._one_sided(row) if {'after', 'condition'} & set(given) else [], result)

    def delete_event(self, mod, event_id):
        """An event of this mod with the lines only it plays. An original event comes back exactly as the game has it."""
        draft = self._draft(mod)
        doc, event = draft.doc, self._event_id(draft.doc, event_id)
        if not self._own(doc, 'events', event):
            raise AgentError(f'事件 {event} 是原版事件，模组中没有它的副本，无法删除。')
        draft.drop('events', event)
        if str(event) in self.store.catalog_rows('EvtCfg') and self.store.original_dialogue.available():
            native = self.store.catalog_rows('EvtCfg')[str(event)]
            talks, options = self.store.original_dialogue.reachable(native.get('talkId', []), native.get('options', []), set(), set())
            for key, found in (('talks', talks), ('options', options)):
                for ident in found:
                    if self._own(doc, key, ident):
                        draft.drop(key, ident)
                        if key == 'talks':
                            draft.redirect[ident] = 'native'
            return self._save(draft, {'restoredEvent': event})
        return self._save(draft, {'deletedEvent': event})

    def adopt(self, mod, event_id):
        """Bring an original event into the mod so that it can be changed; the rest of the game keeps pointing at it."""
        project, doc = self._writable(mod)
        event = self._event_id(doc, event_id)
        if str(event) not in self.store.catalog_rows('EvtCfg'):
            raise AgentError(f'原版没有编号为 {event} 的事件。可用 find 查找，where 写 original。')
        self._call(self.store.restore_original_event, {'projectId': project['id'], 'revision': self.store.revision(self.store.project(project['id'])), 'eventId': event})
        return self.read_event(mod, event)

    # ── single lines ──
    def edit_line(self, mod, talk_id, expect=None, **given):
        """Words, speaker, movements, picture, sound, effect and way on of one line. Only what is given changes."""
        draft = self._draft(mod)
        doc, tid = draft.doc, self._line(draft.doc, talk_id)
        row, names = draft.row('talks', tid), self.names(draft.id, doc)
        seen = given.pop('seen', None)
        if 'text' in given and seen is not None and seen != str(row.get('content') or '') and not (expect and str(expect).strip() == str(row.get('content') or '').strip()):
            raise AgentError(f'对话 {tid} 在读取之后已由作者改为“{str(row.get("content") or "")[:200]}”，没有写入。请以现在的文字为准，确有必要时再修改。', code='changed')
        if expect and str(expect).strip()[:20] not in str(row.get('content') or ''):
            raise AgentError(f'对话 {tid} 现在的文字是“{str(row.get("content") or "")[:60]}”，与 expect 不符。编号可能已变化，请重新读取事件。', code='changed')
        owner, was = next(iter(doc.get('talkOwners', {}).get(str(tid), [])), None), speaker_of(row)
        if 'text' in given:
            row['content'] = str(given['text'])
        if 'speaker' in given:
            row['roleIds'] = [self._speaker(doc, given['speaker'])]
        if 'displayName' in given or 'display_name' in given:
            row['roleName'] = str(given.get('displayName', given.get('display_name'))) or None
        who = speaker_of(row)
        staged = bool({'background', 'enter', 'expression', 'exit', 'actions', 'cast', 'expressions', 'outfit'} & set(given)) or who != was and bool(acts(row))
        if staged:
            present, _ = self._stage_before(doc, owner, tid) if owner else ({}, 0)
            roles = self._raw_actions(doc, given['actions']) if 'actions' in given else [list(a) for a in acts(row)]
            people = lambda key, like, own: [*[(self._speaker(doc, p), v) for p, v in (self._by_name(given[key], key, like) if given.get(key) else ())], *([(who, given[own])] if own in given and who >= 0 else [])]
            if 'background' in given:
                row['bg'] = 0 if given['background'] in NOTHING else self._background(doc, given['background'])
                if row['bg'] == -1 or row['bg'] > 0:
                    present = {}
            for person, side in people('cast', '"左"', 'enter'):
                roles = [a for a in roles if not (a[0] == person and a[1] in (*ENTRY, 3007))]
                if side not in (*NOTHING, False):
                    axis = self._axis(side)
                    roles = [[person, 1002, 1, axis, 0], *([[person, 3007, 0]] if axis == 1 else []), *roles]
            for person, value in people('expressions', '"高兴"', 'expression'):
                roles = [a for a in roles if not (a[0] == person and a[1] == 3000)]
                if value not in ('', '无'):
                    roles.append([person, 3000, self._expression(doc, person, value)])
            for person, value in people('outfit', '"校服"', ''):
                roles = [a for a in roles if not (a[0] == person and a[1] == 3006)] + ([[person, 3006, self._outfit(draft.id, person, value)]] if value not in ('', '无') else [])
            for person in self._people(doc, given['exit'], who) if given.get('exit') else []:
                if not any(a[0] == person and a[1] in EXIT for a in roles):
                    roles.append([person, 2002, 0])
            if roles and who >= 0 and who not in present and not any(a[0] == who and a[1] in ENTRY for a in roles):
                taken = {*present.values(), *[a[3] for a in roles if a[1] in ENTRY and len(a) > 3]}
                roles.insert(0, [who, 1002, 1, next((x for x in (2, 3, 1) if x not in taken), 3), 0])  # a line with movements brings nobody in by itself
            row['roles'] = roles
        if 'cg' in given:
            row['screenEffect'] = self._cg(doc, given['cg'])
        row.update({field: 0 if given[key] in NOTHING else number(given[key], key, 0, most) for key, field, most in CHOICE_LIMITS if key in given})
        if 'screen' in given:
            row['screenEffect'] = [] if given['screen'] in NOTHING else self._screen(doc, draft.id, given['screen'])
        if 'effect' in given:
            row['effect'] = self._checked('effect', given['effect'], names, 'effect ')
        if 'next' in given:
            if choices(row):
                raise AgentError('这句之后是玩家选项，走向由选项决定。请用 set_options 修改。')
            target = 0 if given['next'] in (*NOTHING, 'end', '结束') else self._line(doc, given['next'])
            row['nextTalk'], row['option'] = [target] if target else [], []
            self._onward(draft, tid, target)
        if 'check' in given:
            row['check'] = self._checked('condition', given['check'], names, 'check ')
            row['nextTalk2'] = row.get('nextTalk2') if row['check'] else []
        if 'next_if_failed' in given:
            row['nextTalk2'] = [self._line(doc, given['next_if_failed'])] if given['next_if_failed'] not in NOTHING else []
        if row.get('check') and not ids(row.get('nextTalk2')):
            raise AgentError('设置了判定条件时，请同时用 next_if_failed 指定判定失败后跳到哪句。')
        if 'sound' in given:
            values = [v for v in listed(given['sound']) if v not in NOTHING]
            if values:
                sounds = self._sounds(draft.id)
                draft.cues()['sfx'][str(tid)] = [{'audioId': self._audio(sounds, v, 'sound'), 'volume': 1} for v in values]
            else:
                draft.cues()['sfx'].pop(str(tid), None)
        self._close(draft, [tid])
        return self._save(draft, {'lineId': tid, **({'stage': [a['text'] for a in self._described(doc, row.get('roles'))]} if staged else {})})

    def set_options(self, mod, talk_id, options, rejoin_to=None):
        """All options behind a line. One with an id keeps what is not mentioned; one without is new."""
        draft, options = self._draft(mod), clone(options)
        doc, tid = draft.doc, self._line(draft.doc, talk_id)
        owner = next(iter(doc.get('talkOwners', {}).get(str(tid), [])), None)
        row, names, had = draft.row('talks', tid), self.names(draft.id, doc), choices(doc['talks'][str(tid)])
        for given in options:
            if isinstance(given, dict) and is_number(given.get('id')) and int(given['id']) in had and given.get('text') in (None, ''):
                given['text'] = (doc['options'].get(str(int(given['id']))) or {}).get('content') or ''
            self._check_option(given, OPTION_KEYS | {'id', 'goto'})
            if given.get('id') not in NOTHING and (not is_number(given['id']) or int(given['id']) not in had):
                raise AgentError(f'选项 {given["id"]} 不属于这句对话。现有选项：{SEVERAL(map(str, had)) or "无"}。')
            if given.get('next_event') not in NOTHING:
                given['next_event'] = self._event_id(doc, given['next_event'], 'next_event 指向的事件')
        kept = [int(o['id']) for o in options if o.get('id') not in NOTHING]
        if len(set(kept)) < len(kept):
            raise AgentError('同一个选项编号写了两次。新选项请不要写 id。')
        # Where the branches meet: named, or the line after this one, or where the present options lead to together.
        back = next(iter(ids(row.get('nextTalk'))), None) if not had else self._meeting(doc, tid, had)
        if rejoin_to is not None:
            back = self._line(doc, rejoin_to) if rejoin_to not in NOTHING else None
        block, stage, fresh, lines = owner or tid // 1000, self._stage_before(doc, owner, tid, True) if owner else ({}, 0), [], []
        numbers = iter(self._free(doc, 'options', block, len(options) - len(kept)) if len(options) > len(kept) else ())

        def write(specs, back):
            first, order = self._write(draft, block, specs, names, then=back, stage=stage)
            self._stand(doc, first, set(order), stage)
            self._close(draft, order)
            lines.extend(order)
            return first
        for given in options:
            ident = int(given['id']) if given.get('id') not in NOTHING else next(numbers)
            start, on = len(lines), back if given.get('rejoin', True) else None
            self._option(draft, ident, given, on, names, lambda specs, on=on: write(specs, on))
            if given.get('goto') not in (None, '') and not given.get('lines'):
                draft.row('options', ident)['talkId'] = [self._line(doc, given['goto'])] if given['goto'] not in (0, 'end', '结束') else []
            if given.get('lines') or given.get('fail_lines'):
                inner = {t for key, f in draft.doc['branchFolders'].items() if key not in draft.folders_were for t in ids(f.get('talkIds'))}
                self._fold(draft, tid, ident, [t for t in lines[start:] if t not in inner], on)
            fresh.append(ident)
            if given.get('next_event') not in NOTHING:
                self._follows(draft, given['next_event'], block, ident)
        for ident in had:
            if ident not in fresh and not any(ident in ids(t.get('option')) for k, t in doc['talks'].items() if k != str(tid)):
                draft.drop('options', ident)
            if ident not in fresh:
                draft.doc['branchFolders'].pop(f'{tid}:{ident}', None)
        row['option'], row['nextTalk'] = fresh, [] if fresh or not back else [back]
        self._close(draft, [tid])
        draft.after(tid, lines)
        return self._save(draft, {'lineId': tid, 'optionIds': fresh, 'newLineIds': lines})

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
        """Background music over these lines; music that is already there is only touched when that was asked for."""
        import scoring
        draft = self._draft(mod)
        chosen = list(dict.fromkeys(self._line(draft.doc, t) for t in line_ids))
        if not chosen:
            raise AgentError('请指定要设置背景音乐的对话编号。')
        if music == scoring.RESTORE:
            return self._restore(draft, chosen)
        there = self._heard(draft.id, draft.doc, chosen)
        name = self.names(draft.id, draft.doc)[0]
        if there and replace is not True:
            raise AgentError(f'对话 {"、".join(map(str, list(there)[:4]))} 已有背景音乐（{"、".join(dict.fromkeys(scoring.RESTORE if v == -1 else name("AudioCfg", v) for v in there.values()))}），没有改动。作者要求更换或取消，或者更换本次对话中刚设置的音乐时，写 replace=true。', code='has_music')
        cues = self._silence(draft, chosen)
        for t in there:  # what the game's own field says on these lines goes too
            if (draft.doc['talks'][str(t)].get('audio') or 0) != 0:
                draft.row('talks', t)['audio'] = 0
        if music not in NOTHING:
            cues['bgm'].append({'id': 'ai-' + uuid.uuid4().hex[:16], **self._music(self._sounds(draft.id), {'id': music, 'loop': loop, 'volume': volume}), 'talkIds': chosen})
        return self._save(draft, {'lines': chosen})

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
        """{line: piece} where music begins, from the editor's own ranges and from the game's field."""
        import scoring
        groups, kinds = [g for g in (doc.get('audioCues') or {}).get('bgm') or [] if g.get('talkIds')], self._rows(pid, 'AudioCfg')
        found, covered = {t: g.get('audioId') for g in groups for t in scoring.entries(chain, follows, g['talkIds'])}, {int(t) for g in groups for t in g['talkIds']}
        for t in chain:
            audio = (doc['talks'].get(str(t)) or {}).get('audio') or 0
            if t not in covered and audio > 0 and (kinds.get(str(audio)) or {}).get('type', 1) == 1:
                found[t] = audio
        return {t: found[t] for t in chain if found.get(t)}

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
            line = self._line(doc, b['from']) if b.get('from') not in NOTHING else chain[0]
            if line not in chain:
                raise AgentError(f'beats 第 {n} 段的 from（{line}）不在这个事件里。')
            one = {'line': line, 'strength': max(1, min(5, int(b.get('strength') or 3)))}
            for key, known in (('mood', scoring.data()['moods']), ('scene', scoring.data()['scenes'])):
                one[key] = [str(v).strip() for v in listed(b.get(key)) if str(v).strip()][:2]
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
        return self._save(draft, {'event': ident, 'kind': sort, 'reason': why + '。' if yes else '按作者要求配乐。', 'music': [{'line': m['line'], 'text': (doc['talks'][str(m['line'])].get('content') or '')[:24], 'music': name('AudioCfg', m['track']), 'id': m['track'], 'others': m['others']} for m in made], **({'twin': twin[0]} if same else {}), **({'after': f'剧情结束时立即{scoring.RESTORE}。', 'after_lines': back} if back else {})})

    def delete_lines(self, mod, talk_ids):
        """Delete lines and join what was before them to what comes after, so that the event goes on."""
        draft = self._draft(mod)
        doc, gone = draft.doc, list(dict.fromkeys(self._line(draft.doc, t) for t in talk_ids))
        if not gone:
            raise AgentError('请指定要删除的对话编号。')
        after = {}
        for tid in gone:
            row = doc['talks'][str(tid)]
            meeting = self._meeting(doc, tid, choices(row)) if choices(row) else None
            if choices(row) and meeting is None and any(ids((doc['options'].get(str(o)) or {}).get('talkId')) for o in choices(row)):
                raise AgentError(f'对话 {tid} 之后是选项，各分支没有共同的后续，删除后会中断剧情。请先用 set_options 调整选项。')
            after[tid] = meeting or next(iter(ids(row.get('nextTalk'))), None)

        def onward(target):
            seen = set()
            while target in after and target not in seen:
                seen.add(target)
                target = after[target]
            return target if target not in after else None
        dead = [o for tid in gone for o in choices(doc['talks'][str(tid)]) if not any(o in ids(t.get('option')) for k, t in doc['talks'].items() if int(k) not in after)]
        relinked = []
        for key, fields in (('talks', ('nextTalk', 'nextTalk2')), ('options', ('talkId', 'talkId2')), ('events', ('talkId',))):
            for ident, row in list(doc.get(key, {}).items()):
                if key == 'talks' and int(ident) in after or key == 'options' and int(ident) in dead:
                    continue
                for field in fields:
                    if any(t in after for t in ids(row.get(field))):
                        draft.row(key, ident)[field] = [t for t in map(onward, ids(row.get(field))) if t]
                        relinked += [int(ident)] if key == 'talks' else []
        for tid in gone:
            draft.redirect[str(tid)] = [onward(tid)] if onward(tid) else []
            draft.drop('talks', tid)
        for option in dead:
            draft.drop('options', option)
        folders = draft.doc['branchFolders']
        for key, folder in list(folders.items()):
            if folder.get('parentTalkId') in after or folder.get('optionId') in dead:
                folders.pop(key)
                continue
            folder['talkIds'] = [t for t in ids(folder.get('talkIds')) if t not in after]
            way = folder.get('continuation') or {}
            if way.get('kind') == 'talk' and way.get('talkId') in after:
                target = onward(way['talkId'])
                folder['continuation'] = {'kind': 'talk', 'talkId': target} if target else {'kind': 'end'}
        self._close(draft, relinked)
        return self._save(draft, {'deleted': gone, 'relinked': sorted(set(relinked))})

    # ── reading a story ──
    def _described(self, doc, actions):
        out = []
        for action in actions or []:
            if not isinstance(action, list) or len(action) < 2 or not isinstance(action[1], (int, float)):
                continue
            code = int(action[1])
            text = f'{self._person_name(doc, action[0])} {ACTION_NAMES.get(code, "动作 " + str(code))}'
            if code in ENTRY and len(action) > 3:
                text += f'（{AXIS_NAMES.get(action[3], action[3])}）'
            elif code == 3000 and len(action) > 2:
                text += f'：{self._faces(doc, action[0])[0].get(int(action[2])) or action[2]}'
            out.append({'text': text, 'raw': action})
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
        say = lambda kind, rows: [logic().say(kind, r, name) for r in rows or [] if isinstance(r, list)]
        cues, lines = doc.get('audioCues') or {}, []
        import scoring
        follows = scoring.graph(doc['talks'], doc['options'], chain)
        music = self._starts(pid, doc, chain, follows)
        covered = {int(t) for g in cues.get('bgm') or [] for t in g.get('talkIds') or []}
        for n, tid in enumerate(chain[start:start + limit], start):
            talk = doc['talks'][str(tid)]
            line = {'id': tid, 'speaker': talk.get('roleName') or self._person_name(doc, speaker_of(talk)), 'text': talk.get('content') or ''}
            if talk.get('roles'):
                line['stage'] = [a['text'] for a in self._described(doc, talk['roles'])]
            if talk.get('bg'):
                line['background'] = {-1: '黑屏', -2: '黑屏保留人物'}.get(talk['bg']) or name('BgCfg', talk['bg'])
            screen = talk.get('screenEffect') or []
            if screen and is_number(screen[0]):
                code = int(screen[0])
                line['cg' if code in (4015, 4017) else 'screen'] = name('CGCfg', screen[1]) if code == 4015 and len(screen) > 1 else 'end' if code == 4017 else SHOW.get(code, str(screen))
            line.update({key: talk[field] for key, field, _ in CHOICE_LIMITS if talk.get(field)})
            audio = talk.get('audio') or 0
            if tid in music:
                line['music'] = name('AudioCfg', music[tid])
            elif audio == -1:  # the piece goes on to the end; then the season's music is back at once
                line['music'] = scoring.RESTORE
            elif audio and tid not in covered:
                line['sound'] = [name('AudioCfg', audio)]
            if (cues.get('sfx') or {}).get(str(tid)):
                line['sound'] = [name('AudioCfg', c.get('audioId')) for c in cues['sfx'][str(tid)]]
            effect = [e for e in talk.get('effect') or [] if not logic().sound(e)]
            if effect:
                line['effect'], line['effectRaw'] = say('effect', effect), effect
            if talk.get('check'):
                line['check'], line['nextIfFailed'] = say('condition', talk['check']), ids(talk.get('nextTalk2'))
            following = ids(talk.get('nextTalk'))
            if following and following != chain[n + 1:n + 2]:
                line['next'] = following if len(following) == 1 else {'男主角': following[0], '女主角': following[1]}
            elif not following and not choices(talk):
                line['next'] = '结束'
            if choices(talk):
                line['options'] = []
                for o in choices(talk):
                    found = doc['options'].get(str(o)) or {}
                    more = {'condition': say('condition', found.get('precondition')), 'effect': say('effect', found.get('effect')), 'check': say('condition', found.get('check')), 'goto_if_failed': ids(found.get('talkId2')), 'fail_effect': say('effect', found.get('effect2')), 'next_event': found.get('nextEvtId')}
                    line['options'].append({'id': o, 'text': found.get('content') or '', 'goto': ids(found.get('talkId')), **{k: v for k, v in more.items() if v}})
            lines.append(line)
        code = int(row.get('type') or 0)
        place = code - 900 if 900 < code < 1000 else code - 800 if 800 < code < 900 else row.get('mapId')
        return {'id': event, 'title': row.get('title') or '', 'source': '本模组' if own else '原版', 'when': kind_text(row), **({'who': name({62: 'ItemCfg / BookCfg', 60: 'PersonStateCfg'}.get(code, 'PersonCfg'), row['npc'])} if row.get('npc') else {}), **({'place': name('MapCfg', place)} if place else {}),
                'time': span_text(row.get('condition')) or '不限', 'condition': say('condition', row.get('condition')), 'conditionRaw': row.get('condition') or [], 'chance': row.get('rate'), 'times': row.get('maxcount'), **self._links(pid, event), 'lineCount': len(chain), 'start': start, 'lines': lines}

    def _links(self, pid, event):
        import bench_api
        try:
            found = bench_api.event_links(self.store, pid, server)
        except server.ApiError:
            return {}
        titles = self._rows(pid, 'EvtCfg')
        word = {'after': '触发后', 'option': '选择选项后', 'line': '看过对话后', 'next': '结束时播放', 'switch': '开关开启后', 'record': '记录达成后', 'not': '互斥'}
        show = lambda i, l: f"{(titles.get(str(i)) or {}).get('title') or i}（{i}，{word[l['kind']]}{'：' + l['via'] if l.get('via') else ''}）"
        return {k: v for k, v in (('before', [show(l['from'], l) for l in found['links'] if l['to'] == event]), ('after', [show(l['to'], l) for l in found['links'] if l['from'] == event])) if v}

    def find(self, mod, text='', where='all', kind=None, person=None, event_type=None, limit=30, offset=0):
        """Search names, dialogue, options and records in this mod, the original game or both."""
        import bench_api
        project, doc = self._load(mod)
        pid, wanted, out = project['id'], str(text or '').strip().lower(), []
        who = self._speaker(doc, person) if person not in (None, '') else None
        code = None if event_type in (None, '') else int(event_type) if is_number(event_type) else WHEN[self._kind(event_type)][0]
        native, mine = self.store.catalog_rows('EvtCfg'), self.store.editing_rows(self.store.project(pid), 'EvtCfg')
        name, _ = self.names(pid, doc)

        def event(k, row, source, snippet=''):
            return {'table': 'EvtCfg', 'id': int(k), 'name': row.get('title') or '未命名事件', 'when': kind_text(row), **({'who': name('PersonCfg', row['npc'])} if row.get('npc') and row.get('type') not in NO_PERSON else {}), 'time': span_text(row.get('condition')), 'source': source, **({'snippet': snippet} if snippet else {})}
        fits = lambda row: (who is None or row.get('npc') == who) and (code is None or row.get('type') == code or code in (800, 900) and code < int(row.get('type') or 0) < code + 100)
        if kind in (None, 'EvtCfg', '事件'):
            for source, rows in (('本模组', mine), ('原版', native)):
                if where == ('original' if source == '本模组' else 'mod'):
                    continue
                lines = bench_api.event_search(self.store, pid, wanted, server)['events'] if source == '本模组' and wanted else {}
                for k, row in rows.items():
                    if isinstance(row, dict) and k.isdigit() and fits(row) and (not wanted or wanted in str(row.get('title') or '').lower() or k == wanted or k in lines) and not (source == '原版' and k in mine):
                        out.append(event(k, row, source, lines.get(k, '')))
            if wanted and where != 'mod' and self.store.original_dialogue.available() and who is None and code is None:
                seen = {r['id'] for r in out}
                for k, row in self.store.original_dialogue.search('TalkCfg', wanted, 60).items():
                    owner = str(int(k) // 1000)
                    if owner in native and int(owner) not in seen:
                        seen.add(int(owner))
                        out.append(event(owner, native[owner], '原版', bench_api._plain(row.get('content'))[:60]))
        if wanted and kind not in ('EvtCfg', '事件') and who is None and code is None:
            index = bench_api.index(self.store, pid, server)['records'] if where != 'original' else []
            out += [{'table': t, 'id': int(k) if k.isdigit() else k, 'name': n, 'source': '本模组'} for t, k, n in index if t != 'EvtCfg' and (kind in (None, t)) and (wanted in str(n).lower() or k == wanted)]
            if where != 'mod':
                for table in [kind] if kind else ['PersonCfg', 'ItemCfg', 'BookCfg', 'IntentCfg', 'ActionCfg', 'MapCfg', 'PersonStateCfg', 'TraitsCfg', 'PersonAttrCfg', 'BgCfg', 'CGCfg', 'AudioCfg', 'PhoneMsgCfg', 'KZoneContentCfg']:
                    try:
                        out += [{'table': table, 'id': int(k), 'name': bench_api.label(r), 'source': '原版'} for k, r in self.store.catalog_rows(table).items() if isinstance(r, dict) and k.isdigit() and (wanted in bench_api.label(r).lower() or k == wanted)]
                    except server.ApiError:
                        continue
        return {'total': len(out), 'offset': offset, 'results': out[offset:offset + limit]}

    def mods(self):
        return [{'id': r.get('id'), 'name': r.get('name'), 'readOnly': bool(r.get('readOnly')), 'source': r.get('source')} for r in self._projects()]

    def _found(self, pid):
        """What the overview page of the editor lists as wrong."""
        import mod_check
        labels, out = {}, []
        for issue in self._call(mod_check.run, self.store, pid, server)['issues']:
            table = issue.get('table')
            if table and table not in labels:
                try:
                    labels[table] = self.store.table_schema(table).get('label') or table
                except server.ApiError:
                    labels[table] = table
            out.append({k: v for k, v in {'table': table, 'id': issue.get('id'), 'file': issue.get('file'), 'where': ' '.join(filter(None, (labels.get(table), issue.get('name')))) if table else '', 'problem': issue.get('problem')}.items() if v not in (None, '')})
        return out

    def overview(self, mod):
        import bench_api
        project, doc = self._load(mod)
        pid = project['id']
        index, name = bench_api.index(self.store, pid, server), self.names(pid, doc)[0]
        folders, notes, events = self._side(pid, 'EventFolderCfg'), self._side(pid, 'EventNoteCfg'), {k: r for k, r in self.store.editing_rows(self.store.project(pid), 'EvtCfg').items() if isinstance(r, dict)}
        links, before, back = bench_api.event_links(self.store, pid, server), {}, {v: k for k, v in STATES.items()}
        for l in links['links']:
            if l['kind'] != 'not':
                before.setdefault(str(l['to']), []).append(str(l['from']))
        room, used, lines = 120, set(), []

        def show(k):
            row, note = events[k], notes.get(k) or {}
            return {'id': int(k), 'title': row.get('title') or '未命名事件', 'when': kind_text(row), **({'who': name('PersonCfg', row['npc'])} if row.get('npc') and row.get('type') not in NO_PERSON else {}), 'time': span_text(row.get('condition')) or '不限', 'lines': links['lines'].get(k, 0), **({'after': before[k][:6]} if k in before else {}), **({'state': back.get(note['state'], note['state'])} if note.get('state') else {}), **({'note': note['note'][:80]} if note.get('note') else {})}
        for f in sorted(folders.values(), key=lambda f: f.get('order') or 0):
            rows = [str(i) for i in f.get('events') or [] if str(i) in events]
            used |= set(rows)
            shown, room = rows[:max(room, 3)], room - len(rows)
            lines.append({'name': f.get('name'), **({'note': f['note']} if f.get('note') else {}), 'events': [show(k) for k in shown], **({'moreEvents': len(rows) - len(shown)} if len(rows) > len(shown) else {})})
        rest = [k for k in events if k not in used]
        shown, problems = rest[:max(room, 10)], self._found(pid)
        labels = {t: (self.store.table_schema(t).get('label') or t) for t in index['counts']}
        import studio_outline
        outlines = [studio_outline.brief(k, r, doc) for k, r in studio_outline.rows(self, pid).items()]
        return {'mod': {'id': pid, 'name': project.get('name'), 'readOnly': bool(project.get('readOnly'))}, **({'outlines': outlines} if outlines else {}), 'counts': {labels[t]: n for t, n in index['counts'].items()}, 'words': index['words'], 'storylines': lines, 'otherEvents': [show(k) for k in shown], **({'moreEvents': len(rest) - len(shown)} if len(rest) > len(shown) else {}),
                'people': [{'id': int(k), 'name': n} for t, k, n in index['records'] if t == 'PersonCfg'][:60], 'problems': problems[:30], 'problemCount': len(problems), **({'note': '未列出的事件可用 find 查找。'} if room < len(rest) or room < 0 else {}), **({'unsaved': sorted(self.unsaved)} if self.unsaved else {})}

    def check(self, mod):
        """Everything the editor would complain about, together with what only shows when the whole story is looked at."""
        import bench_api
        import config_doctor
        project, doc = self._load(mod)
        pid, name = project['id'], self.names(project['id'], doc)
        report, _ = self._call(config_doctor.inspect, self.store, pid, server)
        out = [{'file': i.get('path'), 'problem': i.get('message')} for i in report.get('issues', [])] + self._found(pid) + [{'problem': text} for text in doc.get('warnings') or []]
        line, event = lambda tid, text: out.append({'table': 'TalkCfg', 'id': int(tid), 'problem': text}), lambda k, text: out.append({'table': 'EvtCfg', 'id': int(k), 'problem': f'“{(doc["events"][k].get("title") or k)}”{text}'})
        talks, options, people = doc['talks'], doc.get('options', {}), doc.get('persons', {})
        for key in sorted(doc['_own'].get('talks', ())):
            row = talks.get(key)
            if not row:
                continue
            for field in ('nextTalk', 'nextTalk2'):
                for target in ids(row.get(field)):
                    if str(target) not in talks:
                        line(key, f'{"后续" if field == "nextTalk" else "判定失败后的后续"}指向不存在的对话 {target}')
            for option in choices(row):
                if str(option) not in options:
                    line(key, f'选项 {option} 不存在')
                    continue
                for target in [*ids(options[str(option)].get('talkId')), *ids(options[str(option)].get('talkId2'))]:
                    if str(target) not in talks:
                        line(key, f'选项 {option} 指向不存在的对话 {target}')
            for person in ids(row.get('roleIds')):
                if person > 0 and str(person) not in people:
                    line(key, f'说话人 {person} 不存在')
            for text in logic().problems('effect', row['effect'], name[1], name[0]) if row.get('effect') else ():
                line(key, text)
        state = save_all.editor_state(self.store.project(pid), server)
        outside = state.get('externalDialogueFolders') if isinstance(state.get('externalDialogueFolders'), dict) else {}
        filed = {str(i) for f in outside.values() if isinstance(f, dict) for i in listed(f.get('talkIds'))} | {str(i) for i in listed(state.get('externalDialogueIds'))}
        orphans = sorted(int(k) for k in doc['_own'].get('talks', ()) if k in talks and not doc.get('talkOwners', {}).get(k) and k not in filed)
        if orphans:
            out.append({'lines': orphans[:50], 'problem': f'{len(orphans)} 句对话不属于任何事件或事件外对话夹，游戏中不会播放（可能是删除选项后留下的）'})
        awaited = {l['to'] for l in bench_api.event_links(self.store, pid, server)['links']}
        for key in sorted(doc['_own'].get('events', ())):
            row = doc['events'].get(key)
            if not isinstance(row, dict):
                continue
            starts, (rounds, timed) = ids(row.get('talkId')), when(row.get('condition'))
            if not starts:
                event(key, '没有首句对话。')
            for target in starts:
                if str(target) not in talks:
                    event(key, f'的首句对话 {target} 不存在。')
            if int(row.get('type') or 0) in NEEDS_CONDITION and not row.get('condition') and int(key) not in awaited:
                event(key, '没有触发条件，也没有其他剧情引出它，不会自动触发。')
            if timed and not rounds:
                event(key, '的时间条件互相矛盾，永远不会触发。')
            for text in logic().problems('condition', row.get('condition') or [], name[1], name[0]):
                event(key, '：' + text)
            if row.get('effect') and int(row.get('type') or 0) not in NO_LINES and starts:
                event(key, '的事件效果在含有对话时不会执行，请写在对话或选项的 effect 中。')
        import ending_rules
        out += [{'table': 'EndingPartCfg', 'id': n['id'], 'problem': n['problem'], **({'fix': n['fix']} if 'fix' in n else {})} for n in self._call(ending_rules.check, self.store, {'projectId': pid}, server)['notes']]
        seen = {json.dumps(r, ensure_ascii=False, sort_keys=True): r for r in out}
        return {'ok': not seen, 'problems': list(seen.values())[:120], 'total': len(seen)}

    def play(self, mod, event_id, picks=None, gender='男'):
        """Walk through an event the way the game does and report who stands where, plus everything that looks wrong."""
        project, doc = self._load(mod)
        event, girl = self._event_id(doc, event_id), gender in ('女', 'female', 2)
        doc = doc if str(event) in doc['events'] else self._native(doc, event)
        row, name = self._event_row(doc, event), self.names(project['id'], doc)[0]
        own = lambda found: (found[1] if girl and len(found) > 1 else found[0]) if found else None
        present, background, at, shown, notes, seen, picks = {}, 0, own(ids(row.get('talkId'))), [], [], {}, list(picks or [])
        while at and len(shown) < 400:
            talk = doc['talks'].get(str(at))
            if not talk:
                notes.append(f'对话 {at} 不存在，剧情在此中断。')
                break
            seen[at] = seen.get(at, 0) + 1
            if seen[at] > 2:
                notes.append(f'对话 {at} 附近循环播放，没有出口。')
                break
            was, background = background, self._stage_row(doc, talk, present, background)
            who, text = speaker_of(talk), talk.get('content') or ''
            entry = {'id': at, 'speaker': self._person_name(doc, who), 'text': text[:60], 'onStage': {self._person_name(doc, p): AXIS_NAMES.get(axis, '') for p, axis in present.items()}}
            if background and background != was:
                entry['background'] = name('BgCfg', background)
            shown.append(entry)
            if len(text) > 90:
                notes.append(f'对话 {at} 有 {len(text)} 字，超出对话框，宜拆成两句。')
            if who > 0 and who not in present and not talk.get('screenEffect'):
                notes.append(f'对话 {at}：{self._person_name(doc, who)}说话时不在场上（画外音除外应登场）。')
            options = choices(talk)
            if options:
                words = [(doc['options'].get(str(o)) or {}).get('content') or '' for o in options]
                pick = picks.pop(0) if picks else 0
                found = int(pick) if is_number(pick) and 0 <= int(pick) < len(options) else next((n for n, w in enumerate(words) if str(pick) in w), None)
                if found is None:
                    raise AgentError(f'对话 {at} 没有选项“{pick}”。可选：' + '；'.join(f'{n} {w}' for n, w in enumerate(words)) + '。')
                record, entry['choose'] = doc['options'].get(str(options[found])) or {}, words[found]
                if len(options) > 1 and len({json.dumps([(doc['options'].get(str(o)) or {}).get(k) for k in ('talkId', 'effect')]) for o in options}) == 1:
                    notes.append(f'对话 {at} 的选项结果完全相同。')
                if record.get('check') and picks[:1] == ['失败']:
                    picks.pop(0)
                    entry['choose'] += '（失败）'
                    at = own(ids(record.get('talkId2'))) or own(ids(talk.get('nextTalk')))
                    continue
                at = own(ids(record.get('talkId'))) or own(ids(talk.get('nextTalk')))
                continue
            if talk.get('check') and picks[:1] == ['失败']:
                picks.pop(0)
                at = own(ids(talk.get('nextTalk2')))
                continue
            at = own(ids(talk.get('nextTalk')))
        chain = self._chain(doc, event)
        heard = {int(i) for g in (doc.get('audioCues') or {}).get('bgm', []) for i in g.get('talkIds', [])}
        if not any(doc['talks'][str(t)].get('bg') for t in chain):
            notes.append('整个事件没有设置背景，将沿用触发前的画面。')
        if int(row.get('type') or 0) == 520 and not any(t in heard or (doc['talks'][str(t)].get('audio') or 0) > 0 for t in chain):
            notes.append('表白事件没有背景音乐，可用 score_event 配乐。')
        said = [t for t in chain if speaker_of(doc['talks'][str(t)]) > 0]
        if len(said) > 6 and not any(a[1] == 3000 for t in said for a in acts(doc['talks'][str(t)])):
            notes.append('全程没有切换表情。')
        return {'event': row.get('title'), 'lines': shown, 'problems': notes, 'unreached': len(set(chain) - set(seen))}

    # ── lists to choose from ──
    def persons(self, mod, query=None, limit=100):
        _, doc = self._load(mod)
        rows = sorted(({'id': int(k), 'name': r.get('name') or '', 'own': self._own(doc, 'persons', k)} for k, r in doc.get('persons', {}).items() if str(k).lstrip('-').isdigit()), key=lambda r: r['id'])
        rows = [r for r in rows if not query or str(query).casefold() in r['name'].casefold() or str(query) == str(r['id'])]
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
            who = self._speaker(doc, person)
            has, certain = self._faces(doc, who)
            return {'kind': kind, 'person': who, 'items': [{'id': n, 'name': name} for n, name in sorted(has.items()) if word in name.casefold()],
                    **({} if certain else {'note': '该人物的实际表情尚未从游戏中读取，以上并非都有。主要人物小学与中学各有哪些表情见 read_guide(topic="演出")，写了没有的表情时画面显示默认表情。'})}
        if kind == 'dialogue_uses':
            return {'kind': kind, 'items': self._uses()}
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
        return {'kind': kind, 'total': len(rows), 'items': rows[:limit], **({'note': note} if note else {})}

    def commands(self, mod, kind='condition', query=None, limit=24):
        return {'kind': kind, 'items': logic().search(kind, query, limit)}

    def explain(self, mod, kind, rows):
        project, doc = self._load(mod)
        name, exists = self.names(project['id'], doc)
        return {'items': [{'row': r, 'say': logic().say(kind, r, name) if isinstance(r, list) else '', 'problems': logic().problems(kind, [r], exists, name)} for r in rows]}

    def switches(self, mod, query=None):
        import bench_api
        project = self._project(mod)
        rows = bench_api._switch_rows(self.store, self.store.project(project['id']), {}, server)
        uses, out = bench_api.switches(self.store, project['id'], server)['uses'], []
        for k, r in rows.items():
            found = uses.get(k) or []
            if query and str(query) not in str(r.get('name')) and str(query) != k:
                continue
            out.append({'id': int(k), 'name': r.get('name'), 'uses': len(found), 'places': [f"{u['label'] or u['id']}（{u['table']} {u['id']}）" for u in found][:6]})
        return {'switches': out[:120], 'write': '效果：开启 [100, 10, 编号]，关闭 [100, -10, 编号]。条件：已开启 [100, 10, 编号]，未开启 [100, -10, 编号]。'}

    def new_switch(self, mod, name):
        import bench_api
        project = self._writable(mod)[0]
        made = self._call(lambda p: bench_api.new_record(self.store, p, server), {'projectId': project['id'], 'revision': self.store.revision(self.store.project(project['id'])), 'table': 'ToggleCfg', 'name': name})
        return {'id': made['id'], 'name': name}

    # ── records of any table ──
    def _known_table(self, table):
        from gameplay_features import PACKED
        known = {**PACKED, **(self.store.catalog().get('schemas') or {})}
        if table not in SIDE and table not in known and not self.store.catalog_rows(table):
            raise AgentError(f'没有名为 {table} 的配置表。' + (near(table, known, 3, .5) or '用 describe_table 查看全部。'))
        return table

    def _story_table(self, table, instead):
        if table in STORY:
            raise AgentError(f'{table} 请用剧情工具修改：{instead}。')
        return self._known_table(table)

    def describe_table(self, mod, name=None):
        """Without a name: the tables the game reads. With one: what every field means and which table its numbers refer to."""
        if not name:
            from gameplay_features import PACKED
            schemas = {**PACKED, **(self.store.catalog().get('schemas') or {})}
            rows = [{'name': k, 'label': v.get('label'), 'category': v.get('category')} for k, v in schemas.items() if isinstance(v, dict)]
            return {'tables': sorted(rows, key=lambda r: (str(r['category'] or ''), r['name'])), 'note': '对话、选项、事件请用剧情工具；其他表用 read_table 读取、save_records 修改。'}
        project = self._project(mod)
        data = self._call(self.store.table, project['id'], self._known_table(name))
        schema, rows = data.get('schema') or {}, data.get('rows') or {}
        keys = ('name', 'label', 'type', 'description', 'default', 'required', 'range', 'choices', 'editorType')
        return {'table': data.get('name', name), 'label': schema.get('label'), 'category': schema.get('category'), 'fields': [{k: f.get(k) for k in keys if f.get(k) not in (None, '', False)} for f in schema.get('fields', []) if isinstance(f, dict) and not f.get('hidden')],
                'ownRows': len(data.get('localIds', [])), 'totalRows': len(rows), **({'example': next(iter(rows.values()))} if rows else {}), 'note': 'editorType 为 Condition 或 Effect 的字段按 list_commands 的写法填写；range 表示填另一张表的编号。'}

    def table(self, mod, name, wanted=None, query=None, own_only=True, limit=50):
        project = self._project(mod)
        data = self._call(self.store.table, project['id'], self._known_table(name))
        rows, local = data.get('rows', {}), {str(v) for v in data.get('localIds', [])}
        keys = [str(i) for i in wanted] if wanted else [k for k in rows if not own_only or k in local]
        found = [rows[k] for k in keys if k in rows and (not query or str(query).casefold() in str(rows[k]).casefold())]
        return {'table': data.get('name', name), 'total': len(found), 'rows': found[:limit], 'fields': [f.get('name') for f in data.get('schema', {}).get('fields', []) if isinstance(f, dict)]}

    def usages(self, mod, table, ident):
        import bench_api
        return self._call(bench_api.usages, self.store, self._project(mod)['id'], self._known_table(table), ident, server)

    def save_records(self, mod, records):
        """Rows of several tables in one save. New rows are written as "new:key" and may be referred to by that key."""
        project, doc = self._writable(mod)
        pid, tables, numbers, there = project['id'], {}, {}, {}
        for table, rows in records.items():
            self._story_table(table, 'create_events、add_lines、edit_line、set_options、update_event')
            if not isinstance(rows, dict):
                raise AgentError(f'{table} 应为 {{编号或 new:代号: {{字段: 值}}}}。')
            there[table] = self._side(pid, table) if table in SIDE else self._rows(pid, table)
            for key, row in rows.items():
                if not isinstance(row, dict) or not row:
                    raise AgentError(f'{table} 的 {key} 应为 {{字段: 值}}，至少写一个字段。')
                if not is_number(key):
                    name, wish = 'new:' + str(key).removeprefix('new:'), row.get('id')
                    taken = {**there[table], **dict.fromkeys(map(str, numbers.values()), {})}
                    if name not in numbers:
                        numbers[name] = int(wish) if is_number(wish) and int(wish) > 0 and str(int(wish)) not in taken else int(self.store.record_ids.allocate(table, taken))

        def swap(value):
            if isinstance(value, str) and value.startswith('new:'):
                if value not in numbers:
                    raise AgentError(f'“{value}”没有在本次 set 中新建。')
                return numbers[value]
            return [swap(v) for v in value] if isinstance(value, list) else {k: swap(v) for k, v in value.items()} if isinstance(value, dict) else value
        new = {(table, str(numbers['new:' + str(k).removeprefix('new:')])) for table, rows in records.items() for k in rows if not is_number(k)}
        names = self.names(pid, doc, new)
        for table, rows in records.items():
            schema = {} if table in SIDE else {f['name']: f for f in self.store.table_schema(table, there[table]).get('fields', [])}
            sample = next((r for r in self.store.catalog_rows(table).values() if isinstance(r, dict)), {}) if table not in SIDE else {}
            out, base = {}, {}
            for key, given in rows.items():
                ident, given = int(key) if is_number(key) else numbers['new:' + str(key).removeprefix('new:')], swap(given)
                wrong = [f for f in given if schema and f not in schema and f not in sample and f != 'id']
                if wrong:
                    raise AgentError(f'{table} 没有字段 {SEVERAL(wrong)}。' + near(wrong[0], schema, 3, .3) + f'全部字段：{SEVERAL(schema)}。')
                for field, value in given.items():
                    self._fits(table, field, value, sample.get(field), schema.get(field) or {})
                    editor = (schema.get(field) or {}).get('editorType')
                    if editor in ('Condition', 'Effect'):
                        self._checked(editor.lower(), value, names, f'{table} {key} 的 {field} ')
                old = there[table].get(str(ident))
                fresh = {} if old else {f: [] if isinstance(v, list) else '' if isinstance(v, str) else 0 if isinstance(v, (int, float)) else None for f, v in sample.items()}
                out[str(ident)] = {**fresh, **clone(old or {}), **given, 'id': ident}
                if old:  # what the window saves in the meantime is joined with this, not overwritten
                    base[str(ident)] = clone(old)
            tables[table] = {'set': out, 'remove': [], 'base': base}
        return self._save_tables(pid, tables, {'ids': numbers} if numbers else {})

    @staticmethod
    def _fits(table, field, value, like, spec):
        kind, plain = str(spec.get('type') or '').lower(), lambda v: 'list' if isinstance(v, list) else 'text' if isinstance(v, str) else 'number' if isinstance(v, (int, float)) and not isinstance(v, bool) else 'other'
        wanted = 'list' if kind.startswith('list') else 'text' if kind == 'string' else 'number' if kind in ('int', 'float', 'double', 'long') else plain(like) if like is not None else None
        if value is not None and wanted in ('list', 'text', 'number') and plain(value) != wanted:
            raise AgentError(f'{table}.{field} 的类型不对，应为{ {"list": "数组", "text": "文字", "number": "数字"}[wanted] }' + (f'，例如 {json.dumps(like, ensure_ascii=False)[:120]}' if like not in (None, '', []) else '') + '。')

    def delete_records(self, mod, remove):
        project = self._writable(mod)[0]
        pid, tables, notes = project['id'], {}, []
        import bench_api
        for table, gone in remove.items():
            self._story_table(table, 'delete_event、delete_lines')
            local = self._side(pid, table) if table in SIDE else self.store.editing_rows(self.store.project(pid), table)
            tables[table] = {'set': {}, 'remove': []}
            for value in listed(gone):
                ident = str(number(value, f'{table} 要删除的编号'))
                if ident not in local:
                    raise AgentError(f'{table} 中没有本模组的记录 {ident}。只能删除本模组新增或修改过的记录。')
                tables[table]['remove'].append(ident)
                used = self._call(bench_api.usages, self.store, pid, table, ident, server)['usages'] if table not in SIDE else []
                if used:
                    notes.append(f'{bench_api.label(local[ident]) or ident} 仍被 {len(used)} 处引用：' + '；'.join(' '.join(filter(None, (u.get('label') or str(u.get('id') or ''), u.get('field')))) or u.get('text', '') for u in used[:4]))
        return self._save_tables(pid, {t: v for t, v in tables.items() if v['remove']}, {'deleted': {t: v['remove'] for t, v in tables.items()}}, notes)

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
                out.append({'file': str(item.get('file')), 'error': getattr(error, 'message', None) or str(error)})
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
        raw = path.read_bytes()
        if kind in ('music', 'sound', 'ambient'):
            got = call(self.store.audio_import, fileName=path.name, name=name, type=1 if kind == 'music' else 2)
            return {'as': kind, 'id': got.get('id'), 'reused': bool(got.get('reused'))}
        try:
            raw = art_kit.icon_file(raw, kind) if kind in ('icon', 'action_icon') else art_kit.fitted(raw, (2560, 1440) if kind in ('background', 'cg') else None, kind == 'portrait' if item.get('cut_out') is None else item['cut_out'])
        except ValueError as error:
            raise AgentError(str(error)) from error
        size = lambda got: {'url': got['url'], 'size': [got['width'], got['height']]}
        if kind in ('background', 'cg'):
            got = call(self.store.import_image, kind=kind, name=name)
            return {'as': kind, 'id': got.get('id') or got.get('bgId') or got.get('cgId') or got.get('recordId'), **size(got)}
        if kind == 'portrait':
            person = self._speaker(doc, item['person']) if item.get('person') not in (None, '') else None
            face, has = item.get('expression'), {} if person is None else self._faces(doc, person)[0]
            slot = 0 if face in (None, '') else number(face, '表情编号', 0, 99) if is_number(face) else next((n for n, v in has.items() if v == face), FACES.index(face) if face in FACES else None)
            if slot is None:  # an expression with a name of its own
                slot = next(n for n in range(len(FACES), 100) if n not in has)
            outfit, got = self._outfit(pid, person, item['outfit']) if person and item.get('outfit') not in (None, '') else 0, {}
            for grade in {'小学': [1], '中学': [2]}.get(item.get('stage'), [1, 2]):
                got = call(self.store.import_image, kind='portrait', name=str(face) if slot and not is_number(face) else FACES[slot] if slot and slot < len(FACES) else name, personId=person, faceId=slot, cloth=outfit, grade=grade, gender={'男': 1, '女': 2}.get(item.get('gender'), 2))
                person = int(got.get('personId') or person)
            doc.pop('_faces', None)
            return {'as': kind, 'person': person, 'expression': slot, 'outfit': outfit, **size(got)}
        into = item.get('into')
        spot = self._spot(pid, into) if into else None
        got = {'as': kind, **size(call(self.store.import_field_image))}
        if kind == 'avatar':
            got['avatarId'] = int(self.store.record_ids.allocate('KZoneAvatarCfg', self._rows(pid, 'KZoneAvatarCfg')))
            self._save_tables(pid, {'KZoneAvatarCfg': {'set': {str(got['avatarId']): {'id': got['avatarId'], 'type': 0, 'state': 0, 'name': name, 'icon': got['url']}}, 'remove': []}}, {})
        if spot:
            self._save_tables(pid, spot(got['url']), {})
            got['into'] = into
        return got

    def _spot(self, pid, into):
        """Where in a record a picture belongs, e.g. field "url.0". Checked before the file is copied into the mod."""
        table, ident, steps = self._known_table(str(into.get('table'))), str(into.get('id')), str(into.get('field') or '').split('.')
        rows = self._rows(pid, table)
        known = {f['name'] for f in self.store.table_schema(table, rows).get('fields', [])}
        if ident not in rows:
            raise AgentError(f'into 无效：{table} 中没有编号 {ident}。')
        if steps[0] not in known and steps[0] not in rows[ident]:
            raise AgentError(f'into 无效：{table} 没有字段 {steps[0] or "（未填写 field）"}。' + near(steps[0], known, 3, .3))

        def put(url):
            row = clone(self._rows(pid, table)[ident])
            spot = row
            for step in steps[:-1]:
                spot = spot[int(step)] if isinstance(spot, list) else spot.setdefault(step, {})
            last = steps[-1]
            if isinstance(spot, list):
                spot += [''] * (int(last) + 1 - len(spot))
                spot[int(last)] = url
            else:
                spot[last] = [url, *spot[last][1:]] if isinstance(spot.get(last), list) else url
            return {table: {'set': {ident: row}, 'remove': []}}
        return put

    # ── people ──
    PERSON = {'id': 0, 'note': '', 'name': '新人物', 'nicknames': ['', ''], 'init': [0], 'birthday': [1995, 9, 1], 'gender': 2, 'introduction': '', 'telephone': '', 'clickAudio': 0, 'kzoneHeadId': 0, 'url': [], 'urlParm': [], 'bubbleParm': [], 'url2': [], 'urlParm2': [], 'bubbleParm2': [], 'l2d': [], 'l2dParm': [], 'l2d2': [], 'l2dParm2': []}
    GROWTH = {'attr': [15, 15, 15], 'grow': [[2 + i, 2 + i, 1 + round(i / 2)] for i in range(12)], 'personalitys': [10, 0, 10, 0, 10, 0, 0, 10], 'speciality': 0, 'trait': 0, 'minigame': 0, 'state': [], 'focusAttrId': 1, 'order': 0, 'className': [-1, -1, -1, -1], 'studyRank': [3, 15, 25], 'ItemPref': [[i + 1, 0] for i in range(11)], 'examRank': [], 'items': []}
    TRAITS = ('外向', '开放', '感性', '随性')  # each against its opposite: 内向, 务实, 理性, 上进

    def save_person(self, mod, person=None, **given):
        """A character with everything the person page holds, in one call. What is not mentioned stays."""
        project, doc = self._writable(mod)
        pid, rows = project['id'], self._rows(project['id'], 'PersonCfg')
        ident = self._speaker(doc, person) if person not in (None, '') else int(self.store.record_ids.allocate('PersonCfg', rows))
        if ident < 0:
            raise AgentError('旁白不是人物，没有可设置的资料。')
        row = clone(rows.get(str(ident)) or {**self.PERSON, 'id': ident})
        day = given.get('birthday')
        if day is not None and not (isinstance(day, list) and len(day) == 3 and all(is_number(v) for v in day) and 1900 < int(day[0]) < 2014 and 1 <= int(day[1]) <= 12 and 1 <= int(day[2]) <= 31):
            raise AgentError(f'birthday 应为 [年, 月, 日]，例如 [1995, 6, 21]，与主角同年级的人物都是 1995 年：{day!r}。')
        for key in ('name', 'introduction', 'telephone', 'birthday'):
            if key in given:
                row[key] = given[key]
        if 'gender' in given:
            row['gender'] = {'男': 1, '男生': 1, 'male': 1, '1': 1, '女': 2, '女生': 2, 'female': 2, '2': 2}.get(str(given['gender']).strip().lower())
            if row['gender'] is None:
                raise AgentError(f'gender 可写“男”或“女”：{given["gender"]!r}。')
        nick = [*(row.get('nicknames') or []), '', '']
        row['nicknames'] = [given.get('nickname', nick[0]), given.get('love_nickname', nick[1])]
        if 'social' in given:
            code = {'不可社交': 0, '可社交': 2, '仅男主角': 3, '仅女主角': 4}.get(given['social'], given['social'])
            if code not in (0, 2, 3, 4):
                raise AgentError('social 可写：不可社交、可社交、仅男主角、仅女主角。')
            row['init'] = [code, *(row.get('init') or [0])[1:]]
        tables, growth = {'PersonCfg': {'set': {str(ident): row}, 'remove': []}}, self._rows(pid, 'PersonGrowCfg')
        if {'grow_like', 'start', 'grow', 'personality', 'gifts', 'speciality', 'trait', 'focus'} & set(given) or (row.get('init') or [0])[0] in (2, 3, 4) and str(ident) not in growth:
            like = growth.get(str(self._speaker(doc, given['grow_like']))) if given.get('grow_like') else None
            tables['PersonGrowCfg'] = {'set': {str(ident): self._growth(pid, {**clone(growth.get(str(ident)) or like or self.GROWTH), 'id': ident}, given)}, 'remove': []}
        if given.get('space'):
            words = {'signature': 'desc', 'nickname': 'name', **{k: k for k in ('desc', 'name', 'hometown', 'living', 'job', 'school', 'bgm', 'theme', 'isVip')}}
            wrong = [k for k in given['space'] if k not in words]
            if wrong:
                raise AgentError(f'space 没有“{SEVERAL(wrong)}”。可用：{SEVERAL(words)}。')
            space = self._rows(pid, 'KZoneProfileCfg').get(str(ident)) or {'icon': 0, 'name': row['name'], 'desc': '', 'marriage': ['单身', '恋爱中'], 'hometown': '鹅城', 'living': '鹅城', 'job': '学生', 'school': '鹅城小学', 'isVip': 0, 'theme': 1, 'bgm': 0, 'font': 101, 'fontColor': 201, 'fontSize': 40}
            tables['KZoneProfileCfg'] = {'set': {str(ident): {**clone(space), **{words[k]: v for k, v in given['space'].items()}, 'id': ident}}, 'remove': []}
        if given.get('outfits'):
            now = clone(self._side(pid, 'PersonOutfitCfg').get(str(ident)) or {})
            now['slots'] = {**(now.get('slots') or {}), **{str(number(slot, 'outfits 的服装编号', 0, 9)): {**((now.get('slots') or {}).get(str(slot)) or {}), 'name': str(name)} for slot, name in given['outfits'].items()}}
            tables['PersonOutfitCfg'] = {'set': {str(ident): {**now, 'id': ident}}, 'remove': []}
        result = self._save_tables(pid, tables, {'person': ident, 'name': row['name']})
        if given.get('portraits'):
            result['portraits'] = self.import_assets(mod, [{'as': 'portrait', 'person': str(ident), **p} for p in given['portraits']])['items']
        return result

    def _growth(self, pid, grow, given):
        for key, field in (('start', 'attr'), ('grow', 'grow')):
            if key in given:
                grow[field] = given[key]
        if 'personality' in given:  # -20 … 20 for each pair; the pairs that are not mentioned stay
            wrong = [k for k in given['personality'] if k not in self.TRAITS]
            if wrong:
                raise AgentError(f'personality 没有“{SEVERAL(wrong)}”。可写 {SEVERAL(self.TRAITS)}，-20 至 20，负数为相反的一面（内向、务实、理性、上进）。')
            flat = [*(grow.get('personalitys') or []), *[0] * 8][:8]
            for word, v in given['personality'].items():
                at, v = self.TRAITS.index(word) * 2, number(v, f'personality 的{word}', -20, 20)
                flat[at:at + 2] = [max(0, v), max(0, -v)]
            grow['personalitys'] = flat
        if 'gifts' in given:
            tags, taste = self.store.catalog_rows('ItemTagCfg'), {'最爱': 2, '喜欢': 1, '普通': 0, '不喜欢': -1}
            by, pref = {(r.get('name') or ''): int(k) for k, r in tags.items()}, {int(k): v for k, v in grow.get('ItemPref') or []}
            for tag, v in given['gifts'].items():
                found = int(tag) if is_number(tag) else by.get(tag)
                if found is None:
                    raise AgentError(f'没有名为“{tag}”的礼物分类。可用：{SEVERAL(list(by)[:14])}。')
                if v not in taste and v not in taste.values():
                    raise AgentError(f'礼物喜好可写：{SEVERAL(taste)}。')
                pref[found] = taste.get(v, v)
            grow['ItemPref'] = sorted(([k, v] for k, v in pref.items()), key=lambda x: (-x[1], x[0]))
        for key, field, table, label in (('speciality', 'speciality', 'TraitsCfg', '特质'), ('trait', 'trait', 'TraitsCfg', '特质'), ('focus', 'focusAttrId', 'PersonAttrCfg', '属性')):
            if key in given:
                grow[field] = self._named(pid, table, given[key], label) if given[key] else 0
        return grow

    # ── phone ──
    def save_messages(self, mod, sender, messages, condition=None, root=None):
        """A text message conversation: strings or {text, effect} from the sender, {replies: [...]} for the player's choices."""
        project, doc = self._writable(mod)
        pid, names, who = project['id'], self.names(project['id'], doc), self._speaker(doc, sender)
        if who <= 0:
            raise AgentError('sender 应为人物。')
        local, rows = self.store.editing_rows(self.store.project(pid), 'PhoneMsgCfg'), self._rows(pid, 'PhoneMsgCfg')
        if root is not None:
            root = number(root, 'root')
            if str(root) not in rows or root % 100 != 1:
                raise AgentError(f'root 应为一段短信的第一条（编号以 01 结尾）：{root}。用 read_table(name="PhoneMsgCfg") 查看。')
        old = local.get(str(root)) or rows.get(str(root)) or {}
        root = root or int(self.store.record_ids.allocate('PhoneMsgCfg', rows))
        made = {}

        def new(role, item, option=None):
            item = {'text': item} if isinstance(item, str) else item
            wrong = sorted(set(item) - {'text', 'effect', 'then', 'option'}) if isinstance(item, dict) else ['内容']
            if wrong or not isinstance(item.get('text'), str) or not item['text'].strip():
                raise AgentError(f'短信无法识别：{json.dumps(item, ensure_ascii=False)[:80]}。对方的短信写文字或 {{"text", "effect"}}，主角的回复写 {{"replies": [{{"text", "effect", "then": […]}}]}}。')
            ident = root + len(made)
            if ident // 100 != root // 100:
                raise AgentError('一段短信最多 99 条，请拆成多段。')
            made[str(ident)] = {'id': ident, 'role': role, 'content': item['text'], 'next': [], 'option': option, 'cond': [], 'effect': self._checked('effect', item.get('effect'), names, f'短信“{item["text"][:10]}”的 effect ')}
            return ident

        def chain(items, tails):
            for item in items if isinstance(items, list) else [items]:
                if isinstance(item, dict) and 'replies' in item:
                    if not tails:
                        raise AgentError('短信的第一条应由对方发送。')
                    if not isinstance(item['replies'], list) or not 1 <= len(item['replies']) <= 3:
                        raise AgentError(f'主角的回复应为一至三个选择，共写了 {len(item["replies"]) if isinstance(item["replies"], list) else 0} 个。')
                    starts, ends = [], []
                    for reply in item['replies']:
                        ident = new(PROTAGONIST, reply, reply.get('option') if isinstance(reply, dict) else None)
                        starts.append(ident)
                        ends += chain(reply.get('then') or [], [ident]) if isinstance(reply, dict) else [ident]
                    for t in tails:
                        made[str(t)]['next'] = starts
                    tails = ends
                else:
                    ident = new(who, item)
                    for t in tails:
                        made[str(t)]['next'] = [ident]
                    tails = [ident]
            return tails
        if not messages:
            raise AgentError('messages 至少需要一条短信。')
        chain(messages, [])
        made[str(root)]['cond'] = self._checked('condition', condition, names, 'condition ') if condition is not None else clone(old.get('cond') or [])
        gone = [k for k in local if k.isdigit() and int(k) // 100 == root // 100 and k not in made]
        return self._save_tables(pid, {'PhoneMsgCfg': {'set': made, 'remove': gone, 'base': {k: clone(rows[k]) for k in made if k in rows}}}, {'root': root, 'count': len(made), **({} if made[str(root)]['cond'] else {'note': f'没有发送条件，不会自动发送。请写 condition，例如 [[3, 1, 事件]]，或剧情刚结束就收到的 [[3, 30, 该事件的一句]]；再次保存时写 root={root}。'})})

    def save_post(self, mod, by, text, post=None, **given):
        """A 企鹅空间 post (or a blog when it has a title) with comments, replies and choices for the player.

        A post that is there already keeps whatever is not mentioned."""
        project, doc = self._writable(mod)
        pid, names, rows = project['id'], self.names(project['id'], doc), self._rows(project['id'], 'KZoneContentCfg')
        if post is not None:
            ident = number(post, 'post')
            if str(ident) not in rows:
                raise AgentError(f'找不到动态 {ident}。用 read_table(name="KZoneContentCfg") 查看。')
        else:
            ident = next(i for i in range(9930001, 9999999) if str(i) not in rows) if given.get('title') else int(self.store.record_ids.allocate('KZoneContentCfg', rows))
        author, notes = self._speaker(doc, by), {}
        row = {'id': ident, 'role': author, 'title': '', 'content': '', 'imgs': [], 'thumbs': [], 'comments': [], 'options': [], 'cond': [], 'thumbCnt': 0, 'visitCnt': 0, **clone(rows.get(str(ident)) or {})}
        row.update(role=author, content=str(text))

        def write(items, parent, up):
            pairs, picks = [], []
            for c in items or []:
                wrong = sorted(set(c) - {'by', 'text', 'after', 'choice', 'effect', 'condition', 'replies'}) if isinstance(c, dict) else ['内容']
                if wrong or not str(c.get('text') or '').strip():
                    raise AgentError(f'评论无法识别：{json.dumps(c, ensure_ascii=False)[:80]}。应为 {{"by", "text", "after": 秒, "choice", "effect", "replies": […]}}。')
                if len(notes) >= 99:
                    raise AgentError('一条动态最多 99 条评论。')
                ident_c, who = ident * 100 + len(notes) + 1, self._speaker(doc, c.get('by', '主角'))
                mine = notes[str(ident_c)] = {'id': ident_c, 'roles': [who, up if parent else author if c.get('choice') else -1], 'parent': parent, 'content': str(c['text']), 'comments': [], 'options': [], 'effect': self._checked('effect', c.get('effect'), names, '评论的 effect '), 'condition': self._checked('condition', c.get('condition'), names, '评论的 condition '), 'personality': []}
                mine['comments'], mine['options'] = write(c.get('replies'), parent or ident_c, who)
                picks.append(ident_c) if c.get('choice') else pairs.append([ident_c, number(c.get('after', 0), '评论的 after（秒）')])
            return pairs, picks
        gone = []
        if 'comments' in given:
            row['comments'], row['options'] = write(given['comments'], 0, -1)
            gone = [k for k in self.store.editing_rows(self.store.project(pid), 'KZoneCommentCfg') if k.isdigit() and int(k) // 100 == ident and k not in notes]
        if 'title' in given:
            row['title'] = str(given['title'])
        if 'pictures' in given:
            row['imgs'] = listed(given['pictures'])
            loose = [i for i in map(str, row['imgs']) if re.search(r'\.(png|jpe?g|webp|gif|bmp)$', i, re.I) and not i.lower().startswith('mods')]
            if loose:  # a file of this computer is not in the mod: the game would show nothing
                raise AgentError(f'图片“{loose[0]}”不在模组中。请先用 import_assets 导入（as 写 picture），再在 pictures 中写返回的 url。')
        if 'likes' in given:
            row['thumbs'] = [[self._speaker(doc, p), 0] for p in listed(given['likes'])]
        if 'condition' in given:
            row['cond'] = self._checked('condition', given['condition'], names, 'condition ')
        if 'views' in given:
            row['visitCnt'] = number(given['views'], 'views')
        said = self._rows(pid, 'KZoneCommentCfg') if notes else {}
        return self._save_tables(pid, {'KZoneContentCfg': {'set': {str(ident): row}, 'remove': [], 'base': {str(ident): clone(rows[str(ident)])} if str(ident) in rows else {}}, 'KZoneCommentCfg': {'set': notes, 'remove': gone, 'base': {k: clone(said[k]) for k in notes if k in said}}}, {'post': ident, 'commentIds': [int(k) for k in notes]})

    # ── order in the workshop ──
    def _stuck(self, pid, events, result):
        """Say so when one of these events now waits for something that can never come."""
        import mod_check
        found = mod_check.stuck(self.store, pid, server)
        said = [f'“{title}”{found[str(e)]}' for e in events if str(e) in found for title in [self.names(pid, self._load(pid)[1])[0]('EvtCfg', e)]]
        if said:
            result['problems'] = [*said, *result.get('problems', [])]
        return result

    def order_events(self, mod, events):
        """One after the other: each event waits for the one before it, and no longer for others of this list."""
        draft = self._draft(mod)
        doc = draft.doc
        chain = [self._event_id(doc, e) for e in listed(events)]
        if len(chain) < 2 or len(set(chain)) != len(chain):
            raise AgentError('events 按先后写至少两个不同的事件。')
        alien = next((e for e in chain if str(e) not in doc['events'] or not self._own(doc, 'events', e)), None)
        if alien:
            raise AgentError(f'{alien} 是原版事件。请先用 adopt_original 放进模组，或只排列本模组的事件。')
        inside, notes = set(chain), []
        for before, event in zip([None, *chain], chain):
            row = draft.row('events', event)
            rows = [c for c in row.get('condition') or [] if c != ALWAYS and not (c[:2] in ([3, 1], [3, -1]) and inside & {int(v) for v in c[2:4] if is_number(v)})]
            rows += [[3, 1, before]] if before else []
            code = int(row.get('type') or 0)
            if code in NEEDS_CONDITION and not rows:
                rows = [list(ALWAYS)]
                notes.append(f'“{row.get("title")}”没有其他触发条件，已设为随时可触发，请用 update_event 补上 time。')
            row['condition'] = self._own_terms(code, row.get('npc'), rows)
        result = self._save(draft, {'order': [{'id': e, 'title': doc['events'][str(e)].get('title')} for e in chain]})
        return self._noted(notes, self._stuck(draft.id, chain, result))

    def organize(self, mod, storylines=None, events=None):
        """Storylines get the named events added; `only` makes the list complete. States and notes change one by one."""
        project, doc = self._writable(mod)
        pid, tables = project['id'], {}
        folders = clone(self._side(pid, 'EventFolderCfg'))
        for line in storylines or []:
            if not isinstance(line, dict) or not str(line.get('name') or '').strip():
                raise AgentError('storylines 每项应为 {"name": 剧情线名称, "events": [事件]}。')
            f = folders[self._storyline(folders, str(line['name']).strip())]
            if 'events' in line:
                wanted = list(dict.fromkeys(self._event_id(doc, e) for e in listed(line['events'])))
                for other in folders.values():
                    other['events'] = [e for e in other.get('events') or [] if e not in wanted or other is f]
                f['events'] = wanted if line.get('only') else [*[e for e in f.get('events') or [] if e not in wanted], *wanted]
            f.update({a: line[a] for a in ('note', 'color') if a in line})
            if line.get('rename'):
                f['name'] = str(line['rename'])
        if storylines:
            tables['EventFolderCfg'] = {'set': folders, 'remove': []}
        if events:
            now, notes = self._side(pid, 'EventNoteCfg'), {}
            for key, given in events.items():
                if not isinstance(given, dict) or set(given) - {'state', 'note'}:
                    raise AgentError('events 应为 {事件: {"state", "note"}}。')
                ident = self._event_id(doc, key)
                notes[str(ident)] = {**(notes.get(str(ident)) or now.get(str(ident)) or {}), 'id': ident, **({'state': self._state(given['state'])} if 'state' in given else {}), **({'note': str(given['note'])} if 'note' in given else {})}
            tables['EventNoteCfg'] = {'set': notes, 'remove': []}
        if not tables:
            raise AgentError('请写明 storylines 或 events。')
        return self._save_tables(pid, tables, {'storylines': [{'name': f['name'], 'events': len(f.get('events') or [])} for f in folders.values()]})

    # ── dialogues outside events (gifts, idle chats, minigame openings, CG memories…) ──
    def external_dialogues(self, mod):
        import external_dialogues
        data = self._call(external_dialogues.load, self.store, self._project(mod)['id'], server)
        out = []
        for key, folder in data['folders'].items():
            if not isinstance(folder, dict):
                continue
            lines = ids(folder.get('talkIds'))
            text = (data['talks'].get(str(lines[0])) or {}).get('content') or '' if lines else ''
            out.append({'folder': key, 'name': folder.get('name'), 'lines': len(lines), 'firstLine': lines[0] if lines else None, 'firstText': text[:60],
                        'uses': [{'kind': u.get('kind'), 'recordId': u.get('recordId'), **{k: u[k] for k in ('npc', 'item', 'level', 'answer', 'gender') if k in u}} for u in listed(folder.get('uses')) if isinstance(u, dict)]})
        filed = {str(i) for f in data['folders'].values() if isinstance(f, dict) for i in listed(f.get('talkIds'))}
        return {'folders': out, 'unfiledLines': len(set(data['talks']) - filed)}

    def _uses(self):
        import external_usages

        def needs(d):
            fields = '；params 可写：' + SEVERAL(d['fields']) if d['fields'] else ''
            return {'gift': 'npc（收礼人）、item（礼物）、giftMode（0 交付礼物并播放，1 仅播放）', 'mini': 'npc（已绑定小游戏的人物）、level（第 1 至 5 关）', 'answer': 'recordId（输入题编号）、answer（精确匹配的答案）'}.get(d['shape']) or f'recordId（已有配置编号{"，不填则新建" if d.get("create") else ""}）{fields}'
        return [{'kind': d['kind'], 'label': d['label'], 'help': d.get('help'), 'needs': needs(d)} for d in external_usages.DEFINITIONS if not d.get('disabled')]

    def create_external_dialogue(self, mod, name, lines, uses=None):
        """Lines that belong to no event, together with the places where the game plays them."""
        import external_dialogues
        self._check_lines(lines)
        if any(s.get('options') for s in lines):
            raise AgentError('事件外对话不支持选项分支，请写成连续对话。')
        draft = self._draft(mod)
        doc, block, bound = draft.doc, self._new_event_id(draft), []
        for use in uses or []:
            bound.append(self._use(draft, use))
        first, order = self._write(draft, block, lines, self.names(draft.id, doc))
        self._stand(doc, first, set(order))
        self._close(draft, order)
        draft.after(None, order)
        folder = 'ai-' + uuid.uuid4().hex[:12]
        draft.outside[folder] = {'name': str(name).strip()[:120], 'talkIds': order, 'uses': [{**u, 'entryId': first} for u in bound], 'sequence': False}
        result = self._save(draft, {'folder': folder, 'lineIds': order})
        saved = self._call(external_dialogues.load, self.store, draft.id, server, True)['folders'].get(folder) or {}
        result['uses'] = [{'kind': u.get('kind'), 'recordId': u.get('recordId')} for u in listed(saved.get('uses')) if isinstance(u, dict)]
        return result

    def _use(self, draft, given):
        """Where the game plays a dialogue. Refused while something is missing: it would be saved and never heard."""
        import external_usages
        known = {d['kind']: d for d in external_usages.DEFINITIONS if not d.get('disabled')}
        if not isinstance(given, dict) or given.get('kind') not in known:
            raise AgentError('uses 每项应为 {"kind": …}。可用的 kind：' + '、'.join(f'{k}（{d["label"]}）' for k, d in known.items()) + '。各项需要的内容见 list_assets(kind="dialogue_uses")。')
        kind, shape = known[given['kind']], known[given['kind']]['shape']
        use = {**clone(given), 'id': uuid.uuid4().hex, 'gender': given.get('gender', 'both')}
        missing = [k for k in {'gift': ('npc', 'item'), 'mini': ('npc', 'level'), 'answer': ('recordId', 'answer')}.get(shape, () if kind.get('create') else ('recordId',)) if given.get(k) in (None, '')]
        if missing:
            raise AgentError(f'“{kind["label"]}”缺少 {SEVERAL(missing)}。')
        if use['gender'] not in ('both', 'male', 'female'):
            raise AgentError('gender 可写 both、male、female。')
        if given.get('npc') not in (None, ''):
            use['npc'] = self._speaker(draft.doc, given['npc'])
        if shape == 'gift' and not (is_number(given['item']) and str(int(given['item'])) in self._rows(draft.id, 'BookCfg')):
            use['item'] = self._named(draft.id, 'ItemCfg', given['item'], '物品')
        for key in ('recordId', 'level', 'item'):
            if is_number(use.get(key)):
                use[key] = int(use[key])
        if 'recordId' in use and str(use['recordId']) not in self._rows(draft.id, kind['table']):
            raise AgentError(f'“{kind["label"]}”的 recordId {use["recordId"]} 不存在，请从 {kind["table"]} 中选择。')
        return use

    # ── whole mods ──
    def create_mod(self, name, copy_from=None):
        """A new empty local mod, or a local copy of an existing one (subscribed mods included)."""
        made = self._call(self.store.duplicate, self._project(copy_from)['id'], str(name).strip()) if copy_from else self._call(self.store.create, str(name).strip())
        return {'created': True, 'mod': {'id': made.get('id'), 'name': made.get('name')}}

    def backup(self, mod):
        result = self._call(self.store.backups.create, {'projectId': self._project(mod)['id'], 'kind': 'manual', 'requestId': uuid.uuid4().hex})
        return {'backup': result.get('path'), 'createdAt': result.get('createdAt')}

    def json_file(self, mod, path=None, text=None, confirm_overwrite=False, start=0):
        """Last resort for anything the other tools do not cover: list, read, or replace one of the mod's JSON files."""
        project = self._project(mod)
        if not path:
            return self._call(self.store.json_files, project['id'])
        source = self._call(self.store.json_source, {'projectId': project['id'], 'path': path})
        if text is None:
            whole = source['text']
            return {'path': source['path'], 'text': whole[start:start + TEXT_LIMIT], 'valid': source['analysis'].get('valid'), **({'start': start, 'length': len(whole), 'note': f'文件较长，只返回了从 {start} 起的 {TEXT_LIMIT} 个字符。继续读取请写 start={start + TEXT_LIMIT}；查看部分内容用 read_table 或 get_event 更合适。'} if start or len(whole) > TEXT_LIMIT else {})}
        if confirm_overwrite is not True:
            raise AgentError('写入会整体替换这个文件。确认内容完整无误后，传 confirm_overwrite=true 再执行。', code='confirm_required')
        result = self._call(self.store.json_save, {'projectId': project['id'], 'path': path, 'text': str(text), 'revision': source['revision'], 'bom': source.get('bom')})
        return {'saved': True, 'path': result['path'], 'valid': result['analysis'].get('valid')}
