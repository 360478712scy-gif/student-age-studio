"""Outlines: kept with the mod, checked by the rules events are written by, and followed by whoever writes the chapters.
Nobody's version gets lost: an agreed outline is not changed behind the author's back, and two people may edit at once."""
import contextlib
import json
import os
import random
import re
import unittest
from pathlib import Path

from test_studio_tools import Tools
import craft
import save_all
import studio_logic
import studio_outline
import studio_plot
from workspace import api

STORY = {'title': '旧磁带', 'premise': '两人借修带面对升学。', 'tone': '平实', 'people': [{'who': '罗晓', 'part': '从怕旧物损毁到接受变化'}], 'rules': ['只预设认识罗晓'],
         'events': [{'key': 'jam', 'title': '绞带', 'when': '社交时', 'who': '罗晓', 'time': {'grade': ['初二', '高三']}, 'after': 1001, 'plot': '复读机绞带，两人商量怎么办。', 'choices': [{'key': 'fix', 'text': '去修', 'leads': '约好去修带', 'to': 'shop'}, {'text': '用铅笔卷回', 'leads': '走音'}], 'gains': '无'},
                    {'key': 'shop', 'title': '修机铺', 'when': '社交时', 'who': '罗晓', 'after_option': 'jam.fix', 'time': {'grade': ['初二', '高三']}, 'plot': '师傅接好断带。'},
                    {'key': 'rain', 'title': '走廊录音', 'when': '社交时', 'who': '罗晓', 'after': 'jam', 'time': {'grade': ['初三', '高三']}, 'plot': '避雨时录下雨声。'}]}


def writing(key):
    """The same chapter as create_events takes it."""
    e = next(e for e in STORY['events'] if e['key'] == key)
    lines = [{'speaker': '罗晓', 'text': '磁带卷进去了。', **({'options': [{'key': 'fix', 'text': '去修'}, {'text': '用铅笔卷回'}]} if key == 'jam' else {})}]
    return {**{k: v for k, v in e.items() if k in ('key', 'title', 'when', 'who', 'time', 'after', 'after_option')}, 'lines': lines}


