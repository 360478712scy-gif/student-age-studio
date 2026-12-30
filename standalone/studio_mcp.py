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
import uuid
from contextlib import nullcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import craft  # noqa: E402
import studio_script  # noqa: E402
import wording  # noqa: E402

SERVER_INFO = {'name': 'student-age-studio', 'title': '拾光工坊 2.1 · 学生时代模组编辑器', 'version': '2.1.0'}
PROTOCOLS = ('2025-06-18', '2025-03-26', '2024-11-05')
WHEN_NAMES = ['新回合开始时', '回合结束时', '可选事件按钮', '必选事件按钮', '低精力必选按钮', '节日回合', '社交时', '交谈时', '打招呼时', '赠送生日礼物时', '谈论话题时', '与恋人社交时', '表白时', '执行指定行动时', '使用物品时', '持有指定状态时', '点击场景物件时', '社团活动时', '查询成绩时', '进入地点时', '离开地点时', '遇到路人', '随机遇到路人', '接听来电时', '拨打电话时', '生日派对', '漫展', '世博会', '考试', '学习', '高考', '由其他剧情引出']

INSTRUCTIONS = """拾光工坊（《学生时代》模组编辑器）的工具，读写都经过编辑器自身的保存流程。
1. 先了解再动手：mod_overview 看全貌，find 查事件、台词、物品（where="original" 查原版），get_event 读剧本，list_persons 查说话人的档案。写剧情前读 read_guide(topic="写剧情")。
2. 写好一个事件：看原版同类剧情（find、get_event）→ 定触发与走向 → create_events 用 script 写足全文，每场写明背景与气氛。演出初稿、配乐与试播随写入完成；照返回的 next 做，一次一件，用 review_event 通读全文，最后看画面导好演出（play_event 的 pictures）。
3. 互相关联的多个事件一次写完，可用 key 互相引用；续写、插入、移动用 add_lines，改一句用 edit_line，见专题“改动对话”；改名或剧情线推迟用 batch_edit。润色作者写好的文字时先读 read_guide(topic="润色规范")，再用 edit_line 逐句只改字面，句子不增不减。写一整条剧情线时，先用 save_outline 保存大纲并请用户确认；模组里已有确认过的大纲时（get_outline），按大纲写。
4. 条件与效果写数组或照抄工具给出的文字，用 list_commands 按关键词查；写错会被拒绝并给出相近写法。
5. 物品、商店、目标、行动、新闻、结局等其他内容用 save_records；人物用 save_person；短信用 save_messages；企鹅动态用 save_post；图片和声音用 import_assets。
6. 返回的 problems 是这次修改带来的问题，unfinished 是还缺的内容，都应接着做完。
7. 检查出的问题按 fix 修好，再查一次。
8. 删除任何内容都需要用户同意，不要自行删除或清空。
mod 写模组编号或唯一名称。人物可写名称、编号、"主角"、"旁白"。编辑器会整理编号，隔一段时间再改时先重新读取。"""

KEYED = {'type': 'array', 'items': {'type': 'array', 'items': {}}, 'description': '其他条件，写法见 list_commands'}
EFFECT = {'type': 'array', 'items': {'type': 'array', 'items': {}}, 'description': '效果数组，写法见 list_commands(kind="effect")，编号处可写名称'}
ANY = {'type': ['string', 'integer']}
LINES = {'type': 'array', 'items': {'type': 'object'}, 'description': '每句：speaker 说话人（省略为旁白，可写数人）、displayName 显示名、text；enter 站位（左/中/右）、cast 他人登场 {人物:左}、exit 退场人物、expression 表情（配角没有）、expressions 他人表情、outfit {人物:服装}、actions [[人物,跳跃],[人物,气泡,尴尬]]、highlights 旁白句点亮谁；background（换后全部退场；“恢复”回到之前场景）、cg（end 结束）、screen 抖动/模糊/闪白/闭眼（全黑）/睁眼/旧照片/彩纸/稍后转场/挂电话、{effect:打电话,who,background}、{effect:展示物品,value}；music 从这句起、sound；paper 纸条 {text,name}；effect；condition、gender 满足才有这句；options：text、lines 或 goto 接到某句、effect、condition 出现条件、check 判定、minigame 小游戏、fail_lines 或 goto_if_failed、fail_effect、next_event 接着的事件、key、rejoin=false 单独结束'}
MAP = {'type': 'object'}
SAME_LINES = {**LINES, 'description': '同 create_events 的 lines'}
SCRIPT = {'type': 'string', 'description': '代替 lines 的剧本：每行“人物（表情）：台词”，旁白直写，选项“- ”开头、分支缩进，见专题“剧本格式”'}
SAME_SCRIPT = {'type': 'string', 'description': '同 create_events'}
ROWS = {'type': 'array', 'items': {'type': 'array', 'items': {}}}
TIME = {'description': '"2010年秋"、"初二寒假"、{"grade":["初一","初三"],"season":"秋"}（每年秋）、{"from":"2010年秋","to":"高二春"}；holiday=false 排除寒暑假'}
FAVOR = {'description': '好感要求：数字为 who 的，或 {人物: 数值}'}
OUTLINE = {'title': {'type': 'string'}, 'premise': {'type': 'string', 'description': '故事核心'}, 'tone': {'type': 'string', 'description': '基调'}, 'people': {'type': 'array', 'items': MAP, 'description': '[{"who":人物,"part":作用与变化}]'}, 'rules': {'type': 'array', 'items': {'type': 'string'}, 'description': '必须成立的设定'},
           'events': {'type': 'array', 'items': MAP, 'description': '各章。触发字段与 create_events 相同；另有 plot 剧情、choices [{"key","text","leads":走向,"to":仅由它引出的章}]、gains 收获、staging 演出要求；已有的事件写 link 编号，改原版写 original 编号与 change 改法。写法见专题“大纲写法”'}}
MOD = {'type': 'string'}
EYES = 'pictures=true 给出整个事件的分镜图与指令写法，供看着画面导演（模型能看图时才写）。'  # not for the assistant inside the editor, see tools_for


def tool(name, title, description, properties, required=(), read_only=True, removes=False):
    return {'name': name, 'title': title, 'description': description,
            'inputSchema': {'type': 'object', 'properties': properties, **({'required': list(required)} if required else {})},
            'annotations': {'title': title, 'readOnlyHint': read_only, 'destructiveHint': removes, 'idempotentHint': read_only, 'openWorldHint': False}}


