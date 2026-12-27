"""What the assistant keeps for good: rules only in the author's own words, habits summed up now and then, both told at the
right moment, to the right mod, never twice, and always the author's to change, switch off, delete and bring back."""
import io
import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from test_assistant import Assisted
import assistant
import assistant_links as links
import assistant_memory as memory
import assistant_rules

RULE, SAID = '台词每句不超过二十个字', '以后台词每句别超过二十个字'


class Remembering(Assisted):
    def remember(self, text, said=None, kind='rule', scope='all', **more):
        return self.call('remember', kind=kind, text=text, scope=scope, **({} if said is None else {'said': said}), **more)

    def rule(self, said=SAID, text=None, **more):
        """The author lays down a rule and the assistant keeps it at once."""
        kept = []
        self.answer(lambda: kept.append(self.remember(text or said, said, **more)), said + '。')
        return kept[0]

    def change(self, action, **given):
        """What the settings page and the card in the conversation send."""
        return self.helper.memory.change({'action': action, 'project': self.project.id, **given})

    def rows(self):
        return self.helper.memory.state(self.project.id)['rows']

    def texts(self):
        return [r['text'] for r in self.rows()]

    def cards(self):
        return [{k: v for k, v in i.items() if k != 'k'} for i in self.session.data['items'] if i['k'] == 'memory']

    def say(self, text='好', **given):
        """One message. Returns what travelled in front of it."""
        self.answer(text=text, **given)
        return self.told[-1].removesuffix(text)

    @property
    def path(self):
        return self.helper.root / 'memory.json'


class Keeping(Remembering):
    def test_a_rule_is_only_taken_from_what_the_author_said_in_this_conversation(self):
        def work():
            for said in (None, '', '台词必须简短', '以后', '。。。'):
                self.assertEqual(self.remember(RULE, said).get('code'), 'not_said', said)
            self.assertEqual(self.rows(), [])
            self.assertIn('id', self.remember(RULE, '以后台词，每句别超过 “二十个字”！'), 'marks and blanks do not matter')
        self.answer(work, '这句太长了。以后台词每句别超过二十个字，先把这一句改短。')
        row, = self.rows()
        self.assertEqual((row['kind'], row['text'], row['said'], row['scope'], row['on']), ('rule', RULE, '以后台词，每句别超过 “二十个字”！', 'all', True))
        self.assertEqual(self.cards(), [{'id': row['id'], 'kind': 'rule', 'text': RULE, 'scope': 'all', 'gone': False}])
        self.begin()
        self.answer(lambda: self.assertEqual(self.remember('台词不用感叹号', SAID)['code'], 'not_said'), '改一下这句')

    def test_a_short_message_and_a_typed_answer_are_the_authors_words_too(self):
        self.answer(lambda: self.assertIn('id', self.remember('回复尽量简短', '说短点')), '说短点。')
        self.reply = '选项一律只给两个'
        def work():
            self.call('ask_user', question='选项的数量', options=['两个', '三个'])
            self.assertIn('id', self.remember('选项只给两个', '选项一律只给两个'))
        self.answer(work, '补全选项')
        self.assertEqual(self.texts(), ['回复尽量简短', '选项只给两个'])

    def test_a_habit_needs_no_quote_and_an_invented_one_is_not_kept(self):
        self.answer(lambda: self.assertIn('id', self.remember('配乐多用钢琴曲', '作者喜欢钢琴', kind='habit')), '换一首钢琴曲')
        self.assertEqual([(r['kind'], r['said']) for r in self.rows()], [('habit', '')])
        self.assertEqual(self.cards()[0]['kind'], 'habit')

    def test_discussing_only_still_keeps_rules_and_nobody_is_asked(self):
        for mode in ('read', 'ask'):
            before = self.mod()
            self.begin(mode)
            self.assertIn('id', self.rule(f'以后在{mode}模式下只说结论'))
            self.assertEqual((self.mod(), self.questions), (before, []))

    def test_a_call_that_comes_after_the_answer_keeps_nothing(self):
        self.answer(text=SAID)
        self.assertEqual(self.remember(RULE, SAID)['code'], 'not_allowed')
        self.answer(lambda: self.helper.stop(self.session.id) and self.assertEqual(self.remember(RULE, SAID)['code'], 'not_allowed'), SAID)
        self.assertEqual((self.rows(), self.cards()), ([], []))

    def test_what_cannot_be_kept_is_refused_with_a_reason(self):
        def work():
            self.assertIn('kind', self.remember(RULE, SAID, kind='note')['error'])
            for text in ('。', '很长' * 101):
                self.assertIn('一句话', self.remember(text, SAID)['error'])
            self.assertIn('id', self.remember('台词\n每句 不超过二十个字', SAID))
        self.answer(work, SAID)
        self.assertEqual(self.texts(), ['台词 每句 不超过二十个字'])


