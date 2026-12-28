"""What a chapter takes, how long it is to be, where it can grow, and whether its text reads like the original.

Everything here is made up. How often the text checks are wrong can only be counted on the game's own tables; `Counted` does it when a folder with
EvtCfg, TalkCfg, OptionCfg and PersonCfg as JSON is named:  STUDIO_TABLES=<folder> python3 -m unittest test_chapter.Counted"""
import json
import os
import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from test_studio_tools import CATALOG, OPTIONS, TALKS, Tools, happening, rows, said
import original_dialogue
import studio_agent
import studio_author
import studio_chapter as chapter
import studio_outline
import studio_script
from storage_paths import game_cache


def read(script):
    """A script as rows, the choices right below the line that offers them."""
    out, spot = [], None
    for row in script.strip().split('\n'):
        who, _, words = row.strip().partition('：')
        if row.startswith('- '):
            spot = len(out) if spot is None else spot
            out.insert(spot, ('-', row[2:]))
            spot += 1
            continue
        spot = spot if row.startswith(' ') else None
        out.append((who, words) if words and len(who) < 5 else ('', row.strip()))
    return out


# as models write: short narration about somebody else's hands, flat lines, a protagonist who only asks
FLAT = '''
放学后，教室里只剩下两个人。
梁超：表我拿到了。
主角：什么时候交？
梁超：下周五。
主角：你想去吗？
他低下头，手指在桌面上划了一下。
梁超：想了很久。
梁超：不敢说。
主角：为什么不说？
他把表格翻过来，背面是空的。
梁超：我爸不会同意。
主角：你问过他吗？
他摇了摇头，没有回答。
梁超：问了也没用。
主角：那就再问一次。
他看着窗外，过了很久才开口。
梁超：你说我该去吗？
- 说实话
  主角：去吧。
  他把表格折好，放进书包。
- 说不知道
  主角：我不知道。
  他把笔帽扣上，站了起来。
梁超：那我再想想。
主角：想好了告诉我。
梁超：知道了。
他背起书包，往门口走去。
楼下有人拍球，一下，又一下。
走廊的灯一盏一盏灭了，影子拖得很长。
'''
# as the original does it: the player thinks, gets it wrong and has something of his own to lose
LIVELY = '''
你本来只想回教室拿落下的雨伞，没想到一推门就看见梁超趴在讲台底下，屁股朝外，像是在找什么宝贝。
主角：喂！你干什么呢！
梁超：（吓一跳）哎哟！你、你走路怎么没声音的啊——
你以为他在偷改作文分数，手心都替他冒汗，赶紧把门关上，又探头看了看走廊有没有老师过来。
主角：你疯啦？！老梁的本子你也敢动，上回翻他抽屉的那个，可是在走廊站了整整一个星期！
梁超：什么本子？我的游戏币滚进去了，那可是我存了一个月、准备周末跟大眼仔一决胜负的最后三个币啊！
大眼仔：（探头）谁叫我？
原来是游戏币。你松了口气，又有点不好意思，只好也跟着趴下来，帮他往讲台底下够。
主角：（小声）我妈要是看见我这身灰，今晚的鸡腿就没了……
梁超：你的鸡腿重要还是我的币重要？
主角：当然是鸡腿！
大眼仔：（偷笑）要不要我去叫老梁来帮忙？
梁超：你敢！
- 用扫帚去捅
  你抄起扫帚往里一捅，三个币叮叮当当全滚了出来，还带出了半块不知道哪一年的饼干。
  梁超：（捂鼻子）这饼干比我爷爷还老吧……
- 去借磁铁
  你跑去实验室借磁铁，结果管理员问你要干什么，你支支吾吾编了半天，最后还是空着手回来了。
  主角：别提了，他说磁铁只借给年级前十。
梁超：算了算了，周末你陪我去，赢了请你喝汽水，输了……输了你请我！
主角：凭什么输了也是我请？！
梁超：（理直气壮）因为你来晚了啊，你要是早五分钟进来，它就不会滚到最里面去了，这个道理你自己想想。
你怎么想都觉得这个道理不对，可一时又说不出哪里不对，只好拎着雨伞跟他们一起下了楼。
主角：（嘟囔）强盗逻辑……
大眼仔：那周末算我一个！
等你走到家门口才想起来，那把雨伞，还落在讲台上。
'''


