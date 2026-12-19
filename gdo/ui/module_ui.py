import os
from pathlib import Path
import sys

from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.core.LocalKeys import DEFAULT_CONFIG, listen
from gdo.base.GDO_Module import GDO_Module
from gdo.ui.GDT_Font import GDT_Font
from gdo.ui.IconProvider import IconProvider
from gdo.ui.IconUTF8 import IconUTF8
from gdo.base.GDO import GDO


from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from gdo.ui.GDT_Page import GDT_Page


class module_ui(GDO_Module):

    def __init__(self):
        super().__init__()
        self._priority = 8

    def gdo_classes(self) -> list[type[GDO]]:
        return []

    def gdo_init(self):
        IconProvider.register(IconUTF8)
        GDT_Font.register('Arial', self.file_path('font/Arial.ttf'))

    def gdo_subscribe_events(self):
        Application.EVENTS.subscribe_once('bot_joined_server', self.start_hotkeys)

    async def start_hotkeys(self, _user):
        if not sys.platform.startswith('linux') or not Application.IS_DOG:
            return
        if Path(Application.CONFIG_PATH).resolve() != Path(Application.file_path(DEFAULT_CONFIG)).resolve():
            return  # Alternate instances must not receive the default desktop shortcuts.
        from gdo.core.method.launch import launch
        try:
            if Path(launch.lock_path()).read_text(encoding='ascii').strip() != str(os.getpid()):
                return
            from gdo.base.ModuleLoader import ModuleLoader
            keys = set()
            for module in ModuleLoader.instance().enabled():
                if provider := getattr(module, 'gdo_hotkeys', None):
                    keys.update(provider())
            if not keys:
                return
            allowed = self._hotkey_users()
            self._fast_hotkeys = await listen(Application.file_path('bin/pygdo.py'), allowed,
                                              keys, Application.EVENTS.publish)
            await Application.EVENTS.publish('desktop_hotkeys_ready')
        except (OSError, ValueError) as error:
            Logger.warning(f'Desktop hotkeys unavailable: {error}')

    @staticmethod
    def _hotkey_users():
        import pwd
        from gdo.base.ModuleLoader import ModuleLoader
        from gdo.core.connector.Bash import Bash

        allowed = {os.geteuid()}
        audio = ModuleLoader.instance().get_module('audio')
        session_user = audio and audio.get_config_val('audio_output_session_user')
        if session_user:
            try:
                account = pwd.getpwnam(session_user)
            except KeyError:
                return allowed
            server = Bash.get_server()
            origin = server.get_user_by_name(session_user) if server else None
            if origin and origin.get_effective_user().has_permission('owner'):
                allowed.add(account.pw_uid)
        return allowed

    def gdo_load_scripts(self, page: 'GDT_Page'):
        self.add_js('js/pygdo-ui.js')
        self.add_css('css/pygdo-ui.css')
