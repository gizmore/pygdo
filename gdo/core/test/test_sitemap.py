from unittest import TestCase
from unittest.mock import Mock, patch
from xml.etree.ElementTree import fromstring

from gdo.base.Application import Application
from gdo.base.Exceptions import GDOParamError
from gdo.base.ParseArgs import ParseArgs
from gdo.base.Render import Mode
from gdo.core.GDT_Sitemap import GDT_Sitemap
from gdo.core.method.sitemap import sitemap
from gdo.ui.GDT_Page import GDT_Page


class SitemapTest(TestCase):
    def test_short_xml_route_and_chat_trigger(self):
        args = ParseArgs()
        args.add_path_vars('/sitemap.xml')
        self.assertEqual(('core', 'sitemap', Mode.render_xml), (args.module, args.method, args.get_mode()))
        self.assertEqual('sitemap.overview', sitemap.gdo_trigger())

    def test_xml_is_escaped_and_page_does_not_wrap_it(self):
        url = 'https://example.org/info?a=1&b=2'
        result = GDT_Sitemap([(url, 'Info')])
        body = GDT_Page().result(result).render(Mode.render_xml)
        self.assertIn('&amp;', body)
        root = fromstring(body)
        self.assertEqual(url, root.findtext('{*}url/{*}loc'))
        self.assertIn(f'• Info: {url}', result.render(Mode.render_txt))

    def test_uses_enabled_opt_in_entries_and_homepage_once(self):
        site = Mock()
        site.is_enabled.return_value = True
        site.gdo_sitemap_entries.return_value = (
            ('/website.overview.html', 'Overview'), ('/website.contact.html', 'Contact'),
            ('//elsewhere.example/', 'External'),
        )
        disabled = Mock()
        disabled.is_enabled.return_value = False
        with (
            patch.object(Application, 'LOADER', Mock(enabled=lambda: [site, disabled]), create=True),
            patch.object(Application, 'domain', return_value='example.org'),
            patch.object(Application, 'web_root', return_value='/app/'),
            patch.object(Application, 'main_method_url', return_value='website.overview.html'),
            patch.object(Application, 'get_current_port', return_value=''),
            patch.object(Application, 'is_tls', return_value=False),
            patch.object(Application, 'get_mode', return_value=Mode.render_cli),
            patch.object(Application, 'config', side_effect=lambda key, default='': '1' if key == 'core.force_tls' else default),
        ):
            result = sitemap.public_sitemap()
        self.assertEqual([
            ('https://example.org/app/', 'Home'),
            ('https://example.org/app/website.contact.html', 'Contact'),
        ], result.entries)
        disabled.gdo_sitemap_entries.assert_not_called()

    def test_inventory_filters_by_visibility_connector_and_current_permission(self):
        def candidate(name, *, visible=True, supports=True, allowed=True):
            method = Mock()
            method.gdo_trigger.return_value = f'example.{name}'
            method.get_name.return_value = name
            method.gdo_method_hidden.return_value = not visible
            method.allows_connector.return_value = supports
            method.has_permission.return_value = allowed
            return method

        readable, denied = candidate('read'), candidate('write', allowed=False)
        hidden, other = candidate('ipc', visible=False), candidate('irc', supports=False)
        unresolved = candidate('detail')
        module = Mock(get_name='example')
        module.get_methods.return_value = [readable, denied, hidden, other, unresolved]
        user = Mock()
        with (
            patch.object(Application, 'LOADER', Mock(enabled=lambda: [module]), create=True),
            patch.object(Application, 'get_mode', return_value=Mode.render_html),
        ):
            unresolved.has_permission.side_effect = GDOParamError('id')
            method = sitemap().env_user(user)
            method._env_server = Mock(get_connector=lambda: Mock(get_name=lambda: 'web'))
            self.assertEqual({'example': ['example.read']}, method.method_inventory())
        readable.has_permission.assert_called_once_with(user, False)
        hidden.has_permission.assert_not_called()
        other.has_permission.assert_not_called()
        for item in module.get_methods.return_value:
            item.gdo_execute.assert_not_called()
