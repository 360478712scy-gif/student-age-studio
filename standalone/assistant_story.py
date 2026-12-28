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
# Nothing is shown first when the author has said so, in a clause that is about just that: “好感加多少不用问我” and “旁白直接写动作” say nothing of an outline.
NEED = '(?<!先)(?:不用|不必|不需要|无需|用不着|别|不要)(?:再|老|总|都|每次)*'
AHEAD = '以后|每次|写|新|剧情|故事|支线|[之以]?前|的|都|就|也|请|帮我|给我|你|我|可以|那|然后|全程'
LINES = '改|加|补|台词|对话|对白|旁白|句子?|几句|一?段|结尾|开头|这|里'  # a few lines instead of a story


def _free(whole):
    """(what turns down the outline or the confirmation in so many words, a bare “write it”, the same with what is to be written)"""
    ahead, shown = f"(?:{AHEAD if whole else AHEAD + '|' + LINES})*", '大纲' if whole else '大纲|思路|方案'
    show = '(?:给我|给|看|出|写|列|做|提交|交)*'
    return [re.compile(f'{ahead}(?:{x})') for x in (
        f'(?:{NEED}{show}(?:{shown})|(?:跳过|省[掉去略]?)(?:{shown})|(?:{shown})[就可以都]*(?:{NEED}{show}|跳过|省[掉去略]?|免)|{NEED}(?:等|经过?|让)?我?的?(?:确认|同意|过目|批准|审核?))[了吧]*',
        f'(?:(?:{NEED}(?:问|找|给)我看?|直接(?:帮我|给我)?' + ('(?:编?写|开写|动笔)(?:正文|剧情|出来|完|就|行|好|可以)*' if whole else '(?:写|改|加|补|动手)(?:上|进去|出来|就|行|好|可以)*') + ')[了吧]*)+',
        '直接(?:帮我|给我)?' + ('写(?:一[条段个篇]|[两三四五]章).*(?:线|剧情|故事|事件|戏)' if whole else '(?:写|改|加|补)上?[一两二三几四五].*'))]


FREE = {whole: _free(whole) for whole in (True, False)}
OUTLINE = re.compile(r'(?:写|编|出|列|拟|做|给|看|改|调|补|加|删|换|重|新|另)[^，。；,;]{0,10}大纲|大纲(?![^，。；,;]{0,4}不)[^，。；,;]{0,12}(?:改|调|补|加|删|换|重|写|给)')  # it is the outline that is asked for
SHORT = re.compile(r'短[一点些]|简短|精简|精炼|短篇|短小|(?:别|不要|不用|不必)(?:写)?(?:得|的)?(?:太|那么|这么)?(?:长|多)|(?:几|两三|三五|三四|四五)句(?:话)?(?:就|即可|带过|左右)|点到为止|一笔带过')
SIZE = re.compile('每|章|篇|全文|正文|剧情|整条|全线|左右|上下|以[内上下]|之内|约|大概|最多|最少|至少|不超过|不到|控制|总共|一共|加起来|合计')  # “八百字左右”, not “八百字检讨”


def spared(text, whole=True):
    """Whether the outline or the confirmation is turned down in so many words: “不用给我看大纲”, “不用等我确认”."""
    return any(FREE[whole][0].fullmatch(c) for c in assistant_rules.clauses(text))


def waived(text, whole=True, rule=False):
    """Whether the author has said that nobody has to show them anything first. `whole`: before a story of its own, else before a few lines. `rule`: it comes from
    the memory and has to name what it is about."""
    said, (_, straight, told) = assistant_rules.clauses(text), FREE[whole]
    return spared(text, whole) or any(straight.fullmatch(c) or not rule and told.fullmatch(c) for c in said) and not (rule and whole and not re.search('剧情|故事|支线', text)) and not assistant_rules.wants(OUTLINE, assistant_rules.bare(text), assistant_rules.OVER)


def _names(row):
    """An outline and its chapters as a message may call them."""
    return [(row['title'], '本线'), *((e['title'], f'第{n}章') for n, e in enumerate(row['events'], 1) if e.get('title'))]


def asks(text, row, shown=False):
    """(whether chapters of this outline are to be written now, whether it is told that it is this outline). One “先别写” outweighs everything else. `shown`: its card is
    what the author has just looked at, so “可以了，写吧” can mean nothing else."""
    said = [(c, assistant_rules.heard(c)) for c in assistant_rules.clauses(text, _names(row))]
    if any(kind == 'later' or kind == 'held' and not assistant_rules.CHAPTER.search(c) for c, kind in said):
        return False, False
    orders = [c for c, kind in said if kind in ('go', 'some')]
    return bool(orders), bool(orders) and (shown or any(re.search('大纲|本线', c) for c in [*orders, *(c for c, kind in said if kind in ('yes', 'only'))]))


