"""The story of a mod for AI tools: names instead of numbers, lines with everything they carry, one way of saving.

The assistant inside the editor, other AI programs (studio_mcp.py) and the command line (studio_cli.py) all work through
studio_author.Author, which stands on this. It drives the editor's own StudioStore, so rules, checks and backups are the
editor's. A call collects its changes in a Draft and saves them in one step. Only rows it has really changed go out, and
when the mod was changed in the meantime the call is refused and has to be made again on what is there now.
"""
from __future__ import annotations

from plain import clone, same
import difflib
import random
import re
import subprocess
import time
import uuid
import weakref
from pathlib import Path

import assistant_rules
import outfits
import save_all
import server
from game_locator import GameLocations
from original_dialogue import read_in_order
from scoring import RESTORE

NARRATOR, PROTAGONIST = -1, 0
MAX_ID = 2147483647
# Native TalkAxis: Left = 1, Right = 2, Mid = 3 (the editor shows them as 左侧 / 右侧 / 中间).
AXES = {'左': 1, '左侧': 1, '左边': 1, 'left': 1, '右': 2, '右侧': 2, '右边': 2, 'right': 2,
        '中': 3, '中间': 3, '中央': 3, 'mid': 3, 'middle': 3, 'center': 3, 'centre': 3}
AXIS_NAMES = {1: '左', 2: '右', 3: '中'}
# Standard expression slots, as the editor names them. Mods may name their own in ModFaceCfg.
FACES = ['默认', '高兴', '生气', '伤心', '害羞', '喜欢', '认真', '疑惑', '惊讶', '得意', '微笑', '坏笑', '担心', '害怕', '难过', '咆哮', '窘迫', '不满', '冷笑', '无语', '苦笑']
MORE_FACES = {21: '低落', 23: '动摇', 24: '冷眼', 25: '俏皮', 26: '尴尬', 27: '强忍失落'}  # pictures the game has no word for, called as in the handbook
ENTRY, EXIT = (1001, 1002, 1003), (2001, 2002)
CLOSING = {1, 10, 11, 12, -11}  # the game's own closing buttons, shared by every event: not a choice
ACTION_NAMES = {1001: '直接登场', 1002: '渐显登场', 1003: '从下方登场', 2001: '滑动退场', 2002: '渐隐退场', 3000: '切换表情', 3001: '跳跃',
                3002: '摇晃', 3003: '调整大小', 3004: '水平移动', 3005: '转身', 3006: '更换服装', 3007: '翻转', 3008: '垂直移动', 3009: '气泡表情', 3012: '黑影', 3013: '取消黑影', 3014: '更换发型'}
CALL = '打电话'
SCREEN = {'抖动': [4001, .15], '模糊': [4002], '清除背景效果': [4003], '展示物品': [4004], '旧照片': [4009], '反色': [4010], '闭眼': [4011, 1], '睁眼': [4011, 0], '闪白': [4012, 1], '彩纸': [4013], '展示图片': [4018], '挂电话': [4008], '稍后转场': [4006]}
SHOW = {v[0]: k for k, v in SCREEN.items() if k != '睁眼'} | {4007: CALL, 4015: 'CG', 4016: '漫画', 4017: '结束 CG', 4019: '小插图'}
MEANT = {'震动': '抖动', '黑屏': '闭眼', '全黑': '闭眼', '变黑': '闭眼', '关灯': '闭眼', '亮起': '睁眼', '变亮': '睁眼', '开灯': '睁眼', '泛黄': '旧照片', '回忆': '旧照片', '恢复': '清除背景效果', '清除': '清除背景效果', '清除效果': '清除背景效果', '礼花': '彩纸', '撒花': '彩纸',
         '通话': CALL, '通话开始': CALL, '开始通话': CALL, '接电话': CALL, '来电': CALL, '通话结束': '挂电话', '结束通话': '挂电话', '挂断': '挂电话', '一段时间后': '稍后转场', '晃动': '抖动'}  # what the same effects are called elsewhere
LINE_KEYS = {'speaker', 'text', 'displayName', 'enter', 'expression', 'expressions', 'exit', 'background', 'sound', 'actions', 'music', 'options', 'rejoin', 'cast', 'screen', 'effect', 'cg', 'outfit', 'time_limit', 'max_options', 'condition', 'gender', 'highlights', 'paper'}
CHOICE_LIMITS = (('time_limit', 'time', 99), ('max_options', 'maxoptions', 20))  # seconds to choose in, and how many options are drawn
OPTION_KEYS = {'text', 'lines', 'goto', 'condition', 'effect', 'check', 'minigame', 'fail_lines', 'goto_if_failed', 'fail_effect', 'next_event', 'key', 'rejoin'}
NOTHING = (None, '', 0, 'none', '无')
SEVERAL = '、'.join


class AgentError(Exception):
    """message: what the author reads as well. cause: what a service or a library has said in its own language, for the AI alone."""

    def __init__(self, message, *, warnings=None, code='error', cause=''):
        super().__init__(message)
        self.message, self.warnings, self.code, self.cause = message, warnings or [], code, cause


class Unknown(AgentError):
    """Nothing is called so. Whoever has another way to read the name may try that."""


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
    """The movements of a line: [person, action, …]. The original writes 102.0 where 102 is meant."""
    return [[int(v) if type(v) is float and v == int(v) else v for v in a] for a in (row or {}).get('roles') or [] if isinstance(a, list) and len(a) > 1]


def speaker_of(row):
    return next(iter(ids((row or {}).get('roleIds'))), NARRATOR)


def is_number(value):
    return isinstance(value, int) and not isinstance(value, bool) or isinstance(value, str) and re.fullmatch(r'-?\d+', value.strip()) is not None


