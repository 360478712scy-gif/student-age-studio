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


# ── what authors say, and what comes of it ──
# In the conversation, while the mod has one outline (《雨天》, 第 1 章“一起躲雨”, 第 2 章“还伞”) of which nothing is written: what comes of a message | while the outline is a draft | once it is
# agreed to | topics that have to come along | the title of the outline, when it is another | edit mode. 写: its chapters are asked for; -: nothing begins, nothing is agreed to.
MESSAGES = """
写第一章 | - | 写
按大纲写 | 写 | 写
按大纲开始写吧 | 写 | 写
就按这份大纲写 | 写 | 写
就按《雨天》写第一章 | 写 | 写
把《雨天》剩下的章都写完 | 写 | 写
大纲没问题，开始写正文吧 | 写 | 写
雨天那条线，照大纲把第一章写出来 | 写 | 写
帮我把大纲里的第二章写了，短一点 | 写 | 写
写第二章，结尾要轻松一点 | - | 写
接下来写第二章 | - | 写
接着写下一章 | - | 写
继续写后面的章节 | - | 写
剩下的两章都写了吧 | - | 写
全部写完 | - | 写
大纲就这样定了，写吧 | 写 | 写
大纲OK 可以开始写了 | 写 | 写
按大纲把每一章都写出来，对话自然一点 | 写 | 写
第一章可以写了 | - | 写
你写第二章，第一章我自己来 | - | 写
把第一章的对话写出来 | - | 写
现在请写第一章 | - | 写
大纲我写好了，你按大纲写第一章吧 | 写 | 写
按大纲写第一章，注意几点：1、薛诗蕾不要一上来就热情；2、下雨的声音要写出来；3、最后不要表白 | 写 | 写
先别写，大纲我再想想 | - | -
大纲先放着，暂时不写 | - | -
第二章先别写 | - | -
先不要开始写，我还没看完 | - | -
剩下的我自己写 | - | -
明天再写第二章 | - | -
等我把大纲改完再写 | - | -
晚点再写吧，先聊聊人物 | - | -
不要按这个大纲写 | - | -
大纲不要了，写点别的 | - | -
先不按大纲写，我还要想想 | - | -
大纲改一下再写 | - | -
第二章不写了 | - | -
按大纲写第一章？我再考虑一下 | - | -
要不要现在就开始写第一章呢 | - | -
今天先到这里，后面的以后再写 | - | -
把大纲写详细一点 | - | -
帮我把大纲写完 | - | -
大纲写得不错 | - | -
大纲第二章改成在图书馆 | - | -
大纲里第二章的选项写具体一些 | - | -
给罗晓纯写个大纲 | - | - | 大纲写法
再写一份大纲，关于毕业旅行 | - | - | 大纲写法
写第二章的大纲 | - | -
大纲先写三章 | - | -
大纲里写了第二章 | - | -
大纲先定下来，然后写第一章吧 | 写 | 写
第二章的标题写错了，应该叫《还你伞》 | - | -
第二章写到哪了 | - | -
大纲里写没写她妈妈 | - | -
你觉得第一章怎么写比较好 | - | -
第一章写得太短，帮我加长 | - | -
大纲里每章写清楚发生在哪一年 | - | -
照着大纲的格式给罗晓纯也写一份 | - | -
继续画薛诗蕾的立绘 | - | - | 画风 立绘
接着给薛诗蕾写几条短信 | - | - | 其他内容
继续检查有没有问题 | - | - | 检查与修复
接着配乐 | - | - | 配乐规律
开始做一个新物品：红豆糖水 | - | - | 其他内容
剩下的错别字也改掉 | - | - | 润色规范
下一章先不急，先把人物立绘画了 | - | - | 画风 立绘
继续润色《放学后》 | - | - | 润色规范
写一条罗晓纯的支线，和雨天那条没关系 | - | - | 大纲写法
写一段雨天的戏，她把伞借给我 | - | - | 剧情流程
给雨天这条线的背景音乐换一首 | - | - | 配乐规律
第一章的背景换成书店，别的不动 | - | -
开始吧 | - | -
谢谢，写得真好 | - | -
按《先别说再见》写第一章 | 写 | 写 |  | 先别说再见
把《我自己写的信》剩下的写完 | 写 | 写 |  | 我自己写的信
接着写《重新开始》的下一章 | 写 | 写 |  | 重新开始
《继续》的大纲改一下第二章 | - | - |  | 继续
写《不用等我》的第二章 | 写 | 写 |  | 不用等我
《开始的地方》配什么音乐好 | - | - | 配乐规律 | 开始的地方
给《写信》的第一章加一个选项 | - | - |  | 写信
《先别说再见》先别写 | - | - |  | 先别说再见
大纲我看了，整体可以，不过第二章我想改成两个人在图书馆碰见，她先把伞还我，再聊到昨天的事，你先把大纲改好，正文先不要写 | - | -
今天先到这里，第一章我自己写完了，你帮我看一下有没有错别字，别的不用动 | - | - | 润色规范
我想先把薛诗蕾的性格定下来再写大纲，你先帮我把她的人物介绍写了 | - | -
写第二章 | - | 写 |  |  | 编辑
第一章的好感加到 3 | - | - | 效果与数值 要点 |  | 编辑
接着改下一句 | - | - |  |  | 编辑
先别动大纲里的第二章 | - | - |  |  | 编辑
"""
# Typed on the card of that outline. 写: agreed, all chapters; 写1: only the first; 定: agreed, nothing is written yet; 改: it goes back and is shown once more; 改写: it goes back and is then written without
# another card; 等: nothing is decided.
ON_THE_CARD = """
可以 | 写
好，就这样写 | 写
嗯 | 写
没问题，开始吧 | 写
我觉得可以，写吧 | 写
按大纲写 | 写
ok | 写
不错，很喜欢，直接写吧 | 写
行，都写了吧 | 写
挺好的，就按这个来 | 写
对，写吧 | 写
好滴 | 写
好啊，两章一起写吧 | 写
感觉很满意，开始编写 | 写
可以，先不写 | 定
大纲先这样，正文我自己写 | 定
好的，明天再写 | 定
大纲可以，正文先别动 | 定
可以，先不要写 | 定
可以，改天写 | 定
大纲先这样 | 定
仅确认 | 定
可以，先写第一章看看 | 写1
只写第一章 | 写1
行，先写一章试试 | 写1
可以，第二章我写 | 写1
可以加一章结局 | 改
可以多一点冲突 | 改
第二章改成在图书馆 | 改
通过率太低 | 改
不行，太老套了 | 改
好像太长了 | 改
可以把第二章放到冬天吗 | 改
第一章不错，第二章不行 | 改
换成冬天的故事 | 改
要是第二章也下雨就好了 | 改
我再想想 | 等
可以，等我看完再说 | 等
等等，我自己改一下 | 等
可以，我还没看完 | 等
我改一下 | 等
我还要考虑一下 | 等
我得想想 | 等
先存着 | 等
可以，不过先等等 | 等
可以，第二章标题改成《多了一针》 | 改
可以，但是短一点 | 改
可以，第二章标题改成《多了一针》，直接写吧 | 改写
行，还伞换到车站，然后直接写 | 改写
"""
# A request for a story: whether its outline is shown before anything is written. RULES: the same with a rule in the long-term memory.
SHOWN = """
直接写一份大纲给我看 | 看
帮我直接写个大纲 | 看
写一条薛诗蕾的支线，她没和家里商量，直接改志愿去了外地 | 看
先出大纲，好感加多少不用问我 | 看
写一条线，旁白直接写动作，不要比喻 | 看
不用写思路了，直接出大纲 | 看
写一条雨天的线，直接写成两章，先给我看大纲 | 看
写一条薛诗蕾的线，不用给我看大纲，直接写 | 免
写一条支线，直接写吧，别问我了 | 免
写两章薛诗蕾的剧情，不用等我确认 | 免
大纲跳过，直接写正文 | 免
直接写一条薛诗蕾的支线，你定就好 | 免
"""
RULES = """
以后好感加多少不用问我，你来定 | 看
旁白直接写动作，不要写比喻 | 看
以后错别字直接改 | 看
以后短信不用给我看，直接发 | 看
以后先出大纲再写 | 看
以后配乐不用等我确认 | 看
以后写剧情不用出大纲，直接写 | 免
以后剧情直接写，不用问我 | 免
写剧情不用等我确认 | 免
"""
WORDING = """
薛诗蕾那段太生硬了，改自然一点 | 只润色
读起来不顺，帮我顺一下 | 只润色
台词口语化一点 | 只润色
改得自然一些，别改剧情 | 只润色
别扭，换个说法 | 只润色
读起来怪怪的，帮我重新写 | 不止
这段有点生硬，让她先生气再原谅我 | 不止
改得更像原版，把结局改成分手 | 不止
润色一下，结尾补上她道歉 | 不止
口语化一点，把第三句删掉 | 不止
润色，顺便把结局改了 | 不止
自然一点，不要一上来就表白 | 不止
"""
# How many lines a chapter gets by it at most, about; -: nothing was said of that.
LENGTHS = """
写一条薛诗蕾的线，每章八百字左右 | 33
写一条薛诗蕾的线，每章一千字 | 42
写一条薛诗蕾的线，每章不超过五百字 | 21
写一条薛诗蕾的线，每章别写太长 | 25
写一条薛诗蕾的线，短小一点 | 25
写一条薛诗蕾的线，每章三十句 | 30
写五章薛诗蕾的剧情，全部加起来五千字 | 42
写一条线，她给我写了一封三千字的信 | -
写一条线，罗晓纯要写八百字检讨 | -
"""
# What a message calls by its name, in a mod with these names.
MOD = {'剧情线': ['广播站', '日常', '薛诗蕾'], '大纲': ['雨天', '开始'], '事件': ['放学后', '生日', '停刊', '还伞', '第一次见面', '继续', '考试', '旧磁带', '车站', '结局'], '人物': ['江小满', '老师', '邓一舟'], '物品': ['雨伞', '红豆糖水', '磁带', '信']}
NAMES = """
广播站这条线从头到尾过一遍 | 广播站
广播站太长了，砍一章 | 广播站
把停刊的结尾改一下 | 停刊
《生日》的好感加多了 | 生日
他生日那天送她红豆糖水 | 红豆糖水
给放学后补一段 | 放学后
放学后她来找我，两个人去吃粉 | -
继续 | -
接着写还伞 | 还伞
让江小满在第一次见面里多说两句 | 第一次见面，江小满
小满的台词太少了 | 江小满
加点日常的互动 | -
日常这条线的事件太散了 | 日常
考试前一天晚上她打电话来 | -
“考试”改到初三 | 考试
旧磁带这个事件触发不了 | 旧磁带
磁带卖五块钱 | 磁带
把雨伞给她 | 雨伞
她没带雨伞 | -
老师进来了，大家安静 | -
《雨天》的大纲再改改 | 雨天
雨天那条线先别动 | 雨天
下雨天她没带伞 | -
开始吧 | -
把那封信拿给他 | -
《信》的图标换一个 | 信
邓一舟和江小满吵架 | 江小满，邓一舟
在车站碰见他 | -
把事件车站删掉 | 车站
检查旧磁带和停刊 | 旧磁带，停刊
你觉得结局怎么样 | -
加一个悲伤的结局 | -
"""
rows = lambda table: [[x.strip() for x in line.split(' | ')] for line in table.strip().split('\n')]
ROW = {'title': '雨天', 'events': [{'title': '一起躲雨'}, {'title': '还伞'}]}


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

    def test_only_a_clear_yes_is_a_yes(self):
        """Every clause of a yes consists of words that are known. One word more, and the outline goes back instead of being written."""
        for words, wanted in rows(ON_THE_CARD):
            how, numbers = story.answered(words, ROW, [1, 2])
            self.assertEqual({'write': '写' + ''.join(map(str, numbers or [])), 'only': '定', 'wait': '等', 'says': '改', 'then': '改写' if story.waived(words) else '改'}[how], wanted, words)
        for words, how in (('可以，第二章加一处波折', 'then'), ('其余不变，第一章放到秋天', 'then'), ('可以，直接写吧，不用大纲', 'then'), ('没问题，开始吧', 'write'), ('要不换成冬天的故事吧', 'says'), ('可以再轻松一点', 'says'), ('行不行啊？', 'says'), ('确认一下第二章的时间', 'says')):
            self.assertEqual(story.answered(words)[0], how, words)
        self.assertEqual([story.answered(t, ROW, left) for t, left in (('先写下一章', [2]), ('第一章先写', [2]), ('剩下的写了吧', [1, 2]))], [('write', None), ('only', None), ('write', None)], 'what is written already is not written again')

    def test_permission_covers_what_it_is_about(self):
        for table, rule in ((SHOWN, False), (RULES, True)):
            for words, wanted in rows(table):
                self.assertEqual('免' if story.waived(words, rule=rule) else '看', wanted, words)
        for words, wanted in (('以后改台词不用给我看方案', True), ('以后错别字直接改', False)):  # a few lines instead of a story
            self.assertEqual((story.waived(words, False, True), story.waived(words, True, True)), (wanted, False), words)
        self.assertEqual([story.waived(t, False) for t in ('加一段吵架的戏，直接加就行', '给放学后补一段，不用给方案', '给放学后补一段')], [True, True, False])

    def test_going_over_the_words_is_not_changing_the_story(self):
        for words, wanted in rows(WORDING):
            self.assertEqual('只润色' if rules.about(words) == {'polish'} else '不止', wanted, (words, rules.about(words)))
        self.assertTrue({'polish', 'passage'} <= rules.about('润色一下，结尾补上她道歉'))
        self.assertEqual([rules.about(t) for t in ('重新润色一遍', '有几句不通顺，帮忙改改', '润色一下，让台词更通顺')], [{'polish'}] * 3)

    def test_how_long_it_is_to_be_arrives_in_every_way_of_saying_it(self):
        import studio_chapter
        class Session: ledger = None
        for words, wanted in rows(LENGTHS):
            Session.data = {'items': [{'k': 'user', 'text': words}]}
            size = studio_chapter._wished(story.length(Session, 'create_events')[0], True, 5)  # in an outline of five chapters
            self.assertTrue(size is None if wanted == '-' else size and size[0] <= int(wanted) <= size[2] + 1, (words, size))

    def test_the_window_and_the_everyday_words_bring_what_they_take(self):
        class Session: data = {}
        def brought(text, page='总览 › 总览', work='story', **more):
            Session.data = {'items': [{'k': 'user', 'text': text}], 'work': work}
            return rules.for_message(Session, text, {'page': page, 'items': [], **more})[0]
        for text, wanted in (('生成一张背景：傍晚的渡口', ['画风 背景']), ('生成一张 CG：两个人在船尾看江', ['画风 CG']), ('对照画面重新编排当前事件的演出：站位、朝向、表情与动作，并补全缺少的背景、音效和背景音乐。', ['配乐规律', '演出 要点']), ('这一段演出不好看，让他们动起来', ['演出']), ('让罗晓纯发条动态', ['写作规范 要点', '人物 罗晓纯', '其他内容']), ('做一个新物品：红豆糖水，小卖部能买', ['其他内容']),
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
                for _ in range(2):  # it brings what it takes, and a chapter that is far too short goes back twice
                    got = self.call(tool, **given) if got.get('code') == 'read_first' else got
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
            self.assertIn('大纲还是草稿', self.write_chapters('after')['error'], 'a chapter is not written past its outline')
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

    def test_an_outline_with_a_wish_in_it_is_shown_once_more(self):
        """“可以，第二章标题改成《多了一针》” is no order to write, and nobody has seen the outline with the wish in it. The wish is not lost when the answer ends before that."""
        self.reply = '可以，第二章标题改成《多了一针》'
        self.answer(lambda: self.assertIn('再给作者看一次', self.propose(kind='大纲', title='雨天', events=CHAPTERS)['next']), '出一份大纲')
        self.assertEqual((self.outline()['state'], self.ordered), ('草稿', []))
        self.reply = 'write'
        self.answer(lambda: self.propose(kind='大纲', outline=1, events=[{'key': 'after', 'title': '多了一针'}]), '继续')
        self.assertIn('第二章标题改成《多了一针》', self.told[-1])
        self.assertEqual((self.outline()['state'], len(self.questions), len(self.ordered)), ('已确认', 2, 1))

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
        def write():
            self.said = self.call('write_chapters', outline=2)
        self.answer(write, '《还没定》的大纲，第一章写得怎么样？')
        self.assertEqual((self.said['code'], self.outline('2')['state']), ('not_agreed', '草稿'), 'a question agrees to nothing')
        self.answer(write, '就按《还没定》写第一章')
        self.assertEqual((self.said.get('accepted'), self.outline('2')['state'], self.ordered[-1]['keys']), (True, '已确认', ['x']), 'whoever wants it written has agreed to it')

    def lay(self, state='草稿', title='雨天', key='1', **more):
        """An outline that is in the mod already."""
        path = self.project.path / 'StudentAgeStudio/outlines.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({key: studio_outline.clean({'title': title, 'state': state, 'events': CHAPTERS, 'helped': True, **more}, 1)}, ensure_ascii=False), encoding='utf-8')
        return path

    def hears(self, text, work='story', page=None):
        """What the editor makes of a message in a new conversation: (what the model is told, the topics that come along)."""
        self.begin(guides=True)
        self.session.data['work'] = work
        item = {'k': 'user', 'text': text, 'files': [], 'context': page or {}}
        self.session.data['items'].append(item)
        return rules.context(self.helper, self.session, item), item.get('topics') or []

    def test_nothing_begins_because_a_word_was_in_a_message(self):
        for text, draft, agreed, *more in rows(MESSAGES):
            topics, title, work = [*more, '', '', ''][:3]
            for state, wanted in (('草稿', draft), ('已确认', agreed)):
                path = self.lay(state, title or '雨天')
                before = path.read_bytes()
                told, brought = self.hears(text, 'edit' if work else 'story')
                self.assertEqual(path.read_bytes(), before, 'a message changes nothing in the mod')
                self.assertNotIn('作者要求编写已确认', told, 'what the author wants stands in their own words')
                ordered = 'write_chapters' in told and story.at_hand(self.helper, self.session, text)[1] == []
                story.taken_as_agreed(self.helper, self.session, 1)  # somebody sets out to write, whatever the words were
                self.assertEqual((ordered, self.outline()['state']), (wanted == '写', '已确认' if '写' in (wanted, '' if state == '草稿' else '写') else '草稿'), (state, text, told))
                if topics and state == '已确认':
                    self.assertIn(topics, brought, text)
        self.lay('草稿')
        for text in ('《雨天》接着写两个人去图书馆', '大纲没问题'):
            self.assertIn('《雨天》（编号 1）是草稿，作者尚未确认', self.hears(text)[0], 'in doubt there is information')

    def test_what_is_typed_on_the_outline_card_starts_no_more_than_it_says(self):
        for n, (self.reply, orders, state, said) in enumerate((('可以，先写第一章看看', ['rain'], '已确认', '逐章编写'), ('可以加一章结局', None, '草稿', '作者的意见'), ('可以，等我看完再说', None, '草稿', '暂未决定'), ('大纲先这样，正文我自己写', None, '已确认', '暂不编写'), ('按大纲写', ['rain', 'after'], '已确认', '逐章编写'))):
            self.begin()
            self.ordered.clear()
            (self.project.path / 'StudentAgeStudio/outlines.json').unlink(missing_ok=True)
            self.answer(lambda: self.assertIn(said, self.propose(kind='大纲', title='雨天', events=CHAPTERS)['answer']), '出一份大纲')
            self.assertEqual(([o['keys'] for o in self.ordered], self.outline()['state']), ([orders] if orders else [], state), self.reply)
        self.reply = '可以，等我看完再说'
        self.begin()
        (self.project.path / 'StudentAgeStudio/outlines.json').unlink()
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        self.ordered.clear()
        self.answer(lambda: self.assertTrue(self.call('write_chapters', outline=1)['accepted']), '看完了，写吧')
        self.assertEqual((self.outline()['state'], len(self.ordered)), ('已确认', 1), 'they can mean nothing but the outline that was just shown')

    def test_a_request_for_an_outline_shows_it_and_orders_no_chapter(self):
        self.reply = None
        for text in ('直接写一份大纲给我看', '写一条薛诗蕾的支线，她没和家里商量，直接改志愿去了外地'):
            (self.project.path / 'StudentAgeStudio/outlines.json').unlink(missing_ok=True)
            self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), text)
            self.assertEqual((len(self.questions), self.outline()['state'], self.ordered), (1, '草稿', []), text)
            self.questions.clear()
        self.answer(lambda: self.assertIn('不需要再确认', self.propose(kind='大纲', title='晴天', events=[{**CHAPTERS[1], 'key': 'x', 'title': '另一章', 'after_option': None}])['answer']), '出一份大纲，不用等我确认')
        self.assertEqual((self.questions, self.outline('2')['state'], self.ordered), ([], '已确认', []), 'who asks for an outline has not asked for its chapters')

    def test_a_rule_counts_for_what_it_says_and_only_while_the_memory_is_on(self):
        def rule(text):
            for r in self.helper.memory.state()['rows']:
                self.helper.memory.change({'action': 'delete', 'id': r['id'], 'only': True})
            self.answer(lambda: self.call('remember', kind='rule', scope='all', text=text, said=text), text)
            self.begin()
        lines = {'lines': self.LINES}
        free = lambda tool, given: self.answer(lambda: self.gates.append(story.gate(studio_mcp.LiveHandler(self.helper, self.session), tool, given) == ''), '写一段')
        for text, whole, few in (('以后写剧情不用出大纲，直接写', True, True), ('以后错别字直接改', False, False), ('以后改台词不用给我看方案', False, True)):
            rule(text)
            self.gates = []
            free('add_lines', {'event': EVENT, **lines})
            self.begin()
            free('create_events', {'events': [{'title': '借伞', **lines}]})
            self.assertEqual(self.gates, [few, whole], text)
        rule('以后写剧情不用出大纲，直接写')
        self.helper.memory.change({'action': 'switch', 'on': False})
        self.gates = []
        free('create_events', {'events': [{'title': '借伞', **lines}]})
        self.assertEqual(self.gates, [False], 'switched off, it is no rule')

    def test_a_draft_of_the_author_is_not_overwritten_by_a_proposal(self):
        mine = [{'key': f'k{n}', 'title': f'第 {n} 天', 'when': '社交时', 'who': '薛诗蕾', 'time': {'grade': '初一'}, 'plot': f'自己写的剧情 {n}。'} for n in range(1, 5)]
        change = lambda: self.propose(kind='大纲', outline=1, events=[{'key': 'k1', 'plot': '助手写的剧情。'}], remove=['k3', 'k4'])
        there = lambda: ([e['plot'] for e in self.outline()['events']], 'next' in self.outline(), self.outline()['state'])
        for self.reply, waits in (('no', False), ('第三章不能删', True), (None, True)):
            self.lay(events=mine)
            self.begin()
            self.questions.clear()
            self.answer(change, '看看这份大纲能不能更紧凑')
            self.assertEqual(there(), ([e['plot'] for e in mine], waits, '草稿'), self.reply)
            self.assertEqual({c['what'] for c in self.questions[0]['was']}, {'修改', '移除'}, 'the card says what would change')
        self.helper.answer({'id': self.session.id, 'ask': self.questions[0]['id'], 'value': 'no'})  # the same card, answered late
        self.assertEqual(there(), ([e['plot'] for e in mine], False, '草稿'))
        self.reply = None
        self.begin()
        self.answer(change, '按大纲写第一章，不用问我')
        self.assertEqual(there(), ([e['plot'] for e in mine], True, '草稿'), 'to write without asking is not to change the outline without asking')
        self.reply = 'only'
        self.answer(lambda: self.propose(kind='大纲', outline=1), '还是紧凑一点吧')  # the proposal that waits, shown once more
        self.assertEqual(there(), (['助手写的剧情。', '自己写的剧情 2。'], False, '已确认'))
        self.questions.clear()
        self.answer(lambda: self.propose(kind='大纲', outline=1, events=[{'key': 'k2', 'plot': '再短一点。'}]), '第二章再短一点，改好就行，不用等我确认')
        self.assertEqual((there()[0][1], self.questions), ('再短一点。', []), 'here it is')

    def test_a_draft_of_this_conversation_makes_room_for_the_next_one(self):
        self.reply = '第二章改到书店'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        self.answer(lambda: self.propose(kind='大纲', outline=1, events=[{'key': 'after', 'plot': '在书店还伞。'}]), '改好了吗')
        self.assertEqual((self.outline()['events'][1]['plot'], 'next' in self.outline(), 'was' in self.questions[-1]), ('在书店还伞。', False, False))
        self.edit_outline(lambda row: row['events'][0].update(plot='作者改过的一章。'))
        self.reply = 'no'
        self.answer(lambda: self.propose(kind='大纲', outline=1, events=[{'key': 'rain', 'plot': '又是助手的。'}]), '再改改')
        self.assertEqual(self.outline()['events'][0]['plot'], '作者改过的一章。', 'from here on it holds work of the author')

    def test_an_event_that_was_prepared_from_the_outline_takes_its_chapter(self):
        """手动编写 of a later chapter makes the events before it as well, without a word in them."""
        self.agreed()
        blank = {**self.read('EvtCfg')[str(EVENT)], 'talkId': [], 'condition': []}
        self.author(EvtCfg={'set': {'1168105': {**blank, 'id': 1168105, 'title': '一起躲雨'}}, 'remove': [], 'base': {}})
        self.edit_outline(lambda row: row['events'][0].update(link=1168105))
        self.begin()
        def work():
            self.assertIn('第 1 章“一起躲雨”（rain）', self.told[-1], 'it is still to be written')
            for part in (self.LINES, [{'text': '雨越下越大。'}, {'text': '屋檐滴着水。'}]):
                self.assertNotEqual(self.call('add_lines', event=1168105, lines=part).get('code'), 'not_agreed')
        self.answer(work, '把《雨天》第一章的对话写出来')
        self.assertEqual(sum(int(k) // 1000 == 1168105 for k in self.read('TalkCfg')), 4)
        self.answer(lambda: self.assertEqual(self.call('add_lines', event=1168105, lines=[{'text': '过了很久很久。'}, {'text': '天已经黑下来了。'}])['code'], 'not_agreed'), '再补一段')

    def test_a_message_brings_what_it_calls_by_its_name(self):
        """“广播站这条线从头到尾过一遍” was taken for the event that happened to be open."""
        self.write('EvtCfg', {1100001 + n: {'id': 1100001 + n, 'title': t, 'type': 1, 'talkId': [], 'condition': []} for n, t in enumerate(MOD['事件'])})
        self.write('PersonCfg', {30001 + n: {'id': 30001 + n, 'name': t, 'nicknames': ['小满'] if t == '江小满' else ['', '']} for n, t in enumerate(MOD['人物'])})
        self.write('ItemCfg', {5001 + n: {'id': 5001 + n, 'name': t} for n, t in enumerate(MOD['物品'])})
        side = self.project.path / 'StudentAgeStudio'
        side.mkdir(exist_ok=True)
        (side / 'event-folders.json').write_text(json.dumps({str(n): {'name': t, 'events': [1100000 + n, 1100001 + n]} for n, t in enumerate(MOD['剧情线'], 1)}, ensure_ascii=False), encoding='utf-8')
        (side / 'outlines.json').write_text(json.dumps({str(n): studio_outline.clean({'title': t}, n) for n, t in enumerate(MOD['大纲'], 1)}, ensure_ascii=False), encoding='utf-8')
        for text, wanted in rows(NAMES):
            told = ''.join(story.mentioned(self.helper, self.session, text))
            self.assertEqual(sorted(set(re.findall('“([^”]*)”（', told))), sorted(wanted.split('，') if wanted != '-' else []), text)
        told, topics = self.hears('广播站这条线从头到尾过一遍', page={'page': '剧本', 'items': [{'table': 'EvtCfg', 'id': '1100003', 'label': '事件', 'name': '停刊'}]})
        self.assertTrue('剧情线“广播站”（2 个事件，整条核对用 review_event {"storyline": "广播站"}）' in told and topics == ['检查与修复'], (told[:900], topics))
        self.assertRegex(rules.topic('检查与修复')['text'], r'(?s)^# 检查与修复\n\n## 一条剧情线[^\n]*\n\n1\. `review_event`.*?\n2\. `check_mod`.*?\n3\. 逐个事件')
        self.assertIn('事件“停刊”（编号 1100003）。作者说的是其中的剧情时以它为准', self.hears('停刊的结尾太急了')[0])
        self.assertNotIn('以它为准', self.hears('江小满这一句太平淡')[0], 'who names a person may speak of the event that is open')

    def test_an_outline_that_goes_back_is_held_against_the_wishes_of_the_author(self):
        broken = [{**CHAPTERS[0], 'who': '没有这个人'}, CHAPTERS[1]]
        def work():
            first, again = (self.propose(kind='大纲', title='雨天', events=broken) for _ in range(2))
            self.assertEqual(first['wishes'][1:], ['1. 写一条雨天的线', '2. 两章', '3. 从初一开始', '4. 每章都要有选项', '5. 薛诗蕾说“你先走吧，别等我”', '6. 最后不要表白'])
            self.assertNotIn('wishes', again, 'once')
        self.answer(work, '写一条雨天的线，两章，从初一开始，每章都要有选项，薛诗蕾说“你先走吧，别等我”，最后不要表白')
        self.begin()
        self.answer(lambda: self.assertNotIn('wishes', self.propose(kind='大纲', title='雨天', events=broken)), '写一条雨天的线，两章')

    def test_words_that_are_gone_over_and_lines_that_are_added(self):
        told = self.hears('润色一下，结尾补上她道歉')[0]
        self.assertTrue('有一项是润色' in told and '不受此限' in told and '句子不增加' not in told, told[:600])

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


class Director(base.Tool):
    """The model answers for the assistant as in the other tests, and for whoever goes over an event by its pictures with what the test says."""
    def prompt(self, parts):
        if '演出导演' not in self.rules:
            return super().prompt(parts)
        case = self.link['case']
        case.looked.append(parts[0]['text'])
        self.emit({'t': 'text', 'id': str(len(case.looked)), 'delta': case.directs() if '初稿的演出' in parts[0]['text'] else '完成'})


class Directs(base.Assisted):
    """direct_event: somebody who sees the stage goes over one event, because the author wants it."""
    def setUp(self):
        super().setUp()
        self.looked, self.directs = [], lambda: '[1] 薛诗蕾 转身\n[4] 薛诗蕾 摇晃'
        drivers = patch.dict(base.links.DRIVERS, {'acp': Director})
        drivers.start()
        self.addCleanup(drivers.stop)
        self.before = self.mod()

    def direct(self, **given):
        """The call as a tool makes it, with its row in the conversation."""
        row = lambda status, result='': self.helper._emit(self.session, {'t': 'tool', 'id': 'd', 'name': 'direct_event', 'ours': True, 'input': given, 'status': status, 'result': result})
        row('run')
        answer = self.call('direct_event', **given)
        row('bad' if 'error' in answer else 'ok', json.dumps(answer, ensure_ascii=False))
        self.answers.append(answer)

    def ask(self, **given):
        self.answers = []
        record = self.answer(lambda: self.direct(**given))
        return record, self.answers[0]

    def test_it_is_a_write_like_any_other_in_both_ways_of_working(self):
        for work in ('story', 'edit'):
            for mode, reply, asked, done in (('auto', None, 0, True), ('ask', 'allow', 1, True), ('ask', 'deny', 1, False), ('read', None, 0, False)):
                with self.subTest(work=work, mode=mode, reply=reply):
                    self.begin(mode)
                    self.session.data['work'], self.reply, self.questions, self.looked = work, reply, [], []
                    record, answer = self.ask(event='放学后', wish='紧张一点')
                    self.assertEqual((len(self.questions), bool(self.looked), bool(record), self.mod() != self.before), (asked, done, done, done))
                    if asked:
                        self.assertEqual((self.questions[0]['title'], self.questions[0]['detail'], self.questions[0]['mod'] == self.before), ('看画面排演出', '事件：放学后\n要求：紧张一点\n对照画面调整站位、朝向、表情与动作，台词不变', True))
                    if done:
                        self.assertEqual((answer['event'], answer['changed'], [r['content'] for r in self.read('TalkCfg').values()]), (EVENT, len(answer['done']), [r['content'] for r in self.before['TalkCfg.json'].values()]))
                        self.assertTrue(answer['done'][0].startswith('第 1 句“要不要说？”：') and '紧张一点' in self.looked[0])
                        self.assertTrue(next(i for i in self.session.data['items'] if i['k'] == 'tool')['work'], 'what was changed hangs on the row of the tool')
                        self.undo(record)
                        self.assertEqual(self.mod(), self.before)

    def test_nobody_looks_twice_at_the_same_and_a_failure_changes_nothing(self):
        def work():
            for wish in ('', '', '安静一点'):  # a program that has given up waiting calls once more
                self.direct(event=EVENT, wish=wish)
            base.studio_mcp.LiveHandler(self.helper, self.session).get_studio().edit_line(self.project.id, FIRST, text='说不说？')
            self.direct(event=EVENT, wish='安静一点')
        self.answers = []
        self.answer(work)
        asked = [text for text in self.looked if '初稿的演出' in text]
        self.assertEqual((len(asked), self.answers[0] == self.answers[1]), (3, True))
        there = self.mod()

        def lost():
            raise base.links.LinkError('连接已断开：工具已退出')
        for directs, said in ((lost, '没有写入，演出保持原样。连接已断开'), (lambda: self.helper.stop(self.session.id) and '', '没有写入：本次回复已经结束。'), (lambda: self.session.data.update(mode='read') or '[2] 薛诗蕾 转身', '没有写入：当前为“仅讨论”。')):
            self.directs = directs
            self.assertTrue(self.ask(event=EVENT, wish='再来')[1]['error'].startswith(said), self.answers)
            self.session.data['mode'] = 'auto'
            self.assertEqual(self.mod(), there)
        self.looked = []
        self.write('EvtCfg', {**self.read('EvtCfg'), '901002': {'id': 901002, 'title': '空的', 'type': 1, 'talkId': [], 'condition': [], 'effect': []}})
        for event, said in (('没有的事件', '找不到事件'), ('空的', '这个事件还没有对话。')):
            self.assertIn(said, self.ask(event=event)[1]['error'])
        self.assertEqual(self.looked, [])


if __name__ == '__main__':
    unittest.main()
