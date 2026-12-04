import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.ParseArgs import ParseArgs
from gdo.base.Render import Mode
from gdo.file.ChunkUpload import CHUNK_BYTES, ChunkError, staged_directory, upload_chunk
from gdo.file.GDT_File import GDT_File
from gdo.form.GDT_CSRF import GDT_CSRF
from gdo.form.MethodForm import MethodForm


class ChunkStorageTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'session'
        self.first = b'a' * CHUNK_BYTES
        self.upload_id = 'a' * 32

    def send(self, offset, data, *, total=CHUNK_BYTES + 3, upload_id=None, max_bytes=0):
        upload_chunk(self.root, upload_id or self.upload_id, str(offset), str(total),
                     'example.txt', data, max_bytes)

    def test_only_completed_files_are_visible_and_retries_are_idempotent(self):
        self.send(0, self.first)
        self.send(0, self.first)
        self.assertEqual(self.root, Path(staged_directory(self.root)))
        self.assertFalse((self.root / '0').exists())

        self.send(CHUNK_BYTES, b'end')
        self.send(CHUNK_BYTES, b'end')  # Lost response after publishing.
        staged = Path(staged_directory(self.root))
        self.assertEqual(self.first + b'end', (staged / '0').read_bytes())
        self.assertEqual('example.txt', (staged / 'name').read_text())

    def test_rejects_gaps_changed_data_and_limits(self):
        with self.assertRaises(ChunkError) as gap:
            self.send(CHUNK_BYTES, b'end')
        self.assertEqual('409 Conflict', gap.exception.status)
        with self.assertRaises(ChunkError) as limit:
            self.send(0, self.first, max_bytes=CHUNK_BYTES)
        self.assertEqual('413 Content Too Large', limit.exception.status)
        with self.assertRaises(ChunkError):
            self.send(0, self.first + b'x')
        self.assertFalse(self.root.exists())

        self.send(0, self.first)
        with self.assertRaises(ChunkError):
            self.send(0, b'x' * CHUNK_BYTES)
        self.send(CHUNK_BYTES, b'end')
        self.assertEqual(self.first + b'end', (Path(staged_directory(self.root)) / '0').read_bytes())

    def test_new_selection_supersedes_partial_and_sessions_do_not_mix(self):
        self.send(0, self.first)
        other = self.root.with_name('other-session')
        with self.assertRaises(ChunkError):
            upload_chunk(other, self.upload_id, str(CHUNK_BYTES), str(CHUNK_BYTES + 3),
                         'example.txt', b'end')
        self.send(0, b'new', total=3, upload_id='b' * 32)
        self.assertEqual(b'new', (Path(staged_directory(self.root)) / '0').read_bytes())
        self.assertEqual([], list(self.root.glob('.flow/*.part')))


class ChunkRouteTest(unittest.TestCase):
    def test_requires_the_existing_form_token_without_consuming_it(self):
        Application.mode(Mode.render_json)
        Cache.init()
        method = MethodForm()
        method._raw_args = ParseArgs()
        method._raw_args.args = {'flowField': ['doc'], 'flowUpload': ['a' * 32],
                                 'flowOffset': ['0'], 'flowTotal': ['12'], 'flowCSRF': ['wrong']}
        method._env_user = Mock()
        field = GDT_File('doc')
        csrf = GDT_CSRF()
        form = Mock()
        form.get_field.side_effect = {'doc': field, 'csrf': csrf}.get
        tokens = ['valid']

        with patch.object(Application, 'IS_HTTP', True), \
                patch.object(Application, 'get_request_method', return_value='POST'), \
                patch.object(Application, 'status') as status, \
                patch.object(method, 'err', return_value='denied'), \
                patch.object(csrf, 'get_storage', return_value=tokens), \
                patch.object(field, 'flow_upload', return_value='staged') as upload:
            self.assertEqual('denied', method.upload_form_file(form))
            status.assert_called_once_with('403 Forbidden')
            upload.assert_not_called()
            method._raw_args.args['flowCSRF'] = ['valid']
            self.assertEqual('staged', method.upload_form_file(form))
            upload.assert_called_once_with(('a' * 32, '0', '12'))
            self.assertEqual(['valid'], tokens)