def answered(words, row=None, left=()):
    """What somebody has typed on a card instead of pressing a button: `write` (a yes), `then` (a yes with a wish), `only` (a yes, but nothing is to be written yet), `wait` (they
    have not decided) or `says` (an opinion, and no yes in it). With it the numbers of the chapters they want, None for all. `left`: those that are not written."""
    said = [(c, assistant_rules.heard(c)) for c in assistant_rules.clauses(words, _names(row) if row else ())]
    kinds = {kind for _, kind in said}
    if 'later' in kinds or kinds == {'held'}:
        return 'wait', None
    if not kinds & {'yes', 'only', 'go', 'on', 'some'}:
        return 'says', None
    if '' in kinds:
        return 'then', None
    if any(kind == 'held' and not assistant_rules.CHAPTER.search(c) for c, kind in said) or 'only' in kinds and not kinds & {'go', 'on', 'some'}:
        return 'only', None
    some, off = ({n for c, kind in said if kind == which for n in assistant_rules.chapters(c, left)} for which in ('some', 'held'))
    keys = (some if 'some' in kinds else {*left}) - off
    return ('write', None if keys == {*left} else sorted(keys)) if keys or not left else ('only', None)


def _spoken(session):
    """What the author has said in this answer: the message, and what they typed on the cards since."""
    items = session.data['items']
    since = max((n for n, i in enumerate(items) if i['k'] == 'user'), default=0)
    return [str(i.get('text' if i['k'] == 'user' else 'answer') or '') for i in items[since:] if i['k'] == 'user' or i['k'] == 'ask' and i.get('free')]


def freely(assistant, session, whole=True):
    """Whether nothing has to be shown first: the author says so now, or it is a rule that holds for good."""
    if any(waived(t, whole) for t in _spoken(session)):
        return True
    try:
        memory = assistant.memory.state(session.data['project']) if getattr(assistant, 'memory', None) else {'on': False}
    except OSError:
        return False
    return memory['on'] and any(r['kind'] == 'rule' and r['on'] and r['scope'] in ('all', session.data['project']) and waived(r['said'] or r['text'], whole, True) for r in memory['rows'])


def _sized(clause):
    """Whether a clause says how long it is to be, in words studio_chapter counts by."""
    import studio_chapter
    if studio_chapter.OTHER.search(clause) or re.search('开头|结尾', clause):
        return False
    return bool(studio_chapter.SHORT.search(clause) or re.search('长[一点些]|[写加更]长|篇幅', clause) or studio_chapter._wished(clause, True) and (SIZE.search(clause) or len(re.sub(rf'\W|写|{studio_chapter.NUMERAL}|[句行字]', '', clause)) < 3))


def length(session, tool='', given=None):
    """(what the author has said about how long it is to be, whether nobody may be asked for more lines): not when it shall be short, not of the author's own
    words, and in edit mode not of an event that was there before."""
    texts = [assistant_rules.bare(t) for t in _spoken(session)]
    said = '；'.join(c.strip() for t in texts for c in re.split('[，。；！？\n]', t) if _sized(c))[:200]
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
    """Just the events and lines of the mod, to tell which chapters are written."""
    store = assistant.server.store
    events, talks = (store.editing_rows(store.project(session.data['project']), table) for table in ('EvtCfg', 'TalkCfg'))
    return {'events': events, 'talks': talks, '_own': {'events': set(events)}}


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
    out, names = [], [{**outlines.brief(k, r, doc), 'written': sum(1 for e in r['events'] if outlines.voiced(doc, e))} for k, r in found.items()]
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


KIND = '(?:[这那]?一?[条个段章件本]的?)?(?:[支主]线|(?:剧情|故事)?线|剧情|事件|故事|大纲|章|物品|道具|书|人物|角色)'
WORKED_ON = re.compile(rf'{KIND}|的?(?:第|最后|结[尾局]|开头|触发|条件|选项|好感|音乐|背景|对话|台词|标题|图标)|(?:[后前]面)?再?[补加改删]|没?写完|从头|卖|价')  # behind a name: it is spoken of as something in the mod
WORK_ON = re.compile(r'(?:线|事件|剧情|大纲|物品|道具|书籍|人物|角色|[给把将改删查修]|续写|接着写|打开|看看|润色|检查)(?:一下|了)?$')  # the same in front of it


