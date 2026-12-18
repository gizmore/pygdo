import unittest
from unittest.mock import patch

from gdo.base.GDT import GDT
from gdo.core.GDT_Template import Templite
from gdo.ui.GDT_Range import GDT_Range


class RangeTest(unittest.TestCase):
    def test_strict_bounds(self):
        for val in ('0', '1', '13', '-1', '2.5', '', None):
            self.assertFalse(GDT_Range('count', 10, 12).validate(val))
        with self.assertRaises(ValueError):
            GDT_Range('count', 0, 7, unlimited=True)
        with self.assertRaises(ValueError):
            GDT_Range('count', 7, 1)

    def test_unlimited_form(self):
        field = GDT_Range('days', 1, 7, unlimited=True).val('0')
        with patch.object(field, 'render_label', return_value='Days'):
            form = Templite('gdo/core/tpl/form_select.html', caching=False).render(field=field, GDT=GDT)
        self.assertIn('selected="selected" value="0">∞</option>', form)
        self.assertEqual(8, form.count('<option'))
