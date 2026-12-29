"""Two abilities of the AI tools: staging the way the original does it, and holding a finished event against its habits.

craft.py knows the original and works on bare rows; here its proposals and findings meet the author's mod: names instead of
numbers, in the notation create_events and edit_line take, written straight into the event when that is asked for. What
somebody has set stays: faces, movements and entrances are only added where there are none. Entrances that are exactly
what the editor puts down by itself count as none.
"""
import json
import re
from collections import Counter

import craft
import mod_advice
import scoring
from plain import clone
from studio_agent import ENTRY, EXIT, MORE_FACES, NARRATOR, NOTHING, PROTAGONIST, AgentError, Draft, acts, ids, is_number, speaker_of

SIDE = craft.SIDE
STAYS = (*ENTRY, *EXIT, 3000, 3006, 3007)  # what edit_line keeps on a line when `actions` replaces the rest
WHOLE = {'篇幅偏短', '表情太多', '动作太多', '表情重复', '没有背景'}  # findings about an event, not about one line
MOST = 60  # lines in one answer
SOUNDS_LIKE = {'高兴': ('高兴', '开心', '大笑', '微笑', '笑'), '微笑': ('微笑', '高兴', '笑'), '惊讶': ('惊讶', '吃惊', '震惊', '疑惑'), '认真': ('认真', '严肃', '思考'), '担心': ('担心', '紧张', '不安', '难过'), '难过': ('难过', '伤心', '失落', '哭'),
               '害羞': ('害羞', '脸红', '喜欢'), '生气': ('生气', '愤怒', '不满', '认真'), '得意': ('得意', '坏笑', '俏皮', '高兴'), '尴尬': ('尴尬', '窘迫', '无语', '担心'), '平静': ('默认',)}


# ── what the rules need to know about an event ──
def _people(doc):
    """{number: {'names', 'gender'}} of everybody a text may name."""
    out = {}
    for k, p in doc.get('persons', {}).items():
        if str(k).lstrip('-').isdigit() and int(k) >= 0:
            name = p.get('name') or ''
            out[int(k)] = {'names': [n for n in dict.fromkeys([name, *([name[1:]] if len(name) == 3 else []), *(p.get('nicknames') or [])]) if n and len(n) > 1], 'gender': p.get('gender')}
    for k, more in ((1, ('妈妈', '母亲', '老妈')), (5, ('爸爸', '父亲', '老爸'))):
        if k in out:
            out[k]['names'] += more
    return out


def _backgrounds(doc):
    return {int(k): r or {} for k, r in (doc.get('backgrounds') or {}).items() if str(k).isdigit()}


def _about(author, pid, doc, row, event=None, seen=()):
    """{'kind', 'lover', 'stage', 'sex'}: what the conditions of an event, or of the chapters before it, say about it."""
    import studio_plot
    known = scoring.about(row)
    sexes = {int(c[2]) for c in craft.conditions(row) if len(c) == 3 and c[:2] == [1, 99]}
    npc = int(craft.num(row.get('npc')))
    mine = craft.data()['times']['persons'].get(npc) or {}
    sex = sexes.pop() - 1 if len(sexes) == 1 else mine['sex'] - 1 if mine.get('sex') else None
    stage, before = known['stage'], []
    if event:
        before = [e for e in studio_plot.direct(doc, event) if e not in seen and e != event][:3]
        for e in before if not stage and len(seen) < 8 else ():
            there = doc['events'].get(str(e)) or author.store.catalog_rows('EvtCfg').get(str(e))
            stage = stage or (_about(author, pid, doc, there, e, (*seen, event))['stage'] if there else '')
    same = lambda e: (doc['events'].get(str(e)) or author.store.catalog_rows('EvtCfg').get(str(e)) or {}).get('npc') == row.get('npc')
    return {'kind': scoring.kind(row, lover=known['lover'], linked=bool(npc) and any(map(same, before))), 'lover': known['lover'], 'stage': stage, 'sex': sex}


def _reach(author, doc, row, event=None, seen=(), owners=None):
    """(the grades in which an event can come, whether anything says so): by its own conditions and those of the chapters it waits for."""
    import studio_plot
    owners = owners or studio_plot.homes(doc)
    try:
        own = craft.rounds(row)
    except (IndexError, KeyError):
        return set(), False
    least, said = 0, bool(craft.stages(row))
    for e in [e for e in studio_plot.direct(doc, event, owners) if e not in seen and e != event][:3] if event and len(seen) < 8 else ():
        there = doc['events'].get(str(e)) or author.store.catalog_rows('EvtCfg').get(str(e))
        grades, told = _reach(author, doc, there, e, (*seen, event), owners) if there else (set(), False)
        if told and grades:
            least, said = max(least, min(grades)), True
    return {g for n in own if (g := craft.data()['times']['rounds'][n][4]) >= least}, said


def _faces(author, doc):
    """pick(person, feeling) for people the original does not know: by the names their expressions have in the mod."""
    def pick(person, felt):
        has, certain = author._faces(doc, person)
        if len(has) < 2 or not certain and not author._own(doc, 'persons', person):
            return None
        return next((n for word in SOUNDS_LIKE[felt] for n, name in sorted(has.items()) if word in name), 0 if felt == '平静' else None)
    return pick


