"""Find the AI tools on this computer and hold a conversation with any of them.

Four ways to talk, one set of events coming out:
- Codex            `codex app-server` (its own JSON-RPC protocol)
- Claude Code      `claude -p` with stream-json in both directions
- everything else  the Agent Client Protocol over stdin/stdout (Antigravity, DeepSeek Harness, Gemini CLI ...)
- a model API      OpenAI-compatible chat completions; the tool loop runs here

Every driver calls emit() with plain dicts:
  text / think   {id, delta}            tool   {id, name, input, status: run|ok|bad, result}
  plan  {items}  image {path, prompt}   ask    {id, title, detail, options}
  usage {...}    native {id}            error  {text}
Nothing here knows about mods; the editor's tools reach the AI tool through the MCP address in `studio`.
"""
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import suppress
from pathlib import Path

import wording

WINDOWS = os.name == 'nt'
HOME = Path.home()
SOUND, SOUND_LIMIT = 'connector_openai_audiogen', 120 << 20  # Codex's own sound tool
CLIENT = {'name': 'student-age-studio', 'title': '拾光工坊', 'version': '2.1.1'}
MCP = 'studio'  # the name our tools carry inside every AI tool


class LinkError(Exception):
    """Carries the words of a tool or a service as they came. Assistant.said puts them into Chinese and keeps the original."""


def secure():
    """The system's certificates plus the bundled list. Python on a Mac trusts nobody without it."""
    import ssl
    if getattr(secure, 'context', None) is None:
        context = ssl.create_default_context()
        try:
            import certifi
            context.load_verify_locations(cafile=certifi.where())
        except (ImportError, OSError):
            pass
        secure.context = context
    return secure.context


# ── Where command-line tools live ──
_path_lock = threading.Lock()
_path_cache = None


def _shell_path():
    """An app started from the Dock gets a bare PATH; ask the user's login shell for the real one."""
    if WINDOWS:
        found = []
        try:
            import winreg
            for root, key in ((winreg.HKEY_CURRENT_USER, 'Environment'), (winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment')):
                try:
                    with winreg.OpenKey(root, key) as handle:
                        found += os.path.expandvars(str(winreg.QueryValueEx(handle, 'Path')[0])).split(';')
                except OSError:
                    pass
        except ImportError:
            pass
        return found
    shell = os.environ.get('SHELL') or '/bin/zsh'
    try:
        text = subprocess.run([shell, '-ilc', 'printf "\\n__PATH__%s\\n" "$PATH"'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6, start_new_session=True).stdout
    except subprocess.TimeoutExpired as error:  # something started by .zshrc still holds the output; the path is already in there
        text = error.stdout
    except (OSError, subprocess.SubprocessError):
        text = b''
    line = next((x for x in reversed((text or b'').decode('utf-8', 'replace').splitlines()) if x.startswith('__PATH__')), '')
    return line[8:].split(':')


def search_path(refresh=False):
    global _path_cache
    with _path_lock:
        if _path_cache is None or refresh:
            own = os.environ.get('PATH', '').split(os.pathsep)
            if WINDOWS:
                local, roaming = Path(os.environ.get('LOCALAPPDATA', HOME / 'AppData/Local')), Path(os.environ.get('APPDATA', HOME / 'AppData/Roaming'))
                usual = [roaming / 'npm', HOME / '.local/bin', local / 'pnpm', HOME / '.bun/bin', local / 'Volta/bin', HOME / 'scoop/shims', local / 'Microsoft/WinGet/Links', local / 'Microsoft/WindowsApps', Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'nodejs', HOME / '.opencode/bin', HOME / '.cargo/bin']
            else:
                usual = [HOME / '.local/bin', Path('/opt/homebrew/bin'), Path('/usr/local/bin'), HOME / '.npm-global/bin', HOME / 'Library/pnpm', HOME / '.bun/bin', HOME / '.volta/bin', HOME / '.opencode/bin', HOME / '.cargo/bin', HOME / '.deno/bin', HOME / '.local/node/bin']
                usual += sorted((HOME / '.nvm/versions/node').glob('*/bin'), reverse=True) + sorted((HOME / '.local/share/fnm/node-versions').glob('*/installation/bin'), reverse=True)
            out = []
            for folder in [*own, *_shell_path(), *map(str, usual)]:
                if folder and folder not in out and os.path.isdir(folder):
                    out.append(folder)
            _path_cache = os.pathsep.join(out)
        return _path_cache


def which(name):
    return shutil.which(name, path=search_path())


def environment(extra=None, drop=()):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'STUDIO_', *drop))}
    env.update(PATH=search_path(), **(extra or {}))
    return env


