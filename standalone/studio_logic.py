"""Time, conditions and effects in an author's words: "from grade 7 to 9" becomes condition rows, rows become sentences,
and rows the game cannot read are found before they are saved."""
import functools
import json
import re
from pathlib import Path

from studio_agent import AgentError, number

HERE = Path(__file__).resolve().parent


# ── time ── the game counts 61 rounds from spring 2001 to graduation in 2013
GRADES = ['学前', '一年级', '二年级', '三年级', '四年级', '五年级', '六年级', '初一', '初二', '初三', '高一', '高二', '高三']
YOUNG, OLD = ['春', '夏', '秋', '冬'], ['秋', '冬', '寒假', '春', '夏', '暑假']
SEASON = {1: ['春'], 2: ['夏'], 3: ['秋'], 4: ['冬'], 5: ['寒假'], 6: ['暑假'], 201: ['夏', '暑假'], 401: ['冬', '寒假'], 501: ['寒假', '暑假']}
FIRST_MONTH = {'春': 3, '夏': 6, '秋': 9, '冬': 12, '寒假': 1, '暑假': 7}


def grade_of(r):
    return 0 if r < 3 else (r - 3) // 4 + 1 if r < 27 else min(12, 7 + (r - 27) // 6)


def season_of(r):
    if r < 27:
        return 2001 + (r - 1) // 4, YOUNG[(r - 1) % 4]
    i, y = (r - 27) % 6, 2007 + (r - 27) // 6
    return (y + 1 if i > 1 else y), OLD[i]


def round_text(r):
    year, season = season_of(r)
    return f'{year}年{season}（{GRADES[grade_of(r)]}）'


def _months(r):
    season = season_of(r)[1]
    return {'春': [3, 4, 5], '秋': [9, 10, 11]}.get(season) or ({'夏': [6, 7, 8], '冬': [12, 1, 2]} if r < 27 else {'夏': [6], '暑假': [7, 8], '冬': [12], '寒假': [1, 2]}).get(season, [])


def _month(r):
    year, season = season_of(r)
    return year, FIRST_MONTH[season]


def _age(r):
    year, month = _month(r)
    return year - 1996 + (10 + month) / 12 if month < 3 else year - 1995 + (month - 2) / 12


# The same rules as TIME in desk-store.js: whatever the window takes for a time is one here as well.
TIME = {
    (1, 0): lambda x, r: season_of(r)[0] == 1995 + x[2] and (x[3] + 1) % 12 + 1 in _months(r), (1, 1): lambda x, r: _age(r) >= x[2], (1, 2): lambda x, r: _age(r) <= x[2], (1, 3): lambda x, r: x[2] <= _age(r) <= x[3],
    (1, 12): lambda x, r: {0: grade_of(r) == x[3], 1: grade_of(r) >= x[3], -1: grade_of(r) <= x[3], 101: len(x) > 4 and x[3] <= grade_of(r) <= x[4]}.get(x[2], False),  # what the game does not know never holds
    (1, 20): lambda x, r: r < 27 if x[2] == 1 else x[2] == 2 and r >= 27, (2, 0): lambda x, r: r == x[2], (2, 100): lambda x, r: r >= x[2], (2, -100): lambda x, r: r < x[2],
    (2, 8): lambda x, r: ('假' in season_of(r)[1]) == (x[2] > 0), (2, 4): lambda x, r: season_of(r)[1] in SEASON.get(x[2], []), (2, -4): lambda x, r: season_of(r)[1] not in SEASON.get(x[2], []),
    (2, 3): lambda x, r: season_of(r)[0] == x[2] and season_of(r)[1] in SEASON.get(x[3], []), (2, 10): lambda x, r: season_of(r)[0] == x[2], (2, 20): lambda x, r: x[2] <= season_of(r)[0] <= x[3],
    (2, 1): lambda x, r: x[2] in _months(r), (2, 11): lambda x, r: season_of(r)[0] == x[2] and x[3] in _months(r),
    (2, 110): lambda x, r: season_of(r)[0] * 12 + FIRST_MONTH[season_of(r)[1]] >= x[2] * 12 + x[3],
    (2, 30): lambda x, r: season_of(r)[0] * 12 + FIRST_MONTH[season_of(r)[1]] >= x[2] * 12 + {5: 1, 1: 3, 2: 6, 6: 7, 3: 9, 4: 12}.get(x[3], 1), (2, 12): lambda x, r: x[2] % 2 == season_of(r)[0] % 2,
}


def is_time(row):
    return isinstance(row, list) and len(row) > 2 and (row[0], row[1]) in TIME


def when(condition):
    """(rounds this condition allows, whether it says anything about time)."""
    rows = [x for x in condition or [] if is_time(x)]
    try:
        out = list(_allowed(tuple(map(tuple, rows))))
    except TypeError:  # something that is no number: worked out without remembering it
        out = list(_allowed.__wrapped__(rows))
    return out, bool(rows)


@functools.lru_cache(4096)
def _allowed(rows):
    out = []
    for r in range(1, 62):
        try:
            if all(TIME[(x[0], x[1])](x, r) for x in rows):
                out.append(r)
        except (IndexError, TypeError):
            continue
    return out


def span_text(condition):
    """When it can happen. Turns in between that are left out are said: every winter of two years is not one year from winter to winter."""
    rounds, timed = when(condition)
    if not timed:
        return ''
    if len(rounds) < 2:
        return round_text(rounds[0]) if rounds else '时间条件互相矛盾，永远不会出现'
    left, season = [r for r in range(rounds[0], rounds[-1]) if r not in rounds], lambda r: season_of(r)[1]
    whole = f'{round_text(rounds[0])} 至 {round_text(rounds[-1])}'
    if not left:
        return whole
    if all('假' in season(r) for r in left) and not any('假' in season(r) for r in rounds):
        return whole + '，寒暑假除外'
    if len(rounds) < 5:
        return '、'.join(map(round_text, rounds))
    mine = list(dict.fromkeys(map(season, rounds)))
    return whole + (f'，仅{"、".join(mine)}' if not set(mine) & set(map(season, left)) else f'，其间共 {len(rounds)} 个回合')


def _grade(value):
    if isinstance(value, str) and value.strip() in GRADES:
        return GRADES.index(value.strip())
    if isinstance(value, bool) or not str(value).strip().isdigit() or not 0 <= int(value) <= 12:
        raise AgentError(f'年级无效：{value!r}。请写 1 至 12 或名称，如“初一”。')
    return int(value)


NAMED = '|'.join(GRADES)


