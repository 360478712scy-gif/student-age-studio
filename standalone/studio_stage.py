"""What a player sees and hears at every line of a story, in words, for AI tools.

`Scene` follows the game's own NewTalkView line by line: who stands where, with which face and in which clothes, the picture,
what lies over it, a CG, a call on the telephone. With it get_event shows a line, a change says what is to be seen now, and the
rehearsal goes through an event the way the game does, the protagonist's sex and the conditions on lines included.
"""
import json
import re
from types import SimpleNamespace

import craft
import outfits
import wording

from studio_agent import ACTION_NAMES, AXIS_NAMES, CHOICE_LIMITS, ENTRY, EXIT, PROTAGONIST, SEVERAL, SHOW, AgentError, acts, choices, ids, is_number, near

MOVES = {'滑入': 1001, '直接登场': 1001, '登场': 1002, '渐显': 1002, '渐显登场': 1002, '从下方登场': 1003, '滑出': 2001, '滑动退场': 2001, '退场': 2002, '渐隐': 2002, '渐隐退场': 2002,
         '表情': 3000, '切换表情': 3000, '跳跃': 3001, '跳动': 3001, '跳': 3001, '摇晃': 3002, '发抖': 3002, '颤抖': 3002, '调整大小': 3003, '移动': 3004, '水平移动': 3004, '转身': 3005,
         '换装': 3006, '服装': 3006, '更换服装': 3006, '翻转': 3007, '垂直移动': 3008, '竖直移动': 3008, '坐下': 3008, '蹲下': 3008, '起身': 3008, '站起': 3008, '气泡': 3009, '气泡表情': 3009,
         '黑影': 3012, '剪影': 3012, '取消黑影': 3013, '显露': 3013, '发型': 3014, '纸条': 5001,
         '走来': 1001, '跑来': 1001, '走进来': 1001, '离开': 2002, '离场': 2002, '下场': 2002, '走开': 2001, '跑开': 2001, '晃动': 3002}
SAID = ('登场', '滑入', '从下方登场', '退场', '滑出', '表情', '换装', '气泡', '跳跃', '点头', '鞠躬', '摇晃', '转身', '移动', '垂直移动', '坐下', '起身', '黑影', '取消黑影', '翻转', '调整大小', '发型')
REST = {1001: [1, 3, 0], 1002: [1, 3, 0], 1003: [1, 3, 0], 2001: [0, 0], 2002: [0], 3001: [1, 0, 0], 3002: [.4, 0], 3003: [1.1, 0], 3005: [0], 3007: [0], 3012: [], 3013: []}  # what follows a movement nobody says more about
HEIGHT = {'坐下': -100, '蹲下': -100, '起身': 100, '站起': 100}
ASIDE = {w: n for n, words in ((1, '左 左侧 左边 向左 往左 left'), (2, '右 右侧 右边 向右 往右 right'), (3, '中 中间 中央 middle'), (4, '上 向上 往上 up'), (5, '下 向下 往下 down')) for w in words.split()}
TIMES = {'一次': 1, '两次': 2, '二次': 2, '三次': 3, '1次': 1, '2次': 2, '3次': 3}
MEASURES = {1001: '位置、从哪一侧进来（左或右）', 1002: '位置、延迟秒数', 1003: '位置、延迟秒数', 2001: '方向（左或右）、延迟秒数', 2002: '延迟秒数', 3001: '次数、延迟秒数、力度', 3002: '时长秒数、延迟秒数', 3003: '放大', 3004: '方向（左或右）或距离（200 为向右）、延迟秒数', 3005: '面向（左或右）或延迟秒数', 3007: '面向（左或右）或延迟秒数', 3008: '方向（上或下）或距离（-100 为坐下）、延迟秒数', 3009: '气泡编号或含义、延迟秒数', 3014: '发型编号'}
BUBBLES = {3: '微笑', 16: '怀疑', 23: '思考', 28: '白眼', 37: '脸红', 38: '惊讶', 39: '惊吓', 40: '焦急', 41: '疲惫', 42: '害怕', 43: '错愕', 45: '失落', 49: '暴怒', 50: '生气', 58: '不满', 59: '无语', 61: '俏皮', 62: '坏笑', 64: '大笑',
           70: '欢笑', 79: '庆祝', 80: '委屈', 89: '诧异', 91: '叹气', 92: '大哭', 93: '尴尬', 96: '担忧', 102: '斜眼笑', 103: '得意', 105: '释然', 107: '羞涩', 109: '鼓掌', 114: '恼火'}  # by the pictures themselves
BRINGS = (3006, 3007, 3012, 3013, 3014)  # movements that bring in somebody who is not there yet
TINTS = {4002: '模糊', 4009: '旧照片', 4010: '反色'}
WIDTH = 90  # characters that fit into the box of a line


def spoken(row):
    """Whether the game shows this line at all: one without words is passed over, with everything that was set on it but its effects."""
    return bool(str((row or {}).get('content') or '').strip())


def bridge(row):
    """A line without words that does nothing but lead on, as the editor puts behind the branches of a condition."""
    return bool(row) and not spoken(row) and not any(row.get(k) for k in ('check', 'effect', 'miniGame', 'nextTalk2'))


def through(doc, targets):
    """These ways on, past lines that only lead on."""
    out = []
    for t in ids(targets):
        seen = set()
        while bridge(doc['talks'].get(str(t))) and t not in seen:
            seen.add(t)
            t = next(iter(ids(doc['talks'][str(t)].get('nextTalk'))), 0)
        out.append(t)
    return out if any(out) else []


def quoted(row, size=20):
    text = re.sub(r'<[^>]*>|\s+', ' ', str((row or {}).get('content') or '')).strip()
    return f'“{text[:size]}{"…" if len(text) > size else ""}”'


