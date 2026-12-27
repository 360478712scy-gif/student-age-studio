"""Moving portraits: the movement written into the motion file is the movement of the model, outfits are looked up as in the
game, and a computer without Cubism Core goes on showing pictures."""
import portrait_sample as sample
import io
import json
import math
import os
import struct
import tempfile
import threading
import time
import sys
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image

import native_core
import native_portraits
import portrait_motion as motion
import portraits


def unpack(data):
    """What live-portrait-worker.js reads."""
    at = 8
    while data[at + 4:at + 8] != b'lvPk': at += 12 + struct.unpack_from('>I', data, at)[0]
    at += 8; long = struct.unpack_from('<I', data, at)[0]; head = json.loads(data[at + 4:at + 4 + long]); start = at + 4 + long
    return head, {k: zlib.decompress(data[start + a:start + a + b]) for k, (a, b, _) in head['parts'].items()}


def between(table, row):
    """The page's interpolation of the motion table."""
    i = int(row); f = row - i; a, b, c, d = (table[min(max(i + k, 0), len(table) - 1)] for k in (-1, 0, 1, 2)); return b + .5 * f * (c - a + f * (2 * a - 5 * b + 4 * c - d + f * (3 * (b - c) + d - a)))


class Pendulum:
    """CubismPhysics written down a second time, line by line from the game, for one input and one output."""
    def __init__(self): self.x, self.y, self.v, self.g, self.now = 0., 10., (0., 0.), (0., 1.), 0.
    def step(self, breath):
        out = self.now; top = -((breath - .5) / .5 * 10); down = (0., 1.); num = .9 * (1 / 60) * 30; last = self.x, self.y
        turn = (math.atan2(down[1], down[0]) - math.atan2(self.g[1], self.g[0])) / 5; x, y = self.x - top, self.y
        x = math.cos(turn) * x - y * math.sin(turn); y = math.sin(turn) * x + y * math.cos(turn); px, py = top + x + self.v[0] * num + down[0] * 1.5 * num * num, y + self.v[1] * num + down[1] * 1.5 * num * num
        far = math.hypot(px - top, py); px, py = top + (px - top) / far * 10, py / far * 10
        if abs(px) < .01: px = 0.
        self.v = (px - last[0]) / num * .95, (py - last[1]) / num * .95; self.x, self.y = px, py; self.now = math.atan2(py, px - top) - math.atan2(1, 0); return max(-30., min(30., out * 12))