def agreed(text):
    """A year and a grade in one breath have to go together: whoever writes “2012年春（高三）” is a year out with one of the two, and only they know with which."""
    text = str(text).strip()
    years, grades = set(re.findall(r'(20\d\d) ?年', text)), [g for g in GRADES if g in text]
    if len(years) != 1 or len(grades) != 1 or re.search(f'升[上入]?{grades[0]}|{grades[0]}(?:毕业|开学)?[之以]?[前后]', text):
        return
    year, grade, season, month = years.pop(), grades[0], re.search('寒假|暑假|[春夏秋冬]', text), re.search(r'(?<!\d)(1[0-2]|[1-9]) ?月', text)
    if month and int(month[1]) < 3 and int(year) < 2008:  # 小学 has these months in the winter of the year before
        return
    said = f'{int(month[1])}月' if month else season[0] if season else ''
    dated, taught = rounds_of(f'{year}年{said}'), rounds_of(grade + said)
    if dated and not any(GRADES[grade_of(r)] == grade for r in dated):
        name = lambda r: '{}年{}'.format(*season_of(r))
        raise AgentError(f'时间“{text}”前后不符：{year}年{said}是{"、".join(dict.fromkeys(GRADES[grade_of(r)] for r in dated))}' + (f'，{grade}{f"的{said}{"天" * (len(said) == 1)}" if said else ""}是{name(taught[0])}{f"至{name(taught[-1])}" if len(taught) > 1 else ""}' if taught else '') + f'。只写其中一种：“{year}年{said}”或“{grade}{said}”。')


def rounds_of(value):
    """The rounds somebody means by “高一”, “2010年秋”, “高一春”, “2010年12月”, {"year": 2010, "season": "冬"} or a number."""
    if isinstance(value, dict):
        return when(time_rows(value))[0]
    agreed(value)
    text = re.sub(rf'({NAMED})(?=20\d\d)', r'\1 ', re.sub(rf'(?<=[年季天春夏秋冬假月])(?={NAMED})', ' ', str(value).strip()))
    text, more = re.match(r'([^\s（(]*)[\s（(]*([^）)，,、；;]*)', text).groups()  # “2010年秋（高一）” is how the tools write it themselves
    said = re.compile(rf'(?:(\d{{4}})年?(?:度|级)?|({NAMED}))的?(?:(\d{{1,2}})月|(春|夏|秋|冬|寒假|暑假)(?:天|季|季学期)?|(上|下)(?:学期|半学期))?')
    beside = said.fullmatch(more)
    found = said.fullmatch(text) or not text.isdigit() and beside  # “开学那天（2008年秋）”
    if not found or isinstance(value, bool):
        return [r for r in [int(text)] if 1 <= r <= 61] if text.isdigit() else []

    def fits(r, m):
        year, grade, month, season, half = m.groups()
        return (season_of(r)[0] == int(year) if year else GRADES[grade_of(r)] == grade) and (not month or int(month) in _months(r)) and (not season or season_of(r)[1] == season or r < 27 and {'寒假': '冬', '暑假': '夏'}.get(season) == season_of(r)[1]) and (not half or season_of(r)[1] in (('秋', '冬', '寒假') if half == '上' else ('春', '夏', '暑假')))
    closer = beside and (found[1] and not any(found.groups()[2:]) or any(beside.groups()[2:]))  # “2012年（高三）” and “高三（2012年秋）” mean less than their first word, “初二（2008年）” the whole grade
    return [r for r in range(1, 62) if fits(r, found) and (not closer or fits(r, beside))]


def _round(value, label, last=False):
    found = rounds_of(value)
    if not found:
        raise AgentError(f'触发时间的 {label}“{value}”无效。可写回合 1 至 61，或“2010年秋”“高一”“高一春”。')
    return found[-1 if last else 0]


ANYTIME = ('不限', '无', 'none', '任意', '任何时间', '随时')  # no condition about time, as the tools write it themselves


def time_spec(text):
    """“初一至初三”, ["初一", "初三"], “2010年秋 至 高二春”, “2008年秋” as the object they stand for; anything else as it came."""
    if isinstance(text, list) and 0 < len(text) < 3 and all(isinstance(v, str) for v in text):
        text = '至'.join(text)
    if not isinstance(text, str):
        return text
    tail = re.fullmatch(r'(.+?)[，,、；;\s（(]*(?:(?:寒暑假|假期)(?:除外|不算)|(?:不含|不包括|排除|除去|除了|除)(?:寒暑假|假期)|仅((?:春|夏|秋|冬|寒假|暑假)(?:[天季]?(?:、|和|与)?(?:春|夏|秋|冬|寒假|暑假))*)[天季]?)[）)]?', text.strip())
    if tail:  # “初二冬 至 初三冬，寒暑假除外”, “…，仅秋、冬”
        spec = time_spec(tail[1])
        return {**spec, **({'season': re.findall('寒假|暑假|[春夏秋冬]', tail[2])} if tail[2] else {'holiday': False})} if isinstance(spec, dict) else text
    ends = [p for p in re.split(r'\s*(?:至|到|~|～|—+|-)\s*', text.strip()) if p]
    if len(ends) == 2 and all(p in GRADES for p in ends):
        return {'grade': ends}
    if len(ends) == 2 and all(map(rounds_of, ends)):
        return {'from': ends[0], 'to': ends[1]}
    named = re.fullmatch(r'(?:(\d{4})年?|(' + '|'.join(GRADES) + r'))的?(春|夏|秋|冬|寒假|暑假)?[天季]?', text.strip())
    return {'year' if named[1] else 'grade': int(named[1]) if named[1] else named[2], **({'season': named[3]} if named[3] else {})} if named else {'from': text, 'to': text} if not text.strip().isdigit() and rounds_of(text) else text


