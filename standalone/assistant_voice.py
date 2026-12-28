"""Talking to the assistant. The window records and sends small packets of sound; text comes back while the author speaks.

Two kinds of ears:
- on this computer: the system's own recogniser on macOS 26 and later (desktop/Ear.swift), otherwise an offline model
  that is downloaded once, with the author's consent. It writes along while the author is still speaking.
- the connected AI tool, when it can hear. A model that takes sound gets the recording inside the message, next to what
  this computer understood; DeepSeek Harness and a DeepSeek address turn it into text first. If they fail, what this
  computer understood is used.
On disk there is only the sentence a tool is about to hear. A recording that belongs to a message stays with the
conversation until that is deleted; one that was never sent goes after a day.
"""
import array
import hashlib
import http.client
import json
import math
import os
import platform
import queue
import re
import secrets
import socket
import struct
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import wave
import zipfile
from functools import lru_cache
from pathlib import Path

import wording

RATE = 16000
SPOKEN = 'a0d10'  # recordings waiting for their message are told apart from uploaded files by this
TERMS = ['拾光工坊', '立绘', '好感度', '触发条件', '出现条件', '触发时机', '剧情线', '背景音乐', '音效', '选项', '分支', '成功判定', '登场', '退场', '表情', '企鹅空间', '短信', '回合', '模组', '旁白']

# ── the offline model (Apache-2.0) ──
NAME = 'sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05'
MODEL = ([f'https://www.modelscope.cn/models/zyaztec/{NAME}/resolve/master/{NAME}.tar.bz2',
          f'https://www.modelscope.cn/models/adaada88/sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-punct-int8/resolve/master/{NAME}.tar.bz2',
          f'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{NAME}.tar.bz2'],
         133895136, 'fa5f63d618e5a01526e275a358bb7772e403f84808a4769fba52cffd8160bf74')
MEMBERS = ('encoder.int8.onnx', 'decoder.onnx', 'joiner.int8.onnx', 'tokens.txt', '0.wav')
UNPACKED, UNPACKING = 169549697, 40 << 20  # what they take on disk, and how much of the way writing them is beside the download
PYPI = ('https://pypi.tuna.tsinghua.edu.cn/packages/', 'https://mirrors.aliyun.com/pypi/packages/', 'https://files.pythonhosted.org/packages/')
RUNTIME = '2.0.4'  # sherpa-onnx; these builds need no Visual C++ runtime
WHEELS = {
    ('win-amd64', 'cpython-312'): (
        ('17/1c/c257f40d17c228c627961f7d65fbb2aa4397c7393cb6779b99eeb32f9947/sherpa_onnx_core-2.0.4-py3-none-win_amd64.whl', 18346926, 'c4ae7a06bedc35b52f1278c2dbddd5d33758ae0573a11357bcf87577c8502574'),
        ('3a/a0/496e2d83b04c884fe992bcccce93fc586b11769de85df724111fac96cfec/sherpa_onnx-2.0.4-cp312-cp312-win_amd64.whl', 2838263, 'ede4c032ce527c953138c226e91228ed987c790987b7ac8c11b37da37ef66779')),
    ('mac-arm64', 'cpython-312'): (
        ('23/9b/28d6b76762ced68a3f90328b14117edece2e833f276526b4ef24a1d1197e/sherpa_onnx_core-2.0.4-py3-none-macosx_11_0_arm64.whl', 10553817, 'e5ee190b0ec1ffb00b8bacb1b4b3aed1ad6ae4d4d16b9a4f245244cfe9c18e4a'),
        ('8b/15/cc0ea242b00b5f7bb1106e513a561f7ebf4c5c7970b8fe6ff7cd6aa9aa62/sherpa_onnx-2.0.4-cp312-cp312-macosx_11_0_arm64.whl', 2855914, '78749e5e696ab34ba624890faa74c675f5d665aab4c74cc9f0edd0d17d8185f4')),
}


def _plain(error, other='语音识别未能完成。'):
    """In the author's language, whatever the recogniser or the system calls it. The original goes into the error log."""
    import assistant
    wording.keep(error, '语音识别')
    return assistant._plainly(str(error)[:200], '') or wording.told(error, other)


class VoiceError(Exception):
    pass


def _key():
    """The packaged client is x64 on every Windows PC, ARM ones included. sysconfig need not exist in a frozen client."""
    system = 'mac-arm64' if sys.platform == 'darwin' and platform.machine() == 'arm64' else 'win-amd64' if os.name == 'nt' and 'amd64' in sys.version.lower() else ''
    return system, sys.implementation.cache_tag


