"""What an AI tool is told about the faults of a mod: every one once, in words, with the call that puts it right.

mod_check finds them, for the overview page and for the tools alike. Here findings that have one cause become one, and each
kind of fault gets the tool, the numbers and the field that repair it. A call that is written out can be made as it stands;
where something has to be decided first, the words say what."""
import json
import re

from studio_agent import AXIS_NAMES, ENTRY, PROTAGONIST, acts, choices

BREAKS = ('gone_line', 'dead_option', 'cut_off')


def call(tool, **given):
    return tool + ' ' + json.dumps(given, ensure_ascii=False)


def next_round(i, ident):
    """An event waits for another one that can come in the same round at the earliest, while its own conditions are looked at when a round begins."""
    from studio_logic import round_text, rounds_of
    m = re.search('最早在(.+?)，', i.get('problem') or '')
    first = (rounds_of(m[1]) or [61])[0] if m else 61
    if first > 60:
        return 'update_event 的 time 改到前置事件之后，'
    return call('update_event', event=ident, time=re.sub('（.*', '', round_text(first + 1))) + '（前置事件之后的第一个回合），要当场接着演时在前置事件上写 then，'


def advise(i, doc, package, names, room=None):
    """The way to repair one finding, or nothing. `room` tells which side of the stage is free at a line."""
    kind, table, field, then = i.get('kind'), i.get('table'), i.get('field'), i.get('then')
    ident = int(i['id']) if str(i.get('id') or '').lstrip('-').isdigit() else i.get('id')
    row = (doc.get({'TalkCfg': 'talks', 'OptionCfg': 'options', 'EvtCfg': 'events'}.get(table), {}) or {}).get(str(ident)) or {}
    line = i.get('line') if table == 'OptionCfg' else ident

    def options(**change):
        """The option in question changed; those that are not listed stay as they are."""
        return call('set_options', talk_id=line, options=[{'id': ident, **change}])
    raw = lambda **fields: call('json_file', path=f'Cfgs/zh-cn/{table}.json', set={str(ident): fields})
    record = lambda **fields: call('save_records', set={table: {str(ident): fields}})
    who = names[0]('PersonCfg', i['who']) if i.get('who') is not None else ''
    if kind == 'gone_line':
        if table == 'TalkCfg':
            return call('edit_line', talk_id=ident, **{'next_if_failed' if i.get('failed') else 'next': then or 0}) + ('' if then else '（0 为在此结束，也可写要接的对话编号）')
        if table == 'OptionCfg':
            return raw(talkId2=[then] if then else []) if i.get('failed') else options(goto=then or 'end')
        if table == 'EvtCfg':
            return raw(talkId=[then]) if then else call('add_lines', event=ident, lines=[{'text': '…'}])
    if kind == 'dark':
        return '在亮起的一句写 edit_line 的 screen="睁眼"；有意黑到结尾时不必修改。'
    if kind == 'no_failure':
        return options(fail_lines=[{'text': '…'}]) + '（或写 goto_if_failed 接到已有对话）'
    if kind == 'no_side':
        return options(**{'fail_lines' if i.get('field') == 'talkId2' else 'lines': [{'text': '…'}]}) + '（或写 goto、goto_if_failed 接到已有对话）'
    if kind == 'dead_option':
        return options(goto=then) if then else '有意如此时不必修改；需要后续时用 set_options 给这个选项写 lines 或 goto。'
    if kind == 'half_check':
        return f'edit_line 写 next（判定成立时接到哪句），talk_id={ident}。'
    if kind == 'needs_phone':
        given = i['value']
        return call('update_event', event=ident, condition=given) if table == 'EvtCfg' else call('edit_line', talk_id=ident, check=given) if table == 'TalkCfg' else options(condition=given) if table == 'OptionCfg' and field == 'precondition' else record(**{field: given})
    if kind == 'sends_without_phone':
        return f'去掉这个效果，再写 {call("save_messages", root=then, condition=[[3, 2 if table == "OptionCfg" else 3, ident]])}，剧情经过这里后自动发送' if table in ('TalkCfg', 'OptionCfg') else '在短信上用 save_messages 写 condition，满足后自动发送。'
    if kind == 'options_skipped':
        return f'把选项移到有台词的下一句：set_options 在那一句重写这些选项，talk_id 写那一句。'
    if kind == 'cut_off':
        return call('edit_line', talk_id=ident, next=then)
    if kind == 'unreached':
        return '用 edit_line 的 next 或 set_options 的 goto 接到' + '、'.join(map(str, i.get('starts') or [ident])) + '；确定不要时用 delete_lines。'
    if kind == 'endless':
        if i.get('asks'):
            return options_out(doc, row, ident)
        return call('edit_line', talk_id=ident, next=0) + '（在此结束，或改接到别处；要让玩家自己离开，给循环中的选项加一项，写 goto="结束" 或接到之后的一句）'
    if kind == 'twice':
        return call('delete_lines', talk_ids=[ident])
    if kind == 'all_locked':
        return call('set_options', talk_id=ident, options=[{'id': choices(row)[-1], 'condition': []}])
    if kind == 'unseen':
        line = i.get('then') or (i.get('ids') or [ident])[0]
        side = {1: '左', 2: '右', 3: '中'}.get(i.get('side')) or (room(i.get('event'), line) if room else '右')
        return call('edit_line', talk_id=line, cast={who: side}) + ('（写在缺少人物的那一支上，其他分支不受影响）' if i.get('then') else '（已经站在那里的人物不受影响）' if i.get('side') else '（也可写在更早的一句，让人物提前登场；画外音改写 speaker="旁白"、displayName=人物名称）')
    if kind == 'one_picture' and i.get('event'):
        return call('suggest_staging', event=i['event'], apply=True) + '（一次去掉这些表情，情绪明显的几句改用气泡、摇晃）'
    if kind == 'default_name' and i.get('event'):
        return call('batch_edit', replace={'白雨': '{0}'}, events=[i['event']], apply=True) + '（{0} 为全名，关系近的人可改用 {3}，即名）'
    if kind == 'side':
        return call('edit_line', talk_id=ident, cast={who: room(i.get('event'), ident, i['who']) if room else '右'})
    if kind == 'screen':
        return call('edit_line', talk_id=ident, screen='无') + '（或写 {"effect": "展示物品", "value": 物品}）'
    if kind in ('background', 'cg', 'speaker', 'role'):
        return {'background': 'edit_line 的 background，编号用 list_assets(kind="backgrounds") 查', 'cg': 'edit_line 的 cg，编号用 list_assets(kind="cgs") 查', 'speaker': 'edit_line 的 speaker', 'role': 'edit_line 的 actions，重写本句的全部动作'}[kind] + f'，talk_id={ident}。'
    if kind == 'music':
        return f'set_music，line_ids 写这段对话，music 写曲目（不写为取消），replace=true。曲目用 list_assets(kind="music") 查。'
    if kind == 'unsociable':
        return call('save_person', person=i['who'], social='可社交') + '；或用 update_event 改用不需要社交的触发时机，如“可选事件按钮”。'
    if kind in ('npc', 'place'):
        return call('update_event', event=ident, **({'place': '无'} if kind == 'place' else {'who': '…'}))
    if kind == 'fraction':
        whole = lambda v: [whole(x) for x in v] if isinstance(v, list) else int(v) if isinstance(v, float) else v
        return (raw if table in ('EvtCfg', 'TalkCfg', 'OptionCfg') else record)(**{i['name_of']: whole(i['value'])}) if 'value' in i else None
    if kind == 'item_or_book':
        return '物品写 [60, 1, 物品编号, 数量]，书籍写 [60, 2, 书籍编号]（条件中为 [60, 1, 编号] 与 [60, 2, 编号]）。' + where_to(table, ident, line, field)
    if kind in ('gone_record', 'clash', 'time_clash') and table != 'EvtCfg':
        return where_to(table, ident, line, field)
    if kind in ('gone_record', 'clash', 'time_clash', 'own_event', 'too_late', 'ring'):
        return {'time_clash': 'update_event 的 time 重写时间，矛盾的旧时间条件会一并去掉。', 'too_late': next_round(i, ident) + '或用 after 换一个前置；整条线都要调整时用 order_events 加 fit=true。', 'ring': 'order_events 按正确先后列出这些事件，或用 update_event 的 after 改前置，写“无”取消。',
                'own_event': 'update_event 的 after 改为正确的前置，写“无”取消。', 'clash': 'update_event 的 condition 重写全部条件，或用 after、not_after 改前置。'}.get(kind, 'update_event 的 after、not_after 或 condition 改为现有的内容。') + f'event={ident}。'
    if kind == 'either':
        return (call('update_event', event=ident, after=[i['ids']]) if i.get('ids') else call('update_event', event=ident, after_option=[i['options']]) if i.get('options') else f'update_event 的 after 或 after_option 只保留其一，或写成内层数组表示其一即可，event={ident}。') + ('（内层数组为其一即可）' if i.get('ids') or i.get('options') else '')
    if kind == 'once':
        return call('update_event', event=ident, times='不限') + '（同时去掉“本事件未触发过”）；只出现一次时写 times=1。'
    if kind == 'no_dice':
        return call('update_event', event=ident, chance=i['share']) + '（改写为条件，每回合按此概率出现）'
    if kind == 'bound':
        return call('update_event', event=ident, when=i['when']) + '（会从该行动中移出）'
    if kind == 'switch' and then:
        return call('update_event', event=ident, remove_condition=[[100, 10, i['switch']]], add_condition=[[100, 10, then]]) + f'；确实要用原来的开关时，在开启它的剧情中写效果 {json.dumps([[100, 10, i["switch"]]])}。'
    if kind == 'switch':
        return '在开启它的剧情中写效果 ' + json.dumps([[100, 10, i['switch']]]) + '（edit_line 的 effect），或去掉这一条件：' + call('update_event', event=ident, remove_condition=[[100, 10, i['switch']]])
    if kind == 'too_early':
        return where_to(table, ident, line, field) + '时间改到该事件之后。'
    if kind == 'unlit':
        return '本事件结束后立即播放：' + call('update_event', event=then, when='由其他剧情引出') + '；由玩家点开：when 写“必选事件按钮”；从下一回合起按原来的时机出现：去掉这个效果，对该事件写 after。'
    if kind == 'no_chance':
        return call('update_event', event=ident, chance=1)
    if kind == 'no_turn':
        return call('update_event', event=ident, times=1)
    if kind == 'no_condition':
        return f'update_event 写 time、after 或 condition，event={ident}。'
    if kind == 'event_effect':
        return f'把效果 {json.dumps(row.get("effect"), ensure_ascii=False)} 写到结尾一句（edit_line 的 effect，与那句原有的效果合并），再清除事件上的：' + raw(effect=[])
    if kind == 'crowded':
        return call('json_file', path='Cfgs/zh-cn/EvtCfg.json', set={str(e): {'weight': 0} for e in (then, ident)})
    if kind == 'loose_message' and then:
        return call('save_records', set={'PhoneMsgCfg': {str(then): {'next': [ident]}}})
    if kind == 'unsent':
        return call('save_records', set={'PhoneMsgCfg': {str(ident): {'cond': [[3, 1, 0]]}}}).replace('[3, 1, 0]', '[3, 1, 事件编号]') + '（某事件之后收到。手机最早在 2010 年冬取得，此前收不到短信）'
    if kind == 'file' and i.get('files') and len(i['files']) == 1 and table not in ('EvtCfg', 'TalkCfg', 'OptionCfg') and not isinstance(i.get('value'), list):
        return record(**{field: '\\'.join(['Mods', package, *i['files'][0].split('/')])})
    if kind == 'file':
        return f'{table} 的 {field} 改为模组中已有的文件（list_assets(kind="files") 列出），或用 import_assets 导入，into 写 {json.dumps({"table": table, "id": ident, "field": field}, ensure_ascii=False)}。'
    if kind == 'empty':
        return call('add_lines', event=ident, lines=[{'text': '…'}])
    if i.get('put'):
        return record(**i['put'])
    if isinstance(i.get('fix'), dict) and table:  # the fields that solve it, as the page of the endings sets them
        return record(**i['fix'])
    if table == 'PersonCfg' and kind == 'no_growth':
        return call('save_person', person=ident, social='可社交') + '（会补上成长资料，可用 grow_like 参照一位原版人物）'
    if i.get('file'):
        return call('json_file', repair=True) + '（自动修复；修不好的会指出出错的位置）'
    return None


