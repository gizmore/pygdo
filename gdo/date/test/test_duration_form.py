import unittest
from unittest.mock import patch

from gdo.base.Render import Mode
from gdo.base.Application import Application
from gdo.date.GDT_Duration import GDT_Duration
from gdo.date.Time import Time


class DurationFormTest(unittest.TestCase):
    def test_fractional_duration_round_trips_through_its_storage_string(self):
        units = {'µs': 1_000_000, 'ms': 1_000, 's': 60, 'm': 60, 'h': 24, 'd': 7, 'w': 52.14, 'y': 9999}
        with (patch.object(Time, '_human_duration_factors', return_value=units),
              patch.object(Application, 'get_mode', return_value=None)):
            field = GDT_Duration('delay').units(3, with_millis=True)
            for seconds, expected in ((1.5, '1s 500ms'), (1.750186, '1s 750ms 186µs'),
                                      (59.9, '59s 900ms'), (59.9999998, '1m')):
                with self.subTest(seconds=seconds):
                    stored = field.to_val(seconds)
                    self.assertEqual(expected, stored)
                    self.assertAlmostEqual(seconds, field.to_value(stored), places=6)
            self.assertEqual('2s', Time.human_duration(1.5, with_millis=False))

    def test_range_validation_checks_submitted_value_not_previous_value(self):
        with patch.object(Application, 'get_mode', return_value=None):
            field = GDT_Duration('delay').initial('1s 500ms').min(1).max(5)
        with patch.object(field, 'error', return_value=False):
            self.assertFalse(field.validate('6s'))
            field.error.assert_called_once_with('err_int_max', (5,))
        self.assertTrue(field.validate('2s 250ms'))

    def test_card_includes_label_and_formatted_duration(self):
        with patch('gdo.base.Application.Application.get_mode', return_value=None):
            duration = GDT_Duration('delay')
        with patch.object(duration, 'render_card_label', return_value='Clock Delay'), \
             patch.object(duration, 'get_value', return_value=16.186), \
             patch('gdo.date.GDT_Duration.Time.human_duration', return_value='16s 186ms'):
            self.assertEqual('<p>Clock Delay: 16s 186ms</p>', duration.render(Mode.render_card))

    def test_countdown_card_keeps_live_countdown_markup(self):
        with patch('gdo.base.Application.Application.get_mode', return_value=None), \
             patch.object(Application, 'TIME', 100), \
             patch('gdo.date.GDT_Duration.Time.human_duration', return_value='10s'):
            duration = GDT_Duration('delay').countdown_until(110, '<done>')
            with patch.object(duration, 'render_card_label', return_value='Delay'):
                card = duration.render(Mode.render_card)
        self.assertIn('<p>Delay: <span class="gdt-duration-countdown"', card)
        self.assertIn('data-countdown-ended="&lt;done&gt;"', card)
        self.assertTrue(card.endswith('>10s</span></p>'))

    def test_countdown_renders_escaped_end_state_and_server_fallback(self):
        with patch('gdo.base.Application.Application.get_mode', return_value=None), \
             patch.object(Application, 'TIME', 100), \
             patch('gdo.date.GDT_Duration.Time.human_duration', return_value='10s'):
            duration = GDT_Duration('delay').countdown_until(110, '<done>')
            html = duration.render(Mode.render_html)
            self.assertIn('data-countdown-until="110.0"', html)
            self.assertIn('data-countdown-ended="&lt;done&gt;"', html)
            self.assertIn('>10s</span>', html)
            duration.countdown_until(90, '<done>')
            self.assertIn('>&lt;done&gt;</span>', duration.render(Mode.render_html))

    def test_form_mode_renders_editable_string_field(self):
        with patch('gdo.base.Application.Application.get_mode', return_value=None):
            duration = GDT_Duration('delay').initial('10s')
        self.assertEqual('clock', duration._icon_name)
        with patch.object(duration, 'render_form', return_value='<input>') as render:
            self.assertEqual('<input>', duration.render(Mode.render_form))
        render.assert_called_once()
