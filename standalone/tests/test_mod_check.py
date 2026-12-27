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
        'PersonCfg': {7001: {'id': 7001, 'name': '林晓', 'init': [2]}},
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
        'InteractCfg': {'id': 1, 'npc': 7001, 'talkId': 5000001}, 'ItemCfg': {'id': 5001, 'name': '草莓', 'talkId': 5000002}, 'GiftEvtCfg': {'id': 1, 'item': 5001, 'npc': [7001], 'talkId': [[5000003, 5000004]]},
        'IntentCfg': {'id': 40, 'name': '早起', 'npc': 7001, 'finishTalk': [5000005]}, 'PhoneMsgCfg': {'id': 2001, 'role': 7001, 'content': '在吗', 'next': [2002]}}

    def everything(self):
        """One right row of every kind that has a rule of its own, and lines that only these rows play."""
        self.game(PersonAttrCfg={1: {'id': 1, 'name': '智力'}}, NewsCfg={1201: {'id': 1201}}, NegotiationBuffCfg={1: {'id': 1}, 2: {'id': 2}}, MinigameActionCfg={501: {'id': 501}}, TextCfg={12: {'id': 12, 'text': '获得{0}'}})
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
                ('GiftEvtCfg', {'npc': [7001, 7099]}), ('GiftEvtCfg', {'item': 5099}), ('IntentCfg', {'npc': 7099}), ('PhoneMsgCfg', {'next': [2009]})):
            row = {'id': self.RIGHT[name]['id'], **wrong}
            with self.subTest(table=name, **wrong):
                self.assertEqual(set(self.named((name, row))), {(name, str(row['id']))})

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
        self.assertEqual(self.faults(('EvtCfg', {'id': 901002, 'mapId': 6}), ('KZoneContentCfg', {'id': 1, 'role': 7099}), ('PhoneMsgCfg', {'id': 2001, 'role': 7099})),
                         [('EvtCfg', '901002', 'bad'), ('KZoneContentCfg', '1', 'bad'), ('PhoneMsgCfg', '2001', 'bad')])
        self.write('PersonCfg', {})
        self.assertEqual([f for f in self.found() if f[0] == 'TalkCfg'], [('TalkCfg', str(i), 'bad') for i in (901001001, 901001002, 901001005, 901001006, 901002002, 901001002)], 'the last one is the condition of a line')

    def test_lines_nobody_plays_are_counted_once(self):
        lost = {901003001: line(901003001, '甲', [901003002]), 901003002: line(901003002, '乙', [901003001]), 901003003: line(901003003, '丙', option=[90100301])}
        self.write('TalkCfg', {**self.tables['TalkCfg'], **lost, 901003004: line(901003004, '丁')})
        self.write('OptionCfg', {**self.tables['OptionCfg'], 90100301: {'id': 90100301, 'content': '去', 'talkId': [901003004]}})
        issue, = self.run_check()['issues']
        self.assertEqual((issue['level'], issue['id'], issue['count'], issue['ids']), ('warn', '901003001', 4, [901003001, 901003002, 901003003, 901003004]))
        self.write('IntentCfg', {40: {'id': 40, 'name': '早起', 'failTalk': [901003002]}})
        self.write('InteractCfg', {1: {'id': 1, 'npc': 7001, 'talkId': 901003003}})
        self.assertEqual(self.found(), [], 'a goal and a chat play them')

    def test_damage_is_reported_and_the_rest_is_still_checked(self):
        self.game()
        (self.cfg / 'ShopCfg.json').write_text('{\n"1": {"id": 1,\n"item": [1, 1]\n"cond": []}\n}', encoding='utf-8')  # one comma is missing
        (self.cfg / 'BookCfg.json').write_text('{"1": {', encoding='utf-8')
        self.write('ItemCfg', {5001: None, 5002: '文字', 5003: {'id': 5003}})
        self.write('TalkCfg', {**self.tables['TalkCfg'], 901002002: line(901002002, '……', [901002099]), 901002009: None})
        self.write('ClubMemberCfg', {2: {'id': 2, 'attrLv': 7}, 3: {'id': 3, 'attrLv': [[1], None, {}]}})
        self.write('NewsCfg', {1202: {'id': 'x'}})
        result = self.run_check()
        self.assertEqual({(i['file'].rsplit('/', 1)[-1], i['repairable']) for i in result['issues'] if 'file' in i},
                         {('ShopCfg.json', True), ('BookCfg.json', False), ('ItemCfg.json', False), ('TalkCfg.json', False), ('NewsCfg.json', False)})
        self.assertEqual({(i['table'], i['id']) for i in result['issues'] if 'table' in i}, {('TalkCfg', '901002002'), ('ClubMemberCfg', '2'), ('ClubMemberCfg', '3'), ('NewsCfg', '1202')})
        self.assertEqual((result['bad'], result['warn']), (9, 0))

    def test_a_very_long_story_is_checked_whole_and_the_list_stays_short(self):
        self.game()
        self.write('TalkCfg', {901001001 + i: line(901001001 + i, f'第{i}句', [901001001 + (i + 1) % 8000]) for i in range(8000)})
        self.write('EvtCfg', {901001: event(901001, '绕圈', [901001001])})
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
        self.assertEqual(self.named(('PersonCfg', {'id': 7001, 'init': []}), ('EvtCfg', {'id': 901001, 'type': 1})), [], 'a button needs nobody to meet')

    def test_options_the_game_never_reaches_are_named(self):
        self.assertEqual(self.named(('TalkCfg', {'id': 901001003, 'content': ' '})), [('TalkCfg', '901001003')])
        self.assertEqual(self.named(('TalkCfg', {'id': 901001003, 'roles': [[0, 5001, 3]]})), [('TalkCfg', '901001003')])
        self.assertIn(('TalkCfg', '901002001'), self.named(('TalkCfg', {'id': 901002001, 'nextTalk': []})))

    def test_a_condition_that_can_never_be_true_is_named(self):
        self.game()
        for never in ([[2, 100, 30], [2, -100, 10]], [[3, 1, 901001], [3, -1, 901001]], [[3, 1, 901002]]):
            with self.subTest(condition=never):
                self.assertIn(('EvtCfg', '901002'), self.named(('EvtCfg', {'id': 901002, 'condition': never})))

    def test_a_topic_with_a_place_and_a_call_without_the_protagonist_are_named(self):
        self.assertEqual(self.faults(('EvtCfg', {'id': 901001, 'type': 22, 'mapId': 5})), [('EvtCfg', '901001', 'bad')])
        call = ('EvtCfg', {'id': 901001, 'type': 71})
        self.assertEqual(self.faults(call, ('TalkCfg', {'id': 901001001, 'roleIds': [7001]})), [('EvtCfg', '901001', 'warn')])
        self.assertEqual(self.faults(call, ('TalkCfg', {'id': 901001001, 'roleIds': [7001], 'highlights': [0]})), [])

    def test_a_fraction_in_a_whole_number_field_is_named(self):
        self.assertEqual(self.named(('ItemCfg', {'id': 5, 'name': '橡皮', 'desc': '一块橡皮', 'icon': 'a', 'price': 2.5, 'type': 1.5}), ('EvtCfg', {'id': 901001, 'rate': .5, 'npc': 7001.0})), [('EvtCfg', '901001'), ('ItemCfg', '5')])

    def test_a_condition_or_an_effect_that_names_something_gone_is_named(self):
        self.game(ItemCfg={10: {'id': 10}})
        for name, row in (('EvtCfg', {'id': 901002, 'condition': [[3, 1, 909999]]}), ('EvtCfg', {'id': 901002, 'condition': [[3, 2, 90999901]]}), ('TalkCfg', {'id': 901001005, 'effect': [[50, 1, 909999]]}),
                          ('TalkCfg', {'id': 901001005, 'effect': [[60, 1, 5099, 1]]}), ('OptionCfg', {'id': 90100101, 'nextEvtId': 909999})):
            with self.subTest(table=name, **row):
                self.assertIn((name, str(row['id'])), self.named((name, row)))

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