def options_out(doc, row, line):
    """Every line of the circle asks something: one of the answers has to lead out of it."""
    last = choices(row)[-1:]
    said = (doc.get('options', {}).get(str(last[0])) or {}).get('content') if last else ''
    return call('set_options', talk_id=line, options=[{'text': '离开', 'goto': '结束'}]) + f'（加一个能离开的选项，或把已有的选项{f"“{said}”" if said else ""}改接到之后的一句）'


def where_to(table, ident, line, field):
    if table == 'TalkCfg':
        return f'用 edit_line 修改，talk_id={ident}。'
    if table == 'OptionCfg':
        return f'用 set_options 修改选项 {ident}，talk_id={line}。'
    if table == 'EvtCfg':
        return f'用 update_event 修改，event={ident}。'
    return f'用 save_records 改写 {table} {ident}' + (f' 的“{field}”。' if field else '。')


def gather(issues, doc, package, names, labels, room=None):
    """The findings as the tools answer them: [{where, problem, fix, …}], those with one cause together, the cause before what it causes."""
    out, strangers, vain, starts = [], {}, [i for i in issues if i.get('kind') == 'waits_in_vain'], {i['then'] for i in issues if i.get('kind') in BREAKS and i.get('then')}
    loose = {i.get('event'): i for i in issues if i.get('kind') == 'unreached'}
    for i in issues:
        if i.get('kind') == 'unsociable':
            strangers.setdefault(i['who'], []).append(i)
    title = lambda i: f'“{i.get("name") or i["id"]}”（{i["id"]}）'
    for i in issues:
        kind, table, problem, more = i.get('kind'), i.get('table'), i.get('problem') or '', {}
        if kind == 'unreached' and i.get('starts') and set(i['starts']) <= starts:
            continue  # told where the story breaks off
        if kind in BREAKS and i.get('then') and i.get('event') in loose:
            more['lost'] = loose[i['event']]['ids']
        if kind == 'waits_in_vain' and len(vain) > 1:
            if i is vain[0]:
                vain[0] = {**i, 'problem': '以下事件要等的事件不会触发，因此也不会触发：' + '、'.join(map(title, vain)) + '。先修好它们前面的事件，再重新检查。', 'grouped': True}
            continue
        if kind == 'unsociable' and len(strangers[i['who']]) > 1:
            if i is not strangers[i['who']][0]:
                continue
            problem = i['problem'].split('触发时机')[0] + '以下事件要在人物面板中触发，不会出现：' + '、'.join(map(title, strangers[i['who']])) + '。'
        out.append(_entry(i, problem, labels, advise(i, doc, package, names, room), more))
    if vain and vain[0].get('grouped'):
        out.append(_entry(vain[0], vain[0]['problem'], labels, None, {}))
    return out