def time_rows(spec):
    """{"grade": "初一"} · {"grade": ["初一","初三"]} · {"round": 30} · {"from": "2010年秋", "to": "高二春"} · {"year": 2008, "season": "秋"} ·
    {"year": 2008, "month": 10} · "2008年秋" · {…, "holiday": false} → condition rows"""
    if spec in (None, '', {}, []) or isinstance(spec, str) and spec.strip() in ANYTIME:
        return []
    spec = time_spec(spec)
    if not isinstance(spec, dict):
        raise AgentError(f'time“{spec}”无法识别。可写 "初二"、"初一至初三"、"2010年秋"、"2010年秋 至 高二春"、"不限"，或 {{"grade": ["初一", "初三"], "season": "秋"}}、{{"from": "2010年秋", "to": "2011年春"}}。')
    known = ('grade', 'round', 'from', 'to', 'year', 'season', 'month', 'holiday')
    unknown = set(spec) - set(known)
    if unknown:
        raise AgentError(f'time 不支持 {"、".join(sorted(unknown))}，可用 {"、".join(known)}。')
    rows, given = [], lambda key: spec.get(key) not in (None, '', [], {})
    if given('grade'):
        g = spec['grade'] if isinstance(spec['grade'], list) and spec['grade'] else [spec['grade']]
        low, high = _grade(g[0]), _grade(g[-1])
        rows.append([1, 12, 101, min(low, high), max(low, high)] if low != high else [1, 12, 0, low])
    if given('round'):
        rows.append([2, 0, _round(spec['round'], 'round')])
    if given('from'):
        rows.append([2, 100, _round(spec['from'], 'from')])
    if given('to'):
        rows.append([2, -100, _round(spec['to'], 'to', True) + 1])
    codes, seasons = {'春': 1, '夏': 2, '秋': 3, '冬': 4, '寒假': 5, '暑假': 6}, spec['season'] if isinstance(spec.get('season'), list) else [spec['season']] if given('season') else []
    seasons = list(dict.fromkeys(re.sub('[天季]$', '', str(s)) for s in seasons))
    if any(s not in codes for s in seasons):
        raise AgentError('season 可写：春、夏、秋、冬、寒假、暑假，多个时写成数组。')
    if given('month') and (given('season') or not str(spec['month']).isdigit() or not 1 <= int(spec['month']) <= 12):
        raise AgentError('month 写 1 至 12，不与 season 同时使用。')
    if given('year'):
        years = [number(y, '触发时间的年份 year（2001 至 2013）', 2001, 2013) for y in (spec['year'] if isinstance(spec['year'], list) else [spec['year']])]
        one = len(years) == 1 or years[0] == years[-1]
        rows.append([2, 3, years[0], codes[seasons[0]]] if one and len(seasons) == 1 else [2, 11, years[0], int(spec['month'])] if one and given('month') else [2, 10, years[0]] if one else [2, 20, min(years), max(years)])
    if given('month') and not (given('year') and one):
        rows.append([2, 1, int(spec['month'])])
    if len(seasons) == 1 and not (given('year') and one):
        rows.append([2, 4, codes[seasons[0]]])
    elif len(seasons) > 1:  # the game knows “in this season” and “not in this one”, but no list of them
        rows += [[2, -4, codes[s]] for s in codes if s not in seasons]
    if spec.get('holiday') in (False, True, 'false', 'true', '否', '是'):
        rows.append([2, 8, 1 if spec['holiday'] in (True, 'true', '是') else -1])
    if len(rows) > 1 and not when(rows)[0]:
        if given('grade') and low == high and given('year') and one:
            agreed(f'{GRADES[low]}（{years[0]}年{seasons[0] if len(seasons) == 1 else f"{spec["month"]}月" if given("month") else ""}）')
        raise AgentError(f'时间条件互相矛盾，没有一个回合同时满足：{"；".join(span_text([r]) for r in rows)}。', code='invalid')
    return rows


# ── when an event happens ── [type, what npc means, needs a condition of its own to ever happen]
WHEN = {
    '新回合开始时': (0, None, True), '回合结束时': (3, None, True), '可选事件按钮': (1, None, True), '必选事件按钮': (101, None, True), '低精力必选按钮': (102, None, True), '节日回合': (90, None, True),
    '社交时': (2, 'person', False), '交谈时': (20, 'person', False), '打招呼时': (21, 'person', False), '赠送生日礼物时': (523, 'person', False), '谈论话题时': (22, 'person', False), '与恋人社交时': (522, 'person', False), '表白时': (520, 'person', False),
    '执行指定行动时': (4, 'action', False), '使用物品时': (62, 'item', False), '持有指定状态时': (60, 'state', True), '点击场景物件时': (30, 'object', False), '社团活动时': (131, 'club', False), '查询成绩时': (41, None, False),
    '进入地点时': (900, 'place', True), '离开地点时': (800, 'place', True), '遇到路人': (61, 'person', True), '随机遇到路人': (63, 'person', True), '接听来电时': (71, 'person', True), '拨打电话时': (70, 'person', True),
    '生日派对': (37, None, False), '漫展': (36, None, True), '世博会': (38, None, False), '考试': (40, None, True), '学习': (42, None, False), '高考': (500, None, False), '由其他剧情引出': (0, None, False),
}
# The game never starts these without a condition; entering or leaving a place is played from its queue, which skips empty ones.
NEEDS_CONDITION = {0, 1, 3, 10, 12, 14, 16, 36, 40, 50, 51, 60, 61, 63, 70, 71, 80, 90, 101, 102, *range(801, 900), *range(901, 1000)}
ALWAYS, NEVER = [999, 1000], [999, 999]  # holds in any case; holds never, which is how an event is switched off
NO_LINES = {36, 37, 38, 50, 51, 60}  # only these run the event's own effect
KIND = {v[0]: k for k, v in reversed(list(WHEN.items()))}
# Kinds that are not offered for new events. An existing one is still called by its name, as in the list of events.
RARE = {10: '不弹窗，必须处理', 11: '约会时', 12: '篮球主线', 13: '篮球主线，由剧情引出', 14: '羽毛球主线', 15: '羽毛球主线，由剧情引出', 16: '长跑主线', 17: '长跑主线，由剧情引出', 50: '弹出通知', 51: '仅执行效果',
        80: '新闻', 104: '捣蛋事件', 110: '送礼对话', 200: '人生轨迹', 521: '看电影时', 750: '学习流程'}


def chance(value):
    """How likely, from 0 to 1. People also say 50 % or 50."""
    text = str(value).strip()
    try:
        share = float(text.rstrip('%％')) / (100 if text[-1:] in '%％' and text else 1)
    except ValueError:
        share = -1
    if isinstance(value, bool) or not 0 <= share <= 1:
        raise AgentError(f'chance 应为 0 至 1 之间的数字，例如 0.5：{value!r}。')
    return int(share) if share == int(share) else share


def kind_text(row):
    t = int(row.get('type') or 0)
    return '进入地点时' if 900 < t < 1000 else '离开地点时' if 800 < t < 900 else KIND.get(t) or RARE.get(t, f'类型 {t}')