def mentioned(assistant, session, text, told=''):
    """For the message: what it calls by its name, with kind and number. The author may have another page open than what they speak of. A short name that is an everyday word
    as well counts only where it stands as a name. `told`: what the message says already, no outline is named twice."""
    import studio_author
    from studio_agent import ids
    store = assistant.server.store
    author, project = studio_author.Author.around(store), store.project(session.data['project'])
    rows, everyday, found = lambda table: [(k, r) for k, r in store.editing_rows(project, table).items() if isinstance(r, dict)], assistant_rules.words(), {}

    def add(kind, name, number, *also):
        for n in (name, *also):
            n = str(n or '').strip()
            if n and n in text:
                found.setdefault(n, {}).setdefault((kind, str(name).strip()), []).append(number)
    for k, f in author._side(project.id, 'EventFolderCfg').items():
        add('剧情线', f.get('name'), len(ids(f.get('events'))))
    for k, r in _rows(assistant, session).items():
        if f"《{r['title']}》（编号 {k}" not in told:
            add('大纲', r['title'], k)
    for table, kind, field in (('EvtCfg', '事件', 'title'), ('PersonCfg', '人物', 'name'), ('ItemCfg', '物品', 'name'), ('BookCfg', '书籍', 'name')):
        for k, r in rows(table):
            add(kind, r.get(field), k, *(r.get('nicknames') or [] if table == 'PersonCfg' else []))
    out, rest = [], text
    for name in sorted(found, key=len, reverse=True):
        spots = [m.span() for m in re.finditer(re.escape(name), rest)]
        quoted = any(rest[max(0, a - 1):a] in tuple('《“「"') and rest[b:b + 1] in tuple('》”」"') for a, b in spots)
        spoken = quoted or len(name) > 1 and any(WORKED_ON.match(rest, b) or WORK_ON.search(rest[:a]) for a, b in spots)
        for (kind, whole), numbers in found[name].items():
            if spots and (spoken or len(name) > (2 if kind in ('剧情线', '大纲') else 3) or len(name) > 1 and name not in everyday and any(rest[max(0, a - 1):a] not in tuple('在去到从') for a, _ in spots)):
                call = json.dumps({'storyline': whole}, ensure_ascii=False)
                out.append(f'{kind}“{whole}”（' + (f'{numbers[0]} 个事件，整条核对用 review_event {call}' if kind == '剧情线' else '编号 ' + '、'.join(numbers[:4]) + (f' 等 {len(numbers)} 个' if len(numbers) > 4 else '')) + '）')
        rest = rest.replace(name, '　' * len(name))
    where = any(x.startswith(('剧情线', '大纲', '事件')) for x in out[:8])  # who names a person may well speak of the event that is open
    return ['消息中提到本模组的内容：' + '、'.join(out[:8]) + '。' + '作者说的是其中的剧情时以它为准，不以当前打开的为准。' * where] if out else []


