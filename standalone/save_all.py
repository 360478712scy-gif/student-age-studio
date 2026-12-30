"""One save for everything the editor holds, and the drafts that survive when saving is impossible.

A window sends only what it changed, together with how those rows looked when it read them. They are laid over
whatever is on disk at that moment, so a file changed by the game, another window or the assistant never makes a
save bounce, and nobody's work is overwritten with an older copy. Nothing is refused because of its content either:
what the checks dislike is written as sent and reported. Only a disk that cannot be written leaves something
behind, and that part stays in the window and in the draft.
"""
from plain import clone, same
import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
import time
from pathlib import Path

import save_review
import wording
from platform_support import lock_file, patience, unlock_file
from user_preferences import settled

ROWS = re.compile(r'[A-Za-z][A-Za-z0-9_]*Cfg')
MANIFEST = '@manifest'
STORY_ROWS = ('EvtCfg', 'TalkCfg', 'OptionCfg')
STORY_KEYS = {'id', 'revision', 'generation', 'force', 'seen', 'rows', 'maps', 'values', 'cues', 'external', 'order', 'replacements', 'pins', 'idMappings', 'deleted'}  # `deleted` repeats what rows.talks.remove says
FOLDERS = ('branchFolders', 'premises', 'talkOwners', 'externalDialogueFolders', 'eventGrades')
VALUES = ('protagonistGender', 'eventGrades')
WOVEN = ('events', 'comments', 'evts', 'talkIds')  # lists of numbers to which either side may add: events of a storyline, comments of a post, events of an action, lines of an option
CUES = ('sfx', 'nativeAudio', 'nativeSnapshot')
SIDE_LABELS = {MANIFEST: '模组信息', 'SwitchNoteCfg': '开关名称', 'EventFolderCfg': '剧情线', 'EventNoteCfg': '事件备注', 'StoryOutlineCfg': '剧情大纲', 'PersonOutfitCfg': '服装名称', 'PersonRomanceCfg': '恋爱条件'}
_draft_lock = threading.Lock()
_made = {}  # (mod, table, number): the window that made this row. Two windows may have written the same words under the same number


# ── 合并 ──
def _patch(value, api):
    if not isinstance(value, dict) or not isinstance(value.get('set', {}), dict) or not isinstance(value.get('remove', []), list):
        raise api.ApiError('修改内容的格式无效。')
    rows = {str(k): v for k, v in value.get('set', {}).items() if isinstance(v, dict)}
    return Rows(rows, value.get('base')), [str(k) for k in value.get('remove', []) if str(k) not in rows]


class Rows(dict):
    """Changed rows together with what they looked like when the window read them."""

    def __init__(self, rows, base=None):
        super().__init__(rows)
        self.base, self.told = base if isinstance(base, dict) else {}, isinstance(base, dict)

    def over(self, disk, inherited=None, lost=None):
        """These rows on top of the disk. A row changed in both places keeps both changes, field by field. Where both
        changed the same words the window's stay; the others go to `lost`: [(row, place in the row, the words)]."""
        out = dict(disk)
        for key, row in self.items():
            # A row the window did not know: both sides made one for the same person, event or switch.
            base, there = self.base.get(key) or (inherited or {}).get(key) or ({} if self.told else None), disk.get(key)
            both = isinstance(base, dict) and isinstance(there, dict)
            out[key] = merged(base, row, there) if both else clone(row)
            if both and lost is not None:
                lost += [(key, path, words) for path, words in overlaps(base, row, there)]
        return _joined(self.base, self, disk, out)


def _joined(before, mine, disk, out):
    """Messages: when both sides went on after the same one, what was written there follows what was written here."""
    after = lambda row: [int(i) for i in row['next'] if isinstance(i, int)] if isinstance(row, dict) and isinstance(row.get('next'), list) else []
    for key, row in mine.items():
        old, new, there = after(before.get(key)), after(row), after(disk.get(key))
        if key not in before or not new or not there or old == new or old == there or new == there:
            continue
        at, seen = new[0], set()
        while str(at) in out and at not in seen and at not in there:
            seen.add(at)
            following = after(out[str(at)])
            if not following or following == old:
                out[str(at)] = {**out[str(at)], 'next': list(there)}
                break
            at = following[0]
    return out


def merged(base, mine, there):
    if base == there:
        return clone(mine)
    out = clone(there)
    for key in {*base, *mine}:
        if not same(mine.get(key), base.get(key)) or (key in mine) != (key in base):
            if key in mine:
                out[key] = _meet(key, base.get(key), mine[key], there.get(key))
            else:
                out.pop(key, None)
    return _answers(base, mine, there, out)


def _meet(key, base, mine, there):
    """One field changed on both sides: lists with keys merge part by part, objects field by field, lists of words of the
    same length entry by entry. Anything else is as the window that saves has it."""
    sides = base, mine, there
    if base == there or mine == there:
        return clone(mine)
    if _keyed(*sides):
        return _woven(*sides)
    if key in WOVEN and _listed(*sides):
        return [json.loads(x['key']) for x in _woven(*([{'key': json.dumps(i)} for i in v] for v in sides))]
    if all(isinstance(v, dict) for v in sides):
        return merged(*sides)
    if _paired(*sides):
        return [clone(t) if m == b else _meet('', b, m, t) for b, m, t in zip(*sides)]
    return clone(mine)


# Words for a player or an author, and not the path of a picture, a colour or a number (the same rule as in desk-store.js).
CODE = re.compile(r'(?:#[\da-f]{3,8}|[-+\d.,:\s]+|https?:\S+|(?=\S*(?:\d|_|[/\\]\S*[/\\]))[\w.()-]+(?:[/\\][\w.()-]+)+|\S+\.(?:png|jpe?g|webp|gif|bmp|mp3|ogg|wav|m4a|aac|flac|mp4|webm|json|txt|bytes))', re.I | re.A)


def worded(value):
    if isinstance(value, str):
        return bool(value.strip()) and not CODE.fullmatch(value.strip())
    return any(map(worded, value.values() if isinstance(value, dict) else value)) if isinstance(value, (dict, list)) else False


def _paired(*lists):
    return all(isinstance(v, list) and len(v) == len(lists[0]) for v in lists) and any(map(worded, lists))


def overlaps(base, mine, there, path=()):
    """The words of `there` that merging leaves out because `mine` changed the same place: [[place, words]]. Parts that
    carry a key of their own are named by it, such as ['events', 'c1', 'plot']."""
    out = []

    def look(a, b, c, at):
        if a == b or a == c or b == c or not worded(c):
            return
        if isinstance(a, list) and _keyed(a, b, c):
            old, new = {x['key']: x for x in a}, {x['key']: x for x in b}
            for part in c:
                if part['key'] in old and part['key'] in new:
                    out.extend(overlaps(old[part['key']], new[part['key']], part, [*at, part['key']]))
        elif all(isinstance(v, dict) for v in (a, b, c)):
            out.extend(overlaps(a, b, c, at))
        elif _paired(a, b, c):
            for index, sides in enumerate(zip(a, b, c)):
                look(*sides, [*at, index])
        else:
            out.append([at, clone(c)])
    if isinstance(mine, dict) and isinstance(there, dict):
        for key, value in there.items():
            look((base or {}).get(key), mine.get(key), value, [*path, key])
    return out


