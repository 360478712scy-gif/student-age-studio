"""Records of any table for AI tools: which number a new one gets, what it starts with, names in place of numbers, and
what is in place afterwards, in words.

The pages of the editor know all this one by one: a piece of news is found by its round, goods carry the number of the
thing that is sold, the next goal is named by its group. Here the tools know it as well. What an author would say is
taken as it is, what cannot work is refused with what to write instead, and the answer says in words what is there now.
"""
import json
import math
import re

import references
import server
from plain import clone, same
from record_ids import CHILDREN, LINKED
from studio_agent import AgentError, SEVERAL, is_number, near, number, shortened
from studio_logic import ALWAYS, FIRST_MONTH, GRADES, agreed, logic, round_text, rounds_of, season_of, when

SIDE_FIELDS = {'SwitchNoteCfg': ('name', 'note'), 'EventFolderCfg': ('name', 'note', 'color', 'order', 'events'), 'EventNoteCfg': ('state', 'note'), 'PersonOutfitCfg': ('slots',)}
ELSEWHERE = {  # new rows of these depend on what they hang on, which another tool knows
    'KZoneCommentCfg': '新评论请用 save_post：post 写动态编号，add_comments 写评论。编号由动态决定，自行新建的评论不会显示',
    'PhoneMsgCfg': '新短信请用 save_messages：新的一段写 sender 与 messages，已有的一段写 root 与 add',
    'ModFaceCfg': '新表情请用 import_assets：as 写 portrait，并写 person、expression'}
NUMBERS = {  # how a new record is numbered, said where a table is described
    'NewsCfg': '编号为 回合×100＋第几条，须连号。新建写 new:代号 与 round，编号自动排好。', 'MinigameActionCfg': '编号为 小游戏编号×100＋第几关，须连号。新建写 new:代号 与 game（小游戏或使用它的人物），编号自动排好。',
    'EndingPartCfg': '一段播完后接着播放编号 +1 的段落。在故事中间或末尾加一段：新建时写 after（上一段的编号或标题），后面的段落自动顺延，选项、职业与条件中的编号一起改。选项引出的几支也写 after，工具按选项的 part 加上“已选择该选项”的条件，各支不会串在一起；各支之后共同的段落，after 写带选项的那一段。单独的故事不写 after。', 'BookCfg': '书籍编号以 3 开头，写 new:代号 自动分配。',
    'ShopCfg': '编号与物品或书籍相同，键写其编号或名称；与新物品一起新建时用同一个 new:代号。', 'DIYCfg': '编号与物品相同，键写物品编号或名称；与新物品一起新建时用同一个 new:代号。', 'ActionEvtCfg': '编号与行动相同，键写行动编号或名称。',
    'LoveDrawCfg': '编号为 人物×100＋第几张。新建时写 npc。', 'LoveRibbonCfg': '编号为 人物×100＋第几条。新建时写 npc。', **{t: '编号与人物相同，键写人物编号或名称。' for t in ('PersonGrowCfg', 'KZoneProfileCfg', 'LoveVindicateRateCfg', 'LoveBadmintonCfg', 'BirthdayPaintGuessCfg')}, **{t: text + '。' for t, text in ELSEWHERE.items()}}
BETTER = {'PersonCfg': 'save_person', 'PersonGrowCfg': 'save_person', 'KZoneProfileCfg': 'save_person', 'PhoneMsgCfg': 'save_messages', 'KZoneContentCfg': 'save_post', 'KZoneCommentCfg': 'save_post', 'GiftEvtCfg': 'create_external_dialogue', 'ToggleCfg': 'create_switch', 'StoryOutlineCfg': 'save_outline', 'EventFolderCfg': 'organize_events', 'EventNoteCfg': 'organize_events'}
PER_PERSON = ('LoveDrawCfg', 'LoveRibbonCfg')
TRIP_SPOTS = (301, 302, 303, 304, 305, 306, 402, 404, 406, 503)  # the places the game has a free picture for
ONLY_HERE = {'EndingPartCfg': ('after',), 'MinigameActionCfg': ('game', 'npc'), **{t: ('npc',) for t in PER_PERSON}}  # written to find the number, no fields of the table
MEANS = {('ItemCfg', 'value', -1): '不可赠送', ('BookCfg', 'value', -1): '不可赠送', ('ItemCfg', 'sell', -1): '不可出售', ('BookCfg', 'sell', -1): '不可出售', ('ShopCfg', 'time', 0): '开局起', ('IntentCfg', 'group', 999): '单独的目标', ('IntentCfg', 'group', 100): '新年计划',
         ('ActionCfg', 'cnt', 0): '不限次数', ('PersonStateCfg', 'duration', 0): '永久', ('IntentCfg', 'round', 0): '不限期限', ('KZoneMessageBoardCfg', 'round', 0): '未写明', ('ShopCfg', 'time', 2077): '不自动上架', ('NewsCfg', 'type', 0): '热门（头条）'}
WORDS = {'precondition': '可选条件', 'condition': '条件', 'cond': '出现条件', 'check': '判定条件', 'effect': '效果', 'effect2': '判定失败的效果', 'reward': '奖励', 'fail': '失败效果', 'demand': '完成要求'}  # fields the schema has no word for
TITLES = {'InteractCfg': '闲聊', 'KZoneContentCfg': '企鹅动态', 'KZoneCommentCfg': '动态评论', 'KZoneProfileCfg': '企鹅空间资料', 'PersonGrowCfg': '人物成长', 'MinigameActionCfg': '小游戏关卡', 'EndingPartCfg': '结局段落', 'EndingOptionCfg': '结局选项', 'NegotiationPlayerCfg': '舌战对手', 'TraitsCfg': '特质', 'PersonStateCfg': '状态', 'GiftEvtCfg': '送礼反应', 'SwitchNoteCfg': '开关名称', 'EventFolderCfg': '剧情线', 'EventNoteCfg': '事件备注', 'PersonOutfitCfg': '服装名称'}  # what people call them
PICTURES = {'url', 'urls', 'url2', 'icon', 'img', 'imgs', 'texture'}
FACES = {'ItemCfg': 'item/img_shellbox_s', 'BookCfg': 'book/img_laofuzi', 'ActionCfg': 'action/img_star', 'ClubActivityCfg': 'action/img_star'}  # what the pages of the editor put on a new card
CHANGE = re.compile(r'\s*(?:([+\-＋－])\s*(\d+(?:\.\d+)?)\s*[%％]|[*×xX]\s*(\d+(?:\.\d+)?)|([+＋])\s*(\d+(?:\.\d+)?))\s*')
STORY_GOAL, PLAN_GOAL = 999, 100


def listed(value):
    return value if isinstance(value, list) else [] if value is None else [value]


def num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def bare(text):
    return re.sub(r'^《(.*)》$', r'\1', str(text).strip())


# ── time as an author writes it ──
def _months(r):
    year, season = season_of(r)
    small = {'春': (3, 4, 5), '秋': (9, 10, 11)}.get(season) or ({'夏': (6, 7, 8), '冬': (12, 1, 2)} if r < 27 else {'夏': (6,), '暑假': (7, 8), '冬': (12,), '寒假': (1, 2)})[season]
    return [(year + (r < 27 and season == '冬' and m < 3), m) for m in small]


def round_of(value, label='回合'):
    """33, “2008年9月”, “2008年秋”, “初二秋” or [2008, 9]: the round of the game."""
    if is_number(value):
        return number(value, label, 1, 61)
    agreed(value)
    text, found = str(value), None
    if isinstance(value, list) and len(value) == 2 and all(is_number(v) for v in value):
        text = f'{value[0]}年{value[1]}月'
    if m := re.search(r'(20\d\d)\s*[年./-]\s*(\d{1,2})', text):
        found = next((r for r in range(1, 62) if (int(m[1]), int(m[2])) in _months(r)), None)
    elif m := re.search(r'(20\d\d)\s*年?\s*的?(寒假|暑假|春|夏|秋|冬)', text):
        found = next((r for r in range(1, 62) if season_of(r) == (int(m[1]), m[2])), None)
    elif grade := next((g for g in GRADES[1:] if g in text), None):
        low, said = GRADES.index(grade), rounds_of(value)  # “初二下学期”, as everywhere else
        mine = range(3 + 4 * (low - 1), 7 + 4 * (low - 1)) if low < 7 else range(27 + 6 * (low - 7), min(62, 33 + 6 * (low - 7)))
        found = said[0] if said else None if re.search('[上下](?:学期|半)', text) else next((r for r in mine if season_of(r)[1] in text.replace(grade, '')), None) if re.search('寒假|暑假|[春夏秋冬]', text.replace(grade, '')) else mine[0]
    if not found:
        raise AgentError(f'{label}“{value}”无法识别。写回合 1 至 61，或“2008年9月”“初二秋”。')
    return found


def due_of(value, label):
    """The round at whose beginning a goal runs out: “初三结束”, “2011年暑假之前”, “高一秋”, 45."""
    if is_number(value):
        return number(value, label, 1, 61)
    said = re.fullmatch(r'(?:到|在)?(.+?)(结束|过后|之后|以后|为止|末|底|后)?(?:之前|以前|前|时|的时候)?', str(value).strip())
    rounds = rounds_of(said[1]) if said else []
    if not rounds:
        raise AgentError(f'{label}“{value}”无法识别。写“初三结束”“2011年暑假之前”，或回合 1 至 61。')
    at = rounds[-1] + 1 if said[2] else rounds[0]
    if at > 61:
        raise AgentError(f'{label}“{value}”已到毕业，游戏在 2013 年夏之后不再判定目标。不写期限即可。')
    return at


def month_of(value, label):
    """[2010, 9], the way the game notes when something begins."""
    if isinstance(value, list) and (not value or len(value) == 2 and all(isinstance(v, (int, float)) for v in value)):
        return value
    r = round_of(value, label)
    m = re.search(r'(20\d\d)\s*[年./-]\s*(\d{1,2})', str(value))
    return [int(m[1]), int(m[2])] if m else [season_of(r)[0], FIRST_MONTH[season_of(r)[1]]]


