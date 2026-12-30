"""People, their telephones and their posts for AI tools.

A person is described the way an author would do it and becomes several records. A conversation or the comments under a post
can be written anew or only added to; either way every message that is still there keeps its number, its button and its
effect, and what is no longer there is named in the answer.
"""
import json
import re

import server
from plain import clone, same as alike
from studio_agent import NOTHING, PROTAGONIST, SEVERAL, AgentError, is_number, near, number
from studio_logic import logic
from studio_records import Sheet, _figure, _short, listed, num

SOCIAL = {'不可社交': 0, '可社交': 2, '仅男主角': 3, '仅女主角': 4}
TRAITS = ('外向', '开放', '感性', '随性')  # each against its opposite
OPPOSITE = {'内向': '外向', '务实': '开放', '理性': '感性', '上进': '随性'}
TASTE = {'最爱': 2, '喜欢': 1, '普通': 0, '不喜欢': -1}
SAID = {'最喜欢': '最爱', '非常喜欢': '最爱', '很喜欢': '最爱', '喜爱': '喜欢', '一般': '普通', '无感': '普通', '无': '普通', '讨厌': '不喜欢', '厌恶': '不喜欢', '反感': '不喜欢'}
TAGS = {'文具': '学习用品', '学习': '学习用品', '零嘴': '零食', '小吃': '零食', '食物': '零食', '吃的': '零食', '体育': '运动', '球类': '运动', '首饰': '装饰品', '饰品': '装饰品', '手工艺品': '手工', '手作': '手工', '知识书': '知识书籍', '故事书': '故事书籍', '小说': '故事书籍', '乐器': '艺术/乐器', '艺术': '艺术/乐器', '艺术品': '艺术/乐器', '音乐': '艺术/乐器', '绘画': '艺术/乐器'}
GAMES = (3, 5, 9, 10, 20, 24, 26, 28, 41, 46, 48)  # the ones that stand in the menu of a person
WORN = ((r'平时|平常|日常|默认|便服', 0), (r'学校|上学|在校|校服', 1))  # the game itself puts on outfit 1 at school and outfit 0 everywhere else


# ── a person ──
def person(author, mod, who=None, **given):
    """A character with everything the person page holds, in one call. What is not mentioned stays."""
    project, doc = author._writable(mod)
    pid, rows, sheet = project['id'], author._rows(project['id'], 'PersonCfg'), Sheet(author, project, doc)
    if who in (None, '') and given.get('name'):  # a second person of the same name is hardly ever meant
        twins = [k for k, r in rows.items() if r.get('name') == str(given['name']).strip()]
        if any(not author._own(doc, 'persons', k) for k in twins):
            raise AgentError(f'原版已有名为“{given["name"]}”的人物。修改该人物时写 person={twins[0]}，新人物请换一个姓名。')
        who = twins[0] if len(twins) == 1 else who
    ident = author._speaker(doc, who) if who not in (None, '') else int(author.store.record_ids.allocate('PersonCfg', rows))
    if ident < 0:
        raise AgentError('旁白不是人物，没有可设置的资料。')
    was = rows.get(str(ident))
    if was is None and not str(given.get('name') or '').strip():
        raise AgentError('新人物需要写明 name（姓名）。修改已有人物时写 person。')
    name = str(given.get('name') or '').strip()
    if was and was.get('name') and name and name != was['name'] and len({'gender', 'birthday', 'introduction', 'personality', 'start', 'space', 'outfits', 'portraits'} & set(given)) > 2:
        raise _other(f'人物 {ident}', f'“{was["name"]}”', f'“{name}”的整套资料', 'person', '改名时先只写 person 与 name，再改其余资料。')
    row = clone(was or {**author.PERSON, 'id': ident})
    if 'birthday' in given:
        given['birthday'] = _birthday(given['birthday'], row.get('birthday'))
    row.update({key: given[key] for key in ('name', 'introduction', 'telephone', 'birthday') if key in given})
    if 'gender' in given:
        row['gender'] = {'男': 1, '男生': 1, 'male': 1, '1': 1, '女': 2, '女生': 2, 'female': 2, '2': 2}.get(str(given['gender']).strip().lower())
        if row['gender'] is None:
            raise AgentError(f'gender 可写“男”或“女”：{given["gender"]!r}。')
    nick = [*(row.get('nicknames') or []), '', '']
    row['nicknames'] = [given.get('nickname', nick[0]), given.get('love_nickname', nick[1])]
    if 'social' in given:
        code = SOCIAL.get(given['social'], given['social'])
        if code not in (0, 2, 3, 4):
            raise AgentError(f'social 可写：{SEVERAL(SOCIAL)}。')
        row['init'] = [code, *(row.get('init') or [0])[1:]]
    tables, growth, notes = {'PersonCfg': {'set': {str(ident): row}, 'remove': []}}, author._rows(pid, 'PersonGrowCfg'), []
    if {'grow_like', 'start', 'grow', 'personality', 'gifts', 'speciality', 'trait', 'focus', 'minigame'} & set(given) or (row.get('init') or [0])[0] in (2, 3, 4) and str(ident) not in growth:
        tables['PersonGrowCfg'] = {'set': {str(ident): _growth(author, sheet, doc, {**clone(growth.get(str(ident)) or author.GROWTH), 'id': ident}, given, growth)}, 'remove': []}
        if (row.get('init') or [0])[0] not in (2, 3, 4):
            notes.append('该人物目前不可社交，成长、喜好与特质不起作用。需要时写 social="可社交"。')
    if given.get('space'):
        tables['KZoneProfileCfg'] = {'set': {str(ident): _space(author, pid, row, ident, given['space'])}, 'remove': []}
    if given.get('outfits'):
        now = clone(author._side(pid, 'PersonOutfitCfg').get(str(ident)) or {})
        now['slots'] = {**(now.get('slots') or {}), **{str(k): {**((now.get('slots') or {}).get(str(k)) or {}), 'name': v} for k, v in _outfits(given['outfits'], now.get('slots') or {}).items()}}
        tables['PersonOutfitCfg'] = {'set': {str(ident): {**now, 'id': ident}}, 'remove': []}
        school, away = str((now['slots'].get('1') or {}).get('name') or ''), next((v['name'] for k, v in now['slots'].items() if k not in '01' and '校服' in str((v or {}).get('name') or '')), None)
        if away and '校服' not in school:
            notes.append(f'“{away}”只在剧情中更换。在学校自动换上的是 1 号服装' + (f'“{school}”' if school else '，目前没有') + '，平时穿 0 号服装。')
    before = {t: dict(sheet.rows(t)) for t in tables}
    result = author._save_tables(pid, tables, {'person': ident, 'name': row['name']})
    if was and was.get('name') and row['name'] != was['name']:  # the name stands in many other places
        left = author.batch_edit(mod, {was['name']: row['name']}).get('places')
        if left:
            notes.append(f'其他文字中还有 {left} 处写着“{was["name"]}”（台词、标题、简介等），没有改动。用 batch_edit 写 replace={json.dumps({was["name"]: row["name"]}, ensure_ascii=False)} 一次改遍。')
    if given.get('portraits'):
        result['portraits'] = author.import_assets(mod, [{'as': 'portrait', 'person': str(ident), **p} for p in given['portraits']])['items']
    return {**result, 'now': _shown(author, sheet, ident, tables, before, was is None, given), **({'notes': notes} if notes else {})}


