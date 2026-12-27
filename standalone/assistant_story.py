"""Story mode: what will be written is agreed on before it is written — a plan for a passage, an idea and then an outline
for a story — unless the author has already said it all.

What they agreed to stays in force. An outline is kept with the mod, its chapters are only written from its latest
version, and it never changes behind the author's back. In edit mode nothing of this stands in the way.
"""
import json
import re

import assistant_rules
import studio_outline as outlines

WORK = {'story': '剧情模式', 'edit': '编辑模式'}
TOLD = {'story': '剧情模式。写一句以上的剧情之前，先用 propose 提交方案、思路或大纲，作者同意后再写入；步骤见专题“剧情流程”。',
        'edit': '编辑模式。按作者的要求直接修改模组；没有写明的条件、效果与数值按专题“编辑惯例”补全，不主动扩写剧情。'}
KINDS = ('方案', '思路', '大纲', '作者已说清')
BASIS = ('给了大纲', '给了成文', '要求直接写', '只改说清楚的地方')
ORDER = re.compile(r'直接|不用(再)?(问|确认|给|出)|别(再)?问|无需|开始|写吧|可以|确认|继续|接着|同意|没问题|就这样|就这么|按(这|此|上面|我|大纲|你|方案|思路)|照(这|此|着)|^(好|行|嗯|对|是|要|ok)', re.I)
YES = [{'id': 'yes', 'label': '确认'}, {'id': 'no', 'label': '不采用'}]


def _error(text, code='error'):
    import studio_agent
    return studio_agent.AgentError(text, code=code)


def way(session):
    return session.data.get('work') if session.data.get('work') in WORK else 'story'


def turn(session):
    """The number of the author's message that is being answered."""
    return sum(1 for i in session.data['items'] if i['k'] == 'user')


def _agree(session, new, outline=None):
    session.data['agreed'] = {'at': turn(session), 'new': bool(new), **({'outline': outline} if outline else {})}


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
            changed = outlines.changes(before, row)
            keys = {c['key'] for c in changed if c.get('key')}
            out.append(f"作者修改了大纲《{row['title']}》，以此为准：" + json.dumps({'changes': changed, **outlines.told(row, keys)} if keys else {'changes': changed, **{k: v for k, v in outlines.told(row).items() if k != 'events'}}, ensure_ascii=False))
            seen(session, key, row)
    return out


NEXT = re.compile(r'大纲|[下后前]一?章|第.{1,3}章|这.{0,2}章|剩[下余]|其余|余下|接着|继续|往下|开始|写完|全部写')
WRITES = re.compile(r'写|编(?!辑|号|码)|续|接着|继续|往下|开始')
OUTLINE_ITSELF = re.compile(r'(改|调|补|加|删|换|重|新|另|出|列|拟|做)[^，。；,;]{0,10}大纲|大纲[^，。；,;]{0,12}(改|调|补|加|删|换|重)|(新|另)[^，。；,;]{0,6}(剧情线|故事|支线)')


