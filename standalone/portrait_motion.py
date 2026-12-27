"""The idle motion of the original Live2D figures, prepared once per model and outfit and drawn by the browser.

In a conversation the game moves a model in three ways only: the idle clip drives the breath, both eyes blink at random,
and the physics swings hair and clothes after those two. Expressions, outfits and hair are switched, never faded, and
nobody looks at the mouse. All of this is worked out here with Cubism Core, at the game's own 60 steps a second: every
visible mesh is followed through the first loop, through one settled loop and through one blink. The movement is then
written as a few shapes plus how much of each there is at any time, which the page adds up on the graphics card
(live-portrait-worker.js). A moving figure costs next to nothing, and no part of Cubism Core ever reaches the page.

The result travels as a picture: a PNG of one pixel with a private chunk, stored beside the expressions of the same
outfit under the number MOTION. That way it uses the route, the access check and the cache of every other portrait."""
from pathlib import Path
import json
import math
import struct
import time
import zlib

VERSION = 1
MOTION = 1000        # stands where the expression number stands in portrait-cache/<who>-<grade>-<outfit>-<expression>.png
FPS = 60             # of the game and of its physics
STEP = 3             # the motion table keeps every third step; the page interpolates
SPARSE = 4           # the other expressions move with the first one: every fourth row of theirs is enough to tell how
RISE = 18            # hair starts displaced and jumps in the first step, which the game hides behind the fade-in: here it rises over this many steps
SEAM = 45            # the settled loop runs into its own beginning over this many steps
AFTER = 150          # steps followed after a blink begins, until everything it set swinging is still
SCALE = 1500         # canvas units (2560 × 1440) per model unit, as most figures are placed
FINE = .15 / SCALE   # no vertex may be further off than this
SHAPES, LIDS = 16, 8 # at most this many shapes for the idle motion, and for a blink
WIDE = 2048          # of the picture sheet
# CubismAutoEyeBlinkInput at 60 frames a second: six steps to close, three closed, nine to open.
BLINK = [1.] + [1 - k / 6 for k in range(1, 7)] + [0.] * 3 + [k / 9 for k in range(1, 10)]
WINKS = [*range(len(BLINK)), *range(len(BLINK) + 3, AFTER, 9)]   # likewise the steps of the blink looked at for them


# ── Kept beside the pictures ──

def places(game, key):
    from storage_paths import game_cache
    home = game_cache(Path(game)); return home / 'portrait-cache' / f'{key}-{MOTION}.png', home / 'portrait-motion-status' / f'{key}.json'


def state(game, key):
    """What the page has to know to show this outfit moving; 'failed' when it could not be made; None when it has yet to be."""
    picture, note = places(game, key)
    try:
        row = json.loads(note.read_text(encoding='utf-8'))
        if row['version'] != VERSION: return None
        for name, size, stamp in row['sources']:
            found = (Path(game) / name).stat()
            if found.st_size != size or found.st_mtime_ns != stamp: return None
        if 'failed' in row: return 'failed' if time.time() - row['failed'] < 600 else None
        return {'path': 'portrait-cache/' + picture.name, 'view': row['view'], 'stamp': str(picture.stat().st_mtime_ns)}
    except (OSError, ValueError, KeyError, TypeError): return None


def prepare(reader, key, name, outfit, looks, faces, sources):
    """Make what is missing. The still pictures do not depend on it, so a failure is only written down and tried again later."""
    if state(reader.game, key): return
    from platform_support import replace_file
    picture, note = places(reader.game, key); note.parent.mkdir(parents=True, exist_ok=True)
    def write(path, data): fresh = path.with_suffix('.tmp'); fresh.write_bytes(data); replace_file(fresh, path)
    try: data, row = build(reader, name, {**outfit, **looks[faces[0]]}, looks, faces); write(picture, data)
    except Exception as error: row = {'failed': time.time(), 'why': (type(error).__name__ + ' ' + str(error))[-300:]}
    write(note, json.dumps({'version': VERSION, 'sources': sources, **row}, ensure_ascii=False).encode())


# ── What the game's own files say ──

