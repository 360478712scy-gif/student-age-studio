"""A store with one made-up mod in a temporary folder, for tests of the back end."""
import isolate  # noqa: F401  first of all
import json
import os
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import server as api


@contextmanager
def shut(path, moves=True):
    """A file that does not open, because of its rights or because another program holds it. `moves`: whether it can still be put aside."""
    def unless(done, held=True):
        def does(one, *more, **named):
            if held and Path(one) == path:
                raise PermissionError(13, 'locked')
            return done(one, *more, **named)
        return does
    with patch.object(Path, 'read_bytes', unless(Path.read_bytes)), patch.object(Path, 'read_text', unless(Path.read_text)), patch.object(os, 'rename', unless(os.rename, not moves)):
        yield


class Workspace(unittest.TestCase):
    tables = {}

    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, {'STUDIO_CACHE_ROOT': str(self.root / 'Cache'), 'STUDIO_USER_DATA_ROOT': str(self.root / 'User'), 'STUDIO_BACKUP_ROOT': str(self.root / 'Backups')})
        env.start()
        self.addCleanup(env.stop)
        self.store = api.StudioStore(self.root / 'Mods', self.root / 'Workshop', self.root / 'Game', asset_settings_path=self.root / 'assets.json')
        self.addCleanup(self.finish)
        self.project = self.store.project(self.store.create('测试模组')['id'])
        self.cfg = self.project.path / 'Cfgs/zh-cn'
        for name, rows in self.tables.items():
            self.write(name, rows)

    def finish(self):
        end = time.monotonic() + 5  # the picture index is written by a thread of its own
        while self.store.asset_catalog.hash_progress()['running'] and time.monotonic() < end:
            time.sleep(.01)
        self.store.close()

    def write(self, name, rows):
        (self.cfg / (name + '.json')).write_text(json.dumps({str(k): v for k, v in rows.items()}, ensure_ascii=False), encoding='utf-8')

    def read(self, name):
        path = self.cfg / (name + '.json')
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