def at_hand(assistant, session, text):
    """Chapters of an agreed outline are asked for: the outline comes with the message, and who is in it.
    Otherwise both would only arrive as refusals of what has been written already."""
    if not (NEXT.search(text) and WRITES.search(text)) or OUTLINE_ITSELF.search(text) or not (re.search(r'大纲|章|写|剧情', text) or session.data.get('outlines')):  # a bare “go on” may be about anything
        return [], None
    try:
        found, doc = _rows(assistant, session), _light(assistant, session)
    except Exception as error:  # a damaged file must not keep a message from being sent
        assistant.server.error_logs.write(error, operation='AI 助手：读取大纲')
        return [], None
    agreed = {k: r for k, r in found.items() if r['state'] == outlines.AGREED}
    hits = [k for k, r in agreed.items() if r['title'] in text] or [k for k, r in agreed.items() if not all(outlines.written(doc, e) for e in r['events'])]
    if len(hits) != 1:
        return [], None
    key = hits[0]
    row, lines = agreed[key], []
    if not _current(session, key, row):
        lines.append(f"作者已确认的大纲《{row['title']}》（编号 {key}），written_as 为已写成的事件。按它编写，标题与 key 与大纲一致，不必再用 propose 确认：" + json.dumps(outlines.told(row, doc=doc), ensure_ascii=False))
        seen(session, key, row)
    return lines, _cast(row)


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
    """Why these lines may not be written yet, or ''. A single line and anything but text never waits."""
    s = h.session
    if not s.data['project'] or tool not in assistant_rules.SPEECH or sum(len(t.strip()) > 3 for t in assistant_rules.spoken(given)[0]) < 2:
        return ''
    if tool in assistant_rules.GOES_OVER and assistant_rules.only_polish(s):  # their own words gone over: nothing new to agree on
        return ''
    agreed, known = s.data.get('agreed') or {}, {}
    if tool == 'create_events':
        known = {k: r for k, r in _rows(h.assistant, s).items() if r['state'] == outlines.AGREED}
        mine = _chapters(known, [e for e in given.get('events') or [] if isinstance(e, dict)], given.get('storyline')) if known else None
        old = [k for k in mine or {} if not _current(s, k, known[k])]
        if old:
            for k in old:
                seen(s, k, known[k])
            guides = _writing(s, [n for k in old for n in _cast(known[k])]) if way(s) == 'story' else ''  # everything at once: what is written is sent again only once
            return '尚未写入。以下是作者确认的大纲，请核对各章的触发条件、剧情与选项，按它写好后再提交。\n\n' + '\n'.join(json.dumps(outlines.told(known[k]), ensure_ascii=False) for k in old) + (f'\n\n{guides}' if guides else '')
        if mine:
            _agree(s, True, next(iter(mine)))
            return ''
    elif str(given.get('event') or '').isdigit():
        found = _rows(h.assistant, s) if agreed.get('at') != turn(s) and way(s) == 'story' else {}
        if any(str(e.get('original') or '') == str(given['event']) for r in found.values() if r['state'] == outlines.AGREED for e in r['events']):
            return ''
    if way(s) != 'story' or agreed.get('at') == turn(s) and (agreed['new'] or tool != 'create_events'):
        return ''
    return ('尚未写入。剧情模式下，写入剧情前需要作者同意。\n'
            '- 作者还没有说清要写什么：用 propose 提交方案（补一段、改一段）、思路（从零写或写一大段）或大纲。\n'
            '- 作者已经给出大纲、成文，或明确要求直接写：用 propose，kind 写“作者已说清”，said 逐字摘录原话，随后再次提交。')


# ── propose ──
def _guides(session, names):
    return assistant_rules.hand(session, names)


def _reply(answer, guides=''):
    return {'_content': [{'type': 'text', 'text': json.dumps(answer, ensure_ascii=False)}, *([{'type': 'text', 'text': '<handbook>\n' + guides + '\n</handbook>'}] if guides else [])]}


def _writing(session, people):
    """What writing takes: how it is done, and the cards of those who will speak, the protagonist among them."""
    return _guides(session, [*assistant_rules.WRITING, *['人物 ' + n for n in dict.fromkeys(['主角', *people])][:6]])


def _not_yet(answer, more=None, idea=None):
    if not answer:
        return _reply({'answer': '作者暂时没有回复。', **(more or {}), 'next': '不要写入。用一句话说明内容已提交，等作者答复。'})
    if answer == 'no':
        return _reply({'answer': '作者没有采用。', **(more or {}), 'next': '不要写入。用一句话询问希望改成怎样。'})
    if idea and ORDER.search(answer.strip()):  # the rest is fine: straight on to the outline
        return _reply({'answer': '作者的意见：' + answer, 'next': '其余部分作者已经同意。按意见改好，直接写成大纲，用 propose（kind“大纲”）提交。'}, _guides(idea, ['大纲写法']))
    return _reply({'answer': '作者的意见：' + answer, **(more or {}), 'next': '按意见修改后再次提交。意见中已经同意其余部分、并且要改的地方说得清楚时，改用 kind“作者已说清”，摘录这段原话后直接写。'})


