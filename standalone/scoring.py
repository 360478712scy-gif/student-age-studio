"""按原版的配乐规律给一个事件配乐：要不要配、从哪一句起、用哪一首。

规律来自 music-patterns.json（原版全部事件的统计），说明见专题“配乐规律”。
调用者先把剧情按气氛分段，每段写明从哪一句起、情绪、场面与强度；这里只做判断，不改动剧情。
选曲的权重（cues）由 tools/build_music.py 依 tools/music-cases.json 算出，改动线索后需重新运行。"""
from __future__ import annotations

import json
import math
import re
from collections import deque
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

HEAVY = {'告别分离', '死亡病痛'}
LIGHT = {'轻松日常', '搞笑', '平淡'}
TENDER = {'暧昧心动', '温柔深情'}
DARK = {'低落难过', '沉重哀痛', '不安担忧', '紧张对抗'}
MAIN, SIDE, LOVE, CONFESS, SCHOOL, FEAST = '人物主线', '人物支线', '恋爱剧情', '表白', '学校与家庭大事', '节日'
SILENT = {60: '弹窗式事件'}
FEASTS = {'除夕', '圣诞节'}
RESTORE = '恢复平时音乐'                               # 写在对话的音乐一栏（游戏中为 -1）：当前曲目放到剧情结束，随即换回平时音乐
# 其他种类里，原版仍会配乐的场合
OCCASIONS = ('开学', '入学', '报到', '校庆', '誓师', '高考', '除夕', '圣诞', '毕业')


@lru_cache(1)
def data():
    return json.loads(Path(__file__).with_name('music-patterns.json').read_text('utf-8'))


@lru_cache(1)
def tracks():
    return {t['id']: t for t in data()['tracks']}


@lru_cache(1)
def _weights():
    """{首|中: {线索: {曲目: 权重}}}"""
    return {at: {cue: {int(t): w for t, w in row.items()} for cue, row in part.items()} for at, part in data()['cues'].items()}


@lru_cache(1)
def _people():
    return {w for t in data()['tracks'] for w in t['with']} - {'朋友', '同学', '家人', '恋人', '尚未表白'}


# ── 选曲看哪些线索 ──
def about(row, *, lover=False):
    """从触发条件读出不必判断的线索：{lover 是否恋人, near 要求的亲密度, stage 学段, season 季节}。"""
    from studio_logic import grade_of, season_of, when
    rows = [[int(v) if isinstance(v, float) and v.is_integer() else v for v in r] for r in row.get('condition') or [] if isinstance(r, list)]
    most = lambda *head: max([r[3] for r in rows if tuple(r[:len(head)]) == head and len(r) > 3 and isinstance(r[3], (int, float))] or [0])
    near, liking, (rounds, timed) = most(4, 1, 520), most(7, 1), when(rows)
    lover, low = lover or near > 0 or any(r[:3] == [52, 2, 1] for r in rows), grade_of(rounds[0]) if rounds else 0
    if timed and low:
        stage = '小学' if low <= 6 else '初中' if low <= 9 else '高中'
    elif liking:                                       # 只写了好感时按原版的好感线推算
        stage = '小学' if liking < 100 else '初中' if liking < 180 else '高中'
    else:
        stage = '初中' if lover or int(row.get('type') or 0) == 520 else ''
    seasons = {season_of(r)[1] for r in rounds}
    return {'lover': lover, 'near': near, 'stage': stage, 'season': next(iter(seasons)) if len(seasons) == 1 else ''}


def light(row):
    """一张背景的时段：夜、傍晚，或空（白天、室内与未写明的）。"""
    text = f"{(row or {}).get('name') or ''} {(row or {}).get('url') or ''}"
    return '夜' if re.search(r'夜|除夕|_ye\d*(\s|$|_)|night', text) else '傍晚' if re.search(r'夕|傍晚|黄昏|_xi(\s|$)|noon', text) else ''


