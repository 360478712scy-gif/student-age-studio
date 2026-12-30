"""Chapters of an agreed outline, written one after the other. The editor leads, the model only finds the words.

A model that is asked for a whole storyline stops as soon as it believes to be done, and nobody reads the text again. So every
chapter gets a conversation of its own without any tool (assistant_reader.Talk) and all it takes to write it (studio_chapter.material).
It hands back a script, scene by scene. What can be counted, what the tools would refuse and what a second reader stumbles over goes
back to it in one request. Staging, music and checks are the editor's own work (studio_finish) and cost nothing.

A run is one item of the conversation ({'k': 'write'}) and so outlives a restart: of a chapter that is not in the mod yet it holds the
text. Every chapter is a record of changes of its own, so it can be taken back alone, and the number of its event comes back with it.
Outline, mod and the author's rules are read afresh before every chapter and once more before it is written, with what the author has
in the window and has not saved, and nothing is locked while a model is asked.

What a row says and what can be done with it, while nobody works on it:
  state  in the mod                          words                                buttons
  wait   nothing, or an event without words  待编写 / 已有正文，待写入               查看正文 if there is any; 继续编写 below them all
  done   this chapter, brought by `turn`     已写入                               打开剧本, 撤回本章, 重写本章, and 恢复本章 when something later was taken back
  done   what the author has written         已由作者编写                          打开剧本, 查看正文 of what was written in vain
  gone   nothing                             已撤回                               恢复本章, 重写本章
  gone   nothing, or what stands there       大纲中已没有这一章                      查看正文
  look   this chapter                        已写入，正在核对画面                    only while somebody works on it: afterwards it is `done`
A chapter that is written again stays as it is, in the mod and in its row, until the new version takes its place. As long as it has not, the
run says which one it was to be (`again`), and 继续编写 goes on with it. 撤回本章 leads to the version before, if there was one (`below`), and
恢复本章 back to the one that was taken away last (`ahead`). Either way the chapter goes as a whole, with whatever the author has changed in
it, and comes back like that. `open`: the record of a chapter that is just being written. When the editor is closed in the middle of that,
or a file is held by another program, what there is of it goes before anything else happens: no half chapter stays, and none is written twice.

Then somebody who sees the stage goes over the chapter (assistant_eyes, `Run.look`). At that moment it is complete: in the mod, in its record, `done` on disk.
Its record is opened once more for what the look changes, so one 撤回本章 takes back both, and whatever goes wrong costs the look and never the chapter:
  stop, the conversation deleted     nothing is written, the row is `done` again, the run ends as it does anywhere else
  仅讨论 chosen meanwhile            nothing is written, and the run halts before the next chapter
  the model or the connection fails  nothing is written, the row says so, the next chapter begins (when the connection is gone, that one says it)
  no pictures, a mistake of ours     the same, with an entry in the error log
  the editor is closed               before the changes: nothing of them is there. In the middle: the record is on disk before the mod is touched, and
                                     tells whether the last step has come to pass (changes.known). Afterwards the row is `done`, nobody looks a second time
  the author works on the chapter    every line that has changed since, saved or not, stays as it is; so does a chapter that was deleted
  a file is held                     the record goes back to what it was, the chapter stays as it was staged by the editor
Nobody looks when the author has switched it off, at a chapter of a few lines, at one the author has written, at one that is word for word and step by step
what stood there before, and when no more of the allowance is left than the author is to keep. What was changed stands in the row (`look`).
"""
import difflib
import gzip
import json
import re
import time
import uuid
import zlib
from collections import Counter
from contextlib import contextmanager

import assistant_changes as changes
import assistant_links as links
import assistant_reader
import assistant_rules
import assistant_story
import assistant_tools
import bench_api
import craft
import mod_advice
import save_all
import scoring
import studio_author
import studio_chapter
import studio_craft
import studio_finish
import studio_mcp
import studio_outline as outlines
import studio_script
from assistant_reader import Stopped, Talk, numbered
from studio_agent import NOTHING, AgentError, server
from studio_chapter import CHOICE

PER, BOX, LOW = 24, 90, 5  # letters in a usual line of the original; letters that fit into the box; percent of the allowance that are left to the author
BY_HAND, TAKEN_BACK, NOT_THERE = '已由作者编写', '已撤回', '大纲中已没有这一章'  # what a row says in place of its state
STAGING = '按原版习惯编排演出'
LOOKS = 12  # lines from which on somebody goes over a chapter by its pictures
UNSAVED = 9  # seconds in which the window saves what the author has just changed
MOST, TELLS, SPEAKS = 12, .65, .5  # points of one request; the share of narration over which there is too much of it, and the one to come down to (98 of 100 chapters of the original have 8 to 72 %, most 25 to 50)

RULES = """你是《学生时代》模组编辑器“拾光工坊”的剧情作者。《学生时代》是 2001 至 2013 年背景的校园养成游戏，主角是玩家本人，故事发生在虚构的广东海滨小城鹅城。
大纲已由模组作者确认。编辑器一次请你写一章；写入模组、站位、配乐与检查都由编辑器完成。你只写文字：不使用任何工具，不读取文件，不提问，不解释，只按要求的格式交回。

# 剧本的写法
- 每行一句。旁白直接写，称玩家为“你”；台词写“人物：台词”，主角写“主角：”。别人叫主角的全名写 {0}，叫名字写 {3}。
- 情绪改变的那一句，在名字后加一个词：（高兴）（微笑）（惊讶）（认真）（担心）（难过）（害羞）（生气）（得意）（尴尬）（平静），它只改变画面，其余的句子不加。玩家读得到的神态写在冒号后：“罗晓纯（惊讶）：（压低声音）你也来了？”
- 换了地点或过了一段时间就是新的一场。每场先写【背景：地点】【气氛：情绪／场面】，再写正文；到了第二天而地点不变，写【背景：黑屏】；第一句写你怎么来的、来做什么，不只报时间与景物。中途来的人，写到他来的那句旁白时才出现；走掉的人单独一行写【退场：人物】。
- 选项写在引出它的一句下面，以“- ”开头，四到八个字，只写做什么；选后的每一行前空两格，【…】也一样。各支说完回到不缩进的下一句；到此结束的一支，在选项末尾写【结束】。
- 给玩家的东西写在得到它的那一句末尾，照大纲“收获”的写法：【效果：好感 +5】【效果：信任 +1 份】。“收获”里没有的不写。
- 只在之前选过某项时才出现的内容，前一行写【条件：选过「章名.选项文字」】，属于它的每一句前空两格。
- 每句话回应上一句。结尾提到的人、物、约定，前文出现过。"""
END = '最后一行是旁白，写你接下来去做的事、还没想通的事，或用一句话交代后来；不停在物件、光影或别人的手势上。'
FORM = """按下面的格式交回，此外不写任何内容：
【分场】
（动笔前定下的几件事，每件一行，只写要点）
1｜地点｜在场人物｜正在做的事｜怎么开始；中间出什么岔子；停在哪里
2｜……
【第 1 场】
【背景：地点】
【气氛：情绪／场面】
（剧本，每行一句）
【第 2 场】
……
【完】
- 只在选了某一项之后才去的地方、才到的第二天，写在那个选项下面，先写【背景：地点】，每行同样前空两格，不另起一场。
- 情绪选一个：{moods}。场面选一个：{scenes}。"""
EXTRAS = ('男学生', '女学生', '男老师', '女老师', '学校广播', '主持人', '裁判', '医生', '护士', '保安', '警察', '店员', '小卖部老板', '水果店老板', '书店老板', '网管', '公交司机', '老奶奶', '老爷爷', '大姐姐', '大哥哥', '小男孩', '小女孩')  # people of the original without a story: they may say a word in passing
BACK = """只交回要改的行，每处一行：
[12] 改好的整行
[12+] 加在第 12 行后面的一行；加几行就写几个 [12+]
[12-] 删去第 12 行
[12] =
最后一种表示这一处保留原样。除上面的要求外，其余行不改，选项的文字不改，缩进照旧。改动后与前后各行接得上。"""

# ── reading what comes back ──
NUMBER = {c: n for n, c in enumerate('一二三四五六七八九十', 1)}
SCENE = re.compile(r'[\s#*]*(?:【\s*第\s*(\d{1,2}|[一二三四五六七八九十])\s*场[^】]*】|第\s*(\d{1,2}|[一二三四五六七八九十])\s*场(?=[\s*：:]*$))[\s*：:]*(.*)')
PLAN = re.compile(r'\s*[|｜]?\s*(\d{1,2})\s*[|｜].*[|｜].*')
CHANGE = re.compile(r'[\s*>-]*[\[［【]\s*(\d{1,3})\s*([+＋\-－]?)\s*[\]］】]\**[ \u3000]?(.*)')
LOOSE = re.compile(r'\s*(\d{1,3})\s*([+＋\-－]?)[ \u3000](.*)')  # the same without its brackets
SAME = {'=', '＝', '不改', '保留', '保留原样', '无需修改'}
ONLY = re.compile(r'\s*【(?:条件|男|女)')  # the lines behind it are not for everybody
PLACE = re.compile(r'【\s*(?:背景|场景)\s*[：:]\s*([^】]+?)\s*】')
DARK, FADES = '黑屏', re.compile('【[^】]*稍后转场[^】]*】')  # the same place once more, with everybody coming in anew; “一段时间后……”
EFFECT = re.compile(r' ?【效果[：:]([^】]*)】')
GOODS_OF = ('ItemCfg', 'BookCfg')
GOODS = re.compile(r'(?:获得|得到|拿到|收到|获赠)了?(?:物品|道具|书籍)?[\s：:]*[“「《]?([^\s“”「」《》（）(，,。；;、×+＋]{2,16})[”」》]?(?:（[^）]*）)?(?:\s*[×xX*]\s*(\d+))?')
AGREED, WRITE = '(?:好的?|行|可以|嗯+|没问题|同意|就这样|不错|确认|通过|ok|OK|👍|👌)', '(?:写入|写进去|写吧|保存)'
GO_ON = re.compile(rf'[^\w？?]*(?:(?:{AGREED}[^\w？?]*)+(?:{WRITE})?|{WRITE})[吧了]?[^\w？?]*')  # a mark by itself is no yes, and neither is a question
NO_MORE = re.compile(r'\W*(?:那|就|先)*(?:停(?:止|下|一下)?(?:编写)?|不写|别写|算)[吧了]*\W*')
TOOLISH = re.compile(r'[a-z_]{3,}|[A-Z]\w*Cfg|[\[\]{}=]')  # words that only say something to a tool
pad = lambda row: row[:len(row) - len(row.lstrip())]
title = lambda e: e.get('title') or e['key']
played = lambda text: '\n'.join(row for row in text.split('\n') if not SCENE.fullmatch(row))
joined = lambda found: '\n'.join(f'【第 {n} 场】\n{found[n]}' for n in sorted(found))


def tidy(text, m):
    """What needs no writer. The one choice that is worded a little differently gets the words of the outline. Lines that are not set in although they stand
    between two choices of one question, or in front of one that is, belong to the choice above: many models forget the blanks. Where each choice has an ending
    of its own, so does everything behind the last of them. A choice that stands there a second time with nothing behind it goes. Then what the outline gives."""
    rows, wanted = text.split('\n'), {outlines._bare(c): c for c in m['options']}
    empty = lambda n: all(option(row) or SCENE.fullmatch(row) for row in [row for row in rows[n + 1:] if row.strip()][:1])
    twice = {o for o, n in offered(text).items() if n > 1 and o in wanted and any(option(row) == o and not empty(k) for k, row in enumerate(rows))}
    rows = [row for n, row in enumerate(rows) if not (option(row) in twice and empty(n))]
    at = [n for n, row in enumerate(rows) if option(row)]
    lost, other = [c for c in wanted if c not in map(option, rows)], [n for n in at if option(rows[n]) not in wanted]
    if len(lost) == len(other) == 1 and difflib.SequenceMatcher(None, lost[0], option(rows[other[0]])).ratio() > .5:
        rows[other[0]] = pad(rows[other[0]]) + ' '.join(['-', wanted[lost[0]], *re.findall('【[^】]*】', rows[other[0]])])
    for a, b in zip(at, [*at[1:], len(rows)]):
        end = next((n for n in range(a + 1, b) if SCENE.fullmatch(rows[n]) or ONLY.match(rows[n]) and len(pad(rows[n])) <= len(pad(rows[a]))), b)  # what stands below a condition is set in as well
        deep = [n for n in range(a + 1, end) if len(pad(rows[n])) > len(pad(rows[a]))]
        if option(rows[a]) in wanted and not deep and (end == b < len(rows) and pad(rows[a]) == pad(rows[b]) or b == len(rows) and m['apart']):
            deep = [end - 1]
        for n in range(a + 1, deep[-1] + 1 if deep else 0):
            rows[n] = rows[n] if len(pad(rows[n])) > len(pad(rows[a])) else pad(rows[a]) + '  ' + rows[n].strip()
    ends = [n for n in at if option(rows[n]) in wanted]
    if m['apart'] and len(ends) == len(wanted) and all(n in ends or not row.strip() or len(pad(row)) > len(pad(rows[ends[0]])) for n, row in enumerate(rows) if n > ends[0]):  # nothing follows that everybody sees
        rows = [row + '【结束】' if n in ends and '【结束】' not in row else row for n, row in enumerate(rows)]
    return rewarded('\n'.join(darkened(rows)), m)[0]


