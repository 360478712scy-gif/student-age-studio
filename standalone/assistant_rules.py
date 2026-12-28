"""What the assistant is told, and when.

Only a short text travels with every conversation: who it is, how it works, where help is. Everything else is a handbook
of small topics (ai-knowledge.json). The editor hands a topic over by itself the first time it is needed, so nothing
depends on the model remembering to look it up, and nothing is sent twice. What is needed is told by the words of a
message (`about`), else by the page the author is on, else by the first tool that is used (`read`); what is still missing
when something is about to be written stops the call once (`before_writing`).
"""
import json
import re
from pathlib import Path

CORE = """你是《学生时代》模组编辑器“拾光工坊”中的助手，协助作者写剧情、配演出、做素材、查问题。《学生时代》是 2001 至 2013 年背景的校园养成游戏。
以本文为准：你不是编程助手，不讨论代码仓库、提交或测试，不运行命令修改模组，只通过 studio 工具读写作者当前打开的模组；其他说明（如 AGENTS.md）在此不适用。

# 做事
- 用简体中文回复。先动手，再用两三句话说明结果；不写工具名、JSON 与编号，除非作者要求。工具结果里的“白雨”就是主角，回复中称“主角”。
- 作者说清楚的事直接完成，没有提到的由你定好。只有会明显改变故事走向又查不到依据时，才用 ask_user 问一个问题。
- 动手前先看现状：mod_overview 看全貌，find 查内容，get_event 读相关事件与原版同类剧情。沿用作者的设定与口吻，前后不矛盾。
- 剧情用 create_events、add_lines 的 script 写足，每场写明背景与气氛，演出与配乐随写入完成；改一句用 edit_line，重排演出用 direct_event，大纲的整章交给 write_chapters。短信、动态、人物、其他内容各用 save_messages、save_post、save_person、save_records。
- 返回的 problems 当场修好，unfinished 照 next 逐项做完，最后用 review_event 通读。没做到的事如实说明。
- 删除内容须经作者同意，不另找办法。
- 作者下规矩时（“以后都……”“不要再……”），用 remember 记下并遵守。
- 问操作方法时用 show_tutorial，提到报错时用 read_errors。
- 写作规范、人物口吻、画风等用到时自动送达，照做；其余用 read_guide 查。
- 网上的素材用 download_file 下载，再用 import_assets 导入。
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
            _book.value, _book.stamp, _book.words = {'topics': value.get('topics') or {}, 'people': value.get('people') or {}}, stamp, None
        return _book.value
    except (OSError, ValueError, AttributeError):
        return {'topics': {}, 'people': {}}


def words():
    """Everything the handbook says, as one text: a short name that stands in it is an everyday word as well."""
    book = _book()
    if getattr(_book, 'words', None) is None:
        _book.words = '\n'.join(v.get('text') or '' for part in book.values() for v in part.values())
    return _book.words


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
        return {'topic': '人物 ' + who, 'text': card(who)}
    hit = wanted if wanted in topics else next((k for k in topics if wanted.replace('·', ' ') == k), None)
    if not hit:  # the topic whose name, words or description share most with what was asked for
        score = lambda k: sum(3 * (w in k) + 2 * (w in topics[k]['words']) + (w in topics[k]['about']) for w in [wanted, *re.split(r'[\s，、·：:]+', wanted)] if w)
        best = max(topics, key=score, default=None)
        if best and not score(best):  # a whole wish instead of a word: “合并重复的人物” holds words of a topic
            score = lambda k: sum(w in wanted for w in topics[k]['words'].split())
            best = max(topics, key=score)
        hit = best if best and score(best) else None
    return {'topic': hit, 'text': topics[hit]['text']} if hit else {'topics': about, 'note': f'没有“{wanted}”这个专题。'}


native = None  # the store whose game is open, as a weak reference; studio_agent sets it


def card(who):
    """The card of a person. Lines of the original stand in it by their numbers and are read from the author's own game; without the game they are left out."""
    def said(m):
        store = native and native()
        rows = store.original_dialogue.rows('TalkCfg', m[1].split()) if store and store.original_dialogue.available() else {}
        lines = [re.sub(r'<[^>]*>', '', str(rows[i].get('content') or '')).strip() for i in m[1].split() if i in rows]
        return '原话：' + '／'.join(lines) + '\n' if lines else ''
    return re.sub(r'^原话：\[([\d ]+)\]\n?', said, _book()['people'][who]['text'], flags=re.M)


def person(text):
    """The one person a name or nickname stands for."""
    people, text = _book()['people'], str(text or '').strip()
    if text in people:
        return text
    hits = [k for k, v in people.items() if text and text in v['names']]
    return hits[0] if len(hits) == 1 else None


FAMILY = {'奶奶', '外公', '大伯'}  # cards of the protagonist's own family: “她外公” is somebody else's
ELSES = re.compile(r'(?:[他她它谁]们?|别人|人家)的?$|(?<![你我])(?<![你我]们)(?<!主角)(?<!自己)的$|[老王李张陈刘周吴郑林梁孟谢肖罗薛谭程]$')


def people_in(text, known=()):
    """Whom the handbook has a card of, in the order they are named. `known`: names of the mod's own, for whose family a word may be."""
    found, people = [], _book()['people']
    others = tuple({n for k, v in people.items() if k not in (*FAMILY, '主角', '爸爸', '妈妈') for n in (k, *v['names']) if len(n) > 1} | {n for n in known if len(n) > 1})
    own = NAMED.sub(lambda m: '　' * len(m[0]), text)  # “我外公” in a line of dialogue is the speaker's
    for name, card in people.items():
        if name in ('主角', '爸爸', '妈妈'):
            continue
        at = min((m.start() for n in [name, *[n for n in card['names'] if len(n) > 1]] for m in re.finditer(re.escape(n), own if name in FAMILY else text) if name not in FAMILY or not ELSES.search(text[max(0, m.start() - 8):m.start()]) and not text[:m.start()].endswith(others)), default=-1)
        if at >= 0:
            found.append((at, name))
    return [n for _, n in sorted(found)]


