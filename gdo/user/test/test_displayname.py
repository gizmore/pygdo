import unittest
from unittest.mock import MagicMock, patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.core.Connector import Connector
from gdo.user.method.displayname import displayname


class DisplayNameTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_cli)
        self.command = displayname()
        self.master = MagicMock()
        self.master.get_id.return_value = '101'
        self.master.is_authenticated.return_value = True
        self.origin = MagicMock()
        self.origin.get_id.return_value = '42'
        self.origin.get_server_id.return_value = '19'
        self.origin.get_effective_user.return_value = self.master
        self.origin.is_member.return_value = True
        self.origin.is_deleted.return_value = False
        self.server = MagicMock()
        self.server.get_id.return_value = '19'
        self.server.get_connector().gdo_allow_user_displayname.return_value = True
        self.command.env_user(self.master).env_server(self.server).env_reply_to(self.origin)
        self.command.param_val = MagicMock(return_value='Écho')
        self.command.reply = MagicMock()
        self.command.err = MagicMock()

    def test_connector_opt_in_and_authentication_are_required(self):
        self.assertFalse(Connector().gdo_allow_user_displayname())
        self.assertTrue(self.command.gdo_needs_authentication())
        with patch('gdo.user.method.displayname.GDO_User.table') as table:
            self.server.get_connector.return_value = Connector()
            self.command.gdo_execute()
        self.command.err.assert_called_once_with('err_user_displayname_connector')
        table.assert_not_called()
        self.origin.save_val.assert_not_called()

    def test_linked_device_updates_only_its_own_display_name(self):
        with patch('gdo.user.method.displayname.GDO_User.table') as table, \
                patch('gdo.user.method.displayname.DBLock') as lock:
            table.return_value.count_where.return_value = 0
            self.command.gdo_execute()
        lock.assert_called_once_with('user:displayname')
        table.return_value.count_where.assert_called_once_with(
            "user_id <> 42 AND (CONVERT(user_name USING utf8mb4) COLLATE utf8mb4_general_ci = 'Écho' "
            "OR user_displayname = 'Écho')")
        self.origin.save_val.assert_called_once_with('user_displayname', 'Écho')
        self.master.save_val.assert_not_called()

    def test_name_collision_does_not_change_any_account(self):
        with patch('gdo.user.method.displayname.GDO_User.table') as table, \
                patch('gdo.user.method.displayname.DBLock'):
            table.return_value.count_where.return_value = 1
            self.command.gdo_execute()
        self.command.err.assert_called_once_with('err_user_displayname_taken')
        self.origin.save_val.assert_not_called()

    def test_foreign_origin_and_unauthenticated_sender_are_rejected(self):
        self.origin.get_server_id.return_value = '18'
        with patch('gdo.user.method.displayname.GDO_User.table') as table:
            self.command.gdo_execute()
            self.origin.get_server_id.return_value = '19'
            self.master.is_authenticated.return_value = False
            self.command.gdo_execute()
        self.assertEqual(2, self.command.err.call_count)
        self.command.err.assert_called_with('err_user_displayname_identity')
        table.assert_not_called()
