"""A chapter written as a script instead of one object for every line. It takes a third of the writing and reads like what is played:

    【背景：中学教室（夕）】【气氛：搞笑／朋友玩闹】
    放学以后，教室里只剩下两个人。
    梁超杰（得意，左）：（举起本子）你猜我画的是谁？
    主角（右）：这个歪嘴的？
    - 画得还挺像 【效果：「梁超杰」好感 +5】
      梁超杰（高兴）：那当然。
    - 撕了吧 【结束】
      梁超杰（生气，摇晃）：你敢！
    他把本子塞进书包，拉链拉了两回才拉上。

Only the form is read here, into the same lines the tools take as objects. Who and what the names mean, and whether a command is
right, is found out where those are read. What somebody wrote is never dropped in silence: a word nobody knows stays in the text or is
refused with the way to write it. `told` goes the other way: an event of a mod or of the original in the same form, for whoever has to read it."""
import json
import re
import zlib
from collections import Counter

import craft
from studio_agent import AXES, CALL, FACES, MORE_FACES, SHOW, AgentError, acts, choices, ids
from studio_stage import MOVES, bridge

TAKES = {'create_events', 'add_lines', 'set_options', 'create_external_dialogue', 'suggest_staging'}  # the tools that take lines
ME = {'我', '你', '主人公', '玩家', '男主', '女主', '男主角', '女主角'}
NOBODY = {'旁白', '叙述', '画面', '场景'}
SAYS = '说道问答着想喊叫是写字下起有了到出成'  # “他说：”, “黑板上写着：”: the narrator goes on after such a word
WHO = re.compile(r'([^：:（()）【】「」“”"，。！？!?、…\s]{1,12}(?:、[^：:（()）【】「」“”"，。！？!?、…\s]{1,12})*)\s*(?:[（(]([^（）()]*)[）)])?\s*[：:]\s*(.*)', re.S)
ONE = re.compile(r'([^：:（()）【】「」“”"，。！？!?、…\s]{1,12})\s*(?:[（(]([^（）()]*)[）)])?')
SIGN = re.compile(r'【\s*([^：:【】]+?)\s*(?:[：:]\s*([^【】]*?)\s*)?】')
CHOICE = re.compile(r'(?:[-*•‣>＞]|选项\s*[：:])\s*(\S.*)', re.S)
FAILED = re.compile(r'(?:【\s*失败\s*】|失败\s*[：:])\s*(.*)', re.S)
MARKS = {'背景': 'background', '场景': 'background', '音乐': 'music', '配乐': 'music', '背景音乐': 'music', '音效': 'sound', '声音': 'sound', 'CG': 'cg', 'cg': 'cg', '插画': 'cg', '屏幕': 'screen', '画面': 'screen',
         '登场': 'cast', '在场': 'cast', '入场': 'cast', '退场': 'exit', '离场': 'exit', '表情': 'expressions', '动作': 'actions', '服装': 'outfit', '效果': 'effect', '条件': 'condition', '纸条': 'paper',
         '显示名': 'displayName', '限时': 'time_limit', '点亮': 'highlights', '气氛': 'mood'}
SEXES = {'男', '女', '男主角', '女主角'}  # signs without words: only this protagonist gets the line
KNOWN = {*MARKS, *SEXES, '结束'}  # what may stand on a row of its own
FEW = 4  # lines a passage under a condition has when nobody has set them in
OF_CHOICE = {'效果': 'effect', '条件': 'condition', '判定': 'check', '小游戏': 'minigame', '后续': 'next_event', '后续事件': 'next_event', '接到': 'goto', '回到': 'goto', '代号': 'key', '失败效果': 'fail_effect'}
FORM = ('剧本写法：每行一句，“人物（表情）：台词”，数人同说写“甲、乙：”，旁白直接写；括号内可加站位（左、中、右）与动作（跳跃、摇晃、转身），用逗号隔开。'
        '名字后的括号只改变画面，玩家读得到的神态写在冒号后，如“梁超杰（惊讶）：（压低声音）你也来了？”。'
        '选项以“- ”开头，写在引出它的一句下面，选后的对话缩进两格；各支结束后回到不缩进的下一句，单独结束的选项末尾写【结束】。'
        '每场开头写【背景：…】【气氛：情绪／场面】，如【气氛：低落难过／独处心事】，音乐按气氛选配。'
        '【音乐：…】【音效：…】【登场：人物 左】【退场：人物】写在要起作用的一句之前，【效果：…】写在得到它的一句或选项之后。')


def parted(text, by='，,；;'):
    return [p.strip() for p in re.split(f'[{by}]', text or '') if p.strip()]


def several(text):
    """Conditions or effects: one sentence each, or numbers as they stand."""
    found = [text.strip()] if text.strip()[:1] == '[' else parted(text, '；;')
    if len(found) == 1 and all(re.fullmatch(r'[^+＋−－\-]{1,16}[+＋−－\-]\s*\d+(?:\.\d+)?\s*[份元点]?', p) for p in parted(text, '，,、')):  # “好感 +5，心情 +2”
        found = parted(text, '，,、')
    return found[0] if len(found) == 1 else found


