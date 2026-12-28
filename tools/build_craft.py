"""Measure how the original stages its events, what it gives and when they come: standalone/craft.json, read by craft.py.

The game is only read. What a person had to look at or to read in the game's code stands in tools/craft-cases.json: which
number shows which picture of whom, the rules of the triggers, the words of movements and of attitudes, and 530 ways through
events whose moment was named from the words alone. Neither file holds dialogue, only numbers, short signs and line numbers.

  python3 tools/build_craft.py            read the original through the editor and write craft.json (about a minute)
  python3 tools/build_craft.py --check    leave out a fifth of the stories at a time (both protagonists' versions together) and
                                          print how often the tools agree with the original and how often the review objects
  --game DIR                              another installation than the one the editor uses
  --tables DIR                            read DIR/TalkCfg.json, OptionCfg.json, EvtCfg.json, PersonCfg.json, BgCfg.json instead

Needs numpy.
"""
import json
import math
import random
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'standalone'))
import craft  # noqa: E402
import scoring  # noqa: E402

TARGET, CASES = ROOT / 'standalone/craft.json', ROOT / 'tools/craft-cases.json'
MAIN = (0, 3, 101, 102, 103, 104, 105, 201, 202, 203, 204)
LATE = (103, 204)                                      # met in 初一, the others in 小学
CARE = 8                                               # events with a face on at least so many of a hundred lines count for “whether”
given = json.loads(CASES.read_text('utf-8'))
norm = lambda x: re.sub(r'<[^>]*>|\{\d+\}|[\s，。！？…、（）“”~～—\-!?,.：:；;《》"\']', '', x or '').replace('她', '他').replace('妳', '你')


def original():
    """The tables of the installed game, as the editor reads them."""
    names = ('EvtCfg', 'PersonCfg', 'BgCfg', 'TalkCfg', 'OptionCfg')
    if '--tables' in sys.argv:
        folder = Path(sys.argv[sys.argv.index('--tables') + 1])
        return [json.loads((folder / f'{n}.json').read_text('utf-8')) for n in names]
    import studio_author
    store = studio_author.Author(game=sys.argv[sys.argv.index('--game') + 1] if '--game' in sys.argv else None).store
    talk = store.original_dialogue
    return [*[{str(k): v for k, v in store.catalog_rows(n).items()} for n in names[:3]], *[{str(k): v for k, v in talk.rows(n, sorted(talk.numbers(n))).items()} for n in names[3:]]]


E, P, B, T, O = original()
BG = {int(k): v for k, v in B.items()}
ids = craft.ints


def people():
    out = {}
    for k, p in P.items():
        n = p.get('name') or ''
        names = [n, *([n[1:]] if len(n) == 3 else []), *[x for x in p.get('nicknames') or [] if x], *{1: ('妈妈', '母亲', '老妈'), 5: ('爸爸', '父亲', '老爸')}.get(int(k), ())]
        out[int(k)] = {'names': [x for x in dict.fromkeys(names) if len(x) > 1], 'gender': p.get('gender')}
    return out


PEOPLE = people()


def chain(e):
    """All lines of an event."""
    out, todo = {}, [*ids(e.get('talkId')), *[t for o in ids(e.get('options')) for f in ('talkId', 'talkId2') for t in ids((O.get(str(o)) or {}).get(f))]]
    while todo:
        t = todo.pop()
        if t in out or str(t) not in T:
            continue
        r = out[t] = T[str(t)]
        todo += [*ids(r.get('nextTalk')), *ids(r.get('nextTalk2')), *[x for o in ids(r.get('option')) for f in ('talkId', 'talkId2') for x in ids((O.get(str(o)) or {}).get(f))]]
    return out


CHAIN = {int(k): chain(e) for k, e in E.items()}


def linked():
    """Events that wait for one with the same person: steps of a longer story."""
    line, option, out = defaultdict(set), defaultdict(set), set()
    for e, ls in CHAIN.items():
        for t, r in ls.items():
            line[t].add(e)
            for o in ids(r.get('option')):
                option[o].add(e)
    for k, e in E.items():
        for c in craft.conditions(e):
            if len(c) > 2 and c[0] == 3:
                for s in {1: {int(abs(c[2]))}, 2: option[int(abs(c[2]))], 3: line[int(abs(c[2]))]}.get(abs(int(c[1])), ()):
                    if str(s) in E and e.get('npc') and E[str(s)].get('npc') == e.get('npc'):
                        out |= {int(k), s}
    return out


LINKED = linked()


def about(k):
    """(kind, lover, school stage, sex or None) of an event."""
    e = E[str(k)]
    seen = scoring.about(e)
    said = {int(c[2]) for c in craft.conditions(e) if len(c) == 3 and c[:2] == [1, 99]}
    sex = said.pop() - 1 if len(said) == 1 else {103: 0, 105: 0, 202: 1, 204: 1}.get(int(craft.num(e.get('npc'))))
    return scoring.kind(e, lover=seen['lover'], linked=k in LINKED), seen['lover'], seen['stage'], sex


ABOUT = {k: about(k) for k in CHAIN}


def play(k):
    """Every line of an event once, on the way that first leads to it: [(sex, line, row, what happened, the line before)]."""
    e, out, done = E[str(k)], [], set()
    starts = ids(e.get('talkId'))
    split = len(starts) > 1 or any(len(ids(r.get(f))) > 1 for r in CHAIN[k].values() for f in ('nextTalk', 'nextTalk2'))
    for girl in ((0, 1) if split else (0,)) if starts else ():
        todo = [(starts[1] if girl and len(starts) > 1 else starts[0], craft.Stage(BG), None)]
        while todo:
            t, st, p = todo.pop()
            if t in done or str(t) not in T:
                continue
            done.add(t)
            did = st.step(T[str(t)])
            out.append((girl if split else None, t, T[str(t)], did, p))
            after = craft.follow(T[str(t)], O, girl)
            todo += [(x, st.copy() if len(after) > 1 else st, t) for x, _ in reversed(after)]
    return out