class Doubles(Remembering):
    def test_the_same_thing_is_kept_once(self):
        first = self.rule(text=RULE)['id']
        self.assertEqual(self.rule(text=RULE + '。')['id'], first)
        self.answer(lambda: self.assertEqual(self.remember(RULE, kind='habit')['id'], first, 'a rule covers the habit'))
        self.assertEqual((self.texts(), len(self.cards())), ([RULE], 1))
        with self.assertRaises(self.helper.api.ApiError):
            self.change('add', text=RULE)
        self.rule('以后不要用“……”')
        self.rule('以后不要用“～”')
        self.assertEqual(self.texts()[1:], ['以后不要用“……”', '以后不要用“～”'], 'a mark inside the text is part of it')

    def test_a_rule_for_every_mod_takes_the_place_of_the_one_for_this_mod(self):
        self.rule(text=RULE, scope='mod')
        self.rule(text=RULE)
        self.assertEqual([(r['text'], r['scope']) for r in self.rows()], [(RULE, 'all')])
        self.assertIn('没有重复', self.rule(text=RULE, scope='mod')['answer'])

    def test_two_mods_may_have_the_same_rule_each(self):
        self.rule(text=RULE, scope='mod')
        self.session = self.helper.create({'project': self.store.create('别的模组')['id'], 'link': 'tool'})
        self.rule(text=RULE, scope='mod')
        self.assertEqual([(r['text'], r['projectName']) for r in self.rows()], [(RULE, '测试模组'), (RULE, '别的模组')])

    def test_a_habit_in_the_same_words_never_pushes_a_rule_out(self):
        self.rule(text=RULE, scope='mod')
        def work():
            self.assertIn('id', self.remember(RULE, kind='habit'), 'for the other mods')
            other = self.remember('旁白用短句', kind='habit')['id']
            self.assertIn('没有重复', self.remember(RULE, kind='habit', replace=other)['answer'])
        self.answer(work)
        self.assertEqual([(r['kind'], r['text'], r['scope']) for r in self.rows()], [('rule', RULE, self.project.id), ('habit', RULE, 'all')])

    def test_a_habit_the_author_insists_on_becomes_a_rule(self):
        self.answer(lambda: self.remember(RULE, kind='habit'))
        self.rule(text=RULE)
        self.assertEqual([(r['kind'], r['text']) for r in self.rows()], [('rule', RULE)])
        self.assertEqual([c['gone'] for c in self.cards()], [True, False])

    def test_a_rule_that_was_switched_off_counts_again_when_it_is_said_again(self):
        self.change('toggle', id=self.rule(text=RULE)['id'], on=False)
        self.answer(lambda: self.assertIn('由作者停用', self.remember(RULE, kind='habit')['answer']))
        self.rule(text=RULE)
        self.assertEqual([r['on'] for r in self.rows()], [True])

    def test_another_wording_replaces_the_old_one_and_an_undo_brings_it_back(self):
        old = self.rule(text=RULE)['id']
        new = self.rule('以后每句可以写到三十个字', '台词每句不超过三十个字', replace=f'〔{old}〕')['id']
        self.assertEqual((self.texts(), [c['gone'] for c in self.cards()]), (['台词每句不超过三十个字'], [True, False]))
        self.change('delete', id=new)
        self.assertEqual((self.texts(), [c['gone'] for c in self.cards()]), ([RULE], [False, True]))
        self.change('restore', id=new)
        self.assertEqual(self.texts(), ['台词每句不超过三十个字'], 'never both')
        self.change('restore', id=old)
        self.assertEqual(self.texts(), [RULE])
        self.change('restore', id=new)
        self.change('delete', id=new, only=True)
        self.assertEqual(self.texts(), [], 'the settings page deletes exactly one')

    def test_a_rule_that_was_deleted_and_brought_back_can_be_replaced_and_brought_back_again(self):
        old = self.rule(text=RULE)['id']
        self.change('delete', id=old)
        self.change('restore', id=old)
        new = self.rule('以后每句可以写到三十个字', '台词每句不超过三十个字', replace=old)['id']
        self.change('delete', id=new)
        self.assertEqual(self.texts(), [RULE])

    def test_a_habit_never_replaces_a_rule_and_an_unknown_number_nothing(self):
        kept = self.rule(text=RULE)['id']
        def work():
            self.assertEqual(self.remember('台词可以长一些', kind='habit', replace=kept)['code'], 'not_allowed')
            self.assertIn(f'{RULE}〔{kept}〕', self.remember('回复用要点列出', '好的吧可以', replace='000000')['error'])
        self.answer(work, '好的吧，可以')
        self.assertEqual(self.texts(), [RULE])

    def test_sixty_rules_and_twenty_habits_are_the_most(self):
        for kind, most, said in (('rule', 60, SAID), ('habit', 20, None)):
            for n in range(most):
                self.helper.memory.add(kind, f'第 {n} 条{kind}')
            def work():
                full = self.remember('再来一条', said, kind=kind)
                self.assertEqual((full['code'], f'已满 {most} 条' in full['error'], full['error'].count('〔')), ('full', True, most))
                last = next(r for r in self.rows() if r['kind'] == kind)
                self.assertIn('id', self.remember(f'合并以后的{kind}', said, kind=kind, replace=last['id']))
            self.answer(work, SAID)
            self.assertEqual(sum(r['kind'] == kind for r in self.rows()), most)
        with self.assertRaises(self.helper.api.ApiError) as full:
            self.change('add', text='手动添加的一条')
        self.assertIn('最多 60 条', full.exception.message)
        gone = self.rows()[0]['id']
        self.change('delete', id=gone, only=True)
        self.change('add', text='手动添加的一条')
        with self.assertRaises(self.helper.api.ApiError):
            self.change('restore', id=gone)

    def test_a_habit_the_author_deleted_does_not_come_back_by_itself(self):
        kept = []
        self.answer(lambda: kept.append(self.remember('旁白多用长句', kind='habit')['id']))
        self.change('delete', id=kept[0])
        self.answer(lambda: self.assertEqual(self.remember('旁白多用长句。', kind='habit')['code'], 'declined'))
        self.assertIn('id', self.rule('以后旁白多用长句', '旁白多用长句'), 'unless the author says so')


