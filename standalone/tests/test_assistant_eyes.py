"""The director: orders as models write them are understood, and whatever is ordered nobody speaks unseen, stands on top of somebody else or outside the picture, on any way through a chapter;
what nobody has asked for stays, and words and choices always do. The people are blocks of one colour, no model is asked and nothing reaches the disk but the lines."""
import json
import random
import re
import threading
import unittest
from collections import Counter
from types import SimpleNamespace
from unittest import mock

from PIL import Image, ImageDraw

from test_studio_tools import Tools
import assistant_eyes as eyes
import assistant_links as links
import assistant_reader
import assistant_tools
import craft
import studio_craft

PEOPLE = {900: '甲文', 901: '乙小雨', 902: '丙', 903: '丁师傅', 904: '戊'}


class Stage(Tools):
    def setUp(self):
        super().setUp()
        folder = self.project.path / 'Textures'
        folder.mkdir(exist_ok=True)
        im = Image.new('RGBA', (400, 1000))
        ImageDraw.Draw(im).rectangle((50, 0, 349, 999), fill=(200, 60, 60, 255))
        im.save(folder / 'a.png')
        Image.new('RGB', (320, 180), (150, 210, 240)).save(folder / 'b.png')
        where = lambda name: f'Mods\\{self.project.package}\\Textures\\{name}'
        self.write('PersonCfg', {n: {'id': n, 'name': name, 'nicknames': ['小雨', ''] if n == 901 else ['', ''], 'gender': 2 if n == 901 else 1, 'init': [2], 'url': [where('a.png')], 'url2': [where('a.png')], 'urlParm': [0, 450, 1], 'urlParm2': [0, 450, 1], 'l2d': [], 'l2d2': [],
                                     'l2dParm': [], 'l2dParm2': [], 'bubbleParm': [980], 'bubbleParm2': [980]} for n, name in PEOPLE.items()})
        self.write('BgCfg', {n: {'id': n, 'name': name, 'url': where('b.png'), 'cloth': [0], 'gaozhongUrl': 0} for n, name in ((800, '教室'), (801, '天台'))})
        self.author = self.handler.studio

    def chapter(self, *rows, options=()):
        """An event of these lines, (who speaks or None, the words, {the rest of the row}), as the game keeps it. `options`: [(on which line, [(words, the line it leads to)])]. Everybody by their numbers."""
        n, talks = 7000001, {}
        for k, (who, text, *more) in enumerate(rows):
            talks[n + k] = {'id': n + k, 'content': text, 'roleIds': [-1 if who is None else who], 'roles': [], 'bg': 0, 'nextTalk': [n + k + 1] if k < len(rows) - 1 else [], 'option': [], 'effect': [[1, 1, 3, 5]], 'check': [], 'highlights': [], 'screenEffect': [], **(more[0] if more else {})}
        made = {}
        for line, some in options:
            talks[n + line - 1].update(option=[700000 + len(made) + k + 1 for k in range(len(some))], nextTalk=[])
            made.update({700000 + len(made) + k + 1: {'id': 700000 + len(made) + k + 1, 'content': words, 'talkId': [n + to - 1], 'talkId2': [], 'effect': [], 'precondition': [], 'check': []} for k, (words, to) in enumerate(some)})
        self.write('EvtCfg', {7000: {'id': 7000, 'title': '合照', 'type': 2, 'npc': 900, 'mapId': 0, 'talkId': [n], 'rate': 1, 'maxcount': 1, 'effect': [], 'condition': [], 'options': []}})
        self.write('TalkCfg', talks)
        self.write('OptionCfg', made)
        return eyes.Show(self.author, self.project.id, self.author._load(self.project.id)[1], 7000)

    def directed(self, show, text):
        """(what has come of these orders, [(order, why not)])"""
        given, lost = eyes.orders(text, show)
        show, _, refused = eyes.played(show, [given])
        return show, [(o['text'], why) for o, why in refused] + lost

    @staticmethod
    def on(show, n):
        """{who: (place, way they look, height)} once line n is over."""
        return {show.name(w): (p['x'], p['looks'], p['y']) for w, p in show.steps[n - 1]['after'].items()}

    @staticmethod
    def of(show, n, who):
        """What somebody does on line n: [(movement, the first number behind it)]."""
        line = show.lines[n - 1]
        return [(a[1], a[2] if len(a) > 2 else None) for a in (show.rows.get(line) or show.doc['talks'][str(line)])['roles'] if a[0] == who]


def ways(show, many=12, seed=1):
    """Ways through a chapter, drawn by lot from its rows alone."""
    talks, dice = show.doc['talks'], random.Random(seed)
    for _ in range(many):
        t, way = craft.ints(show.doc['events']['7000']['talkId'])[0], []
        while t and len(way) < 80:
            way.append(t)
            after = craft.follow(talks[str(t)], show.doc['options'])
            t = dice.choice(after)[0] if after else 0
        yield way


