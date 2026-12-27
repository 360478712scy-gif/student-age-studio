"""Serve the interface as a few bundles instead of 120 small files.

desk-packs.json lists which scripts and styles make up each pack. The page loads `core` and `story`
up front; every other pack is fetched the first time its page is opened. A bundle is rebuilt only when one of
its files changes, so a source checkout needs no build step and the online updater keeps shipping plain files.
"""
import base64
import hashlib
import json
import os
import re
import threading
from pathlib import Path

# Plain interface files. Python sources, data tables and preferences are never served by name.
STATIC = re.compile(r'/[a-z0-9][a-z0-9-]*\.(?:js|css|svg)')
DATA = {'/icon.png', '/icon-day.png', '/condition-templates.json', '/effect-templates.json', '/plugin-catalog.json', '/desk-guide-text.json', '/desk-sound.json', '/desk-cursors.json'}
SCENE = re.compile(r'/scene/([a-z]+-(?:night|day))(-glass)?\.webp')
# The pointer is drawn by the theme (desk-cursor.js): every named cursor in a style sheet becomes a variable that falls back to the name.
SOUND = re.compile(r'/sound/([a-z]+[1-5]?)\.mp3')
CURSORS = {'default': 'default', 'pointer': 'pointer', 'text': 'text', 'vertical-text': 'text', 'grab': 'grab', 'move': 'grab', 'all-scroll': 'grab', 'grabbing': 'grabbing', 'not-allowed': 'no', 'no-drop': 'no', 'crosshair': 'cross', 'cell': 'cross', 'zoom-in': 'cross',
           'help': 'help', 'progress': 'progress', 'wait': 'progress', 'ew-resize': 'ew', 'e-resize': 'ew', 'w-resize': 'ew', 'col-resize': 'ew', 'ns-resize': 'ns', 'n-resize': 'ns', 's-resize': 'ns', 'row-resize': 'ns', 'nwse-resize': 'nwse', 'nesw-resize': 'nesw'}
CURSOR = re.compile(r'(?<![\w-])cursor:\s*([a-z-]+)(?=\s*(?:!important)?\s*[;}])')
WINDOWS_WORDS = (('⇧', 'Shift+'), ('⌘', 'Ctrl+'), ('CrossOver 的本地模组', '本机的模组'))


class WebAssets:
    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.Lock()
        self.cache = {}
        self._packs = None
        self._scenes = None
        self._sounds = None

    def packs(self):
        path = self.root / 'desk-packs.json'
        stamp = path.stat().st_mtime_ns
        if not self._packs or self._packs[0] != stamp:
            self._packs = (stamp, json.loads(path.read_text(encoding='utf-8')))
        return self._packs[1]

    def public(self):
        """What the page needs to know: which packs exist and what they depend on, without file names."""
        return {name: {'js': bool(p.get('js')), 'css': bool(p.get('css')), 'needs': p.get('needs', [])}
                for name, p in self.packs().items() if name != 'core'}

    @staticmethod
    def localize(text):
        if os.name == 'nt':
            for before, after in WINDOWS_WORDS:
                text = text.replace(before, after)
        return text

    def bundle(self, name, kind):
        """(bytes, etag) for one pack, or None. A missing optional file is skipped, never fatal."""
        pack = self.packs().get(name)
        if not pack or not pack.get(kind):
            return None
        stamps = []
        for file in pack[kind]:
            try:
                info = (self.root / file).stat()
                stamps.append((file, info.st_mtime_ns, info.st_size))
            except OSError:
                stamps.append((file, 0, 0))
        with self.lock:
            cached = self.cache.get((name, kind))
            if cached and cached[0] == stamps:
                return cached[1], cached[2]
            parts = []
            for file, _, size in stamps:
                if not size:
                    continue
                text = (self.root / file).read_text(encoding='utf-8')
                if kind == 'js':
                    # One broken module must not take the rest of the bundle with it.
                    parts.append('/* ' + file + ' */\ntry{\n' + text + '\n}catch(error){console.error(' + json.dumps(file) + ',error);}\n')
                else:
                    text = CURSOR.sub(lambda m: f'cursor:var(--cur-{CURSORS[m[1]]},{m[1]})' if m[1] in CURSORS else m[0], text)
                    parts.append('/* ' + file + ' */\n' + text + '\n')
            data = self.localize(''.join(parts)).encode('utf-8')
            etag = '"' + hashlib.sha256(data).hexdigest()[:20] + '"'
            self.cache[(name, kind)] = (stamps, data, etag)
            return data, etag

    def build(self):
        """Short stamp that changes with any interface file; used to bust the web view's cache."""
        digest = hashlib.sha256()
        for name, pack in self.packs().items():
            for kind in ('css', 'js'):
                for file in pack.get(kind, []):
                    try:
                        info = (self.root / file).stat()
                    except OSError:
                        continue
                    digest.update(f'{file}:{info.st_mtime_ns}:{info.st_size};'.encode())
        for name in ('desk-scenes.json', 'desk-sound.json'):
            try:
                info = (self.root / name).stat()
            except OSError:
                continue
            digest.update(f'{name}:{info.st_mtime_ns}:{info.st_size};'.encode())
        return digest.hexdigest()[:12]

    def scene(self, route):
        """One backdrop picture, or None. They travel as base64 because the updater only carries text and PNG."""
        match = SCENE.fullmatch(route)
        if not match:
            return None
        path = self.root / 'desk-scenes.json'
        try:
            stamp = path.stat().st_mtime_ns
            if not self._scenes or self._scenes[0] != stamp:
                self._scenes = (stamp, json.loads(path.read_text(encoding='utf-8')))
            return base64.b64decode(self._scenes[1][match[1]]['glass' if match[2] else 'scene'])
        except (OSError, KeyError, ValueError):
            return None

    def sound(self, route):
        """One recorded sound of the interface, or None."""
        path = self.root / 'desk-sound.json'
        try:
            stamp = path.stat().st_mtime_ns
            if not self._sounds or self._sounds[0] != stamp:
                self._sounds = (stamp, json.loads(path.read_text(encoding='utf-8')))
            return base64.b64decode(self._sounds[1][SOUND.fullmatch(route)[1]])
        except (OSError, KeyError, ValueError, TypeError):
            return None

    def file(self, route):
        """A single interface file by name, for tools and tests."""
        if not STATIC.fullmatch(route) and route not in DATA:
            return None
        path = self.root / route.lstrip('/')
        return path if path.is_file() else None
