"""A director sees a chapter the way a player will, as a storyboard, and puts right how it is staged.

The editor lays out a first draft by the habits of the original (studio_craft.suggest). It goes by single words and never sees what comes of them. So somebody who can
see goes over it, in a conversation of its own without any tool (assistant_reader.Talk): it gets the pictures and film strips of stage_picture, the words with who stands
where, and what the program finds doubtful. It answers with orders one would give on a stage, “[12] 罗晓纯 走近 主角”. The program knows the places: it works out how far, whether
to turn round first, who makes room, and what follows from it on later lines, on every way through the chapter. What cannot be done, or would make the picture worse, is not
done, and the director is told why when they look at what has come of the rest.

  Show      a chapter on so many ways that every option is chosen once, with what is to be seen on every line
  doubts    what does not fit by words and places, for the director to judge
  orders    the orders in an answer
  carried   the lines as they are to be written, and what was not done
  Look      one going over: first(), then answered() until it says that nothing more is asked
  look      the same for the editor: reads the mod, asks the model of a conversation, writes what has come of it
  board, staged   the same for a program outside, which directs in its own conversation: what it needs to do so, and its orders carried out

Nothing is written to the disk but these lines: the pictures are bytes in memory and go with the request. Words, speakers, choices and what a line gives are never touched.
"""
import re
import time
from collections import Counter, namedtuple
from contextlib import contextmanager
from copy import copy

import assistant_links as links
import assistant_reader
import craft
import stage_picture
import studio_craft
import studio_finish
import studio_stage
from craft import ENTER, HOME, LEAVE, SIDE, num
from stage_picture import WAITS
from studio_agent import FACES as FACE_NAMES, acts, ids

TURNS, FLIPS, WALKS, SITS, FACES, BUBBLE, PAPER = 3005, 3007, 3004, 3008, 3000, 3009, 5001
CLOSE, NEAR, REACH, ROOM, EDGE = 300, 400, 420, 200, 950  # so far apart stand two side by side; and two of whom one has come up to the other; up to here nobody comes closer; closer than this one hides the other; nobody stands further out
AXES = {'左': 1, '右': 2, '中': 3}
WIDE = 1050  # of a sheet as a model gets it, in pixels: still readable, for half of what the full size costs
STAGED = ('roles', 'highlights', 'screenEffect')  # all that is ever written of a line
MOST, SHOCKS = 80, 2  # orders of one answer that are carried out; how often the whole picture shakes or flashes in a chapter
SOON = 6  # whoever is sent off and speaks again within so many lines was not meant to go

RULES = """你是《学生时代》模组编辑器“拾光工坊”的演出导演。《学生时代》是 2001 至 2013 年背景的校园养成游戏：背景图前站着人物立绘，下方一次显示一句话，玩家点一下看下一句。
正文已经定稿，一个字都不改。谁登场、站在哪里、什么表情与动作，编辑器已按文字里的词排了初稿，它读不懂上下文，也看不到画面。由你看着分镜把演出改好。不使用任何工具，不提问，不解释，只按格式交回指令。

# 舞台
宽 2560，中心为 0。左、中、右三个位置是 -800、0、800。两人相距 300 是并肩，800 是寻常说话，1600 是隔着整个舞台。说话的人自动点亮，其余的人变暗。
人物不会自己动：文字写了走近、转身、离开，画面上没有指令就什么也不发生。

# 好的演出
1. 画面与文字说同一件事。写到谁走来、走近、后退、转身、坐下、起身、跑开，就让这个人在这一句做出来。先逐句找这样的地方，这是初稿漏得最多的。后面写到站起来的人，前面先让他坐下。
2. 该在场的人在场，走掉的人不留在台上，还没来的人不提前露面。说“再见”不等于离开，看下一句他还说不说话。
3. 距离就是关系。生疏、争执、心虚时隔开，说悄悄话、和好、安慰、并肩时走近；谈崩了退开或背过身。一场戏里两个人的距离至少变一次，变在关系变化的那一句。
4. 朝向跟着看的人走：对谁说话就面向谁；不想看对方、赌气、藏心事时转过去，说开了再转回来。
5. 情绪变了才换表情，情绪过去写“表情 默认”。只有一张立绘的人用气泡、跳动、摇晃，整章每人两三次。
6. 找出每一场最激动的三句：喊叫、质问、道歉、说破心事。这几句一定要看得出来，换表情、出气泡或走一步；其余时候安静。伤感、安静的场面只用走近、后退、转身，不用跳动与摇晃。同一句里最多两个人动。
7. 三人以上时站开，说话的两个人相邻，插不上话的站到边上。四人以上时均匀分布在 -900 至 900 之间，不要一边挤成一团、另一边空着，任何人不超出 ±950。
8. 谁从哪边来就从哪边走，不横穿整个舞台。喊人来、等人来的时候，那个人还不在台上。

原版一章的常见数量：每十句里 1 至 2.5 句有动作，0.8 至 1.8 句有人登场或退场，0.3 至 2.6 句换表情；连续 5 至 9 句画面不变很正常，超过 13 句少见。

# 指令
每行一条：[句号] 人物 指令。写在动作发生的那一句，同一句可写多条。能用的只有这些：
- 走来 左｜走来 右（从那一侧走进来）；出现 左｜出现 中｜出现 右（已经在那里）
- 走开 左｜走开 右（走出画面）；退场（原地淡出）
- 走近 某人；站到 某人 左侧｜站到 某人 右侧（并肩）；走到 左｜走到 中｜走到 右，或写横坐标，如 走到 -400；后退
- 转身；面向 某人；背对 某人
- 坐下；蹲下；摔倒；起身（回到站着）；点头；鞠躬；跳动；摇晃
- 表情 高兴（写此人有的表情）；气泡 思考（写气泡的名称）
- 取消 动作｜取消 表情｜取消 登场｜取消 退场（去掉初稿中此人在这一句的这一项）
- 站开（人物写“众人”：台上的人均匀分布，左右次序不变）
- 画面 震动｜画面 闪白（人物写“画面”；整章合计最多两次）
末尾加“稍后”表示等前一个动作做完再做。
例：
[6] 罗晓纯 走来 右
[9] 罗晓纯 走近 主角
[14] 梁超杰 取消 动作
[21] 主角 背对 罗晓纯
[33] 罗晓纯 走开 右
只写要改的，初稿已经合适的不写。"""
BOARD = """《{title}》的正文与{now}演出。每句前的数字是句号，缩进的一行写这一句画面上发生的事，“台上”按从左到右写出每个人的横坐标与朝向。
{told}

人物的表情：{faces}
气泡：{bubbles}
{doubts}{pictures}"""
ASK = """{board}
先在心里从头演一遍，再写指令。多数章节改 {low} 至 {high} 处。"""
AGAIN = """已按你的指令改好 {count} 处。{refused}{faults}{pictures}
改过的几句与前后现在是这样：
{told}

再看一遍改过的地方：方向、远近、先后对不对，有没有谁挡住谁，下一句接不接得上，有没有哪一处动得多余。要改的按同样的格式写，以现在的画面为准，多余的写“取消 动作”。{closing}"""
READY, CLOSED = '都合适时只写一行：完成', '都合适时不用再提交。'
WHAT = '没有读到指令。每行一条，写成“[句号] 人物 指令”，例如：\n[9] 罗晓纯 走近 主角\n不写其他内容。没有要改的，只写一行：完成'


