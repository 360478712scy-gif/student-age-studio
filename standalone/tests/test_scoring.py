"""Music by the original's habits: whether, where and which, and never over what is already there."""
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from test_studio_tools import Tools  # first: it puts the modules of the editor on the path
import scoring


def beat(line, mood, scene, strength=2, lines=10, **more):
    return {'line': line, 'lines': lines, 'mood': mood if isinstance(mood, list) else [mood], 'scene': scene if isinstance(scene, list) else [scene], 'strength': strength, **more}


class Rules(unittest.TestCase):
    def straight(self, n):
        return list(range(1, n + 1)), {i: [i + 1] if i < n else [] for i in range(1, n + 1)}

    def test_kinds(self):
        for row, given, name in (({'type': 520}, {}, '表白'), ({'type': 2, 'title': '恋爱3'}, {}, '恋爱剧情'), ({'type': 522}, {'lover': True}, '恋爱剧情'), ({'type': 2}, {'linked': True}, '人物主线'),
                                 ({'type': 2, 'title': '主线6'}, {}, '人物主线'), ({'type': 2}, {}, '人物支线'), ({'type': 101}, {}, '学校与家庭大事'), ({'type': 80}, {}, '新闻'), ({'type': 60}, {}, '行动小事件'), ({'type': 9999}, {}, '其他')):
            self.assertEqual(scoring.kind(row, **given), name, row)

    def test_whether(self):
        calm, fight = [beat(1, '轻松日常', '日常闲聊')], [beat(1, '轻松日常', '日常闲聊', lines=10), beat(11, '紧张对抗', '争吵冲突', 4, 10)]
        for name, beats, given, yes in (('表白', calm, {}, True), ('恋爱剧情', calm, {}, True), ('人物主线', calm, {}, False), ('人物主线', calm, {'cg': True}, True), ('人物主线', fight, {}, True),
                                        ('人物主线', [beat(1, '怀旧伤感', '告别分离')], {}, True), ('人物支线', fight, {}, False), ('电话', fight, {}, False), ('学校与家庭大事', calm, {'code': 101, 'title': '校庆'}, True),
                                        ('学校与家庭大事', fight, {'code': 101, 'who': 5}, True), ('学校与家庭大事', fight, {'code': 101}, False), ('恋爱剧情', calm, {'code': 60}, False)):
            self.assertIs(scoring.decide(name, beats, **given)[0], yes, (name, given))
            self.assertTrue(scoring.decide(name, beats, **given)[1])

    def test_one_piece_from_the_first_line_when_the_mood_stays(self):
        chain, follows = self.straight(30)
        made = scoring.plan(chain, follows, [beat(1, '温柔深情', '约会亲密', 3, 30)], name='恋爱剧情', lover=True)
        self.assertEqual([(m['line'], m['where']) for m in made], [(1, '首句')])
        self.assertIn(made[0]['name'], ('糖果味道', '微醺', '未寄出的情书'))
        self.assertEqual(len(made[0]['others']), 2)

    def test_the_turn_gets_the_music_when_the_opening_is_ordinary(self):
        chain, follows = self.straight(40)
        made = scoring.plan(chain, follows, [beat(1, '轻松日常', '日常闲聊', 2, 20), beat(21, '不安担忧', '争吵冲突', 4, 20)], name='人物主线')
        self.assertEqual([(m['line'], m['name']) for m in made], [(21, '忧心忡忡')])

    def test_a_confession_changes_the_piece(self):
        chain, follows = self.straight(40)
        made = scoring.plan(chain, follows, [beat(1, '暧昧心动', '暗恋暧昧', 3, 25), beat(26, '温柔深情', '告白', 4, 15)], name='表白')
        self.assertEqual([(m['line'], m['name']) for m in made], [(1, '微醺'), (26, '江船夜泊')])

    def test_a_calm_beginning_belongs_to_a_warm_story(self):
        chain, follows = self.straight(40)
        for mood, scene, start in (('温暖感动', '谈心', 1), ('怀旧伤感', '告别分离', 1), ('紧张对抗', '争吵冲突', 11), ('温柔深情', '暗恋暧昧', 11)):
            made = scoring.plan(chain, follows, [beat(1, '轻松日常', '日常闲聊', 2, 10), beat(11, mood, scene, 4, 30)], name='人物主线')
            self.assertEqual(made[0]['line'], start, mood)
        made = scoring.plan(chain, follows, [beat(1, '轻松日常', '日常闲聊', 2, 10), beat(11, '温柔深情', '约会亲密', 3, 30)], name='电话', lover=True)
        self.assertEqual(made[0]['line'], 1, 'two who are together')

    def test_cues_are_read_from_the_conditions(self):
        about = lambda *rows, **more: scoring.about({'type': 2, 'condition': [list(r) for r in rows], **more})
        self.assertEqual(about((52, 2, 1, 101), (4, 1, 520, 100), (1, 12, 101, 11, 12)), {'lover': True, 'near': 100, 'stage': '高中', 'season': ''})
        self.assertEqual(about((52, 1, -1), (7, 1, 101, 60)), {'lover': False, 'near': 0, 'stage': '小学', 'season': ''})
        self.assertEqual(about((2.0, 4.0, 4.0), (1.0, 12.0, 0.0, 8.0))['season'], '冬')
        self.assertEqual(scoring.about({'type': 520})['stage'], '初中')
        self.assertEqual([scoring.light(r) for r in ({'url': 'bg/img_louxia_ye'}, {'name': '卧室（夜）'}, {'url': 'bg/img_laochengqu_xi'}, {'url': 'bg/img_keting'}, {}, None)], ['夜', '夜', '傍晚', '', '', ''])

    def test_what_two_are_to_each_other_decides_between_love_pieces(self):
        first = lambda **more: scoring.choose(['温柔深情', '轻松日常'], ['约会亲密'], opening=True, name='恋爱剧情', lover=True, **more)[0][0]['name']
        self.assertEqual((first(near=20, stage='初中'), first(near=100, stage='高中')), ('糖果味道', '雨过天晴'))

    def test_the_events_next_to_it_count(self):
        place = lambda beside: [t['id'] for t, _ in scoring.choose(['低落难过'], ['谈心'], opening=False, name='人物主线', beside=beside, top=99)].index(10118)
        self.assertLessEqual(place({'中': [10118]}), place(None))
        self.assertEqual(place({'中': [10118]}), 0)

    def test_the_other_version_begins_its_music_at_the_same_words(self):
        talks = lambda *said: {str(n): {'content': s} for n, s in enumerate(said, 1)}
        mine = talks('放学了。', '你去等他。', '他跑了过来。', '他说喜欢你。', '你们回家。')
        theirs = talks('放学了。', '天气很好。', '你去等她。', '她说喜欢你。', '你们回家。')
        self.assertEqual(scoring.alike([1, 2, 3, 4, 5], mine, [1, 2, 3, 4, 5], theirs, {1: 9, 4: 104}), {1: 9, 4: 104})
        made = scoring.plan([1, 2, 3, 4, 5], {1: [2], 2: [3], 3: [4], 4: [5], 5: []}, [beat(1, '轻松日常', '日常闲聊', 2, 5)], name='人物支线', twin={1: 9, 4: 104})
        self.assertEqual([(m['line'], m['track'], len(m['others'])) for m in made], [(1, 9, 2), (4, 104, 2)])
        self.assertTrue(scoring.decide('人物支线', [beat(1, '平淡', '日常闲聊')], twin=True)[0])

    def test_back_to_the_season_is_written_on_every_ending(self):
        # 1 → 2 or 4; 2 → 3; 4 → 5
        chain, follows, talks = [1, 2, 3, 4, 5], {1: [2, 4], 2: [3], 3: [], 4: [5], 5: []}, {}
        ends = lambda starts, talks=talks: scoring.endings(chain, follows, talks, starts, scoring.spread(chain, follows, starts), lambda t: t == 6)
        self.assertEqual(ends({1: 6}), [3, 5])
        self.assertEqual(ends({1: 6, 4: 9}), [3], 'the other branch closes with another piece')
        self.assertEqual(ends({1: 6}, {'5': {'bg': 7}}), [3, 4], 'a new background would stop the piece')
        self.assertEqual(ends({1: 6, 3: 6}), [5], 'the field is taken')
        self.assertEqual(ends({1: 6}, {'3': {'content': ' '}}), [2, 5], 'the game passes over a line without words')
        self.assertTrue(scoring.restores(6) and not scoring.restores(9) and not scoring.restores(106))

    def test_the_original_is_met_where_it_was_counted(self):
        import runpy
        tool = Path(__file__).resolve().parents[2] / 'tools/build_music.py'
        built = runpy.run_path(str(tool))
        cases = [{**built['EMPTY'], **c} for c in json.loads(built['CASES'].read_text('utf-8'))['cases']]
        self.assertGreater(len(cases), 250)
        ranks = [built['rank'](c) for c in cases[::3]]
        self.assertGreater(sum(r < 3 for r in ranks) / len(ranks), .9, 'run tools/build_music.py after changing what is looked at')

    def test_theme_songs_belong_to_their_person(self):
        for who, own in (('孟怀安', True), ('罗晓纯', False), ('', False)):
            names = [t['name'] for t, _ in scoring.choose(['轻松日常', '温暖感动'], ['朋友玩闹'], opening=True, who=who, top=99)]
            self.assertIs('孟怀安拆分上' in names, own)
        self.assertNotIn('糖果味道', [t['name'] for t, _ in scoring.choose(['温柔深情'], ['约会亲密'], opening=True, top=99)], 'a couple’s piece needs a couple')

    def test_music_stays_in_its_branch(self):
        # 1 → 2 or 4; 2 → 3 → 6; 4 → 5 → 6
        chain, follows = [1, 2, 3, 4, 5, 6], {1: [2, 4], 2: [3], 3: [6], 4: [5], 5: [6], 6: []}
        self.assertEqual(scoring.spread(chain, follows, {2: 9}), {2: 9, 3: 9})
        self.assertEqual(scoring.spread(chain, follows, {2: 9, 4: 9}), {2: 9, 3: 9, 4: 9, 5: 9, 6: 9})
        self.assertEqual(scoring.spread(chain, follows, {2: 9, 4: 10}), {2: 9, 3: 9, 4: 10, 5: 10})
        self.assertEqual(scoring.spread(chain, follows, {1: 9, 4: 10}), {1: 9, 2: 9, 3: 9, 4: 10, 5: 10})
        self.assertEqual(scoring.spread([1, 2], {1: [2], 2: [1]}, {1: 9}), {1: 9, 2: 9}, 'a story that runs in circles')

    def test_words_offered_to_the_model_are_those_of_the_data(self):
        import assistant_rules
        text = assistant_rules.topic('剧本格式')['text']  # score_event sends everybody there
        moods, scenes = (re.search(f'{word}：([^。]*)。', text)[1].split('、') for word in ('情绪', '场面'))
        self.assertEqual((moods, sorted(scenes)), (list(scoring.data()['moods']), sorted(scoring.data()['scenes'])))


