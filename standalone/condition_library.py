"""Names of conditions and effects, and the sets an author keeps for reuse."""
import copy
import math
import threading
from pathlib import Path

FIELDS = {'condition': '触发条件', 'cond': '出现条件', 'check': '分支条件',
          'precondition': '选项限制', 'unlockCondition': '解锁条件'}


def text(value):
    if isinstance(value, list): value = next((v for v in value if isinstance(v, str)), '')
    return ' '.join(str(value or '').split())[:90]


def named_entries(premises):
    """The author's named premises, each as "reached" and "not reached", in the game's own spelling."""
    out = {}
    for p in premises.values():
        if not isinstance(p, dict) or not all(isinstance(p.get(k), int) for k in ('eventId', 'slot')): continue
        talk = p.get('talkId') if type(p.get('talkId')) is int else None
        for reached in (True, False):
            row = [3, 3 if reached else -3, talk] if talk is not None else [111, 1 if reached else 2, p['eventId'], p['slot'], 1 if reached else 0]
            out.setdefault(tuple(row), {'rows': [row], 'title': ('已达成：' if reached else '未达成：') + text(p.get('name') or '前提' + str(p.get('id', '')))})
    return list(out.values())


class UserConditionPresets:
    """Personal reusable groups, outside all mods and protected across app windows."""
    def __init__(self, path, api, convert=True):
        self.path, self.api = Path(path), api
        self.convert = convert  # old spellings are only known for conditions
        self.lock = threading.RLock()

    def validate_rows(self, rows):
        if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
            raise self.api.ApiError('组合为空，或超过 1000 条。')
        if any(not isinstance(row, list) or not 2 <= len(row) <= 256 or any(
            type(v) not in (int, float) or not math.isfinite(v) for v in row) for row in rows):
            raise self.api.ApiError('参数无效，请检查组合中的条目。')
        return copy.deepcopy(rows)

    def access(self, payload=None):
        import uuid
        from platform_support import lock_file, unlock_file
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.with_suffix('.lock').open('a+b') as handle:
                try:
                    lock_file(handle)
                except BlockingIOError as error:
                    raise self.api.ApiError('另一个窗口正在保存用户条件配置，请稍后重试。', 409, 'condition_busy') from error
                try:
                    data = self.api.read_json(self.path, {'entries': []})
                    if not isinstance(data, dict) or not isinstance(data.get('entries'), list):
                        raise self.api.ApiError('用户条件配置文件格式无效，未覆盖原文件。')
                    entries = data['entries']
                    from native_condition_migration import migrate_conditions
                    if not self.convert: migrate_conditions = lambda rows: (rows, 0, [])
                    converted, unresolved = 0, []
                    original = self.path.read_bytes() if self.path.exists() else None
                    for entry in entries:
                        if not isinstance(entry, dict): continue
                        rows, count, issues = migrate_conditions(entry.get('rows'))
                        if count: entry['rows'] = rows; converted += count
                        if issues: unresolved.append(str(entry.get('title') or entry.get('key') or '未命名配置'))
                    if payload is not None:
                        action = payload.get('action')
                        if action == 'save':
                            rows, count, issues = migrate_conditions(self.validate_rows(payload.get('rows')))
                            converted += count
                            if issues: unresolved.append(str(payload.get('title') or '新配置'))
                            title = payload.get('title', '')
                            if not isinstance(title, str) or len(title) > 120 or any(c in title for c in '\r\n'):
                                raise self.api.ApiError('配置名称最多 120 个字，不能换行。')
                            title = title.strip()
                            if not title:
                                number = 1
                                while any(e.get('title') == '配置'+str(number) for e in entries): number += 1
                                title = '配置'+str(number)
                            names = payload.get('premises', [])
                            if not isinstance(names, list) or len(names) > 1000:
                                raise self.api.ApiError('前提名称格式无效。')
                            clean = []
                            for item in names:
                                if not isinstance(item, dict) or type(item.get('eventId')) is not int or type(item.get('slot')) is not int or not isinstance(item.get('name'), str) or len(item['name']) > 120:
                                    raise self.api.ApiError('前提名称格式无效。')
                                if any(row[0] == 111 and len(row) == 5 and row[2:4] == [item['eventId'],item['slot']] for row in rows): clean.append(copy.deepcopy(item))
                            entries.append({'key': uuid.uuid4().hex, 'title': title, 'rows': rows, 'premises': clean})
                        elif action == 'delete':
                            key = payload.get('key')
                            if not any(e.get('key') == key for e in entries):
                                raise self.api.ApiError('该配置已被删除，请刷新后重试。', 404)
                            entries = [e for e in entries if e.get('key') != key]
                        else:
                            raise self.api.ApiError('不支持的配置操作。')
                    backup = None
                    if converted or payload is not None:
                        current = self.path.read_bytes() if self.path.exists() else None
                        if current != original:
                            raise self.api.ApiError('用户条件配置已被外部修改，请重新读取；原文件已保留。', 409, 'condition_busy')
                        if converted and original is not None:
                            backup = self.path.parent / 'ConditionPresetBackups' / (uuid.uuid4().hex + '.json')
                            self.api.atomic_write(backup, original)
                        self.api.atomic_write(self.path, self.api.json_bytes({**data, 'entries': entries}))
                    warnings = []
                    if converted: warnings.append('用户配置中已自动修复 ' + str(converted) + ' 条旧版条件。')
                    if unresolved:
                        warnings.append('这些用户配置含无法等价转换的旧版条件，已保留，请手动修改：' + '、'.join(unresolved[:5]) + ('等' if len(unresolved) > 5 else ''))
                    return {'entries': copy.deepcopy(entries), 'warnings': warnings,
                            **({'backup': str(backup)} if backup is not None else {})}
                finally:
                    unlock_file(handle)
