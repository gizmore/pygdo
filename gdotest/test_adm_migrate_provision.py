import unittest
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from gdoadm import App
from gdo.install.Installer import Installer


class MigrateProvisionTest(unittest.IsolatedAsyncioTestCase):
    async def test_migrates_installed_modules_without_providing_or_installing(self):
        loader = MagicMock()
        module = object()
        loader.load_modules_fs.return_value = {'mira': module}
        with patch('sys.argv', ['gdoadm.py', 'migrate', 'mira']), \
                patch('gdoadm.ModuleLoader.instance', return_value=loader), \
                patch('gdoadm.subprocess.run') as run, \
                patch('gdoadm.Installer.migrate_modules') as migrate:
            await App().migrate()
        loader.load_modules_db.assert_called_once_with(True)
        loader.load_modules_fs.assert_called_once_with('mira', True)
        loader.init_gdts.assert_called_once_with()
        loader.init_modules.assert_not_called()
        migrate.assert_called_once_with([module])
        run.assert_not_called()

    async def test_missing_installed_module_is_not_installed_implicitly(self):
        loader = MagicMock()
        loader.load_modules_fs.return_value = {}
        with patch('sys.argv', ['gdoadm.py', 'migrate', 'mira']), \
                patch('gdoadm.ModuleLoader.instance', return_value=loader), \
                patch('gdoadm.subprocess.run') as run, \
                patch('gdoadm.Installer.migrate_modules') as migrate:
            with self.assertRaises(SystemExit) as error:
                await App().migrate()
        self.assertEqual(1, error.exception.code)
        run.assert_not_called()
        migrate.assert_not_called()

    async def test_migration_errors_are_not_suppressed(self):
        loader = MagicMock()
        loader.load_modules_fs.return_value = {'mira': object()}
        with patch('sys.argv', ['gdoadm.py', 'migrate', 'mira']), \
                patch('gdoadm.ModuleLoader.instance', return_value=loader), \
                patch('gdoadm.Installer.migrate_modules', side_effect=RuntimeError('migration failed')):
            with self.assertRaisesRegex(RuntimeError, 'migration failed'):
                await App().migrate()

    async def test_strict_install_reports_module_failure(self):
        module = MagicMock()
        module.is_installable.return_value = True
        module.get_name = 'mira'
        with patch.object(Installer, 'modules_with_deps', return_value=[module]), \
                patch.object(Installer, '_install_module_schema', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'Installation failed for module mira'):
                await Installer.install_modules([module], strict=True)

    async def test_all_operates_on_installed_modules_not_all_providers(self):
        loader = MagicMock()
        modules = {'mira': object(), 'chat': object()}
        loader.load_modules_fs.return_value = modules
        with patch('sys.argv', ['gdoadm.py', 'migrate', '--all']), \
                patch('gdoadm.ModuleLoader.instance', return_value=loader), \
                patch('gdoadm.subprocess.run') as run, \
                patch('gdoadm.Installer.migrate_modules') as migrate:
            await App().migrate()
        loader.load_modules_fs.assert_called_once_with('*', True)
        run.assert_not_called()
        migrate.assert_called_once_with(list(modules.values()))

    async def test_provide_no_install_does_not_install_existing_module(self):
        loader = MagicMock()
        loader.load_modules_fs.return_value = {'mira': object()}
        providers = {'mira': (['https://example.test/mira.git'], [], False)}
        with patch('sys.argv', ['gdoadm.py', 'provide', '--yes', '--no-install', 'mira']), \
                patch('gdoadm.ModuleLoader.instance', return_value=loader), \
                patch.object(App, '_load_provider_toml', return_value=providers), \
                patch('gdoadm.subprocess.run') as run:
            await App().provide()
        run.assert_not_called()

    async def test_provide_checks_dependencies_of_existing_module(self):
        loader = MagicMock()
        loader.load_modules_fs.return_value = {'mira': object()}
        providers = {
            'mira': (['https://example.test/mira.git'], ['dependency'], False),
            'dependency': (['https://example.test/dependency.git'], [], False),
        }
        with patch('sys.argv', ['gdoadm.py', 'provide', '--yes', '--no-install', 'mira']), \
                patch('gdoadm.ModuleLoader.instance', return_value=loader), \
                patch.object(App, '_load_provider_toml', return_value=providers), \
                patch.object(App, 'post_install'), \
                patch('gdoadm.Application.file_path', side_effect=lambda path='': '/tmp/' + path), \
                patch('gdoadm.os.chdir'), \
                patch('gdoadm.subprocess.run') as run:
            await App().provide()
        run.assert_called_once_with(['git', 'clone', 'https://example.test/dependency', '/tmp/gdo/dependency'], check=True)

    async def test_provide_prompts_for_captcha_and_links_selected_checkout(self):
        loader = MagicMock()
        loader.load_modules_fs.return_value = {}
        providers = {'captcha': (['https://example.test/pygdo-captcha', 'https://example.test/pygdo-recaptcha'], [], False)}
        with TemporaryDirectory() as workdir, \
                patch('sys.argv', ['gdoadm.py', 'provide', '--ssh', 'captcha']), \
                patch('gdoadm.ModuleLoader.instance', return_value=loader), \
                patch.object(App, '_load_provider_toml', return_value=providers), \
                patch.object(App, 'post_install'), \
                patch('gdoadm.Application.file_path', return_value=workdir), \
                patch('gdoadm.subprocess.run') as run, \
                patch('builtins.input', side_effect=['0', '-1', '3', '2', '']) as prompt:
            checkout = Path(workdir) / 'pygdo-recaptcha'
            run.side_effect = lambda *args, **kwargs: checkout.mkdir()
            await App().provide()
            run.assert_called_once_with(['git', 'clone', 'ssh://git@example.test/pygdo-recaptcha', str(checkout)], check=True)
            self.assertEqual((Path(workdir) / 'captcha').readlink(), Path('pygdo-recaptcha'))
            self.assertEqual(prompt.call_count, 5)

    async def test_provide_prompts_for_dbms_even_with_only_one_provider(self):
        loader = MagicMock()
        loader.load_modules_fs.return_value = {}
        with TemporaryDirectory() as workdir, \
                patch('sys.argv', ['gdoadm.py', 'provide', 'dbms']), \
                patch('gdoadm.ModuleLoader.instance', return_value=loader), \
                patch('gdoadm.Application.file_path', side_effect=lambda path='': str(
                    Path(__file__).resolve().parents[1] / path) if path.endswith('deps.toml') else workdir), \
                patch('gdoadm.subprocess.run') as run, \
                patch('builtins.input', side_effect=EOFError) as prompt:
            with self.assertRaises(SystemExit) as error:
                await App().provide()
            self.assertEqual(error.exception.code, 1)
            prompt.assert_called_once()
            self.assertIn('Provider', prompt.call_args.args[0])
            run.assert_not_called()

    def test_existing_checkout_is_reused_and_existing_alias_is_never_replaced(self):
        url = 'https://example.test/pygdo-dbms-mysql'
        with TemporaryDirectory() as workdir, patch('gdoadm.subprocess.run') as run:
            checkout = Path(workdir) / 'pygdo-dbms-mysql'
            (checkout / '.git').mkdir(parents=True)
            run.return_value.returncode = 0
            run.return_value.stdout = 'git@example.test:pygdo-dbms-mysql.git\n'
            App._clone_provider(workdir, 'dbms', url, True)
            self.assertEqual((Path(workdir) / 'dbms').readlink(), checkout.relative_to(workdir))
            self.assertEqual(run.call_args.args[0][:3], ['git', 'config', '--file'])
            with self.assertRaisesRegex(SystemExit, 'Refusing to replace'):
                App._clone_provider(workdir, 'dbms', 'https://example.test/pygdo-dbms-sqlite', True)
            run.assert_called_once()

    async def test_switch_clones_missing_provider_then_repoints_alias(self):
        providers = {'dbms': (['https://example.test/pygdo-dbms-mysql',
                               'https://example.test/pygdo-dbms-sqlite'], [], False)}
        with TemporaryDirectory() as workdir, \
                patch('sys.argv', ['gdoadm.py', 'provide', '-m', 'dbms', 'pygdo-dbms-sqlite']), \
                patch('gdoadm.Application.file_path', return_value=workdir), \
                patch.object(App, '_load_provider_toml', return_value=providers), \
                patch.object(App, 'post_install') as post_install, \
                patch('gdoadm.subprocess.run') as run, patch('builtins.input') as prompt:
            old = Path(workdir) / 'pygdo-dbms-mysql'
            old.mkdir()
            alias = Path(workdir) / 'dbms'
            alias.symlink_to(old.name)
            new = Path(workdir) / 'pygdo-dbms-sqlite'
            command = ['git', 'clone', 'https://example.test/pygdo-dbms-sqlite', str(new)]

            run.side_effect = CalledProcessError(1, command)
            with self.assertRaises(CalledProcessError):
                await App().provide()
            self.assertEqual(alias.resolve(), old)

            def finish_clone(*args, **kwargs):
                self.assertEqual(alias.resolve(), old)
                new.mkdir()

            run.reset_mock(side_effect=True)
            run.side_effect = finish_clone
            await App().provide()
            self.assertEqual(alias.readlink(), Path(new.name))
            self.assertTrue(old.is_dir())
            run.assert_called_once_with(command, check=True)
            prompt.assert_not_called()
            post_install.assert_not_called()

    async def test_switch_without_repo_prompts_and_reuses_checkout(self):
        providers = {'captcha': (['https://example.test/pygdo-captcha',
                                  'https://example.test/pygdo-recaptcha'], [], False)}
        with TemporaryDirectory() as workdir, \
                patch('sys.argv', ['gdoadm.py', 'provide', '-m', 'captcha']), \
                patch('gdoadm.Application.file_path', return_value=workdir), \
                patch.object(App, '_load_provider_toml', return_value=providers), \
                patch('gdoadm.subprocess.run') as run, \
                patch('builtins.input', return_value='pygdo-recaptcha') as prompt:
            alias = Path(workdir) / 'captcha'
            alias.symlink_to('pygdo-captcha')
            checkout = Path(workdir) / 'pygdo-recaptcha'
            (checkout / '.git').mkdir(parents=True)
            run.return_value.returncode = 0
            run.return_value.stdout = 'git@example.test:pygdo-recaptcha.git\n'
            await App().provide()
            self.assertEqual(alias.resolve(), checkout)
            prompt.assert_called_once()
            self.assertEqual(run.call_args.args[0][:3], ['git', 'config', '--file'])
            run.assert_called_once()

    def test_switch_does_not_replace_a_directory_or_unrelated_symlink(self):
        with TemporaryDirectory() as workdir, patch('gdoadm.subprocess.run') as run:
            alias = Path(workdir) / 'dbms'
            url = 'https://example.test/pygdo-dbms-mysql'
            alias.mkdir()
            with self.assertRaisesRegex(SystemExit, 'Refusing to replace'):
                App._clone_provider(workdir, 'dbms', url, True, replace_from=('pygdo-dbms-mysql',))
            alias.rmdir()
            alias.symlink_to('other-module')
            with self.assertRaisesRegex(SystemExit, 'Refusing to replace'):
                App._clone_provider(workdir, 'dbms', url, True, replace_from=('pygdo-dbms-mysql',))
            self.assertEqual(alias.readlink(), Path('other-module'))
            run.assert_not_called()