def signs(moods, scenes, *, opening, name='', who='', lover=False, near=0, stage='', season='', light='', span=None):
    """{线索: 分量}，名称与 music-patterns.json 的 cues 一致。首句的曲目看它伴随的整段气氛，场中的还看转折那一刻。"""
    sort = CONFESS if name == CONFESS else '恋爱' if lover or name == LOVE else '人物' if who and name in (MAIN, SIDE, '关系任务', '电话', '其他') else '大事'
    out = {'常用': 1, '种类·' + sort: 1}
    if lover:
        out['亲密·' + ('初' if near <= 45 else '中' if near <= 75 else '后' if near < 100 else '末')] = 1
    if who:
        out['人物·' + who] = 1
    if stage:
        out['学段·' + stage] = .8
    if light:
        out['时段·' + light] = 1
    if opening and season:
        out['季节·' + {'暑假': '夏', '寒假': '冬'}.get(season, season)] = 1
    for k, v in (span or {}).items():
        out['整段·' + k] = 1.4 * v
    if not opening:
        for part in (moods, scenes):
            for n, k in enumerate(part[:2]):
                out['当时·' + k] = .5 if n else 1
    return out


def ties(t, moods, scenes, *, opening, who='', times=(), span=None, beside=None):
    """一首曲目与这个起点的直接关联：曲目的标签、人物主题曲、时令、同一剧情线相邻事件用过。"""
    part, held = lambda n: .5 if n else 1, data()['ties']
    fit = sum(part(n) * (2.2 - .35 * t['moods'].index(m)) for n, m in enumerate(moods[:2]) if m in t['moods']) / 2
    fit += sum(part(n) * (1.8 - .3 * t['scenes'].index(s)) for n, s in enumerate(scenes[:2]) if s in t['scenes']) / 2
    fit += sum(v for k, v in (span or {}).items() if k in t['moods'] or k in t['scenes'])
    near, now = {at: set((beside or {}).get(at) or ()) for at in '首中'}, set(t['times']) & set(times)
    return held['标签'] * fit + held['主题'] * (bool(who) and who in t['with']) + held['时令'] * bool(now) + held['节日'] * bool(now & FEASTS) \
        + held['相邻首句' if opening else '相邻场中'] * (t['id'] in near['首' if opening else '中']) + held['相邻'] * (t['id'] in near['首'] | near['中'])


def tone(beats):
    """一段里各种情绪与场面所占的比例，按句数与强度加权；主要的一项占七成。"""
    mood, scene = {}, {}
    for b in beats:
        for out, names in ((mood, b['mood'][:2]), (scene, b['scene'][:2])):
            for n, k in enumerate(names):
                out[k] = out.get(k, 0) + b['lines'] * b['strength'] ** 1.5 * (.3 if n else .7 if len(names) > 1 else 1)
    return {k: v / sum(part.values()) for part in (mood, scene) for k, v in part.items()}


def choose(moods, scenes, *, opening, name='', who='', lover=False, times=(), used=(), available=None, top=3, span=None, beside=None, **known):
    """[(曲目, 把握), …]，最合适的在前，把握合计为 1。

    moods、scenes 的第一项为主，其余为次；opening 指从首句放起；name 是事件种类，who 是主要人物；known 是 near、stage、season、light，见 signs；
    times 是季节、时段或节日；span 是曲目伴随的整段气氛，见 tone；beside 是相邻事件的曲目 {'首': […], '中': […]}；
    used 是前面已经放过的曲目；available 是这份游戏里有的曲目。"""
    span, couple = span or tone([{'mood': moods, 'scene': scenes, 'lines': 1, 'strength': 1}]), lover or name in (LOVE, CONFESS)
    weights, times = _weights()['首' if opening else '中'], {*times, known.get('season'), known.get('light')}
    given = [(v, weights[cue]) for cue, v in signs(moods, scenes, opening=opening, name=name, who=who, lover=lover, span=span, **known).items() if cue in weights]
    out = []
    for t in data()['tracks']:
        ident = t['id']
        if ident in used or available is not None and ident not in available:
            continue
        if who not in t['with'] and _people() & set(t['with']) or set(t['with']) == {'恋人'} and not couple or '除夕' in t['times'] and '除夕' not in times:
            continue                                   # 别人的主题曲、恋人的曲目、只在除夕用的曲目
        out.append((t, sum(v * row.get(ident, 0) for v, row in given) + ties(t, moods, scenes, opening=opening, who=who, times=times, span=span, beside=beside)))
    if not out:
        return []
    most = max(v for _, v in out)
    whole = sum(math.exp(v - most) for _, v in out)
    return sorted(((t, round(math.exp(v - most) / whole, 3)) for t, v in out), key=lambda x: -x[1])[:top]


