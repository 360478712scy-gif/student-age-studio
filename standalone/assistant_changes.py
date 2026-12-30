"""What the assistant's tools write into a mod: known before it reaches the disk, kept so that it can be taken back.

Every write into a mod goes through StudioStore.commit. While one of the tools runs, its thread carries a Step, and
commit shows that Step the old and the new bytes first. If the write would remove rows or empty their content, nothing
is written at all: the call ends with Loss, the author is asked, and the same call runs again with exactly these losses
allowed. What does get written goes into the Ledger of the answer, row by row, so that the author's own saves in
between never count as the assistant's.
"""
import json
import re
import threading
from collections import Counter
from contextlib import contextmanager, suppress

SIDE = 'StudentAgeStudio/'
PLANS = SIDE + 'outlines.json'
DEEP = '\x1f'  # between the two levels of a key in the editor's own files
TEXT = '\x00'  # the one key of a file that cannot be read as JSON: it travels as text
# Fields that only lead somewhere or follow from the lines around them. An emptied one is no lost content.
LINKS = {'TalkCfg': {'nextTalk', 'nextTalk2', 'option', 'roles', 'highlights', 'vocals', 'replace', 'time', 'maxoptions'}, 'OptionCfg': {'talkId', 'talkId2'}, 'EvtCfg': {'talkId', 'options', 'maxoptions'}}
HOLDS = {'TalkCfg': ('option',), 'EvtCfg': ('talkId', 'options')}  # unless what they led to is then reached by nobody
PICKED = {'TalkCfg': ('bg', 'audio')}  # numbers that stand for a picture or a sound: 0 takes it away
OWN = {'id', 'nextTalk', 'nextTalk2', 'option', 'options', 'talkId', 'talkId2', 'next', 'comments', 'parent'}  # not compared when a row only got another number
STAGED = {'TalkCfg': {'roles', 'highlights', 'bg', 'audio'}}  # nor what is written anew for a line that stands somewhere else now: who comes in, the picture, the music
WAYS = ('TalkCfg', 'OptionCfg', 'EvtCfg')  # an event leads to its first line, a line to its options, and so on
NO_DEMAND = [[999, 1000]]  # how the game writes "no condition"
# What the author wrote into the editor's own files. The rest of them is bookkeeping.
SETTINGS = {'color', 'state', 'collapsed'}
KEPT = {'event-folders.json': None, 'event-notes.json': None, 'outlines.json': None, 'switch-names.json': None, 'character-outfits.json': None, 'character-romance.json': None, 'space-layouts.json': None, 'audio-cues.json': ('sfx', 'bgm'), 'editor-state.json': ('externalDialogueFolders',)}


class Loss(BaseException):
    """This write would take something away. Not an Exception: the save routes answer those by trying another way."""

    def __init__(self, lost, found):
        super().__init__(lost)
        self.lost, self.found = lost, found


class Closed(BaseException):
    """The answer is over; nothing may be written in its name any more."""


# ── reading ──
def _parse(data, api):
    if data is None:
        return {}
    text = data.decode('utf-8-sig')
    try:
        return json.loads(text, strict=False)
    except ValueError:
        return api.load_compatible_json(text)


def _shape(name, value):
    if isinstance(value, dict):
        return 'side' if name.startswith(SIDE) else 'map'
    if isinstance(value, list) and all(isinstance(r, dict) and 'id' in r for r in value) and len({str(r['id']) for r in value}) == len(value):
        return 'list'
    return 'whole'


def _flat(value):
    """The editor's own files hold maps of maps and lists with ids; each entry in there is a row of its own."""
    out = {}
    for k, v in value.items():
        if v == {} or v == []:
            out[k + DEEP] = v  # an empty one is told apart from none at all
        elif isinstance(v, dict):
            out.update({k + DEEP + n: x for n, x in v.items()})
        elif isinstance(v, list) and all(isinstance(r, dict) and r.get('id') for r in v):
            out.update({k + DEEP + '#' + str(r['id']): r for r in v})
        else:
            out[k] = v
    return out