class Tool(Tools):
    def event(self, lines, **more):
        return self.ask('create_events', events=[{'title': '天台', 'when': '社交时', 'who': '罗晓', 'lines': lines, **more}])['events'][0]

    def heard(self):
        return {int(k): r['audio'] for k, r in self.read('TalkCfg').items() if r.get('audio')}

    def test_an_event_is_scored_once(self):
        made = self.event([{'speaker': '罗晓', 'text': f'第{n}句'} for n in range(4)], title='恋爱1')
        lines = made['lineIds']
        got = self.ask('score_event', event=made['id'], beats=[{'mood': '暧昧心动', 'scene': '约会亲密', 'strength': 3}])
        self.assertEqual([(m['line'], m['id']) for m in got['music']], [(lines[0], 9)])
        self.assertEqual(self.heard(), {lines[0]: 9}, 'written where it begins; the game goes on with it')
        before = self.files()
        again = self.ask('score_event', event=made['id'], beats=[{'mood': '低落难过', 'scene': '谈心', 'strength': 5}])
        self.assertTrue(again['kept'])
        self.assertEqual(self.files(), before, 'music that is there stays')
        self.assertIn('replace', self.refused('set_music', line_ids=lines[:2], music=10))
        self.ask('set_music', line_ids=lines, music=10, replace=True)
        self.assertEqual(self.heard(), {lines[0]: 10})

    def test_an_ordinary_event_is_left_to_the_game(self):
        made = self.event([{'text': '放学了。'}, {'speaker': '罗晓', 'text': '一起走吧。'}])
        beats = [{'mood': '轻松日常', 'scene': '日常闲聊', 'strength': 2}]
        got = self.ask('score_event', event=made['id'], beats=beats)
        self.assertEqual((got['music'], self.heard()), ([], {}))
        self.assertIn('always', got['note'])
        named = self.ask('score_event', event=made['id'], beats=[*beats, {'from': made['lineIds'][1], 'mood': '轻松日常', 'scene': '日常闲聊', 'music': 10}])
        self.assertEqual([(m['line'], m['id']) for m in named['music']], [(made['lineIds'][1], 10)], 'only what was named')
        self.ask('set_music', line_ids=made['lineIds'], replace=True)
        self.assertEqual(len(self.ask('score_event', event=made['id'], beats=beats, always=True)['music']), 1)

    def test_each_branch_has_its_own_music(self):
        made = self.event([{'text': '开头'}, {'speaker': '罗晓', 'text': '选吧', 'options': [{'text': '左', 'lines': [{'text': '左一'}, {'text': '左二'}]}, {'text': '右', 'lines': [{'text': '右一'}, {'text': '右二'}]}]}, {'text': '结尾'}], title='恋爱2')
        said = {r['content']: int(k) for k, r in self.read('TalkCfg').items()}
        self.ask('score_event', event=made['id'], beats=[{'mood': '轻松日常', 'scene': '日常闲聊', 'strength': 2, 'music': 9}, {'from': said['右一'], 'mood': '低落难过', 'scene': '争吵冲突', 'strength': 5, 'music': 10}])
        self.assertEqual(self.heard(), {said['开头']: 9, said['右一']: 10})
        script = {l['text']: l.get('music') for l in self.ask('get_event', event=made['id'])['lines']}
        self.assertEqual(script, {'开头': '微醺', '选吧': None, '左一': None, '左二': None, '右一': '心动', '右二': None, '结尾': None})

    def test_music_written_inside_a_branch_does_not_reach_the_other(self):
        self.event([{'text': '选吧', 'options': [{'text': '左', 'lines': [{'text': '左一', 'music': 9}, {'text': '左二'}]}, {'text': '右', 'lines': [{'text': '右一'}, {'text': '右二'}]}]}, {'text': '结尾'}])
        said = {r['content']: int(k) for k, r in self.read('TalkCfg').items()}
        self.assertEqual(self.heard(), {said['左一']: 9})

    def test_both_protagonists_hear_the_same_music(self):
        lines = lambda who: [{'text': '放学了。'}, {'text': f'你在楼下等{who}。'}, {'text': f'{who}说喜欢你。'}, {'text': '你们一起回家。'}]
        first, second = (self.event(lines(who), title=f'天台（{sex}）', condition=[[1, 99, n]]) for n, sex, who in ((1, '男', '他'), (2, '女', '她')))
        calm = [{'mood': '轻松日常', 'scene': '日常闲聊', 'strength': 2}]
        self.assertEqual(self.ask('score_event', event=second['id'], beats=calm)['music'], [], 'nothing to follow yet')
        self.ask('score_event', event=first['id'], beats=[{**calm[0], 'music': 9}, {'from': first['lineIds'][2], 'mood': '温柔深情', 'scene': '告白', 'strength': 4, 'music': 10}])
        got = self.ask('score_event', event=second['id'], beats=calm)
        self.assertEqual(([(m['line'], m['id']) for m in got['music']], got['twin']), ([(second['lineIds'][0], 9), (second['lineIds'][2], 10)], first['id']))

    def test_the_events_next_to_one_are_looked_at(self):
        first = self.event([{'text': '一'}, {'text': '二'}], title='前')
        second = self.event([{'text': '三'}], title='后', after=first['id'])
        self.ask('score_event', event=first['id'], beats=[{'mood': '平淡', 'scene': '谈心', 'music': 9}, {'from': first['lineIds'][1], 'mood': '平淡', 'scene': '谈心', 'music': 10}])
        studio = self.handler.get_studio()
        project, doc = studio._load(self.project.id)
        self.assertEqual(studio._company(project['id'], doc, second['id'], doc['events'][str(second['id'])]), (True, {'首': [9], '中': [10]}, None))

    def test_the_season_is_back_when_the_story_closes(self):
        made = self.event([{'text': '开头'}, {'text': '选吧', 'options': [{'text': '左', 'rejoin': False, 'lines': [{'text': '左一'}, {'text': '左二'}]}, {'text': '右', 'rejoin': False, 'lines': [{'text': '右一'}]}]}])
        said = {r['content']: int(k) for k, r in self.read('TalkCfg').items()}
        with mock.patch.object(scoring, 'restores', lambda track: track == 9):
            got = self.ask('score_event', event=made['id'], beats=[{'mood': '搞笑', 'scene': '朋友玩闹', 'strength': 3, 'music': 9}])
        there = {said['开头']: 9, said['左二']: -1, said['右一']: -1}
        self.assertEqual((sorted(got['after_lines']), self.heard()), (sorted([said['左二'], said['右一']]), there))
        for text in ('改过的开头', '又改过的开头'):  # nothing that is saved later takes it away again
            self.ask('edit_line', talk_id=said['开头'], text=text)
            self.assertEqual(self.heard(), there)
        self.assertEqual(sorted(self.side('audio-cues.json')['bgm'][0]['talkIds']), sorted(said.values()), 'the piece still belongs to every line')
        script = {l['text']: l.get('music') for l in self.ask('get_event', event=made['id'])['lines']}
        self.assertEqual((script['又改过的开头'], script['左一'], script['左二'], script['右一']), ('微醺', None, '恢复平时音乐', '恢复平时音乐'))
        self.assertIn('没有改动', self.ask('score_event', event=made['id'], beats=[{'mood': '平淡', 'scene': '谈心'}])['note'])
        self.ask('score_event', event=made['id'], beats=[{'mood': '平淡', 'scene': '谈心', 'music': 10}], replace=True)
        self.assertEqual(self.heard(), {said['开头']: 10}, 'another piece takes the old endings along')

    def test_an_author_may_ask_for_the_season_at_the_end(self):
        made = self.event([{'text': '一'}, {'text': '二'}, {'text': '三', 'music': '恢复平时音乐'}])
        one, two, three = made['lineIds']
        self.assertEqual(self.heard(), {three: -1})
        self.assertEqual(self.ask('score_event', event=made['id'], beats=[{'mood': '平淡', 'scene': '谈心', 'music': 9}])['music'][0]['line'], one)
        self.assertEqual(self.heard(), {one: 9, three: -1}, 'what the author has set stays')
        self.assertIn('之后', self.refused('set_music', line_ids=[one], music='恢复平时音乐'))
        self.ask('set_music', line_ids=[two], music='恢复平时音乐')
        self.assertEqual(self.heard(), {one: 9, two: -1, three: -1})
        self.ask('set_music', line_ids=[two, three], replace=True)
        self.assertEqual(self.heard(), {one: 9})

    def test_what_is_wrong_is_explained(self):
        made, other = self.event([{'text': '一'}]), self.event([{'text': '二'}])
        for hint, beats in (('轻松日常', [{'mood': '开心', 'scene': '谈心'}]), ('谈心', [{'mood': '平淡', 'scene': '上课'}]), ('mood', [{'scene': '谈心'}]), ('beats', []), ('from', [{'from': other['lineIds'][0], 'mood': '平淡', 'scene': '谈心'}])):
            self.assertIn(hint, self.refused('score_event', event=made['id'], beats=beats))
        self.assertIn('adopt_original', self.refused('score_event', event=1001, beats=[{'mood': '平淡', 'scene': '谈心'}]))


if __name__ == '__main__':
    unittest.main()
