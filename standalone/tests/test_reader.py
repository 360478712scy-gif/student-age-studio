"""The promises of the second reader: it knows the text and nothing else, only remarks that fit the text come through, a text is read once, and
whatever goes wrong with it, what the program itself has found stays as it was."""
import json
import threading
import time
from unittest.mock import patch

from test_assistant import EVENT, KEY, Assisted, Tool  # first of all: isolates
import assistant_links as links
import assistant_reader as reader
import studio_mcp
import studio_outline as outlines
import studio_script
from workspace import api

LONG, SECRET = 901002, '真相是她要搬走'
TEXT = """【背景：教室】【气氛：低落难过／谈心】
放学以后，教室里只剩下两个人。
薛诗蕾（惊讶）：（压低声音）{0}，你也没走？
- 蹲下来看
  她没有理你。【效果：好感 +5】
主角：嗯。
【第 2 场】
<color=#FF0000>流动红旗</color>不见了！"""


class Player(Tool):
    """The tool of the conversation, and the reader when it comes without tools: what it answers is one function of the test."""
    made = []

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.asked, self.gone, self.ending = [], False, threading.Event()
        if self.bare:
            self.made.append(self)

    def stop(self):
        self.stopping = True
        self.ending.set()

    def close(self):
        self.gone = True
        self.stop()

    def prompt(self, parts):
        if not self.bare:
            return super().prompt(parts)
        self.stopping = False
        self.asked.append(parts[0]['text'])
        said = self.link['case'].reads(self)
        if said:
            self.emit({'t': 'text', 'id': 'a', 'delta': said})


class Reading(Assisted):
    """A second chapter of 31 lines that waits for the first."""
    tables = {**Assisted.tables,
              'TalkCfg': {**Assisted.tables['TalkCfg'], **{LONG * 1000 + n: {**api.inert_talk(LONG * 1000 + n, [LONG * 1000 + n + 1] if n < 31 else []), 'content': f'这是第 {n} 句，说的是渡口的事。', 'roleIds': [3] if n % 2 else [-1], 'option': [] if n < 31 else [1]} for n in range(1, 32)}},
              'EvtCfg': {**Assisted.tables['EvtCfg'], LONG: {**Assisted.tables['EvtCfg'][EVENT], 'id': LONG, 'title': '渡口', 'npc': 3, 'type': 2, 'talkId': [LONG * 1000 + 1], 'condition': [[3, 1, EVENT]]}}}

    def setUp(self):
        super().setUp()
        Player.made = []
        change = patch.dict(links.DRIVERS, {'acp': Player})
        change.start()
        self.addCleanup(change.stop)
        self.reads = lambda tool: '没有问题'

    def plain(self):
        """What the program finds without anybody reading."""
        handler = studio_mcp.LiveHandler(self.helper, self.session)
        return studio_mcp.Handler.call(handler, 'review_event', {'mod': self.project.id, 'event': LONG})

    def review(self, reads=None, **given):
        self.reads, got = reads or self.reads, []
        self.answer(lambda: got.append(self.call('review_event', **({'event': LONG} | given))))
        return got[0]