class Telling(Remembering):
    HEADS = ('作者的规矩（必须遵守）', '作者的习惯（没有另外说明时照此做）')

    def test_an_empty_memory_says_nothing(self):
        self.assertNotIn('规矩', self.say())
        self.assertNotIn('memory', self.session.data)

    def test_rules_and_habits_come_first_in_every_conversation_and_after_a_change(self):
        self.change('add', text=RULE)
        self.helper.memory.add('habit', '选项通常为两个')
        for _ in range(2):
            self.begin()
            told = self.say()
            self.assertRegex(told, r'(?s)<editor>.*' + '.*'.join(map(re.escape, (self.HEADS[0], '以本条消息为准', RULE, self.HEADS[1], '选项通常为两个'))) + r'.*</editor>')
            self.assertEqual(self.say().strip(), '', 'said once')
        row = self.rows()[0]
        for action, given, told, gone in (('edit', {'text': '台词每句不超过三十个字'}, '三十个字', '二十个字'), ('toggle', {'on': False}, '选项通常为两个', '三十个字'), ('toggle', {'on': True}, '三十个字', '不再适用'), ('delete', {}, '选项通常为两个', '三十个字'), ('restore', {}, '三十个字', '不再适用')):
            self.change(action, id=row['id'], **given)
            said = self.say()
            self.assertTrue(told in said and gone not in said and '有变动' in said, (action, said))
            self.assertEqual(self.say().strip(), '')

    def test_what_the_assistant_keeps_itself_is_told_with_the_next_message(self):
        kept = self.rule(text=RULE)['id']
        self.assertIn(f'- {RULE}〔{kept}〕', self.say())

    def test_when_nothing_is_left_the_old_list_is_taken_back(self):
        self.change('add', text=RULE)
        self.say()
        self.change('delete', id=self.rows()[0]['id'])
        self.assertIn('不再适用', self.say())
        self.assertEqual(self.say().strip(), '')

    def test_another_tool_a_forgetful_one_and_a_long_conversation_hear_it_again(self):
        self.change('add', text=RULE)
        self.say()
        self.helper.manage({'action': 'change', 'id': self.session.id, 'link': 'another'})
        said = self.say()
        self.assertTrue(RULE in said and '有变动' not in said, said)
        self.assertNotIn(RULE, self.say())
        with patch.object(links.Driver, 'connect', lambda driver: setattr(driver, 'fresh', True)):  # it begins with nothing
            self.assertIn(RULE, self.say())
        self.tool.fresh = False
        self.assertNotIn(RULE, self.say())
        self.reopen()
        self.assertNotIn(RULE, self.say(), 'a tool that resumes still knows')
        self.session.data['items'] += [{'k': 'user', 'text': ''}] * assistant_rules.AGAIN
        self.assertIn(RULE, self.say())

    def test_a_tool_that_never_heard_the_old_list_hears_of_no_change(self):
        self.change('add', text=RULE)
        kept = self.rows()[0]['id']
        self.say()
        self.change('edit', id=kept, text='台词每句不超过三十个字')
        self.helper.manage({'action': 'change', 'id': self.session.id, 'link': 'another'})
        said = self.say()
        self.assertTrue('三十个字' in said and '有变动' not in said, said)
        self.change('delete', id=kept)
        self.helper.manage({'action': 'change', 'id': self.session.id, 'link': 'tool'})
        self.assertNotIn('不再适用', self.say())

    def test_a_change_that_did_not_arrive_is_told_again(self):
        self.change('add', text=RULE)
        self.say()
        kept, failures = self.rows()[0]['id'], []
        def work():
            if failures:
                raise failures.pop()
        for action, given, told in (('edit', {'text': '台词每句不超过三十个字'}, '有变动'), ('delete', {}, '不再适用')):
            self.change(action, id=kept, **given)
            failures.append(links.LinkError('额度已用完'))
            for _ in range(2):
                self.answer(work)
                self.assertIn(told, self.told[-1])
            self.assertNotIn(told, self.say())

    def test_a_list_that_did_not_arrive_comes_with_the_next_attempt(self):
        self.change('add', text=RULE)
        for reason in ('连接已断开：工具已退出', '额度已用完'):  # tried again by itself, and by the author
            self.begin()
            failures = [links.LinkError(reason)]
            def work():
                if failures:
                    raise failures.pop()
            self.answer(work)
            if '额度' in reason:
                self.answer(work)
            self.assertIn(RULE, self.told[-1])

    def test_a_rule_for_one_mod_stays_with_it(self):
        self.rule('以后晓纯都叫主角小雨', '晓纯称呼主角为“小雨”', scope='mod')
        self.rule(text=RULE)
        row = self.rows()[0]
        self.assertEqual((row['scope'], row['projectName']), (self.project.id, '测试模组'))
        other = self.store.project(self.store.create('别的模组')['id'])
        for project, told in ((self.project.id, True), (other.id, False), (None, False)):
            self.session = self.helper.create({'project': project, 'link': 'tool'})
            said = self.say()
            self.assertEqual(('“小雨”（仅本模组）' in said, f'{RULE}〔' in said), (told, True), project)
        self.answer(lambda: self.assertIn('没有打开模组', self.remember('称呼用全名', '好', kind='habit', scope='mod')['error']))
        self.change('edit', id=row['id'], scope=other.id)
        self.assertEqual((self.rows()[0]['projectName'], self.rows()[0]['said']), ('别的模组', '以后晓纯都叫主角小雨'))
        self.change('edit', id=row['id'], scope='all')
        self.assertEqual((self.rows()[0]['scope'], self.rows()[0]['projectName']), ('all', ''))
        with self.assertRaises(self.helper.api.ApiError):
            self.change('edit', id=row['id'], scope='local:nowhere')
        self.change('edit', id=row['id'], scope='mod')
        self.assertEqual(self.rows()[0]['projectName'], '测试模组')
        with patch.object(self.store, 'project', side_effect=self.helper.api.ApiError('未找到该模组')):  # the mod is gone, its rules can still be edited
            self.assertEqual(self.change('edit', id=row['id'], scope=self.project.id, text='晓纯称呼主角为“小满”')['rows'][0]['projectName'], '测试模组')

    def test_what_travels_stays_within_bounds_and_the_page_shows_what_does_not_fit(self):
        for n in range(20):
            self.helper.memory.add('habit', f'习惯{n}' + '乙' * 40)
        self.helper.memory.add('rule', '本模组的规矩' + '丙' * 60, scope=self.project.id)
        for n in range(30):
            self.helper.memory.add('rule', f'规矩{n}：' + '甲' * 60)
        told = self.helper.memory.told(self.project.id)
        self.assertLessEqual(len(told), 1500)
        self.assertGreater(len(told), 1300)
        self.assertEqual(('本模组的规矩' in told, '规矩29：' in told, '规矩0：' in told, '习惯' in told), (True, True, False, False), 'this mod first, then the latest')
        over = self.helper.memory.state(self.project.id)['over']
        self.assertEqual(len(over) + told.count('〔'), 51)
        self.assertIn(f'另有 {len(over)} 条', told)
        self.assertEqual(self.helper.memory.told(None).count('本模组的规矩'), 0)


