from gdo.base.DBLock import DBLock
from gdo.base.GDT import GDT
from gdo.base.Method import Method
from gdo.base.Util import html
from gdo.core.Connector import Connector
from gdo.core.GDO_User import GDO_User
from gdo.core.GDT_UserName import GDT_UserName


class displayname(Method):
    @classmethod
    def gdo_trigger(cls):
        return 'displayname'

    def gdo_connectors(self):
        return Connector.text_connectors()

    def gdo_needs_authentication(self):
        return True

    def gdo_transactional(self):
        return False

    def gdo_parameters(self):
        return [GDT_UserName('displayname').not_null().positional()]

    def gdo_execute(self):
        server = self._env_server
        if not server or not server.get_connector().gdo_allow_user_displayname():
            return self.err('err_user_displayname_connector')
        origin = getattr(self, '_env_reply_to', None) or self._env_user
        if (not self._env_user.is_authenticated() or not origin.is_member() or origin.is_deleted()
                or str(origin.get_server_id()) != str(server.get_id())
                or str(origin.get_effective_user().get_id()) != str(self._env_user.get_id())):
            return self.err('err_user_displayname_identity')
        name = self.param_val('displayname')
        quoted = GDT.quote(name)
        with DBLock('user:displayname'):
            if GDO_User.table().count_where(
                    f'user_id <> {int(origin.get_id())} AND ('
                    f'CONVERT(user_name USING utf8mb4) COLLATE utf8mb4_general_ci = {quoted} '
                    f'OR user_displayname = {quoted})'):
                return self.err('err_user_displayname_taken')
            origin.save_val('user_displayname', name)
        return self.reply('msg_user_displayname_changed', (html(name),))