def _fetch(urls, size, digest, target, report):
    """Resumes, changes mirror on failure, and gives the file its name only after the SHA-256 matched."""
    from assistant_links import secure
    part, error = target.with_name(target.name + '.part'), None
    target.parent.mkdir(parents=True, exist_ok=True)
    for url in [*urls, *urls]:
        try:
            have = part.stat().st_size if part.exists() else 0
            if have < size:
                ask = urllib.request.Request(url, headers={'User-Agent': 'local-asr-installer/1.0', **({'Range': f'bytes={have}-'} if have else {})})
                with urllib.request.urlopen(ask, timeout=30, context=secure()) as source:
                    have = have if source.status == 206 else 0
                    with part.open('ab' if have else 'wb') as out:
                        while block := source.read(1 << 18):
                            have += len(block)
                            if have > size:
                                raise ValueError('size')
                            out.write(block)
                            report(have)
            if have < size:
                raise ConnectionError('incomplete')
            with part.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() == digest:
                    break
            raise ValueError('sha256')
        except ValueError as problem:  # wrong bytes from one mirror must not poison the next
            part.unlink(missing_ok=True)
            error = problem
        except (OSError, http.client.HTTPException) as problem:  # keep what arrived
            error = problem
    else:
        wording.keep(error, '下载语音识别组件')
        raise VoiceError(f'下载未完成：{wording.why(error, "文件校验未通过")}。')
    os.replace(part, target)
    return target


class Model:
    """The offline model and the library that runs it, kept with the other caches."""

    def __init__(self, root):
        self.root = Path(root)

    def supported(self):
        return _key() in WHEELS

    def paths(self):
        runtime, model = self.root / f'runtime-{RUNTIME}-{sys.implementation.cache_tag}', self.root / NAME
        return (runtime, model) if (runtime / 'ok').is_file() and (model / 'ok').is_file() else None

    def size(self):
        return MODEL[1] + sum(w[1] for w in WHEELS.get(_key(), ()))

    def install(self, report):
        if not self.supported():
            raise VoiceError('此电脑暂不支持本机语音识别。')
        runtime, model, before = self.root / f'runtime-{RUNTIME}-{sys.implementation.cache_tag}', self.root / NAME, 0
        total, written = self.size() + UNPACKING, 0
        for path, size, digest in WHEELS[_key()]:
            if not (runtime / 'ok').is_file():
                wheel = _fetch([m + path for m in PYPI], size, digest, self.root / path.rsplit('/', 1)[1], lambda n, b=before: report((b + n) / total))
                with zipfile.ZipFile(wheel) as z:
                    z.extractall(runtime, [n for n in z.namelist() if n.startswith('sherpa_onnx/') and '/include/' not in n and not n.endswith('.lib') and '..' not in n])
                wheel.unlink()
            before += size
        (runtime / 'ok').touch()
        if not (model / 'ok').is_file():
            archive = _fetch(*MODEL, self.root / (NAME + '.tar.bz2'), lambda n: report((before + n) / total))
            model.mkdir(parents=True, exist_ok=True)
            with tarfile.open(archive) as t:
                for entry in t:
                    name = entry.name.rsplit('/', 1)[-1]
                    if entry.isfile() and name in MEMBERS:
                        with t.extractfile(entry) as source, (model / name).open('wb') as out:
                            while block := source.read(1 << 20):
                                out.write(block)
                                written += len(block)
                                report((total - UNPACKING * max(0, 1 - written / UNPACKED)) / total)
            archive.unlink()
            (model / 'ok').touch()
        report(1)


def _hotwords(names, known):
    """The model writes every Chinese character as one token with a leading '▁'; tokens are passed as they are.
    Words of the editor weigh more than names: 立绘 has a far more common word that sounds the same."""
    out, mark = [], '▁' if '▁的' in known else ''
    for name in dict.fromkeys([*names, *(n[1:] for n in names if len(n) == 3)]):  # 肖清雅, and 清雅 alone
        tokens = [mark + c for c in name]
        if 2 <= len(name) <= 8 and all('\u4e00' <= c <= '\u9fff' for c in name) and all(t in known for t in tokens):
            out.append(' '.join(tokens) + (' :4.0' if name in TERMS else ' :2.0'))
    return '\n'.join(out[:300])