class Sheet:
    """The rows of one call, as they were given, with all that is needed to understand them."""

    def __init__(self, author, project, doc):
        self.a, self.pid, self.doc, self.store = author, project['id'], doc, author.store
        self.numbers, self.new, self.there, self.fields, self.kinds, self.fresh, self.notes = {}, set(), {}, {}, {}, {}, []
        self.heirs = {}  # {action: the one that takes its place}, as this call says
        from studio_author import Named
        self.story = Named(author, doc)  # events, options and lines are called by more than a name

    # ── what is there ──
    def rows(self, table):
        if table not in self.there:
            from studio_author import SIDE
            self.there[table] = self.a._side(self.pid, table) if table in SIDE else self.a._rows(self.pid, table)
        return self.there[table]

    def own(self, table, ident):
        from studio_author import SIDE
        return str(ident) in (self.rows(table) if table in SIDE else self.store.editing_rows(self.store.project(self.pid), table))

    def schema(self, table):
        """{field: its definition}, with fields only the original's rows show."""
        if table not in self.fields:
            if table in SIDE_FIELDS or table == 'StoryOutlineCfg' or table == 'PersonRomanceCfg':
                self.fields[table] = {f: {'name': f} for f in SIDE_FIELDS.get(table, ())}
            else:
                self.fields[table] = {f['name']: f for f in self.store.table_schema(table, self.rows(table)).get('fields', []) if isinstance(f, dict) and f.get('name')}
            self.kinds[table] = references.commands(self.fields[table].values())
        return self.fields[table]

    def kind(self, table, field):
        self.schema(table)
        return self.kinds[table].get(field)

    def places(self, table, field):
        """[(place, tables, its definition)] of a list of small lists such as [attribute, amount], or nothing."""
        spec = self.schema(table).get(field) or {}
        items = [(p['index'], references.tables((p.get('range') or {}).get('table')), p) for p in spec.get('itemFields') or []]
        return items or [(at, references.tables(target), {'index': at}) for at, target in references.PAIRS.get(table, {}).get(field, ())]

    def target(self, table, field):
        """The table a plain field points at."""
        if (table, field) == ('IntentCfg', 'next'):  # what is written there in the end is the group of that goal
            return ['IntentCfg']
        spec = self.schema(table).get(field) or {}
        found = references.points(table, field) or references.tables((spec.get('range') or {}).get('table'))
        return ['ItemCfg', 'BookCfg'] if found == ['ItemCfg'] and field in ('item', 'items') else found

    def label(self, table, row):
        import bench_api
        return bench_api.label(row) if isinstance(row, dict) else ''

    def called(self, table, ident, row=None):
        """A record in words, also where the table keeps no name of its own: goods are called like the thing that is sold."""
        row = row if row is not None else self.rows(table).get(str(ident)) or {}
        name = lambda t, i: self.label(t, next((self.rows(one).get(str(i)) for one in references.tables(t) if self.rows(one).get(str(i))), None) or {}) or str(i)
        if table == 'ToggleCfg' or table == 'SwitchNoteCfg':
            return (self.a._side(self.pid, 'SwitchNoteCfg').get(str(ident)) or {}).get('name') or str(ident)
        if table in LINKED or table in NOTED['PersonCfg']:
            return name(LINKED.get(table, 'PersonCfg'), int(ident))
        if table == 'GiftEvtCfg':
            return '送' + SEVERAL(name('PersonCfg', i) for i in listed(row.get('npc'))[:3]) + name('ItemCfg / BookCfg', row.get('item'))
        if table == 'MinigameActionCfg':
            return f'{name("MinigameCfg", int(ident) // 100)}第 {int(ident) % 100} 关'
        if table == 'JobUnlockCfg' and row.get('job'):
            return name('JobCfg', row['job'])
        if table == 'InteractCfg':  # the name in it is only that of the person
            return str(row.get('text') or row.get('name') or ident)
        return self.label(table, row) or self.label(table, {'content': row.get('desc')}) or str(ident)

    # ── a name finds its number ──
    def seek(self, tables, text, where):
        """The number of what is called this: made in this call, in the mod, or in the original."""
        if tables in (['EvtCfg'], ['OptionCfg'], ['TalkCfg']):
            try:
                return self.story.seek(tables[0], text, where)
            except AgentError as error:  # a dialogue outside the events has a name as well
                import studio_outside
                line = studio_outside.called(self.a, self.pid, self.doc, text) if tables == ['TalkCfg'] else 0
                if line:
                    return line
                raise AgentError(error.message + ('事件外对话写它的名称。' if tables == ['TalkCfg'] else ''), code=error.code) from None
        text = str(text).strip()
        for key in (text, 'new:' + text):
            if key in self.numbers:
                return self.numbers[key]
        if text.startswith('new:'):
            raise AgentError(f'“{text}”没有在本次 set 中新建。')
        made = [i for (t, i), row in self.fresh.items() if t in tables and bare(self.label(t, row)) == bare(text)]
        if made:
            return made[0]
        if tables == ['PersonCfg']:
            return self.a._speaker(self.doc, text)
        if tables == ['AudioCfg']:
            return self.a._audio(self.a._sounds(self.pid), text, 'music')
        if tables == ['ToggleCfg']:
            import bench_api
            hits = [k for k, r in bench_api._switch_rows(self.store, self.store.project(self.pid), {}, server).items() if r.get('name') == text]
            if not hits:
                raise AgentError(f'{where}：没有名为“{text}”的开关。用 list_switches 查看，或用 create_switch 新建。')
            return int(hits[0])
        found = [(t, k, bare(self.label(t, r))) for t in tables for k, r in self.rows(t).items()]
        hits = [(t, k) for t, k, name in found if name == bare(text)]
        hits = [h for h in hits if self.own(*h)] or hits
        if len(hits) > 1 and tables == ['ItemTagCfg']:  # the same tag stands there once more for what each person says about it
            hits = [min(hits, key=lambda h: int(h[1]))]
        if len(hits) == 1:
            return int(hits[0][1])
        what = '、'.join(self.titled(t) for t in tables)
        if hits:
            raise AgentError(f'{where}：{what}“{text}”有多个同名内容，请写编号：{SEVERAL(k for _, k in hits[:6])}。')
        raise AgentError(f'{where}：没有名为“{text}”的{what}。' + (near(bare(text), [n for *_, n in found], 4) or '请写编号，可用 find 查找。'))

    def titled(self, table):
        try:
            return TITLES.get(table) or self.store.table_schema(table).get('label') or table
        except server.ApiError:
            return table

    def command(self, kind, row, where):
        """Names in a condition or an effect become numbers: [20, 1, "林未晚", 5], [3, 2, "天台的风.去看看"]."""
        given, row = row, [_figure(v) for v in row]
        words = {n: v for n, v in enumerate(row) if isinstance(v, (str, dict))}
        keyed = {n for n, v in enumerate(given) if n > 1 and str(v).strip().split('.')[0] in self.story.digits}  # “1” may be the key of an event of this call
        if not words and not keyed or 0 in words:
            return row
        plain, places = [0 if isinstance(v, (str, dict)) else v for v in row], {}
        if kind == 'condition' and plain[0] == 3 and len(row) > 4 and 4 in words:
            raise AgentError(f'{where}：[3, …] 一条最多写两项，表示其一即可。全部满足时每项各写一条；三项以上其一即可时用开关：create_switch 新建，各处写效果 [100, 10, 开关]，条件写 [100, 10, 开关]。')
        for place, table in references.named(kind, plain):
            places.setdefault(place, []).append(table)
        words.update({n: str(given[n]).strip() for n in keyed if places.get(n) in (['EvtCfg'], ['OptionCfg'], ['TalkCfg'])})
        shapes = [t for t in references.templates()[kind].get(row[0], ()) if len(t['template']) == len(row) and all(plain[int(i)] == v for i, v in (t.get('match') or {}).items() if int(i) not in words)]
        for n, text in words.items():
            choice = next((v for t in shapes for p in t.get('parameters') or [] if p['index'] == n for v, said in (o if isinstance(o, list) else (o.get('value'), o.get('label')) for o in p.get('options') or []) if said == text), None)
            if choice is None and n not in places:
                raise AgentError(f'{where}中的“{text}”应为数字。写法用 list_commands(kind="{kind}") 查找。')
            row[n] = choice if choice is not None else self.seek(places[n], text, where)
        return row

    # ── one field ──
    def value(self, table, field, given, spec, old, like):
        """A field in the form the game keeps it, from what an author would write."""
        where, kind, order = f'{self.titled(table)}的“{spec.get("label") or field}”（{field}）', str(spec.get('type') or '').lower(), self.kind(table, field)
        kind = kind if kind and kind not in ('array', 'unknown', 'object') else 'list' if isinstance(like, list) else 'string' if isinstance(like, str) else 'float' if num(like) or like == 0 else kind
        if given is None or table in SIDE_FIELDS:
            return given
        if order:
            rows = _numbers(given) if isinstance(given, str) and _numbers(given) else [given] if isinstance(given, list) and given and not isinstance(given[0], list) else given
            if isinstance(rows, (str, list)) and rows not in ('', '无', 'none'):  # in the words the tools say it in
                names = self.a.names(self.pid, self.doc)
                rows = [self.a._worded(order, r if isinstance(r, str) else r[0], names, where, self.story) if isinstance(r, str) or isinstance(r, list) and len(r) == 1 and isinstance(r[0], str) else r for r in ([rows] if isinstance(rows, str) else rows)]
            if not isinstance(rows, list) or any(not isinstance(r, list) for r in rows):
                raise AgentError(f'{where}应为{"条件" if order == "condition" else "效果"}数组，例如 {json.dumps([[3, 1, 1740001]] if order == "condition" else [[1, 1, 0, 5]])}，写法用 list_commands(kind="{order}") 查找。')
            return [self.command(order, r, where) for r in rows]
        places = self.places(table, field)
        if places and kind.startswith('list'):
            return self.pairs(given, places, where, spec)
        if kind.startswith('list'):
            given = _numbers(given)[0] if isinstance(given, str) and re.fullmatch(r'[-\d.,，\s]+', given) and 'string' not in kind and _numbers(given) else listed(given)
            if table == 'ActionCfg' and field in ('beginTime', 'endTime'):
                return month_of(given if len(given) != 1 else given[0], where)
            if kind.startswith('list<list'):
                if given and not all(isinstance(v, list) for v in given):
                    raise AgentError(f'{where}应为数组的数组' + (f'，例如 {json.dumps(like, ensure_ascii=False)[:120]}' if like else '') + '。')
                return given
            if 'string' in kind and field in PICTURES:
                return [self.picture(v, where) if isinstance(v, str) else v for v in given]
            if 'string' in kind and not self.target(table, field):
                return [str(v) if isinstance(v, (int, float)) else v for v in given]
            found = [self.single(table, field, v, spec, where, 'int' if 'int' in kind or 'string' in kind else 'float') for v in given]
            return [str(v) for v in found] if 'string' in kind else found
        if field == 'round' and (table == 'NewsCfg' or table == 'KZoneMessageBoardCfg' and given):
            return round_of(given, where)
        if field == 'targetRound' and table == 'IntentCfg' and given:
            return due_of(given, where)
        if field in PICTURES and isinstance(given, str):
            return self.picture(given, where)
        if kind == 'string':
            if isinstance(given, (list, dict)):
                raise AgentError(f'{where}应为文字：{json.dumps(given, ensure_ascii=False)[:60]}。')
            return str(given)
        if isinstance(given, str) and num(old) is old and (m := CHANGE.fullmatch(given)) and not is_number(given):  # “+20%” of what is there now
            new = old * (1 + (1 if m[1] in '+＋' else -1) * float(m[2]) / 100) if m[1] else old * float(m[3]) if m[3] else old + float(m[5])
            return math.floor(new + .5 + 1e-9) if old == int(old) else round(new + 1e-9, 2)
        return self.single(table, field, given, spec, where, kind)

    def picture(self, given, where):
        """The file of a picture that was called by its name. The game's own are written with their folder, and none has a Chinese name."""
        text = given.strip()
        if not text or re.search(r'[\\/]', text) or not re.search('[\u4e00-\u9fff]', text):
            return given
        import mod_check
        project, plain = self.store.project(self.pid), lambda n: re.sub(r'\.(png|jpe?g|webp)$', '', str(n), flags=re.I)
        for table, field in (('CGCfg', 'urls'), ('BgCfg', 'url')):
            for key, row in self.store.editing_rows(project, table).items():
                if isinstance(row, dict) and self.label(table, row) == plain(text) and (url := next(iter(listed(row.get(field) or row.get('url'))), '')):
                    return url
        files = [f for f in mod_check._media(project.path)[1].values() if plain(f.rsplit('/', 1)[-1]) == plain(text)]
        if len(files) == 1:
            return '\\'.join(['Mods', project.package, *files[0].split('/')])
        raise AgentError(f'{where}：没有名为“{text}”的图片。写已导入的 CG、背景的名称或 list_assets(kind="files") 中的 url；尚未导入时用 import_assets，into 写 {{"table", "id", "field"}} 直接填入。')

    def single(self, table, field, given, spec, where, kind):
        """One number, or the name of what it stands for."""
        given = _figure(int(given) if isinstance(given, bool) else given)
        if isinstance(given, str):
            meant = next((v for (t, f, v), said in MEANS.items() if (t, f, said) == (table, field, given.strip())), None)  # as the answers of the tools call it
            if meant is not None:
                return meant
            for c in spec.get('choices') or []:
                if given == c.get('label') or given == str(c.get('label')).split(' · ')[-1]:
                    return c['id']
            tables = self.target(table, field)
            if tables:
                return self.seek(tables, given, where)
            if kind in ('int', 'float', 'double', 'long'):
                raise AgentError(f'{where}应为数字：“{given[:40]}”。' + (f'可写：{SEVERAL(str(c.get("label")) for c in spec["choices"])}。' if spec.get('choices') else ''))
        if isinstance(given, (list, dict)) and kind in ('int', 'float', 'double', 'long'):
            if isinstance(given, list) and len(given) == 1:
                return self.single(table, field, given[0], spec, where, kind)
            raise AgentError(f'{where}应为数字：{json.dumps(given, ensure_ascii=False)[:60]}。')
        if kind in ('int', 'long') and isinstance(given, float) and given != int(given):
            raise AgentError(f'{where}应为整数：{given}。写成小数时游戏会忽略整条内容。')
        return given

    def pairs(self, given, places, where, spec):
        """[[7, 15]] from {"精力": 15}, [7, 15] or “7,15”."""
        size, say = max(at for at, *_ in places) + 1, '、'.join(p.get('label') or f'第 {at + 1} 项' for at, _, p in places)
        given = _numbers(given) if isinstance(given, str) and _numbers(given) else [[k, *listed(v)] for k, v in given.items()] if isinstance(given, dict) else [given] if isinstance(given, list) and given and not isinstance(given[0], (list, dict)) else given
        out = []
        for row in listed(given):
            row = list(row.values()) if isinstance(row, dict) else row
            if spec.get('itemFields') and isinstance(row, list) and size == 2 and len(row) == 4 and row[:2] == [1, 1]:  # written like an effect
                row = [row[2], abs(num(row[3]))]
            if not isinstance(row, list) or spec.get('itemFields') and len(row) != size:
                raise AgentError(f'{where}的每一项应为 [{say}]：{json.dumps(row, ensure_ascii=False)[:60]}。{spec.get("description") or ""}')
            row = [_figure(v) for v in row]
            for at, tables, p in places:
                if at < len(row) and isinstance(row[at], str):
                    hit = next((c['id'] for c in p.get('choices') or [] if c.get('label') == row[at]), None)
                    row[at] = hit if hit is not None else self.seek(tables, row[at], where)
            out.append(row)
        return out

    # ── what is in place, in words ──
    def said(self, table, field, value, name):
        spec, order = self.schema(table).get(field) or {}, self.kind(table, field)
        if value in (None, '', []):
            return '无'
        if (table, field) == ('IntentCfg', 'next'):
            mates = [self.label(table, r) for r in self.rows(table).values() if num(r.get('group')) == value]
            return ('随机抽取：' if len(mates) > 1 else '') + SEVERAL(mates[:6]) if value and mates else f'目标组 {value}' if value else '无'
        if isinstance(value, list) and field in ('beginTime', 'endTime', 'date') and all(num(v) is v for v in value):
            return ' '.join(f'{int(v)} {word}' for v, word in zip(value, '年月日'))
        if order and isinstance(value, list):
            return SEVERAL(logic().say(order, r, name) for r in value if isinstance(r, list))
        if (table, field) == ('KZoneCommentCfg', 'roles') and isinstance(value, list) and value:  # who writes, and whom it answers: -1 is the post itself
            return name('PersonCfg', value[0]) + (f' 回复 {name("PersonCfg", value[1])}' if len(value) > 1 and value[1] != -1 else '')
        plain = lambda v: int(v) if isinstance(v, str) and v.isdigit() else v
        point = lambda tables, v: self.pointed(tables, plain(v), name) if tables and isinstance(plain(v), int) else self.pointed(tables, int(v), name) if tables and num(v) is v and v == int(v) else self.one(table, field, v, spec)
        places = {at: (tables, p) for at, tables, p in self.places(table, field)}
        if places and isinstance(value, list):
            show = lambda at, v: next((c['label'] for c in places[at][1].get('choices') or [] if c['id'] == v), None) or point(places[at][0], v) if at in places else _short(v)
            title = lambda at: (places[at][1].get('label') or '') + ' ' if len(places) > 2 and at in places else ''
            return '；'.join(('，' if len(places) > 2 else ' ').join(title(at) + str(show(at, v)) for at, v in enumerate(row)) for row in value[:8] if isinstance(row, list))
        tables = self.target(table, field)
        if isinstance(value, list):
            return SEVERAL(str(point(tables, v)) if not isinstance(v, list) else _short(v) for v in value[:12]) + ('……' if len(value) > 12 else '')
        if tables and num(value) is value and value == int(value) and value >= 0:
            return self.pointed(tables, int(value), name) + (f'（{int(value)}）' if value else '')
        return self.one(table, field, value, spec)

    def pointed(self, tables, ident, name):
        if tables[0] == 'ShopCfg':
            return self.called('ShopCfg', ident) if ident else '无'
        return name(' / '.join(tables), ident) if ident or any('0' in self.rows(t) for t in tables) and tables != ['MapCfg'] else '无'

    def one(self, table, field, value, spec):
        if (table, field) == ('IntentCfg', 'targetRound') and 0 < num(value) < 62:
            return f'{round_text(int(value))}开始时未完成即失败'
        return MEANS.get((table, field, value)) or next((str(c.get('label')) for c in spec.get('choices') or [] if c.get('id') == value), None) or (f'{round_text(int(value))}' if field == 'round' and table in ('NewsCfg', 'KZoneMessageBoardCfg') and 0 < num(value) < 62 else _short(value))

    def tell(self, table, row, was, name, given=()):
        """{label: value} of a new record, or {label: before → now} of a changed one."""
        titles, out = {f: s.get('label') if s.get('label') not in (None, '', f) else f for f, s in self.schema(table).items()}, {}
        for field, value in row.items():
            if field == 'id' or str(field).startswith('studio'):
                continue
            if was is None:
                if value not in (None, '', [], 0) or field in given or (table, field, 0) in MEANS and value == 0:
                    out[titles.get(field, field)] = self.said(table, field, value, name)
            elif not same(was.get(field), value) and not (was.get(field) in (None, '', [], 0) and value in (None, '', [], 0)):
                out[titles.get(field, field)] = f'{self.said(table, field, was.get(field), name)} → {self.said(table, field, value, name)}'
        return out


