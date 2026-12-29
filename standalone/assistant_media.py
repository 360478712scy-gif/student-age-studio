"""Pictures and sounds from services the author signed up for. The key stays in the editor; the AI tool never sees it.

Most picture services speak the same dialect and differ in four places only: where reference pictures go, how
transparency and size are asked for, and where the result is. Those differences are the table below.
"""
import base64
import binascii
import http.client
import io
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import assistant_links as links
import wording

RATIOS = {'1:1': 1, '16:9': 16 / 9, '9:16': 9 / 16, '3:2': 1.5, '2:3': 2 / 3, '4:3': 4 / 3, '3:4': .75, '21:9': 21 / 9}
IMAGE = {
    'ark': {'name': '火山方舟', 'base': 'https://ark.cn-beijing.volces.com/api/v3', 'models': ['doubao-seedream-5-5-261028', 'doubao-seedream-5-0-pro-260628', 'doubao-seedream-5-0-flash-260915'], 'refs': 'image', 'alpha': True, 'size': 'wh', 'more': {'watermark': False, 'response_format': 'b64_json', 'output_format': 'png'}},
    'bailian': {'name': '阿里百炼', 'base': 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'models': ['qwen-image-2.1-pro', 'qwen-image-3.0-pro', 'qwen-image-2.1-turbo'], 'refs': 'image', 'alpha': None, 'size': 'wh', 'more': {'response_format': 'b64_json', 'n': 1}},
    'tencent': {'name': '腾讯混元', 'base': 'https://tokenhub.tencentmaas.com/v1', 'models': ['hy-image-v3.5'], 'kind': 'tencent', 'alpha': True},
    'minimax': {'name': 'MiniMax', 'base': 'https://api.minimax.cn/v1', 'models': ['MiniMax-H3-Image', 'MiniMax-H3-Image-Highspeed'], 'refs': 'edits', 'alpha': False, 'size': 'area', 'more': {'response_format': 'b64_json', 'output_format': 'png', 'n': 1}},
    'zhipu': {'name': '智谱', 'base': 'https://open.bigmodel.cn/api/paas/v4', 'models': ['glm-image', 'cogview-4'], 'refs': None, 'alpha': False, 'size': 'wh32'},
    'siliconflow': {'name': '硅基流动', 'base': 'https://api.siliconflow.cn/v1', 'models': ['Qwen/Qwen-Image-Edit-2509', 'Kwai-Kolors/Kolors'], 'refs': 'images', 'alpha': False, 'size': 'image_size'},
    'openai': {'name': 'OpenAI', 'base': 'https://api.openai.com/v1', 'models': ['gpt-image-2.6-sunburst', 'gpt-image-2.6-flare'], 'refs': 'edits', 'mask': True, 'alpha': True, 'size': 'wh16', 'more': {'output_format': 'png', 'quality': 'high', 'n': 1}},
    'gemini': {'name': 'Google Gemini', 'base': 'https://generativelanguage.googleapis.com/v1beta', 'models': ['gemini-nano-banana-3', 'gemini-3-pro-image'], 'kind': 'gemini', 'alpha': True},
    'openrouter': {'name': 'OpenRouter', 'base': 'https://openrouter.ai/api/v1', 'models': ['google/gemini-nano-banana-3', 'openai/gpt-image-2.6-sunburst', 'bytedance-seed/seedream-5-5'], 'refs': 'input_references', 'alpha': True, 'size': 'ratio'},
    'custom': {'name': '其他接口（OpenAI 格式）', 'base': '', 'models': [], 'refs': 'edits', 'alpha': None, 'size': 'wh16', 'more': {'n': 1}},
}
AUDIO = {
    'ark': {'name': '火山方舟', 'base': 'https://ark.cn-beijing.volces.com/api/v3', 'models': ['doubao-seed-audio-1-5-261128']},
    'elevenlabs': {'name': 'ElevenLabs', 'base': 'https://api.elevenlabs.io', 'models': ['music_v2_5']},
    'gemini': {'name': 'Google Lyria', 'base': 'https://generativelanguage.googleapis.com/v1beta', 'models': ['lyria-4', 'lyria-3.5']},
}
SECRET = ('authorization', 'x-goog-api-key', 'xi-api-key')  # the headers that carry the author's key
SIZES = {'立绘': (1024, 2304), '表情': (1024, 1024), '背景': (2560, 1440), 'CG': (2560, 1440), '图标': (1024, 1024), '头像': (1024, 1024), '配图': (1152, 864)}