TOOLS = [
    tool('read_guide', '查阅资料', '资料库：剧情写法、演出、数值、画风、原版事件的改法、各类配置的规则。不写 topic 列出专题。', {'topic': {'type': 'string'}}),
    tool('list_mods', '模组列表', '全部模组的编号、名称与是否只读。', {}),
    tool('mod_overview', '模组全貌', '各类内容数量、按剧情线排列的事件（时机、人物、时间、前置、状态、备注）、自建人物、待处理的问题。', {'mod': MOD}, ['mod']),
    tool('find', '搜索', '搜索事件名、台词、选项、显示名称和各类配置的文字，包括没有接入剧情的台词。person 或 event_type 可只列某人或某类事件。', {'mod': MOD, 'text': {'type': 'string'}, 'where': {'type': 'string', 'enum': ['mod', 'original', 'all']}, 'kind': {'type': 'string', 'description': '限定配置表，如 ItemCfg；TalkCfg 逐句列出台词，配 person 列出某人说的话'}, 'person': ANY, 'event_type': {'type': 'string', 'description': '触发时机名称，如 打招呼时'}, 'limit': {'type': 'integer'}, 'offset': {'type': 'integer'}}, ['mod']),
    tool('get_event', '读取事件', '以剧本形式读取事件（本模组或原版）：触发时机、条件与效果的文字说明、前后事件、每句的演出与选项。长事件用 start 和 limit 分段。', {'mod': MOD, 'event': {**ANY, 'description': '事件编号或名称'}, 'start': {'type': 'integer'}, 'limit': {'type': 'integer'}}, ['mod', 'event']),
    tool('list_persons', '人物列表', '人物及编号。query 为一人的名字时附全部资料与档案（口吻、称呼、经历、禁忌），写台词前先查。', {'mod': MOD, 'query': {'type': 'string'}, 'limit': {'type': 'integer'}}, ['mod']),
    tool('list_assets', '查找素材', '查编号。expressions 为此人真正有的表情与各情绪用哪一个（需 person），maps 地点，files 模组文件夹中的图片与声音及其使用情况，dialogue_uses 事件外对话的播放位置。', {'mod': MOD, 'kind': {'type': 'string', 'enum': ['backgrounds', 'music', 'sounds', 'expressions', 'cgs', 'maps', 'files', 'dialogue_uses']}, 'query': {'type': 'string'}, 'person': ANY, 'limit': {'type': 'integer'}}, ['mod', 'kind']),
    tool('list_commands', '查找条件与效果', '按关键词查条件或效果的写法，如 好感、物品、判定、触发过、开关、年级。', {'mod': MOD, 'kind': {'type': 'string', 'enum': ['condition', 'effect']}, 'query': {'type': 'string'}, 'limit': {'type': 'integer'}}, ['mod', 'kind']),
    tool('explain_commands', '核对条件与效果', '把条件或效果数组翻译成文字，并指出无效之处，可写名称。', {'mod': MOD, 'kind': {'type': 'string', 'enum': ['condition', 'effect']}, 'rows': ROWS}, ['mod', 'kind', 'rows']),
    tool('describe_table', '了解配置表', '不写 name 列出全部配置表；写 name 说明每个字段的含义、类型与引用的表，并附一条原版示例。', {'mod': MOD, 'name': {'type': 'string'}}, ['mod']),
    tool('read_table', '读取配置', '读取任意配置表的记录，默认只含本模组的；include_original 包括原版。', {'mod': MOD, 'name': {'type': 'string'}, 'ids': {'type': 'array', 'items': {'type': 'integer'}}, 'query': {'type': 'string'}, 'include_original': {'type': 'boolean'}, 'limit': {'type': 'integer'}}, ['mod', 'name']),
    tool('usages', '引用位置', '一条内容在哪些地方被引用。', {'mod': MOD, 'table': {'type': 'string'}, 'id': ANY}, ['mod', 'table', 'id']),
    tool('list_switches', '条件开关', '开关及其开启、判断的位置。', {'mod': MOD, 'query': {'type': 'string'}}, ['mod']),
    tool('list_external_dialogues', '事件外对话', '不属于事件的对话及其播放位置。', {'mod': MOD}, ['mod']),
    tool('play_event', '试播事件', '按游戏规则从头播放：每句时谁在哪里、面向哪边、表情与服装、背景、音乐、屏幕效果，以及问题与疑点。' + EYES + 'choices 依次写选项的文字或从 0 起的序号，判定不通过写“失败”。', {'mod': MOD, 'event': ANY, 'choices': {'type': 'array', 'items': ANY}, 'gender': {'type': 'string', 'enum': ['男', '女']}, 'pictures': {'type': 'boolean'}}, ['mod', 'event']),
    tool('review_event', '对照原版的习惯', '写完后核对：篇幅、背景、表情、登场、动作、数值、选项、触发条件与时间是否合乎原版，写明可照做的修改。', {'mod': MOD, 'event': ANY, 'storyline': {'type': 'string', 'description': '核对整条剧情线，并合计好感'}}, ['mod']),
    tool('check_mod', '检查模组', '检查全模组：不会触发的事件、断开的对话、站位、无效或矛盾的条件、失效的引用与素材、收不到的短信、买不到的商品等，每处附修复方法 fix；hints 为疑似写错之处。写 event 只看一个事件。', {'mod': MOD, 'event': ANY, 'offset': {'type': 'integer'}}, ['mod']),

    tool('get_outline', '读取大纲', '随模组保存的剧情大纲：各章的触发条件、剧情、选项走向，哪些章已写成事件，differs 为与大纲不同之处。不写 outline 时列出全部大纲。', {'mod': MOD, 'outline': {**ANY, 'description': '编号或标题'}}, ['mod']),
    tool('save_outline', '保存大纲', '新建或修改剧情大纲，作者可在大纲页修改。修改时写 outline，events 只写要改或新增的章（按 key 对应）；remove 移除章，order 调整顺序。从零写一条剧情线时先保存大纲，作者同意后再编写；已明确同意时写 confirmed=true。', {'mod': MOD, 'outline': {**ANY, 'description': '修改已有大纲时写编号或标题'}, **OUTLINE, 'remove': {'type': 'array', 'items': {'type': 'string'}}, 'order': {'type': 'array', 'items': {'type': 'string'}}, 'from_events': {'description': 'true 或 key 数组：按写成的事件更新这些章的设置、选项与先后，补上多出的事件，并列出台词供核对 plot'}, 'confirmed': {'type': 'boolean'}}, ['mod'], False),
    tool('create_events', '新建事件', '新建一个或多个事件。引用事件写 key、名称或编号，选项与台词写“事件.文字”，条件与效果中也一样。已确认大纲中的章只写 key 与 script，其余按大纲。', {'mod': MOD, 'storyline': {'type': 'string', 'description': '归入的剧情线'}, 'events': {'type': 'array', 'items': {'type': 'object', 'properties': {
        'key': {'type': 'string', 'description': '引用代号'}, 'title': {'type': 'string'}, 'when': {'type': 'string', 'enum': WHEN_NAMES}, 'who': ANY, 'place': ANY,
        'time': TIME, 'after': {'description': '前置事件，下一回合起出现；当场接着演用 then。数组为全部，内层数组为其一'}, 'after_option': {'description': '须选过的选项，同上；当场接着演用 next_event'}, 'after_line': {'description': '须听过的台词，同上'}, 'not_after': {'description': '触发过它则不再出现'}, 'exclude': {'description': '互斥，只发生一个'}, 'before': {'description': '插在该事件之前'}, 'then': {**ANY, 'description': '结束后立即播放'}, 'favor': FAVOR, 'gender': {'type': 'string', 'enum': ['男', '女'], 'description': '只给该性别的主角'}, 'condition': KEYED,
        'chance': {'type': 'number', 'description': '概率 0 至 1'}, 'times': {'description': '每局最多次数，可写“不限”'}, 'action': {'description': '执行指定行动时：{"action":行动,"mode":"random|always","rate":0.5}'}, 'item': ANY, 'state_id': ANY, 'target': ANY, 'storyline': {'type': 'string'}, 'state': {'type': 'string', 'enum': ['草稿', '编写中', '待修改', '已完成']}, 'note': {'type': 'string'}, 'script': SCRIPT, 'lines': LINES, 'copy_of': {**ANY, 'description': '复制的事件，另写要改的设置'}, 'replace': {**MAP, 'description': '复制时替换的文字'}, 'split_at': {**ANY, 'description': '这句（编号或文字）起的对话移入本事件'}}}}}, ['mod', 'events'], False),
    tool('add_lines', '添加或移动对话', '在事件末尾、某句之后（after）或之前（before）添加对话。写 move 时不写 lines，把已有的句子（编号数组，或 {"from","to"} 一段）连同演出、选项与效果移到那里或另一事件，等它们的条件随之更新。', {'mod': MOD, 'event': ANY, 'after': {'type': 'integer'}, 'before': {'type': 'integer'}, 'script': SAME_SCRIPT, 'lines': SAME_LINES, 'move': {}}, ['mod'], False),
    tool('edit_line', '修改对话', '修改一句，写法与 lines 相同，只写要改的部分，写“无”取消。expect 写这句现在的文字，可避免改错。next 改接到哪句（可写 结束，男女不同写 {"男":编号,"女":编号}）；check 在这句说完后判断，成立到 next，否则到 next_if_failed；只让这句在条件成立时出现写 condition；gender 只改该性别主角看到的这句。time_limit 可写 {"seconds":8,"choose":到时自动选的选项}。talk_id 写选项编号可改选项文字。', {'mod': MOD, 'talk_id': {'type': 'integer'}, 'expect': {'type': 'string'}, 'text': {'type': 'string'}, 'speaker': {}, 'displayName': {'type': 'string'}, 'enter': {'type': 'string'}, 'expression': ANY, 'cast': MAP, 'expressions': MAP, 'outfit': MAP, 'exit': {}, 'actions': {}, 'highlights': {}, 'background': ANY, 'cg': ANY, 'screen': {}, 'music': ANY, 'sound': {}, 'paper': {}, 'effect': {}, 'condition': {}, 'gender': {'type': 'string'}, 'time_limit': {}, 'max_options': {'type': 'integer'}, 'next': {}, 'check': {}, 'next_if_failed': {}}, ['mod', 'talk_id'], False),
    tool('set_options', '设置选项', '设置一句之后的选项，写法与 lines 中的 options 相同。已有的选项写 id 与要改的内容，没有列出的保持不变，删去写 "remove":true，调整先后时全部列出。rejoin_to 为所列分支说完后接到的一句，写 talk_id 自己为回来再选，默认是现在汇合的一句。', {'mod': MOD, 'talk_id': {'type': 'integer'}, 'options': {'type': 'array', 'items': {'type': 'object'}}, 'rejoin_to': {'type': 'integer'}}, ['mod', 'talk_id', 'options'], False),
    tool('suggest_staging', '编排演出', '按原版习惯编排登场、站位、此人真正有的表情、动作与退场，补上开场背景，已有的演出不变。情绪由助手逐句判断，写进 feelings。event 可为数组。逐句导演、改动已有的演出写 orders，直接写入并返回改后的样子。', {'mod': MOD, 'event': {'type': [*ANY['type'], 'array']}, 'draft': {**MAP, 'description': '尚未写入的事件，同 create_events 的一项，句中可加 feeling'}, 'feelings': {**MAP, 'description': '{"句编号":"情绪"或{"人物":"情绪"}}：' + '、'.join(craft.FEELINGS)}, 'apply': {'type': 'boolean', 'description': '直接写入'}, 'replace': {'type': 'boolean', 'description': '替换这些句子已有的表情'}, 'orders': {'type': 'array', 'items': {'type': 'string'}, 'description': '["[16] 主角 站到 麦彦华 右侧"]：play_event 给出的句号或对话编号、人物、指令，写法见专题“演出”'}}, ['mod'], False),
    tool('score_event', '按原版规律配乐', '写完一个事件后配乐：把全事件按气氛分段，工具依原版规律决定是否配乐、起点与曲目并写入。已有的音乐不变。', {'mod': MOD, 'event': ANY, 'beats': {'type': 'array', 'items': MAP, 'description': '按阅读顺序分段，各分支分别写：[{"from":首句编号或文字,"mood":,"scene":,"strength":1–5,"music":可指定曲目}]，mood、scene 各写一至两个，即剧本【气氛】的情绪与场面，见专题“剧本格式”。strength：4 激烈，5 死亡、决裂、定情'}, 'replace': {'type': 'boolean', 'description': '作者要求重配'}, 'always': {'type': 'boolean', 'description': '作者要求必须配乐'}}, ['mod', 'event', 'beats'], False),
    tool('set_music', '设置背景音乐', '从 line_ids 的句子起播放，直到下一首开始或剧情结束，各分支换曲时写上每支的起点；列出连续的一段时只在这段播放。不写 music 为取消。music 写“恢复平时音乐”、line_ids 写结尾句时，剧情结束即换回平时音乐。已有的音乐仅在作者要求或刚由你设置时以 replace=true 改动。', {'mod': MOD, 'line_ids': {'type': 'array', 'items': {'type': 'integer'}}, 'music': ANY, 'loop': {'type': 'boolean'}, 'volume': {'type': 'number'}, 'replace': {'type': 'boolean'}}, ['mod', 'line_ids'], False),
    tool('update_event', '修改事件设置', '修改事件，写法与 create_events 相同，只写要改的部分。after、not_after、after_option、after_line 替换原有的同类前置，“无”为清除；time 只替换时间，非寒暑假保留；favor 只改好感要求；condition 替换全部条件，增减几条用 add_condition、remove_condition。merge 把另一个事件的对话原样接在本事件末尾，两个合为一个。', {'mod': MOD, 'event': ANY, 'title': {'type': 'string'}, 'when': {'type': 'string'}, 'who': {}, 'place': {}, 'time': {}, 'after': {}, 'not_after': {}, 'after_option': {}, 'after_line': {}, 'exclude': {}, 'then': {}, 'favor': {}, 'gender': {'type': 'string'}, 'condition': ROWS, 'add_condition': ROWS, 'remove_condition': ROWS, 'chance': {'type': 'number'}, 'times': {}, 'action': {}, 'item': {}, 'state_id': {}, 'target': {}, 'merge': {}, 'storyline': {'type': 'string'}, 'state': {'type': 'string'}, 'note': {'type': 'string'}}, ['mod', 'event'], False),
    tool('adopt_original', '修改原版事件', '把原版事件放进模组以便修改，原有的引用不受影响。off=true 使它不再出现；已重写成自己的事件时写 instead，等它的原版剧情改等该事件。', {'mod': MOD, 'event_id': ANY, 'off': {'type': 'boolean'}, 'instead': {}}, ['mod', 'event_id'], False),
    tool('order_events', '排列触发顺序', '让事件按给出的先后依次触发：每个的前置改为上一个，彼此间原有的前置去掉，剧情线中的排列随之调整。fit=true 时年级与好感要求也一起理顺，写明日期的事件不动；也可单独写 {"event","time","favor"}。', {'mod': MOD, 'events': {'type': 'array', 'items': {}}, 'fit': {'type': 'boolean'}}, ['mod', 'events'], False),
    tool('batch_edit', '批量修改', '一次改遍全模组。replace {原词: 新词} 替换所有能看到的文字，keep 写不应改动的说法；swap 换人、换地点、换背景、合并重复的人物：{"person":{原来的: 换成的}}，另有 place、background、music、item、cg、action、state；amounts 调整剧情给的数值：{"好感":{"max":5},"心情":"-50%"}，只改加的；shift_years 把剧情线的时间、相关短信与台词中的年份移动几年。范围写 storyline、events、records {表: [编号]}，since 为某事件之后。先返回改动供核对，加 apply=true 才写入。', {'mod': MOD, 'replace': MAP, 'swap': MAP, 'amounts': MAP, 'shift_years': {'type': 'integer'}, 'keep': {'type': 'array', 'items': {'type': 'string'}}, 'storyline': {'type': 'string'}, 'events': {'type': 'array', 'items': ANY}, 'records': MAP, 'since': ANY, 'texts': {'type': 'boolean'}, 'apply': {'type': 'boolean'}}, ['mod'], False),
    tool('organize_events', '整理剧情线', '新建、调整、改名、删除剧情线，标记事件的状态与备注。events 中的事件会加入该剧情线；only=true 只保留这些事件；remove=true 删除剧情线，事件保留。', {'mod': MOD, 'storylines': {'type': 'array', 'items': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'events': {'type': 'array', 'items': ANY}, 'only': {'type': 'boolean'}, 'note': {'type': 'string'}, 'add_note': {'type': 'string'}, 'rename': {'type': 'string'}, 'color': {'type': 'string'}, 'remove': {'type': 'boolean'}}, 'required': ['name']}}, 'events': {'type': 'object', 'description': '{事件: {"state": "已完成", "note": 替换备注, "add_note": 补写}}'}, 'order': {'type': 'array', 'items': {'type': 'string'}}}, ['mod'], False),
    tool('save_records', '保存配置', '一次新建或修改多张表的记录：物品、商店、目标、行动、新闻、结局、小游戏等，字段见 describe_table。新建时键写 "new:代号"，编号自动分配，其他记录可用代号或名称引用。修改时键写编号或名称，只写要改的字段，数值可写 "+20%"；键写 "*" 一次改多条，见专题“其他内容”。', {'mod': MOD, 'set': {'type': 'object', 'description': '{"ItemCfg": {"new:伞": {"name": "透明雨伞"}}}'}}, ['mod', 'set'], False),
    tool('save_person', '设置人物', '新建或修改人物，只写要改的部分，特质与小游戏写“无”取消。', {'mod': MOD, 'person': {**ANY, 'description': '修改已有人物时写名称或编号'}, 'name': {'type': 'string'}, 'gender': {'type': 'string', 'enum': ['男', '女']}, 'social': {'type': 'string', 'enum': ['不可社交', '可社交', '仅男主角', '仅女主角']}, 'introduction': {'type': 'string'}, 'nickname': {'type': 'string', 'description': '平时的称呼'}, 'love_nickname': {'type': 'string'}, 'birthday': {'type': ['array', 'string'], 'description': '[1995,6,21]'}, 'telephone': {'type': 'string'}, 'grow_like': {**ANY, 'description': '成长数值参照的原版人物'}, 'start': {'type': 'array', 'items': {'type': 'number'}, 'description': '初始智力、情商、体魄'}, 'personality': {'type': ['object', 'array'], 'description': '{"外向":10,"理性":8}'}, 'gifts': {'type': 'object', 'description': '{"学习用品":"最爱","零食":"不喜欢"}'}, 'speciality': {**ANY, 'description': '挚友时生效的特质'}, 'trait': {**ANY, 'description': '至交时获得的特质'}, 'focus': {**ANY, 'description': '欣赏的属性'}, 'minigame': {**ANY, 'description': '共同游玩的小游戏'}, 'space': {'type': 'object', 'description': '{"nickname","signature","hometown","school","job","bgm"}'}, 'outfits': {'type': ['object', 'array'], 'description': '{"0":"便服","1":"校服","2":"剧情中穿的礼服"}'}, 'portraits': {'type': 'array', 'items': {'type': 'object'}, 'description': '[{"file","expression","outfit","stage":"小学|中学"}]'}}, ['mod'], False),
    tool('save_messages', '编写短信', '一段手机短信。messages 依次为对方的短信（文字或 {"text","effect"}）与主角的回复 {"replies":[{"text","option":按钮文字,"effect","then":[…]}]}（最多三个）。对方的第一条之后须是主角的回复，否则后面的不会出现。已有的一段写 root：添加内容用 add，只改条件时只写 condition；写 messages 为整段重写，未提到的按钮与效果保留。', {'mod': MOD, 'sender': ANY, 'messages': {'type': 'array', 'items': {}}, 'condition': ROWS, 'root': {**ANY, 'description': '已有短信首条的编号'}, 'add': {'type': 'array', 'items': {'type': 'object'}, 'description': '[{"after":某条短信的文字或编号,"messages":[…]}]'}}, ['mod'], False),
    tool('save_post', '编写企鹅动态', '企鹅空间动态，写 title 则为日志。comments：[{"by","text","after":秒,"effect","replies":[…]}]，by 为主角的由玩家选择。已有动态写 post，只写要改的部分：add_comments 添加评论，另写 "to":某条评论 时为回复；comments 为全部重写。', {'mod': MOD, 'by': ANY, 'text': {'type': 'string'}, 'title': {'type': 'string'}, 'pictures': {'type': 'array', 'items': {'type': 'string'}}, 'likes': {'type': 'array', 'items': ANY}, 'comments': {'type': 'array', 'items': {'type': 'object'}}, 'add_comments': {'type': 'array', 'items': {'type': 'object'}}, 'condition': ROWS, 'post': ANY, 'views': {'type': 'integer'}}, ['mod'], False),
    tool('create_external_dialogue', '编写事件外对话', '不属于事件的对话，写完即绑定播放位置。uses：送礼 {"kind":"gift","npc","item","giftMode":0 收下|1 退回}，闲聊 {"kind":"interact","npc","text":进度文字,"map":地点,"cond":条件}，其余种类见 list_assets(kind="dialogue_uses")。', {'mod': MOD, 'name': {'type': 'string'}, 'script': SAME_SCRIPT, 'lines': SAME_LINES, 'uses': {'type': 'array', 'items': {'type': 'object'}}}, ['mod', 'name'], False),
    tool('create_switch', '新建条件开关', '记录剧情走向的开关。写 switch 时为已有开关改名。', {'mod': MOD, 'name': {'type': 'string'}, 'switch': ANY, 'note': {'type': 'string'}}, ['mod', 'name'], False),
    tool('import_assets', '导入素材', '把本机的图片、声音放进模组并填到对应位置。as：icon 为物品图标，自动去底描边，封面等整张图用 picture；portrait 仅用于作者自备的成品立绘，自动去底，配 person、expression、outfit、stage。into 填到某个字段，如 {"table":"ItemCfg","id":123,"field":"icon"}。', {'mod': MOD, 'items': {'type': 'array', 'items': {'type': 'object', 'required': ['file', 'as'], 'properties': {'file': {'type': 'string', 'description': '本机完整路径'}, 'as': {'type': 'string', 'enum': ['background', 'cg', 'icon', 'action_icon', 'avatar', 'picture', 'music', 'sound', 'ambient', 'portrait', 'video']}, 'name': {'type': 'string'}, 'person': ANY, 'expression': ANY, 'outfit': ANY, 'stage': {'type': 'string', 'enum': ['小学', '中学']}, 'gender': {'type': 'string', 'enum': ['男', '女']}, 'cut_out': {'type': 'boolean'}, 'into': {'type': 'object'}}}}}, ['mod', 'items'], False),
    tool('create_mod', '新建模组', '新建空白模组，或写 copy_from 复制已有模组。', {'name': {'type': 'string'}, 'copy_from': {'type': 'string'}}, ['name'], False),
    tool('backup_mod', '备份模组', '完整备份模组。', {'mod': MOD}, ['mod'], False),

    tool('delete_lines', '删除对话', '删除对话并接好前后，上面的登场与效果由相邻的句子接过。需要用户同意。', {'mod': MOD, 'talk_ids': {'type': 'array', 'items': {'type': 'integer'}}}, ['mod', 'talk_ids'], False, True),
    tool('delete_event', '删除事件', '删除本模组的事件及只属于它的对话，等它的事件改等它的前一个；修改过的原版事件会恢复原版。需要用户同意。', {'mod': MOD, 'event_id': ANY}, ['mod', 'event_id'], False, True),
    tool('delete_records', '删除配置', '删除配置记录，写编号或名称，如 {"ItemCfg": [1200001]}。原版记录的修改会恢复原版。删除使用中的开关（ToggleCfg）时写 switch_as，各处按一直开启或关闭改好，不会再出现的内容一并删除。需要用户同意。', {'mod': MOD, 'remove': {'type': 'object'}, 'switch_as': {'type': 'string', 'enum': ['开启', '关闭']}}, ['mod', 'remove'], False, True),
    tool('json_file', '读写 JSON 文件', '其他工具做不到时使用。写 path 与 set 只改几个字段，如 path="TalkCfg"、set={"编号": {字段: 值}}；repair=true 自动修复格式错误，写 path 与 replace={"原文片段": "新片段"} 改原文的一处。不写 path 列出文件；只写 path 读取，长文件用 start 分段；写 text 与 confirm_overwrite=true 整体替换。', {'mod': MOD, 'path': {'type': 'string'}, 'set': MAP, 'repair': {'type': 'boolean'}, 'replace': MAP, 'start': {'type': 'integer'}, 'text': {'type': 'string'}, 'confirm_overwrite': {'type': 'boolean'}}, ['mod'], False, True),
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
    if value in ('无', 'none') and 'string' not in kinds and {'array', 'object'} & set(kinds):  # “无” takes away whatever it is
        return [] if 'array' in kinds else {}
    if kinds and not any(_is(value, k) for k in kinds):
        found = next((f for f in (_turned(value, k, schema) for k in kinds) if f is not None), None)
        if found is None:
            raise AgentError(f'参数 {where} 应为{"或".join(KINDS[k] for k in kinds)}：{json.dumps(value, ensure_ascii=False)[:80]}。' + (schema.get('description') or ''), code='bad_argument')
        value = found
    if schema.get('enum') and value not in schema['enum']:
        single = lambda v: str(v).strip().casefold().rstrip('s')
        value = next((v for v in schema['enum'] if single(v) == single(value)), value)  # background for backgrounds
    if schema.get('enum') and value not in schema['enum']:
        close = difflib.get_close_matches(str(value), schema['enum'], 3, .3)
        raise AgentError(f'参数 {where}“{value}”无效。' + (f'是否应为：{"、".join(close)}？' if close else '') + f'可用：{"、".join(schema["enum"])}。', code='bad_argument')
    if isinstance(value, dict):
        known = schema.get('properties') or {}
        return {k: arrange(v, known.get(k, {}), f'{where}.{k}', empties) for k, v in value.items() if v is not None or empties}
    if isinstance(value, list) and value and (schema.get('items') or {}).get('type') == 'array' and not any(isinstance(v, (list, dict)) for v in value) and (not isinstance(value[0], str) or value[0].strip().lstrip('-').isdigit()):
        value = [value]  # one condition by itself: [3, 1, "天台"]
    return [arrange(v, schema.get('items') or {}, f'{where}[{n}]', empties) for n, v in enumerate(value)] if isinstance(value, list) else value


