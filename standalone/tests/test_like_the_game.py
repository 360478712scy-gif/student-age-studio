"""Checks and batch changes against the game: what it plays is not called broken, and what it never plays is named."""
import isolate  # noqa: F401  first of all
import unittest

import test_mod_check
from test_bench_pages import event, line
from test_mod_check import Check

import mod_check


class Game(Check):
    def kinds(self, *rows):
        return {(table, ident): kind for (table, ident), (kind, _) in self.told(*rows).items()}

    def test_a_second_message_needs_an_answer_in_between(self):
        first = {'id': 7001001, 'role': 7001, 'content': '在吗', 'next': [7001002], 'cond': [[2, 100, 3]]}
        said, answer = ({'id': 7001002, 'role': who, 'content': '有事找你', 'next': [], 'cond': []} for who in (7001, 0))
        self.tables['PhoneMsgCfg'] = {}
        self.assertEqual(self.kinds(('PhoneMsgCfg', first), ('PhoneMsgCfg', said)), {('PhoneMsgCfg', 7001001): 'no_answer'})
        self.assertEqual(self.kinds(('PhoneMsgCfg', first), ('PhoneMsgCfg', answer)), {})
        self.assertEqual(self.kinds(('PhoneMsgCfg', {**answer, 'id': 7001005, 'role': 7001, 'cond': [[2, 100, 3]]})), {('PhoneMsgCfg', 7001005): 'misnumbered'})

    def test_an_answer_in_a_guestbook_comes_behind_its_entry(self):
        entry = lambda ident, **more: {'id': ident, 'roles': [7001, 7001], 'content': '踩踩', 'isPrivate': 0, 'round': 34, 'reply': 0, 'cond': [[999, 1000]], **more}
        self.tables['KZoneMessageBoardCfg'] = {}
        board = lambda *rows: [f for f in self.faults(*(('KZoneMessageBoardCfg', r) for r in rows)) if f[0] == 'KZoneMessageBoardCfg']
        self.assertEqual(board(entry(1500010), entry(1500011, reply=1500010)), [])
        self.assertEqual(board(entry(1500010), entry(1500009, reply=1500010)), [('KZoneMessageBoardCfg', '1500009', 'bad')])
        self.assertEqual(board(entry(1500010), entry(1500009, reply=1500010, round=40)), [], 'what was there in an earlier round is found')
        self.assertEqual(board(entry(1500010, round=0), entry(1500009, reply=1500010, round=5))[0][1:], ('1500009', 'bad'), 'everything up to the day it opens comes at once')

    def test_one_of_two_choices_that_cover_everything_is_always_open(self):
        for a, b, locked in (([52, 2, 1, 7001], [52, 2, -1, 7001], False), ([52, 1, 1], [52, 1, -1], False), ([1, 12, 1, 7], [1, 12, -1, 6], False), ([2, 100, 30], [2, -100, 30], False), ([1, 12, 1, 8], [1, 12, -1, 6], True), ([15, 1, 40], [15, -1, 40], True), ([3, 1, 5], [3, -1, 5], False)):
            with self.subTest(a=a, b=b):
                self.assertEqual(not mod_check._against(a, b), locked)

    def test_a_kind_that_no_queue_plays_is_named(self):
        for kind, fine in ((3, False), (2, False), (0, True), (101, True)):
            with self.subTest(kind=kind):
                got = self.kinds(('EvtCfg', event(901003, '后来', [901003001], type=kind, condition=[[2, 100, 3]])), ('TalkCfg', line(901003001, '好。', option=[1])), ('TalkCfg', line(901001004, '抱歉。', effect=[[50, 100, 901003]])))
                self.assertEqual(('TalkCfg', 901001004) not in got, fine, got)

    def test_what_is_shown_at_once_is_not_asked(self):
        clash = [[7, 1, 7001, 50], [7, -1, 7001, 20]]
        row = event(901002, '傍晚', [901002001], type=0, npc=0, condition=clash)
        self.assertNotIn(('EvtCfg', 901002), self.kinds(('EvtCfg', row)))
        self.assertEqual(self.kinds(('EvtCfg', {**row, 'id': 901003, 'talkId': [901003001]}), ('TalkCfg', line(901003001, '好。', option=[1])))['EvtCfg', 901003], 'clash')

    def test_a_silent_line_at_the_end_with_nothing_but_the_closing_button_is_fine(self):
        closing, real = {'id': 90100109, 'content': '确定', 'talkId': [], 'effect': []}, {'id': 90100109, 'content': '回家', 'talkId': [901001005], 'effect': []}
        for option, fine in (closing, True), (real, False):
            got = self.kinds(('TalkCfg', line(901001004, '抱歉。', [901001009], roleIds=[0])), ('TalkCfg', line(901001009, '', option=[90100109])), ('OptionCfg', option))
            self.assertEqual(('TalkCfg', 901001009) not in got, fine, got)


for name in [n for n in vars(Check) if n.startswith('test_')]:
    setattr(Game, name, None)  # only what is written here
del Check
if __name__ == '__main__':
    unittest.main()
