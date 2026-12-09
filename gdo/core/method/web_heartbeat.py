import re

from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.core.GDO_User import GDO_User
from gdo.core.GDT_Dict import GDT_Dict
from gdo.core.GDT_String import GDT_String


class web_heartbeat(Method):
    """Publish web_heartbeat(user, topics, data); each listener owns one data key."""

    def gdo_method_hidden(self) -> bool:
        return True

    def gdo_connectors(self) -> str:
        return 'web'

    def gdo_parameters(self):
        return [GDT_String('topics').maxlen(512)]

    async def gdo_execute(self):
        Application.header('Cache-Control', 'private, no-store')
        header = Application.get_client_header
        browser_request = header('HTTP_X_PYGDO_HEARTBEAT') or header('x-pygdo-heartbeat')
        fetch_site = header('HTTP_SEC_FETCH_SITE') or header('sec-fetch-site', 'same-origin')
        data = {}
        if (Application.get_request_method() == 'POST'
                and browser_request == '1' and fetch_site == 'same-origin'):
            topics = frozenset(re.findall(r'(?:^|,)([a-z][a-z0-9_]{0,31})(?=,|$)', self.param_val('topics') or ''))
            if topics:
                await Application.EVENTS.publish('web_heartbeat', GDO_User.current(), topics, data)
        return GDT_Dict(data)