class Scene:
    """What is to be seen at one line."""

    def __init__(self):
        self.people, self.leaving, self.kept, self.tint = {}, [], {}, []
        self.bg, self.cg, self.dark, self.call, self.last = 0, None, 0, None, 2

    def copy(self):
        twin = Scene.__new__(Scene)
        twin.__dict__.update({k: {p: dict(r) for p, r in v.items()} if k == 'people' else dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v for k, v in self.__dict__.items()})
        return twin

    def enter(self, person, side=0):
        """Somebody comes in, or walks to another side. Without a side the game takes the one opposite of whoever spoke last."""
        there = self.people.get(person)
        side = int(side) if side in (1, 2, 3) else there['side'] if there and there['side'] else 1 if self.last == 3 else self.last % 2 + 1
        if there and there['side']:
            if there['side'] != side:
                there.update(side=side, x=0, y=0)
            return
        self.people[person] = {'side': side, 'flip': bool(there and there['flip']), 'face': there['face'] if there else 0, 'outfit': there['outfit'] if there and there['outfit'] is not None else self.kept.get(person), 'shadow': bool(there and there['shadow']), 'x': 0, 'y': 0, 'phone': False}

    def _bare(self, person, lands):
        """Somebody who speaks or moves and was never let in: `side` stays empty, so that whoever writes the line knows an entrance is missing,
        and `lands` says where the game shows them all the same, at the side that is free or right in the middle."""
        return self.people.setdefault(person, {'side': None, 'lands': lands, 'flip': False, 'face': 0, 'outfit': self.kept.get(person), 'shadow': False, 'x': 0, 'y': 0, 'phone': False})

    def step(self, doc, row):
        """Go on to this line. False when the game passes over it."""
        for person in self.leaving:
            self.people.pop(person, None)
        self.leaving = []
        if not spoken(row):
            return False
        bg, screen = row.get('bg') or 0, [v for v in row.get('screenEffect') or [] if isinstance(v, (int, float))]
        code = int(screen[0]) if screen else 0
        if bg in (-1, -2) or bg > 0 and bg != self.bg and str(int(bg)) in doc.get('backgrounds', {}):
            if bg != -2 and self.cg is None:  # behind a CG the picture changes and everybody stays
                self.people, self.last = {}, 2
            if bg > 0:
                self.bg, self.tint = int(bg), []
        speakers, moves, before = [p for p in ids(row.get('roleIds')) if p >= 0], acts(row), set(self.people)
        for person in speakers if not moves else ():
            self.enter(person)
        for a in sorted(moves, key=lambda a: a[1] not in ENTRY):
            person, what, more = a[0], a[1], a[2:]
            if what == 5001:
                continue
            if what in EXIT:
                self.leaving += [person] if person in self.people and person not in self.leaving else []
                continue
            if what in ENTRY or person not in self.people and what in BRINGS:
                self.enter(person, more[1] if what in ENTRY and len(more) > 1 else 0)
            role = self._bare(person, 1 if self.last == 3 else self.last % 2 + 1)
            value = more[0] if more else 0
            if what == 3000:
                role['face'] = int(value)
            elif what in (3005, 3007):
                role['flip'] = not role['flip']
            elif what == 3006:
                role['outfit'] = int(value)
                figure = doc.get('persons', {}).get(str(person)) or {}
                if person not in before or any(figure.get(k) for k in ('l2d', 'l2d2')):  # a drawn figure forgets clothes that were changed after it had come in
                    self.kept[person] = int(value)
            elif what in (3012, 3013):
                role['shadow'] = what == 3012
            elif what in (3004, 3008):
                role['x' if what == 3004 else 'y'] += value
        for person in speakers if moves else ():
            if person not in self.people and not (code == 4007 and person in screen[2:]):  # the movements of the line leave out who speaks: the game puts them right in the middle, in nobody's place
                self._bare(person, 3)
        if code in TINTS:
            self.tint = [t for t in self.tint if code == 4002 or t == '模糊'] + ([TINTS[code]] if TINTS[code] not in self.tint else [])
        elif code == 4003:
            self.tint = []
        elif code == 4011:
            self.dark = screen[1] if len(screen) > 1 else 0
        elif code in (4015, 4016, 4019):
            self.cg = int(screen[1]) if len(screen) > 1 else 0
        elif code == 4017:
            self.cg = None
        elif code == 4007 and len(screen) > 2 and ids(row.get('roleIds')):
            holder = (ids(row.get('highlights')) or [PROTAGONIST])[0]
            side = {1: 2, 2: 1}.get((self.people.get(holder) or {}).get('side'), 2)
            self.call = {'bg': int(screen[1]), 'who': [int(v) for v in screen[2:]], 'holder': holder, 'seen': [*[int(v) for v in screen[2:]], *speakers, *ids(row.get('highlights')), holder]}
            for person in self.call['who']:
                self.people[person] = {**(self.people.get(person) or {'flip': False, 'face': 0, 'outfit': self.kept.get(person), 'shadow': False}), 'side': side, 'x': 0, 'y': 0, 'phone': True}
        elif code == 4008 and self.call:
            for person in self.call['who']:
                self.people.pop(person, None)
            self.leaving, self.call = [p for p in self.leaving if p in self.people], None
        self.last = (self.people.get(speakers[0]) or {}).get('side') or self.last if speakers else 2
        return True

    def visible(self, person):
        """Whether the player can see this person: on the stage, and on the line while somebody telephones."""
        there = self.people.get(person)
        return bool(there and (there['side'] or there.get('lands')) and (not self.call or person in self.call['seen']))


def beginnings(author, doc, owner, line=None):
    """Where the story of a line starts: with its event, or for a dialogue outside events with the line nothing leads to."""
    row = doc['events'].get(str(owner)) if owner else None
    if row:
        return [*ids(row.get('talkId')), *[t for o in ids(row.get('options')) for t in ids((doc['options'].get(str(o)) or {}).get('talkId'))]]
    lead, at, seen = {}, line, set()
    for k, r in doc['talks'].items():
        if int(k) // 1000 == int(line or 0) // 1000:
            for x in author._following(doc, k):
                lead.setdefault(x, int(k))
    while at in lead and at not in seen:
        seen.add(at)
        at = lead[at]
    return [at] if at else []


# ── in words ──
def outfit(author, pid, person, number):
    slots = (author._side(pid, 'PersonOutfitCfg').get(str(person)) or {}).get('slots') or {}
    return (slots.get(str(number)) or {}).get('name') or {0: '便服', 1: '校服'}.get(number) or outfits.NAMES.get(number) or f'服装 {number}'


def paper(doc, ident):
    row = doc.get('papers', {}).get(str(ident)) or {}
    return {'id': ident, 'text': row.get('content') or '', **({'name': row['name']} if row.get('name') else {})}


def bob(author, doc, action, row=None):
    """跳跃, 点头 or 鞠躬: what a 3001 is on this line. The words tell, then the numbers; not on a line of the original, where they mean something else."""
    more, ident = [*action[2:], 0, 0, 0][:3], str((row or {}).get('id') or 0)
    written = next((name for name, (times, _, deep) in craft.BOBS.items() if (more[0], more[2]) == (times, deep)), None)
    theirs = lambda: not author._own(doc, 'talks', ident) and author.store.original_dialogue.rows('TalkCfg', [ident])
    return craft.bobbed(row) or (written if written and not theirs() else ACTION_NAMES[3001])