def _plain(text):
    return re.sub(r'[\s，。！？、；：,.!?;:“”"\'‘’（）()《》…—\-~·]+', '', str(text or '')).lower()


def _said(h, a):
    """The author has already said it: their own words open the way, no card is shown."""
    s, said, basis = h.session, _plain(a.get('said')), a.get('basis')
    words = [_plain(i.get('text')) for i in s.data['items'] if i['k'] == 'user'] + [_plain(i.get('answer')) for i in s.data['items'] if i['k'] == 'ask' and i.get('free')]
    last = next((i for i in reversed(s.data['items']) if i['k'] == 'user'), {})
    if not said or not any(said in w for w in words):
        raise _error('said 须逐字摘录作者在本次对话中说过的话。作者没有说过时，请提交方案、思路或大纲。')
    if basis not in BASIS:
        raise _error('请在 basis 中写明依据：' + '、'.join(BASIS) + '。')
    if len(said) < {'给了大纲': 60, '给了成文': 20}.get(basis, 0) and not last.get('files'):
        raise _error('摘录的内容不足以构成大纲或成文。请摘录完整的大纲或正文；作者只给了想法时，先提交思路或大纲。')
    if basis == '要求直接写' and not ORDER.search(str(a.get('said')).strip()):
        raise _error('摘录中没有要求直接写的话。请先提交思路或大纲，由作者确认。')
    _agree(s, basis != '只改说清楚的地方')
    return _reply({'answer': '可以开始写。', 'next': '以作者的原话为准，没有提到的触发条件、演出与效果由你补全，交付时说明补了什么。'}, _writing(s, assistant_rules.people_in(str(last.get('text') or '') + str(a.get('said')))))


