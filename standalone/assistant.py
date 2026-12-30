"""The assistant inside the editor: conversations, the tools it may use, what it changed, and taking that back.

An AI tool found by assistant_links runs in a folder of its own and reaches the open mod through /mcp on this very
server. So it works on the same data, locks and caches as the window, and every write shows up there at once.
What one of its tools would take away is asked about before anything is written (assistant_changes), and every row an
answer has written is kept on record, so that it can be put back without touching anything edited since.

Everything lives in the user's own data folder (Assistant/), never inside a mod.
"""
import gzip
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from contextlib import nullcontext
from pathlib import Path

import assistant_changes as changes
import assistant_links as links
import assistant_memory
import user_preferences
import wording
from platform_support import replace_file

WINDOWS = os.name == 'nt'
MODES = ('auto', 'ask', 'read')
WORK = ('story', 'edit')  # how it works: a story is agreed on before it is written, an edit is simply made
IMAGES = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp')
SOUNDS = ('.mp3', '.wav', '.ogg', '.m4a', '.flac', '.aac')
SPOKEN_ONLY = '语音对话'  # the name of a conversation that began with a recording and no words
IDLE = 15 * 60  # a tool nobody talks to is closed after this many seconds; the conversation can be resumed
# Commands that take something away are asked about every single time.
REMOVES = re.compile(r'(?:^|[\s;&|(\'"`/\\])(?:rm|rmdir|rd|unlink|shred|srm|del|erase|trash|Remove-Item|ri)\b|\bgit\b.*\b(?:clean|reset|checkout|restore|rm)\b|-delete\b|rmtree|os\.remove|\.unlink\(|\btruncate\b|删除', re.I)


def _now():
    return round(time.time(), 3)


