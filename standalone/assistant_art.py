"""Portrait work for the assistant: cut out, expressions, outfits, whole new portraits.

The model only draws. Everything that must not go wrong is done here: which area it draws anew, lining the drawing up with
the approved portrait, sending a face without brows or with four of them back, and putting the result where the game looks.
Nothing is ever painted in or pasted on to make up for what a drawing lacks.
"""
import copy
import io
import json
import re
import secrets
from pathlib import Path

from PIL import Image, ImageChops, ImageOps

import art_kit as kit
import wording

KEYS = {'绿色 #00B140': (0, 177, 64), '品红 #FF00FF': (255, 0, 255), '蓝色 #0047FF': (0, 71, 255)}
WORDS = {'绿色 #00B140': r'绿|青|翠|墨绿|薄荷|green|teal|mint|olive|emerald|lime|cyan', '品红 #FF00FF': r'品红|粉|紫|玫|桃|洋红|magenta|pink|purple|violet|rose|fuchsia', '蓝色 #0047FF': r'蓝|靛|藏青|牛仔|blue|navy|indigo|denim|cobalt'}
# number: (name, how it is drawn, the same in English); measured on the original's expression pictures. The brows are named every time.
FACES = {
    1: ('高兴', '眉上扬成弧，眼睛闭成向上的弧线，张嘴露上齿和舌头，两颊浅粉', 'both brows raised in soft arcs, eyes closed in upward arcs, open laughing mouth with upper teeth and tongue, light pink cheeks'),
    2: ('生气', '眉压低收紧，眉间两道短褶，眼变窄，咬牙或嘴角向下', 'both brows pulled down and together in a V, two short creases between them, narrowed eyes, clenched teeth'),
    3: ('伤心', '眉心抬起，眼皮半垂，眼角有泪，小嘴下撇', 'inner ends of both brows raised, half-lowered lids, a tear at the eye corner, small downturned mouth'),
    4: ('害羞', '眉心微抬，横过鼻梁的一条粉色，上面加斜排细红线，眼睛看向一侧，抿嘴笑', 'inner ends of both brows slightly raised, a pink band across nose and cheeks with fine slanted red hatching, eyes looking aside, small shy smile'),
    5: ('喜欢', '眉舒展成弧，眼神柔和，眼皮略低，高光加大，浅腮红，微张嘴笑', 'both brows relaxed in gentle arcs, soft slightly lowered lids, larger catch-light, light blush, gentle open smile'),
    6: ('认真', '眉略压低、平直，目光直视，嘴一条平线', 'both brows level and slightly lowered, steady gaze, flat mouth line'),
    7: ('疑惑', '一边眉抬高，另一边平，嘴小而歪', 'one brow raised and the other level, small slanted mouth'),
    8: ('惊讶', '眉抬高，瞳孔缩到八成，四周露眼白，小口张开，脸侧一滴汗', 'both brows high, pupils at 80 % size with white all around, small open mouth, one sweat drop'),
    9: ('得意', '一边眉扬起，另一边略低，眼半闭，单侧嘴角上翘', 'one brow up and the other slightly lowered, half-lidded eyes, one-sided grin'),
    10: ('微笑', '眉舒展，眼睛睁开，嘴角上扬，不露齿', 'both brows relaxed in gentle arcs, eyes open, wide closed-mouth smile'),
    11: ('坏笑', '眉一高一低，眼变窄，歪嘴露齿笑', 'one brow high and the other low, narrowed eyes, crooked grin showing teeth'),
    12: ('担心', '眉心抬起，眼睁大，小嘴平直，脸侧一滴汗', 'inner ends of both brows raised, wide eyes, small flat mouth, one sweat drop'),
    13: ('害怕', '眉心抬起，瞳孔缩小，嘴成波浪线，两滴汗', 'inner ends of both brows raised high, tiny pupils, wavy mouth, two sweat drops'),
    14: ('难过', '眉心微抬，眼睛看下方，眼皮低垂，嘴角向下，没有眼泪', 'inner ends of both brows raised, eyes cast down, lowered lids, mouth corners down, no tears'),
    15: ('咆哮', '眉成 V 形，眉间几道粉褐褶痕，嘴张大露上下齿', 'both brows in a steep V, several creases between them, wide open mouth showing both rows of teeth'),
    16: ('窘迫', '眉心微抬，腮红加一滴汗，眼睛看向一侧，嘴成波浪线', 'inner ends of both brows raised, blush band plus one sweat drop, eyes aside, wavy mouth'),
    17: ('不满', '眉略压低，眼半闭，嘴歪向一边', 'both brows lowered, half-lidded eyes, mouth pushed to one side'),
    18: ('冷笑', '眉平而略低，眼半闭向下看，单侧嘴角微抬，不露齿，没有腮红', 'both brows level and slightly lowered, half-lidded eyes looking down, one mouth corner raised slightly, no teeth, no blush'),
    19: ('无语', '眉平，眼半闭，嘴一条平线，脸侧一滴汗', 'both brows level, flat half-lidded eyes, flat mouth line, one sweat drop'),
    20: ('苦笑', '眉心抬起，眼略眯，嘴角勉强上扬，脸侧一滴汗', 'inner ends of both brows raised, slightly narrowed eyes, forced smile, one sweat drop'),
}
STILL = '静态立绘，取自原版人物 {}'  # the note on a person made for an original one, by which it is found again
STAGES = {'小学': 0, '中学': 1}


def _error(text, code='error'):
    import studio_agent
    return studio_agent.AgentError(text, code=code)


def _open(source, name=None):
    """A picture from a file or from memory, upright: phones only write down how they were held."""
    try:
        with Image.open(source) as im:
            im.load()
            im = ImageOps.exif_transpose(im).convert('RGBA')
            if im.width * im.height > 25_000_000:  # nothing in the game is larger, and cutting out needs many times the size
                k = (25_000_000 / (im.width * im.height)) ** .5
                im = im.resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
            return im
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise _error(f'图片无法打开：{name or (source if isinstance(source, (str, Path)) else "文件已损坏或不是图片")}。', 'bad_picture') from None


def _show(im, limit=1500):
    """A picture inside a tool result, small enough to look at."""
    import base64
    im = im.convert('RGB')
    im.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, 'JPEG', quality=86)
    return {'type': 'image', 'data': base64.b64encode(out.getvalue()).decode(), 'mimeType': 'image/jpeg'}


