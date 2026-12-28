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
        self.assertEqual((len(show.lines), '（主角为女生时：）' in eyes.told(show)), (4, True))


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
            self.assertRegex(words, '^第 \\d+ 句“[^”]+”(?:等 \\d+ 句)?：.+。$')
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


if __name__ == '__main__':
    unittest.main()