def _write(path, data):
    """Replace a file in one step, so that a crash never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex[:8])
    try:
        temporary.write_bytes(data)
        replace_file(temporary, path)  # with patience: on Windows a virus scanner or whoever reads the file holds it for a moment
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def _load(path, default):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, type(default)) else default
    except (OSError, ValueError):
        return default


class Secrets:
    """API keys: readable by this user only. They are never sent to the window, to logs or to an AI tool."""

    def __init__(self, path):
        self.path = path

    def _protect(self, data, undo=False):
        if not WINDOWS:
            return data
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_char))]
        given, out = Blob(len(data), ctypes.create_string_buffer(data, len(data))), Blob()
        call = ctypes.windll.crypt32.CryptUnprotectData if undo else ctypes.windll.crypt32.CryptProtectData
        if not call(ctypes.byref(given), None, None, None, None, 0, ctypes.byref(out)):
            raise OSError('无法读取已保存的密钥')
        try:
            return ctypes.string_at(out.data, out.size)
        finally:
            ctypes.windll.kernel32.LocalFree(out.data)

    def all(self):
        try:
            return self._read(self.path.read_bytes()) or {}
        except OSError:
            return {}

    def _read(self, raw):
        """The keys in the file, or None when they cannot be made out: a damaged file, or one of another user of this computer."""
        try:
            value = json.loads(self._protect(raw, undo=True).decode('utf-8'))
            return value if isinstance(value, dict) else None
        except (OSError, ValueError):
            return None

    def get(self, name):
        return self.all().get(name) or ''

    def set(self, name, key):
        raw = self.path.read_bytes() if self.path.exists() else None  # a file that does not open is not replaced: the error says why
        value = {} if raw is None else self._read(raw)
        if value is None:
            value = {}
            user_preferences.copy_aside(self.path, raw)
        if key:
            value[name] = key
        else:
            value.pop(name, None)
        _write(self.path, self._protect(json.dumps(value).encode('utf-8')))
        if not WINDOWS:
            self.path.chmod(0o600)


class Session:
    def __init__(self, root, data):
        self.path, self.data, self.lock = root / 'sessions' / (data['id'] + '.json'), data, threading.RLock()
        self.work = root / 'work' / data['id']
        self.token = secrets.token_urlsafe(32)
        self.driver, self.thread, self.asks, self.ledger, self.allowed, self.used, self.pending = None, None, {}, None, False, time.monotonic(), []
        self.stopping, self.deleted, self.granted, self.saved = False, False, set(), 0
        self.held = {}  # tool -> what it turned back last, so that a few words can be changed instead of writing everything again
        self.shown = {}  # line -> the words the assistant has read, to notice what the author changed since
        self.wrote = []  # events the answer that is running has written, for a look at what they lack before it ends
        self.run = None  # the chapters that are being written by an outline (assistant_writer): what the tools do for it belongs into its card
        self.stale = False  # another effort was chosen while an answer was running: the tool is started again before the next one
        self.directed = {}  # the last event somebody has gone over by its pictures in this conversation (assistant_tools.direct_event), and what came of it

    @property
    def id(self):
        return self.data['id']

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def save(self):
        with self.lock:
            self.saved = time.monotonic()
            if not self.deleted:
                _write(self.path, json.dumps(self.data, ensure_ascii=False).encode('utf-8', 'replace'))

    def brief(self):
        d = self.data
        return {k: d.get(k) for k in ('id', 'title', 'project', 'projectName', 'link', 'model', 'effort', 'mode', 'work', 'created', 'updated')} | {'running': self.running, 'writes': bool(self.run), 'count': sum(1 for i in d['items'] if i['k'] == 'user')}


class Assistant:
    def __init__(self, server, api):
        from storage_paths import user_data_root
        self.server, self.api = server, api
        self.root = user_data_root() / 'Assistant'
        self.secrets, self.memory = Secrets(self.root / 'keys.json'), assistant_memory.Memory(self)
        self.lock, self.settings_lock = threading.RLock(), threading.RLock()
        self.sessions, self.tokens = {}, {}
        self.events, self.number, self.signal = deque(maxlen=6000), 0, threading.Condition()
        self.found, self.probing, self.quotas, self._comfy, self._voice, self._polish = None, None, {}, None, None, None
        threading.Thread(target=self._sweep, daemon=True).start()

    # ── settings ──
    def settings(self):
        return self._filled(user_preferences.read(self.root / 'settings.json'))

    @staticmethod
    def _filled(value):
        return {'mode': 'auto', 'work': 'story', 'custom': [], 'media': {}, 'look': True, **(value or {})}  # look: whether every chapter the editor writes is gone over by its pictures

    def configure(self, change):
        with self.settings_lock:
            value = self._filled(user_preferences.latest(self.root / 'settings.json', self.api, '助手设置'))
            for key in ('mode', 'work', 'last', 'hidden', 'media', 'follow', 'voice', 'look'):
                if key in change:
                    value[key] = change[key]
            if isinstance(change.get('connection'), dict):
                value['custom'] = self._connection(value['custom'], change['connection'])
                self.found = None
            if change.get('forget'):
                value['custom'] = [c for c in value['custom'] if c['id'] != change['forget']]
                self.secrets.set(change['forget'], '')
                self.found = None
            for name, key in (change.get('keys') or {}).items():
                if re.fullmatch(r'[a-z0-9:_-]{2,60}', name):
                    self.secrets.set(name, str(key or '').strip())
            _write(self.root / 'settings.json', json.dumps(value, ensure_ascii=False, indent=1).encode('utf-8'))
        return self.overview(change.get('project'))

    def _connection(self, custom, given):
        kind, name = given.get('kind'), str(given.get('name') or '').strip()[:40]
        if kind not in ('acp', 'api', 'codex', 'claude') or not name:
            raise self.api.ApiError('请填写名称并选择连接方式。')
        ident = given.get('id') or 'own-' + uuid.uuid4().hex[:8]
        row = {'id': ident, 'name': name, 'kind': kind}
        if kind == 'api':
            url = str(given.get('url') or '').strip().rstrip('/')
            if not re.match(r'https?://', url):
                raise self.api.ApiError('接口地址须以 http:// 或 https:// 开头。')
            row |= {'url': re.sub(r'/(chat/completions|models)$', '', url), 'models': [str(m).strip() for m in given.get('models') or [] if str(m).strip()][:60]}
            if given.get('key'):
                self.secrets.set(ident, str(given['key']).strip())
        else:
            import shlex
            text = str(given.get('command') or '').strip()
            command = shlex.split(text, posix=not WINDOWS)
            command = [c.strip('"') for c in command]
            if not command:
                raise self.api.ApiError('请填写启动命令。')
            path = links.which(command[0])
            if not path:
                raise self.api.ApiError(f'未找到程序：{command[0]}')
            row |= {'command': [path, *command[1:]], 'text': text}
        return [c for c in custom if c['id'] != ident] + [row]

    # ── connections ──
    def connections(self, refresh=False):
        """Everything that can be talked to. Models are looked up in the background and kept for a day."""
        with self.lock:
            if refresh:
                links.search_path(True)
                self.found = None
            if self.found is None:
                known = {} if refresh else _load(self.root / 'models.json', {})
                self.found = []
                for link in [*links.installed(), *self.settings()['custom']]:
                    if link['kind'] == 'api':
                        link = {**link, 'command': [link['url']]}
                    old = known.get(link['id']) or {}
                    fresh = old.get('v') == 2 and old.get('command') == link['command'] and _now() - (old.get('time') or 0) < 86400 and old.get('status') == 'ready'
                    self.found.append({**link, **({k: old[k] for k in ('models', 'version')} | {'status': 'ready'} if fresh else {'status': 'wait', 'models': old.get('models') or []})})
            waiting = [x for x in self.found if x['status'] == 'wait']
            if waiting and not (self.probing and self.probing.is_alive()):
                self.probing = threading.Thread(target=self._probe, args=(waiting,), daemon=True)
                self.probing.start()
            return self.found

    def _probe(self, waiting):
        folder, before = self.root / 'work' / 'probe', _load(self.root / 'models.json', {})

        def one(link):
            try:
                folder.mkdir(parents=True, exist_ok=True)
                got = links.probe(self._keyed(link), folder)
            except Exception as error:  # a full disk above all: whoever waits for this has to be told
                wording.keep(error, 'AI 助手：连接 ' + link['name'])
                got = {'status': 'failed', 'models': [], 'message': f'无法启动：{wording.why(error)}。'}
            if link['kind'] == 'api' and link.get('models') and all(isinstance(m, str) for m in link['models']):
                got = {'status': 'ready', 'models': [{'id': m, 'name': m, 'images': True, 'efforts': []} for m in link['models']]}
            said = got.get('message', '')
            told, mark = _plainly(said, '工具未能启动或没有正确响应。详细内容已写入错误日志。'), uuid.uuid5(uuid.NAMESPACE_OID, said).hex  # only a mark of it is kept there: some services repeat the key
            if told != said and mark != (before.get(link['id']) or {}).get('said'):  # a tool that stays broken is reported once, not at every start
                wording.keep(said, 'AI 助手：连接 ' + link['name'])
            link.update(status=got['status'], models=got['models'] or link.get('models') or [], message=told, said=mark, version=got.get('version', ''))
            self.publish({'t': 'links'})
        for start in range(0, len(waiting), 3):  # a slow computer should not start eight tools at once
            batch = [threading.Thread(target=one, args=(x,), daemon=True) for x in waiting[start:start + 3]]
            for thread in batch:
                thread.start()
            for thread in batch:
                thread.join()
        with self.lock:
            known = _load(self.root / 'models.json', {})
            for link in waiting:
                known[link['id']] = {'v': 2, 'command': link['command'], 'time': _now(), 'status': link['status'], 'models': link['models'], 'version': link.get('version', ''), 'said': link.get('said', '')}
            try:
                _write(self.root / 'models.json', json.dumps(known, ensure_ascii=False).encode('utf-8'))
            except OSError as error:  # they are looked up again at the next start
                wording.keep(error, 'AI 助手：保存模型列表')

    def _keyed(self, link):
        return {**link, 'key': self.secrets.get(link['id'])} if link['kind'] == 'api' else link

    def link(self, ident):
        found = next((x for x in self.connections() if x['id'] == ident), None)
        if not found:
            raise self.api.ApiError('所选的 AI 工具已不可用，请重新选择。', 404)
        return found

    def quota(self, ident, fresh=False):
        """What is left of the author's allowance with one tool, asked at most once a minute."""
        old = self.quotas.get(ident)
        if old and _now() - old[0] < (5 if fresh else 60):
            return {'link': ident, 'rows': old[1]}
        folder = self.root / 'work' / 'probe'
        folder.mkdir(parents=True, exist_ok=True)
        try:
            rows = links.quota(self._keyed(self.link(ident)), folder)
        except links.LinkError:
            rows = old[1] if old else []
        self.quotas[ident] = (_now(), rows)
        return {'link': ident, 'rows': rows}

    def login(self, ident):
        """Signing in happens in the tool itself; open it in a terminal window."""
        link = self.link(ident)
        command = link['command']
        run = {'codex': [command[0], 'login'], 'claude': [command[0], 'auth', 'login'], 'antigravity': [command[0], 'login'], 'opencode': [command[0], 'auth', 'login'], 'dsh': None}.get(ident, [command[0]])
        if run is None:
            app = next((p for p in Path(command[0]).parents if p.suffix == '.app'), None)
            subprocess.Popen(['open', str(app)] if app else ['cmd', '/c', 'start', '', str(Path(command[0]).parents[2])])
        elif WINDOWS:
            subprocess.Popen(['cmd', '/c', 'start', '拾光工坊', 'cmd', '/k', subprocess.list2cmdline(run)], env=links.environment())
        else:
            import shlex
            script = self.root / 'work' / 'login.command'
            _write(script, ('#!/bin/zsh -l\nclear\n' + shlex.join(run) + '\n').encode('utf-8'))
            script.chmod(0o700)
            subprocess.Popen(['open', str(script)])
        return {'ok': True}

    def overview(self, project=None, refresh=False):
        found = self.connections(refresh)
        sessions = [_brief(d) for d in self._stored()]
        sessions = sorted((self.sessions[s['id']].brief() if s['id'] in self.sessions else s for s in sessions), key=lambda s: -(s.get('updated') or 0))
        own = [s for s in sessions if not project or s.get('project') in (None, project)]  # those of other mods are listed after them, never left out in silence
        settings, keys = self.settings(), self.secrets.all()
        return {'links': [{k: x.get(k) for k in ('id', 'name', 'kind', 'status', 'models', 'message', 'version', 'auto', 'url', 'text')} | {'where': ' '.join(map(str, x['command']))[:200], 'keyed': x['id'] in keys} for x in found],
                'sessions': own[:80] + [s for s in sessions if project and s.get('project') not in (None, project)][:80], 'settings': settings, 'keys': sorted(keys), 'seq': self.number}

    # ── conversations ──
    def _stored(self):
        folder, out = self.root / 'sessions', []
        with self.lock:
            cache = getattr(self, '_store_cache', {})
            fresh = {}
            for path in folder.glob('*.json') if folder.is_dir() else ():
                try:
                    stamp = path.stat().st_mtime_ns
                except OSError:
                    continue
                hit = cache.get(path.name)
                data = hit[1] if hit and hit[0] == stamp else None
                if data is None:
                    full = _load(path, {})
                    if not full.get('id'):
                        continue
                    data = {k: v for k, v in full.items() if k not in ('items', 'history')} | {'count': sum(1 for i in full.get('items') or [] if i.get('k') == 'user')}
                fresh[path.name] = (stamp, data)
                out.append(data)
            self._store_cache = fresh
        return out

    def session(self, ident):
        with self.lock:
            if ident not in self.sessions:
                data = _load(self.root / 'sessions' / (ident + '.json'), {}) if re.fullmatch(r'[a-f0-9]{32}', str(ident)) else {}
                if not data:
                    raise self.api.ApiError('该对话已删除。', 404)
                for item in data['items']:  # the editor was closed in the middle of an answer
                    if item['k'] == 'tool' and item.get('status') == 'run':
                        item['status'] = 'bad'
                    if item['k'] == 'ask' and 'answer' not in item:
                        item['answer'] = ''
                    if item['k'] == 'write' and item['state'] == 'run':
                        import assistant_writer
                        assistant_writer.rest(item)
                data.pop('write', None)  # an order nobody has begun with is given again, or not at all
                self._recover(self._keep(Session(self.root, data)))
            return self.sessions[ident]

    def _recover(self, s):
        """What an answer had written when the editor was closed in the middle of it: it can be taken back like any other."""
        known = {i['turn'] for i in s.data['items'] if i['k'] == 'changes'} | {r['open'] for i in s.data['items'] if i['k'] == 'write' for r in i['rows'] if r.get('open')}  # half a chapter: the run sees to it
        runs = {r['turn']: i['id'] for i in s.data['items'] if i['k'] == 'write' for r in i['rows'] if r.get('turn')}
        for path in (self.root / 'undo' / s.id).glob('*.json.gz'):
            turn = path.name.split('.')[0]
            if turn not in known:
                try:
                    saved = json.loads(gzip.decompress(path.read_bytes()))
                    files = changes.known(self.place(s, saved), saved, self.api)
                    self._record(s, turn, files)
                    s.data['items'] += [{**self._summary(s, turn, files), **({'of': runs[turn]} if turn in runs else {})}] if files else []
                except (OSError, ValueError, EOFError, KeyError, self.api.ApiError):  # damaged, or the mod is not there at the moment
                    continue

    def _keep(self, session):
        self.sessions[session.id], self.tokens[session.token] = session, session.id
        return session

    def create(self, given):
        project = self.server.store.project(given['project']) if given.get('project') else None
        data = {'id': uuid.uuid4().hex, 'title': '', 'project': project.id if project else None, 'projectName': project.name if project else '', 'link': given.get('link'), 'model': given.get('model'), 'effort': given.get('effort'),
                'mode': given.get('mode') if given.get('mode') in MODES else self.settings()['mode'], 'work': given.get('work') if given.get('work') in WORK else self.settings()['work'], 'native': None, 'items': [], 'created': _now(), 'updated': _now()}
        with self.lock:
            return self._keep(Session(self.root, data))

    def _follow(self, s, ident):
        """A mod whose folder was renamed or moved has another number. Its conversations go on with the mod of that name."""
        store = self.server.store
        if ident and s.data['project'] and ident != s.data['project']:
            try:
                store.project(s.data['project'])
            except self.api.ApiError:
                project = store.project(ident)
                if project.name == s.data.get('projectName'):
                    s.data['project'] = project.id
                    s.save()
                    self.memory.follow(project)

    def place(self, s, saved, **how):
        """The mod the record of an answer belongs to. Where its folder has got another name, the conversation has followed it already."""
        try:
            return self.server.store.project(saved['project'], **how)
        except self.api.ApiError:
            if s.data['project'] in (None, saved['project']):
                raise
            return self.server.store.project(s.data['project'], **how)

    def manage(self, given):
        action = given.get('action')
        if action == 'open':
            s = self.session(given.get('id'))
            self._follow(s, given.get('project'))
            self.memory.mark(s)
            with s.lock:
                return {**s.brief(), 'items': s.data['items'], 'seq': self.number}
        if action == 'rename':
            s = self.session(given.get('id'))
            s.data['title'] = str(given.get('title') or '').strip()[:60]
            s.save()
        elif action == 'delete':
            s = self.session(given.get('id'))
            s.deleted = True  # the answer that is still running may not write it to disk again
            self.stop(s.id)
            self._close(s)
            with self.lock:
                self.sessions.pop(s.id, None)
                self.tokens.pop(s.token, None)
            s.path.unlink(missing_ok=True)
            shutil.rmtree(s.work, ignore_errors=True)
            shutil.rmtree(self.root / 'undo' / s.id, ignore_errors=True)
        elif action == 'change':  # model, effort or mode of an existing conversation
            s = self.session(given.get('id'))
            if s.running and ('link' in given or 'model' in given):
                raise self.api.ApiError('请等待当前回复结束后再切换模型。')
            before = (s.data['link'], s.data['model'], s.data['effort'])
            for key in ('link', 'model', 'effort', 'mode', 'work'):
                if key in given and given[key] in {'mode': MODES, 'work': WORK}.get(key, (given[key],)):
                    s.data[key] = given[key]
            if before[0] != s.data['link']:
                s.data['native'] = None  # another tool knows nothing of this conversation: it gets a summary, and the guides again
                s.data['handover'], s.data['sent'], s.data['history'] = True, {}, []
                self._forget(s)
            if before != (s.data['link'], s.data['model'], s.data['effort']):
                if s.running:
                    s.stale = True  # closing it now would end the answer in the middle
                else:
                    self._close(s)
            s.save()
        elif action in ('write', 'write-on', 'write-again'):
            return self.write(given)
        return self.overview(given.get('project'))

    @staticmethod
    def _forget(s):
        """What the last tool had been told of the mod: the next one has to hear it again."""
        for key in ('way', 'outlined', 'outlines', 'memory'):
            s.data.pop(key, None)

    def _close(self, session):
        driver, session.driver = session.driver, None
        if driver:
            driver.close()

    def _sweep(self):
        links.leftovers(self.root / 'work')
        while True:
            time.sleep(60)
            with self.lock:
                for s in self.sessions.values():
                    if s.driver and not s.running and time.monotonic() - s.used > IDLE:
                        self._close(s)

    def comfy(self):
        """The author's ComfyUI, found or started the first time a picture needs cutting out."""
        if self._comfy is None:
            import comfy
            self._comfy = comfy.Comfy(self.root / 'comfy')
        return self._comfy

    def voice(self):
        if self._voice is None:
            import assistant_voice
            self._voice = assistant_voice.Voice(self)
        return self._voice

    def polish(self):
        """Going over the author's own lines, for those who do not want anything written for them."""
        with self.lock:  # two requests at once would each get one of their own, and neither would find the other's work
            if self._polish is None:
                import assistant_polish
                self._polish = assistant_polish.Polish(self)
            return self._polish

    def shutdown(self):
        if self._comfy:
            self._comfy.stop()
        if self._polish:
            self._polish.close()
        if self._voice:
            self._voice.close()
        with self.lock:
            for s in self.sessions.values():
                self._close(s)

    # ── events for the window ──
    def publish(self, event):
        if 'item' in event:  # as it is now: text keeps growing before the window has read this
            event = {**event, 'item': dict(event['item'])}
        with self.signal:
            self.number += 1
            self.events.append((self.number, event))
            self.signal.notify_all()

    def stream(self, after, write):
        """Newline-delimited events until the window goes away. Text that came in quickly is sent as one piece.
        The Mac's web view keeps the last piece to itself until another one follows, so a beat comes right after it."""
        pushed = True
        while True:
            with self.signal:
                if self.number == after:
                    self.signal.wait(12 if pushed else .1)
                batch = [(n, e) for n, e in self.events if n > after]
                lost = bool(self.events) and self.events[0][0] > after + 1 or after > self.number  # the editor was started again meanwhile
            if lost:
                write({'t': 'lost', 'n': self.number})
                after = self.number
                continue
            if not batch:
                write({'t': 'beat', 'n': after})
                pushed = True
                continue
            out = []
            for number, event in batch:
                last = out[-1] if out else None
                if last and event.get('add') and last.get('add') and last.get('s') == event['s'] and last.get('i') == event['i']:
                    last['add'] += event['add']
                    last['n'] = number
                else:
                    out.append({**event, 'n': number})
            for event in out:
                write(event)
            after, pushed = batch[-1][0], False
            time.sleep(0.05)

    # ── one answer ──
    def send(self, given):
        s = self.session(given['id']) if given.get('id') else self.create(given)
        if s.data['project']:
            self.server.store.project(s.data['project'])  # a conversation whose mod is gone can be read, not continued
        text = str(given.get('text') or '').strip()
        waiting = [self._waiting(f) for f in given.get('files') or []]
        if not text and not waiting:
            raise self.api.ApiError('请输入内容。')
        with s.lock:
            if s.running:
                raise self.api.ApiError('正在回复，请等待结束或先停止。', 409, 'busy')
            if given.get('again') and self._cut_short(s):
                return self.write({**given, 'action': 'write-on'})
            s.data.pop('write', None)  # of a message that was refused halfway
            if given.get('mode') in MODES:
                s.data['mode'] = given['mode']
            if given.get('work') in WORK:
                s.data['work'] = given['work']
            self._order(s, lambda writer: writer.begin(self, s, given['outline'], given.get('keys'), given.get('wish') or '') if given.get('outline') else not waiting and (writer.order(self, s, text) or writer.remind(self, s, text)))
            files = [self._attachment(s, *f) for f in waiting]  # only now: a message that is refused keeps its files
            if given.get('again'):  # the same message once more, after an error: with what was attached to it
                files += next((i.get('files') or [] for i in reversed(s.data['items']) if i['k'] == 'user'), [])
            if not s.data['title']:  # what the author has added to one of the ready-made sentences says more than the sentence
                s.data['title'] = re.sub(r'\s+', ' ', re.sub(r'^根据下面的想法[^：]*：\s*(?=\S)', '', text) or (SPOKEN_ONLY if given.get('spoken') else files[0]['name']))[:32]
            item = {'k': 'user', 'text': text, 'files': files, 'context': given.get('context') or {}, 'time': _now(), **({'spoken': True} if given.get('spoken') else {})}
            review = self.memory.heard(s)
            if review:
                item['review'] = review
            self._put(s, item)
            self._start(s, item)
        self.configure_last(s)
        return s.brief()

    def _start(self, s, item=None):
        s.data['updated'], s.used, s.allowed, s.stopping = _now(), time.monotonic(), False, False
        s.thread = threading.Thread(target=self._answer, args=(s, item), daemon=True)
        try:
            s.save()
        except OSError:
            s.thread = None
            s.data.pop('write', None)
            raise
        self.publish({'t': 'state', 's': s.id, 'running': True})
        s.thread.start()

    # ── chapters of an outline: assistant_writer ──
    def _order(self, s, give):
        """An order to write chapters is put down and carried out as soon as the answer is over. One that cannot be carried out is refused in words."""
        import assistant_writer
        from studio_agent import AgentError
        s.data.pop('write', None)
        try:
            return give(assistant_writer)
        except AgentError as error:
            raise self.api.ApiError(error.message, 409, 'refused') from None

    @staticmethod
    def _cut_short(s):
        """Whether what went wrong last was a run: trying again then means to go on with it."""
        since = next((s.data['items'][n:] for n in range(len(s.data['items']) - 1, -1, -1) if s.data['items'][n]['k'] in ('user', 'write')), [{'k': ''}])
        return since[0]['k'] == 'write' and since[0]['state'] == 'stop' and since[-1]['k'] == 'error'

    def write(self, given):
        """The window's own buttons: begin to write by an outline, go on with a run, write one of its chapters again."""
        if given['action'] == 'write':
            import assistant_writer
            return self.send({**given, 'text': assistant_writer.sentence(self, given)})
        s = self.session(given.get('id'))
        self.server.store.project(s.data['project'])
        with s.lock:
            if s.running:
                raise self.api.ApiError('正在回复，请等待结束或先停止。', 409, 'busy')
            for key, known in (('mode', MODES), ('work', WORK)):
                s.data[key] = given[key] if given.get(key) in known else s.data[key]
            self._order(s, lambda writer: writer.again(self, s, given.get('run'), given.get('key'), given.get('wish') or '') if given['action'] == 'write-again' else writer.onward(self, s, given.get('run')))
            self._start(s)
        return s.brief()

    def _write(self, s):
        """The answer is over and chapters have been ordered. What it has changed itself is a record of its own, and the conversation is put away: the
        next message takes it up again. Returns what went wrong with the service; the run says everything else in its card."""
        import assistant_writer
        try:
            if s.driver and hasattr(s.driver, 'messages'):
                s.data['history'] = s.driver.messages
            self._settle(s)
            self._close(s)
            assistant_writer.run(self, s)
        except links.LinkError as error:
            return self.said(str(error))
        except self.api.ApiError as error:
            return error.message
        except Exception as error:
            self.server.error_logs.write(error, operation='AI 助手：按大纲编写')
            return '编写未能完成，请重试。'
        finally:
            s.driver = s.run = None  # whatever wrote or read last is no part of the conversation
        return ''

    def configure_last(self, s):
        with self.settings_lock:
            try:
                value = self._filled(user_preferences.latest(self.root / 'settings.json', self.api, '助手设置'))
            except self.api.ApiError:
                return  # what was chosen last is not worth stopping an answer for
            last = {'link': s.data['link'], 'model': s.data['model'], 'effort': s.data['effort']}
            if value.get('last') != last:
                value['last'] = last
                _write(self.root / 'settings.json', json.dumps(value, ensure_ascii=False, indent=1).encode('utf-8'))

    def _waiting(self, given):
        """An uploaded file waits in the inbox until its message is sent."""
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', str(given.get('name') or 'file'))[-120:]
        source = self.root / 'inbox' / str(given.get('id') or '')
        if not re.fullmatch(r'[a-f0-9]{32}', str(given.get('id') or '')) or not source.is_file():
            raise self.api.ApiError(f'附件“{name}”已失效，请重新添加。')
        return name, source

    def _attachment(self, s, name, source):
        """It then moves into the conversation's own folder."""
        folder = s.work / 'files'
        folder.mkdir(parents=True, exist_ok=True)
        target, n = folder / name, 1
        while target.exists():
            n += 1
            target = folder / f'{Path(name).stem} ({n}){Path(name).suffix}'
        shutil.move(source, target)
        return {'name': target.name, 'path': str(target), 'size': target.stat().st_size, 'type': 'image' if target.suffix.lower() in IMAGES else 'audio' if target.suffix.lower() in SOUNDS else 'file'}

    def upload(self, name, reader, length):
        """Any size: the body goes straight to disk."""
        ident = uuid.uuid4().hex
        target = self.root / 'inbox' / ident
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open('wb') as out:
                while length > 0:
                    piece = reader.read(min(length, 1 << 20))
                    if not piece:
                        raise self.api.ApiError('附件上传中断，请重试。')
                    out.write(piece)
                    length -= len(piece)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return {'id': ident, 'name': name, 'size': target.stat().st_size}

    def keep(self, s):
        """The conversation goes to disk. When that is not possible at this moment it goes with the next step: no reason to break off what is being done."""
        try:
            s.save()
        except OSError as error:
            self.server.error_logs.write(error, operation='AI 助手：保存对话')

    def _put(self, s, item):
        with s.lock:
            s.data['items'].append(item)
            index = len(s.data['items']) - 1
        if s.running and (item['k'] == 'ask' or time.monotonic() - s.saved > 10):  # a crash must not take the plan the author is reading with it
            self.keep(s)
        self.publish({'s': s.id, 'i': index, 'item': item})
        return index

    def _emit(self, s, event):
        """Fold what the tool reports into the list the window shows."""
        kind, items = event['t'], s.data['items']
        with s.lock:
            if kind == 'native':
                s.data['native'] = event['id']
                return
            if kind == 'quota':
                self.quotas[s.data['link']] = (_now(), event['rows'])
                return self.publish({'t': 'quota', 'link': s.data['link'], 'rows': event['rows']})
            if kind == 'usage':
                s.data['usage'] = {'used': event['used'], 'window': event['window'] or (s.data.get('usage') or {}).get('window') or 0}
                return self.publish({'t': 'usage', 's': s.id, **s.data['usage']})
            if kind in ('text', 'think'):
                index = next((i for i in range(len(items) - 1, max(-1, len(items) - 40), -1) if items[i]['k'] == kind and items[i].get('id') == event['id']), None)
                if index is None:
                    if not (event.get('delta') or event.get('full') or '').strip('\n'):
                        return
                    return self._put(s, {'k': kind, 'id': event['id'], 'text': event.get('full') or event['delta'].lstrip('\n')}) and None
                if event.get('full') is not None:
                    if items[index]['text'] != event['full']:
                        items[index]['text'] = event['full']
                        self.publish({'s': s.id, 'i': index, 'item': items[index]})
                    return
                at = len(items[index]['text'].encode('utf-16-le', 'surrogatepass')) // 2  # as the window counts: it may have read part of this already
                items[index]['text'] += event['delta']
                return self.publish({'s': s.id, 'i': index, 'at': at, 'add': event['delta']})
            if kind == 'tool':
                index = next((i for i in range(len(items) - 1, max(-1, len(items) - 60), -1) if items[i]['k'] == 'tool' and items[i]['id'] == event['id']), None)
                row = {'k': 'tool', 'id': event['id'], 'name': event.get('name') or '', 'ours': bool(event.get('ours')), 'title': event.get('title') or '', 'input': _slim(event.get('input')), 'status': event['status'], 'result': _short(event.get('result')), 'time': _now(), **({'of': s.run} if s.run else {})}
                if row['ours'] and not row['title']:  # the window has names of its own for most of them
                    import studio_mcp
                    row['title'] = next((t['title'] for t in studio_mcp.TOOLS if t['name'] == row['name']), '')
                if row['status'] == 'bad' and not row['ours'] and row['name'] not in ('command', 'read', 'search') and row['result']:  # what a command has printed stays as it is
                    row['result'] = self.said(row['result'], f"AI 助手：{row['title'] or row['name']}", '该操作未能完成。详细原因已写入错误日志。')
                late = next((p for p in s.pending if p[0] == row['name']), None)
                if late:
                    s.pending.remove(late)
                    row['work'] = late[1]
                if index is None:
                    self._put(s, row)
                else:
                    row['input'], row['time'] = row['input'] or items[index].get('input'), items[index]['time']
                    row.setdefault('work', items[index].get('work'))
                    items[index] = row
                    self.publish({'s': s.id, 'i': index, 'item': row})
                return
            if kind == 'plan':
                index = next((i for i in range(len(items) - 1, -1, -1) if items[i]['k'] in ('plan', 'user')), None)
                if index is not None and items[index]['k'] == 'plan':
                    items[index]['items'] = event['items']
                    return self.publish({'s': s.id, 'i': index, 'item': items[index]})
                self._put(s, {'k': 'plan', 'items': event['items']})
                return
            if kind == 'image':
                if not any(i['k'] == 'image' and i.get('path') == event['path'] for i in items[-60:]):
                    self._put(s, {'k': 'image', 'path': event['path'], 'prompt': event.get('prompt', '')})
                return
            if kind == 'audio':
                self._put(s, {'k': 'audio', 'path': event['path'], 'prompt': event.get('prompt', '')})
                return
            self._put(s, {'k': kind, 'text': self.said(event.get('text') or '')})  # notes: a driver hands on what a tool or a service has said

    def ask(self, s, given):
        """Put a question to the author and wait. Returns the chosen option's id or, for free answers, the text."""
        ident, box = uuid.uuid4().hex, threading.Event()
        options = given.get('options') or [{'id': 'allow', 'label': '允许'}, {'id': 'always', 'label': '本次对话内允许同一操作'}, {'id': 'deny', 'label': '拒绝'}]
        item = {'k': 'ask', 'id': ident, 'title': given.get('title') or '请选择', 'detail': str(given.get('detail') or '')[:given.get('room') or 3000], 'reason': given.get('reason') or '', 'options': options, 'free': bool(given.get('free')), **{k: given[k] for k in ('danger', 'form', 'kind', 'text', 'outline', 'row', 'was', 'problems') if given.get(k)}}
        s.asks[ident] = (box, item)
        if s.stopping or s.deleted:  # pressed while nothing was open that it could have answered
            item['answer'] = ''
            box.set()
        index = self._put(s, item)
        if not box.wait(1800):
            item['answer'] = ''
        s.asks.pop(ident, None)
        self.publish({'s': s.id, 'i': index, 'item': item})
        return item.get('answer') or ''

    def answer(self, given):
        s = self.session(given.get('id'))
        box = s.asks.get(given.get('ask'))
        if box:
            box[1]['answer'] = str(given.get('value') or '')
            box[0].set()
        elif given.get('ask'):  # nobody waits for it any more, but the card is still there and its buttons still work
            import assistant_story
            assistant_story.late(self, s, given['ask'], str(given.get('value') or ''))
        return {'ok': True}

    def stop(self, ident):
        s = self.session(ident)
        thread = s.thread
        if s.running or thread and thread.ident is None:  # or just about to
            s.stopping = True
        for box, item in list(s.asks.values()):
            item.setdefault('answer', '')
            box.set()

        def end():
            while thread and thread.is_alive() and s.thread is thread:  # the tool may only just be starting
                if s.driver:
                    s.driver.stop()
                thread.join(.3)
        if s.stopping:
            threading.Thread(target=end, daemon=True).start()
        return {'ok': True}

    def _driver(self, s):
        link = self._keyed(self.link(s.data['link']))
        if link['kind'] == 'api':
            link['history'] = s.data.setdefault('history', [])
        s.work.mkdir(parents=True, exist_ok=True)
        import assistant_rules
        address = f'http://127.0.0.1:{self.server.server_port}/mcp'
        python, script = ([sys.executable, '--extract', 'studio_mcp'], []) if getattr(sys, 'frozen', False) else ([sys.executable, '-B'], [str(Path(__file__).with_name('studio_mcp.py'))])
        studio = {'url': address, 'token': s.token, 'stdio': [*python, *script, '--bridge', address], 'env': {'STUDIO_BRIDGE_TOKEN': s.token, **({'STUDIO_ACTIVE_WEB': os.environ['STUDIO_ACTIVE_WEB']} if os.environ.get('STUDIO_ACTIVE_WEB') else {})},
                  'tools': lambda: self.tools(s), 'call': lambda name, given: self._text(self.call(s, name, given))}
        driver = links.DRIVERS[link['kind']](link, lambda event: self._emit(s, event), cwd=s.work, studio=studio, rules=assistant_rules.build(self, s, link), model=s.data['model'], effort=s.data['effort'], native=s.data['native'],
                                             asker=lambda given: self._permission(s, given))
        driver.open()
        return driver

    def _permission(self, s, given):
        """A tool of the AI's own wants to do something. A lasting yes covers exactly the same thing, never one that removes."""
        key, removes = (given.get('title') or '', str(given.get('detail') or '')), False
        if not given.get('free'):
            if key in s.granted:
                return 'allow'
            removes = bool(REMOVES.search(key[0] + ' ' + key[1]))
        choice = self.ask(s, {**given, 'danger': True, 'options': [{'id': 'allow', 'label': '允许'}, {'id': 'deny', 'label': '拒绝'}]} if removes else given)
        if given.get('free'):
            return choice
        if choice == 'always' and not removes and key[1]:
            s.granted.add(key)
        return 'allow' if choice in ('allow', 'always') else 'deny'  # the tool itself is never told "always": it may take that for more than was said

    def _answer(self, s, item):
        failed, ordered = '', 'write' in s.data  # an order in so many words needs no answer
        self._ledger(s)
        carried = ('sent', 'told', 'handover', 'way', 'outlined', 'outlines', 'memory')
        before = {k: json.dumps(s.data[k]) for k in carried if k in s.data}
        try:
            for attempt in () if ordered else (0, 1):
                try:
                    if s.stopping:
                        break
                    if s.stale:
                        self._close(s)
                    if not s.driver:
                        s.driver, s.stale = self._driver(s), False
                    s.driver.connect()
                    if s.driver.fresh and any(i['k'] in ('user', 'text') and i is not item for i in s.data['items']):
                        s.data['handover'], s.data['sent'] = True, {}  # the tool begins with nothing: it gets what was said so far
                        self._forget(s)
                    if s.stopping:
                        break
                    s.wrote = []
                    s.driver.prompt(self._parts(s, item))
                    s.data.pop('handover', None)
                    if lacks := self._lacks(s):
                        try:
                            s.driver.prompt([{'type': 'text', 'text': lacks}])
                        except links.LinkError as error:  # the answer is complete and everything is saved: asked once more, the model would write it a second time
                            self.server.error_logs.write(error, operation='AI 助手：补齐写入的剧情')
                    break
                except BaseException as error:
                    for k in carried:  # nothing of this has arrived
                        if k in before:
                            s.data[k] = json.loads(before[k])
                        else:
                            s.data.pop(k, None)
                    # A tool that quit while nobody was talking to it is simply started again.
                    fresh = len(s.data['items']) and s.data['items'][-1] is item
                    if attempt or not fresh or not isinstance(error, links.LinkError) or '连接已断开' not in str(error) or s.stopping:
                        raise
                    self._close(s)
        except links.LinkError as error:
            failed = str(error)
        except self.api.ApiError as error:
            failed = error.message
        except Exception as error:
            failed = '助手运行出错，请重试。'
            self.server.error_logs.write(error, operation='AI 助手')
        if item and item.get('review') and (ordered or failed and not s.stopping):
            self.memory.missed(item)
        runs = 'write' in s.data and not s.stopping
        if runs:  # also when the last sentence of the answer has failed: the author has agreed
            failed = self._write(s)
        self._finish(s, failed, runs)

    def _lacks(self, s):
        """What the events of this answer are still without, said once more when the answer is over: a model takes the work for done as soon as something
        is saved. Nothing when the author is being asked, when chapters are about to be written, or when only the words could be better."""
        last = next((i for i in reversed(s.data['items']) if i['k'] in ('user', 'text')), {})
        if not s.wrote or s.stopping or 'write' in s.data or last.get('k') == 'text' and re.search(r'[？?][”」）)\s]*$', last['text']):
            return ''
        import assistant_rules
        import assistant_story
        import studio_craft
        import studio_mcp
        try:
            handler = studio_mcp.LiveHandler(self, s)
            handler.length = assistant_story.length(s, 'create_events', {})
            author, pid = handler.get_studio(), s.data['project']
            with self.server.location_lock:
                doc = author._load(pid)[1]
                events = [e for e in dict.fromkeys(s.wrote) if str(e) in doc['events'] and len(author._chain(doc, e)) >= studio_craft.SHORT]
                found = studio_craft.unfinished(author, pid, doc, events, left={e: [] for e in events}).get('unfinished') or [] if events else []
        except Exception as error:  # everything is saved: no reason for the answer to fail
            self.server.error_logs.write(error, operation='AI 助手：核对写入的剧情')
            return ''
        if all(x.startswith('文字：') for x in found):
            return ''
        return '<editor>\n本次写入的剧情还差以下内容，作者现在看到的是没有写完的剧情。逐项补完，再用一两句话告诉作者结果；作者要求如此的保持原样，说明原因即可。\n' + assistant_rules.inside('\n'.join(f'{n}. {x}' for n, x in enumerate(found, 1))) + '\n</editor>'

    def said(self, failed, where='AI 助手', *other):
        """What went wrong, as the author can read it. The rest of it goes to the error log, without any key."""
        for key in self.secrets.all().values():  # some services repeat the key in their complaint
            failed = failed.replace(key, '……') if len(key) > 5 else failed
        told = _plainly(failed, *other)
        if told != failed:
            wording.keep(failed, where)
        return told

    def _finish(self, s, failed, ran=False):
        """The end of an answer, whatever it was: the record of its changes, a word if it was cut short, everything saved."""
        stopped = s.stopping
        s.data.pop('write', None)
        try:
            self._settle(s)
        except Exception as error:
            self.server.error_logs.write(error, operation='AI 助手：整理修改')
        for index, item in enumerate(s.data['items']):  # a tool that was cut off says nothing about its end
            if item['k'] == 'tool' and item.get('status') == 'run':
                item['status'] = 'bad'
                self.publish({'s': s.id, 'i': index, 'item': item})
        if failed and not stopped:
            self._put(s, {'k': 'error', 'text': self.said(failed)})
            self._close(s)
        if s.data['title'] == SPOKEN_ONLY:  # a recording has no words to be named after; the answer has
            said = next((i['text'] for i in s.data['items'] if i['k'] == 'text' and i['text'].strip()), '')
            s.data['title'] = re.split(r'(?<=[。！？!?])|\n', re.sub(r'[*#`>]+', '', said).strip())[0][:32] or SPOKEN_ONLY
        s.data['updated'], s.used = _now(), time.monotonic()
        if stopped and not ran:  # a run says so in its card
            self._put(s, {'k': 'note', 'text': '已停止。'})
        if s.driver and hasattr(s.driver, 'messages'):
            s.data['history'] = s.driver.messages
        self.keep(s)
        s.thread = None
        self.publish({'t': 'state', 's': s.id, 'running': False, 'title': s.data['title']})

    def _parts(self, s, item):
        """The author's words, preceded by where they are in the editor and what they attached."""
        import assistant_rules
        parts, notes = [], assistant_rules.context(self, s, item)
        if s.data.get('handover'):
            told = [x for x in map(assistant_rules.earlier, s.data['items'][:-1]) if x][-30:]
            if told:
                notes += '\n<earlier>此前的对话由另一个工具完成，内容如下：\n' + '\n'.join(told) + '\n</earlier>'
        for f in item['files']:
            notes += f"\n附件：{f['name']}（{f['size']} 字节），本机路径 {f['path']}"
        notes += '\n' + assistant_rules.attached([f for f in item['files'] if f['type'] == 'file'])
        parts.append({'type': 'text', 'text': notes.strip() + '\n\n' + (item['text'] or '请查看附件。')})
        model = next((m for m in self.link(s.data['link']).get('models') or [] if m['id'] == s.data['model']), {})
        for f in item['files']:
            if f['type'] == 'image' and f['size'] < 20 << 20:
                parts.append({'type': 'image', 'path': f['path']})
            elif f['type'] == 'audio' and model.get('audio') and f['size'] < 20 << 20:
                parts.append({'type': 'audio', 'path': f['path']})
        return parts

    # ── tools ──
    def tools(self, s):
        import studio_mcp
        return studio_mcp.tools_for(self, s)

    def mcp(self, token, message):
        """One JSON-RPC message from an AI tool. The token says which conversation it belongs to."""
        import studio_mcp
        ident = next((v for k, v in list(self.tokens.items()) if secrets.compare_digest(k, token)), None)
        if ident is None:
            raise self.api.ApiError('会话已结束。', 401)
        s = self.session(ident)
        answer = studio_mcp.respond(studio_mcp.LiveHandler(self, s), message)
        if isinstance(message, dict) and message.get('method') == 'initialize' and 'result' in (answer or {}):
            answer['result']['instructions'] = '读写作者当前打开的模组。用法以系统说明与各工具的说明为准。'  # the text for outside programs names tools that are different in here
        return answer

    @staticmethod
    def _text(result):
        return '\n'.join(c.get('text', '') for c in result['content'] if c.get('type') == 'text'), bool(result.get('isError'))

    def call(self, s, name, given):
        import studio_mcp
        return studio_mcp.LiveHandler(self, s).handle({'method': 'tools/call', 'params': {'name': name, 'arguments': given}})

    def before_write(self, s, name, given, spec):
        """Called before a tool that writes. Returns why not, or nothing."""
        if s.stopping or s.deleted or not s.running:
            return '本次回复已经结束，没有写入。'
        if s.data['mode'] == 'read':
            return '当前为“仅讨论”模式，不能修改模组。请把方案写给用户，由用户切换到可修改的模式。'
        if not s.data['project'] and 'mod' in spec['inputSchema']['properties']:
            return '编辑器中没有打开模组。请用户先打开要修改的模组。'
        if s.data['mode'] == 'ask' and not s.allowed and not self._deletes(spec):  # what a deletion takes away is asked about in its own words
            choice = self.ask(s, {'title': spec.get('title') or name, 'detail': self._told(s, name, given), 'options': [{'id': 'allow', 'label': '执行'}, {'id': 'always', 'label': '本轮全部执行'}, {'id': 'deny', 'label': '不执行'}]})
            if choice == 'always':
                s.allowed = True
            elif choice != 'allow':
                return '用户没有同意这项修改。请询问用户希望怎样调整。'
        return None

    def _told(self, s, name, given):
        import assistant_tools
        try:
            return assistant_tools.told(self, s, name, given)
        except Exception as error:  # arguments of an unknown shape are shown as they came
            self.server.error_logs.write(error, operation='AI 助手：说明修改')
            return json.dumps(_slim(given), ensure_ascii=False, indent=1)

    @staticmethod
    def _deletes(spec):
        return spec['name'].startswith('delete_')

    def carry_out(self, s, spec, run, free=False, own=False):
        """Run a tool that writes. Nothing leaves the mod without the author's own yes, whatever the tool is for and whatever
        the mode: a write that would take something away does not happen; the author is asked, and after a yes the tool runs again.
        `own`: the editor finishes what this very answer has just written, and may change that without a question."""
        from studio_agent import AgentError
        if not s.data['project']:
            return run()
        store, label, agreed, confirm = self.server.store, spec.get('title') or spec['name'], set(), s.data['mode'] == 'ask' and self._deletes(spec)
        project = store.project(s.data['project'], writable=True)
        for _ in range(4):  # the mod may change while the author is thinking
            step = changes.Step(store, project.path, s.ledger or changes.Ledger(closed=True), self.api, agreed, confirm, own or bool(s.run))
            try:
                with step, nullcontext() if free else self.server.location_lock:
                    try:
                        return run()
                    except changes.Loss:
                        with self.server.location_lock, store.lock, store.catalog_scope():
                            step.back(project)  # an earlier part of the same call is already on disk
                        raise
            except changes.Closed:
                raise AgentError('本次回复已经结束，没有写入。', code='not_allowed') from None
            except changes.Loss as loss:
                lost, found = loss.lost, loss.found
            finally:
                if step.files:
                    self._heard(s, step.files)
                    self._wrote(s, spec['name'], step.files)
            told = self._loss_words(s, lost or [{'file': name, 'key': key, 'row': change[0] or change[1], 'field': ''} for name, rows in found.items() if name.startswith('Cfgs/') for key, change in rows.items()])
            title = f'助手请求{label}' if self._deletes(spec) else f'“{label}”会移除以下内容'
            detail = '\n'.join(told[:30]) + (f'\n……共 {len(told)} 项' if len(told) > 30 else '')
            if self.ask(s, {'title': title, 'detail': detail, 'options': [{'id': 'allow', 'label': '允许移除'}, {'id': 'deny', 'label': '保留'}], 'danger': True}) != 'allow':
                raise AgentError('用户没有同意移除内容，模组保持原样。请改用不移除内容的做法，或询问用户的想法。', code='not_allowed')
            if s.stopping or not s.running:
                raise AgentError('本次回复已经结束，没有写入。', code='not_allowed')
            agreed |= {one['mark'] for one in lost}
            confirm = False
        raise AgentError('模组内容正在变化，请重新读取后再试。', code='conflict')

    SIDE = {'event-folders.json': '剧情线', 'event-notes.json': '事件备注', 'outlines.json': '剧情大纲', 'switch-names.json': '条件开关名称', 'character-outfits.json': '服装设置', 'character-romance.json': '恋爱设置', 'space-layouts.json': '企鹅空间布局'}

    def _loss_words(self, s, lost):
        """What would be gone, by name."""
        out, side = [], self.SIDE
        for one in lost:
            file, key, row, field = one['file'], one['key'], one['row'], one['field']
            stem = Path(file).stem
            if row is None:
                out.append(f'整个文件：{file}')
            elif file == 'manifest.json':
                out.append('模组信息：' + {'title': '名称', 'description': '简介', 'tags': '标签', 'dependencies': '前置模组', 'cover': '封面'}.get(key, '其他设置'))
            elif file.startswith(changes.SIDE):
                name = _title(row) or _title({'text': next((v for v in row.values() if isinstance(v, str)), '')} if isinstance(row, dict) else {'text': row})
                if one.get('part') in ('bgm', 'sfx'):
                    out.append(f"{one.get('count', 1)} 句对话的{'背景音乐' if one['part'] == 'bgm' else '音效'}")
                else:
                    out.append(f"{'事件外对话' if one.get('part') == 'externalDialogueFolders' else side.get(Path(file).name, '编辑记录')}：{name or key}")
            else:
                schema = self._schema(stem)
                label = schema['label'] + ('' if '/zh-cn/' in file or not file.startswith('Cfgs/') else f"（{file.split('/')[1]}）")
                name = self._name(s, stem, key, row) or self._unsaid(s, stem, row) or key
                was, now = one.get('was', 0), one.get('now', 0)
                out.append(f"{label}“{name}”的{schema['fields'].get(field, '部分内容')}" + (f'（{was} 项减为 {now} 项）' if now else '') if field else f'{label}：{name}')
        return out

    def _schema(self, table):
        try:
            found = self.server.store.table_schema(table)
        except Exception:
            return {'label': table, 'fields': {}}
        return {'label': found.get('label') or table, 'fields': {x['name']: x['label'] for x in found['fields'] if isinstance(x, dict) and x.get('label') and x['label'] != x['name']} | ({'introduction': '介绍', 'nicknames': '昵称', 'birthday': '生日', 'telephone': '电话'} if table == 'PersonCfg' else {})}

    def _wrote(self, s, name, files):
        """Tell the window what one tool just changed, and keep the conversation on disk together with it."""
        try:
            work = self._work(s, files)
            if work:
                self._attach(s, name, work)
        except Exception as error:  # the write itself has happened: showing it must not turn it into a failure
            self.server.error_logs.write(error, operation='AI 助手：显示修改')
        self.publish({'t': 'data', 's': s.id, 'project': s.data['project'], 'tables': [Path(n).stem for n in files if n.startswith('Cfgs/')], 'files': list(files)})
        self.keep(s)

    SHOWN = {'OptionCfg': 1, 'TalkCfg': 1}

    @staticmethod
    def _heard(s, files):
        """What the assistant has written itself are no words of the author. A line that only got another number is known as well as it was before."""
        rows = next((rows for name, rows in files.items() if name.endswith('zh-cn/TalkCfg.json')), {})
        said, known = lambda row: str(row.get('content') or '') if isinstance(row, dict) else '', dict(s.shown)
        for key, (old, new, *_) in rows.items():
            words = said(new)
            if words != said(old):
                came = next((k for k, (was, *_) in rows.items() if k != key and words and said(was) == words), None)
                s.shown.pop(key, None)
                if new is not None and (came is None or came in known):
                    s.shown[key] = known[came] if came else words

    def _unsaid(self, s, table, row):
        """A line without words is known by what it asks for."""
        if table != 'TalkCfg' or not isinstance(row, dict):
            return ''
        try:
            import studio_author
            asked = '；'.join(filter(None, (x['say'] for x in studio_author.Author.around(self.server.store).explain(s.data['project'], 'condition', row['check'])['items']))) if row.get('check') else ''
        except Exception:
            asked = ''
        return f'出现条件：{asked}' if asked else '无文字的对话'

    def _name(self, s, table, ident, row):
        """What the author calls it. Switches keep their names beside the game's tables."""
        if table != 'ToggleCfg':
            return _title(row)
        try:
            import bench_api
            return str((bench_api._switch_rows(self.server.store, self.server.store.project(s.data['project']), {}, self.api).get(str(ident)) or {}).get('name') or '')
        except Exception:
            return ''

    def _work(self, s, files):
        """The same change as pictures need it: which records, before and after, long texts cut short."""
        out, labels = [], {}
        for file, rows in files.items():
            if not file.startswith('Cfgs/'):
                continue
            table = Path(file).stem
            labels[table] = {k: v for k, v in self._schema(table)['fields'].items() if k != v}
            for k, (old, new, *_) in sorted(rows.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 0):
                if not all(v is None or isinstance(v, dict) for v in (old, new)):  # a file of plain values, or one nobody can read
                    k, old, new = k.strip('\x00') or Path(file).name, *(None if v is None else {'value': v} for v in (old, new))
                fields = sorted(f for f in {*(old or {}), *(new or {})} if (old or {}).get(f) != (new or {}).get(f))
                if old is not None and new is not None and set(fields) <= {'nextTalk'}:
                    continue  # a neighbour that only leads somewhere else now
                out.append({'table': table, 'id': k, 'verb': 'add' if old is None else 'cut' if new is None else 'edit', 'name': self._name(s, table, k, new or old), 'fields': fields[:24], 'row': _slim(new if new is not None else old), **({'was': _slim({f: old.get(f) for f in fields})} if old and new else {})})
        order = {'EvtCfg': 0, 'PersonCfg': 1, 'TalkCfg': 2, 'OptionCfg': 3}
        out.sort(key=lambda r: order.get(r['table'], 1))
        for r in out[:60]:
            if r['table'] not in self.SHOWN:
                r['labels'] = {k: v for k, v in labels[r['table']].items() if k in (r['fields'] if r['verb'] == 'edit' else r['row'] or {})}
        return out[:60]

    def scene(self, ident, event):
        """One conversation as it is on disk now, so the work view can act it out."""
        s, store, event = self.session(ident), self.server.store, int(event or 0)
        with store.catalog_scope():
            project = store.project(s.data['project'])
            talks, options, events = (store.editing_rows(project, t) for t in ('TalkCfg', 'OptionCfg', 'EvtCfg'))
        lines = {k: v for k, v in talks.items() if k.isdigit() and int(k) // 1000 == event}
        return {'event': events.get(str(event)), 'talks': dict(list(lines.items())[:600]), 'options': {k: v for k, v in options.items() if k.isdigit() and int(k) // 100 == event}}

    def _attach(self, s, name, work):
        """Tools report themselves on another line than our own answer, sometimes a little later."""
        with s.lock:
            items = s.data['items']
            index = next((i for i in range(len(items) - 1, max(-1, len(items) - 30), -1) if items[i]['k'] == 'tool' and items[i]['name'] == name and not items[i].get('work')), None)
            if index is None:
                s.pending.append((name, work))
            else:
                items[index]['work'] = work
                self.publish({'s': s.id, 'i': index, 'item': items[index]})
        self.publish({'t': 'work', 's': s.id, 'project': s.data['project'], 'tool': name, 'rows': work})

    # ── what an answer changed ──
    def _ledger(self, s):
        """Everything the tools write from now on belongs to one record."""
        s.ledger, turn = changes.Ledger() if s.data['project'] else None, uuid.uuid4().hex
        if s.ledger:
            s.ledger.turn, s.ledger.keep = turn, lambda files, step=None: self._record(s, turn, files, step)
        return turn

    def _record(self, s, turn, files, step=None):
        """The way back, written with every step and not only at the end of the answer. `step`: the change that is about to be made."""
        path = self.root / 'undo' / s.id / (turn + '.json.gz')
        if files and not s.deleted:
            _write(path, gzip.compress(json.dumps({'project': s.data['project'], 'files': files, **({'step': step} if step else {})}, ensure_ascii=False).encode('utf-8', 'replace'), 5))
        else:
            path.unlink(missing_ok=True)

    def _settle(self, s, **more):
        ledger, s.pending = s.ledger, []
        files = ledger.close() if ledger else {}  # a write that is just happening is waited for, a later one is refused
        s.ledger = None
        if files and not s.deleted:
            self.quotas.pop(s.data['link'], None)
            self.settled(s, ledger.turn, files, **more)

    def settled(self, s, turn, files, **more):
        """A record is complete: it gets its card in the conversation."""
        try:
            self._record(s, turn, files)
        except OSError as error:
            self.server.error_logs.write(error, operation='AI 助手：保存修改记录')
        card = {**self._summary(s, turn, files), **more}
        index = next((n for n, i in enumerate(s.data['items']) if i['k'] == 'changes' and i['turn'] == turn), None)
        if index is None:
            self._put(s, card)
        else:
            s.data['items'][index] = card
            self.publish({'s': s.id, 'i': index, 'item': card})

    def _summary(self, s, turn, files):
        """The card at the end of an answer: how much was added, edited and removed."""
        rows, counts = [], {}
        for name, table in files.items():
            if name.startswith('Cfgs/'):
                for ident, (old, new, *_) in table.items():
                    rows.append({'table': Path(name).stem, 'id': ident.strip('\x00'), 'verb': 'add' if old is None else 'cut' if new is None else 'edit', 'name': self._name(s, Path(name).stem, ident, new or old)})
        order = {'EvtCfg': 0, 'PersonCfg': 1, 'TalkCfg': 8, 'OptionCfg': 9}
        rows.sort(key=lambda r: (order.get(r['table'], 4), r['table'], int(r['id']) if r['id'].isdigit() else 0))
        for r in rows:
            counts.setdefault(r['table'], {'add': 0, 'edit': 0, 'cut': 0})[r['verb']] += 1
        return {'k': 'changes', 'turn': turn, 'counts': counts, 'rows': [r for r in rows if r['table'] not in ('TalkCfg', 'OptionCfg')][:200], 'undone': False,
                'also': [name for file, name in {**self.SIDE, 'audio-cues.json': '音乐与音效', 'manifest.json': '模组信息'}.items() if any(n.rsplit('/', 1)[-1] == file and _differs(rows_) for n, rows_ in files.items())]}

    def undo(self, given):
        """Put back the rows one answer changed. Rows edited again since then are left alone and reported. A chapter goes and comes as a whole: assistant_writer."""
        s, api = self.session(given.get('id')), self.api
        path = self.root / 'undo' / s.id / (str(given.get('turn')) + '.json.gz')
        if not re.fullmatch(r'[a-f0-9]{32}', str(given.get('turn'))) or not path.is_file():
            raise api.ApiError('该次修改的记录已不存在。', 404)
        if s.running:
            raise api.ApiError('请等待当前回复结束后再撤回。')
        saved = json.loads(gzip.decompress(path.read_bytes()))
        item = next((i for i in s.data['items'] if i['k'] == 'changes' and i['turn'] == given['turn']), None)
        if item and item.get('of'):
            import assistant_writer
            files = assistant_writer.turned(self, s, item, saved)
            self.keep(s)
            self.publish({'t': 'data', 's': s.id, 'project': self.place(s, saved).id, 'tables': [Path(n).stem for n in files], 'files': files})
            return {'ok': True, 'kept': 0}
        back = bool(item and item.get('undone'))  # taking back an undo puts the answer's version in again
        store = self.server.store
        with self.server.location_lock, store.lock, store.catalog_scope():
            project = self.place(s, saved, writable=True)
            files, kept = changes.put(store, project, saved['files'] if back else changes.known(project, saved, api), api, back, bool(given.get('force')))
        if item:
            item['undone'], item['kept'] = not back, kept
            self.publish({'s': s.id, 'i': s.data['items'].index(item), 'item': item})
        runs = [x for x in (s.data.get('told') or '').split('\n\n') if x.startswith('编辑器按大纲')]  # what chapters were written has not been told yet
        s.data['told'] = '\n\n'.join([*runs, ('用户恢复了之前撤回的修改。' if back else '用户撤回了之前一次回复的修改，模组内容已恢复到那之前。') + (f'其中 {kept} 项在那之后又被编辑过，保持现状。' if kept else '') + '再次修改前请重新读取。'])
        s.save()
        self.publish({'t': 'data', 's': s.id, 'project': project.id, 'tables': [Path(n).stem for n in files], 'files': files})
        return {'ok': True, 'kept': kept}

    def file(self, ident, path):
        """A picture or sound shown in the conversation: only files that belong to it."""
        s, wanted = self.session(ident), str(path)
        shown = {f['path'] for i in s.data['items'] if i['k'] == 'user' for f in i.get('files') or []} | {i['path'] for i in s.data['items'] if i['k'] in ('image', 'audio')}
        target = Path(wanted)
        inside = s.work.resolve() in target.resolve().parents
        if (wanted not in shown and not inside) or target.suffix.lower() not in (*IMAGES, *SOUNDS) or not target.is_file():
            raise self.api.ApiError('文件不存在。', 404)
        return target


def _brief(d):
    return {k: d.get(k) for k in ('id', 'title', 'project', 'projectName', 'link', 'model', 'effort', 'mode', 'work', 'created', 'updated', 'count')} | {'running': False}


def _differs(rows):
    """Whether anything in a file says something else now. One that was only set up, still empty, has changed nothing."""
    return any((old or None) != (new or None) for key, (old, new, *_) in rows.items() if not key.lower().endswith('version'))


def _title(row):
    if not isinstance(row, dict):
        return str(row)[:40] if isinstance(row, (str, int, float)) else ''
    for key in ('title', 'name', 'content', 'desc', 'text', 'txt', 'big'):
        value = row.get(key)
        value = value[0] if isinstance(value, list) and value else value
        if isinstance(value, str) and value.strip():
            return re.sub(r'<[^>]*>', '', value).strip()[:40]
    return ''


# What AI services and tools complain about. Everything else is known to wording.py.
FOREIGN = ((r'disk|no space|enospc', '磁盘空间不足。'), (r'api.?key', '接口密钥无效或已过期，请在工坊设置中重新填写。'), (r'usage limit|(?:hit|reached) your|limit reached|quota|rate.?limit|too many requests|insufficient|credit|billing|exhausted|\b429\b', '额度已用完或请求过于频繁，请稍后重试或更换模型。'), (r'context|too long|maximum.*token|token.*limit', '对话长度超过模型上限，请新建对话后继续。'),
           (r'content.?(?:policy|filter)|moderation|safety|flagged', '内容未通过服务的审核，请调整后重试。'),
           (r'log ?in|logged|sign ?in|unauthori[sz]ed|authenticat|oauth|(?<!cached )credential|\b401\b', '尚未登录或登录已过期，请重新登录。'), (r'overloaded|capacity|unavailable|\b50[234]\b|\b529\b', '模型服务繁忙，请稍后重试。'),
           (r'image|vision|multimodal', '当前模型不支持图片，请移除图片附件或更换模型。'), (r'model', '所选模型不可用，请更换模型。'), (r'network|connect|timed? ?out|econn|enotfound|socket|dns|certificate|ssl|tls|proxy', '网络连接失败，请检查网络后重试。'))


def _cause(text, talk=True):
    """What a complaint in another language is about, or nothing. talk: whether it can be about a conversation, its model and pictures in it."""
    found = next((said for pattern, said in FOREIGN if re.search(pattern, text, re.I) and (talk or not said.startswith(('对话长度', '当前模型', '所选模型')))), None) or wording.known(text) or ''
    return '' if found.startswith('文件格式') and not re.search(r'file|format|decod|codec', text, re.I) else found  # “unsupported” is mostly said of a parameter here


def _plainly(text, other='工具返回错误，未能完成回复。详细内容已写入错误日志。'):
    """An error as the author can read it. What a service or a tool says in another language stays in the error log."""
    text = str(text or '').strip()
    if not re.search(r'[A-Za-z]{2}', text):
        return text
    if not wording.chinese(text):
        return _cause(text) or other
    head = re.sub(r'(?<=[。：])[^\u4e00-\u9fff]*[A-Za-z]{2}[^\u4e00-\u9fff]*$', '', text)
    if head == text:
        return wording.words(text, other)
    told, cause = re.sub(r'服务返回：$', '', head) or '服务返回错误，未能完成。', _cause(text[len(head):])
    told = wording.words(told[:-1] + '。' if told.endswith('：') else told, other)
    if code := re.fullmatch(r'接口返回错误 (\d+)。', told):  # a number says nothing: the reason stands in the foreign part
        return cause or ('模型服务出错，请稍后重试。' if code[1][0] == '5' else f'接口拒绝了请求（错误 {code[1]}），请检查模型名称与接口地址。')
    # The others say themselves what it is, or name what was not done: then the cause follows.
    return told + cause if re.search(r'^(?:无法|未能|工具没有响应|连接|下载|音频)|失败。$|未完成。$|没有响应。$', told) and cause[:5] not in told else told


def _short(text, limit=4000):
    text = '' if text is None else text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + f'\n……共 {len(text)} 字'


def _slim(value, depth=0):
    """Tool input for display: long texts and long lists shortened."""
    if isinstance(value, str):
        return value if len(value) < 600 else value[:600] + '……'
    if isinstance(value, dict):
        return {k: _slim(v, depth + 1) for k, v in list(value.items())[:60]} if depth < 7 else '……'
    if isinstance(value, list):
        return [_slim(v, depth + 1) for v in value[:60]] + ([f'……共 {len(value)} 项'] if len(value) > 60 else []) if depth < 7 else '……'
    return value


# ── HTTP ──
def handle(h, method, route):
    """Everything under /api/assistant and /mcp. None of it waits for the editor's own requests."""
    import urllib.parse
    a, api = h.server.assistant, sys.modules.get('server') or sys.modules['__main__']
    query = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(h.path).query).items()}

    def body(limit=64 << 20):
        length = int(h.headers.get('Content-Length') or 0)
        if length > limit:
            raise api.ApiError('请求内容过大。', 413)
        h._body_consumed = True
        return h.rfile.read(length)
    if route == '/mcp':
        h.verify_request(needs_token=False)
        if method != 'POST':
            return h.send_data(b'', 'application/json', 405, extra={'Allow': 'POST'})
        token = str(h.headers.get('Authorization') or '')
        try:
            message = json.loads(body())
        except ValueError:
            return h.send_json({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': '无法解析的 JSON'}}, 400)
        answers = [x for x in (a.mcp(token[7:], m) for m in (message if isinstance(message, list) else [message])) if x is not None]
        if not answers:
            return h.send_data(b'', 'application/json', 202)
        return h.send_data(json.dumps(answers if isinstance(message, list) else answers[0], ensure_ascii=False).encode('utf-8'), 'application/json')
    h.verify_request()
    name = route[len('/api/assistant'):].strip('/')
    if method == 'GET':
        if name == '':
            return h.send_json(a.overview(query.get('project'), query.get('refresh') == '1'))
        if name == 'quota':
            return h.send_json(a.quota(query.get('link'), query.get('fresh') == '1'))
        if name == 'media':
            import assistant_media
            return h.send_json({**assistant_media.services(), 'now': a.settings().get('media') or {}, 'keys': [k[6:] for k in a.secrets.all() if k.startswith('media:')], 'comfyui': a.comfy().status((a.settings().get('media') or {}).get('comfyui'))})
        if name == 'voice-state':
            return h.send_json(a.voice().state(query.get('link')))
        if name == 'memory':
            return h.send_json(a.memory.state(query.get('project')))
        if name == 'scene':
            return h.send_json(a.scene(query.get('session'), query.get('event')))
        if name == 'file':
            return h.send_file(a.file(query.get('session'), query.get('path', '')))
        if name == 'polish' and 'id' not in query:
            return h.send_json(a.polish().ways())
        if name in ('stream', 'polish'):
            job = a.polish().job(query['id']) if name == 'polish' else None
            h.settle_body()
            h.close_connection = True
            h.send_response(200)
            for key, value in (('Content-Type', 'application/x-ndjson; charset=utf-8'), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'), ('Connection', 'close')):
                h.send_header(key, value)
            h.end_headers()

            def write(event):
                h.wfile.write(json.dumps(event, ensure_ascii=False).encode('utf-8') + b'\n')
                h.wfile.flush()
            if job:
                return a.polish().listen(job, int(query.get('after') or 0), write)
            write({'t': 'beat', 'n': int(query.get('after') or 0)})
            return a.stream(int(query.get('after') or 0), write)
    if method == 'POST':
        if name == 'upload':
            if h.headers.get('Transfer-Encoding'):
                raise api.ApiError('请求格式不支持。')
            h._body_consumed = True
            h.connection.settimeout(120)
            return h.send_json(a.upload(query.get('name', 'file'), h.rfile, int(h.headers.get('Content-Length') or 0)))
        if name == 'voice':
            import assistant_voice
            op, raw = query.get('op'), body()
            try:
                return h.send_json(a.voice().audio(raw) if op == 'audio' else {'start': lambda: a.voice().start(json.loads(raw or b'{}')), 'stop': a.voice().stop, 'cancel': a.voice().cancel, 'install': lambda: a.voice().install() or {'ok': True}}[op]())
            except assistant_voice.VoiceError as error:
                raise api.ApiError(assistant_voice._plain(error)) from None
        try:
            given = json.loads(body() or b'{}')
        except ValueError:
            raise api.ApiError('请求内容无效。') from None
        if name == 'media-check':
            import assistant_media
            import studio_agent
            try:
                return h.send_json(assistant_media.check(a, 'audio' if given.get('what') == 'audio' else 'image'))
            except studio_agent.AgentError as error:
                return h.send_json({'ok': False, 'message': a.said(error.message, 'AI 助手：检查接口', '服务返回错误，未能完成。')})
        run = {'polish': lambda g: a.polish().stop(g['stop']) if g.get('stop') else a.polish().start(g), 'send': a.send, 'session': a.manage, 'answer': a.answer, 'undo': a.undo, 'settings': a.configure, 'memory': a.memory.change, 'stop': lambda g: a.stop(g.get('id')), 'login': lambda g: a.login(g.get('id'))}.get(name)
        if run:
            return h.send_json(run(given))
    raise api.ApiError('页面不存在。', 404)
