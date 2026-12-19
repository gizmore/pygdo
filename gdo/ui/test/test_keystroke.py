import os
import unittest
from unittest.mock import patch

from gdo.ui.GDT_Keystroke import GDT_Keystroke, install_shortcut


class KeystrokeTest(unittest.TestCase):
    def test_chords(self):
        parse = GDT_Keystroke.parse
        self.assertEqual(('XF86Calculator', 'XF86Calculator'), parse('XF86Calculator'))
        self.assertEqual(('<Primary><Alt>q', 'q'), parse('Alt+Ctrl+Q'))
        for invalid in ['q', 'Shift+q', 'F37', 'Ctrl+Ctrl+F1', 'XF86Calculator;exit', 'Ctrl+/']:
            with self.assertRaises(ValueError):
                parse(invalid)

    @patch.dict(os.environ, DISPLAY=':0', DBUS_SESSION_BUS_ADDRESS='unix:path=/test')
    @patch('os.geteuid', return_value=1000)
    @patch('subprocess.run')
    def test_preserve_foreign_binding(self, run, uid):
        run.return_value.stdout = '/commands/custom/XF86Calculator   galculator'
        self.assertFalse(install_shortcut('/test/cli', 'QUACKBACK', 'XF86Calculator'))
        self.assertEqual(1, run.call_count)
        run.return_value.stdout = ''
        self.assertTrue(install_shortcut('/test/cli', 'QUACKBACK', 'XF86Calculator'))
        command = run.call_args.args[0][-1]
        self.assertTrue(command.endswith('QUACKBACK XF86Calculator'))
        run.return_value.stdout = '/commands/custom/XF86Calculator   ' + command
        self.assertTrue(install_shortcut('/test/cli', 'QUACKBACK', ''))
        self.assertEqual('-r', run.call_args.args[0][-1])
