"""Picture work for generated art: cut out, measure, line up, and put only the changed part of a face back.

Every number was measured on the original game's pictures. Pillow and numpy only; nothing here talks to a model, so the
same input always gives the same picture.
"""
import heapq
import io
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

LUM = np.array([.2126, .7152, .0722])
# Stage is 2560x1440 with y counted from the bottom: (top of the hair, hair-to-chin height, speech bubble)
STAGE = {'小学男': (896, 240, 880), '小学女': (863, 216, 860), '中学男': (978, 239, 960), '中学女': (958, 229, 950), '成年男': (1164, 262, 1150), '成年女': (1072, 248, 1060), '老人': (1000, 235, 990), '幼儿': (760, 222, 750)}
HEADS = {'小学男': 5.6, '小学女': 5.6, '中学男': 6.6, '中学女': 6.8, '成年男': 6.9, '成年女': 6.7, '老人': 6.3, '幼儿': 4.6}


# ── background ──
def key_out(im, key=None, inner=26, outer=70):
    """Flat background -> alpha. An edge pixel, and every pixel of a fine strand, is a mix of the figure and the background:
    of the colours the solid parts nearby have, the one that explains the mix best is taken for the figure's own, and how much
    of it is in the mix gives the alpha. So no coloured rim is left and dark strands do not turn green."""
    a = np.asarray(im.convert('RGB')).astype(np.float32)
    if key is None:
        key = np.median(np.concatenate([a[:8, :8], a[:8, -8:], a[-8:, :8], a[-8:, -8:]]).reshape(-1, 3), 0)
    key = np.asarray(key, np.float32)
    far = np.sqrt(((a - key) ** 2).sum(2))
    sure = _shrink(far > outer, 2)
    alpha, rgb = np.where(far < inner, 0, 1).astype(np.float32), a.copy()
    strong = key > (key.max() + key.min()) / 2  # a gap between strands may be half covered all over; it has the hue of the key
    lean = a[..., strong].min(2) - a[..., ~strong].max(2) if key.max() - key.min() > 130 else np.zeros(far.shape, np.float32)
    hue = (lean > 24) & sure & _grow(far < inner, max(3, .005 * im.height))
    # Deeper in, a thin line of it is what shines through between two strands or laces; what is broad is painted that way.
    shine = _thin(lean > (10 if strong.sum() == 1 else 30)) & sure & ~hue & _grow(far < inner, .012 * im.height)
    sure &= ~hue & ~shine
    ys, xs = np.nonzero(~sure & (far >= inner))
    solid = a[sure]
    if len(solid) < 400 or not len(ys):
        return Image.fromarray(np.dstack([rgb, alpha * 255]).round().astype(np.uint8), 'RGBA')
    # The colours the figure has where it ends, its outlines above all, and how common each of them is around every pixel. An
    # outline may be so thin that no pixel of it is far from the ground: what leans away from the key counts as well.
    rim = sure & ~_shrink(sure, max(3, round(.003 * im.height))) | ~sure & (far > 1.5 * outer) & (lean < -12)
    ends = a[rim]
    part = np.concatenate([solid[:: max(1, len(solid) // 12000)], ends[:: max(1, len(ends) // 48000)]])
    table = Image.fromarray(part[:len(part) // 20 * 20].reshape(-1, 20, 3).astype(np.uint8), 'RGB').quantize(64, Image.Quantize.MEDIANCUT)
    colours = np.array(table.getpalette()[:3 * 64]).reshape(-1, 3).astype(np.float32)
    colours = colours[:len(np.unique(np.asarray(table)))]
    which = np.asarray(im.convert('RGB').quantize(palette=table, dither=Image.Dither.NONE))
    small = (max(1, im.width // 4), max(1, im.height // 4))
    there = np.asarray(Image.fromarray((rim * 255).astype(np.uint8)).resize(small, Image.Resampling.BOX).filter(ImageFilter.BoxBlur(4))).astype(np.float32) + 2
    c, cost, mixes, left = a[ys, xs] - key, [], [], []
    near = np.minimum(ys // 4, small[1] - 1), np.minimum(xs // 4, small[0] - 1)
    for i, colour in enumerate(colours):
        around = np.asarray(Image.fromarray(((which == i) & rim).astype(np.uint8) * 255).resize(small, Image.Resampling.BOX).filter(ImageFilter.BoxBlur(4))).astype(np.float32)
        line = colour - key
        mix = np.clip((c @ line) / max(1, float(line @ line)), 0, 1)
        left.append(np.abs(c - mix[:, None] * line).max(1))
        mixes.append(mix)
        cost.append(left[-1] - 3 * np.log(around[near] / there[near] + .015))
    pick = np.argmin(cost, 0)
    mix, off, own = (*(np.take_along_axis(np.array(v), pick[None], 0)[0] for v in (mixes, left)), colours[pick])
    # Hardly any background in it, or it is no mix at all: the pixel's own colour is the figure's.
    through = shine[ys, xs]  # these stay closed and only lose the colour, where that is what the mix says
    whole = np.where(through, (mix > .97) | (off > 16), (mix > .93) | hue[ys, xs] & (off > 14))
    alpha[ys, xs] = np.where(whole | through, 1, np.clip((mix - .05) / .88, 0, 1))
    rgb[ys, xs] = np.where(whole[:, None], a[ys, xs], own)
    # Light the background throws on the outline: its strong channel comes down to the others.
    top = int(np.argmax(key)) if key.max() - key.min() > 130 and np.sort(key)[-2] < key.max() - 60 else None
    if top is not None:
        rest = np.delete(rgb, top, 2).max(2)
        rgb[..., top] = np.where((alpha == 1) & (~sure & _grow(alpha < .5, 3) | _thin(hue)), np.minimum(rgb[..., top], rest), rgb[..., top])
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha * 255]).round().astype(np.uint8), 'RGBA')


def flat_key(im):
    """The one strong colour (green, magenta, blue) a picture was drawn on, or None."""
    a = np.asarray(im.convert('RGB').resize((256, max(1, round(256 * im.height / im.width))))).astype(int)
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    key = np.median(edge, 0)
    if (np.abs(edge - key).max(1) < 30).mean() < .9:
        return None
    return key if key.max() - key.min() > 130 else None


def unframed(im):
    """Without the even bars some image models put beside or above a picture that is narrower than they can draw."""
    a = np.asarray(im.convert('RGB')).astype(np.int16)

    def bar(lines):  # how many lines from the rim on have one and the same colour
        even = (np.abs(lines - np.median(lines[0], 0)).max(2) < 14).mean(1) > .985
        return 0 if even.all() else int(even.argmin())
    left, right, top, low = (bar(p) for p in (a.transpose(1, 0, 2), a[:, ::-1].transpose(1, 0, 2), a, a[::-1]))
    more = max(2, round(.003 * max(im.size)))  # where the bar and the picture meet the two are mixed
    box = left and left + more, top and top + more, im.width - (right and right + more), im.height - (low and low + more)
    return im.crop(box) if box[2] - box[0] > .3 * im.width and box[3] - box[1] > .3 * im.height else im


def roomy(im, share=.4, rim=.02):
    """The figure with some room around it: image models cannot draw pictures that are much narrower, and wide sleeves need
    the space."""
    tall = round(im.height / (1 - 2 * rim))
    out = Image.new('RGBA', (max(round(share * tall), im.width + 2 * round(rim * tall)), tall))
    out.paste(im, ((out.width - im.width) // 2, (tall - im.height) // 2))
    return out


def transparent(im):
    return im.mode in ('RGBA', 'LA', 'P') and bool((np.asarray(im.convert('RGBA').getchannel('A')) < 200).mean() > .03)


def tidy(im, share=.004):
    """Loose specks left by a matting model go. What is larger than `share` of the figure stays, and so does whatever lies
    close to it: the end of a fine strand of hair hangs on by less than a pixel."""
    im = im.convert('RGBA')
    small = np.asarray(im.getchannel('A').resize((max(1, im.width // 4), max(1, im.height // 4)), Image.Resampling.BOX)) > 24
    parts, whole = _parts(small, 4000), small.sum()
    stays = np.any([m for m, n in parts if n >= whole * share] or [small], 0)
    while True:  # strands end in dots: each piece that was kept may hold the next one
        near = _grow(stays, max(2, round(small.shape[0] * .012)))
        more = [m for m, n in parts if n < whole * share and (m & near).any() and not (m & stays).any()]
        if not more:
            break
        stays = stays | np.any(more, 0)
    if (small & ~stays).any():
        gone = _grow(small & ~stays, 2) & ~_grow(stays, 2)
        gone = Image.fromarray(np.where(gone, 255, 0).astype(np.uint8)).resize(im.size, Image.Resampling.NEAREST)
        im.putalpha(ImageChops.subtract(im.getchannel('A'), gone))
    return im


def trim(im, pad=0, floor=16):
    b = im.getchannel('A').point(lambda v: 255 if v >= floor else 0).getbbox()
    if not b:
        raise ValueError('图片为空。')
    return im.crop((max(0, b[0] - pad), max(0, b[1] - pad), min(im.width, b[2] + pad), min(im.height, b[3] + pad)))


def bleed(im, n=6):
    """Edge colours copied outward under zero alpha, so that scaling in the game shows no dark or white rim."""
    a = np.asarray(im).astype(np.float32)
    rgb, al = a[..., :3], a[..., 3:] / 255
    w = (al > .5).astype(np.float32)
    cur = rgb * w
    for _ in range(n):
        s, k = np.zeros_like(cur), np.zeros_like(w)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            s += np.roll(cur, (dy, dx), (0, 1))
            k += np.roll(w, (dy, dx), (0, 1))
        new = (w == 0) & (k > 0)
        cur, w = np.where(new, s / np.maximum(k, 1), cur), np.where(new, 1, w)
    out = np.where((al > .03) | (w == 0), rgb, cur)  # a veil or a pane of glass keeps its own colour
    return Image.fromarray(np.dstack([out, a[..., 3]]).round().clip(0, 255).astype(np.uint8), 'RGBA')


# ── measuring ──
def _parts(mask, limit=400):
    """Connected areas of a boolean picture: [(mask, size)], largest first. Works on runs of pixels, so big areas cost nothing."""
    mask = np.asarray(mask, bool)
    H, W = mask.shape
    edge = np.diff(np.pad(mask.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    ys, left = np.nonzero(edge == 1)
    right = np.nonzero(edge == -1)[1]
    if not len(ys):
        return []
    parent, first = list(range(len(ys))), np.searchsorted(ys, np.arange(H + 1)).tolist()
    L, R = left.tolist(), right.tolist()

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for y in range(1, H):
        a, b, a_end, b_end = first[y - 1], first[y], first[y], first[y + 1]
        while a < a_end and b < b_end:
            if L[a] < R[b] and L[b] < R[a]:
                p, q = root(a), root(b)
                if p != q:
                    parent[max(p, q)] = min(p, q)
            if R[a] < R[b]:
                a += 1
            else:
                b += 1
    roots = np.array([root(i) for i in range(len(parent))])
    size = np.bincount(roots, right - left, len(parent)).astype(int)
    order = [k for k in np.argsort(-size)[:limit] if size[k]]
    label = np.zeros((H, W + 1), np.int32)
    np.add.at(label, (ys, left), roots + 1)
    np.add.at(label, (ys, right), -(roots + 1))
    label = np.cumsum(label, axis=1)[:, :-1]
    return [(label == k + 1, int(size[k])) for k in order]


def _skin(a, tone=None):
    """Lit skin: the pale range of the original's people, and whatever is close to a colour measured before."""
    r, g, b, al = (a[..., i].astype(int) for i in range(4))
    pale = (r > 222) & (g > 178) & (b > 145) & (r - b > 5) & (r - b < 92) & (r >= g - 1)
    return (al > 250) & (pale if tone is None else pale | (np.abs(a[..., :3].astype(np.float32) - tone).max(2) < 20))


def skin_tone(im, face):
    """The lit skin of a face as one colour, whatever the palette. face: hair top, chin and centre in pixels."""
    a, (hair, chin, cx) = np.asarray(im.convert('RGBA')).astype(np.float32), face
    h = chin - hair
    part = a[max(0, round(hair + .6 * h)):max(1, round(hair + .92 * h)), max(0, round(cx - .24 * h)):max(1, round(cx + .24 * h))]
    part = part[part[..., 3] > 250][:, :3]
    if len(part) < 20:
        return None
    light = (part * LUM).sum(1)
    return np.median(part[light >= np.median(light)], 0)


def find_face(im, share=.32, tall=420, tone=None):
    """(hair top, chin, face centre 0-1) from the lit skin of the face, or None when unsure."""
    im = im.convert('RGBA')
    W, H = im.size
    k = tall / H
    s = im.resize((max(1, round(W * k)), tall), Image.Resampling.BOX)
    a = np.asarray(s)[:int(tall * share)]
    rows = np.where((a[..., 3] > 127).any(1))[0]
    if not len(rows):
        return None
    top, found, lit = rows[0], [], _skin(a, tone)
    m = np.asarray(Image.fromarray(np.where(lit, 255, 0).astype(np.uint8)).filter(ImageFilter.MinFilter(3))) > 0
    for hit, n in _parts(m, 60):
        if n < 90:
            break
        y, x = np.where(hit)
        chin, wide = int(np.percentile(y, 99.8)), x.max() - x.min()
        if chin - top < tall * .27 and tall * .025 < wide < tall * .2 and y.min() < tall * .22:
            hair = (a[..., 3] > 127) & ~lit & (np.arange(len(a))[:, None] < hit.argmax(0))  # over a raised hand there is none
            found.append((np.median(hair.sum(0)[np.unique(x)]) >= tall * .02, chin, float(np.median(x[y > chin - 2]))))
    best = next((f for f in found if f[0]), None) or next(iter(found), None)
    if not best:
        return None
    return max(0, round(top / k)), round((best[1] + 1.8) / k), best[2] / s.width


def group_of(gender, grade, adult=False):
    return ('成年' if adult else '小学' if grade == 0 else '中学') + ('女' if int(gender or 1) == 2 else '男')


def place(size, face, group):
    """PersonCfg urlParm and bubbleParm for a static portrait."""
    top, head, bubble = STAGE[group]
    (w, h), (hair, chin, x0) = size, face
    s = head / max(1, chin - hair)
    y, x = top - 50 - (h / 2 - hair) * s, (.5 - x0) * w * s
    bottom = 50 + y - h * s / 2
    return {'urlParm': [round(x), round(y), round(s, 3)], 'bubbleParm': [bubble], 'bottom': round(bottom), 'ok': bottom < -40}


def head_picture(im, face):
    """role_head: 450x450, hair touching the top edge, chin at 88 %."""
    hair, chin, x0 = face
    side, cx = (chin - hair) / .88, x0 * im.width
    box = (cx - side / 2, hair, cx + side / 2, hair + side)
    return im.transform((450, 450), Image.Transform.EXTENT, box, Image.Resampling.BICUBIC) if side < 900 else im.crop(tuple(map(round, box))).resize((450, 450), Image.Resampling.LANCZOS)


def half_picture(im, face):
    """role_half: height 1000, which is 2.5 heads below the top of the hair, width trimmed to the arms."""
    hair, chin, _ = face
    part = im.crop((0, hair, im.width, round(hair + (chin - hair) * 2.5)))
    b = part.getchannel('A').getbbox()
    part = part.crop((b[0], 0, b[2], part.height))
    return part.resize((max(1, round(part.width * 1000 / part.height)), 1000), Image.Resampling.LANCZOS)


# ── one head, many faces ──
def head_box(size, face, margin=.18):
    """Square around the head with some neck, in pixels of the portrait. Every expression of one portrait uses the same."""
    hair, chin, x0 = face
    h = chin - hair
    side = round(h * (1 + 2 * margin + .12))
    left, top = round(x0 * size[0] - side / 2), round(hair - h * margin)
    return left, top, left + side, top + side


def cut_square(im, box, to=1024):
    out = Image.new('RGBA', (box[2] - box[0], box[3] - box[1]))
    out.paste(im.convert('RGBA'), (-box[0], -box[1]))
    return out.resize((to, to), Image.Resampling.LANCZOS)


def on(im, colour=(203, 208, 214)):
    base = Image.new('RGBA', im.size, tuple(colour) + (255,))
    base.alpha_composite(im.convert('RGBA'))
    return base.convert('RGB')


def _soft(mask, r):
    return np.asarray(Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))).astype(np.float32) / 255


def _grow(mask, r):
    """Dilate a boolean picture by r pixels; the cost does not depend on r."""
    r = round(r)
    if r < 1:
        return mask
    for _ in (0, 1):  # along the rows, then along the columns
        c = np.cumsum(np.pad(mask, ((0, 0), (r + 1, r))), 1, dtype=np.int32)
        mask = (c[:, 2 * r + 1:] > c[:, :-2 * r - 1]).T
    return mask


def _shrink(mask, r):
    return ~_grow(~mask, r)


def _thin(mask):
    """What of a boolean picture of a whole figure is no broader than a line."""
    r = max(2, round(.0015 * mask.shape[0]))
    return mask & ~_grow(_shrink(mask, r), r + 1)


def face_area(crop, face):
    """Where features may move: the face from ear to ear, brows (also under a fringe) down to just above the chin."""
    a, (hair, chin, cx) = np.asarray(crop), face
    h, (H, W) = chin - hair, a.shape[:2]
    y, x = np.mgrid[0:H, 0:W]
    skin = _skin(a, skin_tone(crop, face)) & (y > hair + .3 * h) & (y < chin + .02 * h) & (np.abs(x - cx) < .5 * h)
    parts = _parts(np.asarray(Image.fromarray(np.where(skin, 255, 0).astype(np.uint8)).resize((W // 4, H // 4), Image.Resampling.BOX)) > 127, 80)
    keep = np.any([m for m, n in parts if n > (h / 4) ** 2 * .004] or [np.zeros((H // 4, W // 4), bool)], 0)
    hull = np.zeros_like(keep)
    for row in range(keep.shape[0]):
        at = np.where(keep[row])[0]
        if len(at):
            hull[row, at[0]:at[-1] + 1] = True
    hull = np.asarray(Image.fromarray(np.where(hull, 255, 0).astype(np.uint8)).filter(ImageFilter.MedianFilter(7)).resize((W, H), Image.Resampling.BILINEAR)) > 127
    if hull.sum() < .12 * h * h:  # skin colour not recognised (dark light, unusual palette): a measured oval
        hull = ((x - cx) / (.35 * h)) ** 2 + ((y - (hair + .66 * h)) / (.33 * h)) ** 2 < 1
    # Upward by a tenth of the head for raised brows; never above the middle of the fringe, never past the chin.
    up = np.zeros_like(hull)
    lift = round(.1 * h)
    up[:-lift] = hull[lift:]
    return hull, (hull | up | _grow(hull, .025 * h)) & (y > hair + .33 * h) & (y < chin - .012 * h)


def register(master, edited, face, head=False):
    """Undo the small shift and scale an image model adds. Judged on everything except the face, which is meant to change; with
    head on the face with the hair around it, for hats and clothes may be others. Whole pixels and scale from the correlation
    of small pictures, the rest solved from the slopes of the picture itself."""
    # Blond or grey hair is as light as the ground behind it. Look along the colours that differ most in this very head.
    points = np.asarray(on(master).resize((64, 64), Image.Resampling.BOX)).reshape(-1, 3).astype(np.float64)
    axis = np.linalg.eigh(np.cov(points.T))[1][:, -1]
    axis = (axis * (1 if axis.sum() >= 0 else -1)).astype(np.float32)
    n, (hair, chin, cx) = min(512, master.width), face
    levels = []
    for size in (n // 2, n):
        k = master.width / size
        seen = [np.asarray(on(im).resize((size, round(master.height / k)), Image.Resampling.BOX)).astype(np.float32) @ axis for im in (master, edited)]
        y, x = np.mgrid[0:seen[0].shape[0], 0:size]
        calm = (y > (hair + .25 * (chin - hair)) / k) & (y < chin / k) if head else ~((np.abs(x - cx / k) < .42 * (chin - hair) / k) & (y > (hair + .36 * (chin - hair)) / k) & (y < chin / k))
        calm[:4], calm[-4:], calm[:, :4], calm[:, -4:] = False, False, False, False
        there = np.asarray(master.getchannel('A').resize(calm.shape[::-1], Image.Resampling.BOX)) > 127
        levels.append((k, *seen, calm, there))
    shifted = lambda e, now, k: np.asarray(_shift(Image.fromarray(e), now[0], now[1] / k, now[2] / k))

    k, plain, drawn, calm, _ = levels[0]
    (H, W), base = plain.shape, np.where(calm, plain - plain[calm].mean(), 0)
    window = np.hanning(H)[:, None] * np.hanning(W)[None] + .15
    want, tried = np.conj(np.fft.rfft2(base * window)), []
    for scale in (1, .97, .98, .985, .99, .995, 1.005, 1.01, 1.015, 1.02, 1.03):
        g = shifted(drawn, (scale, 0, 0), k)
        c = np.fft.irfft2(np.fft.rfft2(np.where(calm, g - g[calm].mean(), 0) * window) * want, (H, W))
        c[9:-9], c[:, 9:-9] = -1e18, -1e18
        i, j = np.unravel_index(np.argmax(c), c.shape)
        dy, dx = i - H if i > H / 2 else i, j - W if j > W / 2 else j
        d = np.abs(np.roll(g, (-dy, -dx), (0, 1)) - plain)[9:-9, 9:-9][calm[9:-9, 9:-9]].mean()
        tried.append((d, (scale, -dx * k, -dy * k)))
    best = min((_settle(levels[0], now, shifted) for _, now in sorted(tried)[:3]), key=lambda t: t[0])
    error, (scale, mx, my) = _settle(levels[1], best[1], shifted)
    return _shift(edited, scale, mx, my), {'shift': [round(float(mx), 1), round(float(my), 1)], 'scale': round(float(scale), 4), 'error': round(error, 2)}


def _settle(level, now, shifted):
    """(difference, (scale, right, down)) after a few steps downhill. That the drawing is a little paler or darker inside its
    outline is solved for along with it; otherwise it would pass for a change of size."""
    k, plain, drawn, calm, there = level
    H, W = plain.shape
    v, u = np.mgrid[0:H, 0:W].astype(np.float32)
    v, u = v - (H - 1) / 2, u - (W - 1) / 2

    def soft(a):
        for axis in (0, 0, 1, 1):
            a = (np.roll(a, 1, axis) + 2 * a + np.roll(a, -1, axis)) / 4
        return a
    want, best, paler, more = soft(plain), None, 0, 0
    for _ in range(7):
        seen = soft(shifted(drawn, now, k))
        rest = want - seen
        off = float(np.abs(rest - (paler + more * seen) * there)[calm].mean())
        if best is None or off < best[0]:
            best = off, now
        else:
            break
        gy, gx = np.gradient(seen)
        use = calm & (np.abs(rest) < 60) & ((np.abs(gx) + np.abs(gy) > 1.5) | (u.astype(int) % 5 == 0))
        if use.sum() < 200:
            break
        X = np.stack([gx[use], gy[use], gx[use] * u[use] + gy[use] * v[use], -there[use].astype(np.float32), -(seen * there)[use]], 1).astype(np.float64)
        right, down, larger, paler, more = np.linalg.lstsq(X.T @ X, -(X.T @ rest[use]), rcond=None)[0]
        if max(abs(right), abs(down)) > 4 or abs(larger) > .02:
            break
        now = now[0] * (1 + float(larger)), now[1] * (1 + float(larger)) + k * float(right), now[2] * (1 + float(larger)) + k * float(down)
        if max(abs(right), abs(down)) < .01 and abs(larger) < .0001:
            break
    return best


def _shift(im, scale, dx, dy):
    """Scale about the centre, then move by (dx, dy)."""
    W, H = im.size
    if scale == 1 and not dx and not dy:
        return im
    w, h = W / scale, H / scale
    left, top = W / 2 - w / 2 - dx / scale, H / 2 - h / 2 - dy / scale
    return im.transform((W, H), Image.Transform.EXTENT, (left, top, left + w, top + h), Image.Resampling.BICUBIC)


def _colours(a, b, area):
    """(gains, offsets, drift) that bring the colours of picture b back to those of a, judged on the parts that should not
    have changed. Both are arrays with four channels."""
    same = (a[..., 3] > 250) & (b[..., 3] > 250) & ~area & (np.abs(a[..., :3].astype(np.float32) - b[..., :3]).max(2) < 46)
    if same.sum() < 500:
        return np.ones(3, np.float32), np.zeros(3, np.float32), 0
    x, y = b[..., :3][same].astype(np.float32), a[..., :3][same].astype(np.float32)
    mx, my = x.mean(0), y.mean(0)
    gain = np.clip(((x - mx) * (y - my)).mean(0) / np.maximum(1, x.var(0)), .88, 1.12)
    return gain, my - gain * mx, round(float(np.abs(my - mx).max()), 1)


def _match_skin(b, want, got):
    """The skin of the face once more on its own: image models like to tint it without touching hair or clothes."""
    light, tone = b @ LUM.astype(np.float32), float(got @ LUM)
    like = np.abs(b / np.maximum(light, 1)[..., None] - (got / tone).astype(np.float32)).max(2)
    w = np.clip(1.5 - like / .1, 0, 1) * np.clip((light - .42 * tone) / (.16 * tone), 0, 1) * np.clip(1.4 - (light - tone) / 10, 0, 1)
    return b * (1 + (want / np.maximum(got, 1) - 1).astype(np.float32) * w[..., None])


# ── brows ──
def strokes(a, face, colour=None):
    """How strongly each pixel belongs to a thin stroke that runs across: a brow or an upper lash, on skin or over the
    fringe. Strands of hair run down and do not answer. Strokes are dark; once the colour of the brows is known, they are
    what is closest to it, which tells them from the outline of the hair. Returned for the whole picture, 0 outside the face."""
    (hair, chin, cx), (H, W) = face, a.shape[:2]
    h = chin - hair
    x0, x1, y0, y1 = max(0, round(cx - .5 * h)), min(W, round(cx + .5 * h)), max(0, round(hair + .3 * h)), min(H, round(hair + .84 * h))
    w, t, d, n = x1 - x0, y1 - y0, max(3, round(.02 * h)), max(3, round(.045 * h))
    part, best = a[y0:y1, x0:x1, :3].astype(np.float32), np.zeros((t, w), np.float32)
    light = part @ LUM.astype(np.float32) if colour is None else np.abs(part - np.asarray(colour, np.float32)).max(2)
    light = Image.fromarray(light.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.004 * h))
    for lean in (-.75, -.36, 0, .36, .75):  # a brow may slope: tilt the picture until it lies flat, measure, tilt back
        pad = round(abs(lean) * w) + 2
        base = np.asarray(light.transform((w, t + 2 * pad), Image.Transform.AFFINE, (1, 0, 0, lean, 1, -pad - lean * w / 2), Image.Resampling.BILINEAR, fillcolor=255)).astype(np.float32)
        beside = np.minimum(np.roll(base, d, 0), np.roll(base, -d, 0))
        v = np.where(beside > 250, 0, beside - base)
        c = np.cumsum(np.pad(v, ((0, 0), (n // 2 + 1, n - n // 2 - 1)), mode='edge'), 1)
        flat = Image.fromarray(((c[:, n:] - c[:, :-n]) / n).clip(0, 255).astype(np.uint8))
        best = np.maximum(best, np.asarray(flat.transform((w, t), Image.Transform.AFFINE, (1, 0, 0, -lean, 1, pad + lean * w / 2), Image.Resampling.BILINEAR)))
    out = np.zeros((H, W), np.float32)
    out[y0:y1, x0:x1] = best
    return out


def _stroke(mask, at, v, **more):
    """A stroke: its pixels, its middle line {column: height}, how wide, thick and strong it is."""
    c = sorted(at)
    part = v * mask
    top = part.max(0)[c]
    return {'mask': mask, 'at': at, 'x': (c[0], c[-1]), 'wide': c[-1] - c[0], 'y': float(np.median(list(at.values()))), 'force': float(part.sum()), 'thick': float(np.median((part[:, c] > top / 2).sum(0)))}


def _traces(v, h, x0, x1):
    """Follow the strokes from left to right, column by column. Two that touch at one end stay two."""
    live, done, near, rest = [], [], .022 * h, max(4, round(.05 * h))
    edge = np.diff(np.pad((v[:, x0:x1] > 9).T.view(np.int8), ((0, 0), (1, 1))), axis=1)
    (cs, tops), ends = np.nonzero(edge == 1), np.nonzero(edge == -1)[1]
    first = np.searchsorted(cs, np.arange(x1 - x0 + 1)).tolist()
    tops, ends = tops.tolist(), ends.tolist()
    for c in range(x0, x1):
        runs = [(a, b) for a, b in zip(tops[first[c - x0]:first[c - x0 + 1]], ends[first[c - x0]:first[c - x0 + 1]]) if b - a > 1]
        pairs = []
        for i, t in enumerate(live):
            n = min(len(t['c']), 14)
            lean = (t['m'][-1] - t['m'][-n]) / max(1, t['c'][-1] - t['c'][-n]) if n > 5 else 0
            aim = t['m'][-1] + max(-.9, min(.9, lean)) * (c - t['c'][-1])
            for j, (top, end) in enumerate(runs):
                off = max(0, top - aim, aim - end + 1)
                if off < near:
                    pairs.append((off + .2 * abs((top + end) / 2 - aim), i, j))
        used, taken = set(), set()
        for _, i, j in sorted(pairs):
            if i not in used and j not in taken:
                used.add(i), taken.add(j)
                (top, end), t = runs[j], live[i]
                t['c'].append(c), t['m'].append((top + end) / 2), t['r'].append((top, end))
        done += [t for i, t in enumerate(live) if c - t['c'][-1] > rest]
        live = [t for t in live if c - t['c'][-1] <= rest]
        live += [{'c': [c], 'm': [(top + end) / 2], 'r': [(top, end)]} for j, (top, end) in enumerate(runs) if j not in taken]
    out = []
    for t in done + live:
        wide = t['c'][-1] - t['c'][0]
        if wide < .055 * h or len(t['c']) <= .55 * wide:
            continue
        mask = np.zeros(v.shape, bool)
        for c, (top, end) in zip(t['c'], t['r']):
            mask[top:end, c] = True
        out.append(_stroke(mask, dict(zip(t['c'], t['m'])), v))
    return out


def _cut_bend(r, v, h):
    """A brow that was followed on into a strand of hair becomes two strokes again: cut where the line bends sharply."""
    c = np.array(sorted(r['at']))
    m, n, low = np.array([r['at'][i] for i in c]), len(c), max(8, round(.05 * h))
    if n < 2 * low + 4:
        return [r]

    def line(x, y):  # slope, and how far the points are off
        s = ((x - x.mean()) * (y - y.mean())).sum() / ((x - x.mean()) ** 2).sum()
        return s, float(np.abs(y - y.mean() - s * (x - x.mean())).sum())
    off, k, bend = min((p[1] + q[1], k, abs(p[0] - q[0])) for k in range(low, n - low, max(1, round(.008 * h))) for p, q in [(line(c[:k], m[:k]), line(c[k:], m[k:]))])
    if bend < .42 or off > .45 * line(c, m)[1]:
        return [r]
    out = []
    for part in (c[:k], c[k:]):
        mask = np.zeros_like(r['mask'])
        mask[:, part[0]:part[-1] + 1] = r['mask'][:, part[0]:part[-1] + 1]
        out.append(_stroke(mask, {int(i): r['at'][i] for i in part}, v))
    return out


def _on(r, t, h, near=.014):
    """How much of the shorter of two strokes lies on the other one."""
    off = [abs(m - t['at'][c]) < near * h for c, m in r['at'].items() if c in t['at']]
    return sum(off) / min(len(r['at']), len(t['at'])) if off else 0


class _Look:
    """One picture of the head as the comparison sees it: its strokes, and the upper lash on either side. Lashes are the
    darkest strokes there are; brows are looked for in their own colour as soon as that is known. like: the same head with
    another expression, which tells where the lash was."""

    def __init__(self, a, face, colour=None, like=None):
        self.a, self.face, self.h = a.astype(np.int16), face, face[1] - face[0]
        self.v, self.lash, self.like = strokes(a, face), None, like
        if like is None:
            tone = skin_tone(Image.fromarray(a.astype(np.uint8), 'RGBA'), face)
            self.tone = np.array([245., 226., 216.]) if tone is None else tone
        else:
            self.tone = like.tone
        self.light, lit = self.a[..., :3] @ LUM, float(self.tone @ LUM)
        r, g, b = (self.a[..., i] for i in range(3))
        warm, rosy = self.tone[0] - self.tone[2], self.tone[0] - self.tone[1]
        self.skin = np.abs(self.a[..., :3] - self.tone).max(2) < 60
        # Skin and its shadows, but neither the white of an eye nor an iris.
        self.flesh = (self.light > .55 * lit) & (r - b > .7 * warm) & (r - b < 2.4 * warm + 12) & (r - g > .5 * rosy)
        self.rows = [self.trace(self.v, side) for side in (0, 1)]
        self.lash = [self._lash(rows, like and like.lash[side]) for side, rows in enumerate(self.rows)]
        self.dark = [self.trace(self.v, side) for side in (0, 1)]
        self.look_for(colour)

    def look_for(self, colour):
        self.rows = self.dark
        if colour is not None:  # a drawing may give the brows another shade
            v = strokes(self.a, self.face, colour)
            self.v = np.maximum(v, self.v) if self.like else v
            self.rows = [self.trace(self.v, side) for side in (0, 1)]

    def trace(self, v, side):
        """The strokes in one half of the face, without the mouth."""
        (hair, _, cx), h, W = self.face, self.h, v.shape[1]
        x0, x1 = ((max(0, round(cx - .5 * h)), round(cx - .015 * h)), (round(cx + .015 * h), min(W, round(cx + .5 * h))))[side]
        rows, lash = [r for r in _traces(v, h, x0, x1) if r['y'] < hair + .8 * h], self.lash and self.lash[side]
        if not lash:
            return rows
        beyond = lambda r: r['y'] < lash['y'] - .03 * h and (r['x'][1] - lash['x'][1] if side else lash['x'][0] - r['x'][0]) > .05 * h
        return [p for r in rows for p in (_cut_bend(r, v, h) if beyond(r) else [r])]

    def _iris(self, r):
        """In how many columns, counted in heads, something other than skin lies right below a stroke."""
        H, h, cx, n = self.a.shape[0], self.h, self.face[2], 0
        for c, m in r['at'].items():
            if .05 * h < abs(c - cx) < .27 * h:
                part = self.skin[max(0, round(m + .012 * h)):min(H, round(m + .04 * h) + 1), c]
                n += not len(part) or part.mean() < .5
        return n / h

    def _apart(self, up, low):
        """Whether there is skin right under the upper of two strokes: then it is a brow. Under a lash there is the open eye."""
        h, out = self.h, []
        for c, m in up['at'].items():
            if c in low['at'] and .05 * h < abs(c - self.face[2]) < .25 * h and low['at'][c] > m:
                out.append(self.flesh[round(m + .012 * h):round(min(m + .034 * h, low['at'][c])) + 1, c].any())
        return bool(out) and np.mean(out) > .5

    def _lash(self, rows, like):
        """The upper lash. Without another picture to go by: the lowest of the strong, long strokes with an iris right below
        them, but not one inside the iris. With it: the strong stroke nearest to where the lash was, for an eye closes a good
        deal and opens only a little further."""
        (hair, _, cx), h = self.face, self.h
        rows = [r for r in rows if min(abs(r['x'][0] - cx), abs(r['x'][1] - cx)) < .22 * h]
        if like:
            there = max(rows, key=lambda r: _on(r, like, h), default=None)
            if there and _on(there, like, h) > .75:
                return there
            a, b = like['x']
            good = [r for r in rows if r['wide'] > .07 * h and -.07 * h < r['y'] - like['y'] < .13 * h and min(b, r['x'][1]) - max(a, r['x'][0]) > .4 * min(b - a, r['wide'])]
            best = max((r['force'] for r in good), default=0)

            def moved(r):
                off = np.array([m - like['at'][c] for c, m in r['at'].items() if c in like['at']] or [r['y'] - like['y']]) / h
                return float(np.where(off > 0, .5 * off, -1.5 * off).mean()) + .008 * math.log2(best / r['force'])
            return min((r for r in good if r['force'] > .33 * best), key=moved, default=None)
        good = [r for r in rows if r['wide'] > .085 * h and .5 * h < r['y'] - hair < .76 * h]
        best = max((r['force'] for r in good), default=0)
        good = [r for r in good if r['force'] > .22 * best]
        eye = [r for r in good if self._iris(r) > .025]
        if not eye:
            return max((r for r in good if r['force'] > .5 * best), key=lambda r: r['y'], default=None)
        best, wide = max(r['force'] for r in eye), max(r['wide'] for r in eye)
        eye = sorted((r for r in eye if r['force'] > .2 * best and r['wide'] > .5 * wide), key=lambda r: -r['y'])
        low = eye[0]
        for r in eye[1:]:
            over = np.median([low['at'][c] - m for c, m in r['at'].items() if c in low['at']] or [h]) / h
            if over < .03 and r['force'] > low['force'] or .03 <= over < .085 and not self._apart(r, low):
                low = r
        return low

    def gap(self, r, side):
        """How far a stroke lies above the lash, or None when it is not over that eye."""
        lash, h = self.lash[side], self.h
        if not lash or r['x'][1] < lash['x'][0] - .06 * h or r['x'][0] > lash['x'][1] + .1 * h:
            return None
        both = [lash['at'][c] - r['at'][c] for c in r['at'] if c in lash['at']]
        gap = float(np.percentile(both, 70)) if both else lash['y'] - r['y']
        return gap if .03 * h < gap < .3 * h else None

    def rim(self, r, other=None):
        """The lower outline of the fringe: hair on one side, skin on the other, and the same in both pictures."""
        d, both, same = round(.026 * self.h), [], other is None
        for t in other or []:
            off = [abs(m - t['at'][c]) for c, m in r['at'].items() if c in t['at']]
            same |= len(off) > .55 * len(r['at']) and np.percentile(off, 80) < .014 * self.h
        if not same:
            return False
        for c, m in list(r['at'].items())[::3]:
            up, down = max(0, round(m) - d), min(self.a.shape[0] - 1, round(m) + d)
            both.append(np.abs(self.a[up, c, :3] - self.a[down, c, :3]).max())
        return np.median(both) > 46

    def darkest(self, side):
        """All dark strokes above an eye, the strongest first; where a brow can be seen it is that one."""
        h = self.h
        return sorted((r for r in self.dark[side] if (self.gap(r, side) or h) < .26 * h and r['wide'] > .06 * h), key=lambda r: -r['force'])

    def brows(self, side, other=None):
        """Strokes above the lash that are not the outline of the fringe."""
        lash = self.lash[side]
        return [r for r in self.rows[side] if lash and r['wide'] >= .07 * self.h and r['force'] > .06 * lash['force'] and self.gap(r, side) is not None and not self.rim(r, other)]


def _over_each_other(a, b, h, near=.022):
    """Whether two strokes stand above the same eye, one over the other."""
    both = [abs(a['at'][c] - b['at'][c]) for c in a['at'] if c in b['at']]
    return len(both) > .4 * min(a['wide'], b['wide']) and np.median(both) > near * h


def _doubled(rows, h):
    return any(_over_each_other(a, b, h) and min(a['force'], b['force']) > .2 * max(a['force'], b['force']) for i, a in enumerate(rows) for b in rows[i + 1:])


def compare_brows(was, now, colour=None):
    """What became of the brow above each eye, left and right of the picture: [{'state', 'old', 'new'}].

    Judged by the ink that vanished and the ink that was added, not by guessing which of many dark strokes is the brow:
    the outline of the fringe, a fold of the lid and strands of hair are in both pictures. state: 'same', 'moved', 'added'
    (there was none to be seen), 'missing' (the approved one went and none came) or 'double' (one came and the approved
    one is still there).
    """
    h, out, close = was.h, [], max(1, round(.003 * was.h))
    far = lambda look: look.light if colour is None else np.abs(look.a[..., :3] - colour).max(2)
    ink = far(was) - far(now)
    # A line that is a pixel off leaves slivers of both kinds along its edges; they are thinner than any brow.
    thin = max(1, round(.0045 * h))
    real = lambda m: _grow(_shrink(m, thin), thin + close)
    came, went = np.where(real(ink > 24), now.v, 0), np.where(real(ink < -24), was.v, 0)

    def shown(r, one, other, lash):
        """How much of a stroke of one picture the other shows in the very same place, counted where it can be seen at all.
        A brow pressed down to where the lash used to be is dark in both, and new all the same."""
        lash = lash['at'] if lash else {}
        line = [(round(m), c, one.v[round(m), c]) for c, m in r['at'].items() if close <= m < one.a.shape[0] - close - 1]
        line = [(y, c, .35 * max(70, v)) for y, c, v in line if v > 24]
        if len(line) < .02 * h:
            return 1
        return float(np.mean([abs(lash.get(c, -h) - y) > .025 * h and min(np.abs(other.a[y + d, c, :3] - one.a[y, c, :3]).max() for d in range(-close, close + 1)) < limit for y, c, limit in line]))

    def shifted(known, side):
        """Whether the drawing has a stroke like the approved brow close to its place that is not something else both show."""
        for r in now.brows(side):
            off = [abs(m - known['at'][c]) for c, m in r['at'].items() if c in known['at']]
            if len(off) > .5 * len(known['at']) and np.median(off) < .035 * h and r['force'] > .4 * known['force'] and r['wide'] > .5 * known['wide'] and not any(_on(r, t, h) > .6 for t in was.rows[side] if t is not known):
                return True
        return False
    def alike(r):
        """Whether a stroke of the drawing has the colour of the approved brows, or another shade of it."""
        return colour is None or np.median([min(np.abs(now.a[y, c, :3] - colour).max() for y in range(max(0, round(m) - 1), min(len(now.a), round(m) + 2))) for c, m in r['at'].items()]) < 48

    def covers(r, known):
        return sum(c in r['at'] and abs(m - r['at'][c]) < .011 * h for c, m in known['at'].items()) / len(known['at'])

    def vanished(side):
        """Whether nothing as strong as the approved brow is left that the approved head does not show as something else."""
        known = next(iter(was.darkest(side)), None)
        if not known or known['force'] < .03 * h * h:
            return False
        others = [t for t in was.dark[side] if t is not known]
        return not any(r['force'] > .25 * known['force'] and r['wide'] > .5 * known['wide'] and not any(_on(r, t, h, .013) > .6 and r['force'] < 2.2 * t['force'] for t in others) for r in now.darkest(side))
    for side in (0, 1):
        if not was.lash[side]:
            out.append({'state': None, 'old': None, 'new': []})
            continue
        strongest = lambda rows: max(rows, key=lambda r: r['force'], default=None)
        gone = strongest([r for r in was.trace(went, side) if was.gap(r, side) is not None])
        rows, first = was.brows(side, now.rows[side]), next(iter(was.darkest(side)), None)
        if first and first['force'] > .03 * h * h and not any(_on(first, r, h) > .5 for r in rows) and max((r['force'] for r in rows), default=0) < .5 * first['force']:
            rows = [first]  # both pictures show it in the same place, so it was taken for the outline of the fringe
        known, rest = strongest(rows), {id(r): shown(r, was, now, now.lash[side]) for r in rows}
        whole = gone and (not known or gone['wide'] >= .6 * known['wide'] and gone['thick'] >= .55 * known['thick'] and (rest[id(known)] < .8 or _over_each_other(known, gone, h)))
        # What stayed besides a whole brow that went is hair; a stroke right on the approved brow is that brow in another shade.
        stays = bool(known) and (not whole and rest[id(known)] >= .6 or any(covers(r, known) > .8 and r['force'] > .3 * known['force'] for r in now.darkest(side)))
        old = known if known and (not whole or not _over_each_other(known, gone, h)) else gone or known

        def like(r):  # the fold above a lid that closes is new too, but thin, short or faint, and right above the lash
            low = now.gap(r, side) < .075 * h
            if not old or low and r['force'] < .3 * old['force']:
                return not old
            return r['thick'] >= .55 * old['thick'] and r['wide'] >= .45 * old['wide'] or not low and r['thick'] >= .4 * old['thick'] and r['wide'] >= .35 * old['wide']
        new = [r for r in now.trace(came, side) if now.gap(r, side) is not None and like(r)]
        # In front of dark hair a brow adds little ink; there it counts as a stroke that the approved head does not have.
        new += [r for r in now.brows(side, was.rows[side]) if like(r) and shown(r, now, was, was.lash[side]) < .4 and not any(r['x'][0] < f['x'][1] and f['x'][0] < r['x'][1] and not _over_each_other(r, f, h) for f in new)]
        double = [r for r in new if alike(r)] or new
        if len(double) > 1 and _doubled(double, h) or stays and any(_over_each_other(known, r, h) for r in double):
            state = 'double'
        elif new:
            state = 'moved' if known or gone else 'added'
        elif (not whole and (not known or max(rest.values()) >= .4) or known and shifted(known, side)) and not vanished(side):
            state = 'same'
        else:
            state = 'missing'
        out.append({'state': state, 'old': old, 'new': new})
    return out


def brow_colour(look):
    """The colour of the approved brows, read off where they stand in front of skin; None when that cannot be told."""
    found = [r for side in (0, 1) for r in look.brows(side)]
    if not found:
        return None
    best, a = max(found, key=lambda r: r['force']), look.a
    part = np.array([a[min(a.shape[0] - 1, max(0, round(m) + d)), c, :3] for c, m in best['at'].items() for d in (-1, 0, 1)], np.float32)
    light = (part * LUM).sum(1)
    return np.median(part[light <= np.percentile(light, 40)], 0)


def _whole(r, shape, by):
    """The stroke with both of its tapering ends, which are too faint to be found as a stroke."""
    out, c = r['mask'].copy(), np.array(sorted(r['at']))
    fit = np.polynomial.Polynomial.fit(c, np.array([r['at'][i] for i in c]), 3 if len(c) > 12 else 1)
    thick = max(1, round(np.median(r['mask'].sum(0)[c]) / 2))
    for end, step in ((c[0], -1), (c[-1], 1)):
        slope = float(np.clip(fit.deriv()(end), -.9, .9))
        for i in range(1, round(by) + 1):
            x, y = end + step * i, round(fit(end) + slope * step * i)
            if 0 <= x < shape[1]:
                out[max(0, y - thick):y + thick + 1, x] = True
    return out


def _reduced(im, face):
    """(pixels, face, factor): half the size where that is still enough to measure thin strokes."""
    by = 2 if face[1] - face[0] > 500 else 1
    return np.asarray(im.convert('RGBA').reduce(by) if by > 1 else im.convert('RGBA')), tuple(v / by for v in face), by


def brow_style(im, face):
    """How the brows of a head are drawn: {'way': 'over' the fringe, 'behind' it with only a part to be seen, or 'free' on the
    skin, 'colour': '#rrggbb', 'thick': pixels}. Colour and thickness are missing when no brow can be seen."""
    a, small, by = _reduced(im, face)
    look = _Look(a, small)
    h, H, skin, d = look.h, a.shape[0], float(look.tone @ LUM), max(3, round(.022 * look.h))
    best = [next((r for r in look.darkest(side) if r['force'] > .03 * h * h), None) for side in (0, 1)]
    hair = [max(look.light[max(0, round(m) - d), c], look.light[min(H - 1, round(m) + d), c]) < .62 * skin for r in best if r for c, m in r['at'].items()]
    out = {'way': 'over' if hair and np.mean(hair) > .3 else 'free' if all(r and r['wide'] > .125 * h for r in best) else 'behind'}
    core, thick = [], []
    for r in best:
        for c, m in r['at'].items() if r else ():
            y = max(1, min(H - 2, round(m)))
            part = look.light[max(0, y - 2 * d):y + 2 * d, c]
            if part.max() > .8 * skin:  # in front of skin, where colour and edges can be told
                y += int(look.light[y - 1:y + 2, c].argmin()) - 1
                core.append(a[y, c, :3])
                thick.append(int((part[max(0, d // 2):3 * d + d // 2] < (look.light[y, c] + skin) / 2).sum()))
    if len(core) > .03 * h:
        out |= {'colour': '#%02x%02x%02x' % tuple(int(v) for v in np.median(core, 0)), 'thick': max(1, round(by * float(np.median(thick))))}
    return out


def _things(look):
    """Clips, ribbons, the brim of a hat: what is not dark and has neither the colours of the hair nor those of the face."""
    (hair, chin, cx), h, a = look.face, look.h, look.a
    H, W = a.shape[:2]
    y0, y1, x0, x1 = max(0, round(hair + .04 * h)), round(hair + .3 * h), max(0, round(cx - .32 * h)), min(W, round(cx + .32 * h))
    crown, out = a[y0:y1, x0:x1], np.zeros((H, W), bool)
    crown = crown[crown[..., 3] > 250][:, :3]
    if len(crown) < 200:
        return out
    crown = Image.fromarray(crown[:len(crown) // 40 * 40].reshape(-1, 40, 3).astype(np.uint8), 'RGB').quantize(14, Image.Quantize.MEDIANCUT)
    known = np.array(crown.getpalette()[:3 * len(crown.getcolors())]).reshape(-1, 3)
    known = np.vstack([known, *(look.tone * v for v in (1, .86, .74)), look.tone * .84 - (0, 18, 14)])  # hair, skin, its shadow
    area = slice(max(0, round(hair + .1 * h)), min(H, round(hair + .72 * h)))
    hue = lambda p: np.concatenate([p, 1.5 * (p[..., :1] - p[..., 1:2]), 1.5 * (p[..., 1:2] - p[..., 2:3])], -1)
    part = hue(a[area, :, :3].astype(np.float32))
    odd = (np.min([np.abs(part - k).max(2) for k in hue(known).astype(np.float32)], 0) > 48) & (a[area][..., 3] > 200) & (look.light[area] > .3 * float(look.tone @ LUM))  # a dark one may be a brow
    y, x = np.mgrid[area.start:area.stop, 0:W]
    for side in (0, 1):  # an eye is none of these, however bright it is
        lash = look.lash[side]
        if lash:
            odd &= ~((x > lash['x'][0] - .05 * h) & (x < lash['x'][1] + .05 * h) & (y > lash['y'] - .05 * h))
    odd = _grow(_shrink(odd, max(1, .0035 * h)), max(1, .0035 * h))
    for m, n in _parts(odd, 24):
        if n > (.03 * h) ** 2:
            out[area] |= m
    return _grow(out, .014 * h)


def _zone(look, things):
    a, (hair, chin, cx), h = look.a, look.face, look.h
    y, x = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    zone, tops = face_area(Image.fromarray(a.astype(np.uint8), 'RGBA'), look.face)[1], []
    for side in (0, 1):
        lash, rows = look.lash[side], [r for r in look.darkest(side)[:1] if r['force'] > .03 * h * h]
        span = [v for r in rows for v in r['x']] + (list(lash['x']) if lash else [round(cx + (-.36 if side == 0 else .06) * h), round(cx + (-.06 if side == 0 else .36) * h)])
        level = min([min(r['at'].values()) for r in rows] or [(lash['y'] if lash else hair + .6 * h) - .12 * h])
        eye = lash['y'] if lash else hair + .62 * h
        left, right = max(cx - .42 * h, min(span) - (.06 if side == 0 else .04) * h), min(cx + .42 * h, max(span) + (.04 if side == 0 else .06) * h)
        tops.append(max(hair + .2 * h, level - .09 * h))
        zone |= (x > left) & (x < right) & (y > tops[-1]) & (y < eye + .13 * h)
    zone |= (np.abs(x - cx) < .2 * h) & (y > max(tops) + .02 * h) & (y < hair + .75 * h)  # the frown between the brows
    zone = _soft(zone, .035 * h) > .5  # rounded corners
    return zone & (y < chin - .012 * h) & (y > hair + .18 * h) & (a[..., 3] > 200) & ~things


def face_zone(im, face):
    """What an expression draws anew, as one piece: from well above the brows down to the chin, with the strands of the
    fringe that hang in front of it. A brow needs room to rise, sink and tilt, and the hair around it has to be drawn
    together with it; a mask that follows the brow closely leaves the model no space for either. A clip in the hair is not
    part of it."""
    a, small, by = _reduced(im, face)
    look = _Look(a, small)
    zone = _zone(look, _things(look))
    return zone if by == 1 else np.asarray(Image.fromarray(zone.astype(np.uint8) * 255).resize(im.size, Image.Resampling.BILINEAR)) > 127


def _eyes(look):
    """(colour of the irises, how much of them can be seen in heads squared), or None when the eyes are shut. The strongest
    colours under the lashes count, for lids, pupils and the white of the eye have hardly any."""
    found, h = [], look.h
    for lash in look.lash:
        for c, m in (lash['at'] if lash else {}).items():
            if abs(c - look.face[2]) < .3 * h:
                rows = slice(round(m + .025 * h), round(m + .13 * h))
                part, light = look.a[rows, c, :3], look.light[rows, c]
                found.append(part[(light > 45) & (light < 222) & (np.abs(part - look.tone).max(1) > 40) & ~look.flesh[rows, c]])
    found = np.concatenate(found).astype(np.float32) if found else np.zeros((0, 3))
    if len(found) < .002 * h * h:
        return None
    strong = found.max(1) - found.min(1)
    return np.median(found[strong >= np.percentile(strong, 65)], 0), len(found) / h / h


def _eyes_apart(one, two):
    """How different two eye colours are, lightness aside, or None when it cannot be told. 100: brown and blue; the less can be
    seen of an eye, the more its colour is mixed with the lashes."""
    if not one or not two or min(one[1], two[1]) < .008:
        return None
    hue = lambda c: np.array([c[0] - c[1], (c[0] + c[1]) / 2 - c[2]])
    return float(np.abs(hue(one[0]) - hue(two[0])).max()) * (1 if min(one[1], two[1]) > .012 else .45)


def _seam(cost, zone, must, allowed, centre, reach):
    """The line on which two pictures of one head are joined: around everything that belongs to the new face, close to the
    rim of the zone, and wherever both show the same. Looked for on rays from the centre, all of them at once."""
    rays, (cx, cy), (H, W) = 720, centre, cost.shape
    turn = np.arange(rays) * 2 * math.pi / rays
    far = np.arange(round(reach))
    x, y = np.round(cx + np.cos(turn)[:, None] * far).astype(int), np.round(cy + np.sin(turn)[:, None] * far).astype(int)
    inside = (x >= 0) & (x < W) & (y >= 0) & (y < H)
    x, y = x.clip(0, W - 1), y.clip(0, H - 1)
    last = lambda m: np.where((m[y, x] & inside).any(1), len(far) - 1 - (m[y, x] & inside)[:, ::-1].argmax(1), 0)
    rim, low = last(zone), last(must)
    low = np.max([np.roll(low, i) for i in (-1, 0, 1)], 0)
    step = cost[y, x] + 5 * np.abs(far - rim[:, None]) / reach + 60 * (far <= low[:, None]) + np.where(allowed[y, x] & inside, 0, 200)
    step *= .3 + far / reach  # further out a line around the face is longer
    best, came = step[0].copy(), []
    for ray in range(1, 2 * rays):  # twice around, so that the end meets the beginning
        ways = np.stack([np.concatenate([np.full(max(0, i), 1e9), best[max(0, -i):len(best) - max(0, i)], np.full(max(0, -i), 1e9)]) + .12 * abs(i) for i in range(-6, 7)])
        pick = ways.argmin(0)
        came.append(pick - 6)
        best = np.take_along_axis(ways, pick[None], 0)[0] + step[ray % rays]
    at, path = int(best.argmin()), []
    for back in came[::-1]:
        path.append(at)
        at = int(np.clip(at - back[at], 0, len(far) - 1))
    path = np.array(path[::-1])
    ring = np.empty(rays, int)
    half = rays // 2
    ring[(np.arange(half, half + rays) + 1) % rays] = path[half:half + rays]
    return ring


def _tint(a, b, near, fade):
    """How much lighter or darker, warmer or colder the approved picture is along the seam, spread softly over what lies next
    to it. Hair hears only of hair and skin only of skin. a, b: colours; near: where to compare; fade: how much to apply."""
    H, W = near.shape
    cell, light = max(4, round(H / 48)), b @ LUM.astype(np.float32)
    gh, gw, bins = H // cell + 3, W // cell + 3, 9
    ys, xs = np.nonzero(near)
    if len(ys) < 50:
        return np.zeros_like(b)
    grid = np.zeros((4, bins + 2, gh, gw), np.float32)
    where = ((light[ys, xs] / 255 * (bins - 1)).round().astype(int) + 1) * gh * gw + ((ys / cell).round().astype(int) + 1) * gw + (xs / cell).round().astype(int) + 1
    off = (a - b)[ys, xs]
    for i in range(4):
        grid[i] = np.bincount(where, off[:, i] if i < 3 else None, (bins + 2) * gh * gw).reshape(bins + 2, gh, gw)
    for axis, times in ((2, 5), (3, 5), (1, 1)):
        for _ in range(times):
            grid = (np.roll(grid, 1, axis) + 2 * grid + np.roll(grid, -1, axis)) / 4
    want = grid[:3] / (grid[3] + 2)
    ys, xs = np.nonzero(fade > .01)
    z, u, v = light[ys, xs] / 255 * (bins - 1) + 1, ys / cell + 1, xs / cell + 1
    z0, u0, v0 = np.minimum(z.astype(int), bins), np.minimum(u.astype(int), gh - 2), np.minimum(v.astype(int), gw - 2)
    part = 0
    for i in (0, 1):
        for j in (0, 1):
            for k in (0, 1):
                part = part + want[:, z0 + i, u0 + j, v0 + k] * (np.abs(1 - i - (z - z0)) * np.abs(1 - j - (u - u0)) * np.abs(1 - k - (v - v0)))
    out = np.zeros_like(b)
    out[ys, xs] = (part * fade[ys, xs]).T.clip(-14, 14)
    return out


def new_face(master, edited, face, fine=None):
    """The approved head with the face of the edited one. Returns (picture, report).

    One piece is taken from the drawing, see face_zone: brows, eyes, mouth and the strands of the fringe in front of them
    are drawn together and stay together. Everything around it, from the outline to the ears, keeps the approved pixels,
    and the two are joined where they show the same, see _seam. A drawing without brows, with a second pair or with another
    face is refused; nothing is ever painted in. fine: how many pixels wide the approved square was before it was enlarged
    for the model; the drawing is brought down to the same sharpness.
    """
    if edited.size != master.size:
        edited = edited.resize(master.size, Image.Resampling.LANCZOS)
    whole, edited, face = master.convert('RGBA'), edited.convert('RGBA'), tuple(map(float, face))
    flat = not transparent(edited)
    if flat:  # drawn on a flat colour, whichever it is: it counts as nothing, so that the outline helps to line both up
        a, empty = np.asarray(edited).astype(np.int16), np.asarray(whole)[..., 3] < 20
        ground = np.median(a[empty][:, :3], 0) if empty.sum() > 200 else np.array([203, 208, 214])
        gone = _grow(empty, .06 * whole.width) & (np.abs(a[..., :3] - ground).max(2) < 14)
        edited.putalpha(Image.fromarray(np.where(gone, 0, 255).astype(np.uint8)))
    edited, moved = register(whole, edited, face)
    if flat:  # only the inside of the approved outline matters then
        edited.putalpha(ImageChops.darker(whole.getchannel('A'), edited.getchannel('A').point(lambda v: 255 if v > 127 else 0)))
    if fine and fine < whole.width * .97:
        edited = edited.resize((round(fine), round(fine * whole.height / whole.width)), Image.Resampling.LANCZOS).resize(whole.size, Image.Resampling.LANCZOS)

    # The colours, judged on both heads at half size.
    far, near = (np.asarray(im.reduce(2)) for im in (whole, edited))
    gain, off, drift = _colours(far, near, face_area(Image.fromarray(far, 'RGBA'), tuple(v / 2 for v in face))[1])
    near = np.dstack([(near[..., :3] * gain + off).clip(0, 255), near[..., 3:]])

    # From here on only the part with the face is looked at, and measured small.
    hair, chin, cx = face
    h, (W, H) = chin - hair, whole.size
    by = 2 if h > 500 else 1
    x0, y0 = max(0, round(cx - .64 * h)) // by * by, max(0, round(hair + .16 * h)) // by * by
    box = x0, y0, x0 + (min(W, round(cx + .64 * h)) - x0) // by * by, y0 + (min(H, round(chin + .14 * h)) - y0) // by * by
    a, b = (np.asarray(im.crop(box)).astype(np.float32) for im in (whole, edited))
    b[..., :3] = (b[..., :3] * gain + off).clip(0, 255)
    small = lambda p: p if by == 1 else (p[::2, ::2] + p[1::2, ::2] + p[::2, 1::2] + p[1::2, 1::2]) / 4
    m, e, face = small(a), small(b), ((hair - y0) / by, (chin - y0) / by, (cx - x0) / by)
    picture = lambda p: Image.fromarray(p.round().clip(0, 255).astype(np.uint8), 'RGBA')
    tones = skin_tone(picture(m), face), skin_tone(picture(e), face)
    tint = 0 if None in [None if t is None else 1 for t in tones] else float(np.abs(tones[0] - tones[1]).max())
    if tint >= 1:
        b[..., :3] = _match_skin(b[..., :3], *tones).clip(0, 255)
        e = small(b)
    hair, chin, cx = face
    h, (height, width) = chin - hair, m.shape[:2]
    y, x = np.mgrid[0:height, 0:width]
    hull = face_area(picture(m), face)[0]
    solid = (m[..., 3] > 200) & (e[..., 3] > 200)
    diff = np.asarray(Image.fromarray(np.abs(m[..., :3] - e[..., :3]).max(2).clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.0017 * h))).astype(np.float32) * solid

    was = _Look(m, face)
    colour = brow_colour(was)
    was.look_for(colour)
    now = _Look(e, face, colour, was)
    drawn, lines = compare_brows(was, now, colour), np.zeros(diff.shape, bool)
    for side, one in enumerate(drawn):
        if one['old']:
            lines |= _whole(one['old'], diff.shape, .05 * h)
        for r in one['new'] + now.brows(side, was.rows[side]):
            lines |= _whole(r, diff.shape, .03 * h) if r['y'] < hair + .7 * h else r['mask']
        o, n = was.lash[side], now.lash[side]
        if o and n and diff[o['mask']].mean() > 20:  # the eye changed: old and new lash belong to it to the last hair
            lines |= o['mask'] | n['mask']

    # What changed around eyes and mouth has to come along. Strands of the fringe that moved a little do not count.
    changed = (diff > 27) & hull & (y > hair + .56 * h)
    changed = _grow(_shrink(changed, .003 * h), .003 * h)
    share = float(changed.sum() / max(1, (hull & (y > hair + .56 * h)).sum()))
    things = _things(was)
    zone = _zone(was, things)
    lines &= (np.abs(x - cx) < .44 * h) & ~things
    allowed = _grow(zone, .03 * h)
    for lift in (.05, .1, .15):  # where a gap in the fringe begins above the zone, the seam may pass above it
        allowed[:-round(lift * h)] |= zone[round(lift * h):] & (y[:-round(lift * h)] < hair + .5 * h)
    allowed = (allowed | _grow(lines, .035 * h)) & (y < chin - .016 * h) & (y > hair + .2 * h) & solid & ~things
    must = (_grow(lines, .022 * h) | _grow(changed, .012 * h) & zone) & allowed
    middle = cx, hair + .66 * h
    ring = _seam((np.asarray(Image.fromarray(diff.astype(np.uint8)).filter(ImageFilter.MaxFilter(3))) / 12) ** 2 + .15, zone, must, allowed, middle, .66 * h)
    turn = np.arange(len(ring)) * 2 * math.pi / len(ring)
    patch = Image.new('L', (a.shape[1], a.shape[0]))
    ImageDraw.Draw(patch).polygon([((middle[0] + math.cos(t) * r + .5) * by, (middle[1] + math.sin(t) * r + .5) * by) for t, r in zip(turn, ring)], fill=255)
    patch = np.asarray(patch.filter(ImageFilter.GaussianBlur(.007 * h * by))).astype(np.float32) / 255
    w = ((patch - .03) / .94).clip(0, 1) * ((a[..., 3] > 200) & (b[..., 3] > 200))

    # Along the seam the drawing takes on the tint of the approved picture; that fades out towards the middle of the face.
    depth, inner = np.hypot(x - middle[0], y - middle[1]), small(patch)
    depth -= ring[(np.arctan2(y - middle[1], x - middle[0]) * len(ring) / (2 * math.pi)).round().astype(int) % len(ring)]
    tint_ = _tint(m[..., :3], e[..., :3], (np.abs(depth) < .035 * h) & solid & (diff < 26), np.exp(np.minimum(0, depth) / (.09 * h)) * (inner > 0))
    left = np.abs(m[..., :3] - e[..., :3] - tint_)
    if by > 1:
        tint_ = np.dstack([np.asarray(Image.fromarray(tint_[..., i]).resize((a.shape[1], a.shape[0]), Image.Resampling.BILINEAR)) for i in range(3)])
    done = a.copy()
    done[..., :3] = a[..., :3] * (1 - w[..., None]) + (b[..., :3] + tint_) * w[..., None]
    result = whole.copy()
    result.paste(picture(done), box[:2])

    # ── what could be wrong ──
    rim = _grow(hull, .02 * h) & _grow(~hull, .02 * h) & (y > hair + .72 * h) & (y < chin + .02 * h)
    jaw = float((diff[rim] > 40).mean()) if rim.any() else 0
    seam = (inner > .25) & (inner < .75) & solid
    edge = float(left.max(2)[seam].mean()) if seam.any() else 0
    bare = seam & was.skin & (left.max(2) < 60)
    patchy = float(np.median(left[bare], 0).max()) if bare.sum() > 40 else 0
    k, (top, low, centre) = h / 2 * by, ((v * by + d) / 2 for v, d in ((hair, y0), (chin, y0), (cx, x0)))
    v, u = np.mgrid[0:far.shape[0], 0:far.shape[1]]
    both = (far[..., 3] > 200) & (near[..., 3] > 200) & (v < low)
    aside = both & ~((np.abs(u - centre) < .54 * k) & (v > top + .3 * k))
    outside = float(((np.abs(far[..., :3] - near[..., :3]).max(2) > 60) & aside).sum() / max(1, both.sum()))
    last, wrong, missing = _Look(small(done), face, colour, was), [], [one['state'] == 'missing' for one in drawn]
    after = compare_brows(was, last, colour)
    for side, name in enumerate(('画面左侧', '画面右侧')):
        if missing[side]:
            wrong.append(f'{name}没有画出眉毛')
        elif 'double' in (drawn[side]['state'], after[side]['state']):
            wrong.append(f'{name}出现重复的眉毛')
        elif after[side]['state'] == 'missing':
            wrong.append(f'{name}缺少眉毛')
    eyes = _eyes_apart(_eyes(was), _eyes(now))
    if eyes and eyes > 40:
        wrong.append('瞳色与原立绘不一致')
    if tint > 60:
        wrong.append('肤色与原立绘不一致')
    if jaw > .3:
        wrong.append('脸型与原立绘不一致')
    if edge > 26 or patchy > 10:
        wrong.append('脸部边缘有明显接缝')
    if outside > .2:
        wrong.append('头发或头部位置变化过大')
    if share < .03 and not any(one['state'] in ('moved', 'added') for one in after):
        wrong.append('表情几乎没有变化')
    return result, {'ok': not wrong, 'problems': wrong, 'brows': {'drawn': [one['state'] for one in drawn], 'after': [one['state'] for one in after]}, 'missing': missing, 'changed': round(share, 3), 'jaw': round(jaw, 3), 'seam': round(edge, 1), 'skin': round(patchy, 1), 'tint': round(tint, 1), 'eyes': eyes and round(eyes, 1), 'outside': round(outside, 3), 'drift': drift, 'moved': moved}


def put_square(im, square, box):
    """A changed head back into the full portrait, pixel for pixel where nothing changed."""
    out, side = im.convert('RGBA').copy(), box[2] - box[0]
    part = square.convert('RGBA').resize((side, side), Image.Resampling.LANCZOS)
    old = Image.new('RGBA', (side, side))
    old.paste(out, (-box[0], -box[1]))
    back = cut_square(im, box, square.width)  # the same way there and back, so that resampling itself changes nothing
    touched = np.asarray(ImageChops.difference(back, square.convert('RGBA'))).max(2) > 0
    mask = Image.fromarray((_grow(touched, 3) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.6)).resize((side, side), Image.Resampling.BOX)
    old.paste(part, (0, 0), mask)
    alpha = Image.new('L', (side, side))
    alpha.paste(im.convert('RGBA').getchannel('A'), (-box[0], -box[1]))
    old.putalpha(alpha)
    clip = (max(0, box[0]), max(0, box[1]), min(out.width, box[2]), min(out.height, box[3]))
    out.paste(old.crop((clip[0] - box[0], clip[1] - box[1], clip[2] - box[0], clip[3] - box[1])), clip[:2])
    return out


# ── clothes ──
def new_clothes(master, edited, face, given=None, key=None):
    """A redrawn outfit under the approved head. The drawing is lined up with the portrait, as a whole and then from place to
    place; the two are joined on the way round the head on which both show the same, however it runs: through hair, neck or a
    raised hand, never through the outline of the face. The picture grows evenly to both sides when the new clothes are
    wider, so that the middle, by which the game places it, stays. given: hair top, chin and centre of the drawing's face, for
    skin that is not recognised. key: the colour it was drawn on, which the outfit has nothing of."""
    (W, H), h = master.size, face[1] - face[0]
    found = given or same_head(master, edited, face)
    if not found:
        raise ValueError('无法在换装图中找到脸。请确认人物完整、头部与原立绘相同、背景透明或为纯色；仍无法识别时，在 face 中写明头顶的 y、下巴的 y 与脸中心比例。')
    k = h / max(1, found[1] - found[0])
    left, top = found[2] * edited.width - face[2] * W / k, found[0] - face[0] / k
    place = lambda size, x=0, y=0: edited.transform(size, Image.Transform.EXTENT, (left + x / k, top + y / k, left + (x + size[0]) / k, top + (y + size[1]) / k), Image.Resampling.BICUBIC)
    box = head_box((W, H), face)
    side, to = box[2] - box[0], 512
    here = tuple((v - o) * to / side for v, o in ((face[0], box[1]), (face[1], box[1]), (face[2] * W, box[0])))
    moved = register(cut_square(master, box, to), cut_square(place((W, H)), box, to), here, head=True)[1]
    scale, shift = moved['scale'], [v * side / to for v in moved['shift']]
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    left, top, k = left + (cx - (cx + shift[0]) / scale) / k, top + (cy - (cy + shift[1]) / scale) / k, k * scale
    # Room for wider clothes and higher shoes.
    alpha = edited.getchannel('A').point(lambda v: 255 if v > 16 else 0).getbbox() or (0, 0, edited.width, edited.height)
    x0, y0, x1, y1 = ((v - o) * k for v, o in zip(alpha, (left, top, left, top)))
    px, py = (int(min(limit, max(0, math.ceil(max(a, b))))) for limit, a, b in ((.4 * H, -x0, x1 - W), (.06 * H, 0, y1 - H)))
    size, at = (W + 2 * px, H + 2 * py), (face[0] + py, face[1] + py, face[2] * W + px)
    whole = Image.new('RGBA', size)
    whole.paste(master.convert('RGBA'), (px, py))
    drawn = place(size, -px, -py)
    body = _bent(edited, whole, drawn, at, (left - px / k, top - py / k, k))
    a, b = np.asarray(whole).astype(np.float32), np.asarray(body).astype(np.float32)

    # The colours of the head bring those of the whole drawing back, those of the face its skin.
    (hair, chin, cx), head = at, slice(max(0, round(at[0])), max(1, round(at[1])))
    gain, off, _ = _colours(a[head], b[head], np.zeros(a[head].shape[:2], bool))
    b[..., :3] = (b[..., :3] * gain + off).clip(0, 255)
    tone, got = (skin_tone(Image.fromarray(p.round().clip(0, 255).astype(np.uint8), 'RGBA'), at) for p in (a, b))
    if tone is not None and got is not None and 1 <= np.abs(tone - got).max() < 40:
        b[..., :3] = _match_skin(b[..., :3], tone, got).clip(0, 255)
    tone = np.array([245., 226., 216.]) if tone is None else tone
    solid, line, off = [p[..., 3] > 127 for p in (a, b)], _face_line(a, at, tone), _apart(a, b)
    heads = solid[0][head], np.asarray(drawn.getchannel('A'))[head] > 127
    keeps, sure = _head_part(a, b, at, tone, line)
    for _ in range(2 * max(1, round(h / 170)) + 2):  # a rest of the old clothes along the join goes as well
        keeps &= ~(_grow(~keeps, 1) & (off > 36) & ~sure)
    # What does not fit: something new on the head, hair that ends at the join.
    rim = _grow(keeps, 1) & ~keeps
    crown = _palette(a[max(0, round(hair)):round(hair + .3 * h)], 8, .1)
    beyond = _grow(keeps, .02 * h) & ~keeps & (a[..., 3] > 200) & (b[..., 3] < 60) & (_near(a, crown) < 24)
    hat = solid[1] & ~_grow(solid[0], .03 * h) & keeps
    skin = [(np.abs(p[rim][:, :3] - tone).max(1) < 75) & (p[rim][:, 0] - p[rim][:, 2] > .3 * (tone[0] - tone[2])) & (p[rim][:, 3] > 200) for p in (a, b)]
    skin = skin[0] & skin[1]
    neck = float(np.abs(a[rim] - b[rim])[:, :3].max(1)[skin].mean()) if skin.sum() > .04 * h else 0

    # Hair that was drawn in the light of a green or magenta ground loses that light, and lines what is left of the ground.
    if key is not None and np.ptp(key) > 130:
        strong = np.asarray(key) > (np.max(key) + np.min(key)) / 2
        lean = lambda p: p[..., :3][..., strong].min(-1) - p[..., :3][..., ~strong].max(-1)
        most = max(2, float(np.percentile(lean(crown), 90)) + 3)
        pure = b[..., :3][..., strong].min(2) > .55 * b[..., :3][..., strong].max(2)  # crimson is no magenta
        lit = (_near(b, crown) < 44) & (lean(b) > most + 3) | _thin(lean(b) > 24) & pure
        b[..., :3][..., strong] = np.where(lit[..., None], np.minimum(b[..., :3][..., strong], b[..., :3][..., ~strong].max(2)[..., None] + most), b[..., :3][..., strong])
    # Next to the join skin and hair of the drawing take on the shade of the portrait; cloth has none of the colours of the
    # head and keeps its own.
    alike = _grow(keeps, .05 * h) & _grow(~keeps, .05 * h) & (np.abs(a[..., :3] - b[..., :3]).max(2) < 30) & (a[..., 3] > 240) & (b[..., 3] > 240)
    close = np.clip(2.2 * np.maximum(_soft(keeps, .1 * h), .8 * _soft(keeps, .2 * h)), 0, 1)
    b[..., :3] += _tint(a[..., :3], b[..., :3], alike, close * np.clip(2 - _near(b, _palette(a[head], 12)) / 18, 0, 1))
    # A soft change where both are the same, a sharp one along lines. Mixed by how much of each there is, so that nothing
    # transparent darkens an edge.
    calm = np.clip(1.6 - _soft(np.minimum(off, 60) / 60, .008 * h) * 5, 0, 1)
    w = np.maximum(_soft(keeps, max(.6, .0035 * h)), _soft(sure, .7)) * (1 - calm) + _soft(keeps, max(1, .012 * h)) * calm
    w = np.where(sure, 1, w)
    pa, pb = w * a[..., 3], (1 - w) * b[..., 3]
    alpha = pa + pb
    out = np.dstack([(a[..., :3] * pa[..., None] + b[..., :3].clip(0, 255) * pb[..., None]) / np.maximum(alpha, 1e-3)[..., None], alpha])
    out = np.where((w >= 1)[..., None], a, out)

    around, rest = slice(max(0, round(cx - .3 * h)), round(cx + .3 * h)), rim & solid[0] & solid[1] & ~_grow(line, .02 * h)
    seen = {'face': round(float(np.abs(a - b)[round(chin - .5 * h):round(chin - .03 * h), around, :3].mean()), 1),
            'head': round(float((heads[0] & heads[1]).sum() / max(1, (heads[0] | heads[1]).sum())), 3),
            'hat': round(float(hat[:max(0, round(chin - .3 * h))].sum() / h / h), 4), 'neck': round(neck, 1), 'cut': round(float(beyond.sum() / max(1, .02 * h) / h), 3),
            'seam': round(float((np.abs(a - b)[rest][:, :3].max(1) > 48).sum() / h), 3),
            'body': round(float((b[round(chin + .1 * h):, :, 3] > 235).sum() / max(1, (a[round(chin + .1 * h):, :, 3] > 235).sum())), 2), 'enlarged': round(float(k), 2)}
    wrong = [text for bad, text in ((seen['face'] > 24 or seen['head'] < .84, '头部大小或角度与原立绘不一致'), (seen['hat'] > .012, '头部多出原立绘没有的帽子、头饰或头发'), (seen['neck'] > 34, '脖颈与原立绘的肤色不一致'),
                                    (seen['cut'] > .06, '原立绘的头发在肩部被截断'), (seen['seam'] > .1, '头发、脖颈或手与原立绘错位，衔接处有接缝'), (seen['body'] < .6, '人物主体残缺，服装可能与背景同色'), (seen['enlarged'] > 1.8, '改图尺寸过小，服装会比头部模糊')) if bad]
    return bleed(Image.fromarray(out.round().clip(0, 255).astype(np.uint8), 'RGBA')), {'ok': not wrong, 'problems': wrong, **seen, 'grown': [px, py]}


def _palette(part, n, least=0):
    """The colours most of a piece of a picture is made of."""
    part = part[part[..., 3] > 250][:, :3]
    if len(part) < 40:
        return np.full((1, 3), -999.)
    q = Image.fromarray(part.round().astype(np.uint8)[None]).quantize(n, Image.Quantize.MEDIANCUT)
    many = np.bincount(np.asarray(q).ravel(), minlength=n)
    return np.array(q.getpalette()[:3 * n]).reshape(-1, 3)[many > least * many.sum()]


def _near(a, colours):
    """How far every pixel is from the closest of these colours."""
    return np.min([np.abs(a[..., :3] - c).max(-1) for c in colours], 0)


def _apart(a, b):
    """How different two pictures look, transparent parts included."""
    a, b = (np.where(p[..., 3:] > 0, p[..., :3] - 128, 0) * p[..., 3:] / 255 for p in (a, b)), np.abs(a[..., 3] - b[..., 3]) / 2.5
    one, two = a
    return np.maximum(np.abs(one - two).max(2), b)


def _face_line(a, face, tone):
    """The lit face down to the chin with the line around it: that line is part of the head, whatever comes up to it."""
    (hair, chin, cx), h, out = face, face[1] - face[0], np.zeros(a.shape[:2], bool)
    y0, y1, x0, x1 = max(0, round(hair + .5 * h)), min(a.shape[0], round(chin + .08 * h)), max(0, round(cx - .5 * h)), min(a.shape[1], round(cx + .5 * h))
    part, pad = a[y0:y1, x0:x1], 12
    narrow = np.interp(np.arange(y0, y1), (hair + .72 * h, chin), (.5 * h, .25 * h))[:, None]  # a hand at the cheek is no chin
    lit = (part[..., 3] > 250) & (np.abs(part[..., :3] - tone).max(2) < 34) & (np.abs(np.arange(x0, x1) - cx) < narrow)
    lit = next((m for m, _ in _parts(lit, 1)), lit)
    if lit.any(0).sum() > .3 * h:  # lips, moles and blush lie inside; a neck without a shadow is as light as the face
        lit = np.maximum.accumulate(lit[::-1], 0)[::-1] & (np.arange(y0, y1)[:, None] < chin + .012 * h)
        out[y0:y1, x0:x1] = _soft(np.pad(lit, pad), .006 * h)[pad:-pad, pad:-pad] > .07
    else:
        out[y0:round(chin + .015 * h), max(0, round(cx - .3 * h)):round(cx + .3 * h)] = True
    return out


def _small(a, by):
    """A picture in numbers made `by` times smaller; what is transparent adds no colour."""
    H, W = (n // by * by for n in a.shape[:2])
    return np.asarray(Image.fromarray(a[:H, :W].clip(0, 255).round().astype(np.uint8), 'RGBA').reduce(by)).astype(np.float32)


def _head_part(a, b, face, tone, line):
    """(what stays of the approved picture, what of it nothing may touch): the head, down to the cheapest way round it, and
    its core. Worked out on a small picture. line: the face with its outline."""
    (hair, chin, cx), h, (H, W) = face, face[1] - face[0], a.shape[:2]
    by = max(1, round(h / 170))
    low = min(H, round(chin + .6 * h))
    s, d = _small(a[:low], by), _small(b[:low], by)
    h, hair, chin, cx, (rows, columns) = h / by, hair / by, chin / by, cx / by, np.mgrid[:s.shape[0], :s.shape[1]]
    off, solid = _apart(s, d), [p[..., 3] > 127 for p in (s, d)]
    # The head: the face, and what is solid above the middle of the cheeks between the outermost hairs. A raised arm is not.
    stays = np.asarray(Image.fromarray((line[:low] * 255).astype(np.uint8)).reduce(by))[:s.shape[0], :s.shape[1]] > 60
    crown = _palette(s[max(0, round(hair)):round(hair + .3 * h)], 8, .1)
    high = rows < chin - .3 * h
    hairs = solid[0] & high & (_near(s, crown) < 30)
    middle = slice(max(0, round(cx - .3 * h)), round(cx + .3 * h))
    hairs = np.any([m for m, _ in _parts(hairs, 6) if m[:max(1, round(hair + .3 * h)), middle].any()] or [hairs], 0)
    span = np.flatnonzero(hairs.any(0))
    span = (columns >= span[0]) & (columns <= span[-1]) if len(span) else np.abs(columns - cx) < .5 * h
    stays |= solid[0] & high & span
    # Hair that hangs down beside the face may not vanish either; it ends at the join then, and that is told.
    gone = solid[0] & (rows < chin) & (_near(s, crown) < 30) & ~_grow(solid[1], .02 * h)
    stays |= _grow(_shrink(gone, max(1, .006 * h)), max(1, .006 * h))
    # Clothes that are gone and clothes that came: whatever differs and is neither hair nor skin.
    light, warm = float(tone @ LUM), tone / float(tone @ LUM)
    def cloth(p):
        shade = p[..., :3] @ LUM.astype(np.float32)
        skin = (shade > .5 * light) & (np.abs(p[..., :3] / np.maximum(shade, 1)[..., None] - warm).max(2) < .13)
        return (p[..., 3] > 127) & ~skin & (_near(p, crown) >= 30)
    goes = _grow(_shrink(off > 36, 1), 1) & (cloth(s) | cloth(d)) & (rows > hair + .2 * h) & ~stays
    over = np.maximum.accumulate(stays[::-1], 0)[::-1]
    under = np.maximum.accumulate(goes & ~over, 0)
    cost = np.asarray(Image.fromarray(off.clip(0, 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))).astype(np.float32)
    way = _way(np.minimum(cost / 12, 4) ** 2 + .1 + solid[0] * (1. * (rows < chin) + .4 * np.abs(rows - chin - .02 * h) / h) + 400 * (over | under))
    part = next((m for m, _ in _parts(~way, 60) if (m & stays).any()), over)
    out = []
    for m in (part, _shrink(stays, 1)):
        large = np.zeros((H, W), bool)
        m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize((m.shape[1] * by, m.shape[0] * by), Image.Resampling.BICUBIC)) > 127
        large[:m.shape[0], :m.shape[1]], large[:m.shape[0], m.shape[1]:] = m, m[:, -1:]  # the last columns make no whole small pixel
        out.append(large | line)
    return out[0] | out[1], out[1]


def _way(cost):
    """The cheapest way from the left edge of a picture to its right one, in any direction: Dijkstra on the pixels."""
    (H, W), c = cost.shape, cost.ravel().tolist()
    best, came, done = [1e18] * (H * W), [-1] * (H * W), bytearray(H * W)
    queue = [(c[i], i) for i in range(0, H * W, W)]
    for d, i in queue:
        best[i] = d
    heapq.heapify(queue)
    steps, i = ((-1, .5), (1, .5), (-W, .5), (W, .5), (-W - 1, .7071), (1 - W, .7071), (W - 1, .7071), (W + 1, .7071)), -1
    while queue:
        d, i = heapq.heappop(queue)
        if done[i]:
            continue
        done[i], x = 1, i % W
        if x == W - 1:
            break
        for step, half in steps:
            j = i + step
            if 0 <= j < H * W and not done[j] and (x or step not in (-1, -W - 1, W - 1)):
                e = d + (c[i] + c[j]) * half
                if e < best[j]:
                    best[j], came[j] = e, i
                    heapq.heappush(queue, (e, j))
    way = np.zeros(H * W, bool)
    while i >= 0:
        way[i], i = True, came[i]
    return way.reshape(H, W)


def _bent(edited, whole, body, face, origin):
    """The drawing with the small shifts taken out that differ from place to place: a strand, a jaw or a hand lies where it
    lies in the portrait. Judged on hair and skin; clothes only follow, and a drawing that lies right is not touched.
    origin: left, top and scale of the canvas in the drawing."""
    (hair, chin, cx), h, (left, top, k) = face, face[1] - face[0], origin
    by, low = max(1, round(h / 170)), min(whole.height, round(chin + h))
    a, b = (_small(np.asarray(im.crop((0, 0, whole.width, low))).astype(np.float32), by) for im in (whole, body))
    q, known, lit = h / by, _palette(a[max(0, round(hair / by)):round(chin / by)], 12, .03), skin_tone(whole, face)
    if lit is not None:
        known = np.vstack([known, lit, lit * (.82, .7, .72), lit * (.78, .66, .7)])  # lit, and in the shadow of the chin
    cloth = [_grow(_shrink((p[..., 3] > 127) & (_near(p, known) > 26), max(1, .012 * q)), max(2, .06 * q)) for p in (a, b)]
    two = [np.dstack([(p[..., :3] * p[..., 3:] / 255 + 208 * (1 - p[..., 3:] / 255)) @ LUM.astype(np.float32), p[..., 3] * .5]) for p in (a, b)]
    other = _grow(_shrink(_apart(a, b) > 36, .03 * q), .09 * q)
    u, v = _drift(*two, q, ~(cloth[0] | cloth[1] | other))
    fade = np.clip((chin + .7 * h - np.arange(len(u))[:, None] * by) / (.5 * h), 0, 1) * np.minimum(1, .045 * q / np.maximum(np.hypot(u, v), 1e-3))
    u, v = u * fade * by, v * fade * by
    if np.hypot(u, v).max() < .4:
        return body
    # Every small tile of the canvas is taken from where the field says.
    g, (W, H) = 16, whole.size
    columns, rows = np.minimum(np.arange(W // g + 2) * g, W), np.minimum(np.arange(H // g + 2) * g, H)
    j, i = np.meshgrid(np.minimum(columns // by, u.shape[1] - 1), np.minimum(rows // by, u.shape[0] - 1))
    x, y = left + (columns[None] + u[i, j]) / k, top + (rows[:, None] + v[i, j]) / k
    tiles = [((int(columns[c]), int(rows[r]), int(columns[c + 1]), int(rows[r + 1])), (x[r, c], y[r, c], x[r + 1, c], y[r + 1, c], x[r + 1, c + 1], y[r + 1, c + 1], x[r, c + 1], y[r, c + 1]))
             for r in range(len(rows) - 1) for c in range(len(columns) - 1) if columns[c] < columns[c + 1] and rows[r] < rows[r + 1]]
    return edited.transform(whole.size, Image.Transform.MESH, tiles, Image.Resampling.BICUBIC)


def _drift(a, b, h, trust):
    """(right, down) for every pixel: how far from there b shows what a shows. Solved from the slopes of the pictures, on
    three sizes one after the other. trust: where both can be compared at all. 0 where moving does not bring them closer."""
    def box(p, r):
        r = max(1, round(r))
        for axis in (0, 1):
            n = p.shape[axis]
            c = np.cumsum(np.pad(p, [(r + 1, r) if i == axis else (0, 0) for i in range(p.ndim)], mode='edge'), axis, dtype=np.float64)
            p = (np.take(c, np.arange(2 * r + 1, n + 2 * r + 1), axis) - np.take(c, np.arange(n), axis)) / (2 * r + 1)
        return p.astype(np.float32)

    def seen(p, x, y):
        x, y = x.clip(0, p.shape[1] - 1.001), y.clip(0, p.shape[0] - 1.001)
        i, j = x.astype(int), y.astype(int)
        s, t = (x - i)[..., None].astype(np.float32), (y - j)[..., None].astype(np.float32)
        return (p[j, i] * (1 - s) + p[j, i + 1] * s) * (1 - t) + (p[j + 1, i] * (1 - s) + p[j + 1, i + 1] * s) * t

    def less(p, f):
        H, W = (n // f for n in p.shape[:2])
        return p[:H * f, :W * f].reshape(H, f, W, f, -1).mean((1, 3))
    twice, ok, u, v = lambda p, r: box(box(p, r), r), trust.astype(np.float32), *np.zeros((2, 2, 2), np.float32)
    for f in (4, 2, 1):
        one, two, fit = less(a, f), less(b, f), less(ok, f)[..., 0]
        (H, W), r = fit.shape, .045 * h / f
        y, x = np.mgrid[:H, :W].astype(np.float32)
        u, v = (2 * np.asarray(Image.fromarray(p).resize((W, H), Image.Resampling.BILINEAR)) for p in (u, v))
        for _ in range(5):
            now = seen(two, x + u, y + v)
            (gy, gx), rest = np.gradient((one + now) / 2, axis=(0, 1)), one - now
            weight = fit / (1 + (np.abs(rest).max(2) / 34) ** 2)
            xx, xy, yy, ex, ey = (twice((p * q).sum(2) * weight, r) for p, q in ((gx, gx), (gx, gy), (gy, gy), (gx, rest), (gy, rest)))
            det = (xx + 3) * (yy + 3) - xy * xy
            u, v = u + (((yy + 3) * ex - xy * ey) / det).clip(-1, 1), v + (((xx + 3) * ey - xy * ex) / det).clip(-1, 1)
            firm = (np.minimum(xx, yy) + .15 * (xx + yy)) * np.clip(1.6 - box(np.abs(rest).max(2), r) / 14, 0, 1)
            u, v = (twice(p * firm, r) / (twice(firm, r) + .8) for p in (u, v))
    H, W = u.shape
    r, n = .08 * h, twice(ok[:H, :W], .08 * h) + .02
    was, now = (twice(np.abs(a[:H, :W] - p).max(2) * ok[:H, :W], r) / n for p in (b[:H, :W], seen(b, x + u, y + v)))
    use = box(np.clip((was - now - 1) / (.3 * was + .5), 0, 1), r)
    return u * use, v * use


def same_head(master, edited, face):
    """Where the approved head is in a figure that was drawn anew, as (hair top, chin, centre in widths), or None: wherever
    the drawing is most like it, at any size. Judged from the fringe down, for there may be a hat on it. Skin alone would not
    do, for a neck or bare arms run into it."""
    (hair, chin, middle), h = face, face[1] - face[0]
    head = on(master).crop(tuple(round(v) for v in (middle * master.width - .42 * h, hair + .25 * h, middle * master.width + .42 * h, chin + .05 * h)))
    # First the whole figure, small; then the place that was found, closer, with finer steps.
    k = max(1, edited.height / 320)
    best = _most_like(on(edited), k, head, [30 * 1.06 ** i for i in range(34)])
    if best[0] < .6:
        return None
    _, high, x, y = best
    close, x, y = max(1, high * k / 100), x * k, y * k
    x0, y0 = max(0, round(x - .3 * high * k)), max(0, round(y - .3 * high * k))
    part = on(edited).crop((x0, y0, min(edited.width, round(x + 1.2 * high * k)), min(edited.height, round(y + 1.2 * high * k))))
    again = _most_like(part, close, head, [high * k / close * (1 + .015 * i) for i in range(-7, 8)])
    if again[0] > best[0] - .1:
        high, x, y = again[1] * close, x0 + again[2] * close, y0 + again[3] * close
    else:
        high *= k
    return y - .25 * high, y + .75 * high, (x + .42 * high) / edited.width


def head_in(other, master, face, box):
    """The square around the head in another picture of the same person at the same size, or None. Outfits have the middle in
    common; pictures that were trimmed on their own do not, there the head is looked for and lined up to the pixel."""
    px, py = (other.width - master.width) // 2, (other.height - master.height) // 2
    head, to = on(master.crop(box)).convert('L'), box[2] - box[0]
    there = tuple(v + p for v, p in zip(box, (px, py, px, py)))
    alike = lambda at: float(np.median(np.abs(np.asarray(on(other.crop(at)).convert('L')).astype(np.int16) - np.asarray(head))[:round(.72 * to)]))
    if alike(there) < 4:
        return there
    found = same_head(master, other, face)
    if not found:
        return None
    left, top = round(found[2] * other.width - face[2] * master.width) + box[0], round(found[0] - face[0]) + box[1]
    a, b = (np.asarray(im).astype(np.float32) for im in (head, on(other.crop((left, top, left + to, top + to))).convert('L')))
    c = np.fft.irfft2(np.fft.rfft2(b - b.mean(), (2 * to, 2 * to)) * np.conj(np.fft.rfft2(a - a.mean(), (2 * to, 2 * to))), (2 * to, 2 * to))
    y, x = (int(v) - (2 * to if v > to else 0) for v in np.unravel_index(c.argmax(), c.shape))
    there = left + x, top + y, left + x + to, top + y + to
    return there if alike(there) < 8 else None


def _most_like(im, k, head, heights):
    """(likeness, height of the head, left, top) where a picture made k times smaller is most like the piece of a head, which
    is .84 heads wide and .8 high."""
    size = max(8, round(im.width / k)), max(8, round(im.height / k))
    a = np.asarray(im.resize(size, Image.Resampling.BOX)).astype(np.float32) - 128
    (H, W), best = a.shape[:2], (0, 0, 0, 0)
    room = H * 3 // 2, W * 3 // 2
    seen, one, two = np.fft.rfft2(a, room, axes=(0, 1)), np.fft.rfft2(a.sum(2), room), np.fft.rfft2((a * a).sum(2), room)
    for high in heights:
        w, t = round(.84 * high), round(.8 * high)
        if t > .95 * H or w > .95 * W:
            break
        piece = np.asarray(head.resize((w, t), Image.Resampling.BOX)).astype(np.float32) - 128
        piece, n, flat = piece - piece.mean(), piece.size, np.conj(np.fft.rfft2(np.ones((t, w)), room))
        like = np.fft.irfft2((seen * np.conj(np.fft.rfft2(piece, room, axes=(0, 1)))).sum(2), room)
        spread = np.fft.irfft2(two * flat, room) - np.fft.irfft2(one * flat, room) ** 2 / n
        like = (like / np.sqrt(np.maximum(spread, 40. * n) * (piece * piece).sum()))[:H - t, :W - w]
        y, x = np.unravel_index(like.argmax(), like.shape)
        if like[y, x] > best[0]:
            best = float(like[y, x]), high, int(x), int(y)
    return best


# ── people in a finished scene ──
def head_colours(square, here):
    """What makes a head known by its colours: {'skin', 'hair': [the commonest first], 'lit': the hair where no shadow lies on
    it, 'eyes', 'things': [(colour, side)], 'small': the whole head as a tiny picture}. square, here: as in new_face. side:
    'left' or 'right' of the picture."""
    a, small, by = _reduced(square, here)
    look, (hair, chin, cx) = _Look(a, small), small
    h = look.h
    crown = a[max(0, round(hair + .05 * h)):round(hair + .36 * h), max(0, round(cx - .3 * h)):round(cx + .3 * h)]
    crown = crown[crown[..., 3] > 250][:, :3]
    crown = crown[np.abs(crown - look.tone).max(1) > 50]
    out = {'skin': look.tone, 'hair': np.zeros((0, 3)), 'lit': None, 'eyes': _eyes(look), 'things': [], 'small': np.asarray(square.convert('RGBA').resize((24, 24), Image.Resampling.BOX)).astype(np.float32)}
    if len(crown) >= 80:
        q = Image.fromarray(crown[:len(crown) // 40 * 40].reshape(-1, 40, 3).astype(np.uint8), 'RGB').quantize(5, Image.Quantize.MEDIANCUT)
        many = np.bincount(np.asarray(q).ravel(), minlength=5)
        colours = np.array(q.getpalette()[:15]).reshape(-1, 3)
        out['hair'] = colours[np.argsort(-many)][:4]
        good = [c for c in colours if many[np.abs(colours - c).max(1) < 22].sum() >= .3 * many.sum()]  # a hat may shade most of it
        out['lit'] = max(good or [out['hair'][0]], key=lambda c: float(c @ LUM))
    for m, n in _parts(_things(look), 6):
        (y, x), inner = np.nonzero(m), _shrink(m, .016 * h)
        if inner.sum() > .0004 * h * h:
            colour, row = np.median(a[inner][:, :3], 0), slice(max(0, round(y.mean() - .07 * h)), round(y.mean() + .07 * h))
            again = (np.abs(a[row][..., :3] - colour).max(2) < 34) & ~_grow(m, .02 * h)[row]
            if again.sum() < .25 * inner.sum() or np.ptp(np.nonzero(again)[1]) < .15 * h:  # else it is the light on the hair, a broken band of it
                out['things'].append((colour, 'left' if x.mean() < cx else 'right'))
    return out


def hair_ends(figure, face, hair):
    """How far the hair hangs below the chin, in heads, or None when it cannot be told from dark clothes."""
    top, chin, middle = face
    by = max(1, figure.height // 500)
    a = np.asarray(figure.convert('RGBA').reduce(by)).astype(np.int16)
    like = (a[..., 3] > 200) & (np.min([np.abs(a[..., :3] - c).max(2) for c in hair[:3]], 0) < 24)
    crown = slice(round((top + .1 * (chin - top)) / by), round((top + .3 * (chin - top)) / by)), slice(max(0, round(middle * a.shape[1] - .2 * (chin - top) / by)), round(middle * a.shape[1] + .2 * (chin - top) / by))
    hit = next((m for m, _ in _parts(_grow(like, 1), 8) if m[crown].any()), None)
    ends = None if hit is None else (np.percentile(np.nonzero(hit)[0], 99) * by - chin) / (chin - top)
    return None if ends is None or ends > 2.4 else float(ends)


def dress_colours(figure, face, tone):
    """The colours that cover most of a figure below its neck, bare skin left out."""
    chin, tall = face[1], face[1] - face[0]
    a = np.asarray(figure.convert('RGBA'))[round(chin + .3 * tall)::6, ::6].reshape(-1, 4)
    a = a[a[:, 3] > 250][:, :3]
    if len(a) < 200:
        return []
    q = Image.fromarray(a[:len(a) // 20 * 20].reshape(-1, 20, 3), 'RGB').quantize(8, Image.Quantize.MEDIANCUT)
    many = np.bincount(np.asarray(q).ravel(), minlength=8)
    colours, out = np.array(q.getpalette()[:24]).reshape(-1, 3), []
    for i in np.argsort(-many):
        if many[i] > .06 * many.sum() and all(np.abs(colours[i] - c).max() > 40 for c in out) and np.abs(colours[i] - tone).max() > 16:
            out.append(colours[i])
    return out[:4]


def reference(figure, heads, ground=(203, 208, 214)):
    """One person on one sheet for an image model: the approved head large, one or two more faces below it, the whole figure
    beside them. No writing on it, for that would be drawn too."""
    out = Image.new('RGB', (1440, 1440), ground)
    out.paste(on(heads[0].resize((900, 900), Image.Resampling.LANCZOS), ground), (0, 20))
    for i, head in enumerate(heads[1:3]):
        out.paste(on(head.resize((440, 440), Image.Resampling.LANCZOS), ground), (10 + 450 * i, 970))
    k = min(1390 / figure.height, 500 / figure.width)
    body = figure.convert('RGBA').resize((round(figure.width * k), round(figure.height * k)), Image.Resampling.LANCZOS)
    out.paste(on(body, ground), (1175 - body.width // 2, 1420 - body.height))
    return out


def find_heads(im, people):
    """Where the heads of known people are in a finished scene: {number in the list: box}. people: head_colours of each. A head
    is an area of skin with eyes in it and the right hair over it, all in the light of the scene. Who is not found is left out."""
    W = 480
    H = round(im.height * W / im.width)
    a = np.asarray(im.convert('RGB').resize((W, H), Image.Resampling.BOX)).astype(np.float32)
    r, g, b, light = a[..., 0], a[..., 1], a[..., 2], a @ LUM.astype(np.float32)
    rows, seen = np.arange(H)[:, None], []
    for low, high in ((195, 256), (165, 225), (130, 190), (95, 150), (65, 110)):  # apart, or a face grows together with a wall
        skin = _shrink((light > low) & (light <= high) & (r >= g - 2) & (r - b > -.02 * r) & (r - b < .55 * r) & (r - g < .36 * r), 1)
        for m, n in _parts(skin, 80):
            if n < 45:
                break
            y, x = np.nonzero(m)
            x0, x1, y0, y1 = int(x.min()), int(x.max()) + 1, int(y.min()), int(y.max()) + 1
            w, h = x1 - x0, y1 - y0
            if not (8 <= w <= .32 * W and 8 <= h <= .66 * H and .4 < w / h < 2.3):
                continue
            hull = np.zeros_like(m)
            for row in range(y0, y1):
                at = np.flatnonzero(m[row])
                if len(at):
                    hull[row, at[0]:at[-1] + 1] = True
            own = np.median(a[m], 0)
            eyes = float((hull & ~_grow(m, 1) & (rows < y0 + .8 * h) & (light < .7 * float(own @ LUM))).sum() / hull.sum())
            s, cx = max(w, .85 * h), (x0 + x1) / 2
            ring = np.zeros_like(m)
            ring[max(0, round(y1 - 1.75 * s)):max(1, round(y1 - .25 * s)), max(0, round(cx - .85 * s)):round(cx + .85 * s)] = True
            over = ring & (rows < y1 - .75 * s) & ~_grow(m, 1)
            ring &= ~_grow(hull, 1)
            if over.sum() < 15 or eyes < .003:
                continue
            for i, person in enumerate(people):
                want = person['hair'] * np.clip(own / np.maximum(person['skin'], 1), .15, 1.6)
                like = [float((np.min([np.abs(a[part] - k).max(1) for k in want], 0) < .13 * max(own.max(), 90) + 6).mean()) for part in (over, ring)] if len(want) else (0, 0)
                warm = (own[0] - own[2]) / own[0] / max(.02, (person['skin'][0] - person['skin'][2]) / person['skin'][0])
                seen.append((1.6 * like[0] + .7 * like[1] + min(1, eyes / .05) + .4 * min(1, (n / 900) ** .5) + .5 * float(np.clip(warm, 0, 1)), i, (cx - 1.2 * s, y1 - 1.9 * s, cx + 1.2 * s, y1 + .5 * s)))
    same = lambda p, q: all(min(p[i + 2], q[i + 2]) - max(p[i], q[i]) >= .4 * min(p[i + 2] - p[i], q[i + 2] - q[i]) for i in (0, 1))
    places, k, scene = [], im.width / W, Image.fromarray(a.astype(np.uint8))  # {person: (score, box)} of every head there may be
    for n, (score, i, box) in enumerate(seen):
        like, box = _resembles(scene, box, people[i]['small']) if score > 1.8 else (-1, box)
        seen[n] = score + 8 * min(.3, max(-.15, like - .5)), i, box
    for score, i, box in sorted((t for t in seen if t[0] >= 1.9), key=lambda t: -t[0]):
        place = next((p for p in places if any(same(q, box) for _, q in p.values())), None)
        if place is None:
            place = {}
            places.append(place)
        place.setdefault(i, (score, box))

    places = places[:len(people) + 2]
    if len(people) > 1 and len(places) > 1:  # two people may have the same hair: their eyes tell them apart
        for place in places:
            for i, (score, box) in place.items():
                eyes = _unlike(im, tuple(round(v * k) for v in box), people[i])[1]
                place[i] = score - (min(1, eyes / 90) if eyes else 0), box

    def shared(i, free):  # whom it suits best altogether, not one after the other
        if i == len(people):
            return 0, {}
        ways = [shared(i + 1, free)]
        for j in free:
            if i in places[j]:
                total, rest = shared(i + 1, free - {j})
                ways.append((total + places[j][i][0], {**rest, i: places[j][i][1]}))
        return max(ways, key=lambda way: way[0])
    return {i: tuple(round(v * k) for v in box) for i, box in sorted(shared(0, frozenset(range(len(places))))[1].items())}


def _resembles(scene, box, small):
    """(from -1 to 1, box): how much a place in a scene looks like a head, hair and face where they belong, turned either way,
    and where exactly it does. In any light, for only light against dark within each colour counts. Of a face half behind hair
    only a piece was found at first: the head around it may be twice as large."""
    heads = []
    for head in (small, small[:, ::-1]):
        weight = head[..., 3:] / 255
        want = head[..., :3] - (head[..., :3] * weight).sum((0, 1)) / max(1, weight.sum())
        heads.append((weight, want * weight, float(((want * weight) ** 2).sum())))

    def like(x, y, side):
        part, out = np.asarray(scene.transform((24, 24), Image.Transform.EXTENT, (x - side / 2, y - side / 2, x + side / 2, y + side / 2), Image.Resampling.BILINEAR)).astype(np.float32), -1.
        for weight, want, much in heads:
            now = (part - (part * weight).sum((0, 1)) / max(1, weight.sum())) * weight
            out = max(out, float((now * want).sum() / max(1, (float((now * now).sum()) * much) ** .5)))
        return out
    side, x, y = box[2] - box[0], (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    best = max((like(x + dx * side, y + dy * side, side * k) - .1 * abs(math.log(k)), x + dx * side, y + dy * side, side * k) for k in (.85, 1, 1.25, 1.6, 2, 2.4) for dy in (-.5, -.35, -.2, -.05, .1) for dx in (-.3, -.15, 0, .15, .3))
    for step in (.07, .035):
        _, x, y, side = best
        best = max((like(x + dx * side, y + dy * side, side * k), x + dx * side, y + dy * side, side * k) for k in (1 - step, 1, 1 + step) for dy in (-step, 0, step) for dx in (-step, 0, step))
    value, x, y, side = best
    return value - .1 * abs(math.log(side / (box[2] - box[0]))), (x - side / 2, y - side / 2, x + side / 2, y + side / 2)


def check_head(im, box, known):
    """What in a head of a finished scene is measurably not that person: ['hair', 'eyes']. box: the head with its hair, a square."""
    hair, eyes = _unlike(im, box, known)
    return ['hair'] * (hair > 62) + ['eyes'] * bool(eyes and eyes > 70)


def _unlike(im, box, known):
    """(hair, eyes): how far their colours in a head of a finished scene are from that person's, eyes None when they cannot be
    seen. The light of the scene is taken out by the skin."""
    side = max(box[2] - box[0], box[3] - box[1])
    crop = Image.new('RGBA', (side, side), (128, 128, 128, 255))
    crop.paste(im.convert('RGBA'), (-box[0], -box[1]))
    a = np.asarray(crop.resize((512, 512), Image.Resampling.LANCZOS)).astype(np.float32).copy()
    face = 62., 408., 256.  # hair, chin and middle, as in every square that head_box makes
    middle = a[210:380, 170:342, :3].reshape(-1, 3)
    lit = middle[(middle[:, 0] >= middle[:, 2]) & (middle @ LUM >= np.percentile(middle @ LUM, 45))]
    if len(lit) < 200 or not len(known['hair']):
        return 0, None
    a[..., :3] = (a[..., :3] * np.clip(known['skin'] / np.maximum(np.median(lit, 0), 8), .6, 3.5)).clip(0, 255)
    crown = a[75:150, 170:342, :3].reshape(-1, 3)
    return float(np.median(np.min([np.abs(crown - k).max(1) for k in known['hair']], 0))), _eyes_apart(_eyes(_Look(a, face)), known['eyes'])


# ── small pictures ──
def outline(im, px, colour):
    al = np.asarray(im.getchannel('A')) > 127
    grown, n = al.copy(), max(24, int(8 * px))
    for r in ([px] if px <= 6 else [px, px / 2]):
        for i in range(n):
            t = 2 * math.pi * i / n
            grown |= np.roll(al, (round(r * math.sin(t)), round(r * math.cos(t))), (0, 1))
    base = Image.new('RGBA', im.size, tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5)) + (0,))
    base.putalpha(Image.fromarray(np.where(grown, 255, 0).astype(np.uint8)))
    base.alpha_composite(im)
    return base


def icon(im, canvas=150, long_side=132, stroke=2, colour='#8c4129', ss=4):
    """Item or action icon: trimmed, scaled, the original's brown outer stroke, centred."""
    im = trim(im)
    k = long_side * ss / max(im.size)
    im, p = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS), (stroke + 1) * ss
    big = Image.new('RGBA', (im.width + 2 * p, im.height + 2 * p))
    big.paste(im, (p, p))
    big = outline(big, stroke * ss, colour)
    out = big.resize((round(big.width / ss), round(big.height / ss)), Image.Resampling.LANCZOS)
    sheet = Image.new('RGBA', (canvas, canvas))
    sheet.paste(out, ((canvas - out.width) // 2, (canvas - out.height) // 2))
    return bleed(sheet, 2)


def icon_file(raw, kind='icon'):
    """A picture as an icon like the original's: trimmed, centred and outlined, items in brown, actions in dark brown."""
    with Image.open(io.BytesIO(raw)) as image:
        image.load()
        figure = image.convert('RGBA') if transparent(image) else key_out(image, flat_key(image)) if flat_key(image) is not None else cut(image)
    if not transparent(figure):
        raise ValueError('图标需要透明或纯色背景，这张图片无法去底。整张图直接使用时，as 写 picture。')
    out = io.BytesIO()
    (icon(figure) if kind == 'icon' else icon(figure, 150, 137, 3, '#543221')).save(out, 'PNG')
    return out.getvalue()


def fitted(raw, size=None, without_backdrop=False):
    """Bring a generated or supplied picture into the shape the game expects."""
    with Image.open(io.BytesIO(raw)) as image:
        image.load()
        if without_backdrop:
            image = cut(image)
        if size and image.size != size:
            scale = max(size[0] / image.width, size[1] / image.height)
            if .5 < (image.width / image.height) / (size[0] / size[1]) < 2:
                wide = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
                left, top = (wide.width - size[0]) // 2, (wide.height - size[1]) // 2
                image = wide.crop((left, top, left + size[0], top + size[1]))
        out = io.BytesIO()
        image.convert('RGBA' if image.mode in ('RGBA', 'LA', 'P') else 'RGB').save(out, 'PNG')
    return out.getvalue()


def cut(image):
    """Remove a flat backdrop (green screen, white, or whatever single colour surrounds the figure) and trim to the figure."""
    image = image.convert('RGBA')
    a = np.asarray(image).astype(np.int16)
    if (a[..., 3] < 250).mean() > .02:  # already transparent
        box = image.getchannel('A').point(lambda v: 255 if v > 8 else 0).getbbox()
        return image.crop(box) if box else image
    edge = np.concatenate([a[0, :, :3], a[-1, :, :3], a[:, 0, :3], a[:, -1, :3]])
    key = np.median(edge, axis=0)
    if (np.abs(edge - key).max(axis=1) < 34).mean() < .8:
        return image  # no flat backdrop: leave the picture alone rather than eat into it
    distance = np.sqrt(((a[..., :3] - key) ** 2).sum(axis=2))
    solid = Image.fromarray(np.where(distance < 60, 255, 0).astype(np.uint8))
    # Only backdrop connected to the border goes: eyes or a white shirt inside the figure stay.
    flood = solid.copy()
    for x in range(0, flood.width, max(1, flood.width // 40)):
        for y in (0, flood.height - 1):
            if flood.getpixel((x, y)) == 255:
                ImageDraw.floodfill(flood, (x, y), 128)
    for y in range(0, flood.height, max(1, flood.height // 40)):
        for x in (0, flood.width - 1):
            if flood.getpixel((x, y)) == 255:
                ImageDraw.floodfill(flood, (x, y), 128)
    outside = np.asarray(flood) == 128
    green = key[1] > 150 and key[0] < 120 and key[2] < 120
    if green:  # holes between arm and body are backdrop too
        outside |= distance < 70
    alpha = Image.fromarray(np.where(outside, 0, 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(.8))
    rgb = a[..., :3].copy()
    if green:  # take the green shine off the outline
        limit = np.maximum(rgb[..., 0], rgb[..., 2])
        near = np.asarray(alpha.filter(ImageFilter.GaussianBlur(4))) < 250
        rgb[..., 1] = np.where(near & (rgb[..., 1] > limit), limit, rgb[..., 1])
    out = Image.fromarray(rgb.clip(0, 255).astype(np.uint8)).convert('RGBA')
    out.putalpha(alpha)
    box = alpha.point(lambda v: 255 if v > 8 else 0).getbbox()
    return out.crop(box) if box else out


def sheet(cells, cell=(340, 340), columns=4, bg=(120, 128, 140)):
    """Pictures next to each other with a caption, for the model or the author to look at."""
    rows = math.ceil(len(cells) / columns)
    out = Image.new('RGB', (min(columns, len(cells)) * (cell[0] + 8), rows * (cell[1] + 30)), bg)
    draw = ImageDraw.Draw(out)
    font = _font(17)
    for i, (im, text) in enumerate(cells):
        x, y = i % columns * (cell[0] + 8), i // columns * (cell[1] + 30)
        t = im.convert('RGBA')
        t.thumbnail(cell, Image.Resampling.LANCZOS)
        out.paste(t, (x + (cell[0] - t.width) // 2, y + cell[1] - t.height), t)
        draw.text((x + 6, y + cell[1] + 4), str(text)[:26], font=font, fill=(255, 255, 255))
    return out


def _font(size):
    from PIL import ImageFont
    for name in ('/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/STHeiti Medium.ttc', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()
