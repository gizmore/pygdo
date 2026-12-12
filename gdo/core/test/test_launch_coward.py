import unittest
from unittest.mock import AsyncMock, Mock, patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.core.Connector import Connector
from gdo.core.GDO_Server import GDO_Server
from gdo.core.connector.Bash import Bash
from gdo.core.connector.Web import Web
from gdo.core.method.launch import launch
from gdo.core.method.server import server as server_command
from gdo.core.module_core import module_core
from gdo.net.connector.TCP import TCP


class LocalDogTest(unittest.IsolatedAsyncioTestCase):
    def test_coward_parameter_is_a_level_from_zero_to_three(self):
        with patch.object(Application, 'get_mode', return_value=Mode.render_txt):
            method = launch.__new__(launch)
            field = next(field for field in method.gdo_parameters() if field.get_name() == 'coward')
            self.assertIsNone(field.get_value())
            self.assertTrue(field.validate(None))
            core_level = module_core().config_column('launch_level')
            self.assertEqual(3, core_level.get_value())
            for value in ('0', '1', '2', '3'):
                self.assertTrue(field.validate(value))
                self.assertTrue(core_level.validate(value))
            for value in ('-1', '4', 'true'):
                self.assertFalse(field.validate(value))
                self.assertFalse(core_level.validate(value))

    def test_connector_selection_at_each_level(self):
        class Irc(Connector):
            @classmethod
            def gdo_launch_level(cls) -> int:
                return 0

        class Direct(Connector):
            @classmethod
            def gdo_launch_level(cls) -> int:
                return 2

        connectors = {'irc': Irc, 'remote': Connector, 'direct': Direct,
                      'bash': Bash, 'web': Web, 'tcp': TCP}
        servers = [Mock(get_connector_name=Mock(return_value=name)) for name in connectors]
        with (patch.object(Connector, 'AVAILABLE', connectors),
              patch.object(GDO_Server, 'table') as table):
            table.return_value.all.return_value = servers
            for level in range(4):
                with self.subTest(level=level), patch.object(launch, 'LAUNCH_LEVEL', level):
                    self.assertEqual(servers[level:], launch.enabled_servers())

    async def test_only_opted_in_connectors_start_and_no_flags_are_saved(self):
        names = ('bash', 'web', 'tcp', 'remote', 'unregistered')
        servers = [Mock(get_connector_name=Mock(return_value=name)) for name in names]
        connectors = {'bash': Bash, 'web': Web, 'tcp': TCP, 'remote': Connector}
        with (patch.object(Connector, 'AVAILABLE', connectors),
              patch.object(GDO_Server, 'table') as table,
              patch.object(launch, 'SERVERS', []),
              patch.object(launch, 'LAUNCH_LEVEL', 3)):
            table.return_value.all.return_value = servers
            self.assertEqual(servers[:3], launch.enabled_servers())
            remote = servers[3]
            remote._has_loop = False
            await launch.mainloop_step_server(remote)
            self.assertFalse(await launch.enable_server(remote))
            remote.loop.assert_not_called()
            remote.save_val.assert_not_called()
            self.assertEqual([], launch.SERVERS)
            self.assertTrue(all(not item.save_val.called for item in servers))

            cmd = server_command.__new__(server_command)
            cmd.param_value = Mock(return_value=remote)
            cmd.param_val = Mock(return_value='up')
            cmd.err = Mock()
            await cmd.gdo_execute()
            cmd.err.assert_called_once_with('err_server_coward', (remote.get_name(), 3))
            remote.get_connector.assert_not_called()

            launch.LAUNCH_LEVEL = 0
            self.assertEqual(servers, launch.enabled_servers())

    async def test_explicit_level_is_saved_and_later_launches_reuse_it(self):
        method = launch.__new__(launch)
        params = {'force': False, 'coward': None}
        method.param_value = Mock(side_effect=params.__getitem__)
        method.is_running = Mock(return_value=False)
        method.lock_path = Mock(return_value='dummy.pid')
        method.reply = Mock()
        method.err = Mock()
        core = Mock()
        method.gdo_module = Mock(return_value=core)
        core.get_config_value.return_value = 3

        async def save(key, val):
            self.assertEqual('launch_level', key)
            core.get_config_value.return_value = int(val)

        core.save_config_val = AsyncMock(side_effect=save)
        observed = []

        async def running():
            observed.append(launch.LAUNCH_LEVEL)

        method.mainloop = AsyncMock(side_effect=running)
        with (patch.object(Application, 'IS_DOG', False),
              patch.object(Application, 'RESTARTING', False),
              patch('gdo.core.method.launch.Files.put_contents'),
              patch('gdo.core.method.launch.Files.remove') as remove,
              patch('gdo.core.method.launch.signal.signal'),
              patch('gdo.core.method.launch.IPC.send')):
            for requested in (None, 0, None):
                params['coward'] = requested
                await method.gdo_execute()
                self.assertEqual(0, launch.LAUNCH_LEVEL)
            self.assertEqual(3, remove.call_count)
            method.is_running.return_value = True
            params['coward'] = 1
            await method.gdo_execute()
        self.assertEqual([3, 0, 0], observed)
        core.save_config_val.assert_awaited_once_with('launch_level', '0')
        method.err.assert_called_once_with('err_dog_already_running')

    async def test_tcp_restricts_public_binds_but_keeps_unix_socket(self):
        connector = TCP()
        config = Mock(cfg_host=Mock(return_value='0.0.0.0'), cfg_port=Mock(return_value=6121),
                      cfg_unix_socket=Mock(return_value='/tmp/dog-test.sock'))
        with (patch.object(launch, 'LAUNCH_LEVEL', 3),
              patch('gdo.net.module_net.module_net.instance', return_value=config),
              patch('gdo.net.connector.TCP.asyncio.start_server', new_callable=AsyncMock) as tcp,
              patch('gdo.net.connector.TCP.UnixListener.open', new_callable=AsyncMock) as unix,
              patch('gdo.net.connector.TCP.Logger.debug')):
            await connector.mainloop()
            tcp.assert_awaited_once_with(connector._accept_client, '127.0.0.1', 6121)
            unix.assert_awaited_once_with('/tmp/dog-test.sock', connector._accept_client)
            self.assertEqual('::1', TCP.listen_host('::1'))
            self.assertEqual('127.0.0.1', TCP.listen_host('::'))
        for level in range(3):
            with self.subTest(level=level), patch.object(launch, 'LAUNCH_LEVEL', level):
                self.assertEqual('0.0.0.0', TCP.listen_host('0.0.0.0'))
