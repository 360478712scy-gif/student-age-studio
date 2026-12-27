"""拾光工坊 MCP server (stdio). Lets AI assistants read and edit mods through the editor's own logic.

Register it with an MCP client, for example:
    claude mcp add student-age-studio -- python3 /path/to/standalone/studio_mcp.py
Optional: --mods / --game / --workshop override the editor's saved locations.

Protocol: newline-delimited JSON-RPC 2.0 on stdin/stdout (MCP stdio transport). stdout carries protocol
messages only; any library output is redirected to stderr. No third-party dependency.
"""
import argparse
import difflib
import json
import re
import sys
import time
import traceback
from contextlib import nullcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

SERVER_INFO = {'name': 'student-age-studio', 'title': '拾光工坊 2.0 · 学生时代模组编辑器', 'version': '2.0.1'}
PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
WHEN_NAMES = ['新回合开始时', '回合结束时', '可选事件按钮', '必选事件按钮', '低精力必选按钮', '节日回合', '社交时', '交谈时', '打招呼时', '赠送生日礼物时', '谈论话题时', '与恋人社交时', '表白时', '执行指定行动时', '使用物品时', '持有指定状态时', '点击场景物件时', '社团活动时', '查询成绩时', '进入地点时', '离开地点时', '遇到路人', '随机遇到路人', '接听来电时', '拨打电话时', '生日派对', '漫展', '世博会', '考试', '学习', '高考', '由其他剧情引出']

INSTRUCTIONS = """拾光工坊（《学生时代》模组编辑器）的工具，读写都经过编辑器自身的保存流程。
1. 先了解再动手：mod_overview 看全貌，find 查找事件、台词、人物、物品（where="original" 查原版），get_event 读剧本。
2. 不确定写法时读 read_guide：不写 topic 列出全部专题（剧情、演出、效果、画风、原版事件、各类配置）。
3. 新写剧情用 create_events，一次写完互相关联的多个事件，可用 key 互相引用；续写用 add_lines，改一句用 edit_line。写一整条剧情线时，先用 save_outline 保存大纲并请用户确认；模组里已有确认过的大纲时（get_outline），按大纲写。
4. 条件与效果是数字数组，用 list_commands 按关键词查写法；写错会被拒绝并给出最接近的写法。
5. 物品、商店、目标、行动、新闻、结局等其他内容用 save_records；人物用 save_person；短信用 save_messages；企鹅动态用 save_post；图片和声音用 import_assets。
6. 保存总会成功。返回的 problems 是内容上的问题，应当接着改好。
7. 改完用 play_event 从头走一遍，用 check_mod 检查全模组。
8. 删除任何内容都需要用户同意，不要自行删除或清空。
mod 写模组编号或唯一名称。人物可写名称、编号、"主角"、"旁白"。编号以工具返回的为准，编辑器会整理编号，隔一段时间再改时先重新读取。"""

COND = {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}, 'description': '条件数组，全部满足才成立，写法见 list_commands(kind="condition")'}
KEYED = {'type': 'array', 'items': {'type': 'array', 'items': {}}, 'description': '条件数组，写法见 list_commands。[3,1,甲,乙] 为发生过其一，甲、乙可写 key'}
EFFECT = {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}, 'description': '效果数组，写法见 list_commands(kind="effect")'}
ANY = {'type': ['string', 'integer']}
LINES = {'type': 'array', 'items': {'type': 'object'}, 'description': '按顺序的对话。每句：speaker 说话人（省略为旁白）、text 文字；演出：enter 登场或换位（左/中/右）、cast 其他人物登场 {"人物":"左"}（开场已在场的人都在第一句登场，包括不说话的）、expression 表情名、expressions 其他人物的表情、exit 退场人物数组、background 背景编号或名称（换背景会让所有人退场，可写 黑屏）、outfit {"人物":"服装名"}、screen 屏幕效果（抖动/模糊/闪白/闭眼/睁眼/旧照片/反色/彩纸/挂电话/稍后转场/展示物品，可写 {"effect":"展示物品","value":物品}）、cg CG 编号或名称（end 结束）、actions 高级动作；声音：music 从这句起的背景音乐、sound 音效；effect 本句效果；options 选项数组：text、lines 选后的对话、effect、condition 出现条件、check 成功判定、fail_lines、fail_effect、next_event 接续事件、key 供 after_option 引用、rejoin=false 时该分支不接回主线'}
MAP = {'type': 'object'}
OUTLINE = {'title': {'type': 'string'}, 'premise': {'type': 'string', 'description': '故事核心'}, 'tone': {'type': 'string', 'description': '基调'}, 'people': {'type': 'array', 'items': MAP, 'description': '[{"who":人物,"part":作用与变化}]'}, 'rules': {'type': 'array', 'items': {'type': 'string'}, 'description': '必须成立的设定'},
           'events': {'type': 'array', 'items': MAP, 'description': '各章。触发字段（key、title、when、who、place、time、after、condition 等）与 create_events 相同；另有 plot 剧情、choices [{"key","text","leads":走向,"to":章}]、gains 收获、staging 演出要求；改原版事件写 original 编号与 change 改法。写法见 read_guide(topic="大纲写法")'}}
MOD = {'type': 'string'}
MOODS = '轻松日常、搞笑、暧昧心动、温柔深情、温暖感动、怀旧伤感、低落难过、沉重哀痛、不安担忧、紧张对抗、振奋热血、神秘诡异、平淡'
SCENES = '告白、约会亲密、暗恋暧昧、争吵冲突、危机险情、和好、谈心、告别分离、死亡病痛、家庭、独处心事、朋友玩闹、赛演典礼、考试学业、节日庆祝、日常闲聊、误会乌龙、揭晓真相'