# ── 事件 ──
def family(mood):
    return '轻' if mood in LIGHT else '情' if mood in TENDER else '暗' if mood in DARK else mood


def kind(row, *, lover=False, linked=False):
    """事件属于哪一种。linked 指与同一人物的其他事件前后相接，或收在某条剧情线里。"""
    code, title = int(row.get('type') or 0), str(row.get('title') or '')
    if code == 520:
        return CONFESS
    if code in (2, 522):
        return LOVE if lover or '恋爱' in title else MAIN if linked or '主线' in title else SIDE
    for name, about in data()['kinds'].items():
        if code in about['types'] and name in (SCHOOL, FEAST, '关系任务', '新闻', '路人', '电话', '运动主线', '行动小事件', '场景物品', '恋人短剧', '送礼反应', '活动'):
            return name
    return '其他'


def decide(name, beats, *, code=0, who=None, cg=False, title='', lover=False, twin=False):
    """(要不要配, 理由)。beats 的每项有 lines（句数）、mood、scene、strength；twin 指另一位主角的同名事件已有配乐。"""
    if code in SILENT:
        return False, f'{SILENT[code]}在游戏中不播放剧情音乐'
    if twin:
        return True, '另一位主角的同名事件已有配乐，两份使用同一套曲目'
    if name in (LOVE, CONFESS):
        return True, f'{name}在原版中八成设有背景音乐'
    if lover and code in (70, 71, 101):
        return True, '恋人之间的必经大事与通话，原版多数设有背景音乐'
    whole = sum(b['lines'] for b in beats) or 1
    strong = sum(b['lines'] for b in beats if b['strength'] >= 4) / whole
    if name == MAIN or name == SCHOOL and code == 101 and who:
        if cg:
            return True, '有整屏插画'
        if any(s in HEAVY for b in beats for s in b['scene']):
            return True, '写到告别、死亡或病痛'
        if strong >= .4:
            return True, '情绪强烈的场面占四成以上'
        return False, '没有整屏插画，也没有告别、病痛或长段的强烈场面，原版此类事件留给随机曲目'
    if cg:
        return True, '有整屏插画'
    if name in (SCHOOL, FEAST) and any(w in title for w in OCCASIONS):
        return True, '重要的典礼或节日'
    return False, f'{name}在原版中很少指定音乐，留给随机曲目'


def graph(talks, options, chain):
    """事件里每句之后可能到哪几句。只看这个事件的句子。"""
    inside, out = {int(t) for t in chain}, {}
    for t in chain:
        row, after = talks.get(str(t)) or {}, []
        after += [*(row.get('nextTalk') or []), *(row.get('nextTalk2') or [])]
        for o in row.get('option') or []:
            choice = options.get(str(o)) or {}
            after += [*(choice.get('talkId') or []), *(choice.get('talkId2') or [])]
        out[int(t)] = list(dict.fromkeys(int(x) for x in after if str(x).lstrip('-').isdigit() and int(x) in inside))
    return out


def shown(chain, follows, talks):
    """{句: 播放到这句时的背景编号}，沿最先走到的那条路。"""
    chain, out = [int(t) for t in chain], {}
    own = lambda t, before: b if (b := int((talks.get(str(t)) or {}).get('bg') or 0)) > 0 else before
    for root in chain:
        if root not in out:
            out[root], queue = own(root, 0), deque([root])
            while queue:
                t = queue.popleft()
                for x in follows.get(t, ()):
                    if x not in out:
                        out[x] = own(x, out[t])
                        queue.append(x)
    return out


