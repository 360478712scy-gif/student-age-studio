"""One automatic health check for a whole mod: broken files, links that lead nowhere, content the game will never show.

The overview page runs it by itself, the AI tool `check_mod` returns the same list. It reads the mod's own files plus only
those original rows that are actually pointed at, so a mod with tens of thousands of lines is still checked quickly.
Every finding: {level: bad|warn, table, id, name, problem, fix?} and, for AI tools, `kind` (what sort of fault), `event`
(the story a line belongs to) and what would put it right as far as that is known (`then`, `files`, `ids`). Without the
game's own data, content that might be the original's is never called missing.
"""
import collections
import os
import re
import threading

import event_callers
import references
from studio_logic import ALWAYS, NEEDS_CONDITION, NO_LINES, WHEN, Known, Tale, is_time, kind_text, reading
from studio_logic import NEVER as OFF
from bench_api import LINKS, _reach, label
from original_dialogue import _ids

LIMIT = 300
_lock = threading.Lock()
_cache = {}


# The game's shared closing buttons (确定): always there, never part of a mod.
ENDINGS = {1, 10, 11, 12, -11}
NO_PERSON = (62, 60, 30, 131)  # kinds of events whose `npc` is an item, a state, an object or a club
SOCIAL = {WHEN[n][0]: n for n in ('社交时', '交谈时', '打招呼时', '谈论话题时', '表白时', '赠送生日礼物时', '与恋人社交时')}  # started from the panel only people one can meet have
ENDS = ('', '.png', '.jpg', '.jpeg', '.webp', '.ogg', '.mp3', '.wav')
FILE = re.compile(r'\.(png|jpe?g|webp|ogg|mp3|wav)$', re.I)
PICTURES = {'url', 'urls', 'url2', 'icon', 'img', 'imgs', 'gaozhongUrl'}
ENTER, LEAVE = (1001, 1002, 1003), (2001, 2002)  # movements of NewTalkView: come in and go
GAMES = {5, 6, 7, 8, 9, 10, 11, 13, 14, 17, 18, 19, 20, 21, 22, 23, 26, 27, 34, 41, 46}  # minigames an option begins that are won or lost
FREE = {2, 4, 20, 21, 22, 36, 37, 38, 62, 500, 520, 522, 523}  # kinds of events for which the game never asks the chance


def quote(text, size=16):
    text = re.sub(r'<[^>]*>|\s+', ' ', str(text or '')).strip()
    return '“' + (text[:size] + '…' if len(text) > size else text) + '”'

def _numbers(value, out):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if float(value).is_integer() and value > 0:
            out.add(int(value))
    elif isinstance(value, list):
        for item in value:
            _numbers(item, out)
    elif isinstance(value, dict):
        for item in value.values():
            _numbers(item, out)


def num_(value):
    return type(value) in (int, float) and value > 0


def _first(row, field, position):
    value = row.get(field)
    return value[position] if isinstance(value, list) and len(value) > position else None


# Things that load fine and then never appear, or break the screen they belong to. Each rule was read from the game's own code.
def _tv(row, ctx):
    if not row.get('cond'):
        yield 'bad', '未设置播放条件，该节目不会播出。'
    first = _first(row, 'effect', 0)
    if not isinstance(first, list) or len(first) < 3 or not ctx.has('PersonAttrCfg', first[2]):
        yield 'bad', '第一条效果须为属性变化，否则电视节目列表无法显示。'


def _movie(row, ctx):
    if not isinstance(row.get('attrs'), list):
        yield 'bad', '未设置电子屏属性，影院页面无法打开。'
    if str(row.get('name') or '').startswith('《'):
        yield 'warn', '片名无需书名号，游戏会自动添加。'
    year = row.get('year')
    if isinstance(year, (int, float)) and not 2003 <= year <= 2013:
        yield 'warn', '上映年份须在 2003 至 2013 年之间，否则不会上映。'


def _news(row, ctx):
    ident = int(row.get('id') or 0)
    if ident % 100 > 1 and not ctx.has('NewsCfg', ident - 1):
        yield 'bad', '同一回合的新闻编号须连续。前一条缺失，该新闻不会显示。'
    if not 1 <= ident // 100 <= 61:
        yield 'bad', '新闻编号应为 回合×100＋第几条，当前编号不属于任何回合，该新闻不会显示。', {'fix': f'以 new:代号 与 round 新建后，用 delete_records 删除 NewsCfg {ident}。'}
    if str(row.get('img') or '').lower().startswith('mods'):
        yield 'bad', '新闻配图仅支持原版图片，模组图片无法显示。', {'put': {'img': ''}}
    from studio_logic import round_text, span_text, when
    at, cond = ident // 100, _list(row.get('cond'))
    (rounds, timed), (early, waits) = when(cond), ctx.earliest(cond)
    move = {'fix': f'save_records 改写 NewsCfg {ident} 的 round 或 cond。'}
    if timed and rounds and 1 <= at <= 61 and at not in rounds:
        yield 'bad', f'新闻排在{round_text(at)}，而刊登条件的时间为{span_text(cond)}，不会显示。', move
    elif 1 <= at <= 61 and early > at:
        yield 'bad', f'新闻排在{round_text(at)}，那时“{ctx.called("EvtCfg", waits)}”还没有发生（最早{round_text(early)}），不会显示。', move


def _list(value):
    return value if isinstance(value, list) else []


def _foe(row, ctx):
    if isinstance(row.get('npcId'), list):
        yield 'bad', '关联人物的格式有误，游戏会忽略该对手。'
    if any(not isinstance(row.get(k), list) for k in ('buff', 'randBuff')):
        yield 'bad', '缺少开局状态字段，舌战无法开始。'
    seconds = {i for team in ctx.every('NegotiationTeamCfg').values() for i in _list(team.get('npcIds'))[1:]}
    if (row.get('hp') or 0) <= 0 and row.get('id') not in seconds:
        yield 'bad', '心理防线为 0，舌战会在首回合结束。'


def _team(row, ctx):
    members = _list(row.get('npcIds'))
    if row.get('type') != 2 and (len(members) < (3 if row.get('grade') else 1) or any(not ctx.has('NegotiationPlayerCfg', i) for i in members)):
        yield 'bad', '队员不完整，辩论赛无法开始。'


def _topic(row, ctx):
    if not ctx.has('NegotiationBuffCfg', row.get('buff1')) or not ctx.has('NegotiationBuffCfg', row.get('buff2')):
        yield 'bad', '未设置双方状态，选择立场时游戏会报错。'


def _talks_with_mum(row, ctx):
    if not _list(row.get('effect1')):
        yield 'bad', '未设置成功效果，交涉成功后画面会停止响应。'
    if not (row.get('difficulty') or 0) > 0:
        yield 'bad', '消耗信任须大于 0，否则按钮没有反应。'


def _department(row, ctx):
    if row.get('attr') not in (1, 2, 4):
        yield 'bad', '未选择关键属性，推理社页面无法打开。'
    if not 0 < int(row.get('id') or 0) < 100:
        yield 'warn', '编号大于 99 时，部门效果不受部门效率影响。'
    if row.get('effectTips') == '':
        yield 'warn', '自定义效果说明为空，效果栏会显示空白。'


def _club_event(row, ctx):
    if not ctx.has('ClubDepartmentCfg', row.get('department')):
        yield 'bad', '未选择支援部门，举办活动时游戏会报错。'
    if not _list(row.get('effect')):
        yield 'bad', '未设置完成奖励，举办活动时游戏会报错。'


def _club_member(row, ctx):
    levels = _list(row.get('attrLv'))
    if len(levels) < 3 or any(not isinstance(v, (int, float)) or not 1 <= v <= 11 for v in levels[:3]):
        yield 'bad', '三项属性等级须为 1 至 11，否则名单无法显示。'


CONTENT = {9: 'PuzzleMinigameCfg', 10: 'BrickMinigameCfg', 24: 'PianoCfg', 26: 'BadmintonLevelCfg', 41: 'MusicMinigameCfg', 46: 'WeavingMinigameCfg', 48: 'DrawingMinigameCfg'}


def _level(row, ctx):
    ident = int(row.get('id') or 0)
    game, step = divmod(ident, 100)
    if step > 1 and not ctx.has('MinigameActionCfg', ident - 1):
        yield 'bad', '前一关缺失，该关卡不会出现。'
    if game in CONTENT and row.get('mode') and not ctx.has(CONTENT[game], row['mode']):
        yield 'bad', '关卡内容已不存在，无法开始游戏。'
    if game == 5 and not 1 <= (row.get('mode') or 0) <= 36:
        yield 'bad', '数独的空格数须为 1 至 36。'


def _paint(row, ctx):
    if row.get('npc') not in (3, 101, 102, 104, 201):
        yield 'bad', '画手须为参加派对的五位同学之一，否则该题不会出现。'
    if str(row.get('img') or '').lower().startswith('mods'):
        yield 'bad', '猜画仅支持原版画作，模组图片无法显示。'


def _text(row, ctx):
    base = ctx.store.catalog_rows('TextCfg').get(str(row.get('id')))
    if row.get('text') is None:
        yield 'bad', '文字内容为空，显示时游戏会报错。'
    elif base:
        lost = sorted(set(re.findall(r'\{\d\}', str(base.get('text') or ''))) - set(re.findall(r'\{\d\}', str(row['text']))))
        if lost:
            yield 'warn', f'缺少数值占位 {"、".join(lost)}，对应数值不会显示。'


def _one(ctx, tables, ident):
    """A record of the mod or of the original, or nothing."""
    return next((r for t in tables for rows in (ctx.rows(t), ctx.store.catalog_rows(t)) for r in [rows.get(str(ident))] if isinstance(r, dict)), None)


def _friend(ctx, ident):
    return (_first(_one(ctx, ['PersonCfg'], ident) or {}, 'init', 0) or 0) in (2, 3, 4)


NOT_SOLD = 2077


def _goods(row, ctx):
    ident, group = int(row.get('id') or 0), row.get('group') or 0
    if not ctx.has('ItemCfg / BookCfg', ident):
        yield 'bad', '对应的物品或书籍不存在，该商品不会显示。', {'fix': f'编号须与物品或书籍相同。确定不要时用 delete_records 删除 ShopCfg {ident}。'}
        return
    if row.get('next') and not ctx.has('ItemCfg / BookCfg', row['next']):
        yield 'bad', f'售出后接着上架的物品 {row["next"]} 已不存在。', {'put': {'next': 0}}
    if ident in ctx.brought()['goods']:
        return  # a story or the sale of something else puts it on the shelf
    if row.get('time') == NOT_SOLD:  # the original's own mark for what stands in the list and is not on sale
        return
    if (row.get('time') or 0) > 2013:
        yield 'bad', f'开售年份为 {row["time"]}，晚于游戏结束的 2013 年，不会上架。', {'fix': f'save_records 改写 ShopCfg {ident} 的 time：开始出售的年份 2001 至 2013，0 为开局起；有意不上架时写 {NOT_SOLD}。'}
    if not (row.get('probability') or 0) > 0 and not (group and any((r.get('probability') or 0) > 0 for r in ctx.every('ShopCfg').values() if r.get('group') == group)):
        yield 'bad', '上架概率为 0，不会上架。每次进货都有时应为 1。', {'put': {'probability': 1}}
    if not (row.get('maxcount') or 0) > 0:
        yield 'bad', '售卖数量为 0，不会上架。', {'put': {'maxcount': 1}}


def _thing(row, ctx):
    if 'maxcount' in row and not (row['maxcount'] or 0) >= 1:
        yield 'bad', '最大拥有数量为 0，玩家得不到这件物品。', {'put': {'maxcount': 1}}
    if row.get('type') == 1 and row.get('effect') and not row.get('usingEffect'):
        yield 'warn', '消耗品的持续效果不会生效，效果应写在“使用效果”中。', {'put': {'usingEffect': row['effect'], 'effect': []}}
    if row.get('type') in (2, 4) and row.get('usingEffect') and not row.get('effect'):
        yield 'warn', '只有消耗品可以使用，使用效果不会生效。', {'fix': f'save_records 改写 ItemCfg {row.get("id")}：type 改为 1（消耗品），或把效果写在 effect（持续效果）中。'}
    if row.get('type') in (3, 5):  # both stand in the list of types; books have a table of their own, and no thing of the original is a 礼物
        yield 'warn', '物品类型没有对应的用途，原版只使用消耗品、珍视物品、工具、服装与发型。能否赠送由“价值”决定，与类型无关。', {'put': {'type': 2}}
    native = str(row.get('id')) in ctx.store.catalog_rows('ItemCfg')
    if not native and 'icon' in row and not row['icon']:
        yield 'warn', '没有图标，背包与商店中显示为空白。', {'fix': f'save_records 改写 ItemCfg {row.get("id")} 的 icon，写同类原版物品的 icon；自备图片用 import_assets，as 写 icon，into 写 {{"table": "ItemCfg", "id": {row.get("id")}, "field": "icon"}}。'}
    given = _list(row.get('usingEffect'))
    for step in given:  # BagMgr.UseItem plays the event that waits for this thing and runs what the thing does after it
        if row.get('type') == 1 and isinstance(step, list) and step[:3] == [60, -1, row.get('id')]:  # it has taken one away before anything else
            yield 'warn', '使用时游戏会自动扣除一件，使用效果又扣除一件。', {'put': {'usingEffect': [e for e in given if e != step]}}
        for event in _ids(step[2:4]) if isinstance(step, list) and step[:2] == [50, 1] else ():
            there = ctx.rows('EvtCfg').get(str(event))
            if there and there.get('type') == 62 and there.get('npc') == row.get('id'):
                yield 'bad', f'使用时“{label(there)}”连续播放两次：该事件的触发时机已是使用这件物品，使用效果又播放一次。', {'put': {'usingEffect': [e for e in given if e != step]}}
            elif there and row.get('type') == 1 and (there.get('type') or there.get('condition')) and there.get('type') not in (4, 62, 110):
                yield 'warn', f'使用时播放的“{label(there)}”另有触发时机“{kind_text(there)}”，不使用物品也会出现。', {'fix': f'只在使用时播放：update_event {{"event": {event}, "when": "使用物品时", "item": {row.get("id")}, "condition": []}}，并把 ItemCfg {row.get("id")} 的 usingEffect 中的 {step} 去掉。'}