def _other(what, there, sent, key, instead):
    """The number of something that exists, and everything about something else: a new one was meant, and the old one would be gone."""
    return AgentError(f'{what} 是{there}，这次提交的是{sent}，没有保存，原来的内容不变。新建时不写 {key}；{instead}', code='exists')


def profile(author, project, doc, ident):
    """Everything about one person, in words."""
    sheet, every = Sheet(author, project, doc), {'introduction': 1, 'telephone': 1, 'space': dict.fromkeys(('hometown', 'living', 'job', 'school'))}
    return {k: v for k, v in _shown(author, sheet, ident, [t for t in ('PersonGrowCfg', 'PersonOutfitCfg', 'KZoneProfileCfg') if str(ident) in sheet.rows(t)], {'PersonCfg': {}}, True, every).items() if v not in (None, '', {})}


def _birthday(value, old):
    """[1995, 11, 8], “95年11月8日” or “11月8日”, which keeps the year."""
    parts = [int(v) for v in re.findall(r'\d+', str(value))] if not isinstance(value, list) else [int(v) for v in value if is_number(v)]
    if isinstance(value, str) and len(parts) == 2 and old and len(old) == 3:
        parts = [int(old[0]), *parts]
    if parts and 0 <= parts[0] < 100 and len(parts) == 3:
        parts[0] += 1900 if parts[0] > 13 else 2000
    if len(parts) != 3 or isinstance(value, list) and len(value) != 3 or not (1900 < parts[0] < 2014 and 1 <= parts[1] <= 12 and 1 <= parts[2] <= 31):
        raise AgentError(f'birthday 应为 [年, 月, 日]，例如 [1995, 6, 21]，与主角同年级的人物都是 1995 年：{value!r}。')
    return parts


def _growth(author, sheet, doc, grow, given, growth):
    if given.get('grow_like') not in NOTHING:  # only how somebody grows: the traits, the game and the things of the other one stay with them
        like = growth.get(str(author._speaker(doc, given['grow_like'])))
        if not like:
            raise AgentError(f'“{given["grow_like"]}”没有成长资料，不能作为参照。可写 {SEVERAL(sorted({r.get("name") for k in author.store.catalog_rows("PersonGrowCfg") for r in [sheet.rows("PersonCfg").get(k) or {}] if r.get("name")})[:12])}。')
        grow.update(attr=clone(like.get('attr')), grow=clone(like.get('grow')))
    for key, field, size in (('start', 'attr', 3), ('grow', 'grow', 12)):
        if key in given:
            if not isinstance(given[key], list) or len(given[key]) != size:
                raise AgentError('start 应为 [智力, 情商, 体魄]。' if key == 'start' else 'grow 应为十二个年级各一项 [智力, 情商, 体魄]。')
            grow[field] = given[key]
    if 'personality' in given:  # -20 … 20 for each pair; the pairs that are not mentioned stay
        words = given['personality']
        words = words if isinstance(words, dict) else {w: 10 for w in (re.split('[、，, ]+', words) if isinstance(words, str) else listed(words)) if w}
        wrong = [k for k in words if k not in TRAITS and k not in OPPOSITE]
        if wrong:
            raise AgentError(f'personality 没有“{SEVERAL(wrong)}”。可写 {SEVERAL(TRAITS)} 或相反的一面 {SEVERAL(OPPOSITE)}，数值 1 至 20。')
        flat = [*(grow.get('personalitys') or []), *[0] * 8][:8]
        for word, v in words.items():
            v = number(v, f'personality 的{word}', -20, 20) * (-1 if word in OPPOSITE else 1)
            at = TRAITS.index(OPPOSITE.get(word, word)) * 2
            flat[at:at + 2] = [max(0, v), max(0, -v)]
        grow['personalitys'] = flat
    if 'gifts' in given:
        grow['ItemPref'] = _tastes(author, grow.get('ItemPref') or [], given['gifts'])
    for key, field, table, label in (('speciality', 'speciality', 'TraitsCfg', '特质'), ('trait', 'trait', 'TraitsCfg', '特质'), ('focus', 'focusAttrId', 'PersonAttrCfg', '属性'), ('minigame', 'minigame', 'MinigameCfg', '小游戏')):
        if key in given:
            grow[field] = author._named(sheet.pid, table, given[key], label) if given[key] not in NOTHING else 0
    if 'minigame' in given and num(grow['minigame']) in range(1, 49) and grow['minigame'] not in GAMES:
        raise AgentError(f'“{given["minigame"]}”不能与人物共同游玩。可用：{SEVERAL(sheet.called("MinigameCfg", g) + f"（{g}）" for g in GAMES)}。')
    return grow


