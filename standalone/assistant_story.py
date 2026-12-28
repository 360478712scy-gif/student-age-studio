"""Story mode: what is made up from nothing is agreed on before it is written — a plan for a passage, an idea and then an outline
for a story. What the author has already said, or has told the assistant to go ahead with, waits for nobody.

What they agreed to stays in force. An outline is kept with the mod, its chapters are only written from its latest
version, and it never changes behind the author's back. In edit mode nothing of this stands in the way.
"""
import json
import re

import assistant_rules
import studio_outline as outlines

WORK = {'story': '剧情模式', 'edit': '编辑模式'}
TOLD = {'story': '剧情模式。新写的剧情先用 propose 提交方案、思路或大纲，作者同意后再写入；作者说清了内容的改动直接写。步骤见专题“剧情流程”。',
        'edit': '编辑模式。按作者的要求直接修改模组；没有写明的条件、效果与数值按专题“编辑惯例”补全，不主动扩写剧情。'}
KINDS = ('方案', '思路', '大纲', '作者已说清')
BASIS = ('给了大纲', '给了成文', '要求直接写', '只改说清楚的地方')
YES = [{'id': 'yes', 'label': '确认'}, {'id': 'no', 'label': '不采用'}]
THREE = [{'id': 'write', 'label': '确认并编写'}, {'id': 'only', 'label': '仅确认大纲'}, {'id': 'no', 'label': '不采用'}]


# ── the author's words ──
FREELY = re.compile(r'直接(?:写|改|加|补|动手|动笔|编写|开写|生成)(?![在给上下到进满信过错了着])|(?:不用|不必|不需要|无需|无须|用不着|别|不要)(?:再|来|先|特意)?(?:等|问|找|经过?|给|跟|和)?我?(?:的|看|一下)?(?:确认|同意|点头|批准|过目|审核?|商量|请示)|(?:不用|不必|无需|别|不要)(?:再|老|总|来|先|都)?(?:问我|找我|给我看)'
                    r'|(?:不用|不必|不需要|无需|无须|别|不要|跳过|省[掉了]?)(?:再|先|出|写|列|给|做|交|提交|搞|弄)*(?:什么)?(?:大纲|思路|方案)')
AGREES = re.compile(r'^\W*(?:(?:嗯+|哦|噢|那|就)[，,、 ]*)*(?:大纲|思路|方案|整体|总体)?(?:好(?=$|[的吧呀啊嘞哒啦，。,.!！~、 ])|行(?=$|[吧的啊呀，。,.!！~ ])|可以(?!换|不|再|说|想|考虑|先|是)|要(?=$|[的，。,.!！ ])|OK|没问题|没意见|同意|确认(?!一下)|通过|采用|就这样|就这么|不错|挺好|很好|写吧|开始(?=$|[写编吧，。])|直接写|对[，。,!！ ]|是的|赞)'
                    r'|(?:其余|其他|其它|别的|剩下)[^，。]{0,8}(?:可以|不变|没问题|就这样|不动|同意|照旧|不用改|都行|都好)|(?:就|照|按)(?:这|那|此|上面)[^，。]{0,6}(?:写|来|办|做|定)|直接写|写吧', re.I)
DISAGREES = re.compile(r'(?:重新|重)(?:写|来|想|出|设计|构思)|换(?:掉|(?:一?个|成?别的)(?=$|[，。,.!！吧]|思路|想法|故事|方向|题材|大纲|方案))|再想想|别写|先别|先不|不行|不对|不好|不喜欢|不要这|不合适|推翻|算了|不采用|等等|等一下|放一放|先(?:让我|给我)?看|给我看|[？?]\s*$|吗[？?。]?\s*$')
LATER = re.compile(r'(?:先|暂时|暂)(?:别|不要?|不用)(?:急着)?(?:动|写|编)[^，。；！？]*|(?:只|仅|先)(?:确认|定)[^，。]{0,4}大纲|大纲先(?:这样|定)')  # the outline is fine, the chapters can wait
ORDER = re.compile(r'直接|不用(再)?(问|确认|给|出)|别(再)?问|无需|开始|写吧|可以|确认|继续|接着|同意|没问题|就这样|就这么|按(这|此|上面|我|大纲|你|方案|思路)|照(这|此|着)|^(好|行|嗯|对|是|要|ok)', re.I)
GO_ON = re.compile(r'\W*(?:(?:好的?|嗯|行|可以|请|那)\W*)?(?:继续|接着|往下|再试|重试|再来一?次)[^，。]{0,6}\W*')
SHORT = re.compile(r'短[一点些]|简短|精简|精炼|短篇|短小|(?:别|不要|不用|不必)(?:写)?(?:得|的)?(?:太|那么|这么)?(?:长|多)|(?:几|两三|三五|三四|四五)句(?:话)?(?:就|即可|带过|左右)|点到为止|一笔带过')
LENGTH = re.compile(rf'[^，。；！？\n]*(?:{assistant_rules.COUNT}|多少)(?:至|到|来|多|-|~|～)?{assistant_rules.COUNT}? ?(?:句|行|字)[^，。；！？\n]*|[^，。；！？\n]*(?:短[一点些]|长[一点些]|短篇|简短|精简|篇幅)[^，。；！？\n]*')


def agrees(words):
    """Whether what somebody typed on a card is a yes, with or without a wish behind it."""
    return bool(AGREES.search(words.strip())) and not DISAGREES.search(words)