def spot(value, path):
    """What stands at such a place now."""
    for key in path:
        if isinstance(value, list):
            value = next((x for x in value if isinstance(x, dict) and x.get('key') == key), None) if isinstance(key, str) else value[key] if type(key) is int and 0 <= key < len(value) else None
        else:
            value = value.get(str(key)) if isinstance(value, dict) else None
    return value


def _answers(base, mine, there, out):
    """The options of a line: what either side added stays. The plain “确定” that a save puts on the last line of an event
    is nothing an author wrote, it gives way when the other side went on after that line."""
    from bench_api import CLOSING
    if not isinstance(mine.get('option'), list) or not isinstance(there.get('option'), list) or mine['option'] == there['option']:
        return out
    sides = [[i for i in (row.get('option') or []) if i not in CLOSING] for row in (base, mine, there)]
    if _listed(*sides):
        both = [json.loads(x['key']) for x in _woven(*([{'key': json.dumps(i)} for i in v] for v in sides))]
        if both or out.get('nextTalk'):
            out['option'] = both
    return out


def _keyed(*lists):
    """Lists of parts that each carry a key of their own, such as the chapters of an outline."""
    return all(isinstance(v, list) and all(isinstance(x, dict) and x.get('key') for x in v) and len({x['key'] for x in v}) == len(v) for v in lists)


def _listed(*lists):
    """Such lists of numbers: what either side put in or took out counts."""
    return all(isinstance(v, list) and all(type(x) in (int, list) for x in v) and len({json.dumps(x) for x in v}) == len(v) for v in lists)


def _woven(base, mine, there):
    """Two versions of such a list: every part keeps what was changed in it, whoever changed it, and the last order wins."""
    old, new, now = ({x['key']: x for x in v} for v in (base, mine, there))
    parts = {k: x for k, x in now.items() if k in new or x != old.get(k)}  # what one side removed and the other changed stays
    parts.update({k: merged(old[k], x, now[k]) if k in old and k in now else clone(x) for k, x in new.items() if k not in old or x != old[k]})
    moved = [k for k in old if k in new] != [k for k in new if k in old]
    first, second = (new, now) if moved else (now, new)
    order = [k for k in first if k in parts]
    for keys in (list(second), list(parts)):
        for n, k in enumerate(keys):  # what only the other side has goes behind the part it stood behind
            if k in parts and k not in order:
                before = next((x for x in reversed(keys[:n]) if x in order), None)
                order.insert(order.index(before) + 1 if before else 0, k)
    return [clone(parts[k]) for k in order]


def lay(current, delta):
    """{key: anything} with the window's own entries on top. A folder both sides changed keeps both changes."""
    current, base = current if isinstance(current, dict) else {}, delta.get('base') if isinstance(delta.get('base'), dict) else {}
    out = dict(current)
    for key in delta.get('remove') or []:
        out.pop(str(key), None)
    for key, value in (delta.get('set') or {}).items():
        sides = base.get(str(key)), value, current.get(str(key))
        out[str(key)] = merged(*sides) if all(isinstance(v, dict) for v in sides) else clone(value)
    return out


def lay_cues(cues, delta, written=()):
    """Sounds merge per line and music per range; a line belongs to one range only."""
    out = {'version': 1, 'sfx': {}, 'bgm': [], **(cues or {})}
    for part in CUES:
        if delta.get(part):
            out[part] = lay(out.get(part), delta[part])
    if delta.get('bgm'):
        out['bgm'] = _music(out.get('bgm') or [], delta['bgm'], set(written))
    return out


def _music(there, delta, written):
    """Ranges of music, line by line: what the window changed about a line counts, everything else is as on the disk. When a
    range is gone there and the window only wrote on under it (`written`), the music stays away. The same as in app.js."""
    lines = lambda group: [t for t in group.get('talkIds') or [] if type(t) is int]
    mine, base = ({str(k): g for k, g in (delta.get(part) or {}).items() if isinstance(g, dict)} for part in ('set', 'base'))
    was, now = ({t: k for k, g in rows.items() for t in lines(g)} for rows in (base, mine))
    moved = {t for t in {*was, *now} if was.get(t) != now.get(t)}
    bare = lambda group: {**group, 'talkIds': 0}
    gone, out = {str(k) for k in delta.get('remove') or []}, {}
    for index, group in enumerate(there):
        ident = str(group.get('id', f'#{index}')) if isinstance(group, dict) else ''
        if ident and ident not in gone:
            new = mine.get(ident)
            out[ident] = {**(clone(group) if new is None else merged(bare(base[ident]), bare(new), bare(group)) if ident in base else clone(new)), 'talkIds': [t for t in lines(group) if t not in moved]}
    for ident, group in mine.items():
        old, own = base.get(ident), lines(group)
        if ident not in out and old and bare(old) == bare(group) and set(lines(old)) <= set(own) <= set(lines(old)) | written:
            continue
        kept, taken = out[ident]['talkIds'] if ident in out else [], {t for k, g in out.items() if k != ident for t in g['talkIds']}
        order = [t for t in own if t in moved or t in kept or ident not in out and t not in taken]
        for n, line in enumerate(kept):  # what the other side put in goes behind the line it stood behind, and behind what was put in there here
            if line not in order:
                at = order.index(kept[n - 1]) + 1 if n else 0
                while n and at < len(order) and order[at] not in kept:
                    at += 1
                order.insert(at, line)
        out[ident] = {**(out.get(ident) or clone(group)), 'talkIds': order}
    return [g for g in out.values() if g['talkIds']]


# ── 重试 ──
def _busy(error):
    return getattr(error, 'code', '') in ('save_busy', 'conflict')


def _steady(action):
    """Another window writing at the same moment passes by itself; wait for it instead of giving up."""
    for wait in (0.1, 0.3, 0.8, None):
        try:
            return action()
        except Exception as error:
            if wait is None or not _busy(error):
                raise
            time.sleep(wait)


def _held(error, names):
    """The table whose file another program keeps locked, when the error says so."""
    if isinstance(error, OSError):
        for path in (getattr(error, 'filename2', None), error.filename):
            stem = Path(str(path or '')).name.lstrip('.').split('.')[0]
            if stem in names:
                return stem
    return None


def _label(store, name):
    if name in SIDE_LABELS:
        return SIDE_LABELS[name]
    try:
        return store.table_schema(name).get('label') or name
    except Exception:
        return name