class MigrateErrorTest(unittest.TestCase):
    def test_failed_temp_creation_is_reported_without_dropping_an_existing_temp_table(self):
        db = MagicMock()
        db.query.side_effect = RuntimeError('create failed')
        table = MagicMock()
        table.gdo_table_name.return_value = 'gdo_test'
        with patch('gdo.install.Installer.Application.db', return_value=db), \
                patch('gdo.install.Installer.Logger.exception'):
            with self.assertRaisesRegex(RuntimeError, 'create failed'):
                Installer.migrate_gdo(table)
        db.drop_table.assert_not_called()
        db.foreign_keys.assert_any_call(True)

    def test_failed_rebuild_restores_snapshot_and_propagates_failure(self):
        db = MagicMock()
        db.create_table.side_effect = RuntimeError('rebuild failed')
        table = MagicMock()
        table.gdo_table_name.return_value = 'gdo_test'
        with patch('gdo.install.Installer.Application.db', return_value=db), \
                patch('gdo.install.Installer.Logger.exception'), \
                patch.object(Installer, 'column_names', return_value=['id']):
            with self.assertRaisesRegex(RuntimeError, 'rebuild failed'):
                Installer.migrate_gdo(table)
        db.query.assert_any_call('RENAME TABLE zzz_temp_gdo_test TO gdo_test')
        self.assertNotIn(unittest.mock.call('zzz_temp_gdo_test'), db.drop_table.call_args_list)
