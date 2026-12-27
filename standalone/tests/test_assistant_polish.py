"""The promises of polishing: only the lines that were asked about come back, each checked against the author's own words;
whatever goes wrong the author's text stays; no conversation, no tool and no mod is touched on the way."""
import re
import threading
import time
from unittest.mock import patch

from test_assistant import KEY, Assisted, api  # first of all: isolates
import assistant_links as links
import assistant_polish as polish
import assistant_rules

LINES = ['铃声拖的很长。', '你也还没走啊，{0}。', '（她今天不太对劲。）', '<color=#FF0000>流动红旗</color>不见了！', '……', '那就放我这儿吧。\n明天一早我来开门。']


class Editor(links.Driver):
    """Stands where Codex or Claude Code would be. The test says what it writes for every request."""
    made = []

    def open(self):
        self.__class__.made.append(self)
        self.asked, self.stopped, self.gone = [], threading.Event(), False

    def close(self):
        self.gone = True
        self.stopped.set()

    def stop(self):
        self.stopping = True
        self.stopped.set()

    def prompt(self, parts):
        self.asked.append(parts[0]['text'])
        self.link['case'].work(self, dict((int(n), text) for n, text in re.findall(r'(?m)^\[(\d+)\] [^｜]*｜(.*)$', parts[0]['text'])))

    def say(self, *lines, ident='a'):
        self.emit({'t': 'text', 'id': ident, 'delta': ''.join(line + '\n' for line in lines)})


class Lines(Assisted):
    def setUp(self):
        super().setUp()
        Editor.made = []
        change = patch.dict(links.DRIVERS, {'acp': Editor})
        change.start()
        self.addCleanup(change.stop)
        self.work = lambda tool, lines: tool.say(*(f'[{n}] =' for n in lines))

    def rows(self, texts=LINES, ask=None, who='薛诗蕾'):
        return [{'key': f'TalkCfg|{n}', 'who': who, 'text': text, 'ask': ask is None or n in ask} for n, text in enumerate(texts, 1)]

    def start(self, rows=None, **given):
        got = self.helper.polish().start({'link': 'tool', 'degree': 'smooth', 'rows': rows or self.rows(), **given})
        return self.helper.polish().job(got['id'])

    def polish(self, work=None, rows=None, **given):
        self.work = work or self.work
        job = self.start(rows, **given)
        job.thread.join(20)
        self.assertTrue(job.over)
        return {e['key'].split('|')[-1]: e.get('text') or e.get('why') or e['t'] for e in job.events if e.get('key')}, job.events[-1]


class OneLine(Lines):
    def test_what_may_not_change_is_checked(self):
        for old, said, new in (
                ('铃声拖的很长。', '铃声拖得很长。', '铃声拖得很长。'), ('你好。', '=', '你好。'), ('你好。', '你好。', '你好。'), ('你好。', '薛诗蕾｜你好呀。', '你好呀。'), ('你好。', '薛诗蕾：你好呀。', '你好呀。'),
                ('我来开门。\n你先走。', '我来开门。⏎你先走吧。', '我来开门。\n你先走吧。'), (' 你好。\n', '你好呀。', ' 你好呀。\n'), ('来了{0}。', '{0}，来了。', '{0}，来了。'), ('他说：“走吧。”', '他说：“走啦。”', '他说：“走啦。”'), ('走吧。', '“走啦。”', '走啦。'),
                ('（她不对劲。）', '（她不太对劲。）', '（她不太对劲。）'), ('（笑）好（点头）', '（笑）好啊（点头）', '（笑）好啊（点头）'), ('提示：明天早点来。', '提示：明天早些来。', '提示：明天早些来。')):
            with self.subTest(said):
                self.assertEqual(polish.check(old, said, 'smooth', '薛诗蕾', {'薛诗蕾', '程良'}), (new, ''))
        for old, said, why in (
                ('你好，{0}。', '你好。', '占位符'), ('你好。', '你好，{0}。', '占位符'), ('<b>你</b>好。', '你好。', '标签'), ('你好。', '程良｜你好。', '说话人'), ('你好。', '程良：你好。', '说话人'), ('你好。', '', '没有文字'),
                ('我来开门。', '我来\n开门。', '拆成'), ('我来。\n你走。', '我来，你走。', '换行'), ('（她不对劲。）', '她不对劲。', '括号'), ('她不对劲。', '（她不对劲。）', '括号'), ('你好。', '你好。' * 9, '长度'), ('铃声拖得很长，走廊里的脚步声一层一层地远了。', '铃响。', '长度'), ('你好。', 'Hello.', '无法识别')):
            with self.subTest(said):
                text, told = polish.check(old, said, 'smooth', '薛诗蕾', {'薛诗蕾', '程良'})
                self.assertEqual(text, '')
                self.assertIn(why, told)
        self.assertIn('相邻', polish.check('门锁了。', '门锁了，那就放我这儿吧。', 'near', '', (), ['那就放我这儿吧。'])[1])

    def test_a_correction_may_change_less_than_a_new_wording(self):
        old, new = '老师让我把投影仪的遥控器送回去，结果到了门口才发现门已经锁了。', '老师让我还遥控器，门锁了。'
        self.assertEqual([bool(polish.check(old, new, degree)[1]) for degree in ('mend', 'near')], [True, False])

    def test_a_line_counts_as_soon_as_the_next_one_begins(self):
        seen = []
        reader = polish.Reader(lambda n, text: seen.append((n, text)))
        for piece in ('好的，以下是结果：\n```\n[1', '] 一。\n[2] 二', '。\n**[3]** =\n[-] 前文\n', '[4] 四，\n拆开了。\n\n以上。'):
            reader.add(piece)
        self.assertEqual(seen, [(1, '一。'), (2, '二。'), (3, '='), (4, '四，\n拆开了。')])
        reader.add('\n[5] 五')
        reader.end()
        self.assertEqual(seen[4:], [(5, '五')])
        for rest, left in (('[6] 六。\n[7', [(6, '六。')]), ('[6] 六。\n', [(6, '六。')]), ('[6] 六，\n另一', []), ('[6] 六', [])):
            seen.clear()
            reader.add(rest)
            reader.end(False)
            self.assertEqual(seen, left, 'an answer that was cut off')


