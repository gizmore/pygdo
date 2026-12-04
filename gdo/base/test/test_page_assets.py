import unittest
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.GDO_Module import GDO_Module
from gdo.base.ModuleLoader import ModuleLoader
from gdo.ui.GDT_Page import GDT_Page


class TestPageAssets(unittest.TestCase):
    def setUp(self):
        for attr, value in (('_js', []), ('_css', []), ('_link', ''), ('_meta', '')):
            patcher = patch.object(GDT_Page, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_registration_is_idempotent_and_preserves_order(self):
        with patch.object(Application, 'get_page', return_value=GDT_Page()), \
             patch.object(GDO_Module, 'www_path', side_effect=lambda path: '/' + path), \
             patch.object(GDO_Module, 'av_cache_key', return_value='v1'):
            module = GDO_Module()
            for name in ('base', 'feature', 'base'):
                module.add_js(f'{name}.js').add_css(f'{name}.css')
        self.assertEqual(['/base.js?v=v1', '/feature.js?v=v1'], GDT_Page._js)
        self.assertEqual(['/base.css?v=v1', '/feature.css?v=v1'], GDT_Page._css)

    def test_render_uses_current_version_and_ignores_duplicate_urls(self):
        GDT_Page._js.extend(('/one.js?v=1', '/two.js', '/one.js?v=1'))
        GDT_Page._css.extend(('/one.css', '/one.css'))
        self.assertEqual(['<script src="/one.js?v=1"></script>', '<script src="/two.js"></script>'],
                         GDT_Page.render_js().splitlines())
        self.assertEqual('<link rel="stylesheet" href="/one.css">', GDT_Page.render_css())
        GDT_Page.clear_assets()
        self.assertEqual('', GDT_Page.render_js())
        self.assertEqual('', GDT_Page.render_css())
        GDT_Page._js.append('/one.js?v=2')
        self.assertEqual('<script src="/one.js?v=2"></script>', GDT_Page.render_js())

    def test_reload_initializes_each_enabled_module_once(self):
        loader = ModuleLoader()
        first = Mock(_inited=True)
        fresh = Mock(_inited=False)
        disabled = Mock(_inited=True)
        for module in (first, fresh, disabled):
            module.is_persisted.return_value = True
            module.is_enabled.return_value = module is not disabled
        loader._cache = {'first': first, 'fresh': fresh, 'disabled': disabled}
        with patch.object(Application, 'get_page', return_value=GDT_Page()), \
             patch.object(loader, 'load_module_vars') as load_vars, \
             patch.object(loader, 'init_user_settings'):
            loader.reload_modules()
        load_vars.assert_called_once_with()
        first.init.assert_called_once_with()
        fresh.init.assert_called_once_with()
        disabled.init.assert_not_called()
        self.assertFalse(first._inited)
