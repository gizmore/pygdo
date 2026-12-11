import unittest
from unittest.mock import patch
from gdotest.TestUtil import GDOTestCase

from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.ParseArgs import ParseArgs
from gdo.base.Parser import Parser


class _FakeMethod:

    def __init__(self):
        self._raw_args = ParseArgs()


class ParseArgsTest(GDOTestCase):

    def test_bare_cli_flag_means_true(self):
        args = ParseArgs()
        args.add_cli_part('--force')
        self.assertEqual('1', args.get_val('force'))

    def test_cli_flag_with_value_is_preserved(self):
        args = ParseArgs()
        args.add_cli_part('--force=0')
        self.assertEqual('0', args.get_val('force'))

    def test_single_dash_option_consumes_following_value(self):
        args = ParseArgs()
        args.add_cli_line(['-s', 'foo'])
        self.assertEqual('foo', args.get_val('s'))

    def test_double_dash_option_consumes_following_value(self):
        args = ParseArgs()
        args.add_cli_line(['--search', 'foo'])
        self.assertEqual('foo', args.get_val('search'))

    def test_negative_number_stays_positional(self):
        args = ParseArgs()
        args.add_cli_line(['-2'])
        self.assertEqual(['-2'], args.pargs)

    def test_parser_routes_following_option_value_to_parseargs(self):
        parser = Parser(None, None, None, None, None)
        method = _FakeMethod()
        parser.get_method = lambda command: method
        parser.methodize(['$yt', '-s', 'foo'])
        self.assertEqual('foo', method._raw_args.get_val('s'))

    def test_trailing_help_dispatches_only_help_with_the_original_trigger(self):
        parser = Parser(None, None, None, None, None)
        helper = _FakeMethod()
        with patch.object(parser, 'get_method', return_value=helper) as lookup:
            result = parser.parse_line('youtube.search some tokens $(nested)  --help ')
        lookup.assert_called_once_with('help')
        self.assertIs(helper, result)
        self.assertEqual(['youtube.search'], helper._raw_args.pargs)

    def test_quoted_escaped_nested_and_nonfinal_help_do_not_dispatch_help(self):
        parser = Parser(None, None, None, None, None)
        for line in ('echo "--help"', r'echo \--help', 'echo --help=1',
                     'echo --help more', 'echo $(nested --help)', 'echo $(nested)--help'):
            with self.subTest(line=line), patch.object(parser, 'get_method', side_effect=lambda _: _FakeMethod()) as lookup:
                parser.parse_line(line)
                self.assertEqual('echo', lookup.call_args_list[0].args[0])
                self.assertNotIn('help', [call.args[0] for call in lookup.call_args_list])

    def test_literal_tail_accepts_help_without_stealing_payloads(self):
        class Literal(_FakeMethod):
            @classmethod
            def gdo_cli_literal_tail(cls):
                return True

        parser = Parser(None, None, None, None, None)
        helper = _FakeMethod()
        with (patch.object(ModuleLoader, 'instance') as loader,
              patch.object(parser, 'decorate_method', side_effect=lambda method: method),
              patch.object(parser, 'get_method', return_value=helper) as lookup):
            loader.return_value.get_method_type.return_value = Literal
            self.assertIs(helper, parser.parse('diary.add --help'))
            lookup.assert_called_once_with('help')
            self.assertEqual(['diary.add'], helper._raw_args.pargs)
            self.assertEqual(['something --help'], parser.parse('diary.add something --help')._raw_args.pargs)
