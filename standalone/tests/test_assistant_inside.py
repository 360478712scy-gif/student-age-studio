"""The assistant in the editor understands what the author wants, is told what it needs for it, and is not held up where nothing has to be agreed.
Each test stands for something that went wrong when both sides were played by hand (the numbers: plan of December 2026, BENCH.md)."""
import json
import re
import unittest
import zipfile
from unittest.mock import patch

import test_assistant as base
from test_assistant import CHAPTERS, EVENT, FIRST, api
import assistant_rules as rules
import assistant_story as story
import assistant_writer
import studio_craft
import studio_mcp
import studio_outline

topics = lambda text: re.findall(r'^〈(.+)〉$', text.replace('\\n', '\n'), re.M)


class Words(unittest.TestCase):
    """What a message says, without a mod."""

    def test_what_is_turned_down_or_stays_as_it_is_is_not_asked_for(self):
        for text, asked, not_asked in (('准备发了，从头到尾过一遍，对不上的都改好，台词不用润色，也别删东西', 'repair', 'polish'), ('要不润色一下吧', 'polish', 'repair'), ('润色就不用了，检查一下有没有断掉的', 'repair', 'polish'), ('整段搬到天台上去，表情、音乐都照旧', 'lines', 'sound'),
                                       ('检查有没有错别字', 'polish', 'repair'), ('错字改一下，触发不了的也修好', 'repair', 'new'), ('《换音乐》改成冬天发生', 'trigger', 'sound'), ('把演出配好，背景音乐别动', 'staging', 'sound'), ('不用画图，写剧情就行', 'new', 'draw')):
            found = rules.about(text)
            self.assertTrue(asked in found and not_asked not in found, (text, found))

    def test_a_family_word_is_only_the_protagonists_when_nobody_elses_family_is_meant(self):
        self.assertEqual([rules.people_in(t, ['江小满']) for t in ('她外公没有出船', '小满的外公话太少', '江小满外公来了', '罗晓纯的奶奶', '他说：“这是我外公的。”', '奶奶七十大寿', '你外公来了', '和大伯吵架')], [[], [], [], ['罗晓纯'], [], ['奶奶'], ['外公'], ['大伯']])

    def test_saying_that_something_is_to_be_told_is_not_saying_what(self):
        for open_, told in (('给放学后补一段', '后面再加几句，邓一舟说要请吃粉'), ('这段太短了，写长一点', '加两个选项，帮他修，或者笑他'), ('加一段吵架的戏', '把结尾改成两人一起走'), ('《船尾的风》感觉没写完，帮我写完', '薛诗蕾走之前回头说一句“明天见”')):
            self.assertLess(rules.tells(open_, ['放学后', '邓一舟']), 3, open_)
            self.assertGreater(rules.tells(told, ['放学后', '邓一舟']), 3, told)

    def test_a_yes_in_words_is_a_yes(self):
        for words, agrees, wish in (('可以，第二章标题改成《多了一针》，直接写吧', True, True), ('可以，直接写吧，不用大纲', True, False), ('没问题，开始吧', True, False), ('其余不变，第一章放到秋天', True, True), ('要不换成冬天的故事吧', False, None), ('好像太长了', False, None), ('对话太少', False, None),
                                    ('可以再轻松一点', False, None), ('可以，改好再给我看一下', False, None), ('行不行啊？', False, None), ('确认一下第二章的时间', False, None)):
            self.assertEqual((story.agrees(words), story.wish(words) if agrees else None), (agrees, wish), words)

    def test_the_window_and_the_everyday_words_bring_what_they_take(self):
        class Session: data = {}
        def brought(text, page='总览 › 总览', work='story', **more):
            Session.data = {'items': [{'k': 'user', 'text': text}], 'work': work}
            return rules.for_message(Session, text, {'page': page, 'items': [], **more})[0]
        for text, wanted in (('生成一张背景：傍晚的渡口', ['画风 背景']), ('生成一张 CG：两个人在船尾看江', ['画风 CG']), ('为当前事件补全演出：每句的登场位置、表情、动作，以及背景、音效和背景音乐。', ['配乐规律', '演出 要点']), ('让罗晓纯发条动态', ['写作规范 要点', '人物 罗晓纯', '其他内容']), ('做一个新物品：红豆糖水，小卖部能买', ['其他内容']),
                             ('后面再加几句，他说要请吃粉', [*rules.SMALL, '人物 主角']), ('这段太短了，写长一点', ['剧情流程']), ('把江伯改名叫江叔', ['检查与修复']), ('《换座位》和《没写完的信》先后调换一下', ['调整结构']), ('大纲一直没跟上，以写好的剧情为准对一遍', ['调整结构', '大纲写法'])):
            self.assertEqual(brought(text), wanted, text)
        self.assertEqual(brought('太贵了，改便宜些', '物品 › 商店'), ['其他内容'], 'the page says what it is about')
        self.assertEqual(brought('再大气一点', '素材 › 音乐与音效'), ['配乐规律'])
        self.assertEqual(brought('谢谢，这样就好', '物品 › 商店'), [])

    def test_one_text_travels_with_every_conversation_and_does_not_grow(self):
        self.assertLessEqual(len(rules.CORE), 838)
        for word in ('script', 'edit_line', 'write_chapters', 'save_messages', 'save_post', 'save_person', 'save_records', 'problems', 'unfinished', 'review_event'):  # 9: the chain of work an outside program is told
            self.assertIn(word, rules.CORE)