def movement(author, doc, pid, action, row=None):
    """One movement in words, with everything somebody needs to write it down again. `row`: the line it is on."""
    code, more = int(action[1]), action[2:]
    text, value = f'{author._person_name(doc, action[0])} {bob(author, doc, action, row) if code == 3001 else ACTION_NAMES.get(code, "动作 " + str(code))}', more[0] if more else None
    if code in ENTRY and len(more) > 1:
        return text + f'（{AXIS_NAMES.get(more[1], more[1])}）'
    if code == 2001 and value in (1, 2):
        return text + f'（向{AXIS_NAMES[value]}）'
    if code == 3000 and more:
        return text + f'：{author._faces(doc, action[0])[0].get(int(value)) or int(value)}'
    if code == 3006 and more:
        return text + f'：{outfit(author, pid, action[0], int(value))}'
    if code == 3009 and more:
        return text + f'：{int(value)}' + (f'（{BUBBLES[int(value)]}）' if int(value) in BUBBLES else '')
    if code in (3004, 3008) and more:
        return text + f' {value:+g}' + ('（坐下、蹲下）' if code == 3008 and value < 0 else '（起身）' if code == 3008 else '')
    if code == 5001 and more:
        return f'展开纸条 {int(value)}{quoted({"content": paper(doc, int(value))["text"]}, 12)}'
    return text


def looks(author, doc, pid, scene):
    """{name: where and how}: “右（高兴、演出服）”."""
    out = {}
    for person, r in scene.people.items():
        more = [author._faces(doc, person)[0].get(r['face']) or f'表情 {r["face"]}'] if r['face'] else []
        more += [outfit(author, pid, person, r['outfit'])] if r['outfit'] is not None else []
        more += [w for w, on in (('黑影', r['shadow']), ('低处', r['y'] < 0), ('通话中', r['phone']), ('不在画面中', scene.call and person not in scene.call['seen']), ('退场', person in scene.leaving), ('未写登场', not r['side'])) if on]
        side = AXIS_NAMES.get(r['side'] or r.get('lands'), '')
        out[author._person_name(doc, person)] = side + (f'（{"、".join(more)}）' if more and side else '、'.join(more))
    return out


def over(author, doc, pid, scene, name):
    """What lies over the picture."""
    out = ['全黑（闭眼）' if scene.dark >= .9 else '半黑（闭眼）'] if scene.dark else []
    out += scene.tint
    out += ['CG：' + name('CGCfg', scene.cg)] if scene.cg is not None else []
    return out + ([f'通话：{SEVERAL(author._person_name(doc, p) for p in scene.call["who"])}（{name("BgCfg", scene.call["bg"])}）'] if scene.call else [])


def seen(author, doc, pid, scene, name):
    """One line of an answer: what is to be seen now."""
    shown = over(author, doc, pid, scene, name)
    return {'onStage': looks(author, doc, pid, scene), **({'background': name('BgCfg', scene.bg)} if scene.bg else {}), **({'screen': shown} if shown else {})}


def first_choice(doc, row):
    """The option the game takes when the time is up: the first one that can be chosen."""
    offered = [doc['options'].get(str(o)) or {} for o in choices(row)]
    return next((o for o in offered if not [c for c in o.get('precondition') or [] if c != [999, 1000]]), offered[0] if offered else None)


def reader(author, pid, doc, chain, name):
    """show(line, the one listed behind it): a line with everything on it, the way get_event lists it. What can be written is called as
    the writing tools call it."""
    import scoring
    follows, cues = scoring.graph(doc['talks'], doc['options'], chain), doc.get('audioCues') or {}
    music, covered = author._starts(pid, doc, chain, follows), {int(t) for g in cues.get('bgm') or [] for t in g.get('talkIds') or []}
    from studio_logic import logic
    say = lambda kind, rows: [logic().say(kind, r, name) for r in rows or [] if isinstance(r, list)]
    people = lambda found: SEVERAL(author._person_name(doc, p) for p in found)
    both = lambda found: found[0] if len(found) == 1 else {'男主角': found[0], '女主角': found[1]}

    came = {}
    for t in chain:  # who gets a line: whoever meets the condition judged before it, or one of the two protagonists
        row = doc['talks'][str(t)]
        asked = SEVERAL(say('condition', row.get('check')))
        for field in ('nextTalk', 'nextTalk2') if not choices(row) else ():
            for n, x in enumerate(way := through(doc, row.get(field))):
                came.setdefault(x, []).append((asked and (asked if field == 'nextTalk' else f'不满足“{asked}”'), ['男主角', '女主角'][min(n, 1)] if len(way) > 1 else ''))
        for o in choices(row):
            for x in [x for f in ('talkId', 'talkId2') for x in through(doc, (doc['options'].get(str(o)) or {}).get(f))]:
                came.setdefault(x, []).append(('', ''))
    only = {x: '，'.join(said) for x, ways in came.items() if (said := [next(iter(w)) for w in map(set, zip(*ways)) if len(w) == 1 and '' not in w])}
    for t in chain:  # and so do the lines behind it, up to where the ways meet
        row = doc['talks'][str(t)]
        if t in only and not choices(row) and not row.get('check'):
            only.update({x: only[t] for x in through(doc, row.get('nextTalk')) if came.get(x) == [('', '')]})

    def picture(screen):
        code, value = int(screen[0]), screen[1:]
        if code in (4015, 4017):
            return 'cg', name('CGCfg', value[0]) if code == 4015 and value else 'end'
        if code == 4007 and len(value) > 1:
            return 'screen', {'effect': '打电话', 'who': [author._person_name(doc, p) for p in value[1:]], 'background': name('BgCfg', value[0])}
        if code == 4011:
            return 'screen', '睁眼' if not (value or [1])[0] else '闭眼' if value[:1] in ([], [1]) else {'effect': '闭眼', 'value': value[0]}
        if code in (4004, 4018) and value:
            return 'screen', {'effect': SHOW[code], 'value': name('ItemCfg / BookCfg' if code == 4004 else 'BgCfg', value[0])}
        return 'screen', SHOW.get(code, str(screen))

    def show(tid, behind=None):
        talk = doc['talks'][str(tid)]
        who = ids(talk.get('roleIds')) or [-1]
        line = {'id': tid, 'speaker': people(who), **({'displayName': talk['roleName']} if talk.get('roleName') else {}), 'text': talk.get('content') or ''} if spoken(talk) else {'id': tid, 'note': '没有文字，游戏直接经过' + ('，只在这里判断条件' if talk.get('check') else '') + '。'}
        if tid in only:
            line['onlyIf'] = only[tid]
        moves = acts(talk)
        if (staged := [movement(author, doc, pid, a, talk) for a in moves if a[1] != 5001]):
            line['stage'] = staged
        notes = [paper(doc, int(a[2])) for a in moves if a[1] == 5001 and len(a) > 2]
        if notes:
            line['paper'] = notes[0]
        if ids(talk.get('highlights')):
            line['highlights'] = [author._person_name(doc, p) for p in ids(talk['highlights'])]
        if talk.get('bg'):
            line['background'] = {-1: '黑屏', -2: '黑屏保留人物'}.get(talk['bg']) or name('BgCfg', talk['bg'])
        if talk.get('screenEffect') and isinstance(talk['screenEffect'][0], (int, float)):
            key, value = picture(talk['screenEffect'])
            line[key] = value
        line.update({key: talk[field] for key, field, _ in CHOICE_LIMITS if talk.get(field)})
        audio = talk.get('audio') or 0
        if tid in music:
            line['music'] = name('AudioCfg', music[tid])
        elif audio == -1:  # the piece goes on to the end; then the season's music is back at once
            line['music'] = scoring.RESTORE
        elif audio and tid not in covered:
            line['sound'] = [name('AudioCfg', audio)]
        if (cues.get('sfx') or {}).get(str(tid)):
            line['sound'] = [name('AudioCfg', c.get('audioId')) for c in cues['sfx'][str(tid)]]
        if talk.get('miniGame'):
            line['minigame'] = f'{name("MinigameCfg", int(talk["miniGame"][0]))}（胜利接 next，失败接 nextIfFailed）'
        effect = [e for e in talk.get('effect') or [] if not logic().sound(e)]
        if effect:
            line['effect'], line['effectRaw'] = say('effect', effect), effect
        offered, following = choices(talk), through(doc, talk.get('nextTalk'))
        if talk.get('check') and not offered:
            line['check'], line['checkRaw'], line['nextIfFailed'] = say('condition', talk['check']), talk['check'], both(through(doc, talk.get('nextTalk2')) or [0])
        if following and (talk.get('check') or following != [behind]) and not offered:
            line['next'] = both(following)
        elif not following and not offered:
            line['next'] = '结束'
        if offered:
            line['options'] = []
            for o in offered:
                found = doc['options'].get(str(o)) or {}
                on = lambda field: both(way) if (way := through(doc, found.get(field))) else None
                more = {'condition': say('condition', found.get('precondition')), 'conditionRaw': found.get('precondition'), 'effect': say('effect', found.get('effect')), 'effectRaw': found.get('effect'), 'check': say('condition', found.get('check')), 'checkRaw': found.get('check'),
                        'goto_if_failed': on('talkId2'), 'fail_effect': say('effect', found.get('effect2')), 'minigame': found.get('miniGame') and f'{name("MinigameCfg", int(found["miniGame"][0]))}（胜利接 goto，失败接 goto_if_failed）', 'minigameRaw': found.get('miniGame'), 'next_event': found.get('nextEvtId')}
                line['options'].append({'id': o, 'text': found.get('content') or '', 'goto': on('talkId') or '结束', **{k: v for k, v in more.items() if v}})
            if talk.get('time'):
                line['timeout'] = f'到时自动选“{(first_choice(doc, talk) or {}).get("content") or ""}”'
        return line
    return show


