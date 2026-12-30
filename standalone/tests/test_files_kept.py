"""What belongs to the author is never lost to a file that cannot be read for a moment, a file somebody holds, or an update of the
game; and what belongs to one mod or to this computer does not travel with another."""
import isolate  # noqa: F401  never the settings of whoever runs this
import base64
import errno
import io
import json
import os
import struct
import threading
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from workspace import Workspace, api, shut
import assistant
import audio_transcode
import editor_music
import game_locator
import headshots
import mod_merge
import project_removal
import save_all
import user_preferences
import workshop_publish
from storage_paths import game_cache

try:
    from PIL import Image
except ImportError:
    Image = None


class UserFiles(Workspace):
    def test_folders_chosen_by_hand_outlive_settings_that_could_not_be_read(self):
        path = self.root / 'User/game-location.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        game = self.root / 'Elsewhere/StudentAge'
        (game / 'StudentAge_Data/Managed').mkdir(parents=True)
        for name in ('StudentAge.exe', 'StudentAge_Data/Managed/Assembly-CSharp.dll'):
            (game / name).write_bytes(b'')
        mine, one = self.root / 'MyMods', self.root / 'OneMod'
        mine.mkdir(), one.mkdir()
        path.write_text(json.dumps({'game': str(game.resolve()), 'games': {str(game.resolve()): {'mods': str(mine.resolve()), 'extraMods': [str(one.resolve())]}, 'other': {'mods': 'x'}}}), encoding='utf-8')
        with patch.object(game_locator, 'steam_roots', lambda: []):
            with shut(path, moves=False):
                places = game_locator.GameLocations(path)
                with self.assertRaisesRegex(ValueError, '^无法读取游戏位置设置，原文件已保留：'):
                    places.choose(str(game))
            row = places.choose(str(game))
            self.assertEqual((row['mods'], row['extraMods']), (str(mine.resolve()), [str(one.resolve())]))
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['games']['other'], {'mods': 'x'})
            path.write_text('{"game": ', encoding='utf-8')
            game_locator.GameLocations(path).choose(str(game))
            self.assertEqual(path.with_name(path.name + '.damaged').read_text(encoding='utf-8'), '{"game": ')

    def test_settings_and_keys_of_the_assistant_stay_beside_new_ones(self):
        helper = SimpleNamespace(root=self.root / 'User/Assistant', api=api, _filled=assistant.Assistant._filled)
        helper.root.mkdir(parents=True)
        path = helper.root / 'settings.json'
        helper.settings_lock, helper.secrets = threading.RLock(), assistant.Secrets(helper.root / 'keys.json')
        path.write_text('{"custom": [', encoding='utf-8')
        with patch.object(assistant.Assistant, 'overview', lambda self, *_: {}, create=True):
            try:
                assistant.Assistant.configure(helper, {'mode': 'ask'})
            except AttributeError:
                pass  # what the window is told afterwards needs a running assistant
        self.assertEqual((json.loads(path.read_text(encoding='utf-8'))['mode'], path.with_name('settings.json.damaged').read_text(encoding='utf-8')), ('ask', '{"custom": ['))
        keys = helper.secrets
        keys.path.write_bytes(b'not the keys')
        keys.set('openai', 'new')
        self.assertEqual((keys.all(), keys.path.with_name('keys.json.damaged').read_bytes()), ({'openai': 'new'}, b'not the keys'))
        with shut(keys.path), self.assertRaises(PermissionError):
            keys.set('openai', 'another')
        self.assertEqual(keys.all(), {'openai': 'new'})

    def test_replaced_words_that_cannot_be_read_stay_beside_the_new_list(self):
        folder = save_all._version_folders()[0]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (save_all._key(self.project) + '.json')
        path.write_text('{"items": [', encoding='utf-8')
        save_all._change_versions(self.project, lambda items: [*items, {'id': 'a', 'others': []}], api)
        self.assertEqual((len(save_all.versions(self.project)), path.with_name(path.name + '.damaged').read_text(encoding='utf-8')), (1, '{"items": ['))

    def test_a_damaged_player_plays_on(self):
        path = editor_music.folder() / 'player.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('[1', encoding='utf-8')
        self.assertTrue(editor_music.settings(api)['playing'])
        editor_music.access(self.store, api, {'volume': .5})
        self.assertEqual((editor_music.settings(api)['volume'], path.with_name('player.json.damaged').read_text(encoding='utf-8')), (.5, '[1'))

    def test_settings_held_by_another_program_for_a_moment_keep_the_rest(self):
        path = self.root / 'User/display-settings.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'theme': 'night', 'autoSave': True, 'onboardingComplete': True, 'cachePath': 'x'}), encoding='utf-8')
        host = SimpleNamespace(display_path=path, display_lock=threading.RLock())
        host._keep_display = lambda saved, before: api.StudioServer._keep_display(host, saved, before)
        with patch.object(user_preferences, 'read', lambda _: {}):  # the first look fails
            told = api.StudioServer.display_settings(host, {'showRecordIds': False})
        self.assertEqual((told['theme'], told['showRecordIds']), ('night', False))
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), {'theme': 'night', 'autoSave': True, 'onboardingComplete': True, 'cachePath': 'x', 'showRecordIds': False})


