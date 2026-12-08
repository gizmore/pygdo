import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gdo.base.Application import Application
from gdo.base.ModuleLoader import ModuleLoader


class ModuleLoaderProviderAliasTest(unittest.TestCase):
    def test_scanner_uses_alias_and_ignores_provider_checkouts(self):
        with TemporaryDirectory() as workdir:
            path = Path(workdir)
            (path / 'pygdo-dbms-mysql').mkdir()
            (path / 'pygdo-dbms-sqlite').mkdir()
            (path / '_internal').mkdir()
            (path / 'dbms').symlink_to('pygdo-dbms-mysql', target_is_directory=True)
            loader = ModuleLoader()
            with patch.object(Application, 'file_path', return_value=workdir + '/'), \
                    patch.object(loader, 'load_module_fs', return_value=None) as load:
                loader.load_modules_fs()
                load.assert_called_once_with('dbms', False)