class Inside(base.Assisted):
    LINES = base.Story.LINES
    propose, outline, write_chapters, edit_outline = base.Story.propose, base.Story.outline, base.Story.write_chapters, base.Story.edit_outline

    def setUp(self):
        super().setUp()
        self.ordered, self.hints = [], {}
        for target, name, value in ((assistant_writer, 'run', lambda helper, s: self.ordered.append(s.data.pop('write'))), (studio_outline, 'advice', lambda *_: self.hints)):
            change = patch.object(target, name, value)
            change.start()
            self.addCleanup(change.stop)

    def agreed(self, answer='only', **more):
        """An outline of two chapters is in the mod."""
        self.reply = answer
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS, **more), '写一条雨天的剧情线，先出大纲')
        self.questions.clear()

    def raw(self, name, /, **given):
        """Every word of an answer."""
        return '\n'.join(c['text'] for c in self.helper.call(self.session, name, given)['content'])

    # ── 2 ──
    def test_no_answer_names_a_tool_that_is_not_there(self):
        there = {t['name'] for t in self.helper.tools(self.session)}
        for name, topic in rules._book()['topics'].items():
            told = set(re.findall(r'(?<![a-z_])[a-z]+(?:_[a-z]+)+(?![a-z_=])', rules.inside(topic['text']))) & {t['name'] for t in studio_mcp.TOOLS}
            self.assertLessEqual(told, there, name)
        self.assertEqual(rules.inside('先写 save_outline {"mod": "x", "outline": 2}，见 `save_outline`'), '先写 propose {"kind": "大纲", "mod": "x", "outline": 2}，见 `propose`（kind“大纲”）')
        self.agreed()
        def work():
            self.assertTrue(self.write_chapters('rain')['saved'])
            said = self.raw('get_outline', outline=1) + self.raw('read_guide', topic='调整结构')
            self.assertTrue('propose' in said and 'from_events=true' in said and 'save_outline' not in said)
        self.answer(work, '你来写第一章')

    def test_an_outline_follows_the_story_that_has_been_written(self):
        self.agreed()
        self.answer(lambda: self.assertTrue(self.write_chapters('rain')['saved']), '你来写第一章')
        event = self.outline()['events'][0]['link']
        self.author(EvtCfg={'set': {str(event): {**self.read('EvtCfg')[str(event)], 'title': '屋檐下'}}, 'remove': []})
        def work():
            first = self.propose(kind='大纲', outline='雨天', from_events=True)
            self.assertEqual([c['key'] for c in first['compare']], ['rain'])
            self.assertIn('还没有交给作者', first['next'])
            self.assertEqual(self.propose(kind='大纲', events=[{'key': 'rain', 'plot': '两人在屋檐下数雨点。'}])['answer'], '大纲已生效，不需要再确认。')
        self.answer(work, '大纲一直没跟上，以写好的剧情为准对一遍，直接改好就行，不用再等我确认')
        self.assertEqual((self.questions, [(e['title'], e['plot']) for e in self.outline()['events']][0], self.outline()['state'], self.ordered), ([], ('屋檐下', '两人在屋檐下数雨点。'), '已确认', []))

    # ── 3 ──
    def test_an_outline_that_went_back_is_sent_again_with_nothing_but_the_change(self):
        self.reply = 'only'
        def work():
            first = self.propose(kind='大纲', title='雨天', premise='一把伞', events=[{**CHAPTERS[0], 'who': None}, CHAPTERS[1]])
            self.assertEqual(([p['key'] for p in first['problems']], self.outline(), self.questions), (['rain'], None, []))
            self.assertEqual(self.propose(kind='大纲', events=[{'key': 'rain', 'who': '薛诗蕾'}])['answer'], '作者已确认大纲，暂不编写。')
        self.answer(work, '出一份大纲')
        self.assertEqual((self.outline()['premise'], [(e['key'], e['who'], e['plot']) for e in self.outline()['events']]), ('一把伞', [(e['key'], '薛诗蕾', e['plot']) for e in CHAPTERS]))

        def again():
            self.propose(kind='大纲', title='晴天', events=[{**CHAPTERS[0], 'who': '没有这个人'}, CHAPTERS[1]])
            self.assertEqual(self.propose(retry={'没有这个人': '薛诗蕾'})['answer'], '作者已确认大纲，暂不编写。')
        self.answer(again, '再出一份大纲')
        self.assertEqual(self.outline('2')['events'][0]['who'], '薛诗蕾')

    def test_what_was_wrong_before_does_not_hold_up_a_change(self):
        self.agreed()
        self.edit_outline(lambda row: row['events'][1].update(plot=''))
        self.reply = 'yes'
        def work():
            made = self.propose(kind='大纲', outline=1, events=[{'key': 'rain', 'title': '屋檐下'}])
            self.assertTrue(made['answer'].startswith('作者已确认大纲') and '“还伞”原来就有的问题' in made['notes'][0], made)
        self.answer(work, '大纲第一章改个名字')
        self.assertEqual(([e['title'] for e in self.outline()['events']], self.questions[0].get('problems')), (['屋檐下', '还伞'], None))

    def test_what_the_original_does_otherwise_is_said_once_and_never_to_the_author(self):
        self.hints, self.reply = {'advice': ['“雨天”的 2 章由按钮引出。'], 'fix': [{'key': 'after', 'when': '必选事件按钮'}]}, 'only'
        def work():
            first = self.propose(kind='大纲', title='雨天', events=CHAPTERS)
            self.assertEqual((first['advice'], self.outline(), self.questions), (self.hints['advice'], None, []))
            self.assertIn('暂不编写', self.propose(**json.loads(first['fix'].removeprefix('propose ')))['answer'])
        self.answer(work, '出一份大纲')
        self.assertEqual(([e['when'] for e in self.outline()['events']], '按钮引出' in json.dumps(self.questions, ensure_ascii=False)), (['社交时', '必选事件按钮'], False))

        def as_it_is():
            self.propose(kind='大纲', title='晴天', events=CHAPTERS)
            self.assertIn('暂不编写', self.propose(kind='大纲')['answer'], 'the author may want it like that')
        self.answer(as_it_is, '再出一份大纲')

    def test_whoever_needs_no_card_gets_none_and_the_editor_begins_to_write(self):
        self.answer(lambda: self.assertIn('逐章编写', self.propose(kind='大纲', title='雨天', events=CHAPTERS)['answer']), '给薛诗蕾写一条雨天的线，两章，不用给我看大纲，直接写')
        self.assertEqual((self.questions, self.outline()['state'], self.ordered), ([], '已确认', [{'outline': 1, 'keys': ['rain', 'after'], 'wish': ''}]))

    # ── 4 and 5 ──
    def test_a_change_the_author_has_described_waits_for_nobody(self):
        more = [{'speaker': '薛诗蕾', 'text': f'第 {n} 句话也不长。'} for n in range(30)]
        def tried(text, code, tool='add_lines', **given):
            def work():
                got = self.call(tool, **given)
                got = self.call(tool, **given) if got.get('code') == 'read_first' else got  # it brings what it takes
                self.assertEqual(got.get('code') or 'written', code, text)
            self.answer(work, text)
        tried('放学后的结尾加两句，薛诗蕾说风大，树叶在响', 'written', event=EVENT, lines=self.LINES)
        tried('给放学后补一段', 'not_agreed', event=EVENT, lines=self.LINES)
        tried('放学后的结尾加两句，薛诗蕾说风大', 'not_agreed', event=EVENT, lines=more)  # far more than was said
        tried('放学后，薛诗蕾发短信来道谢，问要不要一起走', 'written', 'save_messages', sender='薛诗蕾', messages=['今天谢谢你啦', '要不要一起走？'])
        chapter = {'events': [{'title': '借伞', 'when': '社交时', 'who': '薛诗蕾', 'time': '初一', 'lines': self.LINES}]}
        tried('写一段放学后下大雨，薛诗蕾没带伞，两个人在屋檐下等雨停的剧情', 'not_agreed', 'create_events', **chapter)  # a story of its own is shown first
        tried('写一段薛诗蕾借伞的剧情，直接写，不用大纲', 'written', 'create_events', **chapter)
        self.assertEqual(self.questions, [])

    def test_a_rule_that_nobody_has_to_ask_holds_in_every_conversation(self):
        self.answer(lambda: self.call('remember', kind='rule', scope='all', text='写剧情前不必提交大纲。', said='以后写剧情不用出大纲，直接写'), '以后写剧情不用出大纲，直接写')
        self.begin()
        self.answer(lambda: self.assertNotEqual(self.call('create_events', events=[{'title': '借伞', 'when': '社交时', 'who': '薛诗蕾', 'time': '初一', 'lines': self.LINES}]).get('code'), 'not_agreed'), '写一段借伞的剧情')

    def test_what_is_typed_on_the_card_of_an_idea_is_heard(self):
        for self.reply, opens, leads in (('可以，直接写吧，不用大纲', True, 'create_events'), ('可以，第二章加一处波折', False, '大纲'), ('可以', False, '大纲')):
            self.begin()
            made = {}
            def work():
                made.update(self.propose(kind='思路', text='两人共撑一把伞，后来还伞。'))
                self.assertEqual(story.gate(studio_mcp.LiveHandler(self.helper, self.session), 'create_events', {'events': [{'title': '借伞', 'lines': self.LINES}]}) == '', opens, self.reply)
            self.answer(work, '有个想法：两个人共撑一把伞')
            self.assertIn(leads, made['next'])
        self.begin()
        self.reply = '可以，但是短一点'
        def plan():
            self.assertIn('不必再次提交', self.propose(kind='方案', text='在“放学后”结尾加两句。')['next'])
            self.assertTrue(self.call('add_lines', event=EVENT, lines=self.LINES)['saved'])
        self.answer(plan, '补一段')

    def test_the_words_of_the_author_are_written_as_they_are(self):
        lines = [('薛诗蕾', '今天的风好大呀，帽子都要吹跑了。'), ('主角', '你抓紧一点，前面还要过桥。'), ('薛诗蕾', '那你走前面，我躲在你后面。'), ('主角', '行，掉下去我可不捞你。')]
        chapter = {'events': [{'title': '过桥', 'when': '社交时', 'who': '薛诗蕾', 'time': '初一', 'lines': [{'speaker': who, 'text': words} for who, words in lines]}]}
        def work():
            first = self.call('create_events', **chapter)
            self.assertEqual((first['code'], [t for t in topics(first['error']) if t.startswith(('写作规范', '人物'))], '还差' in first['error']), ('read_first', [], False), 'nobody goes over them or wants more')
            self.assertTrue(self.call('create_events', **chapter)['saved'])
            self.assertTrue(story.length(self.session, 'add_lines')[1])
        self.begin(guides=True)
        self.answer(work, '把这段放进新事件里：\n' + '\n'.join(f'{who}：{words}' for who, words in lines))

    # ── 6 ──
    def test_a_yes_with_a_wish_confirms_the_outline_with_the_wish_in_it(self):
        self.reply = '可以，第二章标题改成《多了一针》，直接写吧'
        def work():
            made = self.propose(kind='大纲', title='雨天', events=CHAPTERS)
            self.assertIn('"outline": 1', made['next'])
            self.assertIn('先把改动写进大纲', self.write_chapters('after')['error'])
            self.assertIn('逐章编写', self.propose(kind='大纲', outline=1, events=[{'key': 'after', 'title': '多了一针'}])['answer'])
        self.answer(work, '出一份大纲')
        self.assertEqual(([e['title'] for e in self.outline()['events']], self.outline()['state'], len(self.questions), len(self.ordered)), (['一起躲雨', '多了一针'], '已确认', 1, 1))

    def test_a_yes_does_not_cover_another_story(self):
        self.reply = '可以，换个地方'
        def work():
            self.propose(kind='大纲', title='雨天', events=[*CHAPTERS, {**CHAPTERS[1], 'key': 'third', 'title': '晴天', 'after_option': None}])
            self.reply = 'no'
            self.assertEqual(self.propose(kind='大纲', outline=1, events=[{'key': k, 'plot': '完全是另一个故事。'} for k in ('rain', 'after', 'third')])['answer'], '作者没有采用。')
        self.answer(work, '出一份大纲')
        self.assertEqual((len(self.questions), self.ordered), (2, []))

    def test_a_wish_that_was_not_put_in_is_remembered_with_the_next_message(self):
        self.reply = '可以，第二章标题改成《多了一针》'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        self.answer(lambda: self.propose(kind='大纲', outline=1, events=[{'key': 'after', 'title': '多了一针'}]), '继续')
        self.assertIn('第二章标题改成《多了一针》', self.told[-1])
        self.assertEqual((self.outline()['state'], len(self.questions)), ('已确认', 1))

    # ── the three answers ──
    def test_the_three_answers_on_the_card_of_an_outline(self):
        for n, (self.reply, said, orders, state) in enumerate((('write', '由编辑器逐章编写', 1, '已确认'), ('yes', '由编辑器逐章编写', 1, '已确认'), ('only', '暂不编写', 0, '已确认'), ('no', '没有采用', 0, '草稿'), ('仅确认大纲', '暂不编写', 0, '已确认')), 1):
            self.ordered.clear()
            def work():
                self.assertIn(said, self.propose(kind='大纲', title=f'雨天{n}', events=[{**CHAPTERS[1], 'key': f'rain{n}', 'title': f'一起躲雨{n}', 'after_option': None}])['answer'])
                if self.reply in ('write', 'only'):  # whoever writes on all the same is told who does
                    refused = self.call('create_events', storyline=f'雨天{n}', events=[{'key': f'rain{n}', 'title': f'一起躲雨{n}', 'lines': self.LINES}])
                    self.assertIn('逐章编写' if self.reply == 'write' else '暂不编写', refused['error'])
            self.answer(work, '再出一份大纲')
            self.assertEqual((len(self.ordered), self.outline(str(n))['state'], [o['id'] for o in self.questions[-1]['options']]), (orders, state, ['write', 'only', 'no']), self.reply)

    def test_an_order_that_cannot_be_carried_out_is_explained(self):
        self.reply = 'write'
        def refuses(*_, **__): raise story._error('“一起躲雨”尚未填写剧情。请在大纲中填写后再编写。')
        with patch.object(assistant_writer, 'begin', refuses):
            self.answer(lambda: self.assertIn('尚未填写剧情', self.propose(kind='大纲', title='雨天', events=CHAPTERS)['notStarted']), '出一份大纲')
        self.assertEqual((self.outline()['state'], self.errors), ('已确认', []))

    def test_an_outline_of_the_author_is_made_an_outline(self):
        text = '第一章两个人在屋檐下躲雨，他把伞借给我。第二章我去还伞，他说不用还了，我们一起走回家，路上聊到昨天的雨，还有那只躲在屋檐下的猫，约好明天再去看它。'
        def work():
            self.assertIn('kind 写“大纲”', self.propose(kind='作者已说清', basis='给了大纲', said=text)['next'])
            self.assertEqual(self.write_chapters('rain')['code'], 'not_agreed')
        self.answer(work, text)

    # ── 7 and 8 ──
    def test_chapters_are_asked_for_whatever_the_outline_is_called(self):
        self.reply = 'only'
        self.answer(lambda: self.propose(kind='大纲', title='换座位', events=CHAPTERS), '出一份大纲')
        for text, meant in (('把《换座位》剩下的章写完', True), ('接着写下一章', True), ('把这段写完', False), ('《放学后》没写完，接着写', False), ('大纲《换座位》第二章改到书店', False)):
            self.assertEqual(story.at_hand(self.helper, self.session, text)[1] is not None, meant, text)
        self.assertIsNone(story.at_hand(self.helper, self.session, '接着写', {'items': [{'table': 'EvtCfg', 'id': EVENT}]})[1], 'the event that is open is meant')
        self.reply = 'no'
        self.answer(lambda: self.propose(kind='大纲', title='还没定', events=[{**CHAPTERS[1], 'key': 'x', 'title': '另一章', 'after_option': None}]), '再出一份大纲')
        story.at_hand(self.helper, self.session, '《还没定》的大纲，第一章写得怎么样？')
        self.assertEqual(self.outline('2')['state'], '草稿', 'a question agrees to nothing')
        self.assertIsNotNone(story.at_hand(self.helper, self.session, '就按《还没定》写第一章')[1])
        self.assertEqual(self.outline('2')['state'], '已确认', 'whoever wants it written has agreed to it')

    def test_a_card_that_is_answered_late_counts(self):
        self.reply = None
        self.answer(lambda: self.propose(kind='方案', title='风', text='在“放学后”结尾加两句。'), '给放学后补一段')
        card = next(i for i in self.session.data['items'] if i['k'] == 'ask')
        self.helper.answer({'id': self.session.id, 'ask': card['id'], 'value': 'yes'})
        self.assertEqual(json.loads(self.session.path.read_text(encoding='utf-8'))['items'][1]['answer'], 'yes')
        self.answer(lambda: self.assertTrue(self.call('add_lines', event=EVENT, lines=self.LINES)['saved']), '确认方案《风》，开始编写。')
        self.assertIn('作者已确认方案《风》', self.told[-1])

        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        self.edit_outline(lambda row: row.update(state='已确认'))
        self.answer(text='谢谢')
        self.assertTrue('作者已确认大纲《雨天》' in self.told[-1] and '"changes": []' not in self.told[-1])

    def test_what_was_agreed_before_a_break_need_not_be_agreed_again(self):
        self.reply = 'yes'
        self.answer(lambda: self.propose(kind='方案', text='加两句。'), '补一段')
        self.answer(lambda: self.assertTrue(self.call('add_lines', event=EVENT, lines=self.LINES)['saved']), '继续')
        self.answer(lambda: self.assertEqual(self.call('add_lines', event=EVENT, lines=[{'text': '过了很久很久。'}, {'text': '天已经黑下来了。'}])['code'], 'not_agreed'), '继续')  # it has been used

    # ── 10 ──
    def test_the_first_look_at_something_brings_its_topic(self):
        self.begin(guides=True)
        def work():
            self.assertEqual([topics(self.raw('describe_table', name='ItemCfg')) for _ in range(2)], [['其他内容'], []])
            self.assertEqual([topics(self.raw('set_options', talk_id=FIRST, options=[{'id': 7}])) for _ in range(2)], [['改动对话'], []], 'a call that went wrong')
        self.answer(work, '嗯')

    def test_a_picture_is_not_paid_for_before_its_style_is_known(self):
        self.helper.configure({'media': {'image': {'provider': 'ark'}}})
        self.begin(guides=True)
        with patch('assistant_media.picture', side_effect=story._error('没有连接')):
            self.answer(lambda: self.assertEqual([topics(self.raw('generate_image', prompt='a pier', size='背景')) for _ in range(2)], [['画风 背景'], []]), '嗯')

    # ── 11 and 12 ──
    def test_a_chapter_that_was_left_half_done_goes_back_once(self):
        """14: “写好了。” after a chapter that asks a question nobody can answer. The editor holds the loop: it says so once, and not when the author is being asked."""
        told, talk = [], [{'speaker': '薛诗蕾', 'text': f'第 {n} 句，今天的风好大呀。'} for n in range(9)]
        class Pen(base.Tool):
            def prompt(self, parts):
                told.append(''.join(p.get('text', '') for p in parts))
                if len(told) == 1:
                    super().prompt(parts)
        lacking = {'unfinished': ['篇幅：“放学路上”一次能看到 9 句，还差 32 句以上。add_lines {"event": 1}', '文字：……'], 'next': ''}
        def write(title):
            made = lambda: self.call('create_events', events=[{'title': title, 'when': '社交时', 'who': '薛诗蕾', 'lines': [{**x, 'text': title + x['text']} for x in talk]}])
            self.assertIn('events', next(m for m in (made(), made(), made()) if 'events' in m), 'too short is said once, then it is written')
        with patch.dict(base.links.DRIVERS, {'acp': Pen}), patch.object(studio_craft, 'unfinished', lambda *_, **__: lacking):
            self.session.data['work'] = 'edit'
            self.answer(lambda: write('放学路上'), '直接写一段放学路上的剧情，不用问我')
            self.assertEqual(len(told), 2)
            self.assertTrue('还差以下内容' in told[1] and '1. 篇幅' in told[1])
            told.clear(); lacking['unfinished'] = ['文字：……']
            self.answer(lambda: write('天台上'), '再写一段天台上的剧情')
            self.assertEqual(len(told), 1, 'words that could be better are no reason to begin again')

    def test_nobody_is_asked_for_more_than_the_author_wants(self):
        length = lambda tool, **given: story.length(self.session, tool, given)[1]
        self.session.data['work'] = 'edit'
        def edits():
            self.assertTrue(length('add_lines', event=EVENT) and length('review_event', event=EVENT))
            made = [self.call('create_events', events=[{'title': '借伞', 'when': '社交时', 'who': '薛诗蕾', 'time': '初一', 'lines': self.LINES}]) for _ in range(2)][1]['events'][0]['id']
            self.assertFalse(length('create_events') or length('add_lines', event=made), 'a story of its own is as long as one')
        self.answer(edits, '把这段写完，再加一个借伞的事件')
        self.begin()
        self.answer(lambda: self.assertEqual(story.length(self.session, 'create_events'), ('第一章短一点', True)), '重新写一遍吧，第一章短一点')
        self.answer(lambda: self.assertEqual(story.length(self.session, 'create_events'), ('每章约 30 句', False)), '写两章，每章约 30 句')

    # ── 13 and 16 ──
    def test_an_attached_text_can_be_read_over_every_connection(self):
        folder = self.root / 'given'
        folder.mkdir()
        (folder / '旧.txt').write_bytes('第一章：雨天'.encode('gb18030'))
        (folder / '长.md').write_text('好' * (rules.ATTACHED + 5), encoding='utf-8')
        with zipfile.ZipFile(folder / '大纲.docx', 'w') as file:
            file.writestr('word/document.xml', '<w:p><w:r><w:t>第一章 &amp; 雨天</w:t></w:r></w:p><w:p><w:r><w:t xml:space="preserve">第二章</w:t></w:r></w:p>')
        (folder / '坏.docx').write_bytes(b'nothing')
        with patch.object(self.helper, '_waiting', lambda given: (given['name'], folder / given['name'])):
            self.answer(lambda: self.assertTrue(story.gate(studio_mcp.LiveHandler(self.helper, self.session), 'create_events', {'events': [{'lines': self.LINES}]}) == ''), '按附件写，不用问我', files=[{'name': n} for n in ('旧.txt', '长.md', '大纲.docx', '坏.docx')])
        for word in ('第一章：雨天', '第一章 & 雨天\n第二章', '共 30005 字', '“坏.docx”没有可以直接读出的文字'):
            self.assertIn(word, self.told[-1])
        self.answer(lambda: self.assertEqual({k: v for k, v in self.call('read_guide', topic='附件 长.md 2').items() if k != 'attachment'}, {'part': 2, 'of': 2, 'text': '好' * 5}), '嗯')

    def test_the_next_tool_is_told_what_was_agreed_on_the_cards(self):
        self.reply = '可以，不过别提电话'
        self.answer(lambda: self.propose(kind='思路', title='等船', text='两个人在渡口等船。'), '写一条线')
        self.helper.manage({'action': 'change', 'id': self.session.id, 'link': 'another'})
        self.answer(text='继续')
        told = self.told[-1]
        self.assertTrue('提交思路《等船》：两个人在渡口等船。' in told and '用户：可以，不过别提电话' in told, told[:600])


if __name__ == '__main__':
    unittest.main()