class Prose(unittest.TestCase):
    def test_a_flat_text_is_told_what_differs_and_where(self):
        rows_, found = read(FLAT), chapter.prose(read(FLAT))
        self.assertEqual({f['sign'] for f in found}, {'玩家称呼', '旁白句长', '旁白主语', '主角想法', '重复句式', '台词句长', '台词口气', '主角情绪'})
        for f in found:
            self.assertTrue(f['rows'] and f['say'] and '好：' in f['how'], f)
            voice = {'玩家称呼': '', '旁白句长': '', '旁白主语': '', '主角想法': '', '重复句式': '', '主角情绪': '主角'}.get(f['sign'])
            self.assertTrue(all(rows_[n][0] == voice if voice is not None else rows_[n][0] not in ('', '-') for n in f['rows']), f)
        self.assertEqual((chapter.prose(read(LIVELY)), chapter.prose(read(LIVELY), fresh=True)), ([], []))

    def test_one_sign_alone_says_nothing_about_what_somebody_wrote(self):
        text = read(LIVELY) + [('', '临走之前他把雨伞递给你，笑得很得意。'), ('', '你还没回过神来，他把三个币在你眼前晃了又晃，你忍不住想抢过来。')]
        self.assertEqual(chapter.prose(text), [])
        self.assertEqual([f['sign'] for f in chapter.prose(text, fresh=True)], ['重复句式'], 'a model hears of it as long as it has just written it')
        text = read(LIVELY) + [('', '两个人同时把头低了下去。'), ('', '漫画里，两个人正在屋顶上决斗。'), ('', '你们两个人笑成一团。')]
        self.assertEqual([(f['sign'], [text[n][1] for n in f['rows']]) for f in chapter.prose(text)], [('玩家称呼', ['两个人同时把头低了下去。'])], 'who the player is, is no matter of taste')

    def test_a_chapter_is_not_told_by_the_narrator_alone(self):
        """A model that is told how good narration reads writes nothing else: 75 to 81 of 100 lines. None of 274 chapters of the original about people has more than 65."""
        tale = [('', '你一早就到了教室，本想趁没人的时候把昨天漏掉的作业补上。')] + [('', f'罗晓说第 {n} 个本子不见了，她翻遍了整个书包也没找到，急得直跺脚。' if n % 3 else f'你正想着第 {n} 件事，没想到窗外突然下起了大雨，只好又坐了回去。') for n in range(30)] + [('罗晓', '（叹气）真的没有了！'), ('主角', '（挠头）别、别急啊！'), *read(LIVELY)[:8], ('', '你后来才想起，那个本子一直放在自己的抽屉里。')]
        found = chapter.prose(tale); alone = next(f for f in found if f['sign'] == '旁白比例')
        self.assertEqual({'说' in tale[n][1] for n in alone['rows'][:5]}, {True}, 'what tells of words is said first')
        self.assertNotIn(0, alone['rows']); self.assertNotIn(len(tale) - 1, alone['rows'])
        spoken = [(('罗晓', words) if n in alone['rows'] else (who, words)) for n, (who, words) in enumerate(tale)]
        self.assertNotIn('旁白比例', [f['sign'] for f in chapter.prose(spoken)])
        self.assertNotIn('旁白比例', [f['sign'] for f in chapter.prose([r for r in tale if not r[0]], fresh=True)], 'a journey only the narrator tells is a form of its own')

    # Models stop as soon as nobody complains any more: what is asked for has to be enough, and then there must be nothing left to say.
    def test_a_text_mended_as_told_has_nothing_left(self):
        text = read(FLAT)
        for f in chapter.prose(text, fresh=True):
            for n in f['rows']:
                text[n] = ('', '你以为这件事就这样过去了，没想到第二天一早，那张皱巴巴的表格又原封不动地躺在了你的桌子上。') if not text[n][0] else (text[n][0], '（挠头）我昨天晚上翻来覆去想了一整夜，越想越觉得不对劲，这事根本就不是这么算的！')
        self.assertEqual(chapter.prose(text, fresh=True), [])

    def test_what_only_shows_over_several_chapters(self):
        flat = [(n, f'第{n}章', read(FLAT)) for n in range(1, 6)]
        found = chapter.across(flat)
        self.assertEqual([re.search('意外|画面或别人|说法不同|他把|反复出现|两个人说话', f['say'])[0] for f in found], ['意外', '画面或别人', '说法不同', '他把', '反复出现', '两个人说话'])
        self.assertTrue(all(set(f['events']) <= {1, 2, 3, 4, 5} and len(f['events']) > 1 and f['how'] for f in found))
        self.assertEqual(chapter.across([(n, f'第{n}章', read(LIVELY)) for n in range(1, 6)]), [])
        self.assertEqual(chapter.across([(n, f'第{n}章', read(FLAT)[:12]) for n in range(1, 6)]), [], 'a call or a few words are no chapter')
        self.assertEqual(chapter.across([flat[0], *((n, f'第{n}章', read(LIVELY)) for n in range(2, 6))]), [], 'once is no habit')