# ── the chapter as it is played ──
class Show:
    """A chapter on so many ways that every option is chosen once. `rows`: {line: a row to be played in the place of the one in the mod}. `n`: {line: its number in what the director reads}."""

    def __init__(self, author, pid, doc, event, rows=None, like=None):
        self.author, self.pid, self.doc, self.event, self.rows = author, pid, doc if str(event) in doc['events'] else author._native(doc, event), int(event), rows or {}
        self.ways = [stage_picture.walk(stage_picture.Frames(way.author, way.doc, way.event, way.cast, way.way), self.rows) for way in like.ways] if like else self._ways()
        self.lines = like.lines if like else list(dict.fromkeys(line for way in self.ways for line, *_ in way.lines))
        self.n = {line: n for n, line in enumerate(self.lines, 1)}
        self.steps = self._steps()
        self.names, self.chain, self.foreign, self.still = (like.names, like.chain, like.foreign, like.still) if isinstance(like, Show) else (self._names(), author._chain(self.doc, self.event), self._foreign(), set())  # still: {(line, who)} whom nobody moves who comes in there

    def _ways(self):
        """The ways there are, those of the other protagonist behind them where something in the story depends on it. All of one protagonist share their pictures: nobody is read from the
        disk twice, and nobody waited for twice who has not been drawn yet."""
        doc, out, chain = self.doc, [], self.author._chain(self.doc, self.event)
        rows = [doc['events'][str(self.event)], *(doc['talks'][str(t)] for t in chain), *(doc['options'].get(str(o)) or {} for t in chain for o in ids(doc['talks'][str(t)].get('option')))]
        sexes = lambda r: any(len(ids(r.get(f))) > 1 for f in ('talkId', 'nextTalk', 'nextTalk2', 'talkId2')) or any(c[:2] == [1, 99] for f in ('check', 'precondition') for c in r.get(f) or [] if isinstance(c, list))
        for gender in (None, True) if any(map(sexes, rows)) and not any(c[:2] == [1, 99] for c in rows[0].get('condition') or [] if isinstance(c, list)) else (None,):
            way, *more = studio_finish.ways(self.author, doc, self.event, lambda picks: stage_picture.frames(self.author, self.pid, doc, self.event, picks=picks, gender=gender and ('男' if out[0].cast.girl else '女')))[0]
            out += [way, *(stage_picture.walk(stage_picture.Frames(w.author, w.doc, w.event, way.cast, w.way)) for w in more)]
        return out

    def _steps(self):
        """Every line once, in the order the director reads them: {n, line, way, says, text, row, frame or None, before, after, cut, choose}. `before`, `after`: {person: figure}."""
        out, seen = [], set()
        for k, way in enumerate(self.ways):
            at, there = {f['n']: f for f in way}, {}
            for i, (line, _, text) in enumerate(way.lines, 1):
                frame, before = at.get(i), there
                cut = bool(frame) and any(c['what'] == '背景' and '留在场上' not in c['how'] for c in frame['changes'])
                there = {f['who']: f for f in frame['people']} if frame else there
                if line not in seen:
                    seen.add(line)
                    row = way.rows[i - 1]
                    out.append({'n': self.n[line], 'line': line, 'way': k, 'says': [w for w in ids(row.get('roleIds')) if w >= 0], 'text': text, 'row': row, 'frame': frame, 'before': {} if cut else before, 'after': there,
                                'cut': cut, 'choose': next((c for x, c in way.way if x == line), None)})
        return out

    def _names(self):
        """What the director calls everybody who is seen or speaks. Two of one name are told apart by their numbers."""
        cast = sorted({w for way in self.ways for f in way for p in [*f['people'], *f['gone']] for w in [p['who']]} | {w for s in self.steps for w in s['says']})
        plain = {w: '主角' if w == 0 else self.author._person_name(self.doc, w) for w in cast}
        many = Counter(plain.values())
        return {w: name if many[name] == 1 else f'{name}{w}' for w, name in plain.items()}

    def _foreign(self):
        """Lines on the way that belong to another event as well, or not to this mod: they are never touched."""
        doc, owners = self.doc, self.doc.get('talkOwners') or {}
        mine = lambda t: len(owners.get(str(t)) or ()) < 2 and (str(t) in owners or t // 1000 == self.event) and (self.author._own(doc, 'talks', t) or not self.author._own(doc, 'events', self.event))
        return {t for t in self.author._chain(doc, self.event) if not mine(t)}

    def name(self, who):
        return self.names.get(who) or ('主角' if who == 0 else self.author._person_name(self.doc, who))

    def speaker(self, s):
        """Who says a line, by the name that is shown and the one the orders use."""
        shown, who = str(s['row'].get('roleName') or ''), '、'.join(map(self.name, s['says']))
        return (f'{shown}（{who}）' if who and shown != who else shown) if shown else who or '旁白'

    def looks(self, who):
        """{word: number} of the faces somebody really has at this school stage besides the default, {} for one who is a single picture."""
        if who in studio_craft._own_faces(self.author, self.doc) or who not in craft.drawn():
            has, certain = self.author._faces(self.doc, who)
            return {name: n for n, name in has.items() if n} if certain or self.author._own(self.doc, 'persons', who) else {}
        cast = self.ways[0].cast
        stage, sex = '' if cast.grade else '小学', int(cast.girl)
        return {word: n for word in craft.FEELINGS for n in [craft.express(who, word, stage, sex)] if n}

    def tall(self, who):
        """How high the picture of somebody is. A child, or a small picture of a mod, sinks out of sight where a grown-up sits down."""
        found = next((f['picture'].load().box[3] for way in self.ways for frame in way for f in frame['people'] if f['who'] == who), 1100)
        return max(300, min(1100, found))

    def pictures(self, only=None, small=True):
        """The storyboard as bytes, with the numbers the director reads instead of those of the mod: {'pages', 'note'}. `only`: these lines."""
        frames, seen = [], set()
        for way in self.ways:
            for f in way:
                if f['line'] not in seen and (only is None or f['line'] in only):
                    frames.append({**f, 'line': self.n[f['line']]})
                seen.add(f['line'])
        if not frames:
            return {'pages': [], 'note': ''}
        return stage_picture.sheets(frames, stage_picture.motion(frames), **({'wide': WIDE} if small else {}))


def told(show, only=None):
    """The words of a chapter with what is to be seen on every line. `only`: these lines, for the second look."""
    place = lambda p: f"{show.name(p['who'])} {p['x']:g} 朝{p['looks']}" + (f"，低 {-p['y']:g}" if -400 < p['y'] < -30 else '')
    where = lambda some: {w: (p['x'], p['y'], p['looks']) for w, p in some.items()}
    out, last, broke = [], None, False
    for s in show.steps:
        if only is not None and s['line'] not in only:
            broke = True
            continue
        if s['way'] and s['way'] != last:
            girl = show.ways[s['way']].cast.girl
            out.append('（另一种选择之后：）' if girl == show.ways[0].cast.girl else f'（主角为{"女" if girl else "男"}生时：）')
        elif broke and only is not None:
            out.append('……')
        last, broke = s['way'], False
        out.append(f"[{s['n']}] {show.speaker(s)}：{s['text']}" + (f"　→ 选“{s['choose']}”" if s['choose'] else ''))
        aside = {a[0]: SIDE[a[2]] for a in acts(s['row']) if a[1] == 2001 and len(a) > 2 and a[2] in (1, 2)}  # whoever looks to the right does not get far when he slides out, but that is the way he goes
        how = lambda c: f'向{aside[c["who"]]}侧走开' if c['what'] == '退场' and c['who'] in aside else c['how']
        changes = [(show.name(c['who']) + ' ' if 'who' in c else '') + how(c) for c in s['frame']['changes']] if s['frame'] else []
        if changes:
            out.append('    ' + '，'.join(changes) + (('。台上：' + '｜'.join(map(place, sorted(s['after'].values(), key=lambda p: p['x']))) if s['after'] else '。台上没有人') if s['cut'] or where(s['after']) != where(s['before']) else ''))
    return '\n'.join(out)


# ── what does not fit, as far as words and places tell ──
LOUD = re.compile('[！!][！!]|[？?][！!]|[！!][？?]|^[（(][^）)]*(?:大喊|惨叫|大叫|怒|哭|吼|尖叫|哽咽)')
WHISPER = re.compile('小声|低声|轻声|压低|悄悄|耳边|咬耳朵|耳语')
# Deeds a stage can show, by plain words; the rest is known to craft.deeds. (the name there, how it is written)
PLAIN = [(name, re.compile(words)) for name, words in (('坐下', '坐(?:上|下|回|到|进)|落座|入座'), ('蹲下', '蹲(?:下|到|在)'), ('起身', '站(?:了)?起|起身|爬(?:了)?起'), ('摔倒', '(?:摔|跌|栽)(?:了|倒|下|在|个)'), ('后退', '后退|退(?:了|开|后|到)|往后(?:缩|仰|挪)|缩了一下|躲到'),
         ('靠近', '[冲跑走迎凑靠挪扑][^，。]{0,3}(?:过去|过来|上前|上去)|[走跑冲凑挪站](?:了)?(?:到|近|向)[^，。]{0,8}(?:身边|身旁|身后|旁边|面前|跟前|桌边|床边|耳边|中间)'), ('转身', '转(?:过|了)?身|[回扭转](?:过)?头|背过|别过(?:脸|头|身)'))]
ASIDE_FROM = re.compile('没想到|想不到|忍不住|不由得?|不禁|不小心|不知|不断|不停|不住|不自觉|不好意思')  # words with a 不 or 没 that deny nothing
LEFT = '(?:已经|早就|总算|终于|真的?|都|才|前脚)?(?:走了|走远|走掉|走开了|出去了|离开了?|不在)|[^，。？！]{0,3}脚步声[^，。？！]{0,3}(?:走远|远去)'  # said of somebody who has gone
SEES = f'(?:{craft.FOUND}|看见|看到|发现|瞧见|望见)了?'  # whoever is seen or met somewhere was there before
SHOWS = {'走近': (WALKS, *ENTER), '后退': (WALKS, *LEAVE), '坐下': (SITS,), '蹲下': (SITS,), '起身': (SITS,), '摔倒': (SITS,), '转身': (TURNS, FLIPS, *LEAVE), '面向': (TURNS, FLIPS), '摇晃': (3002,), '点头': (3001,), '鞠躬': (3001,)}  # what is to be seen of an order on the line it belongs to
IDLE, STILL, JAM, LOW = 14, 11, 5, 4  # lines without a word, a movement or a mention; lines on which nothing changes; lines for which people stand in a crowd beside a gap; lines somebody crouches


def faults(show):
    """{(kind, person): (number of the line, sentence, who hides them)} of what is wrong with the picture itself."""
    out = {}
    for way in show.ways:
        for kind, who, line, lines, share, _, by, frame in stage_picture.faults(way):
            of = next((f for f in frame['people'] if f['who'] == who), None)
            what = {'遮挡': f'被{show.name(by)}挡住了头' if by is not None else '', '出画': f'有 {round(100 * share)}% 在画面{"左" if of and of["x"] < 0 else "右"}侧之外'}.get(kind) or '说话时画面上没有此人'
            out.setdefault((kind, who), (show.n[line], f'{show.name(who)}{what}' + (f'，持续 {lines} 句。' if lines > 1 else '。'), by))
    return out


class Doubts:
    """What a player might stumble over, line by line: `found` [(how much it weighs, number of the line, sentence, the orders that would mend it)]."""

    def __init__(self, show):
        self.show, self.people, self.found, self.steps = show, studio_craft._people(show.doc), [], show.steps
        self.came, self.had, self.begins, self.quiet, self.low, self.still, self.crowd = {}, {}, None, {}, {}, 0, 0  # who has come in on which step of this scene; who was there when the last one ended; its first step; and for how many lines something goes on
        for i, s in enumerate(self.steps):
            self.comes(i, s)
            self.does(i, s)
            self.says(i, s)
            self.lasts(i, s)
        self.found += [(6, n, text, '') for n, text, _ in faults(show).values()]

    def add(self, weight, s, text, *orders_):
        self.found.append((weight, s['n'], text, '　'.join(x if x.startswith('[') else f"[{s['n']}] {x}" for x in orders_ if x)))

    def names(self, w):
        return ['你'] if w == 0 else (self.people.get(w) or {}).get('names') or []

    @staticmethod
    def side(s, w):
        return '左' if ({**s['before'], **s['after']}.get(w) or {'x': 0})['x'] < 0 else '右'

    @staticmethod
    def moves(s):
        return {a[0] for a in acts(s['row']) if a[1] in (*ENTER, *LEAVE, 3001, 3002, WALKS, TURNS, SITS)}

    def last(self, i):
        return next((w for p in reversed(self.steps[:i]) for w in p['says']), None)

    def whom(self, i, w, clause):
        """(whom somebody means in these words, whether they are named there): by the name, by 他 or 她, else who spoke last, else who stands nearest."""
        s = self.steps[i]
        some = [k for k in s['after'] if k != w]
        named = [k for k in some if any(n in clause for n in self.names(k))]
        before = [k for p in reversed(self.steps[max(0, i - 8):i]) for k in p['says'] if k in some]
        sex = 2 if '她' in clause + s['text'] else 1 if '他' in clause + s['text'] else 0
        alike = [k for k in [*before, *sorted(some, key=lambda k: abs(s['after'][k]['x'] - s['after'][w]['x']))] if sex and k and (self.people.get(k) or {}).get('gender') == sex]
        return next(iter([*named, *alike, *before, *some]), None), bool(named or alike and re.search('[他她]', clause))

    def comes(self, i, s):
        """Who is there and should not be, or the other way round."""
        show, text, moves, on = self.show, s['text'], self.moves(s), s['after']
        present, last = [*{**s['before'], **on}], self.last(i)
        if s['cut']:
            self.came, self.had, self.begins = {}, {**self.steps[i - 1]['after']} if i and 0 in on else {}, s
        if not (s['frame'] and (s['frame']['cg'] or s['frame']['call'])):
            for w in [w for w in ids(s['row'].get('highlights')) if w in show.names and w not in present]:
                self.add(5, s, f'{show.name(w)}在这一句有动作或被点亮，台上没有此人。', f'{show.name(w)} 出现 {self.side(s, w)}')
        for w in [w for w in on if w not in s['before']]:
            self.came[w] = i
            if w and {0, w} <= {*self.had} and not s['cut'] and not any(craft.COMING.search(c) for c in craft.doing(text, w, present, self.people, last)):
                self.add(3.5, self.begins, f'{show.name(w)}上一场与主角在一起，这一场到第 {s["n"]} 句才突然登场，文字没有写到此人后来才到。', f'{show.name(w)} 走来 {self.side(self.begins, 0)}')
            if w and any(a[:2] == [w, 1001] for a in acts(s['row'])) and self.names(w) and re.search(f"{SEES}[^，。]{{0,8}}(?:{'|'.join(map(re.escape, self.names(w)))})", text):
                self.add(3, s, f'{show.name(w)}本来就在那里，被看见时画面上才走进来。', f"{show.name(w)} 出现 {'中' if abs(on[w]['x']) < 300 else self.side(s, w)}")
        soon = [p for p in self.steps[i + 1:i + 3] if p['way'] == s['way']]
        for w in [w for w in on if w and w in s['before'] and w not in moves]:
            nicks = '|'.join(map(re.escape, [*self.names(w), *['老' + show.name(w)[0]] * show.name(w).endswith('老师')]))
            if nicks and w not in s['says'] and re.search(f'(?:{nicks})(?:{LEFT})', text) and not any(w in p['says'] for p in soon):
                spoke = max((k for k, p in enumerate(self.steps[:i]) if w in p['says'] and p['way'] == s['way']), default=i - 1)
                self.add(4.5, s, f'文字说到{show.name(w)}已经走了，此人仍在台上。', f"[{self.steps[min(spoke + 1, i)]['n']}] {show.name(w)} 走开 {self.side(s, w)}")
            if not s['says'] and self.came.get(w, i) < i and craft.doer(text, craft.CAME, [w], self.people) == w and not any(w in p['says'] for p in self.steps[self.came[w]:i]):
                self.add(3.5, self.steps[self.came[w]], f'{show.name(w)}已经站在台上，第 {s["n"]} 句的文字才写到此人到来。', f'{show.name(w)} 取消 登场', f"[{s['n']}] {show.name(w)} 走来 {self.side(s, w)}")
        goes = [w for w in craft.goers(text, present, self.people, last) if w in on and (w or craft.off(text, present, self.people))] if present and not s['says'] and not s['cut'] else []
        if goes and soon and not soon[0]['cut']:
            self.add(4, s, f'文字写到{"、".join(map(show.name, goes))}走开，{"此人" if len(goes) == 1 else "这些人"}仍在台上。', *(f'{show.name(w)} 走开 {self.side(s, w)}' for w in goes))

    def does(self, i, s):
        """What the words let somebody do and nobody sees."""
        present, last, name = [*{**s['before'], **s['after']}], self.last(i), self.show.name
        for w in [w for w in s['after'] if not s['says'] and (not s['cut'] or w not in self.moves(s))]:
            for weight, clause, how in self.missing(i, w, craft.doing(s['text'], w, present, self.people, last), 'narr'):
                self.add(weight, s, f'文字写到{name(w)}“{clause}”，画面上看不到。', how and f'{name(w)} {how}')
        said = '，'.join(craft.directions(s['text']))
        for w in [w for w in s['says'] if said and w in s['after']]:
            for weight, _, how in self.missing(i, w, re.split('[，、；]', said), 'said'):
                self.add(weight, s, f'{name(w)}（{said[:14]}），画面上看不到。', how and f'{name(w)} {how}')
        if LOUD.search(s['text']) and not (s['frame'] and any(c.get('who') in (s['says'] or present) or c['what'] == '画面' for c in s['frame']['changes'])):
            self.add(2.5, s, f"{name(s['says'][0]) if s['says'] else '这一句'}情绪很激动，画面上看不出来。")

    def missing(self, i, w, clauses, side):
        """[(how much it weighs, the clause, the order that would show it)], the first one: a deed that can be seen on a stage, is not denied or only thought of, and is not there already."""
        s = self.steps[i]
        on, me, done = s['after'], s['after'][w], {a[1] for a in acts(s['row']) if a[0] == w}
        plain = [(.6, name, c) for c in clauses for name, words in PLAIN if words.search(c)]
        for p, name, c in plain + [d for d in craft.deeds(clauses, side) if d[1] not in [x[1] for x in plain]]:
            bare, (k, named), order = ASIDE_FROM.sub('', c), self.whom(i, w, c), ''
            if craft.UNREAL.search(bare) or re.search('没|不|别(?!过)|要(?=[站坐走跑起蹲转扑冲])|刚想|想(?!到)', bare):
                continue
            for kind in {'摔倒': '摔'}.get(name) or craft.FITS.get(name, ''):
                kind = {'走': '近' if craft.NEARER.search(c) else '', '给': '近'}.get(kind, kind)
                if kind == '近' and k is not None and (named or name in ('靠近', '走动', '跑')) and abs(on[k]['x'] - me['x']) > REACH:
                    order = f'走近 {self.show.name(k)}'
                elif kind == '看' and named and (on[k]['x'] < me['x']) != (me['looks'] == '左'):
                    order = f'面向 {self.show.name(k)}'
                elif kind in ('坐', '蹲', '摔') and me['y'] > -30 or kind == '起' and -400 < me['y'] < -30:
                    order = {'坐': '坐下', '蹲': '蹲下', '起': '起身', '摔': '摔倒'}[kind]
                elif kind in ('退', '转'):
                    order = {'退': '后退', '转': '转身'}[kind]
                elif kind == '晃' and p >= .4:
                    order = '摇晃'
                elif kind == '沉' and name in ('点头', '鞠躬'):
                    order = name
                if order:
                    break
            if not (done & {*SHOWS[order.split()[0]]} if order else done - {FACES} or p < .4):
                return [(3 * p + 1.5 + bool(order), c.strip()[:16], order)]
        return []

    def says(self, i, s):
        """How somebody stands who speaks to another one."""
        name, on = self.show.name, s['after']
        for w in [w for w in s['says'] if w in on and len(on) > 1]:
            said, near = '，'.join(craft.directions(s['text'])), min(abs(on[k]['x'] - on[w]['x']) for k in on if k != w)
            if WHISPER.search(said) and near > 650:
                self.add(3, s, f'{name(w)}小声说话，与最近的人相距 {near:g}。', f'{name(w)} 走近 {name(self.whom(i, w, said)[0])}')
            for k in [k for k in on if k and k != w and (on[k]['x'] < on[w]['x']) != (on[w]['looks'] == '左')]:
                if called := next((n for n in self.names(k) if re.search(f'(?:^|[，。！？…—、）]){re.escape(n)}(?=[，！？…—]|$)', s['text'])), None):
                    self.add(2, s, f'{name(w)}叫“{called}”时背对着{name(k)}。', f'{name(w)} 面向 {name(k)}')

    def lasts(self, i, s):
        """What goes on for too long."""
        name, on, moves = self.show.name, s['after'], self.moves(s)
        for w in on:
            self.quiet[w] = 0 if w in s['says'] or w in moves or w not in s['before'] or any(n in s['text'] for n in self.names(w)) else self.quiet.get(w, 0) + 1
            self.low[w] = self.low.get(w, 0) + 1 if on[w]['y'] <= -120 else 0
            if self.quiet[w] == IDLE and w:
                self.add(1.5, s, f'{name(w)}已有 {IDLE} 句没有台词，文字也没有提到。')
            if self.low[w] == LOW:
                self.add(3, s, f'{name(w)}已经蹲了 {LOW} 句，还没有起身。', f'{name(w)} 起身')
        xs = sorted(p['x'] for p in on.values())
        gaps = [b - a for a, b in zip(xs, xs[1:])]
        self.still = 0 if s['frame'] else self.still + 1
        self.crowd = self.crowd + 1 if len(xs) > 2 and min(gaps) <= 320 and max(xs[0] + 1000, 1000 - xs[-1], *gaps) >= 900 else 0
        if self.still == STILL:
            self.add(2, s, f'画面已有 {STILL} 句没有任何变化。')
        if self.crowd == JAM:
            self.add(2.5, s, f'{len(xs)} 个人挤在一起，旁边空着一大块。', f"[{self.steps[i - JAM + 1]['n']}] {ALL} 站开")


def doubts(show, most=14, ready=False):
    """[(number of the line, sentence)]: what does not fit as far as words and places tell, the weightiest only. Every one of these happens in the original as well, so a person decides.
    `ready`: with the order that would mend it behind it, where one can be told."""
    best = sorted(sorted(Doubts(show).found, key=lambda x: -x[0])[:most], key=lambda x: x[1])
    return [(n, text + (f'可用：{how}' if ready and how else '')) for _, n, text, how in best]


# ── orders ──
VERBS = {'come': '走来 跑来 走进来 跑进来 进来 滑入 走进 跑进 登场 上场 走出来 过来', 'show': '出现 渐显 露面', 'go': '走开 跑开 滑出 走出去 跑出去 离开 走掉 走出画面 离场', 'fade': '退场 淡出 渐隐 消失', 'near': '走近 靠近 凑近 走向 跑向 贴近 走过去 走上前 上前',
         'beside': '站到 站在 坐到', 'to': '走到 移到 移动到 移至 跑到 走回 回到', 'back': '后退 退后 退开 退一步 退到一边', 'turn': '转身 转过身 转过去 转回来', 'face': '面向 转向 面对 看向 朝向 望向', 'away': '背对 背过身 背向', 'sit': '坐下', 'crouch': '蹲下', 'fall': '摔倒 跌倒 倒下 倒地',
         'rise': '起身 站起来 站起 站直', 'nod': '点头', 'bow': '鞠躬 弯腰', 'hop': '跳动 跳跃 跳起 跳', 'shake': '摇晃 发抖 晃动 颤抖 摇头', 'look': '换表情 表情', 'bubble': '气泡', 'cancel': '取消 去掉 删除', 'spread': '站开 散开 分开站', 'quake': '震动 抖动', 'flash': '闪白'}
SPOKEN = {word: verb for verb, words in VERBS.items() for word in words.split()}
LONGEST = sorted(SPOKEN, key=len, reverse=True)
SMALL = {'nod': [3001, 1, 0, 0], 'hop': [3001, 1, 0, 4], 'bow': [3001, 1, 0, 15], 'shake': [3002, .4, 0]}
CLASSES = {'动作': (3001, 3002, 3003, WALKS, TURNS, SITS), '表情': (FACES,), '气泡': (BUBBLE,), '登场': (*ENTER, FLIPS), '退场': LEAVE}
KIND = {'come': '登场', 'show': '登场', 'go': '退场', 'fade': '退场', 'look': '表情', 'bubble': '气泡'}  # “取消 走来” is said for “取消 登场”; whatever is no such thing is a movement
PLACES = {'come', 'show', 'go', 'fade', 'near', 'beside', 'to', 'back', 'sit', 'crouch', 'fall', 'rise', 'cancel', 'spread'}  # orders after which somebody stands elsewhere
ALL, SCREEN = '众人', '画面'
NOTHING_MORE = re.compile(r'\W*(?:(?:都|全部)?(?:完成|合适|不改)|没有(?:需要|要)?改?动?的?(?:地方)?|无需(?:修改|改动)?|不需要(?:修改|改动)?|无)\W*')
ORDER = re.compile(r'[\s*>·•#-]*(?:[\[［【(（]\s*(?:第\s*)?(\d{1,12}(?:\s*[、,，]\s*\d{1,12})*)\s*句?\s*[\]］】)）]|(?:第\s*)?(\d{1,12})\s*(?:句|[.、:：]|\s))[\s*、:：.]*(.+)')
BETWEEN, LATER = ' \t\u3000，,；;。.、：:*`|｜→-—', re.compile(r'(?:稍后|之后|随后|然后|接着|再)')
ASIDE = re.compile(r'(?:从|由|往|向|朝|到|在|画面|舞台|镜头)*\s*(左|右|中)(?:侧|边|方|面|间|央)?(?:位置)?')
NUMBER = re.compile(r'(?:横坐标|坐标|[xX]\s*[=＝]?)?\s*([+＋−－-]?)\s*(\d{1,4})(?!\d)')
WORD = re.compile(r'(?:换成|换为|改为|改成|变为|变成|恢复|[为成是])?[\s：:“"「]*([^\s，,；;。.（()）“”"「」|｜]+)')


class Order(dict):
    """{'n', 'line', 'who' (a number, None for the picture), 'verb', 'what', 'late', 'text'}. `what`: a side, a place or a person, or a word."""


def orders(answer, show):
    """([orders], [(row, why it could not be read)]) of an answer."""
    out, lost, called, people = [], [], {}, studio_craft._people(show.doc)
    for w, name in show.names.items():
        for n in dict.fromkeys([name, *(['主角', '玩家', '你', '我', str((show.doc.get('persons', {}).get('0') or {}).get('name') or '主角')] if w == 0 else (people.get(w) or {}).get('names') or [])]):
            called.setdefault(n, []).append(w)
    for s in show.steps:  # by the name a line is said under as well
        if s['row'].get('roleName') and len(s['says']) == 1:
            called.setdefault(str(s['row']['roleName']), []).append(s['says'][0])
    called = {n: w[0] for n, w in called.items() if len(set(w)) == 1 or n == show.names[w[0]]}
    folk = sorted([*called, ALL, '所有人', '大家', '全体', SCREEN, '屏幕'], key=len, reverse=True)
    for row in answer.replace('\r', '').split('\n'):
        found = ORDER.fullmatch(row.strip())
        if not found:
            continue
        heard = _heard(found[3], folk)
        if not found[1] and not heard[0]['who']:  # a sentence that begins with a number
            continue
        for number in re.findall(r'\d+', found[1] or found[2]):
            n = int(number)
            n = show.n.get(n) or n  # the number a line has in the mod is understood as well
            for h in heard:
                text = f'[{n}] {h["text"]}'
                why = f'没有第 {n} 句' if not 0 < n <= len(show.lines) else '没有写明是谁' if not h['who'] else '不在能用的指令之内' if not h['verb'] else ''
                if why:
                    lost.append((text, why))
                    continue
                for name in h['who']:
                    whole = h['verb'] in ('quake', 'flash')
                    if name in (SCREEN, '屏幕') and not whole:
                        lost.append((text, '画面只能震动或闪白'))
                        continue
                    who = None if whole else called.get(name, ALL)
                    what = [(k, called.get(v, v) if k == 'who' else v) for k, v in h['what']] if isinstance(h['what'], list) else h['what']
                    out.append(Order(n=n, line=show.lines[n - 1], who=who, verb=h['verb'], what=what, late=h['late'], text=f'[{n}] {name} {h["said"]}'))
    return out[:MOST], lost + [(o['text'], f'一次最多执行 {MOST} 条') for o in out[MOST:]]


def _heard(rest, folk):
    """The orders in what stands behind a number: [{'who': [names], 'verb', 'what', 'late', 'said', 'text'}]. “梁超杰 走来 右，站到 主角 左侧 稍后” are two. What nobody understands behind an order is a remark."""
    out, who, text, late = [], [], rest.strip(), False

    def name():
        nonlocal rest
        found = next((n for n in folk if rest.startswith(n)), None)
        rest = rest[len(found):].lstrip(BETWEEN) if found else rest
        return found
    while rest := rest.lstrip(BETWEEN):
        some = []
        while one := name():
            some.append(one)
            rest = re.sub(r'^[和与跟及]\s*', '', rest)
        who = some or who
        if first := LATER.match(rest):
            rest, late = rest[first.end():].lstrip(BETWEEN), True
        verb = next((v for v in LONGEST if rest.startswith(v)), None)
        if not verb:
            break
        begun, rest, kind, what = rest, rest[len(verb):].lstrip(BETWEEN[:-2]), SPOKEN[verb], None
        if kind == 'cancel':
            word = next((w for w in [*CLASSES, '全部', *LONGEST] if rest.startswith(w)), '')
            rest, what = rest[len(word):], word if word in CLASSES else KIND.get(SPOKEN[word], '动作') if word in SPOKEN else ''
        elif kind in ('look', 'bubble'):
            found = WORD.match(rest)
            rest, what = (rest[found.end():], found[1]) if found else (rest, '')
        elif kind in ('come', 'show', 'go', 'near', 'beside', 'to', 'back', 'face', 'away', 'turn'):
            what, k = [], name()
            what += [('who', k)] if k else []
            rest = re.sub(r'^(?:的|身)+', '', rest) if k else rest
            for sort, sign in (('side', ASIDE), ('x', NUMBER)):
                if found := sign.match(rest):
                    rest = rest[found.end():]
                    what.append((sort, AXES[found[1]] if sort == 'side' else int(found[2]) * (-1 if found[1] and found[1] not in '+＋' else 1)))
                    break
            rest = re.sub(r'^\s*(?:边|旁边?|身边|身旁|面前|跟前|身后|走来|进来|走去|出去|走进来|处)', '', rest)
        rest = rest.lstrip(' \t\u3000')
        if after := LATER.match(rest):
            rest, late = rest[after.end():], True
        said = begun[:len(begun) - len(rest)].strip(BETWEEN[:-2])
        out.append({'who': who, 'verb': kind, 'what': what, 'late': late, 'said': said, 'text': f'{"、".join(who)} {said}'.strip()})
        late = False
    return out or [{'who': who, 'verb': None, 'what': None, 'late': False, 'said': '', 'text': text}]


class Refused(Exception):
    """An order that cannot be carried out, with the reason for the director."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class Already(Refused):
    """It is like that without the order: nothing to do, and nothing to tell."""


# ── one line, staged anew ──
At = namedtuple('At', 'axis x y face pose')  # where somebody stands: face 1 looks left, -1 right


def _twin(stage):
    """A stage to try a line on. What only `arrange` keeps on it is shared."""
    out = copy(stage)
    out.roles, out.slots, out.wear = {w: copy(r) for w, r in stage.roles.items()}, {k: [*v] for k, v in stage.slots.items()}, {**stage.wear}
    return out


def _sight(on, w):
    """(whom somebody looks at, True), or (who stands behind them, False), the nearest each time. None for one who is alone."""
    me = on[w]
    others = sorted((abs(v.x - me.x), k) for k, v in on.items() if k != w)
    front = [k for _, k in others if on[k].x != me.x and (on[k].x < me.x) == (me.face == 1)]
    return (front[0], True) if front else (others[0][1], False) if others else None


def spaced(wanted, weights, gap):
    """Places for people who stand in this order, as near as can be to where they want to be: no two closer than the gap, nobody outside the picture. The heavier somebody is the less they give way."""
    blocks = []
    for n, (x, weight) in enumerate(zip(wanted, weights)):
        blocks.append([weight * (x - n * gap), weight, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            blocks[-2:] = [[a + b for a, b in zip(*blocks[-2:])]]
    least = [x for value, weight, count in blocks for x in [max(-EDGE, min(EDGE - (len(wanted) - 1) * gap, value / weight))] * count]
    return [10 * round((x + n * gap) / 10) for n, x in enumerate(least)]


class Hand:
    """One line in the hand of the director: first what follows from earlier orders (`follow`), then the orders one after the other (`do`), then what everybody makes of it (`finish`).

    `ways`: [(what the draft does on this line, the new stage before it)], one for every way through the chapter on which people stand differently; the director has read the first.
    `again`(who): in how many lines somebody speaks who would go now and does not come in again, or None. `still`: whom nobody moves who comes in here.
    `roles` are the movements of the line, `plain` those it had; `now` is who is where before it, `on` once they are over, on every way, and `stay` who is there on the next line."""

    def __init__(self, show, row, ways, again=lambda w: None, still=()):
        self.show, self.row, self.ways, self.again, self.still = show, row, ways, again, still
        self.says, self.roles, self.screen = [w for w in ids(row.get('roleIds')) if w >= 0], [[*a] for a in acts(row)], None
        self.eye, self.want, self.glow = {}, {}, []  # what was ordered: {who: (at whom, towards or away)}, {who: a place, or (next to whom, at which side, how far)}, and who shows something
        self.busy, self.over, self.pushed = {}, 0, {}  # when somebody is done with it, and when the last of all is; {who: {who made room for them: (the old place, the new one)}}
        self.now = [{} if was['cut'] in ('new', 'same', 'first') else {w: At(r.axis, r.x, r.y, r.face, r.pose) for w, r in stage.roles.items()} for was, stage in ways]
        places = [{w: v[:4] for w, v in now.items()} for now in self.now]
        self.one = all(some == places[0] for some in places)  # whatever way has led here, everybody stands in the same place
        self.effect = int(num((row.get('screenEffect') or [0])[0]))
        self.called = self.effect == 4007 or any(stage.phone for _, stage in ways)  # the two halves of a call have places of their own
        self.play()
        if not [a for a in self.roles if a[1] != PAPER]:  # whoever speaks comes in by himself, but only on a line without any movement
            side = lambda w: next((now[w].axis for now in self.now if w in now and now[w].axis in HOME), self.on[0][w].axis)
            self.roles = [[w, 1001, 1, side(w), 0] for w in self.says if w in self.on[0] and w not in self.now[0] and self.on[0][w].axis in HOME] + self.roles
            self.play()
        self.plain = [[*a] for a in self.roles]
        for w in self.now[0] if len(ways) > 1 else ():  # where ways meet everybody has the same face again if that was so in the draft
            faces = {now[w].pose if w in now else None for now in self.now}
            if None not in faces and len(faces) > 1 and len({was['poses'].get(w, (0,))[0] for was, _ in ways}) == 1 and not self.of(w, (FACES, *LEAVE)):
                self.add(w, FACES, self.now[0][w].pose)

    def play(self):
        self.on, self.stay = [], []
        for _, stage in self.ways:
            did = _twin(stage).step({**self.row, 'roles': self.roles})
            self.on.append({w: At(*v) for w, v in did['on'].items()})
            self.stay.append(set(did['after']))

    def kept(self):
        return [[*a] for a in self.roles], self.screen, self.over, [*self.glow], {**self.eye}, {**self.want}, {**self.busy}, {**self.pushed}

    def back(self, kept, looks=False):
        """An order that could not be carried out leaves nothing behind. `looks`: it was like that already, and stays so whatever else happens on this line."""
        eye = self.eye
        self.roles, self.screen, self.over, self.glow, self.eye, self.want, self.busy, self.pushed = kept
        self.eye = eye if looks else self.eye
        self.play()

    # ── its movements ──
    def of(self, w, codes):
        return [a for a in self.roles if a[0] == w and a[1] in codes]

    def drop(self, w, codes=None):
        self.roles = [a for a in self.roles if not (a[0] == w and (codes is None or a[1] in codes))]
        self.play()

    def add(self, *move):
        self.roles.append([*move])
        self.play()

    def there(self, w, goes=False):
        """Where somebody is who gets an order. `goes`: an order that is nothing to those who have gone already."""
        if w not in self.stay[0]:
            raise Refused(f'{self.show.name(w)}{"在这一句离开" if w in self.on[0] else "此时不在台上"}')
        if not goes and any(w not in on for on in self.on):  # any movement would bring them in there
            raise Refused(f'这一句在其他选择之后也会播放，{self.show.name(w)}那时不在台上')
        return self.on[0][w]

    @staticmethod
    def begins(a):
        at = WAITS.get(a[1], 9) + 2
        return num(a[at]) if len(a) > at else 0

    def when(self, w, codes=(1001, 1003, WALKS, TURNS, SITS)):
        """When what somebody does on this line already is over."""
        return max((self.begins(a) + .5 for a in self.of(w, codes)), default=0)

    def after(self, w, late, codes=(1001, 1003, WALKS)):
        """When a movement begins that is ordered now: with the line, or as soon as what comes before it is over."""
        return round(max(self.busy.get(w, 0), self.when(w, codes), self.over if late else 0), 2)

    def until(self, w, end):
        """What was ordered last goes on for so long."""
        self.over = self.busy[w] = round(end, 2)

    # ── places ──
    def ground(self, w):
        """Where the feet of somebody are who stands: people close to the player are twice as large and stand lower."""
        role = next((stage.roles[w] for _, stage in self.ways if w in stage.roles), None)
        return -850 if role and role.layer == -1 else 0

    def sits(self, w):
        return self.on[0][w].y - self.ground(w) < -30

    def fits(self, w):
        """Whether somebody stands inside the picture and hides nobody, whatever way has led here."""
        return all(w not in stay or abs(on[w].x) <= EDGE and all(abs(on[w].x - on[k].x) >= ROOM for k in stay if k != w) for on, stay in zip(self.on, self.stay))

    def free(self, w, wanted, gap=NEAR):
        """The place next to this one where somebody has room, a little further off where it is less crowded. None when there is none on every way that leads here."""
        some = [(on[w].x - self.on[0][w].x, [on[k].x for k in stay if k != w]) for on, stay in zip(self.on, self.stay) if w in on]
        spots = {wanted, -EDGE, EDGE, *(x - off + side * far for off, others in some for x in others for side in (1, -1) for far in (120, ROOM, CLOSE, gap))}
        for least in (ROOM, 120):  # on another way than the one the director has read somebody may stand a little closer
            best = []
            for x in spots:
                near = [min((abs(x + off - o) for o in others), default=gap) for off, others in some]
                if near[0] >= ROOM and min(near) >= least and all(abs(x + off) <= EDGE for off, _ in some):
                    best.append((abs(x - wanted) + sum(1.5 * max(0, gap - n) for n in near), abs(x), x))
            if best:
                return min(best)[2]
        return None

    def put(self, w, x, at=0):
        """Somebody ends up at this place: with one movement, or with none where they stand there anyway. Whoever comes in is led there at once, as the original does it."""
        if w not in self.now[0] and not self.of(w, ENTER):  # it was the step itself that brought them in
            self.roles.insert(0, [w, 1002, 1, self.on[0][w].axis if self.on[0][w].axis in HOME else 3, at])
        self.drop(w, (WALKS,))
        for _ in range(3):  # of several who come in on one line the seats may change with every movement
            far = round(x - self.on[0][w].x)
            if not far:
                break
            if mine := self.of(w, (WALKS,)):
                mine[0][2] += far
            else:
                k = max((n for n, a in enumerate(self.roles) if a[0] == w and a[1] in (*ENTER, FLIPS)), default=len(self.roles) - 1) + 1
                self.roles.insert(k, [w, WALKS, far, at])
            self.play()

    def face(self, w, way, at=0):
        """Somebody looks left (1) or right (-1) once the line is over. The game turns nobody twice on one line."""
        self.drop(w, (TURNS, FLIPS))
        if self.on[0][w].face != way and (comes := self.of(w, ENTER)):
            self.roles.insert(self.roles.index(comes[0]) + 1, [w, FLIPS, 0])
            self.play()
        elif self.on[0][w].face != way:
            self.add(w, TURNS, at)

    def low(self, w, y, at=0):
        """Somebody is as high as this once the line is over."""
        self.drop(w, (SITS,))
        if abs(far := round(y - self.on[0][w].y)) > 9:
            self.add(w, SITS, far, at)

    def towards(self, w, k=None):
        """Which way somebody looks to see another one, or where most of the others are: 1 left, -1 right."""
        me, others = self.on[0][w].x, [self.on[0][o].x for o in ([k] if k is not None else self.stay[0]) if o != w]
        left, right = [x for x in others if x < me], [x for x in others if x >= me]
        return (1 if me > 0 else -1) if not others else 1 if (len(left), -min((me - x for x in left), default=0)) > (len(right), -min((x - me for x in right), default=0)) else -1

    def squeeze(self, w, x, k=None, side=0):
        """(a place for somebody at x, {who makes room: their new place}): between the others, or next to one of them (`side`: 1 right, -1 left). None when so many cannot stand side by side."""
        others = {o: self.on[0][o].x for o in self.stay[0] if o != w}
        gap, row = min(CLOSE, 2 * EDGE / max(1, len(others))), sorted(others, key=others.get)
        if gap < ROOM:
            return None
        n = row.index(k) + (side > 0) if k is not None else sum(others[o] < x or others[o] == x and x > 0 for o in row)
        row.insert(n, w)
        spots = dict(zip(row, spaced([others.get(o, x) for o in row], [6 if o == k else 4 if o == w else 1 for o in row], gap)))
        for small in (60, 20):  # whoever would only shift a little stays, if there is room all the same
            give = {o: spot for o, spot in spots.items() if o != w and abs(spot - others[o]) >= small}
            there = sorted([spots[w], *({**others, **give}[o] for o in others)])
            if all(b - a >= ROOM for a, b in zip(there, there[1:])):
                break
        return spots[w], give

    def settle(self, w, x, k=None, side=0, at=0, others=True):
        """Somebody gets this place. Where it is taken the next free one does if it is not far, else the others make room."""
        for o, (old, new) in self.pushed.pop(w, {}).items():  # whoever made room for the place they were to have before is back
            if o in self.stay[0] and self.on[0][o].x == new:
                self.put(o, old, self.begins(self.of(o, ENTER)[0]) if self.of(o, ENTER) else at)
        spot, crowd = max(-EDGE, min(EDGE, x)), lambda x: min((abs(x - self.on[0][o].x) for o in self.stay[0] if o != w), default=NEAR)
        if not self.one:
            self.put(w, spot, at)
            if not self.fits(w) and (spot := self.free(w, spot)) is not None:
                self.put(w, spot, at)
            return spot is not None
        between = k is not None and any(0 < side * (self.on[0][o].x - self.on[0][k].x) < side * (spot - self.on[0][k].x) for o in self.stay[0] if o != w)
        if spot != x or between or crowd(spot) < 250:
            near = self.free(w, x) if k is None else None
            found = None if near is not None and abs(near - x) <= 450 and crowd(near) >= CLOSE or not others else self.squeeze(w, x, k, side)
            if found is None and near is None:
                return False
            spot, give = found or (near, {})
            self.pushed[w] = {o: (self.on[0][o].x, there) for o, there in give.items()}
            for o, there in give.items():
                self.put(o, there, self.begins(self.of(o, ENTER)[0]) if self.of(o, ENTER) else at)
        self.put(w, spot, at)
        return True

    @contextmanager
    def seated(self, w):
        """The game gives out its seats in the order of the movements. Whatever is done with somebody in here, all others who come in on this line get the places they had."""
        places = {o: v.x for o, v in self.on[0].items() if o != w}
        yield
        for o, x in places.items():
            if o in self.on[0] and abs(self.on[0][o].x - x) > 1 and (comes := self.of(o, ENTER)):
                self.put(o, x, self.begins(comes[0]))

    def arrive(self, w, x, code=1002, at=0, side=None, face=None, k=None, others=True):
        """Somebody comes in and stands here, or next to `k`. `side`: the one they come from."""
        axis = min(HOME, key=lambda k: abs(HOME[k] - x))
        side = side if side in (1, 2) else 1 if x < 0 else 2
        with self.seated(w):
            self.roles = [a for a in self.roles if a[0] != w or a[1] not in (*ENTER, *LEAVE, WALKS, TURNS, FLIPS)]
            coming = {a[0] for a in self.roles if a[1] in ENTER}
            last = max((n for n, a in enumerate(self.roles) if a[0] in coming and a[1] in (*ENTER, FLIPS, WALKS)), default=-1)
            self.roles.insert(last + 1, [w, code, 1, axis, at, *([side] if code == 1001 and side != axis else [])])
            self.play()
        self.settle(w, x, k, 1 if k is not None and x > self.on[0][k].x else -1, at, others)
        self.face(w, face or self.towards(w, k))

    def out(self, w, side, at=0):
        """Somebody slides out of the picture to this side, or to the other one when only there nobody stands in the way."""
        x, others = self.on[0][w].x, [self.on[0][k].x for k in self.stay[0] if k != w]
        met = {1: sum(o < x for o in others), 2: sum(o > x for o in others)}
        side = 3 - side if met[side] and not met[3 - side] else side
        self.drop(w, (*LEAVE, WALKS, TURNS, 3001))
        if self.sits(w):
            self.low(w, self.ground(w), at)
        turn = self.on[0][w].face != (1 if side == 1 else -1)
        if turn:
            self.face(w, 1 if side == 1 else -1, at)
        self.add(w, 2001, side, round(at + .5 * turn, 2))

    # ── what follows from earlier orders ──
    def goal(self, w):
        """Where a way of the draft leads on a stage on which others stand elsewhere by now: beside whom it led, on the side somebody comes from now; away from whom it led away; else, and for
        everybody who comes in, to the same place."""
        was, now = self.ways[0][0], self.now[0].get(w)
        x, old, others = was['on'][w][1], was['before'].get(w), [k for k in was['after'] if k != w and k in self.stay[0]]
        if not others or not old:
            return x
        far = lambda k, x: x - was['on'][k][1]
        k = min(others, key=lambda k: abs(far(k, x)))
        if abs(far(k, x)) <= 500 and abs(far(k, x)) < abs(far(k, old[1])):
            here, side = self.on[0][k].x, 1 if far(k, x) > 0 else -1
            if abs(here - was['on'][k][1]) < 100:
                return x
            if now and (far(k, old[1]) > 0) == (side > 0):
                side = 1 if now.x > here else -1
            return here + side * abs(far(k, x))
        if now:
            k = min(others, key=lambda k: abs(far(k, old[1])))
            if abs(far(k, x)) > abs(far(k, old[1])):
                return now.x + abs(x - old[1]) * (1 if now.x >= self.on[0][k].x else -1)
        return x

    def follow(self):
        """The movements of the draft on a stage on which people stand elsewhere: whoever goes somewhere still gets there, whoever is there does not come in once more, whoever has been
        sent off comes back with their next words, and whoever turns looks at whom they were to look at."""
        if self.called:
            return
        was, cast = self.ways[0][0], list(dict.fromkeys([*self.says, *(a[0] for a in self.roles if a[1] != PAPER)]))
        if was['cut'] in ('new', 'same', 'first') or all(was['before'] == {w: v[:4] for w, v in now.items()} and all(w in on and abs(on[w].x - v[1]) < 1 for w, v in was['on'].items()) for (was, _), now, on in zip(self.ways, self.now, self.on)):
            return
        if not self.one:
            return self.meet(cast)
        for w in cast:
            here, before = w in self.now[0], w in was['before']
            if before and w not in was['on']:  # the call they were in ends here
                continue
            if here and not before:
                with self.seated(w):
                    self.drop(w, (*ENTER, FLIPS, WALKS, TURNS))
                if self.of(w, (SITS,)) and w in was['on']:
                    self.low(w, was['on'][w][2])
            elif here:
                self.onward(w)
            elif w not in was['on']:
                continue
            elif before and not (w in self.says or self.of(w, (WALKS,)) and not self.of(w, LEAVE)):
                self.drop(w)
            elif before or abs(self.on[0][w].x - self.goal(w)) > 1:
                x, slides = self.goal(w), bool(self.of(w, (WALKS, 1001))) if before else not self.of(w, (1002, 1003))
                comes = next(iter(self.of(w, ENTER)), None)
                at, side = (self.begins(comes), next((v for v in (*comes[5:6], comes[3] if len(comes) > 3 else 0) if v in (1, 2)), None)) if comes else (0, None)
                sight = _sight({k: At(*was['on'][k]) for k in {w, *was['after']}}, w)
                self.arrive(w, x, 1001 if slides else 1002, at, side, others=False)
                if sight and sight[0] in self.stay[0]:
                    self.face(w, self.towards(w, sight[0]) * (1 if sight[1] else -1))
                self.low(w, was['on'][w][2])

    def meet(self, cast):
        """The same where ways meet on which people do not stand in the same places: what the draft has here stays, as far as it can be on all of them. Where somebody is to be seen who has gone
        on one of these ways, they come in there, and nothing happens where they are."""
        for w in cast:
            odd = lambda y: not -400 < y - self.ground(w) < 30
            if self.of(w, (SITS,)) and any(w in on and odd(on[w].y) and not (w in was['on'] and odd(was['on'][w][2])) for (was, _), on in zip(self.ways, self.on)):  # sits there already, or stands, on one of these ways
                self.drop(w, (SITS,))
            here, before, axis = [w in now for now in self.now], [w in was['before'] for was, _ in self.ways], next((now[w].axis for now in self.now if w in now and now[w].axis in HOME), None)
            if here == before:
                continue
            if all(here):
                with self.seated(w):
                    self.drop(w, (*ENTER, FLIPS, WALKS, TURNS))
            elif w not in self.says and not self.of(w, (*ENTER, WALKS)):
                self.roles = [a for a in self.roles if a[0] != w or a[1] in LEAVE]
            elif axis and not self.of(w, LEAVE):
                self.drop(w, (*ENTER, FLIPS, WALKS, TURNS))
                self.roles.insert(0, [w, 1002, 1, axis, 0])
            self.play()

    def onward(self, w):
        """The same for somebody who is there, on this stage as in the draft."""
        was, now = self.ways[0][0], self.now[0][w]
        old, then, leaves = was['before'][w], At(*was['on'][w]), self.of(w, LEAVE)
        steps, seats, turns = self.of(w, (WALKS,)), self.of(w, ENTER), bool(self.of(w, (TURNS,)))
        at = min(map(self.begins, [*steps, *seats]), default=0)
        if leaves:
            if leaves[-1][1] == 2001 and now[1:4] != old[1:4]:
                self.out(w, next((int(a[2]) for a in leaves if len(a) > 2 and a[2] in (1, 2)), then.axis if then.axis in (1, 2) else 1 if now.x < 0 else 2), min(map(self.begins, [*leaves, *self.of(w, (TURNS,))])))
            return
        if (steps or seats) and abs(self.on[0][w].x - (x := self.goal(w))) > 1:
            self.drop(w, (*ENTER, FLIPS))
            spot = self.free(w, x, CLOSE)
            if abs((x if spot is None else spot) - now.x) < 60:
                self.drop(w, (WALKS,))
            else:
                self.put(w, x if spot is None else spot, at)
        if self.of(w, (WALKS,)) and now.y < old[2] and not self.of(w, (SITS,)):  # made to sit since then
            self.low(w, then.y, at)
        if self.of(w, (SITS,)) and abs(self.on[0][w].y - then.y) > 1:
            self.low(w, then.y, min(map(self.begins, self.of(w, (SITS,)))))
        if turns or steps or seats:
            sight = _sight({k: At(*was['on'][k]) for k in {w, *was['after']}}, w)
            way = self.towards(w, sight[0]) * (1 if sight[1] else -1) if sight and sight[0] in self.stay[0] else then.face
            if self.on[0][w].face != way:
                self.face(w, way, min(map(self.begins, self.of(w, (TURNS,))), default=at))

    def finish(self):
        """Once everything on a line is ordered: whoever was in the way of somebody may have gone since, whoever has moved stands where there is room, whoever was looked at is looked at
        still, and whoever speaks is there, whatever way has led here."""
        if self.called:
            return
        for w, x in self.want.items():
            if isinstance(x, tuple):
                x = self.on[0][x[0]].x + x[1] * x[2] if x[0] in self.stay[0] else None
            if w in self.stay[0] and x is not None and abs(x) <= EDGE and abs(self.on[0][w].x - x) > 60 and (spot := self.free(w, x)) is not None and abs(spot - x) < abs(self.on[0][w].x - x) - 60:
                self.put(w, spot, min(map(self.begins, self.of(w, (*ENTER, WALKS))), default=0))
        for w, (k, towards) in self.eye.items():
            if w in self.stay[0] and (k is None or k in self.stay[0]) and self.on[0][w].face != (way := self.towards(w, k) * (1 if towards else -1)):
                self.face(w, way, self.when(w, (*ENTER, WALKS)))
        for w in dict.fromkeys([*(a[0] for a in self.roles if a[1] in (*ENTER, WALKS)), *(w for w in self.on[0] if w not in self.now[0])]):
            if w not in self.on[0] or self.on[0][w].axis not in HOME or w in self.still or self.fits(w):
                continue
            x = self.free(w, self.on[0][w].x, NEAR if self.of(w, ENTER) else CLOSE)
            if x is not None:
                self.put(w, x, min(map(self.begins, self.of(w, (*ENTER, WALKS))), default=0))
            elif self.roles != self.plain and not self.of(w, ENTER):  # nowhere on all ways that lead here: the step is not made
                self.drop(w, (WALKS,))
        for w in self.stay[0] & set(self.now[0]) if self.one and self.roles != self.plain else ():
            sight = _sight(self.now[0], w)
            if w not in self.eye and sight and sight[1] and sight[0] in self.stay[0] and self.of(sight[0], (WALKS,)) and not self.of(w, (*ENTER, WALKS, TURNS)):
                if not _sight({k: self.on[0][k] for k in self.stay[0]}, w)[1]:  # whom they looked at has gone past them, and nobody else is there to look at
                    self.face(w, self.towards(w, sight[0]), self.when(sight[0], (WALKS,)))
        for n, (was, _) in enumerate(self.ways):
            for w in [w for w in self.stay[n] if self.on[n][w].axis not in HOME and (w in self.says or w in was['on'] and was['on'][w][0] in HOME)]:
                side = next((on[w].axis for on in self.on if w in on and on[w].axis in HOME), None)
                if side:
                    self.roles.insert(0, [w, 1002, 1, side, 0])
                    self.play()
                else:
                    self.arrive(w, was['on'][w][1] if w in was['on'] and was['on'][w][0] in HOME else 0)

    def close(self, old, new, moves_on):
        """The last line of a branch: what follows is played after the other answers as well, and the game turns round, sinks and rises only from what somebody is. So whoever was turned in the
        branch, or made to sit, and `moves_on` in this scene is again as the draft has it at this point, but for what was ordered before the question. `old`, `new`: everybody at the
        question. Who it was."""
        out, seen, was = set(), lambda on, w, k: (on[k].x < on[w].x) == (on[w].face == 1), [{w: At(*v) for w, v in did['on'].items()} for did, _ in self.ways]
        alike = lambda some, w: len({on[w][2:4] for on in some if w in on}) == 1
        then = {w: was[0][w] for w in self.ways[0][0]['after']}
        for w in [w for w in self.stay[0] if w in then and alike(self.on, w) and alike(was, w)]:
            had, sight, both = self.on[0][w], _sight(then, w), w in old and w in new
            if had[1:4] == then[w][1:4] or not moves_on(w):
                continue
            if sight and sight[0] in self.stay[0]:
                k, towards = sight
                if both and k in old and k in new:
                    towards ^= seen(old, w, k) != seen(new, w, k)
                if had.face != (way := self.towards(w, k) * (1 if towards else -1)):
                    self.face(w, way, self.when(w))
            y = then[w].y + (new[w].y - old[w].y if both else 0)
            if abs(had.y - y) > 9:
                self.low(w, y, self.when(w))
            out |= {w} if self.on[0][w] != had else set()
        return out

    def result(self):
        """The row as it is to be."""
        more, lights = {}, ids(self.row.get('highlights'))
        if sorted(map(str, self.roles)) == sorted(map(str, self.plain)):  # the same movements in another order: the draft stays if it comes to the same
            mine, there = self.roles, self.on
            self.roles = self.plain
            self.play()
            self.roles = self.plain if self.on == there else mine
        if self.roles != self.plain:
            more['roles'] = self.roles
        if self.screen:
            more['screenEffect'] = self.screen
        if more and not self.says:  # on a line of the narrator whoever shows something stands in the light: 5 of 6 in the original
            there = [w for w in lights if w not in self.ways[0][0]['on'] or w in self.on[0]]
            there += [w for w in self.glow if w not in there and w in self.on[0]]
            more.update({'highlights': there} if there != lights else {})
        return {**self.row, **more} if more else self.row

    # ── one order ──
    def do(self, o):
        verb, w, stage = o['verb'], o['who'], self.ways[0][1]
        if stage.cg and self.effect != 4017:
            raise Refused('这一句显示插画，看不到人物')
        if self.called and verb in PLACES | {'turn', 'face', 'away'}:
            raise Refused('通话时不能换位置')
        if w != ALL or verb == 'spread':
            return getattr(self, '_' + verb)(w, o['what'], o['late'])
        failed = []
        for k in sorted(self.stay[0]):
            try:
                getattr(self, '_' + verb)(k, o['what'], o['late'])
            except Refused as why:
                failed.append(why)
        if failed and len(failed) == len(self.stay[0]) or not self.stay[0]:
            raise failed[0] if failed else Refused('台上没有人')

    @staticmethod
    def _is(what, sort):
        return next((v for k, v in what or () if k == sort), None)

    def _partner(self, w, what):
        k = self._is(what, 'who')
        if k is None:
            raise Refused('没有写明是谁')
        if k == w:
            raise Refused('不能以自己为目标')
        if k not in self.stay[0]:
            raise Refused(f'{self.show.name(k)}此时不在台上')
        return k

    def walk(self, w, x, late, k=None, side=0):
        """Somebody goes to a place, looking where they go, and then at whom they have come to, or back at the others when nobody is in front of them."""
        if comes := self.of(w, ENTER):  # on the way in still: there at once
            at = self.begins(comes[0])
            if not self.settle(w, x, k, side, at):
                raise Refused('台上已经站满')
            return self.face(w, self.towards(w, k))
        me, at = self.now[0].get(w, self.on[0][w]).x, self.after(w, late, ())
        if self.sits(w):
            self.low(w, self.ground(w), at)
        if not self.settle(w, x, k, side, at):
            raise Refused('台上已经站满')
        x = self.on[0][w].x
        if abs(x - me) < 60:
            raise Already('已经站在那里')
        way = 1 if x < me else -1
        look = self.towards(w, k) if k is not None else way if any((self.on[0][o].x < x) == (way == 1) for o in self.stay[0] if o != w) else self.towards(w)
        self.face(w, look, at if look == way else round(at + .5, 2))
        self.until(w, at + .5)

    def _come(self, w, what, late, code=1001):
        if w in self.now[0]:
            raise Refused(f'{self.show.name(w)}已经在台上，要换位置写“走到”')
        again = any(a[0] == w and a[1] in ENTER for a in self.plain)  # the draft has them come in here as well, whatever way has led here
        k, side, x = (self._is(what, sort) for sort in ('who', 'side', 'x'))
        xs, at = [self.on[0][o].x for o in self.stay[0] if o != w], self.over if late else 0
        if k is not None and k != w and k in self.stay[0]:
            return self._join(w, k, {1: -1, 2: 1}.get(side), CLOSE, late, code)
        side = side or ((1 if xs and sum(xs) > 0 else 2) if x is None else 1 if x < 0 else 2)
        self.want[w] = x = HOME[side] if x is None else max(-EDGE, min(EDGE, x))
        self.arrive(w, x, code, at, side if side != 3 else 2 if xs and sum(xs) <= 0 else 1)
        if not again and any(w in now and (abs(on[w].x - now[w].x) > 60 or on[w].face != now[w].face) for now, on in zip(self.now, self.on)):
            raise Refused(f'这一句在其他选择之后也会播放，{self.show.name(w)}那时已经在台上')
        self.eye[w] = None, True
        self.until(w, at + .5)

    def _show(self, w, what, late):
        self._come(w, what, late, 1002)

    def _leaves(self, w):
        """Whoever goes on this line already goes as the order says. Nobody goes who has something to say right after."""
        if self.of(w, LEAVE):
            self.drop(w, (*LEAVE, TURNS))
        self.there(w, True)
        if self.of(w, ENTER) and w not in self.now[0]:
            raise Refused('此人在同一句才登场')
        if (n := self.again(w)) and n <= SOON:
            raise Refused(f'{self.show.name(w)}在 {n} 句之后还要说话，中间没有再登场')

    def _go(self, w, what, late):
        self._leaves(w)
        side, x = self._is(what, 'side'), self.on[0][w].x
        self.out(w, side if side in (1, 2) else 1 if x < 0 else 2, max(self.over if late else 0, int(w in self.says)))  # whoever says something first is seen saying it
        self.until(w, self.begins(self.of(w, LEAVE)[0]) + .5)

    def _fade(self, w, what, late):
        self._leaves(w)
        self.drop(w, (WALKS, TURNS))
        self.add(w, 2002, max(self.after(w, late), int(w in self.says)))

    def _join(self, w, k, side, gap, late, code=1001):
        """Somebody goes, or comes in, to stand next to another one. `side`: 1 right of them, -1 left. None: where they come from, or past them when the others would have to make room there."""
        here, x = self.on[0][k].x, self.on[0][w].x if w in self.on[0] else None
        taken = lambda s, far: abs(here + s * far) > EDGE or any(-1 < s * (self.on[0][o].x - here) < far + 250 for o in self.stay[0] if o not in (w, k))
        mine = side or (1 if (x > here if x is not None else here <= 0) else -1)
        ways = [(s, far) for s in ((mine,) if side else (mine, -mine)) for far in dict.fromkeys((gap, CLOSE)) if not taken(s, far)]
        mine, gap = ways[0] if ways and (ways[0][0] == mine or self.squeeze(w, here + mine * CLOSE, k, mine) is None or len(self.squeeze(w, here + mine * CLOSE, k, mine)[1]) > 2) else (mine, CLOSE)
        self.want[w], self.eye[w] = (k, mine, gap), (k, True)
        if w not in self.on[0]:
            self.arrive(w, here + mine * gap, code, self.over if late else 0, 1 if mine < 0 else 2, k=k)
        self.walk(w, here + mine * gap, late, k, mine)

    def _near(self, w, what, late):
        k = self._partner(w, what)
        if w in self.on[0] and w in self.now[0]:
            if abs(self.there(w).x - self.on[0][k].x) <= REACH:
                raise Already(f'与{self.show.name(k)}已经站在一起')
        elif w in self.on[0]:
            self.there(w)
        self._join(w, k, {1: -1, 2: 1}.get(self._is(what, 'side')), NEAR, late)

    def _beside(self, w, what, late):
        if self._is(what, 'who') is None:
            return self._to(w, what, late)
        k, side = self._partner(w, what), {1: -1, 2: 1}.get(self._is(what, 'side'))
        if side is None:
            return self._near(w, what, late)
        if w in self.on[0] and ROOM <= side * (self.there(w).x - self.on[0][k].x) <= REACH and w in self.now[0]:
            raise Already('已经站在那里')
        self._join(w, k, side, CLOSE, late)

    def _to(self, w, what, late):
        k, side, x = (self._is(what, sort) for sort in ('who', 'side', 'x'))
        if k is not None:
            return self._beside(w, what, late)
        if x is None and side is None:
            raise Refused('没有写明走到哪里')
        if w not in self.on[0]:
            return self._come(w, what, late)
        self.there(w)
        self.want[w] = x = max(-EDGE, min(EDGE, x)) if x is not None else HOME[side]
        self.walk(w, x, late)

    def _back(self, w, what, late):
        me = self.there(w)
        sight = _sight({k: self.on[0][k] for k in self.stay[0]}, w)
        way = (1 if me.x >= self.on[0][sight[0]].x else -1) if sight else me.face
        at = self.after(w, late, ())
        if not self.settle(w, me.x + way * 250, at=at) or way * (self.on[0][w].x - me.x) < 80:
            raise Refused('身后没有地方可退')
        self.until(w, at + .5)

    def _turn(self, w, what, late):
        if what:
            return self._face(w, what, late)
        self.there(w)
        if self.of(w, (TURNS,)):
            raise Already('这一句已经转过身')
        self.face(w, -self.on[0][w].face, self.after(w, late))

    def _face(self, w, what, late, towards=True):
        me, side = self.there(w), self._is(what, 'side')
        if self._is(what, 'who') is None and side is None:
            return self._turn(w, None, late)
        k = self._partner(w, what) if self._is(what, 'who') is not None else None
        if k is not None and abs(self.on[0][k].x - me.x) < 60:
            raise Refused('两人站在同一处')
        way = (self.towards(w, k) if k is not None else {1: 1, 2: -1}.get(side) or (1 if me.x > 0 else -1)) * (1 if towards else -1)
        if k is not None:
            self.eye[w] = k, towards
        if me.face == way:
            raise Already(f'已经{"面向" if towards else "背对"}{self.show.name(k) if k is not None else SIDE[side] + "侧"}')
        self.face(w, way, self.after(w, late))

    def _away(self, w, what, late):
        self._face(w, what, late, False)

    def _low(self, w, far, late):
        me, ground, far = self.there(w), self.ground(w), 10 * round(far * self.show.tall(w) / 11000)
        if me.y - ground <= 30 - far:
            raise Already('已经坐下或蹲下')
        at = self.after(w, late)
        self.low(w, ground - far, at)
        self.until(w, at + .5)

    def _sit(self, w, what, late):
        self._low(w, 100, late)

    def _crouch(self, w, what, late):
        self._low(w, 150, late)

    def _fall(self, w, what, late):
        self._low(w, 220, late)
        self.drop(w, (3002,))
        self.add(w, 3002, .4, self.begins(self.of(w, (SITS,))[0]))

    def _rise(self, w, what, late):
        self.there(w)
        if not self.sits(w):
            raise Already('此人站着')
        at = self.after(w, late)
        self.low(w, self.ground(w), at)
        self.until(w, at + .5)

    def _small(self, w, name, late):
        self.there(w)
        kind, more = SMALL[name][0], [*SMALL[name][1:]]
        more[1] = self.after(w, late)
        self.drop(w, (kind,))
        self.add(w, kind, *more)
        self.until(w, more[1] + .5)

    def _nod(self, w, what, late):
        self._small(w, 'nod', late)

    def _hop(self, w, what, late):
        self._small(w, 'hop', late)

    def _bow(self, w, what, late):
        self._small(w, 'bow', late)

    def _shake(self, w, what, late):
        self._small(w, 'shake', late)

    def _look(self, w, what, late):
        self.there(w)
        has, calm = self.show.looks(w), what in ('默认', '平静', '')
        if not has:
            if calm:
                raise Already('只有一张立绘')
            return self._bubble(w, what, late)  # a single picture shows what somebody feels in a bubble
        face = 0 if calm else has.get(what) or has.get(craft.feeling(what)) or (FACE_NAMES.index(what) if what in FACE_NAMES and FACE_NAMES.index(what) in has.values() else None)
        if face is None:
            raise Refused(f'{self.show.name(w)}没有表情“{what}”，有：{"、".join(has)}')
        if self.on[0][w].pose == face:
            raise Already('已经是这个表情')
        self.drop(w, (FACES,))
        self.add(w, FACES, face)
        self.glow.append(w)

    def _bubble(self, w, what, late):
        self.there(w)
        icon = next((k for k, v in studio_stage.BUBBLES.items() if v == what), None) or craft.BUBBLES.get(craft.feeling(what))
        if not icon:
            raise Refused(f'没有气泡“{what}”')
        self.drop(w, (BUBBLE,))
        self.add(w, BUBBLE, icon, self.after(w, late))
        self.glow.append(w)

    def _cancel(self, w, what, late):
        codes = CLASSES.get(what) or tuple(c for some in CLASSES.values() for c in some)
        if self.of(w, ENTER) and (what == '登场' or w not in self.now[0] and w not in self.says and not any(a[0] == w and a[1] in ENTER for a in acts(self.row))):  # nobody can move who is not there; or it was only this step that brought them back
            codes = None
        elif self.of(w, ENTER) and w not in self.now[0]:  # the step that belongs to coming in
            codes = [c for c in codes if c != WALKS]
        elif what == '退场' and self.of(w, LEAVE):
            codes = (*LEAVE, TURNS)
        if not (self.of(w, codes) if codes else True):
            raise Already('这一句没有这一项')
        with self.seated(w):
            self.drop(w, codes)

    def _spread(self, w, what, late):
        some = sorted(self.stay[0], key=lambda k: self.on[0][k].x)
        if len(some) < 3:
            raise Refused('台上不足三人')
        wide = min(800, 1800 / (len(some) - 1))
        middle = max(-900 + wide * (len(some) - 1) / 2, min(900 - wide * (len(some) - 1) / 2, sum(self.on[0][k].x for k in some) / len(some)))
        spots = {k: round(middle + wide * (n - (len(some) - 1) / 2), -1) for n, k in enumerate(some)}
        if all(abs(self.on[0][k].x - x) < 100 for k, x in spots.items()):
            raise Already('已经站开')
        at = self.over if late else 0
        for k, x in spots.items():
            if abs(self.on[0][k].x - x) >= 60:
                self.put(k, x, self.begins(self.of(k, ENTER)[0]) if self.of(k, ENTER) else at)
        self.over = round(at + .5, 2)

    def _quake(self, w, what, late):
        self._screen([4001])

    def _flash(self, w, what, late):
        self._screen([4012, 1])

    def _screen(self, effect):
        if (self.row.get('screenEffect') or [0])[0]:
            raise Refused('这一句已有画面效果')
        self.screen = effect


# ── all lines ──
class Way:
    """How somebody can have come to a line: the stage of the draft and the new one, which ways of the Show have come the same way ({way: how many lines of it}), what the two stages
    were like at the questions that are still open, and who stands badly by now (see `strays`)."""
    __slots__ = ('girl', 'old', 'new', 'at', 'forks', 'bad')

    def __init__(self, girl, old, new, at, forks=(), bad=frozenset()):
        self.girl, self.old, self.new, self.at, self.forks, self.bad = girl, old, new, at, forks, bad


class Trip:
    """All ways through the chapter of a Show at once, for both protagonists: every line comes after everything that can lead to it, with whoever has come there differently."""
    MOST = 8  # ways that differ at one line. Those the director has read are always among them

    def __init__(self, show):
        doc, chain = show.doc, show.chain
        self.show, self.bgs, self.starts = show, studio_craft._backgrounds(doc), [t for t in ids(doc['events'][str(show.event)].get('talkId')) if str(t) in doc['talks']]
        self.onward = {(t, girl): list(dict.fromkeys(x for x, _ in craft.follow(doc['talks'][str(t)], doc['options'], girl) if str(x) in doc['talks'])) for t in chain for girl in (0, 1)}
        self.into = Counter(x for t in chain for x in {*self.onward[t, 0], *self.onward[t, 1]})
        self.waiting = {}

    def row(self, t):
        return self.show.rows.get(t) or self.show.doc['talks'][str(t)]

    def reach(self, t, way):
        for other in self.waiting.setdefault(t, []):
            if other.girl == way.girl and other.new.key() == way.new.key() and other.old.key() == way.old.key():
                other.at.update(way.at)
                return
        if len(self.waiting[t]) < self.MOST or way.at:
            self.waiting[t].append(way)

    def go(self, staged):
        """`staged`(line, row, the ways that lead there, what the row does on each of them) gives the row to be played in its place."""
        ways, whose, mine = [[line for line, _ in way.way] for way in self.show.ways], [int(way.cast.girl) for way in self.show.ways], int(self.show.ways[0].cast.girl)
        both = len(self.starts) > 1 or any(some != self.onward[t, 1] for (t, girl), some in self.onward.items() if not girl)
        for girl in (mine, 1 - mine)[:1 + both]:
            for t in self.starts[girl if len(self.starts) > 1 else 0:][:1]:
                self.reach(t, Way(girl, craft.Stage(self.bgs), craft.Stage(self.bgs), {k: 0 for k in range(len(ways)) if girl == whose[k]}))
        for t in self.show.chain:
            here, row = self.waiting.pop(t, []), self.row(t)
            if not here:
                continue  # only a story that goes back leads there
            for way in here if craft.words(row) else ():
                way.at = {k: n + 1 for k, n in way.at.items() if n < len(ways[k]) and ways[k][n] == t}
            here.sort(key=lambda way: min(way.at, default=99))
            was = [way.old.step(row) for way in here]
            new = staged(t, row, here, was)
            for did, way in zip(was, here):
                way.new.step(new)
                if did['cut'] in ('new', 'same', 'first'):  # nobody is there any more who was there at the question
                    way.forks = (({}, {}),) * len(way.forks)
                after = self.onward[t, way.girl]
                if len(after) > 1:
                    way.forks = (*way.forks, tuple({w: At(r.axis, r.x, r.y, r.face, r.pose) for w, r in stage.roles.items()} for stage in (way.old, way.new)))
                for n, x in enumerate(after):
                    own = (lambda stage: stage) if n == len(after) - 1 else (lambda stage: stage.copy())
                    self.reach(x, Way(way.girl, own(way.old), own(way.new), {**way.at}, way.forks[:-1] if self.into[x] > 1 else way.forks, way.bad))


def carried(show, given, locked=(), later=()):
    """({line: its row with the orders carried out}, [(order, why not)]) for the draft of `show`. Every line is staged with all ways in view that lead to it: a step that is right after one
    answer must not lead somebody out of the picture after the other. `locked`: lines that keep what they have. `later`: orders that will be carried out after these."""
    trip, rows, refused, by, locked = Trip(show), {}, [], {}, {*locked, *show.foreign}
    shocks = sum(show.rows[t].get('screenEffect') != show.doc['talks'][str(t)].get('screenEffect') for t in show.rows)
    for o in given:
        by.setdefault(o['line'], []).append(o)
    refused += [(o, '这一句已不在剧情中' if t not in show.chain else '这一句刚刚有修改，保持原样') for t, some in by.items() if t not in show.chain or t in locked for o in some]

    def ahead(t, way, ends):
        """[(line, how many lines later, its row)] of all that can follow in the same scene. `ends`(line, row): nobody asks for what comes behind this one."""
        todo, seen, bg = [(x, 1) for x in trip.onward[t, way.girl]], set(), int(num(trip.row(t).get('bg')))
        while todo:
            x, far = todo.pop(0)
            row, spoken = trip.row(x), bool(craft.words(trip.row(x)))
            if x in seen or far > 99 or spoken and craft._new_scene(row, bg if bg > 0 else way.new.bg, trip.bgs):
                continue
            seen.add(x)
            if spoken:
                yield x, far, row
            if not spoken or not ends(x, row):
                todo += [(y, far + spoken) for y in trip.onward[x, way.girl]]

    def again(t, way, w):
        """After how many lines somebody speaks, or is called up, who goes on this one and does not come in again before."""
        back = lambda x, row: any(a[0] == w and a[1] in ENTER for a in acts(row)) or any(o['who'] == w and o['verb'] in ('come', 'show', 'near', 'beside', 'to') for o in by.get(x, ()))
        calls = lambda row: int(num((row.get('screenEffect') or [0])[0])) == 4007 and w == (ids(row.get('highlights')) or [0])[0]
        return next((far for x, far, row in ahead(t, way, back) if not back(x, row) and (w in ids(row.get('roleIds')) or calls(row))), None)

    def moves_on(t, way, w):
        """Whether somebody walks, turns, sits down or gets up later in this scene."""
        told = {o['line'] for o in (*given, *later) if o['who'] in (w, ALL) and (o['verb'] in (*PLACES, 'face', 'away') or o['verb'] == 'turn' and o['what'])}
        gone = lambda x, row: any(a[0] == w and a[1] in (*ENTER, *LEAVE) for a in acts(row))
        return any(x in told or any(a[0] == w and a[1] in (WALKS, TURNS, SITS, 2001) for a in acts(row)) for x, _, row in ahead(t, way, gone))

    def staged(t, row, here, was):
        nonlocal shocks
        if not craft.words(row) or t in locked:
            return row
        hand = Hand(show, row, [(did, way.new) for did, way in zip(was, here)], lambda w: again(t, here[0], w), {w for x, w in show.still if x == t})
        hand.follow()
        for o in by.get(t, ()):
            kept = hand.kept()
            try:
                if o['verb'] in ('quake', 'flash') and shocks >= SHOCKS:
                    raise Refused(f'整章已有 {SHOCKS} 次画面效果')
                hand.do(o)
                shocks += o['verb'] in ('quake', 'flash')
            except Refused as why:
                hand.back(kept, isinstance(why, Already))
                refused.append((o, '' if isinstance(why, Already) else why.message))
        hand.finish()
        after = trip.onward[t, here[0].girl]
        if len(after) == 1 and trip.into[after[0]] > 1 and here[0].forks and not hand.called:
            turned = hand.close(*({}, {}) if was[0]['cut'] in ('new', 'same', 'first') else here[0].forks[-1], lambda w: moves_on(t, here[0], w))
            refused.extend((o, '这是分支的最后一句，下一句在其他选择之后也会播放，方向与坐站须与提问时一致') for o in by.get(t, ())
                           if o['who'] in turned and o['verb'] in ('turn', 'face', 'away', 'sit', 'crouch', 'fall', 'rise') and not any(o is x for x, _ in refused))
        new = hand.result()
        rows.update({t: new} if new is not row else {})
        return new
    trip.go(staged)
    return rows, refused


def strays(draft, show):
    """[(line, people)]: who stands outside the picture or on top of somebody else, or speaks and is not there, on any way through the chapter where it is not so in the draft. The line on
    which it begins."""
    out, trip = [], Trip(draft)

    def look(t, row, here, was):
        new = show.rows.get(t) or row
        for did, way in zip(was, here):
            now, bad = _twin(way.new).step(new), set()
            then, there = did['after'], sorted((v[1], w) for w, v in now['after'].items())
            if not now['empty'] and not way.new.phone:
                bad |= {frozenset([w]) for x, w in there if abs(x) > EDGE + 1 and not (w in then and abs(then[w][1]) >= abs(x) - 1)}
                bad |= {frozenset([a, b]) for (x, a), (y, b) in zip(there, there[1:]) if y - x < 115 and not (a in then and b in then and abs(then[a][1] - then[b][1]) <= y - x + 1)}
                bad |= {frozenset([w]) for w in ids(row.get('roleIds')) if w in did['on'] and did['on'][w][0] in HOME and (w not in now['on'] or w in now['ghost'])}
            if fresh := bad - way.bad:
                out.append((t, set().union(*fresh)))
            way.bad = frozenset(bad)
        return new
    trip.go(look)
    return out


def played(show, rounds, locked=()):
    """(the chapter with the orders of these rounds carried out one round after the other, [the orders], [(order, why not)])."""
    done, refused = [], []
    for n, given in enumerate(rounds):
        rows, no = carried(show, given, locked, [o for some in rounds[n + 1:] for o in some])
        show = Show(show.author, show.pid, show.doc, show.event, {**show.rows, **rows}, like=show)
        done += [o for o in given if not any(o is x for x, _ in no)]
        refused += [x for x in no if x[1]]
    return show, done, refused


def tidied(show, locked=()):
    """The draft before anybody looks at it: whoever comes in where somebody stands already, or outside the picture, stands where there is room. Not where that would do harm on another way."""
    of = lambda rows, t, w: [a for a in acts(rows.get(t) or show.rows.get(t) or show.doc['talks'][str(t)]) if a[0] == w]
    before = faults(show)
    for _ in range(6):
        there = played(show, [[]], locked)[0]
        wrong = next(iter(strays(show, there) + [(show.lines[n - 1], {w, by} - {None}) for (kind, w), (n, _, by) in faults(there).items() if (kind, w) not in before]), None) if there.rows else None
        if not wrong:
            return there
        moved = [(t, w) for t in show.chain[:show.chain.index(wrong[0]) + 1] if t in there.rows for w in {a[0] for a in acts(there.rows[t])} if of(there.rows, t, w) != of({}, t, w)]
        if not moved:
            break
        show.still |= {([x for x in moved if x[1] in wrong[1]] or moved)[-1]}
    show.still |= {(t, w) for t in show.chain for row in [show.rows.get(t) or show.doc['talks'][str(t)]] for w in {*ids(row.get('roleIds')), *(a[0] for a in acts(row))}}
    return show


def cleaned(draft, rounds, locked=(), patience=2):
    """The same when nobody looks any more. The order after which somebody is covered, stands outside or speaks unseen is taken back: the latest one without which it is not so."""
    before, at, taken, end = faults(draft), {t: n for n, t in enumerate(draft.chain)}, [], time.monotonic() + patience

    def wrong(show):
        """[(where in the chapter, who, what is wrong)], what comes first in front"""
        seen = [(at[show.lines[n - 1]], {w, by}, text) for (_, w), (n, text, by) in faults(show).items() if (_, w) not in before]
        return sorted(seen + [(at[t], who, f'{"、".join(show.name(w) for w in sorted(who))}在另一种选择之后没有地方可站。') for t, who in strays(draft, show)], key=lambda v: v[0])
    show, done, refused = played(draft, rounds, locked)
    bad = wrong(show)
    while bad:
        where, who, what = bad[0]
        mine = sorted((o for o in done if at[o['line']] <= where and (o['who'] in who or o['who'] == ALL)), key=lambda o: (o['verb'] not in PLACES, -at[o['line']]))
        for less in [*([o] for o in mine[:4] if time.monotonic() < end), mine, [o for o in done if o['verb'] in PLACES], done]:
            fewer = [[o for o in given if not any(o is x for x in less)] for given in rounds]
            there = played(draft, fewer, locked)
            if less and len(left := wrong(there[0])) < len(bad):
                rounds, (show, done, refused), bad = fewer, there, left
                taken += [(o, f'照此执行后，{what.rstrip("。")}') for o in less]
                break
        else:
            break
    return show, done, refused + taken


# ── the conversation ──
class Look:
    """One going over. `first()` and `answered(text)` give what is asked next, {'text', 'pages', 'bare': the text for one who gets no pictures}, or None when it is over. `show`: the
    chapter as it is by now, `done`: the orders carried out, `refused`: [(order, why not)]."""

    def __init__(self, author, pid, doc, event, title='', sees=True, looks=2, wish=''):
        self.begun = Show(author, pid, doc, event)
        self.known, self.title, self.sees, self.looks, self.wish, self.rounds, self.done, self.refused, self.locked = [], title or str(self.begun.doc['events'][str(event)].get('title') or event), sees, looks, wish, [], [], [], ()
        self.show = self.tidy = tidied(self.begun)

    def _pictures(self, show, only, lead):
        made = show.pictures(only) if self.sees else {'pages': []}
        return (f'\n{lead}{made["note"]}\n' if made['pages'] else ''), made['pages']

    def _ask(self, text, pages=(), note=''):
        return {'text': text, 'pages': pages, 'bare': text.replace(note, '') if note else text}

    def board(self, now='初稿的'):
        """(the words of the chapter with the places, the faces, the bubbles and what is doubtful, the pictures, what is said about these)"""
        show, found = self.show, doubts(self.show, ready=True)
        self.known = [text for _, text in found]
        faces = [f"{show.name(w)}：{'、'.join(['默认', *has]) if has else '只有一张立绘'}" for w in sorted(show.names) for has in [show.looks(w)]]
        note, pages = self._pictures(show, None, f'附图是{now}分镜。')
        return BOARD.format(title=self.title, now=now, told=told(show), faces='；'.join(faces), bubbles='、'.join(studio_stage.BUBBLES.values()), pictures=note,
                            doubts='\n程序按文字与坐标找出的疑点，不一定成立，逐条对照上下文判断。“可用”之后是程序拟的指令，合适时照写，不合适时另写或不写：\n' + '\n'.join(f'[{n}] {t}' for n, t in found) + '\n' if found else ''), pages, note

    def first(self):
        if not self.show.lines:
            return None
        size, (text, pages, note) = len(self.show.lines), self.board()
        wish = f'作者对这一段演出的要求：{self.wish.strip()}\n以上由作者提出，优先于守则与下面的一切建议。\n\n' if self.wish.strip() else ''
        return self._ask(wish + ASK.format(board=text, low=max(3, size // 8), high=max(6, size // 3)), pages, note)

    def answered(self, answer):
        given, lost = orders(answer, self.show)
        if not given and not self.rounds and self.looks > 1 and not NOTHING_MORE.fullmatch(answer.strip()):  # prose, or a form of its own: it is told once more how orders are written
            self.looks = 1
            return self._ask(WHAT)
        self.looks -= 1
        self.rounds += [given] if given else []
        if not given or not self.looks:
            self.show, self.done, self.refused = cleaned(self.tidy, self.rounds)
            return None
        self.show, self.done, self.refused = played(self.show, [given])
        return self._ask(*self.second(lost))

    def second(self, lost=(), closing=READY):
        """What has come of the orders, for whoever has given them: (text, pages, what is said about these)."""
        show = self.show
        touched = {o['line'] for o in self.done}
        near = {show.lines[k] for line in touched for i in [show.n[line] - 1] for k in (i - 1, i, i + 1) if 0 <= k < len(show.lines)}
        note, pages = self._pictures(show, touched, '附图是这几句现在的画面。')
        not_done = [f"{o['text']}：{why}" for o, why in self.refused] + [f'{row}：{why}' for row, why in lost]
        wrong = [f'[{n}] {t}' for n, t, _ in faults(show).values()]
        fresh = [f'[{n}] {t}' for n, t in doubts(show, ready=True) if t not in self.known and f'[{n}] {t}' not in wrong][:6]
        return AGAIN.format(count=len(self.done), told=told(show, near), pictures=note, refused='没有执行的几条：\n' + '\n'.join(not_done) + '\n' if not_done else '',
                            faults=('画面上还有：\n' + '\n'.join(wrong) + '\n' if wrong else '') + ('现在的画面上又有的疑点，不一定成立：\n' + '\n'.join(fresh) + '\n' if fresh else ''), closing=closing), pages, note

    def anew(self, doc, locked):
        """The same orders for the chapter as it is by now: somebody has worked on it while the director was thinking. `locked`: the lines that were changed."""
        begun, self.locked = Show(self.begun.author, self.begun.pid, doc, self.begun.event), {*self.locked, *locked}
        self.begun, self.tidy = begun, tidied(begun, self.locked)
        self.show, self.done, self.refused = cleaned(self.tidy, self.rounds, self.locked)

    def rows(self):
        """{line: its row} of all lines that are other than in the mod now."""
        was = self.begun.doc['talks']
        return {t: row for t, row in self.show.rows.items() if any((row.get(k) or []) != (was[str(t)].get(k) or []) for k in STAGED)}

    def changes(self):
        """What has been changed, a sentence for each line with the orders that have come to something there, and one for the lines on which people only stand elsewhere because of them."""
        show, rows = self.show, self.rows()
        sort = lambda o: next((n for n, some in enumerate((('come', 'show', 'go', 'fade', 'near', 'beside', 'to', 'back'), ('turn', 'face', 'away'), ('sit', 'crouch', 'fall', 'rise'))) if o['verb'] in some), o['verb'])
        undone = lambda o, later: later['line'] == o['line'] and later['who'] == o['who'] and (o['verb'] == 'cancel' or sort(later) == sort(o) or later['verb'] == 'cancel' and (later['what'] or '动作') == KIND.get(o['verb'], '动作'))
        said, quote = {}, lambda line: f'第 {show.n[line]} 句“{_short(show.doc["talks"][str(line)])}”'
        for n, o in enumerate(self.done):
            if o['line'] in rows and not any(undone(o, later) for later in self.done[n + 1:]):
                said.setdefault(o['line'], []).append(_worded(o, show))
        rest = [line for line in rows if line in show.n and line not in said]
        return [f'{quote(line)}：{"，".join(dict.fromkeys(said[line]))}。' for line in sorted(said, key=show.n.get)] + ([f'{quote(min(rest, key=show.n.get))}{f"等 {len(rest)} 句" if len(rest) > 1 else ""}：站位随之调整。'] if rest else [])


def _short(row, size=12):
    text = craft.words(row)
    return text[:size] + '……' * (len(text) > size)


def _worded(o, show):
    """An order in the words of the software."""
    of, what = lambda sort: Hand._is(what, sort), o['what'] if isinstance(o['what'], list) else []
    who, name = '众人' if o['who'] == ALL else '画面' if o['who'] is None else show.name(o['who']), show.name(of('who')) if of('who') is not None else ''
    side, x = SIDE.get(of('side'), ''), of('x')
    place = f'{name}{side}侧' if name and side else f'{name}身旁' if name else f'{side}侧' if side in ('左', '右') else '中间' if side else f'横坐标 {x}' if x is not None else ''
    said = {'come': f'从{side}侧走来' if side in ('左', '右') else '走来', 'show': f'出现在{place}' if place else '登场', 'go': f'向{side}侧走开' if side in ('左', '右') else '走开', 'fade': '退场', 'near': f'走近{name}', 'beside': f'站到{place}', 'to': f'移动到{place}',
            'back': '后退', 'turn': '转身', 'face': f'面向{name or place}', 'away': f'背对{name or place}', 'sit': '坐下', 'crouch': '蹲下', 'fall': '摔倒', 'rise': '起身', 'nod': '点头', 'bow': '鞠躬', 'hop': '跳动', 'shake': '摇晃', 'look': f'表情改为“{o["what"] or "默认"}”',
            'bubble': f'显示气泡“{o["what"]}”', 'spread': '站开', 'quake': '震动', 'flash': '闪白'}
    return f'去掉{who}的{o["what"] or "动作与表情"}' if o['verb'] == 'cancel' else who + said[o['verb']]


# ── for a program outside, in its own conversation ──
def board(author, pid, event, sees=True):
    """What somebody needs who directs an event: {'text': its words with who stands where, the faces there are and what is doubtful, 'pages': the storyboard as JPEG, 'doubts'}. An event of the
    original can be looked at as well."""
    going = Look(author, pid, author._load(pid)[1], event, sees=sees)
    going.show = going.begun
    text, pages, _ = going.board('现在的')
    return {'text': text.strip(), 'pages': pages, 'doubts': [f'[{n}] {t}' for n, t in doubts(going.show)]}


def staged(author, pid, event, given, sees=True):
    """The orders of somebody outside carried out: {'rows': {line: its row}, of which STAGED is to be written, 'done': [orders], 'refused': [(order, why not)], 'text': what has come of it and
    what may be looked at once more, 'pages': the pictures of these lines}. Nothing is written here."""
    going = Look(author, pid, author._load(pid)[1], event, sees=sees)
    some, lost = orders(given if isinstance(given, str) else '\n'.join(map(str, given)), going.show)
    going.show, going.done, going.refused = cleaned(going.tidy, [some])
    text, pages, _ = going.second(lost, CLOSED)
    return {'rows': going.rows() if going.done else {}, 'done': [o['text'] for o in going.done], 'refused': [(o['text'], why) for o, why in going.refused] + lost, 'text': text, 'pages': pages}


# ── in the editor ──
WHERE = 'AI 助手：核对画面'
BLIND = re.compile(r'image|vision|multi-?modal|modalit|picture|\bVLM\b|unknown variant|图片|图像|视觉|多模态|接口返回错误 (?:400|413|415|422|500)', re.I)


class Changed(Exception):
    """Somebody has worked on these lines in the meantime."""

    def __init__(self, lines):
        super().__init__()
        self.lines = lines


def sees(helper, session):
    """Whether pictures go with the request: what the connection says about the chosen model. Where it says nothing it is tried, and a refusal is remembered until the editor is closed."""
    link, model = helper.link(session.data['link']), session.data['model']
    if (link['id'], model) in helper.__dict__.get('blind', ()):
        return False
    known = [m for m in link.get('models') or [] if isinstance(m, dict)]
    return bool((next((m for m in known if m.get('id') == model), None) or next((m for m in known if m.get('default')), None) or {}).get('images', True))


class _Director:
    """The conversation with the model. One that turns out to see nothing is asked the same without pictures, in a new conversation: some tools would send the refused picture again with every
    word that follows."""

    def __init__(self, helper, session):
        self.helper, self.session, self.said, self.saw = helper, session, [], False
        self.talk = self._begun()

    def _begun(self):
        return assistant_reader.Talk(self.helper, self.session, RULES, 'eyes', WHERE)

    def say(self, ask):
        try:
            answer = self.talk.say(ask['text'], ask['pages'])
            self.saw = self.saw or bool(ask['pages'])
        except links.LinkError:
            if not ask['pages'] or not BLIND.search(self.talk.complaint):
                raise
            self.close()
            self.talk = self._begun()
            answer = self.talk.say('\n\n'.join([*(x for bare, was in self.said for x in (bare, f'你交回的指令：\n{was}')), ask['bare']]))
            self.helper.__dict__.setdefault('blind', set()).add((self.helper.link(self.session.data['link'])['id'], self.session.data['model']))
        self.said.append((ask['bare'], answer))
        return answer

    def close(self):
        self.talk.close()


def look(helper, session, author, pid, event, wish='', show=None):
    """The whole going over of one event of the mod: {'done': what was changed, 'left': what is still not right, both as sentences for the author, 'saw': whether pictures were looked at}.
    The mod is read under the lock of the editor, the model asked without it, and everything written in one step like by any other tool. A line that has been changed in the meantime,
    in the window or in the file, keeps what it has. `wish`: the author's own words about how it is to be staged. `show(words)` hears what is being done and may raise Stopped. Raises Stopped, or
    LinkError in words the author can read; nothing has been written then."""
    import assistant_tools
    import studio_mcp
    lock, tell = helper.server.location_lock, show or (lambda words: None)
    with lock:
        doc = author._load(pid)[1]
    tell('绘制分镜')
    going, director = Look(author, pid, doc, event, sees=sees(helper, session), wish=wish), _Director(helper, session)
    try:
        ask = going.first()
        while ask:
            tell('核对画面')
            answer = director.say(ask)
            going.sees = going.sees and (director.saw or not ask['pages'])
            ask = going.answered(answer)
    finally:
        director.close()

    def write():
        work, rows = author._draft(pid), going.rows()
        now, was = work.doc, going.begun.doc
        if str(event) not in now['events']:
            raise Changed(())
        changed = {t for t in {*author._chain(now, event), *going.begun.chain} if now['talks'].get(str(t)) != was['talks'].get(str(t)) or t in now['_busy']['talks']}
        if changed - {*going.locked}:
            raise Changed(changed)
        for line, row in rows.items():
            work.row('talks', line).update({k: row[k] for k in STAGED if k in row})
        return author._save(work, {'event': event})
    for _ in range(4):
        if not going.rows():
            break
        tell('写入演出')
        try:
            helper.carry_out(session, assistant_tools.DIRECT, studio_mcp.persistent(write))  # what it changes hangs on the row of that name
            break
        except Changed as error:
            with lock:
                now = author._load(pid)[1]
            if str(event) not in now['events'] or not author._chain(now, event):
                raise assistant_reader.Stopped from None  # there is nothing to stage any more
            going.anew(now, error.lines)
    else:
        return {'done': [], 'left': [], 'saw': director.saw}
    quote = lambda n: _short(going.show.doc['talks'][str(going.show.lines[n - 1])])
    return {'done': going.changes(), 'left': [f'第 {n} 句“{quote(n)}”：{problem}' for n, problem, _ in faults(going.show).values()][:3], 'saw': director.saw}
