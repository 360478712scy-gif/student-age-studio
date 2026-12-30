"""A new number takes along everything that is found by it: the parts of an ending, and what belongs to a person."""
import json
import unittest

from test_editor_start import Made, api


class Groups(Made):
    def write(self, **tables):
        for name, rows in tables.items():
            (self.project.path / 'Cfgs/zh-cn' / (name + '.json')).write_text(json.dumps({str(row['id']): row for row in rows}, ensure_ascii=False), encoding='utf-8')

    def rows(self, table):
        return {int(key): row for key, row in json.loads((self.project.path / 'Cfgs/zh-cn' / (table + '.json')).read_text(encoding='utf-8')).items()}

    def rename(self, table, old, new):
        return self.ids.rename({'projectId': self.project.id, 'revision': self.store.revision(self.project), 'table': table, 'oldId': old, 'newId': new})

    def told(self):
        return {number: row['desc'] for number, row in sorted(self.rows('EndingPartCfg').items())}

    def endings(self):
        self.write(EndingPartCfg=[{'id': i, 'step': step, 'desc': desc} for i, step, desc in ((101, 5, '甲一'), (102, 0, '甲二'), (103, 0, '甲三'), (201, 6, '乙一'), (202, 0, '乙二'), (301, 6, '丙一'), (302, 0, '丙二'), (303, 0, '丙三'))],
                   EndingOptionCfg=[{'id': 1, 'txt': '去', 'part': 102, 'part2': 201}])

    def test_an_ending_moves_with_all_its_parts(self):
        self.endings()
        before = self.told()
        answer = self.rename('EndingPartCfg', 101, 501)
        self.assertEqual(self.told(), {201: '乙一', 202: '乙二', 301: '丙一', 302: '丙二', 303: '丙三', 501: '甲一', 502: '甲二', 503: '甲三'})
        self.assertEqual((self.rows('EndingOptionCfg')[1]['part'], self.rows('EndingOptionCfg')[1]['part2']), (502, 201))
        self.ids.undo({'projectId': self.project.id, 'token': answer['undoToken']})
        self.assertEqual(self.told(), before)

    def test_moving_on_by_one_loses_nothing(self):
        for new in (102, 100, 99):
            with self.subTest(new=new):
                self.endings()
                self.rename('EndingPartCfg', 101, new)
                self.assertEqual({i: t for i, t in self.told().items() if t[0] == '甲'}, {new: '甲一', new + 1: '甲二', new + 2: '甲三'})
                self.assertEqual((len(self.told()), self.rows('EndingOptionCfg')[1]['part']), (8, new + 1))

    def test_two_endings_of_one_length_trade_places(self):
        self.endings()
        self.rename('EndingPartCfg', 101, 301)
        self.assertEqual(self.told(), {101: '丙一', 102: '丙二', 103: '丙三', 201: '乙一', 202: '乙二', 301: '甲一', 302: '甲二', 303: '甲三'})

    def test_an_ending_is_not_put_into_another(self):
        self.endings()
        before = self.told()
        for new in (201, 200, 199, 202):
            with self.subTest(new=new), self.assertRaisesRegex(api.ApiError, '该故事共 3 段，须使用连续的空编号，且不得与其他故事相接。'):
                self.rename('EndingPartCfg', 101, new)
        self.assertEqual(self.told(), before)

    def test_what_a_lover_draws_and_writes_goes_with_the_person(self):
        self.write(PersonCfg=[{'id': 9001, 'name': '苏晚'}], LoveDrawCfg=[{'id': 900101, 'name': '海'}], LoveRibbonCfg=[{'id': 900101, 'content': '一直在一起'}, {'id': 1500001, 'content': '平安'}])
        self.rename('PersonCfg', 9001, 9005)
        self.assertEqual((list(self.rows('LoveDrawCfg')), sorted(self.rows('LoveRibbonCfg'))), ([900501], [900501, 1500001]))

    def test_an_event_of_a_club_follows_its_activity(self):
        self.write(ClubDailyCfg=[{'id': 1950001, 'name': '观影'}], EvtCfg=[{'id': 901001, 'title': '散场', 'type': 131, 'npc': 1950001}, {'id': 901002, 'title': '见面', 'type': 1, 'npc': 1950001}])
        self.rename('ClubDailyCfg', 1950001, 1950007)
        self.assertEqual({i: row['npc'] for i, row in self.rows('EvtCfg').items()}, {901001: 1950007, 901002: 1950001})


del Made
if __name__ == '__main__':
    unittest.main()
