"""Workbench data for the dedicated editors.

One read returns every table a page needs, one save writes them in a single backed-up transaction.
Also: the record index behind the command palette, "where is this used", original picture names and the
small per-user interface state. Everything goes through StudioStore, so revision checks, ID rules,
warnings and backups are the editor's own.
"""
import functools
from plain import clone, same
import hashlib
import json
import os
import re
import threading
import uuid
from pathlib import Path

import outfits
import references
import save_review
import user_preferences
from platform_support import file_fingerprint

# These tables carry cross-table bookkeeping and keep their own save routes.
OWN_ROUTE = {'TalkCfg', 'OptionCfg', 'EvtCfg', 'PersonCfg', 'KZoneContentCfg', 'KZoneCommentCfg'}
# Just enough of a row to show it in a picker: name first, then what the picker draws next to it.
REF_FIELDS = {
    'ClothTypeCfg': ('name', 'roles', 'blend', 'label', 'sex'), 'PersonOutfitCfg': ('slots',), 'AttrUnitCfg': ('values',), 'AttrUnitCondCfg': ('value',), 'PersonCfg': ('name', 'gender', 'url', 'url2', 'kzoneHeadId', 'init', 'introduction'), 'PersonStateCfg': ('name', 'icon', 'desc', 'attrId', 'duration'), 'TraitsCfg': ('name', 'effect'), 'ItemCfg': ('name', 'icon', 'type', 'desc', 'value', 'sell', 'itemTag'),
    'BookCfg': ('name', 'icon', 'type', 'desc', 'value', 'sell'), 'PersonAttrCfg': ('name', 'tag', 'min', 'max', 'valueInUI', 'sprite', 'order'), 'MapCfg': ('name', 'shortName', 'bg', 'type'),
    'EvtCfg': ('title', 'type', 'npc', 'mapId', 'content'), 'BgCfg': ('name', 'url'), 'CGCfg': ('name', 'urls'), 'AudioCfg': ('name', 'url', 'type'),
    'PersonGrowCfg': ('speciality', 'trait', 'minigame', 'focusAttrId', 'ItemPref'), 'KZoneAvatarCfg': ('name', 'icon', 'url'), 'IntentCfg': ('name', 'title', 'npc'), 'ActionCfg': ('name', 'icon', 'map'), 'EndingPartCfg': ('title', 'desc', 'step', 'type', 'texture'), 'LoveBreakfastCfg': ('npc', 'msgTxt'), 'KZoneContentCfg': ('role', 'content', 'title'), 'KZoneFontCfg': ('name', 'colors', 'show'),
    'KZoneColorCfg': ('name', 'vip', 'img', 'imgColor', 'nameTxt', 'bg', 'navBg', 'navTxt', 'navTxtHighlight', 'itemTimeTxt', 'itemContentTxt', 'btnNormal'), 'LoveVindicateRateCfg': ('favorParms', 'attrParms'),
}
# People save as one unit through character_workbench. Outfit names and romance rules live beside the game's
# tables in StudentAgeStudio/, so the page sees them as two extra tables.
PEOPLE = ('PersonCfg', 'PersonGrowCfg', 'ModFaceCfg', 'KZoneAvatarCfg', 'KZoneProfileCfg')
# The Penguin space keeps its own checks for comment trees and message boards.
SPACE = ('KZoneContentCfg', 'KZoneCommentCfg', 'KZoneProfileCfg', 'KZoneMessageBoardCfg', 'KZoneAvatarCfg')
SWITCH_NAMES = 'StudentAgeStudio/switch-names.json'
CLOSING = {1, 10, 11, 12, -11}  # the shared 确定 buttons: they end a dialogue and are no choice
SPEECHLESS = {36, 37, 38, 50, 51, 60}  # kinds of events that run their own effect although they have lines
# The author's own bookkeeping. The game never reads it: names of switches, storylines the events are sorted into,
# and the state and remarks of each event.
NOTES = {'SwitchNoteCfg': SWITCH_NAMES, 'EventFolderCfg': 'StudentAgeStudio/event-folders.json', 'EventNoteCfg': 'StudentAgeStudio/event-notes.json', 'StoryOutlineCfg': 'StudentAgeStudio/outlines.json'}
SIDE = {**NOTES, 'PersonOutfitCfg': 'StudentAgeStudio/character-outfits.json', 'PersonRomanceCfg': 'StudentAgeStudio/character-romance.json'}
NAME_FIELDS = ('name', 'title', 'big', 'txt', 'text', 'content', 'desc', 'answer', 'username', 'msgTxt', 'dsc')
_index_lock = threading.Lock()
_switch_cache = {}
_answers = {}
_working = {}
HELD_BYTES = 64 * 1024 * 1024
LISTED = 20000  # records of one table the palette can find
_held = {}  # {file: (state of the file, rows, bytes)}
_laid = {}  # {(mod, table): (saved rows, unsaved changes, both together)}
_stories = {}


class Rows(dict):
    """Rows of one table, parsed once for each state of its file and shared by everything that only reads: nobody writes into them.
    What has been worked out from them stays with them. `over`: (the saved rows, the numbers with unsaved changes)."""
    __slots__ = ('known', 'over')

    def __init__(self, rows=(), over=None):
        super().__init__(rows)
        self.known, self.over = {}, over

    def once(self, what, work):
        if what not in self.known:
            self.known[what] = work(self)
        return self.known[what]


def at_once(key, work, lock):
    """When several windows or pages ask for the same heavy answer, it is worked out once and all of them get it.
    Whoever already holds the lock on the mods works it out alone: the other one may be waiting for that lock."""
    if lock._is_owned():
        return work()
    with _index_lock:
        task = _working.get(key)
        mine = task is None
        if mine:
            task = _working[key] = {'done': threading.Event()}
    if not mine:
        task['done'].wait(120)
        if 'value' in task:
            return task['value']
        return work()
    try:
        task['value'] = work()
        return task['value']
    finally:
        with _index_lock:
            _working.pop(key, None)
        task['done'].set()


def kept(work):
    """The overview and the event page ask for these again whenever they are shown. The answer only depends on the files
    of the mod and on the drafts, so it is worked out once for each state of them."""
    @functools.wraps(work)
    def answer(store, project_id, api):
        import save_all
        project = store.project(project_id)
        state = lambda: (store.revision(project), store.table_stamp(), save_all.live_stamp(project))
        key, before = (work.__name__, str(project.path), project.original_mode), state()
        with _index_lock:
            found = _answers.get(key)
        if found and found[0] == before:
            return found[1]
        value = at_once((key, before), lambda: work(store, project_id, api), store.lock)
        if state() == before:  # not while something was being written
            with _index_lock:
                _answers.pop(key, None)
                _answers[key] = (before, value)
                while len(_answers) > 8:
                    del _answers[next(iter(_answers))]
        return value
    return answer


_MARKS = re.compile(r'</?(?:color|size|b|i|u|s|sup|sub|font|material|align|link|sprite)(?:=[^>]*)?>')


def _plain(value):
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, str) and v.strip()), '')
    if not isinstance(value, str):
        return ''
    return (_MARKS.sub('', value) if '<' in value else value).strip()


def label(row):
    for field in NAME_FIELDS:
        text = _plain(row.get(field))
        if text:
            return text.replace('\n', ' ')[:60]
    return ''


