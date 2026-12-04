import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.base.Application import Application
from gdo.base.Message import Message
from gdo.net.connector.TCP import TcpSession


class LinkedAccount:
    def __init__(self, authenticated):
        self._authenticated = authenticated

    def is_authenticated(self):
        return self._authenticated


class TcpPreAuthTest(IsolatedAsyncioTestCase):
    def make_session(self, *lines):
        reader = asyncio.StreamReader()
        reader.feed_data(b''.join(line + b'\r\n' for line in lines))
        reader.feed_eof()
        writer = MagicMock()
        writer.drain = AsyncMock()
        writer.wait_closed = AsyncMock()
        connector = MagicMock()
        connector.close_session = AsyncMock()
        connector._server.render_name.return_value = 'tcp'
        channel = connector._server.get_or_create_channel.return_value
        channel.get_name.return_value = 'ghost'
        channel.get_trigger.return_value = '!'
        ghost = MagicMock()
        ghost.is_ghost.return_value = True
        ghost.render_name.return_value = 'guest'
        return TcpSession(reader, writer, connector, ghost)

    @patch.object(Application, 'set_current_user')
    @patch.object(Message, 'execute', new_callable=AsyncMock)
    async def test_pre_login_commands_reply_only_to_their_own_socket(self, dispatch, _):
        first = self.make_session(b'!whoami', b'!unknown', b'!tcpauth fixture example && whoami', b'triggers')
        second = self.make_session(b'!ping')
        await asyncio.gather(first.run(), second.run())
        required = b'#ghost guest{tcp}  Authentication required\r\n'
        self.assertEqual([b'HELO\r\n', required, required, required, b'#ghost guest{tcp}  Dog: !\r\n'],
                         [c.args[0] for c in first.writer.write.call_args_list])
        self.assertEqual([b'HELO\r\n', required],
                         [c.args[0] for c in second.writer.write.call_args_list])
        dispatch.assert_not_awaited()

    @patch.multiple(Application, tick=MagicMock(), fresh_page=MagicMock(),
                    mode=MagicMock(), set_current_user=MagicMock())
    async def test_login_and_authenticated_commands_still_reach_dispatch(self):
        session = self.make_session(b'!tcpauth fixture "example&&password"', b'!whoami')
        origin = session.user
        linked = LinkedAccount(False)
        origin.get_effective_user.return_value = linked
        origin.is_authenticated.return_value = False
        seen = []

        async def dispatch(message):
            effective = message.effective_message_user(origin)
            self.assertIsNot(effective, linked)
            seen.append((message._message, effective.is_authenticated()))
            if origin.is_ghost():
                origin.is_ghost.return_value = False
                origin.is_authenticated.return_value = True

        with patch.object(Message, 'execute', autospec=True, side_effect=dispatch):
            await session.run()

        self.assertEqual([('!tcpauth fixture "example&&password"', False), ('!whoami', True)], seen)
        self.assertFalse(linked.is_authenticated())

    @patch.multiple(Application, tick=MagicMock(), fresh_page=MagicMock(),
                    mode=MagicMock(), set_current_user=MagicMock())
    async def test_linked_authentication_never_authenticates_the_socket(self):
        session = self.make_session(b'!whoami')
        origin = session.user
        origin.is_ghost.return_value = False
        origin.is_authenticated.return_value = False
        linked = LinkedAccount(True)
        origin.get_effective_user.return_value = linked
        seen = []

        async def dispatch(message):
            seen.append(message.effective_message_user(origin).is_authenticated())

        with patch.object(Message, 'execute', autospec=True, side_effect=dispatch):
            await session.run()

        self.assertEqual([False], seen)
        self.assertTrue(linked.is_authenticated())
