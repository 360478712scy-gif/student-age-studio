"""What a player sees, as pictures, for an AI that stages a story and otherwise only reads “罗晓：左（高兴）”.

  frames    the lines of an event on which the picture changes, each with everything on the stage once the movements have come to rest
  measure   what needs no eyes: who covers whom, who stands half outside, more people on a side than fit, a speaker nobody sees
  motion    film strips: a line with movements at several moments, with the seconds and the way everybody has come
  rhythm    in words, ten lines at a time: where somebody comes, goes, moves or changes the face, and for how long nothing does
  sheets    pictures at rest and strips in the order of the story, on up to three contact sheets, as bytes

Who stands where comes from craft.Stage and the way through a story from studio_stage.play; how long a movement takes, and along which curve, is what scene.js
and scene-motion.js have from the game's NewTalkView. Nothing here is written to the disk, and no lock of the editor is held while something is drawn.
"""
from __future__ import annotations

import io
import json
import re
import threading
import time
from functools import lru_cache
from pathlib import Path

import asset_labels
import craft
import mod_advice
import portraits
import studio_craft
import studio_plot
import studio_stage
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
from craft import ENTER, LEAVE, num
from storage_paths import game_cache
from studio_agent import acts, ids

WIDE, HIGH = 2560, 1440
WAITS = {1001: 2, 1002: 2, 1003: 2, 2001: 1, 2002: 0, 3001: 1, 3002: 1, 3003: 1, 3004: 1, 3005: 0, 3007: 0, 3008: 1, 3009: 1}  # which number of a movement says how long it waits
BARE = 3000, 3004, 3006, 3008, 3009, 3014  # movements that are nothing without a number
EASE = {'linear': lambda p: p, 'out': lambda p: p * (2 - p), 'back': lambda p: 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2}
AWAY, DIM = -10000, .3  # where the game keeps somebody who is yet to come in; how light it shows whoever only listens


# ── how the movements of a line go on in time ──
def _jumped(count, power, p):
    """DOJumpAnchorPos with the negative height the game gives it: down and up again, `count` times."""
    k = EASE['out'](p) * count * 2
    i = min(count * 2 - 1, int(k))
    q = min(1, k - i)
    return -10 * power * EASE['out'](1 - q if i % 2 else q)


def _shaken(long, t):
    """DOShakeAnchorPos: to and fro ten times a second, each time less far. The game draws lots for the direction, here it is always to the side."""
    n = max(2, min(600, int(10 * long)))
    was, begun = 0, 0
    for i in range(n):
        dur, to = long * (i + 1) * 2 / (n * (n + 1)), 0 if i == n - 1 else (100 - 100 / n * i) * (-1) ** (i + 1)
        if t < begun + dur:
            return was + (to - was) * (t - begun) / dur
        was, begun = to, begun + dur
    return 0


def along(way, times):
    """Where somebody is at these moments of a line and how he looks there. As in scene-motion.js: what begins together is worked out in the order it was written,
    a movement notes where it starts from when it starts, and of two that change the same thing the later one has its way."""
    now, last, out = dict(way['start']), -1, {}
    steps = [{**s, 'end': s['at'] + s['dur'], 'from': None} for s in sorted(way['steps'], key=lambda s: s['at'])]
    for t in sorted({*times, *(t for s in steps for t in (s['at'], s['end']))}):
        for s in steps:
            if s['at'] > t or s['end'] <= last:
                continue
            p = 1 if t >= s['end'] else (t - s['at']) / s['dur']
            if 'set' in s:
                now.update(s['set'])
            elif 'jump' in s:
                now['oy'] = 0 if p == 1 else _jumped(*s['jump'], p)
            elif 'shake' in s:
                now.update(ox=0 if p == 1 else _shaken(s['dur'], t - s['at']), oy=0)
            else:
                s['from'] = s['from'] or {k: now[k] for k in s['to']}
                e = EASE[s.get('ease', 'out')](p)
                now.update({k: v if p == 1 else s['from'][k] + (v - s['from'][k]) * e for k, v in s['to'].items()})
        last, out[t] = t, dict(now)
    return [out[t] for t in times]


class _Look:
    """What craft.Role does not know of somebody on the stage. x, y, z, sx, sy and alpha are as he stands when a line begins, goal and depth where he is to be."""

    def __init__(self):
        self.x, self.y, self.z, self.sx, self.sy, self.alpha, self.goal, self.depth, self.scale = AWAY, 0, None, 1, 1, 0, (0, 0), 0, 1
        self.show, self.pace, self.rest, self.bubble, self.new, self.shadow, self.dyed, self.call = 1, 0, 0, None, True, False, False, 0  # dyed: made a shadow, or no shadow, before he came in
        self.light, self.tone, self.turns = 0, None, []  # 1 or -1 when he is to be lit or to darken; how light he is; [(when, how light)] of a still picture, which changes slowly

    @property
    def lit(self):
        return self.tone == (0 if self.shadow else 1)


class Stage(craft.Stage):
    """The stage of craft.py, and what a picture needs besides the places: size, clothes, who stands in front, and for the line that is being played
    `ways`, {person: {'start', 'steps', 'long'}}, the way everybody takes with its times."""

    def __init__(self, bgs, moves=lambda who: False, people=None):
        self.people = people  # everybody there is: the game passes over a number that nobody has
        self.looks, self.ways, self.order, self.ranks, self.dressed, self.moves = {}, {}, [], [], {}, moves
        self.callers, self.cells, self.gone, self.left = [], [], [], []  # cells: the order in which the game goes through its people. Who comes in takes the cell that has become free last
        super().__init__(bgs)

    def dress(self):
        if not self.cloth and self.bg in self.bgs:
            self.cloth = tuple(craft.ints(self.bgs[self.bg].get('cloth'))) or (0,)

    def make(self, who):
        if who not in self.roles:
            super().make(who)
            self.looks[who] = _Look()
            self.cloth = self.cloth or (0,)
            if who not in self.dressed:  # father and mother wear what the present background says, everybody else what the first one did
                own = craft.ints((self.bgs.get(self.bg) or {}).get('cloth'))
                self.dressed[who] = (own + [0, 0, 0])[2 if who == 5 else 1] if who in (1, 5) and self.bg in self.bgs else self.cloth[0]
            free = self.gone.pop() if self.gone else len(self.cells)
            self.cells[free:free + 1] = [who]
            self.order.append(who)
        return self.roles[who]

    def effect(self, row, did, todo):
        says, lights, dyed = [w for w in craft.ints(row.get('roleIds')) if w >= 0], craft.ints(row.get('highlights')), {a[0] for a in acts(row) if a[1] in (3012, 3013)}
        for who in [w for w in self.cells if w is not None]:
            look = self.looks[who]
            look.shadow, look.dyed, new = self.roles[who].shadow, look.dyed or look.new and who in dyed, look.z is None
            self._shown(who, DIM if who not in says else 0 if look.shadow else 1)
            look.light, look.turns = 1 if who in says or who in lights else look.light or (-1 if not new and look.lit else 0), []
        todo += [(w, 0, [], False) for w in self.cells if w is not None and all(t[0] != w for t in todo)]  # nothing is written about them: they only fade in, or go to where they should have been
        code, *more = craft.ints(row.get('screenEffect')) or [0]
        if code == 4008 and self.phone:
            self.phone, self.callers = (self.phone[0], self.callers, self.phone[2]), []
            self.side = 2 if set(says) & set(self.phone[1]) else self.side
        if code == 4007 and craft.ints(row.get('roleIds')):
            did['screen'] = [code, *more]
            self._rings(says, lights, more, todo)
        else:
            super().effect(row, did, todo)
        if self.phone:  # whoever is not on the telephone is out of sight until it is over, and nothing that is written about him is carried out
            todo[:] = [t for t in todo if self.roles[t[0]].call]
        if code == 4012:  # a flash opens the eyes again
            self.eyes = 0

    def _rings(self, says, lights, more, todo):
        """A call begins. When the one who answers is not on the stage the game stops here with an error; the window goes on, and so does this."""
        key = (lights or [0])[0]
        r = self.roles.get(key)
        self.room = side = r and ({1: 2, 2: 1}.get(r.aim) or {1: 2, 2: 1}.get(r.axis)) or 2  # the side on which the other room is shown as long as they talk
        for who in {*says, *lights} & set(self.roles):
            self.roles[who].call = 1
        self.phone, self.callers = ((more or [0])[0] or 100, more[1:], key), self.callers + more[1:]
        for who in [w for w in more[1:] if self.people is None or str(w) in self.people]:
            q = self.make(who)
            q.call, q.axis, q.aim = 2, -1, side
            todo.append((who, 1001, [], True))

    def _shown(self, who, tone):
        if self.looks[who].z is None:
            self.looks[who].z, self.looks[who].tone = -10 * sum(look.z is not None for k, look in self.looks.items() if k in self.roles), tone

    def do(self, who, code, p):
        r = self.roles[who]
        was = r.axis, r.layer
        if code:
            super().do(who, code, p)
        self._act(who, code, p, *was)

    def step(self, row):
        known, says = lambda w: num(w) >= 0 and (self.people is None or str(int(num(w))) in self.people), craft.ints(row.get('roleIds'))
        row = {**row, 'roleIds': [w for w in says if known(w)] or says and [-1], 'screenEffect': [v for v in row.get('screenEffect') or [] if type(v) in (int, float)],
               'roles': [[num(a[0]), num(a[1]), *(a[2:] or [0] * (a[1] in BARE))] for a in craft.acts(row) if a[1] == 5001 or known(a[0])]}
        self.ways, self.ranks = {}, []
        for who in [w for w in dict.fromkeys(self.left + self.cells) if w in self.cells and w is not None and w not in self.roles]:
            self.gone.append(self.cells.index(who))
            self.cells[self.gone[-1]] = None
        if self.cuts(row) in ('new', 'same', 'first'):
            self.cells, self.gone, self.order = [], [], []
        for look in self.looks.values():
            look.bubble = None
        did = super().step(row)
        self.left = [who for who, *_ in did['leave']]
        if did['empty']:
            return did
        self.looks = {k: v for k, v in self.looks.items() if k in did['on']}
        for who, way in self.ways.items():
            look = self.looks[who]
            goes = [s for s in way['steps'] if 'x' in s.get('to', ())]
            if look.rest > 0 and goes:
                way['steps'].append({'at': min(s['at'] for s in goes), 'dur': look.rest, 'shake': True, 'code': 3002, 'after': True})
                look.rest = 0
            way['long'] = max((s['at'] + s['dur'] for s in way['steps']), default=0)
            end = along(way, [way['long']])[0]
            look.x, look.y, look.sx, look.sy, look.alpha = (end[k] for k in ('x', 'y', 'sx', 'sy', 'alpha'))
            look.z, look.tone = max(reversed(goes), key=lambda s: s['at'] + s['dur'])['z'] if goes else 0 if way['new'] else look.z, max(look.turns)[1] if look.turns else look.tone
            if who in self.roles and look.sx:
                self.roles[who].face = 1 if look.sx > 0 else -1
        for at, (_, who) in enumerate(sorted(self.ranks, key=lambda k: -k[0])):
            self.order = [k for k in self.order if k != who]
            self.order.insert(min(at, len(self.order)), who)
        self.order = [k for k in self.order if k in did['on']]
        return did

    def _act(self, who, code, p, axis, layer):
        """One movement as PlayRoleEffect puts it into the timeline of the line."""
        r, look, give = self.roles[who], self.looks[who], lambda n, d=0: num(p[n]) if len(p) > n else d
        self._shown(who, DIM)
        far, high, black = give(0) * (code == 3004), give(0) * (code == 3008), code in (3012, 3013) or look.new and look.dyed
        way = self.ways.setdefault(who, {'start': {'x': look.x, 'y': look.y, 'sx': look.sx, 'sy': look.sy, 'alpha': look.alpha, 'ox': 0, 'oy': 0, 'bub': 0}, 'steps': [], 'new': look.new})
        at = max(0, give(WAITS[code])) if code in WAITS else 0
        add = lambda dur, **what: way['steps'].append({'at': at, 'dur': dur, 'code': code, **what})
        edge = lambda left: (-1 if left else 1) * (WIDE / 2 + 500 * look.sx)
        if (r.axis, r.layer) != (axis, layer):  # another place: he gives back the old one, has his natural size there, and stands in front of those who are near
            look.scale, look.depth = 2 if r.layer == -1 else 1, look.z
            if code == 2001 and r.aim != 3:
                look.goal = edge((axis if r.aim == -1 else r.aim) == 1), -850 if r.layer == -1 else 0
            elif code != 2002:
                look.goal = r.x - far, r.y - high
                for k, other in self.looks.items():
                    if k != who and k in self.roles and abs(other.goal[0] - look.goal[0]) <= 500 and other.depth <= look.depth:
                        look.depth = other.depth - 10
        if code == 2002:
            look.goal, look.depth = (look.x, look.y), look.z
        if look.new:
            side, placed = (int(give(3)) or r.aim) if code == 1001 else 3, (r.axis, r.layer) != (axis, layer)
            add(0, set={'x': 0, 'y': 0} if not placed else {'x': edge(side == 1), 'y': 0} if side in (1, 2) else {'x': look.goal[0], 'y': look.goal[1] - HIGH * (code == 1003)})
            look.new = False
            if r.face < 0 and code != 3005:  # he had turned round before anybody saw him
                add(0, to={'sx': -1})
        look.goal = look.goal[0] + far, look.goal[1] + high
        look.show = 1 if code in ENTER else 0 if code in LEAVE else look.show
        look.pace, look.rest = give(3, look.pace) if code == 3004 else look.pace, give({1001: 4, 3004: 2, 3008: 2}.get(code, 9), look.rest)
        if abs(look.goal[0] - look.x) > .01 or abs(look.goal[1] - look.y) > .01 or look.depth != look.z:
            add(look.pace if look.pace > 0 else .4, to={'x': look.goal[0], 'y': look.goal[1]}, z=look.depth)
            look.pace = 0
        if code in (3005, 3007):
            add(.05 if code == 3005 else 0, to={'sx': -(1 if look.sx > 0 else -1) * look.sy})
        if code == 3003:  # whatever the number says, the game knows only this size and none at all
            look.scale *= 0 if p and not num(p[0], 1) else 1.1
        if abs(look.sy - look.scale) > 1e-6:
            add(.4, to={'sx': look.scale, 'sy': look.scale})
        if look.show != look.alpha:
            add(.15, to={'alpha': look.show}, ease='linear')
        if code == 3001:
            add(.4, jump=(max(1, int(give(0, 1))), max(1, give(2, 1))))
        if code == 3002 and give(0, .4) > 0:
            add(give(0, .4), shake=True)
        look.shadow, look.call = r.shadow, r.call
        look.light = 1 if code in (3001, 3002, 3003, 3004, 3005, 3008) else look.light
        if look.light < 0 and look.lit or look.light > 0 and not look.lit or black:
            if r.shadow:
                look.tone = 0
            elif look.light:  # a still picture is what it was at this moment, and the game goes by that when it decides who is in front
                look.tone = 1 if (look.light > 0) == self.moves(who) else DIM
                look.turns += [] if self.moves(who) else [(at, 1 if look.light > 0 else DIM)]
        look.light = 0
        look.bubble = int(give(0)) if code == 3009 else look.bubble
        if look.bubble is not None:
            add(.5, to={'bub': 1}, ease='back')
        self.ranks.insert(len(self.ranks) if look.lit else next((n for n, k in enumerate(self.ranks) if k[0] == r.layer), len(self.ranks)), (r.layer, who))