def loose(value):
    """A list or an object that was sent as text, for a parameter that takes several forms."""
    try:
        found = json.loads(value) if isinstance(value, str) and value.strip()[:1] in ('[', '{') else None
    except ValueError:
        found = None
    return found if isinstance(found, (list, dict)) else value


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
    if kind == 'array' and isinstance(value, str) and value.strip()[:1] not in ('', '[', '{') and (schema.get('items') or {}).get('type') == 'array':  # one condition in words
        return [[value]]
    return None


NEXT = '用 review_event 核对并通读全文。不足 8 句的事件没有自动编排演出，需要时逐句判断情绪，用 suggest_staging 写入。'
READ = '以第一次玩到的玩家的眼光把 script 从头读一遍，沿着每个选项各走一次：每句回应上一句；提到的人、物、约定、往事在前面出现过；时间、地点、天气、手里的东西前后一致；汇合后的头几句对每一种选择都说得通；口吻与称呼合乎人物。能够分派子任务时，交给一个没有看过本次对话的子任务来读。要改的句子一次提交：'


class Handler:
    told = None  # the parts of the handbook an AI program has been given in this conversation; None where nobody has to be taught

    def __init__(self, options):
        self.options, self.studio, self.held = options, None, {}  # what was turned back last, by tool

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
        import assistant_rules
        if name == 'read_guide':  # needs no mod data
            found = assistant_rules.topic(a.get('topic'))
            if self.told is not None and found.get('topic'):
                self.told.update(assistant_rules.ready() if found['topic'] == assistant_rules.READY else [found['topic']])
            return found
        if self.told is not None:
            return self.guided(name, a)
        return self.carry_out(name, a)

    def guided(self, name, a):
        """Outside the editor nobody hands over what has to be known: it comes with the first call that would write such a thing, which
        then has to be made again. Reading an event names the topic."""
        import assistant_rules
        import studio_agent
        handbook = assistant_rules.first_time(self.told, name, a, self.get_studio())
        if handbook:
            raise studio_agent.AgentError('尚未写入。请先按以下要点核对并修改，再次提交同一操作（只送达一次）。\n\n' + handbook, code='read_first')
        run = lambda: self.carry_out(name, a)
        found = (persistent(run) if name in ONE_SAVE else run)()
        if name == 'get_event' and '剧情规则' not in self.told:
            found = {**found, 'guide': f'写剧情前读 read_guide(topic="{assistant_rules.READY}")；这类演出的写法见专题“演出”。'}
        if name == 'review_event':
            found, events = {**found, **(self.script(a) if a.get('event') not in (None, '') else {})}, [e['id'] for e in found['events']]
            more = self.draft(a['mod'], events) + ('' if found.get('problems') else self.ahead(a['mod'], events))
            return {**found, 'next': more} if more else found
        if name == 'create_events' and found.get('events'):
            self.held.setdefault('drafts', []).extend(made['id'] for made, e in zip(found['events'], a['events']) if len(made.get('lineIds') or ()) >= 12 and e.get('state') != '草稿' and e.get('staging') != 'manual')
            return {**found, 'next': (found.get('next') or NEXT) + self.ahead(a['mod'], [e['id'] for e in found['events']])}
        if name == 'suggest_staging' and a.get('orders') and (more := self.ahead(a['mod'], [self.get_studio()._event_id(self.get_studio()._load(a['mod'])[1], a['event'])])):
            found['_content'][0]['text'] += '\n' + more
        return found

    def draft(self, mod, events):
        """In one sentence, which of these events this conversation has written and nobody has looked at yet: their staging goes by single words."""
        left = [e for e in self.held.get('drafts', ()) if e in events]
        if not left:
            return ''
        s = self.get_studio()
        project, doc = s._load(mod)
        return f'“{(doc["events"].get(str(left[0])) or {}).get("title")}”{f"等 {len(left)} 个事件" if len(left) > 1 else ""}的演出还是初稿，文字定稿后{"逐个" if len(left) > 1 else ""}看着画面导演：play_event {json.dumps({"mod": project.get("name") or mod, "event": left[0], "pictures": True}, ensure_ascii=False)}（模型不能看图时不写 pictures）。'

    def ahead(self, mod, events):
        """In one sentence, where the outline these events were written from goes on: a program outside writes its chapters one after the other."""
        import studio_outline
        s = self.get_studio()
        project, doc = s._load(mod)
        for key, row in studio_outline.rows(s, project['id']).items():
            left = sum(not studio_outline.voiced(doc, e) and not e.get('original') for e in row['events'])
            if row['state'] == studio_outline.AGREED and left and any(studio_outline.written(doc, e) in events for e in row['events']):
                return f'大纲《{row["title"]}》还有 {left} 章没写，之后用 get_outline {json.dumps({"mod": project.get("name") or mod, "outline": int(key)}, ensure_ascii=False)} 取下一章的资料，接着写。只要求写到这里时不必继续。'
        return ''

    def script(self, a):
        """The text of an event as it is played, each line with its number, for a program that is to read it through: once for every version of the text."""
        s = self.get_studio()
        project, doc = s._load(a['mod'])
        event = s._event_id(doc, a['event'])
        if not s._own(doc, 'events', event) or len(s._chain(doc, event)) < 8:
            return {}
        text, numbers = studio_script.told(s, doc, event)
        mark = f'读 {event} {uuid.uuid5(uuid.NAMESPACE_OID, text).hex[:12]}'
        if mark in self.told:
            return {}
        self.told.add(mark)
        call = {'mod': project.get('name') or a['mod'], 'events': [event], 'replace': {'原句': '……'}, 'apply': True}
        return {'script': '\n'.join(f'{n} {row}' if n else row for n, row in zip(numbers, text.split('\n'))), 'readThrough': READ + f'batch_edit {json.dumps(call, ensure_ascii=False)}'}

    def finished(self, name, a, step=None, look=nullcontext):
        """create_events and add_lines with everything that needs no writer. The answer says in one sentence what was laid on, and otherwise only what is
        still wanted. `step` carries out one part that writes, `look`() is held while the mod is read once more."""
        import studio_craft
        import studio_finish
        s, mod, rest = self.get_studio(), a.get('mod'), {k: v for k, v in a.items() if k != 'mod'}
        done = studio_finish.create(s, mod, step=step, **rest) if name == 'create_events' else studio_finish.add(s, mod, step=step, **rest)
        left, stumbles, added = done.pop('left'), done.pop('stumbles'), done.get('lineIds') or ()
        events = [made['id'] for made, e in zip(done['events'], rest['events']) if e.get('state') != '草稿'] if name == 'create_events' else [done['eventId']] if len(added) > 2 and rest.get('move') is None and done.get('eventId') else []
        try:
            with look():
                project, doc = s._load(mod) if events else (None, None)
                return {**done, **(studio_craft.unfinished(s, project['id'], doc, events, rest.get('storyline'), added, left, stumbles) if events else {})}
        except Exception:  # everything is saved: whatever goes wrong while looking at it is no reason to say otherwise
            traceback.print_exc(file=sys.stderr)
            return done

    def handed(self, names):
        """These parts of the handbook have been given with an answer and need not come again."""
        if self.told is not None:
            self.told.update(names)

    def fresh(self, marks):
        """Those of these questions that have not been asked in this conversation; from now on they have. Without a conversation there is nobody to ask."""
        return [m for m in marks if m not in self.told and not self.told.add(m)] if self.told is not None else []

    def whose(self, a, given):
        """The person an event is about, by name: whom a gain is for that names nobody. `given`: the event, or the arguments with its number or a line of it."""
        import studio_agent
        import studio_outline
        s, who = self.get_studio(), given.get('who')
        try:
            project, doc = s._load(a.get('mod') or self.session.data['project'])
            if not who and given.get('key'):
                who = (studio_outline.meant(studio_outline.rows(s, project['id']), given, a.get('storyline')) or (0, {}))[1].get('who')
            if not who and (given.get('event') or given.get('talk_id')):
                who = doc['events'][str(s._event_id(doc, given['event']) if given.get('event') else int(given['talk_id']) // 1000)].get('npc')
            who = s._speaker(doc, who) if who else 0
            return s._person_name(doc, who) if who > 0 else ''
        except (studio_agent.AgentError, AttributeError, KeyError, TypeError, ValueError):  # whatever is wrong with the call is said where it is carried out
            return ''

    def card(self, found, query):
        """Somebody who was looked up comes with the card the handbook has of them: how they talk, what they call others, what they never do."""
        import assistant_rules
        named = [r for r in found['persons'] if r['name'] == str(query or '').strip() and '重复' not in str(r.get('note'))]
        hit = found['persons'][0] if len(found['persons']) == 1 else named[0] if len(named) == 1 else None
        who = assistant_rules.person(hit['name']) if hit and not hit['own'] else None
        if who:
            hit['card'] = assistant_rules.topic('人物 ' + who)['text']
            self.handed(['人物 ' + who])
        return found

    def carry_out(self, name, a):
        import studio_craft
        import studio_outline
        if name not in ('list_mods', 'create_mod', 'backup_mod', 'json_file'):
            self.prepare(self.get_studio())
        s, mod, rest = self.get_studio(), a.get('mod'), {k: v for k, v in a.items() if k != 'mod'}
        rest.update({k: max(low, min(rest[k], high)) for k, low, high in (('limit', 1, 400), ('offset', 0, 10**9), ('start', 0, 10**9)) if isinstance(rest.get(k), int)})  # save_person has a `start` of its own
        if name in studio_script.TAKES and name not in FINISHED:  # the moods of a script are for the music of a whole event
            import studio_finish
            rest = studio_finish.quiet(rest)
        return {
            'list_mods': lambda: s.mods(), 'mod_overview': lambda: s.overview(mod), 'find': lambda: s.find(mod, **rest), 'get_event': lambda: s.read_event(mod, rest.pop('event'), **rest),
            'list_persons': lambda: self.card(s.persons(mod, **rest), rest.get('query')), 'list_assets': lambda: s.assets(mod, **rest), 'list_commands': lambda: s.commands(mod, **rest), 'explain_commands': lambda: s.explain(mod, **rest),
            'describe_table': lambda: s.describe_table(mod, **rest), 'read_table': lambda: s.table(mod, rest['name'], rest.get('ids'), rest.get('query'), not rest.get('include_original'), rest.get('limit', 50)),
            'usages': lambda: s.usages(mod, rest['table'], rest['id']), 'list_switches': lambda: s.switches(mod, **rest), 'list_external_dialogues': lambda: s.external_dialogues(mod),
            'get_outline': lambda: studio_outline.get(s, mod, **rest, ahead=self.told is not None), 'save_outline': lambda: studio_outline.save(s, mod, {k: v for k, v in rest.items() if k not in ('outline', 'confirmed')}, rest.get('outline'), rest.get('confirmed') is True, self.told),
            'suggest_staging': lambda: self.staged(mod, rest), 'review_event': lambda: studio_craft.review(s, mod, **rest),
            'play_event': lambda: self.played(mod, **rest), 'check_mod': lambda: s.check(mod, **rest),
            'create_events': lambda: self.finished(name, a), 'add_lines': lambda: self.finished(name, a), 'edit_line': lambda: self.taken_off(rest, s.edit_line(mod, **rest)), 'set_options': lambda: s.set_options(mod, **rest),
            'score_event': lambda: s.score_event(mod, rest.pop('event'), rest.pop('beats'), **rest), 'set_music': lambda: s.set_music(mod, **rest), 'order_events': lambda: s.order_events(mod, **rest), 'update_event': lambda: s.update_event(mod, rest.pop('event'), self.fresh, **rest), 'adopt_original': lambda: s.adopt(mod, **rest), 'organize_events': lambda: s.organize(mod, **rest), 'batch_edit': lambda: s.batch_edit(mod, **rest),
            'save_records': lambda: s.save_records(mod, rest['set']), 'delete_records': lambda: s.delete_records(mod, **rest), 'save_person': lambda: s.save_person(mod, **rest), 'save_messages': lambda: s.save_messages(mod, **rest),
            'save_post': lambda: s.save_post(mod, **rest), 'create_external_dialogue': lambda: s.create_external_dialogue(mod, **rest), 'create_switch': lambda: s.new_switch(mod, **rest), 'import_assets': lambda: s.import_assets(mod, **rest),
            'create_mod': lambda: s.create_mod(**rest), 'backup_mod': lambda: s.backup(mod), 'delete_lines': lambda: s.delete_lines(mod, **rest), 'delete_event': lambda: s.delete_event(mod, **rest), 'json_file': lambda: s.json_file(mod, **rest),
        }[name]()

    def played(self, mod, event, choices=None, gender=None, pictures=False):
        """play_event: one way through an event in words, or all of it as a storyboard for whoever can see and is to direct."""
        import studio_stage
        s = self.get_studio()
        if pictures is not True:
            return studio_stage.rehearsal(s, mod, event, choices, gender)
        self.held['sees'] = True
        self.looked(mod, event)
        self.handed(['演出 要点'])
        return shown(studio_stage.storyboard(s, mod, event, lambda: self.told is None or '演出' not in self.told and bool(self.fresh(['导演'])), gender, self.held.setdefault('boards', {})))  # the whole topic holds the rules as well

    def staged(self, mod, a):
        """suggest_staging: by the habits of the original, or by the orders of whoever has seen the storyboard. Pictures go only to a model that has asked for some before: others may not be able to take them."""
        import studio_craft
        if a.get('orders') in (None, [], ''):
            return studio_craft.suggest(self.get_studio(), mod, **{k: v for k, v in a.items() if k != 'orders'}, keep=self.taken_off())
        if beside := [k for k in ('draft', 'feelings', 'replace') if a.get(k)]:
            import studio_agent
            raise studio_agent.AgentError(f'没有写入。orders 单独提交，不与 {"、".join(beside)} 写在一起。')
        done = studio_craft.directed(self.get_studio(), mod, a.get('event'), a['orders'], a.get('apply'), bool(self.held.get('sees')), self.held.setdefault('boards', {}))
        self.looked(mod, a['event'])
        return shown(done)

    def looked(self, mod, event):
        """Somebody has gone over the staging of this event, or is about to."""
        if self.held.get('drafts'):
            s = self.get_studio()
            event = s._event_id(s._load(mod)[1], event)
            self.held['drafts'] = [e for e in self.held['drafts'] if e != event]

    def taken_off(self, given=None, done=None):
        """{line: what this conversation has taken off it with edit_line}, so that the next suggest_staging does not put it back."""
        lines, nothing = self.held.setdefault('taken off', {}), (None, '', 0, False, '无', 'none', [], {})
        for field, kind in (('enter', 'enter'), ('cast', 'enter'), ('exit', 'leave'), ('expression', 'face'), ('expressions', 'face'), ('actions', 'move')) if given and str(given.get('talk_id')).isdigit() else ():
            if field in given:
                value, mine = given[field], lines.setdefault(int(given['talk_id']), set())
                (mine.add if value in nothing or isinstance(value, dict) and any(v in nothing for v in value.values()) else mine.discard)(kind)
        return lines if given is None else done

    @staticmethod
    def explain(error):
        import studio_agent
        if '不是有效 JSON' in str(getattr(error, 'message', '')):  # the advice of the editor's window helps nobody here
            told = re.sub('；另有 \\d+ 处缺少逗号可在「JSON 编码」窗口一键修复', '', error.message).replace('请先修复该文件：', '')
            return {'error': told + '。文件中的内容还在，只是暂时无法读取。请先用 json_file 写 repair=true 自动修复。', 'code': 'damaged_file'}
        if isinstance(error, studio_agent.AgentError):
            return {'error': error.message, 'code': error.code, **({'cause': error.cause} if error.cause else {}), **({'warnings': error.warnings} if error.warnings else {})}
        if getattr(error, 'message', None) and getattr(error, 'status', None):  # the editor's own refusals
            return {'error': error.message, 'code': getattr(error, 'code', 'error')}
        wording.keep(error, 'AI 工具')
        if isinstance(error, OSError):
            return {'error': f'文件正被其他程序占用，或所在磁盘无法读写：{Path(str(error.filename or "")).name or wording.why(error)}。请稍后再试。', 'code': 'file_busy'}
        traceback.print_exc(file=sys.stderr)
        return {'error': f'操作未完成：{wording.why(error)}。', 'code': 'internal', 'cause': f'{type(error).__name__}: {error}'}  # the window shows the first only, the AI needs the last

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
            if name in LONG and 'retry' in arguments:
                try:
                    arguments = retried(self.held.get(name), arguments.pop('retry'), arguments)
                except ValueError as error:
                    return {'content': [{'type': 'text', 'text': wording.told(error)}], 'isError': True}
            if 'mod' not in schema['properties']:  # almost every other tool asks for it
                arguments.pop('mod', None)
            for meant, written in (('event_id', 'event'), ('event', 'event_id'), ('condition', 'cond')):  # two tools call it event_id, all others event; the tables of the game say cond
                if meant in schema['properties'] and written not in schema['properties'] and written in arguments:
                    arguments.setdefault(meant, arguments.pop(written))
            missing, wrong = [k for k in schema.get('required', []) if arguments.get(k) in (None, '')], [k for k in arguments if k not in schema['properties']]
            if missing or wrong:
                text = (f'缺少参数：{"、".join(missing)}。' if missing else '') + (f'没有参数 {"、".join(wrong)}。' if wrong else '') + f'可用参数：{"、".join(schema["properties"])}。' + ('限时写在 edit_line 的 time_limit 中。' if name == 'set_options' and 'time_limit' in wrong else '写入前会自动备份，可直接提交；只看演出时用 suggest_staging 的 draft。' if 'dry_run' in wrong else '')
                return {'content': [{'type': 'text', 'text': text}], 'isError': True}
            sent = arguments
            try:
                studio_script.filled(arguments, self.fresh)
                if name in studio_script.TAKES:
                    arguments = studio_script.taken(arguments, lambda given, a=arguments: self.whose(a, given), self.fresh)
                elif name in ('save_outline', 'propose'):  # a list that came as one text, an option as a sentence
                    import studio_outline
                    arguments = studio_outline.worded(arguments)
                result = self.call(name, {k: arrange(v if schema['properties'][k] else loose(v), schema['properties'][k], k, name in ('save_records', 'save_outline', 'propose', 'json_file')) for k, v in arguments.items()})
                self.held.pop(name, None)
                if isinstance(result, dict) and '_content' in result:  # pictures travel as pictures
                    return {'content': result['_content'], 'isError': False}
                return {'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}],
                        'structuredContent': result if isinstance(result, dict) else {'items': result}, 'isError': False}
            except Exception as error:  # report, never crash the session
                payload = self.explain(error)
                if name in LONG and payload.get('code') != 'exists' and len(json.dumps(sent, ensure_ascii=False)) > 500:  # a chapter is not written twice over one word
                    self.held[name] = sent
                    if '写足' not in payload['error']:  # what is too short has to be written anew
                        payload['retry'] = RETRY
                return {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}], 'structuredContent': payload, 'isError': True}
        raise JsonRpcError(-32601, f'不支持的方法：{method}')


