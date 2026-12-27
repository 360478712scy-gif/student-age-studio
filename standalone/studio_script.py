"""A chapter written as a script instead of one object for every line. It takes a third of the writing and reads like what is played:

    【背景：中学教室（夕）】【音乐：忧伤】
    放学以后，教室里只剩下两个人。
    梁超杰（得意，左）：你猜我画的是谁？
    主角（右）：这个歪嘴的？
    - 画得还挺像 【效果：「梁超杰」好感 +5】
      梁超杰（高兴）：那当然。
    - 撕了吧 【结束】
      梁超杰（生气，摇晃）：你敢！
    他把本子塞进书包，拉链拉了两回才拉上。

Only the form is read here, into the same lines the tools take as objects. Who and what the names mean, and whether a command is
right, is found out where those are read. What somebody wrote is never dropped in silence: a word nobody knows stays in the text or is
refused with the way to write it."""
import re

import craft
from studio_agent import AXES, FACES, MORE_FACES, AgentError
from studio_stage import MOVES

TAKES = {'create_events', 'add_lines', 'set_options', 'create_external_dialogue', 'suggest_staging'}  # the tools that take lines
ME = {'我', '你', '主人公', '玩家', '男主', '女主', '男主角', '女主角'}
NOBODY = {'旁白', '叙述', '画面', '场景'}
SAYS = '说道问答着想喊叫是写字下起有了到出成'  # “他说：”, “黑板上写着：”: the narrator goes on after such a word
WHO = re.compile(r'([^：:（()）【】「」“”"，。！？!?、…\s]{1,12}(?:、[^：:（()）【】「」“”"，。！？!?、…\s]{1,12})*)\s*(?:[（(]([^（）()]*)[）)])?\s*[：:]\s*(.*)', re.S)
SIGN = re.compile(r'【\s*([^：:【】]+?)\s*(?:[：:]\s*([^【】]*?)\s*)?】')
CHOICE = re.compile(r'(?:[-*•‣>＞]|选项\s*[：:])\s*(\S.*)', re.S)
FAILED = re.compile(r'(?:【\s*失败\s*】|失败\s*[：:])\s*(.*)', re.S)
MARKS = {'背景': 'background', '场景': 'background', '音乐': 'music', '配乐': 'music', '背景音乐': 'music', '音效': 'sound', '声音': 'sound', 'CG': 'cg', 'cg': 'cg', '插画': 'cg', '屏幕': 'screen', '画面': 'screen',
         '登场': 'cast', '在场': 'cast', '入场': 'cast', '退场': 'exit', '离场': 'exit', '表情': 'expressions', '动作': 'actions', '服装': 'outfit', '效果': 'effect', '条件': 'condition', '纸条': 'paper',
         '显示名': 'displayName', '限时': 'time_limit', '点亮': 'highlights'}
OF_CHOICE = {'效果': 'effect', '条件': 'condition', '判定': 'check', '小游戏': 'minigame', '后续': 'next_event', '后续事件': 'next_event', '接到': 'goto', '回到': 'goto', '代号': 'key', '失败效果': 'fail_effect'}
FORM = ('剧本写法：每行一句，“人物（表情）：台词”，旁白直接写；括号内可加站位（左、中、右）与动作（跳跃、摇晃、转身），用逗号隔开。'
        '选项以“- ”开头，写在引出它的一句下面，选后的对话缩进两格；各支结束后回到不缩进的下一句，单独结束的选项末尾写【结束】。'
        '【背景：…】【音乐：…】【音效：…】【登场：人物 左】【退场：人物】写在要起作用的一句之前，【效果：…】写在得到它的一句或选项之后。')


def parted(text, by='，,；;'):
    return [p.strip() for p in re.split(f'[{by}]', text or '') if p.strip()]


def several(text):
    """Conditions or effects: one sentence each, or numbers as they stand."""
    found = [text.strip()] if text.strip()[:1] == '[' else parted(text, '；;')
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


