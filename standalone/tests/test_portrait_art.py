"""The promise of drawn portraits: a new expression or outfit never costs a brow, never adds one, never makes it someone
else, and leaves everything that was not asked for exactly as it was.

The face is one piece of the model's drawing, brows included. What a drawing lacks is never painted or pasted in: it goes
back. Every picture is drawn here."""
from workspace import Workspace
import base64
import functools
import io
import json
import os
import struct
import unittest
import zlib
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

import art_kit as kit
import assistant_art as art
import comfy
import portraits
import studio_agent
import studio_author

SIDE = 320  # the tools edit squares of 1024 pixels; all is measured in heads: a smaller one gives the same answers in seconds, not a minute
TALL, WIDE, HEAD = SIDE * 2, round(SIDE * .88), SIDE * .3535
SKIN, HAIR, EDGE, LINE, LASH, IRIS = (255, 237, 231), (111, 99, 93), (75, 63, 57), (96, 44, 44), (60, 34, 34), (120, 80, 70)
BROW = (58, 44, 124)  # blue, unlike anything else on the face, so that brows can be counted without asking the code under test
BLUE, RED, WHITE, PINK, KEY = (90, 122, 176), (200, 70, 70), (246, 244, 240), (230, 60, 120), (0, 177, 64)
LAUGH = {'brow': (-4, -4), 'eyes': 'shut', 'mouth': 'open'}
BLANK = {**LAUGH, 'brow': (None, None)}
WHO = 1000001


def spot(x, y):
    """Hundredths of a head -> pixels of the whole figure: x from the middle of the face, y from the top of the hair."""
    return WIDE * .49 + x * HEAD / 100, TALL * .005 + y * HEAD / 100


@functools.lru_cache(None)
def girl(brow=(0, 0), old=False, eyes='open', iris=IRIS, mouth='flat', jaw=0, fringe=0, skin=SKIN, hair=HAIR, edge=EDGE, dress=BLUE, bow=None, hood=None):
    """A whole figure on nothing. brow: how much lower the left and the right one lie, None for none; old: the approved
    ones are still there as well; fringe: how much lower it hangs, 11 crosses the right brow."""
    im = Image.new('RGBA', (WIDE * 3, TALL * 3))
    draw, pen = ImageDraw.Draw(im), lambda w: max(1, round(w * HEAD * .03))
    at = lambda *points: [tuple(3 * v for v in spot(x, y)) for x, y in points]
    around = lambda x, y, a, b: at((x - a, y - b), (x + a, y + b))
    if hood:
        draw.polygon(at((-34, 92), (34, 92), (42, 128), (-42, 128)), fill=hood)
    draw.polygon(at((-41, 116), (41, 116), (52, 300), (33, 555), (-33, 555), (-52, 300)), fill=dress)
    draw.ellipse(around(0, 52, 47, 52), fill=hair)
    draw.rectangle(at((-11, 80), (11, 122)), fill=skin)
    draw.polygon(at((-11, 96), (11, 94), (11, 100), (-11, 105)), fill=tuple(round(v * .8) for v in skin))
    face = (-31, 28), (31, 28), (30, 72), (19 - jaw, 91), (0, 100 + jaw * .6), (jaw - 19, 91), (-30, 72)
    draw.polygon(at(*face), fill=skin)
    draw.line(at(*face[2:]), fill=LINE, width=pen(1.1))
    for eye in (-15, 15):
        if eyes == 'open':
            draw.ellipse(around(eye, 69.5, 6.6, 8), fill='white')
            draw.ellipse(around(eye, 69.5, 4.7, 7.5), fill=iris)
        draw.arc(around(eye, 67.4 if eyes == 'open' else 70.7, 7.5, 6.5), 195, 345, fill=LASH, width=pen(2))
    if mouth == 'open':
        draw.pieslice(around(0, 89, 7.7, 6), 0, 180, fill=(176, 66, 70))
    draw.line(at((-5, 89), (5, 89)), fill=LINE, width=pen(1.1))
    tips = [(x, y + fringe) for x, y in ((-25.4, 40), (-12, 31), (-2.8, 41), (8.3, 31.7), (16.5, 41.6), (26.5, 37))]
    draw.polygon(at((-41, 52), (-36, 14), (36, 14), (41, 52), (32.5, 63.5), *tips[::-1], (-33, 63.5)), fill=hair)
    draw.line(at(*tips), fill=edge, width=pen(1.4))
    for side, low in zip((-1, 1), brow):
        for y in {low, 0 if old else low} - {None}:
            draw.line(at(*((side * x, 1.5 + y + bend) for x, bend in ((8.4, 52), (15, 49.5), (21.8, 52.5)))), fill=BROW, width=pen(1.9), joint='curve')
    if bow:
        draw.polygon(at((26, 5), (45, -3), (45, 16), (26, 9), (12, 18), (12, -3)), fill=bow)
    return im.resize((WIDE, TALL), Image.Resampling.LANCZOS)


class Head:
    """An approved portrait, the square of it that is given to the model, and where the face is in that square."""

    def __init__(self, same_place=None, **look):
        self.whole = girl(**look)
        self.face = same_place.face if same_place else kit.find_face(self.whole)  # read off by eye where it is not found
        self.box = kit.head_box(self.whole.size, self.face)
        self.square, self.k = self.cut(self.whole), SIDE / (self.box[2] - self.box[0])
        self.here = (self.face[0] - self.box[1]) * self.k, (self.face[1] - self.box[1]) * self.k, (self.face[2] * WIDE - self.box[0]) * self.k

    def cut(self, whole):
        return kit.cut_square(whole, self.box, SIDE)

    def part(self, square, x0, y0, x1, y1):
        """A piece of a square, given in hundredths of a head."""
        (left, top), (right, bottom) = ((round((x - self.box[0]) * self.k), round((y - self.box[1]) * self.k)) for x, y in (spot(x0, y0), spot(x1, y1)))
        return np.asarray(square.convert('RGBA'))[top:bottom, left:right].astype(int)


APPROVED = Head()


def answer(head=APPROVED, off=(0, 0), scale=1, paler=0, noise=0, clear=False, **look):
    """What an image model sends back: the square on the grey it was shown on, or on nothing, now and then a little off, a
    little paler, never quite flat."""
    c = SIDE / 2
    im = head.cut(girl(**look)).transform((SIDE, SIDE), Image.Transform.AFFINE, (1 / scale, 0, c - (c + off[0]) / scale, 0, 1 / scale, c - (c + off[1]) / scale), Image.Resampling.BICUBIC)
    return im if clear else rough(kit.on(im), paler, noise)


def rough(im, paler=0, noise=0):
    a = np.asarray(im).astype(float) + paler + np.random.default_rng(7).normal(0, noise, (im.height, im.width, 3))
    return Image.fromarray(a.clip(0, 255).round().astype(np.uint8))


def ink(square, side, head=APPROVED):
    a = head.part(square, *((-31, 28, -1, 64), (1, 28, 31, 64))[side])
    return (a[..., 2] - a[..., 0] > 14) & (a[..., 3] > 200)


def brows(square, head=APPROVED):
    """How many strokes in the colour of the brows lie over each other above the left and above the right eye."""
    found = []
    for side in (0, 1):
        strokes = (np.diff(np.pad(ink(square, side, head), ((1, 0), (0, 0))).astype(int), axis=0) == 1).sum(0)
        strokes = strokes[strokes > 0]
        found.append(0 if len(strokes) < SIDE * .055 else 2 if (strokes > 1).mean() > .25 else 1)
    return found


def level(square, side):
    """How far below the top of the hair the outer and the inner half of a brow lie."""
    y, x = np.nonzero(ink(square, side))
    outer = (x < np.median(x)) == (side == 0)
    return [28 + y[half].mean() * 100 / HEAD / APPROVED.k for half in (outer, ~outer)]


