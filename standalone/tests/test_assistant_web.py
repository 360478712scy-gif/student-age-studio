"""The assistant on the web: only public addresses, only pictures and sounds, only into the conversation's own folder, and
plain words when a site misbehaves."""
import isolate  # noqa: F401  first of all
import contextlib
import gzip
import html
import http.server
import io
import json
import socket
import socketserver
import tempfile
import threading
import time
import unittest
import warnings
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

import assistant_links
import assistant_web as web
from studio_agent import AgentError

PUBLIC, LOOK, CONNECT = '93.184.216.34', socket.getaddrinfo, socket.socket.connect
TEXT = {'Content-Type': 'text/html; charset=utf-8'}
DEVICES = {'CON', 'PRN', 'AUX', 'NUL', *(f'{port}{n}' for port in ('COM', 'LPT') for n in range(1, 10))}


def picture(kind='PNG', size=(8, 8), colour=(200, 30, 60), mode='RGB', **more):
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, kind, **more)
    return out.getvalue()


def told(result):
    """What the AI tool reads, with or without a picture beside it."""
    return json.loads(result['_content'][0]['text']) if '_content' in result else result


PNG = picture()


class Site(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def handle_error(self, *args):
        pass  # a visitor who hangs up early is part of several tests


class Internet(unittest.TestCase):
    """A made-up internet. Names are looked up in `names` ('address address …', or a function), and whatever address a
    connection asks for, it ends at a small server inside the test. Nothing ever leaves this computer."""
    names = {}

    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(warnings.catch_warnings())
        warnings.filterwarnings('ignore', 'Implicitly cleaning up <HTTPError', ResourceWarning)

    def setUp(self):
        self.root, self.pages, self.asked, self.reached, self.shown = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))), {}, [], [], []
        self.h = SimpleNamespace(session=SimpleNamespace(work=self.root / 'work'), assistant=SimpleNamespace(_put=lambda session, item: self.shown.append(item)))
        test = self

        class Visit(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                url = self.headers['Host'] + self.path
                test.asked.append(SimpleNamespace(method=self.command, url=url, headers=self.headers, body=self.rfile.read(int(self.headers.get('Content-Length') or 0))))
                page = test.pages.get(url.split('?')[0]) or test.pages.get('*')
                page(self) if page else self.send_error(404)
            do_POST = do_GET

            def log_message(self, *args):
                pass
        site = self.enterContext(Site(('127.0.0.1', 0), Visit))
        threading.Thread(target=site.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(site.shutdown)

        def look(host, port=None, *args, **kwargs):
            found = self.names.get(host)
            if found is None:  # numbers in any spelling; every other name is unknown instead of being asked for outside
                return LOOK(host, port, type=socket.SOCK_STREAM, flags=socket.AI_NUMERICHOST)
            return [(socket.AF_INET6 if ':' in ip else socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, port)) for ip in (found() if callable(found) else found).split()]

        def connect(sock, address):
            self.reached.append(address[0])
            return CONNECT(sock, site.server_address)
        plain = SimpleNamespace(wrap_socket=lambda sock, server_hostname=None: sock)  # https without the TLS
        for change in (patch.object(socket, 'getaddrinfo', look), patch.object(socket.socket, 'connect', connect), patch('urllib.request.getproxies', dict), patch.object(assistant_links, 'secure', lambda: plain)):
            self.enterContext(change)

    def put(self, url, body=b'', status=200, headers=()):
        def page(visit):
            visit.send_response(status)
            for name, value in dict(headers).items():
                visit.send_header(name, value)
            visit.end_headers()
            visit.wfile.write(body.encode() if isinstance(body, str) else body)
        self.pages[url] = page

    def raw(self, url, answer):
        self.pages[url] = lambda visit: visit.wfile.write(answer)

    def files(self):
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob('*') if p.is_file())