def streamed(clip):
    """The curves of a compressed Unity clip: {binding: [(time, (a, b, c, d)), …]}."""
    data = clip['m_MuscleClip']['m_Clip']['data']['m_StreamedClip']['data']; raw = struct.pack(f'<{len(data)}I', *data); at, curves = 0, {}
    while at + 8 <= len(raw):
        time, count = struct.unpack_from('<fI', raw, at); at += 8
        if count > (len(raw) - at) // 20: raise ValueError('原版动画曲线损坏')
        for _ in range(count):
            index, *parts = struct.unpack_from('<I4f', raw, at); at += 20
            if math.isfinite(time) and time >= 0: curves.setdefault(index, []).append((time, parts))
    return curves


def value(curve, time):
    start, (a, b, c, d) = next((key for key in reversed(curve) if key[0] <= time), curve[0]); t = max(0., time - start)
    return ((a * t + b) * t + c) * t + d


def read(reader, name):
    """What moves this model: the idle curves by parameter, how long they run, how it blinks, and its physics."""
    _, root = reader.model_asset(name); names, eyes, found = {}, [], {}
    def visit(pointer, path=''):
        thing, frame = pointer.read(), None
        for part in thing.m_Component:
            item = part.component.deref()
            if item.type.name == 'Transform': frame = item.read()
            elif item.type.name == 'Animator': found['controller'] = item.read().m_Controller
            elif item.type.name == 'MonoBehaviour':
                kind = item.read().m_Script.read().m_ClassName
                if kind == 'CubismParameter': names[zlib.crc32(path.encode())] = thing.m_Name
                elif kind == 'CubismEyeBlinkParameter': eyes.append(thing.m_Name)
                elif kind in ('CubismPhysicsController', 'CubismAutoEyeBlinkInput'): found[kind] = item.read_typetree()
        for child in frame.m_Children if frame else []:
            item = child.read().m_GameObject; label = item.read().m_Name; visit(item, f'{path}/{label}' if path else label)
    visit(root)
    if 'controller' not in found: raise ValueError('人物缺少待机动画')
    tree, clips = found['controller'].deref().read_typetree(), found['controller'].read().m_AnimationClips
    layer = tree['m_Controller']['m_LayerArray'][0]['data']; machine = tree['m_Controller']['m_StateMachineArray'][layer['m_StateMachineIndex']]['data']
    state = machine['m_StateConstantArray'][machine['m_DefaultState']]['data']; clip = clips[state['m_BlendTreeConstantArray'][0]['data']['m_NodeArray'][0]['data']['m_ClipID']].deref().read_typetree()
    length = clip['m_MuscleClip']['m_StopTime'] - clip['m_MuscleClip']['m_StartTime']; keys = streamed(clip)
    if not 0 < length <= 60: raise ValueError('原版待机动画的时长无效')
    curves = {names[b['path']]: keys[i] for i, b in enumerate(clip['m_ClipBindingConstant']['genericBindings']) if b['path'] in names and i in keys}
    blink = found.get('CubismAutoEyeBlinkInput')
    return {'curves': curves, 'length': length, 'eyes': eyes, 'rig': (found.get('CubismPhysicsController') or {}).get('_rig'),
            'blink': {'mean': blink['Mean'], 'spread': blink['MaximumDeviation']} if blink and eyes else None}


# ── The game's physics ──