# ── conditions and effects as sentences ──
class Logic:
    """The editor's own catalogue of conditions and effects: say a row in words, find one, and catch broken rows."""
    WORDS = {'触发过': '事件', '已发生': '事件', '看过': '对话', '选择过': '选项', '选过': '选项', '恋爱值': '亲密度', '好感度': '好感', '零花钱': '属性', '金钱': '属性', '智力': '属性', '情商': '属性', '体魄': '属性', '心情': '属性', '精力': '属性', '开关': '开关', '短信': '短信', '道具': '物品', '礼物': '物品', '解锁': '开放', '时间': '回合', '年份': '年'}

    # The rows writers need most, so that a search for 好感 or 物品 starts with the plain one.
    COMMON = {'effect': {(1, 1), (20, 1), (20, 22), (60, 1), (60, -1), (50, 1), (50, 100), (100, 10), (100, -10), (23, 200)}, 'condition': {(4, 1), (4, 2), (4, 44), (7, 1), (7, -1), (3, 1), (3, -1), (3, 2), (3, 3), (1, 12), (2, 100), (2, 0), (100, 10), (100, -10), (60, 1), (60, -1), (5, 1)}}

    # What people say for it, and the words of the catalogue it stands for. Asked only when their own words find nothing.
    MEANS = [('搬走|搬家|转学|离开|碰不到|见不到|不再出现|消失|出国|失联', '离开 失去联系 分道扬镳'), ('短信|消息', '短信 手机消息'), ('钱|元|智力|情商|体魄|信任|心情|精力|阅历|热情|压力|数值', '增减属性 属性 达到'), ('物品|道具|礼物|东西|送|给|得到|奖励|拿到|背包|拥有', '获得物品 已持有物品'), ('失去|拿走|扣掉|收走', '失去物品'),
             ('没发生|没触发|未发生|还没|没演', '未触发剧情'), ('事件|剧情|发生|触发|演过|前置|之后才', '已触发剧情 触发事件'), ('接着|后续|接续|下一个|跳到|引出', '后续触发事件'), ('马上|立即|立刻', '立即播放事件'), ('选', '已选择选项'), ('看过|听过|说过|这句|对话', '已到达对话'),
             ('年级|[初高][一二三]|[一二三四五六]年级|小学|中学|学段', '年级 学段'), ('季节|春|夏|秋|冬|寒|暑|假', '季节 假期 寒暑假'), (r'年份|20\d\d|哪年', '年'), ('月', '月'), ('回合|第几|时间|以后|之前', '已到 未到 当前为'), ('男|女|性别', '主角为'),
             ('恋|在一起|表白|分手|朋友', '恋人'), ('随机|概率|几率|可能', '概率'), ('判定|检定|难度|考验|难不难|容易|困难|简单', '判定'), ('变量|标记|记录|flag|开关', '开关'), ('好感|亲密|喜欢', '好感'), ('认识|结识', '人物关系 认识 结识'), ('买|购', '购买 商店'), ('状态|buff', '状态'), ('目标|任务', '目标'), ('动态|空间|说说', '企鹅')]

    def __init__(self):
        self.rows = {k: json.loads((HERE / f).read_text(encoding='utf-8')) for k, f in (('condition', 'condition-templates.json'), ('effect', 'effect-templates.json'))}

    @staticmethod
    def sound(row):
        """How the editor itself writes the sounds and the music of a line."""
        return isinstance(row, list) and row[:1] == [1163]

    @staticmethod
    def _fits(row, t):
        size = len(row) == len(t['template']) or isinstance(t.get('repeatFrom'), int) and len(row) >= len(t['template'])
        return size and all(len(row) > int(i) and row[int(i)] == v for i, v in (t.get('match') or {}).items())

    def template(self, kind, row):
        if not isinstance(row, list) or not row:
            return None
        found = [t for t in self.rows[kind] if t['template'][0] == row[0] and self._fits(row, t)]
        return max(found, key=lambda t: len(t.get('match') or {}), default=None)

    def say(self, kind, row, name):
        if self.sound(row):
            return '播放声音'
        t = self.template(kind, row)
        if not t:
            return '未知指令 ' + json.dumps(row, ensure_ascii=False)

        def part(m):
            i, form = int(m[1]), m[2] or ''
            p, v = next((p for p in t.get('parameters') or [] if p['index'] == i), {}), row[i] if i < len(row) else 0
            table = (p.get('range') or {}).get('table')
            if table:
                return '「' + name(table, v) + '」'
            for option in p.get('options') or []:
                value, label = option if isinstance(option, list) else (option.get('value'), option.get('label'))
                if value == v:
                    return str(label)
            number = round(v * 100, 2) if form == '%' and isinstance(v, (int, float)) else v
            number = int(number) if isinstance(number, float) and number == int(number) else number
            return (f'+{number}' if form and isinstance(number, (int, float)) and number > 0 else str(number)) + ('%' if form == '%' else '')
        return re.sub(r'\{(\d+)(?::([^}]*))?\}', part, t.get('say') or t['label'])

    @functools.lru_cache(None)
    def _forms(self, kind):
        """[(how many letters are fixed, pattern of a sentence, template, the places of its groups)] of everything the tools say."""
        out = []
        for t in self.rows[kind]:
            if t.get('displayOnly') or not t.get('say'):
                continue
            params, pattern, places, fixed = {p['index']: p for p in t.get('parameters') or []}, '', [], 0
            for text, index, form in re.findall(r'([^{]+)|\{(\d+)(?::([^}]*))?\}', t['say']):
                if text:
                    fixed += len(re.sub(r'\s', '', text))
                    pattern += r'\s*'.join(map(re.escape, re.sub(r'\s', '', text))) + r'\s*'
                    continue
                p = params.get(int(index), {})
                labels = [str(o[1] if isinstance(o, list) else o.get('label')) for o in p.get('options') or []]
                table = (p.get('range') or {}).get('table')
                pattern += '[「“"]?(' + ('[^「」]+?' if table else '|'.join(map(re.escape, sorted(labels, key=len, reverse=True))) if labels else r'[+＋\-－−]?\s*\d+(?:\.\d+)?') + ')[」”"]?' + ('' if table or labels else '[%％]?') + r'\s*'
                places.append((int(index), form, ('attribute' if table == 'PersonAttrCfg' else 'name') if table else 'label' if labels else 'number'))
            out.append((fixed, re.compile(r'\s*' + pattern + '[。，；]?\\s*'), t, places))
        return sorted(out, key=lambda f: -f[0])

    # what people write for the commonest of them, and the sentence the tools have for it
    EVERYDAY = {
        'effect': ((r'「?(.+?)」?\s*的?好感度?\s*([+＋\-−－])\s*(\d+(?:\.\d+)?)\s*份', r'「\1」的好感按学段 \2\3 份'), (r'「?([^好]+?)」?\s*[+＋]\s*(\d+(?:\.\d+)?)\s*份', r'「\1」按学段增加 \2 份'), (r'「?([^好]+?)」?\s*[\-−－]\s*(\d+(?:\.\d+)?)\s*份', r'「\1」按学段增加 -\2 份'),
                   (r'「?(.+?)」?\s*的?好感度?\s*([+＋\-−－])\s*(\d+)', r'「\1」的好感 \2\3'), (r'(?:获得|得到|拿到|收到|给)(?:物品|书籍|道具)?\s*「?(.+?)」?(?:\s*[×xX*]\s*(\d+))?', r'获得「\1」 ×\2'),
                   (r'(?:失去|用掉|交出|拿走|扣除)(?:物品|书籍|道具)?\s*「?(.+?)」?(?:\s*[×xX*]\s*(\d+))?', r'失去「\1」 ×\2'), (r'(?:打开|开启)(?:开关)?\s*「?(.+?)」?', r'开启开关「\1」'), (r'(?:关闭|关上|关掉)(?:开关)?\s*「?(.+?)」?', r'关闭开关「\1」')),
        'condition': ((r'(?:已经?|曾经?)?(?:选过|选了|选择过|选择了|选择)(?:选项)?\s*「?(.+?)」?', r'已选择选项「\1」'), (r'(?:没有?|未|不曾)(?:选过|选择过|选择|选)(?:选项)?\s*「?(.+?)」?', r'未选择选项「\1」'),
                      (r'(?:已经?|曾经?)?(?:看过|经历过|发生过|触发过)(?:剧情|事件)?\s*「?(.+?)」?', r'已触发剧情「\1」'), (r'(?:没有?|未|不曾)(?:看过|经历过?|发生过?|触发过?)(?:剧情|事件)?\s*「?(.+?)」?', r'未触发剧情「\1」'),
                      (r'「?(.+?)」?\s*的?好感度?\s*(?:达到|不低于|至少|大于等于|≥|>=)?\s*(\d+)', r'「\1」的好感达到 \2'), (r'「?(.+?)」?\s*的?好感度?\s*(?:低于|小于|不到|<|＜)\s*(\d+)', r'「\1」的好感低于 \2'),
                      (r'(?:持有|拥有|带着|有)(?:物品|书籍|道具)?\s*「?(.+?)」?', r'已持有物品「\1」'), (r'(?:没有|未持有|不持有)(?:物品|书籍|道具)?\s*「?(.+?)」?', r'未持有物品「\1」'),
                      (r'「?(.+?)」?\s*(?:达到|不低于|至少|大于等于|≥|>=)?\s*(\d+)', r'「\1」达到 \2'), (r'「?(.+?)」?\s*(?:低于|小于|不到|<|＜)\s*(\d+)', r'「\1」低于 \2'))}

    # “心情 +” is no attribute, and neither is “心情达到”: that is an effect among the conditions, or the other way round
    NO_NAME = re.compile('(?:[+＋\\-−－<>＜＞=≤≥]|达到|大于|小于|高于|低于|超过|多于|少于|至少|不到)\\s*$')
    INSTEAD = {'condition': ('条件写需要达到的数值', {(1, 1): '「{0}」达到 60', (1, 22): '「{0}」达到 60', (7, 1): '「{0}」的好感达到 30', (20, 1): '「{0}」的好感达到 30', (20, 22): '「{0}」的好感达到 30'}),
               'effect': ('效果写增减的数值', {(4, 1): '「{0}」 +5', (4, 2): '「{0}」 +5', (7, 1): '「{0}」的好感 +5', (7, -1): '「{0}」的好感 +5'})}

    def instead(self, kind, rows):
        """How to put into a condition what was written as an effect, or the other way round. `rows`: what it was read as."""
        rule, said = self.INSTEAD[kind]
        found = next((said[tuple(r[:2])].format(r[2]) for r in sorted(rows, key=lambda r: r[0] in (1, 4)) if tuple(r[:2]) in said and isinstance(r[2], str)), None)  # “罗晓好感” is no attribute
        return f'{rule}，如“{found}”。' if found else ''

    def read(self, kind, text):
        """The rows a sentence can stand for when it is written the way the tools write it: “「智力」达到 130” is [4, 1, "智力", 130]. Whoever is
        called by name still is; the most literal reading comes first."""
        out, said_so = [], str(text).strip()
        usual = [re.sub(r' ×$', ' ×1', hit.expand(as_the_tools_say)) for pattern, as_the_tools_say in self.EVERYDAY[kind] for hit in [re.fullmatch(pattern, said_so)] if hit]
        for pattern, t, places, words in [(p, t, places, w) for w in dict.fromkeys([said_so, *usual]) for _, p, t, places in self._forms(kind)]:
            hit = pattern.fullmatch(words)
            if not hit or any(sort == 'attribute' and self.NO_NAME.search(said) for (_, _, sort), said in zip(places, hit.groups())):
                continue
            row = [int(v) if isinstance(v, float) and v == int(v) else v for v in t['template']]
            for (index, form, sort), said in zip(places, hit.groups()):
                if sort == 'number':
                    value = float(re.sub(r'\s', '', said).replace('＋', '+').replace('－', '-').replace('−', '-')) / (100 if form == '%' else 1)
                    said = int(value) if value == int(value) else round(value, 6)
                elif sort == 'label':
                    options = next(p for p in t['parameters'] if p['index'] == index)['options']
                    said = next(o[0] if isinstance(o, list) else o.get('value') for o in options if str(o[1] if isinstance(o, list) else o.get('label')) == said)
                row[index] = said
            out.append(row)
        return out

    def search(self, kind, query, limit=30):
        rows = [t for t in self.rows[kind] if not t.get('displayOnly') and '未实现' not in t['label']]
        if query:
            words = [w for w in re.split(r'[\s、，,]+', str(query)) if w]

            def score(t):
                text = ' '.join(str(x) for x in (t.get('say'), t.get('short'), t['label'], t.get('words'), t.get('group'), t.get('category'), t.get('description'), *[p.get('label') for p in t.get('parameters') or []]))
                found = sum((3 if w in str(t.get('say')) or w in str(t.get('short')) else 2 if w in text else 0) or (1 if self.WORDS.get(w) and self.WORDS[w] in text else 0) for w in words)
                return found and found + (2 if tuple(t['template'][:2]) in self.COMMON[kind] else 0)
            rows = [t for s, t in sorted(((score(t), t) for t in rows), key=lambda x: (-x[0], -(x[1].get('usedInGame') or 0))) if s]
        whole = lambda v: int(v) if isinstance(v, float) and v == int(v) else v
        return [{'say': t.get('say') or t['label'], 'template': [whole(v) for v in t['template']], **({'caution': t['caution']} if t.get('caution') else {}), **({'repeatFrom': t['repeatFrom']} if t.get('repeatFrom') else {}),
                 'params': [{'index': p['index'], 'label': p.get('label'), **({'table': p['range']['table']} if (p.get('range') or {}).get('table') else {}), **({'options': p['options']} if p.get('options') else {}), **({'note': p['note']} if p.get('note') else {})} for p in t.get('parameters') or []]} for t in rows[:limit]]

    def guess(self, kind, query, limit=12):
        """What comes nearest when nothing in the catalogue holds the words that were asked for: other words for the same,
        then the most letters in common, then simply the commands that are used most."""
        text = str(query or '')
        for words in (' '.join(found for asked, found in self.MEANS if re.search(asked, text, re.I)), ' '.join(dict.fromkeys(text[n:n + 2] for n in range(len(text) - 1) if re.fullmatch('[\u4e00-\u9fff]{2}', text[n:n + 2])))):
            found = self.search(kind, words, limit) if words else []
            if found:
                return found
        return [r for r in self.search(kind, '', 10 ** 6) if tuple(r['template'][:2]) in self.COMMON[kind]][:limit]

    @staticmethod
    def shape(t):
        """A template in words, its places by their names: “人物”的好感达到“好感值”."""
        labels = {p['index']: p.get('label') or '数值' for p in t.get('parameters') or []}
        return re.sub(r'\{(\d+)[^}]*\}', lambda m: '“' + labels.get(int(m[1]), '数值') + '”', str(t.get('say') or t['label']))

    def guarded(self, kind, rows):
        """The same conditions with what some of them need put before them (`needs` in the catalogue): the game asks them one after the other
        and stops at the first that does not hold, and asking for a text message without a phone is an error."""
        out = []
        for row in rows:
            needs = (self.template(kind, row) or {}).get('needs') if isinstance(row, list) else None
            out += [*(list(need) for need in needs or [] if need not in out), row]
        return out

    def problems(self, kind, rows, exists, name):
        out = []
        if not isinstance(rows, list) or any(not isinstance(r, list) for r in rows):
            return [('条件' if kind == 'condition' else '效果') + '应为数组的数组，例如 ' + ('[[3, 1, 事件编号]]' if kind == 'condition' else '[[7, 1, 人物编号, 5]]') + '。用 list_commands 查找写法。']
        for row in rows:
            if self.sound(row):
                continue
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in row):
                out.append(f'{json.dumps(row, ensure_ascii=False)} 含有非数字内容，请用编号。')
                continue
            t = self.template(kind, row)
            if not t:
                near = min((x for x in self.rows[kind] if x['template'][:2] == row[:2]), key=lambda x: abs(len(x['template']) - len(row)), default=None)
                short = [p.get('label') or '数值' for p in (near or {}).get('parameters') or [] if p['index'] >= len(row)]
                out.append(f'{row} 不是有效的{"条件" if kind == "condition" else "效果"}。' + (f'最接近的写法是 {near["template"]}（{self.shape(near)}）' + (f'，缺少{"、".join(short)}' if short else f'，多了 {len(row) - len(near["template"])} 个数' if len(row) > len(near['template']) else '') + '。' if near else '用 list_commands 查找写法。'))
                continue
            for p in t.get('parameters') or []:
                table = (p.get('range') or {}).get('table')
                if table and p['index'] < len(row) and row[p['index']] and not exists(table, row[p['index']]):
                    value, other = row[p['index']], {'ItemCfg': ('BookCfg', '书籍', 2), 'BookCfg': ('ItemCfg', '物品', 1)}.get(table)
                    if kind == 'effect' and other and row[0] == 60 and abs(row[1]) in (1, 2, 100) and exists(other[0], value):
                        continue  # what is given or taken away is told apart by its number, however it is written
                    swap = f'{value} 是{other[1]}“{name(other[0], value)}”，应写 {[60, other[2] if row[1] > 0 else -other[2], value, *(row[3:4] if other[2] == 1 and kind == "effect" else [])]}。' if other and row[0] == 60 and abs(row[1]) in (1, 2) and exists(other[0], value) else ''
                    out.append(f'“{self.say(kind, row, name)}”引用了不存在的{p.get("label") or table}：{value}。' + swap)
        return out