def worker(runtime, model):
    """The process that runs the offline model. Frames as in desktop/Ear.swift."""
    sys.path.insert(0, str(runtime))
    import sherpa_onnx
    model, reply = Path(model), lambda **row: (sys.stdout.write(json.dumps(row) + '\n'), sys.stdout.flush())
    known = {line.rsplit(' ', 1)[0] for line in (model / 'tokens.txt').read_text(encoding='utf-8').splitlines()}
    engine = sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(model / 'tokens.txt'), encoder=str(model / 'encoder.int8.onnx'), decoder=str(model / 'decoder.onnx'), joiner=str(model / 'joiner.int8.onnx'),
        num_threads=2, model_type='zipformer2', decoding_method='modified_beam_search', max_active_paths=4, modeling_unit='cjkchar',
        enable_endpoint_detection=True, rule1_min_trailing_silence=30, rule2_min_trailing_silence=0.9, rule3_min_utterance_length=60)
    words, hands_free, stream, names = '', False, None, []

    def drain():
        while engine.is_ready(stream):
            engine.decode_stream(stream)
        return fix_names(engine.get_result(stream), names)
    reply(ready=True)
    source = sys.stdin.buffer
    while len(head := source.read(5)) == 5:
        op, length = struct.unpack('<cI', head)
        data = source.read(length)
        if op == b'S':
            given = json.loads(data)
            names = given.get('names') or []
            words, hands_free = _hotwords(names, known), bool(given.get('handsFree'))
            stream = engine.create_stream(words)
            reply(ok=True)
        elif stream is None:
            reply(error='尚未开始')
        elif op == b'A':
            pcm = array.array('h')
            pcm.frombytes(data[:len(data) & ~1])
            stream.accept_waveform(RATE, [v / 32768 for v in pcm])
            text, final = drain(), ''
            if hands_free and engine.is_endpoint(stream):
                final, text = text, ''
                stream = engine.create_stream(words)  # a new stream: reset() keeps the last two tokens as context
            reply(text=text, final=final)
        else:
            stream.accept_waveform(RATE, [0.0] * 24000)  # 1.5 s of silence: with 0.5 s the last syllable is lost
            stream.input_finished()
            reply(text='', final=drain())
            stream = None


def _tidy(text):
    """The model leaves a space after every comma, and hears 立绘 as 例会 where the words around it do not help."""
    text = re.sub(r'(?<=[\u4e00-\u9fff，。！？、；：]) +| +(?=[\u4e00-\u9fff])', '', str(text or '')).strip()
    return re.sub(r'(?<![开周月日晨早班次场])例会(?![上中议])', '立绘', text)


@lru_cache(maxsize=8192)
def _sounds(char):
    """Readings of a character, with what speakers and models mix up made equal: zh/z, ch/c, sh/s, n/l, -ng/-n."""
    try:
        from search_text import dictionary
    except ImportError:
        return frozenset()
    return frozenset(re.sub(r'(?<=[aei])ng$', 'n', re.sub(r'^n', 'l', re.sub(r'^([zcs])h', r'\1', s))) for s in (dictionary or {}).get(char, ()))


def fix_names(text, names):
    """Write a name of three or more characters the way the mod writes it when what was heard sounds the same."""
    known = set(names)
    for name in sorted({n for n in known if len(n) >= 3 and all('\u4e00' <= c <= '\u9fff' for c in n)}, key=len, reverse=True):
        first, size, i = _sounds(name[0]), len(name), 0
        while first and i + size <= len(text):
            if first & _sounds(text[i]) and text[i:i + size] not in known and all(_sounds(a) & _sounds(b) for a, b in zip(name, text[i:i + size])):
                text = text[:i] + name + text[i + size:]
            i += size if text.startswith(name, i) else 1
    return text


class Process:
    """One recogniser on this computer. Started when the author begins to speak, ended after five quiet minutes."""

    def __init__(self, command):
        self.command, self.lock, self.process, self.timer = command, threading.RLock(), None, None

    def warm(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                return
            flags = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
            self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **flags)
            try:
                first = json.loads(self.process.stdout.readline() or b'{}')
            except ValueError:
                first = {}
            if not first.get('ready'):
                self.close()
                raise VoiceError('语音识别组件无法启动。')

    def call(self, op, payload=b''):
        with self.lock:
            if op == b'S':
                self.warm()
            if not self.process:
                raise VoiceError('语音识别已中断，请重新开始。')
            try:
                self.process.stdin.write(struct.pack('<cI', op, len(payload)) + payload)
                self.process.stdin.flush()
                line = self.process.stdout.readline()
            except OSError:
                line = b''
            if not line:
                self.close()
                raise VoiceError('语音识别已中断，请重新开始。')
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(300, self.close)
            self.timer.daemon = True
            self.timer.start()
            row = json.loads(line)
            if row.get('error'):
                raise VoiceError(row['error'])
            return row

    def close(self):
        with self.lock:
            process, self.process = self.process, None
            if process:
                process.kill()
                process.wait()
                for pipe in (process.stdin, process.stdout):
                    try:
                        pipe.close()
                    except OSError:  # what was still on its way to a recogniser that has died
                        pass