class Physics:
    """CubismPhysicsRig, step by step as in the game: every group of pendulums reads its inputs, swings, and writes its
    outputs, which the groups after it can already read. A model receives what the previous step worked out."""

    def __init__(self, rig, figure):
        self.figure = figure; at = figure.index; self.gravity = (rig['Gravity']['x'], -rig['Gravity']['y']); self.wind = (rig['Wind']['x'], rig['Wind']['y']); self.groups = []
        for row in rig['SubRigs']:
            place, turn = row['Normalization']['Position'], row['Normalization']['Angle']; ends = lambda v: (min(v['Minimum'], v['Maximum']), max(v['Minimum'], v['Maximum']), v['Default'])
            pulls = [(at[v['SourceId']], v['Weight'] / 100, v['SourceComponent'], 1 if v['IsInverted'] else -1) for v in row['Input'] if v['SourceId'] in at]
            gives = [(at.get(v['DestinationId']), v['ParticleIndex'], v['SourceComponent'], (v['TranslationScale']['x'], v['TranslationScale']['y'], v['AngleScale'])[v['SourceComponent']] * (-1 if v['IsInverted'] else 1), v['Weight'] / 100) for v in row['Output']]
            beads, down = [], 0.
            for i, v in enumerate(row['Particles']):
                down += v['Radius'] if i else 0; beads.append([0., down, 0., 0., *self.gravity, v['Mobility'], v['Delay'], v['Acceleration'], v['Radius']])
            self.groups.append((ends(place), ends(turn), pulls, gives, beads, .001 * place['Maximum'], [0.] * len(gives)))

    def copy(self):
        twin = object.__new__(Physics); twin.figure, twin.gravity, twin.wind = self.figure, self.gravity, self.wind
        twin.groups = [(a, b, c, d, [bead[:] for bead in beads], e, last[:]) for a, b, c, d, beads, e, last in self.groups]; return twin

    def pulled(self, i, now, ends):
        """CubismPhysicsMath.Normalize."""
        low, high = float(self.figure.low[i]), float(self.figure.high[i]); now = min(max(now, low), high); middle = (low + high) / 2; off = now - middle
        reach, limit = (ends[1] - ends[2], high - middle) if off >= 0 else (ends[0] - ends[2], low - middle)
        return now, off * reach / limit + ends[2] if limit else 0.

    def given(self, i, now, move, weight):
        move = min(max(move, float(self.figure.low[i])), float(self.figure.high[i])); return move if weight >= 1 else now * (1 - weight) + move * weight

    def step(self, values):
        """The parameters as the other scripts left them → what the model receives."""
        seen = [float(v) for v in values]; result = values.copy(); fine = 1 / FPS * 30
        for place, turn, pulls, gives, beads, still, last in self.groups:
            for j, (i, _, _, scale, weight) in enumerate(gives):
                if i is not None: result[i] = self.given(i, float(result[i]), last[j] * scale, weight)
        for place, turn, pulls, gives, beads, still, last in self.groups:
            x = y = angle = 0.
            for i, weight, kind, sign in pulls:
                seen[i], pull = self.pulled(i, seen[i], turn if kind == 2 else place); pull *= weight * sign
                if kind == 0: x += pull
                elif kind == 1: y += pull
                else: angle += pull
            lean = math.radians(-angle); x = x * math.cos(lean) - y * math.sin(lean); y = x * math.sin(lean) + y * math.cos(lean)
            top = beads[0]; top[0], top[1] = x, y; lean = math.radians(angle); down = math.sin(lean), math.cos(lean); heading = math.atan2(down[1], down[0])
            for above, bead in zip(beads, beads[1:]):
                was = bead[0], bead[1]; pace = bead[7] * fine; x, y = bead[0] - above[0], bead[1] - above[1]
                lean = math.remainder(heading - math.atan2(bead[5], bead[4]), math.tau) / 5; x = math.cos(lean) * x - y * math.sin(lean); y = math.sin(lean) * x + y * math.cos(lean)
                x += bead[2] * pace + (down[0] * bead[8] + self.wind[0]) * pace * pace; y += bead[3] * pace + (down[1] * bead[8] + self.wind[1]) * pace * pace
                far = math.hypot(x, y); x, y = (above[0] + x / far * bead[9], above[1] + y / far * bead[9]) if far > 1e-5 else (above[0], above[1])
                if abs(x) < still: x = 0.
                if pace: bead[2], bead[3] = (x - was[0]) / pace * bead[6], (y - was[1]) / pace * bead[6]
                bead[0], bead[1], bead[4], bead[5] = x, y, *down
            for j, (i, k, kind, scale, weight) in enumerate(gives):
                if i is None or not 1 <= k < len(beads): continue
                x, y = beads[k][0] - beads[k - 1][0], beads[k][1] - beads[k - 1][1]
                if kind == 2:
                    base = self.gravity if k < 2 else (beads[k - 1][0] - beads[k - 2][0], beads[k - 1][1] - beads[k - 2][1]); last[j] = math.remainder(math.atan2(y, x) - math.atan2(base[1], base[0]), math.tau)
                else: last[j] = y if kind else x
                seen[i] = self.given(i, seen[i], last[j] * scale, weight)
        return result


# ── Following the model ──

