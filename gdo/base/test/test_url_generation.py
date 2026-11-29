import unittest
from unittest.mock import patch

from gdo.base.Application import Application
from gdo.base.Trans import Trans
from gdo.base.util.href import href, url
from gdo.net.GDT_Url import GDT_Url


class UrlGenerationTest(unittest.TestCase):
    def test_generated_urls_and_return_fields_share_port_handling(self):
        for scheme, port, suffix in (
            ('http', '80', ''), ('http', '443', ''),
            ('https', '80', ''), ('https', '443', ''),
            ('http', '8080', ':8080'), ('https', '8443', ':8443'),
        ):
            with self.subTest(scheme=scheme, port=port):
                config = {
                    'core.domain': 'example.org',
                    'core.web_root': '/shop-site/',
                    'core.port': port if scheme == 'http' else '80',
                    'core.tls_port': port if scheme == 'https' else '443',
                }
                with patch.object(Application, 'PROTOCOL', scheme), \
                        patch.object(Application, 'config', side_effect=config.get), Trans('en'):
                    origin = f'{scheme}://example.org{suffix}'
                    path = '/shop-site/shop.cart.html?_lang=en'
                    self.assertEqual('/shop.cart.html?_lang=en', href('shop', 'cart'))
                    self.assertEqual(origin + path, url('shop', 'cart'))
                    self.assertEqual(origin + path, GDT_Url('_back_to').internal().val(path).get_val())

    def test_explicit_absolute_url_is_unchanged(self):
        target = 'https://example.org:80/shop.cart.html?_lang=en'
        self.assertEqual(target, GDT_Url('_back_to').val(target).get_val())
