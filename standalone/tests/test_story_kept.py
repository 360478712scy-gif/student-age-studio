"""Dialogue that has to be there after a save: the original's, what another event leads to, what another program has written, and branches."""
import json
import unittest

from test_editor_start import Made, api
import original_dialogue
import original_mode
import save_all
import workshop_publish
from storage_paths import game_cache

EVENT = 1001


def talk(ident, words, following=(), **more):
    return {**api.inert_talk(ident, following), 'content': words, **more}


def event(ident, start, **more):
    return {'id': ident, 'title': '事件' + str(ident), 'type': 0, 'npc': 0, 'mapId': 0, 'rate': 1, 'maxcount': 1, 'talkId': [start], 'condition': [[2, 100, 3]], 'effect': [], 'options': [], **more}


class Kept(Made):
    def setUp(self):
        super().setUp()
        cache = game_cache(self.store.game)
        cache.mkdir(parents=True, exist_ok=True)
        self.lines = {str(1001000 + n): talk(1001000 + n, '原版第%d句' % n, [1001001 + n] if n < 4 else [], **({'option': [100101]} if n == 4 else {})) for n in range(1, 5)}
        schemas = json.loads((api.WEB if hasattr(api, 'WEB') else __import__('pathlib').Path(api.__file__).parent / 'catalog-schema.json').read_text(encoding='utf-8'))['schemas']
        (cache / 'game-catalog.json').write_text(json.dumps({'schemas': schemas, 'baseTalkIds': list(self.lines), 'tables': {'EvtCfg': {str(EVENT): event(EVENT, 1001001)}}}), encoding='utf-8')
        original_dialogue.write(self.store.game, self.lines, {'100101': {'id': 100101, 'content': '好', 'talkId': [], 'talkId2': [], 'effect': [], 'effect2': [], 'check': [], 'precondition': []}})

    def side(self, name):
        return api.read_json(self.project.path / 'StudentAgeStudio' / name, {})

    def story(self, maps=None, replacements=None, **rows):
        loaded = self.store.load(self.project.id)
        got = save_all.run(self.store, {'projectId': self.project.id, 'story': {'revision': loaded['revision'], 'generation': '', 'rows': rows, **({'maps': maps} if maps else {}), **({'replacements': replacements} if replacements else {})}}, api)
        self.assertTrue(got['ok'], got)
        return got

    # ── an original event ──
    def restore(self):
        lines = list(self.lines)
        native = self.store.native_story_rows({'projectId': self.project.id, 'talks': [*map(int, lines), 1001900], 'options': []})['talks']
        self.assertEqual(native, [int(k) for k in lines])
        self.story(events={'remove': [str(EVENT)]}, talks={'remove': lines}, replacements={k: 'native' for k in lines})
        self.assertEqual((self.read('TalkCfg'), self.read('EvtCfg'), self.side('deleted-talks.json')), ({}, {}, {}))

    def test_an_original_event_comes_back_whole(self):
        for change in ({}, {'1001001': {**self.lines['1001001'], 'content': '改过'}}):
            with self.subTest(changed=bool(change)):
                self.write('EvtCfg', {EVENT: {**event(EVENT, 1001001), 'studioOverride': True}})
                self.write('TalkCfg', change)
                self.restore()

    def test_a_line_deleted_earlier_comes_back_with_its_event(self):
        self.write('EvtCfg', {EVENT: {**event(EVENT, 1001001), 'studioOverride': True}})
        self.story(talks={'remove': ['1001002']}, replacements={'1001002': [1001003]})
        self.assertEqual((self.read('TalkCfg')['1001002']['content'], self.side('deleted-talks.json')), ('', {'1001': {'1001002': [1001003]}}))
        self.story(events={'remove': [str(EVENT)]}, replacements={'1001002': 'native'})
        self.assertEqual((self.read('TalkCfg'), self.read('EvtCfg'), self.side('deleted-talks.json')), ({}, {}, {}))

    def test_changes_to_the_original_itself_can_be_taken_back(self):
        with original_mode.scope(self.project.id):
            for ident in ('1001001', '1001002'):
                self.story(talks={'set': {ident: {**self.lines[ident], 'content': '改过' + ident}}})
            self.assertEqual(sorted(self.read('TalkCfg')), ['1001001', '1001002'])
            self.story(talks={'remove': ['1001001', '1001002']}, replacements={'1001001': 'native', '1001002': 'native'})
            self.assertEqual(self.read('TalkCfg'), {})

    # ── two events ──
    def test_lines_another_event_has_taken_over_stay(self):
        mine, other = event(901001, 901001001), event(901002, 901002001)
        self.write('EvtCfg', {901001: mine, 901002: other})
        self.write('TalkCfg', {901001001: talk(901001001, '甲一', [901001002]), 901001002: talk(901001002, '甲二'), 901002001: talk(901002001, '乙一')})
        self.story(events={'remove': ['901001']}, talks={'set': {'901002001': talk(901002001, '乙一', [901001001])}})
        rows = self.read('TalkCfg')
        self.assertEqual(({k: r['content'] for k, r in rows.items() if r['content']}, rows['901002001']['nextTalk']), ({'901001001': '甲一', '901001002': '甲二', '901002001': '乙一'}, [901001001]))

    def test_a_chat_and_a_gift_only_lose_the_dialogue_they_had_borrowed(self):
        self.write('EvtCfg', {901001: event(901001, 901001001)})
        self.write('TalkCfg', {901001001: talk(901001001, '甲一'), 5001: talk(5001, '自己的')})
        self.write('InteractCfg', {7: {'id': 7, 'npc': 3, 'content': '最近怎么样', 'talkId': 901001001, 'cond': [[2, 100, 3]]}})
        self.write('GiftEvtCfg', {8: {'id': 8, 'item': 1, 'npc': [3, 4], 'talkId': [[901001001], [5001]], 'type': [0, 0]}})
        self.story(events={'remove': ['901001']}, talks={'remove': ['901001001']}, replacements={'901001001': []})
        self.assertEqual({k: self.read('InteractCfg')['7'][k] for k in ('content', 'talkId', 'cond')}, {'content': '最近怎么样', 'talkId': 0, 'cond': [[2, 100, 3]]})
        self.assertEqual({k: self.read('GiftEvtCfg')['8'][k] for k in ('npc', 'talkId')}, {'npc': [3, 4], 'talkId': [[], [5001]]})

    def test_a_negotiation_keeps_its_places(self):
        self.write('EvtCfg', {})
        self.write('TalkCfg', {5001: talk(5001, '开场一', [5002]), 5002: talk(5002, '开场二'), 5003: talk(5003, '成功'), 5004: talk(5004, '失败')})
        row = {'id': 9, 'group': 1, 'name': '零花钱', 'name1': '多一点', 'talks': [5001, 5003, 5004]}
        self.write('NegotiationCfg', {9: row})
        self.story(talks={'remove': ['5001']}, replacements={'5001': [5002]})
        self.assertEqual(self.read('NegotiationCfg')['9']['talks'], [5002, 5003, 5004])
        self.story(talks={'remove': ['5003']}, replacements={'5003': []})
        self.assertEqual(self.read('NegotiationCfg')['9']['talks'], [5002, 0, 5004])

    # ── another program ──
    def test_a_line_written_anew_under_a_deleted_number_is_a_line(self):
        self.write('EvtCfg', {901001: event(901001, 901001001)})
        self.write('TalkCfg', {901001001: talk(901001001, '一', [901001002]), 901001002: talk(901001002, '二', [901001003]), 901001003: talk(901001003, '三')})
        self.story(talks={'set': {'901001002': talk(901001002, '二')}, 'remove': ['901001003']}, replacements={'901001003': []})
        rows = self.read('TalkCfg')
        self.write('TalkCfg', {**rows, '901001002': talk(901001002, '二', [901001003]), '901001003': talk(901001003, '别处新写的')})
        self.assertEqual(self.store.load(self.project.id)['talks']['901001003']['content'], '别处新写的')
        self.story(events={'set': {'901002': event(901002, 901002001)}}, talks={'set': {'901002001': talk(901002001, '新事件')}})
        rows = self.read('TalkCfg')
        self.assertEqual((rows['901001003']['content'], rows['901001002']['nextTalk']), ('别处新写的', [901001003]))

    # ── branches ──
    def test_a_branch_at_an_option_of_the_original_stays_a_branch(self):
        self.write('EvtCfg', {EVENT: {**event(EVENT, 1001001), 'studioOverride': True}})
        folder = {'parentTalkId': 1001004, 'optionId': 100101, 'talkIds': [1001005], 'name': ''}
        self.story(maps={'branchFolders': {'set': {'1001004:100101': folder}}}, talks={'set': {'1001005': talk(1001005, '分支')}}, options={'set': {'100101': {'id': 100101, 'content': '好', 'talkId': [1001005], 'talkId2': [], 'effect': [], 'effect2': [], 'check': [], 'precondition': []}}})
        self.assertEqual(list(self.side('editor-state.json').get('branchFolders', {})), ['1001004:100101'])

    # ── the mod's own data ──
    def test_what_is_taken_out_of_the_manifest_is_gone(self):
        path = self.project.path / 'manifest.json'
        path.write_text(json.dumps({**api.read_json(path, {}), 'author': '某人', 'extra': 1}), encoding='utf-8')
        now = api.read_json(path, {})
        got = save_all.run(self.store, {'projectId': self.project.id, 'tables': {save_all.MANIFEST: {'set': {'0': {k: v for k, v in now.items() if k != 'extra'}}, 'base': {'0': now}, 'remove': []}}}, api)
        self.assertTrue(got['ok'], got)
        self.assertEqual(('extra' in api.read_json(path, {}), api.read_json(path, {})['author']), (False, '某人'))

    # ── publishing ──
    def test_the_form_begins_with_what_is_newer(self):
        begin = lambda manifest, side: workshop_publish.Publisher._defaults(self.project, manifest, side)
        mod = {'title': '甲', 'description': '介绍', 'tags': ['剧情'], 'visible': 0}
        self.assertEqual(begin(mod, {'publishedFileId': 5, 'lastChangeNote': ''}), {'title': '甲', 'description': '介绍', 'tags': ['剧情'], 'visibility': 0}, 'an item that was only connected says nothing about who sees it')
        then = {'title': '甲', 'description': '介绍', 'tags': ['剧情'], 'visibility': 0}
        sent = {'sent': {'title': '甲（修订）', 'description': '新介绍', 'tags': ['其他'], 'visibility': 1}, 'mod': then, 'lastChangeNote': '更新'}
        self.assertEqual(begin(mod, sent), sent['sent'])
        self.assertEqual(begin({**mod, 'title': '乙', 'visible': 2}, sent), {**sent['sent'], 'title': '乙', 'visibility': 2})
        self.assertEqual(begin(mod, {'visibility': 2, 'lastChangeNote': '更新'})['visibility'], 2)


del Made
if __name__ == '__main__':
    unittest.main()
