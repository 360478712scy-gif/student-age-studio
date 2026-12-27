"""Immutable dialogue pages. Never writes a Mod or owns drafts.

Opening a story sends the window every line without its full text; the text follows in pages of a hundred.
The existing loader stays the only authority on what a line is: each row it returns is written once to a disposable
file, and pages seek complete records in there, not in the source file. Building takes a single pass over those rows.
Only the authenticated server selects source paths; clients pass opaque tokens.
"""
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
import uuid
import zlib

from platform_support import file_fingerprint

VERSION = 2
PAGE_SIZE = 100
MAX_PAGE_BYTES = 2 * 1024 * 1024
KEEP_DAYS = 7
WHOLE = 6  # snapshots kept ready to open again
RESTING, RESTING_BYTES = 40, 400 * 1024 * 1024  # older ones whose lines can still be read


class SegmentError(ValueError):
    pass


def strict_rows(raw):
    """The rows of a dialogue table whose structure is beyond doubt. Doubled numbers, comments, trailing commas and
    rows that disagree with their number raise: such a file is read by the tolerant loader instead. Line breaks and
    other control characters inside a text are fine: the game's own writer leaves them in."""
    def pairs(items):
        row = dict(items)
        if len(row) != len(items):
            raise SegmentError('JSON 存在重复键')
        return row

    def constant(value):
        raise SegmentError('JSON 数值无效：' + value)
    rows = json.loads(raw.decode('utf-8-sig').replace('\r\n', '\n'), strict=False, object_pairs_hook=pairs, parse_constant=constant)
    if not isinstance(rows, dict):
        raise SegmentError('对话表结构不完整')
    for key, row in rows.items():
        if not key.isascii() or not key.isdecimal() or key[0] == '0' and key != '0' or int(key) > 2147483647:
            raise SegmentError('对话表编号无效')
        if not isinstance(row, dict) or type(row.get('id')) is not int or row['id'] != int(key):
            raise SegmentError('对话表键与行内编号不一致')
    return rows