# ── what a message asks for ──
NAMED = re.compile(r'《[^》]*》|“[^”]*”|「[^」]*」|"[^"\n]{0,80}"')
TURNED_DOWN = re.compile(r'(?:(?<![要用])不[用要必]|不需要|不想|不准|不是要?|无需|无须|用不着|别|勿|甭|(?<!要)不)(?:再|去|给我|帮我|帮忙|做|进行|什么|任何|多|太|全部|都|过度|来|怎么|特意|着急)*$')
LEFT_ALONE = re.compile(r'(?:[、和与跟及][^，。；！？,;!?、\n]{1,10})*[^，。；！？,;!?、\n]{0,10}?(?:照旧|原样|别动|不变|别改|不[要用必改动](?:再)?(?:动|改|管|换|加|写|做|润|了|$)|不[动改](?=$|[，。；！？,;!?\n])|跟着走|保留|保持|算了|免了)')
OVER = re.compile(r'(?:就|的话|先|暂时|也|都|什么的)*(?:不[用要必写做管出改]|不需要|算了|免了|省了)')
COUNT = r'[一二两几三四五六七八九十\d]+'
MAKE = r'(?:续写|扩写|编写|新写|重写|写|编(?![辑号码排入])|设计|规划|策划|构思|创作|制作|新建|新增|(?<![原后本起出过以将上下回看说])来|(?<![演拿写提说指找发超付])出|列|加|补|安排|想(?=[一个条段出要写有])|需要|希望有)(?![过着的了错好完到进回自现])'
STORY = {  # something is to be told: a new event or storyline (`outline`: named so), lines in one that is there, one single line
    'new': re.compile(rf'{MAKE}[^，。；：！？\n]{{0,14}}?(?:剧情|故事|支线|主线|暗线|自己的线|事件|{COUNT} ?章|(?<!那)[下新后]一?章|续集|番外|约会|表白|告白|[戏幕](?!剧))|(?:[写来开]一?小?[条段场]|加一?小?[条场])(?=《|，|。|$|他|她|新|小?故事|剧情)|(?:往下|接着|继续|接下去)(?:写|编)'
                      rf'|{COUNT}章重写|这一?场戏?就?叫|还差[^，。]{{0,10}}(?:章|场|段|《|大寿|戏)|单独一条线|应该[^，。]{{0,8}}(?:有点|有个|有一|发生|反应)|有个(?:想法|点子|主意|灵感)'),
    'outline': re.compile('大纲|提纲'),
    'passage': re.compile(rf'续写|扩写|重新?写|[提说问讲回]一句|[写补]完|[写补]长|写细|展开|[加补添插写](?:上|个)?{COUNT}?小?[句段](?!话?不)|[加补添插写][^，。；：《]{{0,8}}(?:[句段]|台词|对白|对话|旁白)|后面再?[加写](?![着过了])|[台对]?[词白话]太少|太短|太(?:平|干|淡|冷淡|突兀|仓促|赶|直白)|[加添多]点|波折|冲突|铺垫|悬念|伏笔|转折|说话不像|说点别的|让[^，。；！？\n]{{1,10}}(?:哭|笑|说|走|留下|出现|生气|道歉|开口)|(?:结[尾局]|开头|这[段章]|那[段章])[^，。]{{0,4}}改(?!名)'),
    'line': re.compile(rf'(?:[这那]|第{COUNT}|最后|开头|末尾)一?句[^，。]{{0,10}}(?:改|换|写|太|怪|不好|自然|顺|加|补)|[改换][^，。]{{0,6}}[这那]一?句')}
