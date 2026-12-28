"""A second reader: somebody who has never seen the plan reads a chapter the way a player comes to it and names the places where one stumbles.

Whoever has written a text knows what is meant and reads it into the lines. So the reader is a conversation of its own, on the connection and the
model of the conversation it belongs to, without any tool and without a word about where the text comes from: it gets what a player has seen before
and the chapter with a number before every row. What it hands back is held against the text: a remark on a row that is not there, of a kind nobody
asked for, or with words that do not fit the line, is not passed on. Whoever writes decides about the rest.

`Talk` is such a conversation. The writer of whole chapters (assistant_writer) holds its own the same way.
"""
import re
import shutil
import threading
import time
import uuid
import zlib
from contextlib import contextmanager

import assistant_links as links
import assistant_polish
import studio_script
from studio_agent import ids

SILENT = assistant_polish.SILENT  # seconds without a word from the tool
LEAST, FRESH = 26, .2  # lines from which on an event is read; the share of new lines that makes it a new text
PATIENT = 50  # seconds a tool may take before the program that called it may have given up waiting
MOST = 6  # remarks on one text
WHERE = 'AI 助手：通读'

SORTS = {'接不上': '衔接|不连贯|答非所问|指代不明', '前后相反': '矛盾|不一致|前后不符|冲突', '凭空出现': '没有来由|没有铺垫|未交代|突然出现', '选择落空': '选项|选择|分支|汇合', '转得太急': '转折|突兀|太快|态度', '重复': '重复'}

RULES = """有人为游戏《学生时代》写了一条新的剧情线。《学生时代》是 2001 至 2013 年背景的校园养成游戏。你是第一次玩到它的玩家：没有参与写作，只知道读到的内容；原版的人物、他们的家人与往事你都知道。
找出写错的地方：玩家读到这里会停下来，以为自己漏看了什么，或者作者写乱了。不使用任何工具，不续写，不评论文笔，不称赞。

只找这几种：
- 接不上：这一句答非所问，或看不出在说谁、说什么。
- 前后相反：这一句与另一行不可能同时成立，如事实、时间、地点、天气、称呼、手里的东西、在场的人。
- 凭空出现：把从未提过的人、物、约定、往事当作玩家已经知道的来说；或人物知道没有人告诉过他的事。
- 选择落空：几个选项汇合之后的一句，只适合其中一种选择；或几个选项之后的内容与结果完全一样。
- 转得太急：人物的态度忽然反过来，前后都找不到原因。
- 重复：同一条路上，几乎相同的一句话或同一个动作写了两遍。

以下都不算：平淡，换个说法会更好，标点与用字；撒谎、嘴硬、玩笑、岔开话题、话说到一半；故意留下的悬念；后面几行就有交代；第一次出场的人与物（人物开口时画面上会出现）；少见、凑巧，但说得通。
每写一处之前，先替作者找一个说得通的解释，找得到就不写。多数章节一处也没有，或只有一两处；最多写 6 处，最要紧的在前。

“- ”开头的是选项，它下面缩进的几行只有选了它才会看到，各支互不知道。沿着每个选项各读一遍；各支汇合之后的头几句，要对每一种选择都说得通。
【条件：…】下面缩进的几行（没有缩进时是下一行）只有符合条件的玩家才会看到；【结束】表示剧情到此为止，【接到：…】表示接着播放写出的那一句。其余【】里是给编辑器的说明，玩家只看到画面。名字后面的括号是表情，冒号后面的括号是玩家读得到的神态。{0} 显示为主角的全名，{3} 显示为名字。

每处写一行：
[行号] 种类｜问题，三十字以内，写明与第几行或哪一章不合｜这一句改成的全文
- 只指出带行号的句子，已经玩过的部分不挑。
- 最右边写整句，不写人物名，{0}、{3} 等花括号原样保留，要接得上前后两句。只改这一句解决不了的，写“无”。
没有写错的地方时，只写一行：没有问题"""


