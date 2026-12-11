import asyncio
from ipaddress import ip_address
from typing import Any

from gdo.base.Application import Application
from gdo.base.ConnectorFlow import outbound, record
from gdo.base.Exceptions import GDOError
from gdo.base.Logger import Logger
from gdo.base.Message import Message
from gdo.base.Parser import Parser
from gdo.base.Render import Mode
from gdo.core.Connector import Connector
from gdo.core.GDO_Session import GDO_Session
from gdo.core.GDO_User import GDO_User
from gdo.net.UnixListener import UnixListener


class TcpGhostSession:
    """Transient per-socket state before TCP authentication.

    Ghost is deliberately not a database user, so it cannot own a persisted
    ``GDO_Session`` either.
    """

    def __init__(self):
        self._data = {}

    def get(self, key: str, default: Any = None):
        return self._data.get(key, default)

    def set(self, key: str, value: Any):
        self._data[key] = value
        return self

    def remove(self, key: str):
        self._data.pop(key, None)
        return self

    def save(self):
        return self


class TcpSession:
    def __init__(self, reader, writer, connector, user):
        self.reader = reader
        self.writer = writer
        self.connector = connector
        self.user = user
        self.channel = self.connector._server.get_or_create_channel(self.user.get_name())
        self.session = TcpGhostSession() if user.is_ghost() else GDO_Session.for_user(user)

    async def send(self, text: str):
        self.writer.write((text + "\r\n").encode("utf-8", "ignore"))
        await self.writer.drain()

    async def reply_with_trigger(self, trigger: str):
        # Discovery also works before authentication, when the shared ghost
        # user is not a routable identity. Reply only on this session's socket.
        await self.reply_on_socket(f'Dog: {trigger}')

    async def reply_on_socket(self, text: str):
        channel = self.channel.get_name()
        target = channel if channel.startswith('#') else f'#{channel}'
        await outbound(
            self.connector._server, 'session', self.send,
            f'{target} {self.user.render_name()}{{{self.connector._server.render_name()}}}  {text}',
            status='written', event='control_reply', layer='adapter')

    def is_login_command(self, command: str) -> bool:
        # Inspect the CLI grammar without looking up or constructing any method.
        if command.partition(' ')[0].lower() != 'tcpauth':
            return False
        parser = Parser(Mode.render_cli, self.user, self.connector._server, self.channel, self.session)
        if len(parser.split_commands(command)) != 1:
            return False
        try:
            return all(isinstance(token, str) for token in parser.tokenize(command))
        except GDOError:
            return False

    async def run(self):
        server = self.connector._server
        try:
            Application.set_current_user(self.user)
            await outbound(server, 'session', self.send, 'HELO',
                           status='written', event='hello', layer='adapter')
            while True:
                data = await self.reader.readline()
                if not data: break
                line = data.decode("utf-8", "ignore").rstrip("\r\n")
                if line in ("exit", "quit"):
                    record(server, 'in', 'close', 'accepted', scope='session', layer='adapter')
                    break
                if self.user.is_ghost():
                    trigger = self.channel.get_trigger()
                    if Message.is_trigger_query(line):
                        record(server, 'in', 'trigger_query', 'accepted', scope='session', layer='adapter')
                        await self.reply_with_trigger(trigger)
                        continue
                    if not line.startswith(trigger):
                        record(server, 'in', 'unauthenticated_input', 'ignored', scope='session', layer='adapter')
                        continue
                    if not self.is_login_command(line[len(trigger):]):
                        record(server, 'in', 'unauthenticated_input', 'rejected', scope='session', layer='adapter')
                        await self.reply_on_socket('Authentication required')
                        continue
                Application.tick()
                Application.fresh_page()
                Application.mode(Mode.render_cli)
                Application.set_current_user(self.user)
                msg = Message(line, Mode.render_cli)
                msg._tcp_origin = self
                # The socket proved the connector account, not the linked
                # account that will provide shared settings and permissions.
                msg.origin_authentication(not self.user.is_ghost() and self.user.is_authenticated())
                msg.env_user(self.user).env_server(self.connector._server).env_channel(self.channel).env_mode(Mode.render_cli).env_session(self.session)
                msg.trigger_discovery(True, self.reply_with_trigger)
                try:
                    await msg.execute()
                except Exception as ex:
                    Logger.exception(ex, "TCP Connector mainloop")
        finally:
            self.writer.close()
            try:
                await self.connector.close_session(self)
            finally:
                try:
                    await self.writer.wait_closed()
                except Exception as ex:
                    Logger.exception(ex, "TCP writer shutdown")


