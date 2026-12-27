"""Small OS boundary for local locking, workers, and revealing exported files."""
import contextlib
import os
import errno
import stat as stat_mode
import subprocess
import sys
import threading
import time
from pathlib import Path
if os.name == 'nt':
    import msvcrt
else:
    import fcntl

_metadata_api = None


def same_bundle(saved, path):
    """Whether a file of the game still holds what was read from it. `saved`: 'size:time' at that moment.

    Unity writes a mark of the content into the name of a bundle, so the name and the size settle it. The time does not count
    then: checking the game's files, moving the game or copying it to another disk changes nothing in the bundle."""
    import re
    path = Path(path)
    stat = path.stat()
    size, _, time = str(saved or '').partition(':')
    return size == str(stat.st_size) and (bool(re.search(r'_[0-9a-f]{32}\.bundle$', path.name)) or time == str(stat.st_mtime_ns))


def file_fingerprint(path):
    path = Path(path)
    stat, entry = path.stat(), path.lstat()
    changed = stat.st_ctime_ns
    if sys.platform == 'win32':
        # Python 3.12's Windows st_ctime is the creation time. Use NTFS's
        # ChangeTime so same-size edits that restore mtime still invalidate.
        # https://learn.microsoft.com/windows/win32/api/winbase/ns-winbase-file_basic_info
        import ctypes
        from ctypes import wintypes
        global _metadata_api
        if _metadata_api is None:
            class BasicInfo(ctypes.Structure):
                _fields_ = [('created', ctypes.c_longlong), ('accessed', ctypes.c_longlong),
                            ('written', ctypes.c_longlong), ('changed', ctypes.c_longlong), ('attributes', wintypes.DWORD)]
            library = ctypes.WinDLL('kernel32', use_last_error=True)
            library.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            library.CreateFileW.restype = wintypes.HANDLE
            library.GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            library.GetFileInformationByHandleEx.restype = wintypes.BOOL
            library.CloseHandle.argtypes = [wintypes.HANDLE]
            _metadata_api = library, BasicInfo
        library, BasicInfo = _metadata_api
        # Directory handles require FILE_FLAG_BACKUP_SEMANTICS too.
        flags = 0x02000000 if stat_mode.S_ISDIR(stat.st_mode) else 0
        handle = library.CreateFileW(str(path), 0x80, 7, None, 3, flags, None)
        # Unusual file systems can decline basic metadata: safely bypass caching.
        changed = time.monotonic_ns()
        if handle not in (None, ctypes.c_void_p(-1).value):
            try:
                info = BasicInfo()
                if library.GetFileInformationByHandleEx(handle, 0, ctypes.byref(info), ctypes.sizeof(info)) and info.changed:
                    changed = info.changed
            finally:
                library.CloseHandle(handle)
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, changed, entry.st_ino, entry.st_mode)


# A peer process that never releases a lock must not freeze the editor forever.
# Callers turn BlockingIOError into a retryable message instead.
LOCK_TIMEOUT = 30.0


def _lock_deadline(timeout):
    # float('inf') keeps a caller that truly needs to wait working, without a branch
    # in the retry loop: every comparison against it stays false.
    return time.monotonic() + timeout


def _lock_retry_pause(deadline, error, message):
    if time.monotonic() >= deadline:
        raise BlockingIOError(message) from error
    time.sleep(.05)


def lock_file(stream, blocking=True, timeout=None):
    """Acquire an exclusive lock, never waiting longer than `timeout` seconds.

    blocking=False keeps the previous immediate failure; blocking=True now fails with
    BlockingIOError once the deadline passes instead of spinning forever, so a peer
    that stopped responding becomes a retryable message instead of a frozen editor.
    timeout=None uses LOCK_TIMEOUT; pass float('inf') to wait without a deadline.
    """
    if timeout is None:
        timeout = LOCK_TIMEOUT
    if os.name != 'nt':
        if not blocking:
            return fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        deadline = _lock_deadline(timeout)
        while True:
            try:
                return fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK): raise
                _lock_retry_pause(deadline, error, 'Another editor has held this file lock too long')
    stream.seek(0, os.SEEK_END)
    if stream.tell() == 0:
        stream.write(b'\0'); stream.flush()
    deadline = _lock_deadline(timeout)
    while True:
        stream.seek(0)
        try:
            return msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK): raise
            if not blocking:
                raise BlockingIOError('Another editor holds this file') from error
            _lock_retry_pause(deadline, error, 'Another editor has held this file lock too long')


def unlock_file(stream):
    if os.name == 'nt':
        stream.seek(0); msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def worker_command(script, game):
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--extract', Path(script).stem, '--game', str(game)]
    return [sys.executable, str(script), '--game', str(game)]


def process_options(quiet=False):
    """quiet: background work that must not slow down the window or the game."""
    if os.name != 'nt': return {}
    return {'creationflags': subprocess.CREATE_NO_WINDOW | (subprocess.BELOW_NORMAL_PRIORITY_CLASS if quiet else 0)}


def quiet_command(command):
    """The same for macOS and Linux, where the priority is part of the command."""
    return command if os.name == 'nt' or not os.path.exists('/usr/bin/nice') else ['/usr/bin/nice', '-n', '10', *command]


def reveal_file(path):
    if os.name == 'nt':
        subprocess.Popen(['explorer.exe', '/select,', str(Path(path).resolve())], **process_options())
    elif sys.platform == 'darwin':
        subprocess.run(['open', '-R', str(path)], check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(['xdg-open', str(Path(path).parent)])


_wait = threading.local()


@contextlib.contextmanager
def patience(seconds):
    """How long this thread waits for a file that another program holds."""
    before, _wait.seconds = getattr(_wait, 'seconds', 5), seconds
    try:
        yield
    finally:
        _wait.seconds = before


def replace_file(source, destination):
    """Windows readers/antivirus may briefly hold a file without delete sharing."""
    deadline = time.monotonic() + getattr(_wait, 'seconds', 5)
    while True:
        try:
            return os.replace(source, destination)
        except OSError as error:
            if os.name != 'nt' or getattr(error, 'winerror', None) not in (5, 32, 33) or time.monotonic() >= deadline:
                raise
            time.sleep(.025)


def open_directory(path):
    path = str(Path(path).resolve())
    if os.name == 'nt':
        subprocess.Popen(['explorer.exe', path], **process_options())
    elif sys.platform == 'darwin':
        subprocess.run(['open', path], check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(['xdg-open', path])