# ── movements as people write them ──
def leaving(author, doc, value, speaker):
    """[movement] of whoever goes on a line: names, or {name: the side they go to}."""
    out = []
    for given, side in value.items() if isinstance(value, dict) else [(v, True) for v in (value if isinstance(value, list) else [value])]:
        aside = None if side in (True, None, '', '退场') else ASIDE.get(str(side).strip(), 0)
        if aside not in (None, 1, 2) and side not in (False, '无', 0):
            raise AgentError(f'退场的方向写“左”或“右”，不写方向时原地淡出：{side!r}。')
        if side not in (False, '无', 0) and given not in (None, '', 0, False, 'none', '无'):
            out += [[p, 2001, aside, 0] if aside else [p, 2002, 0] for p in author._people(doc, given, speaker)]
    return out


def moves(author, doc, pid, value, present=None, notes=None):
    """[["谭梓君", "跳跃"], ["罗晓纯", "气泡", "尴尬"], ["谭梓君", "滑出", "左"], [104, 3009, 42, 0]] as numbers the game reads, or what is
    wrong with it. `present` tells which way somebody faces before."""
    usual = 'actions 写成 [["人物", "跳跃"], ["人物", "气泡", 42], ["人物", 3004, 200, 0]]（人物、动作名称或编号、参数）。'
    if isinstance(value, dict):
        value = [[p, *(v if isinstance(v, list) else [v])] for p, v in value.items()]
    if isinstance(value, list) and value and not any(isinstance(a, (list, dict)) for a in value):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(a, list) and len(a) > 1 for a in value):
        raise AgentError(usual)
    out = []
    for given in value:
        said, more = given[1], [float(v) if isinstance(v, str) and re.fullmatch(r'-?\d*\.\d+', v) else int(v) if is_number(v) else v for v in given[2:]]
        code = int(said) if is_number(said) or isinstance(said, float) and said == int(said) else 3001 if str(said).strip() in craft.BOBS else MOVES.get(str(said).strip())
        if code is not None and code // 1000 == 4:
            raise AgentError(f'{code}（{SHOW.get(code, "屏幕效果")}）是屏幕效果，写在人物动作里不起作用。请写在 {"cg" if code in (4015, 4017) else "screen"} 中。')
        if code is None or code not in ACTION_NAMES and code != 5001:
            raise AgentError(f'没有动作“{said}”。' + near(said, MOVES, 3, .3) + f'可用：{SEVERAL(SAID)}。')
        who = author._speaker(doc, given[0])
        if who < 0 and code != 5001:
            raise AgentError('旁白没有立绘，动作的第一项应为人物。')
        word = f'“{author._person_name(doc, who)} {ACTION_NAMES.get(code, "纸条")}”'
        more = [HEIGHT[said], *more, 0][:2] if said in HEIGHT and not more else more or craft.BOBS.get(str(said).strip(), more)
        aside, rest = ASIDE.get(str(more[0]).strip().casefold()) if more and isinstance(more[0], str) else None, more[1:]
        far = lambda usual: abs(rest[0]) if rest and isinstance(rest[0], (int, float)) and abs(rest[0]) > 5 else usual  # a distance, or only how long to wait
        if code == 1001 and len(more) > 1 and isinstance(more[1], str) and ASIDE.get(more[1].strip()) in (1, 2):  # to a place, from a side
            more = [1, author._axis(more[0]), next((v for v in more[2:] if isinstance(v, (int, float))), 0), ASIDE[more[1].strip()]]
        elif aside and code in EXIT and aside < 3:  # whoever leaves to a side slides out there
            code, more = 2001, [aside, *(rest or [0])]
        elif aside in (1, 2) and code == 3004 or aside in (4, 5) and code == 3008:
            size = far(200 if code == 3004 else 100)
            more = [-size if aside in (1, 5) else size, *([v for v in rest if abs(v) != size] or [0])]
        elif aside == 3 and code == 3004:  # to the middle: another place to stand
            code, more = 1002, [1, 3, *(rest or [0])]
        elif aside in (1, 2) and code in (3005, 3007):
            there = (present or {}).get(who)
            if there and there['side'] and there['flip'] == (aside == 2):
                if notes is not None:
                    notes.append(f'{author._person_name(doc, who)}已经面向{AXIS_NAMES[aside]}侧，不必再转身。')
                continue
            more = rest or [0]
        elif code == 3001 and more and str(more[0]).strip() in TIMES:
            more = [TIMES[str(more[0]).strip()], *(rest or [0, 0])]
        elif code == 3003 and more:
            if more[0] == '缩小' or isinstance(more[0], (int, float)) and more[0] < 1:
                raise AgentError(f'{word}在游戏中只能放大到 1.1 倍，不能缩小或指定倍数。')
            more = [1.1, *([v for v in rest if isinstance(v, (int, float))] or [0])]
        if code in ENTRY:
            more = [1, author._axis(more[0]), *(more[1:] or [0])] if more and isinstance(more[0], str) else [1, more[0], 0] if len(more) == 1 and more[0] in (1, 2, 3) else more
            if len(more) > 1 and more[1] not in (0, 1, 2, 3):
                raise AgentError(f'{word}的位置“{more[1]}”无效，应为“左”“中”“右”（1、3、2），否则人物不会出现。')
        elif code in (3000, 3004, 3006, 3008, 3009, 3014, 5001) and not more:
            raise AgentError(f'{word}缺少参数：' + {3000: '表情名', 3004: '距离，如 200 为向右', 3006: '服装名', 3008: '距离，-100 为坐下', 3009: '气泡编号或含义，如 ' + '、'.join(f'{k} {v}' for k, v in list(BUBBLES.items())[:8]), 3014: '发型编号', 5001: '纸条编号'}[code] + '。')
        elif code == 3000:
            more = [author._expression(doc, who, more[0])]
        elif code == 3006:
            more = [author._outfit(pid, who, more[0], doc)]
        elif code == 3009 and not isinstance(more[0], (int, float)):
            found = next((k for k, v in BUBBLES.items() if v == more[0]), None) or craft.BUBBLES.get(craft.feeling(more[0]))
            if found is None:
                raise AgentError(f'没有气泡“{more[0]}”。可写编号，或：' + '、'.join(f'{v}（{k}）' for k, v in BUBBLES.items()) + '。')
            more = [found, *more[1:]]
        elif code == 5001 and str(more[0]) not in doc.get('papers', {}):
            raise AgentError(f'纸条 {more[0]} 不存在。新纸条直接写 paper={{"text": 内容, "name": 落款}}。')
        more = more or REST.get(code, [])
        more = [*more, 0] if code in (3004, 3008, 3009) and len(more) == 1 else more
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in more):
            raise AgentError(f'{word}的参数无效：{json.dumps(given[2:], ensure_ascii=False)}。' + (f'可写{MEASURES[code]}。' if code in MEASURES else '这个动作没有参数。') + usual)
        out.append([max(0, who), code, *more])
    return out