def _entry(i, problem, labels, fix, more):
    table, name = i.get('table'), re.sub(r'\s+', ' ', str(i.get('name') or ''))
    where = ' '.join(filter(None, (labels.get(table, table), name[:30] + ('…' if len(name) > 30 else '')))) if table else ''
    if i.get('eventName') and table in ('TalkCfg', 'OptionCfg'):
        where = f'事件“{i["eventName"]}”（{i["event"]}）的{where}'
    entry = {'table': table, 'id': int(i['id']) if str(i.get('id') or '').isdigit() else i.get('id'), 'file': i.get('file'), 'where': where, 'problem': problem, 'fix': fix or i.get('fix'), 'lines': i.get('ids') if i.get('kind') == 'unreached' else None, **more}
    return {k: v for k, v in entry.items() if v not in (None, '', [])}


# ── what works and is still likely to be a slip ──
USUAL = {0: 50, 1: 100, 2: 70, 3: 50, 4: 100, 7: 100, 10: 60, 30: 200, 100: 100, 520: 100}  # the most one effect of the original gives of an attribute


def slips(doc, own, names, person):
    """What the game carries out and hardly anybody means: ten times the usual friendliness, points for somebody nobody
    can meet, the protagonist and the other one on the same side of an empty stage."""
    out = []
    for key, table in (('talks', 'TalkCfg'), ('options', 'OptionCfg')):
        for ident in own.get(key, ()):
            row = doc[key].get(ident) or {}
            enter = [a for a in acts(row) if a[1] in ENTRY and len(a) > 3]
            if len(enter) == 2 and enter[0][0] != enter[1][0] and enter[0][3] == enter[1][3] in (1, 2) and PROTAGONIST in (enter[0][0], enter[1][0]):
                out.append({'table': table, 'id': int(ident), 'text': str(row.get('content') or '')[:30], 'hint': '主角与' + '、'.join(f'“{names[0]("PersonCfg", a[0])}”' for a in enter if a[0] != PROTAGONIST) + f'同时从{AXIS_NAMES[enter[0][3]]}侧登场，站位重叠。通常一左一右。'})
            for field in ('effect', 'effect2'):
                for e in row.get(field) or [] if isinstance(row.get(field), list) else ():
                    if not (isinstance(e, list) and len(e) > 3 and all(isinstance(v, (int, float)) for v in e)):
                        continue
                    said = None
                    if e[:2] == [20, 1]:
                        name = names[0]('PersonCfg', e[2])
                        if abs(e[3]) > 20:
                            said = f'“{name}”的好感一次变化 {e[3]:+g}，原版单次最多 +10。'
                        elif 0 < abs(e[3]) < 1:
                            said = f'“{name}”的好感变化 {e[3]:+g} 不足 1，原版均为整数，常用 2 或 5。'
                        elif (person(e[2]).get('init') or [0])[0] not in (2, 3, 4) and e[2] > 0:
                            said = f'“{name}”不可社交，增减好感没有作用。'
                    elif e[:2] == [1, 1] and abs(e[3]) > 3 * USUAL.get(e[2], 1e9):
                        said = f'“{names[0]("PersonAttrCfg", e[2])}”一次变化 {e[3]:+g}，原版单次最多 {USUAL[e[2]]}。'
                    if said:
                        out.append({'table': table, 'id': int(ident), 'text': str(row.get('content') or '')[:30], 'hint': said})
    return out