_logic = None


def logic():
    global _logic
    if _logic is None:
        _logic = Logic()
    return _logic


# ── what holds together on one way through a story ──
LEVEL = {(4, 1): ('attr', 1), (4, 2): ('attr', -1), (4, 3): ('attr', 2), (4, 44): ('share', 1), (4, -44): ('share', 0), (7, 1): ('favor', 1), (7, -1): ('favor', -1), (5, 1): ('hobby', 1), (5, 2): ('hobby', -1), (1, 1): ('age', 1), (1, 2): ('age', -1),
         (6, 22): ('view', 1), (6, -22): ('view', 0), (10, 100): ('rank', 1), (10, 99): ('rank', 0), (200, 6): ('school', 1), (200, -6): ('school', 0), (111, 1): ('mark', 1), (111, -1): ('mark', 0), (111, 2): ('mark', 3)}  # what is measured, and how: 1 at least, 0 at most, -1 below, 2 from … to below …, 3 exactly
ONE_OF = {(1, 99), (1, 97), (1, 98), (6, 21), (52, 1), (7, 0), (101, 10), (999, 1), (999, 2)}  # only one value at a time
STORY = {1: 1, 2: 2, 3: 3, 30: 3}  # [3, …]: an event, an option, a line, a line of this round
EVER = frozenset(range(1, 62))
CLOSING = {1, 10, 11, 12, -11}
_numbers = lambda value: [int(v) for v in value if type(v) in (int, float)] if isinstance(value, list) else []


