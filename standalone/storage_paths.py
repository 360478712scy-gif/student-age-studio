"""Durable user-selected cache locations, independent of editor releases."""
import hashlib
from functools import lru_cache
import os
import tempfile
import sys
from pathlib import Path

# A legacy-cache copy may take minutes on a slow drive, but must not wait for ever.
CACHE_MIGRATION_LOCK_TIMEOUT = 300.0


def user_data_root():
    override = os.environ.get('STUDIO_USER_DATA_ROOT')
    if override: return Path(override).expanduser().resolve()
    base = Path(os.environ.get('LOCALAPPDATA', Path.home()/'AppData/Local')) if os.name == 'nt' else Path.home()/'Library/Application Support'
    # Retain the existing stable name: upgrades and renamed executables use it.
    return base/'StudentAgeStudio'


def installation_root():
    override = os.environ.get('STUDIO_INSTALL_ROOT')
    if override: return Path(override).expanduser().resolve()
    if getattr(sys, 'frozen', False):
        folder = Path(sys.executable).resolve().parent
        return folder.parent if folder.name.lower() == 'runtime' else folder
    return Path(__file__).resolve().parents[1]


def preference_path():
    return Path(os.environ.get('STUDIO_DISPLAY_SETTINGS') or user_data_root()/'display-settings.json')


@lru_cache(maxsize=8)
def saved_cache_path(settings):
    # A running editor keeps its current location. A changed setting applies on
    # the next launch, so active preview workers never split across two roots.
    from user_preferences import load
    value = load(settings).get('cachePath', '')
    if not isinstance(value, str) or not value.strip(): return ''
    chosen = Path(value).expanduser().resolve()
    return str(_move_out(chosen, settings) if misplaced(chosen) else chosen)


# ── The game reads every folder inside Mods as a mod ──
# Anything of ours in there (a cache, or the editor itself unpacked next to it) shows up as a broken mod.
CACHE_PARTS = ('Games', 'PreviewCache', 'NativeConditions', 'TalkSegments', 'WebView2', '素材浏览', '已移除图片')
moved_cache = None  # (from, to) once a cache was moved in this run, shown to the author once


