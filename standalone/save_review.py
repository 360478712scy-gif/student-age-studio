"""Save unfinished configuration and return its validation messages as warnings.

Map parsing, live revision reads, write locks and backups remain mandatory.
External edits require acknowledgement tied to their exact current revision.
Only an external disk revision change still asks for acknowledgement.
A strict save never acknowledges it by itself: its rows were laid over the revision it
names, so when the files have moved on it reports a conflict and is put together again.
"""
from contextlib import contextmanager
from contextvars import ContextVar

_current = ContextVar('studio_save_review', default=None)


def perform(writer, payload, error_type, accept=False, strict=False):
    """`accept` is the editor's own save: findings are reported afterwards and never hold it back. `strict` belongs to a
    save that is made of the very revision it names: another one is a conflict, not something to agree to."""
    state = {'accept': accept, 'strict': strict, 'issues': [], 'review': [], 'confirmed': payload.get('_confirmedSaveWarnings', []), 'error': error_type}
    token = _current.set(state)
    try:
        result = writer(payload)
        checkpoint()
        if isinstance(result, dict) and state['issues']:
            result['warnings'] = list(dict.fromkeys([*(result.get('warnings') or []), *state['issues']]))
        return result
    finally:
        _current.reset(token)


def revision(payload, current, error_type, message):
    if payload.get('revision') == current:
        return
    # Bind the acknowledgement to an exact live revision, never a TTL or a force flag.
    if (_current.get() or {}).get('strict') or not isinstance(payload.get('revision'), str):
        raise error_type(message, 409, 'conflict')
    warn(error_type, message + ' 仍要保存时，将以当前提交的内容覆盖对应记录；修改前文件会备份。（磁盘版本 ' + current + '）', 409, 'conflict')
    payload['revision'] = current


def warn(error_type, issue, status=400, code='invalid_request'):
    state = _current.get()
    if state is None:
        raise error_type(issue, status, code)
    if issue not in state['issues']:
        state['issues'].append(issue)
    if status == 409 and code == 'conflict':
        if issue not in state['review']:
            state['review'].append(issue)
        checkpoint()


def note(issue):
    """Collect a configuration notice without interrupting a save."""
    state = _current.get()
    if state is not None and issue not in state['issues']:
        state['issues'].append(issue)


@contextmanager
def checking(error_type, label):
    try:
        yield
    except error_type as error:
        state = _current.get()
        # Storage, stale revision, unreadable files and identity conflicts remain failures.
        if state is None or error.status not in (400, 422) or error.code != 'invalid_request' or error.__cause__ is not None:
            raise
        issue = label + '：' + error.message
        if issue not in state['issues']:
            state['issues'].append(issue)


def checkpoint():
    state = _current.get()
    if not state or state.get('accept'):
        return
    pending = [issue for issue in state['review'] if issue not in state['confirmed']]
    if pending:
        error = state['error']('模组文件已被其他程序修改，请确认是否覆盖当前磁盘版本。', 400, 'save_warnings')
        error.warnings = pending
        raise error