class Length(unittest.TestCase):
    def size(self, chapter_=None, event=None, wish='', row=None, author=None):
        got = chapter.length(author, '', row or {}, chapter_ or {}, event or {'type': 2, 'npc': 3, 'condition': [[1, 12, 101, 7, 9]]}, wish)
        return got['least'], got['low'], got['high']

    def test_what_the_author_says_comes_first(self):
        usual = self.size()
        for wish, wanted in (('每章约 30 句', (24, 27, 34)), ('三四十句就够', (26, 30, 40)), ('写二十到三十句', (17, 20, 30)), ('至少六十句', (60, 60, 78)), ('不超过二十句', (10, 14, 20)), ('这一章短一点', (1, 12, 25)), ('一千二百字左右', (40, 45, 57))):
            self.assertEqual(self.size(wish=wish), wanted, wish)
        for wish in ('台词短一点', '分三场，每场 10 句', '她发来的短信改得俏皮些', '第 3 至 5 句改得狠一点', '只说两三句话就走', '多写写奶奶'):
            self.assertEqual(self.size(wish=wish), usual, f'“{wish}” is not about the length of a chapter')
        self.assertGreater(self.size(wish='写长一点'), usual)
        self.assertEqual(self.size(author=SimpleNamespace(wish='每章约 30 句')), (24, 27, 34), 'the editor lays the words of the message on the author')
        self.assertEqual((self.size(row={'rules': ['每章 30 句左右']}), self.size({'note': '短篇'}), self.size(row={'rules': ['他一口气骂了三十句脏话']})), ((24, 27, 34), (1, 12, 25), usual))

    # “全线五章，总共约 200 句” asked for 200 lines of every chapter, and turned back a chapter of forty.
    def test_a_figure_for_the_whole_story_is_shared_out(self):
        five = lambda text: self.size(row={'events': [{'key': k} for k in 'abcde'], 'rules': [text]})
        self.assertEqual(self.size(row={'rules': ['每章 40 句']}), (32, 36, 46))
        for text in ('全线五章，总共约 200 句', '总共 200 句', '五章总共 200 句', '全文 4800 字', '整条线大约四千八百字', '总篇幅 200 句', '五章合计 200 句', '短篇，五章，全文约 4800 字', '每章 40 句', '每章三场，总共约 40 句', '共 5 章，每章 40 句', '全线五章，每章 960 字'):
            self.assertEqual(five(text), (32, 36, 46), text)
        self.assertEqual((five('全文 12000 字'), five('全文 1.2 万字'), five('篇幅一万二千字')), ((80, 90, 115),) * 3, 'five figures are read whole')
        self.assertEqual(self.size(wish='总共 120 句', author=SimpleNamespace(run=3)), (32, 36, 46), 'three chapters written at once')
        for wish, wanted in (('把后面两章写了，一共 80 句', (32, 36, 46)), ('写第二章，总共 40 句', (32, 36, 46)), ('写第 2 章，约 40 句', (32, 36, 46)), ('总共 160 句', (64, 72, 92)), ('万一行不通就换个地方', self.size())):
            self.assertEqual(self.size(wish=wish, row={'events': [{'key': k} for k in 'ab']}), wanted, wish)

    def test_else_it_is_as_long_as_in_the_original(self):
        line = {'events': [{'key': k} for k in 'abc']}
        event = lambda code, npc: {'type': code, 'npc': npc, 'condition': [[1, 12, 101, 7, 9]]}
        self.assertEqual([self.size(event=event(*e), row=line) for e in ((2, 3), (101, 3), (2, 77001), (71, 101), (101, 0))], [(41, 51, 72), (41, 51, 72), (30, 38, 64), (15, 15, 23), (19, 19, 46)])
        self.assertEqual({self.size(event=event(code, 0)) for code in (0, 1, 3, 101, 802, 901)}, {(19, 19, 46)}, 'at home, at school, somewhere in town')
        self.assertEqual(self.size(event=event(2, 77001)), (24, 30, 62), 'a single event of somebody else is shorter than a storyline of its own')
        self.assertEqual(self.size(event=event(523, 101)), (1, 8, 25), 'a birthday present is no chapter')

    def test_choices_with_endings_of_their_own(self):
        two = lambda a, b, **more: {'key': 'z', 'choices': [{'text': '去', 'leads': a}, {'text': '不去', 'leads': b}], **more}
        self.assertTrue(chapter.ends_apart(two('她当天就跟船走了，再也碰不到', '她留下，一切照旧')))
        self.assertTrue(chapter.ends_apart(two('报名，爸爸签字', '不报', plot='两种结局都要写')))
        self.assertFalse(chapter.ends_apart(two('报名，爸爸签字', '不报')))
        last = two('报名，爸爸签字', '不报')
        self.assertTrue(chapter.ends_apart(last, {'rules': ['去不去由主角决定，两种结局都成立'], 'events': [{'key': 'a'}, last]}))
        self.assertFalse(chapter.ends_apart(last, {'rules': ['两种结局都成立'], 'events': [last, {'key': 'zz'}]}), 'the rule is about the last chapter')
        self.assertFalse(chapter.ends_apart({**last, 'plot': '两种结局', 'choices': [{**c, 'to': 'b'} for c in last['choices']]}), 'they lead on to other chapters')


