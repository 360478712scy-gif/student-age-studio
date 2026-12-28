"""Nobody reads an English error in the editor: what the system and libraries say is put into Chinese in one place, the same way as in the window."""
import isolate  # noqa: F401  first of all
import argparse
import ast
import errno
import http.client
import io
import json
import re
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import wording

SOURCES = sorted(Path(wording.__file__).parent.glob('*.py'))
LATIN = re.compile('[A-Za-z]{2}')


class Wording(unittest.TestCase):
    def test_every_case_is_put_the_same_way_as_in_the_window(self):
        for text, said in json.loads(Path(__file__).with_name('wording-cases.json').read_text('utf-8')):
            with self.subTest(text):
                self.assertEqual(wording.words(text), said)

    def test_an_exception_is_named_by_its_cause(self):
        for error, said in ((PermissionError(errno.EACCES, 'Permission denied', '/x'), '没有访问权限'), (OSError(errno.ENOSPC, 'No space left on device'), '磁盘空间不足'), (UnicodeDecodeError('utf-8', b'\xff', 0, 1, 'invalid start byte'), '文字编码不是 UTF-8'),
                            (urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED, 'Connection refused')), '连接被拒绝'), (ValueError('图片尺寸过大。'), '图片尺寸过大'), (KeyError('x'), '原因未能识别，详见错误日志'),
                            # These count their errors in ways of their own: 1 is no missing permission here.
                            (ssl.SSLCertVerificationError(1, '[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed'), '网站的安全证书无法验证，请检查系统时间与网络'), (urllib.error.URLError(ssl.SSLError(1, 'wrong version number')), '无法建立安全连接，请检查网络与系统时间'),
                            (socket.gaierror(8, 'nodename nor servname provided, or not known'), '无法找到服务器，请检查网络'), (TimeoutError('timed out'), '等待时间过长'), (urllib.error.HTTPError('http://a', 503, 'Service Unavailable', {}, io.BytesIO()), '服务器暂时不可用（503）'),
                            (http.client.RemoteDisconnected('Remote end closed connection without response'), '连接中断'), (http.client.IncompleteRead(b'', 5), '连接中断，内容不完整'), (zipfile.BadZipFile('File is not a zip file'), '压缩文件已损坏'), (wave.Error('file does not start with RIFF id'), '音频文件已损坏'),
                            (OSError('image file is truncated (3 bytes not processed)'), '文件不完整或已损坏，无法读取'), (BlockingIOError('Another editor holds this file'), '文件正被其他程序占用'), (FileNotFoundError('请先选择游戏目录。'), '请先选择游戏目录'), (ModuleNotFoundError("No module named 'x'"), '程序的组件缺失或不完整')):
            with self.subTest(repr(error)):
                self.assertEqual(wording.why(error), said)
                self.assertEqual(wording.told(error, '未能完成。'), '未能完成。' if '未能识别' in said else said + '。')
            getattr(error, 'close', int)()
        try:
            json.loads('{"a": 1,\n "b" 2}')
        except ValueError as error:
            self.assertEqual(wording.why(error), '内容不是有效的 JSON（第 2 行第 6 列：缺少冒号「:」）')
        lost = RuntimeError('odd')
        lost.__cause__ = PermissionError(errno.EACCES, 'Permission denied')
        self.assertEqual(wording.why(lost), '没有访问权限', 'what lies behind it says more')

    def test_a_chinese_name_inside_an_error_does_not_make_it_chinese(self):
        """Folders, names and pieces of a mod are Chinese. What a library says about them is not, and nobody reads it."""
        unknown = '原因未能识别，详见错误日志'
        for error, said in ((subprocess.CalledProcessError(1, ['open', '/Users/我/素材浏览/CG · 原版']), '外部程序未能正常完成'), (KeyError('天台'), unknown), (ValueError("'天台' is not in list"), unknown), (AttributeError("'str' object has no attribute '天台'"), unknown), (ValueError("invalid literal for int() with base 10: '第三回合'"), unknown),
                            (zipfile.BadZipFile("Bad CRC-32 for file '夏末/雨.png'"), '压缩文件已损坏'), (OSError("cannot identify image file '/Users/我/雨 天.png'"), '文件格式不受支持，无法读取'), (RuntimeError('天台 is not a valid bundle'), unknown), (RuntimeError('“天台”不能读取：No such file or directory'), '“天台”不能读取。未找到所需的文件或设备')):
            with self.subTest(repr(error)):
                self.assertEqual(wording.why(error), said)
                self.assertNotRegex(wording.told(error), LATIN)
        self.assertEqual(wording.output('/Users/我/雨天.mp3: Invalid data found when processing input\n'), '文件不完整或已损坏，无法读取')

    def test_what_a_helper_has_printed_is_named_by_its_cause(self):
        for text, said in (("Traceback (most recent call last):\n  File \"a.py\", line 1\nPermissionError: [Errno 13] Permission denied: '/x'\n", '没有访问权限'), ('ValueError: 未找到原版人物模型：a', '未找到原版人物模型：a'), ('zipfile.BadZipFile: File is not a zip file', '压缩文件已损坏'),
                           ('json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)', '内容不是有效的 JSON：这里缺少一个值'), ('Allocation on device\nThis error means you ran out of memory on your GPU.\n\nTIPS: try a smaller picture', '内存不足'), ('KeyError: 12', ''), ('', '')):
            with self.subTest(text[-40:]):
                self.assertEqual(wording.output(text, ''), said)

    def test_the_original_is_kept_once_and_only_where_something_was_put_into_other_words(self):
        kept = []
        with patch.object(wording, 'keeper', lambda error=None, *, operation, detail: kept.append((type(error).__name__ if error else detail, operation))), patch.dict(wording._kept, clear=True):
            for error in (KeyError('x'), KeyError('x'), 'boom', 'boom', ValueError('图片尺寸过大。'), None, ''):
                wording.keep(error, '测试')
            try:
                try: json.loads('{')
                except ValueError as error: raise ValueError('配置文件无法读取。') from error
            except ValueError as error: wording.keep(error, '读取')
        self.assertEqual(kept, [('KeyError', '测试'), ('boom', '测试'), ('ValueError', '读取')])
        with patch.object(wording, 'keeper', lambda *_, **__: 1 / 0), patch.dict(wording._kept, clear=True):
            wording.keep(KeyError('y'), '测试')  # a log that fails is no second error
        wording.keep(KeyError('z'), '测试')  # nobody has handed in a log

    def test_the_command_line_speaks_chinese(self):
        out, keep = io.StringIO(), (argparse._, argparse.ngettext)
        self.addCleanup(lambda: (setattr(argparse, '_', keep[0]), setattr(argparse, 'ngettext', keep[1])))
        wording.arguments()
        p = argparse.ArgumentParser(prog='studio_cli', description='说明')
        p.add_argument('tool', choices=['甲', '乙'], help='工具'); p.add_argument('--count', type=int, required=True, help='数量')
        for given in (['丙', '--count', '1'], ['甲'], ['甲', '--count', 'x'], ['甲', '--count'], ['甲', '--count', '1', '多余'], ['-h']):
            with patch('sys.stderr', out), patch('sys.stdout', out), self.assertRaises(SystemExit):
                p.parse_args(given)
        self.assertNotRegex(re.sub(r'studio_cli|\bcount\b|COUNT|--help|\btool\b', '', out.getvalue()), LATIN)