def spread(chain, follows, starts):
    """每一句播放时响着哪一首：{句: 曲目}。各条走法带来的曲目不同的句子不写，游戏里接着放走来时的那一首。"""
    before = {int(t): [] for t in chain}
    for t, after in follows.items():
        for x in after:
            before[x].append(t)
    playing = {int(t): None for t in chain}            # None 尚未得知，0 没有指定
    playing.update({int(t): v for t, v in starts.items()})
    roots = {int(t) for t in chain if not before[int(t)]} | {int(chain[0])} if chain else set()
    queue = deque(sorted(set(playing) - set(starts), key=lambda t: chain.index(t)))
    for t in roots - set(starts):
        playing[t] = 0
    for _ in range(3 * len(playing) + 3):              # 有回头的走向时也会停下
        moved = False
        for t in list(queue):
            if t in roots:
                continue
            came = {playing[p] for p in before[t]} - {None}
            now = None if not came else next(iter(came)) if len(came) == 1 else -1
            if now is not None and now != playing[t]:
                playing[t], moved = now, True
        if not moved:
            break
    return {t: v for t, v in playing.items() if v and v > 0}


def _tone(beats):
    """一段里占主要的情绪与场面：句数乘强度的平方。"""
    weight = {}
    for b in beats:
        key = (b['mood'][0], b['scene'][0] if b['scene'] else '')
        weight[key] = weight.get(key, 0) + b['lines'] * b['strength'] ** 2
    return max(weight, key=weight.get)


def _marks(beats, first, reach, love):
    """从哪几段起放。开头平淡而主调强烈时首句留空，到转折处才起；其余从首句放起。"""
    main, marks = family(_tone(beats)[0]), []
    for n, b in enumerate(beats):
        line, now, ahead = int(b['line']), family(b['mood'][0]), [beats[m] for m in marks if int(b['line']) in reach[int(beats[m]['line'])]]
        if 'track' in b:
            take = True
        elif line == first:
            take = love or b['strength'] >= 4 or now != '轻' or main in ('轻', '温暖感动', '怀旧伤感', '神秘诡异')
        elif not ahead:
            take = now == main and b['strength'] >= 3 or b['strength'] >= 4 or bool(set(b['scene']) & (HEAVY | {'告白'}))
        else:
            last = ahead[-1]
            turn = now != family(last['mood'][0]) and b['strength'] >= 4 or '告白' in b['scene'] and '告白' not in last['scene'] or b['strength'] >= 5 and b['mood'][0] != last['mood'][0]
            take = turn and len(ahead) < (3 if love else 2)
        if take:
            marks.append(n)
    return marks or [0]


def alike(chain, talks, other, theirs, starts):
    """另一位主角的同名事件在哪几句起曲，这里就在文字相同或相近的那几句起：{句: 曲目}。找不到相近文字的按所在位置取。"""
    said = lambda rows, t: re.sub(r'<[^>]*>|\{\d+\}|[\s，。！？…、（）“”]', '', str((rows.get(str(t)) or {}).get('content') or ''))
    mine, at, out = [(n, int(t), said(talks, t)) for n, t in enumerate(chain)], {int(t): n for n, t in enumerate(other)}, {}
    for t, track in starts.items():
        if at[t] == 0:
            out[int(chain[0])] = track
            continue
        text, share = said(theirs, t), at[t] / len(other)
        best = max(mine[1:] or mine, key=lambda x: SequenceMatcher(None, text, x[2], autojunk=False).ratio() - .4 * abs(x[0] / len(chain) - share))
        out.setdefault(best[1], track)
    return out