def pairs(text, sign):
    """“肖清雅 左，梁超杰：右” → {name: word}. Whoever comes in without a side takes the next one that is free."""
    out, comes = {}, sign in ('登场', '在场', '入场')
    for part in parted(text, '，,；;、'):
        name, word = (re.split(r'\s*[：:\s]\s*', part, maxsplit=1) + [''])[:2]
        tail = next((w for w in sorted(AXES, key=len, reverse=True) if part.endswith(w) and part != w), '') if comes and not word else ''
        name, word = (part[:-len(tail)].strip(), tail) if tail else (name, word)
        if not word and comes:
            word = next((s for s in '右左中' if s not in [w[0] for w in out.values()]), '中')
        if not word:
            raise AgentError(f'【{sign}：{text}】应写成“人物 {"校服" if sign == "服装" else "高兴"}”，数人用逗号隔开。')
        out[name] = word
    return out


NAMELESS = re.compile(r'【(?:失败)?效果\s*[：:](?:[^】]*[；;，,、])?\s*好感度?\s*[+＋\-−－]')


def meant(lines, who='', last='', here=''):
    """“好感 +5” without a name is for the person the event is about (`who`) as long as they are in this scene, else for whoever spoke last."""
    for line in lines:
        by = line.get('speaker')
        here = ('' if line.get('background') else here) + '、'.join(['', *(by if isinstance(by, list) else [by or line['text']]), *line.get('cast', ())])
        last = by if isinstance(by, str) and by != '主角' else last
        whom = who if who and (not last or who in here or len(who) > 2 and who[1:] in here) else last
        say = lambda v, whom=whom: re.sub(r'^好感度?(?=\s*[+＋\-−－])', f'「{whom}」好感', v) if whom and isinstance(v, str) else v
        for one in (line, *line.get('options', ())):
            one.update({k: [say(v) for v in one[k]] if isinstance(one[k], list) else say(one[k]) for k in ('effect', 'fail_effect') if one.get(k)})
        for option in line.get('options', ()):
            for part in ('lines', 'fail_lines'):
                meant(option.get(part) or (), who, last, here)
    return lines


def moving(text, line):
    """“肖清雅 转身，梁超杰 气泡尴尬” → [[name, movement, …]]. A feeling among them is a face, wherever it was written."""
    out = []
    for part in parted(text):
        name, *rest = part.split()
        if not rest:
            raise AgentError(f'【动作：{text}】应写成“人物 转身”，数人用逗号隔开。')
        if len(rest) == 1 and rest[0] not in MOVES and (rest[0] in FACES or rest[0] in MORE_FACES.values() or craft.feeling(rest[0])):
            line.setdefault('expressions', {})[name] = rest[0] if rest[0] in FACES or rest[0] in MORE_FACES.values() else craft.feeling(rest[0])
            continue
        out.append([name, *([('气泡'), rest[0][2:]] if rest[0].startswith('气泡') and len(rest[0]) > 2 else [rest[0]]), *rest[1:]])
    return out


def put(line, sign, text, choice=False):
    """What stands in 【】, laid down in the field of the line or option it belongs to. False for words that are no sign."""
    field = (OF_CHOICE if choice else MARKS).get(sign)
    if sign == '结束' and not text:
        line['rejoin'] = False
        return True
    if not field and sign in SEXES and not choice:
        line['gender'] = sign[0]
        return True
    if not field:
        return False
    if not text:
        raise AgentError(f'【{sign}】缺少内容，应写成【{sign}：…】。')
    if field in ('effect', 'condition', 'check', 'fail_effect'):
        value = several(text)
        if line.get(field):
            value = [*(v if isinstance(v := line[field], list) else [v]), *(value if isinstance(value, list) else [value])]
    elif field in ('cast', 'expressions', 'outfit'):
        value = {**line.get(field, {}), **pairs(text, sign)}
    elif field == 'exit':
        value = [*line.get(field, []), *parted(text, '，,；;、')]
    elif field == 'highlights':
        value = parted(text, '，,；;、')
    elif field == 'actions':
        value = [*line.get(field, []), *moving(text, line)]
        if not value:
            return True
    elif field == 'paper':
        words, _, name = text.partition('｜')
        value = {'text': words.strip(), **({'name': name.strip()} if name.strip() else {})}
    elif field == 'time_limit':
        value = int(re.sub(r'\D', '', text) or 0)
    elif field == 'screen' and (call := re.fullmatch(CALL + r'\s+(\S+)(?:\s+(.+))?', text)):  # who is at the other end, and what is to be seen there
        value = {'effect': CALL, 'who': call[1].split('、'), **({'background': call[2]} if call[2] else {})}
    else:
        value = text
    line[field] = value
    return True


