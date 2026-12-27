"""What was read from the game once stays: a restart, an update of the editor, a check of the game's files or a move of the game
reads nothing again. When the game itself changes, only the changed bundles are read."""
import isolate  # noqa: F401  first of all
import json
import os
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import storage_paths
from platform_support import same_bundle

try:
    import extract_game_assets
except ImportError:
    extract_game_assets = None  # the reader of game files is not installed here

BUNDLES = 'StudentAge_Data/StreamingAssets/aa/StandaloneWindows64'
MARK = {'role': 'a' * 32, 'bg': 'b' * 32, 'item': 'c' * 32}


class Picture:
    def __init__(self, text): self.text = text
    def thumbnail(self, size): pass
    def convert(self, mode): return self
    def save(self, path, **options): Path(path).write_text(self.text, encoding='utf-8')


class Reader:
    def __init__(self, text): self.text, self.type = text, types.SimpleNamespace(name='Texture2D')
    def deref(self): return self
    def parse_as_object(self):
        if self.text == 'broken': raise ValueError('unreadable')
        return types.SimpleNamespace(image=Picture(self.text))


@unittest.skipUnless(extract_game_assets, 'UnityPy is needed')
class Lasts(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.game = self.root / 'Steam/StudentAge'
        self.opened = []
        self.bundle('textures_assets_role_' + MARK['role'], {'role_full/xiao': '立绘', 'role_head/xiao': '头像'})
        self.bundle('textures_assets_bg_' + MARK['bg'], {'bg/1': '教室'})
        environment = patch.dict(os.environ, STUDIO_CACHE_ROOT=str(self.root / 'Cache'), STUDIO_USER_DATA_ROOT=str(self.root / 'User'))
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(self.temp.cleanup)
        self.tool = extract_game_assets
        swap = patch.object(self.tool.UnityPy, 'load', self.load)
        swap.start()
        self.addCleanup(swap.stop)
        for name, value in (('bundle_members', lambda path: []), ('connect_dependencies', lambda *a: None)):
            swap = patch.object(self.tool, name, value)
            swap.start()
            self.addCleanup(swap.stop)

    def bundle(self, name, pictures):
        path = self.game / BUNDLES / (name + '.bundle')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(pictures, ensure_ascii=False), encoding='utf-8')
        return path

    def load(self, path):
        self.opened.append(Path(path).name.split('_')[2])
        rows = json.loads(Path(path).read_text(encoding='utf-8'))
        return types.SimpleNamespace(container={f'assets/res/textures/{k}.png': Reader(v) for k, v in rows.items()})

    def read(self, **more):
        self.opened.clear()
        result = self.tool.extract(self.game, **more)
        return result, list(self.opened)

    def shown(self, name):
        output = storage_paths.game_cache(self.game)
        return (output / json.loads((output / 'asset-map.json').read_text(encoding='utf-8'))['assetMap'][name]).read_text(encoding='utf-8')

    def test_portraits_come_first_and_nothing_is_read_twice(self):
        result, opened = self.read()
        self.assertEqual((opened, result['exported'], self.shown('role_head/xiao')), (['role', 'bg'], 3, '头像'))
        self.assertEqual(self.read()[1], [])
        for path in self.game.rglob('*.bundle'):  # Steam has checked the files, or they were copied to another disk
            os.utime(path, (1, 1))
        self.assertEqual(self.read()[1], [])

    def test_a_game_update_brings_the_new_pictures_of_the_changed_bundle_only(self):
        self.read()
        next(self.game.rglob('*_role_*')).unlink()
        self.bundle('textures_assets_role_' + 'd' * 32, {'role_full/xiao': '新立绘', 'role_head/xiao': '新头像'})
        result, opened = self.read()
        self.assertEqual((opened, self.shown('role_full/xiao'), self.shown('role_head/xiao'), self.shown('bg/1')), (['role'], '新立绘', '新头像', '教室'))
        self.assertEqual(self.read()[1], [])

    def test_something_unreadable_does_not_open_its_bundle_at_every_start(self):
        self.bundle('textures_assets_bg_' + MARK['bg'], {'bg/1': '教室', 'bg/2': 'broken'})
        self.assertEqual(self.read()[0]['failures'], 1)
        result, opened = self.read()
        self.assertEqual((opened, result['failures'], self.shown('bg/1')), ([], 1, '教室'))
        self.assertEqual(self.read(retry=True)[1], ['bg'])  # the author asked for it

    def test_a_deleted_picture_is_read_again_without_the_rest(self):
        self.read()
        output = storage_paths.game_cache(self.game)
        (output / json.loads((output / 'asset-map.json').read_text(encoding='utf-8'))['assetMap']['bg/1']).unlink()
        self.assertEqual((self.read()[1], self.shown('bg/1')), (['bg'], '教室'))

    def test_a_moved_game_takes_its_cache_along(self):
        storage_paths.prepare_game_cache(self.game)
        self.read()
        place = self.root / 'OtherDisk/StudentAge'
        place.parent.mkdir()
        self.game.rename(place)
        self.game = place
        storage_paths.prepare_game_cache(self.game)
        self.assertEqual((self.read()[1], self.shown('role_full/xiao')), ([], '立绘'))

    def test_a_second_installation_keeps_its_own(self):
        storage_paths.prepare_game_cache(self.game)
        self.read()
        first, before = self.game, storage_paths.game_cache(self.game)
        self.game = self.root / 'Second/StudentAge'
        self.bundle('textures_assets_role_' + MARK['role'], {'role_full/xiao': '立绘'})
        storage_paths.prepare_game_cache(self.game)
        self.assertTrue((before / 'asset-map.json').is_file() and first.is_dir())
        self.assertFalse((storage_paths.game_cache(self.game) / 'asset-map.json').exists())

    def test_the_mark_in_the_name_settles_it(self):
        path = next(self.game.rglob('*_bg_*'))
        saved = f'{path.stat().st_size}:{path.stat().st_mtime_ns}'
        os.utime(path, (1, 1))
        self.assertTrue(same_bundle(saved, path))
        path.write_bytes(path.read_bytes() + b' ')
        self.assertFalse(same_bundle(saved, path))
        self.assertFalse(same_bundle(None, path))


if __name__ == '__main__':
    unittest.main()
