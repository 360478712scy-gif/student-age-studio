"""What a chapter takes before it is written, where a short one has room, and whether its text reads like the original.

Nothing here asks a model or writes into a mod. The editor's own writer, the answers of the tools and the review take their figures
from this one place, so that nobody is told two things about the same chapter.

  length, ends_apart, material, pack, voices, scenery   everything somebody needs who can look nothing up
  tried, wanting                                        can it be written like this, and what is missing before it is
  places                                                where a chapter that is over too soon can take another scene
  prose, across                                         what the original does not do, in one chapter and over several

Rows are what a player reads, in the order of the script: (who speaks or '', words). ('-', words) is a choice, right below the line that offers it.
"""
import json
import re
from collections import Counter

import craft
import mod_advice
import scoring
import studio_outline as outlines
import studio_script
from plain import clone
from studio_agent import NOTHING, AgentError, choices, ids

ME, CHOICE = '主角', '-'


def quote(text, size=24):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return '“' + (text[:size] + '……' if len(text) > size else text) + '”'


def pairs(text):
    """Every two letters that stand beside each other, without those that say nothing: how much two texts speak of the same."""
    return {part[n:n + 2] for part in re.split('[^一-鿿]+', str(text or '')) for n in range(len(part) - 1) if not {*part[n:n + 2]} & {*'的了着是在'}}


def sentences(text):
    return [s.strip() for s in re.split('[。；！？\n]', str(text or '')) if len(s.strip()) > 3]


def heard(author, doc, event):
    """(rows, numbers): an event as rows, and the line or choice each of them stands for."""
    rows, numbers = [], []
    for t in author._chain(doc, event):
        row = doc['talks'][str(t)]
        who = [p for p in craft.ints(row.get('roleIds')) if p >= 0]
        rows.append(('、'.join(ME if p == 0 else str(row.get('roleName') or '').strip() or author._person_name(doc, p) for p in who), craft.words(row)))
        numbers.append(t)
        for o in choices(row):
            if str(o) in doc['options']:
                rows.append((CHOICE, craft.words(doc['options'][str(o)])))
                numbers.append(o)
    return rows, numbers


# ── how long, and how it ends ──
NUMERAL = '\\d+(?:\\.\\d+)? ?[千万]?|[一二两三四五六七八九十百千][一二两三四五六七八九十百千万]{0,7}'
AMOUNT, UNIT = f'(?<![第\\d.一二两三四五六七八九十百千万])(?<!第 )({NUMERAL})', '\\s*(?:来|多|几)?\\s*([句行字])(?!话)'
RANGE = re.compile(f'{AMOUNT}\\s*(?:至|到|[-–—~～])+\\s*({NUMERAL}){UNIT}')
ROUGH = re.compile(f'([二三四五六七八])([三四五六七八九])十{UNIT}')  # “三四十句”
ONE = re.compile(f'(至少|不少于|不低于|起码|超过)?(不超过|最多|至多|不多于|控制在|少于)?[^，。；\\d第]{{0,4}}?{AMOUNT}{UNIT}\\s*(以上)?(以内|以下|之内)?')
TOTAL, LINE = '总共|一共|共计|合计|全文|全篇|总(?:篇幅|长度|字数|句数)', '全线|整条|整个故事'
ABOUT = re.compile(f'篇幅|长度|[每全本整一]章|{TOTAL}|{LINE}|正文|短篇')  # what an outline says of the length of a chapter, not of what happens in it
EACH = re.compile('[每本这各单全整]一?章|(?<![第\\d二两三四五六七八九十])[一1] ?章|第[^，章]{1,8}章')
SEVERAL = re.compile(f'(?<![第、到至和\\d一二两三四五六七八九十百])(?<![第到至] )({NUMERAL}) ?章')
OTHER = re.compile('台词|旁白|对白|选项|短信|每一?场|每句|句子|短句|长句|第 ?[0-9一二三四五六七八九十]+[^，。；章]{0,8}[句行]')  # a clause about something else than how much there is to read
SHORT, LONG = re.compile('短篇|短一?[点些]|短小|简短|精简|写短|(?:别|不要|不用|不必)(?:写)?得?(?:太|那么|这么)长'), re.compile('长一?[点些]|写[长足]|加长|更长|详细')
OTHERS = (28, 38, 64)  # 19 chapters of the original in the storylines of people other than its ten main ones
TELLS = {0, 1, 2, 3, 20, 21, 101, 102, 520, 522, *range(801, 1000)}  # the kinds of events in which the original tells a story of somebody; the others are over in a few lines
LETTERS = 24  # in one line of the original on the average