def signs(text, line, choice=False):
    """The text without its signs. Words in 【】 that are no sign belong to what is said."""
    return SIGN.sub(lambda m: '' if put(line, m[1], (m[2] or '').strip(), choice) else m[0], text).strip()


def manner(name, given, line):
    """What stands behind a name in brackets: a side, a face, a movement. Anything else is said in the line, as the original does it: （小声）."""
    said = []
    for word in parted(given, '，,；;、/ '):
        if word in AXES:
            line['enter'] = word
        elif word in FACES or word in MORE_FACES.values():
            line['expression'] = word
        elif word in ('退场', '离开', '离场'):
            line.setdefault('exit', []).append(name)
        elif word in ('登场', '入场'):
            pass  # whoever speaks comes in by himself
        elif word.startswith('气泡') and len(word) > 2:
            line.setdefault('actions', []).append([name, '气泡', word[2:]])
        elif word in MOVES and word not in ('表情', '切换表情', '移动', '水平移动', '服装', '换装', '更换服装', '发型', '纸条', '气泡', '气泡表情'):
            line.setdefault('actions', []).append([name, word])
        elif craft.feeling(word):
            line['expression'] = craft.feeling(word)
        else:
            said.append(word)
    return f'（{"，".join(said)}）' if said else ''


def speakers(name):
    """Whoever “甲、乙和我” names."""
    me = '|'.join(ME)
    return ['主角' if n in ME else n for n in re.sub(f'^({me})[和与](?=.)|(?<=.)[和与](?=(?:{me})$)', lambda m: (m[1] or '') + '、', name).split('、')]


def listed(name):
    """Whether what stands before a colon is a clause of the narrator: “桌上摆着书、本子和铅笔盒：”. Of several names each is judged by itself."""
    each = [n for part in name.split('、') for n in (re.split('[和与]', part) if '、' in name else [part])]
    return any(len(n) > 8 for n in each) or len(name) > 8 and any(len(n) > 4 and re.search('[着了是有在]', n) for n in each)


def several_at_once(text):
    """([(name, what stands in brackets behind it)], the words) of “甲（惊讶）、乙、丙（左）：不是我！”, or None. Brackets behind the last name alone are no such case."""
    names, _, said = re.sub('[：:]', '：', text, count=1).partition('：')
    each = [ONE.fullmatch(part.strip()) for part in re.split(r'、|(?<=[）)])\s*[和与]', names)]
    return ([(m[1], m[2] or '') for m in each], said.strip()) if all(each) and any(m[2] for m in each[:-1]) and not listed('、'.join(m[1] for m in each)) else None


def spoken(text, line):
    """One line: who says it and how, or the narrator."""
    many = several_at_once(text)
    if many and many[1]:
        who, aside = [], []
        for name, given in many[0]:  # each by name: `expression` and `enter` by themselves are about the first of them
            name, own = speakers(name)[0], {}
            who.append(name)
            aside.append(manner(name, given, own))
            for alone, others in (('enter', 'cast'), ('expression', 'expressions')):
                if alone in own:
                    line[others] = {**line.get(others, {}), name: own[alone]}
            for key in ('exit', 'actions'):
                if key in own:
                    line[key] = [*line.get(key, []), *own[key]]
        aside = ''.join(dict.fromkeys(aside))
        return {'speaker': who, **line, 'text': ('' if many[1].startswith(aside) else aside) + many[1]}
    text = re.sub(r'^([^：:（(【“"，。]{1,24}[（(][^：:（()）]*)[）)]\s*[（(](?=[^：:（()）]*[）)]\s*[：:])', r'\1，', text)  # “梁超杰（惊讶）（小声）：”
    lead = re.fullmatch(r'[（(]([^（）()]{1,20})[）)]\s*(.+)', text, re.S)  # “（小声）梁超杰：嗯。”
    named = WHO.fullmatch(lead[2]) if lead else None
    if named and named[3].strip() and spoken(lead[2], {}).get('speaker'):
        return spoken(f'{named[1]}（{"，".join(filter(None, [named[2], lead[1]]))}）：{named[3]}', line)
    found = WHO.fullmatch(text)
    if found and not found[3].strip():  # “你决定：” before a choice, “信上写着：”
        return {**line, 'text': text}
    name = found[1] if found else ''
    if found and name in NOBODY:
        return {**line, 'text': found[3].strip()}
    if not found or not found[2] and (name[-1].isdigit() and found[3][0].isdigit() or listed(name) or name[-1] in SAYS and name not in ME and len(name) > 1 or name[0] in '他她它这那' and len(name) < 4):
        return {**line, 'text': text}
    who = speakers(name)
    said = manner(who[0] if len(who) == 1 else name, found[2], line) if found[2] else ''
    return {'speaker': who if len(who) > 1 else who[0], **line, 'text': ('' if found[3].strip().startswith(said) else said) + found[3].strip()}