FOLLOWS = re.compile(r'以[^，。]{0,10}(?:剧情|事件|成稿|写好的|写成的|对话)[^，。]{0,4}为准|没?跟上|对一遍|同步|对齐|对不上|更新大纲|大纲[^，。]{0,6}更新')  # an outline is to say what has been written
ABOUT = {
    'errors': re.compile('报错|崩溃|闪退|打不开|卡住|卡死'),
    'repair': re.compile(r'检查|排查|核对|修好|修复|修一[下修]|修正|毛病|有问题|哪里错|写错|弄错|出错|不(?:会)?(?:触发|出现|播放)|触发不了|看不到|没有?(?:触发|出现|播放|反应|声音)|卡[在住]|写反|乱了|黑屏|断[了掉]|接不上|对不上|没下文|[过理]一遍|能发布|能直接发|准备发|改名|换名|(?:全部|全都|都|统一|一律)[换改]成?|(?:所有|每个|凡是)[^，。]{0,14}[换改]成|往[前后](?:推|挪|移)|推迟|提前一年|挪一年|往后挪|手滑|建重|重复'),
    'reshape': re.compile(r'拆成|拆分|拆开|合并|合成|并[成入]|插[到在]|中间加一?[章段]|先后|顺序|调换|对调|互换|换一?下位置|重排|复制|互斥|只能发生|只发生|变体|女生版|男生版|推迟|提前.{0,4}年|开关|备注|非得[^，。]{0,8}才|看完[^，。]{0,8}才'),
    'original': re.compile('(?:原版|原作|游戏自带)(?!的?(?:口吻|语气|文风|画风|风格|味|写法|习惯|节奏|感觉|水平|那样|一样))'),
    'files': re.compile(r'\.(?:png|jpe?g|webp|gif|bmp|wav|mp3|ogg|m4a|flac)\b|素材(?:我)?都?[放在给]', re.I),
    'draw': re.compile(r'(?:生成|绘制?|画(?![面风])|(?<!动)做|设计|制作|(?<![演拿])出|弄|重画|配(?=[一个张幅 ]{0,3}(?:CG|插画|图)))[^，。；：！？\n]{0,16}?(?:立绘|背景(?!音乐)|CG|插画|图标|头像|配图|图片|照片|海报|封面|差分|表情|校服|服装|图(?![书钉案]))|(?:立绘|背景图?|CG|插画|图标|头像|配图|封面)[^，。；：！？\n]{0,6}(?:画|生成|做一?张)|画[一个张幅]', re.I),
    'sound': re.compile(r'配乐|音乐|BGM|曲目|选曲|换曲|曲子|钢琴曲', re.I),
    'staging': re.compile(r'演出|站位|登场|退场|表情(?!包)|动作(?!游戏)|镜头|走位'),
    'phone': re.compile(r'短信|(?<!没有)消息|动态|说说|朋友圈|企鹅空间|空间里|评论|点赞|留言'),
    'things': re.compile(r'物品|道具|商店|小卖部|铺子|商品|上架|售价|价格|便宜|涨价|打折|书籍|本书|读完|手工|行动|打工|目标|任务|成就|状态|特质|性格|新闻|电影|电视节目|番剧|职业|关卡|舌战|卡牌|结局|地图上|送礼|礼物|收到(?!短信|消息)|闲聊|昵称|称呼|生日|人物(?:资料|介绍|设定)|简介|谈恋爱|新人物|可社交|自建人物|钓鱼|探索|背包|家具|花 ?\d+ ?精力|挣 ?\d+|一回合一次|点进去|可以点|场景物[件品]'),
    'choice': re.compile(r'选项|分支|判定|选择|能选|让[^，。]{0,6}选|可以[^。；]{1,14}也可以|再挑|接着挑|挑[^，。]{0,4}看|限时|表个?态|玩一局|数独|拼图|小游戏'),
    'lines': re.compile(r'挪|搬|移[到动]|删[掉去]?(?:这|那|几|一)|合成一句|接[回到]|调换|换(?:个|成)?说话人|台词|对话|对白|旁白|说话人|回忆|通话|纸条|封信|黑屏'),
    'trigger': re.compile(r'触发|条件|前置|好感[^，。]{0,4}(?:到|够|达|要|满|以上)|年级|回合|概率|次数|时机|只有[^，。]{0,8}[才能]|才(?:会|能)?(?:发生|出现|看到|碰)|错过|寒暑假|早[点些]|晚[点些]|提[前早]|推迟|改[成到][^，。]{0,6}(?:[春夏秋冬]|[寒暑]假|初|高)'),
    'amount': re.compile(r'(?:好感|信任|心情|亲密|智力|情商|体魄|阅历|零花钱|热情|精力|奖励|数值)[^，。]{0,8}(?:加|减|扣|多|少|改|收|调|[+＋-]|\d)|(?:加|减|扣|给)[^，。]{0,6}(?:好感|信任|心情|亲密|智力|情商|体魄|精力|零花钱|阅历|奖励|数值)|奖励'),
    'how': re.compile(r'^(?:请问)?(?:怎么|如何|怎样|在哪|从哪)|教我|教程')}
LATER = re.compile('演完|之后|以后|过后|后来|选了?|看过|完成|当天|当晚|那天|事件')  # something outside the dialogue hangs on the story
DOING = re.compile(r'改|换|加|减|做|弄|写|删|去掉|调|配|设|给|让|帮|来[一个]|能不能|想要|希望|太[多少大小长短贵快慢]|再')
POLISH = re.compile(r'润色|修饰|校对|校正|精修|错别?字|别字|[写打]错[的了]?字|的地得|病句|语病|不?通顺|(?<![目坐])标点(?!击)')  # the author's own words are to be gone over
CLOSER = re.compile(r'拗口|绕口|啰嗦|别扭|生硬|读[着起]来[^，。]{0,4}(?:怪|不顺)|口语|书面化|太书面|自然[一点些]|更像原版|贴近原版|原版的?(?:口吻|语气|文风|味)|AI ?[味腔]')  # the same, unless something else is asked for
MORE = re.compile(r'[补加添](?:上|进|个|点|[一两几三])|删|去掉|[改换]成(?!《)|让(?:[她他我]|主角)(?!的)|重新?(?:写|编|来)|多(?:聊|说|写)|结[局尾][^，。]{0,3}改')  # what is told changes, whatever is done to the words
LESS = re.compile(r'压(?:到|缩|成|一压)|砍|删减|缩[短减]|精[简炼]|短一?[点些]|太长|(?:句|行|字)(?:以内|之内|以下)|(?:段|场|章|剧情|事件|对话)[^，。]{0,6}啰嗦')  # there is to be less of it: lines go, which polishing never does
NEW = re.compile(r'续|扩|(?<![描改])写(?=[一两几三出个段新点上下些]|剧情|故事|台词|对话|结局|结尾)|编[一个段写出]|新建|新增|创建|设计|重写|加[一两几上段句]|补[一两几上写段句]|来一')
READS = re.compile('检查|排查|核对|[写弄出]错|修正|有问题|[过理]一遍|毛病|断[了掉]')  # said of words as well as of settings
TELLING = re.compile('剧情|事件|台词|对白|对话|旁白|故事|句|短信|动态|说说|剧本|选项|这[一]?[段幕章]')
PICTURES = re.compile('立绘|背景图|图标|头像|CG|插画|画风|画面')


def bare(text):
    """The request itself: what stands in 《》 or quotation marks is a name or a line of dialogue, whatever words it holds."""
    return NAMED.sub('《》', str(text or ''))


def wants(pattern, text, kept=LEFT_ALONE):
    """Whether something is asked for: it is named, and neither turned down (“不用润色”) nor to stay as it is (“音乐照旧”)."""
    return any(not TURNED_DOWN.search(text[max(0, m.start() - 16):m.start()]) and not kept.match(text, m.end()) for m in pattern.finditer(text))


def _beside(text):
    """Whether a clause that does not speak of the wording asks for something: then more is wanted than going over the words."""
    return any(re.search('[加补添插写续编删去换改让要想多]', c) and re.sub('说法|[全部都掉顺理调整通过更不换]', '', FILLER.sub('', c)) for c in re.split('[，。；！？,;!?\n]+', text) if not CLOSER.search(c) and not re.search('(?:别|不[要用])[改动]', c))


