"""The web for the assistant: download a picture or sound the author asked for, and a plain search and page reader for
tools that have none of their own. Only public addresses; nothing that is downloaded is ever run.
"""
import html
import http.client
import io
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

import assistant_links as links
import wording

AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'
LIMIT = 60 << 20
KINDS = {b'\x89PNG': '.png', b'\xff\xd8\xff': '.jpg', b'GIF8': '.gif', b'BM': '.bmp', b'OggS': '.ogg', b'fLaC': '.flac', b'ID3': '.mp3', b'\xff\xfb': '.mp3', b'\xff\xf3': '.mp3', b'\xff\xf2': '.mp3', b'\xff\xf1': '.aac', b'\xff\xf9': '.aac'}


FAKE = ipaddress.ip_network('198.18.0.0/15')  # what local proxy tools answer with for every public name
DEVICES = re.compile(r'(?:con|prn|aux|nul|com\d|lpt\d)', re.I)  # names Windows keeps for itself


def _error(text, code='error', cause=''):
    import studio_agent
    return studio_agent.AgentError(text, code=code, cause=cause)


def _look_up(host, port):
    """The addresses of a name. Refused when one of them lies inside this computer or the home network, however it is written."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise _error(f'未找到网站：{host}') from None
    for entry in found:
        ip = ipaddress.ip_address(entry[4][0].partition('%')[0])
        if not ip.is_global and ip not in FAKE:
            raise _error('不能访问本机或局域网地址。')
    return [entry[4][0] for entry in found]


def _public(url):
    """The address in the form a request needs, after making sure that it leads to a public place."""
    try:
        part = urllib.parse.urlsplit(url)
        host, port = part.hostname, part.port or (443 if part.scheme == 'https' else 80)
        if part.scheme not in ('http', 'https') or not host:
            raise _error('只能访问 http 或 https 网址。')
        if not host.isascii():
            host = host.encode('idna').decode('ascii')
    except ValueError:  # UnicodeError is one as well
        raise _error('网址无效，应以 http 或 https 开头。') from None
    _look_up(host, port)
    place = f'[{host}]' if ':' in host else host
    return urllib.parse.urlunsplit((part.scheme, place + (f':{part.port}' if part.port else ''), _quoted(part.path), _quoted(part.query), ''))


def _quoted(text):
    return urllib.parse.quote(text, safe=":/?#[]@!$&'()*+,;=%~")


def _dial(address, *more, **kwargs):
    """Visit the very address that was looked at: a name may point elsewhere a moment later. A proxy looks names up itself."""
    host, port = address
    proxies = {urllib.parse.urlsplit(p if '//' in p else '//' + p).hostname for p in urllib.request.getproxies().values() if p}
    return socket.create_connection((host if host in proxies else _look_up(host, port)[0], port), *more, **kwargs)


class _Http(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _dial


class _Https(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _dial


class _HttpHandler(urllib.request.HTTPHandler):
    def http_open(self, request):
        return self.do_open(_Http, request)


class _HttpsHandler(urllib.request.HTTPSHandler):
    def __init__(self):
        super().__init__(context=links.secure())
        self.trust = links.secure()

    def https_open(self, request):
        return self.do_open(_Https, request, context=self.trust)


class _Careful(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, new):
        return super().redirect_request(request, file, code, message, headers, _public(new))


def _get(url, limit=LIMIT, accept='*/*', timeout=40, referer=None, agent=AGENT):
    request = urllib.request.Request(_public(url), headers={'User-Agent': agent, 'Accept': accept, 'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.6', **({'Referer': _quoted(referer)} if referer else {})})
    try:
        with urllib.request.build_opener(_Careful, _HttpHandler, _HttpsHandler).open(request, timeout=timeout) as answer:
            data = answer.read(limit + 1)
            if len(data) > limit:
                raise _error(f'文件超过 {limit >> 20} MB，未下载。')
            if answer.length:  # less has arrived than was announced
                raise _error('下载失败：连接中断，文件不完整。请重试。')
            packed = str(answer.headers.get('Content-Encoding') or '').lower()
            if packed in ('gzip', 'x-gzip', 'deflate'):
                unpack = zlib.decompressobj(47 if data[:2] == b'\x1f\x8b' or data[:1] == b'\x78' else -15)
                data = unpack.decompress(data, limit)
                if unpack.unconsumed_tail:
                    raise _error(f'文件超过 {limit >> 20} MB，未下载。')
            return data, answer.headers, answer.geturl()
    except urllib.error.HTTPError as error:
        raise _error(f'网站拒绝访问（{error.code}）。' + ('可换一个来源。' if error.code in (401, 403, 429) else '')) from None
    except (OSError, ValueError, http.client.HTTPException, zlib.error) as error:
        wording.keep(error, 'AI 助手：访问网页')
        raise _error(f'下载失败：{wording.why(error)}。', cause=str(error)) from None


def sound_tail(data):
    """The file ending of a sound, or nothing when it is something else."""
    tail = _tail(data)
    return tail if tail in ('.ogg', '.flac', '.mp3', '.aac', '.wav', '.m4a') else None


def _tail(data):
    head = data[:16]
    return next((v for k, v in KINDS.items() if head.startswith(k)), None) or ('.webp' if head[8:12] == b'WEBP' else '.wav' if head[8:12] == b'WAVE' else '.m4a' if head[4:8] == b'ftyp' and head[8:11] in (b'M4A', b'mp4', b'iso') else None)


def download_file(h, a):
    """One picture or sound into the conversation's own folder."""
    url = str(a.get('url') or '').strip()
    data, headers, final = _get(url, referer=str(a.get('page') or '') or None)
    tail = _tail(data)
    if not tail:
        text = re.sub(r'<[^>]+>', ' ', data[:600].decode('utf-8', 'replace'))
        raise _error('该网址不是图片或音频文件' + ('，而是网页。请从网页中找到图片的直接地址。' if '<' in data[:200].decode('utf-8', 'replace') else '。'), cause=text.strip()[:120])
    im = None
    if tail in ('.png', '.jpg', '.gif', '.bmp', '.webp'):  # looked at before anything is kept
        import assistant_art
        im = assistant_art._open(io.BytesIO(data))
    folder = h.session.work / 'downloads'
    folder.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r'[^\w\u4e00-\u9fff-]+', '-', str(a.get('name') or Path(urllib.parse.unquote(urllib.parse.urlsplit(final).path)).stem or 'file')).strip('-')[:50] or 'file'
    stem, n = stem + '-1' if DEVICES.fullmatch(stem) else stem, 1
    while True:  # taken by creating it: two downloads at once may want the same name
        path = folder / (f'{stem}-{n}{tail}' if n > 1 else stem + tail)
        try:
            with path.open('xb') as out:
                out.write(data)
            break
        except FileExistsError:
            n += 1
    source = urllib.parse.urlsplit(final).hostname
    result = {'file': str(path), 'bytes': len(data), 'source': source, 'note': '发布模组前，请作者确认该素材允许使用。'}
    if im:
        h.assistant._put(h.session, {'k': 'image', 'path': str(path), 'prompt': '下载自 ' + str(source)})
        return assistant_art._answer({**result, 'size': list(im.size)}, __import__('art_kit').on(im))
    h.assistant._put(h.session, {'k': 'audio', 'path': str(path), 'name': stem})
    return result


