from gdo.base.Render import Mode, Render
from gdo.base.Trans import t
from gdo.core.Connector import Connector
from gdo.core.GDO_Channel import GDO_Channel
from gdo.core.GDO_Server import GDO_Server
from gdo.core.WebAlerts import WebSessionChannel


class Web(Connector):

    PUBLIC_NAME: str = 'public'
    PUBLIC: GDO_Channel = None

    @classmethod
    def gdo_launch_level(cls) -> int:
        return 3

    def render_user_connect_help(self) -> str:
        return t('help_web_connector')

    def render_user_command_help(self) -> str:
        return ''

    def get_render_mode(self) -> Mode:
        return Mode.render_html

    @classmethod
    def get_server(cls) -> GDO_Server:
        return GDO_Server.get_by_connector('web')

    @classmethod
    def get_public_channel(cls) -> GDO_Channel:
        if not cls.PUBLIC:
            cls.PUBLIC = cls.get_server().get_or_create_channel(cls.PUBLIC_NAME)
        return cls.PUBLIC

    async def gdo_connect(self) -> bool:
        self._connected = True
        return True

    @staticmethod
    def get_session_channel(session):
        return WebSessionChannel.for_session(session)

    async def send_to_channel(self, msg, with_events=True):
        channel = msg._env_channel
        if not isinstance(channel, WebSessionChannel):
            return await super().send_to_channel(msg, with_events)
        # Private browser messages must not enter the public msg_sent event stream.
        text = msg._result if msg._result_mode == Mode.render_txt else Render.convert_text(
            msg._result, msg._result_mode, Mode.render_txt)
        return channel.send(text)

    async def gdo_send_to_user(self, msg, notice: bool = False):
        from gdo.core.WebAlerts import WebAlerts

        text = Render.convert_text(msg._result, msg._result_mode, Mode.render_txt)
        WebAlerts.send(msg._env_user, text)