def _answer(value, *pictures):
    return {'_content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False)}, *[_show(p) for p in pictures]]}


# ── background ──
def cut_out(h, a, im=None):
    """(picture without background, how). Own transparency first, then a flat key colour, then the author's ComfyUI."""
    im = im or _open(Path(str(a.get('file') or '')).expanduser())
    if kit.transparent(im):
        return im, '图片自带透明背景'  # the author's own cut-out stays as it is, down to the last drop
    key, way = kit.flat_key(im), str(a.get('way') or '')
    if key is None and kit.flat_key(kit.unframed(im)) is not None:  # drawn narrower than the model can, with even bars beside it
        im = kit.unframed(im)
        key = kit.flat_key(im)
    if key is not None and way != 'comfyui':
        return kit.tidy(kit.key_out(im, key)), '纯色背景去底'
    import comfy
    try:
        out, how = h.assistant.comfy().cut_out(im, (h.assistant.settings().get('media') or {}).get('comfyui'))
        return kit.tidy(out), f'ComfyUI 工作流“{how}”' if not how.isascii() else f'ComfyUI 节点 {how}'
    except comfy.ComfyError as error:
        out = kit.cut(im)
        if kit.transparent(out):
            return kit.tidy(out), '单色背景去底'
        raise _error(f'抠图未完成：{wording.told(error)}背景较复杂时，可在“工坊设置 › AI 助手”中填写 ComfyUI 的位置，或重新生成纯绿色（#00B140）背景的图片。') from None


def tool_cut_out(h, a):
    out, how = cut_out(h, a)
    if a.get('trim', True):
        out = kit.trim(out)
    source = Path(str(a['file'])).expanduser()
    target = _folder(h) / (re.sub(r'[^\w\u4e00-\u9fff-]+', '-', source.stem)[:40] + '-' + secrets.token_hex(3) + '.png')
    kit.bleed(out).save(target)
    dark, light = kit.on(out, (52, 58, 66)), kit.on(out, (236, 232, 224))
    return _answer({'file': str(target), 'size': list(out.size), 'how': how, 'check': '附图为深、浅两种底色上的效果，请确认边缘没有残留、主体没有缺损。'}, kit.sheet([(dark, '深色底'), (light, '浅色底')], (480, 640), 2))


# ── where things are ──
def _folder(h):
    folder = h.session.work / 'art'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _job(h, ident):
    path = _folder(h) / f'{ident}.json'
    if not re.fullmatch(r'[a-f0-9]{8}', str(ident)) or not path.is_file():
        raise _error('job 无效，请使用 prepare_portrait 返回的 job。')
    return json.loads(path.read_text(encoding='utf-8'))


def _portraits(author, pid, person, grade):
    """{outfit: {expression: file}} of the still pictures a person has at one stage."""
    store = author.store
    project = store.project(pid)
    faces, row = {**store.catalog_rows('ModFaceCfg'), **store.editing_rows(project, 'ModFaceCfg')}, _row(author, pid, person)
    out = {}

    def add(slot, face, url):
        if not url or face in out.get(slot, {}):
            return
        try:
            url = str(url)
            out.setdefault(slot, {})[face] = store.asset(pid, url if re.match(r'(?i)(mods|textures|studentagestudio)[\\/]', url) else 'role_full/' + url)
        except Exception:
            pass
    for key, face in faces.items():
        if str(key).isdigit() and int(key) // 1000 == person:
            add(int(key) // 100 % 10, int(key) % 100, face.get('icon' if grade else 'icon_xx'))
    urls = row.get('url2' if grade else 'url') or []
    for slot, url in enumerate(urls):
        if not slot or url != urls[0]:  # the places between two outfits show the first one
            add(slot, 0, url)
    return out


def _row(author, pid, person):
    return {**author.store.catalog_rows('PersonCfg'), **author.store.editing_rows(author.store.project(pid), 'PersonCfg')}.get(str(person)) or {}


def _names(author, pid, person):
    """What the author calls the expressions: {(outfit, expression): name}."""
    rows = {**author.store.catalog_rows('ModFaceCfg'), **author.store.editing_rows(author.store.project(pid), 'ModFaceCfg')}
    return {(int(k) // 100 % 10, int(k) % 100): r['name'] for k, r in rows.items() if str(k).isdigit() and int(k) // 1000 == person and isinstance(r, dict) and r.get('name')}


# ── people who move ──
# The game shows still pictures only for people without a moving model, and a row for one of its own people changes them in
# every story it tells. So a drawing for an original person goes to a new one of the same name, made of stills, with all
# expressions the original has; the original keeps moving.
def _moves(row, grade):
    return any(row.get('l2d2' if grade else 'l2d') or [])


def _who(author, doc, value):
    """A name shared by an original person and the still one made for them means the original: drawings find their way from
    there, also for a stage the still one has not been drawn in yet."""
    rows = doc.get('persons') or {}
    same = [int(k) for k, r in rows.items() if r.get('name') == str(value).strip()]
    first = [m for m in same if any(rows[str(k)].get('note') == STILL.format(m) for k in same)]
    return first[0] if len(same) == 2 and first else author._speaker(doc, value)


def _still_person(author, pid, person):
    rows = author.store.editing_rows(author.store.project(pid), 'PersonCfg')
    return next((int(k) for k, r in rows.items() if isinstance(r, dict) and r.get('note') == STILL.format(person)), None)


def _made(author, pid, job):
    """Whom the pictures of an order belong to. Of several orders for one original person the first that is finished makes the new one."""
    return job['person'] or (_still_person(author, pid, job['from']) if job.get('from') is not None else None)


def _stills(store, person, row, grade, outfit, gender=1):
    """({expression: file}, how to cut them, where the game would show them) for a person who moves. gender: of the protagonist."""
    import portraits
    models, key = row.get('l2d2' if grade else 'l2d') or [], 'l2d2' if grade else 'l2d'
    native = person if str(person) in store.catalog_rows('PersonCfg') else next((int(k) for k, r in store.catalog_rows('PersonCfg').items() if (r.get(key) or [None])[0] == models[0]), None)
    if native is None:
        raise _error('该人物的动态立绘无法转换为图片。请先为人物设置静态立绘，或在 file 中写明底图的位置。')
    try:
        files, frame = portraits.stills(store.game, native, grade, outfit, *([gender] if gender != 1 else []))
    except Exception as error:
        wording.keep(error, '读取原版立绘')
        raise _error(f'原版人物的立绘读取失败：{wording.why(error)}。请在人物页打开该人物，等待立绘显示后再试。', 'stills') from None
    with Image.open(files[0]) as im:
        size, box = im.size, im.convert('RGBA').getchannel('A').point(lambda v: 255 if v > 10 else 0).getbbox()
    places = row.get('l2dParm2' if grade else 'l2dParm') or [[1, 0, 0, 0]]  # the protagonist has a second one, for a girl
    scale, x, y, flip = [*map(float, (places[1 if person == 0 and gender == 2 and len(places) > 1 else 0] + [0, 0, 0, 0])[:4])]
    s, side = scale * frame[3] / size[1], -1 if flip == 1 else 1
    # The game (L2DModel.SetL2D) and scene.js turn a mirrored model about the middle of its place: x changes sides as well.
    middle = side * (x + (frame[0] + frame[2] / 2) * scale + ((box[0] + box[2]) / 2 - size[0] / 2) * s)
    bottom = y + frame[1] * scale + (size[1] - box[3]) * s
    return files, {'box': list(box), 'flip': side < 0}, [round(middle), round(bottom - 50 + (box[3] - box[1]) * s / 2), round(s, 3)]


def _cut_still(path, how):
    with Image.open(path) as im:
        out = im.convert('RGBA').crop(tuple(how['box']))
    return ImageOps.mirror(out) if how['flip'] else out


def _face(im, given=None):
    if given:
        if not (isinstance(given, list) and len(given) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in given)):
            raise _error('face 写三个数：头顶的 y、下巴的 y、脸中心在图宽中的比例（0 至 1）。')
        hair, chin, middle = map(float, given)
        if not (0 <= hair < chin <= im.height and chin - hair >= 24 and 0 < middle < 1):
            raise _error(f'face 超出图片范围。该图高 {im.height} 像素：头顶的 y 应小于下巴的 y，两者都在图内；脸中心写 0 至 1 之间的比例。')
        return hair, chin, middle
    return kit.find_face(im)


def _ruler(im):
    """The portrait's upper half with numbered lines, for reading hair top and chin off by eye."""
    from PIL import ImageDraw
    part = kit.on(im.crop((0, 0, im.width, round(im.height * .36))))
    draw, font = ImageDraw.Draw(part), kit._font(max(14, im.height // 90))
    for y in range(0, part.height, max(20, im.height // 50)):
        draw.line((0, y, part.width, y), fill=(255, 80, 80), width=1)
        draw.text((2, y), str(y), font=font, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
    return part


# ── before drawing ──
def prepare(h, a):
    kind, author, pid = str(a.get('kind') or 'expression'), h.get_studio(), h.session.data['project']
    if kind not in ('expression', 'outfit', 'portrait', 'cg'):
        raise _error('kind 可写：expression（表情）、outfit（服装）、portrait（新立绘）、cg（有人物的插画）。')
    doc = author._load(pid)[1]
    if kind == 'cg':
        return _order_scene(h, author, pid, doc, a)
    person = _who(author, doc, a['person']) if a.get('person') not in (None, '') else None
    if person is not None and person <= 0:
        raise _error('主角与旁白没有可制作的立绘。请选择其他人物，或新建人物。')
    row = (doc.get('persons') or {}).get(str(person)) or {}
    stage = str(a.get('stage') or '中学')
    if stage not in STAGES:
        raise _error('stage 可写：小学、中学。')
    grade, group = STAGES[stage], str(a.get('group') or '') or kit.group_of(row.get('gender') or (2 if a.get('gender') == '女' else 1), STAGES[stage])
    if group not in kit.STAGE:
        raise _error('group 可写：' + '、'.join(kit.STAGE))
    ident, folder = secrets.token_hex(4), _folder(h)
    job = {'id': ident, 'kind': kind, 'person': person, 'name': row.get('name'), 'grade': grade, 'group': group, 'outfit': 0}
    if kind == 'portrait':
        if _moves(row, grade) and _still_person(author, pid, person):
            job['person'] = _still_person(author, pid, person)
        elif _moves(row, grade):
            wish = h.assistant.ask(h.session, {'title': f'“{row.get("name") or person}”使用动态立绘', 'reason': '新立绘是静态图片。替换后，该人物在所有剧情中都改为静态立绘，原有表情不再显示。', 'options': [{'id': 'new', 'label': '新建同名人物'}, {'id': 'replace', 'label': '替换原人物'}, {'id': '', 'label': '取消'}]})
            if wish not in ('new', 'replace'):
                raise _error('作者取消了制作。', 'refused')
            job['person'] = None if wish == 'new' else person
        uniform, words = _uniform(author, str(a.get('look') or '') + str(a.get('name') or ''), grade, '女' in group)
        if words:
            extra = {'clothes': _dressed(str(a.get('look') or ''), words, 1 if uniform else 0) + '。写进提示词，照原版校服画，不自行设计。'}
            if uniform:
                uniform.save(folder / f'{ident}-uniform.png')
                extra['references'] = [str(folder / f'{ident}-uniform.png')]
        else:
            extra = {}
        _keep(h, job)
        return {**extra, 'job': ident, 'canvas': '1024x2304，或 9:16 的最大尺寸', 'proportion': f'{kit.HEADS[group]} 头身', 'background': '透明；不支持透明时用纯绿色 #00B140（服装含绿色时改用品红 #FF00FF）',
                'rules': '全身，从头发到鞋底都在画面内，四周留 3%；头和上身略微朝向画面左侧，两只眼睛都可见，两道眉毛完整清晰；平静、闭嘴浅笑；与胸口同高平视，没有透视变形；细而均匀的墨线，皮肤边缘暗红褐、衣服同色系深色；赛璐璐两段明暗，暗部偏紫红；不要地面、影子、光晕、文字。',
                'then': f'生成后调用 finish_portrait(job="{ident}", results=[{{"file": 图片路径}}])，会自动抠图、量头身、定舞台位置，并生成头像与半身照。'}
    if person is None:
        raise _error('请写明 person。')
    notes, files = [], {}
    if _moves(row, grade) and not a.get('file'):
        twin = _still_person(author, pid, person)
        if twin and _portraits(author, pid, twin, grade):
            notes.append(f'原版人物保持不变，本次使用为其制作的静态人物（编号 {twin}）。')
            person, row = twin, _row(author, pid, twin)
            job['person'] = person
        else:
            job['outfit'] = author._outfit(pid, person, a['outfit']) if a.get('outfit') not in (None, '') else 0
            files, job['cut'], spot = _stills(author.store, person, row, grade, job['outfit'])
            job |= {'person': twin, 'from': person, 'stills': {str(k): str(v) for k, v in files.items()}, 'spot': {'urlParm': spot, 'bubbleParm': row.get('bubbleParm2' if grade else 'bubbleParm') or [kit.STAGE[group][2]]}}
            notes.append('该人物使用动态立绘，游戏无法为动态立绘追加图片。完成时会新建一位同名人物，使用静态立绘并带上原有的全部表情；原人物不变，请告知作者。')
    if not files:
        have = _portraits(author, pid, person, grade)
        if a.get('outfit') not in (None, ''):
            job['outfit'] = author._outfit(pid, person, a['outfit'])
            if have and job['outfit'] not in have:
                raise _error(f'该人物在{stage}阶段没有第 {job["outfit"]} 套服装的立绘。已有：' + '、'.join(map(str, sorted(have))) + '。')
        base = Path(str(a['file'])).expanduser() if a.get('file') else (have.get(job['outfit']) or {}).get(0)
        if not base:
            raise _error(f'“{row.get("name") or person}”在{stage}阶段没有可用的立绘。请先用 kind="portrait" 制作立绘，或在 file 中写明原立绘的位置。')
        master = _open(base)
    else:
        master = _cut_still(files[0], job['cut'])
    if not kit.transparent(master):
        master = cut_out(h, {}, master)[0]
    face = _face(master, a.get('face'))
    if not face:
        return _answer({'need': 'face', 'note': '未能确定头顶与下巴的位置。请从附图的刻度中读出：头发最高处的 y、下巴的 y、脸中心在图宽中的比例，写进 face 后再次调用。'}, _ruler(master))
    kept = folder / f'{ident}-base.png'
    master.save(kept)
    job |= {'base': str(kept), 'face': [float(v) for v in face]}
    if kind == 'expression':
        result, view = _order_faces(author, doc, job, master, a, folder)
    else:
        result, view = _order_clothes(h, author, pid, job, master, a, folder)
    if notes:
        result['note'] = ''.join(notes)
    _keep(h, job)
    return _answer(result, view)


def _keep(h, job):
    (_folder(h) / f"{job['id']}.json").write_text(json.dumps(job, ensure_ascii=False), encoding='utf-8')


def _order_faces(author, doc, job, master, a, folder):
    ident, box = job['id'], kit.head_box(master.size, job['face'])
    job['box'] = list(box)
    square, here = kit.cut_square(master, box), _here(job, master.width)
    plain, out, mask = kit.on(square), folder / f'{ident}-head.png', folder / f'{ident}-mask.png'
    plain.save(out)
    zone = kit.face_zone(square, here)
    clear = plain.convert('RGBA')
    clear.putalpha(Image.fromarray((~zone * 255).astype('uint8')))
    clear.save(mask)
    light = Image.composite(plain, Image.new('RGB', plain.size, (90, 200, 255)), Image.fromarray((~zone * 115 + 140).astype('uint8')))
    job['brows'] = kit.brow_style(square, here)
    if job.get('from') and job['brows']['way'] == 'over':  # the original never draws them on top of the hair
        job['brows']['way'] = 'behind'
    prompts = {}
    for n in [_number(author, doc, job['person'] or job.get('from'), w) for w in a.get('expressions') or ['高兴', '生气', '难过', '害羞', '惊讶', '担心', '认真']]:
        name, zh, en = FACES.get(n) or (f'表情 {n}', str(a.get('look') or ''), str(a.get('look') or ''))
        prompts[name] = {'expression': n, 'zh': zh, 'prompt': f'Edit this approved head of one character. Redraw the face as ONE piece: both eyebrows, the eyes, the mouth and the strands of the fringe that hang in front of them, from well above the eyebrows down to the chin. New expression: {en}. {_brow_words(job["brows"])} Every strand of the fringe keeps its place, width and length; draw the strands around the eyebrows together with them, in the same line style and sharpness, so that nothing looks added afterwards. The eyes keep their design: iris colours and gradient, catch-lights, shape of the lashes. Moles, plasters and glasses stay. Outside that area keep everything pixel-identical: face outline, the rest of the hair, ears, neck, accessories, clothes, head position, size, angle, colours, lighting, plain background, canvas 1024x1024. Same flat two-tone cel style with thin dark-maroon lines. Do not sharpen, smooth or recolour anything.'}
    return {'job': ident, 'picture': str(out), 'mask': str(mask), 'edits': prompts,
            'how': f'以 picture 为底图逐个改图，每种表情单独生成一张 1024×1024 的图片，prompt 原样使用，不缩写、不改写。附图右侧的浅蓝色为重画范围：眉毛、眼睛、嘴和眉毛前面的刘海一起重画，眉毛四周留有移动的空间。生图工具支持蒙版时把 mask 一并传入（透明处为重画范围）；使用 generate_image 时写 references=[picture]、mask=mask。全部生成后调用 finish_portrait(job="{ident}", results=[{{"expression": 编号, "file": 图片路径}}])，重画范围以外保持原立绘。'}, kit.sheet([(plain, '底图'), (light, '重画范围')], (520, 520), 2)


# The school uniform as the original portraits show it. Boys and girls wear the same design, only cut to the figure.
UNIFORM = {0: 'white short-sleeved polo shirt with a royal-blue collar and placket (#6387db, shadow #4563ab), three white buttons and two royal-blue stripes running along shoulders and sleeves; royal-blue shorts ending above the knee with two white side stripes; white ribbed ankle socks; plain white lace-up sneakers',
           1: 'white short-sleeved polo shirt with a steel-blue collar and placket (#759fc9, shadow #517599), three white buttons and a steel-blue panel under the arm, no stripes and no badge; long straight steel-blue track trousers with one white side stripe and gathered cuffs; plain white lace-up sneakers'}
JACKET = 'zip-up school track jacket over it: white shoulders and upper chest, steel-blue body, sleeves and collar, two slanted stripes on each upper sleeve'


def _uniform(author, said, grade, girl):
    """(picture from the neck down, words) of the original school uniform when that is asked for: it is copied, never invented."""
    if not re.search(r'校服|school\s+(uniform|track|jacket)', said, re.I):
        return None, ''
    words = UNIFORM[grade] + ('; ' + JACKET if grade and re.search(r'外套|冬|jacket|winter', said, re.I) else '')
    try:
        import portraits
        files, _ = portraits.stills(author.store.game, 0, grade, 1, *([2] if girl else []))
        with Image.open(files[0]) as im:
            figure = im.convert('RGBA')
        face = kit.find_face(figure)
        figure = figure.crop((0, round(face[1]) if face else round(.17 * figure.height), figure.width, figure.height))
        return kit.on(kit.roomy(figure.crop(figure.getchannel('A').getbbox()))), words
    except Exception:  # without the game's picture the words still say it exactly
        return None, words


def _dressed(look, words, picture):
    """What to write for the clothes when they are, or go with, the original uniform. picture: which reference shows it."""
    shown = f' as in picture {picture}, which shows the clothes only: copy their cut, colours, stripes, collar and buttons, not the pose or the body' if picture else ''
    return (look or 'the school uniform') + f'. The school uniform is exactly the one of the game{shown}: {words}'


def _order_clothes(h, author, pid, job, master, a, folder):
    ident, look = job['id'], str(a.get('look') or '')
    said = look + ' ' + str(a.get('name') or '')
    uniform, words = _uniform(author, said, job['grade'], '女' in job['group'])
    if uniform:
        job['uniform'] = str(folder / f'{ident}-uniform.png')
        uniform.save(job['uniform'])
    if words:
        look = _dressed(look, words, 2 if uniform else 0)
    name, colour = next(((k, v) for k, v in KEYS.items() if not _near(master, v) and not re.search(WORDS[k], said, re.I)), None) or next(((k, v) for k, v in KEYS.items() if not re.search(WORDS[k], said, re.I)), list(KEYS.items())[1])
    view, out = kit.on(kit.roomy(master), colour), folder / f'{ident}-body.png'
    view.save(out)
    job['label'], result = str(a.get('name') or '')[:20], {'references': [str(out), job['uniform']]} if uniform else {}
    if job.get('from'):
        job['slot'], place = 0, '默认服装'  # the new person exists for these clothes
    else:
        taken, asked = _slots(author, pid, job['person']) | _ordered(h, job['person']), a.get('slot')
        if asked not in (None, ''):
            job['slot'], job['named'] = int(asked), True
            if not 0 < job['slot'] <= 9:
                raise _error('slot 可写 1 至 9。0 为默认服装，请用 kind="portrait" 更换。')
            if job['slot'] in _slots(author, pid, job['person']):
                result['replaces'] = f'第 {job["slot"]} 套已有服装。完成后将被替换；需要保留时请不写 slot。'
        else:
            job['slot'] = _free(taken, re.search(r'校服|制服|uniform', said, re.I))
        place = f'第 {job["slot"]} 套'
    return {'job': ident, 'picture': str(out), 'slot': job['slot'], 'place': place, **result,
            'prompt': f'Edit this approved full-body sprite. Change ONLY the clothes and shoes to: {look or "<describe the outfit>"}. Keep identical: head, face, eyebrows, hair, skin, hands, pose, proportions, size and place of the figure on the canvas, canvas size, line thickness, two-tone flat shading, light from the upper left. Head and both hands stay exactly where they are, stroke for stroke, and the clothes lie around them: collar, scarf or hood end below the chin and leave the whole outline of the face free, sleeves end at the wrist, long hair falls over the new clothes as it falls over the old ones. Nothing new on the head or in the hair. New clothes follow the existing pose; folds are few and hard-edged. Keep the background one flat colour exactly {name.split()[-1]} up to all four edges, no bars, no floor, no shadow.',
            'how': f'以 picture 为底图改图，prompt 原样使用，画布比例不变，尺寸尽可能大；使用 generate_image 时写 size="立绘"、references=' + ('references。第 2 张是原版校服，两张都要作为参考图，款式、取色与条纹照原版画' if uniform else '[picture]') + f'。生成后调用 finish_portrait(job="{ident}", results=[{{"file": 图片路径}}])。头部会换回原立绘，头发、脖颈与抬起的手自动对齐，已有的表情会自动套到新服装。'}, view


# ── scenes with known people in them ──
def _approved(author, pid, doc, given, stage):
    """One person of a scene as the game shows them: the still picture, more faces, and how high they stand on the stage."""
    given = given if isinstance(given, dict) else {'person': given}
    if given.get('person') in (None, ''):
        raise _error('people 写画面中的人物，例如 ["苏晚", {"person": "薛诗蕾", "outfit": "校服", "expression": "高兴", "doing": "holding an umbrella"}]。')
    person, grade = _who(author, doc, given['person']), STAGES[stage]
    if person < 0:
        raise _error('旁白不是人物，不能出现在 people 中。')
    row, gender = (doc.get('persons') or {}).get(str(person)) or {}, 2 if person == 0 and given.get('gender') == '女' else 1
    # By name the still one made for this mod, in its new clothes; by number the original as it is.
    twin = str(given['person']).strip() != str(person) and _moves(row, grade) and _still_person(author, pid, person)
    if twin and _portraits(author, pid, twin, grade):
        person, row = twin, _row(author, pid, twin)
    name, slot = row.get('name') or str(person), author._outfit(pid, person, given['outfit']) if given.get('outfit') not in (None, '') else 0
    if _moves(row, grade):
        files, how, spot = _stills(author.store, person, row, grade, slot, gender)
        load = lambda n: _cut_still(files[n], how)
    else:
        have = _portraits(author, pid, person, grade)
        if 0 not in have.get(slot, {}):
            raise _error(f'“{name}”在{stage}阶段没有' + (f'第 {slot} 套服装的立绘。已有：' + '、'.join(map(str, sorted(have))) + '。' if have else '立绘。请先用 kind="portrait" 制作。'))
        files, spot = have[slot], row.get('urlParm2' if grade else 'urlParm')
        load = lambda n: _open(files[n])
    figure = load(0)
    if not kit.transparent(figure):
        figure = kit.cut(figure)
    gender = 2 if row.get('gender') == 2 else gender
    group = kit.group_of(gender, grade)
    face = kit.find_face(figure) or (0, round(figure.height / kit.HEADS[group]), .5)
    wish = [_number(author, doc, person, given['expression'])] if given.get('expression') not in (None, '') else []
    box, heads = kit.head_box(figure.size, face), []
    square, height = kit.cut_square(figure, box), None
    for n in dict.fromkeys([*wish, 10, 1, 8, 2, 14]):
        other = load(n) if n and n in files and len(heads) < 2 else None
        if other and other.size == figure.size and ImageChops.difference(other, figure).convert('RGB').getbbox():  # many are the calm face again
            heads.append(kit.cut_square(other, box))
    if isinstance(spot, list) and len(spot) == 3 and spot[2] and spot != [0, 0, 1]:
        height = 50 + spot[1] + (figure.height / 2 - face[0]) * spot[2], (face[1] - face[0]) * spot[2]
    return {'person': person, 'name': name, 'outfit': slot, 'doing': str(given.get('doing') or '').strip(' .。'), 'marks': str(given.get('marks') or '').strip(' .。'),
            'gender': gender, 'figure': figure, 'face': face, 'square': square, 'heads': [square, *heads], 'height': height,
            'here': _here({'box': box, 'face': face}, figure.width)}


def _shade(rgb, hair=False):
    """A colour in plain words with its number."""
    import colorsys
    r, g, b = (float(v) / 255 for v in rgb)
    turn, light, strong = colorsys.rgb_to_hls(r, g, b)[0] * 360, .2126 * r + .7152 * g + .0722 * b, max(r, g, b) - min(r, g, b)
    if hair and light < .27 and strong < .12:
        word = 'near-black'
    elif hair and light < .52 and strong < .12:
        word = 'dark ash-brown' if r >= b else 'dark slate'
    elif strong < .09:
        word = 'black' if light < .12 else 'dark grey' if light < .35 else 'grey' if light < .72 else 'white'
    else:
        name = next(w for end, w in ((14, 'red'), (44, 'orange' if light > .4 and strong > .5 else 'brown'), (70, 'yellow' if light > .5 else 'olive'), (165, 'green'), (195, 'teal'), (256, 'blue'), (292, 'purple'), (345, 'pink'), (361, 'red')) if turn < end)
        name = 'beige' if name == 'brown' and light > .68 else 'reddish brown' if name == 'red' and strong < .35 else name
        word = ('dark ' if light < .24 else 'light ' if light > .72 and name not in ('beige', 'yellow') else '') + name
    return f'{word} #' + '%02x%02x%02x' % tuple(int(v) for v in rgb)


def _known_by(one, letter, number):
    """What an image model is told about one person: measured on the approved picture, so that it is said right."""
    seen = one['colours'] = kit.head_colours(one['square'], one['here'])
    girl, parts = one['gender'] == 2, []
    if len(seen['hair']):
        dark = min(seen['hair'], key=lambda c: float(c @ kit.LUM))
        ends = kit.hair_ends(one['figure'], one['face'], seen['hair'])
        length = '' if ends is None else next(w for end, w in ((.12, ' short'), (.5, ' reaching the shoulders'), (1.25, ' reaching the chest'), (2.5, ' reaching the waist')) if ends < end)
        parts.append(f'hair {_shade(seen["lit"], True)}, shadow {_shade(dark, True)}{"," + length if length else ""}')
    if seen['eyes'] and max(seen['eyes'][0]) - min(seen['eyes'][0]) > 58:  # a dull colour may be the lid's: the sheet shows it better
        parts.append(f'eyes {_shade(seen["eyes"][0])}')
    parts.append('skin #' + '%02x%02x%02x' % tuple(int(v) for v in seen['skin']))
    own, side = 'her' if girl else 'his', {'left': 'right', 'right': 'left'}
    parts += [f'a {_shade(colour)} clip or ornament in the hair on {own} OWN {side[where]} side ({where} on the sheet)' for colour, where in seen['things'][:2]]
    if one['marks']:
        parts.append(one['marks'])
    wear = [_shade(c) for c in kit.dress_colours(one['figure'], one['face'], seen['skin'])]
    return f'Image {number} = person {letter}, a {"female" if girl else "male"} character: ' + '; '.join(parts) + f'. Clothes, shoes and everything worn exactly as on the sheet{" (" + ", ".join(wear) + ")" if wear else ""}.' + (f' Person {letter} {one["doing"].removeprefix(one["name"]).strip()}.' if one['doing'] else '')


def _heights(people):
    """How tall they are beside each other, as the game shows them."""
    first, out = people[0], []
    for letter, one in zip('BCD', people[1:]):
        if first['height'] and one['height']:
            off = (one['height'][0] - first['height'][0]) / ((one['height'][1] + first['height'][1]) / 2)
            out.append(f'person {letter} is ' + ('as tall as person A' if abs(off) < .12 else f'{"taller" if off > 0 else "shorter"} than person A by {abs(off):.1f} of a head'))
    return 'Standing side by side, ' + ', '.join(out) + '.' if out else ''


def _order_scene(h, author, pid, doc, a):
    stage, given = str(a.get('stage') or '中学'), a.get('people') or ([a['person']] if a.get('person') not in (None, '') else [])
    if stage not in STAGES:
        raise _error('stage 可写：小学、中学。')
    if not isinstance(given, list) or not 1 <= len(given) <= 4:
        raise _error('people 写画面中的主要人物，一至四位。没有人物的插画直接生成，用 import_assets 导入。')
    look = str(a.get('look') or '').strip()
    if not look:
        raise _error('look 用英文写明画面：谁在做什么、地点、时间与光线、镜头与气氛。')
    ident, folder = secrets.token_hex(4), _folder(h)
    people, words = [_approved(author, pid, doc, g, stage) for g in given], []
    if len({p['person'] for p in people}) < len(people):
        raise _error('people 中有重复的人物。')
    job = {'id': ident, 'kind': 'cg', 'people': [], 'label': str(a.get('name') or '')[:30]}
    pictures = []
    for number, (letter, one) in enumerate(zip('ABCD', people), 1):
        words.append(_known_by(one, letter, number))
        sheet, head = folder / f'{ident}-{number}.png', folder / f'{ident}-{number}-head.png'
        kit.reference(one['figure'], one['heads']).save(sheet)
        one['square'].save(head)
        pictures.append(str(sheet))
        job['people'].append({'person': one['person'], 'name': one['name'], 'outfit': one['outfit'], 'sheet': str(sheet), 'head': str(head), 'here': list(one['here'])})
    for letter, one in zip('ABCD', people):  # a name would end up as writing in the picture
        look, words = look.replace(one['name'], f'person {letter}'), [w.replace(one['name'], f'person {letter}') for w in words]
    if a.get('place') not in (None, ''):
        pictures.append(str(_place(author, pid, doc, a['place'])))
        words.append(f'Image {len(pictures)} = the place: keep its architecture, furniture and colours, seen from the camera of this scene and in its light. Nobody from it is drawn.')
    many = len(people)
    prompt = f"""Event illustration for a 2D school-life visual novel set in a southern Chinese city. One landscape picture, 16:9, 2560x1440, filled to the edges.
The moment: {look.rstrip(' .')}.
The attached sheets show who is in it. They are for identity only: their grey ground, layout and poses are not drawn.
{chr(10).join(words)}
{_heights(people)} {'Exactly one main person' if many == 1 else f'Exactly {many} main persons'}, each drawn once. For every person keep the shape of the face, the design of the eyes, the eyebrows, the parting and every lock of the fringe, the length and colour of the hair, clips and ornaments on the side they are worn on, moles, glasses, skin tone and clothes. Angle, expression and light follow the scene; the person stays recognisable at a glance. Nobody is redesigned, aged or slimmed.
Layout: the main face lies at 38-62 % of the width and 22-35 % from the top; whole heads, hair included, are inside the picture. The lowest quarter holds only clothes, hands, furniture or blurred foreground, for subtitles cover it. People in the background are turned away or have blank faces and are out of focus.
Rendering: the same clean anime design and thin warm-brown lines as on the sheets, but richer: cel shading softened with gradients, warm reflected light in the shadows, glossy strands of hair, a clear key light with gentle bloom, bright rim light on hair and shoulders, softly blurred background, a few floating particles that suit the scene.
Correct hands with five fingers. No text, no letters on signs, no frame, no watermark, no smartphone. Wholesome and age-appropriate."""
    job['prompt'] = prompt
    _keep(h, job)
    shown = kit.sheet([(Image.open(p['sheet']), f'图 {i}：{p["name"]}') for i, p in enumerate(job['people'], 1)], (520, 520), min(2, many))
    return _answer({'job': ident, 'references': pictures, 'people': {f'图 {i}': p['name'] for i, p in enumerate(job['people'], 1)}, 'size': '16:9 横图，尽可能大，2560×1440 最佳', 'prompt': prompt,
                    'how': f'把 references 按顺序全部作为参考图，prompt 原样使用，生成一张 16:9 横图。使用 generate_image 时写 size="CG"、references=references。生成后调用 finish_portrait(job="{ident}", results=[{{"file": 图片路径}}])，会把画面中每张脸与立绘并排检查并导入。'}, shown)


def _place(author, pid, doc, value):
    """The picture of a place: a file on this computer or a background by number or name."""
    path = Path(str(value)).expanduser()
    if path.is_absolute():
        if not path.is_file():
            raise _error(f'找不到场景图片：{path}')
        return path
    number = author._background(doc, value)
    try:
        return author.store.asset(pid, str((doc.get('backgrounds') or {})[str(number)]['url']))
    except Exception as error:
        wording.keep(error, '读取背景图片')
        raise _error(f'背景“{value}”的图片无法读取：{wording.why(error)}。可在 look 中用文字描述地点。') from None


def _here(job, width):
    """Hair top, chin and face centre inside the square that is edited."""
    box, face = job['box'], job['face']
    k = 1024 / (box[2] - box[0])
    return (face[0] - box[1]) * k, (face[1] - box[1]) * k, (face[2] * width - box[0]) * k


def _brow_words(brows, again=False):
    """What a drawing is told about the eyebrows: the way this very character has them."""
    way, look = brows['way'], f'colour {brows["colour"]}' if brows.get('colour') else 'their old colour'
    if brows.get('thick', 99) < 30:
        look += f', about {brows["thick"]} px thick in the middle and tapering to both ends'
    where = {'over': f'They are thin strokes drawn ON TOP of the fringe, in front of the hair, {look}, complete from end to end and clearly visible: draw the new ones the same way, never hidden behind the hair.',
             'free': f'They lie on bare skin, {look}, complete from end to end and clearly visible.',
             'behind': f'They lie BEHIND the fringe, {look}: strands of hair may cover parts of them, but a clear piece of each one can be seen below or between the strands.'}[way]
    return ('THE LAST DRAWING DID NOT HAVE EXACTLY TWO EYEBROWS. ' if again else '') + f'There is exactly one eyebrow above each eye; they move and tilt as the expression asks, and the old ones are gone. {where}'


def _near(im, colour):
    """Whether a figure has large areas close to a key colour."""
    import numpy as np
    a = np.asarray(im.resize((max(1, im.width // 8), max(1, im.height // 8)))).astype(int)
    solid = a[..., 3] > 200
    return bool((np.sqrt(((a[..., :3] - np.array(colour)) ** 2).sum(2))[solid] < 120).mean() > .01) if solid.any() else False


def _number(author, doc, person, value):
    if str(value).isdigit() and 0 <= int(value) <= 99:
        return int(value)
    hit = next((n for n, f in FACES.items() if f[0] == str(value)), None)
    return hit if hit is not None else author._expression(doc, person, value)


def _slots(author, pid, person):
    """The outfits a person has, wherever they are written down."""
    row = _row(author, pid, person)
    faces = {**author.store.catalog_rows('ModFaceCfg'), **author.store.editing_rows(author.store.project(pid), 'ModFaceCfg')}
    named = (author._side(pid, 'PersonOutfitCfg').get(str(person)) or {}).get('slots') or {}
    return {int(k) for k in named} | {int(k) // 100 % 10 for k in faces if str(k).isdigit() and int(k) // 1000 == person} | {i for key in ('url', 'url2') for i, u in enumerate(row.get(key) or []) if u and (not i or u != row[key][0])}


def _ordered(h, person):
    """The places of outfits that are being drawn at this moment."""
    out = set()
    for path in _folder(h).glob('????????.json'):
        try:
            job = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if job.get('kind') == 'outfit' and job.get('person') == person and not job.get('done'):
            out.add(job.get('slot'))
    return out


def _free(taken, uniform):
    """The first place that is free. The game puts the first one on by itself at school, so it is kept for uniforms."""
    slot = next((n for n in ([1] if uniform else []) + [*range(2, 10), 1] if n not in taken), None)
    if slot is None:
        raise _error('每位人物最多十套服装。')
    return slot


# ── after drawing ──
def finish(h, a):
    job, results, author, pid = _job(h, a.get('job')), a.get('results') or [], h.get_studio(), h.session.data['project']
    if not isinstance(results, list) or not results or not all(isinstance(r, dict) and r.get('file') for r in results):
        raise _error('results 写生成的图片，例如 [{"expression": 1, "file": "/…/1.png"}]。')
    try:
        return {'expression': _expressions, 'outfit': _outfit, 'portrait': _portrait, 'cg': _scene}[job['kind']](h, author, pid, job, results, a)
    finally:
        _keep(h, job)


def _png(im):
    data = io.BytesIO()
    kit.bleed(im).save(data, 'PNG', compress_level=7)  # 9 takes six times as long for three hundredths less
    return data.getvalue()


def _store(author, pid, person, grade, pictures, *, name='', gender=None, like=None, note='', spot=None, face=None, outfits=None):
    """Still pictures into the mod, all in one step: {(outfit, expression): (picture, name)}. Returns the person's number.

    The everyday look only changes when it is among them. like: the original person a new one is made after. face: where
    the face is, for the head and half pictures the game looks for beside a default portrait."""
    import server as api
    from concurrent.futures import ThreadPoolExecutor
    store, stamp = author.store, __import__('time').strftime('studio_%Y%m%d_%H%M%S_')
    first = pictures.get((0, 0))
    more = {'_head': kit.head_picture(first[0], face), '_half': kit.half_picture(first[0], face)} if first and face else {}
    with ThreadPoolExecutor(4) as pool:
        ready = dict(zip(pictures, pool.map(_png, [p for p, _ in pictures.values()])))
        beside = dict(zip(more, pool.map(_png, more.values())))
    with store.lock:
        project = store.project(pid, writable=True)
        revision = store.revision(project)
        read = lambda table: api.read_json(api.safe_path(project.path, f'Cfgs/zh-cn/{table}.json'), {})
        persons, faces, inherited, changes = read('PersonCfg'), read('ModFaceCfg'), store.catalog_rows('PersonCfg'), {}
        if person is None:
            person = store.record_ids.allocate('PersonCfg', {**inherited, **{str(int(k) // 1000): {} for k in {**store.catalog_rows('ModFaceCfg'), **faces} if str(k).isdecimal()}, **persons})
            row = {'id': person, 'name': name or '新人物', 'gender': gender or 2, 'init': [0], 'birthday': [], 'nicknames': [], 'url': [], 'url2': [], 'urlParm': [0, 0, 1], 'urlParm2': [0, 0, 1], 'l2d': [], 'l2d2': [], 'l2dParm': [], 'l2dParm2': [], 'bubbleParm': [900], 'bubbleParm2': [900],
                   **{k: copy.deepcopy(like[k]) for k in ('name', 'gender', 'birthday', 'nicknames', 'introduction') if (like or {}).get(k)}, **({'note': note} if note else {})}
        else:
            row = copy.deepcopy(persons.get(str(person)) or inherited.get(str(person)) or {'id': person})
        before, tail = copy.deepcopy(row), '2' if grade else ''
        urls = list(row.get('url' + tail) or [])
        for (outfit, number), (_, called) in sorted(pictures.items(), key=lambda p: p[0]):
            stem = 'Textures/Role/' + stamp + secrets.token_hex(5)
            changes[stem + '.png'] = ready[outfit, number]
            url = 'Mods\\' + project.package + '\\' + (stem + '.png').replace('/', '\\')
            key = str(person * 1000 + outfit * 100 + number)
            entry = copy.deepcopy(faces.get(key) or store.catalog_rows('ModFaceCfg').get(key) or {'id': int(key), 'name': '', 'icon': '', 'icon_xx': '', 'photobooth': None})
            entry['icon' if grade else 'icon_xx'] = url
            entry['name'] = called or entry.get('name') or ('默认' if not number else (FACES.get(number) or (f'表情 {number}',))[0])
            faces[key] = entry
            if number == 0:
                urls += [(urls or [url])[0]] * (outfit + 1 - len(urls))
                urls[outfit] = url
                if outfit == 0:
                    changes |= {stem + part + '.png': data for part, data in beside.items()}
        row['url' + tail] = urls
        if first:  # stills are only shown to people without a moving model
            row['l2d' + tail] = []
        if spot:
            row['urlParm' + tail], row['bubbleParm' + tail] = spot['urlParm'], spot['bubbleParm']
        if row != before or str(person) not in {**inherited, **persons}:
            persons[str(person)] = row
            changes['Cfgs/zh-cn/PersonCfg.json'] = api.json_bytes(persons)
        changes['Cfgs/zh-cn/ModFaceCfg.json'] = api.json_bytes(faces)
        if outfits:
            from bench_api import SIDE
            from character_workbench import migrate_outfits
            rows = migrate_outfits(api.read_json(api.safe_path(project.path, SIDE['PersonOutfitCfg']), {}))
            for slot, called in outfits.items():
                wear = rows.setdefault(str(person), {})
                wear[str(slot)] = {**(wear.get(str(slot)) or {}), 'name': called}
            changes[SIDE['PersonOutfitCfg']] = api.json_bytes(rows)
        store.commit(project, changes, revision)
    return person


def _agreed(h, name, problems, picture):
    """Faces are the author's business: what the check found wrong is only taken when they have seen it and say so."""
    path = _folder(h) / f'check-{secrets.token_hex(4)}.png'
    kit.on(picture).save(path)
    h.assistant._put(h.session, {'k': 'image', 'path': str(path), 'prompt': name})
    return h.assistant.ask(h.session, {'title': f'“{name}”未通过检查', 'reason': '、'.join(problems) + '。', 'options': [{'id': 'use', 'label': '仍然采用'}, {'id': '', 'label': '重新生成'}]}) == 'use'


def _same_picture(a, b):
    """Whether two whole portraits show one figure in one set of clothes."""
    import numpy as np
    x, y = (np.asarray(kit.on(p).resize((64, 144), Image.Resampling.BOX)).astype(int) for p in (a, b))
    return float(np.abs(x - y).max(2).mean()) < 4


def _expressions(h, author, pid, job, results, a):
    base, box, person, outfit, grade = _open(job['base']), tuple(job['box']), _made(author, pid, job), job['outfit'], job['grade']
    square, here, tries = kit.cut_square(base, box), _here(job, base.width), job.setdefault('tries', {})
    doc = author._load(pid)[1]
    have = _portraits(author, pid, person, grade) if person else {}
    if job.get('from'):  # the new person wears by default what this was drawn from, unless another order has given them other clothes meanwhile
        alike = [s for s, faces in sorted(have.items()) if 0 in faces and _same_picture(base, _open(faces[0]))]
        outfit = alike[0] if alike else _free(_slots(author, pid, person) | _ordered(h, person), False) if 0 in have.get(0, {}) else 0
    # The outfits of one stage share the face, so a finished expression goes onto all of them, face alone.
    others, apart = {}, []
    for slot, faces in have.items():
        if slot != outfit and 0 in faces:
            try:
                other = _open(faces[0])
                there = kit.head_in(other, base, tuple(job['face']), box)
                if there and _same_face(square, kit.cut_square(other, there), here):
                    others[slot] = other, there
                    continue
            except Exception:
                pass
            apart.append(slot)
    tall = here[1] - here[0]
    shown = lambda im: kit.on(im).crop(tuple(round(v) for v in (here[2] - .52 * tall, here[0] + .06 * tall, here[2] + .52 * tall, here[0] + 1.1 * tall)))
    cells, report, pictures = [(shown(square), '原立绘')], [], {}
    for r in results:
        name = str(r.get('name') or r.get('expression') or '')
        try:
            if r.get('expression') in (None, '', 0, '0', '默认'):
                raise _error('expression 未写明。请写表情的编号或名称；更换默认立绘请用 kind="portrait"。')
            number = _number(author, doc, person or job.get('from'), r['expression'])
            name = str(r.get('name') or (FACES.get(number) or (f'表情 {number}',))[0])
            done, seen = kit.new_face(square, _open(Path(str(r['file'])).expanduser()), here, box[2] - box[0])
            ok = seen['ok'] or bool(a.get('accept')) and (not FACIAL.search('、'.join(seen['problems'])) or _agreed(h, name, seen['problems'], done))
            line = {'expression': name, 'ok': seen['ok'], **({'problems': seen['problems']} if seen['problems'] else {}), **({'accepted': True} if ok and not seen['ok'] else {})}
            if not ok:
                tries[str(number)] = tries.get(str(number), 0) + 1
                if '眉毛' in '、'.join(seen['problems']):
                    line['redo'] = _brow_words(job['brows'], again=True)
                if tries[str(number)] >= 3:
                    line['stop'] = '该表情已三次未通过。请把附图给作者看，由作者决定更换生图工具、调整要求或放弃。'
            else:
                pictures[outfit, number] = kit.put_square(base, done, box), str(r.get('name') or '')
                for slot, (other, there) in others.items():
                    pictures[slot, number] = _over(other, square, done, there), str(r.get('name') or '')
            cells.append((shown(done), name + ('' if seen['ok'] else '（未通过）')))
        except Exception as error:
            wording.keep(error, '制作表情')
            line = {'expression': name or '未写明', 'ok': False, 'problems': [wording.told(error, '图片未能处理。详细原因已写入错误日志。')]}
        report.append(line)
    saved = len(pictures)
    if pictures:
        if 0 not in have.get(outfit, {}):
            pictures[outfit, 0] = base, ''  # the everyday look stays what it was, now as a picture of this mod
        if job.get('from'):
            pictures |= {(outfit, int(k)): (_cut_still(v, job['cut']), '') for k, v in job['stills'].items() if (outfit, int(k)) not in pictures and int(k) not in have.get(outfit, {})}  # what an earlier answer has drawn stays
        job['person'] = _store(author, pid, person, grade, pictures, like=_row(author, pid, job['from']) if job.get('from') else None, note=STILL.format(job['from']) if job.get('from') else '', spot=job.get('spot'), face=tuple(job['face']) if (0, 0) in pictures else None)
    failed = [r for r in report if not r['ok'] and not r.get('accepted')]
    return _answer({'results': report, 'imported': saved, **({'person': job['person'], 'use': f'原人物不变。剧情中请使用新建的同名人物，编号 {job["person"]}' + (f'，新表情属于第 {outfit} 套服装。' if outfit else '。')} if job.get('from') and saved else {}), **({'apart': f'第 {"、".join(map(str, sorted(apart)))} 套服装的脸与底图不同，未套用。需要时请以该服装为底图另行制作（outfit 写编号）。'} if apart and saved else {}),
                    **({'next': '未通过的表情没有导入，也不会用其他方式补画。请仍以 picture 为底图重新改图，prompt 原样使用；带 redo 的把 redo 加在最前面。然后再次调用 finish_portrait。'} if failed else {}), 'check': '请查看附图：每只眼睛上方应有且仅有一道完整的眉毛，眉毛、刘海与周围的线条粗细和清晰度一致，脸型与原立绘相同。'}, kit.sheet(cells, (490, 490), 3))


FACIAL = re.compile('眉毛|瞳色|脸型|肤色')


def _same_face(a, b, here):
    """Whether two outfits show the same calm face in the same place. Bows and collars around it do not matter."""
    import numpy as np
    hair, chin, middle = here
    k, tall = 1024 / a.width, chin - hair
    part = tuple(round(v) for v in (middle - .34 * tall, hair + .42 * tall, middle + .34 * tall, chin - .02 * tall))
    x, y = (np.asarray(kit.on(p.crop(part)).resize((96, 96), Image.Resampling.BOX)).astype(int) for p in (a, b))
    return float(np.abs(x - y).max(2).mean()) < 9


# problem: what to tell the model when it draws the clothes once more
FITTING = {'大小或角度': 'The head must not move: same size, angle and place on the canvas as in the input.',
           '头饰': 'Nothing new on the head and no other hairstyle: no hat, no hood over the hair, no ribbon, no headband.',
           '肤色': 'Skin of the neck and the hands keeps exactly the colours of the input.',
           '截断': 'The hair keeps its full length and falls in front of and behind the shoulders exactly as in the input; the clothes lie under it.',
           '错位': 'Hair, neck and raised hands keep exactly the place, shape and outline they have in the input; only what is cloth changes.',
           '残缺': 'Draw the whole figure down to the shoes; no part of the clothes has the colour of the background.',
           '尺寸过小': 'Draw at the largest size there is, the figure as tall as the canvas.'}


def _outfit(h, author, pid, job, results, a):
    base, face, person, grade = _open(job['base']), tuple(job['face']), _made(author, pid, job), job['grade']
    sent = _open(Path(str(results[0]['file'])).expanduser())
    drawn, how = cut_out(h, {}, sent)
    key = None if kit.transparent(sent) else kit.flat_key(sent) if kit.flat_key(sent) is not None else kit.flat_key(kit.unframed(sent))
    try:
        done, seen = kit.new_clothes(base, drawn, face, _face(drawn, a['face']) if a.get('face') else None, key)
    except ValueError as error:
        wording.keep(error, '制作服装')
        raise _error(wording.told(error, '图片未能处理。详细原因已写入错误日志。')) from None
    box, (px, py) = kit.head_box(base.size, face), seen['grown']
    there, tall = tuple(v + p for v, p in zip(box, (px, py, px, py))), face[1] - face[0]
    close = lambda im, x, y, ground: kit.on(im, ground).crop(tuple(round(v) for v in (x + face[2] * base.width - .75 * tall, y + face[1] - .7 * tall, x + face[2] * base.width + .75 * tall, y + face[1] + .8 * tall)))
    shown = [(kit.on(base), '原立绘'), (kit.on(drawn), '改图'), (kit.on(done), '结果')]
    if job.get('uniform') and Path(job['uniform']).is_file():
        shown.append((_open(Path(job['uniform'])), '原版校服，款式与颜色须一致'))
    view = kit.sheet(shown, (360, 760), len(shown))
    joint = kit.sheet([(close(base, 0, 0, (236, 232, 224)), '原立绘'), (close(done, px, py, (236, 232, 224)), '结果'), (close(done, px, py, (52, 58, 66)), '结果，深色底')], (480, 480), 3)
    arms = lambda im, y: kit.on(im, (236, 232, 224)).crop((0, max(0, round(y + face[0])), im.width, min(im.height, round(y + face[1] + 3.1 * tall))))
    hands = kit.sheet([(arms(base, 0), '原立绘'), (arms(done, py), '结果')], (700, 1100), 2)
    if not seen['ok'] and not a.get('accept'):
        return _answer({'ok': False, 'problems': seen['problems'], 'redo': ' '.join(text for word, text in FITTING.items() if word in '、'.join(seen['problems'])),
                        'next': '结果没有导入。请仍以 picture 为底图重新改图，把 redo 加在 prompt 最前面；确认附图无误时可加 accept=true 直接采用。'}, view, joint, hands)
    have, names, slot = _portraits(author, pid, person, grade) if person else {}, _names(author, pid, person) if person else {}, job['slot']
    if person and not job.get('named') and not job.get('done') and slot in _slots(author, pid, person):
        slot = job['slot'] = _free(_slots(author, pid, person) | _ordered(h, person), False)  # taken meanwhile
    # Expressions come along: from the outfit this one was drawn after, or from the default one.
    if job.get('from'):
        known, load, source = {int(k): v for k, v in job['stills'].items()}, lambda path: _cut_still(path, job['cut']), None
    else:
        source = job['outfit'] if len(have.get(job['outfit']) or {}) > 1 else 0
        known, load = have.get(source) or {}, _open
    pictures, left, plain = {(slot, 0): (done, '')}, [], kit.cut_square(base, box)
    for number, path in sorted(known.items()):
        if not number:
            continue
        called = names.get((source, number), '')
        try:
            other = load(path)
            where = kit.head_in(other, base, face, box)
            changed = where and kit.cut_square(other, where)
            if not changed or not _alike(plain, changed):
                raise ValueError
            pictures[slot, number] = _over(done, plain, changed, there), called
        except Exception:
            left.append(called or (FACES.get(number) or (f'表情 {number}',))[0])
    label = job.get('label') or str(a.get('name') or '')[:20] or (f'服装 {slot}' if slot else '')
    if person and 0 not in have.get(0, {}) and slot:
        pictures[0, 0] = base, ''
    first = face if slot else (face[0] + py, face[1] + py, (face[2] * base.width + px) / done.width)
    job['person'] = _store(author, pid, person, grade, pictures, like=_row(author, pid, job['from']) if job.get('from') else None, note=STILL.format(job['from']) if job.get('from') else '', spot=job.get('spot'), face=first if (0, 0) in pictures else None, outfits={slot: label} if label else None)
    job['done'] = True
    who = job.get('name') or job['person']
    use = f'原人物不变。剧情中请使用新建的同名人物，编号 {job["person"]}，' + (f'用 outfit={{"{job["person"]}": {slot}}} 换上。' if slot else '默认穿着这套服装。') if job.get('from') else f'剧情中用 outfit={{"{who}": {slot}}} 换上。' + ('在学校教学楼与操场会自动换上。' if slot == 1 else '')
    return _answer({'ok': True, 'person': who, 'id': job['person'], 'outfit': slot, 'name': label, 'expressions': len(pictures) - 1 - ((0, 0) in pictures and slot != 0), **({'left': f'以下表情与默认立绘无法对齐，未套用：{"、".join(left)}。'} if left else {}), 'how': how, 'use': use,
                    'check': '附图依次为全身、领口与双手，请逐张查看：头部与原立绘相同；脖颈、头发、手与新服装衔接自然，没有接缝、重影或缺块；没有残留的旧衣物；边缘干净，双手完整，每只手五根手指。不符合时写明问题，仍以 picture 为底图重新改图，用同一个 job 再次调用 finish_portrait，会替换这套服装。'}, view, joint, hands)


def _alike(a, b):
    """Whether two heads lie over each other: outside the face hardly anything may differ."""
    import numpy as np
    x, y = (np.asarray(kit.on(p).resize((128, 128), Image.Resampling.BOX)).astype(int) for p in (a, b))
    return float(np.median(np.abs(x - y).max(2)[:92])) < 12


def _over(body, plain, changed, box):
    """An expression onto another body with the same face: what differs from the calm one, each part of it as one piece, so
    that no speckles of the old skin stay in between."""
    from PIL import ImageFilter
    import numpy as np
    off = np.abs(np.asarray(kit.on(plain)).astype(int) - np.asarray(kit.on(changed))).max(2)
    side, mask = plain.width, off > max(3, 2 * np.median(off))  # pictures made one by one are never quite the same
    mask = kit._shrink(kit._grow(mask, .02 * side), .015 * side)
    mask = np.any([m for m, n in kit._parts(mask, 60) if n > .002 * side * side] or [np.zeros_like(mask)], 0)
    head = kit.cut_square(body, box)
    head.paste(changed, (0, 0), Image.fromarray(mask.astype('uint8') * 255).filter(ImageFilter.GaussianBlur(.002 * side)))
    return kit.put_square(body, head, box)


def _portrait(h, author, pid, job, results, a):
    drawn, how = cut_out(h, {}, _open(Path(str(results[0]['file'])).expanduser()))
    figure = kit.trim(drawn)
    tall = 2600 if a.get('important') else 2048
    if figure.height > tall:
        figure = figure.resize((round(figure.width * tall / figure.height), tall), Image.Resampling.LANCZOS)
    face = _face(figure, a.get('face'))
    if not face:
        kept = _folder(h) / f"{job['id']}-figure.png"
        figure.save(kept)
        return _answer({'need': 'face', 'note': '未能确定头顶与下巴的位置。请从附图的刻度中读出数值，写进 face 后再次调用；results 的 file 改为 ' + str(kept)}, _ruler(figure))
    spot, heads = kit.place(figure.size, face, job['group']), figure.height / max(1, face[1] - face[0])
    want, wrong = kit.HEADS[job['group']], []
    if not want * .8 < heads < want * 1.25:
        wrong.append(f'头身比为 {heads:.1f}，{job["group"]}一般为 {want}')
    if figure.width > figure.height * .55:
        wrong.append('姿势过宽，手臂或物品可能超出舞台')
    if not spot['ok']:
        wrong.append('画面不足全身，截断处会露在舞台上')
    view = kit.sheet([(_on_stage(figure, spot), '舞台效果'), (kit.on(figure), '立绘')], (560, 640), 2)
    if wrong and not a.get('accept'):
        return _answer({'ok': False, 'problems': wrong, 'next': '立绘没有导入。请调整后重新生成；确认附图无误时可加 accept=true 直接采用。'}, view)
    stages = {'小学': [0], '中学': [1], '全部': [0, 1]}.get(str(a.get('stage') or ''), [job['grade']])
    name = str(a.get('name') or job.get('name') or '')[:20]
    for grade in stages:
        job['person'] = _store(author, pid, job['person'], grade, {(0, 0): (figure, '')}, name=name, gender=2 if '女' in job['group'] else 1, spot=spot, face=face)
        _keep(h, job)  # drawn once more, it is still the same person
    return _answer({'ok': True, 'person': job['person'], 'name': name, 'stages': [k for k, v in STAGES.items() if v in stages], 'how': how, 'place': spot, 'next': '立绘、头像与半身照已导入。需要表情时调用 prepare_portrait(kind="expression")。'}, view)


def _scene(h, author, pid, job, results, a):
    """A finished scene: every face beside the approved one, what is measurably wrong named, and into the mod."""
    import base64
    from PIL import ImageDraw
    path = Path(str(results[0]['file'])).expanduser()
    drawn, wrong = _open(path), []
    if drawn.width < 1000 or not 1.55 < drawn.width / drawn.height < 2.0:
        wrong.append(f'画幅为 {drawn.width}×{drawn.height}，应为 16:9 横图，宽度不低于 1000')
    if kit.transparent(drawn):
        wrong.append('画面有透明区域')
    flat = kit.on(drawn)
    known = [kit.head_colours(_open(p['head']), tuple(p['here'])) for p in job['people']]
    told = a.get('heads') if isinstance(a.get('heads'), dict) else {}
    spots = {i: _spot(told[p['name']], drawn.size) for i, p in enumerate(job['people']) if p['name'] in told}
    if len(spots) < len(known):
        spots = {**kit.find_heads(flat, known), **spots}
    lost = [p['name'] for i, p in enumerate(job['people']) if i not in spots]
    if lost:
        return _answer({'need': 'heads', 'note': f'未能在画面中找到：{"、".join(lost)}。人物确实在画面中时，从附图的刻度读出头部（头发顶到下巴）的左、上、右、下，写成 heads={{"{lost[0]}": [左, 上, 右, 下]}} 后再次调用，数值为 0 至 100 的百分比；画面中没有该人物时重新生成。'}, _grid(flat))
    cells, frame, say = [], ImageDraw.Draw(flat), {'hair': '发色', 'eyes': '瞳色'}
    view = flat.copy()
    for i, p in enumerate(job['people']):
        box, name = spots[i], p['name']
        side = box[2] - box[0]
        wrong += [f'{name}的{say[k]}与立绘不一致' for k in kit.check_head(view, box, known[i])]
        if box[1] < -.12 * side or box[0] < -.3 * side or box[2] > view.width + .3 * side:
            wrong.append(f'{name}的头部被画面边缘截断')
        if box[1] + .45 * side > .78 * view.height:
            wrong.append(f'{name}的脸在字幕区域内')
        crop = Image.new('RGB', (side, side), (128, 128, 128))
        crop.paste(view, (-box[0], -box[1]))
        cells += [(kit.on(_open(p['head'])), f'{name}：立绘'), (crop.resize((1024, 1024), Image.Resampling.LANCZOS), f'{name}：画面中')]
        frame.rectangle(box, outline=(255, 80, 80), width=max(3, view.width // 400))
        frame.text((max(4, box[0]) + 8, max(4, box[1]) + 6), name, font=kit._font(view.width // 45), fill=(255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0))
    pairs, check = kit.sheet(cells, (560, 560), 2), '逐个对照附图：脸型、眼睛与瞳色、眉毛、刘海与分缝、发长、发夹等饰物的左右位置、痣与眼镜、服装；再看手指、人数与文字。有不一致时，把差异写成一句英文加在 prompt 末尾，仍附原来的 references 重新生成，再次调用 finish_portrait，会替换同一张 CG。'
    if wrong and not a.get('accept'):
        return _answer({'ok': False, 'problems': wrong, 'check': check, 'next': '插画没有导入。请把问题写进 prompt 末尾重新生成；对照附图确认无误时可加 accept=true 直接采用。人物的位置找错时写 heads。'}, pairs, flat)
    data = io.BytesIO()
    kit.on(drawn).save(data, 'PNG')
    raw = base64.b64encode(kit.fitted(data.getvalue(), (2560, 1440))).decode()
    name, project = str(a.get('name') or job.get('label') or '、'.join(p['name'] for p in job['people']))[:30], author.store.project(pid)
    old = author.store.editing_rows(project, 'CGCfg').get(str(job.get('cg'))) if job.get('cg') else None
    given = {'projectId': pid, 'revision': author.store.revision(project), 'data': raw}
    if old:  # drawn once more, it is still the same picture for the story
        url = author._call(author.store.import_field_image, given)['url']
        author._save_tables(pid, {'CGCfg': {'set': {str(job['cg']): {**old, 'urls': [url, *(old.get('urls') or [])[1:]], 'name': str(a.get('name') or old.get('name') or name)}}, 'remove': []}}, {})
    else:
        job['cg'] = int(author._call(author.store.import_image, {**given, 'kind': 'cg', 'name': name, '_assetAssociation': {'personNames': [p['name'] for p in job['people']]}})['id'])
    return _answer({'ok': True, 'cg': job['cg'], 'name': name, 'size': [2560, 1440], **({'accepted': wrong} if wrong else {}), 'check': check, 'use': f'在台词上写 cg={job["cg"]} 从该句开始显示，cg="end" 关闭。'}, pairs, flat)


def _spot(value, size):
    """A head given in hundredths of the picture as a square in pixels."""
    if not (isinstance(value, list) and len(value) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and -20 <= v <= 120 for v in value) and value[0] < value[2] and value[1] < value[3]):
        raise _error('heads 写头部的左、上、右、下，均为 0 至 100 的百分比，例如 {"苏晚": [40, 10, 60, 45]}。')
    left, top, right, bottom = (v * size[i % 2] / 100 for i, v in enumerate(value))
    side, middle = 1.3 * (bottom - top), (left + right) / 2
    return round(middle - side / 2), round(top - .12 * side), round(middle + side / 2), round(top + .88 * side)


def _grid(im):
    """A picture with lines every tenth of it, for reading off where something is."""
    from PIL import ImageDraw
    out = im.convert('RGB').resize((1500, round(1500 * im.height / im.width)), Image.Resampling.LANCZOS)
    draw, font = ImageDraw.Draw(out), kit._font(22)
    for i in range(1, 10):
        x, y = out.width * i // 10, out.height * i // 10
        draw.line((x, 0, x, out.height), fill=(255, 80, 80)), draw.line((0, y, out.width, y), fill=(255, 80, 80))
        for at in ((x + 3, 2), (2, y + 2)):
            draw.text(at, str(i * 10), font=font, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
    return out


def _on_stage(im, spot):
    """The portrait where the game will show it, with the dialogue box drawn in."""
    from PIL import ImageDraw
    k, stage = .25, Image.new('RGBA', (640, 360), (150, 172, 188, 255))
    x, y, s = spot['urlParm']
    small = im.resize((max(1, round(im.width * s * k)), max(1, round(im.height * s * k))), Image.Resampling.LANCZOS)
    stage.paste(small, (round(320 + x * k - small.width / 2), round(360 - (50 + y) * k - small.height / 2)), small)
    ImageDraw.Draw(stage).rounded_rectangle((145, 272, 495, 347), 8, fill=(255, 251, 243, 255))
    return stage.crop((120, 0, 520, 360))


def tools():
    from assistant_tools import _tool
    return [
        _tool('cut_out', '抠图', '去除图片背景：自带透明与纯色背景直接处理，复杂背景使用作者本机的 ComfyUI 抠图工作流。返回透明背景的 PNG 路径与检查图。', {'file': {'type': 'string', 'description': '本机完整路径'}, 'trim': {'type': 'boolean', 'description': '裁去四周空白，默认裁'}, 'way': {'type': 'string', 'enum': ['auto', 'comfyui']}}, ['file']),
        _tool('prepare_portrait', '准备立绘与插画', '制作立绘、表情差分、服装差分或有人物的 CG 之前调用，返回参考图、重画范围的蒙版、画布要求与提示词。kind：portrait 新立绘；expression 表情（expressions 写名称或编号，不写则准备常用七种）；outfit 服装（look 用英文写服装）；cg 插画（people 写画面中的人物，look 用英文写画面）。画面中有人物时一律先用 cg：工具取每位人物在游戏中的正面立绘（原版人物的动态立绘也会绘成图片）制成人物设定图，量出发色、瞳色、发长与服装颜色写进提示词；生成时附上全部 references，同一人物在插画与立绘中的长相、发型、发色、瞳色才会一致。提示词原样使用；画好后必须用 finish_portrait 完成，不直接用 import_assets 导入。',
              {'kind': {'type': 'string', 'enum': ['portrait', 'expression', 'outfit', 'cg']}, 'person': {'type': ['string', 'integer'], 'description': '人物名或编号；新人物不写'}, 'stage': {'type': 'string', 'enum': ['小学', '中学']}, 'group': {'type': 'string', 'description': '体型：' + '、'.join(kit.STAGE)}, 'gender': {'type': 'string', 'enum': ['男', '女']}, 'expressions': {'type': 'array', 'items': {'type': ['string', 'integer']}}, 'outfit': {'type': ['string', 'integer'], 'description': '以哪套服装为底图'}, 'slot': {'type': 'integer', 'description': '新服装放在第几套，1 为校服，在学校会自动换上；不写则自动选择空位'}, 'name': {'type': 'string', 'description': '新服装或插画的名称'}, 'look': {'type': 'string', 'description': '英文。服装的样子，校服写 school uniform，自动附上原版校服；插画写谁在做什么、地点、时间与光线、镜头与气氛'},
               'people': {'type': 'array', 'description': '插画中的主要人物，最多四位，主要的写在最前。写人物名或编号（原版人物已有新服装时，写名称取新服装，写编号取原版服装），或 {"person": "苏晚", "outfit": "校服", "expression": "高兴", "doing": "holding an umbrella", "marks": "a small mole under the left eye"}；主角写“主角”并注明 gender', 'items': {'type': ['string', 'integer', 'object']}}, 'place': {'type': ['string', 'integer'], 'description': '插画的地点参考：背景的编号或名称，或本机图片'},
               'file': {'type': 'string', 'description': '以某张本机图片为底图'}, 'face': {'type': 'array', 'items': {'type': 'number'}, 'description': '仅在要求时填写：头顶 y、下巴 y、脸中心比例'}}, ['kind']),
        _tool('finish_portrait', '完成立绘与插画', '把画好的图片做成游戏可用的立绘或插画并导入。立绘：对齐原立绘，换上重画范围内的脸，检查缺眉、重眉、脸型与瞳色，未通过的退回重画，通过的套到全部服装；新立绘会定好舞台位置并生成头像与半身照。服装：头部换回原立绘，头发、脖颈与手对齐后接合，已有表情套到新服装。插画：找出每张脸与人物设定图并排，检查发色与瞳色，导入为 CG。返回检查图，请逐张查看。', {'job': {'type': 'string'}, 'results': {'type': 'array', 'items': {'type': 'object', 'properties': {'expression': {'type': ['integer', 'string']}, 'name': {'type': 'string'}, 'file': {'type': 'string'}}, 'required': ['file']}}, 'accept': {'type': 'boolean', 'description': '看过检查图并确认无误后，采用未通过自动检查的图片；立绘的眉毛、脸型、瞳色与肤色问题由作者决定'}, 'name': {'type': 'string'}, 'stage': {'type': 'string', 'enum': ['小学', '中学', '全部']}, 'important': {'type': 'boolean', 'description': '主要人物，保留更高清晰度'}, 'face': {'type': 'array', 'items': {'type': 'number'}}, 'heads': {'type': 'object', 'description': '仅在要求时填写：插画中各人物头部的左、上、右、下，百分比'}}, ['job', 'results'], False),
    ]


CALLS = {'cut_out': {'run': tool_cut_out, 'free': True}, 'prepare_portrait': {'run': prepare, 'free': True}, 'finish_portrait': {'run': finish, 'free': True}}