LOWER = {i: i + 32 for i in range(65, 91)}  # only these: other letters may change the length of the text


def _without(source, names):
    """The page without these parts, in one walk from front to back: a page full of unclosed tags takes no longer."""
    low, out, at, missing = source.translate(LOWER), [], 0, set()
    for tag in re.finditer(r'<(' + '|'.join(names) + r')\b|<(!--)', low):
        name = tag[1] or tag[2]
        if tag.start() < at or name in missing:
            continue
        end = low.find('-->' if tag[2] else '</' + name, tag.end())
        if end < 0:  # there is no such end any more, so nothing after it needs to be looked through again
            missing.add(name)
            continue
        close = low.find('>', end)
        out.append(source[at:tag.start()])
        at = close + 1 if close >= 0 else len(source)
    return ' '.join([*out, source[at:]])


def _plain(source):
    source = _without(source, ('script', 'style', 'noscript', 'svg', 'nav', 'footer', 'header', 'template'))
    source = re.sub(r'(?i)</t[dh]\s*>', ' | ', source)
    source = re.sub(r'(?i)<(?:br|/p|/div|/li|/h[1-6]|/tr)\b[^<>]*>', '\n', source)
    text = re.sub(r'[ \t\r\f\v]+', ' ', html.unescape(re.sub(r'<[^<>]*>', '', source)))
    return re.sub(r'\n\s*\n+', '\n', re.sub(r' \| ?(?=\n|$)', '', text)).strip()