# ── the lines on which the picture changes ──
NEAR = 60          # canvas units nobody would notice
CALLED = {3001: '跳跃', 3002: '摇晃', 3003: '调整大小', 3004: '移动', 3005: '转身', 3006: '换装', 3007: '转身', 3008: '竖直移动', 3012: '黑影', 3013: '取消黑影', 3014: '发型'}
SCREENS = {4001: '屏幕抖动', 4002: '背景模糊', 4003: '清除背景效果', 4004: '展示物品', 4006: '一段时间后……', 4007: '开始通话', 4008: '挂断电话', 4009: '旧照片色调', 4010: '背景反色',
           4012: '闪白', 4013: '彩纸飘落', 4014: '留言', 4015: '插画', 4016: '漫画', 4017: '收起插画', 4018: '展示图片', 4019: '小图插画'}
WEIGHT = {'背景': 9, '登场': 5, '退场': 5, '移动': 4, '竖直移动': 4, '摇晃': 2, '转身': 2, '调整大小': 3, '换装': 3, '黑影': 3, '取消黑影': 3, '表情': 2, '跳跃': 1.5, '气泡': 1.5,
          '发型': 1, '纸条': 2}  # how much there is to see; what the whole screen does counts 7


class Frames(list):
    """The frames of one way through an event. `lines`: [(line, speaker, words)] of all that is said there, whether the picture changes or not; `rows`: these lines as the
    game keeps them; `way`: [(line, the option that is taken)]."""

    def __init__(self, author, doc, event, cast, way):
        super().__init__()
        self.author, self.doc, self.event, self.cast, self.way, self.lines, self.rows = author, doc, event, cast, way, [], []

    def says(self, first, last):
        """Everybody who speaks from this line on to that one, counted from 1."""
        return {w for row in self.rows[first - 1:last] for w in ids(row.get('roleIds')) if str(w) in self.doc['persons']}


def _grade(author, doc, event):
    """0 for the primary school and 1 for what comes after it: what the author has chosen for the preview, else by the first round in which the event can come, like the window."""
    chosen = (doc.get('eventGrades') or {}).get(str(event))
    return chosen if chosen in (0, 1) else int(_begins(author, doc, event, studio_plot.homes(doc), {}) >= SENIOR)


SENIOR = 27  # the first round of 初一


def _begins(author, doc, event, homes, known):
    """The first round in which an event can come, by its own conditions and by everything it waits for: firstRound of app.js. That knows only the events of the mod. Here those of the
    original it builds on count as well, and that some people are not met before 初一."""
    if event in known or len(known) > 200:
        return known.get(event, 1)
    known[event], native = 1, author.store.catalog_rows('EvtCfg')
    row, (line, option) = doc['events'].get(str(event)) or native.get(str(event)) or {}, homes
    try:
        at = min(craft.rounds(row), default=1)
    except (IndexError, KeyError, TypeError, ValueError):  # a condition that makes no sense
        at = 1
    met = (craft.data()['times']['persons'].get(int(num(row.get('npc')))) or {}).get('fromRound', 0)
    at = max(at, SENIOR) if met >= SENIOR or int(num(row.get('type'))) in (11, 21, 22, 42, 500, 520, 521, 522, 523) else at
    for kind, happened, some in filter(None, map(studio_plot.asked, row.get('condition') or [])):
        some = [v if kind == 1 else option(v) if kind == 2 else line(v) for v in some] if happened else []
        at = max(at, min((_begins(author, doc, e, homes, known) for e in some if str(e) in doc['events'] or str(e) in native), default=1))
    known[event] = at
    return at


class _There:
    """studio_stage.play reads the mod by itself. The story is at hand already, and may be newer than the one on the disk."""

    def __init__(self, author, pid, doc):
        self._author, self._story = author, ({'id': pid}, doc)

    def __getattr__(self, name):
        return getattr(self._author, name)

    def _load(self, mod, damaged=False):
        return self._story


def frames(author, project_id, doc, event, picks=None, gender=None, grade=None):
    """Every line on one way through an event on which the picture changes, once its movements have come to rest. picks and gender as in play_event.

    A frame is {'n': how many lines have been said up to it, 'line', 'speaker', 'text', 'background' and 'place', its name, 'dark': 0 to 1, 'blur', 'tone', 'cg': (kind, number,
    page), 'call': {'background', 'who', 'side'}, 'was': how dark it was before and which call there was, 'item': what the line holds up, 'people', 'gone': whoever leaves on this line,
    'changes', 'cast': where the pictures come from}.
    One of the people, from the back to the front: {'who', 'name', 'x' and 'y': canvas units from the middle of the lower edge, 'scale', 'looks': 左 or 右, 'face' and 'look', its
    name, 'outfit', 'shadow', 'lit', 'bubble', 'picture'}. A change: {'what', 'who', 'name', 'how': in words, 'at' and 'long': seconds, 'slow': when it has come about over several lines}."""
    event = author._event_id(doc, event)
    doc = doc if str(event) in doc['events'] else author._native(doc, event)
    row = doc['events'][str(event)]
    bound = next((c[2] for c in row.get('condition') or [] if isinstance(c, list) and c[:2] == [1, 99] and len(c) > 2), 0)
    gender = gender or (None if bound else {2: '女'}.get(doc.get('protagonistGender')))
    played = studio_stage.play(_There(author, project_id, doc), project_id, event, picks, gender)
    cast = Cast(author.store, project_id, doc, _grade(author, doc, event) if grade is None else grade, played['protagonist'] == '女', str(row.get('title') or ''))
    return walk(Frames(author, doc, event, cast, [(entry['id'], entry.get('choose')) for entry in played['lines']]))