# ── what contradicts itself ── nothing here stops the game; a reader would stumble over it
NUMERALS = {c: n for n, c in enumerate('零一二三四五六七八九')} | {'两': 2, '〇': 0}
FIGURE = '([0-9]+|[零一二两三四五六七八九十百]+)'
PAYS = re.compile(f'(?:掏|付|花|交|赔|垫)(?:出|了|给|上|掉)*[^，。！？；]{{0,4}}?{FIGURE}(?:多|来)?[块元毛]')
EARNS = re.compile(f'(?:挣|赚|领|捡|得)(?:到|了)*[^，。！？；]{{0,4}}?{FIGURE}(?:多|来)?[块元毛]')
FEASTS = {'元旦': (12, 1), '春节|除夕|年夜饭|拜年|压岁钱': (1, 2), '元宵': (1, 2, 3), '愚人节': (4,), '清明': (4,), '端午|粽子': (5, 6), '儿童节|六一': (6,), '高考': (6,), '七夕': (7, 8), '教师节': (9,), '中秋|月饼': (9, 10), '国庆': (10,), '圣诞|平安夜': (12,)}


def figure(text):
    """12 or “十二” as a number."""
    if text.isdigit():
        return int(text)
    total = 0
    for part in re.findall('[零〇一二两三四五六七八九]?[百十]|[零〇一二两三四五六七八九]', text):
        size = {'百': 100, '十': 10}.get(part[-1], 1)
        total += (NUMERALS.get(part[0], 1) if size == 1 or len(part) > 1 else 1) * size
    return total