def _spoken(store, project, text):
    """A remark of the checks in the words of the pages: “事件‘午后’的前提” instead of the names of a table and a field."""
    import bench_api

    def place(match):
        table, ident, field = match.groups()
        try:
            row = store.editing_rows(project, table).get(ident) or store.catalog_rows(table).get(ident) or {}
            title = next((f.get('label') or '' for f in store.table_schema(table).get('fields', []) if f.get('name') == field), '')
        except Exception:
            row, title = {}, ''
        name = bench_api.label(row) if isinstance(row, dict) else ''
        return _label(store, table) + (f'“{name}”' if name else f' {ident} ') + (f'的“{title}”' if re.search('[\u4e00-\u9fff]', title) else '')
    text = re.sub(r'(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_]*Cfg) #(\d+)(?: · ([A-Za-z0-9_]+))?', place, str(text))
    return re.sub(r'(?<![A-Za-z0-9_/])([A-Za-z][A-Za-z0-9_]*Cfg)(?![A-Za-z0-9_.])', lambda m: _label(store, m[1]), text)


def _why(store, name, error):
    wording.keep(error, '保存：' + name)
    if isinstance(error, OSError):
        label = _label(store, name)
        return f'“{label}”的文件正被其他程序占用，或所在磁盘无法写入。'
    return wording.told(error, f'“{_label(store, name)}”未能保存。详细原因已写入错误日志。')


# ── 配置表 ──
def _raw(store, project, tables, api, stamp):
    """Write rows as sent, for content an editor's own save route cannot digest. The rest of the file is never lost.
    `stamp` is the version the rows were laid over."""
    changes = {}
    for name, rows in tables.items():
        if project.original_mode:
            rows = store.preserve_editing_rows(project, name, rows)
        changes['Cfgs/zh-cn/' + name + '.json'] = api.json_bytes(rows)
    if project.original_mode:
        import original_mode
        changes = original_mode.compact_changes(store, project, changes, api)
    return store.commit(project, changes, stamp, raw=True)


def _tables(store, project_id, patches, api, lost=None):
    import bench_api
    done, failed, notes = {}, [], []
    groups, story = {}, {}
    for name, value in patches.items():
        rows, gone = _patch(value, api)
        if name in STORY_ROWS:  # edited outside the story pages: still one story, checked by its own route
            story[name] = value
            continue
        kind = 'manifest' if name == MANIFEST else 'space' if name in bench_api.SPACE else 'people' if name in (*bench_api.PEOPLE, *bench_api.SIDE) and name not in bench_api.NOTES else name
        if name != MANIFEST and not ROWS.fullmatch(name):
            failed.append({'table': name, 'message': '配置表名称无效。'})
            continue
        groups.setdefault(kind, {})[name] = (rows, gone)
    if story:
        keys = {'EvtCfg': 'events', 'TalkCfg': 'talks', 'OptionCfg': 'options'}
        try:
            _steady(lambda: _story(store, project_id, {'force': True, 'rows': {keys[n]: v for n, v in story.items()}}, notes, api, lost))
            project = store.project(project_id)
            done.update({n: store.editing_rows(project, n) for n in story})
        except Exception as error:
            failed += [{'table': n, 'message': _why(store, n, error)} for n in story]
    # A person and the person's space share avatars and profiles: both editors must see one state.
    if 'people' in groups:
        for name in ('KZoneAvatarCfg', 'KZoneProfileCfg'):
            if name in groups.get('space', {}):
                groups['people'][name] = groups['space'].pop(name)
        if not groups.get('space'):
            groups.pop('space', None)
    plain = {k: v for k, v in groups.items() if k not in ('manifest', 'space', 'people')}
    # One write for all ordinary tables. Only when something in there cannot be digested are they taken one by one,
    # so that a bad table never holds back another. A locked file is named by its error and left for the next try.
    while len(plain) > 1:
        try:
            done.update(_steady(lambda: _one(store, project_id, 'plain', {n: plain[n][n] for n in plain}, notes, api, strict=True, lost=lost)))
            plain = {}
        except Exception as error:
            held = _held(error, plain)
            if not held:
                break
            failed.append({'table': held, 'message': _why(store, held, error), 'locked': True})
            plain.pop(held)
    order = [g for g in ('people', 'space') if g in groups] + ([['ToggleCfg', 'SwitchNoteCfg']] if {'ToggleCfg', 'SwitchNoteCfg'} & set(plain) else []) + [n for n in plain if n not in ('ToggleCfg', 'SwitchNoteCfg')] + (['manifest'] if 'manifest' in groups else [])
    for part in order:
        wanted = groups[part] if isinstance(part, str) else {n: plain[n][n] for n in part if n in plain}
        try:
            result = _steady(lambda: _one(store, project_id, part, wanted, notes, api, lost=lost))
            done.update(result)
        except Exception as error:
            failed += [{'table': n, 'message': _why(store, n, error)} for n in wanted]
    return done, failed, notes


def _one(store, project_id, part, wanted, notes, api, strict=False, lost=None):
    import bench_api
    over = []

    def written(rows):  # only what is on the disk has replaced anything
        if lost is not None:
            lost.extend({'table': n, 'key': k, 'path': p, 'other': w, 'kept': spot(rows[n].get(k), p)} for n, k, p, w in over)
        return rows
    with store.lock, store.catalog_scope():
        project = store.project(project_id, writable=True)
        if part == 'manifest':
            rows, _ = wanted[MANIFEST]
            return written({MANIFEST: {'0': _manifest(store, project_id, rows, notes, api, over)}})
        stamp = store.revision(project)  # taken before the rows are read, so that nothing written in between goes unnoticed
        current = {n: bench_api._side(store, project, n, api) if n in bench_api.SIDE else store.editing_rows(project, n) for n in wanted}
        whole = {}
        for name, (rows, gone) in wanted.items():
            found = []
            whole[name] = rows.over({k: v for k, v in current[name].items() if k not in gone}, None if name in bench_api.SIDE else store.catalog_rows(name), found)
            over += [(name, *entry) for entry in found]
        if 'EventFolderCfg' in whole:  # an event belongs to one storyline: the one it was put into last
            rows, _ = wanted['EventFolderCfg']
            for key, row in rows.items():
                put = {i for i in row.get('events') or [] if isinstance(i, int)} - set((rows.base.get(key) or {}).get('events') or [])
                for other, value in whole['EventFolderCfg'].items():
                    if other != key and other not in rows and put & {i for i in value.get('events') or [] if isinstance(i, int)}:
                        whole['EventFolderCfg'][other] = {**value, 'events': [i for i in value['events'] if i not in put]}
        # `complete`: these rows already hold every field of the disk, so a field missing here was deleted.
        payload = {'projectId': project_id, 'revision': stamp, 'tables': clone(whole), 'complete': True}
        try:
            result = save_review.perform(lambda value: _unmoved(store, project, stamp, api) or bench_api.save(store, value, api), payload, api.ApiError, accept=True, strict=True)
            notes += [{'table': next(iter(wanted)), 'message': text} for text in result.get('warnings') or []]
            return written({n: result['tables'].get(n, whole[n]) for n in wanted})
        except api.ApiError as error:
            if strict or _busy(error) or error.status in (403, 404) or isinstance(error.__cause__, OSError):
                raise
            notes.append({'table': next(iter(wanted)), 'message': error.message, 'raw': True})
        # The checks could not work with these rows. Keep the author's work and let the overview point at it.
        files = {n: rows for n, rows in whole.items() if n not in bench_api.SIDE}
        if files:
            _raw(store, project, files, api, stamp)
            stamp = store.revision(project)
        for name in wanted:
            if name in bench_api.SIDE:
                store.commit(project, {bench_api.SIDE[name]: api.json_bytes({k: {f: v for f, v in row.items() if f != 'id'} for k, row in whole[name].items()})}, stamp, raw=True)
                stamp = store.revision(project)
        return written(whole)


