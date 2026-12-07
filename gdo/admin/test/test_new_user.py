import unittest
from contextlib import nullcontext
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.admin.method.new_user import _NewPassword, new_user
from gdo.admin.method.users import users
from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.form.MethodForm import MethodForm
from gdo.table.MethodQueryTable import MethodQueryTable


PATH = 'gdo.admin.method.new_user'


class NewUserTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        Application.mode(Mode.render_html)
        self.addCleanup(Application.mode, Mode.render_cli)
        self.method = new_user()
        self.method._env_user = MagicMock()
        self.method._env_user.is_authenticated.return_value = True
        self.method._env_user.is_admin.return_value = True
        self.values = {'username': 'ExampleUser', 'password': None, 'email': None}
        self.method.param_val = MagicMock(side_effect=self.values.get)
        self.method.parameter = MagicMock(return_value=MagicMock())
        self.method.clear_form = MagicMock()
        self.method.msg = MagicMock()
        self.method.err = MagicMock()
        self.method.render_page = MagicMock()
        self.server = MagicMock()
        self.server.get_user_by_name.return_value = None
        self.server.get_user_with_settings.return_value = None
        self.server.create_user = AsyncMock()
        self.db = MagicMock()
        self.db.is_in_transaction.return_value = False
        self.enterContext(patch(f'{PATH}.GDO_Server.get_by_connector', return_value=self.server))
        self.enterContext(patch.object(Application, 'db', return_value=self.db))
        self.enterContext(patch(f'{PATH}.DBLock', return_value=nullcontext()))

    async def test_optional_details_left_blank(self):
        with patch('gdo.login.module_login.module_login.instance') as login, \
                patch('gdo.mail.module_mail.module_mail.instance') as mail:
            await self.method.form_submitted()
        self.server.create_user.assert_awaited_once_with('ExampleUser')
        self.db.commit.assert_called_once()
        login.assert_not_called()
        mail.assert_not_called()
        self.method.msg.assert_called_once_with('msg_admin_new_user_created', ('ExampleUser',))

    async def test_password_goes_to_login_and_email_stays_unverified(self):
        self.values.update(password='example-secret', email='donor@example.invalid')
        with patch('gdo.login.module_login.module_login.instance') as login, \
                patch('gdo.mail.module_mail.module_mail.instance') as mail:
            await self.method.form_submitted()
        user = self.server.create_user.return_value
        login.return_value.set_password_for.assert_called_once_with(user, 'example-secret')
        mail.return_value.set_email_for.assert_called_once_with(user, 'donor@example.invalid', confirmed=False)
        self.db.commit.assert_called_once()

    async def test_duplicate_does_not_change_existing_user(self):
        self.server.get_user_by_name.return_value = MagicMock()
        await self.method.form_submitted()
        self.server.create_user.assert_not_awaited()
        self.db.begin.assert_not_called()
        self.method.err.assert_called_once_with('err_admin_new_user_exists')

    async def test_email_can_be_confirmed_explicitly(self):
        self.values.update(email='donor@example.invalid', confirm_email='1')
        with patch('gdo.mail.module_mail.module_mail.instance') as mail:
            await self.method.form_submitted()
        mail.return_value.set_email_for.assert_called_once_with(
            self.server.create_user.return_value, 'donor@example.invalid', confirmed=True)
        self.server.get_user_with_settings.assert_called_once_with(
            [('email', '=', 'donor@example.invalid'), ('email_confirmed', 'IS NOT', None)])

    async def test_confirmation_requires_an_email(self):
        self.values['confirm_email'] = '1'
        await self.method.form_submitted()
        self.server.create_user.assert_not_awaited()
        self.method.err.assert_called_once_with('err_admin_new_user_email_required')

    async def test_existing_confirmed_email_cannot_be_reused(self):
        self.values.update(email='donor@example.invalid', confirm_email='1')
        self.server.get_user_with_settings.return_value = MagicMock()
        await self.method.form_submitted()
        self.server.create_user.assert_not_awaited()
        self.method.err.assert_called_once_with('err_admin_new_user_email_exists')

    async def test_credential_failure_rolls_back_creation(self):
        self.values['password'] = 'example-secret'
        with patch('gdo.login.module_login.module_login.instance') as login:
            login.return_value.set_password_for.side_effect = RuntimeError('test failure')
            with self.assertRaises(RuntimeError):
                await self.method.form_submitted()
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_only_admin_post_can_submit(self):
        with patch.object(Application, 'IS_HTTP', True), patch.object(Application, 'status'), \
                patch.object(Application, 'get_request_method', return_value='GET') as verb, \
                patch.object(MethodForm, 'gdo_execute') as submit:
            self.method.gdo_execute()
            submit.assert_not_called()
            verb.return_value = 'POST'
            self.method._env_user.is_admin.return_value = False
            self.method.gdo_execute()
            submit.assert_not_called()
            self.method._env_user.is_admin.return_value = True
            self.method.gdo_execute()
            submit.assert_called_once()

    def test_password_is_not_prefilled_and_has_bcrypt_byte_limit(self):
        field = _NewPassword('password').val('example-secret')
        self.assertEqual('', field.html_value())
        self.assertTrue(field.validate('ä' * 36))
        self.assertFalse(field.validate('ä' * 37))

    def test_form_has_csrf_and_optional_credentials(self):
        method = new_user()
        with patch.object(Application, 'IS_HTTP', True), \
                patch.object(Application, 'current_href', return_value='/admin.new_user.html'), \
                patch.object(new_user, 'href', return_value='/admin.new_user.html'), \
                patch(f'{PATH}.module_enabled', return_value=True):
            form = method.get_form()
        self.assertTrue(form.get_field('username').is_not_null())
        self.assertFalse(form.get_field('password').is_not_null())
        self.assertFalse(form.get_field('email').is_not_null())
        checkbox = form.get_field('confirm_email')
        self.assertEqual('0', checkbox.get_val())
        self.assertIn('type="checkbox"', checkbox.render_form())
        self.assertNotIn(' checked', checkbox.render_form())
        self.assertIsNotNone(form.get_field('csrf'))

    def test_users_overview_puts_creation_button_above_table(self):
        method = users()
        method._env_user = self.method._env_user
        with patch.object(MethodQueryTable, 'gdo_execute') as table, \
                patch('gdo.admin.method.users.href', return_value='/admin.new_user.html') as link:
            button, page = method.gdo_execute().get_fields()
        link.assert_called_once_with('admin', 'new_user')
        self.assertEqual('/admin.new_user.html', button._href)
        self.assertIs(table.return_value, page)