STORY = {'title': '旧磁带', 'premise': '两人借修带面对升学。', 'tone': '平实', 'people': [{'who': '罗晓', 'part': '从怕旧物损毁到接受变化'}], 'rules': ['第 1 章的回答在第 4 章要被记起', '最后一章两种结局都要写'],
         'events': [{'key': 'jam', 'title': '绞带', 'when': '社交时', 'who': '罗晓', 'time': {'grade': ['初二', '高三']}, 'plot': '复读机绞带，两人商量怎么办。', 'choices': [{'key': 'fix', 'text': '去修'}, {'key': 'pen', 'text': '用铅笔卷回'}]},
                    {'key': 'shop', 'title': '修机铺', 'when': '社交时', 'who': '罗晓', 'after_option': 'jam.fix', 'time': {'grade': ['初二', '高三']}, 'plot': '师傅接好断带。'},
                    {'key': 'home', 'title': '走音', 'when': '社交时', 'who': '罗晓', 'after_option': 'jam.pen', 'time': {'grade': ['初二', '高三']}, 'plot': '磁带走了音。'},
                    {'key': 'rain', 'title': '走廊录音', 'when': '社交时', 'who': '罗晓', 'after': 'shop', 'time': {'grade': ['初三', '高三']}, 'plot': '避雨时录下雨声。罗晓送出旧相机。', 'gains': '旧相机'},
                    {'key': 'end', 'title': '毕业', 'when': '社交时', 'who': '罗晓', 'after': 'rain', 'time': {'grade': '高三'}, 'plot': '重听录音，她问主角走不走。', 'choices': [{'key': 'go', 'text': '一起走'}, {'key': 'stay', 'text': '留在这里'}]}]}
SCRIPTS = {'jam': '罗晓：磁带卷进去了。\n罗晓：怎么办？\n- 去修\n  主角：去修吧。\n- 用铅笔卷回\n  主角：我来卷。\n上课铃响了。', 'shop': '师傅把断带接了起来。\n罗晓：能听了！', 'home': '磁带走了音。\n罗晓：像外星人在唱歌。'}


class Written(Tools):
    """A mod with an outline of five chapters, three of them written: the second and the third lie behind different choices."""
    def setUp(self):
        super().setUp()
        self.ask('save_records', set={'ItemCfg': {'77005': {'id': 77005, 'name': '旧相机', 'desc': '', 'price': 0, 'type': 1}}})
        saved = self.ask('save_outline', confirmed=True, **STORY)
        self.assertNotIn('problems', saved)
        self.ask('create_events', storyline='旧磁带', events=[{'key': key, 'script': script, 'staging': 'manual', 'state': '草稿'} for key, script in SCRIPTS.items()])
        self.author, self.pid = self.handler.get_studio(), self.project.id

    def doc(self):
        return self.author._load(self.pid)[1]


