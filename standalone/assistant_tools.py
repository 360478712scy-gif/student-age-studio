"""Tools that only make sense for the assistant inside the editor: looking at the window, asking the author, showing
pictures, having somebody direct who sees the stage, and making new pictures and sounds through the author's own services."""
import base64
import io
import json
import re
import zlib
from pathlib import Path

import wording


def _tool(name, title, description, properties, required=(), read_only=True):
    return {'name': name, 'title': title, 'description': description, 'inputSchema': {'type': 'object', 'properties': properties, **({'required': list(required)} if required else {})},
            'annotations': {'readOnlyHint': read_only, 'destructiveHint': False, 'idempotentHint': read_only}}


def _error(text, code='error'):
    import studio_agent
    return studio_agent.AgentError(text, code=code)


# ── the window ──
def open_in_editor(h, a):
    table, ident = str(a.get('table') or ''), str(a.get('id') or '')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*Cfg', table) or not ident:
        raise _error('请写明 table 与 id，例如 table="EvtCfg"。')
    h.assistant.publish({'t': 'open', 's': h.session.id, 'project': h.session.data['project'], 'table': table, 'id': ident})
    return {'opened': True}


def ask_user(h, a):
    options = [{'id': str(o), 'label': str(o)} if not isinstance(o, dict) else {'id': str(o.get('label')), 'label': str(o.get('label')), 'note': str(o.get('note') or '')} for o in a.get('options') or []][:6]
    answer = h.assistant.ask(h.session, {'title': str(a.get('question') or '请选择'), 'options': options, 'free': True})
    return {'answer': answer or '用户没有作答，请自行按最合理的方式处理。'}


def show_tutorial(h, a):
    """A walk through the real window, written on the spot. It waits in the conversation until the author starts it."""
    book, steps = _screens(), []
    for raw in a.get('steps') or []:
        page = str(raw.get('page') or '').strip()
        page = page if page in book else next((k for k, v in book.items() if v['label'] == page), None)
        if not page:
            raise _error(f"没有“{raw.get('page')}”这个页面。用 read_guide(topic=\"界面\") 查看页面编号。")
        at = str(raw.get('at') or '').strip()
        if at and at not in book[page]['spots']:
            raise _error(f"“{book[page]['label']}”页没有位置“{at}”。可用：" + '、'.join(f"{k}（{v}）" for k, v in book[page]['spots'].items()))
        text = str(raw.get('text') or '').strip()
        if text:
            steps.append({'page': page, 'label': book[page]['label'], **{k: str(raw[k]).strip()[:80] for k in ('field', 'button', 'title') if raw.get(k)}, **({'at': at} if at else {}), 'text': text[:400]})
    if not steps:
        raise _error('请写明 steps，每步至少有 page 与 text。')
    h.assistant._put(h.session, {'k': 'tutorial', 'title': str(a.get('title') or '操作教程')[:60], 'steps': steps[:12]})
    return {'shown': len(steps[:12]), 'note': '教程已显示在对话中，作者点击“开始”后逐步演示。回复中只需一句说明，不必重复步骤。'}


def _screens():
    """Pages of the editor and the places on them that can be pointed at, from the same file the guide uses."""
    import json
    here = Path(__file__).parent
    book = json.loads((here / 'desk-guide-text.json').read_text(encoding='utf-8'))
    source = (here / 'desk-map.js').read_text(encoding='utf-8')
    labels = dict(re.findall(r"'?([a-z-]+)'?: \{ label: '([^']+)'", source)) | {'stage': '剧本'}
    return {k: {'label': labels[k], 'spots': {i: s.get('title') or i for i, s in v.get('steps', {}).items()}, 'texts': {i: s.get('text') or '' for i, s in v.get('steps', {}).items()}} for k, v in book.items() if k in labels}


def screens(wanted=None):
    """The part of the handbook about the editor itself."""
    book = _screens()
    if wanted:
        hit = next((k for k, v in book.items() if wanted in (k, v['label'])), None) or next((k for k, v in book.items() if wanted in v['label'] or v['label'] in wanted), None)
        if hit:
            v = book[hit]
            return {'page': hit, 'label': v['label'], 'spots': {k: f"{t}：{v['texts'][k]}" for k, t in v['spots'].items()}}
    return {'pages': {k: f"{v['label']}（{'、'.join(f'{i}={t}' for i, t in v['spots'].items())}）" for k, v in book.items()},
            'use': 'show_tutorial 的 page 写页面编号；at 写括号中的位置编号，field 写字段名（与配置表字段相同），button 写按钮上的文字，三者择一。某一页的详细说明：read_guide(topic="界面 短信")。'}