def _deep(rows):
    out, held = {}, {}
    for key, row in rows.items():
        part, deep, rest = key.partition(DEEP)
        if not deep:
            out[part] = row
        elif not rest:
            out.setdefault(part, row)
        else:
            listed = rest.startswith('#') and isinstance(row, dict) and '#' + str(row.get('id')) == rest
            if part not in held:
                held[part] = out[part] = [] if listed else {}
            if listed:
                held[part].append(row)
            else:
                held[part][rest] = row
    return out


def rows(name, data, api):
    """{key: value} of a file, None when nobody can read it."""
    try:
        value = _parse(data, api)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    shape = _shape(name, value)
    return _flat(value) if shape == 'side' else value if shape == 'map' else {str(r['id']): r for r in value} if shape == 'list' else {'': value}


def compare(name, old, new, api):
    """{key: [old, new]} with None for what does not exist; a row on one side only also names the row before it."""
    a, b = rows(name, old, api), rows(name, new, api)
    if a is None or b is None:
        return {TEXT: [None if v is None else v.decode('utf-8', 'replace') for v in (old, new)]}
    out = {}
    for mine, other, only in ((a, b, lambda row, before: [row, None, before]), (b, a, lambda row, before: [None, row, before])):
        before = None
        for key, row in mine.items():
            if key not in other:
                out[key] = only(row, before)
            elif mine is a and other[key] != row:
                out[key] = [row, other[key]]
            before = key
    return out


# ── losses ──
def filled(value):
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(filled(v) for v in value.values())
    if isinstance(value, list):
        return value != NO_DEMAND and any(filled(v) for v in value)
    return bool(value)