def families():
    """{event: number of its story}: versions of one scene share lines, for him and for her or told again."""
    where, parent = defaultdict(set), {k: k for k in CHAIN}

    def top(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    size = {}
    for k, ls in CHAIN.items():
        long = {norm(craft.words(r)) for r in ls.values()}
        long = {x for x in long if len(x) >= 10}
        size[k] = max(1, len(long))
        for x in long:
            where[x].add(k)
    both = Counter((a, b) for v in where.values() if 2 <= len(v) <= 8 for a in v for b in v if a < b)
    for (a, b), n in sorted(both.items()):
        if n >= 2 or n / min(size[a], size[b]) >= .2:
            parent[top(a)] = top(b)
    return {k: top(k) for k in CHAIN}


STORY = families()


def folds(seed=1):
    stories = sorted(set(STORY.values()))
    random.Random(seed).shuffle(stories)
    at = {s: n % 5 for n, s in enumerate(stories)}
    return {k: at[STORY[k]] for k in CHAIN}


# ── faces ──
def picture(w, number, key, stage):
    """The number the original writes for the picture this number shows; one meant for the other school stage keeps its meaning."""
    same = {n: p['number'] for p in given['faces'][key]['pictures'] for n in (p['number'], *p.get('same', ()))}
    if number in same:
        return same[number]
    if not stage and (other := key[:-1] + '0') in given['faces']:
        same = {n: p['number'] for p in given['faces'][other]['pictures'] for n in (p['number'], *p.get('same', ()))}
        return same.get(number, 0)
    return 0


def acting():
    """One row for every main person on stage and every line: the signs of the line, the face before, the face it gets."""
    out, have = [], defaultdict(set)
    bring = {w: PEOPLE[w] | {'names': [n for n in PEOPLE[w]['names'] if len(n) > 1]} for w in MAIN}
    for k in CHAIN:
        kind, lover, stage, sex = ABOUT[k]
        lines = play(k)
        mine = [(tuple(ids(r.get('roleIds'))), norm(craft.words(r))) for _, _, r, _, _ in lines if len(norm(craft.words(r))) >= 4]
        if not mine or sum(x in have[STORY[k]] for x in mine) / len(mine) >= .5:
            continue                                   # the other protagonist's copy
        have[STORY[k]].update(mine)
        text = {t: {'who': [w for w in ids(r.get('roleIds')) if w >= 0] or [-1], 'x': str(r.get('content') or '')} for _, t, r, _, _ in lines}
        nexts = {p: t for _, t, _, _, p in reversed(lines) if p}
        for girl, t, r, did, p in lines:
            if not craft.words(r):
                continue
            s = girl if girl is not None else sex or 0
            faces = {int(a[0]): int(craft.num(a[2])) for a in craft.acts(r) if int(a[1]) == 3000 and len(a) > 2}
            moves = {int(a[0]): {int(b[1]) for b in craft.acts(r) if b[0] == a[0]} for a in craft.acts(r)}
            for w in dict.fromkeys([*did['on'], *faces]):
                if w not in MAIN:
                    continue
                key = f"{w}{'' if w else 'mf'[s]}-{0 if stage == '小学' and w not in LATE else 1}"
                now, age = did['poses'].get(w, (0, 0)) if w in did['before'] and w not in did['cleared'] else (0, 0)
                line = {**text[t], 'on': list(did['on'])}
                now = picture(w, now, key, stage)
                out.append({'k': k, 't': t, 'w': w, 'kind': 'self' if w in line['who'] else 'narr' if line['who'] == [-1] else 'other', 'now': now, 'age': age, 'set': picture(w, faces[w], key, stage) if w in faces else None,
                            'key': key, 'stage': stage, 'sex': s, 'lover': lover, 'x': norm(line['x']), 'line': line, 'moves': moves.get(w, set()),
                            'signs': craft.signs(line, w, people=bring, prev=text.get(p), after=text.get(nexts.get(t)), now=now, age=age, fresh=w not in did['before'] or w in did['cleared'], key=key, lover=lover)})
    return out


def careful(rows):
    seen, set_ = defaultdict(set), defaultdict(set)
    for r in rows:
        seen[r['k']].add(r['t'])
        if r['set'] is not None:
            set_[r['k']].add(r['t'])
    return {k for k in seen if len(seen[k]) >= 8 and 100 * len(set_[k]) / len(seen[k]) >= CARE}


def pick(shown, y, least, most, classes):
    """The signs that tell the classes apart best."""
    total, c = np.bincount(y, minlength=classes) / len(y), defaultdict(lambda: np.zeros(classes))
    for f, l in zip(shown, y):
        for q in f:
            c[q][l] += 1
    score = {f: float(((v - v.sum() * total) ** 2 / (v.sum() * total + 1)).max()) for f, v in c.items() if v.sum() >= least}
    return {f: i for i, f in enumerate(sorted(sorted(score, key=lambda f: (-round(score[f], 6), f))[:most]))}


def pack(shown, index):
    out = np.zeros((len(shown), len(index)), np.float32)
    for n, f in enumerate(shown):
        for i, a in craft.amounts(f, index):
            out[n, i] = a
    return out


def fit(x, y, classes, hold, steps, prior=None, weight=None):
    """Softmax regression, held back by `hold`."""
    n, m = x.shape
    now = ahead = np.zeros((m, classes), np.float32)
    true, pace, v = np.zeros((n, classes), np.float32), 1.0, np.random.default_rng(0).normal(size=m).astype(np.float32)
    true[np.arange(n), y] = 1
    for _ in range(10):
        v = x.T @ (x @ v)
        size = np.linalg.norm(v)
        v /= size
    step = 1 / (.5 * size + hold)
    for _ in range(steps):
        s = x @ ahead + (0 if prior is None else prior)
        s = np.exp(s - s.max(1, keepdims=True))
        off = s / s.sum(1, keepdims=True) - true
        if weight is not None:
            off *= weight[:, None]
        new = ahead - step * (x.T @ off + hold * ahead)
        faster = (1 + math.sqrt(1 + 4 * pace * pace)) / 2
        ahead, now, pace = new + (pace - 1) / faster * (new - now), new, faster
    return now


def model(rows, care):
    """The weights of `likely`: which face (all changes of a face), whether at all (events staged with care)."""
    changed = [r for r in rows if r['set'] is not None]
    classes = sorted({r['set'] for r in changed})
    at, many = {c: i for i, c in enumerate(classes)}, Counter((STORY[r['k']], r['w'], r['x'], r['set']) for r in changed)

    def allowed(r):
        out = np.full(len(classes), -30.0, np.float32)
        for key in (r['key'], *([r['key'][:-1] + '0'] if not r['stage'] and r['key'][:-1] + '0' in given['faces'] else [])):
            for p in given['faces'][key]['pictures']:
                if p['number'] in at:
                    out[at[p['number']]] = 0
        return out
    y, prior = np.array([at[r['set']] for r in changed]), np.stack([allowed(r) for r in changed])
    index = pick([r['signs'] for r in changed], y, 4, 1500, len(classes))
    x = pack([r['signs'] for r in changed], index)
    w = fit(x, y, len(classes), 4, 70, prior, np.array([1 / many[STORY[r['k']], r['w'], r['x'], r['set']] for r in changed], np.float32))
    w -= w.mean(1, keepdims=True)
    names, r2 = sorted(index, key=index.get), lambda v: 0 if abs(v) < .05 else round(float(v), 2)
    out = {'which': {'classes': classes, 'signs': names, 'weights': [[r2(v) for v in q] for q in w]}}
    for kind in ('self', 'narr'):
        some = [r for r in rows if r['kind'] == kind and r['k'] in care]
        z = np.array([r['set'] is not None for r in some], int)
        only = pick([r['signs'] for r in some], z, 8, 1000, 2)
        q = fit(pack([r['signs'] for r in some], only), z, 2, 6, 60)
        out['when_' + kind] = {'signs': sorted(only, key=only.get), 'weights': [round(float(v), 2) for v in q[:, 1] - q[:, 0]]}
    return out


def lasting(rows):
    """{feeling: [a quarter, three quarters, ninety-seven of a hundred]}: for how many lines a face stays before it is changed or gone."""
    out, last = defaultdict(list), {}
    for r in rows:
        if r['set'] is not None and r['now']:
            out[craft.MEANS.get(r['now'])].append(r['age'])
        last[r['k'], r['w']] = r
    for r in rows:                                     # still there when somebody speaks for himself: the long ones count
        if r['kind'] == 'self' and r['now'] and r['set'] is None and r['age'] >= 6:
            out[craft.MEANS.get(r['now'])].append(r['age'])
    return {k: [int(np.quantile(v, q)) for q in (.25, .75, .99)] for k, v in out.items() if k and len(v) >= 15}


# ── movements ──
CODES = {'沉': {3001}, '晃': {3002}, '转': {3005}, '移': {3004}, '竖': {3008}, '泡': {3009}}


def verbs(rows):
    """({class of verbs: {'words', 'narr': {'n', movement: how often, 'any': the share of the lines with no other such verb on which there is one}, 'said': …}},
    {'deed' somebody does something there is no verb for, 'idle' is not spoken of, '' and the ways to end words: the share on which they move}), each text once."""
    out, seen, alone, rest = {}, set(), defaultdict(list), defaultdict(list)
    bring = {**PEOPLE}
    for r in rows:
        if r['kind'] == 'other' or (key := (r['w'], r['x'], r['kind'])) in seen:
            continue
        seen.add(key)
        text = '，'.join(craft.directions(r['line']['x'])) if r['kind'] == 'self' else '，'.join(craft.doing(r['line']['x'], r['w'], r['line']['on'], bring))
        moved, side = any(codes & r['moves'] for codes in CODES.values()), 'said' if r['kind'] == 'self' else 'narr'
        hit = [name for name, pattern in given['verbs'].items() if text and re.search(pattern, text)]
        for name in hit:
            part = out.setdefault(name, {'words': given['verbs'][name], 'narr': Counter(), 'said': Counter()})[side]
            part['n'] += 1
            part.update(g for g, codes in CODES.items() if codes & r['moves'])
        if len(hit) == 1:
            alone[hit[0], side].append(moved)
        elif not hit:
            rest[craft.ending(r['line']['x']) if side == 'said' else 'deed' if text else 'idle'].append(moved)
    share = lambda v: round(float(np.mean(v)), 2)
    for (name, side), v in alone.items():
        out[name][side]['any'] = share(v) if len(v) >= 10 else round(min(1, sum(out[name][side][g] for g in CODES) / out[name][side]['n']), 2)
    return {k: {'words': v['words'], 'narr': dict(v['narr']), 'said': dict(v['said'])} for k, v in out.items()}, {k: share(v) for k, v in sorted(rest.items())}


# ── who is there when a scene begins ──
def beginnings():
    """[(event, signs, whether on stage)] for everybody who speaks in a scene but not on its first line."""
    names, out, seen = {w: p['names'] for w, p in PEOPLE.items()}, [], set()
    for k in CHAIN:
        if ABOUT[k][0] in ('恋人短剧', '送礼反应', '场景物品', '活动'):
            continue
        main, lines = int(craft.num(E[str(k)].get('npc'))), play(k)
        by, kids = {t: (r, d, p) for _, t, r, d, p in lines}, defaultdict(list)
        for _, t, r, d, p in lines:
            kids[p].append(t)
        for _, t, r, did, p in lines:
            if not craft.words(r) or p and did['cut'] not in ('new', 'same'):
                continue
            way, at = [], t
            while at in by and len(way) < 300:         # one way through the scene
                row, d, _ = by[at]
                if craft.words(row):
                    if way and d['cut'] in ('new', 'same'):
                        break
                    way.append({'who': [w for w in ids(row.get('roleIds')) if w >= 0] or [-1], 'x': str(row.get('content') or '')})
                at = kids[at][0] if kids[at] else None
            key = tuple(norm(l['x']) for l in way[:3])
            if key in seen:
                continue
            seen.add(key)
            for w in dict.fromkeys(w for l in way for w in l['who'] if w >= 0):
                n, f = craft.present(way, w, names, set(did['cleared']), main, p is None)
                if n:
                    out.append((k, [float(v) for v in f], w in did['on']))
    return out


def logistic(x, y, held=1.0):
    w, r = np.zeros(x.shape[1]), np.eye(x.shape[1]) * held
    r[0, 0] = .01
    for _ in range(60):
        p = 1 / (1 + np.exp(-x @ w))
        s = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + r, x.T @ (p - y) + r @ w)
        w -= s
        if abs(s).max() < 1e-8:
            break
    return [round(float(v), 3) for v in w]


