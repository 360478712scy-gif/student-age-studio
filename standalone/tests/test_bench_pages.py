"""What the pages of the workbench are told: lists, links, search, usages and picture files, whatever state the mod is in."""
import isolate  # noqa: F401  first of all
import json
import os
import random
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace import Workspace, api
import bench_api
import mod_check
import original_dialogue
import save_all
from storage_paths import cache_root, game_cache

SCHEMA = json.loads(Path(api.__file__).with_name('catalog-schema.json').read_text(encoding='utf-8'))


def line(ident, text='……', after=(), **more):
    return {'id': ident, 'content': text, 'nextTalk': list(after), 'roleIds': [7001], **more}


def event(ident, title, first=(), **more):
    return {'id': ident, 'title': title, 'type': 2, 'npc': 7001, 'rate': 1, 'maxcount': 1, 'talkId': list(first), 'condition': [], **more}


class World(Workspace):
    """A made-up mod, with made-up original tables beside it when a test asks for them."""
    length = 0

    def write(self, name, rows):
        """Every version of a file has a length of its own: some disks keep time too coarsely to tell two quick writes apart."""
        text = json.dumps({str(k): v for k, v in rows.items()}, ensure_ascii=False).encode()
        self.length = max(self.length + 1, len(text))
        (self.cfg / (name + '.json')).write_bytes(text.ljust(self.length))

    def game(self, talks=None, options=None, **tables):
        """What the extraction leaves behind for an installed game."""
        folder = game_cache(self.store.game)
        folder.mkdir(parents=True, exist_ok=True)
        tables = {n: {str(k): v for k, v in rows.items()} for n, rows in {'PersonCfg': {3: {'id': 3, 'name': '原版同学'}}, **tables}.items()}
        (folder / 'game-catalog.json').write_text(json.dumps({**SCHEMA, 'tables': tables, 'baseTalkIds': sorted(talks or {})}, ensure_ascii=False), encoding='utf-8')
        original_dialogue.write(self.store.game, talks or {}, options or {})

    def unsaved(self, tables=None, story=None, window='window-1'):
        """The draft a window keeps on disk while the author types; without arguments it is thrown away."""
        self.length += 1
        data = {'tables': tables or {}, 'story': {'rows': story or {}}, 'pad': ' ' * self.length} if tables or story else None
        save_all.keep_draft(self.store, {'projectId': self.project.id, 'window': window, 'data': data}, api)

    def ask(self, page, *more):
        return page(self.store, self.project.id, *more, api)

    def tell(self, change, **payload):
        return change(self.store, {'projectId': self.project.id, 'revision': self.store.revision(self.project), **payload}, api)


