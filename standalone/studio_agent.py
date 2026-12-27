"""The story of a mod for AI tools: names instead of numbers, lines with everything they carry, one way of saving.

The assistant inside the editor, other AI programs (studio_mcp.py) and the command line (studio_cli.py) all work through
studio_author.Author, which stands on this. It drives the editor's own StudioStore, so rules, checks and backups are the
editor's. A call collects its changes in a Draft and saves them in one step. Only rows it has really changed go out, and
when the mod was changed in the meantime the call is refused and has to be made again on what is there now.
"""
from __future__ import annotations

from plain import clone
import difflib
import random
import re
import subprocess
import uuid
from pathlib import Path

import save_all
import server
from game_locator import GameLocations
from scoring import RESTORE

NARRATOR, PROTAGONIST = -1, 0
MAX_ID = 2147483647
# Native TalkAxis: Left = 1, Right = 2, Mid = 3 (the editor shows them as 左侧 / 右侧 / 中间).
AXES = {'左': 1, '左侧': 1, '左边': 1, 'left': 1, '右': 2, '右侧': 2, '右边': 2, 'right': 2,
        '中': 3, '中间': 3, '中央': 3, 'mid': 3, 'middle': 3, 'center': 3, 'centre': 3}
AXIS_NAMES = {1: '左', 2: '右', 3: '中'}
# Standard expression slots, as the editor names them. Mods may name their own in ModFaceCfg.
FACES = ['默认', '高兴', '生气', '伤心', '害羞', '喜欢', '认真', '疑惑', '惊讶', '得意', '微笑', '坏笑', '担心', '害怕', '难过', '咆哮', '窘迫', '不满', '冷笑', '无语', '苦笑']
ENTRY, EXIT = (1001, 1002, 1003), (2001, 2002)
CLOSING = {1, 10, 11, 12, -11}  # the game's own closing buttons, shared by every event: not a choice
ACTION_NAMES = {1001: '直接登场', 1002: '渐显登场', 1003: '从下方登场', 2001: '滑动退场', 2002: '渐隐退场', 3000: '切换表情', 3001: '跳跃',
                3002: '摇晃', 3003: '调整大小', 3004: '水平移动', 3005: '转身', 3006: '更换服装', 3007: '翻转', 3008: '垂直移动', 3009: '气泡表情', 3012: '黑影', 3013: '取消黑影'}
SCREEN = {'抖动': [4001, .15], '模糊': [4002], '清除背景效果': [4003], '展示物品': [4004], '旧照片': [4009], '反色': [4010], '闭眼': [4011, 1], '睁眼': [4011, 0], '闪白': [4012, 0], '彩纸': [4013], '展示图片': [4018], '挂电话': [4008], '稍后转场': [4006]}
SHOW = {v[0]: k for k, v in SCREEN.items() if k != '睁眼'} | {4007: '打电话', 4015: 'CG', 4017: '结束 CG'}
LINE_KEYS = {'speaker', 'text', 'displayName', 'enter', 'expression', 'expressions', 'exit', 'background', 'sound', 'actions', 'music', 'options', 'rejoin', 'cast', 'screen', 'effect', 'cg', 'outfit', 'time_limit', 'max_options'}
CHOICE_LIMITS = (('time_limit', 'time', 99), ('max_options', 'maxoptions', 20))  # seconds to choose in, and how many options are drawn
OPTION_KEYS = {'text', 'lines', 'condition', 'effect', 'check', 'fail_lines', 'fail_effect', 'next_event', 'key', 'rejoin'}
NOTHING = (None, '', 0, 'none', '无')
SEVERAL = '、'.join


class AgentError(Exception):
    def __init__(self, message, *, warnings=None, code='error'):
        super().__init__(message)
        self.message, self.warnings, self.code = message, warnings or [], code


def number(value, label, low=0, high=MAX_ID):
    try:
        found = None if isinstance(value, bool) or isinstance(value, float) and value != int(value) else int(value)
    except (TypeError, ValueError, OverflowError):
        found = None
    if found is None:
        raise AgentError(f'{label} 应为整数：{value!r}')
    if not low <= found <= high:
        raise AgentError(f'{label} 超出范围：{found}')
    return found


def ids(value):
    return [int(v) for v in value if isinstance(v, int) or isinstance(v, str) and v.isdigit()] if isinstance(value, list) else []


def choices(row):
    """The choices a player really has on a line, without the shared closing button."""
    return [o for o in ids((row or {}).get('option')) if o not in CLOSING]


def acts(row):
    """The movements of a line: [person, action, …]."""
    return [a for a in (row or {}).get('roles') or [] if isinstance(a, list) and len(a) > 1]


def speaker_of(row):
    return next(iter(ids((row or {}).get('roleIds'))), NARRATOR)


def is_number(value):
    return isinstance(value, int) and not isinstance(value, bool) or isinstance(value, str) and re.fullmatch(r'-?\d+', value.strip()) is not None


def near(word, words, count=3, close=.4):
    found = difflib.get_close_matches(str(word), [w for w in dict.fromkeys(words) if w], count, close)
    return f'相近的有：{SEVERAL(found)}。' if found else ''