def _person(row, ctx):
    if (_first(row, 'init', 0) or 0) in (2, 3, 4) and not ctx.has('PersonGrowCfg', row.get('id')):
        yield 'bad', '可社交的人物没有成长与喜好资料，打开人物列表时游戏会出错。', {'kind': 'no_growth'}


def _action(row, ctx):
    ident, began = int(row.get('id') or 0), _list(row.get('beginTime'))
    if str(ident) in ctx.store.catalog_rows('ActionCfg'):
        return
    if not row.get('map') and ident not in ctx.brought()['placed']:
        yield 'bad', '未选择地点，任何界面都不会显示该行动。', {'fix': f'save_records 改写 ActionCfg {ident} 的 map，写地点的名称或编号。'}
    if not (began and began[0] < 2060) and ident not in ctx.brought()['actions'] and not any(r.get('next') == ident for r in ctx.rows('ActionCfg').values()):
        yield 'warn', '没有出现时间，也没有剧情添加该行动，不会出现。', {'fix': f'save_records 改写 ActionCfg {ident} 的 beginTime，如 [2007, 9]；另一个行动做满几次后由它取代时，在那个行动上写 needExp（次数）与 next={ident}；由剧情添加时，在对话中写效果 [40, 1, {ident}]，当场取代已有的行动写 [40, 5, {ident}, 原行动]。'}
    before = next((r for r in ctx.rows('ActionCfg').values() if r.get('next') == ident and (r.get('needExp') or 0) > 0), None)
    if before and began and began[0] < 2060:  # those of the original that follow another one begin in 2077
        yield 'warn', f'由“{ctx.called("ActionCfg", before.get("id"))}”做满 {before["needExp"]} 次后取代，却又写有出现时间（{began[0]} 年 {(began + [1])[1]} 月）：到时直接出现，不必等前一个做满。', {'put': {'beginTime': []}}
    if 'icon' in row and not row['icon']:
        yield 'warn', '没有图标，行动卡显示为空白。', {'fix': f'save_records 改写 ActionCfg {ident} 的 icon，写同类原版行动的 icon；自备图片用 import_assets，as 写 action_icon，into 写 {{"table": "ActionCfg", "id": {ident}, "field": "icon"}}。'}
    if row.get('next') and not (row.get('needExp') or 0) > 0:
        yield 'warn', f'写有精通后的行动“{ctx.called("ActionCfg", row["next"])}”，而精通所需次数为 0，不会取代。', {'fix': f'save_records 改写 ActionCfg {ident} 的 needExp，写需要执行的次数。'}


def _goal(row, ctx):
    ident, group = int(row.get('id') or 0), row.get('group') or 0
    said = _list(row.get('finishTalk'))
    if said and not all(said[:2]) and row.get('finishType') != 1:  # the game hands out the reward when the talk is over, and a talk without a number never begins
        yield 'bad', '完成对话写有空编号，领取时不会获得奖励。', {'put': {'finishTalk': [talk for talk in said if talk]}}
    if str(ident) in ctx.store.catalog_rows('IntentCfg') or row.get('condition') or group in (100, 12) or ident in ctx.brought()['goals']:
        return
    if group == 999 or not any(r.get('next') == group and r.get('id') != ident for rows in (ctx.rows('IntentCfg'), ctx.store.catalog_rows('IntentCfg')) for r in rows.values()):
        yield 'warn', '没有出现条件，也没有内容发放该目标，不会出现。', {'fix': f'接在另一个目标之后时，在前一个目标上写 next={ident}；自动出现时写 condition；由剧情发放时，在对话中写效果 [70, 1, {ident}]。'}


def _gift(row, ctx):
    thing = _one(ctx, ['ItemCfg', 'BookCfg'], row.get('item'))
    if thing and (thing.get('value') or 0) < 0:
        yield 'bad', f'“{label(thing)}”不可赠送，不会出现在送礼列表中，反应不会播放。', {'fix': f'save_records 把 {"ItemCfg" if _one(ctx, ["ItemCfg"], row.get("item")) else "BookCfg"} {row.get("item")} 的 value 改为 0 以上，例如 2。'}
    for who in _ids(row.get('npc')) if ctx.native else ():
        if ctx.has('PersonCfg', who) and not _friend(ctx, who):
            yield 'bad', f'“{ctx.called("PersonCfg", who)}”不可社交，无法送礼，反应不会播放。', {'fix': f'save_person 把人物 {who} 的 social 设为 可社交。'}


def _chat(row, ctx):
    if ctx.native and row.get('npc') and ctx.has('PersonCfg', row['npc']) and not _friend(ctx, row['npc']):
        yield 'bad', f'“{ctx.called("PersonCfg", row["npc"])}”不可社交，这条闲聊不会出现。', {'fix': f'save_person 把人物 {row["npc"]} 的 social 设为 可社交。'}


def _posted(row, ctx):
    ident = int(row.get('id') or 0)
    if not row.get('cond') and ident not in ctx.brought()['posts'] and str(ident) not in ctx.store.catalog_rows('KZoneContentCfg'):
        yield 'warn', '没有出现条件，也没有剧情发布，玩家看不到。', {'fix': f'save_post 写 post={ident} 与 condition，例如 [[3, 1, 事件]]；或在对话中写效果 [23, 1, {ident}] 发布。'}


SPACE_OPENS = 11  # 企鹅空间 opens in autumn 2003 and goes through all entries up to then once


def _note(row, ctx):
    """KZoneData.CheckNewMsgOrPost: an entry of a guestbook appears when its condition holds in the one round it names, and never without one."""
    from studio_logic import round_text, span_text, when
    ident, roles, at, cond = int(row.get('id') or 0), _list(row.get('roles')), row.get('round') or 0, _list(row.get('cond'))
    native = ctx.store.catalog_rows('KZoneMessageBoardCfg').get(str(ident))
    if native and all((row.get(f) or 0) == (native.get(f) or 0) for f in ('roles', 'reply', 'round', 'cond')):
        return  # many entries of the original never appear either
    change = f'save_records 改写 KZoneMessageBoardCfg {ident} '
    if len(roles) < 2:
        yield 'bad', '未写明空间主人，检查留言时游戏会出错。', {'fix': change + '的 roles，依次写留言人与空间主人，例如 ["肖清雅", "主角"]。'}
        return
    to = _one(ctx, ['KZoneMessageBoardCfg'], row['reply']) if row.get('reply') else None
    if to and len(_list(to.get('roles'))) > 1 and to['roles'][1] != roles[1]:
        yield 'bad', f'所回复的留言{quote(to.get("content"))}在“{ctx.called("PersonCfg", to["roles"][1])}”的空间，本条写在“{ctx.called("PersonCfg", roles[1])}”的空间，不会显示。', {'put': {'roles': [roles[0], to['roles'][1]]}}
    shows = lambda r: max(r.get('round') or 0, SPACE_OPENS)
    if to and ident < int(row['reply']) and shows(row) <= shows(to) and not {ident, int(row['reply'])} & set(ctx.brought()['notes']):  # KZoneData goes through the table once a round, from the first number to the last; what was there in an earlier round is found
        yield 'bad', '本条的编号小于所回复的留言，不会显示。', {'fix': f'save_records 用大于 {row["reply"]} 的编号新建相同内容的回复，再删除 {ident}。'}
        return
    if ident in ctx.brought()['notes']:
        return
    (rounds, timed), (early, waits) = when(cond), ctx.earliest(cond)
    days = [at] if at >= SPACE_OPENS else [at, SPACE_OPENS] if at else [SPACE_OPENS]
    if to and (to.get('round') or 0) > days[-1] and row['reply'] not in ctx.brought()['notes']:
        yield 'bad', f'所回复的留言在{round_text(to["round"])}才显示，本条的显示回合更早，不会显示。', {'put': {'round': to['round']}}
        return
    write = (f'在事件“{ctx.called("EvtCfg", waits)}”结尾的句子上' if waits else '在对话的句子上') + f'写效果 [23, 2, {ident}]（edit_line 的 effect），当场显示，不受回合与条件限制'
    told = f'或由剧情引出：{write}。'
    ends = when((ctx.every('EvtCfg').get(waits) or {}).get('condition')) if waits else ([], False)
    late = (ends[0][-1] if ends[1] and ends[0] else 61) if waits else 0  # an event the player may leave for later has no round one could name
    first = lambda text: {'fix': write + '。' if waits and late > early else f'{write}；或用 {change}{text}。' if waits and not at else f'{change}{text}；{told}'}  # whoever names an event and no round means “when it happens”
    if not 0 <= at <= 61:
        yield 'bad', f'显示回合 {at} 不在 1 至 61 之间，不会显示。', {'fix': change + '的 round，写 1 至 61；' + told}
    elif not cond:
        yield 'bad', '没有显示条件，不会显示。', {'put': {'cond': [ALWAYS]}} if at else {'fix': change + f'的 round（显示的回合，如 "2008年秋"）与 cond（没有其他条件时写 [[999, 1000]]）；' + told}
    elif timed and rounds and not set(days) & set(rounds):
        yield 'bad', (f'显示回合为{round_text(at)}' if at else '未写明显示回合，只在 2003 年秋企鹅空间开放时检查一次') + f'，而显示条件的时间为{span_text(cond)}，不会显示。', {'put': {'round': rounds[0]}} if len(rounds) == 1 else {'fix': change + f'的 round，写{span_text(cond)}之间的一个回合；' + told}
    elif early > days[-1]:
        yield 'bad', (f'显示回合为{round_text(at)}' if at else '未写明显示回合，只在 2003 年秋企鹅空间开放时检查一次') + f'，那时“{ctx.called("EvtCfg", waits)}”还没有发生（最早{round_text(early)}），不会显示。', first(f'的 round，写{round_text(early)}或之后的一个回合')
    elif not at and any(c != ALWAYS and not is_time(c) for c in cond):
        yield 'warn', '未写明显示回合，只在 2003 年秋企鹅空间开放时检查一次条件，之后满足也不会显示。', first('的 round，写显示的回合')
    elif at and waits and early < late and early < 62:  # the round is fixed, what it waits for is not
        then = [w for w, so in ((f'此前发生时要等到{round_text(at)}才显示', early < at), ('此后发生时不会显示', late > at)) if so]
        yield 'warn', f'只在{round_text(at)}这一回合检查，而“{ctx.called("EvtCfg", waits)}”在{round_text(early)}至{round_text(late)}之间都可能发生，{"，".join(then)}。', {'fix': write + '。'}


def _way_on(row, ctx):
    fix = {'fix': f'save_records 改写 EndingOptionCfg {row.get("id")}：part 为选择后播放的段落{"，part2 为条件不满足时播放的段落" if row.get("cond") else ""}。'}
    dates = any(isinstance(e, list) and e[:2] == [101, 101] for e in _list(row.get('effect')))  # opens the list of blind dates, which goes on by itself
    if not _one(ctx, ['EndingPartCfg'], row.get('part')):
        if not dates or row.get('part'):
            yield 'bad', '没有跳转段落，选择后结局无法继续。', fix
    elif row.get('effect'):
        yield 'warn', '选项已有跳转段落，效果不会执行，应写在该段落的效果中。', {'fix': f'save_records 把效果写到 EndingPartCfg {row["part"]} 的 effect，并将 EndingOptionCfg {row.get("id")} 的 effect 写为 []。'}
    if not row.get('part'):
        return
    if row.get('cond') and not _one(ctx, ['EndingPartCfg'], row.get('part2')):
        yield 'bad', '条件不满足时没有跳转段落，选择后结局无法继续。', fix


def _job(row, ctx):
    if not _list(row.get('weight')):
        yield 'bad', '未设置各星级权重，结局中选择职业时游戏会出错。', {'put': {'weight': [300, 1500, 2500]}}
    if not _list(row.get('result')):
        yield 'bad', '未设置评分与结局，选择该职业后没有内容。', {'fix': f'save_records 写 JobCfg {row.get("id")} 的 result，每项为 [最低评分, 结局段落, 星级]。'}
    stars = [r[2] for r in _list(row.get('result')) if isinstance(r, list) and len(r) > 2]
    if stars and stars != list(range(1, len(stars) + 1)):
        yield 'warn', f'各档星级应从低到高依次为 {"、".join(map(str, range(1, len(stars) + 1)))}，现为 {"、".join(f"{s:g}" if isinstance(s, (int, float)) else str(s) for s in stars)}。', {'put': {'result': [[*r[:2], n] for n, r in enumerate(row['result'], 1)]}}
    if ctx.native and not any(u.get('job') == row.get('id') for rows in (ctx.rows('JobUnlockCfg'), ctx.store.catalog_rows('JobUnlockCfg')) for u in rows.values()):
        yield 'warn', '没有解锁途径，结局中不会出现该职业。', {'fix': f'save_records 新建 JobUnlockCfg，job 写 {row.get("id")}，cond 写解锁条件。'}