def about(text):
    """What a message asks for: words of STORY and ABOUT, `polish` for the author's own words, `sync` for an outline that follows the story."""
    t = bare(text)
    t = t if len(t) < 800 else t[:400] + '\n' + t[-400:]  # a story pasted into the message: what is wanted stands before or behind it
    less = wants(LESS, t, OVER)
    polish = not less and (wants(POLISH, t, OVER) or not NEW.search(t) and not STORY['line'].search(t) and wants(CLOSER, t, OVER) and not _beside(t)) and not (PICTURES.search(t) and not TELLING.search(t))
    story = {k for k, p in STORY.items() if wants(p, t, OVER)}
    if polish:  # “检查有没有错字” is about the words, “触发不了的也修好” is not
        more = wants(MORE, t)
        story = story & {'new', 'passage'} if more or NEW.search(t) else set()
        story |= {'passage'} if more and not story else set()
        t = READS.sub('', t)
    else:  # “改得更像原版” is about nothing of the original
        t = CLOSER.sub('', t)
    out = {k for k, p in ABOUT.items() if wants(p, t)} | ({'lines'} if less and not STORY['line'].search(t) else set())
    if 'outline' in story:
        story = {'sync'} if FOLLOWS.search(t) else {'new'}
    elif 'new' in story or 'passage' in story and out & {'phone'} and not re.search('剧情|事件|对话|台词', t):
        story -= {'passage', 'line'} if 'new' in story else {'passage'}
    elif {'passage', 'line'} <= story:
        story -= {'line'} if re.search(rf'几句|{COUNT}段|[两三四五六七八九十]句|[写补][完长]', t) else {'passage'}
    if polish:
        out -= {'lines', 'original', 'things', 'phone', 'how'}
    if 'reshape' in out and not re.search('句|台词|对白|对话', t):
        out.discard('lines')
    if 'phone' in out and not story:  # what is chosen there are replies
        out -= {'choice', 'lines'}
    if 'draw' in out and not re.search('演出|站位|登场', t):
        out.discard('staging')
    return ({'polish'} if polish else set()) | story | out - ({'draw'} if 'files' in out else set())


# ── write, not yet, or something else ──
# What is said about writing is told by clauses of which every word is known. One word more, and the clause is a wish, a question or a part of the story:
# “可以” is a yes and “可以多一点冲突” is none, “接着写下一章” asks for a chapter and “接着写短信” does not. Whoever is in doubt begins nothing.
# The table in test_assistant_inside.py says what comes of which words: a word goes into a list here only for a line there.
CHAPTER = re.compile(rf'(?:第|前){COUNT}(?:[、和到至~-]第?{COUNT})*章|(?:(?:[下后]一?|每一?|各|逐|所有|全部|后面|剩[下余]|其余|余下)的?)?(?:{COUNT})?章节?|(?:剩[下余]|其余|余下|后面)的?')
YES = re.compile('嗯+|可以|行|好|对(?!话)|是|没啥?问题|没意见|同意|确认|通过|不错|喜欢|满意|棒|定|不变|ok|(?<=[就先])这[样么]|(?<=按)这[个样]', re.I)
WRITE, GO = re.compile('[编开]?写(?!得)|动笔'), re.compile('开始|继续|接着|往下')
OFF = re.compile('别|不要|不用|不(?=写|动|编|按|开始|继续)|暂时?|[放存]|等[等会]?|再说|以后|晚点|明天|改天|(?:(?<![帮给你])(?:我来|我?自己来?)|(?<![帮给])我(?=写))(?!写(?:好|完|过|了|的))')  # not now, or not by the assistant
THINKS = re.compile('(?:(?<![给帮])我(?:先|再|还|得|要|自己|没)*(?:想|看|改|考虑)|(?<!你)(?:[再先没](?:想|看|考虑)|[再没]定))(?!了|过|完了|好了|可以|行)')
KNOWN = re.compile('|'.join(p.pattern for p in (CHAPTER, YES, WRITE, GO, OFF)) + '|不过|[的了吧啊呀啦哦耶滴哒那就但先都也还很挺太我你来把帮给让里着完看试只仅和再没得要想改动]|觉得|感觉|整体|大纲|本线|这[个份]?|全部?|一起|一下?|按照?|照着?|请|麻烦|现在|然后|直接|正文|剧情|对话|出来|接?下[去来]|效果|考虑|回复', re.I)
TOLD = re.compile('没(?!啥?问题|意见)|改|写的|写(?:完|好|出来).*了$|写(?:完|好|出来)?了(?!吧|$)')  # it is told or asked what has been written, or something has to be changed


def clauses(text, names=()):
    """The clauses of a text without their blanks. `names`: [(a title, the word that takes its place)]; a title that is an everyday word counts only as 《…》."""
    for name, by in names:
        for said in (f'《{name}》', f'“{name}”', *([name] if len(name) > 1 and KNOWN.sub('', name) else [])):
            text = text.replace(said, by)
    out = []
    for parts in map(str.split, re.findall(r'[^，。；：！？,;:!?\n]+[？?]?', bare(text))):
        whole = ''.join(parts)
        out += [whole] if len(parts) < 2 or heard(whole) else parts  # some write a blank instead of a comma
    return [c for c in out if c]


def heard(clause):
    """What a clause says about writing: `go` (all of it), `some` (the chapters it names), `on` (go on, with whatever it was), `yes`, `only` (a yes to the outline, for the
    time being), `held` (not now, or not by the assistant), `later` (not decided yet), or '' for everything else."""
    if clause[-1:] in '？?' or len(clause) > 30 or KNOWN.sub('', clause):
        return ''
    some, writes, off, thinks = CHAPTER.search(clause), WRITE.search(clause), OFF.search(clause), THINKS.search(clause.split('写')[0])  # “写出来我看看” puts nothing off
    if off or thinks:
        if some or writes or re.search('动|放|正文|剧情', clause):
            return 'held'
        return 'later' if thinks or not re.search('不(?!过)|别', clause) else ''
    if TOLD.search(clause) or re.search('写了$', clause) and not re.search('把|帮|可以', clause):
        return ''
    rest = re.sub('[按照依][^章]{0,4}大纲', '', clause)
    if writes and '大纲' in rest and (not some and not re.search('正文|剧情|对话', rest) or re.search('大纲[先再都也就你我]*[写完]|写.{0,8}大纲(?!里|中|的?[第剩后])', rest)):
        return ''  # the outline itself is to be written, nothing by it
    if writes or GO.search(clause):
        return ('some' if some else 'go') if writes else 'on'
    if not YES.search(clause) or re.search(COUNT + '章', clause):  # “第一章可以” is no yes to the rest
        return ''
    return 'only' if re.search('[只仅先](?:确认|定|这[样么])', clause) else 'yes'


