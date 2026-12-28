"""What the packagers and their checks agree on. Building a client takes a Mac or a Windows computer; these parts do not."""
import isolate  # noqa: F401  first of all
import ast
import ctypes
import errno
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import app_updates
import wording

ROOT = Path(__file__).resolve().parents[2]


def load(path):
    spec = importlib.util.spec_from_file_location('packaging_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless((ROOT / 'desktop').is_dir() and (ROOT / 'tools').is_dir(), 'the desktop hosts are not part of this copy')
class Packaging(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_the_page_of_a_version_lists_the_clients_that_are_there(self):
        """Windows comes first and does not wait: the Mac client joins the page later, and until then the page says that it is still to come."""
        clients, there, said = load(ROOT / 'tools/publish_client.py'), [], []
        version = clients.APP_VERSION

        def gh(*words, needed=True):
            said.append(words[1])
            if words[1] == 'view' and not needed:
                return bool(there)
            if words[1] == 'upload':
                there.extend(Path(w).name for w in words[3:] if str(w).endswith('.zip'))
            if words[1] == 'edit':
                pages.append(Path(words[words.index('--notes-file') + 1]).read_text(encoding='utf-8'))
            return json.dumps({'assets': [{'name': n} for n in there]})
        pages, files = [], [f'release/StudentAgeStudio-Windows-x64-{version}.zip', f'release/StudentAgeStudio-Mac-arm64-{version}.zip']
        with mock.patch.object(clients, 'gh', gh), mock.patch.dict(os.environ, TAG='v' + version, GITHUB_SHA='0' * 40, GITHUB_REPOSITORY='somebody/something'):
            for name in files:
                with mock.patch.object(sys, 'argv', ['publish_client.py', name]), mock.patch('builtins.print'):
                    clients.main()
        self.assertEqual(said, ['view', 'create', 'upload', 'view', 'edit', 'view', 'upload', 'view', 'edit'])
        link = [f'(https://github.com/somebody/something/releases/download/v{version}/{Path(n).name})' for n in files]
        self.assertEqual([[k in p for k in link] for p in pages], [[True, False], [True, True]])
        self.assertEqual(['随后上传' in p for p in pages], [True, False])
        self.assertEqual(clients.page(version, 'v' + version, 'a/b', [Path(files[0]).name], ['windows']).count('Mac Apple Silicon'), 0)
        self.assertEqual(re.findall(r'(?m)^## (.*)', pages[1]), ['下载客户端', '本版更新', '应用内更新'])
        self.assertFalse(re.findall(r'(?m)^# ', pages[1]))

    def test_a_kind_of_file_travels_with_every_client_and_every_update_or_with_none(self):
        listed = {'package.py': (ROOT / 'desktop/package.py').read_text(encoding='utf-8'), 'build.ps1': (ROOT / 'desktop/windows/build.ps1').read_text(encoding='utf-8-sig')}
        for name, text in listed.items():
            kinds = re.search(r"(?:source\.suffix in \(|\$_\.Extension -in )('[^)}]*')", text)
            self.assertEqual(set(re.findall(r"'(\.\w+)'", kinds[1])), app_updates.CODE_EXTENSIONS, name)
        self.assertEqual(set(load(ROOT / 'tools/check_native_package.py').KINDS), app_updates.CODE_EXTENSIONS)

    def test_a_script_that_is_started_as_a_worker_exists(self):
        called = {name for path in (ROOT / 'standalone').glob('*.py') for name in re.findall(r"worker_command\([^\n]*?'(\w+)\.py'", path.read_text(encoding='utf-8'))}
        self.assertIn('native_portraits', called)
        self.assertEqual([name for name in called if not (ROOT / 'standalone' / (name + '.py')).is_file()], [])

    def test_a_module_the_client_lacks_is_named(self):
        (self.folder / 'one.py').write_text('import json, two\n\ndef late():\n    import not_there.inside\n    from xml.etree import ElementTree\n', encoding='utf-8')
        (self.folder / 'two.py').write_text('from . import three\n', encoding='utf-8')
        self.assertEqual(load(ROOT / 'desktop/windows/startup_diagnostics.py').missing_modules(self.folder), ['not_there.inside'])

    def test_a_windows_folder_is_handed_on_exactly_as_it_was_built(self):
        check = load(ROOT / 'tools/check_windows_distribution.py').check
        names = ['拾光工坊.exe', 'runtime/StudioEngine.exe', 'runtime/_internal/icons/studio.ico', 'runtime/_internal/icons/studio-day.ico',
                 *('runtime/_internal/standalone/' + n for n in ('server.py', 'update_bootstrap.py', 'index.html', 'desk-packs.json', 'app.js'))]
        for name in names:
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name, encoding='utf-8')
        (self.folder / 'SHA256SUMS.json').write_text(json.dumps({n: hashlib.sha256((self.folder / n).read_bytes()).hexdigest() for n in names}), encoding='utf-8')
        check(self.folder)
        left = self.folder / 'AI安装MCP提示词.txt'  # written by a start, with the folder of that computer in it
        left.write_text('x', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'do not belong'):
            check(self.folder)
        left.unlink()
        (self.folder / names[1]).write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'changed'):
            check(self.folder)


