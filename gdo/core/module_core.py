import gc
import types
from datetime import datetime

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.GDO_Module import GDO_Module
from gdo.base.GDT import GDT
from gdo.base.GDO import GDO
from gdo.base.Util import Files
from gdo.core import GDO_MethodValServerBlob
from gdo.core.Connector import Connector
from gdo.core.GDO_Channel import GDO_Channel
from gdo.core.GDO_Cronjob import GDO_Cronjob
from gdo.core.GDO_Event import GDO_Event
from gdo.core.GDO_File import GDO_File
from gdo.core.GDO_Method import GDO_Method
from gdo.core.GDO_MethodValChannel import GDO_MethodValChannel
from gdo.core.GDO_MethodValChannelBlob import GDO_MethodValChannelBlob
from gdo.core.GDO_MethodValServer import GDO_MethodValServer
from gdo.core.GDO_MethodValServerBlob import GDO_MethodValServerBlob
from gdo.core.GDO_MethodValUser import GDO_MethodValUser
from gdo.core.GDO_MethodValUserBlob import GDO_MethodValUserBlob
from gdo.core.GDO_Permission import GDO_Permission
from gdo.core.GDO_Server import GDO_Server
from gdo.core.GDO_Session import GDO_Session
from gdo.core.GDO_User import GDO_User
from gdo.core.GDO_UserPermission import GDO_UserPermission
from gdo.core.GDO_UserSetting import GDO_UserSetting
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Enum import GDT_Enum
from gdo.core.GDT_Template import Templite
from gdo.core.GDT_TemplateHTML import GDT_TemplateHTML
from gdo.core.GDT_UInt import GDT_UInt
from gdo.core.GDT_User import GDT_User
from gdo.core.InstallCore import InstallCore
from gdo.core.WebAlerts import WebAlerts
from gdo.core.connector.Bash import Bash
from gdo.core.connector.Web import Web
from gdo.date.Time import Time
from gdo.date.GDT_DateTime import GDT_DateTime
from gdo.date.GDT_Duration import GDT_Duration
from gdo.date.GDT_Timestamp import GDT_Timestamp
import msgspec.json

from gdo.language.GDO_Language import GDO_Language
from gdo.ui.GDT_Link import GDT_Link
from gdo.ui.GDT_Score import GDT_Score


class module_core(GDO_Module):

    def __init__(self):
        super().__init__()
        self._priority = 1

    def gdo_init_gdts(self):
        Connector.register(Bash)
        Connector.register(Web, False)

    def gdo_init(self):
        Files.create_dir(self.assets_path())

    def gdo_subscribe_events(self):
        self.subscribe('clear_cache', self.on_cc)
        self.subscribe('web_heartbeat', WebAlerts.on_web_heartbeat)

    async def on_cc(self):
        if hasattr(GDO_User, 'SYSTEM'):
            delattr(GDO_User, 'SYSTEM')
        Templite.cache = {}
        GDT_TemplateHTML.CACHE = {}
        self.clear_all_lru_caches()

    def clear_all_lru_caches(self):
        for obj in gc.get_objects():
            if isinstance(obj, types.FunctionType):
                if hasattr(obj, 'cache_clear'):
                    obj.cache_clear()

    def gdo_dependencies(self) -> list:
        return [
            'base',
            'date',
            'file',
            'form',
            'language',
            'mail',
            'message',
            'net',
            'table',
            'ui',
            'user',
        ]

    def gdo_module_config(self) -> list[GDT]:
        return [
            GDT_Bool('guest_system').initial('1'),
            GDT_Bool('send_403_mails').initial('1'),
            GDT_Bool('send_404_mails').initial('1'),
            GDT_Bool('allow_gdo_assets').initial('0'),
            GDT_Bool('owner_repl_allmighty').not_null().initial('0'),
            GDT_UInt('launch_level').pattern(r'^[0-3]$').max(3).not_null().initial('3').tooltip('tt_launch_level'),
            GDT_Duration('web_heartbeat_interval').not_null().min(1).max(30).initial('15s'),
            GDT_Enum('ipc_dog_mode').choices({
                'redis': 'Redis queue',
                'signal': 'Unix signal',
            }).not_null().initial('redis'),
            GDT_UInt('av').initial('1').label('asset_version'),
            GDT_Timestamp('last_cron').initial(Time.get_date()),
        ]

    def gdo_user_config(self) -> list[GDT]:
        return [
            GDT_DateTime("created"),
            GDT_User("creator"),
            GDT_DateTime("deleted"),
            GDT_User("deletor"),
            GDT_Score('score').initial('0'),
        ]

    def gdo_admin_links(self) -> list[GDT_Link]:
        return [
            GDT_Link().href(self.href('clear_cache')).text('mt_core_clear_cache'),
            GDT_Link().href(self.href('web_cron')).text('mt_core_web_cron'),
        ]

    def gdo_user_settings(self) -> list[GDT]:
        return [
            GDT_Bool('notice_enabled').initial('1').not_null().hidden(),
        ]

    def cfg_guest_system(self) -> bool:
        return self.get_config_value('guest_system')

    def cfg_403_mails(self) -> bool:
        return self.get_config_value('send_403_mails')

    def cfg_404_mails(self) -> bool:
        return self.get_config_value('send_404_mails')

    def cfg_allow_gdo_assets(self) -> bool:
        return self.get_config_value('allow_gdo_assets')

    def cfg_ipc_dog_mode(self) -> str:
        return self.get_config_val('ipc_dog_mode')

    def cfg_last_cron(self) -> datetime:
        return self.get_config_value('last_cron')

    def cfg_asset_version(self) -> str:
        return self.get_config_val('av')

    def gdo_classes(self) -> list[type[GDO]]:
        return [
            GDO_Language,
            GDO_Server,
            GDO_Channel,
            GDO_User,
            GDO_Permission,
            GDO_UserPermission,
            GDO_Session,
            GDO_UserSetting,
            GDO_Cronjob,
            GDO_File,
            GDO_Method,
            GDO_MethodValChannel,
            GDO_MethodValChannelBlob,
            GDO_MethodValServer,
            GDO_MethodValServerBlob,
            GDO_MethodValUser,
            GDO_MethodValUserBlob,
            GDO_Event,
        ]

    async def gdo_install(self):
        # Servers reference language.iso. Seed languages before creating the
        # default Bash/Web servers so a fresh install satisfies that FK.
        from gdo.language.InstallLanguage import InstallLanguage
        InstallLanguage.now()
        InstallCore.now()

    def gdo_load_scripts(self, page):
        self.add_js('js/sprintf.js')
        self.add_js('js/pygdo.js')
        self.add_js('js/pygdo-heartbeat.js')
        self.add_css('css/pygdo.css')
        self.add_css('css/pygdo-colors.css')

    def gdo_init_sidebar(self, page: 'GDT_Page'):
        self.add_js_inline("window.gdo.config = " + msgspec.json.encode(self.get_core_js()).decode() + ";")

    def get_core_js(self):
        user = GDO_User.current()
        return {
            'user': user.render_json(),
            'webroot': str(Application.config('core.web_root')),
            'webHeartbeat': self.href('web_heartbeat', format='json'),
            'webHeartbeatMs': round(self.get_config_value('web_heartbeat_interval') * 1000),
            'webAlerts': Cache.RCACHE is not None and user.is_member() and user.is_authenticated(),
            'webSessionAlerts': Cache.RCACHE is not None and Application.has_session()
                                and Application.get_session() is not None
                                and Application.get_session().is_persisted(),
        }
