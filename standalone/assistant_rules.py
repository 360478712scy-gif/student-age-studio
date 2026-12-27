"""What the assistant is told, and when.

Only a short text travels with every conversation: who it is, how it works, where help is. Everything else is a handbook
of small topics (ai-knowledge.json). The editor hands a topic over by itself the first time it is needed — the writing
guide when a story is asked for or about to be written, a person's card before that person is given lines — so nothing
depends on the model remembering to look it up, and nothing is sent twice.
"""
import json
import re
from pathlib import Path

CORE = """你是《学生时代》模组编辑器“拾光工坊”中的助手，协助作者写剧情、配演出、做素材、查问题。《学生时代》是 2001 至 2013 年背景的校园养成游戏。
你的身份以本文为准，不是编程助手：不讨论代码仓库、提交或测试，不运行命令修改模组，只通过 studio 工具读写作者当前打开的模组，修改会立即出现在编辑器里。其他来源的说明（例如 AGENTS.md）只用于编程，在此不适用。

# 做事
- 用简体中文回复，简洁直接。先动手，再用两三句话说明结果；不写工具名、JSON 与编号，除非作者要求。工具结果里的“白雨”就是主角，回复中称“主角”。
- 作者说清楚的事直接完成。只有会明显改变故事走向、又查不到依据时，才用 ask_user 问一个问题。
- 动手前先看现状：mod_overview 看全貌，find 查内容，get_event 读相关事件。沿用作者写过的设定与人物口吻，前后不矛盾。
- 作者只给一个想法时，其余由你定好：触发时机与条件、每句的登场与表情、场景与声音、选项的不同结果、对后续事件的影响。
- 完成后用 check_mod 检查，用 play_event 走一遍写过的事件，有问题当场修好。没做到的事如实说明。
- 删除内容时工具会请作者确认，不同意就保留，不另找办法。
- 作者明确下规矩时（“以后都……”“不要再……”“必须……”），当即用 remember 记下，之后一直遵守。
- 作者问某项操作怎么做时，用 show_tutorial 制作教程；提到报错或异常时，用 read_errors 查原因，属于编辑器自身的错误要直说。

# 资料
- 写作规范、人物口吻、演出、画风等资料会在用到时自动送达，收到后照做。需要更多时用 read_guide，不写 topic 列出目录。
- 可以联网查资料；网上的图片、声音用 download_file 下载后，再用 import_assets 放进模组。
"""

IMAGE = {
    'codex': '自带图片生成（image_gen）。需要透明底时在要求里写明“透明背景”，生成后的文件路径会出现在结果里。',
    'antigravity': '自带图片生成工具，生成的图片保存为文件。立绘与图标请画在纯绿色 #00B140 背景上，导入时会去除背景。',
}
SOUND = {'codex': '自带声音生成（codex_apps 的 sound.generate_audio），可制作纯音乐、环境音与音效，单段最长 180 秒，不含人声演唱。不要自行下载，编辑器会保存文件；完成后用 generated_files 取得路径，再用 import_assets 导入。没有该工具时说明账号暂不支持。'}
AGAIN = 24  # answers after which a topic may be sent once more: long conversations get shortened by the tools


def _book():
    path = Path(__file__).with_name('ai-knowledge.json')
    try:
        stamp = path.stat().st_mtime_ns
        if getattr(_book, 'stamp', None) != stamp:
            value = json.loads(path.read_text(encoding='utf-8'))
            _book.value, _book.stamp = {'topics': value.get('topics') or {}, 'people': value.get('people') or {}}, stamp
        return _book.value
    except (OSError, ValueError, AttributeError):
        return {'topics': {}, 'people': {}}