FINISHED = {'create_events', 'add_lines'}  # these stage what they have written
ONE_SAVE = {'add_lines', 'edit_line', 'set_options', 'delete_lines', 'update_event', 'order_events', 'set_music', 'suggest_staging', 'save_records', 'save_messages', 'save_post'}


LONG = {'create_events', 'add_lines', 'create_external_dialogue', 'save_messages', 'save_outline', 'propose', 'save_records', 'save_post', 'set_options'}  # calls that may hold pages of text
RETRY = '不必重发全文：再次调用本工具时只写 retry={"原文片段": "改为"}，其余沿用这次提交的内容，另写的参数替换原来的；内容不需要改时写 retry={}。'


def retried(held, changes, more):
    """What was sent before and turned back, with a few words changed."""
    if held is None:
        raise ValueError('没有可以沿用的内容（上次提交已经写入，或尚未提交过）。请提交完整内容。')
    changes = json.loads(changes) if isinstance(changes, str) and changes.strip()[:1] == '{' else changes
    text, lost = json.dumps(held, ensure_ascii=False), []
    for old, new in (changes.items() if isinstance(changes, dict) else ()):
        was = json.dumps(old, ensure_ascii=False)[1:-1]  # as it stands between quotation marks: a line break is written \n there
        if was in text:
            text = text.replace(was, json.dumps(new, ensure_ascii=False)[1:-1] if isinstance(new, str) else json.dumps(new, ensure_ascii=False))
        elif old in text and isinstance(new, str):  # a piece of the arguments themselves
            text = text.replace(old, new)
        else:
            lost.append(old)
    if lost:
        raise ValueError(f'上次提交的内容中找不到“{lost[0][:60]}”，没有重新提交。请照抄原文片段，或提交完整内容。')
    try:
        return {**json.loads(text), **{k: v for k, v in more.items() if v not in ('', [], {})}}
    except ValueError:
        raise ValueError('替换后内容不完整，没有重新提交。retry 只替换文字片段，改动结构时请提交完整内容。') from None


