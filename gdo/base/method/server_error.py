import sys

from gdo.base.GDT import GDT
from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.base.Util import html
from gdo.base.WebError import exception_text
from gdo.ui.GDT_Error import GDT_Error


class server_error(Method):

    @classmethod
    def gdo_trigger(cls) -> str:
        return ""

    def gdo_execute(self) -> GDT:
        exception = sys.exception()
        if exception is None:
            return GDT_Error().text_raw('Internal server error.')
        Application.header('Cache-Control', 'private, no-store')
        return GDT_Error().trace().text_raw(f'<pre>{html(exception_text(exception))}</pre>')
