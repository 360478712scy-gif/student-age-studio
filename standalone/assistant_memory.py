"""助手的长期记忆：作者明确下的规矩，和从往来消息里归纳出的习惯。

存放在用户数据目录的 Assistant/memory.json，不随模组走。规矩只认作者的原话，习惯由助手归纳；两者都显示在对话和工坊设置里，
随时可以改、停用、删除或恢复。每个对话开头附上一次，变动之后再附一次。
"""
import contextlib
import json
import re
import shutil
import threading
import time
import uuid

import assistant_rules

KINDS = {'rule': '规矩', 'habit': '习惯'}
MOST = {'rule': 60, 'habit': 20}
HEAD = {'rule': '作者的规矩（必须遵守）。与作者本条消息冲突时，以本条消息为准：', 'habit': '作者的习惯（没有另外说明时照此做）：'}
LONG, ROOM, EVERY, GONE = 200, 1500, 8, 40  # 一条的字数、一次附上的总字数、满多少条消息归纳一次、留多少条删掉的供恢复
NAME = '长期记忆'
SHOWN = ('id', 'kind', 'text', 'said', 'scope', 'projectName', 'created', 'on')
REVIEW = ('习惯归纳：先完成作者本条消息的要求，再对照最近的往来，用 remember（kind 写 habit）记下一至三条稳定的习惯，例如常改的地方、偏好的篇幅、语气、演出和配乐习惯、用词。'
          '至少在两次要求中出现过的做法才算习惯，只针对某一处内容的要求不算。已有的不重复，没有新发现就不记，回复中不提及此事。')


