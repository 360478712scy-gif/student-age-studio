"""Read durable preferences, including pre-onboarding versions, without data loss."""
import json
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
        kept = path.with_name(path.name + '.damaged')
        if not kept.exists():
            shutil.copyfile(path, kept)
    except OSError:
        pass
    return {}