# ── habits of whole events ──
def nodes(k, sex=None):
    kind, lover, stage, own = ABOUT[k]
    return craft.walk(E[str(k)], T, O, BG, own or sex or 0)


def few(rows, weights):
    """{kind and school stage: the share of the changes the words ask for below which hardly any event of the original stays}."""
    asked, made, out = Counter(), Counter(), defaultdict(list)
    parts = {k: (np.array(weights['when_' + k]['weights']), {f: i for i, f in enumerate(weights['when_' + k]['signs'])}) for k in ('self', 'narr')}
    for r in rows:
        if r['kind'] == 'self' or r['kind'] == 'narr' and '写到' in r['signs']:
            if len(given['faces'][r['key']]['pictures']) >= 3:
                w, index = parts[r['kind']]
                asked[r['k']] += 1 / (1 + math.exp(-sum(a * w[i] for i, a in craft.amounts(r['signs'], index))))
                made[r['k']] += r['set'] is not None
    for k, v in asked.items():
        if v >= craft.FEW and ABOUT[k][2]:
            out[craft.season(ABOUT[k][0], ABOUT[k][2])].append(made[k] / v)
    return {k: round(float(np.quantile(v, .015)), 3) for k, v in out.items() if len(v) >= 20 and sum(x == 0 for x in v) <= .05 * len(v)}


