import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gdo.core.GDT_Path import GDT_Path


class PathTest(unittest.TestCase):
    def test_existing_directory_expands_home_shorthand(self):
        field = GDT_Path('folder').existing_dir()
        with TemporaryDirectory() as home, patch.dict('os.environ', {'HOME': home}):
            self.assertTrue(field.validate('~/'))
            with patch.object(field, 'error', return_value=False):
                self.assertFalse(field.validate('~/missing'))
                (Path(home) / 'file').touch()
                self.assertFalse(field.validate('~/file'))
