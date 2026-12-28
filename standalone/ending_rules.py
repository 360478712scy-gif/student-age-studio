"""Where the game shows an ending part (EndingData.GetNextPart, SelectJob and the ending view's jumps).

After a part the game shows part id+1 when that row's stage is 0 or the current stage and its conditions pass
(otherwise it tries id+2, id+3 ... while the ids stay consecutive). When no consecutive part follows, a part with
a nonzero type continues with another unshown part of the same type and stage (the game's own stories use type 1); any other part moves on to the next stage,
where the first matching part in table order is shown, original parts before mod parts. Stages run
2 → 3 → 4 → 45 → 5 → 6 → 7 → 8. Stage 1 starts from the job result, and the game also jumps straight to the
parts named by an ending option (EndingOptionCfg.part) or a blind-date profile (EndingDatingCfg.jump). A part with
options has no way on but these: the part with the next number is not shown after it.
"""

import json

STAGES = {2: '大学阶段与职业选择', 3: '婚姻阶段', 4: '职业故事中段', 45: '三十岁催婚', 5: '35 岁之后',
          6: '职业故事后段', 7: '阶段 7', 8: '人生尾声'}
STAGE_ORDER = '2、3、4、45、5、6、7、8'


def _int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _row(rows, ident):
    row = rows.get(str(ident))
    return row if isinstance(row, dict) else None


def jump_targets(options=None, dating=None, jobs=None):
    """Parts the game opens directly: ending options, blind-date profiles and job results."""
    found = set()
    for row in (options or {}).values():
        if isinstance(row, dict):
            found.update((_int(row.get('part')), _int(row.get('part2'))))  # the second one when the condition of the option does not hold
    for row in (dating or {}).values():
        if isinstance(row, dict):
            found.add(_int(row.get('jump')))
    for row in (jobs or {}).values():
        for result in (row.get('result') or []) if isinstance(row, dict) else []:
            if isinstance(result, list) and len(result) > 1:
                found.add(_int(result[1]))
    return found - {0}


def _heads(rows, targets):
    """Maps a part id to the first part of the consecutive run the game plays it in."""
    memo = {}

    def head(ident):
        path, current = [], ident
        while current not in memo:
            if current in targets or not (before := _row(rows, current - 1)) or before.get('options'):
                memo[current] = current
                break
            path.append(current)
            current -= 1
        start = memo[current]
        for part in reversed(path):
            step, stage = _int(_row(rows, part).get('step')), _int(_row(rows, start).get('step'))
            if step and stage and step != stage:
                start = part
            memo[part] = start
        return memo[ident]
    return head


def _asks(cond, code):
    """The numbers behind [200, code, …] in a condition, one set per row."""
    return [{_int(v) for v in c[2:]} for c in cond or [] if isinstance(c, list) and len(c) > 2 and c[0] == 200 and c[1] == code]


def crossed(rows, options, others=()):
    """{part: (whose content it is, after whose parts it is played as well, the condition that keeps it apart)}. The game goes on with
    the next number, whichever choice led there: unless they ask for their own option, as those of the original do ([200, 7, option]),
    the parts of one option run into those of the next. `others` are more groups of parts of which only one is ever chosen, as
    {first part: its name}: the results of a job, the people of the blind dates."""
    out = {}

    def stage_of(ident):
        while (row := _row(rows, ident)) and not _int(row.get('step')):
            ident -= 1
        return _int((row or {}).get('step'))

    def walk(leads, stage):
        for start, by in leads.items():
            mine, seen, n = {option for option, _ in by}, {start}, start
            while (row := _row(rows, n + 1)) and _int(row.get('step')) in (0, stage or _int(_row(rows, start).get('step'))):
                n, cond = n + 1, row.get('cond')
                if any(not ids & mine for ids in _asks(cond, 7)) or any(ids & seen for ids in _asks(cond, -5)) or any(not ids & seen for ids in _asks(cond, 5)):
                    continue  # belongs to another way and is left out on this one
                if n in leads and not leads[n] & by:
                    whose = {option for option, _ in leads[n]}
                    keep = [200, -5, start] if None in whose or whose & mine else [200, 7, *sorted(whose)]
                    for m in range(n, n + 200):  # what follows it without a word of its own goes with it
                        found = _row(rows, m)
                        if not found or m > n and (m in leads or _int(found.get('step')) or _asks(found.get('cond'), 7) or _asks(found.get('cond'), 5)):
                            break
                        out.setdefault(m, ('、'.join(sorted(text for _, text in leads[n])), set(), keep))[1].update(text for _, text in by)
                        if found.get('options'):
                            break
                    break
                seen.add(n)
                if row.get('options'):
                    break
    for key, row in rows.items():
        leads = {}
        for option in row['options'] if isinstance(row, dict) and isinstance(row.get('options'), list) else ():
            found = _row(options, _int(option)) or {}
            for part, way in ((found.get('part'), ''), (found.get('part2') if found.get('cond') else 0, '（判定未通过）')):
                if _row(rows, _int(part)):
                    leads.setdefault(_int(part), set()).add((_int(option), f'“{str(found.get("txt") or option)[:16]}”{way}'))
        if len(leads) > 1:
            walk(leads, stage_of(_int(key)))
    for group in others:
        walk({part: {(None, f'“{name}”')} for part, name in group.items() if _row(rows, part)}, 0)
    return out


