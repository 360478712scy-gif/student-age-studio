"""The editor writes an agreed outline chapter by chapter. A pen stands where Codex or Claude Code would be: the test says what it writes, for the
writer and for the second reader. The mod and the game are the made-up ones of the other tests."""
import contextlib
import json
import re
import threading
import unittest
import uuid
from unittest.mock import Mock, patch

from test_assistant import Assisted, api, assistant, changes, save_all, says
import test_studio_tools as game
import assistant_links as links
import assistant_writer as writer
import original_dialogue
import studio_author
import studio_chapter
import studio_craft
import studio_finish
import studio_outline
import studio_script
from storage_paths import game_cache

JAM = {'key': 'jam', 'title': '绞带', 'when': '社交时', 'who': '罗晓', 'time': {'grade': ['初二', '高三']}, 'plot': '课间，罗晓的复读机把旧磁带绞住了。她怕拆坏，又舍不得扔，问主角怎么办。', 'gains': '选“去修”：罗晓好感 +5',
       'choices': [{'key': 'fix', 'text': '去修', 'leads': '约好去修带'}, {'key': 'pen', 'text': '用铅笔卷回', 'leads': '卷回但走音'}]}
RAIN = {'key': 'rain', 'title': '走廊录音', 'when': '社交时', 'who': '罗晓', 'time': {'grade': ['初三', '高三']}, 'after_option': 'jam.fix', 'plot': '放学遇雨，两人在走廊避雨，她录下雨声。', 'gains': '无'}
PLAN = '【分场】\n1｜教室｜主角、罗晓｜听磁带｜她拿出复读机；带子绞住了；她看着主角\n2｜走廊｜主角、罗晓｜等铃｜她怕拆坏；说起奶奶；两人决定\n'


def scene(n, place, lines, tail=''):
    """Lines as the original has them: long narration out of the eyes of the player, long and short speech, a protagonist who stammers."""
    told = '你本来只想过来借块橡皮，没想到怀里一下多了台复读机，你以为又要替她写作业，第 {}{} 次想溜都没有溜成。'
    said = ('罗晓（高兴）：这是第 {}{} 句话，我讲了好久好久，奶奶留下来的带子真的就只剩这么一盘了！', '主角：（挠头）我、我听见第 {}{} 句了！')
    return f'【第 {n} 场】\n【背景：{place}】\n【气氛：轻松日常／朋友玩闹】\n' + '\n'.join((told, *said)[i % 3].format(n, i) for i in range(lines)) + tail


FIX, WIND = '- 去修 【效果：罗晓好感 +5】\n  罗晓（高兴）：那放学就去。\n  你点了点头。\n', '- 用铅笔卷回\n  罗晓：也行，我找支铅笔。\n  你翻了半天笔袋。\n'
ASKS = '\n罗晓（担心）：你说怎么办？\n' + FIX + WIND + '你回到座位上，还没想通自己是怎么答应下来的。'
FIRST = PLAN + scene(1, '教室', 24) + '\n' + scene(2, '教室', 24, ASKS) + '\n【完】'
SECOND = PLAN + scene(1, '教室', 24) + '\n' + scene(2, '教室', 26, '\n你一路小跑回家，才想起伞还在她手里。') + '\n【完】'
BRIEF, SMALL = '每章 12 句左右', {1: scene(1, '教室', 6, ASKS) + '\n【完】', 2: scene(1, '教室', 9, '\n你一路小跑回家，才想起伞还在她手里。') + '\n【完】'}  # where length is not what a test is about: a wish of the author, and what is written then


NAMES = {'apart': False, 'who': '梁超', 'people': ['梁超', '罗晓'], 'attrs': ['心情', '信任'], 'goods': ['旧伞']}