def _amount(text):
    text = text.replace(' ', '')
    if hit := re.fullmatch('([\\d.]+)([千万]?)', text):
        return float(hit[1]) * {'千': 1000, '万': 10000}.get(hit[2], 1)
    for sign, by in (('万', 10000), ('千', 1000)):
        head, found, rest = text.partition(sign)
        if found:  # “一千二” is 1200
            return (_amount(head) if head else 1) * by + (_amount(rest) * (by // 10 if len(rest) == 1 and rest != '十' else 1) if rest else 0)
    return mod_advice.figure(text)


def _among(said, part, n, sure, chapters, run):
    """How many chapters share a figure: “全线五章，总共约 200 句” means forty for each of them. `said`: the sentence as far as `part`, the clause with the figure."""
    several = SEVERAL.findall(said)
    if EACH.search(part):
        return 1
    if several and (re.search(TOTAL, part) or SEVERAL.search(part)):
        return max(1, _amount(several[-1]))
    total = re.search(TOTAL, part) and not EACH.search(said)
    return run if total and run > 1 else chapters if re.search(LINE, part) or n > 200 or total and (n > 130 or not sure) else 1  # the longest chapters of the original have about 130 lines


def _wished(text, sure=False, chapters=1, run=1):
    """(least, from, to) in lines, where somebody has said how long a chapter should be. `sure`: the text is what the author asks of this chapter, or of the `run`
    chapters that are written at once. `chapters`: how many the outline has."""
    short = False
    for sentence in re.split('[。；！\n]', str(text or '')):
        parts = sentence.split('，')
        for at, part in enumerate(parts):
            if OTHER.search(part) or not sure and not ABOUT.search(part):
                continue
            for sign in (RANGE, ROUGH, ONE):
                hit = sign.search(part)
                if not hit:
                    continue
                by = LETTERS if '字' in hit.groups() else 1
                if sign is ONE:
                    n = _amount(hit[3]) / by
                    size = (n, n, 1.3 * n) if hit[1] or hit[5] else (.5 * n, .7 * n, n) if hit[2] or hit[6] else (.8 * n, .9 * n, 1.15 * n)
                else:
                    n, most = (_amount(hit[1]) / by, _amount(hit[2]) / by) if sign is RANGE else (_amount(hit[1]) * 10, _amount(hit[2]) * 10)
                    size = .85 * n, n, max(n, most)
                by = _among('，'.join(parts[:at + 1]), part, n, sure, chapters, run)
                if n / by > 4:  # “两三句” is about a moment, not about a chapter
                    return tuple(round(v / by) for v in size)
            short = short or bool(SHORT.search(part))
    return (1, 12, 25) if short else None  # “短篇，五章，全文约 6000 字”: the figure says more


def _settings(author, pid, chapter):
    """What a chapter that is no event yet is going to be like, as far as its words can be read."""
    from studio_author import WHEN
    from studio_logic import time_rows
    asks = chapter.get('condition') if isinstance(chapter.get('condition'), list) else []
    out = {'type': (WHEN.get(chapter.get('when')) or (2,))[0], 'npc': 0, 'title': chapter.get('title') or '', 'condition': [c for c in asks if isinstance(c, list) and all(isinstance(v, (int, float)) for v in c)]}
    try:
        out['npc'] = author._speaker(author._load(pid)[1], chapter['who']) if chapter.get('who') not in NOTHING else 0
        out['condition'] += time_rows(chapter.get('time'))
    except AgentError:  # said where the chapter is written
        pass
    return out


def length(author, pid, row, chapter, event=None, wish=''):
    """{'least', 'low', 'high'}: how many lines one should see on one way through a chapter: as the author wants it, else as the original has it."""
    row, wish = row or {}, wish or getattr(author, 'wish', '')
    several = max(1, len(row.get('events') or []))
    asked = _wished(wish, True, several, getattr(author, 'run', 1)) or next(filter(None, (_wished(text, False, n) for text, n in ((chapter.get('note'), 1), (chapter.get('staging'), 1), *((text, several) for text in (*(row.get('rules') or []), row.get('tone')))))), None)
    if asked:
        return dict(zip(('least', 'low', 'high'), asked))
    event = event or _settings(author, pid, chapter)
    known, about, code, who = craft.data()['limits']['length'], scoring.about(event), int(craft.num(event.get('type'))), int(craft.num(event.get('npc')))
    line, share = len(row.get('events') or []) > 2, .8  # of the usual; below that `craft.shaped` calls a new event too short
    if code not in TELLS:
        usual, share = {70: (known['电话'], 1), 71: (known['电话'], 1), 61: (known['路人'], 1), 63: (known['路人'], 1)}.get(code, ((1, 8, 25), .1))
    elif about['lover'] or code in (520, 522):
        usual = known['恋爱剧情']
    elif who in craft.drawn() - {0}:
        usual = known[craft.season('人物主线' if line else '人物支线', about['stage'])]
    elif who > 0:
        usual = OTHERS if line else known['人物支线']
    else:
        usual, share = craft.NAMELESS, 1
    more = any(LONG.search(part) and not OTHER.search(part) for part in re.split('[，。；！\n]', wish))
    return {'least': round(usual[1] * (1 if more else share)), 'low': round(usual[1] * (1.25 if more else 1)), 'high': round(usual[2] * (1.25 if more else 1))}


ENDING = re.compile('结局|结尾|收场|到此|结束|终止|不再|再也|离开|留下|[走分]了|告别|分手|在一起')
APART = re.compile('(?:[两二三四]|各|不同|多)[^，。；]{0,5}(?:结局|结尾|收场|收尾)|(?:结局|结尾)[^，。；]{0,6}(?:由|看|取决|不同|不一样|各|都)')


def ends_apart(chapter, row=None):
    """Whether every choice of a chapter leads to an ending of its own. `row`: its outline; what the last chapter is to be like often stands in the rules."""
    ways, said = [c for c in chapter.get('choices') or [] if c.get('text')], [chapter.get(k) for k in ('plot', 'staging', 'note')]
    if len(ways) < 2 or any(c.get('to') for c in ways):
        return False
    if row and row.get('events') and row['events'][-1]['key'] == chapter.get('key'):
        said += [row.get('premise'), *(row.get('rules') or [])]
    return any(APART.search(str(s or '')) for s in said) or all(ENDING.search(str(c.get('leads') or '')) for c in ways)


def scenes(high):
    """(fewest, most) scenes in a chapter of this length."""
    return (1, 2) if high < 26 else (2, 3) if high < 48 else (3, 4)


# ── what has to be known about one chapter ──
FIRST = ('你这天本来在忙什么，旁边还有谁会插嘴、捣乱。', '你会先想错什么，过了半章由哪件事翻过来。', '选了不同的一项，各发生什么不同的事，哪些只有选了它才看得到。', '谁的话最多，他这一章最长的一句讲什么。', '最后一句写你：接下来去做什么、还有什么没想通，或出了什么糗。')
BEGINS = {'社交时': '玩家去找{who}时开始，第一场{who}已经在场', '交谈时': '玩家与{who}交谈时开始', '与恋人社交时': '两人已是恋人，玩家去找{who}时开始', '必选事件按钮': '到了时候必然发生', '可选事件按钮': '由玩家自己点开', '接听来电时': '{who}打来电话，两人不在一处：开头写铃声与接起，结尾写挂断',
          '拨打电话时': '玩家打给{who}，两人不在一处：开头写拨通，结尾写挂断', '遇到路人': '在路上遇见{who}时开始', '随机遇到路人': '在路上遇见{who}时开始', '进入地点时': '玩家走进{place}时开始', '离开地点时': '玩家离开{place}时开始', '由其他剧情引出': '紧接着前一段剧情发生，中间没有间隔'}
SPECIAL = re.compile('判定|小游戏|CG|插画|纸条|限时|闪白|震动|闭眼|换装|服装')
NAMED = re.compile('第 ?([0-9一二三四五六七八九十]{1,3}) ?章')
CHOSEN, EARLIER = re.compile('回答|选择|答复|选过|怎么[答说选]|那句|问话|答应'), re.compile('记[得起住着]|想起|之前|当[时初年]|上[次回]|昨[晚天]|那[次回]|前[一几]章')  # both in one sentence: here somebody remembers what was chosen
ROOM, TAIL = 9000, 14  # letters of what the player has seen before; lines where only the end of something is told


def first(options=True):
    """What sets the chapters of the original off from those a model writes by itself. It is settled before the first line, nobody can mend it afterwards."""
    return '先定几件事，再写正文：\n' + '\n'.join(f'{n}. {s}' for n, s in enumerate([s for s in FIRST if options or s != FIRST[2]], 1))


def _title(e):
    return e.get('title') or e['key']


def _plot(e, size=0):
    text = re.sub(r'\s+', ' ', str(e.get('plot') or e.get('change') or '')).strip()
    return text if not size or len(text) <= size else (sentences(text) or [text])[0][:size] + '……'


def tried(author, pid, shelf, chapter, lines):
    """(what the event of a chapter would be, its row): the real call without the writing. It refuses what the real one refuses. `author`: whoever would write it, or
    just the store. The version a new one is to take the place of may still stand in the mod."""
    import studio_author
    import studio_lines
    author = author if isinstance(author, studio_author.Author) else studio_author.Author.around(author)

    class Dry(type(author)):
        def _once(self, *_):
            pass

        def _save(self, draft, summary, tables=None):
            studio_lines.settle(self, draft)
            self.made = draft.doc['events']
            return {'saved': False, **summary}

    def quiet(lines):
        """Without the moods and the cast of the scenes: they are for whoever stages it."""
        for one in lines if isinstance(lines, list) else ():
            if isinstance(one, dict):
                one.pop('mood', None), one.pop('there', None)
                for o in one.get('options') or ():
                    if isinstance(o, dict):
                        quiet(o.get('lines')), quiet(o.get('fail_lines'))
        return lines
    dry = Dry.around(author.store)
    done = dry.create_events(pid, [{'key': chapter['key'], 'title': _title(chapter), 'lines': quiet(clone(lines)), 'state': '草稿'}], storyline=shelf or None)
    made = done['events'][0]
    return {**made, 'apart': [p for p in done.get('problems') or [] if '与大纲不同' in p]}, dry.made[str(made['id'])]


def picks(author, doc, row, n):
    """{place of an earlier chapter: [its choices, as conditions are written]} in the words the player really chose from: those the outline knows, else all of them."""
    from studio_author import Named
    story, out = Named(author, doc), {}

    def asked(event, title, text):
        for name in (title, str(event)):  # the title may belong to several
            try:
                if story.option(f'{name}.{text}', '条件'):
                    return f'选过「{name}.{text}」'
            except AgentError:
                continue
    for i, e, event in ((i, e, outlines.written(doc, e)) for i, e in enumerate(row['events'][:n - 1], 1)):
        offered = [craft.words(doc['options'][str(o)]) for t in author._chain(doc, event) for some in [choices(doc['talks'][str(t)])] if len(some) > 1 for o in some if str(o) in doc['options']] if event else []
        planned = {outlines._bare(c.get('text')) for c in e.get('choices') or []}
        some = [p for text in [w for w in offered if outlines._bare(w) in planned] or offered[:4] for p in [asked(event, _title(e), text)] if p]
        out.update({i: some} if some else {})
    return out


def owed(row, n, known):
    """The earlier choices the outline wants to hear of in this chapter, as conditions. A sentence that names chapters is about the later one remembering the
    earlier ones; one that names none means the chapter whose words come closest."""
    e, out = row['events'][n - 1], set()
    number = lambda text: {mod_advice.figure(m) for m in NAMED.findall(text)} | {i for i, x in enumerate(row['events'], 1) if f'“{_title(x)}”' in text or f'《{_title(x)}》' in text}
    mine = lambda rule: n in number(rule) or n == len(row['events']) and re.search('最后一章|末章|结局', rule)
    alike = lambda s, i: len(pairs(s) & pairs(json.dumps([row['events'][i - 1].get(k) for k in ('title', 'plot', 'choices')], ensure_ascii=False)))
    for s in (s for text in (e.get('plot'), e.get('note'), e.get('staging'), *(r for r in row.get('rules') or [] if mine(str(r)))) for s in sentences(text)):
        named = number(s) - {n}
        if known and CHOSEN.search(s) and (min(named) < n if named else EARLIER.search(s)):
            out |= {i for i in named if i in known} if named else {max(known, key=lambda i: (alike(s, i), i))}
    return [p for i in sorted(out) for p in known[i]]


def _taken(doc, event, asker, home):
    """{line that asks: the choices of which one has been taken} for everybody to whom an event comes."""
    import studio_plot
    out, todo, seen = {}, [event], set()
    while todo:
        now = todo.pop()
        if now in seen:
            continue
        seen.add(now)
        for sort, really, which in filter(None, map(studio_plot.asked, (doc['events'].get(str(now)) or {}).get('condition') or [])):
            if really and sort == 2 and which and which[0] in asker:
                t = asker[which[0]]
                out[t] = out.get(t, set(which)) & set(which)
                todo.append(home(t))
            elif really and sort == 1 and len(which) == 1:
                todo.append(which[0])
    return out


def _before(author, doc, row, n, event):
    """What the player knows when this chapter begins: [(place of the chapter or 0, name, text)] in the order it happened. The nearest chapters in full, what does not
    fit any more in short; events it waits for or whose name the outline mentions; nothing that lies behind another choice than this chapter."""
    import studio_plot
    there, native, e = {**doc, 'events': {**doc['events'], '0': event}}, author.store.catalog_rows('EvtCfg'), row['events'][n - 1]
    asker, home = {o: int(t) for t, r in doc['talks'].items() if isinstance(r, dict) and r.get('option') for o in choices(r)}, studio_plot.homes(doc)[0]
    mine, waits, sure, own = {outlines.written(doc, x): i for i, x in enumerate(row['events'][:n - 1], 1) if outlines.written(doc, x)}, studio_plot.direct(there, 0), studio_plot.behind(there, 0), _taken(there, 0, asker, home)
    shut, named, out, room = {v for c in event.get('condition') or [] for a in [studio_plot.asked(c)] if a and a[:2] == (1, False) for v in a[2]}, [], [], ROOM
    for name in dict.fromkeys(re.findall('《([^《》]{1,30})》', ' '.join(str(e.get(k) or '') for k in ('plot', 'note', 'staging')))):
        try:
            named.append(author._event_id(doc, name))
        except AgentError:  # a book, a song
            continue
    later = {outlines.written(doc, x) for x in row['events'][n - 1:]}
    for ident in dict.fromkeys([*sorted(mine, key=lambda k: -mine[k]), *waits, *named]):
        i, here, other = mine.get(ident, 0), bool(ids((doc['events'].get(str(ident)) or {}).get('talkId'))), _taken(doc, ident, asker, home)
        if ident in shut | later or any(q in other and not own[q] & other[q] for q in own) or not here and str(ident) not in native:
            continue
        text = studio_script.told(author, doc if here else author._native(doc, ident), ident)[0]
        name = f'第 {i} 章“{_title(row["events"][i - 1])}”' if i else f'“{(doc["events"].get(str(ident)) or native[str(ident)]).get("title") or ident}”（{"本模组" if author._own(doc, "events", ident) else "原版"}）'
        if len(text) > (room if i else 1200):
            name, text = (f'{name}，只列结尾', '\n'.join(text.split('\n')[-TAIL:])) if not i or ident in waits else (f'{name}，概要', _plot(row['events'][i - 1]))
        room -= len(text)
        out += [(i, name + ('' if not i or ident in sure else '（不一定看过）'), text)] if text else []
    return sorted(out, key=lambda x: x[0])


def _begins(told, event):
    """When a chapter comes, and what that means for its first lines."""
    from studio_logic import grade_of, season_of
    how, rounds = BEGINS.get(told['when'], '').format(who=told.get('who') or '对方', place=told.get('place') or '该地点'), craft.rounds(event)
    many = '、'.join(word for word, some in (('年级', {grade_of(r) for r in rounds}), ('季节', {season_of(r)[1] for r in rounds})) if len(some) > 1)
    return f'何时：{told["when"]}' + (f'（{how}）' if how else '') + f'，{told["time"]}' + (f'。其中任何一个回合都可能出现，正文不写死{many}与节日' if many else '') + '。'


def _things(author, pid, doc, text):
    """The goods and switches of the mod this chapter speaks of, in the form in which a script gives them."""
    from studio_logic import logic
    name, want, out = author.names(pid, doc)[0], pairs(text), []
    for table, give in (('ItemCfg', lambda k: [60, 1, k, 1]), ('ToggleCfg', lambda k: [100, 10, k])):
        for key in map(int, filter(str.isdigit, author.store.editing_rows(author.store.project(pid), table))):
            called = pairs(name(table, key))
            if called and 2 * len(called & want) >= len(called):  # “过江” is in many a chapter that has nothing to do with “听过江伯的事”
                out.append('【效果：' + re.sub(' ×1$', '', logic().say('effect', give(key), name)) + '】')
    return out[:8]


# ── the voice of the original ──
MODEL = (2218, 720403, 720105, 320904, 320208, 2203)  # chapters of the original three readers thought best: how one tells a story when the person in it is the mod's own
KIN = {'爸爸', '妈妈', '爷爷', '奶奶', '外公', '外婆', '大伯'}
_read = {}


def _chapters_of(author, doc, who, love=False):
    """[(school stage, title, rows)] of the original's chapters about somebody, as friends or as lovers. Read once as long as the game's files stay the same."""
    import original_dialogue
    try:
        file = original_dialogue.path(author.store.game).stat()
    except OSError:
        return []
    sign = str(author.store.game), (doc.get('project') or {}).get('id'), who, file.st_mtime_ns, file.st_size
    found = _read.get(sign)
    if found is None:
        native, found = author.store.catalog_rows('EvtCfg'), []
        about = [str(k) for k in MODEL] if who not in craft.drawn() - {0} else [k for k, r in native.items() if isinstance(r, dict) and int(craft.num(r.get('npc'))) == who and int(craft.num(r.get('type'))) in (1, 2, 101, 102, 520, 522)]
        for key in (k for k in about if (native.get(k) or {}).get('talkId')):
            known, title, there, rows, last = scoring.about(native[key]), str(native[key].get('title') or key), author._native(doc, int(key)), [], None
            for one, n in zip(*heard(author, there, int(key))):
                if one[0] != CHOICE:
                    rows += [(CHOICE, '')] if last and n not in author._following(there, last) else []  # here another branch begins
                    last = n
                rows.append((one[0], re.sub(r'\s+', ' ', one[1])))
            found.append((known['stage'], title, rows, known['lover'] or int(craft.num(native[key].get('type'))) in (520, 522) or bool(re.search('恋爱|告白|表白', title))))
        if len(_read) > 12:
            _read.clear()
        _read[sign] = found
    return [c[:3] for c in found if c[3] == love] or [c[:3] for c in found]


def samples(chapters, name, stage, text, most=2):
    """[(title, [lines])]: pieces of 12 to 16 lines in which this person (whoever, without a name), the protagonist and the narrator speak, at the same age if there are
    any; first those closest to what is to be told which also show how it is done: long lines beside short ones, a thought, an aside, an outburst."""
    want, found = pairs(text), []
    for _, title, rows in [c for c in chapters if name and c[0] == stage] or chapters:
        best, cuts = None, [-1, *(n for n, r in enumerate(rows) if r[0] == CHOICE), len(rows)]
        for part in (rows[n:min(n + 16, b)] for a, b in zip(cuts, cuts[1:]) for n in range(a + 1, max(a + 2, b - 13), 2)):
            by, told, said = Counter(w for w, _ in part), [bare(t) for w, t in part if not w], [bare(t) for w, t in part if w]
            if len(part) < 12 or by[''] < 3 or by[ME] < 2 or len(by) < 3 or name and by[name] < 3:
                continue
            style = [sum(len(t) > 35 for t in told) > 1, any(map(MIND.search, told)), any(len(ASIDE.sub('', t)) > 25 for t in said), any(map(ASIDE.search, said)), any('！' in t for t in said), not part[0][0]]
            here = pairs('。'.join(t for _, t in part))
            fit = len(here & want) / (len(here) + 40) ** .5 + .35 * sum(style)
            best = (fit, title, part) if best is None or fit > best[0] else best
        found += [best] if best else []
    return [(title, [(w + '：' if w else '') + t for w, t in part]) for _, title, part in sorted(found, key=lambda x: -x[0])[:most]]


def sayings(chapters, name, stage, text, count=7):
    """(how long somebody speaks, single lines from short to long): some talk in long sentences and some do not, and twelve lines of a scene do not show which. Of lines of
    the same length the one closest to what is to be told is taken."""
    want, lines = pairs(text), []
    for age in (stage, ''):  # as somebody speaks at this age, if enough is known of it
        lines = [t for t in dict.fromkeys(t for at, _, rows in chapters if not age or at == age for w, t in rows if w == name) if len(bare(t)) > 3 and not re.search(r'\{(?!0\}|3\})', t)]
        if len(lines) > 60:
            break
    if len(lines) < 30:
        return '', []
    size, out = {t: len(ASIDE.sub('', bare(t))) for t in lines}, []
    order = sorted(size.values())
    at = lambda share: order[int(share * (len(order) - 1))]
    for goal in map(at, (.15, .35, .55, .72, .85, .93, .98)[-count:]):
        near = [t for t in lines if abs(size[t] - goal) <= max(1, goal // 8) and t not in out and (name != ME or '我' in t or '！' in t)]
        out += [max(near, key=lambda t: (len(pairs(t) & want), bool(ASIDE.search(t)) + ('！' in t) + ('……' in t)))] if near else []
    return f'一句多为 {at(.25)} 至 {at(.75)} 字，每十句有 {round(10 * sum(n > 25 for n in order) / len(order))} 句超过 25 字，最长 {at(.98)} 字上下', out


def beside(author, doc, chapters, who, stage):
    """Who else can say something: whoever writes a chapter has no list of people, and a name nobody knows is refused."""
    import assistant_rules
    known = {str(p.get('name') or ''): p for k, p in doc['persons'].items() if str(k).isdigit() and int(k) > 0}
    if who in craft.drawn() - {0}:
        met = lambda now: Counter(w for at, _, rows in chapters if at == stage or not now for w in {w for names, _ in rows for w in names.split('、')}).most_common(20)
        some = [w for w in dict.fromkeys([*(w for w, n in met(True) if n > 1 or assistant_rules.person(w)), *(w for w, _ in met(False) if assistant_rules.person(w))]) if w in known and w != author._person_name(doc, who)]  # those of this age first
    else:
        some = [str(p.get('name')) for k, p in doc['persons'].items() if author._own(doc, 'persons', k) and str(k) != str(who) and p.get('name')]
    about = lambda w: re.split('[。；]', str(known[w].get('introduction') or ''))[0][:24]
    return [w + (f'（{about(w)}）' if about(w) else '') for w in some if w not in ('', ME)][:7]


def voices(author, pid, row):
    """How everybody in an outline speaks: the card of the handbook for people of the original; of the mod's own what it says of them and has them say."""
    import assistant_rules
    doc, out, events, people = author._load(pid)[1], [], row.get('events') or [], row.get('people') or []
    whom = [str(e.get('who') or '').strip() for e in events]
    more = [n for n in assistant_rules.people_in(' '.join(str(x or '') for x in (*(p.get('part') for p in people), *(e.get('plot') for e in events)))) if n not in KIN or not {*whom} - {'', *KIN}]  # in a story about somebody else “外公” is not the protagonist's
    for name in dict.fromkeys([ME, *(str(p.get('who') or '').strip() for p in people), *whom, *more]):
        who = assistant_rules.person(name)
        if who:
            out.append(f'〈{who}〉\n{assistant_rules.card(who)}')
            continue
        try:
            ident = author._speaker(doc, name) if name not in ('', '旁白', '无') else 0
        except AgentError:  # somebody who only stands over a line
            continue
        if ident > 0:
            person = doc['persons'].get(str(ident)) or {}
            said = [t for k, r in doc['talks'].items() if author._own(doc, 'talks', k) and craft.ints(r.get('roleIds')) == [ident] for t in [craft.words(r)] if len(t) > 5]
            out.append('\n'.join(filter(None, [f"〈{person.get('name') or name}〉", str(person.get('introduction') or ''), said and '在本模组中说过的话：' + '／'.join(_spread(said, 8))])))
    return out[:7]


def scenery(doc):
    """The names of all pictures a script can ask for, the mod's own first. A name that two pictures share asks for none."""
    import asset_labels
    named = {}
    for k, r in (doc.get('backgrounds') or {}).items():
        name = str(asset_labels.asset_name(r or {}, 'background') or '').strip()
        if name and not re.search(r'^(?:场景|编号)? ?\d+$|[【】：:]', name):
            named.setdefault(name, []).append(str(k))
    own = doc['_own'].get('backgrounds', ())
    return sorted((name for name, some in named.items() if len(some) == 1), key=lambda name: named[name][0] not in own)


# ── everything one chapter is written from ──
def _facts(author, pid, outline, key, wish=''):
    """What `material` and `pack` both tell. Fails when the chapter could not be written the way it is set up."""
    doc, found = author._load(pid)[1], outlines.rows(author, pid)
    row = found.get(outlines.pick(found, outline)) or {'events': []}
    n, e = next(((n, e) for n, e in enumerate(row['events'], 1) if e['key'] == str(key)), (0, None))
    if not n:
        raise AgentError(f'大纲中没有代号为“{key}”的一章。', code='bad_argument')
    if e.get('original') not in outlines.EMPTY:
        raise AgentError(f'“{_title(e)}”改写的是原版事件，不按整章编写。', code='bad_argument')
    options, shelf = [c for c in e.get('choices') or [] if c.get('text')], outlines.shelf(author, pid, doc, row)
    told, event = tried(author, pid, shelf, e, [{'text': '……', **({'options': [{'text': c['text']} for c in options]} if options else {})}])
    known, about, code, who = picks(author, doc, row, n), scoring.about(event), int(craft.num(event.get('type'))), int(craft.num(event.get('npc')))
    who, text = who if code not in (30, 60, 62, 131) else 0, '。'.join([_title(e), _plot(e), *(str(c.get('leads') or '') for c in options)])
    chapters, name = _chapters_of(author, doc, who, about['lover'] or code in (520, 522)), author._person_name(doc, who) if who in craft.drawn() - {0} else ''
    return {'doc': doc, 'row': row, 'n': n, 'e': e, 'shelf': shelf, 'told': told, 'event': event, 'known': known, 'owed': owed(row, n, known), 'apart': ends_apart(e, row), 'who': who, 'name': name, 'options': options,
            'stage': about['stage'], 'size': length(author, pid, row, e, event, wish), 'text': text, 'chapters': chapters}


def material(author, pid, outline, key, wish='', said=''):
    """Everything about one chapter for somebody who can look nothing up. Raises before anybody has been asked for a word when its settings are no good. `said`: what the
    author has written to whoever made the outline."""
    f = _facts(author, pid, outline, key, wish)
    doc, row, n, e, told, stage, about = f['doc'], f['row'], f['n'], f['e'], f['told'], f['stage'], f['text']
    before = _before(author, doc, row, n, f['event'])
    seen, brief = {i for i, *_ in before}, 60 if len(row['events']) > 12 else 0
    line = lambda i, x: f'第 {i} 章“{_title(x)}”' + ('：见前文' if i in seen else ('（尚未编写）' if i < n and not outlines.written(doc, x) else '') + f'：{_plot(x, brief)}')
    plan = [f"《{row['title']}》，共 {len(row['events'])} 章", row['premise'] and '故事核心：' + row['premise'], row['tone'] and '基调：' + row['tone'], *(f"人物：{p.get('who', '')}，{p.get('part', '')}" for p in row['people']), *(f'设定：{r}' for r in row['rules'] if r),
            *(line(i, x) for i, x in enumerate(row['events'][:n - 1], 1)), f'第 {n} 章“{_title(e)}”：本章，见后', n < len(row['events']) and '以后的章，只供了解，本章不提前写出：', *(line(i, x) for i, x in enumerate(row['events'][n:], n + 1))]
    voice = [f'“{title}”中的一段：\n' + '\n'.join(lines) for title, lines in samples(f['chapters'], f['name'], stage, about)]
    for name, count in ((f['name'], 7), (ME, 5)):
        how, lines = sayings(f['chapters'], name, stage, about, count) if name else ('', [])
        voice += [f'{name}的台词，{how}：\n' + '\n'.join(f'- {t}' for t in lines)] if lines else []
    things, others = _things(author, pid, doc, ' '.join([about, *(str(e.get(k) or '') for k in ('gains', 'note', 'staging'))])), beside(author, doc, f['chapters'], f['who'], stage)
    asks, rest = lambda some: ' '.join(f'【条件：{p}】' for p in some), [p for some in f['known'].values() for p in some if p not in f['owed']][-8:]
    chapter = [f'第 {n} 章“{_title(e)}”', _begins(told, f['event']), told.get('who') and f"人物：{told['who']}", told.get('place') and f"地点：从{told['place']}开始", others and f"可以插话的人，写全名：{'、'.join(others)}。",
               f'剧情：{_plot(e)}' + ('梗概之外的经过由你补足，不改动设定与结果。' if len(_plot(e)) < 60 else ''), *(f"选项“{c['text']}”：{c.get('leads') or '写出对方的反应'}" for c in f['options']), f['apart'] and '每个选项各有自己的结局，不再汇合。',
               f"收获：{e.get('gains') or '无'}", things and '本模组中有关的物品与开关，给出时写：' + ' '.join(things), e.get('staging') and f"演出：{e['staging']}", e.get('note') and f"备注：{e['note']}",
               f['owed'] and '必须提到之前的选择，每一种各写一两句，前一行写条件：' + asks(f['owed']), rest and '还可以用的条件：' + asks(rest), wish and f'作者对这次编写的要求，优先于大纲以外的说明：{wish}']
    if SPECIAL.search(' '.join(str(e.get(k) or '') for k in ('plot', 'staging', 'note', 'gains'))):
        import assistant_rules
        chapter.append('\n' + ((assistant_rules._book()['topics'].get('剧本格式') or {}).get('text') or ''))
    past = '\n\n'.join(f'{name}\n{text}' for _, name, text in before)
    parts = (('大纲', '\n'.join(filter(None, plan))), ('前文', past and '玩家已经看过以下剧情，本章与它们一致：\n\n' + past), ('原版片段', voice and '学它的语气、节奏与长短，不沿用情节，不照抄句子。\n\n' + '\n\n'.join(voice)), ('作者的原话', said and '作者提出这份大纲时说的话。大纲与它不同的地方以大纲为准，大纲没有写到的细节照它写。\n\n' + said), ('本章', '\n'.join(filter(None, chapter))), ('动笔前', first(f['options'])))
    return {'n': n, 'last': n == len(row['events']), 'title': _title(e), 'text': '\n\n'.join(f'<{name}>\n{text}\n</{name}>' for name, text in parts if text), **f['size'], 'options': [c['text'] for c in f['options']], 'owed': f['owed'], 'apart': f['apart'], 'shelf': f['shelf'], 'chapter': e, 'before': past,
            'rules': [r for r in row['rules'] if r], 'cast': [str(p.get('who') or '').strip() for p in row['people']], 'titles': [w for x in row['events'] for w in (_title(x), *(str(c.get('text') or '') for c in x.get('choices') or []))]}


def pack(author, pid, outline, key):
    """The same in short for the answer of a tool: the chapter, how the one before it ended, one piece of the original, and the call that writes it."""
    f = _facts(author, pid, outline, key)
    doc, row, n, e, told, size = f['doc'], f['row'], f['n'], f['e'], f['told'], f['size']
    card, (few, many), last = outlines.told(row, {e['key']}, doc), scenes(size['high']), next((past for i, _, past in reversed(_before(author, doc, row, n, f['event'])) if i), '')
    how, lines = sayings(f['chapters'], f['name'], f['stage'], f['text'], 4) if f['name'] else ('', [])
    conditions = f['owed'] or [p for some in f['known'].values() for p in some][-4:]
    return '\n'.join(filter(None, [
        f"第 {n} 章“{_title(e)}”，共 {len(row['events'])} 章", json.dumps({**card['events'][0], **{k: card[k] for k in ('rules', 'tone') if card.get(k)}}, ensure_ascii=False), _begins(told, f['event']),
        last and '上一章的结尾：\n' + '\n'.join([x for x in last.split('\n') if x.strip() != '【结束】'][-9:]),
        conditions and ('大纲要求提到之前的选择' if f['owed'] else '之前选过的内容可以写成不同的句子') + '，在那一句之前写：' + ' '.join(f'【条件：{p}】' for p in conditions),
        *(f'口吻参考，原版“{title}”：\n' + '\n'.join(part) for title, part in samples(f['chapters'], f['name'], f['stage'], f['text'], 1)), lines and f"{f['name']}的台词，{how}：\n" + '\n'.join(f'- {t}' for t in lines), first(f['options']),
        f"写 {size['low']} 至 {size['high']} 句，分 {few} 至 {many} 场，每场开头写【背景：…】【气氛：…】，情绪改变的一句在人物后写（难过）一类的词" + ('，选项用大纲的文字' if f['options'] else '') + ('，每一支写到自己的结局，选项末尾写【结束】' if f['apart'] else '') + '。',
        mod_advice.call('create_events', mod=pid, storyline=row['title'], events=[{'key': e['key'], 'script': '……'}])]))


# ── what is missing before it is written ──
def _said(lines):
    """Every line of a script, the ones behind choices as well."""
    for one in (x for x in lines or [] if isinstance(x, dict)):
        yield one
        for o in (o for o in one.get('options') or [] if isinstance(o, dict)):
            yield from _said(o.get('lines'))
            yield from _said(o.get('fail_lines'))


def _dealt(chapter, size, options):
    """The plot of a chapter dealt out to its scenes, one line for each."""
    told, count = sentences((chapter or {}).get('plot')), scenes(size['high'])[1]
    told = told or ['手上正在做的一件事，有人进来打断', '一次误会、迟疑或外来的打断', '事情翻过来，各人怎么收场']
    count = min(count, len(told))
    at = [round(n * len(told) / count) for n in range(count + 1)]
    return '\n'.join(f"第 {n + 1} 场（{round(size['low'] / count)} 至 {round(size['high'] / count)} 句）：{'；'.join(told[at[n]:at[n + 1]])}。" for n in range(count)) + ('选项' + ''.join(quote(o, 40) for o in options) + '各写 5 至 8 句反应，结果看得出不同。' if options else '')


def wanting(author, pid, e, lines, chapter=None):
    """[in words]: what a chapter still lacks before it is written, all of it at once, for one refusal. Nothing for drafts. What is true of every chapter (`first`) is for
    whoever puts the refusal together: several chapters may come in one call."""
    if e.get('state') == '草稿' or not isinstance(lines, list) or not lines:
        return []
    doc, found, enough = author._load(pid)[1], outlines.rows(author, pid), getattr(author, 'enough', False)  # enough: the words are the author's own, or short on purpose
    at, chapter = (outlines.meant(found, e, e.get('storyline') or '') or ('', None)) if chapter is None else (next((k for k, r in found.items() if chapter in r['events']), ''), chapter)
    row = found.get(at) or {}
    n = next((n for n, x in enumerate(row.get('events') or [], 1) if x['key'] == (chapter or {}).get('key')), 0)
    own, options = {**(chapter or {}), **{k: v for k, v in e.items() if k in ('title', 'when', 'who', 'place', 'time', 'condition') and v not in outlines.EMPTY}}, [c['text'] for c in (chapter or {}).get('choices') or [] if c.get('text')]
    own.update({'note': '；'.join(filter(None, (own.get('note'), str(e['note']))))} if e.get('note') else {})
    kind = _settings(author, pid, own)
    out, far, size, every = [], studio_script.longest(lines), length(author, pid, row, own, kind), [*_said(lines)]
    voices, chosen = {str(one['speaker']) for one in every if one.get('speaker') not in (None, '', '旁白', '主角', -1, 0, '-1', '0')}, any(len(one.get('options') or ()) > 1 for one in every)
    told = chapter or kind['type'] in {*TELLS, 71} and (own.get('who') or own.get('when') != '由其他剧情引出' and voices and (chosen or e.get('storyline') and len(voices) > 1))  # what names nobody may be a word in passing; of the original's 147 stories by this rule 6 are over before twelve lines
    if told and far < .6 * size['least'] and not enough:
        out.append(f"一次只看到 {far} 句，这一章应有 {size['low']} 至 {size['high']} 句。按场写足，每一场先写你怎么来的、来干什么，再用你来我往的对话和发生的事推进，不用一句旁白带过：\n{_dealt(chapter, size, options)}")
    asks = {outlines._bare(o.get('text')): (o, one) for one in every for o in one.get('options') or [] if isinstance(o, dict)}
    lost = [o for o in options if outlines._bare(o) not in asks]
    if lost:
        out.append(f'大纲写明的选项{"".join(quote(o, 40) for o in lost)}没有写进剧本。写在引出选择的一句下面，以“- ”开头，文字不改。')
    elif chapter and ends_apart(chapter, row):
        ways = [asks[outlines._bare(o)] for o in options]
        loose = [o['text'] for o, one in ways if one is not lines[-1] and o.get('rejoin') is not False and not o.get('next_event') or studio_script.longest(o.get('lines')) < 8]  # it goes on to what all of them see, or is over at once
        if loose:
            out.append(f'选项{"".join(quote(o, 40) for o in loose)}要写到自己的结局：选项末尾写【结束】，每一支不少于 8 句，末句用旁白。')
    due = owed(row, n, picks(author, doc, row, n)) if n else []
    if due and not any(one.get('condition') for one in every):
        out.append('大纲要求提到之前的选择，剧本没有写到。每一种各写一两句，在那一句之前写：' + ' '.join(f'【条件：{p}】' for p in due))
    if told and far > 19 and not enough and sum(one.get('speaker') in (None, '', '旁白', -1, '-1') for one in every) > ALL_TOLD * len(every):
        out.append(f'{len(every)} 句里大半是旁白，人物很少开口。原版的旁白多占三成到四成半：要紧的事由在场的人你一言我一语说出来，写成“人物：台词”，旁白只留动作和你的反应。')
    if far > 19 and not enough and sum(bool(one.get('speaker')) for one in every) > 7 and not any(one.get('expression') or one.get('expressions') for one in every):  # a journey told by the narrator alone has nobody to feel anything
        out.append('没有一句写了情绪。情绪改变的那一句，在人物后加一个词，如“梁超杰（难过）：……”，其余的句子不加。')
    return out


def sent_back(name, mark, lacks, fresh, again=True):
    """What one chapter goes back with: everything `wanting` has found, once; its length a second time when it comes again as short as it was (`again`: not in edit
    mode). The third time it is written. `fresh`: takes marks and says which of them nobody has left yet."""
    size = re.match('一次只看到 (\\d+) 句', lacks[0]) if lacks else None
    if lacks and fresh([mark]):
        fresh([f'{mark} {int(size[1]) + n}' for n in range(-2, 3)] if size else [])  # a line more or less is no work on it
        return f'“{name}”还差以下内容：\n' + '\n'.join(f'{n}. {x}' for n, x in enumerate(lacks, 1))
    if size and again and not fresh([f'{mark} {size[1]}']) and fresh([mark + ' 再']):
        return f'“{name}”仍只有 {size[1]} 句，几秒就看完了。按以下场次写足后再提交，只有作者原话要求短篇时才在 note 写“短篇”：\n' + lacks[0].split('：\n', 1)[-1]
    return ''


# ── where a short one has room ──
def places(author, pid, doc, event):
    """[{'say', 'after'}], the best one first: where 8 to 14 more lines would do most for a chapter. `before` stands in place of `after` where several ways lead to a question.
    Lines that were put in later have higher numbers than what follows: such a place is not named again."""
    chain, talks, options = author._chain(doc, event), doc['talks'], doc['options']
    row, chapter = next(((r, e) for r in outlines.rows(author, pid).values() for e in r['events'] if outlines.written(doc, e) == int(event)), ({}, {}))
    at, words = {t: n for n, t in enumerate(chain)}, {t: craft.words(talks[str(t)]) for t in chain}
    real = lambda t: [o for o in choices(talks[str(t)]) if str(o) in options]
    onward = lambda t: next((x for x in ids(talks[str(t)].get('nextTalk')) if x in at), None)
    grown = lambda t: onward(t) is not None and any(later < onward(t) for later in chain[at[onward(t)] + 1:] if later // 1000 == onward(t) // 1000)
    free = lambda t: words[t] and not choices(talks[str(t)]) and not talks[str(t)].get('check') and not grown(t)
    narrator = lambda t: not any(p >= 0 for p in craft.ints(talks[str(t)].get('roleIds')))
    to = lambda t: f'，写到能接上{quote(words[t])}为止' if t and words[t] else ''
    ask, plot, out = next((t for t in chain if len(real(t)) > 1), None), [(s, pairs(s)) for s in sentences(chapter.get('plot')) if len(pairs(s)) > 4], []
    ways = [(o, set(author._walk(doc, ids(options[str(o)].get('talkId'))))) for o in real(ask)] if ask else []
    meet = set.intersection(*(way for _, way in ways)) if ways else set()
    met, aside = [t for t in chain if t in meet], {t for _, way in ways for t in way} - meet
    for t in sorted(chain, key=lambda t: t in aside):  # one line tells what the outline wants to be seen; first where everybody comes by
        if narrator(t) and onward(t) and free(t) and any(len(p & pairs(words[t])) >= .5 * len(p) for _, p in plot):
            out.append({'say': f'{quote(words[t], 30)}用一句旁白带过了大纲中的一件事。把它演出来，写 8 至 14 句：在场的人、你来我往的对话、你当时怎么想、中间出的岔子{to(onward(t))}。', 'after': t})
    if ask:
        for o, way in sorted(ways, key=lambda x: len(x[1])):
            mine = [t for t in chain if t in way - meet]
            if mine and len(mine) < 6 and free(mine[-1]):
                out.append({'say': f'选择{quote(craft.words(options[str(o)]))}之后只有 {len(mine)} 句。接着{quote(words[mine[-1]])}写 8 至 14 句：当场的反应、主角的回答、只有选了这一项才会发生的事{to(met[0] if met else None)}。', 'after': mine[-1]})
        if at[ask] < 14:
            seen, chosen, ahead = pairs('。'.join(words.values())), pairs(json.dumps(chapter.get('choices') or [], ensure_ascii=False)), [t for t in chain if ask in author._following(doc, t)]
            idea = next((s for s, p in plot if len(p & seen) < .5 * len(p) and len(p & chosen) < .3 * len(p)), '')  # what the outline has and nobody has told yet
            out.append({'say': f'选项之前只有 {at[ask]} 句，问题来得太早。在{quote(words[ask])}之前写 8 至 14 句：先写你们手上正在做的事，让人物说出、做出在意这件事的地方' + (f'，可以展开大纲中的{quote(idea, 40)}' if idea else '') + '。', **({'after': ahead[0]} if len(ahead) == 1 and not real(ahead[0]) else {'before': ask})})
        last = next((t for t in reversed(met) if free(t)), None)
        if last and len(met) < 4 and not ends_apart(chapter, row):
            out.append({'say': f'几种选择汇合之后只有 {len(met)} 句就结束了。接着{quote(words[last])}写 8 至 14 句收尾：这件事留下的麻烦或好处，末句写你接下来去做什么、还有什么没想通。', 'after': last})
    common = [t for t in (chain[:at[ask]] if ask else chain) if free(t)] or [t for t in met if free(t)]
    turn = min(common, key=lambda t: abs(at[t] - (at[ask] if ask else len(chain)) / 2), default=None)  # in the middle of what everybody sees, never between a question and its answers
    if turn and turn not in [p.get('after') for p in out]:
        out.append({'say': f'中段没有转折。在{quote(words[turn])}之后写 8 至 14 句：你先想错一件事，或有人进来打断，再由发生的事翻过来{to(onward(turn))}。', 'after': turn})
    return out


# ── does it read like the original? ── counted on 302 chapters of its ten main people and on 43 that models wrote; tests/test_chapter.py says how to count again
ASIDE = re.compile('[（(][^（）()]{1,24}[）)]')
HE, PUTS = re.compile('[他她](?![们俩])'), re.compile('[他她]把')
THEM, FICTION = re.compile('主角|他们俩|(?<![你们这那他她])两个人'), re.compile('故事|漫画|画|电影|剧|戏')  # the narrator speaks of the player as of somebody else
MIND = re.compile('你[^。！？]{0,16}(?:觉得|以为|想[着起到了去问说看要]|[心本正还]想|决定|打算|不禁|忍不住|好奇|担[心忧]|搞不懂|不懂|明白|不知|知道|意识到|发现|注意到|感[到觉]|猜|怀疑|后悔|心虚|犹豫|纠结|期待|[害生]怕|庆幸|疑惑|满腹|一头雾水|'
                  '恍然|好笑|无[奈语]|心[里中头]|内心|脑[海子]|回想|记得|忘|惊讶|吃惊|震惊|惊喜|愣|紧张|尴尬|不好意思|松了|羡慕|开心|高兴|生气|难过|失落|愧疚)')
ALL_TOLD, HALF = .65, .5  # none of the 274 chapters about people has more narration than the first, one in nine more than the second; over the first a text is brought down to the second
REPORTS = re.compile('[“"「].{2,}[”"」]|说|问|答|告诉|解释|抱怨|嘟囔|嚷|喊|提起|讲|劝|催|念叨|道歉|承认|坦白|叮嘱|嘱咐|打听|商量|吵')  # narration that tells what could be heard
HOW = {
    '旁白比例': '把这几句改成在场的人自己说出来，写成“人物：台词”，一句可以换成两三句你来我往的话；旁白只留动作和你的反应，不再转述。好：“梁超杰：（翻遍口袋）完了，我的饭卡呢？！”坏：“梁超杰说饭卡不见了，急得直跺脚。”',
    '玩家称呼': '旁白里的玩家永远是“你”，两个人在一起时写“你们”。好：“你们同时把头低了下去。”坏：“两个人同时把头低了下去。”',
    '旁白句长': '把这几句各写到 35 至 60 字：从“你”写起，说清正在做的事、当时怎么想、紧跟着怎么了，用“于是”“没想到”“只好”连成一句，不添新情节；其余的句子不加长。'
            '好：“你本想装作没看见，没想到他抓起书包就往外跑，你只好丢下扫了一半的地，跟着追下楼去。”坏：“他低下头，手指在表格上划。”',
    '旁白主语': '这几句一半改成从“你”写起，写你看见以后怎么想、怎么做；其余用人名或发生的事开头，不连着两句写同一个人的动作。好：“你完全搞不懂状况，只好继续盯着阿婆。”坏：“他耸耸肩，转身往楼梯口走。”',
    '主角想法': '在这几句里写出你此刻的猜测、误会、打算或窘态，用“你以为”“你正想”“你搞不懂”“你只好”起头，不解释别人的心思。好：“你以为他要还书，手都伸出去了。”坏：“他把手攥紧了，又慢慢松开。”',
    '重复句式': '留下一句，其余换掉：让事情往前走一步，有人进来、东西坏了、要迟到了，或写你的反应，不换成另一个手上的小动作。好：“铃一响，你到嘴边的话只好咽了回去。”坏：“他把卷子对折，再对折。”',
    '台词句长': '把这几句各写到 25 至 50 字：一口气说完事情的来历、理由或歪理，可以跑题；其余的不加长，紧跟着的回应反而可以只用一两个字。好：“班长那字你也知道，不修炼几百年是看不懂他的鬼画符的。”坏：“知道。”“我想了三个晚上。”“这回是我自己在想。”',
    '台词口气': '这几句换一种收法：急了用“！”“？！”，被抢话用“——”，心虚写成“我、我”，拖长用“……”；隔几句在台词前加一处神态，如（挠头）（小声）。好：“（挠头）我、我落在家里忘带了……”坏：“对。你没叫。”',
    '主角情绪': '让主角在这几句里着急、嘴硬、猜错，或说出自己想要什么、怕什么，用上叹号；连着两句短问时，第二句改成猜测或抱怨。好：“不行！我妈要是知道了，我这个月的零花钱就没了！”坏：“空着也行。”'}


def bare(words):
    """What a player sees of a line: no tags, no signs of a script, two letters where the game puts a name."""
    return re.sub(r'\s+', '', re.sub(r'\{\d+\}', '某某', re.sub('<[^>]*>|【[^】]*】', '', str(words or ''))))


def _spread(some, count):
    """So many of them, evenly from the first to the last."""
    some = [*some]
    return some if count >= len(some) else [some[int((n + .5) * len(some) / count)] for n in range(count)]


def _longest(words, some, count):
    """The longest lines, none right behind another as long as there are enough."""
    out, some = [], sorted((n for n in some if words[n][-1:] not in '？?' and len(words[n]) > 5), key=lambda n: -len(words[n]))
    for gap in (1, 0):
        for n in some:
            if len(out) < count and all(abs(n - o) > gap for o in out):
                out.append(n)
    return sorted(out)


def prose(rows, fresh=False):
    """[{'sign', 'say', 'rows', 'how'}]: what sets a text off from the original, what differs most first. One of the seven signs proves nothing: only two and more are
    reported, which is so in 2 of 100 chapters of the original. `fresh`: a model has just written it, and models stop as soon as nobody complains. Then one sign is
    enough, a text is held against what three of four chapters of the original reach, and as many lines are named as it takes to get there. Besides them, and always:
    narration that forgets who the player is (1 of 100 chapters of the original, every fourth of a weak model) and people who hardly ever speak (none of 274 chapters
    about people; a journey the narrator tells alone is a form of its own)."""
    told = {n: t for n, r in enumerate(rows) for t in [bare(r[1])] if t and not r[0]}
    said = {n: t for n, r in enumerate(rows) for t in [bare(r[1])] if t and r[0] not in ('', CHOICE)}
    words, mine = {n: ASIDE.sub('', t) for n, t in said.items()}, [n for n in said if rows[n][0] == ME]
    many, talk, own, those = len(told), len(said), len(mine), lambda some, fits: {n for n in some if fits(n)}
    wide, he, puts, mind = those(told, lambda n: len(told[n]) > 35), those(told, lambda n: HE.match(told[n])), those(told, lambda n: PUTS.search(told[n])), those(told, lambda n: MIND.search(told[n]))
    full, stop, aside, loud = those(said, lambda n: len(words[n]) > 25), those(said, lambda n: words[n][-1:] == '。'), those(said, lambda n: words[n] != said[n]), those(mine, lambda n: '！' in words[n])
    most, longest = max(map(len, told.values()), default=0), max(map(len, words.values()), default=0)
    # a line written anew may put several things right: the ones with most faults come first, the same ones in every finding
    worst = sorted(told, key=lambda n: (-(n in he) - (n in puts) - ('你' not in told[n]) - (n == max(told)), -len(told[n])))
    among = lambda some: lambda k: sorted([n for n in worst if n in some][:k])
    asks = [b for a, b in zip(mine, mine[1:]) if b not in loud and all(words[n][-1:] in '？?' and len(words[n]) < 13 for n in (a, b))]  # the second of two short questions
    calm = [n for n in mine if n not in loud and n not in asks]
    least, of = lambda share, count: -int(-share * count // 1), lambda n: f'只有 {n} 句' if n else '没有一句'
    strange = sorted(those(told, lambda n: '你' not in told[n] and THEM.search(told[n]) and not FICTION.search(told[n])))
    wrong, out = [{'sign': '玩家称呼', 'say': f'有 {len(strange)} 句旁白把玩家写成了旁人；原版的旁白始终称玩家为“你”。', 'rows': strange, 'how': HOW['玩家称呼']}] if strange else [], []
    if many + talk > 19 and talk > 2 and many > ALL_TOLD * (many + talk):  # first what tells of words, then what is long; the first and the last line stay the narrator's
        some = sorted([*told][1:-1], key=lambda n: (not REPORTS.search(told[n]), -len(told[n])))[:many - int(HALF * (many + talk))]
        wrong.append({'sign': '旁白比例', 'say': f'{many + talk} 句里有 {many} 句旁白，人物很少开口；原版的旁白多占三成到四成半，人物剧情没有一章超过六成半。', 'rows': sorted(some), 'how': HOW['旁白比例']})
    for sign, enough, hit, lack, count, lines, say in (  # hit: hardly ever so in the original; lack: so many lines are missing to be like most of it
            ('旁白句长', many > 7, not wide, least(.27, many) - len(wide), many, among(set(told) - wide), f'{many} 句旁白里{of(len(wide))}超过 35 字，最长 {most} 字；原版十句里有四句。'),
            ('旁白主语', many > 7, len(he) >= .25 * many, len(he) - max(1, int(.06 * many)), many, among(he), f'{many} 句旁白里有 {len(he)} 句以“他”“她”开头，像在看别人；原版二十句里有一句。'),
            ('主角想法', many > 9, not mind, least(.12, many) - len(mind), many, among(set(told) - mind), f'{many} 句旁白里{of(len(mind))}写到主角的想法；原版五六句里有一句。'),
            ('重复句式', True, len(puts) > 1, len(puts) - 1, many, among(puts), f'有 {len(puts)} 句旁白写成“他把……”“她把……”；原版一章里最多一句。'),
            ('台词句长', talk > 14, longest < 30, least(.13, talk) - len(full), talk, lambda k: _longest(words, set(said) - full, k), f'{talk} 句台词里{of(len(full))}超过 25 字，最长 {longest} 字；原版四五句里有一句，每章都有人一口气说上四五十字。'),
            ('台词口气', talk > 14, len(stop) >= .7 * talk, max(len(stop) - int(.56 * talk), least(.12, talk) - len(aside)), talk, lambda k: _spread(sorted(stop - aside or stop), k),
             f'{talk} 句台词里有 {len(stop)} 句以句号收尾，{of(len(aside))}带神态；原版以句号收尾的不到一半，五句里有一句带神态。'),
            ('主角情绪', own > 7, not loud and not aside & set(mine), least(.08, own) - len(loud), own, lambda k: sorted([*asks[:k + 1], *_spread(calm, max(0, k + 1 - len(asks)))]), f'主角 {own} 句台词里{of(len(loud))}带叹号，只在问和劝；原版五句里有一句。')):
        if enough and (hit or fresh and lack > 0):
            out.append((bool(hit), max(1, lack) / count, {'sign': sign, 'say': say, 'rows': lines(max(1, lack)), 'how': HOW[sign]}))
    return wrong + ([found for *_, found in sorted(out, key=lambda x: x[:2], reverse=True)] if fresh or len(out) > 1 else [])


# ── what only shows over several chapters ──
TWIST = re.compile('原来|没想到|居然|竟然|不料|谁知|以为|其实|奇怪|恍然大悟|大吃一惊|吓了?一跳|真的假的|错觉|可惜|不巧|误会|出乎意料|意外')
ONWARD = re.compile('你|后来|从此|之后|以后|最后|最终|终于|直到|第二天|几天|于是|就这样|总算|结束|回(?:到|了)?家|回到|离开|约好|决定|只好|原来|果然|没想到')  # a last line that tells more than what can be seen
SAYING = re.compile('^(?:你?说|问|答|告诉|劝|安慰|夸|鼓励|承认|否认|坦白|隐瞒|实话|解释|反驳|认同|质疑|支持|道歉|认个?错|先认错|回答|反问|调侃|讲|赞同|强调|质问|询问|直接问|请教)|[。！？~]$|^(?:我|你|他|她|没事|不许|不会|别|喜欢|好啊|好呀|好看|行)|，')
STOCK = {'对折、折好': '对折|折好|叠好', '一下一下': '一下(?:一下|，又一下|、又一下)', '影子': '影子', '拖得很长': '[拖拉]得[很老]?长', '张了张嘴': '张了张[嘴口]', '没人应': '没人应|没有人(?:说话|应|接)', '揣': '揣', '喉结': '喉结', '指节': '指节'}  # what models fall back on


def across(chapters):
    """[{'say', 'events', 'how'}] for [(event, title, rows)] in the order of a storyline: what a reader notices only after several chapters. Each of these is so in less
    than 4 of 100 stretches of five chapters about one person in the original. Chapters under 20 lines are passed over: a call or a short talk is no chapter."""
    some = [(event, str(title or event), [(r[0], bare(r[1])) for r in rows if bare(r[1])]) for event, title, rows in chapters]
    some = [c for c in some if sum(who != CHOICE for who, _ in c[2]) > 19]
    told, last = lambda c: [t for who, t in c[2] if not who], lambda c: next(r for r in reversed(c[2]) if r[0] != CHOICE)
    line = lambda c, sign: quote(next(t for t in told(c) if re.search(sign, t)), 16)
    called = lambda found: '、'.join(quote(title) for _, title, _ in found)

    def asked(c):
        """The choices of a chapter, those of one question together."""
        out = [[]]
        for who, t in c[2]:
            if who == CHOICE:
                out[-1].append(t)
            elif out[-1]:
                out.append([])
        return [q for q in out if len(q) > 1]

    def within(fits, need, size):
        """The chapters this is true of where they stand closest together: at least `need` of `size` that follow each other."""
        best = max(([c for c in some[n:n + size] if fits(c)] for n in range(max(1, len(some) - size + 1))), key=len)
        return best if len(best) >= need else []
    again = {word: within(lambda c: any(re.search(sign, t) for t in told(c)), 2, 5) for word, sign in STOCK.items()}
    out = []
    for found, say, how in (
            (within(lambda c: not any(TWIST.search(t) for _, t in c[2]), 3, 4), lambda f: f'{called(f)}从头到尾没有一次意外，没有出现“原来”“没想到”“以为”一类的话，重要的事一开头就说明了。',
             '每章让你先想错一件事，过了半章再由一件事翻过来；开头先写手上正在做的另一件事。好：你看见有人抢阿婆的钱，喊着要报警，后来才知道那是她的孙子。'),
            (within(lambda c: not last(c)[0] and not ONWARD.search(last(c)[1]), 3, 5), lambda f: f'{len(f)} 章都停在一个画面或别人的动作上：' + '；'.join(quote(c[1]) + quote(last(c)[1], 20) for c in f) + '。',
             '最多留下一章，其余把最后一句改成写你：接下来去做什么、还有什么没想通、出了什么糗，或用“后来”交代一句。好：“你一脑浆糊地上完了这两节课。”'),
            (within(lambda c: bool(asked(c)) and all(SAYING.search(o) for q in asked(c) for o in q), 2, 5), lambda f: f'{called(f)}的选项只有说法不同，没有做法不同：' + '；'.join('／'.join(asked(c)[0]) for c in f) + '。原版七成的选择是去做一件事。',
             '改成两件不同的事，例如“追上去”与“留下来收拾”。两支不必一样长，只有选了它才会看到的内容要不同，后面用得上。'),
            (within(lambda c: any(PUTS.search(t) for t in told(c)), 3, 5), lambda f: f'{len(f)} 章的旁白都写“他把……”“她把……”：' + '；'.join(quote(c[1]) + line(c, PUTS) for c in f) + '。', '只留一处，其余写你的反应，或让一件事打断这一刻，不换成另一个手上的小动作。'),
            ([c for c in some if any(c in found for found in again.values())], lambda f: '同一个手势或画面反复出现：' + '；'.join(f'“{word}”见于' + '、'.join(quote(c[1]) + line(c, STOCK[word]) for c in found) for word, found in again.items() if found) + '。',
             '每一种一条剧情线只留一次，其余换成你的反应或一件事，不换成另一个手势。'),
            (within(lambda c: len({w for who, _ in c[2] if who not in ('', CHOICE) for w in who.split('、')}) < 3, 3, 3), lambda f: f'{called(f)}都只有两个人说话。原版一章平均五六个人开口。',
             '每章加一两个会插嘴或捣乱的旁人，并先定一件正在做、会出岔子的事，如数人头、收作业、修东西，让心事从这件事里带出来。')):
        out += [{'say': say(found), 'events': [event for event, *_ in found], 'how': how}] if found else []
    return out
