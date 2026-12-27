"""Ending parts follow the game's playing order: stages, type-1 chaining, consecutive ids and direct jumps."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ending_rules
import server
import studio_author

# Shaped like the original table: NPC endings (type 1) in stages 2, 3 and 5, job stories (type 0) in stages 4 and 6.
ORIGINAL = {
    '800301001': {'id': 800301001, 'step': 2, 'type': 1}, '800301002': {'id': 800301002, 'step': 0, 'type': 1},
    '804901001': {'id': 804901001, 'step': 3, 'type': 1},
    '810103001': {'id': 810103001, 'step': 5, 'type': 1},
    '30101009': {'id': 30101009, 'step': 4, 'job': 1}, '30101013': {'id': 30101013, 'step': 6, 'job': 1},
    '20001001': {'id': 20001001, 'step': 45, 'type': 0},
}


def notes(mod, targets=(), originals=ORIGINAL):
    places = {}
    found = ending_rules.problems(mod, {**ORIGINAL, **mod}, targets, originals, places)
    return {note['id']: note for note in found}, places


class EndingRulesTests(unittest.TestCase):
    def test_a_story_made_like_the_games_own_editor_plays(self):
        mod = {'1400000': {'step': 3, 'type': 1}, '1400001': {'step': 0, 'type': 1}, '1400002': {'step': 0, 'type': 1}}
        found, places = notes(mod)
        self.assertEqual(found, {})
        self.assertIn('阶段 3', places[1400000])
        self.assertIn('其他人物结局依次出现', places[1400000])
        self.assertIn('接在段落 1400001 后面', places[1400002])

    def test_parts_the_game_never_reaches(self):
        mod = {'1490563': {'step': 0, 'type': 0}, '1490564': {'step': 0, 'type': 1},
               '1500000': {'step': 1, 'type': 1}, '1600000': {'step': 9, 'type': 1}}
        found, places = notes(mod)
        self.assertIn('没有编号为 1490562 的上一段', found[1490563]['problem'])
        self.assertIn('接在段落 1490563 后面', found[1490564]['problem'])
        self.assertIn('阶段 1', found[1500000]['problem'])
        self.assertIn('阶段 9', found[1600000]['problem'])
        self.assertTrue(all('fix' not in note for note in found.values()), '这些问题需要作者选择阶段或编号')
        self.assertEqual(places, {})

    def test_type_zero_in_an_npc_stage_is_fixed_to_type_one(self):
        mod = {'1400000': {'step': 2, 'type': 0}, '1400001': {'step': 0, 'type': 0}}
        found, _ = notes(mod)
        self.assertEqual(found[1400000]['fix'], {'type': 1})
        self.assertIn('通常不会出现', found[1400000]['problem'])
        self.assertIn('类型不是 1', found[1400001]['problem'])
        found, _ = notes({'1400000': {'step': 2, 'type': 1}, '1400001': {'step': 0, 'type': 0}})
        self.assertEqual(found[1400001]['fix'], {'type': 1}, '最后一段为 0 时同阶段其他人物结局不再出现')
        found, _ = notes({'1400000': {'step': 2, 'type': 1}, '1400001': {'step': 0, 'type': 0}, '1400002': {'step': 0, 'type': 1}})
        self.assertNotIn(1400001, found, '中间段落的类型不影响后续播放')

    def test_first_match_stages_explain_that_original_parts_come_first(self):
        found, _ = notes({'1400000': {'step': 4, 'type': 1}, '1500000': {'step': 45, 'type': 0}, '1600000': {'step': 7, 'type': 0}})
        self.assertIn('游戏原有段落排在前面', found[1400000]['problem'])
        self.assertIn('游戏原有段落排在前面', found[1500000]['problem'])
        self.assertNotIn(1600000, found, '原版没有阶段 7 的段落')
        found, _ = notes({'30101009': {'step': 4, 'job': 1, 'desc': '改写'}})
        self.assertEqual(found, {}, '覆盖原版段落不需要提示')

    def test_jumps_open_parts_directly(self):
        targets = ending_rules.jump_targets({'1': {'part': 1400010}}, {'2': {'jump': 1400020}}, {'3': {'result': [[0, 1400030, 1]]}})
        self.assertEqual(targets, {1400010, 1400020, 1400030})
        mod = {'1400010': {'step': 0, 'type': 0}, '1400011': {'step': 0, 'type': 0},
               '1400020': {'step': 0, 'type': 1}, '1400030': {'step': 1, 'type': 0}}
        found, places = notes(mod, targets)
        self.assertEqual(found, {})
        self.assertIn('直接跳到这一段', places[1400010])
        self.assertIn('接在段落 1400010 后面', places[1400011])

    def test_the_parts_of_one_choice_do_not_run_into_those_of_the_next(self):
        parts = {str(n): {'step': 5 * (n == 1400000), 'type': 1} for n in range(1400000, 1400005)}
        parts['1400000']['options'] = [1, 2]
        options = {'1': {'txt': '答应', 'part': 1400001}, '2': {'txt': '拒绝', 'part': 1400003}}
        found = lambda **cond: ending_rules.crossed({k: {**r, 'cond': cond.get('c' + k[-1], [])} for k, r in parts.items()}, options)
        self.assertEqual(found(), {n: ('“拒绝”', {'“答应”'}, [200, 7, 2]) for n in (1400003, 1400004)})
        self.assertEqual(found(c3=[[200, 7, 2]]), {}, 'the original asks for the option, and what follows is for everybody')
        options = {'1': {'txt': '答应', 'part': 1400001, 'cond': [[2, 100, 3]], 'part2': 1400002}}
        self.assertEqual(set(found()), {1400002, 1400003, 1400004}); self.assertEqual(found(c2=[[200, -5, 1400001]]), {}, 'one option with two ways')
        self.assertEqual(set(ending_rules.crossed(parts, {}, [{1400001: '画家 1 星', 1400003: '画家 2 星'}])), {1400003, 1400004}, 'two results of a job')
        notes = ending_rules.problems(parts, parts, {1400001, 1400003}, (), None, {'1': {'txt': '答应', 'part': 1400001}, '2': {'txt': '拒绝', 'part': 1400003}})
        self.assertEqual([(n['id'], n['fix']) for n in notes if 'cond' in n.get('fix', {})], [(1400003, {'cond': [[200, 7, 2]]}), (1400004, {'cond': [[200, 7, 2]]})])

    def test_after_a_choice_the_next_number_is_not_shown(self):
        mod = {'1400000': {'step': 3, 'type': 1, 'options': [1]}, '1400001': {'step': 0, 'type': 1}, '1400002': {'step': 0, 'type': 1}}
        found, _ = notes(mod)
        self.assertIn('带有选项', found[1400001]['problem'])
        self.assertIn(1400002, found)
        self.assertEqual(notes(mod, {1400001})[0], {}, 'unless the choice leads there')

    def test_a_new_stage_after_consecutive_ids_starts_its_own_story(self):
        found, places = notes({'1400000': {'step': 3, 'type': 1}, '1400001': {'step': 5, 'type': 1}})
        self.assertEqual(found, {})
        self.assertIn('阶段 5', places[1400001])


class EndingCheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='studio-ending-test-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        env = {k: str(root / v) for k, v in [('STUDIO_USER_DATA_ROOT', 'User'), ('STUDIO_CACHE_ROOT', 'Cache'), ('STUDIO_BACKUP_ROOT', 'Backups'),
                                             ('STUDIO_DISPLAY_SETTINGS', 'display.json'), ('STUDIO_ERROR_LOG_ROOT', 'Logs')]}
        patcher = patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.store = server.StudioStore(root / 'Mods', root / 'Workshop', root / 'Game', asset_settings_path=root / 'assets.json', migrate_cache=False)
        self.mod = self.store.create('结局测试')['id']
        self.cfgs = Path(self.store.project(self.mod).path) / 'Cfgs' / 'zh-cn'
        self.cfgs.mkdir(parents=True, exist_ok=True)

    def write(self, name, rows):
        (self.cfgs / (name + '.json')).write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')

    def test_an_option_asks_the_question_and_leads_to_one_of_two_parts(self):
        """Conditions on the parts themselves leave the second one unreachable: nothing leads to it."""
        part = lambda ident, title, *cond, **more: {str(ident): {'id': ident, 'title': title, 'desc': title, 'step': 0, 'type': 1, 'cond': [list(c) for c in cond], **more}}
        clever, slow = [4, 1, 2, 600], [4, 2, 2, 600]
        self.write('EndingPartCfg', {**part(1500000, '第三张桌子', step=5, options=[1500900]), **part(1600000, '新招牌', [200, 7, 1500900], clever), **part(1700000, '转让启事', [200, 7, 1500900], slow)})
        self.write('EndingOptionCfg', {'1500900': {'id': 1500900, 'txt': '接过来', 'part': 1600000}})
        author = studio_author.Author.around(self.store)
        with patch.object(self.store, 'catalog_rows', lambda name, catalog=None: ORIGINAL if name == 'EndingPartCfg' else {}):
            fix = next(p['fix'] for p in author.check(self.mod)['problems'] if p.get('id') == 1700000)
            author.save_records(self.mod, json.loads(fix.removeprefix('save_records '))['set'])
            option, parts = json.loads((self.cfgs / 'EndingOptionCfg.json').read_text('utf-8'))['1500900'], json.loads((self.cfgs / 'EndingPartCfg.json').read_text('utf-8'))
            self.assertEqual((option['cond'], option['part'], option['part2'], [parts[k]['cond'] for k in ('1600000', '1700000')]), ([clever], 1600000, 1700000, [[], []]))
            self.assertFalse([p for p in author.check(self.mod)['problems'] if p.get('id') in (1600000, 1700000)])

    def test_check_reads_saved_parts_options_and_unsaved_rows(self):
        self.write('EndingPartCfg', {'1490563': {'id': 1490563, 'step': 0, 'type': 0}, '1500000': {'id': 1500000, 'step': 0, 'type': 0}})
        self.write('EndingOptionCfg', {'1500001': {'id': 1500001, 'part': 1500000}})
        with patch.object(self.store, 'catalog_rows', lambda name, catalog=None: ORIGINAL if name == 'EndingPartCfg' else {}):
            result = ending_rules.check(self.store, {'projectId': self.mod}, server)
            self.assertEqual([note['id'] for note in result['notes']], [1490563])
            self.assertIn('1500000', result['places'])
            unsaved = ending_rules.check(self.store, {'projectId': self.mod, 'rows': {'1490563': {'id': 1490563, 'step': 3, 'type': 1}}}, server)
            self.assertEqual(unsaved['notes'], [])
            told = studio_author.Author.around(self.store).check(self.mod)['problems']
            self.assertEqual({p['id'] for p in told if p.get('table') == 'EndingPartCfg'} & {1490563}, {1490563})


if __name__ == '__main__':
    unittest.main()