class OneRun(Lines):
    def test_every_line_is_answered_and_what_fails_keeps_the_authors_words(self):
        def work(tool, lines):
            self.assertEqual(sorted(lines), [1, 2, 3, 4, 6], 'a line of dots alone needs nobody')
            self.assertEqual(lines[6], '那就放我这儿吧。⏎明天一早我来开门。')
            tool.say('[1] 铃声拖得很长。', '[2] 你也还没走啊。', '[3] =', '[1] 又改一次。', '[9] 没人问过。', '[6] 那就放我这儿。⏎明天一早我来开门。')
        got, end = self.polish(work)
        self.assertEqual((got['1'], got['3'], got['5'], got['6']), ('铃声拖得很长。', 'same', 'same', '那就放我这儿。\n明天一早我来开门。'))
        self.assertIn('占位符', got['2'])
        self.assertIn('没有返回', got['4'])
        self.assertEqual((end['t'], end['error'], end['stopped'], len(got)), ('end', '', False, 6))

    def test_about_twenty_lines_at_a_time_with_those_around_them_only_to_be_known(self):
        texts = [f'第{n}句。' for n in range(1, 61)]
        self.polish(rows=self.rows(texts, ask={*range(1, 26), 40}), wish=' 保留 方言 ', scene='事件“天台”。')
        first, second = Editor.made[0].asked
        numbers = lambda text: [int(n) for n in re.findall(r'(?m)^\[(\d+)\]', text)]
        self.assertEqual((numbers(first), numbers(second)), ([*range(1, 21)], [21, 22, 23, 24, 25, 40]))
        self.assertIn('[-] 薛诗蕾｜第21句。', first)
        self.assertIn('[-] 薛诗蕾｜第20句。', second)
        self.assertIn('（中间略去）', second)
        self.assertNotIn('第33句', second)
        self.assertTrue(all('事件“天台”。' in t and '：保留 方言\n' in t for t in (first, second)))
        self.assertIn('全文共 60 行，本次为第 1 至 20 行', first)  # what the author calls the last line is that of the whole
        self.assertIn('全文共 60 行，本次为第 21 至 40 行', second)

    def test_long_lines_are_asked_about_in_smaller_portions(self):
        self.polish(rows=self.rows(['长' * 1500 + '。'] * 3))
        self.assertEqual(len(Editor.made[0].asked), 3)

    def test_the_tool_gets_the_rules_the_degree_and_the_voices_but_no_tools(self):
        rows = [*self.rows(['你好。']), {'key': 'b', 'who': '林未晚', 'text': '早。', 'ask': True}, {'key': 'c', 'who': '主角', 'text': '早。', 'ask': True}]
        book = {'topics': {'润色规范': {'text': '# 润色规范\n\n## 三档润色\n短信不补句号 [310119, 320906]。\n\n## 交回格式\n交回 JSON 数组。\n\n## 交回前自查\n句数不变。'}}, 'people': {**assistant_rules._book()['people'], '薛诗蕾': {'names': [], 'text': '别名：小蕾\n说话：句短。\n往事：摔过楼梯。'}}}
        with patch.object(assistant_rules, '_book', lambda: book):
            self.polish(rows=rows, degree='near', about={'林未晚': '插班生，话不多。'})
        tool = Editor.made[0]
        self.assertTrue(tool.bare)
        self.assertEqual(tool.studio, {})
        for words in ('“贴近原版”一档为准', '短信不补句号。', '句数不变。', '说话：句短。', '〈林未晚〉\n插班生，话不多。', '〈主角〉', '{0}、{3}'):
            self.assertIn(words, tool.rules)
        self.assertNotIn('摔过楼梯', tool.rules)
        self.assertNotRegex(tool.rules, '310119|JSON')

    def test_what_the_author_asks_for_stands_above_the_degree_and_the_rules(self):
        self.polish(rows=self.rows(LINES[:2]), wish='旁白保留“我” \n\n {0} 不要动；\n', degree='near')
        tool = Editor.made[0]
        self.assertIn('# 作者的补充要求\n旁白保留“我”；{0} 不要动\n以上由作者本人提出，优先于守则、程度与润色规范', tool.rules)
        self.assertIn('作者的补充要求（优先于程度与润色规范）：旁白保留“我”；{0} 不要动', tool.asked[0])
        self.assertLess(tool.rules.index('# 程度'), tool.rules.index('# 作者的补充要求'))
        self.polish(rows=self.rows(LINES[:2]))
        self.assertNotIn('以上由作者本人提出', Editor.made[1].rules)
        self.assertNotIn('补充要求', Editor.made[1].asked[0])

    def test_the_narration_changes_its_person_as_a_whole_or_not_at_all(self):
        rows = [*self.rows(['我把车停好。', '你来了。']), *({**r, 'who': '旁白', 'key': 'b' + r['key']} for r in self.rows(['我没有理他。', '天亮了。']))]
        whole, part = '人称前后统一', '与编号为 [-] 的旁白保持一致'
        for degree, asked, said in (('near', (0, 1, 2, 3), whole), ('near', (2, 3), whole), ('near', (2,), part), ('near', (0,), ''), ('smooth', (0, 1, 2, 3), '')):
            with self.subTest(degree=degree, asked=asked):
                self.polish(rows=[{**r, 'ask': n in asked} for n, r in enumerate(rows)], degree=degree)
                self.assertEqual([x in Editor.made[-1].asked[0] for x in (whole, part)], [said == whole, said == part])

    def test_without_the_chapter_on_polishing_the_writing_rules_do(self):
        book = {**assistant_rules._book(), 'topics': {k: v for k, v in assistant_rules._book()['topics'].items() if k != polish.TOPIC}}
        with patch.object(assistant_rules, '_book', lambda: book):
            text = polish.handbook()
        self.assertIn('## 对白', text)
        self.assertNotRegex(text, r'\[\d{4,}')

    def test_no_conversation_appears_and_no_mod_is_touched(self):
        before = self.mod()
        self.polish(lambda tool, lines: tool.say(*(f'[{n}] 改写的第{n}句。' for n in lines)), rows=self.rows(['第一句。', '第二句。']))
        self.assertEqual((self.helper.overview()['sessions'], self.mod()), ([], before))
        self.assertEqual([p.name for p in (self.helper.root / 'work').glob('polish-*')], [])
        self.assertTrue(Editor.made[0].gone)

    def test_a_tool_that_wants_to_do_something_is_refused(self):
        self.polish(lambda tool, lines: self.waited.append((tool.ask({'title': '运行命令', 'detail': 'rm -rf'}), tool.ask({'title': '继续吗', 'free': True}))) or tool.say('[1] ='), rows=self.rows(['你好。']))
        self.assertEqual((self.waited, self.questions), ([('deny', '')], []))