class Orders(Stage):
    def test_orders_are_understood_as_people_and_models_write_them(self):
        show = self.chapter((None, '甲文和丁师傅在教室里。', {'bg': 800, 'roles': [[0, 1002, 1, 2, 0], [900, 1002, 1, 1, 0], [903, 1002, 1, 3, 0]]}), (900, '你好。', {'roleName': '蒙面人'}), (901, '等我！'), (0, '好。'), (902, '走吧。'), (904, '来了。'))
        side, who = lambda n: [('side', n)], lambda n, *more: [('who', n), *more]
        table = {'[2] 甲文 走来 右': (900, 'come', side(2)), '[2] 乙小雨 走近 主角': (901, 'near', who(0)), '[2] 小雨 站到 丁师傅 左侧': (901, 'beside', who(903, ('side', 1))), '- **[2]** 主角：走到 -400': (0, 'to', [('x', -400)]), '【2】主角 走到 －４００'.replace('４００', '400'): (0, 'to', [('x', -400)]),
                 '[2] 主角走到中间': (0, 'to', side(3)), '2. 主角 面向 甲文': (0, 'face', who(900)), '第2句 主角 背对 甲文': (0, 'away', who(900)), '[2] 主角 看向 小雨': (0, 'face', who(901)), '[2] 蒙面人 向左走开'.replace('向左走开', '走开 左侧'): (900, 'go', side(1)), '[2] 主角 走开': (0, 'go', []),
                 '[2] 主角 表情 高兴（笑出来）': (0, 'look', '高兴'), '[2] 主角 表情改为“害羞”'.replace('表情改为', '表情 改为'): (0, 'look', '害羞'), '[2] 丁师傅 气泡：思考': (903, 'bubble', '思考'), '[2] 主角 取消 动作': (0, 'cancel', '动作'), '[2] 主角 取消 走来': (0, 'cancel', '登场'), '[2] 你 坐下': (0, 'sit', None),
                 '[2] 丁师傅 走到主角身边': (903, 'to', who(0)), '[2] 众人 站开': (eyes.ALL, 'spread', None), '[2] 画面 震动': (None, 'quake', None), '[2] 主角 转身 // 不想看甲文': (0, 'turn', []), '[7000002] 主角 点头': (0, 'nod', None)}
        for row, (who_, verb, what) in table.items():
            with self.subTest(row):
                given, lost = eyes.orders(row, show)
                self.assertEqual(([(o['n'], o['who'], o['verb'], o['what']) for o in given], lost), ([(2, who_, verb, what)], []))
        several = eyes.orders('[2] 甲文 走来 右，站到 主角 左侧 稍后\n[3][说明]\n[4] 主角、丁师傅 转身\n[2、5] 主角 点头', show)[0]
        self.assertEqual([(o['n'], o['who'], o['verb'], o['late']) for o in several], [(2, 900, 'come', False), (2, 900, 'beside', True), (4, 0, 'turn', False), (4, 903, 'turn', False), (2, 0, 'nod', False), (5, 0, 'nod', False)])
        self.assertEqual(eyes.orders('先说明一下思路。\n1. 距离就是关系，三人以上时站开。\n完成', show), ([], []), 'what is no order is no mistake either')
        self.assertEqual([why for _, why in eyes.orders('[99] 主角 点头\n[2] 主角 飞起来\n[2] 路人 点头\n[2] 画面 转身', show)[1]], ['没有第 99 句', '不在能用的指令之内', '没有写明是谁', '画面只能震动或闪白'])

    def test_whoever_comes_in_goes_straight_to_their_place(self):
        show = self.chapter((None, '教室里只有你。', {'bg': 800, 'roles': [[0, 1002, 1, 2, 0], [0, 3004, -200, 0]]}), (None, '甲文进来了。'), (900, '早。'), (0, '早。'))
        there, no = self.directed(show, '[2] 甲文 走来 右\n[2] 甲文 站到 主角 左侧 稍后')
        self.assertEqual((no, self.on(there, 2)['甲文'][:2]), ([], (300, '右')))
        moves = [a for a in there.rows[show.lines[1]]['roles'] if a[0] == 900]
        self.assertEqual([a[1] for a in moves], [1001, 3007, 3004], 'one way from the edge to the place, no running to and fro')
        self.assertEqual({a[4] if a[1] == 1001 else a[3] for a in moves if a[1] != 3007}, {0})
        self.assertNotIn(show.lines[2], there.rows, 'he is there, and does not come in once more with his first words')

    def test_others_make_room_and_nobody_is_left_outside(self):
        crowd = [[900, 1002, 1, 3, 0], [901, 1002, 1, 3, 0], [902, 1002, 1, 3, 0], [903, 1002, 1, 1, 0], [0, 1002, 1, 2, 0]]  # at 0, -300, 300, -800 and 800
        show = self.chapter((None, '大家围成一圈。', {'bg': 800, 'roles': crowd}), (None, '丁师傅走过来。'), (903, '怎么了？'), (0, '没事。'))
        there, no = self.directed(show, '[2] 丁师傅 走近 甲文')
        spots = {k: v[0] for k, v in self.on(there, 2).items()}
        self.assertEqual((no, abs(spots['丁师傅'] - spots['甲文']) <= eyes.REACH), ([], True))
        for text in ('[2] 丁师傅 走近 甲文', '[2] 主角 站到 丁师傅 左侧', '[2] 甲文 走到 1200', '[2] 戊 走来 左', '[2] 众人 站开', '[2] 甲文 后退'):
            with self.subTest(text):
                row = sorted(v[0] for v in self.on(self.directed(show, text)[0], 2).values())
                self.assertTrue(max(map(abs, row)) <= eyes.EDGE and min(b - a for a, b in zip(row, row[1:])) >= eyes.ROOM, row)

    def test_nobody_goes_through_the_others_or_with_something_left_to_say(self):
        show = self.chapter((None, '三个人站着。', {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [901, 1002, 1, 3, 0], [0, 1002, 1, 2, 0]]}), (900, '我先走了。'), (0, '再见。'), (None, '你们看着他的背影。'), (901, '他走得真快。'), (0, '嗯。'), *[(None, f'{n} 点了。') for n in range(1, 7)], (901, '回家吧。'))
        there, no = self.directed(show, '[4] 甲文 走开 右')
        self.assertEqual((no, [x for x in self.of(there, 4, 900) if x[0] == 2001]), ([], [(2001, 1)]), 'to the left, where nobody stands')
        self.assertIn('还要说话', self.directed(show, '[4] 乙小雨 退场')[1][0][1])
        there, no = self.directed(show, '[6] 乙小雨 退场')
        self.assertEqual(([w for w in (12, 13) if '乙小雨' in self.on(there, w)], no), ([13], []), 'after a while somebody may well come back, and is there when they speak')
        there, _ = self.directed(show, '[2] 甲文 走开')
        self.assertGreaterEqual(next(a for a in there.rows[show.lines[1]]['roles'] if a[1] == 2001)[3], 1, 'who says something first is seen saying it')

    def test_what_is_written_behind_an_order_goes_on_to_fit(self):
        show = self.chapter((None, '开场。', {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [900, 3007, 0], [0, 1002, 1, 2, 0]]}), (None, '他站着。'), (None, '你走到他跟前。', {'roles': [[0, 3004, -1200, 0]]}), (None, '你坐了下来。', {'roles': [[0, 3008, -100, 0]]}), (None, '你站了起来。', {'roles': [[0, 3008, 100, 0]]}), *[(None, '风停了。')] * 4, (0, '走吧。'))
        there, _ = self.directed(show, '[2] 甲文 走到 中\n[2] 主角 坐下')
        on = self.on(there, 3)
        self.assertEqual((on['主角'][0] - on['甲文'][0], on['主角'][2]), (400, 0), 'up to him, wherever he is, and nobody glides along sitting')
        self.assertEqual([self.on(there, n)['主角'][2] for n in (2, 4, 5)], [-100, -100, 0])
        there, _ = self.directed(show, '[2] 主角 走开 右\n[3] 主角 取消 动作')
        self.assertEqual((self.of(there, 4, 0), '主角' in self.on(there, 9), '主角' in self.on(there, 10)), ([], False, True), 'no movement brings somebody back who was sent off, their words do')

    def test_a_branch_leaves_the_rest_of_the_chapter_as_it_was(self):
        show = self.chapter((None, '你和甲文站着。', {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [900, 3007, 0], [0, 1002, 1, 2, 0]]}), (900, '去不去？'), (0, '去！', {'nextTalk': [7000004]}), (900, '太好了。', {'nextTalk': [7000007]}), (0, '不去。'), (900, '哦。'),
                            (None, '你走近他。', {'roles': [[0, 3004, -800, 0]]}), (900, '那明天见。'), (0, '明天见。'), options=[(2, [('去', 3), ('不去', 5)])])
        there, no = self.directed(show, '[3] 主角 走到 -100\n[3] 主角 背对 甲文\n[4] 主角 坐下\n[8] 主角 表情 高兴')
        self.assertIn('分支的最后一句', no[0][1])
        self.assertEqual(eyes.strays(show, there), [])
        rows = {**show.doc['talks'], **{str(k): v for k, v in there.rows.items()}}
        bgs, ends = studio_craft._backgrounds(show.doc), set()
        for way in ways(show):
            stage = craft.Stage(bgs)
            for t in way:
                did = stage.step(rows[str(t)])
            ends.add((len(way), did['after'][0][2:4], abs(did['after'][0][1]) <= eyes.EDGE and abs(did['after'][0][1] - did['after'][900][1]) >= eyes.ROOM))
        self.assertEqual({e[1:] for e in ends}, {((0, 1), True)}, 'standing, looking at him, with room between them, whatever was chosen')
        show = self.chapter((None, '你和甲文站着。', {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [900, 3007, 0], [0, 1002, 1, 2, 0]]}), (900, '去不去？'), (0, '去！', {'nextTalk': [7000005]}), (0, '不去。'), (900, '那明天见。'), (0, '明天见。'), options=[(2, [('去', 3), ('不去', 4)])])
        there, no = self.directed(show, '[4] 主角 背对 甲文')
        self.assertEqual((no, [len(self.of(there, n, 0)) for n in (3, 4, 5)]), ([], [0, 1, 0]), 'nothing that follows depends on it: he may stay turned away')

    def test_whatever_is_ordered_nobody_is_lost_and_not_a_word_is_touched(self):
        """Orders by lot, the wildest ones among them, held against an own play of the rows."""
        lines = [(900, '早。'), (None, '丁师傅走进来，把桌子搬走。', {'roles': [[903, 1001, 1, 2, 0]]}), (903, '都让开！！'), (901, '（小声）他生气了。', {'roles': [[901, 3004, 200, 0]]}), (0, '怎么办？'), (None, '你往后退。', {'roles': [[0, 3004, 100, 0]]}), (None, '丁师傅走了。', {'roles': [[903, 2001, 2, 0]]}), (900, '走了？')]
        show = self.chapter((None, '开场。', {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [901, 1002, 1, 3, 0], [0, 1002, 1, 2, 0]]}), *lines, (None, '傍晚，天台上。', {'bg': 801, 'roles': [[0, 1002, 1, 3, 0], [902, 1002, 1, 1, 0], [904, 1002, 1, 1, 0]]}), (902, '来了？'), (0, '来了。', {'nextTalk': [7000014]}), (904, '没来。'), *lines[:6],
                            options=[(5, [('让开', 6), ('不让', 7)]), (11, [('来', 12), ('没来', 13)])])
        dice, names, sides, before = random.Random(28), [show.name(w) for w in sorted(show.names)], ('左', '右', '中'), json.dumps(show.doc['talks'], sort_keys=True)
        faults, moves = Counter(), Counter()

        def order():
            who, other = dice.choice(names), dice.choice([*names, eyes.ALL])
            verb = dice.choice([f'走来 {dice.choice(sides)}', f'出现 {dice.choice(sides)}', '走开', f'走开 {dice.choice(sides[:2])}', '退场', f'走近 {other}', f'站到 {other} {dice.choice(sides[:2])}侧', f'走到 {dice.randrange(-1500, 1500, 50)}', f'走到 {dice.choice(sides)}', '后退', '转身', f'面向 {other}',
                                f'背对 {other}', '坐下', '蹲下', '摔倒', '起身', '点头', '跳动', '摇晃', '表情 惊讶', '气泡 思考', '取消 动作', '取消 登场', '取消 退场', '取消'])
            return f'[{dice.randrange(1, len(show.lines) + 1)}] {dice.choice([who] * 9 + [eyes.ALL])} {verb}' + dice.choice(['', '', ' 稍后'])
        tidy = eyes.tidied(show)
        for n in range(24):
            rounds, now = [], tidy
            for _ in range(2):
                rounds.append(eyes.orders('\n'.join(order() for _ in range(dice.randrange(1, 14))), now)[0])
                now = eyes.played(now, rounds[-1:])[0]
            there, done, _ = eyes.cleaned(tidy, rounds)
            moves['done'] += len(done)
            rows = {**show.doc['talks'], **{str(k): v for k, v in there.rows.items()}}
            for t, row in there.rows.items():
                was = show.doc['talks'][str(t)]
                faults['words'] += any(row.get(k) != was.get(k) for k in {*row, *was} - {*eyes.STAGED})
            for way in ways(show, 5, n):
                stage = craft.Stage(studio_craft._backgrounds(show.doc))
                for t in way:
                    did = stage.step(rows[str(t)])
                    spots = sorted(v[1] for v in did['after'].values())
                    faults['unseen'] += any(w >= 0 and (w not in did['on'] or w in did['ghost']) for w in rows[str(t)]['roleIds'])
                    faults['outside'] += any(abs(x) > eyes.EDGE for x in spots)
                    faults['on top'] += any(b - a < 115 for a, b in zip(spots, spots[1:]))
                    faults['floating'] += any(v[2] > 0 for v in did['after'].values())
        self.assertEqual(+faults, {})
        self.assertGreater(moves['done'], 90)
        self.assertEqual(json.dumps(show.doc['talks'], sort_keys=True), before, 'nothing of it has reached the mod')

    def test_a_line_without_an_order_only_changes_where_somebody_stands_elsewhere(self):
        scene = [(None, '你走近甲文。', {'roles': [[0, 3004, -500, 0], [900, 3005, 0]]}), (900, '早。', {'roles': [[900, 3001, 1, 0, 0]]}), (None, '你坐下。', {'roles': [[0, 3008, -100, 0]]}), (0, '嗯。')]
        show = self.chapter((None, '开场。', {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [0, 1002, 1, 2, 0]]}), *scene, (None, '第二天。', {'bg': 801, 'roles': [[900, 1002, 1, 3, 0], [0, 1002, 1, 2, 0]]}), *scene)
        self.assertEqual((eyes.carried(show, [])[0], eyes.tidied(show).rows), ({}, {}))
        there, _ = self.directed(show, '[1] 甲文 走近 主角\n[4] 主角 点头')
        self.assertEqual({show.n[t] for t in there.rows} & {5, 6, 7, 8, 9, 10}, set(), 'another scene is another scene')
        there, _ = self.directed(show, '[5] 甲文 点头\n[3] 主角 表情 高兴')
        self.assertEqual({show.n[t] for t in there.rows}, {3, 5})

    def test_who_stands_badly_in_the_draft_is_moved_before_anybody_looks(self):
        show = self.chapter((None, '开场。', {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [901, 1002, 1, 1, 0], [0, 1002, 1, 2, 0]]}), (None, '丙走到你跟前。', {'roles': [[902, 1001, 1, 2, 0], [902, 3004, 250, 0]]}), (902, '让一让。'), (0, '好。'))
        self.assertEqual({k: v[0] for k, v in self.on(show, 2).items()}, {'甲文': -800, '乙小雨': -1100, '主角': 800, '丙': 750}, 'as the game deals out its seats')
        spots = sorted(v[0] for v in self.on(eyes.tidied(show), 2).values())
        self.assertTrue(max(map(abs, spots)) <= eyes.EDGE and min(b - a for a, b in zip(spots, spots[1:])) >= eyes.ROOM, spots)

    def test_the_lines_of_the_other_protagonist_are_seen_as_well(self):
        show = self.chapter((None, '开场。', {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [0, 1002, 1, 2, 0]], 'nextTalk': [7000002, 7000003]}), (900, '兄弟！', {'nextTalk': [7000004]}), (900, '小姐！'), (0, '早。'))
        self.assertEqual((len(show.lines), '（主角为女生时，接在 [1] 之后。台上：甲文 -800' in eyes.told(show)), (4, True))


