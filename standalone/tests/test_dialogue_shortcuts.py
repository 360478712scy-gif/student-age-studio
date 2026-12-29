import isolate  # noqa: F401  never the settings of whoever runs this
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server

class DialogueShortcutSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'display-settings.json'
    def app(self):
        app = object.__new__(server.StudioServer)
        app.display_lock = threading.RLock(); app.display_path = self.path
        return app
    def test_defaults_persistence_disable_and_unrelated_preferences(self):
        self.assertEqual(self.app().display_settings()['dialogueShortcuts'], {'previous':'Alt+ArrowUp','next':'Alt+ArrowDown'})
        self.assertFalse(self.path.exists())
        self.path.write_text(json.dumps({'future':{'keep':[7]},'theme':'night'}))
        keys = {'previous':'Mod+Shift+ArrowUp','next':''}
        self.app().display_settings({'dialogueShortcuts':keys})
        self.app().display_settings({'showRecordIds':False})
        value = self.app().display_settings()
        self.assertEqual(value['dialogueShortcuts'],keys)
        self.assertEqual(value['theme'],'night')
        self.assertEqual(json.loads(self.path.read_text())['future'],{'keep':[7]})
    def test_conflicts_invalid_payloads_never_write(self):
        self.app().display_settings({'autoSave':True}); before=self.path.read_bytes()
        for keys in [None,[],{}, {'previous':'Alt+ArrowUp'}, {'previous':'Alt+ArrowUp','next':'Alt+ArrowUp'}, {'previous':None,'next':''}] + [{'previous':k,'next':''} for k in ['ArrowUp','Ctrl+KeyK','Mod+KeyS','Mod+Shift+KeyF','Alt+ArrowLeft','Alt+ArrowRight','Alt+F4','Shift+F5','Alt+F11','Mod+Mod+KeyE','Alt+Space','Alt+Shift+KeyE<script>']]:
            with self.subTest(keys=keys), self.assertRaises(server.ApiError):
                self.app().display_settings({'dialogueShortcuts':keys})
            self.assertEqual(self.path.read_bytes(), before)
    def test_failed_write_preserves_previous_keys(self):
        keys={'previous':'Alt+KeyU','next':'Alt+KeyD'}
        self.app().display_settings({'dialogueShortcuts':keys})
        with patch.object(server, 'replace_file', side_effect=PermissionError('locked')):
            with self.assertRaises(PermissionError):
                self.app().display_settings({'dialogueShortcuts':{'previous':'','next':''}})
        self.assertEqual(self.app().display_settings()['dialogueShortcuts'],keys)

    # One change replaced a file nobody could read, and everything in it was gone.
    def test_settings_that_cannot_be_read_are_kept_before_others_take_their_place(self):
        beside=lambda: {p.name: p.read_bytes() for p in self.path.parent.iterdir() if p.name != self.path.name}
        self.path.write_bytes(b'{"theme": "nig'); self.app().display_settings()
        self.app().display_settings({'autoSave':True})
        self.assertEqual((json.loads(self.path.read_text())['autoSave'], beside()), (True, {'display-settings.json.damaged': b'{"theme": "nig'}))
        self.path.write_bytes(b'[7]'); self.app().display_settings({'autoSave':False}); self.path.write_bytes(b'[7]'); self.app().display_settings({'autoSave':False})
        self.assertEqual(beside(), {'display-settings.json.damaged': b'{"theme": "nig', 'display-settings.json.damaged-2': b'[7]'}, 'each once')

    def test_settings_that_do_not_even_open_are_put_aside_or_left_alone(self):
        self.app().display_settings({'theme':'night'}); before, read, rename = self.path.read_bytes(), Path.read_bytes, os.rename
        def locked(path):
            if path == self.path: raise PermissionError(13, 'locked')
            return read(path)
        shut = lambda path, **more: locked(path).decode('utf-8-sig')
        with patch.object(Path, 'read_bytes', locked), patch.object(Path, 'read_text', shut):
            with patch.object(os, 'rename', side_effect=PermissionError(13, 'locked')), self.assertRaisesRegex(server.ApiError, '无法读取用户设置，原文件已保留：没有访问权限。'):
                self.app().display_settings({'autoSave':True})
            self.assertEqual(read(self.path), before)
            self.app().display_settings({'autoSave':True})
        self.assertEqual((json.loads(self.path.read_text())['autoSave'], self.path.with_name('display-settings.json.damaged').read_bytes()), (True, before))

    def test_the_cache_folder_is_kept_with_the_same_care(self):
        app = self.app(); app.startup, app.resources, app.audio_resources = (Mock(**{'get.return_value': {'status': 'ready'}}), *(Mock(state={'status': 'idle'}) for _ in range(2)))
        self.path.write_bytes(b'{"theme": "nig')
        with patch.dict(os.environ, {'STUDIO_CACHE_ROOT': self.temp.name + '/Old'}):
            app.cache_settings({'path': self.temp.name + '/New'})
        self.assertEqual((json.loads(self.path.read_text())['cachePath'], self.path.with_name('display-settings.json.damaged').read_bytes()), (str(Path(self.temp.name, 'New').resolve()), b'{"theme": "nig'))

if __name__=='__main__': unittest.main()