class Stopped(Exception):
    """The author has pressed stop. What was finished stays."""


@contextmanager
def turn(session, name):
    """One after the other: a program may call the same tool several times at once. Nobody waits here once the author has pressed stop."""
    lock = session.__dict__.setdefault('_' + name, threading.Lock())
    while not lock.acquire(timeout=.5):
        if session.stopping or session.deleted:
            raise Stopped
    try:
        yield
    finally:
        lock.release()


class Talk:
    """A conversation that is only about words. `say` returns the whole answer, or raises Stopped, or LinkError in words the author can read."""

    def __init__(self, helper, session, rules, name, where=WHERE):
        self.a, self.s, self.rules, self.driver, self.thread, self.where = helper, session, rules, None, session.thread, where
        self.folder = helper.root / 'work' / f'{name}-{uuid.uuid4().hex}'
        self.cut = False  # whether the last answer broke off at the length the model may write
        self.complaint = ''  # what a tool or a service has said when nothing came, as it came

    @property
    def over(self):
        """Whether nobody waits for this any more: stop was pressed, or the answer it belongs to has ended without it."""
        return self.s.stopping or self.s.deleted or self.s.thread is not self.thread or not self.s.running

    def say(self, text, pages=()):
        """`pages`: pictures that go with the words, JPEG as bytes. They are in memory only, here and on their way."""
        with turn(self.s, 'talking'):
            return self._say(text, pages)

    def _say(self, text, pages=()):
        done, free = threading.Event(), self.s.driver is None
        self.texts, self.cut, self.silent, self.touched = {}, False, False, time.monotonic()
        try:
            if self.driver is None and not self.over:
                self.driver = assistant_polish.quiet(self.a, self.a.link(self.s.data['link']), self._hear, self.folder, self.rules, self.s.data['model'], self.s.data['effort'])
                self.driver.open()
            if not self.over:
                if free:  # the conversation itself rests: stop ends this one. Inside a tool call stop belongs to the conversation, and _watch sees to this one
                    self.s.driver = self.driver
                threading.Thread(target=self._watch, args=(done,), daemon=True).start()
                self.driver.prompt([{'type': 'text', 'text': text}, *({'type': 'image', 'data': page, 'mime': 'image/jpeg'} for page in pages)])
            if self.silent and not self.over:
                raise links.LinkError('模型长时间没有响应，请重试或更换模型。')
        except (links.LinkError, self.a.api.ApiError) as error:
            if not self.over:
                self.complaint = getattr(error, 'message', '') or str(error)
                raise links.LinkError(self.a.said(self.complaint, self.where)) from None
        finally:
            done.set()
            if free and self.s.driver is self.driver:
                self.s.driver = None
        if self.over:
            raise Stopped
        return '\n'.join(self.texts.values()).strip()

    def _hear(self, event):
        self.touched, kind = time.monotonic(), event['t']
        if kind == 'text':
            self.texts[event['id']] = event['full'] if event.get('full') is not None else self.texts.get(event['id'], '') + (event.get('delta') or '')
        elif kind == 'note':
            self.cut = self.cut or '上限' in (event.get('text') or '')
        elif kind == 'quota':
            self.a._emit(self.s, event)

    def _watch(self, done):
        """Ends the answer when nobody waits for it any more, and when the tool has fallen silent."""
        while not done.wait(.5):
            self.silent = self.silent or time.monotonic() - self.touched > SILENT
            if self.silent or self.over:
                self.driver.stop()

    def close(self):
        driver, self.driver = self.driver, None
        if driver:
            try:
                driver.close()
            except Exception as error:
                self.a.server.error_logs.write(error, operation=self.where)
        if not getattr(driver, 'left', False):  # else the number in it is still needed, see links.leftovers
            shutil.rmtree(self.folder, ignore_errors=True)


# ── one text ──
def numbered(text):
    return '\n'.join(f'{n} {row}' for n, row in enumerate(text.split('\n'), 1))