class Habits(Remembering):
    def test_after_every_eight_messages_the_next_one_asks_for_habits_once(self):
        asked = []
        for n in range(1, 26):
            if n % 5 == 0:
                self.begin()
            said = self.say(f'第 {n} 件事')
            self.assertLessEqual(said.count('习惯归纳'), 1)
            asked += [n] if '习惯归纳' in said else []
        self.assertEqual(asked, [9, 17, 25])
        self.assertIn('没有新发现就不记', self.told[8])
        self.assertIn('“第 2 件事”“第 3 件事”“第 4 件事”', self.told[8], 'the assistant only sees its own conversation')
        self.assertNotIn('“第 5 件事”', self.told[8])

    def test_the_count_outlives_the_editor_and_a_deleted_conversation_is_not_quoted(self):
        self.say('要删掉的事')
        gone = self.session.id
        self.begin()
        for n in range(7):
            self.say(f'第 {n} 件事')
        self.helper.manage({'action': 'delete', 'id': gone})
        self.open()
        self.begin()
        said = self.say()
        self.assertTrue('习惯归纳' in said and '“第 0 件事”' in said and '要删掉的事' not in said, said)

    def test_a_reminder_that_did_not_arrive_comes_again_and_two_conversations_get_one(self):
        for _ in range(8):
            self.say()
        failures = [links.LinkError('额度已用完')]
        def work():
            if failures:
                raise failures.pop()
        self.answer(work)
        self.assertIn('习惯归纳', self.told[-1])
        self.assertIn('习惯归纳', self.say())
        for _ in range(7):
            self.assertNotIn('习惯归纳', self.say())
        first, second = [self.helper.memory.heard(self.helper.create({'project': self.project.id, 'link': 'tool'})) for _ in range(2)]
        self.assertEqual((len(first), second), (8, None))

    def test_habits_the_author_deleted_are_named_so_that_other_words_do_not_bring_them_back(self):
        self.helper.memory.add('habit', '旁白多用长句')
        self.change('delete', id=self.rows()[0]['id'])
        for _ in range(8):
            self.say()
        self.assertIn('不再记录的习惯：“旁白多用长句”', self.say())