# ── the rehearsal ──
def tale_of(author, doc, sex=0):
    """The events of a mod, and those of the original it speaks of, as what can and what must come up on one way."""
    import studio_plot
    from studio_logic import Tale
    line, option = studio_plot.homes(doc)
    native = author.store.catalog_rows('EvtCfg')
    known = lambda e: e if str(e) in doc['events'] or str(e) in native else None
    read = {}

    def more(e):
        if e not in read:
            found = author._native(doc, e) if str(e) in native else None
            read[e] = found and (found['events'], found['talks'], found['options'])
        return read[e]
    return Tale(doc['events'], doc['talks'], doc['options'], lambda kind, n: known(option(n) if kind == 2 else line(n)), sex, more)


def _beside(tale, option):
    """The options of the choice this one belongs to, by their words."""
    event = tale.home(2, option)
    net = tale.net(event)[0] if event is not None else {}
    rows = tale.options if str(option) in tale.options else (tale.more(event) or ({}, {}, {}))[2] if tale.more and event is not None else {}
    found = next((v for v in net.values() if (2, option) in v), [(2, option)])
    return {o: str((rows.get(str(o)) or {}).get('content') or '').strip() for _, o in found}


def _wished(picks, asked, own, known, tale, say):
    """What `choices` says about the save: an option of an earlier event by its words, a condition as the tools put it. The rest are
    the options of this event, in their order."""
    from studio_logic import opposite
    earlier, named, terms = {}, {}, {}
    for c in asked:
        for o in ids(c[2:4]) if c[0] == 3 and abs(c[1]) == 2 else ():
            for n, words in _beside(tale, o).items() if tale.home(2, o) != known.event else ():
                earlier.setdefault(words, set()).add(n)
                named.setdefault(f'{tale.row(tale.home(2, o)).get("title")}.{words}', n)
        terms.update({say([x]): x for x in (c, opposite(c)) if x and c[:2] != [999, 1000]})
    left, set_ = [], []
    for pick in picks or []:
        text = str(pick).strip()
        found = next(iter(earlier.get(text, ())), None) if len(earlier.get(text, ())) == 1 and not is_number(pick) and not any(text in w for w in own) else None
        found = found or named.get(text)
        term = [3, 2, found] if found else terms.get(text)
        if not term:
            left.append(pick)
            continue
        if known.asks(term) is False:
            raise AgentError(f'choices 中的“{text}”与该事件的触发条件或前面写的其他选择不能同时成立。')
        known.take(term)
        set_.append((term, True))
    return left, [w for w in earlier if w], set_


