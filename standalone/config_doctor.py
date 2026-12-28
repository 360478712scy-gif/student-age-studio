"""Read-only diagnosis and explicit, backed-up safe JSON separator repair."""
import hashlib
import json
import re
import asset_package_repair
import wording


def inspect(store, project_id, api):
    project = store.project(project_id)
    revision = store.revision(project)
    digest = hashlib.sha256()
    issues, changes = [], {}
    files = store.json_document_files(project)
    # A damaged manifest must not disable the JSON repair tool itself.
    try:
        manifest = json.loads((project.path / 'manifest.json').read_text(encoding='utf-8-sig'),
                              object_pairs_hook=asset_package_repair._object)
        dependencies = not isinstance(manifest, dict) or bool(manifest.get('dependencies'))
    except (OSError, ValueError, UnicodeError, RecursionError):
        dependencies = True
    for relative, path in files.items():
        digest.update(relative.encode('utf-8'))
        try:
            if path.stat().st_size > store.JSON_SOURCE_LIMIT:
                digest.update(str(path.stat().st_size).encode())
                issues.append({'path':relative,'message':'文件超过内置文本检查范围，请用外部编辑器检查。','fixable':False})
                continue
            data = path.read_bytes()
            digest.update(data)
            text = data.decode('utf-8-sig')
            kept = []
            analysis = api.analyze_json_text(text, keep=kept)
            if not analysis['valid']:
                repair = api.analyze_json_text(text, repair=True)
                fixable = bool(repair['valid'] and repair['fixes'])
                message = '；'.join('第 %s 行第 %s 列：%s' % (e['line'], e['col'], e['message']) for e in analysis['errors'])
                issues.append({'path':relative,'message':message,'fixable':fixable,'action':('补齐 %s 处缺失逗号'%len(repair['fixes'])) if fixable else '无法可靠自动修复，请打开 JSON 定位修改。'})
                if fixable:
                    changes[relative] = (b'\xef\xbb\xbf' if data.startswith(b'\xef\xbb\xbf') else b'') + repair['text'].encode('utf-8')
                continue
            if relative.startswith('Cfgs/') and path.name in asset_package_repair.FIELDS:
                try:
                    patched, count = asset_package_repair.rewrite(data, path.name, project.package,
                        lambda name: asset_package_repair.existing_asset(store, project, name), dependencies=dependencies)
                    if patched is not None:
                        changes[relative] = patched
                        issues.append({'path':relative, 'message':'发现 %s 处素材引用仍使用旧包标识，但对应文件就在当前模组内。' % count,
                            'fixable':True, 'action':'备份后将素材路径的包标识改为当前模组的“%s”；不移动或删除资源。' % project.package})
                except (ValueError, api.ApiError) as error:
                    wording.keep(error, '检查配置文件：'+relative)
                    issues.append({'path':relative, 'message':'无法安全检查素材路径：'+wording.why(error)+'。', 'fixable':False})
            # Known table naming is separate from auxiliary mappings such as CustomKeyMap.
            if relative.startswith('Cfgs/') and path.name.endswith('Cfg.json'):
                rows=kept[0] if kept else json.loads(api.compatible_json(text),strict=False)
                try: api.validate_map(rows,path.name,allow_zero=True)
                except api.ApiError as error:
                    issues.append({'path':relative,'message':error.message,'fixable':False,'action':'键与行编号不一致，无法自动判断，已保留原文，请在 JSON 中修改。'})
        except (OSError, UnicodeError, ValueError, RecursionError) as error:
            wording.keep(error, '检查配置文件：'+relative)
            issues.append({'path':relative,'message':'无法读取：'+wording.why(error)+'。','fixable':False})
    if revision != store.revision(project):
        raise api.ApiError('检查期间模组发生变化，请重新检查。',409,'conflict')
    return {'revision':revision,'scanToken':digest.hexdigest(),'filesChecked':len(files),'issues':issues,'repairable':len(changes),'readOnly':project.readonly}, changes


def mend(text, api, limit=200):
    """A damaged table made readable without guessing at its content: (text, what was done), or (None, []). A separator that is
    missing before the next field or row, brackets that were never closed at the end, and closing ones too many."""
    field, done, bom = re.compile(r'"(?:\\.|[^"\\])*"[ \t\r\n]*:'), [], text.startswith('\ufeff')
    text = text.lstrip('\ufeff')
    for _ in range(limit):
        found = api.analyze_json_text(text)
        if found['valid']:
            return ('\ufeff' if bom else '') + text, done
        error, plain = found['errors'][0], api.strip_json(text)  # every character of the copy stands where it stood
        at, raw = error['pos'], error['raw']
        start = len(plain[:at].rstrip())
        if raw.startswith("Expecting ',' delimiter") and (field.match(plain, at) or plain[at:at + 1] in ('{', '[')) and at < len(plain):
            text, done = text[:start] + ',' + text[start:], [*done, f'第 {error["fixLine"]} 行补上逗号']
        elif raw.startswith('Extra data') and not plain[at:].strip(' \t\r\n}],'):
            text, done = text[:at].rstrip() + '\n', [*done, f'第 {error["line"]} 行去掉多余的括号']
        elif at >= len(plain.rstrip()):  # the end of the file came too early: close what is still open
            open_, quoted, escaped = [], False, False
            for c in plain:
                if quoted:
                    quoted, escaped = escaped or c != '"', not escaped and c == '\\'
                elif c == '"':
                    quoted = True
                elif c in '{[':
                    open_.append('}' if c == '{' else ']')
                elif c in '}]' and open_:
                    open_.pop()
            if quoted or not open_:
                return None, []
            text, done = text.rstrip().rstrip(',') + ''.join(reversed(open_)) + '\n', [*done, '在文件结尾补上括号']
        else:
            return None, []
    return None, []


def check(store,payload,api):
    with store.lock:
        result,_=inspect(store,payload.get('projectId'),api)
        return result


def repair(store,payload,api):
    with store.lock:
        project=store.project(payload.get('projectId'),writable=True)
        result,changes=inspect(store,project.id,api)
        if payload.get('revision') != result['revision'] or payload.get('scanToken') != result['scanToken']:
            raise api.ApiError('检查后的文件已经变化，请重新检查再修复。',409,'conflict')
        if not changes:return {**result,'fixed':[],'backup':None}
        backup=store.commit(project,changes,result['revision'],raw=True)
        after,_=inspect(store,project.id,api)
        return {**after,'fixed':list(changes),'backup':backup}