class Switch(Remembering):
    def test_switched_off_it_tells_nothing_asks_nothing_and_keeps_nothing(self):
        self.change('add', text=RULE)
        self.say()
        self.assertEqual(self.change('switch', on=False)['on'], False)
        said = self.say()
        self.assertTrue(RULE not in said and '不再适用' in said, said)
        for _ in range(12):
            self.assertEqual(self.say().strip(), '')
        refused = self.rule('以后选项都给三个')
        self.assertEqual((refused['code'], '工坊设置' in refused['error']), ('not_allowed', True))
        self.assertEqual((self.texts(), self.cards()), ([RULE], []), 'what is there stays')
        self.begin()
        self.assertNotIn('规矩', self.say())
        self.change('switch', on=True)
        self.assertIn(RULE, self.say())


class File(Remembering):
    def test_a_damaged_file_stops_nothing_and_is_kept_beside_the_new_one(self):
        self.rule(text=RULE)
        raw = self.path.read_bytes()
        for damaged in (b'{"on": tru', b'\xff\xfe\x00', b'[1, 2]', b'', b'[' * 100_000):
            self.path.write_bytes(damaged)
            self.begin()
            self.assertEqual((self.rows(), self.say().count('规矩')), ([], 0), damaged[:9])
            self.assertIn('id', self.rule(text=RULE))
            self.assertEqual(self.texts(), [RULE])
        self.path.write_bytes(raw[:-9])
        self.say()
        self.assertEqual(self.path.with_name('memory.json.damaged').read_bytes(), raw[:-9])

    def test_a_damaged_entry_hides_only_itself(self):
        self.rule(text=RULE)
        data = json.loads(self.path.read_text(encoding='utf-8'))
        data['rows'] += [None, 'x', {}, {'id': 1, 'kind': [], 'text': 'x'}, {'id': 'a', 'kind': 'rule', 'text': 5}, {'id': 'b', 'kind': 'habit', 'text': '只有内容', 'was': 'x', 'created': 'x'}]
        self.path.write_text(json.dumps({**data, 'gone': {}, 'heard': [1, ['../settings', 0], ['a' * 32, 'x']] * 4}), encoding='utf-8')
        self.assertEqual(sorted(self.texts()), sorted([RULE, '只有内容']))
        said = self.say()
        self.assertTrue('只有内容' in said and '习惯归纳' not in said, said)

    def test_a_file_that_cannot_be_read_just_now_is_not_replaced(self):
        self.rule(text=RULE)
        raw, read, seen = self.path.read_bytes(), type(self.path).read_text, []
        def locked(path, *given, **more):
            if path == self.path:
                raise PermissionError(13, 'locked', str(path))
            return read(path, *given, **more)
        self.server.error_logs.write = lambda error, **_: seen.append(type(error))
        with patch.object(type(self.path), 'read_text', locked):
            self.answer(lambda: self.assertEqual(self.remember('选项给三个', '选项给三个')['code'], 'file_busy'), '选项给三个')
        self.assertEqual((self.path.read_bytes(), {*seen}, self.told[-1].strip()), (raw, {PermissionError}, '选项给三个'))
        self.assertIn(RULE, self.say())

    def test_it_lies_with_the_settings_and_never_in_the_mod(self):
        before = self.mod()
        self.rule(text=RULE, scope='mod')
        self.assertEqual((self.mod(), self.path.parent), (before, (self.helper.root / 'settings.json').parent))
        self.open()
        self.assertEqual(self.texts(), [RULE])