def play(author, mod, event_id, picks=None, gender=None):
    """Walk through an event the way the game does and report what is to be seen, plus everything that looks wrong. What depends on the
    save is taken to be fulfilled when it comes up first; from then on nothing holds that contradicts it."""
    from studio_logic import Known, logic, opposite
    project, doc = author._load(mod)
    event = author._event_id(doc, event_id)
    doc = doc if str(event) in doc['events'] else author._native(doc, event)
    pid, row, name = project['id'], author._event_row(doc, event), author.names(project['id'], doc)[0]
    only = next((c[2] for c in row.get('condition') or [] if isinstance(c, list) and c[:2] == [1, 99] and len(c) > 2), 0)
    girl = gender in ('女', 'female', 2) if gender else only == 2
    own = lambda found: (found[1] if girl and len(found) > 1 else found[0]) if found else None
    say = lambda rows: '、'.join(logic().say('condition', c, name) for c in rows)
    choose, picks = (picks, None) if callable(picks) else (None, picks)  # (line, its options, those that can be chosen) → which one, for whoever goes every way by himself
    at, scene, shown, notes, seen_ = own(ids(row.get('talkId'))), Scene(), [], [], set()
    others, entry, chain, count = {}, None, author._chain(doc, event), {}
    tale = tale_of(author, doc, 2 if girl else 1)
    known, ever, denied = Known(tale, event, 2 if girl else 1), Known(tale), []
    for c in row.get('condition') or []:
        if isinstance(c, list) and len(c) > 1 and c[:2] != [1, 99]:
            known.take(c)
            ever.take(c)
    offers = lambda t: [(doc['options'].get(str(o)) or {}) for o in choices(doc['talks'][str(t)])]
    asked = [c for t in chain for rows in [doc['talks'][str(t)].get('check'), *[o.get(f) for o in offers(t) for f in ('precondition', 'check')]] for c in rows or [] if isinstance(c, list) and len(c) > 1]
    picks, earlier, taken = _wished(picks, asked, [str(o.get('content') or '') for t in chain for o in offers(t)], known, tale, say)
    wished = picks
    if only and only != (2 if girl else 1):
        notes.append(f'该事件只在主角为{"女" if only == 2 else "男"}时触发，这里按{"女" if girl else "男"}主角播放。')

    def judged(rows, line=None):
        """(whether this holds here, what is to be said about it). “失败” in `choices` is the other side of whatever the save decides."""
        got = known.all(rows)
        if got is None:
            luck = [c for c in rows if c[:2] == [0, 1]]
            passed = picks[:1] != ['失败'] and not (luck and line in count and count[line] % 2 == 0)
            if picks[:1] in (['失败'], ['成立']):
                picks.pop(0)
            fresh = [c for c in rows if known.asks(c) is None and c[:2] != [0, 1]]
            known.takes(rows, passed)
            taken.extend((c, passed) for c in (fresh if passed or len(fresh) == 1 else ()))
            return passed, f'{say(rows)}：' + ('成立（取决于存档，这里按成立播放；另一支在 choices 中写“失败”）' if passed else '不成立')
        if got:
            return True, f'{say(rows)}：成立'
        if ever.all(rows) is False:
            notes.append(f'条件“{say(rows)}”与该事件的触发条件矛盾，要求它的句子永远不会播放。')
        alone = lambda c: (lambda k: k.take(c[0], c[1]) or k)(Known(tale, event, 2 if girl else 1))
        why = next((c for c in taken if alone(c).all(rows) is False), None)
        denied.extend([say(rows)] if why and len(rows) == 1 and not opposite(why[0]) else [])
        return False, f'{say(rows)}：不成立' + (f'（前面已按“{say([why[0]])}”{"" if why[1] else "不"}成立播放）' if why else '')
    import scoring
    music = author._starts(pid, doc, chain, scoring.graph(doc['talks'], doc['options'], chain))
    while at and len(shown) < max(400, 2 * len(chain)):
        talk = doc['talks'].get(str(at))
        if not talk:
            notes.append(f'对话 {at} 不存在，剧情在此中断。')
            break
        mark = at, len(picks), known.mark()
        if mark in seen_ and not any(c[:2] == [0, 1] for c in talk.get('check') or []):  # everything is as it was the last time: it goes on like this for ever
            out = tale.ends(event, [(3, at)])
            closed = [(o, known.all(o.get('precondition'))) for t in tale.reach(event, [(3, at)]) if t[0] == 3 and str(t[1]) in doc['talks'] for o in offers(t[1])]
            shut = [f'“{o.get("content")}”（要求{say(o["precondition"])}）' for o, got in closed if got is False and o.get('precondition') and tale.ends(event, [(2, o.get('id'))], (3, at))]
            notes.append(f'对话 {at} 附近循环播放，没有出口。' if not out else f'对话 {at} 附近反复循环，走不到结尾' + (f'：能离开的选项{SEVERAL(shut)}此时不能选。' if shut else '。'))
            break
        seen_.add(mark)
        count[at] = count.get(at, 0) + 1
        was = scene.copy()
        offered = choices(talk)
        if scene.step(doc, talk):
            entry = _line(author, doc, pid, name, at, talk, scene, was, notes)
            if at in music:
                entry['music'] = name('AudioCfg', music[at])
            shown.append(entry)
        else:
            lost = [w for w, f in (('选项', offered), ('背景', talk.get('bg')), ('登场与动作', acts(talk)), ('屏幕效果', talk.get('screenEffect'))) if f]
            if lost:
                notes.append(f'对话 {at} 没有文字，游戏会直接经过，写在上面的{SEVERAL(lost)}不会出现。')
            offered = []
        known.yes.add((3, at))
        known.changed(talk.get('effect'))
        note = any(a[1] == 5001 for a in acts(talk))
        if offered and note:
            notes.append(f'对话 {at} 带有纸条，关闭纸条后直接进入下一句，选项不会出现。请将选项移到下一句。')
            offered = []
        if offered:
            found_ = [doc['options'].get(str(o)) or {} for o in offered]
            words, open_ = [r.get('content') or '' for r in found_], [n for n, r in enumerate(found_) if known.all(r.get('precondition')) is not False]
            shut = [w for n, w in enumerate(words) if n not in open_]
            if shut:
                entry['locked'] = shut
            if choose and open_:
                found = choose(at, offered, open_)
            elif picks:
                pick = picks.pop(0)
                found = int(pick) if is_number(pick) and 0 <= int(pick) < len(offered) else next((n for n, w in enumerate(words) if str(pick) == w), next((n for n, w in enumerate(words) if str(pick) in w), None))
                if found is None:
                    raise AgentError(f'对话 {at} 没有选项“{pick}”。可选：' + '；'.join(f'{n} {w}' for n, w in enumerate(words)) + '。' + (f'之前剧情中的选择可写：{SEVERAL(earlier)}。' if earlier else ''))
                if found not in open_:
                    notes.append(f'选项“{words[found]}”此时不能选：要求{say(found_[found]["precondition"])}。')
            elif not open_:
                notes.append(f'对话 {at} 的选项此时都不能选（{"；".join(f"“{w}”要求{say(r["precondition"])}" for w, r in zip(words, found_))}），剧情停在这一句。')
                break
            else:  # whoever comes back to a question looks at what they have not seen yet
                found = next((n for n in open_ if (2, offered[n]) not in known.yes), open_[0])
            record, entry['choose'] = found_[found], words[found]
            others.update({f'选项“{w}”': (2, offered[n]) for n, w in enumerate(words) if n != found})
            if len(offered) > 1 and len({json.dumps([r.get(k) for k in ('talkId', 'effect', 'miniGame')]) for r in found_}) == 1:
                notes.append(f'对话 {at} 的选项结果完全相同。')
            if talk.get('check'):
                notes.append(f'对话 {at} 有选项，游戏不会判断这一句上的条件。条件请写在选项上。')
            if talk.get('time'):
                entry['timeout'] = f'{talk["time"]} 秒内未选时自动选“{(first_choice(doc, talk) or {}).get("content") or ""}”'
            taken += [(c, True) for c in record.get('precondition') or [] if isinstance(c, list) and known.asks(c) is None]
            known.takes(record.get('precondition'))
            known.yes.add((2, offered[found]))
            passed = True
            if record.get('check'):
                passed, told = judged(record['check'])
                entry.setdefault('check', []).append(told)
                others[f'选项“{words[found]}”{"失败" if passed else "成功"}'] = None
            known.changed(record.get('effect' if passed else 'effect2'))
            game = record.get('miniGame') or talk.get('miniGame')
            if game:  # the game that is played decides from here on
                entry['minigame'], passed = name('MinigameCfg', int(game[0])), picks[:1] != ['失败']
                if not passed:
                    picks.pop(0)
                others[f'小游戏“{entry["minigame"]}”{"失败" if passed else "胜利"}'] = None
            entry['choose'] += '' if passed else '（失败）'
            at = own(ids(record.get('talkId' if passed else 'talkId2')))
            if not at and len(offered) > 1 and not record.get('nextEvtId') and not any(isinstance(e, list) and e[:2] == [50, 100] for e in record.get('effect' if passed else 'effect2') or []):
                notes.append(f'选择“{words[found]}”{"" if passed else "失败"}后剧情直接结束，没有后续对话。')
            continue
        if ids(talk.get('option')) and not note:  # the closing button: nothing written behind it is ever shown
            if ids(talk.get('nextTalk')):
                notes.append(f'对话 {at} 带有结束按钮，剧情到此结束，之后的对话不会出现。')
            break
        onward = own(ids(talk.get('nextTalk')))
        if talk.get('miniGame'):
            word, passed = name('MinigameCfg', int(talk['miniGame'][0])), picks[:1] != ['失败']
            if not passed:
                picks.pop(0)
            (entry if entry is not None else {})['minigame'] = word
            others[f'小游戏“{word}”{"失败" if passed else "胜利"}'] = None
            onward = onward if passed else own(ids(talk.get('nextTalk2')))
        elif talk.get('check') and onward:
            passed, told = judged(talk['check'], at)
            if entry is not None:
                entry.setdefault('check', []).append(told)
            if told != f'{say(talk["check"])}：成立' and ever.all(talk['check']) is not False:
                others[f'“{say(talk["check"])}”{"不" if passed else ""}成立'] = None
            onward = onward if passed else own(ids(talk.get('nextTalk2'))) or onward
        elif len(ids(talk.get('nextTalk'))) > 1:
            others[f'{"男" if girl else "女"}主角'] = None
        at = onward
    if picks and wished:
        taken_as_true = next((f'“{str(e.get("text") or "")[:14]}”之后的条件“{t.split("：成立")[0]}”' for e in shown for t in e.get('check') or [] if '取决于存档' in t), '')  # the way that was not taken may hold them
        notes.append(f'choices 中的{SEVERAL(f"“{p}”" for p in picks[:4])}没有用到：剧情没有走到相应的选项或判定。' + (f'{taken_as_true}按成立播放；要走另一支，在 choices 中这一处写“失败”，按先后与选项写在一起。' if taken_as_true else ''))
    if scene.call:
        notes.append(f'剧情结束时还在与{SEVERAL(author._person_name(doc, p) for p in scene.call["who"])}通话。请在挂断的一句写 screen="挂电话"。')
    if not any(doc['talks'][str(t)].get('bg') for t in chain):
        notes.append('整个事件没有设置背景，将沿用触发前的画面。')
    if int(row.get('type') or 0) == 520 and not music and not any((doc['talks'][str(t)].get('audio') or 0) > 0 for t in chain):
        notes.append('表白事件没有背景音乐，可用 score_event 配乐。')
    said = [t for t in chain if any(p > 0 for p in ids(doc['talks'][str(t)].get('roleIds')))]
    if len(said) > 6 and not any(a[1] == 3000 for t in said for a in acts(doc['talks'][str(t)])):
        notes.append('全程没有切换表情。')
    left = len([t for t in chain if t not in count and spoken(doc['talks'][str(t)])])
    others = [w for w, key in others.items() if key is None or key not in known.yes]
    ways = []
    for c, held in taken:  # what to write in `choices` for the other version
        beside = [w for o in ids(c[2:4]) if c[:2] == [3, 2] and tale.home(2, o) != event for n, w in _beside(tale, o).items() if (n != o if held else n == o) and w and any(x[:2] == [3, 2] and n in x[2:4] for x in asked)]
        ways += beside or ([say([opposite(c)])] if held and opposite(c) else [say([c])] if not held else [])
    ways = [w for w in dict.fromkeys([*ways, *denied]) if not any(held and w in _beside(tale, o).values() and _beside(tale, o).get(o) == w for c, held in taken if c[:2] == [3, 2] for o in ids(c[2:4]))]
    save = {'assumed': [say([c]) if held else f'不成立：{say([c])}' for c, held in taken[:8]], 'assumedNote': '取决于存档的条件按以上情况播放，与之矛盾的一律不成立。' + (f'看另一种情况，在 choices 中写{"或".join(f"“{w}”" for w in ways[:4])}。' if ways else '')} if taken else {}
    return {'event': row.get('title'), 'protagonist': '女' if girl else '男', 'lines': shown, 'problems': list(dict.fromkeys(notes)), **save, **({'notPlayed': f'这次没有播放的还有 {left} 句，在其他走法中：{SEVERAL(others[:8]) or ("条件与触发条件矛盾，见 problems" if any("触发条件矛盾" in n for n in notes) else "没有接入剧情")}。'} if left else {})}


