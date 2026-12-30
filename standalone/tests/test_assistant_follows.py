"""What the assistant takes for a loss, for the author's own words and for the mod it was talking about."""
import json
import unittest
from unittest.mock import patch

import test_assistant
from studio_agent import AgentError
from test_assistant import BERRY, EVENT, FIRST, OPTION, Assisted, api, assistant


class Follows(Assisted):
    def talks(self):
        return self.read('TalkCfg')

    def words(self, event=EVENT):
        return self.call('get_event', event=event)

    # ── nothing is lost by moving ──
    def test_a_new_first_line_takes_nothing_away(self):
        self.answer(lambda: self.assertNotIn('error', self.call('add_lines', event=EVENT, before=FIRST, lines=[{'speaker': '旁白', 'text': '放学了。'}])))
        self.assertEqual(self.questions, [])
        self.assertEqual(self.talks()[str(self.read('EvtCfg')[str(EVENT)]['talkId'][0])]['content'], '放学了。')

    def test_a_line_that_moves_with_other_staging_is_the_same_line(self):
        rows = self.talks()
        rows[str(FIRST + 1)] = {**rows[str(FIRST + 1)], 'bg': 101, 'roles': [[3, 1001, 1]], 'highlights': [3]}
        self.write('TalkCfg', rows)
        def work():
            now = self.talks()
            row = now.pop(str(FIRST + 1))
            now[str(FIRST + 9)] = {**row, 'id': FIRST + 9, 'bg': 0, 'roles': [], 'highlights': []}
            now[str(FIRST)] = {**now[str(FIRST)], 'content': '要不要说？'}
            self.helper.carry_out(self.session, {'name': 'add_lines'}, lambda: self.store.commit(self.project, {'Cfgs/zh-cn/TalkCfg.json': api.json_bytes(now)}, self.store.revision(self.project), raw=True))
        self.answer(work)
        self.assertEqual(self.questions, [])

    def test_a_check_without_words_is_told_by_its_condition(self):
        rows = self.talks()
        rows[str(FIRST + 1)] = {**rows[str(FIRST + 1)], 'content': '', 'check': [[2, 100, 3]]}
        self.write('TalkCfg', rows)
        now = {k: v for k, v in self.talks().items() if k != str(FIRST + 1)}
        self.answer(lambda: self.assertRaises(AgentError, self.helper.carry_out, self.session, {'name': 'json_file', 'title': '修改文件'}, lambda: self.store.commit(self.project, {'Cfgs/zh-cn/TalkCfg.json': api.json_bytes(now)}, self.store.revision(self.project), raw=True)))
        self.assertEqual(len(self.questions), 1)
        self.assertRegex(self.questions[0]['detail'], '^对话：出现条件：.+$')
        self.assertNotIn(str(FIRST + 1), self.questions[0]['detail'])

    # ── a switch ──
    def test_a_switch_is_deleted_together_with_an_event_that_used_it(self):
        def work():
            switch = self.call('create_switch', name='帮他')['id']
            made = self.call('create_events', events=[{'title': '开的', 'when': '新回合开始时', 'condition': [[100, 10, switch]], 'lines': [{'speaker': '旁白', 'text': '到了。', 'effect': [[100, 10, switch]]}]}])
            self.assertIn('events', made, made)
            self.reply = 'allow'
            gone = self.call('delete_records', remove={'ToggleCfg': [switch]}, switch_as='关闭')
            self.assertNotIn('error', gone)
        self.answer(work)
        self.assertEqual([r['title'] for r in self.read('EvtCfg').values()], ['放学后'])

    # ── whose words ──
    def test_the_assistant_changes_its_own_words_again(self):
        def work():
            self.words()
            for change in (lambda: self.call('batch_edit', replace={'开口': '出声'}, apply=True), lambda: self.call('json_file', path='TalkCfg', set={str(FIRST + 1): {'content': '你说了。'}})):
                self.assertNotIn('error', change())
                self.assertNotIn('error', self.call('edit_line', talk_id=FIRST + 1, text='你开口了。'))
        self.answer(work)
        def later():
            told = self.call('edit_line', talk_id=FIRST + 1, text='你点头。')
            self.assertEqual(told['code'], 'changed')
            self.assertIn('get_event', told['error'])
            self.words()
            self.assertNotIn('error', self.call('edit_line', talk_id=FIRST + 1, text='你点头。'))
        self.author(TalkCfg={'set': {str(FIRST + 1): {**self.talks()[str(FIRST + 1)], 'content': '你笑了。'}}})
        self.answer(later)
        self.assertEqual(self.talks()[str(FIRST + 1)]['content'], '你点头。')

    # ── the tool ──
    def test_another_effort_waits_for_the_end_of_the_answer(self):
        closed = []
        def work():
            self.tool.close = lambda: closed.append(self.session.running)
            self.helper.manage({'action': 'change', 'id': self.session.id, 'effort': 'high'})
            self.assertEqual(closed, [])
        self.answer(work)
        before = self.tool
        self.answer()
        self.assertEqual(len(closed), 1)
        self.assertIsNot(self.tool, before)

    # ── a folder with another name ──
    def test_a_renamed_mod_keeps_its_way_back_and_its_rules(self):
        record = self.answer(lambda: self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}}))
        self.helper.memory.add('rule', '称呼主角为小满。', scope=self.project.id)
        old, moved = self.project.id, self.store.mods / 'renamed'
        self.project.path.rename(moved)
        now = next(p for p in self.store.projects() if p.path == moved)
        self.helper.manage({'action': 'open', 'id': self.session.id, 'project': now.id})
        self.undo(record)
        self.assertEqual(json.loads((moved / 'Cfgs/zh-cn/ItemCfg.json').read_text(encoding='utf-8'))['5001'], BERRY)
        self.assertEqual([r['scope'] for r in self.helper.memory.state(now.id)['rows']], [now.id])

    # ── files by their short name ──
    def test_a_table_is_found_by_its_name_alone(self):
        def work():
            self.assertIn('放学后', self.call('json_file', path='EvtCfg')['text'])
            self.assertNotIn('error', self.call('json_file', path='EvtCfg.json', replace={'放学后': '放学以后'}))
        self.answer(work)
        self.assertEqual(self.read('EvtCfg')[str(EVENT)]['title'], '放学以后')


del Assisted
if __name__ == '__main__':
    unittest.main()