def later(rows):
    """[(where the signs in front of it begin, its row, the word for it, how many lines come after it)] for every line of the narrator that goes on to another day."""
    out, lines = [], heard('\n'.join(rows))
    for k, (n, who, words) in enumerate(lines):
        found, at, behind, mine = not who and craft.LATER.match(words), n - 1, 0, True
        if not found or not k:
            continue
        while at and (SCENE.fullmatch(rows[at - 1]) or studio_script.alone(rows[at - 1])):
            at -= 1
        for m, w, _ in lines[k + 1:]:  # in a branch: the rest of it, and what comes when all branches are over
            out_of = len(pad(rows[m - 1])) < len(pad(rows[n - 1]))
            mine &= not out_of
            behind += w != CHOICE and (mine or out_of)
        out.append((at, n - 1, found[1], behind))
    return out


def darkened(rows):
    """Another day in the place of the scene before: a picture that is there already changes nothing in the game, nobody would see that a night has passed."""
    rows = [*rows]
    for begin, n, *_ in later(rows):
        here = next((k for k in range(begin, n + 1) if PLACE.search(rows[k])), None)
        was = next((k for k in reversed(range(begin)) if any(x != DARK for x in PLACE.findall(rows[k]))), None)
        if None not in (here, was) and not pad(rows[was]) and PLACE.search(rows[here])[1] == [x for x in PLACE.findall(rows[was]) if x != DARK][-1]:
            rows[here] = PLACE.sub(f'【背景：{DARK}】', rows[here], 1)
    return rows


def leaps(text):
    """[(row, in words)] where the narrator has gone on to another day in the middle of a scene and the picture has not. What the last lines tell of later days needs none."""
    rows = text.split('\n')
    return [(n + 1, f'从“{word}”起已经是另一天，画面还停在原处，人物也都没有动。这里要另起一场：这一行改成【背景：地点】【气氛：情绪／场面】接原句，地点不变时写【背景：{DARK}】；在场的人写到时重新出现。')
            for begin, n, word, behind in later(rows) if behind > 2 and not any(PLACE.search(row) or FADES.search(row) for row in rows[begin:n + 1])]


def gifts(text, m):
    """([(to what it goes, the words the tools have for it)] of all that `text` gives, what else it says). An outline says it in many ways, “选去修：信任一份”,
    “顾一凡好感 +1 份、心情 +1 份”, “获得物品：借来的伞”, and a writer repeats them; the tools take one. `m`: the names there are."""
    out, known = [], lambda word, some: max((x for x in some if x and word.endswith(x)), key=len, default='')

    def number(x):
        lead, said, count = x[1] or '', x[2], float({'一': 1, '两': 2, '二': 2, '三': 3}.get(x[4], x[4])) * (-1 if x[3] in ('−', '－', '-', '减', '减少', '降低', '扣除') else 1)
        name = known(lead, m['people'])
        if said == '好感' and not (name or m['who']):
            return x[0]
        what = f"「{name or m['who']}」的好感" if said == '好感' else f'「{said}」'
        out.append((what, what + ('按学段' + '增加' * (said != '好感') if x[5] == '份' else '') + f' {count:+g}' + ' 份' * (x[5] == '份')))
        return lead[:len(lead) - len(name)]

    def thing(x):
        name = known(x[1], m['goods'])
        out.extend([(f'「{name}」', f'获得「{name}」 ×{x[2] or 1}')] if name else [])
        return '' if name else x[0]
    measured = '|'.join(['好感', *sorted(map(re.escape, m['attrs']), key=len, reverse=True)])
    text = re.sub(rf'(?:「?([^\s：:，,、；;“”「」（）()+＋−－-]{{1,12}}?)」?的?)?「?({measured})度?」?(?:按学段(?:增加)?)?\s*([+＋−－-]|增加|减少|降低|扣除|[加减]|)\s*(\d+(?:\.\d+)?|[一两二三])\s*([份元点]?)', number, text)
    return out, GOODS.sub(thing, text)


def signed(row, m, change=lambda what, form: form):
    """A line with its gains as the tools write them. `change`: another form for one of them, '' for none."""
    def sign(found):
        out = []
        for part in re.split('[；;]', found[1]):
            some, rest = gifts(part, m)
            out += [part.strip()] if not some or rest.strip(' 、，,和') else [change(*gift) for gift in some]
        return f"【效果：{'；'.join(filter(None, out))}】" if any(out) else ''
    return EFFECT.sub(sign, row)


def rewarded(text, m):
    """(the script with what the outline gives, [(its words, those of the tools)] of all that has no clear place in it). The outline has been agreed with the
    author: another amount is put right, and what was forgotten stands on the first line after its choice, or on the last line that everybody sees. When all
    of its words are understood, what a writer gives beside it is taken away again, but for goods, which can belong to the story."""
    gains, rows, wants, last = str(m['chapter'].get('gains') or ''), [signed(row, m) for row in text.split('\n')], [], ''
    options, sure = {c: outlines._bare(c) for c in m['options']}, bool(gains.strip())
    deeper = lambda n: next((k for k in range(n + 1, len(rows)) if len(pad(rows[k])) <= len(pad(rows[n]))), len(rows))
    ways = {c: range(n, deeper(n)) for c, bare in options.items() for n, row in enumerate(rows) if option(row) == bare}
    ways[''] = [n for n in range(len(rows)) if not any(n in way for way in ways.values())]
    for piece in re.split('[；;。\n]', gains):
        choice = max((c for c in options if c in piece), key=len, default='')
        some, rest = gifts(re.sub(r'(?<=[：:])\s*(?=[+＋−－-]\s*\d)', last, piece.replace(choice, '')), m)  # “留下：好感 +5；先走：+2”
        clear, last = choice in ways and not re.sub(r'\W|_|选择?|得到?|[之以]?后|两|各|种|支|走法|都|是|每|相同|一样|无', '', rest), some[-1][0] if some else last
        sure &= clear
        wants += [(choice, what, form, clear, piece.strip()) for what, form in some if choice in ways]  # a choice nobody can find is a fault of its own
    line, done, left = lambda n: rows[n].strip() and not rows[n].lstrip().startswith('【') and not option(rows[n]) and not (n and ONLY.match(rows[n - 1])), set(), []
    for choice, what, form, clear, piece in wants:
        given = {n: there for n, row in enumerate(rows) if (n, what) not in done for sign in EFFECT.findall(row) for x, there in gifts(sign, m)[0] if x == what}
        way, hits = ways[choice], [n for n in given if n in ways[choice]] or ([] if choice else [*given])
        if not clear or given and not hits and not sure:  # the outline says more than is understood here: what there is stays as it is
            left += [] if clear or form in given.values() else [(piece, form)]
            continue
        if not hits:
            on = next(filter(line, way[1:]), way[0]) if choice else next((n for n in reversed(way) if line(n) and not pad(rows[n])), None)
            if on is None or not choice and ('【结束】' in text or m['apart']):
                left.append((piece, form))
                continue
            rows[on], hits = f'{rows[on].rstrip()}【效果：{form}】', [on]
        for n in hits if pad(rows[hits[0]]) and not choice else hits[:1]:  # below choices each of the ways has it for itself
            rows[n] = signed(rows[n], m, lambda other, there: form if other == what else there)
            done.add((n, what))
    if sure or '无' in gains and not wants and not GOODS.search(gains):
        rows = [signed(row, m, lambda what, form: form if form.startswith('获得') or (n, what) in done else '') for n, row in enumerate(rows)]
    return '\n'.join(rows), left


def option(row):
    """The words of a line that is a choice, '' for any other."""
    chosen = studio_script.CHOICE.fullmatch(row.strip())
    return outlines._bare(re.sub('【[^】]*】', '', chosen[1])) if chosen else ''


def offered(text):
    return Counter(o for o in map(option, text.split('\n')) if o)


def parts(text):
    """{number: script} of a text with a mark before every scene."""
    out, now = {}, None
    for row in text.split('\n'):
        mark = SCENE.fullmatch(row)
        if mark:
            sign = mark[1] or mark[2]
            now = out.setdefault(int(sign) if sign.isdigit() else NUMBER[sign], [])
            now += [mark[3]] if re.search('^【|[。！？…”]$', mark[3].strip()) else []  # behind the mark some write the name of the place
        elif now is not None:
            now.append(row)
    return {n: '\n'.join(rows) for n, rows in out.items() if any(r.strip() for r in rows)}


def handed(answer):
    """({number: script} of the scenes in an answer, those that were announced and are missing or broke off in the middle)"""
    text = re.sub(r'(?m)^\s*```.*$', '', answer.replace('\r', '')).replace('\u3000', '  ')
    body, whole, _ = text.partition('【完】')
    found, laid = parts(body), {int(m[1]) for m in map(PLAN.fullmatch, body.split('【第')[0].split('\n')) if m}
    if not found and '【背景' in body:  # the marks were forgotten: every place is a scene
        rows = [r for r in body.split('\n') if r.strip() and not PLAN.fullmatch(r) and '【分场】' not in r]
        starts = [n for n, r in enumerate(rows) if r.startswith('【背景')] or [0]
        found = {k: '\n'.join(rows[a:b]) for k, (a, b) in enumerate(zip(starts, [*starts[1:], len(rows)]), 1)}
    found = {n: v for n, v in ((n, cleaned(v.split('\n'))) for n, v in found.items()) if v}
    broken = {max(found)} if found and not whole and not re.search(r'[。！？…”）】—~～♪]\s*$', body) else set()
    return found, sorted(laid - set(found) | broken) if found else []


def planned(answer):
    """{scene: who is in it}, from the third column of the plan in front of the text. Whoever stands there and never says a word is named nowhere else."""
    out = {}
    for row in re.split('【第|【背景', answer.replace('\r', ''))[0].split('\n'):
        cells = [c.strip(' *') for c in re.split('[|｜]', row.strip().strip('|｜'))] if PLAN.fullmatch(row) else []
        if len(cells) > 2 and cells[0].isdigit():
            some = [w for n in re.split('[、，,/／；;]', re.sub('[（(][^（）()]*[）)]', '', cells[2])) if n.strip(' 。') for w in studio_script.speakers(n.strip(' 。'))]
            out[str(int(cells[0]))] = [n for n in dict.fromkeys(some) if n not in studio_script.NOBODY and n not in assistant_reader.NONE]
    return {n: some for n, some in out.items() if some}


def cleaned(rows):
    """A script without what is no part of it, the protagonist under the name the tools know, nothing said twice in a row and no line longer than the box."""
    out = []
    for row in rows:
        row = re.sub(r'^(\s*)(?:白雨|\{0\}|\{3\})(?=\s*[（(：:])', r'\1主角', row.expandtabs(4).rstrip()).replace('白雨', '{0}')
        if row.strip() and not re.fullmatch(r'\s*(?:【正文】|（?剧本.{0,12}）?|[-—=*]{3,})\s*', row) and (not out or row.strip() != out[-1].strip()):
            out += parted(row)
    return '\n'.join(out)