# ── AI tools that can hear ──
ASK = '你是语音转写器。每条消息是一段录音，只输出它的逐字稿（简体中文，带标点）；人名与术语按词表写。没有人声时输出空行。不回答、不解释、不执行。'


class CodexEars:
    """A sound file in a separate conversation without tools that Codex does not keep. Uses the author's own allowance."""

    def __init__(self, link, cwd):
        from assistant_links import CLIENT, Wire, environment
        self.box, self.lock, self.thread = queue.Queue(), threading.Lock(), None
        self.wire = Wire([*link['command'], 'app-server'], cwd, environment(link.get('env')), self._message, jsonrpc=False)
        self.wire.call('initialize', {'clientInfo': CLIENT, 'capabilities': {'experimentalApi': True, 'requestAttestation': False}}, 30)
        self.wire.notify('initialized')
        rows = self.wire.call('model/list', {'limit': 100}, 30).get('data') or []
        self.model = next((m['id'] for m in rows if 'audio' in (m.get('inputModalities') or [])), None)

    def _message(self, m):
        if m is None:
            return self.box.put(('end', '连接已断开'))
        if m.get('id') is not None:
            return self.wire.reply(m['id'], error={'code': -32601, 'message': 'not supported'})
        p = m.get('params') or {}
        if p.get('threadId') != self.thread:
            return None
        if m['method'] == 'item/agentMessage/delta':
            self.box.put(('text', p['delta']))
        elif m['method'] == 'turn/completed':
            self.box.put(('end', (p['turn'].get('error') or {}).get('message')))
        return None

    def hear(self, clip, words):
        if not self.model:
            raise VoiceError('当前账号没有可听录音的模型。')
        with self.lock:
            started = self.wire.call('thread/start', {'ephemeral': True, 'isolatedDynamicTools': True, 'environments': [], 'dynamicTools': [], 'model': self.model, 'baseInstructions': ASK, 'developerInstructions': '词表：' + '、'.join(words)}, 20)
            if started.get('isolatedDynamicTools') is not True:  # older servers ignore the field and open an ordinary thread, with the author's own tools
                raise VoiceError('此版本的 Codex 不支持单独转写。')
            self.thread = started['thread']['id']
            while not self.box.empty():
                self.box.get_nowait()
            turn = self.wire.call('turn/start', {'threadId': self.thread, 'effort': 'low', 'input': [{'type': 'localAudio', 'path': str(clip)}]}, 20)['turn']['id']
            text, end = '', time.monotonic() + 30
            while True:
                try:
                    kind, value = self.box.get(timeout=max(.1, end - time.monotonic()))
                except queue.Empty:
                    self.wire.call('turn/interrupt', {'threadId': self.thread, 'turnId': turn}, 5)
                    raise VoiceError('识别超时。') from None
                if kind == 'end':
                    if value:
                        raise VoiceError(value)
                    return text.strip()
                text += value

    def close(self):
        self.wire.close()


