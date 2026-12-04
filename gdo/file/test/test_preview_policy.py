import unittest
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.file.method.preview import preview


class PreviewPolicyTest(unittest.TestCase):
    def test_valid_token_still_requires_module_approval(self):
        method = preview()
        method._env_user = Mock()
        method.get_file = Mock()
        method.get_file.return_value.gdo_hash.return_value = 'token'
        method.param_val = Mock(return_value='token')
        method.render_file = Mock(return_value='original')
        method.err = Mock(return_value='denied')
        owner = Mock()
        owner.gdo_file_preview_allowed.return_value = False
        with patch('gdo.file.method.preview.ModuleLoader.instance') as loader, \
                patch.object(Application, 'header'), patch.object(Application, 'status') as status:
            loader.return_value.enabled.return_value = [object(), owner]
            self.assertEqual('denied', method.gdo_execute())
            status.assert_called_once_with('403 Forbidden')
            method.render_file.assert_not_called()
            owner.gdo_file_preview_allowed.assert_called_once_with(method.get_file.return_value, method._env_user)

            owner.gdo_file_preview_allowed.return_value = True
            self.assertEqual('original', method.gdo_execute())