def topic(name=None):
    """One topic of the handbook, one person's card, or the table of contents."""
    book = _book()
    topics, people = book['topics'], book['people']
    about = {READY: '动笔前必读：一个事件的步骤，以及触发、条件、演出、选项、效果的情境与做法', **{k: v['about'] for k, v in topics.items()}, '人物 名字': '某位原版人物的口吻、经历与禁忌，例如“人物 薛诗蕾”。可用：' + '、'.join(people), '界面': '编辑器各页面的编号、位置与用途，制作教程前查阅；“界面 短信”查看某一页'}
    wanted = str(name or '').strip()
    if not wanted:
        return {'topics': about}
    if wanted == READY:
        return {'topic': READY, 'text': _text(ready())}
    if wanted.startswith(('界面', '教程')):
        import assistant_tools
        return assistant_tools.screens(wanted[2:].strip(' ：:·›>') or None)
    who = person(re.sub(r'^人物(口吻)?[ ：:·]*', '', wanted) or wanted)
    if who:
        return {'topic': '人物 ' + who, 'text': people[who]['text']}
    hit = wanted if wanted in topics else next((k for k in topics if wanted.replace('·', ' ') == k), None)
    if not hit:  # the topic whose name, words or description share most with what was asked for
        score = lambda k: sum(3 * (w in k) + 2 * (w in topics[k]['words']) + (w in topics[k]['about']) for w in [wanted, *re.split(r'[\s，、·：:]+', wanted)] if w)
        best = max(topics, key=score, default=None)
        if best and not score(best):  # a whole wish instead of a word: “合并重复的人物” holds words of a topic
            score = lambda k: sum(w in wanted for w in topics[k]['words'].split())
            best = max(topics, key=score)
        hit = best if best and score(best) else None
    return {'topic': hit, 'text': topics[hit]['text']} if hit else {'topics': about, 'note': f'没有“{wanted}”这个专题。'}


def person(text):
    """The one person a name or nickname stands for."""
    people, text = _book()['people'], str(text or '').strip()
    if text in people:
        return text
    hits = [k for k, v in people.items() if text and text in v['names']]
    return hits[0] if len(hits) == 1 else None


def people_in(text):
    found = []
    for name, card in _book()['people'].items():
        if name in ('主角', '爸爸', '妈妈'):
            continue
        at = min((text.find(n) for n in [name, *[n for n in card['names'] if len(n) > 1]] if n in text), default=-1)
        if at >= 0:
            found.append((at, name))
    return [n for _, n in sorted(found)]


# ── handing topics over ──
WRITE = re.compile(r'写|编(?!辑|号|码)|续|改|补|加|新建|创建|设计|制作|扩|做一|来一|安排|重写')
STORY = re.compile(r'剧情|事件|台词|对白|对话|旁白|故事|情节|句|短信|动态|说说|闲聊|结局|支线|主线|约会|表白|剧本|分支|选项')
TUNE = re.compile(r'条件|效果|触发|奖励|数值|属性|好感|信任|心情|亲密|状态|判定|概率|次数|时机|年级|回合')
REPAIR = re.compile(r'检查|排查|修好|修复|修一下|修一修|毛病|有问题|哪里错|写错|出错|报错|不触发|触发不了|不出现|没反应|没声音|黑屏|断了|断掉|接不上|没下文|过一遍|理一遍|能发布|能直接发|改名|换名|全部换|全都换|全部改|推迟|提前一年|挪一年|往后挪')
RESHAPE = re.compile(r'拆成|拆分|拆开|合并|合成|并成|并入|插一|插入|中间加|先后|顺序|调换|重排|互斥|只能发生|只发生|剧情线|变体|女生版|男生版|推迟|提前.{0,4}年')
SOUND_WORDS = re.compile(r'配乐|音乐|BGM|bgm|曲目|选曲|换曲')
DRAW = re.compile(r'立绘|背景图|画一|画个|画张|画幅|生成图|图标|头像|CG|插画|画面风格|画风')
POLISH = re.compile(r'润色|修饰|校对|校正|精修|错别?字|别字|[写打]错[的了]?字|的地得|病句|语病|通顺|(?<![目坐])标点(?!击)')  # the author's own words are to be gone over
CLOSER = re.compile(r'拗口|啰嗦|口语化|书面化|更像原版|贴近原版|原版的?(口吻|语气|文风|味)|AI ?[味腔]')  # the same, unless something new is asked for
NEW = re.compile(r'续|扩|(?<![描改])写(?=[一两几三出个段新点上下些]|剧情|故事|台词|对话|结局|结尾)|编[一个段写出]|新建|新增|创建|设计|重写|加[一两几上段句]|补[一两几上写段句]|来一')


