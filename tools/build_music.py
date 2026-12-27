"""Fit the weights by which scoring.py chooses a piece ("cues" in standalone/music-patterns.json) from tools/music-cases.json.

A case is one place where the original starts a piece: what kind of event it is, whose, how close the two are, the school
stage, the season, the light of the background, the mood of the moment and of everything the piece accompanies, and the
pieces of the events next to it in the story. No text. Cases of one scene (both protagonists' versions) share a `group`.

  python3 tools/build_music.py            fit on all cases and write
  python3 tools/build_music.py --check    leave out a tenth of the scenes at a time and print how often the piece the
                                          original uses is chosen first, or is among the first three

Needs numpy. The labels, theme songs and neighbours (`ties`) are fixed amounts the fit works around, see scoring.ties.
"""
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'standalone'))
import scoring  # noqa: E402

PATTERNS, CASES = ROOT / 'standalone/music-patterns.json', ROOT / 'tools/music-cases.json'
STRENGTH, OTHER, STEPS, LEAST = .8, .25, 400, .1  # how far weights are held back; what a start of the other sort counts; rounds; smaller weights are left out
KNOWN = ('near', 'stage', 'season', 'light')
EMPTY = {'opening': False, 'lover': False, 'near': 0, 'before': 0, 'who': '', 'stage': '', 'season': '', 'light': '', 'mood': [], 'scene': [], 'times': [], 'span': {}, 'beside': {}}


def share(cases):
    """Several starts of one piece in one scene count as one."""
    many = Counter((c['group'], c['opening'], c['track']) for c in cases)
    return [1 / many[c['group'], c['opening'], c['track']] for c in cases]


def told(c):
    return {k: c[k] for k in ('name', 'who', 'lover', 'span', *KNOWN)}


def fit(cases, part):
    """{cue: {track: weight}} for starts at the first line (首) or later (中): multinomial regression around the fixed ties."""
    import numpy as np
    opening, tracks = part == '首', scoring.data()['tracks']
    at = {t['id']: n for n, t in enumerate(tracks)}
    cases, counts = zip(*[(c, w * (1 if c['opening'] == opening else OTHER)) for c, w in zip(cases, share(cases)) if c['track'] in at])
    given = [scoring.signs(c['mood'], c['scene'], opening=c['opening'], **told(c)) for c in cases]
    names = sorted({k for g in given for k in g})
    x, base, true = np.zeros((len(cases), len(names))), np.zeros((len(cases), len(tracks))), np.zeros((len(cases), len(tracks)))
    for i, (c, g) in enumerate(zip(cases, given)):
        for n, k in enumerate(names):
            x[i, n] = g.get(k, 0)
        true[i, at[c['track']]] = 1
        for n, t in enumerate(tracks):
            strange = bool(scoring._people() & set(t['with'])) and c['who'] not in t['with']
            base[i, n] = -9 if strange else scoring.ties(t, c['mood'], c['scene'], opening=c['opening'], who=c['who'], times={*c['times'], c['season'], c['light']}, span=c['span'], beside=c['beside'])
    counts = np.array(counts)[:, None]
    held = np.array([[.15 if k == '常用' else STRENGTH] for k in names])
    step = 1 / (.5 * np.linalg.eigvalsh((x * counts).T @ x)[-1] + held.max())
    now = ahead = np.zeros((len(names), len(tracks)))
    pace = 1.0
    for _ in range(STEPS):
        out = x @ ahead + base
        out = np.exp(out - out.max(1, keepdims=True))
        out /= out.sum(1, keepdims=True)
        new = ahead - step * (x.T @ ((out - true) * counts) + held * ahead)
        faster = (1 + (1 + 4 * pace * pace) ** .5) / 2
        ahead, now, pace = new + (pace - 1) / faster * (new - now), new, faster
    return {k: row for n, k in enumerate(names) if (row := {str(t['id']): round(float(now[n, m]), 2) for m, t in enumerate(tracks) if abs(now[n, m]) >= LEAST})}


def use(cues):
    scoring.data()['cues'] = cues
    scoring._weights.cache_clear()


def rank(c):
    """Where the original's piece stands in the tool's list, 0 for the first."""
    got = [t['id'] for t, _ in scoring.choose(c['mood'], c['scene'], opening=c['opening'], times=c['times'], beside=c['beside'], used={c['before']} - {0}, top=99, **told(c))]
    return got.index(c['track']) if c['track'] in got else 99


def report(ranks, cases, label):
    weight, out = share(cases), []
    for name, those in (('全部', lambda c: True), ('首句', lambda c: c['opening']), ('场中', lambda c: not c['opening'])):
        mine = [(w, r) for w, r, c in zip(weight, ranks, cases) if those(c)]
        whole = sum(w for w, _ in mine) or 1
        out.append(f'{name} 首选 {sum(w for w, r in mine if r < 1) / whole:.0%}、前三 {sum(w for w, r in mine if r < 3) / whole:.0%}')
    print(label, '；'.join(out))


def check(cases, rounds=3):
    """Every scene is judged by weights that have not seen it."""
    total = []
    for seed in range(rounds):
        groups = sorted({c['group'] for c in cases})
        random.Random(seed).shuffle(groups)
        ranks = [None] * len(cases)
        for part in range(10):
            left = set(groups[part::10])
            rest = [c for c in cases if c['group'] not in left]
            use({at: fit(rest, at) for at in '首中'})
            for n, c in enumerate(cases):
                if c['group'] in left:
                    ranks[n] = rank(c)
        total.append(ranks)
    report([r for ranks in total for r in ranks], [c for _ in total for c in cases], f'逐次留出一成场次（{len(cases)} 处，{rounds} 轮）')


def text(value):
    """JSON with short lists and rows on one line."""
    out = json.dumps(value, ensure_ascii=False, indent=1)
    for _ in range(2):
        out = re.sub(r'\[\s+((?:[^\[\]{}]|\[[^\[\]{}\n]*\])*?)\s+\]', lambda m: '[' + re.sub(r'\s*\n\s*', ' ', m[1]) + ']', out)
    return re.sub(r'\{\s+("-?\d+": [^{}]*?)\s+\}', lambda m: '{' + re.sub(r'\s*\n\s*', ' ', m[1]) + '}', out) + '\n'


if __name__ == '__main__':
    cases = [{**EMPTY, **c} for c in json.loads(CASES.read_text('utf-8'))['cases']]
    if '--check' in sys.argv:
        check(cases)
        sys.exit()
    patterns = json.loads(PATTERNS.read_text('utf-8'))
    patterns['cues'] = {at: fit(cases, at) for at in '首中'}
    use(patterns['cues'])
    report([rank(c) for c in cases], cases, '参与统计的起点')
    PATTERNS.write_text(text(patterns), 'utf-8')
    print(PATTERNS.name, PATTERNS.stat().st_size)