class Texts(unittest.TestCase):
    """What models hand back is hardly ever exactly what they were asked for."""
    def test_scenes_are_found_however_they_are_marked(self):
        body = '【背景：教室】\n罗晓：早。\n铃响了。'
        for answer in (f'好的。\n{PLAN}【第 1 场】\n{body}\n【第 2 场】\n{body}\n【完】\n以上是全文。', f'```\n{PLAN}**【第一场】**\n{body}\n### 第二场\n{body}\n【完】\n```', f'{PLAN}【第1场：教室】教室\n{body}\n【第2场】\n{body}', PLAN + body + '\n' + body):
            found, owed = writer.handed(answer)
            self.assertEqual((sorted(found), {writer.long(v) for v in found.values()}, owed), ([1, 2], {2}, []), answer[:30])
        self.assertEqual(writer.handed(f'{PLAN}【第 1 场】\n{body}\n【第 2 场】\n罗晓：我们')[1], [2], 'it broke off in the middle')
        self.assertEqual(writer.handed(f'{PLAN}【第 1 场】\n{body}')[1], [2], 'announced and never written')
        self.assertEqual(writer.handed('抱歉，无法完成该请求。'), ({}, []))
        self.assertEqual(writer.handed('【第 1 场】\n白雨：早。\n白雨：早。\n罗晓：' + '白雨，我讲了好久好久。' * 12 + '\n【完】')[0][1].count('\n'), 2, 'the protagonist has no name, nothing stands there twice, and what is too long is parted')

    def test_changes_are_taken_line_by_line_and_never_cost_a_choice(self):
        text = '你走进教室。\n罗晓：怎么办？【效果：好感 +1】\n- 去修\n  罗晓：好。\n- 不修\n铃响了。'
        for answer, wanted, whole in (
                ('[1] 你一路跑进教室。\n**[4]** 罗晓：太好了。\n[4+] 你点点头。\n[6-]\n[5] =', (), '你一路跑进教室。\n罗晓：怎么办？【效果：好感 +1】\n- 去修\n  罗晓：太好了。\n  你点点头。\n- 不修'),
                ('1 你一路跑进教室。\n2 罗晓：你说呢？', (), text.replace('你走进', '你一路跑进').replace('怎么办', '你说呢')), ('[3] - 走吧\n[5-]\n[99] 没有这一行\n[1] 早。', (), text.replace('你走进教室', '早')),
                ('[5] - 用铅笔卷回\n[5+] 罗晓：也行。', ['用铅笔卷回'], text.replace('- 不修', '- 用铅笔卷回\n  罗晓：也行。')), ('没有要改的。', (), text), ('【第 1 场】\n' + text.replace('铃响了', '铃又响了') + '\n【完】', (), text.replace('铃响了', '铃又响了'))):
            self.assertEqual(writer.played(writer.mended(text, answer, wanted)), whole, answer)

    def test_what_needs_no_writer_is_put_right_without_one(self):
        m = {'options': ['拉他去认错', '一起攒钱赔'], 'chapter': {}}
        self.assertEqual(writer.tidy('梁超：怎么办？\n- 拉他去认错\n主角：走。\n梁超：我不去！\n- 攒钱赔他\n  主角：赔吧。\n梁超：哪来的钱？\n  你们收了一个星期的瓶子。\n你回到家。', {**m, **NAMES}),
                         '梁超：怎么办？\n- 拉他去认错\n  主角：走。\n  梁超：我不去！\n- 一起攒钱赔\n  主角：赔吧。\n  梁超：哪来的钱？\n  你们收了一个星期的瓶子。\n你回到家。')
        ends = {**m, **NAMES, 'apart': True}
        apart = '梁超：怎么办？\n- 拉他去认错\n主角：走。\n- 一起攒钱赔\n主角：赔吧。\n你们收了一个星期的瓶子。'
        self.assertEqual(writer.tidy(apart, ends), '梁超：怎么办？\n- 拉他去认错【结束】\n  主角：走。\n- 一起攒钱赔【结束】\n  主角：赔吧。\n  你们收了一个星期的瓶子。', 'two endings: nothing behind the choices is for everybody')
        shared = '梁超：怎么办？\n- 拉他去认错\n  主角：走。\n- 一起攒钱赔\n  主角：赔吧。\n你回到家。'
        self.assertEqual(writer.tidy(shared, ends), shared, 'only the writer can take apart an ending both of them share')
        text = '梁超：走吗？\n- 走\n你出了门。\n梁超：进去吗？\n- 进去\n- 不进去\n你回到家。'
        self.assertEqual(writer.tidy(text, {**m, **NAMES}), text, 'a question is only put in order when it is one of the outline')

    def test_a_choice_that_was_written_twice_does_not_end_the_whole_storyline(self):
        """A model put the question of the last chapter into both of its scenes, saw it itself, and was not allowed to take one away: the choices of an outline are protected."""
        m = {'options': ['坐她旁边', '陪她收拾'], 'chapter': {}, **NAMES}
        story = '梁超：合影了！\n{}【第 2 场】\n【背景：教室】\n你打算：\n- 坐她旁边\n  罗晓：放这儿。\n- 陪她收拾\n  你抄起扫帚。'
        self.assertEqual(writer.tidy(story.format('- 坐她旁边【结束】\n- 陪她收拾【结束】\n'), m), story.format(''), 'with nothing behind them they go by themselves')
        twice = story.format('- 坐她旁边\n  你坐下。\n- 陪她收拾\n  你起身。\n')
        self.assertEqual(writer.tidy(twice, m), twice, 'what somebody has written is for the writer to take away')
        self.assertIn('写了两次', writer.lacking(twice, {**m, 'owed': [], 'apart': False}, None)[0][1])
        self.assertEqual(writer.mended(twice, '[2-]\n[3-]\n[4-]\n[5-]', m['options']), story.format(''))
        self.assertEqual(writer.offered(writer.mended(story.format(''), '[5-]\n[6-]', m['options'])), {'坐她旁边': 1, '陪她收拾': 1}, 'the last one stays')

    def test_what_an_outline_gives_arrives_in_the_words_of_the_tools(self):
        text = '梁超：去吗？\n- 去\n  主角：走。\n  你们出了门。\n- 不去\n  梁超：好吧。\n罗晓：回来啦？\n你点点头。'
        def given(gains, text=text, **more):
            m = {'options': ['去', '不去'], 'chapter': {'gains': gains}, **NAMES, **more}
            out, left = writer.rewarded(text, m)
            return {n: s for n, row in enumerate(out.split('\n'), 1) for s in writer.EFFECT.findall(row)}, [form for _, form in left]
        for gains, signs, left in (('梁超好感 +5', {8: '「梁超」的好感 +5'}, []), ('选“去”：信任 +1 份；选“不去”：无', {3: '「信任」按学段增加 +1 份'}, []), ('去得信任一份、心情 -2，不给别的', {}, ['「信任」按学段增加 +1 份', '「心情」 -2']),
                                   ('去：罗晓好感 +1 份；不去：+2 份', {3: '「罗晓」的好感按学段 +1 份', 6: '「罗晓」的好感按学段 +2 份'}, []), ('两种走法都是好感 +5', {8: '「梁超」的好感 +5'}, []), ('好感 +5（若昨晚去过）', {}, ['「梁超」的好感 +5']),
                                   ('梁超好感减5', {8: '「梁超」的好感 -5'}, []), ('获得物品：旧伞', {8: '获得「旧伞」 ×1'}, []), ('获得物品：新谱子（需新建）×1', {}, [])):
            self.assertEqual(given(gains), (signs, left), gains)
        self.assertEqual(given('好感 +5', apart=True)[1], ['「梁超」的好感 +5'], 'no line is seen by everybody')
        written = text.replace('你们出了门。', '你们出了门。【效果：好感 +3，信任 +1 份】').replace('点点头。', '点点头。【效果：每回合心情 +1；开启开关「去过」】')
        self.assertEqual(given('去：好感 +5、信任 +1 份', written), ({4: '「梁超」的好感 +5；「信任」按学段增加 +1 份', 8: '每回合心情 +1；开启开关「去过」'}, []), 'the amount is the one that has been agreed')
        self.assertEqual(given('无', written), ({8: '每回合心情 +1；开启开关「去过」'}, []))
        lavish = text.replace('走。', '走。【效果：好感 +5】').replace('好吧。', '好吧。【效果：好感 +5；获得「旧伞」】').replace('点点头。', '点点头。【效果：心情 +2】')
        self.assertEqual(given('去：好感 +5', lavish), ({3: '「梁超」的好感 +5', 6: '获得「旧伞」 ×1'}, []), 'the two choices differ as they should, and nothing is given beside')
        self.assertEqual(given('好感 +5', lavish)[0], {3: '「梁超」的好感 +5', 6: '「梁超」的好感 +5；获得「旧伞」 ×1'}, 'each of the ways has it')
        self.assertEqual(given('去：好感 +5；不去：好感 +5', text.replace('点点头。', '点点头。【效果：好感 +5】'))[0], {3: '「梁超」的好感 +5', 6: '「梁超」的好感 +5'}, 'nobody gets it twice')
        self.assertEqual(given('走：无；留：无', lavish)[0], {6: '获得「旧伞」 ×1'})
        self.assertEqual(given('', lavish)[0], {3: '「梁超」的好感 +5', 6: '「梁超」的好感 +5；获得「旧伞」 ×1', 8: '「心情」 +2'}, 'an outline that says nothing forbids nothing')

    def test_only_words_of_agreement_are_a_yes(self):
        for said in ('可以', '好的，写吧', '嗯嗯', '没问题！', '写入', '可以，写入吧', 'OK', '就这样吧。'):
            self.assertTrue(writer.GO_ON.fullmatch(said), said)
        for said in ('？', '……', '。', '吧', '了', '👀', '可以？', '写入？', '不写入', '先别写入', '可以，结尾轻松一些', '不行'):
            self.assertFalse(writer.GO_ON.fullmatch(said), said)

    M = {'n': 1, 'chapter': {'plot': '罗晓的磁带绞住了。陈阿姨喊了一声“冰棍儿凉心”。两人约好放学去修。', 'note': '开头要有“吱——”的一声。'}, 'last': False, 'rules': ['每章都出现一次“鼓不停，人不散”。', '第一章里有人喊“毕业”。', '不写老师。', '第二章才说出“借据”。', '最后一章再听一次“旧磁带”。', '全篇不出现“加油”两个字。'], 'cast': ['陈阿姨', '罗晓'], 'titles': ['绞带', '去修'], 'options': []}

    def test_the_writer_hears_what_the_outline_has_and_the_text_has_not(self):
        lost = writer.absent('罗晓：带子绞住了。\n你听见吱的一声。', self.M)
        self.assertEqual([re.findall('“[^”]*”|陈阿姨(?=，)', x.split('：')[0]) for x in lost], [['“冰棍儿凉心”', '陈阿姨'], ['“毕业”'], ['“鼓不停，人不散”']], 'the sound is there, however it is written; what belongs to another chapter is not given away')
        self.assertEqual([[writer.concerns(rule, {'n': n, 'last': n == 5}) for n in (1, 2, 3, 5)] for rule in ('第二章才说', '从第二章起每章', '第三章之前都不提', '第一章到第三章', '最后一章', '一路')],
                         [[False, True, False, False], [False, True, True, True], [True, True, True, False], [True, True, True, False], [False, False, False, True], [True] * 4])
        self.assertEqual(writer.absent('陈阿姨喊了一声冰棍儿凉心，吱——。罗晓：鼓不停、人不散！毕业。', self.M), [])
        self.assertEqual(writer.absent('阿姨喊：“冰棍儿凉心。”吱。鼓不停人不散。毕业', {**self.M, 'cast': []}), [])
        for plot, wanted in (('不要让她说出“再见”。', False), ('旁白里别用“再见”。', False), ('没有人说“再见”。', False), ('她不小心说出“再见”。', True), ('他忍不住喊了一声“再见”。', True), ('别人都说“再见”。', True)):
            self.assertEqual(bool(writer.absent('早。', {**self.M, 'chapter': {'plot': plot}, 'rules': [], 'cast': []})), wanted, plot)
        said = writer.ask_mend('你走进教室。', [{'line': 1, 'what': f'错处{n}'} for n in range(9)], lost, [{'row': 1, 'sort': '重复', 'what': '甲', 'better': ''}] * 6, [{'say': '乙', 'lines': [1], 'how': '丙'}], self.M['chapter']['plot'])
        self.assertEqual([int(n) for n in re.findall(r'(?m)^(\d+)\. ', said)], [*range(1, 13)], 'a dozen points at the most')
        self.assertTrue(said.index('错处0') < said.index('冰棍儿') < said.index('逐句核对') < said.index('（3）两人约好放学去修') < said.index('现在的正文'), 'what cannot be written first, the plot sentence by sentence last')

    def test_too_much_narration_and_no_feeling_name_their_lines(self):
        told = [(n, '', '你说你不会修。' if n % 4 == 0 else '窗外下着雨。') for n in range(1, 17)]
        self.assertIsNone(writer.narrated([*told[:8], *((n, '罗晓', '好。') for n in range(9, 17))]))
        found = writer.narrated([*told, *((n, '罗晓', '好。') for n in range(17, 21))])
        self.assertEqual((len(found['lines']), {4, 8, 12} <= {*found['lines']}, 1 in found['lines'], 16 in found['lines']), (6, True, False, True), 'down to the half, what is only reported first, and neither the first line nor the last')
        text = '\n'.join(['罗晓：好。'] * 9 + ['罗晓：你说什么！', '主角：……'] + ['罗晓：好。'] * 9)
        self.assertEqual([10 in writer.faceless(text, {'罗晓'})['lines'], writer.faceless(text, set()), writer.faceless(text.replace('罗晓：好', '罗晓（高兴）：好'), {'罗晓'})], [True, None, None], 'nobody is asked for a picture there is none of')

    def test_the_plan_says_who_is_there_and_a_condition_holds_what_stands_below_it(self):
        self.assertEqual(writer.planned('【分场】\n1｜教室｜主角、罗晓（坐着）、关伯、旁白｜……\n| 2 | 操场 | 无 | 走 |\n3｜走廊｜我和罗晓｜等\n【第 1 场】\n4｜甲｜乙｜丙'), {'1': ['主角', '罗晓', '关伯'], '3': ['主角', '罗晓']})
        text = '【第 1 场】\n【条件：选过「绞带.去修」】\n罗晓：修好了。\n罗晓：你听。\n你回到家。'
        (at, below, say), = writer.unheld(text)
        self.assertEqual((at, below, '3 行没有缩进' in say), (2, [3, 4, 5], True))
        self.assertEqual(writer.mended(text, '[3]  罗晓：修好了。\n[4]  罗晓：你听。', inside=below), text.replace('罗晓：', '  罗晓：'))
        self.assertEqual(writer.unheld(text.replace('\n罗晓：', '\n  罗晓：')), [])

    def test_another_day_is_another_scene(self):
        text = '【第 1 场】\n【背景：教室】\n第二天一早，你来得很早。\n罗晓：早。\n第二天，她又把复读机带来了。\n罗晓：你听。\n- 去修\n  几天后，你们去了修理铺。\n  罗晓：好了？\n  老板说再等等。\n  罗晓：唉。\n- 不修\n  罗晓：算了。\n【第 2 场】\n【背景：操场】\n次日的体育课上，她没有来。\n罗晓：我在这。\n主角：（喘气）我、我跑来的！\n一个月后，带子寄到了。\n罗晓：你听。'
        found = writer.leaps(text)
        self.assertEqual([(n, re.search('“(.*?)”', say)[1]) for n, say in found], [(5, '第二天'), (8, '几天后')], 'neither the first line, nor a scene of its own, nor what the last lines tell of later')
        mended = writer.mended(text, '[5] 【背景：黑屏】【气氛：平淡／日常闲聊】第二天，她又把复读机带来了。\n[8] 【背景：街道】几天后，你们去了修理铺。', ['去修', '不修'])
        self.assertEqual((writer.leaps(mended), writer.offered(mended), '\n  【背景：街道】几天后' in mended), ([], writer.offered(text), True))
        for answer in ('[4+] 【第 3 场】\n[4+] 【背景：操场】\n[4+] 【气氛：平淡／日常闲聊】', '[5] 【第 3 场】【背景：操场】第二天，她又把复读机带来了。'):
            mended = writer.mended(text, answer, ['去修', '不修'])
            self.assertEqual(([n for n, _ in writer.leaps(mended)], len(writer.parts(mended)), mended.count('第 3 场')), ([10 if '+' in answer else 8], 2, 0), 'a scene that comes in between gets no number')
        same = writer.darkened(text.replace('操场', '教室').split('\n'))
        self.assertEqual((same[14], same.count('【背景：教室】')), ('【背景：黑屏】', 1), 'the picture that is there already would show nothing of the night in between')
        self.assertEqual(writer.darkened(['【背景：教室】', '你来了。', '【背景：教室】', '罗晓还在。']), ['【背景：教室】', '你来了。', '【背景：教室】', '罗晓还在。'], 'the same day goes on')

    def test_the_author_reads_no_word_of_a_tool(self):
        for said, shown in (('“绞带”没有背景音乐，台词定稿后用 score_event 按气氛分段。', '“绞带”没有背景音乐。'), (writer.in_words('“好。”的 effect：没有名为“信任度”的属性。请写编号，可用 find 查找。'), '“好。”的效果：没有名为“信任度”的属性。'), ('全段没有动作。 修复：suggest_staging {"event": 5}', '全段没有动作。')):
            self.assertEqual(writer.plain(said), shown)


class Pen(links.Driver):
    made = []

    def open(self):
        self.made.append(self)
        self.gone = False

    def close(self): self.gone = True

    def stop(self): self.stopping = True

    def prompt(self, parts):
        case, text, who = self.link['case'], parts[0]['text'], 'reader' if '第一次玩到' in self.rules else 'director' if '演出导演' in self.rules else 'writer'
        case.requests.append((who, text))
        said, usual = case.say(who, text), SMALL if BRIEF in text else {1: FIRST, 2: SECOND}
        self.emit({'t': 'text', 'id': uuid.uuid4().hex, 'delta': said if said is not None else '没有问题' if who == 'reader' else '完成' if who == 'director' else '[1] =' if '只交回要改的行' in text else usual[1 if '写第 1 章' in text else 2]})


