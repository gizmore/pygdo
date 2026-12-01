import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.base.Application import Application
from gdo.base.Message import Message
from gdo.base.Render import Mode
from gdo.core.GDT_UserType import GDT_UserType
from gdo.net.connector.TCP import TcpSession


class TriggerDiscoveryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name in ('tick', 'get_mode', 'mode', 'fresh_page', 'set_current_user'):
            stack.enter_context(patch.object(Application, name))
        self.events = stack.enter_context(patch.object(Application, 'EVENTS', create=True))
        self.events.publish = AsyncMock()
        self.sender = MagicMock()
        self.sender.get_setting_value.return_value = False
        self.sender.get_user_type.return_value = GDT_UserType.MEMBER
        self.server = MagicMock()
        self.server.get_trigger.return_value = '!'
        self.connector = self.server.get_connector.return_value
        self.connector.send_to_channel = AsyncMock()
        self.connector.send_to_user = AsyncMock()
        dog = self.connector.gdo_get_dog_user.return_value
        dog.is_system.return_value = False
        dog.get_displayname.return_value = 'Mira'

    def message(self, text=' TrIgGeRs '):
        return Message(text, Mode.render_txt).env_server(self.server).env_user(self.sender)

    async def test_channel_reply_precedes_events_without_a_sender_prefix(self):
        channel = MagicMock()
        channel.get_trigger.return_value = '&'
        message = self.message().env_channel(channel)
        await message.execute()
        self.assertEqual('Mira: &', message._result)
        self.assertFalse(message.wants_sender_prefix())
        self.connector.send_to_channel.assert_awaited_once_with(message, False)
        self.events.publish.assert_not_awaited()

    async def test_private_reply_uses_the_server_and_origin_user(self):
        message = self.message()
        self.connector.send_to_user.side_effect = lambda msg, *_: self.assertIs(self.sender, msg._env_user)
        await message.execute()
        self.assertEqual('Mira: !', message._result)
        self.connector.send_to_user.assert_awaited_once_with(message, False, False)
        self.events.publish.assert_not_awaited()

    async def test_bot_is_not_answered_and_nonmatching_text_is_dispatched(self):
        self.sender.get_user_type.return_value = GDT_UserType.BOT
        await self.message().execute()
        self.connector.send_to_user.assert_not_awaited()
        self.events.publish.assert_not_awaited()
        message = self.message('tell me the triggers')
        await message.execute()
        self.events.publish.assert_awaited_once_with('new_message', message)

    async def test_tcp_discovery_uses_the_requesting_socket_without_a_user_lookup(self):
        session = TcpSession.__new__(TcpSession)
        session.connector = self.connector
        session.connector._server = self.server
        self.server.render_name.return_value = '8-tcp'
        session.channel = MagicMock()
        session.channel.get_name.return_value = 'ghost'
        session.channel.get_trigger.return_value = '$'
        session.user = self.sender
        session.user.get_user_type.return_value = GDT_UserType.GHOST
        session.user.render_name.return_value = 'guest'
        session.writer = MagicMock()
        session.writer.drain = AsyncMock()
        message = self.message().env_channel(session.channel)
        message.trigger_discovery(True, session.reply_with_trigger)

        await message.execute()

        session.writer.write.assert_called_once_with(b'#ghost guest{8-tcp}  Dog: $\r\n')
        session.writer.drain.assert_awaited_once()
        self.connector.send_to_channel.assert_not_awaited()
        self.events.publish.assert_not_awaited()