def reading(c):
    """What a condition says about one thing in the save: (the thing, (from, to)) for something measured, (the thing, value, whether it
    is that one) for one of several, (the thing, yes or no) for a switch and the like. None for anything else."""
    from mod_check import EITHER
    head, last = (c[0], c[1]), c[-1]
    if head in LEVEL and len(c) > 2:
        name, how = LEVEL[head]
        low, high = {1: (last, float('inf')), 0: (float('-inf'), last), -1: (float('-inf'), last - 1e-6), 2: (c[-2], last - 1e-6), 3: (last, last)}[how]
        return (name, *c[2:-2 if how == 2 else -1]), (low, high)
    if (c[0], abs(c[1])) in ONE_OF and len(c) > 2:
        return (c[0], abs(c[1]), *c[2:-1]), last, c[1] > 0
    return ((c[0], abs(c[1]), *c[2:]), c[1] > 0) if (c[0], abs(c[1])) in EITHER and len(c) > 2 else None


def opposite(c):
    """The condition that holds exactly when this one does not, or nothing."""
    if c[:2] == [1, 99] and len(c) == 3:
        return [1, 99, 3 - c[2]]
    turn = {(4, 1): 2, (4, 2): 1, (5, 1): 2, (5, 2): 1, (1, 1): 2, (1, 2): 1, (7, 1): -1, (7, -1): 1}.get((c[0], c[1]))
    from mod_check import EITHER
    if turn is None and ((c[0], abs(c[1])) in EITHER or (c[0], abs(c[1])) in ((1, 98), (6, 21), (2, 4))) and c[0] != 15 and (len(c) == 3 or c[0] == 3 and len(c) == 4 and not c[3]):
        turn = -c[1]
    if turn is None and c[:2] in ([52, 1], [2, 8], [999, 2]) and len(c) == 3 and abs(c[2]) == 1:
        return [*c[:2], -c[2]]
    return None if turn is None else [c[0], turn, *c[2:]]


