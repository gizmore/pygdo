import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from gdo.base.Application import Application
from gdo.base.GDT import GDT
from gdo.base.Render import Mode
from gdo.core.GDT_Field import GDT_Field
from gdo.table.GDT_PageMenu import GDT_PageMenu
from gdo.core.GDT_Template import Templite
from gdo.ui.GDT_Icon import GDT_Icon


class PageMenuTest(unittest.TestCase):
    def test_table_shrinks_selected_column_headers_and_cells(self):
        method = MagicMock()
        for flag in ('gdo_ordered', 'gdo_filtered', 'gdo_searched', 'gdo_render_pagination',
                     'gdo_render_pagination_top', 'gdo_render_pagination_bottom'):
            getattr(method, flag).return_value = False
        method.gdo_render_table_headers.return_value = True
        method.gdo_table_result.return_value = [SimpleNamespace(_vals={}, _values={})]
        with patch.object(Application, 'get_mode', return_value=Mode.render_html):
            icon = GDT_Icon('preview').shrink()
            price = GDT_Field('price').shrink()
            title = GDT_Field('title').shrink().shrink(False)
        icon.render_label = lambda: 'Preview'
        price.render_label = lambda: 'Price'
        title.render_label = lambda: 'Title'
        method.gdo_table_headers.return_value = method._table_headers.return_value = [icon, price, title]
        method.render_preview.return_value = 'Icon'
        method.render_price.return_value = '3.50'
        method.render_title.return_value = 'A long title'
        field = MagicMock()
        field._name = 'files'
        field.html_attrs.return_value = ''
        template = Templite(str(Path(__file__).resolve().parents[1] / 'tpl' / 'table.html'), caching=False)
        result = template.render(method=method, field=field)
        self.assertIn('<th style="width:1%;white-space:nowrap">Preview</th>', result)
        self.assertIn('<td style="width:1%;white-space:nowrap">Icon</td>', result)
        self.assertIn('<th style="width:1%;white-space:nowrap">Price</th>', result)
        self.assertIn('<td style="width:1%;white-space:nowrap">3.50</td>', result)
        self.assertIn('<td>A long title</td>', result)
        self.assertFalse(hasattr(GDT, 'shrink'))

    def test_cards_render_pagination_around_results(self):
        method = MagicMock()
        method.get_table_result.return_value = ['video']
        method.get_page_menu.return_value.render_html.return_value = '<nav>pages</nav>'
        method.render_gdo.return_value = '<article>video</article>'
        template = Templite(str(Path(__file__).resolve().parents[1] / 'tpl' / 'cards.html'), caching=False)
        rendered = template.render(method=method)
        self.assertEqual(2, rendered.count('<nav>pages</nav>'))
        self.assertLess(rendered.index('<nav>pages</nav>'), rendered.index('<article>'))
        self.assertLess(rendered.index('<article>'), rendered.rindex('<nav>pages</nav>'))

    def test_empty_and_single_page_have_no_html(self):
        method = MagicMock()
        method.get_page_num.return_value = 1
        method.gdo_paginate_size.return_value = 10
        with patch.object(Application, 'get_mode', return_value=None):
            for total in (0, 1, 10):
                with self.subTest(total=total):
                    method.get_num_results.return_value = total
                    self.assertEqual('', GDT_PageMenu('pages').paginate(method).render_html())

    def test_multiple_pages_render_template(self):
        method = MagicMock()
        method.get_page_num.return_value = 1
        method.gdo_paginate_size.return_value = 10
        method.get_num_results.return_value = 11
        with patch.object(Application, 'get_mode', return_value=None), \
             patch('gdo.table.GDT_PageMenu.GDT_Template') as template:
            template.return_value.template.return_value.render_html.return_value = 'pagination'
            self.assertEqual('pagination', GDT_PageMenu('pages').paginate(method).render_html())