def _names(value):
    return [n for n in (value or '').split(',') if re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*Cfg', n)][:40]


def _local(store, project, name, api):
    return api.read_json(api.safe_path(project.path, 'Cfgs/zh-cn/' + name + '.json'), {})


def _is_row(key, value):
    return isinstance(value, dict) and str(key).lstrip('-').isdecimal()


def _saved(project, name, api):
    """The rows of one table as its file holds them. What is no row of a table is left out: the check of the mod reports it,
    and one damaged entry never closes a page. A file nobody can read raises."""
    path = api.safe_path(project.path, 'Cfgs/zh-cn/' + name + '.json')
    try:
        stamp, size = file_fingerprint(path), path.stat().st_size
    except OSError:
        return Rows()
    key = str(path)
    with _index_lock:
        found = _held.pop(key, None)
        if found and found[0] == stamp:
            _held[key] = found  # the one used last goes last
            return found[1]
    data = api.read_json(path, {})
    rows = Rows((k, v) for k, v in data.items() if _is_row(k, v)) if isinstance(data, dict) else Rows()
    with _index_lock:
        _held[key] = (stamp, rows, size)
        while len(_held) > 1 and sum(v[2] for v in _held.values()) > HELD_BYTES:
            del _held[next(iter(_held))]
    return rows


def _live(store, project, name, api):
    """Same rows with unsaved changes included, for lists, counts and checks. For reading only."""
    import save_all
    try:
        rows = _saved(project, name, api)
    except api.ApiError:
        rows = Rows()
    patch = save_all.live_tables(project, api).get(name)
    if not patch:
        return rows
    key = (str(project.path), name)
    with _index_lock:
        found = _laid.get(key)
    if found and found[0] is rows and found[1] is patch:
        return found[2]
    fresh, gone = {str(k): v for k, v in patch.get('set', {}).items()}, {str(k) for k in patch.get('remove', [])}
    both = Rows(rows if not gone else ((k, v) for k, v in rows.items() if k not in gone), (rows, {*fresh, *gone}))
    both.update((k, v) for k, v in fresh.items() if _is_row(k, v))
    for k in [k for k, v in fresh.items() if k in both and not _is_row(k, v)]:
        del both[k]
    with _index_lock:
        _laid.pop(key, None)
        _laid[key] = (rows, patch, both)
        while len(_laid) > 60:
            del _laid[next(iter(_laid))]
    return both


def _texts(rows):
    """{number: its words in small letters} of dialogue or options, for looking something up."""
    def words(row):
        return _plain(row.get('content')).replace('\n', ' ').lower()

    def work(rows):
        if not rows.over:
            return {k: words(r) for k, r in rows.items()}
        saved, changed = rows.over
        out = dict(_texts(saved))
        for k in changed:
            if k in rows:
                out[k] = words(rows[k])
            else:
                out.pop(k, None)
        return out
    return rows.once('texts', work)


def _told(rows):
    """(how much has been written, {speaker: lines}) of the dialogue."""
    def of(row):
        return len(_plain(row.get('content'))), next(iter(_whole(row.get('roleIds'))), 0)

    def work(rows):
        if not rows.over:
            written, voices = 0, {}
            for size, who in map(of, rows.values()):
                written += size
                if who:
                    voices[who] = voices.get(who, 0) + 1
            return written, voices
        saved, changed = rows.over
        written, voices = _told(saved)
        voices = dict(voices)
        for k in changed:
            for sign, row in ((-1, saved.get(k)), (1, rows.get(k))):
                size, who = of(row) if row else (0, 0)
                written += sign * size
                if who:
                    voices[who] = voices.get(who, 0) + sign
        return written, voices
    return rows.once('told', work)


def _names_of(store, project, api):
    import save_all
    return sorted({f[:-5] for f in store.cfg_files(project) if f.endswith('Cfg.json')} | {n for n in save_all.live_tables(project, api) if n.endswith('Cfg')})


def _goal_images(project, api):
    """Person rows that only hold a goal picture. They are not characters and stay out of every list."""
    from goal_workbench import IMAGE_META
    path = project.path / IMAGE_META
    found = api.read_json(path, {}) if path.is_file() else {}
    return [str(k) for k in found] if isinstance(found, dict) else []


def _side(store, project, name, api):
    try:
        rows = store.api_romance(project) if name == 'PersonRomanceCfg' else api.read_json(api.safe_path(project.path, SIDE[name]), {})
    except api.ApiError:
        if name not in NOTES:
            raise
        rows = {}  # storylines, remarks and switch names are the editor's own notes: a damaged file never blocks a page
    if name in NOTES and not isinstance(rows, dict):
        return {}
    if name == 'PersonOutfitCfg':
        from character_workbench import migrate_outfits
        return {k: {'id': int(k), 'slots': v} for k, v in migrate_outfits(rows).items() if isinstance(v, dict) and k.isdigit()}
    return {k: {**v, 'id': int(k)} for k, v in rows.items() if isinstance(v, dict) and str(k).isdigit()}


def _switch_names(rows, api):
    """The game keeps no name for a switch, so the author's own names live beside the tables."""
    if not isinstance(rows, dict) or len(rows) > 5000:
        raise api.ApiError('开关名称格式无效。')
    out = {}
    for key, row in rows.items():
        if not str(key).isdigit() or not isinstance(row, dict):
            raise api.ApiError('开关名称格式无效。')
        value = {k: str(row.get(k) or '').strip()[:n] for k, n in (('name', 200), ('note', 200000))}
        if any(value.values()):
            out[str(key)] = {k: v for k, v in value.items() if v}
    return out


def _event_notes(name, rows, api):
    """Storylines: {id: {name, color, order, note, events}}. Remarks: {event id: {state, note, called}}, called: the author says that something else plays it."""
    if not isinstance(rows, dict) or len(rows) > 20000:
        raise api.ApiError('事件分组的格式无效。')
    if name == 'StoryOutlineCfg':
        import studio_outline
        return studio_outline.stored(rows)
    out = {}
    for key, row in rows.items():
        if not str(key).isdigit() or not isinstance(row, dict):
            continue
        if name == 'EventNoteCfg':
            value = {**{k: str(row.get(k) or '')[:n] for k, n in (('state', 20), ('note', 200000)) if row.get(k)}, **({'called': 1} if row.get('called') else {})}
            if value:
                out[str(key)] = value
            continue
        out[str(key)] = {'name': str(row.get('name') or '未命名剧情线')[:200], 'color': str(row.get('color') or '')[:20], 'order': row.get('order') if isinstance(row.get('order'), (int, float)) else int(key),
                         'note': str(row.get('note') or '')[:200000], 'events': list(dict.fromkeys(int(i) for i in row.get('events') or [] if isinstance(i, (int, float)) and i > 0))}
    return out


def _known_switches(store):
    """Meanings of the original switches, as listed for the condition and effect pickers."""
    out = {}
    for kind in ('condition', 'effect'):
        try:
            rows = json.loads((Path(__file__).parent / (kind + '-templates.json')).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for row in rows if isinstance(rows, list) else rows.get('templates', []):
            for field in row.get('parameters') or []:
                if isinstance(field, dict) and (field.get('range') or {}).get('table') == 'ToggleCfg':
                    out.update({str(int(i)): str(text) for i, text in field.get('suggest') or []})
    return out


def _switch_rows(store, project, rows, api):
    import save_all
    known, own = _known_switches(store), save_all.live(project, 'SwitchNoteCfg', _side(store, project, 'SwitchNoteCfg', api), api)
    keys = {k for k in {*rows, *known, *own} if str(k).isdecimal()}
    return {k: {'name': (own.get(k) or {}).get('name') or known.get(k) or ('原版开关 ' if k in store.catalog_rows('ToggleCfg') else '开关 ') + k} for k in sorted(keys, key=int)}


def new_record(store, payload, api):
    """Create a switch or a line of game text from inside a condition or effect. Saved at once, like a new dialogue."""
    table, name = payload.get('table'), str(payload.get('name') or '').strip()
    if table not in ('ToggleCfg', 'TextCfg') or not name:
        raise api.ApiError('请填写内容。')
    with store.lock:
        project = store.project(payload.get('projectId'), writable=True)
        revision = store.revision(project)
        save_review.revision(payload, revision, api.ApiError, '配置已被其他窗口或游戏修改，请重新载入。')
        rows, names = _local(store, project, table, api), _side(store, project, 'SwitchNoteCfg', api) if table == 'ToggleCfg' else {}
        ident = int(store.record_ids.allocate(table, {**store.catalog_rows(table), **rows, **names}))
        rows = {**rows, str(ident): {'id': ident, 'cond': []} if table == 'ToggleCfg' else {'id': ident, 'text': name[:2000], 'icon': None}}
        changes = {f'Cfgs/zh-cn/{table}.json': api.json_bytes(rows)}
        if table == 'ToggleCfg':
            changes[SWITCH_NAMES] = api.json_bytes(_switch_names({**names, str(ident): {'name': name}}, api))
        store.commit(project, changes, revision)
        return {'ok': True, 'id': ident, 'name': name, 'revision': store.revision(project)}


def _given(store, name):
    """The fields of a table that hold effects. All other lists of numbers are asked for, not handed out."""
    return {field for field, kind in references.commands(store.table_schema(name).get('fields', [])).items() if kind == 'effect'}


def _switch_scan(tables, given):
    """Rows that turn a switch on or off, or read it: {id: [[how, table, row id, field]]}."""
    out = {}
    def walk(value, name, key, field, reads):
        if not isinstance(value, list):
            return
        if len(value) > 2 and value[0] == 100 and value[1] in (10, -10) and all(isinstance(v, (int, float)) for v in value[2:]):
            for ident in value[2:3]:
                how = ('is' if value[1] > 0 else 'not') if reads else 'on' if value[1] > 0 else 'off'
                out.setdefault(str(int(ident)), []).append([how, name, key, field])
            return
        for item in value:
            walk(item, name, key, field, reads)
    for name, rows in tables:
        gives = given(name)
        for key, row in rows.items() if isinstance(rows, dict) else ():
            for field, value in row.items() if isinstance(row, dict) else ():
                if isinstance(value, list) and value:
                    walk(value, name, key, field, field not in gives and field not in references.GIVING)
    return out


@kept
def switches(store, project_id, api):
    """Every switch with the places that set or test it, in this mod and in the original game."""
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        stamp = store.table_stamp()
        if _switch_cache.get('stamp') != stamp:
            tables, said = store.catalog().get('tables') or {}, {n: store.original_dialogue.holding(n, '[100') for n in ('TalkCfg', 'OptionCfg')}  # lines and options lie beside the catalogue
            uses = _switch_scan([*((n, tables[n]) for n in tables if n not in said), *said.items()], lambda name: _given(store, name))
            _switch_cache.update(stamp=stamp, uses=uses, said={(name, key): said[name][key] for found in uses.values() for _, name, key, _ in found if name in said})
        native, lines = _switch_cache['uses'], _switch_cache['said']
        here = {name: _live(store, project, name, api) for name in _names_of(store, project, api)}
        mine = _switch_scan(here.items(), lambda name: _given(store, name))
        titles = functools.lru_cache(None)(lambda name: {f.get('name'): f.get('label') for f in store.table_schema(name).get('fields', []) if isinstance(f, dict)})

        def show(found, own):
            return [{'how': how, 'table': name, 'id': key, 'label': label((here[name].get(key) if own else store.catalog_rows(name).get(key) or lines.get((name, key))) or {}), 'field': titles(name).get(field) or field, 'own': own} for how, name, key, field in found[:400]]
        native = {k: kept for k, found in native.items() if (kept := [u for u in found if u[2] not in here.get(u[1], ())])}  # what the mod has rewritten counts as the mod's
        return {'uses': {k: show(mine.get(k, []), True) + show(native.get(k, []), False) for k in sorted(set(mine) | set(native), key=int)}}


def _save_space(store, payload, incoming, api):
    """Posts with their comments, then the profiles, boards and avatars, each through the editor that checks them."""
    with store.lock:
        project = store.project(payload.get('projectId'), writable=True)
        ident, revision, backup = payload.get('projectId'), payload.get('revision'), None
        if {'KZoneContentCfg', 'KZoneCommentCfg'} & set(incoming):
            done = store.social.save({'projectId': ident, 'revision': revision, 'complete': payload.get('complete'), 'editor': {}, **{k: incoming.get(n) if n in incoming else store.social.local(project, n) for k, n in (('posts', 'KZoneContentCfg'), ('comments', 'KZoneCommentCfg'))}})
            revision, backup = done['revision'], done.get('backup')
        homes = {k: incoming[n] for k, n in (('profiles', 'KZoneProfileCfg'), ('messages', 'KZoneMessageBoardCfg'), ('avatars', 'KZoneAvatarCfg')) if n in incoming}
        if homes:
            done = store.space.save({'projectId': ident, 'revision': revision, 'complete': payload.get('complete'), **homes})
            revision, backup = done['revision'], backup or done.get('backup')
        return {'ok': True, 'revision': revision, 'backup': backup, 'tables': {n: store.editing_rows(project, n) for n in incoming}, 'warnings': []}


def _save_people(store, payload, incoming, api):
    import character_workbench
    if set(incoming) - set(PEOPLE) - set(SIDE):
        raise api.ApiError('人物资料要单独保存。')
    with store.lock:
        project = store.project(payload.get('projectId'), writable=True)
        tables = {n: incoming[n] if n in incoming else store.editing_rows(project, n) for n in PEOPLE}
        side = {n: incoming[n] if n in incoming else _side(store, project, n, api) for n in SIDE if n not in NOTES}
    plain = lambda row: {k: v for k, v in row.items() if k != 'id'}
    result = character_workbench.save(store, {**payload, 'tables': tables, 'outfits': {k: v.get('slots', {}) for k, v in side['PersonOutfitCfg'].items()},
                                              'romance': {k: plain(v) for k, v in side['PersonRomanceCfg'].items()}}, api)
    rows = {**result['tables'], 'PersonOutfitCfg': {k: {'id': int(k), 'slots': v} for k, v in result['outfits'].items()}, 'PersonRomanceCfg': {k: {**v, 'id': int(k)} for k, v in result['romance'].items()}}
    # Saving a new social person may add a growth record, so everything the page holds is returned.
    return {'ok': True, 'revision': result['revision'], 'backup': None, 'tables': rows, 'sync': True, 'warnings': []}


def read(store, project_id, tables, refs, known, api):
    """`known` lists tables whose original rows this window already holds for the current catalogue stamp."""
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        stamp = hashlib.sha256(repr(store.table_stamp()).encode()).hexdigest()[:16]
        have = set(_names(known.split(':', 1)[1])) if known.startswith(stamp + ':') else set()
        out = {}
        for name in _names(tables):
            if name in SIDE:
                out[name] = {'local': _side(store, project, name, api), 'original': {}, 'label': '', 'fields': [], 'editExistingOnly': False, 'warnings': []}
                continue
            try:
                data = store.table(project_id, name)
            except api.ApiError as error:  # one unreadable file must not keep the rest of the page closed
                if error.status not in (400, 413, 422):
                    raise
                schema = store.table_schema(name)
                out[name] = {'local': {}, 'label': schema.get('label', name), 'fields': schema.get('fields', []), 'editExistingOnly': bool(schema.get('editExistingOnly')),
                             'warnings': [error.message], 'unreadable': True, **({} if name in have else {'original': store.catalog_rows(name)})}
                continue
            schema = data['schema']
            entry = {'local': data['localRows'], 'label': schema.get('label', name), 'fields': schema.get('fields', []),
                     'editExistingOnly': bool(schema.get('editExistingOnly')), 'warnings': data.get('warnings', [])}
            if name == 'PersonCfg':
                entry['hidden'] = _goal_images(project, api)
            if name not in have:
                entry['original'] = data['referenceRows']
            out[name] = entry
        links = {}
        for name in _names(refs):
            if name == 'TalkCfg':
                continue  # Dialogue is looked up by ID, never sent whole.
            fields = REF_FIELDS.get(name)
            try:
                local = _side(store, project, name, api) if name in SIDE else _local(store, project, name, api)
            except api.ApiError:
                local = {}
            merged = {**store.catalog_rows(name), **(local if isinstance(local, dict) else {})}
            if name == 'ClothTypeCfg':
                merged = outfits.described(merged)
            hidden = {k: merged.pop(k) for k in _goal_images(project, api) if k in merged} if name == 'PersonCfg' else {}
            if hidden:
                links['PersonCfg:goal'] = {k: {f: v[f] for f in ('name', 'url', 'url2') if v.get(f)} for k, v in hidden.items() if isinstance(v, dict)}
            links[name] = {key: {**({'id': int(key)} if str(key).lstrip('-').isdigit() else {}), **({f: row[f] for f in fields if row.get(f) not in (None, '', [], 0)} if fields else {'name': label(row)})}
                           for key, row in merged.items() if isinstance(row, dict)}
            if name == 'ToggleCfg':
                links[name] = _switch_rows(store, project, links[name], api)
            links[name + ':own'] = [k for k in local] if isinstance(local, dict) else []
        return {'project': project.public(), 'revision': store.revision(project), 'stamp': stamp, 'tables': out, 'refs': links, 'moves': len(store.record_ids.moved(project.id))}


def save(store, payload, api):
    """Commit several plain tables together. Rows left out of a table are removed from the mod only."""
    incoming = payload.get('tables')
    if not isinstance(incoming, dict) or not incoming or len(incoming) > 400:
        raise api.ApiError('没有收到要保存的配置。')
    if set(incoming) <= set(SPACE):
        return _save_space(store, payload, incoming, api)
    if set(incoming) & set(SPACE) and not set(incoming) & {'PersonCfg', 'PersonGrowCfg', 'ModFaceCfg', 'PersonOutfitCfg', 'PersonRomanceCfg'}:
        # Avatars beside plain tables: each part goes through the editor that checks it.
        first = _save_space(store, payload, {k: v for k, v in incoming.items() if k in SPACE}, api)
        second = save(store, {**payload, 'revision': first['revision'], 'tables': {k: v for k, v in incoming.items() if k not in SPACE}}, api)
        return {**second, 'backup': first['backup'] or second['backup'], 'tables': {**first['tables'], **second['tables']}}
    if set(incoming) & (set(PEOPLE) | set(SIDE) - set(NOTES)):
        return _save_people(store, payload, incoming, api)
    with store.lock, store.catalog_scope():
        project = store.project(payload.get('projectId'), writable=True)
        revision = store.revision(project)
        save_review.revision(payload, revision, api.ApiError, '配置已被其他窗口或游戏修改，请重新载入。')
        notes, changes, removals = [], {}, {}
        kept = [name for name in incoming if name in NOTES]
        for name in kept:
            changes[NOTES[name]] = api.json_bytes(_switch_names(incoming[name], api) if name == 'SwitchNoteCfg' else _event_notes(name, incoming[name], api))
        incoming = {k: v for k, v in incoming.items() if k not in NOTES}
        # Read only the tables being saved; the whole mod is read just when a deletion needs checking.
        proposed, unreadable = store.readable_maps(project, {store.table_name(n) + '.json' for n in incoming})
        for requested, rows in incoming.items():
            name = store.table_name(requested)
            if name in OWN_ROUTE:
                raise api.ApiError(name + ' 请在对应的编辑页面保存。')
            filename = name + '.json'
            if filename in unreadable:
                raise unreadable[filename]
            old, inherited = proposed.get(filename, {}), store.catalog_rows(name)
            rows = api.validate_map(rows, name, allow_zero='0' in old or '0' in inherited)
            rows, more = api.native_submission_rows(rows, name)
            notes.extend(more)
            rows = store.preserve_editing_rows(project, name, rows)
            store.validate_fields(name, rows, {**inherited, **old})
            # Unknown fields written by other tools survive an edit here.
            revised = clone(rows) if payload.get('complete') else {key: {**old.get(key, {}), **clone(row)} for key, row in rows.items()}
            removals[name] = (set(old) - set(revised) - set(inherited), {**inherited, **revised})
            if not same(revised, old):
                changes['Cfgs/zh-cn/' + filename] = api.json_bytes(revised)
            proposed[filename] = revised
        if any(removed for removed, _ in removals.values()):
            proposed = {**store.readable_maps(project)[0], **proposed}
        for name, (removed, rows) in removals.items():
            used = store.deletion_references(project, name, removed, rows, proposed) if removed else []
            if used:
                save_review.warn(api.ApiError, '以下位置仍引用被删除的内容，保存后这些关联可能失效：' + '；'.join(used), 409, 'referenced')
        backup = store.commit(project, changes, revision) if changes else None
        return {'ok': True, 'revision': store.revision(project), 'backup': backup,
                'tables': {**{n: store.editing_rows(project, n) for n in removals}, **{n: _side(store, project, n, api) for n in kept}},
                'warnings': notes + (list(getattr(store, 'commit_warnings', [])) if changes else [])}


def index(store, project_id, api):
    """Every record of this mod as [table, id, label] for the palette and the overview counts."""
    with store.lock:
        project = store.project(project_id)
        names = _names_of(store, project, api)
    rows, counts, words, lead = [], {}, 0, None
    for name in names:
        data, hidden = _live(store, project, name, api), set(_goal_images(project, api)) if name == 'PersonCfg' else ()
        if name == 'TalkCfg':  # lines are counted, not listed: the story page has its own full-text search
            words, voices = _told(data)
            lead = max(voices, key=voices.get) if any(voices.values()) else None
        elif name != 'OptionCfg':
            rows.extend(e for e in data.once('listed', lambda data: [[name, k, label(r)] for k, r in data.items()][:LISTED]) if e[1] not in hidden)
        shown = len(data) - sum(k in data for k in hidden)
        if shown:
            counts[name] = shown
    return {'records': rows, 'counts': counts, 'words': words, 'lead': lead, 'cover': (project.path / 'preview.jpg').is_file()}


def usages(store, project_id, table, ident, api):
    """Where a record is referenced: [{table, id, label, field}]. Uses the same rules as the delete check."""
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        name = store.table_name(table)
        here = {n + '.json': _live(store, project, n, api) for n in {*_names_of(store, project, api), name}}  # as the author sees it: a reference that is not saved yet counts
        found = store.deletion_references(project, name, {str(ident)}, {**store.catalog_rows(name), **here[name + '.json']}, here, 600)
        out = []
        for text in found:
            match = re.fullmatch(r'(\w+Cfg) #(\d+) · (\w+)', text)
            if not match:
                out.append({'text': text})
                continue
            source, key, field = match.groups()
            row = here.get(source + '.json', {}).get(key) or store.catalog_rows(source).get(key) or {}
            title = next((f.get('label') for f in store.table_schema(source).get('fields', []) if f.get('name') == field), field)
            out.append({'table': source, 'id': key, 'label': label(row), 'field': title, 'text': text})
        return {'usages': out}


def talks(store, project_id, query, api):
    """Dialogue lines for the picker: by event, by text, around one line, or by exact IDs."""
    from original_dialogue import _ids, option_links, read_in_order, talk_links
    option = query.get('kind') == 'option'
    most = 240 if query.get('q') else 1000  # an event is listed to its end; the longest one of the game has 526 lines
    limit = min(most, int(query['limit'])) if str(query.get('limit') or '').isdigit() else most
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        local = {name: _live(store, project, name, api) for name in ('TalkCfg', 'OptionCfg')}
        people = {**store.catalog_rows('PersonCfg'), **_live(store, project, 'PersonCfg', api)}
        events = {**store.catalog_rows('EvtCfg'), **_live(store, project, 'EvtCfg', api)}

    def rows(name, ids):
        ids = [str(i) for i in ids]
        found = {i: local[name][i] for i in ids if isinstance(local[name].get(i), dict)}
        original = [i for i in ids if i not in found]
        return {**(store.original_dialogue.rows(name, original) if original else {}), **found}

    def show(ident, row):
        who = _plain(row.get('roleName')) or '、'.join(filter(None, (_plain((people.get(str(r)) or {}).get('name')) if r else '主角' for r in _whole(row.get('roleIds')))))
        return {'id': int(ident), 'text': _plain(row.get('content')).replace('\n', ' ')[:120], 'who': '' if option else who or '旁白'}

    name = 'OptionCfg' if option else 'TalkCfg'
    picked = _whole([int(v) for v in str(query.get('ids') or '').split(',') if v.strip().isdigit()])[:200]
    if picked:
        found = rows(name, picked)
        return {'rows': [show(i, found[str(i)]) for i in picked if str(i) in found]}
    if query.get('q'):
        text, out = query['q'].strip().replace('\n', ' ').lower(), []
        for ident, words in _texts(local[name]).items():
            if ident == text or text in words:
                out.append(show(ident, local[name][ident]))
                if len(out) >= limit:
                    break
        if len(out) < limit:
            known = {str(r['id']) for r in out} | set(local[name])
            out += [show(i, row) for i, row in store.original_dialogue.search(name, text, limit - len(out)).items() if i not in known]
        return {'rows': out}
    seeds = _ids((events.get(str(query.get('event') or '')) or {}).get('talkId'))
    if not seeds and str(query.get('near') or '').isdigit():
        seeds = [int(query['near'])]
        if option:  # opened at a choice made earlier: start from the lines that offer it
            seeds = [int(k) for k, r in local['TalkCfg'].items() if seeds[0] in _whole(r.get('option'))] or [t for t in (_home_of(store, 'OptionCfg', seeds[0]),) if t]
    lines, picks, ways, queue = {}, {}, {}, seeds
    while queue:  # the whole event first: where its branches meet again shows only then
        found = {int(i): row for i, row in rows('TalkCfg', queue).items()}
        picks.update(rows('OptionCfg', [o for row in found.values() for o in talk_links(row)[1] if o not in CLOSING]))
        for ident, row in found.items():
            following, options = talk_links(row)
            ways[ident] = [t for o in options for t in option_links(picks.get(str(o)) or {})] + following
        lines.update(found)
        queue = list(dict.fromkeys(t for i in found for t in ways[i] if t not in lines))
    order = read_in_order(seeds, ways.get)
    listed = [(o, picks[str(o)]) for t in order for o in talk_links(lines[t])[1] if str(o) in picks] if option else [(t, lines[t]) for t in order]
    return {'rows': [show(*x) for x in listed[:limit]]}


def new_talk(store, payload, api):
    """Start a dialogue outside events from the page that will play it. Written at once, like an imported picture."""
    from external_dialogues import META
    lines = [r for r in payload.get('lines') or [] if isinstance(r, dict) and str(r.get('text') or '').strip()]
    if not lines or len(lines) > 400:
        raise api.ApiError('请至少填写一句对话。')
    with store.lock, store.catalog_scope():
        project = store.project(payload.get('projectId'), writable=True)
        revision = store.revision(project)
        save_review.revision(payload, revision, api.ApiError, '配置已被其他窗口或游戏修改，请重新载入。')
        rows = dict(_local(store, project, 'TalkCfg', api))
        # A free event number gives the whole dialogue its own block of a thousand IDs, as events have.
        first = store.record_ids.allocate('EvtCfg') * 1000 + 1
        ids = [first + i for i in range(len(lines))]
        for index, line in enumerate(lines):
            row = api.inert_talk(ids[index], ids[index + 1:index + 2])
            role = line.get('role')
            row.update(content=str(line['text']), roleIds=[role if type(role) is int else -1])
            rows[str(ids[index])] = row
        effect = payload.get('effect')
        if isinstance(effect, list) and effect:
            rows[str(ids[-1])]['effect'] = effect
        relative = 'StudentAgeStudio/editor-state.json'
        state = api.read_json(api.safe_path(project.path, relative), {})
        groups = state.get(META) if isinstance(state.get(META), dict) else {}
        known = state.get('externalDialogueIds') if isinstance(state.get('externalDialogueIds'), list) else []
        state = {**state, META: {**groups, uuid.uuid4().hex: {'name': str(payload.get('name') or '新对话')[:120], 'talkIds': ids, 'uses': [], 'sequence': False}},
                 'externalDialogueIds': [*known, *ids]}
        store.commit(project, {'Cfgs/zh-cn/TalkCfg.json': api.json_bytes(rows), relative: api.json_bytes(state)}, revision)
        return {'talkId': first, 'ids': ids, 'revision': store.revision(project)}


# Where the game plays a dialogue without an event: {kind: (label, table, path that holds the first line)}.
# A '*' in the path stands for every entry of a list.
LINKS = {
    'chat': ('闲聊', 'InteractCfg', ('talkId',)), 'gift': ('送礼', 'GiftEvtCfg', ('talkId', '*', '*')), 'item': ('使用物品', 'ItemCfg', ('talkId',)),
    'goal-finish': ('目标完成', 'IntentCfg', ('finishTalk', '*')), 'goal-fail': ('目标失败', 'IntentCfg', ('failTalk', '*')),
    'mini-start': ('小游戏开场', 'MinigameActionCfg', ('startTalk',)), 'mini-win': ('小游戏胜利', 'MinigameActionCfg', ('winTalk',)), 'mini-lose': ('小游戏失败', 'MinigameActionCfg', ('loseTalk',)),
    'cg': ('CG 回忆', 'CGCfg', ('startTalks', '*')), 'draw': ('共同绘画', 'LoveDrawCfg', ('talkId', '*')), 'deal': ('交涉', 'NegotiationCfg', ('talks', '*')), 'deal-2': ('交涉', 'NegotiationCfg', ('talks2', '*')),
    'answer': ('输入答案', 'TalkInputMinigameCfg', ('jumps', '*')), 'answer-other': ('输入答案', 'TalkInputMinigameCfg', ('talkId',)),
}


def _reach(value, path):
    if not path:
        return [value] if type(value) is int and value > 0 else [v for v in value if type(v) is int and v > 0] if isinstance(value, list) else []
    if path[0] == '*':
        return [t for v in (value if isinstance(value, list) else []) for t in _reach(v, path[1:])]
    value = value.get(path[0]) if isinstance(value, dict) else None
    # The game accepts a bare number where a one-entry list is meant.
    return _reach([value] if type(value) is int and path[1:2] == ('*',) else value, path[1:])


def _home_of(store, table, ident):
    """The line of an original event that shows an option, or the line itself: numbers start with the event's."""
    event = store.catalog_rows('EvtCfg').get(str(int(ident) // (100 if table == 'OptionCfg' else 1000)))
    if table != 'OptionCfg' or not event or not store.original_dialogue.available():
        return int(ident) if table != 'OptionCfg' else 0
    talks, _ = store.original_dialogue.reachable(event.get('talkId') or [], event.get('options') or [], set(), set())
    return next((int(k) for k, r in talks.items() if int(ident) in _whole(r.get('option'))), 0)


def _with(rows, change):
    """These rows as they would be with a change that is not written yet: {'set': {number: row}, 'remove': [numbers]}."""
    if not change:
        return rows
    fresh, gone = {str(k): v for k, v in (change.get('set') or {}).items()}, {str(k) for k in change.get('remove') or ()}
    out = Rows(((k, v) for k, v in rows.items() if k not in gone), (rows, {*fresh, *gone}))
    out.update(fresh)
    return out


def _story(store, project, api, changes=None):
    """Local dialogue with its event owners, read without building the whole story document. For reading only. `changes`: {table: a change} that is not
    written yet and counts as if it were."""
    from event_ownership import ownership
    rows = {n: _with(_live(store, project, n, api), (changes or {}).get(n)) for n in ('TalkCfg', 'OptionCfg', 'EvtCfg')}
    path = api.safe_path(project.path, 'StudentAgeStudio/editor-state.json')
    try:
        stamp = file_fingerprint(path)
    except OSError:
        stamp = None
    with _index_lock:
        found = _stories.get(str(project.path))
    if found and found[0] == stamp and all(found[1][n] is rows[n] for n in rows):
        return found[1:]
    state = api.read_json(path, {})
    state = state if isinstance(state, dict) else {}
    folders = state.get('branchFolders') if isinstance(state.get('branchFolders'), dict) else {}
    previous = state.get('talkOwners') if isinstance(state.get('talkOwners'), dict) else {}
    owners = ownership(rows['EvtCfg'], rows['TalkCfg'], rows['OptionCfg'], folders, previous)
    if changes:
        return rows, state, owners
    with _index_lock:
        _stories.clear()
        _stories[str(project.path)] = (stamp, rows, state, owners)
    return rows, state, owners


def _chooser(talks):
    """{option: the lines that offer it}"""
    def work(talks):
        out = {}
        for key, row in talks.items():
            if row.get('option'):
                for o in _whole(row['option']):
                    out.setdefault(str(o), []).append(key)
        return out
    return talks.once('chooser', work)


def owner(store, project_id, table, ident, api):
    """Who a line belongs to: an event of this mod, a dialogue outside events, or the original game."""
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        rows, state, owners = _story(store, project, api)
        key = str(ident)
        if table == 'OptionCfg':
            key = next((k for k, r in rows['TalkCfg'].items() if int(ident) in _whole(r.get('option'))), None) or str(_home_of(store, table, ident))
        if key in rows['TalkCfg']:
            event = next((str(e) for e in owners.get(key) or [] if str(e) in rows['EvtCfg']), None)
            return {'owner': {'mine': True, 'id': int(key), 'event': int(event) if event else None}}
        # Original lines are numbered after their event, so the event's name explains where they come from.
        event = store.catalog_rows('EvtCfg').get(str(int(key) // 1000)) if key.isdigit() else None
        return {'owner': {'mine': False, 'id': int(key) if key.isdigit() else 0, 'title': label(event) if event else ''}}


def _outside(store, project, api):
    """Every dialogue of this mod that no event owns: ({folder, name, ids, uses}, lines, people). A line belongs to one of them only."""
    from external_dialogues import META
    from original_dialogue import option_links, talk_links
    rows, state, owners = _story(store, project, api)
    people = {**store.catalog_rows('PersonCfg'), **_live(store, project, 'PersonCfg', api)}
    tables = {t: _live(store, project, t, api) for t in {link[1] for link in LINKS.values()} | {'BookCfg'}}
    things = {**store.catalog_rows('ItemCfg'), **store.catalog_rows('BookCfg'), **tables['BookCfg'], **tables['ItemCfg']}
    talks = rows['TalkCfg']
    free = [k for k in talks if not owners.get(k)]
    native = store.original_dialogue.rows('TalkCfg', free) if free else {}  # rewritten or deleted lines of the original are played by it
    free = {k for k in free if k not in native}
    used = {}
    for kind, (title, table, path) in LINKS.items():
        for key, row in tables[table].items():
            for talk in dict.fromkeys(_reach(row, path)):
                name = label(row) or label(things.get(str(row.get('item'))) or people.get(str(row.get('npc'))) or {})
                used.setdefault(str(talk), []).append({'kind': kind, 'label': title, 'table': table, 'id': key, 'name': name})
    groups, taken = [], set()

    def entry(key, name, ids):
        ids = [str(i) for i in ids if str(i) in talks]
        taken.update(ids)
        if ids:
            groups.append({'folder': key, 'name': name, 'ids': ids, 'uses': [u for i in ids for u in used.get(i, [])], 'first': next((i for i in ids if i in used), ids[0])})  # it starts where the game enters

    def walk(start):
        order, queue = [], [start]
        while queue:
            key = queue.pop(0)
            if key in order or key in taken or key not in free:
                continue
            order.append(key)
            following, options = talk_links(talks[key])
            queue += [str(t) for t in following] + [str(t) for o in options for t in option_links(rows['OptionCfg'].get(str(o)) or {})]
        return order
    for key, folder in (state.get(META) if isinstance(state.get(META), dict) else {}).items():
        if isinstance(folder, dict):
            entry(key, str(folder.get('name') or ''), [i for i in folder.get('talkIds') or [] if str(i) in free or str(i) in used])
    targets = {str(t) for r in talks.values() for f in ('nextTalk', 'nextTalk2') for t in _whole(r.get(f))}
    for start in [k for k in used if k in free] + [k for k in talks if k in free and k not in targets] + sorted(free, key=int):
        if start not in taken:
            entry('', '', walk(start))
    return groups, talks, people


@kept
def dialogues(store, project_id, api):
    """Every dialogue of this mod that no event owns, with where the game plays it."""
    with store.lock, store.catalog_scope():
        groups, talks, people = _outside(store, store.project(project_id), api)
    out = []
    for g in groups:
        row = talks[g['first']]
        text = _plain(row.get('content')).replace('\n', ' ')
        who = _plain(row.get('roleName')) or '、'.join(filter(None, (_plain((people.get(str(r)) or {}).get('name')) if r else '主角' for r in _whole(row.get('roleIds')))))
        out.append({'id': int(g['first']), 'folder': g['folder'], 'name': g['name'] or text[:40] or '未命名对话', 'text': text[:80], 'who': who or '旁白', 'count': len(g['ids']), 'uses': g['uses']})
    return {'groups': out}


@kept
def timeline(store, project_id, api):
    """What this mod adds and when it can appear, for the overview. Conditions go out as written; the page works out the rounds."""
    from collections import Counter
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        rows, state, owners = _story(store, project, api)
        tables = {t: _live(store, project, t, api) for t in ('InteractCfg', 'GiftEvtCfg', 'IntentCfg', 'PhoneMsgCfg', 'KZoneContentCfg', 'NewsCfg', 'TVCfg', 'MovieCfg')}
        hidden = set(_goal_images(project, api))
        people = {k: v for k, v in {**store.catalog_rows('PersonCfg'), **_live(store, project, 'PersonCfg', api)}.items() if k not in hidden}
        things = {**store.catalog_rows('ItemCfg'), **store.catalog_rows('BookCfg'), **_live(store, project, 'ItemCfg', api), **_live(store, project, 'BookCfg', api)}
    events, talks, options = rows['EvtCfg'], rows['TalkCfg'], rows['OptionCfg']
    home = {k: str(v[0]) for k, v in owners.items() if v}
    chooser = {str(o): k for k, r in talks.items() if isinstance(r, dict) for o in _whole(r.get('option'))}

    def before(condition):
        """Events that must have happened first, wherever the condition names one of their lines or options."""
        out = []
        for row in condition if isinstance(condition, list) else ():
            if not isinstance(row, list) or len(row) < 3 or row[0] != 3 or row[1] not in (1, 2, 3):
                continue
            for ident in (str(int(v)) for v in row[2:4] if isinstance(v, (int, float))):  # either of two will do
                event = ident if row[1] == 1 else home.get(chooser.get(ident, '') if row[1] == 2 else ident)
                if event in events and event not in out:
                    out.append(event)
        return [int(e) for e in out]
    voices, follows = {}, {}
    for key, row in talks.items():
        event = home.get(key)
        if not event or not isinstance(row, dict):
            continue
        for who in _whole(row.get('roleIds')):
            if who:
                voices.setdefault(event, Counter())[who] += 1
        # An effect can queue another event, which then needs no condition of its own.
        for source in (row, *(options.get(str(o)) or {} for o in _whole(row.get('option')))):
            for field in ('effect', 'effect2'):
                for step in source.get(field) or [] if isinstance(source.get(field), list) else ():
                    if isinstance(step, list) and len(step) > 2 and step[0] == 50 and step[1] in (1, 100) and isinstance(step[2], (int, float)):
                        follows.setdefault(str(int(step[2])), set()).add(int(event))
    counts = Counter(home.values())
    out = []

    def add(table, key, name, who, condition, **more):
        if key.isdigit():
            out.append({'t': table, 'id': int(key), 'name': name or '', 'who': [w for w in who if isinstance(w, int) and w > 0 and str(w) not in hidden][:6], 'cond': condition if isinstance(condition, list) else [], 'after': before(condition), **more})
    for key, row in events.items():
        if isinstance(row, dict):
            npc = row.get('npc') if str(row.get('npc')) in people and row.get('type') not in (62, 60, 30, 131) else 0
            lead = voices.get(key)
            add('EvtCfg', key, label(row), [npc] if npc else [lead.most_common(1)[0][0]] if lead else [], row.get('condition'), kind=row.get('type') or 0, lines=counts.get(key, 0), queued=sorted(follows.get(key, ())))
    for key, row in tables['InteractCfg'].items():
        add('InteractCfg', key, label({'name': row.get('text')}), [row.get('npc')], row.get('cond'))
    for key, row in tables['GiftEvtCfg'].items():
        add('GiftEvtCfg', key, '赠送' + label(things.get(str(row.get('item'))) or {}), _whole(row.get('npc')), row.get('cond'))
    for key, row in tables['IntentCfg'].items():
        add('IntentCfg', key, label(row), [row.get('npc')], row.get('condition'))
    replies = {n for r in tables['PhoneMsgCfg'].values() if isinstance(r, dict) for n in _whole(r.get('next'))}
    for key, row in tables['PhoneMsgCfg'].items():
        if key.isdigit() and int(key) not in replies:
            add('PhoneMsgCfg', key, label(row), [row.get('role')], row.get('cond'))
    for key, row in tables['KZoneContentCfg'].items():
        add('KZoneContentCfg', key, label(row), [row.get('role')], row.get('cond'))
    for key, row in tables['NewsCfg'].items():
        add('NewsCfg', key, label(row), [], row.get('cond'), at=row.get('round') or 0)
    for key, row in tables['TVCfg'].items():
        add('TVCfg', key, label(row), [], row.get('cond'))
    for key, row in tables['MovieCfg'].items():
        add('MovieCfg', key, label(row), [], row.get('cond'), year=row.get('year') or 0)
    return {'rows': out, 'people': {str(w): {'name': label(people.get(str(w)) or {}), **{f: (people.get(str(w)) or {}).get(f) for f in ('url', 'url2')}} for r in out for w in r['who']}}


@kept
def event_links(store, project_id, api):
    return links_of(store, project_id, api)


def links_of(store, project_id, api, story=None):
    """How this mod's events lead to one another, read from their conditions and from the effects of their dialogue. `story`: what `_story` has found, of rows that are not written yet.

    Every link says where it is written (`at`: table, record, field and the exact step), so removing it touches that and nothing else.
    """
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        rows, state, owners = story or _story(store, project, api)
        switch = {k: v['name'] for k, v in _switch_rows(store, project, {}, api).items()}
        turns = _live(store, project, 'ToggleCfg', api)
        native = store.catalog_rows('EvtCfg')
    events, talks, options = rows['EvtCfg'], rows['TalkCfg'], rows['OptionCfg']
    home = {k: [str(e) for e in v] for k, v in owners.items() if v}
    chooser = {}
    for k, r in talks.items():
        if isinstance(r, dict):
            for o in _whole(r.get('option')):
                chooser.setdefault(str(o), []).append(k)
    links, setters, marks, lines, voices = {}, {}, {}, {}, {}

    def number(value):
        return str(int(value)) if isinstance(value, (int, float)) and not isinstance(value, bool) else ''

    def owner(ident, factor):
        """The original event a line or an option belongs to: its number starts with the event's."""
        found = str(int(ident) // factor) if ident else ''
        return [found] if found in native else []

    def add(a, b, kind, via='', ident=None, at=None):
        if a and b and a != b and (a in events or a in native) and b in events:
            link = links.setdefault((a, b, kind, ident), {'from': int(a), 'to': int(b), 'kind': kind, 'at': [], **({'via': via[:40]} if via else {}), **({'id': int(ident)} if ident else {})})
            if at and at not in link['at']:
                link['at'].append(at)

    def effects(sources, holders):
        for table, key, row, via in sources:
            for field in ('effect', 'effect2'):
                for step in row.get(field) or [] if isinstance(row.get(field), list) else ():
                    if not isinstance(step, list) or len(step) < 3:
                        continue
                    for event in holders:
                        at = {'t': table, 'id': key, 'f': field, 'x': step}
                        if step[0] == 50 and step[1] in (1, 100):
                            for target in dict.fromkeys(number(v) for v in step[2:4 if step[1] == 1 else 3]):
                                add(event, target, 'next', via, at={**at, 'v': target})
                        elif step[0] == 100 and step[1] == 10:
                            setters.setdefault(number(step[2]), []).append((event, via))
                        elif step[0] == 50 and step[1] in (2, 20) and len(step) > 3:  # a counter kept under an event
                            marks.setdefault((number(step[2]), number(step[3])), []).append(event)
            if table == 'OptionCfg' and row.get('nextEvtId'):
                for event in holders:
                    add(event, number(row['nextEvtId']), 'next', via, at={'t': table, 'id': key, 'f': 'nextEvtId', 'v': number(row['nextEvtId'])})

    def choices(row, field):
        return [('OptionCfg', str(o), options.get(str(o)) or {}, _plain((options.get(str(o)) or {}).get('content'))) for o in _whole(row.get(field))]

    for key, row in talks.items():
        if not isinstance(row, dict):
            continue
        holders, told = home.get(key, ()), bool(_plain(row.get('content')))
        for event in holders:
            lines[event] = lines.get(event, 0) + told  # a line that is still empty has not been written
            for who in _whole(row.get('roleIds')):
                if who:
                    voices.setdefault(event, {}).setdefault(who, 0)
                    voices[event][who] += 1
        if holders:
            effects([('TalkCfg', key, row, ''), *choices(row, 'option')], holders)
    for key, row in events.items():
        speaks = _whole(row.get('talkId')) and row.get('type') not in SPEECHLESS  # then the game does not run the event's own effects
        effects([*([] if speaks else [('EvtCfg', key, row, '')]), *choices(row, 'options')], [key])
    for key, row in turns.items():  # a switch may turn itself on once something has happened
        for step in row.get('cond') or [] if isinstance(row.get('cond'), list) else ():
            if isinstance(step, list) and len(step) > 2 and step[0] == 3 and step[1] in (1, 2, 3):
                for ident in (number(v) for v in step[2:4]):
                    for event in [ident] if step[1] == 1 else [e for t in (chooser.get(ident, ()) if step[1] == 2 else (ident,)) for e in home.get(t, ())]:
                        setters.setdefault(key, []).append((event, ''))
    for key, row in events.items():
        for step in row.get('condition') or [] if isinstance(row, dict) and isinstance(row.get('condition'), list) else ():
            if not isinstance(step, list) or len(step) < 3:
                continue
            head, sub = step[0], step[1]
            at = {'t': 'EvtCfg', 'id': key, 'f': 'condition', 'x': step}
            for ident in dict.fromkeys(number(v) for v in step[2:4]) if head == 3 else [number(step[2])]:
                here = {**at, 'v': ident}
                if head == 3 and sub in (1, -1):
                    add(ident, key, 'after' if sub > 0 else 'not', at=here)
                elif head == 3 and sub in (2, -2):
                    for event in dict.fromkeys([e for t in chooser.get(ident, ()) for e in home.get(t, ())] or owner(ident, 100)):
                        add(event, key, 'option' if sub > 0 else 'not', _plain((options.get(ident) or {}).get('content')), ident, here)
                elif head == 3 and sub in (3, -3, 30):
                    for event in home.get(ident, ()) or owner(ident, 1000):
                        add(event, key, 'line' if sub > 0 else 'not', _plain((talks.get(ident) or {}).get('content')), ident, here)
                elif head == 100 and sub == 10:
                    for event, _ in setters.get(ident, ()):
                        add(event, key, 'switch', switch.get(ident, ''), ident, here)
                elif head == 111 and len(step) > 3 and sub in (1, 2, -1):
                    for event in marks.get((ident, number(step[3])), ()):
                        add(event, key, 'record' if sub > 0 else 'below', at=here)
    found = list(links.values())
    return {'links': found, 'lines': lines, 'who': {k: sorted(v, key=lambda w: -v[w])[:4] for k, v in voices.items()}, 'names': {str(l['from']): label(native[str(l['from'])]) for l in found if str(l['from']) not in events and str(l['from']) in native}}


def event_page(store, project_id, api):
    """What the pages of events show of one another: the links, and who plays an event that does not come by itself."""
    import event_callers
    with store.lock, store.catalog_scope():
        return {**event_links(store, project_id, api), 'led': event_callers.of_mod(store, store.project(project_id), api)}


def event_search(store, project_id, text, api):
    """Events whose dialogue or options contain the text: {event id: the matching line}."""
    text = str(text or '').strip().lower()
    if not text:
        return {'events': {}}
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        rows, state, owners = _story(store, project, api)
    out, chooser = {}, _chooser(rows['TalkCfg'])
    for name in ('TalkCfg', 'OptionCfg'):
        for key, words in _texts(rows[name]).items():
            at = words.find(text)
            if at < 0:
                continue
            found = [str(e) for k in ([key] if name == 'TalkCfg' else chooser.get(key, ())) for e in owners.get(k, ())]
            if any(e not in out for e in found):
                line = _plain(rows[name][key].get('content')).replace('\n', ' ')
                for event in found:
                    out.setdefault(event, ('…' if at > 12 else '') + line[max(0, at - 12):at + 40])
    return {'events': out}


def link(store, payload, api):
    """Let another record play a dialogue, from the dialogue's own page."""
    kind, table, path = LINKS.get(payload.get('kind'), (None, None, None))
    if not table:
        raise api.ApiError('不支持的触发位置。')
    with store.lock, store.catalog_scope():
        project = store.project(payload.get('projectId'), writable=True)
        revision = store.revision(project)
        save_review.revision(payload, revision, api.ApiError, '配置已被其他窗口或游戏修改，请重新载入。')
        rows, key, talk = dict(_local(store, project, table, api)), str(payload.get('id')), payload.get('talkId')
        row = clone(rows.get(key) or store.catalog_rows(table).get(key))
        if row is None or type(talk) is not int:
            raise api.ApiError('关联的内容已不存在。')
        before = _reach(row, path)
        if before and talk not in before and not payload.get('replace'):  # the page asks first
            raise api.ApiError(f'“{label(row) or key}”已关联其他对话。替换后，原来的对话不再在此处播放。', 409, 'occupied')
        row[path[0]] = ([talk, *before[1:]] if kind == 'cg' else [talk]) if path[1:] == ('*',) else talk
        rows[key] = row
        store.commit(project, {'Cfgs/zh-cn/' + table + '.json': api.json_bytes(rows)}, revision)
        return {'revision': store.revision(project)}


def edit_dialogue(store, payload, api):
    """Rename or delete one dialogue outside events."""
    import external_dialogues
    with store.lock, store.catalog_scope():
        data = external_dialogues.load(store, payload.get('projectId'), api)
        groups, key = data['folders'] if isinstance(data['folders'], dict) else {}, str(payload.get('folder') or '')
        ids = [i for i in payload.get('talkIds') or [] if type(i) is int]
        if key not in groups:  # it has no folder yet: exactly the lines counted in the list, not all that can be reached from them
            found = next((g for g in _outside(store, store.project(payload.get('projectId')), api)[0] if not g['folder'] and set(map(int, g['ids'])) & set(ids[:1])), None)
            ids = [int(i) for i in found['ids']] if found else ids[:1]
        if payload.get('delete'):
            drop = set(groups.get(key, {}).get('talkIds') or ids)
            groups = {k: {**f, 'talkIds': [i for i in f.get('talkIds') or [] if i not in drop]} for k, f in groups.items() if k != key and isinstance(f, dict)}
            talks = {k: v for k, v in data['talks'].items() if int(k) not in drop}
        else:
            talks = data['talks']
            groups = {**groups, key or uuid.uuid4().hex: {**(groups.get(key) or {'talkIds': ids, 'uses': [], 'sequence': False}), 'name': str(payload.get('name') or '未命名对话')[:120]}}
        result = external_dialogues.save(store, {'projectId': payload.get('projectId'), 'revision': payload.get('revision'), 'talks': talks, 'folders': groups}, api)
        return {'revision': result['revision']}


def _whole(value):
    return list(dict.fromkeys(int(v) for v in (value if isinstance(value, list) else [value]) if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer() and v >= 0))


def art(store, prefix, query):
    """Original picture names under one atlas or folder, e.g. item/ or bg/."""
    mapping = store.catalog().get('assetMap', {})
    prefix = str(prefix or '').lower().strip('/') + '/'
    query = str(query or '').lower()
    names = sorted({k for k in mapping if k.startswith(prefix) and query in k} if isinstance(mapping, dict) else ())
    if not names:
        # Pictures are listed even before the picture cache is ready, from the rows that use them.
        seen = set()
        for rows in (store.catalog().get('tables') or {}).values():
            for row in rows.values() if isinstance(rows, dict) else ():
                for value in row.values() if isinstance(row, dict) else ():
                    for v in value if isinstance(value, list) else (value,):
                        if isinstance(v, str) and v.lower().startswith(prefix) and query in v.lower():
                            seen.add(v)
        names = sorted(seen)
    return {'names': names[:20000]}


def picture_files(project, api):
    """[(path inside the mod, size, time)] of every picture in the mod. One listing per folder, no look at each file."""
    out, todo = [], [('Textures', api.safe_path(project.path, 'Textures'))]
    while todo:
        inside, folder = todo.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name.startswith('.') or entry.is_symlink():
                        continue
                    if entry.is_dir():
                        todo.append((inside + '/' + entry.name, entry.path))
                    elif entry.name.lower().endswith(('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tga')):
                        state = entry.stat()
                        out.append((inside + '/' + entry.name, state.st_size, state.st_mtime))
        except OSError:
            continue
    return out


def images(store, project_id, prefix, api):
    """Pictures the author can reuse: files already in this mod, newest first, and the game's own under a folder."""
    with store.lock:
        project = store.project(project_id)
    own = sorted(((time, name) for name, _, time in picture_files(project, api)), reverse=True)
    return {'own': [{'path': 'Mods\\' + project.package + '\\' + r.replace('/', '\\'), 'name': r.rsplit('/', 1)[-1], 'folder': r.split('/')[1] if r.count('/') > 1 else ''} for _, r in own[:30000]],
            'native': art(store, prefix, '')['names'] if prefix else []}


def art_folders(store):
    """Folders of the original pictures with how many each holds."""
    mapping, out = store.catalog().get('assetMap', {}), {}
    for key in mapping if isinstance(mapping, dict) else ():
        head, slash, _ = key.partition('/')
        if slash and re.fullmatch(r'[a-z0-9_]+', head) and head not in ('atlas', 'assets', 'textures', 'sprites_en', 'sprites_zh-hant'):
            out[head] = out.get(head, 0) + 1
    if not out:
        for rows in (store.catalog().get('tables') or {}).values():
            for row in rows.values() if isinstance(rows, dict) else ():
                for field in ('url', 'urls', 'icon', 'img', 'url2'):
                    value = row.get(field) if isinstance(row, dict) else None
                    for v in value if isinstance(value, list) else (value,):
                        if isinstance(v, str) and re.match(r'[A-Za-z0-9_]+/[^/\\]+$', v):
                            out.setdefault(v.split('/')[0].lower(), set()).add(v.lower())
        out = {k: len(v) for k, v in out.items()}
    return {'folders': [{'name': k, 'count': n} for k, n in sorted(out.items(), key=lambda pair: (-pair[1], pair[0]))]}


def files(store, project_id, api):
    """Every picture file in the mod with its size and the places that use it."""
    with store.catalog_scope():
        return _files(store, project_id, api)


def _files(store, project_id, api):
    with store.lock:
        project = store.project(project_id)
    found = {relative.casefold(): {'path': 'Mods\\' + project.package + '\\' + relative.replace('/', '\\'), 'file': relative, 'name': relative.rsplit('/', 1)[-1], 'size': size, 'time': time, 'used': []}
             for relative, size, time in picture_files(project, api)}
    stems, titles = {}, {}
    for name, entry in found.items():
        stems.setdefault(name.rsplit('.', 1)[0], entry)

    def title_of(name, field):
        if name not in titles:
            titles[name] = {f.get('name'): f.get('label') for f in store.table_schema(name).get('fields', []) if isinstance(f, dict)} if name.endswith('Cfg') else {}
        return titles[name].get(field) or field

    def seen(value, name, key, row, field):
        if isinstance(value, str):
            if 2 < len(value) < 400 and ('/' in value or '\\' in value or '.' in value):
                clean = value.replace('\\', '/').casefold()
                clean = clean.split('/', 2)[2] if clean.startswith('mods/') and clean.count('/') >= 2 else clean
                hit = found.get(clean) or stems.get(clean)  # the game and the editor also find a picture without its ending
                if hit and len(hit['used']) < 40:
                    hit['used'].append({'table': name, 'id': key, 'label': label(row) if isinstance(row, dict) else '', 'field': title_of(name, field)})
        elif isinstance(value, list):
            for item in value:
                if type(item) in (str, list, dict):
                    seen(item, name, key, row, field)
        elif isinstance(value, dict):
            for item in value.values():
                seen(item, name, key, row, field)
    if found:
        def look(name, rows):
            for key, row in rows.items() if isinstance(rows, dict) else ():
                for field, value in row.items() if isinstance(row, dict) else ():
                    if value and (type(value) in (list, dict) or type(value) is str and ('/' in value or '\\' in value or '.' in value)):
                        seen(value, name, key, row, field)
        for name in _names_of(store, project, api):  # as it is being edited and as it is saved: either use keeps the picture
            saved, now = _local(store, project, name, api), _live(store, project, name, api)  # a table nobody can read stops here: no picture may be called unused then
            look(name, now)
            look(name, {k: r for k, r in saved.items() if now.get(k) != r} if isinstance(saved, dict) else {})
        for path in (project.path / 'Cfgs').glob('*/*.json'):
            if path.parent.name.casefold() != 'zh-cn':
                look(path.stem, api.read_json(path, {}))
        for path in (project.path / 'StudentAgeStudio').glob('*.json'):
            try:
                extra = api.read_json(path, {}) if path.stat().st_size < 8 * 1024 * 1024 else {}
            except api.ApiError:
                continue
            seen(extra, path.stem, '', None, '')
        # The game looks for these beside a portrait by their name alone.
        for name, entry in found.items():
            part = re.fullmatch(r'(.+)_(?:head|half|comic|face\d+)', name.rsplit('.', 1)[0])
            whole = part and stems.get(part[1])
            if whole and whole['used'] and not entry['used']:
                entry['used'] = [{**whole['used'][0], 'field': '立绘的配套图片'}]
    return {'files': sorted(found.values(), key=lambda f: -f['time'])}


def remove_files(store, payload, api):
    """Take unused pictures out of the mod. They are moved beside the editor's backups, never erased."""
    import shutil
    import time
    from storage_paths import cache_root
    names = payload.get('files')
    if not isinstance(names, list) or not names or len(names) > 500 or any(not isinstance(n, str) for n in names):
        raise api.ApiError('没有选择图片。')
    with store.lock:
        project = store.project(payload.get('projectId'), writable=True)
        current = {f['file']: f for f in files(store, project.id, api)['files']}
        used = [current[n]['name'] for n in names if n in current and current[n]['used']]
        if used:
            raise api.ApiError(f'“{used[0]}”{f"等 {len(used)} 张图片" if len(used) > 1 else ""}仍在使用，没有移除任何图片。', 409)
        target, moved = cache_root() / '已移除图片' / re.sub(r'[^\w-]+', '_', project.package)[:60] / time.strftime('%Y%m%d-%H%M%S'), 0
        for name in names:
            if name not in current:
                continue
            source = api.safe_path(project.path, name)
            destination = target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(destination))
            moved += 1
        return {'ok': True, 'moved': moved, 'folder': str(target), 'revision': store.revision(project)}


class DeskState:
    """Interface state that should outlive one launch: guides already seen, pane widths, recent records."""
    LIMIT = 256 * 1024

    def __init__(self, path, api):
        self.path, self.api, self.lock = Path(path), api, threading.Lock()

    def load(self):
        return user_preferences.read(self.path) or {}

    def update(self, payload):
        change = payload.get('set')
        if not isinstance(change, dict) or any(not isinstance(k, str) or len(k) > 80 for k in change):
            raise self.api.ApiError('界面状态格式无效。')
        with self.lock:
            data = {**(user_preferences.latest(self.path, self.api, '界面状态') or {}), **change}
            data = {k: v for k, v in data.items() if v is not None}
            encoded = self.api.json_bytes(data)
            if len(encoded) > self.LIMIT:
                raise self.api.ApiError('界面状态过大，未保存。', 413)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.api.atomic_write(self.path, encoded)
        return {'ok': True}
