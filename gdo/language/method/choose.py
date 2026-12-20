from urllib.parse import parse_qsl, urlencode, urlsplit

from gdo.base.Application import Application
from gdo.base.GDT_RawResponse import GDT_RawResponse
from gdo.base.Method import Method
from gdo.core.GDT_String import GDT_String
from gdo.form.GDT_CSRF import GDT_CSRF
from gdo.language.GDT_LanguagePicker import supported_languages


def destination(back, iso):
    # Only redirect to a local path. Preserve filters, including repeated keys.
    if (not back or not back.startswith('/') or back.startswith('//') or '\\' in back
            or not back.isascii() or any(ord(c) < 32 or ord(c) == 127 for c in back)):
        back = '/'
    url = urlsplit(back)
    query = [(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True) if k != '_lang']
    query.append(('_lang', iso))
    return url.path + '?' + urlencode(query)


class choose(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_parameters(self):
        return [GDT_String('iso').maxlen(2), GDT_String('back').maxlen(4096), GDT_String('csrf')]

    def gdo_execute(self):
        if not Application.IS_HTTP or Application.get_request_method() != 'POST':
            return GDT_RawResponse(b'', 'text/plain', '405 Method Not Allowed')
        if not GDT_CSRF().validate(self.param_val('csrf', False)):
            return GDT_RawResponse(b'', 'text/plain', '403 Forbidden')
        iso = self.param_val('iso', False)
        if iso not in supported_languages():
            return GDT_RawResponse(b'', 'text/plain', '400 Bad Request')
        if self._env_user.is_authenticated():
            self._env_user.save_setting('language', iso)
        else:
            secure = '; Secure' if Application.is_tls() else ''
            Application.header('Set-Cookie', f'gdo_language={iso}; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly{secure}')
        Application.header('Cache-Control', 'private, no-store')
        Application.header('Location', destination(self.param_val('back', False), iso))
        return GDT_RawResponse(b'', 'text/plain', '303 See Other')