class Outlines(Tools):
    def outline(self, ident=1):
        return self.side('outlines.json')[str(ident)]

    def keep(self, **more):
        return self.ask('save_outline', **{**STORY, **more})

    def test_an_outline_is_kept_as_it_was_written(self):
        saved = self.keep()
        self.assertEqual((saved['id'], saved['state'], saved.get('problems')), (1, '草稿', None))
        read = self.ask('get_outline')
        self.assertEqual({k: read[k] for k in ('title', 'premise', 'tone', 'people', 'rules')}, {k: STORY[k] for k in ('title', 'premise', 'tone', 'people', 'rules')})
        self.assertEqual(read['events'], STORY['events'])

    def test_the_same_choice_can_stand_in_two_places_as_long_as_nobody_asks_for_it(self):
        choice = {'text': '算了'}, {'text': '再试一次'}
        self.keep(events=[STORY['events'][0], {'key': 'end', 'title': '收尾', 'when': '社交时', 'who': '罗晓', 'after': 'jam', 'time': {'grade': ['初三', '高三']}, 'plot': '……', 'choices': [{'key': 'stop', **choice[0]}, {'key': 'go', **choice[1]}]}], confirmed=True)
        self.ask('create_events', storyline='旧磁带', events=[writing('jam')])
        ask = lambda text: {'speaker': '罗晓', 'text': text, 'options': [{**c, 'lines': [{'speaker': '主角', 'text': f'{text}{c["text"]}。'}]} for c in choice]}
        given = {'storyline': '旧磁带', 'events': [{'key': 'end', 'lines': [ask('早上怎么说？'), ask('晚上呢？')]}]}
        wrong, made = self.call('create_events', given)
        made = self.ask('create_events', **given) if wrong else made
        self.assertEqual(len(made['events'][0]['options']) if 'options' in made['events'][0] else 4, 4)
        self.assertEqual(self.outline()['events'][1]['link'], made['events'][0]['id'])

    def test_what_could_not_be_played_is_named_by_chapter(self):
        broken = [{'key': 'a', 'title': '甲', 'when': '社交时', 'plot': '……'}, {'key': 'b', 'title': '乙', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '高三'}, 'plot': '……'},
                  {'key': 'c', 'title': '丙', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '初一'}, 'after': 'b', 'plot': '……'}, {'key': 'd', 'title': '丁', 'when': '每天', 'who': '罗晓', 'plot': '……'},
                  {'key': 'e', 'title': '戊', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '初一'}, 'after_option': 'a.nothing', 'plot': '……'}, {'key': 'f', 'title': '己', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '初一'}, 'choices': [{'text': '走', 'to': '不存在'}], 'plot': '……'},
                  {'key': 'g', 'title': '庚', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '初一'}}]
        problems = self.keep(events=broken)['problems']
        self.assertEqual({p['key'] for p in problems}, set('acdefg'))
        self.assertIn('不会触发', next(p['problem'] for p in problems if p['key'] == 'c'))

    # Both chapters behind one choice were asked for: nobody ever saw the chapter where the ways meet again.
    def test_a_chapter_behind_both_sides_of_a_choice_is_pointed_out(self):
        fork = {**STORY['events'][0], 'choices': [{'key': 'fix', 'text': '去修'}, {'key': 'pen', 'text': '卷回'}]}
        way = lambda key, option: {'key': key, 'title': key, 'when': '社交时', 'who': '罗晓', 'after_option': option, 'plot': '……'}
        meet = {'key': 'meet', 'title': '汇合', 'when': '社交时', 'who': '罗晓', 'after': ['shop', 'home'], 'plot': '……'}
        problems = self.keep(events=[fork, way('shop', 'jam.fix'), way('home', 'jam.pen'), meet])['problems']
        self.assertEqual([p['key'] for p in problems], ['meet'])
        self.assertIn('[3, 1, "shop", "home"]', problems[0]['problem'])
        self.assertNotIn('problems', self.ask('save_outline', outline=1, events=[{'key': 'meet', 'after': None, 'condition': [[3, 1, 'shop', 'home']]}]))
        self.assertNotIn('after', self.outline()['events'][3], 'null empties a field')

    # One way has a chapter of its own, the other has none. The chapter where they meet came too early or not at all.
    def test_where_only_one_way_goes_on_the_meeting_waits_for_both(self):
        fork = {'key': 'jam', 'title': '绞带', 'when': '社交时', 'who': '罗晓', 'condition': [[7, 1, 101, 20]], 'plot': '……', 'choices': [{'key': 'fix', 'text': '去修', 'to': 'shop'}, {'key': 'pen', 'text': '卷回'}]}
        shop = {'key': 'shop', 'title': '修机铺', 'when': '社交时', 'who': '罗晓', 'after_option': 'jam.fix', 'condition': [[7, 1, 101, 30]], 'plot': '……'}
        meet = lambda **more: {'key': 'meet', 'title': '汇合', 'when': '社交时', 'who': '罗晓', 'plot': '……', **more}
        told = lambda *events: [(p['key'], p['problem']) for p in studio_outline.check(self.handler.get_studio(), self.project.id, studio_outline.clean({**STORY, 'events': list(events)}))]
        for more in ({'after': 'jam'}, {'after': 'jam', 'condition': [[7, 1, 101, 30]]}, {'after': 'jam', 'time': {'grade': '高三'}}, {'condition': [[3, 1, 'jam']]}):  # nothing keeps it behind the shop
            (key, text), = told(fork, shop, meet(**more))
            self.assertEqual((key, '抢先' in text, '[3, 3, "jam.pen", "shop"]' in text), ('meet', True, True), more)
        (key, text), = told(fork, shop, meet(after='shop'))
        self.assertEqual((key, '卷回' in text, '[3, 3, "jam.pen", "shop"]' in text), ('meet', True, True))
        for more in ({'after': 'jam', 'condition': [[7, 1, 101, 40]]}, {'after': 'jam', 'time': {'grade': '高三'}, 'condition': [[7, 1, 101, 30]]}, {'condition': [[3, 3, 'jam.pen', 'shop']]}):
            self.assertEqual(told(fork, shop, meet(**more)), [], more)
        self.assertEqual(told({**fork, 'choices': [fork['choices'][0], {'key': 'pen', 'text': '算了', 'leads': '剧情线到此结束'}]}, shop, meet(after='shop')), [], 'the other way is meant to end')
        side = {'key': 'side', 'title': '另一章', 'when': '社交时', 'who': '罗晓', 'after': 'jam', 'condition': [[7, 1, 101, 60]], 'plot': '……'}
        self.assertEqual(told(fork, shop, meet(after='shop'), side), [], 'the story goes on without the shop')

    def test_a_meeting_can_be_written_as_the_check_advises(self):
        line = lambda text, **more: {'speaker': '罗晓', 'text': text, **more}
        jam = {'key': 'jam', 'title': '绞带', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '初二'}, 'lines': [line('怎么办？', options=[{'key': 'fix', 'text': '去修'}, {'key': 'pen', 'text': '卷回', 'lines': [line('走音了。')]}]), line('走吧。')]}
        shop = {'key': 'shop', 'title': '修机铺', 'when': '社交时', 'who': '罗晓', 'after_option': 'jam.fix', 'time': {'grade': '初二'}, 'lines': [line('修好了。')]}
        meet = {'key': 'meet', 'title': '汇合', 'when': '社交时', 'who': '罗晓', 'condition': [[3, 3, 'jam.pen', 'shop']], 'lines': [line('听听看。')]}
        said = lambda: {r['content']: int(k) for k, r in self.read('TalkCfg').items()}
        made = self.ask('create_events', events=[jam, shop, meet])['events']
        self.assertIn([3, 3, said()['走音了。'], said()['修好了。']], self.read('EvtCfg')[str(made[2]['id'])]['condition'])
        self.assertIn('没有单独的对话', self.refused('create_events', events=[{**jam, 'title': '甲'}, {**meet, 'title': '乙', 'condition': [[3, 3, 'jam.fix']]}]))
        # Chapter by chapter, by the names in the agreed outline, and by hand from the outline page.
        self.keep(events=[{k: v for k, v in e.items() if k != 'lines'} | {'plot': '……', **({'choices': [{'key': 'fix', 'text': '去修'}, {'key': 'pen', 'text': '卷回'}]} if e is jam else {})} for e in (jam, shop, meet)], confirmed=True)
        for e in (jam, shop, meet):
            last = self.ask('create_events', events=[{**e, 'lines': [{**e['lines'][0], 'text': e['lines'][0]['text'] + '又来。'}, *e['lines'][1:]]}])['events'][0]
        lines = sorted(int(k) for k, r in self.read('TalkCfg').items() if r['content'].startswith(('走音了。', '修好了。')))[-4:]
        condition = next(c for c in self.read('EvtCfg')[str(last['id'])]['condition'] if c[:2] == [3, 3])
        self.assertTrue(set(condition[2:]) <= set(lines) and set(condition[2:]).isdisjoint(self.read('EvtCfg')[str(made[2]['id'])]['condition'][-1][2:]))
        self.ask('save_outline', title='另一份', events=[{'key': 'a', 'title': '一', 'when': '社交时', 'who': '罗晓', 'plot': '……', 'choices': [{'key': 'x', 'text': '去'}, {'key': 'y', 'text': '不去'}]}, {'key': 'b', 'title': '二', 'when': '社交时', 'who': '罗晓', 'after_option': 'a.x', 'plot': '……'}, {'key': 'c', 'title': '三', 'when': '社交时', 'who': '罗晓', 'condition': [[3, 3, 'a.y', 'b']], 'plot': '……'}])
        made = [e['id'] for e in self.by_hand(2)['events']]
        self.assertEqual(self.read('EvtCfg')[str(made[2])]['condition'][0][3], self.read('EvtCfg')[str(made[1])]['talkId'][0], 'a line others wait for is there from the start')

    def test_lessons_do_not_go_on_in_the_holidays(self):
        chapter = lambda **more: {'key': 'a', 'title': '甲', 'when': '社交时', 'who': '罗晓', 'place': '教室', 'time': {'grade': ['初一', '高三']}, 'plot': '两人在走廊说话。', **more}
        told = lambda **more: [p['problem'] for p in studio_outline.check(self.handler.get_studio(), self.project.id, studio_outline.clean({**STORY, 'events': [chapter(**more)]}))]
        self.assertIn('[2, 8, -1]', *told())
        self.assertIn('[2, 8, -1]', *told(when='必选事件按钮', who=None))
        for more in ({'condition': [[2, 8, -1]]}, {'place': '天台'}, {'time': {'grade': ['四年级', '六年级']}}, {'time': {'grade': ['初二', '高一'], 'season': '春'}}, {'time': {'season': '寒假'}}, {'plot': '暑假里两人回学校。'}, {'when': '交谈时'}):
            self.assertEqual(told(**more), [], more)

    def test_a_check_writes_nothing_and_reserves_nothing(self):
        before = {n: v for n, v in self.files().items()}
        studio_outline.check(self.handler.get_studio(), self.project.id, studio_outline.clean(STORY))
        self.assertEqual(self.files(), before)

    def test_a_field_nobody_knows_is_named_instead_of_dropped(self):
        self.assertIn('location', self.refused('save_outline', title='甲', events=[{'title': '乙', 'location': '教室', 'plot': '……'}]))
        self.assertIn('events', self.refused('save_outline', title='甲'))

    def test_only_the_named_chapters_change(self):
        self.keep()
        self.ask('save_outline', outline='旧磁带', events=[{'key': 'rain', 'plot': '改成在天台避雨。'}, {'key': 'end', 'title': '毕业', 'when': '社交时', 'who': '罗晓', 'after': 'rain', 'time': {'grade': '高三'}, 'plot': '重听录音。'}], order=['jam', 'rain', 'shop', 'end'])
        now = self.outline()
        self.assertEqual([e['key'] for e in now['events']], ['jam', 'rain', 'shop', 'end'])
        self.assertEqual((now['events'][1]['plot'], now['events'][1]['who'], now['premise']), ('改成在天台避雨。', '罗晓', STORY['premise']))
        self.ask('save_outline', outline=1, remove=['shop'])
        self.assertEqual([e['key'] for e in self.outline()['events']], ['jam', 'rain', 'end'])

    def test_an_agreed_outline_waits_for_the_author(self):
        self.keep(confirmed=True)
        self.assertEqual(self.outline()['state'], '已确认')
        saved = self.ask('save_outline', outline=1, events=[{'key': 'rain', 'plot': '别的剧情。'}])
        self.assertTrue(saved['waiting'])
        self.assertEqual((self.outline()['events'][2]['plot'], self.outline()['next']['events'][2]['plot']), ('避雨时录下雨声。', '别的剧情。'))
        read = self.ask('get_outline')
        self.assertEqual((read['events'][2]['plot'], read['waiting']), ('避雨时录下雨声。', [{'key': 'rain', 'title': '走廊录音', 'what': '修改', 'fields': ['plot']}]))
        self.ask('save_outline', outline=1, confirmed=True)
        self.assertEqual((self.outline()['events'][2]['plot'], 'next' in self.outline(), self.outline()['state']), ('别的剧情。', False, '已确认'))

    def test_a_written_chapter_knows_its_event(self):
        self.keep(confirmed=True)
        made = self.ask('create_events', storyline='旧磁带', events=[writing('jam'), writing('shop')])
        self.assertEqual(made['outline'], [{'id': 1, 'title': '旧磁带', 'state': '已确认', 'chapters': 3, 'written': 2}])
        self.assertEqual([e.get('link') for e in self.outline()['events']], [made['events'][0]['id'], made['events'][1]['id'], None])
        self.assertEqual([e.get('written_as') for e in self.ask('get_outline')['events']], [made['events'][0]['id'], made['events'][1]['id'], None])
        self.assertEqual(self.ask('mod_overview')['outlines'][0]['written'], 2)
        self.ask('delete_event', event_id=made['events'][1]['id'])
        self.assertEqual([bool(e.get('written_as')) for e in self.ask('get_outline')['events']], [True, False, False])

    def test_numbers_in_an_outline_follow_their_events(self):
        self.keep(confirmed=True)
        event = self.ask('create_events', events=[writing('jam')])['events'][0]['id']
        option = next(int(k) for k, r in self.read('OptionCfg').items() if r['content'] == '去修')
        self.ask('save_outline', outline=1, confirmed=True, events=[{'key': 'shop', 'after_option': option, 'condition': [[3, 1, event], [7, 1, 101, 20]]}, {'key': 'rain', 'after': event}])
        self.store.record_ids.rename({'projectId': self.project.id, 'revision': self.store.revision(self.project), 'table': 'EvtCfg', 'oldId': event, 'newId': 1234567})
        jam, shop, rain = self.outline()['events']
        self.assertEqual((jam['link'], shop['condition'], shop['after_option'], rain['after']), (1234567, [[3, 1, 1234567], [7, 1, 101, 20]], 123456700 + option % 100, 1234567))

    def test_chapters_written_one_by_one_find_the_earlier_ones_by_their_key(self):
        self.keep(confirmed=True)
        jam = self.ask('create_events', events=[writing('jam')])['events'][0]['id']
        shop, rain = (self.ask('create_events', events=[writing(k)])['events'][0]['id'] for k in ('shop', 'rain'))
        option = next(int(k) for k, r in self.read('OptionCfg').items() if r['content'] == '去修')
        events = self.read('EvtCfg')
        self.assertIn([3, 2, option], events[str(shop)]['condition'])
        self.assertIn([3, 1, jam], events[str(rain)]['condition'])

    # “after” was copied wrongly, 好感 +5 was forgotten and another storyline's “jam” became a chapter: all of it without a word.
    def test_a_chapter_is_written_from_its_outline(self):
        self.keep(confirmed=True, events=[{**STORY['events'][0], 'gains': '去修：好感 +5'}, *STORY['events'][1:]])
        got = self.ask('create_events', storyline='旧磁带', events=[{'key': 'jam', 'lines': writing('jam')['lines']}, {'title': '修机铺', 'lines': writing('shop')['lines']}, {'key': 'rain', 'after': '修机铺', 'lines': writing('rain')['lines']}])
        jam, shop, rain = [self.read('EvtCfg')[str(e['id'])] for e in got['events']]
        self.assertEqual((jam['title'], jam['npc'], jam['condition'], shop['condition']), ('绞带', 101, [[1, 12, 101, 8, 12], [3, 1, 1001]], [[1, 12, 101, 8, 12], [3, 2, got['optionIds']['jam.fix']]]))
        self.assertEqual([('好感 +5' in p, '修机铺' in p) for p in got['problems'][:2]], [(True, False), (False, True)]); self.assertEqual([e['link'] for e in self.outline()['events']], [jam['id'], shop['id'], rain['id']])
        self.assertEqual([len(e.get('differs', [])) for e in self.ask('get_outline')['events']], [1, 0, 1])
        self.assertIn('走廊录音', self.ask('save_outline', outline=1, confirmed=True, events=[{'key': 'rain', 'time': {'grade': '高三'}}])['differs'][1])

    def test_a_share_of_what_the_grade_gives_is_found_in_the_lines(self):
        self.keep(confirmed=True, events=[{**STORY['events'][0], 'gains': '罗晓好感 +1 份'}])
        self.ask('create_events', storyline='旧磁带', events=[{'key': 'jam', 'lines': [{**writing('jam')['lines'][0], 'effect': [[20, 22, 101, 1]]}]}])
        told = lambda: [d for d in self.ask('get_outline')['events'][0].get('differs', []) if '收获' in d]
        self.assertEqual(told(), [])
        self.ask('save_outline', outline=1, confirmed=True, events=[{'key': 'jam', 'gains': '罗晓好感 +2 份'}])
        self.assertIn('好感 +2 份', told()[0])

    # Its time, 好感 and predecessor were all wrong, and the comparison gave up at the first name it could not find: the chapter before had never been written.
    def test_every_difference_is_named_whatever_is_written_already(self):
        self.keep(confirmed=True, events=[{**STORY['events'][0], 'after': None}, {**STORY['events'][1], 'choices': [{'key': 'a', 'text': '带回去'}, {'key': 'b', 'text': '留下'}]}, {'key': 'end', 'title': '毕业', 'when': '社交时', 'who': '罗晓', 'place': '天台', 'after': 'shop', 'time': {'grade': '高三'}, 'favor': 60, 'plot': '……'}])
        line = [{'speaker': '罗晓', 'text': '听听看。'}]; jam, end = [e['id'] for e in self.ask('create_events', storyline='旧磁带', events=[{'key': 'jam', 'lines': writing('jam')['lines']}, {'title': '毕业', 'when': '社交时', 'who': '罗晓', 'place': '教室', 'time': '高一', 'favor': 20, 'after': 'jam', 'lines': line}])['events']]
        differs = lambda: {e['key']: ' '.join(e.get('differs', [])) for e in self.ask('get_outline')['events']}
        self.assertEqual([w for w in ('地点', '时间', '前置', '修机铺（尚未写成事件）', '绞带', '好感达到 60', '好感达到 20') if w not in differs()['end']], []); self.assertEqual(self.read('EvtCfg')[str(end)]['condition'], [[1, 12, 0, 10], [3, 1, jam], [7, 1, 101, 20]], 'its own 好感 takes the place of the one in the outline')
        self.assertIn('事件为“散场”', next(n for n in self.ask('update_event', event=end, title='散场', time='高三', favor=60, place='天台')['notes'] if '大纲' in n), 'a change that leaves the outline is said at once')
        self.assertEqual(('标题' in differs()['end'], '时间' in differs()['end'], '好感' in differs()['end']), (True, False, False))
        shop, other = [self.ask('create_events', storyline='旧磁带', events=[{'title': t, 'when': '社交时', 'who': '罗晓', 'after': 'jam', 'lines': [{'speaker': '罗晓', 'text': '好了。', 'options': [{'text': '带回去'}, {'text': '再说'}]}]}])['events'][0]['id'] for t in ('修机铺', '插曲')]
        self.assertIn('选项“去修”引出', ' '.join(self.ask('update_event', event=shop, after_option='无')['notes'])); self.assertEqual([w for w in ('“留下”', '“再说”', '选项“去修”引出') if w not in differs()['shop']], []); self.assertIn(f'“插曲”（{other}）不在大纲中', self.ask('get_outline')['differs'][0])
        self.ask('organize_events', storylines=[{'name': '旧磁带', 'events': [end, shop, jam, other], 'only': True}]); self.assertIn('先后', self.ask('get_outline')['differs'][0])

    def test_an_outline_follows_what_has_been_written(self):
        self.keep(confirmed=True); made = {e['key']: e['id'] for e in self.ask('create_events', storyline='旧磁带', events=[writing('jam'), writing('rain')])['events']}
        self.ask('update_event', event=made['jam'], title='卡带', time='不限', favor=40, place='天台'); option = next(k for k, r in self.read('OptionCfg').items() if r['content'] == '去修'); self.ask('edit_line', talk_id=int(option), text='送去修')
        new = self.ask('create_events', storyline='旧磁带', events=[{'title': '补录', 'when': '社交时', 'who': '罗晓', 'after': made['rain'], 'time': '2009年秋', 'lines': [{'speaker': '罗晓', 'text': '再录一遍。'}]}])['events'][0]['id']
        self.ask('order_events', events=[made['rain'], made['jam']]); told = self.ask('get_outline'); self.assertIn('from_events', told['note']); self.assertIn('plot', told['note'])
        got = self.ask('save_outline', outline=1, from_events=True, confirmed=True); chapters = {e['key']: e for e in self.outline()['events']}; jam, more = chapters['jam'], next(e for e in chapters.values() if e.get('link') == new)
        self.assertEqual((jam['title'], 'time' in jam, jam['place'], jam['after'], jam['condition'], jam['plot']), ('卡带', False, '天台', [1001, 'rain'], [[7, 1, 101, 40]], STORY['events'][0]['plot'])); self.assertEqual((jam['choices'][0]['text'], jam['choices'][0]['to']), ('送去修', 'shop'))
        self.assertEqual((more['title'], more['after'], more['time'], list(chapters)[:2]), ('补录', 'rain', {'year': 2009, 'season': '秋'}, ['rain', 'jam'])); self.assertIn('shop', chapters, 'what is not written yet stays')
        beside = {c['key']: c for c in got['compare']}; self.assertIn('罗晓：磁带卷进去了。【送去修】', beside['jam']['script']); self.assertIn('plot', got['compareNote']); self.assertNotIn('differs', self.ask('get_outline'))
        self.assertIn('现有', self.refused('save_outline', outline=1, from_events=['nobody']))

    def test_a_chapter_for_an_event_that_exists_is_tied_to_it(self):
        made = lambda title, line: self.ask('create_events', storyline=line, events=[{'title': title, 'when': '社交时', 'who': '罗晓', 'time': '初二', 'lines': [{'text': title}]}])['events'][0]['id']
        a, b = made('甲', '线'), made('乙', '别的线'); chapter = lambda key, title, **more: {'key': key, 'title': title, 'when': '社交时', 'who': '罗晓', 'time': '初二', 'plot': '……', **more}
        got = self.ask('save_outline', title='线', events=[chapter('a', '甲'), chapter('b', '乙'), chapter('c', '丙')], confirmed=True)
        self.assertEqual(([e.get('link') for e in self.outline()['events']], str(a) in got['linked'][0], len(got['notes']), f'"link": {b}' in got['notes'][0]), ([a, None, None], True, 1, True)); self.assertEqual(self.outline()['events'][0]['time'], {'grade': '初二'})
        got = self.ask('save_outline', outline=1, events=[{'key': 'b', 'link': '乙'}]); self.assertEqual((self.outline()['events'][1]['link'], 'waiting' in got, 'next' in self.outline()), (b, False, False), 'which event a chapter has become is no change the author has to agree to')
        self.ask('save_outline', outline=1, events=[{'key': 'b', 'link': '无'}]); self.assertNotIn('link', self.outline()['events'][1]); self.assertIn('原版', self.refused('save_outline', outline=1, events=[{'key': 'b', 'link': 1001}]))

    # `to` was written down and never done: both endings came to everybody. Chapter by chapter comes out the same as all at once.
    def test_choices_lead_where_the_outline_says_whenever_they_are_written(self):
        chapter = lambda key, title, **more: {'key': key, 'title': title, 'when': '社交时', 'who': '罗晓', 'time': '高一', 'plot': '……', **more}
        story = [chapter('ask', '提问', choices=[{'text': '会', 'to': 'good'}, {'text': '不会', 'to': '错过'}, {'text': '跑开', 'to': 'chase'}]), chapter('good', '约定', then=['letter']), chapter('plain', '错过'), {'key': 'chase', 'title': '追出去', 'when': '由其他剧情引出', 'plot': '……'}, {'key': 'letter', 'title': '来信', 'when': '必选事件按钮', 'plot': '……'}]
        lines = lambda key: [{'speaker': '罗晓', 'text': '去吗：', 'options': [{'text': t, 'lines': [{'text': '好'}]} for t in ('会', '不会！', '跑开')]}] if key == 'ask' else [{'text': key}]
        for n, one_by_one in ((1, False), (2, True)):
            self.assertNotIn('problems', self.ask('save_outline', title=f'线{n}', events=story, confirmed=True)); wanted = [{'key': c['key'], 'storyline': f'线{n}', 'lines': lines(c['key'])} for c in story]
            for call in ([[e] for e in wanted] if one_by_one else [wanted]):
                self.ask('create_events', events=call)
            links, rows, picks = {e['key']: e['link'] for e in self.outline(n)['events']}, self.read('EvtCfg'), {r['content'].strip('！'): int(k) for k, r in self.read('OptionCfg').items() if int(k) // 100 == self.outline(n)['events'][0]['link']}
            waits = lambda key: [c for c in rows[str(links[key])]['condition'] if c[0] == 3]; self.assertEqual([waits(k) for k in ('good', 'plain', 'chase', 'letter')], [[[3, 2, picks['会']]], [[3, 2, picks['不会']]], [[3, 2, picks['跑开']]], [[3, 1, links['good']]]])
            self.assertEqual((self.read('OptionCfg')[str(picks['跑开'])]['effect'], rows[str(links['letter'])]['type'], self.side('event-folders.json')[str(n)]['events']), ([[50, 100, links['chase']]], 101, list(links.values())))
            self.assertEqual([e.get('differs') for e in self.ask('get_outline', outline=n)['events']], [None] * 5)
        self.ask('save_outline', title='线3', events=story, confirmed=True); self.by_hand(3, 'ask', 'good'); self.by_hand(3, 'chase')  # and the same by hand from the page
        links, rows = {e['key']: e['link'] for e in self.outline(3)['events'] if e.get('link')}, self.read('EvtCfg'); run = next((int(k), r) for k, r in self.read('OptionCfg').items() if r['content'] == '跑开' and int(k) // 100 == links['ask'])
        self.assertEqual((run[1]['effect'], rows[str(links['chase'])]['condition'], rows[str(links['good'])]['condition'][-1][:2], set(links)), ([[50, 100, links['chase']]], [[3, 2, run[0]]], [3, 2], {'ask', 'good', 'chase', 'letter'}))

    def test_an_outline_is_read_and_checked_in_plain_words(self):
        saved = self.ask('save_outline', title='线', events=[{'title': '甲', 'when': '社交时', 'who': '罗晓', 'time': '初二', 'storyline': '线', 'plot': '……', 'choices': ['去', '不去']}, {'title': '乙', 'when': '社交时', 'who': '罗晓', 'time': {'from': '2009年秋', 'to': '高一春'}, 'favor': 30, 'after_option': '甲.去', 'exclude': '丙', 'plot': '……'}, {'title': '丙', 'when': '社交时', 'who': '罗晓', 'time': '初三', 'after_option': '甲.不去', 'plot': '……'}])
        self.assertEqual((saved.get('problems'), saved['keys']), (None, {'甲': 'c1', '乙': 'c2', '丙': 'c3'})); read = self.ask('get_outline')
        self.assertEqual((read['events'][1]['condition_says'], '初三' in read['events'][1]['time_says'], read['events'][2]['not_after']), (['「罗晓」的好感达到 30'], True, ['c2'])); self.assertNotIn('problems', self.ask('save_outline', outline=1, events=read['events']), 'what was read may be sent back')

    def test_an_event_of_another_storyline_is_no_chapter(self):
        self.keep(); self.ask('create_events', storyline='别的线', events=[{'key': 'jam', 'title': '堵车', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一'}]}]); self.assertNotIn('link', self.outline()['events'][0])
        self.assertIn('尚未写成事件', self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': '罗晓', 'after': 'rain', 'lines': [{'text': '一'}]}]))

    def test_unusual_settings_become_conditions_the_page_can_show(self):
        self.keep(events=[{'key': 'a', 'title': '甲', 'when': '社交时', 'who': '罗晓', 'favor': 50, 'gender': '女', 'time': {'grade': '初二', 'holiday': False}, 'plot': '……'}, {'key': 'b', 'title': '乙', 'when': '社交时', 'who': '罗晓', 'time': {'from': '2010年秋', 'to': '2010年冬'}, 'plot': '……'}])
        a, b = self.outline()['events']; self.assertEqual((a['time'], sorted(a['condition']), 'favor' in a, b['time']), ({'grade': '初二'}, [[1, 99, 2], [2, 8, -1], [7, 1, 101, 50]], False, {'from': 45, 'to': 46}))

    # The page asks for a plan; nothing is written until its window saves. The window lays the rows into the story and ties the events to the chapters.
    def plan(self, outline, *keys, **more):
        return studio_outline.api(self.store, 'events', {'projectId': self.project.id, 'outline': outline, 'keys': list(keys) or None, **more}, contextlib.nullcontext(), api.ApiError)

    def by_hand(self, outline, *keys, **more):
        got = self.plan(outline, *keys, **more)
        row, links = {**self.outline(outline), 'id': outline}, {e['key']: e['id'] for e in got.get('events', ())}
        tied = {**row, 'events': [{**e, **({'link': links[e['key']]} if e['key'] in links else {})} for e in row['events']]}
        result = save_all.run(self.store, {'projectId': self.project.id, 'story': {'revision': self.store.load(self.project.id)['revision'], **got['story']}, 'tables': {'StoryOutlineCfg': {'set': {str(outline): tied}, 'remove': [], 'base': {str(outline): row}}}}, api)
        self.assertEqual(result['failed'], [])
        return got

    def test_events_to_be_written_by_hand_are_set_up_from_their_chapters(self):
        self.keep(confirmed=True)
        before = self.files()
        self.plan(1, 'shop')
        self.assertEqual(self.files(), before, 'the window makes it one step of its own')
        first = self.by_hand(1, 'shop')  # it waits for a choice of the chapter before: that one comes along
        self.assertEqual([e['key'] for e in first['events']], ['jam', 'shop'])
        jam, shop = [e['id'] for e in first['events']]
        rain, = [e['id'] for e in self.by_hand(1, 'rain')['events']]
        events, lines = self.read('EvtCfg'), self.read('TalkCfg')
        self.assertEqual([len(events[str(i)]['talkId']) for i in (jam, shop, rain)], [1, 0, 0], 'only choices need a line to stand on')
        self.assertEqual((lines[str(events[str(jam)]['talkId'][0])]['content'], len(lines[str(events[str(jam)]['talkId'][0])]['option'])), ('', 2))
        self.assertEqual([events[str(i)]['title'] for i in (jam, shop, rain)], ['绞带', '修机铺', '走廊录音'])
        self.assertIn([3, 1, jam], events[str(rain)]['condition'])
        self.assertEqual(sorted(r['content'] for r in self.read('OptionCfg').values() if r['content'] != '确定'), ['去修', '用铅笔卷回'])
        self.assertEqual([e['link'] for e in self.outline()['events']], [jam, shop, rain])
        with self.assertRaises(api.ApiError):
            self.plan(1)

    def test_what_the_window_has_not_saved_counts(self):
        self.keep(confirmed=True)
        jam = self.plan(1, 'jam')
        base = {**self.outline(), 'id': 1}
        event = jam['events'][0]['id']
        window = {**base, 'events': [{**base['events'][0], 'link': event}, *base['events'][1:]]}
        save_all.keep_draft(self.store, {'projectId': self.project.id, 'window': 'test-window', 'data': {'version': 2, 'tables': {'StoryOutlineCfg': {'set': {'1': window}, 'remove': [], 'base': {'1': base}}}, 'story': jam['story'], 'loose': {}}}, api)
        try:
            self.assertEqual([e['key'] for e in self.plan(1, 'shop')['events']], ['shop'], 'the chapter before is there already, only not on the disk')
            option = next(int(k) for k, r in jam['story']['rows']['options']['set'].items() if r['content'] == '去修')
            self.assertIn([3, 2, option], next(iter(self.plan(1, 'shop')['story']['rows']['events']['set'].values()))['condition'])
        finally:
            save_all.keep_draft(self.store, {'projectId': self.project.id, 'window': 'test-window', 'data': None}, api)

    def test_every_outline_counts_its_chapters_from_one(self):
        chapter = lambda key, title, **more: {'key': key, 'title': title, 'when': '社交时', 'who': '罗晓', 'time': {'grade': '初二'}, 'plot': '……', **more}
        for n, title in ((1, '甲线'), (2, '乙线')):
            self.ask('save_outline', title=title, events=[chapter('c1', title + '一', choices=[{'key': 'o1', 'text': title + '好'}]), chapter('c2', title + '二', after='c1'), chapter('c3', title + '三', after_option='c1.o1')], confirmed=True)
            self.by_hand(n, 'c1')
        links = {n: self.outline(n)['events'][0]['link'] for n in (1, 2)}
        for n in (1, 2):
            self.by_hand(n, 'c2'); self.by_hand(n, 'c3')
            events, (_, two, three) = self.read('EvtCfg'), [e['link'] for e in self.outline(n)['events']]
            self.assertIn([3, 1, links[n]], events[str(two)]['condition'])
            self.assertEqual({c[2] // 100 for c in events[str(three)]['condition'] if c[:2] == [3, 2]}, {links[n]})

    def test_a_written_chapter_and_its_event_are_brought_together(self):
        self.keep(confirmed=True)
        self.by_hand(1, 'rain')
        row = self.outline()
        rain = row['events'][2]['link']
        check = lambda changed: studio_outline.api(self.store, 'check', {'projectId': self.project.id, 'outline': {**row, 'id': 1, 'events': [*row['events'][:2], {**row['events'][2], **changed}]}}, contextlib.nullcontext(), api.ApiError)['apart']
        self.assertEqual(check({}), {})
        self.ask('update_event', event=rain, add_condition=[[7, 1, 101, 30]])
        self.assertEqual(check({}), {}, 'what only the event has is no contradiction')
        found, = check({'time': {'grade': '高三'}})['rain']
        self.assertEqual((found['field'], '大纲为' in found['text'], len(found['span'])), ('time', True, 2))
        self.ask('save_outline', outline=1, confirmed=True, events=[{'key': 'rain', 'time': {'grade': '高三'}}])
        self.by_hand(1, adjust='rain')
        condition = self.read('EvtCfg')[str(rain)]['condition']
        self.assertIn([1, 12, 0, 12], condition)
        self.assertIn([7, 1, 101, 30], condition)
        self.assertEqual(len([c for c in condition if c[:2] == [1, 12]]), 1)

    def test_a_chapter_with_nothing_but_a_name_can_be_written_by_hand(self):
        save_all.run(self.store, {'projectId': self.project.id, 'tables': {'StoryOutlineCfg': {'set': {'1': {'id': 1, 'title': '随手记', 'events': [{'key': 'c1', 'title': '天台'}, {'key': 'c2', 'title': '', 'after': 'c1'}]}}, 'remove': [], 'base': {}}}}, api)
        a, b = [e['id'] for e in self.by_hand(1, 'c2')['events']]
        events = self.read('EvtCfg')
        self.assertEqual([(events[str(i)]['title'], events[str(i)]['type'], events[str(i)]['condition']) for i in (a, b)], [('天台', 0, []), ('第 2 章', 0, [[3, 1, a]])])

    # What the author ticks off beside the writing page: kept with the chapter, in step with the lines, and nothing an assistant could trip over.
    def marked(self):
        self.keep(confirmed=True)
        event = self.ask('create_events', storyline='旧磁带', events=[{'key': 'jam', 'lines': [{'speaker': '罗晓', 'text': t} for t in ('一', '二', '三')]}])['events'][0]
        base = {**self.outline(), 'id': 1}
        window = json.loads(json.dumps(base))
        window['events'][0].update(plot='复读机绞带。\n两人商量怎么办。', marks=[{'key': 'm1', 'text': '两人商量怎么办。', 'at': 1, 'line': event['lineIds'][2], 'say': '三'}, {'key': 'm2', 'text': '复读机绞带。', 'at': 0, 'line': event['lineIds'][0]}, {'key': 'm3', 'text': '  '}, 7])
        save_all.run(self.store, {'projectId': self.project.id, 'tables': {'StoryOutlineCfg': {'set': {'1': window}, 'remove': [], 'base': {'1': base}}}}, api)
        return event

    def test_the_marks_of_the_author_stay_out_of_the_assistants_way(self):
        event = self.marked()
        marks = self.outline()['events'][0]['marks']
        self.assertEqual([m['key'] for m in marks], ['m1', 'm2'])
        self.assertNotIn('marks', json.dumps(self.ask('get_outline'), ensure_ascii=False))
        self.assertEqual(studio_outline.changes(self.outline(), {**self.outline(), 'events': [{k: v for k, v in e.items() if k != 'marks'} for e in self.outline()['events']]}), [])
        self.ask('save_outline', outline=1, events=[{'key': 'jam', 'plot': '复读机又绞带了。\n两人商量怎么办。'}])  # a version that waits for the author
        now = self.outline()
        after = studio_outline.patched({**now, 'events': [{**now['events'][0], 'marks': marks[:1]}, *now['events'][1:]]}, {**now['next'], 'whole': True})
        self.assertEqual((after['events'][0]['plot'][:4], after['events'][0]['marks'], after['events'][0]['link']), ('复读机又', marks[:1], event['id']))  # what was ticked off meanwhile counts

    def test_marks_follow_their_lines(self):
        event = self.marked()
        old = [int(i) for i in event['lineIds']]
        self.store.record_ids.rename({'projectId': self.project.id, 'revision': self.store.revision(self.project), 'table': 'EvtCfg', 'oldId': event['id'], 'newId': 1234567})
        self.assertEqual([m['line'] for m in self.outline()['events'][0]['marks']], [1234567000 + old[2] % 1000, 1234567000 + old[0] % 1000])
        project = self.store.project(self.project.id)  # the first line is taken out: the numbers of the others move up
        changed = json.loads(self.store.record_ids.editor_changes(project, {'TalkCfg': {'1234567002': 1234567001, '1234567003': 1234567002}}, ('outlines.json',))['StudentAgeStudio/outlines.json'])
        self.assertEqual([m.get('line') for m in changed['1']['events'][0]['marks']], [1234567002, None])

    def test_two_people_may_edit_different_chapters_at_once(self):
        self.keep()
        base = {**self.outline(), 'id': 1}
        window = json.loads(json.dumps(base))
        window['events'][0]['plot'] = '作者改过的第一章。'
        window['events'] = [window['events'][0], window['events'][2], window['events'][1]]
        self.ask('save_outline', outline=1, events=[{'key': 'shop', 'gains': '心情 +1 份'}, {'key': 'end', 'title': '毕业', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '高三'}, 'plot': '……'}])
        save_all.run(self.store, {'projectId': self.project.id, 'tables': {'StoryOutlineCfg': {'set': {'1': window}, 'remove': [], 'base': {'1': base}}}}, api)
        now = {e['key']: e for e in self.outline()['events']}
        self.assertEqual((list(now), now['jam']['plot'], now['shop']['gains']), (['jam', 'rain', 'end', 'shop'], '作者改过的第一章。', '心情 +1 份'))

    def test_whatever_is_in_the_file_can_be_opened(self):
        path = self.project.path / 'StudentAgeStudio/outlines.json'
        path.parent.mkdir(exist_ok=True)
        for text in ('{"1": {"events": [1, null, {"title": 5}], "people": "x", "rules": {"a": 1}}}', '[]', '{"1": 5}', '{'):
            path.write_text(text, encoding='utf-8')
            self.ask('get_outline')

    def test_outlines_stay_on_this_computer(self):
        import workshop_publish
        self.assertIn('outlines.json', workshop_publish.STAGING_SKIP_FILES)


class Words(Tools):
    """What programs write in another form than the fields ask for. It is read, or named together with everything else that is wrong; nothing is dropped in silence."""

    def chapter(self, **more):
        return {'key': 'a', 'title': '绞带', 'when': '社交时', 'who': '罗晓', 'time': '初二', 'plot': '复读机绞带，两人商量怎么办。', **more}

    def kept(self, *chapters, **more):
        """(the answer, the chapters as they are stored)"""
        saved = self.ask('save_outline', title=f'线{len(self.side("outlines.json") or ()) + 1}', events=list(chapters), **more)
        return saved, self.side('outlines.json')[str(saved['id'])]['events']

    def test_choices_written_as_a_sentence_are_choices(self):
        fix, pen = {'text': '去修', 'leads': '约好周末'}, {'text': '用铅笔卷回', 'leads': '走音'}
        for given in ('选项一：去修，约好周末。选项二：用铅笔卷回，走音。', 'A. 去修，约好周末\nB. 用铅笔卷回，走音', '去修：约好周末；用铅笔卷回：走音', ['去修，约好周末', '用铅笔卷回（走音）'], {'去修': '约好周末', '用铅笔卷回': '走音'}, [{'option': '去修', 'result': '约好周末'}, {'label': '用铅笔卷回', 'leads': '走音'}]):
            self.assertEqual(self.kept(self.chapter(choices=given))[1][0]['choices'], [fix, pen], given)
        keyed = self.kept(self.chapter(choices='选项一（修）：去修，约好周末。选项二（卷）：用铅笔卷回，走音。'), self.chapter(key='b', title='修机铺', after_option='修'))
        self.assertEqual((keyed[1][1]['after_option'], keyed[0].get('problems')), ('a.修', None), 'later chapters can hang on them')
        for nothing in ('无', '无，直接推进', []):
            self.assertNotIn('choices', self.kept(self.chapter(choices=nothing))[1][0])
        said = '两种都可以，由玩家决定要不要告诉她'
        saved, (chapter,) = self.kept(self.chapter(choices=said))
        self.assertEqual(([p['key'] for p in saved['problems']], said in saved['problems'][0]['problem'], said in chapter['plot']), (['a'], True, True), 'what nobody can read is not lost either')

    def test_a_plot_that_names_choices_gives_the_chapter_its_choices(self):
        texts = lambda plot, **more: [c['text'] for c in self.kept(self.chapter(plot=plot, **more))[1][0].get('choices', ())]
        for plot in ('带子绞住了。选项：去修或用铅笔卷回。师傅摇头。', '带子绞住了。你可以去修，也可以用铅笔卷回。', '带子绞住了，要选择“去修”还是“用铅笔卷回”。', '带子绞住了。选项一：去修，约好周末。选项二：用铅笔卷回。上课铃响了。'):
            self.assertEqual(texts(plot), ['去修', '用铅笔卷回'], plot)
        for plot in ('她可以骑车，也可以走路。', '两人决定去看海还是去爬山，最后抓阄。', '①你在修带子；②她来了；③铃响了。'):
            self.assertEqual(texts(plot), [], plot)
        self.assertEqual(texts('你可以去修，也可以用铅笔卷回。', choices='无'), [], 'an answer is an answer')
        self.assertIn('用铅笔卷回', self.kept(self.chapter(plot='选项：去修或用铅笔卷回。'))[0]['notes'][0])

    def test_everything_else_that_came_as_a_sentence_is_read(self):
        _, (first, second, third) = self.kept(self.chapter(after='无', then='无', who='罗晓（女主）', favor='好感 20 以上', gains=['好感 +5', '信任 +1 份']), self.chapter(key='b', title='修机铺', after='第一章'), self.chapter(key='c', title='走廊录音', after='绞带、修机铺', not_after='无'),
                                              people='罗晓：从怕到接受；梁超：旁人', rules='一、不写手机\n二、只预设认识罗晓', tone=['平实', '日常'])
        row = self.side('outlines.json')['1']
        self.assertEqual((row['people'], row['rules'], row['tone']), ([{'who': '罗晓', 'part': '从怕到接受'}, {'who': '梁超', 'part': '旁人'}], ['不写手机', '只预设认识罗晓'], '平实、日常'))
        self.assertEqual((first['who'], first['condition'], first['gains'], 'after' in first, second['after'], third['after']), ('罗晓', [[7, 1, 101, 20]], '好感 +5\n信任 +1 份', False, 'a', ['a', 'b']))
        self.assertIn('“雨”', self.refused('save_outline', outline=1, remove=['雨']), 'a chapter that is not there')
        self.ask('save_outline', outline=1, remove='走廊录音')
        self.assertEqual(len(self.side('outlines.json')['1']['events']), 2)

    def test_a_year_and_a_grade_that_contradict_each_other_are_named_with_both_meanings(self):
        for time in ('2012年春（高三）', '高三 2012年春', {'grade': '高三', 'year': 2012, 'season': '春'}, {'from': '2012年春（高三）', 'to': '2013年夏'}):
            for work in (lambda: self.refused('create_events', events=[{'title': '乙', 'when': '社交时', 'who': '罗晓', 'time': time, 'lines': [{'text': '一'}]}]), lambda: self.kept(self.chapter(time=time, chance='高'))[0]['problems']):
                told = str(work())
                self.assertIn('2012年春是高二，高三的春天是2013年春', told, time)
        self.assertIn('chance', told, 'the other fault of the same chapter comes with it')
        same = {'2012年春（高二）': [54], '2012年（高三）': [57, 58], '高三（2012年秋）': [57], '初二（2008年）': list(range(33, 39)), '2007年秋（升初一）': [27], '2005年1月（四年级）': [20], '高二寒假后（2012年春）': [54], '毕业那天': []}
        self.assertEqual({t: studio_logic.rounds_of(t) for t in same}, same)

    # A number of something else, and everything new: the old outline was gone, with its premise and its people.
    def test_a_whole_new_thing_is_not_written_over_an_old_one(self):
        self.ask('save_outline', confirmed=True, **STORY)
        other = [{'key': k, 'title': t, 'when': '社交时', 'who': '梁超', 'plot': p} for k, t, p in (('jam', '断弦', '吉他断了一根弦，他急得满头汗。'), ('c2', '登台', '晚会上他忘了词，全场安静。'))]
        told = self.refused('save_outline', outline=1, title='吉他社', premise='他想上台。', events=other)
        self.assertTrue('旧磁带' in told and 'outline' in told, told)
        self.ask('save_outline', outline=1, title='旧磁带与雨', events=[{'key': 'rain', 'plot': '改成在天台避雨。'}])  # another title for the same story
        self.ask('save_outline', title='吉他社', events=other)
        root, post = self.ask('save_messages', sender='罗晓', messages=['在吗', '想问你件事'])['root'], self.ask('save_post', by='罗晓', text='今天的晚霞')['post']
        person, item = self.ask('save_person', name='小满', gender='女', introduction='转学生')['person'], {'name': '透明雨伞', 'desc': '下雨用。', 'price': 9, 'type': 2}
        for tool, given, there in (('save_messages', {'root': root, 'sender': '梁超', 'messages': ['打球去']}, '在吗'), ('save_post', {'post': post, 'by': '梁超', 'text': '谁来打球'}, '晚霞'),
                                   ('save_person', {'person': person, 'name': '阿福', 'gender': '男', 'introduction': '门卫', 'birthday': [1960, 1, 1]}, '小满'), ('save_records', {'set': {'ItemCfg': {'5133': item}}}, '草莓')):
            self.assertIn(there, self.refused(tool, **given), tool)
        for tool, given in (('save_messages', {'root': root, 'sender': '梁超'}), ('save_messages', {'root': root, 'messages': ['重写']}), ('save_person', {'person': person, 'name': '阿福'}), ('save_records', {'set': {'ItemCfg': {'5133': {**item, 'name': '大草莓'}}}})):
            self.ask(tool, **given)


PLOT = '罗晓和主角在天台整理一箱旧磁带，箱底的一盘写着主角的名字，主角以为是谁的恶作剧，听到一半才知道是她小学时录的，两个人谁都没有先开口说话。'


def line(*chapters):
    """Chapters of one person in the short form (key, when, time, 好感, more)."""
    return [{'key': key, 'title': f'第{key}章', 'when': when, 'who': '罗晓', 'plot': PLOT, **({'time': time} if time else {}), **({'favor': favor} if favor else {}), **more} for key, when, time, favor, more in chapters]


BUTTON, MEET, FORK = '必选事件按钮', '社交时', {'choices': [{'key': 'go', 'text': '跟过去'}, {'key': 'stay', 'text': '留下来帮忙'}]}
WRITTEN_BY_MODELS = {  # storylines as models have written them, and what is left of the advice when it has been followed: (trigger, 好感) of each chapter
    'every chapter behind a button, each on a day of its own': (line(('a', BUTTON, '2003年秋', 0, {'place': '教室'}), ('b', BUTTON, '2007年秋', 30, {'after': 'a', 'place': '教室'}), ('c', BUTTON, '2009年冬', 90, {'after': 'b'}), ('d', BUTTON, '2012年冬', 150, {'after': 'c', **FORK}),
                                                                     ('e', BUTTON, '2013年夏', 0, {'after_option': 'd.go'}), ('f', BUTTON, '2013年夏', 0, {'after_option': 'd.stay'})),
                                                                [(2, 20), (2, 30), (2, 90), (101, 150), (101, 0), (101, 0)]),
    'buttons that name nobody': (line(('a', BUTTON, {'from': '2007年秋', 'to': '2008年春'}, 0, {'who': None}), ('b', MEET, {'from': '2008年春', 'to': '2011年夏'}, 15, {'after': 'a', **FORK}), ('c', MEET, {'from': '2009年冬', 'to': '2011年秋'}, 35, {'after': 'b'}),
                                      ('d', BUTTON, {'from': '2009年冬', 'to': '2012年春'}, 0, {'who': None, 'after': 'c'}), ('e', BUTTON, None, 0, {'who': None, 'after': 'd', 'condition': [[2, 11, 2012, 6]], 'plot': '六月三十号，罗晓来辞行。' + PLOT, **FORK})),
                                 [(2, 5), (2, 15), (2, 35), (2, 90), (101, 0)]),
    'two rounds, and more 好感 than anybody has by then': (line(('a', MEET, {'grade': ['四年级', '六年级']}, 0, FORK), ('b', MEET, {'grade': ['初一', '初三']}, 100, {'after': 'a'}), ('c', MEET, {'grade': ['初一', '初三']}, 130, {'after': 'b'}), ('d', MEET, {'grade': ['高一', '高三']}, 180, {'after': 'c', **FORK}),
                                                                ('e', BUTTON, {'from': '2012年秋', 'to': '2012年冬'}, 200, {'after': 'd', **FORK})),
                                                            [(2, 0), (2, 100), (2, 130), (2, 150), (101, 160)]),
    'two endings that stand side by side': (line(('a', BUTTON, '初二', 0, {}), ('b', BUTTON, '高一', 0, {'after': 'a', **FORK}), ('c', BUTTON, '高三', 0, {'after_option': 'b.go'}), ('d', BUTTON, '高三', 0, {'after_option': 'b.stay'})),
                                            [(2, 80), (2, 110), (2, 140), (2, 140)]),
}


class Advice(Tools):
    """How the original would make an outline, said before anybody agrees to it. The old advice went in circles: 好感 140, which is less than the
    chapter before asks for; 190, which is more than anybody has by then."""

    def follow(self, text):
        """Every call in a piece of advice, exactly as it stands there."""
        for call in re.finditer(r'(save_outline|update_event) (?=\{)', text):
            given = json.JSONDecoder().raw_decode(text, call.end())[0]
            self.ask(call[1], **{k: v for k, v in given.items() if k != 'mod'})

    def settings(self, idents):
        rows = [self.read('EvtCfg')[str(i)] for i in idents]
        return [(r['type'], next((c[3] for c in r['condition'] if c[:2] == [7, 1]), 0)) for r in rows]

    def left(self, title):
        """What the review still says about when the events of a storyline come."""
        return [p for p in self.ask('review_event', storyline=title).get('problems', ()) if '触发设置' in p['where'] or '剧情线' in p['where'] or '两章同时满足' in p['problem']]

    def written(self, title, chapters):
        said = lambda e: [{'text': e['plot'][:12]}, {'speaker': '罗晓', 'text': '你来了。', **({'options': [{**c, 'lines': [{'text': '好。'}]} for c in e['choices']]} if e.get('choices') else {})}, {'speaker': '罗晓', 'text': '走吧。'}]
        return [e['id'] for e in self.ask('create_events', storyline=title, events=[{**{k: v for k, v in e.items() if k not in ('plot', 'choices') and v}, 'lines': said(e)} for e in chapters])['events']]

    def test_advice_on_an_outline_is_enough_when_it_is_followed_once(self):
        for n, (what, (chapters, wanted)) in enumerate(WRITTEN_BY_MODELS.items(), 1):
            with self.subTest(what):
                saved = self.ask('save_outline', title=f'线{n}', events=chapters)
                self.assertNotIn('problems', saved)
                self.follow(saved['fix'])
                row = self.side('outlines.json')[str(n)]
                self.assertEqual([f for f in studio_outline.habits(self.handler.get_studio(), self.project.id, row) if f[2]], [])
                self.assertEqual(studio_outline.check(self.handler.get_studio(), self.project.id, row), [])
                # Written as it is agreed on, there is nothing else to be said about the events either.
                self.ask('save_outline', outline=n, confirmed=True)
                events = self.written(f'线{n}', [{k: e[k] for k in ('key', 'title', 'plot', 'choices') if e.get(k)} for e in row['events']])
                self.assertEqual(self.settings(events), wanted)
                self.assertEqual(self.left(f'线{n}'), [])

    def test_the_same_advice_for_events_is_enough_as_well(self):
        for n, (what, (chapters, wanted)) in enumerate(WRITTEN_BY_MODELS.items(), 1):
            with self.subTest(what):
                events = self.written(f'线{n}', chapters)
                for p in self.left(f'线{n}'):
                    self.follow(p['fix'])
                self.assertEqual((self.left(f'线{n}'), self.settings(events)), ([], wanted))

    def test_an_event_alone_and_its_storyline_are_told_the_same_number(self):
        first = self.written('线', line(('a', BUTTON, '三年级', 0, {}), ('b', BUTTON, '初二', 0, {'after': 'a'}), ('c', BUTTON, '高一', 0, {'after': 'b'})))[0]
        calls = [p['fix'] for given in ({'event': first}, {'storyline': '线'}) for p in self.ask('review_event', **given)['problems'] if '"favor"' in p['fix']]
        self.assertEqual([json.JSONDecoder().raw_decode(call, call.index('{'))[0].get('favor') for call in calls], [20, 20], 'what a child of nine has with a classmate')

    def test_no_storyline_needs_a_second_round(self):
        """The numbers alone, for three hundred made-up storylines."""
        rng = random.Random(7)
        for _ in range(300):
            rows, first = [], 3
            for n in range(rng.randint(2, 8)):
                first = min(61, first + rng.randint(0, 14))
                last = min(61, first + rng.choice((0, 1, 5, 60)))
                rows.append((n, {'id': n, 'condition': [[2, 100, first], [2, -100, last + 1], *([[7, 1, 3, rng.randrange(5, 260, 5)]] if rng.random() < .7 else [])]}))
            ask = [n for n, r in rows if not studio_plot.liked(r, 3)]
            got = {**{n: studio_plot.liked(r, 3) for n, r in rows}, **studio_plot.climb(rows, 3, ask)}
            asked = [(n, got[n], craft.reachable(3, craft.rounds(r))) for n, r in rows if got[n]]
            self.assertEqual([(a, b) for a, b in zip(asked, asked[1:]) if a[1] > b[1]], [], rows)
            self.assertEqual([x for x in asked if x[2] is not None and x[1] > x[2]], [], rows)
            now = [(n, {**r, 'condition': [*r['condition'][:2], *([[7, 1, 3, got[n]]] if got[n] else [])]}) for n, r in rows]
            self.assertEqual(studio_plot.climb(now, 3), {}, rows)

    def test_as_few_numbers_of_the_author_change_as_possible(self):
        rows = lambda *asked: [(n, {'id': n, 'condition': [[1, 12, 1, 7], [7, 1, 3, v]]}) for n, v in enumerate(asked)]
        self.assertEqual([studio_plot.climb(rows(*asked), 3) for asked in ((30, 160, 60, 90), (60, 40), (10, 20, 20, 35))], [{1: 50}, {1: 70}, {}])

    def test_a_chain_of_events_may_be_longer_than_the_stack(self):
        rows = {str(n): {'id': n, 'type': 2, 'npc': 3, 'condition': [[3, 1, n - 1]] if n > 1 else [[7, 1, 3, 60]]} for n in range(1, 1301)}
        rows['1300']['condition'].append([7, 1, 3, 40])
        doc = {'events': rows, 'talks': {}, 'options': {}}
        self.assertEqual((studio_plot.risen(doc, [1300], 3), studio_plot.rivals(doc)(1, 1300)), ({1300: 70}, False))

    def test_advice_is_said_once_and_is_no_condition(self):
        author, told = self.handler.get_studio(), set()
        chapters = line(('a', BUTTON, '初二', 0, {}), ('b', BUTTON, '高一', 0, {'after': 'a'}), ('c', BUTTON, '高三', 0, {'after': 'b'}))
        first = studio_outline.save(author, self.project.id, {'title': '线', 'events': chapters}, told=told)
        again = studio_outline.save(author, self.project.id, {'events': chapters}, 1, True, told=told)
        self.assertEqual((bool(first['advice']), 'advice' in again, 'fix' in again, again['state']), (True, False, False, '已确认'))
        self.assertIn('create_events', again['next'])
        self.assertIn('advice', studio_outline.save(author, self.project.id, {'title': '另一条线', 'events': chapters}, told=told))
        before = self.files()
        studio_outline.advice(author, self.project.id, {'title': '线', 'events': chapters})
        self.assertEqual(self.files(), before)

    def test_what_makes_a_chapter_is_asked_for_before_it_is_written(self):
        say = {'choices': [{'text': '说实话'}, {'text': '不接话'}]}
        chapters = [{**e, 'plot': plot} for e, plot in zip(line(('a', MEET, '初二', 20, say), ('b', MEET, '初三', 90, say), ('c', MEET, '高一', 110, {}), ('d', MEET, '高二', 120, {}), ('e', MEET, '高三', 140, {})), (PLOT, '两人吵了一架。', '和好。', PLOT, PLOT))]
        found = lambda: self.ask('save_outline', title=str(len(self.side('outlines.json'))), events=chapters).get('advice', [])
        told = found()
        self.assertEqual([[w for w in ('章有选项', '选说哪句话', '不到 40 字') if w in t] for t in told], [['章有选项'], ['选说哪句话'], ['不到 40 字']])
        self.assertIn('“第a章”、“第b章”', told[1]); self.assertIn('leads', told[1])
        self.assertIn('“第b章”、“第c章”', told[2]); self.assertIn('先想错什么', told[2])
        chapters[0]['choices'] = [{'text': '把磁带收起来'}, {'text': '接着听，说这是她的字，还给她'}]
        chapters[2].update(plot=PLOT, **FORK); chapters[1]['plot'] = PLOT
        self.assertEqual([t[:6] for t in found()], ['选项文字过长'])
        chapters[0]['choices'][1]['text'] = '接着听完'
        self.assertEqual(found(), [])

    def test_a_chapter_without_a_time_gets_the_one_its_plot_names(self):
        chapters = [{k: v for k, v in e.items()} | {'plot': plot + PLOT} for e, plot in zip(line(('a', MEET, None, 0, FORK), ('b', MEET, None, 0, {'after': 'a', **FORK}), ('c', MEET, None, 0, {'after': 'b'})), ('小学自习课，', '初中开学不久，', '从小学到现在，'))]
        saved = self.ask('save_outline', title='线', events=chapters)
        self.follow(saved['fix'])
        self.assertEqual([(e.get('time'), e['condition']) for e in self.side('outlines.json')['1']['events']], [({'grade': ['一年级', '六年级']}, [[7, 1, 101, 10]]), ({'grade': ['初一', '初三']}, [[7, 1, 101, 60]]), (None, [[7, 1, 101, 70]])])

    def test_a_few_fields_for_a_chapter_leave_the_rest_alone(self):
        self.ask('save_outline', title='线', events=line(('a', MEET, {'from': '2009年秋', 'to': '2010年夏', 'holiday': False}, 40, {'condition': [[4, 1, 1, 30]], 'gender': '女'})))
        change = lambda **more: (self.ask('save_outline', outline=1, events=[{'key': 'a', **more}]), self.side('outlines.json')['1']['events'][0])[1]
        self.assertEqual(sorted(change(favor=60)['condition']), [[1, 99, 2], [2, 8, -1], [4, 1, 1, 30], [7, 1, 101, 60]])
        now = change(time='2012年6月')
        self.assertEqual((now['time'], sorted(now['condition'])), ({'from': 55, 'to': 55}, [[1, 99, 2], [2, 8, -1], [4, 1, 1, 30], [7, 1, 101, 60]]))
        self.assertEqual(sorted(change(favor='无', time={'grade': '高二', 'holiday': False})['condition']), [[1, 99, 2], [2, 8, -1], [4, 1, 1, 30]])

    def test_a_chapter_that_is_opened_for_longer_ends_before_the_next_begins(self):
        """The second one follows the first only because of its time: nothing else would keep them in order."""
        chapters = line(('a', MEET, '2008年秋', 40, {}), ('b', BUTTON, {'from': '2010年秋', 'to': '2011年秋'}, 80, {}))
        self.follow(self.ask('save_outline', title='线', events=chapters)['fix'])
        event = self.written('别的线', chapters)[0]
        self.follow(next(p['fix'] for p in self.ask('review_event', event=event)['problems'] if '触发设置' in p['where']))
        self.assertEqual((self.side('outlines.json')['1']['events'][0]['time']['to'], craft.rounds(self.read('EvtCfg')[str(event)])[-1]), (44, 44), 'the summer before')

    def test_the_next_chapter_comes_with_an_outline_that_is_agreed_on(self):
        chapters, author = line(('a', MEET, '初二', 80, {'not_after': 'b'}), ('b', MEET, '初二', 80, {'not_after': 'a'})), self.handler.get_studio()
        self.ask('save_outline', title='线', events=chapters)
        self.assertNotIn('nextChapter', studio_outline.get(author, self.project.id, 1, ahead=True), 'nobody has agreed to it yet')
        self.ask('save_outline', outline=1, confirmed=True)
        self.assertIn('第 1 章“第a章”', studio_outline.get(author, self.project.id, 1, ahead=True)['nextChapter'])
        self.written('线', [{'key': 'a', 'title': '第a章', 'plot': PLOT}])
        now = studio_outline.get(author, self.project.id, 1, ahead=True)
        self.assertIn('第 2 章“第b章”', now['nextChapter'])
        self.assertNotIn('differs', now['events'][0], 'a chapter that is no event yet shuts nothing out')

    # “罗晓的磁带”, and 梁超 stood in `who` of every chapter: whoever met 罗晓 saw nothing of it, and nobody was told.
    def test_a_story_about_somebody_that_only_others_bring_up_is_said_once(self):
        by = lambda *whom, **more: [{**e, 'who': who, **more} for e, who in zip(line(('a', MEET, '初二', 20, FORK), ('b', MEET, '初三', 40, {'after': 'a', **FORK}), ('c', MEET, '高一', 60, {'after': 'b', **FORK})), whom)]
        told = lambda title: [p for p in self.ask('review_event', storyline=title).get('problems', ()) if '由别人引出' in p['problem']]
        for n, title in enumerate(('罗晓的磁带', '旧磁带'), 1):  # her name in the title, or only in what happens
            with self.subTest(title):
                saved = self.ask('save_outline', title=title, events=by('梁超', '梁超', 102))
                said = [a for a in saved['advice'] if '由别人引出' in a]
                self.assertEqual(len(said), 1)
                for words in ('讲的是“罗晓”，3 章却都由别人引出（“梁超” 2 章、“林老师” 1 章）', '改由“罗晓”引出'):
                    self.assertIn(words, said[0])
                self.follow(saved['fix'])
                row = self.side('outlines.json')[str(n)]
                self.assertEqual([e['who'] for e in row['events']], ['罗晓'] * 3)
                self.assertEqual([f for f in studio_outline.habits(self.handler.get_studio(), self.project.id, row) if f[2]], [], 'followed once, and nothing is left to say')
                events = self.written(title, by('梁超', '梁超', 102))
                (found,) = told(title)
                self.assertIn('玩家与“罗晓”社交时一章也不会出现', found['problem'])
                self.follow(found['fix'])
                self.assertEqual(([self.read('EvtCfg')[str(e)]['npc'] for e in events], self.left(title)), ([101] * 3, []))
        for title, whom, more in (('甲', ('罗晓', '梁超', '梁超'), {}), ('乙', ('梁超',) * 3, {'plot': PLOT.replace('罗晓', '梁超')}), ('梁超的琴', ('梁超',) * 3, {}), ('丙', ('梁超',) * 3, {'plot': PLOT.replace('主角在', '梁超在')})):
            with self.subTest(title):  # one chapter is hers; it is about him; about both
                self.assertNotIn('由别人引出', str(self.ask('save_outline', title=title, events=by(*whom, **more)).get('advice')))

    # The person stood in the title, the story and the list of people, the chapters only said “she”: no advice at all.
    def test_an_outline_about_one_person_need_not_say_so_in_every_chapter(self):
        self.assertNotIn(102, [p for p in self.read('PersonCfg')])
        plots = ('你在天台整理旧书，她忽然探头进来，说有一箱磁带没人要。', '她把录音机摔坏了，蹲在地上捡零件，你帮她找螺丝。', '你以为她忘了约定，结果她一直等在校门口。', '她说家里要搬走，你想劝她，话到嘴边又咽了回去。')
        chapters = [{'key': k, 'title': f'第{k}章', 'when': BUTTON, 'time': t, 'plot': p + PLOT.replace('罗晓', '她'), **FORK, **({'after': a} if a else {})} for k, t, p, a in zip('abcd', ('2005年秋', '2008年春', '2010年秋', '2012年秋'), plots, ' abc') for a in [a.strip()]]
        about = {'title': '罗晓的磁带', 'premise': '罗晓和主角借旧磁带面对升学。', 'people': [{'who': '罗晓', 'part': '从怕旧物损毁到接受变化'}, {'who': '主角', 'part': '帮忙的人'}]}
        saved = self.ask('save_outline', events=chapters, **about)
        self.follow(saved['fix'])
        now = self.side('outlines.json')['1']
        self.assertEqual([(e['when'], e['who']) for e in now['events']], [(MEET, '罗晓')] * 3 + [(now['events'][3]['when'], '罗晓')])
        self.assertEqual([f for f in studio_outline.habits(self.handler.get_studio(), self.project.id, now) if f[2]], [])
        bare = self.ask('save_outline', events=[{**e, 'plot': PLOT} for e in chapters], title='旧磁带', premise='两个人借旧磁带面对升学。')
        self.assertIn('“罗晓”的 4 章', bare['advice'][0], 'only the chapters name her')
        family = [{**e, 'plot': '妈妈把工资袋数了三遍，还是不够，她叹了口气，把灯关了。' + PLOT.replace('罗晓', '妈妈')} for e in chapters]
        self.assertNotIn('罗晓', str(self.ask('save_outline', events=family, title='工资袋', premise='妈妈下岗以后的几年。', people=[{'who': '妈妈', 'part': '撑起一家'}, {'who': '罗晓', 'part': '借过一次钱的同学'}]).get('advice')))

    def test_chapters_that_are_tied_to_a_day_are_told_by_which_words(self):
        days = zip('abcdef', ('2009年秋', '2010年春', '2011年寒假', '2012年秋', '2013年春', '2013年夏'), ('教师节那天', '自行车链条掉了，', '寒假聚会上', '高三开学，', '高考前一百天的誓师会上', '快毕业了，'))
        saved = self.ask('save_outline', title='卡片', events=[{**line((k, BUTTON, time, 0, {'after': 'abcdef'['abcdef'.index(k) - 1], **FORK} if k != 'a' else FORK))[0], 'plot': day + PLOT} for k, time, day in days])
        told = saved['advice'][0]
        for words in ('“第a章”（教师节）', '“第c章”（寒假）', '“第e章”（高考）', '“第f章”（毕业）', '只有 1 章', '至少再有 2 章'):
            self.assertIn(words, told)

    def test_a_line_through_four_grades_is_spread_over_them(self):
        """The original's chapters of one person: 35 of 36 lines through three grades and more have beginnings in several of them."""
        same = lambda *last: line(*[(k, MEET, {'grade': ['初三', '高三']}, 120 + 10 * n, {'after': 'abcd'[n - 1], **FORK} if n else FORK) for n, k in enumerate('abcd')], *last)
        end = ('e', MEET, '高三', 160, {'after': 'd', **FORK})
        saved = self.ask('save_outline', title='广播站', events=same(end))
        self.assertIn('初三写到高三', saved['advice'][0])
        self.follow(saved['fix'])
        row = self.side('outlines.json')['1']
        self.assertEqual([e['time']['grade'] for e in row['events']], [['初三', '高三'], ['高一', '高三'], ['高二', '高三'], ['高二', '高三'], '高三'])
        self.assertEqual([f for f in studio_outline.habits(self.handler.get_studio(), self.project.id, row) if f[2]], [])
        self.assertIn('分到经过的年级', self.ask('save_outline', title='广播站二', premise='从初三到高三的广播站。', events=same())['advice'][0], 'the story says how far it goes')
        self.assertNotIn('advice', self.ask('save_outline', title='一年', events=same()))

    # Somebody opens a meeting for two rounds instead of one, and was told “saved” and nothing else.
    def test_half_a_repair_is_answered_as_one(self):
        first, second = self.written('线', line(('a', MEET, {'grade': ['初二', '高三']}, 40, {}), ('b', MEET, '2010年秋', 80, {'after': 'a'})))
        told = self.ask('update_event', event=second, time={'from': '2010年秋', 'to': '2010年冬'})['problems']
        self.assertEqual((len(told), '2 个回合' in told[0]), (1, True), told)
        self.follow(told[0])
        self.assertGreater(len(craft.rounds(self.read('EvtCfg')[str(second)])), 3)
        self.assertNotIn('problems', self.ask('update_event', event=second, title='第b章，改名'))
        self.assertIn('1 个回合', self.ask('order_events', events=[first, {'event': second, 'time': '2011年秋'}])['problems'][0])
        words = [{'text': '高三了，教室里的灯总是最后一个关。'}, *({'speaker': '罗晓', 'text': f'第{n}题怎么写？'} for n in range(12)), {'text': '你收拾书包回家。'}]
        lamp = self.ask('create_events', events=[{'title': '灯', 'when': MEET, 'who': '罗晓', 'time': '高三', 'favor': 180, 'lines': words}])['events'][0]['id']
        told = self.ask('update_event', event=lamp, time={'grade': ['高一', '高三']})['problems']
        self.assertEqual((len(told), '开头写着“高三”' in told[0]), (1, True), told)
        self.follow(told[0])
        self.assertEqual({craft.data()['times']['rounds'][r][4] for r in craft.rounds(self.read('EvtCfg')[str(lamp)])}, {12})

    # The answer said “先照 fix 修改，接着写第 1 章”, and the change waited beside the agreed outline while the chapters were written as they had been.
    def test_what_the_author_has_agreed_to_is_mended_without_asking_again(self):
        chapters = line(*[(k, BUTTON, time, 0, {'after': 'abcd'[n - 1], **FORK} if n else FORK) for n, (k, time) in enumerate(zip('abcd', ('初一', '初二', '高一', '高二')))])
        saved = self.ask('save_outline', title='信', confirmed=True, events=chapters)
        self.assertIn('"confirmed": true', saved['fix'])
        self.follow(saved['fix'])
        now = self.side('outlines.json')['1']
        self.assertEqual((now['state'], 'next' in now, now['events'][0]['when']), ('已确认', False, MEET))
        self.assertNotIn('confirmed', self.ask('save_outline', title='另一封信', events=chapters)['fix'], 'nobody has agreed to this one')
        self.assertNotIn('confirmed', self.ask('save_outline', outline='信', events=chapters)['fix'], 'this one waits beside the agreed one')
        agreed = self.ask('save_outline', outline='另一封信', confirmed=True)
        self.assertEqual(('confirmed' in agreed['fix'], '照 fix 修改。' in agreed['next'], '等待作者确认' in agreed['next']), (False, False, True), 'the author has just said yes to exactly these settings')

    # 好感 10 for a chapter in 高二: the time could not be read, and the advice is only given once.
    def test_a_time_that_contradicts_itself_still_says_about_when_it_is(self):
        for time in ('2012年春（高三）', '高三 2012年春', {'grade': '高三', 'year': 2012, 'season': '春'}):
            saved = self.ask('save_outline', title=f'墙报{len(str(time))}', events=line(('a', BUTTON, time, 0, FORK), ('b', BUTTON, '2013年春', 0, {'after': 'a', **FORK}), ('c', BUTTON, '2013年夏', 0, {'after': 'b', **FORK})))
            self.assertIn('只写其中一种', saved['problems'][0]['problem'])
            mend = json.loads(saved['fix'].split(' ', 1)[1])['events'][0]
            self.assertTrue(mend['favor'] > 90 and 'time' not in mend, mend)

    # The advice for the whole outline was lost with an entry in the error log.
    def test_a_chapter_that_does_not_say_yet_what_sets_it_off_is_advised_all_the_same(self):
        saved = self.ask('save_outline', title='搬家', events=[{'key': 'a', 'title': '搬走', 'who': '罗晓', 'plot': '初二的冬天，罗晓在电话里说她要搬走了，' + PLOT, **FORK}])
        self.assertIn('没有写 time', saved['advice'][0])
        self.assertIn('"time": {"grade": "初二"}', saved['fix'])

    def test_a_short_chapter_that_names_nobody_is_no_finished_one(self):
        lines = [{'text': '又停电了。'}, {'speaker': '罗晓', 'text': '我去看看。'}, {'speaker': '梁超', 'text': '小心点。'}, *[{'text': f'第{n}级台阶。'} for n in range(8)]]
        left = lambda **more: str(self.ask('create_events', storyline='家里', events=[{'title': f'停电{len(more)}{len(str(more))}', 'when': '回合结束时', 'time': '初二', 'lines': lines, **more}]).get('unfinished'))
        self.assertIn('写到 19 至 46 句', left())
        self.assertNotIn('篇幅', left(lines=[*lines[:2], *lines[3:]]), 'one voice and no choice may be a word in passing')
        self.assertNotIn('篇幅', left(when='由其他剧情引出', time=None), 'a piece of another story')
        self.ask('save_outline', title='停电', confirmed=True, events=[{'key': 'dark', 'title': '黑楼道', 'when': '新回合开始时', 'time': '初三', 'plot': PLOT}])
        self.assertIn('写到 19 至 46 句', left(key='dark', title='黑楼道', when=None, time=None, lines=[*lines[:2], *lines[3:]]))

    def test_the_calendar_has_one_place_a_round_and_the_original_comes_first(self):
        """CommonEvtMgr.AddEvt, kind 90. Of the original's own the first of each kind is sure to be there: 2005年冬, 2006年夏, 2010年秋, 2011年春."""
        feast = lambda time, n: {'key': f'k{n}', 'title': f'节{n}', 'when': '节日回合', 'time': time, 'plot': ('元旦晚会，', '国庆升旗，', '端午节，', '腊八那天，', '重阳节，')[n] + PLOT, **FORK}
        taken, free = ('2005年冬', '2010年秋', '2006年夏'), ('2010年冬', {'from': '2010年秋', 'to': '2010年冬'})
        saved = self.ask('save_outline', title='节日', events=[feast(t, n) for n, t in enumerate((*taken, *free))])
        self.assertEqual([p['key'] for p in saved['problems']], ['k0', 'k1', 'k2'])
        self.follow(saved['fix'])
        self.assertEqual([e['when'] for e in self.side('outlines.json')['1']['events']], [BUTTON] * 3 + ['节日回合'] * 2, 'a story about her, but each of these is about its day')
        taken = '2005年冬', '2010年秋', '2011年秋'
        made = self.ask('create_events', events=[{'title': f'节{n}', 'when': '节日回合', 'time': t, 'lines': [{'text': '灯笼亮了。'}, {'speaker': '罗晓', 'text': '看！'}]} for n, t in enumerate((*taken, *free))])
        found = {p['id']: p for p in self.ask('check_mod')['problems'] if '日历' in p['problem']}
        self.assertEqual([e['id'] in found for e in made['events']], [True] * 3 + [False] * 2)
        self.assertIn('往年', found[made['events'][2]['id']]['problem'], 'whoever has opened it the year before finds the place free')
        self.assertIn('日历', self.ask('update_event', event=made['events'][3]['id'], time='2011年春')['problems'][0])
        self.follow(found[made['events'][0]['id']]['fix'])
        self.assertEqual(self.read('EvtCfg')[str(made['events'][0]['id'])]['type'], 101)

    def test_a_chapter_cannot_wait_for_one_of_its_own_round(self):
        told = lambda when, **more: [p['problem'] for p in self.ask('save_outline', title=when + str(more), events=line(('a', BUTTON, '2009年秋', 40, more.get('first', {})), ('b', when, '2009年秋', 0, {'after': 'a'}))).get('problems', ())]
        self.assertIn('等不到前一章', ' '.join(told('接听来电时')))
        self.assertEqual((told(BUTTON), told('接听来电时', first={'then': 'b'})), ([], []), 'a button may still light up later in the round, and what is brought up need not wait')


@unittest.skipUnless(os.environ.get('STUDIO_TABLES'), 'needs the tables of the game as JSON: STUDIO_TABLES=<folder>')
class Counted(unittest.TestCase):
    """How often the advice about outlines would strike the original itself. Only what is so in fewer than five of a hundred may be said."""

    def setUp(self):
        whole = lambda text: int(float(text)) if float(text).is_integer() else float(text)
        table = lambda name: {int(float(k)): r for k, r in json.loads((Path(os.environ['STUDIO_TABLES']) / f'{name}.json').read_text(encoding='utf-8'), parse_float=whole).items()}
        self.events, self.talks, self.options = map(table, ('EvtCfg', 'TalkCfg', 'OptionCfg'))
        self.home, self.asker = {}, {o: t for t, r in self.talks.items() for o in craft.ints(r.get('option'))}
        for e, row in self.events.items():
            todo = craft.ints(row.get('talkId'))
            while todo:
                t = todo.pop()
                if t in self.talks and t not in self.home:
                    self.home[t] = e
                    r = self.talks[t]
                    todo += [*craft.ints(r.get('nextTalk')), *craft.ints(r.get('nextTalk2')), *(x for o in craft.ints(r.get('option')) for f in ('talkId', 'talkId2') for x in craft.ints((self.options.get(o) or {}).get(f)))]
        at = {1: lambda v: v, 2: lambda v: self.home.get(self.asker.get(v)), 3: self.home.get}
        self.waits = {e: {x for a in map(studio_plot.asked, row.get('condition') or []) if a and a[1] and a[0] in at for v in a[2] for x in [at[a[0]](v)] if x in self.events and x != e} for e, row in self.events.items()}

    def lines(self, fits):
        """Events that wait for one another, as far as they fit."""
        mine = [e for e, row in self.events.items() if craft.ints(row.get('talkId')) and fits(row)]
        near, out, seen = {e: {x for x in self.waits[e] if x in mine} for e in mine}, [], set()
        for e in mine:
            for x in list(near[e]):
                near[x].add(e)
        for e in mine:
            line, todo = set(), [e] if e not in seen else []
            while todo:
                x = todo.pop()
                todo += [y for y in near[x] if y not in line]
                line.add(x)
            seen |= line
            out += [line] if line else []
        return out

    def test_the_stories_of_one_person(self):
        sex = lambda row: next((c[2] for c in row.get('condition') or [] if c[:2] == [1, 99]), 0)
        lines = [line for who in craft.data()['times']['persons'] for side in (1, 2) for line in self.lines(lambda row: row.get('npc') == who and row.get('type') in (1, 2, 101, 102, 522) and sex(row) in (0, side)) if len(line) > 3]
        met, spread, wide = sum(2 * sum(self.events[e]['type'] in (2, 522) for e in line) < len(line) for line in lines), 0, 0
        for line in lines:
            begins = {}
            for e in studio_plot.ordered(sorted(line), lambda e: [x for x in self.waits[e] if x in line]):
                begins[e] = max([(craft.rounds(self.events[e]) or [1])[0], *(begins[x] for x in self.waits[e] if x in begins)])
            grades = [craft.data()['times']['rounds'][r][4] for r in begins.values()]
            wide += max(grades) - min(grades) > 1
            spread += max(grades) - min(grades) > 1 and max(map(grades.count, grades)) >= len(grades) - 1
        print(f'{len(lines)} lines of four chapters and more, {met} mostly behind buttons; {wide} through three grades and more, {spread} with all chapters but one in the same grade')
        self.assertEqual(met, 0)
        self.assertLess(spread, .05 * wide)

    def test_the_calendar(self):
        feasts = {e: craft.rounds(row) for e, row in self.events.items() if row.get('type') == 90 and craft.odds(row) >= 1 and all(c[0] in (1, 2) for c in craft.conditions(row))}
        self.assertEqual(feasts, {k: r for k, (r, _) in craft.data()['times']['festivals'].items()})
        self.assertEqual({self.events[e]['maxcount'] for e in feasts}, {1}, 'whoever has opened one does not find it the year after')


if __name__ == '__main__':
    unittest.main()