def together(first, then):
    """The signs of two rows on one line: whoever leaves, moves or gets something adds up, of anything else the later one counts."""
    out = {**first, **then}
    for k in first.keys() & then.keys():
        a, b = first[k], then[k]
        if k in ('cast', 'expressions', 'outfit'):
            out[k] = {**a, **b}
        elif k in ('exit', 'actions', 'effect', 'condition'):
            out[k] = [*(a if isinstance(a, list) else [a]), *(b if isinstance(b, list) else [b])]
    return out


def branch(rows, option, near):
    """The lines behind an option, those after 失败 for when it is not passed."""
    cut = next((n for n, (_, text) in enumerate(rows) if FAILED.fullmatch(text)), None)
    if cut is not None:
        rest, first = rows[cut + 1:], FAILED.fullmatch(rows[cut][1])[1]
        option['fail_lines'] = block([*([(rows[cut][0], first)] if first else []), *rest], option, near)
        rows = rows[:cut]
    if [text for _, text in rows] == ['【结束】']:  # nobody says anything any more
        option['rejoin'], rows = False, []
    if rows:
        option['lines'] = block(rows, option, near)
    return option


def block(rows, option=None, near=()):
    out, wait, n, bare, near = [], {}, 0, None, [*near]
    while n < len(rows):
        width, text = rows[n]
        n += 1
        chosen = CHOICE.fullmatch(text)
        if chosen:
            if not out:
                raise AgentError(f'选项“{chosen[1][:20]}”前面没有对话。选项须写在引出它的一句下面。')
            if bare:
                raise AgentError(f'选项“{bare[:20]}”之后的对话没有缩进，无法确定属于哪一个选项。选后的对话每行前空两格，与选项文字对齐。')
            behind = n
            while behind < len(rows) and rows[behind][0] > width:
                behind += 1
            one = {}
            one['text'] = signs(chosen[1], one, True)
            out[-1].setdefault('options', []).append(branch(rows[n:behind], one, near))
            n = behind
            continue
        if out and len(out[-1].get('options') or []) == 1 and not {'lines', 'goto', 'next_event', 'rejoin'} & set(out[-1]['options'][0]):
            bare = out[-1]['options'][0]['text']  # one option alone, and its words not indented: another option after them would hang on the wrong line
        line = {}
        rest = signs(text, line)
        if not rest:
            wait = together(wait, line)
            continue
        line, wait = spoken(rest, together(wait, line)), {}
        silent, many = WHO.fullmatch(rest), several_at_once(rest)
        if many and not many[1]:
            raise AgentError(f'“{rest[:30]}”后面没有台词。人物与台词写在同一行：“{rest[:30].rstrip("：:")}：……”。')
        if silent and not silent[3].strip() and (silent[2] or silent[1] in near or silent[1] in ME - {'你'} | {'主角'}):
            raise AgentError(f'“{rest[:30]}”后面没有台词。人物与台词写在同一行：“{silent[1]}：……”。')
        near += [w for w in [line.get('speaker')] if isinstance(w, str) and w != '主角']
        out.append(line)
    if wait.pop('rejoin', None) is False and option is not None:
        option['rejoin'] = False
    for field, sign in (('background', '背景：'), ('mood', '气氛：'), ('condition', '条件：'), ('gender', '')):
        if out and wait.get(field):
            raise AgentError(f'“{sign}{wait[field] if isinstance(wait[field], str) else wait[field][0]}”后面没有对话。应写在要起作用的一句之前，缩进与那一句相同。')
    if wait and out:  # somebody leaves at the end, the music goes back
        out[-1] = together(wait, out[-1])
    for line in out:
        if line.pop('rejoin', None) is False and option is not None:
            option['rejoin'] = False
    if not out:
        raise AgentError('剧本中没有对话。' + FORM)
    return out


def alone(text):
    """Whether a row holds signs and nothing else."""
    return not SIGN.sub(lambda m: '' if m[1] in KNOWN else m[0], text).strip()