class Movement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder: cls.data, cls.row = sample.make(folder)
        cls.head, cls.parts = unpack(cls.data)

    def test_a_motion_file_is_an_ordinary_picture(self):
        with Image.open(io.BytesIO(self.data)) as image: image.load(); self.assertEqual(image.size, (1, 1))
        self.assertEqual(self.row['view'], self.head['view'])

    def test_the_physics_swings_as_in_the_game(self):
        figure, ours, theirs = sample.Figure(), None, Pendulum(); ours = motion.Physics(sample.rig(), figure); far = 0
        for i in range(600):
            breath = motion.value(sample.curve(), i / 60 % 2); row = figure.rest.copy(); row[0] = breath; here, there = float(ours.step(row)[4]), theirs.step(breath); self.assertAlmostEqual(here, there, 3, i); far = max(far, abs(here))
        self.assertGreater(far, 3, 'the hair does move')
        twin = ours.copy(); row = figure.rest.copy(); a = [float(ours.step(row)[4]) for _ in range(30)]; self.assertEqual(a, [float(twin.step(row)[4]) for _ in range(30)], 'a copy goes on from the same place and disturbs nothing')

    def test_every_corner_is_where_the_model_puts_it(self):
        """At any moment, with blinks at any time, for both expressions."""
        head, parts = self.head, self.parts; corner = np.frombuffer(parts['corners'], [('p', '<f4', 2), ('t', '<u2', 2)]); shapes = np.frombuffer(parts['motion'], '<i2').reshape(head['corners'], head['shapes'], 2) / 32767; triangles = np.frombuffer(parts['triangles'], '<u2')
        sway, lids = np.frombuffer(parts['sway'], '<f4').reshape(-1, head['idle']), np.frombuffer(parts['lids'], '<f4').reshape(-1, head['lids'])
        for face, smile in ((0, 0), (3, 1)):
            figure, physics, worst, blinks = sample.Figure(), None, 0, [40, 130, 290, 401]; physics = motion.Physics(sample.rig(), figure)
            for i in range(480):
                row = figure.rest.copy(); row[0] = motion.value(sample.curve(), i / 60 % 2); row[3] = smile; k = min((i - b for b in blinks if i >= b), default=999); row[1] = row[2] = motion.BLINK[k] if k < len(motion.BLINK) else 1; figure.pose(physics.step(row)); t = i / 60; t = t if t < 2 else 2 + (t - 2) % 2
                if i < motion.RISE: continue   # rises from the still picture instead of jumping
                here = corner['p'] + np.einsum('ckd,k->cd', shapes[:, :head['idle']], between(sway, t * head['rate'])) + sum(np.einsum('ckd,k->cd', shapes[:, head['idle']:head['idle'] + head['lids']], lids[i - b]) for b in blinks if 0 <= i - b < head['blinkRows'])
                drawn = [d for d in np.argsort(figure.order) if (figure.shown()[d] or sample.PARTS[d][0] == 'lid' and not smile)]; there = np.concatenate([figure.memory[figure.where([d])].reshape(-1, 2)[figure.triangles[d]] for d in drawn]); mine = np.concatenate([here[triangles[a:a + n]] for a, n, *_ in head['pictures'][head['faces'][str(face)]]['draws']])
                self.assertEqual(there.shape, mine.shape); worst = max(worst, float(np.abs(there - mine).max()))
            self.assertLess(worst * motion.SCALE, 1.5, 'canvas units')

    def test_order_clipping_and_fading_are_written_down(self):
        plain, smiling = (self.head['pictures'][self.head['faces'][f]] for f in ('0', '3')); at = lambda picture, k: [d[k] for d in picture['draws']]
        self.assertEqual(at(plain, 2), [0, 1, 0, 0, 0]); self.assertEqual(len(plain['masks']), 1); clipped = [d for d in plain['draws'] if d[3] >= 0]; self.assertEqual(len(clipped), 1); self.assertEqual(clipped[0][3], plain['masks'][0][0])
        lid = plain['draws'][-1]; self.assertEqual(lid[5], 0); veil = self.head['veils'][lid[6]]; self.assertEqual((veil[0], veil[-1]), (0, 0)); self.assertEqual(max(veil), 1)
        self.assertEqual(smiling['masks'], []); self.assertEqual(at(smiling, 2), [0, 1, 0, 0]); x, y, w, h = self.head['view']; self.assertTrue(x < -.3 and x + w > .3 and y < -.6 and y + h > .44)

    def test_thin_parts_are_not_sacrificed_to_large_ones(self):
        t = np.linspace(0, 6, 90)[:, None]; coat = np.sin(t * np.arange(1, 30)) @ np.random.default_rng(1).normal(size=(29, 4000)) * 1e-4; strand = np.sin(t * 3.7) * np.ones((1, 4)) * .02
        moves = np.concatenate([coat, strand], 1).astype(np.float32); amounts, forms, off = motion.shapes(moves, 6); self.assertLess(float(np.abs(moves - amounts @ forms)[:, -4:].max()), .002)

    def test_two_clips_share_a_channel_only_when_far_apart(self):
        near = lambda x: ([x, 0, x + 1, 1], [x - .5, 0, x + 1.5, 1]); boxes = {'a': near(0), 'b': near(1.2), 'c': near(5)}; result = motion.channels('abc', boxes); self.assertNotEqual(result['a'], result['b']); self.assertEqual(result['a'], result['c'])