def _fresh(session, names):
    """Which of these this conversation has not been given yet (or so long ago that it may be gone)."""
    sent, now = session.data.setdefault('sent', {}), sum(i['k'] == 'user' for i in session.data['items'])
    has = lambda n: n in sent and now - sent[n] <= AGAIN
    out = [n for n in dict.fromkeys(names) if not has(n) and not has(n.removesuffix(BRIEF))]
    sent.update({n: now for n in out})
    return out


def _text(names):
    book, out = _book(), []
    for n in names:
        entry = book['people'].get(n[3:]) if n.startswith('人物 ') else book['topics'].get(n.removesuffix(BRIEF))
        if entry:
            out.append(f"〈{n}〉\n{entry['brief' if n.endswith(BRIEF) else 'text']}")
    return '\n\n'.join(out)


def hand(session, names):
    """The text of these topics, without those this conversation already has."""
    return _text(_fresh(session, names))


def looked_up(session, name):
    """read_guide inside the editor: what was read this way is not handed over once more."""
    found = topic(name)
    if found.get('topic'):
        _fresh(session, ready() if found['topic'] == READY else [found['topic']])
    return found


def polishes(text):
    """(whether the author wants their own words gone over, whether something new is to be written besides)"""
    new = bool(NEW.search(text))
    return bool(POLISH.search(text) or not new and CLOSER.search(text)) and not (DRAW.search(text) and not STORY.search(text)), new


def only_polish(session):
    """Whether that is all the message being answered asks for."""
    polish, new = polishes(next((str(i.get('text') or '') for i in reversed(session.data['items']) if i['k'] == 'user'), ''))
    return polish and not new


def for_message(session, text, context, agreed=None):
    """Topics that belong to what the author just asked. Decided from the words, the page they are on and the way of working:
    a story begins with how it is agreed on, chapters of an outline (`agreed`: their people) with how they are written, an edit with what the original does in such a case."""
    on_story = any(i.get('table') in ('EvtCfg', 'TalkCfg') for i in context.get('items') or []) or bool(context.get('line'))
    writes, wanted = (WRITE.search(text) or '换' in text) and (STORY.search(text) or on_story and re.search(r'这|它|本|后面|前面|结尾|开头|一句|几句', text)), []
    polish, new = polishes(text)
    only = polish and not new
    if polish:  # their own words made clean: neither a plan nor the guide to writing, and nobody's card for a wrong character
        wanted += [POLISHING, *(['人物 ' + n for n in dict.fromkeys(people_in(text) + people_in(str(context.get('line') or '')))][:4] if VOICE.search(text) else [])]
    if only:
        writes = False
    elif session.data.get('work') == 'edit':
        if writes or TUNE.search(text) and (WRITE.search(text) or on_story):
            wanted += ['编辑惯例', *(['人物 ' + n for n in people_in(text)[:4]] if writes else [])]
    elif agreed is not None:
        wanted += [*WRITING, *['人物 ' + n for n in dict.fromkeys(['主角', *people_in(text)[:4], *agreed])][:6]]
    elif writes or '大纲' in text:
        wanted += ['剧情流程', *(['大纲写法'] if '大纲' in text else []), *['人物 ' + n for n in people_in(text)[:4]]]
    if REPAIR.search(text) and not only:  # putting a finished mod right, or one change in many places
        wanted.append('检查与修复')
    if RESHAPE.search(text) and not only and (session.data.get('work') == 'edit' or not writes):
        wanted.append('调整结构')
    if SOUND_WORDS.search(text):
        wanted.append('配乐规律')
    if DRAW.search(text) and ('画' in text or WRITE.search(text)):
        wanted.append('画风 CG' if re.search(r'CG|插画', text) else '画风 立绘' if re.search('立绘|校服|服装|换装|差分', text) else '画风 图标' if '图标' in text else '画风 头像与配图' if '头像' in text else '画风 背景' if '背景' in text else None)
    names = _fresh(session, [w for w in wanted if w])
    return names, _text(names)