def shown(found):
    """An answer of words and sheets as MCP carries it. The pictures are only ever in memory here."""
    import base64
    return {'_content': [{'type': 'text', 'text': found['text']}, *({'type': 'image', 'data': base64.b64encode(page).decode(), 'mimeType': 'image/jpeg'} for page in found['pages'])]}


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
        self.assistant, self.session, self.options, self.held, self.length = assistant, session, None, session.held, ('', False)

    def handed(self, names):
        self.fresh(names)

    def fresh(self, marks):
        import assistant_rules
        return assistant_rules._fresh(self.session, marks)

    def get_studio(self):
        import studio_author
        author = studio_author.Author.around(self.assistant.server.store)
        author.wish, author.enough = self.length  # what the author has said about how long it is to be, and whether nobody may be asked for more lines
        return author

    def prepare(self, studio):
        pass  # the editor has done it, or says itself what is missing

    def tools(self):
        return tools_for(self.assistant, self.session)

    def handle(self, message):
        """Everything the assistant in the editor reads: one tool has another name for it, and the topic that belongs to what it looks at comes along."""
        answer = super().handle(message)
        if message.get('method') != 'tools/call':
            return answer
        import assistant_rules
        name, back = message['params']['name'], getattr(self.session, 'kept', None)
        if name == 'propose' and back:  # an outline that went back: a few words can be changed in what was sent
            self.held[name] = back['sent']
        return assistant_rules.read(self.session, name, message['params'].get('arguments') or {}, answer)

    def call(self, name, a):
        import assistant_rules
        import assistant_story
        import assistant_tools
        self.length = assistant_story.length(self.session, name, a)
        project = self.session.data['project']
        if project and 'mod' in next((t for t in self.tools() if t['name'] == name), {'inputSchema': {'properties': {}}})['inputSchema']['properties']:
            a = {**a, 'mod': project if a.get('mod') in (None, '', self.session.data['projectName']) else a['mod']}
        extra = assistant_tools.find(name)
        spec = next((t for t in self.tools() if t['name'] == name), None)
        writes = spec and not spec['annotations']['readOnlyHint'] and not (name == 'json_file' and all(a.get(k) in (None, False) for k in ('text', 'set', 'repair', 'replace')) or name in ('batch_edit', 'suggest_staging') and a.get('apply') is not True and not (a.get('orders') and a.get('apply') is not False))
        if writes and project and a.get('mod', project) != project:
            import studio_agent
            other = self.get_studio()._project(a['mod'])
            if other['id'] != project:
                raise studio_agent.AgentError(f"只能修改作者当前打开的模组“{self.session.data['projectName']}”。“{other.get('name')}”可以查看，不能修改；需要修改时请作者先打开它。", code='not_allowed')
            a = {**a, 'mod': project}
        if name == 'generate_image':
            import studio_agent
            handbook = assistant_rules.before_drawing(self.session, a)
            if handbook:
                raise studio_agent.AgentError('尚未生成。请先按以下画风资料核对提示词，再次提交（资料只送达一次）。\n\n' + handbook, code='read_first')
        if writes:
            import studio_agent
            wait = assistant_story.gate(self, name, a)
            if wait:
                raise studio_agent.AgentError(wait, code='not_agreed')
            handbook = assistant_rules.before_writing(self.session, name, a, self.get_studio())
            if handbook:
                raise studio_agent.AgentError('尚未写入。请先按以下资料核对并修改，再次提交同一操作（资料只送达一次）。\n\n' + handbook, code='read_first')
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
            done = self.finished(name, a, self.steps(spec), lambda: self.assistant.server.location_lock) if name in FINISHED else self.assistant.carry_out(self.session, spec, run, free)
            if name == 'create_events' and isinstance(done, dict) and done.get('events'):  # a reminder where it is needed, instead of a rule in every message
                self.session.wrote += [made['id'] for made, e in zip(done['events'], a['events']) if e.get('state') != '草稿']
                done = {**done, 'next': done.get('next') or NEXT}
            if name == 'edit_line' and 'text' in a and shown.get(str(a.get('talk_id'))) == a.get('seen'):  # no record of what was written: the words that were given
                shown[str(a.get('talk_id'))] = str(a['text'])
            return done
        with nullcontext() if free else self.assistant.server.location_lock:
            found = run()
        if name == 'get_event' and project and a.get('mod') == project:
            shown.update((str(tid), text) for tid, text in lines_in(found))
        if name == 'get_outline' and found.get('events') and project:
            import studio_outline
            assistant_story.seen(self.session, found['id'], studio_outline.rows(self.get_studio(), project)[str(found['id'])])
        return found


    def steps(self, spec):
        """How create_events and add_lines are carried out here: first the call itself, then each staging as an operation of its own in the conversation,
        all in the record of this answer. In between the editor is free."""
        first, staging = iter([spec]), next(t for t in TOOLS if t['name'] == 'suggest_staging')

        def step(run):
            now, ident = next(first, None), uuid.uuid4().hex
            if now:
                return self.assistant.carry_out(self.session, now, persistent(run) if now['name'] in ONE_SAVE else run, False)
            tell = lambda status, result='': self.assistant._emit(self.session, {'t': 'tool', 'id': ident, 'name': staging['name'], 'ours': True, 'title': staging['title'], 'status': status, 'result': result,
                                                                                 'input': {'event': getattr(run, 'event', None), 'apply': True}})
            tell('run')
            try:
                done = self.assistant.carry_out(self.session, staging, persistent(run), False, own=True)  # what this very answer has written may be moved without asking
            except BaseException as error:
                tell('bad', str(getattr(error, 'message', '')))
                raise
            tell('ok')
            return done
        return step