class SeveralWays(Stage):
    """Answers, checks and conditions: every line is seen, and an order is right whatever has led to it."""
    DOOR = {'bg': 800, 'roles': [[0, 1002, 1, 1, 0], [0, 3007, 0], [900, 1002, 1, 2, 0]]}  # 主角 left, 甲文 right, face to face
    THREE = {'bg': 800, 'roles': [[0, 1002, 1, 1, 0], [0, 3007, 0], [901, 1002, 1, 3, 0], [900, 1002, 1, 2, 0]]}

    def refused(self, show, text):
        """The reasons why nothing has come of an order: it must have changed no line."""
        there, refused = self.directed(show, text)
        self.assertEqual(there.rows, {})
        return ''.join(why for _, why in refused)

    def test_lines_behind_a_failed_check_and_the_other_side_of_a_condition_are_directed_too(self):
        show = self.chapter((None, '你们比赛投篮。', self.DOOR), (900, '你先来。'), (0, '进了！', {'nextTalk': [7000005]}), (None, '球弹了出来，你蹲下身抱住头。'), (900, '走吧。', {'check': [[4, 44, 1, 1]], 'nextTalk2': [7000007]}), (900, '你真行。', {'nextTalk': []}), (900, '下次再来。', {'nextTalk': []}), (0, '没有人走到这里。'), options=[(2, [('投篮', 3)])])
        options = self.read('OptionCfg')
        options['700001'].update(check=[[4, 44, 1, 1]], talkId2=[7000004])
        self.write('OptionCfg', options)
        self.write('EvtCfg', {'7000': {**self.read('EvtCfg')['7000'], 'talkId': [7000001, 7000001, 7000008]}})
        show = eyes.Show(self.author, self.project.id, self.author._load(self.project.id)[1], 7000)
        told, n = eyes.told(show), {t % 100: n for t, n in show.n.items()}
        self.assertEqual((sorted(n), show.missing), ([1, 2, 3, 4, 5, 6, 7], [7000008]), 'every line once')
        self.assertIn(f'（另一种选择之后：[2] 选“投篮（失败）”。台上：主角 -800 朝右｜甲文 800 朝左）\n[{n[4]}] ', told)
        self.assertIn(f'（条件不成立时，接在 [{n[5]}] 之后。台上：', told)
        self.assertRegex(told, '1 句在剧情中走不到.*7000008“没有人走到这里。”')
        self.assertEqual([a for a, _ in self.of(self.directed(show, '[7000004] 主角 蹲下')[0], n[4], 0)][:1], [3008])
        self.assertIn('剧情走不到', self.refused(show, '[7000008] 主角 蹲下'))

    def test_a_long_chapter_is_read_to_its_end(self):
        show = self.chapter((None, '你和甲文在教室里。', self.DOOR), *[(900, f'第{n}句。') for n in range(2, 421)])
        self.assertEqual((len(show.lines), len(show.ways)), (420, 1))

    def test_an_order_behind_a_meeting_holds_on_every_way_or_is_refused(self):
        rows = [(None, '你们在教室里。', self.THREE), (900, '去不去？'), (0, '不去！', {'nextTalk': [7000005]}), (0, '去吧。'), (901, '那我呢？'), (None, '你走到甲文身边。'), (900, '嗯。')]
        for name, move, order, done in (('she has only turned round', [901, 3005, 0], '主角 站到 甲文 右侧', True), ('she stands elsewhere', [901, 3004, -400, 0], '主角 站到 甲文 右侧', True), ('甲文 stands elsewhere', [900, 3004, -600, 0], '主角 走近 甲文', False),
                                        ('he sits', [0, 3008, -100, 0], '主角 走近 甲文', False), ('he sits, and the first way knows nothing of it', [0, 3008, -100, 0], '主角 起身', False), ('he has turned round', [0, 3005, 0], '主角 面向 甲文', False), ('he nods', [0, 3001, 1, 0, 0], '主角 走近 甲文', True)):
            for first in (False, True):
                if name.startswith('he sits, and') and first:
                    continue
                with self.subTest(name, first=first):
                    some = [*rows]
                    k = 2 if first else 3
                    some[k] = (*some[k][:2], {**(some[k][2] if len(some[k]) > 2 else {}), 'roles': [move]})
                    show = self.chapter(*some, options=[(2, [('不去', 3), ('去', 4)])])
                    line = show.n[7000006]
                    if not done:
                        self.assertIn('在其他选择之后也会播放', self.refused(show, f'[{line}] {order}'))
                        continue
                    there, refused = self.directed(show, f'[{line}] {order}')
                    self.assertEqual(refused, [])
                    for way in there.ways:
                        on = {f['who']: f['x'] for f in [f for f in way if f['line'] <= 7000006][-1]['people']}
                        self.assertTrue(0 < abs(on[0] - on[900]) <= 450 and ('右侧' not in order or on[0] > on[900]), on)

    def test_steps_do_not_add_up_where_the_story_comes_back(self):
        show = self.chapter((None, '你和甲文站在走廊里。', self.DOOR), (900, '想问什么？'), (0, '几点放学？'), (900, '五点。', {'nextTalk': [7000002]}), (0, '没有了。'), options=[(2, [('几点放学', 3), ('没有了', 5)])])
        for text in ('[2] 甲文 走到 中', '[2] 主角 坐下', f'[{show.n[7000004]}] 甲文 转身'):
            self.assertIn('多次回到', self.refused(show, text))
        there, refused = self.directed(show, f'[1] 主角 坐下\n[2] 甲文 点头\n[{show.n[7000005]}] 主角 起身')
        self.assertEqual((len(there.rows), refused), (3, []))

    def test_whoever_gets_up_in_an_answer_stays_up_and_so_do_the_others(self):
        show = self.chapter((None, '下课了。', self.DOOR), (900, '打球去？'), (0, '走！'), (None, '你站起来。', {'nextTalk': [7000006]}), (0, '不去，困。'), (None, '上课铃响了。'), (None, '你们俩冲了出去。'), options=[(2, [('去', 3), ('不去', 5)])])
        there, refused = self.directed(show, f'[1] 主角 坐下\n[{show.n[7000004]}] 主角 起身\n[{show.n[7000007]}] 主角 走开 左')
        heights = lambda way: {f['line'] % 10: p['y'] for f in way for p in f['people'] if p['who'] == 0}
        self.assertEqual(([heights(way)[line] for way, line in zip(there.ways, (4, 5))], refused), ([0, 0], []), 'he does not sink again, and after the other answer he stands as well when they meet')
        show = self.chapter((None, '下课了。', self.DOOR), (900, '打球去？'), (0, '走！'), (None, '你站起来。'), (900, '快点。'), (None, '你们俩冲了出去。'), options=[(2, [('去', 3), ('不去', 5)])])
        there, refused = self.directed(show, '[1] 主角 坐下\n[3] 主角 起身\n[6] 主角 走开 左')
        self.assertEqual(([*self.of(there, 3, 0), *self.of(there, 4, 0)], [why for _, why in refused]), ([], ['此人在其他选择之后仍坐着，分支结束时会重新坐下，起身写在 [5]']), 'the other answer has no line on which he could get up')

    def test_another_answer_is_told_and_judged_by_what_comes_before_it(self):
        rows = [(None, '你们站在教室里。', {'bg': 800, 'roles': [[0, 1002, 1, 1, 0], [0, 3007, 0], [903, 1002, 1, 3, 0], [900, 1002, 1, 2, 0]]}), (903, '要上课了。'), (900, '借我抄一下？'), (0, '拿去。'), (903, '你们两个，坐好！'), (None, '大家都走了。', {'roles': [[0, 2002, 0], [900, 2002, 0], [903, 2002, 0]], 'nextTalk': []}), (None, '他走到你身边，坐了下来。'), (900, '小气。')]
        show = self.chapter(*rows, options=[(3, [('借给他', 4), ('不借', 7)])])
        self.assertIn('（另一种选择之后：[3] 选“不借”。台上：主角 -800 朝右｜丁师傅 0 朝左｜甲文 800 朝左）\n[7] ', eyes.told(show))
        found = ''.join(text for n, text in eyes.doubts(show, ready=True) if n == 7)
        self.assertTrue('甲文' in found and '丁师傅' not in found, 'the one who has just asked, not the one who speaks last after the other answer')

    def test_the_author_reads_the_numbers_of_the_script_page(self):
        rows = [(None, '你和甲文在教室里。', self.DOOR), (900, '去吗？'), (0, '去。', {'nextTalk': [7000005]}), (0, '不去。'), (900, '走了。')]
        show = self.chapter(*rows, options=[(2, [('去', 3), ('不去', 4)])])
        look = eyes.Look(self.author, self.project.id, show.doc, 7000, sees=False)
        self.assertEqual((show.n[7000005], show.n[7000004]), (4, 5), 'the director reads the first way to its end')
        look.answered('[4] 甲文 点头\n[5] 主角 摇晃')
        self.assertEqual(look.changes(), ['第 4 句“不去。”：主角摇晃。', '第 5 句“走了。”：甲文点头。'])