def ways(rows):
    """[({choice: the option a row stands under or is itself}, whether a choice is over on the way to it, whether one is over right here)]"""
    out, open_, over = [], [], []
    for n, row in enumerate(rows):
        text, width, closed, choice = row.strip(), len(row) - len(row.lstrip()), None, n
        while text and open_ and open_[-1][0] >= width:
            closed = open_.pop()
        chosen = studio_script.CHOICE.fullmatch(text)
        if chosen and closed and closed[0] == width:  # the next option of the same choice
            choice, closed = closed[1], None
        over = [deep for deep in over if deep <= len(open_)] + [len(open_)] * bool(closed)
        if chosen:
            open_.append((width, choice, n))
        out.append(({c: option for _, c, option in open_}, bool(over), bool(closed)))
    return out


def words(now, before=''):
    """What the reader is asked: the past to know, the chapter to go through. Where branches end is said in words: a smaller model takes the last lines of one
    for what everybody reads."""
    rows, out = now.split('\n'), []
    there = ways(rows)
    for n, row in enumerate(rows):
        if there[n][2]:
            out.append(' ' * (len(f'{n + 1} ') + len(row) - len(row.lstrip())) + '（以上各个选项在此汇合，以下不论选了哪一项都会看到）')
        out.append(f'{n + 1} {row}')
    if there[-1][0]:
        out.append(f'（全文到此结束。最后几行只有选了“{_line(rows[[*there[-1][0].values()][-1]])[2]}”才会看到）')
    return '\n\n'.join([*(['已经玩过，只供了解：', before.strip()] if before.strip() else []), '现在读到的一章：' if before.strip() else '第一章：', '\n'.join(out)])


NONE = {'', '无', '（无）', '—', '-', '略'}
CITED = re.compile(r'第\s*(\d{1,3}(?:\s*[行句]?\s*[、,，和与及]\s*第?\s*\d{1,3})*)\s*[行句]')
REMARK = re.compile(r'[\s>*•-]*[\[［【(（]?\s*第?\s*(\d{1,3})\s*(?:[-–—~～、,，至到]\s*\d{1,3}\s*)?行?\s*[\]］】)）]?[\s*]*[:：.、]?\s*(?:种类[:：]\s*)?\**([^｜|:：]{2,16}?)\**\s*[｜|:：]\s*(.+)')


def remarks(answer, now):
    """[{'row', 'sort', 'what', 'better'}] of an answer, as far as it fits the text. Two lines nobody reads in one game cannot contradict each other, and only
    where the branches of a choice are over, here or in an earlier chapter, can a line go with one of them alone."""
    rows, out = now.split('\n'), {}
    lines, there = [_line(row) for row in rows], ways(rows)
    cast = {who for _, who, _ in lines if who} | {'旁白', '主角'}
    for raw in answer.split('\n'):
        got = REMARK.fullmatch(raw.strip())
        n = int(got[1]) if got else 0
        sort = next((k for k in SORTS if k in got[2]), None) or next((k for k, near in SORTS.items() if re.search(near, got[2])), None) if got else None
        if not sort or not 1 <= n <= len(rows) or not rows[n - 1].strip() or n in out:
            continue
        what, _, better = (x.strip(' *') for x in re.sub(r'\s*\|\s*', '｜', got[3]).partition('｜'))
        kind, who, old = lines[n - 1]
        under, over, _ = there[n - 1]
        other = [there[int(k) - 1][0] for m in CITED.finditer(what) for k in re.findall(r'\d+', m[1]) if 0 < int(k) <= len(rows)]
        if sort == '选择落空' and not over and n - 1 not in under.values() and '章' not in what or other and all(any(c in x and x[c] != option for c, option in under.items()) for x in other):
            continue
        beside = [x[2] for x in lines[max(0, n - 2):n - 1] + lines[n:n + 1]]
        better = _fitting(old, better, who, cast, beside) if kind else better if studio_script.alone(better) and better != rows[n - 1].strip() else ''  # a sign for a sign
        out[n] = {'row': n, 'sort': sort, 'what': re.sub(r'^问题[:：]\s*', '', what).rstrip('。')[:100], 'better': better}
    return list(out.values())[:MOST]