_PLAIN = (int, float, str, bool)
_encode = json.JSONEncoder(ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode


def common_values(rows):
    """For each field the value most lines have, judged on a sample. It is sent once instead of with every line."""
    votes = {}
    for number, row in enumerate(rows.values()):
        if number >= 400:
            break
        for field, value in row.items():
            if field not in ('content', 'id') and (value is None or value == [] or value == {} or type(value) in _PLAIN):
                bucket = votes.setdefault(field, {})
                key = (type(value), repr(value))
                bucket[key] = (bucket.get(key, (0,))[0] + 1, value)
    return {field: max(bucket.values(), key=lambda item: item[0])[1] for field, bucket in votes.items()}


def packed_rows(rows, take=None):
    """What the window gets of every line: all fields except the text, plus the first words of it.

    Field lists repeat, so each distinct list is sent once in fieldSets. Values equal to recordDefaults are left out;
    the window puts them back. take(key, bytes) receives every complete line as JSON."""
    defaults = common_values(rows)
    kinds = {field: type(value) for field, value in defaults.items()}
    sets, index, packed = [], {}, {}
    for key, row in rows.items():
        fields = tuple(row)
        number = index.get(fields)
        if number is None:
            number = index[fields] = len(sets)
            sets.append(list(fields))
        record = {field: value for field, value in row.items()
                  if field != 'content' and not (field in kinds and type(value) is kinds[field] and value == defaults[field])}
        text = row.get('content') or ''
        text = text if type(text) is str else str(text)
        packed[key] = {'record': record, 'excerpt': text[:80], 'hasText': bool(text.strip()), 'fieldSet': number}
        if take is not None:
            take(key, _encode(row).encode('utf-8'))
    return {'fieldSets': sets, 'recordDefaults': defaults, 'summaries': packed}


class Generation:
    """Trusted in-process index plus checked immutable disk records.

    Generations are not restored from an untrusted/partially written manifest.
    A server restart builds a new generation. No cleanup can discard user edits.
    """
    def __init__(self, root, identity, loaded, check):
        self.identity = identity
        self.generation = uuid.uuid4().hex
        self.check = check
        self.entries = {}
        self.metrics = {'readBytes': 0, 'parsedRows': 0}
        self.search_cache, self.texts, self.used = {}, None, time.time()
        # Only ever encoded for the window or read; nothing writes into it.
        self.metadata = {k: v for k, v in loaded.items() if k != 'talks'}
        self.event_ids = {key: [] for key in loaded.get('events', {})}
        for key, owners in loaded.get('talkOwners', {}).items():
            for event in owners:
                self.event_ids.setdefault(str(event), []).append(key)
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix='.building-', dir=root))
        self.path = root / self.generation
        try:
            with (temporary / 'records.json').open('wb') as stream:
                at = 0

                def take(key, body):
                    nonlocal at
                    stream.write(body)
                    stream.write(b'\n')
                    self.entries[key] = (at, len(body), zlib.crc32(body))
                    at += len(body) + 1
                self._packed = packed_rows(loaded['talks'], take)
            # Lets the cleanup of a mod that is no longer read find its folder.
            (temporary / 'index.json').write_text(json.dumps({'version': VERSION, 'identity': identity}, ensure_ascii=False), encoding='utf-8')
            self.check()
            os.rename(temporary, self.path)
            self.file_identity = file_fingerprint(self.path / 'records.json')
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            shutil.rmtree(self.path, ignore_errors=True)
            raise

    def intact(self):
        return file_fingerprint(self.path / 'records.json') == self.file_identity

    def validate(self):
        # This immutable snapshot is the open document/undo base. External disk
        # edits must not prevent reading its untouched pages to finish a draft.
        # Current project identity is checked by get(); live revisions are still
        # checked by save/commit. Building a new snapshot retains self.check().
        if not self.intact():
            raise SegmentError('分段缓存已变化，请重新载入；已有草稿请保留')
        if time.time() - self.used > 3600:  # still in use: another editor's cleanup leaves it alone
            self.used = time.time()
            os.utime(self.path)

    def descriptor(self):
        self.validate()
        return {**self.metadata, 'warnings': list(self.metadata.get('warnings') or []), 'segmentedTalks': {
            'version': 1, 'generation': self.generation, 'ids': list(self.entries), 'pageSize': PAGE_SIZE,
            'eventIds': self.event_ids, **self._packed}}

    def packed(self):
        return self._packed

    def rows(self, keys):
        """Complete lines, checked against what was written."""
        with (self.path / 'records.json').open('rb') as stream:
            for key in keys:
                offset, length, expected = self.entries[key]
                stream.seek(offset)
                body = stream.read(length)
                if len(body) != length or zlib.crc32(body) != expected:
                    raise SegmentError('对话缓存区段损坏')
                yield key, body

    def page(self, requested):
        if not isinstance(requested, list) or len(requested) > PAGE_SIZE:
            raise SegmentError('每次最多读取 100 条对话')
        if any(not isinstance(key, str) or key not in self.entries for key in requested):
            # Missing is a distinct error, not an empty successful row.
            raise SegmentError('请求了目录中不存在的对话')
        requested = list(dict.fromkeys(requested))
        self.validate()
        result, used, wanted = [], 0, []
        for key in requested:
            length = self.entries[key][1]
            if wanted and used + length > MAX_PAGE_BYTES:
                break
            wanted.append(key)
            used += length
        for key, body in self.rows(wanted):
            row = json.loads(body)
            if not isinstance(row, dict) or type(row.get('id')) is not int or row['id'] != int(key):
                raise SegmentError('对话缓存编号不一致')
            result.append([key, body.decode('utf-8')])
        self.validate()
        self.metrics['readBytes'] += used
        self.metrics['parsedRows'] += len(result)
        return {'generation': self.generation, 'revision': self.source_state['revision'] if hasattr(self, 'source_state') else self.identity['revision'],
                'rows': result, 'remaining': requested[len(result):],
                'readBytes': used, 'parsedRows': len(result)}

    def spoken(self):
        """(id, text, speaker) of every line, made when somebody searches for the first time."""
        if self.texts is None:
            persons, texts = (self.metadata or {}).get('persons', {}), []
            for key, body in self.rows(self.entries):
                row = json.loads(body)
                who = [(persons.get(str(i)) or {}).get('name') or ('主角' if i == 0 else '人物 ' + str(i)) for i in (row.get('roleIds') or []) if isinstance(i, int) and i >= 0]
                texts.append((key, str(row.get('content') or ''), str(row.get('roleName') or '、'.join(map(str, who)) or '旁白')))
            texts.sort(key=lambda item: int(item[0]))
            self.texts = texts
        return self.texts

    def search(self, query, offset=0, limit=PAGE_SIZE, content_only=False, body_only=False):
        if not isinstance(query, str) or len(query) > 2000 or type(offset) is not int or offset < 0:
            raise SegmentError('搜索参数无效')
        if type(limit) is not int or not 1 <= limit <= PAGE_SIZE:
            raise SegmentError('搜索页大小无效')
        self.validate()
        cache_key = (query, bool(content_only), bool(body_only))
        if cache_key not in self.search_cache:
            from segment_search import matches
            self.search_cache[cache_key] = [key for key, content, who in self.spoken() if matches(query, None if body_only else key, content, None if content_only or body_only else who)]
            while len(self.search_cache) > 8:
                self.search_cache.pop(next(iter(self.search_cache)))
        found = self.search_cache[cache_key]
        return {'generation': self.generation, 'ids': found[offset:offset + limit],
                'nextOffset': offset + limit if len(found) > offset + limit else None}

    def rest(self):
        """Keep only what reading a line takes. A window that has not been looked at for a while still holds this snapshot
        as the base of its unsaved work; without the lines it could neither save nor write a draft."""
        self.metadata, self._packed, self.texts, self.event_ids = None, None, None, {}
        self.search_cache.clear()

    @property
    def resting(self):
        return self.metadata is None

    def close(self):
        shutil.rmtree(self.path, ignore_errors=True)


