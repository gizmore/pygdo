from typing import TYPE_CHECKING

from gdo.base.Render import Mode
from gdo.core.GDO_User import GDO_User
from gdo.date.Time import Time

if TYPE_CHECKING:
    from gdo.core.GDO_Server import GDO_Server

from gdo.base.Application import Application
from gdo.base.ConnectorFlow import outbound, record
from gdo.base.Logger import Logger
from gdo.base.Message import Message


class Connector:
    AVAILABLE = {}  # Static all
    TEXT_CONNECTORS = []  # Static without web

    _server: 'GDO_Server|None'  # instance server
    _connected: bool
    _connecting: bool
    _tried_connecting: bool
    _connect_failures: int
    _next_connect_time: float

    @classmethod
    def text_connectors(cls) -> str:
        return ",".join(cls.TEXT_CONNECTORS)

    @classmethod
    def register(cls, klass, is_text: bool = True):
        name = klass.__name__.lower()
        cls.AVAILABLE[name] = klass
        if is_text and name not in cls.TEXT_CONNECTORS:
            cls.TEXT_CONNECTORS.append(name)
        elif not is_text and name in cls.TEXT_CONNECTORS:
            cls.TEXT_CONNECTORS.remove(name)

    @classmethod
    def get_by_name(cls, name: str):
        return cls.AVAILABLE.get(name.lower(), None)

    ############
    # Instance #
    ############
    def __init__(self):
        super().__init__()
        self._server = None
        self._connected = False
        self._connecting = False
        self._tried_connecting = False
        self._connect_failures = 0
        self._next_connect_time = Application.TIME

    def __repr__(self):
        return f"{self.__class__.__name__}#{self._server}"

    def __eq__(self, other):
        return type(self) == type(other) and (self._server == other._server or (self._server is None and other._server is None))

    def get_render_mode(self) -> Mode:
        return Mode.render_txt

    def render_user_connect_help(self) -> str:
        return self._server.gdo_val('serv_url')

    def render_user_command_help(self) -> str:
        return f'({self._server.gdo_val('serv_trigger')}help)'

    def gdo_has_channels(self) -> bool:
        return False

    def gdo_allow_user_displayname(self) -> bool:
        return False

    def gdo_is_quick_connector(self) -> bool:
        """Whether owner messages may request a quick agent response."""
        return False

    @classmethod
    def gdo_local_connector(cls) -> bool:
        """Allow this connector when Dog starts with --coward=1."""
        return False

    def gdo_needs_authentication(self) -> bool:
        """
        Overwrite this if a connector needs explicit authentication. For example Web or IRC. Bash and Telegram is treated as authenticated already.
        """
        return True

    async def gdo_connect(self) -> bool:
        self._connected = True
        return True

    async def gdo_disconnect(self, quit_message: str):
        return

    def gdo_disconnected(self):
        return

    async def gdo_send_to_channel(self, msg: Message):
        Logger.debug(f"{self.get_name()} has stub send_to_channel()")

    async def gdo_send_to_user(self, msg: Message, notice: bool=False):
        Logger.debug(f"{self.get_name()} has stub send_to_user()")

    def gdo_send_correlated_reply(self, user: GDO_User, request: str, message: str) -> bool:
        return False

    def gdo_get_dog_user(self) -> GDO_User:
        return GDO_User.system()

    def get_name(self):
        return self.__class__.__name__.lower()

    def is_connected(self) -> bool:
        return self._connected

    def is_connecting(self) -> bool:
        return self._connecting

    def should_connect_now(self) -> bool:
        return Application.TIME >= self._next_connect_time

    async def connect(self) -> bool:
        Logger.debug("Connector.connect()")
        self._connecting = True
        self._tried_connecting = True
        await self.gdo_connect()
        if self._connected:
            self.connect_success()
        else:
            self.connect_failed()
        return self._connected

    async def disconnect(self, quit_message: str = None) -> bool:
        """
        Actively disconnect
        """
        Logger.debug(f"disconnect({quit_message})")
        await self.gdo_disconnect(quit_message or "PyGDO QUIT without further message")
        self.disconnected()
        return True

    def disconnected(self):
        """Mark an intentional disconnect; the owner may reconnect immediately."""
        self._connected = False
        self._connecting = False
        self._connect_failures = 0
        self._next_connect_time = Application.TIME
        self.gdo_disconnected()

    def connection_lost(self):
        """Mark an unexpected remote failure and back off reconnect attempts.

        Treating an EOF, reset or IRC ``ERROR`` like an intentional disconnect
        caused a tight connect/disconnect loop.  Servers then quite reasonably
        throttle the client.  Keep the normal bounded retry policy, but make
        sure a connected socket which dies participates in it as well.
        """
        self._connected = False
        self._connecting = False
        self._connect_failures += 1
        self._next_connect_time = Application.TIME + min(
            self._connect_failures * 10,
            Time.ONE_MINUTE * 2,
        )
        self.gdo_disconnected()

    def connect_failed(self):
        self._connect_failures += 1
        self._next_connect_time = Application.TIME + (min(self._connect_failures * 10, Time.ONE_MINUTE*2))
        self._connecting = False

    def connect_success(self):
        self._connected = True
        self._connecting = False
        self._connect_failures = 0

    def server(self, server):
        if not self._server:
            self._server = server
            self._next_connect_time = Application.TIME
        return self

    def render_outgoing(self, msg: Message):
        """Render a message only when it crosses a connector format boundary."""
        destination = self.get_render_mode()
        source = msg._result_mode
        if source == destination:
            return
        if msg._gdt_result:
            msg._result = msg.render_response(destination)
        else:
            from gdo.base.Render import Render
            msg._result = Render.convert_text(msg._result, source, destination)
        msg._result_mode = destination

    async def send_to_channel(self, msg: Message, with_events: bool=True):
        self.render_outgoing(msg)
        await self._send_message_flow('channel', self.gdo_send_to_channel, msg)
        msg._env_user = self.gdo_get_dog_user()
        if with_events:
            await Application.EVENTS.publish('msg_sent', msg)

    async def send_to_user(self, msg: Message, with_events: bool=True, notice: bool=False):
        self.render_outgoing(msg)
        msg._env_target_user = msg._env_user
        await self._send_message_flow('direct', self.gdo_send_to_user, msg, notice)
        msg._env_user = self.gdo_get_dog_user()
        if with_events:
            await Application.EVENTS.publish('msg_sent', msg)

    def message_flow(self, direction, scope, status, *, event='message', error=None, layer='message'):
        record(self._server, direction, event, status, scope=scope, error=error, layer=layer)

    async def _send_message_flow(self, scope, send, *args, status='handoff', event='message', layer='message'):
        return await outbound(self._server, scope, send, *args, status=status, event=event, layer=layer)

    def is_user_online(self, user: GDO_User) -> bool:
        return user.get_name() in self._server._users