class Material(Written):
    def test_everything_for_somebody_who_can_look_nothing_up(self):
        before = self.files()
        got = chapter.material(self.author, self.pid, '旧磁带', 'rain', '写温和一点')
        self.assertEqual(self.files(), before, 'nothing is written')
        self.assertEqual((got['n'], got['title'], got['least'], got['low'], got['options'], got['apart'], got['shelf']), (4, '走廊录音', 41, 51, [], False, '旧磁带'))
        past = got['text'].split('<前文>')[1].split('</前文>')[0]
        self.assertIn(got['before'], past)
        self.assertIn('- 用铅笔卷回', past, 'chapters are there in full, with their choices')
        self.assertIn('能听了', past)
        self.assertNotIn('外星人', got['text'], 'whoever comes here has taken the other way')
        for words in ('第 5 章“毕业”：重听录音', '避雨时录下雨声', '写温和一点', '初三', '【效果：获得「旧相机」】'):
            self.assertIn(words, got['text'])
        self.assertEqual(got['owed'], ['选过「绞带.去修」', '选过「绞带.用铅笔卷回」'], 'the outline wants the answer of chapter 1 remembered here')
        # what is offered as a sign can really be written
        self.ask('create_events', storyline='旧磁带', events=[{'key': 'rain', 'script': f'【条件：{got["owed"][0]}】\n你想起修好的那一段。\n罗晓：给你。【效果：获得「旧相机」】'}])
        last = chapter.material(self.author, self.pid, '旧磁带', 'end')
        self.assertEqual((last['apart'], last['owed']), (True, []))
        self.assertIn('你想起修好的那一段', last['before'])

    def test_settings_that_cannot_be_written_are_refused_before_a_word_is_asked_for(self):
        self.ask('save_outline', outline='旧磁带', confirmed=True, events=[{'key': 'rain', 'place': '外婆家的阁楼'}])
        before = self.files()
        for key, word in (('rain', '外婆家的阁楼'), ('nobody', 'nobody')):
            with self.assertRaises(studio_agent.AgentError) as refused:
                chapter.material(self.author, self.pid, '旧磁带', key)
            self.assertIn(word, refused.exception.message)
        self.assertEqual(self.files(), before)

    def test_a_trial_refuses_what_the_real_call_refuses_and_writes_nothing(self):
        e, before = self.author._side(self.pid, studio_outline.TABLE)['1']['events'][3], self.files()
        lines = studio_script.read('【气氛：低落难过／独处心事】\n雨下大了。\n罗晓：快躲。')
        made, row = chapter.tried(self.store, self.pid, '旧磁带', e, lines)
        self.assertEqual((made['title'], row['npc'], self.files()), ('走廊录音', 101, before))
        self.assertIn('mood', lines[0], 'the lines themselves stay as they were')
        with self.assertRaises(studio_agent.AgentError) as refused:
            chapter.tried(self.store, self.pid, '旧磁带', e, studio_script.read('【背景：月球背面】\n雨下大了。'))
        self.assertIn('月球背面', refused.exception.message)

    def test_the_short_form_ends_with_the_call(self):
        text = chapter.pack(self.author, self.pid, '旧磁带', 'rain')
        self.assertIn('能听了', text)
        self.assertNotIn('外星人', text)
        tool, given = text.split('\n')[-1].split(' ', 1)
        self.assertFalse(self.call(tool, json.loads(given.replace('……', '雨下大了。\\n罗晓：快躲。')))[0])

    def test_names_of_pictures_and_people_can_be_used_as_they_stand(self):
        self.write('BgCfg', {77001: {'id': 77001, 'url': 'bg/a', 'name': '老渡口'}, 77002: {'id': 77002, 'url': 'bg/b', 'name': '教室'}})
        doc = self.doc()
        names = chapter.scenery(doc)
        self.assertEqual(names[0], '老渡口')
        self.assertNotIn('教室', names, 'two pictures share this name: it would be refused')
        self.assertTrue(all(self.author._background(doc, name) for name in names))
        self.assertTrue(any('罗晓' in v and '像外星人在唱歌' in v for v in chapter.voices(self.author, self.pid, self.author._side(self.pid, studio_outline.TABLE)['1'])), 'a person the handbook does not know speaks as the mod has her speak')