def shapes(moves, limit, fine=FINE):
    """moves: one row per moment, one column per number. → (amounts: moments × k, shapes: k × numbers), as few as keep every
    number within `fine`. Plain least squares would sacrifice a thin strand of hair to a wide coat, so what is still off
    counts for more on the next try."""
    import numpy as np
    weight = np.ones(moves.shape[1], np.float32); best = None
    for _ in range(6):
        part = moves * weight; values, vectors = np.linalg.eigh(part @ part.T); order = np.argsort(values)[::-1]; vectors = vectors[:, order[:max(1, int((values > values.max() * 1e-12).sum()))]]
        for k in range(1, min(limit, vectors.shape[1]) + 1):
            if k % 2 and k > 1 and k < limit: continue
            amounts = vectors[:, :k]; parts = amounts.T @ moves; off = np.abs(moves - amounts @ parts).max(0); worst = float(off.max())
            if best is None or worst < best[0]: best = worst, amounts, parts
            if worst <= fine: return amounts, parts, worst
        weight = weight * (1 + off / fine)
    return best[1], best[2], best[0]


def every_row(amounts, forms, seen, rows, count):
    """How much of each shape at every row, from a few rows and from what the first expression does in all of them."""
    import numpy as np
    full = np.stack([np.interp(np.arange(count), rows, amounts[:, k]) for k in range(amounts.shape[1])], 1); return full + (seen - full @ forms) @ np.linalg.pinv(forms, rcond=1e-3)


def trace(figure, source, base):
    """Every parameter at every step of two idle loops, and what one blink adds to them."""
    import numpy as np
    steps = round(source['length'] * FPS); physics = Physics(source['rig'], figure) if source['rig'] else None
    eyes = [figure.index[n] for n in source['eyes'] if n in figure.index]; curves = [(figure.index[n], c) for n, c in source['curves'].items() if n in figure.index]
    def before(i, open_=1.):
        row = base.copy()
        for at, curve in curves: row[at] = value(curve, i / FPS % source['length'])
        row[eyes] = open_; return row
    settled = steps + round(steps * .25); path, start = [], None
    for i in range(2 * steps):
        if i == settled and physics: start = physics.copy()
        path.append(physics.step(before(i)) if physics else before(i))
    still, closed = start, start and start.copy(); lids = np.zeros((AFTER, len(base)), np.float32); calm = before(settled)
    for i in range(AFTER):
        # Breathing stands still meanwhile: only what the blink itself does is wanted.
        shut = before(settled, BLINK[i] if i < len(BLINK) else 1.)
        lids[i] = closed.step(shut) - still.step(calm) if physics else shut - calm
    return np.array(path, np.float32), lids, path[settled]