def parted(row):
    """A line that does not fit into its box, cut in two at the end of a sentence."""
    body = row.strip()
    lead = re.match(r'[^：:（(【。]{1,12}(?:[（(][^）)]*[）)])?[：:]', body)
    who, said = (lead[0], body[lead.end():]) if lead else ('', body)
    cuts = [m.end() for m in re.finditer(r'[。！？…”]+', said) if 12 < m.end() < len(said) - 6]
    if len(re.sub('【[^】]*】', '', said)) <= BOX or not cuts or option(row) or body.startswith('【'):
        return [row]
    at = min(cuts, key=lambda c: abs(c - len(said) / 2))
    return [pad(row) + who + said[:at], *parted(pad(row) + re.sub(r'[（(][^）)]*[）)]', '', who) + said[at:].strip())]


def heard(text):
    """[(line, who or '', words)] of a script, as studio_chapter counts them."""
    out = []
    for n, row in enumerate(text.split('\n'), 1):
        said = studio_script.SIGN.sub('', row).strip()
        if option(row):
            out.append((n, CHOICE, studio_script.CHOICE.fullmatch(said)[1]))
        elif said and not SCENE.fullmatch(row):
            line = studio_script.spoken(said, {})
            out.append((n, '、'.join(line['speaker']) if isinstance(line.get('speaker'), list) else line.get('speaker') or '', line['text']))
    return out


def long(text):
    """How many lines a player sees on the longest way through."""
    try:
        return studio_script.longest(studio_script.read(played(text)))
    except AgentError:
        return sum(who != CHOICE for _, who, _ in heard(text))


def fits(old, new, wanted=()):
    """Whether a script can still be read and offers the choices it did, or one the outline asks for in place of another. One that stood there twice may go once."""
    was, now, wanted = offered(old), offered(new), set(map(outlines._bare, wanted))
    was = Counter({o: min(n, max(1, now[o])) for o, n in was.items()})
    try:
        studio_script.read(played(new))
    except AgentError:
        return False
    lost, more = was - now, now - was
    return set(more) <= wanted and lost.total() <= more.total() and not set(lost) & wanted


def mended(text, answer, wanted=(), refused=(), inside=()):
    """The script with the lines that were handed back. A change that would take a choice away or break the script is not taken, and a gain stays on its line
    unless it was what nobody could read (`refused`: those lines). `wanted`: choices that may be added. `inside`: lines that were to be set in."""
    rows, answer = text.split('\n'), answer.replace('\r', '').split('\n')
    found = [m for m in map(CHANGE.fullmatch, answer) if m] or [m for m in map(LOOSE.fullmatch, answer) if m]
    if not found:  # some hand back the whole text
        new = joined(handed('\n'.join(answer))[0])
        return new if new and long(new) >= .8 * long(text) and fits(text, new, wanted) else text

    def laid(out, n, how, new):
        """One change. What is added is set in like the line above it, and further below a choice."""
        first, *more = out[n]
        if how == '-':
            first = None
        elif not how:
            first = ('  ' if n + 1 in inside and pad(new) else pad(new) if len(pad(new)) > 1 else pad(rows[n])) + new.strip() + ''.join(s for s in re.findall('【效果[^】]*】', rows[n]) if '【效果' not in new and n + 1 not in refused)
        else:
            above = (more or [rows[n]])[-1]
            more = [*more, (pad(new) or pad(above) + '  ' * bool(option(above) and not option(new))) + new.strip()]
        return [*out[:n], [first, *more], *out[n + 1:]]
    steps = [(int(m[1]) - 1, m[2].translate({0xff0b: '+', 0xff0d: '-'}), re.sub(rf'^\s*{m[1]}\s(?=\s*\S)', '', m[3].rstrip())) for m in found if 0 < int(m[1]) <= len(rows)]
    steps = [(n, how, pad(new) + mark[3] if (mark := SCENE.fullmatch(new)) else new) for n, how, new in steps]  # a new scene begins with its picture: another mark would mix up those that are there
    steps = [(n, how, new) for n, how, new in steps if how == '-' or new.strip() and new.strip() not in SAME and (how or not SCENE.fullmatch(rows[n]))]
    flat, out = lambda out: '\n'.join(r for part in out for r in part if r is not None), [[row] for row in rows]
    whole = out
    for step in steps:
        whole = laid(whole, *step)
    for step in () if fits(text, flat(whole), wanted) else steps:  # something among them does harm: one after the other
        trial = laid(out, *step)
        whole = out = trial if fits(text, flat(trial), wanted) else out
    return cleaned(flat(whole).split('\n'))


def without(rows, message):
    """(the line a refusal is about, what nobody can read on it, the lines without that): a sign goes, and what somebody says whom nobody knows is told by
    the narrator. When the refusal names neither, there is nothing to take out: ('' and the line of a choice it is about, or 0)."""
    quoted = [x.strip(' ：:') for q in re.findall(r'[“「]([^“”「」]{1,60})[”」]|(?<!\d)(\d{4,})', message) for x in q if x.strip(' ：:')]
    for n, row in enumerate(rows):
        lead = re.match(r'\s*([^：:（(【]{1,40}?)\s*((?:[（(][^）)]*[）)])?)\s*[：:]\s*', row)
        for q in quoted:
            sign, names = next((s for s in re.findall('【[^】]*】', row) if q in s), ''), lead[1].split('、') if lead else []
            if sign or q in names:
                words, others = row[lead.end():] if lead else '', '、'.join(x for x in names if x != q)
                rest = row.replace(sign, '', 1).rstrip() if sign else pad(row) + others + lead[2] + '：' + words if others else (f'{pad(row)}旁白：{row.strip()}' if words[0] in '“「"' else f'{pad(row)}{q}说：“{words}”') if words.strip() else ''  # with its quotation marks it is a sentence of the narrator already
                return n + 1, sign or q, [*rows[:n], *([rest] if rest.strip() else []), *rows[n + 1:]]
    return next((n for n, row in enumerate(rows, 1) if option(row) and option(row) in map(outlines._bare, quoted)), 0), '', rows


def in_words(message):
    """A refusal of the tools for somebody who only writes text: without what is said about tools and numbers."""
    kept = [x for x in re.split('(?<=[。；])', message) if not re.search(r'list_\w+|\bfind\b|编号|speaker|displayName|_assets', x)]
    text = re.sub(r'(?:，以及)? ?\{"[^}]*\}', '', ''.join(kept) or message)
    for word, said in (('effect', '效果'), ('condition', '条件'), ('check', '判定'), ('screen', '屏幕')):
        text = re.sub(rf' ?\b{word}\b ?', said, text)
    return text[:300]


ending = lambda m: 8 if m['high'] >= 26 else 5  # the lines an ending of its own takes


def lacking(text, m, lines):
    """[(the choice it is about or '', what the outline asks for and the script does not have, how it is written)]"""
    there, out, quote = offered(text), [], lambda some: '、'.join(f'“{x}”' for x in some)
    lost = [o for o in m['options'] if outlines._bare(o) not in there]
    if lost:
        out.append(('', f'大纲写明的选项{quote(lost)}没有写进正文。', '写在引出选择的一句下面，以“- ”开头。'))
    twice = [o for o in m['options'] if there[outlines._bare(o)] > 1]
    if twice:
        out.append((twice[0], f'选项{quote(twice)}在正文里写了两次，玩家会把同一次选择做两遍。', '只留一处，写在所有人都会看到的一句下面；多出来的选项与它们下面的几行都删去。'))
    if m['owed'] and '【条件：选过「' not in text:
        out.append(('', '大纲要求提到之前的选择，正文没有写到。', '在合适的位置，按每一种选择各写一两句，前一行分别写' + '、'.join(f'【条件：{c}】' for c in m['owed'][:4]) + '。'))
    ways = [o for s in lines or [] for o in s.get('options') or [] if outlines._bare(o['text']) in set(map(outlines._bare, m['options']))]
    bare = [o['text'] for o in ways if not o.get('lines')]
    if bare:
        out.append((bare[0], f'选项{quote(bare)}之后没有只属于它的内容。', '把属于它的几行前空两格交回，或在它下面补写几行反应。'))
    out += [('', f'大纲写明的收获“{piece}”没有写进正文。', f'得到它的那一句末尾写【效果：{form}】。') for piece, form in rewarded(text, m)[1]]
    if m['apart'] and not lost and any(o.get('rejoin') is not False for o in ways):
        out.append((ways[0]['text'], f'{quote(m["options"])}没有写到各自的结尾。', f'选项末尾写【结束】，每一支不少于 {ending(m)} 行，末行为旁白。'))
    elif hasty := [o['text'] for o in ways if m['apart'] and o.get('lines') and studio_script.longest(o['lines']) < ending(m)]:
        out.append((hasty[0], f'选项{quote(hasty)}的结局写得太短。', f'每一支补到 {ending(m)} 行以上，末行为旁白。'))
    return out


bare = lambda text: re.sub(r'[\W_]+', '', re.sub('【[^】]*】', '', str(text or '')))
QUOTED = re.compile('“([^“”]{2,40})”|"([^"\n]{2,40})"')
UNWANTED = re.compile('(?:不(?!小心|停|由|断|住|禁|觉|知|久|耐烦|好意思|服|甘|情愿|慌|等|紧不慢|急)|(?<![特告分])别(?!人|的|扭|处)|勿|禁止|避免|没有?(?!忍住|想到|料到|好气))[^，。；！？：、]{0,6}$')  # in front of words that are not to be said
REPORTS = re.compile('说|问|答|告诉|解释|抱怨|嘟囔|嚷|喊|提起|讲|劝|催|念叨|道歉|承认|坦白|叮嘱|嘱咐|打听|商量|吵')  # narration that tells what could be heard


def concerns(rule, m):
    """Whether a rule of the outline may be about this chapter. One that names others by their number is not, unless it speaks of all that come before or after them; every other
    way to say it is for the writer to judge."""
    named, n = {mod_advice.figure(x) for x in studio_chapter.NAMED.findall(rule)}, m['n']
    if not named:
        return m['last'] or not re.search('最后一章|末章', rule)
    return n in named or bool(re.search('前' if n < min(named) else '起|开始|后' if n > max(named) else '[至到—–~～-]', rule))


def absent(text, m):
    """[in words]: what stands word for word in the outline, in “…”, and people the plot of this chapter names, that are nowhere in the text. The reader never sees the outline, so
    nobody else would notice. Rules may well be about another chapter, and say so in many ways: the writer decides."""
    e, there, known, out = m['chapter'], bare(text), {*map(bare, m['titles'])}, []
    asked = lambda said: [q[1] or q[2] for q in QUOTED.finditer(said) if not UNWANTED.search(re.split('[，。；！？：]', said[:q.start()])[-1])]
    lost = lambda said: [f'“{q}”' for q in dict.fromkeys(asked(said)) if bare(q) and bare(q) not in there and bare(q) not in known]
    people = [n for n in m['cast'] if not (n in text or len(n) > 2 and n[1:] in text)]
    for said in (x.strip() for k in ('plot', 'staging', 'note') for x in re.split('(?<=[。；！？])|\n', str(e.get(k) or ''))):
        named = [n for n in people if n in said]
        people = [n for n in people if n not in named]  # said once
        if found := [*lost(said), *named]:
            out.append(f'大纲提到{"、".join(found)}，正文没有写到：{said[:90]}')
    for rule in sorted(m['rules'], key=lambda rule: not studio_chapter.NAMED.search(rule)):  # first those that name this one
        if (found := lost(rule)) and concerns(rule, m):
            out.append(f'设定写明{"".join(found)}，本章没有出现：{rule[:90].rstrip("。")}。这条适用于本章时补上，不适用时不必处理。')
    return out


def narrated(lines):
    """What is wrong when hardly anybody speaks: {say, lines, how} with the lines of the narrator that are to be said by somebody, first those that report what was said. A model that
    is told how good narration reads writes nothing else."""
    told, last = [(n, words) for n, who, words in lines if not who], max((n for n, who, _ in lines if who != CHOICE), default=0)
    count = sum(who != CHOICE for _, who, _ in lines)
    if count < 12 or len(told) <= TELLS * count:
        return None
    some = sorted((n for n, _ in told[1:] if n != last), key=lambda n: (not REPORTS.search(dict(told)[n]), -len(dict(told)[n])))[:min(14, len(told) - int(SPEAKS * count))]
    return {'say': f'{count} 行里有 {len(told)} 行是旁白，人物很少开口。原版的旁白多占四分之一到一半。', 'lines': sorted(some), 'how': '把这几行改成在场的人说的话，写成“人物：台词”，有问有答，一行可以拆成两三行；说出来的事旁白不再讲一遍。'}


