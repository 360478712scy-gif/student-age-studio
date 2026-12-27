"""Dialogues that belong to no event, for AI tools: a gift is given, small talk ends, a goal is reached, a minigame begins.

Whether the game will play them is tried before anything is written. A use that cannot work is refused with the reason, and
the answer says in words where the dialogue is heard."""
import uuid

import server
from plain import clone
from studio_agent import NOTHING, SEVERAL, AgentError, is_number
from studio_records import Sheet, listed, num

NAMED = {'IntentCfg': ('goal', '目标'), 'ItemCfg': ('item', '物品'), 'CGCfg': ('cg', 'CG'), 'LoveDrawCfg': ('drawing', '画作')}  # what a use may call the record it hangs on


def _definitions():
    import external_usages
    return {d['kind']: d for d in external_usages.DEFINITIONS if not d.get('disabled')}


def uses():
    """The kinds of places, and what each of them needs."""
    def needs(d):
        more = '；可写：' + SEVERAL(d['fields']) if d['fields'] else ''
        named = NAMED.get(d['table'])
        return {'gift': 'npc 收礼人、item 礼物、giftMode（0 收下，1 退回）；可写 cond 条件、gender（male、female 分别为男、女主角）', 'mini': 'npc（已设置共同游玩的人物）、level 第几关' + more, 'answer': 'recordId 输入题编号、answer 答案'}.get(d['shape']) or \
            ('npc 人物；可写 text 进度文字、map 地点、cond 条件、effect 效果。修改已有闲聊时写 recordId' if d['kind'] == 'interact' else f'recordId{f" 或 {named[0]}（{named[1]}的名称或编号）" if named else "（已有内容的编号）"}{more}')
    return [{'kind': k, 'label': d['label'], 'needs': needs(d), 'help': d.get('help')} for k, d in _definitions().items()]


def listing(author, mod):
    """Every dialogue of the mod outside events, wherever it was written, with the places that play it."""
    import bench_api
    project, doc = author._load(mod)
    sheet, out = Sheet(author, project, doc), []
    for g in author._call(bench_api.dialogues, author.store, project['id'], server)['groups']:
        where = [{'where': f'{u.get("label")}：{sheet.called(u["table"], u["id"]) if u.get("table") else u.get("name") or ""}'.rstrip('：'), 'table': u.get('table'), 'id': u.get('id')} for u in g['uses']]
        out.append({'firstLine': g['id'], 'lines': g['count'], 'name': g['name'], 'speaker': g['who'], 'firstText': g['text'][:60], 'uses': where, **({} if where else {'note': '没有播放位置，游戏中不会出现。'}), **({'folder': g['folder']} if g.get('folder') else {})})
    return {'total': len(out), 'folders': out[:150]}