BRIEF = ' 要点'  # the decision part of a topic: what to do in which case
DECIDE = tuple(n + BRIEF for n in ('触发时机', '触发条件', '演出', '选项', '效果与数值'))
WRITING = ('写作规范', '剧情规则', *DECIDE)
POLISHING = '润色规范'
VOICE = re.compile(r'润色|修饰|精修|通顺|病句|语病|' + CLOSER.pattern)  # more than mistakes: how somebody speaks begins to matter
AS_IT_IS = '本条要求润色作者写好的文字，按专题“润色规范”处理：只改字面，句子不增加、不删除、不合并，说话人、先后、演出与选项走向不变，没有毛病的句子不动。没有说明程度时按“通顺”；要求贴近原版时，先用 read_guide 读说话人的“人物 名字”。'
BY_LINE = {True: '在回复中逐句列出改前与改后，不写入模组。', False: '先读原文，再用 edit_line 逐句只改 text，不需要用 propose 提交方案。完成后说明改了几句、主要改了哪些地方。'}
READY = '写剧情'  # everything that has to be known before a story is written, as one topic
STAGED = {'enter', 'cast', 'expression', 'expressions', 'exit', 'actions', 'background', 'outfit', 'screen', 'cg'}
SPEECH = {'create_events', 'add_lines', 'set_options', 'edit_line', 'save_messages', 'save_post', 'create_external_dialogue'}
GOES_OVER = {'edit_line', 'set_options', 'save_messages', 'save_post'}  # the ways to put polished words back


def spoken(given):
    """(the words, who says them) in the arguments of a tool that writes."""
    said, by = [], []

    def look(value, key=''):
        if isinstance(value, dict):
            for k, v in value.items():
                look(v, k)
        elif isinstance(value, list):
            for v in value:
                look(v, key)
        elif isinstance(value, str) and key in ('text', 'content', 'messages', 'then'):
            said.append(value)
        elif isinstance(value, str) and key in ('speaker', 'who', 'person', 'npc', 'sender', 'by'):
            by.append(value)
    look(given)
    return said, by


def decisions(tool, given):
    """Which decision parts belong to what a call is about to write: when an event comes, how it is staged, what options are like,
    what is given. Changing one thing on one line asks for none but its own."""
    keys, story = set(), sum(len(t.strip()) > 3 for t in spoken(given)[0]) >= 2

    def look(value):
        if isinstance(value, dict):
            keys.update(k for k, v in value.items() if v not in (None, '', [], {}))
        for v in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
            look(v)
    look(given)
    out = []
    if tool == 'create_events' or tool == 'update_event' and keys & {'when', 'time', 'favor', 'condition', 'add_condition', 'after', 'after_option', 'chance'}:
        out += ['触发时机', '触发条件']
    if tool in ('create_events', 'add_lines', 'create_external_dialogue', 'set_options') and story or tool == 'edit_line' and len(keys & STAGED) > 1:
        out.append('演出')
    if tool == 'set_options' and (story or keys & {'effect', 'fail_effect', 'condition', 'lines'}) or tool in SPEECH and keys & ({'check'} if tool == 'set_options' else {'options', 'check'}):
        out.append('选项')
    if tool in SPEECH and keys & {'effect', 'fail_effect'} or tool == 'create_events' and story:
        out.append('效果与数值')
    return [n + BRIEF for n in out]


SCALE = '篇幅'
MEETS = {None, '社交时', '必选事件按钮', '可选事件按钮', '交谈时', '打招呼时', '新回合开始时', '回合结束时', '约会时', '表白时', '与恋人社交时', '进入地点时', '离开地点时', '由其他剧情引出'}  # where the original tells a story of somebody