def _between(source, low, name):
    """What stands in the first element of this name."""
    start = low.find('<' + name)
    start = low.find('>', start) + 1 if start >= 0 else 0
    end = low.find('</' + name, start) if start else -1
    return source[start:end] if end >= 0 else ''


def read_page(h, a):
    data, headers, final = _get(str(a.get('url') or ''), 6 << 20, 'text/html,application/xhtml+xml,text/plain')
    kind = (headers.get_content_type() if headers.get('Content-Type') else 'text/html').lower()
    if not re.fullmatch(r'text/.*|.*[/+](?:html|xml|json)', kind) or data[:5] == b'%PDF-' or any(data.startswith(k) for k in KINDS):
        raise _error(f'该网址不是网页（{kind}）。图片与声音用 download_file 下载；文档请作者自行打开。')
    charset = headers.get_content_charset() or (re.search(rb'charset=["\']?([\w-]+)', data[:3000]) or [b'', b'utf-8'])[1].decode()
    try:
        source = data.decode({'gb2312': 'gb18030', 'gbk': 'gb18030'}.get(charset.lower(), charset), 'replace')  # sites say gb2312 and mean the larger set
    except LookupError:
        source = data.decode('utf-8', 'replace')
    start, title, pictures = max(0, int(a.get('start') or 0)), '', []
    if re.search(r'html|xml', kind):
        title = _plain(_between(source, source.translate(LOWER), 'title'))[:120]
        for tag in re.findall(r'(?i)<img\b[^<>]*>', source):
            for name in ('data-original', 'data-src', 'src'):  # the first two hold the picture on pages that load it late
                link = re.search(r'(?i)[\s"\']' + name + r'\s*=\s*["\']([^"\']+)', tag)
                if link and not link[1].startswith('data:'):
                    pictures.append(urllib.parse.urljoin(final, html.unescape(link[1])))
                    break
        text = _plain(source)
    else:
        text = source.strip()
    return {'url': final, 'title': title, 'text': text[start:start + 9000], **({'more': start + 9000} if len(text) > start + 9000 else {}), 'pictures': list(dict.fromkeys(pictures))[:30]}


def _words(text):
    text = text.lower()
    return set(re.findall(r'[a-z0-9]{3,}', text)) | {m[i:i + 2] for m in re.findall(r'[\u3040-\u30ff\u4e00-\u9fff]{2,}', text) for i in range(len(m) - 1)}


def _fits(query, text):
    """Whether a result has anything to do with what was asked. Very short questions are looked for as they are."""
    words = _words(query)
    return bool(words & _words(text)) or query.lower() in text.lower() or not words and any(w in text.lower() for w in query.lower().split())