def tool(name, title, description, properties, required=(), read_only=True, removes=False):
    return {'name': name, 'title': title, 'description': description,
            'inputSchema': {'type': 'object', 'properties': properties, **({'required': list(required)} if required else {})},
            'annotations': {'title': title, 'readOnlyHint': read_only, 'destructiveHint': removes, 'idempotentHint': read_only, 'openWorldHint': False}}


TOOLS = [
    tool('read_guide', '查阅资料', '资料库：剧情写法与数值惯例、演出、效果、画风规格、原版事件的改法、各类配置的规则。不写 topic 列出专题。', {'topic': {'type': 'string'}}),
    tool('list_mods', '模组列表', '全部模组的编号、名称与是否只读。', {}),
    tool('mod_overview', '模组全貌', '一次看清一个模组：各类内容数量、按剧情线排列的事件（时机、人物、时间、前置、状态、备注）、自建人物、待处理的问题。', {'mod': MOD}, ['mod']),
    tool('find', '搜索', '搜索事件名、台词、选项和各类配置的名称。person 或 event_type 可只列某人或某类事件，用来寻找可参照的原版剧情。', {'mod': MOD, 'text': {'type': 'string'}, 'where': {'type': 'string', 'enum': ['mod', 'original', 'all']}, 'kind': {'type': 'string', 'description': '限定配置表，如 EvtCfg、ItemCfg、PersonCfg、BgCfg'}, 'person': ANY, 'event_type': {'type': 'string', 'description': '触发时机名称，如 打招呼时'}, 'limit': {'type': 'integer'}, 'offset': {'type': 'integer'}}, ['mod']),
    tool('get_event', '读取事件', '以剧本形式读取事件（本模组或原版）：触发时机、条件与效果的文字说明、前后事件、每句的演出与选项。长事件用 start 和 limit 分段。', {'mod': MOD, 'event': {**ANY, 'description': '事件编号或名称'}, 'start': {'type': 'integer'}, 'limit': {'type': 'integer'}}, ['mod', 'event']),
    tool('list_persons', '人物列表', '人物及编号。', {'mod': MOD, 'query': {'type': 'string'}, 'limit': {'type': 'integer'}}, ['mod']),
    tool('list_assets', '查找素材', '查编号：backgrounds 背景、music 背景音乐、sounds 音效、expressions 表情（需 person）、cgs、maps 地点、dialogue_uses 事件外对话的播放位置。', {'mod': MOD, 'kind': {'type': 'string', 'enum': ['backgrounds', 'music', 'sounds', 'expressions', 'cgs', 'maps', 'dialogue_uses']}, 'query': {'type': 'string'}, 'person': ANY, 'limit': {'type': 'integer'}}, ['mod', 'kind']),
    tool('list_commands', '查找条件与效果', '按关键词查条件或效果的写法，如 好感、属性、物品、触发过、开关、年级。', {'mod': MOD, 'kind': {'type': 'string', 'enum': ['condition', 'effect']}, 'query': {'type': 'string'}, 'limit': {'type': 'integer'}}, ['mod', 'kind']),
    tool('explain_commands', '核对条件与效果', '把条件或效果数组翻译成文字，并指出无效之处。', {'mod': MOD, 'kind': {'type': 'string', 'enum': ['condition', 'effect']}, 'rows': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}}}, ['mod', 'kind', 'rows']),
    tool('describe_table', '了解配置表', '不写 name 列出全部配置表；写 name 说明每个字段的含义、类型与引用的表，并附一条原版示例。', {'mod': MOD, 'name': {'type': 'string'}}, ['mod']),
    tool('read_table', '读取配置', '读取任意配置表的记录，默认只含本模组的；include_original 包括原版。', {'mod': MOD, 'name': {'type': 'string'}, 'ids': {'type': 'array', 'items': {'type': 'integer'}}, 'query': {'type': 'string'}, 'include_original': {'type': 'boolean'}, 'limit': {'type': 'integer'}}, ['mod', 'name']),
    tool('usages', '引用位置', '一条内容在哪些地方被引用。', {'mod': MOD, 'table': {'type': 'string'}, 'id': ANY}, ['mod', 'table', 'id']),
    tool('list_switches', '条件开关', '开关及其开启、判断的位置。', {'mod': MOD, 'query': {'type': 'string'}}, ['mod']),
    tool('list_external_dialogues', '事件外对话', '不属于事件的对话及其播放位置。', {'mod': MOD}, ['mod']),
    tool('play_event', '试播事件', '按游戏规则从头播放事件，返回每句时谁在场上、背景，以及发现的问题。choices 依次写选项的文字，或从 0 起的序号；判定要走未通过的一支时接着写“失败”。', {'mod': MOD, 'event': ANY, 'choices': {'type': 'array', 'items': ANY}, 'gender': {'type': 'string', 'enum': ['男', '女'], 'description': '主角性别'}}, ['mod', 'event']),
    tool('check_mod', '检查模组', '检查全模组：无法触发的事件、断开的对话、无效的条件与效果、引用失效、规则错误。', {'mod': MOD}, ['mod']),

    tool('get_outline', '读取大纲', '随模组保存的剧情大纲：各章的触发条件、剧情、选项走向，以及哪些章已经写成事件。不写 outline 时列出全部大纲。写剧情前先看有没有已确认的大纲，有就按它写。', {'mod': MOD, 'outline': {**ANY, 'description': '编号或标题'}}, ['mod']),
    tool('save_outline', '保存大纲', '新建或修改剧情大纲，作者可在编辑器的大纲页直接修改。修改时写 outline，events 只写要改或新增的章（按 key 对应）；remove 移除章，order 调整顺序。从零写一条剧情线时先保存大纲，作者同意后再编写；已明确同意时写 confirmed=true。', {'mod': MOD, 'outline': {**ANY, 'description': '修改已有大纲时写编号或标题'}, **OUTLINE, 'remove': {'type': 'array', 'items': {'type': 'string'}}, 'order': {'type': 'array', 'items': {'type': 'string'}}, 'confirmed': {'type': 'boolean'}}, ['mod'], False),
    tool('create_events', '新建事件', '新建一个或多个互相关联的事件，连同对话、选项、演出、条件一次写完。after、after_option、not_after、then 可写本次的 key、事件名称或编号。', {'mod': MOD, 'storyline': {'type': 'string', 'description': '归入的剧情线，不存在时自动新建'}, 'events': {'type': 'array', 'items': {'type': 'object', 'required': ['title', 'when', 'lines'], 'properties': {
        'key': {'type': 'string', 'description': '本次引用用的代号'}, 'title': {'type': 'string'}, 'when': {'type': 'string', 'description': '触发时机', 'enum': WHEN_NAMES}, 'who': {**ANY, 'description': '互动人物'}, 'place': {**ANY, 'description': '地点'},
        'time': {'type': 'object', 'description': '{"grade":"初一"}、{"grade":["初一","初三"]}、{"from":27,"to":32}（回合 1 至 61）、{"year":2008,"season":"秋"}'}, 'after': {'description': '前置事件，可为数组'}, 'after_option': {'description': '须选过的选项："事件key.选项key"、选项编号或 {"event","text"}'}, 'not_after': {'description': '触发过该事件则不再出现'}, 'then': {**ANY, 'description': '结束后立即播放的事件'}, 'condition': KEYED,
        'chance': {'type': 'number', 'description': '触发概率 0 至 1'}, 'times': {'type': 'integer', 'description': '每局最多次数'}, 'action': {'description': '执行指定行动时：{"action":行动,"mode":"random|always","rate":0.5}'}, 'item': ANY, 'state_id': ANY, 'target': ANY, 'storyline': {'type': 'string'}, 'state': {'type': 'string', 'enum': ['草稿', '编写中', '待修改', '已完成']}, 'note': {'type': 'string'}, 'lines': LINES}}}}, ['mod', 'events'], False),
    tool('add_lines', '添加对话', '在事件末尾或某句之后添加对话。', {'mod': MOD, 'event': ANY, 'after': {'type': 'integer', 'description': '插在这句之后'}, 'lines': LINES}, ['mod', 'event', 'lines'], False),
    tool('edit_line', '修改对话', '修改一句：文字、说话人、演出、效果、走向，写法与 lines 相同。只写要改的部分，写“无”取消。expect 写这句现在的文字，可避免编号变化后改错。', {'mod': MOD, 'talk_id': {'type': 'integer'}, 'expect': {'type': 'string'}, 'text': {'type': 'string'}, 'speaker': ANY, 'displayName': {'type': 'string'}, 'enter': {'type': 'string'}, 'expression': ANY, 'cast': MAP, 'expressions': MAP, 'outfit': MAP, 'exit': {'type': 'array', 'items': ANY}, 'background': ANY, 'sound': ANY, 'cg': ANY, 'time_limit': {'type': 'integer'}, 'max_options': {'type': 'integer'}, 'screen': {}, 'actions': {'type': 'array', 'items': {'type': 'array', 'items': {}}}, 'effect': EFFECT, 'next': {'type': 'integer', 'description': '改接到哪一句，0 为结束'}, 'check': COND, 'next_if_failed': {'type': 'integer'}}, ['mod', 'talk_id'], False),
    tool('set_options', '设置选项', '设置一句之后的全部选项。保留的选项写 id，未写的内容不变；新选项写 goto 接到已有对话，或写 lines 新写对话。其余与 lines 中的 options 相同。没有列出的选项会被移除。rejoin_to 为分支接回的对话，默认接回原来的下一句。', {'mod': MOD, 'talk_id': {'type': 'integer'}, 'options': {'type': 'array', 'items': {'type': 'object'}}, 'rejoin_to': {'type': 'integer'}}, ['mod', 'talk_id', 'options'], False),
    tool('score_event', '按原版规律配乐', '写完一个事件后配乐：把全事件按气氛分段，工具依原版规律决定是否配乐、起点与曲目并写入。已有的音乐不变。', {'mod': MOD, 'event': ANY, 'beats': {'type': 'array', 'items': MAP, 'description': '按阅读顺序分段，各分支分别写：[{"from":首句编号,"mood":,"scene":,"strength":1–5,"music":可指定曲目}]，mood、scene 各写一至两个。mood：' + MOODS + '。scene：' + SCENES + '。strength：4 激烈，5 死亡、决裂、定情'}, 'replace': {'type': 'boolean', 'description': '作者要求重配'}, 'always': {'type': 'boolean', 'description': '作者要求必须配乐'}}, ['mod', 'event', 'beats'], False),
    tool('set_music', '设置背景音乐', '给一段对话指定背景音乐，不写 music 为取消。music 写“恢复平时音乐”、line_ids 写结尾句时，剧情结束即换回平时音乐。已有的音乐仅在作者要求或刚由你设置时以 replace=true 改动。', {'mod': MOD, 'line_ids': {'type': 'array', 'items': {'type': 'integer'}}, 'music': ANY, 'loop': {'type': 'boolean'}, 'volume': {'type': 'number'}, 'replace': {'type': 'boolean'}}, ['mod', 'line_ids'], False),
    tool('update_event', '修改事件设置', '修改事件，写法与 create_events 相同，只写要改的部分。condition 替换全部条件，time 只替换时间条件，非寒暑假保留；after、not_after、after_option 替换原有的同类前置，“无”为清除。', {'mod': MOD, 'event': ANY, 'title': {'type': 'string'}, 'when': {'type': 'string', 'enum': WHEN_NAMES}, 'who': ANY, 'place': ANY, 'time': MAP, 'after': {}, 'not_after': {}, 'after_option': {}, 'condition': COND, 'chance': {'type': 'number'}, 'times': {'type': 'integer'}, 'action': {}, 'item': ANY, 'state_id': ANY, 'target': ANY}, ['mod', 'event'], False),
    tool('adopt_original', '修改原版事件', '把原版事件放进模组以便修改。保存后游戏改用模组中的版本，原有的引用不受影响。', {'mod': MOD, 'event_id': ANY}, ['mod', 'event_id'], False),
    tool('order_events', '排列触发顺序', '让事件按给出的先后依次触发：每个的前置改为上一个，彼此间原有的前置去掉，其他条件不变。调换先后、修正触发顺序时用。', {'mod': MOD, 'events': {'type': 'array', 'items': ANY}}, ['mod', 'events'], False),
    tool('organize_events', '整理剧情线', '新建或调整剧情线，标记事件的状态与备注。events 中的事件会加入该剧情线；写 only: true 时改为只保留这些事件。', {'mod': MOD, 'storylines': {'type': 'array', 'items': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'events': {'type': 'array', 'items': ANY}, 'only': {'type': 'boolean'}, 'note': {'type': 'string'}, 'rename': {'type': 'string'}, 'color': {'type': 'string'}}, 'required': ['name']}}, 'events': {'type': 'object', 'description': '{事件: {"state": "已完成", "note": "…"}}'}}, ['mod'], False),
    tool('save_records', '保存配置', '一次新建或修改多张表的记录：物品、商店、目标、行动、新闻、结局、小游戏等。新建写 "new:代号"，其他记录里可用同一代号引用；只写要改的字段。先用 describe_table 看字段。', {'mod': MOD, 'set': {'type': 'object', 'description': '{"ItemCfg": {"new:umbrella": {"name": "透明雨伞"}}, "ShopCfg": {"new:umbrella": {"price": 12}}}'}}, ['mod', 'set'], False),
    tool('save_person', '设置人物', '新建或修改人物：资料、是否可社交、成长、性格、送礼喜好、企鹅空间、服装名称与立绘。', {'mod': MOD, 'person': {**ANY, 'description': '修改已有人物时写名称或编号'}, 'name': {'type': 'string'}, 'gender': {'type': 'string', 'enum': ['男', '女']}, 'social': {'type': 'string', 'enum': ['不可社交', '可社交', '仅男主角', '仅女主角']}, 'introduction': {'type': 'string'}, 'nickname': {'type': 'string'}, 'love_nickname': {'type': 'string'}, 'birthday': {'type': 'array', 'items': {'type': 'integer'}, 'description': '[1995,6,21]'}, 'telephone': {'type': 'string'}, 'grow_like': {**ANY, 'description': '成长参照的原版人物'}, 'start': {'type': 'array', 'items': {'type': 'number'}, 'description': '初始智力、情商、体魄'}, 'personality': {'type': 'object', 'description': '{"外向":10,"开放":-5,"感性":8,"随性":-10}，负数为相反一侧'}, 'gifts': {'type': 'object', 'description': '{"知识书籍":"最爱","零食":"喜欢"}'}, 'speciality': ANY, 'trait': ANY, 'focus': ANY, 'space': {'type': 'object', 'description': '{"nickname","signature","hometown","school","job"}'}, 'outfits': {'type': 'object', 'description': '{"1":"冬季校服"}'}, 'portraits': {'type': 'array', 'items': {'type': 'object'}, 'description': '[{"file","expression","outfit","stage":"小学|中学"}]'}}, ['mod'], False),
    tool('save_messages', '编写短信', '一段手机短信。messages 依次为对方的短信（文字或 {"text","effect"}）与主角的回复 {"replies":[{"text","effect","then":[…]}]}（最多三个）。', {'mod': MOD, 'sender': ANY, 'messages': {'type': 'array', 'items': {}}, 'condition': COND, 'root': {'type': 'integer', 'description': '改写已有短信时写首条编号'}}, ['mod', 'sender', 'messages'], False),
    tool('save_post', '编写企鹅动态', '企鹅空间动态，写 title 则为日志。comments：[{"by","text","after":秒,"choice":true 由主角选择,"effect","replies":[…]}]。改已有动态时写 post，未写的部分不变。', {'mod': MOD, 'by': ANY, 'text': {'type': 'string'}, 'title': {'type': 'string'}, 'pictures': {'type': 'array', 'items': {'type': 'string'}}, 'likes': {'type': 'array', 'items': ANY}, 'comments': {'type': 'array', 'items': {'type': 'object'}}, 'condition': COND, 'post': {'type': 'integer'}, 'views': {'type': 'integer'}}, ['mod', 'by', 'text'], False),
    tool('create_external_dialogue', '编写事件外对话', '不属于事件的对话，并绑定播放位置（送礼、闲聊、目标完成、小游戏等，种类见 list_assets(kind="dialogue_uses")）。', {'mod': MOD, 'name': {'type': 'string'}, 'lines': LINES, 'uses': {'type': 'array', 'items': {'type': 'object'}}}, ['mod', 'name', 'lines'], False),
    tool('create_switch', '新建条件开关', '记录剧情走向的开关。', {'mod': MOD, 'name': {'type': 'string'}}, ['mod', 'name'], False),
    tool('import_assets', '导入素材', '把本机的图片、声音放进模组并填到对应位置。as：background、cg、icon（物品图标，自动去底描边）、action_icon（行动图标）、avatar、picture、music、sound、ambient；portrait 仅用于作者自备的成品立绘（配 person、expression、outfit、stage）。into 填到某个字段，如 {"table":"ItemCfg","id":123,"field":"icon"}。立绘自动去除纯色背景。', {'mod': MOD, 'items': {'type': 'array', 'items': {'type': 'object', 'required': ['file', 'as'], 'properties': {'file': {'type': 'string', 'description': '本机完整路径'}, 'as': {'type': 'string', 'enum': ['background', 'cg', 'icon', 'action_icon', 'avatar', 'picture', 'music', 'sound', 'ambient', 'portrait', 'video']}, 'name': {'type': 'string'}, 'person': ANY, 'expression': ANY, 'outfit': ANY, 'stage': {'type': 'string', 'enum': ['小学', '中学']}, 'gender': {'type': 'string', 'enum': ['男', '女']}, 'cut_out': {'type': 'boolean'}, 'into': {'type': 'object'}}}}}, ['mod', 'items'], False),
    tool('create_mod', '新建模组', '新建空白模组，或写 copy_from 复制已有模组。', {'name': {'type': 'string'}, 'copy_from': {'type': 'string'}}, ['name'], False),
    tool('backup_mod', '备份模组', '完整备份模组。', {'mod': MOD}, ['mod'], False),

    tool('delete_lines', '删除对话', '删除对话并接好前后。需要用户同意。', {'mod': MOD, 'talk_ids': {'type': 'array', 'items': {'type': 'integer'}}}, ['mod', 'talk_ids'], False, True),
    tool('delete_event', '删除事件', '删除本模组的事件及只属于它的对话；修改过的原版事件会恢复原版。需要用户同意。', {'mod': MOD, 'event_id': ANY}, ['mod', 'event_id'], False, True),
    tool('delete_records', '删除配置', '删除配置记录，如 {"ItemCfg": [1200001]}。原版记录的修改会恢复原版。需要用户同意。', {'mod': MOD, 'remove': {'type': 'object'}}, ['mod', 'remove'], False, True),
    tool('json_file', '读写 JSON 文件', '最后手段：不写 path 列出模组的 JSON 文件；写 path 读取，长文件用 start 分段；再写 text 与 confirm_overwrite=true 整体替换。', {'mod': MOD, 'path': {'type': 'string'}, 'start': {'type': 'integer'}, 'text': {'type': 'string'}, 'confirm_overwrite': {'type': 'boolean'}}, ['mod'], False, True),
]