def plan(chain, follows, beats, *, name, who='', lover=False, times=(), available=None, lights=None, beside=None, twin=None, **known):
    """[{line, track, name, where, others}, …]。beats 按阅读顺序，每项 {line, lines, mood:[…], scene:[…], strength, track?}。
    先定从哪几句起，再给每个起点选曲：首句的曲目按它一直放到的那一段选，场中的按转折那一刻选。
    known 是 about 读出的 near、stage、season；lights 是各句的时段；beside 是相邻事件的曲目；twin 是照另一份同名事件定下的 {句: 曲目}。"""
    if not beats:
        return []
    chain = [int(t) for t in chain]
    first, reach, at = chain[0], _reach(chain, follows), {t: n for n, t in enumerate(chain)}
    holds = lambda line: max((n for n, b in enumerate(beats) if at[int(b['line'])] <= at[line]), default=0)
    if twin:
        spots = [(t, holds(t), track) for t, track in sorted(twin.items(), key=lambda x: at[x[0]])]
    else:
        spots = [(int(beats[n]['line']), n, beats[n].get('track')) for n in _marks(beats, first, reach, name in (LOVE, CONFESS) or lover)]
    starts, made = {}, []
    for k, (line, n, given) in enumerate(spots):
        b, opening, now = beats[n], line == first, spread(chain, follows, starts)
        before = {now.get(p) for p, after in follows.items() if line in after}
        current = next(iter(before)) if len(before) == 1 and not opening else None
        part = beats[n:max(n + 1, spots[k + 1][1]) if k + 1 < len(spots) else len(beats)]
        main = _tone(part)
        moods = list(dict.fromkeys([main[0], *b['mood']])) if opening else b['mood']
        scenes = list(dict.fromkeys(x for x in (main[1], *b['scene']) if x)) if opening else b['scene']
        heard = {m['track'] for m in made if line in reach[m['line']]} | {current} - {None}
        got = [t for t, _ in choose(moods, scenes, opening=opening, name=name, who=who, lover=lover, times=(*times, *b.get('times', ())), light=(lights or {}).get(line, ''),
                                    span=tone(part), beside=beside, used=heard, available=available, **known)]
        if given:
            if given == current:
                continue
            got = [tracks().get(given) or {'id': given, 'name': '', 'avoid': ''}, *[t for t in got if t['id'] != given]]
        if not got:
            continue
        starts[line] = got[0]['id']
        made.append({'line': line, 'track': got[0]['id'], 'name': got[0]['name'], 'where': '首句' if opening else '场中', 'others': [{'id': t['id'], 'name': t['name'], 'avoid': t['avoid']} for t in got[1:3]]})
    return made


def endings(chain, follows, talks, starts, playing, restore):
    """剧情结束后立即恢复平时音乐时，写在哪几句：每个结尾一句。restore(曲目) 说明这一首放完剧情后要不要立刻停。
    结尾那句换背景、起曲或没有文字时放不下，改写在它前面最近的一句；同一首曲目仍在放，效果相同。"""
    before, out = {int(t): [] for t in chain}, []
    for t, after in follows.items():
        for x in after:
            before[x].append(t)
    row = lambda t: talks.get(str(t)) or {}
    free = lambda t: int(t) not in starts and not row(t).get('bg') and ('content' not in row(t) or bool(str(row(t)['content'] or '').strip()))
    for t in map(int, chain):
        if follows.get(t) or not restore(playing.get(t)):
            continue
        track, at, seen = playing[t], t, set()
        while not free(at) and at not in starts and at not in seen and len(before[at]) == 1 and playing.get(before[at][0]) == track:
            seen.add(at)
            at = before[at][0]
        if free(at) and at not in out:
            out.append(at)
    return out


def restores(track):
    """原版以这一首收场的事件，多数在结束时立即换回平时音乐。"""
    done, whole = data()['restores'].get(str(track), (0, 1))
    return done * 2 > whole


def entries(chain, follows, group):
    """一段音乐从哪几句开始响：前面有不属于它的句子，或前面没有句子。"""
    group, before = {int(t) for t in group}, {int(t): set() for t in chain}
    for t, after in follows.items():
        for x in after:
            before[x].add(t)
    return [int(t) for t in chain if int(t) in group and (not before[int(t)] or before[int(t)] - group)]


def _reach(chain, follows):
    out = {}
    for t in chain:
        seen, queue = set(), list(follows.get(t, ()))
        while queue:
            x = queue.pop()
            if x not in seen:
                seen.add(x)
                queue += follows.get(x, ())
        out[t] = seen
    return out