def _tastes(author, old, given):
    """{"文具": "最爱"} or {"最爱": ["文具"]}. Every tag stands in the table again for the words each person says about it:
    only the first ones are asked for what somebody likes."""
    tags = {int(k): r.get('name') or '' for k, r in author.store.catalog_rows('ItemTagCfg').items() if int(k) < 100}
    pref, pairs = {int(p[0]): p[1] for p in old if isinstance(p, list) and len(p) > 1 and (p[0] < 100 or not tags)}, []
    if not isinstance(given, dict):
        raise AgentError('gifts 应为 {礼物分类: 喜好}，例如 {"学习用品": "最爱", "零食": "不喜欢"}。')
    level = lambda v: SAID.get(v, v) if isinstance(v, str) else v
    for a, b in given.items():
        pairs += [(tag, level(a)) for tag in listed(b)] if level(a) in TASTE and not any(level(x) in TASTE for x in listed(b) if isinstance(x, str)) else [(a, level(b))]
    for tag, v in pairs:
        text = str(tag).strip()
        text = TAGS.get(text, text)
        hits = [int(text)] if is_number(text) and int(text) in tags else [k for k, name in tags.items() if name == text] or [k for k, name in tags.items() if k and text and (text in name or name in text)]
        if len(hits) != 1:
            raise AgentError(f'没有名为“{tag}”的礼物分类。可用：{SEVERAL(name for k, name in tags.items() if k)}。')
        if v not in TASTE and v not in TASTE.values():
            raise AgentError(f'“{tag}”的喜好无效：{v}。可写：{SEVERAL(TASTE)}。')
        pref[hits[0]] = TASTE.get(v, v)
    return sorted(([k, v] for k, v in pref.items()), key=lambda x: (-x[1], x[0]))


def _space(author, pid, row, ident, given):
    words = {'signature': 'desc', 'nickname': 'name', 'avatar': 'icon', **{k: k for k in ('desc', 'name', 'hometown', 'living', 'job', 'school', 'bgm', 'theme', 'isVip', 'marriage', 'icon')}}
    wrong = [k for k in given if k not in words]
    if wrong:
        raise AgentError(f'space 没有“{SEVERAL(wrong)}”。可用：{SEVERAL(k for k in words if k not in ("desc", "name", "icon"))}。')
    space = clone(author._rows(pid, 'KZoneProfileCfg').get(str(ident)) or {'icon': 0, 'name': row['name'], 'desc': '', 'marriage': ['单身', '恋爱中'], 'hometown': '鹅城', 'living': '鹅城', 'job': '学生', 'school': '鹅城小学', 'isVip': 0, 'theme': 1, 'bgm': 0, 'font': 101, 'fontColor': 201, 'fontSize': 40})
    for key, value in given.items():
        if key == 'bgm':
            value = author._audio(author._sounds(pid), value, 'music') if value not in NOTHING else 0
        if key in ('avatar', 'icon'):
            value = author._named(pid, 'KZoneAvatarCfg', value, '头像') if value not in NOTHING else 0
        space[words[key]] = [str(v) for v in listed(value)] if key == 'marriage' else int(value) if isinstance(value, bool) else value
    return {**space, 'id': ident}


def _outfits(given, there):
    """{number: name}. The game puts on number 1 at school by itself and 0 everywhere else; the others are for the stories."""
    out, free = {}, lambda: next((n for n in range(2, 10) if n not in out and str(n) not in there), None)
    pairs = list(given.items()) if isinstance(given, dict) else [(None, name) for name in listed(given)]
    for key, name in pairs:
        name = str((name or {}).get('name') or '') if isinstance(name, dict) else str(name or '').strip()
        known = next((int(k) for k, v in there.items() if (v or {}).get('name') == name), None) if key is None else None
        slot = int(key) if is_number(key) else known if known is not None else next((n for words, n in WORN if re.search(words, str(key if key is not None else name)) and n not in out), None)
        slot = free() if slot is None else slot
        if slot is None or not 0 <= slot <= 9:
            raise AgentError('outfits 的服装编号为 0 至 9：0 平时穿，1 在学校自动换上，2 起只在剧情中更换。')
        if not name:
            raise AgentError(f'outfits 的 {slot} 号服装没有名称。')
        out[slot] = name
    return out


