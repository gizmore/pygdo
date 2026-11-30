from unittest import TestCase
from unittest.mock import patch

from packaging.version import Version

from gdo.core.GDT_CodeVersionState import GDT_CodeVersionState
from gdo.core.GDT_Version import GDT_Version


class CodeVersionStateTest(TestCase):
    def test_major_version_bands(self):
        for value, state in [('0.0', 'alpha'), ('0.9.5', 'alpha'), ('1.0.0', 'beta'),
                             ('1.12.0', 'beta'), ('2.0.0', 'prod'), ('10.1', 'prod')]:
            with self.subTest(value=value):
                field = GDT_CodeVersionState('version').val(value)
                self.assertTrue(field.validate(value))
                self.assertEqual(state, field.get_state())

    def test_to_version_preserves_raw_value_in_an_independent_field(self):
        field = GDT_CodeVersionState('version').val('v2.3.4rc1')
        converted = field.toVersion()
        self.assertIs(type(converted), GDT_Version)
        self.assertEqual('version', converted.get_name())
        self.assertEqual('v2.3.4rc1', converted.get_val())
        self.assertEqual(Version('2.3.4rc1'), converted.get_value())
        converted.val('0.0.1')
        self.assertEqual('prod', field.get_state())

    def test_empty_and_invalid_versions(self):
        field = GDT_CodeVersionState('version')
        self.assertIsNone(field.get_state())
        self.assertIsNone(field.toVersion().get_value())
        with patch.object(field, 'error', return_value=False) as error:
            self.assertFalse(field.validate('nonsense'))
        error.assert_called_once_with('err_invalid_code_version')
