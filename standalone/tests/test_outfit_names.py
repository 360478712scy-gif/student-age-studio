"""Outfits keep only names: the game chooses the outfit worn on the map by its own rule for every character. In the story
everybody can change into what the original has made for them and what the mod has added, and into nothing else."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import character_workbench as cw
import outfits


def made(number, name, blend, *roles):
    return {'id': number, 'name': name, 'blend': blend, 'roles': list(roles)}


class OutfitTests(unittest.TestCase):
    def test_places_and_backgrounds_are_dropped(self):
        old = {'1000001': {'0': {'name': '默认服装', 'backgrounds': [201011]}, '1': {'name': '校服', 'places': [2]}}, 'junk': 1}
        self.assertEqual(cw.migrate_outfits(old), {'1000001': {'0': {'name': '默认服装'}, '1': {'name': '校服'}}})
        self.assertEqual(old['1000001']['1']['places'], [2], 'the input is not modified')

    def test_who_can_wear_what_at_which_school_stage(self):
        live, still = {'l2d': ['a'], 'l2d2': ['b'], 'url': ['role_a'], 'url2': ['role_b']}, {'url': ['role_a'], 'url2': ['role_b']}
        met_late, own = {'l2d': [], 'l2d2': ['b'], 'url': [], 'url2': ['role_b']}, {'url': ['Mods\\A\\1.png'], 'url2': ['Mods\\A\\1.png']}
        school, silk, apron, jeans = made(1, 'xiaofu', [1], 0, 101), made(2801, 'hanfu', [-1, 2], 0, 101), made(1101, 'weiqun', [], 1), made(3301, None, [], 0)
        for row, person, who, expected in ((school, live, 101, (True, True)), (school, live, 102, (False, False)), (silk, live, 101, (False, True)), (silk, met_late, 101, (True, True)), (silk, own, 101, (False, False)),
                                           (apron, still, 1, (True, True)), (apron, own, 1, (False, False)), (jeans, live, 0, (False, False))):
            with self.subTest(row=row['id'], who=who, person=person):
                self.assertEqual(tuple(outfits.worn(row, person, who, grade) for grade in (0, 1)), expected)

    def test_every_outfit_has_a_name_an_author_can_tell_apart(self):
        rows = outfits.described({str(n): made(n, 'x', [1], 0) for n in (*outfits.NAMES, 9999)})
        self.assertEqual((rows['2801']['label'], rows['9999']['label'], rows['3302']['sex'], rows['7301']['sex'], rows['3301']['sex']), ('汉服', '服装 9999', 1, 2, 0))
        for first, last in ((2100, 2200), (2200, 2300), (2300, 2400), (2400, 2500), (2500, 2600), (2600, 2700), (2700, 2800), (2800, 2900), (2900, 3000), (3000, 3100), (3200, 3400), (7200, 7400)):
            of_one = [name for number, name in outfits.NAMES.items() if first <= number < last] + ['默认服装', '校服']
            self.assertEqual(len(of_one), len(set(of_one)), of_one)


if __name__ == '__main__':
    unittest.main()