def _figure(value):
    if isinstance(value, str) and re.fullmatch(r'\s*-?\d+(\.\d+)?\s*[%％]?\s*', value):
        text = value.strip()
        found = float(text.rstrip('%％')) / (100 if text[-1] in '%％' else 1)
        return int(found) if found == int(found) else found
    return value


def _numbers(text):
    """“7,15;30,5”, the way the game's own editor writes lists of numbers."""
    rows = [re.split(r'\s*[,，]\s*', part.strip()) for part in re.split('[;；]', str(text)) if part.strip()]
    return [[_figure(v) for v in row] for row in rows] if rows and all(re.fullmatch(r'-?\d+(\.\d+)?', v) for row in rows for v in row) else None


def _short(value, size=60):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = re.sub(r'\s+', ' ', text)
    return f'“{text[:size]}{"…" if len(text) > size else ""}”' if isinstance(value, str) else text[:size]


# ── numbers of new records ──
def _number(sheet, table, key, row, taken):
    rows, free = sheet.rows(table), lambda start: next(n for n in range(start, start + 100000) if str(n) not in rows and n not in taken)
    if table == 'NewsCfg':
        if row.get('round') in (None, ''):
            raise AgentError(f'新闻“{key}”需要写明 round（回合），例如 33 或“2008年9月”。')
        return free(round_of(row['round'], '新闻的 round') * 100 + 1)
    if table == 'MinigameActionCfg':
        given, games = row.get('game', row.get('npc')), sheet.rows('MinigameCfg')
        if given in (None, ''):
            mine = {num(r.get('minigame')): sheet.called('PersonCfg', k) for k, r in sheet.rows('PersonGrowCfg').items() if sheet.own('PersonGrowCfg', k) and num(r.get('minigame'))}
            raise AgentError('新关卡需要写明 game（小游戏，或使用它的人物）。' + ''.join(f'{who}的{sheet.called("MinigameCfg", g)}写 game={g}，下一关为 {free(g * 100 + 1)}。' for g, who in mine.items()))
        given = _figure(given)
        game = int(given) if is_number(given) and str(int(given)) in games else None
        if game is None:
            hits = [k for k, r in games.items() if sheet.label('MinigameCfg', r) == str(given).strip()]
            game = int(hits[0]) if len(hits) == 1 else int(num((sheet.rows('PersonGrowCfg').get(str(sheet.seek(['PersonCfg'], given, 'game') if isinstance(given, str) else given)) or {}).get('minigame')))
        if not game:
            raise AgentError(f'“{given}”没有共同游玩的小游戏。请先用 save_person 的 minigame 设置。')
        return free(game * 100 + 1)
    if table in PER_PERSON:
        if row.get('npc') in (None, ''):
            raise AgentError(f'{sheet.titled(table)}需要写明 npc（人物）。')
        return free(sheet.seek(['PersonCfg'], row['npc'], 'npc') * 100 + 1)
    if table == 'ClubDepartmentCfg':  # a number above 99 is left out when the game works out what the departments bring
        return free(8)
    if table == 'TripSpotCfg':
        spot = next((n for n in TRIP_SPOTS if str(n) not in rows and n not in taken), None)
        if not spot:
            raise AgentError('可用的 10 张景点配图已全部使用，无法继续添加景点。')
        return spot
    if table == 'KZoneContentCfg' and row.get('title'):
        return free(9930001)
    if table == 'EndingPartCfg':  # a story of its own has room behind it and nothing directly in front
        start = int(sheet.store.record_ids.allocate(table, rows)) // 100 * 100 + 1
        while any(str(n) in rows or n in taken for n in range(start - 1, start + 60)):
            start += 100
        return start
    return int(sheet.store.record_ids.allocate(table, {**rows, **dict.fromkeys(map(str, taken), {})}))


