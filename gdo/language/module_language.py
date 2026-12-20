from gdo.base.Application import Application
from gdo.base.GDO_Module import GDO_Module
from gdo.base.GDT import GDT
from gdo.core.GDO_User import GDO_User
from gdo.language.GDO_I18n import GDO_I18n
from gdo.language.GDO_Language import GDO_Language
from gdo.language.GDO_LangText import GDO_LangText
from gdo.language.GDT_Language import GDT_Language
from gdo.language.GDT_LanguagePicker import GDT_LanguagePicker, supported_languages
from gdo.language.InstallLanguage import InstallLanguage


class module_language(GDO_Module):

    def __init__(self):
        super().__init__()
        self._priority = 2

    def gdo_classes(self):
        return [GDO_LangText, GDO_I18n]

    def gdo_friendencies(self):
        return ['translate']

    def gdo_subscribe_events(self):
        Application.EVENTS.subscribe('user_request', self.restore_language)

    @staticmethod
    def restore_language(user):
        if not user.is_authenticated():
            iso = Application.get_cookie('gdo_language')
            if iso and iso in supported_languages():
                Application.set_lang_iso(iso)

    def gdo_init_sidebar(self, page):
        page._title_bar.add_field(GDT_LanguagePicker())

    def gdo_load_scripts(self, page):
        self.add_css('css/language-picker.css')

    async def gdo_install(self):
        InstallLanguage.now()

    def gdo_user_settings(self) -> list[GDT]:
        return [
            GDT_Language('language').not_null().initial('en').tooltip('tt_core_language'),
        ]

    def get_language(self, user: GDO_User) -> GDO_Language:
        return user.get_setting_value('language')

    def get_language_iso(self, user: GDO_User) -> str:
        return user.get_setting_val('language')
