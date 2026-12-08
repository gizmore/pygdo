import asyncio
import sys
import datetime
import re
from contextvars import ContextVar
from threading import Lock

import aiofiles
from rich.console import Console
from rich.traceback import Traceback

from gdo.base.WithPygdo import WithPygdo

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from gdo.core.GDO_User import GDO_User




class Logger:
    LINES_WRITTEN = 0 #PYPP#DELETE#

    _base: str | None = None
    _flow_lock = Lock()
    _flow_lines = []
    _flow_dropped = 0
    _flow_limit = 8192
    # Log attribution belongs to the current request/connector task.  A global
    # user leaks identity across concurrently handled connector messages.
    USER: ContextVar = ContextVar('logger_user', default=None)

    @classmethod
    def init(cls, base: str = None):
        cls._base = base
        cls.user(None)
        WithPygdo.util('Files').create_dir(cls._base)

    @classmethod
    def user(cls, user: 'GDO_User'):
        cls.USER.set(user)

    @classmethod
    def get_user(cls) -> 'GDO_User|None':
        return cls.USER.get()

    @classmethod
    def user_log_dir(cls, user: 'GDO_User') -> str:
        # Display names come from connectors and are not safe filesystem paths.
        display = re.sub(r'[^\w.-]+', '_', user.get_displayname() or user.get_name() or '', flags=re.UNICODE).strip('._')[:80] or 'user'
        user_id = str(user.get_id())
        if not user_id.isascii() or not user_id.isdecimal():
            raise ValueError('User logs require a persisted numeric user ID')
        server = re.sub(r'[^\w.-]+', '_', user.get_server().get_name(), flags=re.UNICODE).strip('._') or 'server'
        return f'{cls._base}{server}/{display}-{user_id}/'

    @classmethod
    def request(cls, url: str, qs: str):
        content = f"{WithPygdo.application().get_request_method()} - {url}{qs}"
        cls.write('message.log', content)

    @classmethod
    async def arequest(cls, url: str, qs: str):
        content = f"{WithPygdo.application().get_request_method()} - {url}{qs}"
        await cls.awrite('message.log', content)

    @classmethod
    def debug(cls, content: str):
        WithPygdo.util('gdo_print')(content)
        cls.write('debug.log', content, False)

    @classmethod
    def error(cls, content: str):
        cls.write('message.log', content)

    @classmethod
    def warning(cls, content: str):
        """Record a recoverable warning in the normal message log."""
        cls.write('message.log', content)

    @classmethod
    def message(cls, content: str):
        cls.write('message.log', content)

    @classmethod
    def cron(cls, content: str):
        WithPygdo.util('gdo_print')(content)
        cls.write('cron.log', content)

    @classmethod
    def exception(cls, ex: Exception, msg: str = None):
        from gdo.base.ErrorDiagnostics import sensitive_exception
        if sensitive_exception(ex):
            return
        stack = cls.traceback(ex)
        if msg:
            sys.stderr.write(msg + "\n")
        sys.stderr.write(str(ex)+"\n")
        sys.stderr.write(stack + "\n")
        cls.write('exception.log', str(ex), False)
        cls.write('exception.log', stack, False)
        try:
            from gdo.base.ErrorMail import report_exception
            report_exception(ex)
        except Exception as mail_error:
            sys.stderr.write(f'Error-mail setup failed ({type(mail_error).__name__}).\n')

    @classmethod
    def flow(cls, content: str):
        """Queue one metadata line without waiting for disk."""
        if not cls._base:
            return
        with cls._flow_lock:
            if len(cls._flow_lines) < cls._flow_limit:
                cls._flow_lines.append(content)
            else:
                cls._flow_dropped += 1

    @classmethod
    async def flow_worker(cls, stop: asyncio.Event):
        while not stop.is_set():
            await asyncio.sleep(.1)
            if not stop.is_set():
                await cls.flush_flow()
        await cls.flush_flow()

    @classmethod
    async def flush_flow(cls):
        with cls._flow_lock:
            if not cls._flow_lines and not cls._flow_dropped:
                return
            lines, cls._flow_lines = cls._flow_lines, []
            dropped, cls._flow_dropped = cls._flow_dropped, 0
        try:
            await asyncio.to_thread(cls._write_flow_batch, cls._base, lines, dropped)
        except (OSError, ValueError):
            with cls._flow_lock:
                cls._flow_dropped += len(lines) + dropped

    @staticmethod
    def _write_flow_batch(base, lines, dropped):
        if not base:
            return
        day = datetime.datetime.now().strftime('%Y-%m-%d')
        batch = '\n'.join(lines) + '\n' if lines else ''
        if dropped:
            batch += f'flow: {dropped} lines dropped\n'
        with open(f'{base}{day}_dog-flow.log', 'a', encoding='utf8') as out:
            out.write(batch)

    @classmethod
    def write(cls, path: str, content: str, user_log: bool = True):
        pre = f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - "
        path = datetime.datetime.now().strftime('%Y-%m-%d') + '_' + path
        user = cls.get_user()
        if user:
            pre += user.get_name() + " - "
        with open(f"{cls._base}{path}", 'a', encoding='utf8') as fo:
            fo.write(f'{pre}{content}\n')
            cls.LINES_WRITTEN += 1 #PYPP#DELETE#
        if user and user_log and user.get_id() is not None:
            dir_name = cls.user_log_dir(user)
            WithPygdo.util('Files').create_dir(dir_name)
            with open(f"{dir_name}{path}", 'a', encoding='utf8') as fo:
                fo.write(f'{pre}{content}\n')
            cls.LINES_WRITTEN += 1 #PYPP#DELETE#

    @classmethod
    async def awrite(cls, path: str, content: str, user_log: bool = True):
        pre = f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - "
        path = datetime.datetime.now().strftime('%Y-%m-%d') + '_' + path
        user = cls.get_user()
        if user:
            pre += user.get_name() + " - "
        async with aiofiles.open(f"{cls._base}{path}", 'a', encoding='utf8') as fo:
            await fo.write(f"{pre}{content}\n")
            cls.LINES_WRITTEN += 1  #PYPP#DELETE#
        if user and user_log and user.get_id() is not None:
            dir_name = cls.user_log_dir(user)
            await WithPygdo.util('Files').acreate_dir(dir_name)
            async with aiofiles.open(f"{dir_name}{path}", 'a', encoding='utf8') as fo:
                await fo.write(f"{pre}{content}\n")
                cls.LINES_WRITTEN += 1  #PYPP#DELETE#

    @classmethod
    def traceback(cls, ex, show_locals: bool = False) -> str:
        tb = Traceback.from_exception(type(ex), ex, ex.__traceback__, show_locals=show_locals)
        c = Console(record=True, width=120)
        c.print(tb)
        return c.export_text()
