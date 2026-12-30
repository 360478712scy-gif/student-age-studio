"""How the original would do it: who stands where, which face, which movement, what is given, when an event comes.

Every number was measured on the original's own events (tools/build_craft.py writes craft.json) or read from the game's
code. This module works on plain rows of EvtCfg, TalkCfg and OptionCfg and never asks the game; studio_craft.py makes the
two abilities of the AI tools out of it, suggest_staging and review_event.

  Stage, walk, follow        the stage of the game, line by line, on every way through an event
  faces, likely, express     the pictures a person really has; the face for a line or for a feeling
  arrange                    people, faces and movements for lines that have none
  staged, acted, chosen, given, timed   what the original would not do, as findings
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict, deque
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

ENTER, LEAVE, QUIET = (1001, 1002, 1003), (2001, 2002), (3006, 3007, 3012, 3013, 3014)
HOME, SIDE = {1: -800, 3: 0, 2: 800}, {1: '左', 2: '右', 3: '中'}
CLOSING = {1, 10, 11, 12, -11}
FEELINGS = {'平静': '默认、恢复、温和', '高兴': '开心、兴奋、大笑、激动', '微笑': '欣慰、浅笑', '惊讶': '疑惑、震惊、吃惊、慌张', '认真': '严肃、思考、坚定', '担心': '紧张、犹豫、不安、害怕、为难、无奈、叹气',
            '难过': '伤心、失落、委屈、沮丧、哭泣、苦笑', '害羞': '心动、喜欢、脸红', '生气': '愤怒、不满、恼火、咆哮、冷笑', '得意': '坏笑、俏皮、调皮、戏谑', '尴尬': '窘迫、心虚、无语'}
MEANS = {1: '高兴', 5: '高兴', 10: '微笑', 9: '得意', 11: '得意', 25: '得意', 2: '生气', 15: '生气', 17: '生气', 24: '生气', 18: '生气', 14: '难过', 3: '难过', 21: '难过', 27: '难过', 20: '难过', 4: '害羞', 6: '认真', 8: '惊讶', 7: '惊讶',
         12: '担心', 13: '担心', 23: '担心', 16: '尴尬', 26: '尴尬', 19: '尴尬', 0: '平静'}
OPPOSED = {'高兴': {'难过', '生气', '担心'}, '微笑': {'难过', '生气'}, '得意': {'难过', '担心'}, '难过': {'高兴', '得意', '微笑'}, '生气': {'高兴', '害羞', '微笑'}, '担心': {'高兴', '得意'}, '害羞': {'生气'}}


@lru_cache(1)
def data():
    out = json.loads(Path(__file__).with_name('craft.json').read_text('utf-8'))
    for part in out['model'].values():
        part['index'] = {f: i for i, f in enumerate(part['signs'])}
    for k in ('rounds', 'triggers', 'codes', 'places', 'persons', 'seasonTypes', 'seasonOrder', 'events', 'festivals'):
        out['times'][k] = {int(a): b for a, b in out['times'][k].items()}
    return out


def num(v, d=0):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else d


def ints(v):
    return [int(x) for x in v if isinstance(x, (int, float)) and not isinstance(x, bool)] if isinstance(v, list) else []


def acts(row):
    return [a for a in (row or {}).get('roles') or [] if isinstance(a, list) and len(a) > 1]


def rows(row, field):
    return [r for r in (row or {}).get(field) or [] if isinstance(r, list) and len(r) > 1 and all(isinstance(x, (int, float)) for x in r[:2])]


def ordered(moves):
    """The movements of one line in the order the game plays them. Its List.Sort lifts the entrance of a person before the other movements
    of that person and is not stable; scene.js, nativeRoleOrder, does the same for the preview."""
    a = list(moves)
    less = lambda x, y: 0 if int(x[0]) != int(y[0]) else -1 if int(x[1]) in ENTER else 1 if int(y[1]) in ENTER else 0

    def order(i, j):
        if i != j and less(a[i], a[j]) > 0:
            a[i], a[j] = a[j], a[i]

    def heap(lo, n):
        def down(i, count):
            d = a[lo + i - 1]
            while i <= count // 2:
                child = 2 * i
                child += child < count and less(a[lo + child - 1], a[lo + child]) < 0
                if less(d, a[lo + child - 1]) >= 0:
                    break
                a[lo + i - 1], i = a[lo + child - 1], child
            a[lo + i - 1] = d
        for i in range(n // 2, 0, -1):
            down(i, n)
        for i in range(n, 1, -1):
            a[lo], a[lo + i - 1] = a[lo + i - 1], a[lo]
            down(1, i - 1)

    def sort(lo, hi, depth):
        while hi > lo:
            n = hi - lo + 1
            if n <= 16:
                if n < 4:
                    [order(*p) for p in ([(lo, hi)] if n == 2 else [(lo, hi - 1), (lo, hi), (hi - 1, hi)])]
                    return
                for i in range(lo, hi):
                    t, j = a[i + 1], i
                    while j >= lo and less(t, a[j]) < 0:
                        a[j + 1] = a[j]
                        j -= 1
                    a[j + 1] = t
                return
            if not depth:
                return heap(lo, n)
            depth, mid = depth - 1, lo + (hi - lo) // 2
            [order(*p) for p in ((lo, mid), (lo, hi), (mid, hi))]
            pivot, a[mid], a[hi - 1] = a[mid], a[hi - 1], a[mid]
            left, right = lo, hi - 1
            while left < right:
                left += 1
                while left < hi and less(a[left], pivot) < 0:
                    left += 1
                right -= 1
                while right > lo and less(pivot, a[right]) < 0:
                    right -= 1
                if left >= right:
                    break
                a[left], a[right] = a[right], a[left]
            if left != hi - 1:
                a[left], a[hi - 1] = a[hi - 1], a[left]
            sort(left + 1, hi, depth)
            hi = left - 1
    sort(0, len(a) - 1, 2 * len(a).bit_length())
    return a


def words(row):
    return re.sub(r'<[^>]*>', '', str((row or {}).get('content') or '')).strip()


# ── the stage, as NewTalkView plays it (native-all.cs 83643-86834) ──
class Role:
    __slots__ = ('axis', 'aim', 'slot', 'x', 'y', 'face', 'pose', 'shadow', 'call', 'since', 'lit', 'placed', 'layer', 'turned', 'worn')

    def __init__(self, aim):
        self.axis, self.aim, self.slot, self.x, self.y, self.face, self.pose, self.shadow, self.call, self.since, self.lit, self.placed, self.layer, self.turned, self.worn = -1, aim, None, 0, 0, 1, 0, False, 0, 0, False, False, 1, False, None

    def key(self):
        return self.axis, self.slot, self.x, self.y, self.face, self.pose, self.shadow, self.call, self.worn


class Stage:
    """step(row) plays one line and tells what happened; the object is the stage after that line. `face` 1 looks left, -1 right."""
    moves = staticmethod(lambda who: True)  # whether somebody is a figure that moves by itself and not a still picture. Who knows the people here says so

    def __init__(self, bgs, bg=0):
        self.bgs, self.bg, self.cloth, self.wear, self.roles, self.slots = bgs, bg, None, {}, {}, {}
        self.side, self.cg, self.eyes, self.blur, self.tone, self.phone, self.n = 2, None, 0, False, None, None, 0
        # What `arrange` keeps on its way: {person with one picture, or None for anybody: (line, feeling)} the last time a feeling was shown; who has spoken in this
        # scene; {person: the line they have turned round on}; how many movements and faces the original would have had on the words so far that are not there yet.
        self.shown, self.said, self.away, self.owed = {}, set(), {}, dict.fromkeys(('narr', 'said', 'face', 'words'), .5)
        self.dress()

    def key(self):
        return self.bg, self.cloth, tuple(sorted(self.wear.items())), tuple(sorted((k, r.key()) for k, r in self.roles.items())), self.side, self.cg, self.eyes, self.blur, self.tone, self.phone and self.phone[0]

    def copy(self):
        bgs, self.bgs = self.bgs, None
        out = deepcopy(self)
        self.bgs = out.bgs = bgs
        return out

    def dress(self):
        """The clothes of everybody come from the first background with clothes and stay for the whole event."""
        if not self.cloth and self.n:
            self.cloth = tuple(ints((self.bgs.get(self.bg) or {}).get('cloth'))) or (0,)

    def outfit(self, who):
        """What somebody has on by order, or None for the usual clothes. `wear` lasts until the event is over: what a line has somebody come in, and what a figure that moves is given on the
        stage. A still picture that is given other clothes there forgets them (`worn`) when it leaves or the scene changes."""
        worn = self.roles[who].worn if who in self.roles else None
        return self.wear.get(who) if worn is None else worn

    def make(self, who):
        if who not in self.roles:
            self.roles[who] = r = Role(1 if self.side == 3 else self.side % 2 + 1)
            r.since = self.n
        return self.roles[who]

    def place(self, r, who, out=False):
        """UpdatePosRoles: frees the old place, takes the first free one on the wanted side."""
        if r.axis > 0 and r.axis in self.slots and who in self.slots[r.axis]:
            self.slots[r.axis][self.slots[r.axis].index(who)] = -1
        if r.aim == -1 or out and r.aim in (1, 2):
            return None
        row = self.slots.setdefault(r.aim, [])
        if -1 in row:
            n = row.index(-1)
            row[n] = who
        else:
            n = len(row)
            row.append(who)
        r.slot = n
        return HOME.get(r.aim, 0) + (0 if n == 0 else -(n + 1) // 2 * 300 if n % 2 else (n + 1) // 2 * 300)

    def do(self, who, code, p):
        """HelpCheckRoleAction and CheckRoleAction."""
        r, dx, dy = self.roles[who], 0, 0
        layer = r.layer
        if code in ENTER:
            r.aim = int(p[1]) if len(p) > 1 and p[1] else (r.axis if p or code != 1001 else r.aim)
            layer = int(p[0]) or layer if p else 1
        elif code == 2001:
            r.aim = int(p[0]) if p and int(p[0]) and int(p[0]) != r.axis else -1
        elif code == 2002:
            r.aim = -1
        elif code == 3004:
            dx, r.lit = num(p[0]) if p else 0, True
        elif code == 3008:
            dy, r.lit = num(p[0]) if p else 0, True
        elif code in (3005, 3007):                     # two turns on one line both start from the same side: it is turned once
            r.face, r.lit, r.turned = r.face if r.turned else -r.face, r.lit or code == 3005, True
        elif code in (3001, 3002, 3003):
            r.lit = True
        elif code == 3000:
            r.pose = int(p[0]) if p else 0
        elif code == 3006 and p:
            was, r.worn = self.outfit(who), int(p[0])
            if self.moves(who) and r.worn != was:
                self.wear[who] = r.worn
        elif code in (3012, 3013):
            r.shadow = code == 3012
        if r.axis != r.aim or r.layer != layer:        # another layer: the place is given back and the first free one taken
            x = self.place(r, who, code in LEAVE)
            r.axis, r.layer = r.aim, layer
            if x is not None:
                r.x, r.y = x, -850 if layer == -1 else 0
        r.placed = True
        r.x += dx
        r.y += dy

    def cuts(self, row):
        """What the background of a line does: new | same | hold | first, or None. Nobody leaves behind a picture."""
        bg = int(num((row or {}).get('bg')))
        if not words(row) or not (bg in (-1, -2) or bg != self.bg and bg in self.bgs):
            return None
        return 'behind' if self.cg else 'same' if bg == -1 else 'hold' if bg == -2 else 'new' if self.bg else 'first'

    def step(self, row):
        self.n += 1
        did = {'empty': not words(row), 'cut': self.cuts(row), 'before': {k: (r.axis, r.x, r.y, r.face) for k, r in self.roles.items()}, 'poses': {k: (r.pose, self.n - r.since) for k, r in self.roles.items()},
               'cleared': [], 'enter': [], 'move': [], 'leave': [], 'stray': [], 'ghost': [], 'error': None, 'was': self.bg, 'cg': self.cg, 'auto': [], 'on': {}, 'after': {}, 'hidden': []}
        if did['empty']:
            return did
        bg = int(num(row.get('bg')))
        if did['cut']:
            if did['cut'] not in ('behind', 'hold'):
                did['cleared'] = list(self.roles)
                self.roles, self.slots, self.side = {}, {}, 2
            if bg > 0:
                self.bg, self.blur, self.tone = bg, False, None
        self.dress()
        for r in self.roles.values():
            r.lit = r.turned = False
        who_says = ints(row.get('roleIds'))
        there, talking = set(self.roles), bool(who_says) and who_says != [-1]
        if not talking:
            self.side = 2
        else:
            for who in who_says:
                self.make(who).lit = True
        seq, listed, todo = ordered(acts(row)), set(), []
        for a in seq:
            who, code = int(a[0]), int(a[1])
            if code == 5001:
                did['paper'] = int(num(a[2])) if len(a) > 2 else 0
                continue
            if code in LEAVE and who not in self.roles:
                did['stray'].append((who, code))
                continue
            r = self.make(who)
            if code in ENTER:
                listed.add(who)
                if len(a) > 3:
                    r.aim = int(a[3])
            elif who not in there and code in QUIET:
                if code == 3007:
                    r.face, r.turned = -1, True        # how somebody comes in; written twice it is still turned once
                elif code == 3006:
                    self.wear[who] = int(num(a[2]))
                elif code in (3012, 3013):
                    r.shadow = code == 3012
                if who not in listed:
                    listed.add(who)
                    todo.append((who, 1001, [], False))
                continue
            todo.append((who, code, a[2:], True))
        if not seq:
            todo = [(who, 1001, [], False) for who in who_says if who != -1 and who not in there]
        did['auto'] = [w for w, c, p, given in todo if not given and c == 1001]
        for who in set(ints(row.get('highlights'))) & set(self.roles):
            self.roles[who].lit = True
        self.effect(row, did, todo)
        gone = []
        for who, code, p, given in todo:
            if who not in self.roles:
                continue
            r = self.roles[who]
            was, old = who in there, r.axis
            self.do(who, code, p)
            if code == 3000:
                r.since = self.n
            if code in ENTER:
                (did['move'] if was and old > 0 else did['enter']).append((who, 'side', old, r.axis) if was and old > 0 else (who, code, r.axis, r.x, len(p) > 3 and int(p[3]) or 0))
            elif code in LEAVE:
                did['leave'].append((who, code, old, int(p[0]) if code == 2001 and p else 0))
                gone.append(who)
            elif not was and old == -1 and r.axis > 0 and not any(e[0] == who for e in did['enter']):
                did['enter'].append((who, code, r.axis, r.x, 0))
        for who, r in self.roles.items():
            if not r.placed:                           # speaks on a line whose movements leave him out: stands at 0, belongs to no place
                did['ghost'].append(who)
                if r.axis == -1 and r.slot is None:
                    r.x, r.y = 0, 0
        if talking and who_says[0] in self.roles and not (did['cg'] or self.cg):  # behind a picture nobody moves the name plate, nor on the line that takes it away
            self.side = self.roles[who_says[0]].aim if self.roles[who_says[0]].aim > 0 else self.side
        did['on'] = {k: (r.axis, r.x, r.y, r.face, r.pose) for k, r in self.roles.items()}
        for who in gone:
            self.roles.pop(who, None)
            if talking and who in who_says:
                self.side = 2
        did['after'] = {k: (r.axis, r.x, r.y, r.face, r.pose) for k, r in self.roles.items()}
        did['hidden'] = [k for k, r in self.roles.items() if self.phone and not r.call]
        return did

    def effect(self, row, did, todo):
        e = row.get('screenEffect') or []
        if not e or not isinstance(e[0], (int, float)):
            return
        code = int(e[0])
        did['screen'] = [code, *[num(v) for v in e[1:]]]
        if code == 4002:
            self.blur = True
        elif code in (4009, 4010):
            self.tone = code
        elif code == 4003:
            self.blur, self.tone = False, None
        elif code == 4005:
            for r in self.roles.values():
                r.pose, r.since = int(num(e[1])) if len(e) > 1 else 0, self.n
        elif code == 4011:
            self.eyes = num(e[1]) if len(e) > 1 else 0
        elif code in (4015, 4016, 4019):
            self.cg = (code, *[int(num(v)) for v in e[1:3]])
        elif code == 4017:
            self.cg = None
        elif code == 4007 and ints(row.get('roleIds')):
            lights = ints(row.get('highlights'))
            key = lights[0] if lights else 0
            if key not in self.roles:
                did['error'] = f'call without {key} on stage'
                return
            for who in (*ints(row.get('roleIds')), *lights):
                if who in self.roles:
                    self.roles[who].call = 1
            r = self.roles[key]
            side, others = {1: 2, 2: 1}.get(r.aim) or {1: 2, 2: 1}.get(r.axis) or 2, [int(num(v)) for v in e[2:]]
            self.phone = (int(num(e[1])) if len(e) > 1 else 0, others, key)
            for who in others:
                q = self.make(who)
                q.call, q.axis, q.aim = 2, -1, side
                todo.append((who, 1001, [], True))
        elif code == 4008 and self.phone:
            for who in self.phone[1]:
                if who in self.roles:
                    r = self.roles.pop(who)
                    if r.axis in self.slots and who in self.slots[r.axis]:
                        self.slots[r.axis][self.slots[r.axis].index(who)] = -1
                    did['leave'].append((who, 4008, r.axis, 0))
                    todo[:] = [t for t in todo if t[0] != who]
            for r in self.roles.values():
                r.call = 0
            self.phone = None


def follow(row, options, girl=0):
    """The lines that can come next for one of the two protagonists: [(line, how)]."""
    pick = lambda v: (v[1] if girl and len(v) > 1 else v[0]) if v else 0
    opts, out = ints((row or {}).get('option')), []
    if opts:
        for o in opts:
            c = options.get(str(o)) or {}
            out += [(x, (how, o)) for x, how in ((pick(ints(c.get('talkId'))), 'option'), (pick(ints(c.get('talkId2'))), 'failed')) if x]
        return out
    on, off = pick(ints((row or {}).get('nextTalk'))), pick(ints((row or {}).get('nextTalk2')))
    return [*([(on, ('next', 0))] if on else []), *([(off, ('else', 0))] if off and off != on and (row.get('check') or row.get('miniGame')) else [])]


class Node:
    __slots__ = ('t', 'row', 'did', 'next', 'back', 'text', 'narr', 'who', 'code', 'par', 'phone', 'cg', 'eyes', 'blur', 'depth', 'wear', 'cloth', 'bg', 'how')


def walk(event, talks, options, bgs, girl=0, cap=5000, width=6, tale=None):
    """Every line on every way through an event, with the stage before and after it. With `tale` (sex → what can go together in this story)
    only ways that exist are gone: two versions of which one excludes the other never follow each other."""
    starts = [t for t in ints(event.get('talkId')) if t]
    if not starts:
        return []
    from studio_logic import Known
    net, me = tale(girl + 1) if tale else None, int(num(event.get('id')))
    known = Known(net, me, girl + 1, net.twice(me)[0]).begun() if net else None
    nodes, seen, todo, many = [], {}, deque([(starts[1] if girl and len(starts) > 1 else starts[0], Stage(bgs), None, ('start', 0), known)]), defaultdict(int)
    while todo and len(nodes) < cap:
        t, st, parent, how, known = todo.popleft()
        row = talks.get(str(t))
        if row is None:
            continue
        key = (t, st.key(), known and known.mark())
        if key in seen or many[t] >= width:
            if parent is not None and key in seen:
                parent.next.append(seen[key])
            continue
        many[t] += 1
        n = Node()
        n.t, n.row, n.did, n.next, n.back, n.depth, n.how = t, row, st.step(row), [], parent, parent.depth + 1 if parent else 0, how
        n.text, says = words(row), ints(row.get('roleIds'))
        n.who, n.narr = [x for x in says if x >= 0], says in ([-1], [])
        e = row.get('screenEffect') or []
        n.code, n.par = (int(num(e[0])), e[1:]) if e else (0, [])
        n.phone, n.cg, n.eyes, n.blur, n.bg, n.wear, n.cloth = st.phone, st.cg, st.eyes, st.blur, st.bg, dict(st.wear), st.cloth
        seen[key] = n
        nodes.append(n)
        if parent is not None:
            parent.next.append(n)
        after = [(x, way, on) for x, way in follow(row, options, girl) for on in [known and known.after(t, row, options, *way)] if known is None or on]
        for i, (x, way, on) in enumerate(after):
            todo.append((x, st.copy() if i < len(after) - 1 else st, n, way, on))
    return nodes


def ahead(node, n, stop=lambda x: False):
    """[(how many lines later, node)] on every way from here, up to n lines."""
    out, todo, seen = [], deque([(node, 0)]), set()
    while todo:
        x, d = todo.popleft()
        if d >= n:
            continue
        for k in x.next:
            if (id(k), d) in seen:
                continue
            seen.add((id(k), d))
            if not k.text:
                todo.append((k, d))
                continue
            out.append((d + 1, k))
            if not stop(k):
                todo.append((k, d + 1))
    return out


def before(node):
    p = node.back
    while p is not None and not p.text:
        p = p.back
    return p


# ── what a line shows ──
CUES = {
    '高兴': '笑|开心|高兴|兴奋|雀跃|欢呼|喜悦|惊喜|欣喜|快乐|哈哈|嘻嘻|嘿嘿|太好了|太棒了|好耶|耶！|眼睛一亮|眼前一亮|亮晶晶|满意|咧嘴|咧开嘴|激动|欣慰|满足|好啊|好呀|好哇|当然|没问题|谢谢你|恭喜|喜滋滋|喜上眉梢|自豪|骄傲|欢快|轻快|期待',
    '生气': '生气|愤怒|愤愤|怒|瞪了|瞪着|气鼓鼓|火大|咬牙切齿|吼|骂|气得|恼火|拍桌|可恶|混蛋|凭什么|够了|闭嘴|滚|太过分|讨厌|烦死|脸色一沉|黑着脸|不许|冷声|别碰',
    '难过': '难过|伤心|失落|沮丧|哭|泪|哽咽|低落|眼眶|眼圈|红了眼|垂头丧气|黯淡|黯然|苦涩|鼻子一酸|鼻头|抽泣|失望|遗憾|心疼|孤单|寂寞|再也|离开|去世|蔫|落寞|酸涩|难受|委屈',
    '害羞': '脸红|红了脸|脸一红|脸.{0,3}红|耳根|耳朵.{0,3}红|耳尖|害羞|羞|不好意思|脸颊|发烫|滚烫|红晕|心跳|怦怦|结结巴巴|移开视线|别过脸|别过头|扭捏|喜欢你|亲吻|吻|通红|牵手|牵住|十指|抱住|暧昧',
    '认真': '认真|严肃|坚定|郑重|皱眉|皱起眉|皱了皱眉|思考|沉思|思索|盯着|凝视|专注|深吸一口气|深呼吸|决定|想了想|沉默|其实|我觉得|打量|若有所思|仔细|冷静|分析|必须|一定要|正色|凝重|沉声|目光',
    '惊讶': '惊|愣|呆|瞪大|睁大|吓|震惊|愕|怔|诧异|不敢相信|难以置信|意外|突然|忽然|什么？|什么！|啊？|诶|欸|咦|哇|真的吗|真的假的|居然|竟然|怎么会|恍然大悟|懵|目瞪口呆|猛地|不会吧|怎么了|原来',
    '担心': '担心|担忧|犹豫|为难|尴尬|不安|紧张|忐忑|心虚|慌|焦急|着急|无奈|叹气|叹了口气|唉|愧疚|内疚|抱歉|对不起|怎么办|糟了|糟糕|害怕|小心翼翼|苦恼|支支吾吾|吞吞吐吐|没事吧|不会有事|忧|发愁|头疼|为什么',
    '坏笑': '坏笑|狡黠|得意|挑眉|挑了挑眉|调侃|逗|打趣|眨眨眼|眨了眨眼|神秘|捉弄|戏谑|俏皮|嬉皮笑脸|哼哼|调皮|猜猜|打赌|扬起下巴|自信|叉腰',
    '平静': '点头|点点头|点了点头|然后|接着|那我们|走吧|好的|嗯，|行，|再见|明天见|先|准备|来到|回到|开始|松了口气|放下心|释然|平静|恢复'}
CUE = {k: re.compile(v) for k, v in CUES.items()}
PAREN, TAG = re.compile(r'[（(]([^（）()]{1,12})[）)]'), re.compile(r'<[^>]*>')
SOUNDS = '啊哇唉哎诶欸呃嗯哼哈嘿嘻呜喂呀噢哦咦切嘛呢吧啦哟嘶呼呵嗷噗唔咳'
SCALE = {'s:': 2.2, 'n:': 2.6, 'a:': 1.0, 'r自:': .8, 'r旁:': .8, 'r他:': 1.2, 'd:': 1.6}


def directions(x):
    return PAREN.findall(x or '')


def body(x):
    return PAREN.sub('', TAG.sub('', x or ''))


def found(s):
    return [k for k, r in CUE.items() if r.search(s)]


def grams(s, pre, lo=2, hi=3):
    return {pre + run[i:i + n] for run in re.findall(r'[\u4e00-\u9fff]+', s) for n in range(lo, hi + 1) for i in range(len(run) - n + 1)}


def punct(s, pre):
    out, t = set(), re.sub(r'\s', '', s)
    b = t.count('！') + t.count('!')
    if b:
        out.add(pre + '！')
    if b >= 2:
        out.add(pre + '！！')
    if '？' in t or '?' in t:
        out.add(pre + '？')
    if re.search(r'[？?][！!]|[！!][？?]', t):
        out.add(pre + '？！')
    if '……' in t:
        out.add(pre + '……')
    if t.startswith('…'):
        out.add(pre + '^……')
    if '——' in t:
        out.add(pre + '——')
    if '~' in t or '～' in t:
        out.add(pre + '～')
    if re.search(r'([\u4e00-\u9fff])[、，…]+\1', t):
        out.add(pre + '结巴')
    e = re.sub(r'[”"』」）)]+$', '', t)
    if e:
        out.add(pre + '末' + (e[-1] if e[-1] in '。！？…～~—' else '无'))
    return out


def ending(x):
    """How somebody's words are said, as far as their end tells it: “！！” shouted, or a startled “？！”."""
    t = re.sub(r'[”"』」）)\s]+$', '', body(x))
    return '！！' if re.search('[？?][！!]|[！!][？?]|[！!].*[！!]$', t) else {'!': '！', '?': '？', '…': '……', '~': '～'}.get(t[-1:], t[-1:] if t[-1:] in ('！', '？', '～') else '')


