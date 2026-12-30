"""The window (desk-store.js) and the server (studio_logic.py) read the same times out of the same conditions."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mod_texts
import studio_logic

HERE = Path(studio_logic.__file__).resolve().parent
RUN = r"""
const fs=require('fs'),vm=require('vm'),window={Desk:{api:async()=>({})}},box={window,addEventListener(){},CSS:{escape:s=>s},Date,structuredClone};vm.createContext(box);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),box);
process.stdout.write(JSON.stringify(JSON.parse(fs.readFileSync(0,'utf8')).map(rows=>[window.Desk.when(rows).rounds,window.Desk.when(rows).timed])));
"""
ROWS = [[1, 0, 12, 5], [1, 0, 15, 11], [1, 1, 12], [1, 2, 10], [1, 3, 9, 14], [1, 12, 0, 7], [1, 12, 1, 8], [1, 12, -1, 6], [1, 12, 101, 7, 9], [1, 20, 1], [1, 20, 2], [2, 0, 5], [2, 100, 30], [2, -100, 20], [2, 1, 4], [2, 3, 2010, 401],
        [2, 4, 2], [2, 4, 501], [2, -4, 3], [2, 8, 1], [2, 8, -1], [2, 10, 2009], [2, 11, 2008, 9], [2, 12, 0], [2, 12, 1], [2, 20, 2005, 2008], *[[2, 30, year, season] for year in (2003, 2008, 2012) for season in (1, 2, 3, 4, 5, 6)], [2, 110, 2010, 9], [7, 1, 101, 30]]


@unittest.skipUnless(shutil.which('node'), 'Node.js is not installed')
class Alike(unittest.TestCase):
    def test_every_condition_about_time_allows_the_same_rounds(self):
        asked = [[row] for row in ROWS] + [[[2, 30, 2012, 1], [2, -100, 20]], [[1, 1, 12], [2, 4, 1]]]
        said = json.loads(subprocess.run(['node', '-e', RUN, str(HERE / 'desk-store.js')], input=json.dumps(asked), capture_output=True, text=True, encoding='utf-8', check=True).stdout)
        for rows, (rounds, timed) in zip(asked, said):
            with self.subTest(rows):
                self.assertEqual(studio_logic.when(rows), (rounds, timed))
        known = set(re.findall(r"'(-?\d+\|-?\d+)': \(x, r\)", (HERE / 'desk-store.js').read_text(encoding='utf-8')))
        self.assertEqual({f'{a}|{b}' for a, b in studio_logic.TIME}, known)

    def test_a_year_later_is_a_year_later(self):
        for row in ROWS:
            before, after = studio_logic.when([row])[0], studio_logic.when([mod_texts.later(row, 1)])[0]
            if row[:2] in ([2, 30], [1, 0], [1, 1], [1, 3]) and before and after:
                with self.subTest(row):
                    self.assertEqual(studio_logic.season_of(after[0])[0], studio_logic.season_of(before[0])[0] + 1)


if __name__ == '__main__':
    unittest.main()