class Folders(Workspace):
    def remove(self):
        ask = project_removal.remove(self.store, {'projectId': self.project.id}, api)
        return project_removal.remove(self.store, {'projectId': self.project.id, 'confirmation': ask['confirmation']}, api)

    def files(self, folder):
        return sorted(p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file())

    def test_a_mod_somebody_uses_is_not_taken_apart(self):
        before = self.files(self.project.path)
        with patch.object(project_removal.os, 'rename', side_effect=PermissionError(13, 'held')), self.assertRaisesRegex(api.ApiError, '正在被占用'):
            self.remove()
        self.assertEqual(self.files(self.project.path), before)
        self.assertEqual([p.id for p in self.store.projects()], [self.project.id])

    def test_a_mod_goes_to_another_drive_as_a_whole_or_not_at_all(self):
        before, rename = self.files(self.project.path), os.rename

        def far(held):
            def does(a, b):
                if 'StudentAgeStudioRemovedMods' in str(b):
                    raise OSError(errno.EXDEV, 'another drive')
                if held:
                    raise PermissionError(13, 'held')
                rename(a, b)
            return does
        with patch.object(project_removal.os, 'rename', far(True)), self.assertRaisesRegex(api.ApiError, '正在被占用'):
            self.remove()
        self.assertEqual(self.files(self.project.path), before)
        self.assertEqual(list((self.store.mods.parent / 'StudentAgeStudioRemovedMods').iterdir()), [], 'no second copy is left behind')
        with patch.object(project_removal.os, 'rename', far(False)):
            told = self.remove()
        self.assertEqual((self.files(Path(told['recoveryPath'])), list(self.store.mods.iterdir()), told['projects']), (before, [], []))

    def test_a_copy_is_no_version_of_the_published_mod(self):
        notes = self.project.path / 'StudentAgeStudio'
        notes.mkdir(exist_ok=True)
        for name in workshop_publish.BINDING_FILES:
            (notes / name).write_text('{"publishedFileId": 3333333333}', encoding='utf-8')
        (notes / 'library-imports.json').write_text('{"a": {"source": "C:/Users/somebody/1.png"}}', encoding='utf-8')
        self.assertEqual(self.store.manifest(self.project.id)['publishedFileId'], '3333333333')
        self.assertNotIn('library-imports.json', [p.name for p in workshop_publish.publish_files(self.project)], 'where a picture lay on this computer is nobody else\'s business')
        other = self.store.create('另一个')['id']
        for made in (self.store.duplicate(self.project.id, '副本')['id'], mod_merge.merge(self.store, [self.project.id, other], {}, '合并')['id']):
            copy = self.store.project(made)
            self.assertEqual((self.store.manifest(made)['publishedFileId'], [n for n in workshop_publish.BINDING_FILES if (copy.path / 'StudentAgeStudio' / n).exists()]), ('0', []))


class Updated(Workspace):
    """The game has been updated: its files of tables have other names."""
    def setUp(self):
        super().setUp()
        self.game = self.root / 'Game'
        self.tables = self.game / 'StudentAge_Data/StreamingAssets/aa'
        self.tables.mkdir(parents=True)
        for name in ('cfgs_assets__1.bundle', 'cfgs-en_assets_all_1.bundle'):
            (self.tables / name).write_bytes(b'1')
        self.catalog = game_cache(self.game) / 'game-catalog.json'
        self.catalog.parent.mkdir(parents=True, exist_ok=True)

    def read(self, **known):
        self.catalog.write_text(json.dumps({'tables': {'PersonCfg': {}}, 'baseTalkIds': [], **known}, ensure_ascii=False), encoding='utf-8')

    def test_an_update_or_an_add_on_is_noticed_and_nothing_else_is(self):
        for known in ({'cfgBundles': {'cfgs_assets__1.bundle': 1, 'cfgs-en_assets_all_1.bundle': 1}}, {'sourceBundles': ['cfgs_assets__1.bundle']}):
            with self.subTest(known):
                self.read(**known)
                self.assertFalse(self.store.catalog_outdated())
                more = self.game / 'DLC/dlc_cfgs_assets__7.bundle'
                more.parent.mkdir(exist_ok=True)
                more.write_bytes(b'7')
                self.assertTrue(self.store.catalog_outdated())
                more.unlink()
                (self.tables / 'cfgs_assets__1.bundle').rename(self.tables / 'cfgs_assets__2.bundle')
                self.assertTrue(self.store.catalog_outdated())
                (self.tables / 'cfgs_assets__2.bundle').rename(self.tables / 'cfgs_assets__1.bundle')
        self.read()
        self.assertFalse(self.store.catalog_outdated(), 'nobody knows what this one was read from')

    def test_tables_that_cannot_be_read_leave_the_old_ones_in_use_and_are_not_tried_again(self):
        self.read(sourceBundles=['cfgs_assets__0.bundle'])
        logs = []
        host = SimpleNamespace(store=self.store, web_root=Path(api.__file__).parent, error_logs=SimpleNamespace(write=lambda error, **more: logs.append(more['operation'])),
                               location_state=lambda: {'active': {'game': 'x'}, 'needsPreparation': self.store.catalog_outdated()})
        with patch.object(self.store, 'catalog_prepared', lambda: True), patch.object(api.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stderr='ValueError: x')):
            self.assertFalse(api.StudioServer.prepare_game(host)['needsPreparation'])
        self.assertEqual(logs, ['读取更新后的游戏配置'])


