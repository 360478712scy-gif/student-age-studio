"""Outlines: kept with the mod, checked by the rules events are written by, and followed by whoever writes the chapters.
Nobody's version gets lost: an agreed outline is not changed behind the author's back, and two people may edit at once."""
import contextlib
import json
import unittest

from test_studio_tools import Tools
import save_all
import studio_outline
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
            last = self.ask('create_events', events=[e])['events'][0]
        lines = sorted(int(k) for k, r in self.read('TalkCfg').items() if r['content'] in ('走音了。', '修好了。'))[-4:]
        condition = next(c for c in self.read('EvtCfg')[str(last['id'])]['condition'] if c[:2] == [3, 3])
        self.assertTrue(set(condition[2:]) <= set(lines) and set(condition[2:]).isdisjoint(self.read('EvtCfg')[str(made[2]['id'])]['condition'][-1][2:]))
        self.ask('save_outline', title='另一份', events=[{'key': 'a', 'title': '一', 'when': '社交时', 'who': '罗晓', 'plot': '……', 'choices': [{'key': 'x', 'text': '去'}, {'key': 'y', 'text': '不去'}]}, {'key': 'b', 'title': '二', 'when': '社交时', 'who': '罗晓', 'after_option': 'a.x', 'plot': '……'}, {'key': 'c', 'title': '三', 'when': '社交时', 'who': '罗晓', 'condition': [[3, 3, 'a.y', 'b']], 'plot': '……'}])
        made = studio_outline.api(self.store, 'events', {'projectId': self.project.id, 'outline': 2}, contextlib.nullcontext(), api.ApiError)['events']
        self.assertEqual(self.read('EvtCfg')[str(made[2])]['condition'][0][3], self.read('EvtCfg')[str(made[1])]['talkId'][0])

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

    def test_events_to_be_written_by_hand_are_set_up_from_their_chapters(self):
        self.keep(confirmed=True)
        make = lambda *keys: studio_outline.api(self.store, 'events', {'projectId': self.project.id, 'outline': 1, 'keys': list(keys) or None}, contextlib.nullcontext(), api.ApiError)
        with self.assertRaises(api.ApiError):
            make('rain')  # what it waits for does not exist yet
        self.assertEqual(self.read('EvtCfg'), {})
        jam, shop, rain = make()['events']
        events, notes = self.read('EvtCfg'), self.side('event-notes.json')
        self.assertEqual([events[str(i)]['title'] for i in (jam, shop, rain)], ['绞带', '修机铺', '走廊录音'])
        self.assertIn([3, 1, jam], events[str(rain)]['condition'])
        self.assertEqual(sorted(r['content'] for r in self.read('OptionCfg').values() if r['content'] != '确定'), ['去修', '用铅笔卷回'])
        self.assertIn('两人商量怎么办', notes[str(jam)]['note'])
        self.assertIn('约好去修带', notes[str(jam)]['note'])
        self.assertEqual([e['link'] for e in self.outline()['events']], [jam, shop, rain])
        with self.assertRaises(api.ApiError):
            make()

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


if __name__ == '__main__':
    unittest.main()