def placed(rows):
    """Every sign in its place. Further out than the lines of its branch it would end the branch and cut the choice in two without a word. Where a branch is
    over it says how that one ends (somebody leaves, something is given) or how the next lines begin (a place, a mood); on an option it says how its branch begins, in front of
    the first option it is about the line that asks. A condition above lines that are set in further holds for all of them."""
    rows, out = [*rows], []  # from the last row to the first: a sign before a sign finds that one in its place

    def left(n, width, deep):
        """How far the option is set in whose branch goes on above row n, although a sign stands no further in than the option itself. `deep`: how far the next
        line is set in, 0 for an option: when that is further than the sign, the branch goes on in it, and choices that stand as deep as that line are over."""
        low = None
        for w, text in reversed(rows[:n]):
            if alone(text):
                continue
            if CHOICE.fullmatch(text) and w >= width and (low is None or w < low) and not width < deep <= w:
                return w
            low = w if low is None else min(low, w)
            if w <= width:
                return None

    def begin(signs):
        """Signs for the first line behind the option that was put down last."""
        width, option = out[-1]
        if len(out) < 2 or out[-2][0] <= width:
            raise AgentError(f'“{signs[1:-1]}”不能写在选项上，应写在选后的第一句之前。选项“{CHOICE.fullmatch(option)[1][:20]}”之后还没有对话。')
        out.insert(-1, (out[-2][0], signs))
    for n in reversed(range(len(rows))):
        (width, text), (deep, after) = rows[n], out[-1] if out else (0, '')
        if not text:
            continue
        if CHOICE.fullmatch(text):
            stray = [m[0] for m in SIGN.finditer(text) if m[1] in KNOWN - {*OF_CHOICE, '结束'}]
            out.append((width, SIGN.sub(lambda m: '' if m[0] in stray else m[0], text).strip()))
            if stray:
                begin(''.join(stray))
            continue
        only, lost = alone(text), FAILED.fullmatch(text)
        if only or lost and not lost[1]:
            gates, asked, above = [m[0] for m in SIGN.finditer(text) if m[1] in {'条件', *SEXES}], bool(CHOICE.fullmatch(after)), next((k for k in reversed(range(n)) if not alone(rows[k][1])), None)
            if only and not gates and above is not None and CHOICE.fullmatch(rows[above][1]) and deep <= rows[above][0] and (asked or width > rows[above][0]):  # nobody says anything behind this option: it is the option itself that gives something or ends the story
                rows[above] = (rows[above][0], rows[above][1] + text)
                continue
            option = left(n, width, 0 if asked else deep)
            ends, scene = option is not None or after and deep < width, [m[0] for m in SIGN.finditer(text) if m[1] in ('背景', '场景', '气氛')]
            if option is not None and deep > option:
                width = deep
            elif only and asked and gates:
                raise AgentError(f'“{gates[0][1:-1]}”后面是选项。选项的可选条件写在选项末尾，如“- 翻墙 【条件：体魄达到 50】”。')
            elif only and asked and ends and scene:  # a place or a mood is how the next branch begins; whatever is given, heard or done belongs to the line before it
                begin(''.join(scene))
                text, width = ''.join(m[0] for m in SIGN.finditer(text) if m[0] not in scene), width if option is None else option + 1
            elif only and asked and not ends:
                if above is not None:
                    rows[above:n + 1] = [(rows[above][0], ''.join(x for _, x in rows[above:n + 1])), *[(0, '')] * (n - above)]
                    continue
            elif only and after and option is not None and (asked or '【结束】' in text):
                width = option + 1
            elif only and after and deep < width and scene:
                width = deep
            elif gates and deep > width:
                k, held = len(out), False
                while k and out[k - 1][0] > width:
                    k -= 1
                    w, x = max(width, out[k][0] - deep + width), out[k][1]
                    says = w == width and not CHOICE.fullmatch(x) and not alone(x)
                    out[k], held = (w, ''.join(gates) + x if says else x), held or says
                text = SIGN.sub(lambda m: '' if held and m[0] in gates else m[0], text).strip()
        if text:
            out.append((width, text))
    return out[::-1]


def rows_of(text):
    rows = []
    for raw in str(text).replace('\r', '').split('\n'):
        raw = raw.expandtabs(4).replace('\u3000', '  ')
        if raw.strip() and not re.fullmatch(r'\s*(?:```.*|[-—=*#]{3,})\s*', raw):
            rows.append((len(raw) - len(raw.lstrip()), raw.strip()))
    return rows


def sides(a, b):
    """Whether two conditions look like two sides of one question: 选过「甲」 and 没选过「甲」, 选过「借伞.借」 and 选过「借伞.不借」, 体魄达到 50 and 体魄低于 50."""
    bare = lambda x: re.sub(r'没有?|未|不|达到|低于|高于|大于|小于|至少|超过|以上|以下|[-−<>=≥≤\s]', '', x)
    of = lambda x: re.match(r'(.*?[「“《][^.．」”》]+)[.．]', bare(x))
    return bare(a) == bare(b) or a in SEXES and b in SEXES or bool(of(a) and of(b) and of(a)[1] == of(b)[1])


def loose(text):
    """[(sign, the lines below it)] where a condition on a row of its own stands above several lines that are not set in. It holds for the first of them alone,
    and whoever wrote two such passages, one for each side of a question, meant all of them. A condition above every single line is no such case, and neither
    is one with the rest of a chapter behind it."""
    rows, out, one_by_one, other = rows_of(text), [], set(), set()  # conditions right behind one that had a single line; the other side of one with several
    gate = lambda row: next((m[0][1:-1] for m in SIGN.finditer(row) if m[1] in {'条件', *SEXES}), '')
    for n, (width, row) in enumerate(rows):
        below, after, k = [], '', 0
        for k, (deep, x) in enumerate(rows[n + 1:] if gate(row) and alone(row) else (), n + 1):
            if deep > width and not below or deep < width or FAILED.fullmatch(x):  # they are set in, or the branch is over
                break
            if deep > width or CHOICE.fullmatch(x):
                continue
            after = gate(x)
            if after or alone(x) and re.search('【(?:背景|场景|气氛)', x):
                one_by_one |= {k} if len(below) == 1 else set()
                break
            below += [] if alone(x) else [x]
        pair = after and sides(gate(row), after)
        if len(below) > 1 and (pair or n in other or n not in one_by_one and (len(below) <= FEW or not n)):
            out.append((gate(row), below))
            other |= {k} if pair else set()
    return out