class Writes(Assisted):
    def setUp(self):
        self.requests, self.say, Pen.made = [], lambda who, text: None, []
        super().setUp()
        cache = game_cache(self.root / 'Game')
        cache.mkdir(parents=True, exist_ok=True)
        (cache / 'game-catalog.json').write_text(game.CATALOG, encoding='utf-8')
        original_dialogue.write(self.root / 'Game', game.TALKS, game.OPTIONS)
        for change in (patch.dict(links.DRIVERS, {'acp': Pen}), patch.object(studio_finish, '_laid', self.staging), patch.object(writer, 'UNSAVED', 0)):  # there is no window that would save
            change.start()
            self.addCleanup(change.stop)
        self.helper.configure({'look': False})  # nobody looks at the stage: that has tests of its own (Looks), and switched off everything is as it was without
        self.plan(JAM, RAIN)

    def staging(self, author, mod, event, beats=(), only=None, there=None, *_):
        """The staging itself has tests of its own and takes its time: here it only leaves a trace. Two tests let it happen."""
        self.beats, self.there = beats, there
        first = min(int(k) for k in self.read('TalkCfg') if int(k) // 1000 == event)
        author.edit_line(mod, first, screen='抖动')
        return [{'where': '第 1 句', 'problem': '旁白已经写到“第二天”，画面仍停在原处。', 'fix': f'edit_line {{"talk_id": {first}, "background": "……"}}'}], [], {'opened': True, 'scored': False, 'ways': 2}

    def hand(self):
        return studio_author.Author.around(self.store)

    def plan(self, *events):
        (self.project.path / 'StudentAgeStudio/outlines.json').unlink(missing_ok=True)
        studio_outline.save(self.hand(), self.project.id, {'title': '旧磁带', 'premise': '两人借修带面对升学。', 'tone': '平实', 'people': [{'who': '罗晓', 'part': '从怕失去到接受变化'}], 'rules': ['只预设认识罗晓'], 'events': list(events)}, confirmed=True)

    def outline(self):
        return studio_outline.rows(self.hand(), self.project.id)['1']

    def change(self, edit):
        """The author edits the outline in the window."""
        row, now = self.outline(), self.outline()
        edit(now)
        self.author(StoryOutlineCfg={'set': {'1': {**now, 'id': 1}}, 'remove': [], 'base': {'1': {**row, 'id': 1}}})

    def draft(self, story=None, **tables):
        """What the author has changed in the window and not saved: it keeps it on disk."""
        save_all.keep_draft(self.store, {'projectId': self.project.id, 'window': 'w1', 'data': {'version': 2, 'tables': tables, 'story': story, 'loose': {}} if story or tables else None}, api)

    def by_hand(self, *keys):
        """手动编写 on the outline page: what it opens in the window. {table: rows}, with the outline that says so."""
        made, row, now = studio_outline.api(self.store, 'events', {'projectId': self.project.id, 'outline': 1, 'keys': [*keys]}, self.server.location_lock, api.ApiError), self.outline(), self.outline()
        for e in now['events']:
            e.update(next(({'link': x['id']} for x in made['events'] if x['key'] == e['key']), {}))
        return {'story': {'rows': made['story']['rows']}, 'StoryOutlineCfg': {'set': {'1': {**now, 'id': 1}}, 'remove': [], 'base': {'1': {**row, 'id': 1}}}}

    def saved(self, story, **tables):
        """The window saves it."""
        self.author(**{{'events': 'EvtCfg', 'talks': 'TalkCfg', 'options': 'OptionCfg'}[k]: {'set': v['set'], 'remove': [], 'base': {}} for k, v in story['rows'].items() if k in ('events', 'talks', 'options')}, **tables)

    def story(self):
        """All the mod says but for the outline, which keeps the number of a chapter that was taken back."""
        return {name: rows for name, rows in self.mod().items() if name != 'outlines.json'}

    def of(self, event):
        """What there is of an event, down to what the editor keeps of its lines."""
        found = changes.block(self.store.project(self.project.id), event, api)
        return {(name, key) for name, rows in found.items() for key in rows if key != changes.ORDER} | {v for rows in found.values() for v in rows.get(changes.ORDER, ()) if v // 1000 == event}

    def toggle(self, row, back=False):
        """撤回本章, or 恢复本章."""
        return self.undo({'turn': row['ahead'][-1] if back else row['turn']})

    def titles(self):
        return sorted(e['title'] for e in self.read('EvtCfg').values() if e['title'] != '放学后')

    def over(self):
        thread = self.session.thread
        if thread:
            thread.join(60)
        for error in self.errors:
            raise error
        return next((i for i in reversed(self.session.data['items']) if i['k'] == 'write'), None)

    def order(self, action='write', **given):
        self.helper.manage({'action': action, 'id': self.session.id, 'project': self.project.id, **({'outline': 1} if action == 'write' else {}), **given})
        return self.over()

    def refused(self, *given, **more):
        with self.assertRaises(api.ApiError) as refusal:
            self.order(*given, **more)
        return refusal.exception.message

    def states(self, run):
        return run['state'], [r['state'] for r in run['rows']]

    def script(self, run, n):
        return studio_script.told(self.hand(), self.hand()._load(self.project.id)[1], run['rows'][n]['event'])[0]

    def records(self):
        return [i for i in self.session.data['items'] if i['k'] == 'changes']

    def asked(self, who='writer'):
        return [re.search('第 \\d 场只有|第 \\d 场没有写完|写第 \\d 章|正文要改|作者看过|现在是', text)[0] for one, text in self.requests if one == who]


class Staged(Writes):
    staging = staticmethod(studio_finish._laid)

    def test_a_chapter_is_staged_by_the_editor(self):
        run = self.order(keys=['jam'], wish=BRIEF)
        talks = [r for k, r in self.read('TalkCfg').items() if int(k) // 1000 == run['rows'][0]['event']]
        self.assertTrue(any(r.get('roles') for r in talks) and talks[0]['bg'], 'somebody has come on stage, in front of a picture')
        self.assertEqual([i['title'] for i in self.session.data['items'] if i['k'] == 'tool'], ['新建事件', '按原版习惯编排演出'])
        self.assertEqual((self.questions, run['rows'][0]['left']), ([], []), 'nothing of what has just been written is asked about, and as short as the author wants it is long enough')


class Runs(Writes):
    def test_every_chapter_is_a_record_of_its_own_and_nobody_is_given_a_tool(self):
        before, held = self.mod(), []
        def say(who, text):
            free = threading.Thread(target=lambda: self.server.location_lock.acquire(timeout=1) and (held.append(1), self.server.location_lock.release()))
            free.start()  # somebody saves in the window while the model is thinking
            free.join()
        self.say = say
        run = self.order()
        self.assertEqual((self.states(run), run['why']), (('done', ['done', 'done']), ''))
        self.assertEqual((len(held), [who for who, _ in self.requests]), (4, ['writer', 'reader'] * 2), 'nothing is locked while a model is asked, and a text without a fault costs no third request')
        self.assertTrue(all(pen.bare and pen.gone for pen in Pen.made), 'nobody of them has a tool, and nobody is left behind')
        earlier = self.requests[3][1].split('【第 1 场】')[0]
        self.assertTrue('橡皮' in earlier and '从怕失去到接受变化' not in earlier, 'the reader knows what came before and never sees the outline')
        self.assertEqual([(i['turn'], i['of']) for i in self.records()], [(r['turn'], run['id']) for r in run['rows']])
        self.assertEqual(([r['left'] for r in run['rows']], run['left']), ([['旁白已经写到“第二天”，画面仍停在原处。']] * 2, []), 'what is left of a chapter is said beside it')
        self.assertEqual(len(re.findall('画面仍停在原处。 修复：edit_line', self.session.data['told'])), 2, 'and to the assistant with the call that does it')
        self.assertEqual({i['of'] for i in self.session.data['items'] if i['k'] == 'tool'}, {run['id']})
        self.assertFalse({'text', 'owed', 'ready', 'mark'} & set(run['rows'][0]), 'what is in the mod is not kept a second time')
        self.assertIn('编辑器按大纲《旧磁带》编写剧情。已写好：“绞带”', self.session.data['told'])
        for record in reversed(self.records()):
            self.assertEqual(self.undo(record)['kept'], 0)
        self.assertEqual([(r['state'], r['note']) for r in run['rows']], [('gone', '已撤回')] * 2)
        self.assertEqual(self.read('EvtCfg').keys(), before['EvtCfg.json'].keys())

    def test_short_scenes_are_asked_for_once_and_all_else_is_mended_in_one_request(self):
        thin = PLAN + '3｜操场｜主角、罗晓｜散步｜a；b；c\n' + scene(1, '小学的旧教室楼', 9) + '\n' + scene(2, '教室', 5, ASKS.replace('罗晓好感 +5', '信任度 +5')) + '\n【第 3 场】\n【背景：教室】\n罗晓：我们走'
        def say(who, text):
            if who == 'reader':
                return '[5] 接不上｜没有回应上一句｜那你倒是说说看。\n[999] 重复｜没有这一行｜无'
            again = re.search(r'第 (\d) 场(只有|没有写完)', text)
            if again and again[1] != '1':
                return scene(int(again[1]), '教室', 7 if again[1] == '2' else 20, ASKS.replace('罗晓好感 +5', '信任度 +5') if again[1] == '2' else '') + '\n【完】'
            if again and again[1] == '1':
                return scene(1, '教室', 24) + '\n【完】'
            return '[5] 罗晓（高兴）：那你倒是说说看，磁带到底是怎么被你绞成这副样子的？\n[6] =\n[7+] 走廊尽头有人喊了你一声。' if '只交回要改的行' in text else thin
        self.say = say
        run = self.order(keys=['jam'])
        self.assertEqual((run['state'], self.asked()), ('done', ['写第 1 章', '第 3 场没有写完', '第 1 场只有', '正文要改']))
        mend = self.requests[-1][1]
        for word in ('[5] 接不上：没有回应上一句。可改为：那你倒是说说看。', '没有名为“信任度”的属性。'):
            self.assertIn(word, mend)
        self.assertNotIn('旧教室楼', mend, 'a picture nobody has is replaced by the nearest one without asking')
        text, left = self.script(run, 0), '\n'.join(run['rows'][0]['left'])
        for word in ('绞成这副样子', '走廊尽头有人喊了你一声', '那放学就去。【效果：「罗晓」的好感 +5】', '我、我听见第 12 句了'):
            self.assertIn(word, text)
        self.assertIn('有一处设置无法识别，已略去：【效果：信任度 +5】', left, 'the words stay, and the author hears of it')

    def test_a_scene_that_lost_its_mark_is_not_written_a_second_time(self):
        """Two scenes were announced, both stand there, and 【第 2 场】 was forgotten: asked for once more, the choice would be in the chapter twice."""
        self.say = lambda who, text: FIRST.replace('【第 2 场】\n', '') if who == 'writer' and '只交回要改的行' not in text else None
        run = self.order(keys=['jam'])
        self.assertEqual((run['state'], [x for x in self.asked() if '没有写完' in x], writer.offered(self.script(run, 0))['去修']), ('done', [], 1))

    def test_what_a_chapter_cannot_hold_is_left_to_be_done(self):
        self.plan({**JAM, 'gains': '选“去修”：获得物品：新谱子', 'staging': '当晚收到罗晓发来的短信'}, RAIN)
        self.say = lambda who, text: self.helper.stop(self.session.id) and None if '写第 2 章' in text else None
        with patch.object(studio_craft, 'unfinished', lambda author, pid, doc, events, *_, left, stumbles: {'unfinished': [f'背景：“绞带”的第一句没有背景，会停在触发前的画面。edit_line {{"talk_id": {events[0]}001}}。'] if [*left] == events else []}), \
                patch.object(studio_chapter, 'across', lambda chapters: [{'say': f'“{chapters[0][1]}”与别的章停在同一个影子上。', 'how': '改写末句，edit_line。', 'events': [chapters[0][0]]}] if chapters[0][2] else []):
            run = self.order(wish=BRIEF)
        event, left, told = run['rows'][0]['event'], '\n'.join(run['left']), self.session.data['told']
        self.assertEqual(self.states(run), ('stop', ['done', 'wait']))
        for said in ('背景：“绞带”的第一句没有背景，会停在触发前的画面。', '“绞带”：大纲要求的短信尚未制作：“当晚收到罗晓发来的短信”。', '“绞带”：大纲要求的物品“新谱子”尚未制作。', '“绞带”与别的章停在同一个影子上。'):
            self.assertIn(said, left)
        self.assertNotRegex(left, r'[A-Za-z_]{3,}|修复|\[\[', 'the author reads what is missing, not how a tool is called')
        for word in (f'"talk_id": {event}001', 'save_messages', f'[[3, 1, {event}]]', 'save_records', '改写末句，edit_line', '尚未编写：“走廊录音”'):
            self.assertIn(word, told)
        self.author(PhoneMsgCfg={'set': {'1': {'id': 1, 'condition': [[3, 1, event]], 'content': '到家了。'}}, 'remove': [], 'base': {}})
        self.say = lambda who, text: None
        self.helper.send({'id': self.session.id, 'text': '处理按大纲《旧磁带》编写后的待处理事项。'})
        self.over()
        given = self.requests[-1][1]
        self.assertTrue('save_records' in given and 'save_messages' not in given, 'what has been done meanwhile is not asked for again')

    def test_a_script_that_goes_on_to_another_day_is_handed_back(self):
        late = SMALL[1].replace('\n罗晓（担心）：你说怎么办？', '\n第二天，她又把复读机带来了。\n罗晓（担心）：你说怎么办？')
        self.say = lambda who, text: late if '写第 1 章' in text else f"[{re.search('(?m)^(\\d+) 第二天', text)[1]}] 【背景：黑屏】【气氛：不安担忧／谈心】第二天，她又把复读机带来了。" if '只交回要改的行' in text else None
        run = self.order(keys=['jam'], wish=BRIEF)
        self.assertRegex(self.requests[-1][1], '从“第二天”起已经是另一天，.*这里要另起一场')
        row = next(r for r in self.read('TalkCfg').values() if r['content'].startswith('第二天'))
        self.assertEqual((self.states(run), row['bg']), (('done', ['done']), -1), 'the picture goes dark, and everybody comes in anew')

    def test_whoever_nobody_knows_is_told_by_the_narrator(self):
        self.say = lambda who, text: SMALL[1].replace('- 去修', '传达室大爷（生气）：还不回家？\n- 去修', 1) if '写第 1 章' in text else None
        run = self.order(keys=['jam'], wish=BRIEF)
        self.assertIn('改由已有的人物来说，或写进旁白，例如：传达室大爷说：“……”', self.requests[-1][1])
        self.assertIn('\n传达室大爷说：“还不回家？”\n- 去修', self.script(run, 0), 'the writer has left it as it was')
        self.assertIn('“传达室大爷”不是已有人物，其台词已改为旁白。', run['rows'][0]['left'])

    def test_times_scores_and_quotations_stay_with_the_narrator(self):
        told = ('早上7:30，闹钟响了。', '比分定格在3:2。', '罗晓压低声音：“别出声。”')
        self.say = lambda who, text: SMALL[1].replace('- 去修', '\n'.join(told) + '\n- 去修', 1) if '写第 1 章' in text else None
        run = self.order(keys=['jam'], wish=BRIEF)
        for line in told:
            self.assertIn('\n' + line, self.script(run, 0).replace('旁白：', ''), line)
        for name in ('早上7', '比分定格在3'):
            self.assertNotIn(name, ''.join(run['rows'][0].get('left') or []))

    def test_a_chapter_is_found_by_its_key_before_its_place(self):
        self.change(lambda row: (row['events'][0].update(key='2'), row['events'][1].update(key='1', after_option=None)))
        run = self.order(keys=['1'])
        self.assertEqual([r['key'] for r in run['rows'] if r['state'] == 'done'], ['1'])

    def test_settings_the_game_cannot_play_cost_no_request(self):
        self.change(lambda row: row['events'][0].update(who='没有此人'))
        run = self.order()
        self.assertEqual((self.requests, self.states(run), self.read('EvtCfg').keys()), ([], ('stop', ['wait', 'wait']), {'901001'}))
        self.assertRegex(run['why'], '^第 1 章“绞带”未能写入：.*没有此人')

    def test_a_stop_a_lost_connection_and_a_restart_keep_what_there_is(self):
        self.say = lambda who, text: self.helper.stop(self.session.id) and '' if who == 'reader' else None
        run = self.order()
        self.assertEqual((self.states(run), self.asked(), [i['k'] for i in self.session.data['items']]), (('stop', ['wait', 'wait']), ['写第 1 章'], ['user', 'write']))
        self.assertIn('【第 2 场】', run['rows'][0]['text'])
        self.reopen()
        def say(who, text):
            if '写第 2 章' in text:
                raise links.LinkError('连接已断开：工具已退出')
        self.say, self.requests = say, []
        run = self.order('write-on', run=run['id'])
        self.assertEqual((self.states(run), self.asked()), (('stop', ['done', 'wait']), ['写第 2 章']), 'the chapter that was there is only read')
        self.assertEqual((self.session.data['items'][-1]['k'], run['why']), ('error', ''))
        self.say, self.requests = lambda who, text: None, []
        self.helper.send({'id': self.session.id, 'text': '按大纲《旧磁带》编写尚未写成的章节。', 'again': True})  # the button of the error
        run = self.over()
        self.assertEqual((self.states(run), self.asked(), sum(i['k'] == 'write' for i in self.session.data['items'])), (('done', ['done', 'done']), ['写第 2 章'], 1))

    def test_the_last_of_the_allowance_is_left_to_the_author(self):
        with patch.object(links, 'quota', lambda link, folder: [{'name': '5 小时', 'left': 60}, {'name': 'Claude 与 GPT 每周', 'left': 0}, {'name': '每周', 'left': 5}]):
            run = self.order()
        self.assertEqual((self.requests, self.states(run), run['why']), ([], ('stop', ['wait', 'wait']), '剩余额度不足 5%，编写已停止。'))

    def test_a_chapter_taken_back_returns_under_its_number_and_the_later_one_still_waits_for_it(self):
        run = self.order(wish=BRIEF)
        first, second = (r['event'] for r in run['rows'])
        waits = lambda: [self.read('OptionCfg')[str(o)]['content'] for c in self.read('EvtCfg')[str(second)]['condition'] if c[:2] == [3, 2] for o in c[2:]]
        self.assertEqual(waits(), ['去修'])
        self.assertEqual((self.undo(self.records()[0])['kept'], str(first) in self.read('EvtCfg')), (0, False), 'that a later chapter has its event now is no change of the author')
        self.say = lambda who, text: SMALL[1].replace(FIX + WIND, WIND + FIX) if '写第 1 章' in text else None  # this time the choices stand the other way round
        run = self.order('write-again', run=run['id'], key='jam', wish='轻松一些')
        self.assertEqual((self.states(run), run['rows'][0]['event'], waits()), (('done', ['done', 'done']), first, ['去修']))
        self.assertIn('轻松一些', next(text for who, text in reversed(self.requests) if '写第 1 章' in text))
        self.hand().delete_event(self.project.id, second)
        run = self.order('write-again', run=run['id'], key='rain')
        self.assertEqual((self.states(run), run['rows'][1]['event'], waits()), (('done', ['done', 'done']), second, ['去修']), 'once the author has deleted it, it is written like any other')

    def test_what_the_author_does_meanwhile_counts(self):
        third, fourth = {**RAIN, 'key': 'c', 'title': '还伞', 'after_option': None, 'after': 'jam'}, {**RAIN, 'key': 'd', 'title': '晴天', 'after_option': None}
        self.plan(JAM, RAIN, third, fourth)
        def say(who, text):
            if '写第 1 章' in text:  # one chapter goes, one is written by hand
                self.change(lambda row: row['events'].pop(2))
                self.hand().create_events(self.project.id, [{'key': 'd', 'title': '晴天', 'lines': [{'text': '太阳出来了。'}]}], storyline='旧磁带')
            if '写第 2 章' in text:
                self.helper.stop(self.session.id)
        self.say = say
        run = self.order(wish=BRIEF)
        self.assertEqual((self.states(run), [r.get('note') for r in run['rows']]), (('stop', ['done', 'wait', 'gone', 'done']), [None, None, '大纲中已没有这一章', '已由作者编写']))
        line = next(k for k, r in self.read('TalkCfg').items() if int(k) // 1000 == run['rows'][0]['event'])
        self.author(TalkCfg={'set': {line: {**self.read('TalkCfg')[line], 'content': '作者改过的一句。'}}, 'base': {line: self.read('TalkCfg')[line]}})
        self.change(lambda row: row['events'][1].update(plot='改成在传达室避雨。'))
        self.say, self.requests = lambda who, text: self.change(lambda row: row.update(state='草稿')), []
        run = self.order('write-on', run=run['id'])
        self.assertTrue('作者改过的一句。' in self.requests[0][1] and '传达室' in self.requests[0][1], 'a chapter is told what stands there now, and what is planned now')
        self.assertEqual(self.states(run), ('done', ['done', 'done', 'gone', 'done']), 'what is written already is brought to its end')
        self.say = lambda who, text: self.change(lambda row: row.update(state='草稿')) if '写第 1 章' in text else None
        self.plan({**JAM, 'key': 'x', 'title': '另一章'}, {**RAIN, 'key': 'y', 'title': '再一章', 'after_option': None})
        run = self.order(wish=BRIEF)
        self.assertEqual((self.states(run), run['why']), (('stop', ['done', 'wait']), '大纲已改回草稿，编写已停止。'))

    def test_a_crash_between_writing_and_staging_costs_no_words_and_leaves_no_half_chapter(self):
        def crash(*_, **__):
            kept.append(self.session.path.read_bytes())
            raise SystemExit

        def broken(key):
            """The editor is closed while a chapter is written. Nothing of what comes after that has happened."""
            kept.clear()
            with patch.object(studio_finish, '_laid', crash), patch('threading.excepthook'), patch.object(writer, 'half', lambda *_: None):
                self.order(keys=[key])
            self.session.path.write_bytes(kept[0])
            self.reopen()
            self.requests = []
        kept, there = [], lambda run: (self.states(run), self.requests, [i['turn'] for i in self.records()][-1:], len(self.of(run['rows'][0]['event'])) > 0)
        broken('jam')
        run = self.order('write-on')
        self.assertEqual(there(run), (('done', ['done']), [], [run['rows'][0]['turn']], True))
        self.assertEqual((self.titles(), len({k for k in self.read('TalkCfg') if int(k) // 1000 != 901001})), (['绞带'], run['rows'][0]['lines']), 'it stands there once')
        first = run['rows'][0]['event'] * 1000 + 1
        self.assertEqual(([b['mood'] for b in self.beats], [*self.there.values()], min(self.there) == first), ([['轻松日常']] * 2, [['主角', '罗晓']] * 2, True), 'staged with the moods of the script and who is there by the plan')
        broken('rain')
        line = next(k for k, e in self.read('EvtCfg').items() if e['title'] == '走廊录音') + '003'
        self.author(TalkCfg={'set': {line: {**self.read('TalkCfg')[line], 'content': '作者已经改过的一句。'}}, 'remove': [], 'base': {line: self.read('TalkCfg')[line]}})
        run = self.order('write-on')
        self.assertEqual((there(run), self.read('TalkCfg')[line]['content']), ((('done', ['done']), [], [run['rows'][0]['turn']], True), '作者已经改过的一句。'), 'where the author has gone on working nothing is thrown away')
        self.toggle(run['rows'][0])
        self.assertEqual((self.titles(), self.of(int(line) // 1000)), (['绞带'], set()))

    def test_every_chapter_is_shown_first_when_the_author_wants_it(self):
        self.session.data['mode'], before = 'ask', self.mod()
        words = iter(['第二句改得轻快些', '可以，写入吧', '先不写了'])  # as well as the buttons
        self.reply = lambda question: next(words)
        self.say = lambda who, text: '[5] 罗晓（高兴）：哼着歌过来的可不止我一个，奶奶以前也这么哼的！' if '作者看过' in text else None
        run = self.order()
        self.assertEqual([(q['title'], q['mod'] == before) for q in self.questions], [('写入第 1 章“绞带”', True)] * 2 + [('写入第 2 章“走廊录音”', False)])
        self.assertTrue(self.questions[0]['detail'].rstrip().endswith('答应下来的。'), 'the whole text')
        self.assertTrue('哼着歌' in self.questions[1]['detail'] and '哼着歌' in self.script(run, 0))
        self.assertEqual((self.states(run), 'text' in run['rows'][1], len(self.read('EvtCfg'))), (('stop', ['done', 'wait']), True, 2))

    def test_a_chapter_waits_for_the_one_before_it_and_no_other_does(self):
        self.plan(JAM, RAIN, {**RAIN, 'key': 'c', 'title': '晴天', 'after_option': None})
        self.say = lambda who, text: self.helper.stop(self.session.id) and None if '写第 2 章' in text else None
        run = self.order(wish=BRIEF)
        self.undo(self.records()[0])
        self.say, self.requests = lambda who, text: None, []
        self.assertEqual((self.states(self.order('write-on')), run['why'], self.asked()), (('stop', ['gone', 'wait', 'done']), '“绞带”是前置章，尚未编写。编写该章后再继续。', ['写第 3 章']))
        self.assertEqual(self.states(self.order('write-again', run=run['id'], key='jam')), ('stop', ['done', 'wait', 'done']))
        self.assertEqual(self.states(self.order('write-on')), ('done', ['done'] * 3))

    def test_two_chapters_that_exclude_each_other(self):
        self.plan({**JAM, 'choices': [], 'gains': '', 'not_after': 'rain'}, {**RAIN, 'after_option': None, 'not_after': 'jam'})
        self.say = lambda who, text: SMALL[2]
        run = self.order(wish=BRIEF)
        one, other = (r['event'] for r in run['rows'])
        self.assertEqual([[c for c in self.read('EvtCfg')[str(e)]['condition'] if c[:2] == [3, -1]] for e in (one, other)], [[[3, -1, other]], [[3, -1, one]]], 'the first is told of the second as soon as that one is there')


def anew(who, text):
    """The words of a second version. The choices stand the other way round."""
    if '只交回要改的行' not in text and (now := re.search('写第 ([12]) 章', text)):
        return SMALL[int(now[1])].replace('你本来只想过来借块橡皮', '你抱着作业本从后门挤进来').replace('罗晓（高兴）：这是', '罗晓（惊讶）：哎，这是').replace('主角：（挠头）我、我', '主角：（愣住）啊？我').replace('罗晓（担心）：你说', '罗晓：那你说').replace(FIX + WIND, WIND + FIX)


class Versions(Writes):
    """A chapter can be taken back, put back and written again, as a whole, and at no moment is there less than before."""
    def test_a_chapter_stays_until_its_new_version_is_in_the_mod(self):
        run = self.order(wish=BRIEF)
        old = self.story()

        def lost(who, text):
            raise links.LinkError('连接已断开：工具已退出')
        for say in (lost, lambda who, text: '抱歉，无法完成该请求。', lambda who, text: self.helper.stop(self.session.id) and None):
            self.say = say
            run = self.order('write-again', run=run['id'], key='rain', wish='轻松一些')
            self.assertEqual((self.states(run), run['again']['key'], bool(run['rows'][1]['turn']), self.story() == old), (('stop', ['done', 'done']), 'rain', True, True))
        with patch.object(self.helper, 'quota', lambda link: {'rows': [{'name': '每周', 'left': 4}]}):
            run = self.order('write-again', run=run['id'], key='rain')
        self.assertEqual((run['why'], self.states(run), self.story() == old), ('剩余额度不足 5%，编写已停止。', ('stop', ['done', 'done']), True))
        for edit, back, why in ((lambda row: row.update(state='草稿'), lambda row: row.update(state='已确认'), '大纲尚未确认。确认后再开始编写。'), (lambda row: self.held.append(row['events'].pop()), lambda row: row['events'].append(self.held.pop()), '“走廊录音”已不在大纲中，无法重写。')):
            self.held = []
            self.change(edit)
            self.assertEqual((self.refused('write-again', run=run['id'], key='rain'), self.story() == old), (why, True))
            self.change(back)
        self.reopen()
        self.say = anew
        run = self.order('write-on', run=run['id'])
        self.assertEqual((self.states(run), 'again' in run, '从后门挤进来' in self.script(run, 1)), (('done', ['done', 'done']), False, True), 'even after a restart 继续编写 goes on with it')
        row, new = run['rows'][1], self.story()
        for back, there, state in ((False, old, 'done'), (True, new, 'done'), (False, old, 'done'), (False, None, 'gone'), (True, old, 'done'), (True, new, 'done')):
            self.toggle(row, back)
            self.assertEqual((self.story() == there, row['state']), (state == 'done', state))
        self.assertFalse(row.get('ahead'))

    # Every relation the outline page knows makes a later chapter write into the rows of an earlier one.
    def test_chapters_that_know_each_other_go_and_come_whole(self):
        led = {'after_option': None, 'when': '由其他剧情引出', 'time': None, 'who': None}
        self.plan({**JAM, 'choices': [{**JAM['choices'][0], 'to': 'good'}, JAM['choices'][1]]}, {**RAIN, **led, 'key': 'good', 'title': '修好了', 'not_after': 'bad', 'then': 'last'}, {**RAIN, 'key': 'bad', 'title': '走音了', 'after_option': None, 'after': 'jam', 'not_after': 'good'}, {**RAIN, **led, 'key': 'last', 'title': '还磁带'})
        run = self.order(wish=BRIEF)
        whole, numbers, rows = self.story(), [r['event'] for r in run['rows']], run['rows']
        hangs = lambda: ({k: sorted(e['condition']) for k, e in self.read('EvtCfg').items()}, {o['content']: o['effect'] for o in self.read('OptionCfg').values()}, [r['effect'] for r in self.read('TalkCfg').values() if [50, 100, numbers[3]] in r['effect']])
        before = hangs()
        self.assertTrue([50, 100, numbers[1]] in before[1]['去修'] and before[2], 'one choice leads on, and so does a last line')
        for n in range(4):
            self.assertEqual((self.toggle(rows[n])['kept'], self.of(numbers[n]), rows[n]['state']), (0, set(), 'gone'))
            self.assertTrue(all(self.of(event) for event in numbers if event != numbers[n]))
            self.toggle(rows[n], True)
            self.assertEqual(self.story(), whole, rows[n]['title'])
        hand = self.hand()
        first = numbers[1] * 1000 + 1
        hand.update_event(self.project.id, numbers[1], title='修得很好')
        hand.edit_line(self.project.id, first, text='作者改过的一句。')
        hand.add_lines(self.project.id, numbers[1], [{'text': '作者加的一句。'}], after=first)
        self.author(EventNoteCfg={'set': {str(numbers[1]): {'id': numbers[1], 'state': 'review', 'note': '结尾再改'}}, 'remove': [], 'base': {}})
        edited = self.story()
        self.toggle(rows[1])
        self.assertEqual(self.of(numbers[1]), set(), 'also what the author has added')
        self.toggle(rows[1], True)
        self.assertEqual(self.story(), edited, 'and it comes back like that')
        self.say = lambda who, text: SMALL[2]
        for n in (1, 3, 2):
            run = self.order('write-again', run=run['id'], key=rows[n]['key'])
            self.assertEqual((self.states(run), [r['event'] for r in run['rows']], hangs()), (('done', ['done'] * 4), numbers, before), rows[n]['title'])
        self.toggle(run['rows'][1])
        self.assertIn('作者改过的一句。', self.script(run, 1), 'a version of the author is one like any other')

    def test_the_storyline_belongs_to_all_of_its_chapters(self):
        run = self.order(wish=BRIEF)
        first, second = (r['event'] for r in run['rows'])
        shelves = lambda: [(f['name'], f['color'], f['note'], f['events']) for f in self.mod().get('event-folders.json', {}).values()]
        (k, folder), = self.mod()['event-folders.json'].items()
        self.author(EventFolderCfg={'set': {k: {**folder, 'color': '#112233', 'note': '初二到高三'}}, 'remove': [], 'base': {k: folder}})
        self.toggle(run['rows'][0])
        self.assertEqual(shelves(), [('旧磁带', '#112233', '初二到高三', [second])])
        run = self.order('write-again', run=run['id'], key='jam')
        self.assertEqual((self.states(run), shelves()), (('done', ['done', 'done']), [('旧磁带', '#112233', '初二到高三', [first, second])]), 'in its old place')
        for row in run['rows']:
            self.toggle(row)
        self.assertEqual(sum((f[3] for f in shelves()), []), [])
        for row in run['rows'][::-1]:
            self.toggle(row, True)
        self.assertEqual(shelves(), [('旧磁带', '#112233', '初二到高三', [first, second])])

    def test_whoever_writes_a_chapter_it_has_its_number_and_those_of_its_choices(self):
        self.plan(JAM, RAIN, {**RAIN, 'key': 'c', 'title': '还伞', 'after_option': None, 'after': 'jam'})
        self.say = lambda who, text: SMALL[1].replace(FIX + WIND, WIND + FIX) if '写第 1 章' in text else None  # the choices do not stand as they do in the outline
        run = self.order(wish=BRIEF)
        jam, rain, umbrella = (r['event'] for r in run['rows'])
        wanted = next(o for o, r in self.read('OptionCfg').items() if r['content'] == '去修')
        self.assertTrue([3, 2, int(wanted)] in self.read('EvtCfg')[str(rain)]['condition'] and [3, 1, jam] in self.read('EvtCfg')[str(umbrella)]['condition'])
        self.toggle(run['rows'][0])
        made = self.by_hand('jam')
        self.assertEqual(([*made['story']['rows']['events']['set']], {o: r['content'] for o, r in made['story']['rows']['options']['set'].items()}[wanted]), ([str(jam)], '去修'))
        self.saved(**made)
        line = str(jam * 1000 + 1)
        self.author(TalkCfg={'set': {line: {**self.read('TalkCfg')[line], 'content': '作者自己写的开头。'}}, 'remove': [], 'base': {line: self.read('TalkCfg')[line]}})
        mine = self.story()
        with self.assertRaises(api.ApiError) as refusal:
            self.toggle(run['rows'][0], True)
        self.assertEqual((refusal.exception.message, self.story() == mine), ('“绞带”已有新的内容，未恢复。先撤回或删除现有内容，再恢复本章。', True))
        self.assertEqual((self.refused('write-again', run=run['id'], key='jam')[:14], self.story() == mine), ('“绞带”已有新的内容，未重写', True))

    def test_a_line_put_in_at_the_top_moves_all_the_others(self):
        """The script page gives the lines of an event their numbers in the order they stand."""
        run = self.order(wish=BRIEF)
        row = run['rows'][0]
        up, first = (lambda t: t + 1 if t // 1000 == row['event'] else t), row['event'] * 1000 + 1
        talks = {k: r for k, r in self.read('TalkCfg').items() if int(k) // 1000 == row['event']}
        moved = {str(up(int(k))): {**r, 'id': up(int(k)), 'nextTalk': [*map(up, r['nextTalk'])]} for k, r in talks.items()}
        options = {k: {**r, 'talkId': [*map(up, r['talkId'])]} for k, r in self.read('OptionCfg').items() if int(k) // 100 == row['event']}
        self.author(TalkCfg={'set': {str(first): {**talks[str(first)], 'content': '作者在最前面加的一句。', 'nextTalk': [first + 1], 'option': []}, **moved}, 'remove': [], 'base': {}}, OptionCfg={'set': options, 'remove': [], 'base': {}})
        there = self.story()
        self.toggle(row)
        self.assertEqual((self.of(row['event']), row['state']), (set(), 'gone'))
        self.toggle(row, True)
        self.assertEqual((self.story(), row['lines']), (there, len(talks) + 1))
        self.hand().delete_event(self.project.id, row['event'])  # and written by somebody else as another event
        other = self.hand().create_events(self.project.id, [{'title': '另一个事件', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '太阳出来了。'}]}])['events'][0]['id']
        self.change(lambda now: now['events'][0].update(link=other))
        mine = self.story()
        with self.assertRaises(api.ApiError) as refusal:
            self.toggle(row)
        self.assertEqual((refusal.exception.message[:14], self.story() == mine, self.refused('write-again', run=run['id'], key='jam')[:14]), ('“绞带”现在对应另一个事件，', True, '“绞带”已有新的内容，未重写'))

    def test_what_the_author_has_not_saved_is_no_part_of_a_version(self):
        run = self.order(wish=BRIEF)
        row, there = run['rows'][0], self.story()
        line = str(row['event'] * 1000 + 1)
        old = self.read('TalkCfg')[line]
        self.draft({'rows': {'talks': {'set': {line: {**old, 'content': '正在改的一句。'}}, 'remove': [], 'base': {line: old}}}})
        with self.assertRaises(api.ApiError) as refusal:
            self.toggle(row)
        self.assertEqual((refusal.exception.message, self.story() == there), ('“绞带”有未保存的修改。保存后再撤回。', True))
        run = self.order('write-again', run=run['id'], key='jam')
        self.assertEqual((run['why'], self.states(run), self.story() == there), ('“绞带”的事件有未保存的修改，编写已停止。保存后再继续。', ('stop', ['done', 'done']), True))
        self.draft()
        self.author(TalkCfg={'set': {str(int(line) + n): {**self.read('TalkCfg')[str(int(line) + n)], 'content': f'全部换掉的第 {n} 句。'} for n in range(row['lines'])}, 'remove': [], 'base': {}})
        with self.assertRaises(api.ApiError) as refusal:
            self.toggle(row)
        self.assertIn('写入后已全部改写，未撤回', refusal.exception.message)

    def test_a_file_that_is_held_costs_nothing(self):
        """Another program has the outlines open while the first chapter is written, and later the conversation itself."""
        before, write = self.story(), api.StudioStore._write_files

        def held(store, project, files, expected):
            if 'StudentAgeStudio/outlines.json' in files:
                raise PermissionError(13, 'held')
            return write(store, project, files, expected)
        with patch.object(api.StudioStore, '_write_files', held):
            run = self.order(wish=BRIEF)
        self.assertEqual((self.states(run), self.story() == before, 'open' in run['rows'][0], self.records()), (('stop', ['wait', 'wait']), True, False, []), 'no half chapter stays')
        self.assertRegex(run['why'], '^第 1 章“绞带”未能写入：“剧情大纲”的文件正被其他程序占用')
        with patch.object(assistant.Session, 'save', Mock(side_effect=PermissionError(13, 'held'))), self.assertRaises(PermissionError):
            self.order('write-on', run=run['id'])
        self.assertNotIn('write', self.session.data, 'an order that could not begin is no order')
        self.requests, save, times = [], assistant.Session.save, iter(range(99))

        def sometimes(session):
            if next(times) % 3 == 1:
                raise PermissionError(13, 'held')
            save(session)
        with patch.object(assistant.Session, 'save', sometimes), patch.object(self.server.error_logs, 'write', lambda *_, **__: None):
            run = self.order('write-on', run=run['id'])
        self.assertEqual((self.states(run), self.titles(), '写第 1 章' in self.requests[0][1]), (('done', ['done', 'done']), ['绞带', '走廊录音'], False), 'the words of the first chapter were there, and the run does not end over a file')


class Meanwhile(Writes):
    """A chapter takes minutes, and the author goes on working in the window."""
    def test_what_is_not_saved_counts_as_well(self):
        self.plan(JAM, RAIN, {**RAIN, 'key': 'c', 'title': '晴天', 'after_option': None})
        def say(who, text):
            if '写第 1 章' in text:
                self.made = self.by_hand('c')
                self.made['StoryOutlineCfg']['set']['1']['events'][1]['plot'] = '改成在传达室避雨。'
                event = next(iter(self.made['story']['rows']['events']['set']))
                self.made['story']['rows']['talks'] = {'set': {event + '001': {'id': int(event + '001'), 'content': '太阳出来了。', 'roleIds': [-1]}}, 'remove': [], 'base': {}}
                self.draft(**self.made)
        self.say = say
        run = self.order(wish=BRIEF)
        self.assertEqual((self.states(run), run['rows'][2]['note']), (('done', ['done'] * 3), '已由作者编写'))
        self.assertTrue('传达室' in next(text for _, text in self.requests if '写第 2 章' in text) and not any('写第 3 章' in text for _, text in self.requests))
        self.saved(**self.made)
        self.assertEqual((self.titles(), [e['link'] for e in self.outline()['events']]), (['晴天', '绞带', '走廊录音'], [r['event'] for r in run['rows']]), 'the window has saved, and every chapter is there once and tied to its event')

    def test_a_chapter_is_looked_at_once_more_before_it_is_written(self):
        write = lambda: self.hand().create_events(self.project.id, [{'key': 'jam', 'title': '绞带', 'lines': [{'text': '作者自己写的。'}]}], storyline='旧磁带')
        for meanwhile, state, note, one, two in ((write, 'done', '已由作者编写', '绞带', '走廊录音'), (lambda: self.change(lambda row: row['events'].pop(0)), 'gone', '大纲中已没有这一章', '丢带', '避雨')):
            self.plan({**JAM, 'title': one}, {**RAIN, 'title': two, 'after_option': None})
            once = iter([1])
            self.say = lambda who, text: next(once, None) and meanwhile() and None
            run = self.order(wish=BRIEF)
            self.assertEqual((self.states(run), run['rows'][0]['note'], '橡皮' in run['rows'][0]['text']), (('done', [state, 'done']), note, True), 'the words can still be read')
        self.assertEqual(self.titles(), sorted(['绞带', '走廊录音', '避雨']))
        self.plan({**JAM, 'title': '另一章'})
        self.say = lambda who, text: (self.project.path / 'StudentAgeStudio/outlines.json').unlink(missing_ok=True) if '写第 1 章' in text else None
        run = self.order(wish=BRIEF)
        self.assertEqual((self.states(run), run['why'], len(self.titles())), (('stop', ['wait']), '大纲已删除，编写已停止。', 3))

    def test_events_that_were_only_prepared_are_written_into(self):
        made = self.by_hand('jam', 'rain')
        events = made['story']['rows']['events']['set']
        numbers = {e['title']: k for k, e in events.items()}
        events[numbers['绞带']]['condition'] = [*events[numbers['绞带']]['condition'], [20, 1, 101, 7]]  # set by the author on the page of the event
        self.saved(**made)
        self.assertEqual({e['title']: k for k, e in self.read('EvtCfg').items() if k != '901001'}, numbers)
        told = studio_outline.get(self.hand(), self.project.id, 1, True)
        self.assertEqual((told['written'], '绞带' in json.dumps(told.get('nextChapter'), ensure_ascii=False)), (0, True), 'a program outside is given the first chapter as well')
        self.assertTrue(writer.order(self.helper, self.session, '按大纲《旧磁带》编写尚未写成的章节。'))
        self.assertEqual(self.session.data['write']['keys'], ['jam', 'rain'])
        run = self.order(wish=BRIEF)
        self.assertEqual((self.states(run), {r['title']: str(r['event']) for r in run['rows']}, self.titles()), (('done', ['done', 'done']), numbers, ['绞带', '走廊录音']))
        self.assertIn([20, 1, 101, 7], self.read('EvtCfg')[numbers['绞带']]['condition'])
        self.assertEqual(self.refused(), '所选章节均已写成事件。')

    def test_two_conversations_do_not_write_one_outline(self):
        said = []
        def say(who, text):
            if '写第 1 章' in text and not said:
                with self.assertRaises(api.ApiError) as refusal:
                    self.helper.manage({'action': 'write', 'link': 'x', 'project': self.project.id, 'outline': 1})
                said.append(refusal.exception.message)
        self.say, self.session.data['title'] = say, '修磁带'
        run = self.order(wish=BRIEF)
        self.assertEqual((said, self.states(run), self.titles()), (['这份大纲正在对话“修磁带”中编写。编写结束或停止后再开始。'], ('done', ['done', 'done']), ['绞带', '走廊录音']))


class Looks(Writes):
    """After a chapter is in the mod somebody who sees the stage goes over it: the real assistant_eyes, only its model is the pen of these tests. Whatever goes wrong meanwhile
    costs the look and never the chapter, and a chapter and its look are one record."""
    ORDERS = '[2] 罗晓 走近 主角\n[4] 罗晓 坐下\n[6] 罗晓 起身'

    def setUp(self):
        super().setUp()
        self.helper.configure({'look': True})

    def staging(self, author, mod, event, *_):
        """As in the other tests, with somebody on the stage."""
        first = min(int(k) for k in self.read('TalkCfg') if int(k) // 1000 == event)
        author.edit_line(mod, first, cast={'罗晓': '左', '主角': '右'}, background='教室')
        return [], [], {'opened': True, 'scored': False, 'ways': 2}

    def directs(self, first=None, then=None):
        """The director gives ORDERS once and is content with what comes of them. `first`: what happens while they look for the first time."""
        def say(who, text):
            if who != 'director':
                return then and then(who, text)
            if '初稿的演出' not in text:
                return None
            self.there = json.loads(self.session.path.read_bytes())['items'], self.story()
            return first and first() or self.ORDERS
        return say

    def looks(self):
        return [text for who, text in self.requests if who == 'director' and '初稿的演出' in text]

    def staged(self, run, n=0):
        """Who does what in a chapter, by the number of the line."""
        lines = sorted(int(k) for k in self.read('TalkCfg') if int(k) // 1000 == run['rows'][n]['event'])
        return {k: [a[1] for a in self.read('TalkCfg')[str(t)]['roles'] or []] for k, t in enumerate(lines, 1)}

    def test_a_chapter_and_the_look_at_it_are_one_record(self):
        free = []
        self.say = self.directs(lambda: threading.Thread(target=lambda: free.append(self.server.location_lock.acquire(timeout=1) and not self.server.location_lock.release())).start())
        run = self.order(keys=['jam'], wish=BRIEF)
        row, before = run['rows'][0], {**self.mod()}
        items, there = self.there
        card, then = next(i for i in items if i['k'] == 'changes'), next(i for i in items if i['k'] == 'write')['rows'][0]
        self.assertEqual((then['state'], then['turn'], card['turn'], 'open' in then, there['TalkCfg.json'].keys() == before['TalkCfg.json'].keys(), free), ('look', row['turn'], row['turn'], False, True, [True]), 'complete and on disk before anybody is asked, and nothing is locked')
        self.assertEqual((self.states(run), row['look']['count'], len(self.records()), len([*(self.helper.root / 'undo' / self.session.id).iterdir()]), len(self.looks())), (('done', ['done']), 3, 1, 1, 1))
        self.assertRegex(row['look']['said'][0], '^第 2 句“[^”]+”：罗晓走近主角。$')
        self.assertIn(3004, self.staged(run)[2])
        self.assertEqual([(i['name'], i['status'], i['of'] == run['id'], bool(i.get('work'))) for i in self.session.data['items'] if i['k'] == 'tool'][-1], ('direct_event', 'ok', True, True))
        self.assertIn('不必重新编排', self.session.data['told'])
        whole = self.story()
        self.assertEqual((self.toggle(row)['kept'], self.of(row['event']), row['state'], 'look' in row), (0, set(), 'gone', False), 'one click takes back both')
        self.toggle(row, True)
        self.assertEqual((self.story() == whole, row['look']['count']), (True, 3), 'and brings back both')

    def test_whatever_goes_wrong_costs_the_look_and_never_the_chapter(self):
        import assistant_eyes
        def lost(): raise links.LinkError('连接已断开：工具已退出')
        def broken(*_, **__): raise ValueError('no such picture')
        write, on = api.StudioStore._write_files, lambda: self.session.data['items'][-1].get('name') == 'direct_event'
        def held(store, project, files, expected):
            if on():
                raise PermissionError(13, 'held')
            return write(store, project, files, expected)
        stop, talk = lambda: self.helper.stop(self.session.id) and None, lambda: self.session.data.update(mode='read')
        self.plan(JAM, {**RAIN, 'after_option': None})
        for what, first, change, ends in (('a connection', lost, None, 'done'), ('a stop', stop, None, 'stop'), ('仅讨论', talk, None, 'stop'), ('a mistake', None, patch.object(assistant_eyes, 'look', broken), 'done'), ('a file', None, patch.object(api.StudioStore, '_write_files', held), 'done')):
            with self.subTest(what):
                self.session.data['mode'], self.requests, logged = 'auto', [], []
                self.say = self.directs(first)
                with patch.object(self.server.error_logs, 'write', lambda error=None, **_: logged.append(error)), change or contextlib.nullcontext():
                    run = self.order(wish=BRIEF, keys=None if change is None else ['jam'])
                row = run['rows'][0]
                self.assertEqual((run['state'], row['state'], row.get('look'), bool(logged)), (ends, 'done', {'missed': True} if ends == 'done' else None, change is not None))
                if change is None:  # the run goes on, or ends as it does anywhere else
                    self.assertEqual((run['rows'][1]['state'], run['why']), ('done' if ends == 'done' else 'wait', '当前为“仅讨论”，编写已停止。' if what == '仅讨论' else ''))
                self.assertTrue(self.story()['TalkCfg.json'][f"{row['event']}001"]['roles'] and 3004 not in self.staged(run)[2], 'staged as before, and nothing beside it')
                for r in run['rows']:
                    if r['state'] == 'done':
                        self.toggle(r)
                        self.assertEqual(self.of(r['event']), set())

    def test_the_editor_is_closed_while_somebody_looks(self):
        """At four moments: while the director thinks, when the record knows of the changes and the mod does not, when the mod has them, and when their card is still to come."""
        write, wrote = api.StudioStore._write_files, assistant.Assistant._wrote
        def crash():
            kept.append(self.session.path.read_bytes())
            raise SystemExit

        def before(store, *given):
            return crash() if self.looks() else write(store, *given)

        def after(store, *given):
            write(store, *given)
            return crash() if self.looks() else None

        def told(helper, *given):
            wrote(helper, *given)
            return crash() if self.looks() else None
        for change, there in ((None, False), (patch.object(api.StudioStore, '_write_files', before), False), (patch.object(api.StudioStore, '_write_files', after), True), (patch.object(assistant.Assistant, '_wrote', told), True)):
            with self.subTest(there=there, change=change and change.attribute):
                kept, self.requests = [], []
                self.say = self.directs(None if change else crash)
                self.plan(JAM)
                with patch('threading.excepthook'), patch.object(writer.Run, 'show', self.shown(writer.Run.show, kept)), change or contextlib.nullcontext():
                    self.order(wish=BRIEF)
                self.session.path.write_bytes(kept[0])
                self.reopen()
                run = next(i for i in reversed(self.session.data['items']) if i['k'] == 'write')
                row, whole = run['rows'][0], self.story()
                self.assertEqual((self.states(run), 3004 in self.staged(run)[2], len([i for i in self.records() if i['turn'] == row['turn']])), (('done', ['done']), there, 1))
                self.toggle(row)
                self.assertEqual(self.of(row['event']), set())
                self.toggle(row, True)
                self.assertEqual(self.story(), whole, 'and it comes back as it was')
                self.toggle(row)

    def shown(self, show, kept):
        """A closed editor puts nothing on disk any more, although in here the thread goes through its last steps."""
        return lambda run, *given, **more: None if kept else show(run, *given, **more)

    def test_what_the_author_does_while_somebody_looks_stays(self):
        def meanwhile():
            event = str(next(int(k) // 1000 for k in self.there[1]['TalkCfg.json'] if int(k) // 1000 != 901001))
            second, fourth = ({**self.read('TalkCfg')[f'{event}00{n}'], 'content': f'作者改过的第 {n} 句。'} for n in (2, 4))
            self.author(TalkCfg={'set': {f'{event}002': second}, 'remove': [], 'base': {f'{event}002': self.read('TalkCfg')[f'{event}002']}})
            self.draft({'rows': {'talks': {'set': {f'{event}004': fourth}, 'remove': [], 'base': {f'{event}004': self.read('TalkCfg')[f'{event}004']}}}})
        self.say, self.ORDERS = self.directs(meanwhile), '[2] 罗晓 走近 主角\n[4] 罗晓 坐下\n[6] 主角 转身'
        run = self.order(keys=['jam'], wish=BRIEF)
        row, codes = run['rows'][0], self.staged(run)
        self.assertEqual((self.states(run), row['look']['count'], 3004 in codes[2], codes[4], 3005 in codes[6]), (('done', ['done']), 1, False, [], True), 'one line is saved and another is not: both stay as they are')
        self.assertEqual(self.read('TalkCfg')[f"{row['event']}002"]['content'], '作者改过的第 2 句。')
        self.draft()
        self.toggle(row)
        self.assertEqual(self.of(row['event']), set())
        gone = lambda: self.hand().delete_event(self.project.id, next(i for i in self.session.data['items'] if i['k'] == 'write' and i['rows'][0]['state'] == 'look')['rows'][0]['event']) and None
        self.say = self.directs(gone)
        self.plan({**JAM, 'title': '另一章', 'key': 'x'})
        run = self.order(wish=BRIEF)
        self.assertEqual((self.states(run), 'look' in run['rows'][0], [k for k in self.read('TalkCfg') if int(k) // 1000 == run['rows'][0]['event']], self.titles(), self.errors), (('done', ['done']), False, [], [], []), 'the author has deleted it, and it stays deleted')

    def test_a_director_who_says_nothing_of_use_has_not_looked(self):
        self.say = lambda who, text: '抱歉，我无法处理图片内容。' if who == 'director' else None
        row = self.order(keys=['jam'], wish=BRIEF)['rows'][0]
        tool = next(i for i in reversed(self.session.data['items']) if i['k'] == 'tool' and i['name'] == 'direct_event')
        self.assertEqual((row['state'], row.get('look'), tool['status'], '没有需要改动' in tool['result']), ('done', {'missed': True}, 'bad', False))

    def test_when_nobody_looks(self):
        run = self.order(keys=['jam'], wish=BRIEF)
        self.assertEqual((len(self.looks()), 'look' in run['rows'][0]), (1, False), 'nothing was to be changed: nothing is said about it')
        self.toggle(run['rows'][0])
        few = scene(1, '教室', 2, ASKS) + '\n【完】'
        for what, change, say in (('switched off', lambda: self.helper.configure({'look': False}), None), ('a chapter of a few lines', lambda: self.helper.configure({'look': True}), few), ('the last of the allowance', lambda: None, None)):
            self.requests = []
            change()
            self.reopen()
            self.assertEqual(self.helper.overview()['settings']['look'], what != 'switched off', 'the switch stays where it was put')
            left = iter([60, 5, 5])
            with patch.object(self.helper, 'quota', lambda link: {'rows': [{'name': '每周', 'left': next(left, 5) if what == 'the last of the allowance' else 60}]}):
                self.say = lambda who, text: say if '写第 1 章' in text else None
                run = self.order(keys=['jam'], wish=BRIEF)
            self.assertEqual((self.states(run), self.looks()), (('done', ['done']), []), what)
            self.toggle(run['rows'][0])
        self.change(lambda row: row['events'].pop(0))
        self.say = lambda who, text: self.hand().create_events(self.project.id, [{'key': 'rain', 'title': '走廊录音', 'lines': [{'text': f'第 {n} 句。'} for n in range(14)]}], storyline='旧磁带') and None if '写第' in text else None
        self.change(lambda row: row['events'][0].pop('after_option'))
        self.assertEqual((self.order(wish=BRIEF)['rows'][0]['note'], self.looks()), ('已由作者编写', []))

    def test_a_chapter_that_is_written_again_is_looked_at_again(self):
        self.say = self.directs()
        run = self.order(keys=['jam'], wish=BRIEF)
        row, old = run['rows'][0], self.story()
        run = self.order('write-again', run=run['id'], key='jam')  # word for word the same, and the same orders
        self.assertEqual((self.states(run), len(self.looks()), len(row['below']), row['look']['count'], self.story() == old), (('done', ['done']), 2, 1, 3, True))
        self.toggle(row)
        self.assertEqual((self.story() == old, row['state']), (True, 'done'), 'every line belongs to both versions')
        self.toggle(row, True)
        self.say, self.ORDERS = self.directs(then=anew), '[1] 主角 转身'
        run = self.order('write-again', run=run['id'], key='jam')
        self.assertEqual(('主角转身' in row['look']['said'][0], '后门' in self.script(run, 0)), (True, True))
        self.toggle(row)
        self.assertEqual((row['look']['count'], self.story() == old), (3, True), 'the row says of each version what was changed in it')

    def test_what_the_look_has_put_right_is_not_left_to_be_done(self):
        import assistant_eyes
        gone, stays = ({'where': '第 1 句', 'problem': problem, 'fix': ''} for problem in ('有人没有登场。', '有人离得太远。'))
        found = {'done': [f'第 {n} 句“好”：罗晓起身。' for n in range(1, 15)], 'left': ['第 3 句“好”：两人重叠。'], 'saw': False}
        with patch.object(studio_finish, '_laid', lambda *_: ([gone, stays], ['第 2 句看不到说话人。', '第 5 句没有背景。'], {'opened': True, 'scored': False, 'ways': 2})), patch.object(assistant_eyes, 'look', lambda *_, **__: found), \
                patch.object(studio_craft, 'review', lambda *_, **__: {'problems': [stays]}), patch.object(studio_finish, 'rehearsed', lambda *_: ([{'problems': ['第 5 句没有背景。']}], True)):
            run = self.order(keys=['jam'], wish=BRIEF)
        row, card = run['rows'][0], self.records()[0]
        self.assertEqual((row['left'], card['left']), (['有人离得太远。', '第 5 句没有背景。', '第 3 句“好”：两人重叠。'],) * 2)
        self.assertEqual((row['look']['count'], len(row['look']['said']), row['look']['saw'], card['look'] == row['look']), (14, 12, False, True), 'a dozen in words, of the rest how many')
        self.assertNotIn('没有登场', self.session.data['told'])

    def test_the_director_hears_what_the_author_wants_to_see(self):
        self.plan({**JAM, 'staging': '两人整场隔着半个舞台。当晚收到罗晓发来的短信。'}, RAIN)
        self.helper.memory.add('rule', '演出里不用震动')
        self.helper.memory.add('rule', '台词不超过二十字')
        self.order(keys=['jam'], wish=BRIEF + '，结尾轻松一些。镜头安静一点')
        said = self.looks()[0].split('《绞带》')[0]
        for word, there in (('隔着半个舞台', True), ('不用震动', True), ('镜头安静', True), ('短信', False), ('二十字', False), ('12 句', False)):
            self.assertEqual(word in said, there, word)


class Orders(Writes):
    def test_only_the_sentences_of_the_window_start_a_run(self):
        third = {**RAIN, 'key': 'c', 'title': '还伞', 'after_option': None, 'after': 'jam'}
        self.plan(JAM, RAIN, third, {'key': 'old', 'title': '开学', 'original': 1001, 'change': '改一句'})
        for text, keys, wish in (('按大纲《旧磁带》编写第 1 章“绞带”。', ['jam'], ''), ('按大纲《旧磁带》编写尚未写成的章节。', ['jam', 'rain', 'c'], ''), ('确认大纲《旧磁带》，开始编写。', ['jam', 'rain', 'c'], ''), ('按大纲《旧磁带》编写第 1 至 2 章。结尾轻松一些', ['jam', 'rain'], '结尾轻松一些'),
                                 ('按大纲《旧磁带》编写第 1 章“绞带”。让她说“再见”。', ['jam'], '让她说“再见”')):
            self.assertTrue(writer.order(self.helper, self.session, text), text)
            self.assertEqual(self.session.data.pop('write'), {'outline': 1, 'keys': keys, 'wish': wish})
        for text in ('写一条新的剧情线', '继续', '接着写下一章', '按大纲写的第一章太短了', '把第二章的结尾改一下', '按大纲《别的》编写第 1 章“甲”。', '按大纲《旧磁带》编写第 4 章“开学”。', '大纲第二章改成在书店', '请按大纲《旧磁带》编写第 1 章“绞带”。'):
            self.assertFalse(writer.order(self.helper, self.session, text), text)
        self.assertNotIn('write', self.session.data)

    def test_what_cannot_be_written_is_refused_in_plain_words(self):
        for name in ('jam', '绞带', '1', '第一章', '第 1 章'):  # the ways a model calls the first chapter
            writer.begin(self.helper, self.session, '旧磁带', [name])
            self.assertEqual(self.session.data.pop('write')['keys'], ['jam'], name)
        self.assertEqual(self.refused(keys=['rain']), '“绞带”是前置章，尚未编写。请一并编写。')
        self.assertEqual(self.refused(keys=['雨']), '大纲中没有“雨”这一章。本大纲的章：第 1 章“绞带”、第 2 章“走廊录音”。')
        self.change(lambda row: row['events'][1].pop('plot'))
        self.assertEqual(self.refused(), '“走廊录音”尚未填写剧情。请在大纲中填写后再编写。')
        self.change(lambda row: row.update(state='草稿'))
        self.assertEqual(self.refused(), '大纲尚未确认。确认后再开始编写。')
        self.session.data['mode'] = 'read'
        self.assertEqual(self.refused(), '当前为“仅讨论”，不能写入模组。切换修改方式后再开始编写。')
        self.assertEqual((self.session.data['items'], self.requests), ([], []), 'a refusal leaves no trace')

    def test_a_run_waits_for_the_answer_and_the_conversation_goes_on_with_a_model_address(self):
        wants = {'index': 0, 'id': 'c1', 'function': {'name': 'write_chapters', 'arguments': json.dumps({'outline': '旧磁带', 'chapters': ['第 1 章']})}}
        host = self.connect(says(tool_calls=[wants]), says(content='马上开始编写。'), says(content=FIRST), says(content='没有问题'), says(content='第一章的结尾已经改好。'))
        self.helper.send({'id': self.session.id, 'text': '主角的猫叫团子。把第一章写了吧'})
        run = self.over()
        self.assertEqual((self.states(run), [i['k'] for i in self.session.data['items'][:4]]), (('done', ['done']), ['user', 'tool', 'text', 'write']))
        self.assertNotIn('of', self.session.data['items'][1], 'the call itself belongs to the answer')
        self.helper.send({'id': self.session.id, 'text': '第一章的结尾改一下'})
        self.over()
        told = json.loads(host.seen[-1][1])['messages']
        self.assertIn('团子', json.dumps(told, ensure_ascii=False), 'what was said before the run is still known')
        self.assertNotIn('写第 1 章。分', json.dumps(told, ensure_ascii=False), 'and nothing of the talk with the writer')
        self.assertIn(f'“绞带”（{run["rows"][0]["event"]}）', told[-1]['content'])

    def test_who_has_only_confirmed_the_outline_has_not_asked_for_a_chapter(self):
        def work(who, text):
            self.session.data['agreed'] = {'at': 1, 'new': False, 'outline': '1', 'only': '1'}
            answers.append(self.helper.call(self.session, 'write_chapters', {'outline': 1, 'chapters': ['jam']})['content'][0]['text'])
        self.say, answers = work, []
        self.helper.send({'id': self.session.id, 'text': '大纲就这样'})
        self.assertIsNone(self.over())
        self.assertIn('暂不编写', answers[0])
        self.say = lambda who, text: answers.append(self.helper.call(self.session, 'write_chapters', {'outline': 1, 'chapters': ['jam'], 'wish': BRIEF})['content'][0]['text']) if '写第一章吧' in text else None
        self.helper.send({'id': self.session.id, 'text': '写第一章吧'})
        self.assertEqual((self.states(self.over()), 'accepted' in answers[1]), (('done', ['done']), True))

    def test_the_orders_of_one_answer_are_joined(self):
        third = {**RAIN, 'key': 'c', 'title': '晴天', 'after_option': None}
        self.plan(JAM, RAIN, third)
        studio_outline.save(self.hand(), self.project.id, {'title': '伞', 'events': [{**third, 'key': 'u', 'title': '借伞'}]}, confirmed=True)
        def work(who, text):
            if '都写了吧' in text:
                for given in ({'outline': 1, 'chapters': ['jam'], 'wish': BRIEF}, {'outline': '旧磁带', 'chapters': ['c'], 'wish': BRIEF + '，轻松些'}, {'outline': '伞'}):
                    answers.append(self.helper.call(self.session, 'write_chapters', given)['content'][0]['text'])
        self.say, answers = work, []
        self.helper.send({'id': self.session.id, 'text': '第一章和第三章都写了吧，第三章轻松些，再写《伞》'})
        run = self.over()
        self.assertEqual((self.states(run), [r['title'] for r in run['rows']]), (('done', ['done', 'done']), ['绞带', '晴天']))
        asked = {k: next(text for _, text in self.requests if f'写第 {k} 章' in text) for k in (1, 3)}
        self.assertEqual(['轻松些' in asked[k] for k in (1, 3)], [False, True], 'each wish stays with its chapter')
        self.assertTrue('accepted' in answers[0] and 'accepted' in answers[1])
        self.assertIn('《旧磁带》已排在本次回复之后编写，一次编写一份大纲。写完后再编写《伞》。', answers[2])

    def test_a_stop_is_heard_wherever_it_comes(self):
        """修改前确认: no card opens any more once the author has pressed the button, also when nobody was being asked anything at that moment."""
        self.session.data['mode'], checked = 'ask', writer.Run.checked
        def stop(run, *given):
            self.helper.stop(self.session.id)
            return checked(run, *given)
        self.reply = lambda question: self.fail('no card')
        with patch.object(writer.Run, 'checked', stop), patch.object(writer.assistant_reader, 'LEAST', 999):
            run = self.order(keys=['jam'], wish=BRIEF)
        self.assertEqual((self.states(run), self.titles(), 'text' in run['rows'][0]), (('stop', ['wait']), [], True))

    def test_the_words_of_the_author_reach_the_writer(self):
        self.session.data['items'] += [{'k': 'user', 'text': text, 'files': [], 'context': {}} for text in ('很早以前的一句', '主角的猫叫团子', '结尾要在天台', '确认思路《旧磁带》，开始拟定大纲。', '可以', '罗晓说话快')] \
            + [{'k': 'ask', 'id': 'a' * 32, 'form': 'outline', 'kind': '大纲', 'title': '旧磁带', 'outline': 1, 'answer': 'only', 'options': []}, {'k': 'user', 'text': '另外把《开学》改一句', 'files': [], 'context': {}}]
        self.order(keys=['jam'], wish=BRIEF)
        own = re.search('<作者的原话>(.*?)</作者的原话>', self.requests[0][1], re.S)[1]
        self.assertTrue(all(x in own for x in ('团子', '天台', '说话快')) and not any(x in own for x in ('很早以前', '确认思路', '可以', '开学')), own)

    def test_the_outline_page_may_ask_for_a_draft(self):
        self.change(lambda row: row.update(state='草稿'))
        self.assertTrue(writer.order(self.helper, self.session, '按大纲《旧磁带》编写第 1 章“绞带”。'))
        self.assertEqual((self.outline()['state'], self.session.data.pop('write')['keys']), ('已确认', ['jam']), 'whoever asks for exactly this chapter agrees to it')

    def test_a_stop_during_the_answer_cancels_the_order(self):
        def work(who, text):
            self.assertTrue(json.loads(self.helper.call(self.session, 'write_chapters', {'outline': 1})['content'][0]['text'])['accepted'])
            self.helper.stop(self.session.id)
        self.say = work
        self.helper.send({'id': self.session.id, 'text': '写了吧'})
        self.assertIsNone(self.over())
        self.assertNotIn('write', self.session.data)


if __name__ == '__main__':
    unittest.main()