def own(x):
    """The signs of somebody's own words."""
    x, out = TAG.sub('', x or ''), set()
    ds, s = directions(x), PAREN.sub('', x)
    for d in ds:
        out |= {'D:' + d} | grams(d, 'd:', 1, 2) | {'词说明:' + c for c in found(d)}
    if ds:
        out.add('有说明')
    out |= grams(s, 's:') | punct(s, 'p:') | {'i:' + c for c in SOUNDS if c in s} | {'词说:' + c for c in found(s)}
    h = re.sub(r'^[…\s“「]+', '', s)
    m = re.match(r'[\u4e00-\u9fff]{1,3}', h)
    if m:
        out |= {'^:' + m[0][:n] for n in range(1, len(m[0]) + 1)}
        if len(h) > len(m[0]) <= 2 and h[len(m[0])] in '，！？。…～~、':
            out.add('^,:' + m[0] + {'！': '!', '？': '?'}.get(h[len(m[0])], ''))
    m = re.search(r'([\u4e00-\u9fff]{1,2})[^\u4e00-\u9fff]*$', s)
    if m:
        out |= {'$:' + m[1], '$:' + m[1][-1]}
    n = len(re.sub(r'\W', '', s))
    out.add('长' + ('≤4' if n <= 4 else '≤10' if n <= 10 else '≤25' if n <= 25 else '≤50' if n <= 50 else '>50'))
    return out


def clauses(x, w, on, people):
    """The clauses of a narration that are about this person; one without a subject goes on about the last one."""
    mine, last, me = [], False, people.get(w) or {'names': [], 'gender': 0}
    alone = not any((people.get(v) or {}).get('gender') == me['gender'] for v in on if v not in (0, w))
    rest = [n for v in on if v != w and v in people for n in (people[v]['names'] if v else ['你'])]
    for c in re.split(r'[，。；！？…]+', PAREN.sub('', TAG.sub('', x or ''))):
        if not c.strip():
            continue
        hit = '你' in c if w == 0 else any(n in c for n in me['names']) or ('她' if me['gender'] == 2 else '他') in c and alone
        last = hit or last and not any(n in c for n in rest)
        if last:
            mine.append(c)
    return mine


SEES = re.compile('(.*?(?:看见|看到|发现|听见|听到|望见|瞧见|瞥见|只见)了?)(.+)')
KIN = '妈|爸|爷爷|奶奶|外公|外婆|哥|姐|弟|妹|姑|舅|叔|婶|伯|父|母|家人|同学|同桌|朋友|老师|们'  # “他哥哥弯下腰” is about somebody else
BODY = '手|头(?!发)|脚(?!步)|脸|眼|目光|视线|肩|身|嘴|拳|胳膊|臂|指|背|腿|膝|额|眉|耳|鼻|下巴|动作'  # “他的手” does what he does, “他的影子” and “他的脚步声” go their own way
THING = re.compile('(?:[一两几半]|好几|[这那](?=[^你我他她]))(?:枚|只|张|阵|条|颗|滴|辆|位|名|群|道|股|束|片|本|封|根|块|双|对|扇|盏|声|件|串|堆|排|团|缕|杯|碗|袋|盒|叠|辆|架|台|部|首|行|个(?!箭步|劲|人|激灵|踉跄|趔趄|转身|翻身))(?!不吭)')  # “一枚硬币从你肩后递了过来” is about the coin


def doing(x, w, on, people, last=None):
    """The clauses that say what this person does. Whoever a sentence begins with goes on doing until somebody else begins a clause:
    in “甲看了看乙，转身离开” it is 甲 who leaves, in “甲看见乙蹲下来” it is 乙 who crouches. `last`: who has just spoken, for a 她 that could be two people."""
    text, out = PAREN.sub('', TAG.sub('', x or '')), []
    called = {v: ['你'] if v == 0 else (people.get(v) or {}).get('names') or [] for v in {*on, w}}
    pronoun = lambda v: '她' if (people.get(v) or {}).get('gender') == 2 else '他'
    lead = None

    def named(head):
        """(who these words begin with, whether that is somebody or something of theirs that has no name here, the words behind)"""
        other = re.match(f'[你他她]的?(?={KIN})', head)
        head = head[other.end():] if other else head
        first, rest = next(((v, head[len(n):]) for v, names in called.items() for n in names if head.startswith(n)), (None, head[1:]))
        if first is None and not other and head[:1] in ('他', '她'):
            same = [v for v in called if v and pronoun(v) == head[0]]
            first = lead if lead in same else same[0] if len(same) == 1 else last if last in same else None
        if first is not None and re.match(f'的(?!{BODY})', rest):
            return None, True, rest
        return first, bool(other) and first is None, rest
    for sentence in re.split(r'[。！？!?…]+', text):
        begins = True
        for c in re.split(r'[，；,;：:]+', sentence):
            head = re.sub(r'^(?:这时|此时|随后|接着|然后|只见|说着|说完|突然|忽然|而|但|于是|原来|没想到)+', '', c.strip())
            if not head:
                continue
            seen = SEES.fullmatch(c)
            first, other, _ = named(head)
            lead = first if first is not None or other or begins or THING.match(head) else lead  # “你推开窗。麻雀蹲在电线上”: a new sentence without a known name is about something else
            begins = False
            if lead == w:
                out.append(seen[1] if seen else c)
            if seen:
                first, other, rest = named(seen[2])
                goes_on = first == 0 and re.match('们?(?:就|才|便|时|后|立刻|连忙|赶紧|马上)', rest)
                if first is not None and (goes_on or not rest.strip('们')):  # “他看见你就跑了过来”, “他看见你，咧了咧嘴”: it is he who goes on
                    out += [rest] if goes_on and lead == w else []
                    continue
                lead = first if first is not None or other else lead
                if first == w is not None:
                    out.append(seen[2])
    return out


def signs(line, w, *, people, prev=None, after=None, now=0, age=0, fresh=False, key='', lover=False):
    """What a line shows about one person. line, prev, after: {'who': [speakers], 'x': text, 'on': [people on stage]}; now is the
    face they have, age for how many lines."""
    who, on = line['who'], line.get('on') or [w]
    side_of = lambda q: '自' if w in q['who'] else '旁' if not q['who'] or q['who'] == [-1] else '他'
    side, out = side_of(line), set()
    if side == '自':
        out |= own(line['x'])
    elif side == '旁':
        m, s = '，'.join(clauses(line['x'], w, on, people)), body(line['x'])
        out |= {'写到'} | grams(m, 'n:') if m else {'没写到'}
        out |= {'词我:' + c for c in found(m)} | {'词全:' + c for c in found(s)} | grams(s, 'a:', 2, 2) | punct(s, 'P:')
    else:
        s = body(line['x'])
        out |= {'词他说:' + c for c in found(s)} | {'他说' + q for q in punct(s, '')} | grams(s, 'r他:', 2, 2)
    if after:
        s, by = body(after['x']), side_of(after)
        out.add('后' + by)
        if by == '自':
            out |= {'后自词:' + c for c in found(s)} | {'后自说明:' + c for d in directions(after['x']) for c in found(d)} | {'后自' + q for q in punct(s, '')}
        elif by == '旁':
            out |= {'后旁词:' + c for c in found('，'.join(clauses(after['x'], w, on, people)))}
        else:
            out |= {'后他词:' + c for c in found(s)}
    if prev:
        s, by = body(prev['x']), side_of(prev)
        out |= {'前' + by} | {'前' + by + '词:' + c for c in found(s)} | {'前' + by + q for q in punct(s, '')}
        if side != '他':
            out |= grams(s, 'r' + by + ':', 2, 2)
    out |= {'句:' + {'自': 'self', '旁': 'narr', '他': 'other'}[side], f'现:{now}', f'现{now}久{0 if age <= 1 else 1 if age <= 3 else 2 if age <= 6 else 3}', '人:' + key, f'人现:{key}{now}', '恋人' if lover else '非恋人', '常'}
    if fresh:
        out.add('刚登场')
    return out


def amounts(shown, index):
    """[(sign, amount)]: the words of one line share a fixed amount, so that long lines count no more than short ones."""
    by = {}
    for f in sorted(shown):
        i = index.get(f)
        if i is not None:
            by.setdefault(next((g for g in SCALE if f.startswith(g)), ''), []).append(i)
    return [(i, SCALE[g] / math.sqrt(max(len(v), 4)) if g else 1.0) for g, v in by.items() for i in v]


# ── faces ──
def person_key(w, stage='', sex=0):
    """The key of `faces`: the person and the school stage; the protagonist also by sex (0 male, 1 female)."""
    k = f"{w}{'' if w else 'mf'[sex or 0]}-{0 if stage == '小学' else 1}"
    return k if k in data()['faces']['people'] else f'{w}-1'


def faces(w, stage='', sex=0):
    """{number: how it looks} of the pictures the original has for this person, or None. Two numbers of one picture count once."""
    found_ = data()['faces']['people'].get(person_key(w, stage, sex))
    return {p['number']: p['look'] for p in found_['pictures']} if found_ else None


def same_face(w, stage='', sex=0):
    """{number: the number the original writes for that picture}; what is missing shows the default."""
    found_ = data()['faces']['people'].get(person_key(w, stage, sex))
    return {n: p['number'] for p in found_['pictures'] for n in (p['number'], *p.get('same', ()))} if found_ else {}


def feeling(word):
    """The feeling a word stands for, or None."""
    word = str(word or '').strip()
    return word if word in FEELINGS else next((k for k, v in FEELINGS.items() if word and word in v.split('、')), None)


def express(w, name, stage='', sex=0):
    """The number the original writes for this feeling of this person; 0 where it leaves the face alone, None for people without faces."""
    known = data()['faces']['people'].get(person_key(w, stage, sex))
    return None if not known else 0 if name == '平静' else known['feelings'].get(name, 0)


def likely(line, w, *, stage='', sex=0, lover=False, prev=None, after=None, now=0, age=0, fresh=False, people=None, top=3, key=None):
    """{'change': how often the original changes the face on such a line, 'back': the share of that which only returns to the default,
    'faces': [(number, how sure)…]}, or None for people without faces. `key` names somebody whose habits stand in."""
    d, key = data(), key or person_key(w, stage, sex)
    known = d['faces']['people'].get(key)
    if not known:
        return None
    shown = signs(line, w, people=people or NAMES(), prev=prev, after=after, now=now, age=age, fresh=fresh, key=key, lover=lover)
    part, can = d['model']['which'], {p['number'] for p in known['pictures']}
    row, classes = amounts(shown, part['index']), part['classes']
    score = [sum(a * part['weights'][i][c] for i, a in row) if n in can else -30.0 for c, n in enumerate(classes)]
    most = max(score)
    p = [math.exp(v - most) for v in score]
    whole = sum(p)
    p = [v / whole for v in p]
    order = sorted((c for c, n in enumerate(classes) if n in can and n not in (0, now)), key=lambda c: -p[c])[:top]
    side = 'self' if w in line['who'] else 'narr' if not line['who'] or line['who'] == [-1] else None
    change = .02
    if side:
        part = d['model']['when_' + side]
        change = 1 / (1 + math.exp(-sum(a * part['weights'][i] for i, a in amounts(shown, part['index']))))
    rest = sum(p[c] for c in range(len(classes)) if classes[c] not in (0, now)) or 1
    zero = p[classes.index(0)]
    return {'change': change, 'back': zero / (zero + rest) if now else 0, 'faces': [(classes[c], p[c] / rest) for c in order]}


@lru_cache(1)
def NAMES():
    return {int(k): v for k, v in data()['faces']['names'].items()}


@lru_cache(1)
def drawn():
    """The people whose face can change. Everybody else is one still picture in the original: the game shows the same, whatever number is
    written, and among 17 204 lines of theirs only 8 have a number."""
    return {int(re.match(r'\d+', k)[0]) for k in data()['faces']['people']}


# ── movements ──
# What a deed looks like on the stage, the first of these that can be done where people stand: 近 goes over to the other one, 给 the same when it is done to them, 退 steps back from
# where they look, 走 comes (近) or goes (远) by the words, 转 turns round, 看 turns to whoever is looked at, 坐 蹲 起 goes down and up again, 沉 is the little dip of somebody whose
# hands are busy, 晃 the shake of a fright or a blow. What is only a face, a laugh among them, has none. How often there is one at all was counted (`verbs` in craft.json).
FITS = {'转身': '转', '看向': '看', '点头': '沉', '鞠躬': '沉', '递东西': '近沉', '拿起接过': '给沉', '放下收起': '给沉', '翻看写字': '沉', '拍、戳、揉': '给沉', '挠头': '沉', '指': '沉', '举手': '沉', '挥手': '沉', '拥抱': '近沉', '拉手': '近沉', '伸手': '近沉', '搭肩': '近沉',
        '靠近': '近沉', '走动': '走', '跑': '走', '后退': '退沉', '躲开、松开': '退沉', '挡拦': '近沉', '坐下': '坐', '蹲下': '蹲', '起身': '起沉', '低头': '沉', '抬头': '沉', '跳': '沉', '碰撞摔倒': '晃', '发抖': '晃', '吓一跳': '晃沉', '拍桌跺脚': '晃沉', '叹气': '沉', '瞪': '沉', '深呼吸': '沉', '鼓掌欢呼': '沉'}
KIND_OF = {**dict.fromkeys('近给退远走', '移'), **dict.fromkeys('坐蹲起', '竖'), '转': '转', '看': '转', '沉': '沉', '晃': '晃'}  # what `verbs` counts them as
NEARER = re.compile('[过回进出上下]来|[向朝往到][^，。]{0,4}[你他她]|跟前|面前|身[边旁侧后]|凑|近|上前|跟[着上在]')
BACK = re.compile('回头|回过[头身]|转[过了]?[身头]来')  # back to where the others are: who looks at them already stays as he is in 40 of 70 lines, who does not turns in 61 of 79
NOT = re.compile('(?:没有?再?|不再?|别|未|不肯|没能)$')


def deeds(clauses, side):
    """[(how often the original moves somebody who does nothing but this, the class of the verb, the clause)], the likeliest first. `side`: said or narr."""
    out = {}
    for c in clauses:
        for name, v in data()['verbs'].items():
            if name not in out and v[side].get('n', 0) >= 12 and any(not NOT.search(c[max(0, m.start() - 3):m.start()]) for m in re.finditer(v['words'], c)):
                out[name] = (v[side]['any'], name, c)
    return sorted(out.values(), reverse=True)


def performed(w, name, clause, text, at, people, side='narr'):
    """The movement for a deed of somebody on the stage, or None when there would be nothing to see. `at`: {person: (x, y, which way they look: 1 left, -1 right)}. Of what
    could be done only what the original has on one such line in ten: nobody bobs on a sigh, a lowered head or a nod somebody mentions. `side`: said or narr."""
    if w not in at:
        return None
    seen = data()['verbs'][name][side]
    (x, y, face), others = at[w], [k for k in at if k != w]
    near = min(others, key=lambda k: abs(at[k][0] - x), default=None)
    gap = at[near][0] - x if near is not None else 0
    named = lambda k: k == 0 and '你' in clause or any(n in clause for n in (people.get(k) or {}).get('names') or ())
    for g in [g for g in FITS.get(name, '') if seen.get(KIND_OF[g], 0) >= .1 * seen.get('n', 0)]:
        g = ('近' if NEARER.search(clause) and others else '远') if g == '走' else '近' if g == '给' and (any(map(named, others)) or re.search('[^他她][他她](?!们)', clause)) else g
        if g == '近' and abs(gap) > 400:
            return [w, 3004, (300 if abs(gap) >= 700 else 200 if abs(gap) >= 500 else 100) * (1 if gap > 0 else -1), 0]
        if g in '远退':
            step = 100 * face if g == '退' else (-100 if gap > 0 else 100) if others else -200 * face  # alone they go where they look
            if abs(x + step) <= 1000:
                return [w, 3004, step, 0]
        if g == '转' and not (gap and BACK.search(clause) and (1 if gap < 0 else -1) == face) and turns(text, w, {k: (v[0], v[2]) for k, v in at.items()}, people):
            return [w, 3005, 0]
        if g == '看' and any(named(k) and (1 if at[k][0] < x else -1) != face for k in others):
            return [w, 3005, 0]
        if g in '坐蹲' and y >= 0:
            return [w, 3008, -100 if g == '坐' else -150, 0]
        if g == '起' and y < 0:
            return [w, 3008, -y, 0]
        if g == '沉':
            return [w, 3001, 1, 0, 5 if name in ('鞠躬', '跳') else 0]
        if g == '晃':
            return [w, 3002, .4, 0]
    return None


# The game has one movement (3001) for a jump, a nod and a bow: somebody sinks by so many times ten units and comes up again. 0 and 1 are the same there. Of these three the tools and
# the director of the window write the numbers below; the original writes [1, 0, 0] for all of them.
BOBS = {'点头': [1, 0, 1], '鞠躬': [1, 0, 15]}


def bobbed(row):
    """点头 or 鞠躬 when the words of a line say so: all that is told, but of what somebody says only what stands in brackets."""
    text = words(row or {})
    if ints((row or {}).get('roleIds')) not in ([], [-1]):
        text = '，'.join(re.findall(r'[（(]([^（）()]*)[）)]', text))
    return next((name for name in ('鞠躬', '点头') if re.search(data()['verbs'][name]['words'], text)), None)