def create(author, mod, name, lines, wanted=None):
    """Lines that belong to no event, together with the places where the game plays them."""
    import external_dialogues
    import external_usages
    author._check_lines(lines)
    project, doc = author._writable(mod)
    pid, sheet, notes, tables = project['id'], Sheet(author, project, doc), [], {}
    names = author.names(pid, doc)
    bound, given_up = [_use(author, sheet, names, use, tables, notes) for use in listed(wanted)], {}
    if bound:  # tried on copies first: a use that fails would be saved as a draft and never be heard
        place = author.store.project(pid)
        try:
            tried = external_usages.apply(author.store, place, {'new': {'talkIds': [1], 'uses': [{**u, 'entryId': 1} for u in bound]}}, {}, {t + '.json': {**author.store.editing_rows(place, t), **clone(part['set'])} for t, part in tables.items()}, set(), server)
        except server.ApiError as error:
            raise AgentError(f'没有写入：{error.message}') from None
        given_up = _released(external_dialogues.load(author.store, pid, server, True)['folders'], [u for u in tried['new']['uses'] if u.get('_target')])

    def write():
        draft = author._draft(mod)
        first, order = author._write(draft, author._new_event_id(draft), clone(lines), author.names(pid, draft.doc))
        author._stand(draft.doc, first, set(order))
        author._close(draft, order)
        draft.after(None, order)
        return draft, first, order
    twins = _alike(author, pid, doc, name, lines)
    if any(k in given_up for k, _ in twins) or twins and not bound:  # the same call sent twice, because its answer was lost or a script ran again
        raise AgentError(f'这段对话已在模组中（{SEVERAL(map(str, listed(twins[0][1].get("talkIds"))[:20]))}），没有重复新建。' + ('' if any(f.get('uses') for _, f in twins) else '它还没有播放位置，加上 uses 再次调用即绑定。') + '修改台词用 edit_line。', code='exists')
    folder, there = next(((k, f) for k, f in twins if not f.get('uses')), (None, None))
    if tables:
        if not there:
            write()  # nothing is changed for lines that are refused
        author._save_tables(pid, tables, {})
    if there:  # written before without a place that plays it: this call only says where
        draft, order = author._draft(mod), [int(t) for t in there['talkIds']]
        first = order[0]
        notes.append('这段对话此前已写好，还没有播放位置，已直接绑定，没有重复新建。')
    else:
        draft, first, order = write()
        folder = 'ai-' + uuid.uuid4().hex[:12]
    draft.outside[folder] = {**(clone(there) if there else {'name': str(name).strip()[:120], 'sequence': False}), 'talkIds': order, 'uses': [{**u, 'entryId': first} for u in bound]}
    draft.outside.update(given_up)
    result = author._save(draft, {'folder': folder, 'lineIds': order})
    saved = author._call(external_dialogues.load, author.store, draft.id, server, True)['folders'].get(folder) or {}
    after, kinds = Sheet(author, {'id': draft.id}, doc), _definitions()
    result['uses'] = [{'kind': u.get('kind'), 'recordId': u.get('recordId'), 'where': _place(after, kinds.get(u.get('kind')) or {}, u)} for u in listed(saved.get('uses')) if isinstance(u, dict)]
    if any(isinstance(u, dict) and not u.get('_target') for u in listed(saved.get('uses'))):
        result['problems'] = ['对话已保存，但没有绑定到播放位置，游戏中不会播放。', *result.get('problems', [])]
    for f in given_up.values():
        notes.append(f'原来播放的“{f.get("name")}”（{SEVERAL(map(str, listed(f.get("talkIds"))[:20]))}）仍保留在模组中，不再播放。确定不要时用 delete_lines 删除。')
    if not bound:
        notes.append(f'没有写 uses，对话不会播放。以同样的 name 与台词加上 uses 再次调用即绑定这段对话，或用 save_records 在对应字段（如目标的 finishTalk）写“{str(name).strip()}”。')
    return author._noted(notes, result)


def _alike(author, pid, doc, name, lines):
    """[(folder, what it holds)] of the same dialogue under the same name."""
    import external_dialogues
    said = [str(s.get('text') or '').strip() for s in author._flat(lines)]
    return [(key, folder) for key, folder in author._call(external_dialogues.load, author.store, pid, server, True)['folders'].items()
            if isinstance(folder, dict) and folder.get('name') == str(name).strip()[:120] and folder.get('talkIds') and [str((doc['talks'].get(str(t)) or {}).get('content') or '').strip() for t in folder['talkIds']] == said]


def called(author, pid, doc, text):
    """The line that somebody means who names a dialogue outside the events: its first one, or “name.words”."""
    import external_dialogues
    hits, text = [], str(text or '').strip()
    for folder in author._call(external_dialogues.load, author.store, pid, server, True)['folders'].values():
        title, lines = (str(folder.get('name') or '').strip(), [int(t) for t in folder.get('talkIds') or []]) if isinstance(folder, dict) else ('', [])
        if title and lines and text == title:
            hits.append(lines[0])
        elif title and text.startswith(title) and text[len(title):len(title) + 1] in tuple('.．:：/'):
            hits += [t for t in lines if text[len(title) + 1:].strip() in str((doc['talks'].get(str(t)) or {}).get('content') or '')][:1]
    return hits[0] if len(set(hits)) == 1 else 0


def _released(folders, new):
    """{folder: the same without the uses} whose place in the game goes to a new dialogue. Two of them for one place would leave the new one unheard."""
    kinds, out = _definitions(), {}
    spot = lambda u: (kinds[u['kind']]['table'], str(u['_target']['recordId']), u['_target']['path'])
    taken = [spot(u) for u in new]
    for fid, folder in folders.items() if isinstance(folders, dict) else ():
        there = [u for u in listed(folder.get('uses')) if isinstance(u, dict)] if isinstance(folder, dict) else []
        kept = [u for u in there if not (u.get('kind') in kinds and isinstance(u.get('_target'), dict) and any(spot(u)[:2] == t[:2] and spot(u)[2][:len(t[2])] == t[2][:len(spot(u)[2])] for t in taken))]
        if len(kept) < len(there):
            out[fid] = {**clone(folder), 'uses': kept}
    return out


