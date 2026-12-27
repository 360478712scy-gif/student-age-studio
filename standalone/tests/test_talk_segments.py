"""Differential and fault checks for immutable disk pages in disposable Mods."""
import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server as b
from talk_segments import SegmentError, packed_rows, strict_rows


class RecordTests(unittest.TestCase):
    def test_values_utf8_and_nested_boundaries(self):
        raw = b'\xef\xbb\xbf' + '{\r\n "1": {"id":1, "content":"中文😀}\\\"\\\\\\n", "future":[{"x":1.234567890123456789e+09,"big":9007199254740993}]}\r\n}'.encode()
        output = strict_rows(raw)['1']
        self.assertEqual(output['future'][0], {'x': 1234567890.1234567, 'big': 9007199254740993})
        self.assertEqual(json.loads(raw)['1'], output)
        kept = {}
        packed_rows({'1': output}, kept.__setitem__)
        self.assertIn(b'9007199254740993', kept['1'])
        self.assertEqual(json.loads(kept['1']), output)

    def test_reject_ambiguous_or_damaged_source(self):
        cases = ['{"1":{"id":1},"1":{"id":1}}', '{"1":{"id":1,"x":1,"x":2}}',
                 '{"1":{"id":2}}', '{"1":{"id":true}}', '{"01":{"id":1}}',
                 '{"1":{"id":1},}', '{"1":', '{} garbage', '[]', '{"1":{"id":1,"x":NaN}}']
        for raw in cases:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                strict_rows(raw.encode())
        self.assertEqual(strict_rows(b'{}'), {})


class SegmentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        env = patch.dict(os.environ, {'STUDIO_CACHE_ROOT': str(self.root / 'Cache'),
                                     'STUDIO_USER_DATA_ROOT': str(self.root / 'User')})
        env.start()
        self.addCleanup(env.stop)
        self.store = b.StudioStore(self.root/'Mods', self.root/'Workshop', self.root/'Game',
                                   asset_settings_path=self.root/'assets.json')
        self.ident = self.store.create('Segment differential')['id']
        self.project = self.store.project(self.ident)
        self.cfg = self.project.path/'Cfgs/zh-cn'
        self.talks = {str(i): {'id': i, 'content': '中文😀' * 100,
                               'nextTalk': [i+1] if i < 199 else [], 'future': {'keep': [i]}}
                      for i in range(1, 201)}
        self.talks['199']['nextTalk'] = [1]  # cycle
        self.events = {'7': {'id': 7, 'talkId': [1]}, '8': {'id': 8, 'talkId': [80]},
                       '9': {'id': 9, 'talkId': [999]}}
        self.write('TalkCfg', self.talks)
        self.write('EvtCfg', self.events)
        self.write('KZoneProfileCfg', {'3': {'id': 3, 'font': 9}})
        state = self.project.path/'StudentAgeStudio/editor-state.json'
        state.parent.mkdir(exist_ok=True)
        state.write_bytes(b.json_bytes({'talkOwners': {'200': [7]}}))
        self.before = {p.relative_to(self.project.path).as_posix(): p.read_bytes()
                       for p in self.project.path.rglob('*') if p.is_file()}

    def write(self, name, rows):
        (self.cfg/(name+'.json')).write_bytes(b.json_bytes(rows))

    def open(self):
        descriptor = self.store.talk_segments.open(self.ident)
        token = descriptor['segmentedTalks']['generation']
        return descriptor, self.store.talk_segments.get(self.ident, token)

    def assert_source_unchanged(self):
        self.assertEqual(self.before, {p.relative_to(self.project.path).as_posix(): p.read_bytes()
                                      for p in self.project.path.rglob('*') if p.is_file()})

    def test_full_differential_and_warm_seek(self):
        descriptor, gen = self.open()
        self.assertNotIn('talks', descriptor)
        rows = {}
        keys = descriptor['segmentedTalks']['ids']
        for start in range(0, len(keys), 100):
            rows.update({key: json.loads(value) for key, value in gen.page(keys[start:start+100])['rows']})
        self.assertEqual(rows, self.store.load(self.ident)['talks'])
        with patch.object(self.store, 'load', side_effect=AssertionError('warm full load')):
            again = self.store.talk_segments.open(self.ident)
            page = gen.page(['1'])
        self.assertEqual(again['segmentedTalks']['generation'], gen.generation)
        self.assertEqual(page['parsedRows'], 1)
        self.assertLess(page['readBytes'], (self.cfg/'TalkCfg.json').stat().st_size // 100)
        self.assertIn('200', descriptor['segmentedTalks']['eventIds']['7'])
        self.assertIn('1', descriptor['segmentedTalks']['eventIds']['8'])
        self.assertEqual(descriptor['segmentedTalks']['eventIds']['9'], [])
        self.assert_source_unchanged()

    def test_http_cache_failure_falls_back_to_existing_indexed_table(self):
        import threading
        import urllib.request
        import urllib.parse
        host = b.StudioServer(('127.0.0.1', 0), self.store)
        worker = threading.Thread(target=host.serve_forever, daemon=True)
        worker.start()
        try:
            with patch('playback_repair.repair'), patch.object(self.store.talk_segments, 'open', side_effect=OSError('cache unavailable')):
                url = host.origin+'/api/project?'+urllib.parse.urlencode({'id': self.ident, 'talkStorage': 'segmented'})
                request = urllib.request.Request(url, headers={'X-Studio-Token':host.token})
                with urllib.request.urlopen(request) as response:
                    data = json.load(response)
            self.assertNotIn('segmentedTalks', data)
            self.assertEqual({key:json.loads(text) for key,text in data['indexedTalks']['rows']}, self.talks)
            self.assertFalse(data.get('warnings'), '作者对此无能为力，只记入日志')
            self.assert_source_unchanged()
        finally:
            host.shutdown()
            host.server_close()
            host.media_warmup.close()
            worker.join(timeout=5)

    def test_null_optional_fields_preserve_real_mod_rows(self):
        self.talks['1'].update(roleIds=None, content=None, roleName=None)
        self.write('TalkCfg', self.talks)
        _, gen = self.open()
        self.assertEqual(json.loads(gen.page(['1'])['rows'][0][1]), self.talks['1'])
        self.assertEqual(gen.packed()['summaries']['1']['excerpt'], '')
        self.assertFalse(gen.packed()['summaries']['1']['hasText'])

    def test_search_paging_and_missing_distinct_from_empty(self):
        _, gen = self.open()
        first = gen.search('中文')
        self.assertEqual(len(first['ids']), 100)
        second = gen.search('中文', first['nextOffset'])
        self.assertEqual(len(second['ids']), 100)
        self.assertIsNone(second['nextOffset'])
        with self.assertRaises(SegmentError):
            gen.page(['999'])
        self.assertEqual(gen.page([])['rows'], [])

    def test_external_same_size_and_restored_mtime(self):
        _, gen = self.open()
        path = self.cfg/'TalkCfg.json'
        stat = path.stat()
        path.write_bytes(path.read_bytes().replace('中文'.encode(), '变化'.encode()))
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(json.loads(gen.page(['1'])['rows'][0][1]),self.talks['1'])
        changed=path.read_bytes()
        with self.assertRaises(b.ApiError) as error:
            self.store.save({'projectId':self.ident,'revision':gen.identity['revision'],
                             'talkGeneration':gen.generation,'talkPatch':{'version':1,'upsert':{'1':{**self.talks['1'],'content':'草稿'}},'deleted':[]}})
        self.assertEqual(error.exception.status,409)
        self.assertEqual(path.read_bytes(),changed)
        _, rebuilt = self.open()
        self.assertNotEqual(rebuilt.generation, gen.generation)

    def test_a_window_left_alone_can_still_read_its_lines(self):
        _, first = self.open()
        for turn in range(10):  # the assistant or another window writes and reads again and again
            self.events['7']['title'] = f'第 {turn} 次'
            self.write('EvtCfg', self.events)
            self.open()
        kept = self.store.talk_segments.get(self.ident, first.generation)
        self.assertEqual(json.loads(kept.page(['1'])['rows'][0][1]), self.talks['1'])
        self.assertTrue(kept.resting, 'only the lines on disk are kept, not the whole story in memory')
        self.assertEqual(sum(not g.resting for g in self.store.talk_segments.generations.values()), 6)
        with patch('talk_segments.RESTING', 0):
            self.write('EvtCfg', {**self.events, '7': {**self.events['7'], 'title': '再写'}})
            self.open()
        self.assertEqual(len(self.store.talk_segments.generations), 6)

    def test_relation_change_and_atomic_replace_invalidate(self):
        _, gen = self.open()
        self.events['7']['talkId'] = [200]
        temporary = self.cfg/'event.tmp'
        temporary.write_bytes(b.json_bytes(self.events))
        temporary.replace(self.cfg/'EvtCfg.json')
        self.assertEqual(json.loads(gen.page(['1'])['rows'][0][1]),self.talks['1'])
        fresh,_=self.open()
        self.assertEqual(fresh['events']['7']['talkId'],[200])

    def test_cache_tamper_or_removal_cannot_be_empty_success(self):
        _, gen = self.open()
        path = gen.path/'records.json'
        path.write_bytes(path.read_bytes().replace('中文'.encode(), '损坏'.encode()))
        with self.assertRaises(SegmentError):
            gen.page(['1'])
        path.unlink()
        with self.assertRaises(OSError):
            gen.page(['1'])
        self.assert_source_unchanged()

    def test_build_failure_never_publishes_generation(self):
        with patch('talk_segments.os.rename', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.open()
        self.assertEqual(self.store.talk_segments.generations, {})
        self.assertEqual(list((self.root/'Cache/TalkSegments/v1').iterdir()), [])
        self.assert_source_unchanged()

    def test_build_concurrent_edit_rejected(self):
        original = self.store.load
        def changed(ident, original_events=(), **more):
            data = original(ident, original_events, **more)
            self.write('EvtCfg', {})
            return data
        with patch.object(self.store, 'load', side_effect=changed), self.assertRaises(b.ApiError):
            self.open()
        self.assertFalse(self.store.talk_segments.generations)

    def test_a_file_with_a_slip_is_read_in_pages_too(self):
        """Other tools leave line breaks inside texts, doubled numbers and trailing commas behind. The game reads such a file, and so
        does the tolerant loader: what it says is cut into pages like any other table, and the file stays as it is."""
        path = self.cfg/'TalkCfg.json'
        for text in ('{"1":{"id":1,"content":"旧"},"1":{"id":1,"content":"新"}}', '{"1":{"id":1,"content":"第一行\n第二行\t末"}}', '{"1":{"id":1,"content":"多一个逗号"},}'):
            path.write_text(text, encoding='utf-8')
            raw = path.read_bytes()
            _, gen = self.open()
            row = json.loads(gen.page(['1'])['rows'][0][1])
            self.assertEqual(row['content'], b.read_json(path, {})['1']['content'])
            self.assertEqual(path.read_bytes(), raw)

    def test_partial_save_matches_full_oracle_and_preserves_other_tables(self):
        descriptor, gen = self.open()
        row = json.loads(gen.page(['5'])['rows'][0][1])
        row['content'] = '只改已加载句'
        result = self.store.save({'projectId': self.ident, 'revision': descriptor['revision'],
                                  'talkGeneration': gen.generation,
                                  'talkPatch': {'version': 1, 'upsert': {'5': row}, 'deleted': []}})
        expected = copy.deepcopy(self.talks)
        expected['5'] = row
        self.assertEqual(b.read_json(self.cfg/'TalkCfg.json'), expected)
        self.assertEqual((self.cfg/'KZoneProfileCfg.json').read_bytes(), self.before['Cfgs/zh-cn/KZoneProfileCfg.json'])
        self.assertEqual((Path(result['backup'])/'Cfgs/zh-cn/TalkCfg.json').read_bytes(), self.before['Cfgs/zh-cn/TalkCfg.json'])
        self.assertTrue(result['talkGenerationAdvanced'])
        self.assertEqual(json.loads(gen.page(['5'])['rows'][0][1]), self.talks['5'])
        self.assertEqual(gen.page(['6'])['revision'], result['revision'])
        _, new_generation = self.open()
        self.assertNotEqual(gen.generation, new_generation.generation)
        self.assertEqual(json.loads(new_generation.page(['5'])['rows'][0][1]), row)

    def test_partial_full_table_save_is_rejected(self):
        descriptor, gen = self.open()
        with self.assertRaises(b.ApiError):
            self.store.save({'projectId': self.ident, 'revision': descriptor['revision'],
                             'talkGeneration': gen.generation, 'talks': {'1': self.talks['1']}})
        self.assert_source_unchanged()

    def test_event_then_screen_effect_save_keeps_generation_and_original_pages(self):
        descriptor, gen = self.open()
        entries, packed = gen.entries, gen.packed()
        events = {**self.events, '10': {'id': 10, 'talkId': []}}
        row = json.loads(gen.page(['5'])['rows'][0][1]); row['screenEffect'] = [4009]
        with patch.object(self.store, 'load', side_effect=AssertionError('save must not reload generation')):
            first = self.store.save({'projectId': self.ident, 'revision': descriptor['revision'],
                                     'talkGeneration': gen.generation, 'events': events})
            second = self.store.save({'projectId': self.ident, 'revision': first['revision'],
                                      'talkGeneration': gen.generation,
                                      'talkPatch': {'version': 1, 'upsert': {'5': row}, 'deleted': []}})
        self.assertTrue(first['talkGenerationAdvanced'] and second['talkGenerationAdvanced'])
        self.assertIs(gen.entries, entries); self.assertIs(gen.packed(), packed)
        self.assertEqual(json.loads(gen.page(['5'])['rows'][0][1]), self.talks['5'])
        self.assertEqual(gen.page(['6'])['revision'], second['revision'])
        actual = b.read_json(self.cfg / 'TalkCfg.json')
        self.assertEqual(actual['5'], row)
        self.assertEqual(actual['6'], self.talks['6'])
        self.assertIn('10', b.read_json(self.cfg / 'EvtCfg.json'))
        self.assertEqual((self.cfg / 'KZoneProfileCfg.json').read_bytes(), self.before['Cfgs/zh-cn/KZoneProfileCfg.json'])

    def test_other_table_save_with_active_generation_does_not_rebuild_or_read_talks(self):
        self.write('ItemCfg', {'10': {'id': 10, 'name': '旧名称'}})
        descriptor, gen = self.open()
        entries, packed = gen.entries, gen.packed()
        context = self.store.talk_segments.request_context
        context.token = gen.generation
        self.addCleanup(delattr, context, 'token')
        with (patch.object(self.store, 'load', side_effect=AssertionError('feature save must not reload generation')),
              patch.object(b, 'read_json', wraps=b.read_json) as read):
            result = self.store.table_save({'projectId': self.ident, 'revision': descriptor['revision'],
                                           'name': 'ItemCfg', 'scope': 'local', 'rows': {'10': {'id': 10, 'name': '新名称'}}})
        self.assertFalse(any(Path(call.args[0]).name == 'TalkCfg.json' for call in read.call_args_list))
        self.assertIs(gen.entries, entries); self.assertIs(gen.packed(), packed)
        self.assertEqual(gen.page(['5'])['revision'], result['revision'])
        self.assertEqual(json.loads(gen.page(['5'])['rows'][0][1]), self.talks['5'])
        self.assertEqual((self.cfg / 'TalkCfg.json').read_bytes(), self.before['Cfgs/zh-cn/TalkCfg.json'])

    def test_original_override_keeps_hidden_rows(self):
        import original_mode
        base = {'1': {'id': 1, 'content': '原版'}, '400': {'id': 400, 'content': '原版未覆盖'}}
        with patch.object(self.store, 'catalog', return_value={'tables': {'TalkCfg': base}}), original_mode.scope(self.ident):
            descriptor, gen = self.open()
            expected = self.store.load(self.ident)['talks']
            got = {}
            for key in descriptor['segmentedTalks']['ids']:
                got.update({k: json.loads(v) for k, v in gen.page([key])['rows']})
            self.assertEqual(got, expected)
        self.assert_source_unchanged()


class PackedRowTest(unittest.TestCase):
    def test_packed_rows_restore_every_field(self):
        rows = {str(i): {'id': i, 'content': ' t' * 60 if i != 5 else ' ', 'bg': 0 if i % 3 else 7, 'nextTalk': [i + 1] if i % 2 else [],
                         'flag': False if i % 2 else 0, 'roles': [], **({'extra': None} if i == 4 else {})} for i in range(1, 9)}
        before, kept = copy.deepcopy(rows), {}
        packed = packed_rows(rows, kept.__setitem__)
        self.assertEqual(rows, before)
        for key, row in rows.items():
            item = packed['summaries'][key]
            fields = packed['fieldSets'][item['fieldSet']]
            self.assertEqual(fields, list(row))
            restored = {f: item['record'][f] if f in item['record'] else packed['recordDefaults'][f] for f in fields if f != 'content'}
            self.assertEqual(json.dumps(restored), json.dumps({f: v for f, v in row.items() if f != 'content'}))  # 0 and false stay apart
            self.assertEqual(item['record']['id'], row['id'])
            self.assertEqual((item['excerpt'], item['hasText']), (row['content'][:80], bool(row['content'].strip())))
            self.assertEqual(json.loads(kept[key]), row)


if __name__ == '__main__':
    unittest.main()