class Draft:
    """What one call changes in the story, beside the story as it was read. Nothing else is saved."""

    def __init__(self, project, doc):
        self.project, self.doc, self.was, self.redirect, self.outside = project, doc, {}, {}, {}
        self.numbers = {}  # {id(option as it was given): its number}
        self.order = [int(v) for v in doc.get('order') or []]
        self.order_was, self.cues_were, self.folders_were = list(self.order), None, clone(doc.get('branchFolders') or {})
        doc['branchFolders'] = clone(self.folders_were)

    @property
    def id(self):
        return self.project['id']

    def row(self, key, ident):
        """A row that is going to be changed."""
        rows, ident = self.doc.setdefault(key, {}), str(ident)
        if (key, ident) not in self.was:
            self.was[key, ident], rows[ident] = rows[ident], clone(rows[ident])
        return rows[ident]

    def put(self, key, ident, row):
        rows, ident = self.doc.setdefault(key, {}), str(ident)
        self.was.setdefault((key, ident), rows.get(ident))
        rows[ident] = row
        return row

    def drop(self, key, ident):
        self.was.setdefault((key, str(ident)), self.doc.get(key, {}).get(str(ident)))
        self.doc.get(key, {}).pop(str(ident), None)

    def cues(self):
        if self.cues_were is None:
            self.cues_were = self.doc.get('audioCues') or {}
            self.doc['audioCues'] = clone({'version': 1, 'sfx': {}, 'bgm': [], **self.cues_were})
        return self.doc['audioCues']

    def after(self, line, new):
        """Put new lines into the reading order, behind this one or at the end."""
        at = self.order.index(line) + 1 if line in self.order else len(self.order)
        self.order[at:at] = new

    def changes(self):
        """The changes in the form in which the editor window saves its own."""
        delta = lambda now, old: {'set': {k: v for k, v in now.items() if old.get(k) != v}, 'remove': [k for k in old if k not in now], 'base': {k: old[k] for k in now if k in old and old[k] != now[k]}}
        rows, out = {}, {'revision': self.doc['revision']}
        for key in {key for key, _ in self.was}:
            mine = {ident for k, ident in self.was if k == key}
            part = delta({i: self.doc[key][i] for i in mine if i in self.doc[key]}, {i: self.was[key, i] for i in mine if self.was[key, i] is not None})
            if part['set'] or part['remove']:
                rows[key] = part
        gone = {i for i in (rows.get('talks') or {}).get('remove', [])}
        if rows:
            out['rows'] = rows
        if any(i in gone for i in self.redirect):
            out['replacements'] = {i: v for i, v in self.redirect.items() if i in gone}
        order = [i for i in dict.fromkeys(self.order) if str(i) not in gone]
        if order != self.order_was:
            out['order'] = order
        maps = {'branchFolders': (self.doc['branchFolders'], self.folders_were), **({'externalDialogueFolders': (self.outside, {})} if self.outside else {})}
        maps = {name: delta(now, old) for name, (now, old) in maps.items() if now != old}
        if maps:
            out['maps'] = maps
        if self.outside:
            out['external'] = {'add': [t for folder in self.outside.values() for t in folder['talkIds']], 'remove': []}
        if self.cues_were is not None and self.doc['audioCues'] != self.cues_were:
            now, old = self.doc['audioCues'], self.cues_were
            music = lambda cues: {str(g['id']): g for g in cues.get('bgm') or [] if isinstance(g, dict) and g.get('id')}
            out['cues'] = {**{k: delta(now.get(k) or {}, old.get(k) or {}) for k in save_all.CUES if now.get(k) != old.get(k)}, **({'bgm': delta(music(now), music(old))} if music(now) != music(old) else {})}
        return out if len(out) > 1 else None