# ── who is there ──
COME = re.compile(r'(?:走了?(?:过|进|上|出|回)?来|跑了?(?:过|进|上|出|回)?来|赶(?:了)?(?:过)?来|冲了?(?:过|进|上|出)来|凑了?(?:过|上)来|围了?(?:过|上)来|迎了?(?:过|上)来|走进|推门|推开门|出现|回来|现身|冒了?出来|钻了?出来|探出|来到|到来|传来|响起|身后|背后|忽然|突然|打断)')
CAME = r'(?:走了?(?:过|进|上|出|回)?来|跑了?(?:过|进|上|出|回)?来|赶(?:了)?(?:过)?来|冲了?(?:过|进|上|出)来|凑了?(?:过|上)来|围了?(?:过|上)来|迎了?(?:过|上)来|走进|推门|推开门|出现在|回来了|现身|冒了?出来|钻了?出来|探出|来到你)'
# Words with which somebody goes off the stage, and what only looks like it. Of the narrations of the original with one of them 5 of 6 take the person off on this line or the next, or change the
# picture; of 转身 with any verb behind it (转身写下、转身走到黑板前) 3 of 5, of 往外走 2 of 11, of 挤出 (一个笑容、一句话) hardly any.
GONE = r'(?:走了出去|走远|跑远|跑开了|跑了出去|离去|扬长而去|先走了|走开了|消失在|夺门而出|跑走了|走掉)'
SOME = '(?:一|两|三|几|半|好几|满|个|点|些|许多|不少)'  # “跑出一身汗”, “走出两步”
LEFT = re.compile('|'.join((GONE, '(?<![带拉拿叫赶])(?:走|跑|溜|离开|撤|闪|滚|散)了$', '(?<![探伸露看望送迎])出了?(?:家|房|院|店|后|前|大)?门(?:去|外)?了?$|[走跑冲溜钻赶奔]了?出去$|出去了$',
                            '(?:回|进)了?(?:自己的?|[他她]的?)?(?:房间?|里?屋里?|卧室|厨房|书房|洗手间|厕所|浴室|后厨|办公室)里?去?了?$',
                            '转身(?:[就便又也]|[慢快匆急默悄独][^，。]{0,3}?地?|小|大步|径直|直接|头也不回地?){0,2}(?:[走跑](?![到向近上过])|离开|溜|逃|[进回]了?(?!到?座位|[头身过想答忆应报])|[走跑]?[出进]了?(?![^，。]{0,2}' + SOME + ')|[上下]了?[楼车船])',
                            '头也不回地?[^，。坐站写看说答应道问]{0,4}[走跑离去冲奔出进上下钻逃]|头也不回$', '告辞|告别(?!的|[^，。]{0,4}[那时])|道别|挥手再见',
                            '被[^，。]{0,8}[拉拖拽带叫喊架扶接](?:走|出去|[进回](?!了?(?:现实|思绪|神|怀|座位|来)))', '[走跑冲溜滑骑飘踱晃挪逃](?!不)[^，。]{0,3}[开远掉](?:了|$)(?!' + SOME + ')',
                            '[走跑冲溜钻奔追滑骑踱晃挪逃退]了?出(?:去|了(?!' + SOME + ')|(?!了?' + SOME + ')[^，。来]{1,6}$)|挤出了?[^，。]{0,3}(?:人群|人堆|人流|队伍|门|教室|车)',
                            '(?<![憋收缩咽吞塞放推送退抽拿坐躺转扭翻挂别插盖叠折贴靠摆搬装扔丢递搁拧锁合])回(?:家|宿舍|教室|班里|班上|学校|老家)?去了$|(?<!到)回(?:家|宿舍|教室|学校)了?$|[走跑冲溜赶奔][^，。]{0,6}去了$',
                            '(?:朝|往|向)(?:门?外|校外|楼[上下]|山下|远处|大门|校门|门口|车站)[^，。]{0,3}[走跑冲奔]去$|[走跑钻挤溜混][进入]了?[^，。]{0,3}(?:人群|人流|人海|夜色|黑暗|雨里|雨中|雾)', '一溜儿?烟|扬长|逃之夭夭|落荒',
                            '离开(?!了?你|过|了?(?:自己的?)?(?:座位|位子|位置|沙发|床|椅子|凳子|桌边|窗边|黑板|琴键|画面))', '[上进]了?[^，。你]{0,4}(?:车|船|巴士|校门)了?$')))
HERE = re.compile('(?:没有?|不(?:想|愿意?|肯|敢|能|会|让|准|许|再|急着?|忍心?|打算|舍得)?|未|舍不得|别|作势|就要|正要|刚要|快要|马上要|即将|打发|[看望]着|目送|等)(?<!头也不)[^，。地]{0,4}(?:离开|走|跑|回|出)|'
                  '(?:目光|眼神|视线|眼睛|手指?|身子|嘴唇)[^，。]{0,6}离开|跟着[^，。]{0,6}进了?')  # not gone, about to go, or only a look that wanders
STOPS = re.compile('停(?:下|住)|回过?[头身]|(?:折|走|跑|又)了?回|转过身|来到|走来|[朝冲对向]你|看着你|[站坐蹲]在')  # said behind it: “走出两步，又停了下来”
PARTED = re.compile('(?:[客来]人|亲戚|[他她]们|大家|众人|人群|其他人|别人|家长|同学们?|[两三四五几]人|俩)[^，。]{0,6}(?:走后|走了|离开|散去|散了|告辞|回去了|走光|走远)|送走了?')  # somebody has gone, and it does not say who
WALKS = re.compile('走(?!廊|神|运|红|漏|私|调|样|眼|失)|跑|冲(?!动)|赶|奔')
COUNTED = re.compile('[三四五六七八九十几]个?人|们[三四五六七八九十几]个?|大家|所有人|众人|一行人|齐[声刷齐]')  # three and more of them are still there
GROUP = re.compile(r'你们|大家|同学们|一行人|众人|三人|两人|俩|一起|全班|一家')
FOUND = '找到|遇见|遇到|碰见|碰到|撞见|偶遇'  # nobody stands there before they are found. With 看见 and 发现, of 136 who had not spoken yet 105 come in on that line
FAMILY, TABLE = (1, 5, 338), re.compile('饭|餐桌|桌上|围坐|吃|夹菜|端上|电视|沙发')  # whoever sits at home is there from the beginning
LATER = re.compile(r'^[（(“]?.{0,4}?(第二天|次日|隔天|翌日|几天后|几日后|数日后|一周后|过了几天|过了几日|两天后|三天后|一个月后|几周后|几个月后)')


def present(lines, w, names, carried=(), main=None, opening=False):
    """(when they first speak, the signs that they are there from the first line of the scene)."""
    calls = names.get(w, ()) if w else ('你',)
    men = lambda t: any(x in t for x in calls)
    come = lambda t: any(COME.search(t[m.start():m.end() + 14]) for x in calls for m in re.finditer(re.escape(x), t))
    n = next(i for i, l in enumerate(lines) if w in l['who'])
    a, way = lines[0], lines[1:n]
    nar = [l for l in way if l['who'] in ([-1], []) and men(l['x'])]
    last = way[-1]['x'] if way and way[-1]['who'] in ([-1], []) else ''
    m0 = a['who'] in ([-1], []) and men(a['x'])
    return n, [1, w == 0, m0, m0 and come(a['x']), bool(GROUP.search(a['x'])), n == 1, n == 2, 3 <= n <= 4, 5 <= n <= 9, n >= 10, a['who'] not in ([-1], []), w in carried, w == main,
               bool(nar) and w != 0, any(come(l['x']) for l in nar) and w != 0, bool(COME.search(last)) and w != 0, opening,
               w in FAMILY, w in FAMILY and bool(TABLE.search(a['x'])), w in FAMILY and any(come(l['x']) for l in nar)]


