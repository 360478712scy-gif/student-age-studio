"""Import this before the editor's own modules: tests never touch the settings, caches, drafts or backups of whoever runs them."""
import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(tempfile.mkdtemp(prefix='studio-tests-'))
atexit.register(shutil.rmtree, ROOT, ignore_errors=True)
for name, folder in {'STUDIO_USER_DATA_ROOT': 'User', 'STUDIO_CACHE_ROOT': 'Cache', 'STUDIO_BACKUP_ROOT': 'Backups', 'STUDIO_ERROR_LOG_ROOT': 'Errors'}.items():
    os.environ[name] = str(ROOT / folder)
    (ROOT / folder).mkdir()
os.environ.pop('STUDIO_DISPLAY_SETTINGS', None)