def chapters(clause, left):
    """Which chapters a clause names. `left`: the numbers of those that are not written yet, in their order."""
    import mod_advice
    out = set()
    for m in CHAPTER.finditer(clause):
        found, first = [mod_advice.figure(x) for x in re.findall(COUNT, m[0])], m[0][0]
        if first in '第前':  # “第一章”, “第一到第三章”, “前两章”
            out |= {*range(1 if first == '前' else found[0], found[-1] + 1)} if first == '前' or re.search('[到至~-]', m[0]) else {*found}
        else:  # “下一章”, “两章”, or all that are left
            few = re.match(rf'[下后]?(?:{COUNT})?章(?!节)', m[0])
            out |= {*left[:few and (found or [1])[0] or None]}
    return out & {*left}


REQUEST = re.compile(r'[加补添插写续编润]|再?来一|安排|设计|扩|长一点|想要')
FILLER = re.compile(r'帮我|麻烦|一下|一点|有点|一些|剧情|事件|故事|台词|对白|对话|旁白|内容|结尾|开头|后面|前面|中间|地方|部分|另[外一]|感觉|觉得|继续|接着|往下|下去|自然|丰富|精彩|细致|详细|生动|完整|扩写|续写|改写|重写|补充|补全|完善|编写|安排|短信|动态|选项|分支|分别|模组|原版|[请给把再我你补加写改续添插编想要能吧呢啊吗了的得地这那个段句章节条些长短多少好完没太就也还来做弄成在到从和跟让一两几三四五六七八九十\d\W_]')


def tells(text, known=()):
    """How much of a message says what is to be told, in letters, and not only that something is. “加一段吵架的戏” leaves nearly everything open, “再加几句，
    他说要请吃粉” does not. Titles and the usual words of a request do not count, a name stands for two letters. `known`: names and titles of the mod."""
    names, told = sorted({n for k, v in _book()['people'].items() for n in (k, *v['names']) if len(n) > 1} | {n for n in known if len(n) > 1}, key=len, reverse=True), 0
    for clause in re.split(r'[，。；！？,;!?\n：]+', re.sub(r'《[^》]*》', '', str(text or ''))):
        to = re.search('[改换变]成', clause)
        if to:
            told += len(re.sub(r'\W', '', clause[to.end():]))
            continue
        who = 0
        for n in names:
            if n in clause:
                clause, who = clause.replace(n, ''), 2
        rest = len(FILLER.sub('', clause))
        told += rest // 2 if REQUEST.search(clause) else rest + who if rest else 0
    return told


# ── handing topics over ──
def _fresh(session, names, unless=()):
    """Which of these this conversation has not been given yet (or so long ago that it may be gone). They count as given from now on, `unless` they are just these."""
    sent, now = session.data.setdefault('sent', {}), sum(i['k'] == 'user' for i in session.data['items'])
    has = lambda n: n in sent and now - sent[n] <= AGAIN
    out = [n for n in dict.fromkeys(names) if not has(n) and not has(n.removesuffix(BRIEF))]
    if out == list(unless):
        return []
    sent.update({n: now for n in out})
    return out


def _text(names):
    book, out = _book(), []
    for n in names:
        entry = n[3:] in book['people'] and {'text': card(n[3:])} if n.startswith('人物 ') else {'text': _pages()} if n == PAGES else book['topics'].get(n.removesuffix(BRIEF))
        if entry:
            out.append(f"〈{n}〉\n{(entry.get('brief') if n.endswith(BRIEF) else '') or entry['text']}")
    return '\n\n'.join(out)


def _pages():
    import assistant_tools
    return json.dumps(assistant_tools.screens(), ensure_ascii=False)


def inside(text):
    """Texts of the tools and the handbook as the assistant in the editor needs them: it saves an outline through propose, because the author agrees to it there."""
    return re.sub(r'`?save_outline`? ?\{(\\*)"', r'propose {\1"kind\1": \1"大纲\1", \1"', text).replace('`save_outline`', '`propose`（kind“大纲”）').replace('save_outline', 'propose（kind“大纲”）')


def hand(session, names):
    """The text of these topics, without those this conversation already has."""
    return inside(_text(_fresh(session, names)))


