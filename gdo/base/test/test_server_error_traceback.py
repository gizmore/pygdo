import unittest
from unittest.mock import MagicMock, patch

from mysql.connector.errors import ProgrammingError

from gdo.base.Application import Application
from gdo.base.Exceptions import GDODBException
from gdo.base.method.server_error import server_error
from gdo.base.WebError import exception_text


class TestServerErrorTraceback(unittest.TestCase):
    def test_server_error_escapes_traceback_output(self):
        panel = MagicMock()
        with patch('gdo.base.method.server_error.GDT_Error', return_value=panel), \
                patch('gdo.base.method.server_error.exception_text', return_value='<unsafe>') as render:
            try:
                raise ValueError('failure')
            except ValueError as exception:
                server_error.gdo_execute(None)
                render.assert_called_once_with(exception)
            panel.trace.return_value.text_raw.assert_called_once_with('<pre>&lt;unsafe&gt;</pre>')

    def test_no_active_exception(self):
        panel = MagicMock()
        with patch('gdo.base.method.server_error.GDT_Error', return_value=panel):
            server_error.gdo_execute(None)
        panel.text_raw.assert_called_once_with('Internal server error.')

    @staticmethod
    def db_error():
        local_value = 'test-' + 'synthetic-only'
        try:
            raise ProgrammingError("Table 'pygdo.gdo_address' doesn't exist", errno=1146, sqlstate='42S02')
        except ProgrammingError as cause:
            raise GDODBException(cause.msg, f"SELECT * FROM gdo_address WHERE address_name='{local_value}'") from cause

    def test_default_reports_specific_problem_without_sql_or_stack(self):
        with patch.object(Application, 'config', return_value='0'):
            try:
                self.db_error()
            except GDODBException as error:
                text = exception_text(error)
        self.assertIn("table 'gdo_address' doesn't exist", text)
        self.assertNotIn('SELECT', text)
        self.assertNotIn('db_error', text)

    def test_level_one_includes_stack_but_not_raw_query_or_locals(self):
        with patch.object(Application, 'config', return_value='1'):
            try:
                self.db_error()
            except GDODBException as error:
                text = exception_text(error)
        self.assertIn('in db_error', text)
        self.assertNotIn('test-synthetic-only', text)
        self.assertNotIn('local_value', text)

    def test_level_two_displays_unfiltered_locals_only_to_https_admin(self):
        user = MagicMock()
        user.is_system.return_value = False
        for authenticated, admin, scheme, show_locals in (
                (True, True, 'https', True), (True, False, 'https', False),
                (False, True, 'https', False), (True, True, 'http', False)):
            with self.subTest(authenticated=authenticated, admin=admin, scheme=scheme), \
                    patch.object(Application, 'config', return_value='2'), \
                    patch.object(Application, 'get_current_user', return_value=user), \
                    patch.object(Application, 'environ', side_effect={'wsgi.url_scheme': scheme}.get):
                user.is_authenticated.return_value = authenticated
                user.is_admin.return_value = admin
                try:
                    self.db_error()
                except GDODBException as error:
                    text = exception_text(error)
                self.assertEqual(show_locals, 'test-synthetic-only' in text)
                self.assertEqual(show_locals, 'local_value =' in text)