def problems(local_ids, rows, targets=(), originals=(), places=None, options=None, others=()):
    """Notes on this mod's ending parts. `rows` holds every part the game loads (original and this mod),
    `targets` the parts opened directly (jump_targets) and `originals` the ids of the game's own parts. Each note
    is {'id', 'problem'} plus 'fix', the field values that solve it, when there is a sure fix. `places`, when
    given, receives a description of when each part without a blocking problem plays; `options` and `others` as in `crossed`."""
    targets = set(targets)
    originals = {_int(v) for v in originals}
    local = {_int(v) for v in local_ids}
    head = _heads(rows, targets)
    # Stages whose original first parts are type 1 keep going to the other type-1 parts; the rest stop at the
    # first matching part, which is an original one whenever it matches.
    other_heads = [row for key, row in rows.items() if isinstance(row, dict) and (_int(key) not in local or _int(key) in originals) and _int(row.get('step'))
                   and head(_int(key)) == _int(key)]
    chained = {_int(row.get('step')) for row in other_heads if _int(row.get('type')) == 1}
    crowded = {_int(row.get('step')) for row in other_heads} - chained

    def blocked(start):
        """Why the first part of a run never appears, or None."""
        stage = _int(_row(rows, start).get('step'))
        if start in targets:
            return None
        if stage == 0 and _row(rows, start - 1):
            return f'上一段 {start - 1} 带有选项，选择后进入选项对应的段落，这段不会出现。请将它设为其中一个选项的跳转段落，或选择所在的阶段。'
        if stage == 0:
            return f'阶段为 0（接在上一段后面），但没有编号为 {start - 1} 的上一段，游戏里不会出现。请在「阶段」里选择这段结局所在的阶段；如果它是某段结局的后续，编号要是上一段编号 +1（选中上一段后点「接续下一段」即可新建）。'
        if stage == 1:
            return '阶段 1 是毕业后职业故事的开头，只由职业结果决定，这段不会被选中。请选择其他阶段。'
        if stage not in STAGES:
            return f'阶段 {stage} 不在游戏的结局流程中（{STAGE_ORDER}），这段不会出现。'
        if stage in chained and _int(_row(rows, start).get('type')) != 1:
            return 'type'
        return None

    def by_option(key):
        """A part that waits for a choice made in its ending while no option opens it: the option asks, and leads to one of two parts."""
        cond = [c for c in _row(rows, key).get('cond') or [] if isinstance(c, list)]
        chosen, rest = next((_int(c[2]) for c in cond if c[:2] == [200, 7] and len(c) == 3), 0), [c for c in cond if c[:2] != [200, 7]]
        option = (options or {}).get(str(chosen))
        if not isinstance(option, dict):
            return None
        name, other = f'选项“{option.get("txt") or chosen}”', _int(option.get('part'))
        call = lambda **tables: 'save_records ' + json.dumps({'set': tables}, ensure_ascii=False)
        if not other or not _row(rows, other):
            return f'只在选了{name}后出现，而该选项没有跳到这一段，不会出现。', call(EndingOptionCfg={str(chosen): {'part': key}})
        asks = [c for c in _row(rows, other).get('cond') or [] if isinstance(c, list) and c[:2] != [200, 7]]
        if _int(option.get('part2')) or option.get('cond') or not (rest or asks):
            return f'只在选了{name}后出现，而该选项跳到“{_row(rows, other).get("title") or other}”，不会轮到这一段。', f'接着那一段播放时，新建时写 after={other}；按条件二选一时，在选项 {chosen} 上写 cond 与 part2={key}。'
        put = {'cond': asks, 'part': other, 'part2': key} if asks else {'cond': rest, 'part': key, 'part2': other}
        return f'只在选了{name}后出现，而该选项跳到“{_row(rows, other).get("title") or other}”，不会轮到这一段。选择后按条件分成两段时，条件写在选项上：满足时播放“跳转段落”，不满足时播放“不满足时的段落”，两段自身不写条件。', call(
            EndingOptionCfg={str(chosen): put}, EndingPartCfg={str(other): {'cond': []}, str(key): {'cond': []}})

    found = []
    for key in sorted(local):
        row = _row(rows, key)
        if row is None:
            continue
        start = head(key)
        stage, kind, reason = _int(_row(rows, start).get('step')), _int(row.get('type')), blocked(start)
        if places is not None and not reason:
            places[key] = (f'接在段落 {key - 1} 后面（编号 +1）：播放完上一段、满足前提时接着播放。' if start != key else
                           '由结局选项、相亲名单或职业结果直接跳到这一段，之后按编号 +1 继续。' if key in targets else
                           f'阶段 {stage}（{STAGES[stage]}）的第一段：进入这个阶段、满足前提时播放' + ('，并和同阶段其他人物结局依次出现。' if kind == 1 and stage in chained else '。'))
        if start != key:
            if reason == 'type':
                found.append({'id': key, 'problem': f'接在段落 {start} 后面，那一段的类型不是 1，通常不会出现，所以这段也不会出现。'})
                continue
            if reason:
                found.append({'id': key, 'problem': f'接在段落 {start} 后面，那一段不会出现，所以这段也不会出现。'})
                continue
            following = _row(rows, key + 1)
            if kind != 1 and stage in chained and (following is None or head(key + 1) != start):
                found.append({'id': key, 'fix': {'type': 1}, 'problem': f'这是结局故事的最后一段，类型为 {kind}：播放完后直接进入下一阶段，同阶段其他人物的结局不会再出现。'})
        elif reason == 'type':
            found.append({'id': key, 'fix': {'type': 1}, 'problem': f'类型为 {kind}：这个阶段先播放游戏原有的人物结局，之后只继续寻找类型为 1 的段落，所以这段通常不会出现。游戏自带编辑器新建的段落类型为 1。'})
        elif reason:
            better = by_option(key) if stage == 0 else None
            found.append({'id': key, 'problem': better[0], 'call': better[1]} if better else {'id': key, 'problem': reason})
        elif key not in targets and key not in originals and stage in crowded:
            found.append({'id': key, 'problem': f'阶段 {stage}（{STAGES[stage]}）只播放第一个满足前提的段落，游戏原有段落排在前面：只有它们都不满足前提时，这段才会出现。'})
    for key, (mine, after, cond) in sorted(crossed(rows, options or {}, others).items()):
        if key in local and key not in originals:
            found.append({'id': key, 'fix': {'cond': [cond, *(_row(rows, key).get('cond') or [])]}, 'problem': f'属于{mine}的段落，{"、".join(sorted(after))}的段落播放完后也会接着播放它。有意在此汇合时可忽略。'})
    return found


