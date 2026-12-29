"""Complete, independent mod snapshots; separate from save transaction recovery."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import threading
import time
import uuid
from contextlib import contextmanager

from game_locator import settings_path
from platform_support import lock_file, unlock_file
from mod_copy import excluded_entry, stable_copy

MARKER = '.student-age-backup.json'
FORMAT = 'student-age-studio-backup-v1'
_LOCK = threading.RLock()


class ModBackups:
    def __init__(self, store, api, root=None):
        self.store, self.api = store, api
        self.location_path = settings_path().with_name('backup-location.json')
        self.fixed_root = root or os.environ.get('STUDIO_BACKUP_ROOT')
        from user_preferences import read
        chosen = (read(self.location_path) or {}).get('path') if not self.fixed_root else None
        self.root = Path(self.fixed_root or (chosen if isinstance(chosen, str) and chosen.strip() else settings_path().parent / 'ModBackups')).expanduser().resolve()

    @contextmanager
    def locked(self):
        with _LOCK:
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / '.backup.lock').open('a+b') as stream:
                try:
                    lock_file(stream)
                except BlockingIOError as error:
                    raise self.api.ApiError('另一个编辑器窗口正在处理模组备份，请稍后重试。', 409, 'backup_busy') from error
                try:
                    yield
                finally:
                    unlock_file(stream)

    def excluded(self, path):
        path = Path(path).resolve()
        return self.api.inside(path, self.root) or any((p / MARKER).is_file() for p in (path, *path.parents))

    def settings(self):
        from user_preferences import read
        config = read(self.root / 'settings.json')
        config = {'autoCleanup': True} if config is None else config
        # Backing up on every open copies the whole mod (hundreds of MB with art), which dominated open time;
        # it is opt-in. Manual backups are unaffected. Nothing is cleaned up by settings that cannot be read: they may forbid it.
        return {'path': str(self.root), 'autoCleanup': config.get('autoCleanup', False) is not False,
                'autoBackup': config.get('autoBackup', False) is True, 'limit': 5}

    def entries(self, folder):
        result = []
        if not folder.is_dir():
            return result
        for path in folder.iterdir():
            if path.name.startswith('.') or path.is_symlink() or not path.is_dir():
                continue
            try:
                data = self.api.read_json(path / MARKER, {})
                if data.get('format') == FORMAT and data.get('complete') is True and data.get('id') == path.name and isinstance(data.get('createdNs'), int):
                    result.append((path, data))
            except (OSError, ValueError, AttributeError, self.api.ApiError):
                continue
        return sorted(result, key=lambda row: (row[1]['createdNs'], row[0].name), reverse=True)

    def folder(self, project):
        key = hashlib.sha256(str(project.path).encode()).hexdigest()[:24]
        # Reuse the group after a title change, so the retention limit stays per mod.
        existing = sorted(p.name for p in self.root.glob('*--' + key) if p.is_dir() and not p.is_symlink())
        legacy = self.api.safe_path(self.root, key)
        if legacy.is_dir():
            return legacy
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', project.name)[:60].strip(' .') or '模组'
        return self.api.safe_path(self.root, existing[0] if existing else name + '--' + key)

    def glance(self):
        """For the start and the settings page: nothing is created, nobody is waited for, and a folder out of reach is said
        instead of raised. Choosing another one is only possible while the editor opens."""
        found = next((p for p in (self.root, *self.root.parents) if p.exists()), None)
        try:
            state = self.settings()
            reachable = found is not None and os.access(found, os.W_OK)
        except OSError:
            state, reachable = {'path': str(self.root), 'autoCleanup': True, 'autoBackup': False, 'limit': 5}, False
        return state if reachable else {**state, 'error': '备份文件夹无法访问。请连接所在的磁盘，或选择其他文件夹。'}

    def status(self, project_id=None):
        with self.locked():
            state = self.settings()
            if project_id:
                project = self.store.project(project_id)
                state['projectPath'] = str(self.folder(project))
                state['backups'] = [dict(data, path=str(path), modPath=str(path / 'mod')) for path, data in self.entries(self.folder(project))]
            return state

    def prune(self, folder):
        removed = 0
        for path, _ in self.entries(folder)[5:]:
            # Only our completed snapshots are eligible, never arbitrary folders.
            shutil.rmtree(path)
            removed += 1
        return removed

    def configure(self, payload):
        with self.store.lock, _LOCK:
            previous = self.root
            current = self.settings()
            enabled = payload.get('autoCleanup', current['autoCleanup'])
            if not isinstance(enabled, bool):
                raise self.api.ApiError('请选择是否自动清理旧备份。')
            auto_backup = payload.get('autoBackup', current['autoBackup'])
            if not isinstance(auto_backup, bool):
                raise self.api.ApiError('请选择是否在打开模组时自动备份。')
            path = payload.get('path', str(previous))
            if not isinstance(path, str) or not path.strip() or not Path(path).expanduser().is_absolute():
                raise self.api.ApiError('请填写备份文件夹的完整路径。')
            target = Path(path).expanduser().resolve()
            if target != previous:
                protected = [self.store.mods, self.store.workshop, self.store.game, *self.store.extra_mods]
                if any(self.api.inside(p, target) or self.api.inside(target, p) for p in protected):
                    raise self.api.ApiError('请选择游戏和模组目录以外的独立备份文件夹。')
                if any((p / MARKER).exists() for p in (target, *target.parents)):
                    raise self.api.ApiError('不能将已有的备份内容作为备份文件夹。')
            try:
                target.mkdir(parents=True, exist_ok=True)
                probe = target / ('.write-test-' + uuid.uuid4().hex)
                try:
                    with probe.open('xb') as stream:
                        stream.write(b'backup')
                finally:
                    probe.unlink(missing_ok=True)
                self.root = target
                with self.locked():
                    from user_preferences import latest
                    files = {target / 'settings.json': ('备份设置', {'autoCleanup': enabled, 'autoBackup': auto_backup})}
                    if 'path' in payload and not self.fixed_root:  # another switch says nothing about the folder, which may only be out of sight
                        files[self.location_path] = '备份位置', {'path': str(target)}
                    for file, (what, _) in files.items():
                        latest(file, self.api, what)
                    for file, (_, content) in files.items():
                        self.api.atomic_write(file, self.api.json_bytes(content))
                    removed = 0
                    # Moving location never cleans up existing snapshots in either folder.
                    if enabled and target == previous:
                        for folder in target.iterdir():
                            if re.fullmatch(r'(?:.+--)?[0-9a-f]{24}', folder.name) and folder.is_dir() and not folder.is_symlink():
                                removed += self.prune(folder)
                    return dict(self.settings(), removed=removed)
            except Exception:
                self.root = previous
                raise

    def copy_mod(self, source, target):
        def copy_dir(directory, destination, ancestors=()):
            resolved = directory.resolve()
            if resolved in ancestors or not self.api.inside(resolved, source):
                raise self.api.ApiError('模组中包含循环或指向模组外部的文件链接，无法制作独立备份。')
            destination.mkdir()
            for child in directory.iterdir():
                relative = child.relative_to(source).as_posix()
                if excluded_entry(child, source) or self.api.inside(child, self.root):
                    continue
                if not self.api.inside(child, source):
                    raise self.api.ApiError('模组文件指向外部位置，无法备份：' + relative)
                output = destination / child.name
                if child.is_dir():
                    copy_dir(child, output, (*ancestors, resolved))
                elif child.is_file():
                    stable_copy(child, output)
                else:
                    raise self.api.ApiError('无法读取需要备份的模组文件：' + relative)
        copy_dir(source, target)

    def create(self, payload):
        kind, request_id = payload.get('kind', 'manual'), payload.get('requestId')
        if kind not in {'automatic', 'manual'} or not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', request_id):
            raise self.api.ApiError('备份请求无效，请重试。')
        if kind == 'automatic' and not self.settings()['autoBackup']:
            return {'skipped': True}
        with self.store.lock, self.locked():
            project = self.store.project(payload.get('projectId'), writable=True)
            folder = self.folder(project)
            for path, data in self.entries(folder):
                if data.get('requestId') == request_id:
                    return dict(data, path=str(path), modPath=str(path / 'mod'))
            config = self.settings()
            folder.mkdir(parents=True, exist_ok=True)
            # A hard kill (power loss, kill -9) skips the except-cleanup below
            # and leaves .pending-* behind forever. Sweep only stale ones.
            try:
                cutoff = time.time() - 24 * 3600
                for stale in folder.iterdir():
                    if (stale.name.startswith('.pending-') and stale.is_dir()
                            and not stale.is_symlink() and stale.stat().st_mtime < cutoff):
                        shutil.rmtree(stale, ignore_errors=True)
            except OSError:
                pass
            stamp = time.strftime('%Y-%m-%d_%H-%M-%S') + '-' + ('自动' if kind == 'automatic' else '手动') + '-' + uuid.uuid4().hex[:12]
            pending, target = folder / ('.pending-' + stamp), folder / stamp
            data = {'format': FORMAT, 'id': stamp, 'complete': True, 'kind': kind, 'requestId': request_id,
                    'createdNs': time.time_ns(), 'createdAt': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'projectId': project.id, 'name': project.name, 'source': str(project.path)}
            try:
                pending.mkdir()
                lock_path = self.api.safe_path(project.path, 'StudentAgeStudio/.save.lock')
                lock_path.parent.mkdir(parents=True, exist_ok=True)
                with lock_path.open('a+b') as stream:
                    try:
                        lock_file(stream, blocking=False)
                    except (BlockingIOError, PermissionError):
                        raise self.api.ApiError('另一个编辑器窗口正在保存这个模组。可创建独立副本后继续编辑。', 409, 'project_busy')
                    try:
                        self.copy_mod(project.path, pending / 'mod')
                    finally:
                        unlock_file(stream)
                self.api.atomic_write(pending / MARKER, self.api.json_bytes(data))
                (pending / '备份说明.txt').write_text('模组：' + project.name + '\n时间：' + data['createdAt'] + '\n类型：' + ('开始编辑时自动备份' if kind == 'automatic' else '手动备份') + '\n\nmod 文件夹内是完整模组。需要恢复时，关闭编辑器，把 mod 文件夹复制到本地 Mods 目录并重新命名，再打开编辑器。\n', encoding='utf-8')
                pending.rename(target)
            except Exception:
                if pending.exists():
                    shutil.rmtree(pending)
                raise
            warning = None
            if config['autoCleanup']:
                try:
                    self.prune(folder)
                except OSError:
                    warning = '备份已完成，但旧备份未能全部清理，请检查备份文件夹权限。'
            return dict(data, path=str(target), modPath=str(target / 'mod'), warning=warning)
