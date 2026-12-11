import unittest
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.Render import Mode
from gdo.core.UserLinkToken import UserLinkToken
from gdo.user.LinkRequest import LinkRequest
from gdo.user.method.accept_link import accept_link
from gdo.user.method.link_me import link_me


class ClockedRedis:
    def __init__(self):
        self.data = {}
        self.now = 0

    def set(self, key, value, *, ex):
        self.data[key] = (value, self.now + ex)
        return True

    def eval(self, script, count, key, value):
        assert script == LinkRequest.CONSUME and count == 1
        stored, expires = self.data.get(key, (None, 0))
        if self.now >= expires or value != stored:
            return 0
        del self.data[key]
        return 1


def account(ident, connector='web'):
    user = Mock()
    user.get_id.return_value = str(ident)
    user.is_authenticated.return_value = True
    user.is_member.return_value = True
    user.is_persisted.return_value = True
    user.is_deleted.return_value = False
    user.get_linked_user.return_value = None
    user.get_server.return_value.get_connector_name.return_value = connector
    user.render_name.return_value = f'account-{ident}'
    return user


class LinkRequestTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(Application, 'get_mode', return_value=Mode.render_cli))
        self.store = ClockedRedis()
        self.enterContext(patch.object(Cache, 'RCACHE', self.store))
        self.master = account(42)
        self.slave = account(17, 'android')

    def test_code_expires_is_replaced_and_cannot_be_used_in_the_old_flow(self):
        old = LinkRequest.issue(42, 17)
        token = LinkRequest.issue(42, 17)
        self.assertEqual(17, LinkRequest.slave_id(token))
        self.assertIsNone(UserLinkToken.parse(token))
        self.assertNotIn(token, repr(self.store.data))
        self.assertFalse(LinkRequest.consume(42, 17, old))
        self.assertFalse(LinkRequest.consume(43, 17, token))
        self.assertTrue(LinkRequest.consume(42, 17, token))
        self.assertFalse(LinkRequest.consume(42, 17, token))
        token = LinkRequest.issue(42, 17)
        self.store.now = 600
        self.assertFalse(LinkRequest.consume(42, 17, token))

    def test_link_me_issues_only_in_private_from_the_original_account(self):
        method = link_me().env_user(self.slave)
        method.param_value = Mock(return_value=self.master)
        method.reply = Mock()
        method.err = Mock()
        with patch.object(Application, 'IS_HTTP', False):
            method.gdo_execute()
            key, (name, token) = method.reply.call_args.args
            self.assertEqual('msg_user_link_requested', key)
            self.assertEqual('account-42', name)
            self.assertEqual(17, LinkRequest.slave_id(token))
            method.env_channel(Mock()).gdo_execute()
            method.err.assert_called_with('err_user_link_request_private')
            self.slave.get_linked_user.return_value = self.master
            method.env_channel(None).env_user(self.master).env_reply_to(self.slave).gdo_execute()
            method.err.assert_called_with('err_user_link_request_linked')
        method.reply.assert_called_once()

    def test_main_account_accepts_with_post_but_not_after_the_code_has_been_used(self):
        token = LinkRequest.issue(42, 17)
        method = accept_link().env_user(self.master)
        method.allows_connector = Mock(return_value=True)
        method.param_val = Mock(return_value=token)
        method.err = Mock()
        method.reply = Mock()
        with patch.object(Application, 'IS_HTTP', True), \
                patch.object(Application, 'get_request_method', return_value='GET') as http_method, \
                patch.object(Application, 'header'), \
                patch('gdo.user.method.accept_link.GDO_User') as users:
            locked = users.table.return_value.select.return_value.where.return_value.order.return_value.for_update
            locked.return_value.exec.return_value = [self.master, self.slave]
            dependents = users.table.return_value.select.return_value.where.return_value.first
            dependents.return_value.for_update.return_value.exec.return_value.fetch_val.return_value = None
            method.form_submitted()
            method.param_val.assert_not_called()
            http_method.return_value = 'POST'
            method.env_user(account(43)).form_submitted()
            method.err.assert_called_with('err_user_link_request_invalid')
            users.table.assert_not_called()
            method.env_user(self.master).form_submitted()
            self.slave.save_val.assert_called_once_with('user_link', '42')
            locked.assert_called_once()
            method.form_submitted()
            self.slave.save_val.assert_called_once()
            method.err.assert_called_with('err_user_link_request_invalid')

    def test_unavailable_redis_never_issues_a_code(self):
        method = link_me().env_user(self.slave)
        method.param_value = Mock(return_value=self.master)
        method.err = Mock()
        method.reply = Mock()
        with patch.object(Application, 'IS_HTTP', False), patch.object(Cache, 'RCACHE', None):
            method.gdo_execute()
        method.err.assert_called_once_with('err_user_link_request_unavailable')
        method.reply.assert_not_called()