OVERLAY = '''- insert:
    - { id: speech-to-text, name: '@deepseek-ai/dsh-experimental-speech-to-text', config: { defaultProvider: auto, autoOrder: [deepseek-asr, sensevoice-local] } }
    - id: speech-to-text-sensevoice
      name: '@deepseek-ai/dsh-experimental-speech-to-text-sensevoice'
      config: { dataRoot: !!js "dshHomePath('speech-to-text', 'sensevoice')" }
    - { id: speech-to-text-deepseek, name: '@deepseek-ai/dsh-speech-to-text-deepseek' }
    - { id: studio-speech, name: 'PLUGIN' }
'''
PLUGIN = '''import { createServer } from 'node:http'
import { timingSafeEqual } from 'node:crypto'
export const name = 'studio-speech'
export const inject = ['speechToText']
export function apply(ctx) {
  const want = Buffer.from('Bearer ' + (process.env.STUDIO_SPEECH_TOKEN ?? ''))
  const server = createServer((req, res) => {
    const reply = (status, value) => res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(value))
    const got = Buffer.from(req.headers.authorization ?? '')
    if (want.length < 30 || got.length !== want.length || !timingSafeEqual(got, want)) { req.resume(); return reply(401, { error: 'unauthorized' }) }
    const url = new URL(req.url, 'http://127.0.0.1')
    if (req.method === 'GET' && url.pathname === '/speech') return reply(200, ctx.speechToText.snapshot())
    if (req.method !== 'POST' || url.pathname !== '/speech') { req.resume(); return reply(404, { error: 'not found' }) }
    const parts = []; let size = 0
    req.on('data', d => { size += d.length; if (size <= 8 * 1024 * 1024) parts.push(d) })
    req.on('end', async () => {
      try {
        const spec = ctx.speechToText.resolve({ audio: new Uint8Array(Buffer.concat(parts)), language: 'zh' })
        const abort = new AbortController(); res.on('close', () => { if (!res.writableEnded) abort.abort() })
        reply(200, { provider: spec.provider.info.id, ...await ctx.speechToText.transcribe(spec, abort.signal) })
      } catch (e) { reply(e?.code ? 502 : 500, { error: String(e?.message ?? e), code: e?.code }) }
    })
  })
  ctx.effect(() => { server.listen(Number(process.env.STUDIO_SPEECH_PORT), '127.0.0.1'); return () => server.close() })
}
'''


class DshEars:
    """DeepSeek Harness has a recogniser of its own but no way to reach it from outside. A small plugin, loaded only
    into a second copy that does nothing else, opens it to this editor."""

    def __init__(self, link, cwd):
        from assistant_links import Wire, environment
        folder = Path(cwd) / 'speech'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'studio-speech.mjs').write_text(PLUGIN, encoding='utf-8')
        (folder / 'studio-speech.yml').write_text(OVERLAY.replace('PLUGIN', (folder / 'studio-speech.mjs').as_uri()), encoding='utf-8')
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.port = s.getsockname()[1]
        self.token = secrets.token_hex(32)
        self.wire = Wire([*link['command'], '--patch', str(folder / 'studio-speech.yml')], cwd, environment({'STUDIO_SPEECH_PORT': str(self.port), 'STUDIO_SPEECH_TOKEN': self.token}), lambda m: None)
        end, state = time.monotonic() + 12, None
        while state is None:
            try:
                state = self._http('GET', timeout=3)
            except OSError:
                if time.monotonic() > end:
                    self.wire.close()
                    raise VoiceError('DeepSeek Harness 的语音识别没有响应。') from None
                time.sleep(.25)
        ready = [p for p in state.get('providers') or [] if ((p.get('preparation') or {}).get('phase') or p.get('phase') or p.get('status')) in ('ready', 'standby')]
        if not ready:
            self.wire.close()
            raise VoiceError('DeepSeek Harness 尚未启用语音识别。')

    def _http(self, method, data=None, timeout=60):
        ask = urllib.request.Request(f'http://127.0.0.1:{self.port}/speech', data=data, method=method, headers={'Authorization': 'Bearer ' + self.token})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=timeout) as answer:  # a system proxy must not see this computer's own address
                return json.load(answer)
        except urllib.error.HTTPError as error:
            raise VoiceError(str(json.load(error).get('error') or error.code)) from None

    def hear(self, clip, words):
        return str(self._http('POST', Path(clip).read_bytes()).get('text') or '').strip()

    def close(self):
        self.wire.close()


class DeepSeekEars:
    """The speech address that belongs to the same key as the chat address."""

    def __init__(self, link, cwd):
        self.key = link.get('key') or ''

    def hear(self, clip, words):
        from assistant_links import secure
        edge = 'edge' + secrets.token_hex(12)
        body = f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + Path(clip).read_bytes() + f'\r\n--{edge}--\r\n'.encode()
        ask = urllib.request.Request('https://api.deepseek.com/v1/tools/asr', data=body, headers={'Authorization': 'Bearer ' + self.key, 'Content-Type': 'multipart/form-data; boundary=' + edge})
        with urllib.request.urlopen(ask, timeout=60, context=secure()) as answer:
            return str(json.load(answer).get('text') or '').strip()

    def close(self):
        pass


