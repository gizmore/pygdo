import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from gdo.base.Logger import Logger


class LoggerPathTest(unittest.TestCase):
    def test_display_name_is_safe_and_user_id_disambiguates(self):
        user = MagicMock()
        user.get_displayname.return_value = '../Mira / Sparkles'
        user.get_id.return_value = 123
        user.get_server.return_value.get_name.return_value = 'Telegram'
        with patch.object(Logger, '_base', '/logs/', create=True):
            self.assertEqual('/logs/Telegram/Mira_Sparkles-123/', Logger.user_log_dir(user))
            user.get_id.return_value = 124
            self.assertEqual('/logs/Telegram/Mira_Sparkles-124/', Logger.user_log_dir(user))


    def test_configured_creation_mode_for_sync_async_and_flow(self):
        with TemporaryDirectory() as root, \
                patch.object(Logger, '_base', root + '/'), \
                patch.object(Logger, 'get_user', return_value=None), \
                patch.object(Logger, 'LINES_WRITTEN', 0), \
                patch('gdo.base.Application.Application.config', return_value='0o0600'):
            Logger.message('sync')
            asyncio.run(Logger.awrite('async.log', 'async'))
            Logger._write_flow_batch(root + '/', ['flow'], 0)
            files = list(Path(root).glob('*.log'))
            self.assertEqual(3, len(files))
            for path in files:
                self.assertEqual(0o600, path.stat().st_mode & 0o777)

    def test_denied_user_copy_keeps_primary_entry(self):
        user = MagicMock()
        user.get_id.return_value = '5'
        user.get_displayname.return_value = user.get_name.return_value = 'tester'
        user.get_server.return_value.get_name.return_value = 'Web'
        with TemporaryDirectory() as root, \
                patch.object(Logger, '_base', root + '/'), \
                patch.object(Logger, 'get_user', return_value=user), \
                patch.object(Logger, 'LINES_WRITTEN', 0), \
                patch('gdo.base.Util.Files.create_dir', side_effect=PermissionError), \
                patch('gdo.base.Util.Files.acreate_dir', side_effect=PermissionError), \
                patch('sys.stderr.write') as warning:
            Logger.message('saved')
            asyncio.run(Logger.awrite('message.log', 'async saved'))
            self.assertEqual(2, Logger.LINES_WRITTEN)
            log = next(Path(root).glob('*_message.log')).read_text()
            self.assertIn('tester - saved\n', log)
            self.assertIn('tester - async saved\n', log)
            self.assertEqual(2, warning.call_count)


def test_invalid_id_cannot_escape_user_log_directory(monkeypatch):
    import pytest

    user = MagicMock()
    user.get_displayname.return_value = 'Mira'
    user.get_id.return_value = '../other'
    monkeypatch.setattr(Logger, '_base', '/logs/', raising=False)
    with pytest.raises(ValueError):
        Logger.user_log_dir(user)