def _error(text, code='error', cause=''):
    import studio_agent
    return studio_agent.AgentError(text, code=code, cause=cause)


def _refused(said, hint='', status=0, what='服务拒绝了请求', code='media_failed'):
    """What a service complains about: its own words when they are Chinese, else the cause as far as it is known. The original goes to the AI and into the error log."""
    import assistant
    own = wording.words(said) if wording.chinese(said) else ''
    if own != said:
        wording.keep(said, '图片与音频接口')
    if own:
        return _error(f'{hint}服务返回：{own}', code, said)
    return _error(hint or assistant._cause(said, talk=False) or f'{"服务暂时不可用" if status >= 500 else what}{f"（错误 {status}）" if status else ""}。详细原因已写入错误日志。', code, said)


HINTS = {401: '密钥无效或已过期。', 402: '账户余额不足。', 403: '该密钥没有使用此模型的权限，或模型尚未在控制台开通。', 404: '接口地址或模型名称不正确。', 429: '请求过于频繁，或额度已用完。'}


def _why(raw, status):
    """The service's own words, shortened."""
    try:
        value = json.loads(raw)
    except ValueError:
        return re.sub(r'<[^<>]*>|\s+', ' ', raw).strip()[:200] or str(status)
    value = value[0] if isinstance(value, list) and value else value
    if isinstance(value, dict):
        for found in (value.get('error'), value.get('message'), value.get('detail'), value.get('msg'), (value.get('base_resp') or {}).get('status_msg') if isinstance(value.get('base_resp'), dict) else None):
            if isinstance(found, list):
                found = '；'.join(str(d.get('msg') or d) if isinstance(d, dict) else str(d) for d in found)
            text = found.get('message') if isinstance(found, dict) else found
            if text:
                return str(text)[:300]
    return raw[:300]


class _Same(urllib.request.HTTPRedirectHandler):
    """The key goes to the host it was meant for and to no other."""

    def redirect_request(self, request, file, code, message, headers, new):
        made = super().redirect_request(request, file, code, message, headers, new)
        if made and urllib.parse.urlsplit(new).netloc != urllib.parse.urlsplit(request.full_url).netloc:
            for name in [n for n in made.headers if n.lower() in SECRET]:
                made.remove_header(name)
        return made


def _call(url, body=None, headers=None, timeout=600, method=None):
    keys = [v.removeprefix('Bearer ') for k, v in (headers or {}).items() if k.lower() in SECRET and len(v) > 12]

    def told(text):  # some services repeat the key in their complaint
        for key in keys:
            text = text.replace(key, '……')
        return text
    try:
        data = body if body is None or isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8', 'replace')
        request = urllib.request.Request(url, data, {'Content-Type': 'application/json', 'User-Agent': 'ModEditor/2.0', **(headers or {})}, method=method)
        with urllib.request.build_opener(_Same, urllib.request.HTTPSHandler(context=links.secure())).open(request, timeout=timeout) as answer:
            return answer.read(), answer.headers
    except urllib.error.HTTPError as error:
        text = told(_why(error.read().decode('utf-8', 'replace'), error.code))
        failed = _refused(text, HINTS.get(error.code, ''), error.code)
        failed.status = error.code
        raise failed from None
    except TimeoutError:
        raise _error('生成超时。该请求可能仍在计费，未自动重试。', 'media_timeout') from None
    except http.client.HTTPException:
        raise _error('连接在传输途中中断。该请求可能已经计费，未自动重试。', 'media_broken') from None
    except OSError as error:
        reason = getattr(error, 'reason', None) or error
        wording.keep(error, '图片与音频接口')
        raise _error('生成超时。该请求可能仍在计费，未自动重试。' if isinstance(reason, TimeoutError) else f'无法连接服务：{wording.why(error)}。', 'media_offline', told(str(reason))) from None
    except ValueError:
        raise _error('接口地址或密钥的格式无效。请检查地址是否以 https:// 开头，密钥中是否混入了其他文字。', 'media_setup') from None