def elsewhere(before, after, solid=-1):
    """Pixels of the whole figure that changed although they lie outside the face and the fringe right above it. The colour of
    a pixel that is hardly there does not count when only solid ones are asked for; how much of it is there always does."""
    face = Image.new('L', (WIDE, TALL))
    ImageDraw.Draw(face).polygon([spot(x, y) for x, y in ((-35, 24), (35, 24), (34, 74), (21, 97), (0, 105), (-21, 97), (-34, 74))], fill=255)
    a, b = np.asarray(before), np.asarray(after)
    return int((((a != b).any(2) & (a[..., 3] > solid) | (a[..., 3] != b[..., 3])) & (np.asarray(face) == 0)).sum())


class Expressions(unittest.TestCase):
    def draw(self, drawn, head=APPROVED):
        done, seen = kit.new_face(head.square, drawn, head.here)
        self.assertEqual(elsewhere(head.whole, kit.put_square(head.whole, done, head.box)), 0, 'hair, neck, clothes and background keep every pixel')
        return done, seen

    def assertDrawn(self, done, **look):
        """The features of the drawing are there, in their place, and the skin has the approved colour."""
        wanted = APPROVED.cut(girl(**look))
        for name, where in {'eyes': (-26, 60, 26, 80), 'mouth': (-12, 85, 12, 97)}.items():
            here, there = (np.argwhere(APPROVED.part(im, *where)[..., 1] < 120) * 100 / HEAD / APPROVED.k for im in (done, wanted))
            self.assertAlmostEqual(len(here) / len(there), 1, delta=.25, msg=name)
            self.assertLess(np.abs(here.mean(0) - there.mean(0)).max(), 1, name)
        for where in ((-6, 60, 6, 84), (-28, 60, -25, 72), (-24, 57, 24, 60)):
            self.assertLess(np.abs(APPROVED.part(done, *where) - (*SKIN, 255)).max(2).mean(), 5, 'skin')

    def test_a_new_expression_replaces_the_face_and_nothing_else(self):
        done, seen = self.draw(answer(paler=-20, noise=2, **LAUGH))  # drawn in another light and never quite flat
        self.assertTrue(seen['ok'], seen)
        self.assertEqual(brows(done), [1, 1])
        self.assertDrawn(done, **LAUGH)

    def test_brows_that_move_leave_nothing_behind(self):
        for low in ((3, 3), (-6, 2)):
            with self.subTest(low=low):
                done, seen = self.draw(answer(brow=low, mouth='open'))
                self.assertTrue(seen['ok'], seen)
                self.assertEqual(brows(done), [1, 1])
                for side in (0, 1):
                    self.assertAlmostEqual(np.mean(level(done, side)), np.mean(level(APPROVED.square, side)) + low[side], delta=.7)

    def test_a_brow_that_was_not_drawn_is_noticed(self):
        for brow, missing in {(None, -4): [True, False], (-4, None): [False, True]}.items():
            with self.subTest(brow=brow):
                seen = self.draw(answer(brow=brow, eyes='shut'))[1]
                self.assertEqual((seen['ok'], seen['missing']), (False, missing), seen)

    def test_brows_are_never_painted_in(self):
        """A drawing without them is refused, and what comes back shows exactly what was drawn."""
        done, seen = self.draw(answer(**BLANK))
        self.assertEqual((seen['ok'], seen['missing'], brows(done)), (False, [True, True], [0, 0]))

    def test_the_zone_leaves_room_around_the_brows_and_nothing_else(self):
        for look in ({}, {'fringe': 11}, {'hair': (222, 190, 140), 'edge': (170, 126, 84)}):
            with self.subTest(**look):
                head = Head(APPROVED, **look)
                zone = Image.fromarray(np.dstack([kit.face_zone(head.square, head.here) * 255] * 3).astype(np.uint8))
                for name, where, inside in (('brows with room to rise, sink and tilt', (-24, 46, 24, 60), True), ('eyes', (-22, 62, 22, 78), True), ('mouth', (-12, 85, 12, 94), True),
                                            ('crown', (-30, 5, 30, 30), False), ('chin', (-3, 100, 3, 106), False), ('hair at the sides', (-46, 40, -38, 80), False), ('and the other', (38, 40, 46, 80), False)):
                    self.assertEqual(head.part(zone, *where)[..., 0].mean() > 127, inside, name)
                    self.assertIn(head.part(zone, *where)[..., 0].mean(), (0, 255), name)

    def test_brows_and_the_fringe_in_front_of_them_come_from_one_drawing(self):
        """The strands around a brow are drawn together with it. The approved ones must not cut into them."""
        done, seen = kit.new_face(APPROVED.square, answer(fringe=2, **LAUGH), APPROVED.here)
        self.assertTrue(seen['ok'], seen)
        wanted = APPROVED.part(APPROVED.cut(girl(fringe=2, **LAUGH)), -20, 42, 20, 56)
        self.assertLess(np.abs(APPROVED.part(done, -20, 42, 20, 56) - wanted).max(2).mean(), 6)

    def test_the_drawing_gets_the_sharpness_of_the_portrait(self):
        coarse = lambda im: im.resize((SIDE // 3, SIDE // 3), Image.Resampling.LANCZOS).resize(im.size, Image.Resampling.LANCZOS)
        edge = lambda im: np.abs(np.diff(APPROVED.part(im, -26, 60, 26, 96)[..., 1], axis=0)).max()
        approved = coarse(APPROVED.square)
        soft, seen = kit.new_face(approved, answer(clear=True, **LAUGH), APPROVED.here, SIDE // 3)
        self.assertTrue(seen['ok'], seen)
        self.assertLess(edge(soft), edge(kit.new_face(approved, answer(clear=True, **LAUGH), APPROVED.here)[0]) * .8)

    def test_old_brows_beside_the_new_ones_are_refused(self):
        self.assertFalse(self.draw(answer(old=True, **{**LAUGH, 'brow': (-6, -6)}))[1]['ok'])

    def test_a_face_drawn_a_little_off_is_put_back(self):
        done, seen = self.draw(answer(off=(12, -8), clear=True, **LAUGH))
        self.assertTrue(seen['ok'], seen)
        self.assertDrawn(done, **LAUGH)

    def test_someone_else_is_refused(self):
        for name, drawn in {'other hair, face and skin': answer(mouth='open', jaw=5, hair=(222, 190, 140), edge=(170, 126, 84), skin=(250, 214, 190)),
                            'other chin': answer(jaw=8, **LAUGH), 'far too large': answer(scale=1.15, **LAUGH)}.items():
            with self.subTest(name):
                self.assertFalse(kit.new_face(APPROVED.square, drawn, APPROVED.here)[1]['ok'])

    def test_a_drawing_that_is_no_use_is_refused_with_reasons(self):
        for name, drawn in {'empty': Image.new('RGBA', (90, 160)), 'the same face again': answer()}.items():
            with self.subTest(name):
                seen = kit.new_face(APPROVED.square, drawn, APPROVED.here)[1]
                self.assertFalse(seen['ok'])
                self.assertTrue(seen['problems'] and all(seen['problems']))

    def test_a_drawing_on_grey_that_is_a_little_off_is_put_back(self):
        done, seen = self.draw(answer(off=(12, -8), **LAUGH))
        self.assertTrue(seen['ok'], seen)
        self.assertDrawn(done, **LAUGH)

    def test_old_brows_close_to_the_new_ones_are_refused(self):
        done, seen = self.draw(answer(old=True, **{**LAUGH, 'brow': (-3, -3)}))
        self.assertFalse(seen['ok'] and brows(done) != [1, 1], brows(done))

    def test_a_missing_brow_is_noticed_where_the_fringe_crosses_it(self):
        head = Head(fringe=11)
        done, seen = self.draw(answer(head, fringe=11, **{**LAUGH, 'brow': (-3, None)}), head)
        self.assertFalse(seen['ok'] and brows(done, head) != [1, 1], brows(done, head))

    def test_raised_brows_that_touch_dark_hair_are_recognised(self):
        dark = {'fringe': 10, 'hair': (52, 46, 54), 'edge': (26, 22, 30)}
        head = Head(**dark)
        done, seen = self.draw(answer(head, brow=(-8, -8), mouth='open', **dark), head)
        self.assertEqual((seen['ok'], brows(done, head)), (True, [1, 1]), seen)

    def test_a_face_with_another_skin_is_put_back_or_refused(self):
        # only the skin is darker, hair and clothes are not
        a = np.asarray(answer(**LAUGH)).astype(int)
        skin = np.abs(a - SKIN).max(2, keepdims=True) < 14
        done, seen = self.draw(Image.fromarray(np.where(skin, a - (15, 28, 37), a).astype(np.uint8)))
        if seen['ok']:
            self.assertDrawn(done, **LAUGH)

    def test_eyes_of_another_colour_are_refused(self):
        self.assertFalse(self.draw(answer(brow=(-3, -3), mouth='open', iris=(60, 110, 200)))[1]['ok'])

    def test_a_tanned_face_can_have_expressions_too(self):
        tan = {'skin': (214, 165, 135)}
        head = Head(APPROVED, **tan)
        done, seen = self.draw(answer(head, **tan, **LAUGH), head)
        self.assertEqual((seen['ok'], brows(done, head)), (True, [1, 1]), seen)


def wear(im, colour, *points):
    """A piece of cloth or a strand of hair on top of a figure, in hundredths of a head."""
    im = im.copy()
    ImageDraw.Draw(im).polygon([spot(x, y) for x, y in points], fill=colour + (255,))
    return im


def long_hair(im):
    for side in (-1, 1):
        im = wear(im, HAIR, *((side * x, y) for x, y in ((26, 40), (45, 46), (42, 190), (24, 190))))
    return im


class Outfits(unittest.TestCase):
    def dress(self, drawn, whole=APPROVED.whole, face=APPROVED.face, cloth=None):
        """(result, report). Nothing changes above the chin but where new cloth of the given colour stands up beside it: the
        face keeps every pixel, and where the join runs through hair both look the same."""
        done, seen = kit.new_clothes(whole, drawn, face)
        before, low = Image.new('RGBA', done.size), round(spot(0, 98)[1]) + seen['grown'][1]
        before.paste(whole, tuple(seen['grown']))
        before, after = (np.asarray(im).astype(int)[:low] for im in (before, done))
        off, inside = np.abs(before - after).max(2) * (np.maximum(before[..., 3], after[..., 3]) > 127), Image.new('L', done.size)
        ImageDraw.Draw(inside).polygon([(x + seen['grown'][0], y + seen['grown'][1]) for x, y in (spot(*p) for p in ((-31, 28), (31, 28), (30, 72), (19, 91), (0, 98), (-19, 91), (-30, 72)))], fill=255)
        self.assertEqual(int(off[np.asarray(inside)[:low] > 0].sum()) if seen['ok'] else 0, 0, 'every pixel of the face')
        new = off > 20
        if cloth:
            new &= ~kit._grow((np.abs(after[..., :3] - cloth).max(2) < 20) & (after[..., 3] > 127), 3)
        if seen['ok']:
            self.assertEqual(int(new.sum()), 0, 'the head looks the same')
        return done, seen

    def count(self, im, colour):
        return int(((np.abs(np.asarray(im).astype(int)[..., :3] - colour).max(2) < 30) & (np.asarray(im)[..., 3] > 127)).sum())

    def test_new_clothes_come_under_the_very_same_head(self):
        sheet = Image.new('RGBA', (WIDE * 2, TALL * 2))  # drawn larger, a little to the side and with other brows
        sheet.paste(girl(dress=RED, brow=(3, 3)).resize(sheet.size, Image.Resampling.LANCZOS), (9, 6))
        done, seen = self.dress(sheet)
        self.assertTrue(seen['ok'], seen)
        x, y = seen['grown']
        done = done.crop((x, y, x + WIDE, y + TALL))
        for ground in ((255, 255, 255), (20, 20, 24)):
            off = np.abs(np.asarray(kit.on(done, ground)).astype(int) - np.asarray(kit.on(girl(dress=RED), ground)))
            self.assertLess(off.mean(), 1.5, 'the new clothes, as large as the approved ones and in the same place')

    def test_a_drawing_that_does_not_fit_the_head_is_refused(self):
        hat = wear(girl(dress=RED), PINK, (-60, 14), (60, 14), (40, 4), (30, -.4), (-30, -.4), (-40, 4))
        for name, drawn, why in (('another shape', girl(dress=RED).resize((round(WIDE * 1.4), TALL)), '大小或角度'), ('a hat', hat, '帽子'),
                                 ('half the clothes', wear(girl(dress=RED), KEY, (-60, 200), (60, 200), (60, 570), (-60, 570)), '残缺')):
            with self.subTest(name):
                if name == 'half the clothes':
                    drawn = kit.key_out(kit.on(drawn, KEY).convert('RGBA'), KEY)
                seen = self.dress(drawn)[1]
                self.assertFalse(seen['ok'])
                self.assertIn(why, '、'.join(seen['problems']))
        for name, drawn in {'nothing at all': Image.new('RGBA', (300, 600)), 'no head': girl(dress=RED).crop((0, round(spot(0, 130)[1]), WIDE, TALL))}.items():
            with self.subTest(name), self.assertRaisesRegex(ValueError, '脸'):
                self.dress(drawn)

    def test_a_pale_hood_behind_the_neck_gets_no_dark_edge(self):
        done, seen = self.dress(girl(dress=RED, hood=WHITE), cloth=WHITE)
        self.assertTrue(seen['ok'], seen)
        for x, top in ((-26, 101), (-32, 94)):  # behind the hair, and beside it where it stands up higher than the chin
            (x, top), low = spot(x, top), spot(x, 113)[1]
            edge = np.asarray(done).astype(int)[round(top):round(low), round(x)]
            self.assertGreater(edge[edge[:, 3] > 100][:, :3].min(), 225)
            self.assertGreater((edge[:, 3] > 200).mean(), .9)

    def test_nothing_of_the_old_clothes_is_left_at_the_neck(self):
        """The join follows the chin where a scarf covers the neck, and lies above an old collar where the neck is bare."""
        collar = wear(girl(), PINK, (-24, 101), (-10, 104), (-10, 118), (-30, 118))
        done, seen = self.dress(girl(dress=RED), whole=collar)
        self.assertEqual((seen['ok'], self.count(done, PINK)), (True, 0), seen)
        scarf = wear(girl(dress=RED), PINK, (-24, 97), (0, 99), (24, 97), (32, 124), (-32, 124))
        done, seen = self.dress(scarf, cloth=PINK)
        self.assertTrue(seen['ok'], seen)
        (left, top), (right, low) = spot(-10, 103), spot(10, 115)
        bare = np.asarray(done).astype(int)[round(top):round(low), round(left):round(right), :3]
        self.assertLess(np.abs(bare - PINK).max(), 40, 'the scarf up to the chin')

    def test_long_hair_goes_on_below_the_join(self):
        whole = long_hair(girl())
        done, seen = self.dress(long_hair(girl(dress=RED)), whole=whole)
        self.assertTrue(seen['ok'], seen)
        self.assertLess(np.abs(np.asarray(kit.on(done)).astype(int) - np.asarray(kit.on(long_hair(girl(dress=RED))))).mean(), 1.5)
        self.assertIn('截断', '、'.join(self.dress(girl(dress=RED), whole=whole)[1]['problems']))

    def test_clothes_in_the_colour_of_hair_or_skin_are_clothes(self):
        """Told apart by where both pictures are the same, not by the colour alone."""
        scarf = lambda im, colour: wear(im, colour, (-24, 97), (0, 99), (24, 97), (32, 124), (-32, 124))
        for name, whole, drawn in (('a scarf like the hair', girl(), scarf(girl(dress=RED), HAIR)), ('a scarf like the skin', girl(), scarf(girl(dress=RED), (250, 226, 214))),
                                   ('an old collar like the hair', scarf(girl(), HAIR), girl(dress=RED)), ('a scarf between long hair', long_hair(girl()), scarf(long_hair(girl(dress=RED)), HAIR))):
            with self.subTest(name):
                done, seen = kit.new_clothes(whole, drawn, APPROVED.face)
                self.assertTrue(seen['ok'], seen)
                x, y = seen['grown']
                off = np.abs(np.asarray(kit.on(done.crop((x, y, x + WIDE, y + TALL)))).astype(int) - np.asarray(kit.on(drawn))).max(2)
                self.assertEqual(int((off[round(spot(0, 101)[1]):] > 60).sum()), 0, 'everything below the chin is as it was drawn')

    def raised(self, im, sleeve, off=(0, 0), bare=0):
        """A hand at the cheek on an arm that comes up from the elbow, its outline around it. bare: how much of the arm the
        sleeve leaves free."""
        im, (x, y) = im.copy(), off
        draw, line = ImageDraw.Draw(im), max(1, round(.02 * HEAD))
        for points, fill in ((((-62, 150), (-44, 158), (-38 + .28 * bare, 104 - bare), (-52 + .28 * bare, 98 - bare)), sleeve), (((-50 + .28 * bare, 99 - bare), (-40 + .28 * bare, 103 - bare), (-22, 74), (-25, 58), (-34, 60)), SKIN)):
            points = [spot(a + x, b + y) for a, b in points]
            draw.polygon(points, fill=fill + (255,))
            draw.line(points + points[:1], fill=LINE + (255,), width=line)
        return im

    def test_a_hand_at_the_face_stays_in_one_piece(self):
        """The arm crosses the join. Drawn a little elsewhere and in another shade than the face, it must not come out torn, cut
        or doubled, and nothing of the old sleeve stays at the wrist."""
        whole = self.raised(girl(), PINK)
        for off, bare in (((0, 0), 0), ((1.5, -1), 0), ((-1.5, 1.5), -8), ((0, 0), -8)):
            with self.subTest(off=off, bare=bare):
                a = np.asarray(self.raised(girl(dress=RED), WHITE, off, bare)).astype(int)
                hand = (np.abs(a[..., :3] - SKIN) < 8).all(2) & (np.arange(WIDE) < spot(-31, 0)[0])
                a[..., :3] = np.where(hand[..., None], a[..., :3] - (4, 11, 13), a[..., :3])
                done, seen = kit.new_clothes(whole, Image.fromarray(a.clip(0, 255).astype(np.uint8), 'RGBA'), APPROVED.face)
                self.assertTrue(seen['ok'], seen)
                x, y = seen['grown']
                part = tuple(round(v) for v in (*spot(-58, 54), *spot(-21, 97)))
                hand = np.asarray(done.crop((part[0] + x, part[1] + y, part[2] + x, part[3] + y))).astype(int)
                skin = (np.abs(hand[..., :3] - SKIN).max(2) < 26) & (hand[..., 3] > 200)
                parts = [n for _, n in kit._parts(skin, 8) if n > .002 * HEAD * HEAD]
                self.assertLessEqual(len(parts), 2, f'the hand, and the cheek beside it: {parts}')
                self.assertEqual(self.count(done, PINK), 0, 'nothing of the old sleeve')
                rows = [row[skin[i]] for i, row in enumerate(hand[..., :3]) if skin[i].sum() > 3]
                steps = np.abs(np.diff([np.median(row, 0) for row in rows], axis=0)).max()
                self.assertLess(steps, 5, 'no step in the shade of the skin')

    def test_a_drawing_with_everything_a_little_out_of_place_fits(self):
        """Jaw, hair and neck lie elsewhere than in the portrait, each by another amount: no second chin, no broken strand."""
        y, x = np.mgrid[:TALL, :WIDE].astype(np.float32)
        a = np.asarray(long_hair(girl(dress=RED))).astype(np.float32)
        u, v = x + .026 * HEAD * np.sin(y / HEAD * 2.4 + 1), y - .03 * HEAD * np.cos(x / HEAD * 2.1 - 2.8) * np.clip(y / HEAD, 0, 1)
        i, j = u.round().astype(int).clip(0, WIDE - 1), v.round().astype(int).clip(0, TALL - 1)
        drawn, truth = Image.fromarray(a[j, i].astype(np.uint8), 'RGBA'), long_hair(girl(dress=RED))
        done, seen = kit.new_clothes(long_hair(girl()), drawn, APPROVED.face)
        self.assertTrue(seen['ok'], seen)
        gx, gy = seen['grown']
        done = done.crop((gx, gy, gx + WIDE, gy + TALL))
        off = lambda im: np.abs(np.asarray(kit.on(im)).astype(int) - np.asarray(kit.on(truth))).max(2)[:round(spot(0, 112)[1])]
        self.assertLess((off(done) > 60).sum(), .2 * (off(drawn) > 60).sum(), 'head, neck and the hair beside them')
        chin = np.abs(np.asarray(done)[round(spot(0, 92)[1]):round(spot(0, 110)[1]), round(spot(0, 0)[0]), :3].astype(int) - LINE).max(1) < 60
        self.assertEqual(int((np.diff(np.pad(chin, 1).astype(int)) == 1).sum()), 1, 'one line of the chin')

    def test_wide_sleeves_do_not_move_the_person(self):
        """The game puts the middle of a picture in its place, so it grows to both sides alike."""
        sheet = Image.new('RGBA', (WIDE + 160, TALL + 20))
        sheet.paste(girl(dress=RED), (80, 0))
        sheet = wear(sheet, PINK, *((x + 80 / HEAD * 100, y) for x, y in ((30, 130), (180, 260), (160, 290), (30, 200))))
        done, seen = self.dress(sheet)
        self.assertTrue(seen['ok'], seen)
        self.assertGreater(seen['grown'][0], 20)
        self.assertEqual(done.width, WIDE + 2 * seen['grown'][0])
        self.assertGreater(self.count(done, PINK), .9 * self.count(sheet, PINK), 'the whole sleeve')


class Portraits(Workspace):
    """The tools themselves, from the picture file to the mod."""
    tables = {'PersonCfg': {WHO: {'id': WHO, 'name': '林小雨', 'gender': 2, 'url': [], 'url2': []}}}

    def setUp(self):
        super().setUp()
        author, cut, here = studio_author.Author.around(self.store), kit.cut_square, art._here
        self.get_studio, self.session = lambda: author, SimpleNamespace(work=self.root / 'work', data={'project': self.project.id})
        self.asked, self.wish = [], ''
        self.assistant = SimpleNamespace(settings=dict, comfy=lambda: SimpleNamespace(cut_out=Mock(side_effect=comfy.ComfyError('未找到 ComfyUI。'))), ask=lambda s, given: self.asked.append(given) or self.wish, _put=Mock())
        for module, name, small in ((kit, 'cut_square', lambda im, box, to=SIDE: cut(im, box, to)), (art, '_here', lambda job, width: tuple(v * SIDE / 1024 for v in here(job, width)))):
            patcher = patch.object(module, name, small)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tool(self, name, /, **given):
        got = art.CALLS[name]['run'](self, given)
        return json.loads(got['_content'][0]['text']) if '_content' in got else got

    def file(self, im, name='picture.png'):
        im.save(self.root / name)
        return str(self.root / name)

    def has(self, *pictures):
        """Portraits the author has imported before: (picture, outfit, expression, name)."""
        for im, outfit, face, name in pictures:
            data = io.BytesIO()
            im.save(data, 'PNG')
            self.store.import_image({'projectId': self.project.id, 'kind': 'portrait', 'name': name, 'data': base64.b64encode(data.getvalue()).decode(), 'personId': WHO, 'faceId': face, 'cloth': outfit, 'grade': 2})

    def load(self, url):
        with Image.open(self.store.asset(self.project.id, url)) as im:
            return im.convert('RGBA')

    def picture(self, outfit=0, face=0):
        row = self.read('ModFaceCfg').get(str(WHO * 1000 + outfit * 100 + face))
        return row and self.load(row['icon'])

    def order(self, kind, **more):
        return self.tool('prepare_portrait', kind=kind, person='林小雨', **more)

    def laugh(self, results, **order):
        """An expression whose drawing is taken as it is, for tests about the mod alone."""
        job, file = self.order('expression', expressions=['高兴'], **order)['job'], self.file(answer(clear=True, **LAUGH), 'laugh.png')
        with patch.object(kit, 'new_face', lambda square, drawn, here, fine=None: (drawn, {'ok': True, 'problems': [], 'missing': [False, False]})):
            return self.tool('finish_portrait', job=job, results=[{'expression': name, 'file': file} for name in results])

    def assertOnlyFaceChanged(self, before, after):
        self.assertEqual(elsewhere(before, after, solid=127), 0)

    def test_a_drawing_without_brows_goes_back_and_only_the_author_can_take_it(self):
        self.has((girl(), 0, 0, '默认'))
        job, blank = self.order('expression', expressions=['生气'])['job'], [{'expression': '生气', 'file': self.file(answer(**BLANK))}]
        for time in (1, 2, 3):
            got = self.tool('finish_portrait', job=job, results=blank)
            self.assertEqual((got['imported'], self.picture(face=2)), (0, None))
            self.assertIn('redo', got['results'][0])
            self.assertEqual('stop' in got['results'][0], time == 3)
        self.assertEqual(self.asked, [])
        self.assertEqual((self.tool('finish_portrait', job=job, results=blank, accept=True)['imported'], len(self.asked)), (0, 1), 'the assistant alone cannot let it pass')
        self.wish = 'use'
        self.assertEqual(self.tool('finish_portrait', job=job, results=blank, accept=True)['imported'], 1)
        self.assertOnlyFaceChanged(girl(), self.picture(face=2))

    def test_the_mask_shows_what_is_drawn_anew(self):
        self.has((girl(), 0, 0, '默认'))
        order = self.order('expression', expressions=['生气', '微笑'])
        with Image.open(order['mask']) as mask, Image.open(order['picture']) as shown:
            clear = np.asarray(mask)[..., 3] == 0
            self.assertEqual((mask.mode, mask.size), ('RGBA', shown.size))
            self.assertTrue((clear == kit.face_zone(APPROVED.square, APPROVED.here)).mean() > .995)
        for name, edit in order['edits'].items():
            self.assertRegex(edit['prompt'], 'eyebrow.*fringe', name)
            self.assertIn('brow', edit['prompt'].split('New expression:')[1].split('.')[0], name + ' says how the brows lie')

    def test_one_bad_picture_does_not_hold_the_others_up(self):
        self.has((girl(), 0, 0, '默认'))
        got = self.tool('finish_portrait', job=self.order('expression', expressions=['高兴'])['job'], results=[
            {'expression': '生气', 'file': str(self.root / 'nowhere.png')}, {'expression': '难过', 'file': self.file(Image.new('L', (1, 1), 230), 'dot.png')}, {'expression': '高兴', 'file': self.file(answer(**LAUGH))}])
        self.assertEqual([r['ok'] for r in got['results']], [False, False, True])
        self.assertTrue(all(r.get('problems') for r in got['results'][:2]))
        self.assertEqual((got['imported'], sorted(self.read('ModFaceCfg'))), (1, ['1000001000', '1000001001']))

    def test_a_new_outfit_keeps_the_head_and_brings_the_expressions_along(self):
        self.has((girl(), 0, 0, '默认'), (girl(**LAUGH), 0, 1, '高兴'))
        job = self.order('outfit', look='red dress', name='冬装')['job']
        got = self.tool('finish_portrait', job=job, results=[{'file': self.file(rough(kit.on(girl(dress=RED, brow=(3, 3)), KEY), noise=2))}])
        self.assertEqual((got['ok'], got['outfit'], got['name']), (True, 2, '冬装'), 'the game puts the first one on by itself at school')
        calm, laughing, head = self.picture(2), self.picture(2, 1), round(spot(0, 98)[1])
        solid = np.asarray(girl())[:head, :, 3] > 127
        self.assertTrue((np.asarray(calm)[:head] == np.asarray(girl())[:head])[solid].all())
        self.assertLess(np.abs(np.asarray(calm)[round(spot(0, 300)[1]), round(spot(0, 0)[0])].astype(int) - (*RED, 255)).max(), 8)
        self.assertOnlyFaceChanged(calm, laughing)
        self.assertLess(np.abs(APPROVED.part(APPROVED.cut(laughing), -26, 44, 26, 95) - APPROVED.part(APPROVED.cut(girl(**LAUGH)), -26, 44, 26, 95)).mean(), 2)
        self.assertEqual(self.load(self.read('PersonCfg')[str(WHO)]['url2'][0]).tobytes(), girl().tobytes(), 'the first outfit stays the default')

    def test_a_new_portrait_stands_where_the_game_puts_people(self):
        job = self.tool('prepare_portrait', kind='portrait', group='中学女', stage='中学')['job']
        got = self.tool('finish_portrait', job=job, results=[{'file': self.file(kit.on(girl(), KEY))}], name='周晚晴')
        row = self.read('PersonCfg')[str(got['person'])]
        im, (x, y, s), (top, head, bubble) = self.load(row['url2'][0]), row['urlParm2'], kit.STAGE['中学女']
        hair, chin, middle = kit.find_face(im)
        self.assertEqual((row['name'], row['bubbleParm2'], im.getpixel((0, 0))[3]), ('周晚晴', [bubble], 0))
        for is_, should in ((50 + y + (im.height / 2 - hair) * s, top), ((chin - hair) * s, head), (x + (middle - .5) * im.width * s, 0)):
            self.assertAlmostEqual(is_, should, delta=4)
        self.assertEqual([self.load(row['url2'][0].replace('.png', tail + '.png')).height for tail in ('_head', '_half')], [450, 1000])

    # ── cutting out ──
    def test_a_flat_background_goes_without_a_rim(self):
        for key, dress in zip(art.KEYS.values(), (BLUE, BLUE, RED)):
            with self.subTest(key=key):
                figure = girl(dress=dress)
                out = art.cut_out(self, {}, rough(kit.on(figure, key), noise=3))[0]
                alpha = np.asarray(figure)[..., 3]
                rim = np.asarray(Image.fromarray(((alpha > 3) & (alpha < 252)).astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(5))) > 0
                for ground in ((255, 255, 255), (20, 20, 24)):
                    off = np.abs(np.asarray(kit.on(out, ground)).astype(int) - np.asarray(kit.on(figure, ground))).max(2)
                    self.assertLess(off[rim].mean(), 7, 'edges')
                    self.assertLess(off[~rim].max(), 25, 'nothing eaten away, nothing left behind')

    def test_bars_beside_a_narrow_drawing_are_no_background(self):
        for ground in ((255, 255, 255), (0, 0, 0)):
            with self.subTest(ground=ground):
                figure = kit.on(kit.roomy(girl()), KEY)
                im = Image.new('RGB', (figure.width + 60, figure.height + 24), ground)
                im.paste(figure, (30, 12))
                out = kit.trim(art.cut_out(self, {}, im)[0])
                self.assertLess(max(abs(a - b) for a, b in zip(out.size, kit.trim(girl()).size)), 4)

    def test_green_between_strands_goes_and_green_that_is_painted_stays(self):
        im = kit.on(girl(), KEY)
        draw, (x, y) = ImageDraw.Draw(im), spot(-40, 60)
        mixed = tuple(round(.7 * a + .3 * b) for a, b in zip(HAIR, KEY))
        draw.line((x, y, x + 1, y + 16), fill=mixed, width=2)
        band = tuple(round(v) for v in (*spot(-30, 300), *spot(30, 330)))
        draw.rectangle(band, fill=(120, 190, 110))
        out = np.asarray(art.cut_out(self, {}, im)[0]).astype(int)
        lean = lambda part: (part[..., 1] - np.maximum(part[..., 0], part[..., 2]))[part[..., 3] > 60]
        self.assertLess(lean(out[round(y) - 2:round(y) + 20, round(x) - 4:round(x) + 6]).max(), 12, 'the gap has the colour of the hair')
        self.assertEqual(np.median(lean(out[band[1] + 4:band[3] - 4, band[0] + 4:band[2] - 4])), 70, 'the green band is still green')

    def test_a_thin_outline_keeps_its_own_colour(self):
        """No pixel of it is far from the ground. It must not be taken for some other dark colour of the picture."""
        im = Image.new('RGBA', (1500, 2400))
        draw = ImageDraw.Draw(im)
        draw.ellipse((300, 300, 1200, 2100), fill=SKIN + (255,), outline=(110, 52, 44, 255), width=5)
        draw.rectangle((600, 900, 900, 1500), fill=(24, 32, 51, 255))  # navy, darker still
        draw.rectangle((600, 1500, 900, 1600), fill=(30, 80, 180, 255))
        figure = im.resize((500, 800), Image.Resampling.LANCZOS)
        out = np.asarray(art.cut_out(self, {}, rough(kit.on(figure, KEY), noise=1))[0]).astype(int)
        y, x = np.mgrid[:800, :500]
        ring = np.abs(np.hypot((x - 249.5) / 149.2, (y - 399.5) / 299.2) - 1) < .005
        seen = out[ring & (out[..., 3] > 120) & (out[..., :3].max(2) < 170)][:, :3]
        self.assertGreater(len(seen), 600)
        self.assertGreater((seen[:, 0] - seen[:, 2] > 25).mean(), .97, 'dark red all the way round, neither navy nor blue')

    def test_enclosed_background_goes_and_pale_clothes_stay(self):
        im = Image.new('RGB', (240, 240), KEY)
        draw = ImageDraw.Draw(im)
        draw.ellipse((20, 20, 220, 220), fill=WHITE)
        draw.ellipse((90, 90, 150, 150), fill=KEY)  # between arm and body
        for x, y in ((4, 4), (232, 9), (120, 236)):
            draw.rectangle((x, y, x + 3, y + 3), fill=(150, 150, 150))  # dust
        out = art.cut_out(self, {}, im)[0]
        self.assertEqual([out.getpixel(at)[3] for at in ((120, 120), (5, 5), (233, 10), (121, 237))], [0, 0, 0, 0])
        self.assertEqual(out.getpixel((50, 120)), (*WHITE, 255))

    def test_every_kind_of_picture_file_can_be_cut_out(self):
        drawn, size = kit.on(girl(), KEY), kit.trim(girl()).size
        for name, im in {'palette.png': drawn.convert('P', palette=Image.Palette.ADAPTIVE), 'print.jpg': drawn.convert('CMYK'), 'large.webp': drawn.resize((WIDE * 2, TALL * 2)), 'clear.png': girl()}.items():
            with self.subTest(name):
                got = self.tool('cut_out', file=self.file(im, name))
                with Image.open(got['file']) as out:
                    k = 2 if 'large' in name else 1
                    self.assertEqual(out.mode, 'RGBA')
                    self.assertLess(max(abs(a / k - b) for a, b in zip(out.size, size)), 5)

    def test_files_that_are_no_pictures_are_named(self):
        self.file(girl())
        half = (self.root / 'picture.png').read_bytes()[:3000]
        for name, data in {'空.png': b'', '文字.png': '不是图片'.encode(), '半张.png': half}.items():
            (self.root / name).write_bytes(data)
        for name in ('空.png', '文字.png', '半张.png', '没有.png'):
            with self.subTest(name), self.assertRaisesRegex(studio_agent.AgentError, name):
                self.tool('cut_out', file=str(self.root / name))
        for name, im in {'透明.png': Image.new('RGBA', (300, 600)), '一点.png': Image.new('RGB', (1, 1), KEY)}.items():
            with self.subTest(name), self.assertRaisesRegex(Exception, '图片为空'):
                self.tool('cut_out', file=self.file(im, name))

    # ── one person, many pictures ──
    def test_an_expression_leaves_other_outfits_their_collar_and_bow(self):
        other = girl(dress=RED, bow=PINK)
        self.has((girl(), 0, 0, '默认'), (other, 1, 0, '校服'))
        self.laugh(['高兴'])
        self.assertOnlyFaceChanged(other, self.picture(1, 1))

    def test_a_first_expression_does_not_become_the_everyday_face(self):
        # someone who has no still picture of their own yet, like every original character with a moving portrait
        self.laugh(['高兴'], file=self.file(girl(), 'base.png'))
        everyday = APPROVED.cut(self.load(self.read('PersonCfg')[str(WHO)]['url2'][0]))
        self.assertLess(APPROVED.part(everyday, -18, 68, -12, 72)[..., 0].mean(), 200, 'the eyes are open')

    def test_a_school_uniform_is_the_one_of_the_game_and_nothing_else_is(self):
        self.has((girl(), 0, 0, '默认'), (girl(**LAUGH), 0, 1, '高兴'))
        kept = self.root / 'still.png'; girl().save(kept)
        with patch('portraits.stills', return_value=({0: kept}, None)) as asked:
            got = self.order('outfit', look='school uniform', name='校服')
            self.assertEqual(asked.call_args.args[1:4], (0, 1, 1), 'the protagonist in the uniform of the same school')
            for word in ('#759fc9', '#517599', 'one white side stripe', 'picture 2'): self.assertIn(word, got['prompt'])
            self.assertEqual(got['references'][0], got['picture']); self.assertTrue(os.path.isfile(got['references'][1]))
            self.assertLess(Image.open(got['references'][1]).height, girl().height, 'from the neck down: nobody else\'s face goes along')
            self.assertIn('track jacket', self.order('outfit', look='school uniform, winter jacket', name='冬季校服')['prompt'])
            plain = self.order('outfit', look='red dress', name='冬装'); self.assertNotIn('references', plain); self.assertNotIn('#759fc9', plain['prompt'])
        with patch('portraits.stills', side_effect=OSError):  # no picture of the game at hand: the words still say it
            got = self.order('outfit', look='school uniform', name='校服'); self.assertIn('#759fc9', got['prompt']); self.assertNotIn('references', got); self.assertNotIn('picture 2', got['prompt'])

    def test_a_new_outfit_never_takes_the_place_of_another(self):
        self.has((girl(), 0, 0, '默认'), (girl(dress=(60, 140, 90)), 1, 0, '校服'))
        self.write('ModFaceCfg', {})  # a mod written by hand names its outfits in the person alone
        before = self.read('PersonCfg')[str(WHO)]['url2']
        self.tool('finish_portrait', job=self.order('outfit', look='red dress')['job'], results=[{'file': self.file(kit.on(girl(dress=RED), KEY))}])
        self.assertEqual(self.read('PersonCfg')[str(WHO)]['url2'][:2], before)

    def test_two_outfits_ordered_together_both_arrive(self):
        self.has((girl(), 0, 0, '默认'))
        jobs = [(self.order('outfit', look=name, name=name)['job'], colour) for name, colour in (('红裙', RED), ('白裙', WHITE))]
        got = [self.tool('finish_portrait', job=job, results=[{'file': self.file(kit.on(girl(dress=colour), KEY))}])['outfit'] for job, colour in jobs]
        self.assertEqual(len(set(got)), 2)

    def test_an_outfit_can_start_from_another_one(self):
        self.has((girl(), 0, 0, '默认'), (girl(dress=RED), 1, 0, '校服'))
        with Image.open(self.order('outfit', outfit=1, look='the same with a jacket')['picture']) as shown:
            x, y = spot(0, 300)
            self.assertEqual(shown.convert('RGB').getpixel((round(x + (shown.width - WIDE) / 2), round(y + (shown.height - TALL) / 2))), RED)

    def test_green_clothes_are_not_taken_for_the_background(self):
        green = (16, 150, 72)
        self.has((girl(), 0, 0, '默认'))
        order = self.order('outfit', look='green tracksuit')
        with Image.open(order['picture']) as shown:
            key = shown.convert('RGB').getpixel((0, 0))
        got = self.tool('finish_portrait', job=order['job'], results=[{'file': self.file(kit.on(girl(dress=green), key))}])
        self.assertTrue(got['ok'], got)
        self.assertEqual(self.picture(got['outfit']).getpixel(tuple(map(round, spot(0, 300))))[3], 255)

    # ── the original's own people move ──
    def moving(self, flip=0):
        """An original person with a moving model, and what the renderer makes of it: three expressions in one frame."""
        row = {'id': 103, 'name': '罗小雨', 'gender': 2, 'birthday': [1995, 3, 2], 'url': [], 'url2': [], 'l2d': ['luo'], 'l2d2': ['luo2'], 'l2dParm2': [[.9, 12, -300, flip]], 'bubbleParm2': [941]}
        files = {}
        for face, look in {0: {}, 1: LAUGH, 6: {'brow': (2, 2)}}.items():
            framed = Image.new('RGBA', (WIDE + 60, TALL + 44))
            framed.paste(girl(**look), (24, 30))
            files[face] = self.root / f'still-{face}.png'
            (ImageOps.mirror(framed) if flip else framed).save(files[face])
        frame = [-200, -100, (WIDE + 60) * 2, (TALL + 44) * 2]
        for patcher in (patch.object(self.store, 'catalog_rows', lambda table, *_: {'103': row} if table == 'PersonCfg' else {}), patch.object(portraits, 'stills', lambda *_: (files, frame))):
            patcher.start()
            self.addCleanup(patcher.stop)
        real = self.get_studio()._load
        self.get_studio()._load = lambda pid, *more: (lambda project, doc: (project, {**doc, 'persons': {**doc.get('persons', {}), '103': row}}))(*real(pid, *more))
        return row, frame

    def on_stage(self, row, im):
        """Middle and lowest point of a still on the stage, as scene.js places it, and its height."""
        x, y, s = row['urlParm2']
        return x, 50 + y - im.height * s / 2, im.height * s

    def test_a_drawing_for_someone_who_moves_leaves_the_original_alone(self):
        for flip in (0, 1):
            with self.subTest(flip=flip):
                self.write('PersonCfg', {})
                self.write('ModFaceCfg', {})
                original, frame = self.moving(flip)
                order = self.tool('prepare_portrait', kind='expression', person='罗小雨', expressions=['生气'])
                self.assertIn('原人物不变', order['note'])
                got = self.tool('finish_portrait', job=order['job'], results=[{'expression': '生气', 'file': self.file(answer(brow=(3, 3), mouth='open'))}])
                self.assertEqual((got['imported'], '103' in self.read('PersonCfg')), (1, False), got)
                row = self.read('PersonCfg')[str(got['person'])]
                self.assertEqual((row['name'], row['gender'], row['birthday'], row['l2d2'], row['bubbleParm2']), ('罗小雨', 2, [1995, 3, 2], [], [941]))
                faces = {int(k) % 1000 for k in self.read('ModFaceCfg')}
                self.assertEqual(faces, {0, 1, 2, 6}, 'the new one and all the original has')
                still = self.load(row['url2'][0])
                self.assertLess(np.abs(np.asarray(kit.on(still)).astype(int) - np.asarray(kit.on(kit.trim(girl())))).mean() if still.size == kit.trim(girl()).size else 99, 2, 'the calm face stays the everyday look')
                # where the moving one stood: 2 model units per pixel, .9 stage units per model unit
                x, bottom, tall = self.on_stage(row, still)
                box, (x0, _, x1, y1) = kit.trim(girl()).size, girl().getchannel('A').point(lambda v: 255 if v > 10 else 0).getbbox()
                left = (24 + x0, WIDE + 60 - 24 - x1)[flip]
                middle = -200 * .9 + (left + box[0] / 2) * 1.8
                self.assertAlmostEqual(x, (1, -1)[flip] * (12 + middle), delta=2, msg='a mirrored one stands on the other side: the game turns its place with it')
                self.assertAlmostEqual(bottom, -300 - 100 * .9 + (TALL + 44 - 30 - y1) * 1.8, delta=2)
                self.assertAlmostEqual(tall, box[1] * 1.8, delta=2)
                again = self.tool('prepare_portrait', kind='expression', person='罗小雨', expressions=['微笑'])
                self.assertIn(str(got['person']), again['note'], 'the next one goes to the same person')

    def closer(self, im, one, other):
        """Whether a picture looks more like `one` than like `other`."""
        off = lambda like: np.abs(np.asarray(kit.on(kit.trim(im)).resize((96, 220))).astype(int) - np.asarray(kit.on(kit.trim(like)).resize((96, 220)))).mean()
        return off(one) < off(other)

    def test_what_was_drawn_first_stays_when_the_rest_follows(self):
        self.moving()
        order = self.tool('prepare_portrait', kind='expression', person='罗小雨', expressions=['高兴', '生气'])
        mine, angry = {'mouth': 'open', 'eyes': 'open'}, {'brow': (3, 3), 'mouth': 'open'}
        with patch.object(kit, 'new_face', lambda square, drawn, here, fine=None: (drawn, {'ok': True, 'problems': [], 'missing': [False, False]})):
            first = self.tool('finish_portrait', job=order['job'], results=[{'expression': '高兴', 'file': self.file(answer(clear=True, **mine), 'a.png')}])['person']
            url = lambda: self.read('ModFaceCfg')[str(first * 1000 + 1)]['icon']
            before = url()
            again = self.tool('finish_portrait', job=order['job'], results=[{'expression': '生气', 'file': self.file(answer(clear=True, **angry), 'b.png')}])
        self.assertEqual((again['person'], url()), (first, before))

    def test_several_orders_for_one_person_make_one_new_one(self):
        self.moving()
        for first in ('expression', 'outfit'):
            with self.subTest(first=first):
                self.write('PersonCfg', {})
                self.write('ModFaceCfg', {})
                faces = self.tool('prepare_portrait', kind='expression', person='罗小雨', expressions=['生气'])['job']
                clothes = self.tool('prepare_portrait', kind='outfit', person='罗小雨', look='red dress', name='红裙')['job']
                done = {}
                for kind in (first, 'outfit' if first == 'expression' else 'expression'):
                    done[kind] = self.tool('finish_portrait', job=faces, results=[{'expression': '生气', 'file': self.file(answer(brow=(3, 3), mouth='open'))}]) if kind == 'expression' else self.tool(
                        'finish_portrait', job=clothes, results=[{'file': self.file(kit.on(girl(dress=RED), KEY))}])
                who = done['outfit']['id']
                self.assertEqual((list(self.read('PersonCfg')), done['expression']['person']), ([str(who)], who))
                row = self.read('PersonCfg')[str(who)]
                added = len(row['url2']) - 1  # 1 is kept for the clothes of the school
                red, blue = (0, added) if first == 'outfit' else (added, 0)
                for slot, dress, other in ((red, RED, BLUE), (blue, BLUE, RED)):
                    self.assertTrue(self.closer(self.load(row['url2'][slot]), girl(dress=dress), girl(dress=other)), slot)
                self.assertIn(str(who * 1000 + blue * 100 + 2), self.read('ModFaceCfg'))

    def test_a_face_drawn_from_other_clothes_is_what_the_new_one_wears(self):
        self.moving()
        with patch.object(studio_agent.Studio if hasattr(studio_agent, 'Studio') else type(self.get_studio()), '_outfit', lambda *_: 2):
            order = self.tool('prepare_portrait', kind='expression', person='罗小雨', outfit=2, expressions=['生气'])
        got = self.tool('finish_portrait', job=order['job'], results=[{'expression': '生气', 'file': self.file(answer(brow=(3, 3), mouth='open'))}])
        self.assertEqual({int(k) % 1000 for k in self.read('ModFaceCfg')}, {0, 1, 2, 6}, got)

    def test_a_single_picture_does_not_take_a_moving_model_away(self):
        self.moving()
        studio, file = self.get_studio(), self.file(girl())
        told = studio.import_assets(self.project.id, [{'as': 'portrait', 'file': file, 'person': '罗小雨', 'expression': '高兴'}])['items'][0]
        self.assertIn('动态立绘', told['error'])
        self.assertNotIn('103', self.read('PersonCfg'))
        told = studio.import_assets(self.project.id, [{'as': 'portrait', 'file': file, 'person': '罗小雨', 'stage': '中学'}])['items'][0]
        self.assertIn('请告知作者', told['note'])

    def test_new_clothes_for_someone_who_moves_are_the_everyday_look_of_a_new_one(self):
        self.moving()
        order = self.tool('prepare_portrait', kind='outfit', person='罗小雨', look='red dress', name='红裙')
        got = self.tool('finish_portrait', job=order['job'], results=[{'file': self.file(kit.on(girl(dress=RED), KEY))}])
        row = self.read('PersonCfg')[str(got['id'])]
        self.assertEqual((got['ok'], got['expressions'], '103' in self.read('PersonCfg'), len(row['url2'])), (True, 2, False, 1), got)
        self.assertEqual({int(k) % 1000 for k in self.read('ModFaceCfg')}, {0, 1, 6})
        self.assertIn(str(got['id']), got['use'])

    def test_a_new_portrait_for_someone_who_moves_is_the_authors_choice(self):
        self.moving()
        with self.assertRaisesRegex(studio_agent.AgentError, '取消'):
            self.tool('prepare_portrait', kind='portrait', person='罗小雨')
        for self.wish, kept in (('new', None), ('replace', 103)):
            job = art._job(self, self.tool('prepare_portrait', kind='portrait', person='罗小雨')['job'])
            self.assertEqual((job['person'], job['name']), (kept, '罗小雨'))

    # ── scenes with known people in them ──
    def scene(self, *people, size=(1600, 900)):
        """A finished picture: (figure, how large, where its middle is), in warm light, on a plain ground."""
        im = Image.new('RGB', size, (120, 140, 150))
        for figure, k, x in people:
            part = figure.crop((0, 0, WIDE, round(spot(0, 260)[1])))
            part = part.resize((round(part.width * k), round(part.height * k)), Image.Resampling.LANCZOS)
            im.paste(part, (round(x - part.width / 2), 60), part)
        return Image.fromarray((np.asarray(im) * (1, .97, .92)).clip(0, 255).astype(np.uint8))

    def test_a_scene_is_drawn_after_the_approved_portraits(self):
        """Who moves in the game is shown as a still picture first; the sheet of each person goes to the model, and what makes
        them known is measured on it."""
        self.moving()
        self.has((girl(hair=(222, 190, 140), edge=(170, 126, 84), iris=(60, 110, 200)), 0, 0, '默认'))
        order = self.tool('prepare_portrait', kind='cg', people=[{'person': '罗小雨', 'doing': 'waves'}, '林小雨'], look='After school 罗小雨 waves to 林小雨 at the gate, warm evening light')
        self.assertEqual((list(order['people'].values()), len(order['references'])), (['罗小雨', '林小雨'], 2))
        self.assertNotRegex(order['prompt'], '罗小雨|林小雨', 'names would end up as writing in the picture')
        one, two = (next(line for line in order['prompt'].split('\n') if line.startswith(f'Image {n} ')) for n in (1, 2))
        self.assertRegex(one, 'hair .*#6[0-9a-f]{5}.*waves')
        self.assertRegex(two, 'hair .*(blond|yellow|beige|brown|olive).*eyes blue')
        with Image.open(order['references'][0]) as sheet:
            self.assertEqual(sheet.size, (1440, 1440))
            colours = np.asarray(sheet.convert('RGB')).reshape(-1, 3).astype(int)
        for colour in (HAIR, SKIN, BLUE):
            self.assertGreater((np.abs(colours - colour).max(1) < 12).mean(), .01, 'hair, skin and clothes as they are in the portrait')

    def test_people_with_the_same_hair_are_told_apart_in_a_scene(self):
        self.moving()
        self.has((girl(hair=(116, 102, 95), iris=(60, 110, 200)), 0, 0, '默认'))
        order = self.tool('prepare_portrait', kind='cg', people=['罗小雨', '林小雨'], look='two friends talk')
        one, two = girl(mouth='open'), girl(hair=(116, 102, 95), iris=(60, 110, 200), mouth='open')
        for left, right, first in ((one, two, '罗小雨'), (two, one, '林小雨')):
            with self.subTest(first=first), patch.object(art, '_grid', side_effect=AssertionError('both are there')):
                got = self.tool('finish_portrait', job=order['job'], results=[{'file': self.file(self.scene((left, 1.5, 480), (right, 1.5, 1120)))}], accept=True)
                self.assertTrue(got['ok'], got)
                self.assertNotIn('accepted', got, 'the eyes of both have the right colour')
        cgs = self.read('CGCfg')
        self.assertEqual(list(cgs), [str(got['cg'])], 'drawn once more it is still the same picture')
        self.assertEqual(self.load(cgs[str(got['cg'])]['urls'][0]).size, (2560, 1440))

    def test_by_number_the_original_comes_in_its_own_clothes(self):
        self.moving()
        order = self.tool('prepare_portrait', kind='outfit', person='罗小雨', look='red dress', name='红裙')
        self.tool('finish_portrait', job=order['job'], results=[{'file': self.file(kit.on(girl(dress=RED), KEY))}])
        for who, dress in (('罗小雨', RED), (103, BLUE), ('103', BLUE)):
            with self.subTest(who=who):
                sheet = self.tool('prepare_portrait', kind='cg', people=[who], look='reads a book')['references'][0]
                self.assertGreater(self.count(Image.open(sheet).convert('RGBA'), dress), 5000)

    def count(self, im, colour):
        return int((np.abs(np.asarray(im).astype(int)[..., :3] - colour).max(2) < 30).sum())

    def test_uniforms_get_the_place_the_game_uses_at_school(self):
        self.has((girl(), 0, 0, '默认'))
        self.assertEqual([self.order('outfit', look=look, name=name)['slot'] for look, name in (('red dress', '红裙'), ('school uniform', '校服'), ('swimsuit', '泳装'))], [2, 1, 3])
        for name in ('红裙', '校服', '泳装'):
            self.assertRegex(self.order('outfit', look=name, slot=5)['place'], '5')

    def test_the_protagonist_is_not_drawn_over(self):
        for who in ('主角', '旁白'):
            with self.subTest(who), self.assertRaisesRegex(studio_agent.AgentError, '主角与旁白'):
                self.tool('prepare_portrait', kind='expression', person=who)

    def test_an_unknown_name_does_not_hold_the_others_up(self):
        self.has((girl(), 0, 0, '默认'))
        got = self.laugh(['高兴', '开心极了', '生气'])
        self.assertEqual(([r['ok'] for r in got['results']], got['imported']), ([True, False, True], 2))

    def test_a_portrait_drawn_a_second_time_stays_one_person(self):
        job = self.tool('prepare_portrait', kind='portrait', group='中学女')['job']
        with patch.object(kit, 'half_picture', kit.head_picture):
            who = [self.tool('finish_portrait', job=job, results=[{'file': self.file(kit.on(girl(dress=dress), KEY))}], name='周晚晴')['person'] for dress in (RED, BLUE)]
        self.assertEqual(who[0], who[1])

    def test_oversized_and_damaged_pictures_are_explained(self):
        chunk = lambda kind, data: struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
        start = lambda side: b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', side, side, 8, 0, 0, 0, 0))
        for name, data in {'巨大.png': start(40000) + chunk(b'IDAT', zlib.compress(b'')), '损坏.png': start(64) + chunk(b'IDAT', zlib.compress(bytes(4160))[:9]) + bytes(12)}.items():
            (self.root / name).write_bytes(data)
            with self.subTest(name), self.assertRaisesRegex(studio_agent.AgentError, name):
                self.tool('cut_out', file=str(self.root / name))


if __name__ == '__main__':
    unittest.main()
