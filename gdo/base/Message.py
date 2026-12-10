import asyncio

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from gdo.core.GDT_Container import GDT_Container
from gdo.core.GDT_UserType import GDT_UserType

if TYPE_CHECKING:
    from gdo.core.Connector import Connector
    from gdo.core.GDO_User import GDO_User

from gdo.base.Application import Application
from gdo.base.ConnectorFlow import record
from gdo.base.Exceptions import GDOParamError, GDOModuleException
from gdo.base.GDT import GDT
from gdo.base.Logger import Logger
from gdo.base.Method import Method
from gdo.base.Render import Mode
from copy import copy
from gdo.base.WithEnv import WithEnv
from gdo.base.Parser import Parser


class Message(WithEnv):

    CURRENT: 'Message' = None

    _method: Method
    _message: str
    _result: str
    _result_mode: Mode
    _thread_user: 'GDO_User'  # For chatgpt
    _gdt_result: GDT  # For chatgpt
    _delivered: bool

    def __init__(self, message: str, mode: Mode):
        super().__init__()
        self.env_http(False)
        self.env_mode(mode)
        self._message = message
        self._env_reply_to = None
        self._reply_privately = False
        self._reply_notice = False
        self._thread_user = None
        self._no_sender_prefix = False
        self._env_channel = None
        self._env_session = None
        self._result = ''
        # ``_env_mode`` describes the inbound command.  Result text has its
        # own mode because it may be routed to a different connector later.
        self._result_mode = Mode.render_txt
        self._gdt_result = None
        self._delivered = False
        # Only a trusted connector may set this for its own inbound message.
        self._origin_authenticated = None
        self._trigger_discovery_allowed = True
        self._trigger_discovery_reply = None
        self.__class__.CURRENT = self

    def get_connector(self) -> 'Connector':
        return self._env_server.get_connector()

    def message_copy(self) -> 'Message':
        copy = (Message(self._message, self._env_mode).env_copy(self).
                result(self._result, self._result_mode).result_gdt(self._gdt_result).
                comrade(self._thread_user).no_sender_prefix(self._no_sender_prefix))
        copy._env_reply_to = self._env_reply_to
        copy._reply_privately = self._reply_privately
        copy._reply_notice = self._reply_notice
        return copy

    def message(self, text: str):
        self._message = text
        return self

    def effective_message_user(self, origin):
        user = origin.get_effective_user()
        if self._origin_authenticated is not None:
            user = copy(user)
            user._authenticated = self._origin_authenticated
        return user

    def origin_authentication(self, authenticated: bool):
        """Use the connector-verified login state only for this message."""
        self._origin_authenticated = authenticated is True
        return self

    def platform_identity(self, sender_id, trusted=True):
        """Scope a verified platform sender's authentication to this message."""
        return self.origin_authentication(bool(trusted and isinstance(sender_id, int)
                                               and not isinstance(sender_id, bool) and sender_id > 0))

    def result(self, result: str, mode: Mode = Mode.render_txt):
        self._result = result
        self._result_mode = mode
        self._delivered = False
        return self

    def result_gdt(self, result: GDT):
        self._gdt_result = result
        self._delivered = False
        return self

    def comrade(self, user: 'GDO_User'):
        self._thread_user = user
        return self

    def no_sender_prefix(self, enabled: bool = True):
        """Request raw connector output without an automatically added sender."""
        self._no_sender_prefix = enabled
        return self

    def reply_privately(self, notice: bool = False):
        """Deliver this response to its sender instead of the source channel."""
        self._reply_privately = True
        self._reply_notice = notice
        return self

    def wants_sender_prefix(self) -> bool:
        """Whether a channel connector should add a visible sender prefix."""
        return not (
            self._thread_user or
            self._no_sender_prefix
        )

    def get_trigger(self):
        if self._env_channel and not self._reply_privately:
            return self._env_channel.get_trigger()
        return self._env_server.get_trigger()

    def trigger_discovery(self, allowed: bool, reply: Callable[[str], Awaitable[None]] | None = None):
        """Let connectors mark edits/bots and supply a native reply when available."""
        self._trigger_discovery_allowed = allowed
        self._trigger_discovery_reply = reply
        return self

    @staticmethod
    def is_trigger_query(text: str) -> bool:
        return text.strip().casefold() == 'triggers'

    def gdo_publish_incoming(self) -> bool:
        return True

    async def _reply_with_trigger(self, sender):
        if (not self._trigger_discovery_allowed or sender is None or sender.get_user_type() in
                (GDT_UserType.BOT, GDT_UserType.CHAPPY, GDT_UserType.SYSTEM)):
            return
        trigger = self.get_trigger()
        if self._trigger_discovery_reply is not None:
            await self._trigger_discovery_reply(trigger)
            return
        connector = self.get_connector()
        dog = connector.gdo_get_dog_user()
        name = (dog.get_displayname() or dog.get_name()) if dog and not dog.is_system() else 'Dog'
        self.result(f'{name}: {trigger}').no_sender_prefix()
        await self.deliver(with_events=False)

    async def execute(self):
        from gdo.base.Trans import Trans
        server = self._env_server
        scope = ('session' if getattr(self, '_tcp_origin', None) is not None
                 else 'channel' if self._env_channel is not None else 'direct')
        record(server, 'in', 'message', 'received', scope=scope)
        Application.tick()
        with Trans.message_context(self._env_server, self._env_channel):
            return await self._execute_in_context()

    async def _execute_in_context(self):
        previous_mode = Application.get_mode()
        Application.mode(self._env_mode)
        try:
            Application.fresh_page()
            sender = self._env_user
            # A linked connector account must keep receiving replies through
            # its original network identity, while every method sees the
            # account which owns shared settings, score and permissions.
            if self._env_user:
                # Ignore is deliberately checked on the originating connector
                # account before linked-account resolution. Service bots still
                # participate in presence, but their automated notices and
                # messages never enter chat, translation, or Mira consumers.
                if self._env_user.get_setting_value('is_ignored'):
                    return
                self._env_reply_to = self._env_user
                # Keep connector authentication local to this message; never
                # authenticate cached accounts across linked networks.
                self._env_user = self.effective_message_user(self._env_user)
                Application.set_current_user(self._env_user)
            if self.is_trigger_query(self._message):
                await self._reply_with_trigger(sender)
                return
            if self.gdo_publish_incoming():
                await Application.EVENTS.publish('new_message', self)
            trigger = self._env_server.get_trigger()
            if self._env_channel is not None:
                trigger = self._env_channel.get_trigger()
            if self._message.startswith(trigger):
                self._message = self._message[1:]
                parser = Parser(self._env_mode, self._env_user, self._env_server, self._env_channel, self._env_session)
                self._method = self.parse_method(parser)
                self._method.env_reply_to(self._env_reply_to)
                self._method._message = self
                return await self.run()
        except GDOModuleException as ex:
            pass
        except GDOParamError as ex:
            self._result = str(ex)
            # Methods render their own CLI syntax.  The old call targeted an
            # obsolete argparse API and hid the original parameter error.
            self._result += " " + self._method.render_cli_usage()
            try:
                await self.deliver()
            except Exception as ex:
                Logger.exception(ex)
        except KeyboardInterrupt as ex:
            raise ex
        except Exception as ex:
            Logger.exception(ex)
            self._result = Application.get_page()._top_bar.render(self._env_mode)
            self._result += str(ex)
            try:
                await self.deliver()
            except Exception as ex:
                Logger.exception(ex)
        finally:
            Application.mode(previous_mode)

    def parse_method(self, parser):
        return parser.parse(self._message)

    def response_mode(self):
        return self._env_server.get_render_mode()

    async def run(self):
        result = self._method.execute()
        while asyncio.iscoroutine(result):
            result = await result
        self._gdt_result = result
        # A connector may use a different output mode than the incoming
        # message. Render once in that final mode: TopBar fields can carry
        # one-shot state, so a second render in ``deliver`` can lose a
        # response such as BlackJack's ``self.msg(...); return self.empty()``.
        self._result_mode = self.response_mode()
        self._result = self.render_response(self._result_mode)
        if not Application.IS_HTTP:
            self._env_session.save()
        await self.deliver()

    def render_response(self, mode: Mode) -> str:
        """Render flash/top-bar output together with a method result.

        Delivery may use a connector-specific rendering mode, so rendering
        only in :meth:`run` used to lose the top bar when ``deliver`` rendered
        the result again.  Keep both pieces together at every render boundary.
        """
        top = Application.get_page()._top_bar.render(mode)
        body = self._gdt_result.render(mode) if self._gdt_result else self._result
        return ' '.join(part for part in (top, body) if part)

    async def deliver(self, with_events: bool=True, with_prefix: bool=True):
        text = self._result
        if not text or self._delivered:
            return
       # self._delivered = True
        if self._env_channel and not self._reply_privately:
            # if with_prefix:
                # reply_to = self._env_reply_to or self._env_user.render_name()
                # text = f"{reply_to}: {text}"
            await self._env_server.get_connector().send_to_channel(self, with_events)
        else:
            self._result = text
            u = self._thread_user if self._thread_user else (self._env_reply_to or self._env_user)
            o = self._env_user
            if u != o:
                self._env_user = u
            await self._env_server.get_connector().send_to_user(
                self, with_events, self._reply_notice)
            # Connectors temporarily tag outbound messages as their Dog user.
            # Keep this inbound message's effective user intact for audit and
            # callers after delivery.
            self._env_user = o