def _keys(sheet, records):
    """{(table, key as it was written): number}. A name stands for the record that is called so."""
    out, waiting = {}, {}
    for table in sorted(records, key=lambda t: t in LINKED):
        for key, row in records[table].items():
            if is_number(key):
                out[table, key] = int(key)
                continue
            text, owner = str(key).strip(), references.tables(LINKED.get(table))
            beside = next(((t, k) for t in owner for k, r in records.get(t, {}).items() if text.removeprefix('new:') in (str(k).removeprefix('new:'), r.get('name'))), None)  # the thing itself, in the same call
            if beside in out:
                out[table, key] = out[beside]
                continue
            text = str(beside[1]) if beside else text
            if not beside and not text.startswith('new:'):
                look, name = owner or ['ToggleCfg' if table == 'SwitchNoteCfg' else table], bare(row.get('name') or '')
                if look == ['ToggleCfg']:
                    import bench_api
                    hits = [('ToggleCfg', k) for k, r in bench_api._switch_rows(sheet.store, sheet.store.project(sheet.pid), {}, server).items() if r.get('name') == text]
                else:
                    hits = [(t, k) for t in look for k, r in sheet.rows(t).items() if bare(sheet.label(t, r)) == bare(text)]
                    hits = [h for h in hits if sheet.own(*h)] or (hits if owner or name != bare(text) else [])
                    if not hits and look == ['PersonCfg'] and (owner or not name):
                        hits = [('PersonCfg', str(sheet.a._speaker(sheet.doc, text)))]
                if len(hits) > 1:
                    raise AgentError(f'{table} 的“{text}”有多个同名内容，请以编号作键：{SEVERAL(k for _, k in hits[:6])}。')
                if hits:
                    out[table, key] = int(hits[0][1])
                    continue
                if owner:
                    raise AgentError(f'{table} 的键“{text}”无效。{NUMBERS[table]}')
                if not sheet.label(table, row) and any(sheet.label(table, r) for r in list(sheet.rows(table).values())[:50]):  # a slip in the name, or a new thing without one
                    raise AgentError(f'没有名为“{text}”的{sheet.titled(table)}。' + near(bare(text), [bare(sheet.label(table, r)) for r in sheet.rows(table).values()], 4) + '修改时键写编号或名称；新建时键写 new:代号，并写明名称。')
            waiting.setdefault('new:' + text.removeprefix('new:'), []).append((table, key, row))
    for name, uses in waiting.items():
        first = [u for u in uses if u[0] not in LINKED]
        if not first:
            raise AgentError(f'{uses[0][0]} 的“{name}”没有对应的新内容。{NUMBERS[uses[0][0]]}')
        table, key, row = first[0]
        if table in ELSEWHERE:
            raise AgentError(ELSEWHERE[table] + '。')
        taken, wish = {*sheet.numbers.values(), *out.values()}, row.get('id')
        found = int(wish) if is_number(wish) and int(wish) > 0 and str(int(wish)) not in sheet.rows(table) and int(wish) not in taken else _number(sheet, table, key, row, taken)
        sheet.numbers[name] = found
        out.update({(t, k): found for t, k, _ in uses})
    return out


# ── what a new record starts with ──
def _start(sheet, table, row):
    """What the pages of the editor put into a new record where the author says nothing. A 0 or an empty list in the wrong
    place makes a thing nobody can own, goods nobody can buy, a job that ends the game with an error."""
    from studio_author import Author
    if table in SIDE_FIELDS:
        return {}
    if table == 'PersonCfg':
        return clone(Author.PERSON)
    if table == 'PersonGrowCfg':
        return clone(Author.GROWTH)
    sample, out = next((r for r in sheet.store.catalog_rows(table).values() if isinstance(r, dict)), {}), {}
    for field, spec in {**{f: {} for f in sample}, **sheet.schema(table)}.items():
        kind, like = str(spec.get('type') or '').lower(), sample.get(field)
        out[field] = clone(spec['default']) if spec.get('default') is not None else [] if kind.startswith(('list', 'array')) or isinstance(like, list) else '' if kind == 'string' or isinstance(like, str) else 0 if kind in ('int', 'float', 'double', 'long') or num(like) or like == 0 else None
    if table == 'ItemCfg':
        out.update(maxcount=10 if row.get('type') == 1 else 1, rarity=1)
    return out


def _complete(sheet, table, ident, row, given, fresh):
    """What the pages keep in step by themselves: the marks of what an action brings, the kind of a thing in the shop."""
    gains = lambda rows: list(dict.fromkeys(int(e[2]) for e in rows or [] if isinstance(e, list) and len(e) > 3 and e[:2] == [1, 1] and num(e[2]) is e[2]))
    if table == 'ActionCfg' and 'attrs' not in given and ('effect' in given or fresh):
        row['attrs'] = [str(v) for v in gains(row.get('effect'))]
    if table == 'ItemCfg' and row.get('type') == 1 and {'type', 'effect'} & set(given) and row.get('effect') and not row.get('usingEffect'):  # what is eaten works once, by its other field
        row['usingEffect'], row['effect'] = row['effect'], []
        sheet.notes.append(f'“{row.get("name")}”为消耗品，效果已写入“使用效果”（usingEffect），使用时生效。')
    if table in FACES and fresh and not row.get('icon'):
        row['icon'], whose = _face(sheet, ident, row) if table == 'ActionCfg' else (FACES[table], '')
        sheet.notes.append(f'“{row.get("name")}”没有写 icon，暂用{whose or "默认"}图标 {row["icon"]}。可改写为同类原版内容的 icon，或用 import_assets 导入自备图片（as 写 {"action_icon" if table != "ItemCfg" else "icon"}，into 写本条的 icon）。')
    if table == 'ActionCfg' and 'needExp' in given and num(row.get('needExp')):
        sheet.notes.append(f'“{row.get("name")}”做满 {row["needExp"]:g} 次后' + (f'由“{sheet.called("ActionCfg", int(row["next"]), sheet.fresh.get(("ActionCfg", int(row["next"]))))}”取代' if num(row.get('next')) else '获得精通奖励') + '。次数从 2008 年春（初一）起计算，此前执行的不算。')
    if table == 'IntentCfg' and 'round' in given and num(row.get('round')) and (begins := _begins(sheet, row)):
        due = begins + int(row['round'])
        sheet.notes.append(f'“{row.get("name")}”在{round_text(begins)}出现，' + (f'{round_text(due)}开始时未完成即失败' if due < 62 else '期限超过毕业，不会失败') + '。要以某个时间为期限时，round 写“初三结束”“2011年暑假之前”。')
    if table == 'MovieCfg' and 'attrs' not in given and ('effects' in given or fresh):
        row['attrs'] = gains(row.get('effects'))
    if table == 'MovieCfg' and 'attrs' in given and set(gains(row.get('effects'))) - {num(v) for v in row.get('attrs') or []}:
        sheet.notes.append(f'“{row.get("name")}”的展示属性与观影效果不一致，售票处屏幕只显示写明的几项。不写 attrs 时按效果自动填写。')
    if table == 'MovieCfg' and str(row.get('name') or '').startswith('《'):  # the game puts them itself
        row['name'] = bare(row['name'])
    if table == 'BookCfg' and 'name' in given and not str(row['name']).startswith('《'):  # here it does not
        row['name'] = f'《{row["name"]}》'
    if table == 'NewsCfg' and fresh:
        row['round'] = ident // 100
    if table == 'KZoneMessageBoardCfg' and (fresh or {'round', 'cond'} & set(given)):  # the game shows none without a condition, and looks at it only in the one round
        words = f'留言“{str(row.get("content") or "")[:16]}”'
        if num(row.get('round')) and not row.get('cond'):
            row['cond'] = [list(ALWAYS)]
            sheet.notes.append(f'{words}没有显示条件时游戏不会显示，已写入“始终成立”[999, 1000]，在{round_text(row["round"])}显示。')
        elif row.get('cond') and not num(row.get('round')) and 'round' not in given and (at := _only_round(sheet, row['cond'])):
            row['round'] = at
            sheet.notes.append(f'{words}的条件只可能在{round_text(at)}满足，显示回合（round）已写为该回合。')
        early, late, event = _until(sheet, row)  # looked at when the round begins and whenever a dialogue of it is over, in this one round only
        if event and early <= num(row.get('round')) < late:
            sheet.notes.append(f'{words}只在{round_text(row["round"])}这一回合检查，“{sheet.called("EvtCfg", event)}”可以到{round_text(late)}才触发，触发得晚时不会显示。需要演完就显示时，在该事件结尾的句子上写效果 [23, 2, {ident}]（edit_line 的 effect）。')
    if table == 'ShopCfg' and fresh:
        thing = next((r for t in ('ItemCfg', 'BookCfg') for r in [sheet.fresh.get((t, ident)) or sheet.rows(t).get(str(ident))] if r), {})
        if 'type' not in given:
            row['type'] = 3 if num(thing.get('type')) > 3000 else num(thing.get('type'))
        if 'limcount' not in given:
            row['limcount'] = 0 if row['type'] == 1 else row.get('maxcount') or 1
    if table == 'DIYCfg' and fresh and not row.get('icon'):
        row['icon'] = (sheet.fresh.get(('ItemCfg', ident)) or sheet.rows('ItemCfg').get(str(ident)) or {}).get('icon') or ''
    if table == 'EndingPartCfg' and fresh and 'type' not in given:
        row['type'] = 1 if row.get('step') in (2, 3, 5) else 0
    if table == 'InteractCfg' and fresh and row.get('npc'):
        who = sheet.called('PersonCfg', row['npc'])
        row['name'], row['text'] = row.get('name') or who, row.get('text') or f'正在和{who}聊天'


def _face(sheet, ident, row):
    """(the picture, whose it is) for an action without one: that of the action it takes the place of, else of the original's that is most like it."""
    before = next((r for k, r in sheet.rows('ActionCfg').items() if r.get('icon') and (num(r.get('next')) == ident or sheet.heirs.get(int(k)) == ident)), None)
    if before:
        return before['icon'], f'“{before.get("name")}”的'
    first = lambda r: next((e[2] for e in r.get('effect') or [] if isinstance(e, list) and len(e) > 3 and e[:2] == [1, 1]), None)
    like = lambda r: 4 * (first(r) == first(row)) + 2 * (num(r.get('label')) == num(row.get('label'))) + (num(r.get('map')) == num(row.get('map')))
    found = [r for r in sheet.store.catalog_rows('ActionCfg').values() if isinstance(r, dict) and '/' in str(r.get('icon') or '') and first(r) is not None]
    best = max(found, key=like, default=None)
    return (best['icon'], f'原版“{best.get("name")}”的') if best and like(best) > 3 else (FACES['ActionCfg'], '')


def _begins(sheet, row):
    """The one round in which a goal appears, as far as its condition says so: the round after the event it waits for."""
    from studio_plot import asked
    rounds, timed = when(row.get('condition'))
    waits = [when((sheet.doc['events'].get(str(v)) or {}).get('condition')) for got in map(asked, row.get('condition') or []) if got and got[:2] == (1, True) for v in got[2][:1]]
    ends = [r[0] + 1 for r, t in waits if t and len(r) == 1]
    return max(ends) if ends and len(ends) == len(waits) and max(ends) < 62 else rounds[0] if timed and len(rounds) == 1 and not waits else 0