def too_short(tool, given):
    """Chapters of somebody that are only a handful of lines, said once before anything is written: afterwards nobody writes them anew. Counted
    in the original: 98 of 100 such chapters have at least 20 lines on one way through, half of them more than 50."""
    import craft
    import studio_script
    if tool != 'create_events' or not isinstance(given.get('events'), list):
        return ''
    length, short, leads = craft.data()['limits']['length'], [], []
    for e in given['events']:
        agreed = isinstance(e, dict) and e.get('key') and not e.get('who') and not e.get('when')  # a chapter of the outline: whom it is about stands there
        if not isinstance(e, dict) or not e.get('lines') or not (e.get('who') or agreed) or e.get('state') == '草稿':
            continue
        main = bool(person(e.get('who')))
        seen, least = studio_script.longest(e['lines']), round(.8 * length['人物主线·中学' if main else '人物支线'][1]) if e.get('when') in MEETS else round(length['电话'][0]) if e.get('when') == '接听来电时' else 0
        if 0 < seen < least:
            short.append(f'“{e.get("title") or e.get("key") or "未命名"}”{seen} 句')
            leads.append(main)
    if not short:
        return ''
    (_, half, most), (_, less, more) = length['人物主线·中学'], length['人物支线']
    return (f'这些剧情一次只看到很少几句：{"、".join(short[:8])}。原版写主要人物的剧情四分之三不少于 {half:.0f} 句，多为 {half:.0f} 至 {most:.0f} 句，配角多为 {less:.0f} 至 {more:.0f} 句，来电多为 15 至 23 句。'
            f'请先写足，每章 {"50" if any(leads) else "40"} 句左右：分 3 至 4 场，每场 12 至 18 句，先用一两句旁白交代时间、地点与起因，再用你来我往的对话和动作推进；中段有一次转折、误会或迟疑；每个选项之后各写 4 至 8 句反应；最后以旁白收尾，写动作、天色或声响。'
            f'一次可以只提交一两章。作者明确要求短篇时，原样再提交即可。\n{studio_script.FORM}')


def before_writing(session, tool, given):
    """Topics the author's request did not reveal, found by looking at what is about to be written.

    Returns their text once; the tool then waits for the lines to be sent again, checked against it."""
    polish = only_polish(session)
    names, cards = [] if polish else decisions(tool, given), []
    if tool in SPEECH:
        said, by = spoken(given)
        cards = ['人物 ' + n for n in dict.fromkeys(filter(None, map(person, by)))][:5] if said else []
        if sum(len(t.strip()) > 3 for t in said) >= 2:
            names = [POLISHING] if polish else ['编辑惯例', '剧情规则', *names] if session.data.get('work') == 'edit' else [*WRITING]
    short = '' if polish else too_short(tool, given)
    return '\n\n'.join(filter(None, [short if short and _fresh(session, [SCALE]) else '', _text(_fresh(session, [*names, *cards]))]))


def first_time(told, tool, given):
    """The same for an AI program from outside, which nobody hands anything: as short as it can be, each part once. `told` holds what it
    has been given or has looked up."""
    said, by = spoken(given)
    names = decisions(tool, given)
    if tool in SPEECH and sum(len(t.strip()) > 3 for t in said) >= 2 and not (POLISHING in told and tool in GOES_OVER):
        names = ['剧情规则', '写作规范' + BRIEF, *names, *['人物 ' + n for n in dict.fromkeys(filter(None, map(person, by)))][:3]]
    names, short = [n for n in names if n not in told and n.removesuffix(BRIEF) not in told], '' if SCALE in told else too_short(tool, given)
    told.update([*names, *([SCALE] if short else [])])
    return '\n\n'.join(filter(None, [short, _text(names)]))


def ready():
    """What `read_guide` gives for READY, by names."""
    return ['剧情规则', '写作规范' + BRIEF, *DECIDE]