class Page(Remembering):
    """The settings page and the cards in the conversation."""

    def http(self, method, route, given=None):
        raw, answers = json.dumps(given or {}).encode(), []
        assistant.handle(SimpleNamespace(server=SimpleNamespace(assistant=self.helper), path=route, headers={'Content-Length': str(len(raw))}, rfile=io.BytesIO(raw), verify_request=lambda **_: None, send_json=lambda value, *_: answers.append(value)), method, route.partition('?')[0])
        return answers[0]

    def test_the_page_reads_and_changes_everything_over_http(self):
        send = lambda action, **given: self.http('POST', '/api/assistant/memory', {'action': action, 'project': self.project.id, **given})
        self.assertEqual(self.http('GET', '/api/assistant/memory'), {'on': True, 'rows': [], 'over': []})
        row = send('add', text='  人名用全名  ', scope=self.project.id)['rows'][0]
        self.assertEqual({k: row[k] for k in row if k not in ('id', 'created')}, {'kind': 'rule', 'text': '人名用全名', 'said': '', 'scope': self.project.id, 'projectName': '测试模组', 'on': True})
        self.assertEqual(send('edit', id=row['id'], text='人名用小名', scope='all')['rows'][0]['text'], '人名用小名')
        self.assertEqual([send('toggle', id=row['id'], on=on)['rows'][0]['on'] for on in (False, True)], [False, True])
        self.assertEqual(send('delete', id=row['id'])['rows'], [])
        self.assertEqual(send('restore', id=row['id']), self.http('GET', '/api/assistant/memory?project=' + self.project.id))
        self.assertEqual([send('switch', on=on)['on'] for on in (False, True)], [False, True])
        for wrong in ({'action': 'edit', 'id': 'none', 'text': 'x'}, {'action': 'edit', 'id': row['id'], 'text': ' '}, {'action': 'add', 'text': ''}, {'action': 'restore', 'id': 'none'}, {'action': 'erase', 'id': row['id']}, {}):
            with self.assertRaises(self.helper.api.ApiError, msg=wrong):
                send(**{'action': None, **wrong})
        self.assertEqual(self.texts(), ['人名用小名'])

    def test_a_deleted_entry_returns_to_its_place_and_a_second_click_does_no_harm(self):
        with patch.object(memory, 'time', SimpleNamespace(time=lambda: 1_700_000_000)):  # all within the same moment
            for text in ('甲', '乙', '丙'):
                self.change('add', text=text)
        middle = self.rows()[1]
        for _ in range(2):
            self.change('delete', id=middle['id'])
            self.assertEqual(self.texts(), ['甲', '丙'])
        for _ in range(2):
            self.change('restore', id=middle['id'])
            self.assertEqual(self.rows()[1], middle)
        self.change('delete', id=middle['id'])
        self.change('add', text='乙')
        with self.assertRaises(self.helper.api.ApiError):
            self.change('restore', id=middle['id'])
        self.assertEqual(self.texts(), ['甲', '丙', '乙'])

    def test_the_card_follows_what_happens_on_the_page_even_when_the_conversation_is_closed(self):
        kept = self.rule(text=RULE)['id']
        self.events.clear()
        self.change('delete', id=kept)
        self.assertEqual([e['item']['gone'] for e in self.events if (e.get('item') or {}).get('k') == 'memory'], [True], 'the window hears of it')
        self.open()
        shown = lambda: next(i for i in self.helper.manage({'action': 'open', 'id': self.session.id})['items'] if i['k'] == 'memory')
        self.change('restore', id=kept)
        self.change('edit', id=kept, text='台词每句不超过三十个字')
        self.assertEqual((shown()['gone'], shown()['text']), (False, '台词每句不超过三十个字'))
        self.open()
        self.change('delete', id=kept)
        self.assertTrue(shown()['gone'])

    def test_words_the_author_changed_by_hand_no_longer_carry_the_quote(self):
        kept = self.rule(text=RULE)['id']
        self.assertEqual(self.change('edit', id=kept, scope=self.project.id)['rows'][0]['said'], SAID)
        self.assertEqual(self.change('edit', id=kept, text='台词每句不超过三十个字')['rows'][0]['said'], '')
        self.change('add', text='别的规矩')
        with self.assertRaises(self.helper.api.ApiError):
            self.change('edit', id=kept, text='别的规矩。')


if __name__ == '__main__':
    unittest.main()
