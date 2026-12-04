import asyncio
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch

from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.base.Message import Message
from gdo.base.Render import Mode
from gdo.core.Connector import Connector


class ConnectorFlowTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        dog = patch.object(Application, 'IS_DOG', True)
        dog.start()
        self.addCleanup(dog.stop)
        self.server = Mock(get_name=Mock(return_value='some\nserver'),
                           get_connector_name=Mock(return_value='test'))
        self.connector = Connector().server(self.server)
        self.connector.gdo_send_to_user = AsyncMock()
        self.connector.gdo_send_to_channel = AsyncMock()
        self.connector.gdo_get_dog_user = Mock(return_value=Mock())
        self.output = StringIO()
        directory = self.enterContext(TemporaryDirectory())
        self.directory = Path(directory)
        self.enterContext(patch.object(Logger, '_base', directory + '/'))

    def flow_log(self):
        return ''.join(path.read_text(encoding='utf8') for path in self.directory.glob('*_dog-flow.log'))

    async def test_base_outbound_logs_one_handoff_without_message_or_recipient(self):
        msg = Message('PRIVATE_INPUT', Mode.render_txt).result('PRIVATE_REPLY')
        msg._env_user = Mock()
        with redirect_stdout(self.output):
            await self.connector.send_to_user(msg, with_events=False)
            await self.connector.send_to_channel(msg, with_events=False)
        self.assertEqual('', self.output.getvalue())
        self.assertEqual(['user << some_server', 'channel << some_server'], self.flow_log().splitlines())

    async def test_failure_and_cancellation_keep_original_exception(self):
        msg = Message('', Mode.render_txt).result('PRIVATE_REPLY')
        msg._env_user = Mock()
        self.connector.gdo_send_to_user.side_effect = [
            ConnectionError('PRIVATE_ERROR'), asyncio.CancelledError(),
        ]
        with redirect_stdout(self.output):
            with self.assertRaises(ConnectionError):
                await self.connector.send_to_user(msg, with_events=False)
            with self.assertRaises(asyncio.CancelledError):
                await self.connector.send_to_user(msg, with_events=False)
        self.assertEqual('', self.output.getvalue())
        self.assertEqual(['user << some_server ConnectionError failed', 'user << some_server cancelled'],
                         self.flow_log().splitlines())

    async def test_base_inbound_records_tcp_session_scope_before_dispatch(self):
        message = Message('PASSWORD_INPUT', Mode.render_txt)
        message._env_server = self.server
        message._env_channel = Mock()
        message._tcp_origin = object()

        async def execute():
            self.assertEqual('some_server << session\n', self.flow_log())

        with (redirect_stdout(self.output), patch.object(Application, 'tick'),
              patch('gdo.base.Trans.Trans.message_context', return_value=nullcontext()),
              patch.object(message, '_execute_in_context', side_effect=execute)):
            await message.execute()
        self.assertEqual('', self.output.getvalue())

    async def test_regular_non_dog_use_is_quiet(self):
        message = Message('', Mode.render_txt).result('PRIVATE_REPLY')
        message._env_user = Mock()
        with patch.object(Application, 'IS_DOG', False), redirect_stdout(self.output):
            await self.connector.send_to_user(message, with_events=False)
        self.assertEqual('', self.output.getvalue())
        self.assertEqual('', self.flow_log())
