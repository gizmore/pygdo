import unittest
from unittest.mock import patch

from gdo.core.GDT_Field import GDT_Field


class CardLabelTest(unittest.TestCase):
    def test_generic_number_icon_is_omitted_but_specific_icon_is_retained(self):
        field = GDT_Field('count')
        with patch.object(field, 'render_label', return_value='Count'), \
                patch.object(field, 'render_icon', return_value='<i>icon</i>') as icon:
            field.icon_name('numeric')
            self.assertEqual('Count', field.render_card_label())
            icon.assert_not_called()
            field.icon_name('calendar')
            self.assertEqual('<i>icon</i>Count', field.render_card_label())