# ── what went wrong ──
def read_errors(h, a):
    """Recent error reports of the editor and the errors in the game's own log."""
    server, count, wanted = h.assistant.server, max(1, min(12, int(a.get('count') or 5))), str(a.get('text') or '').strip()
    logs, editor = server.error_logs, []
    try:
        files = list(reversed(logs._files()))
    except OSError:
        files = []
    for path in files:
        try:
            text = path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        if wanted and wanted not in text:
            continue
        editor.append({'file': path.name, 'text': text[:1200] + ('\n……\n' + text[-1400:] if len(text) > 2700 else text[1200:])})
        if len(editor) >= count:
            break
    slow = logs.root / 'slow-requests.log'
    return {'editor': editor or '没有错误记录。', 'slow': slow.read_text(encoding='utf-8', errors='replace').splitlines()[-8:] if slow.is_file() else [], 'game': _game_errors(server.store.mods.parent, wanted),
            'judge': '堆栈落在 server.py、*.py 或 *.js 且不是文件占用、权限、磁盘已满或模组配置文件格式错误时，属于编辑器自身的问题：如实告诉作者这是编辑器的错误，说明影响范围与可行的绕过办法，建议附上对应的错误日志反馈。落在游戏日志中的错误，先核对涉及的编号是否来自本模组。'}