def rehearsal(author, mod, event_id, picks=None, gender=None):
    """What play_event answers: one way through an event, `places` where somebody comes, goes, moves or turns, “罗晓 800 朝左｜…”, and for a story of the mod what a player may
    stumble over there."""
    import assistant_eyes
    import stage_picture
    project, doc = author._load(mod)
    pid, event = project['id'], author._event_id(doc, event_id)
    own = str(event) in doc['events'] and author._own(doc, 'events', event)
    answer = play(stage_picture._There(author, pid, doc), pid, event, picks, gender)
    try:
        way = stage_picture.frames(author, pid, doc, event, picks, answer['protagonist'])
        way.cast.patience = 0  # here nobody waits for figures that have not been drawn yet: outlines tell who hides whom as well
        last = ''
        for f in way:
            now = '｜'.join(f"{author._person_name(doc, p['who'])} {p['x']:g} 朝{p['looks']}" for p in sorted(f['people'], key=lambda p: p['x']))
            if now and now != last:
                answer['lines'][f['n'] - 1]['places'] = now
            last = now
        lines = list(dict.fromkeys(line['id'] for line in answer['lines']))
        number = lambda text: re.sub(r'第 (\d+) 句', lambda m: f'对话 {lines[int(m[1]) - 1]} ' if 0 < int(m[1]) <= len(lines) else m[0], text)  # who reads this has never been given the small numbers
        found = [f'{lines[n - 1]}：{number(text)}' for n, text in assistant_eyes.doubts(assistant_eyes.Show(author, pid, doc, event, like=SimpleNamespace(ways=[way], lines=lines)))] if own else []
    except Exception as error:  # an odd picture or a damaged record of the mod takes nothing away from what was asked for
        wording.keep(error, 'AI 工具：试播的位置')
        found = []
    return {**answer, **({'doubts': found, 'doubtsNote': '按文字与坐标找出，不一定成立，对照上下文判断。演出不合适时用 suggest_staging 的 orders 改，写法见专题“演出”。'} if found else {})}