class Wanting(Written):
    def lacks(self, script, key='end', **more):
        return chapter.wanting(self.author, self.pid, {'key': key, 'storyline': '旧磁带', **more}, studio_script.read(script))

    def test_all_that_is_missing_is_said_at_once(self):
        found = self.lacks('罗晓：听听看。\n罗晓：走不走？\n- 一起走\n  主角：走。\n- 再等等\n  主角：等。')
        self.assertEqual(len(found), 2)
        self.assertIn('一次只看到 3 句，这一章应有 51 至 72 句', found[0])
        self.assertIn('第 1 场', found[0])
        self.assertTrue('“留在这里”没有写进剧本' in found[1] and '“一起走”' not in found[1])
        long = '\n'.join(f'罗晓：第{n}句。' for n in range(40))
        way = lambda n, end='': '\n'.join(f'  主角：第{k}句。' for k in range(n)) + '\n  你走了。' + end
        found = self.lacks(f'{long}\n罗晓（难过）：走不走？\n- 一起走 【结束】\n{way(9)}\n- 留在这里\n{way(2)}\n天黑了。')
        self.assertEqual(len(found), 1)
        self.assertTrue('“留在这里”要写到自己的结局' in found[0] and '“一起走”' not in found[0])
        self.assertEqual(self.lacks(f'{long}\n罗晓（难过）：走不走？\n- 一起走 【结束】\n{way(9)}\n- 留在这里 【结束】\n{way(9)}'), [])
        self.assertIn('大纲要求提到之前的选择', ''.join(self.lacks(long.replace('罗晓：第1句', '罗晓（难过）：第1句'), 'rain')))
        self.assertEqual([re.search('没有一句写了情绪|之前的选择', x)[0] for x in self.lacks(long, 'rain')], ['之前的选择', '没有一句写了情绪'])
        self.assertEqual([re.search('大半是旁白|之前的选择', x)[0] for x in self.lacks(long.replace('罗晓：', ''), 'rain')], ['之前的选择', '大半是旁白'], 'the narrator has no face, and a chapter about somebody is not his alone')

    def test_nobody_is_asked_for_more_than_he_wants(self):
        short = '罗晓：听听看。\n雨停了。'
        self.assertEqual(self.lacks(short, 'shop', state='草稿'), [])
        self.assertTrue(self.lacks(short, 'shop'))
        gift = {'key': 'gift', 'title': '生日', 'who': '罗晓'}
        self.assertEqual([bool(chapter.wanting(self.author, self.pid, {**gift, 'when': when}, studio_script.read(short))) for when in ('社交时', '接听来电时', '遇到路人', '赠送生日礼物时')], [True, True, False, False], 'only where the original tells a story')
        self.author.enough = True
        self.assertEqual(self.lacks(short, 'shop'), [])

    def test_a_story_that_names_nobody_is_asked_for_its_length_as_well(self):
        """Chapters of four to nine lines about the family went through without a word. Of the original's 147 such stories 6 are over before twelve lines."""
        lacks = lambda n, second='梁超', **more: chapter.wanting(self.author, self.pid, {'title': '停电', 'when': '新回合开始时', 'time': '初二', **more}, studio_script.read('\n'.join(['罗晓：又停电了。', *[f'{second}：第{k}句。' for k in range(n)]])))
        self.assertIn('这一章应有 19 至 46 句', lacks(6, storyline='家里')[0])
        self.assertEqual([bool(x) for x in (lacks(12, storyline='家里'), lacks(6), lacks(6, storyline='家里', second='罗晓'), lacks(6, storyline='家里', when='由其他剧情引出'), lacks(6, storyline='家里', note='作者要短篇'))], [False] * 5, 'long enough, alone, one voice, a piece of something else, short on purpose')
        self.assertIn('19 至 46 句', self.lacks('罗晓：听听看。\n雨停了。', 'shop', when='必选事件按钮', who='主角')[0])

    def test_a_chapter_that_comes_back_as_short_as_it_was_goes_back_once_more(self):
        told, said = set(), lambda n: self.lacks('\n'.join(f'罗晓：第{k}句。' for k in range(n)), 'shop')
        send = lambda n, **more: chapter.sent_back('修机铺', '篇幅 shop', said(n), lambda marks: [m for m in marks if m not in told and not told.add(m)], **more)
        first, second, third = send(8), send(8), send(8)
        self.assertTrue('还差以下内容' in first and '第 1 场' in first)
        self.assertTrue('仍只有 8 句' in second and '第 1 场' in second and '你来我往' not in second, second)
        self.assertEqual(third, '', 'then it is written')
        told.clear()
        self.assertEqual((bool(send(8)), send(11)), (True, ''), 'somebody has worked on it')
        told.clear()
        self.assertEqual((bool(send(8)), send(8, again=False)), (True, ''), 'edit mode')