class OneLine(Stage):
    """What several orders make of one line, and what is on a line besides the staging: letters, clothes, a telephone."""
    BOTH = {'bg': 800, 'roles': [[0, 1002, 1, 1, 0], [0, 3007, 0], [900, 1002, 1, 3, 0]]}  # 主角 left, 甲文 in the middle, face to face

    def row(self, show, n):
        return show.rows.get(show.lines[n - 1]) or show.doc['talks'][str(show.lines[n - 1])]

    def begins(self, show, n, who, code):
        return [eyes.Hand.begins(a) for a in self.row(show, n)['roles'] if a[0] == who and a[1] == code]

    def test_letters_clothes_and_silhouettes_are_never_lost(self):
        dressed = {'bg': 800, 'roles': [*self.BOTH['roles'], [900, 3006, 2], [900, 3012]]}
        show = self.chapter((None, '你和甲文站着。', dressed), (0, '早。'), (None, '你拆开信封。', {'roles': [[0, 3001, 1, 0, 0], [0, 5001, 7]]}), (None, '甲文换了衣服。', {'roles': [[900, 3006, 3], [900, 3014, 1]]}), (None, '风停了。'), (900, '好看吗？'))
        there = self.directed(show, '[1] 甲文 取消 登场\n[1] 甲文 走来 右')[0]
        self.assertEqual(sorted(a for a in self.row(there, 1)['roles'] if a[0] == 900 and a[1] in (3006, 3012)), [[900, 3006, 2], [900, 3012]], 'he comes in another way, dressed the same')
        there = self.directed(show, '[1] 甲文 取消 登场\n[3] 甲文 走来 右')[0]
        self.assertEqual((self.of(there, 1, 900), {(3006, 2), (3012, None)} <= {*self.of(there, 3, 900)}), ([], True), 'or on another line')
        there = self.directed(show, '[3] 主角 退场')[0]
        self.assertIn([0, 5001, 7], self.row(there, 3)['roles'])
        there = self.directed(self.chapter((None, '你们站着。', self.BOTH), (0, '早。'), (None, '你拆开信封。', {'roles': [[0, 5001, 7]]}), (None, '风停了。')), '[2] 众人 取消\n[1] 主角 取消 登场')[0]
        self.assertIn([0, 5001, 7], self.row(there, 3)['roles'])
        there, no = self.directed(show, '[2] 甲文 退场')
        self.assertEqual(([w for _, w in no], self.of(there, 4, 900)), (['甲文在 4 句之后还要说话，中间没有再登场'], [(3006, 3), (3014, 1)]))
        show = self.chapter((None, '你和甲文站着。', dressed), (0, '早。'), (None, '甲文换了衣服。', {'roles': [[900, 3006, 3], [900, 3014, 1]]}), *[(None, f'第{k}阵风。') for k in range(6)], (900, '好看吗？'), (0, '好看。'))
        there, no = self.directed(show, '[2] 甲文 退场')
        self.assertEqual((no, self.of(there, 3, 900)), ([], []), 'who is away does not come in to change')
        self.assertLessEqual({(3006, 3), (3014, 1), (3012, None)}, {*self.of(there, 10, 900)}, 'and has it all when he is back')
        show = self.chapter((None, '你站着。', {'bg': 800, 'roles': [[0, 1002, 1, 1, 0]]}), (0, '早。'), (None, '甲文来了。', {'roles': [[900, 1002, 1, 2, 0], [900, 3006, 2]]}), (900, '早。'))
        self.assertIn((3006, 2), self.of(self.directed(show, '[1] 甲文 出现 右')[0], 1, 900), 'whoever comes in earlier is not in other clothes until then')

    def test_whoever_answers_the_telephone_is_there(self):
        call = [(None, '电话响了。', {'highlights': [0], 'screenEffect': [4007, 801, 901]}), (901, '先别说话，听我说。'), (None, '你挂断电话，转身冲了出去。', {'screenEffect': [4008]}), (None, '门关上了。')]
        show = self.chapter((None, '你们站着。', self.BOTH), *[(None, f'第{k}阵风。') for k in range(8)], *call)
        for text in ('[2] 主角 走开 左', '[1] 主角 取消 登场'):
            with self.subTest(text):
                there, no = self.directed(show, text)
                stage = craft.Stage(studio_craft._backgrounds(show.doc))
                self.assertEqual((no, [e for n in range(1, 14) for e in [stage.step(self.row(there, n))['error']] if e], eyes.strays(show, there)), ([], [], []))
                self.assertEqual(self.on(there, 13)['主角'][:2], self.on(show, 13)['主角'][:2])
        beside = self.chapter((None, '你们站着。', self.BOTH), *[(None, f'第{k}阵风。') for k in range(8)], *call[:1], (901, '听我说。', {'roles': [[900, 3012]]}), (None, '你走到街上。', {'bg': 801, 'roles': [[0, 1002, 1, 1, 0], [900, 1002, 1, 2, 0]]}), (900, '走吧。'))
        there, no = self.directed(beside, '[2] 甲文 走开 右')
        self.assertEqual((no, self.of(there, 11, 900), self.row(there, 12)['roles']), ([], [], self.row(beside, 12)['roles']), 'a movement nobody sees brings nobody back, a new scene does')
        with mock.patch.object(eyes.Hand, 'answer', lambda hand: None):
            there, done, refused = eyes.cleaned(show, [eyes.orders('[2] 主角 走开 左', show)[0]])
            self.assertEqual((done, [why for _, why in refused]), ([], ['照此执行后，主角要接电话，那时不在台上']), 'where they cannot be brought back')
        show = self.chapter((None, '你们站着。', self.BOTH), (900, '去吗？'), (0, '去。', {'nextTalk': [7000005]}), (0, '不去。'), (None, '风停了。'), *call, options=[(2, [('去', 3), ('不去', 4)])])
        with mock.patch.object(eyes, 'SOON', 0):  # gone after one of the answers only
            there = self.directed(show, '[3] 主角 走开 左')[0]
        for way in ways(there):
            stage = craft.Stage(studio_craft._backgrounds(show.doc))
            self.assertFalse([e for t in way for e in [stage.step(there.rows.get(t) or show.doc['talks'][str(t)])['error']] if e], way)

    def test_who_takes_part_in_a_call_stays_as_it_was(self):
        for lights in ([], [0]):
            show = self.chapter((None, '你们站着。', self.BOTH), (None, '电话响了。', {'highlights': lights, 'screenEffect': [4007, 801, 901]}), (901, '快来！'), (0, '好。'), (None, '你挂断电话，冲了出去。', {'screenEffect': [4008]}), (None, '门关上了。'))
            for text in ('气泡 思考', '点头', '表情 惊讶'):
                there, no = self.directed(show, f'[2] 甲文 {text}\n[3] 甲文 {text}')
                self.assertEqual((there.rows, {why for _, why in no}), ({}, {'这一句正在通话，画面上只有通话的人'}))
            there, no = self.directed(show, '[2] 主角 点头')
            self.assertEqual((no, self.row(there, 2)['highlights'], self.of(there, 2, 0)), ([], lights, [(3001, 1)]))
            there, no = self.directed(show, '[4] 主角 走近 甲文\n[5] 主角 走开 左')
            self.assertEqual(([why for _, why in no], self.of(there, 5, 0)), (['通话时不能换位置'], [(3005, 0), (2001, 1)]), 'on the line on which it ends everybody can move')

    def test_people_leave_together(self):
        show = self.chapter((None, '你们站着。', self.BOTH), (0, '走吧。'), (None, '你和甲文走出教室。'), (None, '教室空了。'))
        sides = lambda there: sorted((a[0], a[2]) for a in self.row(there, 3)['roles'] if a[1] == 2001)
        for text in ('[3] 主角 走开 右\n[3] 甲文 走开 右', '[3] 甲文 走开 右\n[3] 主角 走开 右', '[3] 众人 走开 右'):
            there, no = self.directed(show, text)
            self.assertEqual((no, sides(there)), ([], [(0, 2), (900, 2)]), text)
        there, no = self.directed(show, '[3] 众人 退场')
        self.assertEqual((no, [self.of(there, 3, w)[0][0] for w in (0, 900)]), ([], [2002, 2002]))
        there, no = self.directed(show, '[3] 主角 走开 右')
        self.assertEqual(eyes._worded(eyes.orders('[3] 主角 走开 右', show)[0][0], there), '主角向左侧走开', '甲文 stays and is in the way: what is told is what is seen')
        show = self.chapter((None, '你们站着。', self.BOTH), (None, '你们要走了。'), (900, '等等。'), (None, '风停了。'))
        there, no = self.directed(show, '[2] 众人 走开 右')
        self.assertEqual((there.rows, len(no)), ({}, 1), 'all or none')

    def test_two_orders_for_one_person_on_one_line(self):
        show = self.chapter((None, '你们站着。', self.BOTH), (0, '早。'), (None, '甲文点点头，走了。'), (0, '嗯。'))
        there, no = self.directed(show, '[3] 甲文 点头\n[3] 甲文 走开 右')
        self.assertEqual((no, self.begins(there, 3, 900, 3001), self.begins(there, 3, 900, 2001)), ([], [0], [1.0]), 'nods, turns and goes')
        for text, code in (('[3] 主角 走近 甲文\n[3] 主角 后退 稍后', 3004), ('[3] 主角 蹲下\n[3] 主角 走到 右 稍后', 3004), ('[3] 主角 跳动\n[3] 主角 点头', 3001)):
            there, no = self.directed(show, text)
            self.assertEqual((len(no), [a for a, _ in self.of(there, 3, 0)].count(code)), (1, 1), (text, no))
        there, no = self.directed(show, '[3] 主角 走近 甲文\n[3] 甲文 走开 右\n[3] 甲文 退场')
        self.assertEqual(no, [('[3] 甲文 走开 右', '与此人这一句的其他动作或站位冲突，画面上看不到')])

    def test_later_waits_for_all_that_stands_on_the_line(self):
        show = self.chapter((None, '你们站着。', self.BOTH), (0, '早。'), (None, '丁师傅冲了进来。', {'roles': [[903, 1001, 1, 2, 0]]}), (903, '让开！'), (None, '风停了。'), (0, '嗯。'))
        self.assertEqual(self.begins(self.directed(show, '[3] 甲文 摇晃 稍后')[0], 3, 900, 3002), [.5], 'an entrance of the draft')
        for first in ('退场', '转身', '气泡 惊讶', '点头', '走开 右'):
            there = self.directed(show, f'[5] 丁师傅 {first}\n[5] 主角 摇晃 稍后')[0]
            self.assertGreaterEqual(self.begins(there, 5, 0, 3002)[0], .5, first)
            again = self.directed(self.directed(show, f'[5] 丁师傅 {first}')[0], '[5] 主角 摇晃 稍后')[0]
            self.assertGreaterEqual(self.begins(again, 5, 0, 3002)[0], .5, f'{first}, in the look before')

    def test_a_face_does_not_start_what_is_to_come_later(self):
        show = self.chapter((None, '甲文站着。', {'bg': 800, 'roles': [[900, 1002, 1, 3, 0]]}), (900, '人呢？'), (None, '丁师傅来了，你也来了。'), (0, '早。'), (903, '早。'), (None, '甲文退了一步。'))
        with mock.patch.object(eyes.Show, 'looks', lambda *_: {'惊讶': 8}):
            there, no = self.directed(show, '[3] 丁师傅 走来 左\n[3] 主角 走来 右 稍后\n[3] 主角 表情 惊讶')
            self.assertEqual((self.begins(there, 3, 0, 1001), [why for _, why in no]), ([.5], ['此人在这一句稍后才登场，表情写在下一句']))
            there, no = self.directed(show, '[6] 甲文 点头\n[6] 甲文 摇晃 稍后\n[6] 甲文 表情 惊讶')
            self.assertEqual((no, [a for a, _ in self.of(there, 6, 900)]), ([], [3000, 3001, 3002]))