def _line(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _plain(text):
    return re.sub(r'[\W_]+', '', str(text or '')).lower()


def _key(text):
    """判断内容是否相同。句中的标点要留着：“不用省略号”和“不用波浪号”可能只差一个符号。"""
    return re.sub(r'\s+', '', text).strip('。.！!；;，,').lower()


def _row(x):
    """一条能用的记忆；手改坏的条目单独略过，不影响其余。"""
    if not isinstance(x, dict) or str(x.get('kind')) not in KINDS or not x.get('id') or not isinstance(x.get('text'), str) or not _key(x['text']):
        return None
    was = [str(i) for i in x['was']] if isinstance(x.get('was'), list) else []
    return {'id': str(x['id']), 'kind': x['kind'], 'text': _line(x['text']), 'said': str(x.get('said') or ''), 'scope': str(x.get('scope') or 'all'), 'projectName': str(x.get('projectName') or ''),
            'created': x['created'] if isinstance(x.get('created'), (int, float)) else 0, 'on': x.get('on') is not False, **({'was': was} if was else {}), **({'cut': True} if x.get('cut') is True else {})}


def _told(r):
    return f"\n- {r['text']}{'' if r['scope'] == 'all' else '（仅本模组）'}〔{r['id']}〕"


def _fit(data, project):
    """(附上的条目, 放不下的编号)。规矩先占位置，其中本模组的和较新的在前。"""
    mine, kept, over, room = [r for r in data['rows'] if r['on'] and r['scope'] in ('all', project)] if data['on'] else [], [], [], ROOM - sum(map(len, HEAD.values())) - 40
    for r in sorted(mine, key=lambda r: (r['kind'] != 'rule', r['scope'] == 'all', -r['created'])):
        room -= len(_told(r))
        if over or room < 0:
            over.append(r['id'])
        else:
            kept.append(r)
    return kept, over


class Memory:
    def __init__(self, helper):
        self.helper, self.path, self.lock = helper, helper.root / 'memory.json', threading.RLock()

    # ── 文件 ──
    def _read(self):
        """每次都从磁盘读，另一个编辑器窗口刚记下的内容才不会被盖掉。
        读坏的文件当作没有，并留一份在旁边；只是暂时打不开时照常报错，否则下一次写入会把它清空。"""
        try:
            data = json.loads(self.path.read_text(encoding='utf-8-sig'))
        except FileNotFoundError:
            data = {}
        except (ValueError, RecursionError):
            data = {}
            with contextlib.suppress(OSError):
                shutil.copyfile(self.path, self.path.with_name('memory.json.damaged'))
        data = data if isinstance(data, dict) else {}
        listed = lambda k: data[k] if isinstance(data.get(k), list) else []
        rows, gone = ([r for r in map(_row, listed(k)) if r] for k in ('rows', 'gone'))
        return {'on': data.get('on') is not False, 'rows': sorted(rows, key=lambda r: r['created']), 'gone': gone,
                'heard': [x for x in listed('heard') if isinstance(x, list) and len(x) == 2 and re.fullmatch(r'[a-f0-9]{32}', str(x[0])) and isinstance(x[1], int)]}

    def _write(self, data):
        import assistant
        data['rows'].sort(key=lambda r: r['created'])
        assistant._write(self.path, json.dumps({**data, 'gone': data['gone'][:GONE]}, ensure_ascii=False, indent=1).encode('utf-8', 'replace'))

    def state(self, project=None):
        data = self._read()
        return {'on': data['on'], 'rows': [{k: r[k] for k in SHOWN} for r in data['rows']], 'over': _fit(data, project)[1]}

    def follow(self, project):
        """模组文件夹改名后编号随之改变，只用于该模组的条目改记新的编号。原编号仍可用的是另一个同名模组。"""
        def gone(scope):
            try:
                self.helper.server.store.project(scope)
            except self.helper.api.ApiError:
                return True
            return False
        with self.lock:
            data = self._read()
            mine = [r for r in data['rows'] if r['scope'] not in ('all', project.id) and r['projectName'] == project.name and gone(r['scope'])]
            for r in mine:
                r['scope'] = project.id
            if mine:
                self._write(data)

    # ── 增改 ──
    def _fail(self, text, status=400, code='invalid_request'):
        return self.helper.api.ApiError(text, status, code)

    def _scope(self, scope, row=None):
        if scope in (None, '', 'all'):
            return {'scope': 'all', 'projectName': ''}
        if row and row['scope'] == scope:  # 那个模组可能已经不在了
            return {}
        project = self.helper.server.store.project(scope)
        return {'scope': project.id, 'projectName': project.name}

    def _checked(self, text):
        text = _line(text)
        if not _key(text) or len(text) > LONG:
            raise self._fail(f'内容须为一句话，不超过 {LONG} 字。')
        return text

    def _full(self, rows, kind):
        if sum(r['kind'] == kind for r in rows) >= MOST[kind]:
            raise self._fail(f'{KINDS[kind]}最多 {MOST[kind]} 条，请先删除或合并内容相近的条目。', 409, 'full')

    def add(self, kind, text, said='', scope='all', replace=''):
        """记下一条，返回 (该条, 是否新记)。相同的内容只留一条，说法有变时由 replace 换掉原来的。"""
        text, where = self._checked(text), self._scope(scope)
        with self.lock:
            data = self._read()
            rows, same = data['rows'], [r for r in data['rows'] if _key(r['text']) == _key(text)]
            old = next((r for r in rows if r['id'] == replace), None)
            if replace and not old:
                raise self._fail(f'没有编号为 {replace} 的条目。', 404, 'not_found')
            if old and old['kind'] == 'rule' and kind == 'habit':
                raise self._fail('规矩只能依照作者的原话更改，不能换成归纳出的习惯。', 409, 'not_allowed')
            there = next((r for r in same if r is not old and r['scope'] in ('all', where['scope']) and (r['kind'] == 'rule' and r['on'] or kind == 'habit')), None)
            if there and not old:
                return there, False
            if kind == 'habit' and any(r.get('cut') and _key(r['text']) == _key(text) for r in data['gone']):
                raise self._fail('作者删除过这条习惯，不再记录。', 409, 'declined')
            # 归纳出的习惯不能挤掉同样内容的规矩；要换成的内容已经有了，就只去掉旧的
            out = [old] if there else [r for r in rows if r is old or r in same and where['scope'] in ('all', r['scope']) and (kind == 'rule' or r['kind'] == 'habit')]
            rest, used, ident = [r for r in rows if r not in out], {r['id'] for r in (*rows, *data['gone'])}, uuid.uuid4().hex[:6]
            while ident in used:
                ident = uuid.uuid4().hex[:6]
            now, last = round(time.time(), 3), max((r['created'] for r in (*rows, *data['gone'])), default=0)
            if last - 1 < now <= last:  # 同一毫秒里记下的也要分先后，删除再恢复才回得到原处
                now = round(last + .001, 3)
            row = there or {'id': ident, 'kind': kind, 'text': text, 'said': _line(said)[:LONG], **where, 'created': now, 'on': True, **({'was': [r['id'] for r in out]} if out else {})}
            if not there:
                self._full(rest, kind)
                rest.append(row)
            data['rows'], data['gone'] = rest, out + data['gone']
            self._write(data)
        self._tell(data['rows'])
        return row, not there

    def change(self, given):
        """工坊设置和对话卡片上的操作。返回与 state 相同的内容。"""
        action, ident = given.get('action'), str(given.get('id') or '')
        if given.get('scope') == 'mod':
            given = {**given, 'scope': given.get('project')}
        if action == 'add':
            if not self.add('rule', given.get('text'), scope=given.get('scope'))[1]:
                raise self._fail('已有相同的规矩。', 409, 'known')
            return self.state(given.get('project'))
        with self.lock:
            data = self._read()
            rows, gone = data['rows'], data['gone']
            row, back = (next((r for r in place if r['id'] == ident), None) for place in (rows, gone))
            known = lambda text, scope, but=None: any(r is not but and _key(r['text']) == _key(text) and r['scope'] in ('all', scope) for r in rows)
            if action == 'switch':
                data['on'] = bool(given.get('on', not data['on']))
            elif action not in ('edit', 'toggle', 'delete', 'restore'):
                raise self._fail('操作无效。')
            elif action == 'restore' and row or action == 'delete' and back and not row:
                pass  # 设置和对话两处都点过，后一次已无事可做
            elif action == 'restore' and back:
                # 与它互相替换过的不能同时有效
                away = [r for r in rows if r['id'] in back.get('was', ()) or ident in r.get('was', ())]
                data['rows'] = rows = [r for r in rows if r not in away]
                if known(back['text'], back['scope']):
                    raise self._fail('已有相同的内容，无需恢复。', 409, 'known')
                self._full(rows, back['kind'])
                rows.append({k: v for k, v in back.items() if k != 'cut'})
                data['gone'] = away + [r for r in gone if r is not back]
            elif not row:
                raise self._fail('该内容已不存在。', 404, 'not_found')
            elif action == 'delete':
                # 撤销一条换掉过别人的，原来的重新生效，否则作者下过的规矩会悄悄消失；设置里是逐条管理，只删这一条
                again = [] if given.get('only') else [r for r in gone if r['id'] in row.get('was', ()) and not r.get('cut')]
                data['rows'] = [r for r in rows if r is not row] + again
                data['gone'] = [{**row, 'cut': True}] + [r for r in gone if r not in again]
            elif action == 'toggle':
                row['on'] = bool(given.get('on', not row['on']))
            else:
                text, where = self._checked(given.get('text', row['text'])), self._scope(given['scope'], row) if 'scope' in given else {}
                if known(text, where.get('scope', row['scope']), row):
                    raise self._fail('已有相同的内容。', 409, 'known')
                row.update(**where, on=bool(given.get('on', row['on'])), **({'text': text, 'said': ''} if text != row['text'] else {}))  # 改过以后，原话不再对应
            self._write(data)
        self._tell(data['rows'])
        return self.state(given.get('project'))

    # ── 对话 ──
    def _tell(self, rows):
        with self.helper.lock:
            sessions = list(self.helper.sessions.values())
        for session in sessions:
            self.mark(session, rows)

    def mark(self, session, rows=None):
        """对话里的卡片跟着现状走：在设置中删掉的，卡片上也显示为已撤销。"""
        try:
            now = {r['id']: r for r in (self._read()['rows'] if rows is None else rows)}
        except OSError:
            return
        with session.lock:
            for n, item in enumerate(session.data['items']):
                if item['k'] == 'memory':
                    row = now.get(item['id'])
                    fresh = {**item, **({k: row[k] for k in ('kind', 'text', 'scope')} if row else {}), 'gone': row is None}
                    if fresh != item:
                        session.data['items'][n] = fresh
                        self.helper.publish({'s': session.id, 'i': n, 'item': fresh})

    def told(self, project):
        """随消息附上的内容；没有可附的为空。"""
        kept, over = _fit(self._read(), project)
        parts = [HEAD[kind] + ''.join(_told(r) for r in sorted(kept, key=lambda r: r['created']) if r['kind'] == kind) for kind in KINDS if any(r['kind'] == kind for r in kept)]
        return '\n'.join(parts + ([f'（另有 {len(over)} 条超出篇幅，未列出）'] if over else []))

    def heard(self, session):
        """又来了一条作者消息。已经满 EVERY 条时交出它们的位置，由这一条带上归纳习惯的提醒；两个对话同时进行时也只有一个拿到。"""
        try:
            with self.lock:
                data = self._read()
                if not data['on']:
                    return None
                due = data['heard'] if len(data['heard']) >= EVERY else None
                data['heard'] = ([] if due else data['heard']) + [[session.id, len(session.data['items'])]]
                self._write(data)
                return due
        except OSError as error:  # 记不下来也不耽误发消息
            self.helper.server.error_logs.write(error, operation='AI 助手：记忆')
            return None

    def missed(self, item):
        """带提醒的那条消息没有送到：下一条再提醒。"""
        with contextlib.suppress(OSError), self.lock:
            data = self._read()
            data['heard'] = (item.get('review') or []) + data['heard']
            self._write(data)

    def review(self, session, places):
        """归纳习惯的一行提醒。习惯要从多次对话里看出来，助手只见得到眼前这一次，所以附上作者在其他对话里的要求。"""
        files, said = {}, []
        for ident, n in places:
            if ident != session.id:
                with contextlib.suppress(OSError, ValueError, LookupError, TypeError):  # 对话可能已经删除
                    if ident not in files:
                        files[ident] = json.loads((self.helper.root / 'sessions' / (ident + '.json')).read_text(encoding='utf-8'))
                    text = _line(files[ident]['items'][n]['text'])
                    said.append(text if len(text) <= 80 else text[:80] + '……')
        no = [r['text'][:40] for r in self._read()['gone'] if r.get('cut') and r['kind'] == 'habit'][:6]
        quoted = lambda texts: ''.join(f'“{t}”' for t in texts if t)
        return REVIEW + (f'作者最近在其他对话中的要求：{quoted(said)}。' if any(said) else '') + (f'作者删除过、不再记录的习惯：{quoted(no)}。' if no else '')


def notes(assistant, session, item):
    """随这条消息附上的几行。"""
    data, out = session.data, []
    try:
        told, before = assistant.memory.told(data['project']), data.get('memory') or ''
        if told != before:
            data.setdefault('sent', {}).pop(NAME, None)
        if told and assistant_rules._fresh(session, [NAME]):
            out.append(('规矩与习惯有变动，以下面的为准。\n' if before and told != before else '') + told)
        elif before and not told:
            out.append('此前附上的规矩与习惯已由作者停用或删除，不再适用。')
        if told or before:
            data['memory'] = told
        if item.get('review'):
            out.append(assistant.memory.review(session, item['review']))
    except OSError as error:
        assistant.server.error_logs.write(error, operation='AI 助手：记忆')
    return out


# ── remember ──
def _error(text, code='error'):
    import studio_agent
    return studio_agent.AgentError(text, code=code)


def _said(session, said):
    """作者在本次对话里确实说过：去掉标点与空白后逐字包含。只摘两三个字说明不了什么，除非整条消息就这么短。"""
    said, items = _plain(said), session.data['items']
    words = [_plain(i.get('text')) for i in items if i['k'] == 'user'] + [_plain(i.get('answer')) for i in items if i['k'] == 'ask' and i.get('free')]
    return bool(said) and (said in words or len(said) >= 4 and any(said in w for w in words))


def remember(h, a):
    helper, s, memory, kind, said = h.assistant, h.session, h.assistant.memory, str(a.get('kind') or ''), str(a.get('said') or '')
    if s.stopping or s.deleted or not s.running:
        raise _error('本次回复已经结束，没有记下。', 'not_allowed')
    if not memory.state()['on']:
        raise _error('没有记下：作者关闭了长期记忆。作者要求记住时，说明可在“工坊设置 › 助手记忆”中开启。', 'not_allowed')
    if kind not in KINDS:
        raise _error('kind 须为 rule 或 habit。')
    quoted = _said(s, said)
    if kind == 'rule' and not quoted:
        raise _error('没有记下：said 须逐字摘录作者在本次对话中下这条规矩的原话。作者没有明确说过的，不能记为规矩。', 'not_said')
    if a.get('scope') == 'mod' and not s.data['project']:
        raise _error('编辑器中没有打开模组，scope 请写 all。')
    replace = str(a.get('replace') or '').strip('〔〕[] ')
    try:
        row, new = memory.add(kind, a.get('text'), said if quoted else '', s.data['project'] if a.get('scope') == 'mod' else 'all', replace)
    except helper.api.ApiError as error:
        if error.code not in ('full', 'not_found'):
            raise
        listed = '；'.join(f"{r['text']}〔{r['id']}〕" for r in memory.state()['rows'] if error.code == 'not_found' or r['kind'] == kind)
        raise _error((f'没有记下：{KINDS[kind]}已满 {MOST[kind]} 条。请把内容相近的合并为一句，replace 写被替换的编号，再次提交。' if error.code == 'full' else '没有记下：' + error.message) + f'现有条目：{listed or "无"}', error.code) from None
    if not new:
        return {'id': row['id'], 'answer': '已有相同的内容，没有重复记录。' + ('' if row['on'] else '该条目前由作者停用。')}
    helper._put(s, {'k': 'memory', **{k: row[k] for k in ('id', 'kind', 'text', 'scope')}, 'gone': False})
    return {'id': row['id'], 'answer': '已记下，并显示在对话中，作者可以撤销。回复中不必复述。'}


def tools():
    from assistant_tools import _tool
    return [_tool('remember', '记入长期记忆', '长期记忆附在以后的每次对话中。rule：作者明确下规矩时（“以后都……”“必须……”）当即记，said 逐字摘录原话，只针对眼前内容的要求不算。habit：收到归纳提醒时记。text 写一句可执行的做法。与已有条目相近或冲突时，replace 写其编号。',
                  {'kind': {'type': 'string', 'enum': list(KINDS)}, 'text': {'type': 'string'}, 'said': {'type': 'string'}, 'scope': {'type': 'string', 'enum': ['all', 'mod'], 'description': '只与本模组有关的写 mod'}, 'replace': {'type': 'string'}}, ['kind', 'text', 'scope'])]


CALLS = {'remember': {'run': remember, 'free': True}}