def _shown(author, old, ident, tables, before, made, given):
    """What the author would see on the page of this person now."""
    sheet, name = Sheet(author, {'id': old.pid}, old.doc), author.names(old.pid, old.doc)[0]
    row, was, grow, out = sheet.rows('PersonCfg').get(str(ident)) or {}, before['PersonCfg'].get(str(ident)) or {}, sheet.rows('PersonGrowCfg').get(str(ident)) or {}, {}
    changed = lambda key: made or row.get(key) != was.get(key)
    if changed('nicknames'):
        out['称呼'] = '，'.join(f'{when}“{n}”' for when, n in zip(('平时', '恋爱后'), row.get('nicknames') or ()) if n) or '没有写'
    if changed('init'):
        out['社交'] = next((k for k, v in SOCIAL.items() if v == (row.get('init') or [0])[0]), '不可社交')
    if changed('birthday'):
        out['生日'] = ' '.join(f'{int(v)} {w}' for v, w in zip(row.get('birthday') or [], '年月日'))
    if changed('gender'):
        out['性别'] = {1: '男', 2: '女'}.get(row.get('gender'))
    for key, label in (('introduction', '介绍'), ('telephone', '电话')):
        if key in given:
            out[label] = row.get(key)
    if 'PersonGrowCfg' in tables:
        names = {int(k): r.get('name') for k, r in author.store.catalog_rows('ItemTagCfg').items() if int(k) < 100}
        liked = {word: [names.get(p[0], str(p[0])) for p in grow.get('ItemPref') or [] if p[1] == v] for word, v in TASTE.items() if v}
        flat = [*(grow.get('personalitys') or []), *[0] * 8][:8]
        out.update({'初始属性': '智力 {:g}、情商 {:g}、体魄 {:g}'.format(*[*map(num, grow.get('attr') or []), 0, 0, 0][:3]), '性格': SEVERAL(f'{w} {v:g}' for w, v in zip((w for t in TRAITS for w in (t, next(o for o, x in OPPOSITE.items() if x == t))), flat) if v),
                    '送礼喜好': '；'.join(f'{k}：{SEVERAL(v)}' for k, v in liked.items() if v) or '无', '初始特性（挚友时生效）': name('TraitsCfg', grow['speciality']) if num(grow.get('speciality')) else '无', '至交特质（至交时获得）': name('TraitsCfg', grow['trait']) if num(grow.get('trait')) else '无',
                    '欣赏的属性': name('PersonAttrCfg', grow['focusAttrId']) if num(grow.get('focusAttrId')) else '无', '共同游玩': name('MinigameCfg', grow['minigame']) if num(grow.get('minigame')) else '无'})
    if 'PersonOutfitCfg' in tables:
        out['服装'] = {f'{k}（{ {"0": "平时", "1": "在学校自动换上"}.get(k, "仅在剧情中更换") }）': (v or {}).get('name') for k, v in sorted((sheet.rows('PersonOutfitCfg').get(str(ident)) or {}).get('slots', {}).items())}
    if 'KZoneProfileCfg' in tables:
        space = sheet.rows('KZoneProfileCfg').get(str(ident)) or {}
        out['企鹅空间'] = {'昵称': space.get('name'), '签名': space.get('desc'), **({'背景音乐': name('AudioCfg', space['bgm'])} if num(space.get('bgm')) else {}), **{label: space.get(k) for k, label in (('hometown', '故乡'), ('living', '现居地'), ('job', '职业'), ('school', '学校')) if k in given.get('space', {})}}
    return out


# ── text messages ──
def plain(text):
    return re.sub(r'\s+', '', str(text or ''))


def _texts(items):
    """Every text of a conversation as it is written in a call."""
    for item in listed(items):
        if isinstance(item, dict):
            yield plain(item.get('text'))
            yield from _texts(item.get('replies'))
            yield from _texts(item.get('then'))
        elif isinstance(item, str):
            yield plain(item)


def _told(kind, rows, name):
    return SEVERAL(logic().say(kind, r, name) for r in rows or [] if isinstance(r, list))


def _pick(rows, wanted, what, texts=('content', 'option')):
    """A message or a comment by its number or its words."""
    if is_number(wanted):
        if str(int(wanted)) in rows:
            return int(wanted)
        raise AgentError(f'找不到{what} {wanted}。现有：' + '；'.join(f'{k}“{str(r.get("content") or "")[:12]}”' for k, r in list(rows.items())[:12]) + '。')
    text = plain(wanted)
    for fits in (lambda t: t == text, lambda t: text and text in t):
        hits = [int(k) for k, r in rows.items() if any(fits(plain(r.get(f))) for f in texts)]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise AgentError(f'“{wanted}”对应多条{what}，请写编号：' + '；'.join(f'{k}“{str(rows[str(k)].get("content") or "")[:12]}”' for k in hits[:6]) + '。')
    raise AgentError(f'找不到内容为“{wanted}”的{what}。现有：' + '；'.join(f'{k}“{str(r.get("content") or "")[:12]}”' for k, r in list(rows.items())[:12]) + '。')


