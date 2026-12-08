"""Bounded error diagnostics for SMTP notices and private local reports."""
import json
import os
import re
import smtplib
import stat
import time
import uuid
from contextlib import contextmanager

from mysql.connector.errors import Error as MySQLError


REPORT_AGE = 2 * 60 * 60
REPORT_NAME = re.compile(r'[0-9a-f]{32}\.json')
SQL_TYPES = {
    1048: 'Required column is null', 1054: 'Unknown column',
    1062: 'Duplicate entry', 1064: 'SQL syntax error',
    1146: 'Table not found', 1205: 'Lock wait timeout', 1213: 'Deadlock',
}
DB_CONNECTION_CODES = {
    1040, 1042, 1043, 1044, 1045, 1049, 1129, 1130, 1251, 1524, 1698,
    2002, 2003, 2005, 2006, 2012, 2013, 2026, 2059, 2061,
}
SQL_OPERATIONS = frozenset({
    'SELECT', 'INSERT', 'UPDATE', 'DELETE', 'REPLACE', 'CREATE', 'ALTER',
    'DROP', 'SHOW', 'SET', 'START', 'COMMIT', 'ROLLBACK', 'EXPLAIN',
})
SQL_TOKENS = re.compile(
    r"""(?P<redact>'(?:''|[^'])*'|"(?:""|[^"])*"|/\*[\s\S]*?\*/|--(?=\s|$)[^\r\n]*|\#[^\r\n]*|"""
    r"""0x[0-9a-f]+|0b[01]+|(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)"""
    r"""|(?P<safe>`[A-Za-z_][A-Za-z0-9_$]*`|[A-Za-z_][A-Za-z0-9_$]*|[ \t\n\r]+|[-+*%=<>,.;:!?()|&^~/])""",
    re.IGNORECASE | re.ASCII,
)


def sql_shape(query):
    """Keep SQL structure, not data. Omit syntax we cannot tokenize safely."""
    if len(query) > 16384 or '\\' in query:
        return '[SQL omitted: oversized or unsupported escape syntax]'
    parts = []
    offset = 0
    while offset < len(query):
        token = SQL_TOKENS.match(query, offset)
        if token is None:
            return '[SQL omitted: unsupported syntax]'
        if token.group() in ('/', '-') and query[offset:offset + 2] in ('/*', '--'):
            return '[SQL omitted: ambiguous comment syntax]'
        parts.append('?' if token.lastgroup == 'redact' else token.group())
        offset = token.end()
    return ''.join(parts)


def _frames(error):
    tb = error.__traceback__
    while tb is not None:
        yield tb.tb_frame, tb.tb_lineno
        tb = tb.tb_next


def _location(frame):
    return frame.f_globals.get('__name__'), frame.f_code.co_name


def exception_tree(error):
    """Include suppressed contexts and group members in the safety check."""
    pending = [error]
    seen = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if len(seen) > 64:
            return
        yield current
        for related in (current.__cause__, current.__context__):
            if related is not None:
                pending.append(related)
        if isinstance(current, BaseExceptionGroup):
            if len(current.exceptions) > 64:
                return
            pending.extend(reversed(current.exceptions))
    yield None  # complete; absence of this marker means the tree was truncated


def sensitive_exception(error):
    """Suppress diagnostics entirely for known sensitive paths."""
    for current in exception_tree(error):
        if current is None:
            return False
        if isinstance(current, (smtplib.SMTPAuthenticationError, smtplib.SMTPConnectError)):
            return True
        if any(_location(frame) == ('gdo.base.Database', 'get_link') for frame, _ in _frames(current)):
            return True
        if isinstance(current, MySQLError):
            code, state = current.errno, current.sqlstate
            if ((type(code) is int and code in DB_CONNECTION_CODES)
                    or (type(state) is str and state.startswith(('08', '28')))):
                return True
    return True  # If we did not inspect the whole tree, fail closed.


def mail_diagnostics(error):
    """Return metadata and locals with an explicit allowlist for values."""
    if sensitive_exception(error):
        return None
    summaries = []
    locals_report = []
    for current in exception_tree(error):
        if current is None:
            return list(dict.fromkeys(summaries)), locals_report
        frames = list(_frames(current))
        if isinstance(current, MySQLError):
            code, state = current.errno, current.sqlstate
            if type(code) is int and 0 <= code <= 65535:
                state = state if type(state) is str and re.fullmatch(r'[A-Z0-9]{5}', state) else 'unknown'
                summaries.append(f'MySQL {code} (SQLSTATE {state}): {SQL_TYPES.get(code, "Database error")}')
        for frame, line in frames:
            if len(locals_report) >= 24:
                break
            module, function = _location(frame)
            values = frame.f_locals
            approved = {}
            if module == 'gdo.base.Database' and function in ('query', 'select'):
                approved = {name: values[name] for name in ('debug', 'dictionary')
                            if name in values and type(values[name]) is bool}
                query = values.get('query')
                if type(query) is str:
                    first = re.match(r'^\s*([A-Za-z]+)\b', query[:128])
                    if first and (operation := first[1].upper()) in SQL_OPERATIONS:
                        approved['query_operation'] = operation
                        approved['query'] = sql_shape(query)
            elif (module, function) == ('gdo.base.Method', '_execute'):
                transactional = frame.f_locals.get('tr')
                approved = {'transaction_active': transactional} if type(transactional) is bool else {}
            selected = {name: '[redacted]' for name in tuple(values)[:64]
                        if type(name) is str and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,63}', name)}
            selected.update(approved)
            if selected:
                locals_report.append({'frame': f'{module}.{function}:{line}', 'locals': selected})
    return None


@contextmanager
def _report_directory(create=False):
    from gdo.base.Application import Application

    path = Application.file_path(f'protected/error-reports-{os.geteuid()}')
    if create:
        try:
            os.mkdir(path, 0o700)
        except FileExistsError:
            pass
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise PermissionError('Error reports directory is not private')
        yield directory
    finally:
        os.close(directory)


def _purge(directory, now):
    cutoff = now - REPORT_AGE
    for name in os.listdir(directory):
        if not REPORT_NAME.fullmatch(name):
            continue
        try:
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            if stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid() and info.st_mtime <= cutoff:
                os.unlink(name, dir_fd=directory)
        except FileNotFoundError:
            pass


def purge_error_reports():
    try:
        with _report_directory() as directory:
            _purge(directory, time.time())
    except FileNotFoundError:
        pass


def save_error_report(stack, summaries, locals_report):
    report_id = uuid.uuid4().hex
    name = f'{report_id}.json'
    with _report_directory(create=True) as directory:
        now = time.time()
        _purge(directory, now)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, 0o600, dir_fd=directory), 'w', encoding='utf-8') as out:
            json.dump({'expires_at_unix': int(now) + REPORT_AGE, 'stack': stack,
                       'diagnostics': summaries, 'frames': locals_report}, out, indent=2)
    return report_id
