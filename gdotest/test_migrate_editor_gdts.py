import os
import unittest
from unittest.mock import patch

from gdo.base.Application import Application
from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.Render import Mode
from gdo.core.Connector import Connector
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_UserSetting import GDT_UserSetting
from gdo.core.module_core import module_core
from gdo.markdown.module_markdown import module_markdown
from gdo.message.GDT_Message import GDT_Message
from gdo.message.editor.GDT_Editor import GDT_Editor
from gdo.message.module_message import module_message


class EditorSchemaInitTest(unittest.TestCase):
    def test_connector_and_user_setting_registries_initialize_without_runtime(self):
        core = module_core()
        loader = ModuleLoader()
        loader._cache['core'] = core
        loader._enabled = [core]

        def all_installed(_enabled):
            loader._enabled = [core, object()]
            return [core]

        def load_values():
            self.assertEqual({'bash', 'web'}, set(Connector.AVAILABLE))

        with (patch.object(Connector, 'AVAILABLE', {}),
              patch.object(Connector, 'TEXT_CONNECTORS', []),
              patch.object(GDT_UserSetting, 'KNOWN', {}),
              patch.object(Application, 'get_mode', return_value=Mode.render_cli),
              patch.object(loader, 'load_modules_db', side_effect=all_installed),
              patch.object(loader, 'load_module_vars', side_effect=load_values),
              patch.object(module_core, 'gdo_user_config', return_value=[]),
              patch.object(module_core, 'gdo_user_settings', return_value=[GDT_String('schema_test_key')]),
              patch.object(module_core, 'gdo_init') as runtime):
            loader.init_gdts()
            loader.init_gdts()
            self.assertIn('schema_test_key', GDT_UserSetting.KNOWN)
            self.assertEqual(['bash'], Connector.TEXT_CONNECTORS)
            self.assertEqual([core], loader.enabled())
            runtime.assert_not_called()

    def editor_column(self):
        message, markdown = module_message(), module_markdown()
        active = ModuleLoader()
        active._enabled = [message]
        with (patch.object(GDT_Editor, 'EDITORS', {}),
              patch.object(ModuleLoader, 'load_modules_db', return_value=[message, markdown]) as load,
              patch.object(active, 'load_module_vars') as load_values,
              patch.object(active, 'init_user_settings') as user_settings,
              patch.object(module_message, 'gdo_init') as runtime_message,
              patch.object(module_markdown, 'gdo_init') as runtime_markdown,
              patch.object(Application, 'get_mode', return_value=Mode.render_cli)):
            active.init_gdts()
            load.assert_called_once_with(None)
            load_values.assert_called_once_with()
            user_settings.assert_called_once_with()
            runtime_message.assert_not_called()
            runtime_markdown.assert_not_called()
            self.assertEqual([message], active.enabled())
            return GDT_Message('pm_message').not_null().component('pm_message_editor').gdo_column_define()

    def test_editor_enum_is_available_before_runtime_init(self):
        ddl = self.editor_column()
        self.assertIn("ENUM ('html','markdown')", ddl)
        self.assertIn("DEFAULT 'html'", ddl)

    @unittest.skipUnless(os.environ.get('MIGRATE_MYSQL_TEMP_TEST') == '1', 'requires isolated MySQL test config')
    def test_editor_enum_can_create_a_table_and_store_existing_markdown(self):
        Application.init_test(os.getcwd())
        if Application.config('db.name') != 'pygdo_test' or not (db := Application.db()):
            self.skipTest('isolated pygdo_test database unavailable')
        table = 'mira_editor_schema_probe'
        db.query(f'CREATE TEMPORARY TABLE {table} ({self.editor_column()})')
        self.addCleanup(db.query, f'DROP TEMPORARY TABLE {table}')
        db.query(f"INSERT INTO {table} VALUES (DEFAULT), ('markdown')")
        rows = db.select(f'SELECT pm_message_editor FROM {table} ORDER BY pm_message_editor')
        self.assertEqual('html', rows.fetch_val())
        self.assertEqual('markdown', rows.fetch_val())