class Pages(World):
    tables = {
        'EvtCfg': {901001: event(901001, '放学后', [901001001]), 901002: event(901002, '傍晚', [901002001], condition=[[3, 1, 901001]])},
        'TalkCfg': {901001001: line(901001001, '放学了。', [901001002]), 901001002: line(901001002, '一起走吗？', option=[90100101, 90100102]), 901001003: line(901001003, '好啊。', effect=[[100, 10, 7101]]),
                    901002001: line(901002001, '<color=#fff>天黑</color>了。', roleIds=[0]), 5000001: line(5000001, '今天也在等车。', [5000002]), 5000002: line(5000002, '车来了。')},
        'OptionCfg': {90100101: {'id': 90100101, 'content': '一起走', 'talkId': [901001003]}, 90100102: {'id': 90100102, 'content': '下次吧', 'talkId': []}},
        'PersonCfg': {7001: {'id': 7001, 'name': '林晓'}}, 'ItemCfg': {5001: {'id': 5001, 'name': '草莓'}},
        'InteractCfg': {6001: {'id': 6001, 'npc': 7001, 'text': '正在等车', 'talkId': 5000001, 'cond': [[100, 10, 7101]]}}}
    SHOWN = {
        'names': ['傍晚', '放学后', '林晓', '正在等车', '草莓'],
        'timeline': [('EvtCfg', '傍晚', [7001], [901001]), ('EvtCfg', '放学后', [7001], []), ('InteractCfg', '正在等车', [7001], [])],
        'links': [(901001, 901002, 'after')], 'search': {'901002': '天黑了。'},
        'picker': [('林晓', '放学了。'), ('林晓', '一起走吗？'), ('林晓', '好啊。')],
        'outside': [('今天也在等车。', 2, ['6001'])], 'switches': [('is', '6001'), ('on', '901001003')], 'owner': 901001, 'usages': [('EvtCfg', '901002')]}

    def shown(self):
        """What the pages show of the healthy content. Number 999999 is left out: the tests below put their damage there."""
        rows = lambda found: [r for r in found if r['id'] != 999999]
        return {
            'names': sorted(name for _, key, name in self.ask(bench_api.index)['records'] if key != '999999'),
            'timeline': sorted((r['t'], r['name'], r['who'], r['after']) for r in rows(self.ask(bench_api.timeline)['rows'])),
            'links': [(l['from'], l['to'], l['kind']) for l in self.ask(bench_api.event_links)['links']],
            'search': self.ask(bench_api.event_search, '天黑')['events'],
            'picker': [(r['who'], r['text']) for r in self.ask(bench_api.talks, {'event': '901001'})['rows']],
            'outside': [(g['name'], g['count'], [u['id'] for u in g['uses']]) for g in rows(self.ask(bench_api.dialogues)['groups'])],
            'switches': [(u['how'], u['id']) for u in self.ask(bench_api.switches)['uses'].get('7101', [])],
            'owner': self.ask(bench_api.owner, 'TalkCfg', '901001003')['owner'].get('event'),
            'usages': [(u['table'], u['id']) for u in self.ask(bench_api.usages, 'EvtCfg', '901001')['usages'] if u['id'] != '999999']}

    # ── empty, without the game, damaged ──
    def test_an_empty_mod_without_the_game_opens_every_page(self):
        self.assertEqual(self.shown(), self.SHOWN)
        for path in self.cfg.iterdir():
            path.unlink()
        self.assertEqual({k: v for k, v in self.shown().items() if v}, {})
        self.assertEqual(self.ask(bench_api.index), {'records': [], 'counts': {}, 'words': 0, 'lead': None, 'cover': False})
        self.assertEqual([self.ask(bench_api.images, 'bg/'), self.ask(bench_api.files), bench_api.art_folders(self.store)], [{'own': [], 'native': []}, {'files': []}, {'folders': []}])

    def test_fields_of_the_wrong_kind_never_close_a_page(self):
        lists = {'roleIds', 'roles'}  # a number in these two is the subject of the next test
        for bad in (None, '文字', '901001', -5, 7, 1e30, True, [None, [None, [7]]], [['3', '1', '901001']], {'a': 1}):
            for table, rows in self.tables.items():
                fields = {f['name']: bad for f in SCHEMA['schemas'][table]['fields'] if f['name'] not in lists or isinstance(bad, (str, list, type(None)))}
                self.write(table, {**rows, 999999: {**fields, 'id': 999999}})
            with self.subTest(value=bad):
                self.assertEqual(self.shown(), self.SHOWN)

    def test_a_speaker_written_without_brackets_closes_nothing(self):
        self.write('TalkCfg', {**self.tables['TalkCfg'], 999999: line(999999, '喂。', roleIds=7001, roles=7001)})
        self.assertEqual(self.shown(), self.SHOWN)
        self.assertEqual((self.ask(bench_api.index)['counts']['TalkCfg'], self.ask(bench_api.usages, 'PersonCfg', '7999')['usages']), (7, []))

    def test_a_row_that_is_no_row_closes_nothing(self):
        for table in (*self.tables, 'GiftEvtCfg', 'IntentCfg', 'PhoneMsgCfg', 'KZoneContentCfg', 'NewsCfg', 'TVCfg', 'MovieCfg'):
            for bad in (None, '文字', [1, 2], 7):
                self.write(table, {**self.tables.get(table, {}), 999999: bad})
                with self.subTest(table=table, row=bad):
                    self.assertEqual(self.shown(), self.SHOWN)
            self.write(table, self.tables.get(table, {}))

    def test_a_file_that_holds_a_list_closes_nothing(self):
        for table in ('BookCfg', 'NewsCfg', 'GiftEvtCfg'):
            (self.cfg / (table + '.json')).write_text('[]', encoding='utf-8')
            with self.subTest(table=table):
                self.assertEqual(self.shown(), self.SHOWN)
            self.write(table, {})

    def test_a_key_that_is_no_number_closes_nothing(self):
        self.write('TalkCfg', {**self.tables['TalkCfg'], '草稿': line(5000009, '天黑以前。')})
        self.write('EvtCfg', {**self.tables['EvtCfg'], '草稿': event(5009, '没有编号', [5000009])})
        self.write('ToggleCfg', {'草稿': {'id': 7109, 'cond': []}})
        self.assertIn('PersonCfg', self.ask(bench_api.read, '', 'ToggleCfg,PersonCfg', '')['refs'])
        self.assertEqual(self.ask(bench_api.talks, {'q': '天黑了'})['rows'][0]['id'], 901002001)
        self.assertEqual(self.shown()['links'], self.SHOWN['links'])

    def test_an_unreadable_table_closes_only_itself(self):
        (self.cfg / 'ItemCfg.json').write_text('{"5001": {"id": 5001, "name": "写到一半', encoding='utf-8')
        (self.cfg / 'InteractCfg.json').write_text('', encoding='utf-8')
        page = self.ask(bench_api.read, 'ItemCfg,PersonCfg', 'ItemCfg,EvtCfg', '')
        broken = page['tables']['ItemCfg']
        self.assertEqual((broken['unreadable'], broken['local'], len(broken['warnings'])), (True, {}, 1))
        self.assertEqual((page['tables']['PersonCfg']['local']['7001']['name'], page['refs']['EvtCfg']['901002']['title']), ('林晓', '傍晚'))
        self.assertEqual([r['name'] for r in self.ask(bench_api.timeline)['rows']], ['放学后', '傍晚'])
        self.assertEqual(self.ask(bench_api.index)['counts'], {'EvtCfg': 2, 'OptionCfg': 2, 'PersonCfg': 1, 'TalkCfg': 6})

    def test_a_row_is_found_under_its_key_when_the_number_inside_disagrees(self):
        self.write('ItemCfg', {5001: {'id': 9, 'name': '草莓'}})
        self.write('TalkCfg', {**self.tables['TalkCfg'], 901002001: line(9, '天黑了。', roleIds=[0])})
        page = self.ask(bench_api.read, 'ItemCfg', '', '')['tables']['ItemCfg']
        self.assertEqual((page['local'], len(page['warnings'])), ({'5001': {'id': 5001, 'name': '草莓'}}, 1))
        self.assertEqual(self.read('ItemCfg')['5001']['id'], 9, 'looking at a page writes nothing')
        self.assertEqual(self.ask(bench_api.event_search, '天黑')['events'], {'901002': '天黑了。'})

    def test_a_story_that_runs_in_circles_ends_on_every_page(self):
        self.write('EvtCfg', {901001: event(901001, '绕圈', [902000001])})
        self.write('TalkCfg', {**{902000001 + i: line(902000001 + i, f'第{i}圈', [902000001 + (i + 1) % 4000]) for i in range(4000)}, 5000001: line(5000001, '等车。', [5000002]), 5000002: line(5000002, '再等。', [5000001, 5000002])})
        links = self.ask(bench_api.event_links)
        self.assertEqual((links['lines'], links['who']), ({'901001': 4000}, {'901001': [7001]}))
        self.assertEqual([(g['id'], g['count']) for g in self.ask(bench_api.dialogues)['groups']], [(5000001, 2)])
        self.assertEqual({r['id']: r.get('lines') for r in self.ask(bench_api.timeline)['rows']}, {901001: 4000, 6001: None})
        self.assertEqual(len(self.ask(bench_api.talks, {'near': '902000003'})['rows']), 1000, 'the picker shows the beginning')
        self.assertEqual([r['id'] for r in self.ask(bench_api.talks, {'near': '5000002', 'limit': '9'})['rows']], [5000002, 5000001])

    def test_a_bare_number_means_a_list_of_one(self):
        self.write('EvtCfg', {**self.tables['EvtCfg'], 901001: event(901001, '放学后', talkId=901001001)})
        self.write('TalkCfg', {**self.tables['TalkCfg'], 901001001: line(901001001, '放学了。', nextTalk=901001002)})
        self.assertEqual(self.shown(), self.SHOWN)

    # ── unsaved changes ──
    def test_unsaved_changes_show_up_until_they_are_thrown_away(self):
        self.unsaved(tables={'ItemCfg': {'set': {'5002': {'id': 5002, 'name': '樱桃'}}, 'remove': ['5001']}, 'NewsCfg': {'set': {'1201': {'id': 1201, 'big': '头条', 'round': 12}}}},
                     story={'events': {'set': {'901003': event(901003, '深夜', [901003001], condition=[[3, 1, 901002]])}},
                            'talks': {'set': {'901003001': line(901003001, '天黑很久了。', effect=[[100, -10, 7101]])}, 'remove': ['5000001']}})
        now = self.shown()
        self.assertEqual(now['names'], ['傍晚', '头条', '放学后', '林晓', '樱桃', '正在等车', '深夜'])
        self.assertIn(('EvtCfg', '深夜', [7001], [901002]), now['timeline'])
        self.assertIn(('NewsCfg', '头条', [], []), now['timeline'])
        self.assertEqual(now['links'], [(901001, 901002, 'after'), (901002, 901003, 'after')])
        self.assertEqual(now['search'], {'901002': '天黑了。', '901003': '天黑很久了。'})
        self.assertEqual(now['outside'], [('车来了。', 1, [])])
        self.assertEqual(now['switches'], [('is', '6001'), ('on', '901001003'), ('off', '901003001')])
        self.assertEqual(self.ask(bench_api.index)['counts'], {'EvtCfg': 3, 'InteractCfg': 1, 'ItemCfg': 1, 'NewsCfg': 1, 'OptionCfg': 2, 'PersonCfg': 1, 'TalkCfg': 6})
        self.assertEqual([r['text'] for r in self.ask(bench_api.talks, {'q': '很久'})['rows']], ['天黑很久了。'])
        self.unsaved()
        self.assertEqual(self.shown(), self.SHOWN)
        self.assertEqual(self.read('ItemCfg'), {'5001': {'id': 5001, 'name': '草莓'}}, 'showing them writes nothing')

    def test_the_work_of_two_windows_shows_together(self):
        self.unsaved(tables={'ItemCfg': {'set': {'5002': {'id': 5002, 'name': '樱桃'}}}}, window='window-1')
        self.unsaved(tables={'ItemCfg': {'set': {'5003': {'id': 5003, 'name': '桃子'}}}}, window='window-2')
        self.assertEqual([r[2] for r in self.ask(bench_api.index)['records'] if r[0] == 'ItemCfg'], ['草莓', '樱桃', '桃子'])

    # ── answers that are kept ──
    def test_a_kept_answer_never_outlives_a_save_an_undo_or_another_program(self):
        def write(text, turn):  # the switch, the link, the words and the title of the outside dialogue all follow the text
            talks = {**self.tables['TalkCfg'], 5000001: line(5000001, text, [5000002]), 901002001: line(901002001, '到了。', effect=[[100, turn, 7101]])}
            rows = {'talks': {'set': {str(k): v for k, v in talks.items()}}, 'events': {'set': {'901002': event(901002, text, [901002001], condition=[[3, turn // 10, 901001]])}}}
            result = save_all.run(self.store, {'projectId': self.project.id, 'story': {'force': True, 'rows': rows}}, api)
            self.assertTrue(result['ok'], result)

        def told():
            return (self.ask(bench_api.dialogues)['groups'][0]['name'], [r['name'] for r in self.ask(bench_api.timeline)['rows']][1],
                    [l['kind'] for l in self.ask(bench_api.event_links)['links']], [u['how'] for u in self.ask(bench_api.switches)['uses']['7101']])
        first, second = ('一', '一', ['after'], ['is', 'on', 'on']), ('二', '二', ['not'], ['is', 'on', 'off'])
        write('一', 10)
        self.assertEqual([told(), told()], [first, first])
        write('二', -10)
        self.assertEqual(told(), second)
        write('一', 10)  # an undo that is saved brings back a state that was already answered once
        self.assertEqual(told(), first)
        for name in ('TalkCfg', 'EvtCfg'):  # another program, with the same length and the old time put back
            path = self.cfg / (name + '.json')
            before, text = path.stat(), path.read_text(encoding='utf-8').replace('一', '三')
            path.with_suffix('.new').write_bytes(text.encode())
            os.replace(path.with_suffix('.new'), path)
            # a listing of Windows cannot show a time that was put back: there the full check is only repeated after three seconds
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + (10 ** 9 if os.name == 'nt' else 0)))
        self.assertEqual(told()[:2], ('三', '三'))

    def test_an_answer_worked_out_while_a_file_changes_is_not_kept(self):
        real, path, before = bench_api._live, self.cfg / 'EvtCfg.json', (self.cfg / 'EvtCfg.json').read_bytes()

        def interrupted(store, project, name, given):
            if name == 'EvtCfg':  # written just after the page was asked for
                self.write('EvtCfg', {901001: event(901001, '别处改名', [901001001])})
            return real(store, project, name, given)
        with patch.object(bench_api, '_live', interrupted):
            self.assertEqual([r['name'] for r in self.ask(bench_api.timeline)['rows']], ['别处改名', '正在等车'])
        path.write_bytes(before)  # and taken back at once
        self.assertEqual([r['name'] for r in self.ask(bench_api.timeline)['rows']], ['放学后', '傍晚', '正在等车'])

    # ── tables ──
    def test_a_page_gets_all_its_tables_at_once_and_the_original_rows_only_when_they_are_new(self):
        self.game(ItemCfg={10: {'id': 10, 'name': '原版橡皮'}})
        self.unsaved()
        page = self.ask(bench_api.read, 'ItemCfg,SwitchNoteCfg', 'PersonCfg,TalkCfg', '')
        self.assertEqual((page['tables']['ItemCfg']['local'], page['tables']['ItemCfg']['original']), ({'5001': {'id': 5001, 'name': '草莓'}}, {'10': {'id': 10, 'name': '原版橡皮'}}))
        self.assertEqual(page['refs'], {'PersonCfg': {'3': {'id': 3, 'name': '原版同学'}, '7001': {'id': 7001, 'name': '林晓'}}, 'PersonCfg:own': ['7001']}, 'dialogue is never sent whole')
        self.assertEqual(page['tables']['SwitchNoteCfg']['local'], {})
        again = self.ask(bench_api.read, 'ItemCfg,PersonCfg', '', page['stamp'] + ':ItemCfg')
        self.assertEqual(['original' in again['tables'][n] for n in ('ItemCfg', 'PersonCfg')], [False, True])
        self.game(ItemCfg={10: {'id': 10, 'name': '更新后的橡皮'}})
        self.assertEqual(self.ask(bench_api.read, 'ItemCfg', '', page['stamp'] + ':ItemCfg')['tables']['ItemCfg']['original']['10']['name'], '更新后的橡皮')

    def test_a_table_too_long_for_the_list_is_still_counted_in_full(self):
        self.write('ItemCfg', {i: {'id': i, 'name': f'糖{i}'} for i in range(1, 3502)})
        with patch.object(bench_api, 'LISTED', 3000):
            index = self.ask(bench_api.index)
        self.assertEqual((index['counts']['ItemCfg'], sum(r[0] == 'ItemCfg' for r in index['records'])), (3501, 3000))
        self.assertEqual((index['words'], index['lead']), (len('放学了。一起走吗？好啊。天黑了。今天也在等车。车来了。'), 7001))

    def test_a_table_is_parsed_once_and_nobody_changes_it(self):
        """One copy serves every page: a reader that wrote into it would change what the next page sees."""
        names = ('TalkCfg', 'OptionCfg', 'EvtCfg', 'PersonCfg', 'ItemCfg', 'InteractCfg')
        first = {n: bench_api._live(self.store, self.project, n, api) for n in names}
        before = json.dumps(first, ensure_ascii=False)
        for page in (bench_api.index, bench_api.timeline, bench_api.event_links, bench_api.switches, bench_api.dialogues, bench_api.files, mod_check.run):
            self.ask(page)
        self.ask(bench_api.event_search, '学')
        self.ask(bench_api.talks, {'q': '学'})
        self.ask(bench_api.usages, 'PersonCfg', '7001')
        again = {n: bench_api._live(self.store, self.project, n, api) for n in names}
        self.assertTrue(all(again[n] is first[n] for n in names))
        self.assertEqual(json.dumps(again, ensure_ascii=False), before)

    def test_what_is_kept_follows_the_unsaved_changes(self):
        """Counts, voices and search words are carried on from the saved table, line by line. They equal a count from nothing."""
        dice = random.Random(5)
        talk = lambda i: line(i, ''.join(dice.choices('放学后的走廊<b>很</b>静', k=dice.randint(0, 9))), roleIds=dice.choice([[], [0], [7001], [7002, 7001]]))
        for turn in range(40):
            saved = {i: talk(i) for i in dice.sample(range(1, 30), 14)}
            self.write('TalkCfg', saved)
            changed = {str(i): talk(i) for i in dice.sample(range(1, 40), 6)}
            gone = [i for i in map(str, dice.sample(range(1, 40), 4)) if i not in changed]
            self.unsaved(story={'talks': {'set': changed, 'remove': gone}})
            rows = bench_api._live(self.store, self.project, 'TalkCfg', api)
            whole = {k: v for k, v in {**json.loads(json.dumps({str(k): v for k, v in saved.items()})), **changed}.items() if k not in gone}
            self.assertEqual(dict(rows), whole)
            fresh = bench_api.Rows(whole)
            self.assertEqual(bench_api._texts(rows), bench_api._texts(fresh))
            (size, voices), (size2, voices2) = bench_api._told(rows), bench_api._told(fresh)
            self.assertEqual((size, {k: v for k, v in voices.items() if v}), (size2, voices2))
            self.unsaved()

    def test_windows_that_ask_together_share_one_answer(self):
        """Three windows opened at once used to examine the same mod three times over."""
        began, runs, out = threading.Barrier(3), [], []
        def slow(store, project_id, api):
            runs.append(1)
            time.sleep(.2)
            return {'runs': len(runs)}
        def window():
            began.wait()
            out.append(bench_api.at_once('one', lambda: slow(self.store, self.project.id, api), self.store.lock))
        windows = [threading.Thread(target=window) for _ in range(3)]
        [w.start() for w in windows], [w.join() for w in windows]
        self.assertEqual((len(runs), out), (1, [{'runs': 1}] * 3))
        with self.store.lock:  # who holds the lock never waits for somebody who needs it
            self.assertEqual(bench_api.at_once('one', lambda: 'own', self.store.lock), 'own')

    def test_a_picture_of_a_goal_is_nobody(self):
        self.write('PersonCfg', {7001: {'id': 7001, 'name': '林晓'}, 1000900: {'id': 1000900, 'name': '目标配图 · 书包', 'init': [1]}})
        self.write('IntentCfg', {40: {'id': 40, 'name': '整理书包', 'npc': 1000900}})
        path = self.project.path / 'StudentAgeStudio/goal-images.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({'1000900': {'name': '目标配图 · 书包'}}), encoding='utf-8')
        self.assertEqual(list(self.ask(bench_api.read, '', 'PersonCfg', '')['refs']['PersonCfg']), ['7001'])
        self.assertEqual([r[2] for r in self.ask(bench_api.index)['records'] if r[0] == 'PersonCfg'], ['林晓'])
        self.assertNotIn('1000900', self.ask(bench_api.timeline)['people'])


class Story(World):
    """Events and what connects them, dialogues outside events, switches."""
    tables = {'PersonCfg': {7001: {'id': 7001, 'name': '林晓'}}}

    def story(self, condition=(), last=None, option=None, second=None):
        """901001 comes first and the condition belongs to 901002. More fields: `last` for the last line of 901001, `option` for its option, `second` for 901002."""
        self.write('EvtCfg', {901001: event(901001, '甲', [901001001]), 901003: event(901003, '丙', [901003001]),
                              901002: {**event(901002, '乙', [901002001], condition=list(condition)), **(second or {})}})
        self.write('TalkCfg', {901001001: line(901001001, '甲一', option=[90100101]), 901001002: line(901001002, '甲二', **(last or {})),
                               901002001: line(901002001, '乙一'), 901003001: line(901003001, '丙一')})
        self.write('OptionCfg', {90100101: {'id': 90100101, 'content': '选它', 'talkId': [901001002], **(option or {})}})
        return [(l['from'], l['to'], l['kind']) for l in self.ask(bench_api.event_links)['links']]

    def test_events_are_linked_by_whatever_lets_one_follow_the_other(self):
        self.game(talks={1001001: line(1001001, '原版一', option=[100101])}, options={100101: {'id': 100101, 'content': '原版选项'}}, EvtCfg={1001: event(1001, '原版事件', [1001001])})
        one, three = (901001, 901002), (901003, 901002)
        for name, expected, found in (
                ('an event', [(*one, 'after')], self.story([[3, 1, 901001]])),
                ('either of two events', [(*one, 'after'), (*three, 'after')], self.story([[3, 1, 901001, 901003]])),
                ('not an event', [(*one, 'not')], self.story([[3, -1, 901001]])),
                ('an option', [(*one, 'option')], self.story([[3, 2, 90100101]])),
                ('a line', [(*one, 'line')], self.story([[3, 3, 901001002]])),
                ('a line of this round', [(*one, 'line')], self.story([[3, 30, 901001002]])),
                ('a switch', [(*one, 'switch')], self.story([[100, 10, 7101]], {'effect': [[100, 10, 7101]]})),
                ('a premise', [(*one, 'record')], self.story([[111, 1, 901001, 1, 1]], {'effect': [[50, 2, 901001, 1, 1]]})),
                ('a premise kept under a third event', [(*one, 'record')], self.story([[111, 1, 901003, 2, 1]], {'effect': [[50, 20, 901003, 2, 1]]})),
                ('a premise not reached', [(*one, 'below')], self.story([[111, -1, 901001, 1, 0]], {'effect': [[50, 2, 901001, 1, 1]]})),
                ('the premise of another slot', [], self.story([[111, 1, 901001, 9, 1]], {'effect': [[50, 2, 901001, 1, 1]]})),
                ('queued by the last line', [(*one, 'next')], self.story(last={'effect': [[50, 1, 901002]]})),
                ('queued for later', [(*one, 'next')], self.story(last={'effect2': [[50, 100, 901002]]})),
                ('queued for her only', [(*one, 'next')], self.story(last={'effect': [[50, 1, 0, 901002]]})),
                ('queued by an option', [(*one, 'next')], self.story(option={'effect': [[50, 1, 901002]]})),
                ('the next event of an option', [(*one, 'next')], self.story(option={'nextEvtId': 901002})),
                ('an original event', [(1001, 901002, 'after')], self.story([[3, 1, 1001]])),
                ('an original line', [(1001, 901002, 'line')], self.story([[3, 3, 1001001]])),
                ('an original option', [(1001, 901002, 'option')], self.story([[3, 2, 100101]])),
                ('itself', [], self.story([[3, 1, 901002]])),
                ('an event that is gone', [], self.story([[3, 1, 909999], [3, 3, 909999001]]))):
            with self.subTest(name):
                self.assertEqual(found, expected)
        self.story([[3, 1, 1001]])
        self.assertEqual(self.ask(bench_api.event_links)['names'], {'1001': '原版事件'})

    def test_a_link_says_exactly_where_it_is_written(self):
        """Removing it on the flow page touches these steps and nothing else."""
        self.story([[1, 12, 1, 7], [3, 1, 901001, 901003]], {'effect': [[1, 1, 1, 5], [50, 1, 901002]]})
        links = {(l['from'], l['kind']): l['at'] for l in self.ask(bench_api.event_links)['links']}
        step = {'t': 'EvtCfg', 'id': '901002', 'f': 'condition', 'x': [3, 1, 901001, 901003]}
        self.assertEqual(links, {(901001, 'next'): [{'t': 'TalkCfg', 'id': '901001002', 'f': 'effect', 'x': [50, 1, 901002], 'v': '901002'}],
                                 (901001, 'after'): [{**step, 'v': '901001'}], (901003, 'after'): [{**step, 'v': '901003'}]})

    def test_a_premise_with_an_exact_value_links_as_well(self):
        self.assertEqual(self.story([[111, 2, 901001, 1, 1]], {'effect': [[50, 2, 901001, 1, 1]]}), [(901001, 901002, 'record')])

    def test_a_switch_that_turns_itself_on_links_as_well(self):
        self.write('ToggleCfg', {7101: {'id': 7101, 'cond': [[3, 1, 901001]]}})
        self.assertEqual(self.story([[100, 10, 7101]]), [(901001, 901002, 'switch')])

    def test_the_effect_of_an_event_that_speaks_is_no_link(self):
        self.write('EvtCfg', {901001: event(901001, '甲', [901001001], effect=[[50, 1, 901002]]), 901002: event(901002, '乙'), 901003: event(901003, '丙', effect=[[50, 1, 901002]])})
        self.write('TalkCfg', {901001001: line(901001001, '甲一')})
        self.assertEqual([(l['from'], l['to']) for l in self.ask(bench_api.event_links)['links']], [(901003, 901002)])

    def test_the_timeline_tells_who_and_what_comes_first(self):
        self.story([[3, 2, 90100101]], {'effect': [[50, 1, 901003]], 'roleIds': [0]}, second={'npc': 0})
        self.write('PhoneMsgCfg', {1001: {'id': 1001, 'content': '在吗', 'role': 7001, 'next': [1002], 'cond': [[3, 3, 901001002]]}, 1002: {'id': 1002, 'content': '在', 'role': 0}})
        rows = {(r['t'], r['id']): r for r in self.ask(bench_api.timeline)['rows']}
        self.assertEqual({k: (r['who'], r['after'], r.get('queued')) for k, r in rows.items()}, {
            ('EvtCfg', 901001): ([7001], [], []), ('EvtCfg', 901002): ([7001], [901001], []), ('EvtCfg', 901003): ([7001], [], [901001]), ('PhoneMsgCfg', 1001): ([7001], [901001], None)})
        self.assertEqual((rows['EvtCfg', 901001]['lines'], rows['PhoneMsgCfg', 1001]['cond']), (2, [[3, 3, 901001002]]), 'conditions go out as written')

    def test_the_timeline_knows_both_events_when_either_will_do(self):
        self.story([[3, 1, 901001, 901003]])
        self.assertEqual({r['id']: r['after'] for r in self.ask(bench_api.timeline)['rows']}[901002], [901001, 901003])

    def test_a_link_shows_the_name_a_switch_was_just_given(self):
        self.story([[100, 10, 7101]], {'effect': [[100, 10, 7101]]})
        self.unsaved(tables={'SwitchNoteCfg': {'set': {'7101': {'id': 7101, 'name': '见过流星'}}}})
        self.assertEqual([l.get('via') for l in self.ask(bench_api.event_links)['links']], ['见过流星'])

    def test_the_search_finds_every_event_that_shares_an_option(self):
        self.story()
        self.write('TalkCfg', {901001001: line(901001001, '甲一', option=[90100101]), 901002001: line(901002001, '乙一', option=[90100101])})
        self.assertEqual(self.ask(bench_api.event_search, '选它')['events'], {'901001': '选它', '901002': '选它'})

    def test_the_search_finds_events_by_what_is_said_and_chosen_in_them(self):
        self.story(last={'content': '夜里很冷，<color=#f00>记得</color>带\n一件外套，别着凉了。'}, option={'content': 'Go home'})
        found = lambda text: self.ask(bench_api.event_search, text)['events']
        self.assertEqual(found('记得带 一件'), {'901001': '夜里很冷，记得带 一件外套，别着凉了。'})
        self.assertEqual((found('GO HOME'), found('着凉'), found('  '), found('没有这句')), ({'901001': 'Go home'}, {'901001': '…冷，记得带 一件外套，别着凉了。'}, {}, {}))

    # ── picking a line ──
    def test_the_picker_finds_lines_by_event_text_number_and_neighbour(self):
        self.game(talks={1001001: line(1001001, '原版：下雨了。', roleIds=[3]), 901001001: line(901001001, '原版甲一')}, options={})
        self.story(last={'content': '下雨了。', 'roleName': '广播'})
        rows = lambda **query: [(r['id'], r['who'], r['text']) for r in self.ask(bench_api.talks, query)['rows']]
        first, last = (901001001, '林晓', '甲一'), (901001002, '广播', '下雨了。')
        self.assertEqual(rows(event='901001'), [first, last])
        self.assertEqual(rows(q='下雨'), [last, (1001001, '原版同学', '原版：下雨了。')], 'own lines come first')
        self.assertEqual((rows(q='901001002'), rows(q='原版甲一')), ([last], []), 'an original line this mod has rewritten is gone')
        self.assertEqual(rows(ids='901001002,5,x,901001001'), [last, first])
        self.assertEqual((rows(near='901001002'), rows(near='77'), rows()), ([last], [], []))
        self.assertEqual(rows(event='901001', kind='option'), [(90100101, '', '选它')])

    def listed(self, ways, first=(1,), original=False, **query):
        """Which lines the picker shows for an event, in its order. `ways`: what comes after each line; a tuple is what its options lead to."""
        talks, options = {}, {}
        for n, after in ways.items():
            given = {90100000 + n * 10 + i: to for i, to in enumerate(after, 1)} if isinstance(after, tuple) else {}
            options |= {o: {'id': o, 'content': f'选 {to}', 'talkId': [901001000 + to]} for o, to in given.items()}
            more = after if isinstance(after, dict) else {} if given else {'nextTalk': after}
            talks[901001000 + n] = line(901001000 + n, f'第 {n} 句', option=list(given), **{f: [901001000 + t for t in to] for f, to in more.items()})
        events = {901001: event(901001, '分支', [901001000 + n for n in first])}
        if original:
            self.game(talks=talks, options=options, EvtCfg=events)
        else:
            for name, rows in (('EvtCfg', events), ('TalkCfg', talks), ('OptionCfg', options)):
                self.write(name, rows)
        return [r['id'] % 1000 for r in self.ask(bench_api.talks, {'event': '901001', **query})['rows']]

    def test_the_picker_lists_an_event_in_the_order_it_is_read(self):
        """One way of a choice to its end, then the next one, then where they meet again. The window shows no options, so the order alone has to say it."""
        for name, ways, first in (
                ('three ways which meet', {1: [2], 2: (3, 5, 7), 3: [4], 4: [9], 5: [6], 6: [9], 7: [8], 8: [9], 9: [10], 10: []}, [1]),
                ('ways which end on their own', {1: (2, 4), 2: [3], 3: [], 4: [5], 5: []}, [1]),
                ('a choice inside a choice', {1: (2, 6), 2: (3, 5), 3: [4], 4: [7], 5: [7], 6: [7], 7: []}, [1]),
                ('a way without lines of its own', {1: (2, 4), 2: [3], 3: [4], 4: [5], 5: []}, [1]),
                ('a question which is asked again', {1: [2], 2: (3, 5, 6), 3: [4], 4: [2], 5: [2], 6: [7], 7: []}, [1]),
                ('a condition', {1: {'nextTalk': [2], 'nextTalk2': [4]}, 2: [3], 3: [6], 4: [5], 5: [6], 6: []}, [1]),
                ('a beginning for each protagonist', {1: [2], 2: [5], 3: [4], 4: [5], 5: []}, [1, 3])):
            with self.subTest(name):
                self.assertEqual(self.listed(ways, first), sorted(ways))

    def test_the_picker_lists_an_event_of_the_game_in_the_same_order(self):
        self.assertEqual(self.listed({1: [2], 2: (3, 5), 3: [4], 4: [6], 5: [6], 6: []}, original=True), [1, 2, 3, 4, 5, 6])

    def test_the_picker_lists_a_long_event_to_its_end(self):
        way = lambda a, b, to: {n: [n + 1] if n < b else to for n in range(a, b + 1)}
        self.assertEqual(self.listed({1: (2, 302, 602), **way(2, 301, [902]), **way(302, 601, [902]), **way(602, 901, [902]), 902: []}), list(range(1, 903)))
        self.assertEqual(self.listed(way(1, 20, []), limit='8'), [1, 2, 3, 4, 5, 6, 7, 8])

    def test_the_option_picker_offers_choices_only_and_opens_at_the_chosen_one(self):
        self.game(options={1: {'id': 1, 'content': '确定'}})
        self.story(last={'option': [1]})
        rows = lambda **query: [r['id'] for r in self.ask(bench_api.talks, {'kind': 'option', **query})['rows']]
        self.assertEqual(rows(near='90100101'), [90100101])
        self.assertEqual(rows(event='901001'), [90100101])
        self.assertEqual(self.listed({1: (2, 5), 2: [3], 3: (4,), 4: [6], 5: (6,), 6: []}, kind='option'), [11, 12, 31, 51], 'in the order of the lines')

    def test_a_reference_opens_the_event_the_dialogue_or_the_original_it_belongs_to(self):
        self.game(talks={1001001: line(1001001, '原版一')}, EvtCfg={1001: event(1001, '原版事件')})
        self.story()
        self.write('TalkCfg', {**{int(k): v for k, v in self.read('TalkCfg').items()}, 5000001: line(5000001, '等车。')})
        owner = lambda table, ident: self.ask(bench_api.owner, table, ident)['owner']
        self.assertEqual(owner('TalkCfg', '901001002'), {'mine': True, 'id': 901001002, 'event': 901001})
        self.assertEqual(owner('OptionCfg', '90100101'), {'mine': True, 'id': 901001001, 'event': 901001})
        self.assertEqual(owner('TalkCfg', '5000001'), {'mine': True, 'id': 5000001, 'event': None})
        self.assertEqual(owner('TalkCfg', '1001001'), {'mine': False, 'id': 1001001, 'title': '原版事件'})

    def test_an_original_option_leads_to_its_original_line(self):
        self.game(talks={1001001: line(1001001, '原版一', option=[100101])}, options={100101: {'id': 100101, 'content': '原版选项'}}, EvtCfg={1001: event(1001, '原版事件', [1001001])})
        self.assertEqual(self.ask(bench_api.owner, 'OptionCfg', '100101')['owner'], {'mine': False, 'id': 1001001, 'title': '原版事件'})

    # ── dialogues outside events ──
    def outside(self):
        return [(g['id'], g['name'], g['count'], [(u['kind'], u['id'], u['name']) for u in g['uses']]) for g in self.ask(bench_api.dialogues)['groups']]

    def test_dialogues_outside_events_are_listed_with_every_place_that_plays_them(self):
        self.game(ItemCfg={10: {'id': 10, 'name': '原版橡皮'}})
        self.write('EvtCfg', {901001: event(901001, '甲', [901001001])})
        self.write('TalkCfg', {901001001: line(901001001, '甲一'), **{5000000 + i: line(5000000 + i, f'外{i}', [5000002] if i == 1 else []) for i in range(1, 7)}})
        self.write('OptionCfg', {})
        self.write('ItemCfg', {5001: {'id': 5001, 'name': '草莓', 'talkId': 5000001}})
        self.write('GiftEvtCfg', {1: {'id': 1, 'item': 10, 'npc': [7001], 'talkId': [[5000003, 5000004]]}})
        self.write('IntentCfg', {40: {'id': 40, 'name': '早起', 'finishTalk': 5000005, 'failTalk': [901001001]}})
        self.assertEqual(self.outside(), [
            (5000003, '外3', 1, [('gift', '1', '原版橡皮')]), (5000004, '外4', 1, [('gift', '1', '原版橡皮')]), (5000001, '外1', 2, [('item', '5001', '草莓')]),
            (5000005, '外5', 1, [('goal-finish', '40', '早起')]), (5000006, '外6', 1, [])])

    def test_a_gift_the_mod_adds_itself_has_its_name_in_the_list(self):
        self.write('TalkCfg', {5000001: line(5000001, '谢谢。')})
        self.write('ItemCfg', {5001: {'id': 5001, 'name': '草莓'}})
        self.write('GiftEvtCfg', {1: {'id': 1, 'item': 5001, 'npc': [7001], 'talkId': [[5000001]]}})
        self.assertEqual(self.outside(), [(5000001, '谢谢。', 1, [('gift', '1', '草莓')])])

    def test_a_new_dialogue_is_one_block_beside_the_story(self):
        self.story()
        before = self.read('TalkCfg')
        made = self.tell(bench_api.new_talk, name='等车', lines=[{'role': 7001, 'text': '来了？'}, {'text': ' '}, {'role': 0, 'text': '来了。'}], effect=[[20, 1, 7001, 2]])
        rows = self.read('TalkCfg')
        self.assertEqual(({k: rows[k] for k in before}, len(rows) - len(before), made['ids']), (before, 2, [made['talkId'], made['talkId'] + 1]))
        self.assertEqual([[rows[str(i)][f] for f in ('content', 'roleIds', 'nextTalk', 'effect')] for i in made['ids']], [['来了？', [7001], made['ids'][1:], []], ['来了。', [0], [], [[20, 1, 7001, 2]]]])
        self.assertEqual(self.outside(), [(made['talkId'], '等车', 2, [])])
        with self.assertRaises(api.ApiError):
            self.tell(bench_api.new_talk, revision='old', lines=[{'text': '别处已经改过'}])
        self.assertEqual(self.read('TalkCfg'), rows)

    def test_linking_a_dialogue_fills_in_one_field_and_keeps_the_rest(self):
        self.game(IntentCfg={77: {'id': 77, 'name': '原版目标', 'finishTalk': [], 'future': {'keep': 1}}})
        self.write('TalkCfg', {5000001: line(5000001, '外')})
        self.write('ItemCfg', {5001: {'id': 5001, 'name': '草莓', 'talkId': 0, 'future': 7}})
        self.tell(bench_api.link, kind='item', id='5001', talkId=5000001)
        self.tell(bench_api.link, kind='goal-finish', id='77', talkId=5000001)
        self.assertEqual(self.read('ItemCfg')['5001'], {'id': 5001, 'name': '草莓', 'talkId': 5000001, 'future': 7})
        self.assertEqual(self.read('IntentCfg')['77'], {'id': 77, 'name': '原版目标', 'finishTalk': [5000001], 'future': {'keep': 1}})
        self.assertEqual(self.outside()[0][3], [('item', '5001', '草莓'), ('goal-finish', '77', '原版目标')])
        for wrong in ({'kind': 'item', 'id': '5009', 'talkId': 5000001}, {'kind': 'item', 'id': '5001', 'talkId': '5000001'}, {'kind': '../evil', 'id': '5001', 'talkId': 5000001}):
            with self.assertRaises(api.ApiError):
                self.tell(bench_api.link, **wrong)

    def test_a_level_of_a_minigame_gets_the_number_the_game_expects(self):
        self.write('TalkCfg', {5000001: line(5000001, '外')})
        self.write('MinigameActionCfg', {701: {'id': 701, 'startTalk': 0}})
        self.tell(bench_api.link, kind='mini-start', id='701', talkId=5000001)
        self.assertEqual(self.read('MinigameActionCfg')['701']['startTalk'], 5000001)

    def test_a_deleted_dialogue_leaves_no_link_to_it(self):
        self.write('TalkCfg', {5000001: line(5000001, '外一', [5000002]), 5000002: line(5000002, '外二'), 5000003: line(5000003, '别的')})
        self.write('InteractCfg', {1: {'id': 1, 'npc': 7001, 'talkId': 5000001, 'future': 7}})
        self.tell(bench_api.edit_dialogue, folder='', talkIds=[5000001, 5000002], delete=True)
        self.assertEqual((list(self.read('TalkCfg')), self.read('InteractCfg')['1']), (['5000003'], {'id': 1, 'npc': 7001, 'talkId': 0, 'future': 7}))

    def test_deleting_a_dialogue_spares_the_lines_another_one_still_plays(self):
        self.write('TalkCfg', {5000001: line(5000001, '甲', [5000003]), 5000002: line(5000002, '乙', [5000003]), 5000003: line(5000003, '共同的结尾')})
        self.write('InteractCfg', {1: {'id': 1, 'npc': 7001, 'talkId': 5000001}, 2: {'id': 2, 'npc': 7001, 'talkId': 5000002}})
        sent = [r['id'] for r in self.ask(bench_api.talks, {'near': '5000002'})['rows']]
        self.tell(bench_api.edit_dialogue, folder='', talkIds=sent, delete=True)
        self.assertEqual({k: v['nextTalk'] for k, v in self.read('TalkCfg').items()}, {'5000001': [5000003], '5000003': []})

    def test_a_renamed_dialogue_stays_in_one_piece(self):
        self.write('TalkCfg', {5000001: line(5000001, '一', [5000002]), 5000002: line(5000002, '二', [5000003]), 5000003: line(5000003, '三')})
        self.tell(bench_api.edit_dialogue, folder='', talkIds=[5000001], name='等车')
        self.assertEqual(self.outside(), [(5000001, '等车', 3, [])])

    def test_lines_of_original_events_are_no_dialogues_without_a_place(self):
        first, second = line(1001001, '原版一', [1001002], roleIds=[3]), line(1001002, '原版二', [], roleIds=[3])
        self.game(talks={1001001: first, 1001002: second}, EvtCfg={1001: event(1001, '原版事件', [1001001])})
        self.write('TalkCfg', {1001001: {**first, 'content': '改写的原版一'}})
        self.assertEqual(self.outside(), [], 'the original event plays it')
        result = save_all.run(self.store, {'projectId': self.project.id, 'story': {'force': True, 'rows': {'talks': {'remove': ['1001002']}}}}, api)
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.outside(), [], 'a deleted line is gone')

    # ── switches ──
    def test_a_switch_made_inside_a_condition_is_there_at_once_under_its_name(self):
        made = self.tell(bench_api.new_record, table='ToggleCfg', name='见过流星')
        self.assertEqual(self.read('ToggleCfg'), {str(made['id']): {'id': made['id'], 'cond': []}})
        self.assertEqual(self.ask(bench_api.read, '', 'ToggleCfg', '')['refs']['ToggleCfg'][str(made['id'])], {'name': '见过流星'})
        with self.assertRaises(api.ApiError):
            self.tell(bench_api.new_record, revision='old', table='ToggleCfg', name='别处已经改过')

    def test_a_switch_shows_who_turns_it_and_who_asks_for_it(self):
        self.game(EvtCfg={1001: event(1001, '原版事件', condition=[[100, 10, 42]])})
        self.story([[100, 10, 42], [100, -10, 42]], {'effect': [[100, 10, 42], [100, 10, '42'], [100, 10]], 'effect2': [[100, -10, 42]]})
        uses = self.ask(bench_api.switches)['uses']
        self.assertEqual([(u['how'], u['id'], u['label'], u['own']) for u in uses.pop('42')], [
            ('is', '901002', '乙', True), ('not', '901002', '乙', True), ('on', '901001002', '甲二', True), ('off', '901001002', '甲二', True), ('is', '1001', '原版事件', False)])
        self.assertEqual(uses, {})

    def test_a_goal_that_fails_turns_the_switch_on(self):
        self.write('IntentCfg', {40: {'id': 40, 'name': '早起', 'fail': [[100, 10, 7101]]}})
        self.assertEqual([u['how'] for u in self.ask(bench_api.switches)['uses']['7101']], ['on'])

    def test_the_list_of_switches_reads_a_table_once_not_once_for_every_use(self):
        self.write('TalkCfg', {901001001 + i: line(901001001 + i, effect=[[100, 10, 7101 + i % 5]]) for i in range(60)})
        reads, real = [], bench_api._local
        with patch.object(bench_api, '_local', lambda store, project, name, given: reads.append(name) or real(store, project, name, given)):
            self.assertEqual(sum(map(len, self.ask(bench_api.switches)['uses'].values())), 60)
        self.assertLessEqual(reads.count('TalkCfg'), 5)


class Usages(World):
    tables = {
        'PersonCfg': {7001: {'id': 7001, 'name': '林晓'}},
        'TalkCfg': {901001001: line(901001001, '开头', [901001002], roles=[[7002, 1, 1]], highlights=[7003], bg=7201, audio=7301, vocals=[7302], screenEffect=[4015, 7401], option=[90100101],
                                    check=[[3, 2, 90100102], [60, 1, 5003]], effect=[[50, 1, 901002], [50, 100, 901003], [50, 1, 901011, 901012], [70, 1, 40], [23, 200, 2001], [23, 1, 301],
                                                                                     [60, 1, 5001, 1], [60, 2, 5002, 1], [20, 1, 7004, 5], [100, 10, 7101], [7, 2, 71]]),
                    901001002: line(901001002, '结尾'), 901001003: line(901001003, '旁边')},
        'OptionCfg': {90100101: {'id': 90100101, 'content': '好', 'nextEvtId': 901004, 'precondition': [[3, 1, 901005]], 'effect2': [[50, 1, 901006]]}},
        'EvtCfg': {901001: event(901001, '甲', [901001001], npc=7005, condition=[[3, 1, 901007, 901008], [3, 3, 901001003], [111, 1, 901009, 1, 1]])},
        'IntentCfg': {41: {'id': 41, 'name': '早起', 'npc': 7006, 'before': 40, 'finishTalk': [901001002], 'reward': [[50, 1, 901010]]}},
        'GiftEvtCfg': {1: {'id': 1, 'item': 5001, 'npc': [7007], 'talkId': [[901001002]], 'cond': [[15, 1, 40]]}},
        'InteractCfg': {1: {'id': 1, 'npc': 7008, 'text': '闲聊', 'talkId': 901001003, 'cond': [[3, 5, 2001]]}}}

    def used(self, table, ident):
        return [(u['table'], u['id']) for u in self.ask(bench_api.usages, table, str(ident))['usages'] if 'table' in u]

    def expect(self, found):
        self.game()
        for (table, ident), places in found.items():
            with self.subTest(table=table, id=ident):
                self.assertEqual(self.used(table, ident), places)

    def test_a_record_is_found_in_every_field_that_names_it(self):
        talk, option, evt, goal, gift = ('TalkCfg', '901001001'), ('OptionCfg', '90100101'), ('EvtCfg', '901001'), ('IntentCfg', '41'), ('GiftEvtCfg', '1')
        self.expect({
            ('PersonCfg', 7001): [talk, ('TalkCfg', '901001002'), ('TalkCfg', '901001003')], ('PersonCfg', 7002): [talk], ('PersonCfg', 7003): [talk], ('PersonCfg', 7005): [evt], ('PersonCfg', 7006): [goal], ('PersonCfg', 7007): [gift],
            ('BgCfg', 7201): [talk], ('AudioCfg', 7301): [talk], ('AudioCfg', 7302): [talk], ('CGCfg', 7401): [talk], ('OptionCfg', 90100101): [talk], ('EvtCfg', 901004): [option],
            ('TalkCfg', 901001002): [gift, goal, talk], ('TalkCfg', 901001001): [evt], ('PersonCfg', 9): []})

    def test_events_goals_and_messages_are_found_inside_conditions_and_effects(self):
        talk, option, evt = ('TalkCfg', '901001001'), ('OptionCfg', '90100101'), ('EvtCfg', '901001')
        self.expect({('EvtCfg', 901002): [talk], ('EvtCfg', 901003): [talk], ('EvtCfg', 901005): [option], ('EvtCfg', 901006): [option], ('EvtCfg', 901007): [evt], ('EvtCfg', 901008): [evt], ('EvtCfg', 901009): [evt],
                     ('EvtCfg', 901010): [('IntentCfg', '41')], ('IntentCfg', 40): [('GiftEvtCfg', '1'), ('IntentCfg', '41'), talk], ('PhoneMsgCfg', 2001): [('InteractCfg', '1'), talk], ('EvtCfg', 909999): []})

    def test_everything_else_is_found_inside_conditions_and_effects_too(self):
        talk, evt = ('TalkCfg', '901001001'), ('EvtCfg', '901001')
        self.expect({('ItemCfg', 5001): [('GiftEvtCfg', '1'), talk], ('ItemCfg', 5003): [talk], ('BookCfg', 5002): [talk], ('PersonCfg', 7004): [talk], ('ToggleCfg', 7101): [talk], ('OptionCfg', 90100102): [talk],
                     ('KZoneContentCfg', 301): [talk], ('PersonStateCfg', 71): [talk], ('EvtCfg', 901011): [talk], ('EvtCfg', 901012): [talk], ('TalkCfg', 901001003): [evt, ('InteractCfg', '1')], ('PersonCfg', 7008): [('InteractCfg', '1')]})

    def test_unsaved_references_count(self):
        self.unsaved(story={'talks': {'set': {'901001002': line(901001002, '结尾', roleIds=[7009])}}})
        self.assertEqual((self.used('PersonCfg', 7009), self.used('PersonCfg', 7001)), ([('TalkCfg', '901001002')], [('TalkCfg', '901001001'), ('TalkCfg', '901001003')]))

    def test_a_damaged_table_elsewhere_hides_no_usage(self):
        (self.cfg / 'ShopCfg.json').write_text('{"1": {', encoding='utf-8')
        self.assertEqual(self.used('EvtCfg', 901002), [('TalkCfg', '901001001')])

    def test_more_than_a_dozen_usages_are_all_counted(self):
        self.write('TalkCfg', {901001001 + i: line(901001001 + i) for i in range(30)})
        self.assertEqual(len(self.used('PersonCfg', 7001)), 30)


class Pictures(World):
    """The picture files of the mod: which ones are used, and taking unused ones out."""

    def picture(self, name, data=b'picture'):
        path = self.project.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return 'Mods\\' + self.project.package + '\\' + name.replace('/', '\\')

    def unused(self):
        return sorted(f['file'] for f in self.ask(bench_api.files)['files'] if not f['used'])

    def remove(self, *names):
        return bench_api.remove_files(self.store, {'projectId': self.project.id, 'files': list(names)}, api)

    def left(self):
        return sorted(p.relative_to(self.project.path).as_posix() for p in (self.project.path / 'Textures').rglob('*') if p.is_file())

    def test_a_picture_is_used_wherever_its_path_is_written(self):
        self.write('BgCfg', {1: {'id': 1, 'name': '教室', 'url': self.picture('Textures/Bg/room.png')}})
        self.write('CGCfg', {1: {'id': 1, 'name': '合影', 'urls': ['cg/original', self.picture('Textures/CG/group.jpg').upper().replace('\\', '/')]}})
        self.write('KZoneContentCfg', {1: {'id': 1, 'imgs': [[self.picture('Textures/Post/a.webp'), 1]]}})
        side = self.project.path / 'StudentAgeStudio/goal-images.json'
        side.parent.mkdir(exist_ok=True)
        side.write_text(json.dumps({'1000900': {'head': self.picture('Textures/GoalImages/goal_head.png')}}), encoding='utf-8')
        self.picture('Textures/Bg/old.png')
        self.assertEqual(self.unused(), ['Textures/Bg/old.png'])
        used = {f['file']: [(u['table'], u['label']) for u in f['used']] for f in self.ask(bench_api.files)['files']}
        self.assertEqual((used['Textures/Bg/room.png'], used['Textures/CG/group.jpg']), ([('BgCfg', '教室')], [('CGCfg', '合影')]))

    def test_pictures_to_pick_from_are_offered_before_the_picture_cache_is_ready(self):
        self.game(BgCfg={1: {'id': 1, 'url': 'bg/room'}}, CGCfg={1: {'id': 1, 'urls': ['cg/a', 'cg/b']}})
        own = self.picture('Textures/Bg/own.png')
        self.assertEqual(self.ask(bench_api.images, 'bg/'), {'own': [{'path': own, 'name': 'own.png', 'folder': 'Bg'}], 'native': ['bg/room']})
        self.assertEqual(bench_api.art_folders(self.store), {'folders': [{'name': 'cg', 'count': 2}, {'name': 'bg', 'count': 1}]})

    def test_a_removed_picture_is_moved_aside_never_erased(self):
        self.picture('Textures/Bg/old.png', b'the only copy')
        done = self.remove('Textures/Bg/old.png')
        self.assertEqual((done['moved'], self.left()), (1, []))
        kept = Path(done['folder']) / 'Textures/Bg/old.png'
        self.assertEqual(kept.read_bytes(), b'the only copy')
        self.assertIn(cache_root(), kept.parents)

    def test_only_listed_pictures_of_this_mod_can_be_removed(self):
        self.picture('Textures/Bg/old.png')
        sound, beside, hidden = (self.project.path / n for n in ('Audios/bell.mp3', '../beside.png', 'Textures/Bg/.keep.png'))
        for path in (sound, beside, hidden):
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b'x')
        done = self.remove('Audios/bell.mp3', '../beside.png', 'Textures/../../beside.png', 'Textures/Bg/.keep.png', 'manifest.json', 'Cfgs/zh-cn/EvtCfg.json',
                           str(self.project.path / 'Textures/Bg/old.png'), 'Textures/Bg', '')
        self.assertEqual((done['moved'], [p.exists() for p in (sound, beside, hidden, self.cfg / 'EvtCfg.json')], self.left()), (0, [True] * 4, ['Textures/Bg/.keep.png', 'Textures/Bg/old.png']))
        for wrong in ([], [7], 'Textures/Bg/old.png', None):
            with self.assertRaises(api.ApiError):
                bench_api.remove_files(self.store, {'projectId': self.project.id, 'files': wrong}, api)

    @unittest.skipIf(os.name == 'nt', 'links need extra rights on Windows')
    def test_a_link_out_of_the_mod_is_neither_listed_nor_followed(self):
        outside = self.root / 'Outside'
        outside.mkdir()
        (outside / 'private.png').write_bytes(b'x')
        folder = self.project.path / 'Textures'
        (folder / 'Linked').symlink_to(outside, target_is_directory=True)
        (folder / 'one.png').symlink_to(outside / 'private.png')
        self.assertEqual(self.ask(bench_api.files)['files'], [])
        self.assertEqual((self.remove('Textures/Linked/private.png', 'Textures/one.png')['moved'], (outside / 'private.png').exists()), (0, True))

    def test_the_pictures_of_a_subscribed_mod_stay_where_they_are(self):
        picture = self.root / 'Workshop/123/Textures/a.png'
        picture.parent.mkdir(parents=True)
        picture.write_bytes(b'x')
        (self.root / 'Workshop/123/manifest.json').write_text('{"title": "别人的模组"}', encoding='utf-8')
        subscribed, = [p for p in self.store.projects() if p.readonly]
        with self.assertRaises(api.ApiError) as error:
            bench_api.remove_files(self.store, {'projectId': subscribed.id, 'files': ['Textures/a.png']}, api)
        self.assertEqual((error.exception.status, picture.exists()), (403, True))

    def test_a_used_picture_is_refused_by_name(self):
        self.write('BgCfg', {1: {'id': 1, 'name': '教室', 'url': self.picture('Textures/Bg/room.png')}})
        with self.assertRaises(api.ApiError) as error:
            self.remove('Textures/Bg/room.png')
        self.assertEqual((error.exception.status, 'room.png' in error.exception.message, self.left()), (409, True, ['Textures/Bg/room.png']))

    def test_nothing_goes_while_a_table_cannot_be_read(self):
        self.picture('Textures/Bg/room.png')
        (self.cfg / 'BgCfg.json').write_text('{"1": {"id": 1, "url": "Mods', encoding='utf-8')
        with self.assertRaises(api.ApiError):
            self.remove('Textures/Bg/room.png')
        self.assertEqual(self.left(), ['Textures/Bg/room.png'])

    def test_a_refusal_leaves_every_picture_in_place(self):
        self.picture('Textures/Bg/old.png')
        self.write('BgCfg', {1: {'id': 1, 'name': '教室', 'url': self.picture('Textures/Bg/room.png')}})
        with self.assertRaises(api.ApiError):
            self.remove('Textures/Bg/old.png', 'Textures/Bg/room.png')
        self.assertEqual(self.left(), ['Textures/Bg/old.png', 'Textures/Bg/room.png'])

    def test_head_half_and_comic_pictures_belong_to_their_portrait(self):
        self.write('PersonCfg', {7001: {'id': 7001, 'name': '林晓', 'url': [self.picture('Textures/Characters/lin.png')]}})
        for part in ('head', 'half', 'comic', 'face12'):
            self.picture(f'Textures/Characters/lin_{part}.png')
        self.picture('Textures/Characters/nobody_head.png')
        self.assertEqual(self.unused(), ['Textures/Characters/nobody_head.png'])

    def test_a_picture_of_an_unsaved_change_is_used(self):
        self.unsaved(tables={'ItemCfg': {'set': {'5001': {'id': 5001, 'name': '草莓', 'icon': self.picture('Textures/Workshop/new.png')}}}})
        self.assertEqual(self.unused(), [])

    def test_a_path_without_its_ending_still_uses_the_picture(self):
        path = self.picture('Textures/Bg/room.png')[:-len('.png')]
        self.write('BgCfg', {1: {'id': 1, 'name': '教室', 'url': path}})
        self.assertEqual(self.store.project_asset(self.project, path).name, 'room.png')
        self.assertEqual(self.unused(), [])

    def test_a_picture_of_another_language_is_used(self):
        path = self.project.path / 'Cfgs/en/BgCfg.json'
        path.parent.mkdir()
        path.write_text(json.dumps({'1': {'id': 1, 'name': 'Classroom', 'url': self.picture('Textures/Bg/room-en.png')}}), encoding='utf-8')
        self.assertEqual(self.unused(), [])


if __name__ == '__main__':
    unittest.main()