def _manifest(store, project_id, rows, notes, api, over):
    project, found = store.project(project_id, writable=True), []
    stamp = store.revision(project)
    manifest = rows.over({'0': api.read_json(project.path / 'manifest.json', {})}, lost=found)['0']
    over += [(MANIFEST, *entry) for entry in found]
    payload = {'projectId': project_id, 'revision': stamp, 'manifest': manifest, 'whole': True}  # what the author has taken out is not in it any more
    result = save_review.perform(store.manifest_save, payload, api.ApiError, accept=True, strict=True)
    notes += [{'table': MANIFEST, 'message': text} for text in result.get('warnings') or []]
    return result.get('manifest') or manifest


# ── 剧情 ──
def _known(store, project, revision, token, current=None):
    """Whether the story a window holds is still the one on disk, even when other tables moved on."""
    if revision == (current or store.revision(project)):
        return True
    return bool(token) and bool(store.talk_segments.refresh_revision(project.id, token, revision).get('unchangedStory'))


def _story(store, project_id, story, notes, api, lost=None):
    strange = sorted(set(story) - STORY_KEYS)
    if strange:  # saying "saved" while leaving something out would lose work
        raise api.ApiError('无法识别的剧情内容：' + '、'.join(strange), 400, 'bad_story')
    import original_mode
    cut = {api.TABLES[k][:-5]: {str(i) for i in v.get('remove') or ()} for k, v in (story.get('rows') or {}).items() if k in api.TABLES and isinstance(v, dict)}
    with store.lock, store.catalog_scope(), original_mode.removing(cut):
        project = store.project(project_id, writable=True)
        current = store.revision(project)
        fresh = _known(store, project, story.get('revision'), story.get('generation'), current)
        if not fresh and (not story.get('force') or _renumbered(project, story, api)):
            return {'rebase': True, 'revision': current}
        over = []
        payload = _expand(store, project, story, current, api, over)
        try:
            result = save_review.perform(lambda value: _unmoved(store, project, current, api) or store.save(value), clone(payload), api.ApiError, accept=True, strict=True)
        except api.ApiError as error:
            if _busy(error) or error.status in (403, 404) or isinstance(error.__cause__, OSError):
                raise
            notes.append({'table': 'EvtCfg', 'message': error.message, 'raw': True})
            result = _story_raw(store, project, payload, api)
        if lost is not None:
            lost += over
        notes += [{'table': 'EvtCfg', 'message': text} for text in result.pop('warnings', None) or []]
        result.pop('talkOwners', None)  # the window has worked them out itself; with many lines this was most of the answer
        return {**result, **({} if fresh else {'rebased': True})}


def _unmoved(store, project, revision, api):
    """Another program does not wait for our lock. What it wrote after we read the rows must be read again, not covered."""
    if store.revision(project) != revision:
        raise api.ApiError('模组已被其他窗口或游戏修改。', 409, 'conflict')


def _renumbered(project, story, api):
    """Whether lines, options or events got other numbers after the window last read them. Its rows then carry numbers that
    belong to something else by now, and laying them over the disk would replace that."""
    return 'seen' in story and any(s.get('mappings') and s['n'] > (story['seen'] or 0) for s in saves(editor_state(project, api)))


def editor_state(project, api):
    state = api.read_json(api.safe_path(project.path, 'StudentAgeStudio/editor-state.json'), {})
    return state if isinstance(state, dict) else {}


def _lines(store, project, keys, api):
    """These lines as they are on disk. The thousands around them are not read."""
    if not project.original_mode:
        import text_record_save
        try:
            found = text_record_save.rows(api.safe_path(project.path, 'Cfgs/zh-cn/TalkCfg.json'), keys, api)
        except (OSError, ValueError, IndexError):
            found = None
        if found is not None:
            return found
    return store.editing_rows(project, 'TalkCfg')


def _expand(store, project, story, current, api, over=None):
    """The window's changes on top of this very moment's files, in the form the story route expects. `over` gets the
    words of the disk that give way to the window's."""
    def lay_rows(name, rows, disk):
        found = []
        out = rows.over(disk, lost=found)
        if over is not None:
            over.extend({'table': name, 'key': k, 'path': p, 'other': w, 'kept': spot(out[k], p)} for k, p, w in found)
        return out
    out = {'projectId': project.id, 'revision': current, 'complete': True}
    if story.get('generation') in store.talk_segments.generations:
        out['talkGeneration'] = story['generation']
    if story.get('id'):
        out['saveId'] = str(story['id'])[:64]
    for key, value in (story.get('rows') or {}).items():
        filename = api.TABLES.get(key)
        if not filename:
            continue
        rows, gone = _patch(value, api)
        if key == 'talks':
            local = _lines(store, project, rows, api)
            whole = lay_rows('TalkCfg', rows, {k: local[k] for k in rows if k in local})
            out['talkPatch'] = {'version': 1, 'upsert': {k: whole[k] for k in rows}, 'deleted': [int(k) for k in gone if k.isdigit()]}
            # Where a removed line led on to; 'native' gives the original line back instead of removing it.
            following = story.get('replacements') if isinstance(story.get('replacements'), dict) else {}
            if gone:
                out['replacements'] = {k: following[k] for k in gone if k in following}
            continue
        local = store.editing_rows(project, filename[:-5])
        out[key] = lay_rows(filename[:-5], rows, {k: v for k, v in local.items() if k not in gone})
    # Lines of the original that were deleted in an earlier save are given back without being among the changes of this one.
    back = [k for k, v in (story.get('replacements') or {}).items() if v == 'native' and str(k).isdigit()] if isinstance(story.get('replacements'), dict) else []
    if back:
        out.setdefault('talkPatch', {'version': 1, 'upsert': {}, 'deleted': []})
        out['replacements'] = {**(out.get('replacements') or {}), **{k: 'native' for k in back if k not in out['talkPatch']['upsert']}}
    maps, outside = story.get('maps') or {}, story.get('external')
    state = editor_state(project, api) if maps or outside or story.get('pins') else {}
    for name in FOLDERS:
        if isinstance(maps.get(name), dict):
            out[name] = lay(state.get(name), maps[name])
    for name in VALUES:
        if name in (story.get('values') or {}):
            out[name] = story['values'][name]
    if isinstance(outside, dict):
        drop, known = set(outside.get('remove') or []), state.get('externalDialogueIds')
        out['externalDialogueIds'] = [i for i in dict.fromkeys([*(known if isinstance(known, list) else []), *(outside.get('add') or [])]) if i not in drop]
        out.setdefault('externalDialogueFolders', state.get('externalDialogueFolders') or {})
    if story.get('cues'):
        talks = (story.get('rows') or {}).get('talks') or {}
        out['audioCues'] = lay_cues(store.audio_cues(project), story['cues'], {int(k) for k in talks.get('set') or {} if str(k).isdigit() and str(k) not in (talks.get('base') or {})})
    for name, key in (('order', 'order'), ('idMappings', 'idMappings')):
        if name in story:
            out[key] = story[name]
    if story.get('pins'):
        pinned, out['pinnedIds'] = state.get('pinnedIds') if isinstance(state.get('pinnedIds'), dict) else {}, {}
        for kind in ('talks', 'options', 'events'):
            add, drop = (story['pins'].get('add') or {}).get(kind) or [], set((story['pins'].get('remove') or {}).get(kind) or [])
            out['pinnedIds'][kind] = [i for i in dict.fromkeys([*(pinned.get(kind) or []), *add]) if i not in drop]
    return out


