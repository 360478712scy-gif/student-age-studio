"""The promise of saving: nothing an author typed is refused, lost or overwritten, whatever happened to the files meanwhile."""
import copy
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace import Workspace, api
import save_all

LINE = {'id': 901001001, 'content': '第一句。', 'nextTalk': [901001002], 'roleIds': [3], 'future': {'keep': [1, 2]}}
NEXT = {'id': 901001002, 'content': '第二句。', 'nextTalk': []}
EVENT = {'id': 901001, 'title': '午后', 'talkId': [901001001], 'condition': [], 'future': 7}
ITEM = {'id': 5001, 'name': '草莓', 'desc': '很甜。', 'prize': 3, 'future': {'keep': True}}


class SaveAll(Workspace):
    tables = {'TalkCfg': {901001001: LINE, 901001002: NEXT}, 'EvtCfg': {901001: EVENT}, 'OptionCfg': {}, 'ItemCfg': {5001: ITEM, 5002: {**ITEM, 'id': 5002, 'name': '樱桃'}}, 'BookCfg': {}, 'ShopCfg': {}}

    def save(self, **parts):
        return save_all.run(self.store, {'projectId': self.project.id, **copy.deepcopy(parts)}, api)

    def tables_of(self, **rows):
        return {name: value if 'set' in value or 'remove' in value else {'set': value} for name, value in rows.items()}

    def story(self, rows=None, revision=None, **more):
        return {'revision': revision or self.store.revision(self.project), 'generation': '', 'rows': rows or {}, **more}

    # ── 编号被别处换过、文件在保存途中被改 ──
    def test_rows_with_the_old_numbers_are_not_laid_over_a_renumbered_story(self):
        # Another window put a line in front: what was 901001002 is 901001003 now, and 901001002 is the new line.
        old = self.store.revision(self.project)
        self.assertTrue(self.save(story=self.story({'talks': {'set': {'901001001': {**LINE, 'nextTalk': [901001002]}, '901001002': {'id': 901001002, 'content': '插入的一句。', 'nextTalk': [901001003]}, '901001003': {**NEXT, 'id': 901001003}},
                                                             'base': {'901001001': LINE, '901001002': NEXT}, 'remove': []}}, id='save-a', idMappings={'TalkCfg': {'901001002': 901001003}}))['ok'])
        edit = {'talks': {'set': {'901001002': {**NEXT, 'content': '第二句改过。'}}, 'base': {'901001002': NEXT}, 'remove': []}}
        answer = self.save(story=self.story(edit, revision=old, force=True, seen=0))
        self.assertTrue(answer['story'].get('rebase'), answer)
        self.assertEqual([self.read('TalkCfg')[k]['content'] for k in ('901001002', '901001003')], ['插入的一句。', '第二句。'])
        # A window that knows about the renumbering may still be merged here.
        self.write('ItemCfg', {5001: {**ITEM, 'name': '别处'}})
        edit = {'talks': {'set': {'901001003': {**NEXT, 'id': 901001003, 'content': '第二句改过。'}}, 'base': {'901001003': {**NEXT, 'id': 901001003}}, 'remove': []}}
        self.assertTrue(self.save(story=self.story(edit, revision=old, force=True, seen=1))['ok'])
        self.assertEqual([self.read('TalkCfg')[k]['content'] for k in ('901001002', '901001003')], ['插入的一句。', '第二句改过。'])

    def test_what_another_program_writes_during_a_save_is_read_again(self):
        expand, table = save_all._expand, {901001001: {**LINE, 'nextTalk': [901001005]}, 901001002: NEXT, 901001005: {'id': 901001005, 'content': '程序插入。', 'nextTalk': [901001002]}}

        def late(*args):
            value = expand(*args)
            if table:
                self.write('TalkCfg', table)
                table.clear()
            return value
        edit = {'talks': {'set': {'901001001': {**LINE, 'nextTalk': []}}, 'base': {'901001001': LINE}, 'remove': []}}
        with patch.object(save_all, '_expand', late):
            answer = self.save(story=self.story(edit))
        self.assertTrue(answer['story'].get('rebase'), answer)
        self.assertEqual(self.read('TalkCfg')['901001001']['nextTalk'], [901001005])

    def test_a_save_made_of_an_older_version_is_put_together_again(self):
        # Between the last look at the files and the first check of the save route itself another program writes. That
        # version is not agreed to: the save starts again from what is there now.
        import bench_api
        for target, name in ((bench_api, 'save'), (self.store, 'save')):
            real, table = getattr(target, name), 'ItemCfg' if target is bench_api else 'TalkCfg'
            there = {5001: {**ITEM, 'prize': 9}, 5002: {**ITEM, 'id': 5002}, 5003: {'id': 5003, 'name': '程序新增'}} if table == 'ItemCfg' else {901001001: LINE, 901001002: {**NEXT, 'content': '程序改过。'}}

            def late(*given, real=real, there=there, table=table):
                if there:
                    self.write(table, there)
                    there.clear()
                return real(*given)
            with patch.object(target, name, late):
                if table == 'ItemCfg':
                    got = self.save(tables={'ItemCfg': {'set': {'5001': {**ITEM, 'name': '奶油草莓'}}, 'base': {'5001': ITEM}}})
                    self.assertEqual((got['ok'], got['notes']), (True, []), got)
                    rows = self.read('ItemCfg')
                    self.assertEqual((rows['5001']['name'], rows['5001']['prize'], rows['5003']['name']), ('奶油草莓', 9, '程序新增'))
                else:
                    got = self.save(story=self.story({'talks': {'set': {'901001001': {**LINE, 'content': '窗口改过。'}}, 'base': {'901001001': LINE}}}))
                    self.assertTrue(got['story'].get('rebase'), 'the window lays its changes over the new story itself')
                    self.assertEqual([r['content'] for r in self.read('TalkCfg').values()], ['第一句。', '程序改过。'])

    def test_a_window_that_had_to_start_over_goes_before_the_others(self):
        line = {'talks': {'set': {'901001002': {**NEXT, 'content': '窗口写的。'}}, 'base': {'901001002': NEXT}}}
        item = lambda name: self.tables_of(ItemCfg={'5001': {**ITEM, 'name': name}})
        turn, order, pause = save_all._turn_file(self.project), [], save_all.time.sleep
        self.assertTrue(self.save(window='window-1', story=self.story(line, revision='old'))['story']['rebase'])
        self.assertFalse(turn.exists(), 'the first time nobody has to wait')
        self.assertTrue(self.save(window='window-1', again=1, story=self.story(line, revision='old'))['story']['rebase'])

        def meanwhile(seconds):  # the other program waits; now the window comes back with its changes laid over the new story
            if not order:
                order.append('window')
                self.assertTrue(self.save(window='window-1', again=2, story=self.story(line))['ok'])
            pause(seconds)
        with patch.object(save_all.time, 'sleep', meanwhile):
            self.assertTrue(self.save(tables=item('助手写的'))['ok'])
        order.append('assistant')
        self.assertEqual((order, turn.exists(), self.read('TalkCfg')['901001002']['content'], self.read('ItemCfg')['5001']['name']), (['window', 'assistant'], False, '窗口写的。', '助手写的'))
        # Its turn ends by itself when the window is gone.
        save_all._turn(self.project, 'window-1', True)
        os.utime(turn, (1, 1))
        with patch.object(save_all.time, 'sleep', side_effect=AssertionError('nobody waits for a window that is gone')):
            self.assertTrue(self.save(tables=item('之后'))['ok'])

    def test_only_a_strict_save_refuses_to_agree_to_another_version(self):
        import save_review
        agree = lambda **how: save_review.perform(lambda value: save_review.revision(value, 'now', api.ApiError, '已变化') or value['revision'], {'revision': 'then'}, api.ApiError, accept=True, **how)
        self.assertEqual(agree(), 'now')
        with self.assertRaises(api.ApiError) as raised:
            agree(strict=True)
        self.assertEqual((raised.exception.status, raised.exception.code), (409, 'conflict'))

    # ── 另一版 ──
    def replaced(self):
        return [(v['table'], v['key'], v['path'], v['kept'], [o['value'] for o in v['others']]) for v in save_all.draft(self.store, self.project.id, api, 'window-9')['versions']]

    def test_words_that_give_way_to_a_later_save_are_kept(self):
        self.write('ItemCfg', {5001: {**ITEM, 'name': '别处的名字', 'prize': 9}})
        got = self.save(tables={'ItemCfg': {'set': {'5001': {**ITEM, 'name': '窗口里的名字', 'prize': 4}}, 'base': {'5001': ITEM}}})
        self.assertEqual([(v['kept'], v['others'][0]['value'], v['name'], v['field']) for v in got['replaced']], [('窗口里的名字', '别处的名字', '窗口里的名字', '名称')], 'numbers are not words')
        self.assertEqual(self.replaced(), [('ItemCfg', '5001', ['name'], '窗口里的名字', ['别处的名字'])], 'still there after a restart')
        # Another version of the same place joins the first one; the same words are not kept twice.
        for text in ('第三处', '别处的名字'):
            self.write('ItemCfg', {5001: {**ITEM, 'name': text}})
            self.save(tables={'ItemCfg': {'set': {'5001': {**ITEM, 'name': '最后的名字'}}, 'base': {'5001': ITEM}}})
        self.assertEqual(self.replaced(), [('ItemCfg', '5001', ['name'], '最后的名字', ['第三处', '别处的名字'])])
        ids, revision = self.store.record_ids, lambda: self.store.revision(self.project)
        done = ids.rename({'projectId': self.project.id, 'revision': revision(), 'table': 'ItemCfg', 'oldId': 5001, 'newId': 5077})
        self.assertEqual([v[1] for v in self.replaced()], ['5077'], 'the record got another number')
        ids.undo({'projectId': self.project.id, 'token': done['undoToken']})
        self.assertEqual([v[1] for v in self.replaced()], ['5001'])
        ident = save_all.versions(self.project)[0]['id']
        self.assertEqual(save_all.keep_draft(self.store, {'projectId': self.project.id, 'versions': {'drop': ['nobody']}}, api)['versions'][0]['id'], ident)
        self.assertEqual(save_all.keep_draft(self.store, {'projectId': self.project.id, 'versions': {'drop': [ident]}}, api)['versions'], [])
        self.assertEqual(self.replaced(), [])

    def test_words_a_window_met_while_reading_are_kept_once_they_are_replaced(self):
        # The window has read “别处写的” and laid its own words over it before it saves: nothing here can tell any more.
        told = [{'table': 'TalkCfg', 'id': 901001002, 'path': ['content'], 'other': '别处写的。', 'kept': '窗口写的。'}, {'table': 'ShopCfg', 'id': 1, 'path': ['name'], 'other': '没有存进去', 'kept': '甲'}]
        there = {**NEXT, 'content': '别处写的。'}
        self.write('TalkCfg', {901001001: LINE, 901001002: there})
        locked = patch.object(save_all, '_story', side_effect=api.ApiError('磁盘已满', 507, 'disk'))
        change = {'talks': {'set': {'901001002': {**NEXT, 'content': '窗口写的。'}}, 'base': {'901001002': there}}}
        with locked:
            self.assertNotIn('replaced', self.save(story=self.story(change), replaced=told))
        self.assertEqual(self.replaced(), [], 'nothing was written, so nothing was replaced')
        got = self.save(story=self.story(change), replaced=told)
        self.assertEqual([(v['label'], v['name'], v['field']) for v in got['replaced']], [('对话', '午后', '正文')])
        self.assertEqual(self.replaced(), [('TalkCfg', '901001002', ['content'], '窗口写的。', ['别处写的。'])])
        # A line in front of it moves its number on.
        rows = {'901001001': {**LINE, 'nextTalk': [901001002]}, '901001002': {'id': 901001002, 'content': '插入。', 'nextTalk': [901001003]}, '901001003': {**NEXT, 'id': 901001003, 'content': '窗口写的。'}}
        self.assertTrue(self.save(story=self.story({'talks': {'set': rows, 'base': {'901001001': LINE, '901001002': {**NEXT, 'content': '窗口写的。'}}}}, id='save-9', idMappings={'TalkCfg': {'901001002': 901001003}}))['ok'])
        self.assertEqual([v[1] for v in self.replaced()], ['901001003'])

    def test_every_page_tells_the_words_from_paths_and_numbers(self):
        base = {'name': '旧', 'icon': 'item/a.png', 'color': '#ffffff', 'cond': [[1, 2]], 'lines': ['一', '二', '三'], 'events': [{'key': 'a', 'title': '旧', 'plot': '旧'}, {'key': 'b', 'title': '乙'}], 'next': {'note': '旧', 'n': 1}}
        mine = {'name': '我', 'icon': 'item/b.png', 'color': '#000000', 'cond': [[1, 3]], 'lines': ['一', '我', '我'], 'events': [{'key': 'a', 'title': '旧', 'plot': '我'}], 'next': {'note': '我', 'n': 1}}
        there = {'name': '它', 'icon': 'item/c.png', 'color': '#111111', 'cond': [[1, 4]], 'lines': ['它', '它', '三'], 'events': [{'key': 'b', 'title': '丙'}, {'key': 'a', 'title': '新', 'plot': '它'}], 'next': {'note': '它', 'n': 2}, 'more': '它'}
        row = save_all.merged(base, mine, there)
        self.assertEqual((row['name'], row['lines'], row['next'], row['more']), ('我', ['它', '我', '我'], {'note': '我', 'n': 2}, '它'))
        self.assertEqual({e['key']: (e['title'], e.get('plot')) for e in row['events']}, {'a': ('新', '我'), 'b': ('丙', None)}, 'a chapter removed here and changed there stays')
        found = save_all.overlaps(base, mine, there)
        self.assertEqual(sorted(json.dumps(f, ensure_ascii=False) for f in found), sorted(json.dumps(f, ensure_ascii=False) for f in (
            [['name'], '它'], [['lines', 1], '它'], [['events', 'a', 'plot'], '它'], [['next', 'note'], '它'])))
        for path, _ in found:
            self.assertEqual(save_all.spot(row, path), '我')
        self.assertEqual([t for t in ('OK', '角色/立绘.png', 'role_half/a', 'Yes/No', '12, 3', '#ff0000', 'http://x.y/z', '他说：1/2', 'UI/a/b') if save_all.worded(t)], ['OK', 'Yes/No', '他说：1/2'])

    def test_music_of_two_windows_is_joined_line_by_line(self):
        group = lambda ident, *lines, **more: {'id': ident, 'audioId': 7, 'talkIds': list(lines), 'loop': True, 'volume': 1, **more}
        music = lambda there, mine, written=(), base=(), remove=(): [(g['id'], g['talkIds'], g['volume']) for g in save_all.lay_cues({'bgm': there}, {'bgm': {'set': {g['id']: g for g in mine}, 'base': {g['id']: g for g in base}, 'remove': list(remove)}}, written)['bgm']]
        old = group('a', 1, 2, 3)
        self.assertEqual(music([group('a', 1, 2, 3, 9)], [group('a', 1, 2, 3, 8)], [8], [old]), [('a', [1, 2, 3, 8, 9], 1)], 'both wrote on at the end')
        self.assertEqual(music([group('a', 1, 9, 2, 3)], [group('a', 2, 3, volume=.5)], base=[old]), [('a', [9, 2, 3], .5)], 'shorter and quieter here, longer there')
        self.assertEqual(music([group('a', 1, 2), group('b', 3)], [group('a', 1, 2, 3, volume=.5)], base=[old]), [('a', [1, 2], .5), ('b', [3], 1)], 'a line has one piece of music')
        self.assertEqual(music([], [group('a', 1, 2, 3, 8)], [8], [old]), [], 'taken out there; here somebody only wrote on')
        self.assertEqual(music([], [group('a', 1, 2, 3, volume=.5)], base=[old]), [('a', [1, 2, 3], .5)])
        self.assertEqual(music([group('a', 1, 2, 3, 9), group('b', 5)], [group('c', 2, 3)], remove=['a']), [('b', [5], 1), ('c', [2, 3], 1)])

    def test_folders_changed_on_both_sides_keep_both_changes(self):
        base = {'1:2': {'parentTalkId': 1, 'optionId': 2, 'talkIds': [], 'continuation': {'kind': 'talk', 'talkId': 5}}}
        there = {'1:2': {**base['1:2'], 'talkIds': [9]}}
        self.assertEqual(save_all.lay(there, {'set': {'1:2': {**base['1:2'], 'continuation': {'kind': 'event', 'eventId': 7}}}, 'base': base}), {'1:2': {**there['1:2'], 'continuation': {'kind': 'event', 'eventId': 7}}})

    # ── 配置表 ──
    def test_a_row_changed_in_two_places_keeps_both_changes(self):
        mine = {**ITEM, 'name': '奶油草莓'}
        elsewhere = {**ITEM, 'prize': 9, 'extra': [1]}
        self.write('ItemCfg', {5001: elsewhere, 5002: {**ITEM, 'id': 5002, 'name': '别处改的樱桃'}, 5003: {'id': 5003, 'name': '别处新增'}})
        result = self.save(tables={'ItemCfg': {'set': {'5001': mine}, 'base': {'5001': ITEM}}})
        self.assertTrue(result['ok'], result)
        rows = self.read('ItemCfg')
        self.assertEqual((rows['5001']['name'], rows['5001']['prize'], rows['5001']['extra'], rows['5001']['future']), ('奶油草莓', 9, [1], {'keep': True}))
        self.assertEqual((rows['5002']['name'], rows['5003']['name']), ('别处改的樱桃', '别处新增'))

    def test_the_same_field_changed_twice_keeps_the_last_save(self):
        self.write('ItemCfg', {5001: {**ITEM, 'name': '别处的名字'}})
        self.save(tables={'ItemCfg': {'set': {'5001': {**ITEM, 'name': '窗口里的名字'}}, 'base': {'5001': ITEM}}})
        self.assertEqual(self.read('ItemCfg')['5001']['name'], '窗口里的名字')

    def test_a_field_removed_here_is_removed_and_one_removed_there_stays_removed(self):
        there = {k: v for k, v in ITEM.items() if k != 'desc'}
        self.write('ItemCfg', {5001: there})
        self.save(tables={'ItemCfg': {'set': {'5001': {k: v for k, v in ITEM.items() if k != 'prize'}}, 'base': {'5001': ITEM}}})
        row = self.read('ItemCfg')['5001']
        self.assertNotIn('prize', row)
        self.assertNotIn('desc', row)

    def test_a_row_deleted_elsewhere_but_edited_here_comes_back(self):
        self.write('ItemCfg', {5002: {**ITEM, 'id': 5002}})
        self.save(tables={'ItemCfg': {'set': {'5001': {**ITEM, 'name': '仍在编辑'}}, 'base': {'5001': ITEM}}})
        self.assertEqual(self.read('ItemCfg')['5001']['name'], '仍在编辑')

    def test_an_unreadable_table_stays_as_it_is_and_holds_nothing_back(self):
        broken = '{"1": {"id": 1, "name": "写到一半'
        (self.cfg / 'ShopCfg.json').write_text(broken, encoding='utf-8')
        result = self.save(tables=self.tables_of(ShopCfg={'1': {'id': 1, 'item': [5001, 1]}}, ItemCfg={'5001': {**ITEM, 'name': '照样写入'}}))
        self.assertEqual(self.read('ItemCfg')['5001']['name'], '照样写入')
        self.assertFalse(result['ok'])
        self.assertEqual([f['table'] for f in result['failed']], ['ShopCfg'])
        self.assertEqual((self.cfg / 'ShopCfg.json').read_text(encoding='utf-8'), broken)

    def test_a_locked_file_is_named_and_the_rest_is_written(self):
        replace = api.replace_file

        def locked(source, target, *args, **kwargs):
            if Path(target).name == 'ShopCfg.json':
                raise PermissionError(13, 'Permission denied', str(source), None, str(target))
            return replace(source, target, *args, **kwargs)
        with patch.object(api, 'replace_file', locked):
            result = self.save(tables=self.tables_of(ShopCfg={'1': {'id': 1, 'item': [5001, 1]}}, ItemCfg={'5001': {**ITEM, 'name': '先写这份'}}))
        self.assertEqual([(f['table'], '占用' in f['message']) for f in result['failed']], [('ShopCfg', True)])
        self.assertEqual(self.read('ItemCfg')['5001']['name'], '先写这份')
        self.assertTrue(self.save(tables=self.tables_of(ShopCfg={'1': {'id': 1, 'item': [5001, 1]}}))['ok'])
        self.assertIn('1', self.read('ShopCfg'))

    def test_content_the_checks_dislike_is_written_and_reported(self):
        odd = {'id': 5001, 'name': ['不是文字'], 'prize': '三块', 'icon': 7}
        result = self.save(tables=self.tables_of(ItemCfg={'5001': odd}))
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.read('ItemCfg')['5001']['prize'], '三块')

    def test_removed_rows_go_and_unknown_tables_are_only_named(self):
        result = self.save(tables=self.tables_of(ItemCfg={'remove': ['5002']}, **{'../evil': {'1': {'id': 1}}}))
        self.assertEqual(list(self.read('ItemCfg')), ['5001'])
        self.assertEqual([f['table'] for f in result['failed']], ['../evil'])

    # ── 剧情 ──
    def test_a_line_travels_alone(self):
        before = self.store.revision(self.project)
        result = self.save(open={'revision': before, 'generation': ''}, story=self.story({'talks': {'set': {'901001001': {**LINE, 'content': '改过。'}}, 'base': {'901001001': LINE}}}, before))
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.read('TalkCfg')['901001001'], {**LINE, 'content': '改过。'})
        self.assertEqual(self.read('EvtCfg')['901001'], EVENT)
        self.assertEqual(result['storyRevision'], result['revision'])
        self.assertNotEqual(result['revision'], before)
        self.assertLess(len(json.dumps(result)), 2000, 'the answer to one changed line must stay small')

    def test_a_version_somebody_else_wrote_in_between_is_not_passed_off_as_seen(self):
        for name in ('_apart', '_tables'):  # before our own write, and right after it
            before, real = self.store.revision(self.project), getattr(save_all, name)

            def meanwhile(*given):
                out = real(*given)
                self.write('TalkCfg', {901001001: {**LINE, 'content': '别处改过' + name}, 901001002: NEXT})
                return out
            with patch.object(save_all, name, meanwhile):
                result = self.save(open={'revision': before, 'generation': ''}, tables=self.tables_of(ItemCfg={'5001': {**ITEM, 'name': name}}))
            self.assertTrue(result['ok'], result)
            self.assertNotIn('storyRevision', result)
        before = self.store.revision(self.project)
        self.assertEqual(self.save(open={'revision': before, 'generation': ''}, tables=self.tables_of(ItemCfg={'5001': {**ITEM, 'name': '草莓酱'}}))['storyRevision'], self.store.revision(self.project))

    def test_a_story_changed_elsewhere_is_never_overwritten_unseen(self):
        before = self.store.revision(self.project)
        self.write('TalkCfg', {901001001: {**LINE, 'content': '别处写的。'}, 901001002: NEXT})
        change = {'talks': {'set': {'901001002': {**NEXT, 'content': '窗口写的。'}}, 'base': {'901001002': NEXT}}}
        result = self.save(open={'revision': before, 'generation': ''}, story=self.story(change, before))
        self.assertTrue(result['story']['rebase'])
        self.assertEqual(self.read('TalkCfg')['901001002']['content'], '第二句。', 'the window first reads the new story')
        result = self.save(open={'revision': before, 'generation': ''}, story=self.story(change, before, force=True))
        rows = self.read('TalkCfg')
        self.assertEqual((rows['901001001']['content'], rows['901001002']['content']), ('别处写的。', '窗口写的。'))

    def test_other_tables_moving_on_do_not_hold_the_story_up(self):
        before = self.store.revision(self.project)
        self.save(tables=self.tables_of(ItemCfg={'5001': {**ITEM, 'name': '先存物品'}}))
        result = self.save(open={'revision': before, 'generation': ''}, story=self.story({'events': {'set': {'901001': {**EVENT, 'title': '黄昏'}}, 'base': {'901001': EVENT}}}, before, force=True))
        self.assertTrue(result['ok'], result)
        self.assertEqual((self.read('EvtCfg')['901001']['title'], self.read('EvtCfg')['901001']['future']), ('黄昏', 7))

    def test_story_and_tables_in_one_save(self):
        result = self.save(story=self.story({'talks': {'set': {'901001003': {'id': 901001003, 'content': '新的一句', 'nextTalk': []}, '901001002': {**NEXT, 'nextTalk': [901001003]}}, 'base': {'901001002': NEXT}}}, order=[901001001, 901001002, 901001003]),
                           tables=self.tables_of(ItemCfg={'5001': {**ITEM, 'name': '一起存'}}, **{'@manifest': {'0': {'title': '新标题'}}}))
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.read('TalkCfg')['901001002']['nextTalk'], [901001003])
        self.assertEqual(self.read('ItemCfg')['5001']['name'], '一起存')
        self.assertEqual(json.loads((self.project.path / 'manifest.json').read_text(encoding='utf-8'))['title'], '新标题')

    def test_a_part_nobody_knows_is_refused_instead_of_dropped(self):
        result = self.save(story=self.story({}, future=[1]))
        self.assertFalse(result['ok'])
        self.assertIn('future', result['failed'][0]['message'])

    def test_a_fault_of_the_editor_itself_is_told_in_chinese_and_kept_for_the_log(self):
        fault = TypeError("'NoneType' object is not subscriptable")
        with patch.object(save_all, '_one', side_effect=fault), patch.object(save_all.wording, 'keep') as kept:
            result = self.save(tables={'ItemCfg': {'set': {'5001': {'id': 5001, 'name': '伞'}}}})
        self.assertEqual([(f['table'], f['message']) for f in result['failed']], [('ItemCfg', '“物品”未能保存。详细原因已写入错误日志。')])
        kept.assert_called_with(fault, '保存：ItemCfg')

    def test_numbers_used_elsewhere_meanwhile_get_free_ones(self):
        self.write('TalkCfg', {901001001: LINE, 901001002: NEXT, 901001003: {'id': 901001003, 'content': '别处新增'}})
        answer = save_all.taken(self.store, {'projectId': self.project.id, 'rows': {'TalkCfg': {'901001003': {'id': 901001003, 'content': '窗口新增'}, '901001004': {'id': 901001004}}}}, api)
        self.assertEqual(answer['mappings'], {'TalkCfg': {'901001003': 901001005}})
        with patch.object(save_all, 'live_tables', return_value={'TalkCfg': {'set': {'901001004': {}, '901001005': {}}}}):
            beside = save_all.taken(self.store, {'projectId': self.project.id, 'rows': {'TalkCfg': {'901001003': {'id': 901001003, 'content': '窗口新增'}}}}, api)
        self.assertEqual(beside['mappings'], {'TalkCfg': {'901001003': 901001006}}, 'never the number of another new line of the same window')
        # The window lays its rows on what it has read. The disk may have been renumbered since: a number that is free there by
        # now is still taken in what was read, and so is the first free one behind it.
        older = save_all.taken(self.store, {'projectId': self.project.id, 'rows': {'TalkCfg': {'901001008': {'id': 901001008, 'content': '窗口新增'}}}, 'clash': {'TalkCfg': ['901001008']}, 'used': {'TalkCfg': [901001008, 901001009]}}, api)
        self.assertEqual(older['mappings'], {'TalkCfg': {'901001008': 901001010}})
        same = save_all.taken(self.store, {'projectId': self.project.id, 'rows': {'TalkCfg': {'901001003': {'id': 901001003, 'content': '别处新增'}}}}, api)
        self.assertEqual(same['mappings'], {}, 'the row this window wrote itself is no clash')
        # Two windows may have written the same words. A window says which rows are the same when their content is.
        for equal, wanted in (({}, {'TalkCfg': {'901001003': 901001004}}), ({'TalkCfg': ['901001003']}, {})):
            self.assertEqual(save_all.taken(self.store, {'projectId': self.project.id, 'equal': equal, 'rows': {'TalkCfg': {'901001003': {'id': 901001003, 'content': '别处新增'}}}}, api)['mappings'], wanted)

    def test_two_windows_counting_on_in_one_list_keep_both_rows(self):
        talk = lambda ident, text, follow=(): {'id': ident, 'role': 3, 'content': text, 'next': list(follow), 'cond': [], 'effect': []}
        head = talk(1001001, '在吗')
        self.write('PhoneMsgCfg', {1001001: head})
        first = {'set': {'1001001': talk(1001001, '在吗', [1001002]), '1001002': talk(1001002, '另一窗口写的')}, 'base': {'1001001': head}}
        self.assertTrue(self.save(tables={'PhoneMsgCfg': first})['ok'])
        self.assertNotIn('moved', self.save(tables={'PhoneMsgCfg': first}), 'the same save once more, after an answer that got lost')
        later = {'set': {'1001001': talk(1001001, '在吗', [1001002]), '1001002': talk(1001002, '这个窗口写的', [1001003]), '1001003': talk(1001003, '第二条')}, 'base': {'1001001': head}}
        got = self.save(tables={'PhoneMsgCfg': later, 'ActionCfg': {'set': {'7001': {'id': 7001, 'name': '看手机', 'effect': [[40, 1, 1001002]]}}, 'base': {}}})
        rows = self.read('PhoneMsgCfg')
        self.assertEqual(got['moved'], {'PhoneMsgCfg': {'1001002': 1001004}}, got)
        self.assertEqual((rows['1001002']['content'], rows['1001004']['content'], rows['1001004']['id'], rows['1001004']['next'], rows['1001003']['content']), ('另一窗口写的', '这个窗口写的', 1001004, [1001003], '第二条'))
        self.assertEqual(rows['1001003']['next'], [1001002], 'what the other window went on with follows, nothing drops out of the conversation')
        self.assertEqual(rows['1001001']['next'], [1001004], 'what this window links to its own message follows')
        self.assertTrue(any('别处同时新增' in n['message'] for n in got['notes']))

    def test_the_same_words_in_two_windows_are_two_rows(self):
        row = {'id': 993000101, 'content': '哈哈', 'role': 3}
        for window, number in (('window-1', None), ('window-2', 993000102), ('window-2', None)):  # the last one: an answer got lost, the same save comes again
            got = self.save(window=window, tables={'KZoneCommentCfg': {'set': {str(number if number and window == 'gone' else 993000101): row}, 'base': {}}} if number or window == 'window-1' else {'KZoneCommentCfg': {'set': {'993000102': {**row, 'id': 993000102}}, 'base': {}}})
            self.assertEqual(got.get('moved'), {'KZoneCommentCfg': {'993000101': number}} if number else None, window)
        self.assertEqual({k: v['content'] for k, v in self.read('KZoneCommentCfg').items()}, {'993000101': '哈哈', '993000102': '哈哈'})

    def test_storylines_and_outlines_made_at_the_same_time_are_all_kept(self):
        side = lambda name: json.loads((self.project.path / 'StudentAgeStudio' / name).read_text(encoding='utf-8'))
        for name in ('甲', '乙'):  # both windows count on from the same list
            got = self.save(tables={'EventFolderCfg': {'set': {'1': {'id': 1, 'name': name, 'order': 1, 'events': [int(901001)]}}, 'base': {}},
                                    'StoryOutlineCfg': {'set': {'1': {'id': 1, 'title': name, 'state': '草稿', 'events': [{'key': 'a', 'title': name}]}}, 'base': {}},
                                    'EventNoteCfg': {'set': {'901001': {'id': 901001, 'state' if name == '甲' else 'note': 'doing'}}, 'base': {}}})
        self.assertEqual(got['moved'], {'EventFolderCfg': {'1': 2}, 'StoryOutlineCfg': {'1': 2}}, got)
        self.assertEqual(([v['name'] for v in side('event-folders.json').values()], [v['title'] for v in side('outlines.json').values()]), (['甲', '乙'], ['甲', '乙']))
        self.assertEqual([v['events'] for v in side('event-folders.json').values()], [[], [901001]], 'an event belongs to the storyline it was put into last')
        self.assertEqual(side('event-notes.json'), {'901001': {'state': 'doing', 'note': 'doing'}}, 'one row for each event: both halves stay')
        self.assertFalse(any('Cfg' in n['message'] for n in got['notes']), got['notes'])

    def test_events_put_into_one_storyline_by_two_windows_stay_together(self):
        folder = lambda *events: {'id': 1, 'name': '线', 'order': 1, 'events': list(events)}
        self.save(tables={'EventFolderCfg': {'set': {'1': folder(5, 6)}, 'base': {}}})
        self.save(tables={'EventFolderCfg': {'set': {'1': folder(5, 6, 7)}, 'base': {'1': folder(5, 6)}}})
        self.save(tables={'EventFolderCfg': {'set': {'1': folder(6, 8)}, 'base': {'1': folder(5, 6)}}})
        self.assertEqual(set(json.loads((self.project.path / 'StudentAgeStudio/event-folders.json').read_text(encoding='utf-8'))['1']['events']), {6, 7, 8})

    def test_comments_added_to_one_post_by_two_windows_stay_attached(self):
        post = lambda *comments: {'id': 9930001, 'content': '日志', 'role': 3, 'comments': [[c] for c in comments]}
        self.write('KZoneContentCfg', {9930001: post(993000101, 993000102)})
        self.write('KZoneCommentCfg', {i: {'id': i, 'content': str(i), 'roles': [4]} for i in (993000101, 993000102, 993000103, 993000104)})
        self.save(tables={'KZoneContentCfg': {'set': {'9930001': post(993000101, 993000102)}, 'base': {'9930001': post(993000101)}}})
        self.save(tables={'KZoneContentCfg': {'set': {'9930001': post(993000102, 993000103)}, 'base': {'9930001': post(993000102)}}})
        self.assertEqual(sorted(c[0] for c in self.read('KZoneContentCfg')['9930001']['comments']), [993000101, 993000102, 993000103])

    def test_what_was_added_after_the_last_line_elsewhere_is_not_cut_off_by_the_automatic_ending(self):
        last = lambda **more: {'id': 901001002, 'content': '第二句。', 'nextTalk': [], 'option': [], **more}
        for there, mine, result in ((last(option=[90100101]), last(option=[1]), ([90100101], [])), (last(nextTalk=[901001003]), last(option=[1]), ([], [901001003])),
                                    (last(option=[90100101]), last(option=[90100102]), ([90100101, 90100102], [])), (last(content='别处改字'), last(option=[1]), ([1], []))):
            row = save_all.merged(last(), mine, there)
            self.assertEqual((sorted(row['option']), row['nextTalk']), result)

    def test_an_outline_follows_an_event_that_gets_another_number(self):
        self.save(tables={'StoryOutlineCfg': {'set': {'1': {'id': 1, 'title': '纲', 'state': '草稿', 'events': [{'key': 'a', 'title': '一', 'link': 901001, 'after': [901001, 'b'], 'after_option': 90100101, 'condition': [[3, 1, 901001]]}]}}, 'base': {}}})
        got = self.save(story={'force': True, 'rows': {'events': {'set': {'901009': {'id': 901009, 'title': '换号', 'talkId': [], 'condition': [], 'effect': []}}, 'remove': ['901001']}}, 'idMappings': {'EvtCfg': {'901001': 901009}, 'OptionCfg': {'90100101': 90100901}}})
        self.assertTrue(got['ok'], got)
        one = json.loads((self.project.path / 'StudentAgeStudio/outlines.json').read_text(encoding='utf-8'))['1']['events'][0]
        self.assertEqual((one['link'], one['after'], one['after_option'], one['condition']), (901009, [901009, 'b'], 90100901, [[3, 1, 901009]]))

    def test_comments_go_with_a_post_that_gets_another_number(self):
        post = lambda ident, text: {'id': ident, 'content': text, 'role': 3}
        self.write('KZoneContentCfg', {9930001: post(9930001, '另一窗口的日志')})
        self.write('KZoneCommentCfg', {993000101: {'id': 993000101, 'content': '另一窗口的评论', 'role': 4}})
        got = self.save(tables={'KZoneCommentCfg': {'set': {'993000101': {'id': 993000101, 'content': '评论', 'role': 5}}, 'base': {}}, 'KZoneContentCfg': {'set': {'9930001': post(9930001, '这个窗口的日志')}, 'base': {}}})
        self.assertEqual(got['moved'], {'KZoneContentCfg': {'9930001': 9930002}, 'KZoneCommentCfg': {'993000101': 993000201}}, got)
        self.assertEqual({k: v['content'] for k, v in self.read('KZoneCommentCfg').items()}, {'993000101': '另一窗口的评论', '993000201': '评论'})
        self.assertEqual({k: v['content'] for k, v in self.read('KZoneContentCfg').items()}, {'9930001': '另一窗口的日志', '9930002': '这个窗口的日志'})

    def test_a_save_whose_answer_was_lost_can_be_recognised(self):
        row = {'id': 901001003, 'content': '新的一句', 'nextTalk': []}
        self.assertTrue(self.save(story=self.story({'talks': {'set': {'901001003': row}}}, id='save-7'))['ok'])
        self.assertIn('save-7', [s.get('id') for s in save_all.taken(self.store, {'projectId': self.project.id, 'rows': {}}, api)['saves']])

    # ── 草稿 ──
    def test_drafts_of_two_windows_never_erase_each_other(self):
        keep = lambda window, data, **more: save_all.keep_draft(self.store, {'projectId': self.project.id, 'window': window, 'data': data, **more}, api)
        texts = lambda window: [d['data']['text'] for d in save_all.draft(self.store, self.project.id, api, window)['drafts']]
        keep('window-1', {'text': '一'})
        keep('window-2', {'text': '二'})
        self.assertEqual(texts('window-1'), ['一'], 'a window that is still open keeps its work to itself')
        self.assertEqual(save_all.draft(self.store, self.project.id, api, 'window-1')['otherWindows'], 1)
        save_all.HERE.seen.clear()  # both windows are gone
        self.assertEqual(sorted(texts('window-3')), ['一', '二'])
        keep('window-3', {'text': '一二'}, absorbed=['window-1', 'window-2'])
        save_all.HERE.seen.clear()
        self.assertEqual(texts('window-4'), ['一二'])
        keep('window-4', None, absorbed=['window-3'])
        self.assertEqual(texts('window-5'), [])

    def test_a_draft_survives_when_the_user_folder_cannot_be_written(self):
        blocked = save_all._folders()[0]
        blocked.parent.mkdir(parents=True, exist_ok=True)
        blocked.write_text('a file where the folder should be')
        with patch.object(save_all, '_folders', lambda: [blocked, self.root / 'Elsewhere']):
            save_all.keep_draft(self.store, {'projectId': self.project.id, 'window': 'window-1', 'data': {'text': '还在'}}, api)
            save_all.HERE.seen.clear()
            self.assertEqual([d['data']['text'] for d in save_all.draft(self.store, self.project.id, api, 'window-2')['drafts']], ['还在'])

    def test_unsaved_rows_are_seen_by_lists_and_checks_but_never_written(self):
        save_all.keep_draft(self.store, {'projectId': self.project.id, 'window': 'window-1', 'data': {'tables': {'ItemCfg': {'set': {'5009': {'id': 5009, 'name': '未保存'}}, 'remove': ['5002']}}, 'story': {'rows': {'events': {'set': {'901002': {'id': 901002, 'title': '新事件'}}}}}}}, api)
        self.assertEqual(sorted(save_all.live(self.project, 'ItemCfg', self.read('ItemCfg'), api)), ['5001', '5009'])
        self.assertEqual(sorted(save_all.live(self.project, 'EvtCfg', self.read('EvtCfg'), api)), ['901001', '901002'])
        self.assertEqual(sorted(self.read('ItemCfg')), ['5001', '5002'])


if __name__ == '__main__':
    unittest.main()
