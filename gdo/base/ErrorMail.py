"""Best-effort exception notices and references to private diagnostics."""
import os
import io
import re
import socket
import ssl
import sys
import threading
import traceback
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, parseaddr
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from gdo.base.ErrorDiagnostics import REPORT_AGE, mail_diagnostics, save_error_report, sensitive_exception
from gdo.base.SMTP import connect_smtp

_state = threading.local()
_reported_lock = threading.Lock()


def install_async_exception_handler(loop):
    """Report unhandled task exceptions while preserving the loop's handler."""
    previous = loop.get_exception_handler()
    if getattr(previous, '_pygdo_error_mail_handler', False) is True:
        return

    def handler(active_loop, context):
        error = context.get('exception')
        if isinstance(error, Exception):
            if sensitive_exception(error):
                return
            try:
                from gdo.base.Logger import Logger
                Logger.exception(error, 'Unhandled asyncio task exception')
            except Exception:
                pass
        if previous:
            previous(active_loop, context)
        else:
            active_loop.default_exception_handler(context)

    handler._pygdo_error_mail_handler = True
    loop.set_exception_handler(handler)


def safe_stack(error):
    """Render chained exception locations with Rich, without values or locals."""
    output = io.StringIO()
    console = Console(file=output, width=120, color_system=None, force_terminal=False)
    seen = set()
    current = error
    while current is not None and id(current) not in seen and len(seen) < 8:
        seen.add(id(current))
        frames = traceback.extract_tb(current.__traceback__)
        locations = '\n'.join(f'{frame.filename}:{frame.lineno} in {frame.name}' for frame in frames)
        name = f'{type(current).__module__}.{type(current).__qualname__}'
        console.print(Panel(Text(locations or 'unavailable'), title=Text(name), expand=False))
        current = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
        if current is not None and id(current) not in seen and len(seen) < 8:
            console.print('Caused by / during handling:')
    return output.getvalue().rstrip()


def request_context():
    """Return site context without request parameters (including path arguments)."""
    from gdo.base.Application import Application

    if not Application.IS_HTTP:
        return 'unavailable', 'unavailable'
    try:
        # Host is configured by the administrator, not taken from a Host header.
        domain = str(Application.domain())
        scheme = Application.PROTOCOL if Application.PROTOCOL in ('http', 'https') else ''
        url = f'{scheme}://{domain}/' if scheme and re.fullmatch(r'[A-Za-z0-9.:-]+', domain) else 'unavailable'
    except Exception:
        url = 'unavailable'
    try:
        user = Application.get_current_user()
        name = user.get_name() if user else None
        username = re.sub(r'[\x00-\x1f\x7f]', '', str(name))[:192] if name else 'unavailable'
    except Exception:
        username = 'unavailable'
    return url, username


def report_exception(error):
    from gdo.base.Application import Application

    if getattr(_state, 'sending', False):
        return False
    target = Application.config('mail.errors_to', '')
    if not isinstance(target, str) or not target.strip():
        return False
    if '\n' in target or '\r' in target:
        return False
    recipients = [address for _, address in getaddresses([target]) if address and '@' in address]
    if not recipients or str(Application.config('mail.debug', '1')) != '0':
        return False

    diagnostics = mail_diagnostics(error)
    if diagnostics is None:
        return False
    summaries, locals_report = diagnostics

    # The same exception can be logged at several stack boundaries (for
    # example ASGI plus its error renderer). Attempt at most one email per
    # exception object; never retry via a nested logging failure.
    with _reported_lock:
        if getattr(error, '_pygdo_error_mail_reported', False):
            return False
        try:
            error._pygdo_error_mail_reported = True
        except (AttributeError, TypeError):
            # Unusual immutable exception types cannot carry the marker.
            pass

    try:
        _state.sending = True
        sender = parseaddr(str(Application.config('mail.sender', '')))[1]
        if not sender or '@' not in sender:
            return False
        stack = safe_stack(error)
        url, username = request_context()
        details = '\n'.join(summaries)
        now = datetime.now(timezone.utc)
        body = (f'Time: {now.isoformat()}\n'
                f'Host: {socket.gethostname()}\nPID: {os.getpid()}\n'
                f'Site: {url}\nUser: {username}\n'
                f'Exception: {type(error).__module__}.{type(error).__qualname__}\n'
                f'Python: {sys.version.split()[0]}\n')
        if details:
            body += f'Diagnostics:\n{details}\n'
        if locals_report:
            try:
                report_id = save_error_report(stack, summaries, locals_report)
                body += f'Private report (2h): protected/error-reports-{os.geteuid()}/{report_id}.json\n'
            except OSError:
                body += 'Private report unavailable.\n'
        body += f'\nStack (no source or locals):\n{stack}\n'
        message = EmailMessage()
        message['From'] = sender
        message['To'] = ', '.join(recipients)
        message['Subject'] = f'PyGDO exception: {type(error).__name__}'
        message['X-PyGDO-Report'] = 'exception'
        message['Expires'] = format_datetime(now + timedelta(seconds=REPORT_AGE))
        message.set_content(body)
        host = Application.config('mail.host', 'localhost')
        port = int(Application.config('mail.port', 587))
        with connect_smtp(host, port, timeout=5) as server:
            if str(Application.config('mail.tls', '1')) == '1':
                server.starttls(context=ssl.create_default_context())
            login = Application.config('mail.user', '')
            if login:
                server.login(login, Application.config('mail.pass', ''))
            server.send_message(message, from_addr=sender, to_addrs=recipients)
        return True
    except Exception as mail_error:
        # Never call Logger.exception here: failures must not mail themselves.
        sys.stderr.write(f'Error-mail delivery failed ({type(mail_error).__name__}).\n')
        return False
    finally:
        _state.sending = False