def follow(figure, source, base, looks):
    """looks: one {parameter: value} per expression. → every distinct mesh once, with its movement, and per expression what is
    drawn in order: (mesh, opacity, opacity while blinking or None, blend: 0 over, 1 multiply, 2 add, only outside the
    clipping shapes, the clipping shapes)."""
    import numpy as np
    path, lids, middle = trace(figure, source, base); steps = len(path) // 2; every = np.arange(0, 2 * steps, STEP)
    touched = {i for i in range(len(base)) if np.ptp(path[:, i]) > 1e-6 or np.abs(lids[:, i]).max() > 1e-6}
    meshes, found, screens = [], {}, []
    for look in looks:
        fixed = [(figure.index[n], v) for n, v in look.items() if n in figure.index and figure.index[n] not in touched]
        def pose(row):
            row = row.copy()
            for i, v in fixed: row[i] = v
            figure.pose(row)
        # The same mesh in three poses tells whether another expression bends it differently.
        marks = []
        for row in (path[0], path[steps + steps // 2], middle + lids[8]): pose(row); marks.append(figure.memory.copy())
        # A few layers fade as the lids close; what is only there meanwhile counts as well.
        veil = np.empty((len(BLINK), figure.count), np.float32)
        for i in range(len(BLINK)): pose(middle + lids[i]); veil[i] = np.where(figure.dynamic & 1, figure.opacity, 0)
        pose(path[0]); order = figure.order.copy(); opacity = figure.opacity.copy(); fading = np.ptp(veil, 0) > .004
        drawn = sorted(np.nonzero(figure.shown() | fading & (figure.sizes > 0))[0], key=lambda d: order[d]); needed = list(dict.fromkeys([*drawn, *(m for d in drawn for m in figure.masks[d] if figure.sizes[m])])); fresh, own = [], {}
        for d in needed:
            bent = np.concatenate([m[figure.where([d])] for m in marks])
            twin = next((n for n in found.get(d, []) if np.abs(meshes[n]['bent'] - bent).max() < 2e-6), None)
            if twin is None:
                twin = len(meshes); meshes.append({'drawable': int(d), 'bent': bent, 'rank': (int(order[d]), len(screens))}); found.setdefault(d, []).append(twin); fresh.append(twin)
            own[d] = twin
        if fresh:
            whole = not screens; rows, blinks = (every, range(AFTER)) if whole else (every[::SPARSE], WINKS); spots = figure.where([meshes[n]['drawable'] for n in fresh])
            idle, wink = np.empty((len(rows), len(spots)), np.float32), np.empty((len(blinks), len(spots)), np.float32)
            for i, k in enumerate(rows): pose(path[k]); idle[i] = figure.memory[spots]
            pose(middle); calm = figure.memory[spots].copy()
            for i, k in enumerate(blinks): pose(middle + lids[k]); wink[i] = figure.memory[spots] - calm
            at = 0
            for n in fresh: size = 2 * int(figure.sizes[meshes[n]['drawable']]); meshes[n].update(whole=whole, idle=idle[:, at:at + size], wink=wink[:, at:at + size]); at += size
        screens.append([(own[d], float(opacity[d]), tuple(veil[:, d].round(3).tolist()) if fading[d] else None, 2 if figure.flags[d] & 1 else int(figure.flags[d]) >> 1 & 1, int(figure.flags[d]) >> 3 & 1, tuple(own[m] for m in figure.masks[d] if m in own)) for d in drawn])
    return meshes, screens


# ── Writing it down ──

def sheet(figure, drawables, files):
    """The parts of the original texture pages these drawables show, side by side on one page. → (page as premultiplied RGBA, {drawable: UVs})"""
    import numpy as np
    from PIL import Image
    pages = {}
    for page in sorted({int(figure.texture[d]) for d in drawables}):
        with Image.open(files[page]) as image: pages[page] = np.asarray(image.convert('RGBA'))
    spots = {}
    for d in drawables:
        high, wide = pages[int(figure.texture[d])].shape[:2]; at = figure.uvs[d] * (wide, -high) + (0, high); spots[d] = at
    # Parts that share pixels stay together; everything keeps a margin for the smaller sizes the graphics card derives.
    boxes = []
    for d in drawables:
        page = int(figure.texture[d]); high, wide = pages[page].shape[:2]; x0, y0 = np.floor(spots[d].min(0)).astype(int) - 4; x1, y1 = np.ceil(spots[d].max(0)).astype(int) + 4
        box = [page, max(0, int(x0)), max(0, int(y0)), min(wide, int(x1)), min(high, int(y1)), [d]]
        while True:
            clash = next((o for o in boxes if o[0] == page and o[1] < box[3] and box[1] < o[3] and o[2] < box[4] and box[2] < o[4] and
                          (max(o[3], box[3]) - min(o[1], box[1])) * (max(o[4], box[4]) - min(o[2], box[2])) <= (o[3] - o[1]) * (o[4] - o[2]) + (box[3] - box[1]) * (box[4] - box[2])), None)
            if not clash: break
            boxes.remove(clash); box = [page, min(clash[1], box[1]), min(clash[2], box[2]), max(clash[3], box[3]), max(clash[4], box[4]), clash[5] + box[5]]
        boxes.append(box)
    boxes.sort(key=lambda b: (b[2] - b[4], b[1] - b[3]))   # tallest first, each into the lowest gap that is wide enough
    wide = max(WIDE, max(b[3] - b[1] for b in boxes)); line = [(0, 0, wide)]; placed = []
    for box in boxes:
        w, h = box[3] - box[1], box[4] - box[2]; best = None
        for i, (x, _, _) in enumerate(line):
            if x + w > wide: continue
            top, j = 0, i
            while j < len(line) and line[j][0] < x + w: top = max(top, line[j][1]); j += 1
            if best is None or (top, x) < best: best = top, x
        top, x = best; placed.append((box, x, top)); fresh = []
        for left, y, right in line:
            if right <= x or left >= x + w: fresh.append((left, y, right)); continue
            if left < x: fresh.append((left, y, x))
            if right > x + w: fresh.append((x + w, y, right))
        fresh.append((x, top + h, x + w)); line = sorted(fresh)
    tall = max(top + b[4] - b[2] for b, _, top in placed); tall = (tall + 63) // 64 * 64; page = np.zeros((tall, wide, 4), np.uint8); uvs = {}
    for box, x, top in placed:
        part = pages[box[0]][box[2]:box[4], box[1]:box[3]]; page[top:top + part.shape[0], x:x + part.shape[1]] = part
        for d in box[5]: uvs[d] = (spots[d] + (x - box[1], top - box[2])) / (wide, tall)
    alpha = page[:, :, 3:4].astype(np.uint16); page[:, :, :3] = (page[:, :, :3] * alpha + 127) // 255
    return page, uvs


def channels(sets, boxes):
    """Give every group of clipping shapes one colour channel of the clipping picture. Two may share a channel when neither
    is anywhere near what the other clips. boxes: {set: (its own box, the box of what it clips)}."""
    apart = lambda a, b: a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]; used = []; result = {}
    for one in sets:
        for channel, others in enumerate(used):
            if all(apart(boxes[one][0], boxes[o][1]) and apart(boxes[o][0], boxes[one][1]) for o in others): others.append(one); result[one] = channel; break
        else: result[one] = len(used); used.append([one])
    return result


def packed(head, parts):
    """A PNG of one pixel that carries the data in a private chunk: head as JSON, then the parts, each compressed by itself."""
    body, at = [], 0; head = dict(head, parts={})
    for name, data in parts.items():
        data = bytes(data); small = zlib.compress(data, 6); head['parts'][name] = [at, len(small), len(data)]; body.append(small); at += len(small)
    text = json.dumps(head, separators=(',', ':')).encode(); chunk = lambda kind, data: struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0)) + chunk(b'lvPk', struct.pack('<I', len(text)) + text + b''.join(body)) + chunk(b'IDAT', zlib.compress(b'\0' * 5)) + chunk(b'IEND', b'')