class Tale:
    """The events of a story as nets of lines and options: what can come up on one way through an event, and what has to.
    `home(kind, number)` names the event an option (2) or a line (3) belongs to; `more(event)` brings the rows of one that is not here."""

    def __init__(self, events, talks, options, home, sex=0, more=None):
        self.events, self.talks, self.options, self.home, self.sex, self.more, self.nets = events, talks, options, home, sex, more, {}

    def row(self, event):
        return self.events.get(str(event)) or ((self.more(event) or [{}])[0].get(str(event)) if self.more else None) or {}

    def net(self, event):
        """({node: the nodes behind it}, where it begins); a node is (3, line) or (2, option)."""
        if event not in self.nets:
            rows = (self.events, self.talks, self.options) if str(event) in self.events else self.more and self.more(event) or ({}, {}, {})
            mine, pick = rows[0].get(str(event)) or {}, lambda v: (lambda f: [t for t in (f[min(self.sex, len(f)) - 1:][:1] if self.sex and len(f) > 1 else f) if t])(_numbers(v))
            out, starts = {}, [*[(3, t) for t in pick(mine.get('talkId'))], *[(2, o) for o in _numbers(mine.get('options'))]]
            todo = list(starts)
            while todo:
                node = todo.pop()
                if node in out:
                    continue
                row = (rows[1] if node[0] == 3 else rows[2]).get(str(node[1])) or {}
                offered = _numbers(row.get('option')) if node[0] == 3 else []
                out[node] = [(2, o) for o in offered if o not in CLOSING] if offered else [(3, t) for f in (('nextTalk', 'nextTalk2') if node[0] == 3 else ('talkId', 'talkId2')) for t in pick(row.get(f))]
                todo += out[node]
            self.nets[event] = out, starts
        return self.nets[event]

    def rows(self, event):
        """[(node, its row, the conditions judged there)] of an event."""
        rows = (self.events, self.talks, self.options) if str(event) in self.events else self.more and self.more(event) or ({}, {}, {})
        for kind, n in self.net(event)[0]:
            row = (rows[1] if kind == 3 else rows[2]).get(str(n)) or {}
            yield (kind, n), row, [c for f in (('check',) if kind == 3 else ('precondition',)) for c in row.get(f) or [] if isinstance(c, list) and len(c) > 2 and all(type(v) in (int, float) for v in c)]

    def about(self, c):
        """What a condition asks for: conditions about the same thing can decide each other."""
        if c[0] == 3 and abs(c[1]) in STORY:
            return 'story', c[2] if abs(c[1]) == 1 else self.home(STORY[abs(c[1])], c[2])
        return 'time' if is_time(c) else (reading(c) or (tuple(c),))[0]

    def twice(self, event):
        """(what is asked more than once in an event, or about the event itself; whether the two protagonists go different ways)."""
        own = [c for c in self.row(event).get('condition') or [] if isinstance(c, list) and len(c) > 2 and all(type(v) in (int, float) for v in c)]
        seen, again, parted = set(map(self.about, own)), {('story', event)}, False
        for _, row, asks in self.rows(event):
            for thing in map(self.about, asks):
                again |= {thing} & seen
                seen.add(thing)
            parted = parted or any(c[:2] == [1, 99] for c in asks) or any(len(_numbers(row.get(f))) > 1 for f in ('nextTalk', 'nextTalk2', 'talkId', 'talkId2'))
        return {t for t in again if t in seen}, parted

    def reach(self, event, starts, but=None):
        net, out, todo = self.net(event)[0], set(), list(starts)
        while todo:
            node = todo.pop()
            if node not in out and node != but:
                out.add(node)
                todo += net.get(node, ())
        return out

    def ends(self, event, starts, but=None):
        """Whether the event can be over without coming to `but`."""
        net = self.net(event)[0]
        return any(not net.get(n) for n in self.reach(event, starts, but))

    def apart(self, event, a, b):
        """These two never come up on the same way."""
        net = self.net(event)[0]
        return a in net and b in net and (_numbers([self.row(event).get('maxcount')]) or [1])[0] < 2 and b not in self.reach(event, [a]) and a not in self.reach(event, [b])

    def along(self, event, a, b):
        """Whoever came to `a` has come to `b` when the event is over. Without `a`: whoever went through the event has."""
        net, starts = self.net(event)
        return b in net and (a is None or a in net) and (a is not None and a not in self.reach(event, starts, b) or not self.ends(event, starts if a is None else [a], b))