def read(text, who='', fresh=None):
    """The lines of a script. `who`: the person the event is about. `fresh`(marks) gives those that have not been asked about yet; without it nobody is asked."""
    rows = rows_of(text)
    if not rows:
        raise AgentError('剧本为空。' + FORM)
    asks = [(sign, below) for sign, below in loose(text) if fresh([f'条件 {sign}：{below[0]}{below[1]}'])] if fresh else []
    if asks:
        raise AgentError('尚未写入。条件写在单独一行时，只对紧跟着的一句有效；对几句都有效时，这几句每句前空两格。以下几处各有几句没有缩进，从第二句起所有玩家都会看到：\n' +
                         '\n'.join(f'【{sign}】之后的 {len(below)} 句：“{below[0][:16]}”“{below[1][:16]}”' + '……' * (len(below) > 2) for sign, below in asks[:6]) + '\n属于条件的各句加上两格缩进后再次提交；确实只有第一句属于条件时，原样再次提交。', code='read_first')
    return meant(block(placed(rows)), who)


def longest(lines):
    """How many lines a player reads on the longest way through."""
    ways = lambda one: max([longest(o.get(k)) for o in one.get('options') or [] if isinstance(o, dict) for k in ('lines', 'fail_lines')] or [0])
    return sum(1 + ways(one) for one in lines or [] if isinstance(one, dict)) if isinstance(lines, list) else 0


def filled(call, fresh):
    """Turns back a call that comes as it was handed out, with “……” where the new words belong. Once: a line may well consist of nothing else."""
    dots = re.compile(r'\s*(?:…+|\.{3,})\s*').fullmatch

    def blank(value, key=''):
        if isinstance(value, dict):
            return [x for k, v in value.items() for x in blank(v, key if key == 'replace' else k)]
        if isinstance(value, list) and not all(isinstance(v, str) for v in value):
            return [x for v in value for x in blank(v)]
        words = value if isinstance(value, str) else ''.join(value) if isinstance(value, list) else ''
        return [key] if key in ('script', 'lines', 'fail_lines', 'replace') and dots(words) else []
    places = dict.fromkeys([*blank(call), *(['text'] if 'talk_id' in call and dots(str(call.get('text') or '')) else [])])
    if places and fresh([f'……{zlib.crc32(json.dumps(call, sort_keys=True).encode())}']):  # this very call
        raise AgentError(f'尚未写入。{"、".join(places)} 中的“……”是待填写的位置，写成完整的文字后再次提交；确实只要“……”时，原样再次提交。', code='read_first')


def taken(value, whose=None, fresh=None, about=None):
    """The arguments of a call with every script in them turned into lines: under `script`, or where `lines` holds text. `whose`(the arguments, or the event of
    several, a script belongs to) names the person it is about, `fresh` see `read`."""
    if isinstance(value, list):
        return [taken(v, whose, fresh, about) for v in value]
    if not isinstance(value, dict):
        return value
    about = value if {'who', 'key', 'event', 'talk_id'} & value.keys() and 'text' not in value else about
    out = {k: taken(v, whose, fresh, about) for k, v in value.items()}
    if isinstance(out.get('script'), (str, list)):
        if out.get('lines'):
            raise AgentError('lines 与 script 只写一种。')
        out['lines'] = out.pop('script')
    for key in ('lines', 'fail_lines'):
        given = out.get(key)
        if isinstance(given, list) and given and all(isinstance(v, str) for v in given):
            given = '\n'.join(given)
        if isinstance(given, str) and given.strip()[:1] not in ('', '[', '{'):
            out[key] = read(given, whose(about) if whose and about and NAMELESS.search(given) else '', fresh)
    return out


# ── the way back: an event as a script ──
SAID = {'已选择选项': '选过', '未选择选项': '没选过', '已触发剧情': '看过', '未触发剧情': '没看过'}  # what the tools say, as people write it


def told(author, doc, event):
    """An event as the script somebody would have written: (text, numbers). numbers[i] is the line or the option row i of the text stands for, 0 for a sign.
    Branches stand under their option, lines that only some players get under their condition. Where a way ends or goes on elsewhere, the text says so."""
    tale = Telling(author, doc, event)
    tale.go(ids(doc['events'][str(event)].get('talkId')), 0, 0, 0, [c for c in doc['events'][str(event)].get('condition') or [] if isinstance(c, list)])
    return '\n'.join(text for text, _ in tale.rows), [number for _, number in tale.rows]