# ── arguments ── programs send null for what they leave out, 101.0 for 101 and "[…]" for a list
KINDS = {'string': '文字', 'integer': '整数', 'number': '数字', 'boolean': 'true 或 false', 'array': '数组', 'object': '对象'}


def arrange(value, schema, where, empties=False):
    """One argument in the form the tool expects, or an explanation that names it. Records and outlines keep their nulls: there they mean "empty"."""
    from studio_agent import AgentError
    if isinstance(value, float) and value == int(value):
        value = int(value)
    kinds = schema.get('type')
    kinds = kinds if isinstance(kinds, list) else [kinds] if kinds else []
    if kinds and not any(_is(value, k) for k in kinds):
        found = next((f for f in (_turned(value, k, schema) for k in kinds) if f is not None), None)
        if found is None:
            raise AgentError(f'参数 {where} 应为{"或".join(KINDS[k] for k in kinds)}：{json.dumps(value, ensure_ascii=False)[:80]}。' + (schema.get('description') or ''), code='bad_argument')
        value = found
    if schema.get('enum') and value not in schema['enum']:
        close = difflib.get_close_matches(str(value), schema['enum'], 3, .3)
        raise AgentError(f'参数 {where}“{value}”无效。' + (f'是否应为：{"、".join(close)}？' if close else '') + f'可用：{"、".join(schema["enum"])}。', code='bad_argument')
    if isinstance(value, dict):
        known = schema.get('properties') or {}
        return {k: arrange(v, known.get(k, {}), f'{where}.{k}', empties) for k, v in value.items() if v is not None or empties}
    return [arrange(v, schema.get('items') or {}, f'{where}[{n}]', empties) for n, v in enumerate(value)] if isinstance(value, list) else value