def _only_round(sheet, rows):
    """The one round in which these conditions can come true: their own time, or that of the event they wait for."""
    from studio_plot import asked
    spans = [when(rows)] + [when((sheet.doc['events'].get(str(got[2][0])) or {}).get('condition')) for got in map(asked, rows) if got and got[:2] == (1, True) and len(set(got[2])) == 1]
    found = [set(rounds) for rounds, timed in spans if timed]
    found = set.intersection(*found) if found else set()
    return found.pop() if len(found) == 1 else 0


def _until(sheet, row):
    """(first round, last round, event) of the event an entry waits for, the one that can come last."""
    from studio_plot import asked
    spans = []
    for got in map(asked, row.get('cond') or []):
        for event in got[2][:1] if got and got[:2] == (1, True) else ():
            rounds, timed = when((sheet.doc['events'].get(str(event)) or {}).get('condition'))
            spans.append((rounds[0], rounds[-1], event) if timed and rounds else (1, 61, event))
    return max(spans, key=lambda s: s[1], default=(0, 0, 0))


# ── goals that follow each other ──
def _goals(sheet, rows, given):
    """The game looks for the next goal by its group and takes one of it, and a goal that only names the one before it never
    comes at all. An author names the goal itself."""
    every, notes = {**sheet.rows('IntentCfg'), **{str(i): r for i, r in rows.items()}}, []
    mates = lambda group: [int(k) for k, r in every.items() if num(r.get('group')) == group]

    def lead(goal):
        """The group that stands for this goal alone; it gets one of its own if it has none."""
        row = every[str(goal)]
        group = num(row.get('group'))
        if group not in (0, STORY_GOAL, PLAN_GOAL, 12, -1) and (mates(group) == [goal] or not sheet.own('IntentCfg', goal) and goal not in rows):
            return group
        if not sheet.own('IntentCfg', goal) and goal not in rows:
            raise AgentError(f'原版目标“{sheet.called("IntentCfg", goal)}”不能直接作为后续目标。请在完成后的对话（finishTalk）中用效果 [70, 1, {goal}] 添加。')
        rows.setdefault(goal, clone(row))['group'] = goal
        every[str(goal)] = rows[goal]
        return goal
    for ident, row in list(rows.items()):
        wish = num(row.get('next')) if 'next' in given.get(ident, ()) else 0
        if wish and str(int(wish)) in every:  # the number of a goal, not of a group that happens to be called so
            if wish == ident:
                raise AgentError(f'目标“{row.get("name")}”的 next 不能是它本身。')
            row['next'] = lead(int(wish))
            other = every[str(int(wish))]
            notes.append(f'“{row.get("name")}”完成并领取奖励后，立即接到“{sheet.label("IntentCfg", other)}”' + ('（同组还有其他目标，随机抽取一个）' if len(mates(row['next'])) > 1 else '') + '。')
        elif wish and not mates(wish):
            raise AgentError(f'next 指向的目标 {int(wish)} 不存在。写后续目标的编号、名称或 new:代号。')
        before = num(row.get('before')) if 'before' in given.get(ident, ()) else 0
        if before and num(row.get('group')) == STORY_GOAL and not row.get('condition') and not any(num(r.get('next')) == num(row.get('group')) != STORY_GOAL for r in every.values()):
            row['condition'] = [[15, 1, int(before)]]
            notes.append(f'“{row.get("name")}”在“{sheet.label("IntentCfg", every.get(str(int(before))) or {})}”完成后的下一回合出现。需要立即接上时，改在前一个目标上写 next。')
    return notes


# ── numbers that have to follow each other ── the parts of an ending, the news of a round, the levels of a game
def _apart(sheet, tables, chain, asked, given):
    """Parts behind a choice belong to the option that leads to them, and the game plays on by numbers, through those of every other
    option as well. The original's own ask for their option, [200, 7, option], and so do these. [what has to be said about it]"""
    rows, options = {**sheet.rows('EndingPartCfg'), **tables['EndingPartCfg']['set']}, {**sheet.rows('EndingOptionCfg'), **tables.get('EndingOptionCfg', {}).get('set', {})}
    at, led, mine, told = {part: n for n, part in enumerate(chain)}, {}, {}, {}
    for part in chain:
        for option in listed(rows[str(part)].get('options')):
            row = options.get(str(option)) or {}
            ways = [num(row.get('part')), num(row.get('part2')) if row.get('cond') else 0]  # part2 when the condition of the option does not hold
            for to, other in (ways, ways[::-1]):
                if at.get(to, -1) > at[part]:
                    led.setdefault(to, []).append((int(option), other))
    for part in chain:
        if part in led:
            ways = led[part]
            mine[part] = [[200, 7, *dict.fromkeys(o for o, _ in ways)], *([[200, -5, ways[0][1]]] if len(ways) == 1 and -1 < at.get(ways[0][1], -1) < at[part] else [])]
        else:  # behind a part with a choice, and no option leads there: what all of them go on with
            mine[part] = mine.get(asked[part], []) if part in asked else [c for c in rows[str(part)].get('cond') or [] if isinstance(c, list) and c[:2] == [200, 7]]
        if part in asked and mine[part]:
            row = tables['EndingPartCfg']['set'][str(part)]
            if (row.get('cond') or 'cond' not in given.get(('EndingPartCfg', part), ())) and not any(isinstance(c, list) and c[:1] == [200] and c[1:2] in ([7], [5], [-5]) for c in row.get('cond') or []):
                row['cond'] = [*clone(mine[part]), *(row.get('cond') or [])]
                text = '、'.join(f'“{str((options.get(str(o)) or {}).get("txt") or o)[:16]}”' for o in mine[part][0][2:])
                told[text] = told.get(text, 0) + 1
    return ['选项引出的段落已写入条件“本局结局已选择该选项”[200, 7, 选项]：' + '，'.join(f'{text} {n} 段' for text, n in told.items()) + '。各支不会接着播放另一支。各支之后共同的段落，after 写带选项的那一段；有意让两支汇合时去掉该条件。'] if told else []


def _parts(sheet, tables, asked, given):
    """{old number: new one} for parts that go behind another one. The game plays the part with the next number, so what
    comes after a new one moves on, and the whole story goes to a free place when there is no room behind it."""
    rows, order, heads, out = {**sheet.rows('EndingPartCfg'), **tables['EndingPartCfg']['set']}, {}, {}, {}
    options = {**sheet.rows('EndingOptionCfg'), **tables.get('EndingOptionCfg', {}).get('set', {})}
    for ident, after in asked.items():
        order.setdefault(after, []).append(ident)

    def behind(part, todo):
        """What stands behind a part: the new ones that go there, then the rest. What all ways of a choice go on with comes after them."""
        new, ways, last = order.get(part, []), {int(o) for o in listed(rows[str(part)].get('options'))}, 0
        if not ways:
            return [*new, *todo]
        leads = lambda i: any(num(options.get(str(o), {}).get(f)) == i for o in ways for f in ('part', 'part2'))
        for n, i in enumerate(todo, 1):
            if leads(i) or any(isinstance(c, list) and c[:2] == [200, 7] and ways & set(c[2:]) for c in rows[str(i)].get('cond') or []):
                last = n
                ways |= {int(o) for o in listed(rows[str(i)].get('options'))}
        return [*(i for i in new if leads(i)), *todo[:last], *(i for i in new if not leads(i)), *todo[last:]]
    follows, placed = lambda n: str(n) in rows and n not in asked and not num(rows[str(n)].get('step')), set()
    for after in order:
        if after not in asked:
            if str(after) not in rows:
                raise AgentError(f'after 指向的段落 {after} 不存在。')
            head = after
            while follows(head) and str(head - 1) in rows and head - 1 not in asked:
                head -= 1
            heads[head] = True
    for head in heads:
        old = [head]
        while follows(old[-1] + 1):
            old.append(old[-1] + 1)
        alien = next((i for i in old if not sheet.own('EndingPartCfg', i) and ('EndingPartCfg', str(i)) not in sheet.new), None)  # a story may be written in one step
        if alien:
            raise AgentError(f'段落 {alien} 属于原版结局，不能在其中插入。请写成单独的故事，用选项或条件接上。')
        chain, todo = [], list(old)
        while todo:
            chain.append(todo.pop(0))
            todo = behind(chain[-1], todo)
        sheet.notes += _apart(sheet, tables, chain, asked, given)
        placed.update(chain)
        room = not any(str(n) in rows and n not in asked for n in range(old[-1] + 1, head + len(chain) + 1))
        start = head if room else _number(sheet, 'EndingPartCfg', '', {}, set(sheet.numbers.values()))
        out.update({was: start + n for n, was in enumerate(chain) if was != start + n})
        for ident in chain:
            if ident in asked:
                tables['EndingPartCfg']['set'][str(ident)].update(step=0, type=num(rows[str(head)].get('type')), job=num(rows[str(head)].get('job')))
    if set(asked) - placed:
        raise AgentError('以下段落的 after 互相指向，无法确定先后：' + SEVERAL(f'“{sheet.label("EndingPartCfg", rows[str(i)]) or i}”' for i in sorted(set(asked) - placed)) + '。')
    return out