def tools_for(assistant, session):
    """The assistant's list: everything here plus what only makes sense inside the editor."""
    import assistant_tools
    out = []
    for t in TOOLS:
        if t['name'] == 'save_outline':  # in the editor an outline is shown to the author before it counts: propose
            continue
        properties = t['inputSchema']['properties']
        if t['name'] == 'play_event':  # what an assistant in here is shown stays in the files of the tool that runs it: there the director looks, in a conversation nobody keeps
            t, properties = {**t, 'description': t['description'].replace(EYES, '')}, {k: v for k, v in properties.items() if k != 'pictures'}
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
    handler.told = set()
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
        wording.keep(error, 'AI 工具')
        return {'jsonrpc': '2.0', 'id': message['id'], 'error': {'code': -32603, 'message': f'操作未完成：{wording.why(error)}。', 'data': f'{type(error).__name__}: {error}'}}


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
        wording.keep(error, 'AI 工具：自检')
        report = {'ok': False, 'error': wording.told(error), 'message': '服务未能读取模组。请先打开一次编辑器完成设置，或用 --game/--mods 指定目录。', 'cause': f'{type(error).__name__}: {error}'}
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
            body = json.dumps({'jsonrpc': '2.0', 'id': ident, 'error': {'code': -32000, 'message': f'编辑器没有响应：{wording.why(error)}。'}}, ensure_ascii=False) if ident is not None else ''
        if body:
            sys.stdout.write(json.dumps(json.loads(body), ensure_ascii=False) + '\n')
            sys.stdout.flush()


def alone():
    """Started by itself, not by the editor: the command line speaks Chinese, and originals go into the editor's error log from here as well."""
    from error_logs import ErrorLogs
    wording.arguments()
    wording.keeper = wording.keeper or ErrorLogs().write


def main(argv=None):
    alone()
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
