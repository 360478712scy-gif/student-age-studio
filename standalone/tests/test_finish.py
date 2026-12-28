"""What the program does by itself once an event is written from a script: people come and go, faces, movements, music, a rehearsal. No writer is asked
for any of it, nothing somebody has staged is lost, and whatever goes wrong there the lines are saved."""
import json
import re
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from test_studio_tools import Tools
import craft
import studio_finish
import studio_mcp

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

    def test_every_way_is_tried_and_counted_once(self):
        script = CHAPTER.replace('主角：外面下雨，拿着。', '- 送她\n  主角：我送你。\n  - 撑伞\n    罗晓：伞歪了。\n  - 跑过去\n    罗晓：慢点！\n- 不送\n  主角：路上小心。')
        self.assertIn('3 种走法都试播过', self.chapter(script)[2]['staged'], 'two questions, one of them behind an answer of the other')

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
        made = write()
        made = (write() if made[0] else made)[1]  # what a chapter still lacks before it is written is said once
        call = json.loads(re.search(r'get_outline (\{.*?\})', made['next'])[1])
        self.assertIn('第 2 章“来信”', self.call('get_outline', call, other)[1]['nextChapter'])
        self.assertNotIn('get_outline', self.ask('create_events', events=[{'key': 'b', 'script': CHAPTER.replace('转学', '走')}]).get('next', ''), 'nothing is left to write')


class Inside(Tools):
    """The assistant in the editor window: each event is staged in a step of its own, and in between the window is not kept waiting."""

    def test_every_staging_is_an_operation_of_its_own(self):
        lock, steps, told = threading.RLock(), [], []

        def carry_out(session, spec, run, free=False):
            with lock:
                steps.append(spec['name'])
                return run()
        session = SimpleNamespace(id='s', data={'project': self.project.id, 'projectName': '测试模组', 'items': [], 'link': 'codex', 'mode': 'auto', 'agreed': {'at': 0, 'new': True}}, work=self.root / 'work', shown={}, held={}, wrote=[], kept=None)
        assistant = SimpleNamespace(server=SimpleNamespace(store=self.store, location_lock=lock), settings=dict, before_write=lambda *_: None, carry_out=carry_out, _emit=lambda s, event: told.append((event['name'], event['status'], event['input'])))
        live = studio_mcp.LiveHandler(assistant, session)
        with mock.patch('assistant_rules.before_writing', return_value=''), mock.patch('assistant_story.gate', return_value=''):
            answer = live.handle({'method': 'tools/call', 'params': {'name': 'create_events', 'arguments': {'events': [{'title': t, 'when': '社交时', 'who': '罗晓', 'time': '初一', 'script': CHAPTER} for t in ('一', '二')]}}})
        self.assertFalse(answer['isError'], answer['content'])
        made = json.loads(answer['content'][0]['text'])
        self.assertEqual(steps, ['create_events', 'suggest_staging', 'suggest_staging'])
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

    def test_whoever_has_said_all_they_have_to_say_goes(self):
        talk = [(w, f'{t}。') for t in ('风停了', '几点了', '还早', '那走吧', '再等等', '好') for w in (0, 101)]
        _, moves = self.play((-1, '你和罗晓纯站在校门口，保安坐在一旁。', 202051), (9002, '同学，这里不能停车。'), (0, '马上走。'), (-1, '你把车推到一边。'), *talk)
        self.assertEqual([n for n, line in enumerate(moves) for m in line if m[0] == 9002 and m[1] in craft.LEAVE], [3])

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