def contradictions(author, pid, doc, names):
    """[{table, id, hint, event?}] of what an author most likely did not mean: a person with somebody else's number, a goal that is reached before
    it begins, a present that somebody else answers, money that comes in where the text pays, a feast in the wrong season."""
    import mod_texts
    from studio_logic import round_text, span_text, when
    from studio_records import _months
    rows, out, name = mod_texts.tables(author, pid, doc, notes=False, ordered=False), [], names[0]
    people = {int(k): r for k, r in author._rows(pid, 'PersonCfg').items() if k.isdigit()}
    called = {k: [n for n in dict.fromkeys([str(r.get('name') or ''), *map(str, r.get('nicknames') or [])]) if len(n) > 1] for k, r in people.items()}
    speakers = lambda first: {int(w) for t in author._walk(doc, [first]) for w in (doc['talks'].get(str(t)) or {}).get('roleIds') or [] if w > 0} if first else set()
    first = lambda v: next((x for x in (first(i) for i in v) if x), 0) if isinstance(v, list) else int(v) if isinstance(v, (int, float)) else 0

    def say(table, key, hint, event=None):
        out.append({'table': table, 'id': int(key), 'hint': hint, **({'event': event} if event else {})})
    texts = [(t, k, text) for t, k, _, text in mod_texts.words(rows)]
    by_name, by_number, told = {}, {}, set()  # who is called so, whose number it is
    for k, names_ in called.items():
        for n in names_:
            by_name.setdefault(n, []).append(k)
        if people[k].get('telephone'):
            by_number.setdefault(str(people[k]['telephone']), []).append(k)
    for key, row in rows.get('PersonCfg', {}).items():
        mine, shared = int(key), {}
        for n in dict.fromkeys(map(str, row.get('nicknames') or [])):
            for other in by_name.get(n, ()):
                shared.setdefault(other, []).append(f'称呼“{n}”')
        for other in by_number.get(str(row.get('telephone') or ''), ()):
            shared.setdefault(other, []).append(f'电话 {row["telephone"]} ')
        for other, same_ in shared.items():
            if other == mine or (other, mine) in told:  # each pair once
                continue
            told.add((mine, other))
            seen = next((text for _, _, text in texts if any(n in text for n in (*called[mine][:1], *called[other][:1])) and any(d != row.get('telephone') for d in re.findall(r'(?<!\d)1\d{10}(?!\d)', text))), '') if same_[-1].startswith('电话') else ''
            say('PersonCfg', key, f'“{row.get("name")}”与“{people[other].get("name")}”的{"、".join(same_)}相同，可能是复制后没有改。' + (f'另有文字写着“{seen[:50]}”。' if seen else ''))
    for key, row in rows.get('IntentCfg', {}).items():
        for c in row.get('demand') or []:
            if isinstance(c, list) and len(c) > 2 and (c[:2] == [4, 2] or c[0] in (7, 12, 60) and c[1] == -1):
                turned = [c[0], 1, *c[2:]]
                say('IntentCfg', key, f'完成要求为“{name_of(names, c)}”，目标一出现就可能已经完成；原版没有这样的目标。要求达到时写 {json.dumps([turned])}。')
    for table, talk, whom in (('GiftEvtCfg', 'talkId', 'npc'), ('InteractCfg', 'talkId', 'npc')):
        for key, row in rows.get(table, {}).items():
            who, starts = row.get(whom) if isinstance(row.get(whom), list) else [row.get(whom)], row.get(talk) if table == 'GiftEvtCfg' else [row.get(talk)]
            for person, start in zip(who, starts or []):
                heard = speakers(first(start))
                if heard and person and person not in heard:
                    say(table, key, (f'礼物送给“{name("PersonCfg", person)}”' if table == 'GiftEvtCfg' else f'与“{name("PersonCfg", person)}”闲聊') + f'，对话却由{"、".join(f"“{name("PersonCfg", w)}”" for w in sorted(heard))}说，人物或对话可能绑错。')
    given = {}
    for table in ('TalkCfg', 'OptionCfg'):
        for row in rows.get(table, {}).values():
            for e in [*(row.get('effect') or []), *(row.get('effect2') or [])]:
                if isinstance(e, list) and e[:2] == [7, 2] and len(e) > 2:
                    given.setdefault(e[2], set()).add(e[3] if len(e) > 3 else 0)
    for key, row in rows.get('PersonStateCfg', {}).items():
        told = re.search(FIGURE + '个?回合', str(row.get('desc') or ''))
        lasts = given.get(int(key), {0}) - {0} or {row.get('duration') or 0}
        if told and lasts != {figure(told[1])}:
            say('PersonStateCfg', key, f'说明写“{told[0]}”，持续回合却是{"、".join("永久" if not n else f" {n:g}" for n in sorted(lasts))}。')
    things = {int(k): str(r.get('name') or '').strip('《》') for t in ('ItemCfg', 'BookCfg') for k, r in rows.get(t, {}).items() if len(str(r.get('name') or '')) > 1}
    owner, before = mod_texts.Places(author, pid, doc), {}
    for t, r in rows['TalkCfg'].items():
        for n in r.get('nextTalk') or []:
            before.setdefault(str(int(n)), t)
    for table in ('TalkCfg', 'OptionCfg'):
        for key, row in rows[table].items():
            text, event = str(row.get('content') or ''), owner.event(table, key)
            if re.search(r'｛\s*\d*\s*｝|\{\s*｝|｛\s*\}|\{[０-９]+\}', text):
                say(table, key, '占位符写成了全角括号，不会变成名字。应为半角 {0}（全名）或 {3}（名）。', event)
            for e in row.get('effect') or []:
                if not isinstance(e, list) or len(e) < 4 or any(not isinstance(v, (int, float)) for v in e):
                    continue
                if e[:3] == [1, 1, 30] and (e[3] > 0 and PAYS.search(text) and not EARNS.search(text) or e[3] < 0 and EARNS.search(text) and not PAYS.search(text)):
                    say(table, key, f'文字写的是{"付钱" if e[3] > 0 else "得到钱"}，零花钱却 {e[3]:+g}，正负可能写反。', event)
                if e[:2] == [60, 1] and e[3] > 0:
                    near_ = text + str((rows['TalkCfg'].get(before.get(key, '')) or {}).get('content') or '')
                    mine, meant = str(name('ItemCfg / BookCfg', e[2])).strip('《》'), [n for i, n in things.items() if i != e[2] and (n in text or len(n) > 2 and n[:2] in text)]
                    if meant and mine not in near_ and mine[:2] not in near_ and mine[-2:] not in near_:
                        say(table, key, f'文字提到“{meant[0]}”，得到的却是“{mine}”。', event)
    feast = re.compile('|'.join(FEASTS))
    for key, row in rows['EvtCfg'].items():
        rounds, timed = when(row.get('condition'))
        lines = [str((doc['talks'].get(str(t)) or {}).get('content') or '') for t in author._walk(doc, [int(t) for t in row.get('talkId') or [] if isinstance(t, (int, float))])] if timed and rounds else []
        lines = [t for t in lines if feast.search(t)]
        for words, months in FEASTS.items() if lines or feast.search(str(row.get('title') or '')) and timed and rounds else ():
            if (re.search(words, str(row.get('title') or '')) or sum(bool(re.search(words, t)) for t in lines) > 1) and not any(m in months for r in rounds for _, m in _months(r)):
                say('EvtCfg', key, f'写的是{re.search(words, " ".join([str(row.get("title") or ""), *lines]))[0]}（{"、".join(map(str, months))}月），触发时间却是{span_text(row.get("condition"))}。', int(key))
    for key, row in rows.get('PhoneMsgCfg', {}).items():
        says = re.search('(?:我是|我叫|这里是)([\u4e00-\u9fff]{2,4})', str(row.get('content') or '')) if row.get('role') else None
        meant = next((n for size in (4, 3, 2) for n in [says[1][:size]] if n in by_name and row['role'] not in by_name[n]), None) if says else None
        if meant:
            say('PhoneMsgCfg', key, f'短信自称“{people[by_name[meant][0]].get("name")}”，发件人却是“{name("PersonCfg", row["role"])}”。')
    return out + _too_soon(author, doc, rows, texts)