class Service(unittest.TestCase):
    """The service itself: what it answers, whatever is asked of it."""

    def serve(self):
        import server
        root = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        for name in ('Mods', 'Workshop', 'Game'):
            (root / name).mkdir()
        app = server.create_server(SimpleNamespace(game=str(root / 'Game'), mods=str(root / 'Mods'), workshop=str(root / 'Workshop'), port=0, web_root=None))
        thread = threading.Thread(target=app.serve_forever, kwargs={'poll_interval': .02}, daemon=True)
        thread.start()
        self.addCleanup(lambda: (app.shutdown(), app.server_close(), thread.join(5)))
        return app

    def ask(self, app, method, path, body=None, **headers):
        link = http.client.HTTPConnection('127.0.0.1', app.server_port, timeout=20)
        self.addCleanup(link.close)
        link.request(method, path, json.dumps(body).encode() if body is not None else None, {'X-Studio-Token': app.token, **({'Content-Type': 'application/json'} if body is not None else {}), **headers})
        answer = link.getresponse()
        return answer.status, answer.reason, answer.headers.get_content_type(), answer.read().decode('utf-8')

    def test_status_lines_and_pages_that_cannot_be_shown_have_no_english(self):
        app = self.serve()
        for method, path in (('GET', '/nothing'), ('GET', '/api/nothing'), ('PUT', '/api/projects'), ('GET', '/api/assets?path=x')):
            with self.subTest(method + ' ' + path):
                status, reason, kind, page = self.ask(app, method, path, Accept='text/html,application/xhtml+xml')
                self.assertEqual((status >= 400, reason, kind), (True, '', 'text/html'))
                self.assertNotRegex(re.sub('<style>.*</style>|<[^>]*>|JSON', '', page), LATIN)
                self.assertRegex(page, '[\u4e00-\u9fff]{4}')
        status, reason, kind, answer = self.ask(app, 'GET', '/nothing')
        self.assertEqual((status, reason, kind, json.loads(answer)['error']), (404, '', 'application/json', '页面不存在。'), 'the editor itself gets what it can read')
        with socket.create_connection(('127.0.0.1', app.server_port), timeout=10) as raw:
            raw.sendall(b'NONSENSE \xff\r\n\r\n')
            self.assertIn('请求格式无效。', b''.join(iter(lambda: raw.recv(4096), b'')).decode('utf-8'))

    def test_a_library_that_complains_in_english_is_quoted_in_the_log_alone(self):
        import server
        app, kept = self.serve(), []
        with patch.object(app.error_logs, 'write', lambda error=None, **more: kept.append(str(error or more.get('detail'))) or 'error.log'), patch.dict(wording._kept, clear=True):
            for error, said in ((server.ApiError('Something odd has happened'), '操作未完成'), (server.ApiError('读取失败：the file is odd'), '读取失败。'), (ValueError("'NoneType' object is not subscriptable"), '操作未完成'), (PermissionError(errno.EACCES, 'Permission denied', '/x/a.json'), '文件访问被拒绝'),
                                (OSError(errno.ENOSPC, 'No space left on device', '/x/a.json'), '磁盘空间不足')):
                with self.subTest(repr(error)), patch.object(app.store, 'project_list', side_effect=error):
                    status, _, _, answer = self.ask(app, 'GET', '/api/projects')
                    text = json.loads(answer)['error']
                    self.assertIn(said, text)
                    self.assertNotRegex(text.replace('/x/a.json', ''), LATIN)
                    self.assertTrue(any(str(error) in k for k in kept), kept)

    def test_what_is_wrong_with_a_json_text_is_told_with_its_place(self):
        import server
        for text, place, part in (('{"a": 1\n "b": [1 2]}', (2, 10), '缺少逗号'), ('{"a" 1}', (1, 6), '缺少冒号'), ('{"a": }', (1, 7), '缺少一个值'), ('{1: 2}', (1, 2), '双引号的字段名'), ('{"a": "b}', (1, 7), '没有结束的双引号'), ('{}\n}', (2, 1), '多余内容'), ('{"a": "\\q"}', (1, 8), '转义'),
                                  ('{"a": "\\u12"}', (1, 9), '十六进制'), ('{\n "NaN": NaN}', (2, 9), '不能使用 NaN'), ('{"a": [1, -Infinity]}', (1, 11), '不能使用 -Infinity'), ('[' * 200000, None, '嵌套的层数过多')):
            with self.subTest(text[:20]):
                found = server.analyze_json_text(text, repair=text.startswith('{"a": 1\n'))['errors'][0]
                self.assertIn(part, found['message'])
                self.assertNotRegex(re.sub('NaN|Infinity', '', found['message']), '[A-Za-z]{3}')
                if place:
                    self.assertEqual((found['line'], found['col']), place)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for raw, said in (('{\n "NaN": NaN}'.encode(), '（第 2 行，第 9 列：无法解析：不能使用 NaN 作为数值）'), ('{"a": "物品"}'.encode('gbk'), '（文字编码不是 UTF-8）'), (b'{"a": 1,\n "b" 2}', '（第 2 行，第 6 列：缺少冒号「:」：字段名后面应该是冒号）')):
            (folder / 'EvtCfg.json').write_bytes(raw)
            with self.subTest(said):
                with self.assertRaises(server.ApiError) as caught:
                    server.read_json(folder / 'EvtCfg.json', {})
                self.assertEqual(caught.exception.message, '配置文件不是有效 JSON，请先修复该文件：EvtCfg.json' + said)

    def test_a_helper_process_that_breaks_off_is_named_by_its_cause_and_quoted_in_the_log(self):
        import server
        folder, kept = Path(self.enterContext(tempfile.TemporaryDirectory())), []
        with patch.object(server.ErrorLogs, 'write', lambda _, error=None, **more: kept.append(str(error.__cause__)) or 'error.log'):
            for printed, said in (('zipfile.BadZipFile: File is not a zip file', '资源读取失败：压缩文件已损坏。请检查游戏文件'), ('KeyError: 12', '资源读取失败。请检查游戏文件')):
                (folder / 'helper.py').write_text(f'import sys\nsys.exit({printed!r})', encoding='utf-8')
                jobs = server.ResourceJobs(SimpleNamespace(game=folder), folder / 'helper.py')
                jobs.run()
                self.assertEqual((jobs.state['status'], jobs.state['message'][:len(said)]), ('error', said))
                self.assertIn(printed, kept[-1])

    def test_what_the_cache_could_not_make_is_told_in_chinese_and_reported_once(self):
        from PIL import UnidentifiedImageError
        from media_warmup import MediaWarmup
        api = SimpleNamespace(atomic_write=lambda *_, **__: None, json_bytes=lambda value: b'')
        warmer, kept = MediaWarmup(SimpleNamespace(store=SimpleNamespace(game=Path('/none'), asset_catalog=SimpleNamespace(api=api)))), []
        warmer.attempts = {}

        def bad(): raise UnidentifiedImageError('cannot identify image file /x/a.png')
        self.assertEqual(warmer.attempt(warmer.server.store, 'file:/x/a.png', 's', bad, tries=1), (False, '图片格式无法识别'))
        self.assertEqual(warmer.said({'message': "cannot identify image file '/x/b.png'"}), '文件格式不受支持，无法读取。', 'written down by an earlier version')
        self.assertEqual(warmer.missed('界面配图', None, "KeyError: 'x'"), '缓存失败')
        with patch.object(warmer, 'scan', side_effect=[OSError(errno.EIO, 'Input/output error')]), patch.object(warmer.wake, 'wait', lambda *_: warmer.stop.set()), patch.object(wording, 'keeper', lambda error=None, **more: kept.append(more['detail'])), patch.dict(wording._kept, clear=True):
            warmer.loop()
        self.assertEqual(warmer.get()['warnings'], ['素材缓存未完成：磁盘读写出错。'])
        self.assertEqual(len(kept), 1)
        for original in ('cannot identify image file /x/a.png', "KeyError: 'x'", 'Input/output error'):
            self.assertIn(original, kept[0])

    def test_helpers_and_neighbours_are_told_in_chinese(self):
        import comfy
        import external_usages
        import studio_mcp
        self.assertEqual(str(comfy.Comfy._failed('ComfyUI 启动失败', "Traceback (most recent call last):\n  File \"main.py\"\nModuleNotFoundError: No module named 'torch'")), 'ComfyUI 启动失败：程序的组件缺失或不完整。')
        self.assertEqual(str(comfy.Comfy._failed('ComfyUI 抠图失败', 'something odd')), 'ComfyUI 抠图失败。')
        self.assertEqual(external_usages._unfinished(TypeError("'NoneType' object is not iterable")), '用途参数尚未完成。')
        with patch('sys.stderr', io.StringIO()):
            told = studio_mcp.Handler.explain(KeyError('x'))
            broken = studio_mcp.respond(SimpleNamespace(handle=lambda _: 1 / 0), {'id': 1})['error']
        self.assertEqual((told['error'], told['cause']), ('操作未完成：原因未能识别，详见错误日志。', "KeyError: 'x'"), 'the AI needs the original, the author does not')
        self.assertEqual((broken['message'], broken['data']), ('操作未完成：原因未能识别，详见错误日志。', 'ZeroDivisionError: division by zero'))


