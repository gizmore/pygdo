import asyncio
import unittest
from io import BytesIO
from unittest.mock import Mock, patch

import index_wsgi
from gdo.base.Application import Application
from gdo.base.GDT_RawResponse import GDT_RawResponse


class WSGILoopTest(unittest.TestCase):
    def test_post_form_encoding(self):
        for body, expected_status in ((b'name=\xff', '409 Conflict'),
                                      (b'name=%FF', '409 Conflict'),
                                      (b'name=Gr%C3%BC%C3%9Fe', '200 OK')):
            with self.subTest(body=body):
                environ = {'QUERY_STRING': '', 'REQUEST_METHOD': 'POST',
                           'CONTENT_LENGTH': str(len(body)), 'wsgi.input': BytesIO(body)}
                start_response = Mock()
                with patch.object(index_wsgi, 'FRESH', False), \
                     patch.object(index_wsgi, 'Application'), \
                     patch.object(index_wsgi, 'set_request_user'), \
                     patch.object(index_wsgi, 'Cache'), \
                     patch.object(index_wsgi, 'Files'), \
                     patch.object(index_wsgi, 'GDO_SeoFile'), \
                     patch.object(index_wsgi, 'GDO_Session'), \
                     patch.object(index_wsgi, 'Logger') as logger, \
                     patch.object(index_wsgi, 'ParseArgs') as parse_args, \
                     patch.object(index_wsgi, 't', return_value='Invalid UTF-8') as translate:
                    index_wsgi.Application.main_method_url.return_value = 'core.welcome.html'
                    index_wsgi.Application.get_status.return_value = '200 OK'
                    index_wsgi.GDO_SeoFile.get_by_url.return_value = None
                    index_wsgi.Files.is_file.return_value = False
                    index_wsgi.Files.is_dir.return_value = False
                    args = parse_args.return_value
                    method = args.get_method.return_value.env_user.return_value.env_session.return_value.env_server.return_value
                    method.gdo_raw_post_limit.return_value = None
                    method.execute.return_value = GDT_RawResponse(b'OK', 'text/plain')

                    response = b''.join(index_wsgi.pygdo_application(environ, start_response))

                    self.assertEqual(expected_status, start_response.call_args.args[0])
                    logger.exception.assert_not_called()
                    if expected_status == '409 Conflict':
                        self.assertEqual(b'Invalid UTF-8', response)
                        translate.assert_called_once_with('err_post_encoding')
                        method.execute.assert_not_called()
                        args.add_post_vars.assert_not_called()
                    else:
                        self.assertEqual(b'OK', response)
                        args.add_post_vars.assert_called_once_with({'name': ['Grüße']})
                        method.execute.assert_called_once()

    def test_multipart_detection_handles_missing_content_type(self):
        self.assertFalse(index_wsgi.is_multipart_post({'REQUEST_METHOD': 'POST'}))
        self.assertFalse(index_wsgi.is_multipart_post({
            'REQUEST_METHOD': 'POST', 'CONTENT_TYPE': 'application/x-www-form-urlencoded'}))
        self.assertTrue(index_wsgi.is_multipart_post({
            'REQUEST_METHOD': 'POST', 'CONTENT_TYPE': 'multipart/form-data; boundary=test'}))
        self.assertFalse(index_wsgi.is_multipart_post({
            'REQUEST_METHOD': 'GET', 'CONTENT_TYPE': 'multipart/form-data; boundary=test'}))

    def test_interleaved_requests_keep_independent_loops(self):
        async def answer():
            return b'ok'

        def response(environ, start_response):
            yield b'start'
            yield index_wsgi.aiorun(answer())

        with patch.object(index_wsgi, 'pygdo_application', response):
            first = index_wsgi.application({}, None)
            second = index_wsgi.application({}, None)
            try:
                self.assertEqual(b'start', next(first))
                self.assertEqual(b'start', next(second))
                self.assertEqual(b'ok', next(second))
                self.assertEqual([], list(second))
                self.assertEqual(b'ok', next(first))
                self.assertEqual([], list(first))
            finally:
                first.close()
                second.close()

    def test_early_close_cleans_up_without_leaking_context(self):
        loops = []

        def response(environ, start_response):
            loops.append(Application.REQUEST_LOOP.get())
            yield b'start'

        with patch.object(index_wsgi, 'pygdo_application', response):
            result = index_wsgi.application({}, None)
            self.assertEqual(b'start', next(result))
            self.assertIsNone(Application.REQUEST_LOOP.get())
            self.assertFalse(loops[0].is_closed())
            result.close()
            self.assertTrue(loops[0].is_closed())
            self.assertIsNone(Application.REQUEST_LOOP.get())

    def test_run_coro_uses_request_loop(self):
        observed = []

        async def check():
            observed.append(asyncio.get_running_loop())

        def response(environ, start_response):
            expected = Application.REQUEST_LOOP.get()
            Application.run_coro(check(), 'check')
            self.assertEqual([expected], observed)
            yield b'ok'

        with patch.object(index_wsgi, 'pygdo_application', response):
            self.assertEqual([b'ok'], list(index_wsgi.application({}, None)))

    def test_exception_closes_loop_and_restores_context(self):
        loops = []

        def response(environ, start_response):
            loops.append(Application.REQUEST_LOOP.get())
            yield b'start'
            raise ValueError('test failure')

        with patch.object(index_wsgi, 'pygdo_application', response):
            result = index_wsgi.application({}, None)
            self.assertEqual(b'start', next(result))
            with self.assertRaisesRegex(ValueError, 'test failure'):
                next(result)
        self.assertTrue(loops[0].is_closed())
        self.assertIsNone(Application.REQUEST_LOOP.get())