def wish(words):
    """What is to be different, once the yes itself is left out."""
    return any(len(re.sub(r'\W', '', FREELY.sub('', AGREES.sub('', LATER.sub('', c.strip()))))) > 2 for c in re.split(r'[，。；！？,;!?\n]+', words))


def _spoken(session):
    """What the author has said in this answer: the message, and what they typed on the cards since."""
    items = session.data['items']
    since = max((n for n, i in enumerate(items) if i['k'] == 'user'), default=0)
    return [str(i.get('text' if i['k'] == 'user' else 'answer') or '') for i in items[since:] if i['k'] == 'user' or i['k'] == 'ask' and i.get('free')]


def freely(assistant, session):
    """Whether the author has said that nobody has to ask them: now, or as a rule that holds for good."""
    if any(assistant_rules.wants(FREELY, assistant_rules.bare(t), assistant_rules.OVER) for t in _spoken(session)):
        return True
    try:
        rules = assistant.memory.state(session.data['project'])['rows'] if getattr(assistant, 'memory', None) else ()
    except OSError:
        return False
    return any(r['kind'] == 'rule' and r['on'] and r['scope'] in ('all', session.data['project']) and assistant_rules.wants(FREELY, r['said'] or r['text'], assistant_rules.OVER) for r in rules)


def length(session, tool='', given=None):
    """(what the author has said about how long it is to be, whether nobody may be asked for more lines): not when it shall be short, not of the author's own
    words, and in edit mode not of an event that was there before."""
    texts = [assistant_rules.bare(t) for t in _spoken(session)]
    said = '；'.join(m[0].strip() for t in texts for m in LENGTH.finditer(t))[:200]
    enough = any(assistant_rules.wants(SHORT, t, assistant_rules.OVER) for t in texts) or theirs(session)
    if way(session) == 'edit' and tool != 'create_events' and not enough:
        about, rows = (given or {}).get('event'), next((r for f, r in (getattr(session.ledger, 'files', None) or {}).items() if f.endswith('/EvtCfg.json')), {}) if getattr(session, 'ledger', None) else {}
        new = {k for k, change in rows.items() if change[0] is None}
        enough = not (str(about) in new if about else new)
    return said, enough


def _error(text, code='error'):
    import studio_agent
    return studio_agent.AgentError(text, code=code)


def way(session):
    return session.data.get('work') if session.data.get('work') in WORK else 'story'


def turn(session):
    """The number of the author's message that is being answered."""
    return sum(1 for i in session.data['items'] if i['k'] == 'user')


def _agree(session, new, outline=None, **more):
    session.data['agreed'] = {'at': turn(session), 'new': bool(new), **({'outline': outline} if outline else {}), **more}


def theirs(session):
    """Whether what is being written are the author's own words: nobody goes over them or asks for more."""
    agreed = session.data.get('agreed') or {}
    return agreed.get('basis') == '给了成文' and agreed.get('at') == turn(session)


# ── outlines this conversation knows ──
def _rows(assistant, session):
    import studio_author
    return outlines.rows(studio_author.Author.around(assistant.server.store), session.data['project'])


def _light(assistant, session):
    """Just the events of the mod, to tell which chapters are written."""
    store = assistant.server.store
    events = store.editing_rows(store.project(session.data['project']), 'EvtCfg')
    return {'events': events, '_own': {'events': set(events)}}


def _version(told):
    """What the author can change in an outline. Which event a chapter has become is the editor's own doing."""
    return {**told, 'events': [{k: v for k, v in e.items() if k != 'written_as'} for e in told.get('events') or []]}


def seen(session, key, row):
    session.data.setdefault('outlines', {})[str(key)] = _version(outlines.told(row))


def _current(session, key, row):
    before = session.data.get('outlines', {}).get(str(key))
    return bool(before) and _version(before) == _version(outlines.told(row))


def notes(assistant, session):
    """For the next message: which outlines the mod has, and what the author has changed in one that was already read."""
    if not session.data['project']:
        return []
    try:
        found, doc = _rows(assistant, session), _light(assistant, session)
    except Exception as error:  # a damaged file must not keep a message from being sent
        assistant.server.error_logs.write(error, operation='AI 助手：读取大纲')
        return []
    out, names = [], [outlines.brief(k, r, doc) for k, r in found.items()]
    said = '、'.join(f"《{b['title']}》（编号 {b['id']}，{b['state']}，共 {b['chapters']} 章，已写 {b['written']} 章）" for b in names)
    if said and said != session.data.get('outlined'):
        out.append(f'本模组的剧情大纲：{said}。写其中的章节前用 get_outline 读取，按已确认的内容写。')
    session.data['outlined'] = said
    for key, row in found.items():
        before = session.data.get('outlines', {}).get(key)
        if before and not _current(session, key, row):
            changed = outlines.changes(outlines.clean(before), row)
            if not changed:  # only agreed to, or taken back
                out.append(f"作者已{'确认大纲' if row['state'] == outlines.AGREED else '把大纲改回草稿：'}《{row['title']}》（编号 {key}）。")
                seen(session, key, row)
                continue
            keys = {c['key'] for c in changed if c.get('key')}
            out.append(f"作者修改了大纲《{row['title']}》，以此为准：" + json.dumps({'changes': changed, **outlines.told(row, keys)} if keys else {'changes': changed, **{k: v for k, v in outlines.told(row).items() if k != 'events'}}, ensure_ascii=False))
            seen(session, key, row)
    return out


def named(assistant, session):
    """Titles and people of the mod: naming them says nothing about what is to be told."""
    store = assistant.server.store
    rows = lambda table: store.editing_rows(store.project(session.data['project']), table).values()
    return [str(v).strip() for table in ('EvtCfg', 'PersonCfg') for r in rows(table) if isinstance(r, dict) for v in (r.get('title'), r.get('name'), *(r.get('nicknames') or [])) if v]


