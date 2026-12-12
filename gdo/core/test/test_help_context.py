import unittest
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Render import Mode
from gdo.base.Exceptions import GDODBException
from gdo.base.Parser import Parser
from gdo.core.method.help import help


class HelpContextTest(unittest.TestCase):
    def setUp(self):
        Application.mode(Mode.render_cli)

    def test_repl_help_without_message(self):
        method = help()
        method.get_trigger = Mock(return_value='snapvid')
        method.show_help_for = Mock(return_value='help output')
        self.assertEqual('help output', method.gdo_execute())
        method.show_help_for.assert_called_once_with('snapvid')

    def test_channel_help_replies_privately(self):
        method = help()
        method._message = Mock()
        method._message._env_channel = object()
        method.get_trigger = Mock(return_value='snapvid')
        method.show_help_for = Mock(return_value='help output')
        self.assertEqual('help output', method.gdo_execute())
        method._message.reply_privately.assert_called_once_with(notice=True)

    @staticmethod
    def cheat_sheet_command(trigger, *, visible=True, allowed=True, connector=True):
        command = Mock()
        command.gdo_module.return_value.get_name = 'contacts'
        command.gdo_module.return_value.render_name.return_value = 'Contacts'
        command.gdo_method_hidden.return_value = not visible
        command.allows_connector.return_value = connector
        command.has_permission.return_value = allowed
        command.gdo_render_descr.return_value = 'Show a contact.'
        command.render_cli_usage.return_value = f'Usage: {trigger} <contact>'
        return command

    def test_cheat_sheet_lists_all_commands_and_keeps_channel_reply_private(self):
        method = help()
        parser = Parser(Mode.render_cli, None, None, None, None)
        with patch.object(parser, 'get_method', return_value=method):
            parser.parse_line('help --sheet=1')
        method._env_user = object()
        method._message = Mock()
        method._message._env_channel = object()
        commands = {
            'contacts.show': self.cheat_sheet_command('contacts.show'),
            'contacts.add': self.cheat_sheet_command('contacts.add'),
            'contacts.hidden': self.cheat_sheet_command('contacts.hidden', visible=False),
            'contacts.denied': self.cheat_sheet_command('contacts.denied', allowed=False),
            'contacts.hidden_denied': self.cheat_sheet_command('contacts.hidden_denied', visible=False, allowed=False),
            'contacts.web': self.cheat_sheet_command('contacts.web', connector=False),
            'contacts.missing': self.cheat_sheet_command('contacts.missing'),
        }
        commands['contacts.missing'].has_permission.side_effect = GDODBException('missing table', 'SELECT')
        loader = Mock()
        loader._methods = {key: (lambda command=command: command) for key, command in commands.items()}
        with patch('gdo.core.method.help.ModuleLoader.instance', return_value=loader):
            sheet = method.gdo_execute()
        method._message.reply_privately.assert_called_once_with(notice=True)
        denied = {'contacts.denied', 'contacts.hidden_denied', 'contacts.missing', 'contacts.web'}
        self.assertEqual(
            '\n\n'.join(
                f"### {trigger}{' (NO!)' if trigger in denied else ''}\n"
                f'Show a contact.\nUsage: {trigger} <contact>'
                for trigger in sorted(commands)
            ),
            sheet.render(Mode.render_txt),
        )
        self.assertIn('contacts.denied \x1b[31m(NO!)\x1b[0m', sheet.render(Mode.render_cli))
        self.assertIn('contacts.web <span class="red">(NO!)</span>', sheet.render(Mode.render_html))
        self.assertIn('contacts.web \x0304\x02\x02(NO!)', sheet.render(Mode.render_irc))
        self.assertIn('Usage: contacts.show &lt;contact&gt;', sheet.render(Mode.render_telegram))
        for command in commands.values():
            command.gdo_execute.assert_not_called()

    def test_cheat_sheet_paginates_irc_notices(self):
        method = help()
        method._env_user = object()
        method._raw_args.args['page'] = '2'
        commands = {f'contacts.cmd{i:02}': self.cheat_sheet_command(f'contacts.cmd{i:02}') for i in range(12)}
        loader = Mock()
        loader._methods = {key: (lambda command=command: command) for key, command in commands.items()}
        with (patch.object(Application, 'get_mode', return_value=Mode.render_irc),
              patch('gdo.core.method.help.ModuleLoader.instance', return_value=loader),
              patch('gdo.core.method.help.t', side_effect=lambda key, args: 'Page %d of %d' % args)):
            result = method.show_cheat_sheet('contacts').render(Mode.render_irc)
        self.assertIn('Usage: contacts.cmd05 <contact>', result)
        self.assertIn('Usage: contacts.cmd09 <contact>', result)
        self.assertIn('Page 2 of 3', result)
        self.assertNotIn('contacts.cmd04', result)
        self.assertNotIn('contacts.cmd10', result)

    def test_listing_survives_unavailable_method_table(self):
        from unittest.mock import patch

        command = Mock()
        command.gdo_module.return_value.render_name.return_value = 'forum'
        command.allows_connector.return_value = True
        command.gdo_method_hidden.return_value = False
        command.gdo_trigger.return_value = 'forum.reply'
        command.has_permission.side_effect = GDODBException('missing table', 'SELECT')
        loader = Mock()
        loader._methods = {'forum.reply': lambda: command}
        method = help()
        method._env_user = Mock()
        method.param_value = Mock(return_value=False)
        with patch('gdo.core.method.help.ModuleLoader.instance', return_value=loader):
            result = method.show_all_commands()
        self.assertIsNotNone(result)
        command.has_permission.assert_called_once()

    def test_general_help_hides_individual_video_commands(self):
        from unittest.mock import patch
        commands = []
        for module_name, trigger in (('video', 'video'), ('video', 'video.zap'), ('audio', 'audio'), ('audio', 'audio.say')):
            command = Mock()
            command.gdo_module.return_value.get_name = module_name
            command.gdo_module.return_value.render_name.return_value = module_name.title()
            command.gdo_trigger.return_value = trigger
            command.allows_connector.return_value = True
            command.gdo_method_hidden.return_value = trigger != module_name
            command.has_permission.return_value = True
            commands.append(command)
        loader = Mock()
        loader._methods = {str(i): (lambda command=command: command) for i, command in enumerate(commands)}
        method = help()
        method._env_user = Mock()
        method.param_value = Mock(return_value=False)
        with patch('gdo.core.method.help.ModuleLoader.instance', return_value=loader):
            method.show_all_commands()
        commands[0].has_permission.assert_called_once()
        commands[1].has_permission.assert_not_called()
        commands[2].has_permission.assert_called_once()
        commands[3].has_permission.assert_not_called()

    def test_default_hidden_hook_uses_module_policy(self):
        from gdo.base.Method import Method
        method = Method()
        module = Mock()
        module.get_name = 'audio'
        module.gdo_compact_text_help = True
        method.gdo_module = Mock(return_value=module)
        method.gdo_trigger = Mock(return_value='audio.say')
        self.assertTrue(method.gdo_method_hidden())
        method.gdo_trigger.return_value = 'audio'
        self.assertFalse(method.gdo_method_hidden())
