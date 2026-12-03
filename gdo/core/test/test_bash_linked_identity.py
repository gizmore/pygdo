import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch


spec = importlib.util.spec_from_file_location(
    'pygdo_cli_under_test', Path(__file__).resolve().parents[3] / 'bin' / 'pygdo.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


class BashLinkedIdentityTest(unittest.TestCase):
    def test_real_local_user_uses_linked_identity_without_inheriting_authentication(self):
        origin = MagicMock()
        origin.get_name.return_value = 'gizmore'
        origin.is_authenticated.return_value = False
        master = SimpleNamespace(_authenticated=True, name='web')
        origin.get_effective_user.return_value = master
        with patch.object(cli.os, 'geteuid', return_value=1000), \
                patch.object(cli.pwd, 'getpwuid', return_value=SimpleNamespace(pw_name='gizmore')):
            resolved = cli.cli_effective_user(origin)
        self.assertEqual('web', resolved.name)
        self.assertFalse(resolved._authenticated)
        self.assertTrue(master._authenticated)

    def test_other_local_user_cannot_inherit_linked_identity(self):
        origin = MagicMock()
        origin.get_name.return_value = 'gizmore'
        with patch.object(cli.os, 'geteuid', return_value=1001), \
                patch.object(cli.pwd, 'getpwuid', return_value=SimpleNamespace(pw_name='other')):
            self.assertIs(origin, cli.cli_effective_user(origin))
        origin.get_effective_user.assert_not_called()

    def test_allmighty_requires_enabled_local_authenticated_owner(self):
        for enabled, tty, name, auth, system, owner_system, permitted in (
                (True, True, 'gizmore', True, False, False, True),
                (False, True, 'gizmore', True, False, False, True),
                (True, False, 'gizmore', True, False, False, True),
                (True, True, 'someone_else', True, False, False, True),
                (True, True, 'gizmore', False, False, False, True),
                (True, True, 'gizmore', True, True, False, True),
                (True, True, 'gizmore', True, False, True, True),
                (True, True, 'gizmore', True, False, False, False)):
            origin = MagicMock()
            origin.get_name.return_value = name
            origin.is_authenticated.return_value = auth
            origin.is_system.return_value = system
            owner = origin.get_effective_user.return_value
            owner.is_system.return_value = owner_system
            owner.has_permission.return_value = permitted
            with (self.subTest(enabled=enabled, tty=tty, name=name, auth=auth, system=system,
                               owner_system=owner_system, permitted=permitted),
                  patch.object(cli.sys.stdin, 'isatty', return_value=tty),
                  patch.object(cli.pwd, 'getpwuid', return_value=SimpleNamespace(pw_name='gizmore')),
                  patch('gdo.core.module_core.module_core.instance') as core):
                core.return_value.get_config_value.return_value = enabled
                self.assertEqual(enabled and tty and name == 'gizmore' and auth
                                 and not system and not owner_system and permitted,
                                 cli.owner_repl_uses_allmighty(origin))


class BashAllmightyRoutingTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_direct_repl_text_bypasses_the_message_pipeline(self):
        for from_repl, enabled, line, direct in (
                (True, True, '  hallo   Mira\nzweite Zeile  ', True),
                (True, False, 'hallo Mira', False),
                (False, True, 'hallo Mira', False),
                (True, True, '$ping', False)):
            with (self.subTest(from_repl=from_repl, enabled=enabled, line=line),
                  patch('gdo.core.connector.Bash.Bash.get_server') as bash,
                  patch('gdo.base.Util.CLI.get_current_user', new_callable=AsyncMock),
                  patch.object(cli, 'owner_repl_uses_allmighty', return_value=enabled),
                  patch.object(cli, 'get_parser', new_callable=AsyncMock) as parser,
                  patch('gdo.core.GDO_Session.GDO_Session.for_user'),
                  patch('gdo.base.Application.Application.EVENTS',
                        SimpleNamespace(publish=AsyncMock(side_effect=RuntimeError('legacy'))), create=True) as events,
                  patch('gdo.mira.util.send_repl_prompt') as send):
                bash.return_value.get_trigger.return_value = '$'
                if direct:
                    await cli.process_line(line, from_repl=from_repl)
                    send.assert_called_once_with(line)
                    events.publish.assert_not_awaited()
                    parser.assert_not_awaited()
                else:
                    with self.assertRaisesRegex(RuntimeError, 'legacy'):
                        await cli.process_line(line, from_repl=from_repl)
                    send.assert_not_called()
                    events.publish.assert_awaited_once()