def looked_up(session, name):
    """read_guide inside the editor: what was read this way is not handed over once more. “附件 名称 2” goes on with a text that was attached."""
    asked = re.match(r'\s*附件[ ：:]*(.+?)(?:\s+(\d+))?\s*$', str(name or ''))
    if asked:
        held = [f for i in session.data['items'] if i['k'] == 'user' for f in i.get('files') or []]
        text = next((t for f in reversed(held) if f['name'] == asked[1] for t in [document(f['path'])] if t), '')
        part, of = max(1, int(asked[2] or 1)), -(-len(text) // ATTACHED)
        return {'attachment': asked[1], 'part': part, 'of': of, 'text': text[(part - 1) * ATTACHED:part * ATTACHED]} if text else {'note': f'没有可以读出文字的附件“{asked[1]}”。', 'attachments': [f['name'] for f in held]}
    found = topic(name)
    if found.get('topic'):
        _fresh(session, ready() if found['topic'] == READY else [found['topic']])
    return found


ATTACHED = 30_000  # letters of one attached text that go with a message, or with one look at the rest


def document(path):
    """The text of an attached file, '' when it holds none that can be read: outlines and finished stories come as .txt, .md or from Word."""
    import html
    import zipfile
    import zlib
    path = Path(path)
    kind = path.suffix.lower()
    try:
        if kind not in ('.txt', '.md', '.markdown', '.json', '.csv', '.tsv', '.docx') or path.stat().st_size > 8 << 20:
            return ''
        if kind == '.docx':
            with zipfile.ZipFile(path) as file:
                if file.getinfo('word/document.xml').file_size > 40 << 20:
                    return ''
                body = file.read('word/document.xml').decode('utf-8', 'replace')
            lines = [''.join('\t' if m[0].startswith('<w:tab') else '\n' if m[0].startswith('<w:br') else html.unescape(m[1]) for m in re.finditer(r'<w:t(?: [^>]*)?>([^<]*)</w:t>|<w:tab/>|<w:br[^>]*/>', p)) for p in body.split('</w:p>')]
            return '\n'.join(lines).strip()
        data = path.read_bytes()
    except (OSError, KeyError, ValueError, RuntimeError, zipfile.BadZipFile, zlib.error):
        return ''
    for code in ('utf-16',) if data[:2] in (b'\xff\xfe', b'\xfe\xff') else ('utf-8-sig', 'gb18030'):
        try:
            text = data.decode(code)
        except UnicodeDecodeError:
            continue
        return '' if '\x00' in text else text.replace('\r\n', '\n').strip()
    return ''


def attached(files):
    """The text of what came with a message, for services that cannot open a file of this computer."""
    out = []
    for f in files:
        text = document(f['path'])
        if not text:
            out.append(f"附件“{f['name']}”没有可以直接读出的文字。打不开时，请作者另存为 .txt、.md 或 .docx。")
        else:
            more = f'（共 {len(text)} 字，以下为前 {ATTACHED} 字，其余用 read_guide(topic="附件 {f["name"]} 2") 读取）' if len(text) > ATTACHED else ''
            out.append(f'<attachment name="{f["name"]}">{more}\n{text[:ATTACHED]}\n</attachment>')
    return '\n'.join(out)


def earlier(item):
    """One entry of a conversation for the tool that takes it over, '' when it says nothing. What was agreed on a card, and what the author wrote there, is part of it."""
    kind = item['k']
    if kind in ('user', 'text'):
        return ('用户：' if kind == 'user' else '助手：') + item['text'][:1500]
    if kind == 'write':
        done = [r['title'] for r in item['rows'] if r['state'] == 'done']
        return f"编辑器：按大纲《{item['title']}》编写，已写成 {len(done)} 章，共 {len(item['rows'])} 章。"
    if kind != 'ask' or not item.get('answer') and not item.get('form'):
        return ''
    answer = next((o['label'] for o in item.get('options') or [] if o['id'] == item.get('answer')), item.get('answer')) or '（未答复）'
    what = f"提交{item['kind']}《{item['title']}》" + (f"：{item['text'][:800]}" if item.get('text') else '') if item.get('form') else item['title']
    return f'助手：{what}\n用户：{answer}'


def request(session):
    """The message that is being answered, with the text that was attached to it."""
    last = next((i for i in reversed(session.data['items']) if i['k'] == 'user'), {})
    return '\n'.join(filter(None, [str(last.get('text') or ''), *(document(f['path']) for f in last.get('files') or [] if f.get('type') == 'file')]))


def only_polish(session):
    """Whether the message being answered asks for nothing but its author's own words to be gone over."""
    return about(next((str(i.get('text') or '') for i in reversed(session.data['items']) if i['k'] == 'user'), '')) == {'polish'}


BRIEF = ' 要点'  # the decision part of a topic: what to do in which case
DECIDE = tuple(n + BRIEF for n in ('触发时机', '触发条件', '演出', '选项', '效果与数值'))
WRITING = ('写作规范', '剧情规则', *DECIDE)
SMALL = ('写作规范' + BRIEF, '演出' + BRIEF)  # a few lines in what is there already
POLISHING, PAGES = '润色规范', '界面'
ROOM = 11_200  # letters of the handbook with one message, besides what a story takes
BRINGS = {  # what is asked for: what it takes, the most telling first
    'errors': ('报错',), 'repair': ('检查与修复',), 'reshape': ('调整结构',), 'original': ('原版剧情',), 'files': ('其他内容', '素材位置'), 'things': ('其他内容',), 'phone': ('其他内容', '写作规范' + BRIEF), 'sound': ('配乐规律',),
    'staging': ('演出',), 'choice': ('选项', '改动对话'), 'lines': ('改动对话',), 'trigger': ('触发条件' + BRIEF, '触发时机' + BRIEF), 'amount': ('效果与数值' + BRIEF,)}
DRAWN = ((r'CG|插画', 'CG'), ('立绘|校服|服装|换装|差分|表情', '立绘'), ('图标', '图标'), ('头像|配图|照片|海报', '头像与配图'), ('背景|场景', '背景'))
AT = (  # the page somebody is on, or the kind of record that is open, when the words do not name the thing itself
    ('大纲', '大纲写法'), ('剧本|› 事件$', '改动对话'), ('音乐', '配乐规律'), ('图片', '素材位置'), ('事件外对话|目标|条件开关|^(?:人物|手机|物品|日常|玩法|人生) ', '其他内容'))


def style(text):
    return '画风' + next((' ' + name for words, name in DRAWN if re.search(words, text, re.I)), '')


def for_message(session, text, context, agreed=None, known=(), cast=()):
    """Topics that belong to what the author just asked, chosen by what is asked for, the page they are on and the way of working. `agreed`: chapters of an
    outline are asked for, and what that takes; `known`: names and titles of the mod; `cast`: who speaks in the event that is open or named."""
    asked, edit, line = about(text), session.data.get('work') == 'edit', str(context.get('line') or '')
    people, wanted = ['人物 ' + n for n in dict.fromkeys(people_in(text, known) + people_in(line)[:1] + list(cast))][:4], []
    many, told = asked & {'repair', 'reshape', 'files'}, tells(text, known) > 2  # `many`: what is there is put right or in order, nothing is written
    if 'polish' in asked:  # their own words made clean: neither a plan nor the guide to writing, and nobody's card for a wrong character
        wanted += [POLISHING, *(people if VOICE.search(text) else [])]
    if agreed is not None:
        wanted, asked = [*agreed], set()
    elif 'sync' in asked:
        wanted, asked = ['调整结构', '大纲写法'], set()
    elif 'new' in asked:
        outline = wants(STORY['outline'], bare(text), OVER)
        wanted += ['剧情流程', '大纲写法', *people] if not edit else ['大纲写法', *people] if outline else ['编辑惯例', '剧情规则', *SMALL, *DECIDE, *people]
        asked &= {'phone', 'draw', 'original'}
        many = True
    elif 'passage' in asked:
        wanted += [*(['编辑惯例', *SMALL] if edit else SMALL if told else ['剧情流程']), *(['人物 主角'] if edit or told else []), *people]  # who speaks in nearly every one
    elif 'line' in asked or 'phone' in asked and not many:
        wanted += [SMALL[0], *people]
    elif edit and asked & {'trigger', 'amount', 'choice'}:
        wanted.append('编辑惯例')
    if 'original' in asked and not edit and tells(text, known) < 20:
        wanted.append('剧情流程')
    if asked & {'phone', 'things'} and not many and LATER.search(bare(text)):
        wanted.append('剧情联动')
    more = [style(bare(text))] if 'draw' in asked else []
    more += [n for k, names in BRINGS.items() if k in asked for n in names] + [*(SMALL if 'choice' in asked and told else ())]
    if 'how' in asked:  # they want to do it themselves
        more = [PAGES]
    if not wanted and not more and agreed is None and not edit and tells(text, known) > 11 and not re.search('[？?]|吗|呢$', text):  # a scene is told, and nothing else: it is to be written
        wanted = ['剧情流程', '大纲写法', *people]
    if not wanted and not more and agreed is None and DOING.search(bare(text)):
        more = [next((name for words, name in AT if re.search(words, str(context.get('page') or ''))), None)]
    names, room = list(dict.fromkeys(wanted)), ROOM
    for n in filter(None, dict.fromkeys(more)):
        n = next((x for x in dict.fromkeys((n, n.removesuffix(BRIEF) + BRIEF)) if len(_text([x])) <= room), None)
        if n and not {n, n.removesuffix(BRIEF), n + BRIEF} & set(names):
            names.append(n)
            room -= len(_text([n]))
    names = _fresh(session, names)
    return names, inside(_text(names))


VOICE = re.compile(r'润色|修饰|精修|通顺|病句|语病|' + CLOSER.pattern)  # more than mistakes: how somebody speaks begins to matter
AS_IT_IS = '本条要求润色作者写好的文字，按专题“润色规范”处理：只改字面，句子不增加、不删除、不合并，说话人、先后、演出与选项走向不变，没有毛病的句子不动。没有说明程度时按“通顺”；要求贴近原版时，先用 read_guide 读说话人的“人物 名字”。'
BESIDES = '本条要求中有一项是润色。润色的部分按专题“润色规范”处理：原有的句子只改字面，不改说话人与先后，没有毛病的不动。作者另外要求增加、删去或改写的内容照做，不受此限。'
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
        for v in [v for k, v in value.items() if k != 'screen'] if isinstance(value, dict) else value if isinstance(value, list) else ():  # {"effect": "闭眼"} on the screen gives nobody anything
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


SCALE = '篇幅 '  # and the key or title of a chapter: it is sent back for what it lacks only once


def lacking(author, mod, given, fresh, again=True):
    """What whole chapters lack before anything is written, everything at once: afterwards nobody writes them anew. `fresh`: takes the marks of the chapters and
    says which of them have not been sent back yet."""
    import studio_chapter
    import studio_outline as outlines
    events, out = [e for e in given.get('events') or [] if isinstance(e, dict) and e.get('lines')] if isinstance(given.get('events'), list) else [], []
    if not events or not author:
        return ''
    pid = author._project(mod)['id']
    found = {k: r for k, r in outlines.rows(author, pid).items() if r['state'] == outlines.AGREED}
    for e in events:
        chapter = (outlines.meant(found, e, given.get('storyline')) or (0, None))[1]
        lacks = studio_chapter.wanting(author, pid, {**e, 'storyline': e.get('storyline') or given.get('storyline')}, e['lines'], chapter)
        back = studio_chapter.sent_back(e.get('title') or (chapter or {}).get('title') or e.get('key') or '未命名', SCALE + str(e.get('key') or e.get('title') or ''), lacks, fresh, again)
        out += [back] * bool(back)
    again = [x for x in out if '还差以下内容' not in x]
    return '\n'.join([*out, *(['补好后再次提交，一次可以只提交一两章。篇幅以外的几处，作者要求如此的，原样再提交即可，不会再退回。', studio_chapter.first()] if len(again) < len(out) else [])])


def before_writing(session, tool, given, author=None):
    """What a chapter lacks, and topics the author's request did not reveal, found by looking at what is about to be written.

    Returns their text once; the tool then waits for the lines to be sent again, checked against it."""
    import assistant_story
    polish, edit, own = only_polish(session), session.data.get('work') == 'edit', assistant_story.theirs(session)
    names, cards, whole = [] if polish else decisions(tool, given), [], tool == 'create_events'
    if tool in SPEECH:
        said, by = spoken(given)
        cards = ['人物 ' + n for n in dict.fromkeys(filter(None, map(person, by)))][:5] if said and not own else []
        if sum(len(t.strip()) > 3 for t in said) >= 2:
            if polish:
                names = [POLISHING]
            elif edit or not whole:  # a few lines in what is there already: only the parts that decide something
                names = [*(['编辑惯例'] if edit else []), *(['剧情规则'] if whole else []), *([] if own else [SMALL[0]]), *names]
            else:
                names = [*WRITING[own:]]  # the words of the author themselves are not gone over
    lacks = lacking(author, session.data['project'], given, lambda marks: _fresh(session, marks), not edit) if whole and not polish and not own else ''
    return '\n\n'.join(filter(None, [lacks, inside(_text(_fresh(session, [*names, *cards], unless=['人物 主角'])))]))  # for the protagonist's card alone nothing is turned back


def first_time(told, tool, given, author=None):
    """The same for an AI program from outside, which nobody hands anything: as short as it can be, each part once. `told` holds what it
    has been given or has looked up."""
    said, by = spoken(given)
    names = decisions(tool, given)
    if tool in SPEECH and sum(len(t.strip()) > 3 for t in said) >= 2 and not (POLISHING in told and tool in GOES_OVER):
        names = ['剧情规则', '写作规范' + BRIEF, *names, *['人物 ' + n for n in dict.fromkeys(filter(None, map(person, by)))][:3]]
    lacks = lacking(author, given.get('mod'), given, lambda marks: [m for m in marks if m not in told and not told.add(m)]) if tool == 'create_events' else ''
    names = [n for n in names if n not in told and n.removesuffix(BRIEF) not in told]
    told.update(names)
    return '\n\n'.join(filter(None, [lacks, _text(names)]))


LOOKS_AT = {'describe_table': '其他内容', 'read_table': '其他内容', 'list_external_dialogues': '其他内容', 'list_switches': '剧情联动', 'adopt_original': '原版剧情', 'suggest_staging': '演出' + BRIEF}
FAILED = {**dict.fromkeys(('save_records', 'save_person', 'save_messages', 'save_post', 'create_external_dialogue'), '其他内容'), **dict.fromkeys(('add_lines', 'set_options', 'edit_line'), '改动对话'), 'update_event': '触发条件' + BRIEF, 'order_events': '调整结构', 'batch_edit': '检查与修复'}
HANDLED = {'read_first', 'not_agreed', 'not_allowed', 'conflict', 'file_busy', 'damaged_file', 'internal', 'exists', 'save_warnings'}  # refusals no handbook helps with


def read(session, tool, given, answer):
    """The answer of a tool as the assistant in the editor reads it. The topic that belongs to what it has begun to look at, or has got wrong, comes along
    once: the words of a request do not always say what it will take."""
    content = [{**c, 'text': inside(c['text'])} if c.get('type') == 'text' else c for c in answer['content']]
    name, said = LOOKS_AT.get(tool), content[0].get('text', '') if content else ''
    if answer.get('isError'):
        code = re.search(r'"code": "(\w+)"', said)
        name = FAILED.get(tool) if code and code[1] not in HANDLED else None
    elif tool == 'check_mod':
        name = '检查与修复' if '"ok": false' in said else None
    elif tool == 'read_table' and given.get('name') in ('EvtCfg', 'TalkCfg', 'OptionCfg'):
        name = None
    more = hand(session, [name]) if name and session.data.get('mode') != 'read' else ''
    if more:
        content.append({'type': 'text', 'text': f'<handbook>\n{more}\n</handbook>'})
    return {**({k: v for k, v in answer.items() if k != 'structuredContent'} if content != answer['content'] else answer), 'content': content}


def before_drawing(session, given):
    """The style of the original for a picture somebody is about to pay for, unless this conversation has it or a picture to go by comes along."""
    topic = style(str(given.get('size') or ''))
    known = topic == '画风' and any(n.startswith('画风') for n in session.data.get('sent') or {})
    return '' if known or given.get('references') else hand(session, [topic])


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
    c, lines, agreed, text, known, cast = item.get('context') or {}, [], None, str(item.get('text') or ''), (), ()
    asked = about(text)
    if c.get('page'):
        lines.append('当前页面：' + str(c['page'])[:80])
    for thing in c.get('items') or []:
        lines.append(f"作者正在看：{str(thing.get('label') or '')[:20]}“{str(thing.get('name') or '')[:60]}”（{thing.get('table')} {thing.get('id')}）")
    if c.get('line'):
        lines.append('选中的对话：' + str(c['line'])[:160])
    if item.get('spoken'):
        lines.append('本条消息由语音输入：人名与术语可能写成同音字，“他”与“她”、英文缩写可能有误，请按模组内容理解。' + ('附件录音是作者的原话，以录音为准。' if any(f['type'] == 'audio' for f in item.get('files') or []) else ''))
    for error in c.get('errors') or []:
        lines.append('编辑器刚显示过的报错：' + str(error)[:300])
    if MODE.get(session.data['mode']):
        lines.append(MODE[session.data['mode']])
    if session.data['project']:
        import assistant_story
        way = assistant_story.way(session)
        if session.data.get('way') != way or _fresh(session, ['当前模式']):  # when it changes, and again before a long conversation may have lost it
            session.data['way'] = way
            session.data.setdefault('sent', {})['当前模式'] = sum(i['k'] == 'user' for i in session.data['items'])
            lines.append(assistant_story.TOLD[way])
        try:
            told, agreed = assistant_story.confirmed(assistant, session, text)
            lines += told
            known = assistant_story.named(assistant, session)
            cast = assistant_story.cast(assistant, session, text, c) if asked & {'passage', 'line', 'polish'} else ()
        except Exception as error:  # a damaged file must not keep a message from being sent
            assistant.server.error_logs.write(error, operation='AI 助手：读取模组')
        lines += assistant_story.notes(assistant, session)
        if session.data['mode'] != 'read' and agreed is None:
            told, agreed = assistant_story.at_hand(assistant, session, text, c)
            lines += told
        try:
            lines += assistant_story.mentioned(assistant, session, text, '\n'.join(lines))
        except Exception as error:  # the same
            assistant.server.error_logs.write(error, operation='AI 助手：读取模组')
    import assistant_memory
    lines += assistant_memory.notes(assistant, session, item)
    told = session.data.pop('told', None)
    if told:
        lines.append(told)
    if 'polish' in asked:
        lines.append((AS_IT_IS if asked == {'polish'} else BESIDES) + BY_LINE[session.data['mode'] == 'read' or not session.data['project']])
    names, text = for_message(session, text, c, agreed, known, cast)
    if names:
        item['topics'] = names
    return ('<editor>\n' + '\n'.join(lines) + '\n</editor>' if lines else '') + (f'\n<handbook>\n{text}\n</handbook>' if text else '')
