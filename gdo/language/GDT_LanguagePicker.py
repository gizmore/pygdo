from html import escape

from gdo.base.Application import Application
from gdo.base.GDT import GDT
from gdo.base.Render import Mode
from gdo.base.Trans import Trans, t
from gdo.base.util.href import href
from gdo.form.GDT_CSRF import GDT_CSRF
from gdo.language.GDO_Language import GDO_Language
from gdo.ui.WithIcon import WithIcon


def supported_languages():
    return {row.get_id(): row.gdo_val('lang_native') or row.get_id()
            for row in GDO_Language.table().all_cached('lang_supported')
            if row.get_id() in Trans.CACHE}


class GDT_LanguagePicker(GDT):
    def render_html(self):
        languages = supported_languages()
        if len(languages) < 2:
            return ''
        active = Application.get_lang_iso()
        label = escape(t('language'))
        icon = WithIcon.display_icon('language', Mode.render_html, 'language')
        action = escape(href('language', 'choose'))
        back = escape(Application.current_href())
        options = []
        for iso, name in languages.items():
            selected = ' selected' if iso == active else ''
            code = escape(iso)
            options.append(f'<option value="{code}" lang="{code}" dir="auto"{selected}>{escape(name)}</option>')
        return (f'<form class="gdo-language-picker" method="post" action="{action}">'
                f'{GDT_CSRF().render_form()}<input type="hidden" name="back" value="{back}">'
                f'<label title="{label}"><span aria-hidden="true">{icon}</span>'
                f'<select name="iso" aria-label="{label}">{"".join(options)}</select></label>'
                f'<button type="submit" aria-label="{label}: OK">OK</button></form>')