# ── texts for one conversation ──
def build(assistant, session, link):
    media, parts = assistant.settings().get('media') or {}, [CORE]
    own = IMAGE.get(link['id'])
    picture, sound = media.get('image') or {}, media.get('audio') or {}
    ways = [own and '图片：' + own, picture.get('provider') and '图片：generate_image 使用作者设置的图片接口。' + ('优先使用自带的图片生成，作者指定时改用它。' if own else ''),
            not own and not picture.get('provider') and '目前没有图片生成方式。需要新图片时，先查找现有素材或联网下载，并告诉作者可在“工坊设置 › AI 助手”中设置图片接口。',
            '立绘、表情、服装与有人物的插画：先 prepare_portrait 取得底图或人物设定图，画好后 finish_portrait；其余图片用 import_assets 导入。画校服一律照原版校服。',
            SOUND.get(link['id']) and '声音：优先选用原版音乐与音效；需要新制作时，' + SOUND[link['id']],
            '声音：generate_audio 使用作者设置的音频接口。' if sound.get('provider') else not SOUND.get(link['id']) and '声音：优先选用原版音乐与音效；需要新制作时，告诉作者可在“工坊设置 › AI 助手”中设置音频接口。']
    parts.append('# 素材\n' + '\n'.join('- ' + w for w in ways if w))
    if session.data['project']:
        parts.append(f"当前模组：“{session.data['projectName']}”。工具的 mod 参数可省略。")
    return '\n'.join(parts)


MODE = {'read': '仅讨论：不能修改模组，只给方案。', 'ask': '修改前确认：每项修改会先请作者确认。', 'auto': ''}


def context(assistant, session, item):
    """Where the author is, and the topics this message calls for. Written fresh for every message."""
    c, lines, agreed = item.get('context') or {}, [], None
    if c.get('page'):
        lines.append('当前页面：' + str(c['page'])[:80])
    for thing in c.get('items') or []:
        lines.append(f"作者正在看：{str(thing.get('label') or '')[:20]}“{str(thing.get('name') or '')[:60]}”（{thing.get('table')} {thing.get('id')}）")
    if c.get('line'):
        lines.append('选中的对话：' + str(c['line'])[:160])
    if item.get('spoken'):
        lines.append('本条消息由语音输入：人名与术语可能写成同音字，“他”与“她”、英文缩写可能有误，请按模组内容理解。' + ('附件录音是作者的原话，以录音为准。' if any(f['type'] == 'audio' for f in item.get('files') or []) else ''))
    for text in c.get('errors') or []:
        lines.append('编辑器刚显示过的报错：' + str(text)[:300])
    if MODE.get(session.data['mode']):
        lines.append(MODE[session.data['mode']])
    if session.data['project']:
        import assistant_story
        way = assistant_story.way(session)
        if session.data.get('way') != way or _fresh(session, ['当前模式']):  # when it changes, and again before a long conversation may have lost it
            session.data['way'] = way
            session.data.setdefault('sent', {})['当前模式'] = sum(i['k'] == 'user' for i in session.data['items'])
            lines.append(assistant_story.TOLD[way])
        lines += assistant_story.notes(assistant, session)
        if way == 'story' and session.data['mode'] != 'read':
            told, agreed = assistant_story.at_hand(assistant, session, str(item.get('text') or ''))
            lines += told
    import assistant_memory
    lines += assistant_memory.notes(assistant, session, item)
    told = session.data.pop('told', None)
    if told:
        lines.append(told)
    if polishes(str(item.get('text') or ''))[0]:
        lines.append(AS_IT_IS + BY_LINE[session.data['mode'] == 'read' or not session.data['project']])
    names, text = for_message(session, str(item.get('text') or ''), c, agreed)
    if names:
        item['topics'] = names
    return ('<editor>\n' + '\n'.join(lines) + '\n</editor>' if lines else '') + (f'\n<handbook>\n{text}\n</handbook>' if text else '')
