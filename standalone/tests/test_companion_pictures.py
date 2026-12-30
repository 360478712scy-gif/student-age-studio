"""A head or half picture for an original person: the portrait beside it stays as large as the game has it, in the stage of school it belongs to."""
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from workspace import Workspace, api
import character_images


class Companions(Workspace):
    tables = {}

    def picture(self, path, size):
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGBA', size, (9, 9, 9, 255)).save(path)
        return path

    def bring(self, **more):
        small, mine = self.picture(self.root / 'small.png', (48, 120)), self.picture(self.root / 'mine.png', (64, 64))
        with patch.object(self.store, 'asset', lambda project, path: mine if path == 'mine' else small if path.startswith('role_full/') else (_ for _ in ()).throw(api.ApiError('没有'))):
            return character_images.import_companion(self.store, {'projectId': self.project.id, 'revision': self.store.revision(self.project), 'kind': 'head', 'base': 'role_full/mama', 'source': 'mine', **more}, api)

    def size(self, url):
        with Image.open(self.project.path / url.replace('\\', '/').split('/', 2)[2]) as im:
            return im.size

    def test_the_portrait_keeps_the_size_it_has_in_the_game(self):
        def run(command, **_):
            folder = Path(command[command.index('--whole') + 1])
            self.assertEqual(json.loads(command[command.index('--paths') + 1])[0], 'role_full/mama')
            return subprocess.CompletedProcess(command, 0, json.dumps({'role_full/mama': str(self.picture(folder / '0.png', (480, 1200)))}), '')
        with patch.object(subprocess, 'run', run):
            got = self.bring()
        self.assertEqual((self.size(got['url']), self.size(got['image'])), ((480, 1200), (64, 64)))

    def test_nothing_is_written_when_the_game_cannot_be_read(self):
        with patch.object(subprocess, 'run', lambda command, **_: subprocess.CompletedProcess(command, 1, '', 'x')), self.assertRaisesRegex(api.ApiError, '人物图片没有改动'):
            self.bring()
        self.assertFalse((self.project.path / 'Textures/Characters').exists())


if __name__ == '__main__':
    unittest.main()