def scene(lines, names, *, carried=(), main=None, opening=False, lover=False):
    """[(line, person, side, how sure)] for the lines of one scene in order: who is there when it begins, who comes later, and on
    which side. Two who are close stand together in the middle, two others one in the middle and one at the side. The
    protagonist is there without a word when the narrator says 你 or has just been on stage."""
    people, first, late = list(dict.fromkeys(w for l in lines for w in l['who'] if w >= 0)), [], []
    pair = [0, *[w for w in people if w][:1]]  # “你把伞往她那边偏了偏”: both are there from the first word, and close together
    close = len(pair) == 2 and lines[0]['who'] in ([-1], []) and bool(together(lines[0]['x'], pair, {w: {'names': names.get(w, ())} for w in pair}))
    for w in people:
        n, f = present(lines, w, names, carried, main, opening)
        p = 1 if n == 0 or close and w in pair else 1 / (1 + math.exp(-sum(a * b for a, b in zip(data()['present'], f))))
        calls = names.get(w, ()) if w else ('你',)
        told = [i for i in range(1, n) if lines[i]['who'] in ([-1], []) and any(x in lines[i]['x'] for x in calls)]
        if w and lines[n].get('chosen') and not any(x in l['x'] for l in lines[:n] for x in calls):  # known to one answer only: 53 of 75 come behind the question
            p = min(p, .4)
        met = next((i for i in told if w and p < 1 and any(re.search(f'(?:{FOUND}|看见|发现)了?[^，。]{{0,8}}{re.escape(x)}', lines[i]['x']) for x in calls)), None)
        if p >= .5 and met is None:
            first.append((w, p))
            continue
        late.append((w, met if met is not None else next((i for i in told if COME.search(lines[i]['x']) or i == n - 1), n), max(p, 1 - p)))
    if 0 not in people and lines[0]['who'] in ([-1], []) and ('你' in lines[0]['x'] or 0 in carried and (not people or any('你' in l['x'] for l in lines[1:3] if l['who'] in ([-1], [])))):
        first.insert(0, (0, .9 if 0 in carried else .6))
    there, out = {}, []
    order = [w for w, _ in first]
    if len(order) == 1:
        sides = [3]  # and whoever comes takes a side: 426 of 926 who came in to one other person ended up 800 away, 202 at the other end of the stage
    elif len(order) == 2:
        sides = [3, 3] if lover or close else [2 if w == 0 else 3 for w in order] if 0 in order else [3, 2]
    else:
        rest = iter([1, 3, 2, 1, 3, 2] * (len(order) // 6 + 1))
        sides = [2 if w == 0 else next(rest) for w in order]
    for (w, p), s in zip(first, sides):
        there[w] = s
        out.append((0, w, s, p))
    for w, at, p in sorted(late, key=lambda x: x[1]):
        there[w] = empty(there)
        out.append((at, w, there[w], p))
    return out


def empty(taken):
    """The side for somebody who comes in, given {person: side}: opposite the one who is there, the empty place of two. Whoever stands in the
    middle looks to the left until something turns them, and somebody who comes from there does not come up behind them."""
    t = Counter(taken.values())
    if not t:
        return 3
    return next((a for a in ((2, 3, 1) if 1 in t else (1, 3, 2)) if not t[a]), 2)


def at_hour(b, late):
    """The picture of a place at a time of day: 1 day, 2 evening, 3 night. Mostly the last digit says it; where it does not, craft.json has
    the numbers by their names."""
    hours = data().get('hours', {}).get(str(b // 10))
    return hours[late - 1] or b if hours else b // 10 * 10 + late if b > 200000 and b % 10 == 1 else b


LIKE = {'江边': '河边', '河堤': '河边', '岸边': '河边', '码头': '河边', '马路': '街上', '巷口': '巷子', '胡同': '巷子', '被窝': '床上', '枕头': '床上', '枕边': '床上', '饭桌': '餐桌', '抽屉': '课桌', '前排': '座位', '后排': '座位', '终点线': '跑道', '学校': '课间', '校园': '课间', '房门': '房间'}  # words the original has too seldom to be measured, and where they lead


GOES = '来到|回到|走进|走到|赶到|跑到|到了|进了|推开|敲开|[扶送带背拉抬推抱搀领爬骑冲溜逛绕]到|[冲跑]进'  # with a place behind it more than half of such narrations change the picture, two thirds of 送到 and 扶到


def ground(text, moved=False, place=0):
    """Backgrounds for a scene that opens with these words, the likeliest first. `moved`: only when the words say that somebody has
    gone there. Without a place in the words, what is usually seen where such things happen; else what an event at this `place` of the map begins with."""
    if moved:
        m = re.search(f'(?:{GOES})(.{{1,14}})', text)
        text_ = m[1] if m else ''
    else:
        m = re.search('(?:来到|回到|走进|在)(.{1,14})', text)
        text_ = m[1] if m and any(w in m[1] for w in data()['grounds']) else text
    found = lambda some, text: next((w for _, _, w in sorted((text.find(w), -len(w), w) for w in some if w in text)), None)
    places, near = data()['grounds'], data().get('near', {})
    hit = found([*places, *(w for w, to in LIKE.items() if to in places)], text_)
    some = places.get(LIKE.get(hit, hit))
    if not some and not moved:
        hit = found([*near, *(w for w, to in LIKE.items() if to in near)], text)
        some = near.get(LIKE.get(hit, hit)) or data().get('maps', {}).get(str(place))
    return list(dict.fromkeys(at_hour(b, hour(text)) for b in some or ()))


def hour(text):
    """The time of day the words name: 1 day, 2 evening, 3 night."""
    return 3 if re.search('半夜|深夜|凌晨|夜里', text) else 2 if re.search('傍晚|夕阳|黄昏|放学|晚霞|日落', text) else 3 if re.search('夜|晚上|月光|月亮|星空|路灯', text) else 1


HOMES = {3: 109, 101: 203481, 102: 203441, 103: 203561, 104: 203021, 105: 203101, 201: 203361, 202: 203252, 203: 203261, 204: 203541, 338: 203181}  # the rooms the original shows behind them when they telephone


def whereabouts(text, near=''):
    """The background behind somebody who telephones from outside, by their own words and what is heard behind them; None when nothing says
    that they are not at home. `near`: the words around the call, for the time of day."""
    if not re.search('街|马路|路边|路上|车站|公交|站台|公园|老城区|巷子?里|桥|河边|江边|海边|风声|车声|车鸣|喇叭|外面|外头|离家出走|网吧|医院|学校', text or ''):
        return None
    late = 3 if re.search('夜|晚上|凌晨|路灯|半夜|睡', near + text) else 2 if re.search('傍晚|夕阳|黄昏|放学', near + text) else 1
    return at_hour(next((b for word, b in (('老城区', 204211), ('车站|公交|站台', 204101), ('公园', 204021), ('河边|江边|桥', 203051), ('巷', 203011), ('网吧', 205221), ('学校', 202051)) if re.search(word, text)), 204041), late)


CLOSE = re.compile('并排|并肩|紧挨|挨着|依偎|搂住|抱住|拥抱|十指|共撑|同撑|(?:撑|打)[着起开]?(?:同)?一把伞|伞[往朝向][^，。]{0,4}[偏倾挪靠]|[靠贴枕]在[你他她]的?(?:肩|怀|身上)|坐[在到][你他她]的?(?:身边|身旁|旁边)|在[你他她]的?(?:身边|身旁|旁边)坐|牵[着起住了](?:[你他她]|彼此)|[拉握牵][着起住过][你他她]的手')
LEAVING = re.compile('^(?:（[^）]*）)?(?:好[，。！]?)?(?:那)?(?:我们|咱们|咱|快)?走(?:吧|啦|咯|，|！|。)|我送你(?:回|到|去)|跟我(?:来|走)|^出发')  # said before people go somewhere: of 186 such scenes that went on, 112 had another picture within three lines
UNREAL = re.compile('想|要是|如果|仿佛|好像|似的|没有|没能|不能|不敢|恨不得|打算|准备|差点|正要')
OFF = re.compile('(?:扎进|冲进|钻进|跑进|消失在)了?[^，。]{0,3}(?:雨|夜色|人群|人流|黑暗)|跑开了|跑远了|夺门而出|落荒而逃|(?:转身|扭头|拔腿|撒腿|头也不回地?)[就便]?(?:跑|走|离开|跑开|走开|离去)了?$')
LOW = re.compile('蹲[在着坐下]|(?:缩|蜷)缩?[在成进][^，。]{0,4}(?:角落?|一团|墙[角根边]?|地上|底下|下面)|抱着膝盖|抱膝|抱住膝盖|埋[在进到]了?膝|瘫坐|跌坐|靠着墙坐|坐在(?:地上|台阶|石阶|墙[角边根]|草地|沙滩|路边|楼梯|石头|花坛)(?!.{0,2}[椅沙])')  # “缩着脖子” walks on: of 72 lines with 缩 the original puts somebody down on 5
MEANT = re.compile('[你他她]|^(?:一个人|整个人|[^，]{0,5}[地着]|[就便又也还都正直]|慢慢|默默|直接|顺势|干脆|赶紧|连忙|立刻|立即|只好|索性|重新|再次|缓缓|轻轻|随手|一屁股|两腿|双腿|身子|腿一软|[往在把跟][^，]{1,8})*$')  # nobody else's name before the verb
LOOKS = re.compile('看|望|瞪|盯|瞥|瞄|瞧|对视|凝视')
OTHERS = re.compile('你们|两人|俩|彼此|互相')


def together(text, on, people):
    """The words with which a narration puts the two people on stage side by side: under one umbrella, arm in arm, on one bench. On 174
    of 194 such lines of the original they stand at most 650 apart, on two the whole stage."""
    if len(on) != 2 or not CLOSE.search(text or ''):
        return ''
    mine = doing(text, 0, on, people) if 0 in on else []
    named = lambda c: '他' in c or '她' in c or any(n in c for w in on if w for n in (people.get(w) or {}).get('names') or ())
    return next((c for c in re.split('[，。；！？…]+', body(text)) if CLOSE.search(c) and not UNREAL.search(c) and (OTHERS.search(c) or ('你' in c or c in mine) and named(c))), '')


def beside(close, w, k, gap, down=()):
    """The movements for words that put two people side by side: w goes over to k, `gap` away, and whoever sits down sits down. `down`: who does already."""
    moves = [[w, 3004, gap - (300 if gap > 0 else -300), 0]] if abs(gap) >= 700 else []
    sit = (w, k) if '坐' in close and OTHERS.search(close) else (w,) if '坐' in close else ()
    return moves + [[v, 3008, -100, .5 if moves else 0] for v in sit if v not in down]


def off(text, on, people):
    """Whether the protagonist runs away from everybody else in a narration."""
    return any(OFF.search(c) and not re.search('和|跟|带|拉|牵|们|一起|一同|俩', c) and not UNREAL.search(c) for c in doing(text or '', 0, on, people))


def low(text, on, people):
    """{person: how far down} for those who crouch, hug their knees or sit on the ground in a narration. In “你看见甲缩在墙角” it is 甲, whose
    name stands nearest before the words. Of 28 who come in like that 16 are put down on the same line."""
    out, whole, theirs = {}, body(text), {c: w for w in on for c in doing(text or '', w, on, people)}
    last = lambda part, some: max(((part.rfind(n), k) for k in some for n in (['你'] if k == 0 else (people.get(k) or {}).get('names') or ()) if n in part), default=(0, None))[1]
    for c in [p for c in re.split('[，；,;：:。！？!?…]+', whole) for m in [SEES.fullmatch(c)] for p in (m.groups() if m else (c,))]:
        m = LOW.search(c)
        if not m or re.search('身影|有人', c[:m.start()]):
            continue
        pronoun = next(iter(re.findall(f'([他她])(?!的?(?:{KIN}))', c[:m.start()])), '')
        them = [k for k in on if k and pronoun and (people.get(k) or {}).get('gender') in ({'她': 2, '他': 1}[pronoun], None)]
        behind = re.match('[^，]{0,14}的', c[m.end():])
        who = last(c[m.end():], [k for k in on if k]) if behind else last(c[:m.start()], on)
        if who is None or pronoun and not who:
            who = last(whole[:whole.find(c)], them) or (them[0] if len(them) == 1 else None) if pronoun else theirs.get(c) if not behind and MEANT.search(c[:m.start()]) else None
        if who is not None:
            out[who] = -150 if re.search('蹲|缩|蜷|膝', c) else -100
    return out


def turns(text, w, at, people):
    """Whether “turns round” in a narration asks for a movement: not when somebody turns to look at a person they face already. `at`:
    {person: (x, which way they look: 1 left, -1 right)}."""
    said = '，'.join(c for c in doing(text, w, list(at), people) if LOOKS.search(c))
    if re.search('转过身去|离开|走开|跑|背过|别过|移开|不看|不让', said):
        return True
    seen = [k for k in at if k != w and (('你' in said) if k == 0 else any(n in said for n in (people.get(k) or {}).get('names') or ()))]
    return not (said and len(seen) == 1 and w in at and (1 if at[seen[0]][0] < at[w][0] else -1) == at[w][1])


def subject(text, pattern, people, names):
    """The person whose name stands directly before these words."""
    for w in people:
        for name in names.get(w, ()):
            for m in re.finditer(re.escape(name) + r'([^，。！？：“”、]{0,10}?)' + pattern, text):
                if '你' not in m[1] and '和' not in m[1] and not m[1].startswith('的'):
                    return w
    return None


def leavers(text, some, people, last=None):
    """Whoever goes away in a narration while the protagonist stays, with those they take along: “甲带着乙走了”. Not who is left: “只留下你和乙”."""
    out = []
    for w in some:
        own = doing(text or '', w, [0, *some], people, last) if w else []
        at = [n for n, c in enumerate(own) if LEFT.search(c) and not UNREAL.search(c) and not HERE.search(c) and not re.search('你们|[将把送接请叫领扶]你|[跟和陪拉带拽拖扯领扶]着?你|一起|一同|有人|若|^[让叫请等]|目送|不肯|不走', c)]
        if at and not any(STOPS.search(c) for c in own[at[-1] + 1:]):
            near = [c for c in own[max(0, at[0] - 1):at[-1] + 1] if not re.search('[留剩撇丢抛]下?', c)]
            out += [w, *[v for v in some if v not in (0, w) and any(re.search(f'(?<!你)[带拉领扶牵拽拎抱背推和跟同][着上起了]?(?:[^，。]{{0,5}}的)?{re.escape(n)}', c) for c in near for n in (people.get(v) or {}).get('names') or ())]]
    return list(dict.fromkeys(out))


GOING = re.compile('离开(?!了?你)|离去|走[出远开]|走进了?[^，。]{0,4}(?:雨|雾|夜|人群|黑暗|暮色)|[走跑奔冲]向[^，。你他她]{0,6}(?:口|门|楼|家|车|站|船|校|教室|宿舍|操场|远处)|走了出去|往外[走跑冲]|(?:出了?[^，。]{0,3}门|[上下]了?楼|回了?家)(?![时的前后里口梯道])|(?<![憋收缩咽吞塞放推送退抽拿坐躺])回去|[往向朝][^，。]{1,9}(?:走(?!廊)|[跑去赶奔冲])|奔去|赶去|赶往|跑去|走去|逃[离出走跑]|出发|动身|启程|踏上|告别|道别|分别|分开|分头|散去|散开|跟上|跟着[^，。]{0,8}[走离出去]|冲[出下]|跑[出开掉下远]|溜[走出了]|撤|拐[进出]|回到?了?(?:家|宿舍|教室|座位)|放学回|上了?车|骑上?车')
QUIETLY = re.compile('回[^，。]{0,4}去了|告辞|[道告]别')  # that somebody has gone, not how they walk off
ALL_OF_THEM = re.compile('你们|两人|俩|一行人|众人|大家|三人|(?:一起|一同|结伴)')


def goers(text, on, people, last=None):
    """Whoever goes in the narration a scene ends with, the protagonist too, and those they take along. Where the words say it the original sends off half of
    them on that very line, five of six sliding out, though the new background would clear the stage by itself."""
    out = {w for w in on for c in doing(text or '', w, on, people, last) if GOING.search(c) and not UNREAL.search(c)}
    for c in re.split('[，。；！？…]+', body(text)):
        if GOING.search(c) and not UNREAL.search(c):
            out |= set(on) if ALL_OF_THEM.search(c) else {v for v in on if v and out and any(re.search(f'[带拉领扶牵拽拎抱背推和跟同送][着上起了]?(?:[^，。]{{0,5}}的)?{re.escape(n)}', body(text)) for n in (people.get(v) or {}).get('names') or ())}
    led = re.search('[带拉领扶牵拽背搀][着上起了到]?([他她])|把([他她])(?:的[^，。]{1,4})?[^，。]{0,2}[架扶背抱搀拉带]', text or '')  # “你把他的胳膊架到肩上，往教学楼走”: both go
    out |= {v for v in on if led and v and 0 in out and (led[1] or led[2]) == ('她' if (people.get(v) or {}).get('gender') == 2 else '他')} if len(on) == 2 else set()
    return [w for w in on if w in out]


COMING = re.compile('(?:走(?!廊)|[跑冲赶奔追跟凑围迎踱迈挤钻闯窜溜闪拐绕穿骑爬滑飞扑跳])[^，。]{0,4}[来到进入回向往上下出过去]|来到|回到|回了|到了|进了|[进出过回上下]来|赶到|出现|现身|推门|推开|敲[门开]|探出|钻|闯|走(?!廊|神|运|红|漏|私|调|样|眼|失)|跑|冲(?!动)|赶|奔|追|跟[上着在]|带着|领着|拉着|拽|出门|出发|上学|到校|回家|离开|登|踏|迎|凑')
STAYING = re.compile('坐|站|躺|睡|趴|靠[在着]|蹲|等[着在了]|守|[托支枕]着|撑着(?!伞)|早就|早已|已经|倚|待在|留在|剩|醒|排队|[做写看忙]着|正在|正[^好要巧确常式眼面门中]')


def strolls(w, line, place, company, people):
    """Whether somebody slides in from the side or is simply there. Of the entrances of the original 59 in 100 slide, in the first line of a scene as well, and which ones is
    more the habit of whoever staged the chapter than a matter of the words. Here the words decide, and come to the same share: whoever is told to come slides, whoever sits,
    stands or waits does not, and whoever is not told of comes to them (59 of 91); two who go on in another `place` come there together, somebody alone is there. None where the
    words leave it open. `place`: event | scene | same (a scene where the last one was) | mid."""
    if line['who'] != [-1]:
        return (w in line['who'] or w == 0) and (place == 'scene' or place == 'mid' and w in drawn()) or None
    told = {v: '，'.join(c for c in doing(line['x'], v, line['on'], people) if not UNREAL.search(c) and not re.search('没[来去到走进出回]|不[在来去走]', c)) for v in {w, *line['on']}}
    stays, about = {v: x for v, x in told.items() if STAYING.search(x) and not COMING.search(x)}, told[w]
    if COMING.search(about):
        return True
    beside = lambda c: ALL_OF_THEM.search(c) or any(n in c for n in (['你'] if w == 0 else (people.get(w) or {}).get('names') or ()))
    if any(v == w or beside(x) for v, x in stays.items()) or any(ALL_OF_THEM.search(c) and STAYING.search(c) and not COMING.search(c) for c in re.split('[，。；！？!?…]+', body(line['x']))):
        return False
    if place in ('event', 'scene'):
        return bool(stays) or (bool(about) if place == 'event' else company > 1 and (bool(about) or not STAYING.search(body(line['x'])))) or None
    return place == 'mid' and not re.search(f'{FOUND}|看见|看到|发现|只见', line['x'])


def doer(text, pattern, some, people):
    """The person who does this in a narration, also when the name stands clauses before."""
    return next((w for w in some if w and any(re.search(pattern, c) for c in doing(text, w, some, people))), None)


# ── staging for lines that have none ──
WRITES, SPOKEN = .55, .5                  # how sure a face has to be to be written without being asked for, and how likely the change on the person's own line
HINTS, GUESSED = .7, .6                   # how sure it has to be where faces are put as often as the original has them; for words a writer has given no feeling at all six of ten are enough
ASKS = .33                                # from here on the original changes the face often enough to ask which feeling it is
BUBBLES = {'高兴': 64, '微笑': 30, '惊讶': 43, '认真': 23, '担心': 96, '难过': 45, '害羞': 37, '生气': 50, '得意': 61, '尴尬': 93}  # the little picture over somebody who has no faces
OVER = {2: 50, 3: 45, 4: 37, 7: 16, 8: 43, 9: 61, 10: 30, 11: 102, 12: 96, 13: 39, 14: 45, 15: 49, 16: 93, 17: 58, 18: 28, 19: 59, 20: 41}  # the same by the number of a face somebody has been given who has none
QUIET_FOR = 4                             # lines before the same person with one picture shows a feeling again: the original does it on one line in ten


def onward(t, talks, options, girl, bg, bgs, most=300, every=False):
    """The lines from here to the next change of the background, always by the first way on, or on `every` way. `chosen`: it stands behind a question."""
    out, seen, todo = [], set(), [(t, bg, False)]
    while todo and len(out) < most:
        t, bg, chosen = todo.pop()
        if not t or str(t) not in talks or t in seen:
            continue
        seen.add(t)
        row = talks[str(t)]
        if out and _new_scene(row, bg, bgs):
            continue
        bg = int(num(row.get('bg'))) if num(row.get('bg')) > 0 else bg
        if words(row):
            says = ints(row.get('roleIds'))
            out.append({'t': t, 'who': [w for w in says if w >= 0] or [-1], 'x': str(row.get('content') or ''), 'acts': acts(row), 'chosen': chosen})
        chosen = chosen or len(ints(row.get('option'))) > 1
        todo += [(x, bg, chosen) for x, _ in reversed(follow(row, options, girl)[:None if every else 1])]
    return out


def _new_scene(row, bg, bgs):
    new = int(num((row or {}).get('bg')))
    return bool(words(row)) and (new == -1 or new > 0 and new != bg and new in bgs)


def arrange(starts, talks, options, bgs, *, people, main=None, lover=False, stage='', sex=None, feelings=None, pick=None, hints=None, least=0, fresh=(), plain=False, keep=None, there=None, only=None, brought=()):
    """{line: {'enter': [(person, side, slides in)], 'turn': […], 'face': {person: (number, how sure)}, 'move': [[person, code, …]],
    'leave': [(person, side or None, turns first)], 'ask': {person: (how likely a change is, [(number, how sure)…])}, 'mild': the same where
    it is less likely, 'come', 'off' and 'drop' for what stands on the line already (see `fresh`), and 'call' or 'hang' where somebody telephones}
    for every line on every way.

    `people` {number: {'names', 'gender'}} are those the text may name; `feelings` {line: {person: feeling}} what the caller knows
    of the story; `pick`(person, feeling) finds the number for people the original does not know. `hints` are the numbers of faces written for
    people with one picture, of which only the strongest are shown as bubbles and shakes. Movements a line already has stay, and a scene somebody has been brought
    into by hand keeps its entrances. `least`: on how many lines of a hundred somebody should move, see `enliven`. `fresh`: lines a script has just been written
    with, which says who comes and goes but not how, and may name the same feeling again and again: there entrances and exits get their manner, and a face that
    changes nothing is taken off. `only`: the lines that may be changed, all others are played as they are. `plain`: nobody slides in. `keep` {line: what somebody
    has taken off it by hand, some of enter, leave, face, move}, which does not come back. `there` {line a scene begins with: [people]}: who is in it by the plan
    of whoever wrote it, also those who never say a word. `brought`: the lines on which the script itself brings somebody in."""
    names, out, feelings, hints = {w: [n for n in p['names'] if len(n) > 1] for w, p in people.items()}, {}, feelings or {}, hints or {}
    cast = {w for r in talks.values() for w in ints(r.get('roleIds')) if w > 0} | {int(a[0]) for r in talks.values() for a in acts(r) if a[0] > 0}
    girls = [sex] if sex is not None else [0, 1] if len(starts) > 1 or any(len(ints(r.get(f))) > 1 for r in talks.values() for f in ('nextTalk', 'nextTalk2')) else [0]
    # Whoever has been given faces with their own words has a writer who looks after that: a line of theirs without one leaves them as they were.
    told = {w for t in fresh for w in ints((talks.get(str(t)) or {}).get('roleIds')) if w >= 0 and any(int(a[0]) == w and int(a[1]) == 3000 for a in acts(talks[str(t)]))}
    known = {'people': people, 'names': names, 'cast': cast, 'lover': lover, 'stage': stage, 'pick': pick, 'fresh': fresh, 'plain': plain, 'told': told, 'keep': keep or {}, 'brought': set(brought or ()), 'whole': set(map(int, talks)) <= set(fresh)}
    speak = {w for r in talks.values() for w in ints(r.get('roleIds')) if w > 0}
    for girl in girls:
        todo, been = [(starts[1] if girl and len(starts) > 1 else starts[0], Stage(bgs), None, {})], set()
        while todo:
            t, st, prev, plan = todo.pop()
            while t and str(t) in talks and t not in been:
                been.add(t)
                row = talks[str(t)]
                if words(row):
                    if prev is None or st.cuts(row) in ('new', 'same', 'first') or t in (there or ()):  # a scene of the writer may go on in front of the same picture
                        way, new = onward(t, talks, options, girl, st.bg, bgs), prev is None or st.cuts(row) in ('new', 'same', 'first')
                        set_ = any(int(a[1]) in ENTER for l in way for a in l['acts'])
                        st.said = set() if new else st.said
                        if t not in out:
                            plan = {**plan} if not new else {} if set_ else _comes(way, names, st, main, prev is None, lover)
                            plan['silent'] = silent(onward(t, talks, options, girl, st.bg, bgs, every=True), speak, (there or {}).get(t, ()), people) if t in fresh or not set_ else ()
                    if t not in out and only is not None and t not in only:
                        out[t] = {'enter': [], 'turn': [], 'face': {}, 'move': [], 'leave': [], 'ask': {}, 'mild': {}, 'might': [], 'come': set(), 'off': {}, 'drop': [], 'open': []}
                    if t not in out:
                        after, bg = [(x, talks.get(str(x))) for x, _ in follow(row, options, girl)], int(num(row.get('bg'))) if num(row.get('bg')) > 0 else st.bg
                        out[t] = _dress(t, row, st, plan, prev, after[0] if len(after) == 1 else None, onward(t, talks, options, girl, st.bg, bgs, 5), known, girl, feelings.get(t) or {}, hints.get(t) or {},
                                        ends=bool(after) and all(r is not None and _new_scene(r, bg, bgs) for _, r in after), rest=lambda: onward(t, talks, options, girl, st.bg, bgs, every=True)[1:])
                        _apart(out[t], st, row, acts(row))
                    row = {**row, 'roles': merged(out[t], acts(row)), **_rings(out[t], row)}
                st.step(row)
                st.away.update({w: st.n for w, r in st.roles.items() if r.turned and t in out and (t in fresh or any(m[:2] == [w, 3005] for m in out[t]['move']))})
                st.said |= {w for w in ints(row.get('roleIds')) if w > 0} if words(row) else set()
                prev = row if words(row) else prev
                after = follow(row, options, girl)
                todo += [(x, st.copy(), prev, plan) for x, _ in after[1:]]
                t = after[0][0] if after else None
    enliven(out, talks, least)
    _joined(starts, talks, options, bgs, girls, out, only, stage)
    open_ = [(w, t) for t, add in out.items() for w in add.pop('open')]
    if len(out) >= 20 and open_ and not any(int(a[1]) in (1001, 2001) for t, add in out.items() for a in merged(add, acts(talks[str(t)]))):
        # Of 776 stories of the original with twenty lines and more thirteen have nobody sliding in or out; in 742 of 806 the protagonist is among those who come.
        w, t = next((x for x in open_ if x[0] == 0), open_[0])
        out[t]['enter'] = [(k, side, slid or k == w) for k, side, slid in out[t]['enter']]
        out[t]['come'] |= {w} - {k for k, *_ in out[t]['enter']}
    return out


def _covered(after):
    """Two who stand in the same place, or nobody."""
    at = sorted((v[1], v[2], w) for w, v in after.items())
    return next(({a[2], b[2]} for a, b in zip(at, at[1:]) if abs(a[0] - b[0]) < 60 and abs(a[1] - b[1]) < 50), ())


def _apart(add, st, row, mine):
    """Nobody ends up on top of somebody else: a step that leads there is not made, and whoever comes in takes another side."""
    for side in (None, 1, 3, 2) if add['enter'] or any(m[1] == 3004 for m in add['move']) else ():
        did = st.copy().step({**row, 'roles': merged(add, mine)})
        two = _covered(did['after'])
        if not two:
            return
        steps = [m for m in add['move'] if m[1] == 3004 and m[0] in two]
        add['move'] = [m for m in add['move'] if m not in steps]
        if not steps:
            w = next((w for w, *_ in add['enter'] if w in two), None)
            if w is None or side is None and not add['enter']:
                return
            add['enter'] = [(k, (side or empty({k: v[0] for k, v in did['before'].items() if k not in did['cleared']})) if k == w else s, slides) for k, s, slides in add['enter']]


def _joined(starts, talks, options, bgs, girls, out, only, stage):
    """What was settled on the first way that reaches a line, for those who have come another way. A face or an exit the script names is only left out when it would change
    nothing for anybody, and a step that leads somebody onto another one is not made. And a line with movements brings nobody in by itself: who speaks on it and is not there on
    every way comes in, or he would hang in the middle."""
    for _ in range(3):
        rows_, news = {k: {**r, 'roles': merged(out[int(k)], acts(r)), **_rings(out[int(k)], r)} if int(k) in out else r for k, r in talks.items()}, False
        nodes = [(girl, n) for girl in girls for n in walk({'talkId': starts}, rows_, options, bgs, girl)]
        for girl, n in nodes:
            add = out.get(n.t)
            if not add or not n.text or only is not None and n.t not in only:
                continue
            there = {w for w in n.did['before'] if w not in n.did['cleared']}
            for w in [w for w, how in add['off'].items() if how is None and w in there]:
                add['off'].pop(w)
                news = True
            for w in [w for w in add['drop'] if w not in add['face']]:
                same = same_face(w, stage, girl)
                told = next((int(num(a[2])) for a in acts(talks[str(n.t)]) if int(a[0]) == w and int(a[1]) == 3000 and len(a) > 2), 0)
                if same.get(told, told) != (same.get(p := n.did['poses'][w][0], p) if w in there else 0):
                    add['drop'].remove(w)
                    news = True
            two = _covered(n.did['after'])
            if any(m[1] == 3004 and m[0] in two for m in add['move']):
                add['move'], news = [m for m in add['move'] if m[1] != 3004 or m[0] not in two], True
            for w in [w for w, code, *_ in n.did['enter'] if code not in ENTER and w in {*add['face'], *(m[0] for m in add['move'])}]:  # what is laid on must not be what brings him in
                add['face'].pop(w, None)
                add['move'], news = [m for m in add['move'] if m[0] != w], True
            for w in [w for w in n.did['ghost'] if not n.phone and w not in [e[0] for e in add['enter']]]:
                on = [x.did['on'] for _, x in nodes if x.t == n.t]  # where he stands for those who have seen him come, else where nobody stands on any way
                taken = {v[0] for some in on for k, v in some.items() if k != w}
                add['enter'].append((w, next((side for side in (*(some[w][0] for some in on if w in some), 3, 1, 2) if side in HOME and side not in taken), empty({k: v[0] for k, v in n.did['on'].items() if k != w})), False))
                news = True
        if not news:
            return


def enliven(out, talks, least):
    """Movements for a story that would stand still: where the original moves people least, it is on `least` lines of a hundred. They go to the
    lines whose verbs move somebody most often, never to two lines in a row."""
    order = list(out)
    moves = {n for n, t in enumerate(order) if any(int(a[1]) in SORTS['动作'] for a in merged(out[t], acts(talks[str(t)])))}
    want = max(len(order) > 4, round(len(order) * least / 100)) - len(moves) if least else 0
    for share, n, move in sorted(((s, n, m) for n, t in enumerate(order) for s, m in out[t].pop('might', ())), key=lambda x: (-x[0], x[1])):
        if want > 0 and not {n - 1, n, n + 1} & moves:
            out[order[n]]['move'].append(move)
            moves.add(n)
            want -= 1


PHONE = re.compile('电话那头|电话那边|那头传来|接起(?:了)?(?:电话|手机)|拨通|接通|按下(?:了)?接听|话筒|听筒|电话里传来')


SEEN = lambda c: not UNREAL.search(c) and bool(STAYING.search(c) or COMING.search(c) or deeds([c], 'narr'))  # what somebody would be seen doing


def silent(way, speak, planned, people):
    """Those who say nothing in a scene and yet are to be seen in it, because the narrator shows them. The original stages 73 of 104 such people who speak elsewhere in
    the event and do two things and more here, but only one in five of those who never say a word: these only by the plan of the writer (`planned`)."""
    says, did = {w for l in way for w in l['who']}, Counter()
    some = [w for w in {*speak, *planned} if w > 0 and w not in says]
    for l in way if some else ():
        if l['who'] == [-1]:
            did.update({w: sum(map(SEEN, doing(l['x'], w, [0, *some, *(says - {-1, 0})], people))) for w in some})
    return {w for w in some if did[w] >= (1 if w in planned else 2)}


def _comes(way, names, st, main, opening, lover):
    """{line: [(person, side)]} of a scene. Whoever is only heard on the telephone does not come: {0: {who}} names them, the
    line where the call begins has a 'call', the narration after their last words a 'hang'."""
    out = {}
    begins = next((i for i, l in enumerate(way[:4]) if l['who'] == [-1] and PHONE.search(l['x'])), None)
    if begins is not None:
        other = next((w for l in way[begins:] for w in l['who'] if w > 0), None)
        if other:
            last = max(i for i, l in enumerate(way) if other in l['who'])
            out.update({0: {other}, ('call', way[begins]['t']): other})
            end = next((l['t'] for l in way[last + 1:] if l['who'] == [-1]), None)
            if end:
                out['hang', end] = other
            way = [{**l, 'who': [w for w in l['who'] if w != other] or [-1]} for l in way]
    for i, w, side, _ in scene(way, names, carried=set(st.roles), main=main, opening=opening, lover=lover):
        side = 1 if side == 3 and begins is not None and 0 in out else side  # the other half of the screen belongs to the caller
        out.setdefault(way[i]['t'], []).append((w, side))
    return out


def _rings(add, row):
    """The screen of a line on which a call begins or ends."""
    if add.get('call'):
        return {'screenEffect': [4007, 100, add['call']], 'highlights': [0], 'roleIds': ints(row.get('roleIds')) or [-1]}
    return {'screenEffect': [4008]} if add.get('hang') else {}


def _dress(t, row, st, plan, prev, after, way, known, girl, felt, hints=(), ends=False, rest=lambda: ()):
    """What one line gets, given the stage before it. `after`: (number, row) of the line behind it where there is only one; `way`: the next few lines;
    `ends`: another scene begins behind it; `rest`(): all that can still be said in this one. `known` holds what is the same for every line."""
    people, names, cast, pick, stage, fresh = (known[k] for k in ('people', 'names', 'cast', 'pick', 'stage', 'fresh'))
    text, says, mine = words(row), ints(row.get('roleIds')), acts(row)
    add, cut = {'enter': [], 'turn': [], 'face': {}, 'move': [], 'leave': [], 'ask': {}, 'mild': {}, 'might': [], 'come': {}, 'off': {}, 'drop': []}, st.cuts(row)
    add.update({k: plan[k, t] for k in ('call', 'hang') if (k, t) in plan and not row.get('screenEffect')})
    far, narr, bring = plan.get(0, ()), says in ([-1], []), {**NAMES(), **people}
    there = {} if cut in ('new', 'same', 'first') else {w: r.axis for w, r in st.roles.items() if r.axis > 0}
    called = (st.phone is not None or int(num((row.get('screenEffect') or [0])[0])) == 4007) and not far
    has = lambda w, *codes: any(int(a[0]) == w and int(a[1]) in codes for a in mine)
    enters, off_ = {int(a[0]) for a in mine if int(a[1]) in ENTER}, known['keep'].get(t, ())
    # ── who comes ──
    wanted = [e for e in plan.get(t, ()) if e[0] not in there]
    if not called:
        wanted += [(w, None) for w in says if w >= 0 and w not in there and w not in far and w not in [e[0] for e in wanted]]
        w = doer(text, CAME, [*cast, 0], people) if narr and 'enter' not in off_ else None
        shown = [w for w in sorted(plan.get('silent', ())) if any(map(SEEN, doing(text, w, [*there, w], people)))] if narr and 'enter' not in off_ else []
        wanted += [(w, None) for w in dict.fromkeys([*[w] * bool(w), *shown]) if w not in there and w not in far and w not in [e[0] for e in wanted]]
    new = {}
    for w, side in wanted:
        if w in enters or called:
            continue
        side = side or empty({**there, **new})
        new[w] = empty({**there, **new}) if not new and there and side in there.values() else side
    everybody = {**there, **new, **{int(a[0]): int(a[3]) for a in mine if int(a[1]) in ENTER and len(a) > 3}}
    line = {'who': [w for w in says if w >= 0] or [-1], 'x': str(row.get('content') or ''), 'on': list(everybody)}
    bg = int(num(row.get('bg')))
    place = 'event' if prev is None else 'mid' if cut not in ('new', 'same', 'first') else 'same' if cut == 'same' or bg // 10 == st.bg // 10 > 20000 else 'scene'
    written = [int(a[0]) for a in mine if t in fresh and int(a[1]) == 1002 and len(a) == 5 and a[3] in HOME and not a[4] and int(a[0]) not in there]
    slides = {w: False if known['plain'] or called or far else strolls(w, line, place, len({*new, *enters} - {*there}), bring) for w in [*new, *written]}
    add['enter'] = [(w, side, bool(slides[w])) for w, side in new.items()]
    add['come'] = {w for w in written if slides[w]}
    add['open'] = [w for w in slides if slides[w] is None]
    if new or enters and t in fresh:
        _faced(add, st, row, mine, {*new, *(enters if t in fresh else ())}, there)
    # ── who goes ──
    before_ = next((w for w in ints((prev or {}).get('roleIds')) if w > 0), None)
    over = not ints(row.get('nextTalk')) and not ints(row.get('nextTalk2')) and all(o in CLOSING for o in ints(row.get('option')))  # of those who go away with the last words, seven of ten are seen to go
    if narr and not called and 'leave' not in off_:
        gone = leavers(text, [w for w in everybody if w], people, before_) or [0] * (0 in there and len(there) > 1 and off(text, list(there), people))
        gone = [w for w in gone if (len(way) > 1 or over or ends) and not any(w in l['who'] for l in way[1:4])]
        gone += [w for w in (goers(text, list(there), bring, before_) if ends or over else ()) if w not in gone]
        add['leave'] += [(w, *_way_out(w, gone, st, text, ends or not QUIETLY.search(text))) for w in gone if not has(w, *LEAVE)]
    if known['whole'] and not called and len(there) == 3:  # whoever has nothing more to do while two others go on: in the original three of four are gone within five lines, of four and five people hardly half
        idle = [w for w in there if w > 0 and w in st.said and w not in says and not has(w, *LEAVE) and w not in [k for k, *_ in add['leave']] and not any(n in text for n in names.get(w, ()))]
        if idle and (narr or not any(l['who'] == [-1] for l in way[1:4])) and len(still_to_come := rest()) > 7:
            spoken_to = lambda w, l: any(n in l['x'] if l['who'] == [-1] else re.search(f'(?:^|[，。！？…~—、）]){re.escape(n)}(?:[，！？~…—]|$)', l['x']) for n in names.get(w, ()))
            add['leave'] += [(w, None, False) for w in idle if not any(w in l['who'] or any(int(a[0]) == w for a in l['acts']) or spoken_to(w, l) or COUNTED.search(l['x']) for l in still_to_come)]
    back_in = lambda w, l: l['t'] in known['brought'] and any(int(a[0]) == w and int(a[1]) in ENTER for a in l['acts'])
    for w in [int(a[0]) for a in mine if t in fresh and int(a[1]) == 2002 and len(a) < 4]:
        if w not in there and w not in enters:
            add['off'][w] = None  # gone before that, at least on this way, see _joined
            continue
        if any(w in l['who'] and not any(back_in(w, x) for x in way[1:n + 1]) for n, l in enumerate(way[1:3], 1)):  # speaks again at once, and nobody says that they come back: they only turned to go
            add['off'][w] = False
            continue
        about = '，'.join(doing(line['x'], w, line['on'], bring, before_)) if narr else line['x'] if w in line['who'] else ''
        if w in line['who'] or ends and about or GOING.search(about) or WALKS.search(about):
            add['off'][w] = _way_out(w, [w], st, text, True)
    # ── faces ──
    back = lambda r: {'who': [w for w in ints(r.get('roleIds')) if w >= 0] or [-1], 'x': str(r.get('content') or '')} if r and words(r) else None
    onward_ = after[1] if after else None
    shows = lambda w: has(w, 3001, 3002, 3009)  # what is felt is to be seen already
    does = {w: doing(line['x'], w, line['on'], bring, before_) for w in everybody} if narr else {}
    soon = {}  # “他低下头。” and then his sad words: of the faces words like those bring the original puts six of ten on the narration before them
    if narr and after and after[0] in fresh and onward_ and not _new_scene(onward_, bg if bg > 0 else st.bg, st.bgs):
        soon = {int(a[0]): int(num(a[2])) for a in acts(onward_) if int(a[1]) == 3000 and len(a) > 2 and int(a[0]) in ints(onward_.get('roleIds')) and int(a[0]) in everybody}
    due = lambda kind, p: p >= .5 or st.owed[kind] >= 1 - p  # as many as the original has on such words, on the lines that ask for it most
    hoped, shown, kind = 0, any(int(a[1]) == 3000 for a in mine), 'face' if narr else 'words'
    for w in dict.fromkeys([*line['who'], *felt, *[w for w in everybody if narr and clauses(line['x'], w, line['on'], bring)]]):
        if w < 0 or w not in everybody and w not in enters and w not in far:
            continue
        role = st.roles.get(w) if w in there else None
        same = same_face(w, stage, girl)
        now, age = (same.get(role.pose, role.pose), st.n + 1 - role.since) if role else (0, 0)
        if has(w, 3000):
            n = next(int(num(a[2])) if len(a) > 2 else 0 for a in mine if int(a[0]) == w and int(a[1]) == 3000)
            if t in fresh and (n in same or not n or not same) and same.get(n, n) == now:  # the same feeling named once more
                add['drop'].append(w)
            continue
        if w in soon:
            if does.get(w) and same.get(soon[w], 0 if same else soon[w]) != now:
                add['face'][w], shown = (soon[w], 1), True
            continue
        key, looks = None, now  # somebody the mod has made up, with faces of their own: the protagonist's habits stand in
        if faces(w, stage, girl) is None and pick and any(pick(w, f) for f in FEELINGS):
            key = '0f-1' if (people.get(w) or {}).get('gender') == 2 else '0m-1'
            looks = data()['faces']['people'][key]['feelings'].get(next((f for f in FEELINGS if now and pick(w, f) == now), ''), 0)
        if felt.get(w):
            n = express(w, felt[w], stage, girl) if faces(w, stage, girl) else pick(w, felt[w]) if pick else None
            if n is None or n == 0 and felt[w] not in ('平静', '微笑') and len(faces(w, stage, girl) or ()) < 2:
                if (sign := _sign(w, felt[w], text)) and w in line['who'] and not shows(w):
                    add['move'].append(sign)
                    st.shown[w] = st.shown[None] = (st.n + 1, felt[w])
            elif n != now:
                add['face'][w], shown = (n, 1), True
            continue
        if 'face' in off_:
            continue
        guess = likely(line, w, stage=stage, sex=girl, lover=known['lover'], prev=back(prev), after=back(onward_), now=looks, age=age, fresh=w in new or w in enters and not role, people=bring, key=key)
        if not guess or not guess['faces']:
            continue
        n, sure = guess['faces'][0]
        if key and (n := pick(w, MEANS.get(n, '平静'))) in (None, now):
            continue
        calm = not re.search('[！!？?]', line['x']) and MEANS.get(looks) not in found(body(line['x']) + '，'.join(directions(line['x'])))
        free = narr or w not in known['told'] or directions(line['x'])
        if free:
            hoped = 1 - (1 - hoped) * (1 - guess['change'] * (1 if narr else GUESSED))
        ripe = free and (st.owed[kind] + hoped >= 1 - guess['change'] and sure >= HINTS or not narr and guess['change'] >= SPOKEN and sure >= WRITES)
        if now and calm and age >= 2 and (guess['back'] >= .5 and guess['change'] >= .3 or looks in (1, 8) and age >= 5 and w in line['who']):
            add['face'][w] = (0, max(guess['back'], .5))
        elif ripe and not shown:
            add['face'][w] = (n, sure)
        elif not (now and (age < 3 or not calm)) and (guess['change'] >= ASKS / 3 and w in line['who'] or guess['change'] >= ASKS + .1):
            add['ask' if guess['change'] >= ASKS else 'mild'][w] = (guess['change'], guess['faces'])
        shown = shown or w in add['face']
    st.owed[kind] = max(-1, min(1.5, st.owed[kind] + hoped - bool(shown)))
    for w in hints:
        (n, last), felt_ = st.shown.get(w, (-99, '')), MEANS.get(hints[w], '平静')
        if w in everybody and st.n + 1 - n >= (QUIET_FOR if felt_ == last else 2) and st.n + 1 - st.shown.get(None, (-99, ''))[0] >= 2 and felt_ not in ('平静', '认真', '微笑'):
            add['move'] += [] if shows(w) else [_sign(w, felt_, text, OVER.get(hints[w]))]
            st.shown[w] = st.shown[None] = (st.n + 1, felt_)
    # ── movements ──
    if 'move' in off_:
        return add
    still = lambda w: w >= 0 and w not in [k for k, *_ in add['leave']] and not has(w, *LEAVE, 3001, 3002, 3004, 3005, 3008)
    if narr:
        for w, down in low(line['x'], list(everybody), bring).items():
            if still(w) and (w in new or w in enters or w in there and st.roles[w].y >= 0):
                add['move'].append([w, 3008, down, 0])
        if len(there) == 2 and not new and (close := together(line['x'], list(there), bring)):
            w = 0 if 0 in there else next(iter(there))
            k = next(k for k in there if k != w)
            if still(w):
                down = {v for v in (w, k) if st.roles[v].y < 0 or not still(v) or [v, 3008] in [m[:2] for m in add['move']]}
                add['move'] += beside(close, w, k, st.roles[k].x - st.roles[w].x, down)
    if called:
        return add
    for w in line['who'] if len(there) == 2 and not new else ():  # who has turned away and goes on talking to the other one turns back: in the original half of them do, mostly on the second line
        k = next(k for k in there if k != w) if w in there else None
        if k is not None and still(w) and 1 < st.n + 1 - st.away.get(w, -99) < 30 and st.roles[w].face != (1 if st.roles[k].x < st.roles[w].x else -1):
            add['move'].append([w, 3005, 0])
    side, stirs, quiet, some = 'narr' if narr else 'said', data()['stirs'], 1, []
    one_picture = lambda w: w and w not in drawn() and not (pick and any(pick(w, f) for f in ('高兴', '难过')))
    at = {k: (st.roles[k].x, st.roles[k].y, st.roles[k].face) for k in there}
    for w in there if narr else [w for w in line['who'] if w in there]:
        parts = does[w] if narr else directions(line['x'])
        done = deeds(parts, side)
        cry = '' if narr else ending(line['x'])
        for p, *_ in done or [(stirs.get(cry if not narr else 'deed' if parts else 'idle', 0),)]:
            quiet *= 1 - p
        if not still(w) or shows(w) or any(m[0] == w for m in add['move']):
            continue
        some += [(p, m) for p, name, clause in done for m in [performed(w, name, clause, line['x'], at, bring, side)] if m]
        loud = cry == '！！' or cry == '！' and (parts or len(re.sub(r'\W', '', body(line['x']))) < 7)  # one “！” behind a longer sentence moves hardly anybody
        if loud and not done and not SOFTLY.search('，'.join(parts) or line['x']):  # a shout: the original makes the speaker jump, or shakes somebody with one picture
            some.append((stirs.get(cry, 0), [w, 3002, .4, 0] if one_picture(w) and cry == '！！' else [w, 3001, 1, 0, 0]))
        if one_picture(w) and st.n + 1 - st.shown.get(w, (-99, ''))[0] >= QUIET_FOR:
            meant = plainly('，'.join(parts), '' if narr else body(line['x']))
            if meant and (sign := _sign(w, meant, line['x'])):
                some.append((.3, sign))
    st.owed[side] += 1 - quiet
    if not new:
        for p, m in sorted(some, key=lambda x: -x[0]):
            if len(add['move']) < 2 and not any(k[0] == m[0] for k in add['move']) and due(side, p) and (p >= .5 or not add['move']):
                add['move'].append(m)
            elif not enters:  # for a story in which hardly anybody moves
                add['might'].append((p, [m[0], 3004, 100 if m[2] > 0 else -100, 0] if m[1] == 3004 else m))
    for w in [int(m[0]) for m in (*add['move'], *mine) if int(m[1]) == 3009]:
        st.shown[w] = (st.n + 1, '')
    st.owed[side] = max(-1, min(1.5, st.owed[side] - bool(add['move'] or any(int(a[1]) in SORTS['动作'] for a in mine))))
    return add


def _faced(add, st, row, mine, came, there):
    """Whoever comes in at the left looks to the right, and of two each looks at the other: so they stand on 71 of 100 lines of the original."""
    turned = {int(a[0]) for a in mine if int(a[1]) in (3005, 3007)}
    trial = st.copy()
    trial.step({**row, 'roles': merged(add, mine)})
    on = {w: (r.x, r.face) for w, r in trial.roles.items() if r.axis > 0}
    for w in [w for w in came if w in on and w not in turned]:
        x = [v[0] for k, v in on.items() if k != w]
        if on[w][1] == 1 and (on[w][0] < min(x) if x else on[w][0] < 0):
            add['turn'].append(w)
    for w in there if len(on) == 2 and came else ():
        if w in on and w not in came and w not in turned and (1 if next(v[0] for k, v in on.items() if k != w) < on[w][0] else -1) != on[w][1]:
            add['move'].append([w, 3005, 0])


def _way_out(w, gone, st, text, walks):
    """(the side somebody slides out to or None for a quiet fading, whether they turn there first). Nobody walks off backwards or through somebody who stays;
    those who go together go the same way, those who part each to his own side."""
    me, at = st.roles.get(w), {k: r.x for k, r in st.roles.items() if r.axis > 0}
    if not walks or not me or me.axis not in HOME:
        return (me.axis if me and me.axis in (1, 2) else 2) if walks else None, False
    apart = re.search('分[开别头手]|各自|[道告]别|再见', text)
    with_, rest = [k for k in gone if k in at and k != w], [k for k in at if k != w and (apart or k not in gone)]
    side = next((st.roles[k].axis for k in [w, *([] if apart else with_)] if st.roles[k].axis in (1, 2)), 0) or (1 if rest and sum(at[k] for k in rest) / len(rest) > me.x else 2)
    return side, me.face == (1 if side == 2 else -1)


MEANT_BY = {'高兴': '高兴', '生气': '生气', '难过': '难过', '害羞': '害羞', '惊讶': '惊讶', '担心': '担心', '坏笑': '得意'}
# When a little picture shows over somebody who has only one of his own: by what is told of him or stands in the brackets before his words, and of the words themselves only
# laughing and sighing aloud. Of the 601 the original has over such people hardly one goes with “原来”, “怎么了”, “谢谢” or “当然”, or it means something else there.
SHOWN = {'高兴': '(?<![苦冷强讪干陪赔])笑(?![话容不])|哈哈|嘿嘿|嘻嘻|咧嘴|兴奋|欢呼|眼睛一亮', '惊讶': '愣|呆住|目瞪口呆|瞪大|睁大|震惊|惊讶|吃惊|大惊|惊呼', '担心': '叹气|叹了一?口气|慌|紧张|着急|焦急|犹豫|担忧|苦恼', '难过': '泪|哭|委屈|眼眶|眼圈', '害羞': '脸红|红了脸|害羞', '生气': '怒|生气|气鼓鼓', '得意': '得意|坏笑|挑眉|眨眼|眨了眨眼'}
ALOUD = {'高兴': '哈哈|嘿嘿|嘻嘻|太好了|太棒了|好耶', '担心': '唉[，。！…]'}
SOFTLY = re.compile('唉[，。！…]|叹|小声|低声|轻声|压低|哽咽|抽泣|无奈|苦笑|难过|失落|沮丧|哭')  # whoever says it like this shouts at nobody, whatever stands behind it: 4 of 100 jump, 16 of 100 others


def plainly(told, words):
    """The one feeling these deeds or directions show, or else somebody's own `words`, or None."""
    some = [f for f, sign in (SHOWN if told else ALOUD).items() if re.search(sign, told or words)]
    beside = {MEANT_BY.get(c) for c in found(words)}
    return some[0] if len(some) == 1 and not beside & OPPOSED.get(some[0], set()) else None


def _sign(w, felt, text, bubble=None):
    """How somebody with one picture shows a feeling: shouting shakes the picture, everything else puts a little picture over it for one line."""
    return [w, 3002, .4, 0] if felt == '生气' and re.search('[！!]', text) else [w, 3009, bubble or BUBBLES[felt], 0] if felt in BUBBLES else None


def raw(add):
    """The movements of the game for what `arrange` proposes for a line."""
    out = []
    for w, side, slides in add['enter']:
        out.append([w, 1001, 0, side, 0, *([1 if w in add['turn'] else 2] if side == 3 else [])] if slides else [w, 1002, 1, side, 0])
        if w in add['turn']:
            out.append([w, 3007, 0])
    out += [[w, 3000, n] for w, (n, *_) in add['face'].items()] + [list(m) for m in add['move']]
    for w, side, turns in add['leave']:
        out += _leaving(w, side, turns)
    return out


def _leaving(w, side, turns):
    return [[w, 3005, 0], [w, 2001, side, .5]] if turns else [[w, 2001, side, 0]] if side else [[w, 2002, 0]]


def merged(add, mine):
    """The movements of a line with what is proposed for it: entrances first, what stands there already next, exits last."""
    new, kept = raw(add), []
    for a in mine:
        w, code = int(a[0]), int(a[1])
        if code == 3000 and w in add['drop']:
            continue
        if code == 1002 and w in add['come']:
            a = [w, 1001, 0, a[3], 0, *([1 if w in add['turn'] else 2] if a[3] == 3 else [])]
        if code == 2002 and w in add['off']:
            kept += _leaving(w, *add['off'][w]) if add['off'][w] else []
            continue
        kept += [a, *([[w, 3007, 0]] if code in ENTER and w in add['turn'] else [])]
    first, last = [a for a in new if a[1] in ENTER or a[1] == 3007], [a for a in new if a[1] in LEAVE]
    return [*first, *kept, *[a for a in new if a not in first and a not in last], *last]


def _anew(n, names, bgs):
    """The movements with which a scene begins once more on this line, in the same place: whoever still has something to do before they come in by themselves is there again, as they stood
    or sat, so that everything written on the lines behind it goes on to fit."""
    before, needed, seen, todo = n.did['before'], set(), set(), deque([(n, frozenset())])
    while todo and len(seen) < 600:
        k, came = todo.popleft()
        if (id(k), came) in seen or k is not n and k.did['cut'] in ('new', 'same', 'first'):
            continue
        seen.add((id(k), came))
        came |= {int(a[0]) for a in acts(k.row) if int(a[1]) in ENTER}
        does = {int(a[0]) for a in acts(k.row) if int(a[1]) not in LEAVE}
        needed |= {w for w in before if w not in came and (w in k.who or w in does or k.narr and ('你' in k.text if w == 0 else any(x in k.text for x in names.get(w, ()))))}
        todo += [(x, came) for x in k.next]
    out = [[w, 1002, 1, v[0] if v[0] in HOME else min(HOME, key=lambda side: abs(HOME[side] - v[1])), 0] for w, v in before.items() if w in needed or not needed]
    seats = Stage(bgs, n.bg).step({'content': n.text, 'bg': -1, 'roles': out})['on']
    for w, (_, x, y, face) in [(w, before[w]) for w in seats if w in before]:
        out += [[w, 3007, 0]] * (face == -1) + [[w, 3004, round(x - seats[w][1]), 0]] * (abs(x - seats[w][1]) > 1) + [[w, 3008, y, 0]] * bool(y)
    return out


# ── what the original would not do ── a finding: {check, line, person, problem, fix, sure, text}; `fix` holds arguments of edit_line, or words
def staged(event, talks, options, bgs, *, people, sex=None, background=True, tale=None):
    """What a player would see go wrong on the stage. The rules object to hardly any event of the original, see tools/build_craft.py --check."""
    names = {w: [n for n in p['names'] if len(n) > 1] for w, p in people.items()}
    called = lambda w: '主角' if w == 0 else next(iter((people.get(w) or {}).get('names') or ()), None) or str(w)
    out = {}

    def say(kind, node, problem, fix, person=None, sure=True):
        out.setdefault((kind, node.t, person), {'check': kind, 'line': node.t, 'person': person, 'problem': problem, 'fix': fix, 'sure': sure, 'text': node.text[:40]})

    def free(stage):
        taken = {v[0] for v in stage.values()}
        return next((a for a in ((2, 3, 1) if 1 in taken else (1, 3, 2)) if a not in taken), 3)
    for girl in (0, 1) if sex is None else (sex,):
        nodes = walk(event, talks, options, bgs, girl, tale=tale)
        lines = [n for n in nodes if n.text]
        if not lines:
            continue
        cast = {w for n in nodes for w in n.who if w > 0} | {k for n in nodes for k in n.did['on'] if k > 0}
        for n in nodes:
            d = n.did
            if not n.text:
                if n.back is not None and (acts(n.row) or n.code or num(n.row.get('bg'))):
                    say('空白句带演出', n, '这一句没有文字，游戏直接跳过，写在上面的登场、背景与画面效果都不会执行。', '把这些内容移到下一句有文字的对话上。')
                continue
            on, after = d['on'], d['after']
            # ── who is there ──
            for w in n.who:
                if w in d['ghost'] and w in on:
                    say('说话人未登场', n, f'这一句写了动作，却没有让说话的“{called(w)}”登场，立绘会落在画面正中，与站在中间的人重叠。', {'enter': free({k: v for k, v in on.items() if k != w})}, w)
            for e in d['enter']:
                if e[1] in (3000, 3009) and e[0] not in n.who and not any(x in n.text for x in (names.get(e[0], ()) if e[0] else ('你',))):
                    say('未登场先有动作', n, f'“{called(e[0])}”不在台上就写了表情或动作，立绘会直接出现在{SIDE.get(e[2], "台上")}侧。', {'cast': {e[0]: e[2] if e[2] in SIDE else free(on)}}, e[0], False)
            if n.narr:
                w = subject(n.text, CAME, cast, names)
                if w and w not in on and n.next and not any(int(a[0]) == w and int(a[1]) in ENTER for _, k in ahead(n, 1) for a in acts(k.row)):
                    say('写了到来却没有登场', n, f'旁白写到“{called(w)}”到来，台上没有出现此人。', {'cast': {w: free(on)}}, w)
                for w in [w for w in leavers(n.text, [w for w in on if w], people, next((w for w in (before(n) or n).who if w), None)) if w in after]:
                    way, others = ahead(n, 3, lambda k: bool(k.did['cut'])), [v for v in on if v]
                    if [1 for k, _ in way if k == 3] and not any(k.did['cut'] or w in k.who or any(e[0] == w for e in k.did['leave']) or k.narr and doing(k.text, w, [0, *others], people) for _, k in way):  # or is still told of
                        say('写了离开却留在台上', n, f'旁白写到“{called(w)}”离开，立绘却一直留在台上。', {'exit': [w]}, w)
                for w in [w for w in on if w and w in d['before'] and w not in d['cleared']]:
                    m = next((m for x in names.get(w, ()) for m in re.finditer(f'(?:{FOUND})了?(?:正在)?[^，。]{{0,4}}{re.escape(x)}', n.text)), None)
                    p, came = before(n), None
                    while m and p is not None and w in p.did['on'] and w not in p.who and not any(x in p.text for x in names[w]):
                        came = p
                        p = None if any(e[0] == w for e in p.did['enter']) else before(p)
                    if came is not None and any(e[0] == w for e in came.did['enter']):
                        say('还没找到就在台上', n, f'这一句才写到找到“{called(w)}”，此人在前面的对话 {came.t} 就已经站在台上。原版写到找到、看见、发现一个还没有说过话的人共 136 处，105 处让此人在这一句登场。', {'later': (came.t, w, on[w][0])}, w)
                rest = [w for w in on if w]
                if 0 not in on and (rest or not on and (d['cut'] or before(n) is None)) and not n.phone and not n.cg and any(re.match('(?:这时|于是|突然|忽然)?你(?!们|的|还没|决定|打算)', c.strip()) for c in doing(n.text, 0, [0, *rest], people)):
                    k = next((k for _, k in ahead(n, 3, lambda k: bool(k.did['cut'])) if not k.did['cut'] and any(e[0] == 0 for e in k.did['enter'])), None)
                    if k:
                        say('主角不在台上', n, '旁白写到“你”的动作，台上只有别人，主角到后面开口时才出现。原版这样的旁白 10398 句中只有 43 句缺主角。' if rest else '这一场从“你”的动作写起，台上却没有人，主角到后面才出现。原版这样开场的 2305 处，96% 在第一句就让主角站在台上。', {'cast': {0: k.did['on'][0][0] if k.did['on'][0][0] in SIDE else free(on)}}, 0, len(rest) == 1)
                if 0 in after and len(on) > 1 and off(n.text, list(on), people):
                    way = ahead(n, 3, lambda k: bool(k.did['cut']))
                    if way and not any(k.did['cut'] or 0 in k.who or any(e[0] == 0 for e in k.did['leave']) for _, k in way):
                        side = after[0][0] if after[0][0] in (1, 2) else 2
                        say('主角跑开却留在台上', n, '旁白写到“你”已经跑开，立绘却一直留在台上。', {'runs': raw({'enter': [], 'face': {}, 'move': [], 'leave': [(0, side, after[0][3] == (1 if side == 2 else -1))]})}, 0)
                if (close := together(n.text, list(on), people)) and abs(gap := (lambda v: v[0][1] - v[1][1])(list(after.values() if len(after) == 2 else on.values()))) >= 1200:
                    k = next((k for _, k in ahead(n, 1)), None)
                    if k is None or len(k.did['on']) != 2 or abs((lambda v: v[0][1] - v[1][1])(list(k.did['on'].values()))) >= 1200:
                        w = 0 if 0 in on else next(iter(on))
                        q, down, p = next(q for q in on if q != w), {v for v in on if on[v][2] < 0}, n
                        while p is not None:  # “甲蜷着身子坐着”, said before: down there already, or as soon as that is staged
                            down |= set(low(p.text, list(p.did['on']), people)) if p.narr and p is not n else set()
                            p = None if p.did['cut'] else before(p)
                        say('挨在一起却隔得很远', n, f'文字写两人挨在一起，立绘却相隔 {abs(gap):g}，分站舞台两端。原版此时多为 300，最多 650。', {'actions': [*acts(n.row), *beside(close, w, q, on[q][1] - on[w][1], down)]}, w)
            if d['cut'] in ('new', 'same') and not on and not n.cg:
                k = next((k for _, k in ahead(n, 1) if k.who and not acts(k.row)), None)
                if k:
                    say('换场后空台', n, f'换背景后的第一句没有安排任何人，下一句“{called(k.who[0])}”开口时才突然出现。', {'cast': {k.who[0]: 3}}, sure=False)
            # ── where they stand ──
            row = sorted((v[1], v[2], k) for k, v in after.items() if k not in d['hidden'])
            near = lambda x, a, b: a in x.did['after'] and b in x.did['after'] and abs(x.did['after'][a][1] - x.did['after'][b][1]) < 60
            stays = lambda x, a, b: (y := next((k for _, k in ahead(x, 1)), None)) is not None and near(y, a, b) and (z := next((k for _, k in ahead(y, 1)), None)) is not None and near(z, a, b)
            for a, b in zip(row, row[1:]):
                if abs(a[0] - b[0]) < 60 and abs(a[1] - b[1]) < 50 and stays(n, a[2], b[2]) and (d['cut'] or not (p := before(n)) or not near(p, a[2], b[2])):  # said where it begins
                    w = next((k for k in (a[2], b[2]) if any(e[0] == k for e in d['enter'])), b[2])  # whoever has just come steps aside, to where most room is
                    rest = [v[1] for k, v in after.items() if k != w]
                    step = max((-300, 300, -600, 600), key=lambda s: (abs(after[w][1] + s) <= 1000 and min(abs(after[w][1] + s - x) for x in rest) >= 200, -abs(s), min(abs(after[w][1] + s - x) for x in rest)))
                    say('两人重叠', n, f'“{called(a[2])}”与“{called(b[2])}”站在同一处，立绘互相遮住。', {'actions': [*acts(n.row), [w, 3004, step, 0]]}, w)
            for k, v in after.items():
                if abs(v[1]) > 1700:
                    say('移出画面', n, f'“{called(k)}”被移到画面之外（横坐标 {v[1]:g}），但没有退场。', '3004 的距离按当前位置累加，改小距离；离开时写 exit。', k)
            if int(num(event.get('type'))) in (2, 520, 522) and len(on) == 2 and 0 in on and not n.phone and all(k.did['cut'] or len(k.did['on']) != 2 for _, k in ahead(n, 1)):
                apart = lambda k: not k.phone and len(k.did['on']) == 2 and 0 in k.did['on'] and abs((lambda v: v[0][1] - v[1][1])(list(k.did['on'].values()))) >= 1400
                m, p, came = 0, n, None
                while p is not None and m < 500 and (apart(p) or m and len(p.did['on']) < 2):  # back to where the scene begins
                    m, came = m + 1, p if any(e[0] == 0 for e in p.did['enter']) else came
                    p = None if p.did['cut'] else before(p)
                if m >= 8 and came is not None and p is None:
                    say('一直分站两端', came, f'两人在这一场的 {m} 句里一直分站左右两端，隔着整个舞台。原版人物剧情的两人场次只有 5% 这样站，多为相距 300 至 800。', {'cast': {0: 3}}, 0, False)
            if len(after) == 2 and n.who:
                (a, _), (b, _) = sorted(after.items(), key=lambda q: q[1][1])
                bad = lambda k: len(k.did['after']) == 2 and (lambda s: s[0][1][1] < s[1][1][1] and s[0][1][3] == 1 and s[1][1][3] == -1)(sorted(k.did['after'].items(), key=lambda q: q[1][1]))
                m, p = 0, n
                while p is not None and m < 6 and bad(p):
                    m, p = m + 1, before(p)
                if m >= 6:
                    say('背对背说话', n, f'“{called(a)}”与“{called(b)}”一直背对着对方说话。', '登场时左侧的人写 [人物,3007,0]，右侧的人不写；中途用 [人物,3005,0] 转回来。')
            # ── effects on the screen ──
            if d['error']:
                say('通话缺少接听人', n, '开始通话时接电话的人不在台上，游戏会在这一句报错。', '在这一句或之前用 enter 让接电话的人站左侧或右侧。')
            if n.code == 4007 and n.phone and n.phone[2] in on and on[n.phone[2]][0] == 3:
                say('通话站在中间', n, f'“{called(n.phone[2])}”站在中间，分屏时会被对方的半边画面盖住。', {'cast': {n.phone[2]: 1}}, n.phone[2])
            if d['cut'] in ('new', 'same') and before(n) is not None and before(n).phone and n.phone and n.code != 4007:
                say('通话未挂断就换背景', n, '通话还没有结束就换了背景，之后登场的人都不会显示。', '在换背景之前的旁白句写 screen="挂电话"。')
            for w in n.who:
                if w in d['hidden']:
                    say('通话时看不到说话人', n, f'“{called(w)}”没有参加这次通话，说话时画面上没有人。', '先写 screen="挂电话"，再让此人说话。', w)
            if n.code == 4011 and n.par and num(n.par[0]) >= 1:
                if any(k >= 3 for k, _ in ahead(n, 4)) and not any(k.code in (4011, 4012, 4003) for _, k in ahead(n, 12)):
                    say('闭眼后没有睁眼', n, '画面闭眼后一直是黑的，后面还有多句剧情。', '在醒来或换场的那一句写 screen="睁眼"。')
            if n.code == 4006 and d['cut']:
                say('黑屏与换背景重复', n, '“稍后转场”与换背景写在同一句，会连续黑两次。', {'screen': '无'})
            if d['cut'] == 'behind' and n.code != 4017 and n.cg and n.cg[0] == 4015:
                say('插画未结束就换场', n, '插画还盖着画面，换背景看不到，台上的人也不会清空。', {'cg': 'end'})
            if n.code == 4015:
                p = before(n)
                while p is not None and p.code != 4015:
                    p = before(p)
                if p is not None and p.par[:1] != n.par[:1]:
                    say('同一走法两张插画', n, '一次经历里出现第二张整屏插画，原版一条走法最多一张。', '留给最重要的一刻，其余改用表情与动作。', sure=False)
                if [k for k, x in ahead(n, 2, lambda x: x.code == 4017) if x.code == 4017]:
                    say('插画一闪而过', n, '整屏插画只停留一两句，原版停留 7 至 13 句。', '把 cg="end" 移到 6 至 12 句之后。', sure=False)
            if n.narr and LATER.match(n.text) and not d['cut'] and n.back is not None and n.code != 4006:
                p = before(n)
                if not (p and (p.did['cut'] or p.code == 4006)) and any(k >= 3 for k, _ in ahead(n, 3)) and not any(k.did['cut'] or k.code == 4006 for _, k in ahead(n, 1)):
                    say('隔天没有转场', n, f'旁白已经写到“{LATER.match(n.text)[1]}”，画面仍停在原处，后面还有多句剧情。', {'background': '黑屏', 'anew': _anew(n, names, bgs)})
        # ── where branches meet ──
        meet = defaultdict(list)
        for n in lines:
            meet[n.t].append(n)
        for same in meet.values():
            if len(same) > 1 and not same[0].did['cut']:
                for w in {w for n in same for w in n.did['auto']}:
                    if any(w in n.did['before'] for n in same) and any(w not in n.did['before'] and w in n.did['auto'] for n in same):
                        say('汇合后有人不在台上', same[0], f'几条分支在这里汇合：有的分支里“{called(w)}”已经退场或没有登场，开口时才突然出现。', '在各分支的最后几句让台上的人一致，或在汇合的这一句换背景并重新安排登场。', w)
        # ── the whole event ──
        life = defaultdict(list)
        for n in lines:
            for k in n.did['on']:
                life[k].append(n)
        said, narrated = {w for n in lines for w in n.who}, ''.join(n.text for n in lines if n.narr)
        for k, seen in life.items():
            if k > 0 and k not in said and len({n.t for n in seen}) >= 30 and not any(int(a[0]) == k and int(a[1]) not in (*ENTER, 3007) for n in seen for a in acts(n.row)) and not any(x in narrated for x in names.get(k, ())):
                say('台上有人无事可做', seen[0], f'“{called(k)}”在台上 {len({n.t for n in seen})} 句，没有台词、动作，旁白也没有提到。', '在露面后写 exit，或给此人一句台词、一个反应。', k, False)
        if background and len(lines) > 3 and not int(num(lines[0].row.get('bg'))):  # of 1111 events of the original nine begin without one
            some = any(int(num(n.row.get('bg'))) > 0 for n in lines)
            say('没有背景', lines[0], '开头没有背景，换场之前会沿用触发前的画面。' if some else '整个事件没有写背景，会沿用触发前的画面。', '在第一句写 background，编号用 list_assets(kind="backgrounds") 查。')
    close = any(k == '挨在一起却隔得很远' for k, *_ in out)  # one of them goes over to the other there: another place to begin with would send them past
    return [f for f in out.values() if not (close and f['check'] == '一直分站两端')]


FEW = 3  # an event whose words ask for fewer changes of a face than that is too short to judge


def season(kind, stage):
    """The kind of event and the school stage its habits are kept under. A story of a main person that nothing is tied to yet counts
    as one of the main stories, except in 小学, where the original's early ones are plainer."""
    return f"{'人物主线' if kind == '人物支线' and stage != '小学' else kind}·{'小学' if stage == '小学' else '中学'}"


SORTS = {'表情': (3000,), '动作': (3001, 3002, 3004, 3005, 3008, 3009)}
SLIDING = ('人物主线', '人物支线', '表白', '学校与家庭大事', '路人', '节日', '新闻')  # of 692 such events of thirty lines and more twelve have nobody sliding in or out


def brings(event, kind):
    """Whether an event of this kind normally sets its own background."""
    return int(num(event.get('type'))) in (1, 2, 3, 4, 10, 12, 13, 14, 15, 16, 17, 20, 41, 42, 61, 63, 70, 71, 80, 90, 101, 102, 520, 522) and kind not in ('恋人短剧', '送礼反应', '场景物品', '活动')


def busy(nodes):
    """(lines with words, {'表情' | '动作': how many lines per hundred have one}, the longest run of speech without narration)."""
    first = {}
    for n in nodes:
        if n.text:
            first.setdefault(n.t, n)
    lines = list(first.values())
    share = lambda codes: round(100 * sum(any(int(a[1]) in codes and (codes != (3000,) or person_key(int(a[0])) in data()['faces']['people']) for a in acts(n.row)) for n in lines) / max(1, len(lines)), 1)
    run = 0
    for n in lines:
        m, p = 0, n
        while p is not None and not p.narr:
            m, p = m + 1, before(p)
        run = max(run, m)
    return len(lines), {k: share(v) for k, v in SORTS.items()}, run


def acted(nodes, *, kind, people, stage='', stages=(), sex=0, lover=False, own_faces=()):
    """Faces and movements against the habits of the original: numbers that show nothing, faces that say the opposite of the
    words, faces nobody takes back, and whole events with far too few or too many. `stages` are the school stages in which the event
    can come; without any nothing is said about missing pictures. `own_faces`: whom the mod has given pictures of its own."""
    out, called = {}, lambda w: '主角' if w == 0 else next(iter((people.get(w) or {}).get('names') or ()), None) or str(w)
    bring, limits = {**NAMES(), **people}, data()['limits']
    usual = stage and data()['habits'].get(season(kind, stage)) or data()['habits'].get(kind) or {}

    def say(kind_, node, problem, fix, person=None, sure=True, **more):
        out.setdefault((kind_, node.t, person), {'check': kind_, 'line': node.t, 'person': person, 'problem': problem, 'fix': fix, 'sure': sure, 'text': node.text[:40], **more})
    lines = [n for n in nodes if n.text]
    if not lines:
        return []
    count, share, run = busy(nodes)
    has = lambda w: faces(w, stage, sex) if w not in own_faces and person_key(w, stage, sex) in data()['faces']['people'] else None
    call, wanted, there, vain, again, made, light = {}, 0, 0, [], [], 0, []
    for n in lines:
        d, p = n.did, before(n)
        q = next((k for _, k in ahead(n, 1)), None)
        line = {'who': n.who or [-1], 'x': str(n.row.get('content') or ''), 'on': list(d['on'])}
        back = lambda k: {'who': k.who or [-1], 'x': str(k.row.get('content') or '')} if k else None
        written = {int(a[0]): int(num(a[2])) for a in acts(n.row) if int(a[1]) == 3000 and len(a) > 2}
        for w, face in written.items():
            pics = has(w)
            if face and w not in drawn() and w not in own_faces:
                vain.append((n, w, face))
            if pics and len(pics) > 2:
                same, was = same_face(w, stage, sex), d['poses'].get(w, (0, 0))[0]
                made += 1
                if w in d['before'] and w not in d['cleared'] and same.get(face, 0) == same.get(was, 0):
                    again.append((n, w, face))
            if pics and stages and all(face not in same_face(w, s, g) for s in stages for g in ((sex,) if w or sex is not None else (0, 1))):
                felt = MEANS.get(face, '平静')
                say('没有这个表情', n, f'“{called(w)}”{stage}没有编号 {face} 的画面，显示的是默认表情。', {'expressions': {w: express(w, felt, stage, sex)}}, w)
        for w in d['on']:
            if not has(w) or len(has(w)) < 3:
                continue
            now, age = d['poses'].get(w, (0, 0))
            now, face = same_face(w, stage, sex).get(now, 0), written.get(w)
            guess = None
            if w in line['who'] or n.narr and clauses(line['x'], w, line['on'], bring):
                guess = likely(line, w, stage=stage, sex=sex or 0, lover=lover, prev=back(p), after=back(q), now=now, age=age, fresh=w not in d['before'], people=bring)
            if guess:
                wanted, there = wanted + guess['change'], there + (w in written)
                light += [(guess['change'], n, w)] if w in written else []
            if guess and face and guess['faces']:
                best, sure = guess['faces'][0]
                mine = same_face(w, stage, sex).get(face, face)
                its = next((s for k, s in guess['faces'] if k == mine), 0)
                if MEANS.get(best) in OPPOSED.get(MEANS.get(mine), ()) and sure >= limits['opposed'] and its < .04 and w in line['who']:
                    say('表情与文字相反', n, f'“{called(w)}”的表情是“{MEANS[mine]}”，这句台词在原版中多为“{MEANS[best]}”。', {'expressions': {w: best}}, w, False)
            if guess and face is None:
                if w in line['who'] and MEANS.get(now) in ('惊讶', '高兴', '害羞', '得意', '尴尬') and age >= limits['held'].get(MEANS[now], 99) and sum(w in k.who for k in _since(n, age)) >= 8:
                    say('表情没有收回', n, f'“{called(w)}”的“{MEANS.get(now)}”已保持 {age} 句，原版一般只保持 {data()["lasts"].get(MEANS.get(now), [2, 4])[0]} 至 {data()["lasts"].get(MEANS.get(now), [2, 4])[1]} 句。', {'expressions': {w: 0}}, w, False)
                if guess['faces']:
                    call.setdefault((n.t, w), (guess['change'] * guess['faces'][0][1], n, w, guess['faces'][0][0], now))
    # ── the event as a whole ──
    if vain:
        who = '、'.join(dict.fromkeys(f'“{called(w)}”' for _, w, _ in vain))
        say('表情不会显示', vain[0][0], f'{who}只有一张立绘，写了 {len(vain)} 处表情，画面不会变化。原版的配角不换表情，情绪写在台词里，约每十句用一次气泡、摇晃或跳动。', {'again': True}, lines=[])
    same_ = {(n.t, w) for n, w, _ in again}
    bound = data()['limits'].get('dense', {}).get(kind) if 10 <= count < 20 else (usual.get('表情') or (0, 0, 0, None))[3] if count >= 20 and usual else None
    if len(again) >= 2 and len(again) >= made / 3:
        who = '、'.join(dict.fromkeys(f'“{called(w)}”' for _, w, _ in again))
        say('表情重复', again[0][0], f'{made} 处表情中有 {len(again)} 处与此人当时的表情是同一张画面，写了没有变化：{who}。', '去掉 lines 中的表情，画面不变；要表现情绪加重，用停顿、摇晃、跳动或靠近。', sure=bound is not None and share['表情'] > bound, lines=[{'line': n.t, 'person': w, 'drop': True, 'text': n.text[:24]} for n, w, _ in again[:8]])
        share['表情'] -= 100 * len({t for t, _ in same_}) / count  # without them there may be few enough: then they alone are the mistake
    spare = lambda most: [{'line': n.t, 'person': w, 'drop': True, 'text': n.text[:24]} for _, n, w in sorted(light, key=lambda x: ((x[1].t, x[2]) not in same_, x[0]))[:max(1, min(8, math.ceil((share['表情'] - most) * count / 100)))]]
    if 10 <= count < 20 and bound and share['表情'] > bound:
        say('表情太多', lines[0], f'{count} 句中有 {round(count * share["表情"] / 100)} 句改变表情，原版同样长短的{kind}最多约 {bound:.0f}%。', '只留情绪转折的几处。lines 是原版最不会换表情的几句，核对后去掉。', lines=spare(bound))
    few = data()['few'].get(season(kind, stage)) if stage else None  # without a school stage there is nothing to hold it against
    best = sorted((v for v in call.values() if v[3] != v[4] and not v[4]), key=lambda v: -v[0])
    if few is not None and wanted >= FEW and there < wanted * few + .01 and best:
        some = [{'line': n.t, 'person': w, 'face': f, 'text': n.text[:24]} for _, n, w, f, _ in best[:max(3, min(6, round(wanted / 2)))]]
        say('表情太少', best[0][1], f'{count} 句中{"只有 " + str(there) + " 处" if there else "没有一处"}改变表情，原版写这样的台词与旁白约有 {wanted:.0f} 处。', '最应当改变表情的句子见 lines，核对情绪后写入；其余用 suggest_staging 补齐。', lines=some)
    if count >= 20 and usual:
        low, high = usual.get('表情') or (0, 0, 0, 999), usual.get('动作') or (0, 0, 0, 999)
        if share['表情'] > low[3]:
            say('表情太多', lines[0], f'每百句有 {share["表情"]:g} 句改变表情，原版同类为 {low[1]:g} 至 {low[2]:g} 句。', '听别人说话时不换表情，平淡的陈述句保持原样。lines 是原版最不会换表情的几句，核对后去掉。', lines=spare(low[2]))
        if share['动作'] < high[0]:
            some = [{'line': n.t, 'person': g[0], 'move': g[1], 'text': n.text[:24]} for n in lines for g in [_call(n, bring)] if g][:6]
            say('动作太少', lines[0], f'每百句有 {share["动作"]:g} 句带动作，原版同类为 {high[1]:g} 至 {high[2]:g} 句。', '写到转身、坐下、靠近、递东西的句子加上对应动作' + ('，见 lines。' if some else '，用 suggest_staging 补齐。'), **({'lines': some} if some else {}))
        if share['动作'] > high[3]:
            say('动作太多', lines[0], f'每百句有 {share["动作"]:g} 句带动作，原版同类为 {high[1]:g} 至 {high[2]:g} 句。', '只在文字写到动作的句子上保留。')
    if kind in SLIDING and count >= 30 and not any(int(a[1]) in (1001, 2001) for n in lines for a in acts(n.row)):
        some = [{'line': n.t, 'person': int(a[0]), 'move': [int(a[0]), 1001, 0, a[3], 0, *([2] if a[3] == 3 else [])], 'text': n.text[:24]} for n in {n.t: n for n in lines}.values() for a in acts(n.row)
                if int(a[1]) == 1002 and len(a) > 3 and a[3] in (2, 3) and not any(b[0] == a[0] and int(b[1]) in (3005, 3007) for b in acts(n.row)) and
                strolls(int(a[0]), {'who': n.who or [-1], 'x': str(n.row.get('content') or ''), 'on': list(n.did['on'])}, 'event' if n is lines[0] else 'scene' if n.did['cut'] in ('new', 'first') else 'mid', len(n.did['enter']), bring) is not False][:6]
        say('没有滑入滑出', lines[0], f'{count} 句里没有一个人滑入或滑出，都是原地出现、原地消失。原版三十句以上的{kind} 97% 有，登场约六成用滑入。', '走来的人用滑入，走开的人用滑出' + ('，见 lines。' if some else '：在 actions 中写 ["人物", "滑入", "左"] 或 ["人物", "滑出", "右"]。'), **({'lines': some} if some else {}))
    if run > limits['run']:
        n = next(k for k in lines if _speech(k) == run)
        say('台词过密', n, f'连续 {run} 句都是台词，原版连续台词 88% 不超过 5 句。', '中间插入你的一个念头或误会，或让一件事打断谈话。', sure=False)
    return list(out.values())


def _speech(n):
    m = 0
    while n is not None and not n.narr:
        m, n = m + 1, before(n)
    return m


def _since(n, age):
    out = []
    while n is not None and len(out) <= age:
        out.append(n)
        n = before(n)
    return out


def _call(n, people):
    """(person, raw movement) the words of a line ask for and it does not have."""
    x, on, at = str(n.row.get('content') or ''), list(n.did['on']), {k: v[1:] for k, v in n.did['before'].items() if k in n.did['on']}
    for w in n.who or on:
        if not any(int(a[0]) == w and int(a[1]) in SORTS['动作'] for a in acts(n.row)):
            side = 'said' if n.who else 'narr'
            for share, name, clause in deeds(directions(x) if n.who else doing(x, w, on, people), side)[:1]:
                if share >= .4 and (move := performed(w, name, clause, x, at, people, side)):
                    return w, move
    return None


# ── what is given ──
VALUES = {0: '心情', 1: '智力', 2: '情商', 3: '信任', 4: '体魄', 7: '精力', 10: '阅历', 11: '热情', 30: '零花钱', 100: '成就', 300: '学习压力', 301: '动力', 302: '学习效率', 303: '策略点', 501: '正直', 502: '叛逆', 503: '贪婪', 505: '冷静', 506: '勇敢', 520: '亲密度'}
NUMBER = {v: k for k, v in VALUES.items()}
MONEY = {'+': (5, 8, 12), '-': (4, 10, 20)}
AT_CHOICE = {'正直', '勇敢', '冷静', '叛逆', '提示'}  # given at once, on the first line behind the option
TERM = ['小学', '初中', '高中']


def gain(row):
    """(what an effect gives, how much, whether that is counted in shares of the school stage, for whom), or None for anything but a value."""
    a, b = int(row[0]), int(row[1])
    if a == 1 and b in (1, 22) and len(row) > 3 and int(num(row[2])) in VALUES:
        return VALUES[int(row[2])], num(row[3]), b == 22, None
    if a == 20 and b in (1, 22) and len(row) > 3:
        return '好感', num(row[3]), b == 22, int(num(row[2]))
    if a == 30 and b == 30 and len(row) > 3:
        return '学科进度', num(row[3]), True, None
    return None


def shares(name, amount, relative, stage):
    """An amount in the unit the original's table counts in: shares for the values of the protagonist, plain numbers for 好感 and 亲密度."""
    at = TERM.index(stage) if stage in TERM else 1
    if name == '好感':
        return amount * (2, 4, 6)[at] if relative else amount
    unit = data()['effects']['unit'].get(str(NUMBER.get(name)))
    if name == '亲密度':
        return amount * (unit or (2, 3, 4))[at] if relative else amount
    return amount if relative or not unit else amount / unit[at]


def turning(name, amount):
    """The beginning of a love and the end of a friendship: no amounts but turns of the story."""
    return name == '亲密度' and amount >= 100 or name == '好感' and amount <= -100


def judge(name, amount, relative, stage, kind):
    """What is unusual about one effect, or None."""
    if turning(name, amount):
        return None
    ranges = data()['effects']['ranges']
    top = ranges['amount'].get(name + ('-' if amount < 0 else '+'))
    size = abs(shares(name, amount, relative, stage))
    if top and size > top['顶'] * (1.8 if stage or relative or name in ('好感', '亲密度') else 2.5):
        return size, top
    return None


def usual(name, sign, stage, who=0):
    """The effect in the way the original writes it."""
    at = TERM.index(stage) if stage in TERM else 1
    if name == '好感':
        return [20, 1, who, 5 * sign]
    if name == '亲密度':
        return [1, 1, 520, 2 * sign]
    if name == '零花钱':
        return [1, 1, 30, sign * MONEY['+' if sign > 0 else '-'][at]]
    return [1, 22, NUMBER[name], sign] if name in NUMBER else None


def terms(grades):
    grades = set(grades)
    return tuple(s for s, some in (('小学', range(0, 7)), ('初中', range(7, 10)), ('高中', range(10, 13))) if grades & set(some))


def stages(row):
    """The school stages in which an event can come, when its conditions say anything about time."""
    if not any(int(c[0]) in (1, 2) and holds(c, 1) is not None and c[:2] != [2, 8] for c in conditions(row) if len(c) > 2):
        return ()
    return terms(data()['times']['rounds'][n][4] for n in rounds(row))


def attitude(text):
    return [k for k, v in data()['effects']['attitudes'].items() if text and re.search(v['words'], text)]


def reward(kind, stage, option, who=0):
    """What the original most often gives behind an option with such words: (what, how often, the row, where it is written), or None when
    the words tell nothing."""
    t, at = data()['effects']['tables'], [data()['effects']['tables']['attitude'][a] for a in attitude(option) if a in data()['effects']['tables']['attitude']]
    if not at:
        return None

    def share(x):
        base = (t['all'].get(x, 0) + .05) / (t['all']['n'] + .1)
        p = base
        for key, m in ((kind, 6), (f"{kind}·{stage[0] if stage in TERM else '?'}", 10)):
            c = t['kind'].get(key)
            p = (c.get(x, 0) + m * p) / (c['n'] + m) if c else p
        lift = sum(math.log((c.get(x, 0) + 3 * base) / (c['n'] + 3) / base) for c in at) / len(at)
        o = p / (1 - min(p, .98)) * math.exp(.7 * lift)
        return o / (1 + o)
    p, x = max((share(x), x) for x in t['all'] if x not in ('n', 'any') and usual(x.rstrip('+-'), 1, stage))
    return x, p, usual(x.rstrip('+-'), -1 if x[-1] == '-' else 1, stage, who), '选项后第一句' if x.rstrip('+-') in AT_CHOICE else '该支的结尾一句'


def chosen(event, talks, options, nodes, *, kind, stage='', people=None, cited=()):
    """Effects and options against the habits of the original. `cited` are the options conditions of the mod ask for."""
    out, seen, limits = [], set(), data()['limits']
    called = lambda w: next(iter(((people or {}).get(w) or {}).get('names') or ()), None) or str(w)

    def say(kind_, node, problem, fix, sure=True, **more):
        if (kind_, node.t, more.get('option')) not in seen:
            seen.add((kind_, node.t, more.get('option')))
            out.append({'check': kind_, 'line': node.t, 'person': None, 'problem': problem, 'fix': fix, 'sure': sure, 'text': node.text[:40], **more})

    def look(node, given_, where, option=None):
        for e in given_:
            g = gain(e)
            odd = judge(*g[:3], stage, kind) if g else None
            if odd:
                name, amount, relative, who = g
                size, top = odd
                plain = name in ('好感', '亲密度')
                right = usual(name, -1 if amount < 0 else 1, stage, who or 0)
                say('数值过大', node, f'{where}{f"“{called(who)}”的" if who else ""}{name}一次变化 {amount:+g}' + ('' if plain or relative else f'，约 {size:.3g} 份') + f'，原版常用 {top["常"]:g}{"" if plain else " 份"}，最多 {top["顶"]:g}{"" if plain else " 份"}。',
                    {'effect': [right if x is e else x for x in given_]} if option is None and right else f'改为 {json.dumps(right)}。' if right else '改小数值。', option=option)
    for n in nodes:
        if n.text or rows(n.row, 'effect'):
            look(n, rows(n.row, 'effect'), '')
        real = [o for o in ints(n.row.get('option')) if o not in CLOSING and str(o) in options]
        for o in real:
            for f in ('effect', 'effect2'):
                look(n, rows(options[str(o)], f), f'选项“{words(options[str(o)])[:12]}”的', o)
        if len(real) < 2:
            continue
        result = {json.dumps([(options[str(o)] or {}).get(k) or [] for k in ('talkId', 'talkId2', 'effect', 'effect2', 'check', 'miniGame', 'nextEvtId')], sort_keys=True) for o in real}
        if len(result) == 1 and not set(real) & set(cited):
            known = [(words(options[str(o)])[:8], g) for o in real for g in [reward(kind, stage, words(options[str(o)]))] if g and g[1] >= .15]
            say('选项没有区别', n, f'{len(real)} 个选项的走向与效果完全相同，选哪一个都一样。', '用 set_options 给每个选项写不同的 lines，至少让对方的反应不同。' + ''.join(f'要给数值时，“{o}”一类在原版常给{g[0]}：{json.dumps(g[2])}，写在{g[3]}。' for o, g in known[:2]))
        for o in real:
            text, most = words(options[str(o)]), limits.get('words', 10)
            size = len(re.sub(r'\W', '', text))
            if re.fullmatch('[（(].*[）)]', text):
                say('选项写成括号', n, f'选项“{text[:12]}”整句写在括号里，原版三千多个选项没有这种写法。', '去掉括号，直接写动作，如“继续扒饭”。', option=o)
            elif size > most and kind not in ('行动小事件', '活动', '其他'):
                say('选项文字过长', n, f'选项“{text[:16]}”有 {size} 个字，原版 99% 不超过 {most} 个字，多为 4 个字。', '只写做什么，说明与理由放进选项后的第一句。', False, option=o)
        if len(real) > limits['options'].get(kind, limits['options']['其他']):
            say('选项过多', n, f'一次给出 {len(real)} 个选项，原版同类多为 2 个，最多 {limits["options"].get(kind, limits["options"]["其他"])} 个。', '合并相近的选项，或用 max_options 每次抽取几个显示。', False)
    if limits['gives'].get(kind) and nodes and not any(rows(r, f) for n in nodes for r in (n.row, *[options.get(str(o)) for o in ints(n.row.get('option')) if o not in (1, 10, 11, 12, -11)]) for f in ('effect', 'effect2')) and not any({10, 11, 12, -11} & set(ints(n.row.get('option'))) for n in nodes):
        end = max((n for n in nodes if not n.next and n.text), key=lambda n: n.depth, default=None)
        if end is not None:
            say('没有给任何效果', end, f'整个事件没有任何效果，原版{kind}有 {limits["gives"][kind]:.0%} 会给一项。', f'在结尾一句给一项，常见为心情或阅历 1 份：{json.dumps({"effect": [[1, 22, 10, 1]]})}，按剧情选择属性，见专题“效果与数值”。', False)
    most = max((_total(n) for n in nodes if not n.next), default=0)
    if most > limits['gains'].get(kind, 99):
        end = max((n for n in nodes if not n.next), key=_total)
        say('一次给得太多', end, f'一次走法改变 {most} 项数值，原版同类最多 {limits["gains"][kind]} 项，多数为 0 或 1 项。', '只保留与剧情最相关的一项。', False)
    return out


NAMELESS = (12, 19, 46)  # lines of a story at home, at school or in town that names nobody: 83 events of the original that wait for one another. Where two people speak or something is chosen, 59 of 61 have twelve and more


def shaped(event, nodes, *, kind, stage='', new=False, story=False):
    """The course of an event as a whole: one that is over before the original has reached its turning point, one that breaks off on
    somebody's words. `new`: it has just been written, and is held against what is usual, not against what is rare. `story`: it is a chapter of an outline."""
    out, npc, code, limits = [], int(num(event.get('npc'))), int(num(event.get('type'))), data()['limits']
    ends = [e for e in (n if n.text else before(n) for n in nodes if not n.next) if e is not None]
    if not ends:
        return out
    chapter = kind in ('人物主线', '人物支线') and npc > 0 or npc in drawn() - {0} and code == 101
    key = season(kind if stage == '小学' and kind in ('人物主线', '人物支线') else '人物支线' if stage == '小学' else '人物主线', stage or '初中') if chapter else kind if kind in ('恋爱剧情', '表白') else {1: '按钮', 101: '按钮', 102: '按钮', 61: '路人', 63: '路人', 70: '电话', 71: '电话'}.get(code, '')
    home = new and not npc and key in ('', '按钮') and (code in (0, 1, 3, 101, 102) or 800 < code < 1000) and (key or story or conditions(event) and (  # a word in passing is none, nor is a piece another story leads to: that has no condition
        len({w for n in nodes for w in n.who if w > 0}) > 1 or any(len([o for o in ints(n.row.get('option')) if o not in CLOSING]) > 1 for n in nodes)))
    chapter = chapter and (npc in drawn() or stage != '小学')

    def far(n):
        m = 0
        while n is not None:
            m, n = m + bool(n.text), n.back
        return m
    longest, usual_ = max(map(far, ends)), NAMELESS if home else limits.get('length', {}).get(key) or limits.get('length', {}).get(kind)
    long_ = chapter or kind in ('恋爱剧情', '表白')
    if usual_ and longest < (usual_[1] * (.8 if long_ else 1) if new else usual_[0]) and (long_ or home or key and new):  # what has just been written is meant to be like most of them, not like the shortest
        out.append({'check': '篇幅偏短', 'line': ends[0].t, 'person': None, 'problem': f'一次看到 {longest} 句，原版同类 {75 if new else 98}% 不少于 {usual_[new]:.0f} 句，多为 {usual_[1]:.0f} 至 {usual_[2]:.0f} 句' + ('，分 3 至 4 场。' if long_ else '。'),
                    'fix': '作者没有限定篇幅时，补写起因、中段的转折与选择之后的反应，用 add_lines 写入。', 'sure': False, 'text': ends[0].text[:40]})
    if (chapter or kind in ('恋爱剧情', '表白', '电话')) and stage != '小学' and not any(e.narr for e in ends):
        out.append({'check': '结尾是台词', 'line': ends[0].t, 'person': None, 'problem': '剧情停在一句台词上，原版同类 96% 以旁白收尾。', 'fix': '用 add_lines 在后面补一句旁白，写你接下来去做什么、还有什么没想通，或刚才弄错了什么。', 'sure': False, 'text': ends[0].text[:40]})
    return out


GRADES = {n: i for i, n in enumerate(('一年级', '二年级', '三年级', '四年级', '五年级', '六年级', '初一', '初二', '初三', '高一', '高二', '高三'), 1)}
NOW_IN = re.compile(rf'(?<![一-鿿])(?:你|我|咱|咱们|你们|我们)?(?:都|已经|现在|如今|才|刚|这都|也)*(?:是|上|升|升上|升入|读|到)?({"|".join(GRADES)})(?:了|的人了|学生了|啦)|(?:今年|现在|眼下|如今)(?:你|我|咱们|我们)?(?:才|都|已经|刚)?(?:上|读|是)?({"|".join(GRADES)})')


SEASONS = {'寒假': (5,), '暑假': (6,), '(?:春天|开春|初春|春末|暮春)': (1,), '(?:夏天|盛夏|夏末|炎夏)': (2, 6), '(?:初夏|入夏)': (1, 2), '(?:秋天|入秋|初秋|深秋|秋末)': (3,), '(?:冬天|寒冬|深冬)': (4, 5), '入冬': (3, 4), '(?:除夕|大年|春节|元宵)': (5, 4), '(?:圣诞|平安夜)': (4,), '(?:国庆|中秋|教师节)': (3,), '(?:清明|(?<!一)五一(?!十))': (1,), '上学期': (3, 4, 5), '下学期': (1, 2, 6)}
OTHER_TIME = re.compile('从|自|还在|时候|放假|迎来|失去|阔别|了一个|已经放|级|[一二三][、和]|[和与跟]高|以前|当年|那年|那时|去年|前年|明年|记得|想起|小时候|后来|等到|到了|将来|以后|即将|快要|马上|当初|曾|直到|熬过|盼|像|仿佛|比|聊|说起|谈|定在|下个?|作业|计划|过后|之前|准备|安排|整个|像是|要是|如果|还有(?!点|些)|前的|后的|结束|一到|每')


MONTH = re.compile('^[^一二三四五六七八九十\\d说问等约定要将续像过]{0,5}(?:20[01]\\d ?年)?(十[一二]?|[一二三四五六七八九]|1[0-2]|[1-9]) ?月(?!份?考|饼|亮|光|球|票|台|经|薪|色|季|牙|将|初[一二三四五六七八九十]|十五|的时候)')  # “三月的风”, not “将在5月份举行” and no feast of the old calendar
OF_MONTH = {**dict.fromkeys((3, 4, 5), 1), 6: 2, 7: 6, 8: 6, **dict.fromkeys((9, 10, 11), 3), 12: 4, 1: 5, 2: 5}


def dating(text):
    """(year, season, grade, whether a round is such a one) for every clause of a text that says when it happens."""
    d = data()['times']['rounds']
    for c in re.split('[，。！？；…、]+', body(text)):
        c = re.sub('^(?:一?转眼|很快|不知不觉)[间就又已经]*到了?', '', c)
        month = MONTH.match(c)
        if OTHER_TIME.search(re.sub('[一二三四五六]年级', '', c[:month.end()] + c[month.end():][:2].replace('像', '') if month else c)):
            continue
        year, term = re.search(r'(20[01]\d) ?年', c), next(((m[0], sorts) for w, sorts in SEASONS.items() for m in [re.search(w + '(?!作业|工)', c)] if m), None)
        if month and not term:
            n = month[1]
            term = n + '月', (OF_MONTH[int(n) if n.isdigit() else '一二三四五六七八九十'.find(n[-1]) + 1 + 10 * (len(n) > 1)],)
        grade = next((g for g in GRADES if re.search(g + '(?!的?(?:学[长姐生]|新生|师[兄姐]|同学|老师|教室|教学?楼|走廊|班|们|组|那边))', c)), None)

        def fits(r, year=year, term=term, grade=grade):
            sort = 5 if d[r][3] == 4 and d[r][4] < 7 and term and 5 in term[1] else 6 if d[r][3] == 2 and d[r][4] < 7 and term and 6 in term[1] else d[r][3]  # 小学 has its holidays inside winter and summer
            return (not year or d[r][0] == int(year[1])) and (not term or sort in term[1]) and (not grade or d[r][4] == GRADES[grade])
        if year or term or grade:
            yield year, term, grade, fits


def opened(nodes, open_):
    """The words of the first lines of narration for a time of year or a grade in which the event does not come. Of the original's own events with
    such an opening none says it wrongly in more than one of a hundred."""
    d = data()['times']['rounds']
    for n in [n for n in nodes if n.text][:3] if open_ else ():
        for year, term, grade, fits in dating(n.text) if n.narr else ():
            if not all(map(fits, open_)):
                when = {1: '春', 2: '夏', 3: '秋', 4: '冬', 5: '寒假', 6: '暑假'}[term[1][0]] if term and '学期' not in term[0] else term[0] if term and grade else ''
                near = min((r for r in d if fits(r)), key=lambda r: (r < open_[0], min(abs(r - o) for o in open_), r), default=None)  # later rather than earlier: what happens before it stays before it
                time = f'{year[1]}年{when}' if year else grade + when if grade else {'grade': [list(GRADES)[g - 1] for g in (max(1, d[open_[0]][4]), d[open_[-1]][4])], 'season': when} if len(open_) > 6 and when else f'{d[near][0]}年{when}' if near and when else None
                return n, ''.join([year[0] if year else '', grade or '', term[0] if term else '']), [r for r in open_ if not fits(r)], time
    return None


def dated(nodes, grades, open_=()):
    """A line that says which grade the protagonist is in, in an event that can come in another one. The original writes the grade down in
    seven places altogether. `open_`: the rounds in which the event comes, if its own conditions say so."""
    off = opened(nodes, open_)
    if off:
        n, said, wrong, time = off
        (year, _, _, sort, grade, *_), names = data()['times']['rounds'][wrong[0]], ['学前', *GRADES]
        return [{'check': '时间与开头不符', 'line': n.t, 'person': None, 'problem': f"开头写着“{said}”，这件事却" + ('没有限定时间，其他时候也会出现。' if len(open_) == len(data()['times']['rounds']) else f"在{year}年{('春', '夏', '秋', '冬', '寒假', '暑假')[sort - 1]}（{names[grade]}）{'也会' if len(open_) > 1 else ''}出现。"), 'time': time,
                 'fix': None if time else '改写开头的时间，或用 update_event 的 time 限定到那个时候。', 'sure': True, 'text': n.text[:40]}]
    if not grades or any(int(c[0]) == 1 for n in nodes for c in rows(n.row, 'check')):
        return []
    for n in nodes:
        m = NOW_IN.search(n.text)
        at = m and GRADES[m[1] or m[2]]
        if at and grades != {at}:
            named = [g for g, i in GRADES.items() if i in grades]
            return [{'check': '年级写死', 'line': n.t, 'person': None, 'problem': f'台词说现在是“{m[1] or m[2]}”，这件事却在{named[0]}{"至" + named[-1] if len(named) > 1 else ""}都会出现。', 'grade': m[1] or m[2],
                     'fix': None, 'sure': True, 'text': n.text[:40]}]
    return []


SETS_OUT = re.compile('马上(?:过去|过来|就来|就到|去找|赶)|这就(?:过去|过来|去|来)|立刻(?:赶|出发|过去|动身)|赶(?:了)?过去|赶往|冲(?:出|进|下)了?|夺门|抓起(?:外套|书包|钥匙|雨?伞)|我等你|等着我|在那(?:儿|里)?别动')
PASSED = re.compile('第二天|次日|隔天|翌日|[几一两三半][天日周年月]|几个月|过了|后来|周[一二三四五六日末]|星期|这天|清晨|早上|早晨|上午|中午|下午|傍晚|放学|课间|午休|假期|寒假|暑假|今天|最近|终于|自从|之后|以来|已经|许久|好久|新学期')


def at_once(ends, opening):
    """Whether a story that has to wait for the next round goes on in the same moment: somebody sets out on the last lines, and the next
    event opens without a word about the time between. Not one of the 435 such steps of the original does."""
    return next((n for e in ends for n in (e, before(e)) if n is not None and SETS_OUT.search(n.text)), None) if not PASSED.search(opening or '') else None


def _total(end):
    names, n, guard = set(), end, 0
    while n is not None and guard < 2000:
        names |= {(g[0], g[3]) for e in rows(n.row, 'effect') for g in [gain(e)] if g}
        n, guard = n.back, guard + 1
    return len(names)


# ── when it comes ──
SHORT = {(1, 0): 4, (1, 3): 4, (2, 3): 4, (2, 20): 4, (2, 30): 4, (2, 110): 4, (7, 0): 4, (7, 1): 4, (7, -1): 4, (7, 5): 4, (4, 1): 4, (4, 2): 4, (4, 3): 5, (4, 44): 4, (4, -44): 4, (52, 2): 4, (8, 5): 4, (111, 1): 5, (111, -1): 5, (111, 2): 5}


def conditions(row):
    return [c for c in row.get('condition') or [] if isinstance(c, list) and c and all(isinstance(v, (int, float)) for v in c)]


def odds(row):
    """How likely the game takes an event in a round in which everything else holds (IsMatchProbability)."""
    r, p = num(row.get('rate')), row.get('probability') or []
    return min(1, r if r > 0 else p[0] if len(p) == 1 else p[1] if len(p) == 2 and p[0] == 1 else 0)


def holds(c, n):
    """Whether a condition about age, grade or date holds in round n, as the code decides; None when it is about something else."""
    d = data()['times']
    y, months, season, sort, grade, holiday = d['rounds'][n][:6]
    a, s, v, st, m = int(c[0]), int(c[1]), [int(x) for x in c[2:]], d['seasonTypes'], months[0]
    at = lambda year, month: next((k for k, r in d['rounds'].items() if r[0] == year and month in r[1]), 0)
    if a == 1:
        if s == 12:
            return {0: grade == v[1], 1: grade >= v[1], -1: grade <= v[1], 101: len(v) > 2 and v[1] <= grade <= v[-1]}.get(v[0], False)
        if s == 20:
            return grade <= 6 if v[0] == 1 else grade > 6 if v[0] == 2 else False
        if s == 0:
            return n == at(v[0] + 1995, (v[1] + 1) % 12 + 1)
        age = y - 1996 + (10 + m) / 12 if m < 3 else y - 1995 + (m - 2) / 12
        return {1: age >= v[0], 2: age <= v[0], 3: len(v) > 1 and v[0] <= age <= v[-1]}.get(s)
    if a == 2:
        return {0: lambda: n == v[0], 1: lambda: v[0] in months, 3: lambda: y == v[0] and season in st[v[1]], 4: lambda: season in st.get(v[0], []), -4: lambda: season not in st.get(v[0], []), 5: lambda: sort in v,
                8: lambda: holiday if v[0] == 1 else not holiday, 10: lambda: y == v[0], 20: lambda: v[0] <= y <= v[1], 11: lambda: y == v[0] and (v[1] if len(v) > 1 else 0) in months, 12: lambda: y % 2 == v[0] % 2,
                30: lambda: y > v[0] or y == v[0] and d['seasonOrder'][sort] >= d['seasonOrder'][v[1]], 100: lambda: n >= v[0], -100: lambda: n < v[0], 110: lambda: (y, m) >= (v[0], v[1])}.get(s, lambda: None)()
    return None


def _timed(row):
    return tuple(tuple(c) for c in conditions(row) if len(c) > 2 and int(c[0]) in (1, 2))


def rounds(row):
    """The rounds in which the time conditions of an event hold."""
    timed_ = _timed(row)
    return [n for n in data()['times']['rounds'] if all(holds(c, n) is not False for c in timed_)]


@lru_cache(4096)
def _span(timed_):
    """The first and the last round in which these time conditions hold. Those that never do say nothing about it."""
    open_ = [n for n in data()['times']['rounds'] if all(holds(c, n) is not False for c in timed_)] or [1, SENIOR]
    return open_[0], open_[-1]


def asked(c):
    """(1 event | 2 option | 3 line | 30 line of this round, whether it has to have happened, [numbers]) of a condition about the story."""
    if isinstance(c, list) and len(c) > 2 and c[0] == 3 and type(c[1]) in (int, float) and abs(c[1]) in (1, 2, 3, 30):
        return int(abs(c[1])), c[1] > 0, [int(v) for v in c[2:4] if type(v) in (int, float) and v]
    return None


SENIOR = 27  # the first round of 初一


def begins(event, row, homes, known, deep=0):
    """The first round in which an event can come, by its own conditions and by everything it waits for, and that some people are not met before 初一, unless its own time is over by then: a mod
    may tell of them earlier. firstRound of app.js does the same for the events of a mod, and takes what comes out here for those of the original. `row`(event): its record, or None;
    `homes`: (line → its event, option → its event); `known`: what has been worked out."""
    if event in known or deep > 200:
        return known.get(event, 1)
    known[event], mine, (line, option) = 1, row(event) or {}, homes
    try:
        at, last = _span(_timed(mine))
    except (IndexError, KeyError, TypeError, ValueError):  # a condition that makes no sense
        at, last = 1, SENIOR
    met = (data()['times']['persons'].get(int(num(mine.get('npc')))) or {}).get('fromRound', 0)
    at = max(at, SENIOR) if min(met, last) >= SENIOR or int(num(mine.get('type'))) in (11, 21, 22, 42, 500, 520, 521, 522, 523) else at
    for kind, happened, some in filter(None, map(asked, mine.get('condition') or [])):
        some = [v if kind == 1 else option(v) if kind == 2 else line(v) for v in some] if happened else []
        at = max(at, min((begins(e, row, homes, known, deep + 1) for e in some if row(e)), default=1))
    known[event] = at
    return at


def first_rounds(events):
    """{event: the first round in which it can come} for all events of the original, whose lines and options begin with the number of their event."""
    known = {}
    return {k: begins(int(k), lambda e: events.get(str(e)), (lambda t: t // 1000, lambda o: o // 100), known) for k in events if str(k).isdigit()}


# 好感 most players have won with somebody by the beginning of a grade, meeting them twice in three rounds. LATE: with people one meets in 初一
REACHED = {1: 10, 2: 15, 3: 20, 4: 30, 5: 40, 6: 50, 7: 60, 8: 80, 9: 90, 10: 110, 11: 120, 12: 140}
LATE = {7: 20, 8: 40, 9: 60, 10: 80, 11: 100, 12: 120}


def asks(npc, grade):
    """The 好感 a chapter with this person that can begin in this grade may ask for and still be seen."""
    known = data()['times']['persons'].get(npc)
    return REACHED.get(max(1, grade), 10) if known and known['fromRound'] < 27 else LATE.get(grade, REACHED.get(max(1, grade), 10) // 2)


def reachable(npc, open_):
    """The 好感 that can be there when a chapter closes which is open in these rounds. Meeting somebody gives 4, and few do it more than once a round;
    where one or two rounds are all there is, 3 a round is what can be counted on. None when it stays open to the end, or nobody knows since when they have met."""
    known = data()['times']['persons'].get(npc)
    if not known or not open_ or open_[-1] > 60:
        return None
    since = open_[-1] - known['fromRound']
    return max(0, 3 * since if len(open_) < 3 else 4 * (since + 3))


def festival(row, more=None):
    """(how bad, what) when an event of the calendar can only come in rounds in which its place is taken, else None. The calendar shows one event a round, the
    original's before any of a mod (CommonEvtMgr.AddEvt, kind 90). Four of the original's fourteen are always there: rounds 20, 22, 45 and 48. Two of those stay for
    the same season of the next two years until somebody has opened them. `more`: the mod's events by number, for what it has changed in them."""
    known, open_, taken = data()['times'], rounds(row), {}
    for k, (theirs, _) in known['festivals'].items():
        mine = (more or {}).get(k)
        theirs = theirs if not mine else rounds(mine) if odds(mine) >= 1 and all(int(c[0]) in (1, 2) for c in conditions(mine)) else []
        for r in theirs if k != int(num(row.get('id'))) else ():
            taken.setdefault(r, (known['events'][k][7], r == theirs[0]))
    if not open_ or any(r not in taken for r in open_):
        return None
    whose, at = '、'.join(dict.fromkeys(f'“{taken[r][0]}”' for r in open_)), '、'.join(map(called, open_))
    return (3, f'日历一个回合只出现一个节日，{at}的位置由原版的{whose}占用，本事件不会出现') if all(taken[r][1] for r in open_) else (2, f'日历一个回合只出现一个节日，{at}的位置先给原版的{whose}，只有往年已经翻看过它的玩家才看得到本事件')


def called(r):
    """A round by its year and season, as `time` takes it."""
    year, _, _, sort = data()['times']['rounds'][r][:4]
    return f"{year}年{('春', '夏', '秋', '冬', '寒假', '暑假')[sort - 1]}"


def wider(row, more=None, opening='', lessons=False):
    """The time for a chapter that comes in a round or two only: from then on, in 小学 as long as that lasts, until what waits for it is played
    by a button on a day of its own; what comes when people meet can wait. Its first words may name the grade, which ends it, or the season:
    then it is the same season of every year. `lessons`: it happens at school, which is closed in the holidays. None when that is no wider:
    whoever is met tells one story a round, so four rounds are the least. `more`: the other events by number, under 'waits' what each waits for."""
    d, open_, until, waits = data()['times']['rounds'], rounds(row), 61, (more or {}).get('waits') or {}
    before = lambda e: waits.get(int(num(e.get('id')))) or [v for c in conditions(e) if c[:2] == [3, 1] for v in c[2:4]]
    if not open_:
        return None
    todo, seen = [int(num(row.get('id')))], set()
    while todo:
        me = todo.pop()
        seen.add(me)
        for k, e in (more or {}).items():
            if isinstance(k, int) and isinstance(e, dict) and e.get('id') not in seen and me in before(e):
                theirs = rounds(e) or [1]
                if int(num(e.get('type'))) in (2, 522):
                    todo.append(int(num(e['id'])))
                    until = min(until, theirs[-1]) if len(theirs) > 3 else until  # nobody comes to it any more once that is over
                else:
                    until = min(until, theirs[0] - 1 if theirs[0] > open_[0] else theirs[-1])
    until = min(until, 26) if open_[0] <= 26 else until
    named, said = next((n for g, n in GRADES.items() if g in opening), 0), [fits for *_, fits in dating(opening)]
    until = max([r for r in range(open_[0], until + 1) if d[r][4] == named], default=until) if named else until
    some = [r for r in range(open_[0], until + 1) if all(fits(r) for fits in said)]
    if not some:
        return None
    if any(re.search(w, opening) for w in SEASONS) or any(term for _, term, _, _ in dating(opening)):
        some = [r for r in some if d[r][3] == d[some[0]][3]]
        time = {'grade': [list(GRADES)[max(1, d[r][4]) - 1] for r in (some[0], some[-1])], 'season': called(some[0])[5:]}
    else:
        some = [r for n, r in enumerate(some) if r == some[0] + n]
        time = {'from': called(some[0]), **({'to': called(some[-1])} if some[-1] < 61 else {}), **({'holiday': False} if lessons and some[-1] > 26 else {})}
    return time if len([r for r in some if not (lessons and d[r][5])]) > 3 else None


def timed(row, *, lit=False, more=None, strangers=(), opening='', lessons=False):
    """[(how bad, what, the fix)] about trigger, conditions, chance and times: 3 it never comes, 2 it comes at the wrong time, 1 unusual.
    lit: 'effect' when another story brings it up, 'action' when an action plays it. more: the other events of the mod by
    number. strangers: people of the mod nobody can meet. opening: its first lines. lessons: it begins at school."""
    d, t, cs, out = data()['times'], int(num(row.get('type'))), conditions(row), []
    me, npc, tr, more = int(num(row.get('id'))), int(num(row.get('npc'))), d['triggers'].get(t), more or {}
    say = lambda bad, what, **fix: out.append((bad, what, fix or None))
    own_ = npc not in d['persons'] and npc > 0
    if 800 <= t < 1000 and not tr:
        say(3, '该地点没有进出事件。可用的只有家、教学楼、操场、小卖部、游戏厅、书店、商场、电影院、游乐园、双子峰', when='社交时')
    if not tr:
        return out
    speaks = any(ints(row.get('talkId')))
    if lit == 'action' and t != 4:
        return out
    if not cs and lit != 'action' and (tr['again'] or not tr['empty'] and not lit and t != 4):
        say(3, '没有条件。该触发时机把空条件当作不满足，至少写年级、前置事件或好感中的一项')
    if tr['chance'] and odds(row) <= 0 and not lit:
        say(3, '触发概率为 0，也没有其他剧情引出', chance=1)
    if num(row.get('maxcount')) <= 0 and not lit:
        say(3, '触发次数为 0', times=1)
    if lit == 'effect' and t in (2, 20, 21, 22, 62, 520, 521, 522, 523):
        say(3, '由其他剧情引出对该触发时机无效，只对按钮、来电、场景物品、路人和进出地点有效', when='必选事件按钮')
    for c in cs:
        a, s, v = int(c[0]), int(c[1]) if len(c) > 1 else None, [int(x) for x in c[2:]]
        known = d['codes'].get(a)
        if known is None:
            say(1, f'条件 {c} 的类别不存在，游戏会忽略这一条')
            continue
        if known and s not in known or len(c) < SHORT.get((a, s), 3 if a not in (12, 52, 7, 999, 200) else 2):
            say(3, f'条件 {c} 的写法不存在，结果恒为不满足' if known and s not in known else f'条件 {c} 缺少数值，读取时会报错')
            continue
        if (a, s) == (1, 12) and (v[0] not in (0, 1, -1, 101) or any(not 0 <= g <= 12 for g in v[1:])):
            say(3, f'条件 {c} 的年级写法不成立，年级为 1 至 12，初一为 7，高一为 10')
        if (a, s) == (1, 20) and v[0] not in (1, 2):
            say(3, f'条件 {c} 恒为不满足：1 为小学，2 为中学。高中写 [1, 12, 1, 10]', time={'grade': ['高一', '高三']})
        if (a, s) == (2, 11) and len(v) > 1 and v[1] in (1, 2) and 2001 <= v[0] <= 2006:
            say(2, f'条件 {c} 指的是 {v[0]} 年末的冬季回合：小学的一、二月记在前一年，{v[0]} 年 {v[1]} 月写 [2, 11, {v[0] - 1}, 12]')
        if a == 0 and t in (0, 3, 20) or a == 0 and 800 <= t < 1000:
            say(2, '条件里写了随机。该触发时机在播放前会再判定一次，实际概率为两次相乘，改用 chance', chance=num(c[2], 1) if len(c) > 2 else 1)
        if (a, s) == (11, 1) and v and v[0]:
            say(2, f'条件 {c} 不区分人物，任何恋人都满足。指定恋人写 [52, 2, 1, 人物]')
        if (a, s) == (7, 0) and v[1] == -1:
            say(2, f'条件 {c} 表示任何关系，不表示绝交')
        if a == 3 and abs(s) in (1, 2, 3, 30):
            if abs(s) == 1 and len(v) > 2 and v[2] > 12:
                say(3, f'条件 {c} 的第三个编号被当成次数。一条最多写两个编号，其余用开关合并')
            elif abs(s) != 1 and len(v) > 2:
                say(2, f'条件 {c} 只读取前两个编号')
            if s == 1 and v[0] == me and len(v) < 2:
                say(3, '前置事件写成了自己', after='无')
    marks = {(int(c[1]), int(c[2])) for c in cs if int(c[0]) == 3 and len(c) == 3}
    if any((-s, x) in marks for s, x in marks if s > 0 and s != 30):
        say(3, '同一前置同时写了“已发生”和“未发生”')
    try:
        open_ = rounds(row)
    except (IndexError, KeyError):
        open_ = []
        say(3, '时间条件的数值不存在')
    if cs and not open_ and not any(b == 3 for b, *_ in out):
        off = any(int(c[0]) == 2 and int(c[1]) == 4 and int(c[2]) in (5, 6) for c in cs if len(c) > 2)
        say(3, '时间条件没有任何回合能同时满足' + ('。小学没有寒暑假回合，高三没有暑假' if off else ''))
    sex = next((int(c[2]) for c in cs if len(c) > 2 and int(c[0]) == 1 and int(c[1]) == 99), 0)
    person = d['persons'].get(npc)
    if t in (2, 20, 520, 522):
        if not npc:
            say(3, '没有写互动人物')
        elif own_ and (npc in strangers or npc not in more.get('people', (npc,))):
            say(3, '该人物不能结识，不会有社交。改用按钮、路人或来电，或把人物设为可社交', when='必选事件按钮')
        elif person and person['sex'] and sex and sex != person['sex']:
            say(3, f"“{person['name']}”只在{'男' if person['sex'] == 1 else '女'}主角的存档出现，性别条件相反")
    limit = reachable(npc, open_)
    if t in (1, 70, 71, 101, 102) and not lit and (person or own_ and npc in more.get('people', ()) and npc not in strangers) and cs and all(int(c[0]) in (0, 1, 2, 999) for c in cs):
        name = person['name'] if person else (more.get('names') or {}).get(npc) or '此人'
        say(2, f'没有要求主角已经认识“{name}”，还不认识此人的玩家也会遇到。原版由主要人物引出的{"来电" if t in (70, 71) else "按钮事件"}都写了好感或上一章', **({'favor': int(min(40, asks(npc, d['rounds'][open_[0]][4]) if open_ else 40, limit // 10 * 10 if limit is not None else 40))} if limit is None or limit > 9 else {}))
    if t == 22 and row.get('mapId'):
        say(3, '话题写了地点，游戏只取不写地点的话题', place='无')
    if t in (61, 63) and not (npc and row.get('mapId')):
        say(3, '路人事件要写人物和地点')
    liking = next((num(c[3]) for c in cs if len(c) > 3 and c[:2] == [7, 1] and int(c[2]) == npc), 0)
    if t in (2, 522) and [1 for c in cs if len(c) > 3 and c[:2] == [7, 1] and int(c[2]) != npc]:
        say(1, '好感条件写的是其他人物。原版 315 个人物章全部写事件自己的人物，对方可能尚未结识')
    for p in [int(c[2]) for c in cs if len(c) == 3 and c[:2] == [3, 1]]:
        e, r = d['events'].get(p), more.get(p)
        if p == me or not e and not r:
            continue
        theirs = rounds(r) if r else list(range(e[4][0], e[4][1] + 1)) if e[4] else []
        name = (r.get('title') if r else e[7]) or p
        if open_ and theirs and theirs[0] > open_[-1]:
            say(3, f'前置“{name}”最早在第 {theirs[0]} 回合，本事件到第 {open_[-1]} 回合已截止')
        their_sex = next((int(c[2]) for c in conditions(r) if len(c) > 2 and c[:2] == [1, 99]), 0) if r else e[3]
        if their_sex and sex and their_sex != sex:
            say(3, f"前置“{name}”只在{'男' if their_sex == 1 else '女'}主角的存档发生，性别条件相反")
        theirs = next((num(c[3]) for c in conditions(r) if len(c) > 3 and c[:2] == [7, 1] and int(c[2]) == npc), 0) if r and int(num(r.get('type'))) == 2 else e[5] if e and e[0] == 2 and e[1] == npc else 0
        if t == 2 and theirs and liking and liking < theirs:
            say(2, f'好感线 {liking:g} 低于前一章“{name}”的 {theirs:g}，前一章结束后的下一回合就会出现。原版相邻两章多相差 10', favor=theirs + 10)
    time = None
    if open_ and t in (2, 522) and len(open_) <= 3 and open_[-1] != 61:
        time = wider(row, more, opening, lessons or row.get('mapId') in (2, 3))
        say(2, f'只有 {len(open_)} 个回合能出现。“{"社交时" if t == 2 else "与恋人社交时"}”每人每回合只播一个，容易错过。' + ('原版 372 个社交剧情中 358 个开放 4 个回合以上，多数只限定最早的时间。只能发生在这一回合的，改用 when="必选事件按钮"' if time else '原版只开一两个回合的事件用必选事件按钮'), **({'time': time} if time else {'when': '必选事件按钮'}))
    if limit is not None and liking > limit and not time and (len(open_) < 3 or t in (2, 522)):  # opened wider it could wait until they know each other as well as that
        most, same = int(limit // 10 * 10), [r for r in range(open_[0], 62) if d['rounds'][r][3] == d['rounds'][open_[0]][3] and d['rounds'][r][4]]
        yearly = {'grade': [list(GRADES)[d['rounds'][r][4] - 1] for r in (same[0], same[-1])], 'season': called(same[0])[5:]} if len(same) > len(open_) and liking <= (reachable(npc, same) or liking) else None
        say(2, f'只开放 {len(open_)} 个回合，又要求好感 {liking:g}。从认识算起，那时多数玩家不超过 {most}，看不到这一章。原版这样写的 11 件中有 10 件在最后一回合' + (f'。不限定这一年时可以不改好感，time 写 {json.dumps(yearly, ensure_ascii=False)}，每年都有机会' if yearly else '')
            if len(open_) < 3 else f'好感线 {liking:g} 按每回合社交一次约在第 {liking / 4 + person["fromRound"]:.0f} 回合达到，本事件到第 {open_[-1]} 回合截止', favor=most)
    if open_ and t in (2, 522):
        if row.get('mapId') in (2, 3) and 0 < sum(d['rounds'][n][5] for n in open_) < len(open_) and not any(c[:2] == [2, 8] for c in cs):  # one that comes in a holiday only is about it
            say(2, '地点在学校，寒暑假也会出现。原版初中以后仍能出现的学校章，186 件中有 165 件排除假期', add_condition=[[2, 8, -1]])
        if any(len(c) > 3 and c[:2] == [7, 0] and 1 <= int(c[3]) <= 6 for c in cs) and t == 2:
            say(1, '人物剧情写了确切的关系等级，升级后即不满足。改写好感线，或用 10 至 13 表示“及以上”')
    if tr['chance'] and open_ and 0 < odds(row) < 1 and not lit and t not in (4, 42, 60):
        see = 1 - (1 - odds(row)) ** len(open_)
        if see < .3:
            say(2, f'开放 {len(open_)} 个回合、概率 {odds(row):g}，全程遇到的机会只有 {see:.0%}，原版多在 55% 至 90%', chance=next(x for x in (.02, .03, .05, .1, .2, .33, .5, 1) if 1 - (1 - x) ** len(open_) >= .6 or x == 1))
    if t == 90 and not lit and (taken := festival(row, more)):
        say(*taken, when='必选事件按钮')
    if t == 3 and open_ == [61]:
        say(3, '第 61 回合结束时直接进入结局，不检查回合结束时的事件', when='必选事件按钮')
    if rows(row, 'effect') and speaks and t not in (36, 37, 38, 50, 51):
        say(2, '事件本身的效果只在没有对话时执行，应写到对话的句子上')
    if t == 20 and num(row.get('maxcount')) >= 99 and not any(int(c[0]) in (3, 15) and int(c[1]) != 1 for c in cs if len(c) > 1):
        say(2, '可反复出现的关系任务会一直占用社交按钮，该人物的其他剧情都无法播放。加上结束条件 [3, -3, 结算句] 或目标条件')
    return out