def ears_of(link, model=None):
    """How one connection can hear: 'clip' when the chosen model takes sound, so that the recording travels in the
    message and costs no extra wait; else a class above; else None."""
    models = link.get('models') or []
    chosen = next((m for m in models if m.get('id') == model), None) or next((m for m in models if m.get('default')), {})
    if chosen.get('audio'):
        return 'clip'
    if link.get('kind') == 'codex':
        return CodexEars if any(m.get('audio') for m in models) else None
    if link.get('id') == 'dsh':
        return DshEars
    if link.get('kind') == 'api':
        return DeepSeekEars if re.match(r'https?://api\.deepseek\.com(/|$)', link.get('url') or '') else None
    return None


class _Level:
    """Ends a sentence after a pause, for when nothing on this computer listens along."""

    def __init__(self):
        self.floor, self.voiced, self.quiet, self.spoken = -50.0, 0.0, 0.0, 0.0

    def ended(self, pcm):
        """Judged in steps of a tenth of a second, whether the sound comes in small packets or in a large one."""
        step, out = RATE // 10 * 2, False
        for start in range(0, len(pcm), step):
            out = self._step(pcm[start:start + step]) or out
        return out

    def _step(self, pcm):
        data = array.array('h')
        data.frombytes(pcm[:len(pcm) & ~1])
        if not data:
            return False
        db, seconds = 10 * math.log10(max(sum(v * v for v in data) / len(data) / 32768 ** 2, 1e-9)), len(data) / RATE
        talking = db > max(self.floor, -70) + 10
        self.floor = min(db, self.floor + 3 * seconds, -30)
        self.spoken += seconds if talking else 0
        self.voiced, self.quiet = (self.voiced + seconds, 0) if talking else (self.voiced, self.quiet + seconds)
        if self.voiced >= .3 and self.quiet >= .9:
            self.voiced = self.quiet = 0
            return True
        return False


