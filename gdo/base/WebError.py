"""Browser-only exception presentation; never write rendered locals to logs."""
import io
import re

from mysql.connector.errors import Error as MySQLError
from rich.console import Console
from rich.traceback import Traceback

from gdo.base.Application import Application
from gdo.base.ErrorDiagnostics import SQL_TYPES, exception_tree, sensitive_exception
from gdo.base.ErrorMail import safe_stack
from gdo.base.Exceptions import GDOError, GDODBException


def traceback_level():
    setting = str(Application.config('debug.web_traceback', '0'))
    if setting != '2':
        return int(setting == '1')
    try:
        user = Application.get_current_user()
        scheme = (Application.environ('scheme') or Application.environ('wsgi.url_scheme')
                  or Application.environ('REQUEST_SCHEME'))
        if (scheme == 'https' and user and user.is_authenticated()
                and not user.is_system() and user.is_admin()):
            return 2
    except Exception:
        pass
    return 1


def _public_summary(error):
    for current in exception_tree(error):
        if isinstance(current, MySQLError):
            code = current.errno
            if code == 1146 and isinstance(current.msg, str):
                match = re.fullmatch(r"Table '(?:[A-Za-z0-9_]+\.)?(gdo_[A-Za-z0-9_]+)' doesn't exist", current.msg)
                if match:
                    return f"Database error: table '{match[1]}' doesn't exist (MySQL 1146)."
            if type(code) is int and 0 <= code <= 65535:
                return f'Database error: {SQL_TYPES.get(code, "query failed")} (MySQL {code}).'
    if isinstance(error, GDODBException):
        return 'Database error: query failed.'
    if isinstance(error, GDOError):
        return str(error)
    return f'Internal server error ({type(error).__name__}).'


def exception_text(error):
    """0: summary, 1: summary + stack locations, 2: full admin traceback."""
    level = traceback_level()
    if level == 2:
        output = io.StringIO()
        trace = Traceback.from_exception(type(error), error, error.__traceback__,
                                         show_locals=True, locals_hide_dunder=False,
                                         locals_max_length=None, locals_max_string=None, max_frames=0)
        Console(file=output, force_terminal=False, color_system=None, width=120).print(trace)
        return output.getvalue().rstrip()
    if sensitive_exception(error):
        return 'Internal server error.'
    summary = _public_summary(error)
    return f'{summary}\n\n{safe_stack(error)}' if level == 1 else summary