class WhatMayChange(Stage):
    """What an order may change, whom it may name, and which line a number means: for an event the author has staged, in the editor and for a program outside."""
    PAIR = {'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [900, 3007, 0], [0, 1002, 1, 2, 0]]}

    def embrace(self):
        return self.chapter((None, '你和甲文在教室里。', self.PAIR), (900, '我要走了。'), (0, '别走。'), (None, '你走上前，紧紧抱住了他。', {'roles': [[0, 3004, -1500, 0]]}), *[((900, 0)[k % 2], f'这是第{k}句话。') for k in range(5, 13)])

    def rows(self):
        return {k: v['roles'] for k, v in self.read('TalkCfg').items()}

    def test_a_line_without_an_order_stays_as_the_author_has_staged_it(self):
        self.embrace()
        before = self.rows()
        self.ask('suggest_staging', event=7000, orders=['[10] 甲文 点头'])
        self.assertEqual({k for k, v in self.rows().items() if v != before[k]}, {'7000010'})
        self.ask('suggest_staging', event=7000, orders=['[7] 甲文 点头', '[8] 甲文 跳动'])  # whoever is lit stands in front: that is no new fault of two who were in one place before
        self.assertEqual({k for k, v in self.rows().items() if v != before[k]}, {'7000007', '7000008', '7000010'})
        look = eyes.Look(self.author, self.project.id, self.author._load(self.project.id)[1], 7000, sees=False, fresh=False)
        look.first()
        look.answered('完成')
        self.assertEqual(look.rows(), {})
        apart = eyes.Look(self.author, self.project.id, self.author._load(self.project.id)[1], 7000, sees=False)
        self.assertEqual({*apart.rows()}, {7000004}, 'a draft of the editor itself is put right first')

    def test_every_line_that_changes_all_the_same_is_named(self):
        walks = lambda far: {'roles': [[0, 3004, far, 0]]}
        self.chapter((None, '你和甲文在教室里。', self.PAIR), (900, '早。'), (None, '你走到甲文身边。', walks(-1200)), (0, '早。'), (None, '你走开了。', walks(1200)), (0, '走了。'), (None, '你又走回来。', walks(-1200)), (900, '嗯。'))
        before = self.rows()
        answer = self.ask('suggest_staging', event=7000, orders=['[2] 甲文 走到 中'])
        others = {int(k) - 7000000 for k, v in self.rows().items() if v != before[k]} - {2}
        self.assertTrue(others)
        self.assertIn('没有指令而随站位调整的还有：' + '、'.join(f'[{n}]' for n in sorted(others)) + '。', answer)
        self.assertTrue(all(f'\n[{n}] ' in answer for n in others))
        self.write('TalkCfg', {k: {**v, 'roles': before[k]} for k, v in self.read('TalkCfg').items()})
        look = eyes.Look(self.author, self.project.id, self.author._load(self.project.id)[1], 7000, sees=False, fresh=False)
        look.answered('[2] 甲文 走到 中')
        look.answered('完成')
        self.assertEqual({int(n) for n in re.findall(r'\d+', look.changes()[-1].partition(' 句')[0])}, others)

    def shared(self, first):
        """A second event that goes on to the lines of this one from here."""
        show = self.chapter((None, '你和甲文站在教室里。', self.PAIR), (900, '早。'), (None, '你走到甲文身边。'), (900, '走吧。'))
        events = self.read('EvtCfg')
        self.write('EvtCfg', {**events, '7001': {**events['7000'], 'id': 7001, 'title': '另一次', 'talkId': [first]}})
        return show

    def test_lines_of_two_events_are_refused_for_what_they_are(self):
        self.shared(7000003)
        show = eyes.Show(self.author, self.project.id, self.author._load(self.project.id)[1], 7000)
        self.assertEqual(show.foreign, {7000003, 7000004})
        found = [text for n, text in eyes.doubts(show, ready=True) if n == 3]
        self.assertTrue(found and not any('可用' in text for text in found), found)
        answer = self.ask('suggest_staging', event=7000, orders=['[3] 主角 走近 甲文', '[2] 甲文 点头'])
        self.assertIn('这一句同时属于另一个事件', answer)
        self.assertNotIn('刚刚有修改', answer)
        self.shared(7000001)
        helper = SimpleNamespace(server=SimpleNamespace(location_lock=threading.RLock()), link=lambda ident: {'id': 'x', 'models': []})
        session = SimpleNamespace(data={'link': 'x', 'model': None, 'project': self.project.id})
        with mock.patch.object(assistant_reader, 'Talk', side_effect=AssertionError('nobody is asked')), self.assertRaises(links.LinkError) as error:
            eyes.look(helper, session, self.author, self.project.id, 7000)
        self.assertIn('同时属于另一个事件', str(error.exception))

    def test_lines_of_the_original_can_be_directed_in_an_event_of_the_mod(self):
        doc = self.embrace().doc
        doc = {**doc, '_own': {**doc['_own'], 'talks': set()}, 'talkOwners': {}}
        self.assertEqual(eyes.Show(self.author, self.project.id, doc, 7000).foreign, set())

    def test_numbers_mean_the_lines_the_storyboard_has_shown(self):
        self.chapter((None, '你和甲文在教室里。', self.PAIR), *[((900, 0)[k % 2], f'这是第{k}句话。') for k in range(2, 9)])
        self.ask('play_event', event=7000, pictures=True)
        self.author.add_lines(self.project.id, lines=[{'speaker': '旁白', 'text': '后来写的一句。'}], after=7000002)
        self.author.edit_line(self.project.id, 7000005, text='改过的一句。')
        answer = self.ask('suggest_staging', event=7000, orders=['[6] 甲文 点头', '[5] 主角 点头'])
        self.assertEqual(([a[1] for a in self.talk(7000006)['roles']], self.talk(7000005)['roles']), ([3001], []))
        self.assertIn('已改为“改过的一句。”', answer)
        self.assertRegex(answer, r'接在最后编号：\[9\] 为 \d+。')
        self.ask('suggest_staging', event=7000, orders=['[5] 主角 点头'])
        self.assertEqual([a[1] for a in self.talk(7000005)['roles']], [3001], 'once more, and it is meant')
        self.author.delete_lines(self.project.id, [7000003])
        wrong, answer = self.call('suggest_staging', {'event': 7000, 'orders': ['[3] 主角 点头']})
        self.assertEqual((wrong, '不在剧情中' in str(answer)), (True, True), answer)

    def test_play_event_names_lines_by_their_dialogue_number(self):
        self.chapter((None, '你和甲文站着。', self.PAIR), (900, '去不去？'), (0, '去！'), (900, '好。', {'nextTalk': []}), (0, '不去。', {'roles': [[903, 1002, 1, 3, 0]]}), (900, '哦。'), (None, '丁师傅推门走进来。'), (903, '聊天呢。'), options=[(2, [('去', 3), ('不去', 5)])])
        found = self.ask('play_event', event=7000, choices=['不去'])['doubts']
        self.assertTrue(any('对话 7000007 的文字' in text for text in found), found)
        self.assertFalse(any(re.search(r'第 \d+ 句', text) for text in found), found)
        board = self.ask('play_event', event=7000, pictures=True)
        self.assertEqual(('格下为句号' in board, '格下为对话编号' in board), (True, False))

    def test_everybody_of_the_mod_can_be_brought_in(self):
        show = self.chapter((None, '你和甲文、乙小雨在教室里。', self.PAIR), (900, '早。'), (0, '早。'))
        there, no = self.directed(show, '[1] 乙小雨 出现 中\n[2] 丁师傅 点头')
        self.assertIn('乙小雨', self.on(there, 1))
        self.assertEqual([why for _, why in no], ['丁师傅此时不在台上'])

    def test_a_ready_order_is_one_that_would_be_carried_out(self):
        show = self.embrace()
        found = [(1, 2, '甲文走了。', '[2] 甲文 走开 左'), (1, 3, '主角点头。', '[3] 主角 点头')]
        with mock.patch.object(eyes, 'Doubts', lambda show: SimpleNamespace(found=found)):
            self.assertEqual(eyes.doubts(show, ready=True), [(2, '甲文走了。'), (3, '主角点头。可用：[3] 主角 点头')])

    def test_a_face_is_one_most_players_see(self):
        show = self.chapter((None, '你和甲文坐在操场边。', self.PAIR), (900, '没事吧？'), (0, '有点怕考不好。', {'roles': [[0, 3000, 12]]}), (900, '我也是。', {'nextTalk': [7000005, 7000006]}), (0, '凭什么！', {'nextTalk': [7000007]}), (0, '凭什么呀！'), (None, '风停了。'))
        self.assertEqual((show.casts(7000003), show.casts(7000006)), ([('小学', 0), ('小学', 1), ('', 0), ('', 1)], [('小学', 1), ('', 1)]))
        girl = next(s['n'] for s in show.steps if '呀' in s['text'])
        there, _ = self.directed(show, f'[3] 主角 表情 担心\n[{girl}] 主角 表情 生气')
        self.assertEqual((self.of(there, 3, 0), self.of(there, girl, 0)[0][0]), ([(3000, 12)], 3000), 'what means the same already stays')
        self.assertIn(self.of(there, girl, 0)[0][1], craft.same_face(0, '小学', 1))
        self.assertIn('害羞', show.looks(0, 7000006))


class Together(Stage):
    """Where one care stands in the way of another: whatever is refused, nobody ends up as nobody has ordered it."""
    BOTH = {'bg': 800, 'roles': [[0, 1002, 1, 1, 0], [0, 3007, 0], [900, 1002, 1, 2, 0]]}

    def test_down_and_up_again_on_one_line_leaves_nobody_crouching(self):
        show = self.chapter((None, '你们站着。', self.BOTH), (0, '早。'), (None, '你弯腰抱起箱子。'), (900, '重吗？'), (0, '重。'))
        for text, height in (('[3] 主角 蹲下\n[3] 主角 起身 稍后', 0), ('[3] 主角 取消 动作\n[3] 主角 摔倒\n[3] 主角 起身 稍后', 0), ('[3] 主角 坐下\n[3] 主角 走近 甲文 稍后', 0)):
            there, no = self.directed(show, text)
            self.assertEqual((self.on(there, 3)['主角'][2], [a for a, _ in self.of(there, 3, 0) if a in (3002, 3008)]), (height, []), text)
            self.assertTrue(any('后一个动作写在下一句' in why for _, why in no), 'and the director is told')
        self.assertGreater(self.on(there, 3)['主角'][0], 0, 'the way is made')
        sits = self.directed(show, '[2] 主角 坐下')[0]
        there, no = self.directed(sits, '[3] 主角 起身\n[3] 主角 坐下 稍后')
        self.assertEqual((self.on(there, 3)['主角'][2], len(no)), (-100, 2), 'the other way round he goes on sitting')
        drafted = self.chapter((None, '你们站着。', self.BOTH), (0, '早。', {'roles': [[0, 3008, -100, 0]]}), (900, '早。'))
        there, no = self.directed(drafted, '[2] 主角 起身')
        self.assertEqual((no, self.of(there, 2, 0)), ([], []), 'what the draft has there is taken off, and that is what was ordered')

    def test_whoever_cannot_come_in_another_way_comes_in_as_in_the_draft(self):
        rows = [(None, '你站在店里。', {'bg': 800, 'roles': [[0, 1002, 1, 2, 0]]}), (0, '去不去？'), (0, '去。', {'nextTalk': [7000005]}), (None, '甲文来了。', {'roles': [[900, 1002, 1, 1, 0]]}), (None, '你看见甲文。', {'roles': [[900, 1001, 1, 1, 0], [900, 3007, 0]]}), (900, '早。')]
        show = self.chapter(*rows, options=[(2, [('去', 3), ('不去', 4)])])
        n = show.n[7000005]
        there, no = self.directed(show, f'[{n}] 甲文 取消 登场\n[{n}] 甲文 出现 左')
        self.assertEqual((no, [a for a, _ in self.of(there, n, 900)]), ([], [1002, 3007]), 'on the other way he is there already, and stays as he was')
        with mock.patch.object(eyes.Hand, 'differs', lambda hand, o, now_=False: o['verb'] == 'show'):
            there, no = self.directed(show, f'[{n}] 甲文 取消 登场\n[{n}] 甲文 出现 左')
        self.assertEqual((there.rows, len(no)), ({}, 2), 'neither is done')

    def test_whoever_does_not_get_there_is_not_told_as_there(self):
        show = self.chapter((None, '你们站着。', self.BOTH), (0, '早。'), (900, '早。'))
        with mock.patch.object(eyes.Hand, 'settle', lambda hand, w, x, *more, **how: hand.put(w, -950) or True):  # as where there is no room for him
            there, no = self.directed(show, '[2] 主角 站到 甲文 右侧')
        self.assertEqual((there.rows, [why for _, why in no]), ({}, ['那里没有地方可站，或对方在这一句去了别处']))

    def test_an_event_without_words_is_no_shared_one(self):
        self.chapter((None, '', self.BOTH), (None, ''))
        helper = SimpleNamespace(server=SimpleNamespace(location_lock=threading.RLock()), link=lambda ident: {'id': 'x', 'models': []})
        with self.assertRaises(links.LinkError) as error:
            eyes.look(helper, SimpleNamespace(data={'link': 'x', 'model': None, 'project': self.project.id}), self.author, self.project.id, 7000)
        self.assertIn('没有文字', str(error.exception))

    def test_the_face_that_was_ordered_is_the_one_that_is_written(self):
        show = self.chapter((None, '你和甲文坐着。', self.BOTH), (0, '我走了。'))
        with mock.patch.object(eyes.Show, 'casts', lambda *_: [('', 0), ('', 1)]):
            self.assertEqual(show.looks(0)['难过'], 14, '3 is drawn alike there, and bears another name in the editor')


class Doubts(Stage):
    def test_every_doubt_brings_the_order_that_would_mend_it(self):
        show = self.chapter((None, '你和丁师傅在天台上。', {'bg': 801, 'roles': [[0, 1002, 1, 2, 0], [903, 1002, 1, 3, 0]]}), (903, '我去开会。'), (None, '丁师傅的脚步声还没走远，你松了口气。'), (0, '回去吧。'), (None, '教室里，你看见小雨坐在窗边。', {'bg': 800, 'roles': [[0, 1002, 1, 2, 0], [901, 1001, 1, 1, 0]]}), (901, '（小声）别出声。'),
                            (None, '你走到她身边，坐了下来。'), (901, '（走过来）给你。'), (0, '你别过来！！'), (None, '丁师傅拍了拍你。', {'roles': [[903, 1001, 1, 3, 0]]}), (903, '都在啊。'))
        found = {(n, text.partition('可用：')[2]) for n, text in eyes.doubts(show, ready=True)}
        for n, order in ((3, '[3] 丁师傅 走开 右'), (5, '[5] 乙小雨 出现 左'), (6, '[6] 乙小雨 走近 主角'), (7, '[7] 主角 走近 乙小雨'), (8, '[8] 乙小雨 走近 主角'), (9, ''), (5, '[5] 丁师傅 走来 右')):
            self.assertIn((n, order), found)
        self.assertTrue(all(isinstance(text, str) and '可用' not in text for _, text in eyes.doubts(show)), 'play_event says them without')
        given, lost = eyes.orders('\n'.join(text.partition('可用：')[2] for _, text in eyes.doubts(show, ready=True)), show)
        there, done, refused = eyes.cleaned(eyes.tidied(show), [given])
        self.assertEqual((lost, [o for o, why in refused if '还要说话' not in why and '不在台上' not in why]), ([], []), 'they can be written as they stand')
        self.assertLess(len(eyes.doubts(there)), len(eyes.doubts(show)))


class Conversation(Stage):
    def look(self, **more):
        self.chapter((None, '你和小雨站着。', {'bg': 800, 'roles': [[0, 1002, 1, 2, 0], [901, 1002, 1, 1, 0]]}), (901, '（小声）过来。'), (None, '你走到她身边。'), (0, '怎么了？！'), (901, '没事。'))
        return eyes.Look(self.author, self.project.id, self.author._load(self.project.id)[1], 7000, **more)

    def test_two_looks_and_what_is_said_in_them(self):
        look = self.look(wish='让两个人站近一点')
        ask = look.first()
        for part in ('让两个人站近一点', '优先于守则', '[3] 旁白：你走到她身边。', '乙小雨 -800', '可用：[3] 主角 走近 乙小雨', '附图是初稿的分镜', '《合照》'):
            self.assertIn(part, ask['text'])
        self.assertTrue(ask['pages'] and all(p[:3] == b'\xff\xd8\xff' and len(p) < 400_000 for p in ask['pages']))
        self.assertEqual((ask['text'].replace(ask['bare'][-60:], '')[:80], '附图' in ask['bare']), (ask['bare'][:80], False), 'whoever sees nothing is told of no pictures')
        again = look.answered('[3] 主角 走近 乙小雨\n[4] 主角 飞起来\n[4] 主角 表情 惊讶')
        for part in ('改好 2 处', '[4] 主角 飞起来：不在能用的指令之内', '主角 向左移动', '都合适时只写一行：完成'):
            self.assertIn(part, again['text'])
        self.assertIsNone(look.answered('[4] 主角 取消 表情'))
        self.assertEqual(look.changes(), ['第 3 句“你走到她身边。”：主角走近乙小雨。'])

    def test_an_answer_in_another_form_is_asked_for_once_more(self):
        look = self.look(sees=False)
        look.first()
        ask = look.answered('我认为第三句应该让主角走过去，第四句要惊讶。')
        self.assertIn('没有读到指令', ask['text'])
        self.assertIsNone(look.answered('[3] 主角 走近 乙小雨'))
        self.assertEqual(len(look.done), 1)
        for words in ('完成', '完成。', '都合适', '没有需要改的地方'):
            look = self.look(sees=False)
            look.first()
            self.assertIsNone(look.answered(words), words)
            self.assertEqual((look.show.rows, look.changes()), ({}, []))

    def test_what_authors_read_is_software_chinese(self):
        look = self.look(sees=False)
        look.first()
        look.answered('[1] 众人 站开\n[2] 乙小雨 走来 左\n[2] 乙小雨 气泡 思考\n[3] 主角 走到 -400\n[3] 主角 坐下\n[3] 主角 取消 表情\n[4] 主角 起身\n[4] 主角 表情 惊讶\n[4] 画面 震动\n[5] 乙小雨 背对 主角')
        look.answered('完成')
        for words in look.changes():
            self.assertRegex(words, '^第 (?:\\d+ 句“[^”]+”|\\d+(?:、\\d+)+ 句)：.+。$')
            self.assertNotRegex(re.sub('“[^”]*”', '', words), '[你您他她？！吗呢A-Za-z]')
        self.assertIn('第 3 句“你走到她身边。”：主角移动到横坐标 -400，主角坐下。', look.changes())

    def test_a_model_that_sees_nothing_is_asked_once_more_without_pictures(self):
        look = self.look()
        asked, closed = [], []

        class Talk:
            complaint = ''

            def __init__(self, helper, session, rules, name, where):
                asked.append([])

            def say(self, text, pages=()):
                asked[-1].append((text, len(pages)))
                if pages and refuses:
                    self.complaint = refuses
                    raise links.LinkError('当前模型不支持图片，请移除图片附件或更换模型。')
                return '[3] 主角 走近 乙小雨' if '初稿的演出' in text and '你交回的指令' not in text else '完成'

            def close(self):
                closed.append(1)
        written, spec = [], []
        link = {'id': 'own-1', 'kind': 'api', 'models': [{'id': 'm', 'images': True}, {'id': 'blind', 'images': False}]}
        helper = SimpleNamespace(server=SimpleNamespace(location_lock=threading.RLock()), link=lambda ident: link, carry_out=lambda session, given, run: (spec.append(given['name']), written.append(run())))
        session = SimpleNamespace(data={'link': 'own-1', 'model': 'm', 'project': self.project.id})
        go = lambda: eyes.look(helper, session, self.author, self.project.id, 7000)
        with mock.patch.object(assistant_reader, 'Talk', Talk):
            refuses = '接口返回错误 400：messages[1]: unknown variant `image_url`, expected `text`'
            self.assertTrue(eyes.sees(helper, session))
            found = go()
            self.assertEqual((found['saw'], len(found['done']), len(asked), [n for _, n in asked[0]][0] > 0, {n for _, n in asked[1]}, spec), (False, 1, 2, True, {0}, ['direct_event']))
            self.assertFalse(eyes.sees(helper, session), 'remembered until the editor is closed')
            self.assertEqual(self.talk(7000003)['roles'][0][:2], [0, 3004])
            asked.clear()
            self.assertEqual((go()['done'], {n for talk in asked for _, n in talk}), ([], {0}), 'nothing is left to do, and nothing is written')
            session.data['model'] = 'blind'
            self.assertFalse(eyes.sees(helper, session), 'known beforehand')
            session.data['model'], refuses = 'other', '额度已用完'
            asked.clear()
            with self.assertRaises(links.LinkError):
                go()
            self.assertEqual((len(asked), len(written)), (1, 1), 'another refusal is none about pictures')
        self.assertGreaterEqual(len(closed), 4)

    def test_what_the_author_changes_meanwhile_stays_and_the_rest_fits_to_it(self):
        look, answers = self.look(sees=False), []

        class Talk:
            def __init__(talk, *_):
                pass

            def say(talk, text, pages=()):
                if not answers:
                    self.author.edit_line(self.project.id, 7000004, text='怎么了，小雨？', actions=[['主角', '摇晃']])
                    self.author.edit_line(self.project.id, 7000002, actions=[['小雨', '移动', 400]])
                answers.append(text)
                return ['[2] 乙小雨 走到 中\n[3] 主角 走近 乙小雨\n[4] 主角 坐下', '完成'][len(answers) - 1]

            def close(talk):
                pass
        helper = SimpleNamespace(server=SimpleNamespace(location_lock=threading.RLock()), link=lambda ident: {'id': 'x', 'models': []}, carry_out=lambda session, given, run: run())
        session = SimpleNamespace(data={'link': 'x', 'model': None, 'project': self.project.id})
        with mock.patch.object(assistant_reader, 'Talk', Talk):
            found = eyes.look(helper, session, self.author, self.project.id, 7000)
        self.assertEqual((self.talk(7000004)['content'], [a[1] for a in self.talk(7000004)['roles']], [a[:3] for a in self.talk(7000002)['roles']]), ('怎么了，小雨？', [3002], [[901, 3004, 400]]))
        self.assertEqual((self.talk(7000003)['roles'][0][:3], len(found['done'])), ([0, 3004, -800], 1), 'up to where she stands now')


class TalkWithTheModel(Stage):
    """What the model says is read as it was meant, and what became of it is told as it is."""
    def setUp(self):
        super().setUp()
        self.show = self.chapter((None, '你和小雨站着。', {'bg': 800, 'roles': [[0, 1002, 1, 2, 0], [901, 1002, 1, 1, 0]]}), (901, '（小声）过来。'), (None, '你走到她身边。'), (0, '怎么了？！'), (901, '没事。'))
        self.asked = []

    def go(self, *answers, cut=(), refuses=lambda pages: '', **more):
        """The whole look with these answers. `cut`: which of them broke off, `refuses(pages)`: what the service says instead of an answer."""
        case, left = self, list(enumerate(answers))

        class Talk:
            complaint, cut_ = '', cut

            def __init__(self, *_):
                self.cut = False

            def say(self, text, pages=()):
                case.asked.append((text, len(pages)))
                self.complaint = refuses(pages)
                if self.complaint:
                    raise links.LinkError('模型服务返回错误。')
                n, answer = left.pop(0) if left else (-1, '完成')
                self.cut = n in self.cut_
                return answer

            def close(self):
                pass
        self.asked.clear()
        self.helper = SimpleNamespace(server=SimpleNamespace(location_lock=threading.RLock()), link=lambda ident: {'id': 'x', 'models': []}, carry_out=lambda session, given, run: run())
        self.session = SimpleNamespace(data={'link': 'x', 'model': None, 'project': self.project.id})
        with mock.patch.object(assistant_reader, 'Talk', Talk):
            return eyes.look(self.helper, self.session, self.author, self.project.id, 7000, **more)

    def test_lists_several_orders_in_a_row_and_thoughts(self):
        heard = lambda text: [(o['n'], o['who'], o['verb']) for o in eyes.orders(eyes._plain(text), self.show)[0]]
        three = [(2, 901, 'near'), (3, 0, 'sit'), (5, 901, 'nod')]
        for text in ('1. [2] 乙小雨 走近 主角\n2. [3] 主角 坐下\n10) [5] 乙小雨 点头', '[2] 乙小雨 走近 主角；[3] 主角 坐下；[5] 乙小雨 点头', '[2] 乙小雨 走近 主角 [3] 主角 坐下（他累了），[5] 乙小雨 点头', '1、【2】乙小雨 走近 主角。 2、【3】主角 坐下。 3、【5】乙小雨 点头',
                     '[2] 乙小雨 -> 走近 -> 主角\n[3] 主角 => 坐下\n[5] 乙小雨 点头', '<think>\n[1] 主角 退场？不行。\n</think>\n[2] 乙小雨 走近 主角\n[3] 主角 坐下\n[5] 乙小雨 点头', '[1] 主角 退场？不行。</think>[2] 乙小雨 走近 主角\n[3] 主角 坐下\n[5] 乙小雨 点头'):
            with self.subTest(text):
                self.assertEqual(heard(text), three)
        for text in ('[3] 主角 坐下（[2] 乙小雨 走近 之后）', '[3] 主角 坐下 —— 承接 [2] 乙小雨 走近', '[3] 主角 坐下，因为 [2] 乙小雨 走近'):
            self.assertEqual(heard(text), [(3, 0, 'sit')], text)
        self.assertEqual(([o['n'] for o in eyes.orders('[2、5] 主角 点头，坐下 稍后', self.show)[0]], heard('<think>[2] 主角 坐下')), ([2, 2, 5, 5], []))

    def test_an_order_that_broke_off_is_not_carried_out(self):
        self.go('[2] 主角 点头\n[3] 主角 走到 -4', cut=(0,))
        self.assertEqual((self.of(self.show, 2, 0), [a[1] for a in self.talk(7000002)['roles']], self.talk(7000003)['roles']), ([], [3001], []))

    def test_an_answer_nobody_can_read_is_none(self):
        for answers in (('', ''), ('抱歉，我无法处理图片内容。', '抱歉，我无法完成这个请求。'), ('| 2 | 主角 | 坐下 |',) * 2):
            with self.subTest(answers), self.assertRaises(links.LinkError) as error:
                self.go(*answers)
            self.assertIn('没有按要求的格式', str(error.exception))
        with self.assertRaises(links.LinkError) as error:
            self.go('', '', cut=(0, 1))
        self.assertIn('长度上限', str(error.exception))
        for answers in (('完成',), ('整体不错。', '都合适，完成。')):
            self.assertEqual(self.go(*answers)['unmet'], [])

    def test_orders_that_came_to_nothing_are_told(self):
        found = self.go('[2] 甲文 点头\n[2] 主角 出现 左\n[99] 主角 点头', '完成')
        answer = assistant_tools.directed(7000, found)
        self.assertEqual((found['done'], len(found['unmet']) >= 2, '没有需要改动' in answer['note'], '都没有执行' in answer['note']), ([], True, False, True))
        self.assertRegex(found['unmet'][0], '^第 \\d+ 句.*：.+。$')
        self.assertIn('没有需要改动的地方', assistant_tools.directed(7000, self.go('完成'))['note'])

    def test_one_error_in_passing_makes_nobody_blind(self):
        once, trouble = iter(['接口返回错误 500：The server had an error while processing your request.']), lambda pages: '接口返回错误 500：overloaded' if pages else ''
        found = self.go('[3] 主角 走近 乙小雨', refuses=lambda pages: next(once, '') if pages else '')
        self.assertEqual((found['saw'], found['blind'], [n > 0 for _, n in self.asked], len(found['done'])), (True, False, [True, True, True], 1))
        found = self.go('完成', refuses=trouble)
        self.assertEqual((found['saw'], eyes.sees(self.helper, self.session), [n > 0 for _, n in self.asked], '附图' in self.asked[-1][0]), (False, True, [True, True, False], False))
        self.assertIn('图片没有发送成功', assistant_tools.directed(7000, found)['note'])
        found = self.go('完成', refuses=lambda pages: '这个工具 不支持图片。' if pages else '')
        self.assertEqual((found['saw'], eyes.sees(self.helper, self.session), len(self.asked)), (False, False, 2))
        self.assertIn('当前模型不能查看图片', assistant_tools.directed(7000, found)['note'])

    def test_what_authors_said_reaches_the_director_as_it_was_meant(self):
        rules = ['旁白里不要写表情和动作，只写环境。', '生成的画面统一用日系动画风格。', '不要写转身离开这种老套的结尾。', '不要出现手机震动这种情节。', '称呼要一致。', '演出安静一点，少用摇晃。']
        helper = SimpleNamespace(memory=SimpleNamespace(state=lambda pid: {'on': True, 'rows': [{'kind': 'rule', 'on': True, 'scope': 'all', 'text': x} for x in rules]}))
        said = assistant_tools.on_stage(helper, 'x', '罗晓低头看短信的那一句，转身背对主角。结尾收到一条短信。手机震动，罗晓发来短信。两人整场隔着半个舞台。', '每章六十句。多写罗晓的表情变化。整场少走动。')
        self.assertEqual(said, {'wish': '罗晓低头看短信的那一句，转身背对主角。\n两人整场隔着半个舞台。\n整场少走动。', 'rules': '多写罗晓的表情变化。\n演出安静一点，少用摇晃。'})
        self.go('完成', **said)
        first = self.asked[0][0]
        self.assertLess(first.index('优先于守则'), first.index('作者平时提过的要求'))
        self.assertLess(first.index('作者平时提过的要求'), first.index('演出安静一点'))


if __name__ == '__main__':
    unittest.main()