class Download(Internet):
    names = {'pictures.example': PUBLIC, 'sounds.example': PUBLIC, 'router.example': '192.168.1.1', 'both.example': PUBLIC + ' 127.0.0.1', 'six.example': 'fd00::1', 'tunnel.example': '198.18.0.7'}

    def setUp(self):
        super().setUp()
        self.put('pictures.example/cat.png', PNG)

    def get(self, url='http://pictures.example/cat.png', **given):
        return told(web.download_file(self.h, {'url': url, **given}))

    # ── where it may go ──
    def test_addresses_inside_the_home_are_refused_however_they_are_written(self):
        inside = ['127.0.0.1', '127.0.0.1:8188', '2130706433', '0x7f.1', '0', '10.1.2.3', '169.254.169.254', '[::1]', '[::ffff:192.168.1.1]', '[fe80::1]', 'me:secret@127.0.0.1', 'router.example', 'both.example', 'six.example']
        for host in inside:
            with self.subTest(host), self.assertRaises(AgentError):
                self.get(f'http://{host}/cat.png')
        self.assertEqual((self.reached, self.files()), ([], []))

    def test_only_web_addresses_are_visited(self):
        for url in ('file:///etc/hosts', 'file://localhost/etc/hosts', 'ftp://pictures.example/cat.png', 'data:image/png;base64,R0', 'pictures.example/cat.png', '/etc/hosts', 'http://', ''):
            with self.subTest(url), self.assertRaisesRegex(AgentError, 'http'):
                self.get(url)
        self.assertEqual((self.reached, self.files()), ([], []))

    def test_a_redirect_into_the_home_is_not_followed(self):
        for target in ('http://router.example/admin', 'http://127.0.0.1:8188/view', '//both.example/', 'file:///etc/hosts'):
            self.put('pictures.example/go', status=302, headers={'Location': target})
            with self.subTest(target), self.assertRaises(AgentError):
                self.get('http://pictures.example/go')
        self.assertEqual((set(self.reached), self.files()), ({PUBLIC}, []))

    def test_an_ordinary_redirect_leads_to_the_file(self):
        self.put('pictures.example/go', status=302, headers={'Location': '/files/%E8%8D%89%E8%8E%93.png'})
        self.put('pictures.example/files/%E8%8D%89%E8%8E%93.png', PNG)
        self.assertEqual(Path(self.get('http://pictures.example/go?id=5')['file']).name, '草莓.png')

    def test_the_site_learns_which_page_the_picture_was_found_on(self):
        self.get(page='https://pictures.example/album?id=5')
        self.assertEqual(self.asked[-1].headers['Referer'], 'https://pictures.example/album?id=5', 'many sites refuse a picture without it')

    def test_names_answered_by_a_local_proxy_tool_can_be_visited(self):
        self.put('tunnel.example/cat.png', PNG)
        self.assertEqual(self.get('https://tunnel.example/cat.png')['size'], [8, 8])

    def test_a_name_that_moves_into_the_home_after_the_check_is_not_visited(self):
        answers = iter([PUBLIC])
        with patch.dict(self.names, {'turncoat.example': lambda: next(answers, '127.0.0.1')}), contextlib.suppress(AgentError):
            self.put('turncoat.example/cat.png', PNG)
            self.get('http://turncoat.example/cat.png')
        self.assertNotIn('127.0.0.1', self.reached)

    # ── what it may bring ──
    def test_only_pictures_and_sounds_are_kept_whatever_they_are_called(self):
        kept = {'.png': PNG, '.jpg': picture('JPEG'), '.gif': picture('GIF'), '.bmp': picture('BMP'), '.webp': picture('WEBP'), '.mp3': b'ID3\4' + bytes(40), '.ogg': b'OggS' + bytes(40),
                '.flac': b'fLaC' + bytes(40), '.wav': b'RIFF\x24\0\0\0WAVEfmt ' + bytes(28), '.m4a': b'\0\0\0\x20ftypM4A ' + bytes(20), '.aac': b'\xff\xf1\x50\x80' + bytes(40)}
        for tail, data in kept.items():
            self.put('pictures.example/get.php', data, headers=TEXT)
            file = Path(self.get('http://pictures.example/get.php')['file'])
            self.assertEqual((file.suffix, file.read_bytes()), (tail, data))
        self.assertEqual([i['k'] for i in self.shown], ['image'] * 5 + ['audio'] * 6)
        before = self.files()
        for data in (b'<!doctype html><title>404</title>', b'%PDF-1.7 \xe2\xe3', b'PK\3\4\x14\0', b'MZ\x90\0\3', b'#!/bin/sh\nexit', b'{"error": 1}', b'\0' * 600, b''):
            self.put('pictures.example/cat.png', data, headers={'Content-Type': 'image/png'})
            with self.subTest(data[:9]), self.assertRaises(AgentError):
                self.get()
        self.assertEqual(self.files(), before)

    def test_a_download_stops_at_the_limit(self):
        sent, block = [], b'ID3' + bytes((1 << 20) - 3)

        def endless(visit):
            visit.send_response(200)
            visit.end_headers()
            with contextlib.suppress(OSError):
                while len(sent) < 500:
                    visit.wfile.write(block)
                    sent.append(1)
        self.pages['sounds.example/endless.mp3'] = endless
        with self.assertRaisesRegex(AgentError, '60 MB'):
            self.get('http://sounds.example/endless.mp3')
        self.assertLess(len(sent), 100)
        self.assertEqual((self.files(), self.shown), ([], []))

    def test_half_a_picture_is_refused(self):
        self.put('pictures.example/cat.png', picture(size=(90, 90))[:120])
        self.assertRaises(AgentError, self.get)
        self.assertEqual(self.shown, [])

    def test_a_file_that_is_no_picture_after_all_is_not_left_behind(self):
        self.put('pictures.example/notes.txt', b'BM is how a bitmap starts, and these notes as well.')
        with self.assertRaises(AgentError):
            self.get('http://pictures.example/notes.txt')
        self.assertEqual(self.files(), [])

    def test_a_sound_that_broke_off_is_not_taken_for_whole(self):
        self.raw('sounds.example/song.mp3', b'HTTP/1.0 200 OK\r\nContent-Length: 5000\r\n\r\nID3' + bytes(700))
        with self.assertRaises(AgentError):
            self.get('http://sounds.example/song.mp3')

    # ── where it is put ──
    def test_no_name_leads_out_of_the_folder(self):
        for name in ('../../evil', '/etc/evil', 'C:\\Windows\\evil', '\\\\server\\share', '..', '.', '...', '  ', '-', '.bashrc', 'a\0b\nc', 'cat:stream', 'x' * 5000, '草' * 5000, 7, ['evil'], '', None):
            with self.subTest(str(name)[:20]):
                file = Path(self.get(name=name)['file'])
                self.assertEqual((file.parent, file.read_bytes()), (self.root / 'work/downloads', PNG))
                self.assertRegex(file.name, r'\A\w[\w-]{0,60}\.png\Z')
        for path in ('..%2F..%2Fevil.png', '%2Fetc%2Fevil.png', '..%5C..%5Cevil.png', '', '%00.png'):
            self.put('pictures.example/' + path, PNG)
            with self.subTest(path):
                self.assertEqual(Path(self.get('http://pictures.example/' + path)['file']).parent, self.root / 'work/downloads')
        self.assertTrue(all(f.startswith('work/downloads/') for f in self.files()), self.files())

    def test_names_that_windows_keeps_for_devices_are_not_used(self):
        for name in ('CON', 'nul', 'Aux', 'COM1', 'lpt9'):
            with self.subTest(name):
                self.assertNotIn(Path(self.get(name=name)['file']).stem.upper(), DEVICES)

    def test_a_second_file_of_the_same_name_leaves_the_first_alone(self):
        blue = picture(colour=(0, 0, 255))
        first = Path(self.get(name='背景')['file'])
        self.put('pictures.example/cat.png', blue)
        second = Path(self.get(name='背景')['file'])
        self.assertEqual((first.read_bytes(), second.read_bytes()), (PNG, blue))
        self.assertEqual([i['path'] for i in self.shown], [str(first), str(second)])

    def test_two_downloads_at_once_never_share_a_file(self):
        write, both, songs = Path.write_bytes, threading.Barrier(2), {b'ID3 one', b'ID3 two'}

        def together(path, data):
            with contextlib.suppress(threading.BrokenBarrierError):
                both.wait(2)
            return write(path, data)
        for n, song in enumerate(songs):
            self.put(f'sounds.example/{n}', song)
        with patch.object(Path, 'write_bytes', together):
            threads = [threading.Thread(target=self.get, args=(f'http://sounds.example/{n}',), kwargs={'name': '背景'}) for n in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual({Path(i['path']).read_bytes() for i in self.shown}, songs)

    # ── when it goes wrong ──
    def test_a_site_that_refuses_hangs_up_or_does_not_exist_is_named_in_words(self):
        for status in (403, 404, 429, 500):
            self.put('pictures.example/cat.png', b'<h1>no</h1>', status)
            with self.subTest(status), self.assertRaisesRegex(AgentError, str(status)):
                self.get()
        self.raw('pictures.example/cat.png', b'')
        self.assertRaises(AgentError, self.get)
        with self.assertRaisesRegex(AgentError, 'nowhere.example'):
            self.get('http://nowhere.example/cat.png')

    def test_a_site_that_talks_nonsense_is_an_error_like_any_other(self):
        for answer in (b'\0\1 nonsense\r\n\r\n', b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n400\r\nID3', b'HTTP/1.0 200 OK\r\n' + b'A: b\r\n' * 200 + b'\r\n'):
            self.raw('sounds.example/song.mp3', answer)
            with self.subTest(answer[:12]), self.assertRaises(AgentError):
                self.get('http://sounds.example/song.mp3')

    def test_an_address_that_makes_no_sense_is_an_error_like_any_other(self):
        for url in ('http://pictures.example:99999/', 'http://[::1/', 'http://pictures..example/', f'http://{"a" * 70}.example/'):
            with self.subTest(url), self.assertRaises(AgentError):
                self.get(url)

    def test_a_page_with_a_chinese_address_does_not_stop_the_download(self):
        self.assertEqual(self.get(page='https://wiki.example/词条/草莓')['size'], [8, 8])


class Read(Internet):
    names = {'wiki.example': PUBLIC, 'cn.bing.com': PUBLIC, 'zh.wikipedia.org': PUBLIC, 'en.wikipedia.org': PUBLIC}

    def page(self, body, headers=(('Content-Type', 'text/html'),), **given):
        self.put('wiki.example/page', body, headers=headers)
        return web.read_page(self.h, {'url': 'http://wiki.example/page', **given})

    # ── pages ──
    def test_a_page_becomes_its_title_text_and_pictures(self):
        self.put('wiki.example/old', status=301, headers={'Location': '/items/berry.html'})
        self.put('wiki.example/items/berry.html', '<head><title>草莓 &amp; 樱桃</title><style>p{}</style></head><nav>首页</nav><script>var a = "<p>不要</p>";</script><p>很甜。<br>价格 &lt; 3 元</p>'
                 '<img src="berry.png"><img src="/a.jpg?x=1&amp;y=2"><img src="berry.png"><img src="data:image/gif;base64,R0">', headers=TEXT)
        got = web.read_page(self.h, {'url': 'http://wiki.example/old'})
        self.assertEqual((got['url'], got['title']), ('http://wiki.example/items/berry.html', '草莓 & 樱桃'))
        self.assertTrue(got['text'].endswith('很甜。\n价格 < 3 元'), got['text'])
        self.assertNotRegex(got['text'], '不要|首页|p{}')
        self.assertEqual(got['pictures'], ['http://wiki.example/items/berry.png', 'http://wiki.example/a.jpg?x=1&y=2'])

    def test_a_page_is_read_in_the_writing_it_says_it_uses(self):
        words = '<p>草莓很甜</p>'
        for label, body, headers in (('header', words.encode('gbk'), {'Content-Type': 'text/html; charset=GBK'}), ('page', b'<meta charset="gbk">' + words.encode('gbk'), {}), ('nothing', words.encode(), {}), ('unknown', words.encode(), {'Content-Type': 'text/html; charset=martian'})):
            with self.subTest(label):
                self.assertEqual(self.page(body, headers)['text'], '草莓很甜')

    def test_names_outside_gb2312_survive(self):
        self.assertEqual(self.page('<meta charset="gb2312"><p>陶喆与朱镕基</p>'.encode('gbk'))['text'], '陶喆与朱镕基')

    def test_a_long_page_can_be_read_to_its_end(self):
        whole, got, start = ''.join(f'第{n}句。' for n in range(5000)), '', 0
        while start is not None:
            part = self.page(whole, TEXT, start=start)
            got, start = got + part['text'], part.get('more')
        self.assertEqual(got, whole)
        self.assertEqual(self.page(whole, TEXT, start=10 ** 9)['text'], '')

    def test_pictures_that_load_late_are_found(self):
        self.assertEqual(self.page('<img class="lazy" src="/blank.gif" data-original="/a.jpg"><img src="data:image/gif;base64,R0" data-src="/b.jpg">')['pictures'], ['http://wiki.example/a.jpg', 'http://wiki.example/b.jpg'])

    def test_a_page_that_is_one_large_form_is_not_empty(self):
        self.assertIn('校运会', self.page('<body><form id="aspnetForm" method="post"><h1>通知</h1><p>校运会改到周五。</p></form></body>', TEXT)['text'])

    def test_the_cells_of_a_table_stay_apart(self):
        self.assertRegex(self.page('<table><tr><td>草莓</td><td>10</td><td>25</td></tr></table>', TEXT)['text'], r'草莓\W+10\W+25')

    def test_plain_text_keeps_its_angle_brackets(self):
        words = '写成 <color=red>红字</color>，List<int>，1 < 2'
        self.assertEqual(self.page(words, {'Content-Type': 'text/plain; charset=utf-8'})['text'], words)

    def test_a_picture_or_a_document_is_not_read_as_a_page(self):
        for kind, data in (('image/png', PNG), ('application/pdf', b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n' + bytes(range(256)))):
            with self.subTest(kind), self.assertRaises(AgentError):
                self.page(data, {'Content-Type': kind})

    def test_a_packed_page_is_unpacked(self):
        self.assertEqual(self.page(gzip.compress('<p>草莓很甜</p>'.encode()), {**TEXT, 'Content-Encoding': 'gzip'})['text'], '草莓很甜')

    def test_a_broken_page_takes_no_longer_than_a_whole_one(self):
        def seconds(tail):
            source, start = f'<nav class="x"><a>链接</a><p>文字文字文字文字</p>{tail}\n' * 1500, time.perf_counter()
            web._plain(source)
            return time.perf_counter() - start
        self.assertLess(seconds(''), 40 * max(seconds('</nav>'), .001))

    # ── searching ──
    def found(self, *rows):
        self.put('cn.bing.com/search', ''.join(f'<li class="b_algo"><h2><a href="{url}">{title}</a></h2><p>{text}</p></li>' for title, url, text in rows), headers=TEXT)

    def test_results_that_have_nothing_to_do_with_the_words_are_dropped(self):
        self.found(('校园 <b>樱花</b> 壁纸', 'https://a.example/?x=1&amp;y=2', '春天的校园'), ('网上赌场', 'https://spam.example/', '注册即送'))
        self.put('zh.wikipedia.org/w/api.php', json.dumps({'query': {'search': [{'title': '樱花', 'snippet': '<span>樱花</span>是蔷薇科'}]}}))
        self.assertEqual(web.search_web(self.h, {'query': '校园樱花'})['results'], [{'title': '校园 樱花 壁纸', 'url': 'https://a.example/?x=1&y=2', 'text': '春天的校园'},
                                                                                {'title': '樱花', 'url': 'https://zh.wikipedia.org/wiki/%E6%A8%B1%E8%8A%B1', 'text': '樱花是蔷薇科'}])

    def test_one_search_that_fails_leaves_the_other(self):
        self.put('cn.bing.com/search', status=403)
        self.put('zh.wikipedia.org/w/api.php', json.dumps({'query': {'search': [{'title': '樱花', 'snippet': ''}]}}))
        self.assertEqual([r['title'] for r in web.search_web(self.h, {'query': '樱花'})['results']], ['樱花'])
        self.found(('樱花', 'https://a.example/', ''))
        self.put('zh.wikipedia.org/w/api.php', '<html>not what was asked for</html>')
        self.assertEqual([r['url'] for r in web.search_web(self.h, {'query': '樱花'})['results']], ['https://a.example/'])

    def test_short_words_find_their_pages(self):
        self.found(('猫 - 百科', 'https://a.example/', '猫是哺乳动物'), ('AI 绘画入门', 'https://b.example/', '用 AI 画画'))
        self.assertEqual([[r['url'] for r in web.search_web(self.h, {'query': q})['results']] for q in ('猫', 'AI')], [['https://a.example/'], ['https://b.example/']])

    def test_pictures_that_fit_the_words_come_first_and_broken_entries_are_skipped(self):
        entry = lambda **row: f'<a class="iusc" m="{html.escape(json.dumps(row))}"></a>'
        self.put('cn.bing.com/images/async', entry(murl='https://a.example/car.jpg', purl='https://a.example/', t='汽车') + entry(t='没有地址') + '<a m="{murl: nonsense}"></a>' + entry(murl='https://b.example/berry.jpg', purl='https://b.example/', t='<b>草莓</b>'), headers=TEXT)
        self.assertEqual(web.search_images(self.h, {'query': '草莓'})['results'], [{'title': '草莓', 'picture': 'https://b.example/berry.jpg', 'page': 'https://b.example/'}, {'title': '汽车', 'picture': 'https://a.example/car.jpg', 'page': 'https://a.example/'}])

    def test_an_empty_question_is_not_sent(self):
        for search in (web.search_web, web.search_images):
            self.assertRaises(AgentError, search, self.h, {'query': '  '})
        self.assertEqual(self.asked, [])


if __name__ == '__main__':
    unittest.main()
