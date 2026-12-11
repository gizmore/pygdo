from redis.exceptions import RedisError

from gdo.base.Application import Application
from gdo.base.Method import Method
from gdo.core.Connector import Connector
from gdo.core.GDT_User import GDT_User
from gdo.user.LinkRequest import LinkRequest


class link_me(Method):
    """Request a link from the authenticated secondary account."""

    def gdo_connectors(self):
        return Connector.text_connectors()

    def gdo_needs_authentication(self):
        return True

    def gdo_in_channels(self):
        return False

    def gdo_parameters(self):
        return [GDT_User('master').not_null().positional()]

    def gdo_execute(self):
        slave = getattr(self, '_env_reply_to', None) or self._env_user
        if (Application.IS_HTTP or self._env_channel is not None or not self._env_user.is_authenticated()
                or not slave.is_member() or not slave.is_persisted() or slave.is_deleted()):
            return self.err('err_user_link_request_private')
        master = self.param_value('master')
        if (not master or slave.get_id() == master.get_id()
                or not master.is_member() or not master.is_persisted() or master.is_deleted()
                or master.get_server().get_connector_name() != 'web'):
            return self.err('err_user_link_request_account')
        if slave.get_linked_user() or master.get_linked_user():
            return self.err('err_user_link_request_linked')
        try:
            token = LinkRequest.issue(int(master.get_id()), int(slave.get_id()))
        except RedisError:
            return self.err('err_user_link_request_unavailable')
        return self.reply('msg_user_link_requested', (master.render_name(), token))