class Thread:
    """A conversation while it is being written: rows by number, those that were there before beside them."""

    def __init__(self, author, project, doc, root, who, names):
        self.a, self.doc, self.root, self.who, self.names, self.sheet = author, doc, root, who, names, Sheet(author, project, doc)
        self.old = {k: r for k, r in self.sheet.rows('PhoneMsgCfg').items() if int(k) // 100 == root // 100}
        self.made, self.used, self.places, self.said = {}, set(), {}, set()  # places: where a message stood before it became the first one; said: every text of the new content

    def item(self, given, reply=False):
        given = {'text': given} if isinstance(given, str) else given
        allowed = {'text', 'effect', 'then', 'option'}
        wrong = sorted(set(given) - allowed) if isinstance(given, dict) else ['内容']
        if wrong or not isinstance(given.get('text'), str) or not given['text'].strip():
            raise AgentError(f'短信无法识别：{json.dumps(given, ensure_ascii=False)[:80]}。对方的短信写文字或 {{"text", "effect"}}，主角的回复写 {{"replies": [{{"text", "option": 按钮文字, "effect", "then": […]}}]}}。')
        return given

    def put(self, role, given, before, alone):
        """One message; one that is there already keeps its number, and its button and effect unless something else is said."""
        free = lambda k: k not in self.used and bool(num(self.old[k].get('role'))) == bool(role)
        gone = lambda k: free(k) and plain(self.old[k].get('content')) not in self.said  # its words are nowhere any more: this is the same message in other words
        after = [str(n) for t in before for n in (self.old.get(str(self.places.get(t, t))) or {}).get('next') or [] if str(n) in self.old]
        hit = next((k for pool in (after, self.old) for k in pool if free(k) and plain(self.old[k].get('content')) == plain(given['text'])), None)
        hit = hit or next((k for k in after if gone(k) and role == PROTAGONIST and given.get('option') and plain(self.old[k].get('option')) == plain(given['option'])), None)
        hit = hit or (after[0] if alone and len(after) == 1 and gone(after[0]) else None)
        hit = hit or (str(self.root) if not self.made and str(self.root) in self.old and gone(str(self.root)) else None)
        kept = clone(self.old[hit]) if hit else {'option': None, 'effect': []}
        ident = self.root if not self.made else int(hit) if hit and int(hit) != self.root else self.free()
        if hit:
            self.used.add(hit)
            self.places[ident] = int(hit)
        self.made[str(ident)] = {**kept, 'id': ident, 'role': role, 'content': given['text'], 'next': [], 'cond': clone((self.old.get(str(ident)) or {}).get('cond') or []) if ident == self.root else [],
                                 'option': given.get('option', kept.get('option')) if role == PROTAGONIST else None, 'effect': self.a._checked('effect', given['effect'], self.names, f'短信“{given["text"][:10]}”的 effect ') if 'effect' in given else kept.get('effect') or []}
        return ident

    def free(self):
        block, taken = self.root // 100 * 100, {int(k) for k in (*self.old, *self.made)}
        found = next((n for n in range(max(taken, default=block) + 1, block + 100)), None) or next((n for n in range(block + 1, block + 100) if str(n) not in self.made and (str(n) not in self.old or str(n) not in self.used)), None)
        if not found:
            raise AgentError('一段短信最多 99 条，请拆成多段。')
        return found

    def chain(self, items, tails):
        """Items one after the other behind these messages; returns the messages that end it."""
        items = items if isinstance(items, list) else [items]
        for item in items:
            if isinstance(item, dict) and 'replies' in item:
                if not tails:
                    raise AgentError('短信的第一条应由对方发送。')
                replies = item['replies']
                if not isinstance(replies, list) or not 1 <= len(replies) <= 3:
                    raise AgentError(f'主角的回复应为一至三个选择，共写了 {len(replies) if isinstance(replies, list) else 0} 个。')
                starts, ends = [], []
                for reply in replies:
                    reply = self.item(reply)
                    ident = self.put(PROTAGONIST, reply, tails, len(replies) == 1)
                    starts.append(ident)
                    ends += self.chain(reply['then'], [ident]) if reply.get('then') else [ident]
                self.join(tails, starts)
                tails = ends
            else:
                item = self.item(item)
                if item.get('then'):
                    raise AgentError('then 只用于主角的回复。对方接着说的内容直接写在后面。')
                if tails == [self.root]:  # PhoneMgr.PostMsg hands over the first message alone, only an answer brings the next one
                    raise AgentError('短信的第一条之后须由主角回复，对方接着发的下一条不会出现。请把两条合并为一条，或在中间写 replies。')
                ident = self.put(self.who, item, tails, True)
                self.join(tails, [ident])
                tails = [ident]
        return tails

    def join(self, tails, starts):
        for t in tails:
            row = self.made[str(t)]
            row['next'] = [*row['next'], *[s for s in starts if s not in row['next']]] if row['next'] and all(num(self.made[str(n)].get('role')) == 0 for n in (*row['next'], *starts)) else starts

    def add(self, after, items):
        """More behind a message: another answer for the player, or a line that comes next."""
        items = items if isinstance(items, list) else [items]
        at = self.made[str(_pick(self.made, after, '短信'))]
        there = list(at['next'])
        replies = bool(items) and isinstance(items[0], dict) and 'replies' in items[0]
        if replies and there and all(num(self.made[str(n)].get('role')) == 0 for n in there):
            if len(there) + len(listed(items[0]['replies'])) > 3:
                raise AgentError(f'“{at["content"][:16]}”已有 {len(there)} 个回复，最多三个。')
            self.chain(items, [at['id']])
            return
        at['next'] = []
        for t in self.chain(items, [at['id']]):
            if there and not self.made[str(t)]['next']:
                self.made[str(t)]['next'] = list(there)

    def tell(self):
        out, seen, todo, name = [], set(), [self.root], self.names[0]
        while todo:
            ident = todo.pop(0)
            row = self.made.get(str(ident))
            if not row or ident in seen:
                continue
            seen.add(ident)
            out.append({'id': ident, 'who': '主角' if not num(row.get('role')) else self.a._person_name(self.doc, row['role']), 'text': row['content'], **({'button': row['option']} if row.get('option') else {}), **({'effect': _told('effect', row['effect'], name)} if row.get('effect') else {}), **({'next': row['next']} if row['next'] else {})})
            todo[:0] = row['next']
        return out


def _later(author, doc, cond, comes):
    """“触发过” holds the moment the story ends. “A few days later” is the next round: the last line was heard, but not in this one."""
    asked = [c for c in cond or [] if isinstance(c, list) and c != [999, 1000]]
    event = str(int(num(asked[0][2]))) if len(asked) == 1 and asked[0][:2] == [3, 1] and len(asked[0]) == 3 else ''
    row = doc['events'].get(event) if event else None
    if not row:
        return []
    last = author._chain(doc, event)[-1:]
    return [f'“{row.get("title")}”一结束就{comes}。作者要求隔一阵（下一回合，一至三个月后）再{comes}时，condition 写 {json.dumps([[3, 3, last[0]], [3, -30, last[0]]])}：到过这句，且不是本回合。'] if last else []


def _once(there, what, key):
    """The same call sent twice, because its answer was lost or a script ran again, must not leave everything in the mod twice."""
    if there:
        raise AgentError(f'{what}已在模组中（编号 {there[0]}），内容相同，没有重复新建。修改它时写 {key}={there[0]}。', code='exists')


def messages(author, mod, sender=None, messages=None, condition=None, root=None, add=None):
    """A text message conversation: strings or {text, effect} from the sender, {replies: [...]} for the player's choices.
    With `root` the conversation that is there; `add` puts something behind one of its messages and leaves the rest alone."""
    project, doc = author._writable(mod)
    pid, names, rows = project['id'], author.names(project['id'], doc), author._rows(project['id'], 'PhoneMsgCfg')
    local = author.store.editing_rows(author.store.project(pid), 'PhoneMsgCfg')
    add = [add] if isinstance(add, dict) else add or []
    if any(not isinstance(a, dict) or a.get('after') in (None, '') or not a.get('messages') for a in add):
        raise AgentError('add 应为 [{"after": 某条短信的文字或编号, "messages": […]}]。')
    if root is None and add:  # the message names its conversation
        first = add[0]['after']
        root = int(first) // 100 * 100 + 1 if is_number(first) else _pick({k: r for k, r in local.items()}, first, '短信') // 100 * 100 + 1
    if root is not None:
        if not is_number(root):
            root = _pick(local, root, '短信') // 100 * 100 + 1
        root = number(root, 'root')
        if str(root) not in rows or root % 100 != 1:
            raise AgentError(f'root 应为一段短信的第一条（编号以 01 结尾）：{root}。用 read_table(name="PhoneMsgCfg") 查看。')
    if root is None and not messages:
        raise AgentError('messages 至少需要一条短信。')
    old = rows.get(str(root)) or {}
    who = author._speaker(doc, sender) if sender not in (None, '') else int(num(old.get('role')))
    if who <= 0:
        raise AgentError('sender 应为人物。')
    if messages and old and who != num(old.get('role')) and not set(_texts(messages)) & {plain(r.get('content')) for k, r in rows.items() if int(k) // 100 == root // 100}:
        raise _other(f'短信 {root}', f'“{author._person_name(doc, int(num(old.get("role"))))}”发来的“{str(old.get("content") or "")[:20]}”一段', f'“{author._person_name(doc, who)}”的另一段', 'root', '要改换这一段的发件人时，先只写 root 与 sender。')
    thread = Thread(author, project, doc, root or int(author.store.record_ids.allocate('PhoneMsgCfg', rows)), who, names)
    if messages:
        thread.said = set(_texts(messages))
        thread.chain(messages, [])
        if root is None:
            told = lambda rows: sorted((num(r.get('role')), plain(r.get('content')), plain(r.get('option'))) for r in rows)
            there = {}
            for k, r in local.items():
                there.setdefault(int(k) // 100, []).append(r) if k.isdigit() and isinstance(r, dict) else None
            _once([g * 100 + 1 for g, rows_ in there.items() if told(rows_) == told(thread.made.values())], '这段短信', 'root')
    else:
        thread.made, thread.used = clone(thread.old), set(thread.old)
        for row in thread.made.values():
            row['next'] = [int(n) for n in listed(row.get('next')) if n]
            if sender not in (None, '') and num(row.get('role')):
                row['role'] = who
    for a in add:
        thread.used = {*thread.used, *thread.old}
        thread.add(a['after'], a['messages'])
    made, root = thread.made, thread.root
    if condition is not None:
        made[str(root)]['cond'] = author._checked('condition', condition, names, '短信的 condition ')
    kept = {str(v) for v in thread.places.values()}
    gone = [k for k in local if k.isdigit() and int(k) // 100 == root // 100 and k not in made] if messages else []
    lost = [thread.old[k] for k in thread.old if messages and k not in kept]
    result = author._save_tables(pid, {'PhoneMsgCfg': {'set': {k: r for k, r in made.items() if k in local or not alike(rows.get(k), r)}, 'remove': gone, 'base': {k: clone(rows[k]) for k in made if k in rows}}},
                                 {'root': root, 'count': len(made), 'condition': _told('condition', made[str(root)]['cond'], names[0]) or '无', 'messages': thread.tell()})
    if lost:
        result['removed'] = [{'who': '主角' if not num(r.get('role')) else author._person_name(doc, r['role']), 'text': r.get('content'), **{k: r[f] for k, f in (('option', 'option'), ('effect', 'effect')) if r.get(f)}} for r in lost]
        result['notes'] = ['removed 中的短信不在新的内容里，已移除。应当保留时重新写入 messages；只添加内容时改用 add。']
    last = next((r for r in made.values() if not num(r.get('role')) and not r.get('next')), None)
    if last and messages:
        result.setdefault('notes', []).append(f'主角回复“{str(last.get("content"))[:20]}”之后对方没有再说话。原版 85% 会再接一句：在该回复里写 then=["……"]。')
    if condition is not None and (when_ := _later(author, doc, made[str(root)]['cond'], '收到')):
        result.setdefault('notes', []).extend(when_)
    if not made[str(root)]['cond']:
        result['note'] = f'没有发送条件，不会自动发送。请写 condition，例如 [[3, 1, 事件]]，或剧情刚结束就收到的 [[3, 30, 该事件的一句]]；再次调用时只写 root={root} 与 condition。'
    return result


# ── posts and their comments ──
class Comments:
    def __init__(self, author, project, doc, post, by, names):
        self.a, self.doc, self.post, self.by, self.names = author, doc, post, by, names
        self.old = {k: r for k, r in author._rows(project['id'], 'KZoneCommentCfg').items() if int(k) // 100 == post}
        self.made, self.used, self.delays = {}, set(), {}
        for row in (*self.old.values(), author._rows(project['id'], 'KZoneContentCfg').get(str(post)) or {}):
            self.delays.update({int(c[0]): c[1] for c in row.get('comments') or [] if isinstance(c, list) and len(c) > 1})

    def free(self):
        taken = {int(k) for k in (*self.old, *self.made)}
        found = next((n for n in range(max(taken, default=self.post * 100) + 1, self.post * 100 + 100)), None) or next((n for n in range(self.post * 100 + 1, self.post * 100 + 100) if n not in taken), None)
        if not found:
            raise AgentError('一条动态最多 99 条评论。')
        return found

    def write(self, items, parent, up, last=0):
        """([[number, seconds]], [what the player may write])"""
        pairs, picks = [], []
        for c in listed(items):
            wrong = sorted(set(c) - {'by', 'text', 'after', 'choice', 'effect', 'condition', 'replies', 'to', 'id'}) if isinstance(c, dict) else ['内容']
            if wrong or not str(c.get('text') or '').strip():
                raise AgentError(f'评论无法识别：{json.dumps(c, ensure_ascii=False)[:80]}。应为 {{"by", "text", "after": 秒, "choice", "effect", "replies": […]}}。')
            who = self.a._speaker(self.doc, c.get('by', '主角'))
            hit = str(c['id']) if is_number(c.get('id')) and str(c['id']) in self.old else next((k for k, r in self.old.items() if k not in self.used and num((r.get('roles') or [None])[0]) == who and plain(r.get('content')) == plain(c['text'])), None)
            kept = clone(self.old[hit]) if hit else {'effect': [], 'condition': [], 'personality': []}
            ident = int(hit) if hit else self.free()
            self.used.add(str(ident))
            choice = c.get('choice', who == PROTAGONIST)  # nobody writes for the player
            mine = self.made[str(ident)] = {**kept, 'id': ident, 'roles': [who, up] if parent else [who, self.by] if choice else [who], 'parent': parent, 'content': str(c['text'])}
            for key in ('effect', 'condition'):
                if key in c:
                    mine[key] = self.a._checked(key, c[key], self.names, f'评论的 {key} ')
            mine['comments'], mine['options'] = self.write(c.get('replies'), parent or ident, who)
            last = number(c['after'], '评论的 after（秒）') if c.get('after') is not None else self.delays.get(ident, last + 3 if hit is None and (parent or last) else last)
            picks.append(ident) if choice else pairs.append([ident, last])
        return pairs, picks

    def tell(self, row):
        name = self.names[0]

        def one(ident, after=None):
            c = self.made.get(str(ident)) or self.old.get(str(ident)) or {}
            who = (c.get('roles') or [0])[0]
            below = [*(one(*p[:2]) for p in c.get('comments') or [] if isinstance(p, list)), *(one(o) for o in c.get('options') or [])]
            return {'id': ident, 'by': '主角（可选）' if who == PROTAGONIST else self.a._person_name(self.doc, who), 'text': c.get('content'), **({'after': after} if after else {}), **({'effect': _told('effect', c['effect'], name)} if c.get('effect') else {}), **({'replies': below} if below else {})}
        return [*(one(*p[:2]) for p in row.get('comments') or [] if isinstance(p, list)), *(one(o) for o in row.get('options') or [])]


def post(author, mod, by=None, text=None, post=None, **given):
    """A 企鹅空间 post (or a blog when it has a title) with comments, replies and choices for the player.

    A post that is there already keeps whatever is not mentioned, and add_comments leaves the comments under it alone."""
    project, doc = author._writable(mod)
    pid, names, rows = project['id'], author.names(project['id'], doc), author._rows(project['id'], 'KZoneContentCfg')
    if post is not None:
        own = {k: r for k, r in rows.items() if k in author.store.editing_rows(author.store.project(pid), 'KZoneContentCfg')}
        ident = number(post, 'post') if is_number(post) else _pick(own if any(plain(post) in plain(r.get('content')) + plain(r.get('title')) for r in own.values()) else rows, post, '动态', ('content', 'title'))
        if str(ident) not in rows:
            raise AgentError(f'找不到动态 {ident}。用 read_table(name="KZoneContentCfg") 查看。')
    else:
        if by in (None, '') or not str(text or '').strip():
            raise AgentError('新动态需要写明 by（发布人）与 text（正文）。修改已有动态时写 post。')
        _once([k for k, r in author.store.editing_rows(author.store.project(pid), 'KZoneContentCfg').items() if num(r.get('role')) == author._speaker(doc, by) and plain(r.get('content')) == plain(text) and plain(r.get('title')) == plain(given.get('title'))], '这条动态', 'post')
        ident = next(i for i in range(9930001, 9999999) if str(i) not in rows) if given.get('title') else int(author.store.record_ids.allocate('KZoneContentCfg', rows))
    row = {'id': ident, 'role': 0, 'title': '', 'content': '', 'imgs': [], 'thumbs': [], 'comments': [], 'options': [], 'cond': [], 'thumbCnt': 0, 'visitCnt': 0, **clone(rows.get(str(ident)) or {})}
    if post is not None and by not in (None, '') and text and row['content'] and author._speaker(doc, by) != row['role'] and not {*plain(text)} & {*plain(row['content'])} - {*'的了是我你他她不在有，。！？…'}:
        raise _other(f'动态 {ident}', f'“{author._person_name(doc, row["role"])}”发布的“{row["content"][:20]}”', f'“{author._person_name(doc, author._speaker(doc, by))}”的另一条', 'post', '要改换发布人时，先只写 post 与 by。')
    row['role'] = author._speaker(doc, by) if by not in (None, '') else row['role']
    if text is not None:
        row['content'] = str(text)
    if 'title' in given:
        row['title'] = str(given['title'])
    talk, gone = Comments(author, project, doc, ident, row['role'], names), []
    if 'comments' in given:
        row['comments'], row['options'] = talk.write(given['comments'], 0, -1)
        gone = [k for k in author.store.editing_rows(author.store.project(pid), 'KZoneCommentCfg') if k.isdigit() and int(k) // 100 == ident and k not in talk.made]
    for c in listed(given.get('add_comments')):
        to, there = (c.get('to') if isinstance(c, dict) else None), {**talk.old, **talk.made} if 'comments' not in given else talk.made
        if to in (None, ''):
            pairs, picks = talk.write([c], 0, -1, max([p[1] for p in row.get('comments') or [] if isinstance(p, list) and len(p) > 1] or [0]))
            row['comments'], row['options'] = [*(row.get('comments') or []), *pairs], [*(row.get('options') or []), *picks]
        else:
            at = _pick(there, to, '评论', ('content',))
            above = talk.made.setdefault(str(at), clone(there[str(at)]))
            pairs, picks = talk.write([c], num(above.get('parent')) or at, (above.get('roles') or [0])[0])
            above['comments'], above['options'] = [*(above.get('comments') or []), *pairs], [*(above.get('options') or []), *picks]
    if 'pictures' in given:
        import studio_records
        sheet = studio_records.Sheet(author, project, doc)
        row['imgs'] = [sheet.picture(i, '动态的 pictures') if isinstance(i, str) and not re.search(r'\.(png|jpe?g|webp|gif|bmp)$', i, re.I) else i for i in listed(given['pictures'])]
        loose = [i for i in map(str, row['imgs']) if re.search(r'\.(png|jpe?g|webp|gif|bmp)$', i, re.I) and not i.lower().startswith('mods')]
        if loose:  # a file of this computer is not in the mod: the game would show nothing
            raise AgentError(f'图片“{loose[0]}”不在模组中。请先用 import_assets 导入（as 写 picture），再在 pictures 中写返回的 url。')
    if 'likes' in given:
        old = {p[0]: p for p in row.get('thumbs') or [] if isinstance(p, list) and p}
        row['thumbs'] = [old.get(who) or [who, 0] for who in dict.fromkeys(author._speaker(doc, p) for p in listed(given['likes']))]
    if 'condition' in given:
        row['cond'] = author._checked('condition', given['condition'], names, 'condition ')
    if 'views' in given:
        row['visitCnt'] = number(given['views'], 'views')
    said = author._rows(pid, 'KZoneCommentCfg') if talk.made else {}
    tables = {'KZoneContentCfg': {'set': {str(ident): row}, 'remove': [], 'base': {str(ident): clone(rows[str(ident)])} if str(ident) in rows else {}}}
    if talk.made or gone:
        tables['KZoneCommentCfg'] = {'set': talk.made, 'remove': gone, 'base': {k: clone(said[k]) for k in talk.made if k in said}}
    result = author._save_tables(pid, tables, {'post': ident, 'by': author._person_name(doc, row['role']), 'text': row['content'][:60], 'condition': _told('condition', row['cond'], names[0]) or '无', 'pictures': len(row['imgs'] or []),
                                               'likes': [author._person_name(doc, p[0]) for p in row['thumbs'] or [] if isinstance(p, list) and p], 'commentIds': [int(k) for k in talk.made], 'comments': talk.tell(row)})
    if gone:
        result['removed'] = [{'by': author._person_name(doc, (talk.old[k].get('roles') or [0])[0]), 'text': talk.old[k].get('content')} for k in gone if k in talk.old]
        result['notes'] = ['removed 中的评论不在新的 comments 里，已移除。应当保留时重新写入；只添加评论时改用 add_comments。']
    if 'condition' in given and (when_ := _later(author, doc, row['cond'], '出现')):
        result.setdefault('notes', []).extend(when_)
    there = {**talk.old, **talk.made}
    alone = next((c for o in listed(row.get('options')) for c in [there.get(str(o)) or {}] if c and not c.get('comments') and not c.get('options')), None)
    if alone and {'comments', 'add_comments'} & set(given):
        result.setdefault('notes', []).append(f'玩家评论“{str(alone.get("content"))[:20]}”之后没有人接话。原版 93% 有人回复，多为发动态的人：在这条评论里写 replies=[{{"by": "{author._person_name(doc, row["role"])}", "text": "……"}}]。')
    return result