def _place(sheet, kind, use):
    """Where the game plays it, in words."""
    row = sheet.rows(kind['table']).get(str(use.get('recordId'))) or {} if kind else {}
    if use.get('recordId') is None or not use.get('_target'):
        return '尚未绑定，不会播放'
    if use.get('kind') == 'gift':
        at = [int(v) for v in listed(row.get('npc'))].index(use['npc']) if use.get('npc') in listed(row.get('npc')) else 0
        kept = not num((listed(row.get('type')) + [0] * (at + 1))[at])
        return f'把“{sheet.called("ItemCfg", row.get("item")) if sheet.rows("ItemCfg").get(str(row.get("item"))) else sheet.called("BookCfg", row.get("item"))}”送给{sheet.called("PersonCfg", use["npc"])}时，{"收下礼物" if kept else "退回礼物"}'
    if use.get('kind') == 'interact':
        return f'与{sheet.called("PersonCfg", row.get("npc"))}社交“{row.get("text") or ""}”结束时，' + (SEVERAL(sheet.called('MapCfg', m) for m in listed(row.get('map'))) or '任意地点')
    return f'{kind.get("label")}：{sheet.called(kind["table"], use["recordId"], row)}'


def _use(author, sheet, names, given, tables, notes):
    """One place in the form the editor keeps it, or the reason why the game would never come to it."""
    known, pid = _definitions(), sheet.pid
    given = {'kind': given} if isinstance(given, str) else given
    kind = known.get(str((given or {}).get('kind'))) if isinstance(given, dict) else None
    kind = kind or next((d for d in known.values() if isinstance(given, dict) and str(given.get('kind')) and str(given.get('kind')) in d['label']), None)
    if not kind:
        raise AgentError('uses 每项应为 {"kind": …}。可用的 kind：' + '、'.join(f'{k}（{d["label"]}）' for k, d in known.items()) + '。各项需要的内容见 list_assets(kind="dialogue_uses")。')
    shape, table, said = kind['shape'], kind['table'], kind['label']
    base = {'kind', 'npc', 'item', 'level', 'answer', 'gender', 'giftMode', 'recordId', 'params', 'goal', 'cg', 'drawing', 'type'}
    wrong = sorted(set(given) - base - set(kind['fields']))
    if wrong:
        raise AgentError(f'“{said}”没有“{SEVERAL(wrong)}”。可写：{SEVERAL([*sorted(base - {"params", "type"} if shape in ("gift", "mini", "answer") else ("recordId",)), *kind["fields"]])}。')
    params = {**(given.get('params') if isinstance(given.get('params'), dict) else {}), **{k: given[k] for k in kind['fields'] if k in given and not (shape != 'scalar' and k == 'npc')}}
    use = {'kind': kind['kind'], 'id': uuid.uuid4().hex, 'gender': {'男': 'male', '女': 'female'}.get(given.get('gender'), given.get('gender') or 'both')}
    if use['gender'] not in ('both', 'male', 'female'):
        raise AgentError('gender 可写 both、male、female。')
    record = next((given[k] for k in ('recordId', (NAMED.get(table) or ('',))[0]) if k and given.get(k) not in (None, '')), None) if shape != 'gift' else None
    missing = [k for k, v in {'gift': {'npc': given.get('npc'), 'item': given.get('item')}, 'mini': {'npc': given.get('npc'), 'level': given.get('level')}, 'answer': {'recordId': record, 'answer': given.get('answer')}}.get(shape, {'npc': params.get('npc')} if kind['kind'] == 'interact' and record is None else {} if kind.get('create') else {'recordId': record}).items() if v in (None, '')]
    if missing:
        raise AgentError(f'“{said}”缺少 {SEVERAL(missing)}。{next(u["needs"] for u in uses() if u["kind"] == kind["kind"])}。')
    if record is not None:
        use['recordId'] = int(record) if is_number(record) else sheet.seek([table], record, f'“{said}”的 recordId')
        if str(use['recordId']) not in sheet.rows(table):
            raise AgentError(f'“{said}”的 recordId {use["recordId"]} 不存在，请从 {table} 中选择。')
    if given.get('npc') not in (None, '') and shape in ('gift', 'mini'):
        use['npc'] = author._speaker(sheet.doc, given['npc'])
    if shape == 'mini':
        use['level'] = int(given['level']) if is_number(given['level']) else given['level']
        game = num((sheet.rows('PersonGrowCfg').get(str(use['npc'])) or {}).get('minigame'))
        if not game:
            raise AgentError(f'“{sheet.called("PersonCfg", use["npc"])}”没有共同游玩的小游戏。请先用 save_person 的 minigame 设置。')
        others = [sheet.called('PersonCfg', k) for k, r in sheet.rows('PersonGrowCfg').items() if num(r.get('minigame')) == game and int(k) != use['npc']]
        if others:
            notes.append(f'{sheet.called("MinigameCfg", game)}的关卡与对话由{SEVERAL(others[:6])}共用，也会随之改变。')
    if shape == 'answer':
        use['answer'] = str(given['answer'])
    if shape == 'gift':
        _gift(sheet, use, given, tables, notes)
    schema = sheet.schema(table)
    for field, value in params.items():
        if field not in kind['fields']:
            raise AgentError(f'“{said}”没有参数 {field}。可写：{SEVERAL(kind["fields"]) or "无"}。')
        value = sheet.value(table, field, value, schema.get(field) or {}, None, None)
        params[field] = author._checked(sheet.kind(table, field), value, names, f'“{said}”的 {field} ') if sheet.kind(table, field) else value
    if kind['kind'] == 'interact' and record is None:
        who = sheet.called('PersonCfg', params['npc'])
        params = {'map': [], 'cond': [], 'effect': [], **params, 'name': params.get('name') or who, 'text': params.get('text') or f'正在和{who}聊天'}
    for who in {use.get('npc'), params.get('npc') if kind['kind'] == 'interact' else None} - {None}:
        if (sheet.rows('PersonCfg').get(str(who), {}).get('init') or [0])[0] not in (2, 3, 4):
            raise AgentError(f'“{sheet.called("PersonCfg", who)}”不可社交，没有人物面板，“{said}”不会出现。请先用 save_person 写 social="可社交"。')
    old = sheet.rows(table).get(str(use.get('recordId'))) if 'recordId' in use else None
    if old and shape in ('scalar', 'pair') and any(_lines(old.get(kind['field']))):
        notes.append(f'“{sheet.called(table, use["recordId"], old)}”原有的{said}（首句 {next(iter(_lines(old[kind["field"]])))}）已由新对话取代。')
    return {**use, **({'params': params} if params else {})}


