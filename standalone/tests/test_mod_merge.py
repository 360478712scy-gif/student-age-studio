"""Merging mods: sources untouched, conflicts reported and resolved by choice, paths remapped."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server as b
import mod_merge


class ModMergeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        env = patch.dict(os.environ, {'STUDIO_CACHE_ROOT': str(self.root / 'Cache'), 'STUDIO_USER_DATA_ROOT': str(self.root / 'User')}); env.start(); self.addCleanup(env.stop)
        (self.root / 'Game').mkdir()
        self.store = b.StudioStore(self.root / 'Mods', self.root / 'Workshop', self.root / 'Game', asset_settings_path=self.root / 'assets.json')
        self.a = self.store.project(self.store.create('甲')['id']); self.b = self.store.project(self.store.create('乙')['id'])
        self.write(self.a, 'PersonCfg', {'3': {'id': 3, 'name': '小红', 'url': ['Mods/' + self.a.package + '/Textures/Role/hong.png']}, '4': {'id': 4, 'name': '甲独有'}})
        self.write(self.b, 'PersonCfg', {'3': {'id': 3, 'name': '小红（乙版）', 'url': ['Mods/' + self.b.package + '/Textures/Role/hong.png']}, '5': {'id': 5, 'name': '乙独有'}})
        self.write(self.a, 'EvtCfg', {'1500000': {'id': 1500000, 'title': '甲事件', 'talkId': [1500000001]}})
        self.write(self.b, 'EvtCfg', {'1500000': {'id': 1500000, 'title': '甲事件', 'talkId': [1500000001]}, '1600000': {'id': 1600000, 'title': '乙事件', 'talkId': []}})
        (self.a.path / 'Textures/Role/hong.png').write_bytes(b'AAA'); (self.b.path / 'Textures/Role/hong.png').write_bytes(b'BBBB')
        (self.a.path / 'Textures/Bg/only-a.png').write_bytes(b'bg')
        (self.a.path / 'StudentAgeStudio').mkdir(exist_ok=True); (self.b.path / 'StudentAgeStudio').mkdir(exist_ok=True)
        (self.a.path / 'StudentAgeStudio/editor-state.json').write_bytes(b.json_bytes({'order': [1500000001], 'premises': {'1': {'id': 1, 'name': '甲前提', 'talkId': 1500000001}}}))
        (self.b.path / 'StudentAgeStudio/editor-state.json').write_bytes(b.json_bytes({'order': [1600000001], 'premises': {'1': {'id': 1, 'name': '乙前提', 'talkId': 1600000001}}}))
        self.snapshot = {p: p.read_bytes() for proj in (self.a, self.b) for p in proj.path.rglob('*') if p.is_file()}

    def write(self, project, name, rows):
        (project.path / 'Cfgs/zh-cn' / (name + '.json')).write_bytes(b.json_bytes(rows))

    def test_preview_reports_person_record_and_file_conflicts_only_where_content_differs(self):
        report = mod_merge.preview(self.store, [self.a.id, self.b.id])
        kinds = {(c['kind'], c['table'], c['id']) for c in report['conflicts']}
        self.assertEqual(kinds, {('person', 'PersonCfg', '3'), ('file', '', 'Textures/Role/hong.png')})  # identical event 1500000 is not a conflict
        person = next(c for c in report['conflicts'] if c['kind'] == 'person')
        self.assertEqual([o['name'] for o in person['options']], ['小红', '小红（乙版）'])
        with self.assertRaises(b.ApiError): mod_merge.preview(self.store, [self.a.id])

    def test_sounds_dialogues_outside_events_and_message_titles_of_every_mod_stay(self):
        side = lambda project, name, value: (project.path / 'StudentAgeStudio' / name).write_bytes(b.json_bytes(value))
        for project, talk, person in ((self.a, 1500000001, '甲'), (self.b, 1600000001, '乙')):
            side(project, 'audio-cues.json', {'version': 1, 'sfx': {str(talk): [{'audioId': 42, 'time': 0}]}, 'bgm': [{'id': 'g', 'audioId': 42, 'talkIds': sorted({1500000001, talk})}]})
            side(project, 'message-state.json', {'titles': {str(talk): person}})
            side(project, 'editor-state.json', {'externalDialogueIds': [talk], 'externalDialogueFolders': {person: {'talkIds': [talk]}}, 'assetAssociations': {'cg': {str(talk): {'personIds': [3]}}}})
        merged = self.store.project(mod_merge.merge(self.store, [self.a.id, self.b.id], {}, '合并')['id'])
        read = lambda name: json.loads((merged.path / 'StudentAgeStudio' / name).read_text(encoding='utf-8'))
        cues, state = read('audio-cues.json'), read('editor-state.json')
        self.assertEqual(set(cues['sfx']), {'1500000001', '1600000001'})
        self.assertEqual([(g['id'], g['talkIds']) for g in cues['bgm']], [('g', [1500000001]), ('g-2', [1600000001])], 'a line keeps one range of music')
        self.assertEqual(read('message-state.json')['titles'], {'1500000001': '甲', '1600000001': '乙'})
        self.assertEqual((state['externalDialogueIds'], set(state['externalDialogueFolders']), len(state['assetAssociations']['cg'])), ([1500000001, 1600000001], {'甲', '乙'}, 2))

    def test_what_is_kept_beside_a_record_comes_from_the_mod_whose_record_is_taken(self):
        side = lambda project, name, value: (project.path / 'StudentAgeStudio' / name).write_bytes(b.json_bytes(value))
        line = lambda text: {'1500000001': {'id': 1500000001, 'content': text}, '1500000002': {'id': 1500000002, 'content': '同一句'}}
        option = lambda to: {'150000001': {'id': 150000001, 'content': '去', 'talkId': [to]}}
        folder = {'1': {'id': 1, 'name': '主线', 'order': 1, 'events': [1500000]}}
        for project, name, to in ((self.a, '甲', 1500000002), (self.b, '乙', 1500000003)):
            self.write(project, 'EvtCfg', {'1500000': {'id': 1500000, 'title': name, 'talkId': [1500000001]}})
            self.write(project, 'TalkCfg', line(name))
            self.write(project, 'OptionCfg', option(to))
            side(project, 'event-notes.json', {'1500000': {'note': name}})
            side(project, 'character-outfits.json', {'3': {'1': {'name': name}}})
            side(project, 'audio-cues.json', {'version': 1, 'sfx': {'1500000002': [name], **({'1500000001': ['甲']} if name == '甲' else {})}, 'bgm': [{'id': name, 'audioId': 1, 'talkIds': [1500000001, 1500000002]}]})
            side(project, 'editor-state.json', {'branchFolders': {'1500000001:150000001': {'talkIds': [to]}}})
            side(project, 'event-folders.json', folder)
            side(project, 'outlines.json', {'1': {'id': 1, 'title': '大纲', 'order': 1, 'events': []}})
        manifest = b.read_json(self.b.path / 'manifest.json', {})
        (self.b.path / 'manifest.json').write_bytes(b.json_bytes({**manifest, 'dependencies': [self.a.package, 'other']}))
        chosen = {f'{kind}:{table}:{key}': self.b.id for kind, table, key in (('record', 'EvtCfg', '1500000'), ('record', 'TalkCfg', '1500000001'), ('record', 'OptionCfg', '150000001'), ('person', 'PersonCfg', '3'))}
        merged = self.store.project(mod_merge.merge(self.store, [self.a.id, self.b.id], chosen, '合并')['id'])
        read = lambda name: json.loads((merged.path / 'StudentAgeStudio' / name).read_text(encoding='utf-8'))
        self.assertEqual((read('event-notes.json'), read('character-outfits.json')), ({'1500000': {'note': '乙'}}, {'3': {'1': {'name': '乙'}}}))
        cues = read('audio-cues.json')
        self.assertEqual((cues['sfx'], [(g['id'], g['talkIds']) for g in cues['bgm']]), ({'1500000002': ['甲']}, [('甲', [1500000002]), ('乙', [1500000001])]))
        self.assertEqual(read('editor-state.json')['branchFolders'], {'1500000001:150000001': {'talkIds': [1500000003]}})
        self.assertEqual((read('event-folders.json'), len(read('outlines.json'))), (folder, 1), 'what both have is there once')
        self.assertEqual(json.loads((merged.path / 'manifest.json').read_text(encoding='utf-8'))['dependencies'], ['other'])

    def test_merge_creates_a_new_mod_with_the_union_and_chosen_versions(self):
        result = mod_merge.merge(self.store, [self.a.id, self.b.id], {'person:PersonCfg:3': self.b.id, 'file::Textures/Role/hong.png': self.b.id}, '合并测试')
        merged = self.store.project(result['id'])
        persons = json.loads((merged.path / 'Cfgs/zh-cn/PersonCfg.json').read_text(encoding='utf-8'))
        self.assertEqual({k: v['name'] for k, v in persons.items()}, {'3': '小红（乙版）', '4': '甲独有', '5': '乙独有'})
        self.assertEqual(persons['3']['url'], ['Mods/' + merged.package + '/Textures/Role/hong.png'])  # path points at the merged mod
        events = json.loads((merged.path / 'Cfgs/zh-cn/EvtCfg.json').read_text(encoding='utf-8'))
        self.assertEqual(set(events), {'1500000', '1600000'})
        self.assertEqual((merged.path / 'Textures/Role/hong.png').read_bytes(), b'BBBB')
        self.assertTrue((merged.path / 'Textures/Bg/only-a.png').is_file())
        state = json.loads((merged.path / 'StudentAgeStudio/editor-state.json').read_text(encoding='utf-8'))
        self.assertEqual(state['order'], [1500000001, 1600000001])
        self.assertEqual(sorted(p['name'] for p in state['premises'].values()), ['乙前提', '甲前提'])
        self.assertEqual(result['name'], '合并测试')
        # Sources are byte-for-byte unchanged.
        self.assertEqual(self.snapshot, {p: p.read_bytes() for proj in (self.a, self.b) for p in proj.path.rglob('*') if p.is_file()})


if __name__ == '__main__':
    unittest.main()