class Places(Written):
    def test_a_chapter_grows_one_place_after_another_until_it_is_long_enough(self):
        self.ask('save_outline', outline='旧磁带', confirmed=True, events=[{'key': 'end', 'after': 'shop', 'plot': '毕业那天两人在走廊重听录音，磁带忽然断了。她问主角走不走。'}])
        event = self.ask('create_events', storyline='旧磁带', events=[{'key': 'end', 'script': '毕业那天，两人在走廊重听录音，磁带忽然断了。\n罗晓：断了。\n罗晓：你走不走？\n- 一起走\n  主角：走。\n- 留在这里\n  主角：不走。\n天黑了。', 'staging': 'manual', 'state': '草稿'}])['events'][0]['id']
        ten = '\n'.join(f'罗晓：又补了第{n}句。' if n % 2 else f'你想了想第{n}件事。' for n in range(10))
        words, taken, far = lambda t: (self.doc()['talks'][str(t)]['content']), [], 0
        while far < 41:
            place = chapter.places(self.author, self.pid, self.doc(), event)[0]
            at = {k: place[k] for k in ('after', 'before') if k in place}
            self.assertTrue(len(at) == 1 and '8 至 14 句' in place['say'], place)
            self.assertNotIn(at, taken, 'no place is named twice')
            taken.append(at)
            self.ask('add_lines', event=event, script=ten, **at)
            rows_ = chapter.heard(self.author, self.doc(), event)[0]
            question = rows_.index(('罗晓', '你走不走？'))
            self.assertEqual(rows_[question + 1:question + 3], [('-', '一起走'), ('-', '留在这里')], 'nothing gets between a question and its answers')
            far = max(len(self.played(event, choice)) for choice in ('一起走', '留在这里'))
        self.assertEqual(words(taken[0]['after']), '毕业那天，两人在走廊重听录音，磁带忽然断了。', 'first of all what the outline wants shown and one line passes over')
        self.assertLess(len(taken), 7)

    def test_where_ways_meet_at_a_question_everybody_gets_the_new_lines(self):
        event = self.ask('create_events', events=[{'title': '去不去', 'when': '社交时', 'who': '罗晓', 'staging': 'manual', 'script': '罗晓：来了。\n【条件：看过「开学」】\n罗晓：又见面了。\n罗晓：去不去？\n- 去\n  主角：去。\n- 不去\n  主角：不去。'}])['events'][0]['id']
        place = next(p for p in chapter.places(self.author, self.pid, self.doc(), event) if '问题来得太早' in p['say'])
        self.assertEqual(self.doc()['talks'][str(place['before'])]['content'], '去不去？')
        self.ask('add_lines', event=event, before=place['before'], script='罗晓：等一下。\n主角：怎么了？')
        for words in chapter.heard(self.author, self.doc(), event)[0], [('', w) for w in self.played(event, '去')]:
            at = [w for _, w in words].index('去不去？')
            self.assertEqual([w for _, w in words][at - 2:at], ['等一下。', '怎么了？'])


class Voice(Tools):
    """A made-up original with one long chapter about somebody who talks a lot: a scene, a choice with two ways, and where they meet."""
    def setUp(self):
        super().setUp()
        tell = lambda n: f'你以为第{n}个箱子里装的是书，没想到一打开全是罗晓攒下来的旧磁带，你只好蹲下来陪着一盘一盘地数过去。'
        say = lambda n: '（叹气）' + '说来话长，' * (n % 6 + 1) + f'第{n}盘是我外婆留下来的！'
        lines, options, at = {}, {}, 1003000
        kinds = [(-1, tell), (101, say), (0, lambda n: f'我要第{n}盘！'), (101, lambda n: f'第{n}盘不行。')]
        for n in range(1, 73):
            who, words = kinds[n % 4]
            way = '甲路' if 25 <= n < 45 else '乙路' if 45 <= n < 65 else ''
            row = said(at + n, way + words(n), who, following=[at + n + 1])
            row.update({24: {'nextTalk': [], 'option': [100301, 100302]}, 44: {'nextTalk': [at + 65]}, 72: {'nextTalk': []}}.get(n, {}))
            lines[str(at + n)] = row
        options = {str(100300 + k): {'id': 100300 + k, 'content': w, 'talkId': [at + t], 'talkId2': [], 'effect': [], 'precondition': []} for k, w, t in ((1, '翻箱子', 25), (2, '先回家', 45))}
        game = json.loads(CATALOG)
        game['tables']['EvtCfg'].update(rows(happening(1003, '数磁带', 1003001, condition=[[1, 12, 101, 7, 9]])))
        cache = game_cache(self.root / 'Game')
        (cache / 'game-catalog.json').write_text(json.dumps(game, ensure_ascii=False), encoding='utf-8')
        original_dialogue.write(self.root / 'Game', {**TALKS, **lines}, {**OPTIONS, **options})
        self.author = studio_author.Author.around(self.store)
        self.chapters = chapter._chapters_of(self.author, self.author._load(self.project.id)[1], 101)

    def test_pieces_and_single_lines_show_how_somebody_speaks(self):
        self.assertIn('数磁带', [title for _, title, _ in self.chapters])
        (title, piece), *_ = chapter.samples(self.chapters, '罗晓', '初中', '翻出外婆的旧磁带')
        self.assertTrue(title == '数磁带' and 12 <= len(piece) <= 16)
        lines = next(rows_ for _, title, rows_ in self.chapters if title == '数磁带')
        self.assertFalse([a for (_, a), (_, b) in zip(lines, lines[1:]) if '甲路' in a and '乙路' in b], 'nothing leads from one way into the other: no piece may do so')
        self.assertTrue(any(t.startswith('主角：') for t in piece) and any(t.startswith('你以为') or '路你以为' in t for t in piece))
        how, lines = chapter.sayings(self.chapters, '罗晓', '初中', '外婆的磁带')
        sizes = [len(t) for t in lines]
        self.assertTrue(5 < len(lines) < 8 and sizes[0] < 12 and sizes[-1] > 30 and '超过 25 字' in how, lines)

    def test_a_chapter_about_her_brings_her_voice(self):
        self.ask('save_outline', confirmed=True, title='磁带', events=[{'key': 'a', 'title': '翻箱', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '初二'}, 'plot': '翻出外婆的旧磁带。'}])
        text = chapter.material(self.author, self.project.id, '磁带', 'a')['text']
        self.assertTrue('“数磁带”中的一段' in text and '罗晓的台词' in text, text[-3000:])