class Known:
    """What is certain on one way through a story. What depends on the save is taken as it comes up first, and from then on nothing
    that contradicts it holds: the options of one choice shut each other out, and so do a condition and its opposite, a switch on
    and off, two school years."""

    def __init__(self, tale, event=None, sex=0, matters=None):
        self.tale, self.event, self.yes, self.no, self.pairs, self.denied, self.facts, self.rounds = tale, event, set() if event is None else {(1, event)}, set(), [], [], {}, EVER
        self.asking = set()  # events looked at in this very moment
        self.matters = matters  # what is worth remembering when all ways are gone, not one: things asked for more than once
        if sex:
            self.facts[1, 99] = sex, frozenset()

    def begun(self):
        """The event is there: what it asks for was true."""
        for c in self.tale.row(self.event).get('condition') or []:
            if isinstance(c, list) and len(c) > 1 and c[:2] != [1, 99] and all(type(v) in (int, float) for v in c) and (self.matters is None or self.tale.about(c) in self.matters):
                self.take(c)
        return self

    def copy(self):
        twin = Known.__new__(Known)
        twin.__dict__.update({k: v.copy() if isinstance(v, (set, list, dict)) else v for k, v in self.__dict__.items()})
        return twin

    def mark(self):
        """Two ways with the same mark go on in the same way."""
        return frozenset(self.yes), frozenset(self.no), frozenset(self.facts.items()), self.rounds, len(self.denied), len(self.pairs)

    def after(self, line, row, options, how, option=0):
        """What is certain when one goes on from this line this way (next, else, option, failed), or None where that way is closed."""
        chosen = options.get(str(option)) or {} if how in ('option', 'failed') else None
        asks = [c for c in (row.get('check') if chosen is None else chosen.get('precondition')) or [] if isinstance(c, list) and len(c) > 1]
        own = self.matters is None or ('story', self.event) in self.matters
        if not asks and not own:
            return self
        minds = lambda c: self.matters is None or self.tale.about(c) in self.matters
        held = self.all(asks)
        if chosen is not None and held is False or chosen is None and not row.get('miniGame') and held is (how == 'else'):
            return None
        if not own and (held is not None or not any(map(minds, asks))):
            return self
        twin = self.copy()
        if own:
            twin.yes |= {(3, line)} | ({(2, option)} if chosen is not None else set())
        if chosen is not None:
            twin.takes([c for c in asks if minds(c)])
        elif held is None and all(map(minds, asks)):
            twin.takes(asks, how == 'next')
        return twin

    # ── the story ──
    def happened(self, kind, number):
        key = kind, number
        if key in self.yes or key in self.no:
            return key in self.yes
        event = self.tale.home(kind, number) if kind != 1 else number
        if event is None:
            return None
        if event == self.event:  # what has not come up on this way so far has not happened
            return False
        if kind == 1 and self.shut_out(event) or kind != 1 and self.happened(1, event) is False:
            return False
        for other in [k for k in self.yes if k[0] != 1 and self.tale.home(*k) == event]:
            if self.tale.along(event, other, key):
                return True
            if self.tale.apart(event, other, key):
                return False
        if kind != 1 and (1, event) in self.yes and self.tale.along(event, None, key):
            return True
        return True if any(key in p and all(k in self.no for k in p if k != key) for p in self.pairs) else None

    def shut_out(self, event):
        """An event that cannot have been: it waits for something that never happens on this way, or it and another one that has been exclude each other."""
        if event in self.asking:
            return False
        self.asking.add(event)
        rows = [c for c in self.tale.row(event).get('condition') or [] if isinstance(c, list) and len(c) > 2]
        never = any(self.asks(c) is False for c in rows if c[:2] == [1, 99] or c[0] == 3 and c[1] in (1, 2, 3))
        never = never or any(c[:2] == [3, -1] and len(_numbers(c[2:4])) == 1 and (1, c[2]) in self.yes and [3, -1, event] in (self.tale.row(c[2]).get('condition') or []) for c in rows)
        self.asking.discard(event)
        return never

    def came(self, kind, number):
        """This has happened, and with it everything that had to come before."""
        if (kind, number) in self.yes:
            return
        self.yes.add((kind, number))
        event = self.tale.home(kind, number) if kind != 1 else number
        if event is None or event == self.event or kind != 1 and (1, event) in self.yes:
            return
        self.yes.add((1, event))
        for c in self.tale.row(event).get('condition') or []:
            if isinstance(c, list) and len(c) > 2 and (c[:2] == [1, 99] or c[0] == 3 and c[1] in (1, 2, 3)):  # what was true then and cannot change
                self.take(c)

    # ── conditions ──
    def asks(self, c):
        """Whether a condition holds on this way; None when only the save knows."""
        if c[:2] in ([999, 1000], [999, 999]):
            return c[1] == 1000
        if is_time(c):
            rounds = set(when([c])[0])
            return False if not self.rounds & rounds else True if self.rounds <= rounds else None
        if c[0] == 3 and abs(c[1]) in STORY and len(c) > 2:
            kind, found = STORY[abs(c[1])], _numbers(c[2:4])
            has = [self.happened(kind, n) for n in found if n]
            if abs(c[1]) == 30:  # what was heard at some time need not have been heard in this round
                has = [None if h and self.tale.home(3, n) != self.event else h for h, n in zip(has, [n for n in found if n])]
            if len(c) > 4 and c[4] > 1:
                has = [None if h else h for h in has]
            return True if (c[1] > 0) in has else None if None in has or not has else False
        found = reading(c)
        if not found or found[0] not in self.facts:
            return None
        there = self.facts[found[0]]
        if len(found) > 2:
            value, never = there
            return (value == found[1]) == found[2] if value is not None else not found[2] if found[1] in never else None
        if isinstance(there, bool):
            return there == found[1]
        low, high = found[1]
        return True if low <= there[0] and there[1] <= high else False if there[1] < low or high < there[0] else None

    def take(self, c, held=True):
        """From here on this holds, or does not."""
        if is_time(c):
            rounds = set(when([c])[0])
            self.rounds = (self.rounds & rounds if held else self.rounds - rounds) or self.rounds
            return
        if c[0] == 3 and abs(c[1]) in STORY and len(c) > 2:
            found = [(STORY[abs(c[1])], n) for n in _numbers(c[2:4]) if n]
            if held == (c[1] > 0) and (len(found) == 1 or c[1] < 0):
                for key in found:
                    self.came(*key)
            elif held != (c[1] > 0) and (len(found) == 1 or c[1] > 0):
                self.no.update(k for k in found if k not in self.yes and abs(c[1]) != 30)
            elif held and c[1] > 0:  # one of the two
                self.pairs.append(tuple(found))
            elif held:  # not both of them
                self.denied.append([[3, abs(c[1]), n] for _, n in found])
            return
        found = reading(c)
        if not found:
            return
        there = self.facts.get(found[0])
        if len(found) > 2:
            value, never = there or (None, frozenset())
            self.facts[found[0]] = (found[1], never) if held == found[2] else (value, never | {found[1]})
        elif isinstance(found[1], bool):
            if held or c[:2] != [15, 1] and c[:2] != [15, -1]:  # a goal that has not failed need not have succeeded
                self.facts[found[0]] = found[1] == held
        else:
            (low, high), was = found[1], there or (float('-inf'), float('inf'))
            if not held and low == float('-inf'):
                low, high = high + 1e-6, float('inf')
            elif not held and high == float('inf'):
                low, high = float('-inf'), low - 1e-6
            elif not held:
                self.denied.append([c])
                return
            self.facts[found[0]] = max(low, was[0]), min(high, was[1])

    def all(self, rows):
        """Whether all of these hold together."""
        rows, trial, out = [c for c in rows or [] if isinstance(c, list) and len(c) > 1 and all(type(v) in (int, float) for v in c)], self, True
        if not rows:
            return True
        for c in rows:
            got = trial.asks(c)
            if got is False:
                return False
            if got is None:
                trial, out = self.copy() if trial is self else trial, None
                trial.take(c)
        return False if self.denied and any(all(c in rows or trial.asks(c) for c in old) for old in self.denied) else out

    def takes(self, rows, held=True):
        rows = [c for c in rows or [] if isinstance(c, list) and len(c) > 1 and c[:2] != [0, 1] and self.asks(c) is None]  # luck is another one every time
        if held or len(rows) == 1:
            for c in rows:
                self.take(c, held)
        elif rows:
            self.denied.append(rows)

    def changed(self, effects):
        """Switches, states and things that were turned, got or lost on the way."""
        for e in effects or []:
            if isinstance(e, list) and len(e) > 2 and (e[0], abs(e[1])) in ((100, 10), (7, 2), (60, 1), (60, 2)):
                thing = (8, 1, e[2]) if e[0] == 7 else (e[0], abs(e[1]), e[2])
                if e[0] == 60 and e[1] < 0:
                    self.facts.pop(thing, None)
                else:
                    self.facts[thing] = e[1] > 0
