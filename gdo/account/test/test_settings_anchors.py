from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from gdo.account.method.all_settings import all_settings
from gdo.account.method.settings import settings
from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.form.GDT_Form import GDT_Form


class SettingsAnchorsTest(IsolatedAsyncioTestCase):
    async def test_arabic_form_actions_match_their_section_anchors(self):
        modules = {name: SimpleNamespace(get_name=name, render_name=lambda: name, all_user_settings=list)
                   for name in ('birthday', 'date')}
        nested_methods = []

        def nested_settings():
            method = MagicMock()
            method.args_copy.return_value = method.env_copy.return_value = method.input.return_value = method
            method.execute = AsyncMock()
            method.render.return_value = '<form></form>'
            nested_methods.append(method)
            return method

        with (patch.object(Application, 'get_mode', return_value=Mode.render_html),
              patch.object(Application, 'get_lang_iso', return_value='ar'),
              patch('gdo.account.method.all_settings.ModuleLoader.instance', return_value=SimpleNamespace(_cache=modules)),
              patch('gdo.account.method.all_settings.settings', side_effect=nested_settings) as factory):
            factory.module_anchor.side_effect = settings.module_anchor
            overview = all_settings()
            with patch.object(overview, 'has_visible_settings', return_value=True):
                output = await overview.gdo_execute()
            markup = output.render_html()
            for name, module in modules.items():
                method = settings()
                with patch.object(method, 'get_module', return_value=module):
                    form = GDT_Form()
                    method.gdo_create_form(form)
                self.assertEqual(f'/account.all_settings.module.{name}.html?_lang=ar#settings-{name}',
                                 form.get_href())
                self.assertIn(f'id="settings-{name}" style="scroll-margin-block-start: 100px"><form>', markup)
        for method in nested_methods:
            method.execute.assert_awaited_once()
