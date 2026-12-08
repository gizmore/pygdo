import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from mysql.connector.errors import ProgrammingError

from gdo.base.Application import Application
from gdo.base.ErrorDiagnostics import mail_diagnostics, purge_error_reports, save_error_report, sql_shape
from gdo.base.ErrorMail import report_exception


class ErrorMailTest(unittest.TestCase):
    def config(self, **overrides):
        values = {'mail.errors_to': 'errors@example.test', 'mail.sender': 'mira@example.test',
                  'mail.debug': '0', 'mail.host': 'localhost', 'mail.port': '587',
                  'mail.tls': '1', 'mail.user': 'login', 'mail.pass': 'secret'}
        values.update(overrides)
        return lambda key, default='': values.get(key, default)

    def test_empty_recipient_never_connects(self):
        for value in ('', '   ', None):
            with self.subTest(value=value), \
                    patch.object(Application, 'config', side_effect=self.config(**{'mail.errors_to': value})), \
                    patch('gdo.base.ErrorMail.smtplib.SMTP') as smtp:
                self.assertFalse(report_exception(ValueError('secret')))
                smtp.assert_not_called()

    def test_send_includes_stack_without_sensitive_message_or_locals(self):
        try:
            raise ValueError('password=secret')
        except ValueError as error:
            with patch.object(Application, 'config', side_effect=self.config()), \
                    patch('gdo.base.ErrorMail.request_context', return_value=('https://example.test/', 'Mira')), \
                    patch('gdo.base.ErrorMail.save_error_report', return_value='report-id') as save, \
                    patch('gdo.base.ErrorMail.smtplib.SMTP') as smtp:
                self.assertTrue(report_exception(error))
        client = smtp.return_value.__enter__.return_value
        message = client.send_message.call_args.args[0]
        self.assertIn('ValueError', message['Subject'])
        self.assertEqual('exception', message['X-PyGDO-Report'])
        self.assertIn('Expires', message)
        body = message.get_body(preferencelist=('plain',)).get_content()
        self.assertIn('test_error_mail.py', body)
        self.assertIn('test_send_includes_stack', body)
        self.assertIn('Site: https://example.test/', body)
        self.assertIn('report-id.json', body)
        self.assertIn('User: Mira', body)
        self.assertNotIn('secret', body)
        self.assertIn('[redacted]', str(save.call_args.args[2]))
        self.assertNotIn('password=secret', str(save.call_args))
        client.starttls.assert_called_once()

    def test_request_context_omits_path_and_query(self):
        from gdo.base.ErrorMail import request_context
        env = {'REQUEST_URI': '/app/core.login.password.secret.html?token=secret'}
        user = MagicMock()
        user.get_name.return_value = 'Mira\nInjected'
        with patch.object(Application, 'IS_HTTP', True), \
             patch.object(Application, 'STORAGE', SimpleNamespace(environ=env)), \
             patch.object(Application, 'PROTOCOL', 'https'), \
             patch.object(Application, 'domain', return_value='example.test'), \
             patch.object(Application, 'web_root', return_value='/app/'), \
             patch.object(Application, 'get_current_user', return_value=user):
            url, name = request_context()
            self.assertEqual('https://example.test/', url)
            self.assertEqual('MiraInjected', name)
            env['REQUEST_URI'] = '/secret/file.txt?token=secret'
            self.assertEqual('https://example.test/', request_context()[0])

    def test_wrapped_db_connection_failure_is_neither_mailed_nor_logged(self):
        from gdo.base.Logger import Logger
        try:
            try:
                raise ProgrammingError('password=secret', errno=1045, sqlstate='28000')
            except ProgrammingError:
                raise RuntimeError('wrapper') from None
        except RuntimeError as error:
            with patch.object(Application, 'config', side_effect=self.config()), \
                    patch('gdo.base.ErrorMail.smtplib.SMTP') as smtp, \
                    patch.object(Logger, 'write') as write, \
                    patch('gdo.base.Logger.sys.stderr') as stderr:
                self.assertFalse(report_exception(error))
                Logger.exception(error)
            smtp.assert_not_called()
            write.assert_not_called()
            stderr.write.assert_not_called()

    def test_ordinary_db_failure_has_fixed_diagnostics(self):
        error = ProgrammingError("Unknown column 'secret'", errno=1054, sqlstate='42S22')
        self.assertEqual((['MySQL 1054 (SQLSTATE 42S22): Unknown column'], []), mail_diagnostics(error))

    def test_db_query_frame_keeps_shape_not_values(self):
        from gdo.base.Database import Database
        from gdo.base.Exceptions import GDODBException

        db = Database('local', 'sandbox', 'login', 'password-marker')
        cursor = MagicMock()
        captured = []
        cursor.execute.side_effect = ProgrammingError('raw error marker', errno=1054, sqlstate='42S22')
        with patch.object(Database, 'cursor', return_value=cursor), \
                patch.object(Database, 'get_link'), patch.object(Database, 'debug_query'), \
                patch.object(Application, 'DB_WRITES', 0), \
                patch('gdo.base.Database.Logger.exception',
                      side_effect=lambda error, _: captured.append(mail_diagnostics(error))):
            with self.assertRaises(GDODBException):
                db.query("SELECT name FROM customers WHERE id=123 AND email='literal-marker'")
        summaries, frames = captured[0]
        query_frame = next(frame['locals'] for frame in frames if 'query_operation' in frame['locals'])
        self.assertEqual('SELECT name FROM customers WHERE id=? AND email=?', query_frame['query'])
        self.assertEqual('[redacted]', query_frame['self'])
        for secret in ('raw error marker', 'literal-marker', 'password-marker'):
            self.assertNotIn(secret, str((summaries, frames)))

    def test_sql_shape_masks_literals_and_comments(self):
        query = "SELECT `id` FROM `gdo_user` WHERE email='O''secret' AND id=234 /* private */"
        self.assertEqual('SELECT `id` FROM `gdo_user` WHERE email=? AND id=? ?', sql_shape(query))
        self.assertEqual('SELECT ?,?,?', sql_shape('SELECT 0xDEADBEEF,0b10,1.3e+8'))
        self.assertNotIn('secret', sql_shape("SELECT 'slash\\'secret'"))
        self.assertNotIn('secret', sql_shape("SELECT 1 /* secret"))

    def test_private_report_permissions_and_expiry(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / 'protected').mkdir()
            with patch.object(Application, 'file_path', side_effect=lambda path: str(Path(root) / path)):
                report = save_error_report('stack', [], [{'locals': {'query': 'SELECT ?'}}])
                path = Path(root) / 'protected' / f'error-reports-{os.geteuid()}' / f'{report}.json'
                self.assertEqual(0o600, path.stat().st_mode & 0o777)
                self.assertEqual(0o700, path.parent.stat().st_mode & 0o777)
                fresh = path.stat().st_mtime
                unrelated = path.parent / 'keep.json'
                unrelated.touch()
                link = path.parent / ('a' * 32 + '.json')
                link.symlink_to(unrelated)
                with patch('gdo.base.ErrorDiagnostics.time.time', return_value=fresh + 7199):
                    purge_error_reports()
                    self.assertTrue(path.exists())
                with patch('gdo.base.ErrorDiagnostics.time.time', return_value=fresh + 7201):
                    purge_error_reports()
                    self.assertFalse(path.exists())
                self.assertTrue(unrelated.exists())
                self.assertTrue(link.is_symlink())

    def test_request_context_without_http_or_user(self):
        from gdo.base.ErrorMail import request_context
        with patch.object(Application, 'IS_HTTP', False):
            self.assertEqual(('unavailable', 'unavailable'), request_context())
        with patch.object(Application, 'IS_HTTP', True), \
             patch.object(Application, 'STORAGE', SimpleNamespace(environ={'path': '/'})), \
             patch.object(Application, 'PROTOCOL', 'https'), \
             patch.object(Application, 'domain', return_value='example.test'), \
             patch.object(Application, 'get_current_user', return_value=None):
            self.assertEqual(('https://example.test/', 'unavailable'), request_context())

    def test_debug_and_header_injection_do_not_send(self):
        for values in ({'mail.debug': '1'}, {'mail.errors_to': 'x@example.test\nBcc: evil@example.test'}):
            with self.subTest(values=values), patch.object(Application, 'config', side_effect=self.config(**values)), \
                    patch('gdo.base.ErrorMail.smtplib.SMTP') as smtp:
                self.assertFalse(report_exception(ValueError('x')))
                smtp.assert_not_called()

    def test_mail_failure_does_not_propagate(self):
        with patch.object(Application, 'config', side_effect=self.config()), \
                patch('gdo.base.ErrorMail.smtplib.SMTP', side_effect=OSError('secret')), \
                patch('gdo.base.ErrorMail.sys.stderr') as stderr:
            self.assertFalse(report_exception(ValueError('x')))
        self.assertNotIn('secret', str(stderr.write.call_args))

    def test_logger_invokes_error_notification(self):
        from gdo.base.Logger import Logger
        error = ValueError('example')
        with patch.object(Logger, 'traceback', return_value='stack'), \
                patch.object(Logger, 'write'), patch('gdo.base.Logger.sys.stderr'), \
                patch('gdo.base.ErrorMail.report_exception') as report:
            Logger.exception(error)
        report.assert_called_once_with(error)

    def test_same_exception_is_reported_at_most_once(self):
        error = ValueError('test')
        with patch.object(Application, 'config', side_effect=self.config()), \
                patch('gdo.base.ErrorMail.smtplib.SMTP') as smtp:
            self.assertTrue(report_exception(error))
            self.assertFalse(report_exception(error))
        smtp.assert_called_once()

    def test_exception_chain_retains_types_and_locations_not_messages(self):
        from gdo.base.ErrorMail import safe_stack
        try:
            try:
                raise ValueError('inner secret')
            except ValueError as cause:
                raise RuntimeError('outer secret') from cause
        except RuntimeError as error:
            stack = safe_stack(error)
        self.assertIn('RuntimeError', stack)
        self.assertIn('ValueError', stack)
        self.assertIn('test_error_mail.py', stack)
        self.assertNotIn('secret', stack)

    def test_async_handler_preserves_previous_and_does_not_install_twice(self):
        from gdo.base.ErrorMail import install_async_exception_handler
        loop = MagicMock()
        previous = MagicMock()
        loop.get_exception_handler.return_value = previous
        install_async_exception_handler(loop)
        handler = loop.set_exception_handler.call_args.args[0]
        error = ValueError('test')
        with patch('gdo.base.Logger.Logger.exception') as log:
            handler(loop, {'exception': error})
        log.assert_called_once_with(error, 'Unhandled asyncio task exception')
        previous.assert_called_once_with(loop, {'exception': error})
        loop.reset_mock()
        loop.get_exception_handler.return_value = handler
        install_async_exception_handler(loop)
        loop.set_exception_handler.assert_not_called()

    def test_new_install_default_recipient_is_empty(self):
        from gdo.install.Config import Config
        fields = Config.defaults()
        self.assertIn(fields['mail.errors_to'], ('', None))
