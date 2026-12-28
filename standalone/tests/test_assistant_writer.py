"""The editor writes an agreed outline chapter by chapter. A pen stands where Codex or Claude Code would be: the test says what it writes, for the
writer and for the second reader. The mod and the game are the made-up ones of the other tests."""
import json
import re
import threading
import unittest
import uuid
from unittest.mock import patch

from test_assistant import Assisted, api, says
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

    def test_what_an_outline_gives_arrives_in_the_words_of_the_tools(self):
        text = '梁超：去吗？\n- 去\n  主角：走。\n  你们出了门。\n- 不去\n  梁超：好吧。\n罗晓：回来啦？\n你点点头。'
        def given(gains, text=text, **more):
            m = {'options': ['去', '不去'], 'chapter': {'gains': gains}, **NAMES, **more}
            out, left = writer.rewarded(text, m)
            return {n: s for n, row in enumerate(out.split('\n'), 1) for s in writer.EFFECT.findall(row)}, [form for _, form in left]
        for gains, signs, left in (('梁超好感 +5', {8: '「梁超」的好感 +5'}, []), ('选“去”：信任 +1 份；选“不去”：无', {3: '「信任」按学段增加 +1 份'}, []), ('去得信任一份、心情 -2，不给别的', {}, ['「信任」按学段增加 +1 份', '「心情」 -2']),
                                   ('去：罗晓好感 +1 份；不去：+2 份', {3: '「罗晓」的好感按学段 +1 份', 6: '「罗晓」的好感按学段 +2 份'}, []), ('两种走法都是好感 +5', {8: '「梁超」的好感 +5'}, []), ('好感 +5（若昨晚去过）', {}, ['「梁超」的好感 +5']),
                                   ('获得物品：旧伞', {8: '获得「旧伞」 ×1'}, []), ('获得物品：新谱子（需新建）×1', {}, [])):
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
        case, text, who = self.link['case'], parts[0]['text'], 'reader' if '第一次玩到' in self.rules else 'writer'
        case.requests.append((who, text))
        said, usual = case.say(who, text), SMALL if BRIEF in text else {1: FIRST, 2: SECOND}
        self.emit({'t': 'text', 'id': uuid.uuid4().hex, 'delta': said if said is not None else '没有问题' if who == 'reader' else '[1] =' if '只交回要改的行' in text else usual[1 if '写第 1 章' in text else 2]})


class Writes(Assisted):
    def setUp(self):
        self.requests, self.say, Pen.made = [], lambda who, text: None, []
        super().setUp()
        cache = game_cache(self.root / 'Game')
        cache.mkdir(parents=True, exist_ok=True)
        (cache / 'game-catalog.json').write_text(game.CATALOG, encoding='utf-8')
        original_dialogue.write(self.root / 'Game', game.TALKS, game.OPTIONS)
        for change in (patch.dict(links.DRIVERS, {'acp': Pen}), patch.object(studio_finish, '_laid', self.staging)):
            change.start()
            self.addCleanup(change.stop)
        self.plan(JAM, RAIN)

    def staging(self, author, mod, event, beats=(), only=None):
        """The staging itself has tests of its own and takes its time: here it only leaves a trace. Two tests let it happen."""
        self.beats = beats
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

    def test_whoever_nobody_knows_is_told_by_the_narrator(self):
        self.say = lambda who, text: SMALL[1].replace('- 去修', '传达室大爷（生气）：还不回家？\n- 去修', 1) if '写第 1 章' in text else None
        run = self.order(keys=['jam'], wish=BRIEF)
        self.assertIn('改由已有的人物来说，或写进旁白，例如：传达室大爷说：“……”', self.requests[-1][1])
        self.assertIn('\n传达室大爷说：“还不回家？”\n- 去修', self.script(run, 0), 'the writer has left it as it was')
        self.assertIn('“传达室大爷”不是已有人物，其台词已改为旁白。', run['rows'][0]['left'])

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
        line = next(k for k in self.read('TalkCfg') if int(k) // 1000 == second)
        self.author(TalkCfg={'set': {line: {**self.read('TalkCfg')[line], 'content': '作者改过的一句。'}}, 'base': {line: self.read('TalkCfg')[line]}})
        self.assertIn('写入后又有修改', self.refused('write-again', run=run['id'], key='rain'))
        self.assertEqual(self.read('TalkCfg')[line]['content'], '作者改过的一句。')
        self.hand().delete_event(self.project.id, second)
        run = self.order('write-again', run=run['id'], key='rain')
        self.assertEqual((self.states(run), run['rows'][1]['event'], waits()), (('done', ['done', 'done']), second, ['去修']), 'and once the author has deleted it, it is written like any other')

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

    def test_a_crash_between_writing_and_staging_is_finished_in_the_same_record(self):
        kept = []
        def crash(*_, **__):
            kept.append(self.session.path.read_bytes())
            raise SystemExit
        with patch.object(studio_finish, '_laid', crash), patch('threading.excepthook'):
            self.order(keys=['jam'])
        self.session.path.write_bytes(kept[0])  # nothing of what comes after a crash has happened
        self.reopen()
        self.requests = []
        run = self.order('write-on')
        self.assertEqual((self.states(run), self.requests, [i['turn'] for i in self.records()]), (('done', ['done']), [], [run['rows'][0]['turn']]))
        self.assertEqual([b['mood'] for b in self.beats], [['轻松日常']] * 2, 'the staging was made up for, with the moods of the script')
        self.undo(self.records()[0])
        self.assertEqual(self.read('EvtCfg').keys(), {'901001'})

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