def _craft(row, ctx):
    if not ctx.has('ItemCfg', row.get('id')):
        yield 'bad', '对应的物品不存在，制作后得不到物品。', {'fix': '作品的编号须与物品相同。'}


def _taste(row, ctx):
    lost = sorted({int(p[0]) for p in _list(row.get('ItemPref')) if isinstance(p, list) and len(p) > 1 and p[1] and p[0] >= 100})
    if lost:
        yield 'warn', '礼物喜好写在了没有作用的分类上，不会生效。', {'fix': f'save_person 用 gifts 重新设置，人物 {row.get("id")}。'}


RULES = {'EndingOptionCfg': _way_on, 'KZoneMessageBoardCfg': _note, 'KZoneContentCfg': _posted, 'ActionCfg': _action, 'IntentCfg': _goal, 'GiftEvtCfg': _gift, 'InteractCfg': _chat, 'JobCfg': _job, 'DIYCfg': _craft, 'PersonGrowCfg': _taste, 'ItemCfg': _thing, 'ShopCfg': _goods, 'PersonCfg': _person, 'TVCfg': _tv, 'MovieCfg': _movie, 'NewsCfg': _news, 'NegotiationPlayerCfg': _foe, 'NegotiationTeamCfg': _team, 'NegotiationTopicCfg': _topic, 'NegotiationCfg': _talks_with_mum,
         'ClubDepartmentCfg': _department, 'ClubActivityCfg': _club_event, 'ClubMemberCfg': _club_member, 'MinigameActionCfg': _level, 'BirthdayPaintCfg': _paint, 'TextCfg': _text}


class Context:
    def __init__(self, store, project, api):
        self.store, self.project, self.api, self.local, self.numbers = store, project, api, {}, {}
        self.native = any(store.catalog_rows(t) for t in ('PersonCfg', 'EvtCfg'))  # whether the game's own data has been read

    def rows(self, name):
        if name not in self.local:
            from bench_api import _live
            self.local[name] = _live(self.store, self.project, name, self.api)
        return self.local[name]

    def names(self):
        if not hasattr(self, '_names'):
            from bench_api import _names_of
            self._names = _names_of(self.store, self.project, self.api)
        return self._names

    def load(self):
        """Read every table once. After that the check needs neither the mod's files nor the lock on them."""
        for name in {*self.names(), *RULES, 'TalkCfg', 'OptionCfg', 'EvtCfg', 'EndingPartCfg'}:
            self.rows(name)

    def every(self, name):
        return {**self.store.catalog_rows(name), **self.rows(name)}

    def called(self, table, ident):
        """A record in words, for sentences about conditions."""
        if table == 'PersonCfg' and ident == 0:
            return '主角'
        for t in re.split(r'\s*/\s*', table):
            row = self.rows(t).get(str(ident)) or self.store.catalog_rows(t).get(str(ident)) or (self.store.original_dialogue.rows(t, [ident]).get(str(ident)) if t in ('TalkCfg', 'OptionCfg') else None)
            if row:
                return label(row)[:20] or f'编号 {ident}'
        return f'编号 {ident}'

    def say(self, row):
        from studio_logic import logic
        return logic().say('condition', row, self.called)

    def switch(self, ident):
        """A switch as the author calls it: its name lies beside the table."""
        if not hasattr(self, '_switches'):
            try:
                self._switches = self.api.read_json(self.api.safe_path(self.project.path, 'StudentAgeStudio/switch-names.json'), {})
            except self.api.ApiError:
                self._switches = {}
        return str((self._switches.get(str(ident)) or {}).get('name') or f'编号 {ident}') if isinstance(self._switches, dict) else f'编号 {ident}'

    def brought(self):
        """What does not wait for its own moment: {events shown at once, events put into the queue, messages a story sends, goods it puts on sale}."""
        if not hasattr(self, '_brought'):
            out = {'shown': set(), 'queued': set(), 'messages': set(), 'posts': set(), 'notes': set(), 'goals': set(), 'actions': set(), 'placed': set(), 'goods': {i for r in self.every('ShopCfg').values() for i in _ids(r.get('next'))}}
            kinds = {(50, 1): ('shown', 2, 4), (50, 100): ('queued', 2, 3), (50, 4): ('queued', 2, 3), (50, 10): ('queued', 3, 4), (23, 100): ('queued', 2, 3), (23, 200): ('messages', 2, 3), (23, 1): ('posts', 2, 3), (23, 2): ('notes', 2, 3), (61, 2): ('goods', 2, 3), (90, 2): ('goods', 3, None), (70, 1): ('goals', 2, 4), (40, 1): ('actions', 2, 4), (40, 10): ('actions', 2, 3), (40, 5): ('actions placed', 2, 3), (40, 8): ('placed', 2, 3)}  # an action that takes the place of another one stands where that one stood
            for table in self.names():
                rows, starts = self.rows(table), [f for f, t in references.POINTS.get(table, {}).items() if t == 'EvtCfg' and not table.startswith('Action')]  # an action still asks its events for their conditions
                gives = [name for name, _, kind in self.orders(table) if kind == 'effect'] if rows else ()
                for row in rows.values() if starts or gives else ():
                    for f in starts:
                        if row.get(f):
                            out['shown'].update(_ids(row[f]))
                    for name in gives:
                        for step in _list(row[name]) if row.get(name) else ():
                            if isinstance(step, list) and len(step) > 2 and type(step[0]) in (int, float) and type(step[1]) in (int, float) and (step[0], step[1]) in kinds:
                                what, first, last = kinds[step[0], step[1]]
                                for one in what.split():
                                    out[one].update(_ids(step[first:last]))
            self._brought = out
        return self._brought

    def earliest(self, conditions):
        """(the first round in which everything these conditions wait for can have happened, the event that comes last), known after _entangled."""
        from studio_logic import when
        from studio_plot import asked
        last = (0, '')
        for got in map(asked, conditions):
            if got and got[1]:
                first = {k: self.first.get(k) if k in self.rows('EvtCfg') else (when((self.store.catalog_rows('EvtCfg').get(k) or {}).get('condition'))[0] or [1])[0] for k in [self.owner(got[0], v) for v in got[2]]}
                if first and None not in first.values():
                    last = max(last, min((r, k) for k, r in first.items()))
        return last

    def led(self, wanted):
        """Who plays these events although their own trigger does not, see event_callers."""
        import event_ownership
        from bench_api import label
        stories = [self.rows(t) for t in ('EvtCfg', 'TalkCfg', 'OptionCfg')]

        def name(tables, ident):
            return next((label(row) for t in references.tables(tables) for row in [self.rows(t).get(str(ident)) or self.store.catalog_rows(t).get(str(ident))] if row), '')
        return event_callers.leads(stories[0], self.names(), self.rows, event_ownership.ownership(*stories, {}), event_ownership._links(*stories[1:], {}), name, self.store.table_schema, self.store.catalog_rows('EvtCfg'), wanted)

    def known(self, table):
        """Every number of a table, or of two tables that share their numbers, in this mod and in the original."""
        found = self.numbers.get(table)
        if found is None:
            found = self.numbers[table] = {int(k) for t in re.split(r'\s*/\s*', table) for rows in (self.rows(t), self.store.catalog_rows(t)) for k in rows if str(k).lstrip('-').isdecimal()}
        return found

    def has(self, table, ident):
        if type(ident) is not int:
            try:
                ident = int(ident)
            except (TypeError, ValueError, OverflowError):
                return False
        return not self.native or ident in self.known(table)

    def missing(self, table, wanted):
        """Which of these lines or options exist neither in the mod nor in the original."""
        lost = [i for i in dict.fromkeys(wanted) if str(i) not in self.rows(table)]
        known = self.store.original_dialogue.rows(table, lost) if lost and self.native else {}
        return {i for i in lost if str(i) not in known} if self.native else set()

    def orders(self, table):
        """[(field, what it is called, condition or effect)] of a table."""
        found = self.__dict__.setdefault('_orders', {})
        if table not in found:
            fields = {f['name']: f for f in self.store.table_schema(table).get('fields', []) if isinstance(f, dict) and f.get('name')}
            words = {'precondition': '可选条件', 'condition': '条件', 'cond': '出现条件', 'check': '判定条件', 'effect': '效果', 'effect2': '判定失败的效果', 'usingEffect': '使用效果', 'reward': '奖励'}
            title = lambda name: next((t for t in (fields[name].get('label'), words.get(name)) if t and t != name), name)
            found[table] = [(name, title(name), kind) for name, kind in references.commands(fields.values()).items()]
        return found[table]


# Having and not having, done and not done: of [a, b, x] and [a, -b, x] exactly one holds.
EITHER = {(3, 1), (3, 2), (3, 3), (3, 4), (3, 5), (3, 30), (8, 1), (60, 1), (60, 2), (100, 10), (10, 6), (10, 8), (5, 3), (6, 21), (1, 98), (101, 1), (15, 1), (15, 3), (200, 5), (200, 10), (999, 200)}


def _bounds(a, b):
    """(at least, below) of the same thing, for 好感, attributes, hobbies and age; otherwise nothing."""
    if a[0] == b[0] and len(a) == len(b) and (a[0], *sorted((a[1], b[1]))) in ((7, -1, 1), (4, 1, 2), (5, 1, 2), (1, 1, 2)) and a[2:-1] == b[2:-1]:
        return (a, b) if a[1] == 1 else (b, a)
    if a[0] == b[0] == 12 and len(a) == len(b) == 4 and sorted((a[1], b[1])) == [-1, 1] and a[2] == b[2]:  # how often something was done: at most, not below
        low, high = (a, b) if a[1] == 1 else (b, a)
        return low, [*high[:-1], high[-1] + 1]
    return None


def _against(a, b):
    """One of these two conditions always holds."""
    if a[:2] == b[:2] == [52, 1] and {a[2], b[2]} == {1, -1} or len(a) == len(b) == 4 and a[:2] == b[:2] == [52, 2] and a[2] == -b[2] and a[3] == b[3]:  # somebody or nobody; this one or not
        return True
    if a[0] == b[0] == 2 and {a[1], b[1]} == {100, -100} and a[2] == b[2]:  # from this round on, and before it
        return True
    if len(a) == len(b) == 4 and a[:2] == b[:2] == [1, 12] and {a[2], b[2]} == {1, -1}:  # at least this class, and at most the one before
        low, high = (a, b) if a[2] == 1 else (b, a)
        return low[3] <= high[3] + 1
    if a[0] == b[0] and a[:2] not in ([15, 1], [15, -1]) and len(a) == len(b) == 3 and (a[1] == -b[1] and a[2] == b[2] and (a[0], abs(a[1])) in EITHER or a[0] == 1 and a[1] == b[1] and a[1] in (20, 97, 99) and a[2] != b[2]):
        return True
    both = _bounds(a, b)
    return bool(both and both[0][-1] <= both[1][-1])


def _clash(rows):
    """Two conditions of one list that can never hold together."""
    rows = [r for r in rows if isinstance(r, list) and len(r) > 2 and all(type(v) in (int, float) for v in r)]
    for n, a in enumerate(rows):
        for b in rows[n + 1:]:
            if a[0] == b[0]:
                both = _bounds(a, b)
                if both and both[0][-1] >= both[1][-1] or len(a) == len(b) == 3 and (a[1] == -b[1] and a[2] == b[2] and (a[0], abs(a[1])) in EITHER or a[:2] == b[:2] == [1, 99] and a[2] != b[2]):
                    return a, b
    return None


def _dead(option):
    """Nothing comes after this option: no line, no event, no minigame."""
    return not (_ids(option.get('talkId')) or _ids(option.get('talkId2')) or option.get('nextEvtId') or option.get('miniGame') or any(isinstance(e, list) and e[:1] == [50] and e[1:2] in ([1], [100]) for f in ('effect', 'effect2') for e in _list(option.get(f))))