def walk(out, instead=None, last=None):
    """Plays the lines of a way one after the other. To try something out: `instead`, {line: a row to be played in the place of the one in the story}, and `last`, how many lines are enough."""
    author, doc, cast = out.author, out.doc, out.cast
    stage, scene, split = Stage(studio_craft._backgrounds(doc), cast.moves, doc['persons']), studio_stage.Scene(), False
    called = lambda w: '旁白' if w < 0 else '主角' if w == 0 else author._person_name(doc, w)
    for line, choose in out.way[:last]:
        talk = (instead or {}).get(line) or doc['talks'][str(line)]
        scene.step(doc, talk)
        did, says = stage.step(talk), ids(talk.get('roleIds')) or [-1]
        code = int(did.get('screen', [0])[0])
        split = bool(stage.phone) and (code == 4007 or split and did['cut'] in (None, 'same', 'hold'))
        out.lines.append((line, talk.get('roleName') or '、'.join(map(called, says)), craft.words(talk)))
        out.rows.append(talk)
        there = [w for w in did['on'] if w in stage.ways]  # whoever is not on the telephone while somebody is does nothing and is out of sight
        changes = _changes(author, doc, stage, did, talk, called, there)
        if not changes and out and not (changes := _slipped(stage, there, out[-1])):
            continue
        figures, (_, speaker, text) = [], out.lines[-1]
        for who in _depth(stage, cast, there):
            look, face, outfit = stage.looks[who], did['on'][who][4], (scene.people.get(who) or {}).get('outfit')
            outfit = stage.dressed.get(who, 0) if outfit is None else outfit
            figures.append({'who': who, 'name': called(who), 'x': round(look.x, 1), 'y': round(look.y, 1), 'scale': round(abs(look.sy), 3), 'looks': '左' if look.sx >= 0 else '右',
                            'face': face, 'look': _face(author, doc, who, face), 'outfit': outfit, 'shadow': look.tone == 0, 'lit': look.lit, 'bubble': look.bubble,
                            'front': len(figures), 'way': stage.ways[who], 'picture': cast.picture(who, outfit, face)})
        call = stage.phone and {'background': stage.phone[0], 'who': stage.phone[1], 'split': split, 'side': craft.SIDE[stage.room]}
        out.append({'cast': cast, 'n': len(out.lines), 'line': line, 'speaker': speaker, 'says': [w for w in says if w >= 0], 'text': text, **({'choose': choose} if choose else {}),
                    'background': stage.bg, 'place': _place(doc, stage.bg) if stage.bg else '', 'dark': max(0, min(1, stage.eyes)), 'blur': stage.blur, 'tone': {4009: '旧照片', 4010: '反色'}.get(stage.tone),
                    'cg': stage.cg, 'call': call, 'was': (out[-1]['dark'], out[-1]['call']) if out else (0, None), 'item': did['screen'][:3] if code in (4004, 4014, 4018) else None, 'changes': changes,
                    'people': [f for f in figures if f['who'] in did['after']], 'gone': [f for f in figures if f['who'] not in did['after']]})
    return out


def _place(doc, number):
    return asset_labels.asset_name((doc.get('backgrounds') or {}).get(str(number)) or {}, 'background') or f'背景 {number}'


def _face(author, doc, who, face):
    return author._faces(doc, who)[0].get(face) or f'表情 {face}' if face else '默认'


def _depth(stage, cast, there):
    """Everybody from the back to the front. Figures that move by themselves are always in front of the still ones, and among them whoever has come later or stands nearer."""
    return [w for w in stage.order if w in there and not cast.moves(w)] + sorted((w for w in sorted(there) if cast.moves(w)), key=lambda w: -stage.looks[w].z)


def _strides(far, high):
    """A way across the stage in words, or up and down."""
    return {'what': '移动', 'how': f'向{"左" if far < 0 else "右"}移动 {abs(far):g}'} if abs(far) > NEAR else {'what': '竖直移动', 'how': '坐下或蹲下' if high < 0 else '起身或抬高'}


def _slipped(stage, there, last):
    """What has come about since the last picture without a movement anybody would notice: small steps add up, and somebody comes out of the dark because he speaks."""
    out = []
    for f in [f for f in last['people'] if f['who'] in there]:
        look, one = stage.looks[f['who']], {'who': f['who'], 'name': f['name'], 'at': 0, 'long': 0, 'slow': True}
        far, high = look.x - f['x'], look.y - f['y']
        out += [{**one, 'far': round(abs(far)), **_strides(round(far), high)}] if max(abs(far), abs(high)) > NEAR else []
        out += [{**one, 'what': CALLED[code], 'how': CALLED[code]} for code in [3013 if f['shadow'] else 3012] if f['shadow'] != (look.tone == 0)]
    return out


def _changes(author, doc, stage, did, talk, called, there):
    """What there is to be seen on a line, in the order in which it begins."""
    out = []
    fresh = [w for w in there if w not in did['before'] or w in did['cleared']]
    if did['cut']:
        out.append({'what': '背景', 'at': 0, 'long': 0, 'how': '黑屏后回到原处' if did['cut'] == 'same' else '黑屏，人物留在场上' if did['cut'] == 'hold' else _place(doc, stage.bg)})
    if did.get('screen'):
        code, *more = did['screen']
        shut = more[0] if more else 0
        how = SCREENS.get(code) if code != 4011 else '睁眼' if not shut else '闭眼' if shut >= 1 else f'闭眼 {shut:g}'
        if how and not (code == 4005 or code == 4007 and not stage.phone):
            out.append({'what': '画面', 'at': 0, 'long': 0, 'how': how + (f'：{(doc.get("cgs", {}).get(str(int(more[0]))) or {}).get("name") or int(more[0])}' if code in (4015, 4016, 4019) and more else '')})
    if 'paper' in did:
        out.append({'what': '纸条', 'at': 0, 'long': 0, 'how': '展开纸条'})
    for who in there:
        way, some, came, here = stage.ways[who], {}, None, stage.ways[who]['start']
        for step in way['steps']:  # a movement is one thing, however many steps the game makes of it
            some.setdefault((step['code'], step['at']), []).append(step)
        was = did['poses'].get(who, (0, 0))[0] if who not in fresh else 0
        for (code, at), steps in some.items():
            start, goal = (next((s[k] for s in steps if 'x' in s.get(k, ())), None) for k in ('set', 'to'))
            here = start or here
            far, high = (goal[k] - here[k] if goal else 0 for k in 'xy')
            still = max(abs(far), abs(high)) <= (200 if code in LEAVE else NEAR) or code in LEAVE and far * goal['x'] < 0  # who looks to the right goes only to 780 when he slides out: whoever stands there already, or beyond, fades where he is
            one = {'who': who, 'name': called(who), 'at': at, 'far': round(abs(far)), 'long': max((s['dur'] for s in steps if not (still and 'x' in s.get('to', ()))), default=0)}
            if start:
                came = at
                out.append({**one, 'what': '登场', 'how': '从下方登场' if high > 1 else f'从{"左" if far > 0 else "右"}侧滑入' if not still else '渐显'})
            elif code in LEAVE:
                out.append({**one, 'what': '退场', 'how': f'向{"左" if far < 0 else "右"}侧滑出' if not still else '渐隐'})
            elif code in ENTER and not still:
                out.append({**one, 'what': '移动', 'how': f'走到{ {1: "左侧", 2: "右侧", 3: "中间"}.get(did["on"][who][0], "台上")}'})
            elif not still and (came is None or at > came + .4):  # what is moved while it comes in only finds its place. Without a word somebody goes back to where he should have been
                out.append({**one, **_strides(far, high)})
            if code == 3001:
                times = next(s['jump'][0] for s in steps if 'jump' in s)
                out.append({**one, 'what': CALLED[code], 'how': f'{CALLED[code]} {times} 次', 'times': times})
            elif code in (3002, 3003, 3005) or code == 3007 and came is None:
                out.append({**one, 'what': CALLED[code], 'how': CALLED[code]})
            here = goal or here
        out += [{'who': who, 'name': called(who), 'what': CALLED[a[1]], 'at': 0, 'long': 0, 'how': CALLED[a[1]]} for a in acts(talk) if a[0] == who and a[1] in (3006, 3012, 3013, 3014) and who not in fresh]
        face = did['on'][who][4]
        if face != was:
            out.append({'who': who, 'name': called(who), 'what': '表情', 'at': 0, 'long': 0, 'how': f'表情 {_face(author, doc, who, face)}'})
        if (bubble := stage.looks[who].bubble) is not None:
            at = next((s['at'] for s in way['steps'] if 'bub' in s.get('to', ())), 0)
            out.append({'who': who, 'name': called(who), 'what': '气泡', 'at': at, 'long': .5, 'how': f'气泡 {studio_stage.BUBBLES.get(bubble, bubble)}'})
    return sorted(out, key=lambda c: c['at'])


# ── where the pictures come from ──
PATIENCE = 5       # seconds the editor gets to draw figures that are not there yet, for all of them together
LATER = 10         # after so many seconds it is worth looking once more whether it has drawn them
TALL = 500         # pixels: pictures twice as high and more are made smaller at once