class Sources(unittest.TestCase):
    """New places show themselves: wherever the text of a caught error is taken out of it, it goes through wording before it is handed on."""

    # Raw on purpose, and why nobody reads it in the window.
    HARMLESS = {
        'assistant.py Assistant._answer': 'Assistant.said puts it into Chinese at the end of the answer', 'assistant_polish.py Polish._run': 'the same', 'assistant_reader.py Talk._say': 'kept for whoever tells one refusal from another; Assistant.said puts it into Chinese',
        'assistant_links.py AcpDriver._choose': 'a note, which Assistant._emit puts through said', 'assistant_links.py ClaudeDriver._start': 'only looked through', 'assistant_links.py Wire._read': 'the last words of a tool, for a LinkError and so for said', 'assistant_links.py probe': 'Assistant._probe puts it into Chinese',
        'assistant_media.py _call': 'only compared, and handed to the AI',
        'extract_audio_assets.py extract': 'a list in the cache; the window shows how many', 'extract_game_assets.py extract': 'the same', 'warm_ui_assets.py warm.attempt': 'MediaWarmup.missed reads it', 'portrait_motion.py prepare': 'a note beside the cache that nobody shows',
        'server.py analyze_json_text': 'raw, for config_doctor.mend', 'server.py StudioStore._write_files': 'the journal beside a backup',
    }
    ORIGINALS = {'cause', 'data', 'raw'}  # under these names an answer carries the original for the AI or for a program, never for the window
    THROUGH = {'said', '_plain', '_plainly', '_refused', 'missed', '_failed', '_unfinished', '_why'}  # each of them ends in wording
    OWN = {'ApiError', 'DraftConfigurationError', 'PublishError', 'SteamBridgeError', 'AgentError', 'ComfyError', 'VoiceError', 'SegmentError', 'ProjectSettingsBusy', '_error', 'error'}

    @classmethod
    def taken(cls, node, names):
        """Whether an expression is the text of one of these errors."""
        own = lambda n: isinstance(n, ast.Name) and n.id in names or isinstance(n, ast.BoolOp) and any(map(own, n.values)) or isinstance(n, ast.IfExp) and (own(n.body) or own(n.orelse))
        if isinstance(node, ast.Call):
            called = getattr(node.func, 'id', None) or getattr(node.func, 'attr', None)
            return called in ('str', 'repr', 'format', 'format_exception', 'format_exception_only') and any(map(own, node.args)) or called == 'format_exc' or called == 'getattr' and own(node.args[0]) and getattr(node.args[1], 'value', '') in ('strerror', 'args', 'reason', 'msg')
        if isinstance(node, ast.FormattedValue):
            return own(node.value)
        if isinstance(node, ast.Attribute):
            return node.attr in ('strerror', 'args', 'reason', 'msg') and own(node.value) or node.attr == '__name__' and isinstance(node.value, ast.Call) and getattr(node.value.func, 'id', '') == 'type' and any(map(own, node.value.args))
        return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and any(own(n) for n in ast.walk(node.right))

    @classmethod
    def leaks(cls, tree):
        """[(function, line)] of every such place that neither goes through wording nor only looks at the text."""
        up, out = {c: n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}, set()

        def above(node):
            while node in up:
                node = up[node]
                yield node

        def fine(node):
            for n in above(node):
                if isinstance(n, ast.Compare) or isinstance(n, ast.keyword) and n.arg in cls.ORIGINALS:
                    return True
                if isinstance(n, ast.Dict) and any(isinstance(k, ast.Constant) and k.value in cls.ORIGINALS and node in ast.walk(v) for k, v in zip(n.keys, n.values)):
                    return True
                if isinstance(n, ast.Call) and (ast.unparse(n.func).split('.')[0] in ('wording', 're', 'logging') or (getattr(n.func, 'attr', '') or getattr(n.func, 'id', '')) in cls.THROUGH):
                    return True
                if isinstance(n, ast.stmt):
                    return False
        for handler in ast.walk(tree):
            if isinstance(handler, ast.ExceptHandler) and handler.name:
                other = {t.id for b in handler.body for n in ast.walk(b) if isinstance(n, ast.Assign) and getattr(n.value, 'id', '') == handler.name for t in n.targets if isinstance(t, ast.Name)}
                around = next((n for n in above(handler) if isinstance(n, ast.FunctionDef)), None)
                for body, names in ((handler.body, {handler.name}), (around.body if other and around else [], other)):
                    out |= {('.'.join([n.name for n in above(n) if isinstance(n, (ast.FunctionDef, ast.ClassDef))][::-1]), n.lineno) for b in body for n in ast.walk(b) if cls.taken(n, names) and not fine(n)}
        return out

    def test_no_error_is_handed_on_as_it_came(self):
        seen = set()
        for path in SOURCES:
            if path.name != 'wording.py':
                for where, line in sorted(self.leaks(ast.parse(path.read_text('utf-8')))):
                    place = f'{path.name} {where}'
                    seen.add(place)
                    self.assertIn(place, self.HARMLESS, f'{path.name}:{line} hands on the text of an error as it is. Use wording.why(error) in a sentence or wording.told(error) for a whole one, and wording.keep(error, …) for the original.')
        self.assertEqual(set(self.HARMLESS) - seen, set(), 'no longer needed')

    def test_the_search_itself_finds_what_it_is_made_for(self):
        for bad in ('raise ApiError(str(error))', "raise ApiError(f'失败：{error}')", "return {'message': '失败：' + str(error)}", "out['error'] = error.strerror", "notes.append(getattr(error, 'reason', None) or error.msg)", "x = f'{type(error).__name__}'", "raise ApiError('失败：%s' % error)", "say(getattr(error, 'message', str(error)))"):
            self.assertTrue(self.leaks(ast.parse(f'def f():\n try: pass\n except OSError as error:\n  {bad}')), bad)
        self.assertTrue(self.leaks(ast.parse('def f():\n try: pass\n except OSError as error: problem = error\n raise ApiError(str(problem))')))
        for good in ("raise ApiError(f'失败：{wording.why(error)}。')", "raise ApiError(error.message)", "if 'x' in str(error): raise", "if re.search('x', str(error)): raise", "return {'message': wording.told(error), 'cause': str(error)}", 'failed.append((name, error.errno))'):
            self.assertFalse(self.leaks(ast.parse(f'def f():\n try: pass\n except OSError as error:\n  {good}')), good)

    @staticmethod
    def texts(node):
        """A text as it stands in the source, with 某 for what is filled in."""
        if isinstance(node, ast.Constant):
            return node.value if isinstance(node.value, str) else '某'
        if isinstance(node, ast.JoinedStr):
            return ''.join(v.value if isinstance(v, ast.Constant) else '某' for v in node.values)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return Sources.texts(node.left) + Sources.texts(node.right)
        return '某'

    def test_what_the_editor_says_itself_is_chinese_and_passes_as_it_is(self):
        count = 0
        for path in SOURCES:
            for node in ast.walk(ast.parse(path.read_text('utf-8'))):
                if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args and (getattr(node.exc.func, 'id', '') or getattr(node.exc.func, 'attr', '')) in self.OWN:
                    text = self.texts(node.exc.args[0]).strip()
                    with self.subTest(f'{path.name}:{node.lineno}'):
                        self.assertTrue(wording.HAN.search(text) or not LATIN.search(text), text)
                        self.assertEqual(wording.words(text), text)
                    count += 1
        self.assertGreater(count, 900)


if __name__ == '__main__':
    unittest.main()