def _closed(sheet, table, gone):
    """{old number: new one} of the mod's own rows behind these: the game stops looking at the first number that is missing."""
    out, seen, rows, native = {}, set(), sheet.rows(table), sheet.store.catalog_rows(table)
    gone = {int(i) for i in gone if str(i) not in native}
    if table == 'EndingPartCfg':
        for first in sorted(gone):
            n = free = first  # where the reader has chosen, the game goes on with the answer and not with the next number, unless the answers stand there one behind the other
            while n not in seen and str(n) in rows and sheet.own(table, n) and (n == first or not num(rows[str(n)].get('step')) and (not rows[str(n - 1)].get('options') or any(isinstance(c, list) and c[:2] == [200, 7] for c in rows[str(n)].get('cond') or []))):
                seen.add(n)
                if n not in gone:
                    out[n], free = free, free + 1
                n += 1
        return out
    for block in {i // 100 for i in gone}:
        free = min(i for i in gone if i // 100 == block)
        for n in sorted(int(k) for k in rows if int(k) // 100 == block and int(k) > free):
            if n not in gone and str(n) not in native:
                out[n], free = free, free + 1
    return out


def _moved(sheet, tables, moves):
    """Every record of the mod that names one of these numbers, and the records themselves at their new places."""
    mapping, ids, project = {t: {str(a): b for a, b in found.items()} for t, found in moves.items()}, sheet.store.record_ids, sheet.store.project(sheet.pid)
    for name in {*(n.removesuffix('.json') for n in sheet.store.cfg_files(project)), *tables}:
        if not name.endswith('Cfg') or name in SIDE_FIELDS or name in ('TalkCfg', 'OptionCfg', 'EvtCfg'):
            continue
        kept, part = sheet.store.editing_rows(project, name), tables.get(name, {})
        turned = ids.rewrite(name, {k: r for k, r in {**kept, **part.get('set', {})}.items() if k not in part.get('remove', ())}, mapping)
        if name in moves:
            turned = {str(moves[name].get(int(k), int(k))): {**r, 'id': moves[name].get(int(k), int(k))} for k, r in turned.items()}
        new, gone = {k: r for k, r in turned.items() if not same(kept.get(k), r)}, [k for k in kept if k not in turned]
        if new or gone:
            tables[name] = {'set': new, 'remove': gone, 'base': {k: clone(kept[k]) for k in new if k in kept}}
    sheet.numbers = {k: next((found[v] for found in moves.values() if v in found), v) for k, v in sheet.numbers.items()}


# ── the call ──
def save(author, mod, records):
    """Rows of several tables in one save. New ones are written as "new:key" and may be referred to by that key or their name."""
    from studio_author import SIDE
    project, doc = author._writable(mod)
    sheet, wanted = Sheet(author, project, doc), {}
    if not isinstance(records, dict) or not records:
        raise AgentError('set 应为 {表: {编号或 new:代号: {字段: 值}}}。')
    for table, rows in records.items():
        table = author._story_table(table, 'create_events、add_lines、edit_line、set_options、update_event')
        if table == 'StoryOutlineCfg':
            raise AgentError('剧情大纲请用 save_outline 修改。')
        if isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows):  # a list of rows, each with its number or a name
            rows = {str(r.get('id') or f'new:{r.get("name") or n}'): {k: v for k, v in r.items() if k != 'id'} for n, r in enumerate(rows, 1)}
        if not isinstance(rows, dict):
            raise AgentError(f'{table} 应为 {{编号或 new:代号: {{字段: 值}}}}。')
        for key, row in rows.items():
            if not isinstance(row, dict) or not row:
                raise AgentError(f'{table} 的 {key} 应为 {{字段: 值}}，至少写一个字段。')
        wanted.setdefault(table, {}).update(_all(sheet, table, rows))
    for key, row in list(wanted.get('ToggleCfg', {}).items()):  # the game keeps no name for a switch: it lies beside the table
        words = {k: row[k] for k in ('name', 'note') if k in row}
        if words:
            wanted.setdefault('SwitchNoteCfg', {})[key], wanted['ToggleCfg'][key] = words, {k: v for k, v in row.items() if k not in words}
        if not wanted['ToggleCfg'][key] and not str(key).startswith('new:'):
            del wanted['ToggleCfg'][key]
    wanted = {t: rows for t, rows in wanted.items() if rows}
    keys = _keys(sheet, wanted)
    sheet.new = {(t, str(i)) for (t, _), i in keys.items() if str(i) not in sheet.rows(t)}
    sheet.fresh = {(t, keys[t, k]): row for t, rows in wanted.items() for k, row in rows.items() if (t, str(keys[t, k])) in sheet.new}
    names, tables, asked, fields, moves = author.names(sheet.pid, doc, sheet.new), {}, {}, {}, {}
    sheet.heirs = {keys['ActionCfg', k]: sheet.numbers.get(str(r['next']), r['next']) for k, r in wanted.get('ActionCfg', {}).items() if r.get('next')}
    for table in sorted(wanted, key=lambda t: t in LINKED):  # what is sold or made comes before the goods and the crafts
        out, base, schema = {}, {}, sheet.schema(table)
        titles = {s.get('label'): f for f, s in schema.items() if s.get('label')}
        sample = next((r for r in sheet.store.catalog_rows(table).values() if isinstance(r, dict)), {}) if table not in SIDE else {}
        for key, given in wanted[table].items():
            ident, old = keys[table, key], sheet.rows(table).get(str(keys[table, key]))
            given = {f if f in schema or f in sample else titles.get(f, f): v for f, v in given.items() if f != 'id'}
            if table == 'IntentCfg' and 'round' in given and not given.get('targetRound'):  # until a date, or for so many rounds; the game looks at the date first
                dated = isinstance(given['round'], str) and not is_number(given['round']) and not CHANGE.fullmatch(given['round'])
                given = {**given, 'targetRound': given['round'], 'round': 0} if dated else {**given, 'targetRound': 0} if num((old or {}).get('targetRound')) and given['round'] else given
            extra = {f: given.pop(f) for f in ONLY_HERE.get(table, ()) if f in given and f not in schema}
            wrong = [f for f in given if f not in schema and f not in sample] if schema or table in SIDE else []
            if wrong:
                raise AgentError(f'{table} 没有字段 {SEVERAL(wrong)}。' + near(wrong[0], schema, 3, .3) + '全部字段：' + SEVERAL(f'{f} {s["label"]}' if s.get('label') not in (None, '', f) else f for f, s in schema.items()) + '。' + (f'此表建议用 {BETTER[table]}。' if table in BETTER else ''))
            if extra.get('after') not in (None, '', 0):
                if old:
                    raise AgentError(f'after 只用于新建的段落。段落 {ident} 已存在，要移动时请新建一段并删除原来的一段。')
                asked[ident] = extra['after'] if is_number(extra['after']) else sheet.seek(['EndingPartCfg'], extra['after'], 'after')
            given = {f: sheet.value(table, f, v, schema.get(f) or {}, (old or {}).get(f), sample.get(f)) for f, v in given.items()}
            for f, v in given.items():
                if sheet.kind(table, f):
                    author._checked(sheet.kind(table, f), v, names, f'{sheet.titled(table)}“{given.get("name") or key}”的“{(schema.get(f) or {}).get("label") or f}”')
            row = {**({} if old else _start(sheet, table, given)), **clone(old or {}), **given, 'id': ident}
            if (table, ident) in sheet.fresh:
                sheet.fresh[table, ident] = row
            _complete(sheet, table, ident, row, given, old is None)
            if table == 'NewsCfg' and old and num(row.get('round')) != ident // 100:  # another round: it is found by its number
                if str(ident) in sheet.store.catalog_rows(table):
                    raise AgentError(f'新闻 {ident} 是原版内容，不能换到其他回合。请以 new:代号 新建一条。')
                moves[table] = {**moves.get(table, {}), ident: _number(sheet, table, key, row, {*sheet.numbers.values(), *moves.get(table, {}).values()})}
            out[str(ident)], fields[table, ident] = row, set(given)
            if old:  # what the window saves in the meantime is joined with this, not overwritten
                base[str(ident)] = clone(old)
        tables[table] = {'set': out, 'remove': [], 'base': base}
        for ident, old in base.items():  # a number that was made up, or the name of something else: only the name by itself is changed on purpose
            was, now = ((sheet.called(table, int(ident), r) if table == 'InteractCfg' else sheet.label(table, r)) for r in (old, out[ident]))
            if was and len(fields[table, int(ident)]) > 3 and now != was and not {was[n:n + 2] for n in range(max(1, len(was) - 1))} & {now[n:n + 2] for n in range(max(1, len(now) - 1))}:
                raise AgentError(f'{sheet.titled(table)} {ident} 是{"" if sheet.own(table, ident) else "原版的"}“{was}”，这次提交的是另一项“{now}”的整套内容，没有保存，原来的内容不变。新建时键写 new:代号；确实要把“{was}”改成“{now}”时，先只改名称，再改其余字段。', code='exists')
    notes = sheet.notes
    for ident, job in tables.get('JobCfg', {}).get('set', {}).items():  # the stories of a job belong to it: the page of the editor sees to it as well
        for part in {int(r[1]) for r in job.get('result') or [] if isinstance(r, list) and len(r) > 1 and num(r[1])}:
            row = tables.get('EndingPartCfg', {}).get('set', {}).get(str(part))
            if row is not None and num(row.get('step')) in (0, 1) and not num(row.get('job')):
                row.update(job=int(ident), step=1, type=0)
    if 'IntentCfg' in tables:
        goals = {int(k): r for k, r in tables['IntentCfg']['set'].items()}
        notes += _goals(sheet, goals, {i: f for (t, i), f in fields.items() if t == 'IntentCfg'})
        tables['IntentCfg'] = {'set': {str(i): r for i, r in goals.items()}, 'remove': [], 'base': {str(i): clone(sheet.rows('IntentCfg')[str(i)]) for i in goals if str(i) in sheet.rows('IntentCfg')}}
    if 'NewsCfg' in moves:
        moves['NewsCfg'] = {**_closed(sheet, 'NewsCfg', moves['NewsCfg']), **moves['NewsCfg']}
    alone = {num(r[1]) for j in {**sheet.rows('JobCfg'), **tables.get('JobCfg', {}).get('set', {})}.values() for r in j.get('result') or [] if isinstance(r, list) and len(r) > 1} | {num(r.get('jump')) for r in {**sheet.rows('EndingDatingCfg'), **tables.get('EndingDatingCfg', {}).get('set', {})}.values()} if asked else set()
    for ident in [i for i in asked if i in alone]:  # each result of a job, each person of the blind dates opens a story of its own
        del asked[ident]
        notes.append(f'“{sheet.label("EndingPartCfg", tables["EndingPartCfg"]["set"][str(ident)]) or ident}”由职业或相亲结果直接播放，已作为单独的故事，没有接在其他段落之后。')
    if asked:
        moves['EndingPartCfg'] = _parts(sheet, tables, {i: int(a) for i, a in asked.items()}, fields)
        behind = len([i for i in moves['EndingPartCfg'] if i not in asked])
        notes.append(f'后面的 {behind} 段顺延，引用它们的选项、职业与条件已一起修改。' if behind else '已接在所写段落之后。')
    if any(moves.values()):
        _moved(sheet, tables, moves)
    before = {t: dict(sheet.rows(t)) for t in tables}
    _once(sheet, tables, moves)
    result = author._save_tables(sheet.pid, tables, {'ids': sheet.numbers} if sheet.numbers else {})
    return _answer(sheet, tables, before, fields, moves, notes, result)


def _once(sheet, tables, moves):
    """The same call sent twice, because its answer was lost or a script ran again, must not leave everything in the mod twice."""
    bare, twice, new = lambda row: {f: v for f, v in row.items() if f != 'id' and v not in (None, '', 0, [], False)}, [], 0
    words = lambda row: next((str(row[f]) for f in ('desc', 'content', 'text') if len(str(row.get(f) or '')) > 11), None)  # what somebody has written is written once, whatever else stands beside it
    for table, part in tables.items():
        first = {str(b): str(a) for a, b in (moves.get(table) or {}).items()}  # the number it was given at first
        for ident, row in part['set'].items():
            if (table, first.get(str(ident), str(ident))) in sheet.new and (name := sheet.label(table, row)):
                new += 1
                twice += [f'“{name}”（{table} {k}）' for k, r in sheet.rows(table).items() if sheet.own(table, k) and isinstance(r, dict) and (bare(r) == bare(row) or words(row) and words(row) == words(r) and name == sheet.label(table, r) != words(row))][:1]
    if twice:
        raise AgentError(f'{SEVERAL(twice)}已在模组中，内容相同，没有重复新建，本次提交的内容均未写入。' + ('提交其余内容时去掉这几项。' if len(twice) < new else '') + '修改已有的记录时以编号代替“new:代号”。', code='exists')


def _all(sheet, table, rows):
    """"*" stands for every record of the mod in this table, `where` picks some of them."""
    if '*' not in rows:
        return rows
    row = dict(rows['*'])
    where, mine, schema = row.pop('where', None) or {}, {k: r for k, r in sheet.rows(table).items() if sheet.own(table, k)}, sheet.schema(table)
    if not isinstance(where, dict) or not row:
        raise AgentError('"*" 应为 {"where": {字段: 值或数组}, 要改的字段: 值}。')
    wrong = [f for f in where if f not in schema]
    if wrong:
        raise AgentError(f'where 中没有字段 {SEVERAL(wrong)}。' + near(wrong[0], schema, 3, .3))
    want = {f: [sheet.single(table, f, x, schema[f], f'where 的 {f}', str(schema[f].get('type') or '')) for x in listed(v)] for f, v in where.items()}
    apart = {k if is_number(k) else next((i for i, r in mine.items() if bare(sheet.called(table, i, r)) == bare(k)), k) for k in rows if k != '*'}
    hit = {k: dict(row) for k, r in mine.items() if k not in apart and all(any(x in listed(r.get(f)) for x in v) for f, v in want.items())}
    if not hit:
        raise AgentError(f'{table} 中没有符合 where 的本模组记录。')
    return {**hit, **{k: v for k, v in rows.items() if k != '*'}}


def _answer(sheet, tables, before, fields, moves, notes, result):
    """What is in place now, read back from the files."""
    after, name = Sheet(sheet.a, {'id': sheet.pid}, sheet.doc), sheet.a.names(sheet.pid, sheet.doc)[0]
    mapping = {t: {str(a): b for a, b in found.items()} for t, found in moves.items() if found}
    new, changed, lost, back = [], [], [], {t: {b: a for a, b in found.items()} for t, found in moves.items()}
    for table, part in tables.items():
        for key in part['set']:
            ident, row = int(key), after.rows(table).get(key)
            first = back.get(table, {}).get(ident, ident)  # the number it had before this call
            made, was = (table, str(first)) in sheet.new, before.get(table, {}).get(str(first)) or {}
            was = sheet.store.record_ids.rewrite(table, {'0': was}, mapping)['0'] if mapping and was else was  # the same part under its new number is no change
            if row is None:
                continue
            entry = {'table': table, 'id': ident, 'name': after.called(table, ident, row)}
            told = after.tell(table, row, None if made else was, name, fields.get((table, first), ()))
            if made:
                new.append({**entry, **told})
            elif told or first != ident:
                changed.append({**entry, **({'was': first} if first != ident else {}), **told})
                title, now = (after.called(table, ident, r) if table == 'InteractCfg' else after.label(table, r) for r in (was, row))
                for f in fields.get((table, first), ()):
                    old, text = was.get(f), row.get(f)
                    if shortened(old, text):  # written back from what a search had shown of it
                        lost.append(f'{sheet.titled(table)} {ident} 的“{(sheet.schema(table).get(f) or {}).get("label") or f}”由 {len(old)} 字变为 {len(text)} 字，原文有一部分没有保留。若是照着查找结果中的节选改写的，请补全后再写一次。原文：{old}')
                if title and now != title and len(fields.get((table, first), ())) > 3:  # a whole record written over another one
                    lost.append(f'{sheet.titled(table)} {ident} 原为“{title}”，已被本次内容覆盖。若本意是新增，请按 changed 中箭头左侧的内容改回，再以 new:代号 新建。')
    room = lambda rows: rows if len(json.dumps(rows, ensure_ascii=False)) < 7000 else [{k: e[k] for k in ('table', 'id', 'name', 'was') if k in e} for e in rows[:80]] + ([{'more': f'另有 {len(rows) - 80} 条未列出，用 read_table 查看。'}] if len(rows) > 80 else [])
    out = {**result, **({'new': room(new)} if new else {}), **({'changed': room(changed)} if changed else {}), **({'notes': notes} if notes else {})}
    if lost:
        out['problems'] = [*lost, *result.get('problems', [])]
    return out if new or changed else {**out, 'note': '内容与原来相同，没有改动。'}


NOTED = {'ToggleCfg': ('SwitchNoteCfg',), 'PersonCfg': ('PersonOutfitCfg', 'PersonRomanceCfg')}  # what the editor keeps beside a record: the name of a switch, the names of somebody's clothes


def _belonging(sheet, table, ident):
    """[(table, number)] of the mod's rows that are nothing without this one: the goods of a thing, the comments of a post."""
    mine = lambda t: {k: r for k, r in sheet.store.editing_rows(sheet.store.project(sheet.pid), t).items() if isinstance(r, dict)}
    row, out = sheet.rows(table).get(ident) or {}, [(t, ident) for t in CHILDREN.get(table, ()) if ident in mine(t) and not (table == 'ItemCfg' and ident in sheet.rows('BookCfg'))]
    out += [(t, ident) for t in NOTED.get(table, ()) if ident in sheet.rows(t)]
    if table == 'JobCfg':
        out += [('JobUnlockCfg', k) for k, r in mine('JobUnlockCfg').items() if str(r.get('job')) == ident]
    if table == 'KZoneContentCfg':
        out += [('KZoneCommentCfg', k) for k in mine('KZoneCommentCfg') if k.isdigit() and int(k) // 100 == int(ident)]
    if table == 'NewsCfg':
        others = {int(c) for k, r in sheet.rows('NewsCfg').items() if k != ident for c in r.get('comments') or [] if num(c)}
        out += [('NewsCommentCfg', str(int(c))) for c in row.get('comments') or [] if num(c) and str(int(c)) in mine('NewsCommentCfg') and int(c) not in others]
    if table == 'EndingPartCfg':
        others = {int(o) for k, r in sheet.rows(table).items() if k != ident for o in r.get('options') or [] if num(o)}
        out += [('EndingOptionCfg', str(int(o))) for o in row.get('options') or [] if num(o) and str(int(o)) in mine('EndingOptionCfg') and int(o) not in others]
    if table == 'PersonCfg':
        out += [('ModFaceCfg', k) for k in mine('ModFaceCfg') if k.isdigit() and int(k) // 1000 == int(ident)]
    return out


FOLLOWING = ('NewsCfg', 'MinigameActionCfg', 'EndingPartCfg', *PER_PERSON)


def remove(author, mod, gone):
    """Records of the mod, with a word on everything that still names them, except what goes in the same step."""
    import bench_api
    from studio_author import SIDE
    project, doc = author._writable(mod)
    sheet, tables, notes = Sheet(author, project, doc), {}, []
    for table, values in {author._story_table(t, 'delete_event、delete_lines'): v for t, v in gone.items()}.items():
        local = author._side(sheet.pid, table) if table in SIDE else author.store.editing_rows(author.store.project(sheet.pid), table)
        for value in listed(values):
            ident = str(int(value)) if is_number(value) else str(sheet.seek(references.tables(LINKED.get(table)) or [table], value, sheet.titled(table)))
            if ident not in local and (kept := next((t for t in NOTED.get(table, ()) if ident in author._side(sheet.pid, t)), None)):  # the record itself is gone already
                tables.setdefault(kept, {'set': {}, 'remove': []})['remove'].append(ident)
                continue
            if ident not in local:
                raise AgentError(f'{table} 中没有本模组的记录 {value}。只能删除本模组新增或修改过的记录。')
            tables.setdefault(table, {'set': {}, 'remove': []})['remove'].append(ident)
    if not tables:
        raise AgentError('remove 应为 {表: [编号或名称]}，例如 {"ItemCfg": [1200001]}。')
    along = [part for t in list(tables) if t not in SIDE for i in tables[t]['remove'] if i not in author.store.catalog_rows(t) for part in _belonging(sheet, t, i)]
    for t, i in along:
        if i not in tables.setdefault(t, {'set': {}, 'remove': []})['remove']:
            tables[t]['remove'].append(i)
    going, said, lines = {(t, i) for t, part in tables.items() for i in part['remove']}, [], []
    moves = {t: found for t in FOLLOWING if t in tables and (found := _closed(sheet, t, tables[t]['remove']))}
    filled = {(t, str(b)) for t, found in moves.items() for b in found.values()}  # the next one takes its place, and what pointed there goes on with that
    for table, part in tables.items():
        native = {} if table in SIDE else author.store.catalog_rows(table)
        talks = [f for f, target in references.POINTS.get(table, {}).items() if target == 'TalkCfg']
        for ident in part['remove']:
            row = sheet.rows(table).get(ident) or {}
            title = sheet.called(table, ident, row)
            said.append({'table': table, 'id': int(ident), 'name': title, **({'restored': '已恢复原版'} if ident in native else {}), **({'along': '随所属内容一并删除'} if (table, ident) in along else {})})
            lines += [t for f in talks for t in author._walk(doc, _flat(row.get(f))) if not doc.get('talkOwners', {}).get(str(t))] if ident not in native else []
            used = author._call(bench_api.usages, author.store, sheet.pid, table, ident, server)['usages'] if table not in SIDE and ident not in native else []
            left = [u for u in used if (u.get('table'), str(u.get('id'))) not in going]
            if left and (table, ident) not in filled:
                place = lambda u: f'{sheet.titled(u["table"])}“{str(u.get("label") or sheet.called(u["table"], u["id"]))[:24]}”（{u["table"]} {u["id"]}）的{WORDS.get(u.get("field"), u.get("field"))}' if u.get('table') else u.get('text', '')
                notes.append(f'“{title}”仍被 {len(left)} 处引用，请逐处改掉：' + '；'.join(map(place, left[:60])) + (f'；另有 {len(left) - 60} 处' if len(left) > 60 else '') + '。')
    if moves:
        heirs = {(t, b): sheet.rows(t)[str(b)] for t, found in moves.items() if t == 'EndingPartCfg' for b in found.values() if num((sheet.rows(t).get(str(b)) or {}).get('step')) and str(b) in tables[t]['remove']}
        _moved(sheet, tables, moves)
        for (t, b), head in heirs.items():  # the first part has gone: the next one opens the story now
            row = tables[t]['set'][str(b)]
            row.update({k: clone(head.get(k)) for k in ('step', 'type', 'job')}, cond=[*(head.get('cond') or []), *[c for c in row.get('cond') or [] if c not in (head.get('cond') or [])]])
    result = author._save_tables(sheet.pid, tables, {'deleted': said}, notes)
    if notes and result.get('problems'):  # the save says the same once more in other words
        result['problems'] = [p for p in result['problems'] if not p.startswith('以下位置仍引用被删除的内容')]
    if moves:
        result['renumbered'] = {t: {str(a): b for a, b in found.items()} for t, found in moves.items()}
        result['notes'] = ['编号须连续，后面的内容已向前补位，引用一并修改。']
    if lines:
        result['notes'] = [*result.get('notes', []), f'以下对话随之不再播放，确定不要时用 delete_lines 删除：{json.dumps(sorted(set(lines))[:200])}' + (f'，另有 {len(set(lines)) - 200} 句' if len(set(lines)) > 200 else '') + '。']
    return result


def _flat(value):
    return [x for v in value for x in _flat(v)] if isinstance(value, list) else [int(value)] if num(value) else []


# ── reading ──
# What a field takes besides the number the game keeps. Said in its description: nobody tries words where a number is asked for.
IN_WORDS = {('IntentCfg', 'round'): '须在某个日期前完成时直接写日期，如“高二结束”“2012年夏”，会记到截止回合。', ('IntentCfg', 'targetRound'): '可写日期，如“高二结束”“2012年夏”。',
            ('EndingPartCfg', 'cond'): '选择后按条件分成两段时，条件写在选项（EndingOptionCfg）的 cond 上，part 与 part2 各写一段，两段自身不写条件。',
            ('ActionCfg', 'beginTime'): '可写日期，如“2010年秋”。', ('ActionCfg', 'endTime'): '可写日期，如“2010年秋”。',
            # With the names of tables, fields and tools: the author reads the description without them.
            ('ActionCfg', 'evtId'): 'ActionEvtCfg 中 evts 为事件，rate 为概率。', ('IntentCfg', 'before'): '“后续目标”为 next。', ('IntentCfg', 'condition'): '“添加目标”写 [70, 1, 目标编号]，“后续目标”为 next。',
            ('IntentCfg', 'finishTalk'): '新写对话用 create_external_dialogue，kind 为 goal-finish。', ('IntentCfg', 'next'): '可写目标的编号、名称或 new:代号，目标组自动设置。', ('EndingOptionCfg', 'effect'): '打开相亲名单写 [[101, 101]]，跳转段落的“效果”为 EndingPartCfg 的 effect。',
            ('KZoneMessageBoardCfg', 'cond'): '“显示回合”为 round，“始终满足”写 [[999, 1000]]，某事件已发生写 [[3, 1, 事件]]。'}


def describe(author, mod, table):
    """What every field means, which numbers a new record gets, and one record in words."""
    project, doc = author._load(mod)
    table = author._known_table(table)
    sheet = Sheet(author, project, doc)
    schema, rows, fields = sheet.schema(table), sheet.rows(table), []
    for name, f in schema.items():
        if name == 'id':
            continue
        order, target = sheet.kind(table, name), sheet.target(table, name)
        text = str(f.get('description') or '').strip() + IN_WORDS.get((table, name), '')
        entry = {'name': name, 'label': f.get('label') if f.get('label') != name else None, 'type': {'condition': '条件', 'effect': '效果'}.get(order) or f.get('type'), 'description': text or None,
                 'refers': ' / '.join(target) or None, 'items': [p.get('label') or ' / '.join(t) for _, t, p in sheet.places(table, name)] or None, 'default': f.get('default') if f.get('default') not in (None, '', [], 0) else None, 'required': f.get('required') or None, 'choices': f.get('choices') or None}
        fields.append({k: v for k, v in entry.items() if v is not None})
    own = [k for k in rows if sheet.own(table, k)]
    full = lambda r: sum(v not in (None, '', [], 0) for v in r.values())
    example = max((r for k, r in list(rows.items())[:600] if k not in own), key=full, default=None) or (rows.get(own[-1]) if own else None)
    title = lambda: sheet.titled(table)
    return {'table': table, 'label': title(), 'fields': fields, 'numbering': NUMBERS.get(table, '新建时键写 new:代号，编号自动分配。'), **({'better': f'此表建议用 {BETTER[table]}。'} if table in BETTER else {}),
            'ownRows': len(own), 'totalRows': len(rows), **({'example': example, 'exampleSays': sheet.tell(table, example, None, author.names(sheet.pid, doc)[0])} if example else {}),
            'note': 'type 为 条件、效果 的字段写法见 list_commands。refers 指向另一张表，可写编号或名称。没有写到的字段按 default 或常用值填写。'}


def read(author, mod, table, wanted=None, query=None, own_only=True, limit=50):
    """The rows of a table; a word is looked for in the names of what they point at as well."""
    from studio_author import SIDE
    project, doc = author._load(mod)
    table = author._known_table(table)
    if table in SIDE or table == 'ToggleCfg':
        import bench_api
        rows = author._side(project['id'], table) if table in SIDE else {k: {'id': int(k), 'name': r.get('name')} for k, r in bench_api._switch_rows(author.store, author.store.project(project['id']), {}, server).items()}
        local, fields = set(rows) if table in SIDE else {*author._side(project['id'], 'SwitchNoteCfg'), *author.store.editing_rows(author.store.project(project['id']), table)}, SIDE_FIELDS.get(table) or ('id', 'name')
    else:
        data = author._call(author.store.table, project['id'], table)
        rows, local, fields = data.get('rows', {}), {str(v) for v in data.get('localIds', [])}, [f.get('name') for f in data.get('schema', {}).get('fields', []) if isinstance(f, dict)]
    keys = [str(i) for i in wanted] if wanted else [k for k in rows if not own_only or k in local]
    sheet, word = Sheet(author, project, doc), str(query or '').casefold()
    found = [rows[k] for k in keys if k in rows and (not word or word in str(rows[k]).casefold() or table in LINKED and word in sheet.called(table, k, rows[k]).casefold())]
    by = ''
    if word and not found and table not in SIDE and table != 'ToggleCfg':  # the word may be the name of what they show or belong to: a background, a place, a person
        found, by = _naming(sheet, table, {k: rows[k] for k in keys if k in rows}, word)
    lost = [k for k in keys if k not in rows] if wanted else []
    named = {str(r.get('id')): sheet.called(table, r.get('id'), r) for r in found[:limit]} if table in LINKED or table in ('GiftEvtCfg', 'MinigameActionCfg', 'JobUnlockCfg') else {}
    if table == 'MinigameCfg':
        import studio_lines
        use = {str(r['id']): text for r in found[:limit] for text in [studio_lines.playable(int(r['id']))] if text}
        by = ' '.join(use.values()) if len(use) == 1 else by or (studio_lines.playable(int(next(iter(use)))) if use else '')
    says = {str(r.get('id')): text for r in found[:min(limit, 40)] for text in [_worded(sheet, table, r, author.names(project['id'], doc)[0])] if text} if table not in SIDE and table not in ('TalkCfg', 'OptionCfg', 'EvtCfg', 'ToggleCfg') else {}
    return {'table': table, 'total': len(found), 'rows': found[:limit], **({'names': named} if named else {}), **({'says': says} if says else {}), 'fields': list(fields), **({'note': f'共 {len(found)} 条，只列出前 {limit} 条。用 query 或 ids 缩小范围。'} if len(found) > limit else {'note': by} if by else {}),
            **({'missing': lost if len(lost) < 12 else f'{lost[0]} 等 {len(lost)} 个编号不存在', **({'missingNote': '编号不必逐个试：get_event 列出一个事件的全部对话与编号，usages 查某个背景、人物、物品在哪些对话中使用，batch_edit 的 swap 可一次换掉。'} if len(lost) > 11 else {})} if lost else {}), **({'note': '本模组没有这张表的内容。查看原版写 include_original=true。'} if not found and own_only and not wanted and not query and len(rows) > len(local) else {})}


def _naming(sheet, table, rows, word):
    """([rows that name something called so], what it is) by the plain fields that point at another table."""
    import asset_labels
    marks, fields = {}, {}
    for field in {**{f: 0 for f in references.POINTS.get(table, {})}, **sheet.schema(table)}:
        for target in sheet.target(table, field):
            if target not in marks:
                title = (lambda r: asset_labels.asset_name(r, 'background')) if target == 'BgCfg' else (lambda r, t=target: sheet.label(t, r))
                marks[target] = {} if target in ('TalkCfg', 'OptionCfg', 'EvtCfg') else {int(k): title(r) for k, r in sheet.rows(target).items() if k.isdigit() and word in str(title(r) or '').casefold()}
            if marks[target]:
                fields.setdefault(field, []).append(marks[target])
    hits, called = [], []
    for row in rows.values() if fields else ():
        at = [names[v] for f, them in fields.items() if row.get(f) for v in listed(row[f]) if isinstance(v, int) for names in them if v in names]
        if at:
            hits.append(row)
            called += at
    return hits, f'按名称“{SEVERAL(list(dict.fromkeys(called))[:6])}”找到。' if hits else ''


USUAL = {('IntentCfg', 'group'), ('EndingPartCfg', 'type'), ('EndingPartCfg', 'texture'), ('GiftEvtCfg', 'type'), ('GiftEvtCfg', 'redpoint'), ('ActionCfg', 'attrs')}  # nearly always the same, or said by another field


def _worded(sheet, table, row, name):
    """What the numbers of a record stand for, in one sentence: who, where, under which condition. Texts speak for themselves."""
    out, schema = [], sheet.schema(table)
    for field, value in row.items():
        if field == 'id' or str(field).startswith('studio') or value in (None, '', []) or isinstance(value, str) or (table, field) in USUAL:
            continue
        spec, points = schema.get(field) or {}, sheet.target(table, field)
        if isinstance(value, list) and not (points or sheet.kind(table, field) or sheet.places(table, field) or field in ('beginTime', 'endTime', 'date')):
            continue  # texts, a birthday, a table of growth: nothing in it stands for something else
        if points == ['TalkCfg'] and (first := next(iter(_flat(value)), 0)):  # who is heard there, and with what
            line = sheet.doc['talks'].get(str(first)) or {}
            who = line.get('roleName') or SEVERAL(name('PersonCfg', w) if w > 0 else '主角' if w == 0 else '旁白' for w in listed(line.get('roleIds')) if isinstance(w, int))
            text = f'{who}“{str(line.get("content") or "")[:24]}”' if line else str(first)
        else:
            if value == 0 and (table, field, 0) not in MEANS and (table, field) != ('PhoneMsgCfg', 'role'):
                continue
            text = '主角' if (table, field, value) == ('PhoneMsgCfg', 'role', 0) else str(sheet.said(table, field, value, name))
            if text in (_short(value), str(value), '无'):
                continue
        out.append(f'{spec.get("label") or WORDS.get(field) or field}：{text}')
    return '；'.join(out)[:600]


KINDS = (('PersonAttrCfg', '属性'), ('PersonCfg', '人物'), ('ItemCfg', '物品'), ('BookCfg', '书籍'), ('PersonStateCfg', '状态'), ('MapCfg', '地点'), ('ActionCfg', '行动'), ('IntentCfg', '目标'), ('TraitsCfg', '特质'))


def commands(author, mod, kind, query, limit=8):
    """Conditions or effects with the number of what was named already in them: “阅历” asks for [1, 1, 10, …]."""
    words, project = [re.sub(r'[+\-＋－]?\d+$', '', w) for w in re.split(r'[\s、，,“”「」]+', str(query or ''))], author._project(mod)
    words, out = [w for w in words if len(w) > 1], []
    if not words:
        return out
    name = author.names(project['id'])[0]
    import bench_api
    for table, label in KINDS:
        rows = author._rows(project['id'], table)
        for word in words:
            hit = next((k for k, r in rows.items() if bare(bench_api.label(r)) == bare(word)), None)
            if hit is None:
                continue
            rest = [{'每次社交': '社交时'}.get(w, w) for w in words if w != word]
            for t in logic().search(kind, ' '.join([*rest, label]), 60):
                place = next((p['index'] for p in t['params'] if table in references.tables(p.get('table'))), None)
                if place is None or rest and not any(w in t['say'] or w in t.get('caution', '') for w in rest):
                    continue
                row = [*t['template']]
                row[place] = int(hit)
                if not any(o['template'] == row for o in out):
                    out.append({**t, 'template': row, 'say': logic().say(kind, row, name), 'params': [p for p in t['params'] if p['index'] != place]})
    return sorted(out, key=lambda t: (-sum(w in t['say'] for w in words), len(t['say'])))[:limit]