class Cast:
    """The people of one story and the pictures behind them, for one school stage and one protagonist. The files are looked for when a picture is needed for the first time."""

    def __init__(self, store, pid, doc, grade, girl, title=''):
        self.store, self.pid, self.doc, self.grade, self.girl, self.title = store, pid, doc, grade, girl, title
        self.pictures, self.sets, self.sizes, self.guard, self.patience = {}, {}, None, threading.Lock(), PATIENCE

    def moves(self, who):
        """Whether the game shows this person as a figure that moves by itself, and not as a still picture."""
        return any(isinstance(m, str) and m.strip() for m in (self.doc['persons'].get(str(who)) or {}).get('l2d2' if self.grade else 'l2d') or [])

    def picture(self, who, outfit, face):
        old = self.pictures.get((who, outfit, face))
        if old and old.lacks and not old.bare and time.monotonic() > old.since + LATER:
            self.sets.pop((who, outfit), None)
            self.pictures.pop((who, outfit, face), None)
        return self.pictures.setdefault((who, outfit, face), Picture(self, who, outfit, face))

    def file(self, path):
        """The file behind a path of the game or of the mod, or None."""
        try:
            return self.store.asset(self.pid, path) if path else None
        except Exception:  # not read from the game yet, gone, or no picture at all: an outline does as well
            return None

    def ready(self):
        """Has the editor draw the moving figures that are not there yet, and waits a little for them."""
        with self.guard:
            self.sizes, wanted = _sizes(self.store.game) if self.sizes is None else self.sizes, {}
            for who, outfit, face in list(self.pictures):
                if (who, outfit) not in self.sets and self.moves(who):
                    wanted.setdefault((who, outfit), set()).add(face)
            native, end = wanted and Path(self.store.game).is_dir() and self.store.catalog().get('persons') or {}, time.monotonic() + self.patience
            for key in [key for key in wanted if str(key[0]) not in native]:
                self.sets[key] = {}
                del wanted[key]
            ask, late = False, {key: min(faces) for key, faces in wanted.items()}
            while late and (not ask or time.monotonic() < end):
                for (who, outfit), face in sorted(late.items()):
                    try:
                        state = portraits.expression_status(self.store.game, who, self.grade, outfit, face, request=ask, gender=2 if who == 0 and self.girl else 1, background=True)
                    except (OSError, ValueError):
                        state = {}
                    self.sets[who, outfit], known = state, state.get('faces')
                    missing = {f if not known or f in known else 0 for f in wanted[who, outfit]} - set(state.get('available') or [])
                    late[who, outfit] = min(missing, default=None)
                    if not missing or ask and not state.get('active'):  # all there, or it cannot be drawn on this computer
                        del late[who, outfit]
                time.sleep(.2 if late and ask else 0)
                ask = True

    def row(self, table, number):
        """A record of the mod or of the original."""
        try:
            own = self.store.editing_rows(self.store.project(self.pid), table)
        except Exception:
            own = {}
        return own.get(str(number)) or self.store.catalog_rows(table).get(str(number)) or {}


