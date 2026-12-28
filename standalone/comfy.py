"""Cut a picture out of its background with the author's own ComfyUI. Nothing is installed and nothing leaves this computer.

A running ComfyUI is used as it is. Otherwise the installation found on disk is started in the background on a free
port, with its own folders for pictures, and stopped again after it has been idle for a while. The author's own matting
workflow (a workflow file whose name says so) is run when there is one; its settings are never changed.
"""
import copy
import io
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import wording

PORTS = (8188, 8000, 8189)
IDLE_SECONDS = 420
WORDS = re.compile(r'抠图|去背|去底|移除背景|matting|rembg|remove[\s_-]*b(ack)?g|cut[\s_-]*out', re.I)
# Node class -> (inputs besides the picture, output slot that carries a picture with transparency)
NODES = {'InspyrenetRembg': ({'torchscript_jit': 'default'}, 0), 'BiRefNetRMBG': ({}, 0), 'RMBG': ({}, 0), 'LayerMask: BiRefNetUltraV2': ({}, 0), 'easy imageRemBg': ({}, 0), 'Image Rembg (Remove Background)': ({}, 0)}
FOLDERS = {'InspyrenetRembg': ('comfyui-inspyrenet-rembg',)}


class ComfyError(Exception):
    pass


def _get(url, timeout=6):
    with urllib.request.urlopen(url, timeout=timeout) as answer:
        return json.load(answer)


def _alive(url):
    try:
        return bool(_get(url + '/system_stats', 1.2).get('system'))
    except (OSError, ValueError):
        return False


def _free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def installations(chosen=None):
    """Folders with a ComfyUI main.py, the author's own choice first."""
    home, found = Path.home(), []
    roots = [Path(chosen)] if chosen else []
    roots += [home / 'ComfyUI', home / 'Documents/ComfyUI', home / 'Desktop/ComfyUI', *sorted((home / 'ComfyUI-Installs').glob('*'))]
    if sys.platform == 'win32':
        for drive in 'CDEFG':
            base = Path(drive + ':/')
            if base.exists():
                roots += [base / 'ComfyUI', *base.glob('ComfyUI_windows_portable*'), *base.glob('ComfyUI-aki*')]
        roots += [*(home / 'Downloads').glob('ComfyUI_windows_portable*'), *(home / 'Desktop').glob('ComfyUI*')]
    for root in roots:
        for folder in (root, root / 'ComfyUI'):
            try:
                if (folder / 'main.py').is_file() and (folder / 'nodes.py').is_file() and folder.resolve() not in found:
                    found.append(folder.resolve())
                    break
            except OSError:
                continue
    return found


def _python(folder):
    """The interpreter that belongs to one installation."""
    around = (folder, folder.parent)
    names = ('.venv/Scripts/python.exe', 'venv/Scripts/python.exe', 'python_embeded/python.exe', 'python_embedded/python.exe', 'python/python.exe', 'standalone-env/python.exe') if sys.platform == 'win32' else ('.venv/bin/python', 'venv/bin/python', 'standalone-env/bin/python3', 'standalone-env/bin/python')
    return next((base / name for name in names for base in around if (base / name).is_file()), None)


def workflow(folder):
    """The author's own matting workflow: one picture in, one picture saved."""
    place = folder / 'user/default/workflows'
    try:
        files = sorted((p for p in place.rglob('*.json') if WORDS.search(p.stem)), key=lambda p: -p.stat().st_mtime)
    except OSError:
        return None
    for path in files:
        try:
            graph = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        kinds = [n.get('type') for n in graph.get('nodes') or []]
        if kinds.count('LoadImage') == 1 and kinds.count('SaveImage') >= 1:
            return path.stem, graph
    return None


def _to_api(graph, info):
    """The saved editor format turned into what /prompt wants."""
    links = {l[0]: (str(l[1]), l[2]) for l in graph.get('links') or [] if isinstance(l, list)}
    out, muted = {}, {n['id'] for n in graph['nodes'] if n.get('mode') in (2, 4)}
    for node in graph['nodes']:
        kind = node.get('type')
        if node['id'] in muted or kind in ('PreviewImage', 'Note', 'MarkdownNote', 'Reroute') or kind not in info:
            if kind not in ('PreviewImage', 'Note', 'MarkdownNote') and node['id'] not in muted:
                raise ComfyError(f'工作流中的节点“{kind}”无法识别。')
            continue
        inputs = {i['name']: list(links[i['link']]) for i in node.get('inputs') or [] if i.get('link') is not None and i['link'] in links}
        spec, values = info[kind]['input'], node.get('widgets_values') or []
        if isinstance(values, dict):
            inputs.update({k: v for k, v in values.items() if k not in inputs})
        else:
            values = list(values)
            for name, given in [*(spec.get('required') or {}).items(), *(spec.get('optional') or {}).items()]:
                shape = given[0] if isinstance(given, (list, tuple)) and given else None
                if not (isinstance(shape, list) or shape in ('INT', 'FLOAT', 'STRING', 'BOOLEAN', 'COMBO')) or not values:
                    continue
                value = values.pop(0)
                if name not in inputs:
                    inputs[name] = value
                if values and shape == 'INT' and values[0] in ('fixed', 'increment', 'decrement', 'randomize'):
                    values.pop(0)
        out[str(node['id'])] = {'class_type': kind, 'inputs': inputs}
    return out