def cast(assistant, session, text, context):
    """Whom the handbook has a card of among those who speak in the event that is open or named in the message."""
    import studio_author
    author = studio_author.Author.around(assistant.server.store)
    doc = author._load(session.data['project'])[1]
    here = {str(i.get('id')) for i in context.get('items') or [] if i.get('table') == 'EvtCfg'}
    here = {e for e in here if e in doc['events']} or {k for k, r in doc['events'].items() if r.get('title') and f"《{r['title']}》" in text}
    who = [p for k, t in doc['talks'].items() if k.isdigit() and str(int(k) // 1000) in here for p in t.get('roleIds') or []] if 0 < len(here) < 4 else []
    return list(dict.fromkeys(filter(None, (assistant_rules.person(author._person_name(doc, p)) for p in dict.fromkeys(who) if isinstance(p, int) and p > 0))))[:3]


def _confirm(assistant, session, key, row):
    """The author has agreed to this outline, with the changes that wait beside it: it is what the chapters are written from."""
    import studio_author
    final = {**{k: v for k, v in (outlines.patched(row, {**row['next'], 'whole': True}) if row.get('next') else row).items() if k != 'next'}, 'state': outlines.AGREED}
    with assistant.server.location_lock:
        outlines.put(studio_author.Author.around(assistant.server.store), session.data['project'], key, row, final)
    _told(assistant, session)
    return final


def _told(assistant, session):
    assistant.publish({'t': 'data', 's': session.id, 'project': session.data['project'], 'tables': [], 'files': [outlines.FILE]})


def late(assistant, session, ident, value):
    """The card of a plan, an idea or an outline that is answered when nobody waits for it any more. The answer is kept, and what it agrees to holds for the
    message that comes next."""
    index = next((n for n, i in enumerate(session.data['items']) if i['k'] == 'ask' and i.get('form') and i['id'] == ident and i.get('answer') == ''), None)
    if index is None or not value:
        return
    item = session.data['items'][index]
    item['answer'], how = value, value if value in ('yes', 'write', 'only', 'no') else answered(value)[0]
    if item['form'] == 'plan' and item['kind'] == '方案' and how in ('yes', 'write', 'then'):
        session.data['agreed'] = {'at': turn(session) + 1, 'new': True}
    if item['form'] == 'outline':
        key, row = str(item['outline']), _rows(assistant, session).get(str(item['outline']))
        if row and value != how and how in ('write', 'only'):  # typed, and nothing but a yes; after a click the window has saved it
            row = _confirm(assistant, session, key, row)
        if row and value == 'no' and row.get('next'):
            _drop(assistant, session, key, row)
        elif row and row['state'] == outlines.AGREED:
            seen(session, key, row)
    assistant.publish({'s': session.id, 'i': index, 'item': item})
    session.save()


def _drop(assistant, session, key, row):
    """A proposal the author does not take goes, the outline stays as it was."""
    import studio_author
    with assistant.server.location_lock:
        outlines.put(studio_author.Author.around(assistant.server.store), session.data['project'], key, row, {k: v for k, v in row.items() if k != 'next'})
    _told(assistant, session)


CONFIRMED = re.compile(r'\s*确认(方案|思路|大纲)(?:《(.+?)》)?，开始(?:编写|拟定大纲)')
AGAIN = re.compile(r'\W*(?:再试|重试|再来)(?:一?次|一下|吧)*\W*')


def _goes_on(text):
    """“继续”, “好，接着写吧”, “再试一次”: words that only say to go on."""
    kinds = [assistant_rules.heard(c) for c in assistant_rules.clauses(text)]
    return bool(AGAIN.fullmatch(text)) or bool({'on', 'go'} & {*kinds}) and {*kinds} <= {'on', 'go', 'yes'}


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
    agreed, items = session.data.get('agreed') or {}, session.data['items']
    asked = [n for n, i in enumerate(items) if i['k'] == 'user']
    since = {i['k'] for i in items[asked[-2]:]} if len(asked) > 1 else set()
    if agreed.get('at') == now - 1 and agreed['new'] and (_goes_on(text) or text == items[asked[-2]].get('text')) and ('changes' not in since or since & {'error', 'note'}):  # nothing had come of it, or not all
        _agree(session, True, agreed.get('outline'))
        return ['作者之前同意的内容仍然有效，接着写入。'], []
    return [], None


NEXT = re.compile(r'大纲|[下后前]一?章|第.{1,3}章|这.{0,2}章|剩[下余]|其余|余下|接着|继续|往下|开始|写完|全部写')
WRITES = re.compile(r'写(?![得的了过错])|编(?!辑|号|码)|续|接着|继续|往下|开始')
ASKS = re.compile('怎么样|好不好|如何|什么|几章|多少|[有够].{0,4}[吗么？?]$|[新另][^，。；,;]{0,6}(?:剧情线|故事|支线)')  # about a story, not for it, or for another one
HERE = re.compile('[这那]一?(?:[段句幕场]|个(?!大纲))|当前|选中')
ELSE = {*assistant_rules.ABOUT, 'polish', 'sync'} - {'lines', 'choice', 'trigger', 'amount', 'staging'}  # what no chapter is about


def _shown(session):
    """(the outline whose card stands in the answer before the message, what the author has typed on it), unless it was turned down: they have just looked at it."""
    items = session.data['items']
    asked = [n for n, i in enumerate(items) if i['k'] == 'user']
    card = next((i for i in reversed(items[asked[-2]:]) if i['k'] == 'ask' and i.get('form')), {}) if len(asked) > 1 else {}
    return (str(card['outline']), '' if card.get('answer') in ('', 'yes', 'write', 'only') else str(card.get('answer') or '')) if card.get('form') == 'outline' and card.get('answer') != 'no' else (None, '')


def _meant(found, doc, text, said, context, shown):
    """The outline a message is about: the one it names, the one that was just shown, else the only one the author has agreed to with chapters left to write, else the
    only draft where an outline is spoken of. None when something else is meant, or it cannot be told."""
    quoted, titles = set(re.findall('《([^》]*)》', text)), lambda r: {r['title'], *(e.get('title') for e in r['events'])}
    named = lambda r: f"《{r['title']}》" in text or len(r['title']) > 1 and r['title'] in text
    hits = [k for k, r in found.items() if named(r)] or [k for k, r in found.items() if quoted & titles(r)]
    if not hits:
        if quoted or HERE.search(said) or any(i.get('table') == 'EvtCfg' for i in (context or {}).get('items') or []) and not re.search('大纲|章', said):  # some other event is meant
            return None
        left = {yes: [k for k, r in found.items() if (r['state'] == outlines.AGREED) == yes and any(_open(r, doc))] for yes in (True, False)}
        hits = [k for k in (*left[True], *left[False]) if k == shown] or left[True] or (left[False] if '大纲' in said else [])
    hits = [k for k in hits if found[k]['state'] == outlines.AGREED] or hits
    return hits[0] if len(hits) == 1 else None


def at_hand(assistant, session, text, context=None):
    """What a message about chapters that are not written yet has to know: which there are, whether the author has agreed to them, and who writes them. It gives no
    order: what is wanted stands in the message itself. Returns (lines, topics of the handbook: those for the chapters when they are what is asked for, None
    when the message may be about something else)."""
    said, (shown, words) = assistant_rules.bare(text), _shown(session)
    if not shown and not re.search('大纲|章|[写编续]|动笔|接着|继续|往下|开始|剩[下余]|其余|余下', said):
        return [], None
    try:
        found, doc = _rows(assistant, session), _light(assistant, session)
    except Exception as error:  # a damaged file must not keep a message from being sent
        assistant.server.error_logs.write(error, operation='AI 助手：读取大纲')
        return [], None
    key = _meant(found, doc, text, said, context, shown)
    if key is None:
        return [], None
    row, talk = found[key], [i['k'] for i in session.data['items'] if i['k'] in ('user', 'text', 'ask', 'write')]
    ran = (talk[:-1] if talk[-1:] == ['user'] else talk)[-1:] == ['write']  # the last thing that happened: “继续” means the next chapter
    agreed, (ordered, named) = row['state'] == outlines.AGREED, asks(text, row, shown == key)
    ordered = ordered and (agreed or named) and not row.get('next') or agreed and ran and _goes_on(text)
    kinds = {assistant_rules.heard(c) for c in assistant_rules.clauses(text, _names(row))}
    maybe = NEXT.search(said) and WRITES.search(said) and (session.data.get('outlines') or re.search('大纲|章|写|剧情', said)) or not agreed and kinds & {'yes', 'only'}  # a bare “go on” may be about anything
    if not ordered and (not maybe or kinds & {'held', 'later'} or ASKS.search(said) or assistant_rules.wants(OUTLINE, said) or assistant_rules.about(text) & ELSE):
        return [], None
    (ours, theirs), listed = _open(row, doc), lambda some: '、'.join(f"第 {n} 章“{e.get('title') or e['key']}”（{e['key']}）" for n, e in enumerate(row['events'], 1) if e in some)
    if not agreed and not ordered:
        return [f"大纲《{row['title']}》（编号 {key}）是草稿，作者尚未确认，其中的章还不能编写。" + (f'作者在大纲卡片上的意见：{words}\n先把意见写进大纲。' if words and key == shown else '') + f"作者同意或要求编写时，先用 {_call(outline=int(key))} 请作者确认。"], None
    if not ours and not theirs:
        return [f"大纲《{row['title']}》各章都已写成。要增加章节时，先用 propose 改大纲。"], None
    lines = [f"大纲《{row['title']}》（编号 {key}）{'已确认' if agreed else '是草稿，作者在本条消息中要求按它编写，即为确认'}，尚未写成：{listed(ours)}。整章用 write_chapters 交给编辑器编写：outline={key}，chapters 写作者要的章的 key，补充要求写进 wish；"
             f"随后用一句话结束回复，不要自己写这些章。作者说的是别的事、或暂不编写时，不开始编写。" + ('另有一版修改等待作者确认，采用或不采用之后才能编写。' if row.get('next') else '')] if ours else []
    if theirs:
        lines.append(f"大纲《{row['title']}》中改动原版剧情的章由你按大纲修改：{listed(theirs)}。" + (json.dumps(outlines.told(row, {e['key'] for e in theirs}, doc), ensure_ascii=False) if ordered else ''))
        if ordered:
            seen(session, key, row)
    return lines, None if not ordered else [*CHANGING, *['人物 ' + n for n in _cast(row)][:4]] if theirs and not ours else []


def taken_as_agreed(assistant, session, outline):
    """Whoever has asked for the chapters of a draft in so many words has agreed to it. That counts as soon as somebody sets out to write them: the words alone change
    nothing in the mod."""
    from studio_agent import AgentError
    try:
        found = _rows(assistant, session)
        key = outlines.pick(found, outline)
    except AgentError:  # said by whoever wants to write
        return
    if key and found[key]['state'] != outlines.AGREED and not found[key].get('next') and all(asks(_spoken(session)[0], found[key], _shown(session)[0] == key)):
        _confirm(assistant, session, key, found[key])


CHANGING = ('原版剧情', '改动对话', *assistant_rules.SMALL)  # what a change to the original's own dialogue takes


def _open(row, doc):
    """(chapters the editor can write, chapters that change an original event and stay with the conversation), as far as they are not written yet"""
    rest = [e for e in row['events'] if not outlines.voiced(doc, e)]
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
        for k in {hit[0] for hit in (outlines.meant(found, e, given.get('storyline')) for e in events) if hit and found[hit[0]]['state'] != outlines.AGREED}:
            taken_as_agreed(h.assistant, s, k)
            found = _rows(h.assistant, s)
            if found[k]['state'] == outlines.AGREED or way(s) != 'story':
                continue
            return f"尚未写入。这一章属于大纲《{found[k]['title']}》，大纲还是草稿。先用 {_call(outline=int(k), events=[{'key': '……'}])} 把作者要求的改动写进大纲，没有改动时不写 events；作者同意后再编写。"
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
        mine = [e for r in found.values() if r['state'] == outlines.AGREED for e in r['events'] if str(given['event']) in (str(e.get('original') or ''), str(e.get('link') or ''))]
        doc = mine and _light(h.assistant, s)
        if any(e.get('original') not in outlines.EMPTY or not outlines.voiced(doc, e) for e in mine):  # a change of the original's, or an event that has only been prepared: both have been agreed on with the outline
            _agree(s, False)
            return ''
    if way(s) != 'story' or agreed.get('at') == turn(s) and (agreed['new'] or not whole):
        return ''
    words = _plain(assistant_rules.request(s))
    if len(words) > 40 and sum(_plain(x) in words for x in texts) > .6 * len(texts):  # copied from what the author has given
        _agree(s, True, basis='给了成文')
        return ''
    if freely(h.assistant, s, whole):
        _agree(s, whole)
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


def _undecided(words, more=None):
    return _reply({'answer': '作者暂未决定：' + words, **(more or {}), 'next': '不要写入，也不要再次提交。用一句话说明内容已留存，等作者答复。'})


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
    quote = str(a.get('said') or '')
    whole = basis == '给了成文' or waived(quote) or any(how == 'write' or how == 'then' and 'new' not in assistant_rules.about(t) for t in _spoken(s) if said in _plain(t) for how in answered(t)[:1])  # “继续” holds for the message it stands in, “不用大纲” for longer
    if basis == '要求直接写' and not whole and not waived(quote, False):
        raise _error('摘录中没有要求直接写的话。请先提交思路或大纲，由作者确认。')
    if basis == '给了大纲':
        return _reply({'answer': '请把作者的大纲存进模组。', 'next': '把原文整理成大纲，文字照抄，补齐触发字段，用 propose 提交，kind 写“大纲”。作者确认后由编辑器逐章编写。'}, _guides(s, ['大纲写法']))
    _agree(s, whole and basis != '只改说清楚的地方', basis=basis)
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
        drafted = s.data.setdefault('drafted', {})
        if before and before['state'] != outlines.AGREED and drafted.get(key) != _version(outlines.told(before)):  # there is more in this draft than the conversation has put into it: it stays until the author takes the proposal
            kept, waits = outlines.settled({**before, 'state': outlines.AGREED}, row)
            kept['state'] = before['state']
        else:
            kept, waits = outlines.settled(before, row)
            drafted[key] = _version(outlines.told(kept))
        outlines.put(author, pid, key, before, kept)
        ours, theirs = _open(row, doc)
    _show(h)
    ties |= {**({'problems': problems} if problems else {}), **({'notes': loose + [f"“{p['event']}”原来就有的问题，不是这次修改带来的，告诉作者即可：{p['problem']}" for p in earlier[:4]]} if earlier else {})}
    if kept['state'] == outlines.AGREED and not waits and kept['events'] != before['events']:  # only events were tied to their chapters: nothing to agree to
        return {'answer': '大纲内容没有改变，已确认的版本仍然有效。', 'outline': int(key), **ties}
    # What stands there already is only changed unseen when just that was allowed: “不用等我确认”, or a yes to this very card that says 直接写.
    free = lambda: freely(helper, s) if not waits else any(map(spared, _spoken(s))) or any(waived(t) and answered(t)[0] == 'then' for t in _spoken(s)[1:])
    options, asked = THREE if ours else YES, not free()
    if asked:
        answer = _clicked(options, helper.ask(s, {'form': 'outline', 'kind': '大纲', 'title': row['title'], 'outline': int(key), 'row': row, **({'was': outlines.changes(before, row)} if waits else {}), **({'problems': problems} if problems else {}), 'options': options, 'free': True}))
    else:  # whoever has only spoken of the outline has not asked for its chapters
        said = _spoken(s)
        answer = 'only' if ('sync' in assistant_rules.about(said[0]) or assistant_rules.wants(OUTLINE, assistant_rules.bare(said[0]))) and not any(asks(t, row)[0] for t in said) else 'write'
    typed, some = '' if answer in ('', 'yes', 'write', 'only', 'no') else answer, None
    with helper.server.location_lock:  # as it is now: the author may have edited every chapter meanwhile
        now = outlines.rows(author, pid).get(key)
        if now is None:
            return _not_yet('no')
        if not answer and now['state'] == outlines.AGREED and 'next' not in now:  # agreed to on the outline page
            answer = 'only'
        shown = outlines.patched(now, {**now['next'], 'whole': True}) if now.get('next') else now
        if typed:
            (ours, theirs), numbers = _open(shown, doc), {e['key']: n for n, e in enumerate(shown['events'], 1)}
            answer, some = answered(typed, shown, [numbers[e['key']] for e in ours])
        agreed, changed = answer in ('yes', 'write', 'only'), outlines.changes(row, shown)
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
    if answer == 'then':
        return _reply({'answer': '作者同意大纲，并要求改动：' + typed, **more, 'next': f"把改动写进大纲再提交一次，只写要改的章：{_call(outline=int(key), events=[{'key': '……'}])}。" + ('提交后随即生效，不再请作者确认。' if free() else '改好的大纲再给作者看一次，作者确认后生效。')})
    if answer == 'wait':
        return _undecided(typed, more)
    if not agreed:
        return _not_yet(typed or answer, more)
    return _settled(h, key, final, 'only' if answer == 'only' else 'write' if ours else 'yes', more, theirs, asked, some and [k for k, n in numbers.items() if n in some])


def _clicked(options, answer):
    """The words of a button, typed, are a click on it."""
    return next((o['id'] for o in options if re.sub(r'\W', '', answer) == o['label']), answer)


LISTED = re.compile(r'(?:^|(?<=[\n。；;：:，,]))\s*(?:[-*•·]\s|\d{1,2}[、.．)）](?!\d)|[（(]\d{1,2}[)）]|[①-⑳]|[一二三四五六七八九十]{1,2}[、.．])\s*', re.M)


def _wishes(session):
    """What the author has asked for in the last messages, one by one in their own words, when they have made a list of it or want more than four things."""
    texts, out, listed = [str(i.get('text') or '') for i in session.data['items'] if i['k'] == 'user'][-3:] + _spoken(session)[1:], [], False
    split = lambda text, signs: re.findall(f'(?:“[^”]*”|《[^》]*》|[^{signs}])+', text)
    for signs in ('，。；！？,;!?\n', '。；！？;!?\n'):  # a long text goes by its sentences
        out = []
        for text in texts:
            marks = [*LISTED.finditer(text)]
            many = len(marks) > 1
            listed |= many
            out += split(text[:marks[0].start()] if many else text, signs) + ([text[a.end():b.start() if b else None] for a, b in zip(marks, [*marks[1:], None])] if many else [])
        out = [w for w in dict.fromkeys(re.sub(r'\s+', ' ', w).strip(' ，。；;：:') for w in out) if len(w) > 1 and assistant_rules.heard(re.sub(r'\s+', '', w)) in ('', 'some') and not re.fullmatch('(?:你好|谢谢|辛苦|麻烦|注意|要求).{0,3}', w)]
        if len(out) < 21:
            break
    return [w if len(w) <= 40 else w[:39] + '…' for w in out[:20]] if listed or len(out) > 4 else []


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
    wishes = _wishes(s) if not follows and ('wishes', key) not in s.advised else ()
    if wishes:
        s.advised.add(('wishes', key))
        out['wishes'] = ['作者的要求，逐条核对已写进哪一章或 rules：', *(f'{n}. {w}' for n, w in enumerate(wishes, 1))]
    s.kept = {'key': key, 'old': before, 'row': row, 'sent': a}
    guide = '' if follows else _guides(s, ['大纲写法'])
    out['next'] = '大纲还没有交给作者。' + ('照 fix 提交，其余几处一并写进去，' if 'fix' in out else f"把以上几处改好后再次提交，只写要改的章：{_call(events=[{'key': '……'}])}，") + '没有提到的沿用这次的内容。' + ('' if 'problems' in out else '都相符时不写 events 再提交一次即可。' if follows else '作者原话要求如此的，不写 events 再提交一次即可。')
    return _reply(out, guide) if guide else out


def _settled(h, key, final, answer, more, theirs, asked, keys=None):
    """The author has agreed. The editor writes the chapters (`keys`: only these) as soon as this answer is over; what changes the original's own dialogue stays
    with the assistant."""
    s, who = h.session, '作者已确认大纲' if asked else '大纲已生效，不需要再确认'
    left = '、'.join(f"“{e.get('title') or e['key']}”" for e in theirs)
    if answer == 'write':
        import assistant_writer
        from studio_agent import AgentError
        try:
            assistant_writer.begin(h.assistant, s, key, keys, wish=length(s)[0])
        except AgentError as error:  # said in the words the author would read
            _agree(s, False, key, only=key)
            return _reply({'answer': who + '。', **more, 'notStarted': error.message, 'next': '编写没有开始，原因见 notStarted。能由你改好的，用 propose 改好大纲后以 write_chapters 开始；否则用一句话告诉作者。'})
        _agree(s, False, key)
        rest = '其余各章由作者决定何时编写。' if keys else f'{left}改动原版剧情，等各章写好后由你按大纲修改。' if left else '作者还要求的短信、动态等，说明在各章写好后继续。' if assistant_rules.about(_spoken(s)[0]) & {'phone', 'things'} else ''
        return _reply({'answer': who + '，由编辑器逐章编写。', **more, 'next': '用一句话说明大纲已确认、编写即将开始，然后结束本次回复。不要自己写这些章。' + rest})
    if answer == 'only':
        _agree(s, False, key, only=key)
        return _reply({'answer': who + ('，暂不编写。' if asked else '。'), **more, 'next': '不要编写其中的章。作者还要求了别的事就接着做，否则用一句话说明大纲已保存，可在大纲页或对话中开始编写。'})
    _agree(s, True, key)
    if theirs:
        return _reply({'answer': who + '。', **more, 'next': f'按大纲修改原版剧情：{left}。先用 adopt_original 取入模组，保留大纲写明的句子与选项。'}, _guides(s, [*CHANGING, *['人物 ' + n for n in _cast(final)][:4]]))
    return _reply({'answer': who + '。', **more, 'next': '各章都已写成，没有需要编写的内容。用一句话说明大纲改了什么。'})


def _show(h):
    _told(h.assistant, h.session)


def propose(h, a):
    kind = a.get('kind')
    if kind == '作者已说清':
        return _said(h, a)
    if kind == '大纲':
        return _outline(h, a)
    s, text = h.session, str(a.get('text') or '').strip()
    if not text:
        raise _error(f'请在 text 中写明{kind}。')
    answer = _clicked(YES, h.assistant.ask(s, {'form': 'plan', 'kind': kind, 'title': str(a.get('title') or kind)[:60], 'text': text[:6000], 'options': YES, 'free': True}))
    how = {'yes': 'write', 'no': 'no', '': 'no'}.get(answer) or answered(answer)[0]
    if how in ('only', 'wait'):
        return _undecided(answer)
    if how not in ('write', 'then'):
        return _not_yet(answer)
    words, straight = answer if how == 'then' else '', waived(answer)  # “可以，直接写吧，不用大纲”
    if kind == '思路' and not straight:
        return _reply({'answer': f'作者同意思路，并提出意见：{words}' if words else '作者已确认思路。', 'next': f'按思路{"与意见" if words else ""}写成大纲，用 propose（kind“大纲”）提交。'}, _guides(s, ['大纲写法']))
    _agree(s, True)
    if kind == '思路':
        return _reply({'answer': '作者同意思路，要求直接编写：' + answer, 'next': '不必提交大纲。按思路与意见用 create_events 写足全文，同一条线写相同的 storyline。'}, _writing(s, assistant_rules.people_in(text)))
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
