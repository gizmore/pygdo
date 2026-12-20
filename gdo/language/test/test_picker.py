import unittest
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.language.GDT_LanguagePicker import GDT_LanguagePicker, supported_languages
from gdo.language.method.choose import choose, destination
from gdo.language.module_language import module_language


class PickerTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_html)
        self.user = Mock()
        self.headers = {}
        for p in (patch.object(Application, 'IS_HTTP', True),
                  patch.object(Application, 'get_request_method', return_value='POST'),
                  patch.object(Application, 'header', side_effect=self.headers.__setitem__),
                  patch('gdo.language.method.choose.supported_languages', return_value={'de': 'Deutsch'}),
                  patch('gdo.language.method.choose.GDT_CSRF.validate', return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def post(self, iso='de'):
        method = choose()
        method._env_user = self.user
        method._raw_args.add_post_vars({'iso': [iso], 'back': ['/shop.html?a=1&_lang=en&a=2']})
        return method.gdo_execute().status

    def test_member(self):
        self.assertEqual('303 See Other', self.post())
        self.user.save_setting.assert_called_once_with('language', 'de')
        self.assertEqual('/shop.html?a=1&a=2&_lang=de', self.headers['Location'])
        self.assertNotIn('Set-Cookie', self.headers)

    def test_guest(self):
        self.user.is_authenticated.return_value = False
        self.assertEqual('303 See Other', self.post())
        self.assertIn('gdo_language=de;', self.headers['Set-Cookie'])
        self.user.save_setting.assert_not_called()
        with patch.object(Application, 'get_cookie', return_value='de'), \
                patch('gdo.language.module_language.supported_languages', return_value={'de': 'Deutsch'}), \
                patch.object(Application, 'set_lang_iso') as set_lang:
            module_language.restore_language(self.user)
            set_lang.assert_called_once_with('de')

    def test_reject(self):
        self.assertEqual('400 Bad Request', self.post('xx'))
        with patch('gdo.language.method.choose.GDT_CSRF.validate', return_value=False):
            self.assertEqual('403 Forbidden', self.post())
        with patch.object(Application, 'get_request_method', return_value='GET'):
            self.assertEqual('405 Method Not Allowed', self.post())
        self.user.save_setting.assert_not_called()
        self.assertFalse(self.headers)

    def test_local_only(self):
        for back in ('//outside', '/\\outside', 'https://outside', '/foo\r\nX: bad'):
            self.assertEqual('/?_lang=de', destination(back, 'de'))

    def test_picker(self):
        with patch('gdo.language.GDT_LanguagePicker.GDO_Language.table') as table, \
                patch('gdo.language.GDT_LanguagePicker.Trans.CACHE', {'de': {}, 'en': {}}), \
                patch.object(Application, 'current_href', return_value='/a?x="'), \
                patch.object(Application, 'get_lang_iso', return_value='de'), \
                patch('gdo.language.GDT_LanguagePicker.GDT_CSRF.render_form', return_value=''):
            rows = [Mock() for _ in range(3)]
            for row, iso in zip(rows, ['de', 'en', 'xx']):
                row.get_id.return_value = iso
                row.gdo_val.return_value = iso
            table.return_value.all_cached.return_value = rows
            html = GDT_LanguagePicker().render_html()
            table.return_value.all_cached.assert_called_once_with('lang_supported')
            self.assertIn(' selected>de', html)
            self.assertNotIn('value="xx"', html)
            self.assertIn('&quot;', html)
            self.assertIn('type="submit"', html)
            self.assertNotIn('onchange', html)