def _outline(h, a):
    """The outline is saved as a draft and shown as cards; the author edits it there or on its own page and agrees."""
    s, author, helper = h.session, h.get_studio(), h.assistant
    pid = s.data['project']
    if not pid:
        raise _error('编辑器中没有打开模组，大纲无处保存。')
    if s.data['mode'] == 'read':
        raise _error('当前为“仅讨论”，大纲不能存入模组。请把大纲写在回复中，由作者切换修改方式后再提交。')
    guide = _guides(s, ['大纲写法'])
    if guide:
        raise _error('尚未提交。请按以下资料检查大纲，再次提交（资料只送达一次）。\n\n' + guide, 'read_first')
    given = {k: a[k] for k in (*outlines.HEAD, 'people', 'rules', 'events', 'remove', 'order', 'text') if a.get(k) is not None}
    with helper.server.location_lock:
        key, before, row = outlines.laid(author, pid, given, a.get('outline'))
        tied, loose = outlines.tie(author, author._load(pid)[1], pid, key, row, before)
        ties = {**({'linked': tied} if tied else {}), **({'notes': loose} if loose else {})}
        problems = outlines.check(author, pid, row)
        s.tries = getattr(s, 'tries', 0) + 1 if problems else 0
        if problems and s.tries < 3:
            return {'problems': problems, 'next': '大纲还没有交给作者。请修正以上问题后再次提交完整内容。' if before is None else '大纲还没有交给作者。请修正以上问题后再次提交。'}
        if problems:  # shown as it is: a time that is no number would stand on the card as nonsense
            for e in row['events']:
                if isinstance(e.get('time'), dict):
                    e['time'] = {k: v for k, v in e['time'].items() if k not in ('from', 'to') or str(v).isdigit()}
            problems = outlines.check(author, pid, row)
        s.tries = 0
        kept, waits = outlines.settled(before, row)
        outlines.put(author, pid, key, before, kept)
    _show(h)
    if kept['state'] == outlines.AGREED and not waits and kept['events'] != before['events']:  # only events were tied to their chapters: nothing to agree to
        return {'answer': '大纲内容没有改变，已确认的版本仍然有效。', 'outline': int(key), **ties}
    answer = helper.ask(s, {'form': 'outline', 'kind': '大纲', 'title': row['title'], 'outline': int(key), 'row': row, **({'was': outlines.changes(before, row)} if waits else {}), **({'problems': problems} if problems else {}), 'options': YES, 'free': True})
    with helper.server.location_lock:  # as it is now: the author may have edited every chapter meanwhile
        now = outlines.rows(author, pid).get(key)
        if now is None:
            return _not_yet('no')
        agreed = answer == 'yes' or answer != 'no' and now['state'] == outlines.AGREED and 'next' not in now
        shown = outlines.patched(now, {**now['next'], 'whole': True}) if now.get('next') else now
        changed = outlines.changes(row, shown)
        if agreed:
            final = {**{k: v for k, v in shown.items() if k != 'next'}, 'state': outlines.AGREED}
            if final != now:
                outlines.put(author, pid, key, now, final)
        elif answer == 'no' and waits:
            outlines.put(author, pid, key, now, {k: v for k, v in now.items() if k != 'next'})
    if not agreed:
        if answer != 'no':
            seen(s, key, shown)
        _show(h)
        return _not_yet(answer, {'outline': int(key), **ties, **({'author_changed': changed, 'latest': outlines.told(shown, {c['key'] for c in changed if c.get('key')})} if changed else {})})
    _show(h)
    seen(s, key, final)
    _agree(s, True, key)
    return _reply({'answer': '作者已确认大纲。', 'outline': int(key), **ties, **({'author_changed': changed, 'latest': outlines.told(final, {c['key'] for c in changed if c.get('key')})} if changed else {}),
                   'next': '按大纲逐批编写，标题与 key 与大纲一致；作者改过的地方以 latest 为准。'}, _writing(s, _cast(final)))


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
    if answer != 'yes':
        return _not_yet(answer, idea=s if kind == '思路' else None)
    if kind == '思路':
        return _reply({'answer': '作者已确认思路。', 'next': '按思路写大纲，用 propose（kind“大纲”）提交。'}, _guides(s, ['大纲写法']))
    _agree(s, True)
    return _reply({'answer': '作者已确认方案。', 'next': '按方案写入，不增加方案以外的内容。'}, _writing(s, assistant_rules.people_in(text)))


def tools():
    import studio_mcp
    from assistant_tools import _tool
    return [_tool('propose', '提交方案', '写剧情前交给作者确认。kind：方案（补一段、改一段，text 写百字以内）、思路（从零写或写一大段时先交，text 写 150 至 300 字）、大纲（title 写标题，events 逐章填写，不写 text，字段见 read_guide(topic="大纲写法")；修改已有大纲时写 outline，只写要改的章）。作者可以在卡片上修改、确认或写意见；大纲随模组保存。确认后返回写作资料。作者已给出大纲、成文或明确要求直接写时，kind 写“作者已说清”，basis 写依据，said 逐字摘录原话，不打扰作者即可开始写。',
                  {'kind': {'type': 'string', 'enum': list(KINDS)}, 'text': {'type': 'string'}, 'basis': {'type': 'string', 'enum': list(BASIS)}, 'said': {'type': 'string', 'description': '作者的原话，逐字摘录'}, 'outline': {'type': ['string', 'integer'], 'description': '修改已有大纲时写编号或标题'}, **studio_mcp.OUTLINE, 'remove': {'type': 'array', 'items': {'type': 'string'}}, 'order': {'type': 'array', 'items': {'type': 'string'}}}, ['kind'])]


def read_guide(h, a):
    return assistant_rules.looked_up(h.session, a.get('topic'))


CALLS = {'propose': {'run': propose, 'free': True}, 'read_guide': {'run': read_guide, 'free': True}}