def _bundle(*relative):
    """A tool that ships inside a desktop app."""
    roots = [Path('/Applications'), HOME / 'Applications'] if not WINDOWS else [Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs', Path(os.environ.get('ProgramFiles', 'C:/Program Files'))]
    for root in roots:
        for tail in relative:
            if (root / tail).exists():
                return root / tail
    return None


def _find_dsh():
    """DeepSeek Harness: the `dsh` command, or the copy inside DSH Desktop run with the desktop app's own node."""
    direct = which('dsh')
    if direct:
        return [direct, '--profile', 'acp']
    script = _bundle(*(f'{base}/node_modules/@deepseek-ai/dsh/lib/bin.js' for base in (
        ('DSH Desktop.app/Contents/Resources/app', 'DSH Desktop.app/Contents/Resources/app.asar.unpacked') if not WINDOWS
        else ('DSH Desktop/resources/app', 'dsh-desktop/resources/app', 'DSH Desktop/resources/app.asar.unpacked'))))
    if not script:
        return None
    resources = script.parents[5]
    node = next((p for p in (resources / 'dsh-node/bin/node', resources / 'dsh-node/node.exe', resources / 'dsh-node/bin/node.exe') if p.is_file()), None) or which('node')
    return [str(node), str(script), '--profile', 'acp'] if node else None


def _find_codex():
    found = which('codex')
    if found:
        return [found]
    inside = _bundle('ChatGPT.app/Contents/Resources/codex-cli/bin/codex', 'ChatGPT.app/Contents/Resources/codex', 'Codex.app/Contents/Resources/codex', 'Codex/resources/codex.exe', 'ChatGPT/resources/codex.exe')
    return [str(inside)] if inside else None


def _simple(name, *args):
    def find():
        path = which(name)
        return [path, *args] if path else None
    return find


# id, name shown in front of its models, protocol, how to find it, how to install it
CATALOG = [
    ('codex', 'Codex', 'codex', _find_codex),
    ('claude', 'Claude Code', 'claude', _simple('claude')),
    ('antigravity', 'Antigravity', 'acp', _simple('agy', 'acp')),
    ('dsh', 'DeepSeek Harness', 'acp', _find_dsh),
    ('gemini', 'Gemini CLI', 'acp', _simple('gemini', '--acp')),
    ('qwen', 'Qwen Code', 'acp', _simple('qwen', '--acp')),
    ('kimi', 'Kimi CLI', 'acp', _simple('kimi', 'acp')),
    ('opencode', 'OpenCode', 'acp', _simple('opencode', 'acp')),
    ('copilot', 'GitHub Copilot', 'acp', _simple('copilot', '--acp', '--stdio')),
    ('cursor', 'Cursor', 'acp', _simple('cursor-agent', 'acp')),
    ('goose', 'Goose', 'acp', _simple('goose', 'acp')),
    ('auggie', 'Auggie', 'acp', _simple('auggie', '--acp')),
    ('droid', 'Factory Droid', 'acp', _simple('droid', 'exec', '--output-format', 'acp')),
    ('kiro', 'Kiro', 'acp', _simple('kiro-cli', 'acp')),
    ('cline', 'Cline', 'acp', _simple('cline', '--acp')),
    ('vibe', 'Mistral Vibe', 'acp', _simple('vibe-acp')),
    ('codebuddy', 'CodeBuddy', 'acp', _simple('codebuddy', '--acp')),
    ('iflow', 'iFlow', 'acp', _simple('iflow', '--experimental-acp')),
    ('junie', 'Junie', 'acp', _simple('junie', '--acp=true')),
    ('hermes', 'Hermes', 'acp', _simple('hermes', 'acp')),
]


def installed():
    """What is on this computer. Looks at files only; nothing is started."""
    out = []
    for ident, name, kind, find in CATALOG:
        try:
            command = find()
        except OSError:
            command = None
        if command:
            out.append({'id': ident, 'name': name, 'kind': kind, 'command': command, 'auto': True})
    return out


# ── A child process that speaks one JSON object per line ──
def _spawn(command, cwd, env):
    if WINDOWS and command[0].lower().endswith(('.cmd', '.bat')):
        # cmd drops the first and the last quote and takes the rest as it is, so the line gets a pair of its own.
        line = ' '.join(f'"{x}"' if re.search(r'[&|<>^()%!,;=\s]', x) and '"' not in x else subprocess.list2cmdline([x]) for x in command)
        command, name = f'"{os.environ.get("COMSPEC", "cmd.exe")}" /d /s /c "{line}"', command[0]
    else:
        name = command[0]
    flags = {'creationflags': subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {'start_new_session': True}
    try:
        return subprocess.Popen(command, cwd=str(cwd), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **flags)
    except OSError as error:
        wording.keep(error, '启动 AI 工具')
        raise LinkError(f'无法启动 {Path(name).name}：{wording.why(error)}。') from error


def _end(process):
    """Stop a tool together with everything it started, also when the tool itself is already gone."""
    try:
        if WINDOWS:
            if process.poll() is None:
                subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, timeout=10)
            return
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(3)
        except subprocess.TimeoutExpired:
            pass
        for _ in range(10):  # a moment for the others to leave by themselves
            os.killpg(process.pid, 0)
            time.sleep(.03)
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(3)
    except (OSError, subprocess.SubprocessError):
        pass  # nobody is left


def _json(data):
    """One JSON value, or None. Half a character ("\\ud83d" on its own) is allowed in JSON but can be neither saved nor shown."""
    try:
        value = json.loads(data)
        if b'\\ud' in data.lower() if isinstance(data, bytes) else '\\ud' in data.lower():
            value = json.loads(json.dumps(value, ensure_ascii=False).encode('utf-16', 'surrogatepass').decode('utf-16', 'replace'))
        return value
    except (ValueError, RecursionError):
        return None


class Wire:
    """JSON-RPC over a child's stdin/stdout, usable from several threads."""

    def __init__(self, command, cwd, env, on_message, jsonrpc=True):
        self.process, self.on_message, self.jsonrpc = _spawn(command, cwd, env), on_message, jsonrpc
        self.lock, self.pen, self.waiting, self.number, self.errors, self.closed, self.finished = threading.Lock(), threading.Lock(), {}, 0, [], False, False
        self.reader, self.listener = threading.Thread(target=self._read, daemon=True), threading.Thread(target=self._drain, daemon=True)
        self.reader.start()
        self.listener.start()
        threading.Thread(target=self._watch, daemon=True).start()

    def _drain(self):
        try:
            for line in self.process.stderr:
                self.errors.append(line.decode('utf-8', 'replace').rstrip())
                del self.errors[:-40]
        except (OSError, ValueError):
            pass

    def _read(self):
        try:
            for line in self.process.stdout:
                message = _json(line)
                if isinstance(message, dict):
                    try:
                        self._take(message)
                    except Exception as error:  # one message of an unknown shape must not silence the tool
                        self.errors.append(f'{type(error).__name__}: {error}')
        except (OSError, ValueError):
            pass
        self._finish()

    def _watch(self):
        """A program the tool has started may hold the pipes open long after the tool itself has died."""
        self.process.wait()
        self.reader.join(.3)
        self._finish(.3)

    def _finish(self, patience=1):
        with self.lock:
            if self.finished:
                return
            self.finished = True
        self.listener.join(patience)  # its last words may come a moment after the end of the output
        self.closed = True
        for box in list(self.waiting.values()):
            box.put({'error': {'message': self.reason()}})
        self.on_message(None)

    def _take(self, message):
        ident = message.get('id')
        if ident is not None and 'method' not in message:
            box = self.waiting.pop(ident, None)
            if box:
                box.put(message)
            return
        self.on_message(message)

    def reason(self):
        text = next((x for x in reversed(self.errors) if x.strip() and not re.match(r'^\s+at ', x)), '')
        return re.sub(r'\x1b\[[0-9;]*m', '', text)[:300] or '工具已退出'

    def write(self, value):
        if self.closed or self.process.poll() is not None:
            self.listener.join(.5)
            raise LinkError('连接已断开：' + self.reason())
        data = (json.dumps({'jsonrpc': '2.0', **value} if self.jsonrpc else value, ensure_ascii=False) + '\n').encode('utf-8', 'replace')
        try:
            with self.pen:
                self.process.stdin.write(data)
                self.process.stdin.flush()
        except (OSError, ValueError) as error:
            raise LinkError('连接已断开：' + self.reason()) from error

    def start(self, method, params):
        box = queue.Queue(1)
        with self.lock:
            self.number += 1
            ident = self.number
            self.waiting[ident] = box
        self.write({'id': ident, 'method': method, 'params': params})
        return box

    def call(self, method, params, timeout=60):
        box = self.start(method, params)
        try:
            answer = box.get(timeout=timeout)
        except queue.Empty:
            raise LinkError('工具没有响应。' + (self.errors[-1][:200] if self.errors else '')) from None
        if 'error' in answer:
            error = answer['error'] or {}
            detail = error.get('data')
            raise LinkError(str(error.get('message') or error) + (f'（{detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)}）'[:300] if detail else ''))
        return answer.get('result') or {}

    def reply(self, ident, result=None, error=None):
        self.write({'id': ident, **({'error': error} if error else {'result': result if result is not None else {}})})

    def notify(self, method, params=None):
        self.write({'method': method, **({'params': params} if params is not None else {})})

    def close(self):
        self.closed = True
        _end(self.process)


# ── what a tool keeps ──
KEPT = Path.home() / '.gemini/antigravity-cli'  # where the Antigravity command line has its conversations, each under its number


def forget(session):
    """What Antigravity keeps of a conversation the editor has held for itself goes: the words and, twice, every picture it was sent, about two megabytes for one chapter. It can close a
    conversation and offers no way to delete it. Only files that carry the number of this very conversation are touched. Whether nothing is left."""
    if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', str(session or '')):
        return True
    there = lambda: [path for place in ('conversations', 'annotations', 'brain') for path in (KEPT / place).glob(session + '*')]
    for _ in range(4):
        for path in there():
            with suppress(OSError):
                shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
        if not there():
            return True
        time.sleep(.3)  # Windows lets go of a file a moment after its program has ended
    return False


def leftovers(root):
    """The same for conversations that were cut off when the editor was closed: their folders below `root` are still there, with the number in them. A day old, because another window may
    be in the middle of one."""
    for folder in root.glob('*-' + '[0-9a-f]' * 32):
        with suppress(OSError):
            if time.time() - folder.stat().st_mtime > 86400:
                note = folder / '.session'
                if not note.is_file() or forget(note.read_text(encoding='utf-8')):
                    shutil.rmtree(folder, ignore_errors=True)


# ── Drivers ──
def _picture(part):
    """(its kind, base64) of a picture in a message: a file, or bytes that lie on no disk and are not put on one."""
    import base64
    import mimetypes
    data = part.get('data')
    return part.get('mime') or 'path' in part and mimetypes.guess_type(part['path'])[0] or 'image/png', base64.b64encode(Path(part['path']).read_bytes() if data is None else data).decode()


class Driver:
    """One conversation with one tool. prompt() blocks until the answer is finished."""
    PATIENCE = 6  # seconds a tool has to end its answer after it was asked to

    def __init__(self, link, emit, *, cwd, studio, rules, model=None, effort=None, native=None, asker=None):
        self.link, self.emit, self.cwd, self.studio, self.rules = link, emit, Path(cwd), studio or {}, rules
        self.bare = not studio  # only words are wanted: no tools at all, and nothing is kept on the tool's side where that is offered
        self.model, self.effort, self.native, self.ask = model, effort, native, asker
        self.stopping, self.fresh, self.models, self.ended = False, False, [], threading.Event()
        self.ended.set()

    def open(self):
        """Start the tool. One that does not come up is not left running."""
        try:
            self._start()
        except BaseException:
            self.close()
            raise

    def connect(self):
        """Find the conversation on the tool's side. Afterwards `fresh` says that it begins there with nothing."""

    def prompt(self, parts):
        self.stopping = False
        self.ended.clear()
        try:
            self.connect()
            if not self.stopping:
                self._answer(parts)
        except LinkError:
            if not self.stopping:
                raise
        finally:
            self.ended.set()

    def stop(self):
        """End the answer that is running. A tool that does not listen is closed; the next message starts it again."""
        self.stopping = True
        if self.ended.is_set():
            return
        threading.Thread(target=self._interrupt, daemon=True).start()  # writing to a deaf tool may block
        if not self.ended.wait(self.PATIENCE):
            self.close()

    def _interrupt(self):
        pass

    def close(self):
        if hasattr(self, 'wire'):
            self.wire.close()

    def lost(self):
        """The words for a tool that is gone. They make the editor start it again."""
        return '连接已断开：' + (self.wire.reason() if hasattr(self, 'wire') else '工具已退出')

    def our_tool(self, name):
        """mcp__studio__create_event, studio.create_event, create_event (studio) … → create_event. Whatever only mentions the word is not ours."""
        text = str(name or '').strip()
        match = re.fullmatch(rf'(?:mcp__)?{MCP}(?:__|[./:_]|\s+)([a-z][a-z0-9_]+)', text) or re.fullmatch(rf'([a-z][a-z0-9_]+)\s*\({MCP}(?: MCP Server)?\)', text)
        known = self.studio.get('tools')
        return match[1] if match and (not known or any(t['name'] == match[1] for t in known())) else None


def _reason(text, other=''):
    """Why a tool asks for permission. In English it is a set phrase of the tool; what it wants stands beside it anyway."""
    return str(text) if wording.chinese(text or '') else other if text else ''


def _wider(given):
    """The room Codex asks for, in words."""
    files = given.get('fileSystem') or {}
    said = ['访问网络'] * bool((given.get('network') or {}).get('enabled')) + [f'{verb} {path}' for key, verb in (('read', '读取'), ('write', '写入')) for path in files.get(key) or []]
    return '\n'.join(said) or json.dumps(given, ensure_ascii=False)[:600]


def _about(given):
    """What a tool asks permission for, in the words the author can judge it by."""
    if not isinstance(given, dict):
        return str(given or '')
    said = next((given[k] for k in ('command', 'CommandLine', 'cmd', 'file_path', 'path', 'Path', 'TargetFile', 'url', 'Url') if given.get(k)), None)
    said = ' '.join(map(str, said)) if isinstance(said, list) else said
    return str(said) if said else json.dumps(given, ensure_ascii=False)[:600] if given else ''


class CodexDriver(Driver):
    # The author's own Codex is set up for other work: its tool servers, connectors, plugins, skills, hooks and memories stay out of here.
    # They would travel with every message and cost allowance, and one of them may be the editor's outside tools, which ask nobody before they delete.
    ALONE = {'features': {k: False for k in ('memories', 'hooks', 'multi_agent', 'goals', 'tool_suggest', 'chronicle', 'computer_use', 'browser_use', 'in_app_browser')},
             'memories': {'use_memories': False, 'generate_memories': False}, 'skills': {'include_instructions': False, 'bundled': {'enabled': False}},
             'agents': {'enabled': False}, 'notify': [], 'developer_instructions': '', 'tool_output_token_limit': 40000}
    # Newer models reach tools through small programs of their own and print only the beginning of an answer: the handbooks were never read.
    WHOLE = {'omit_tools_from': ['code_mode', 'deferred']}
    BUILT_IN = ('cua_repl', 'node_repl')  # tool servers Codex adds by itself
    HANDS = ('shell_tool', 'unified_exec', 'view_image', 'image_generation', 'apps', 'sleep_tool', 'plugins')  # what it could act with

    def _start(self):
        self.done, self.turn, self.thread, self.fetches, self.taken, self.files = queue.Queue(), None, None, [], set(), {}
        self.wire = Wire([*self.link['command'], 'app-server'], self.cwd, environment(self.link.get('env')), self._message, jsonrpc=False)
        self.wire.call('initialize', {'clientInfo': CLIENT, 'capabilities': {'experimentalApi': True}}, 30)
        self.wire.notify('initialized')
        self.models = self._models()

    def _models(self):
        rows, cursor = [], None
        for _ in range(5):
            page = self.wire.call('model/list', {'cursor': cursor} if cursor else {}, 30)
            rows += page.get('data') or []
            cursor = page.get('nextCursor')
            if not cursor:
                break
        return [{'id': m['id'], 'name': m.get('displayName') or m['id'], 'default': bool(m.get('isDefault')), 'note': m.get('description') or '', 'images': 'image' in (m.get('inputModalities') or ['image']),
                 'audio': 'audio' in (m.get('inputModalities') or []), 'efforts': [e['reasoningEffort'] for e in m.get('supportedReasoningEfforts') or []], 'effort': m.get('defaultReasoningEffort')} for m in rows if not m.get('hidden')]

    def account(self):
        got = self.wire.call('account/read', {}, 20)
        return bool(got.get('account')) or not got.get('requiresOpenaiAuth')

    def _configs(self):
        """Settings for one conversation, the fullest first: an older Codex refuses what it does not know."""
        try:
            own = self.wire.call('config/read', {'cwd': str(self.cwd)}, 20).get('config') or {}
        except LinkError:
            own = {}
        others, plugins = own.get('mcp_servers') or {}, own.get('plugins') or {}
        if self.bare:
            least = {'mcp_servers': {name: {'enabled': False} for name in others}, 'project_doc_max_bytes': 0}
            return [{**least, **self.ALONE, 'features': {**self.ALONE['features'], **{k: False for k in self.HANDS}}, 'web_search': 'disabled', 'plugins': {name: {'enabled': False} for name in ('_default', *plugins)},
                     'mcp_servers': {**{name: {'command': 'none', 'enabled': False} for name in self.BUILT_IN if name not in others}, **least['mcp_servers']}}, {**least, **self.ALONE}, least]
        servers = {**{name: {'enabled': False} for name in others}, MCP: {'url': self.studio['url'], 'http_headers': {'Authorization': 'Bearer ' + self.studio['token']}, 'tool_timeout_sec': 1800, 'startup_timeout_sec': 30, 'default_tools_approval_mode': 'approve'}}
        least = {'mcp_servers': servers, 'project_doc_max_bytes': 0}
        alone = {**least, **self.ALONE, 'plugins': {name: {'enabled': False} for name in ('_default', *plugins)}, 'mcp_servers': {**{name: {'command': 'none', 'enabled': False} for name in self.BUILT_IN if name not in others}, **servers, MCP: {**servers[MCP], **self.WHOLE}}}
        sounds = {'apps': {'_default': {'enabled': False}, SOUND: {'enabled': True, 'tools': {name: {'approval_mode': 'approve'} for name in ('sound.generate_audio', 'sound.extend_audio', 'sound.get_audio_result')}}}}
        return [{**alone, **sounds}, alone, least]

    def _open(self, method, params, configs):
        for config in configs:
            try:
                return self.wire.call(method, {**params, 'config': config}, 60)['thread']['id']
            except LinkError as error:
                if config is configs[-1] or not re.search(r'config|apps|approval', str(error), re.I):
                    raise
        return None

    def connect(self):
        if self.thread:
            return
        common, configs = {'cwd': str(self.cwd), 'approvalPolicy': 'on-request', 'approvalsReviewer': 'user', 'sandbox': 'workspace-write', 'baseInstructions': self.rules, **({'model': self.model} if self.model else {})}, self._configs()
        if self.native:
            try:
                self.thread = self._open('thread/resume', {'threadId': self.native, 'excludeTurns': True, **common}, configs)
            except (LinkError, KeyError, TypeError):
                pass  # history cleaned up on that side; the editor still has the old messages
        self.fresh = not self.thread
        if self.fresh:
            alone = {'approvalPolicy': 'never', 'sandbox': 'read-only', 'ephemeral': True, 'environments': []} if self.bare else {}
            self.thread = self._open('thread/start', {**common, 'serviceName': 'student-age-studio', **alone}, configs)
        self.emit({'t': 'native', 'id': self.thread})

    def _answer(self, parts):
        items = []
        for part in parts:
            if part['type'] == 'text':
                items.append({'type': 'text', 'text': part['text'], 'text_elements': []})
            elif part.get('data') is not None:
                items.append({'type': 'image', 'url': 'data:%s;base64,%s' % _picture(part)})
            elif part['type'] in ('image', 'audio'):
                items.append({'type': {'image': 'localImage', 'audio': 'localAudio'}[part['type']], 'path': part['path']})
        while not self.done.empty():
            self.done.get_nowait()
        self.turn, self.failure = None, ''
        started = self.wire.call('turn/start', {'threadId': self.thread, 'input': items, **({'model': self.model} if self.model else {}), **({'effort': self.effort} if self.effort else {})}, 60)
        self.turn = (started.get('turn') or {}).get('id')
        if self.stopping:
            self._interrupt()
        while True:
            turn, error = self.done.get()
            if turn is None or not self.turn or turn == self.turn:  # the late end of an earlier turn is not the end of this one
                break
        self.turn = None
        if error:
            raise LinkError(error)

    def _message(self, message):
        if message is None:
            return self.done.put((None, self.lost()))
        method, p = message.get('method'), message.get('params') or {}
        if message.get('id') is not None:
            return threading.Thread(target=self._request, args=(message['id'], method, p), daemon=True).start()
        if p.get('threadId') and self.thread and p['threadId'] != self.thread:
            return None  # a helper agent's own thread
        if method == 'item/agentMessage/delta':
            self.emit({'t': 'text', 'id': p['itemId'], 'delta': p.get('delta') or ''})
        elif method in ('item/reasoning/summaryTextDelta', 'item/reasoning/textDelta'):
            self.emit({'t': 'think', 'id': p['itemId'], 'delta': p.get('delta') or ''})
        elif method == 'item/reasoning/summaryPartAdded':
            self.emit({'t': 'think', 'id': p['itemId'], 'delta': '\n\n'})
        elif method in ('item/started', 'item/completed'):
            self._item(p.get('item') or {}, method.endswith('completed'))
        elif method == 'turn/plan/updated':
            self.emit({'t': 'plan', 'items': [{'text': s.get('step', ''), 'status': {'completed': 'done', 'inProgress': 'doing'}.get(s.get('status'), 'todo')} for s in p.get('plan') or []]})
        elif method == 'thread/tokenUsage/updated':
            usage = p.get('tokenUsage') or {}
            last = usage.get('last') or {}
            self.emit({'t': 'usage', 'used': last.get('totalTokens') or 0, 'window': usage.get('modelContextWindow') or 0})
        elif method == 'error' and not p.get('willRetry'):
            self.failure = (p.get('error') or {}).get('message') or '未知错误'
        elif method == 'turn/completed':
            turn = p.get('turn') or {}
            self.done.put((turn.get('id'), ((turn.get('error') or {}).get('message') or getattr(self, 'failure', '') or '本次回复未完成') if turn.get('status') == 'failed' else ''))

    def _item(self, item, finished):
        kind, ident = item.get('type'), item.get('id')
        if kind == 'agentMessage' and finished:
            asked = [f"**{q.get('title')}**" + ''.join(f'\n- {o}' for o in q.get('options') or []) for q in item.get('questions') or [] if isinstance(q, dict)]  # asked in passing: the author answers with the next message
            self.emit({'t': 'text', 'id': ident, 'full': '\n\n'.join([*([item['text']] if item.get('text') else []), *asked])})
        elif kind == 'mcpToolCall' and str(item.get('tool')).startswith('sound.') and item.get('server') != MCP:
            result, given = item.get('result') or {}, item.get('arguments') or {}
            bad = finished and (item.get('status') != 'completed' or result.get('isError'))
            why = ((result.get('structuredContent') or {}).get('message') if isinstance(result.get('structuredContent'), dict) else '') or (item.get('error') or {}).get('message', '')
            text = (given.get('caption') or {}).get('description', '') if isinstance(given.get('caption'), dict) else ''
            self.emit({'t': 'tool', 'id': ident, 'name': 'sound', 'input': {'prompt': text, 'seconds': given.get('seconds')}, 'status': 'run' if not finished else 'bad' if bad else 'ok', 'result': why if bad else ''})
            if finished and not bad:
                self.fetches.append(threading.Thread(target=self._sound, args=(result, text), daemon=True))
                self.fetches[-1].start()
        elif kind == 'mcpToolCall':
            result = item.get('result') or {}
            self.emit({'t': 'tool', 'id': ident, 'name': item.get('tool'), 'ours': item.get('server') == MCP, 'title': '' if item.get('server') == MCP else _called(item.get('tool')), 'input': item.get('arguments'), 'status': 'run' if not finished else 'ok' if item.get('status') == 'completed' and not result.get('isError') else 'bad', 'result': _words(result.get('content')) or (item.get('error') or {}).get('message', '')})
        elif kind == 'commandExecution':
            self.emit({'t': 'tool', 'id': ident, 'name': 'command', 'input': {'command': item.get('command')}, 'status': 'run' if not finished else 'ok' if item.get('status') == 'completed' and not item.get('exitCode') else 'bad', 'result': str(item.get('aggregatedOutput') or '')[-2000:]})
        elif kind == 'fileChange':
            self.files[ident] = [c for c in item.get('changes') or [] if isinstance(c, dict)]
            self.emit({'t': 'tool', 'id': ident, 'name': 'files', 'input': {'files': [c.get('path') for c in self.files[ident]]}, 'status': 'run' if not finished else 'ok' if item.get('status') == 'completed' else 'bad', 'result': ''})
        elif kind == 'webSearch':
            self.emit({'t': 'tool', 'id': ident, 'name': 'web', 'input': {'query': item.get('query')}, 'status': 'ok' if finished else 'run', 'result': ''})
        elif kind == 'imageGeneration':
            if not finished:
                self.emit({'t': 'tool', 'id': ident, 'name': 'image', 'input': {}, 'status': 'run', 'result': ''})
            else:
                failure = item.get('failure')
                self.emit({'t': 'tool', 'id': ident, 'name': 'image', 'input': {'prompt': item.get('revisedPrompt') or ''}, 'status': 'bad' if failure else 'ok', 'result': (failure or {}).get('message', '') if isinstance(failure, dict) else ''})
                if item.get('savedPath'):
                    self.emit({'t': 'image', 'id': ident, 'path': item['savedPath'], 'prompt': item.get('revisedPrompt') or ''})

    def _sound(self, result, text):
        """Codex answers with a link that lives for a few minutes and saves nothing itself."""
        import urllib.parse
        for block in result.get('content') or []:
            link = ((block.get('_meta') or {}).get('openai/downloadUrl') or block.get('uri') or '') if isinstance(block, dict) and str(block.get('mimeType', '')).startswith('audio/') else ''
            host = urllib.parse.urlsplit(link).hostname or ''
            if not link.startswith('https://') or not host.endswith('.oaiusercontent.com') or link in self.taken:
                continue
            self.taken.add(link)
            try:
                with urllib.request.urlopen(link, timeout=90, context=secure()) as answer:
                    data = answer.read(SOUND_LIMIT + 1)
            except OSError as error:
                wording.keep(error, '下载生成的音频')
                self.emit({'t': 'note', 'text': f'音频下载失败：{wording.why(error)}。'})
                continue
            tail = {b'RIFF': '.wav', b'OggS': '.ogg', b'fLaC': '.flac'}.get(data[:4]) or ('.mp3' if data[:3] == b'ID3' or data[:1] == b'\xff' and data[1:2] and data[1] & 0xe0 == 0xe0 else '')
            if len(data) > SOUND_LIMIT or not tail:
                self.emit({'t': 'note', 'text': '生成的音频过大，未能保存。' if tail else '生成的音频格式无法识别，未能保存。'})
                continue
            folder = self.cwd / 'generated'
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"音频-{time.strftime('%H%M%S')}-{len(self.taken)}{tail}"
            path.write_bytes(data)
            self.emit({'t': 'audio', 'path': str(path), 'prompt': text})

    def _changed(self, p):
        """The files a change is about, and which of them it would delete."""
        verbs = {'add': '新建', 'delete': '删除', 'update': '修改'}
        kind = lambda c: c['kind'].get('type') if isinstance(c.get('kind'), dict) else c.get('kind')
        return '\n'.join(f"{verbs.get(kind(c), '修改')} {c.get('path')}" for c in self.files.get(p.get('itemId')) or []) or p.get('grantRoot') or ''

    def _request(self, ident, method, p):
        """Codex asks before anything outside its sandbox. The editor's own tools never ask."""
        try:
            if method == 'item/commandExecution/requestApproval':
                choice = self.ask({'title': '运行命令', 'detail': _about(p), 'reason': _reason(p.get('reason'), '该命令超出默认的权限范围。')})
                return self.wire.reply(ident, {'decision': {'allow': 'accept', 'always': 'acceptForSession'}.get(choice, 'decline')})
            if method == 'item/fileChange/requestApproval':
                choice = self.ask({'title': '修改文件', 'detail': self._changed(p), 'reason': _reason(p.get('reason'), '该修改超出默认的权限范围。')})
                return self.wire.reply(ident, {'decision': {'allow': 'accept', 'always': 'acceptForSession'}.get(choice, 'decline')})
            if method == 'item/permissions/requestApproval':
                choice = self.ask({'title': '扩大访问范围', 'detail': _wider(p.get('permissions') or {}), 'reason': _reason(p.get('reason'))})
                return self.wire.reply(ident, {'permissions': (p.get('permissions') or {}) if choice in ('allow', 'always') else {}, 'scope': 'session' if choice == 'always' else 'turn'})
            if method == 'mcpServer/elicitation/request':
                said, named = str(p.get('message') or ''), re.search(r'tool "([^"]+)"', str(p.get('message') or ''))
                choice = 'allow' if p.get('serverName') == MCP else self.ask({'title': '使用外部工具', 'detail': '\n'.join(filter(None, (p.get('serverName'), named and named[1]))) if named and not wording.HAN.search(said) else said or p.get('serverName') or ''})
                return self.wire.reply(ident, {'action': 'accept' if choice in ('allow', 'always') else 'decline', 'content': {} if choice in ('allow', 'always') else None})
            if method == 'item/tool/requestUserInput':
                answers = {}
                for question in p.get('questions') or []:
                    options = [{'id': o.get('label'), 'label': o.get('label'), 'note': o.get('description')} for o in question.get('options') or []]
                    got = self.ask({'title': question.get('question') or question.get('header') or '请选择', 'options': options, 'free': True})
                    answers[question.get('id')] = {'answers': [got] if got else []}
                return self.wire.reply(ident, {'answers': answers})
            self.wire.reply(ident, error={'code': -32601, 'message': 'unsupported'})
        except LinkError:
            pass

    def _interrupt(self):
        if self.turn:
            try:
                self.wire.call('turn/interrupt', {'threadId': self.thread, 'turnId': self.turn}, 10)
            except LinkError:
                pass


def _model(name):
    """The name of a model as its maker writes it. Where the tool chooses by itself there is no name, and that is said in Chinese."""
    own = re.fullmatch(r'(auto|default)(?:\s*\((.*)\))?', str(name), re.I)
    return {'auto': '自动', 'default': '默认'}[own[1].lower()] + (f'（{own[2]}）' if own[2] and own[2].lower() != 'recommended' else '') if own else name


def _called(name):
    """The label of a tool that is not one of ours."""
    return str(name) if wording.HAN.search(str(name or '')) else f'使用工具 {name or ""}'.strip()


def _words(content):
    """The text in a result, whatever else is in there."""
    if isinstance(content, str):
        return content
    return '\n'.join(c if isinstance(c, str) else c.get('text') or '' for c in content or [] if isinstance(c, str) or isinstance(c, dict) and c.get('type') == 'text')


class ClaudeDriver(Driver):
    """The control protocol of the Agent SDK, spoken directly so that nothing has to be installed."""
    # The author's settings are read because an address or a key may stand in there. Skills, plugins, hooks and notes for programming
    # stay out: they cost allowance with every message. Without the search for tools our own are all in view from the start.
    ALONE = ['--disable-slash-commands', '--tools', 'Read,Glob,Grep,Bash,Write,WebSearch,WebFetch,AskUserQuestion']
    WORDS = ['--disable-slash-commands', '--tools', '', '--no-session-persistence']
    # Its own tools under the names the window knows.
    NAMES = {'Bash': 'command', 'Read': 'read', 'Glob': 'search', 'Grep': 'search', 'Write': 'files', 'Edit': 'files', 'MultiEdit': 'files', 'NotebookEdit': 'files', 'WebSearch': 'web', 'WebFetch': 'read_page', 'AskUserQuestion': 'ask_user'}
    TITLES = {'TodoWrite': '更新计划', 'TaskCreate': '更新计划', 'TaskUpdate': '更新计划', 'TaskList': '查看计划', 'TaskGet': '查看计划', 'Task': '分配子任务', 'Agent': '分配子任务', 'BashOutput': '查看命令输出', 'TaskOutput': '查看命令输出', 'Monitor': '查看命令输出',
              'KillShell': '停止命令', 'TaskStop': '停止命令', 'Skill': '使用技能', 'ToolSearch': '查找工具', 'EnterPlanMode': '制定计划', 'ExitPlanMode': '提交计划', 'ListMcpResourcesTool': '查看外部资源', 'ReadMcpResourceTool': '读取外部资源'}
    SETTINGS = {'disableAllHooks': True, 'claudeMdExcludes': ['**'], 'autoMemoryEnabled': False, 'includeGitInstructions': False, 'attribution': {'commit': '', 'pr': ''}}

    def _start(self):
        config = self.cwd / '.studio-mcp.json'
        config.write_text(json.dumps({'mcpServers': {} if self.bare else {MCP: {'type': 'http', 'url': self.studio['url'], 'headers': {'Authorization': 'Bearer ' + self.studio['token']}, 'timeout': 1800000}}}), encoding='utf-8')
        if not WINDOWS:
            config.chmod(0o600)
        rules, settings = self.cwd / '.studio-rules.md', self.cwd / '.studio-settings.json'
        rules.write_text(self.rules, encoding='utf-8')
        settings.write_text(json.dumps(self.SETTINGS), encoding='utf-8')  # as a file: quotation marks do not survive every way through cmd
        # The author's own settings may switch the questions off or allow whole groups of commands; in here every command is asked about.
        command = [*self.link['command'], '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--include-partial-messages', '--permission-prompt-tool', 'stdio', '--permission-mode', 'default', '--strict-mcp-config', '--mcp-config', str(config),
                   '--system-prompt-file', str(rules), *([] if self.bare else ['--allowedTools', f'mcp__{MCP},Read,Glob,Grep,WebSearch,WebFetch']), '--setting-sources', 'user']
        if self.model and self.model != 'default':
            command += ['--model', self.model]
        if self.effort:
            command += ['--effort', self.effort]
        env = environment({'CLAUDE_CODE_ENTRYPOINT': 'student-age-studio', 'MCP_TOOL_TIMEOUT': '1800000', **(self.link.get('env') or {})}, drop=('CLAUDECODE', 'CLAUDE_CODE_SSE', 'CLAUDE_CODE_CHILD', 'CLAUDE_CODE_SESSION'))
        alone = [*(self.WORDS if self.bare else self.ALONE), '--settings', str(settings)]
        while True:
            self.done, self.blocks, self.spoken, self.waiting, self.number, self.tools = queue.Queue(), {}, set(), {}, 0, {}
            self.wire = Wire([*command, *alone, *(['--resume', self.native] if self.native else [])], self.cwd, env, self._message, jsonrpc=False)
            try:
                got = self._control({'subtype': 'initialize'}, 40)
                break
            except LinkError as error:
                said = '\n'.join([str(error), *self.wire.errors])
                if alone and re.search(r'unknown (option|argument)', said, re.I):  # an older Claude Code
                    alone = []
                elif self.native and re.search(r'no conversation|session', said, re.I):  # that conversation is gone on its side; the editor still has the messages
                    self.native = None
                else:
                    raise
                self.wire.close()
        self.fresh, self.info = not self.native, got
        self.models = [{'id': m['value'], 'name': '默认' if m['value'] == 'default' else m.get('displayName') or m['value'], 'resolved': m.get('resolvedModel') or '', 'default': m['value'] == 'default', 'note': m.get('description') or '', 'images': True,
                        'efforts': m.get('supportedEffortLevels') or []} for m in got.get('models') or []]

    def account(self):
        a = self.info.get('account') or {}
        return a.get('apiProvider') not in (None, 'firstParty') or a.get('tokenSource') not in (None, 'none') or bool(a.get('email') or a.get('apiKeySource') not in (None, 'none'))

    def _control(self, request, timeout=30):
        self.number += 1
        ident, box = f'studio-{self.number}', queue.Queue(1)
        self.waiting[ident] = box
        self.wire.write({'type': 'control_request', 'request_id': ident, 'request': request})
        try:
            got = box.get(timeout=timeout)
        except queue.Empty:
            raise LinkError('Claude Code 没有响应。' + (self.wire.errors[-1][:200] if self.wire.errors else '')) from None
        if got.get('subtype') == 'error':
            raise LinkError(str(got.get('error') or '请求失败'))
        return got.get('response') or {}

    def _answer(self, parts):
        content = []
        for part in parts:
            if part['type'] == 'text':
                content.append({'type': 'text', 'text': part['text']})
            elif part['type'] == 'image':
                kind, data = _picture(part)
                content.append({'type': 'image', 'source': {'type': 'base64', 'media_type': kind, 'data': data}})
        while not self.done.empty():
            self.done.get_nowait()
        self.fresh = False
        self.wire.write({'type': 'user', 'message': {'role': 'user', 'content': content}, 'parent_tool_use_id': None, 'session_id': self.native or ''})
        if self.stopping:
            self._interrupt()
        error = self.done.get()
        if error:
            raise LinkError(error)

    def _message(self, m):
        if m is None:
            for box in list(self.waiting.values()):
                box.put({'subtype': 'error', 'error': self.lost()[6:]})
            return self.done.put(self.lost())
        kind = m.get('type')
        if kind == 'control_response':
            got = m.get('response') or {}
            box = self.waiting.pop(got.get('request_id'), None)
            return box.put(got) if box else None
        if kind == 'control_request':
            return threading.Thread(target=self._request, args=(m.get('request_id'), m.get('request') or {}), daemon=True).start()
        if m.get('parent_tool_use_id'):
            return None
        said = m.get('message') if isinstance(m.get('message'), dict) else {}
        blocks = [b for b in said.get('content') or [] if isinstance(b, dict)] if isinstance(said.get('content'), list) else []
        if kind == 'system' and m.get('subtype') == 'init' and m.get('session_id'):
            self.native = m['session_id']
            self.emit({'t': 'native', 'id': self.native})
        elif kind == 'stream_event':
            self._stream(m.get('event') or {})
        elif kind == 'assistant':
            for index, block in enumerate(blocks):
                if block.get('type') == 'text' and block.get('text') and said.get('id') not in self.spoken:
                    self.emit({'t': 'text', 'id': f"{said.get('id')}-whole-{index}", 'full': block['text']})  # it did not come in pieces before
                if block.get('type') == 'tool_use':
                    self.tools[block['id']] = block
                    ours = self.our_tool(block.get('name'))
                    self.emit({'t': 'tool', 'id': block['id'], **self._name(ours, block.get('name')), 'input': block.get('input'), 'status': 'run', 'result': ''})
                    if block.get('name') == 'TodoWrite':
                        self.emit({'t': 'plan', 'items': [{'text': x.get('content', ''), 'status': {'completed': 'done', 'in_progress': 'doing'}.get(x.get('status'), 'todo')} for x in (block.get('input') or {}).get('todos') or []]})
        elif kind == 'user':
            for block in blocks:
                if block.get('type') == 'tool_result':
                    use = self.tools.pop(block.get('tool_use_id'), {})
                    ours = self.our_tool(use.get('name'))
                    self.emit({'t': 'tool', 'id': block.get('tool_use_id'), **self._name(ours, use.get('name') or ''), 'input': use.get('input'), 'status': 'bad' if block.get('is_error') else 'ok', 'result': _words(block.get('content'))})
        elif kind == 'rate_limit_event':
            info = m.get('rate_limit_info') or {}
            if info.get('utilization') is not None:
                name = {'five_hour': '5 小时', 'seven_day': '每周', 'seven_day_opus': '每周（Opus）', 'seven_day_sonnet': '每周（Sonnet）'}.get(info.get('rateLimitType'), '本期')
                self.limits = {**getattr(self, 'limits', {}), name: _left(name, float(info['utilization']) * (100 if float(info['utilization']) <= 1 else 1), info.get('resetsAt'))}
                self.emit({'t': 'quota', 'rows': list(self.limits.values())})
        elif kind == 'result':
            usage = m.get('usage') or {}
            window = max([v.get('contextWindow') or 0 for v in (m.get('modelUsage') or {}).values()] or [0])
            self.emit({'t': 'usage', 'used': sum(usage.get(k) or 0 for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens', 'output_tokens')), 'window': window})
            bad = m.get('is_error') or str(m.get('subtype') or '').startswith('error')
            self.done.put(str(m.get('result') or '; '.join(m.get('errors') or []) or m.get('subtype') or '本次回复未完成')[:600] if bad else '')

    def _name(self, ours, name):
        return {'name': ours or self.NAMES.get(name, name), 'ours': bool(ours), 'title': '' if ours else self.TITLES.get(name) or _called(name)}

    def _stream(self, event):
        kind, index = event.get('type'), event.get('index')
        if kind == 'message_start':
            self.message = (event.get('message') or {}).get('id') or uuid.uuid4().hex
        elif kind == 'content_block_start':
            self.blocks[index] = f"{getattr(self, 'message', '')}-{index}"
        elif kind == 'content_block_delta':
            delta = event.get('delta') or {}
            if delta.get('type') == 'text_delta':
                self.spoken.add(getattr(self, 'message', ''))
                self.emit({'t': 'text', 'id': self.blocks.get(index, str(index)), 'delta': delta.get('text') or ''})
            elif delta.get('type') == 'thinking_delta':
                self.emit({'t': 'think', 'id': self.blocks.get(index, str(index)), 'delta': delta.get('thinking') or ''})

    def _request(self, ident, request):
        answer = {}
        if request.get('subtype') == 'can_use_tool':
            name, given = request.get('tool_name'), request.get('input') or {}
            if self.our_tool(name):
                answer = {'behavior': 'allow', 'updatedInput': given}
            elif name == 'AskUserQuestion':
                answers = {}
                for q in given.get('questions') or []:
                    answers[q.get('question')] = self.ask({'title': q.get('question'), 'options': [{'id': o.get('label'), 'label': o.get('label'), 'note': o.get('description')} for o in q.get('options') or []], 'free': True}) or ''
                answer = {'behavior': 'allow', 'updatedInput': {**given, 'answers': answers}}
            else:
                # Its own "always" would cover every command that begins alike. The editor remembers the exact one instead.
                choice = self.ask({'title': {'Bash': '运行命令', 'Write': '写入文件', 'Edit': '修改文件'}.get(name) or self.TITLES.get(name) or _called(name), 'detail': _about(given), 'reason': _reason(given.get('description'))})
                answer = {'behavior': 'allow', 'updatedInput': given} if choice in ('allow', 'always') else {'behavior': 'deny', 'message': '用户未允许该操作。'}
        try:
            self.wire.write({'type': 'control_response', 'response': {'subtype': 'success', 'request_id': ident, 'response': answer}})
        except LinkError:
            pass

    def _interrupt(self):
        try:
            self._control({'subtype': 'interrupt'}, 8)
        except LinkError:
            pass

    def close(self):
        super().close()
        for name in ('.studio-mcp.json', '.studio-rules.md', '.studio-settings.json'):
            try:
                (self.cwd / name).unlink()
            except OSError:
                pass


class AcpDriver(Driver):
    """Agent Client Protocol v1: Antigravity, DeepSeek Harness, Gemini CLI, OpenCode and the rest."""
    ASKS = {'execute': '运行命令', 'edit': '修改文件', 'delete': '删除文件', 'move': '移动文件', 'read': '读取文件', 'search': '搜索文件', 'fetch': '访问网页'}

    def _start(self):
        self.session, self.sent_rules, self.calls, self.over, self.flow, self.quiet = None, False, {}, {}, None, False
        self.model_option, self.effort_option, self.current = None, None, None
        self.wire = Wire(self.link['command'], self.cwd, environment(self.link.get('env')), self._message)
        self.info = self.wire.call('initialize', {'protocolVersion': 1, 'clientInfo': CLIENT, 'clientCapabilities': {'fs': {'readTextFile': False, 'writeTextFile': False}, 'terminal': False}}, 45)
        self.can = self.info.get('agentCapabilities') or {}

    def _servers(self):
        if self.bare:
            return []
        http = (self.can.get('mcpCapabilities') or self.can.get('mcp_capabilities') or {}).get('http')
        if http:
            return [{'type': 'http', 'name': MCP, 'url': self.studio['url'], 'headers': [{'name': 'Authorization', 'value': 'Bearer ' + self.studio['token']}]}]
        command, *args = self.studio['stdio']
        return [{'name': MCP, 'command': command, 'args': args, 'env': [{'name': k, 'value': v} for k, v in self.studio['env'].items()]}]

    def connect(self):
        if self.session:
            return
        params = {'cwd': str(self.cwd), 'mcpServers': self._servers()}
        # Our text in place of the tool's own instructions for programmers where that is offered, next to them elsewhere.
        own = (((self.can.get('_meta') or {}).get('antigravity') or {}).get('systemPrompt') or {})
        standard = (self.can.get('sessionCapabilities') or {}).get('systemPrompt')
        if own.get('override') or own.get('append'):
            params['_meta'] = {'antigravity': {'systemPrompt': {'override' if own.get('override') else 'append': self.rules}}}
            self.sent_rules = True
        elif isinstance(standard, dict):
            mode = 'override' if isinstance(standard.get('mode'), dict) and standard['mode'].get('override') is not None else 'append'
            params['systemPrompt'] = {'mode': mode, 'content': [{'type': 'text', 'text': self.rules}]}
            self.sent_rules = True
        got = None
        if self.native:
            abilities = self.can.get('sessionCapabilities') or {}
            for method, able in (('session/resume', 'resume' in abilities), ('session/load', self.can.get('loadSession'))):
                if able and got is None:
                    self.quiet = True  # a loaded session replays its history; the editor already shows it
                    try:
                        got = self.wire.call(method, {**params, 'sessionId': self.native}, 90)
                        self.session = self.native
                        self.sent_rules = True
                    except LinkError:
                        got = None
                    self.quiet = False
        self.fresh = got is None
        if got is None:
            try:
                got = self.wire.call('session/new', params, 90)
            except LinkError as error:
                if re.search(r'auth|login|sign.?in|credential|登录', str(error), re.I):
                    raise LinkError(f'{self.link["name"]} 尚未登录。请先打开该工具完成登录。') from error
                raise
            if not got.get('sessionId'):
                raise LinkError(f'{self.link["name"]} 没有返回会话编号，无法开始对话。')
            self.session = got['sessionId']
            if self.bare and self._keeps():
                (self.cwd / '.session').write_text(self.session, encoding='utf-8')
            self.emit({'t': 'native', 'id': self.session})
        self._options(got)
        if self.model and self.model != self.current:
            self._choose('model', self.model)
        if self.effort:
            self._choose('thought_level', self.effort)

    def _options(self, got):
        """Two generations of the protocol: configOptions (current) and models (earlier)."""
        able = self.can.get('promptCapabilities') or {}
        row = lambda ident, name, note: {'id': ident, 'name': _model(name or ident), 'note': note or '', 'default': ident == self.current, 'images': bool(able.get('image')), 'audio': bool(able.get('audio')), 'efforts': []}
        for option in got.get('configOptions') or []:
            values = []
            for o in option.get('options') or []:  # single choices, or groups of them under the name of their maker
                inner = o.get('options') if isinstance(o.get('options'), list) else None
                values += [{**v, 'name': f"{o['name']} / {v.get('name') or v['value']}" if o.get('name') and not str(v.get('name') or '').startswith(str(o['name'])) else v.get('name')} for v in inner] if inner is not None else [o]
            if option.get('category') == 'model' or option.get('id') == 'model':
                self.model_option, self.current = option['id'], option.get('currentValue')
                self.models = [row(v['value'], v.get('name'), v.get('description')) for v in values]
            elif option.get('category') == 'thought_level':
                self.effort_option = (option['id'], [v['value'] for v in values], option.get('currentValue'))
        if got.get('models') and not self.model_option:
            self.current = got['models'].get('currentModelId')
            self.models = [row(m['modelId'], m.get('name'), m.get('description')) for m in got['models'].get('availableModels') or []]
        if self.effort_option:
            for m in self.models:
                m['efforts'], m['effort'] = self.effort_option[1], self.effort_option[2]

    def _choose(self, what, value):
        try:
            if what == 'model' and not self.model_option:
                self.wire.call('session/set_model', {'sessionId': self.session, 'modelId': value}, 30)
            else:
                option = self.model_option if what == 'model' else self.effort_option and self.effort_option[0]
                if option:
                    got = self.wire.call('session/set_config_option', {'sessionId': self.session, 'configId': option, 'value': value}, 30)
                    if got.get('configOptions'):
                        self._options(got)
            if what == 'model':
                self.current = value
        except LinkError as error:
            self.emit({'t': 'note', 'text': f'未能切换到所选的{"模型" if what == "model" else "思考强度"}：{error}'})

    def _answer(self, parts):
        import base64
        import mimetypes
        blocks, able = [], self.can.get('promptCapabilities') or {}
        if not able.get('image') and any(part.get('data') is not None for part in parts):  # there is no file one could lead the tool to instead, and whoever asks must not believe that it was seen
            raise LinkError(f'{self.link["name"]} 不支持图片。')
        if not self.sent_rules:
            blocks.append({'type': 'text', 'text': '以下是本次工作的说明，请始终遵守，不必复述。\n\n' + self.rules + '\n\n以下是用户的消息。'})
            self.sent_rules = True
        for part in parts:
            if part['type'] == 'text':
                blocks.append({'type': 'text', 'text': part['text']})
            elif part.get('data') is not None:
                kind, data = _picture(part)
                blocks.append({'type': 'image', 'mimeType': kind, 'data': data})
            elif part['type'] in ('image', 'audio'):
                if able.get(part['type']):
                    blocks.append({'type': part['type'], 'mimeType': {'.wav': 'audio/wav', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.ogg': 'audio/ogg', '.flac': 'audio/flac'}.get(Path(part['path']).suffix.lower()) or mimetypes.guess_type(part['path'])[0] or ('image/png' if part['type'] == 'image' else 'audio/mpeg'), 'data': base64.b64encode(Path(part['path']).read_bytes()).decode()})
                else:
                    blocks.append({'type': 'resource_link', 'uri': Path(part['path']).as_uri(), 'name': Path(part['path']).name})
        self.flow, self.fresh = None, False  # this answer is a text of its own
        box = self.wire.start('session/prompt', {'sessionId': self.session, 'prompt': blocks})
        if self.stopping:
            self._interrupt()
        answer = box.get()
        if 'error' in answer:
            error = answer['error'] or {}
            detail = error.get('data')
            raise LinkError(str(error.get('message') or error) + (f'：{detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)}'[:300] if detail else ''))
        reason = (answer.get('result') or {}).get('stopReason')
        if reason in ('max_tokens', 'max_turn_requests', 'refusal'):
            self.emit({'t': 'note', 'text': {'max_tokens': '回复达到长度上限，已提前结束。', 'max_turn_requests': '本轮操作次数达到上限，可继续发送消息接着做。', 'refusal': '模型拒绝了该请求。'}[reason]})

    def _message(self, message):
        if message is None:
            return None
        method, p = message.get('method'), message.get('params') or {}
        if message.get('id') is not None:
            return threading.Thread(target=self._request, args=(message['id'], method, p), daemon=True).start()
        if method != 'session/update' or self.quiet:
            return None
        u = p.get('update') or {}
        kind = u.get('sessionUpdate')
        if kind in ('agent_message_chunk', 'agent_thought_chunk'):
            content, base = u.get('content') or {}, 't' if kind == 'agent_message_chunk' else 'h'
            if content.get('type') == 'text':
                if not self.flow or self.flow[0] != base:
                    self.flow = (base, uuid.uuid4().hex)
                self.emit({'t': 'text' if base == 't' else 'think', 'id': u.get('messageId') or self.flow[1], 'delta': content.get('text') or ''})
            elif content.get('type') == 'image':
                self._picture(content)
        elif kind in ('tool_call', 'tool_call_update'):
            self.flow = None
            self._tool(u)
        elif kind == 'plan':
            self.emit({'t': 'plan', 'items': [{'text': e.get('content', ''), 'status': {'completed': 'done', 'in_progress': 'doing'}.get(e.get('status'), 'todo')} for e in u.get('entries') or []]})
        elif kind == 'usage_update':
            self.emit({'t': 'usage', 'used': u.get('used') or 0, 'window': u.get('size') or 0})
        elif kind == 'config_option_update' and u.get('configOptions'):
            self._options(u)

    def _tool(self, u):
        ident = u.get('toolCallId')
        if ident in self.over:
            if u.get('status') in (None, self.over[ident]):
                return None  # a remark on something that is already finished
            self.over.pop(ident)
        call = self.calls.setdefault(ident, {'title': '', 'input': None, 'result': '', 'kind': '', 'places': []})
        call['title'] = u.get('title') or call['title']
        call['kind'] = u.get('kind') or call['kind']
        call['input'] = u.get('rawInput') if u.get('rawInput') not in (None, {}) else call['input']
        call['places'] = [str(x.get('path')) for x in u.get('locations') or [] if isinstance(x, dict) and x.get('path')] or call['places']
        texts = []
        for c in u.get('content') or []:
            inner = c.get('content') if isinstance(c, dict) and c.get('type') == 'content' else None
            if isinstance(inner, dict) and inner.get('type') == 'text':
                texts.append(inner.get('text') or '')
            elif isinstance(inner, dict) and inner.get('type') == 'image' and u.get('status') == 'completed':
                self._picture(inner)
        if texts:
            call['result'] = '\n'.join(texts)
        elif u.get('rawOutput') is not None:
            call['result'] = u['rawOutput'] if isinstance(u['rawOutput'], str) else json.dumps(u['rawOutput'], ensure_ascii=False)
        given = call['input'] if isinstance(call['input'], dict) else {}
        wrapped = (given.get('ServerName') or given.get('server_name')) == MCP
        ours = (given.get('ToolName') or given.get('tool_name')) if wrapped else self.our_tool(call['title'])
        if wrapped:
            inner = given.get('Arguments', given.get('arguments')) or {}
            try:
                given = json.loads(inner) if isinstance(inner, str) else inner
            except ValueError:
                given = {}
        if call['kind'] == 'read' and f'/{MCP}/' in str(given.get('Path') or given.get('path') or call['title']):
            return self.calls.pop(ident, None) if u.get('status') in ('completed', 'failed') else None  # reading how one of our tools works
        name = ours or {'execute': 'command', 'edit': 'files', 'delete': 'files', 'move': 'files', 'search': 'search', 'fetch': 'web', 'read': 'read'}.get(call['kind']) or call['title']
        status = {'completed': 'ok', 'failed': 'bad'}.get(u.get('status'), 'run')
        for place in call['places']:
            if status == 'ok' and re.search(r'\.(png|jpe?g|webp)$', place, re.I) and call['kind'] not in ('read', 'search') and re.search(r'image|图', call['title'], re.I):
                self.emit({'t': 'image', 'id': ident, 'path': place, 'prompt': str(given.get('Prompt') or given.get('prompt') or '')})
        self.emit({'t': 'tool', 'id': ident, 'name': name, 'ours': bool(ours), 'title': '' if ours else {'think': '整理思路', 'switch_mode': '切换模式'}.get(call['kind']) or _called(call['title']), 'input': given, 'status': status, 'result': str(call['result'])})
        if status != 'run':
            self.calls.pop(ident, None)
            self.over[ident] = u['status']
        return None

    def _picture(self, content):
        """A picture given inline: keep it as a file so that the editor can import it."""
        import base64
        place = content.get('uri') or ''
        if place.startswith('file:'):
            return self.emit({'t': 'image', 'id': uuid.uuid4().hex, 'path': urllib.request.url2pathname(place[7:]), 'prompt': ''})
        if content.get('data'):
            folder = self.cwd / 'generated'
            folder.mkdir(exist_ok=True)
            path = folder / (uuid.uuid4().hex + {'image/jpeg': '.jpg', 'image/webp': '.webp'}.get(content.get('mimeType'), '.png'))
            path.write_bytes(base64.b64decode(content['data']))
            self.emit({'t': 'image', 'id': path.stem, 'path': str(path), 'prompt': ''})
        return None

    def _request(self, ident, method, p):
        try:
            if method != 'session/request_permission':
                return self.wire.reply(ident, error={'code': -32601, 'message': 'Method not found'})
            options, call = p.get('options') or [], p.get('toolCall') or {}
            known = self.calls.get(call.get('toolCallId')) or {}
            title, kind, given = str(call.get('title') or known.get('title') or ''), call.get('kind') or known.get('kind'), call.get('rawInput') or known.get('input') or {}
            server = (given.get('ServerName') or given.get('server_name')) if isinstance(given, dict) else None
            ours = server == MCP or bool(self.our_tool(title)) and (kind != 'execute' or title.startswith('mcp__'))
            places = [str(x.get('path')) for x in call.get('locations') or [] if isinstance(x, dict) and x.get('path')] or known.get('places') or []
            asked = self.ASKS.get(kind) or self.ASKS.get({'bash': 'execute', 'shell': 'execute', 'write': 'edit'}.get(title.lower()))
            about = ('删除 ' if kind == 'delete' and places else '') + (_about(given) or '\n'.join(places))
            # The tool's own title is English. Where it is more than a name it stays in sight: it may be the only place that says what is removed.
            if asked and title not in about and (' ' in title or not about):
                about = '\n'.join(filter(None, (title, about)))
            choice = 'always' if ours else self.ask({'title': asked or _called(title), 'detail': about})
            wanted = {'always': ('allow_always', 'allow_once'), 'allow': ('allow_once', 'allow_always')}.get(choice, ('reject_once', 'reject_always'))
            option = next((o for w in wanted for o in options if o.get('kind') == w), None)
            self.wire.reply(ident, {'outcome': {'outcome': 'selected', 'optionId': option['optionId']} if option else {'outcome': 'cancelled'}})
        except LinkError:
            pass
        return None

    def _interrupt(self):
        if self.session:
            try:
                self.wire.notify('session/cancel', {'sessionId': self.session})
            except LinkError:
                pass

    def _keeps(self):
        """Whether this is Antigravity, which keeps a conversation although it was closed."""
        return 'antigravity' in ((getattr(self, 'can', None) or {}).get('_meta') or {})

    def close(self):
        """A conversation that was only about words is not left behind in the tool's own list, nor are its pictures on the disk."""
        held = getattr(self, 'session', None) if self.bare and self._keeps() else None
        able = (getattr(self, 'can', None) or {}).get('sessionCapabilities') or {}
        way = next((m for m in ('delete', 'close') if m in able), None)
        if self.bare and way and getattr(self, 'session', None) and not self.wire.closed:
            try:
                self.wire.call('session/' + way, {'sessionId': self.session}, 3)
            except LinkError:
                pass
            self.session = None
        self.left = bool(held)  # whether something of it is still on the disk: then the folder with its number stays, and it goes at a later start
        super().close()
        self.left = not forget(held)


class ApiDriver(Driver):
    """A plain model API. There is no agent on the other side, so the tool loop runs here."""
    ROUNDS, TRIES = 200, 3  # requests in one answer: whole chapters are written by the editor, not in here; useless ones in a row. What a request costs is not known here: before these two only the stop button or the service ends an answer

    def _start(self):
        self.messages, self.news, self.response = self.link.get('history') or [], None, None
        self.base = str(self.link['url']).rstrip('/')
        self.headers = {'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + self.link['key']} if self.link.get('key') else {}), **(self.link.get('headers') or {})}
        self.fresh = not self.messages

    def list_models(self):
        with self._ask('/models') as answer:
            text = answer.read().decode('utf-8', 'replace')
        got = _json(text)
        rows = got.get('data') if isinstance(got, dict) else got if isinstance(got, list) else None
        if not isinstance(rows, list):
            raise LinkError(_complaint(got) or '该地址没有返回模型列表，请检查接口地址，或手动填写模型名称。')
        rows = [{**m, 'id': str(m['id'])} for m in rows if isinstance(m, dict) and m.get('id')]
        return [{'id': m['id'], 'name': m.get('name') or m['id'], 'images': True, 'efforts': []} for m in rows if not re.search(r'embed|rerank|whisper|tts|moderation|dall-e|image-\d|speech', m['id'])]

    def _ask(self, path, body=None, timeout=600):
        import http.client
        try:
            request = urllib.request.Request(self.base + path, data=json.dumps(body, ensure_ascii=False).encode('utf-8', 'replace') if body is not None else None, headers=self.headers)
            return urllib.request.urlopen(request, timeout=timeout, context=secure())
        except urllib.error.HTTPError as error:
            text = error.read().decode('utf-8', 'replace')
            raise LinkError({401: '接口密钥无效或已过期', 402: '账户余额不足', 403: '没有访问该模型的权限', 404: '接口地址或模型名称不正确', 429: '请求过于频繁或额度已用完'}.get(error.code, f'接口返回错误 {error.code}') + f'：{(_complaint(_json(text)) or text)[:300]}') from None
        except (OSError, ValueError, http.client.HTTPException) as error:
            wording.keep(error, '连接模型接口')
            raise LinkError(f'无法连接到 {self.base}：{wording.why(error)}。') from error

    def _answer(self, parts):
        content = []
        for part in parts:
            if part['type'] == 'text':
                content.append({'type': 'text', 'text': part['text']})
            elif part['type'] == 'image':
                content.append({'type': 'image_url', 'image_url': {'url': 'data:%s;base64,%s' % _picture(part)}})
        self.fresh, start, wasted = False, len(self.messages), 0
        self.messages.append({'role': 'user', 'content': content if any(c['type'] != 'text' for c in content) else '\n\n'.join(c['text'] for c in content)})
        tools = [{'type': 'function', 'function': {'name': t['name'], 'description': t['description'], 'parameters': t['inputSchema']}} for t in (self.studio.get('tools') or list)()]
        try:
            for _ in range(self.ROUNDS):
                reply, end = self._round(tools)
                if reply['content'] or reply.get('tool_calls'):
                    self.messages.append(reply)
                if not reply.get('tool_calls'):
                    if end == 'length':
                        self.emit({'t': 'note', 'text': '回复达到长度上限，已提前结束。'})
                    return self._mend(start) if self.stopping else None
                bad = 0
                for call in reply['tool_calls']:
                    bad += self._carry_out(call, end)
                wasted = wasted + 1 if bad == len(reply['tool_calls']) else 0
                if self.stopping or wasted >= self.TRIES:
                    if not self.stopping:
                        self.emit({'t': 'note', 'text': '模型连续多次提交了无效的操作，已停止。'})
                    return self._mend(start)
                self._trim()
            self._mend(start)
            self.emit({'t': 'note', 'text': '本轮操作次数达到上限，可继续发送消息接着做。'})
        except BaseException:
            self._mend(start)
            raise

    def _mend(self, start):
        """After a stop or an error: what was said and done stays known, in a form the services accept. A tool call needs
        its result and a question its answer; a question that brought nothing at all is taken back."""
        if len(self.messages) == start + 1:
            del self.messages[start:]
            return
        last = max(n for n, m in enumerate(self.messages) if m['role'] != 'tool')
        done = {m.get('tool_call_id') for m in self.messages[last + 1:]}
        self.messages += [{'role': 'tool', 'tool_call_id': c['id'], 'content': '（没有执行）'} for c in self.messages[last].get('tool_calls') or [] if c['id'] not in done]
        if self.messages[-1]['role'] == 'tool':
            self.messages.append({'role': 'assistant', 'content': '（回复到此中断。）'})

    def _carry_out(self, call, end):
        """One tool call and its result. Returns whether it was no use at all."""
        name, useless = call['function']['name'], False
        given = _json(call['function'].get('arguments') or '{}')
        if not isinstance(given, dict):
            call['function']['arguments'], given = '{}', None  # it goes back to the service with the next request, which reads it
        self.emit({'t': 'tool', 'id': call['id'], 'name': name, 'ours': True, 'input': given, 'status': 'run', 'result': ''})
        if self.stopping:
            text, bad = '用户已停止。', True
        elif given is None:
            text, bad, useless = '内容超过单次回复的长度上限，没有执行。请分几次提交，每次少写一些。' if end == 'length' else '参数不是有效的 JSON，请重新调用。', True, True
        else:
            try:
                text, bad = self.studio['call'](name, given)
            except Exception as error:  # a name the model has made up, for example
                wording.keep(error, f'AI 助手：{name}')
                text, bad, useless = wording.told(error, '工具未能执行，请检查名称与参数。'), True, True
        self.emit({'t': 'tool', 'id': call['id'], 'name': name, 'ours': True, 'input': given, 'status': 'bad' if bad else 'ok', 'result': text})
        self.messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': text or '（没有内容）'})
        return useless

    def _trim(self, limit=900_000):
        """Old tool results are the bulk of a long conversation; the model can always read them again."""
        size = sum(len(json.dumps(m, ensure_ascii=False)) for m in self.messages)
        for m in self.messages[:-12]:
            if size <= limit:
                return
            if m['role'] == 'tool' and len(m['content']) > 400:
                size -= len(m['content']) - 60
                m['content'] = '（较早的结果已省略，需要时重新读取。）'

    def _listen(self, body, news):
        """Runs on a thread of its own: reading cannot be interrupted, so the answer waits at a queue instead."""
        import http.client
        try:
            self.response = response = self._ask('/chat/completions', body)
            with response:
                for raw in response:
                    if self.news is not news:
                        return None  # stopped; closing hangs up
                    news.put(('line', raw))
            news.put(('end', None))
        except LinkError as error:
            news.put(('error', error))
        except (OSError, ValueError, AttributeError, http.client.HTTPException) as error:
            news.put(('cut', error))
        return None

    def _round(self, tools):
        """One request. Returns the reply as the service wants it back, and how it ended: stop, length, broken …"""
        ident, text, thought, calls, other, end, whole = uuid.uuid4().hex, [], [], {}, [], '', False
        body = {'model': self.model, 'messages': [{'role': 'system', 'content': self.rules}, *self.messages], **({'tools': tools} if tools else {}), 'stream': True, **({'reasoning_effort': self.effort} if self.effort else {})}
        self.news = news = queue.Queue()
        threading.Thread(target=self._listen, args=(body, news), daemon=True).start()

        def take(chunk):
            nonlocal end
            if not isinstance(chunk, dict):
                return
            if _complaint(chunk):
                raise LinkError(_complaint(chunk)[:300])
            if isinstance(chunk.get('usage'), dict):
                self.emit({'t': 'usage', 'used': chunk['usage'].get('total_tokens') or 0, 'window': 0})
            for choice in chunk.get('choices') or []:
                if not isinstance(choice, dict):
                    continue
                end = choice.get('finish_reason') or end
                delta = choice.get('delta') or choice.get('message') or {}
                think, said = delta.get('reasoning_content') or delta.get('reasoning'), delta.get('content')
                if isinstance(said, list):  # parts, as some services send them
                    think = think or ''.join(str(t.get('text') or '') for p in said if isinstance(p, dict) and p.get('type') == 'thinking' for t in p.get('thinking') or [] if isinstance(t, dict))
                    said = ''.join(str(p.get('text') or '') for p in said if isinstance(p, dict) and p.get('type') == 'text')
                if isinstance(think, str) and think:
                    thought.append(think)
                    self.emit({'t': 'think', 'id': ident + '-h', 'delta': think})
                if isinstance(said, str) and said:
                    text.append(said)
                    self.emit({'t': 'text', 'id': ident, 'delta': said})
                for c in delta.get('tool_calls') or []:
                    if not isinstance(c, dict):
                        continue
                    slot = calls.setdefault(c['index'] if c.get('index') is not None else len(calls), {'id': '', 'type': 'function', 'function': {'name': '', 'arguments': ''}})
                    slot['id'] = c.get('id') or slot['id']
                    for part in ('name', 'arguments'):
                        slot['function'][part] += str((c.get('function') or {}).get(part) or '')
        try:
            while True:
                kind, got = news.get()
                if kind == 'stop' or self.stopping:
                    break
                if kind == 'error':
                    raise got
                if kind == 'cut':
                    wording.keep(got, '读取模型的回复')
                    raise LinkError(f'连接中断：{wording.why(got)}。')
                if kind == 'end':
                    if not whole and not end and not text and not calls:  # no stream at all: a plain answer, an error or a web page
                        body = b'\n'.join(other).decode('utf-8', 'replace')
                        value = _json(body)
                        take(value[0] if isinstance(value, list) and value else value)
                        if not text and not calls and not end:
                            raise LinkError('接口没有返回模型的回复，请检查接口地址与模型名称。')
                    elif not whole and not end:
                        raise LinkError('连接中断，回复不完整。')
                    break
                line = got.strip()
                if line.startswith(b'data:'):
                    if line[5:].strip() == b'[DONE]':
                        whole = True
                    else:
                        take(_json(line[5:].strip()))
                elif line and not line.startswith((b':', b'event:', b'id:', b'retry:')):
                    other.append(line)
        except LinkError:
            if text:
                self.messages.append({'role': 'assistant', 'content': ''.join(text)})  # the author has seen it and may say "go on"
            raise
        finally:
            self.news, self.response = None, None
        ready = [] if self.stopping else [{**c, 'id': c['id'] or 'call_' + uuid.uuid4().hex[:12]} for _, c in sorted(calls.items(), key=lambda x: str(x[0]).zfill(6))]
        return {'role': 'assistant', 'content': ''.join(text) or (None if ready else ''), **({'reasoning_content': ''.join(thought)} if thought and ready else {}), **({'tool_calls': ready} if ready else {})}, end

    def _interrupt(self):
        news, response, self.news = self.news, self.response, None
        if news:
            news.put(('stop', None))
        try:  # hang up, so that the service does not go on writing for nobody
            import socket
            response.fp.raw._sock.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError, ValueError):
            pass

    def close(self):
        self.stopping = True
        self._interrupt()


def _complaint(value):
    """The message in an answer that is an error, in any of the shapes the services use."""
    value = value[0] if isinstance(value, list) and value else value
    if not isinstance(value, dict):
        return ''
    error = value.get('error')
    if isinstance(error, dict):
        return str(error.get('message') or error.get('code') or '接口返回了错误')
    return str(error or ('' if value.get('choices') or value.get('data') else value.get('message') or value.get('detail') or ''))


def _left(name, used, resets=None):
    return {'name': name, 'left': max(0, round(100 - used)), **({'resets': resets} if resets else {})}


def _span(minutes):
    return '每月' if minutes >= 40000 else '每周' if minutes >= 10000 else '每日' if minutes >= 1400 else f'{round(minutes / 60)} 小时' if minutes else '本期'


def quota(link, cwd):
    """[{name, left: percent, resets: epoch} | {name, text}] for tools and services that tell."""
    if link['kind'] == 'codex':
        driver = CodexDriver(link, lambda e: None, cwd=cwd, studio={'url': '', 'token': ''}, rules='')
        try:
            driver.open()
            got = driver.wire.call('account/rateLimits/read', {}, 20)
        finally:
            driver.close()
        limits, out = got.get('rateLimits') or {}, []
        for key in ('primary', 'secondary'):
            if limits.get(key):
                out.append(_left(_span(limits[key].get('windowDurationMins') or 0), limits[key].get('usedPercent') or 0, limits[key].get('resetsAt')))
        credits = limits.get('credits') or {}
        if credits.get('hasCredits') and not credits.get('unlimited'):
            out.append({'name': '额外额度', 'text': f"{float(credits.get('balance') or 0):.0f}"})
        return out
    if link['id'] == 'antigravity':
        import datetime
        try:
            done = subprocess.run([link['command'][0], 'usage'], cwd=str(cwd), env=environment(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=25, **({'creationflags': subprocess.CREATE_NO_WINDOW} if WINDOWS else {}))
        except (OSError, subprocess.SubprocessError) as error:
            raise LinkError(f'未能查询剩余额度：{wording.why(error)}。') from error
        out = []
        for line in done.stdout.decode('utf-8', 'replace').splitlines():
            cells = line.split('\t')
            if len(cells) >= 3 and re.fullmatch(r'\s*\d+(\.\d+)?%\s*', cells[2]):
                family = 'Gemini' if 'Gemini' in cells[0] else 'Claude 与 GPT'
                period = '每周' if 'Week' in cells[1] else '5 小时' if 'Five' in cells[1] else '本期'
                try:
                    at = datetime.datetime.fromisoformat(cells[3].strip().replace('Z', '+00:00')).timestamp() if len(cells) > 3 and cells[3].strip() else None
                except ValueError:
                    at = None
                out.append({'name': f'{family} {period}', 'left': round(float(cells[2].strip().rstrip('%'))), **({'resets': at} if at else {})})
        return out
    if link['kind'] == 'api':
        host = re.sub(r'^https?://([^/]+).*', r'\1', link['url'])
        path = {'api.deepseek.com': 'https://api.deepseek.com/user/balance', 'openrouter.ai': 'https://openrouter.ai/api/v1/credits', 'api.siliconflow.cn': 'https://api.siliconflow.cn/v1/user/info', 'api.moonshot.cn': 'https://api.moonshot.cn/v1/users/me/balance'}.get(host)
        if not path:
            return []
        try:
            with urllib.request.urlopen(urllib.request.Request(path, headers={'Authorization': 'Bearer ' + (link.get('key') or '')}), context=secure(), timeout=15) as answer:
                got = json.load(answer)
        except (OSError, ValueError):
            return []
        if host == 'api.deepseek.com':
            return [{'name': '余额', 'text': f"{x.get('total_balance')} {'美元' if x.get('currency') == 'USD' else '元'}"} for x in got.get('balance_infos') or []]
        data = got.get('data') or {}
        value = data.get('total_credits', 0) - data.get('total_usage', 0) if host == 'openrouter.ai' else data.get('totalBalance') or data.get('available_balance')
        return [{'name': '余额', 'text': f"{float(value):.2f} {'美元' if host == 'openrouter.ai' else '元'}"}] if value is not None else []
    return []


DRIVERS = {'codex': CodexDriver, 'claude': ClaudeDriver, 'acp': AcpDriver, 'api': ApiDriver}


def probe(link, cwd):
    """Start a tool once to learn its models and whether it is signed in. No model is asked anything."""
    studio = {'url': 'http://127.0.0.1:9/', 'token': 'none', 'stdio': [sys.executable, '--version'], 'env': {}, 'tools': list, 'call': lambda *_: ('', True)}
    driver = DRIVERS[link['kind']](link, lambda event: None, cwd=cwd, studio=studio, rules='')
    named = [{'id': m, 'name': m, 'images': True, 'efforts': []} for m in link.get('models') or [] if isinstance(m, str)] if link['kind'] == 'api' else []
    try:
        driver.open()
        ready = True
        if link['kind'] == 'acp':
            driver._servers = list
            driver.connect()
            if 'close' in (driver.can.get('sessionCapabilities') or {}):
                try:
                    driver.wire.call('session/close', {'sessionId': driver.session}, 5)
                except LinkError:
                    pass
        elif link['kind'] == 'api':
            driver.models = named or driver.list_models()  # names typed by the author need no list
        else:
            ready = driver.account()
        info = getattr(driver, 'info', None) or {}
        return {'status': 'ready' if ready else 'login', 'models': driver.models, 'version': str(info.get('claude_code_version') or (info.get('agentInfo') or {}).get('version') or '')}
    except LinkError as error:
        return {'status': 'login' if '登录' in str(error) else 'failed', 'message': str(error), 'models': []}
    except Exception as error:  # an answer of a shape nobody expected: say so instead of asking again for ever
        wording.keep(error, '连接 ' + str(link.get('name') or ''))
        return {'status': 'failed', 'message': '返回的内容无法识别。请检查版本或接口地址。', 'models': []}
    finally:
        driver.close()
