import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.core.GDT_String import GDT_String
from gdo.core.method.maintainer import maintainer


class MaintainerTest(TestCase):
    def setUp(self):
        with patch.object(Application, 'get_mode', return_value=Mode.render_cli):
            self.method = maintainer()

    def test_reuses_inventory_selector_when_available(self):
        selector = Mock(side_effect=GDT_String)
        module = SimpleNamespace(GDT_ITMB_Module=selector)
        with (patch('gdo.core.method.maintainer.module_enabled', return_value=True),
              patch.dict(sys.modules, {'gdo.gdo_website.GDT_ITMB_Module': module})):
            parameter, = self.method.gdo_parameters()
        selector.assert_called_once_with('repo')
        self.assertTrue(parameter.is_not_null())

    def test_core_works_without_website_dependency(self):
        with (patch('gdo.core.method.maintainer.module_enabled', return_value=False),
              patch.dict(sys.modules, {'gdo.gdo_website.GDT_ITMB_Module': None}),
              patch.object(self.method, 'err') as error,
              patch.object(self.method, 'param_value') as lookup):
            parameter, = self.method.gdo_parameters()
            self.assertIs(type(parameter), GDT_String)
            self.assertIs(self.method.gdo_execute(), error.return_value)
        error.assert_called_once_with('err_core_maintainer_inventory_unavailable')
        lookup.assert_not_called()

    def test_reports_maintainer_with_or_without_url(self):
        for owner, url, expected_message, args in (
            ('Mira', 'https://github.com/mira-gpt/pygdo-mira', 'msg_core_maintainer_repo',
             ('pygdo.mira', 'Mira', 'https://github.com/mira-gpt/pygdo-mira')),
            (None, None, 'msg_core_maintainer_repo_no_url', ('pygdo.mira', 'unknown/3rdparty')),
        ):
            with self.subTest(owner=owner, url=url):
                repo = Mock()
                repo.gdo_val.side_effect = {'mod_fqmn': 'pygdo.mira', 'mod_github_url': url}.get
                repo.column.return_value.get_value.return_value = owner
                with (patch('gdo.core.method.maintainer.module_enabled', return_value=True),
                      patch.object(self.method, 'param_value', return_value=repo) as lookup,
                      patch.object(self.method, 'reply') as reply):
                    self.assertIs(self.method.gdo_execute(), reply.return_value)
                lookup.assert_called_once_with('repo')
                reply.assert_called_once_with(expected_message, args)