def _is(value, kind):
    return {'string': isinstance(value, str), 'boolean': isinstance(value, bool), 'array': isinstance(value, list), 'object': isinstance(value, dict),
            'integer': isinstance(value, int) and not isinstance(value, bool), 'number': isinstance(value, (int, float)) and not isinstance(value, bool)}[kind]


def _turned(value, kind, schema):
    if isinstance(value, str) and kind in ('array', 'object', 'integer', 'number', 'boolean'):
        text = value.strip()
        if kind in ('integer', 'number') and re.fullmatch(r'[-+]?\d+', text):
            return int(text)
        if kind == 'number' and re.fullmatch(r'[-+]?\d*\.?\d+[%％]?', text):
            return float(text.rstrip('%％')) / (100 if text[-1] in '%％' else 1)
        if kind == 'boolean' and text.lower() in ('true', 'false'):
            return text.lower() == 'true'
        try:
            found = json.loads(text) if text[:1] in '[{' else None
        except ValueError:
            found = None
        if kind in ('array', 'object') and _is(found, kind):
            return found
    if kind == 'string' and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if kind == 'array' and not isinstance(value, (list, dict)) and value != '' and (schema.get('items') or {}).get('type') not in ('array', 'object'):
        return [value]
    return None


class Handler:
    def __init__(self, options):
        self.options, self.studio = options, None

    def get_studio(self):
        if self.studio is None:
            import studio_author
            self.studio = studio_author.Author(mods=self.options.mods, game=self.options.game, workshop=self.options.workshop)
        return self.studio

    def tools(self):
        return TOOLS

    def prepare(self, studio):
        studio.prepare()

    def call(self, name, a):
        if name == 'read_guide':  # needs no mod data
            import assistant_rules
            return assistant_rules.topic(a.get('topic'))
        import studio_outline
        if name not in ('list_mods', 'create_mod', 'backup_mod', 'json_file'):
            self.prepare(self.get_studio())
        s, mod, rest = self.get_studio(), a.get('mod'), {k: v for k, v in a.items() if k != 'mod'}
        rest.update({k: max(low, min(rest[k], high)) for k, low, high in (('limit', 1, 400), ('offset', 0, 10**9), ('start', 0, 10**9)) if isinstance(rest.get(k), int)})  # save_person has a `start` of its own
        return {
            'list_mods': lambda: s.mods(), 'mod_overview': lambda: s.overview(mod), 'find': lambda: s.find(mod, **rest), 'get_event': lambda: s.read_event(mod, rest.pop('event'), **rest),
            'list_persons': lambda: s.persons(mod, **rest), 'list_assets': lambda: s.assets(mod, **rest), 'list_commands': lambda: s.commands(mod, **rest), 'explain_commands': lambda: s.explain(mod, **rest),
            'describe_table': lambda: s.describe_table(mod, **rest), 'read_table': lambda: s.table(mod, rest['name'], rest.get('ids'), rest.get('query'), not rest.get('include_original'), rest.get('limit', 50)),
            'usages': lambda: s.usages(mod, rest['table'], rest['id']), 'list_switches': lambda: s.switches(mod, **rest), 'list_external_dialogues': lambda: s.external_dialogues(mod),
            'get_outline': lambda: studio_outline.get(s, mod, **rest), 'save_outline': lambda: studio_outline.save(s, mod, {k: v for k, v in rest.items() if k not in ('outline', 'confirmed')}, rest.get('outline'), rest.get('confirmed') is True),
            'play_event': lambda: s.play(mod, rest['event'], rest.get('choices'), rest.get('gender', '男')), 'check_mod': lambda: s.check(mod),
            'create_events': lambda: s.create_events(mod, **rest), 'add_lines': lambda: s.add_lines(mod, **rest), 'edit_line': lambda: s.edit_line(mod, **rest), 'set_options': lambda: s.set_options(mod, **rest),
            'score_event': lambda: s.score_event(mod, rest.pop('event'), rest.pop('beats'), **rest), 'set_music': lambda: s.set_music(mod, **rest), 'order_events': lambda: s.order_events(mod, **rest), 'update_event': lambda: s.update_event(mod, rest.pop('event'), **rest), 'adopt_original': lambda: s.adopt(mod, **rest), 'organize_events': lambda: s.organize(mod, **rest),
            'save_records': lambda: s.save_records(mod, rest['set']), 'delete_records': lambda: s.delete_records(mod, **rest), 'save_person': lambda: s.save_person(mod, **rest), 'save_messages': lambda: s.save_messages(mod, **rest),
            'save_post': lambda: s.save_post(mod, **rest), 'create_external_dialogue': lambda: s.create_external_dialogue(mod, **rest), 'create_switch': lambda: s.new_switch(mod, **rest), 'import_assets': lambda: s.import_assets(mod, **rest),
            'create_mod': lambda: s.create_mod(**rest), 'backup_mod': lambda: s.backup(mod), 'delete_lines': lambda: s.delete_lines(mod, **rest), 'delete_event': lambda: s.delete_event(mod, **rest), 'json_file': lambda: s.json_file(mod, **rest),
        }[name]()

    @staticmethod
    def explain(error):
        import studio_agent
        if isinstance(error, studio_agent.AgentError):
            return {'error': error.message, 'code': error.code, **({'warnings': error.warnings} if error.warnings else {})}
        if getattr(error, 'message', None) and getattr(error, 'status', None):  # the editor's own refusals
            return {'error': error.message, 'code': getattr(error, 'code', 'error')}
        if isinstance(error, OSError):
            return {'error': f'文件正被其他程序占用，或所在磁盘无法读写：{Path(str(error.filename or "")).name or error.strerror}。请稍后再试。', 'code': 'file_busy'}
        traceback.print_exc(file=sys.stderr)
        return {'error': f'操作未完成：{type(error).__name__}: {error}', 'code': 'internal'}

    def handle(self, message):
        method, ident, params = message.get('method'), message.get('id'), message.get('params') or {}
        if method == 'initialize':
            requested = params.get('protocolVersion')
            return {'protocolVersion': requested if requested in PROTOCOLS else PROTOCOLS[0],
                    'capabilities': {'tools': {'listChanged': False}}, 'serverInfo': SERVER_INFO, 'instructions': INSTRUCTIONS}
        if method == 'ping':
            return {}
        if method == 'tools/list':
            return {'tools': self.tools()}
        if method in ('resources/list', 'resources/templates/list', 'prompts/list'):
            # Some clients ask regardless of the advertised capabilities; answer with nothing.
            return {method.split('/')[0] if method != 'resources/templates/list' else 'resourceTemplates': []}
        if method == 'tools/call':
            name, arguments = params.get('name'), params.get('arguments') or {}
            spec = next((t for t in self.tools() if t['name'] == name), None)
            if spec is None:  # before touching any mod data
                raise JsonRpcError(-32602, f'未知工具：{name}')
            if not isinstance(arguments, dict):
                raise JsonRpcError(-32602, 'arguments 应为对象')
            schema, arguments = spec['inputSchema'], {k: v for k, v in arguments.items() if v is not None}
            missing, wrong = [k for k in schema.get('required', []) if arguments.get(k) in (None, '')], [k for k in arguments if k not in schema['properties']]
            if missing or wrong:
                text = (f'缺少参数：{"、".join(missing)}。' if missing else '') + (f'没有参数 {"、".join(wrong)}。' if wrong else '') + f'可用参数：{"、".join(schema["properties"])}。' + ('背景音乐用 set_music 设置。' if name == 'edit_line' and 'music' in wrong else '')
                return {'content': [{'type': 'text', 'text': text}], 'isError': True}
            try:
                result = self.call(name, {k: arrange(v, schema['properties'][k], k, name in ('save_records', 'save_outline', 'propose')) for k, v in arguments.items()})
                if isinstance(result, dict) and '_content' in result:  # pictures travel as pictures
                    return {'content': result['_content'], 'isError': False}
                return {'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}],
                        'structuredContent': result if isinstance(result, dict) else {'items': result}, 'isError': False}
            except Exception as error:  # report, never crash the session
                payload = self.explain(error)
                return {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}], 'structuredContent': payload, 'isError': True}
        raise JsonRpcError(-32601, f'不支持的方法：{method}')