@unittest.skipUnless(os.environ.get('STUDIO_TABLES'), 'needs a folder with tables of the game')
class Counted(unittest.TestCase):
    """How often the checks accuse the original itself: its chapters of 30 to 130 lines about the ten main people, one edition of each."""
    PEOPLE = (3, 101, 102, 103, 104, 105, 201, 202, 203, 204)

    def test_the_original_is_seldom_accused(self):
        whole = lambda text: int(float(text)) if float(text).is_integer() else float(text)  # the game writes 102.0 where 102 is meant
        table = lambda name: {str(int(float(k))): r for k, r in json.loads((Path(os.environ['STUDIO_TABLES']) / f'{name}.json').read_text(encoding='utf-8'), parse_float=whole).items()}
        doc = {'events': table('EvtCfg'), 'talks': table('TalkCfg'), 'options': table('OptionCfg'), 'persons': table('PersonCfg')}
        author, some = studio_author.Author.__new__(studio_author.Author), []
        for key in sorted((k for k, e in doc['events'].items() if int(e.get('npc') or 0) in self.PEOPLE and int(e.get('type') or 0) in (2, 101) and e.get('talkId')), key=int):
            rows_ = chapter.heard(author, doc, int(key))[0]
            texts, count = {t for who, t in rows_ if len(t) > 5}, sum(who != '-' and bool(t) for who, t in rows_)
            if 20 <= count and not any(len(texts & other) > .4 * min(len(texts), len(other)) for *_, other in some):
                some.append((key, count, rows_, texts))
        chapters = [c for c in some if 30 <= c[1] <= 130]
        found = [{f['sign'] for f in chapter.prose(c[2])} for c in chapters]
        wrong, strange = sum(bool(f - {'玩家称呼'}) for f in found), sum('玩家称呼' in f for f in found)
        lives = {}
        for key, _, rows_, _ in some:
            lives.setdefault((doc['events'][key]['npc'], key[0]), []).append((key, doc['events'][key].get('title'), rows_))
        five = [life[n:n + 5] for life in lives.values() for n in range(len(life) - 4)]
        sorts = [{re.search('意外|画面或别人|说法不同|他把|反复出现|两个人说话', f['say'])[0] for f in chapter.across(x)} for x in five]
        shares = {sort: sum(sort in s for s in sorts) / len(five) for sort in ('意外', '画面或别人', '说法不同', '他把', '反复出现', '两个人说话')}
        print(f'{len(chapters)} chapters, {wrong} accused of two signs and more, {strange} of forgetting the player; {len(five)} stretches of five, {({k: f"{100 * v:.1f} %" for k, v in shares.items()})}')
        self.assertLess(wrong, .035 * len(chapters))
        self.assertLess(strange, .015 * len(chapters))
        self.assertLess(max(shares.values()), .05)


if __name__ == '__main__':
    unittest.main()