def taken(store, payload, api):
    """New story rows of a window whose numbers something else has used meanwhile, with free numbers for them.

    `used` and `clash` tell what the content the window is about to lay its rows on holds: the disk may have been renumbered
    again since the window read it, and a number that is free by now would still replace a line in there.
    `equal` names the rows that are the same row when their content is the same. Two windows may each have written “好的”, so
    the window lists only numbers its author chose, and rows of a save it cannot tell any more whether it was written.
    Also tells which earlier saves reached the disk, for a window that never heard the answer.
    """
    numbers = lambda part, name: {int(i) for i in (payload.get(part) or {}).get(name) or [] if str(i).isdigit()}
    out = {}
    with store.lock, store.catalog_scope():
        project = store.project(payload.get('projectId'), writable=True)
        drafts = live_tables(project, api)  # the window names only the rows in question; its other new rows have numbers too
        for name, rows in (payload.get('rows') or {}).items():
            if name not in STORY_ROWS or not isinstance(rows, dict):
                continue
            disk = store.editing_rows(project, name)
            mine = lambda key, row: isinstance(row, dict) and all(disk[key].get(f) == v for f, v in row.items())
            told, same = numbers('clash', name), numbers('equal', name) if isinstance(payload.get('equal'), dict) else None
            clash = [str(k) for k, row in rows.items() if str(k).isdigit() and (int(k) in told or str(k) in disk and not ((same is None or int(k) in same) and mine(str(k), row)))]
            if not clash:
                continue
            used, factor = {int(k) for k in {**store.catalog_rows(name), **disk} if str(k).isdigit()} | {int(i) for i in [*rows, *((drafts.get(name) or {}).get('set') or {})] if str(i).isdigit()} | numbers('used', name), {'EvtCfg': 0, 'TalkCfg': 1000, 'OptionCfg': 100}[name]
            for ident in clash:
                start = int(ident) + 1
                free = next((n for n in range(start, (int(ident) // factor + 1) * factor if factor else start + 100000) if n not in used), None)
                if free is None:
                    free = int(store.record_ids.allocate(name, {str(n): {} for n in used}, None))
                used.add(free)
                out.setdefault(name, {})[ident] = free
        return {'mappings': out, 'saves': saves(editor_state(project, api))}


def saves(state):
    """The last saves that made new story rows or renumbered them: [{n, id, mappings}], oldest first."""
    found = state.get('saves')
    return [s for s in found if isinstance(s, dict) and isinstance(s.get('n'), int)] if isinstance(found, list) else []


def log_save(state, ident, mappings):
    past = saves(state)
    row = {'n': (past[-1]['n'] if past else 0) + 1, **({'id': ident} if ident else {}), **({'mappings': mappings} if mappings else {})}
    past, size = [*past, row][-24:], 0
    for index in range(len(past) - 1, -1, -1):  # a renumbering of a long event is large; keep the recent ones
        size += sum(len(m) for m in past[index].get('mappings', {}).values())
        if size > 6000 and index < len(past) - 1:
            past = past[index + 1:]
            break
    state['saves'] = past


def _story_raw(store, project, payload, api):
    """Last resort for a story the save route cannot digest: rows and folders as they are, checks left to the overview."""
    changes, tables = {}, {}
    for key, filename in api.TABLES.items():
        name = filename[:-5]
        if key == 'talks' and 'talkPatch' in payload:
            patch = payload['talkPatch']
            tables[name] = {**{k: v for k, v in store.editing_rows(project, 'TalkCfg').items() if k not in {str(i) for i in patch['deleted']}}, **patch['upsert']}
        elif isinstance(payload.get(key), dict):
            inherited, old = store.catalog_rows(name), store.editing_rows(project, name)
            tables[name] = {k: v for k, v in payload[key].items() if k in old or inherited.get(k) != v}
    for name, rows in tables.items():
        changes['Cfgs/zh-cn/' + name + '.json'] = api.json_bytes(store.preserve_editing_rows(project, name, rows) if project.original_mode else rows)
    if project.original_mode:
        import original_mode
        changes = original_mode.compact_changes(store, project, changes, api)
    state = editor_state(project, api)
    for key in ('branchFolders', 'premises', 'talkOwners', 'externalDialogueFolders', 'externalDialogueIds', 'protagonistGender', 'eventGrades', 'pinnedIds', 'order'):
        if key in payload:
            state[key] = payload[key]
    if payload.get('saveId') or payload.get('idMappings'):
        log_save(state, payload.get('saveId'), payload.get('idMappings'))
    changes['StudentAgeStudio/editor-state.json'] = api.json_bytes(state)
    backup = store.commit(project, changes, payload['revision'], raw=True)
    revision = store.revision(project)
    if 'talkGeneration' in payload:
        store.talk_segments.saved(project, payload['talkGeneration'], revision, story_saved=True)
    return {'ok': True, 'revision': revision, 'backup': backup}


def _apart(store, project, payload, api):
    """Windows count on by themselves in numbered lists, a conversation or the posts of a blog, so two of them may have
    given out the same number. The one that saves later gets the next free ones, together with everything in this save that
    points at them. {table: {old number: new number}}"""
    import bench_api
    from record_ids import CHILDREN, DERIVED
    single = {child for children in CHILDREN.values() for child in children} | {n for n in bench_api.SIDE if n not in ('EventFolderCfg', 'StoryOutlineCfg')}  # one row for each person, item, event or switch
    tables, moved = payload['tables'], {}
    with store.catalog_scope():
        for name, value in sorted(tables.items(), key=lambda t: t[0] in DERIVED):  # an owner before what is numbered after it
            if name in STORY_ROWS or not ROWS.fullmatch(name) or not isinstance(value, dict) or not isinstance(value.get('set'), dict) or not isinstance(value.get('base'), dict):
                continue  # without the rows as they were read there is no telling a new one from a changed one
            base = value['base']
            new = {str(k): v for k, v in value['set'].items() if isinstance(v, dict) and str(k).isdecimal() and str(k) not in base}
            parent, factor = DERIVED.get(name, (None, 100 if name == 'PhoneMsgCfg' else 0))
            for ident in [k for k in new if parent and int(k) // factor in moved.get(parent, {})]:  # goes with its owner
                moved.setdefault(name, {})[int(ident)] = moved[parent][int(ident) // factor] * factor + int(ident) % factor
                new.pop(ident)
            try:
                disk, inherited = (bench_api._side(store, project, name, api), {}) if name in bench_api.SIDE else (store.editing_rows(project, name), store.catalog_rows(name))
            except Exception:
                continue  # an unreadable table is reported where it is written
            window, there = _window(payload.get('window')), _key(project)
            clash = [k for k, row in new.items() if k in disk and k not in inherited and (_made.get((there, name, k), window) != window or not all(disk[k].get(f) == v for f, v in row.items()))]
            if not clash or name in single:
                continue  # there is no other number for it
            used = {int(k) for k in {**inherited, **disk, **value['set']} if str(k).isdecimal()}
            for ident in sorted(map(int, clash)):
                free = next((n for n in range(ident + 1, (ident // factor + 1) * factor if factor else ident + 100000) if n not in used), None)
                if free is not None:
                    used.add(free)
                    moved.setdefault(name, {})[ident] = free
    return moved


def _renamed(store, moved, payload):
    """The same save with the new numbers, in the rows themselves and wherever a row of this save names them."""
    links = {name: {str(old): new for old, new in rows.items()} for name, rows in moved.items()}
    def follow(name, value):
        if not isinstance(value, dict) or not isinstance(value.get('set'), dict):
            return value
        own, rows = moved.get(name, {}), store.record_ids.rewrite(name, value['set'], links)
        rows = {str(own.get(int(k), k)) if str(k).isdecimal() else k: {**row, 'id': own[int(k)]} if str(k).isdecimal() and int(k) in own and isinstance(row, dict) else row for k, row in rows.items()}
        return {**value, 'set': rows}
    out = {**payload, 'tables': {n: v if n in (MANIFEST, *STORY_ROWS) else follow(n, v) for n, v in payload['tables'].items()}}
    if isinstance(payload.get('story'), dict) and isinstance(payload['story'].get('rows'), dict):
        out['story'] = {**payload['story'], 'rows': {k: follow({'talks': 'TalkCfg', 'options': 'OptionCfg', 'events': 'EvtCfg'}.get(k, ''), v) if k in ('talks', 'options', 'events') else v for k, v in payload['story']['rows'].items()}}
    return out


# ── 轮流 ── a window that had to start its save over keeps the others off for a moment. Otherwise it would never get through
# while an assistant or another window writes without a pause. The note lies beside the drafts, where every program sees it.
TURN = 2.5


def _turn_file(project):
    return _folders()[0] / (_key(project) + '.turn')


def _wait_for_turn(project, window):
    """Let the window that has the turn go first, but never wait longer than its turn can last. No lock is held meanwhile."""
    end = time.monotonic() + TURN
    while time.monotonic() < end:
        try:
            path = _turn_file(project)
            holder, age = path.read_text(encoding='utf-8'), time.time() - path.stat().st_mtime
        except OSError:
            return
        if holder == window:
            return
        if not -1 < age < TURN:  # that window is gone or has given up
            return _turn(project, holder, False)
        time.sleep(.04)


def _turn(project, window, take):
    path = _turn_file(project)
    try:
        if take:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(window, encoding='utf-8')
        elif path.read_text(encoding='utf-8') == window:
            path.unlink()
    except OSError:
        pass


# ── 一次保存 ──
def run(store, payload, api):
    project_id, notes, me = payload.get('projectId'), [], _window(payload.get('window'))
    project = store.project(project_id, writable=True)
    _wait_for_turn(project, me)
    if isinstance(payload.get('moves'), int) and payload['moves'] != len(store.record_ids.moved(project.id)):
        # records have got other numbers since this window last read: under the old ones its changes would come back as new records, or land on another
        return {'ok': False, 'follow': True, 'failed': [], 'notes': [], 'revision': store.revision(project)}
    out, window = {'ok': True, 'failed': []}, payload.get('open') if isinstance(payload.get('open'), dict) else {}
    trail, lost = store.trail(reset=True), []
    with store.lock:
        start = store.revision(project)
        aligned = bool(window) and _known(store, project, window.get('revision'), window.get('generation'), start)
    moved = _apart(store, project, payload, api) if isinstance(payload.get('tables'), dict) else {}
    if moved:
        payload = _renamed(store, moved, payload)
        out['moved'] = {n: {str(a): b for a, b in rows.items()} for n, rows in moved.items()}
        for name, rows in moved.items():
            if name == next(iter(moved)):
                notes.append({'table': name, 'message': f'“{_label(store, name)}”中有 {len(rows)} 条内容与别处同时新增的内容编号相同，已改用新的编号，两边的内容均已保留。' + ('' if name in SIDE_LABELS else '请检查先后顺序。')})
    with patience(1.2):  # a file held by another program is tried again a moment later, not waited for here
        if isinstance(payload.get('story'), dict):
            try:
                out['story'] = _steady(lambda: _story(store, project_id, payload['story'], notes, api, lost))
                if out['story'].get('rebase'):
                    if payload.get('again'):
                        _turn(project, me, True)
                    return {**out, 'ok': False, 'notes': [], 'revision': out['story']['revision']}
                out['failed'] += [{'table': api.TABLES.get(k, k)[:-5], 'story': True, 'key': k, 'message': '文件无法读取，这部分修改暂未写入。'} for k in out['story'].get('unwritten') or []]
            except Exception as error:
                out['failed'].append({'table': 'EvtCfg', 'story': True, 'message': _why(store, 'EvtCfg', error)})
        if payload.get('tables'):
            if not isinstance(payload['tables'], dict):
                raise api.ApiError('修改内容的格式无效。')
            out['tables'], failed, more = _tables(store, project_id, payload['tables'], api, lost)
            for name, value in payload['tables'].items():
                if name in out['tables'] and isinstance(value.get('base'), dict):
                    _made.update({(_key(project), name, str(k)): _window(payload.get('window')) for k in value.get('set') or {} if str(k) not in value['base']})
            while len(_made) > 20000:
                _made.pop(next(iter(_made)))
            out['failed'] += failed
            notes += more
    _turn(project, me, False)
    seen = set()
    for note in notes:
        note['message'] = _spoken(store, project, note['message'])
    out['notes'] = [n for n in notes if not (n['message'] in seen or seen.add(n['message']))][:60]
    for entry in out['failed']:
        entry['message'] = _spoken(store, project, entry['message'])
    out['ok'] = not out['failed']
    replaced = _replaced(store, project, payload, out, lost, api)
    if replaced:
        out['replaced'] = replaced
    # The story window stays in step when everything written since it last read came from this very request. Another
    # window may have written before, between or after our own steps: then its version must not be passed off as seen.
    with store.lock:
        out['revision'] = store.revision(project)
        unbroken = all(a[2] == b[1] for a, b in zip(trail, trail[1:])) and (trail[-1][2] if trail else start) == out['revision']
        aligned = aligned and (not trail or trail[0][1] == start)
        if window and unbroken and (aligned or out.get('story') and not out['story'].get('rebased')):
            if window.get('generation'):
                store.talk_segments.saved(project, window['generation'], out['revision'], story_saved=True)
            out['storyRevision'] = out['revision']
    return out


# ── 另一版 ── where two windows, or a window and the assistant, changed the same words, the later save counts. What it
# replaced is kept beside the drafts, in the user's own data folder, until the author puts it away.
_versions_lock = threading.Lock()
FIELDS = {'TalkCfg': {'content': '正文', 'roleName': '显示名称'}, 'OptionCfg': {'content': '选项文字'}, 'EvtCfg': {'title': '事件名称'}, 'EventNoteCfg': {'note': '备注', 'state': '状态'}, 'EventFolderCfg': {'name': '剧情线名称', 'note': '备注'}, 'SwitchNoteCfg': {'name': '开关名称'},
          MANIFEST: {'title': '名称', 'name': '名称', 'description': '简介', 'author': '作者'},
          'StoryOutlineCfg': {'title': '名称', 'premise': '故事核心', 'tone': '基调', 'people': '人物', 'rules': '设定', 'plot': '剧情', 'choices': '选项', 'text': '选项文字', 'leads': '选项走向', 'gains': '收获', 'staging': '演出', 'change': '改动', 'note': '备注'}}


def _version_folders():
    from storage_paths import user_data_root
    return [user_data_root() / 'Versions', Path(tempfile.gettempdir()) / 'StudentAgeStudioVersions']


def versions(project):
    """Every place whose words were replaced: [{id, time, table, key, path, kept, others: [{value, time}], label, name, field}]."""
    found = {}
    for folder in _version_folders():
        try:
            value = json.loads((folder / (_key(project) + '.json')).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for item in value.get('items') or [] if isinstance(value, dict) else []:
            if isinstance(item, dict) and isinstance(item.get('others'), list) and item.get('id') not in found:
                found[item.get('id')] = item
    return sorted(found.values(), key=lambda v: v.get('time') or 0)


def _change_versions(project, change, api):
    """The new list, or None when no folder can be written. The assistant's own program may write at the same moment."""
    with _versions_lock:
        for folder in _version_folders():
            try:
                folder.mkdir(parents=True, exist_ok=True)
                with (folder / (_key(project) + '.lock')).open('a+b') as stream:
                    lock_file(stream)
                    try:
                        for some in _version_folders():
                            settled(some / (_key(project) + '.json'))  # what cannot be read stays beside it
                        items = change(versions(project))[-300:]
                        for other in _version_folders():
                            if other != folder:
                                (other / (_key(project) + '.json')).unlink(missing_ok=True)
                        api.atomic_write(folder / (_key(project) + '.json'), json.dumps({'name': project.name, 'path': str(project.path), 'items': items}, ensure_ascii=False).encode('utf-8'))
                        return items
                    finally:
                        unlock_file(stream)
            except OSError:
                continue
    return None


def _called(store, project, table, key, path, api):
    """How the pages call this place: {label, name, field}."""
    import bench_api
    words, name = FIELDS.get(table) or {}, ''
    field = next((words[p] for p in reversed(path) if p in words), '')
    try:
        if table in ('TalkCfg', 'OptionCfg'):
            state = editor_state(project, api) if table == 'TalkCfg' else {}
            owner = next(iter((state.get('talkOwners') or {}).get(key) or []), int(key) // (1000 if table == 'TalkCfg' else 100))
            group = next((f for f in (state.get('externalDialogueFolders') or {}).values() if isinstance(f, dict) and int(key) in (f.get('talkIds') or [])), None)
            name = str(group.get('name') or '') if group else bench_api.label(store.editing_rows(project, 'EvtCfg').get(str(owner)) or store.catalog_rows('EvtCfg').get(str(owner)) or {})
        elif table != MANIFEST:
            row = (bench_api._side(store, project, table, api) if table in bench_api.SIDE else store.editing_rows(project, table)).get(key) or {}
            part = spot(row, path[:2]) if len(path) > 2 else None
            name = ' · '.join(x for x in (bench_api.label(row), bench_api.label(part) if isinstance(part, dict) else '') if x)
        field = field or next((f.get('label') for f in store.table_schema(table).get('fields', []) if f.get('name') == path[0] and re.search('[\u4e00-\u9fff]', str(f.get('label') or ''))), '')
    except Exception:
        pass  # a name is only a help
    label = _label(store, table)
    return {'label': label if re.search('[\u4e00-\u9fff]', label) else '配置', 'name': name, 'field': field}


def _replaced(store, project, payload, out, lost, api):
    """Keep the words this save put its own over: those the window met while reading and those met while writing."""
    story, failed = out.get('story'), {f.get('table') for f in out['failed']}
    here = set(out.get('tables') or {}) | ({n[:-5] for n in api.TABLES.values()} if story and 'EvtCfg' not in failed else set())
    told = [{'table': x.get('table'), 'key': str(x.get('id')), 'path': x['path'], 'other': x.get('other'), 'kept': x.get('kept')} for x in payload.get('replaced') or [] if isinstance(x, dict) and isinstance(x.get('path'), list) and x['path']]
    found = [x for x in [*told, *lost] if x['table'] in here - failed and worded(x['other']) and x['other'] != x['kept']]
    moved = {t: {str(a): str(b) for a, b in m.items()} for t, m in ((payload.get('story') or {}).get('idMappings') or {}).items() if isinstance(m, dict) and m} if story else {}
    if not found and not (moved and versions(project)):
        return []
    now, mine = round(time.time() * 1000), set()
    found = [{**x, **_called(store, project, x['table'], x['key'], x['path'], api)} for x in found]

    def change(items):
        items = [{**i, 'key': (moved.get(i.get('table')) or {}).get(i.get('key'), i.get('key'))} for i in items]
        for x in found:
            old = next((i for i in items if (i.get('table'), i.get('key'), i.get('path')) == (x['table'], x['key'], x['path'])), None)
            others = [*[o for o in (old or {}).get('others', []) if o.get('value') != x['other']], {'value': x['other'], 'time': now}][-8:]
            entry = {**{k: x[k] for k in ('table', 'key', 'path', 'kept', 'label', 'name', 'field')}, 'id': old['id'] if old else secrets.token_hex(6), 'time': now, 'others': others}
            items = [*(i for i in items if i is not old), entry]
            mine.add(entry['id'])
        return items
    items = _change_versions(project, change, api)
    return [i for i in (change([]) if items is None else items) if i['id'] in mine]


def renumbered(project, mappings, api):
    """Numbers changed on another way than a save: {table: {old: new}}."""
    if versions(project):
        _change_versions(project, lambda items: [{**i, 'key': str((mappings.get(i.get('table')) or {}).get(i.get('key'), i.get('key')))} for i in items], api)


# ── 草稿 ── kept in the user's own data folder, never inside a mod. Every window writes its own file, so two
# windows never erase each other's work; a window that is gone leaves its file to the next one that opens the mod.
class _Process:
    """A file this process keeps locked while it lives, so that others can tell its drafts are still in use."""

    def __init__(self):
        self.id, self.stream, self.seen = secrets.token_hex(6), None, {}

    def hold(self, folder):
        if self.stream:
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
            stream = (folder / f'live-{self.id}.lock').open('a+b')
            lock_file(stream, blocking=False)
            self.stream = stream
        except OSError:
            pass

    def alive(self, folder, value):
        """Whether the window that wrote this draft is still open."""
        if value.get('process') == self.id:
            seen = self.seen.get(value.get('window'))
            return seen is not None and time.monotonic() - seen < 90
        path = folder / f'live-{value.get("process")}.lock'
        if not re.fullmatch(r'[0-9a-f]{12}', str(value.get('process') or '')) or not path.is_file():
            return False
        try:
            with path.open('a+b') as stream:
                lock_file(stream, blocking=False)
                unlock_file(stream)
        except OSError:
            return True
        try:
            path.unlink()
        except OSError:
            pass
        return False


HERE = _Process()


def _folders():
    from storage_paths import user_data_root
    return [user_data_root() / 'Drafts', Path(tempfile.gettempdir()) / 'StudentAgeStudioDrafts']


def _key(project):
    return hashlib.sha256(os.path.normcase(str(project.path.resolve())).encode()).hexdigest()[:24]


def _window(value):
    value = str(value or '')
    return value if re.fullmatch(r'[A-Za-z0-9-]{4,40}', value) else 'main'


def _draft_files(project):
    for folder in _folders():
        try:
            yield from ((folder, p) for p in sorted(folder.glob(_key(project) + '*.json')))
        except OSError:
            continue


def _read_draft(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) and isinstance(value.get('data'), dict) else None
    except (OSError, ValueError):
        return None


def draft(store, project_id, api, window=None):
    """What this window and windows that are gone left unsaved, oldest first."""
    project, window, found, others = store.project(project_id), _window(window), {}, 0
    HERE.seen[window] = time.monotonic()
    for folder, path in _draft_files(project):
        value = _read_draft(path)
        if not value:
            continue
        name = str(value.get('window') or path.stem)
        if name != window and HERE.alive(folder, value):
            others += 1
            continue
        if name not in found or (value.get('time') or 0) > (found[name].get('time') or 0):
            found[name] = {'window': name, 'time': value.get('time') or 0, 'data': value['data']}
    return {'drafts': sorted(found.values(), key=lambda v: v['time']), 'otherWindows': others, 'versions': versions(project)}


def keep_draft(store, payload, api):
    """Write this window's draft, then drop the files of the windows whose work it took over. With `versions` it is about
    the list of replaced words instead: read it, or put some of them away."""
    project, data, window = store.project(payload.get('projectId')), payload.get('data'), _window(payload.get('window'))
    if isinstance(payload.get('versions'), dict):
        drop = payload['versions'].get('drop')
        found = versions(project)
        if drop and found:
            found = _change_versions(project, lambda items: [i for i in items if drop != 'all' and i.get('id') not in drop], api)
            if found is None:
                raise api.ApiError('记录暂时无法写入磁盘。', 507, 'draft_failed')
        return {'ok': True, 'versions': found}
    HERE.seen[window] = None if payload.get('closed') else time.monotonic()
    if payload.get('closed'):
        HERE.seen.pop(window, None)
        if 'data' not in payload:
            return {'ok': True}
    absorbed = {str(w) for w in payload.get('absorbed') or [] if isinstance(w, str)} - {window}
    name = f'{_key(project)}.{window}.json'
    with _draft_lock:
        if data is not None:
            raw = json.dumps({'time': time.time(), 'name': project.name, 'path': str(project.path), 'window': window, 'process': HERE.id, 'data': data}, ensure_ascii=False).encode('utf-8')
            problem, kept = None, None
            for folder in _folders():
                try:
                    folder.mkdir(parents=True, exist_ok=True)
                    HERE.hold(folder)
                    with patience(1):
                        api.atomic_write(folder / name, raw)
                    kept = folder
                    break
                except OSError as error:
                    problem = error
            if kept is None:
                raise api.ApiError(f'草稿写入失败：{wording.why(problem)}。', 507, 'draft_failed') from problem
        for folder, path in _draft_files(project):
            mine = path.name == name
            if mine and data is not None and folder == kept:
                continue
            if mine or absorbed and str((_read_draft(path) or {}).get('window') or path.stem) in absorbed:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
    return {'ok': True}


# ── 未保存的内容 ── for reading only: lists, counts, search and checks show what the author sees.
_live_cache = {}


def live_tables(project, api):
    """{table: {set, remove}} of everything not saved yet, story rows included."""
    stamp = live_stamp(project)
    if stamp is None:
        return {}
    hit = _live_cache.get(_key(project))
    if hit and hit[0] == stamp:
        return hit[1]
    tables = {}
    for value in sorted(filter(None, (_read_draft(p) for _, p in _draft_files(project))), key=lambda v: v.get('time') or 0):
        data = value['data']
        parts = [(k, v) for k, v in (data.get('tables') or {}).items()] + [(api.TABLES.get(k, '')[:-5], v) for k, v in ((data.get('story') or {}).get('rows') or {}).items()]
        for table, change in parts:
            if table and isinstance(change, dict):
                old = tables.get(table) or {}
                fresh, gone = change.get('set') or {}, [str(k) for k in change.get('remove') or []]
                tables[table] = {'set': {**{k: v for k, v in old.get('set', {}).items() if k not in gone}, **fresh}, 'remove': [k for k in [*old.get('remove', []), *gone] if k not in fresh]}
    _live_cache.clear()
    _live_cache[_key(project)] = (stamp, tables)
    return tables


def live(project, name, rows, api):
    """`rows` of one table with the author's unsaved changes on top: for reading only, never for writing."""
    patch = live_tables(project, api).get(name)
    if not patch or not isinstance(rows, dict):
        return rows
    gone = {str(k) for k in patch.get('remove', [])}
    return {**{k: v for k, v in rows.items() if k not in gone}, **patch.get('set', {})}


def laid(project, name, rows, api):
    """The same for a table that something else writes into at this very moment: of each row only what the window has changed in it. `live` has the whole row as
    the window read it last, and that may have been before."""
    for value in sorted(filter(None, (_read_draft(p) for _, p in _draft_files(project))), key=lambda v: v.get('time') or 0):
        change = (value['data'].get('tables') or {}).get(name)
        if isinstance(change, dict) and isinstance(rows, dict):
            mine, gone = _patch(change, api)
            rows = mine.over({k: v for k, v in rows.items() if k not in gone})
    return rows


def live_stamp(project):
    out = []
    for _, path in _draft_files(project):
        try:
            stat = path.stat()
            out.append((path.name, stat.st_mtime_ns, stat.st_size))
        except OSError:
            continue
    return tuple(out) or None