def storyboard(author, mod, event_id, rules=lambda: True, gender=None, boards=None):
    """The same for whoever can see and is to direct, every line once whatever way leads there: {'text', 'pages': sheets as JPEG}. `rules`() is asked whether it has yet to be told
    how one directs and which orders there are. `boards` keeps which lines the numbers mean, see studio_craft.directed."""
    import assistant_eyes
    import mod_advice
    project, doc = author._load(mod)
    pid, event = project['id'], author._event_id(doc, event_id)
    own = str(event) in doc['events'] and author._own(doc, 'events', event)
    if own and not author._chain(doc, event):
        raise AgentError('这个事件还没有对话。')
    board = assistant_eyes.board(author, pid, event, gender=gender)
    if not own:
        return {'text': '这是原版的剧情，供参照演出，不能修改。\n\n' + board['text'], 'pages': board['pages']}
    lines, runs = list(board['read']), []
    if boards is not None:
        boards[pid, event] = board['read']
    for n, line in enumerate(lines, 1):
        runs += [] if runs and line - n == runs[-1][0] - runs[-1][1] else [(line, n)]
    last = [n - 1 for _, n in runs[1:]] + [len(lines)]
    text = ['由你导演这一段：对照文字与分镜逐句看，把演出改好，正文一个字都不改。指令全部写好后一次提交，写入后返回改过的几句与现在的画面，再看一遍，要改的再提交一次。',
            mod_advice.call('suggest_staging', mod=project.get('name') or mod, event=event, orders=['[句号] 人物 指令', '……']), *(['', assistant_eyes.RULES[assistant_eyes.RULES.index('# 舞台'):]] if rules() else ['守则与指令的写法同前。']),
            '', '# 剧情', board['text'], '', '换背景、补转场用 edit_line 的 background 与 cast，那里写对话编号：' + '，'.join((f'[{n}]' if n == end else f'[{n}] 至 [{end}]') + f' 为 {line}' + ('' if n == end else f' 至 {line + end - n}') for (line, n), end in zip(runs, last)) + '。']
    return {'text': '\n'.join(text), 'pages': board['pages']}


def _line(author, doc, pid, name, at, talk, scene, was, notes):
    who, text = [p for p in ids(talk.get('roleIds')) if p >= 0], talk.get('content') or ''
    entry = {'id': at, 'speaker': talk.get('roleName') or SEVERAL(author._person_name(doc, p) for p in ids(talk.get('roleIds')) or [-1]), 'text': text[:60], 'onStage': looks(author, doc, pid, scene)}
    if scene.bg and scene.bg != was.bg:
        entry['background'] = name('BgCfg', scene.bg)
    if (shown := over(author, doc, pid, scene, name)) or over(author, doc, pid, was, name):
        entry['screen'] = shown or '恢复正常'
    if (acting := [movement(author, doc, pid, a, talk) for a in acts(talk) if a[1] in (3001, 3002, 3004, 3005, 3008, 3009, 5001)]):
        entry['moves'] = acting
    if len(text) > WIDTH:
        notes.append(f'对话 {at} 有 {len(text)} 字，超出对话框，宜拆成两句。')
    for person in who:
        there = scene.people.get(person) or {}
        if person > 0 and there and not scene.visible(person) and scene.cg is None:
            notes.append(f'对话 {at}：{author._person_name(doc, person)}不在通话中，说话时画面上看不到人物。')
        elif there and not there['side'] and there['lands'] == 3 and person not in was.people and scene.cg is None:
            notes.append(f'对话 {at}：{author._person_name(doc, person)}没有登场就说话，立绘会直接出现在画面正中。请用 cast 写明位置。')
    code = int((talk.get('screenEffect') or [0])[0])
    if was.call and scene.call == was.call and scene.bg != was.bg and code != 4007:  # begun once more on the new picture
        notes.append(f'对话 {at} 在通话中换了背景，之后只显示通话双方。请先在上一句写 screen="挂电话"。')
    if code == 4007 and not scene.people.get(scene.call['holder'] if scene.call else 0):
        notes.append(f'对话 {at} 开始通话时，接电话的人不在场上，游戏会报错。请让主角先登场。')
    if code == 4008 and not was.call or code == 4017 and was.cg is None:
        notes.append(f'对话 {at} 的“{"挂电话" if code == 4008 else "结束 CG"}”不起作用，此时没有正在进行的{"通话" if code == 4008 else " CG"}。')
    if talk.get('time') and not choices(talk):
        notes.append(f'对话 {at} 没有选项，限时不起作用。')
    return entry