def faceless(text, can):
    """The same for a chapter in which nobody shows a feeling, or hardly ever: the lines on which it may well change. `can`: who has more than one picture."""
    lines, felt = heard(text), 0
    for row in text.split('\n'):
        felt += '【表情' in row or 'expression' in studio_script.spoken(studio_script.SIGN.sub('', row).strip(), {})
    count, some = sum(who != CHOICE for _, who, _ in lines), [(n, words, who) for n, who, words in lines if who in can]
    if count < 8 or felt * 20 >= count or not some:
        return None
    strong = lambda words: 2 * bool(re.search('[！!]|[？?].*[？?]|——', words)) + bool(re.search('……|^[（(]|[？?]', words))
    most = max(2, min(8, count // 7))
    return {'say': '人物从头到尾几乎没有写情绪，画面上的表情不会变。' if felt else '没有一句写了人物的情绪，画面上的表情不会变。', 'lines': sorted(n for n, *_ in sorted(some, key=lambda x: -strong(x[1]))[:most]),
            'how': f'从中选情绪改变的 {max(1, most // 2)} 至 {most} 行，在名字后加一个词，如“{some[0][2]}（担心）：……”，台词不变，其余的行不加。'}


def unheld(text):
    """The same for a condition that stands on a row of its own above several lines that are not set in: it holds for the first of them, everybody sees the others.
    [(its row, the rows below it, in words)]"""
    out, rows, at = [], text.split('\n'), 0
    for sign, below in studio_script.loose(played(text)):
        at = next((n for n in range(at, len(rows)) if f'【{sign}】' in rows[n] and studio_script.alone(rows[n])), None)
        if at is None:
            break
        mine = [n for n in range(at + 1, len(rows)) if rows[n].strip() in below][:len(below)]
        out.append((at + 1, [n + 1 for n in mine], f'【{sign}】之后的 {len(below)} 行没有缩进，从第二行起所有玩家都会看到。属于这个条件的每一行前空两格交回，如：[{(mine or [at])[0] + 1}]   {below[0][:12]}……'))
        at += 1
    return out


def plain(text, size=60):
    """What is wrong, for the author: every sentence up to the point where it only says something to a tool, and no more of them than it takes to know."""
    out = ''
    for said in re.findall('(?:“[^”]*”|《[^》]*》|[^。！])+', re.sub(r'(?<=”)1\. ', '', str(text or '').split('修复：')[0])):
        clauses = re.findall('(?:“[^”]*”|《[^》]*》|[^，；])+[，；]?', said.strip())
        cut = next((n for n, x in enumerate(clauses) if TOOLISH.search(re.sub('“[^”]*”|《[^》]*》', '', x))), len(clauses))
        out += ''.join(clauses[:cut]).rstrip('，；') + '。' if cut and len(out) < size else ''
    return out


# ── the requests ──
def rules(author, pid, row, memory=''):
    """What is the same for every chapter. It stands in front, so that a service recognises it and charges little for it."""
    guide = re.sub(r' ?\[\d{4,}(?:[,，、] ?\d+)*\]', '', (assistant_rules._book()['topics'].get('写作规范') or {}).get('text') or '')
    memory = re.sub(r'〔[^〕]*〕|。与作者本条消息冲突时，以本条消息为准', '', memory)
    doc = author._load(pid)[1]
    extras = '、'.join(x for x in EXTRAS if len(author._namesakes(doc, x)) == 1)
    return '\n\n'.join(filter(None, [RULES, memory and '# 作者的规矩（与其他说明不同时，以此为准）\n' + memory, f'# 背景的名称（只用这些；同一地点到了第二天写“{DARK}”）\n' + '、'.join(studio_chapter.scenery(doc)),
                                     '# 人物\n' + '\n\n'.join(studio_chapter.voices(author, pid, row)), (f'路人可以用这些名字说话：{extras}。' if extras else '') + '此外的路人不单独说话，写进旁白：老板头也不抬：“两块五。”', guide]))


def ask_whole(m):
    known, low, high, named = scoring.data(), m['low'], m['high'], '、'.join(f'“{o}”' for o in m['options'])
    scenes = '1 至 2' if high < 26 else '2 至 3' if high < 42 else '3 至 4' if high < 90 else '4 至 6'
    must = named and f'大纲写明的选项一个不少，文字不改：{named}。' + (f'每个选项写到各自的结尾，选项末尾写【结束】，不再汇合；每一支不少于 {ending(m)} 行，末行为旁白。\n' if m['apart'] else
                                                            f"每个选项之后写只有选了它才看得到的事，各支长短不必一样：长的一支 {'8 至 12' if high >= 26 else '4 至 6'} 行，短的可以 {'3 至 6' if high >= 26 else '2 至 3'} 行。\n")
    return (f"{m['text']}\n\n写第 {m['n']} 章。分 {scenes} 场，{'沿任意一种选择从头读到尾，' if named else ''}正文 {low} 至 {high} 行，共约 {low * PER // 50 * 50} 至 {high * PER // 50 * 50} 字。\n{must}"
            f"大纲中的每一件事都写成看得见的场面，不用一句话带过。{END}\n" + FORM.format(moods='、'.join(known['moods']), scenes='、'.join(known['scenes'])))


def ask_scene(n, now, low, last):
    high = round(low * 1.3)
    return ((f'第 {n} 场只有 {now} 行，太短，其余各场不变。' if now else f'第 {n} 场没有写完，其余各场不变。') + '按分场中这一场的三步从头写完整场，写成你来我往的场面：先交代眼前的事，中间有一次误会、迟疑或外来的打断，'
            + (END if last else '末尾引到下一场。') + f'写 {low} 至 {high} 行，约 {low * PER // 10 * 10} 至 {high * PER // 10 * 10} 字，与前后各场接得上。这一场的选项一个不少，文字不改。\n'
            f'只交回这一场：第一行【第 {n} 场】，第二行【背景：地点】，第三行【气氛：情绪／场面】，最后一行【完】。')


def ask_mend(text, faults=(), lost=(), remarks=(), flat=(), plot='', wish=''):
    """Everything that is to be put right, in one request and a dozen points at the most: what cannot be written comes first, then what the outline has and the text has not, what a
    reader stumbles over, and how it reads. The plot stands at the end, sentence by sentence: whoever goes through it finds what is missing better than any count."""
    if wish:
        say = [f'作者看过全文，提出以下意见。按意见修改正文：\n{wish}']
    else:
        say, at = ['正文要改以下几处，最要紧的在前。'], 0
        for head, some in (('写入时无法识别或缺少内容，必须改好：', [f"[{f['line']}] {f['what']}" for f in faults[:8]]), ('大纲里有而正文没有的，在合适的位置补上：', lost[:4]),
                           ('一位没有看过大纲的玩家读完，指出以下几处。逐条对照正文判断，成立的改好，不成立的保留：', [f"[{f['row']}] {f['sort']}：{f['what']}" + (f"。可改为：{f['better']}" if f.get('better') else '') for f in remarks]),
                           ('读起来与原版不同的地方：', [f"{f['say']}\n第 {'、'.join(map(str, f['lines']))} 行：{f['how']}" for f in flat[:4]])):
            some = some[:MOST - 1 - at]
            say += [head + ''.join(f'\n{n}. {one}' for n, one in enumerate(some, at + 1))] if some else []
            at += len(some)
        told = studio_chapter.sentences(plot)[:12]
        say += [f'{at + 1}. 最后把本章的剧情逐句核对一遍，漏写的加在合适的位置，写到了的不再重复：' + ''.join(f'\n（{n}）{one[:80]}' for n, one in enumerate(told, 1))] if told else []
    return '\n\n'.join([*say, f'现在的正文，行号在每行前面：\n{numbered(text)}', BACK])


# ── one run ──
class Hand(studio_author.Author):
    """Writes into the mod as it is on disk, by the outline as it stands in the window: what the author has changed there counts, saved or not."""
    def _side(self, pid, name):
        if name != outlines.TABLE:
            return super()._side(pid, name)
        return save_all.laid(self.store.project(pid), name, studio_author.Author._side(self, pid, name), server)


class Eyes(Hand, outlines._Unsaved, studio_author.Author):
    """The mod as the author sees it, with every line that is not saved yet. It writes nothing."""


class Halt(Stopped):
    """Something else than the stop button ends the run. `why`: in words for its card."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


WORDS = ('text', 'owed', 'ready', 'lost', 'cast')  # what a row holds of a chapter that is not in the mod yet
READY = re.compile(r'\s*(?:确认(?:方案|思路|大纲)|按大纲《|处理按大纲《)')  # sentences of the window
mark = lambda e: zlib.crc32(json.dumps({k: v for k, v in e.items() if k not in outlines.OWN}, sort_keys=True).encode())


class Meanwhile(Exception):
    """The chapter has become something else since its text was asked for: `next` looks what."""


def rest(item):
    """A run nobody is working on any more. What there is of a chapter stays for later, and one that was to be written again is what it was."""
    for r in item['rows']:
        back = r.pop('back', None)
        if r['state'] == 'look':  # it has been in the mod before anybody looked at it
            r['state'] = 'done'
            r.pop('look', None)
        if r['state'] not in ('done', 'gone'):
            r.update(back or {'state': 'wait'})
            for k in ('at', 'of', 'count'):
                r.pop(k, None)
    item['state'] = 'stop' if item.get('again') or any(r['state'] == 'wait' for r in item['rows']) else 'done'


def record(helper, session, turn):
    """What a chapter has changed, {file: rows}, from the record that takes it back; nothing when there is none."""
    path = helper.root / 'undo' / session.id / f'{turn}.json.gz'
    if not turn or not path.is_file():
        return {}
    saved = json.loads(gzip.decompress(path.read_bytes()))
    return changes.known(helper.place(session, saved), saved, helper.api)


def its_outline(author, pid, item):
    """The outline of a run as it is at this moment, None when it was deleted: its number may belong to another one by now."""
    row = outlines.rows(author, pid).get(str(item['outline']))
    return row if row and (row['title'] == item['title'] or {(e['key'], title(e)) for e in row['events']} & {(r['key'], r['title']) for r in item['rows']}) else None


def tie(author, pid, item, key, event):
    """The chapter has this event from now on, should the outline say anything else."""
    row = its_outline(author, pid, item)
    if row and any(e['key'] == key and e.get('link') != event for e in row['events']):
        outlines.put(author, pid, str(item['outline']), row, {**row, 'events': [{**{k: v for k, v in e.items() if k != 'marks'}, 'link': event} if e['key'] == key else e for e in row['events']]})


def choices_of(files, event):
    """{words of a choice: [(its number, the line behind it)]} of a chapter that is gone, from its record."""
    out = {}
    for name, rows in files.items():
        for key, (_, row, *_) in rows.items() if name.endswith('/OptionCfg.json') else ():
            if row and changes.owner(name, key) == event:
                out.setdefault(outlines._bare(row.get('content')), []).append((int(key), next(iter(row.get('talkId') or ()), 0)))
    return out


def size(doc, event):
    return sum(str(k).isdigit() and int(k) // 1000 == event for k in doc['talks'])


def both(files, before):
    """The record of a version, with every row of the one it takes the place of that is the same in both: it belongs to both of them."""
    for name, key, row in [(name, key, row) for name, mine in before.items() for key, row in mine.items()] if files else ():
        files.setdefault(name, {}).setdefault(key, [row, row])
    return files


def lacks(lost, left, stumbles):
    """What a chapter still lacks, as it stands beside it on the card."""
    return [x for x in dict.fromkeys([*lost, *(plain(f['problem']) for f in left), *map(plain, stumbles)]) if x][:5]


def stands_now(item, r, turn, **more):
    """A version has come into the mod. The one it has taken the place of lies `below`, and what was taken back before is of no use any more."""
    for k in (*WORDS, 'mark', 'wish', 'ahead', 'note', 'back', 'open', 'look'):
        r.pop(k, None)
    if turn != r.get('turn'):
        r.update({'below': [*r.get('below', []), r['turn']]} if r.get('turn') else {}, turn=turn)
    r.update(state='done', **more)
    if (item.get('again') or {}).get('key') == r['key']:
        item.pop('again')


def half(helper, session, item):
    """What an attempt has left in the mod that broke off in the middle, because a file was held or the editor was closed, goes: the next one begins with the words of the chapter,
    and what stood there before stands there again. Where the author has worked on it since it stays, as a chapter like any other."""
    store, pid = helper.server.store, session.data['project']
    for r in [r for r in item['rows'] if r.get('open')]:
        turn, written = r['open'], ()
        if session.ledger and session.ledger.turn == turn:
            session.ledger.close()
            session.ledger = None
        files = record(helper, session, turn)
        kept = bool(files) and any(i['k'] == 'changes' and i['turn'] == turn for i in session.data['items'])
        if files:
            with helper.server.location_lock, store.lock, store.catalog_scope():
                project = store.project(pid, writable=True)
                kept = kept or bool(changes.weighed(project, files, helper.api)[1])
                if not kept:
                    written, files = changes.put(store, project, files, helper.api)[0], {}
                    helper._record(session, turn, {})
        if kept:
            event = next((k for k, _ in Counter(changes.owner(changes.LINES, k) for k in files.get(changes.LINES, ())).most_common(1)), r.get('event') or 0)
            tie(author := Hand.around(store), pid, item, r['key'], event)
            helper.settled(session, turn, files, of=item['id'], event=event)
            stands_now(item, r, turn, event=event, lines=size(author._load(pid)[1], event))
        r.pop('open', None)
        if written:
            helper.publish({'t': 'data', 's': session.id, 'project': pid, 'tables': [n.rsplit('/', 1)[-1][:-5] for n in written if n.startswith('Cfgs/')], 'files': list(written)})


def behind(row, doc):
    """{chapter: those it has to wait for, or for a choice in them, that are no events yet}"""
    row, out = outlines.keyed(row), {}
    late = {e['key'] for e in row['events'] if not outlines.stands_for(doc, e)}

    def names(v):
        return [k for x in v for k in names(x)] if isinstance(v, list) else names(v.get('any') or v.get('event')) if isinstance(v, dict) else [v.split('.')[0]] if isinstance(v, str) else []
    for e in row['events']:
        x = outlines.reached(row, e)
        out[e['key']] = late & {*names([x.get('after'), x.get('after_option')]), *names([c[2:] for c in outlines._many(x.get('condition')) if isinstance(c, list) and c[:1] == [3] and c[1:2] and c[1] in (1, 2, 3)])} - {e['key']}
    return out


def heard_before(session, item):
    """What the author has written to whoever made this outline: the last three messages before it was shown for the last time. It holds what no outline has room for."""
    items = session.data['items']
    made = lambda i: i['k'] == 'ask' and i.get('form') == 'outline' and i.get('outline') == item['outline'] or i['k'] == 'tool' and i['name'] == 'propose' and isinstance(i.get('input'), dict) and i['input'].get('kind') == '大纲' \
        and {str(i['input'].get('outline') or '').strip('《》'), str(i['input'].get('title') or '')} & {str(item['outline']), item['title']}
    end = max((n for n, i in enumerate(items[:next((n for n, i in enumerate(items) if i is item), 0)]) if made(i)), default=0)
    words = [str(i.get('text') or '') if i['k'] == 'user' else str(i.get('answer') or '') for i in items[:end] if i['k'] == 'user' or i['k'] == 'ask' and made(i)]  # and what they typed on its card
    out, room = [], 1500
    for said in [w.strip() for w in words if w.strip() and not READY.match(w) and not GO_ON.fullmatch(w)][:-4:-1]:
        out += [said[:room] + '……' * (len(said) > room)] if room > 0 else []
        room -= len(said)
    return '\n\n'.join(out[::-1])


class Run:
    def __init__(self, helper, session, item, keys=None):
        self.a, self.s, self.item, self.keys, self.lock, self.now, self.rows, self.found = helper, session, item, keys, helper.server.location_lock, None, [], {}
        self.author, self.eyes, self.pid, self.at = Hand.around(helper.server.store), Eyes.around(helper.server.store), session.data['project'], str(item['outline'])
        for one in (self.author, self.eyes):  # how long a chapter is, is judged here: no tool asks for more
            one.wish, one.enough = item.get('wish') or '', True
        session.run = item['id']

    def show(self, r=None, **more):
        """The card as it is now, in the window and on disk."""
        with self.s.lock:
            for k in ('at', 'of', 'count') if r and 'state' in more else ():
                r.pop(k, None)
            (self.item if r is None else r).update(more)
            index = next(n for n, i in enumerate(self.s.data['items']) if i is self.item)
            self.a.publish({'s': self.s.id, 'i': index, 'item': json.loads(json.dumps(self.item))})
        self.a.keep(self.s)

    def story(self):
        """(the outline, the mod) as they are at this moment"""
        return its_outline(self.author, self.pid, self.item), self.author._load(self.pid)[1]

    # ── all chapters ──
    def go(self):
        half(self.a, self.s, self.item)
        again = self.item.get('again') or {}
        for r in self.item['rows'] if again else ():
            if r['key'] == again['key'] and r['state'] in ('done', 'gone'):  # its row says what it was, should nothing come of it
                r.update(back={'state': r['state'], 'note': r.get('note') or ''}, state='wait', note='', wish=again['wish'])
        self.show(state='run', why='', left=[])
        try:
            while self.next():
                self.chapter(self.now)
        except Halt as halt:
            self.item['why'] = halt.why
        except Stopped:
            pass
        except AgentError as error:  # settings the game cannot play, or a text the mod does not take
            self.item['why'] = (f"第 {self.now['n']} 章“{self.now['title']}”未能写入：" if self.now else '') + (plain(in_words(error.message.removeprefix('未能写入：'))) or '设置无法识别。在大纲中核对该章的触发条件与前置。')
            (self.now or {})['fault'] = error.message
        finally:
            rest(self.item)
            self.s.driver = None
            if not self.s.deleted:
                self.close()
                self.show()

    def stands(self, r, e, doc):
        """What has become of a chapter that is to be written: 'none' when the outline does not have it any more, 'theirs' when the author has written it, 'busy' when the window
        has something of its event that is not saved yet, '' when nothing is in the way: there is no event, or none with a word in it, or the version this one takes the place of."""
        if not e:
            return 'none'
        event, typed = outlines.voiced(doc, e), self.author._typed(doc, int(e.get('link') or 0))
        if event and event == r.get('event') and r.get('turn'):
            return 'busy' if typed else ''
        return 'theirs' if event or any(key == 'talks' and str((row or {}).get('content') or '').strip() for (key, _), row in typed.items()) else 'busy' if typed else ''

    def next(self):
        """The chapter that is written next: the first one that has everything it waits for, as outline and mod are at this moment."""
        self.now, until = None, time.monotonic() + UNSAVED
        while True:
            if self.s.stopping:
                raise Stopped
            waits = [r for r in self.item['rows'] if r['state'] not in ('done', 'gone') and (not self.keys or r['key'] in self.keys)]
            if not waits:
                return None
            if self.s.data['mode'] == 'read':
                raise Halt('当前为“仅讨论”，编写已停止。')
            if self.allowance() <= LOW:
                raise Halt(f'剩余额度不足 {LOW}%，编写已停止。')
            now, why = self.choose(waits)
            if not why:
                self.now = now
                return now
            if time.monotonic() > until:
                raise Halt(why)
            time.sleep(.5)  # while chapters are written the window saves what the author does as soon as they pause

    def choose(self, waits):
        """(the next of these chapters, what is in the way of it and passes as soon as the window has saved)"""
        with self.lock:
            row, doc = self.story()
        if not row or row['state'] != outlines.AGREED:
            raise Halt('大纲已改回草稿，编写已停止。' if row else '大纲已删除，编写已停止。')
        there, busy = {e['key']: (n, e) for n, e in enumerate(row['events'], 1)}, set()
        for r in waits:
            n, e = there.get(r['key']) or (r['n'], None)
            what = self.stands(r, e, doc)
            if what == 'none' and r.get('back'):
                self.item.pop('again', None)  # nothing to go on with
                raise Halt(f'“{r["title"]}”已不在大纲中，重写已停止。')
            if what == 'theirs':  # it is no version of this run's
                for k in ('turn', 'below', 'look'):
                    r.pop(k, None)
            if what in ('none', 'theirs'):
                self.over(r, state='gone' if what == 'none' else 'done', note=NOT_THERE if what == 'none' else BY_HAND, **({'event': int(e['link']), 'title': title(e)} if e else {}))
            else:
                r.update(n=n, title=title(e))
                busy |= {r['key']} if what else set()
        waits, first = [r for r in waits if r['state'] not in ('done', 'gone')], behind(row, doc)
        now = next((r for r in waits if not first[r['key']]), None)
        gone = next((there[k][1] for r in waits for k in sorted(first[r['key']] - {x['key'] for x in waits})), None)
        if gone and not now:  # taken back since, or begun by hand and not saved
            if self.author._typed(doc, int(gone.get('link') or 0)):
                return None, f'“{title(gone)}”是前置章，尚未保存。保存后再继续编写。'
            raise Halt(f'“{title(gone)}”是前置章，尚未编写。编写该章后再继续。')
        now = now or next(iter(waits), None)
        return now, f'“{now["title"]}”的事件有未保存的修改，编写已停止。保存后再继续。' if now and now['key'] in busy else ''

    def over(self, r, **more):
        """Nothing more is to be done about a chapter."""
        r.pop('back', None)
        if (self.item.get('again') or {}).get('key') == r['key']:
            self.item.pop('again')
        self.show(r, **more)

    def allowance(self):
        """Percent that are left to the author as far as the service tells, the least of what counts for this model. Some only tell while they are at work."""
        model, rows = str(self.s.data['model'] or 'gemini').lower(), self.a.quota(self.s.data['link'])['rows'] or self.rows
        family = lambda name: re.findall('gemini|claude|gpt|opus|sonnet', name.lower())
        return min((x['left'] for x in rows if 'left' in x and (not family(x['name']) or any(w in model for w in family(x['name'])))), default=100)

    # ── one chapter ──
    def chapter(self, r):
        r.pop('fault', None)
        self.show(r, state='try' if r.get('text') else 'write')  # the first look at everything takes a few seconds
        with self.lock:
            row, doc = self.story()
            e = next((e for e in (row or {'events': ()})['events'] if e['key'] == r['key']), None)
            if not e:
                return
            wish = '\n'.join(filter(None, [self.item['wish'], r.get('wish')]))
            self.eyes.run = 1 if r.get('wish') else len(self.item['rows'])  # “总共 120 句” is said about all of them
            m = self.named(studio_chapter.material(self.eyes, self.pid, self.at, r['key'], wish, heard_before(self.s, self.item)), doc)
            told = rules(self.eyes, self.pid, row, self.a.memory.told(self.pid))
        if r.get('mark') != mark(e):  # what there is of it was written for other settings
            for k in WORDS:
                r.pop(k, None)
            r['mark'] = mark(e)
        self.writer, self.fresh, self.sound = Talk(self.a, self.s, told, 'writer'), True, None
        try:
            self.write(r, m)
            if not r.get('ready'):
                self.mend(r, m)
            self.agree(r, m)
        finally:
            self.writer.close()
            self.rows = (self.a.quotas.get(self.s.data['link']) or (0, self.rows))[1]
        if self.s.stopping:
            raise Stopped
        self.put(r, m)  # a second or two that nothing interrupts

    def names(self, *tables):
        """{name: how many there are of it}"""
        return Counter(bench_api.label(r) for t in tables for r in self.author._rows(self.pid, t).values())

    def named(self, m, doc):
        """The material of a chapter with the names its gains can speak of, and the people its plot is about. Goods that share their name with others only have a number."""
        who, plot = m['chapter'].get('who'), str(m['chapter'].get('plot') or '')
        own = [str(p.get('name') or '') for k, p in doc['persons'].items() if self.author._own(doc, 'persons', k)]
        cast = sorted({n for n in (*m.get('cast', ()), *own, *assistant_rules.people_in(plot)) if len(n) > 1 and n in plot and n not in ('主角', '旁白', '白雨')}, key=lambda n: (-len(n), n))
        return {**m, 'who': '' if who in NOTHING else self.author._person_name(doc, self.author._speaker(doc, who)), 'people': self.names('PersonCfg'), 'attrs': [x for x in self.names('PersonAttrCfg') if x and '（' not in x],
                'goods': [x for x, n in self.names(*GOODS_OF).items() if n == 1], 'cast': [n for k, n in enumerate(cast) if not any(n in longer for longer in cast[:k])]}

    def say(self, m, text, now=''):
        """One request to the writer. A conversation that begins in the middle of a chapter is given first what the chapter takes and what there is of it."""
        text, self.fresh = '\n\n'.join(filter(None, [self.fresh and m['text'], self.fresh and now and f'已有的正文：\n{now}', text])), False
        return self.writer.say(text)

    def write(self, r, m):
        if not r.get('text'):
            self.fresh = False
            answer = self.writer.say(ask_whole(m))
            found, owed = handed(answer)
            if not found:
                raise links.LinkError('模型没有按要求的格式返回正文，请重试或更换模型。')
            if '【完】' in answer and long(joined(found)) >= m['low']:
                owed = []  # a scene that was announced and stands there without its mark: asked for again it would be written twice
            self.show(r, text=joined(found), owed=owed, cast=planned(answer))
        found, asked = parts(r['text']), set()
        while not r.get('ready'):
            owed, last = [n for n in r.get('owed') or [] if n not in asked], max([*found, *(r.get('owed') or [])])
            each = max(6, round(m['low'] / max(len(found), last)))
            short = [] if long(r['text']) >= m['least'] else sorted((n for n in found if n not in asked and long(found[n]) < each), key=lambda n: long(found[n]))
            if not owed and not short:
                break
            n = [*owed, *short][0]
            asked.add(n)
            self.show(r, state='write', at=n, of=last)
            got = handed(self.say(m, ask_scene(n, 0 if owed else long(found[n]), each, n == last), r['text']))[0]
            new, old = got.get(n) or next(iter(got.values()), ''), found.get(n, '')
            if new and (owed or long(new) > long(old)) and not offered(old) - offered(new):
                found[n] = new
            self.show(r, text=joined(found), owed=[x for x in owed if x != n])

    def mend(self, r, m):
        """What can be counted, what the tools would refuse, what the outline has and the text has not, and what somebody stumbles over who has never seen the outline: all of it in
        one request."""
        self.show(r, state='try', text=tidy(r['text'], m))
        with self.lock:
            (faults, clean, _), doc = self.checked(r, m), self.story()[1]
            can = {who for who in {who for _, who, _ in heard(clean)} - {'', CHOICE} if self.faces(doc, who) > 1}
        if not any(f['sign'] for f in faults):  # the same text, with pictures that exist
            r['text'] = clean
        lines = heard(r['text'])
        silent = narrated(lines)
        flat = [{**f, 'lines': [n for k in f['rows'] for n in [lines[k][0]] if n not in (silent or {'lines': ()})['lines']]} for f in studio_chapter.prose([row[1:] for row in lines], fresh=True) if f['sign'] != '旁白比例']
        flat = [*filter(None, [silent]), *(f for f in flat if f['lines'])][:3] + [*filter(None, [faceless(r['text'], can)])]
        if m['high'] >= assistant_reader.LEAST:
            self.show(r, state='read')
        remarks, lost, loose = assistant_reader.read(self.a, self.s, r['text'], m['before']) if m['high'] >= assistant_reader.LEAST else [], absent(r['text'], m), unheld(r['text'])
        unread = [f['line'] for f in faults]  # what can be read keeps its gains
        faults += [{'line': n, 'what': say} for n, say in sorted([(n, say) for n, _, say in loose] + leaps(r['text']))]
        if faults or flat or remarks or lost:
            self.show(r, state='mend', count=len({*(f['line'] for f in faults), *(f['row'] for f in remarks), *(n for f in flat for n in f['lines'])}) + len(lost))
            self.change(r, m, ask_mend(r['text'], faults, lost, remarks, flat, m['chapter'].get('plot')), unread, [n for _, rows, _ in loose for n in rows])
        self.show(r, ready=True)

    def faces(self, doc, name):
        """How many pictures somebody has. The mod's own people mostly have the one."""
        try:
            return len(self.author._faces(doc, self.author._speaker(doc, name))[0])
        except AgentError:
            return 0

    def change(self, r, m, request, refused=(), inside=()):
        """The writer has the last word. What still cannot be read is left out then, its words stay."""
        text = tidy(mended(r['text'], self.say(m, request), m['options'], refused, inside), m)
        with self.lock:
            faults, text, _ = self.checked({**r, 'text': text}, m)
        self.show(r, text=text, lost=[*r.get('lost', []), *(f['say'] for f in faults if f['sign'])])

    # ── can it be written ──
    def checked(self, r, m):
        """(faults, the script without the signs nobody can read, its lines as the tools take them or None). Every fault at once: what is refused is taken out of
        a copy and the rest tried again. A picture nobody has is replaced by the nearest one. A fault: {line, sign, what (for the writer), say (for the author)}."""
        rows, lines, faults, doc = r['text'].split('\n'), None, [], self.story()[1]
        while lines is None and len(faults) < 16:
            try:
                lines = studio_script.read(played('\n'.join(rows)))
                studio_chapter.tried(self.author, self.pid, m['shelf'], m['chapter'], lines)
            except AgentError as error:
                lines, place = None, re.search('背景“([^”]+)”', error.message)
                near = studio_craft._scenery(doc, place[1])[:1] if place else ()
                if near and any(f'【背景：{place[1]}】' in x for x in rows):  # by its name, or by its number when several have that name
                    rows = [x.replace(f'【背景：{place[1]}】', f'【背景：{near[0][near[0][1] != place[1]]}】') for x in rows]
                    continue
                at, sign, rows = without(rows, error.message)
                at = next((n for n, x in enumerate(r['text'].split('\n'), 1) if sign and sign in x), at)
                known = not sign or sign.startswith('【')  # else it is somebody nobody knows
                faults.append({'line': at or 1, 'sign': sign, 'what': in_words(error.message) + ('' if known else f'改由已有的人物来说，或写进旁白，例如：{sign}说：“……”'), 'say': f'有一处设置无法识别，已略去：{sign}' if known else f'“{sign}”不是已有人物，其台词已改为旁白。'})
                if not sign:
                    break
        clean, last = '\n'.join(rows), next((n for n, who, _ in reversed(heard(r['text'])) if who != CHOICE), 1)
        spot = lambda choice: next((n for n, row in enumerate(r['text'].split('\n'), 1) if choice and option(row) == outlines._bare(choice)), last)
        lacks = [{'line': spot(choice), 'sign': '', 'say': say, 'what': say + how} for choice, say, how in lacking(clean, m, lines)]
        self.sound = (lacks, clean, lines) if lines else None  # as it is, it need not be tried a second time
        return [*faults, *lacks], clean, lines

    # ── the author, when every change is to be confirmed ──
    def agree(self, r, m):
        while self.s.data['mode'] == 'ask':
            self.show(r, state='ask')
            answer = self.a.ask(self.s, {'title': f"写入第 {m['n']} 章“{m['title']}”", 'detail': r['text'], 'room': 60000, 'options': [{'id': 'allow', 'label': '写入'}, {'id': 'deny', 'label': '停止编写'}], 'free': True})
            if not answer and not self.s.stopping:
                raise Halt(f"第 {m['n']} 章“{m['title']}”未获确认，编写已停止。")
            if answer in ('', 'deny') or NO_MORE.fullmatch(answer):
                raise Stopped
            if answer == 'allow' or GO_ON.fullmatch(answer):  # the same in words; anything else is a wish
                return
            self.show(r, state='mend')
            self.change(r, m, ask_mend(r['text'], wish=answer))
        if self.s.data['mode'] == 'read':
            raise Halt('当前为“仅讨论”，编写已停止。')

    # ── into the mod ──
    @contextmanager
    def row(self, name, title, given):
        """One operation of the run in the conversation, for as long as it goes on: its row, and the picture in the work view. What is put into the list is its answer."""
        ident, answer = uuid.uuid4().hex, []
        event = lambda status, result='': self.a._emit(self.s, {'t': 'tool', 'id': ident, 'name': name, 'ours': True, 'title': title, 'input': given, 'status': status, 'result': result})
        event('run')
        try:
            yield answer
        except BaseException as error:
            event('bad', str(getattr(error, 'message', '')))
            raise
        event('ok', ''.join(answer))

    def tool(self, name, label, given, run):
        """One of the editor's own tools with everything that belongs to a write: the lock, the record, the row in the card."""
        spec = next(t for t in studio_mcp.TOOLS if t['name'] == name)
        with self.row(name, label or spec['title'], given):
            return self.a.carry_out(self.s, spec, studio_mcp.persistent(run))

    def place(self, r):
        """The last look before a chapter is written, minutes after its text was asked for or half an hour later when the author was asked: (the chapter, the mod). Everything that has
        come in between is for `next`."""
        row, doc = self.story()
        e = next((e for e in (row or {'events': ()})['events'] if e['key'] == r['key']), None)
        if self.stands(r, e, doc):
            raise Meanwhile
        return e, doc

    def put(self, r, m):
        """The chapter becomes an event and is staged, in a record of its own. What a version before it had, its number and those of its choices, is its own as well: whatever waits
        for one of them goes on doing so. The name of the record is on disk before anything is written, and a chapter that cannot be written whole is not written."""
        with self.lock:
            faults, clean, lines = self.sound if self.sound and self.sound[1] == r['text'] else self.checked(r, m)
            try:
                e = self.place(r)[0]
            except Meanwhile:
                return
        if lines is None:
            r.pop('ready', None)  # the next attempt asks for it once more
            raise AgentError(faults[-1]['what'])
        short, given, steps = long(clean) < m['least'], {'events': [{'key': r['key'], 'title': m['title']}]}, iter([('create_events', '')])
        self.show(r, state='put', text=clean, open=self.a._ledger(self.s), lost=[*r.get('lost', []), *(f['say'] for f in faults), *([f"篇幅偏短：一次可看到 {long(clean)} 句，目标为 {m['low']} 至 {m['high']} 句。"] if short else []),
                                                                             *(['编写期间大纲有修改，正文按修改前的内容写成。'] if r.get('mark') != mark(e) else [])])

        before = {}

        def write(run):
            """The first step of all, in one lock with the last look."""
            e, doc = self.place(r)
            event = int(e.get('link') or 0)
            self.author.over = {r['key']: event} if outlines.voiced(doc, e) else {}
            self.author.choices = {event: choices_of(record(self.a, self.s, (r.get('ahead') or [''])[-1]), event)} if event else {}
            self.s.ledger.anew = {event} - {0}
            before.update(changes.block(self.a.server.store.project(self.pid), event, self.a.api) if event else {})
            return run()

        def step(run):
            name, label = next(steps, ('suggest_staging', STAGING))
            return self.tool(name, label, given if not label else {'event': run.event}, run if label else lambda: write(run))
        try:
            made = studio_finish.create(self.author, self.pid, [{**given['events'][0], 'lines': self.peopled(r, m, lines)}], m['shelf'] or None, step)
        except Exception as error:
            half(self.a, self.s, self.item)
            if isinstance(error, Meanwhile):
                return
            raise
        event, ledger, lost, wishes = made['events'][0]['id'], self.s.ledger, r['lost'], (m['chapter'].get('staging'), self.item['wish'], r.get('wish'))
        changed = bool(both(ledger.files, before))
        self.a._settle(self.s, of=self.item['id'], event=event)
        self.done(r, event, lost, made['left'].get(event) or [], made['stumbles'].get(event) or [])
        if changed and self.worth(r):
            self.look(r, ledger, before, lost, wishes)
        else:
            self.show()

    def peopled(self, r, m, lines):
        """The lines with `there` on the first one of every scene: who is in it by the plan of the writer. Whoever is there and never says a word stands in it all the same."""
        flat, at, sizes = self.author._flat(lines), 0, {n: sum(who != CHOICE for _, who, _ in heard(text)) for n, text in sorted(parts(r['text']).items())}
        if sum(sizes.values()) != len(flat):
            return lines
        for n, size in sizes.items():
            names = [w for name in (r.get('cast') or {}).get(str(n), ()) for w in ([name] if name in m['people'] else [x for x in re.split('[和与及]', name) if x in m['people']] or [name])]
            flat[at].update({'there': names} if names and size else {})
            at += size
        return lines

    def done(self, r, event, lost, left, stumbles):
        self.found[event] = left, stumbles
        with self.lock:
            doc = self.story()[1]
        assistant_reader.known(self.s, event, studio_script.told(self.author, doc, event)[0])  # it has been read: nobody need go through the same words once more
        left, card = lacks(lost, left, stumbles), next((i for i in self.s.data['items'] if i['k'] == 'changes' and i['turn'] == r['open']), None)
        if card:
            card['left'] = left  # should it be taken back and come again
        stands_now(self.item, r, r['open'] if card else r.get('turn') or '', event=event, lines=size(doc, event), left=left)  # there is no card when word for word the same stood there before
        self.a.keep(self.s)

    # ── the look at it ──
    def worth(self, r):
        """Whether somebody goes over the chapter that has just been written."""
        return bool(self.a.settings()['look'] and self.s.data['mode'] != 'read' and not self.s.stopping and r['lines'] >= LOOKS and self.allowance() > LOW)

    def look(self, r, ledger, before, lost, wishes):
        """Somebody who sees the stage puts right how the chapter is staged. It is complete already, see above: its record is only opened once more, and what comes of the look is
        written like the chapter itself. Whatever goes wrong ends here, only a stop does not."""
        event, keep, found, missed = r['event'], ledger.keep, None, False

        def goes_on(words):
            if self.s.stopping or self.s.deleted or self.s.data['mode'] == 'read':  # also right before it is written
                raise Stopped
        ledger.keep = lambda files, step=None: keep(both(files, before), step)
        ledger.closed, self.s.ledger = False, ledger
        try:
            import assistant_eyes
            self.show(r, state='look', look={'saw': assistant_eyes.sees(self.a, self.s)})  # the first the window hears of the chapter being there: its row goes on being busy
            with self.row(assistant_tools.DIRECT['name'], assistant_tools.DIRECT['title'], {'event': event}) as answer:
                found = assistant_eyes.look(self.a, self.s, self.author, self.pid, event, show=goes_on, fresh=True, **assistant_tools.on_stage(self.a, self.pid, *wishes))
                answer.append(json.dumps(assistant_tools.directed(event, found), ensure_ascii=False))
        except Stopped:
            if self.s.stopping or self.s.deleted:
                raise
        except Exception as error:
            missed = True
            if not isinstance(error, links.LinkError):  # what a service says has been kept already
                self.a.server.error_logs.write(error, operation='AI 助手：核对画面')
        finally:
            ledger.close()
            self.s.ledger = None
            self.rows = (self.a.quotas.get(self.s.data['link']) or (0, self.rows))[1]
            r.pop('look', None)
            if not found:
                self.show(r, state='done', **({'look': {'missed': True}} if missed else {}))
        if found:
            self.looked(r, ledger, lost, found)

    def looked(self, r, ledger, lost, found):
        """What has come of the look: in the record and its card, and beside the chapter. What it has put right is not left to be done any more."""
        event, (left, stumbles) = r['event'], self.found[r['event']]
        try:
            left, stumbles = self.still(event, left, stumbles) if found['done'] else (left, stumbles)
        except Exception as error:  # it is written: whatever goes wrong while the rest of it is counted is no reason to say otherwise
            self.a.server.error_logs.write(error, operation='AI 助手：核对画面')
        self.found[event] = left, [*stumbles, *found['left']]
        more = {'left': lacks(lost, *self.found[event]), **({'look': {'count': len(found['done']), 'said': found['done'][:assistant_tools.SHOWS], 'saw': found['saw']}} if found['done'] else {})}
        self.s.ledger = ledger
        self.a._settle(self.s, of=self.item['id'], event=event, **more)
        self.show(r, state='done', **more)

    def still(self, event, left, stumbles):
        """What was left of a chapter and is not settled by the look at it."""
        with self.lock:
            there = {(f['where'], f['problem']) for f in studio_craft.review(self.author, self.pid, event=event).get('problems') or ()} if left else ()
            met = {x for way in studio_finish.rehearsed(self.author, self.pid, event)[0] for x in way['problems']} if stumbles else ()
        return [f for f in left if f['where'] == '演出' or (f['where'], f['problem']) in there], [x for x in stumbles if x in met]

    # ── what is left to be done ──
    def close(self):
        """What the chapters still lack: plain sentences for the author on the card, the words of the tools for the assistant with the author's next message."""
        rows, todo, self.author.enough = {r['key']: r for r in self.item['rows'] if r['state'] == 'done' and r.get('lines')}, [], False
        try:
            with self.lock:
                row, doc = self.story()
                there = [(outlines.written(doc, e), title(e), e) for e in (row or {'events': []})['events'] if outlines.written(doc, e)]
                mine = [event for event, _, e in there if e['key'] in rows]
                if mine:
                    left, stumbles = ({e: self.found.get(e, ((), ()))[k] for e in mine} for k in (0, 1))
                    todo = (studio_craft.unfinished(self.author, self.pid, doc, mine, self.item['title'], left=left, stumbles=stumbles).get('unfinished') or []) + self.elsewhere([e for event, _, e in there if event in mine], rows)
                    todo += [f"{f['say']} 修复：{f['how']}" for f in studio_chapter.across([(event, name, studio_chapter.heard(self.author, doc, event)[0]) for event, name, _ in there]) if set(f['events']) & set(mine)]
        except Exception as error:  # the chapters are written: whatever goes wrong while looking at them is no reason to say otherwise
            self.a.server.error_logs.write(error, operation='AI 助手：整理待处理事项')
        beside = [x for r in rows.values() for x in r.get('left') or []]  # what is said beside its chapter need not be said below them all
        self.item.update(left=[x for x in dict.fromkeys(map(plain, todo)) if x and not x.startswith('篇幅') and not any(y in x for y in beside)][:8], todo=todo)
        tell(self.s, self.item)

    def elsewhere(self, chapters, rows):
        """What the outline wants beside a chapter and its text cannot hold: messages, posts and goods nobody has made yet."""
        out, project, goods = [], self.author.store.project(self.pid), self.names(*GOODS_OF)
        doc = self.story()[1]
        waits = {t: json.dumps([v for r in self.author.store.editing_rows(project, t).values() if isinstance(r, dict) for v in r.values() if isinstance(v, list)]) for t in ('PhoneMsgCfg', 'KZoneContentCfg')}
        for e in chapters:
            said, event = [x.strip() for k in ('gains', 'staging', 'note') for x in re.split('[。；;\n]', str(e.get(k) or ''))], rows[e['key']]['event']
            for name, words, table, tool in (('短信', studio_craft.SMS, 'PhoneMsgCfg', 'save_messages'), ('企鹅动态', studio_craft.POST, 'KZoneContentCfg', 'save_post')):
                wish = next((x for x in said if words.search(x)), '')
                if wish and str(event) not in waits[table]:
                    out.append(f'“{title(e)}”：大纲要求的{name}尚未制作：“{wish}”。 修复：{tool}，condition 写 [[3, 1, {event}]]。')
            for x in GOODS.finditer(gifts(str(e.get('gains') or ''), self.named({'chapter': e}, doc))[1]):
                if re.search('物品|道具|书籍|[“「《×]', x[0]):  # “得到他的认可” is nothing one can hold
                    out.append(f'“{title(e)}”：大纲要求的物品“{x[1]}”' + ('有多个同名内容，尚未给出。 修复：用 find 查到编号' if x[1] in goods else '尚未制作。 修复：用 save_records 新建') + '，再用 edit_line 在得到它的那一句写 effect。')
        return out


def told(item):
    """A run in the words of the tools, for the model of the conversation: it was not there when the chapters were written."""
    some = lambda state, note='': '、'.join(f"“{r['title']}”" + (f"（{r['event']}）" if state == 'done' else '') for r in item['rows'] if r['state'] == state and (r.get('note') or '') == note)
    todo = [f"“{r['title']}”（{r['event']}）：{x}" for r in item['rows'] if r['state'] == 'done' for x in r.get('left') or [] if not any(x in more for more in item.get('todo') or [])] + [f"“{r['title']}”未能写入：{r['fault']}" for r in item['rows'] if r.get('fault')] + (item.get('todo') or [])
    again = next((f"“{r['title']}”" for r in item['rows'] if r['key'] == (item.get('again') or {}).get('key')), '')
    return ''.join([f"编辑器按大纲《{item['title']}》编写剧情。", *(f'{label}：{found}。' for label, found in (('已写好', some('done')), ('已由作者编写', some('done', BY_HAND)), ('已由作者撤回', some('gone', TAKEN_BACK)), ('尚未编写', some('wait')), ('重写未完成，原有内容不变', again)) if found),
                    '各章的演出已逐句调整过，不必重新编排。' if any(r['state'] == 'done' and (r.get('look') or {}).get('count') for r in item['rows']) else '',
                    '作者提出修改时，先用 get_event 读取最新内容。' if some('done') else '', '待处理：\n- ' + '\n- '.join(todo).replace('\n\n', '\n')[:4000] if todo else ''])


def tell(session, item):
    """The next message brings it along. What is newer takes the place of what was said of the same outline before."""
    text = told(item)
    session.data['told'] = '\n\n'.join([*(x for x in (session.data.get('told') or '').split('\n\n') if x and x.partition('》')[0] != text.partition('》')[0]), text])


# ── who may start a run ──
def _outlines(helper, session):
    author = Hand.around(helper.server.store)
    return author, outlines.rows(author, session.data['project']) if session.data['project'] else {}


def _allowed(session):
    if not session.data['project']:
        raise AgentError('编辑器中没有打开模组。')
    if session.data['mode'] == 'read':
        raise AgentError('当前为“仅讨论”，不能写入模组。切换修改方式后再开始编写。', code='not_allowed')


def _agreed(row):
    if row.get('next') or row['state'] != outlines.AGREED:
        raise AgentError('大纲有修改等待确认。采用或不采用后再开始编写。' if row.get('next') else '大纲尚未确认。确认后再开始编写。', code='not_agreed')


def _told(e):
    if not str(e.get('plot') or '').strip():
        raise AgentError(f'“{title(e)}”尚未填写剧情。请在大纲中填写后再编写。')


def elsewhere(helper, session, at):
    """Two conversations that write by one outline would write every chapter twice."""
    for s in [s for s in [*helper.sessions.values()] if s is not session and not s.deleted and s.data['project'] == session.data['project']]:
        order, runs = s.data.get('write') or {}, {i['id']: i['outline'] for i in s.data['items'] if i['k'] == 'write'}
        if int(at) in (order.get('outline'), runs.get(order.get('run')), runs.get(s.run)):
            raise AgentError(f'这份大纲正在对话“{s.data["title"] or "新对话"}”中编写。编写结束或停止后再开始。', code='busy')


def begin(helper, session, outline, keys=None, wish='', sure=False):
    """Puts down which chapters are to be written, or says why they cannot be. They are written as soon as the answer is over. A model that asks for one chapter after the other
    in one answer means all of them, each with the wish it was asked for with. `sure`: the author has asked for exactly this on the outline page, and so agrees to a draft."""
    _allowed(session)
    with helper.server.location_lock:
        author, found = _outlines(helper, session)
        doc, at, before = author._writable(session.data['project'])[1], outlines.pick(found, outline), session.data.get('write') or {}
        if at is None:
            raise AgentError('请选择要编写的大纲。')
        row, names = found[at], [str(k).strip() for k in keys or []]
        if before.get('outline') not in (None, int(at)):
            raise AgentError(f"《{(found.get(str(before['outline'])) or {}).get('title') or '另一份大纲'}》已排在本次回复之后编写，一次编写一份大纲。写完后再编写《{row['title']}》。", code='busy')
        draft = sure and row['state'] != outlines.AGREED and not row.get('next')
        if not draft:
            _agreed(row)
        elsewhere(helper, session, at)
        def meant(k):  # a chapter by its key, its title, “第一章” or “1”, in this order: keys can be numbers as well
            x = re.fullmatch(r'第?\s*(\d+|[一二三四五六七八九十])\s*章?', k)
            return next((e['key'] for by in (lambda n, e: e['key'] == k, lambda n, e: e.get('title') == k, lambda n, e: x and str(n) == str(NUMBER.get(x[1], x[1]))) for n, e in enumerate(row['events'], 1) if by(n, e)), None)
        chosen = {k: meant(k) for k in names}
        lost = next((k for k, key in chosen.items() if key is None), None)
        if lost:
            raise AgentError(f'大纲中没有“{lost}”这一章。本大纲的章：' + '、'.join(f'第 {n} 章“{title(e)}”' for n, e in enumerate(row['events'], 1)) + '。')
        own = [e for e in row['events'] if e.get('original') in outlines.EMPTY and (not names or e['key'] in chosen.values())]
        mine, first = [e['key'] for e in own if not outlines.voiced(doc, e)], behind(row, doc)
        if not mine:
            raise AgentError('所选章节均已写成事件。' if own else '改写原版剧情的章节由助手在对话中完成。')
        rows = [e for e in row['events'] if e['key'] in {*mine, *before.get('keys', ())}]
        coming = {e['key'] for e in rows}
        missing = next((e for e in row['events'] if e['key'] in set().union(*map(first.get, coming)) - coming), None)
        if missing:
            raise AgentError(f'“{title(missing)}”是前置章，尚未编写。请一并编写。')
        for e in rows:
            _told(e)
        wish = str(wish or '').strip()[:2000]
        wishes = {**(before.get('wishes') or dict.fromkeys(before.get('keys', ()), before.get('wish')))}
        wishes.update({k: '\n'.join(dict.fromkeys(filter(None, (wishes.get(k), wish)))) for k in mine})
        alike = len({*wishes.values()}) == 1
        if draft:
            assistant_story._confirm(helper, session, at, row)
        session.data['write'] = {'outline': int(at), 'keys': [e['key'] for e in rows], 'wish': wishes[mine[0]] if alike else '', **({} if alike else {'wishes': wishes})}


BY = re.compile(r'\s*按大纲《(.+?)》编写(?:第\s*([\d\s、，,至到~～—–-]+?)\s*章|尚未写成的章节)(.*)', re.S)
YES = re.compile(r'\s*确认大纲《(.+?)》，开始编写()(.*)', re.S)


def order(helper, session, text):
    """The ready-made sentences of the window. Words behind them are a wish for this run: “按大纲《…》编写第 3 章“停刊”。结尾轻松一些。” Any other message is for the assistant."""
    by = BY.fullmatch(text) or YES.fullmatch(text)
    row = next((r for r in _outlines(helper, session)[1].values() if r['title'] == by[1]), None) if by else None
    if not row:
        return False
    numbers = {n for part in re.split('[、，,]', by[2] or '') for ends in [[int(n) for n in re.findall(r'\d+', part)]] if ends for n in range(ends[0], ends[-1] + 1)}
    chosen, wish = [e for n, e in enumerate(row['events'], 1) if n in numbers or not numbers], by[3]
    if chosen and all(e.get('original') not in outlines.EMPTY for e in chosen):  # the original's own dialogue is changed in the conversation
        return False
    for e in chosen if numbers else ():
        wish = wish.removeprefix(f'“{e.get("title") or "未命名"}”')
    begin(helper, session, by[1], [e['key'] for e in chosen] if numbers else None, wish.strip(' 。.\n'), True)
    return True


def sentence(helper, given):
    """The same in words, for a run that was started with a button: the conversation shows what the author has asked for."""
    session = helper.session(given['id']) if given.get('id') else type('New', (), {'data': {'project': given.get('project')}})
    row = _outlines(helper, session)[1].get(str(given.get('outline'))) or {'title': '', 'events': []}
    numbers = '、'.join(str(n) for n, e in enumerate(row['events'], 1) if e['key'] in (given.get('keys') or ()))
    return f"按大纲《{row['title']}》编写" + (f'第 {numbers} 章。' if numbers else '尚未写成的章节。') + str(given.get('wish') or '')


def _run(session, ident=None):
    found = [i for i in session.data['items'] if i['k'] == 'write' and ident in (None, i['id'])]
    if not found:
        raise AgentError('该次编写的记录已不存在。')
    return found[-1]


def onward(helper, session, ident=None):
    """Go on with a run that was stopped."""
    _allowed(session)
    item = _run(session, ident)
    if not item.get('again') and not any(r['state'] == 'wait' for r in item['rows']):
        raise AgentError('所选章节均已写成事件。')
    with helper.server.location_lock:
        elsewhere(helper, session, item['outline'])
        session.data['write'] = {'run': item['id']}


def again(helper, session, ident, key, wish=''):
    """One chapter is to be written once more. What stands in the mod stays until the new version takes its place, and 撤回本章 leads back to it, with everything the author has
    changed in it."""
    _allowed(session)
    item = _run(session, ident)
    r = next((r for r in item['rows'] if r['key'] == key and (r.get('turn') or r.get('ahead'))), None)
    if not r:
        raise AgentError('该章的修改记录已不存在，无法重写。')
    with helper.server.location_lock:
        author = Hand.around(helper.server.store)
        row, doc = its_outline(author, session.data['project'], item), author._writable(session.data['project'])[1]
        if not row:
            raise AgentError('大纲已删除，无法重写。')
        _agreed(row)
        e = next((e for e in row['events'] if e['key'] == key), None)
        if not e:
            raise AgentError(f"“{r['title']}”已不在大纲中，无法重写。")
        _told(e)
        if outlines.voiced(doc, e) not in (0, r.get('turn') and r['event']):
            raise AgentError(f'“{title(e)}”已有新的内容，未重写。需要重写时，先在剧本中删除该事件。')
        elsewhere(helper, session, item['outline'])
        for x in item['rows']:  # what another attempt has left
            for k in WORDS if x['key'] in (key, (item.get('again') or {}).get('key')) else ():
                x.pop(k, None)
        item.update(state='stop', again={'key': key, 'wish': str(wish or '').strip()[:2000]})
        session.data['write'] = {'run': item['id'], 'keys': [key]}


def run(helper, session):
    """Carries out what was ordered. Called when the answer is over, in its thread."""
    asked = session.data.get('write') or {}
    if asked.get('run'):
        item = _run(session, asked['run'])
    elif asked:
        row = _outlines(helper, session)[1].get(str(asked['outline'])) or {'title': '', 'events': []}
        item = {'k': 'write', 'id': uuid.uuid4().hex, 'outline': asked['outline'], 'title': row['title'], 'state': 'run', 'why': '', 'wish': asked['wish'], 'left': [],
                'rows': [{'key': e['key'], 'n': n, 'title': title(e), 'state': 'wait', **({'wish': w} if (w := asked.get('wishes', {}).get(e['key'])) else {})} for n, e in enumerate(row['events'], 1) if e['key'] in asked['keys']]}
        helper._put(session, item)
    job = Run(helper, session, item, asked.get('keys')) if asked else None
    session.data.pop('write', None)  # only now: nobody else begins with this outline in between
    if job:
        job.go()


def turned(helper, session, change, saved):
    """撤回本章 and 恢复本章: a chapter goes as a whole or not at all, and comes back as it was when it went. `change`: its record in the conversation, `saved`: the one on disk.
    Returns the files that were written."""
    api, store, item = helper.api, helper.server.store, _run(session, change['of'])
    show = lambda one: helper.publish({'s': session.id, 'i': next(n for n, i in enumerate(session.data['items']) if i is one), 'item': json.loads(json.dumps(one))})
    if any(r.get('open') for r in item['rows']):
        half(helper, session, item)
        show(item)
    r = next((r for r in item['rows'] if change['turn'] in (r.get('turn'), *r.get('ahead', [])[-1:])), None)
    if not r:
        raise api.ApiError('该章的内容已经变化，未作修改。', 409, 'refused')
    back, name, event, pid = bool(change.get('undone')), f'“{r["title"]}”', change['event'], helper.place(session, saved).id
    with helper.server.location_lock, store.lock, store.catalog_scope():
        author, project = Hand.around(store), store.project(pid, writable=True)
        doc = author._load(pid)[1]
        if author._typed(doc, event):
            raise api.ApiError(f'{name}有未保存的修改。保存后再{"恢复" if back else "撤回"}。', 409, 'refused')
        e = next((e for e in (its_outline(author, pid, item) or {'events': ()})['events'] if e['key'] == r['key']), None)
        other = bool(e and outlines.voiced(doc, e) not in (0, event))
        if other and not back and str(event) not in doc['events']:  # it has got another number since, or the chapter another event
            raise api.ApiError(f'{name}现在对应另一个事件，未撤回。不再需要时，在剧本中删除该事件。', 409, 'refused')
        try:
            if other and back:
                raise ValueError(event)
            files, kept = changes.whole(project, saved['files'] if back else changes.known(project, saved, api), event, api, back)
        except ValueError:
            raise api.ApiError(f'{name}已有新的内容，未恢复。先撤回或删除现有内容，再恢复本章。' if back else f'{name}写入后已全部改写，未撤回。不再需要时，在剧本中删除该事件。', 409, 'refused') from None
        helper._record(session, change['turn'], kept)  # first the way back, then the change
        if files:
            store.commit(project, files, store.revision(project), raw=True)
        if back:
            tie(author, pid, item, r['key'], event)
    r['ahead'] = r.get('ahead', [])[:-1] if back else [*r.get('ahead', []), r['turn']]
    under = r.get('below', []) + ([r['turn']] if back and r.get('turn') else [])
    r['turn'], r['below'] = (change['turn'], under) if back else (under[-1] if under else '', under[:-1])
    change.update(undone=not back, kept=0)
    stands = next((i for i in session.data['items'] if i['k'] == 'changes' and i['turn'] == r['turn']), None)
    r.pop('look', None)
    r.update({'state': 'done', 'note': '', 'event': stands['event'], 'left': stands.get('left', []), 'lines': size(author._load(pid)[1], stands['event']), **({'look': stands['look']} if stands.get('look') else {})} if stands else {'state': 'gone', 'note': TAKEN_BACK})
    if (item.get('again') or {}).get('key') == r['key']:  # the author has decided otherwise
        for k in WORDS:
            r.pop(k, None)
        item.pop('again')
    item['state'] = 'stop' if item.get('again') or any(x['state'] == 'wait' for x in item['rows']) else 'done'
    tell(session, item)
    show(change)
    show(item)
    return list(files)


LEFTOVER = re.compile(r'\s*处理按大纲《(.+?)》编写后的待处理事项。?\s*')


def remind(helper, session, text):
    """What was left open is looked up anew when the author hands it to the assistant: some of it may be done, and the list may have been told long ago."""
    asked = LEFTOVER.fullmatch(text)
    item = next((i for i in reversed(session.data['items']) if i['k'] == 'write' and i['title'] == asked[1]), None) if asked else None
    if item and session.data['project']:
        Run(helper, session, item).close()
        session.run = None


# ── the tool ──
def write_chapters(h, a):
    assistant_story.taken_as_agreed(h.assistant, h.session, a.get('outline'))  # a draft whose chapters the author has just asked for
    before, agreed = h.session.data.get('write'), h.session.data.get('agreed') or {}
    begin(h.assistant, h.session, a.get('outline'), a.get('chapters'), a.get('wish') or '')
    if agreed.get('at') == assistant_story.turn(h.session) and agreed.get('only') == str(h.session.data['write']['outline']):  # “仅确认大纲”, a moment ago
        h.session.data.update(write=before) if before else h.session.data.pop('write')
        raise AgentError('这份大纲暂不编写，由作者决定何时开始。用一句话说明大纲已保存。', code='not_agreed')
    return {'accepted': True, 'next': '编写在本次回复结束后开始。用一句话结束本次回复，不要自己写这些章。'}


def tools():
    return [assistant_tools._tool('write_chapters', '按大纲编写', '把已确认大纲中的整章交给编辑器逐章编写、通读、编排演出并保存。作者要求写整章时用；补几句、改已有的内容用其他工具。chapters 写 key，省略为全部未写的章；wish 写作者对这次编写的要求。',
                  {'outline': {'type': ['string', 'integer']}, 'chapters': {'type': 'array', 'items': {'type': 'string'}}, 'wish': {'type': 'string'}}, ['outline'])]


CALLS = {'write_chapters': {'run': write_chapters, 'free': True}}