def _story(ctx, found):
    talks, options, events = ctx.rows('TalkCfg'), ctx.rows('OptionCfg'), ctx.rows('EvtCfg')
    links, choices = {}, {}
    people, natives, clothes = ctx.rows('PersonCfg'), ctx.store.catalog_rows('PersonCfg'), ctx.store.catalog_rows('ClothTypeCfg')
    for key, row in talks.items():  # tens of thousands of lines, most fields of most of them empty: ask only for what is there
        value = row.get
        after, other = _ids(value('nextTalk')), _ids(value('nextTalk2')) if value('nextTalk2') else ()
        for target in after:
            links.setdefault(target, []).append(('TalkCfg', key, '下一句'))
        for target in other:
            links.setdefault(target, []).append(('TalkCfg', key, '下一句'))
        roles, offered = _list(value('roles')), _ids(value('option')) if value('option') else ()
        if offered:  # the game leaves such a line before it would show them
            for target in offered:
                choices.setdefault(target, []).append(key)
            idle = all(_dead(options[str(o)]) and not options[str(o)].get('effect') and str(options[str(o)].get('content') or '').strip() in ('', '确定') if str(o) in options else False for o in offered) and not _ids(value('nextTalk'))
            if idle:
                pass  # nothing but “确定” at the very end: skipping it changes nothing, and the original ends like that as well
            elif not str(value('content') or '').strip():
                found('bad', 'TalkCfg', key, '没有台词的对话会被游戏跳过，这一句的选项不会出现。', kind='options_skipped')
            elif any(isinstance(a, list) and len(a) > 1 and a[1] == 5001 for a in roles):
                found('bad', 'TalkCfg', key, '本句带有纸条，关闭纸条后直接进入下一句，选项不会出现。请将选项移到下一句。', kind='options_skipped')
            _offer(ctx, found, key, [(o, options[str(o)]) for o in offered if str(o) in options and o not in ENDINGS])
        if other and not after and not any(o not in ENDINGS for o in offered):
            found('bad', 'TalkCfg', key, '未设置条件满足时的下一句，剧情在此结束，不会进入未满足的一支。', kind='half_check')
        if len(after) == 1 and (following := talks.get(str(after[0]))) and following is not row and following.get('content') == value('content') and _ids(following.get('roleIds')) == _ids(value('roleIds')) and re.search(r'\w', str(value('content') or '')):
            spare = after[0] if not (following.get('option') and _ids(following['option']) and not ENDINGS & set(_ids(following['option'])) or following.get('effect') or following.get('check')) else int(key)
            found('warn', 'TalkCfg', spare, f'同一人连续说了两遍{quote(value("content"))}。', kind='twice', then=after[0] if spare == int(key) else int(key))
        for speaker in _ids(value('roleIds')):
            if not ctx.has('PersonCfg', speaker):
                found('bad', 'TalkCfg', key, f'说话人物 {speaker} 已不存在。', kind='speaker')
        for person in dict.fromkeys(a[0] for a in roles if isinstance(a, list) and a and isinstance(a[0], int) and a[0] > 0) if roles else ():
            if not ctx.has('PersonCfg', person):
                found('bad', 'TalkCfg', key, f'登场人物 {person} 已不存在。', kind='role')
        for a in roles:
            if isinstance(a, list) and len(a) > 3 and a[1] in ENTER and (type(a[3]) not in (int, float) or not 0 <= a[3] < 4):
                found('bad', 'TalkCfg', key, f'“{ctx.called("PersonCfg", a[0])}”的站位 {a[3]} 无效，应为左、右、中，否则人物不会出现。', kind='side', who=a[0])
        screen = _list(value('screenEffect'))
        if len(screen) > 1 and screen[0] in (4004, 4014, 4018) and num_(screen[1]) and not ctx.has('BgCfg' if screen[0] == 4018 else 'ItemCfg / BookCfg', screen[1]):
            found('bad', 'TalkCfg', key, f'屏幕效果展示的{"图片" if screen[0] == 4018 else "物品"} {screen[1]} 已不存在。', kind='screen')
        for table, ident, word in (('BgCfg', value('bg'), '背景'), ('AudioCfg', value('audio'), '背景音乐'), ('CGCfg', screen[1] if len(screen) > 1 and screen[0] == 4015 else 0, 'CG')):
            if ident and isinstance(ident, int) and ident > 0 and not ctx.has(table, ident):
                found('bad', 'TalkCfg', key, f'{word} {ident} 已不存在。', kind={'BgCfg': 'background', 'AudioCfg': 'music', 'CGCfg': 'cg'}[table])
        if str(row.get('roleName') or '').strip() and not [who for who in _list(row.get('roleIds')) if isinstance(who, (int, float)) and who >= 0]:
            found('warn', 'TalkCfg', key, f'旁白没有名牌，填写的“{str(row["roleName"])[:20]}”不会显示。需要显示时，请选择一位说话人。', kind='nameless')
        for who, code, *more in (a for a in _list(row.get('roles')) if isinstance(a, list) and len(a) > 2):
            if (who, code) == (0, 3006) and clothes and str(int(more[0])) not in clothes:
                comes = any(isinstance(a, list) and len(a) > 1 and a[0] == 0 and a[1] in ENTER for a in _list(row.get('roles')))  # on stage already, the game does nothing; it stops where he is put there
                found('bad' if comes else 'warn', 'TalkCfg', key, f'主角的服装 {int(more[0])} 不在原版服装表中，' + ('播放到此处会出错。' if comes else '画面不会变化，主角此后再次登场时会出错。'), kind='no_clothes')
    for key, row in options.items():
        for field in ('talkId', 'talkId2'):
            for target in _ids(row.get(field)):
                links.setdefault(target, []).append(('OptionCfg', key, '选择后'))
        if isinstance(row.get('nextEvtId'), int) and row['nextEvtId'] > 0 and not ctx.has('EvtCfg', row['nextEvtId']):
            found('bad', 'OptionCfg', key, f'接续的事件 {row["nextEvtId"]} 已不存在。', kind='next_event')
    for key, row in events.items():
        starts, picks = _ids(row.get('talkId')), _ids(row.get('options'))
        if not starts and not picks and row.get('type') not in (-2, -24) and OFF not in _list(row.get('condition')):
            silent = row.get('type') in (50, 51)  # a notice and what only takes effect have no lines
            if not silent or not str(row.get('content') or '').strip() and not row.get('effect'):
                found('warn', 'EvtCfg', key, '尚未填写文字或效果，触发后没有内容。' if silent else '尚未编写对话，触发后没有内容。', kind='empty')
        for target in starts:
            links.setdefault(target, []).append(('EvtCfg', key, '首句对话'))
        if row.get('type') not in NO_PERSON and isinstance(row.get('npc'), int) and row['npc'] > 0:
            person = {**(natives.get(str(row['npc'])) or {}), **(people.get(str(row['npc'])) or {})}
            if not ctx.has('PersonCfg', row['npc']):
                found('bad', 'EvtCfg', key, f'互动人物 {row["npc"]} 已不存在。', kind='npc')
            elif isinstance(row.get('type'), int) and row['type'] in SOCIAL and (_first(person, 'init', 0) or 0) not in (2, 3, 4):
                found('bad', 'EvtCfg', key, f'“{person.get("name") or row["npc"]}”是不可社交的人物，没有人物面板，触发时机“{SOCIAL[row["type"]]}”不会出现。', kind='unsociable', who=row['npc'])
        if row.get('type') == WHEN['谈论话题时'][0] and row.get('mapId'):
            found('bad', 'EvtCfg', key, '“谈论话题时”不使用地点，设置地点后不会触发。', kind='place')
        if row.get('type') == WHEN['接听来电时'][0] and starts:  # only the speaker and the highlighted people of the first line are on the phone
            first = talks.get(str(starts[0])) or {}
            if first and 0 not in _list(first.get('roleIds')) and 0 not in _list(first.get('highlights')):
                found('warn', 'EvtCfg', key, '来电的首句没有主角，通话中不会显示主角。可在首句高亮主角，或重新选择来电人物。')
    for word, table, path in LINKS.values():
        for key, row in ctx.rows(table).items():
            for target in _reach(row, path):
                links.setdefault(target, []).append((table, key, word + '时播放'))
    for target in ctx.missing('OptionCfg', [o for o in choices if o not in ENDINGS]):
        found('bad', 'TalkCfg', choices[target][0], f'选项 {target} 已不存在。', kind='option')
    # A line is reachable from an event, from an original line that was overridden, or from any other table that names it.
    elsewhere = set()
    for name in ctx.names():
        if name not in ('TalkCfg', 'OptionCfg'):
            asks = {'id', *(n for n, _, kind in ctx.orders(name) if kind == 'condition')}  # a condition waits for a line, it does not play it
            _numbers([{k: v for k, v in row.items() if k not in asks} for row in ctx.rows(name).values()], elsewhere)
    try:
        folders = ctx.api.read_json(ctx.api.safe_path(ctx.project.path, 'StudentAgeStudio/external-dialogues.json'), {})
        _numbers(folders, elsewhere)
    except ctx.api.ApiError:
        pass
    rewritten = {int(k) for k in ctx.store.original_dialogue.rows('TalkCfg', [k for k in talks if k.isdigit()])} if talks else set()
    queue = [(t, None) for t in rewritten] + [(i, None) for i in elsewhere if str(i) in talks]  # what an event plays itself comes last and is looked at first
    queue += [(t, key) for key, row in events.items() for o in _ids(row.get('options')) for f in ('talkId', 'talkId2') for t in _ids((options.get(str(o)) or {}).get(f))]
    queue += [(t, key) for key, row in events.items() for t in _ids(row.get('talkId'))]
    home = ctx.home = {}  # {line that is played: the event that plays it}
    while queue:
        current, event = queue.pop()
        if current in home or str(current) not in talks:
            continue
        home[current] = event
        queue += [(t, event) for t in _onward(talks[str(current)], options)]
    lead = lambda t: [int(k) for table, key, _ in links.get(t, ()) for k in ([key] if table == 'TalkCfg' else choices.get(int(key), ()) if table == 'OptionCfg' else ())]  # the lines that lead to a line
    _broken_off(ctx, found, links, choices, lead)
    _endless(ctx, found, lead, rewritten)
    _dark(ctx, found)


def _onward(row, options):
    """Every line this one can go on to. Where there is a button, the closing one included, the game waits for it and never
    looks at the next line."""
    out = []
    for option in _ids(row['option']) if row.get('option') else ():
        found = options.get(str(option)) or {}
        out += _ids(found.get('talkId')) + _ids(found.get('talkId2'))
    return out if row.get('option') and _ids(row['option']) else _ids(row.get('nextTalk')) + (_ids(row['nextTalk2']) if row.get('nextTalk2') else [])


def _offer(ctx, found, key, offered):
    """A line with options of which every one may be locked, or of which one ends the story while the others go on."""
    asks = [[c for c in _list(o.get('precondition')) if isinstance(c, list) and c != ALWAYS] for _, o in offered]
    if asks and all(asks) and not any(len(a) == len(b) == 1 and _against(a[0], b[0]) for n, a in enumerate(asks) for b in asks[n + 1:]):
        found('warn', 'TalkCfg', key, '每个选项都有可选条件，条件都不满足时无法选择，剧情停在这一句。请保留一个没有条件的选项。', kind='all_locked')
    for i, o in offered:  # whoever fails finds nothing, while whoever succeeds goes on
        if _list(o.get('check')) and _ids(o.get('talkId')) and not (_ids(o.get('talkId2')) or o.get('nextEvtId') or o.get('miniGame')):
            found('warn', 'OptionCfg', i, '成功判定失败后剧情直接结束，没有后续对话。', kind='no_failure', line=int(key))
        game = _list(o.get('miniGame'))
        for field, word in (('talkId', '胜利'), ('talkId2', '失败')) if game and game[0] in GAMES else ():
            if not _ids(o.get(field)):
                found('bad', 'OptionCfg', i, f'小游戏{word}后没有对话，剧情会停在这里。', kind='no_side', line=int(key), field=field)
    ctx.ending = getattr(ctx, 'ending', None) or {}
    dead = [i for i, o in offered if _dead(o)]
    if dead and (len(dead) < len(offered) or len(offered) == 1):
        ctx.ending[int(key)] = dead