def _sizes(game):
    """{picture of the game: its size there}. What the editor has exported is smaller, and the game places people by the size they have."""
    out = {}
    try:
        for row in json.loads(Path(__file__).with_name('native-portrait-dimensions.json').read_text(encoding='utf-8'))['bundles'].values():
            out.update(row['sizes'])
        for row in json.loads((game_cache(Path(game)) / 'portrait-dimensions-v5.json').read_text(encoding='utf-8')).values():
            out.update(row['sizes'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return {name.lower(): size for name, size in out.items()}  # PersonCfg writes role_student_zhongxueF_1, the game's files say role_student_zhongxuef_1


class Picture:
    """Somebody with one face in one outfit, as scene.js finds and places it. `box`: where the drawn part lies about the place he stands at, (left, bottom, right, top) in canvas units
    when he looks to the left and has his natural size. `lacks`: what could not be shown here. `usual`: the game itself has no picture of its own for this face; `bare`: nor any of him."""

    def __init__(self, cast, who, outfit, face):
        self.cast, self.who, self.outfit, self.face = cast, who, outfit, face
        self.image, self.box, self.lacks, self.usual, self.bare, self.guard, self.shapes, self.since = None, None, '', False, False, threading.Lock(), {}, 0

    def load(self):
        with self.guard:
            if self.image is None:
                self.cast.ready()
                self.since = time.monotonic()
                for path, place, lacks in self._ways():
                    try:
                        self.image, self.box = _drawn(path, place)
                        self.lacks = lacks
                        break
                    except Exception:  # whatever is wrong with a file of a mod, the next one is tried
                        continue
                else:
                    (self.image, self.box), self.lacks = _outline(self.cast, self.who), '立绘'
        return self

    def mask(self, turned, scale):
        """What is drawn of him and what is not, in points of FINE units, and how many points are drawn."""
        self.load()
        if (turned, scale) not in self.shapes:
            left, low, right, top = self.box
            size = max(1, round((right - left) * scale / FINE)), max(1, round((top - low) * scale / FINE))
            shape = self.image.getchannel('A').resize(size, Image.Resampling.BOX).point(lambda v: 255 if v > 127 else 0)
            shape = ImageOps.mirror(shape) if turned else shape
            self.shapes[turned, scale] = shape, _ink(shape)
        return self.shapes[turned, scale]

    def _ways(self):
        """(file, how it is placed, what it lacks), the best first: the figure with this face, the same with its usual face, the still picture."""
        cast, person, faces = self.cast, self.cast.doc['persons'].get(str(self.who)) or {}, self.cast.doc.get('faces') or {}
        girl, moves = self.who == 0 and cast.girl, cast.moves(self.who)
        young = not person.get('url2') if cast.grade else bool(person.get('url'))
        row, usual = (faces.get(str(self.who * 1000 + self.outfit * 100 + f)) for f in (self.face, 0))
        exact = row and row.get('icon_xx' if young else 'icon')
        still = exact or not row and usual and usual.get('icon' if young else 'icon_xx') or next(iter((person.get('url' if young else 'url2') or [])[int(girl):]), None) or ''  # GetExpressionIcon mixes the two up
        plainly, own = str(still).replace('\\', '/').lower(), []
        mine, self.bare = plainly.startswith(('mods/', 'textures/', 'studentagestudio/')), not still and not moves
        file = cast.file(still) if exact or mine or not moves or person.get('urlParm' if young else 'urlParm2') else None  # the still picture of a figure that moves often has no place
        native = None if mine else cast.sizes.get(f'role_full/{plainly}') or cast.sizes.get(plainly) or ()
        plain = [(file, self._still(person, young, girl, native), '表情' if self.face and moves and not exact else '')] if file else []
        state = cast.sets.get((self.who, self.outfit)) or {}
        self.usual = bool(self.face) and not exact and (not moves or self.face not in (state.get('faces') or [self.face]) or self.face in (state.get('sameAsDefault') or ()))
        bounds, params = (state.get('frame') or {}).get('bounds'), next(iter((person.get('l2dParm2' if cast.grade else 'l2dParm') or [])[int(girl):]), None)
        if moves and bounds and params and num(params[0]) > 0:
            size, x, y, flip = [*map(num, params), 0, 0, 0][:4]
            side, there, known = -1 if flip == 1 else 1, state.get('available') or [], state.get('faces')
            place = side * (x + (bounds[0] + bounds[2] / 2) * size), y + bounds[1] * size, bounds[2] * size, bounds[3] * size, side
            folder, name = game_cache(Path(cast.store.game)) / 'portrait-cache', portraits.portrait_key(self.who, cast.grade, self.outfit, 2 if girl else 1)
            own = [(folder / f'{name}-{f}.png', lambda size: place, '表情' if f != self.face and (known is None or self.face in known) else '') for f in dict.fromkeys((self.face, 0)) if f in there]
        return plain + own if mine else own + plain

    @staticmethod
    def _still(person, young, girl, native):
        """portraitBox of a still picture: PersonCfg says where its middle is, 50 above the lower edge, and how large it is of the size it has in the game."""
        values = [num(v) for v in person.get('urlParm' if young else 'urlParm2') or []]
        x, y, size = values[3 if girl and len(values) >= 6 else 0:][:3] if len(values) >= 3 else (0, 0, 1)

        def place(picture):
            if native == ():  # a picture of the game nobody has measured yet
                return 0, 0, 1152 * picture[0] / picture[1], 1152, 1
            wide, tall = (v * size for v in native or picture)
            return x, 50 + y - tall / 2, wide, tall, 1
        return place


def _read(file):
    """A picture from the disk. All of it at once, for the author may be replacing it; and none that would fill the memory."""
    im = Image.open(io.BytesIO(Path(file).read_bytes()))
    if im.width * im.height > 80_000_000:
        raise ValueError('too large')
    return im


def _drawn(path, place):
    """The drawn part of a picture, and where it lies."""
    im = _read(path).convert('RGBA')
    x, low, wide, tall, side = place(im.size)
    a, top, b, end = im.getchannel('A').point(lambda v: 255 if v > 10 else 0).getbbox()
    left, right = a * wide / im.width - wide / 2, b * wide / im.width - wide / 2
    box = x + (left if side > 0 else -right), low + (im.height - end) * tall / im.height, x + (right if side > 0 else -left), low + (im.height - top) * tall / im.height
    im = im.crop((a, top, b, end))
    im = im.reduce(im.height // TALL) if im.height >= 2 * TALL else im
    return im if side > 0 else ImageOps.mirror(im), box


def _over(cast, who):
    """How high the bubble stands over somebody. That is about where the hair ends."""
    person = cast.doc['persons'].get(str(who)) or {}
    young, old = person.get('bubbleParm') or [], person.get('bubbleParm2') or []
    some = (old if person.get('url2') else young if person.get('url') else old or young) if cast.grade else old if person.get('url2') and not person.get('url') else young
    n = int(who == 0 and cast.girl)
    return num(some[n]) if len(some) > n else 1080 if young or old else 1150


def _outline(cast, who):
    """Somebody whose picture is not at hand. The nose tells which way he looks."""
    tall, im, grey = _over(cast, who), Image.new('RGBA', (220, 600)), (150, 156, 166, 255)
    draw = ImageDraw.Draw(im)
    draw.ellipse((62, 0, 158, 124), fill=grey)
    draw.polygon(((68, 44), (42, 76), (68, 84)), fill=grey)
    draw.rounded_rectangle((20, 132, 200, 640), 60, fill=grey)
    return im, (-tall * .18, 0, tall * .18, tall)


# ── drawing ──
FONTS = ('/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/Hiragino Sans GB.ttc', '/System/Library/Fonts/STHeiti Medium.ttc',
         'msyh.ttc', 'simhei.ttf', 'simsun.ttc', 'NotoSansCJK-Regular.ttc')  # Pillow finds these in the font folder of the system
SHADE = .6         # how light whoever only listens is in these pictures. In the game it is DIM, in which nobody could tell a face at this size
MANY = 6           # names one over the other at the feet of the people
INKS = ('#ff5030', '#1e90ff', '#22b45a', '#c25cff', '#ffae00', '#ff5fae')  # movements that go on together are told apart by these


@lru_cache(1)
def _typeface():
    """A font with Chinese characters, or None: then only numbers are written."""
    for name in FONTS:
        try:
            return ImageFont.truetype(name, 16).path
        except OSError:
            continue
    return None


class _Brush:
    """What is made once and used on many pictures: letters, places and figures at their size. Every call has its own, so two threads never share a font."""

    def __init__(self, cast):
        self.cast, self.fonts, self.widths, self.places, self.figures, self.talk = cast, {}, {}, {}, {}, None

    # letters
    def font(self, size):
        if size not in self.fonts:
            self.fonts[size] = ImageFont.truetype(_typeface(), size) if _typeface() else ImageFont.load_default(size)
        return self.fonts[size]

    def width(self, text, size):
        font, known = self.font(size), self.widths.setdefault(size, {})
        for c in set(text) - set(known):
            known[c] = font.getlength(c)
        return sum(known[c] for c in text)

    def rows(self, text, size, wide, most, used=0):
        """The text in at most so many rows of this width, `used` of the first one being taken; what does not fit ends in an ellipsis. Nothing without a font for it."""
        out, row = [], ''
        for bit in re.findall(r'…+|—+|[!-~]{1,24} ?|.', re.sub(r'\s+', ' ', str(text))) if _typeface() else ():
            w = self.width(bit, size)
            if used + w > wide and row and not (bit in '，。、！？；：”）' and used <= wide):  # these may stand a little over the edge, and never begin a row
                if len(out) == most - 1:
                    while row and used + self.width('…', size) > wide:
                        used, row = used - self.width(row[-1], size), row[:-1]
                    return [*out, row + '…']
                out, row, used = [*out, row], '', 0
            row, used = row + bit, used + w
        return [*out, row] if row else out

    def chip(self, draw, x, y, text, size, ink='#ffffff', ground=(18, 22, 28, 190), wide=10 ** 6):
        """A few words on a ground of their own; how much room they took."""
        text = text if text.isascii() and self.width(text, size) <= wide else next(iter(self.rows(text, size, wide, 1)), '')
        if not text:
            return 0, 0
        w, h = self.width(text, size) + 10, size + 6
        draw.rounded_rectangle((x, y, x + w, y + h), 4, fill=ground)
        draw.text((x + 5, y + h / 2), text, font=self.font(size), fill=ink, anchor='lm')
        return w, h

    # pictures
    def place(self, number, size, blur=False, tone=None):
        key = number, size, blur, tone
        if key not in self.places:
            rows = self.cast.doc.get('backgrounds') or {}
            row = rows.get(str(number)) or {}
            row = self.cast.grade and rows.get(str(row.get('gaozhongUrl') or '')) or row
            im, fine = _opened(self.cast.file(row.get('url')), size) or (Image.new('RGB', size, (52, 58, 66)), 2048)
            im = im.filter(ImageFilter.GaussianBlur(2.934 * size[0] / fine)) if blur else im  # so many points of the picture itself, as in screen-effects.js
            im = ImageOps.invert(im) if tone == '反色' else im.convert('RGB', (.2354, .75649, .07597, 0, .1628, .52318, .05254, 0, .0946, .30401, .03053, 0)) if tone else im
            self.places[key] = im
        return self.places[key]

    def figure(self, wide, high, picture, turned, light, box=None):
        key = id(picture), wide, high, turned, light, box
        if key not in self.figures:
            im = picture.load().image
            im = (ImageOps.mirror(im) if turned else im).resize((wide, high), Image.Resampling.LANCZOS, box)
            if light < 1:
                *rgb, alpha = im.split()
                im = Image.merge('RGBA', [c.point(lambda v: v * light) for c in rgb] + [alpha])
            self.figures[key] = im
        return self.figures[key]

    def near(self, x, y, w, h, size, picture, *look):
        """Somebody who is far larger than the picture, after being enlarged again and again: only the part that is seen of him, and where it belongs."""
        a, b, c, d, im = max(0, -x), max(0, -y), min(w, size[0] - x), min(h, size[1] - y), picture.load().image
        return self.figure(c - a, d - b, picture, *look, box=(a * im.width / w, b * im.height / h, c * im.width / w, d * im.height / h)), (x + a, y + b)

    def bubble(self, number, wide):
        """The little cloud over somebody's head with its face, as large as the game shows it, or nothing when the editor has not read it from the game."""
        if self.talk is None:
            try:
                import ui_resources
                folder = ui_resources._folder('talk', self.cast.store.game)
                self.talk = {**ui_resources._read(folder), 'images': [Image.open(io.BytesIO((folder / f).read_bytes())).convert('RGBA') for f in ('bubble.png', 'emoji.png')], 'done': {}}
            except Exception:
                self.talk = {}
        if not self.talk or wide > 4000 or not 0 <= number < len(self.talk['emoji'].get('characters', ())):  # over a giant's head nobody would see it
            return None
        if (number, wide) not in self.talk['done']:
            at = {g['m_Index']: g['m_GlyphRect'] for g in self.talk['emoji']['glyphs']}[self.talk['emoji']['characters'][number]['m_GlyphIndex']]
            cloud, sheet = self.talk['images']
            face = sheet.crop((at['m_X'], sheet.height - at['m_Y'] - at['m_Height'], at['m_X'] + at['m_Width'], sheet.height - at['m_Y'])).resize((69, 69), Image.Resampling.LANCZOS)
            whole = cloud.copy()
            whole.alpha_composite(face, (72, 80))
            self.talk['done'][number, wide] = whole.resize((max(1, wide), max(1, round(wide * whole.height / whole.width))), Image.Resampling.LANCZOS)
        return self.talk['done'][number, wide]


def _opened(file, size):
    """A picture without transparent parts, drawn out to this size as the window does it, and how wide it is by itself. None when it is missing or damaged."""
    try:
        im = _read(file)
        fine = im.width
        im.draft('RGB', size)
        if 'A' in im.getbands() or 'transparency' in im.info:  # whatever is behind it is dark
            im = im.convert('RGBA').resize(size, Image.Resampling.LANCZOS, reducing_gap=2)
            return Image.alpha_composite(Image.new('RGBA', size, (30, 38, 44)), im).convert('RGB'), fine
        return im.convert('RGB').resize(size, Image.Resampling.LANCZOS, reducing_gap=2), fine
    except Exception:
        return None


@lru_cache(8)
def _lids(closed):
    """How dark every part of the picture is while the eyes close: two lids with soft curved edges, and from half closed on the middle darkens as well. The formula of screen-effects.js."""
    wide, high, f = 64, 36, 1 - max(0, min(1, closed))
    h, w, all_ = f * (.5 + .5 * f), .2 * f + .2, 1 - min(f / (1 - .5 * f), 1)
    soft = lambda v: (lambda v: v * v * (3 - 2 * v))(max(0, min(1, v)))
    out = bytearray()
    for y in range(high):
        for x in range(wide):
            q, v = ((x + .5) / wide - .5) ** 2, (y + .5) / high
            v = min(v, 1 - v)
            low = .5 - h + .5 * f * q
            out.append(round(255 * (min(1, max(all_, soft(1 - (v - low) / w))) if v < min(low + w, .5) else all_)))
    return Image.frombytes('L', (wide, high), bytes(out))


def _paint(brush, frame, size, t=None):
    """The stage of a frame without any writing: at rest, or t seconds after its line began. Also where everybody is on it: {person: (left, top, right)} in pixels."""
    cast, (wide, high) = brush.cast, size
    k, spots = wide / WIDE, {}
    im, call, cg, dark, part = brush.place(frame['background'], size, frame['blur'], frame['tone']).copy(), frame['call'], frame['cg'], frame['dark'], 1
    draw = ImageDraw.Draw(im)
    if t is not None:  # the eyes take their time, and the other room comes in from the edge when a call begins
        (shut, rang), done, split = frame['was'], lambda long: EASE['out'](min(1, t / long)), lambda c: bool(c and c['split'])
        dark = shut + (dark - shut) * done(.4)
        if split(call) != split(rang):
            call, part = (call, done(.4)) if split(call) else (rang, 1 - done(.25))
    if call and call['split'] and round(wide / 2 * part):
        half, left = round(wide / 2 * part), call['side'] == '左'
        a, b, edge = (0, half, half) if left else (wide - half, wide, wide - half)
        im.paste(brush.place(call['background'], size).crop((a, 0, b, high)), (a, 0))
        draw.rectangle((edge - 15 * k, 0, edge + 15 * k, high), fill=(0, 0, 0))
    if not cg:
        for f in frame['people'] if t is None else sorted(frame['people'] + frame['gone'], key=lambda f: f['front']):
            now = {'x': f['x'], 'y': f['y'], 'sx': f['scale'] * (1 if f['looks'] == '左' else -1), 'sy': f['scale'], 'alpha': 1, 'ox': 0, 'oy': 0, 'bub': 1} if t is None else along(f['way'], [t])[0]
            left, low, right, top = f['picture'].load().box
            left, right = (left, right) if now['sx'] >= 0 else (-right, -left)
            sx, sy = abs(now['sx']), now['sy']
            w, h = round((right - left) * sx * k), round((top - low) * sy * k)
            x, y = round(wide / 2 + (now['x'] + now['ox'] * sy + left * sx) * k), round(high - (now['y'] + now['oy'] * sy + top * sy) * k)
            if min(w, h) < 1 or now['alpha'] <= .01:
                continue
            spots[f['who']] = x, y, x + w
            if x >= wide or y >= high or x + w <= 0 or y + h <= 0:  # beside the picture
                continue
            cloud = f['bubble'] is not None and now['bub'] > .05 and brush.bubble(f['bubble'], round(214 * sy * k * min(1, now['bub'])))
            over = cloud and (round(wide / 2 + now['x'] * k - cloud.width / 2), round(high - (now['y'] + (_over(cast, f['who']) + 5) * sy) * k - cloud.height))
            if cloud and cast.moves(f['who']):
                im.paste(cloud, over, cloud)
            look = f['picture'], now['sx'] < 0, 0 if f['shadow'] else 1 if f['lit'] else SHADE
            one, at = (brush.figure(w, h, *look), (x, y)) if w * h < 9 * wide * high else brush.near(x, y, w, h, size, *look)
            im.paste(one, at, one if now['alpha'] >= .99 else one.getchannel('A').point(lambda v: v * now['alpha']))
            if cloud and not cast.moves(f['who']):
                im.paste(cloud, over, cloud)
    if dark:
        im.paste((0, 0, 0), (0, 0), _lids(dark).resize(size, Image.Resampling.BILINEAR))
    if cg:
        _illustration(brush, im, cg, k)
    if frame['item'] and len(frame['item']) > 1:
        _held_up(cast, im, draw, *map(int, frame['item']), k=k)
    return im, spots


def _held_up(cast, im, draw, code, number, page=0, *, k):
    """What a line shows: a picture, a thing in a box, or a thing on a desk beside a page somebody has written, which covers the whole stage."""
    (wide, high), thing = im.size, lambda: cast.file((cast.row('ItemCfg', number) or cast.row('BookCfg', number)).get('icon') or 'item/img_item')
    lay = lambda file, x, y, w, h, **how: _laid(im, file, wide / 2 + x * k, high / 2 + y * k, (round(w * k), round(h * k)), **how)
    if code == 4014:
        home = game_cache(Path(cast.store.game)) / 'preview-ui-v1'
        draw.rectangle((0, 0, wide, high), fill=(150, 112, 74))
        lay(home / 'desk.png', -1408, -723, 2816, 1443)
        lay(thing(), -256, -386, 512, 512, whole=True)
        lay(home / f'msg-{page}.png', 400, -451, 594, 601, whole=True, turned=5)
    elif code == 4018:
        lay(cast.file(((cast.doc.get('backgrounds') or {}).get(str(number)) or {}).get('url')), -540, -457, 1080, 700, whole=True)
    else:
        draw.rounded_rectangle((wide / 2 - 238 * k, high / 2 - 238 * k, wide / 2 + 238 * k, high / 2 + 238 * k), 40 * k, fill=(248, 242, 232))
        lay(thing(), -150, -150, 300, 300, whole=True)


def _laid(im, file, x, y, size, whole=False, turned=0):
    """Lays a picture that may have transparent parts over another one, drawn out to this size or `whole` in the middle of it; whether there was any."""
    try:
        part = _read(file).convert('RGBA')
        part = ImageOps.contain(part, size, Image.Resampling.LANCZOS) if whole else part.resize(size, Image.Resampling.LANCZOS)
        part = part.rotate(turned, Image.Resampling.BICUBIC, expand=True) if turned else part
    except Exception:  # missing or damaged
        return False
    im.paste(part, (round(x + (size[0] - part.width) / 2), round(y + (size[1] - part.height) / 2)), part)
    return True


def _illustration(brush, im, cg, k):
    """A CG over the whole picture, a small one in its middle, or a comic: every panel up to this page, one over the other."""
    code, number, page = cg[0], (*cg, 0)[1], (*cg, 0, 0)[2] or 1
    row = (brush.cast.doc.get('cgs') or {}).get(str(number)) or {}
    urls = [u for u in row.get('urls') or [] if u] or ['']
    url, (wide, high) = urls[brush.cast.girl and len(urls) > 1], im.size
    if code == 4016:
        im.paste((255, 255, 255), (0, 0, wide, high))
        for p, panels in enumerate((row.get('comic') or [])[:page], 1):
            for i in range(1, panels + 1):
                _laid(im, brush.cast.file(f'comic/{url}/{p}-{i}'), 0, 0, im.size)
        return
    x, y, size = (0, 0, im.size) if code == 4015 else (wide / 2 - 960 * k, high / 2 - 662 * k, (round(1920 * k), round(1080 * k)))
    if not _laid(im, brush.cast.file(url), x, y, size):
        im.paste((90, 90, 96), (round(x), round(y), round(x) + size[0], round(y) + size[1]))


# ── what needs no eyes ──
# At these limits 6 of the 302 chapters of the original's ten main persons (30 to 130 lines) hear something, and there it is meant: somebody runs out of the picture, or speaks from afar.
FINE = 8           # canvas units to a point of the masks with which people are held against each other
BESIDE, HIDDEN, STAYS = 1 / 3, .6, 5  # shares of a figure and of a head, and for how many lines nobody has to look at that
HALF = .5          # of somebody who is speaking
SMALL = .7         # a dog or a baby in somebody's arms is no taller than this share of what is seen of him
STEPS, TRYING = (150, 200, 250, 300, 400, 500, 600, 800, 1000, 1200), 3  # how far somebody may have to give way, and for how many seconds remedies are tried for a whole chapter


def _seen(frame):
    """{person: (share of him that lies beside the picture, share of his head that others hide, who hides most of it)}, by the drawn parts of the pictures."""
    wide, high, out, front = WIDE // FINE, HIGH // FINE, {}, []
    hidden = Image.new('L', (wide, high))  # by those who stand further in front
    for f in [f for f in reversed(frame['people']) if 0 < f['scale'] < 8]:  # who has been made as large as a house covers everybody, and that is meant
        shape, whole = f['picture'].mask(f['looks'] == '右', f['scale'])
        left, _, right, top = f['picture'].box
        x, y = round((f['x'] + (left if f['looks'] == '左' else -right) * f['scale'] + WIDE / 2) / FINE), round((HIGH - f['y'] - top * f['scale']) / FINE)
        a, b = max(0, -x), min(shape.width, wide - x)
        if a >= b:
            out[f['who']] = 1, 0, None
            continue
        inside = whole if b - a == shape.width else _ink(shape.crop((a, 0, b, shape.height)))
        chin = round(top * .24 * f['scale'] / FINE)  # about there
        head, share, by = shape.crop((0, 0, shape.width, max(1, chin))), 0, None
        if front:
            over = lambda mask, at: _ink(ImageChops.multiply(head, mask.crop((x - at[0], y - at[1], x - at[0] + head.width, y - at[1] + head.height))))
            share = over(hidden, (0, 0)) / max(1, _ink(head))
            by = max(front, key=lambda o: over(o[1], o[2]))[0] if share >= HALF else None
        out[f['who']] = 1 - inside / max(1, whole), share, by
        front.append((f['who'], shape, (x, y)))
        hidden.paste(255, (x, y), shape)
    return out


def _ink(mask):
    return mask.histogram()[255]


def faults(frames, first=1, last=10 ** 9):
    """[(kind, person, line, how many lines it goes on, the share, whether he speaks meanwhile, who hides him, the frame)] of the lines from `first` to `last`, counted from 1."""
    open_, out, total = {}, [], len(frames.lines)
    for i, frame in enumerate(frames):
        begins, ends = frame['n'], (frames[i + 1]['n'] - 1 if i + 1 < len(frames) else total)
        if ends < first or begins > last:
            continue
        now = {}
        if not frame['cg'] and frame['dark'] < .9:
            there, seen = {f['who'] for f in frame['people'] if f['scale']}, _seen(frame)
            tall = {f['who']: min(HIGH, f['y'] + f['picture'].box[3] * f['scale']) - max(0, f['y'] + f['picture'].box[1] * f['scale']) for f in frame['people']}
            for who, (beside, hidden, by) in seen.items():
                speaks = who in frames.says(begins, ends)
                if beside > BESIDE:
                    now['出画', who] = beside, beside >= HALF and speaks, None
                elif hidden >= (HALF if speaks else HIDDEN) and tall[who] > SMALL * tall[by]:
                    now['遮挡', who] = hidden, speaks, by
            for n in range(begins, ends + 1):
                for who in frames.says(n, n) - there - {f['who'] for f in frame['gone']}:
                    line = frames.lines[n - 1][0]
                    out.append(('看不到说话人', who, line, 1, 1, True, None, {**frame, 'n': n, 'line': line}))
        for key in [k for k in open_ if k not in now]:
            out.append((*key, *open_.pop(key)))
        for key, (share, speaks, by) in now.items():
            at, lines, most, spoken, other, where = open_.get(key, (frame['line'], 0, 0, False, by, frame))
            open_[key] = at, lines + ends - begins + 1, max(most, share), spoken or speaks, other, where
    out += [(*key, *what) for key, what in open_.items()]
    return [f for f in out if f[3] >= STAYS or f[5] and f[3] > 1 or f[0] == '看不到说话人']


def measure(frames):
    """What is wrong with the picture itself, without anybody looking at it: [{'line', 'kind', 'who', 'lines', 'problem', 'fix'}], in the order of the story. `line` is where it
    begins and `lines` for how long it goes on. `fix` is a call of edit_line that has been tried out on the stage, or words where none is known."""
    out, told, end, found = [], set(), time.monotonic() + TRYING, sorted(faults(frames), key=lambda f: f[7]['n'])
    for kind, who, line, lines, share, speaks, by, frame in found:
        if (kind, who) in told:
            continue
        told.add((kind, who))
        lines = lines if kind != '看不到说话人' else sum(f[:2] == (kind, who) for f in found)
        name, of = lambda w: f'“{studio_craft._name(frames.author, frames.doc, w)}”', next((f for f in frame['people'] if f['who'] == who), None)
        side = -1 if of and of['x'] < 0 else 1
        crowd = sum(side * f['x'] > 250 for f in frame['people'])
        while_, long = '说话时' if speaks else '', f'，持续 {lines} 句' if lines > 1 else ''
        if kind == '看不到说话人':
            text = f'{name(who)}说话时' + ('没有参加这次通话，' if frame['call'] else '电话已经挂断，' if _hung(frames, frame) else '') + '画面上没有此人' + (f'，共 {lines} 句。' if lines > 1 else '。')
        elif kind == '遮挡':
            text = f'{name(who)}{while_}站在{name(by)}身后，头部被挡住 {round(100 * share)}%{long}。'
        else:
            text = f'{name(who)}{while_}' + (f'已在画面之外{long}，没有退场。' if share > .98 else f'有 {round(100 * share)}% 在画面{"左" if side < 0 else "右"}侧之外{long}。')
            if crowd > 3:
                kind, text = '拥挤', f'画面{"左" if side < 0 else "右"}侧站了 {crowd} 人，放不下：{text}'
        out.append({'line': line, 'kind': kind, 'who': who, 'lines': lines, 'problem': text, 'fix': _mended(frames, kind, who, by, frame, end)})
    return out


def _hung(frames, frame):
    return num((frames.rows[frame['n'] - 1].get('screenEffect') or [0])[0]) == 4008


def _mended(frames, kind, who, by, frame, enough):
    """The smallest change on this line after which nothing is wrong there any more, as a call of edit_line."""
    call = lambda fix: studio_craft._repair(frames.author, frames.doc, {'line': frame['line'], 'check': '', 'fix': fix}, frames.event)
    line, row, n = frame['line'], frames.rows[frame['n'] - 1], frame['n']
    roles, sides = acts(row), sorted((3, 2, 1), key=lambda s: sum(abs(f['x'] - craft.HOME[s]) < 400 for f in frame['people']))
    if kind == '看不到说话人':
        if frame['call']:
            return '先在上一句写 screen="挂电话"，再让此人说话。'
        if _hung(frames, frame) and n < len(frames.way) and not frames.rows[n].get('screenEffect'):  # he is still to be seen while he says goodbye when it ends one line later
            return call({'screen': '无'}) + '，再 ' + mod_advice.call('edit_line', talk_id=frames.way[n][0], screen='挂电话')
        return call({'cast': {who: sides[0]}})
    end = next((f['n'] for f in frames if f['n'] > n and any(c['what'] == '背景' for c in f['changes'])), len(frames.lines) + 1) - 1  # as far as this scene goes
    ways = [({'cast': {who: s}}, [[who, 1002, 1, s, 0], *([[who, 3007, 0]] if s == 1 else []), *[a for a in roles if not (a[0] == who and a[1] in (*ENTER, 3004, 3007))]]) for s in sides] if kind == '拥挤' else []
    for far in STEPS:
        for w in sorted({who, by} - {None}, key=lambda w: (not any(c.get('who') == w for c in frame['changes']), w != who)):  # whoever has just moved gives way
            goes = next((a for a in reversed(roles) if a[0] == w and a[1] == 3004), None)
            for step in (far, -far):
                moved = [[*a[:2], num(a[2]) + step, *a[3:]] if a is goes else a for a in roles] if goes else [*roles, [w, 3004, step, 0]]  # a way he goes already is made longer or shorter
                ways.append(({'actions': [a for a in moved if a[1] != 3004 or num(a[2])]}, moved))
    before = time.monotonic() < enough and len(faults(frames, n, end))
    for fix, raw in ways:
        if time.monotonic() > enough:
            break
        left = faults(walk(Frames(frames.author, frames.doc, frames.event, frames.cast, frames.way), {line: {**row, 'roles': raw}}, end), n, end)
        if len(left) < before and not any({who, by} & {f[1], f[6]} - {None} for f in left):
            return call(fix)
    return '让其中一人退场，或用 cast 换到另一侧。'


# ── film strips ──
GOES = ('登场', '退场', '移动', '竖直移动', '转身', '跳跃', '摇晃', '调整大小')


def motion(frames, line=None, every=False):
    """Film strips for lines with movements: [{'frame', 'moves', 'times'}], for sheets(). Of `frames`, or of one frame, only the lines on which a picture at rest does not tell what is seen:
    somebody crosses the stage, sits down or shakes, or one thing comes after the other. With `line` or `every` any line on which anybody moves."""
    out = []
    for frame in [frames] if isinstance(frames, dict) else frames:
        moves = [c for c in frame['changes'] if c['what'] in GOES and not c.get('slow')]
        plain = not any('滑' in c['how'] or c['how'] == '从下方登场' or c['what'] in ('移动', '竖直移动', '摇晃') for c in moves) and len({c['at'] for c in moves}) < 2
        if moves and line in (None, frame['line']) and (line or every or isinstance(frames, dict) or not plain) and not frame['cg']:
            out.append({'frame': frame, 'moves': moves, 'times': _moments(moves)})
    return out


def _moments(moves):
    """Before, twice on the way, and after it. A jump or a shake is caught where it is greatest, and when one thing comes after the other each of the two greatest gets a picture."""
    parts = []
    for m in sorted(moves, key=lambda m: m['at']):
        if parts and m['at'] < parts[-1][1] - 1e-6:
            parts[-1][1], parts[-1][2] = max(parts[-1][1], m['at'] + m['long']), parts[-1][2] + [m]
        else:
            parts.append([m['at'], m['at'] + m['long'], [m]])
    end = max(b for _, b, _ in parts)

    def peaks(a, b, some):
        """The two best moments of what goes on from a to b."""
        kinds, long = {m['what'] for m in some}, round(b - a, 6)
        if kinds == {'跳跃'}:  # half of a jump is over when the square root of what is left of its time is
            n = max(m.get('times', 1) for m in some)
            return a + long * (1 - (1 - .5 / n) ** .5), a + long * (1 - (.5 / n) ** .5 if n > 1 else .65)
        if kinds == {'摇晃'}:
            n = max(2, int(10 * long))
            return a + long * 2 / (n * (n + 1)), a + long * 6 / (n * (n + 1))
        if kinds == {'转身'}:
            return b, b
        if kinds == {'退场'}:  # gone from sight after .15 seconds, however long he goes on
            return a + min(long, .15) / 3, a + min(long, .15) * 2 / 3
        return a + long / 3, a + long * 2 / 3
    if len(parts) == 1:
        one, two = peaks(*parts[0])
        return sorted({0, one if one < two else one / 2, two, end})
    first, second = sorted(sorted(parts, key=lambda p: -sum(WEIGHT[m['what']] + m.get('far', 0) / 300 for m in p[2]))[:2], key=lambda p: p[0])
    times = {0, peaks(*first)[0], peaks(*second)[0], end}
    return sorted(times | ({first[1]} if len(times) < 4 else set()))  # a turn is over at once: then what lies between the two is worth a look


# ── in words ──
USUAL = {'登场与退场': (.8, 1.8), '动作': (1.1, 2.5), '表情': (.3, 2.6)}  # so many of ten lines have it in the middle half of those 302 chapters
QUIET = 5, 9, 13   # the longest stretch on which nothing changes: the middle half of them, and what one in ten goes beyond


def rhythm(frames):
    """The beat of a chapter in words: a row for every ten lines, who comes, goes, moves and changes the face where, and at the end the longest stretch without any change
    and how often things happen, beside what is usual in the original."""
    lines, at = [t for t, *_ in frames.lines], {f['n']: f for f in frames}
    same = len({t // 1000 for t in lines}) == 1
    short = lambda t: f'{t % 1000:03d}' if same else str(t)
    sorts = {'登场': ('登场',), '退场': ('退场',), '动作': GOES[2:], '表情': ('表情', '气泡'), '换景': ('背景',), '画面': ('画面', '黑影', '取消黑影', '换装', '纸条', '发型')}
    out = [f'共 {len(lines)} 句，编号{"只写后三位，前面都是 " + str(lines[0] // 1000) if same else "写全"}。'] if lines else []
    for first in range(1, len(lines) + 1, 10):
        some, said = [at[n] for n in range(first, min(first + 10, len(lines) + 1)) if n in at], []
        for word, kinds in sorts.items():
            here = []
            for f in some:
                told = {}
                for c in f['changes']:
                    if c['what'] in kinds:
                        told.setdefault(c.get('name', ''), []).append('' if word in ('登场', '退场') else c['how'].removeprefix('表情 '))
                if told:
                    here.append(short(f['line']) + ' ' + '、'.join(name + (' ' if name and any(how) else '') + ' 并'.join(filter(None, how)) for name, how in told.items()))
            said += [f'{word} ' + '，'.join(here)] if here else []
        out.append(f'第 {first}—{min(first + 9, len(lines))} 句：' + ('；'.join(said) if said else '画面没有变化') + '。')
    marks = [0, *(n for n, f in at.items() if f['changes']), len(lines) + 1]
    if len(lines) >= 10:
        a, b = max(zip(marks, marks[1:]), key=lambda v: v[1] - v[0])
        if b - a > 1:
            out.append(f'最长 {b - a - 1} 句画面没有变化（{short(lines[a])}—{short(lines[b - 2])}），原版多为 {QUIET[0]} 至 {QUIET[1]} 句，十章中有一章超过 {QUIET[2]} 句。')
        told = []
        for word, kinds in (('登场与退场', ('登场', '退场')), ('动作', sorts['动作']), ('表情', ('表情',))):
            often, (low, high) = 10 * sum(any(c['what'] in kinds for c in f['changes']) for f in frames) / len(lines), USUAL[word]
            told.append(f'{word} {often:.1f} 句（原版多为 {low:g} 至 {high:g} 句{"，偏少" if often < low / 2 else "，偏多" if often > high * 1.6 else ""}）')
        out.append('每十句中有' + '、'.join(told) + '。')
    return '\n'.join(out)


# ── the sheets ──
PAGE, GAP, ROWS, PAGES, MOST = 1500, 8, 4, 3, 1_500_000  # pixels, pixels, rows of three pictures or one strip, sheets, bytes for all of them
ROOM = 1.5         # so much a strip has to tell for the row it takes, by the measure of _tells
KEY = ('每格为一句对话播放完、动作停下后的画面，按剧情顺序从左到右、从上到下排列。格下为{}、说话人与台词。左上角为这一句发生的变化，'
       '人物脚下为姓名与表情，黄底表示这一句有变化，“同默认”表示游戏中没有这个表情的画面。说话或被点亮的人较亮，其余较暗。一行四格的为一句对话中动作的经过，左上角为该句开始后的秒数，箭头从原位指向现在的位置，编号与下方文字对应。')


def sheets(frames, strips=(), keep=(), wide=PAGE, named='对话编号'):
    """Contact sheets: {'pages': [bytes of a JPEG], 'lines': [[line, …] of every page], 'left': [line, …] that found no room, 'note': words for whoever looks at them}.

    Pictures at rest and film strips in the order of the story, a strip in the place of its line's picture. When there are too many, what changes least gives way, the lines
    in `keep` last of all. `frames` may be empty: then only the strips are drawn. `wide`: how wide a sheet is in the end; at 1050 the words can still be read.
    `named`: what the numbers under the pictures are called."""
    films = {id(s['frame']): s for s in strips}
    cells, left = _chosen([(f, films.get(id(f))) for f in frames] or [(s['frame'], s) for s in strips], set(keep))
    pages = _layout(cells)
    brush = pages and _Brush(cells[0][0]['cast'])
    drawn = [_page(brush, rows, f'{n}/{len(pages)}') for n, rows in enumerate(pages, 1)]
    drawn = drawn if wide == PAGE else [page.resize((wide, round(page.height * wide / PAGE)), Image.Resampling.LANCZOS) for page in drawn]
    for quality in (84, 76, 66, 55, 42):
        out = []
        for page in drawn:
            data = io.BytesIO()
            page.save(data, 'JPEG', quality=quality, subsampling=0 if quality > 70 else 2)
            out.append(data.getvalue())
        if sum(map(len, out)) <= MOST:
            break
    note = KEY.format(named) + (f'另有 {len(left)} 处变化较小的画面没有画出：{named} {"、".join(map(str, left[:12]))}{" 等" if len(left) > 12 else ""}。' if left else '')
    shown = [p['picture'] for f, _ in cells for p in f['people'] + f['gone']]
    note += '标有“缺立绘”“缺表情”的人物只是图片还没有读取，不是剧情的问题。' if any(p.lacks and not p.bare for p in shown) else ''
    note += '标有“无立绘”的人物没有设置立绘，灰色轮廓只表示站位，游戏中看不到此人。' if any(p.bare for p in shown) else ''
    return {'pages': out, 'lines': [[f['line'] for row in rows for f, _ in row] for rows in pages], 'left': left, 'note': note}


def _worth(frame):
    """How much a picture has to say: a little by itself, and more the more has changed."""
    return 3 + min(12, sum(WEIGHT.get(c['what'], 7) for c in frame['changes']))


def _tells(film):
    """How much a strip says that the picture at rest does not: who has gone, who crosses the stage, and what comes after what."""
    far = lambda m: m.get('far', 0) / 600
    one = {'退场': lambda m: 1 + 2 * ('滑' in m['how']), '登场': far, '移动': lambda m: 2 + far(m), '竖直移动': lambda m: 2, '摇晃': lambda m: 1.5}
    return sum(one.get(m['what'], lambda m: .5)(m) for m in film['moves']) + 3 * (len({m['at'] for m in film['moves']}) - 1)


def _chosen(cells, keep):
    """([(frame, its strip or None)] that are drawn, the lines that are not): what tells most in the rows there are. A row holds one strip or three pictures and the story goes on
    from left to right, so a strip between two pictures costs more than its own row. Every way of filling the rows is weighed."""
    best = {(0, 0): (0, None)}  # {(rows begun, pictures in a row that has room): (how much it tells, how the last cell is drawn and those before it)}
    for frame, film in cells:
        says, now = _worth(frame) + 1000 * (frame['line'] in keep or frame is cells[0][0]), {}
        for (rows, held), (worth, how) in best.items():
            for kind, state, more in ((0, (rows, held), 0), (1, (rows if held else rows + 1, (held + 1) % 3), says - (not held) * ROOM), *([(2, (rows + 1, 0), says + _tells(film) - ROOM)] if film else [])):
                if state[0] <= ROWS * PAGES and worth + more > now.get(state, (-1,))[0]:
                    now[state] = worth + more, (kind, how)
        best = now
    how, kinds = max(best.values(), key=lambda v: v[0])[1], []
    while how:
        kind, how = how
        kinds.append(kind)
    drawn = list(zip(cells, kinds[::-1]))
    return [(frame, film if kind == 2 else None) for (frame, film), kind in drawn if kind], [frame['line'] for (frame, _), kind in drawn if not kind]


def _layout(cells):
    """[[rows of a sheet]]: three pictures at rest in a row, a strip in a row of its own."""
    rows = []
    for cell in cells:
        if cell[1] or not rows or rows[-1][0][1] or len(rows[-1]) == 3:
            rows.append([])
        rows[-1].append(cell)
    return [rows[i:i + ROWS] for i in range(0, len(rows), ROWS)]


def _page(brush, rows, number):
    parts = []
    for row in rows:
        parts.append(_strip(brush, *row[0]) if row[0][1] else _three(brush, [f for f, _ in row]))
    head = 30
    out = Image.new('RGB', (PAGE, head + sum(p.height + GAP for p in parts)), 'white')
    draw = ImageDraw.Draw(out)
    draw.text((GAP, head / 2), f'{brush.cast.title}　第 {number} 张' if _typeface() else number, font=brush.font(18), fill='#555555', anchor='lm')
    y = head
    for part in parts:
        out.paste(part, (0, y))
        y += part.height + GAP
    return out


def _caption(brush, draw, x, y, wide, frame, rows, size=18):
    """The number of a line and its words."""
    number = str(frame['line'])
    draw.text((x, y), number, font=brush.font(size), fill='#c02020')
    inset = brush.width(number, size) + 8
    said = f'{frame["speaker"]}：{frame["text"]}' if frame['says'] or frame['speaker'] != '旁白' else frame['text']
    said += f'　→ 选择“{frame["choose"]}”' if frame.get('choose') else ''
    for n, more in enumerate(brush.rows(said, size, wide, rows, inset)):  # the first row begins behind the number, the others at the edge
        draw.text((x + inset * (n == 0), y + n * (size + 5)), more, font=brush.font(size), fill='#101010')


def _three(brush, some):
    wide = (PAGE - 4 * GAP) // 3
    high = round(wide * HIGH / WIDE)
    out = Image.new('RGB', (PAGE, high + 52), 'white')
    draw = ImageDraw.Draw(out)
    for n, frame in enumerate(some):
        x = GAP + n * (wide + GAP)
        im, spots = _paint(brush, frame, (wide, high))
        _labels(brush, im, frame, spots)
        out.paste(im, (x, 0))
        _caption(brush, draw, x, high + 5, wide - 10, frame, 2)
    return out


def _labels(brush, im, frame, spots):
    """Names and faces at the feet of the people, and in the corner what the picture alone does not tell."""
    draw, y = ImageDraw.Draw(im, 'RGBA'), 4
    notes = [f'{c["name"]} {c["how"]}' if 'who' in c else c['how'] for c in frame['changes'] if c['what'] not in ('表情', '气泡')]
    for n, note in enumerate(notes[:5]):
        _, h = brush.chip(draw, 4, y, note if n < 4 or len(notes) == 5 else f'…… 共 {len(notes)} 处变化', 15, wide=im.width - 20)
        y += h + 2 if h else 0
    _names(brush, draw, frame, spots, im.size, 15)


def _names(brush, draw, frame, spots, size, letters):
    changed, taken = {c['who'] for c in frame['changes'] if 'who' in c}, []
    for f in sorted((f for f in frame['people'] if f['who'] in spots), key=lambda f: f['x']):
        over = f'气泡{studio_stage.BUBBLES.get(f["bubble"], f["bubble"])}' if f['bubble'] is not None else ''
        look = f['look'] + ('（同默认）' if f['picture'].usual else '') if f['face'] else ''
        words = '·'.join(filter(None, (f['name'], look, over))) + ('（无立绘）' if f['picture'].bare else f'（缺{f["picture"].lacks}）' if f['picture'].lacks else '')
        w, h = min(size[0] - 4, brush.width(words, letters) + 10), letters + 6
        a, _, b = spots[f['who']]
        x = max(2, min(size[0] - w - 2, (max(0, a) + min(size[0], b)) / 2 - w / 2))
        row = next(r for r in range(99) if r == MANY or not any(q == r and x < right and left < x + w for q, left, right in taken))
        taken.append((row, x, x + w))
        if row < MANY:  # the names of a crowd would hide the crowd
            brush.chip(draw, x, size[1] - (row + 1) * (h + 2), words, letters, *(('#201800', (255, 214, 64, 235)) if f['who'] in changed else ('#ffffff', (18, 22, 28, 190))), w)


def _strip(brush, frame, film):
    """One row: the stage of a line before, on the way and after, with the trail of everybody who moves."""
    wide = (PAGE - 5 * GAP) // 4
    high = round(wide * HIGH / WIDE)
    out = Image.new('RGB', (PAGE, high + 54), 'white')
    draw, k = ImageDraw.Draw(out), wide / WIDE
    everybody = {f['who']: f for f in frame['people'] + frame['gone']}
    for n, t in enumerate(film['times']):
        im, spots = _paint(brush, frame, (wide, high), t)
        on = ImageDraw.Draw(im, 'RGBA')
        for i, m in enumerate(film['moves']):
            if m['who'] in everybody and t > m['at']:
                _trail(brush, on, everybody[m['who']], m, i, t, k, (wide, high))
        if t == film['times'][-1]:
            _names(brush, on, frame, spots, im.size, 13)
        brush.chip(on, 4, 4, (f'{t:.2f}'.rstrip('0').rstrip('.') if t else '0.0') + (' 秒' if _typeface() else ''), 17)
        out.paste(im, (GAP + n * (wide + GAP), 0))
    _caption(brush, draw, GAP, high + 5, PAGE - 2 * GAP, frame, 1)
    x, y, words = GAP, high + 30, [(c['how'], '#555555') for c in frame['changes'] if 'who' not in c and _typeface()]
    for i, m in enumerate(film['moves']):
        begins, ends = f'{m["at"]:g}', f'{round(m["at"] + m["long"], 2):g}'
        words.append((f'{i + 1} {m["name"]} {m["how"]}（{begins}—{ends} 秒）' if _typeface() else f'{i + 1}: {begins}-{ends}', INKS[i % len(INKS)]))
    for text, ink in words:
        if x + brush.width(text, 17) > PAGE - 60 and x > GAP:
            draw.text((x, y), '...', font=brush.font(17), fill='#101010')
            break
        draw.text((x, y), text, font=brush.font(17), fill=ink)
        x += brush.width(text, 17) + 24
    return out


def _trail(brush, draw, f, m, i, t, k, size):
    """Where somebody was when a movement began, and how he has come from there to where he is. A jump and a shake are marked as long as they go on, for they are hardly to be seen."""
    (wide, high), ink, end, (left, _, right, top) = size, INKS[i % len(INKS)], m['at'] + m['long'], f['picture'].load().box
    was, now = along(f['way'], [m['at']])[0], along(f['way'], [min(t, end)])[0]
    spot = lambda p, up, aside=0: (max(8, min(wide - 8, wide / 2 + (p['x'] + aside) * k)), max(8, min(high - 8, high - (p['y'] + up) * k)))
    up, beside = top * (.56 - .07 * (i % 4)), max(right, -left) + 50  # each at a height of its own, or one trail would lie on the other
    if m['what'] in ('跳跃', '摇晃'):
        if t < end:
            a, b = (spot(now, up, -100), spot(now, up, 100)) if m['what'] == '摇晃' else (spot(now, top + 30, beside), spot(now, top - 70, beside))
            _arrow(draw, a, b, ink, both=True)
            _number(brush, draw, (b[0], b[1] - 12) if m['what'] == '摇晃' else (b[0] + 13, (a[1] + b[1]) / 2), i, ink)
        return
    if m['what'] == '竖直移动' or m['how'] == '从下方登场':
        a, b = spot(was, top, beside), spot(now, top, beside)
        mark = b[0] + 13, (a[1] + b[1]) / 2
    else:
        a, b = spot(was, up), spot(now, up)
        mark = b[0], b[1] - 12
    if abs(a[0] - b[0]) + abs(a[1] - b[1]) > 3:
        _arrow(draw, a, b, ink)
    _number(brush, draw, mark, i, ink)


def _number(brush, draw, at, i, ink):
    x, y = at
    draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=ink, outline='white')
    draw.text((x, y), str(i + 1), font=brush.font(14), fill='white', anchor='mm')


def _arrow(draw, a, b, ink, both=False):
    draw.line((a, b), fill='white', width=5)
    draw.line((a, b), fill=ink, width=3)
    for (x, y), (p, q) in ((b, a), (a, b))[:1 + both]:
        far = max(1, ((x - p) ** 2 + (y - q) ** 2) ** .5)
        u, v = (x - p) / far * 8, (y - q) / far * 8
        draw.polygon(((x, y), (x - u - v * .6, y - v + u * .6), (x - u + v * .6, y - v - u * .6)), fill=ink, outline='white')