class Remarks(Assisted):
    def test_only_what_fits_the_text_comes_through(self):
        for answer, found in (
                ('[3] 接不上｜没有说过谁来｜{0}，你怎么在这儿？', (3, '接不上', '没有说过谁来', '{0}，你怎么在这儿？')), ('**[3]** 接不上 | 没有说过谁来 | 薛诗蕾（高兴）：“你怎么在这儿呀，{0}？”', (3, '接不上', '没有说过谁来', '你怎么在这儿呀，{0}？')),
                ('3. 前后矛盾：刚才说没有人｜（压低声音）你也在，{0}？', (3, '前后相反', '刚才说没有人', '（压低声音）你也在，{0}？')), ('- [5-6] 转折突兀｜不知道为什么｜无', (5, '转得太急', '不知道为什么', '')), ('[4] 选择落空｜两项一样｜- 蹲下去捡', (4, '选择落空', '两项一样', '蹲下去捡')),
                ('[5] 凭空出现｜没有提过｜她还是没有理你。【效果：好感 +5】', (5, '凭空出现', '没有提过', '她还是没有理你。')),
                # The remark stays and the words go: a lost placeholder, a lost tag, another speaker, no sentence at all, a sign.
                ('[3] 接不上｜没有说过谁来｜你怎么在这儿？', (3, '接不上', '没有说过谁来', '')), ('[8] 凭空出现｜没有提过｜流动红旗不见了！', (8, '凭空出现', '没有提过', '')), ('[6] 接不上｜答得不对｜薛诗蕾：嗯，我在等你。', (6, '接不上', '答得不对', '')),
                ('[6] 重复｜前面说过｜删去这一句', (6, '重复', '前面说过', '')), ('[1] 前后相反｜前面在操场｜操场', (1, '前后相反', '前面在操场', '')),
                ('[9] 接不上｜没有这一行｜嗯。', None), ('[0] 接不上｜没有这一行｜嗯。', None), ('[3] 文笔｜太平淡｜你也没走呀，{0}？', None), ('[3] 接不上', None), ('没有问题', None), ('这一章写得很好，第 3 句最动人。', None)):
            with self.subTest(answer):
                self.assertEqual([tuple(r.values()) for r in reader.remarks(answer, TEXT)], [found] if found else [])
        many = '\n'.join(f'[{n}] 重复｜第 {k} 次｜无' for k in (1, 2) for n in range(2, 9))
        self.assertEqual([(r['row'], r['what']) for r in reader.remarks(f'以下是问题：\n```\n{many}\n```', TEXT)], [(n, '第 1 次') for n in range(2, 8)], 'one for a line, six in all')

    def test_what_no_player_can_stumble_over_is_no_remark(self):
        """Smaller models take the last lines of a branch for what everybody reads, and hold lines against each other that nobody sees in one game."""
        text = '问？\n- 去\n  你们上了天台。\n  风很大。\n- 不去\n  你回了家。\n第二天。\n- 说\n  好。\n- 不说\n  算了。'
        for answer, there in (('[4] 选择落空｜没有去也说风大｜无', False), ('[6] 选择落空｜没有去也说回家｜无', False), ('[6] 选择落空｜第 1 章选了留下的人没有听过｜无', True), ('[7] 选择落空｜没有接上｜无', True), ('[5] 选择落空｜两项一样｜无', True), ('[6] 前后相反｜与第 3 行不合｜无', False), ('[3] 前后相反｜与第5行不合｜无', False),
                              ('[7] 前后相反｜与第3、6行不合｜无', True), ('[9] 重复｜与第 4 行相同｜无', True), ('[11] 前后相反｜与第 4、9 行不合｜无', True), ('[11] 前后相反｜与第 9 行不合｜无', False)):
            with self.subTest(answer):
                self.assertEqual(bool(reader.remarks(answer, text)), there)
        asked = reader.words(text, '第 1 章\n旁白。').split('\n')
        self.assertEqual([asked[n + 1] for n, row in enumerate(asked) if row.startswith('  （以上各个选项在此汇合')], ['7 第二天。'], 'and the request says where branches meet')
        self.assertIn('只有选了“不说”才会看到', asked[-1])

    def test_the_numbers_are_those_of_the_rows(self):
        self.assertEqual(reader.numbered(TEXT).split('\n')[2:5], ['3 薛诗蕾（惊讶）：（压低声音）{0}，你也没走？', '4 - 蹲下来看', '5   她没有理你。【效果：好感 +5】'])