class TCP(Connector):

    _sessions: dict[int,TcpSession]

    _socket: Any

    @classmethod
    def gdo_local_connector(cls) -> bool:
        # The listener is restricted to loopback in local-only mode.
        return True

    @staticmethod
    def listen_host(host: str) -> str:
        from gdo.core.method.launch import launch

        if not launch.LOCAL_ONLY:
            return host
        try:
            address = ip_address(host)
            if address.is_loopback:
                return str(address)
        except ValueError:
            pass
        return '127.0.0.1'

    def __init__(self):
        super().__init__()
        self._presence_lock = asyncio.Lock()
        self._socket = None
        self._unix_listener = None

    def render_user_connect_help(self) -> str:
        from gdo.net.module_net import module_net
        m = module_net.instance()
        return f"netcat {Application.config('core.domain')} {m.cfg_port()}"

    async def gdo_connect(self) -> bool:
        from gdo.net.module_net import module_net
        m = module_net.instance()
        Logger.debug(f'Waiting for TCP connections on {self.listen_host(m.cfg_host())}:{m.cfg_port()}')
        self._sessions = {}
        try:
            await self.mainloop()
        except OSError as error:
            Logger.warning(f'TCP listener did not start ({type(error).__name__}).')
            self._connected = False
            return False
        self._connected = True
        return True

    async def mainloop(self):
        from gdo.net.module_net import module_net
        m = module_net.instance()
        self._socket = await asyncio.start_server(self._accept_client, self.listen_host(m.cfg_host()), m.cfg_port())
        if path := m.cfg_unix_socket():
            try:
                self._unix_listener = await UnixListener.open(path, self._accept_client)
                Logger.debug(f'Dog Unix socket listening at {path}.')
            except (OSError, ValueError) as error:
                Logger.warning(f'Dog Unix socket unavailable ({error}); TCP remains available.')

    async def gdo_disconnect(self, quit_message):
        for session in list(self._sessions.values()):
            session.writer.close()
        if self._unix_listener:
            await self._unix_listener.close()
            self._unix_listener = None
        if self._socket:
            self._socket.close()
            await self._socket.wait_closed()
            self._socket = None

    async def _accept_client(self, reader, writer):
        # A TCP peer is anonymous until tcpauth succeeds. Do not leave a
        # database user behind merely because somebody opened a socket.
        session = TcpSession(reader, writer, self, GDO_User.ghost())
        self._sessions[id(session)] = session
        asyncio.create_task(session.run())

    async def authenticate_session(self, session: TcpSession, user: GDO_User) -> bool:
        """Turn an anonymous TCP connection into an authenticated user session."""
        async with self._presence_lock:
            if self._sessions.get(id(session)) is not session:
                return False
            return await self._authenticate_locked(session, user)

    async def _authenticate_locked(self, session, user):
        old_user = session.user
        old_uid = old_user.get_id()
        user_uid = user.get_id()
        other = self.session_for_user(user)
        if other is not None and other is not session:
            return False
        if old_uid == user_uid:
            return True

        if old_user.get_name() in self._server._users:
            await self._server.on_user_quit(old_user)
        if user.get_name() not in self._server._users:
            await self._server.on_user_joined(user)

        session.user = user
        session.session = GDO_Session.for_user(user)
        session.channel = self._server.get_or_create_channel(user.get_name(), creator=user)
        await user.authenticate(session.session)
        return True

    def session_for_user(self, user: GDO_User) -> TcpSession | None:
        for session in self._sessions.values():
            if session.user.get_id() == user.get_id():
                return session
        return None

    async def authenticate_user(self, old_user: GDO_User, user: GDO_User, gdo_session: GDO_Session = None) -> bool:
        if gdo_session is not None:
            for session in self._sessions.values():
                if session.session is gdo_session:
                    return await self.authenticate_session(session, user)
            return False
        session = self.session_for_user(old_user)
        return session is not None and await self.authenticate_session(session, user)

    async def close_session(self, session: TcpSession):
        """Remove only the disconnected client, never the shared TCP listener."""
        async with self._presence_lock:
            await self._close_locked(session)

    async def _close_locked(self, session):
        if self._sessions.get(id(session)) is not session:
            return
        del self._sessions[id(session)]
        user = session.user
        if not user.is_ghost() and user.get_name() in self._server._users:
            await self._server.on_user_quit(user)

    def _auth_origin(self, msg):
        origin = getattr(msg, '_tcp_origin', None)
        method = getattr(msg, '_method', None)
        if origin is not None and origin.connector is self and method and method.gdo_trigger() == 'tcpauth':
            return origin
        return None

    async def send_to_user(self, msg: Message, with_events: bool=True, notice: bool=False):
        if session := self._auth_origin(msg) or self.session_for_user(msg._env_user):
            await self._send_message_flow(
                'session', session.send,
                f"#- {msg._env_user.render_name()}{{{self._server.render_name()}}}  {msg._result}",
                status='written')
        else:
            self.message_flow('out', 'session', 'unavailable')

    async def send_to_channel(self, msg: Message, with_events: bool=True):
        channel = msg._env_channel
        chan_name = "#" + channel.get_name() if not channel.get_name().startswith("#") else channel.get_name()
        session = self._auth_origin(msg)
        if session is None:
            user = self._server.get_user_by_name(channel.get_name())
            session = self.session_for_user(user) if user else None
        if session is not None:
            await self._send_message_flow(
                'session', session.send,
                f"{chan_name} {msg._env_user.render_name()}{{{self._server.render_name()}}}  {msg._result}",
                status='written')
        else:
            self.message_flow('out', 'session', 'unavailable')
