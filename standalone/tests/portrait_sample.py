"""A made-up moving figure for tests: no Cubism Core, no game. `python3 portrait_sample.py <file>` writes its motion file.

Blue body whose top rises with the breath, green hair hanging from the physics, an eye (white, and a red iris clipped by
it) that closes when it blinks, a lid that only shows meanwhile, a multiplying shade wider than the body, and a yellow
mouth in place of the eye for expression 1."""
import isolate  # noqa: F401  first of all
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

import native_core
import portrait_motion

COLOURS = {'body': (40, 80, 200, 255), 'hair': (30, 160, 60, 255), 'white': (250, 250, 250, 255), 'iris': (220, 30, 30, 255), 'lid': (90, 40, 40, 255), 'shade': (128, 128, 128, 255), 'mouth': (240, 210, 40, 255)}
#          name     left  bottom right top   order flags clipped by
PARTS = [('body', -.20, -.60, .20, .40, 1, 4, ()), ('shade', -.30, -.60, .30, -.30, 2, 6, ()), ('hair', .25, -.20, .30, .30, 3, 4, ()), ('white', -.10, .10, .10, .20, 4, 4, ()),
         ('iris', -.05, .05, .05, .25, 5, 4, (3,)), ('lid', -.10, .14, .10, .16, 6, 4, ()), ('mouth', -.10, -.10, .10, -.05, 7, 4, ())]
NAMES = ['ParamBreath', 'ParamEyeLOpen', 'ParamEyeROpen', 'ParamExp0', 'ParamHair']


class Figure:
    def __init__(self, moc=None, game=None):
        n = self.count = len(PARTS); self.names = NAMES; self.index = {v: i for i, v in enumerate(NAMES)}; self.rest = np.array([0, 1, 1, 0, 0], np.float32)
        self.low, self.high = np.array([0, 0, 0, 0, -30], np.float32), np.array([1, 1, 1, 1, 30], np.float32); self.flags = np.array([p[6] for p in PARTS], np.uint8); self.texture = np.zeros(n, np.int32); self.sizes = np.full(n, 4)
        self.dynamic, self.order, self.opacity = np.ones(n, np.uint8), np.array([p[5] for p in PARTS], np.int32), np.ones(n, np.float32); self.masks = [p[7] for p in PARTS]; self.triangles = [np.array([0, 1, 2, 0, 2, 3], np.uint16)] * n
        cell = 1 / 8; self.uvs = [np.array([(x, 1 - y) for x, y in ((i * cell + .03, .1), (i * cell + cell - .03, .1), (i * cell + cell - .03, .9), (i * cell + .03, .9))], np.float32) for i in range(n)]
        self.memory = np.zeros(n * 8, np.float32); self.places = [i * 8 for i in range(n)]; self.poses = 0

    def pose(self, values):
        breath, left, _, smile, swing = (float(v) for v in values); self.poses += 1
        for i, (name, x0, y0, x1, y1, *_) in enumerate(PARTS):
            if name == 'body': y1 += .04 * breath
            if name in ('white', 'iris'): middle = .15 + .02 * breath; y0, y1 = middle + (y0 - .15) * left, middle + (y1 - .15) * left
            drop = .01 * swing if name == 'hair' else 0; self.memory[i * 8:i * 8 + 8] = (x0 + drop, y0, x1 + drop, y0, x1, y1, x0, y1)
        shown = {'white': smile < .5, 'iris': smile < .5, 'lid': smile < .5, 'mouth': smile > .5}; self.dynamic[:] = [shown.get(p[0], True) for p in PARTS]; self.opacity[:] = [1 - left if p[0] == 'lid' else 1 for p in PARTS]

    shown = native_core.Figure.shown
    where = native_core.Figure.where


def rig():
    ends = lambda low, high: {'Minimum': low, 'Maximum': high, 'Default': 0}
    return {'Gravity': {'x': 0, 'y': -1}, 'Wind': {'x': 0, 'y': 0}, 'Fps': 60, 'SubRigs': [{
        'Normalization': {'Position': ends(-10, 10), 'Angle': ends(-10, 10)}, 'Input': [{'SourceId': 'ParamBreath', 'Weight': 100, 'SourceComponent': 0, 'IsInverted': 0}],
        'Output': [{'DestinationId': 'ParamHair', 'ParticleIndex': 1, 'SourceComponent': 2, 'IsInverted': 0, 'TranslationScale': {'x': 1, 'y': 1}, 'AngleScale': 12, 'Weight': 100}],
        'Particles': [{'Mobility': 1, 'Delay': 1, 'Acceleration': 1, 'Radius': 0}, {'Mobility': .95, 'Delay': .9, 'Acceleration': 1.5, 'Radius': 10}]}]}


def curve():
    """Up and down once in two seconds, as cubic pieces."""
    return [(0., (-2., 3., 0., 0.)), (1., (2., -3., 0., 1.)), (2., (0., 0., 0., 0.))]


def source(mean=2.5, spread=2.):
    return {'curves': {'ParamBreath': curve()}, 'length': 2., 'eyes': ['ParamEyeLOpen', 'ParamEyeROpen'], 'rig': rig(), 'blink': {'mean': mean, 'spread': spread}}


def make(folder, **blink):
    """(the motion file as bytes, what the page has to know beforehand)"""
    page = Image.new('RGBA', (512, 64)); draw = ImageDraw.Draw(page)
    for i, (name, *_) in enumerate(PARTS): draw.rectangle((i * 64, 0, i * 64 + 63, 63), fill=COLOURS[name])
    page.save(Path(folder) / 'page.png'); (Path(folder) / 'model.moc3').write_bytes(b'moc')
    reader = SimpleNamespace(game=Path(folder), extract=lambda name: {'moc': str(Path(folder) / 'model.moc3'), 'textures': [str(Path(folder) / 'page.png')]})
    with patch.object(native_core, 'Figure', Figure), patch.object(portrait_motion, 'read', lambda reader, name: source(**blink)):
        return portrait_motion.build(reader, 'sample', {}, {0: {'ParamExp0': 0}, 1: {'ParamExp0': 1}}, {0: 0, 3: 1})


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        data, row = make(folder, mean=float(sys.argv[2]) if len(sys.argv) > 2 else 2.5, spread=0. if len(sys.argv) > 2 else 2.); Path(sys.argv[1]).write_bytes(data); print(json.dumps(row))