def _mod_roots():
    import json
    try:
        settings = json.loads((user_data_root()/'game-location.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    rows = [settings, *(settings.get('games') or {}).values()] if isinstance(settings, dict) and isinstance(settings.get('games') or {}, dict) else [settings]
    return [Path(row['mods']) for row in rows if isinstance(row, dict) and isinstance(row.get('mods'), str) and row['mods'].strip()]


def misplaced(path):
    """Inside the game's Mods folder, a mod, or Steam's workshop folder."""
    path = Path(path)
    lineage = [path, *path.parents]
    names = [p.name.casefold() for p in lineage]
    if 'mods' in names and any('studentage' in n.replace(' ', '') or '学生时代' in n for n in names[names.index('mods'):]): return True
    if any(a.isdigit() and b == 'content' and c == 'workshop' for a, b, c in zip(names, names[1:], names[2:])): return True
    if any((p/'manifest.json').is_file() and (p/'Cfgs').is_dir() for p in lineage[:4]): return True
    for root in _mod_roots():
        try:
            if path == root.resolve() or root.resolve() in path.parents: return True
        except OSError: continue
    return False


def _move_out(old, settings):
    """Take a cache out of the Mods folder. Only our own subfolders are moved, by renaming, so it is instant;
    anything else in that folder stays where it is. The cache can always be rebuilt."""
    global moved_cache
    import shutil
    target = user_data_root()/'Cache'
    try:
        if old.exists() and old.stat().st_dev != user_data_root().stat().st_dev and old.anchor and os.name == 'nt':
            target = Path(old.anchor)/'StudentAgeStudio'/'Cache'
            target.mkdir(parents=True, exist_ok=True)
    except OSError:
        target = user_data_root()/'Cache'
    try: target.mkdir(parents=True, exist_ok=True)
    except OSError: return old
    for name in CACHE_PARTS:
        source, place = old/name, target/name
        try:
            if source.is_dir() and not source.is_symlink() and not place.exists(): os.rename(source, place)
            # Already rebuilt at the new place: the old copy is only leftovers. Pictures the author took out are never dropped.
            elif source.is_dir() and not source.is_symlink() and name != '已移除图片': shutil.rmtree(source, ignore_errors=True)
        except OSError: continue
    try: old.rmdir()
    except OSError: pass
    try:
        import json
        from platform_support import replace_file
        path = Path(settings); value = json.loads(path.read_text(encoding='utf-8')); value['cachePath'] = str(target)
        temp = path.with_name(path.name + '.cache.tmp'); temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8'); replace_file(temp, path)
    except (OSError, ValueError): pass
    moved_cache = (str(old), str(target))
    return target


_default_cache_usable = None


def _install_cache_dir():
    """A cache already kept beside the editor goes on being used; everyone else gets the user's data folder.

    Editors are often unpacked into the game's Mods folder, where a cache would be read as a broken mod.
    """
    global _default_cache_usable
    default = installation_root()/'Cache'
    if misplaced(default) or not any((default/part).is_dir() for part in ('Games', 'PreviewCache')): return user_data_root()/'Cache'
    if _default_cache_usable is None or _default_cache_usable[0] != str(default):
        try:
            default.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=default) as stream:
                stream.write(b'ok'); stream.flush()
            _default_cache_usable = (str(default), True)
        except OSError:
            _default_cache_usable = (str(default), False)
    return default if _default_cache_usable[1] else user_data_root()/'Cache'


def cache_root(fallback=None):
    override = os.environ.get('STUDIO_CACHE_ROOT')
    if override: return Path(override).expanduser().resolve()
    configured = saved_cache_path(str(preference_path()))
    if configured: return Path(configured)
    if os.name == 'nt': return _install_cache_dir()
    return Path(fallback) if fallback is not None else user_data_root()/'Cache'


def game_cache(game):
    game = Path(game).resolve()
    key = hashlib.sha256(os.path.normcase(str(game)).encode()).hexdigest()[:20]
    return cache_root()/'Games'/key


def auxiliary_cache(settings_dir, name):
    return cache_root(Path(settings_dir))/name


def storage_info(game):
    return {'userData':str(user_data_root()), 'cache':str(cache_root()), 'gameCache':str(game_cache(game)), 'install':str(installation_root())}


def _bundles(game):
    """{path inside the game: size} of the files pictures and sounds are read from."""
    out = {}
    for folder in (game/'StudentAge_Data/StreamingAssets/aa/StandaloneWindows64', game/'DLC/StandaloneWindows64'):
        for path in folder.rglob('*.bundle'):
            try: out[path.relative_to(game).as_posix()] = path.stat().st_size
            except OSError: continue
    return out


def adopt_moved_cache(game):
    """The game was moved to another folder or disk: what was read from it is still right, so it is taken along.

    A cache belongs to the folder the game was in. Only a cache whose game is gone is taken, and only when the files of the
    game are the same: Unity writes a mark of the content into their names. Renaming takes no time and copies nothing."""
    import json
    import re
    game, target = Path(game).resolve(), game_cache(game)
    if (target/'asset-map.json').is_file() or not (target.parent).is_dir() or not game.is_dir(): return False
    here, used = None, set()  # caches of installations the editor knows and that are still there
    try:
        settings = json.loads((user_data_root()/'game-location.json').read_text(encoding='utf-8'))
        for place in [settings.get('game'), *(settings.get('games') or {})]:
            if isinstance(place, str) and place and Path(place).resolve() != game and Path(place).is_dir(): used.add(game_cache(place).name)
    except (OSError, ValueError, AttributeError): pass
    for other in sorted(target.parent.iterdir()):
        if other == target or other.name in used or other.is_symlink() or not (other/'asset-map.json').is_file(): continue
        try:
            place = (other/'game-path.txt').read_text(encoding='utf-8').strip() if (other/'game-path.txt').is_file() else ''
            if place and Path(place).is_dir(): continue  # a second installation that is still there keeps its own
            done = json.loads((other/'asset-map.json').read_text(encoding='utf-8')).get('bundles') or {}
            if here is None: here = _bundles(game)
            known = {key.replace('\\', '/'): str(stamp).partition(':')[0] for key, stamp in done.items() if re.search(r'_[0-9a-f]{32}\.bundle$', key)}
            if not known or sum(str(here.get(key)) == size for key, size in known.items()) < len(known)*.8: continue
            if target.exists():
                if any(entry.name not in ('.resource-refresh.lock', '.audio-refresh.lock', '.migration.lock', 'game-path.txt') for entry in target.iterdir()): return False
                import shutil
                shutil.rmtree(target)
            os.rename(other, target)
            return True
        except (OSError, ValueError, AttributeError): continue
    return False


def prepare_game_cache(game):
    """Reuse a prior cache without moving/deleting the user's old installation."""
    adopt_moved_cache(game)
    try:
        if Path(game).is_dir():
            game_cache(game).mkdir(parents=True, exist_ok=True)
            note = game_cache(game)/'game-path.txt'
            if not note.is_file() or note.read_text(encoding='utf-8') != str(Path(game).resolve()): note.write_text(str(Path(game).resolve()), encoding='utf-8')
    except OSError: pass
    source, target = Path(game).resolve()/'StudentAgeStudio', game_cache(game)
    if source == target or saved_cache_path(str(preference_path())): return target
    target.mkdir(parents=True, exist_ok=True)
    marker = target/'.legacy-cache-imported'
    if marker.exists() or not source.is_dir(): return target
    import shutil
    import secrets
    from platform_support import lock_file, unlock_file
    with (target/'.migration.lock').open('a+b') as handle:
        # Copying a legacy cache can legitimately outlast the default lock timeout, so
        # this one waits longer; a peer that never finishes still surfaces as an error
        # instead of freezing the startup path.
        try:
            lock_file(handle, timeout=CACHE_MIGRATION_LOCK_TIMEOUT)
        except BlockingIOError as error:
            raise RuntimeError('另一个窗口正在迁移旧缓存，请稍后重新打开编辑器。') from error
        try:
            if marker.exists(): return target
            for directory, folders, files in os.walk(source, followlinks=False):
                base = Path(directory)
                folders[:] = [n for n in folders if n not in ('Exports','Backups') and not (base/n).is_symlink() and not (hasattr(base/n, 'is_junction') and (base/n).is_junction())]
                for name in files:
                    origin = base/name
                    if origin.is_symlink() or name.endswith(('.tmp','.lock')): continue
                    dest = target/origin.relative_to(source)
                    if dest.exists(): continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    temp = dest.with_name(dest.name+'.'+secrets.token_hex(4)+'.tmp')
                    try:
                        shutil.copy2(origin,temp)
                        os.replace(temp,dest)
                    finally: temp.unlink(missing_ok=True)
            marker.write_text(str(source),encoding='utf-8')
        finally: unlock_file(handle)
    return target