def shortened(old, new, least=40):
    """Whether a text was written back from an excerpt: much shorter than it was, and nearly all of it taken from the old one."""
    import difflib
    if not isinstance(old, str) or not isinstance(new, str) or len(old) < least or len(new) >= .75 * len(old):
        return False
    same = [b.size for b in difflib.SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks()]
    return max(same) >= 8 and sum(same) >= .6 * len(new)


def near(word, words, count=3, close=.4):
    found = difflib.get_close_matches(str(word), [w for w in dict.fromkeys(words) if w], count, close)
    return f'相近的有：{SEVERAL(found)}。' if found else ''


class Draft:
    """What one call changes in the story, beside the story as it was read. Nothing else is saved."""

    def __init__(self, project, doc):
        self.project, self.doc, self.was, self.redirect, self.outside = project, doc, {}, {}, {}
        self.numbers = {}  # {id(option as it was given): its number}
        self.kept, self.lit = {}, set()  # {event: the numbers its lines and options are going to have}, see _reserved; events another one brings up
        self.gates, self.rings, self.again, self.opened = [], [], [], []  # conditions on lines, calls, returns to a scene and what has to be closed again: settled when every line is in its place
        self.tables, self.remarks = {}, []  # records made along with the lines, and what has to be said about them
        self.moved = {}  # {table: {number: the one that takes its place}}, for lines, options and events that get another one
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
        delta = lambda now, old: {'set': {k: v for k, v in now.items() if not same(old.get(k), v)}, 'remove': [k for k in old if k not in now], 'base': {k: old[k] for k in now if k in old and not same(old[k], now[k])}}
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
        if any(self.moved.values()):
            out['idMappings'] = clone(self.moved)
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
        assistant_rules.native = weakref.ref(self.store)

    @classmethod
    def around(cls, store):
        """Work on a store that is already open (the assistant inside the editor)."""
        self = cls.__new__(cls)
        self.store = store
        assistant_rules.native = weakref.ref(store)  # the handbook quotes the author's own game
        return self

    def prepare(self):
        """The editor reads the original's tables when it starts. After an update of the game an AI tool may be the first to
        need them; without them every original person, event and place would look as if it did not exist."""
        if self.store.catalog_prepared() and not self.store.catalog_outdated():
            return
        try:
            command = server.worker_command(Path(server.__file__).with_name('extract_catalog.py'), self.store.game)
            subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=180, **server.process_options())
            self.store._catalog_tried = self.store._cfg_bundles()  # not once more for every tool when the new tables cannot be read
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

    def _load(self, mod, damaged=False):
        """(the mod, its story as it is on disk). What the author has typed but not saved yet is noted beside it. A file
        that cannot be read is no empty story: whoever does not ask for `damaged` hears about it instead."""
        project = self._project(mod)
        doc = self._call(self.store.load, project['id'])
        if not damaged:
            self._readable(doc, *(doc.get('unreadableTables') or ()))
        self.unsaved = save_all.live_tables(self.store.project(project['id']), server) if not project.get('readOnly') else {}
        doc['_busy'] = {key: {int(k) for k in (self.unsaved.get(table) or {}).get('set', {}) if str(k).isdigit()} for table, key in (('TalkCfg', 'talks'), ('OptionCfg', 'options'), ('EvtCfg', 'events'))}
        doc['_own'] = {key: {str(v) for v in found} for key, found in doc.get('localIds', {}).items()}
        return project, doc

    @staticmethod
    def _readable(doc, *keys):
        """Lines of a damaged file are not gone, only out of sight: nobody may take them for missing or write beside them."""
        lost = [doc['unreadableTables'][k] for k in keys if k in (doc.get('unreadableTables') or {})]
        if lost:
            raise AgentError(' '.join(lost), code='invalid_request')

    def _writable(self, mod):
        project, doc = self._load(mod, True)  # what does not depend on the damaged file can still be changed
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
        import studio_lines
        studio_lines.settle(self, draft)
        story, tables = draft.changes(), {k: v for k, v in {**draft.tables, **(tables or {})}.items() if v and (v.get('set') or v.get('remove'))}
        if not story and not tables:
            return {'saved': True, **summary, 'note': '内容与原来相同，没有需要保存的修改。'}
        before = self._faults(draft.id)
        result = save_all.run(self.store, {'projectId': draft.id, **({'story': story} if story else {}), **({'tables': tables} if tables else {})}, server)
        if (result.get('story') or {}).get('rebase'):
            raise AgentError('模组刚被编辑器或其他程序修改，请重新读取后再试一次。', code='conflict')
        if result['failed']:
            raise AgentError('未能写入：' + '；'.join(f['message'] for f in result['failed'][:3]), code='not_saved')
        wanted = ((story or {}).get('rows') or {}).get('talks', {}).get('set') or {}
        if wanted:
            there = self.store.editing_rows(self.store.project(draft.id), 'TalkCfg')
            cut = {int(e) for e in ((story['rows'].get('events') or {}).get('remove') or ())}  # what this very call has changed in an event it also deletes is gone with it
            lost = [k for k in wanted if k not in there and int(k) // 1000 not in cut]
            if lost:
                raise AgentError(f'写入未完成：{len(lost)} 句对话没有保存到模组。', code='not_saved')
        written = {(name, str(k)) for name, key in (('TalkCfg', 'talks'), ('OptionCfg', 'options'), ('EvtCfg', 'events')) for k in (((story or {}).get('rows') or {}).get(key) or {}).get('set') or ()} | {(t, str(k)) for t, v in tables.items() for k in v.get('set') or ()}
        told, gone = [n['message'] for n in result['notes']], ((((story or {}).get('rows') or {}).get('events')) or {}).get('remove') or []
        if tables and gone and any('仍被引用的事件' in t for t in told):  # said before the other tables of this very call were written
            there, project = '已删除仍被引用的事件，以下位置的引用需要自行调整：', self.store.project(draft.id)
            still = self.store.deletion_references(project, 'EvtCfg', {str(g) for g in gone}, self.store.editing_rows(project, 'EvtCfg'))
            told = [t for t in told if '仍被引用的事件' not in t] + ([there + '；'.join(still)] if still else [])
        notes = [*told, *self._caused(draft.id, before, written)]
        done = {'saved': True, **summary, **({'problems': notes[:12]} if notes else {})}
        remarks = [*draft.remarks, *self._stood_in(draft.doc)]
        return self._noted(remarks, done) if remarks else done

    def _stood_in(self, doc):
        """Which faces were written for others, one remark for each person."""
        import craft
        by = {}
        for (person, word, there), lines in doc.get('_alike', {}).items():
            by.setdefault(person, []).append(f'“{word}”用“{self._faces(doc, person)[0][there]}”' + (f'（{len(lines)} 句）' if len(lines) > 1 else ''))
        for person, words in by.items():
            has, looks = self._faces(doc, person)[0], craft.faces(person, doc.get('_term') or '') or {}
            if doc.get('_term') and person > 0 and looks:
                has = {n: name for n, name in has.items() if not n or n in looks}
            yield (f'{self._person_name(doc, person)}没有以下表情，已按原版改用相近的：{"，".join(words)}。' if len(has) > 1 else f'{self._person_name(doc, person)}没有表情画面，情绪由台词与动作表现。') + (
                f'此人有：{SEVERAL(name + (f"（{looks[n]}）" if looks.get(n) and looks[n] != name else "") for n, name in sorted(has.items()))}。' if len(has) > 1 else '')

    def _save_tables(self, pid, tables, summary, notes=()):
        before = self._faults(pid)
        result = save_all.run(self.store, {'projectId': pid, 'tables': tables}, server)
        if result['failed']:
            raise AgentError('未能写入：' + '；'.join(f"{save_all._label(self.store, f['table'])}：{f['message']}" for f in result['failed'][:4]), code='not_saved')
        problems = [*notes, *[n['message'] for n in result['notes']], *self._caused(pid, before, {(t, str(k)) for t, v in tables.items() for k in v.get('set') or ()})]
        return {'saved': True, **summary, **({'problems': problems[:12]} if problems else {})}

    def _faults(self, pid):
        """What the check of the whole mod finds at this moment. Only as long as that is quick: nobody waits for it after every sentence."""
        import mod_check
        if getattr(self, '_slow', None) == pid:
            return None
        started = time.monotonic()
        try:
            found = mod_check.run(self.store, pid, server)
        except (server.ApiError, OSError):
            return None
        if time.monotonic() - started > 4:
            self._slow = pid
        return None if found['more'] else found['issues']

    def _caused(self, pid, before, written=()):
        """In words, what was all right before this call and is wrong now, and what is still wrong with the records it has
        written: "saved" is no good news when the story breaks off there."""
        after = self._faults(pid) if before is not None else None
        if not after:
            return []
        sort = lambda i: {'ring': 'waits', 'too_late': 'waits', 'waits_in_vain': 'waits'}.get(i.get('kind'), i.get('kind') or i['problem'])
        spot = lambda i: (sort(i), i.get('event') if i.get('kind') == 'unreached' and i.get('event') else (i.get('table') or i.get('file'), i['id']) if 'id' in i else i.get('file'))
        was = {}
        for i in before:
            was.setdefault(spot(i), set()).update(i.get('ids') or ())
        new = [i for i in after if spot(i) not in was or i.get('kind') == 'unreached' and not set(i.get('ids') or ()) <= was[spot(i)] or (i.get('table'), i.get('id')) in written]
        if not new:
            return []
        said = self._worded_faults(pid, self._load(pid, True)[1], new)
        return said[:6] + ([f'另有 {len(said) - 6} 处问题未列出，用 check_mod 查看全部。'] if len(said) > 6 else [])

    def _worded_faults(self, pid, doc, issues):
        import mod_advice
        found = mod_advice.gather(issues, doc, self.store.project(pid).package, self.names(pid, doc), {i['table']: self.store.table_schema(i['table']).get('label') or i['table'] for i in issues if i.get('table')}, lambda *at: self._room(doc, *at))
        return [f'{i.get("where") or i.get("file") or ""}：{i["problem"]}' + (f' 修复：{i["fix"]}' if i.get('fix') else '') for i in found]

    def _stranded(self, draft, unasked):
        """Turns a change back that leaves events behind which could come and now never can. Once: whoever means it sends the same call again. `unasked`(marks): those
        nobody has been asked about yet. An event that is switched off is meant to stay away; what waits for it is named all the same."""
        import mod_check
        from studio_logic import NEVER
        before, rows = self._faults(draft.id) if unasked else None, (draft.changes() or {}).get('rows') or {}
        if before is None or not rows:
            return
        lost, off = {i['id'] for i in before if i.get('table') == 'EvtCfg' and i.get('kind') in mod_check.NEVER}, lambda e: NEVER in ((draft.doc['events'].get(e) or {}).get('condition') or [])
        new = [i for i in mod_check.never(self.store, draft.id, server, {table: rows[key] for key, table in (('events', 'EvtCfg'), ('talks', 'TalkCfg'), ('options', 'OptionCfg')) if key in rows}) if i['id'] not in lost and not off(i['id'])]
        if new and unasked([f'不触发 {i["id"]} {i["problem"]}' for i in new]):
            said = [text for i in new for text in self._worded_faults(draft.id, draft.doc, [i])]  # each with its own reason
            raise AgentError('尚未写入。这样修改后，以下事件不会触发：\n' + '\n'.join(said[:6]) + (f'\n另有 {len(said) - 6} 个事件。' if len(said) > 6 else '') + '\n改正后再次提交；确实要这样修改时，原样再次提交。', code='read_first')

    # ── names ──
    def _person_name(self, doc, ident):
        if ident == NARRATOR:
            return '旁白'
        ident = int(ident) if isinstance(ident, float) else ident  # the original's movements hold 102.0
        row = doc.get('persons', {}).get(str(ident))
        return (row or {}).get('name') or f'人物 {ident}'

    @staticmethod
    def _namesakes(doc, name):
        """Everybody of this name, without those the game itself remarks are doubles (“重复了，用338”) and never uses."""
        found = [int(k) for k, row in doc.get('persons', {}).items() if row.get('name') == name]
        return [m for m in found if not str(doc['persons'][str(m)].get('note') or '').startswith('重复')] or found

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
        matches = self._namesakes(doc, text)
        if len(matches) == 1:
            return matches[0]
        if matches:
            told = [f'{m} 为{doc["persons"][str(m)]["note"]}' for m in matches if doc['persons'][str(m)].get('note')]
            raise AgentError(f'名为“{text}”的人物有多个，请用编号：' + SEVERAL(map(str, matches)) + ''.join(f'。{t}' for t in told[:3]))
        called = [int(k) for k, row in doc.get('persons', {}).items() if text in (row.get('nicknames') or [])]  # “许老师” is how everybody in the story calls her
        called = called or [int(k) for k, row in doc.get('persons', {}).items() if len(text) > 1 and str(row.get('name') or '').endswith(text) and len(row['name']) - len(text) in (1, 2)]  # 知夏 for 沈知夏
        called = [k for k in called if self._own(doc, 'persons', k)] or called
        if len(called) == 1:
            return called[0]
        if called:
            raise AgentError(f'可以称为“{text}”的人物有多个，请写全名或编号：' + SEVERAL(f'{self._person_name(doc, k)}（{k}）' for k in called) + '。')
        raise AgentError(f'找不到名为“{text}”的人物。' + near(text, (n for r in doc.get('persons', {}).values() for n in (r.get('name'), *(r.get('nicknames') or [])))) + '可用 list_persons 查看，或直接写人物编号。')

    def _says(self, doc, value):
        """(whoever says a line, the name that stands over it if that is another one). Several people may speak at once; a name that
        only stands over lines (“摊主”) belongs to the person it was given to before."""
        if isinstance(value, list):
            found = list(dict.fromkeys(p for v in value for p in self._says(doc, v)[0]))
            if len(found) > 1 and NARRATOR in found:
                raise AgentError('旁白不能与人物一起说话。')
            return found or [NARRATOR], None
        try:
            return [self._speaker(doc, value)], None
        except AgentError as error:
            text = str(value).strip()
            parts = [p for p in re.split(r'\s*[、,，&+/]\s*|\s*[和与]\s*', text) if p]
            if len(parts) > 1:
                try:
                    return list(dict.fromkeys(self._speaker(doc, p) for p in parts)), None
                except AgentError:
                    pass
            over = {tuple(ids(r.get('roleIds'))) for k in doc['_own'].get('talks', ()) for r in [doc['talks'].get(k) or {}] if (r.get('roleName') or '').strip() == text} - {(NARRATOR,), ()}
            if len(over) == 1:
                return list(next(iter(over))), text
            raise AgentError(error.message + (f'“{text}”在本模组中是{SEVERAL(self._person_name(doc, p[0]) for p in over)}的显示名称，请写明人物。' if over else f'只想显示“{text}”这个名称时，speaker 写一位人物，displayName 写“{text}”。')) from None

    def _people(self, doc, value, speaker):
        if value is True:
            return [speaker] if speaker >= 0 else []
        return [self._speaker(doc, v) for v in (value if isinstance(value, list) else [value]) if v not in (None, False, '', '无', 'none')]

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
        """A place by number or name; “教学楼” is enough when only one place is called something with it."""
        if value in NOTHING or value == '0':
            return 0
        names = [str(r.get('name') or '') for r in self._rows(pid, 'MapCfg').values()] if isinstance(value, str) and not is_number(value) else []
        part = {n for n in names if value.strip() and value.strip() in n} if value not in names else ()
        try:
            return self._named(pid, 'MapCfg', next(iter(part)) if len(part) == 1 else value, '地点')
        except AgentError:
            import asset_labels
            seen = [f'“{called}” {k}' for k, r in self._rows(pid, 'BgCfg').items() for called in [str(asset_labels.asset_name(r, 'background') or '')] if names and value.strip() in called][:4]
            if names and not part:
                raise AgentError((f'“{value}”是背景，不是地图上的地点，画面用台词的 background 换：{SEVERAL(seen)}' if seen else f'地图上没有“{value}”。剧情的画面用台词的 background 换') + f'。事件在地图上的地点可写：{SEVERAL(dict.fromkeys(n for n in names if n))}；不限地点时不写 place。') from None
            raise

    def _event_id(self, doc, value, label='事件'):
        """An event of the mod or of the original by number or title."""
        self._readable(doc, 'events')
        text, native = str(value).strip(), self.store.catalog_rows('EvtCfg')
        if is_number(value) and (str(int(value)) in doc['events'] or str(int(value)) in native):
            return int(value)
        for text in dict.fromkeys((text, re.sub('^[《“"「]|[》”"」]$', '', text), re.sub(r'^[《“"「]?(.*?)[》”"」]?\s*[（(]\d{5,}.*$', r'\1', text))):  # 《标题》, or “标题”（编号） as the tools write it
            for rows in (doc['events'], native):
                hits = [k for k, r in rows.items() if isinstance(r, dict) and (r.get('title') or '') == text]
                if len(hits) == 1:
                    return int(hits[0])
                if hits:
                    from studio_logic import kind_text, span_text
                    raise AgentError(f'名为“{text}”的事件有 {len(hits)} 个，请用编号：' + '；'.join(f'{k}（{kind_text(rows[k])}{"，" + span_text(rows[k].get("condition")) if span_text(rows[k].get("condition")) else ""}）' for k in hits[:8]) + '。')
                chapter = self._chapter(doc, text) if rows is doc['events'] else None
                if chapter:
                    return chapter
        waiting = self._chapter(doc, str(value).strip(), True)
        if waiting:
            raise AgentError(waiting)
        raise Unknown(f'找不到{label}“{value}”。' + (near(text, (r.get('title') for r in doc['events'].values()), 4) or '可用 find 查找。'))

    def _chapter(self, doc, text, waiting=False):
        """The event a chapter of an outline has become, by the key or the title it has there; `waiting`: a word about one that is not written yet."""
        import studio_outline
        pid = (doc.get('project') or {}).get('id')
        return (studio_outline.waiting if waiting else studio_outline.number)(studio_outline.rows(self, pid), doc, text) if pid else None

    def _event_row(self, doc, ident):
        row = doc['events'].get(str(ident))
        if not row:
            raise AgentError(f'事件 {ident} 是原版事件，模组中没有它的副本。请先用 adopt_original 放进模组。' if str(ident) in self.store.catalog_rows('EvtCfg') else f'找不到事件 {ident}。可用 find 查找。')
        return row

    def _line(self, doc, value):
        self._readable(doc, 'talks')
        ident = number(value, '对话编号')
        if str(ident) not in doc['talks']:
            asker = next((k for k, r in doc['talks'].items() if ident in choices(r)), None)
            if asker:
                raise AgentError(f'{ident} 是对话 {asker} 之后的选项“{(doc["options"].get(str(ident)) or {}).get("content") or ""}”，不是对话。修改或删去选项用 set_options，talk_id={asker}；写在选项之后的对话用 add_lines。')
            native = self.store.original_dialogue.available() and str(ident) in self.store.original_dialogue.rows('TalkCfg', [str(ident)])
            raise AgentError(f'对话 {ident} 属于原版，模组中没有它的副本。请先用 adopt_original 把所属事件（多为 {ident // 1000}）放进模组。' if native else f'找不到对话 {ident}。编号可能已经变化，请用 get_event 重新读取。')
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
            name = lambda n: own.get(n) or (FACES[n] if n < len(FACES) else MORE_FACES.get(n, f'表情 {n}'))
            drawn = self._drawn(person) if any(row.get(k) for k in ('l2d', 'l2d2')) or str(person) in self.store.catalog_rows('PersonCfg') else set()
            import craft
            known = {n for k, p in craft.data()['faces']['people'].items() if int(re.match(r'\d+', k)[0]) == person for f in p['pictures'] for n in (f['number'], *f.get('same', ()))} if drawn is None else drawn
            cache[person] = ({n: name(n) for n in sorted({0, *own, *(range(len(FACES)) if drawn is None else ()), *known})}, drawn is not None)
        return cache[person]

    def _alike(self, doc, person, value):
        """The face with which the original shows this feeling of this person, for one who has no picture under that name; None if the word is
        no feeling. A whole chapter is not turned away over one face: the answer says what has been taken instead."""
        import craft
        has, certain = self._faces(doc, person)
        word, term = str(value or '').strip(), doc.get('_term') or ''
        there_then = craft.same_face(person, term) if term and person > 0 else {}  # a child has fewer faces than the same person at fifteen
        felt = craft.feeling(word) or craft.MEANS.get(FACES.index(word) if word in FACES else next((n for n, v in MORE_FACES.items() if v == word), None))
        mine = next((n for n, name in has.items() if name == word), None)
        if not felt or mine is not None and (not there_then or not mine or mine in there_then) or word in (*FACES, *MORE_FACES.values()) and not certain and not there_then:
            return None
        there = craft.express(person, felt, term)
        if there not in has:
            there = next((n for n, name in has.items() if n and (craft.feeling(name) or craft.MEANS.get(n)) == felt), 0)
        doc.setdefault('_alike', {}).setdefault((person, word, there), []).append(1)
        return there

    def _expression(self, doc, person, value, alike=False):
        there = self._alike(doc, person, value) if alike and not is_number(value) else None
        if there is not None:
            return there
        has, certain = self._faces(doc, person)
        if is_number(value):
            found = number(value, '表情编号', 0, 99)
        else:
            text = str(value or '').strip()
            found = next((n for n, name in sorted(has.items()) if name == text), None)
            if found is None and text in (*FACES, *MORE_FACES.values()):
                found = FACES.index(text) if text in FACES else next(n for n, v in MORE_FACES.items() if v == text)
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
        if found:  # numbers alone say nothing about the pictures behind them
            later = lambda r: asset_labels.asset_name(rows[str(r['gaozhongUrl'])], 'background') if str(r.get('gaozhongUrl') or '') in rows else ''
            told = [f'{k}（{asset_labels.asset_name(rows[k], "background")}，{str(rows[k].get("url") or "").rsplit("/", 1)[-1]}' + (f'；中学存档中显示为“{later(rows[k])}”' if later(rows[k]) else '') + '）' for k in found[:8]]
            raise AgentError(f'背景“{value}”匹配多个，请用编号：{SEVERAL(told)}。')
        raise AgentError(f'找不到背景“{value}”。' + near(text, (asset_labels.asset_name(r, 'background') for r in rows.values()), 5) + '可用 list_assets(kind="backgrounds") 查看。')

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
        if isinstance(given, list) and given and is_number(given[0]):  # the numbers as the game keeps them
            code, more = int(given[0]), given[1:]
            if code not in SHOW:
                raise AgentError(f'没有屏幕效果 {code}。screen 可写：{SEVERAL([*SCREEN, CALL])}。')
            given = {'effect': CALL, 'value': more} if code == 4007 else {'effect': '睁眼' if code == 4011 and more[:1] == [0] else SHOW[code], **({'value': more[0]} if more and code != 4001 else {})}
            if code in (4015, 4017, 4019):
                return [code, self._cg(doc, more[0])[1]] if code != 4017 and more else [4017]
            if code == 4016:
                return [code, *more]
        given = given if isinstance(given, dict) else {'effect': given}
        said = str(given.get('effect') or (CALL if given.get('who') else '')).strip()
        said = MEANT.get(said, said)
        if said == CALL:
            value = given.get('value') if isinstance(given.get('value'), list) else [given['value']] if given.get('value') not in NOTHING else []
            back = next((given[k] for k in ('background', 'bg', 'place') if given.get(k) not in NOTHING), value.pop(0) if len(value) > 1 else None)
            who = given.get('who', given.get('person', value))
            people = [self._speaker(doc, p) for p in (who if isinstance(who, list) else [who]) if p not in NOTHING]
            return [4007, self._background(doc, back) if back not in NOTHING else 0, *[p for p in people if p > 0]]
        base = SCREEN.get(said)
        if not base:
            raise AgentError(f'没有屏幕效果“{given.get("effect")}”。' + near(said, [*SCREEN, *MEANT], 3) + f'screen 可写：{SEVERAL(SCREEN)}，以及 {{"effect": "打电话", "who": 人物, "background": 对方的背景}}。')
        value = given.get('value')
        if value is None:
            if base[0] in (4004, 4018):
                raise AgentError(f'“{said}”需要写明内容，如 {{"effect": "{said}", "value": {"物品" if base[0] == 4004 else "背景"}}}。')
            return list(base)
        return [base[0], self._named(pid, 'ItemCfg', value, '物品') if base[0] == 4004 else self._background(doc, value) if base[0] == 4018 else value]

    def _side(self, pid, name):
        import bench_api
        return bench_api._side(self.store, self.store.project(pid), name, server)

    def _outfit(self, pid, person, value, doc=None):
        """Clothes by name or number: those the author has named, the two every person of the original has (0 at home, 1 at school) and those the original has made for this one."""
        row, slots = ((doc or {}).get('persons') or {}).get(str(person)) or {}, (self._side(pid, 'PersonOutfitCfg').get(str(person)) or {}).get('slots') or {}
        # A figure that is a picture has the outfits there are pictures of, by the number of the expression: person, outfit, face.
        drawn = sorted({0, *(int(k) // 100 % 10 for k in doc.get('faces', {}) if str(k).isdigit() and int(k) // 1000 == int(person))}) if doc and not any(row.get(k) for k in ('l2d', 'l2d2')) else []
        made = {int(k): outfits.NAMES.get(int(k)) or f'服装 {k}' for k, r in self.store.catalog_rows('ClothTypeCfg').items() if int(k) not in (0, 1, 2) and any(outfits.worn(r, row, int(person), g) for g in (0, 1))}
        names = {**{n: {0: '便服', 1: '校服'}.get(n, f'服装 {n}') for n in drawn or (0, 1)}, **made, **{int(k): (v or {}).get('name') or f'服装 {k}' for k, v in slots.items() if str(k).isdigit()}}
        if not int(person):  # the game looks the clothes of the protagonist up in its own list, and nowhere else
            names = {n: name for n, name in names.items() if n in (0, 1) or str(n) in self.store.catalog_rows('ClothTypeCfg')}
        found = int(value) if is_number(value) else next((n for n, name in names.items() if name == str(value).strip()), None)
        if found is None and len(near_ := [n for n, name in names.items() if str(value).strip() and str(value).strip() in name]) == 1:
            found = near_[0]
        if found is None or (drawn or not int(person) and self.store.catalog_rows('ClothTypeCfg')) and found not in names:
            raise AgentError(f'{self._person_name(doc, person) if doc else "该人物"}没有服装“{value}”。已有：{SEVERAL(f"{name}（{n}）" for n, name in sorted(names.items()))}。新服装的立绘用 import_assets 导入。')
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
        from studio_stage import Scene
        path, at, scene = [], line if line in parent else None, Scene()
        while at is not None:
            path.append(at)
            at = parent[at]
        for tid in reversed(path if including else path[1:]):
            scene.step(doc, doc['talks'].get(str(tid), {}))
        return {p: r['side'] for p, r in scene.people.items() if p not in scene.leaving and not r['phone']}, scene.bg

    def _comes_later(self, doc, tid, person):
        """Whether somebody has this person come in further on in the same scene."""
        at, seen = tid, set()
        while at and at not in seen and (at == tid or (doc['talks'].get(str(at)) or {}).get('bg') in (None, 0, -2)):
            seen.add(at)
            if at != tid and any(a[0] == person and a[1] in ENTRY for a in acts(doc['talks'].get(str(at)))):
                return True
            at = next(iter(self._following(doc, at)), None)
        return False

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
                together = [p for p in ids(row.get('roleIds')) if p >= 0]
                if bg == -1 or bg > 0 and bg != background:
                    here = {}
                background = bg if bg > 0 else background
                here.update({a[0]: (a[3] if len(a) > 3 else 1) for a in roles if a[1] in ENTRY})
                missing = [p for p in together if p not in here]
                if speaks and PROTAGONIST not in here and PROTAGONIST not in missing and (here or missing) and not self._comes_later(doc, tid, PROTAGONIST):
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
                waiting += [(t, dict(here), background) for t in self._following(doc, tid) if t != on]  # each way has a stage of its own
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
            roles.append([who, 3000, self._expression(doc, who, spec['expression'], True)])
        for name, value in self._by_name(spec['expressions'], 'expressions', '"高兴"') if spec.get('expressions') else ():
            person = self._speaker(doc, name)
            roles.append([person, 3000, self._expression(doc, person, value, True)])
        for name, value in self._by_name(spec['outfit'], 'outfit', '"校服"') if spec.get('outfit') else ():
            person = self._speaker(doc, name)
            roles.append([person, 3006, self._outfit(pid, person, value, doc)])
        if spec.get('actions'):
            roles += self._raw_actions(doc, spec['actions'], pid)
        import studio_stage
        for gone in studio_stage.leaving(self, doc, spec['exit'], who) if spec.get('exit') else []:
            if gone[0] in present or gone[0] == who or any(a[0] == gone[0] for a in roles):
                roles.append(gone)
        self._stage_row(doc, {'content': ' .', 'roleIds': [who], 'roles': roles}, present, background)
        return roles, bg, background

    def _raw_actions(self, doc, value, pid=None):
        import studio_stage
        return studio_stage.moves(self, doc, pid, value)

    # ── the way through an event ──
    @staticmethod
    def _following(doc, tid):
        """Where a line can lead: on, to its failed side, through its options."""
        row, out = doc['talks'].get(str(tid)) or {}, []
        if not ids(row.get('option')):  # behind a button, the closing one included, the game never looks at the next line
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
        self._readable(doc, 'events', 'talks', 'options')
        row = self._event_row(doc, event)
        starts = [*ids(row.get('talkId')), *[t for o in ids(row.get('options')) for t in ids((doc['options'].get(str(o)) or {}).get('talkId'))]]
        return self._read_in_order(doc, starts)

    def _read_in_order(self, doc, starts):
        return read_in_order(starts, lambda tid: self._following(doc, tid) if str(tid) in doc['talks'] else None)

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

    def _reserved(self, doc, block, specs):
        """The numbers these new lines and their options get: ({id(line): number}, {id(option): number})."""
        flat = self._flat(specs)
        options = [o for s in flat for o in s.get('options') or []]
        return dict(zip(map(id, flat), self._free(doc, 'talks', block, len(flat)))), dict(zip(map(id, options), self._free(doc, 'options', block, len(options)) if options else ()))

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
                hint = {'check': '只在条件成立时出现的句子写 condition；要分成两支时，写入后用 edit_line 的 check、next 与 next_if_failed 设置。', 'gender_only': 'gender 写“男”或“女”。'}.get(wrong[0])
                raise AgentError(f'{where} 第 {n} 句有无法识别的内容“{SEVERAL(wrong)}”。' + (hint or near(wrong[0], LINE_KEYS, 1, .3)) + f'可用：{SEVERAL(sorted(LINE_KEYS))}。')
            if not isinstance(spec.get('text', ''), str):
                raise AgentError(f'{where} 第 {n} 句的 text 应为文字：{spec["text"]!r}。')
            if not spec.get('text', '').strip():
                raise AgentError(f'{where} 第 {n} 句没有文字。没有文字的句子会被游戏跳过，写在上面的选项、CG 与屏幕效果都不会出现，请写在有文字的句子上。')
            if spec.get('cg') not in NOTHING and spec.get('screen') not in NOTHING:
                raise AgentError(f'{where} 第 {n} 句同时写了 cg 与 screen，而一句只能有一个屏幕效果。请把其中一个写在相邻的句子上。')
            if spec.get('paper') not in NOTHING and spec.get('options'):
                raise AgentError(f'{where} 第 {n} 句同时带有纸条与选项。关闭纸条后游戏直接进入下一句，选项不会出现。请把选项写在下一句。')
            if spec.get('options') is not None and not isinstance(spec['options'], list):
                raise AgentError(f'{where} 第 {n} 句的 options 应为数组，例如 [{{"text": "好"}}]。')
            for option in spec.get('options') or []:
                self._check_option(option)
            if isinstance(spec.get('time_limit'), dict):
                import studio_lines
                studio_lines.timed(spec)

    def _check_option(self, option, keys=OPTION_KEYS, there=None):
        if not isinstance(option, dict) or not str(option.get('text') or '').strip():
            raise AgentError('每个选项应为对象，并写明 text（选项文字）。')
        option['text'] = str(option['text'])
        if 'then' in option:  # what an event calls it
            option.setdefault('next_event', option.pop('then'))
        wrong = sorted(set(option) - keys)
        if wrong:
            raise AgentError(f'选项有无法识别的内容“{SEVERAL(wrong)}”。' + ('to、leads 只用于大纲：当场接着播放的事件写 next_event，之后才出现的事件在该事件上写 after_option。' if {'to', 'leads'} & set(wrong) else '') + f'可用：{SEVERAL(sorted(keys))}。')
        if option.get('fail_lines') and not any(option.get(k) or k not in option and (there or {}).get(f) for k, f in (('check', 'check'), ('minigame', 'miniGame'))):
            raise AgentError(f'选项“{option["text"][:12]}”写了 fail_lines，但没有写 check（成功判定）或 minigame（小游戏）。')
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
        import studio_lines
        doc, pid, flat = draft.doc, draft.id, self._flat(specs)
        numbers, marks = draft.kept.pop(block, None) or self._reserved(doc, block, specs)
        order, starts = [numbers[id(s)] for s in flat], {}
        sounds = self._sounds(pid) if any(s.get('sound') or s.get('music') for s in flat) else {}

        over = {}  # {id(lines of a branch): who stands where, and the picture, when it is over}

        def shared(states):
            """Where ways meet, only who stands in the same place on all of them is sure to be there: for the others (their side is None) an entrance is needed, and so is
            an exit that sends them off."""
            first, *rest = states
            return {p: first[0].get(p) if all(p in o[0] and o[0][p] == first[0].get(p) for o in states) else None for o in states for p in o[0]}, first[1] if all(o[1] == first[1] for o in rest) else None

        def chain(items, onward, present, background):
            mine, asked, before = [numbers[id(s)] for s in items], None, None
            for n, (spec, tid) in enumerate(zip(items, mine)):
                after = mine[n + 1] if n + 1 < len(mine) else onward
                terms = [spec.get(k) for k in ('condition', 'gender')] if spec.get('condition') not in (*NOTHING, []) or spec.get('gender') not in NOTHING else None
                if terms != asked:  # some come this way, the others do not
                    if asked:
                        present, background = shared([before, (present, background)])
                    asked, before = terms, (dict(present), background)
                row, (whom, shown), said = server.inert_talk(tid, [after] if after else []), self._says(doc, spec.get('speaker')), f'“{spec.get("text", "")[:12]}”'
                named = str(spec['displayName']) if spec.get('displayName') not in NOTHING else shown
                if named and whom[0] < 0:  # the narrator has no box for a name: whoever carries it speaks
                    whom, named = self._says(doc, named)[0], named
                who = whom[0]
                named = named or studio_lines.usual_name(doc, block, whom, tid)
                row.update(content=spec.get('text', ''), roleIds=whom, roleName=named if named and who >= 0 else None)
                if spec.get('background') in studio_lines.AGAIN:
                    draft.again.append(tid)
                    spec = {**spec, 'background': None}
                row['roles'], bg, background = self._movements(doc, pid, spec, who, present, background)
                if bg:
                    row['bg'] = bg
                studio_lines.dress(self, draft, spec, row, names, said)
                if spec.get('effect'):
                    row['effect'] = self._checked('effect', spec['effect'], names, f'{said}的 effect ')
                if spec.get('cg') not in NOTHING:
                    row['screenEffect'] = self._cg(doc, spec['cg'])
                    draft.opened.append(tid)
                row.update({field: number(spec[key], key, 0, most) for key, field, most in CHOICE_LIMITS if spec.get(key) not in NOTHING})
                if spec.get('screen') not in NOTHING:
                    row['screenEffect'] = self._screen(doc, pid, spec['screen'])
                    draft.rings += [tid] if row['screenEffect'][:1] == [4007] else []
                    draft.opened.append(tid)
                if spec.get('sound') not in (*NOTHING, []):
                    draft.cues()['sfx'][str(tid)] = [{'audioId': self._audio(sounds, v, 'sound'), 'volume': 1} for v in (spec['sound'] if isinstance(spec['sound'], list) else [spec['sound']])]
                if spec.get('music') == RESTORE:  # not a piece: the season's music comes back when the story closes
                    row['audio'] = -1
                elif spec.get('music') not in NOTHING:
                    starts[tid] = self._music(sounds, spec['music'])
                draft.put('talks', tid, row)
                if spec.get('condition') not in (*NOTHING, []) or spec.get('gender') not in NOTHING:
                    draft.gates.append((studio_lines.terms(self, spec, names, said), tid, after))
                if spec.get('options'):
                    row['nextTalk'], back, meets = [], after if spec.get('rejoin', True) else None, []
                    for option in spec['options']:
                        on = back if option.get('rejoin', True) else None
                        ways = studio_lines.ways_of(self, draft, block, option, flat, numbers)  # sides that go on to a line somebody has named
                        onto, parts = {part: next(iter(ways[part]), None) if part in ways else on for part in ('lines', 'fail_lines')}, iter([part for part in ('lines', 'fail_lines') if option.get(part)])
                        row['option'].append(self._option(draft, marks[id(option)], option, on, names, lambda lines, onto=onto, parts=parts: chain(lines, onto[next(parts)], dict(present), background), keys))
                        studio_lines.lead(draft, marks[id(option)], option, ways)
                        draft.remarks += studio_lines.stakes(self, draft, block, marks[id(option)], option, on)
                        self._fold(draft, tid, marks[id(option)], [numbers[id(s)] for part in ('lines', 'fail_lines') for s in option.get(part) or []], onto['lines' if option.get('lines') else 'fail_lines'])
                        meets += [over.get(id(option.get(part)), (present, background)) for part in ('lines', *(('fail_lines',) if option.get('check') or option.get('minigame') else ())) if part not in ways] if on else []
                    present, background = shared(meets) if meets else (present, background)
            over[id(items)] = shared([before, (present, background)]) if asked else (present, background)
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
        if 'minigame' in given:
            import studio_lines
            row['miniGame'] = studio_lines.game(self, draft.id, given['minigame'])
        draft.put('options', ident, row)  # before its lines: a choice inside them must not get the same number
        for part, field in (('lines', 'talkId'), ('fail_lines', 'talkId2')):
            if given.get(part):
                row[field] = [chain(given[part])]
        if row.get('check') and not ids(row.get('talkId2')) and back and not row.get('miniGame'):  # with nothing written for a failure the story would break off
            row['talkId2'] = [back]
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
            if row and str(row.get('content') or '').strip() and not any(row.get(k) for k in ('nextTalk', 'nextTalk2', 'option', 'miniGame', 'check')):  # the game shows no button on a line without words
                draft.row('talks', tid)['option'] = [1]

    @staticmethod
    def _onward(draft, line, target):
        """The line a branch goes on to is written down once more beside the branch: keep both the same."""
        for folder in draft.doc['branchFolders'].values():
            if ids(folder.get('talkIds'))[-1:] == [int(line)] and folder.get('kind') != 'condition':
                folder['continuation'] = {'kind': 'talk', 'talkId': int(target)} if target else {'kind': 'end'}