def cast(assistant, session, text, context):
    """Whom the handbook has a card of among those who speak in the event that is open or named in the message."""
    import studio_author
    author = studio_author.Author.around(assistant.server.store)
    doc = author._load(session.data['project'])[1]
    here = {str(i.get('id')) for i in context.get('items') or [] if i.get('table') == 'EvtCfg'}
    here = {e for e in here if e in doc['events']} or {k for k, r in doc['events'].items() if r.get('title') and f"《{r['title']}》" in text}
    who = [p for k, t in doc['talks'].items() if k.isdigit() and str(int(k) // 1000) in here for p in t.get('roleIds') or []] if 0 < len(here) < 4 else []
    return list(dict.fromkeys(filter(None, (assistant_rules.person(author._person_name(doc, p)) for p in dict.fromkeys(who) if isinstance(p, int) and p > 0))))[:3]


def late(assistant, session, ident, value):
    """The card of a plan, an idea or an outline that is answered when nobody waits for it any more. The answer is kept, and what it agrees to holds for the
    message that comes next."""
    index = next((n for n, i in enumerate(session.data['items']) if i['k'] == 'ask' and i.get('form') and i['id'] == ident and i.get('answer') == ''), None)
    if index is None or not value:
        return
    item = session.data['items'][index]
    item['answer'] = value
    if item['form'] == 'plan' and item['kind'] == '方案' and (value == 'yes' or value != 'no' and agrees(value)):
        session.data['agreed'] = {'at': turn(session) + 1, 'new': True}
    if item['form'] == 'outline' and value != 'no':
        row = _rows(assistant, session).get(str(item['outline']))
        if row and row['state'] == outlines.AGREED:
            seen(session, item['outline'], row)
        elif row and value not in ('yes', 'write', 'only') and agrees(value):
            session.data['settled'] = {'outline': item['outline'], 'words': value, 'at': turn(session) + 1}
    assistant.publish({'s': session.id, 'i': index, 'item': item})
    session.save()


CONFIRMED = re.compile(r'\s*确认(方案|思路|大纲)(?:《(.+?)》)?，')


def confirmed(assistant, session, text):
    """The words the window sends for a card that was answered late, and an agreement whose answer was cut off before anything came of it. Returns (lines,
    topics of the handbook or None)."""
    said, now = CONFIRMED.match(text), turn(session)
    if said:
        card = next((i for i in reversed(session.data['items']) if i['k'] == 'ask' and i.get('kind') == said[1] and (not said[2] or i['title'] == said[2]) and i.get('answer') in ('', 'yes')), None)
        if card and card['answer'] == '':
            late(assistant, session, card['id'], 'yes')
        if card and said[1] == '方案':
            _agree(session, True)
            return [f"作者已确认方案《{card['title']}》，按它写入，不必再提交。"], _plan(card['text'])
        return (['作者已确认思路。按思路写大纲，用 propose（kind“大纲”）提交。'], ['大纲写法']) if card and said[1] == '思路' else ([], None)
    half = session.data.get('settled')
    row = _rows(assistant, session).get(str(half['outline'])) if half else None
    if half and (row is None or row['state'] == outlines.AGREED and not row.get('next')):  # done on the outline page
        session.data.pop('settled')
    elif half and (half['at'] == now or row['title'] in text or GO_ON.fullmatch(text) or NEXT.search(assistant_rules.bare(text))):
        half['at'] = now
        return [f"作者同意了大纲《{row['title']}》（编号 {half['outline']}），并提出意见：{half['words']}\n先用 propose 把意见写进大纲，只写要改的章；提交后随即生效，不再请作者确认。"], ['大纲写法']
    agreed, items = session.data.get('agreed') or {}, session.data['items']
    asked = [n for n, i in enumerate(items) if i['k'] == 'user']
    since = {i['k'] for i in items[asked[-2]:]} if len(asked) > 1 else set()
    if agreed.get('at') == now - 1 and agreed['new'] and (GO_ON.fullmatch(text) or text == items[asked[-2]].get('text')) and ('changes' not in since or since & {'error', 'note'}):  # nothing had come of it, or not all
        _agree(session, True, agreed.get('outline'))
        return ['作者之前同意的内容仍然有效，接着写入。'], []
    return [], None


NEXT = re.compile(r'大纲|[下后前]一?章|第.{1,3}章|这.{0,2}章|剩[下余]|其余|余下|接着|继续|往下|开始|写完|全部写')
WRITES = re.compile(r'写(?![得的了过错])|编(?!辑|号|码)|续|接着|继续|往下|开始')
ASKS = re.compile('怎么样|好不好|如何|什么|几章|多少|[有够].{0,4}[吗么？?]$')  # about a story, not for it
OUTLINE_ITSELF = re.compile(r'(改|调|补|加|删|换|重|新|另|出|列|拟|做)[^，。；,;]{0,10}大纲|大纲[^，。；,;]{0,12}(改|调|补|加|删|换|重)|(新|另)[^，。；,;]{0,6}(剧情线|故事|支线)')
HERE = re.compile('[这那]一?[段句幕场个]|当前|选中')


def at_hand(assistant, session, text, context=None):
    """Chapters of an agreed outline are asked for: which there are, and who writes them, comes with the message. Returns (lines, topics of the handbook
    or None when it is about something else)."""
    said = assistant_rules.bare(text)
    if not (NEXT.search(said) and WRITES.search(said)) or ASKS.search(said) or OUTLINE_ITSELF.search(said) or 'sync' in assistant_rules.about(text) or not (re.search(r'大纲|章|写|剧情', said) or session.data.get('outlines') or any(i['k'] == 'write' for i in session.data['items'])):  # a bare “go on” may be about anything
        return [], None
    try:
        found, doc = _rows(assistant, session), _light(assistant, session)
    except Exception as error:  # a damaged file must not keep a message from being sent
        assistant.server.error_logs.write(error, operation='AI 助手：读取大纲')
        return [], None
    agreed, drafts = ({k: r for k, r in found.items() if (r['state'] == outlines.AGREED) == yes} for yes in (True, False))
    mine = [k for k, r in drafts.items() if r['events'] and not r.get('next') and (r['title'] in text or not agreed and len(drafts) == 1 and '大纲' in said)] if re.search('大纲|章', said) and not any(r['title'] in text for r in agreed.values()) else []
    if len(mine) == 1:  # whoever wants it written has agreed to it
        agreed = {mine[0]: _by_words(assistant, session, mine[0], drafts[mine[0]])}
    quoted, titles = set(re.findall('《([^》]*)》', text)), lambda r: {r['title'], *(e.get('title') for e in r['events'])}
    hits = [k for k, r in agreed.items() if r['title'] in text] or [k for k, r in agreed.items() if quoted & titles(r)]
    if not hits:
        if quoted or HERE.search(said) or any(i.get('table') == 'EvtCfg' for i in (context or {}).get('items') or []) and not re.search('大纲|章', said):  # some other event is meant
            return [], None
        hits = [k for k, r in agreed.items() if not all(outlines.written(doc, e) for e in r['events'])]
    if len(hits) != 1:
        return [], None
    row = agreed[hits[0]]
    ours, theirs = _open(row, doc)
    if not ours and not theirs:
        return [f"大纲《{row['title']}》各章都已写成。要增加章节时，先用 propose 改大纲。"], None
    lines, listed = [], lambda some: '、'.join(f"第 {n} 章“{e.get('title') or e['key']}”（{e['key']}）" for n, e in enumerate(row['events'], 1) if e in some)
    if ours:
        lines.append(f"作者要求编写已确认的大纲《{row['title']}》（编号 {hits[0]}），尚未写成：{listed(ours)}。整章用 write_chapters 交给编辑器编写：outline={hits[0]}，chapters 写要写的章的 key，作者的补充要求写进 wish；随后用一句话结束回复，不要自己写这些章。")
    if theirs:
        lines.append(f"改动原版剧情的章由你按大纲修改：{listed(theirs)}。" + json.dumps(outlines.told(row, {e['key'] for e in theirs}, doc), ensure_ascii=False))
        seen(session, hits[0], row)
    return lines, [*CHANGING, *['人物 ' + n for n in _cast(row)][:4]] if theirs and not ours else []


def _by_words(assistant, session, key, row):
    """An outline that was still a draft is agreed to: its chapters are asked for."""
    import studio_author
    author, final = studio_author.Author.around(assistant.server.store), {**row, 'state': outlines.AGREED}
    with assistant.server.location_lock:
        outlines.put(author, session.data['project'], key, row, final)
    assistant.publish({'t': 'data', 's': session.id, 'project': session.data['project'], 'tables': [], 'files': [outlines.FILE]})
    return final


CHANGING = ('原版剧情', '改动对话', *assistant_rules.SMALL)  # what a change to the original's own dialogue takes


def _open(row, doc):
    """(chapters the editor can write, chapters that change an original event and stay with the conversation), as far as they are not written yet"""
    rest = [e for e in row['events'] if not outlines.written(doc, e)]
    return [e for e in rest if e.get('original') in outlines.EMPTY], [e for e in rest if e.get('original') not in outlines.EMPTY]


def _cast(row):
    return list(dict.fromkeys(filter(None, map(assistant_rules.person, [*(p.get('who') for p in row['people']), *(e.get('who') for e in row['events'])]))))


# ── before lines are written ──
def _chapters(found, events, storyline=''):
    """{outline: chapters} the events of one call belong to, or None when one of them belongs to no agreed outline."""
    out = {}
    for x in events:
        hit = outlines.meant(found, x, storyline)
        if not hit:
            return None
        out.setdefault(hit[0], []).append(hit[1])
    return out


def gate(h, tool, given):
    """Why these lines may not be written yet, or ''. A single line and anything but text never waits, and nothing waits that the author has
    described themselves or has asked for without a plan."""
    s = h.session
    texts = [x for x in assistant_rules.spoken(given)[0] if len(x.strip()) > 3]
    if not s.data['project'] or tool not in assistant_rules.SPEECH or len(texts) < 2:
        return ''
    whole, agreed, known = tool == 'create_events', s.data.get('agreed') or {}, {}
    if whole and s.data.get('write'):
        return '尚未写入。这些章在本次回复结束后由编辑器逐章编写。用一句话结束本次回复。'
    if tool in assistant_rules.GOES_OVER and assistant_rules.only_polish(s):  # their own words gone over: nothing new to agree on
        return ''
    if whole:
        found = _rows(h.assistant, s)
        events = [e for e in given.get('events') or [] if isinstance(e, dict)]
        half = _half(s)
        if half and str(half['outline']) in found and _chapters({str(half['outline']): found[str(half['outline'])]}, events, given.get('storyline')):
            return f"尚未写入。作者同意了大纲《{found[str(half['outline'])]['title']}》并要求改动：{half['words']}\n先把改动写进大纲：{_call(outline=half['outline'], events=[{'key': '……'}])}，提交后随即生效。"
        known = {k: r for k, r in found.items() if r['state'] == outlines.AGREED}
        mine = _chapters(known, events, given.get('storyline')) if known else None
        if mine and agreed.get('at') == turn(s) and agreed.get('only') in mine:
            return '尚未写入。这份大纲暂不编写，由作者决定何时开始。用一句话说明大纲已保存。'
        old = [k for k in mine or {} if not _current(s, k, known[k])]
        if old:
            for k in old:
                seen(s, k, known[k])
            guides = _writing(s, [n for k in old for n in _cast(known[k])]) if way(s) == 'story' else ''  # everything at once: what is written is sent again only once
            return '尚未写入。以下是作者确认的大纲。整章可用 write_chapters 交给编辑器编写；由你直接写时，核对各章的触发条件、剧情与选项，按它写好后再提交。\n\n' + '\n'.join(json.dumps(outlines.told(known[k]), ensure_ascii=False) for k in old) + (f'\n\n{guides}' if guides else '')
        if mine:
            _agree(s, True, next(iter(mine)))
            return ''
    elif str(given.get('event') or '').isdigit():
        found = _rows(h.assistant, s) if agreed.get('at') != turn(s) and way(s) == 'story' else {}
        if any(str(e.get('original') or '') == str(given['event']) for r in found.values() if r['state'] == outlines.AGREED for e in r['events']):
            return ''
    if way(s) != 'story' or agreed.get('at') == turn(s) and (agreed['new'] or not whole):
        return ''
    words = _plain(assistant_rules.request(s))
    if len(words) > 40 and sum(_plain(x) in words for x in texts) > .6 * len(texts):  # copied from what the author has given
        _agree(s, True, basis='给了成文')
        return ''
    if freely(h.assistant, s):
        _agree(s, True)
        return ''
    if not whole and len(texts) <= 2 * described(h.assistant, s):  # as much as they have described themselves
        return ''
    return ('尚未写入。剧情模式下，由你构思的剧情需要作者先同意。\n'
            '- 补一段、改一段：用 propose 提交方案。\n'
            '- 新的事件或剧情线：用 propose 提交大纲；作者只给了想法时先交思路。\n'
            '- 作者已经给出成文，或在之前的对话中要求直接写：用 propose，kind 写“作者已说清”，said 逐字摘录原话，随后再次提交。')


def described(assistant, session):
    """How much of what is to be told the author has said themselves, in letters; 0 for next to nothing."""
    known = named(assistant, session)
    n = max(assistant_rules.tells(t, known) for t in [assistant_rules.request(session), *_spoken(session)])
    return n if n > 2 else 0


# ── propose ──
def _guides(session, names):
    return assistant_rules.hand(session, names)


def _reply(answer, guides=''):
    return {'_content': [{'type': 'text', 'text': json.dumps(answer, ensure_ascii=False)}, *([{'type': 'text', 'text': '<handbook>\n' + guides + '\n</handbook>'}] if guides else [])]}


def _writing(session, people):
    """What writing takes: how it is done, and the cards of those who will speak, the protagonist among them."""
    return _guides(session, [*assistant_rules.WRITING, *['人物 ' + n for n in dict.fromkeys(['主角', *people])][:6]])


def _not_yet(answer, more=None):
    if not answer:
        return _reply({'answer': '作者暂时没有回复。', **(more or {}), 'next': '不要写入。用一句话说明内容已提交，等作者答复。'})
    if answer == 'no':
        return _reply({'answer': '作者没有采用。', **(more or {}), 'next': '不要写入。用一句话询问希望改成怎样。'})
    return _reply({'answer': '作者的意见：' + answer, **(more or {}), 'next': '按意见修改后再次提交' + (f"，只写要改的章：{_call(outline=more['outline'], events=[{'key': '……'}])}。" if more else '。')})


def _half(session):
    """The outline the author has agreed to in this answer as soon as their wish is in it: {outline, words}, or nothing."""
    half = session.data.get('settled') or {}
    return half if half.get('at') == turn(session) else None


def _plan(text):
    """What a passage takes that was agreed on as a plan."""
    return ['写作规范', *assistant_rules.DECIDE[2:], *['人物 ' + n for n in dict.fromkeys(['主角', *assistant_rules.people_in(text)])][:5]]


def _call(**given):
    """A call of propose for an outline, ready to be made."""
    return 'propose ' + json.dumps({'kind': '大纲', **given}, ensure_ascii=False)


def _plain(text):
    return re.sub(r'[\s，。！？、；：,.!?;:“”"\'‘’（）()《》…—\-~·]+', '', str(text or '')).lower()


def _said(h, a):
    """The author has already said it: their own words open the way, no card is shown."""
    s, said, basis = h.session, _plain(a.get('said')), a.get('basis')
    words = [_plain(assistant_rules.request(s))] + [_plain(i.get('text')) for i in s.data['items'] if i['k'] == 'user'] + [_plain(i.get('answer')) for i in s.data['items'] if i['k'] == 'ask' and i.get('free')]
    last = next((i for i in reversed(s.data['items']) if i['k'] == 'user'), {})
    if not said or not any(said in w for w in words):
        raise _error('said 须逐字摘录作者在本次对话中说过的话。作者没有说过时，请提交方案、思路或大纲。')
    if basis not in BASIS:
        raise _error('请在 basis 中写明依据：' + '、'.join(BASIS) + '。')
    if len(said) < {'给了大纲': 60, '给了成文': 20}.get(basis, 0) and not last.get('files'):
        raise _error('摘录的内容不足以构成大纲或成文。请摘录完整的大纲或正文；作者只给了想法时，先提交思路或大纲。')
    if basis == '要求直接写' and not ORDER.search(str(a.get('said')).strip()):
        raise _error('摘录中没有要求直接写的话。请先提交思路或大纲，由作者确认。')
    half = _half(s)
    if half:  # their yes to an outline with a wish behind it: first it goes into the outline
        return _reply({'answer': '作者已同意大纲。', 'outline': half['outline'], 'next': f"先把作者要求的改动写进大纲：{_call(outline=half['outline'], events=[{'key': '……'}])}，提交后随即生效。"})
    if basis == '给了大纲':
        return _reply({'answer': '请把作者的大纲存进模组。', 'next': '把原文整理成大纲，文字照抄，补齐触发字段，用 propose 提交，kind 写“大纲”。作者确认后由编辑器逐章编写。'}, _guides(s, ['大纲写法']))
    _agree(s, basis != '只改说清楚的地方', basis=basis)
    people = assistant_rules.people_in(str(last.get('text') or '') + str(a.get('said')))
    guides = {'给了成文': lambda: _guides(s, assistant_rules.WRITING[1:]), '要求直接写': lambda: _writing(s, people)}.get(basis, lambda: _guides(s, [*assistant_rules.SMALL, *['人物 ' + n for n in people][:4]]))
    return _reply({'answer': '可以开始写。', 'next': ('照抄作者的文字，不改字、不增删；' if basis == '给了成文' else '以作者的原话为准，') + '没有提到的触发条件、演出与效果由你补全，交付时说明补了什么。'}, guides())


def _gist(p):
    """What a problem is about, without the names and numbers in it: a chapter that is called something else has not got a new problem."""
    return p['key'], re.sub(r'“[^”]*”|\d+', '', p['problem'])


def _again(s, given, ident):
    """An outline that went back a moment ago needs not be sent as a whole again: what is sent now is laid over it, chapter by chapter."""
    kept = getattr(s, 'kept', None)
    name = lambda v: str(v or '').strip().strip('《》')
    if not kept or given.get('text') or name(ident) not in ('', kept['key'], name(kept['row']['title'])) or name(given.get('title')) not in ('', name(kept['row']['title'])):
        return given, ident
    key, events, row = kept['key'] if kept['old'] is not None else None, [e for e in given.get('events') or [] if isinstance(e, dict)], kept['row']
    if events and all(e.get('plot') or e.get('change') or e.get('link') for e in events) and (given.get('title') or not any(e.get('key') for e in events)):  # everything is there once more
        return given, key
    by = {str(e['key']): e for e in events if e.get('key')}
    laid = [{**e, **outlines.beside(e, by.pop(e['key'], {}))} for e in row['events']]
    gone = [e['key'] for e in (kept['old'] or {}).get('events') or [] if e['key'] not in {x['key'] for x in row['events']}]
    return {**{k: row[k] for k in (*outlines.HEAD, 'people', 'rules') if row.get(k) not in outlines.EMPTY}, **given, 'events': [*laid, *by.values(), *(e for e in events if not e.get('key'))],
            **({'remove': [*gone, *(given.get('remove') or [])]} if gone or given.get('remove') else {}), 'order': given.get('order') or [e['key'] for e in row['events']]}, key


def _outline(h, a):
    """The outline is saved as a draft and shown as cards; the author edits it there or on its own page and agrees. What only the assistant can put right
    goes back to it first, everything at once."""
    s, author, helper = h.session, h.get_studio(), h.assistant
    pid = s.data['project']
    if not pid:
        raise _error('编辑器中没有打开模组，大纲无处保存。')
    if s.data['mode'] == 'read':
        raise _error('当前为“仅讨论”，大纲不能存入模组。请把大纲写在回复中，由作者切换修改方式后再提交。')
    given, ident = _again(s, {k: a[k] for k in (*outlines.HEAD, 'people', 'rules', 'events', 'remove', 'order', 'text', 'from_events') if a.get(k) is not None}, a.get('outline'))
    with helper.server.location_lock:
        key, before, row = outlines.laid(author, pid, given, ident)
        doc = author._load(pid)[1]
        tied, loose = outlines.tie(author, doc, pid, key, row, before)
        ties = {**({'linked': tied} if tied else {}), **({'notes': loose} if loose else {})}
        problems, shown = outlines.check(author, pid, row), {**before, **before['next']} if before and before.get('next') else before
        was = {_gist(p) for p in outlines.check(author, pid, shown)} if problems and shown else set()
        problems, earlier = [p for p in problems if _gist(p) not in was], [p for p in problems if _gist(p) in was]  # what was wrong before is not what this change has to answer for
        back = _back(s, author, pid, key, before, row, problems, doc, a)
        if back:
            return back
        if problems:  # shown as it is: a time that is no number would stand on the card as nonsense
            for e in row['events']:
                if isinstance(e.get('time'), dict):
                    e['time'] = {k: v for k, v in e['time'].items() if k not in ('from', 'to') or str(v).isdigit()}
            problems = [p for p in outlines.check(author, pid, row) if _gist(p) not in was]
        kept, waits = outlines.settled(before, row)
        outlines.put(author, pid, key, before, kept)
        ours, theirs = _open(row, doc)
    _show(h)
    ties |= {**({'problems': problems} if problems else {}), **({'notes': loose + [f"“{p['event']}”原来就有的问题，不是这次修改带来的，告诉作者即可：{p['problem']}" for p in earlier[:4]]} if earlier else {})}
    if kept['state'] == outlines.AGREED and not waits and kept['events'] != before['events']:  # only events were tied to their chapters: nothing to agree to
        return {'answer': '大纲内容没有改变，已确认的版本仍然有效。', 'outline': int(key), **ties}
    half, (message, *cards), words = s.data.get('settled') or {}, _spoken(s), ' '.join(_spoken(s))
    if str(half.get('outline')) == key and _small(shown or row, row):  # they have agreed in words, and what they wanted to be different is in it now
        answer, words = 'write', half['words']
    elif freely(helper, s):
        only = 'sync' in assistant_rules.about(message) or before and OUTLINE_ITSELF.search(assistant_rules.bare(message))  # it was about the outline, not about its chapters
        answer = 'only' if only and not any(map(agrees, cards)) else 'write'
    else:
        answer, words = helper.ask(s, {'form': 'outline', 'kind': '大纲', 'title': row['title'], 'outline': int(key), 'row': row, **({'was': outlines.changes(before, row)} if waits else {}), **({'problems': problems} if problems else {}), 'options': THREE if ours else YES, 'free': True}), ''
    if str(half.get('outline')) == key:
        s.data.pop('settled')
    answer = _clicked(THREE if ours else YES, answer)
    typed = answer if answer not in ('', 'yes', 'write', 'only', 'no') else ''
    if typed and agrees(LATER.sub('', typed)):
        words, answer = typed, 'then' if wish(typed) else 'write'
    if LATER.search(words) and answer == 'write':
        answer = 'only'
    with helper.server.location_lock:  # as it is now: the author may have edited every chapter meanwhile
        now = outlines.rows(author, pid).get(key)
        if now is None:
            return _not_yet('no')
        if not answer and now['state'] == outlines.AGREED and 'next' not in now:  # agreed to on the outline page
            answer = 'only'
        agreed, shown = answer in ('yes', 'write', 'only'), outlines.patched(now, {**now['next'], 'whole': True}) if now.get('next') else now
        changed = outlines.changes(row, shown)
        if agreed:
            final = {**{k: v for k, v in shown.items() if k != 'next'}, 'state': outlines.AGREED}
            if final != now:
                outlines.put(author, pid, key, now, final)
        elif answer == 'no' and waits:
            outlines.put(author, pid, key, now, {k: v for k, v in now.items() if k != 'next'})
    more = {'outline': int(key), **ties, **({'author_changed': changed, 'latest': outlines.told(final if agreed else shown, {c['key'] for c in changed if c.get('key')})} if changed else {})}
    _show(h)
    if answer != 'no':
        seen(s, key, final if agreed else shown)
    if answer == 'then':  # a yes with a wish: the outline is theirs as soon as the wish is in it
        s.data['settled'] = {'outline': int(key), 'words': typed, 'at': turn(s)}
        return _reply({'answer': '作者同意大纲，并要求改动：' + typed, **more, 'next': f"把改动写进大纲再提交一次，只写要改的章：{_call(outline=int(key), events=[{'key': '……'}])}。提交后随即生效，不再请作者确认。"})
    if not agreed:
        return _not_yet(answer, more)
    return _settled(h, key, final, 'only' if answer == 'only' else 'write' if ours else 'yes', more, theirs, asked=not words or bool(typed))


def _clicked(options, answer):
    """The words of a button, typed, are a click on it."""
    return next((o['id'] for o in options if re.sub(r'\W', '', answer) == o['label']), answer)


def _small(before, row):
    """Whether two versions are the same story with something put right: a new one is shown again, whatever was agreed to."""
    touched = {c['key'] for c in outlines.changes(before, row) if c.get('key')}
    return len(touched) <= max(2, len(row['events']) // 2)


def _back(s, author, pid, key, before, row, problems, doc, a):
    """What goes back to the assistant before the author sees anything: what cannot be played, twice at most, and once what the original does in another way
    and what an outline that follows the story has to be compared with."""
    s.advised, out = getattr(s, 'advised', set()), {}
    s.tries = getattr(s, 'tries', 0) + 1 if problems else 0
    if problems and s.tries < 3:
        out['problems'] = problems
    follows = a.get('from_events') not in (*outlines.EMPTY, False)
    if follows and ('compare', key) not in s.advised:
        s.advised.add(('compare', key))
        out |= {'compare': outlines.compared(author, doc, row), 'compareNote': '设置、选项与先后已按写成的事件更新。plot、leads 与 premise、people、rules 不会自动改写：逐章对照 script（台词，【】为选项），把不符的改掉。'}
    if not follows and key not in s.advised and not (before and before['state'] == outlines.AGREED):
        s.advised.add(key)
        advice = outlines.advice(author, pid, row)
        out |= {'advice': advice['advice'], **({'fix': _call(events=advice['fix'])} if advice.get('fix') else {})} if advice.get('advice') else {}
    if not out:
        s.tries, s.kept = 0, None
        return None
    s.kept = {'key': key, 'old': before, 'row': row, 'sent': a}
    guide = '' if follows else _guides(s, ['大纲写法'])
    out['next'] = '大纲还没有交给作者。' + ('照 fix 提交，其余几处一并写进去，' if 'fix' in out else f"把以上几处改好后再次提交，只写要改的章：{_call(events=[{'key': '……'}])}，") + '没有提到的沿用这次的内容。' + ('' if 'problems' in out else '都相符时不写 events 再提交一次即可。' if follows else '作者原话要求如此的，不写 events 再提交一次即可。')
    return _reply(out, guide) if guide else out


def _settled(h, key, final, answer, more, theirs, asked):
    """The author has agreed. The editor writes the chapters as soon as this answer is over; what changes the original's own dialogue stays with the assistant."""
    s, who = h.session, '作者已确认大纲' if asked else '大纲已生效，不需要再确认'
    left = '、'.join(f"“{e.get('title') or e['key']}”" for e in theirs)
    if answer == 'write':
        import assistant_writer
        from studio_agent import AgentError
        try:
            assistant_writer.begin(h.assistant, s, key, wish=length(s)[0])
        except AgentError as error:  # said in the words the author would read
            _agree(s, False, key, only=key)
            return _reply({'answer': who + '。', **more, 'notStarted': error.message, 'next': '编写没有开始，原因见 notStarted。能由你改好的，用 propose 改好大纲后以 write_chapters 开始；否则用一句话告诉作者。'})
        _agree(s, False, key)
        rest = f'{left}改动原版剧情，等各章写好后由你按大纲修改。' if left else '作者还要求的短信、动态等，说明在各章写好后继续。' if assistant_rules.about(_spoken(s)[0]) & {'phone', 'things'} else ''
        return _reply({'answer': who + '，由编辑器逐章编写。', **more, 'next': '用一句话说明大纲已确认、编写即将开始，然后结束本次回复。不要自己写这些章。' + rest})
    if answer == 'only':
        _agree(s, False, key, only=key)
        return _reply({'answer': who + ('，暂不编写。' if asked else '。'), **more, 'next': '不要编写其中的章。作者还要求了别的事就接着做，否则用一句话说明大纲已保存，可在大纲页或对话中开始编写。'})
    _agree(s, True, key)
    if theirs:
        return _reply({'answer': who + '。', **more, 'next': f'按大纲修改原版剧情：{left}。先用 adopt_original 取入模组，保留大纲写明的句子与选项。'}, _guides(s, [*CHANGING, *['人物 ' + n for n in _cast(final)][:4]]))
    return _reply({'answer': who + '。', **more, 'next': '各章都已写成，没有需要编写的内容。用一句话说明大纲改了什么。'})


def _show(h):
    h.assistant.publish({'t': 'data', 's': h.session.id, 'project': h.session.data['project'], 'tables': [], 'files': [outlines.FILE]})


def propose(h, a):
    kind = a.get('kind')
    if kind == '作者已说清':
        return _said(h, a)
    if kind == '大纲':
        return _outline(h, a)
    s, text = h.session, str(a.get('text') or '').strip()
    if not text:
        raise _error(f'请在 text 中写明{kind}。')
    answer = h.assistant.ask(s, {'form': 'plan', 'kind': kind, 'title': str(a.get('title') or kind)[:60], 'text': text[:6000], 'options': YES, 'free': True})
    answer = _clicked(YES, answer)
    words = '' if answer == 'yes' else answer
    if words in ('', 'no') and answer != 'yes' or words and not agrees(words):
        return _not_yet(answer)
    straight = bool(words) and assistant_rules.wants(FREELY, assistant_rules.bare(words), assistant_rules.OVER)  # “可以，直接写吧，不用大纲”
    if kind == '思路' and not straight:
        return _reply({'answer': f'作者同意思路，并提出意见：{words}' if words else '作者已确认思路。', 'next': f'按思路{"与意见" if words else ""}写成大纲，用 propose（kind“大纲”）提交。'}, _guides(s, ['大纲写法']))
    _agree(s, True)
    if kind == '思路':
        return _reply({'answer': '作者同意思路，要求直接编写：' + words, 'next': '不必提交大纲。按思路与意见用 create_events 写足全文，同一条线写相同的 storyline。'}, _writing(s, assistant_rules.people_in(text)))
    return _reply({'answer': f'作者同意方案，并提出意见：{words}' if words else '作者已确认方案。', 'next': ('照意见调整后直接写入，不必再次提交，' if words else '按方案写入，') + '不增加方案以外的内容。'},
                  _guides(s, _plan(text)))


def tools():
    from assistant_tools import _tool
    text, texts, rows = {'type': 'string'}, {'type': 'array', 'items': {'type': 'string'}}, {'type': 'array', 'items': {'type': 'object'}}
    return [_tool('propose', '提交方案', '由你构思的剧情，写之前交给作者确认。kind：方案（补一段、改一段，text 百字以内）；思路（作者只给了想法，text 150 至 300 字）；大纲（新事件与剧情线，写进 events，字段见 read_guide(topic="大纲写法")；改已有大纲时写 outline 与要改的章）。大纲确认后由编辑器逐章编写。作者已给出大纲、成文或要求直接写时，kind 写“作者已说清”，basis 写依据，said 逐字摘录原话。',
                  {'kind': {**text, 'enum': list(KINDS)}, 'text': text, 'basis': {**text, 'enum': list(BASIS)}, 'said': text, 'outline': {'type': ['string', 'integer'], 'description': '编号或标题'}, 'title': text, 'premise': text, 'tone': text,
                   'people': {**rows, 'description': '[{"who","part"}]'}, 'rules': texts, 'events': {**rows, 'description': '各章：key、title、plot、choices 与触发字段'},
                   'from_events': {'description': 'true：让大纲与写成的剧情一致'}, 'remove': texts, 'order': texts}, ['kind'])]


def read_guide(h, a):
    return assistant_rules.looked_up(h.session, a.get('topic'))


CALLS = {'propose': {'run': propose, 'free': True}, 'read_guide': {'run': read_guide, 'free': True}}