class Telling:
    def __init__(self, author, doc, event):
        self.author, self.doc, self.talks, self.options = author, doc, doc['talks'], doc.get('options') or {}
        self.name = author.names((doc.get('project') or {}).get('id'), doc)[0]
        self.place = {t: n for n, t in enumerate(author._chain(doc, event))}
        self.own = {o for t in self.place for o in choices(self.talks[str(t)])}
        self.rows, self.done, self.later = [], set(), set()  # later: lines the text comes to further out

    def put(self, text, number=0):
        self.rows.append((text, number))

    # ── where the ways lead ──
    def onto(self, found):
        """These lines, past those without words that only lead on: to one line, not to one for him and one for her."""
        out = []
        for t in ids(found):
            seen = set()
            while t not in seen and bridge(row := self.talks.get(str(t))) and len(ids(row.get('nextTalk'))) < 2:
                seen.add(t)
                t = next(iter(ids(row.get('nextTalk'))), 0)
            out += [t] if str(t) in self.talks and t not in out else []
        return out

    def after(self, t):
        return self.onto(self.author._following(self.doc, t))

    def there(self, t):
        return t in self.done or t in self.later

    def beyond(self, way, stop=0):
        """Every line these ways lead to that has no place in the text yet, up to `stop`."""
        out, todo = set(), [*way]
        while todo:
            t = todo.pop()
            if t not in out and t != stop and not self.there(t):
                out.add(t)
                todo += self.after(t)
        return out

    def meet(self, ways):
        """The line where they come together again: of those that share anything none goes past it."""
        shared = Counter(t for way in ways for t in self.beyond(way))
        shared = sorted((t for t, n in shared.items() if n > 1), key=self.place.get)
        for t in shared:
            behind = self.beyond([t]) - {t}
            if not any(self.beyond(way, t) & behind for way in ways):
                return t
        return next(iter(shared), 0)

    def over(self, way, on):
        """Whether the story ends on this way while the text goes on for others."""
        return bool(on) and not any(x == on or self.there(x) for x in [*way, *(x for t in self.beyond(way) for x in self.after(t))])

    # ── in words ──
    def say(self, kind, found):
        from studio_logic import ALWAYS, logic
        words = [logic().say(kind, c, self.name) for c in found or [] if isinstance(c, list) and c != ALWAYS and not logic().sound(c)]
        words = ['特定条件' if w.startswith('未知指令') else w for w in words if kind == 'condition' or not w.startswith('未知指令')]
        return '；'.join(re.sub('^(?:' + '|'.join(SAID) + ')', lambda m: SAID[m[0]], w) for w in dict.fromkeys(words))

    @staticmethod
    def plain(row):
        return re.sub(r'\s*\n\s*', ' ', str((row or {}).get('content') or '')).strip()

    def scene(self, bg):
        """What a background is called: a name only one has, if need be that of another one with the same picture. The oldest have no name at all."""
        import asset_labels
        if bg in (-1, -2):
            return '黑屏' if bg == -1 else '黑屏保留人物'
        rows = self.doc.get('backgrounds') or {}
        if '_scenes' not in self.doc:  # once for all events of a story
            self.doc['_scenes'] = {str(k): asset_labels.asset_name(r or {}, 'background') for k, r in rows.items()}
        names, url = self.doc['_scenes'], (rows.get(str(bg)) or {}).get('url')
        some = [n for n in [names.get(str(bg)), *(names[str(k)] for k, r in rows.items() if url and (r or {}).get('url') == url)] if n and not re.search(r'\d', n)]
        return next((n for n in some if list(names.values()).count(n) == 1), next(iter(some), str(self.name('BgCfg', bg))))

    def line(self, t, pad, bg):
        """One line with the signs a reader needs above it. Returns the background it stands before."""
        row = self.talks[str(t)]
        who, moves, code, now = [p for p in ids(row.get('roleIds')) if p >= 0], acts(row), [int(v) for v in row.get('screenEffect') or [0]], int(row.get('bg') or 0)
        signs = ['背景：' + self.scene(now)] if now and now != bg else []
        if code[0] == 4007:
            there = self.scene(code[1]) if code[1:] and code[1] else ''
            signs.append(' '.join(filter(None, [f'屏幕：{CALL}', '、'.join(self.author._person_name(self.doc, p) for p in code[2:]), '' if re.search(r'\d', there) else there])))
        elif code[0] in (4015, 4017):
            signs.append('CG：' + (self.name('CGCfg', code[1]) if code[0] == 4015 and code[1:] else '结束'))
        elif code[0] in (4008, 4009):  # what says where and when one is; the rest trembles, flashes or grows dark
            signs.append('屏幕：' + SHOW[code[0]])
        papers = [(self.doc.get('papers') or {}).get(str(int(a[2]))) or {} for a in moves if a[1] == 5001 and len(a) > 2]
        signs += ['纸条：' + '｜'.join(filter(None, [self.plain(p), p.get('name')])) for p in papers]
        text, gives = self.plain(row), self.say('effect', row.get('effect'))
        gives = f'【效果：{gives}】' if gives else ''
        if signs or gives and not text:
            self.put(pad + ''.join(f'【{s}】' for s in signs) + ('' if text else gives))
        if text:
            felt = next((int(a[2]) for a in reversed(moves) if a[:2] == [*who, 3000] and len(a) > 2), None)
            felt = '平静' if felt == 0 else felt and self.author._faces(self.doc, who[0])[0].get(felt)
            by = row.get('roleName') or '、'.join('主角' if p == 0 else self.author._person_name(self.doc, p) for p in who) or ('旁白' if spoken(text, {}).get('speaker') else '')
            self.put(pad + by + (f'（{felt}）' if felt else '') + ('：' if by else '') + text + gives, t)
        return now or bg

    # ── the text ──
    def forks(self, t, pad, sure):
        """([(head, number, way, what holds there, whether 【结束】 may stand on the head)] where the ways part behind a line, the way on where they do not)."""
        from studio_logic import opposite
        row, out = self.talks[str(t)], []
        real, check, game = [(o, self.options[str(o)]) for o in choices(row) if str(o) in self.options], row.get('check') or [], row.get('miniGame')
        for o, r in real:
            gate = r.get('check') or r.get('miniGame')
            signs = (('条件', self.say('condition', r.get('precondition'))), ('判定', self.say('condition', r.get('check'))), ('小游戏', r.get('miniGame') and self.name('MinigameCfg', int(r['miniGame'][0]))),
                     ('效果', self.say('effect', r.get('effect'))), ('失败效果', gate and self.say('effect', r.get('effect2'))))
            on, off = self.onto(r.get('talkId')), self.onto(r.get('talkId2'))
            fails = bool(gate and ids(r.get('talkId2')) and off != on)
            head = f'{pad}- {self.plain(r)} ' + ''.join(f'【{sign}：{words}】' for sign, words in signs if words)
            out.append((head.rstrip(), o, on, [], not fails))
            if fails:
                out.append((pad + '  失败：', 0, off, [], False))
        if real:
            if len(out) == 1:  # a button to go on with
                self.put(out[0][0], out[0][1])
            return (out, None) if len(out) > 1 else ([], out[0][2])
        on, off = self.onto(row.get('nextTalk')), self.onto(row.get('nextTalk2'))
        if not (check or game) or not ids(row.get('nextTalk')) or not ids(row.get('nextTalk2')) or off == on:  # the game looks at a condition only where both sides lead somewhere
            return [], on
        turned = opposite(check[0]) if len(check) == 1 and not game else None
        if turned and turned in sure or not game and all(c in sure for c in check):  # settled further up
            return [], off if turned and turned in sure else on
        yes, no = [f'小游戏“{self.name("MinigameCfg", int(game[0]))}”{w}' for w in ('胜利', '失败')] if game else (self.say('condition', check), self.say('condition', [turned]) if turned else f'不满足“{self.say("condition", check)}”')
        lasting = lambda found: [c for c in found if c[0] in (1, 2) or c[0] == 3 and abs(c[1]) in (1, 2) and not self.own & set(c[2:])]  # nothing in this event changes them
        return [(f'{pad}【条件：{yes}】', 0, on, lasting([] if game else check), False), (f'{pad}【条件：{no}】', 0, off, lasting([turned] if turned else []), False)], None

    def go(self, way, on, deep, bg, sure):
        """Everything from here to `on`, the line the text goes on with further out. `sure`: the conditions that hold on this way."""
        pad = '  ' * deep
        while True:
            way = self.onto(way)
            if len(way) > 1:  # one for each protagonist
                ways = [(f'{pad}【{sex}】', 0, [t], [[1, 99, n]], False) for n, (sex, t) in enumerate(zip('男女', way), 1) if [1, 99, 3 - n] not in sure]
                if len(ways) == 1:
                    way = ways[0][2]
                    continue
            else:
                t = next(iter(way), 0)
                if t == on:
                    return
                if not t or self.there(t):
                    return self.put(f'{pad}【接到：{self.first(t)}】') if t else self.put(pad + '【结束】')
                self.done.add(t)
                bg = self.line(t, pad, bg)
                ways, way = self.forks(t, pad, sure)
                if not ways:
                    continue
            m = self.meet([w for _, _, w, _, _ in ways if w])
            self.later.add(m)
            for head, number, w, more, whole in ways:
                if not number and (w == [m] or not w and not (m or on)):  # these players hear nothing the others do not
                    continue
                over = whole and self.over(w, m or on)
                self.put(head + ('' if not over else '【结束】' if head[-1] == '】' else ' 【结束】'), number)
                self.go(w, 0 if over else m or on, deep + 1, bg, [*sure, *more])
            self.later.discard(m)
            if not m:
                return
            way, bg = [m], 0

    def first(self, t):
        """The words with which the way goes on."""
        seen = set()
        while t and t not in seen and not self.plain(self.talks.get(str(t))):
            seen.add(t)
            t = next(iter(self.after(t)), 0)
        return self.plain(self.talks.get(str(t)))[:16]