OVER = re.compile('昨天|昨晚|前天|刚才|刚刚|那天|那次|那晚|上次|上回|上周|上个月|终于|总算|已经|结束|完毕')  # it speaks of something that has happened


def name_of(names, condition):
    from studio_logic import logic
    return logic().say('condition', condition, names[0])


def _too_soon(author, doc, rows, texts):
    """Posts and messages that speak of what only a later event tells: words that stand in one event alone, while they wait for an earlier one."""
    import mod_texts
    import studio_plot
    pairs = lambda text: {a + b for a, b in zip(text, text[1:]) if mod_texts.LETTER.match(a) and mod_texts.LETTER.match(b) and not {a, b} & mod_texts.SMALL}
    if not any(OVER.search(str(r.get('content') or '')) for t in ('KZoneContentCfg', 'PhoneMsgCfg', 'KZoneMessageBoardCfg') for r in rows.get(t, {}).values()):
        return []
    owner, at, out = {str(t): e for e in rows['EvtCfg'] for t in author._walk(doc, [int(t) for t in rows['EvtCfg'][e].get('talkId') or [] if isinstance(t, (int, float))])}, {}, []
    for table, key, text in texts:
        event = owner.get(key) if table == 'TalkCfg' else key if table in ('EvtCfg',) else None
        for pair in pairs(text) if event else ():
            at.setdefault(pair, set()).add(event)
    line, option = studio_plot.homes(doc)
    for table in ('KZoneContentCfg', 'PhoneMsgCfg', 'KZoneMessageBoardCfg'):
        for key, row in rows.get(table, {}).items():
            waits = {str(line(v) if got[0] in (3, 30) else option(v) if got[0] == 2 else v) for got in map(studio_plot.asked, row.get('cond') or []) if got and got[1] for v in got[2]}
            if len(waits) != 1 or not waits <= set(rows['EvtCfg']) or not OVER.search(str(row.get('content') or '')):
                continue
            event, said = next(iter(waits)), pairs(str(row.get('content') or ''))
            known = sum(event in at.get(pair, ()) for pair in said)
            for other in {next(iter(at[pair])) for pair in said if len(at.get(pair, ())) == 1} - {event}:
                words = {pair for pair in said if other in at.get(pair, ())}
                if len(words) > max(1, known) and int(event) in studio_plot.behind(doc, int(other)):
                    shown = sorted((w for w in words if len(at[w]) == 1), key=str(row['content']).find)
                    out.append({'table': table, 'id': int(key), 'hint': f'文字提到“{"”“".join(shown[:3])}”，只在“{rows["EvtCfg"][other].get("title")}”中出现，而出现条件是更早的“{rows["EvtCfg"][event].get("title")}”，可能发得太早。'})
    return out