def _line(row):
    """(whether it says anything, who, the words) of one row of a script."""
    text = studio_script.SIGN.sub('', row).strip()
    chosen = studio_script.CHOICE.fullmatch(text)
    if chosen or not text:
        return bool(text), '', chosen[1].strip() if chosen else ''
    line = studio_script.spoken(text, {})
    who = line.get('speaker') or ''
    return True, '、'.join(who) if isinstance(who, list) else who, line['text']


def _fitting(old, better, who, cast, beside):
    """The better words for a line, '' when they cannot stand there: nothing but the line itself may change."""
    better = studio_script.SIGN.sub('', re.sub(r'^(?:(?:可以?)?改(?:为|成)|建议)\s*[:：]\s*|^[-–—]\s+', '', better)).strip()
    named = studio_script.WHO.fullmatch(better)
    if named and named[1] in cast and not old.startswith(named[1]):
        if named[1] != (who or '旁白'):
            return ''
        better = named[3].strip()
    if better in NONE or re.match(r'删[去除掉]|(?:整|本|此)?[句行]删', better):
        return ''
    new, wrong = assistant_polish.check(old, better, 'near', who, cast, beside)
    return '' if wrong or new == old else new


def read(helper, session, now, before=''):
    """What somebody stumbles over who comes to this text as a player. [] when nothing is wrong, and when there was no answer that could be read."""
    return _read(helper, session, now, before) or []


def _read(helper, session, now, before):
    """The same, None when nobody has read it."""
    talk = Talk(helper, session, RULES, 'reader')
    try:
        answer = talk.say(words(now, before))
        answer = answer.rpartition('\n')[0] if talk.cut else answer
        found = remarks(answer, now)
        return found if found or '没有问题' in answer else None
    except Stopped:
        raise
    except links.LinkError:  # it has been written down already
        return None
    except Exception as error:
        helper.server.error_logs.write(error, operation=WHERE)
        return None
    finally:
        talk.close()


# ── review_event inside the editor ──
def _marks(text):
    """What a text says, line by line."""
    return [zlib.crc32(assistant_polish.bare(said).encode()) for speaks, _, said in map(_line, text.split('\n')) if speaks]


def known(session, event, text):
    """Somebody has read this text: it is not read again before a fifth of its lines is new."""
    session.data.setdefault('read', {})[str(event)] = {'lines': _marks(text)}


def past(author, pid, doc, event):
    """What somebody has seen who comes to this event: the chapters before it in its outline or storyline, and whatever it waits for."""
    import studio_chapter
    import studio_outline as outlines
    row = next((r for r in outlines.rows(author, pid).values() if any(outlines.written(doc, e) == event for e in r['events'])), None)
    if not row:
        shelf = next((ids(f.get('events')) for f in author._side(pid, 'EventFolderCfg').values() if event in ids(f.get('events'))), [event])
        row = {'events': [{'key': str(e), 'title': doc['events'][str(e)].get('title'), 'link': e} for e in shelf if str(e) in doc['events']]}
    n = next(n for n, e in enumerate(row['events'], 1) if outlines.written(doc, e) == event)
    return '\n\n'.join('\n'.join(x for x in part if isinstance(x, str)) for part in studio_chapter._before(author, doc, row, n, doc['events'][str(event)]))  # its name and its text


def review(h, a):
    """What the program finds comes first and never depends on the reader. Then a text that is new goes to somebody who has not seen the plan, and what stops
    that reader comes with it: the line, what is wrong and the call that puts better words there. Whoever has written it decides."""
    import studio_mcp
    with h.assistant.server.location_lock:
        found = studio_mcp.Handler.call(h, 'review_event', a)
    try:
        more, said = _second(h, a, found)
    except Stopped:
        return found
    except Exception as error:
        h.assistant.server.error_logs.write(error, operation=WHERE)
        return found
    if more:
        found = {**found, 'ok': False, 'problems': [*more, *(found.get('problems') or [])]}
    return {**found, **({'readThrough': said} if said else {})}


