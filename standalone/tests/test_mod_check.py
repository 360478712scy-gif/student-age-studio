"""The check of a whole mod: it names what will go wrong in the game and says nothing about a story that works."""
import isolate  # noqa: F401  first of all
import unittest
from unittest.mock import patch

from workspace import api
import config_doctor
import mod_check
import save_all
from test_bench_pages import World, event, line


class Check(World):
    # Two events with conditional branches, two options, a hand-over, and every closing button all stories share (1, 10, 11, 12, -11).
    tables = {
        'PersonCfg': {7001: {'id': 7001, 'name': '林晓', 'init': [2]}}, 'PersonGrowCfg': {7001: {'id': 7001}},
        'EvtCfg': {901001: event(901001, '放学后', [901001001]), 901002: event(901002, '傍晚', [901002001], type=0, npc=0, condition=[[3, 1, 901001]])},
        'TalkCfg': {
            901001001: line(901001001, '你来了。', [901001002]),
            901001002: line(901001002, '记得昨天的事吗？', [901001003], check=[[7, 1, 7001, 20]], nextTalk2=[901001004]),
            901001003: line(901001003, '当然记得。', roleIds=[0], option=[90100101, 90100102]),
            901001004: line(901001004, '抱歉。', roleIds=[0], option=[10]),
            901001005: line(901001005, '那就好。', option=[1], effect=[[50, 1, 901002]]),
            901001006: line(901001006, '算了。', option=[11]),
            901002001: line(901002001, '天黑了。', [901002002], roleIds=[-1], check=[[3, 2, 90100101]], nextTalk2=[901002003]),
            901002002: line(901002002, '一起回家。', option=[12]),
            901002003: line(901002003, '各自回家。', roleIds=None, option=[-11])},
        'OptionCfg': {90100101: {'id': 90100101, 'content': '没忘', 'talkId': [901001005]},
                      90100102: {'id': 90100102, 'content': '不说了', 'check': [[0, 1, .5]], 'talkId': [901001006], 'talkId2': [901001005], 'effect': [[50, 1, 901002]]}}}

    def run_check(self):
        return mod_check.run(self.store, self.project.id, api)

    def found(self):
        return [(i['table'] if 'table' in i else i['file'].rsplit('/', 1)[-1], i.get('id'), i['level']) for i in self.run_check()['issues']]

    def faults(self, *rows):
        """What is reported while these (table, fields of a row) are laid over the story. Afterwards the story is whole again."""
        tables = {name: dict(self.tables.get(name, {})) for name, _ in rows}
        for name, row in rows:
            tables[name][row['id']] = {**tables[name].get(row['id'], {}), **row}
        for name, table in tables.items():
            self.write(name, table)
        found = self.found()
        for name in tables:
            self.write(name, self.tables.get(name, {}))
        return found

    def named(self, *rows):
        return [(table, ident) for table, ident, _ in self.faults(*rows)]

    # ── nothing wrong ──
    def test_a_story_that_works_is_not_mentioned(self):
        result = self.run_check()
        self.assertEqual({k: result[k] for k in ('issues', 'bad', 'warn', 'more')}, {'issues': [], 'bad': 0, 'warn': 0, 'more': False})

    def test_notices_need_a_condition_and_no_lines(self):
        notice = lambda **more: ('EvtCfg', event(901009, '商场开业', [], type=50, condition=[[2, 0, 9]], content='可以去商场了。', **more))
        self.assertEqual(self.faults(notice()), [])
        self.assertEqual(self.named(('EvtCfg', {**notice()[1], 'condition': []})), [('EvtCfg', '901009')], 'the game never shows one without a condition')
        self.assertEqual(self.named(('EvtCfg', {**notice()[1], 'content': ''})), [('EvtCfg', '901009')])
        self.assertEqual(self.faults(('EvtCfg', {**notice()[1], 'content': '', 'condition': [[999, 999]]})), [], 'switched off')

    def test_what_a_goal_counts_is_no_condition_of_an_event(self):
        counting = [[13, 1, 3]]
        self.assertEqual(self.named(('EvtCfg', {'id': 901001, 'condition': counting})), [('EvtCfg', '901001')])
        self.assertEqual(self.faults(('IntentCfg', {'id': 40, 'name': '读书', 'npc': 7001, 'demand': counting, 'condition': [[2, 100, 3]]})), [])

    def test_the_chance_of_an_event_is_written_in_two_ways(self):
        self.assertEqual(self.faults(('EvtCfg', {'id': 901001, 'rate': 0, 'probability': [1]})), [])

    def test_a_story_that_builds_on_the_original_game_is_not_mentioned(self):
        self.game(talks={1001001: line(1001001, '原版一', [1001002], roleIds=[3]), 1001002: line(1001002, '原版二', roleIds=[3], option=[100101])}, options={100101: {'id': 100101, 'content': '原版选项'}},
                  EvtCfg={1001: event(1001, '原版事件', [1001001])}, MapCfg={5: {'id': 5, 'name': '教室'}}, EvtTypeCfg={1: {'id': 1}, 2: {'id': 2}}, PersonCfg={3: {'id': 3, 'name': '梁超杰', 'init': [2]}})
        self.assertEqual(self.faults(
            ('EvtCfg', event(901003, '重逢', [901003001], type=2, npc=3, mapId=5, condition=[[3, 1, 1001], [3, 3, 1001001]])),
            ('TalkCfg', line(901003001, '好久不见。', [1001001], roleIds=[3])),  # goes on into the original dialogue
            ('TalkCfg', line(1001002, '改写的原版二', roleIds=[3], option=[100101])),  # a line of an original event, rewritten
            ('EvtCfg', event(901004, '回忆', [1001001], type=2, npc=3))), [])

    RIGHT = {
        'TVCfg': {'id': 90, 'name': '动画片', 'cond': [[2, 100, 3]], 'effect': [[1, 1, 1, 5]]}, 'MovieCfg': {'id': 7, 'name': '远方', 'attrs': [1], 'year': 2005},
        'NewsCfg': {'id': 1202, 'big': '头条', 'round': 12}, 'NegotiationPlayerCfg': {'id': 9, 'npcId': 7001, 'hp': 20, 'buff': [], 'randBuff': []}, 'NegotiationTeamCfg': {'id': 4, 'type': 1, 'npcIds': [9]},
        'NegotiationTopicCfg': {'id': 6, 'buff1': 1, 'buff2': 2}, 'NegotiationCfg': {'id': 3, 'difficulty': 2, 'effect1': [[1, 1, 1, 5]]}, 'ClubDepartmentCfg': {'id': 8, 'attr': 1, 'effectTips': None},
        'ClubActivityCfg': {'id': 5, 'department': 8, 'effect': [[1, 1, 1, 5]]}, 'ClubMemberCfg': {'id': 2, 'attrLv': [1, 11, 6]}, 'MinigameActionCfg': {'id': 502, 'mode': 30},
        'BirthdayPaintCfg': {'id': 1, 'npc': 3, 'img': 'paint/cat'}, 'TextCfg': {'id': 12, 'text': '得到{0}'}, 'EndingPartCfg': {'id': 901, 'title': '远行', 'step': 2, 'type': 1},
        'EndingOptionCfg': {'id': 950, 'txt': '留下', 'part': 800, 'cond': [[2, 100, 3]], 'part2': 800}, 'InteractCfg': {'id': 1, 'npc': 7001, 'talkId': 5000001}, 'ItemCfg': {'id': 5001, 'name': '草莓', 'talkId': 5000002}, 'GiftEvtCfg': {'id': 1, 'item': 5001, 'npc': [7001], 'talkId': [[5000003, 5000004]]},
        'ActionCfg': {'id': 61, 'name': '讲古', 'map': 5, 'cost': [[1, 15]], 'beginTime': [2010, 9]}, 'JobCfg': {'id': 30, 'name': '插画师', 'weight': [300, 1500, 2500], 'result': [[0, 0, 1]]}, 'JobUnlockCfg': {'id': 31, 'job': 30, 'cond': [[2, 100, 3]]}, 'KZoneContentCfg': {'id': 70, 'role': 7001, 'content': '晴', 'cond': [[2, 100, 3]]},
        'KZoneMessageBoardCfg': {'id': 75, 'roles': [7001, 0], 'content': '踩踩', 'round': 33, 'cond': [[999, 1000]]},
        'IntentCfg': {'id': 40, 'name': '早起', 'npc': 7001, 'finishTalk': [5000005], 'condition': [[2, 100, 3]]}, 'PhoneMsgCfg': {'id': 2001, 'role': 7001, 'content': '在吗', 'next': [2002], 'cond': [[2, 100, 3]]}}

    def everything(self):
        """One right row of every kind that has a rule of its own, and lines that only these rows play."""
        self.game(PersonAttrCfg={1: {'id': 1, 'name': '智力'}}, NewsCfg={1201: {'id': 1201}}, EndingPartCfg={800: {'id': 800, 'step': 2, 'type': 1}}, NegotiationBuffCfg={1: {'id': 1}, 2: {'id': 2}}, MinigameActionCfg={501: {'id': 501}}, TextCfg={12: {'id': 12, 'text': '获得{0}'}})
        self.tables = {**self.tables, **{name: {row['id']: row} for name, row in self.RIGHT.items()}, 'TalkCfg': {**self.tables['TalkCfg'], **{5000000 + i: line(5000000 + i, option=[1]) for i in range(1, 6)}}}
        self.tables['PhoneMsgCfg'][2002] = {'id': 2002, 'role': 0, 'content': '在'}
        for name, rows in self.tables.items():
            self.write(name, rows)

    def test_right_content_of_every_kind_is_not_mentioned(self):
        self.everything()
        self.assertEqual(self.found(), [])

    # ── something wrong ──
    def test_content_that_breaks_its_page_or_never_appears_is_named(self):
        self.everything()
        for name, wrong in (
                ('TVCfg', {'cond': []}), ('TVCfg', {'effect': [[60, 1, 5001]]}), ('TVCfg', {'effect': []}), ('MovieCfg', {'attrs': None}), ('MovieCfg', {'year': 1999}), ('MovieCfg', {'name': '《远方》'}), ('NewsCfg', {'id': 1204}),
                ('NegotiationPlayerCfg', {'npcId': [7001]}), ('NegotiationPlayerCfg', {'buff': None}), ('NegotiationPlayerCfg', {'hp': 0}),
                ('NegotiationTeamCfg', {'npcIds': []}), ('NegotiationTeamCfg', {'npcIds': [77]}), ('NegotiationTeamCfg', {'grade': 1}), ('NegotiationTopicCfg', {'buff2': 0}), ('NegotiationCfg', {'effect1': []}), ('NegotiationCfg', {'difficulty': 0}),
                ('ClubDepartmentCfg', {'attr': 3}), ('ClubActivityCfg', {'department': 77}), ('ClubActivityCfg', {'effect': None}), ('ClubMemberCfg', {'attrLv': [1, 12, 6]}), ('MinigameActionCfg', {'mode': 99}), ('MinigameActionCfg', {'id': 903, 'mode': 1}),
                ('BirthdayPaintCfg', {'npc': 5}), ('BirthdayPaintCfg', {'img': 'Mods\\X\\Textures\\a.png'}), ('TextCfg', {'text': '得到它'}), ('TextCfg', {'text': None}), ('EndingPartCfg', {'step': 1}), ('EndingPartCfg', {'step': 9}),
                ('ActionCfg', {'map': 0}), ('ActionCfg', {'beginTime': []}), ('JobCfg', {'weight': []}), ('JobCfg', {'result': []}), ('JobCfg', {'result': [[0, 0, 1], [3000, 0, 3]]}), ('ItemCfg', {'type': 5}), ('IntentCfg', {'condition': []}), ('KZoneContentCfg', {'cond': []}), ('EndingOptionCfg', {'part': 0}), ('EndingOptionCfg', {'part2': 0}), ('EndingOptionCfg', {'effect': [[1, 1, 1, 5]]}),
                *(('KZoneMessageBoardCfg', wrong) for wrong in ({'cond': []}, {'roles': [7001]}, {'round': 70}, {'round': 34, 'cond': [[2, 0, 33]]}, {'round': 0, 'cond': [[7, 1, 7001, 5]]}, {'reply': 7599})), ('ItemCfg', {'type': 1, 'effect': [[1, 1, 1, 5]]}), ('ItemCfg', {'type': 2, 'usingEffect': [[1, 1, 1, 5]]}), ('NewsCfg', {'img': 'Mods\\X\\a.png'}),
                ('GiftEvtCfg', {'npc': [7001, 7099]}), ('GiftEvtCfg', {'item': 5099}), ('IntentCfg', {'npc': 7099}), ('PhoneMsgCfg', {'next': [2009]})):
            row = {'id': self.RIGHT[name]['id'], **wrong}
            with self.subTest(table=name, **wrong):
                self.assertEqual(set(self.named((name, row))), {(name, str(row['id'])), *([('PhoneMsgCfg', '2002')] if name == 'PhoneMsgCfg' else [])}, 'the answer nobody comes to counts too')

    def test_whatever_leads_nowhere_is_named_at_the_place_that_leads_there(self):
        self.game()
        cut_off = ('TalkCfg', '901002002', 'warn')  # the line nobody reaches any more
        for name, row, expected in (
                ('TalkCfg', {'id': 901002001, 'nextTalk': [901002099]}, [('TalkCfg', '901002001', 'bad'), cut_off]),
                ('TalkCfg', {'id': 901002001, 'nextTalk2': [901002099]}, [('TalkCfg', '901002001', 'bad'), ('TalkCfg', '901002003', 'warn')]),
                ('TalkCfg', {'id': 901002002, 'nextTalk': [901002002, 901002099]}, [('TalkCfg', '901002002', 'bad')]),
                ('TalkCfg', {'id': 901002002, 'option': [90100299]}, [('TalkCfg', '901002002', 'bad')]),
                ('OptionCfg', {'id': 90100102, 'talkId': [901001099]}, [('OptionCfg', '90100102', 'bad'), ('TalkCfg', '901001006', 'warn')]),
                ('OptionCfg', {'id': 90100102, 'talkId2': [901001099]}, [('OptionCfg', '90100102', 'bad')]),
                ('EvtCfg', {'id': 901002, 'talkId': [901002099]}, [('EvtCfg', '901002', 'bad'), ('TalkCfg', '901002001', 'warn')]),
                ('EvtCfg', {'id': 901002, 'talkId': []}, [('EvtCfg', '901002', 'warn'), ('TalkCfg', '901002001', 'warn')])):
            with self.subTest(table=name, **row):
                self.assertEqual(self.faults((name, row)), expected)

    def test_people_and_places_that_are_gone_are_named(self):
        self.game(MapCfg={5: {'id': 5}})
        self.assertEqual(self.faults(('TalkCfg', {'id': 901002002, 'roleIds': [3, 7099]})), [('TalkCfg', '901002002', 'bad')])
        self.assertEqual(self.faults(('EvtCfg', {'id': 901002, 'mapId': 6}), ('KZoneContentCfg', {'id': 1, 'role': 7099, 'cond': [[2, 100, 3]]}), ('PhoneMsgCfg', {'id': 2001, 'role': 7099, 'cond': [[2, 100, 3]]})),
                         [('EvtCfg', '901002', 'bad'), ('KZoneContentCfg', '1', 'bad'), ('PhoneMsgCfg', '2001', 'bad')])
        self.write('PersonCfg', {})
        self.assertEqual([f for f in self.found() if f[0] == 'TalkCfg'], [('TalkCfg', str(i), 'bad') for i in (901001001, 901001002, 901001005, 901001006, 901002002, 901001002)], 'the last one is the condition of a line')

    def test_lines_nobody_plays_are_counted_once(self):
        lost = {901003001: line(901003001, '甲', [901003002]), 901003002: line(901003002, '乙', [901003001]), 901003003: line(901003003, '丙', option=[90100301])}
        self.write('TalkCfg', {**self.tables['TalkCfg'], **lost, 901003004: line(901003004, '丁')})
        self.write('OptionCfg', {**self.tables['OptionCfg'], 90100301: {'id': 90100301, 'content': '去', 'talkId': [901003004]}})
        issue, = self.run_check()['issues']
        self.assertEqual((issue['level'], issue['id'], issue['count'], issue['ids']), ('warn', '901003001', 4, [901003001, 901003002, 901003003, 901003004]))
        self.write('IntentCfg', {40: {'id': 40, 'name': '早起', 'failTalk': [901003002], 'condition': [[2, 100, 3]]}})
        self.write('InteractCfg', {1: {'id': 1, 'npc': 7001, 'talkId': 901003003}})
        self.assertEqual(self.found(), [('TalkCfg', '901003002', 'bad')], 'a goal and a chat play them; the first two go round for ever')

    def test_damage_is_reported_and_the_rest_is_still_checked(self):
        self.game()
        (self.cfg / 'FishTypeCfg.json').write_text('{\n"1": {"id": 1,\n"item": [1, 1]\n"cond": []}\n}', encoding='utf-8')  # one comma is missing
        (self.cfg / 'BookCfg.json').write_text('{"1": {', encoding='utf-8')
        self.write('ItemCfg', {5001: None, 5002: '文字', 5003: {'id': 5003}})
        self.write('TalkCfg', {**self.tables['TalkCfg'], 901002002: line(901002002, '……', [901002099]), 901002009: None})
        self.write('ClubMemberCfg', {2: {'id': 2, 'attrLv': 7}, 3: {'id': 3, 'attrLv': [[1], None, {}]}})
        self.write('NewsCfg', {1202: {'id': 'x'}})
        result = self.run_check()
        self.assertEqual({(i['file'].rsplit('/', 1)[-1], i['repairable']) for i in result['issues'] if 'file' in i},
                         {('FishTypeCfg.json', True), ('BookCfg.json', False), ('ItemCfg.json', False), ('TalkCfg.json', False), ('NewsCfg.json', False)})
        self.assertEqual({(i['table'], i['id']) for i in result['issues'] if 'table' in i}, {('TalkCfg', '901002002'), ('ClubMemberCfg', '2'), ('ClubMemberCfg', '3'), ('NewsCfg', '1202')})
        self.assertEqual((result['bad'], result['warn']), (9, 0))

    def test_a_very_long_story_is_checked_whole_and_the_list_stays_short(self):
        self.game()
        self.write('TalkCfg', {901001001 + i: line(901001001 + i, f'第{i}句', [901001002 + i] if i < 7999 else []) for i in range(8000)})
        self.write('EvtCfg', {901001: event(901001, '长谈', [901001001])})
        self.write('OptionCfg', {})
        self.assertEqual(self.found(), [])
        self.write('PersonCfg', {})
        result = self.run_check()
        self.assertEqual((len(result['issues']), result['bad'], result['more']), (300, 300, True))

    # ── unsaved changes, answers that are kept ──
    def test_unsaved_changes_are_checked_as_they_stand(self):
        self.game()
        broken, whole = line(901002002, '……', [901002099]), self.tables['TalkCfg'][901002002]
        self.write('TalkCfg', {**self.tables['TalkCfg'], 901002002: broken})
        self.assertEqual(self.found(), [('TalkCfg', '901002002', 'bad')])
        self.unsaved(story={'talks': {'set': {'901002002': whole}}})
        self.assertEqual(self.found(), [], 'repaired in the window')
        self.unsaved(story={'talks': {'set': {'901002002': whole}, 'remove': ['901001006']}, 'events': {'set': {'901003': event(901003, '还没写')}}},
                     tables={'MovieCfg': {'set': {'7': {'id': 7, 'name': '远方'}}}})
        self.assertEqual(self.found(), [('OptionCfg', '90100102', 'bad'), ('MovieCfg', '7', 'bad'), ('EvtCfg', '901003', 'warn')])
        self.unsaved()
        self.assertEqual(self.found(), [('TalkCfg', '901002002', 'bad')])

    def test_the_answer_never_outlives_a_save_an_undo_or_another_program(self):
        self.game()

        def save(row):
            result = save_all.run(self.store, {'projectId': self.project.id, 'story': {'force': True, 'rows': {'talks': {'set': {str(row['id']): row}}}}}, api)
            self.assertTrue(result['ok'], result)
        whole, wrong = self.tables['TalkCfg'][901002002], [('TalkCfg', '901002002', 'bad')]
        self.assertEqual([self.found(), self.found()], [[], []])
        save({**whole, 'nextTalk': [901002099]})
        self.assertEqual([self.found(), self.found()], [wrong, wrong])
        save(whole)
        self.assertEqual(self.found(), [], 'undone and saved')
        self.write('PersonCfg', {})
        self.assertIn(('TalkCfg', '901001001', 'bad'), self.found(), 'written by another program')

    def test_a_save_in_the_middle_of_the_check_is_looked_at_again(self):
        real, turns = config_doctor.inspect, []

        def inspect(*given):
            turns.append(1)
            if len(turns) == 1:
                self.write('EvtCfg', {**self.tables['EvtCfg'], 901003: event(901003, '刚刚保存')})
                raise api.ApiError('检查期间模组发生变化。', 409, 'conflict')
            return real(*given)
        with patch.object(config_doctor, 'inspect', inspect):
            self.assertEqual(self.found(), [('EvtCfg', '901003', 'warn')])
        with patch.object(config_doctor, 'inspect', side_effect=api.ApiError('无法读取。', 403, 'file_permission')):
            self.write('EvtCfg', self.tables['EvtCfg'])
            with self.assertRaises(api.ApiError):
                self.run_check()

    # ── what a player would stumble over ──
    def told(self, *rows):
        """{(table, number): (kind, what belongs there)} of what is found with these rows laid over the story."""
        out = {}
        for name, row in rows:
            self.write(name, {**self.tables.get(name, {}), **{r['id']: {**self.tables.get(name, {}).get(r['id'], {}), **r} for n, r in rows if n == name}})
        for i in self.run_check()['issues']:
            out[i['table'], int(i['id'])] = (i.get('kind'), i.get('then'))
        for name, _ in rows:
            self.write(name, self.tables.get(name, {}))
        return out

    def test_a_break_names_the_lines_that_belong_there(self):
        lost = ('TalkCfg', 901001005)
        self.assertEqual(self.told(('OptionCfg', {'id': 90100101, 'talkId': []}), ('OptionCfg', {'id': 90100102, 'talkId2': []})), {('OptionCfg', 90100101): ('dead_option', 901001005), ('OptionCfg', 90100102): ('no_failure', None), lost: ('unreached', None)})
        self.assertEqual(self.told(('OptionCfg', {'id': 90100102, 'talkId': [], 'talkId2': [], 'effect': []}), ('TalkCfg', line(901001006, '算了。', [901001001])))[('OptionCfg', 90100102)], ('dead_option', 901001006))
        self.assertEqual(self.told(('TalkCfg', line(901001001, '你来了。')))[('TalkCfg', 901001001)], ('cut_off', 901001002))
        self.game()
        self.assertEqual(self.told(('TalkCfg', line(901001001, '你来了。', [901001099])))[('TalkCfg', 901001001)], ('gone_line', 901001002))

    def test_an_option_that_ends_the_story_while_the_others_go_on_is_pointed_out(self):
        self.assertEqual(self.told(('OptionCfg', {'id': 90100102, 'talkId': [], 'talkId2': [], 'effect': []}), ('TalkCfg', line(901001006, '算了。', roles=[])), ('OptionCfg', {'id': 90100101, 'talkId': [901001006]}), ('TalkCfg', line(901001005, '那就好。', option=[1]))).get(('OptionCfg', 90100102)), ('dead_option', 901001005))
        self.assertEqual(self.told(('OptionCfg', {'id': 90100102, 'talkId': [901001005], 'talkId2': [], 'check': [], 'effect': []}), ('OptionCfg', {'id': 90100101, 'talkId': [], 'effect': [[50, 100, 901002]]}), ('TalkCfg', {'id': 901001006, 'nextTalk': []}), ('TalkCfg', {'id': 901001005, 'nextTalk': [901001006], 'option': []})), {}, 'it hands over to another event')

    def test_lines_without_words_that_the_editor_puts_behind_its_branches_are_no_lost_dialogue(self):
        self.assertEqual(self.told(('TalkCfg', line(901001007, ''))), {})

    def test_whoever_is_on_the_telephone_is_on_the_screen_until_somebody_hangs_up(self):
        faces, call = [[0, 3002, .4, 0]], lambda *behind: [('TalkCfg', line(901001001, '喂？', [901001002], roleIds=[0], highlights=[0], screenEffect=[4007, 100, 7001])), ('TalkCfg', line(901001002, '是我。', [901001003], roles=faces, check=[[7, 1, 7001, 20]], nextTalk2=[901001004])), *behind]
        self.assertEqual(self.told(*call()), {})
        self.assertEqual(self.told(*call(('TalkCfg', line(901001003, '再见。', roleIds=[0], screenEffect=[4008], option=[90100101, 90100102])), ('TalkCfg', line(901001005, '我来了。', roles=faces, option=[1], effect=[[50, 1, 901002]])))), {('TalkCfg', 901001005): ('unseen', None)})

    def test_nothing_written_behind_a_button_is_ever_shown(self):
        self.assertEqual(self.told(('TalkCfg', line(901001005, '那就好。', [901001006], option=[1])), ('OptionCfg', {'id': 90100102, 'talkId': [901001005]}))[('TalkCfg', 901001005)], ('cut_off', 901001006))
        self.assertEqual(self.told(('TalkCfg', line(901002001, '天黑了。', roleIds=[-1], check=[[3, 2, 90100101]], nextTalk=[], nextTalk2=[901002003], option=[1])))[('TalkCfg', 901002001)][0], 'half_check')

    def test_people_who_speak_without_having_entered_are_named(self):
        other = ('PersonCfg', {'id': 7002, 'name': '陈雨', 'init': [0]})
        enters = lambda who, side: [who, 1002, 1, side, 0]
        speaks = lambda *roles, **more: ('TalkCfg', line(901002002, '一起回家。', roleIds=[7002], option=[12], roles=list(roles), **more))
        for expected, *rows in (({}, speaks()), ({}, speaks(enters(7002, 3))), ({('TalkCfg', 901002002): ('unseen', None)}, speaks(enters(7001, 1))),
                                ({}, speaks([7002, 3002, .4, 0])), ({}, ('TalkCfg', line(901002001, '天黑了。', [901002002], roleIds=[-1], roles=[[7002, 3002, .4, 0]], check=[[3, 2, 90100101]], nextTalk2=[901002003])), speaks()),  # whoever moves is there at once
                                ({('TalkCfg', 901002002): ('side', None)}, speaks(enters(7002, 800)))):
            with self.subTest(rows=rows):
                self.assertEqual(self.told(other, *rows), expected)

    def test_a_game_that_is_won_or_lost_has_words_for_both(self):
        self.assertEqual(self.told(('OptionCfg', {'id': 90100102, 'check': [], 'effect': [], 'miniGame': [21, 1, 6], 'talkId2': []}), ('TalkCfg', line(901001005, '那就好。', option=[1], effect=[[50, 1, 901002]])))[('OptionCfg', 90100102)][0], 'no_side')

    def test_every_branch_has_a_stage_of_its_own_and_ways_that_do_not_exist_have_none(self):
        comes, shakes = lambda side: [7001, 1002, 1, side, 0], [0, 3002, .4, 0]  # somebody else moves on the line: who speaks on it is not let in
        story = lambda side, last, **more: [('TalkCfg', line(901002001, '天黑了。', roles=[comes(side)], option=[90100201, 90100202], nextTalk2=[], check=[])), ('OptionCfg', {'id': 90100201, 'content': '走', 'talkId': [901002002]}), ('OptionCfg', {'id': 90100202, 'content': '留', 'talkId': [901002003]}),
                                            ('TalkCfg', line(901002002, '再见。', [901002004], roles=[[7001, 2002, 0]], option=[])), ('TalkCfg', line(901002003, '好。', [901002004], roleIds=[7001], roles=[shakes], option=[])), ('TalkCfg', line(901002004, '还有一件事。', roles=last, option=[1], **more))]
        self.assertEqual(self.told(*story(2, [], roleIds=[-1])), {}, 'she leaves in one branch and speaks in the other')
        self.assertEqual(self.told(*story(2, [shakes])), {('TalkCfg', 901002004): ('unseen', None)})
        self.assertEqual(self.told(*story(1, [shakes])), {('TalkCfg', 901002004): ('unseen', 901002002)}, 'on the left she has to be turned round, which only the branch without her may do')
        asks = lambda want: [('TalkCfg', line(901002001, '天黑了。', [901002002], roleIds=[-1], check=[[7, 1, 7001, 50]], nextTalk2=[901002003])), ('TalkCfg', line(901002002, '你来了。', [901002003], roles=[comes(2)], option=[])),
                             ('TalkCfg', line(901002003, '风很大。', [901002004], roleIds=[-1], check=[want], nextTalk2=[901002005], option=[])), ('TalkCfg', line(901002004, '走吧。', [901002005], roles=[shakes])), ('TalkCfg', line(901002005, '末', roleIds=[-1], option=[1]))]
        self.assertEqual([self.told(*asks(want)).get(('TalkCfg', 901002004)) for want in ([7, 1, 7001, 50], [7, 1, 7001, 30], [7, -1, 7001, 50])], [None, ('unseen', None), ('unseen', None)], 'whoever has 50 has met her')

    def test_a_face_nobody_has_drawn_and_the_name_the_game_starts_with_are_named(self):
        """Outside the eleven main people of the original a face needs a picture of the mod's own."""
        comes = [7001, 1002, 1, 3, 0]
        angry = ('TalkCfg', line(901002002, '一起回家。', option=[12], roles=[comes, [7001, 3000, 2]]))
        self.assertEqual(self.told(angry), {('TalkCfg', 901002002): ('one_picture', None)})
        self.assertEqual(self.told(angry, ('ModFaceCfg', {'id': 7001002, 'name': '生气', 'icon': 'role/x'})).get(('TalkCfg', 901002002)), None)
        self.assertEqual(self.told(('TalkCfg', line(901002002, '一起回家。', option=[12], roles=[comes, [7001, 3000, 0]]))), {}, 'back to the only picture there is')
        self.assertEqual(self.told(('TalkCfg', line(901002002, '白雨，回家。', option=[12]))), {('TalkCfg', 901002002): ('default_name', None)})
        self.assertEqual(self.told(('TalkCfg', line(901002002, '{0}，这是白雨出版社的书。', option=[12]))), {})

    def test_a_story_nobody_can_leave_and_a_sentence_said_twice_are_named(self):
        self.assertEqual(self.told(('TalkCfg', line(901002003, '各自回家。', [901002001], option=[])), ('TalkCfg', line(901002002, '一起回家。', [901002001], option=[]))).get(('TalkCfg', 901002002)), ('endless', 901002001))
        self.assertEqual(self.told(('TalkCfg', line(901002002, '一起回家。', [901002003])), ('TalkCfg', line(901002003, '一起回家。', option=[1]))), {('TalkCfg', 901002003): ('twice', 901002002)})
        self.assertEqual(self.told(('TalkCfg', line(901002002, '……', [901002003])), ('TalkCfg', line(901002003, '……', option=[1]))), {}, 'a silence may last')

    def test_a_choice_that_may_be_locked_altogether_is_named(self):
        rich, poor, late = [[4, 1, 1, 50]], [[4, 2, 1, 50]], [[2, 100, 30]]
        for first, second, expected in ((rich, late, {('TalkCfg', 901001003): ('all_locked', None)}), (rich, poor, {}), (rich, [], {}), ([[1, 99, 1]], [[1, 99, 2]], {})):
            with self.subTest(first=first, second=second):
                self.assertEqual(self.told(('OptionCfg', {'id': 90100101, 'precondition': first}), ('OptionCfg', {'id': 90100102, 'precondition': second})), expected)

    def test_events_that_are_complete_and_never_come_are_named(self):
        for wrong, kind in (({'rate': 0, 'type': 1, 'condition': [[2, 100, 3]]}, 'no_chance'), ({'maxcount': 0}, 'no_turn'), ({'type': 1}, 'no_condition'), ({'condition': [[7, 1, 7001, 130], [7, -1, 7001, 100]]}, 'clash'),
                            ({'condition': [[1, 12, 0, 9], [2, 3, 2008, 4]]}, 'time_clash'), ({'condition': [[4, 1, 1, 50], [4, 2, 1, 50]]}, 'clash'), ({'effect': [[1, 1, 1, 5]]}, 'event_effect')):
            with self.subTest(**wrong):
                self.assertEqual(self.told(('EvtCfg', {'id': 901001, **wrong})), {('EvtCfg', 901001): (kind, None)})
        self.assertEqual(self.told(('EvtCfg', {'id': 901001, 'condition': [[7, 1, 7001, 50], [7, -1, 7001, 100]]}), ('EvtCfg', {'id': 901002, 'rate': 0, 'maxcount': 0})), {}, 'the second one is begun by the first')
        opens = lambda ident, weight: ('EvtCfg', event(ident, f'开学{ident}', [901002001], type=0, npc=0, condition=[[2, 11, 2007, 9]], weight=weight))
        self.assertEqual(self.told(opens(901005, 10), opens(901006, 10)), {('EvtCfg', 901006): ('crowded', 901005)})
        self.assertEqual([self.told(opens(901005, a), opens(901006, b)) for a, b in ((0, 0), (-1, 10), (5, 5))], [{}, {}, {}])

    # [50, 100] on an event one meets people by was saved and never played: the game empties that queue when a round begins.
    def test_an_event_the_queue_cannot_bring_up_is_named_where_it_was_asked_for(self):
        lights = lambda kind: self.told(('TalkCfg', line(901001001, '天黑了。', option=[1], effect=[[50, 100, 901005]])), ('EvtCfg', event(901005, '后来', [901002001], type=kind, npc=7001, condition=[[2, 100, 3]])))
        self.assertEqual([lights(kind).get(('TalkCfg', 901001001)) for kind in (2, 101, 71)], [('unlit', 901005), None, None])

    def test_a_story_may_not_ask_for_messages_before_there_is_a_phone(self):
        phone, sms = [101, 1, 46], ('PhoneMsgCfg', {'id': 777001, 'role': 3, 'content': '到家了。', 'cond': [[3, 3, 901001001]]})
        waits = lambda *rows: self.told(sms, ('EvtCfg', {'id': 901002, 'condition': list(rows)}))
        self.assertEqual([waits([3, 5, 777001]), waits([1, 12, 0, 10], [3, -5, 777001]), waits([3, 5, 777001], phone)], [{('EvtCfg', 901002): ('needs_phone', None)}] * 3, 'the first that does not hold ends the question')
        self.assertEqual([waits([1, 12, 0, 10], phone, [3, 5, 777001]), self.told(sms, ('PhoneMsgCfg', {'id': 778001, 'role': 3, 'content': '在吗', 'cond': [[3, 5, 777001]]}))], [{}, {}])
        gives, asks = ('TalkCfg', {'id': 901001002, 'effect': [[23, 200, 777001]]}), ('TalkCfg', {'id': 901001002, 'check': [[3, 5, 777001]]})
        self.assertEqual([self.told(sms, gives), self.told(sms, asks)], [{('TalkCfg', 901001002): ('sends_without_phone', 777001)}, {('TalkCfg', 901001002): ('needs_phone', None)}])
        with_it = ('EvtCfg', {'id': 901001, 'condition': [phone]})
        self.assertEqual([self.told(sms, with_it, gives), self.told(sms, with_it, asks), self.told(sms, with_it, ('EvtCfg', {'id': 901002, 'condition': [[3, 1, 901001], [3, 5, 777001]]}))], [{}, {}, {}], 'whoever comes this far has a phone')

    def test_goods_messages_and_people_that_never_show_are_named(self):
        goods = {'id': 5001, 'price': 3, 'time': 2008, 'probability': 1, 'maxcount': 1}
        self.write('ItemCfg', {5001: {'id': 5001, 'name': '草莓', 'maxcount': 0}})
        self.assertEqual([(i['table'], i['put']) for i in self.run_check()['issues']], [('ItemCfg', {'maxcount': 1})])
        self.write('ItemCfg', {5001: {'id': 5001, 'name': '草莓'}})
        self.assertEqual(self.told(('ShopCfg', goods)), {})
        for wrong in ({'time': 2080}, {'probability': 0}, {'maxcount': 0}):
            self.assertEqual(list(self.told(('ShopCfg', {**goods, **wrong}))), [('ShopCfg', 5001)], wrong)
        self.assertEqual(self.told(('ShopCfg', {**goods, 'time': 2077})), {}, 'how the original marks what is not on sale')
        self.assertEqual(self.told(('ShopCfg', {**goods, 'time': 2080}), ('TalkCfg', {'id': 901001005, 'effect': [[61, 2, 5001]]})), {}, 'a story puts it on sale')
        self.game(PersonCfg={3: {'id': 3, 'name': '梁超杰', 'init': [2]}, 4: {'id': 4, 'name': '路人', 'init': [0]}}, ItemCfg={6: {'id': 6, 'name': '钥匙', 'value': -1}, 7: {'id': 7, 'name': '糖', 'value': 2}})
        self.assertEqual(list(self.told(('ShopCfg', {**goods, 'next': 5099}))), [('ShopCfg', 5001)], 'what comes after it is gone')
        gift, chat = lambda **more: ('GiftEvtCfg', {'id': 1, 'item': 7, 'npc': [3], 'talkId': [[901001001]], **more}), lambda npc: ('InteractCfg', {'id': 2, 'npc': npc, 'text': '聊天'})
        self.assertEqual([list(self.told(r)) for r in (gift(), gift(item=6), gift(npc=[4]), chat(3), chat(4))], [[], [('GiftEvtCfg', 1)], [('GiftEvtCfg', 1)], [], [('InteractCfg', 2)]], 'a gift nobody can give, a chat with somebody nobody can meet')
        self.assertEqual(list(self.told(('TalkCfg', {'id': 901001005, 'screenEffect': [4004, 5099]}))), [('TalkCfg', 901001005)], 'shown and gone'); self.game()
        sms = lambda ident, **more: ('PhoneMsgCfg', {'id': ident, 'role': 7001, 'content': '在吗', 'next': [], **more})
        self.assertEqual(self.told(sms(2001)), {('PhoneMsgCfg', 2001): ('unsent', None)})
        self.assertEqual(self.told(sms(2001), ('EvtCfg', {'id': 901001, 'condition': [[101, 1, 46]]}), ('TalkCfg', {'id': 901001005, 'effect': [[23, 200, 2001]]})), {}, 'a story sends it')
        self.assertEqual(self.told(sms(2001, next=[2002], cond=[[2, 100, 3]]), sms(2002, role=0), sms(2003)), {('PhoneMsgCfg', 2003): ('loose_message', 2002)})
        self.game()
        self.assertEqual(self.told(('PersonGrowCfg', {'id': 7001})), {})
        self.write('PersonGrowCfg', {})
        self.assertEqual([(i['table'], i['id']) for i in self.run_check()['issues']], [('PersonCfg', '7001')], 'the list of people cannot be opened')

    def test_what_waits_for_an_event_that_is_switched_off_is_named(self):
        """It can never come, and the event it waits for is not at fault."""
        rows = {'EvtCfg': (event(901003, '毕业照', [901003001], condition=[[999, 999]]), event(901004, '洗照片', [901004001], condition=[[3, 1, 901003]])), 'TalkCfg': (line(901003001, '看镜头。'), line(901004001, '照片洗好了。'))}
        for name, some in rows.items():
            self.write(name, {**self.tables[name], **{r['id']: r for r in some}})
        self.assertEqual([(i['name'], i['problem']) for i in self.run_check()['issues'] if i.get('table') == 'EvtCfg'], [('洗照片', '要等“毕业照”先发生，而该事件已停用。')])

    def test_what_a_story_puts_in_its_place_asks_for_no_moment_of_its_own(self):
        self.game()
        does = lambda *effect: ('TalkCfg', {'id': 901001005, 'effect': [list(effect)]})
        old, new = ('ActionCfg', {'id': 61, 'name': '看晚霞', 'map': 5, 'beginTime': [2007, 9]}), ('ActionCfg', {'id': 62, 'name': '和她看晚霞'})
        self.assertEqual(list(self.told(old, new)), [('ActionCfg', 62)])
        self.assertEqual([self.told(old, new, does(40, 5, 62, 61)), list(self.told(old, new, does(40, 10, 62, 3))), self.told(old, ('ActionCfg', {**new[1], 'map': 5}), does(40, 10, 62, 3))], [{}, [('ActionCfg', 62)], {}], 'it stands where the one it replaces stood')
        note = lambda **more: ('KZoneMessageBoardCfg', {'id': 75, 'roles': [7001, 0], 'content': '踩踩', 'cond': [[3, 1, 901003]], **more})
        late = [('EvtCfg', event(901003, '后来', [901003001], condition=[[2, 0, 33]])), ('TalkCfg', line(901003001, '后来。'))]
        self.assertEqual([list(self.told(*late, note(**n))) for n in ({'round': 30}, {}, {'round': 33}, {'round': 40})], [[('KZoneMessageBoardCfg', 75)]] * 2 + [[]] * 2, 'the event comes in round 33')
        self.assertEqual(self.told(*late, note(cond=[]), does(23, 2, 75)), {})
        news = lambda at: ('NewsCfg', {'id': at * 100 + 1, 'round': at, 'big': '头条', 'cond': [[3, 1, 901003]]})
        self.assertEqual([list(self.told(*late, news(at))) for at in (30, 34)], [[('NewsCfg', 3001)], []], 'a piece of news looks at its condition in its own round only')
        reply = lambda **more: {'id': 76, 'roles': [0, 0], 'content': '回踩', 'reply': 75, 'round': 33, 'cond': [[999, 1000]], **more}
        self.assertEqual([[k[1] for k in self.told(*late, note(round=33), ('KZoneMessageBoardCfg', reply(**r)))] for r in ({}, {'roles': [0, 7001]}, {'round': 32})], [[], [76], [76]], 'in another guestbook, or before there is anything to answer')
        # The round of an entry is one, that of the event is not: whoever wants it right after the event has a line send it.
        open_ = [('EvtCfg', event(901003, '后来', [901003001], condition=[[2, 100, 33], [2, -100, 40]])), late[1]]
        self.assertEqual([list(self.told(*open_, note(round=at))) for at in (33, 36, 40)], [[('KZoneMessageBoardCfg', 75)]] * 3); self.assertEqual(self.told(*open_, note(round=36), does(23, 2, 75)), {})
        # What takes the place of an action comes when that has been done often enough, not on a date.
        after = lambda **more: self.told(('ActionCfg', {**old[1], 'needExp': 5, 'next': 62}), ('ActionCfg', {**new[1], 'map': 5, **more}))
        self.assertEqual([after(), after(beginTime=[2077, 1]), after(beginTime=[2008, 9])], [{}, {}, {('ActionCfg', 62): (None, None)}])
        read = lambda *cond: self.told(('ItemCfg', {'id': 5001, 'type': 1, 'btn': '拆开'}), ('EvtCfg', event(901003, '信', [901003001], type=62, npc=5001, condition=[list(c) for c in cond])), late[1])
        self.assertEqual([list(read()), list(read([3, 1, 901002])), list(read([1, 12, 0, 12]))], [[], [], [('EvtCfg', 901003)]], 'the letter is gone whenever it is opened')
        thing = lambda *effect: self.told(('ItemCfg', {'id': 5001, 'type': 1, 'usingEffect': list(effect)}))
        self.assertEqual([thing([1, 1, 1, 5]), thing([1, 1, 1, 5], [60, -1, 5001, 1])], [{}, {('ItemCfg', 5001): (None, None)}], 'the game takes away what is used')

    def test_doing_a_thing_often_and_seldom_cannot_both_be_asked_for(self):
        self.game()
        asks = lambda *cond: self.told(('ActionCfg', {'id': 61, 'name': '看晚霞', 'map': 5, 'beginTime': [2007, 9]}), ('EvtCfg', {'id': 901001, 'condition': [list(c) for c in cond]}))
        self.assertEqual([asks([12, 1, 61, 5], [12, -1, 61, n]) for n in (4, 5)], [{('EvtCfg', 901001): ('clash', None)}, {}])

    def test_a_missing_file_is_named_with_the_one_that_is_nearly_called_that(self):
        way = 'Mods\\' + self.project.package + '\\Textures\\Bg\\'
        (self.project.path / 'Textures/Bg').mkdir(parents=True, exist_ok=True)
        (self.project.path / 'Textures/Bg/天台_黄昏.png').write_bytes(b'picture')
        for url, files in ((way + '天台黄昏.png', ['Textures/Bg/天台_黄昏.png']), (way + '天台_黄昏.jpg', ['Textures/Bg/天台_黄昏.png']), ('天台_黄昏.png', ['Textures/Bg/天台_黄昏.png']), (way + '操场.png', None)):
            self.write('BgCfg', {7201: {'id': 7201, 'name': '天台', 'url': url}})
            issue, = self.run_check()['issues']
            self.assertEqual((issue['id'], issue['kind'], issue.get('files')), ('7201', 'file', files), url)

    # ── known gaps ──
    def test_without_the_game_original_content_is_not_called_missing(self):
        self.assertEqual(self.faults(('TalkCfg', line(901002002, '好久不见。', [720001001], roleIds=[3])), ('TalkCfg', line(901002003, '你好。', option=[72000101]))), [])

    def test_an_event_with_an_odd_type_does_not_stop_the_check(self):
        self.game()
        for odd in ('文字', [1], {'a': 1}):
            with self.subTest(type=odd):
                self.assertIn(('TalkCfg', '901002002'), self.named(('EvtCfg', event(901003, '丙', type=odd)), ('TalkCfg', {'id': 901002002, 'nextTalk': [901002099]})))

    def test_a_damaged_ending_table_does_not_stop_the_check(self):
        self.game()
        (self.cfg / 'EndingOptionCfg.json').write_text('{"1": {', encoding='utf-8')
        self.assertIn(('TalkCfg', '901002002'), self.named(('EndingPartCfg', self.RIGHT['EndingPartCfg']), ('TalkCfg', {'id': 901002002, 'nextTalk': [901002099]})))

    def test_missing_pictures_backgrounds_and_sounds_are_named(self):
        self.game(BgCfg={100: {'id': 100, 'url': 'bg/a'}}, CGCfg={200: {'id': 200}}, AudioCfg={300: {'id': 300}})
        gone = 'Mods\\' + self.project.package + '\\Textures\\Bg\\gone.png'
        for name, row in (('TalkCfg', {'id': 901002002, 'bg': 7299}), ('TalkCfg', {'id': 901002002, 'screenEffect': [4015, 7499]}), ('TalkCfg', {'id': 901002002, 'audio': 7399}),
                          ('BgCfg', {'id': 7201, 'name': '教室', 'url': gone}), ('CGCfg', {'id': 7401, 'name': '合影', 'urls': [gone]}), ('PersonCfg', {'id': 7001, 'url': [gone]})):
            with self.subTest(table=name, **row):
                self.assertIn((name, str(row['id'])), self.named((name, row)))

    def test_missing_people_on_stage_and_in_events_are_named(self):
        self.game()
        for name, row in (('TalkCfg', {'id': 901002002, 'roles': [[7099, 1, 1, 1]]}), ('EvtCfg', {'id': 901001, 'npc': 7099}), ('InteractCfg', {'id': 1, 'npc': 7099, 'talkId': 901002001})):
            with self.subTest(table=name):
                self.assertIn((name, str(row['id'])), self.named((name, row)))

    def test_an_event_of_somebody_one_cannot_meet_is_named(self):
        self.assertEqual(self.named(('PersonCfg', {'id': 7001, 'init': []})), [('EvtCfg', '901001')])
        for social in (2, 3, 4):
            self.assertEqual(self.named(('PersonCfg', {'id': 7001, 'init': [social]})), [])
        self.assertEqual(self.named(('PersonCfg', {'id': 7001, 'init': []}), ('EvtCfg', {'id': 901001, 'type': 1, 'condition': [[2, 100, 3]]})), [], 'a button needs nobody to meet')

    def test_options_the_game_never_reaches_are_named(self):
        self.assertEqual(self.named(('TalkCfg', {'id': 901001003, 'content': ' '})), [('TalkCfg', '901001003')])
        self.assertEqual(self.named(('TalkCfg', {'id': 901001003, 'roles': [[0, 5001, 3]]})), [('TalkCfg', '901001003')])
        self.assertIn(('TalkCfg', '901002001'), self.named(('TalkCfg', {'id': 901002001, 'nextTalk': []})))

    def test_a_condition_that_can_never_be_true_is_named(self):
        self.game()
        for never in ([[2, 100, 30], [2, -100, 10]], [[3, 1, 901002], [3, -1, 901002]], [[3, 1, 901001]]):
            with self.subTest(condition=never):
                self.assertIn(('EvtCfg', '901001'), self.named(('EvtCfg', {'id': 901001, 'condition': never})))

    def test_a_topic_with_a_place_and_a_call_without_the_protagonist_are_named(self):
        self.assertEqual(self.faults(('EvtCfg', {'id': 901001, 'type': 22, 'mapId': 5})), [('EvtCfg', '901001', 'bad')])
        call = ('EvtCfg', {'id': 901001, 'type': 71, 'condition': [[2, 100, 3]]})
        self.assertEqual(self.faults(call, ('TalkCfg', {'id': 901001001, 'roleIds': [7001]})), [('EvtCfg', '901001', 'warn')])
        self.assertEqual(self.faults(call, ('TalkCfg', {'id': 901001001, 'roleIds': [7001], 'highlights': [0]})), [])

    def test_a_fraction_in_a_whole_number_field_is_named(self):
        self.assertEqual(self.named(('ItemCfg', {'id': 5, 'name': '橡皮', 'desc': '一块橡皮', 'icon': 'a', 'price': 2.5, 'type': 1.5}), ('EvtCfg', {'id': 901001, 'type': 1, 'condition': [[1, 20, 2]], 'rate': .5, 'npc': 7001.0})), [('EvtCfg', '901001'), ('ItemCfg', '5')])

    def test_a_condition_or_an_effect_that_names_something_gone_is_named(self):
        self.game(ItemCfg={10: {'id': 10}})
        for name, row in (('EvtCfg', {'id': 901002, 'condition': [[3, 1, 909999]]}), ('EvtCfg', {'id': 901002, 'condition': [[3, 2, 90999901]]}), ('TalkCfg', {'id': 901001005, 'effect': [[50, 1, 909999]]}),
                          ('TalkCfg', {'id': 901001005, 'effect': [[60, 1, 5099, 1]]}), ('OptionCfg', {'id': 90100101, 'nextEvtId': 909999})):
            with self.subTest(table=name, **row):
                self.assertIn((name, str(row['id'])), self.named((name, row)))

    def test_a_goal_that_would_give_no_reward_is_named(self):
        for talk, bad in ([], False), ([0], True):
            found = self.faults(('IntentCfg', {'id': 40, 'name': '早起', 'npc': 7001, 'finishTalk': talk, 'finishType': 0, 'condition': [[2, 100, 3]]}))
            self.assertEqual(found, [('IntentCfg', '40', 'bad')] if bad else [])

    def test_a_goal_a_gift_or_a_chat_that_plays_a_missing_line_is_named(self):
        self.game()
        gone = 909999001
        for name, row in (('IntentCfg', {'id': 40, 'npc': 7001, 'finishTalk': [gone]}), ('GiftEvtCfg', {'id': 1, 'npc': [7001], 'talkId': [[gone]]}), ('InteractCfg', {'id': 1, 'npc': 7001, 'talkId': gone}),
                          ('ItemCfg', {'id': 5001, 'talkId': gone}), ('CGCfg', {'id': 7401, 'startTalks': [gone]})):
            with self.subTest(table=name):
                self.assertIn((name, str(row['id'])), self.named((name, row)))

    def test_a_line_that_only_a_condition_names_is_still_played_by_nobody(self):
        self.assertIn(('TalkCfg', '901003001'), self.named(('TalkCfg', line(901003001, '没人听见。')), ('EvtCfg', {'id': 901002, 'condition': [[3, 3, 901003001]]})))

    def test_an_event_that_opens_with_options_is_not_mentioned(self):
        self.assertEqual(self.faults(('EvtCfg', event(901003, '岔路', options=[90100301])), ('OptionCfg', {'id': 90100301, 'content': '左', 'talkId': [901003001]}), ('TalkCfg', line(901003001, '走左边。', option=[1]))), [])

    def test_rewritten_original_lines_are_no_problem_in_a_large_mod_either(self):
        self.game(talks={1001001: line(1001001, '原版一', roleIds=[3])}, EvtCfg={1001: event(1001, '原版事件', [1001001])})
        long = {901003001 + i: line(901003001 + i, f'第{i}句', [901003002 + i] if i < 399 else []) for i in range(400)}
        self.write('EvtCfg', {**self.tables['EvtCfg'], 901003: event(901003, '长谈', [901003001])})
        self.write('TalkCfg', {**self.tables['TalkCfg'], **long, 1001001: line(1001001, '改写的原版一', roleIds=[3])})
        self.assertEqual(self.found(), [])

    def test_unsaved_ending_parts_are_checked_as_they_stand(self):
        never, right = {**self.RIGHT['EndingPartCfg'], 'step': 1}, self.RIGHT['EndingPartCfg']
        self.write('EndingPartCfg', {901: never})
        self.unsaved(tables={'EndingPartCfg': {'set': {'901': right}}})
        self.assertEqual(self.found(), [], 'repaired in the window')
        self.write('EndingPartCfg', {901: right})
        self.unsaved(tables={'EndingPartCfg': {'set': {'901': never}}})
        self.assertEqual(self.found(), [('EndingPartCfg', '901', 'warn')])

    def test_checking_again_sees_a_picture_that_was_added(self):
        self.write('BgCfg', {7201: {'id': 7201, 'name': '教室', 'url': 'Mods\\STUDIO_OLD\\Textures\\Bg\\room.png'}})
        before = self.found()
        (self.project.path / 'Textures/Bg/room.png').write_bytes(b'picture')
        after = self.found()
        mod_check._cache.clear()
        self.assertEqual((before, after), ([], self.found()))

    def test_the_assistant_hears_what_the_overview_shows(self):
        import studio_author
        author = studio_author.Author.__new__(studio_author.Author)
        author.store, author.unsaved = self.store, {}
        self.write('MovieCfg', {7: {'id': 7, 'name': '远方'}})
        self.assertEqual(self.found(), [('MovieCfg', '7', 'bad')])
        for told in (author.check(self.project.id), author.overview(self.project.id)):
            self.assertIn(('MovieCfg', '7'), [(p.get('table'), str(p.get('id'))) for p in told['problems']])


if __name__ == '__main__':
    unittest.main()
