"""One wish about many events: this piece of music becomes another one wherever a storyline plays it, everything a story gives
becomes half of it, no gift of friendliness is above five.

An AI tool that reads forty events to change twenty lines overlooks some. Here the whole range is gone through in one step; what
would be changed is shown first and written when it is asked for a second time.
"""
import math
import re

from plain import clone
from studio_agent import SEVERAL, AgentError, choices, ids
from studio_logic import logic

SHOWN = 80
PIECE = ('music', '音乐', '背景音乐', 'AudioCfg')
CHANGE = re.compile(r'\s*(?:([+\-＋－−])\s*(\d+(?:\.\d+)?)\s*([%％])?|[*×xX]\s*(\d+(?:\.\d+)?))\s*')
WORDS = {'减半': .5, '一半': .5, '加倍': 2, '翻倍': 2}
LIKED = ('好感', '好感度', '亲密度')
GAINS, LOSSES, BOTH = ('加', '增加', '获得', 'gains', ''), ('减', '扣', '减少', 'losses'), ('全部', '都', 'all')


def range_(author, pid, doc, storyline, events):
    """The events a change is meant for: those that are named, else all of the mod's own. Original events that were taken in only count when they are named."""
    import mod_texts
    found, native = mod_texts._scope(author, pid, doc, storyline, events), author.store.catalog_rows('EvtCfg')
    place = {e: n for n, e in enumerate(e for f in sorted(author._side(pid, 'EventFolderCfg').values(), key=lambda f: f.get('order') or 0) for e in ids(f.get('events')))}  # as the author has put them in order
    return sorted(found or [int(e) for e in doc['_own'].get('events', ()) if e in doc['events'] and e not in native], key=lambda e: (place.get(e, len(place)), e))


def _lines(author, doc, events):
    """[(event, talks | options, number, row)] of the lines and options of these events, each once, as one reads them."""
    out, seen = [], set()
    for event in events:
        for t in author._chain(doc, event):
            for key, i in [('talks', t), *(('options', o) for o in choices(doc['talks'][str(t)]))]:
                if (key, i) not in seen and author._own(doc, key, i) and str(i) in doc[key]:
                    seen.add((key, i))
                    out.append((event, key, i, doc[key][str(i)]))
    return out


def _where(doc, event, row, key):
    words = re.sub(r'<[^>]*>|\s+', ' ', str(row.get('content') or '')).strip()
    return f'事件“{doc["events"][str(event)].get("title") or event}”的{"选项" if key == "options" else ""}“{words[:18]}{"…" if len(words) > 18 else ""}”'


def _done(author, draft, apply, what, listed, more=(), nothing='没有需要修改的内容。'):
    said = {'places': len(listed), **dict(more)}
    if not listed:
        return {**said, 'note': nothing}
    said['changes'] = listed[:SHOWN]
    if len(listed) > SHOWN:
        said['moreChanges'] = f'另有 {len(listed) - SHOWN} 处未列出，用 storyline 或 events 分批查看。'
    if apply is not True:
        return {'preview': True, **said, 'note': '尚未写入。核对后，加上 apply=true 再次调用即写入。'}
    return author._save(draft, said)


# ── one piece of music for another ──
def music(author, mod, pairs, storyline=None, events=None, apply=False):
    """Wherever these pieces play in the range, others play from the same line on, up to the same line."""
    draft = author._draft(mod)
    author._readable(draft.doc, 'talks', 'options', 'events')
    doc, pid = draft.doc, draft.id
    if not isinstance(pairs, dict) or not pairs:
        raise AgentError('swap 的 music 应为 {原来的曲目: 换成的曲目}，例如 {"music": {"原曲名": "新曲名"}}。')
    sounds, name = author._sounds(pid), author.names(pid, doc)[0]
    turn = {int(author._music(sounds, old)['audioId']): int(author._music(sounds, new)['audioId']) for old, new in pairs.items()}
    if any(a == b for a, b in turn.items()):
        raise AgentError('swap 中原来的与换成的是同一首。')
    chosen, listed = range_(author, pid, doc, storyline, events), []
    mine = {t for e in chosen for t in author._chain(doc, e)}
    import scoring
    for e in chosen:  # what somebody hears, before anything is touched
        chain = author._chain(doc, e)
        listed += [{'where': _where(doc, e, doc['talks'][str(t)], 'talks') + '起', 'from': name('AudioCfg', piece), 'to': name('AudioCfg', turn[piece])}
                   for t, piece in author._starts(pid, doc, chain, scoring.graph(doc['talks'], doc['options'], chain)).items() if piece in turn]
    if any(int(g.get('audioId') or 0) in turn for g in (doc.get('audioCues') or {}).get('bgm') or []):
        cues = draft.cues()
        for g in list(cues['bgm']):
            new = turn.get(int(g.get('audioId') or 0))
            inside = [t for t in ids(g.get('talkIds')) if t in mine]
            if not new or not inside:
                continue
            if len(inside) == len(ids(g.get('talkIds'))):
                g['audioId'] = new
            else:  # one stretch over this storyline and another one
                import uuid
                g['talkIds'] = [t for t in ids(g['talkIds']) if t not in mine]
                cues['bgm'].append({**clone(g), 'id': 'ai-' + uuid.uuid4().hex[:16], 'audioId': new, 'talkIds': inside})
    for t in sorted(mine):
        if author._own(doc, 'talks', t) and (doc['talks'][str(t)].get('audio') or 0) in turn:
            draft.row('talks', t)['audio'] = turn[doc['talks'][str(t)]['audio']]
    return _done(author, draft, apply, '背景音乐', listed, nothing='所选范围内没有播放这些曲目。')


