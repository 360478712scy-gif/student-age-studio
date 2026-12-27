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


TIME = {
    (1, 12): lambda x, r: {0: grade_of(r) == x[3], 1: grade_of(r) >= x[3], -1: grade_of(r) <= x[3], 101: len(x) > 4 and x[3] <= grade_of(r) <= x[4]}.get(x[2], True),
    (1, 20): lambda x, r: r < 27 if x[2] == 1 else r >= 27, (2, 0): lambda x, r: r == x[2], (2, 100): lambda x, r: r >= x[2], (2, -100): lambda x, r: r < x[2],
    (2, 8): lambda x, r: ('假' in season_of(r)[1]) == (x[2] > 0), (2, 4): lambda x, r: season_of(r)[1] in SEASON.get(x[2], []), (2, -4): lambda x, r: season_of(r)[1] not in SEASON.get(x[2], []),
    (2, 3): lambda x, r: season_of(r)[0] == x[2] and season_of(r)[1] in SEASON.get(x[3], []), (2, 10): lambda x, r: season_of(r)[0] == x[2], (2, 20): lambda x, r: x[2] <= season_of(r)[0] <= x[3],
    (2, 1): lambda x, r: x[2] in _months(r), (2, 11): lambda x, r: season_of(r)[0] == x[2] and x[3] in _months(r),
    (2, 110): lambda x, r: season_of(r)[0] * 12 + FIRST_MONTH[season_of(r)[1]] >= x[2] * 12 + x[3],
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
    rounds, timed = when(condition)
    if not timed:
        return ''
    return '时间条件互相矛盾，永远不会出现' if not rounds else round_text(rounds[0]) if len(rounds) == 1 else round_text(rounds[0]) + ' 至 ' + round_text(rounds[-1])


def _grade(value):
    if isinstance(value, str) and value.strip() in GRADES:
        return GRADES.index(value.strip())
    if isinstance(value, bool) or not str(value).strip().isdigit() or not 0 <= int(value) <= 12:
        raise AgentError(f'年级无效：{value!r}。请写 1 至 12 或名称，如“初一”。')
    return int(value)


def _round(value, label):
    return number(value, f'触发时间的 {label}（回合 1 至 61）', 1, 61)


def time_rows(spec):
    """{"grade": "初一"} · {"grade": ["初一","初三"]} · {"round": 30} · {"from": 27, "to": 32} · {"year": 2008, "season": "秋"} → condition rows"""
    if spec in (None, '', {}, []):
        return []
    if not isinstance(spec, dict):
        raise AgentError('time 应为对象，例如 {"grade": ["初一", "初三"]}、{"from": 27, "to": 32} 或 {"year": 2008, "season": "秋"}。')
    unknown = set(spec) - {'grade', 'round', 'from', 'to', 'year', 'season'}
    if unknown:
        raise AgentError(f'time 不支持 {"、".join(unknown)}，可用 grade、round、from、to、year、season。')
    rows = []
    if 'grade' in spec:
        g = spec['grade'] if isinstance(spec['grade'], list) and spec['grade'] else [spec['grade']]
        low, high = _grade(g[0]), _grade(g[-1])
        rows.append([1, 12, 101, min(low, high), max(low, high)] if low != high else [1, 12, 0, low])
    if 'round' in spec:
        rows.append([2, 0, _round(spec['round'], 'round')])
    if 'from' in spec:
        rows.append([2, 100, _round(spec['from'], 'from')])
    if 'to' in spec:
        rows.append([2, -100, _round(spec['to'], 'to') + 1])
    codes = {'春': 1, '夏': 2, '秋': 3, '冬': 4, '寒假': 5, '暑假': 6}
    if spec.get('season') and spec['season'] not in codes:
        raise AgentError('season 可写：春、夏、秋、冬、寒假、暑假。')
    if 'year' in spec:
        year = number(spec['year'], '触发时间的年份 year（2001 至 2013）', 2001, 2013)
        rows.append([2, 3, year, codes[spec['season']]] if spec.get('season') else [2, 10, year])
    elif spec.get('season'):
        rows.append([2, 4, codes[spec['season']]])
    return rows


# ── when an event happens ── [type, what npc means, needs a condition of its own to ever happen]
WHEN = {
    '新回合开始时': (0, None, True), '回合结束时': (3, None, True), '可选事件按钮': (1, None, True), '必选事件按钮': (101, None, True), '低精力必选按钮': (102, None, True), '节日回合': (90, None, True),
    '社交时': (2, 'person', False), '交谈时': (20, 'person', False), '打招呼时': (21, 'person', False), '赠送生日礼物时': (523, 'person', False), '谈论话题时': (22, 'person', False), '与恋人社交时': (522, 'person', False), '表白时': (520, 'person', False),
    '执行指定行动时': (4, 'action', False), '使用物品时': (62, 'item', False), '持有指定状态时': (60, 'state', True), '点击场景物件时': (30, 'object', False), '社团活动时': (131, 'club', False), '查询成绩时': (41, None, False),
    '进入地点时': (900, 'place', True), '离开地点时': (800, 'place', True), '遇到路人': (61, 'person', True), '随机遇到路人': (63, 'person', True), '接听来电时': (71, 'person', True), '拨打电话时': (70, 'person', True),
    '生日派对': (37, None, False), '漫展': (36, None, False), '世博会': (38, None, False), '考试': (40, None, True), '学习': (42, None, False), '高考': (500, None, False), '由其他剧情引出': (0, None, False),
}
# The game never starts these without a condition; entering or leaving a place is played from its queue, which skips empty ones.
NEEDS_CONDITION = {0, 1, 3, 10, 12, 14, 16, 40, 60, 61, 63, 70, 71, 80, 90, 101, 102, *range(801, 900), *range(901, 1000)}
ALWAYS = [999, 1000]
NO_LINES = {36, 37, 38, 50, 51, 60}  # only these run the event's own effect
KIND = {v[0]: k for k, v in reversed(list(WHEN.items()))}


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
    return '进入地点时' if 900 < t < 1000 else '离开地点时' if 800 < t < 900 else KIND.get(t, f'类型 {t}')


# ── conditions and effects as sentences ──
class Logic:
    """The editor's own catalogue of conditions and effects: say a row in words, find one, and catch broken rows."""
    WORDS = {'触发过': '事件', '已发生': '事件', '看过': '对话', '选择过': '选项', '选过': '选项', '恋爱值': '亲密度', '好感度': '好感', '零花钱': '属性', '金钱': '属性', '智力': '属性', '情商': '属性', '体魄': '属性', '心情': '属性', '精力': '属性', '开关': '开关', '短信': '短信', '道具': '物品', '礼物': '物品', '解锁': '开放', '时间': '回合', '年份': '年'}

    # The rows writers need most, so that a search for 好感 or 物品 starts with the plain one.
    COMMON = {'effect': {(1, 1), (20, 1), (20, 22), (60, 1), (60, -1), (50, 1), (50, 100), (100, 10), (100, -10), (23, 200)}, 'condition': {(4, 1), (7, 1), (3, 1), (3, -1), (3, 2), (3, 3), (1, 12), (2, 100), (2, 0), (100, 10), (100, -10), (60, 1), (5, 1)}}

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

    def search(self, kind, query, limit=30):
        rows = [t for t in self.rows[kind] if not t.get('displayOnly') and '未实现' not in t['label']]
        if query:
            words = [w for w in re.split(r'[\s、，,]+', str(query)) if w]

            def score(t):
                text = ' '.join(str(x) for x in (t.get('say'), t.get('short'), t['label'], t.get('group'), t.get('category'), t.get('description'), *[p.get('label') for p in t.get('parameters') or []]))
                found = sum((3 if w in str(t.get('say')) or w in str(t.get('short')) else 2 if w in text else 0) or (1 if self.WORDS.get(w) and self.WORDS[w] in text else 0) for w in words)
                return found and found + (2 if tuple(t['template'][:2]) in self.COMMON[kind] else 0)
            rows = [t for s, t in sorted(((score(t), t) for t in rows), key=lambda x: (-x[0], -(x[1].get('usedInGame') or 0))) if s]
        whole = lambda v: int(v) if isinstance(v, float) and v == int(v) else v
        return [{'say': t.get('say') or t['label'], 'template': [whole(v) for v in t['template']], **({'caution': t['caution']} if t.get('caution') else {}), **({'repeatFrom': t['repeatFrom']} if t.get('repeatFrom') else {}),
                 'params': [{'index': p['index'], 'label': p.get('label'), **({'table': p['range']['table']} if (p.get('range') or {}).get('table') else {}), **({'options': p['options']} if p.get('options') else {}), **({'note': p['note']} if p.get('note') else {})} for p in t.get('parameters') or []]} for t in rows[:limit]]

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
                near = next((x for x in self.rows[kind] if x['template'][:2] == row[:2]), None)
                out.append(f'{row} 不是有效的{"条件" if kind == "condition" else "效果"}。' + (f'最接近的写法是 {near["template"]}（{near.get("say")}）。' if near else '用 list_commands 查找写法。'))
                continue
            for p in t.get('parameters') or []:
                table = (p.get('range') or {}).get('table')
                if table and p['index'] < len(row) and row[p['index']] and not exists(table, row[p['index']]):
                    out.append(f'“{self.say(kind, row, name)}”引用了不存在的{p.get("label") or table}：{row[p["index"]]}。')
        return out


_logic = None


def logic():
    global _logic
    if _logic is None:
        _logic = Logic()
    return _logic