def check(store, payload, api):
    """Notes for a mod's ending parts. `rows`, when given, are the editor's unsaved rows of this mod."""
    with store.lock:
        project = store.project(payload.get('projectId'))

        def table(name):
            local = api.read_json(api.safe_path(project.path, 'Cfgs/zh-cn/' + name + '.json'), {})
            return store.catalog_rows(name), local if isinstance(local, dict) else {}
        original, saved = table('EndingPartCfg')
        local = payload.get('rows') if isinstance(payload.get('rows'), dict) else saved
        linked = {name: {**base, **mine} for name, (base, mine) in ((name, table(name)) for name in ('EndingOptionCfg', 'EndingDatingCfg', 'JobCfg'))}
    targets, places = jump_targets(linked['EndingOptionCfg'], linked['EndingDatingCfg'], linked['JobCfg']), {}
    others = [{_int(r[1]): f'{job.get("name") or key} {_int(r[2])} 星' for r in job.get('result') or [] if isinstance(r, list) and len(r) > 2 and _int(r[1])} for key, job in linked['JobCfg'].items() if isinstance(job, dict)]
    others.append({_int(r.get('jump')): str(r.get('name') or key) for key, r in linked['EndingDatingCfg'].items() if isinstance(r, dict) and _int(r.get('jump'))})
    notes = problems(local.keys(), {**original, **local}, targets, original.keys(), places, linked['EndingOptionCfg'], others)
    return {'notes': notes, 'places': {str(key): text for key, text in places.items()}}