class Conversation(Reading):
    def talk(self, work, name='writer'):
        """A conversation without tools in the middle of an answer."""
        out = []

        def run():
            talk = reader.Talk(self.helper, self.session, '只写文字。', name)
            try:
                out.append(work(talk))
            except Exception as error:
                out.append(error)
            finally:
                talk.close()
        self.answer(run)
        return out[0]

    def test_it_goes_on_where_it_was_and_has_no_tools(self):
        self.reads = lambda tool: self.waited.append((tool.studio, tool.ask({'title': '运行命令', 'detail': 'ls'}))) or f'第 {len(tool.asked)} 次'
        self.assertEqual(self.talk(lambda talk: [talk.say('一'), talk.say('二')]), ['第 1 次', '第 2 次'])
        tool, = Player.made
        self.assertEqual((tool.asked, tool.rules, tool.gone, self.waited, self.questions), (['一', '二'], '只写文字。', True, [({}, 'deny')] * 2, []))
        self.assertEqual([p.name for p in (self.helper.root / 'work').glob('writer-*')], [], 'its folder is gone')

    def test_what_goes_wrong_is_said_in_words_for_the_author(self):
        self.helper.secrets.set('tool', KEY)

        def limit(tool): raise links.LinkError(f'You have hit your usage limit. {KEY}')
        self.reads = limit
        wrong = self.talk(lambda talk: talk.say('一'))
        self.assertIsInstance(wrong, links.LinkError)
        self.assertRegex(str(wrong), '^额度已用完')
        self.reads = lambda tool: tool.ending.wait(10) and ''
        with patch.object(reader, 'SILENT', .1):
            self.assertRegex(str(self.talk(lambda talk: talk.say('一'))), '长时间没有响应')
        self.reads = lambda tool: tool.emit({'t': 'note', 'text': '回复达到长度上限，已提前结束。'}) or '一半'
        self.assertEqual(self.talk(lambda talk: (talk.say('一'), talk.cut)), ('一半', True))

    def test_a_stop_reaches_whoever_is_being_asked(self):
        """In a run of its own the conversation rests and stop ends the one that is asked. In the middle of a tool call the conversation keeps its own
        driver: whatever ends meanwhile, the next message never goes to the reader."""
        for resting in (False, True):
            with self.subTest(resting=resting):
                self.begin()
                asked = []

                def reads(tool):
                    asked.append(self.session.driver)
                    self.helper.stop(self.session.id)
                    tool.ending.wait(10)
                    return '写到一半'

                def work(talk):
                    self.session.driver = None if resting else self.session.driver
                    return talk.say('一')
                self.reads = reads
                self.assertIsInstance(self.talk(work), reader.Stopped)
                self.assertEqual((asked[0] is Player.made[-1], Player.made[-1].gone, self.session.driver is self.tool), (resting, True, not resting))
                self.assertEqual([i['text'] for i in self.session.data['items'] if i['k'] in ('note', 'error')], ['已停止。'])

    def test_a_conversation_deleted_meanwhile_leaves_no_tool_running(self):
        def reads(tool):
            self.helper.manage({'action': 'delete', 'id': self.session.id})
            tool.ending.wait(10)
        self.reads = reads
        self.assertIsInstance(self.talk(lambda talk: talk.say('一')), reader.Stopped)
        self.assertEqual((Player.made[0].gone, self.tool.gone), (True, True))