ONE_SAVE = {'add_lines', 'edit_line', 'set_options', 'delete_lines', 'update_event', 'order_events', 'set_music', 'save_records', 'save_messages', 'save_post'}


def persistent(run):
    """The window saved at the very same moment and nothing was written: the whole step is read and done again."""
    def go():
        for wait in (.1, .3, .8, None):
            try:
                return run()
            except Exception as error:
                if wait is None or getattr(error, 'code', '') != 'conflict':
                    raise
                time.sleep(wait)
    return go


def lines_in(found):
    """Every line of dialogue in an answer, with the words the assistant was shown."""
    if isinstance(found, dict):
        if isinstance(found.get('id'), int) and isinstance(found.get('text'), str) and 'speaker' in found:
            yield found['id'], found['text']
        for value in found.values():
            yield from lines_in(value)
    elif isinstance(found, list):
        for value in found:
            yield from lines_in(value)


class LiveHandler(Handler):
    """The same tools for the assistant inside the editor: they work on the open window's own store, may ask the
    author, and tell the window what they changed."""

    def __init__(self, assistant, session):
        self.assistant, self.session, self.options = assistant, session, None

    def get_studio(self):
        import studio_author
        return studio_author.Author.around(self.assistant.server.store)

    def prepare(self, studio):
        pass  # the editor has done it, or says itself what is missing

    def tools(self):
        return tools_for(self.assistant, self.session)

    def call(self, name, a):
        import assistant_tools
        project = self.session.data['project']
        if project and 'mod' in next((t for t in self.tools() if t['name'] == name), {'inputSchema': {'properties': {}}})['inputSchema']['properties']:
            a = {**a, 'mod': project if a.get('mod') in (None, '', self.session.data['projectName']) else a['mod']}
        extra = assistant_tools.find(name)
        spec = next((t for t in self.tools() if t['name'] == name), None)
        writes = spec and not spec['annotations']['readOnlyHint'] and not (name == 'json_file' and a.get('text') is None)
        if writes and project and a.get('mod', project) != project:
            import studio_agent
            other = self.get_studio()._project(a['mod'])
            if other['id'] != project:
                raise studio_agent.AgentError(f"只能修改作者当前打开的模组“{self.session.data['projectName']}”。“{other.get('name')}”可以查看，不能修改；需要修改时请作者先打开它。", code='not_allowed')
            a = {**a, 'mod': project}
        if writes:
            import assistant_rules
            import assistant_story
            import studio_agent
            wait = assistant_story.gate(self, name, a)
            if wait:
                raise studio_agent.AgentError(wait, code='not_agreed')
            handbook = assistant_rules.before_writing(self.session, name, a)
            if handbook:
                raise studio_agent.AgentError('尚未写入。请先按以下资料检查并修改台词，再次提交同一操作（资料只送达一次）。\n\n' + handbook, code='read_first')
            refused = self.assistant.before_write(self.session, name, a, spec)
            if refused:
                raise studio_agent.AgentError(refused, code='not_allowed')
        free = bool(extra and extra.get('free'))  # may take minutes: must not hold the editor
        shown = self.session.shown
        if name == 'edit_line' and 'text' in a and str(a.get('talk_id')) in shown:  # the author's own words since then are not overwritten
            a = {**a, 'seen': shown[str(a['talk_id'])]}
        run = (lambda: extra['run'](self, a)) if extra else lambda: super(LiveHandler, self).call(name, a)
        if name in ONE_SAVE:
            run = persistent(run)
        if writes:
            done = self.assistant.carry_out(self.session, spec, run, free)
            if name == 'create_events' and isinstance(done, dict) and done.get('events'):  # a reminder where it is needed, instead of a rule in every message
                done = {**done, 'next': '台词定稿后，用 score_event 给每个事件按气氛分段配乐，再用 play_event 试播。'}
            if name == 'edit_line' and 'text' in a:
                shown[str(a.get('talk_id'))] = str(a['text'])
            return done
        with nullcontext() if free else self.assistant.server.location_lock:
            found = run()
        if name == 'get_event' and project and a.get('mod') == project:
            shown.update((str(tid), text) for tid, text in lines_in(found))
        if name == 'get_outline' and found.get('events') and project:
            import assistant_story
            import studio_outline
            assistant_story.seen(self.session, found['id'], studio_outline.rows(self.get_studio(), project)[str(found['id'])])
        return found


