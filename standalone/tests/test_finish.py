"""What the program does by itself once an event is written from a script: people come and go, faces, movements, music, a rehearsal. No writer is asked
for any of it, nothing somebody has staged is lost, and whatever goes wrong there the lines are saved."""
import json
import re
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from test_chapter import FLAT
from test_studio_tools import Tools
import craft
import studio_finish
from studio_agent import AgentError
import studio_mcp
import studio_script
import studio_stage

CHAPTER = """【背景：202011】【气氛：低落难过／告别分离／4】
放学以后，你和罗晓坐在教室里，谁也没有先走。
罗晓（难过）：我下周就要转学了。
主角（惊讶）：转学？！
罗晓低下头，把书包带子绕在手上。
罗晓（难过）：我爸调去鹏城了，票都买好了。
主角（惊讶）：那你还回来吗？
罗晓（认真）：不知道。你别告诉别人。
你想说点什么，却只是把伞塞到她手里。
主角：外面下雨，拿着。
罗晓撑开伞，朝楼梯口跑去。
【背景：202051】
你一个人走到走廊尽头，才想起自己没有伞。
主角（难过）：……算了，淋一回也不要紧。"""


class Finish(Tools):
    def write(self, name, rows):  # the made-up mod has no tables of its own here
        super().write(name, rows)

    def chapter(self, script=CHAPTER, **more):
        """create_events as a program calls it: (the event's number, its lines, the answer)."""
        made = self.ask('create_events', events=[{'title': '罗晓主线', 'when': '社交时', 'who': '罗晓', 'time': '初一', 'script': script, **more}])
        return made['events'][0]['id'], made['events'][0]['lineIds'], made

    def roles(self, line):
        return [tuple(a) for a in self.talk(line)['roles']]

    def test_one_call_writes_stages_scores_and_rehearses_a_chapter(self):
        event, ids, made = self.chapter()
        self.assertRegex(made['staged'], '^站位、表情与动作.*音乐已按原版习惯编排，试播过。')
        self.assertTrue(self.side('audio-cues.json')['bgm'], 'the mood of the script is all the music needs')
        self.assertNotIn('mood', json.dumps(self.read('TalkCfg'), ensure_ascii=False))
        for word in ('配乐', '演出：', 'left', 'stumbles'):
            self.assertNotIn(word, json.dumps(made, ensure_ascii=False), 'what is done is not asked for')
        self.assertIn(f'review_event {{"event": {event}}}', made['next'])
        before = self.files()
        self.assertEqual(studio_finish.lay(self.handler.studio, self.project.id, event)[1], [])
        self.assertEqual(self.files(), before, 'a second time there is nothing left to do')

    def test_the_stage_does_what_the_words_say(self):
        _, ids, _ = self.chapter()
        of = lambda n, *codes: [(a[0], a[1]) for a in self.roles(ids[n]) if a[1] in codes]
        self.assertEqual(sorted(of(0, 1001, 1002)), [(0, 1002), (101, 1002)], 'who sits there does not come walking in')
        self.assertEqual((of(3, 3000), of(4, 3000)), ([], []), 'the same feeling named once more changes nothing')
        self.assertEqual((of(1, 3000), of(2, 3000), of(5, 3000)), ([(101, 3000)], [(0, 3000)], []))
        self.assertTrue(of(3, 3001, 3004), 'who is told to do something does it on that very line')
        self.assertEqual(of(9, 3005, 2001)[-1], (101, 2001), 'she runs off, out of the picture')
        self.assertEqual(of(10, 1001, 1002), [(0, 1001)], 'he comes walking')

    def test_a_feeling_shows_before_the_words(self):
        """Of the faces that belong to somebody's words the original puts six of ten on the narration before them, when that tells what this person does."""
        script = re.sub('（[^（）]{2}）：', '：', CHAPTER).replace('罗晓：我爸', '罗晓（害羞）：我爸').replace('主角：外面', '主角（认真）：外面')
        _, ids, _ = self.chapter(script)
        faces = lambda n: [(a[0], a[2]) for a in self.roles(ids[n]) if a[1] == 3000]
        self.assertEqual((faces(3), faces(4), faces(7), faces(8)), ([(101, 4)], [], [(0, 6)], []))

    def test_the_plan_of_the_writer_brings_on_whoever_never_speaks(self):
        lines = studio_script.read(CHAPTER.replace('你想说点什么，', '梁超靠在门口，没有进来。你想说点什么，'))
        lines[0]['there'] = ['罗晓', '梁超', '没有这个人']
        made = studio_finish.create(self.handler.studio, self.project.id, [{'title': '罗晓主线', 'when': '社交时', 'who': '罗晓', 'time': '初一', 'lines': lines}])
        ids = made['events'][0]['lineIds']
        self.assertEqual([n for n, t in enumerate(ids) if any(a[0] == 3 and a[1] in craft.ENTER for a in self.roles(t))], [7], 'on the line that shows him')
        self.assertNotIn('there', json.dumps(self.read('TalkCfg'), ensure_ascii=False))
        self.assertFalse([t for t in self.chapter(CHAPTER.replace('你想说点什么，', '梁超靠在门口，没有进来。你想说点什么，'), title='二')[1] if any(a[0] == 3 for a in self.roles(t))], 'without a plan the narrator may only speak of him')

    def test_what_was_taken_off_by_hand_does_not_come_back(self):
        event, ids, _ = self.chapter()
        self.ask('edit_line', talk_id=ids[9], exit='无', actions='无')
        self.assertFalse([a for a in self.roles(ids[9]) if a[1] in craft.LEAVE])
        self.ask('suggest_staging', event=event, feelings={str(ids[1]): '担心'}, apply=True)
        self.assertEqual([a for a in self.roles(ids[9]) if a[1] != 3000], [], 'she stays, as she was told to')
        other = self.another()  # somebody else knows nothing of it
        self.call('suggest_staging', {'event': event, 'apply': True}, other); self.assertTrue([a for a in self.roles(ids[9]) if a[1] in craft.LEAVE])

    def test_where_ways_meet_everybody_sees_the_same(self):
        """What a line gets was settled on the first way that reaches it. After another answer she said it with the face she had before, whoever was sent off stood there still,
        and somebody who had come on one of the ways only spoke in the middle of the picture."""
        asks = '【背景：202011】\n你和罗晓坐在教室里，谁也没有先走。\n罗晓：周六去看电影吗？\n- 去\n  主角：去！\n  罗晓（高兴）：说好了。\n- 叫上梁超\n  主角：梁超，过来一下！\n  梁超：来了来了。\n  罗晓（难过）：……哦。\n' + \
               '罗晓（高兴）：那我把票根留给你！\n主角：好。\n【退场：罗晓，梁超】\n铃响了，走廊上全是人。\n你一个人留在教室里擦黑板。\n主角：周六……穿什么好。'
        event, shown = self.chapter(asks)[0], lambda *way: {line['text']: line['onStage'] for line in self.ask('play_event', event=event, choices=[*way])['lines']}
        for pick in (0, 1):
            self.assertIn('高兴', shown(pick)['那我把票根留给你！']['罗晓']); self.assertEqual([*shown(pick)['你一个人留在教室里擦黑板。']], ['白雨'])
        event = self.chapter('【背景：202011】\n你和罗晓坐在教室里，谁也没有先走。\n罗晓：下雨了。\n【条件：智力达到 30】\n  罗晓：你听，有人来了。\n  梁超：是我。\n【表情：罗晓 高兴】梁超：伞给你们！\n罗晓：你自己呢？\n梁超：我跑回去。\n主角：别跑，地上滑。', title='二')[0]
        self.assertNotEqual([*shown()], [*shown('失败')], 'two ways')
        for way in ((), ('失败',)):
            self.assertIn('梁超', shown(*way)['伞给你们！']); self.assertNotIn('未写登场', json.dumps(shown(*way), ensure_ascii=False))

    def test_what_the_script_says_stays(self):
        """An exit was dropped when the same person speaks again within two lines, though the script brings her back, and in a short chapter with many faces those of the writer went."""
        _, ids, _ = self.chapter('【背景：202011】\n罗晓趴在桌上转笔，看见你就坐直了。\n罗晓（高兴）：我去买水，你等着。\n主角：快去快回。\n【退场：罗晓】\n罗晓抓起钱包跑了出去。\n教室里一下子安静了，只剩下风扇在转。\n【登场：罗晓 左】\n罗晓（担心）：……我忘了带钱。\n主角：钱包不是在你手里吗？\n罗晓：空的。\n主角：哈哈哈。\n罗晓：别笑了！')
        moves = lambda n: {a[1] for a in self.roles(ids[n]) if a[0] == 101}
        self.assertTrue(moves(3) & {*craft.LEAVE}); self.assertTrue(moves(5) & {*craft.ENTER})
        faces = [a[2] for t in ids for a in self.roles(t) if a[:2] == (101, 3000)]
        self.assertEqual([n for n in faces if n], [1, 12], 'glad and worried, as it says there')

    def test_every_option_is_tried_however_the_questions_stand(self):
        """One answer was dealt out for every question of the event, in the order of the lines: a question that only some of them meet, or a single button in front of one, and the
        rehearsal of a sound chapter failed."""
        for title, script in (('一', '- 送她\n  主角：我送你。\n  - 撑伞\n    罗晓：伞歪了。\n  - 跑过去\n    罗晓：慢点！\n  - 等雨停\n    罗晓：好。\n- 不送 【结束】\n  主角：路上小心。'), ('二', '- 打开信\n  信封里只有一张票。\n主角：去看吗？\n- 去\n  罗晓：说好了。\n- 不去\n  罗晓：哦。')):
            seen, play = [], studio_stage.play
            with mock.patch('studio_stage.play', side_effect=lambda *a, **k: seen.append(play(*a, **k)) or seen[-1]):
                event, _, made = self.chapter(CHAPTER.replace('主角：外面下雨，拿着。', script + '\n罗晓：明天呢？\n- 明天见\n  罗晓：好。\n- 再说\n  罗晓：嗯。'), title=title)
            told = json.dumps(made, ensure_ascii=False)
            self.assertIn('每个选项都试播过', made['staged']); self.assertNotIn('没有用到', told); self.assertNotIn('没有编排完', told)
            offered = {o for t in self.read('TalkCfg').values() if t['id'] // 1000 == event for o in t['option'] if o != 1}
            self.assertEqual({line['choose'] for p in seen for line in p['lines'] if 'choose' in line}, {self.read('OptionCfg')[str(o)]['content'] for o in offered}); self.assertLessEqual(len(seen), 4)
        never = self.chapter(CHAPTER.replace('主角：外面下雨，拿着。', '- 送她\n  主角：我送你。\n- 不送\n  主角：路上小心。\n- 回去 【条件：选过「三.送她」】\n  主角：走吧。'), title='三')[2]
        self.assertIn('2 种走法都试播过', never['staged'], 'the third one can never be chosen, and nobody says that it has been')

    def test_a_staging_reads_and_saves_the_mod_once(self):
        """On a mod of 30,000 lines every reading and saving takes a second and more, and a chapter had three saves and a dozen readings."""
        author, count = self.handler.studio, {'_load': 0, '_save': 0}
        event, _, _ = self.chapter(state='草稿')
        kind = type(author)
        spies = [mock.patch.object(kind, name, autospec=True, side_effect=(lambda real, name: lambda *a, **k: (count.update({name: count[name] + 1}), real(*a, **k))[1])(getattr(kind, name), name)) for name in count]
        with spies[0], spies[1]:
            studio_finish.lay(author, self.project.id, event, [studio_finish.beat('低落难过／告别分离', self.read('EvtCfg')[str(event)]['talkId'][0])])
            self.assertEqual(count, {'_load': 1, '_save': 1}); self.assertTrue(self.side('audio-cues.json')['bgm'])
            made = self.ask('create_events', events=[{'title': f'罗晓主线{n}', 'when': '社交时', 'who': '罗晓', 'time': '初一', 'script': CHAPTER} for n in range(3)])
            self.assertEqual(count['_save'], 1 + 2, 'three chapters are written once and staged once'); self.assertIn('3 个事件的站位', made['staged'])
        self.assertFalse({'_load', '_draft', '_save', '_faults'} & set(vars(author)), 'and afterwards it works on the disk again')
        with mock.patch.object(kind, '_save', side_effect=AgentError('模组刚被编辑器修改。')), mock.patch('studio_author.Author.create_events', return_value={'events': made['events']}):
            lost = studio_finish.create(author, self.project.id, [{'title': 'x', 'lines': studio_script.read(CHAPTER)} for _ in range(3)])
        self.assertEqual(([f[0]['problem'] for f in lost['left'].values()], 'staged' in lost), (['演出没有编排完：模组刚被编辑器修改。'] * 3, False), 'nothing of it was saved, and it says so')

    def test_short_events_drafts_and_events_staged_by_hand_stay_as_they_were_written(self):
        few = '\n'.join(CHAPTER.split('\n')[:7])
        for script, more in ((few, {}), (CHAPTER, {'state': '草稿'}), (CHAPTER, {'staging': 'manual'})):
            with self.subTest(more):
                _, ids, made = self.chapter(script, title=str(more), **more)
                self.assertNotIn('staged', made)
                self.assertFalse([a for t in ids for a in self.roles(t) if a[1] in (1001, 2001, *craft.SORTS['动作'])])
        self.assertEqual(self.side('audio-cues.json').get('bgm') or [], [])

    def test_lines_that_are_added_are_staged_and_nothing_else_is_touched(self):
        event, ids, _ = self.chapter()
        self.ask('edit_line', talk_id=ids[4], actions=[['罗晓', '摇晃']], expression='高兴')
        before = {t: self.talk(t) for t in ids}
        more = self.ask('add_lines', event=event, after=ids[4], script='【气氛：搞笑】\n主角：鹏城有什么好的。\n她把脸转过去，看着窗外。\n罗晓（难过）：有海。\n你走到她旁边，也往外看。\n主角：这里也有海。')
        self.assertIn('编排', more['staged'])
        self.assertEqual([self.talk(t) for t in ids if t != ids[4]], [before[t] for t in ids if t != ids[4]])
        self.assertEqual(self.talk(ids[4])['roles'], before[ids[4]]['roles'])
        self.assertTrue([a for t in more['lineIds'] for a in self.roles(t) if a[1] in craft.SORTS['动作']])

    def test_lines_that_are_added_meet_the_stage_as_it_is(self):
        """The old lines were played with everything the program would do to them, which it does not: a feeling went to the narration in front and was never written, an exit was
        left out because she had gone there already."""
        script = '【登场：罗晓 右，主角 左】' + '\n'.join(CHAPTER.split('\n')[:9]) + '\n罗晓低下头，不说话了。'
        event, ids, _ = self.chapter(script, staging='manual')
        more = self.ask('add_lines', event=event, after=ids[-1], script='罗晓（害羞）：其实我不想走。\n主角：那就别走。\n罗晓：嗯。')['lineIds']
        self.assertIn((101, 3000, 4), self.roles(more[0])); self.assertEqual(self.roles(ids[-1]), [])
        event, ids, _ = self.chapter(script.replace('罗晓低下头，不说话了。', '罗晓接过伞，转身跑出了教室。'), title='二', staging='manual')
        more = self.ask('add_lines', event=event, after=ids[-1], script='【退场：罗晓】\n她的脚步声越来越远。\n你在座位上坐了很久。\n主角：……鹏城啊。')['lineIds']
        self.assertTrue([a for a in self.roles(more[0]) if a[0] == 101 and a[1] in craft.LEAVE]); self.assertEqual([*self.ask('play_event', event=event)['lines'][-1]['onStage']], ['白雨'])

    def test_whatever_goes_wrong_while_staging_the_lines_are_saved_and_the_answer_says_so(self):
        with mock.patch('studio_craft.suggest', side_effect=RuntimeError('x')):
            event, ids, made = self.chapter()
        self.assertEqual(len(ids), 12)
        self.assertNotIn('staged', made)
        told = next(t for t in made['unfinished'] if '没有编排完' in t)
        self.carry_out(re.search(r'suggest_staging \{.*?\}(?=$|。)', told)[0])
        self.assertTrue([a for t in ids for a in self.roles(t) if a[1] in craft.SORTS['动作']])

    def carry_out(self, call):
        tool, _, given = call.partition(' ')
        return self.ask(tool, **json.loads(given))

    def test_nobody_is_covered_by_somebody_who_comes_in(self):
        """The second one in the middle stands 300 to the left of it, where the first one has gone meanwhile."""
        talk = [{'speaker': '罗晓', 'text': '往这边站。', 'background': 202011, 'enter': '中', 'actions': [['罗晓', '移动', -300]]}, {'speaker': '梁超', 'text': '来了。', 'enter': '中'}, {'speaker': '罗晓', 'text': '好。'}, {'speaker': '梁超', 'text': '开始吧。'}, {'speaker': '罗晓', 'text': '嗯。'}]
        event = self.ask('create_events', events=[{'title': '合照', 'when': '社交时', 'who': '罗晓', 'staging': 'manual', 'lines': talk}])['events'][0]['id']
        covered = lambda: [f for f in self.ask('review_event', event=event)['problems'] if '站在同一处' in f['problem']]
        self.assertEqual(len(covered()), 1)
        studio_finish.lay(self.handler.studio, self.project.id, event)
        self.assertEqual(covered(), [])

    def test_the_next_day_begins_with_a_dark_picture_and_everybody_in_their_place(self):
        """The words say that a night has passed, and the picture went on as if nothing had. Whoever still has something to do is there again where they stood, everybody else is gone."""
        script = """【背景：202011】
放学以后，你和罗晓坐在教室里。
罗晓：我下周就要转学了。
主角：转学？！
梁超：我先回去了。
罗晓走到你跟前，把书包带子绕在手上。
第二天，罗晓的座位空了一半，她正往纸箱里收书。
罗晓：你来得真早。
主角：睡不着。
罗晓：帮我拿一下这本。
主角：好。"""
        event, ids, made = self.chapter(script)
        self.assertEqual(self.talk(ids[5])['bg'], -1)
        stage = studio_stage.play(self.handler.studio, self.project.id, event)['lines']
        self.assertEqual(([*stage[4]['onStage']], {*stage[5]['onStage']}), (['罗晓', '白雨', '梁超'], {'罗晓', '白雨'}))
        place = lambda n: {a[0]: sum(b[2] for b in self.roles(ids[n]) if b[0] == a[0] and b[1] == 3004) + craft.HOME[a[3]] for a in self.roles(ids[n]) if a[1] in craft.ENTER}
        self.assertLessEqual(abs(place(5)[0] - place(5)[101]), 600, 'she had come up to him the day before')
        self.assertEqual((made.get('left'), made.get('stumbles')), (None, None))

    def test_nobody_chooses_a_feeling_for_the_writer(self):
        calls = lambda fix, problem='', **more: studio_finish.ready({'fix': fix, 'problem': problem, **more})
        self.assertEqual(calls('先 edit_line {"talk_id": 7, "cast": {"罗晓": "左"}}，再 edit_line {"talk_id": 8, "text": "改过的话"}'), [{'talk_id': 7, 'cast': {'罗晓': '左'}}], 'never a word')
        self.assertEqual(calls('', lines=[{'talk_id': 7, 'text': '……', 'expression': '无'}, {'talk_id': 8, 'text': '……', 'expressions': {'罗晓': '高兴'}}]), [{'talk_id': 7, 'expression': '无'}])
        self.assertEqual(len(calls('edit_line {"talk_id": 7, "expression": "认真"}', '“罗晓”初中没有编号 16 的画面，显示的是默认表情。')), 1)

    def test_a_mood_becomes_a_beat(self):
        self.assertEqual(studio_finish.beat('低落难过／独处心事／4', 7), {'from': 7, 'mood': ['低落难过'], 'scene': ['独处心事'], 'strength': 4})
        self.assertEqual(studio_finish.beat('紧张', 7), {'from': 7, 'mood': ['紧张对抗'], 'scene': ['日常闲聊'], 'strength': 4})
        self.assertEqual(studio_finish.quiet({'beats': [{'mood': '平淡'}], 'lines': [{'text': '一', 'mood': '平淡'}]}), {'beats': [{'mood': '平淡'}], 'lines': [{'text': '一'}]})

    def test_what_is_missing_comes_one_place_at_a_time_with_the_call_that_mends_it(self):
        event, ids, made = self.chapter()
        self.assertEqual([t[:2] for t in made['unfinished'] if t[:2] in ('篇幅', '文字', '表情')], ['篇幅'], 'a text that still grows is not gone over yet')
        call = re.search(r'add_lines (\{.*?\})', ' '.join(made['unfinished']))[1]
        self.assertIn(call, made['next'])
        given = {**json.loads(call), 'script': '你翻了翻课本。\n罗晓：你在找什么？\n主角：没找什么。\n她笑了。'}
        more = self.ask('add_lines', **given)
        place = lambda a: {k: v for k, v in json.loads(re.search(r'add_lines (\{.*?\})', ' '.join(a['unfinished']))[1]).items() if k != 'script'}
        self.assertNotEqual(place(more), place(made), 'the next place is another one')
        self.handler.studio.enough = True  # the author wants no more of it
        self.addCleanup(delattr, self.handler.studio, 'enough')
        self.assertNotIn('篇幅', ' '.join(self.chapter(title='短')[2].get('unfinished', ())))

    def test_a_long_chapter_in_which_nobody_ever_comes_walking_is_named(self):
        """Twelve of 692 events of the original with thirty lines and more have no slide at all, and nobody saw that as long as only the other movements were counted."""
        lines = [{'text': '你坐在教室里。', 'background': 202011, 'cast': {'主角': '中'}}, {'text': '罗晓从门口跑了进来。', 'cast': {'罗晓': '右'}}, *({'speaker': ('罗晓', '主角')[n % 2], 'text': f'第 {n} 句。'} for n in range(30))]
        event, ids = self.event(*lines, title='罗晓主线', time='初一', staging='manual')
        look = lambda: [p for p in self.ask('review_event', event=event)['problems'] if '滑入或滑出' in p['problem']]
        found = look()[0]
        self.assertEqual([x['talk_id'] for x in found['lines']], [ids[1]])
        self.ask('edit_line', **{k: v for k, v in found['lines'][0].items() if k != 'text'})
        self.assertEqual((self.codes(ids[1]), look()), ([(101, 1001)], []))

    def test_a_flat_sentence_that_stands_there_twice_is_named_by_its_line(self):
        """All of them are rewritten in one call that has them as keys: what two people say became the same new sentence in both places."""
        twice = '他低下头，手指在桌面上划了一下。'
        event, ids, _ = self.chapter('【背景：202011】' + FLAT.strip().replace('楼下有人拍球，一下，又一下。', twice))
        fix = next(p['fix'] for p in self.ask('review_event', event=event)['problems'] if p['where'].endswith('的文字'))
        self.assertIn(f'edit_line {{"talk_id": {ids[5]}, "text": "……"}}', fix); self.assertNotIn(twice, fix[fix.index('batch_edit {'):]); self.assertEqual(self.talk(ids[5])['content'], twice)

    def test_a_program_outside_gets_the_text_to_read_it_through_once(self):
        event, ids, _ = self.chapter()
        other = self.another()
        other.told = {'剧情规则'}
        look = lambda: self.call('review_event', {'event': event}, other)[1]
        first = look()
        self.assertIn(f'{ids[1]} 罗晓', first['script'])
        self.assertIn('batch_edit {', first['readThrough'])
        self.assertNotIn('script', look())
        self.ask('edit_line', talk_id=ids[1], text='我后天就要转学了。')
        self.assertIn('后天', look()['script'], 'another text is read again')

    def test_a_program_outside_is_led_on_to_the_next_chapter_of_an_outline(self):
        self.ask('save_outline', confirmed=True, title='伞', events=[{'key': k, 'title': t, 'when': '社交时', 'who': '罗晓', 'time': '初一', 'plot': '两人在教室里说起转学的事。'} for k, t in (('a', '转学'), ('b', '来信'))])
        other = self.another()
        other.told = {'剧情规则'}
        write = lambda: self.call('create_events', {'events': [{'key': 'a', 'script': CHAPTER}]}, other)
        made = next(answer for wrong, answer in (write() for _ in range(3)) if not wrong)  # what a chapter still lacks before it is written is said first, and once more that it is short
        call = json.loads(re.search(r'get_outline (\{.*?\})', made['next'])[1])
        self.assertIn('第 2 章“来信”', self.call('get_outline', call, other)[1]['nextChapter'])
        self.assertNotIn('get_outline', self.ask('create_events', events=[{'key': 'b', 'script': CHAPTER.replace('转学', '走')}]).get('next', ''), 'nothing is left to write')


class Inside(Tools):
    """The assistant in the editor window: each event is staged in a step of its own, and in between the window is not kept waiting."""

    def test_every_staging_is_an_operation_of_its_own(self):
        lock, steps, told = threading.RLock(), [], []

        def carry_out(session, spec, run, free=False, own=False):
            with lock:
                steps.append((spec['name'], own))
                return run()
        session = SimpleNamespace(id='s', data={'project': self.project.id, 'projectName': '测试模组', 'items': [], 'link': 'codex', 'mode': 'auto', 'agreed': {'at': 0, 'new': True}}, work=self.root / 'work', shown={}, held={}, wrote=[], kept=None)
        assistant = SimpleNamespace(server=SimpleNamespace(store=self.store, location_lock=lock), settings=dict, before_write=lambda *_: None, carry_out=carry_out, _emit=lambda s, event: told.append((event['name'], event['status'], event['input'])))
        live = studio_mcp.LiveHandler(assistant, session)
        with mock.patch('assistant_rules.before_writing', return_value=''), mock.patch('assistant_story.gate', return_value=''):
            answer = live.handle({'method': 'tools/call', 'params': {'name': 'create_events', 'arguments': {'events': [{'title': t, 'when': '社交时', 'who': '罗晓', 'time': '初一', 'script': CHAPTER} for t in ('一', '二')]}}})
        self.assertFalse(answer['isError'], answer['content'])
        made = json.loads(answer['content'][0]['text'])
        self.assertEqual(steps, [('create_events', False), ('suggest_staging', True), ('suggest_staging', True)], 'what this answer has just written is moved without a question')
        self.assertEqual([(name, status, given['event']) for name, status, given in told], [('suggest_staging', status, e['id']) for e in made['events'] for status in ('run', 'ok')])
        self.assertIn('2 个事件的站位', made['staged'])


class Staging(unittest.TestCase):
    """craft.arrange on made-up lines, with people the original has pictures of."""
    PEOPLE = {0: {'names': [], 'gender': None}, 3: {'names': ['梁超杰', '超杰'], 'gender': 1}, 101: {'names': ['罗晓纯', '晓纯'], 'gender': 2}, 9001: {'names': ['小贩'], 'gender': 1}, 9002: {'names': ['保安'], 'gender': 1}}

    def play(self, *lines, **more):
        """[{person: (x, which way they look, how low)}] line by line, and the movements that were laid on. A line: (who, words[, background[, roles]])."""
        talks = {str(n): {'id': n, 'roleIds': [who], 'content': text, 'bg': rest[0] if rest else 0, 'roles': rest[1] if len(rest) > 1 else [], 'nextTalk': [n + 1] if n < len(lines) else [], 'option': [] if n < len(lines) else [1]} for n, (who, text, *rest) in enumerate(lines, 1)}
        bgs = {202011: {}, 202051: {}}
        made = craft.arrange([1], talks, {}, bgs, people=self.PEOPLE, main=101, stage='初中', sex=0, **more)
        stage, on, moves = craft.Stage(bgs), [], []
        for n in range(1, len(lines) + 1):
            moves.append(craft.merged(made[n], talks[str(n)]['roles']))
            did = stage.step({**talks[str(n)], 'roles': moves[-1]})
            on.append({w: (x, '左' if face == 1 else '右', y) for w, (_, x, y, face, _) in did['on'].items()})
        return on, moves

    def test_two_who_stand_together_look_at_each_other(self):
        on, _ = self.play((-1, '你和罗晓纯并肩坐在教室里。', 202011), (101, '今天风好大。'), (0, '是啊。'), lover=True)
        left, right = sorted(on[-1].values())
        self.assertEqual((left[1], right[1], right[0] - left[0]), ('右', '左', 300))
        on, moves = self.play((-1, '你站在教室里等人。', 202011), (-1, '梁超杰从后门走了进来。'), (3, '等很久了？'), (0, '刚到。'))
        self.assertEqual({w: v[1] for w, v in on[-1].items()}, {0: '左', 3: '右'} if on[-1][3][0] < on[-1][0][0] else {0: '右', 3: '左'})
        self.assertIn([3, 1001], [m[:2] for m in moves[1]])

    def test_whoever_speaks_again_at_once_only_turned_to_go(self):
        lines = [(-1, '你和罗晓纯站在教室门口。', 202011), (101, '我走了。'), (-1, '罗晓纯转身走向门口。', 0, [[101, 2002, 0]]), (101, '……算了。'), (0, '嗯。')]
        leaves = lambda **more: [m[1] for m in self.play(*lines, fresh=range(1, 6), **more)[1][2] if m[1] in craft.LEAVE]
        self.assertEqual((leaves(), bool(leaves(brought=[4]))), ([], False)); lines[3] = (101, '……算了。', 0, [[101, 1002, 1, 3, 0]]); self.assertTrue(leaves(brought=[4]), 'the script says that she comes back')

    def test_hunched_shoulders_are_not_crouching(self):
        self.assertEqual(craft.low('你缩着脖子往渡口走。', [0, 101], self.PEOPLE), {})
        self.assertEqual(craft.low('罗晓纯蹲在墙角，你缩着肩站在旁边。', [0, 101], self.PEOPLE), {101: -150})

    def test_things_of_theirs_go_their_own_way(self):
        does = lambda text, w: craft.doing(text, w, [0, 101], self.PEOPLE)
        self.assertEqual((does('她的影子在前面拖得很长。', 101), does('她的手伸了过来。', 101)), ([], ['她的手伸了过来']))
        self.assertEqual(does('你正要跳回岸上，一枚硬币从肩膀后面递了过来。', 0), ['你正要跳回岸上'])
        self.assertEqual((does('她远远看见你就小跑过来。', 0), does('她远远看见你就小跑过来。', 101)), ([], ['她远远看见', '就小跑过来']))
        self.assertEqual((does('她推开门，看见你，咧了咧嘴。', 0), does('她推开门，看见你，咧了咧嘴。', 101)), ([], ['她推开门', '看见', '咧了咧嘴']))

    def test_whoever_goes_with_the_last_words_of_a_scene_is_seen_to_go(self):
        _, moves = self.play((-1, '你和梁超杰坐在教室里。', 202011), (3, '走，去操场。'), (-1, '你拉着他往外跑。'), (-1, '走廊上没有人。', 202051), (0, '快点。'))
        self.assertEqual(sorted(m[0] for m in moves[2] if m[1] == 2001), [0, 3])
        self.assertEqual(len({m[2] for m in moves[2] if m[1] == 2001}), 1, 'together, the same way')
        self.assertFalse([m for m in moves[0] if m[1] == 1001], 'they sat there')

        for last in ('他把书包往肩上一甩，跑向校门口。', '梁超杰撑开伞，走进了雨里。'):
            self.assertIn((3, 2001), [tuple(m[:2]) for m in self.play((-1, '你和梁超杰站在教室门口。', 202011), (0, '再见。'), (3, '明天见。'), (-1, last))[1][-1]])
        self.assertNotIn(2001, [m[1] for m in self.play((-1, '你和梁超杰站在教室门口。', 202011), (0, '过来。'), (3, '来了。'), (-1, '他走向你，把伞递了过来。'))[1][-1]])

    def test_whoever_has_said_all_they_have_to_say_goes_when_two_others_go_on(self):
        """Of three people 73 of 100 who say no more are gone within five lines in the original, of four and five hardly half: there somebody vanished while the text went on
        about all of them."""
        talk = [(w, f'{t}。') for t in ('风停了', '几点了', '还早', '那走吧', '再等等', '好') for w in (0, 101)]
        gate = [(-1, '你和罗晓纯站在校门口，保安坐在一旁。', 202051), (9002, '同学，这里不能停车。'), (0, '马上走。'), (-1, '你把车推到一边。')]
        gone = lambda *lines, who=9002, **more: [n for n, line in enumerate(self.play(*lines, **more)[1]) for m in line if m[0] == who and m[1] in craft.LEAVE]
        every = lambda *lines: {'fresh': range(1, len(lines) + 1)}
        self.assertEqual(gone(*gate, *talk, **every(*gate, *talk)), [3])
        self.assertEqual(gone(*gate, *talk), [], 'only what has just been written: later on somebody may have taken that off')
        for later in ((-1, '你们三个人都没有说话。'), (0, '保安，几点关门？'), (-1, '保安站了起来。')):
            lines = [*gate, *talk[:9], later, *talk[9:]]
            self.assertEqual([n for n in gone(*lines, **every(*lines)) if n < 12], [], later[1])
        more = [(-1, '你和罗晓纯站在校门口，梁超杰推着车，保安坐在一旁。', 202051), (9002, '同学，这里不能停车。'), (3, '马上走。'), (-1, '你把车推到一边。'), *talk]
        self.assertEqual((gone(*more, **every(*more)), gone(*more, who=3, **every(*more))), ([], []))

    def test_a_movement_goes_with_what_is_said_and_told(self):
        """What the original hardly ever has on such words is not laid on: a bob on a sigh, a laughing face over somebody who gives thanks, a startled one over a mother who
        says that she has known all along."""
        some = lambda who, text: [m[1:3] for m in self.play((-1, '你和罗晓纯站在教室里，小贩坐在一旁。', 202011), (101, '你来了。'), (0, '嗯。'), (9001, '来得正好。'), (who, text), (0, '好。'))[1][4] if m[0] > 0 and m[1] in craft.SORTS['动作']]
        for who, text in ((101, '（叹气）算了！'), (101, '唉！'), (-1, '罗晓纯叹了口气，低下头。'), (9001, '原来你早就知道了，怎么了？'), (9001, '谢谢你，真的谢谢你。'), (9001, '哈哈……我怎么办，我难过死了。'), (9001, '（苦笑）没事。')):
            self.assertEqual(some(who, text), [], text)
        self.assertEqual(some(9001, '哈哈哈，你看你！'), [[3009, 64]])
        self.assertEqual((some(101, '（跳起来）快跑！！')[0][0], some(9001, '你给我站住！！')[0][0]), (3001, 3002))

    def test_whoever_shows_a_feeling_already_does_not_show_it_twice(self):
        lines = [(-1, '你和小贩站在教室门口。', 202011), (9001, '哈哈哈，太好了！！', 0, [[9001, 3009, 64, 0]]), (0, '嗯。'), (9001, '哈哈，走吧。')]
        _, moves = self.play(*lines)
        self.assertEqual(([m for m in moves[1] if m[1] in craft.SORTS['动作']], [m for m in moves[3] if m[1] == 3009]), ([[9001, 3009, 64, 0]], []))

    def test_a_silent_one_is_seen_when_he_belongs_to_the_scene(self):
        """The original stages 73 of 104 who speak elsewhere in the event and do two things here, and 31 of 160 who never say a word: these only when the plan of the writer
        has them there."""
        talk = [(w, '嗯，我知道了。') for _ in range(4) for w in (0, 101)]
        there = lambda *lines, who=9002, **more: [n for n, on in enumerate(self.play(*lines, **more)[0]) if who in on]
        mute = [(-1, '你和罗晓纯走到校门口。', 202051), (-1, '保安站在门口，朝你们点了点头。'), *talk]
        self.assertEqual((there(*mute), there(*mute, there={1: {9002}})[:2]), ([], [1, 2]))
        self.assertEqual(there(*mute[:1], (0, '保安呢？'), *talk, there={1: {9002}}), [], 'nobody shows him')
        later = [*mute[:1], *talk[:4], (-1, '第二天，你们又走到校门口。'), *mute[1:]]
        self.assertEqual(there(*later, there={1: {101}, 6: {9002}})[:1], [6], 'a scene of the plan that goes on in front of the same picture')
        both = [(9002, '进来吧。', 202011), (0, '谢谢。'), *mute]
        self.assertEqual(there(*both)[:2], [0, 1]); self.assertIn(3, there(*both), 'he has spoken before, and is told to do two things here')

    def test_somebody_comes_in_every_chapter_unless_all_of_them_sit_there(self):
        talk = [(w, '嗯。') for _ in range(11) for w in (3, 0)]
        slides = lambda *lines: sorted(m[0] for line in self.play(*lines)[1] for m in line if m[1] in (1001, 2001))
        self.assertEqual(slides((-1, '教室外面的雨下个不停。', 202011), *talk), [0], 'the words leave it open, and the original has nobody come in 13 of 776')
        self.assertEqual(slides((-1, '你和梁超杰坐在教室里。', 202011), *talk), [])
        self.assertEqual(slides((-1, '教室外面的雨下个不停。', 202011), *talk[:8]), [], 'a short one may do without')
        self.assertEqual(slides((-1, '梁超杰蹲在教室门口。', 202011), *talk[:8]), [0], 'he is there, you come')

    def test_whoever_belongs_to_one_answer_only_does_not_stand_there_before_the_question(self):
        talks = {str(n): {'id': n, 'roleIds': [who], 'content': text, 'bg': 202051 if n == 1 else 0, 'nextTalk': [n + 1] if n in (1, 2, 5) else [], 'option': [1, 2] if n == 3 else []} for n, who, text in (
            (1, -1, '你和梁超杰往回走，天快黑了。'), (2, 3, '前面那家店还开着。'), (3, 0, '进去看看，还是回家？'), (5, 9001, '两位买点什么？'), (6, 3, '看看。'), (8, 3, '那走吧。'))}
        made = craft.arrange([1], talks, {'1': {'id': 1, 'talkId': [5]}, '2': {'id': 2, 'talkId': [8]}}, {202051: {}}, people=self.PEOPLE, main=3, stage='初中', sex=0)
        self.assertEqual({t: sorted(w for w, *_ in made[t]['enter']) for t in made if made[t]['enter']}, {1: [0, 3], 5: [9001]})

    def test_as_much_is_moved_as_the_words_tell_of(self):
        busy, idle = '他把书翻开，又合上，抬头看了看你，伸手去拿桌上的水杯。', '外面的天色一点一点暗下来，路灯亮了，雨还没有停的意思。'
        count = lambda text: sum(bool([m for m in line if m[1] in craft.SORTS['动作']]) for line in self.play((-1, '你和梁超杰坐在教室里。', 202011), *[x for _ in range(6) for x in ((-1, text), (3, '嗯，我知道了。'), (0, '那就好。'))])[1])
        self.assertGreaterEqual(count(busy), 3)
        self.assertLessEqual(count(idle), 1)


if __name__ == '__main__':
    unittest.main()