def search_images(h, a):
    query = str(a.get('query') or '').strip()
    if not query:
        raise _error('请写明 query。')
    data, _, _ = _get('https://cn.bing.com/images/async?' + urllib.parse.urlencode({'q': query, 'first': 1, 'count': 30, 'mmasync': 1}), 4 << 20, 'text/html')
    out = []
    for raw in re.findall(r'\sm="(\{[^"]+\})"', data.decode('utf-8', 'replace')):
        try:
            m = json.loads(html.unescape(raw))
        except ValueError:
            continue
        if m.get('murl'):
            out.append({'title': _plain(m.get('t') or '')[:80], 'picture': m['murl'], 'page': m.get('purl')})
    out.sort(key=lambda r: not _fits(query, r['title']))
    return {'results': out[:16], 'next': '用 download_file 下载 picture，page 填该图所在网页。'} if out else {'results': [], 'note': '未找到图片，可更换关键词。'}


def search_web(h, a):
    """Bing's result page, then Wikipedia's open search. A page that has nothing to do with the words is dropped:
    result pages made for programs are sometimes filled with unrelated sites."""
    query = str(a.get('query') or '').strip()
    if not query:
        raise _error('请写明 query。')
    out = []
    try:
        data, _, _ = _get('https://cn.bing.com/search?' + urllib.parse.urlencode({'q': query, 'count': 12}), 4 << 20, 'text/html')
        for block in re.findall(r'(?is)<li class="b_algo".*?</li>', data.decode('utf-8', 'replace')):
            link = re.search(r'(?is)<h2[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block)
            body = re.search(r'(?is)<p[^>]*>(.*?)</p>', block)
            row = link and {'title': _plain(link[2])[:120], 'url': html.unescape(link[1]), 'text': _plain(body[1])[:260] if body else ''}
            if row and _fits(query, row['title'] + ' ' + row['text']):
                out.append(row)
    except Exception as error:
        if not hasattr(error, 'code'):
            raise
    if len(out) < 3:
        for site in ('zh', 'en') if re.search(r'[a-zA-Z]{3}', query) else ('zh',):
            try:
                data, _, _ = _get(f'https://{site}.wikipedia.org/w/api.php?' + urllib.parse.urlencode({'action': 'query', 'list': 'search', 'format': 'json', 'srlimit': 6, 'srsearch': query}), 1 << 20, 'application/json', 12, agent='ModEditor/2.0')
                out += [{'title': r['title'], 'url': f'https://{site}.wikipedia.org/wiki/' + urllib.parse.quote(r['title']), 'text': _plain(r.get('snippet') or '')[:260]} for r in json.loads(data)['query']['search']]
            except Exception as error:
                if not hasattr(error, 'code') and not isinstance(error, (KeyError, ValueError)):
                    raise
    return {'results': out[:10]} if out else {'results': [], 'note': '未找到相关结果。可更换关键词，或用 read_page 直接打开已知网址，例如百科词条。'}


# These tools search and read the web by themselves; ours would only be a second, poorer way.
OWN_SEARCH = {'codex', 'claude', 'antigravity', 'gemini', 'dsh', 'opencode'}


def tools(link):
    from assistant_tools import _tool
    out = [_tool('search_images', '搜索图片', '在网上搜索图片，返回图片地址与所在网页。', {'query': {'type': 'string'}}, ['query']),
           _tool('download_file', '下载素材', '下载网上的一张图片或一段声音，返回本机路径，之后用 import_assets 导入。url 写文件的直接地址，page 写它所在的网页。', {'url': {'type': 'string'}, 'page': {'type': 'string'}, 'name': {'type': 'string'}}, ['url'])]
    if link not in OWN_SEARCH:
        out += [_tool('search_web', '联网搜索', '搜索网页，返回标题、网址与摘要。', {'query': {'type': 'string'}}, ['query']),
                _tool('read_page', '读取网页', '读取网页的文字与图片地址。', {'url': {'type': 'string'}, 'start': {'type': 'integer', 'description': '从第几个字开始'}}, ['url'])]
    return out


CALLS = {'search_images': {'run': search_images, 'free': True}, 'download_file': {'run': download_file, 'free': True}, 'search_web': {'run': search_web, 'free': True}, 'read_page': {'run': read_page, 'free': True}}