def _second(h, a, found):
    """([problems], what is to be said about reading the text), '' where that stays with whoever has written it."""
    import assistant_rules
    import mod_advice
    s, author, lock, titles = h.session, h.get_studio(), h.assistant.server.location_lock, {e['id']: e['title'] for e in found.get('events') or [] if (e.get('lines') or 0) >= LEAST}
    if a.get('mod') != s.data['project'] or not titles or assistant_rules.only_polish(s):
        return [], ''
    with turn(s, 'reading'):
        with lock:
            doc, read = author._load(a['mod'])[1], s.data.get('read') or {}
            texts = {e: studio_script.told(author, doc, e) for e in titles if author._own(doc, 'events', e)}
            new = [e for e, (text, _) in texts.items() if _new(read.get(str(e)), text)]
            one = next(iter(texts), None) if a.get('event') not in (None, '') else None
            before = past(author, a['mod'], doc, one) if one in new else ''
        if one is None:  # a whole storyline takes too long for one call
            return [], found.get('readThrough', '') + f'以下各章还没有由他人通读：{"、".join(f"“{titles[e]}”" for e in new)}。逐章调用 {mod_advice.call("review_event", event=new[0])}。' if new else ''
        (text, numbers), rows = texts[one], texts[one][0].split('\n')
        if one not in new:
            more = [x for row, x in read[str(one)].pop('left', ()) if row in rows]
            return more, f'没有参与写作的读者指出过 {len(more)} 处，列在 problems 的最前面。' if more else '全文在此之前已经由他人通读过，之后改动不多。'
        began, remarks = time.monotonic(), _read(h.assistant, s, text, before)
        known(s, one, text)
        if remarks is None:
            return [], ''
        more = [_problem(doc, one, rows, numbers, r) for r in remarks]
        if time.monotonic() - began > PATIENT:  # nobody may have waited for them: they come once more
            s.data['read'][str(one)]['left'] = [[rows[r['row'] - 1], x] for r, x in zip(remarks, more)]
        return more, '没有参与写作的读者已经通读全文，' + (f'指出 {len(more)} 处，列在 problems 的最前面。改好后不必再读一遍。' if more else '没有发现读不通的地方。')


def _new(read, text):
    now, was = _marks(text), set((read or {}).get('lines') or ())
    return sum(m not in was for m in now) >= max(1, FRESH * len(now))


def _problem(doc, event, rows, numbers, remark):
    """A remark in the form of the review, where rows have no numbers: other lines are named by their words. A sign belongs to the next line."""
    import mod_advice
    what = CITED.sub(lambda m: '、'.join(f'“{(_line(rows[int(k) - 1])[2] or rows[int(k) - 1].strip())[:24]}”' for k in re.findall(r'\d+', m[1]) if 0 < int(k) <= len(rows)), remark['what'])
    number = next((n for n in numbers[remark['row'] - 1:] if n), next(n for n in reversed(numbers) if n))
    old, better = str((doc['talks'].get(str(number)) or doc['options'].get(str(number)) or {}).get('content') or ''), remark['better']
    place = re.fullmatch('【背景：([^】]+)】', better)
    given = {'background': place[1]} if place else {'expect': old, 'text': better or '……'}
    return {'where': f'“{doc["events"][str(event)].get("title") or event}”{"对话" if str(number) in doc["talks"] else "选项"} {number}“{old[:20]}”', 'problem': f'没有参与写作的读者指出：{remark["sort"]}，{what}。成立时改好，不成立的不必改。',
            'fix': mod_advice.call('edit_line', talk_id=number, **given) + ('' if better else '。只改这一句解决不了时，用 add_lines 补上缺少的交代。')}


CALLS = {'review_event': {'run': review, 'free': True}}
