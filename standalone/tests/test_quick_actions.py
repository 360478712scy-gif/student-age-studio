"""The buttons that add a common effect or condition say what they add. 心情 once raised 成就, because the number was another one."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Numbers of the protagonist's attributes, as the game's own table names them.
NAMES = {0: '心情', 1: '智力', 2: '情商', 3: '信任', 4: '体魄', 8: '精力恢复', 10: '阅历', 11: '热情', 30: '零花钱', 100: '成就', 101: '外向', 102: '内向', 103: '开放', 104: '务实', 301: '动力', 602: '经费', 603: '凝聚力'}


class QuickActions(unittest.TestCase):
    def test_an_attribute_is_called_by_its_name(self):
        found = [(p.name, label, int(number)) for p in ROOT.glob('page-*.js') for label, number in re.findall(r"\['([^'\]]{1,12})', \[(?:1|4), 1, (\d+), -?[\d.]+\]\]", p.read_text(encoding='utf-8'))]
        self.assertGreater(len(found), 15)
        wrong = [f for f in found if NAMES.get(f[2]) != f[1] and '属性' not in f[1]]
        self.assertEqual(wrong, [])


if __name__ == '__main__':
    unittest.main()