class Kept(unittest.TestCase):
    """What the page is told, and when a file is made again."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.game = Path(folder.name) / 'Game'; (self.game / 'l2d').mkdir(parents=True); self.bundle = self.game / 'l2d/a.bundle'; self.bundle.write_bytes(b'one')
        for change in (patch.dict(os.environ, {'STUDIO_CACHE_ROOT': str(Path(folder.name) / 'Cache'), 'STUDIO_USER_DATA_ROOT': str(Path(folder.name) / 'User')}), patch.object(portraits, '_jobs', {}), patch.object(portraits, '_failures', {})): change.start(); self.addCleanup(change.stop)
        self.reader = SimpleNamespace(game=self.game); picture, _ = motion.places(self.game, '3-1-0'); picture.parent.mkdir(parents=True)

    def make(self, key='3-1-0', result=None):
        stamp = self.bundle.stat(); made = []
        def build(*_): made.append(1); return result() if result else (b'data', {'view': [0, 0, 1, 1], 'model': 'm', 'error': [0, 0]})
        with patch.object(motion, 'build', build): motion.prepare(self.reader, key, 'm', {}, {0: {}}, {0: 0}, [['l2d/a.bundle', stamp.st_size, stamp.st_mtime_ns]])
        return len(made)

    def test_made_once_and_again_after_the_game_changes(self):
        self.assertIsNone(motion.state(self.game, '3-1-0')); self.assertEqual(self.make(), 1); self.assertEqual(self.make(), 0); self.assertEqual(motion.state(self.game, '3-1-0')['path'], 'portrait-cache/3-1-0-1000.png')
        self.bundle.write_bytes(b'another'); self.assertIsNone(motion.state(self.game, '3-1-0')); self.assertEqual(self.make(), 1)
        with patch.object(motion, 'VERSION', 99): self.assertIsNone(motion.state(self.game, '3-1-0'))
        motion.places(self.game, '3-1-0')[0].unlink(); self.assertIsNone(motion.state(self.game, '3-1-0'))

    def test_a_failure_is_written_down_and_tried_again_later(self):
        def broken(): raise ValueError('no')
        self.assertEqual(self.make(result=broken), 1); self.assertEqual(motion.state(self.game, '3-1-0'), 'failed'); self.assertEqual(self.make(), 0); now = time.time()
        with patch.object(motion.time, 'time', lambda: now + 700): self.assertIsNone(motion.state(self.game, '3-1-0'))

    def test_the_motion_can_be_fetched_but_is_no_expression(self):
        self.make(); self.assertEqual(portraits.native_cache_faces(self.game, 3, 1, 0), [motion.MOTION]); self.assertEqual(portraits.drawn_faces(self.game, 3, 1, 0), []); self.assertEqual(portraits.native_cache_faces(self.game, 3, 1, 1), [])
        status = self.game  # the frame of the still pictures carries the address of the motion
        from storage_paths import game_cache
        note = game_cache(status) / 'native-portrait-status/3-1-0.json'; note.parent.mkdir(parents=True, exist_ok=True); note.write_text(json.dumps({'source': 'macOS Metal + Cubism Core', 'frame': {'bounds': [0, 0, 1, 1], 'model': 'm'}, 'available': [], 'faces': [0], 'complete': False}), encoding='utf-8')
        with patch.object(native_core, 'library', lambda game=None: Path('/core')): row = portraits.expression_status(self.game, 3, 1, 0)
        self.assertEqual(row['frame']['motion']['view'], [0, 0, 1, 1]); self.assertEqual(row['available'], [])

    @unittest.skipUnless(sys.platform in ('darwin', 'win32'), 'figures are drawn on Mac and Windows only')
    def test_the_motion_alone_can_be_asked_for(self):
        """Somebody who enters later: no still pictures are drawn for them yet."""
        with patch.object(native_core, 'library', lambda game=None: Path('/core')), patch.object(portraits._pool, 'submit') as submit:
            submit.return_value.done.return_value = False; self.assertTrue(portraits.expression_status(self.game, 3, 1, 0, motion.MOTION, request=True)['active']); submit.assert_called_once(); portraits._jobs.clear()
            self.make(); row = portraits.expression_status(self.game, 3, 1, 0, motion.MOTION, request=True); self.assertEqual((row['status'], row['active']), ('ready', False)); submit.assert_called_once()
            self.assertTrue(portraits.expression_status(self.game, 3, 1, 0, 0, request=True)['active'], 'the pictures come when the figure is on stage'); self.assertEqual(submit.call_count, 2)
        for face in (100, 999, 1001, -1):
            with self.assertRaises(ValueError): portraits.expression_status(self.game, 3, 1, 0, face)

    def test_without_the_core_the_answer_is_immediate(self):
        with patch.object(native_core, 'library', lambda game=None: None), patch.object(portraits.subprocess, 'Popen', side_effect=AssertionError('nothing may start')):
            row = portraits.expression_status(self.game, 0, 1, 1, request=True)
        self.assertEqual((row['status'], row['active'], row['available']), ('error', False, [])); self.assertRegex(row['message'], '静态立绘')

    def test_a_figure_that_cannot_move_yet_goes_first(self):
        """The remaining pictures of one that already moves wait, and are not reported as a failure."""
        self.make('3-1-0'); started = []
        class Process:
            returncode = None
            def __init__(self, command, **_): self.role = command[command.index('--role') + 1]; self.over = threading.Event(); started.append(self)
            def communicate(self, timeout=None):
                if not self.over.wait(timeout): raise portraits.subprocess.TimeoutExpired('x', timeout)
                return '', 'Traceback'
            def poll(self): return self.returncode
            def kill(self): self.returncode = -9; self.over.set()
            def wait(self): return self.returncode
        until = lambda check: next((True for _ in range(400) if check() or time.sleep(.01)), False)
        with patch.object(native_core, 'library', lambda game=None: Path('/core')), patch.object(portraits.subprocess, 'Popen', Process), patch.object(portraits.sys, 'platform', 'darwin'):
            portraits.expression_status(self.game, 3, 1, 0, request=True); self.assertTrue(until(lambda: portraits._drawing)); portraits.expression_status(self.game, 105, 1, 0, request=True)
            self.assertTrue(until(lambda: len(started) == 2), 'the other figure starts at once'); self.assertEqual([p.role for p in started], ['3', '105']); again = portraits.expression_status(self.game, 3, 1, 0, request=True); self.assertNotEqual(again['status'], 'error')
            for _ in range(3):
                for p in list(started): p.returncode = 0; p.over.set()
                time.sleep(.05)
            for job in list(portraits._jobs.values()): job.result(5)

    def test_the_library_is_found_where_it_is_named(self):
        named = self.game / 'core.dylib'; named.write_bytes(b'')
        with patch.dict(os.environ, {'STUDIO_CUBISM_CORE': str(named)}): self.assertEqual(native_core.library(), named)
        with patch.dict(os.environ, {'STUDIO_CUBISM_CORE': str(self.game / 'missing')}): self.assertIsNone(native_core.library())
        kept = Path(os.environ['STUDIO_USER_DATA_ROOT']) / 'native/libLive2DCubismCore.dylib'; kept.parent.mkdir(parents=True); kept.write_bytes(b'')
        with patch.object(native_core.sys, 'platform', 'darwin'), patch.dict(os.environ): os.environ.pop('STUDIO_CUBISM_CORE', None); self.assertIn(native_core.library(), (kept.resolve(), Path(native_core.__file__).parent / 'native/libLive2DCubismCore.dylib'))


class Outfits(unittest.TestCase):
    """L2DModel.SetCloth and SetHair, CfgExtension.IsUseImg."""
    def setUp(self):
        self.reader = object.__new__(native_portraits.Reader); self.reader.config = {
            'clothtypecfg': {str(r['id']): r for r in ({'id': 0, 'blend': [0], 'hair': 0, 'hair2': 0}, {'id': 1, 'blend': [1], 'hair': 0, 'hair2': 0}, {'id': 2, 'blend': [0], 'hair': 0, 'hair2': 0}, {'id': 3302, 'blend': [-1, 3], 'hair': 301, 'hair2': 801}, {'id': 3301, 'blend': [], 'hair': 0, 'hair2': 0})},
            'hairtypecfg': {'301': {'blend': [-1, 1]}, '304': {'blend': [-1, 4]}, '801': {'blend': [-1, 1]}}, 'personfacecfg': {'0': {'boy2': 0}, '1': {'boy2': 5}, '2': {'girl2': 4}, '101': {'boy2': 9}},
            'personcfg': {'0': {'l2d': ['boy', 'girl'], 'l2d2': ['boy2', 'girl2'], 'gender': 1}, '3': {'l2d': ['xiaojie'], 'l2d2': ['xiaojie2'], 'gender': 1}, '6': {'l2d': [], 'l2d2': []}}}

    def test_outfit_numbers_become_the_numbers_of_the_model(self):
        self.assertEqual([self.reader.weights(c, 1) for c in (0, 1, 2, 3302, 7)], [(0, 0, 0), (1, 0, 0), (0, 0, 0), (3, 1, 1), (0, 0, 0)]); self.assertEqual(self.reader.weights(304 * 100000 + 1, 1), (1, 4, 0)); self.assertEqual(self.reader.weights(3302, 0), (0, 1, 1))

    def test_which_model_is_worn(self):
        name = self.reader.model_name; self.assertEqual([name(0, 1, 0, 1), name(0, 1, 0, 2), name(0, 0, 1, 2), name(3, 0, 3302)], ['boy2', 'girl2', 'girl', 'xiaojie'])
        for args in ((0, 0, 3302), (0, 1, 3301), (6, 1, 0), (999, 1, 0)):
            with self.assertRaisesRegex(ValueError, '静态立绘'): name(*args)

    def test_expressions_of_a_model(self):
        outfit, looks, faces = self.reader.looks({'Base Layer': {'0': {'a': 1}}, 'Cloth': {'0': {'c': 0}, '3': {'c': 3}}, 'Expression': {str(i): {'e': i} for i in range(8)}}, 'boy2', (3, 0, 0))
        self.assertEqual(outfit, {'a': 1, 'c': 3}); self.assertEqual(faces, {0: 0, 1: 5}); self.assertEqual(looks, {0: {'e': 0}, 5: {'e': 5}})


if __name__ == '__main__':
    unittest.main()