class Trouble(Lines):
    def test_what_has_arrived_stays_when_the_allowance_runs_out(self):
        self.helper.secrets.set('tool', KEY)

        def work(tool, lines):
            tool.say('[1] 铃声拖得很长。', '[2] =', '[3] （她')
            raise links.LinkError(f'You have hit your usage limit. Key {KEY}')
        got, end = self.polish(work)
        self.assertEqual((got['1'], got['2'], '3' in got), ('铃声拖得很长。', 'same', False))
        self.assertRegex(end['error'], '额度已用完')
        self.assertNotRegex(end['error'], r'[A-Za-z]{3}')

    def test_an_answer_that_keeps_to_no_format_is_a_failure(self):
        _, end = self.polish(lambda tool, lines: tool.say('当然可以！', '改好的文字如下。'))
        self.assertIn('没有按要求的格式返回', end['error'])

    def test_a_crash_is_told_without_its_details(self):
        _, end = self.polish(lambda tool, lines: 1 / 0)
        self.assertEqual((end['error'], len(self.errors)), ('润色未能完成，请重试。', 1))

    def test_a_line_that_was_cut_off_does_not_count(self):
        def work(tool, lines):
            tool.say('[1] 铃声拖得很长。')
            tool.emit({'t': 'text', 'id': 'a', 'delta': '[2] 你也还没走啊，{0}'})
            tool.emit({'t': 'note', 'text': '回复达到长度上限，已提前结束。'})
        got, end = self.polish(work, rows=self.rows(LINES[:2]))
        self.assertEqual((got['1'], got['2'], end['error']), ('铃声拖得很长。', '没有返回结果', ''))

    def test_the_degree_decides_how_long_the_model_thinks(self):
        offers = [{'id': 'all', 'efforts': ['low', 'medium', 'high', 'xhigh', 'max']}, {'id': 'some', 'efforts': ['off', 'low', 'high', 'max'], 'default': True}, {'id': 'much', 'efforts': ['high', 'max']}, {'id': 'none', 'efforts': []}]
        for model, wanted in (('all', ['low', 'low', 'medium']), ('some', ['low', 'low', 'high']), ('much', ['high'] * 3), ('none', [None] * 3), (None, ['low', 'low', 'high']), ('gone', ['low', 'low', 'high'])):
            with self.subTest(model):
                self.assertEqual([polish.level(offers, model, degree) for degree in ('mend', 'smooth', 'near')], wanted)
        self.assertIsNone(polish.level(['a name alone'], 'a name alone', 'near'))
        self.helper.found[0]['models'] = offers
        self.polish(model='all', effort='max')  # what was chosen for whole stories is of no account here
        self.assertEqual((Editor.made[-1].model, Editor.made[-1].effort), ('all', 'low'))

    def test_stop_ends_it_at_once_and_asks_nothing_more(self):
        self.work = lambda tool, lines: (tool.say('[1] 改过的第1句。'), tool.emit({'t': 'text', 'id': 'a', 'delta': '[2] 改过的第2'}), tool.stopped.wait(10))
        job = self.start(self.rows([f'第{n}句。' for n in range(1, 60)]))
        self.until(lambda: any(e.get('key') == 'TalkCfg|1' for e in job.events))
        self.helper.polish().stop(job.id)
        job.thread.join(10)
        self.assertEqual((job.events[-1]['stopped'], job.events[-1]['error'], len(Editor.made[0].asked), Editor.made[0].gone), (True, '', 1, True))
        self.assertEqual([e['key'] for e in job.events if e.get('key')], ['TalkCfg|1'], 'half a line is no line')

    def test_nobody_is_kept_working_for_a_window_that_is_gone(self):
        self.work = lambda tool, lines: tool.stopped.wait(20)
        with patch.object(polish, 'DESERTED', 0):
            job = self.start()
            job.thread.join(10)
        self.assertTrue(job.over)

    def test_what_cannot_be_polished_is_said_before_anything_starts(self):
        for given in ({'rows': self.rows(ask=())}, {'rows': self.rows(['  '])}, {'degree': 'all'}, {'link': 'none'}):
            with self.subTest(given), self.assertRaises(api.ApiError) as wrong:
                self.start(**given)
            self.assertRegex(wrong.exception.message, '^[\u4e00-\u9fff]')
        self.assertEqual(Editor.made, [])

    def test_two_requests_at_once_find_the_same_service(self):
        made, first = [], threading.Barrier(4)
        many = [threading.Thread(target=lambda: (first.wait(5), made.append(self.helper.polish()))) for _ in range(4)]
        for thread in many:
            thread.start()
        for thread in many:
            thread.join(10)
        self.assertEqual((len(made), len(set(map(id, made)))), (4, 1))

    def test_a_window_that_lost_the_line_goes_on_where_it_was(self):
        self.polish(rows=self.rows(['第一句。', '第二句。']))
        job, heard = next(iter(self.helper.polish().jobs.values())), []
        self.helper.polish().listen(job, 1, heard.append)
        self.assertEqual([e['n'] for e in heard if e.get('n')], [2, 3])
        self.assertEqual((heard[-1], job.listeners), ({'t': 'beat'}, 0))

    def until(self, true):
        end = time.monotonic() + 10
        while not true():
            self.assertLess(time.monotonic(), end, 'it never happened')
            time.sleep(.005)


if __name__ == '__main__':
    import unittest
    unittest.main()