def _game_errors(folder, wanted='', limit=14):
    out = []
    for name in ('Player.log', 'Player-prev.log'):
        path = folder / name
        try:
            size = path.stat().st_size
            with path.open('rb') as file:
                file.seek(max(0, size - 6_000_000))
                lines = file.read().decode('utf-8', 'replace').splitlines()
        except OSError:
            continue
        seen, blocks = {}, []
        for i, line in enumerate(lines):
            if not re.search(r'(Exception|Error|错误|失败|not found|找不到)', line) or line.startswith(('  at ', 'at ', 'UnityEngine.', 'Fallback handler')):
                continue
            key = re.sub(r'\d+', '#', line)[:120]
            if key in seen:
                seen[key]['times'] += 1
                continue
            trace = [x.strip() for x in lines[i + 1:i + 9] if re.match(r'\s*(at |[A-Za-z_][\w.`]*[:.][\w<>`.]+ ?\()', x)][:6]
            seen[key] = {'text': line.strip()[:400], 'trace': trace, 'times': 1}
            blocks.append(seen[key])
        if wanted:
            blocks = [b for b in blocks if wanted in b['text'] or any(wanted in t for t in b['trace'])]
        import datetime
        out.append({'file': name, 'modified': datetime.datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y-%m-%d %H:%M'), 'errors': blocks[-limit:]})
    return out or '未找到游戏日志。'


# ── pictures ──
def _picture(path, limit=1024):
    from PIL import Image
    with Image.open(path) as image:
        size, image = image.size, image.convert('RGBA')
        image.thumbnail((limit, limit))
        if image.getextrema()[3][0] == 255:
            image, kind = image.convert('RGB'), 'JPEG'
        else:
            kind = 'PNG'
        out = io.BytesIO()
        image.save(out, kind, **({'quality': 86} if kind == 'JPEG' else {'optimize': True}))
    return {'type': 'image', 'data': base64.b64encode(out.getvalue()).decode(), 'mimeType': 'image/' + kind.lower()}, size


def view_picture(h, a):
    """A picture as the model sees it: from the mod, from the original game, or a file on this computer."""
    import server
    store, content = h.assistant.server.store, []
    for name in ([a['path']] if isinstance(a.get('path'), str) else a.get('path') or [])[:6]:
        target = Path(name).expanduser()
        try:
            if not (target.is_absolute() and target.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif', '.tga') and target.is_file()):
                target = store.asset(a.get('mod') or h.session.data['project'], name)
            picture, size = _picture(target)
            content += [{'type': 'text', 'text': f'{name}：{size[0]}×{size[1]}'}, picture]
        except (server.ApiError, OSError, ValueError) as error:
            wording.keep(error, '查看图片')
            content.append({'type': 'text', 'text': f'{name}：无法读取（{wording.why(error)}）'})
    return {'_content': content or [{'type': 'text', 'text': '请在 path 中写明图片。'}]}


# ── somebody who sees the stage goes over an event ──
DIRECT = _tool('direct_event', '看画面排演出', '重排一个事件的演出：由看得到分镜的导演逐句调整站位、朝向、表情与动作，台词不变，约两分钟。作者嫌演出不好看、要求动起来或重排时才用；wish 照作者的原话写。',
               {'event': {'type': ['string', 'integer']}, 'wish': {'type': 'string'}}, ['event'], False)
SHOWS = 12  # so many changes are told one by one
STAGE = re.compile('演出|站位|登场|退场|表情(?!包)|动作(?!游戏)|镜头|走位|画面|气泡|震动|闪白|朝向|走近|走动|转身|背对|面对面|跳动|摇晃')
MOVES = re.compile('走|跑|退|站|坐|蹲|跪|躺|靠|凑|围|扑|抱|推(?!送|荐)|拉|跳|抬头|低头|回头|扭头|点头|摇头|鞠躬|起身|背过|背着身|面向|面对|看向|转(?![发账告载学])|进来|出去|离开|过来|过去|上前|中间|[左右](?:边|侧)|距离|隔(?!天|壁)|(?<![附最])近|远')  # of somebody on a stage
WRITING = re.compile('写|旁白|台词|描写|对白|句子|文字|生成|情节|短信|画风|插图|插画|配图|小游戏')


def on_stage(helper, project, wish='', *others):
    """What the author wants to be seen, for whoever directs, as the arguments of assistant_eyes.look: `wish`, the 演出要求 of a chapter, but for sentences that are only about a message or
    a post, which come on no stage; what `others`, wishes about the writing of whole chapters, say about the stage; and apart from these, because most of it is meant for the words, what else
    there is of it and the rules that hold for good."""
    import studio_craft
    said = lambda text: [x.strip() for x in re.split(r'(?<=[。；！？\n])', str(text or '')) if x.strip()]

    def seen(x):
        bare = studio_craft.POST.sub('', studio_craft.SMS.sub('', x))
        return bare == x or STAGE.search(bare) or MOVES.search(bare)
    try:
        memory = helper.memory.state(project)
        rules = [r['text'] for r in memory['rows'] if r['kind'] == 'rule' and r['on'] and r['scope'] in ('all', project)] if memory['on'] else []
    except OSError:  # held by somebody at this moment
        rules = []
    about = [x for text in others for x in said(text) if STAGE.search(x)]
    found = {'wish': [*filter(seen, said(wish)), *(x for x in about if not WRITING.search(x))],
             'rules': [*(x for x in about if WRITING.search(x)), *(x for text in rules for x in said(text) if STAGE.search(x) and not WRITING.search(x))]}
    return {k: '\n'.join(dict.fromkeys(some))[:2000] for k, some in found.items() if some}


def directed(event, found):
    """What has come of a look (assistant_eyes.look), for the assistant and for the row in the conversation."""
    done, more = found['done'], len(found['done']) - SHOWS
    unmet = found.get('unmet') or []
    note = ('' if found['saw'] and done and not unmet else '对照画面逐句看过' if found['saw'] else '当前模型不能查看图片，按文字与坐标逐句看过' if found.get('blind', True) else '图片没有发送成功，按文字与坐标逐句看过')
    note += '，提出的调整都没有执行' + ('' if done else '，演出保持原样') if unmet else '' if done else '，没有需要改动的地方'
    return {'event': event, 'changed': len(done), **({'done': [*done[:SHOWS], *([f'另有 {more} 处。'] if more > 0 else [])]} if done else {}), **({'left': found['left'][:6]} if found['left'] else {}), **({'note': note + '。'} if note else {}), **({'unmet': [*unmet[:4], *([f'另有 {len(unmet) - 4} 处。'] if len(unmet) > 4 else [])]} if unmet else {}),
            'next': f'用一两句话告诉作者{"调整没有执行的原因" if unmet else "调整了什么"}。整个事件不必再用 suggest_staging 编排。'}


def direct_event(h, a):
    """It asks the model of the conversation twice, in a conversation of its own, and takes a minute or two: whoever has called may have given up by then and call again. One goes
    after the other, and in the same answer the same event is only gone over again when something in it has changed. A stop, 仅讨论 and an error mean that nothing is written."""
    import assistant_eyes
    import assistant_reader
    import assistant_story
    from assistant_links import LinkError
    s, helper, author, lock = h.session, h.assistant, h.get_studio(), h.assistant.server.location_lock
    pid = s.data['project']
    if not pid:
        raise _error('编辑器中没有打开模组。')
    with lock:
        doc = author._load(pid)[1]
        event = author._event_id(doc, a.get('event'))
        if not author._own(doc, 'events', event):
            raise _error('只能编排本模组的事件。要修改原版事件先用 adopt_original 放进模组。')
        if not author._chain(doc, event):
            raise _error('这个事件还没有对话。')

    def now():
        with lock:
            doc = author._load(pid)[1]
            return zlib.crc32(json.dumps([doc['talks'][str(t)] for t in author._chain(doc, event)], sort_keys=True).encode())

    def goes_on(words):
        if s.stopping or s.data['mode'] == 'read':  # also right before it is written
            raise assistant_reader.Stopped
    try:
        with assistant_reader.turn(s, 'directing'):
            asked = [assistant_story.turn(s), event, str(a.get('wish') or '').strip()]
            if s.directed.get('of') != [*asked, now()]:
                found = assistant_eyes.look(helper, s, author, pid, event, show=goes_on, **{**on_stage(helper, pid), 'wish': asked[2]})  # said about this very staging: every word of it counts
                s.directed = {'of': [*asked, now()], 'answer': directed(event, found)}
            return s.directed['answer']
    except assistant_reader.Stopped:
        raise _error('没有写入：' + ('当前为“仅讨论”。' if s.data['mode'] == 'read' else '本次回复已经结束。' if s.stopping or s.deleted or not s.running else '该事件已不在模组中。'), 'not_allowed') from None
    except LinkError as error:
        raise _error('没有写入，演出保持原样。' + wording.told(error), 'no_answer') from None


# ── what a tool is about to write, for an author who wants to see it first ──
SAID = {'title': '名称', 'name': '名称', 'storyline': '剧情线', 'when': '触发时机', 'who': '人物', 'place': '地点', 'time': '时间', 'after': '前置事件', 'not_after': '不得发生过', 'after_option': '前置选项', 'condition': '触发条件', 'chance': '触发概率', 'times': '触发次数', 'action': '行动', 'item': '物品', 'target': '目标',
        'speaker': '说话人', 'displayName': '显示名称', 'text': '内容', 'enter': '登场', 'cast': '登场人物', 'expression': '表情', 'expressions': '表情', 'feelings': '情绪', 'outfit': '服装', 'exit': '退场', 'background': '背景', 'sound': '音效', 'music': '背景音乐', 'cg': 'CG', 'screen': '屏幕效果', 'actions': '动作', 'effect': '效果', 'reward': '奖励', 'check': '成功判定', 'next': '下一句', 'next_if_failed': '判定失败后的下一句', 'after_line': '须听过的台词', 'favor': '好感要求', 'exclude': '互斥事件', 'before': '插在此事件之前', 'then': '结束后播放', 'copy_of': '复制自', 'replace': '替换文字', 'split_at': '拆分起点', 'merge': '并入本事件', 'add_condition': '增加条件', 'remove_condition': '去掉条件',
        'switch_as': '各处按开关一直', 'off': '不再出现', 'instead': '由此事件代替', 'fit': '理顺年级与好感', 'only': '只保留这些事件', 'remove': '删除', 'add_note': '补写备注', 'order': '先后', 'year': '年份', 'season': '季节', 'month': '月份', 'round': '回合', 'holiday': '寒暑假', 'event': '事件', 'any': '其一',
        'love_nickname': '恋爱后的称呼', 'social': '社交', 'personality': '性格', 'gifts': '送礼喜好', 'grow_like': '成长参照', 'start': '初始属性', 'speciality': '初始特性', 'trait': '至交特质', 'focus': '欣赏的属性', 'minigame': '共同游玩', 'space': '企鹅空间', 'signature': '签名', 'outfits': '服装', 'option': '按钮文字', 'uses': '播放位置', 'switch': '原开关',
        'person': '人物', 'gender': '性别', 'introduction': '介绍', 'nickname': '昵称', 'birthday': '生日', 'telephone': '电话', 'sender': '发送人', 'by': '发布人', 'comments': '评论', 'pictures': '图片', 'likes': '点赞', 'replies': '回复', 'note': '备注', 'state': '状态', 'rename': '新名称', 'file': '文件', 'from': '自', 'to': '至', 'grade': '年级', 'volume': '音量', 'loop': '循环', 'views': '浏览次数', 'leads': '走向', 'path': '文件',
        'mood': '气氛', 'staging': '演出', 'highlights': '点亮人物', 'paper': '纸条', 'time_limit': '限时', 'seconds': '秒数', 'choose': '到时自动选择', 'max_options': '显示的选项数', 'fail_effect': '未通过时的效果', 'next_event': '接着的事件', 'state_id': '状态', 'copy_from': '复制自', 'always': '必须配乐'}
NAMED = {'place': 'MapCfg', 'item': 'ItemCfg', 'background': 'BgCfg', 'music': 'AudioCfg', 'sound': 'AudioCfg', 'cg': 'CGCfg', 'state_id': 'PersonStateCfg', **dict.fromkeys(('who', 'speaker', 'person', 'sender', 'by'), 'PersonCfg')}  # what may be written as a number
ASSETS = {'background': '背景', 'cg': 'CG', 'icon': '物品图标', 'action_icon': '行动图标', 'avatar': '头像', 'picture': '图片', 'music': '背景音乐', 'sound': '音效', 'ambient': '环境音', 'portrait': '立绘', 'video': '视频'}
RULES = {'condition': 'condition', 'add_condition': 'condition', 'remove_condition': 'condition', 'check': 'condition', 'effect': 'effect', 'reward': 'effect'}


def told(assistant, session, name, given, limit=60):
    """The arguments of a tool in the author's words: no names of fields, conditions and effects spelled out."""
    import studio_author
    store, project, out = assistant.server.store, session.data['project'], []
    author = studio_author.Author.around(store)
    named = author.names(project, author._load(project)[1])[0]

    def title(table, value):
        return (named(table, int(value)) or value) if str(value).lstrip('-').isdigit() else value

    def rule(kind, value):
        try:
            return '；'.join(filter(None, (x['say'] for x in author.explain(project, kind, value)['items'])))
        except Exception:  # not written the way the game wants it: the tool will say so itself
            return ''

    def short(value):
        if isinstance(value, dict):
            return '、'.join(f'{SAID.get(k, k) if re.fullmatch(r"[a-z_A-Z]+", str(k)) else k} {short(title(NAMED[k], v) if k in NAMED and not isinstance(v, (dict, list)) else v)}' for k, v in value.items() if v not in (None, '', [], {}))
        if isinstance(value, list):
            return '、'.join(filter(None, map(short, value)))
        return '是' if value is True else '否' if value is False else str(value)

    def line(ident, event):
        """A line by its words: its number says nothing to an author. “12” is the twelfth line of the event."""
        if not re.fullmatch(r'\d+', str(ident).strip()):
            return f'“{ident}”'
        rows, ident = store.editing_rows(store.project(project), 'TalkCfg'), int(ident)
        row = rows.get(str(ident)) or rows.get(str(int(event) * 1000 + ident) if str(event).isdigit() else '') or {}
        text, who = re.sub(r'<[^>]*>|\s+', ' ', str(row.get('content') or '')).strip(), [w for w in row.get('roleIds') or [] if w >= 0]
        return ('、'.join(str(row.get('roleName') or title('PersonCfg', w)) for w in who) or '旁白') + f'“{text[:24]}{"……" if len(text) > 24 else ""}”' if text else f'第 {ident % 1000} 句'

    def walk(value, deep):
        pad = '　' * deep
        for k, v in value.items():
            if v in (None, '', [], {}) or k in ('mod', 'expect', 'key', 'id', 'talk_id', 'line_ids', 'root', 'post', 'rejoin', 'rejoin_to', 'goto', 'goto_if_failed', 'apply'):
                continue
            if k in NAMED and not isinstance(v, dict):
                out.append(f"{pad}{SAID[k]}：{'、'.join(str(title(NAMED[k], x)) for x in (v if isinstance(v, list) else [v]))}")
            elif k == 'time' and isinstance(v, dict):
                import studio_logic
                out.append(f"{pad}时间：" + '，'.join(filter(None, [f"{SAID[n]}{studio_logic.round_text(int(v[n]))}" if str(v.get(n) or '').isdigit() else f"{SAID[n]}{short(v[n])}" if v.get(n) else '' for n in ('from', 'to')] + [short({n: x for n, x in v.items() if n not in ('from', 'to')})])))
            elif k == 'events' and name == 'order_events' and isinstance(v, list):
                more = lambda x: '、'.join(f'{SAID[n]} {short(x[n])}' for n in ('time', 'favor') if x.get(n) not in (None, ''))
                out.append(f"{pad}先后：" + ' → '.join(f"{title('EvtCfg', x.get('event') or x.get('id') or x.get('title'))}{f'（{more(x)}）' if more(x) else ''}" if isinstance(x, dict) else str(title('EvtCfg', x)) for x in v))
            elif k == 'events' and isinstance(v, (list, dict)) and not (isinstance(v, list) and any(isinstance(x, dict) for x in v)):
                out.append(f"{pad}事件：" + '、'.join(f"{title('EvtCfg', x)}{'（' + short(v[x]) + '）' if isinstance(v, dict) else ''}" for x in v))
            elif k in ('after', 'to') and name in ('save_messages', 'save_post'):  # behind which message, after how many seconds, under which comment
                out.append(f"{pad}{'回复评论' if k == 'to' else '接在短信之后' if name == 'save_messages' else '延迟秒数'}：{short(v)}")
            elif k in ('after', 'not_after', 'exclude', 'before', 'copy_of', 'merge') or k == 'then' and not isinstance(v, (list, dict)):
                called = lambda x: '或'.join(map(called, x)) if isinstance(x, list) else '或'.join(map(called, x.get('any') or [])) if isinstance(x, dict) else str(title('EvtCfg', x))
                out.append(f"{pad}{SAID[k]}：{'、'.join(map(called, v if isinstance(v, list) else [v]))}")
            elif k == 'as':
                out.append(f"{pad}用途：{ASSETS.get(v, v)}")
            elif k == 'into' and isinstance(v, dict):
                schema = assistant._schema(str(v.get('table')))
                out.append(f"{pad}填入：{schema['label']}“{title(str(v.get('table')), v.get('id'))}”的{schema['fields'].get(v.get('field'), '对应位置')}")
            elif k in RULES and isinstance(v, str):
                out.append(f'{pad}{SAID[k]}：{v}')
            elif k in RULES and isinstance(v, list) and all(isinstance(x, (list, str)) for x in v):
                out.append(f"{pad}{SAID[k]}：{rule(RULES[k], v) or '共 ' + str(len(v)) + ' 项'}")
            elif k in ('lines', 'then', 'fail_lines', 'messages') and isinstance(v, list):
                out.extend([f'{pad}未通过时：'] if k == 'fail_lines' else [])
                for x in v:
                    if isinstance(x, dict) and set(x) == {'replies'}:
                        walk(x, deep)
                    elif isinstance(x, dict):
                        out.append(f"{pad}{title('PersonCfg', x['speaker']) if x.get('speaker') not in (None, '') else '旁白' if k not in ('messages', 'then') else '短信'}：{x.get('text') or '……'}")
                        walk({n: y for n, y in x.items() if n not in ('speaker', 'text')}, deep + 1)
                    else:
                        out.append(f'{pad}短信：{short(x)}')
            elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                for x in v:
                    head = next((n for n in ('title', 'name', 'text', 'file') if x.get(n)), None)
                    out.append(f"{pad}{ {'events': '事件', 'options': '选项', 'replies': '回复', 'storylines': '剧情线', 'comments': '评论', 'add_comments': '添加评论', 'add': '添加短信', 'uses': '播放位置', 'items': '素材'}.get(k, '内容')}：{short(x[head]) if head else ''}")
                    walk({n: y for n, y in x.items() if n != head}, deep + 1)
            else:
                out.append(f"{pad}{SAID.get(k, '其他设置')}：{'不自动编排' if v == 'manual' else short(v)}")
    if name == 'direct_event':
        return '\n'.join(filter(None, [f"事件：{title('EvtCfg', given.get('event'))}", given.get('wish') and f"要求：{given['wish']}", '对照画面调整站位、朝向、表情与动作，台词不变']))
    if name in ('suggest_staging', 'score_event'):
        event, felt = given.get('event'), given.get('feelings') or {}
        out = [f"事件：{'、'.join(str(title('EvtCfg', x)) for x in (event if isinstance(event, list) else [event]))}" if event else f"剧情线：{given.get('storyline')}"]
        for b in given.get('beats') or []:
            said = [f'{label} {short(b[k])}' for k, label in (('mood', '情绪'), ('scene', '场面'), ('strength', '强度')) if b.get(k)] + ([f"曲目 {title('AudioCfg', b['music'])}"] if b.get('music') else [])
            out.append(f"从{line(b.get('from'), event)}起：{'，'.join(said)}")
        out += ['情绪：'] * bool(felt) + [f'　{line(k, event)}：{short(v)}' for k, v in felt.items()]
        if name == 'score_event':
            return '\n'.join([*out, '替换已有的配乐' if given.get('replace') else '已有的配乐不变', *(['必须配乐'] if given.get('always') else [])])
        if given.get('orders'):  # “[16] 主角 走近 罗晓纯”
            said = [re.match(r'\W*(?:第\s*)?(\d+(?:\s*[、,，]\s*\d+)*)[\s句]*\W*(.*)', row) or ['', '', row.strip()] for x in ([given['orders']] if isinstance(given['orders'], str) else given['orders']) for row in str(x).split('\n') if row.strip()]
            return '\n'.join([*out, *('、'.join(line(n, event) for n in re.findall(r'\d+', m[1])) + ('：' if m[1] else '') + m[2] for m in said[:limit])]) + (f'\n……共 {len(said)} 处' if len(said) > limit else '')
        return '\n'.join([*out, '补上登场、站位、表情、动作与退场，' + ('替换这些句子已有的表情' if given.get('replace') else '已有的演出不变')])
    if name == 'json_file':
        if given.get('repair'):
            return '修复 JSON 文件的格式错误，原文件先备份'
        if given.get('set'):
            stem = str(given.get('path') or '').rsplit('/', 1)[-1].removesuffix('.json')
            return '\n'.join([f"{assistant._schema(stem)['label']}：{title(stem, k)}\n　{short({assistant._schema(stem)['fields'].get(f, f): v for f, v in row.items()} if isinstance(row, dict) else row)}" for k, row in list(given['set'].items())[:limit]])
        return f"文件：{given.get('path')}\n整体替换为 {len(str(given.get('text') or ''))} 字的新内容"
    if name == 'batch_edit':
        where = f"剧情线“{given['storyline']}”" if given.get('storyline') else f"{len(given['events'])} 个事件" if given.get('events') else '整个模组'
        if given.get('amounts') or given.get('swap'):
            table = {'music': 'AudioCfg', 'background': 'BgCfg', 'place': 'MapCfg', 'person': 'PersonCfg', 'item': 'ItemCfg', 'cg': 'CGCfg', 'action': 'ActionCfg', 'state': 'PersonStateCfg'}
            said = [f'“{k}”{"增加的数值" if not isinstance(v, dict) or not v.get("of") else "的数值（" + str(v["of"]) + "）"}：{short({ {"max": "最多", "min": "最少", "change": "改为"}.get(a, a): b for a, b in v.items() if a != "of"}) if isinstance(v, dict) else v}' for k, v in (given.get('amounts') or {}).items()]
            said += [f'{ASSETS.get(k) or SAID.get(k, k)}“{title(table.get(k, ""), a)}”换成“{title(table.get(k, ""), b)}”' for k, pairs in (given.get('swap') or {}).items() if isinstance(pairs, dict) for a, b in pairs.items()]
            return f'范围：{where}\n' + '\n'.join([*said, *(f'“{a}”改为“{b}”' for a, b in (given.get('replace') or {}).items())])
        return f'范围：{where}\n' + ('\n'.join(f'“{a}”改为“{b}”' for a, b in (given.get('replace') or {}).items()) if given.get('replace') else f"时间与台词中的年份、年级{'推迟' if int(given.get('shift_years') or 0) > 0 else '提前'} {abs(int(given.get('shift_years') or 0))} 年") + (f"\n保留不变：{'、'.join(map(str, given['keep']))}" if given.get('keep') else '')
    if name == 'save_records':
        for table, rows in (given.get('set') or {}).items():
            schema = assistant._schema(table)
            for ident, row in (rows.items() if isinstance(rows, dict) else ()):
                old = store.editing_rows(store.project(project), table).get(str(ident)) or {}
                row = row if isinstance(row, dict) else {}
                out.append(f"{schema['label']}：{row.get('name') or row.get('title') or old.get('name') or old.get('title') or ident}{'' if old else '（新建）'}")
                out += [f"　{schema['fields'].get(k, '其他设置')}：{rule('effect' if 'ffect' in k or k == 'reward' else 'condition', v) or '共 ' + str(len(v)) + ' 项' if isinstance(v, list) and v and all(isinstance(x, list) for x in v) else short(v) or '（空）'}" for k, v in row.items()]
    else:
        talks = store.editing_rows(store.project(project), 'TalkCfg') if given.get('talk_id') or given.get('line_ids') else {}
        for ident in [given['talk_id']] if given.get('talk_id') else (given.get('line_ids') or [])[:3]:
            out.append(f"原句：{(talks.get(str(ident)) or {}).get('content') or ident}")
        about = given.get('event') or given.get('event_id')
        if about and name != 'create_events':
            events = store.editing_rows(store.project(project), 'EvtCfg')
            out.append(f"事件：{(events.get(str(about)) or {}).get('title') or title('EvtCfg', about)}")
        walk({k: v for k, v in given.items() if k not in ('event', 'event_id')}, 0)
    return '\n'.join(out[:limit]) + (f'\n……共 {len(out)} 行' if len(out) > limit else '')


def tools(assistant, session):
    out = [
        _tool('open_in_editor', '在编辑器中打开', '让编辑器窗口跳转到某条内容，便于作者查看。完成新建或修改后可打开最主要的一条。', {'table': {'type': 'string', 'description': '配置表名，例如 EvtCfg、PersonCfg、ItemCfg'}, 'id': {'type': ['string', 'integer']}}, ['table', 'id']),
        _tool('ask_user', '向作者提问', '仅在缺少关键信息、且无法从模组内容判断时使用。一次一个问题，尽量给出可选的答案。', {'question': {'type': 'string'}, 'options': {'type': 'array', 'items': {'type': 'string'}, 'description': '可选答案，二至五个'}}, ['question']),
        _tool('show_tutorial', '制作操作教程', '作者问操作方法时，制作带画面指引的教程：逐步带到对应页面，圈出要操作的位置。三至八步，先用 read_guide(topic="界面") 查页面与位置编号。', {'title': {'type': 'string'}, 'steps': {'type': 'array', 'items': {'type': 'object', 'properties': {'page': {'type': 'string', 'description': '页面编号'}, 'at': {'type': 'string', 'description': '页面中的位置编号'}, 'field': {'type': 'string', 'description': '或写字段名'}, 'button': {'type': 'string', 'description': '或写按钮文字'}, 'title': {'type': 'string', 'description': '本步标题，八字以内'}, 'text': {'type': 'string', 'description': '本步说明，一至两句'}}, 'required': ['page', 'text']}}}, ['title', 'steps']),
        _tool('read_errors', '读取报错记录', '读取编辑器与游戏最近的报错。作者贴出报错时，把其中一段原文写进 text 查找对应记录。', {'text': {'type': 'string'}, 'count': {'type': 'integer', 'description': '编辑器日志的条数，默认 5'}}),
        _tool('view_picture', '查看图片', '查看图片，最多六张。path：模组图片如 Mods/…，原版图片如 bg/…、role_full/…、cg/…，本机图片写完整路径。', {'path': {'type': ['string', 'array'], 'items': {'type': 'string'}}, 'mod': {'type': 'string'}}, ['path']),
        DIRECT,
    ]
    import assistant_art
    import assistant_media
    import assistant_memory
    import assistant_story
    import assistant_web
    import assistant_writer
    return out + assistant_story.tools() + assistant_writer.tools() + assistant_memory.tools() + assistant_art.tools() + assistant_media.tools(assistant) + assistant_web.tools(session.data['link'])


CALLS = {'open_in_editor': {'run': open_in_editor}, 'ask_user': {'run': ask_user, 'free': True}, 'view_picture': {'run': view_picture, 'free': True}, 'show_tutorial': {'run': show_tutorial, 'free': True}, 'read_errors': {'run': read_errors, 'free': True}, 'direct_event': {'run': direct_event, 'free': True}}


def find(name):
    import assistant_art
    import assistant_media
    import assistant_memory
    import assistant_reader
    import assistant_story
    import assistant_web
    import assistant_writer
    return next((c[name] for c in (CALLS, assistant_story.CALLS, assistant_memory.CALLS, assistant_art.CALLS, assistant_media.CALLS, assistant_web.CALLS, assistant_reader.CALLS, assistant_writer.CALLS) if name in c), None)
