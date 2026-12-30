"""Read durable preferences, including pre-onboarding versions, without data loss."""
import json
import os
import shutil
from pathlib import Path

import wording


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
    try:
        return _read(path, False)
    except OSError:
        return {}


def latest(path, api, what):
    """The same for whoever is about to write it. What cannot be read is put aside first; where that is not possible the window says so, and nothing may be written."""
    try:
        return settled(path)
    except OSError as error:
        raise api.ApiError(f'无法读取{what}，原文件已保留：{wording.why(error)}。', 500, 'settings_unreadable')


def settled(path):
    """`latest` for whoever has words of their own for it: OSError when what stands in the file can neither be read nor be put aside."""
    return _read(path, True)


def _read(path, move):
    """None without a file, {} for one that cannot be read. What stands in it stays beside it as .damaged, .damaged-2, …: a copy, or the file itself when it
    does not even open and `move` allows it. OSError when that is not possible."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        if not move:
            raise
        os.rename(path, _free(path))
        return {}
    try:
        data = json.loads(raw.decode('utf-8-sig'))
        if isinstance(data, dict):
            return data
    except (ValueError, RecursionError):
        pass
    copy_aside(path, raw)
    return {}


def copy_aside(path, raw):
    """A copy of a damaged file beside it, once for each state of it."""
    if not any(_same(kept, raw) for kept in path.parent.glob(path.name + '.damaged*')):
        shutil.copy(path, _free(path))  # with its rights: some are for the eyes of their owner only


def _free(path):
    names = (path.with_name(path.name + '.damaged' + (f'-{n}' if n > 1 else '')) for n in range(1, 1000))
    return next(name for name in names if not os.path.lexists(name))


def _same(path, raw):
    try:
        return path.stat().st_size == len(raw) and path.read_bytes() == raw
    except OSError:
        return False
