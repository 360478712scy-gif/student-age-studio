"""The stage as pictures for an AI: everybody where the game puts them, movements with the game's times, what can be measured, sheets that stay small.
All people here are blocks of one colour, so that a point of a picture tells who stands there."""
import io
import json
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

from test_studio_tools import GAME, HERE, Tools
import portraits
import stage_picture as sp
from storage_paths import game_cache

NODE = shutil.which('node')
RED, GREEN, BLUE, GOLD = (230, 30, 30), (20, 180, 60), (30, 60, 230), (230, 190, 20)
PEOPLE = {900: ('甲', RED), 901: ('乙', GREEN), 902: ('丙', BLUE), 903: ('丁', GOLD)}
DAY, NIGHT = (150, 210, 240), (60, 40, 90)


class Pictures(Tools):
    def setUp(self):
        super().setUp()
        folder = self.project.path / 'Textures'
        folder.mkdir(exist_ok=True)
        where = lambda name: f'Mods\\{self.project.package}\\Textures\\{name}'
        for number, (_, colour) in PEOPLE.items():  # 300 wide and 1000 high in the middle of a wider picture, white where the left hand is
            im = Image.new('RGBA', (500, 1100))
            draw = ImageDraw.Draw(im)
            draw.rectangle((100, 100, 399, 1099), fill=(*colour, 255))
            draw.rectangle((100, 500, 159, 559), fill=(255, 255, 255, 255))
            im.save(folder / f'{number}.png')
        for name, colour in (('day', DAY), ('night', NIGHT)):
            Image.new('RGB', (1600, 900), colour).save(folder / f'{name}.png')
        self.write('PersonCfg', {n: {'id': n, 'name': name, 'nicknames': ['', ''], 'gender': 1, 'init': [2], 'url': [where(f'{n}.png')], 'url2': [where(f'{n}.png')], 'urlParm': [0, 450, 1], 'urlParm2': [0, 450, 1], 'l2d': [], 'l2d2': [],
                                     'l2dParm': [], 'l2dParm2': [], 'bubbleParm': [980], 'bubbleParm2': [980]} for n, (name, _) in PEOPLE.items()})
        self.write('BgCfg', {n: {'id': n, 'name': name, 'url': where(f'{file}.png'), 'cloth': [0], 'gaozhongUrl': 0} for n, name, file in ((800, '白天的教室', 'day'), (801, '晚上的房间', 'night'))})
        self.write('CGCfg', {500: {'id': 500, 'name': '合照', 'urls': [where('night.png')]}})

    def staged(self, *rows, **more):
        """An event of these lines, each {'roleIds', 'roles', …} as the game keeps it: its frames. All are staged by the numbers alone."""
        talks = {7000001 + n: {'id': 7000001 + n, 'content': f'第 {n + 1} 句。', 'roleIds': [-1], 'roles': [], 'bg': 0, 'nextTalk': [7000002 + n] if n < len(rows) - 1 else [], 'option': [], 'effect': [], 'check': [], **r} for n, r in enumerate(rows)}
        self.write('EvtCfg', {7000: {'id': 7000, 'title': '合照', 'type': 2, 'npc': 900, 'mapId': 0, 'talkId': [7000001], 'rate': 1, 'maxcount': 1, 'effect': [], 'condition': [], 'options': []}})
        self.write('TalkCfg', talks)
        return self.again(**more)

    def again(self, **more):
        author = self.handler.studio
        return sp.frames(author, self.project.id, author._load(self.project.id)[1], 7000, **more)

    @staticmethod
    def at(im, x, y):
        """The colour at a place of the stage, however large the picture is."""
        return im.convert('RGB').getpixel((min(im.width - 1, round((x + 1280) * im.width / 2560)), min(im.height - 1, round((1440 - y) * im.height / 1440))))

    def shows(self, im, x, y, colour, light=1):
        got = self.at(im, x, y)
        self.assertTrue(all(abs(a - b * light) < 14 for a, b in zip(got, colour)), f'{got} instead of {colour} at {x}, {y}')

    # ── at rest ──
    def test_everybody_stands_where_the_game_puts_them(self):
        frames = self.staged({'bg': 800, 'roleIds': [900], 'roles': [[900, 1002, 1, 1, 0], [900, 3007, 0], [901, 1002, 1, 2, 0], [902, 1002, 1, 1, 0], [902, 3004, 100, 0]]})
        first = frames[0]
        self.assertEqual({p['name']: (p['x'], p['y'], p['looks'], p['lit']) for p in first['people']}, {'甲': (-800, 0, '右', True), '乙': (800, 0, '左', False), '丙': (-1000, 0, '左', True)}, 'who moves is lit as well as who speaks')
        self.assertEqual((first['speaker'], first['text'], first['place'], first['line']), ('甲', '第 1 句。', '白天的教室', 7000001))
        im, _ = sp._paint(sp._Brush(frames.cast), first, (1280, 720))
        self.shows(im, 0, 700, DAY)
        self.shows(im, -760, 300, RED)
        self.shows(im, 800, 300, GREEN, sp.SHADE)
        self.shows(im, 800, 990, DAY)       # PersonCfg puts the middle of the picture 500 high: hair at 950, not at 1050
        self.shows(im, 800, 930, GREEN, sp.SHADE)
        self.shows(im, 680, 520, (255, 255, 255), sp.SHADE)
        self.shows(im, -680, 520, (255, 255, 255))  # who looks to the right is the mirror image
        self.shows(im, -1080, 300, BLUE)

    def test_a_frame_for_every_line_on_which_something_is_seen_and_for_no_other(self):
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [901, 1002, 1, 2, 0]]}, {'roleIds': [900]}, {'roleIds': [901], 'roles': [[901, 3009, 93, 0]]}, {'roleIds': [901]}, {'roleIds': [900], 'roles': [[900, 3004, 300, 0]]},
                             {'screenEffect': [4011, 1]}, {'screenEffect': [4012, 1]}, {'screenEffect': [4015, 500]}, {'screenEffect': [4017]}, {'bg': 801, 'roles': [[900, 1002, 1, 3, 0]]}, {'roles': [[900, 2002, 0]]})
        self.assertEqual([f['n'] for f in frames], [1, 3, 5, 6, 7, 8, 9, 10, 11])
        self.assertEqual([len(f['people']) for f in frames], [2, 2, 2, 2, 2, 2, 2, 1, 0], 'who has gone is not there when the line is over')
        self.assertEqual([c['how'] for f in frames for c in f['changes']][3:], ['气泡 尴尬', '向右移动 300', '闭眼', '闪白', '插画：合照', '收起插画', '晚上的房间', '渐显', '渐隐'])
        over = lambda f: {p['name']: p['bubble'] for p in f['people']}
        self.assertEqual((over(frames[1]), over(frames[2]), [g['name'] for g in frames[-1]['gone']]), ({'甲': None, '乙': 93}, {'甲': None, '乙': None}, ['甲']))
        brush = sp._Brush(frames.cast)
        look = lambda n: sp._paint(brush, frames[n], (640, 360))[0]
        self.shows(look(3), -800, 300, (0, 0, 0))
        self.shows(look(4), -500, 300, RED, sp.SHADE)
        self.shows(look(5), -500, 300, NIGHT)

    def test_the_way_the_protagonist_and_the_school_stage_that_are_asked_for(self):
        self.write('OptionCfg', {n: {'id': n, 'content': words, 'talkId': [to], 'talkId2': [], 'effect': [], 'precondition': [], 'check': []} for n, words, to in ((70001, '留下', 7000002), (70002, '离开', 7000003))})
        self.staged({'bg': 800, 'option': [70001, 70002], 'nextTalk': []}, {'roles': [[900, 1002, 1, 1, 0]], 'nextTalk': []}, {'roles': [[901, 1002, 1, 1, 0]]})
        first, other = self.again(), self.again(picks=['离开'], gender='女', grade=0)
        self.assertEqual([[f['line'] - 7000000 for f in way] for way in (first, other)], [[1, 2], [1, 3]])
        self.assertEqual((first[0]['choose'], other[0]['choose'], first.cast.girl, other.cast.girl, other.cast.grade), ('留下', '离开', False, True, 0))

    def test_a_call_shows_the_other_room_beside_this_one(self):
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [902, 1002, 1, 3, 0]]}, {'roleIds': [901], 'highlights': [900], 'screenEffect': [4007, 801, 901]}, {'roleIds': [902]}, {'screenEffect': [4008]})
        im, spots = sp._paint(sp._Brush(frames.cast), frames[1], (1280, 720))
        self.assertEqual((frames[1]['call']['side'], sorted(spots)), ('右', [900, 901]), 'whoever is not on the telephone is out of sight')
        self.shows(im, -200, 1200, DAY)
        self.shows(im, 200, 1200, NIGHT)
        self.shows(im, 800, 300, GREEN)
        self.assertEqual({p['name'] for p in frames[-1]['people']}, {'甲', '丙'})
        self.assertEqual([(f['kind'], f['who'], f['line']) for f in sp.measure(frames)], [('看不到说话人', 902, 7000003)])
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0]]}, {'roleIds': [901], 'highlights': [900], 'screenEffect': [4007, 801, 901]}, {'roleIds': [901], 'screenEffect': [4008]}, {})
        found = sp.measure(frames)
        self.assertEqual([f['problem'] for f in found], ['“乙”说话时电话已经挂断，画面上没有此人。'])
        for given in re.findall(r'edit_line (\{.*?\})', found[0]['fix']):
            self.ask('edit_line', **json.loads(given))
        self.assertEqual(sp.measure(self.again()), [], 'the last words are said before the line goes dead')

    def test_nobody_else_does_anything_while_two_talk_on_the_telephone(self):
        rings = {'roleIds': [901], 'highlights': [900], 'screenEffect': [4007, 801, 901]}
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [902, 1002, 1, 3, 0]]}, {**rings, 'roles': [[902, 2002, 0]]}, {'roles': [[902, 3004, 500, 0], [903, 1002, 1, 2, 0], [900, 3001, 1, 0, 0]]}, {'screenEffect': [4008]})
        where = lambda f: {p['name']: p['x'] for p in f['people']}
        self.assertEqual([where(f) for f in frames], [{'甲': -800, '丙': 0}, {'甲': -800, '乙': 800}, {'甲': -800, '乙': 800}, {'甲': -800, '丙': 0, '丁': 0}], 'whoever is written in meanwhile stands in the middle afterwards')
        frames = self.staged({'bg': 800, 'roles': [[902, 1002, 1, 1, 0]]}, rings, {'bg': -2, 'roles': [[901, 1002, 1, 1, 0]]})
        self.assertEqual([where(f) for f in frames[1:]], [{'乙': 800}, {'乙': -1100}], 'when nobody is there to answer the window goes on all the same')
        self.assertEqual([f['call']['side'] for f in frames[1:]], ['右', '右'], 'the other room stays on its side')

    def test_nobody_is_drawn_who_does_not_exist(self):
        frames = self.staged({'bg': 800, 'roleIds': [900, -1, 4711], 'roles': [[900, 1002, 1, 1, 0], [4711, 1002, 1, 1, 0], [-1, 3004, 200, 0]]}, {'roleIds': [4711]}, {'roleIds': [4711]})
        self.assertEqual(([[p['who'] for p in f['people']] for f in frames], sp.measure(frames)), ([[900]], []))
        self.write('PersonCfg', {**self.read('PersonCfg'), 904: {'id': 904, 'name': '戊', 'nicknames': ['', ''], 'gender': 1, 'init': [2], **{k: [] for k in ('url', 'url2', 'urlParm', 'urlParm2', 'l2d', 'l2d2', 'l2dParm', 'l2dParm2', 'bubbleParm', 'bubbleParm2')}}})
        made = sp.sheets(self.staged({'bg': 800, 'roles': [[904, 1002, 1, 1, 0]]}))
        self.assertIn('没有设置立绘', made['note'])
        self.assertNotIn('还没有读取', made['note'])

    def test_a_picture_is_as_large_as_in_the_game_and_not_as_the_editor_has_exported_it(self):
        home = game_cache(Path(self.store.game))
        (home / 'portrait-dimensions-v5.json').write_text(json.dumps({'a.bundle': {'sizes': {'role_full/role_student_f_1': [600, 2000]}}}), encoding='utf-8')
        people, file = self.read('PersonCfg'), self.project.path / 'Textures/small.png'
        Image.new('RGBA', (300, 1000), (*GOLD, 255)).save(file)
        self.write('PersonCfg', {**people, 904: {**people['900'], 'id': 904, 'name': '戊', 'url': [], 'url2': ['role_student_F_1'], 'urlParm2': [20, 110, .5]}})
        frames = self.staged({'bg': 800, 'roles': [[904, 1002, 1, 1, 0]]}, grade=1)
        with mock.patch.object(sp.Cast, 'file', lambda cast, path: file if path == 'role_student_F_1' else None):
            self.assertEqual([round(v) for v in frames[0]['people'][0]['picture'].load().box], [-130, -340, 170, 660], 'whatever the capital letters: the files of the game are named without them')

    def test_the_school_stage_is_that_of_the_first_time_an_event_can_come(self):
        row = lambda n, *conditions: {'id': n, 'title': str(n), 'type': 2, 'npc': 0, 'mapId': 0, 'talkId': [], 'rate': 1, 'maxcount': 1, 'effect': [], 'condition': list(conditions), 'options': []}
        chain = {n: row(n, [3, 1, n + 1]) for n in range(7000, 7014)}
        grade = lambda rows, **more: (self.write('EvtCfg', rows), author := self.handler.studio, doc := author._load(self.project.id)[1])[0] or sp._grade(author, {**doc, **more}, 7000)
        self.assertEqual(grade({**chain, 7014: row(7014)}), 0)
        self.assertEqual(grade({**chain, 7014: row(7014, [1, 12, 1, 8])}), 1, 'however many chapters lie between')
        self.assertEqual(grade({**chain, 7013: row(7013, [3, 1, 7014, 7015]), 7014: row(7014, [1, 12, 1, 8]), 7015: row(7015)}), 0, 'the earlier of two that will do')
        self.assertEqual(grade({**chain, 7014: row(7014, [1, 12, 1, 8], [3, 1, 7000])}, eventGrades={'7000': 0}), 0, 'what the author has chosen')

    def test_whoever_is_met_in_middle_school_is_shown_there_unless_the_story_is_set_before(self):
        row = lambda n, npc, *conditions: {'id': n, 'title': str(n), 'type': 2, 'npc': npc, 'mapId': 0, 'talkId': [], 'rate': 1, 'maxcount': 1, 'effect': [], 'condition': list(conditions), 'options': []}
        self.write('EvtCfg', {n: row(n, *more) for n, more in enumerate(((103,), (204, [1, 99, 1]), (101,), (103, [2, 0, 5]), (204, [1, 12, -1, 6]), (103, [2, 4, 1]), (0, [3, 1, 7003]), (0, [3, 1, 7000])), 7000)})
        author = self.handler.studio
        self.assertEqual([sp._grade(author, author._load(self.project.id)[1], n) for n in range(7000, 7008)], [1, 1, 0, 0, 0, 1, 0, 1], 'first-round.cjs has the same for the window')

    def test_the_window_is_told_when_the_events_of_the_original_begin(self):
        self.assertEqual(self.store.native_rounds(), {'1001': 27, '1002': 27}, 'an event that waits for another cannot come before it')
        row = lambda n, *conditions: {'id': n, 'title': str(n), 'type': 2, 'npc': 0, 'mapId': 0, 'talkId': [], 'rate': 1, 'maxcount': 1, 'effect': [], 'condition': list(conditions), 'options': []}
        self.write('EvtCfg', {n: row(n, c) for n, c in ((7000, [3, 1, 1002]), (7001, [3, 2, 100101]), (7002, [3, 3, 1002001]), (7003, [3, -1, 1002]))})
        author = self.handler.studio
        self.assertEqual([sp._grade(author, author._load(self.project.id)[1], n) for n in range(7000, 7004)], [1, 1, 1, 0], 'the same as the window finds out')

    def test_clothes_change_with_the_room_and_last_as_long_as_in_the_game(self):
        folder = f'Mods\\{self.project.package}\\Textures\\'
        still = lambda n, picture: {'id': n, 'name': str(n), 'nicknames': ['', ''], 'gender': 2, 'init': [2], 'url': [folder + picture], 'url2': [folder + picture], 'urlParm': [0, 450, 1], 'urlParm2': [0, 450, 1], 'l2d': [], 'l2d2': []}
        self.write('PersonCfg', {1: still(1, '900.png'), 5: still(5, '901.png'), 902: still(902, '902.png'), 903: {**still(903, '903.png'), 'l2d2': ['m']}})
        self.write('BgCfg', {n: {'id': n, 'name': str(n), 'url': folder + 'day.png', 'cloth': cloth, 'gaozhongUrl': 0} for n, cloth in ((800, [1, 2, 3]), (801, [0, 4]))})
        come, gone = lambda *who: [[w, 1002, 1, 1 + n % 3, 0] for n, w in enumerate(who)], [[w, 2002, 0] for w in (1, 5, 902, 903)]
        with mock.patch.object(portraits, 'expression_status', lambda *a, **k: {'available': [], 'active': False}):
            frames = self.staged({'bg': 800, 'roles': come(1, 5, 902, 903)}, {'roles': [[902, 3006, 7], [903, 3006, 7], [1, 3006, 7]]}, {'bg': 801, 'roles': come(1, 5, 902, 903)}, {'roles': gone},
                                 {'roles': come(902) + [[902, 3006, 8]]}, {'roles': gone}, {'bg': 800, 'roles': come(902)}, grade=1)
        self.assertEqual([{p['who']: p['outfit'] for p in f['people']} for f in frames if f['people']],
                         [{1: 2, 5: 3, 902: 1, 903: 1}, {1: 7, 5: 3, 902: 7, 903: 7}, {1: 4, 5: 0, 902: 1, 903: 7}, {902: 8}, {902: 8}],
                         'father and mother dress for the room; a still picture keeps what it came in with, and forgets what it was given on the stage; a figure that moves keeps both')

    def test_a_still_picture_in_other_clothes_is_another_picture(self):
        folder = self.project.path / 'Textures'
        person = {'id': 1, 'name': '妈妈', 'nicknames': ['', ''], 'gender': 2, 'init': [2], 'url': ['mum'], 'url2': ['mum2'], 'urlParm': [0, 450, 1], 'urlParm2': [0, 450, 1], 'l2d': [], 'l2d2': []}
        self.write('PersonCfg', {1: person, 900: {**person, 'id': 900}})
        self.write('ClothTypeCfg', {1101: {'id': 1101, 'name': 'Apron', 'roles': [1]}})
        rows = {'bg': 800, 'roles': [[1, 1002, 1, 1, 0], [1, 3006, 1101], [900, 1002, 1, 2, 0], [900, 3006, 1101]]},
        with mock.patch.object(sp, '_sizes', lambda game: {'mum2': [500, 1100], 'mum2_apron': [500, 1100]}):
            for there, seen in (({'mum2': '900.png', 'mum2_Apron': '901.png'}, GREEN), ({'mum2': '900.png'}, RED)):
                with mock.patch.object(sp.Cast, 'file', lambda cast, path: folder / there[path] if path in there else self.store.asset(cast.pid, path) if str(path).startswith('Mods') else None):
                    frames = self.staged(*rows, grade=1)
                    im, _ = sp._paint(sp._Brush(frames.cast), frames[0], (1280, 720))
                    self.shows(im, -800, 300, seen, sp.SHADE)  # without that picture the usual one
                    self.shows(im, 800, 300, RED, sp.SHADE)    # these clothes are not made for him

    def test_what_a_line_holds_up_and_how_the_background_is_blurred(self):
        half = Image.new('RGB', (1600, 900), DAY)
        half.paste(NIGHT, (800, 0, 1600, 900))
        half.save(self.project.path / 'Textures/day.png')
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0]]}, {'screenEffect': [4002]}, {'screenEffect': [4018, 801]}, {'screenEffect': [4014, 1, 1]})
        look = lambda n: sp._paint(sp._Brush(frames.cast), frames[n], (1280, 720))[0]
        self.shows(look(1), -16, 700, DAY)  # 2.9 points of the picture itself, hardly to be seen
        self.shows(look(1), 16, 700, NIGHT)
        self.assertNotEqual(self.at(look(1), -2, 700), self.at(look(0), -2, 700))
        self.shows(look(2), -300, 800, NIGHT)
        self.shows(look(2), -300, 1160, DAY)  # not drawn out: the box is higher than the picture
        self.shows(look(3), -800, 300, (150, 112, 74))  # a desk covers everybody

    def test_a_moving_figure_is_taken_from_the_cache_and_waited_for_a_little(self):
        home = game_cache(Path(self.store.game)) / 'portrait-cache'
        home.mkdir(parents=True)
        Path(self.store.game).mkdir(exist_ok=True)
        Image.new('RGBA', (300, 1000), (*GOLD, 255)).save(home / '101-1-0-0.png')
        self.write('PersonCfg', {101: {**GAME['PersonCfg']['101'], 'l2d': [], 'l2d2': ['m'], 'l2dParm2': [[1000, 100, 200, 0]], 'url': [], 'url2': ['nowhere'], 'urlParm2': [], 'bubbleParm2': [900]}})
        there = {'available': [0], 'faces': [0, 3], 'active': True, 'frame': {'bounds': [-.15, -.5, .3, 1]}}
        asked = []

        def status(game, who, grade, outfit, face, request, **more):
            asked.append(request)
            return {**there, 'available': []} if len(asked) < 3 else there
        with mock.patch.object(portraits, 'expression_status', status):
            frames = self.staged({'bg': 800, 'roles': [[101, 1002, 1, 3, 0], [101, 3000, 8]]}, grade=1)
            im, _ = sp._paint(sp._Brush(frames.cast), frames[0], (1280, 720))
        self.assertEqual(asked, [False, True, True], 'looked for first, and drawn only when it is missing')
        self.shows(im, 100, 660, GOLD, sp.SHADE)    # 100 to the side, and from -300 to 700
        self.shows(im, 100, 740, DAY)
        shown = frames[0]['people'][0]['picture']
        self.assertEqual((shown.lacks, shown.usual), ('', True), 'a face the model does not have is its usual one in the game as well')
        with mock.patch.object(portraits, 'expression_status', lambda *a, **k: {**there, 'available': []}), mock.patch.object(sp, 'PATIENCE', .3):
            frames = self.again(grade=1)
            self.assertEqual(sp._paint(sp._Brush(frames.cast), frames[0], (320, 180))[1].keys(), {101}, 'an outline in the meantime')
            self.assertEqual(frames[0]['people'][0]['picture'].lacks, '立绘')
        Image.new('RGBA', (300, 1000), (*GOLD, 255)).save(home / '101-1-1-0.png')
        with mock.patch.object(portraits, 'expression_status', status):
            line, lacks = frames.lines[0][0], lambda rows=None: sp.walk(sp.Frames(frames.author, frames.doc, frames.event, frames.cast, frames.way), rows)[0]['people'][0]['picture'].load().lacks
            self.assertEqual(lacks({line: {**frames.rows[0], 'roles': [[101, 3006, 1]]}}), '', 'other clothes, which nobody had asked for before')
            self.assertEqual(lacks(), '立绘')
            with mock.patch.object(sp, 'LATER', 0):
                self.assertEqual(lacks(), '', 'a minute later the editor has drawn it')

    # ── in motion ──
    def test_movements_take_the_time_the_game_gives_them(self):
        frames = self.staged({'bg': 800, 'roles': [[900, 1001, 1, 1, .5]]}, {'roles': [[900, 3001, 1, 0, 4], [900, 3002, .4, 1]]}, {'roles': [[900, 2001, 2, 0]]})
        way = frames[0]['people'][0]['way']
        x = [round(p['x'], 2) for p in sp.along(way, [.4, .6, .7, .9])]
        self.assertEqual(x[1:], [round(-1780 + 980 * e, 2) for e in (.4375, .75, 1)], 'from beside the picture, fast at first')
        way = frames[1]['people'][0]['way']
        self.assertAlmostEqual(sp.along(way, [.4 * (1 - .5 ** .5)])[0]['oy'], -40, 1)
        self.assertEqual([round(abs(p['ox'])) for p in sp.along(way, [1.04, 1.12, 1.4])], [100, 75, 0])
        strips = sp.motion(frames)
        self.assertEqual([[round(t, 2) for t in s['times']] for s in strips], [[0, .63, .77, .9], [0, .12, 1.04, 1.4], [0, .05, .1, .4]])
        brush = sp._Brush(frames.cast)
        seen = [sp._paint(brush, strips[0]['frame'], (640, 360), t)[1].get(900) for t in strips[0]['times']]
        self.assertIsNone(seen[0], 'before: nobody')
        for (a, _, b), x in zip(seen[1:], (-1236, -909, -800)):
            self.assertAlmostEqual((a + b) * 2 - 1280, x, delta=8)

    def test_the_other_room_and_the_eyes_take_their_time(self):
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0]]}, {'roleIds': [901], 'highlights': [900], 'screenEffect': [4007, 801, 901]}, {'screenEffect': [4008]}, {'screenEffect': [4011, 1]})
        look = lambda n, t: sp._paint(sp._Brush(frames.cast), frames[n], (1280, 720), t)[0]
        for t, colours in ((0, (DAY, DAY, DAY)), (.1, (DAY, NIGHT, NIGHT)), (.4, (NIGHT, NIGHT, NIGHT))):
            for x, colour in zip((100, 800, 1200), colours):
                self.shows(look(1, t), x, 1300, colour)
        self.shows(look(2, 0), 100, 1300, NIGHT)
        self.shows(look(2, .25), 100, 1300, DAY)
        self.shows(look(3, 0), 0, 700, DAY)
        self.shows(look(3, .4), 0, 700, (0, 0, 0))

    def test_whatever_has_changed_has_a_picture(self):
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [901, 1002, 1, 2, 0]]}, *[{'roles': [[901, 3004, -50, 0]]}] * 3, {'roles': [[900, 3004, -200, 1, 0], [900, 3001, 1, 1.5, 0], [900, 3004, 200, 2, 0]]}, {'roleIds': [900]})
        self.assertEqual([(f['n'], [c['how'] for c in f['changes']]) for f in frames[1:]], [(3, ['向左移动 100']), (5, ['向左移动 200', '跳跃 1 次']), (6, ['向右移动 200'])], 'small steps add up, and the game sends him back by itself')
        self.assertEqual({p['name']: p['x'] for p in frames[-1]['people']}, {'甲': -800, '乙': 650})
        self.assertEqual([s['frame']['n'] for s in sp.motion(frames)], [5, 6], 'no strip for what nobody sees move')
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [900, 3012]]}, {'roleIds': [900], 'roles': [[900, 3000, 1], [900, 3013]]}, {}, {'roleIds': [900]})
        self.assertEqual([[p['shadow'] for p in f['people']] for f in frames], [[True], [True], [False]], 'he comes out of the dark only when he speaks again')
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [900, 3007, 0], [901, 1002, 1, 1, 0]]}, {'roles': [[900, 3004, -100, 0]]}, {'roles': [[900, 2001, 0, 0], [901, 2001, 1, 0]]})
        self.assertEqual([c['how'] for c in frames[-1]['changes']], ['渐隐', '向左侧滑出'], 'who looks to the right gets no further than 780')

    def test_what_happens_one_after_the_other_is_told_apart(self):
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [901, 1002, 1, 2, 0]]}, {'roles': [[900, 3004, 500, 0], [901, 3004, -500, .8]]}, {'roles': [[900, 3000, 0]]})
        self.assertEqual([s['frame']['line'] for s in sp.motion(frames)], [7000002], 'who only appears is told by the picture at rest')
        self.assertEqual(len(sp.motion(frames[0])), 1, 'unless somebody asks for it')
        strip = sp.motion(frames, line=7000002)[0]
        self.assertEqual([(m['name'], m['at'], m['far']) for m in strip['moves']], [('甲', 0, 500), ('乙', .8, 500)])
        one, two = strip['times'][1:3]
        self.assertTrue(0 < one < .4 < .8 < two < 1.2, 'each of the two gets a picture')
        self.assertEqual([round(t, 2) for t in sp._moments([{'what': '移动', 'at': 0, 'long': .4}, {'what': '转身', 'at': 1, 'long': .05}])], [0, .13, .4, 1.05])
        row = Image.open(io.BytesIO(sp.sheets([], [strip])['pages'][0])).convert('RGB').crop((0, 0, 1500, 235)).tobytes()
        inks = [sum(all(abs(row[i + k] - c) < 40 for k, c in enumerate(ink)) for i in range(0, len(row), 3)) for ink in ((255, 80, 48), (30, 144, 255))]
        self.assertTrue(all(n > 60 for n in inks), f'a trail for either of them: {inks}')

    # ── measured ──
    def carried_out(self, finding):
        tool, _, given = finding['fix'].partition(' ')
        self.assertEqual(tool, 'edit_line', finding)
        self.ask('edit_line', **json.loads(given))
        return sp.measure(self.again())

    def test_what_is_wrong_is_named_and_the_call_puts_it_right(self):
        rest = [{'roleIds': [900]}] * 5
        enter = lambda *who: [[w, 1002, 1, axis, 0] for w, axis in who]
        cases = {'遮挡': ([{'bg': 800, 'roles': enter((900, 1), (901, 3))}, {'roles': [[900, 3004, 780, 0]]}, *rest], 7000002),
                 '出画': ([{'bg': 800, 'roles': enter((900, 1), (901, 3))}, {'roles': [[901, 3004, 1250, 0]]}, *rest], 7000002),
                 '拥挤': ([{'bg': 800, 'roles': enter((900, 1), (901, 1), (902, 1), (903, 1))}, *rest], 7000001)}
        for kind, (rows, line) in cases.items():
            with self.subTest(kind):
                found = sp.measure(self.staged(*rows))
                self.assertEqual([(f['kind'], f['line']) for f in found], [(kind, line)])
                self.assertRegex(found[0]['problem'], '^[“画].*%.*持续 6 句。$')
                self.assertEqual(self.carried_out(found[0]), [])

    def test_what_is_usual_is_not_called_wrong(self):
        enter = [[900, 1002, 1, 1, 0], [901, 1002, 1, 1, 0], [902, 1002, 1, 3, 0]]
        self.assertEqual(sp.measure(self.staged({'bg': 800, 'roles': enter}, *[{'roleIds': [902]}] * 6)), [], 'two beside each other, 300 apart')
        self.assertEqual(sp.measure(self.staged({'bg': 800, 'roles': enter}, {'roles': [[902, 3004, -800, 0]]}, {'roleIds': [901]}, {'roles': [[902, 3004, 800, 0]]}, *[{'roleIds': [902]}] * 6)), [], 'somebody passes by')

    def test_the_beat_of_a_chapter_in_words(self):
        lines = [{'bg': 800, 'roles': [[900, 1002, 1, 1, 0]]}, *[{'roleIds': [900]}] * 13, {'roles': [[900, 3001, 1, 0, 0]]}, {'roles': [[900, 2002, 0]]}]
        told = sp.rhythm(self.staged(*lines)).split('\n')
        self.assertEqual(told[1:3], ['第 1—10 句：登场 001 甲；换景 001 白天的教室。', '第 11—16 句：退场 016 甲；动作 015 甲 跳跃 1 次。'])
        self.assertIn('最长 13 句画面没有变化（002—014），原版多为 5 至 9 句', told[3])

    # ── the sheets ──
    def test_a_long_chapter_fits_on_three_sheets_and_what_is_left_out_is_said(self):
        turn = lambda n: {'roleIds': [900], 'roles': [[900, 3005, 0]]} if n % 9 else {'roleIds': [901], 'roles': [[901, 3004, 400 * (-1) ** (n // 9), 0], [900, 3001, 1, .6, 0]]}
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [901, 1002, 1, 3, 0]]}, *[turn(n) for n in range(1, 60)])
        plain, made = sp.sheets(frames), sp.sheets(frames, sp.motion(frames), keep=[7000003])
        self.assertEqual([len(p) for p in plain['lines']], [12, 12, 12])
        for sheet in (plain, made):
            shown = [t for page in sheet['lines'] for t in page]
            self.assertEqual((shown, len(shown) + len(sheet['left'])), (sorted(shown), 60), 'in the order of the story, and nothing is lost without a word')
            self.assertLessEqual(sum(map(len, sheet['pages'])), 1_500_000)
            self.assertIn(f'另有 {len(sheet["left"])} 处', sheet['note'])
            for page in sheet['pages']:
                self.assertEqual(Image.open(io.BytesIO(page)).width, 1500)
                self.assertLessEqual(Image.open(io.BytesIO(page)).height, 1500)
        self.assertIn(7000003, [t for page in made['lines'] for t in page])
        self.assertTrue({7000001 + n for n in range(9, 60, 9)} <= {t for page in plain['lines'] for t in page}, 'what moves most stays')
        self.assertGreater(len(sp._chosen([(f, next((s for s in sp.motion(frames) if s['frame'] is f), None)) for f in frames], set())[0]), 15, 'strips do not push out all the rest')

    def test_nothing_is_written_and_nothing_missing_stops_it(self):
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0], [901, 1002, 1, 2, 0]]}, {'bg': 4711, 'roles': [[902, 1002, 1, 3, 0], [0, 1001, 1, 1, 0]]}, {'screenEffect': [4015, 999]}, {'screenEffect': [4004, 5133]})
        (self.project.path / 'Textures/900.png').write_bytes(b'\x89PNG\r\n\x1a\nnonsense')
        (self.project.path / 'Textures/901.png').unlink()
        files = lambda: {str(p): p.stat().st_mtime_ns for root in (self.root, Path(tempfile.gettempdir()) / 'none', HERE) for p in root.rglob('*') if '__pycache__' not in p.parts}
        before, made = files(), []
        work = lambda: made.append((sp.sheets(frames, sp.motion(frames), keep=()), sp.measure(frames), sp.rhythm(frames)))
        threads = [threading.Thread(target=work) for _ in range(3)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(files(), before)
        self.assertEqual((len(made), made[0]), (3, made[1]), 'the same for everybody who asks at once')
        self.assertEqual({p.lacks for (who, *_), p in frames.cast.pictures.items() if who in (0, 900, 901)}, {'立绘'})
        with mock.patch.object(sp, '_typeface', lambda: None):
            self.assertEqual(len(sp.sheets(frames)['pages']), 1, 'without a font only numbers')

    def test_no_line_of_a_mod_takes_it_long(self):
        enter, home = {'bg': 800, 'roles': [[900, 1002, 1, 1, 0]]}, game_cache(Path(self.store.game)) / 'editor-ui-v1/talk'
        home.mkdir(parents=True)
        for name in ('bubble.png', 'emoji.png'):
            Image.new('RGBA', (214, 200), (255, 255, 255, 255)).save(home / name)
        (home / 'manifest.json').write_text(json.dumps({'files': ['bubble.png', 'emoji.png'], 'emoji': {'characters': [{'m_GlyphIndex': 5}], 'glyphs': [{'m_Index': 5, 'm_GlyphRect': {'m_X': 0, 'm_Y': 0, 'm_Width': 60, 'm_Height': 60}}]}}), encoding='utf-8')
        for name, row in {'far away': {'roles': [[900, 3004, 1e12, 0], [901, 1002, 1, 1, 0], [901, 3008, -1e9, 0]]}, 'made larger and larger': {'roles': [[900, 3003, 1.1, 0]] * 90 + [[900, 3009, 0, 0]]}, 'shaken for days': {'roles': [[900, 3002, 1e6, 0]]}, 'numbers are missing': {'roles': [[901, 3006], [902, 3009], [900, 3000], [900], None]},
                          'no picture is named': {'screenEffect': [4015]}, 'one long word': {'content': 'W' * 9000, 'roles': [[901, 1002, 1, 3, 0]]}}.items():
            with self.subTest(name):
                began, frames = time.thread_time(), self.staged(enter, row, {'roles': [[902, 1002, 1, 2, 0]]})
                self.assertEqual((len(sp.sheets(frames, sp.motion(frames), wide=1050)['pages']), len(sp.rhythm(frames).split('\n')), sp.measure(frames) is not None), (1, 2, True))
                self.assertLess(time.thread_time() - began, 3)

    def test_no_lock_of_the_editor_is_held_while_it_draws(self):
        frames = self.staged({'bg': 800, 'roles': [[900, 1002, 1, 1, 0]]})
        free, was = [], sp._paint

        def painted(*given):
            other = threading.Thread(target=lambda: free.append(self.store.lock.acquire(timeout=1) and (self.store.lock.release() or True)))
            other.start()
            other.join()
            return was(*given)
        with mock.patch.object(sp, '_paint', painted):
            sp.sheets(frames)
        self.assertEqual(free, [True])


@unittest.skipUnless(NODE, 'needs node')
class LikeTheWindow(unittest.TestCase):
    """The preview of the window (scene.js) and this stage, on made-up lines: the same people at the same places at every moment."""
    CODE = r'''
const fs=require('fs'),vm=require('vm'),box={window:{},setTimeout,clearTimeout},at=process.argv[1];vm.runInNewContext(['scene-motion.js','scene.js'].map(f=>fs.readFileSync(at+'/'+f,'utf8')).join('\n'),box);
const S=box.window.StudentAgeScene,M=box.window.StudentAgeMotion,{doc,stories,times}=JSON.parse(fs.readFileSync(0,'utf8')),out=[],r=v=>Math.round((v+Number.EPSILON)*100)/100;
for(const story of stories){let s=S.blank();for(const row of story){s=S.apply(doc,s,row,1,false);const left=new Set(s.left),seen={};
 for(const p of Object.values(s.roles)){if(p.away)continue;const t=s.positionTracks[p.id],a=s.acts[p.id],steps=[...(t?.steps||[]).map(q=>q.set?{at:q.at,set:{x:q.x,y:q.y}}:{at:q.at,dur:q.duration,to:{x:q.x,y:q.y}}),...(a?.steps||[])],track={start:{x:t.start.x,y:t.start.y,...a.start},steps},play=M.player(track,()=>.5),got={};
  for(const m of [...new Set([...times,...M.marks(track)])].sort((x,y)=>x-y)){const v=play.advance(m);if(times.includes(m))got[m]=[v.x,v.y,v.sx,v.sy,v.alpha,v.ox,v.oy].map(r);}
  seen[p.id]=[r(p.x),r(p.y),r(p.sx),r(p.sy),p.cloth,p.face,p.tone===(p.shadow?0:1),!left.has(p.id),times.map(m=>got[m])];}
 const there=Object.values(s.roles).filter(p=>!p.away),live=there.filter(p=>!S.flatFigure(doc,p)).sort((a,b)=>(b.depth||0)-(a.depth||0)).map(p=>p.id);out.push([seen,[...s.order.filter(id=>there.some(p=>p.id===id)&&!live.includes(id)),...live],s.phone?[s.phone.left,s.phone.localRight]:null,s.talkingAxis]);}}
console.log(JSON.stringify(out));'''

    def test_same_places_at_every_moment(self):
        lots, people = random.Random(5), [0, 3, 5, 7, 8]
        moves = [[1001, 1, (1, 2, 3), (0, .5), (0, 1, 2)], [1002, 1, (1, 2, 3), (0, .3)], [1003, 1, (1, 2, 3)], [2001, (0, 1, 2), (0, .4)], [2002, (0, .2)], [3000, (1, 4)], [3001, (1, 2), (0, .5), (0, 4)], [3002, (.4, .8), (0, .2)], [3003, 1.1, 0], [3004, (-300, 250), (0, .4), 0, (0, .9)],
                 [3005, (0, .3)], [3006, 1], [3007, 0], [3008, (-100, 100), 0], [3012], [3013], [1002, -1, (1, 3), 0]]
        pick = lambda v: lots.choice(v) if isinstance(v, tuple) else v
        rows = lambda: [{'id': n + 1, 'content': '……', 'roleIds': lots.choice([[-1], [lots.choice(people)], [lots.choice(people)]]), 'bg': 0 if n and lots.random() < .85 else lots.choice([800, 801]), 'highlights': [lots.choice(people)] if lots.random() < .1 else [],
                         'roles': [[lots.choice(people), *map(pick, lots.choice(moves))] for _ in range(lots.choice((0, 0, 1, 1, 2, 3)))]} for n in range(8)]
        call = lambda: {'screenEffect': lots.choice([[4007, 801, lots.choice(people[1:])], [4007, 800, *lots.sample(people[1:], 2)]])} if lots.random() < .5 else {'screenEffect': [4008]}
        bgs = {n: {'id': n, 'url': 'a', 'cloth': [n % 2, 2 + n % 2, 4 + n % 2]} for n in (800, 801)}
        doc = {'persons': {w: {'id': w, 'name': str(w), 'url2': ['a'], 'l2d2': ['m'] if w in (0, 3) else []} for w in people}, 'backgrounds': bgs, 'faces': {}, 'cgs': {}, 'talks': {}, 'events': {}, 'options': {}, 'branchFolders': {}}
        stories, times = [rows() for _ in range(150)] + [[{**r, **(call() if n and lots.random() < .4 else {})} for n, r in enumerate(rows())] for _ in range(250)], [.05, .13, .4, .9]
        done = subprocess.run([NODE, '-e', self.CODE, str(HERE)], input=json.dumps({'doc': doc, 'stories': stories, 'times': times}), capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-600:])
        his, moving = iter(json.loads(done.stdout)), mock.Mock(moves=lambda who: who in (0, 3))
        for story in stories:
            stage = sp.Stage(bgs, moving.moves)
            for row in story:
                did, (theirs, order, phone, side) = stage.step(row), next(his)
                mine = {}
                for who, (_, _, _, _, face) in [(w, v) for w, v in did['on'].items() if w in stage.ways]:
                    look, way = stage.looks[who], sp.along(stage.ways[who], times)
                    mine[str(who)] = [look.x, look.y, look.sx, look.sy, stage.outfit(who), face, look.lit, who in did['after'], [[m[k] for k in ('x', 'y', 'sx', 'sy', 'alpha', 'ox', 'oy')] for m in way]]
                flat = lambda v: [y for x in v for y in flat(x)] if isinstance(v, list) else [float(v)]
                self.assertEqual(sorted(mine), sorted(theirs), (story, row))
                for who in mine:
                    self.assertTrue(all(abs(a - b) < .06 for a, b in zip(flat(mine[who]), flat(theirs[who]))), (who, row, mine[who], theirs[who]))
                self.assertEqual(sp._depth(stage, moving, list(stage.ways)), order, row)
                self.assertEqual((stage.phone and [stage.phone[0], stage.room == 1], stage.side), (phone, side), row)


if __name__ == '__main__':
    unittest.main()
