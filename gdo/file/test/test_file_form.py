import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.Render import Mode
from gdo.core.GDO_File import GDO_File
from gdo.core.GDT_Template import GDT_Template
from gdo.file.GDT_File import GDT_File


class FileFormTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_html)
        Cache.init()

    def render(self, field, *, bootstrap=False, error=False):
        root = Path(__file__).resolve().parents[3]
        if bootstrap and not (root / 'gdo/bootstrap5/theme/file/form_file.html').is_file():
            self.skipTest('Bootstrap file theme is not installed')
        themes = {'bs5': str(root / 'gdo/bootstrap5/theme') + '/'} if bootstrap else {}
        GDT_Template.get_path.cache_clear()
        self.addCleanup(GDT_Template.get_path.cache_clear)
        with patch.object(Application, 'PATH', str(root)), \
                patch.object(GDT_Template, 'THEMES', themes), \
                patch.object(field, 'render_label', return_value='File'), \
                patch.object(field, 'render_icon', return_value='<i>icon</i>'), \
                patch.object(field, 'has_error', return_value=error), \
                patch.object(field, 'render_error', return_value='File is invalid'), \
                patch('gdo.core.GDT_Template.t', side_effect=lambda key: key):
            return field.render_form()

    def test_bootstrap_field_matches_text_input_and_keeps_upload_hooks(self):
        field = GDT_File('document').not_null().images().maxlen(256_000_000)
        with patch.object(field, 'get_value', return_value=[]):
            rendered = self.render(field, bootstrap=True, error=True)
        self.assertIn('for="document" class="form-label"', rendered)
        self.assertIn('input-group-text', rendered)
        self.assertIn('type="file" id="document" name="document"', rendered)
        self.assertIn('gdo-flow-file form-control is-invalid', rendered)
        self.assertIn('aria-required="true"', rendered)
        self.assertIn('data-max-upload-bytes="256000000"', rendered)
        self.assertIn('capture=capture', rendered)
        self.assertIn('id="gdo-file-input-document"', rendered)
        self.assertIn('id="gdo-file-progress-document" hidden', rendered)
        self.assertIn('<progress value="0" max="100"', rendered)
        self.assertIn('id="gdo-file-preview-document"', rendered)
        self.assertIn('class="invalid-feedback">File is invalid', rendered)

    def test_existing_and_pending_files_keep_distinct_remove_actions(self):
        image = Mock(spec=GDO_File)
        image.is_image.return_value = True
        image.is_persisted.return_value = True
        image.get_name.return_value = '<cover>.png'
        image.get_preview_href.return_value = '/file.preview.html?file=7&token=token'
        doc = Mock(spec=GDO_File)
        doc.is_image.return_value = False
        doc.is_persisted.return_value = False
        doc.get_name.return_value = 'notes.txt'
        field = GDT_File('document')
        with patch.object(field, 'get_value', return_value=[image, doc]):
            rendered = self.render(field)
        self.assertIn('file.preview.html?file=7&amp;token=token', rendered)
        self.assertEqual(1, rendered.count('<img'))
        self.assertIn('&lt;cover&gt;.png', rendered)
        self.assertIn('notes.txt', rendered)
        self.assertIn('name="document.file.delete"', rendered)
        self.assertIn('name="document.sess.delete"', rendered)

    def test_readonly_field_cannot_upload_or_remove_files(self):
        file = Mock(spec=GDO_File)
        file.is_image.return_value = False
        file.get_name.return_value = 'notes.txt'
        field = GDT_File('document').writable(False)
        with patch.object(field, 'get_value', return_value=[file]):
            rendered = self.render(field)
        self.assertIn(' disabled>', rendered)
        self.assertNotIn('.delete', rendered)