class SecondReader(Reading):
    def test_the_reader_knows_the_text_and_what_came_before_and_never_the_plan(self):
        author = studio_mcp.LiveHandler(self.helper, self.session).get_studio()
        outlines.put(author, self.project.id, '1', None, {'title': '渡口往事', 'premise': SECRET, 'state': outlines.AGREED, 'rules': [SECRET], 'people': [], 'events': [{'key': 'a', 'title': '放学后', 'link': EVENT, 'plot': SECRET}, {'key': 'b', 'title': '渡口', 'link': LONG, 'plot': SECRET, 'note': SECRET}]})
        self.review()
        tool, = Player.made
        text, _ = self.script()
        self.assertEqual(tool.asked[0].split('现在读到的一章：\n\n')[1], reader.numbered(text))
        self.assertIn('第 1 章“放学后”\n薛诗蕾：要不要说？\n- 说\n  薛诗蕾：你开口了。', tool.asked[0])
        self.assertNotIn(SECRET, tool.rules + ''.join(tool.asked))
        self.assertEqual((tool.studio, tool.gone, tool.model, tool.effort), ({}, True, self.session.data['model'], self.session.data['effort']))

    def script(self):
        author = studio_mcp.LiveHandler(self.helper, self.session).get_studio()
        return studio_script.told(author, author._load(self.project.id)[1], LONG)

    def test_a_remark_is_a_problem_with_a_call_that_can_be_made(self):
        found = self.review(lambda tool: '[4] 接不上｜没有回应上一句｜这是渡口的事，你也听说了？\n[7] 重复｜与第 5 行相同｜无')
        first, second = found['problems'][:2]
        self.assertEqual((found['ok'], first['where'], [w in first['problem'] for w in ('没有参与写作的读者', '接不上', '没有回应上一句')]), (False, f'“渡口”对话 {LONG * 1000 + 4}“这是第 4 句，说的是渡口的事。”', [True] * 3))
        self.assertIn('通读', found['readThrough'])
        name, given = first['fix'].split(' ', 1)
        self.answer(lambda: self.assertTrue(self.call(name, **json.loads(given))['saved']))
        self.assertEqual(self.read('TalkCfg')[str(LONG * 1000 + 4)]['content'], '这是渡口的事，你也听说了？')
        self.assertIn('"text": "……"', second['fix'])
        self.assertIn('与“这是第 5 句，说的是渡口的事。”相同', second['problem'], 'nobody but the reader has seen the numbers of the rows')

    def test_a_text_is_read_once_and_again_when_a_fifth_of_it_is_new(self):
        self.review(lambda tool: '[4] 重复｜说过了｜无')
        self.assertNotIn('没有参与写作的读者指出', str(self.review()))
        rows = self.read('TalkCfg')
        for changed, times in ((3, 1), (7, 2), (0, 2)):
            self.author(TalkCfg={'set': {str(LONG * 1000 + n): {**rows[str(LONG * 1000 + n)], 'content': f'改过的第 {n} 句。'} for n in range(1, changed + 1)}}) if changed else None
            self.review()
            self.assertEqual(len(Player.made), times, changed)
        self.review(event=EVENT)
        self.assertEqual(len(Player.made), 2, 'four lines are read by whoever has written them')
        self.begin()
        reader.known(self.session, LONG, self.script()[0])
        self.review()
        self.assertEqual(len(Player.made), 2, 'the writer of the chapter has had it read already')

    def test_two_calls_at_once_ask_one_reader(self):
        self.reads, got = lambda tool: time.sleep(.2) or '[4] 重复｜说过了｜无', []

        def both():
            many = [threading.Thread(target=lambda: got.append(self.call('review_event', event=LONG))) for _ in range(3)]
            for thread in many:
                thread.start()
            for thread in many:
                thread.join(10)
        with patch.object(reader, 'PATIENT', 0):  # so slow that the first call may have been given up: the remarks come once more, to whoever asks next
            self.answer(both)
        self.assertEqual((len(Player.made), sum('没有参与写作的读者指出' in str(g) for g in got)), (1, 2))

    def test_whatever_goes_wrong_what_the_program_has_found_stays(self):
        def lost(tool): raise links.LinkError('连接已断开：工具已退出')
        def crash(tool): raise ValueError('boom')
        def stop(tool): self.helper.stop(self.session.id)
        plain = self.plain()
        for reads in (lost, crash, stop, lambda tool: '', lambda tool: '这一章读起来很顺，几处细节可以再打磨。', lambda tool: tool.emit({'t': 'note', 'text': '回复达到长度上限'}) or '[4] 重复｜说'):
            self.begin()
            with self.subTest(reads):
                self.reads = reads
                got = []
                self.work = lambda: got.append(self.call('review_event', event=LONG))
                self.helper.send({'id': self.session.id, 'text': '检查一下'})
                self.session.thread.join(20)
                self.errors.clear()
                self.assertEqual((got[0]['events'], got[0].get('problems'), got[0]['readThrough']), (plain['events'], plain.get('problems'), plain['readThrough']))
                self.assertTrue(Player.made[-1].gone)

    def test_a_storyline_is_not_read_in_one_call_but_names_the_chapters_to_read(self):
        author = studio_mcp.LiveHandler(self.helper, self.session).get_studio()
        author.organize(self.project.id, storylines=[{'name': '渡口往事', 'events': [EVENT, LONG]}])
        found = self.review(event=None, storyline='渡口往事')
        self.assertIn(f'“渡口”。逐章调用 review_event {{"event": {LONG}}}', found['readThrough'])
        self.assertEqual(Player.made, [])


if __name__ == '__main__':
    import unittest
    unittest.main()