def _own_faces(author, doc):
    """Everybody the mod has given faces of its own: what is known of the original says nothing about them."""
    mine = {int(k) // 1000 for k in doc.get('faces') or {} if str(k).isdigit() and int(k) % 100}
    return {w for w in mine if w not in craft.drawn() or author._own(doc, 'persons', w)}  # a main person's moving figure keeps its own faces


def pictures(author, doc, who, word=''):
    """The expressions somebody really has, how they look and which one stands for which feeling. Most people of the original are one still
    picture: for them it says what shows a feeling instead."""
    has, certain = author._faces(doc, who)
    if who == NARRATOR:
        return {'items': [], 'note': '旁白没有立绘。要改变某人的表情写 expressions，如 {"主角": "惊讶"}。'}
    if who in _own_faces(author, doc) or who not in craft.drawn() and author._own(doc, 'persons', who):
        return {'items': [{'id': n, 'name': name} for n, name in sorted(has.items()) if word in name.casefold()], **({} if certain else {'note': '以上并非都有画面，写了没有的表情时显示默认表情。'})}
    if who not in craft.drawn():
        over = {'高兴': [64, 69], '惊讶': [43, 38], '生气': [50, 114], '无语、不满': [59, 58], '担心、叹气': [96, 91], '难过': [45, 80], '害羞': [37], '得意、俏皮': [61, 102], '尴尬': [93], '思考': [23, 16]}
        return {'items': [{'id': 0, 'name': '默认'}], 'bubbles': over, 'note': f'{author._person_name(doc, who)}只有一张立绘，写任何表情画面都不会变化。情绪写进台词与旁白的动作；需要强调时在 actions 写 [人物,"气泡",编号]、[人物,"摇晃"]（大喊）或 [人物,"跳跃"]，约每十句一次。'}
    name = lambda n: has.get(n) or MORE_FACES.get(n) or str(n)
    seen, felt = {}, {}
    for key, known in craft.data()['faces']['people'].items():
        if int(re.match(r'\d+', key)[0]) == who:
            at = ('男主角 ' if 'm' in key else '女主角 ' if 'f' in key else '') + ('小学' if key.endswith('0') else '初中、高中')
            for p in known['pictures']:
                seen.setdefault(p['number'], {'id': p['number'], 'name': name(p['number']), 'looks': {}})['looks'][at] = p['look']
            felt[at] = {f: name(n) if n else '不写' for f, n in known['feelings'].items()}
    for s in seen.values():  # the same at every age: said once
        s['looks'] = next(iter(s['looks'].values())) if len(s['looks']) == len(felt) and len(set(s['looks'].values())) == 1 else s['looks']
    return {'items': [s for _, s in sorted(seen.items()) if word in s['name'].casefold()], 'byFeeling': felt, 'note': '只列真正有画面的表情，其他表情显示默认。byFeeling 为该学段表现某种情绪时用哪一个；“不写”表示没有合适的画面，由台词与动作表现。'}


def _name(author, doc, person):
    name = '主角' if person == PROTAGONIST else author._person_name(doc, person)
    return name if person in (NARRATOR, PROTAGONIST) or author._namesakes(doc, name) == [person] else str(person)


def _feelings(author, doc, given, lines):
    """{line: {person: feeling}} from {"line": "feeling"} or {"line": {"person": "feeling"}}."""
    out, people = {}, {**craft.NAMES(), **_people(doc)}
    first = min(lines, default=0) // 1000 * 1000
    cast = {w for t in lines for w in (*[speaker_of(doc['talks'][str(t)])], *[a[0] for a in acts(doc['talks'][str(t)])]) if w >= 0}
    for line, felt in (given or {}).items():
        tid = int(line) if is_number(line) else None
        tid = first + tid if tid is not None and tid not in lines and 0 < tid < 1000 else tid  # “12”: the twelfth line
        if tid not in lines:
            raise AgentError(f'feelings 中的 {line} 不是这个事件的对话编号。请用 get_event 查看编号。')
        who, text = speaker_of(doc['talks'][str(tid)]), craft.words(doc['talks'][str(tid)])
        if who == NARRATOR and not isinstance(felt, dict):  # the one the narrator is speaking of
            about = [w for w in cast if craft.clauses(text, w, cast, people)]
            about = [w for w in about if w] or about  # “你找到了甲，她抱着膝盖”: whose feeling it is goes without saying
            who = about[0] if len(about) == 1 else who
        for person, word in (felt.items() if isinstance(felt, dict) else ((who, felt),)):
            person = author._speaker(doc, person)
            if person < 0:
                raise AgentError(f'对话 {tid} 是旁白，请写明是谁的情绪，例如 {{"{tid}": {{"主角": "惊讶"}}}}。')
            known = craft.feeling(word)
            if not known:
                raise AgentError(f'没有“{word}”这种情绪。可写：' + '、'.join(craft.FEELINGS) + '。')
            out.setdefault(tid, {})[person] = known
    return out


# ── suggest_staging ──
def _shelf(author, pid, doc, storyline):
    """(a storyline by its name, its events)"""
    folders = author._side(pid, 'EventFolderCfg')
    shelf = next((f for f in folders.values() if str(storyline).strip().strip('《》') in (str(f.get('name')), str(f.get('id')))), None)
    if not shelf:
        raise AgentError(f'找不到剧情线“{storyline}”。已有：' + ('、'.join(str(f.get('name')) for f in folders.values()) or '无') + '。')
    return shelf, [e for e in ids(shelf.get('events')) if str(e) in doc['events'] and author._own(doc, 'events', e)]


def _several(author, mod, events, feelings, apply, replace, keep=None):
    """The same for all chapters of a storyline in one call: the numbers of the lines say which feeling belongs to which event."""
    doc = author._load(mod)[1]
    chains = {e: set(author._chain(doc, e)) for e in events}
    alien = [k for k in feelings or {} if not is_number(k) or not any(int(k) in c for c in chains.values())]
    if alien:
        raise AgentError(f'feelings 中的 {"、".join(map(str, alien[:6]))} 不是这些事件的对话编号。同时编排多个事件时，写完整的句编号。')
    out, notes = [], {}
    for e in [e for e, chain in chains.items() if chain]:
        one = suggest(author, mod, event=e, feelings={k: v for k, v in (feelings or {}).items() if int(k) in chains[e]} or None, apply=apply, replace=replace, keep=keep)
        notes.update({k: one.pop(k) for k in ('offStageNote', 'partedNote', 'backgroundNote') if k in one})
        out.append({'event': e, 'title': doc['events'][str(e)].get('title'), 'changed' if apply else 'proposed': len(one.get('changed') or one.get('lines') or ()), **{k: one[k][:6] if isinstance(one[k], list) else one[k] for k in ('opens', 'onePicture', 'withoutFace', 'ask', 'offStage', 'parted', 'backgrounds', 'problems') if one.get(k)}})
    return {**({'saved': True} if apply else {}), 'events': out, **notes, 'note': ('ask 中的句子原版多会改变表情，请判断情绪，写进 feelings（键为句编号）后再次调用。' if any(o.get('ask') for o in out) else '') + ('接着用 review_event 核对，再用 play_event 试播。' if apply else '写入：以相同参数加 apply=true 再调用一次。')}


def directed(author, mod, event, orders, apply=None, sees=False, boards=None):
    """The orders of somebody who has looked at a storyboard (play_event), “[16] 主角 站到 麦彦华 右侧”, carried out like those of the director in the editor: what was not done and why,
    the lines as they are now, and for one who `sees` their pictures. They are written at once, all in one step; with apply=False they are only tried. `boards`: {(mod, event): what the
    last storyboard of this conversation has shown}, which the numbers go by."""
    import assistant_eyes
    if event in NOTHING or isinstance(event, (list, dict)):
        raise AgentError('orders 一次导演一个事件，event 写它的编号或名称。')
    project, doc = author._load(mod)
    ident = author._event_id(doc, event)
    if not author._own(doc, 'events', ident):
        raise AgentError('只能编排本模组的事件。要修改原版事件先用 adopt_original 放进模组。')
    if not author._chain(doc, ident):
        raise AgentError('这个事件还没有对话。')
    boards, key = {} if boards is None else boards, (project['id'], ident)
    made = assistant_eyes.staged(author, project['id'], ident, orders, sees, boards.get(key))
    if key in boards and not made['done']:
        boards[key] = made['read']
    if not made['done']:
        raise AgentError('没有写入。' + ('以下指令都没有执行：\n' + '\n'.join(f'{text}：{why}' for text, why in made['refused'][:20]) if made['refused'] else '画面已经是这样。') + '\n每条写成“[句号] 人物 指令”，句号为 play_event 给出的数字或对话编号，全部指令见专题“演出”。')
    saved = {}
    if apply is not False:
        work = author._draft(mod)
        if any(work.doc['talks'].get(str(t)) != doc['talks'][str(t)] for t in author._chain(doc, ident)):
            raise AgentError('模组刚被编辑器或其他程序修改，请重新读取后再试一次。', code='conflict')  # and the whole call is made again
        for line, row in made['rows'].items():
            work.row('talks', line).update({k: row[k] for k in assistant_eyes.STAGED if k in row})
        saved = author._save(work, {'event': ident})
    boards.update({key: made['read']} if key in boards else {})
    found = [f'写入后发现：{p}' for p in saved.get('problems', ())]
    return {'text': '\n'.join(['演出已写入。' if saved else '仅试排，没有写入。写入时去掉 apply。', made['text'], *found]), 'pages': made['pages']}


def suggest(author, mod, event=None, draft=None, feelings=None, apply=None, replace=False, storyline=None, fresh=None, only=None, keep=None, there=None, brought=None):
    """Entrances, faces and movements for an event that exists (by its number), for several or a whole storyline, or for one that is about to be written.
    `fresh`: the event has just been written from a script, whose entrances and exits get their manner and whose repeated faces go; `only`: the lines
    of it that are new, everything on the others stays; `there`: {line: the people the writer has planned for the scene that begins with it}; `brought`: the lines on
    which the script itself brings somebody in, every other entrance is the editor's own. `keep`: {line: what the caller has taken off it with edit_line}, which does
    not come back."""
    if sum(v not in (None, '', {}, []) for v in (event, draft, storyline)) != 1:
        raise AgentError('请写 event（已有的事件，可为数组）、storyline（一条剧情线）或 draft（尚未写入的事件，写法与 create_events 的一项相同）中的一项。')
    if storyline or isinstance(event, list):
        project, doc = author._load(mod)
        events = _shelf(author, project['id'], doc, storyline)[1] if storyline else [author._event_id(doc, e) for e in event]
        alien = [e for e in events if not author._own(doc, 'events', e)]
        if alien:
            raise AgentError(f'只能编排本模组的事件，{"、".join(map(str, alien))} 是原版事件。')
        if len(events) > 1:
            return _several(author, mod, list(dict.fromkeys(events)), feelings, apply, replace, keep)
        event = events[0] if events else None
        if event is None:
            raise AgentError(f'剧情线“{storyline}”中没有事件。')
    if draft:
        return _draft(author, mod, clone(draft))
    work = author._draft(mod) if apply else None
    project, doc = (work.project, work.doc) if work else author._load(mod)
    ident = author._event_id(doc, event)
    if not author._own(doc, 'events', ident):
        raise AgentError('只能编排本模组的事件。参照原版的演出用 get_event 读取；要修改原版事件先用 adopt_original 放进模组。')
    row, chain = doc['events'][str(ident)], author._chain(doc, ident)
    if not chain:
        raise AgentError('这个事件还没有对话。')
    about, felt = _about(author, project['id'], doc, row, ident), _feelings(author, doc, feelings, set(chain))
    new = set(chain if only is None else only) if fresh else set()
    talks, free = _cleared(author, doc, row, chain, only, brought)
    if replace:
        for t in felt:
            talks[str(t)]['roles'] = [a for a in acts(talks[str(t)]) if a[1] != 3000 or a[0] not in felt[t]]
    vain = _vain(author, doc, talks)
    made = _arranged(author, doc, row, talks, about, felt, vain, new, keep=None if replace else keep, there=there, only=only, brought=brought)
    changed = {}
    for t in chain if only is None else [t for t in chain if t in only]:
        now = craft.merged(made[t], acts(talks[str(t)])) if t in made else acts(talks[str(t)])
        if now != acts(doc['talks'][str(t)]) or {'call', 'hang'} & set(made.get(t) or ()):
            changed[t] = now
    answer = {'event': ident, 'kind': about['kind'], **({'stage': about['stage']} if about['stage'] else {}), 'clothes': _clothes(doc, row, chain), **_told_vain(author, doc, vain)}
    ask, grounds = {**_missing(author, doc, felt, about), **_asked(author, doc, made, chain, felt), **_absent(author, doc, row, talks, made, about)}, _grounds(author, project['id'], doc, row, chain, about)
    if work:
        opens = next((g['background'][0] for g in grounds.get('backgrounds', ()) if g['talk_id'] == chain[0] and g.get('background') and 'fix' not in g and (only is None or chain[0] in only)), None)
        if opens:  # any picture of the place is better than what happened to be on the screen before
            work.row('talks', chain[0])['bg'] = opens['id']
            answer['opens'] = f'第一句没有背景，已按文字写入“{opens["name"]}”（{opens["id"]}）。不符时用 edit_line 改，talk_id={chain[0]}。'
            rest = [g for g in grounds['backgrounds'] if g['talk_id'] != chain[0]]
            grounds = {**grounds, 'backgrounds': rest} if rest else {}
        for t, roles in changed.items():
            line = work.row('talks', t)
            line['roles'] = roles
            line.update(craft._rings(made[t], line) if t in made else {})
            if made.get(t, {}).get('call'):
                line['screenEffect'][1] = _home(doc, made[t]['call'], [doc['talks'][str(x)] for x in chain])
                continue
            if t in free and speaker_of(line) == NARRATOR:
                line['highlights'] = _spotlit(doc, line)
        shown = {t: {**({'stage': [a['text'] for a in author._described(doc, roles, doc['talks'].get(str(t)))]} if roles else {}), **{k: v for k, v in _edit(author, doc, made.get(t), {}).items() if k == 'screen'}} for t, roles in changed.items()}
        done = [{'talk_id': t, **what} for t, what in shown.items() if what]
        answer.update(changed=done[:MOST], **({'more': len(done) - MOST} if len(done) > MOST else {}))
        return author._save(work, _closing({**answer, **ask, **grounds}, ident, bool(changed or opens)))
    lines = [{'talk_id': t, 'text': craft.words(doc['talks'][str(t)])[:18], **_without(author, doc, doc['talks'][str(t)], vain.get(t)), **_edit(author, doc, made.get(t), talks[str(t)], acts(doc['talks'][str(t)]) if t in free else ())} for t in chain if t in changed]
    return _closing({**answer, 'lines': lines[:MOST], **({'more': len(lines) - MOST} if len(lines) > MOST else {}), **_looks(author, doc, made, about), **ask, **grounds}, ident, False)


def _closing(answer, ident, written):
    todo = []
    if answer.get('ask'):
        todo.append('ask 中的句子原版多会改变表情，请判断情绪，写进 feelings 后再次调用。')
    if not written and answer.get('lines'):
        todo.append(f'写入：以相同参数加 apply=true 再调用一次；也可用 edit_line 逐句写入，参数即每句除 text 外的内容。')
    if written:
        todo.append('接着用 review_event 核对，再用 play_event 试播。')
    if not answer.get('lines') and not answer.get('changed') and not answer.get('ask'):
        todo.append('按文字没有需要补充的站位、表情与动作。' + ('backgrounds 与 offStage 中的几处请写入。' if answer.get('backgrounds') or answer.get('offStage') else ''))
    return {**answer, 'note': ' '.join(todo)}


ACTS = re.compile('正|在|把|将|给|往|忙|放|拿|端|夹|踢|拍|笑|看|低|抬|转|站|坐|走|跑|拉|推|伸|点|摇|皱|叹|探|咳|递|塞|抱|缩|靠|趴|蹲')


def _absent(author, doc, row, talks, made, about):
    """People the narrator shows doing something who are not on the stage, and lines on which somebody goes without a word about who it is:
    both are for the caller to decide. Of the first the original brings in every other one."""
    staged = {k: {**r, 'roles': craft.merged(made[int(k)], acts(r)) if int(k) in made else acts(r)} for k, r in talks.items()}
    cast = {w for r in staged.values() for w in (*ids(r.get('roleIds')), *[a[0] for a in acts(r)])}
    names, seen, out = {w: [n for n in p['names'] if len(n) > 1] for w, p in sorted(_people(doc).items(), key=lambda x: x[0] not in cast) if w > 0 and (w in cast or author._namesakes(doc, p['names'][0] if p['names'] else '') in ([], [w]))}, set(), []
    here = {k: r for k, r in staged.items()}
    for n in craft.walk(row, {**doc['talks'], **here}, doc.get('options') or {}, _backgrounds(doc), about['sex'] or 0, width=1):
        if not n.text or not n.narr or n.phone or n.t in seen or str(n.t) not in here:
            continue
        seen.add(n.t)
        for clause in re.split('[，。！？；…：]+', craft.body(n.text)):
            head = re.sub('^(?:这时|此时|只见|而|但|就连|连|一旁的?|旁边的?|身后的?|身旁的?)+', '', clause.strip())
            w = next((w for w, called in names.items() if any(head.startswith(x) and ACTS.search(head[len(x):]) for x in called)), None)
            if w and w not in n.did['on'] and not any(x == w for x, _ in out) and not any(w in k.did['on'] for _, k in craft.ahead(n, 3)):
                out.append((w, {'talk_id': n.t, 'who': _name(author, doc, w), 'text': clause.strip()[:24]}))
        on = [w for w in n.did['on'] if w]
        if craft.PARTED.search(n.text) and on and n.next and not n.did['cut'] and not n.did['leave'] and not any(k.did['cut'] or k.did['leave'] for _, k in craft.ahead(n, 2)):
            out.append((None, {'talk_id': n.t, 'text': n.text[:24], 'on': [_name(author, doc, w) for w in on]}))
    absent, parted = [x for w, x in out if w], [x for w, x in out if not w]
    return {**({'offStage': absent[:8], 'offStageNote': '旁白写到这些人在做事，台上没有此人。在场的在该句或本场第一句写 cast；只是提到的不必改。'} if absent else {}),
            **({'parted': parted[:4], 'partedNote': '旁白写到有人离开，on 是此刻仍在台上的人。走掉的在该句写 exit；换了地点的写 background，并用 cast 重新安排登场。'} if parted else {})}


def _arranged(author, doc, row, talks, about, felt, vain=None, fresh=(), plain=False, keep=None, there=None, only=None, brought=()):
    habits = craft.data()['habits']
    usual = habits.get(craft.season(about['kind'], about['stage'] or '初中')) or habits.get(about['kind']) or {}
    return craft.arrange(ids(row.get('talkId')), talks, doc.get('options') or {}, _backgrounds(doc), people=_people(doc), main=int(craft.num(row.get('npc'))), lover=about['lover'] or about['kind'] in (scoring.LOVE, scoring.CONFESS), stage=about['stage'], sex=about['sex'], feelings=felt, pick=_faces(author, doc), hints=vain, least=(usual.get('动作') or (0, 0))[1], fresh=fresh, plain=plain, keep=keep, there=there, only=only, brought=brought)


def _vain(author, doc, talks):
    """{line: {person: number}} of the faces written for people who have only one picture. They are taken off the lines: what was meant
    comes back as a bubble or a shake where it counts."""
    out, own = {}, _own_faces(author, doc)
    for t, line in talks.items():
        for a in [a for a in acts(line) if a[1] == 3000 and a[0] not in craft.drawn() and a[0] not in own]:
            line['roles'] = [b for b in line['roles'] if b != a]
            out.setdefault(int(t), {})[a[0]] = int(a[2]) if len(a) > 2 else 0
    return out


def _told_vain(author, doc, vain):
    who = list(dict.fromkeys(author._person_name(doc, w) for some in vain.values() for w in some))
    return {'onePicture': f'{"、".join(who)}只有一张立绘，{sum(map(len, vain.values()))} 处表情不会显示，已从演出中去掉，情绪明显的几句改用气泡、摇晃。'} if who else {}


def _without(author, doc, line, faces):
    """The faces that are taken off a line, in the words of edit_line."""
    who, others = speaker_of(line), [w for w in faces or () if w != speaker_of(line)]
    return {**({'expression': '无'} if faces and who in faces else {}), **({'expressions': {_name(author, doc, w): '无' for w in others}} if others else {})}


def _cleared(author, doc, row, chain, only=None, brought=None):
    """(the lines without the entrances the editor has put down by itself, the lines where that is so). A scene in which anybody
    enters differently was staged by somebody and stays as it is, and so does one that has other lines than `only`. `brought`: the lines on
    which somebody did, when that is known; where a condition comes in between the editor's own entrances look like somebody else's."""
    entrance = lambda a: a[1] in ENTRY or a[1] == 3007
    talks = {str(t): {**doc['talks'][str(t)], 'roles': acts(doc['talks'][str(t)])} for t in chain}
    if int(craft.num(row.get('type'))) in (70, 71):
        return talks, set()
    plain = {**doc, 'talks': {k: {**r, 'roles': [a for a in r['roles'] if not entrance(a)], 'highlights': r.get('highlights') or [0]} for k, r in clone(talks).items()}}
    for start in ids(row.get('talkId')):
        author._stand(plain, start, set(chain))
    differs = set(brought) if brought is not None else {t for t in chain if [a for a in talks[str(t)]['roles'] if entrance(a)] != [a for a in plain['talks'][str(t)]['roles'] if entrance(a)]}
    free, seen = set(), set()
    for t in chain:
        if t not in seen and (not seen or craft.num(talks[str(t)].get('bg')) not in (0, -2)):
            scene, todo = [], [t]
            while todo:
                x = todo.pop()
                if x in seen or str(x) not in talks or x != t and craft.num(talks[str(x)].get('bg')) not in (0, -2):
                    continue
                seen.add(x)
                scene.append(x)
                todo += author._following(doc, x)
            if not differs & set(scene) and (only is None or set(scene) <= set(only)):
                free |= set(scene)
    for t in free:
        talks[str(t)]['roles'] = [a for a in talks[str(t)]['roles'] if not entrance(a)]
    return talks, free


def _spotlit(doc, line):
    """Whoever the narrator describes stands in the light."""
    people, text = _people(doc), craft.words(line)
    return [w for w in dict.fromkeys([*[a[0] for a in acts(line)], *people]) if w >= 0 and ('你' in text if w == 0 else any(n in text for n in people.get(w, {}).get('names', ())))][:3]


CALLED = {1001: '滑入', 1002: '渐显', 2001: '滑出', 3001: '跳跃', 3002: '摇晃', 3004: '移动', 3005: '转身', 3007: '翻转', 3008: '竖直移动', 3009: '气泡'}


def _said(name, move):
    """A movement the way create_events and edit_line take it, by its name where nothing is lost."""
    who, code, more = name(move[0]), int(move[1]), list(move[2:])
    if code in (1001, 1002) and len(more) == 3 and not more[2] and more[1] in SIDE:
        return [who, CALLED[code], SIDE[more[1]]]
    if code == 1001 and len(more) == 4 and not more[2] and more[1] in SIDE and more[3] in (1, 2):  # to the middle, from a side
        return [who, CALLED[code], SIDE[more[1]], SIDE[more[3]]]
    if code in (3005, 3007) or code == 3001 and more == [1, 0, 0] or code == 3002 and more == [.4, 0]:
        return [who, CALLED[code]]
    if code == 3008 and more == [-100, 0]:
        return [who, '坐下']
    if code == 3008 and more == [100, 0]:
        return [who, '起身']
    if code in (3004, 3009) and len(more) == 2 and not more[1]:
        return [who, CALLED[code], more[0]]
    return [who, CALLED.get(code, code), *more]


def _edit(author, doc, add, row, was=()):
    """What is proposed for a line, in the words of edit_line and create_events. `was`: entrances the editor had put here by itself; whoever
    is on stage earlier now does not enter again."""
    if not add:
        return {}
    who, name, out, more = speaker_of(row), lambda w: _name(author, doc, w), {}, []
    for w in dict.fromkeys(a[0] for a in was if a[1] in ENTRY and a[0] not in [e[0] for e in add['enter']]):
        out.update({'enter': '无'} if w == who else {'cast': {**out.get('cast', {}), name(w): '无'}})
    for w, side, slides in add['enter']:
        turned = w in add['turn']
        if slides or turned and side != 1:
            more += [a for a in craft.raw(add) if a[0] == w and a[1] in (*ENTRY, 3007)]
        elif w == who:
            out['enter'] = SIDE[side]
        else:
            out.setdefault('cast', {})[name(w)] = SIDE[side]
    for w, (n, *_) in add['face'].items():
        face = author._faces(doc, w)[0].get(n) or n
        if w == who:
            out['expression'] = face
        else:
            out.setdefault('expressions', {})[name(w)] = face
    more += add['move']
    for w, side, turns in add['leave']:
        if side:
            more += [[w, 3005, 0], [w, 2001, side, .5]] if turns else [[w, 2001, side, 0]]
        else:
            out.setdefault('exit', []).append(name(w))
    if add.get('call'):
        out['screen'] = {'effect': '打电话', 'who': name(add['call']), 'background': _home(doc, add['call'], [r for t, r in doc['talks'].items() if int(t) // 1000 == int(row.get('id') or 0) // 1000])}
    elif add.get('hang'):
        out['screen'] = '挂电话'
    if more:  # edit_line replaces the movements of a line as a whole
        out['actions'] = [_said(name, a) for a in (*acts(row), *more)]
    return out


def _home(doc, person, lines=()):
    """Where somebody telephones from: outside when their words or the noise behind them say so, else a picture of their own home, or a living room."""
    heard = '。'.join(craft.words(r) for r in lines if person in ids(r.get('roleIds')) or speaker_of(r) == NARRATOR and re.search('那头|那边|电话里|听筒|背景', craft.words(r)))
    pictures, name = _backgrounds(doc), (doc['persons'].get(str(person)) or {}).get('name') or ''
    outside, home = craft.whereabouts(heard, '。'.join(craft.words(r) for r in list(lines)[:3])), craft.HOMES.get(person)
    if outside:
        return outside if outside in pictures else 204041 if 204041 in pictures else 100
    late = craft.at_hour(home, craft.hour('。'.join(craft.words(r) for r in list(lines)[:3]))) if home and lines else home
    return late if late in pictures else home if home in pictures else next((k for k, r in pictures.items() if name and name in str(r.get('name') or '') and re.search('家|卧室|客厅|房', str(r['name']))), 100)


def at_the_phone(doc, lines):
    """Where the protagonist answers when nobody has said it: in bed at night, else in the living room, by the light of that hour."""
    text, pictures = '。'.join(craft.words(r) for r in list(lines)[:3]), _backgrounds(doc)
    late = craft.hour(text)
    room = 201031 if late == 3 or re.search('床|枕|被窝|睡|卧室', text) else 201011
    return next((b for b in (craft.at_hour(room, late), room, 201011) if b in pictures), 100)


def _looks(author, doc, made, about):
    """How the faces that are proposed look, once per person."""
    used = {}
    for add in made.values():
        for w, (n, *_) in add['face'].items():
            look = (craft.faces(w, about['stage'], about['sex'] or 0) or {}).get(n)
            if look:
                used.setdefault(_name(author, doc, w), {})[author._faces(doc, w)[0].get(n) or str(n)] = look
    return {'faces': used} if used else {}


def _changing(author, doc, about, cast):
    """Those of these people whose face can change at all, at this age: most of the original are one still picture."""
    own = _own_faces(author, doc)
    return [w for w in sorted(cast) if w >= 0 and (w in own or len(craft.faces(w, about['stage'], about['sex'] or 0) or ()) > 1)]


def _missing(author, doc, felt, about):
    """Feelings somebody has no picture for: the original leaves the face alone then."""
    none = {(w, f) for some in felt.values() for w, f in some.items() if f not in ('平静', '微笑') and craft.express(w, f, about['stage'], about['sex'] or 0) == 0}
    told = {w for some in felt.values() for w in some}
    still = sorted(told - set(_changing(author, doc, about, told)))
    said = [f'{_name(author, doc, w)}{"在" + about["stage"] if about["stage"] else ""}没有“{f}”的画面，原版此时不写表情，由台词与动作表现。' for w, f in sorted(none) if w not in still] + [f'{"、".join(_name(author, doc, w) for w in still)}只有一张立绘，写情绪不会换表情，只在明显的几句用气泡或摇晃表现。'] * bool(still)
    return {'withoutFace': said} if said else {}


def _asked(author, doc, made, chain, felt):
    """Lines on which the original mostly changes the face and the words alone do not tell which: the feeling is for the caller to name. In a
    story without a single face the likeliest lines are asked for as well."""
    out = []
    bare = not felt and not any((made.get(t) or {}).get('face') or any(a[1] == 3000 for a in acts(doc['talks'][str(t)])) for t in chain)
    for t in chain:
        for w, (change, faces) in {**((made.get(t) or {}).get('mild') or {} if bare else {}), **((made.get(t) or {}).get('ask') or {})}.items():
            if w not in felt.get(t, {}):
                out.append((change, {'talk_id': t, 'who': _name(author, doc, w), 'text': craft.words(doc['talks'][str(t)])[:30], 'likely': list(dict.fromkeys(craft.MEANS.get(n, '平静') for n, _ in faces))}))
    best = sorted((c for c, _ in out), reverse=True)[:max(4, round(len(chain) * .15))]
    out = [a for c, a in out if best and c >= best[-1]]
    return {'ask': out[:12]} if out else {}


def _clothes(doc, row, chain):
    first = next((b for t in chain if (b := int(craft.num(doc['talks'][str(t)].get('bg')))) > 0), 0)
    school = ids((_backgrounds(doc).get(first) or {}).get('cloth'))[:1] == [1]
    return '校服' if school else '便服'


def _at_school(doc, row, chain):
    """Whether an event begins at school: there nobody is met in the holidays."""
    first = int(craft.num((doc['talks'].get(str(chain[0])) or {}).get('bg'))) if chain else 0
    first = first if first > 0 else next((b for b, _ in _opening(doc, row, chain)), 0) if chain else 0
    return row.get('mapId') in (2, 3) or ids((_backgrounds(doc).get(first) or {}).get('cloth'))[:1] == [1]


def _elsewhere(author, doc, row, chain, about, at, bg):
    """Who stands where when the story goes on in another place from this line on, in the words of edit_line."""
    talks = {str(t): {**doc['talks'][str(t)], 'roles': acts(doc['talks'][str(t)])} for t in chain}
    talks[str(at)].update(bg=bg, roles=[a for a in talks[str(at)]['roles'] if a[1] not in ENTRY and a[1] not in (3004, 3007)])
    return _edit(author, doc, _arranged(author, doc, row, talks, about, {}, plain=True).get(at), talks[str(at)])


def _scenery(doc, text, moved=False, place=0, also=()):
    """[(number, name)] of the pictures that go with these words: those the author has made come first when their name is in the text."""
    import asset_labels
    pictures, mine, late = _backgrounds(doc), {}, craft.hour(text)
    called = lambda b: str(asset_labels.asset_name(pictures.get(b) or {}, 'background') or '')
    if moved:  # the picture changes with the protagonist: “她走进房间” leaves everybody else where they are
        on = [k for k, p in _people(doc).items() if any(n in text for n in p['names'])]
        theirs = {c for w in on or [0] if w for c in craft.doing(text, w, [0, *on], _people(doc))} | {c for c in re.split('[，。；！？…]+', craft.body(text)) if re.match('(?:然后|接着|说完)?[他她](?!们)', c.strip())}
        text = '，'.join(c for c in re.split('[，。；！？…]+', craft.body(text)) if c not in theirs)
    said = '，'.join(re.findall(f'(?:{craft.GOES}|上了|登上)(.{{1,14}})', text)) if moved else text
    for b in sorted(int(k) for k in doc['_own'].get('backgrounds', ()) if str(k).isdigit()):
        whole = re.sub('[（(].*$', '', called(b)).strip()
        noun = re.sub('[上里内外中边旁前后]$', '', whole)
        if len(noun) > 1 and (noun in said or len(noun) > 2 and noun[-2:] in said and noun[-2:] not in craft.data()['grounds']):
            mine.setdefault(whole, {})[3 if re.search('夜|晚', called(b)) else 2 if re.search('夕|傍晚|黄昏', called(b)) else 1] = b
    own = [by.get(late) or by[min(by)] for by in mine.values()]
    return [(b, called(b)) for b in dict.fromkeys([*own, *craft.ground(text, moved=moved, place=place), *also]) if b in pictures and called(b) and called(b) not in (str(b), f'场景 {b}')][:3]


PLACES = '教室 202011、教室走廊 202051、操场 202061、客厅 201011、卧室 201031、街道 204031'


def _opening(doc, row, chain):
    """The picture an event could begin with: by its first two lines, by where it is on the map, by what is said soon after, or as the chapter
    before it began."""
    words = lambda n: ''.join(craft.words(doc['talks'][str(t)]) for t in chain[:n])

    def before():
        import studio_plot
        rows = [doc['events'].get(str(e)) or {} for e in studio_plot.direct(doc, int(craft.num(row.get('id'))))]
        return next((int(bg) for r in rows if int(craft.num(r.get('type'))) not in (70, 71) for t in ids(r.get('talkId'))[:1] for bg in [craft.num((doc['talks'].get(str(t)) or {}).get('bg'))] if bg > 0), 0)
    return _scenery(doc, words(2), place=int(craft.num(row.get('mapId')))) or _scenery(doc, words(6)) or _scenery(doc, '', also=(before(),))


def _grounds(author, pid, doc, row, chain, about):
    """Backgrounds for the first line and for lines that have moved on without one."""
    if not craft.brings(row, about['kind']):
        return {}
    name, out = author.names(pid, doc)[0], []
    for n, t in enumerate(chain):
        line = doc['talks'][str(t)]
        if craft.num(line.get('bg')) or speaker_of(line) != NARRATOR and n:
            continue
        text = craft.words(line)
        found = _scenery(doc, text, moved=True) if n else _opening(doc, row, chain)
        if found or not n:
            out.append({'talk_id': t, 'text': text[:30], **({'fix': mod_advice.call('edit_line', talk_id=t, background=found[0][0], **_elsewhere(author, doc, row, chain, about, t, found[0][0]))} if n else {}), **({'background': [{'id': b, 'name': called} for b, called in found]} if found else {'need': f'第一句没有背景，会沿用触发前的画面。按这一场所在的地点写 background，如 {PLACES}'})})
    for t in chain:  # “我送你到校门口”, and the story goes on in the old place
        text = craft.words(doc['talks'][str(t)])
        if speaker_of(doc['talks'][str(t)]) == NARRATOR or not craft.LEAVING.search(text):
            continue
        way, at = [], t
        while len(way) < 12 and (at := next(iter(author._following(doc, at)), None)):
            way.append(at)
        if len(way) >= 4 and not any(craft.num(doc['talks'][str(x)].get('bg')) not in (0, -2) for x in way[:3]):
            on = next((x for x in way[:2] if speaker_of(doc['talks'][str(x)]) == NARRATOR), way[0])
            wet = [202293] if any('雨' in craft.words(doc['talks'][str(x)]) for x in chain[:chain.index(t) + 1]) and _clothes(doc, row, chain) == '校服' else []
            found = [b for b in dict.fromkeys([*wet, *craft.ground(text)]) if b in _backgrounds(doc) and str(name('BgCfg', b)) not in (str(b), f'编号 {b}')]
            if on not in [o['talk_id'] for o in out]:
                out.append({'talk_id': on, 'text': craft.words(doc['talks'][str(on)])[:30], **({'background': [{'id': b, 'name': name('BgCfg', b)} for b in found]} if found else {}), 'need': f'上一句“{text[:12]}”已经要走，后面还有 {len(way)} 句仍停在原处。原版六成在三句之内换到路上或目的地',
                            **({'fix': mod_advice.call('edit_line', talk_id=on, background=found[0], **_elsewhere(author, doc, row, chain, about, on, found[0]))} if found else {})})
    return {'backgrounds': out[:6], 'backgroundNote': '按文字中的地点推断，核对后写入。换背景后人物全部退场，同一句用 cast 写明仍在场的人；fix 是连同站位的写法。'} if out else {}


def _draft(author, mod, e):
    """An event that is not written yet: its lines come back with everything they need, ready for create_events."""
    known = {k: e[k] for k in ('title', 'when', 'who', 'place', 'time', 'favor', 'gender', 'chance', 'times', 'item', 'state_id', 'target') if e.get(k) is not None}
    if isinstance(e.get('condition'), list):
        known['condition'] = [c for c in e['condition'] if isinstance(c, list) and all(isinstance(v, (int, float)) for v in c)]
    if not isinstance(e.get('lines'), list) or not e['lines']:
        raise AgentError('draft 请写 lines（按顺序的对话），写法与 create_events 相同。')
    project, doc = author._load(mod)
    flat, felt = author._flat(e['lines']), {}
    for spec in flat:
        if isinstance(spec, dict) and 'feeling' in spec:
            felt[id(spec)] = spec.pop('feeling')
    author._check_lines(e['lines'])
    lines = clone(e['lines'])
    onward = [(o, o.pop('next_event')) for s in author._flat(lines) for o in s.get('options') or [] if 'next_event' in o]  # events of the same call have no numbers yet
    work = Draft(project, doc)
    ident = author._new_event_id(work)
    row = {**author._bare(ident, e.get('title') or '草稿'), 'type': 2}
    try:
        row = author._trigger(work, {'title': '草稿', 'when': '社交时', **known}, ident, author.names(project['id'], doc), lambda value, label: author._event_id(doc, value, label), {})
    except AgentError:
        if known.get('who') not in NOTHING:
            row['npc'] = author._speaker(doc, known['who'])
    from studio_author import Named
    first, order = author._write(work, ident, lines, author.names(project['id'], doc, story=Named(author, doc, loose=True)), keys={})
    for option, target in onward:
        option['next_event'] = target
    doc['events'][str(ident)] = {**row, 'talkId': [first]}
    at = dict(zip(order, author._flat(lines)))
    about = _about(author, project['id'], doc, row)
    felt = _feelings(author, doc, {str(t): felt[id(s)] for t, s in zip(order, flat) if id(s) in felt}, set(order))
    talks = {str(t): {**doc['talks'][str(t)], 'roles': acts(doc['talks'][str(t)])} for t in order}
    made = _arranged(author, doc, doc['events'][str(ident)], talks, about, felt)
    for t in order:
        spec, new = at[t], _edit(author, doc, made.get(t), {**talks[str(t)], 'roles': []})
        for k in ('cast', 'expressions'):
            if new.get(k):
                spec[k] = {**new[k], **(spec.get(k) or {})}
        for k in ('exit', 'actions'):
            if new.get(k):
                spec[k] = [*(spec.get(k) or []), *new[k]]
        for k in ('enter', 'expression'):
            if new.get(k) and spec.get(k) in NOTHING:
                spec[k] = new[k]
    place = {t: n for n, t in enumerate(order, 1)}
    clean = lambda part: {k: [{**{x: v for x, v in a.items() if x != 'talk_id'}, 'line': place[a['talk_id']]} for a in v] if isinstance(v, list) else v for k, v in part.items() if k != 'backgroundNote'}
    ask, grounds = {**_missing(author, doc, felt, about), **clean(_asked(author, doc, made, order, felt))}, clean(_grounds(author, project['id'], doc, row, order, about))
    return {'kind': about['kind'], **({'stage': about['stage']} if about['stage'] else {}), 'lines': lines, **_looks(author, doc, made, about), **ask, **grounds,
            'note': 'lines 可原样交给 create_events 或 add_lines。' + ('ask 中的句子（line 为第几句）原版多会改变表情，请判断情绪，在该句写 feeling 后再次调用。' if ask.get('ask') else '')}


# ── review_event ──
WEIGHT = {'表情不会显示': 6, '年级写死': 6, '时间与开头不符': 7, '等到下一回合': 7, '主角不在台上': 5, '挨在一起却隔得很远': 5, '主角跑开却留在台上': 4, '选项写成括号': 3, '没有背景': 6, '说话人未登场': 6, '通话缺少接听人': 7, '空白句带演出': 6, '写了到来却没有登场': 5, '写了离开却留在台上': 5, '选项没有区别': 6, '数值过大': 6, '表情太少': 5, '没有这个表情': 5, '动作太少': 3, '隔天没有转场': 4}


def review(author, mod, event=None, storyline=None):
    """A finished event, or every event of a storyline, against the habits of the original: what a player would stumble over, line
    by line, with the call that puts it right."""
    import studio_plot
    project, doc = author._load(mod)
    pid = project['id']
    if (event in NOTHING) == (storyline in NOTHING):
        raise AgentError('请写 event（一个事件）或 storyline（一条剧情线）。')
    events, shelf = [author._event_id(doc, event)] if storyline in NOTHING else [], None
    if storyline not in NOTHING:
        shelf, events = _shelf(author, pid, doc, storyline)
    cited = {int(abs(v)) for table, field in (('events', 'condition'), ('talks', 'check'), ('options', 'precondition'), ('options', 'check')) for r in doc[table].values() for c in craft.rows(r, field) if c[0] == 3 and abs(c[1]) == 2 for v in c[2:]}
    found, looked = [], []
    for ident in events:
        some, told = _held(author, pid, doc, ident, cited, events)
        looked.append(told)
        found += some + [{'where': f'“{told["title"]}”的文字', 'problem': say, 'fix': how, 'weight': 3} for say, how in (_prose(author, doc, ident) if author._own(doc, 'events', ident) else ())]
    found += _bare(author, mod, doc, looked)
    if len(events) > 2:
        import studio_chapter
        found += [{'where': f'剧情线“{shelf.get("name")}”' if shelf else '这几个事件', 'problem': f['say'], 'fix': f['how'], 'weight': 4} for f in studio_chapter.across([(e, doc['events'][str(e)].get('title'), studio_chapter.heard(author, doc, e)[0]) for e in events])]
    if len(events) > 1:
        courted = _courted(author, doc, events, (shelf or {}).get('name') or '')
        done = {title for some, _, _ in courted for e in some for title in [f'“{doc["events"][str(e)].get("title")}”的触发设置']}
        found = [f for f in found if f['where'] not in done] + [{'where': f'剧情线“{shelf.get("name")}”' if shelf else '这几个事件', 'problem': what, 'fix': fix, 'weight': 7} for _, what, fix in courted]
        found += _together(doc, events, author)
    done = {f['where'] for f in found}
    found += [{'where': f'“{doc["events"][str(e)].get("title")}”的触发设置', 'problem': text, 'fix': fix, 'weight': 6} for e in events for text, fix in studio_plot.less(author, doc, e, author.names(pid, doc)) if f'“{doc["events"][str(e)].get("title")}”的触发设置' not in done]
    found.sort(key=lambda f: -f['weight'])
    part, room = [], 9000
    for f in found:
        room -= len(json.dumps(f, ensure_ascii=False))
        if part and room < 0:
            break
        part.append({k: v for k, v in f.items() if k != 'weight'})
    return {**({'storyline': shelf.get('name'), **_liking(author, doc, events)} if shelf else {}), 'events': looked, 'ok': not found, **({'problems': part} if part else {}), **({'more': len(found) - len(part)} if len(found) > len(part) else {}),
            **({'note': '按重要程度排列。改好后再核对一次；作者有意如此的不必改。'} if found else {}), 'readThrough': UNSEEN}


LIVELY = ('人物主线', '人物支线', '恋爱剧情', '恋人短剧', '行动小事件', '运动主线', '节日', '表白', '新闻')  # of 802 such events of eight lines and more in the original nine have neither a face nor a movement


def _bare(author, mod, doc, looked):
    """Events in which nobody moves or changes the face from beginning to end, with the one call that stages them all. Only what that call would change is spoken of."""
    still = [t for t in looked if not t.get('facesPer100') and not t.get('movesPer100') and (t.get('lines') or 0) >= 8 and t.get('kind') in LIVELY and author._own(doc, 'events', t['id'])]
    still = [t for t in still if any({'expression', 'expressions', 'actions'} & set(line) for line in suggest(author, mod, event=t['id']).get('lines') or ())]
    if not still:
        return []
    return [{'where': '、'.join(f'“{t["title"]}”' for t in still), 'problem': '从头到尾没有一处表情与动作，人物只是站着说话。原版这几类八句以上的事件 98% 以上都编排过。', 'weight': 6,
             'fix': mod_advice.call('suggest_staging', event=[t['id'] for t in still] if len(still) > 1 else still[0]['id'], apply=True) + '。台词不变。'}]


def _liking(author, doc, events):
    """What a storyline does for the 好感 of everybody in it, and what its chapters ask for in turn: a chapter nobody can reach is no chapter."""
    import studio_plot
    each = {e: studio_plot.gains(doc, e) for e in events}
    out = {}
    for who in dict.fromkeys(w for got in each.values() for w in got):
        mine = {e: got[who] for e, got in each.items() if who in got}
        asks = {doc['events'][str(e)].get('title') or str(e): c[3] for e in events for c in craft.conditions(doc['events'][str(e)]) if studio_plot.favor(c) and c[2] == who}
        out[_name(author, doc, who)] = {'most': sum(m for m, _ in mine.values()), 'least': sum(n for _, n in mine.values()), 'perEvent': {doc['events'][str(e)].get('title') or str(e): m if m == n else f'{n:g} 至 {m:g}' for e, (m, n) in mine.items()}, **({'required': asks} if asks else {})}
    return {'favor': out, 'favorNote': 'most 为每次都选好感最高的选项时本剧情线增加的好感合计，least 为最少；日常社交、送礼、短信与动态另算。required 为各章要求的好感。'} if out else {}


# what no table can tell: the reviewer asks for it instead of saying that all is well
UNSEEN = '工具只核对演出、数值、选项与触发，台词请逐条通读：每句回应上一句；结尾提到的人、物、约定在前文出现过；剧情的前提（成绩、爱好、手机、谁住在家里）写成了条件或在文中交代；每个选项的结果保留到最后，不被汇合后的句子推翻；口吻与称呼合乎专题“人物 名字”。'


def _comes(doc, ident, row, grades):
    """The rounds in which an event can come of itself, none for one that another story or something the player does brings up. Without a word about the
    time in its conditions that is any round, and “the holidays have begun” is wrong in most of them."""
    timed = any(c[0] in (1, 2) and c[:2] != [1, 99] for c in craft.conditions(row))
    if not timed and (_kind(row) not in (*MEETS, *PRESSED, 3, 70) or _led(doc, ident)):
        return ()
    return [r for r in craft.rounds(row) if not grades or craft.data()['times']['rounds'][r][4] in grades]


def _next_round(author, doc, ident, walked, others):
    """Chapters that wait for this one while the story goes on the same minute: a button, a call or an ordinary chapter that asks for an
    event comes a round later at the earliest, one to three months on."""
    import studio_plot
    out, owners = [], studio_plot.homes(doc)
    line, option = owners

    def look(before_, walk, after_):
        there = doc['events'][str(after_)]
        if int(craft.num(there.get('type'))) not in (0, 1, 2, 3, 71, 101) or _led(doc, after_):
            return
        opening = '。'.join(craft.words(doc['talks'].get(str(t)) or {}) for t in author._chain(doc, after_)[:2])
        for c in craft.conditions(there):
            sort, way = studio_plot.asked(c)[:2] if studio_plot.asked(c) else (0, False)
            for v in [int(v) for v in studio_plot.asked(c)[2]] if way else ():
                if (v if sort == 1 else option(v) if sort == 2 else line(v)) != before_:
                    continue
                ends = [e for e in walk if not e.next and (sort == 1 or _came(e, v, sort))]
                n = craft.at_once([e if e.text else craft.before(e) for e in ends if e.text or craft.before(e)], opening)
                if n:
                    asked = next((x.t for x in walk if v in ids(x.row.get('option'))), None) if sort == 2 else None
                    out.append({'where': f'“{doc["events"][str(before_)].get("title")}”对话 {n.t}“{n.text[:20]}”', 'problem': f'剧情写到立刻赶去，接着的“{there.get("title")}”却等到下一回合才出现，中间隔一至三个月。原版 435 处承接没有一处这样写。',
                                'fix': mod_advice.call('set_options', talk_id=asked, options=[{'id': v, 'next_event': after_}]) if asked else mod_advice.call('update_event', event=before_, then=after_), 'weight': WEIGHT['等到下一回合']})
                    return
    for k, r in doc['events'].items():
        if author._own(doc, 'events', k) and int(k) != ident and ident in studio_plot.direct(doc, int(k), owners):
            look(ident, walked, int(k))
    for e in studio_plot.direct(doc, ident, owners):  # the same from the other side, unless that one is looked at as well
        if str(e) in doc['events'] and author._own(doc, 'events', e) and e not in others and e != ident:
            look(e, craft.walk(doc['events'][str(e)], doc['talks'], doc.get('options') or {}, _backgrounds(doc)), ident)
    return out


def _came(node, wanted, sort):
    """Whether the way to this end went by an option or a line."""
    while node is not None:
        if sort == 2 and node.how[0] in ('option', 'failed') and node.how[1] == wanted or sort == 3 and node.t == wanted:
            return True
        node = node.back
    return False


PLAYER = re.compile('(^|[，。！？、“])主角(?![们光之的])')  # the word for the player that only tools and scripts use
FICTION = re.compile('故事|电影|电视|剧|漫画|小说|银幕|书|歌|片|动画|男主|女主|戏|游戏|神话|演|角色|比赛|导演')


def _held(author, pid, doc, ident, cited, others=()):
    own = author._own(doc, 'events', ident)
    doc = doc if own else author._native(doc, ident)
    row, people, bgs = doc['events'][str(ident)], _people(doc), _backgrounds(doc)
    about, title = _about(author, pid, doc, row, ident), row.get('title') or str(ident)
    talks, options = doc['talks'], doc.get('options') or {}
    import studio_stage
    tale = lambda sex, nets={}: nets.get(sex) or nets.setdefault(sex, studio_stage.tale_of(author, doc, sex))
    walked = craft.walk(row, talks, options, bgs, about['sex'] or 0, tale=tale)
    odd = _traced(craft.staged(row, talks, options, bgs, people=people, sex=about['sex'], background=craft.brings(row, about['kind']), tale=tale), walked, lambda changed: craft.walk(row, {**talks, **changed}, options, bgs, about['sex'] or 0, tale=tale))
    grades, known = _reach(author, doc, row, ident)
    odd += craft.acted(walked, kind=about['kind'], people=people, stage=about['stage'], stages=craft.terms(grades) if known else (), sex=about['sex'], lover=about['lover'], own_faces=_own_faces(author, doc))
    odd += craft.chosen(row, talks, options, walked, kind=about['kind'], stage=about['stage'], people=people, cited=cited)
    odd += craft.shaped(row, walked, kind=about['kind'], stage=about['stage']) + craft.dated(walked, grades, _comes(doc, ident, row, grades)) if own else []
    out = _next_round(author, doc, ident, walked, others) if own else []
    line = next((ids(f.get('events')) for f in author._side(pid, 'EventFolderCfg').values() if ident in ids(f.get('events'))), others)
    for f in odd:
        extra = {}
        if f['check'] == '篇幅偏短' and getattr(author, 'enough', False):  # as long as the author wants it
            continue
        if f.get('time') and int(craft.num(row.get('type'))) in (2, 522) and len(craft.rounds(_turned(row, {'time': f['time']}))) < 4:  # open for one round only it would be wrong in another way
            f['time'] = craft.wider(_turned(row, {'time': f['time']}), _mod(author, doc, line=line)['more'], _opens(author, doc, ident), _at_school(doc, row, author._chain(doc, ident))) or f['time']
        if f['check'] == '没有背景' and own:
            found = _opening(doc, row, author._chain(doc, ident))
            f['problem'] += f'按文字应为{"或".join(f"“{called}”（{b}）" for b, called in found)}。' if found else f'按这一场所在的地点选，如 {PLACES}。'
            f['fix'] = {'background': found[0][0]} if found else f['fix']
        if f['check'] == '没有这个表情':
            called = author._faces(doc, f['person'])[0]
            f['problem'] += '此人有：' + '、'.join((called.get(n) or MORE_FACES.get(n) or str(n)) + (f'（{look.split("（")[0].split("；")[0]}）' if not n or n > 20 else '') for n, look in craft.faces(f['person'], about['stage'], about['sex'] or 0).items()) + '。按这一刻的情绪选一个，或写“无”。'
        if f.get('lines'):
            name = lambda w: _name(author, doc, w)
            alone = lambda x: speaker_of(talks[str(x['line'])]) == x['person']
            extra['lines'] = [{'talk_id': x['line'], 'text': x['text'], **({'expression': '无'} if 'drop' in x and alone(x) else {'expressions': {name(x['person']): '无'}} if 'drop' in x else {'expressions': {name(x['person']): author._faces(doc, x['person'])[0].get(x['face']) or x['face']}} if 'face' in x else {'actions': [_said(name, a) for a in (*[a for a in acts(talks[str(x['line'])]) if a[1] not in STAYS], x['move'])]})} for x in f['lines']]
        out.append({'where': f'“{title}”' + ('' if f['check'] in WHOLE and f['check'] != '没有背景' else f'对话 {f["line"]}“{f["text"][:20]}”'), 'problem': f['problem'], 'fix': _repair(author, doc, f, ident), **extra, 'weight': WEIGHT.get(f['check'], 4 if f['sure'] else 1)})
    game = author.store.catalog_rows('EvtCfg').get(str(ident))
    if own and not (game and all((game.get(k) or 0) == (row.get(k) or 0) for k in ('type', 'npc', 'mapId', 'condition', 'rate', 'maxcount'))):  # an original event keeps its own way of coming
        out += [{'where': f'“{title}”的触发设置', 'problem': what + '。', 'fix': _calls(fields) if fields else f'用 update_event 改写，event={ident}。', 'weight': 2 + 2 * bad} for bad, what, fields in _when(author, doc, ident, line=line)]
    if own:
        piece = next((t for t in author._starts(pid, doc, author._chain(doc, ident), scoring.graph(talks, options, author._chain(doc, ident)))), None)
        if about['kind'] in (scoring.LOVE, scoring.CONFESS) and not piece:
            out.append({'where': f'“{title}”', 'problem': '没有背景音乐。恋爱与表白在原版中八成指定曲目。', 'fix': f'score_event，event={ident}，按气氛分段写 beats。', 'weight': 2})
    count, share, _ = craft.busy(walked)
    if own:
        for t in author._chain(doc, ident):
            text = craft.words(talks[str(t)])
            if PLAYER.search(text) and not FICTION.search(text):
                out.append({'where': f'“{title}”对话 {t}“{text[:20]}”', 'problem': '“主角”两个字会原样显示给玩家。旁白称玩家为“你”，别人叫主角的名字时写 {0}。', 'fix': mod_advice.call('edit_line', talk_id=t, text=PLAYER.sub(lambda m: m[1] + '你', str(talks[str(t)].get('content') or ''))), 'weight': 6})
        if about['kind'] in STAGED and count >= 20 and not share['动作']:
            out.append({'where': f'“{title}”', 'problem': f'{count} 句没有一处动作，人物一直站着不动。原版二十句以上的人物剧情 97% 有动作。', 'fix': mod_advice.call('suggest_staging', event=ident, feelings={'句编号': '情绪'}, apply=True), 'weight': 4})
        if about['kind'] in STAGED and count >= 20 and (bare := _faceless(author, pid, doc, ident, about, walked)):
            out.append({'where': f'“{title}”', 'problem': bare[0], 'fix': bare[1], 'weight': 4 if bare[2] else 1})
    return out, {'id': ident, 'title': title, 'kind': about['kind'], 'stage': about['stage'] or '未限定', 'lines': count, 'facesPer100': share['表情'], 'movesPer100': share['动作']}


def _lit(doc):
    """The events that effects of lines and options bring up."""
    return {v for table in ('talks', 'options') for r in doc[table].values() for f in ('effect', 'effect2') for e in r.get(f) or [] if isinstance(e, list) and e[:2] in ([50, 100], [23, 100]) for v in e[2:] if isinstance(v, (int, float))}


def _led(doc, ident):
    return ident in _lit(doc)


def _traced(odd, walked, again):
    """Findings of `craft.staged` that go back to one line, said there and once, with the call that puts it right: when the picture changes before
    a call is over nobody who speaks behind it is seen, and two who turn their backs do so line after line. `again` walks the event with other lines."""
    at, hang, rings, out, begun = {}, {}, {}, [], set()
    for n in walked:
        at.setdefault(n.t, []).append(n)

    def cut(n):
        p = craft.before(n)
        return n.did['cut'] in ('new', 'same') and n.phone and n.code != 4007 and p is not None and p.phone

    def goes_on(n, others):
        """Whether they go on telephoning in front of the new picture: the other one speaks there before the line on which it is hung up, without having come in."""
        rest = [n, *(x for _, x in craft.ahead(n, 60, lambda x: x.code in (4007, 4008)))]
        return any(x.code == 4008 for x in rest) and any(others & set(x.who) for x in rest) and not any(a[0] in others and a[1] in ENTRY for x in rest for a in acts(x.row))

    def hidden(n):
        """Whether the picture has changed on the way here while this very call went on."""
        while n is not None and not cut(n):
            n = None if n.code == 4007 else craft.before(n)
        return n is not None

    def away(n):
        two = sorted(n.did['after'].items(), key=lambda x: x[1][1])  # {person: (side, x, y, face, picture)}, face 1 looks left
        return len(two) == 2 and two[0][1][1] < two[1][1][1] and (two[0][1][3], two[1][1][3]) == (1, -1)
    for n in filter(cut, walked):  # the narrator tells of it or the player says goodbye; whoever is at the other end would not be seen on that line
        p = craft.before(n)
        if goes_on(n, set(p.phone[1])):
            rings[n.t] = {'screen': {'effect': '打电话', 'who': p.phone[1], 'background': p.phone[0]}, 'cast': {0: 1 if p.did['after'].get(0, (2,))[0] == 1 else 2}}  # both stay on their side
        else:
            hang.setdefault(n.t, set()).add(n.t if set(p.who) & set(p.phone[1]) else p.t)
    now = {t for some in hang.values() for t in some}
    ends = [n for n in (again({str(t): {**at[t][0].row, 'screenEffect': [4008]} for t in now}) if hang else ()) if n.code == 4008]
    idle = {n.t for n in ends} - now - {n.t for n in ends for p in [craft.before(n)] if p is not None and p.phone}  # hanging up later on does nothing any more
    for f in odd:
        nodes = at.get(f['line']) or ()
        if f['check'] == '通话未挂断就换背景' and f['line'] in hang:
            f = {**f, 'fix': {'screens': {**dict.fromkeys(sorted(hang[f['line']]), '挂电话'), **dict.fromkeys(sorted(idle) if f['line'] == min(hang) else (), '无')}}}
        elif f['check'] == '通话未挂断就换背景' and f['line'] in rings:  # the call begins once more on the new picture, as 58 of 194 calls of the original begin
            f = {**f, 'fix': rings[f['line']]}
        elif f['check'] == '通话时看不到说话人' and nodes and all(map(hidden, nodes)):
            continue
        elif f['check'] == '背对背说话' and nodes and away(nodes[0]):
            n = nodes[0]
            while (p := craft.before(n)) is not None and away(p):
                n = p
            if n.t in begun:
                continue
            begun.add(n.t)
            sides, came = {w: v[0] for w, v in n.did['after'].items()}, {e[0] for e in n.did['enter']}
            turned = {a[0] for a in acts(n.row) if a[1] == 3005}  # whoever has turned away here does not, the other one turns round
            stay = [w for w in sides if w not in came]
            f = {**f, 'line': n.t, 'text': n.text[:40], 'fix': {**({'cast': {w: sides[w] for w in sides if w in came}} if came & set(sides) else {}),
                                                               **({'actions': [*[a for a in acts(n.row) if a[1] != 3005 or a[0] not in stay], *[[w, 3005, 0] for w in stay if w not in turned]]} if stay else {})}}
        out.append(f)
    return out


def _repair(author, doc, f, ident):
    """The way to put one finding right: words, or a call that can be made as it stands."""
    fix = f['fix']
    if isinstance(fix, str):
        return fix + ('' if f.get('lines') or 'event=' in fix or f['check'] in WHOLE else f' talk_id={f["line"]}。') if f.get('option') is None else f'{fix} 用 set_options 修改，talk_id={f["line"]}，选项 id={f["option"]}。'
    if f['check'] in ('年级写死', '时间与开头不符') and (f.get('grade') or f.get('time')):
        return mod_advice.call('update_event', event=ident, time=f.get('time') or f['grade'])
    if 'screens' in fix:
        return '；'.join(mod_advice.call('edit_line', talk_id=t, screen=effect) for t, effect in fix['screens'].items())
    if fix == {'again': True}:  # every line of it in one call
        return mod_advice.call('suggest_staging', event=ident, apply=True)
    given, who = {'talk_id': f['line']}, speaker_of(doc['talks'].get(str(f['line'])))
    for k, v in fix.items():
        if k == 'enter':
            given[k] = SIDE[v]
        elif k == 'cast':
            given[k] = {_name(author, doc, w): SIDE[s] for w, s in v.items()}
        elif k == 'expressions':
            names = {w: author._faces(doc, w)[0].get(n) or n for w, n in v.items()}
            given.update({'expression': names[who]} if list(names) == [who] else {k: {_name(author, doc, w): n for w, n in names.items()}})
        elif k == 'exit':
            given[k] = [_name(author, doc, w) for w in v]
        elif k == 'actions':  # entrances, faces and clothes stay by themselves
            given[k] = [_said(lambda w: _name(author, doc, w), a) for a in v if a[1] not in STAYS]
        elif k == 'runs':  # out of the picture, after what they do on this line already
            given['actions'] = [_said(lambda w: _name(author, doc, w), a) for a in [*[a for a in acts(doc['talks'].get(str(f['line']))) if a[1] not in STAYS], *v]]
        elif k == 'anew':  # everybody is there again when the picture is back
            given['actions'] = [_said(lambda w: _name(author, doc, w), a) for a in [*v, *[a for a in acts(doc['talks'].get(str(f['line']))) if a[1] not in STAYS]]]
        elif k == 'later':  # out of the line that comes too early, into the one that tells of it
            first, w, side = v
            return mod_advice.call('edit_line', talk_id=first, cast={_name(author, doc, w): '无'}) + '，再 ' + mod_advice.call('edit_line', talk_id=f['line'], cast={_name(author, doc, w): SIDE.get(side, '左')})
        else:
            given[k] = v
    return mod_advice.call('edit_line', **given) + ('。地点也不同时，background 写新的地点。' if 'anew' in fix else '')


# ── when a chapter comes, and how well the two have to know each other ── one voice for a chapter, a storyline and an outline
MEETS, PRESSED = (2, 522), (1, 101, 102)  # a chapter somebody is met in; a button, which asks nobody how well he knows whom
DAY = re.compile(r'(?:\d+|[一二三四五六七八九十]+) ?(?:月(?!份?考|饼|亮|光)|[号日](?![楼线桌门院铺店台车船机球子常记志本用]))|除夕|大年|元宵|中秋|圣诞|平安夜|元旦|端午|七夕|重阳|清明|国庆|(?:春|情人|妇女|愚人|劳动|母亲|青年|儿童|父亲|教师|万圣|艺术|文化|体育)节(?!目)|(?<![一二三四五六七八九十])[五六]一(?![班二三四五六七八九十早])|高考|中考|毕业典礼|开学典礼|生日')  # what happens can only happen then
OCCASION = re.compile('毕业|考前|誓师|百日|放榜|开学|放假|报到|校庆|运动会|家长会|军训')


def _kind(row):
    return int(craft.num(row.get('type')))


def _asks(row):
    """Whether an event asks how well the two know each other: 好感, a relation, 亲密度 or love."""
    return any(c[:2] in ([7, 1], [7, 0], [4, 1]) or c[0] == 52 for c in craft.conditions(row))


def _partner(author, doc, event):
    """Whom a chapter is about that names nobody: whoever says most of what is said in it."""
    said = [w for t in author._chain(doc, event) for w in [speaker_of(doc['talks'][str(t)])] if w > 0]
    who = max(said, key=said.count, default=0)
    return who if said and said.count(who) >= .6 * len(said) else 0


def _opens(author, doc, event):
    """The narration of the first lines, and the grade somebody says it is now: the time of an event has to agree with both."""
    lines = [r for t in author._chain(doc, event) for r in [doc['talks'][str(t)]] if craft.words(r)]
    now = next((m[1] or m[2] for r in lines for m in [craft.NOW_IN.search(craft.words(r))] if m), '')
    return '。'.join([craft.words(r) for r in lines[:3] if speaker_of(r) == NARRATOR] + [now] * bool(now))


def _mod(author, doc, owners=None, line=()):
    """What craft.timed asks about the rest of the mod. `line`: the storyline. Whatever comes later in it only because of its time waits for the
    earlier chapters as well: nothing else would keep them in order once those are open for longer."""
    import studio_plot
    owners = owners or studio_plot.homes(doc)
    strangers = {int(k) for k, p in doc['persons'].items() if str(k).isdigit() and (p.get('init') or [0])[0] not in (2, 3, 4)}
    own = {int(k): r for k, r in doc['events'].items() if author._own(doc, 'events', k)}
    waits, open_ = {k: studio_plot.direct(doc, k, owners) for k in own}, {e: craft.rounds(own[e]) for e in line if e in own}
    apart = studio_plot.rivals(doc, owners) if len(open_) > 1 else None
    for e, x in ((e, x) for e in open_ for x in open_ if open_[x] and open_[e] and open_[x][-1] < open_[e][0] and not apart(x, e)):
        waits[e] = [*waits[e], x]
    return {'strangers': strangers, 'more': {**own, 'waits': waits, 'people': {int(k) for k in doc['persons'] if str(k).lstrip('-').isdigit()} - strangers, 'names': {w: p['names'][0] for w, p in _people(doc).items() if p['names']}}}


def _leave(row, opening):
    """What `_timing` keeps quiet about: 好感, which is weighed for the whole storyline, and lessons for a chapter that tells of the holidays."""
    import studio_outline
    return ('favor', 'add_condition') if studio_outline.HOLIDAYS.search(f"{row.get('title')}{row.get('plot') or ''}{opening}") else ('favor',)


def _turned(row, given):
    """The row of an event after update_event with these fields, as far as it says when the event comes. 好感 for others than its own person by their numbers."""
    import studio_plot
    from studio_logic import WHEN, is_time, time_rows, when
    row = {**row, 'condition': [c for c in row.get('condition') or [] if isinstance(c, list)]}
    if 'time' in given:
        time, holiday = time_rows(given['time']), isinstance(given['time'], dict) and 'holiday' in given['time']
        kept = [c for c in row['condition'] if not is_time(c) or c[:2] == [2, 8] and not holiday]
        row['condition'] = [*time, *(kept if when([*time, *kept])[0] else [c for c in kept if c[:2] != [2, 8]])]
    for who, v in (given['favor'] if isinstance(given.get('favor'), dict) else {row.get('npc'): given['favor']} if 'favor' in given else {}).items():
        row['condition'] = [c for c in row['condition'] if not (studio_plot.favor(c) and c[2] == who)] + [[7, 1, who, v]] * bool(craft.num(v))
    row['condition'] += [c for c in given.get('add_condition') or [] if c not in row['condition']]
    row.update({'type': WHEN[given['when']][0]} if given.get('when') in WHEN else {}, **({'maxcount': given['times']} if 'times' in given else {}))
    if 'chance' in given:
        studio_plot.set_odds(row, given['chance'])
    return row


def _timing(row, about, opening='', lessons=False, lit=False, quiet=()):
    """([(how bad, what) that has no call], [(how bad, what)] that `fields` put right, fields of update_event) about when an event comes. The fields
    are followed at once: what would be left to say after them is said and put right with them. `quiet`: fields somebody else looks after."""
    words, told, fields = [], [], {}
    for n in range(6):
        fresh = {}
        for bad, what, fix in craft.timed(row, lit=lit, opening=opening, lessons=lessons, **about):
            if not fix and not n:
                words.append((bad, what))
            elif fix and not set(fix) & set(quiet):
                told.append((bad, what))
                fresh.update(fix)
        if not fresh:
            break
        fields.update({**fresh, **({'add_condition': [*fields.get('add_condition', []), *fresh['add_condition']]} if 'add_condition' in fresh else {})})
        row = _turned(row, fresh)
    return words, list(dict.fromkeys(told)), fields


def _storylines(author, doc, events, whom, strangers, lit):
    """[(person, chapters)] of three chapters and more with one person who can be met. `whom`: {event: person} for chapters that name nobody, else
    whoever says most in them; a story about several people is nobody's own because one of them talks most."""
    told, by = [e for e in events if _kind(doc['events'][str(e)]) in (*MEETS, *PRESSED) and e not in lit], {}
    for e in told:
        named = int(craft.num(doc['events'][str(e)].get('npc')))
        who = named or (_partner(author, doc, e) if whom is None else whom.get(e, 0))
        if who > 0 and who not in strangers and str(who) in doc['persons']:
            by.setdefault(who, []).append((e, named))
    return [(who, [e for e, _ in some]) for who, mine in by.items() for some in [mine if 3 * len(mine) >= 2 * len(told) else [m for m in mine if m[1]]] if len(some) > 2]


class _Line:
    """The chapters of one person. What is advised is tried on their rows: the next thing is said about what is left, and once somebody has followed
    all of it nothing is left to say."""

    def __init__(self, author, doc, who, chapters, about, still):
        self.free = [e for e in chapters if e not in still]
        self.rows, self.fields = {e: {**doc['events'][str(e)], 'npc': who} for e in chapters}, {e: {} for e in self.free}
        self.about = {**about, 'more': {**about['more'], **self.rows}}
        self.opening = {e: _opens(author, doc, e) for e in chapters}
        self.lessons = {e: _at_school(doc, self.rows[e], author._chain(doc, e)) for e in chapters}
        self.missed = ()
        self.missed = [e for e in self.free if _kind(self.rows[e]) in MEETS and self.brief(e) and self.open(e)[-1:] != [61] and not self.wider(e)]  # as they stand these have to become buttons

    def put(self, e, given):
        old = self.fields.setdefault(e, {})
        old.update(given, **({'add_condition': [*old.get('add_condition', []), *given['add_condition']]} if 'add_condition' in given else {}))
        self.rows[e] = self.about['more'][e] = _turned(self.rows[e], given)

    def open(self, e):
        found, rounds = craft.rounds(self.rows[e]), craft.data()['times']['rounds']
        return [r for r in found if not rounds[r][5]] or found if self.rows[e].get('mapId') in (2, 3) else found  # at school nobody is met in the holidays

    def brief(self, e):
        return len(self.open(e)) < (4 if self.open(e)[-1:] != [61] else 2)

    def wider(self, e, met=()):
        """The time that opens it for longer; `met`: chapters that are about to become meetings."""
        kinds = {**dict.fromkeys(self.missed, 101), **dict.fromkeys(met, 2)}
        return craft.wider(self.rows[e], {**self.about['more'], **{x: {**self.rows[x], 'type': n} for x, n in kinds.items()}}, self.opening[e], self.lessons[e])

    def bound(self, e):
        """Whether it can only happen at one time: the last round, a date in its conditions or in its first words."""
        return self.open(e)[-1:] in ([], [61]) or any(c[:2] in ([2, 0], [2, 1], [2, 11]) for c in craft.conditions(self.rows[e])) or bool(DAY.search(self.opening[e]))

    def held(self, e, behind):
        """What ties a chapter to one day, in its own words; `behind`: the button that comes next."""
        said = self.opening[e]
        words = [DAY.search(said), *(t and re.search(re.escape(t[0]), said) for _, t, _, _ in craft.dating(said)), OCCASION.search(said), *(re.search(g, said) for _, _, g, _ in craft.dating(said) if g)]
        return next((m[0] for m in words if m), f'排在{behind}之前' if behind else '时间只写了一两个回合')

    def turn(self, pressed, most):
        """The buttons that become meetings, up to `most`: what stays open for longer all of them, then what can be opened wider. {event: its time}"""
        long_, short = [e for e in pressed if not self.brief(e)], [e for e in pressed if self.brief(e) and not self.bound(e)]
        while True:
            some = short[:max(0, most - len(long_))]
            times = {e: self.wider(e, [*long_, *some]) for e in some}
            if all(times.values()):
                return {**dict.fromkeys(long_), **times}
            short = [e for e in short if times.get(e, True)]

    def settle(self):
        """Whatever else is wrong with the time of a chapter, the last one first: how long one may stay open hangs on the next."""
        for _ in range(4):
            before = json.dumps(self.fields)
            for e in reversed(self.free):
                more = _timing(self.rows[e], self.about, self.opening[e], self.lessons[e], quiet=_leave(self.rows[e], self.opening[e]))[2]
                if more:
                    self.put(e, more)
            if json.dumps(self.fields) == before:
                break


def _lent(author, doc, events, strangers, lit, whom, still, texts, title):
    """(person, chapters that are to be theirs, what is said) for a story about somebody that comes only when the player meets other people, else None. All 34 lines of three chapters and more
    of the original in which one person says most have chapters of their own. Whom it is about: the only one its title names, else whoever says most in two chapters of three, or is named
    most in `texts`, {event: what is to happen in it}, where nothing is written yet."""
    row, people = lambda e: doc['events'][str(e)], _people(doc)
    can = [w for w, p in people.items() if w > 0 and w not in strangers and p['names']]
    told = [e for e in events if _kind(row(e)) in (*MEETS, *PRESSED) and e not in lit]
    if len(told) < 3:
        return None
    share, by = {}, {e: int(craft.num(row(e).get('npc'))) or (_partner(author, doc, e) if whom is None else whom.get(e, 0)) for e in told}
    for e in told:
        said = [speaker_of(doc['talks'][str(t)]) for t in author._chain(doc, e)] if e not in (texts or {}) else ()
        share[e] = {w: n for w in can for n in [said.count(w) if said else max(texts[e].count(name) for name in people[w]['names']) if e in (texts or {}) else 0] if n}
    most = Counter(w for some in share.values() for w in some if some[w] == max(some.values())).most_common(2)
    named = [w for w in can if any(name in (title or '') for name in people[w]['names'])]
    lead = named[0] if len(named) == 1 else most[0][0] if most and most[0][1] != (most[1:] or [(0, 0)])[0][1] else 0
    mine = [e for e in told if share[e].get(lead) and (len(named) == 1 or share[e][lead] == max(share[e].values()))]
    if not lead or lead in by.values() or 3 * len(mine) < 2 * len(told):
        return None
    called, titled = lambda w: f'“{author._person_name(doc, w)}”', lambda e: f'“{row(e).get("title")}”'
    take = [e for e in mine if e not in still and share[e][lead] == max(share[e].values())] or [e for e in mine if e not in still]
    others = '、'.join(f'{called(w)} {n} 章' for w, n in Counter(w for w in by.values() if w).most_common(4))
    return lead, take, (f'这条剧情线讲的是{called(lead)}，{len(told)} 章却都由别人引出' + (f'（{others}）' if others else '') + f'，玩家与{called(lead)}社交时一章也不会出现。原版 34 条讲某个人物的剧情线都有由本人引出的章节。' +
                        (f'{"、".join(map(titled, take))}主要是{called(lead)}的戏，改由{called(lead)}引出。' if take else ''))


def _met(author, doc, events, whom=None, still=(), texts=None, title=''):
    """[(events, what, {event: fields of update_event})] for a story of three chapters and more with one person that only others bring up (_lent), or that is not met as the
    stories of the original are (_paced). Both are one finding: about how the chapters of somebody are met nothing is left to say once it has been followed."""
    import studio_plot
    lent = _lent(author, doc, events, _mod(author, doc)['strangers'], _lit(doc), whom, still, texts, title)
    if not lent:
        return _paced(author, doc, events, whom, still)
    who, take, what = lent
    rows, given = {}, {}
    for e in take:  # the 好感 a chapter asks for goes over to its new person
        row = doc['events'][str(e)]
        other, terms = row.get('npc'), [c for c in row.get('condition') or [] if isinstance(c, list)]
        asked = max(studio_plot.liked(row, other), studio_plot.liked(row, who))
        rows[str(e)] = {**row, 'npc': who, 'condition': [*[c for c in terms if not (studio_plot.favor(c) and c[2] in (other, who))], *[[7, 1, who, asked]] * bool(asked)]}
        given[e] = {'who': _name(author, doc, who), **({'favor': {str(_name(author, doc, other)): '无', str(_name(author, doc, who)): asked}} if studio_plot.liked(row, other) else {})}
    found = _paced(author, {**doc, 'events': {**doc['events'], **rows}}, events, whom, still)
    more = next((f for f in found if set(f[0]) & set(take)), ([], '', {}))
    fields = {e: {**given.get(e, {}), **more[2].get(e, {})} for e in dict.fromkeys([*take, *more[0]])}
    for e in [e for e in take if 'favor' in given[e] and 'favor' in more[2].get(e, {})]:
        fields[e]['favor'] = {**given[e]['favor'], str(given[e]['who']): more[2][e]['favor']}
    return [(list(fields), what + more[1], fields), *[f for f in found if f is not more]]


def _paced(author, doc, events, whom=None, still=()):
    """[(events, what, {event: fields of update_event})] for a story of three chapters and more with one person that mostly buttons bring up, or
    that never asks how well the two know each other: of 399 chapters of the ten main people 372 come when the player meets them, 314 of those
    ask for 好感. `still`: chapters that cannot be changed from here."""
    import studio_plot
    from studio_logic import WHEN
    owners, titles = studio_plot.homes(doc), lambda some: '、'.join(f'“{doc["events"][str(e)].get("title")}”' for e in some)
    about, apart, lit, out = _mod(author, doc, owners, events), studio_plot.rivals(doc, owners), _lit(doc), []
    for who, mine in _storylines(author, doc, events, whom, about['strangers'], lit):
        line, name = _Line(author, doc, who, mine, about, still), author._person_name(doc, who)
        pressed, strange = [e for e in mine if _kind(line.rows[e]) in PRESSED], not any(map(_asks, line.rows.values()))
        steps = []  # two endings, of which only one ever comes, are one chapter
        for e in mine:
            steps += [] if steps and all(apart(e, x) for x in steps[-1]) else [[]]
            steps[-1].append(e)
        met = sum(any(e not in pressed and e not in line.missed for e in step) for step in steps)
        turned = line.turn([e for e in pressed if e in line.free], -(-2 * len(steps) // 3) - met) if 2 * met < len(steps) else {}
        if not turned and not strange and 2 * met >= len(steps):
            continue
        for e, time in turned.items():
            line.put(e, {'when': '社交时', **({'who': name} if not craft.num(doc['events'][str(e)].get('npc')) else {}), **({'time': time} if time else {})})
        line.settle()
        # 好感: for whoever is met and does not ask for it yet, but for a first chapter that was meant to be one; and for a button or a call that anybody would get
        first = mine[0] if not strange and mine[0] not in pressed else None
        ask, known = {e: None for e in line.free if _kind(line.rows[e]) in MEETS and not _asks(line.rows[e]) and e != first}, {}
        told = [e for e in events if e in line.rows or studio_plot.liked(doc['events'][str(e)], who) or craft.num(doc['events'][str(e)].get('npc')) == who]
        for e in [e for e in told if e not in ask and e not in still]:
            row = line.rows.get(e) or doc['events'][str(e)]
            if not _asks(row):
                known.update({e: fix['favor'] for _, _, fix in craft.timed(row, lit='effect' if e in lit else False, **line.about) if fix and 'favor' in fix})
        favors = {**known, **studio_plot.risen(doc, told, who, {**ask, **known}, owners, line.rows, free=False, still=still)}  # to know each other is enough where there is no room for more
        for e, v in favors.items():
            line.rows.setdefault(e, doc['events'][str(e)])
            line.put(e, {'favor': v})
        fields = {}
        for e, given in line.fields.items():
            row = doc['events'][str(e)]
            if WHEN.get(given.get('when'), (None,))[0] == _kind(row):  # it stays what it was
                given.pop('when')
            if 'favor' in given and row.get('npc') != who and 'who' not in given:
                given['favor'] = {name: given['favor']}
            if given:
                fields[e] = {k: v or '无' if k == 'favor' else v for k, v in given.items()}
        stay, named = [e for e in pressed if _kind(line.rows[e]) in PRESSED], [e for e in fields if 'who' in fields[e]]
        met = sum(any(_kind(line.rows[e]) in MEETS for e in step) for step in steps)  # none of the 41 lines of the original has fewer than half, test_outline.Counted
        if not fields and 2 * met >= len(steps):
            continue
        count = f'{len(steps)} 章' + ('（只会发生其一的结局算一章）' if len(steps) < len(mine) else '')
        what = [f'“{name}”的 {count}里有 {sum(all(e in pressed for e in step) for step in steps)} 章由按钮引出，不看关系，会一章接一章地强制播放。原版十位主要人物的 399 章中有 372 章在社交时发生，由玩家找到此人才开始' if turned or 2 * met < len(steps) else
                f'“{name}”的 {count}都没有好感要求，关系没到也会演下去。原版 372 个社交剧情中 314 个写了好感要求', *[f'应改的有：{titles(fields)}'] * bool(fields)]
        once = [e for e in fields if WHEN.get(fields[e].get('when'), (0,))[0] in PRESSED]
        what += [f'{titles(named)}没有写人物，主要是“{name}”的戏，一并写明'] * bool(named) + ['只开放一两个回合的一并放宽时间'] * any('time' in given for given in fields.values())
        what += [f'{titles(once)}只能发生在那一两个回合，改用按钮'] * bool(once) + ['地点在学校的排除寒暑假'] * any([2, 8, -1] in given.get('add_condition', ()) for given in fields.values())
        what += [f'{titles(stay)}保留按钮，原版的按钮留给只能发生在那时的一章'] * bool(turned and stay and 2 * met >= len(steps)) + ['好感取多数玩家当时能达到的数，后一章比前一章高'] * bool(favors)
        if 2 * met < len(steps):
            why = '、'.join(f'“{doc["events"][str(e)].get("title")}”（{line.held(e, titles(stay[n + 1:n + 2]))}）' for n, e in enumerate(stay))
            what += [f'{"这样改后" if fields else ""}由玩家找到此人才开始的只有 {met} 章，不到一半，其余的系在某一天：{why}。至少再有 {-(-len(steps) // 2) - met} 章不写在那一天：从两人当时正在做的事写起，那一天只作为过去的事在对话里提到，when 写“社交时”，time 只写最早的年级，一直开到毕业']
        out.append((list(fields), '。'.join(what) + '。', fields))
    return out


def _when(author, doc, event, still=(), line=()):
    """[(how bad, what, {event: fields of update_event} or nothing)] about when one event comes, `line` being its storyline. What a call can put
    right is one finding with one call. Its 好感 is weighed together with that of every chapter before and behind it, each as it will be when the
    advice about it has been followed, so that two findings never name two numbers for one chapter; all but `still` may have to give way."""
    import studio_plot
    brief = lambda r: _kind(r) in MEETS and len(craft.rounds(r)) < 4 and craft.rounds(r)[-1:] != [61]
    row, owners, lit = doc['events'][str(event)], studio_plot.homes(doc), _lit(doc)
    about = _mod(author, doc, owners, line if brief(row) else ())

    def fit(e):
        """([(how bad, what) without a call], [(how bad, what) its fields put right], the fields, its row then, [(how bad, what, 好感)] about the number it asks for)"""
        r, begins = about['more'][e], _opens(author, doc, e)
        more = {**about, 'lit': 'effect' if e in lit else 'action' if not _kind(r) and not craft.conditions(r) else False, 'opening': begins, 'lessons': _at_school(doc, r, author._chain(doc, e))}
        words, told, fields = _timing(r, about, begins, more['lessons'], more['lit'], quiet=_leave(r, begins))
        then = _turned(r, fields)
        return words, told, fields, then, [(bad, what, fix['favor']) for bad, what, fix in craft.timed(then, **more) if fix and 'favor' in fix]

    def settle(events):
        """These chapters and whatever waits for them as they will be, the last one first: how long one may stay open hangs on the next, and one that
        can only be missed will be opened wider or become a button. {event: 好感 it does not ask for yet}"""
        rows, after, lacks = about['more'], {}, {}
        for x, waits in rows['waits'].items():
            for e in waits:
                after.setdefault(e, []).append(x)
        for e in studio_plot.ordered(events, lambda e: after.get(e, ())):
            if e in rows and e not in still and (brief(rows[e]) or e in line or _asks(rows[e])):
                *_, rows[e], asked = fit(e)
                lacks.update({e: v for _, _, v in asked if not _asks(rows[e])})
        return lacks
    if brief(row):
        settle([x for x, waits in about['more']['waits'].items() if event in waits])
    (words, told, fields, _, asked), who = fit(event), int(craft.num(row.get('npc')))
    told += [(bad, what) for bad, what, _ in asked]
    low = [(what, w) for what, w in studio_plot.lower(doc, event, lambda w: author._person_name(doc, w), owners) if not asked or w != who]
    told += [(2, what) for what, _ in low]
    every = {event: dict(fields)}
    if asked or low:
        about = _mod(author, doc, owners, line)
        around = studio_plot.connected([event], about['more']['waits'])
        lacks = settle(sorted(around))
        for person in dict.fromkeys([*[who] * bool(asked), *(w for _, w in low)]):
            ask = {e: v for e, v in lacks.items() if about['more'][e].get('npc') == person}
            favors, name = studio_plot.risen(doc, [event], person, ask, owners, {e: about['more'][e] for e in around}, still=still), author._person_name(doc, person)
            for e, given in studio_plot.asked_for(doc, favors, person, name).items():
                every.setdefault(e, {}).update(given if 'favor' not in every.get(e, {}) else {'favor': {**every[e]['favor'], **given['favor']}} if isinstance(every[e]['favor'], dict) and isinstance(given['favor'], dict) else {})
    every = {e: given for e, given in every.items() if given}
    if not every:
        return [(*w, None) for w in told + words]
    others = '、'.join(f'“{doc["events"][str(e)].get("title")}”' for e in every if e != event)
    return [(max(bad for bad, _ in told), '。'.join([*(what for _, what in told), *[f'{others}随之调整，后一章不低于前一章'] * bool(others)]), every), *((*w, None) for w in words)]


def _calls(fields):
    return '；'.join(mod_advice.call('update_event', event=e, **given) for e, given in fields.items())


def _courted(author, doc, events, title=''):
    """[(events, problem, the calls)]: `_met` in the words of the tools. `title`: the name of the storyline."""
    return [(some, what, _calls(fields) or ('改写其中几章，让本人出场，再用 update_event 的 who 改为由本人引出。' if '由别人引出' in what else '改写开头几句，去掉那一天的字眼，再用 update_event 写 when="社交时" 与 time。')) for some, what, fields in _met(author, doc, events, title=title)]


SMS = re.compile('(?:发来|收到|发了|传来|回了?)[^，。]{0,6}(?:短信|消息|信息)|短信|手机[^，。]{0,6}(?:震|响|亮|弹)')
POST = re.compile('(?:空间|动态|说说|日志)[^，。]{0,8}(?:发|更新|写|留言|评论)|(?:发|更新|写)了?[^，。]{0,8}(?:动态|说说|日志)')
FOREVER = re.compile('再也没有?(?:见|碰|遇|看见|看到)|(?:搬|转)(?:走|学|去)了|从此[^，。]{0,6}(?:没有?|不)再?(?:见|出现)')


def _narrated(author, pid, doc, events):
    """[(the event that only tells it, what could really happen, and how)]: a text message, a post; (0, …) somebody who goes for good."""
    import studio_plot
    out, project, owners = [], author.store.project(pid), studio_plot.homes(doc)
    waits = {table: json.dumps([v for r in author.store.editing_rows(project, table).values() if isinstance(r, dict) for v in r.values() if isinstance(v, list)]) for table in ('PhoneMsgCfg', 'KZoneContentCfg')}
    title = lambda e: doc['events'][str(e)].get('title') or str(e)
    named = lambda e: title(e) if str(e) in doc['events'] and sum(r.get('title') == title(e) for r in doc['events'].values()) == 1 else e
    for e in events:
        row = doc['events'][str(e)]
        chain = author._chain(doc, e)
        told, said = [craft.words(doc['talks'][str(t)]) for t in chain if speaker_of(doc['talks'][str(t)]) == NARRATOR], [speaker_of(doc['talks'][str(t)]) for t in chain]
        text, who = '。'.join(told), next((w for w in [int(craft.num(row.get('npc'))), *said] if w > 0), 0)
        first = studio_plot.direct(doc, e, owners)
        there = lambda table: any(str(x) in waits[table] for x in [e, *first, *(k for k in doc['events'] if e in studio_plot.direct(doc, int(k), owners))])  # one that hangs on this event, on the one before or on the next
        after = named(next((x for x in first if str(x) in doc['events']), e))
        if int(craft.num(row.get('type'))) not in (70, 71) and who and who in said and SMS.search(text) and not there('PhoneMsgCfg'):
            out.append((e, f'“{title(e)}”把短信写成了对话，玩家的手机里不会收到，也不能在手机上回复。写成真正的短信：save_messages {json.dumps({"sender": author._person_name(doc, who), "condition": [[3, 1, after]], "messages": ["……", {"replies": [{"text": "……", "then": ["……"]}]}]}, ensure_ascii=False)}；只在剧情里看一眼手机的不必改。'))
        if who and POST.search(text) and not there('KZoneContentCfg'):
            out.append((e, f'“{title(e)}”用旁白转述企鹅动态，玩家在空间里看不到，也不能评论。写成真正的动态：save_post {json.dumps({"by": author._person_name(doc, who), "text": "……", "comments": [{"by": "……", "text": "……"}, {"by": "主角", "text": "……", "replies": []}], "condition": [[3, 1, after]]}, ensure_ascii=False)}；只是顺口提到的不必改。'))
        gone = next((t for t in chain if FOREVER.search(craft.words(doc['talks'][str(t)]))), None)
        if gone and who and not any(x[0] == 20 and x[1] in (-520, -521, -522, -523) for t in chain for r in (doc['talks'][str(t)], *[(doc.get('options') or {}).get(str(o)) or {} for o in ids(doc['talks'][str(t)].get('option'))]) for x in craft.rows(r, 'effect')):
            out.append((0, f'“{title(e)}”写到以后见不到“{author._person_name(doc, who)}”，此人仍会留在地图上，社交与后面的剧情照常。要真的离开：{mod_advice.call("edit_line", talk_id=gone, effect=[[20, -521, who]])}（离开地图；回来写 [20, 521, 人物]）。'))
    return out


def _room(author, doc, event):
    """Where a chapter that is over too soon can take another scene, by the numbers add_lines asks for."""
    chain, talks, options = author._chain(doc, event), doc['talks'], doc.get('options') or {}
    asks = next((t for t in chain if len(ids(talks[str(t)].get('option'))) > 1), None)
    if asks is None:
        return f'开场之后 after={chain[min(1, len(chain) - 1)]}，中段 after={chain[len(chain) // 2]}，结尾之前 before={chain[-1]}'
    ways = [(o, set(author._walk(doc, ids((options.get(str(o)) or {}).get('talkId'))))) for o in ids(talks[str(asks)].get('option'))[:4]]
    met = set.intersection(*[w for _, w in ways]) if all(w for _, w in ways) else set()
    out = [f'开场之后 after={chain[1]}'] if chain.index(asks) > 1 else []
    out.append(f'选项之前 before={asks}')
    for o, way in ways:
        own = [t for t in chain if t in way - met]
        if own:
            out.append(f'“{str((options.get(str(o)) or {}).get("content") or "")[:10]}”之后 after={own[-1]}')
    return '，'.join(out + ([f'结尾之前 before={chain[-1]}'] if chain[-1] in met else []))


STAGED = ('人物主线', '人物支线', '恋爱剧情', '表白', '学校与家庭大事', '路人', '节日', '新闻')


def unfinished(author, pid, doc, events, storyline=None, added=(), left=None, stumbles=None):
    """{'unfinished': […], 'next': …}: what events that have just been written still lack before anybody should play them, the first thing first, each with
    the call that does it: somebody who has read “saved” takes the work for done. `added`: only these lines are new. `left` and `stumbles`: what
    studio_finish has not put right by itself, by event; for these events nothing is said about the staging that is there now."""
    import studio_outline
    title = lambda e: f'“{doc["events"][str(e)].get("title")}”'
    several = lambda some: '、'.join(map(title, some[:6])) + (f' 等 {len(some)} 个事件' if len(some) > 6 else '')
    out, stubs, short, bare, still, wrong, texts, lacks, whole = [], {}, [], [], [], [], [], set(), True
    told, laid = _narrated(author, pid, doc, events), left or {}
    planned = {studio_outline.written(doc, c) for r in studio_outline.rows(author, pid).values() for c in r['events']}
    for e in events:
        row, chain = doc['events'][str(e)], author._chain(doc, e)
        if not chain or len(chain) < 12 and e in [x for x, _ in told]:  # nothing but a message somebody has written as a dialogue; a chapter in which one arrives is a chapter
            continue
        about = _about(author, pid, doc, row, e)
        walked = craft.walk(row, doc['talks'], doc.get('options') or {}, _backgrounds(doc), about['sex'] or 0)
        for f in craft.shaped(row, walked, kind=about['kind'], stage=about['stage'], new=True, story=e in planned) if not getattr(author, 'enough', False) else ():
            if f['check'] == '篇幅偏短':
                least, usual, wanted = re.match('一次看到 (\\d+) 句，(.*?不少于 (\\d+) 句.*)$', f['problem']).groups()
                if len(chain) < SHORT:  # not a chapter yet: all places at once
                    stubs.setdefault(usual, []).append((e, int(least), int(wanted)))
                elif lack := _too_short(author, pid, doc, e, int(least)):
                    short.append((e, lack))
        led, count = _led(doc, e), craft.busy(walked)
        if added:
            if e not in laid and about['kind'] in STAGED and not any(a[1] in (*craft.LEAVE, *craft.SORTS['表情'], *craft.SORTS['动作']) for t in added for a in acts(doc['talks'][str(t)])):
                still.append((e, len(added), None))
            continue
        if craft.brings(row, about['kind']) and not led and not craft.num(doc['talks'][str(chain[0])].get('bg')):
            bare.append(e)
        faces = _faceless(author, pid, doc, e, about, walked) if about['kind'] in STAGED and count[0] >= 5 else None
        none = [w for w, lack in (('表情', faces and faces[2]), ('动作', not count[1]['动作'])) if lack]
        if about['kind'] in STAGED and count[0] >= (5 if len(none) > 1 else 20) and none and (e not in laid or '表情' in none):  # of 464 long chapters in the original 12 have no movement at all
            still.append((e, count[0], faces))
            lacks |= set(none)
            whole &= len(none) > 1
        if e not in [x for x, _ in short]:  # a text that still grows is not gone over yet
            texts += [f'文字：{title(e)}{say} {how}' for say, how in _prose(author, doc, e, fresh=True)]
            texts += _silent(author, pid, doc, e, about, chain)
        for f in _held(author, pid, doc, e, set(), events)[0]:
            if ('触发设置' in f['where'] or '开头写着' in f['problem'] or '下一回合才出现' in f['problem'] or '原样显示' in f['problem']) and f['weight'] > 4:
                wrong.append((e, f"{f['where']}：{f['problem']} 修复：{f['fix']}"))
    shelf = next((f for f in author._side(pid, 'EventFolderCfg').values() if events[0] in ids(f.get('events'))), {})  # chapters are often written two at a time; how they are met shows in all of them
    line = [e for e in ids(shelf.get('events')) if str(e) in doc['events'] and author._own(doc, 'events', e)]
    courted = [] if added else [c for c in _courted(author, doc, *((line, shelf.get('name') or '') if set(events) <= set(line) else (events,))) if c[0]]  # what only another plot can mend is said about the outline and by review_event
    settled = {e for some, _, _ in courted for e in some}
    out += [f'{what} 修复：{fix}' for _, what, fix in courted] + [text for e, text in wrong if e not in settled or '开头写着' in text]
    out += [] if added else _unasked(author, pid, doc, events)
    for usual, some in stubs.items():
        out.append(f'篇幅：{usual}' + '；'.join(f'{title(e)}一次只看到 {n} 句，还差约 {wanted - n} 句，可补写处：{_room(author, doc, e)}' for e, n, wanted in some[:6]) + (f'；另有 {len(some) - 6} 个事件' if len(some) > 6 else '') +
                   '。作者没有限定篇幅时，用 add_lines（event，after 或 before，script）逐处补写起因、中段的转折、选择之后的反应与收尾，每处 8 至 15 句。')
    if short:
        out.append(short[0][1] + (f' 其余偏短的写完这一章再补：{several([e for e, _ in short[1:]])}。' if len(short) > 1 else ''))
    out += [text for _, text in told]
    out += [f'试播{title(e)}时发现：{"；".join(some[:3])}。' for e, told_ in (stumbles or {}).items() if (some := [p.rstrip('。') for p in told_ if '没有切换表情' not in p])]
    if still:
        out.append(f'表情：{title(still[0][0])}{still[0][2][0]} 填写情绪：{still[0][2][1]}' + (f' 之后同样补上{several([e for e, *_ in still[1:]])}。' if still[1:] else '') if still[0][0] in laid else
                   f'演出：{several([e for e, *_ in still])}{"新写" if added else ""}的 {sum(n for _, n, _ in still)} 句没有一处{"表情或动作" if added or whole else "动作，人物一直站着不动" if lacks == {"动作"} else "换过表情" if lacks == {"表情"} else "动作，或没有换过表情"}。台词定稿后逐句判断情绪，' +
                   f'{mod_advice.call("suggest_staging", event=[e for e, *_ in still] if len(still) > 1 else still[0][0], feelings={"句编号": "情绪"}, apply=True)}，退场、动作与缺少的开场背景一并写入。')
    out += texts[:1]
    bare = [e for e in bare if e not in [x for x, *_ in still] or e in laid]
    if bare:
        found = {e: _opening(doc, doc['events'][str(e)], author._chain(doc, e)) for e in bare}
        out.append(f'背景：{several(bare)}的第一句没有背景，会停在触发前的画面。' + '；'.join(mod_advice.call('edit_line', talk_id=author._chain(doc, e)[0], background=b[0][0] if b else '地点') + (f'（{b[0][1]}）' if b else '') for e, b in list(found.items())[:6]) + '。')
    said = ' '.join(out)
    out += [f"{f['where']}：{f['problem']} 修复：{f['fix']}" for some in laid.values() for f in some if '触发设置' not in f['where'] and f['problem'][:24] not in said and not any(w in f['problem'] for w in ('一次看到 ', '改变表情', '换过一次表情', '句带动作', '没有一处动作', '没有背景音乐'))][:3]
    review = mod_advice.call('review_event', **({'storyline': storyline} if storyline and len(events) > 1 else {'event': events[0]}))
    if not out:
        return {'next': f'用 {review} 通读全文。'} if laid else {}
    call = re.search(r'(?:edit_line|add_lines|set_options|update_event|suggest_staging|score_event|batch_edit|save_messages|save_post) (?=\{)', out[0])
    first = call and call[0] + out[0][call.end():call.end() + json.JSONDecoder().raw_decode(out[0][call.end():])[1]]
    return {'unfinished': out, 'next': '已保存，以上几项完成后才算写好。先做第 1 项' + (f'：{first}' if first and len(first) < 240 else '') + f'。其余依次做完，再用 {review} 核对并通读全文。'}


SHORT = 8  # lines under which an event is only a sketch of one: nothing is staged by itself there


def _too_short(author, pid, doc, event, seen):
    """What a chapter that is over too soon takes, and the one place where it would do most; None when it is as long as it is wanted."""
    import studio_chapter
    import studio_outline
    outline, chapter = next(((r, c) for r in studio_outline.rows(author, pid).values() for c in r['events'] if studio_outline.written(doc, c) == event), ({}, {}))
    size = studio_chapter.length(author, pid, outline, chapter, doc['events'][str(event)])
    if seen >= size['least']:
        return None
    place = next(iter(studio_chapter.places(author, pid, doc, event)), None)
    where = {k: place[k] for k in ('after', 'before') if k in place} if place else {}
    return f'篇幅：“{doc["events"][str(event)].get("title")}”一次能看到 {seen} 句，还差 {size["least"] - seen} 句以上，写到 {size["low"]} 至 {size["high"]} 句最好。' + (place['say'] if place else '') + mod_advice.call('add_lines', event=event, **where, script='……')


def _unasked(author, pid, doc, events):
    """The choices an outline has written down for a chapter and nobody finds in it."""
    import studio_outline
    out, same = [], lambda text: re.sub(r'\W', '', str(text or ''))
    for row in studio_outline.rows(author, pid).values():
        for c in row['events']:
            event = studio_outline.written(doc, c)
            if event not in events or not c.get('choices'):
                continue
            chain = author._chain(doc, event)
            there = {same(craft.words((doc['options'].get(str(o)) or {}))): t for t in chain for o in ids(doc['talks'][str(t)].get('option'))}
            lost = [o for o in c['choices'] if o.get('text') and same(o['text']) not in there]
            if not lost or not chain:
                continue
            asks = next((t for t in chain if len([o for o in ids(doc['talks'][str(t)].get('option')) if str(o) in doc['options']]) > 1), None)
            asks = asks or next((t for t in chain[len(chain) // 2:] if craft.words(doc['talks'][str(t)])[-1:] in ('？', '?') and speaker_of(doc['talks'][str(t)]) > 0), chain[-2:][0])
            out.append(f'选项：大纲写明的{"、".join("“" + o["text"] + "”" for o in lost)}还没有写进“{doc["events"][str(event)].get("title")}”。放在问出这件事的一句之后：' +
                       mod_advice.call('set_options', talk_id=asks, options=[{**({'key': o['key']} if o.get('key') else {}), 'text': o['text'], 'lines': '……'} for o in lost]))
    return out


def _prose(author, doc, event, fresh=False):
    """[(what sets the text of an event off from the original, how to write it instead and the call that takes the new sentences)], one or none. `fresh`: a model
    has just written it."""
    import studio_chapter
    rows, numbers = studio_chapter.heard(author, doc, event)
    if len(numbers) < SHORT or fresh and getattr(author, 'enough', False):
        return []
    found = studio_chapter.prose(rows, fresh=fresh)
    found = found[:2 if fresh else 3] if len(found) > 1 or not fresh or any(f['sign'] in ('玩家称呼', '旁白比例') for f in found) else []  # one alone is so in every other chapter of the original
    there = lambda some: [numbers[n] for n in some if str(numbers[n]) in doc['talks']]
    speak = there(next((f['rows'][:5] for f in found if f['sign'] == '旁白比例'), ()))  # another one says it: that is more than other words
    flat, words = dict.fromkeys(t for f in found if f['sign'] != '旁白比例' for t in there(f['rows'][:5]) if t not in speak), lambda t: str(doc['talks'][str(t)].get('content') or '')
    every = [words(t) for t in author._chain(doc, event)]
    said = {words(t): '……' for t in flat if every.count(words(t)) < 2}  # a “好。” that two people say must not become the same new sentence twice
    several = lambda key: ' '.join(f'{sign}{f[key]}' for sign, f in zip('①②③', found)) if len(found) > 1 else found[0][key]
    calls = [mod_advice.call('edit_line', talk_id=t, speaker='……', text='……') for t in speak] + [mod_advice.call('edit_line', talk_id=t, text='……') for t in flat if words(t) not in said] + ([mod_advice.call('batch_edit', mod=(doc.get('project') or {}).get('name') or doc['project']['id'], events=[event], replace=said, apply=True)] if said else [])
    return [(several('say'), several('how') + ' 一次改好这几句：' + '；'.join(calls))] if calls else []


def _silent(author, pid, doc, event, about, chain):
    """Where the original would have music and nobody has said what the mood is. Everywhere else it leaves the music to chance."""
    row, talks = doc['events'][str(event)], doc['talks']
    if about['kind'] not in (scoring.LOVE, scoring.CONFESS) and not any(int(craft.num((talks[str(t)].get('screenEffect') or [0])[0])) == 4015 for t in chain):
        return []
    if len(chain) < 12 or author._starts(pid, doc, chain, scoring.graph(talks, doc.get('options') or {}, chain)):
        return []
    begins = [t for n, t in enumerate(chain) if not n or craft.num(talks[str(t)].get('bg')) not in (0, -2)][:4]
    return [f'配乐：原版的{about["kind"]}八成有背景音乐，“{row.get("title")}”没有。按气氛填写每一段：' + mod_advice.call('score_event', event=event, beats=[{'from': t, 'mood': '……', 'scene': '……', 'strength': 3} for t in begins])]


def _faceless(author, pid, doc, event, about, walked):
    """(what is missing, the call that puts it right, whether the original would hardly ever do without) for an event in which nobody changes a face, with the
    lines on which the original most likely would. None when somebody does, when nobody has a second picture and when the words ask for none. Of the events of
    twenty lines and more 275 of the 285 in the middle and high school with one of the main people in them change one, and 243 of the 427 others."""
    cast = {w for n in walked for w in (*n.who, *n.did['on'])}
    can = _changing(author, doc, about, cast)
    if not can or any(int(a[1]) == 3000 and int(a[0]) in can for n in walked for a in acts(n.row)):
        return None
    lines = sorted(suggest(author, pid, event=event).get('ask') or [], key=lambda a: a['talk_id'])[:6]
    if not lines:
        return None
    usual, others = about['stage'] in ('初中', '高中') and can != [0], [w for w in cast if w > 0 and w not in can]
    return (f'{craft.busy(walked)[0]} 句没有换过一次表情，原版这样的剧情{"几乎都" if usual else "六成"}换过。能换表情的{"只有" if others else "是"}{"、".join(_name(author, doc, w) for w in can)}' + '，其余人物只有一张立绘' * bool(others) + f'。这几句最可能变：{"；".join(f"{a["talk_id"]} {a["who"]}“{a["text"][:18]}”" for a in lines)}。',
            mod_advice.call('suggest_staging', event=event, feelings={str(a['talk_id']): '……' if a['who'] == _name(author, doc, speaker_of(doc['talks'][str(a['talk_id'])])) else {a['who']: '……'} for a in lines}, apply=True), usual)


def _together(doc, events, author):
    """Chapters of one person that may be drawn in either order."""
    import studio_plot
    out, apart, rows = [], studio_plot.rivals(doc), [(e, doc['events'][str(e)]) for e in events if int(craft.num(doc['events'][str(e)].get('type'))) == 2]
    liked = lambda r: next((craft.num(c[3]) for c in craft.conditions(r) if len(c) > 3 and c[:2] == [7, 1] and c[2] == r.get('npc')), 0)
    for n, (a, ra) in enumerate(rows):
        for b, rb in rows[n + 1:]:
            if ra.get('npc') != rb.get('npc') or a in studio_plot.behind(doc, b) or b in studio_plot.behind(doc, a) or apart(a, b):
                continue
            shut = any(c[:2] == [3, -1] and x in c[2:] for r, x in ((ra, b), (rb, a)) for c in craft.conditions(r))
            if shut or not set(craft.rounds(ra)) & set(craft.rounds(rb)):
                continue
            if liked(rb) and liked(rb) + 5 <= liked(ra):  # the chapters stand in the order of the storyline
                out.append({'where': f'“{ra.get("title")}”与“{rb.get("title")}”', 'problem': f'“{rb.get("title")}”排在后面，好感却只要求 {liked(rb):g}，低于前一章的 {liked(ra):g}，也没有要求先看过它，多半会先出现。', 'fix': mod_advice.call('update_event', event=b, after=a), 'weight': 6})
            elif abs(liked(ra) - liked(rb)) < 5:
                out.append({'where': f'“{ra.get("title")}”与“{rb.get("title")}”', 'problem': '两章同时满足条件，游戏随机抽取，先后不定。', 'fix': '有先后时：' + mod_advice.call('update_event', event=b, after=a) + '；二选一时写 exclude。', 'weight': 2})
    return out[:6]