def habits(keys, walked):
    """Per kind of event and school stage: faces and movements per hundred lines as [rarely less, a quarter, three quarters, rarely
    more], and what is hardly ever exceeded. Where the original often leaves them out altogether, nothing is too few."""
    share, runs, gains, options, gives = defaultdict(lambda: defaultdict(list)), [], defaultdict(list), defaultdict(list), defaultdict(list)
    dense, long_, short, said = defaultdict(list), defaultdict(list), defaultdict(list), []
    people = ('人物主线', '人物支线', '恋爱剧情', '表白')
    q = lambda v, p: round(float(np.quantile(v, p)), 1)
    for k in keys:
        kind, _, stage, _ = ABOUT[k]
        n, part, run = craft.busy(walked[k])
        runs.append(run)
        if n >= 20:
            for name, v in part.items():
                for key in dict.fromkeys((kind, *([craft.season(kind, stage)] if stage else ()))):
                    share[key][name].append(v)
        if (8 <= n < 30 if kind in people else 10 <= n < 20):
            dense['人物' if kind in people else kind].append(part['表情'])
        sort = {1: '按钮', 101: '按钮', 102: '按钮', 61: '路人', 63: '路人', 70: '电话', 71: '电话'}.get(int(craft.num(E[str(k)].get('type')))) if not LIT.get(k) else None
        sort = None if sort == '按钮' and int(craft.num(E[str(k)].get('npc'))) in MAIN[1:] else sort
        if kind in people or sort:
            ways = [0]
            for x in walked[k]:
                if not x.next:
                    m, y = 0, x
                    while y is not None:
                        m, y = m + bool(y.text), y.back
                    ways.append(m)
            for key in dict.fromkeys((kind, *([craft.season(kind, stage)] if stage else ()))) if kind in people else ():
                long_[key].append(max(ways))
            if sort:
                short[sort].append(max(ways))
        gives[kind].append(any(craft.rows(r, f) for x in walked[k] for r in (x.row, *[O.get(str(o)) for o in ids(x.row.get('option')) if o != 1]) for f in ('effect', 'effect2')))
        gains[kind].append(max((craft._total(x) for x in walked[k] if not x.next), default=0))
        for x in walked[k]:
            real = [o for o in ids(x.row.get('option')) if o not in craft.CLOSING and str(o) in O]
            if len(real) > 1:
                options[kind].append(len(real))
                said += [len(re.sub(r'\W', '', craft.words(O[str(o)]))) for o in real] if kind not in ('行动小事件', '活动', '其他') else []
    least = lambda v: max(q(v, .01), .1) if sum(x == 0 for x in v) <= .03 * len(v) else 0
    out = {kind: {name: [least(v), q(v, .25), q(v, .75), round(1.1 * q(v, .997) + 3, 1)] for name, v in part.items()} for kind, part in share.items() if len(part['表情']) >= 25}
    most = lambda table, floor: {k: max(floor, math.ceil(np.quantile(v, .997))) for k, v in table.items() if len(v) >= 25}
    top = {k: max(25, round(1.1 * q(v, .99) + 3, 1)) for k, v in dense.items() if len(v) >= 10}
    top.update({k: top['人物'] for k in people if '人物' in top})
    return out, {'words': int(np.quantile(said, .99)), 'dense': {k: v for k, v in top.items() if k != '人物'}, 'length': {**{k: [q(v, .02), q(v, .25), q(v, .75)] for k, v in long_.items() if len(v) >= 25}, **{k: [q(v, .1), q(v, .25), q(v, .75)] for k, v in short.items() if len(v) >= 25}},
                 'run': int(np.quantile(runs, .999)), 'gains': most(gains, 3), 'gives': {k: round(float(np.mean(v)), 2) for k, v in gives.items() if k in ('电话', '新闻', '节日', '路人') and len(v) >= 15 and np.mean(v) >= .9}, 'options': {**most(options, 4), '其他': 6}}


# ── effects ──
def labels(k, node):
    """What the last part of a way gives, from the last choice to its end."""
    out = set()
    n = node
    while n is not None:
        for e in craft.rows(n.row, 'effect'):
            g, a, b = craft.gain(e), int(e[0]), int(e[1])
            if g:
                out.add(g[0] if g[0] == '学科进度' else g[0] + ('+' if g[1] >= 0 else '-'))
            elif a == 60 and b in (1, 2, 3):
                out.add('得到物品')
            elif (a, b) in ((7, 2), (2, 998), (999, 10)):
                out.add({7: '状态', 2: '心态', 999: '提示'}[a])
        if n.how[0] in ('option', 'failed'):
            break
        n = n.back
    return out, n.how[1] if n is not None and n.how[0] in ('option', 'failed') else 0


def rewards(keys, walked):
    """Counts of what is given by kind of event and by the attitude of the option."""
    kind, att, whole, ways, seen = defaultdict(Counter), defaultdict(Counter), Counter(), defaultdict(list), set()
    for k in keys:
        for n in walked[k]:
            if not n.next and n.text:
                got, option = labels(k, n)
                key = (STORY[k], option, n.t, tuple(sorted(got)))
                if key not in seen:
                    seen.add(key)
                    ways[STORY[k]].append((k, craft.words(O.get(str(option))), got))
    for story in ways.values():
        w = len(story) ** -.5
        for k, option, got in story:
            stage = ABOUT[k][2]
            for c in (whole, kind[ABOUT[k][0]], kind[f'{ABOUT[k][0]}·{stage[:1] or "?"}'], *[att[a] for a, p in given['attitudes'].items() if option and re.search(p, option)]):
                c['n'] += w
                c['any'] += w * bool(got)
                for x in got:
                    c[x] += w
    few = lambda c: {k: round(v, 2) for k, v in sorted(c.items()) if v >= .3 or k in ('n', 'any')}
    return {'all': few(whole), 'kind': {k: few(v) for k, v in kind.items()}, 'attitude': {k: few(v) for k, v in att.items()}}


def moments():
    """What the original gives in which moment, from the 530 ways named by their words alone: the first table of 效果与数值.md."""
    out = defaultdict(Counter)
    for _, letters, got in given['labelled']:
        out[letters[0]].update(got or ['不给'])
        out[letters[0]]['n'] += 1
    return {given['moments'][m]['name']: c for m, c in sorted(out.items(), key=lambda x: -x[1]['n'])}


def amounts(keys):
    """{effect: {'n', '常' the usual amount, '顶' hardly ever more}}, in shares of the school stage. The beginning of a love (100) and
    the end of a friendship (-100, -200) are no amounts."""
    size = defaultdict(list)
    for k in keys:
        kind, _, stage, _ = ABOUT[k]
        for t, r in CHAIN[k].items() if kind not in ('活动', '其他') else ():
            for row in (r, *[O[str(o)] for o in ids(r.get('option')) if str(o) in O and o not in craft.CLOSING]):
                for f in ('effect', 'effect2'):
                    for e in craft.rows(row, f):
                        g = craft.gain(e)
                        if g and not craft.turning(*g[:2]) and (stage or g[2] or g[0] in ('好感', '亲密度')):
                            size[g[0] + ('-' if g[1] < 0 else '+')].append(abs(craft.shares(*g[:3], stage)))
    q = lambda v, p: round(float(sorted(v)[min(len(v) - 1, int(p * len(v)))]), 2)
    return {k: {'n': len(v), '常': q(v, .5), '顶': max(q(v, .98 if len(v) >= 50 else .95), 2)} for k, v in size.items() if len(v) >= 8}