def _form(fields, files):
    """(body, header) of an upload form, for services that know the older way of sending pictures. files: [(name, bytes, type)]."""
    edge, parts = 'studio' + secrets.token_hex(12), []
    for name, value in fields.items():
        parts.append(f'--{edge}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode('utf-8', 'replace'))
    for n, (name, raw, kind) in enumerate(files):
        parts += [f'--{edge}\r\nContent-Disposition: form-data; name="{name}"; filename="{n}.{kind.split("/")[-1]}"\r\nContent-Type: {kind}\r\n\r\n'.encode(), raw, b'\r\n']
    return b''.join([*parts, f'--{edge}--\r\n'.encode()]), {'Content-Type': 'multipart/form-data; boundary=' + edge}


def _answered(raw):
    """The answer as a dictionary. A web page or an empty answer usually means that the address is not the right one."""
    try:
        value = json.loads(raw)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise _error('服务返回的内容无法识别。请检查接口地址是否正确。', 'media_answer')
    if value.get('error') and not any(value.get(k) for k in ('data', 'images', 'steps', 'choices', 'content')):
        raise _refused(_why(raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else raw, 200))
    return value


def _blocks(value, kind):
    """The data of the pictures or sounds in Google's answers."""
    return [c['data'] for s in value.get('steps') or [] if isinstance(s, dict) for c in s.get('content') or [] if isinstance(c, dict) and c.get('type') == kind and c.get('data')]


def _data_url(path):
    """A reference picture, reduced to what every service accepts."""
    from PIL import Image
    import art_kit
    import assistant_art
    im = assistant_art._open(path)
    alpha = art_kit.transparent(im) or im.getchannel('A').getextrema()[0] < 250
    im = im if alpha else im.convert('RGB')
    im.thumbnail((2048, 2304), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, 'PNG' if alpha or im.width * im.height < 2_400_000 else 'JPEG', **({} if alpha else {'quality': 94}))
    kind = 'png' if out.getvalue()[:4] == b'\x89PNG' else 'jpeg'
    return f'data:image/{kind};base64,' + base64.b64encode(out.getvalue()).decode()


def _ratio(w, h):
    return min(RATIOS, key=lambda k: abs(RATIOS[k] / (w / h) - 1) if RATIOS[k] > w / h else abs((w / h) / RATIOS[k] - 1))


def _sized(style, w, h):
    if style == 'area':
        return {'aspect_ratio': _ratio(w, h), 'area': '2K'}
    if style == 'ratio':
        return {'aspect_ratio': _ratio(w, h), 'resolution': '2K'}
    if style == 'image_size':
        return {'image_size': '1024x1024' if .8 < w / h < 1.25 else '1280x720' if w > h else '720x1280'}
    step = {'wh16': 16, 'wh32': 32}.get(style, 8)
    if style == 'wh32':
        k = min(1, 2048 / max(w, h))
        w, h = max(1024, w * k), max(1024, h * k)
    return {'size': f'{round(w / step) * step}x{round(h / step) * step}'}


def _decoded(text):
    try:
        return base64.b64decode(str(text).split(',', 1)[1] if str(text).startswith('data:') else text)
    except (binascii.Error, ValueError, IndexError):
        raise _error('服务返回的内容已损坏。请再试一次。', 'media_answer') from None


def _fetch(url):
    """A result the service only points at. Never a file on this computer."""
    if str(url).startswith('data:'):
        return _decoded(url)
    if not re.match(r'https?://', str(url), re.I):
        raise _error('服务返回的地址无效。', 'media_answer')
    return _call(url, timeout=180)[0]


def _setup(assistant, what, table):
    given = (assistant.settings().get('media') or {}).get(what) or {}
    spec = table.get(given.get('provider'))
    if not spec:
        raise _error(f'尚未设置{"图片" if what == "image" else "音频"}接口。请告诉作者：可在“工坊设置 › AI 助手”中填写。', 'no_media')
    key = assistant.secrets.get('media:' + given['provider']) or ''
    if not key and given['provider'] != 'custom':
        raise _error(f'{spec["name"]}尚未填写密钥。请告诉作者在“工坊设置 › AI 助手”中填写。', 'no_media')
    return spec, given, key, (given.get('base') or spec['base']).rstrip('/'), given.get('model') or (spec['models'] or [''])[0]


# ── pictures ──
def picture(assistant, prompt, size=(1024, 1024), refs=(), transparent=False, mask=None):
    """PNG or JPEG bytes from the author's picture service. mask: a picture as large as the first reference, clear where it
    may be drawn anew; services that know no masks go by the words alone."""
    spec, given, key, base, model = _setup(assistant, 'image', IMAGE)
    w, h, images = *size, [_data_url(p) for p in refs]
    bearer = {'Authorization': 'Bearer ' + key} if key else {}
    if transparent and spec['alpha'] is not True:
        prompt += '\n背景为单一纯绿色 #00B140，没有地面、影子与光晕。' if re.search(r'[\u4e00-\u9fff]', prompt) else '\nPlain flat background, exactly #00B140, no floor, no shadow, no glow.'
    if spec.get('kind') == 'gemini':
        form = {'type': 'image', 'aspect_ratio': _ratio(w, h), 'image_size': '2K' if w * h > 1_100_000 else '1K', 'mime_type': 'image/png', **({'background': 'transparent'} if transparent else {})}
        parts = [{'type': 'image', 'mime_type': re.match(r'data:([^;]+)', u)[1], 'data': u.split(',', 1)[1]} for u in images] + [{'type': 'text', 'text': prompt}]
        raw, _ = _call(base + '/interactions', {'model': model, 'store': False, 'input': parts, 'response_format': form}, {'x-goog-api-key': key, 'Api-Revision': '2026-05-20'})
        hit = next(iter(_blocks(_answered(raw), 'image')), None)
    elif spec.get('kind') == 'tencent':
        content = [{'type': 'image_url', 'image_url': {'url': u}} for u in images] + [{'type': 'text', 'text': prompt}] if images else prompt
        raw, _ = _call(base + '/wand/hunyuan-image/generation', {'model': model, 'task_type': 'image2image' if images else 'text2image', 'generation_mode': ('transparent_local_edit' if images else 'transparent_normal') if transparent else 'single_non_local_edit' if images else 'single_non_realistic', **_sized('wh16', w * min(1, 2048 / max(w, h)), h * min(1, 2048 / max(w, h))), 'messages': [{'role': 'user', 'content': content}]}, bearer)
        found = [((c.get(part) or {}).get('image') or {}).get('url') for c in _answered(raw).get('choices') or [] if isinstance(c, dict) for part in ('delta', 'message') if isinstance(c.get(part), dict)]
        hit = next((_fetch(u) for u in found if u), None)
    else:
        body, path = {'model': model, 'prompt': prompt, **_sized(spec['size'], w, h), **(spec.get('more') or {})}, '/images/generations'
        if transparent and spec['alpha']:
            body['background'] = 'transparent'
        if images:
            if spec['refs'] is None:
                raise _error(f'{spec["name"]}不支持参考图。请更换图片接口，或改用不需要参考图的做法。', 'no_reference')
            if spec['refs'] == 'edits':
                path, body['images'] = '/images/edits', [{'image_url': u} for u in images]
                if mask and spec.get('mask'):
                    body['mask'] = {'image_url': _data_url(mask)}
            elif spec['refs'] == 'images' and re.match(r'https://[^/]*\.siliconflow\.com(/|$)', base):  # the address outside China counts them up instead
                body.update({'image' + ('' if n == 0 else str(n + 1)): u for n, u in enumerate(images[:3])})
            elif spec['refs'] == 'images':
                body['images'] = [{'url': u} for u in images]
            elif spec['refs'] == 'input_references':
                body['input_references'] = [{'type': 'image_url', 'image_url': {'url': u}} for u in images]
            else:
                body['image'] = images
        if spec is IMAGE['siliconflow'] and 'edit' in model.casefold():
            body.pop('image_size', None)  # these models keep the size of the picture they are given
        try:
            raw, _ = _call(base + path, body, bearer)
        except Exception as error:
            if spec is not IMAGE['custom'] or not images or getattr(error, 'status', None) not in (400, 415, 422):
                raise
            send = [('image' if len(images) == 1 else 'image[]', base64.b64decode(u.split(',', 1)[1]), re.match(r'data:([^;]+)', u)[1]) for u in images]
            form, kind = _form({k: v for k, v in body.items() if k != 'images'}, send)
            try:
                raw, _ = _call(base + path, form, {**bearer, **kind})
            except Exception:
                raise error from None  # what was said about the first try is the more telling
        answer = _answered(raw)
        found = answer.get('data') or answer.get('images') or []
        first = found[0] if isinstance(found, list) and found else {}
        first = first if isinstance(first, dict) else {'url': first}  # some relays send the bare address
        if first.get('error'):
            raise _refused(str(first['error'].get('message') if isinstance(first['error'], dict) else first['error'])[:200], what='服务未能生成图片')
        hit = first.get('b64_json') or (_fetch(first['url']) if first.get('url') else None)
    if not hit:
        raise _error('服务没有返回图片，可能被内容审核拦截。请调整描述后再试。', 'media_empty')
    return (_decoded(hit) if isinstance(hit, str) else hit), spec


def _save(h, raw, name, tail):
    folder = h.session.work / 'generated'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (re.sub(r'[^\w\u4e00-\u9fff-]+', '-', str(name or '')).strip('-')[:40] + '-' + time.strftime('%H%M%S') + secrets.token_hex(2) + tail)
    path.write_bytes(raw)
    return path


def generate_image(h, a):
    from PIL import Image
    import art_kit
    import assistant_art
    prompt = str(a.get('prompt') or '').strip()
    if not prompt:
        raise _error('请写明 prompt。')
    want = re.sub(r'\s*[xX×*＊]\s*', 'x', str(a.get('size') or '1024x1024').strip())
    size = SIZES.get(want) or (tuple(map(int, want.split('x'))) if re.fullmatch(r'\d{3,4}x\d{3,4}', want) else None)
    if not size:
        raise _error(f'size 可写用途：{"、".join(SIZES)}，或宽x高，例如 1024x1536：{want}。')
    refs = [Path(str(p)).expanduser() for p in a.get('references') or []][:8]
    mask = Path(str(a['mask'])).expanduser() if a.get('mask') else None
    missing = [str(p) for p in [*refs, *([mask] if mask else [])] if not p.is_file()]
    if missing:
        raise _error('未找到参考图：' + '、'.join(missing))
    if mask:
        if not refs:
            raise _error('使用 mask 时，references 的第一张须为底图。')
        first, over = assistant_art._open(refs[0]), assistant_art._open(mask)
        if first.size != over.size or over.getchannel('A').getextrema()[0] > 0:
            raise _error('mask 须与底图同样大小，并以透明处标出重画范围。')
    raw, spec = picture(h.assistant, prompt, size, refs, bool(a.get('transparent')), mask)
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            kind, shown = im.format, im.convert('RGBA')
            alpha = art_kit.transparent(shown)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        page = raw[:200].lstrip()[:1] in (b'<', b'{', b'')
        raise _error('服务返回的不是图片。请再试一次，或检查接口地址。' if page else f'服务返回的图片已损坏，或格式无法识别，原文件保存在：{_save(h, raw, a.get("name") or "图片", ".bin")}', 'bad_picture') from None
    path = _save(h, raw, a.get('name') or '图片', '.' + {'JPEG': 'jpg', 'WEBP': 'webp'}.get(kind, 'png'))
    h.assistant._put(h.session, {'k': 'image', 'path': str(path), 'prompt': prompt[:600]})
    note = '' if not a.get('transparent') or alpha else '图片没有透明背景，导入前用 cut_out 去底；prepare_portrait 流程会自动处理。'
    return assistant_art._answer({'file': str(path), 'size': list(shown.size), 'service': spec['name'], 'transparent': alpha, **({'note': note} if note else {})}, art_kit.on(shown) if alpha else shown)


# ── sounds ──
def sound(assistant, prompt, kind='music', seconds=60, loop=False):
    """(bytes, service)"""
    spec, given, key, base, model = _setup(assistant, 'audio', AUDIO)
    provider = given['provider']
    if provider == 'ark':
        text = f'{"纯音乐，没有人声" if kind == "music" else "环境声，没有音乐与人声" if kind == "ambient" else "单个音效，没有音乐与人声"}，全长约 {round(seconds)} 秒{"，首尾可以无缝循环" if loop else ""}。{prompt}'
        raw, _ = _call(base + '/contents/generations', {'model': model, 'content': [{'type': 'text', 'text': text}], 'output_format': 'mp3' if seconds > 30 else 'wav', 'audio_config': {'sample_rate': 44100}, 'watermark': False}, {'Authorization': 'Bearer ' + key})
        content = _answered(raw).get('content')
        found = [x.get('url') for x in (content.get('audios') if isinstance(content, dict) else None) or [] if isinstance(x, dict) and x.get('url')]
        if not found:
            raise _error('服务没有返回音频。请调整描述后再试。', 'media_empty')
        return _fetch(found[0]), spec
    if provider == 'elevenlabs':
        if kind == 'music':
            body = {'model_id': model, 'prompt': prompt, 'music_length_ms': round(max(3, min(600, seconds)) * 1000), 'force_instrumental': True, 'generation_mode': 'loop' if loop else 'track'}
            return _call(base + '/v1/music?output_format=mp3_44100_192', body, {'xi-api-key': key})[0], spec
        body = {'model_id': 'eleven_text_to_sound_v3', 'text': prompt, 'duration_seconds': max(.5, min(30, seconds)), 'loop': bool(loop or kind == 'ambient')}
        return _call(base + '/v1/sound-generation?output_format=mp3_44100_192', body, {'xi-api-key': key})[0], spec
    if kind != 'music':
        raise _error('Google Lyria 只能制作音乐。音效请从原版中选用，或更换音频接口。', 'media_kind')
    raw, _ = _call(base + '/interactions', {'model': model, 'input': f'{prompt}\nInstrumental only, no vocals. About {round(max(45, seconds))} seconds.', 'store': False}, {'x-goog-api-key': key, 'Api-Revision': '2026-05-20'})
    hit = next(iter(_blocks(_answered(raw), 'audio')), None)
    if not hit:
        raise _error('服务没有返回音频。请调整描述后再试。', 'media_empty')
    return _decoded(hit), spec


def generate_audio(h, a):
    import assistant_web
    prompt, kind = str(a.get('prompt') or '').strip(), str(a.get('kind') or 'music')
    if not prompt:
        raise _error('请写明 prompt。')
    if kind not in ('music', 'sound', 'ambient'):
        raise _error('kind 可写：music（音乐）、sound（音效）、ambient（环境音）。')
    seconds = float(a.get('seconds') or {'music': 75, 'sound': 3, 'ambient': 20}[kind])
    raw, spec = sound(h.assistant, prompt, kind, seconds, bool(a.get('loop', kind != 'sound')))
    tail = assistant_web.sound_tail(raw)
    if not tail:  # a page or a message instead of a sound: do not keep it as one
        raise _refused(_why(raw[:2000].decode('utf-8', 'replace'), 200), what='服务没有返回音频', code='media_empty') if raw else _error('服务没有返回音频：内容为空。请稍后再试。', 'media_empty')
    path = _save(h, raw, a.get('name') or {'music': '音乐', 'sound': '音效', 'ambient': '环境音'}[kind], tail)
    h.assistant._put(h.session, {'k': 'audio', 'path': str(path), 'name': str(a.get('name') or '')[:40], 'prompt': prompt[:600]})
    return {'file': str(path), 'service': spec['name'], 'next': f'用 import_assets 导入，as="{kind}"，再用 set_music 或台词的 sound 使用。'}


def generated_files(h, a):
    """What was made in this conversation, for tools that never learn where their own pictures and sounds were saved."""
    for thread in list(getattr(h.session.driver, 'fetches', [])):
        thread.join(90)
    out = [{'file': i['path'], 'kind': 'image' if i['k'] == 'image' else 'audio', **({'about': i['prompt'][:120]} if i.get('prompt') else {})} for i in h.session.data['items'] if i['k'] in ('image', 'audio') and Path(i.get('path') or '').is_file()]
    return {'files': out[-20:][::-1]} if out else {'files': [], 'note': '本次对话尚未生成图片或音频。'}


def _models(raw):
    """Whether this is a list of models. Some services answer a wrong key with 200 and the complaint in it: that is raised like any other refusal."""
    try:
        value = json.loads(raw)
    except ValueError:
        value = None
    if isinstance(value, list):
        return True
    _answered(raw)  # a web page, or {"error": …}
    base, code = value.get('base_resp') if isinstance(value.get('base_resp'), dict) else {}, str(value.get('code') or value.get('status') or '')
    listed = any(isinstance(value.get(k), list) for k in ('data', 'models'))
    fine = value.get('success') is True or str(value.get('code')).lower() in ('0', '200', 'ok', 'success') or base.get('status_code') == 0
    if value.get('success') is False or not listed and not fine and (code.isdigit() or base or any(value.get(k) for k in ('message', 'detail', 'msg'))):
        raise _refused(_why(raw.decode('utf-8', 'replace'), 200), HINTS.get(int(code), '') if code.isdigit() else '')
    return listed


def check(assistant, what):
    """Whether the key works, without generating anything."""
    spec, given, key, base, model = _setup(assistant, what, IMAGE if what == 'image' else AUDIO)
    head = {'x-goog-api-key': key} if given['provider'] == 'gemini' else {'xi-api-key': key} if given['provider'] == 'elevenlabs' else {'Authorization': 'Bearer ' + key}
    unknown = {'ok': True, 'message': '已连接。该服务不提供检查接口，首次生成时确认密钥是否可用。'}
    try:
        if not _models(_call(base + ('/v1/models' if given['provider'] == 'elevenlabs' else '/models'), headers=head, timeout=20)[0]):
            return unknown
    except Exception as error:
        if getattr(error, 'status', 0) in (404, 405):
            return unknown
        wording.keep(error, '检查图片与音频接口')
        return {'ok': False, 'message': wording.told(error, '接口检查未完成。详细原因已写入错误日志。')}
    return {'ok': True, 'message': '密钥可用。'}


def services():
    """For the settings page."""
    show = lambda table: [{'id': k, 'name': v['name'], 'base': v['base'], 'models': v['models'], 'refs': v.get('refs', True) is not None, 'alpha': v.get('alpha') is True} for k, v in table.items()]
    return {'image': show(IMAGE), 'audio': show(AUDIO)}


def tools(assistant):
    from assistant_tools import _tool
    media, out = assistant.settings().get('media') or {}, [_tool('generated_files', '查看生成的文件', '列出本次对话中生成或下载的图片与音频，返回本机路径，最新的在前。自带的图片或声音工具没有给出文件路径时使用。', {})]
    if (media.get('image') or {}).get('provider'):
        out.append(_tool('generate_image', '生成图片', '用作者设置的图片接口生成或改图，返回本机路径。size 写用途：' + '、'.join(SIZES) + '，或 1024x1536。改图时把底图写进 references 的第一张。立绘、表情、服装与有人物的插画先用 prepare_portrait 取得底图或人物设定图与提示词。', {'prompt': {'type': 'string'}, 'name': {'type': 'string'}, 'size': {'type': 'string'}, 'transparent': {'type': 'boolean'}, 'references': {'type': 'array', 'items': {'type': 'string'}, 'description': '本机图片路径，最多八张'}, 'mask': {'type': 'string', 'description': '改图的蒙版：与底图同样大小的 PNG，透明处为重画范围。prepare_portrait 会给出'}}, ['prompt']))
    if (media.get('audio') or {}).get('provider'):
        out.append(_tool('generate_audio', '生成音频', '用作者设置的音频接口制作音乐、音效或环境音，返回本机路径。', {'prompt': {'type': 'string', 'description': '乐器、情绪、速度、结构或声音的来源'}, 'kind': {'type': 'string', 'enum': ['music', 'sound', 'ambient']}, 'seconds': {'type': 'number'}, 'loop': {'type': 'boolean'}, 'name': {'type': 'string'}}, ['prompt']))
    return out


CALLS = {'generated_files': {'run': generated_files, 'free': True}, 'generate_image': {'run': generate_image, 'free': True}, 'generate_audio': {'run': generate_audio, 'free': True}}