def _lines(value):
    return [x for v in value for x in _lines(v)] if isinstance(value, list) else [int(value)] if num(value) else []


def _gift(sheet, use, given, tables, notes):
    """A gift can only be given when its value is not below zero, and the game plays the first reaction that fits."""
    item = given['item']
    use['item'] = int(item) if is_number(item) else sheet.seek(['ItemCfg', 'BookCfg'], item, '礼物')
    table = next((t for t in ('ItemCfg', 'BookCfg') if str(use['item']) in sheet.rows(t)), None)
    if not table:
        raise AgentError(f'礼物 {use["item"]} 不存在。可用 find 查找。')
    mode = given.get('giftMode', given.get('type', 0))
    use['giftMode'] = {'收下': 0, '交付': 0, '退回': 1, '退还': 1, '拒收': 1}.get(mode, mode if mode in (0, 1) else None) if mode not in NOTHING else 0
    if use['giftMode'] is None:
        raise AgentError('giftMode 可写 0（收下礼物）或 1（退回礼物）。')
    thing = sheet.rows(table)[str(use['item'])]
    if num(thing.get('value')) < 0:
        title = sheet.called(table, use['item'], thing)
        if not sheet.own(table, use['item']):
            raise AgentError(f'“{title}”是原版中不可赠送的物品，反应不会播放。确需赠送时，先用 save_records 写 {{"{table}": {{"{use["item"]}": {{"value": 2}}}}}}，会改动原版物品。')
        tables.setdefault(table, {'set': {}, 'remove': [], 'base': {}})
        tables[table]['set'][str(use['item'])], tables[table]['base'][str(use['item'])] = {**clone(thing), 'value': 2}, clone(thing)
        notes.append(f'“{title}”原为不可赠送，已改为可赠送（value 由 {thing["value"]:g} 改为 2）。')
    for key, row in sheet.rows('GiftEvtCfg').items():
        if row.get('item') == use['item'] and use['npc'] in listed(row.get('npc')) and use['gender'] == 'both':
            at = listed(row['npc']).index(use['npc'])
            before = _lines((listed(row.get('talkId')) + [[]] * (at + 1))[at])
            if before:
                notes.append(f'{sheet.called("PersonCfg", use["npc"])}收到该礼物时原有的反应（首句 {before[0]}）已由新对话取代。')