def meant(line, near):
    """“好感 +5” without a name is about whoever spoke last."""
    say = lambda v: re.sub(r'^好感度?(?=\s*[+＋\-−－])', f'「{near[-1]}」好感', v) if isinstance(v, str) else v
    for field in ('effect', 'fail_effect') if near else ():
        if line.get(field):
            line[field] = [say(v) for v in line[field]] if isinstance(line[field], list) else say(line[field])
    return line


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
    if not field and sign in ('男', '女', '男主角', '女主角') and not choice:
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


def spoken(text, line):
    """One line: who says it and how, or the narrator."""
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
    if not found or not found[2] and (len(name) > 8 or name[-1] in SAYS and name not in ME and len(name) > 1 or name[0] in '他她它这那' and len(name) < 4):
        return {**line, 'text': text}
    who = '主角' if name in ME else name
    said = manner(who, found[2], line) if found[2] else ''
    return {'speaker': who.split('、') if '、' in who else who, **line, 'text': said + found[3].strip()}


def branch(rows, option, near):
    """The lines behind an option, those after 失败 for when it is not passed."""
    cut = next((n for n, (_, text) in enumerate(rows) if FAILED.fullmatch(text)), None)
    if cut is not None:
        rest, first = rows[cut + 1:], FAILED.fullmatch(rows[cut][1])[1]
        option['fail_lines'] = block([*([(rows[cut][0], first)] if first else []), *rest], option, near)
        rows = rows[:cut]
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
            out[-1].setdefault('options', []).append(branch(rows[n:behind], meant(one, near), near))
            n = behind
            continue
        if out and len(out[-1].get('options') or []) == 1 and not {'lines', 'goto', 'next_event', 'rejoin'} & set(out[-1]['options'][0]):
            bare = out[-1]['options'][0]['text']  # one option alone, and its words not indented: another option after them would hang on the wrong line
        line = {}
        rest = signs(text, line)
        if not rest:
            wait = {**wait, **line}
            continue
        line, wait = spoken(rest, {**wait, **line}), {}
        silent = WHO.fullmatch(rest)
        if silent and not silent[3].strip() and (silent[2] or silent[1] in near or silent[1] in ME - {'你'} | {'主角'}):
            raise AgentError(f'“{rest[:30]}”后面没有台词。人物与台词写在同一行：“{silent[1]}：……”。')
        near += [w for w in [line.get('speaker')] if isinstance(w, str) and w != '主角']
        out.append(meant(line, near))
    if wait.pop('rejoin', None) is False and option is not None:
        option['rejoin'] = False
    if wait and out:
        out[-1].update({k: v for k, v in wait.items() if k not in out[-1]})
    for line in out:
        if line.pop('rejoin', None) is False and option is not None:
            option['rejoin'] = False
    if not out:
        raise AgentError('剧本中没有对话。' + FORM)
    return out


def read(text):
    """The lines of a script."""
    rows = []
    for raw in str(text).replace('\r', '').split('\n'):
        raw = raw.expandtabs(4).replace('\u3000', '  ')
        if raw.strip() and not re.fullmatch(r'\s*(?:```.*|[-—=*#]{3,})\s*', raw):
            rows.append((len(raw) - len(raw.lstrip()), raw.strip()))
    if not rows:
        raise AgentError('剧本为空。' + FORM)
    return block(rows)


def longest(lines):
    """How many lines a player reads on the longest way through."""
    ways = lambda one: max([longest(o.get(k)) for o in one.get('options') or [] if isinstance(o, dict) for k in ('lines', 'fail_lines')] or [0])
    return sum(1 + ways(one) for one in lines or [] if isinstance(one, dict)) if isinstance(lines, list) else 0


def taken(value):
    """The arguments of a call with every script in them turned into lines: under `script`, or where `lines` holds text."""
    if isinstance(value, list):
        return [taken(v) for v in value]
    if not isinstance(value, dict):
        return value
    out = {k: taken(v) for k, v in value.items()}
    if isinstance(out.get('script'), (str, list)):
        if out.get('lines'):
            raise AgentError('lines 与 script 只写一种。')
        out['lines'] = out.pop('script')
    for key in ('lines', 'fail_lines'):
        given = out.get(key)
        if isinstance(given, list) and given and all(isinstance(v, str) for v in given):
            given = '\n'.join(given)
        if isinstance(given, str) and given.strip()[:1] not in ('', '[', '{'):
            out[key] = read(given)
    return out