def sweep(root):
    """Snapshots of earlier runs are never opened again. A week leaves those of a second editor window alone."""
    try:
        for entry in list(os.scandir(root)):
            if entry.is_dir(follow_symlinks=False) and time.time() - entry.stat(follow_symlinks=False).st_mtime > KEEP_DAYS * 86400:
                shutil.rmtree(entry.path, ignore_errors=True)
    except OSError:
        pass


class SegmentService:
    """Bounded immutable sessions; existing full-table transactions stay intact."""
    def __init__(self, store, backend):
        self.store, self.backend = store, backend
        self.generations, self.swept = {}, False
        self.request_context = threading.local()

    def story_fingerprints(self, project):
        # A feature save may change ItemCfg without changing the open story.
        # Track every table the story loader uses, plus all editor metadata.
        from storage_paths import game_cache
        tables = {*self.backend.TABLES.values(), 'AudioCfg.json'}
        paths = [path for path in self.store.revision_paths(project)
                 if not path.relative_to(project.path).as_posix().startswith('Cfgs/') or path.name in tables]
        paths.append(game_cache(self.store.game) / 'game-catalog.json')
        return tuple((str(path), file_fingerprint(path) if path.exists() else None) for path in paths)

    def refresh_revision(self, project_id, token, expected):
        with self.store.lock:
            project = self.store.project(project_id)
            revision = self.store.revision(project)
            result = {'projectId': project.id, 'revision': revision, 'unchangedStory': False}
            generation = self.touch(token)
            if (not generation or project.original_mode
                    or generation.identity['path'] != str(project.path.resolve())
                    or generation.identity['originalMode'] != project.original_mode
                    or getattr(generation, 'document_revision', None) != expected):
                return result
            if getattr(generation, 'story_fingerprints', None) != self.story_fingerprints(project):
                return result
            # Do not accept corrupt cache files when advancing an unrelated revision.
            try:
                intact = generation.intact()
            except OSError:
                intact = False
            if not intact: return result
            if self.store.revision(project) != revision:
                raise self.backend.ApiError('检查时模组发生变化，请重试。', 409, 'conflict')
            generation.source_state['revision'] = revision
            generation.document_revision = revision
            result['unchangedStory'] = True
            return result

    def open(self, project_id, original_events=()):
        b = self.backend
        original_events = sorted({str(int(i)) for i in original_events if str(i).isdigit()})
        with self.store.lock:
            project = self.store.project(project_id)
            revision = self.store.revision(project)
            identity = {'path': str(project.path.resolve()), 'revision': revision,
                        'originalMode': project.original_mode, 'language': 'zh-cn', 'version': VERSION,
                        'originalEvents': original_events if project.original_mode else []}
            for token, generation in list(self.generations.items()):
                # A window's own save moves the guard on while the snapshot keeps its first content. When the files
                # later return to that first state, the snapshot is right but its guard is not: build a new one.
                if not generation.resting and generation.identity == identity and generation.source_state['revision'] == revision:
                    try:
                        self.touch(token)
                        return generation.descriptor()
                    except (SegmentError, OSError):
                        # Only an explicit reopen rebuilds. A page failure never
                        # silently changes a draft's baseline or generation.
                        self.generations.pop(token).close()
            source = b.safe_path(project.path, 'Cfgs/zh-cn/TalkCfg.json')
            before = file_fingerprint(source) if source.exists() else None
            try:
                raw = source.read_bytes() if source.exists() else b'{}'
            except MemoryError:
                raise b.ApiError('读取对话时系统内存不足，请释放内存后重试：' + str(source), 503, 'file_memory')
            # Cold only: the existing loader resolves catalog overrides, retained
            # ownership and audio. No shortened table is ever passed to it, only the one just parsed.
            try:
                parsed = {'talks': strict_rows(raw)}
            except ValueError:  # written by another tool, with a slip the game overlooks: the tolerant loader says what is in it
                parsed = None
            loaded = self.store.load(project_id, original_events, parsed=parsed)
            if loaded.get('unreadableTables', {}).get('talks'):
                raise SegmentError(loaded['unreadableTables']['talks'])

            source_state = {'fingerprint': before, 'revision': revision}
            def check():
                current = self.store.project(project_id)
                if (str(current.path.resolve()) != identity['path']
                        or current.original_mode != identity['originalMode']
                        or (file_fingerprint(source) if source.exists() else None) != source_state['fingerprint']
                        or self.store.revision(current) != source_state['revision']):
                    raise b.ApiError('模组已变化，分段底稿已过期；已有草稿请保留。', 409, 'conflict')

            check()
            from storage_paths import cache_root
            cache = (cache_root() / 'TalkSegments' / 'v1').resolve()
            if cache.is_relative_to(project.path.resolve()):
                raise SegmentError('分段缓存目录不能放在模组内部')
            if not self.swept:
                self.swept = True
                threading.Thread(target=sweep, args=(cache,), daemon=True).start()
            generation = Generation(cache, identity, loaded, check)
            generation.source_state = source_state
            generation.document_revision = revision
            generation.story_fingerprints = self.story_fingerprints(project)
            check()
            self.generations[generation.generation] = generation
            self.make_room()
            return generation.descriptor()

    def make_room(self):
        older = list(self.generations)[:-WHOLE]
        for token in older:
            if not self.generations[token].resting:
                self.generations[token].rest()
        size = lambda token: sum(entry[1] for entry in self.generations[token].entries.values())
        total = sum(map(size, older))
        while older and (len(older) > RESTING or total > RESTING_BYTES):
            token = older.pop(0)
            total -= size(token)
            self.generations.pop(token).close()

    def touch(self, token):
        """The least recently used snapshot is dropped first, never the one a window is working with."""
        generation = self.generations.pop(token, None) if isinstance(token, str) else None
        if generation: self.generations[token] = generation
        return generation

    def get(self, project_id, token):
        generation = self.touch(token)
        project = self.store.project(project_id)
        if (not generation or generation.identity['path'] != str(project.path.resolve())
                or generation.identity['originalMode'] != project.original_mode):
            raise self.backend.ApiError('分段底稿已过期，请保留草稿并重新打开。', 409, 'conflict')
        generation.validate()
        return generation

    def saved(self, project, token, revision, *, story_saved=False):
        """Keep a session's immutable undo base readable after its own commit.

        A new open builds a fresh generation. Only this server's successful save
        can advance the guard; an external change always rejects the old token.
        """
        generation = self.touch(token)
        if not generation or self.store.revision(project) != revision:
            return False
        source = self.backend.safe_path(project.path, 'Cfgs/zh-cn/TalkCfg.json')
        if story_saved:
            generation.story_fingerprints = self.story_fingerprints(project)
            generation.document_revision = revision
        generation.write_epoch = getattr(generation, 'write_epoch', 0) + 1
        generation.source_state.update(revision=revision,
                                       fingerprint=file_fingerprint(source) if source.exists() else None)
        return True