class Comfy:
    def __init__(self, root):
        self.root, self.lock = Path(root), threading.Lock()
        self.process = self.url = self.folder = None
        self.used, self.info = 0, None

    def status(self, chosen=None):
        """For the settings page: what would be used, without starting anything."""
        if str(chosen or '').startswith('http'):
            return {'found': _alive(str(chosen).rstrip('/')), 'where': str(chosen), 'running': True}
        running = next((f'http://127.0.0.1:{p}' for p in PORTS if _alive(f'http://127.0.0.1:{p}')), None)
        place = next((f for f in installations(chosen) if _python(f)), None)
        mine = workflow(place) if place else None
        return {'found': bool(running or place), 'running': bool(running or self.process and self.process.poll() is None), 'where': str(place or running or ''), 'workflow': mine[0] if mine else None}

    # ── one instance ──
    def _connect(self, chosen=None):
        if self.url and _alive(self.url):
            return self.url
        self.url = self.info = None
        if str(chosen or '').startswith('http'):
            url = str(chosen).rstrip('/')
            if not _alive(url):
                raise ComfyError('无法连接所设置的 ComfyUI 地址。')
            self.url = url
            return url
        for port in PORTS:
            if _alive(f'http://127.0.0.1:{port}'):
                self.url = f'http://127.0.0.1:{port}'
                self.folder = next(iter(installations(chosen)), None)
                return self.url
        self.folder = next((f for f in installations(chosen) if _python(f)), None)
        if not self.folder:
            raise ComfyError('未找到 ComfyUI。')
        return self._start()

    def _start(self):
        port, folders = _free_port(), {k: self.root / k for k in ('input', 'output', 'temp', 'user')}
        for path in folders.values():
            path.mkdir(parents=True, exist_ok=True)
        command = [str(_python(self.folder)), str(self.folder / 'main.py'), '--listen', '127.0.0.1', '--port', str(port), '--disable-auto-launch']
        options = (self.folder / 'comfy/cli_args.py').read_text(encoding='utf-8', errors='replace') if (self.folder / 'comfy/cli_args.py').is_file() else ''
        for name, path in folders.items():
            if f'--{name}-directory' in options:
                command += [f'--{name}-directory', str(path)]
        mine, known = workflow(self.folder), next((c for c, names in FOLDERS.items() if all((self.folder / 'custom_nodes' / n).is_dir() for n in names)), None)
        plain = {'LoadImage', 'SaveImage', 'PreviewImage', 'MaskToImage', 'ImageToMask', 'InvertMask', 'Note', 'MarkdownNote'}
        if known and '--whitelist-custom-nodes' in options and (not mine or {n.get('type') for n in mine[1]['nodes']} <= plain | {known}):
            command += ['--disable-all-custom-nodes', '--whitelist-custom-nodes', *FOLDERS[known]]  # starts in a few seconds instead of half a minute
        env = {k: v for k, v in os.environ.items() if not k.startswith(('PYTHON', 'STUDIO_', '_MEI'))}
        log = (self.root / 'comfy.log').open('wb')
        try:
            self.process = subprocess.Popen(command, cwd=str(self.folder), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **({'creationflags': subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS} if sys.platform == 'win32' else {'start_new_session': True}))
        finally:
            log.close()
        url, limit = f'http://127.0.0.1:{port}', time.monotonic() + 150
        while time.monotonic() < limit:
            if self.process.poll() is not None:
                raise self._failed('ComfyUI 启动失败', self._tail())
            if _alive(url):
                self.url, self.used = url, time.monotonic()
                threading.Thread(target=self._sleep, daemon=True).start()
                return url
            time.sleep(.4)
        self.stop()
        raise ComfyError('ComfyUI 启动超时。')

    def _tail(self):
        try:
            return (self.root / 'comfy.log').read_text(encoding='utf-8', errors='replace')[-4000:].strip()
        except OSError:
            return ''

    @staticmethod
    def _failed(what, said):
        """ComfyUI speaks English: the cause is named where it is known, its own words go into the error log."""
        wording.keep(said, 'ComfyUI')
        cause = wording.output(said, '')
        return ComfyError(what + ('：' + cause if cause else '') + '。')

    def _sleep(self):
        while self.process and self.process.poll() is None:
            time.sleep(20)
            if time.monotonic() - self.used > IDLE_SECONDS and self.lock.acquire(blocking=False):
                try:
                    self.stop()
                finally:
                    self.lock.release()

    def stop(self):
        """Only ever ends the copy started here."""
        process, self.process, self.url, self.info = self.process, None, None, None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(8)
            except subprocess.TimeoutExpired:
                process.kill()

    # ── one picture ──
    def _upload(self, data):
        name, edge = 'studio-' + secrets.token_hex(6) + '.png', 'studio' + secrets.token_hex(8)
        parts = [f'--{edge}\r\nContent-Disposition: form-data; name="type"\r\n\r\ntemp\r\n'.encode(), f'--{edge}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: image/png\r\n\r\n'.encode(), data, f'\r\n--{edge}--\r\n'.encode()]
        with urllib.request.urlopen(urllib.request.Request(self.url + '/upload/image', b''.join(parts), {'Content-Type': 'multipart/form-data; boundary=' + edge}), timeout=60) as answer:
            got = json.load(answer)
        return f"{got['subfolder'] + '/' if got.get('subfolder') else ''}{got['name']} [temp]"

    def _graph(self, picture):
        if self.info is None:
            self.info = _get(self.url + '/object_info', 60)
        mine = workflow(self.folder) if self.folder else None
        if mine:
            try:
                graph = _to_api(copy.deepcopy(mine[1]), self.info)
                saves = [n for n in graph.values() if n['class_type'] == 'SaveImage']
                next(n for n in graph.values() if n['class_type'] == 'LoadImage')['inputs'] = {'image': picture}
                for node in saves:  # kept among temporary pictures instead of the author's results
                    node['class_type'], node['inputs'] = 'PreviewImage', {'images': node['inputs']['images']}
                return graph, mine[0]
            except (ComfyError, KeyError, StopIteration, IndexError):
                pass
        kind = next((k for k in NODES if k in self.info), None)
        if not kind:
            raise ComfyError('ComfyUI 中没有可用的抠图节点。')
        spec, slot = self.info[kind]['input'], NODES[kind][1]
        given = {**{k: (v[1].get('default') if len(v) > 1 and isinstance(v[1], dict) and 'default' in v[1] else v[0][0]) for k, v in (spec.get('required') or {}).items() if isinstance(v[0], list) or v[0] in ('INT', 'FLOAT', 'BOOLEAN', 'STRING')}, **NODES[kind][0]}
        source = next(k for k, v in {**(spec.get('required') or {}), **(spec.get('optional') or {})}.items() if v[0] == 'IMAGE')
        return {'1': {'class_type': 'LoadImage', 'inputs': {'image': picture}}, '2': {'class_type': kind, 'inputs': {**given, source: ['1', 0]}}, '3': {'class_type': 'PreviewImage', 'inputs': {'images': ['2', slot]}}}, kind

    def cut_out(self, picture, chosen=None, limit=300):
        """RGBA picture without its background, and which workflow or node did it."""
        from PIL import Image
        with self.lock:
            self._connect(chosen)
            self.used = time.monotonic()
            data = io.BytesIO()
            picture.convert('RGB').save(data, 'PNG')
            try:
                graph, how = self._graph(self._upload(data.getvalue()))
                body = json.dumps({'prompt': graph, 'client_id': secrets.token_hex(8)}).encode()
                with urllib.request.urlopen(urllib.request.Request(self.url + '/prompt', body, {'Content-Type': 'application/json'}), timeout=60) as answer:
                    job = json.load(answer)['prompt_id']
                until = time.monotonic() + limit
                while time.monotonic() < until:
                    done = _get(self.url + '/history/' + job, 20).get(job)
                    self.used = time.monotonic()
                    if done:
                        shot = next((i for o in (done.get('outputs') or {}).values() for i in o.get('images') or []), None)
                        if not shot:
                            words = next((m[1].get('exception_message') for m in (done.get('status') or {}).get('messages') or [] if m[0] == 'execution_error'), '')
                            raise self._failed('ComfyUI 抠图失败', str(words or ''))
                        with urllib.request.urlopen(self.url + '/view?' + urllib.parse.urlencode({k: shot.get(k) or '' for k in ('filename', 'subfolder', 'type')}), timeout=60) as answer:
                            with Image.open(io.BytesIO(answer.read())) as result:
                                result.load()
                                if 'A' not in result.getbands():
                                    raise ComfyError('抠图工作流的结果没有透明通道。')
                                return result.convert('RGBA'), how
                    time.sleep(.35)
                raise ComfyError('ComfyUI 抠图超时。')
            except urllib.error.HTTPError as error:
                raise self._failed('ComfyUI 拒绝了抠图请求', error.read().decode('utf-8', 'replace')) from error
            except OSError as error:
                wording.keep(error, 'ComfyUI')
                raise ComfyError(f'与 ComfyUI 的通信中断：{wording.why(error)}。') from error