def _texts(value):
    return [v for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def _entries(value):
    """Conditions and effects: a list with one list or record for each."""
    return [v for v in value if isinstance(v, (list, dict)) and filled(v)] if isinstance(value, list) and filled(value) else []


def emptied(old, new, skip=()):
    """Fields that had content and lose it, or lists of texts, conditions or effects that get shorter."""
    out = []
    for field, was in old.items():
        now = new.get(field)
        if field in skip or now == was or not filled(was) or isinstance(was, (int, float)) and field in new:
            continue
        if not filled(now) or len(_texts(now)) < len(_texts(was)) or len(_entries(now)) < len(_entries(was)):
            out.append(field)
    return out


def _numbers(value):
    return {str(v) for v in value if isinstance(v, int) and not isinstance(v, bool)} if isinstance(value, list) else set()


def _alike(row, table=''):
    return json.dumps({k: v for k, v in row.items() if k not in OWN and k not in STAGED.get(table, ()) and filled(v)}, sort_keys=True, ensure_ascii=False)


def shifted(changed):
    """Where records follow each other by number, one put into the middle moves all behind it: ({keys whose row only has another
    number now}, {keys whose row has made room for one of these and is nowhere any more})."""
    said = lambda row: {k: v for k, v in row.items() if isinstance(v, str) and v.strip()}
    goes_on = lambda a, b: isinstance(a, dict) and isinstance(b, dict) and (_alike(a) == _alike(b) or bool(said(a)) and said(a) == said(b) and not emptied(a, b))
    new = [k for k, c in changed.items() if isinstance(c[1], dict) and not goes_on(c[0], c[1])]
    moved, taken = set(), set()
    for key, change in changed.items():
        if isinstance(change[0], dict) and not goes_on(change[0], change[1]):
            there = next((k for k in new if k != key and k not in taken and goes_on(change[0], changed[k][1])), None)
            if there is not None:
                moved.add(key)
                taken.add(there)
    return moved, {k for k in taken - moved if isinstance(changed[k][0], dict) and filled(changed[k][0])}


class Step:
    """One tool call. `allowed` holds the losses the author has agreed to; with `confirm` any write at all is asked about. `own`: what this very
    record has brought into the mod is still being made and may change without a question, and so may the events it writes `anew`."""

    def __init__(self, store, root, ledger, api, allowed=(), confirm=False, own=False):
        self.store, self.root, self.ledger, self.api, self.allowed, self.confirm, self.own = store, str(root), ledger, api, set(allowed), confirm, own
        self.files, self.gone, self.freely = {}, set(), False

    def __enter__(self):
        self.outer, self.store.watching.step = getattr(self.store.watching, 'step', None), self
        return self

    def __exit__(self, *_):
        self.store.watching.step = self.outer

    @contextmanager
    def write(self, project, files):
        """Around one write into a mod: {file: (old bytes, new bytes)}."""
        if str(project.path) != self.root:
            yield
            return
        with self.ledger.lock:
            if self.ledger.closed:
                raise Closed
            found = {name: compare(name, old, new, self.api) for name, (old, new) in files.items()}
            found = {name: changed for name, changed in found.items() if changed}
            made = lambda one: self.own and ((self.ledger.files.get(one['file'], {}).get(one['key']) or [0])[0] is None or owner(one['file'], one['key']) in self.ledger.anew)
            lost = [] if self.freely else [one for one in self.losses(found) if one['mark'] not in self.allowed and not made(one)]
            if lost or self.confirm and not self.freely:
                raise Loss(lost, found)
            before = {name: dict(mine) for name, mine in self.ledger.files.items()}
            try:
                self.ledger.add(found)  # first the way back, then the change: whatever ends the program in between, nothing is in the mod that cannot be taken back
                yield
            except BaseException:
                self.ledger.files = before
                with suppress(OSError):
                    self.ledger.keep(before)
                raise
            self.gone |= {(name, key) for name, changed in found.items() for key, change in changed.items() if change[1] is None}
            merge(self.files, found)

    def losses(self, found):
        from studio_records import FOLLOWING
        out, gone = [], self.gone | {(name, key) for name, changed in found.items() for key, change in changed.items() if change[1] is None}
        deleted = {key for name, key in gone if name.startswith('Cfgs/')}
        leads = lambda changed: {n for change in changed.values() if isinstance(change[1], dict) for f in ('option', 'options', 'talkId', 'talkId2', 'nextTalk', 'nextTalk2') for n in _numbers(change[1].get(f))}
        story = set().union(*(leads(changed) for name, changed in found.items() if name.rsplit('/', 1)[-1][:-5] in WAYS))  # a new first line leads to the one the event began with
        for name, changed in found.items():
            short = name.rsplit('/', 1)[-1]
            if name.startswith(SIDE):
                out += self._side(name, short, changed, deleted)
                continue
            table = short[:-5]
            moved = Counter(_alike(change[1], table) for change in changed.values() if change[0] is None and isinstance(change[1], dict))
            held = story if table in WAYS else leads(changed)
            both = [c for c in changed.values() if isinstance(c[0], dict) and isinstance(c[1], dict)]
            fewer = {f for f in PICKED.get(table, ()) if sum(bool(c[1].get(f)) for c in changed.values() if isinstance(c[1], dict)) < sum(bool(c[0].get(f)) for c in both)}  # not when it only moves to another line
            elsewhere, buried = shifted(changed) if table in FOLLOWING and TEXT not in changed else ((), ())
            for key, change in changed.items():
                old, new = change[0], change[1]
                if key in elsewhere:
                    continue
                if key in buried:
                    out.append({'mark': (name, key, ''), 'file': name, 'key': key, 'row': old, 'field': ''})
                elif key == TEXT:
                    if old and old.strip():
                        out.append({'mark': (name, key, ''), 'file': name, 'key': '', 'row': None, 'field': ''})
                elif new is None:
                    if isinstance(old, dict):
                        said = _alike(old, table)
                        if moved[said] > 0:
                            moved[said] -= 1
                            continue
                        if said == '{}' or table == 'TalkCfg' and not any(filled(old.get(f)) for f in ('content', 'effect', 'effect2', 'check', 'option', 'miniGame', 'screenEffect')):
                            continue
                    elif not filled(old):
                        continue
                    out.append({'mark': (name, key, ''), 'file': name, 'key': key, 'row': old, 'field': ''})
                elif isinstance(old, dict) and isinstance(new, dict) and name.startswith('Cfgs/'):
                    out += [{'mark': (name, key, field), 'file': name, 'key': key, 'row': old, 'field': field, 'was': len(old[field]) if isinstance(old[field], list) else 1, 'now': len(new[field]) if isinstance(new.get(field), list) else 0} for field in emptied(old, new, LINKS.get(table, ()))]
                    out += [{'mark': (name, key, field), 'file': name, 'key': key, 'row': old, 'field': field} for field in fewer if old.get(field) and not new.get(field)]
                    out += [{'mark': (name, key, field), 'file': name, 'key': key, 'row': old, 'field': field} for field in HOLDS.get(table, ()) if _numbers(old.get(field)) - _numbers(new.get(field)) - deleted - held - {'1'}]
                elif old is not None and filled(old) and not filled(new):
                    out.append({'mark': (name, key, ''), 'file': name, 'key': key, 'row': old, 'field': '' if name.startswith('Cfgs/') or not key else key})
        return out

    def _side(self, name, short, changed, deleted):
        """Storylines, notes, names, clothes and sounds. What belongs to something that goes as a whole goes with it."""
        if '/Backups/' in name:
            return [{'mark': (name, TEXT, ''), 'file': name, 'key': '', 'row': None, 'field': ''}]
        if short not in KEPT or TEXT in changed:
            return [{'mark': (name, TEXT, ''), 'file': name, 'key': '', 'row': None, 'field': ''}] if TEXT in changed and changed[TEXT][0] else []
        out, parts, heard, plays = [], KEPT[short], {}, set()
        records = {}
        for key, change in changed.items():
            part, _, rest = key.partition(DEEP)
            old, new = change[0], change[1]
            if parts is None:
                if short == 'outlines.json' and rest != 'title':
                    continue  # the author sees every change of an outline before it counts; only a whole one can get lost
                if part not in deleted and rest not in SETTINGS and filled(old) and not filled(new):
                    records.setdefault(part, {})[rest] = old
            elif part == 'bgm':
                heard.update({str(t): old for t in (old or {}).get('talkIds') or []} if isinstance(old, dict) else {})
                plays |= {str(t) for t in (new or {}).get('talkIds') or []} if isinstance(new, dict) else set()
            elif part in parts and rest not in deleted and filled(old) and not filled(new):
                if part == 'externalDialogueFolders' and all(str(t) in deleted for t in old.get('talkIds') or []):
                    continue
                out.append({'mark': (name, key, ''), 'file': name, 'key': rest, 'part': part, 'row': old, 'field': ''})
        out += [{'mark': (name, key, tuple(sorted(row))), 'file': name, 'key': key, 'part': '', 'row': row, 'field': ''} for key, row in records.items()]
        quiet = sorted(t for t in heard if t not in plays and t not in deleted)
        if quiet:
            out.append({'mark': (name, 'bgm', tuple(quiet)), 'file': name, 'key': quiet[0], 'part': 'bgm', 'row': heard[quiet[0]], 'field': '', 'count': len(quiet)})
        return out

    def back(self, project):
        """Take back what this call has already written, because its next write may not happen."""
        if self.files:
            self.freely = True
            try:
                put(self.store, project, self.files, self.api)
            finally:
                self.freely = False
            self.gone.clear()


# ── what one answer has written ──
def merge(files, found):
    """Add changes to earlier ones: the first old state against the last new one."""
    for name, changed in found.items():
        mine = files.setdefault(name, {})
        for key, change in changed.items():
            have = mine.get(key)
            if have and have[1] == change[0]:  # otherwise the author has edited it in between: their version is the one to return to
                change = [have[0], change[1], *(have[2:] or change[2:])]
            if change[0] == change[1]:
                mine.pop(key, None)
            else:
                mine[key] = list(change)
        if not mine:
            files.pop(name)


class Ledger:
    def __init__(self, closed=False):
        self.files, self.keep, self.lock, self.closed, self.anew = {}, lambda files, step=None: None, threading.RLock(), closed, set()

    def add(self, found):
        merge(self.files, found)
        self.keep(self.files, found)  # at once: a crash must not take the way back with it

    def close(self):
        with self.lock:
            self.closed = True
        return self.files


def known(project, saved, api):
    """The files of a record as it is on disk. It is written before the change it speaks of, so the last one (`step`) may never have come to pass."""
    files = saved['files']
    for name, changed in (saved.get('step') or {}).items():
        path = api.safe_path(project.path, name)
        there, mine = rows(name, path.read_bytes() if path.is_file() else None, api), files.setdefault(name, {})
        for key, change in changed.items() if there is not None and all(there.get(k) == c[0] for k, c in changed.items()) else ():
            have = mine.get(key) or [change[1], None, *change[2:]]
            mine[key] = [have[0], change[0], *have[2:]]
            if have[0] == change[0]:
                mine.pop(key)
    return {name: mine for name, mine in files.items() if mine}


# ── putting back ──
def _woven(there, missing):
    """The keys in there with the missing ones back behind the neighbour each had: {key: the one before it}."""
    follow, out = {}, []
    for key, before in missing.items():
        follow.setdefault(before, []).append(key)

    def take(anchor):
        stack = follow.pop(anchor, [])[::-1]
        while stack:
            key = stack.pop()
            out.append(key)
            stack += follow.pop(key, [])[::-1]
    take(None)
    for key in there:
        out.append(key)
        take(key)
    for anchor in list(follow):  # the neighbour is gone as well
        take(anchor)
    return out


def _line_up(now, have, want):
    """Lists of numbers, such as the order of the lines: only what was added or removed is undone."""
    was, wanted, before, missing = set(have), set(want), None, {}
    out = [v for v in now if v not in was or v in wanted]
    there = set(out)
    for value in want:
        if value not in was and value not in there:
            missing[value] = before
        before = value
    return _woven(out, missing)


def _plain(*lists):
    return all(v is None or isinstance(v, list) and not any(isinstance(x, (dict, list)) for x in v) for v in lists)


def _told(value):
    """What an outline says, without the events its chapters have become."""
    return [{k: v for k, v in e.items() if k not in ('link', 'marks')} if isinstance(e, dict) else e for e in value] if isinstance(value, list) else value


def restored(name, data, changed, api, back=False, force=False):
    """(new bytes or None, keys left alone) for one file with these changes taken back, or made again with `back`."""
    if TEXT in changed:
        have, want = changed[TEXT] if back else changed[TEXT][::-1]
        if (None if data is None else data.decode('utf-8', 'replace')) != have and not force:
            return None, [TEXT]
        return (want or '{}\n').encode('utf-8'), []
    try:
        value = _parse(data, api)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None, list(changed)
    shape, kept, missing, touched = _shape(name, value), [], {}, False
    now = _flat(value) if shape == 'side' else dict(value) if shape == 'map' else {str(r['id']): r for r in value} if shape == 'list' else {'': value}
    for key, change in changed.items():
        have, want = (change[0], change[1]) if back else (change[1], change[0])
        there = now.get(key)
        if there == want:
            continue
        if name == PLANS and _told(have) == _told(want) and not (back and there == have):
            continue  # a chapter keeps the number of its event: one that is gone counts as not written, and gets this number again
        if there != have and not force:
            if shape != 'side' or not isinstance(there, list) or not _plain(there, have, want):
                kept.append(key)
                continue
            want = _line_up(there, have or [], want or [])
        touched = True
        if want is None:
            now.pop(key, None)
        else:
            if key not in now and len(change) > 2:
                missing[key] = change[2]
            now[key] = want
    if not touched:
        return None, kept
    if missing:  # the order of the lines in the file is the order in which the editor lists them
        now = {key: now[key] for key in _woven([k for k in now if k not in missing], missing)}
    if shape == 'list':
        return api.json_bytes(list(now.values())), kept
    return api.json_bytes(_deep(now) if shape == 'side' else now if shape == 'map' else now.get('')), kept


def weighed(project, files, api, back=False, force=False):
    """({file: new bytes}, rows edited since) if an answer's changes were taken back, or made again. Nothing is written."""
    changes, kept = {}, 0
    for name, changed in files.items():
        path = api.safe_path(project.path, name)
        data, alone = restored(name, path.read_bytes() if path.is_file() else None, changed, api, back, force)
        if data is not None:
            changes[name] = data
        parts = KEPT.get(name.rsplit('/', 1)[-1], ()) if name.startswith(SIDE) else None
        kept += sum(1 for key in alone if parts is None or key.partition(DEEP)[0] in parts)
    return changes, kept


def put(store, project, files, api, back=False, force=False):
    """Take an answer's changes back, or make them again. Returns (files written, rows left alone)."""
    changes, kept = weighed(project, files, api, back, force)
    if changes:
        store.commit(project, changes, store.revision(project), raw=True)
    return list(changes), kept


# ── one chapter, as a whole ──
STORY = {'EvtCfg': 1, 'TalkCfg': 1000, 'OptionCfg': 100}
LINES, FOLDERS = 'Cfgs/zh-cn/TalkCfg.json', SIDE + 'event-folders.json'
HOME = (*(f'Cfgs/zh-cn/{table}.json' for table in STORY), *(f'{SIDE}{name}.json' for name in ('event-notes', 'audio-cues', 'editor-state', 'deleted-talks')))  # where an event has rows of its own
ORDER = 'order'  # one list in editor-state.json with the lines of all events


def owner(name, key, row=None):
    """The event a row belongs to: itself, its lines and choices, and what the editor keeps of it in its own files. 0 for everything else."""
    stem, (part, _, rest) = name.rsplit('/', 1)[-1][:-5], key.partition(DEEP)
    if stem in STORY:
        return int(key) // STORY[stem] if key.isdigit() else 0
    if stem == 'event-notes' or part == 'eventGrades':
        event = part if stem == 'event-notes' else rest
        return int(event) if event.isdigit() else 0
    lines = (row or {}).get('talkIds') or [] if part == 'bgm' and isinstance(row, dict) else re.findall(r'^\d+', rest or key) if name in HOME else ()
    return int(lines[0]) // 1000 if lines else 0


def block(project, event, api):
    """{file: {key: row}} of everything that belongs to an event at this moment, with the order of the lines."""
    out = {}
    for name in HOME:
        path = api.safe_path(project.path, name)
        found = rows(name, path.read_bytes(), api) if path.is_file() else {}
        out[name] = {k: row for k, row in (found or {}).items() if k == ORDER or owner(name, k, row) == event}
    return out


def turned(there, have, want):
    """A row of somebody else on which a chapter has hung something, a condition or what follows after it: only that goes, or comes back, whatever else the row
    says by now."""
    if there == have or there == want:
        return want
    if isinstance(there, list) and all(v is None or isinstance(v, list) for v in (have, want)):
        have, want = have or [], want or []
        return _line_up(there, have, want) if _plain(there, have, want) else [v for v in there if v not in have or v in want] + [v for v in want if v not in have and v not in there]
    if isinstance(there, dict) and all(v is None or isinstance(v, dict) for v in (have, want)):
        there, both = dict(there), have is not None and want is not None
        for field in {**(have or {}), **(want or {})}:
            now, was, will = there.get(field), (have or {}).get(field), (want or {}).get(field)
            if was != will and (both or isinstance(now, list)):
                there[field] = turned(now, was, will)
        return {k: v for k, v in there.items() if v is not None or k in (want or {})}
    return there


def _shelved(there, mine, event, back):
    """What happens to the storylines: ({key: [without the chapter, with it]}, the same for its record). One keeps its name, colour, order and note as long as a chapter
    stands in it, and what the author has made of them is no change of the chapter. They come back with the chapter when the storyline has gone with it."""
    stem, names = lambda key: key.partition(DEEP)[0], lambda k: there.get(k + DEEP + 'name')
    lists = {stem(k): v for k, v in there.items() if k.endswith(DEEP + 'events') and isinstance(v, list)}
    if not back:
        pairs, kept = {}, {}
        for k in [k for k, v in lists.items() if event in v]:
            rest, own = [v for v in lists[k] if v != event], {f: v for f, v in there.items() if stem(f) == k and f != k + DEEP + 'events'}
            made = (mine.get(k + DEEP + 'name') or [0])[0] is None
            whole = not rest and made and all(mine.get(f, (0, 0))[1] == v for f, v in own.items())  # nobody else has anything to do with it
            pairs[k + DEEP + 'events'] = [None if whole else rest, lists[k]]
            pairs.update({f: [None, v] for f, v in own.items()} if whole else {})
            kept.update({**{f: [None if made else v, v] for f, v in own.items()}, k + DEEP + 'events': [rest, lists[k]]})
        return pairs, kept or mine
    k = next((stem(f) for f in mine if f.endswith(DEEP + 'events')), None)
    if k is None or any(event in v for v in lists.values()):
        return {}, mine
    (rest, full), name = (v or [] for v in mine[k + DEEP + 'events'][:2]), (mine.get(k + DEEP + 'name') or (0, None))[1]
    to = k if k in lists and (name in (None, names(k)) or set(rest) & set(lists[k])) else next((j for j in lists if name and names(j) == name), None)
    if to:
        return {to + DEEP + 'events': [lists[to], _line_up(lists[to], [v for v in full if v != event], full)]}, mine
    if not name:
        return {}, mine
    to = k if k not in map(stem, there) else str(max(int(j) for j in map(stem, there) if j.isdigit()) + 1)
    return {**{to + f[len(k):]: [None, c[1]] for f, c in mine.items() if stem(f) == k and not f.endswith(DEEP + 'events')}, to + DEEP + 'events': [None, [event]]}, {to + f[len(k):] if stem(f) == k else f: c for f, c in mine.items()}


def whole(project, files, event, api, back=False):
    """One chapter taken back, or put in again with `back`: ({file: its new content}, the record as it has to be from now on), and nothing is written. The event goes with
    all its lines, choices and sounds as they are at this moment, whatever the author or a later chapter have made of them since, and exactly so it comes back. A record of
    a version that took the place of another one knows every row of that one (`block`). Raises ValueError when another text stands there than the one this record is about:
    that one is the author's."""
    stands, goes, data, now = int(not back), int(back), {}, {}
    for name in dict.fromkeys([*files, *HOME, FOLDERS]):
        path = api.safe_path(project.path, name)
        data[name] = path.read_bytes() if path.is_file() else None
        now[name] = rows(name, data[name], api)
        if now[name] is None or TEXT in files.get(name, ()):
            raise api.ApiError(f'文件“{name}”无法读取，本章保持原样。')
    said = lambda found: {str(r['content']).strip() for k, r in found if owner(LINES, k) == event and isinstance(r, dict) and str(r.get('content') or '').strip()}
    here, goes_on = said(now[LINES].items()), (files.get(HOME[0], {}).get(str(event)) or [None, None])[goes] is not None  # a version before this one, or after it
    words = lambda some: {x for x in some if len(x) > 5} or some  # “……” says nothing, and neither does the number of a line: one put in at the top moves all the others
    known_as = lambda side: words(here) & words(said((k, change[side]) for k, change in files.get(LINES, {}).items()))
    if here and not known_as(stands):
        if known_as(goes):  # that is how it stands already
            return {}, files
        raise ValueError(event)
    new, record = {}, {}
    for name, there in now.items():
        mine, pairs, kept, before = files.get(name, {}), {}, {}, dict(zip(there, [None, *there]))
        if name == FOLDERS:
            pairs, kept = _shelved(there, mine, event, back) if back or not goes_on else ({}, mine)
        elif name == PLANS:  # a chapter keeps the number of its event: one that is gone counts as not written, and gets this number again
            kept = mine
        else:
            for key in dict.fromkeys([*there, *mine]):
                old = mine.get(key)
                if owner(name, key, there.get(key) or old and (old[0] or old[1])) == event:
                    pair = [*(old or (None, None))[:2], before.get(key, old[2] if old and len(old) > 2 else None)]
                    pair[stands] = there.get(key)
                    kept[key] = pair if back or here else old  # when the author has deleted all of it, the record still has it
                elif old:
                    kept[key], pair, have = old, [*old], there.get(key)
                    pair[stands], pair[goes] = have, turned(have, old[stands], old[goes])
                    if key == ORDER and isinstance(have, list):  # those of the event as they stood in that version, wherever the others stand by now
                        rest = [v for v in have if v // 1000 != event]
                        others = {*rest}
                        pair[goes] = _line_up(rest, (), [v for v in old[goes] or () if v // 1000 == event or v in others])
                        kept[key] = [*old[:stands], have, *old[stands + 1:]] if back or here else old
                else:
                    continue
                pairs[key] = pair
        content = restored(name, data[name], {k: pair for k, pair in pairs.items() if pair[0] != pair[1]}, api, back)[0]
        new.update({name: content} if content is not None else {})
        record.update({name: {k: pair for k, pair in kept.items() if pair}} if any(kept.values()) else {})
    return new, record
