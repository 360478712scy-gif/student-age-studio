"""What the packagers and their checks agree on. Building a client takes a Mac or a Windows computer; these parts do not."""
import isolate  # noqa: F401  first of all
import hashlib
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

import app_updates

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


if __name__ == '__main__':
    unittest.main()