class Voice:
    """One at a time: there is one author and one microphone."""

    def __init__(self, assistant):
        self.assistant, self.lock, self.warming = assistant, threading.RLock(), threading.Lock()
        self.near = self.far = self.far_link = self.turn = None
        self.loading, self.state_, self.refused = None, None, {}

    # ── what is there ──
    def model(self):
        from storage_paths import cache_root
        return Model(cache_root() / 'Voice')

    def system(self):
        """The helper next to the Mac application, when this system has a recogniser for it."""
        path = os.environ.get('STUDIO_EAR')
        if sys.platform != 'darwin' or not path or not Path(path).is_file():
            return None
        if self.state_ is None:
            try:
                self.state_ = json.loads(subprocess.run([path, '--check'], capture_output=True, timeout=20).stdout.splitlines()[0]).get('state')
            except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
                self.state_ = 'unsupported'
        return {'path': path, 'state': self.state_} if self.state_ != 'unsupported' else None

    def _near(self):
        """The recogniser on this computer, or None. Not started here."""
        system = self.system()
        command = [system['path']] if system and system['state'] == 'ready' else None
        if not command and (paths := self.model().paths()):
            base = [sys.executable, '--server-only'] if getattr(sys, 'frozen', False) else [sys.executable, '-B', str(Path(__file__).resolve())]
            command = [*base, '--voice-worker', *map(str, paths)]
        if not command:
            return None
        if not self.near or self.near.command != command:
            if self.near:
                self.near.close()
            self.near = Process(command)
        return self.near

    def settings(self):
        return {'source': 'auto', 'send': True, **(self.assistant.settings().get('voice') or {})}

    def state(self, link=None):
        system, model, choice = self.system(), self.model(), self.settings()
        ready = bool(system and system['state'] == 'ready' or model.paths())
        found = next((x for x in self.assistant.connections() if x['id'] == link), None) if link else None
        return {'local': 'ready' if ready else 'download' if system or model.supported() else 'none', 'by': 'system' if system else 'model', 'size': 344 << 20 if system else model.size(),
                'tool': bool(found and ears_of(found)) and choice['source'] == 'auto' and link not in self.refused, 'loading': self.loading, 'settings': choice}

    def install(self):
        """Fetch what this computer lacks. The window asks first and shows how far it is."""
        with self.lock:
            if self.loading and 'error' not in self.loading:
                return
            self.loading = {'part': 0}

        def run():
            try:
                system = self.system()
                if system and system['state'] != 'ready':
                    with subprocess.Popen([system['path'], '--download'], stdout=subprocess.PIPE) as process:
                        for line in process.stdout:
                            row = json.loads(line)
                            if row.get('error'):
                                raise VoiceError(row['error'])
                            if 'progress' in row:
                                self.loading = {'part': round(row['progress'], 3)}
                    self.state_ = None
                else:
                    self.model().install(lambda part: setattr(self, 'loading', {'part': round(part, 3)}))
                self.loading = None
            except Exception as error:  # whatever it was: the author reads it and can try again
                self.loading = {'part': 0, 'error': _plain(error, '语音识别组件未能安装。')}
            self.assistant.publish({'t': 'voice'})
        threading.Thread(target=run, daemon=True).start()

    # ── one stretch of talking ──
    def start(self, given):
        with self.lock:
            self.cancel()
            link = next((x for x in self.assistant.connections() if x['id'] == given.get('link')), None)
            kind = ears_of(link, given.get('model')) if link and self.settings()['source'] == 'auto' and link['id'] not in self.refused else None
            near, words = self._near(), list(dict.fromkeys(self._names(given)[:80] + TERMS))
            if near and kind is CodexEars:  # a side thread takes 2.5 to 5 s: only where nothing here can listen
                kind = None
            if not near and not kind:
                raise VoiceError('尚未安装本机语音识别。')
            hands_free = bool(given.get('handsFree'))
            turn = self.turn = {'near': near, 'kind': kind, 'link': link, 'words': words, 'free': hands_free, 'pcm': bytearray(), 'finals': queue.Queue(), 'jobs': [], 'level': _Level()}
            if near:
                try:
                    near.call(b'S', json.dumps({'names': words, 'handsFree': hands_free}).encode())
                except VoiceError:
                    if not kind:
                        self.turn = None
                        raise
                    turn['near'] = None
            if kind and kind != 'clip':
                threading.Thread(target=self._warm, args=(turn,), daemon=True).start()
            return {'ok': True, 'live': bool(turn['near']), 'tool': link['name'] if kind else ''}

    def _names(self, given):
        """People of the scene first, then those of the mod, then the cast of the original."""
        import assistant_rules
        own = []
        try:
            store = self.assistant.server.store
            for path in [store.cfg_files(store.project(given['project'])).get('PersonCfg.json')] if given.get('project') else ():
                if not path:
                    continue
                own += [str(r.get('name') or '') for r in json.loads(path.read_text(encoding='utf-8-sig')).values() if isinstance(r, dict)]
        except Exception:
            pass  # only a hint for the recogniser
        return [n for n in dict.fromkeys([str(n) for n in given.get('names') or []] + own + list(assistant_rules._book()['people'])) if 2 <= len(n) <= 12]

    def _warm(self, turn):
        """Have the tool ready by the time the sentence is over. Two quick starts wait for each other and share one."""
        with self.warming:
            self._warm_up(turn)

    def _warm_up(self, turn):
        with self.lock:
            if self.far and self.far_link == turn['link']['id']:
                return
            old, self.far, self.far_link = self.far, None, None
        if old:
            old.close()
        try:
            folder = self.assistant.root / 'work' / 'speech'
            folder.mkdir(parents=True, exist_ok=True)
            far = turn['kind'](self.assistant._keyed(turn['link']), folder)
            with self.lock:
                self.far, self.far_link = far, turn['link']['id']
        except Exception as error:  # the tool's own fault: say so once and use this computer from now on
            wording.keep(error, '语音识别：' + turn['link']['name'])
            self.refused[turn['link']['id']] = True

    def _clip(self, pcm):
        folder = self.assistant.root / 'work' / 'speech'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'{secrets.token_hex(8)}.wav'
        with wave.open(str(path), 'wb') as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes(bytes(pcm))
        return path

    def _understand(self, turn, pcm, draft):
        """The finished sentence: from the tool when it can hear, else as understood here."""
        if turn['kind'] in (None, 'clip') or len(pcm) < RATE // 2:
            return draft
        box = queue.Queue(1)

        def ask():
            clip = self._clip(pcm)
            try:
                for _ in range(60):
                    if self.far or turn['link']['id'] in self.refused:
                        break
                    time.sleep(.25)
                box.put((self.far.hear(clip, turn['words']) if self.far else '', ''))
            except Exception as error:
                box.put(('', '语音识别失败：' + _plain(error, wording.UNKNOWN + '。')))
            finally:
                clip.unlink(missing_ok=True)
        threading.Thread(target=ask, daemon=True).start()
        try:
            text, problem = box.get(timeout=3 if draft else 30)  # with a draft at hand nobody waits longer than this
        except queue.Empty:
            text, problem = '', '语音识别超时。'
        if not text and not draft and problem:
            raise VoiceError(problem)
        return fix_names(text, turn['words']) or draft

    def audio(self, pcm):
        with self.lock:  # a restart in between waits for this packet, and the next packet for the restart
            return self._audio(pcm)

    def _audio(self, pcm):
        turn = self.turn
        if not turn:
            raise VoiceError('语音识别已中断，请重新开始。')
        turn['pcm'] += pcm
        if len(turn['pcm']) > RATE * 2 * 600:  # ten minutes in one breath: something is wrong, keep the end
            del turn['pcm'][:RATE * 2 * 60]
        row, paused = turn['near'].call(b'A', pcm) if turn['near'] else {'text': '', 'final': ''}, turn['level'].ended(pcm)
        row = {**row, 'text': _tidy(row.get('text')), 'final': _tidy(row.get('final'))}
        if turn['free'] and not turn['level'].spoken and len(turn['pcm']) > RATE * 4:
            del turn['pcm'][:-RATE * 4]  # nobody has spoken since the last sentence: two seconds are enough
        if row.get('final') and self._silent(turn):  # models invent a syllable now and then when nobody speaks
            row['final'] = ''
        ended = row.get('final') if turn['near'] else turn['free'] and paused
        if turn['free'] and ended:
            said, turn['pcm'], turn['level'].spoken = turn['pcm'], bytearray(), 0
            if turn['kind'] in (None, 'clip'):
                turn['finals'].put({'final': row.get('final') or '', **self._attach(turn, said)})
            else:
                before = turn['jobs'][-1] if turn['jobs'] else None
                job = threading.Thread(target=self._sentence, args=(turn, said, row.get('final') or '', before), daemon=True)
                turn['jobs'].append(job)
                job.start()
        out = {'text': row.get('text') or '', 'draft': row.get('final') or ''}
        if not turn['finals'].empty():
            out |= turn['finals'].get_nowait()
        return out

    @staticmethod
    def _silent(turn):
        spoken, turn['level'].spoken = turn['level'].spoken, 0
        return spoken < .2

    def _sentence(self, turn, pcm, draft, before):
        """One sentence of continuous talking. They are handed over in the order in which they were said."""
        try:
            row = {'final': self._understand(turn, pcm, draft)}
        except VoiceError as error:
            row = {'final': draft, 'problem': _plain(error)}
        if before:
            before.join(40)
        turn['finals'].put(row)

    def _attach(self, turn, pcm):
        """A tool that takes sound in a message gets the recording itself."""
        if turn['kind'] != 'clip' or len(pcm) < RATE // 2:
            return {}
        path, ident = self._clip(pcm), SPOKEN + secrets.token_hex(16)[len(SPOKEN):]
        inbox = self.assistant.root / 'inbox'
        inbox.mkdir(parents=True, exist_ok=True)
        for old in inbox.glob(SPOKEN + '*'):  # recordings that never went out with a message
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)
        size = path.stat().st_size
        os.replace(path, inbox / ident)
        return {'clip': {'id': ident, 'name': '语音.wav', 'size': size}}

    def stop(self):
        with self.lock:
            turn, self.turn = self.turn, None
        if not turn:
            return {'final': ''}
        try:
            draft = _tidy(turn['near'].call(b'E').get('final')) if turn['near'] else ''
        except VoiceError:
            if not turn['kind']:
                raise
            draft, turn['near'] = '', None  # the tool still has the recording
        if self._silent(turn):
            draft, turn['pcm'] = '', bytearray()
        for job in turn['jobs']:
            job.join(30)
        finals = []
        while not turn['finals'].empty():
            finals.append(turn['finals'].get_nowait())
        rest = {'final': self._understand(turn, turn['pcm'], draft), **self._attach(turn, turn['pcm'])} if draft or not turn['near'] and turn['pcm'] else {'final': ''}
        return {**rest, 'draft': draft, **({'earlier': finals} if finals else {})}

    def cancel(self):
        turn, self.turn = self.turn, None
        if turn and turn['near']:
            try:
                turn['near'].call(b'E')
            except VoiceError:
                pass
        return {'ok': True}

    def close(self):
        self.cancel()
        for ears in (self.near, self.far):
            if ears:
                ears.close()
        self.near = self.far = self.far_link = None


if __name__ == '__main__' and '--voice-worker' in sys.argv:  # source checkout and Mac
    worker(*sys.argv[-2:])