def _broken_off(ctx, found, links, choices, lead):
    """Where a story leads nowhere, and the lines nobody comes to any more. Both sides of the same break name each other."""
    talks, options, events, home = ctx.rows('TalkCfg'), ctx.rows('OptionCfg'), ctx.rows('EvtCfg'), ctx.home
    gone, alone, breaks = ctx.missing('TalkCfg', links), {}, {}
    orphans = sorted(int(k) for k, r in talks.items() if k.isdigit() and int(k) not in home and str(r.get('content') or '').strip())  # the editor keeps lines without words behind its branches
    for t in orphans:
        alone.setdefault(t // 1000 if str(t // 1000) in events else 0, []).append(t)
    heads = {}
    for event, lines in alone.items():
        mine = set(lines)
        heads[event] = [t for t in lines if not any(s in mine and s != t for s in lead(t))] or lines[:1]
    ending = getattr(ctx, 'ending', {})
    for t, event in sorted(home.items()) if any(alone) else ():
        ident = int(event) if event else t // 1000
        if alone.get(ident):
            row = talks[str(t)]
            for option in ending.get(t, ()):
                breaks.setdefault(ident, []).append((t, 'OptionCfg', option, f'选项{quote(options[str(option)].get("content"))}'))
            after = _onward(row, options)
            if any(x in gone for x in after) or not after and not row.get('miniGame') and (not row.get('option') or _ids(row.get('nextTalk'))):
                breaks.setdefault(ident, []).append((t, 'TalkCfg', t, quote(row.get('content'))))
    then = {}
    for ident, places in breaks.items():
        left = list(heads[ident])
        for t, table, key, _ in places:  # lines are numbered as they were written: what follows a break is the next loose end behind it
            if left:
                then[table, key] = left.pop(next((n for n, h in enumerate(left) if h > t), 0))
    goes = lambda table, key: f'同一事件中从{quote(talks[str(then[table, key])].get("content"))}开始的对话没有接上，可能应接在这里。' if (table, key) in then else ''
    more = lambda table, key: {'then': then[table, key]} if (table, key) in then else {}
    for target in gone:
        for table, key, where in links[target][:3]:
            ident = int(key) if key.isdigit() else key
            other = {'TalkCfg': (talks, 'nextTalk', 'nextTalk2'), 'OptionCfg': (options, 'talkId', 'talkId2')}.get(table)
            failed = bool(other) and target not in _ids(other[0][key].get(other[1])) and target in _ids(other[0][key].get(other[2]))
            found('bad', table, key, (f'{"判定未通过时的" if failed else ""}{where}指向的对话 {target} 已不存在。' if not where.endswith('播放') else f'{where}的对话 {target} 已不存在。') + goes(table, ident), kind='gone_line', **({'failed': True} if failed else {}), **more(table, ident))
    for t, dead in ending.items():
        for option in dead:
            place = ('OptionCfg', option)
            if place in then:
                found('bad', *place, '选择后剧情直接结束。' + goes(*place), kind='dead_option', line=t, **more(*place))
            elif len([o for o in _ids(talks[str(t)].get('option')) if o not in ENDINGS]) > 1:
                found('warn', *place, '选择后剧情直接结束，其他选项之后还有剧情。', kind='dead_option', line=t)
    for table, key in list(then):
        if table == 'TalkCfg' and not _onward(talks[str(key)], options):
            button = talks[str(key)].get('option') and _ids(talks[str(key)].get('nextTalk'))
            place = (table, key)
            if button and button[0] in alone.get(key // 1000, ()):  # the line behind the button is known
                then[place] = button[0]
            found('bad', table, key, ('本句带有结束按钮，点击后剧情结束，不会进入下一句。' if button else '没有下一句，剧情在此中断。') + goes(*place), kind='cut_off', **more(*place))
    for event, lines in sorted(alone.items()):
        if event:
            at = '、'.join(dict.fromkeys(words for *_, words in breaks.get(event, ())[:3])) if event in breaks else ''
            found('warn', 'TalkCfg', lines[0], f'“{events[str(event)].get("title") or event}”中有 {len(lines)} 句对话没有接入剧情，不会在游戏中出现，从{"、".join(quote(talks[str(h)].get("content")) for h in heads[event][:3])}开始。' + (f'剧情断在{at}之后。' if at else ''), kind='unreached', count=len(lines), ids=lines[:50], starts=heads[event][:10])
        elif len(talks) < 400 or events:
            found('warn', 'TalkCfg', lines[0], f'{len(lines)} 句对话没有播放入口，不会在游戏中出现。', kind='unreached', count=len(lines), ids=lines[:50])


def _dark(ctx, found):
    """A screen that goes black and stays so while the story goes on. A story may well end with closed eyes."""
    talks, options = ctx.rows('TalkCfg'), ctx.rows('OptionCfg')
    black = lambda row, on: (screen := _list(row.get('screenEffect')))[:1] == [4011] and len(screen) > 1 and (screen[1] > .8 if on else screen[1] == 0)
    for key, row in talks.items():
        if not row.get('screenEffect') or not black(row, True) or not key.isdigit() or int(key) not in ctx.home:
            continue
        seen, queue, open_ = set(), [t for t in _onward(row, options)], False
        while queue and not open_:
            t = queue.pop()
            if t in seen or str(t) not in talks:
                continue
            seen.add(t)
            open_ = black(talks[str(t)], False)
            queue += _onward(talks[str(t)], options)
        if not open_ and len(seen) > 3:
            found('warn', 'TalkCfg', key, f'画面从这句起全黑，之后 {len(seen)} 句都没有亮回来。', kind='dark')


def _endless(ctx, found, lead, rewritten):
    """Lines from which no way leads to the end of the story: the player can never leave."""
    talks, options, home = ctx.rows('TalkCfg'), ctx.rows('OptionCfg'), ctx.home

    def leaves(row):
        offered = _ids(row.get('option')) if row.get('option') else ()
        real = [options.get(str(o)) or {} for o in offered if o not in ENDINGS]
        if row.get('miniGame') or len(real) < len(offered) or any(_dead(o) or o.get('nextEvtId') or o.get('miniGame') for o in real):
            return True
        after = _onward(row, options)
        return not after or any(str(t) not in talks for t in after)
    out = {t for t in home if leaves(talks[str(t)])}
    queue = list(out)
    while queue:
        for t in lead(queue.pop()):
            if t not in out:
                out.add(t)
                queue.append(t)
    named = set()
    for t in sorted(t for t in home if t not in out and t not in rewritten):
        if home[t] in named:
            continue
        named.add(home[t])
        path, at = {}, t
        while at not in path:
            path[at] = len(path)
            at = next(x for x in _onward(talks[str(at)], options) if str(x) in talks)
        ring, seen, queue = [x for x, n in path.items() if n >= path[at]], set(), _ids((ctx.rows('EvtCfg').get(str(home[t])) or {}).get('talkId'))
        while queue and queue[0] not in ring:  # where the player gets into it
            x = queue.pop(0)
            queue += [y for y in _onward(talks.get(str(x)) or {}, options) if y not in seen and y not in queue]
            seen.add(x)
        ring = ring[ring.index(queue[0]):] + ring[:ring.index(queue[0])] if queue else ring
        plain = [x for x in ring if not _ids(talks[str(x)].get('option'))]  # it can be cut behind a line that asks nothing; the last of them comes nearest to going back
        was = plain[-1] if plain else ring[-1]
        at = next(x for x in _onward(talks[str(was)], options) if x in ring)
        words = lambda x: quote(talks[str(x)].get('content'))
        found('bad', 'TalkCfg', was, f'之后接到{words(at)}' + ('' if at == ring[0] else f'，再回到{words(ring[0])}' if at == ring[-1] else f'，经过{words(ring[-1])}再回到{words(ring[0])}') + '，反复循环，剧情无法结束。', kind='endless', then=at, asks=not plain)


def _stage(ctx, found):
    """Who is to be seen while they speak, followed the way the game's NewTalkView does it: another background clears the
    stage, a line without movements brings its speakers in, one with movements brings in only those who move. Somebody else who
    speaks on it stands right in the middle from then on, over whoever is there. Every way through an event has a stage of its
    own, and only ways that exist are gone: what one condition has decided holds for the next one."""
    talks, options, events = ctx.rows('TalkCfg'), ctx.rows('OptionCfg'), ctx.rows('EvtCfg')
    asker = {o: int(k) for k, r in talks.items() if r.get('option') and k.isdigit() for o in _ids(r['option'])}
    home = lambda kind, n: (lambda e: int(e) if e and str(e).isdigit() else None)(ctx.home.get(n if kind == 3 else asker.get(n)))
    tales = {sex: Tale(events, talks, options, home, sex) for sex in (0, 1, 2)}
    acted = {ctx.home.get(int(k)) for k, r in talks.items() if r.get('roles') and k.isdigit()}  # where nobody moves the game brings every speaker in
    for key, event in events.items():
        if event.get('type') in (70, 71) or not key.isdigit() or key not in acted and all(ctx.home.get(t) == key for t in _ids(event.get('talkId'))):  # on the telephone nobody stands anywhere
            continue
        again, parted = tales[0].twice(int(key))
        lost, there_, seen = {}, {}, {}
        for sex in (1, 2) if parted else (0,):
            starts, start = _ids(event.get('talkId')), Known(tales[sex], int(key), sex, again).begun()
            todo = [(t, {}, 0, start, 0) for t in (starts[min(sex, len(starts)) - 1:][:1] if sex else starts)]
            while todo:
                at, there, background, known, came = todo.pop()
                row = talks.get(str(at))
                if row is None:
                    continue
                there, states = dict(there), seen.setdefault((sex, at), set())
                mark = frozenset(there.items()), background, known.mark()
                if mark in states or len(states) >= 8:
                    continue
                states.add(mark)
                if str(row.get('content') or '').strip():
                    shown, speakers = row.get('bg') or 0, [w for w in _list(row.get('roleIds')) if type(w) in (int, float) and w >= 0]
                    if type(shown) in (int, float) and (shown == -1 or shown > 0 and shown != background and ctx.has('BgCfg', shown)):
                        there = {}
                        background = shown if shown > 0 else background
                    moves = [a for a in row['roles'] if isinstance(a, list) and len(a) > 1] if isinstance(row.get('roles'), list) else ()
                    for a in moves:
                        if a[1] in ENTER:
                            there[a[0]] = a[3] if len(a) > 3 and a[3] in (1, 2, 3) else True
                    screen = _list(row.get('screenEffect'))
                    if screen[:1] == [4007]:  # whoever is on the other end of the line is on the screen until somebody hangs up
                        there.update({who: 'phone' for who in _ids(screen[2:])})
                    elif screen[:1] == [4008]:
                        there = {p: on for p, on in there.items() if on != 'phone'}
                    for a in moves:
                        if a[0] not in there and a[1] not in LEAVE:
                            there[a[0]] = True
                    for who in speakers if not moves else ():
                        there.setdefault(who, True)
                    for who in speakers:
                        if there.get(who):
                            there_.setdefault((int(who), at), there[who])
                        elif not row.get('screenEffect') and (who == 0 or ctx.has('PersonCfg', who)):
                            lost.setdefault(int(who), {}).setdefault(at, came)
                            there[who] = True
                    for a in moves:
                        if a[1] in LEAVE:
                            there.pop(a[0], None)
                    came = at
                real = [o for o in _ids(row['option']) if o not in ENDINGS] if row.get('option') else []
                ways = [(f, options.get(str(o)) or {}, how, o) for o in real for f, how in (('talkId', 'option'), ('talkId2', 'failed'))] if row.get('option') and _ids(row['option']) else [('nextTalk', row, 'next', 0), *([('nextTalk2', row, 'else', 0)] if row.get('check') or row.get('miniGame') else [])]
                for f, source, how, o in reversed(ways):
                    targets = _ids(source.get(f))
                    if targets and (on := known.after(at, row, options, how, o)):
                        todo += [(t, there, background, on, came) for t in (targets[min(sex, len(targets)) - 1:][:1] if sex else targets) if t]
        for who, lines in lost.items():
            never, name = [t for t in sorted(lines) if (who, t) not in there_], ctx.called('PersonCfg', who)
            if never:
                found('warn', 'TalkCfg', never[0], f'“{name}”没有登场就说话，立绘会直接出现在画面正中' + (f'，共 {len(never)} 处' if len(never) > 1 else '') + '。', kind='unseen', who=who, ids=never[:20])
            for t in [t for t in sorted(lines) if (who, t) in there_ and not any(x in lines and (who, x) in there_ for x in _before(t, talks, options, lines))][:3]:
                side = there_[who, t]
                found('warn', 'TalkCfg', t, f'从{quote(talks[str(lines[t])].get("content")) if lines[t] else "开头"}走到这里时，“{name}”不在场上，立绘会直接出现在画面正中；从其他分支走来时在场。', kind='unseen', who=who, ids=[t], **({'then': lines[t]} if side == 1 and len(_onward(talks.get(str(lines[t])) or {}, options)) == 1 else {}), **({'side': side} if side in (1, 2, 3) else {}))  # on the left they have to be turned round as well, which must not happen to somebody who stands there


def _before(line, talks, options, among):
    """Which of these lines lead straight to this one, past others of them."""
    return [t for t in among if t != line and line in _onward(talks.get(str(t)) or {}, options)]


def _shows_nothing(ctx, found):
    """Faces for people the game has one picture of, and the protagonist called by the name the game starts with. Only the eleven main
    people have faces in the original; everybody else needs pictures of the mod's own (ModFaceCfg)."""
    import craft
    drawn, faced, named = {int(k) // 1000 for k in ctx.rows('ModFaceCfg') if k.isdigit() and int(k) % 100}, {}, {}
    for key, row in ctx.rows('TalkCfg').items():
        if not key.isdigit():
            continue
        event = ctx.home.get(int(key)) or int(key) // 1000
        for a in row['roles'] if isinstance(row.get('roles'), list) else ():
            if isinstance(a, list) and len(a) > 2 and a[1] == 3000 and a[2] and a[0] not in drawn and a[0] not in craft.drawn():
                if ctx.has('PersonCfg', a[0]):
                    faced.setdefault(event, {}).setdefault(a[0], []).append(int(key))
        if re.search('白雨(?!出版社|制作组|工作室)', str(row.get('content') or '')):
            named.setdefault(event, []).append(int(key))
    for people in faced.values():
        lines = sorted({t for ts in people.values() for t in ts})
        found('warn', 'TalkCfg', lines[0], '、'.join(f'“{ctx.called("PersonCfg", w)}”' for w in people) + f'只有一张立绘，这里写的 {sum(map(len, people.values()))} 处表情画面都不会变化。', kind='one_picture', ids=lines[:20])
    for event, lines in named.items():
        found('warn', 'TalkCfg', lines[0], '台词写了主角的默认姓名“白雨”' + (f'，共 {len(lines)} 句' if len(lines) > 1 else '') + '。玩家改名后仍会这样显示。', kind='default_name', ids=lines[:20])


def _demands(ctx, found):
    """Conditions and effects that name something gone, and conditions that can never come true."""
    from studio_logic import when
    kinds = {'BookCfg': ('ItemCfg', '物品', '书籍'), 'ItemCfg': ('BookCfg', '书籍', '物品')}
    wanted = {'TalkCfg': {}, 'OptionCfg': {}}  # looked up in the original together, at the end
    called = {'EvtCfg': '事件', 'PersonCfg': '人物', 'ItemCfg': '物品', 'BookCfg': '书籍', 'TalkCfg': '对话', 'OptionCfg': '选项', 'IntentCfg': '目标', 'MapCfg': '地点', 'ActionCfg': '行动', 'PhoneMsgCfg': '短信', 'PersonStateCfg': '状态', 'TraitsCfg': '特质', 'CGCfg': 'CG'}

    judged = {}  # a mod writes the same few thousand commands again and again: each is judged once

    def gone(kind, row):
        """[(table, number)] this command names: dialogue is looked up later, of the rest only what does not exist."""
        places = {}
        for place, target in references.named(kind, row):
            places.setdefault(place, []).append(target)
        for place, targets in places.items():
            value = row[place]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0 or {'ToggleCfg', 'TextCfg'} & set(targets):
                continue  # switches and texts may be plain numbers the game accepts without a record
            if kind == 'effect' and row[0] == 60 and abs(row[1]) in (1, 2, 100) and (ctx.has('BookCfg', value) or ctx.has('ItemCfg', value)):
                continue  # what is given or taken away is told apart by its number, however it is written
            if targets[0] in wanted or ctx.known(' / '.join(targets)) and not ctx.has(' / '.join(targets), value):  # a table nobody has read (knowledge, achievements) says nothing about its records
                yield targets[0], int(value)

    def look(kind, table, key, field, rows):
        for row in rows if isinstance(rows, list) else ():
            mark = (kind, *row) if type(row) is list and all(type(v) in (int, float) for v in row) else None
            lost = judged.get(mark) if mark else None
            if lost is None:
                lost = tuple(gone(kind, row))
                if mark:
                    judged[mark] = lost
            for target, value in lost:
                where = f'“{field}”引用的{called.get(target, "内容")} {value} 已不存在。'
                if target in wanted:
                    wanted[target].setdefault(value, []).append((table, key, where))
                elif target in kinds and ctx.has(kinds[target][0], value):  # goods and books have commands of their own
                    other, is_, taken = kinds[target]
                    found('bad', table, key, f'“{field}”把{is_}“{ctx.called(other, value)}”（{value}）当作{taken}，不会生效。应改用{is_}的写法。', kind='item_or_book', field=field)
                else:
                    found('bad', table, key, where, kind='gone_record', field=field)
    for table in ctx.names():
        for name, title, kind in ctx.orders(table):
            for key, row in ctx.rows(table).items():
                if row.get(name):
                    look(kind, table, key, title, row[name])
    for table, idents in wanted.items():
        for ident in ctx.missing(table, idents):
            for place in idents[ident][:3]:
                found('bad', *place, kind='gone_record')
    counted = [t for some in references.templates()['condition'].values() for t in some if t.get('goal')]
    for table in ctx.names():
        story = table == 'EvtCfg'
        for name, title, kind in ctx.orders(table):
            for key, row in ctx.rows(table).items() if kind == 'condition' else ():
                rows = [r for r in _list(row.get(name)) if isinstance(r, list) and len(r) > 2] if row.get(name) else ()
                if not rows or story and int(key) in ctx.brought()['shown']:  # shown by a dialogue or a choice at once, whatever its conditions say
                    continue
                (rounds, timed), end = when(rows), '不会触发。' if story else '永远不会满足。'
                for r in rows if (table, name) != ('IntentCfg', 'demand') else ():
                    if any(all(int(i) < len(r) and r[int(i)] == v for i, v in t['match'].items()) for t in counted):
                        found('bad', table, key, ('' if story else f'“{title}”的') + f'条件“{ctx.say(r)}”从目标出现时开始计数，只能用作目标的完成要求，写在这里永远不成立。', kind='goal_only', field=title)
                pair = _clash(rows) if len(rows) > 1 else None
                if timed and not rounds:
                    found('bad', table, key, ('' if story else f'“{title}”的') + '时间条件互相矛盾，' + end + '（' + '；'.join(ctx.say(r) for r in rows if is_time(r)) + '）', kind='time_clash', field=title)
                elif story and any(r[:2] == [3, 1] and len(r) == 3 and str(r[2]) == key for r in rows):
                    found('bad', table, key, '触发条件要求本事件已经发生，不会触发。', kind='own_event')
                elif pair:
                    found('bad', table, key, f'{"触发条件" if story else f"“{title}”"}互相矛盾：{ctx.say(pair[0])}；{ctx.say(pair[1])}。{end}', kind='clash', field=title)


def _coming(ctx, found):
    """Events that are complete and never come: without a chance, without a turn, without anything that starts them, or
    shut out by another one that opens the same round."""
    import craft
    from studio_logic import span_text, when
    events, began, opening, still = ctx.rows('EvtCfg'), ctx.brought(), [], []
    drawn = {e for r in ctx.rows('ActionEvtCfg').values() for e in _ids(r.get('evts'))}  # the turns of chance of an action ask it, those an action always plays do not
    for key, row in events.items():
        kind, shown = row.get('type') or 0, int(key) in began['shown']
        if type(kind) not in (int, float):
            continue
        started = shown or int(key) in began['queued']
        if (not started and kind not in FREE or kind == 4 and int(key) in drawn) and not (row.get('rate') or 0) > 0 and not (_first(row, 'probability', 0) or 0) > 0:
            still.append((key, '触发概率为 0，不会触发。', 'no_chance'))
        if not started and kind != 4 and not (row.get('maxcount') or 0) >= 1:
            still.append((key, '最多触发次数为 0，不会触发。', 'no_turn'))
        if kind == WHEN['使用物品时'][0] and (thing := _one(ctx, ['ItemCfg'], row.get('npc'))) and thing.get('type') != 1:
            found('bad', 'EvtCfg', key, f'“{label(thing)}”不是消耗品，背包中不能使用，事件不会触发。', fix=f'save_records {{"set": {{"ItemCfg": {{"{row.get("npc")}": {{"type": 1, "btn": "使用"}}}}}}}}（btn 为按钮文字；使用后物品消失）。')
        if kind == WHEN['使用物品时'][0] and thing and thing.get('type') == 1 and when(row.get('condition') or [])[1] and len(when(row['condition'])[0]) < 61:  # BagMgr.UseItem takes the thing away before it asks for an event
            found('warn', 'EvtCfg', key, f'只在{span_text(row["condition"])}使用“{label(thing)}”时播放。其他时候使用，物品照样消耗，剧情不会播放。', fix=f'不限时间：update_event {{"event": {key}, "time": "不限"}}；需要限定时，改为到那时才给出这件物品。')
        if kind in NEEDS_CONDITION and not row.get('condition') and not (shown or started and kind and kind < 800):  # what comes out of the queue is asked for its condition once more
            still.append((key, '没有触发条件，也没有其他内容引出，不会播放。' if not started else '由其他剧情引出时仍需要触发条件，没有条件时不会播放。', 'no_condition'))
        if row.get('effect') and _ids(row.get('talkId')) and kind not in NO_LINES:
            found('warn', 'EvtCfg', key, '事件效果在含有对话时不会执行，应写在对话或选项的效果中。', kind='event_effect')
        if kind == WHEN['节日回合'][0] and not started and key not in ctx.store.catalog_rows('EvtCfg') and (taken := craft.festival(row, {int(k): r for k, r in events.items() if k.isdigit()})):
            found('bad' if taken[0] > 2 else 'warn', 'EvtCfg', key, taken[1] + '。', fix=f'update_event {{"event": {key}, "when": "必选事件按钮"}}。')
        if kind == 0 and not started and row.get('condition'):
            opening.append((key, row.get('weight') or 0, when(row['condition'])[0]))
    led = ctx.led([k for k, _, _ in still]) if still else {}
    for key, text, why in still:  # small talk, gifts, goals, another event's dialogue: whose lines are played there needs no trigger
        if not led.get(key, {}).get('plays'):
            found('bad', 'EvtCfg', key, text, kind=why)
    # CommonEvtMgr.NewRound: a weight above 0 takes up room, 10 in all, 0 needs all of it, and a negative one always fits.
    for n, (key, weight, rounds) in enumerate(opening):
        for other, taken, there in opening[:n] if weight >= 0 and len(rounds) == 1 else ():
            if taken > 0 and taken + (weight or 10) > 10 and there[:1] == rounds:
                found('bad', 'EvtCfg', key, f'与“{events[other].get("title") or other}”在同一回合开始时触发，两者的权重合计超过 10，只会出现先触发的一个。权重都为 0 时可依次出现。', kind='crowded', then=int(other))
                break


def _unlit(ctx, found):
    """A story that brings up an event of such a kind: CommonEvtMgr.NewRound empties the queue, and it is never played for that reason."""
    from studio_plot import LIT
    events = ctx.every('EvtCfg')
    for table in ('TalkCfg', 'OptionCfg'):
        for key, row in ctx.rows(table).items():
            for e in [*_list(row.get('effect')), *_list(row.get('effect2'))] if isinstance(row, dict) and (row.get('effect') or row.get('effect2')) else ():
                there = events.get(str(e[2])) if isinstance(e, list) and len(e) > 2 and e[:2] == [50, 100] else None
                if there and _amount(there.get('type')) not in LIT:  # taken from a list of their own when somebody is met, a thing is used or a round ends, never from the queue
                    found('bad', table, key, f'效果“后续触发事件「{there.get("title") or e[2]}」”不起作用：该事件的触发时机为“{kind_text(there)}”，不能由其他剧情引出。', kind='unlit', then=int(e[2]))


PHONE = [101, 1, 46]  # condition: the protagonist has a phone


def _without_phone(ctx, found):
    """Stories that ask for a text message, or send one, before there is a phone. RoleMgr.GetPhoneData() is empty until function 46 opens, and the
    game stops with an error: at every new round when an event asks for it, in the middle of the dialogue when a line sends it. Conditions
    are asked one after the other and the first that does not hold ends it, so having the phone has to be asked for first."""
    events, known = ctx.every('EvtCfg'), {}

    def safe(rows, end=None):
        return any(isinstance(r, list) and (r[:3] == PHONE or r[:2] == [3, 1] and len(r) == 3 and with_phone(str(r[2]))) for r in _list(rows)[:end])

    def with_phone(key):
        """Whether this event only comes when there is a phone."""
        if key not in known:
            known[key] = False
            known[key] = safe((events.get(key) or {}).get('condition'))
        return known[key]
    for table in ctx.names():
        if table == 'PhoneMsgCfg':  # looked at by the phone itself
            continue
        for name, title, kind in ctx.orders(table):
            head = [[3, 5], [3, -5]] if kind == 'condition' else [[23, 200]]
            for key, row in ctx.rows(table).items():
                rows = _list(row.get(name)) if row.get(name) else ()
                at = next((n for n, r in enumerate(rows) if isinstance(r, list) and len(r) > 2 and r[:2] in head), None)
                if at is None or kind == 'condition' and safe(rows, at) or table == 'OptionCfg' and name != 'precondition' and safe(row.get('precondition')):
                    continue
                if table in ('TalkCfg', 'OptionCfg') and key.isdigit():
                    line = int(key) if table == 'TalkCfg' else next((int(k) for k, r in ctx.rows('TalkCfg').items() if r.get('option') and int(key) in _ids(r['option'])), 0)
                    if with_phone(str(ctx.home.get(line) or line // 1000)):
                        continue
                if kind == 'condition':
                    found('bad', table, key, f'“{title}”中的“{ctx.say(rows[at])}”在主角没有手机时会使游戏报错' + ('，新回合无法正常开始' if table == 'EvtCfg' else '') + '。应在它之前加上“功能「手机」已开放”。', kind='needs_phone', field=name, value=[*rows[:at], PHONE, *rows[at:]])
                else:
                    found('bad', table, key, '主角没有手机时执行“发送手机消息”会使游戏报错，剧情停在这里。应改用短信的自动发送条件，或让整段剧情在取得手机后才出现。', kind='sends_without_phone', field=name, then=rows[at][2])


def _phone(ctx, found):
    """Text messages that never arrive: PhoneMgr sends a conversation from the message that ends in 01, when its condition holds."""
    rows = ctx.rows('PhoneMsgCfg')
    if not rows:
        return
    sent, answers = ctx.brought()['messages'], {i for r in ctx.every('PhoneMsgCfg').values() for i in _ids(r.get('next'))}
    for key, row in rows.items():
        ident, goes_on = int(key), next((ctx.every('PhoneMsgCfg').get(str(i)) for i in _ids(row.get('next'))[:1]), None)
        if (ident % 100 == 1 or ident in sent) and ident not in answers and row.get('role') and goes_on and goes_on.get('role') and row != ctx.store.catalog_rows('PhoneMsgCfg').get(key):
            found('bad', 'PhoneMsgCfg', key, f'首条短信之后须由主角回复，对方接着发的{quote(goes_on.get("content"))}不会出现。', kind='no_answer', fix=f'把两条合并为一条，或在中间加一条主角的回复：save_messages {{"message": {ident}}} 重写整段。')
        if ident in sent or ident in answers:
            continue
        if ident % 100 == 1:
            if not row.get('cond'):
                found('warn', 'PhoneMsgCfg', key, '没有发送条件，也没有剧情发送，玩家不会收到。', kind='unsent')
        elif row.get('cond'):
            found('bad', 'PhoneMsgCfg', key, '只有编号以 01 结尾的短信会按条件发送，玩家不会收到。', kind='misnumbered', fix=f'接在前一条短信之后：save_records 在那一条的 next 中写入 {ident}；单独发送：save_messages 新建一段相同内容的短信，再删除本条。')
        else:
            open_ = [r for k, r in rows.items() if int(k) // 100 == ident // 100 and int(k) < ident and not _ids(r.get('next')) and r.get('role') != row.get('role')]
            before = max(open_, key=lambda r: r['id'], default=None) if all(type(r.get('id')) is int for r in open_) else None
            found('warn', 'PhoneMsgCfg', key, '没有接在任何短信之后，玩家不会收到。' + (f'同一段短信中{quote(before.get("content"))}之后没有下文，可能应接在那里。' if before else ''), kind='loose_message', **({'then': before['id']} if before else {}))


def _amount(value):
    return value if type(value) in (int, float) else 0


QUEUED = {0, *range(801, 900), *range(901, 1000)}  # played from a queue that looks at their condition once more; other kinds appear as soon as a story puts them in


def _direct(link):
    """Whether this hand-over shows the event at once instead of queueing it."""
    return any(at.get('f') == 'nextEvtId' or isinstance(at.get('x'), list) and at['x'][1:2] == [1] for at in _list(link.get('at')))


def waiting(events, links, begun=(), first=None):
    """{event: why it can never come}: events that wait for each other, and those whose own time is over before what they wait for.

    events: {key: row}, links: what bench_api.event_links found, begun: events that something starts directly, whatever they ask for.
    `first` is filled with the first round in which each event can come. One that is switched off never does, and that is no fault of its own."""
    from studio_logic import NEVER as OFF, round_text, when
    from studio_plot import OPENING
    asks, users = {}, {}
    for l in links:
        to = str(l['to'])
        if l['kind'] not in ('after', 'option', 'line') or to not in events or str(l['from']) == to:
            continue
        for at in _list(l.get('at')):  # every place where it is written
            if at.get('t') == 'EvtCfg' and at.get('x'):
                asks.setdefault(to, {}).setdefault(repr(at['x']), set()).add(str(l['from']))
                users.setdefault(str(l['from']), set()).add(to)
    if not asks and first is None:
        return {}
    kind = lambda k: _amount((events.get(k) or {}).get('type'))
    begun = {str(b) for b in begun} | {str(l['to']) for l in links if l['kind'] == 'next' and (kind(str(l['to'])) not in QUEUED or _direct(l))}
    first, title = {} if first is None else first, lambda k: '“' + str((events.get(k) or {}).get('title') or '未命名事件') + '”'
    # What is chosen when a round begins has to wait for the next round. Something of this mod that came first in round 1 may do so.
    after = lambda k: 1 if kind(k) in OPENING else 0
    spans = {k: when(r.get('condition') if isinstance(r, dict) and isinstance(r.get('condition'), list) else []) for k, r in events.items()}
    off = {k for k, r in events.items() if isinstance(r, dict) and OFF in _list(r.get('condition')) and k not in begun}

    def known(froms):
        """The first round in which one of these has come; events of the original game are taken to come."""
        return min((1 if f not in events else first[f] for f in froms if f not in events or f in first), default=None)

    queue = collections.deque(events)
    while queue:
        key = queue.popleft()
        if key in off:
            continue
        rounds, timed = spans[key]
        needs = [] if key in begun else [known(froms) for froms in asks.get(key, {}).values()]
        if None in needs:
            continue
        early = max((n + (after(key) if any(f in events for f in froms) else 0) for n, froms in zip(needs, asks.get(key, {}).values())), default=1)
        got = 1 if key in begun else next((r for r in (rounds if timed else range(1, 62)) if r >= early), None)
        if got and got < first.get(key, 99):
            first[key] = got
            queue.extend(users.get(key, ()))
    lost = {k: [froms for froms in asks[k].values() if known(froms) is None] for k in asks if k not in first and k not in off and (spans[k][0] or not spans[k][1])}
    holds = {k: {f for froms in steps for f in froms} for k, steps in lost.items()}

    def behind(key):
        seen, todo = set(), [key]
        while todo:
            for f in holds.get(todo.pop(), ()):
                if f not in seen:
                    seen.add(f)
                    todo.append(f)
        return seen
    reach, out = {k: behind(k) for k in list(holds)[:400]}, {}
    for key in reach:
        ring = [k for k in reach[key] if k != key and key in reach.get(k, ())]
        if ring:
            out[key] = '与' + '、'.join(map(title, sorted(ring, key=lambda k: k not in holds[key])[:3])) + '互相等待，都不会触发。'
        elif lost[key]:
            out[key] = '要等' + '或'.join(map(title, sorted(lost[key][0])[:3])) + ('先发生，而该事件已停用。' if lost[key][0] <= off else '先发生，而该事件不会触发。')
        else:
            late = max(asks[key].values(), key=lambda froms: known(froms))
            same = known(late) in (spans[key][0] if spans[key][1] else range(1, 62))
            out[key] = '要等' + '或'.join(map(title, sorted(late)[:3])) + f'先发生，最早在{round_text(known(late))}，' + ('而本事件只在当回合开始时检查条件，已经错过，不会触发。' if same else '晚于本事件的触发时间，不会触发。')
    return out


def _waiting(ctx, links, first=None):
    events, began = {k: r for k, r in ctx.rows('EvtCfg').items() if isinstance(r, dict)}, ctx.brought()
    begun = began['shown'] | {i for i in began['queued'] if _amount((events.get(str(i)) or {}).get('type')) not in QUEUED}
    return waiting(events, links, begun, first) if first is not None or waiting(events, links) else {}


def _held_up(ctx, found, links, first):
    for key, text in _waiting(ctx, links, first).items():
        found('bad', 'EvtCfg', key, text, kind='ring' if '互相等待' in text else 'too_late' if '最早在' in text else 'waits_in_vain')


NEVER = {'time_clash', 'own_event', 'clash', 'goal_only', 'no_chance', 'no_turn', 'no_condition', 'crowded', 'ring', 'too_late', 'waits_in_vain', 'either'}  # an event of which one of these is said never comes


def never(store, project_id, api, changes):
    """What the check would say about events that never come if this were written: [issue]. `changes`: {table: {'set': {number: row}, 'remove': [numbers]}}."""
    import bench_api
    issues = []

    def found(level, table, ident, problem, **more):
        if table == 'EvtCfg' and more.get('kind') in NEVER:
            issues.append({'level': level, 'table': table, 'id': str(ident), 'name': label(ctx.rows(table).get(str(ident)) or {}), 'problem': problem, **more})
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        ctx, story = Context(store, project, api), bench_api._story(store, project, api, changes)
        ctx.local.update(story[0])
        ctx.load()
        ctx.home = {int(k): str(v[0]) for k, v in story[2].items() if v and str(k).isdigit()}
        first, links = {}, bench_api.links_of(store, project_id, api, story)['links']
        _demands(ctx, found)
        _coming(ctx, found)
        _held_up(ctx, found, links, first)
        _entangled(ctx, found, links, first)
    return issues


def _entangled(ctx, found, links, first):
    """What single events do not show: two of which only one ever happens and that are both asked for, posts and messages that are
    over before their story comes, switches nobody turns on, chances and repetitions that change nothing."""
    from studio_logic import kind_text, round_text, span_text, when
    from studio_plot import AGAIN, SURE, asked
    talks, events = ctx.rows('TalkCfg'), {k: r for k, r in ctx.rows('EvtCfg').items() if isinstance(r, dict)}
    title = lambda k: f'“{(events.get(str(k)) or {}).get("title") or k}”'
    asker = {o: int(t) for t, r in talks.items() if isinstance(r, dict) and r.get('option') and t.isdigit() for o in _ids(r['option']) if o not in ENDINGS}
    home = lambda t: str(ctx.home.get(t) or (t // 1000 if t else 0))
    owner = lambda code, v: str(v) if code == 1 else home(asker.get(v, 0)) if code == 2 else home(v)
    ctx.first, ctx.owner = first, lambda code, v: str(v // 100) if code == 2 and v not in asker else owner(code, v)
    needs, shut, picks = {}, {}, {}  # {event: the events it cannot come without}, {event: those that shut it out}, {event: the options it cannot come without}
    for key, row in events.items():
        for c in _list(row.get('condition')):
            got = asked(c)
            if got and len(set(got[2])) == 1:
                at = owner(got[0], got[2][0])
                if at in events and at != key:
                    (needs if got[1] else shut if got[0] == 1 else {}).setdefault(key, {})[at] = True
                if got[1] and got[0] == 2 and got[2][0] in asker:
                    picks.setdefault(key, set()).add(got[2][0])
    never = {}  # {event: why}, those that ask for such a pair; whoever waits for them is right again when they are
    for key in needs if shut or picks else ():
        all_, todo = {key}, [key]
        while todo:
            fresh = set(needs.get(todo.pop(), ())) - all_
            all_ |= fresh
            todo += fresh
        pairs = [(a, b) for a in all_ if a in shut for b in shut[a] if b in all_ and b not in needs.get(a, ())]  # one event that asks for both by itself has been named already
        # `a` has to come before `b`: because b asks for it, or because a is shut out by b. A circle that needs the second kind can never be walked.
        for a, b in pairs:
            seen, todo = set(), [a]
            while todo and b not in seen:
                at = todo.pop()
                fresh = {*set(needs.get(at, ())) & all_, *[x for x, y in pairs if y == at]} - seen
                seen |= fresh
                todo += fresh
            if b in seen:
                asked_ = [k for k in needs.get(key, ()) if k in (a, b)]
                both = asked_ + [k for k in (a, b) if k not in asked_]
                never[key] = (all_, f'要求{title(both[0])}与{title(both[1])}都发生过，而两者互斥，同一局只会发生其中一个，不会触发。', {'ids': [int(k) for k in both]} if len(asked_) == 2 else {})
                break
        lines = {}
        for o in {o for e in all_ if e in picks for o in picks[e]}:
            lines.setdefault(asker[o], set()).add(o)
        for t, options in lines.items():
            if len(options) > 1 and not _amount((events.get(home(t)) or {}).get('maxcount')) > 1:
                words = '”与“'.join(str((ctx.rows('OptionCfg').get(str(o)) or {}).get('content') or o)[:16] for o in sorted(options))
                never[key] = (all_, f'要求{title(home(t))}中的“{words}”都选过，两者是同一处的选项，只能选一个，不会触发。', {'options': sorted(options)} if options <= picks.get(key, set()) else {})
    for key, (all_, text, more) in never.items():
        if not any(k in never for k in all_ - {key}):
            found('bad', 'EvtCfg', key, text, kind='either', **more)
    for key, row in events.items():
        code, times, native = _amount(row.get('type')), _amount(row.get('maxcount')), ctx.store.catalog_rows('EvtCfg').get(key) or {}
        if times > 1 and any(asked(c) == (1, False, [int(key)]) for c in _list(row.get('condition'))) and not native:
            found('warn', 'EvtCfg', key, f'每局最多触发次数为{"不限" if times >= AGAIN else f" {times}"}，而条件要求本事件未触发过，只会出现一次。', kind='once')
        if code in SURE and 0 < _amount(row.get('rate')) < 1 and row['rate'] != native.get('rate'):
            found('warn', 'EvtCfg', key, f'触发概率 {round(row["rate"] * 100)}% 对“{kind_text(row)}”不起作用，条件满足就会触发。', kind='no_dice', share=row['rate'])
    for key, row in ctx.rows('ActionEvtCfg').items():
        for e in _ids(row.get('evts')):
            if str(e) in events and (events[str(e)].get('type') or 0) != 4 and not event_callers.idle(events[str(e)]):  # without a trigger of its own the action is how it comes
                found('warn', 'EvtCfg', str(e), f'触发时机为“{kind_text(events[str(e)])}”，但仍在行动“{ctx.called("ActionCfg", int(key))}”的随机剧情中，执行该行动时也会出现。', kind='bound', when=kind_text(events[str(e)]))
    for table in ctx.names():
        for name, label_, kind in ctx.orders(table) if table not in ('TalkCfg', 'OptionCfg', 'EvtCfg') else ():
            for key, row in ctx.rows(table).items() if kind == 'condition' else ():
                rows = _list(row.get(name))
                (rounds, timed), waits = when(rows), [(got, [owner(got[0], v) for v in got[2]]) for c in rows for got in [asked(c)] if got and got[1]]
                waits = [(min(first[w] for w in at), at) for _, at in waits if at and all(w in events and w in first for w in at)]
                if timed and rounds and waits and rounds[-1] < max(waits)[0]:
                    late = max(waits)
                    found('bad', table, key, f'“{label_}”的时间为{span_text(rows)}，那时{"或".join(map(title, late[1]))}还没有发生（最早{round_text(late[0])}），不会出现。', kind='too_early', field=label_)
    mine = {int(k) for k, r in ctx.rows('ToggleCfg').items() if k.isdigit() and not _list(r.get('cond'))}
    wanted = {}
    for key, row in events.items():
        for c in _list(row.get('condition')):
            if isinstance(c, list) and c[:2] == [100, 10] and len(c) > 2 and c[2] in mine:
                wanted.setdefault(int(c[2]), []).append(key)
    if wanted:
        turned = {int(e[2]) for table in ctx.names() for name, _, kind in ctx.orders(table) if kind == 'effect' for r in ctx.rows(table).values() for e in _list(r.get(name)) if isinstance(e, list) and e[:2] == [100, 10] and len(e) > 2 and type(e[2]) in (int, float)}
        spare = _idle(ctx, turned) if any(switch not in turned for switch in wanted) else {}

        def before(key):
            all_, todo = set(), [key]
            while todo:
                fresh = set(needs.get(todo.pop(), ())) - all_
                all_ |= fresh
                todo += fresh
            return all_
        for switch, keys in wanted.items():
            for key in keys if switch not in turned else ():
                near = _meant(ctx, switch, spare, before(key))
                found('bad', 'EvtCfg', key, f'条件要求开关“{ctx.switch(switch)}”已开启，而没有任何剧情开启它，不会触发。' + (f'“{ctx.switch(near)}”（{near}）由{title(spare[near][0]) if spare[near] else "剧情"}开启，却没有任何地方判断，可能应改为它。' if near else ''), kind='switch', switch=switch, **({'then': near} if near else {}))


def _idle(ctx, turned):
    """{switch: [events that turn it on]} of those that nothing ever asks for."""
    asks = {abs(c[2]) for table in ctx.names() for name, _, kind in ctx.orders(table) if kind == 'condition' for r in ctx.rows(table).values() for c in _list(r.get(name)) if isinstance(c, list) and len(c) > 2 and c[0] == 100 and type(c[2]) in (int, float)}
    out = {}
    for table in ('TalkCfg', 'OptionCfg'):
        for key, row in ctx.rows(table).items():
            for e in [*_list(row.get('effect')), *_list(row.get('effect2'))] if row.get('effect') or row.get('effect2') else ():
                if isinstance(e, list) and e[:2] == [100, 10] and len(e) > 2 and e[2] in turned and e[2] not in asks:
                    event = ctx.home.get(int(key)) if table == 'TalkCfg' else str(int(key) // 100)
                    out.setdefault(int(e[2]), []).extend([event] if event in ctx.rows('EvtCfg') else [])
    return out


def _meant(ctx, switch, spare, before):
    """The switch that was probably meant: turned on in a chapter this one waits for, or called nearly the same."""
    import difflib
    near = [s for s, at in spare.items() if set(at) & before]
    if len(near) == 1:
        return near[0]
    return next((s for s in near or spare if difflib.SequenceMatcher(None, ctx.switch(s), ctx.switch(switch)).ratio() >= .6), None)


def _values(ctx, files):
    """Everything that shows only in the values themselves, in one pass over all of them: (whole numbers written with a
    fraction, pictures and sounds of this mod that a record names and the folder does not hold, files named without the way to them)."""
    package, there, broken, lost, loose = {ctx.project.package.casefold(), ctx.project.path.name.casefold()}, {}, [], [], []

    def part(value):
        if type(value) is float:
            return value
        if type(value) is list:
            for item in value:
                if type(item) in (float, list):
                    got = part(item)
                    if got is not None:
                        return got
        return None

    def missing(text):
        parts = text.replace('\\', '/').split('/', 2)
        if len(parts) < 3 or parts[0].casefold() != 'mods' or parts[1].casefold() not in package:
            return False
        name = parts[2]
        if name not in there:  # the listing of the folders answers at once; only what is not in it is looked up on the disk
            there[name] = any(name.casefold() + end in files for end in ENDS) or any((ctx.project.path / (name + end)).is_file() for end in ENDS)
        return not there[name]
    for table in ctx.names():
        rows = ctx.rows(table)
        fields = {f['name']: f.get('label') or f['name'] for f in ctx.store.table_schema(table).get('fields', []) if isinstance(f, dict) and re.fullmatch(r'(list<)*int>*', str(f.get('type')))} if rows else {}
        for key, row in rows.items():
            for name, value in row.items():
                if not value:
                    continue
                kind = type(value)
                if kind is str:
                    if value[:4].lower() == 'mods':
                        if missing(value):
                            lost.append((table, key, name, value))
                    elif name in PICTURES and FILE.search(value):  # the original's own names have no ending
                        loose.append((table, key, name, value))
                elif kind is list:
                    for item in value:
                        if type(item) is str and item[:4].lower() == 'mods' and missing(item):
                            lost.append((table, key, name, item))
                        elif type(item) is str and name in PICTURES and FILE.search(item) and item[:4].lower() != 'mods':
                            loose.append((table, key, name, item))
                    if name in fields and (got := part(value)) is not None:
                        broken.append((table, key, name, fields[name], got, value))
                elif kind is float and name in fields:
                    broken.append((table, key, name, fields[name], value, value))
    return broken, lost, loose


def _alike(files):
    """Finds files of the mod whose names are nearly a given one: another ending, another folder, a stroke or a blank too many.
    With hundreds of files gone only the first ones are looked for that closely."""
    import difflib
    bare = lambda path: re.sub(r'[\s_\-—·.()（）]+', '', FILE.sub('', re.split(r'[\\/]', path)[-1])).casefold()
    sound, names, close = re.compile(r'\.(ogg|mp3|wav)$', re.I), {True: {}, False: {}}, [60]
    for path in files.values():
        names[bool(sound.search(path))].setdefault(bare(path), []).append(path)

    def near(text):
        wanted, there = bare(text), names[bool(sound.search(text))]
        close[0] -= wanted not in there
        return [p for n in ([wanted] if wanted in there else difflib.get_close_matches(wanted, there, 3, .6) if close[0] >= 0 else ()) for p in there[n]][:3]
    return near


def _references(ctx, found):
    """Fields that name another record, read from the game's own table definitions."""
    for key, row in ctx.rows('InteractCfg').items():
        if isinstance(row.get('npc'), int) and row['npc'] > 0 and not ctx.has('PersonCfg', row['npc']):
            found('bad', 'InteractCfg', key, f'闲聊人物 {row["npc"]} 已不存在。')
    for table, fields in references.PAIRS.items():  # lists of small lists, of which one place is a number: the comments of a post, who liked it
        for key, row in ctx.rows(table).items() if table != 'TalkCfg' else ():
            for name, places in fields.items():
                for item in _list(row.get(name)):
                    for place, target in places:
                        if isinstance(item, list) and len(item) > place and type(item[place]) in (int, float) and item[place] > 0 and not ctx.has(target, item[place]):
                            title = next((f.get('label') for f in ctx.store.table_schema(table).get('fields', []) if isinstance(f, dict) and f.get('name') == name), None) or name
                            found('bad', table, key, f'“{title}”中的{ {"KZoneCommentCfg": "评论", "PersonCfg": "人物"}.get(target, "内容") } {int(item[place])} 已不存在。', kind='gone_record', field=title)
    for table in ctx.names():
        if table in ('TalkCfg', 'OptionCfg'):
            continue
        rows = ctx.rows(table)
        if not rows:
            continue
        for field in ctx.store.table_schema(table).get('fields', []):
            target = (field.get('range') or {}).get('table') if isinstance(field, dict) else None
            if not target or target in ('TalkCfg', 'OptionCfg') or field['name'] == 'id':
                continue
            target = 'ItemCfg / BookCfg' if target == 'ItemCfg' else target  # a book is an item: 肖清雅 owns number 3308
            if not ctx.native or not any(ctx.store.catalog_rows(t) or ctx.rows(t) for t in re.split(r'\s*/\s*', target)):
                continue
            for key, row in rows.items():
                value = row.get(field['name'])
                for item in value if isinstance(value, list) else [value]:
                    if isinstance(item, (int, float)) and not isinstance(item, bool) and item > 0 and not ctx.has(target, item):
                        found('bad', table, key, f'“{field.get("label") or field["name"]}”指向的内容 {int(item)} 已不存在。')


def run(store, project_id, api):
    """Reading happens under the lock, thinking outside it: pages open and saves go through while a big mod is examined.
    Several windows that ask for the same state of a mod share one examination."""
    import save_all
    from bench_api import at_once
    for last in (False, False, True):
        try:
            project = store.project(project_id)
            return at_once(('check', project_id, store.revision(project), save_all.live_stamp(project)), lambda: _run(store, project_id, api), store.lock)
        except api.ApiError as error:  # saved in the meantime: look at the new state
            if last or error.code != 'conflict':
                raise


def _media(folder):
    """(a mark that changes with the names, sizes and times of the pictures and sounds, so that a file that was just added
    counts at the next look; {their names inside the mod in small letters: the names as they are})."""
    out, todo = [], [str(folder / name) for name in ('Textures', 'Audios')]
    while todo:
        try:
            with os.scandir(todo.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        todo.append(entry.path)
                    else:
                        state = entry.stat(follow_symlinks=False)
                        out.append((entry.path, state.st_size, state.st_mtime_ns))
        except OSError:
            continue
    skip = len(str(folder)) + 1
    return hash(tuple(sorted(out))), {path[skip:].replace('\\', '/').casefold(): path[skip:].replace('\\', '/') for path, _, _ in out}


def _run(store, project_id, api):
    import save_all
    media, files = _media(store.project(project_id).path)
    with store.lock, store.catalog_scope():
        project = store.project(project_id)
        revision = store.revision(project)
        stamp = (project_id, revision, str(store.table_stamp()), save_all.live_stamp(project), media)
        with _lock:
            if stamp in _cache:
                return _cache[stamp]
        ctx = Context(store, project, api)
        ctx.load()
    issues, seen = [], set()

    def found(level, table, ident, problem, **more):
        key = (table, str(ident), problem)
        if key in seen or len(issues) >= LIMIT:
            return
        seen.add(key)
        name = label(ctx.rows(table).get(str(ident)) or {}) or (ctx.called('ItemCfg / BookCfg', ident) if table == 'ShopCfg' else '')  # goods carry the name of the thing they are
        issues.append({'level': level, 'table': table, 'id': str(ident), 'name': name, 'problem': problem, **more})

    with store.catalog_scope():
        import config_doctor
        report, _ = config_doctor.inspect(store, project_id, api)
        for item in report['issues']:
            issues.append({'level': 'bad', 'file': item['path'], 'name': item['path'].rsplit('/', 1)[-1], 'problem': item['message'], 'repairable': bool(item.get('fixable'))})
        for path in [p for p in getattr(api, 'damaged_notes', {}) if str(project.path) in p]:
            issues.append({'level': 'warn', 'file': 'StudentAgeStudio/' + re.split(r'[\\/]', path)[-1], 'name': re.split(r'[\\/]', path)[-1], 'problem': '编辑记录已损坏，已按空内容处理。原文件保存在 StudentAgeStudio/Backups/damaged。', 'repairable': False})
        _story(ctx, found)
        _stage(ctx, found)
        _shows_nothing(ctx, found)
        _references(ctx, found)
        broken, lost, loose = _values(ctx, files)
        for table, key, name, field, got, whole in broken:  # the game drops the whole row then, 5.0 included
            found('bad', table, key, f'“{field}”应为整数，当前写作 {got}，游戏会忽略整条内容。', kind='fraction', name_of=name, value=whole)
        _demands(ctx, found)
        _coming(ctx, found)
        _unlit(ctx, found)
        _phone(ctx, found)
        _without_phone(ctx, found)
        import bench_api
        first, links = {}, bench_api.event_links(store, project_id, api)['links']
        _held_up(ctx, found, links, first)
        _entangled(ctx, found, links, first)
        alike = _alike(files)
        for table, key, field, text in [*lost, *loose][:LIMIT]:
            near = alike(text)
            told = f'文件“{re.split(r"[\\/]", text)[-1]}”不在模组中，游戏中无法显示或播放。' if text[:4].lower() == 'mods' else f'“{text}”不是素材的完整路径，游戏中无法显示或播放。'
            found('bad', table, key, told + (f'模组文件夹中有名称相近的{"、".join("“" + n + "”" for n in near)}。' if near else ''), kind='file', field=field, value=ctx.rows(table)[key].get(field), **({'files': near} if near else {}))
        for table, rule in RULES.items():
            for key, row in ctx.rows(table).items():
                try:
                    for level, problem, *more in rule(row, ctx):
                        found(level, table, key, problem, **(more[0] if more else {}))
                except (TypeError, ValueError, AttributeError, KeyError, IndexError):
                    found('bad', table, key, '数据格式有误，游戏可能无法读取。')
        if ctx.rows('EndingPartCfg'):
            import ending_rules
            try:
                notes = ending_rules.check(store, {'projectId': project_id, 'rows': ctx.rows('EndingPartCfg')}, api)['notes']
            except api.ApiError:  # one of the tables it reads is damaged and already named above
                notes = []
            for note in notes:
                found('warn', 'EndingPartCfg', note['id'], note['problem'], **({'fix': note['fix']} if 'fix' in note else {'fix': note['call']} if 'call' in note else {}))
        titles, asked = ctx.rows('EvtCfg'), {int(o): int(k) for k, r in ctx.rows('TalkCfg').items() if r.get('option') and k.isdigit() for o in _ids(r['option']) if o not in ENDINGS}
        for i in issues:  # a line and an option belong to a story: its name says more than their numbers
            if i.get('table') == 'OptionCfg' and i['id'].isdigit() and int(i['id']) in asked:
                i.setdefault('line', asked[int(i['id'])])
            line = i.get('line') or (asked.get(int(i['id'])) if i.get('table') == 'OptionCfg' and i['id'].isdigit() else int(i['id']) if i.get('table') == 'TalkCfg' and i['id'].isdigit() else None)
            event = ctx.home.get(line) or (str(line // 1000) if line and str(line // 1000) in titles else None)
            if event:
                i.update(event=int(event), eventName=titles[str(event)].get('title') or '')
        issues.sort(key=lambda i: i['level'] != 'bad')
        result = {'revision': revision, 'issues': issues, 'bad': sum(i['level'] == 'bad' for i in issues), 'warn': sum(i['level'] != 'bad' for i in issues), 'more': len(issues) >= LIMIT}
        with _lock:
            _cache.clear()
            _cache[stamp] = result
        return result