# ── when events come ──
def times():
    facts, out = given['facts'], {}
    out.update({k: facts[k] for k in ('triggers', 'codes', 'rounds', 'seasonTypes', 'seasonOrder', 'places')})
    out['persons'] = {str(w): {'name': P[str(w)]['name'], 'sex': {2: 0, 3: 1}.get((P[str(w)].get('init') or [0])[0], 2), 'gender': P[str(w)].get('gender'), 'fromRound': 27 if w in LATE else 3} for w in MAIN if w}
    craft.data()['times'].update({k: {int(a): b for a, b in v.items()} for k, v in out.items() if k != 'events'})
    events, liked = {}, defaultdict(list)
    for k, e in E.items():
        cs, npc = craft.conditions(e), int(craft.num(e.get('npc')))
        open_ = craft.rounds(e)
        line = lambda *head: next((craft.num(c[3]) for c in cs if len(c) > 3 and [int(v) for v in c[:3]] == list(head)), 0)
        events[k] = [int(craft.num(e.get('type'))), npc, e.get('mapId') or 0, next((int(c[2]) for c in cs if len(c) > 2 and c[:2] == [1, 99]), 0), [open_[0], open_[-1], len(open_)] if open_ else [], line(7, 1, npc), line(4, 1, 520), e.get('title')]
        if events[k][0] == 2 and npc in MAIN[1:] and open_ and events[k][5]:
            liked[f"{'late' if npc in LATE else 'early'}:{facts['rounds'][str(open_[0])][4]}"].append(events[k][5])
    out['events'] = events
    out['favorByGrade'] = {k: [min(v), *[sorted(v)[len(v) * q // 4] for q in (1, 2, 3)], max(v)] for k, v in liked.items()}
    out['festivals'] = {k: [craft.rounds(e), 1.0] for k, e in E.items() if int(craft.num(e.get('type'))) == 90 and craft.odds(e) == 1 and craft.rounds(e) and not any(c[0] == 101 and craft.num(c[2]) > 0 for c in craft.conditions(e) if len(c) > 2)}
    return out


def grounds(words):
    """{word: the backgrounds the original shows most often when a scene opens with it}, those with a time of day first."""
    out, seen = defaultdict(Counter), set()
    for k in CHAIN:
        for t, r in CHAIN[k].items() if ABOUT[k][0] not in ('活动', '恋人短剧') else ():
            bg, text = int(craft.num(r.get('bg'))), craft.words(r)
            if bg in BG and text and (bg, norm(text)) not in seen:
                seen.add((bg, norm(text)))
                for w in words.split('|'):
                    if w in text:
                        out[w][day(bg)] += 1
    return {w: best(c) for w, c in out.items() if best(c)}


day = lambda bg: bg // 10 * 10 + 1 if bg > 200000 and bg % 10 in (2, 3) and bg // 10 * 10 + 1 in BG else bg
best = lambda c: [b for b, n in sorted(c.items(), key=lambda x: (-x[1] * (1 if x[0] > 200000 else .4), x[0])) if n > 1][:3]


def maps():
    """{number of a place on the map: the pictures with which at least a quarter of the events there begin}."""
    out = defaultdict(Counter)
    for e in E.values():
        place, bg = int(craft.num(e.get('mapId'))), int(craft.num((T.get(str((ids(e.get('talkId')) or [0])[0])) or {}).get('bg')))
        if int(craft.num(e.get('type'))) in (2, 522, 61, 63) and 0 < place < 100 and bg in BG:
            out[place][day(bg)] += 1
    found = {str(m): [b for b in best(c) if b > 200000 and c[b] >= max(3, .25 * sum(c.values()))] for m, c in sorted(out.items()) if sum(c.values()) >= 5}
    return {m: v for m, v in found.items() if v}


def hours():
    """{place: [its picture by day, in the evening, at night]} where the last digit does not say it, by the names of the backgrounds."""
    out = defaultdict(lambda: [0, 0, 0])
    for k, b in sorted(BG.items()):
        name = str(b.get('name') or '')
        late = 2 if '（夕）' in name else 3 if '（夜）' in name else 1 if name and '（' not in name else 0
        if k > 200000 and late and not out[k // 10][late - 1]:
            out[k // 10][late - 1] = k
    return {str(k): v for k, v in out.items() if any(b and b % 10 != n for n, b in enumerate(v, 1))}


def gather(rows, keys, starts, walked):
    """Everything craft.json holds, measured on these events."""
    keys = set(keys)
    rows = [r for r in rows if r['k'] in keys]
    care = careful(rows)
    weights = model(rows, care)
    usual, limits = habits(keys, walked)
    lasts, sparse, (deeds, stirs) = lasting(rows), few(rows, weights), verbs(rows)
    names = {str(w): {'names': [n for n in dict.fromkeys([P[str(w)]['name'] if w else '主角', *(PEOPLE[w]['names'] if w else [])]) if n], 'gender': P[str(w)].get('gender')} for w in MAIN}
    some = [s for s in starts if s[0] in keys]
    return {'about': '原版全部事件的演出、效果与时机统计，由 tools/build_craft.py 算出。只含编号、数量与短线索，不含台词。',
            'faces': {'people': given['faces'], 'names': names}, 'model': weights, 'lasts': lasts, 'verbs': deeds, 'stirs': stirs, 'bubbles': given['bubbles'], 'grounds': grounds(given['places']), 'near': grounds(given['near']), 'maps': maps(), 'hours': hours(),
            'present': logistic(np.array([s[1] for s in some]), np.array([s[2] for s in some], float)), 'habits': usual, 'few': sparse, 'limits': {**limits, 'held': {k: v[2] for k, v in lasts.items()}, 'opposed': .8},
            'effects': {'tables': rewards(keys, walked), 'attitudes': {k: {'words': v} for k, v in given['attitudes'].items()}, 'ranges': {'amount': amounts(keys)}, 'unit': given['facts']['unit'], 'recommended': given['facts']['recommended']}, 'times': times()}


# ── how good it is, on stories that were left out ──
def use(found):
    """Let craft.py work with these numbers."""
    text = json.dumps(found, ensure_ascii=False)
    craft.data.cache_clear()
    craft.NAMES.cache_clear()
    was, craft.Path = craft.Path, lambda _: SimpleNamespace(with_name=lambda _: SimpleNamespace(read_text=lambda _: text))
    craft.data()
    craft.Path = was


def bare(k):
    """An event as somebody writes it who gives words, backgrounds, choices and effects and no staging."""
    return {str(t): {**r, 'roles': []} for t, r in CHAIN[k].items()}


def by_itself(k):
    """The entrances the editor puts down without being asked: whoever speaks, and the protagonist beside them."""
    e, talks, out = E[str(k)], bare(k), {}
    speaks = any(ids(r.get('roleIds'))[:1] == [0] for r in talks.values())
    todo, seen = [(t, {}, 0) for t in ids(e.get('talkId'))], set()
    while todo:
        t, here, bg = todo.pop()
        if t in seen or str(t) not in talks:
            continue
        seen.add(t)
        r, here = talks[str(t)], dict(here)
        new = int(craft.num(r.get('bg')))
        here = {} if new == -1 or new > 0 and new != bg else here
        bg = new if new > 0 else bg
        who = (ids(r.get('roleIds')) or [-1])[0]
        missing = [who] if who >= 0 and who not in here else []
        if speaks and 0 not in here and 0 not in missing and (here or missing):
            missing.append(0)
        for w in missing:
            here[w] = next((s for s in ((1, 3, 2) if w == 0 else (2, 3, 1)) if s not in here.values()), 3)
        out[t] = [[w, 1002, 1, here[w], 0] for w in missing]
        todo += [(x, here, bg) for x in CHAIN[k] if x in ([*ids(r.get('nextTalk')), *ids(r.get('nextTalk2')), *[y for o in ids(r.get('option')) for f in ('talkId', 'talkId2') for y in ids((O.get(str(o)) or {}).get(f))]])]
    return out


def feelings(k):
    """{line: {person: feeling}} as somebody would tell them who sees the story the way its author did."""
    out = {}
    for t, r in CHAIN[k].items():
        for a in craft.acts(r):
            if int(a[1]) == 3000 and int(a[0]) in MAIN and len(a) > 2:
                out.setdefault(t, {})[int(a[0])] = craft.MEANS.get(int(craft.num(a[2])), '平静')
    return out


def staging(k, n, told=False):
    """The original event without its staging, staged again by `arrange`, against what the original does. `told`: only how the speakers
    look when the feelings are given."""
    kind, lover, stage, sex = ABOUT[k]
    e, talks = E[str(k)], bare(k)
    usual = craft.data()['habits'].get(craft.season(kind, stage or '初中')) or craft.data()['habits'].get(kind) or {}
    out = craft.arrange(ids(e.get('talkId')), talks, O, BG, people=PEOPLE, main=int(craft.num(e.get('npc'))), lover=lover, stage=stage, sex=sex, feelings=feelings(k) if told else None, least=(usual.get('动作') or (0, 0))[1])
    mine, real, plain = {}, {}, {}
    alone = by_itself(k)
    for girl in (0, 1) if sex is None and (len(ids(e.get('talkId'))) > 1) else (sex or 0,):
        for source, target in ((T, real), ({**T, **{t: {**r, 'roles': craft.raw(out[int(t)]) if int(t) in out else []} for t, r in talks.items()}}, mine), ({**T, **{t: {**r, 'roles': alone.get(int(t)) or []} for t, r in talks.items()}}, plain)):
            for x in craft.walk(e, source, O, BG, girl, width=1):
                if x.text and not x.phone:
                    target.setdefault(x.t, x)
    for t in set(mine) & set(real):
        a, b = mine[t], real[t]
        if told:
            for w in a.who:
                if w in a.did['on'] and w in b.did['on'] and w in MAIN and len(craft.faces(w, stage, sex or 0) or ()) > 2:
                    x, y = (craft.same_face(w, stage, sex or 0).get(q.did['on'][w][4], 0) for q in (a, b))
                    n['feelings told: speaker'] += 1
                    n['feelings told: same face'] += x == y
                    n['feelings told: original has one'] += bool(y)
                    n['feelings told: the same one'] += bool(y) and x == y
            continue
        there, his = set(a.did['on']), set(b.did['on'])
        n['on stage: both'] += len(there & his)
        n['on stage: tool'] += len(there)
        n['on stage: original'] += len(his)
        n['lines'] += 1
        n['lines with the same people'] += there == his
        if t in plain:
            by = set(plain[t].did['on'])
            n['by itself: both'] += len(by & his)
            n['by itself: tool'] += len(by)
            n['by itself: lines'] += by == his
        for w in there & his:
            n['side'] += 1
            n['side: same'] += abs(a.did['on'][w][1] - b.did['on'][w][1]) < 250
        for w in a.who:
            if w in his and w in there and w in MAIN and len(craft.faces(w, stage, sex or 0) or ()) > 2:
                same = lambda f: craft.same_face(w, stage, sex or 0).get(f, 0)
                x, y = same(a.did['on'][w][4]), same(b.did['on'][w][4])
                n['speaker'] += 1
                n['speaker: same face'] += x == y
                n['speaker: default in the original'] += y == 0
                n['speaker: both have one'] += bool(x and y)
                n['speaker: both have the same'] += bool(x and x == y)
        faces = lambda x: {int(v[0]): int(v[2]) for v in craft.acts(x.row) if int(v[1]) == 3000 and len(v) > 2}
        near = [faces(real[q]) for q in (t, *[y.t for y in (craft.before(b), next((z for _, z in craft.ahead(b, 1)), None)) if y is not None]) if q in real]
        for w, f in faces(a).items():
            n['faces written'] += 1
            n['faces: the original changes it here'] += w in faces(b)
            n['faces: here or on the next line'] += any(w in q for q in near)
        n['faces of the original'] += sum(w in MAIN for w in faces(b))
        for source, x in (('tool', a), ('original', b)):       # how much there is to see, and where: GAPS that were once closed stay closed
            codes, side = [int(v[1]) for v in craft.acts(x.row)], 'narration' if x.narr else 'words'
            n[source, side] += 1
            n[source, side, 'a movement'] += any(c in (1001, 2001, *craft.SORTS['动作']) for c in codes)
            n[source, side, 'a face'] += 3000 in codes
            n[source, 'slides'] += sum(c in (1001, 2001) for c in codes)
            n[source, 'comes'] += sum(c in (1001, 1002) for c in codes)
            n[source, 'comes sliding'] += codes.count(1001)
        moved = lambda x: {(int(v[0]), int(v[1])) for v in craft.acts(x.row) if int(v[1]) in (3001, 3002, 3004, 3005, 3008)}
        n['movements written'] += len(moved(a))
        n['movements: the same in the original'] += len(moved(a) & moved(b))
        n['movements: the original moves this person'] += sum(w in {q for q, _ in moved(b)} for w, _ in moved(a))
        n['movements of the original'] += len(moved(b))
    return out


def lit():
    """{event: how it is brought up when not by its own trigger}."""
    out = {}
    for r in (*T.values(), *O.values()):
        for f in ('effect', 'effect2'):
            for e in craft.rows(r, f):
                if e[:2] in ([50, 100], [23, 100]) and len(e) > 2:
                    out[int(craft.num(e[2]))] = 'effect'
    return out


LIT = lit()


def reach(k, seen=()):
    """The grades in which an event can come, after the chapters it waits for."""
    try:
        own, least = craft.rounds(E[str(k)]), 0
    except (IndexError, KeyError):
        return set()
    for c in craft.conditions(E[str(k)]):
        if c[:2] == [3, 1] and len(c) == 3 and str(int(c[2])) in E and int(c[2]) not in seen and len(seen) < 12:
            least = max(least, min(reach(int(c[2]), (*seen, k)) or {0}))
    return {g for n in own if (g := craft.data()['times']['rounds'][n][4]) >= least}
CITED = {int(abs(v)) for r in (*E.values(), *T.values(), *O.values()) for f in ('condition', 'check', 'precondition') for c in craft.rows(r, f) if c[0] == 3 and abs(c[1]) == 2 for v in c[2:]}


def dates(k):
    """The rounds in which an event comes, when its own conditions say something about the time."""
    try:
        found = craft.rounds(E[str(k)])
    except (IndexError, KeyError):
        return ()
    return found if len(found) < len(craft.data()['times']['rounds']) else ()


def objections(k, row=None, talks=None, options=None):
    """What review_event would say about an original event."""
    kind, lover, stage, sex = ABOUT[k]
    e, talks, options = row or E[str(k)], talks or T, options or O
    walked = craft.walk(e, talks, options, BG, sex or 0)
    out = craft.staged(e, talks, options, BG, people=PEOPLE, sex=sex, background=craft.brings(e, kind))
    out += craft.acted(walked, kind=kind, people=PEOPLE, stage=stage, stages=craft.stages(e), sex=sex, lover=lover)
    out += craft.chosen(e, talks, options, walked, kind=kind, stage=stage, people=PEOPLE, cited=CITED)
    out += craft.shaped(e, walked, kind=kind, stage=stage) + craft.dated(walked, reach(k) if row is None else set(), dates(k) if row is None else ())
    code = int(craft.num(e.get('type')))
    if code and not (code == 4) and (craft.odds(e) > 0 or LIT.get(k)):
        out += [{'check': '时机：' + what[:14], 'line': None, 'sure': bad > 1, 'text': '', 'problem': what} for bad, what, _ in craft.timed(e, lit=LIT.get(k) or False)]
    return out


def spoiled(k, how, rng):
    """(row, talks, options) of an original event with one mistake put in, or None when it has no place for it."""
    e, talks, options = json.loads(json.dumps(E[str(k)])), {str(t): json.loads(json.dumps(r)) for t, r in CHAIN[k].items()}, O
    lines = [r for r in talks.values() if craft.words(r)]
    drop = lambda *codes: [r.update(roles=[a for a in craft.acts(r) if int(a[1]) not in codes]) for r in lines]
    if len(lines) < 25 or ABOUT[k][0] not in ('人物主线', '恋爱剧情', '表白', '学校与家庭大事'):
        return None
    if how == '没有表情':
        if ABOUT[k][0] == '学校与家庭大事' or ABOUT[k][2] not in ('初中', '高中') or sum(int(a[1]) == 3000 for r in lines for a in craft.acts(r)) < 4:
            return None
        drop(3000)
    elif how == '没有动作':
        if sum(int(a[1]) in craft.SORTS['动作'] for r in lines for a in craft.acts(r)) < 6:
            return None
        drop(*craft.SORTS['动作'])
    elif how == '每句都换表情':
        for r in lines:
            r['roles'] = [a for a in craft.acts(r) if int(a[1]) != 3000] + [[w, 3000, rng.choice((1, 6, 8))] for w in ids(r.get('roleIds')) if w in MAIN]
        if sum(bool(set(ids(r.get('roleIds'))) & set(MAIN)) for r in lines) < .6 * len(lines):
            return None
    elif how == '没有这个表情':
        some = [r for r in lines if set(ids(r.get('roleIds'))) & set(MAIN[1:]) and craft.acts(r)]
        if not some or not craft.stages(e):
            return None
        r = rng.choice(some)
        r['roles'].append([next(w for w in ids(r['roleIds']) if w in MAIN), 3000, 18])
    elif how in ('数值大十倍', '数值大五倍'):
        some = [(r, x) for r in lines for x in craft.rows(r, 'effect') if craft.gain(x) and not craft.turning(*craft.gain(x)[:2]) and int(x[0]) in (1, 20)]
        if not some:
            return None
        r, x = rng.choice(some)
        x[3] *= 10 if '十' in how else 5
    elif how == '说话人没有登场':
        some = [r for r in lines if ids(r.get('roleIds'))[:1] not in ([-1], []) and any(int(a[1]) in craft.ENTER and a[0] == r['roleIds'][0] for a in craft.acts(r)) and any(a[0] != r['roleIds'][0] for a in craft.acts(r))]
        if not some:
            return None
        r = rng.choice(some)
        r['roles'] = [a for a in craft.acts(r) if a[0] != r['roleIds'][0]]
    elif how == '选项没有区别':
        some = [r for r in lines if len([o for o in ids(r.get('option')) if o not in craft.CLOSING and o not in CITED]) > 1]
        if not some:
            return None
        own = ids(rng.choice(some)['option'])
        options = {**O, **{str(o): {**O[str(o)], **{f: O[str(own[0])].get(f) for f in ('talkId', 'talkId2', 'effect', 'effect2', 'check', 'miniGame', 'nextEvtId')}} for o in own if str(o) in O}}
    elif how == '学校章漏写非寒暑假':
        if E[str(k)].get('mapId') not in (2, 3) or [2, 8, -1] not in craft.conditions(e) or craft.rounds(e)[-1:] < [30]:
            return None
        e['condition'] = [c for c in craft.conditions(e) if c != [2, 8, -1]]
    elif how == '好感线低于前一章':
        before = next((craft.data()['times']['events'].get(int(c[2])) for c in craft.conditions(e) if c[:2] == [3, 1] and len(c) == 3), None)
        mine = next((c for c in craft.conditions(e) if c[:2] == [7, 1] and c[2] == e.get('npc')), None)
        if not before or not mine or e.get('type') != 2 or before[1] != e.get('npc') or before[5] < 20:
            return None
        mine[3] = before[5] - 10
    return e, talks, options


MISTAKES = ('没有表情', '没有动作', '每句都换表情', '没有这个表情', '数值大十倍', '数值大五倍', '说话人没有登场', '选项没有区别', '学校章漏写非寒暑假', '好感线低于前一章')
MEANT = {'没有表情': '表情太少', '没有动作': '动作太少', '每句都换表情': ('表情太多', '表情重复'), '数值大十倍': '数值过大', '数值大五倍': '数值过大', '说话人没有登场': '说话人未登场', '学校章漏写非寒暑假': '时机：地点在学校', '好感线低于前一章': '时机：好感线'}


def check(said, starts, walked):
    """Five times the weights, the limits and the usual amounts are made without a fifth of the stories and judged on that fifth."""
    part, faces, sure, n, said_so, events, felt, found = folds(), Counter(), defaultdict(lambda: [0, 0]), Counter(), defaultdict(set), 0, Counter(), Counter()
    planted, rng = Counter(), random.Random(7)
    bring = {w: PEOPLE[w] for w in MAIN}
    text = {}
    for r in said:
        text[r['k'], r['t']] = r['line']
    for f in range(5):
        use(gather(said, [k for k in walked if part[k] != f], starts, walked))
        for r in said:
            if part[r['k']] == f and r['set'] and r['kind'] != 'other':
                known = craft.data()['faces']['people'][r['key']]
                got = _guess(r)
                if got:
                    faces[r['kind']] += 1
                    faces[r['kind'], 1] += got[0][0] == r['set']
                    faces[r['kind'], 3] += r['set'] in [q for q, _ in got]
                    b = sure[min(9, int(got[0][1] * 10))]
                    b[0] += 1
                    b[1] += got[0][0] == r['set']
                if r['kind'] == 'self' and r['stage']:     # the direction of the line names one feeling: what the table makes of it
                    told = {c for d in craft.directions(r['line']['x']) for c in craft.found(d)} - {'平静', '坏笑'}
                    if len(told) == 1:
                        felt['told'] += 1
                        felt['same'] += known['feelings'][told.pop()] == r['set']
        mine = [k for k in walked if part[k] == f]
        for k in mine:
            events += 1
            for o in objections(k):
                said_so[o['check'], o['sure']].add(k)
            if ABOUT[k][0] in ('人物主线', '人物支线', '恋爱剧情', '表白', '学校与家庭大事', '新闻', '路人', '节日') and len(CHAIN[k]) >= 15:
                staging(k, n)
                staging(k, n, True)
        for how in MISTAKES:
            some = [k for k in mine if (s := spoiled(k, how, random.Random(k)))]
            rng.shuffle(some)
            for k in some[:30]:
                was, now = [{(o['check'], o['line']) for o in found_ if o['sure']} for found_ in (objections(k), objections(k, *spoiled(k, how, random.Random(k))))]
                planted[how] += 1
                planted[how, 'found'] += any(c.startswith(MEANT.get(how, how)) for c, _ in now - was)
        print('fold', f, flush=True)
    r = lambda a, b: f'{a}/{b} = {a / b:.1%}' if b else '-'
    print('\nWhich face, from the words alone (a face is changed, the story was left out):', *[f"{name}: first {r(sum(faces[k, 1] for k in ks), sum(faces[k] for k in ks))}, among three {r(sum(faces[k, 3] for k in ks), sum(faces[k] for k in ks))}" for name, ks in (('all', ('self', 'narr')), ('own words', ('self',)), ('narration', ('narr',)))], sep='\n  ')
    print('  how sure → right:', {f'{k / 10:.1f}': f'{b / a:.0%} of {a}' for k, (a, b) in sorted(sure.items())})
    print('Which face, when the feeling is told:', r(felt['same'], felt['told']))
    print('Staging of events without any:')
    for a, b in (('on stage: both', 'on stage: tool'), ('on stage: both', 'on stage: original'), ('lines with the same people', 'lines'), ('by itself: both', 'by itself: tool'), ('by itself: both', 'on stage: original'), ('by itself: lines', 'lines'), ('side: same', 'side'), ('speaker: same face', 'speaker'), ('speaker: default in the original', 'speaker'), ('speaker: both have the same', 'speaker: both have one'),
                 ('faces written', 'faces of the original'), ('faces: the original changes it here', 'faces written'), ('faces: here or on the next line', 'faces written'), ('feelings told: same face', 'feelings told: speaker'), ('feelings told: the same one', 'feelings told: original has one'), ('movements written', 'movements of the original'), ('movements: the same in the original', 'movements written'), ('movements: the original moves this person', 'movements written')):
        print(f'  {a} / {b}:', r(n[a], n[b]))
    for source in ('tool', 'original'):
        print(f'  {source}: slides per 100 lines {100 * n[source, "slides"] / max(1, n["lines"]):.1f}, of those who come', r(n[source, 'comes sliding'], n[source, 'comes']), *[f"| {side}: {what} {r(n[source, side, what], n[source, side])}" for side in ('narration', 'words') for what in ('a movement', 'a face')])
    firm, every = set().union(*[v for (c, s), v in said_so.items() if s]), set().union(*said_so.values())
    print(f'Original events left out that the review objects to: {r(len(firm), events)} with a problem, {r(len(every), events)} with a problem or a hint')
    for (c, s), v in sorted(said_so.items(), key=lambda x: -len(x[1])):
        print(f"  {'' if s else '(hint) '}{c}: {len(v)} {sorted(v)[:6]}")
    print('What is given in which moment:', {m: dict(c.most_common(4)) for m, c in moments().items()})
    print('Mistakes put into original events:', {h: r(planted[h, 'found'], planted[h]) for h in MISTAKES if planted[h]})


def _guess(r):
    """The three likeliest faces for a row, by the weights in use."""
    d = craft.data()
    part, can = d['model']['which'], {p['number'] for p in d['faces']['people'][r['key']]['pictures']}
    score = {c: sum(a * part['weights'][i][n] for i, a in craft.amounts(r['signs'], part['index'])) for n, c in enumerate(part['classes']) if c in can and c not in (0, r['now'])}
    if not score:
        return None
    most = max(score.values())
    p = {c: math.exp(v - most) for c, v in score.items()}
    return [(c, p[c] / sum(p.values())) for c in sorted(p, key=lambda c: -p[c])[:3]]


if __name__ == '__main__':
    began = time.time()
    if not TARGET.exists():                            # the module reads its own numbers while they are being made
        TARGET.write_text(json.dumps({'model': {}, 'times': {k: {} for k in ('rounds', 'triggers', 'codes', 'places', 'persons', 'seasonTypes', 'seasonOrder', 'events', 'festivals')}, 'faces': {'people': {}, 'names': {}}, 'verbs': {}, 'stirs': {}}), 'utf-8')
    data = craft.data()
    data['faces'] = {'people': given['faces'], 'names': data['faces']['names']}
    said, starts = acting(), beginnings()
    walked = {k: nodes(k) for k in CHAIN if ids(E[str(k)].get('talkId'))}
    print(len(CHAIN), 'events', len(said), 'rows', round(time.time() - began), 's', flush=True)
    if '--check' in sys.argv:
        check(said, starts, walked)
        sys.exit()
    found = gather(said, walked, starts, walked)
    TARGET.write_text(json.dumps(found, ensure_ascii=False, separators=(',', ':')) + '\n', 'utf-8')
    print(TARGET.name, TARGET.stat().st_size, {k: len(json.dumps(v, ensure_ascii=False)) for k, v in found.items()}, round(time.time() - began), 's')
