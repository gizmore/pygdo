import unittest
import tempfile
from types import SimpleNamespace
from pathlib import Path
from gdotest.TestUtil import GDOTestCase
from unittest.mock import AsyncMock, patch

from gdo.base.Application import Application
from gdo.base.method.file_server import MarkdownMetadata, file_server
from gdo.file.GDT_FileOut import GDT_FileOut
from gdo.message.GDT_HTML import GDT_HTML


class FileServerTest(GDOTestCase):

    DIRS = {
        'files': 'files/',
        'assets': 'assets/',
        'temp': 'temp/',
        'cache': 'temp/cache/',
        'logs': 'protected/logs/',
        'config': 'protected/',
    }

    def setUp(self):
        file_server.is_forbidden.cache_clear()
        self.addCleanup(file_server.is_forbidden.cache_clear)

    def test_markdown_metadata_uses_first_elements_and_ignores_scripts(self):
        metadata = MarkdownMetadata()
        metadata.feed('<script><h1>ignored</h1></script><h2>First <em>heading</em></h2>'
                      '<h1>Second</h1><p>First <a href="#">paragraph</a>.</p><p>Second.</p>')
        self.assertEqual('First heading', metadata.title)
        self.assertEqual('First paragraph.', metadata.description)

    def test_markdown_metadata_handles_missing_fields(self):
        metadata = MarkdownMetadata()
        metadata.feed('<pre>Only code</pre>')
        self.assertIsNone(metadata.title)
        self.assertIsNone(metadata.description)

    def test_markdown_tables_render_as_html(self):
        from gdo.markdown.MDConvert import MDConvert
        source = '| App | Role |\n| --- | --- |\n| admin | Administration |\n'
        rendered = MDConvert(source).to_html(source)
        self.assertIn('<table>', rendered)
        self.assertIn('<th>App</th>', rendered)
        self.assertIn('<td>Administration</td>', rendered)

    def test_public_markdown_uses_link_preview_api(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'README.md'
            source.write_text('# A title\n\nA paragraph.', encoding='utf-8')
            method = file_server.__new__(file_server)
            storage = SimpleNamespace(meta_inline='')
            with patch.object(method, 'get_seo_file', return_value=None), \
                    patch.object(method, 'get_url', return_value='README.md'), \
                    patch.object(method, 'get_path', return_value=str(source)), \
                    patch.object(method, 'param_val', return_value='1'), \
                    patch.object(file_server, 'is_forbidden', return_value=False), \
                    patch.object(Application, 'file_path', return_value=directory), \
                    patch.object(Application, 'STORAGE', storage), \
                    patch('gdo.base.method.file_server.module_enabled', return_value=True), \
                    patch.object(Application, 'header'), \
                    patch('gdo.link_preview.MarkdownPreview.MarkdownPreview.for_html',
                          return_value='https://example.test/image.png') as preview:
                result = method.gdo_execute()
            self.assertIsInstance(result, GDT_HTML)
            self.assertIn('<meta property="og:image" content="https://example.test/image.png">', storage.meta_inline)
            preview.assert_called_once()

    def test_token_routed_markdown_does_not_generate_public_image(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'README.md'
            source.write_text('# Private\n\nSecret text.', encoding='utf-8')
            method = file_server.__new__(file_server)
            method._explicitly_allowed = True
            with patch.object(method, 'get_seo_file', return_value=object()), \
                    patch.object(method, 'get_url', return_value='README.md'), \
                    patch.object(method, 'get_path', return_value=str(source)), \
                    patch.object(method, 'param_val', return_value='1'), \
                    patch.object(Application, 'file_path', return_value=directory), \
                    patch('gdo.base.method.file_server.module_enabled', return_value=True), \
                    patch.object(Application, 'header'), \
                    patch('gdo.link_preview.MarkdownPreview.MarkdownPreview.for_html') as preview:
                result = method.gdo_execute()
            self.assertIsInstance(result, GDT_HTML)
            preview.assert_not_called()

    @patch('gdo.base.method.file_server.module_config_value', return_value=False)
    @patch.object(Application, 'config', return_value=DIRS)
    def test_forbids_private_and_traversal_paths(self, _config, _module_config):
        for url in (
            'files/gdo_file/1',
            'protected/config.toml',
            'protected/logs/debug.log',
            'temp/cache/session',
            '../protected/config.toml',
            '%2e%2e/protected/config.toml',
            'files\\gdo_file\\1',
            'gdo/example/settings.toml',
            'gdo/example/SETTINGS.TOML',
            'gdo/example/settings%2Etoml',
            'gdo/example/secret_key',
            'gdo/example/Secret_key',
            'gdo/example/%73ecret/image.png',
        ):
            with self.subTest(url=url):
                self.assertTrue(file_server.is_forbidden(url))

    @patch('gdo.base.method.file_server.module_config_value', return_value=False)
    @patch.object(Application, 'config', return_value=DIRS)
    def test_allows_non_sensitive_file(self, _config, _module_config):
        self.assertFalse(file_server.is_forbidden('gdo/example/image.png'))

    def test_secret_path_cannot_bypass_through_explicit_or_seo_route(self):
        method = file_server.__new__(file_server)
        method._explicitly_allowed = True
        with patch.object(method, 'get_url', return_value='public/%73ecret/image.png'), \
             patch.object(method, 'get_seo_file') as seo, \
             patch.object(method, 'err', return_value='forbidden'), \
             patch.object(Application, 'status') as status:
            self.assertEqual('forbidden', method.gdo_execute())
        status.assert_called_once_with('403 Forbidden')
        seo.assert_not_called()

    def test_markdown_preview_is_optional(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'README.md'
            path.write_text('# Hello *there* & friends\n\n**World** "test" & more', encoding='utf-8')
            method = file_server.__new__(file_server)
            with patch.object(method, 'get_seo_file', return_value=None), \
                 patch.object(method, 'get_url', return_value='README.md'), \
                 patch.object(method, 'get_path', return_value=str(path)), \
                 patch.object(method, 'param_val', return_value='1'), \
                 patch.object(file_server, 'is_forbidden', return_value=False), \
                 patch('gdo.base.method.file_server.module_enabled', side_effect=lambda name: name == 'markdown'), \
                 patch.object(Application, 'header'):
                result = method.gdo_execute()
            self.assertIsInstance(result, GDT_HTML)
            self.assertIn('<article class="gdo-markdown">', result.render_html())
            self.assertIn('<h1>Hello <em>there</em> &amp; friends</h1>', result.render_html())
            self.assertIn('<strong>World</strong>', result.render_html())
            self.assertEqual('Hello there &amp; friends', method.gdo_render_title())
            self.assertEqual('World &quot;test&quot; &amp; more', method.gdo_render_descr())

            with patch.object(method, 'get_seo_file', return_value=None), \
                 patch.object(method, 'get_url', return_value='README.md'), \
                 patch.object(method, 'get_path', return_value=str(path)), \
                 patch.object(method, 'param_val', return_value='1'), \
                 patch.object(file_server, 'is_forbidden', return_value=False), \
                 patch.object(file_server, 'check_etag', return_value=False), \
                 patch('gdo.base.method.file_server.module_enabled', return_value=False), \
                 patch.object(Application, 'header'):
                self.assertIsInstance(method.gdo_execute(), GDT_FileOut)

    def test_video_byte_ranges(self):
        data = b'0123456789'
        config = Application.config
        cases = [
            ('GET', 'bytes=2-6', None, '206', 'bytes 2-6/10', '5', b'23456'),
            ('GET', 'bytes=7-', None, '206', 'bytes 7-9/10', '3', b'789'),
            ('GET', 'bytes=-2', None, '206', 'bytes 8-9/10', '2', b'89'),
            ('GET', 'bytes=8-99', None, '206', 'bytes 8-9/10', '2', b'89'),
            ('GET', 'bytes=10-', None, '416', 'bytes */10', '0', b''),
            ('GET', 'bytes=-0', None, '416', 'bytes */10', '0', b''),
            ('GET', 'bytes=1-0', None, '200', None, '10', data),
            ('GET', 'bytes=1-2,4-5', None, '200', None, '10', data),
            ('GET', None, None, '200', None, '10', data),
            ('GET', 'bytes=0-1', '"current"', '206', 'bytes 0-1/10', '2', b'01'),
            ('GET', 'bytes=0-1', 'W/"current"', '200', None, '10', data),
            ('GET', 'bytes=0-1', '"old"', '200', None, '10', data),
            ('GET', 'bytes=0-1', 'Mon, 30 Nov 2026 00:00:00 GMT', '200', None, '10', data),
            ('HEAD', 'bytes=2-6', None, '200', None, '10', b''),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'movie.mp4'
            path.write_bytes(data)
            method = file_server.__new__(file_server)
            for asgi in (False, True):
                for request, requested, if_range, status, content_range, length, body in cases:
                    with self.subTest(asgi=asgi, request=request, requested=requested, if_range=if_range):
                        headers = {'Etag': '"current"'}
                        in_headers = ({'Range': requested, 'If-Range': if_range} if asgi else
                                      {'HTTP_Range': requested, 'HTTP_If_Range': if_range})
                        with patch.object(method, 'get_url', return_value='movie.mp4'), \
                             patch.object(method, 'get_path', return_value=str(path)), \
                             patch.object(method, 'get_seo_file', return_value=None), \
                             patch.object(method, 'param_val', return_value='0'), \
                             patch.object(file_server, 'is_forbidden', return_value=False), \
                             patch.object(file_server, 'check_etag', return_value=False), \
                             patch('gdo.base.method.file_server.Files.mime', return_value='video/mp4'), \
                             patch.object(Application, 'ASGI', asgi), \
                             patch.object(Application, 'get_request_method', return_value=request), \
                             patch.object(Application, 'get_client_header', side_effect=in_headers.get), \
                             patch.object(Application, 'get_header', side_effect=headers.get), \
                             patch.object(Application, 'header', side_effect=headers.__setitem__), \
                             patch.object(Application, 'config', side_effect=lambda key, *args: '2' if key == 'file.block_size' else config(key, *args)), \
                             patch.object(Application, 'status') as set_status:
                            result = method.gdo_execute()
                            if isinstance(result, GDT_FileOut):
                                chunks = list(result)
                                self.assertTrue(all(len(chunk) <= 2 for chunk in chunks))
                                actual = b''.join(chunks)
                            else:
                                actual = result.prepare()
                            self.assertEqual(status, set_status.call_args.args[0][:3] if set_status.called else '200')
                        self.assertEqual(content_range, headers.get('Content-Range'))
                        self.assertEqual(length, headers['Content-Length'])
                        self.assertEqual('bytes', headers['Accept-Ranges'])
                        self.assertEqual(body, actual)

    async def test_asgi_ends_head_response_and_closes_interrupted_file(self):
        from index_asgi import send_file

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'movie.mp4'
            path.write_bytes(b'123')
            with patch.object(Application, 'get_status_code', return_value=200), \
                 patch.object(Application, 'get_headers_asgi', return_value=[(b'content-length', b'3')]):
                send = AsyncMock()
                await send_file(GDT_FileOut().path(str(path), length=0), send)
                self.assertEqual({'type': 'http.response.body', 'body': b''}, send.await_args.args[0])
                stream = GDT_FileOut().path(str(path))
                with self.assertRaises(OSError):
                    await send_file(stream, AsyncMock(side_effect=[None, OSError('disconnected')]))
                self.assertIsNone(stream._handle)
                self.assertEqual([], list(stream))


if __name__ == '__main__':
    unittest.main()
