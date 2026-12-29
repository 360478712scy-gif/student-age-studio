"""Read durable preferences, including pre-onboarding versions, without data loss."""
import json
import os
import shutil
from pathlib import Path


def load(path):
    path = Path(path)
    data = read(path)
    if data is None:
        return {'onboardingComplete': False}
    if 'onboardingComplete' not in data:
        # Old releases persisted preferences and the game location before this
        # flag existed. Upgrading them must not start first-run setup again.
        location = read(path.with_name('game-location.json'))
        data['onboardingComplete'] = bool(location and location.get('game'))
    return data


def read(path):
    """A settings file as a dictionary, None when there is none.

    A damaged one never keeps the editor closed: it counts as empty and a copy stays beside it before it is written again."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        pass
    try:
        set_aside(path, move=False)
    except OSError:
        pass
    return {}


def set_aside(path, move=True):
    """Before a settings file is written: what stands there and cannot be read stays beside it as .damaged, .damaged-2, … One that does not even open is
    renamed, if it may be. OSError when neither is possible: then nothing may be written in its place."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return
    except OSError:
        if not move:
            raise
        return os.rename(path, _free(path))
    try:
        if isinstance(json.loads(raw.decode('utf-8-sig')), dict):
            return
    except (ValueError, RecursionError):
        pass
    if not any(_same(kept, raw) for kept in path.parent.glob(path.name + '.damaged*')):
        shutil.copyfile(path, _free(path))


def _free(path):
    names = (path.with_name(path.name + '.damaged' + (f'-{n}' if n > 1 else '')) for n in range(1, 1000))
    return next(name for name in names if not os.path.lexists(name))


def _same(path, raw):
    try:
        return path.stat().st_size == len(raw) and path.read_bytes() == raw
    except OSError:
        return False