@unittest.skipUnless((ROOT / 'desktop').is_dir(), 'the desktop hosts are not part of this copy')
class Chinese(unittest.TestCase):
    """Nobody reads English in the windows around the editor either, on a computer of whatever language. What the system says goes into a log."""
    read = staticmethod(lambda name: (ROOT / 'desktop' / name).read_text(encoding='utf-8-sig'))

    def said(self, where, texts, least=1):
        self.assertGreaterEqual(len(texts), least, where)
        for text in texts:
            with self.subTest(where + ': ' + text):
                self.assertTrue(wording.HAN.search(text) and not wording.foreign(text))

    def host(self):
        """windows/main.py with stand-ins for pywebview, which only Windows has."""
        class Properties:
            Language = None

        class OpenFolderDialog:
            @classmethod
            def show(cls, parent=None, initialDirectory=None, allow_multiple=False, title=None):
                return parent, initialDirectory, allow_multiple, title

        class EdgeChrome:
            def on_webview_ready(self, sender, args):
                self.ready = args
        parts = {'webview': {}, 'webview.platforms': {}, 'webview.platforms.edgechromium': {'CoreWebView2CreationProperties': Properties, 'EdgeChrome': EdgeChrome}, 'webview.platforms.winforms': {'OpenFolderDialog': OpenFolderDialog}}
        modules = {name: types.ModuleType(name) for name in parts}
        for name, inside in parts.items():
            vars(modules[name]).update(inside)
        vars(modules['webview.platforms']).update(edgechromium=modules['webview.platforms.edgechromium'], winforms=modules['webview.platforms.winforms'])
        for patch in (mock.patch.dict(sys.modules, modules), mock.patch.dict(os.environ), mock.patch.object(sys, 'path', list(sys.path))):
            patch.start()
            self.addCleanup(patch.stop)
        return load(ROOT / 'desktop/windows/main.py'), modules

    def test_the_mac_hosts_declare_chinese_and_nothing_else(self):
        # Open panels, menus, hints on fields and prompts for permissions follow these keys. Without them they are English.
        for name in ('package.py', 'run-source.py'):
            found = [d for d in ast.walk(ast.parse(self.read(name))) if isinstance(d, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == 'CFBundleDevelopmentRegion' for k in d.keys)]
            self.assertEqual(len(found), 1, name)
            info = {k.value: ast.literal_eval(v) for k, v in zip(found[0].keys, found[0].values) if not isinstance(v, ast.Name)}
            self.assertEqual((info['CFBundleDevelopmentRegion'], info['CFBundleLocalizations']), ('zh-Hans', ['zh-Hans']), name)
            self.assertNotIn('CFBundleAllowMixedLocalizations', info)
            self.said(name, [v for k, v in info.items() if k.endswith('UsageDescription')])

    def test_the_mac_host_tells_causes_and_never_what_the_system_says(self):
        app, ear = self.read('StudioApp.swift'), self.read('Ear.swift')
        self.assertNotIn('localizedDescription', app + ear)
        self.said('StudioApp.swift', re.findall(r'(?:withTitle: |NSMenu\(title: |window\.title = |panel\.(?:title|prompt)=|\bfail\(|, error:|message=)"([^"]*)"', app) + re.findall(r"STUDIO_NOTIFY\?\.\('([^']*)'", app), 12)
        causes = dict(re.findall(r'(E\w+):"([^"]*)"', re.search(r'let causes: [^=]*= (.*)', app)[1]))
        self.assertGreater(len(causes), 10)
        self.assertEqual({name: said for name, said in causes.items() if wording.SYSTEM.get(getattr(errno, name, None), said) != said}, {})  # the words of wording.py
        self.said('Ear.swift', re.findall(r'return "([^"]*)"', ear[ear.index('func told('):ear.index('func keep(')]) + re.findall(r'"error": "([^"]*)"', ear), 12)

    def test_the_windows_launcher_tells_causes_and_never_what_the_system_says(self):
        text = self.read('windows/Launcher.cs')
        self.assertNotIn('MessageBox', text)  # its button is in the language of Windows
        self.assertEqual([line.strip() for line in text.splitlines() if 'error.Message' in line and 'error is Told' not in line], [])
        self.said('Launcher.cs', re.findall(r'(?:\bText=|Summary=|new Told\(|\badd\(|Items\.Add\()"([^"]*)"', text), 20)
        self.said('Launcher.cs', re.findall(r'return "([^"]*)"', text[text.index('static string Why('):text.index('static string QuoteArg(')]), 20)
        causes = {int(n): said for cases, said in re.findall(r'((?:case \d+:)+)return "([^"]*)"', text) for n in re.findall(r'\d+', cases)}
        self.assertGreater(len(causes), 10)
        self.assertEqual({n: said for n, said in causes.items() if wording.WINDOWS.get(n, said) != said}, {})
        kinds = set(re.findall(r'case "(\w+)":return', text))
        codes = set(re.findall(r"code='(\w+)'", self.read('windows/startup_diagnostics.py'))) | set(re.findall(r'[Cc]ode="(\w+)"', text))
        self.assertEqual(codes - kinds, {'package_ok'})  # every kind of fault has a name; “其他启动错误” is for what is left

    def test_webview2_pywebview_and_folder_panels_are_told_the_language(self):
        host, modules = self.host()
        system = mock.Mock()
        with mock.patch.object(ctypes, 'WinDLL', lambda name: system, create=True):
            host.speak_chinese()
        by_name, languages, count = system.SetProcessPreferredUILanguages.call_args[0]
        self.assertEqual((by_name, languages[:], count), (8, 'zh-CN\0\0', None))
        self.assertIn('--lang=zh-CN', os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'].split())
        self.assertEqual(modules['webview.platforms.edgechromium'].CoreWebView2CreationProperties().Language, 'zh-CN')
        host.panel['title'] = '选择备份文件夹'
        self.assertEqual(modules['webview.platforms.winforms'].OpenFolderDialog.show('window', 'C:/', False), ('window', 'C:/', False, '选择备份文件夹'))
        self.said('pywebview', list(host.WORDS.values()), 7)
        self.assertIn('localization=WORDS', self.read('windows/main.py'))
        mac = re.search(r'\[("portrait":.*?)\]\[kind\]', self.read('StudioApp.swift'))[1]
        self.assertEqual(host.FOLDERS, json.loads('{' + mac + '}'))

    def test_a_window_that_webview2_refuses_is_explained_and_closed(self):
        host, modules = self.host()
        host.explain_empty_window()
        clash, other = 'The group or resource is not in the correct state. (0x8007139F)', 'Something else'
        for detail, hidden, said in ((clash, False, '请关闭该窗口后重新打开'), (other, False, '重新安装 WebView2 Runtime'), (None, False, None), (other, True, None)):
            view, args = modules['webview.platforms.edgechromium'].EdgeChrome(), mock.Mock(IsSuccess=detail is None, InitializationException=detail)
            view.form = mock.Mock(IsDisposed=False, Visible=not hidden)
            with mock.patch.object(host, 'notice') as notice:
                view.on_webview_ready('sender', args)
            self.assertIs(view.ready, args)  # pywebview goes on as before
            self.assertEqual((notice.call_count, view.form.Close.call_count), (1, 1) if said else (0, 0))
            if said:
                text, title = notice.call_args[0]
                self.said('main.py', [text.split('\n')[0], title])
                self.assertIn(said, text)
                self.assertIn(detail, Path(text.split('\n')[-1]).read_text(encoding='utf-8'))  # the original is where the message says

    def test_a_message_of_windows_has_a_chinese_button_and_appears_whatever_happens(self):
        host, _ = self.host()
        for fault in (None, OSError('no hook')):
            user, named = mock.Mock(), []
            user.SetWindowsHookExW.side_effect = fault or (lambda kind, watcher, module, thread: user.watcher.append(watcher) or 7)
            user.watcher = []
            user.MessageBoxW.side_effect = lambda *a: [watcher(code, 77, 0) for watcher in user.watcher for code in (3, 5)]
            user.SetDlgItemTextW.side_effect = lambda window, button, text: named.append((window, button, text))
            with mock.patch.object(ctypes, 'WinDLL', lambda name: user, create=True), mock.patch.object(ctypes, 'WINFUNCTYPE', ctypes.CFUNCTYPE, create=True):
                host.notice('编辑器意外停止。', '拾光工坊 2.1')
            user.MessageBoxW.assert_called_once_with(None, '编辑器意外停止。', '拾光工坊 2.1', 16)
            self.assertEqual(named, [] if fault else [(77, 1, '确定'), (77, 2, '确定')])
            self.assertEqual(user.UnhookWindowsHookEx.call_count, 0 if fault else 1)
        self.assertEqual(self.read('windows/main.py').count('MessageBoxW('), 1)  # nowhere else

    def test_the_repair_tool_speaks_chinese(self):
        raw, batch = (ROOT / 'desktop/windows/RepairUpdateEntry.ps1').read_bytes(), self.read('windows/RepairUpdateEntry.cmd')
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))  # without it Windows PowerShell reads the file in the code page of the system
        self.said('RepairUpdateEntry.ps1', re.findall(r"(?:Write-Host \(?|Read-Host |throw |\.Title = |\$why = )'([^']*)'", raw.decode('utf-8-sig')), 25)
        self.assertNotIn('Write-Error', raw.decode('utf-8-sig'))
        self.assertTrue(batch.isascii())
        self.assertEqual([line for line in batch.splitlines() if re.match(r'(?i)echo\b|pause\s*$', line)], [])

    def test_the_name_carries_the_version_everywhere(self):
        """“拾光工坊 2.1” stands in the shells, in the first picture and on the bar: none of them may stay behind when the version changes."""
        version = re.search(r"^APP_VERSION = '(\d+\.\d+)\.", (ROOT / 'standalone/error_logs.py').read_text(encoding='utf-8'), re.M)[1]
        files = [*(ROOT / 'standalone').glob('*.py'), *(ROOT / 'standalone').glob('*.js'), ROOT / 'standalone/index.html', ROOT / 'standalone/desk-guide-text.json', ROOT / 'README.md',
                 *(ROOT / 'desktop').glob('*.*'), *(ROOT / 'desktop/windows').glob('*.*')]
        found = {(p.name, n) for p in files if p.suffix in {'.py', '.js', '.html', '.json', '.md', '.swift', '.cs', '.txt', '.ps1'} for n in re.findall(r'拾光工坊(?: |<b>|<em>)(\d+\.\d+)', p.read_text(encoding='utf-8-sig'))}
        self.assertGreater(len(found), 12)
        self.assertEqual([f for f in sorted(found) if f[1] != version], [])
        notes = ROOT / 'docs/releases' / ('v' + re.search(r"^APP_VERSION = '([^']+)'", (ROOT / 'standalone/error_logs.py').read_text(encoding='utf-8'), re.M)[1].replace('.', '') + '.md')
        self.assertTrue(notes.is_file(), notes.name)  # the release takes its text from there


if __name__ == '__main__':
    unittest.main()