class Studio:
    """One editor data session. Mods, game and workshop default to the editor's saved locations."""

    def __init__(self, mods=None, workshop=None, game=None):
        # Unspecified locations follow the editor's saved settings; explicit ones override them.
        active = GameLocations().active or {}
        game = game or active.get('game') or server.DEFAULT_GAME
        mods = mods or active.get('mods') or server.DEFAULT_MODS
        workshop = workshop or active.get('workshop') or server.DEFAULT_WORKSHOP
        if not Path(game).exists():
            raise AgentError('找不到游戏目录。请先打开编辑器完成设置，或用 --game 指定游戏目录。', code='not_configured')
        extra = active.get('extraMods', []) if active and str(Path(mods)) == str(Path(active.get('mods', ''))) else ()
        self.store = server.StudioStore(mods, workshop, game, extra, migrate_cache=False)

    @classmethod
    def around(cls, store):
        """Work on a store that is already open (the assistant inside the editor)."""
        self = cls.__new__(cls)
        self.store = store
        return self

    def prepare(self):
        """The editor reads the original's tables when it starts. After an update of the game an AI tool may be the first to
        need them; without them every original person, event and place would look as if it did not exist."""
        if self.store.catalog_prepared():
            return
        try:
            command = server.worker_command(Path(server.__file__).with_name('extract_catalog.py'), self.store.game)
            subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=180, **server.process_options())
        except (OSError, subprocess.SubprocessError):
            pass
        if not self.store.catalog_prepared():
            raise AgentError('尚未读取原版游戏的内容，暂时无法使用这项工具。请作者打开一次拾光工坊，准备完成后再试。', code='not_configured')

    # ── mods ──
    def _call(self, fn, *args):
        try:
            return fn(*args)
        except server.ApiError as error:
            raise AgentError(error.message, warnings=getattr(error, 'warnings', None), code=error.code) from None

    def _projects(self):
        return [project.public() for project in self._call(self.store.project_list)]

    def _project(self, mod):
        rows, text = self._projects(), str(mod or '').strip()
        if not text:
            raise AgentError('请指定模组（编号或名称）。可先用 list_mods 查看列表。')
        for row in rows:
            if text in (row.get('id'), row.get('packageId')):
                return row
        found = [r for r in rows if r.get('name') == text] or [r for r in rows if text.casefold() in str(r.get('name') or '').casefold()]
        if len(found) == 1:
            return found[0]
        if found:
            raise AgentError('模组名称不唯一，请用编号指定：' + '；'.join(f"{r['id']} {r.get('name')}" for r in found[:10]))
        raise AgentError(f'找不到模组：{text}。可先用 list_mods 查看列表。')

    def _load(self, mod):
        """(the mod, its story as it is on disk). What the author has typed but not saved yet is noted beside it."""
        project = self._project(mod)
        doc = self._call(self.store.load, project['id'])
        self.unsaved = save_all.live_tables(self.store.project(project['id']), server) if not project.get('readOnly') else {}
        doc['_busy'] = {key: {int(k) for k in (self.unsaved.get(table) or {}).get('set', {}) if str(k).isdigit()} for table, key in (('TalkCfg', 'talks'), ('OptionCfg', 'options'), ('EvtCfg', 'events'))}
        doc['_own'] = {key: {str(v) for v in found} for key, found in doc.get('localIds', {}).items()}
        return project, doc

    def _writable(self, mod):
        project, doc = self._load(mod)
        if project.get('readOnly'):
            raise AgentError('订阅模组只读，不能修改。可先用 create_mod 的 copy_from 创建副本。', code='read_only')
        return project, doc

    def _draft(self, mod):
        return Draft(*self._writable(mod))

    @staticmethod
    def _own(doc, key, ident):
        return str(ident) in doc['_own'].get(key, ())

    def _rows(self, pid, table):
        """All records of a table as the game would see them: the original's with the mod's on top."""
        return {k: r for k, r in {**self.store.catalog_rows(table), **self.store.editing_rows(self.store.project(pid), table)}.items() if isinstance(r, dict)}

    # ── saving ──
    def _save(self, draft, summary, tables=None):
        """Everything this call has changed, in one step. Nothing is reported as saved that the files do not show."""
        story, tables = draft.changes(), {k: v for k, v in (tables or {}).items() if v and (v.get('set') or v.get('remove'))}
        if not story and not tables:
            return {'saved': True, **summary, 'note': '内容与原来相同，没有需要保存的修改。'}
        result = save_all.run(self.store, {'projectId': draft.id, **({'story': story} if story else {}), **({'tables': tables} if tables else {})}, server)
        if (result.get('story') or {}).get('rebase'):
            raise AgentError('模组刚被编辑器或其他程序修改，请重新读取后再试一次。', code='conflict')
        if result['failed']:
            raise AgentError('未能写入：' + '；'.join(f['message'] for f in result['failed'][:3]), code='not_saved')
        wanted = ((story or {}).get('rows') or {}).get('talks', {}).get('set') or {}
        if wanted:
            there = self.store.editing_rows(self.store.project(draft.id), 'TalkCfg')
            lost = [k for k in wanted if k not in there]
            if lost:
                raise AgentError(f'写入未完成：{len(lost)} 句对话没有保存到模组。', code='not_saved')
        notes = [n['message'] for n in result['notes']]
        return {'saved': True, **summary, **({'problems': notes[:12]} if notes else {})}

    def _save_tables(self, pid, tables, summary, notes=()):
        result = save_all.run(self.store, {'projectId': pid, 'tables': tables}, server)
        if result['failed']:
            raise AgentError('未能写入：' + '；'.join(f"{f['table']}：{f['message']}" for f in result['failed'][:4]), code='not_saved')
        problems = [*notes, *[n['message'] for n in result['notes']]]
        return {'saved': True, **summary, **({'problems': problems[:12]} if problems else {})}

    # ── names ──
    def _person_name(self, doc, ident):
        if ident == NARRATOR:
            return '旁白'
        ident = int(ident) if isinstance(ident, float) else ident  # the original's movements hold 102.0
        row = doc.get('persons', {}).get(str(ident))
        return (row or {}).get('name') or f'人物 {ident}'

    def _speaker(self, doc, value):
        """A person given as a number, 旁白/narrator, 主角/protagonist, or a name."""
        if value is None or value == '':
            return NARRATOR
        if is_number(value):
            ident = int(value)
            if ident != NARRATOR and str(ident) not in doc.get('persons', {}):
                raise AgentError(f'找不到人物编号 {ident}。可用 list_persons 查看。')
            return ident
        text = str(value).strip()
        if text.casefold() in ('旁白', 'narrator', 'narration'):
            return NARRATOR
        if text.casefold() in ('主角', '玩家', 'protagonist', 'player'):
            return PROTAGONIST
        matches = [int(k) for k, row in doc.get('persons', {}).items() if row.get('name') == text]
        if len(matches) == 1:
            return matches[0]
        if matches:
            told = [f'{m} 为{doc["persons"][str(m)]["note"]}' for m in matches if doc['persons'][str(m)].get('note')]
            raise AgentError(f'名为“{text}”的人物有多个，请用编号：' + SEVERAL(map(str, matches)) + ''.join(f'。{t}' for t in told[:3]))
        raise AgentError(f'找不到名为“{text}”的人物。' + near(text, (r.get('name') for r in doc.get('persons', {}).values())) + '可用 list_persons 查看，或直接写人物编号。')

    def _people(self, doc, value, speaker):
        if value is True:
            return [speaker] if speaker >= 0 else []
        return [self._speaker(doc, v) for v in (value if isinstance(value, list) else [value]) if v not in (None, False, '')]

    def _by_name(self, value, what, label):
        """"{"罗晓": …}" with people as keys; anything else is explained."""
        if not isinstance(value, dict):
            raise AgentError(f'{what} 应为对象，例如 {{"人物": {label}}}：{value!r}。')
        return value.items()

    def _named(self, pid, table, value, label):
        """A record by its number or its name."""
        import bench_api
        rows, text = self._rows(pid, table), str(value).strip()
        if is_number(value) and str(int(value)) in rows:
            return int(value)
        hits = [k for k, r in rows.items() if bench_api.label(r) == text]
        if len(hits) == 1:
            return int(hits[0])
        if hits:
            raise AgentError(f'{label}“{value}”有多个同名内容，请写编号：{SEVERAL(hits[:6])}。')
        raise AgentError(f'{label}“{value}”不存在。' + (near(text, map(bench_api.label, rows.values()), 4) or '请写编号。'))

    def _place(self, pid, value):
        return 0 if value in NOTHING or value == '0' else self._named(pid, 'MapCfg', value, '地点')

    def _event_id(self, doc, value, label='事件'):
        """An event of the mod or of the original by number or title."""
        text, native = str(value).strip(), self.store.catalog_rows('EvtCfg')
        if is_number(value) and (str(int(value)) in doc['events'] or str(int(value)) in native):
            return int(value)
        for rows in (doc['events'], native):
            hits = [k for k, r in rows.items() if isinstance(r, dict) and (r.get('title') or '') == text]
            if len(hits) == 1:
                return int(hits[0])
            if hits:
                raise AgentError(f'名为“{text}”的事件有多个，请用编号：{SEVERAL(hits[:10])}。')
        raise AgentError(f'找不到{label}“{value}”。' + (near(text, (r.get('title') for r in doc['events'].values()), 4) or '可用 find 查找。'))

    def _event_row(self, doc, ident):
        row = doc['events'].get(str(ident))
        if not row:
            raise AgentError(f'事件 {ident} 是原版事件，模组中没有它的副本。请先用 adopt_original 放进模组。' if str(ident) in self.store.catalog_rows('EvtCfg') else f'找不到事件 {ident}。可用 find 查找。')
        return row

    def _line(self, doc, value):
        ident = number(value, '对话编号')
        if str(ident) not in doc['talks']:
            raise AgentError(f'找不到对话 {ident}。编号可能已经变化，请用 get_event 重新读取。')
        return ident

    # ── pictures and sounds by name ──
    def _axis(self, value):
        found = AXES.get(str(value).strip().casefold()) or (int(value) if is_number(value) else None)
        if found not in (1, 2, 3):
            raise AgentError(f'登场位置无效：{value!r}。可写“左”“中”“右”。')
        return found

    def _drawn(self, person):
        """The expressions the game's own figure of a person has. Known once the editor has read it from the game files."""
        from storage_paths import game_cache
        found, folder = None, game_cache(Path(self.store.game)) / 'native-portrait-status'
        for path in [p for name in (str(person), *(['0-female'] if person == PROTAGONIST else [])) for p in folder.glob(name + '-[01]-?.json')]:
            status = server.read_json(path, {})
            if isinstance(status.get('faces'), list):
                found = (found or {0}) | set(status['faces']) - set(status.get('sameAsDefault') or [])
        return found

    def _faces(self, doc, person):
        """{number: name} of the expressions this person has, and whether that is known for certain."""
        cache = doc.setdefault('_faces', {})
        if person not in cache:
            own, row = {}, doc.get('persons', {}).get(str(person)) or {}
            for key, face in doc.get('faces', {}).items():
                if str(key).isdigit() and int(key) // 1000 == person and isinstance(face, dict):
                    own[int(key) % 100] = own.get(int(key) % 100) or face.get('name') or ''
            name = lambda n: own.get(n) or (FACES[n] if n < len(FACES) else f'表情 {n}')
            drawn = self._drawn(person) if any(row.get(k) for k in ('l2d', 'l2d2')) or str(person) in self.store.catalog_rows('PersonCfg') else set()
            cache[person] = ({n: name(n) for n in sorted({0, *own, *(range(len(FACES)) if drawn is None else drawn)})}, drawn is not None)
        return cache[person]

    def _expression(self, doc, person, value):
        has, certain = self._faces(doc, person)
        if is_number(value):
            found = number(value, '表情编号', 0, 99)
        else:
            text = str(value or '').strip()
            found = next((n for n, name in sorted(has.items()) if name == text), None)
            if found is None and text in FACES:
                found = FACES.index(text)
            if found is None:
                raise AgentError(f'找不到表情“{text}”。' + near(text, has.values()) + '可用 list_assets(kind="expressions", person=…) 查看。')
        if certain and found not in has:
            raise AgentError(f'{self._person_name(doc, person)}没有表情“{value}”。已有：{SEVERAL(has[n] for n in sorted(has))}。')
        return found

    def _sounds(self, pid):
        return {k: r for k, r in self._rows(pid, 'AudioCfg').items() if k.isdigit()}

    def _audio(self, rows, value, kind):
        """Music (AudioCfg type 1) or a sound effect (type 2), by number or name. The game plays nothing else on a line."""
        wanted, label = (1, '背景音乐') if kind == 'music' else (2, '音效')
        help_text = f'可用 list_assets(kind="{"music" if kind == "music" else "sounds"}") 查看。'
        if is_number(value):
            row = rows.get(str(int(value)))
            if row is None:
                raise AgentError(f'找不到{label} {value}。{help_text}')
            if row.get('type', 1) != wanted:
                raise AgentError(f'声音 {value} 不是{label}，不能用在这里。{help_text}')
            return int(value)
        import asset_labels
        text = str(value or '').strip()
        found = [k for k, r in rows.items() if r.get('type', 1) == wanted and text in (r.get('name'), asset_labels.asset_name(r, 'audio'))]
        found = found or [k for k, r in rows.items() if r.get('type', 1) == wanted and text and text.casefold() in str(r.get('url') or '').casefold()]
        if len(found) == 1 or found and all(rows[m].get('url') == rows[found[0]].get('url') for m in found):
            return int(found[0])
        if found:
            raise AgentError(f'名为“{text}”的{label}有多个，请用编号：' + SEVERAL(found[:10]))
        raise AgentError(f'找不到{label}“{text}”。{help_text}')

    def _music(self, rows, value):
        """{"name"|"id", "loop", "volume"} or a bare name or number."""
        spec = value if isinstance(value, dict) else {'id': value}
        volume = spec.get('volume', 1)
        if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not 0 <= volume <= 1:
            raise AgentError('音量应在 0 到 1 之间。')
        return {'audioId': self._audio(rows, spec.get('id', spec.get('name')), 'music'), 'loop': bool(spec.get('loop', True)), 'volume': volume}

    def _background(self, doc, value):
        """A background by number, name or file name; 0 keeps the present one, -1 is black, -2 black with everybody staying."""
        import asset_labels
        text, rows = str(value or 0).strip(), doc.get('backgrounds', {})
        if text in ('黑屏', '-1', '黑屏保留人物', '-2', '0'):
            return {'黑屏': -1, '黑屏保留人物': -2}.get(text) or int(text)
        if is_number(value):
            if str(int(value)) in rows:
                return int(value)
            raise AgentError(f'找不到背景 {value}。可用 list_assets(kind="backgrounds") 查看。')
        word = text.casefold()
        found = [k for k, r in rows.items() if word == asset_labels.asset_name(r, 'background').casefold()] or [k for k, r in rows.items() if word in str((r or {}).get('url') or '').casefold()]
        if len(found) == 1:
            return int(found[0])
        raise AgentError(f'背景“{value}”匹配多个，请用编号：' + SEVERAL(found[:10]) if found else f'找不到背景“{value}”。可用 list_assets(kind="backgrounds") 查看。')

    def _cg(self, doc, value):
        """A CG shown from this line on (4015), 'end' to close it (4017), or nothing."""
        if value in ('end', '结束', '关闭'):
            return [4017]
        if value in NOTHING:
            return []
        rows = doc.get('cgs', {})
        found = [str(int(value))] if is_number(value) and str(int(value)) in rows else [k for k, r in rows.items() if (r or {}).get('name') == str(value).strip()]
        if len(found) != 1:
            raise AgentError(f'名为“{value}”的 CG 有多个，请用编号：{SEVERAL(found[:10])}。' if found else f'找不到 CG“{value}”。可用 list_assets(kind="cgs") 查看。')
        return [4015, int(found[0])]

    def _screen(self, doc, pid, given):
        given = given if isinstance(given, dict) else {'effect': given}
        base = SCREEN.get(str(given.get('effect')))
        if not base:
            raise AgentError(f'screen 可写：{SEVERAL(SCREEN)}。')
        value = given.get('value')
        if value is None:
            return list(base)
        return [base[0], self._named(pid, 'ItemCfg', value, '物品') if base[0] == 4004 else self._background(doc, value) if base[0] == 4018 else value]

    def _side(self, pid, name):
        import bench_api
        return bench_api._side(self.store, self.store.project(pid), name, server)

    def _outfit(self, pid, person, value):
        if is_number(value):
            return int(value)
        slots = (self._side(pid, 'PersonOutfitCfg').get(str(person)) or {}).get('slots') or {}
        found = next((int(k) for k, v in slots.items() if (v or {}).get('name') == value), None)
        if found is None:
            raise AgentError(f'该人物没有名为“{value}”的服装。已有：{SEVERAL((v or {}).get("name", k) for k, v in slots.items()) or "默认服装"}。')
        return found

    # ── who stands on the stage ──
    def _stage_row(self, doc, row, present, background):
        """Follow one line the way the game's NewTalkView does: another background clears the cast (except -2), a line
        without movements brings its speakers in, entrances and exits change the cast."""
        if not str(row.get('content') or '').strip():
            return background  # the game skips empty lines entirely
        bg = int(row['bg']) if is_number(row.get('bg')) else 0
        if bg in (-1, -2) or bg > 0 and bg != background and str(bg) in doc.get('backgrounds', {}):
            if bg != -2:
                present.clear()
            background = bg if bg > 0 else background
        actions = acts(row)
        if not actions:
            for person in ids(row.get('roleIds')):
                if person >= 0:
                    present.setdefault(person, None)
        for action in actions:
            person, code = action[0], action[1]
            if code in ENTRY:
                present[person] = int(action[3]) if len(action) > 3 and is_number(action[3]) else present.get(person)
            elif code in EXIT:
                present.pop(person, None)
            elif isinstance(code, (int, float)) and code >= 3000:
                present.setdefault(person, None)
        return background

    def _stage_before(self, doc, event, line, including=False):
        """(who is on stage and where, the background) when this line starts, on a way from the beginning of the event."""
        present, background = {}, 0
        starts = ids((doc['events'].get(str(event)) or {}).get('talkId')) if event else []
        if line is None or not starts:
            return present, background
        parent, queue = dict.fromkeys(starts), list(starts)
        while queue and line not in parent:
            at = queue.pop(0)
            for target in self._following(doc, at):
                if target not in parent:
                    parent[target] = at
                    queue.append(target)
        path, at = [], line if line in parent else None
        while at is not None:
            path.append(at)
            at = parent[at]
        for tid in reversed(path if including else path[1:]):
            background = self._stage_row(doc, doc['talks'].get(str(tid), {}), present, background)
        return present, background

    def _stand(self, doc, first, wanted, stage=None):
        """Bring people on stage where the lines leave it open: whoever speaks, the protagonist beside them, people on the
        left looking to the right, and whoever the narrator describes in the light. Only the lines in `wanted` change."""
        speaks = any(speaker_of(doc['talks'][str(t)]) == PROTAGONIST for t in wanted)
        nicknames = {int(k): [n for n in [r.get('name'), *(r.get('nicknames') or [])] if n] for k, r in doc['persons'].items() if str(k).isdigit()}
        waiting, seen = [(first, *(stage or ({}, 0)))], set()
        while waiting:
            tid, here, background = waiting.pop()
            here = dict(here)
            while tid in wanted and tid not in seen:
                seen.add(tid)
                row = doc['talks'][str(tid)]
                roles, who, bg = [list(a) for a in acts(row)], speaker_of(row), row.get('bg') or 0
                if bg == -1 or bg > 0 and bg != background:
                    here = {}
                background = bg if bg > 0 else background
                here.update({a[0]: (a[3] if len(a) > 3 else 1) for a in roles if a[1] in ENTRY})
                missing = [who] if who >= 0 and who not in here else []
                if speaks and PROTAGONIST not in here and PROTAGONIST not in missing and (here or missing):
                    missing.append(PROTAGONIST)
                for person in sorted(missing, key=lambda p: p != PROTAGONIST):
                    free = [axis for axis in ((1, 3, 2) if person == PROTAGONIST else (2, 3, 1)) if axis not in here.values()]
                    here[person] = (free or [3])[0]
                    roles.insert(0, [person, 1002, 1, here[person], 0])
                turned = {a[0] for a in roles if a[1] in (3005, 3007)}
                for a in [a for a in roles if a[1] in ENTRY and (a[3] if len(a) > 3 else 1) == 1 and a[0] not in turned]:
                    roles.insert(roles.index(a) + 1, [a[0], 3007, 0])
                if roles != (row.get('roles') or []):
                    row['roles'] = roles
                if who < 0 and not row.get('highlights'):
                    text = str(row.get('content') or '')
                    row['highlights'] = [p for p in here if any(n in text for n in nicknames.get(p, [])) or p == PROTAGONIST and '你' in text]
                for a in roles:
                    if a[1] in EXIT:
                        here.pop(a[0], None)
                on = next(iter(ids(row.get('nextTalk'))), None)
                waiting += [(t, here, background) for t in self._following(doc, tid) if t != on]
                tid = on

    def _movements(self, doc, pid, spec, who, present, background):
        """(movements, background of this line, background from here on) of one line, given who is on stage."""
        roles, bg = [], 0
        if spec.get('background') not in (None, ''):
            bg = self._background(doc, spec['background'])
            if bg in (-1, -2) or bg > 0 and bg != background:
                if bg != -2:
                    present.clear()
                background = bg if bg > 0 else background
        for person, side in [(self._speaker(doc, p), side) for p, side in (self._by_name(spec['cast'], 'cast', '"左"') if spec.get('cast') else ())] + ([(who, spec['enter'])] if spec.get('enter') not in (None, False, '', 0) and who >= 0 else []):
            axis = self._axis(side)
            if present.get(person) != axis:  # someone who already stands there stays: entering again would restart the entrance
                roles = [a for a in roles if a[0] != person] + [[person, 1002, 1, axis, 0]]
            present[person] = axis
        if spec.get('expression') not in (None, '') and who >= 0:
            roles.append([who, 3000, self._expression(doc, who, spec['expression'])])
        for name, value in self._by_name(spec['expressions'], 'expressions', '"高兴"') if spec.get('expressions') else ():
            person = self._speaker(doc, name)
            roles.append([person, 3000, self._expression(doc, person, value)])
        for name, value in self._by_name(spec['outfit'], 'outfit', '"校服"') if spec.get('outfit') else ():
            person = self._speaker(doc, name)
            roles.append([person, 3006, self._outfit(pid, person, value)])
        if spec.get('actions'):
            roles += self._raw_actions(doc, spec['actions'])
        for person in self._people(doc, spec['exit'], who) if spec.get('exit') else []:
            if person in present or person == who or any(a[0] == person for a in roles):
                roles.append([person, 2002, 0])
        self._stage_row(doc, {'content': ' .', 'roleIds': [who], 'roles': roles}, present, background)
        return roles, bg, background

    def _raw_actions(self, doc, value):
        if not isinstance(value, list) or not all(isinstance(a, list) and len(a) >= 2 for a in value):
            raise AgentError('actions 应为动作数组的列表，如 [["小雅", 3001, 1, 0, 1]]（人物、动作编号、参数）。')
        for action in value:
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in action[1:]):
                raise AgentError(f'动作参数应为数字：{action!r}')
        return [[self._speaker(doc, a[0]), *a[1:]] for a in value]

    # ── the way through an event ──
    @staticmethod
    def _following(doc, tid):
        """Where a line can lead: on, to its failed side, through its options."""
        row, out = doc['talks'].get(str(tid)) or {}, []
        out += [*ids(row.get('nextTalk')), *ids(row.get('nextTalk2'))]
        for option in choices(row):
            found = doc.get('options', {}).get(str(option)) or {}
            out += [*ids(found.get('talkId')), *ids(found.get('talkId2'))]
        return out

    def _walk(self, doc, starts):
        order, seen, stack = [], set(), list(reversed(starts))
        while stack:
            tid = stack.pop()
            if tid in seen or str(tid) not in doc['talks']:
                continue
            seen.add(tid)
            order.append(tid)
            stack.extend(reversed(self._following(doc, tid)))
        return order

    def _chain(self, doc, event):
        row = self._event_row(doc, event)
        starts = [*ids(row.get('talkId')), *[t for o in ids(row.get('options')) for t in ids((doc['options'].get(str(o)) or {}).get('talkId'))]]
        return self._walk(doc, starts)

    # ── new numbers ──
    def _new_event_id(self, draft):
        registry, doc = self._call(self.store.record_ids.public, draft.id), draft.doc
        used = {int(v) for values in registry.get('tables', {}).values() for v in values if str(v).isdigit()} | {int(v) for v in registry.get('reservedIds', []) if str(v).isdigit()}
        used |= {int(k) for k in doc['events'] if str(k).isdigit()} | doc['_busy']['events'] | {int(k) // 1000 for k in doc['talks'] if str(k).isdigit()}
        while True:
            found = random.randint(1000000, 1999999)
            if found not in used:
                return found

    def _free(self, doc, key, block, count):
        """Numbers for new lines (block*1000+n) or options (block*100+n), clear of everything written, deleted or being typed."""
        factor = {'talks': 1000, 'options': 100}[key]
        taken = {int(k) for k in doc.get(key, {}) if str(k).isdigit()} | {int(v) for v in doc.get('catalogIds', {}).get(key, []) if str(v).isdigit()} | {int(v) for v in doc.get('deletedIds', [])} | doc['_busy'].get(key, set())
        free = [block * factor + n for n in range(1, factor) if block * factor + n not in taken]
        if len(free) < count:
            raise AgentError(f'事件 {block} 下的{"对话" if key == "talks" else "选项"}编号不足（每个事件最多 {factor - 1} 个），请拆成多个事件。')
        return free[:count]

    # ── writing lines ──
    def _check_lines(self, lines, where='lines'):
        """Unknown words are refused before anything is built: skipping them would lose what somebody has written."""
        if not isinstance(lines, list) or not lines:
            raise AgentError(f'{where} 应为数组，至少包含一句对话，例如 [{{"speaker": "旁白", "text": "……"}}]。')
        for n, spec in enumerate(lines, 1):
            if not isinstance(spec, dict):
                raise AgentError(f'{where} 第 {n} 句应为对象，例如 {{"speaker": "旁白", "text": "……"}}。')
            if 'display_name' in spec:
                spec.setdefault('displayName', spec.pop('display_name'))
            wrong = sorted(set(spec) - LINE_KEYS)
            if wrong:
                hint = {'check': '句子上的成功判定在写入后用 edit_line 的 check 与 next_if_failed 设置。', 'condition': '条件写在选项上，或在写入后用 edit_line 的 check 设置。'}.get(wrong[0])
                raise AgentError(f'{where} 第 {n} 句有无法识别的内容“{SEVERAL(wrong)}”。' + (hint or near(wrong[0], LINE_KEYS, 1, .3)) + f'可用：{SEVERAL(sorted(LINE_KEYS))}。')
            if not isinstance(spec.get('text', ''), str):
                raise AgentError(f'{where} 第 {n} 句的 text 应为文字：{spec["text"]!r}。')
            if not spec.get('text', '').strip() and not any(spec.get(k) for k in ('cg', 'screen', 'options')):
                raise AgentError(f'{where} 第 {n} 句没有文字。')
            if spec.get('options') is not None and not isinstance(spec['options'], list):
                raise AgentError(f'{where} 第 {n} 句的 options 应为数组，例如 [{{"text": "好"}}]。')
            for option in spec.get('options') or []:
                self._check_option(option)

    def _check_option(self, option, keys=OPTION_KEYS):
        if not isinstance(option, dict) or not str(option.get('text') or '').strip():
            raise AgentError('每个选项应为对象，并写明 text（选项文字）。')
        wrong = sorted(set(option) - keys)
        if wrong:
            raise AgentError(f'选项有无法识别的内容“{SEVERAL(wrong)}”。可用：{SEVERAL(sorted(keys))}。')
        if option.get('fail_lines') and not option.get('check'):
            raise AgentError(f'选项“{option["text"][:12]}”写了 fail_lines，但没有写 check（成功判定）。')
        for part in ('lines', 'fail_lines'):
            if option.get(part):
                self._check_lines(option[part], f'选项“{option["text"][:12]}”的 {part}')

    def _flat(self, specs):
        """Every line in reading order: a line, then what its options lead to, then the next one."""
        out = []
        for spec in specs or []:
            out.append(spec)
            for option in spec.get('options') or []:
                out += [*self._flat(option.get('lines')), *self._flat(option.get('fail_lines'))]
        return out

    def _write(self, draft, block, specs, names, *, then=None, stage=None, keys=None):
        """Lines with everything they carry, chained in order, each option with its own numbers. Returns (first, all)."""
        doc, pid, flat = draft.doc, draft.id, self._flat(specs)
        numbers = dict(zip(map(id, flat), self._free(doc, 'talks', block, len(flat))))
        options = [o for s in flat for o in s.get('options') or []]
        marks = dict(zip(map(id, options), self._free(doc, 'options', block, len(options)) if options else ()))
        order, starts = [numbers[id(s)] for s in flat], {}
        sounds = self._sounds(pid) if any(s.get('sound') or s.get('music') for s in flat) else {}

        def chain(items, onward, present, background):
            mine = [numbers[id(s)] for s in items]
            for n, (spec, tid) in enumerate(zip(items, mine)):
                after = mine[n + 1] if n + 1 < len(mine) else onward
                row, who, said = server.inert_talk(tid, [after] if after else []), self._speaker(doc, spec.get('speaker')), f'“{spec.get("text", "")[:12]}”'
                row.update(content=spec.get('text', ''), roleIds=[who])
                if spec.get('displayName'):
                    row['roleName'] = str(spec['displayName'])
                row['roles'], bg, background = self._movements(doc, pid, spec, who, present, background)
                if bg:
                    row['bg'] = bg
                if spec.get('effect'):
                    row['effect'] = self._checked('effect', spec['effect'], names, f'{said}的 effect ')
                if spec.get('cg') not in NOTHING:
                    row['screenEffect'] = self._cg(doc, spec['cg'])
                row.update({field: number(spec[key], key, 0, most) for key, field, most in CHOICE_LIMITS if spec.get(key) not in NOTHING})
                if spec.get('screen'):
                    row['screenEffect'] = self._screen(doc, pid, spec['screen'])
                if spec.get('sound') not in (*NOTHING, []):
                    draft.cues()['sfx'][str(tid)] = [{'audioId': self._audio(sounds, v, 'sound'), 'volume': 1} for v in (spec['sound'] if isinstance(spec['sound'], list) else [spec['sound']])]
                if spec.get('music') == RESTORE:  # not a piece: the season's music comes back when the story closes
                    row['audio'] = -1
                elif spec.get('music') not in NOTHING:
                    starts[tid] = self._music(sounds, spec['music'])
                draft.put('talks', tid, row)
                if spec.get('options'):
                    row['nextTalk'], back = [], after if spec.get('rejoin', True) else None
                    for option in spec['options']:
                        on = back if option.get('rejoin', True) else None
                        row['option'].append(self._option(draft, marks[id(option)], option, on, names, lambda lines, on=on: chain(lines, on, dict(present), background), keys))
                        self._fold(draft, tid, marks[id(option)], [numbers[id(s)] for part in ('lines', 'fail_lines') for s in option.get(part) or []], on)
            return mine[0] if mine else onward
        present, background = stage or ({}, 0)
        first = chain(specs, then, dict(present), background)
        if starts:  # music runs until the next piece begins, along the branch it was written in
            import scoring
            marks = {tid: n for n, tid in enumerate(starts, 1)}
            heard, cues = scoring.spread(order, scoring.graph(doc['talks'], doc['options'], order), marks), draft.cues()
            for tid, n in marks.items():
                cues['bgm'].append({'id': 'ai-' + uuid.uuid4().hex[:16], **starts[tid], 'talkIds': [t for t in order if heard.get(t) == n]})
        return first, order

    def _option(self, draft, ident, given, back, names, chain, keys=None):
        """One option and the lines behind it. Whatever `given` does not mention stays as it was."""
        said = f'选项“{given["text"][:12]}”的 '
        row = clone(draft.doc.get('options', {}).get(str(ident)) or {'id': ident, 'content': '', 'talkId': [back] if back else [], 'talkId2': [], 'effect': [], 'effect2': [], 'check': [], 'precondition': []})
        row['content'] = given['text'].strip()
        for key, field, kind in (('condition', 'precondition', 'condition'), ('effect', 'effect', 'effect'), ('check', 'check', 'condition'), ('fail_effect', 'effect2', 'effect')):
            if key in given:
                row[field] = self._checked(kind, given[key], names, said + key + ' ')
        draft.put('options', ident, row)  # before its lines: a choice inside them must not get the same number
        for part, field in (('lines', 'talkId'), ('fail_lines', 'talkId2')):
            if given.get(part):
                row[field] = [chain(given[part])]
        if given.get('next_event') not in NOTHING:  # queued now, played by the closing button at the end of this branch
            row['effect'] = [*[e for e in row['effect'] if e[:2] != [50, 100]], [50, 100, given['next_event']]]
        if given.get('key') and keys is not None:
            keys[str(given['key'])] = ident
        draft.numbers[id(given)] = ident
        return ident

    @staticmethod
    def _fold(draft, line, option, lines, back):
        """The editor shows the lines of an option folded under it; every line belongs to one option only."""
        if lines:
            draft.doc['branchFolders'][f'{line}:{option}'] = {'parentTalkId': int(line), 'optionId': int(option), 'talkIds': lines, 'continuation': {'kind': 'talk', 'talkId': back} if back else {'kind': 'end'}}

    @staticmethod
    def _close(draft, lines):
        """Each way through an event ends on the shared 确定 button. Without it an event queued for the same round never follows."""
        for tid in lines:
            row = draft.doc['talks'].get(str(tid))
            if row and not any(row.get(k) for k in ('nextTalk', 'nextTalk2', 'option', 'miniGame', 'check')):
                draft.row('talks', tid)['option'] = [1]

    @staticmethod
    def _onward(draft, line, target):
        """The line a branch goes on to is written down once more beside the branch: keep both the same."""
        for folder in draft.doc['branchFolders'].values():
            if ids(folder.get('talkIds'))[-1:] == [int(line)] and folder.get('kind') != 'condition':
                folder['continuation'] = {'kind': 'talk', 'talkId': int(target)} if target else {'kind': 'end'}