# ── what a story gives ──
def _wish(what, value):
    """(on gains | losses | both, how a number becomes another one, in words) of “-50%”, “×2”, 减半, {"max": 5}."""
    spec = value if isinstance(value, dict) else {'change': value}
    strange = set(spec) - {'change', 'max', 'min', 'of'}
    if strange:
        raise AgentError(f'amounts 的“{what}”不支持 {SEVERAL(sorted(strange))}。可写 "-50%"、"×2"、"+1"，或 {{"max": 5}}、{{"change": "-50%", "of": "扣"}}。')
    of = str(spec.get('of') or '').strip()
    sign = 1 if of in GAINS else -1 if of in LOSSES else 0 if of in BOTH else None
    if sign is None:
        raise AgentError(f'amounts 的“{what}”的 of 写“加”（默认，只改加的）、“扣”或“全部”。')
    factor, plus, given = None, 0, spec.get('change')
    if given not in (None, ''):
        hit = CHANGE.fullmatch(str(given))
        if str(given).strip() in WORDS:
            factor = WORDS[str(given).strip()]
        elif hit and hit[4]:
            factor = float(hit[4])
        elif hit:
            size = float(hit[2]) * (1 if hit[1] in '+＋' else -1)
            factor, plus = (1 + size / 100, 0) if hit[3] else (1, size)
        else:
            raise AgentError(f'amounts 的“{what}”写“{given}”无法识别。可写 "-50%"、"×2"、"+1"、"减半"，或 {{"max": 5}}。')
    limits = {k: spec[k] for k in ('max', 'min') if spec.get(k) not in (None, '')}
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for v in limits.values()) or factor is None and not limits or factor is not None and factor < 0:
        raise AgentError(f'amounts 的“{what}”的 max、min 应为不小于 0 的数字，或写 "-50%" 这样的变化。')

    def turned(n):
        size = abs(n)
        if factor is not None:
            size = size * factor + plus
            size = max(1, math.floor(size + .5 + 1e-9)) if n == int(n) and size > 0 else round(max(size, 0), 2)  # whole numbers stay whole, and what gives something still does
        size = min(size, limits.get('max', size))
        size = max(size, limits['min']) if 'min' in limits else size
        size = int(size) if size == int(size) else size
        return size if n > 0 else -size
    return sign, turned


def amounts(author, mod, given, storyline=None, events=None, apply=False):
    """Friendliness, moods and money the events of a range give or take. Only gains are changed unless somebody asks for more."""
    draft = author._draft(mod)
    author._readable(draft.doc, 'talks', 'options', 'events')
    doc, pid = draft.doc, draft.id
    if not isinstance(given, dict) or not given:
        raise AgentError('amounts 应为 {数值: 变化}，例如 {"好感": {"max": 5}, "心情": "-50%"}。')
    wishes, name = {}, author.names(pid, doc)[0]
    for what, value in given.items():
        key = 'liked' if str(what).strip() in LIKED else author._named(pid, 'PersonAttrCfg', what, '数值')
        wishes[key] = _wish(what, value)
    chosen, listed, staged = range_(author, pid, doc, storyline, events), [], []
    for event, key, ident, row in _lines(author, doc, chosen):
        for field in ('effect', 'effect2'):
            new, told = [], []
            for e in row.get(field) or []:
                kind = isinstance(e, list) and len(e) > 3 and ('liked' if e[:2] == [20, 1] else e[2] if e[:2] == [1, 1] else None)
                sign, turned = wishes.get(kind, (None, None)) if kind is not False and kind is not None else (None, None)
                if turned and isinstance(e[3], (int, float)) and e[3] and sign in (0, 1 if e[3] > 0 else -1) and turned(e[3]) != e[3]:
                    more = [*e[:3], turned(e[3]), *e[4:]]
                    told.append((logic().say('effect', e, name), logic().say('effect', more, name)))
                    new.append(more)
                else:
                    new.append(e)
                    by_stage = isinstance(e, list) and len(e) > 3 and ('liked' if e[:2] == [20, 22] else e[2] if e[:2] == [1, 22] else None)
                    if by_stage is not None and by_stage is not False and by_stage in wishes:
                        staged.append(f'{_where(doc, event, row, key)}：{logic().say("effect", e, name)}')
            if told:
                draft.row(key, ident)[field] = new
                listed += [{'where': _where(doc, event, row, key), 'from': a, 'to': b} for a, b in told]
    native = [e for e in doc['_own'].get('events', ()) if e in author.store.catalog_rows('EvtCfg')] if storyline in (None, '') and events is None else []
    more = {**({'left': staged[:20], 'leftNote': '以上按学段给予，不是固定数值，没有修改。'} if staged else {}), 'range': f'{len(chosen)} 个事件的台词与选项' + ('，不含修改过的原版事件' if native else '') + '。送礼反应、短信、动态与物品的效果不在其中。'}
    return _done(author, draft, apply, '数值', listed, more, '所选范围内没有需要修改的数值。')