@unittest.skipIf(Image is None, 'Pillow is not installed')
class Imports(Workspace):
    def picture(self, form, size=(40, 20), mode='RGB', **more):
        out = io.BytesIO()
        Image.new(mode, size, 128 if mode == 'P' else (10, 200, 90)).save(out, form, **more)
        return out.getvalue()

    def test_photos_of_a_telephone_stand_upright(self):
        turned = Image.Exif()
        turned[0x0112] = 6
        raw, _, width, height = api.normalize_image(self.picture('JPEG', exif=turned))
        with Image.open(io.BytesIO(raw)) as shown:
            self.assertEqual((width, height, shown.size), (20, 40, (20, 40)))
        two = self.picture('MPO', save_all=True, append_images=[Image.new('RGB', (40, 20))])
        with Image.open(io.BytesIO(two)) as made:
            self.assertEqual(made.format, 'MPO')
        self.assertEqual(api.normalize_image(two)[2:], (40, 20))

    def test_a_clear_palette_stays_clear_in_the_thumbnail(self):
        path = self.root / 'a.png'
        im = Image.new('P', (60, 60), 0)
        im.putpalette([0, 0, 0, 255, 0, 0] + [0] * 762)
        im.paste(1, (20, 20, 40, 40))
        im.save(path, transparency=0)
        with Image.open(headshots.preview_image(path, self.root / 'Previews')) as shown:
            shown = shown.convert('RGBA')
            self.assertEqual((shown.getpixel((2, 2))[3], shown.getpixel((30, 30))[3]), (0, 255))

    def test_sound_in_floating_point_is_written_anew(self):
        body = struct.pack('<200f', *([.1] * 200))
        raw = b'RIFF' + struct.pack('<I', 36 + len(body)) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 3, 1, 22050, 88200, 4, 32) + b'data' + struct.pack('<I', len(body)) + body
        out = io.BytesIO()
        with wave.open(out, 'wb') as made:
            made.setparams((1, 2, 22050, 0, 'NONE', ''))
            made.writeframes(bytes(400))
        given = {'fileName': '风声.wav', 'data': base64.b64encode(raw).decode()}
        with patch.object(audio_transcode, 'convert', lambda data, extension: {'wav': out.getvalue(), 'aac': b''} if data == raw else self.fail()):
            self.assertEqual(api.decode_audio(given), (out.getvalue(), '.wav'))
        with self.assertRaisesRegex(api.ApiError, '不完整'):
            api.decode_audio({**given, 'data': base64.b64encode(out.getvalue()[:60]).decode()})

    def test_a_story_saved_while_a_sound_is_converted_does_not_cost_the_sound(self):
        out = io.BytesIO()
        with wave.open(out, 'wb') as made:
            made.setparams((1, 2, 22050, 0, 'NONE', ''))
            made.writeframes(bytes(400))

        def slowly(payload):
            self.write('ItemCfg', {1: {'id': 1, 'name': '草莓'}})
            return out.getvalue(), '.wav', None
        with patch.object(api, 'prepare_audio_import', slowly):
            told = self.store.audio_import({'projectId': self.project.id, 'revision': self.store.revision(self.project), 'fileName': '铃声.wav', 'name': '铃声', 'type': 2})
        self.assertEqual((self.read('AudioCfg')[str(told['id'])]['name'], self.read('ItemCfg')['1']['name']), ('铃声', '草莓'))


if __name__ == '__main__':
    unittest.main()