def tools_for(assistant, session):
    """The assistant's list: everything here plus what only makes sense inside the editor."""
    import assistant_tools
    out = []
    for t in TOOLS:
        if t['name'] == 'save_outline':  # in the editor an outline is shown to the author before it counts: propose
            continue
        properties = t['inputSchema']['properties']
        required = [r for r in t['inputSchema'].get('required', []) if r != 'mod']
        out.append({**t, 'inputSchema': {**{k: v for k, v in t['inputSchema'].items() if k != 'required'}, 'properties': properties, **({'required': required} if required else {})}})
    return out + assistant_tools.tools(assistant, session)


class JsonRpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def serve(options, stdin=None, stdout=None):
    for stream in (sys.stdin, sys.stdout):
        if stream is not None and hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', newline='\n' if stream is sys.stdout else None)  # Windows defaults to the ANSI code page
    stdin = stdin or sys.stdin
    out = stdout or sys.stdout
    sys.stdout = sys.stderr  # protocol channel stays clean
    handler = Handler(options)
    for raw in stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            out.write(json.dumps({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': '无法解析的 JSON'}}) + '\n'); out.flush()
            continue
        batch = isinstance(message, list)  # JSON-RPC batches (protocol 2025-03-26)
        replies = [reply for reply in (respond(handler, item) for item in (message if batch else [message])) if reply is not None]
        if replies:
            out.write(json.dumps(replies if batch else replies[0], ensure_ascii=False) + '\n'); out.flush()


def respond(handler, message):
    if not isinstance(message, dict):
        return {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': '无效的请求'}}
    if 'id' not in message:  # notification (e.g. notifications/initialized)
        return None
    try:
        return {'jsonrpc': '2.0', 'id': message['id'], 'result': handler.handle(message)}
    except JsonRpcError as error:
        return {'jsonrpc': '2.0', 'id': message['id'], 'error': {'code': error.code, 'message': error.message}}
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        return {'jsonrpc': '2.0', 'id': message['id'], 'error': {'code': -32603, 'message': str(error)}}


def check(options):
    """One-shot self test for installers: start like a client would, list mods, report, exit."""
    real_stdout, sys.stdout = sys.stdout, sys.stderr
    try:
        handler = Handler(options)
        init = handler.handle({'method': 'initialize', 'params': {'protocolVersion': PROTOCOLS[0]}})
        mods = handler.call('list_mods', {})
        report = {'ok': True, 'server': init['serverInfo']['version'], 'tools': len(TOOLS), 'mods': len(mods),
                  'message': '服务正常。把启动命令写进 AI 客户端的 MCP 配置后重启客户端即可。'}
    except Exception as error:
        message = getattr(error, 'message', None) or f'{type(error).__name__}: {error}'
        report = {'ok': False, 'error': message, 'message': '服务未能读取模组。请先打开一次编辑器完成设置，或用 --game/--mods 指定目录。'}
    finally:
        sys.stdout = real_stdout
    for stream in (sys.stdout,):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['ok'] else 1


def bridge(address):
    """stdin/stdout in front of the running editor, for AI tools that cannot open an MCP address themselves."""
    import os
    import urllib.error
    import urllib.request
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding='utf-8', newline='\n' if stream is sys.stdout else None)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for raw in sys.stdin:
        if not raw.strip():
            continue
        request = urllib.request.Request(address, data=raw.encode('utf-8'), headers={'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream', 'Authorization': 'Bearer ' + os.environ.get('STUDIO_BRIDGE_TOKEN', '')})
        try:
            with opener.open(request, timeout=3600) as answer:
                body = answer.read().decode('utf-8').strip()
        except (urllib.error.URLError, OSError) as error:
            try:
                ident = json.loads(raw).get('id')
            except (ValueError, AttributeError):
                ident = None
            body = json.dumps({'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32000, 'message': f'编辑器没有响应：{error}'}}, ensure_ascii=False) if ident is not None else ''
        if body:
            sys.stdout.write(json.dumps(json.loads(body), ensure_ascii=False) + '\n')
            sys.stdout.flush()


def main(argv=None):
    p = argparse.ArgumentParser(description='拾光工坊 MCP 服务（stdio）')
    p.add_argument('--mods'); p.add_argument('--game'); p.add_argument('--workshop')
    p.add_argument('--check', action='store_true', help='自检：像客户端一样启动并列出模组，输出结果后退出')
    p.add_argument('--print-config', action='store_true', help='输出本机的接入命令与配置（JSON）')
    p.add_argument('--print-prompt', action='store_true', help='输出给 AI 助手看的安装提示词')
    p.add_argument('--print-guide', action='store_true', help='输出给 AI 助手看的使用说明')
    p.add_argument('--bridge', help=argparse.SUPPRESS)
    options = p.parse_args(argv)
    if options.bridge:
        return bridge(options.bridge)
    if options.check:
        raise SystemExit(check(options))
    if options.print_config or options.print_prompt or options.print_guide:
        import ai_guide
        commands = ai_guide.launch_commands(Path(__file__).resolve().parent)
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8')
        print(ai_guide.guide() if options.print_guide else commands['prompt'] if options.print_prompt else json.dumps(commands, ensure_ascii=False, indent=2))
        return
    serve(options)


if __name__ == '__main__':
    main()