def build(reader, name, look, looks, faces):
    """look: parameters of the outfit. looks: {weight of the expression: parameters}. faces: {expression of the editor: weight}. → (file, what the page has to know beforehand)"""
    import numpy as np
    from native_core import Figure
    asset, source = reader.extract(name), read(reader, name); figure = Figure(Path(asset['moc']).read_bytes(), reader.game); base = figure.rest.copy()
    for parameter, number in look.items():
        if parameter in figure.index: base[figure.index[parameter]] = number
    kinds = list(looks); meshes, screens = follow(figure, source, base, [looks[k] for k in kinds]); meshes = [dict(m, number=i) for i, m in enumerate(meshes)]
    lay = sorted(meshes, key=lambda m: m['rank']); sizes = [int(figure.sizes[m['drawable']]) for m in lay]; starts = np.concatenate([[0], np.cumsum(sizes)]).astype(int)
    if starts[-1] > 65535: raise ValueError('人物模型的顶点过多')
    idle = np.concatenate([m['idle'][::SPARSE] if m['whole'] else m['idle'] for m in lay], 1); wink = np.concatenate([m['wink'][WINKS] if m['whole'] else m['wink'] for m in lay], 1); first = idle[0].copy(); wink_moves = np.abs(wink).max() > 1e-6
    lead = np.repeat([m['whole'] for m in lay], np.array(sizes) * 2); seen, blinked = (np.concatenate([m[k] for m in lay if m['whole']], 1) for k in ('idle', 'wink')); near = np.arange(0, len(seen), SPARSE)
    few, forms, off = shapes(idle - first, SHAPES); sway = every_row(few, forms[:, lead], seen - first[lead], near, len(seen))
    if wink_moves: few, folds, slip = shapes(wink, LIDS); lids = every_row(few, folds[:, lead], blinked, WINKS, AFTER)
    else: lids, folds, slip = np.zeros((AFTER, 1)), np.zeros((1, idle.shape[1])), 0.
    # The settled loop runs into its own beginning; the first one starts from the pose of the still picture.
    long = source['length'] * FPS; rows = np.arange(len(sway)) * STEP; rise = np.minimum(1, rows / RISE); sway = sway * (rise * rise * (3 - 2 * rise))[:, None]
    for i, at in enumerate(rows):
        close = min(1., (at - (2 * long - SEAM)) / SEAM)
        if close > 0: close *= close * (3 - 2 * close); back = np.array([np.interp(at - long, rows, sway[:, k]) for k in range(sway.shape[1])]); sway[i] = sway[i] * (1 - close) + back * close
    if 2 * long > rows[-1]: sway = np.vstack([sway, [[np.interp(rows[-1] + STEP - long, rows, sway[:, k]) for k in range(sway.shape[1])]]])
    every = np.concatenate([forms, folds]); size = np.maximum(np.abs(every).max(1), 1e-9); count = len(every) + len(every) % 2; motion = np.zeros((starts[-1], count, 2), np.int16)
    for k, form in enumerate(every): motion[:, k] = np.rint(form / size[k] * 32767).reshape(-1, 2)
    page, uvs = sheet(figure, list(dict.fromkeys(m['drawable'] for m in lay)), asset['textures'])
    corner = np.zeros(starts[-1], np.dtype([('p', '<f4', 2), ('t', '<u2', 2)])); corner['p'] = first.reshape(-1, 2); corner['t'] = np.rint(np.clip(np.concatenate([uvs[m['drawable']] for m in lay]), 0, 1) * 65535)
    chosen = [figure.triangles[m['drawable']].astype(np.uint16) + int(starts[i]) for i, m in enumerate(lay)]; ends = np.concatenate([[0], np.cumsum([len(t) for t in chosen])]).astype(int); seat = {m['number']: i for i, m in enumerate(lay)}
    low, high, pad = (idle.min(0) + np.minimum(wink.min(0), 0)).reshape(-1, 2), (idle.max(0) + np.maximum(wink.max(0), 0)).reshape(-1, 2), 6 / SCALE
    def span(numbers):
        """The box these meshes never leave: [left, bottom, right, top]."""
        spots = np.concatenate([np.arange(starts[seat[n]], starts[seat[n] + 1]) for n in numbers]); return [float(v) for v in (*(low[spots].min(0) - pad), *(high[spots].max(0) + pad))]
    def joined(numbers):
        runs = []
        for n in numbers:
            a, b = int(ends[seat[n]]), int(ends[seat[n] + 1])
            if runs and runs[-1][0] + runs[-1][1] == a: runs[-1][1] += b - a
            elif b > a: runs.append([a, b - a])
        return runs
    pictures, seen, veils = [], [], []
    for screen in screens:
        groups = list(dict.fromkeys(masks for *_, masks in screen if masks)); boxes = {g: (span(g), span([n for n, *_, masks in screen if masks == g])) for g in groups}; channel = channels(groups, boxes); draws = []
        for n, opacity, veil, blend, outside, masks in screen:
            if veil and veil not in veils: veils.append(veil)
            state = [blend, channel[masks] if masks else -1, outside if masks else 0, round(opacity, 4), veils.index(veil) if veil else -1]
            for run in joined([n]):
                if draws and draws[-1][2:] == state and draws[-1][0] + draws[-1][1] == run[0]: draws[-1][1] += run[1]
                else: draws.append([*run, *state])
        pictures.append({'draws': draws, 'masks': [[channel[g], joined(g)] for g in groups]}); seen += [n for n, *_ in screen]
    box = span(list(dict.fromkeys(seen))); view = [box[0], box[1], box[2] - box[0], box[3] - box[1]]
    head = {'version': VERSION, 'model': name, 'view': view, 'page': [page.shape[1], page.shape[0]], 'corners': int(starts[-1]), 'shapes': count, 'idle': sway.shape[1], 'lids': lids.shape[1], 'rows': len(sway), 'rate': FPS / STEP,
            'loop': source['length'], 'blinks': source['blink'] if wink_moves else None, 'blinkRows': AFTER, 'blinkRate': FPS, 'blinkLength': (len(BLINK) - 1) / FPS, 'veils': veils, 'pictures': pictures, 'faces': {str(f): kinds.index(k) for f, k in faces.items()}}
    amounts = np.ascontiguousarray(sway * size[:sway.shape[1]], '<f4'), np.ascontiguousarray(lids * size[sway.shape[1]:sway.shape[1] + lids.shape[1]], '<f4')
    data = packed(head, {'corners': corner.tobytes(), 'motion': motion.astype('<i2').tobytes(), 'triangles': np.concatenate(chosen).astype('<u2').tobytes(), 'sway': amounts[0].tobytes(), 'lids': amounts[1].tobytes(), 'page': page.tobytes()})
    return data, {'view': view, 'model': name, 'error': [round(off * SCALE, 3), round(slip * SCALE, 3)]}
