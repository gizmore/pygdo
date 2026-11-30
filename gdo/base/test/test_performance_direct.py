from asyncio import Runner
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from gdoperformance import direct_request, parse_request, print_history, profile_run, record, resolve_identity, write_yappi_report
from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.ParseArgs import ParseArgs
from gdo.base.Render import Mode
from gdo.core.GDO_Session import GDO_Session
from gdo.core.GDT_UserType import GDT_UserType
from gdo.core.method.echo import echo


class DirectPerformanceTest(IsolatedAsyncioTestCase):
    def test_cold_run_clears_before_profiling_and_measures_once(self):
        order = []
        profiler = MagicMock()
        profiler.is_running.return_value = False
        profiler.start.side_effect = lambda: order.append('start')
        profiler.stop.side_effect = lambda: order.append('stop')
        events = MagicMock(publish=AsyncMock(side_effect=lambda event: order.append(event)))
        with (Runner() as runner,
              patch.object(Cache, 'clear', side_effect=lambda: order.append('clear')),
              patch.object(Application, 'EVENTS', events, create=True)):
            row = profile_run(runner, profiler, lambda: order.append('run'), 500, True)
        self.assertEqual(1, row['count'])
        self.assertEqual(['clear', 'clear_cache', 'start', 'run', 'stop'], order)

    def test_yappi_reports_use_timestamp_and_do_not_overwrite(self):
        stats = MagicMock()
        with TemporaryDirectory() as tmp, patch('gdoperformance.datetime') as clock:
            clock.now.return_value.astimezone.return_value = datetime(2026, 11, 30, 5, 31, 12)
            stats.print_all.side_effect = lambda out: out.write('first report\n')
            first = write_yappi_report(Path(tmp), stats)
            stats.print_all.side_effect = lambda out: out.write('second report\n')
            second = write_yappi_report(Path(tmp), stats)
            self.assertEqual('20261130_053112.yappi.log', first.name)
            self.assertEqual('20261130_053112_2.yappi.log', second.name)
            self.assertEqual(Path(tmp) / 'performance', first.parent)
            self.assertEqual('first report\n', first.read_text())
            self.assertEqual('second report\n', second.read_text())
            self.assertEqual(0o600, first.stat().st_mode & 0o777)

    async def test_guest_identity_creates_and_authenticates_new_user(self):
        guest = MagicMock(authenticate=AsyncMock())
        server = MagicMock(create_user=AsyncMock(return_value=guest))
        session = MagicMock()
        with (patch('gdoperformance.randbits', return_value=123),
              patch.object(GDO_Session, 'for_user', return_value=session) as for_user):
            self.assertEqual((guest, session), await resolve_identity(server, 'guest'))
        server.create_user.assert_awaited_once_with('Perf_123', 'Perf_123', GDT_UserType.GUEST)
        server.get_user_by_name.assert_not_called()
        for_user.assert_called_once_with(guest)
        guest.authenticate.assert_awaited_once_with(session)

    async def test_executes_real_echo_with_dotted_arguments(self):
        user = MagicMock()
        user.get_setting_value.return_value = False
        user.get_effective_user.return_value = user
        user.is_authenticated.return_value = True
        server = MagicMock()
        server.get_trigger.return_value = '$'
        server.get_connector.return_value.get_render_mode.return_value = Mode.render_txt
        session = MagicMock()
        session.is_persisted.return_value = False
        db = MagicMock()
        db.is_in_transaction.return_value = False
        loader = MagicMock()

        def make_echo(module, name):
            self.assertEqual(('core', 'echo'), (module, name))
            method = echo()
            method.has_permission = MagicMock(return_value=True)
            return method

        loader.get_module_method.side_effect = make_echo
        page = MagicMock()
        page._top_bar.render.return_value = ''
        events = MagicMock(publish=AsyncMock())
        with (patch.object(Application.STORAGE, 'request_method', 'POST', create=True),
              patch.object(Application.STORAGE, 'mode', None, create=True),
              patch.object(Application, 'db', return_value=db),
              patch.object(Application, 'tick'),
              patch.object(Application, 'fresh_page'),
              patch.object(Application, 'get_page', return_value=page),
              patch.object(Application, 'EVENTS', events, create=True),
              patch.object(Application, 'set_session'),
              patch.object(Application, 'set_current_user'),
              patch.object(Application, 'set_lang_iso') as lang,
              patch.object(ParseArgs, 'loader', return_value=loader)):
            for route, expected in (
                    ('.core.echo.msg.test.html', 'test'),
                    ('core.echo.msg.bla.txt', 'bla'),
                    ('.core.echo.msg.bla.json', '{"text": "bla"}'),
                    ('core.echo.text.Hello%20Giz.txt?_lang=ar', 'Hello Giz'),
                    ('core.echo.Hello%20Giz.txt', 'Hello Giz')):
                with self.subTest(route=route):
                    self.assertEqual(expected, await direct_request(parse_request(route), user, server, session))
        lang.assert_called_once_with('ar')
        self.assertEqual(5, events.publish.await_count)
        self.assertEqual(Mode.render_html, events.publish.await_args_list[0].args[1]._env_mode)
        self.assertEqual(5, session.save.call_count)
        server.get_connector.return_value.send_to_user.assert_not_called()

    def test_history_matches_exact_command_across_days_and_marks_best(self):
        base = dict(command='.core.echo.msg.test.html', user='gizmore{web}', config='test',
                    profile='yappi-cpu-message', module='core', count=10)
        rows = [dict(base, mean_ns=2000, module_commit='a1'),
                dict(base, mean_ns=500, module_commit='skip', command='core.echo.msg.test.html'),
                dict(base, mean_ns=3000, module_commit='b2'),
                dict(base, mean_ns=2500, module_commit='c3' * 20, count=500)]
        with (TemporaryDirectory() as tmp,
              patch('gdoperformance.datetime') as clock):
            clock.now.side_effect = [datetime(2026, 1, day, 12, tzinfo=timezone.utc) for day in range(1, 5)]
            logdir = Path(tmp)
            for row in rows:
                history = record(logdir, row)
            self.assertEqual(4, len(list((logdir / 'performance').glob('*_performance.log'))))
        current = rows[-1]
        self.assertEqual(['a1', 'b2'], [run['module_commit'] for run in history])
        self.assertEqual(2, current['previous_runs'])
        self.assertEqual(-16.667, current['delta_pct'])
        self.assertEqual(25.0, current['fastest_delta_pct'])
        self.assertEqual('a1', current['fastest_module_commit'])
        out = StringIO()
        out.isatty = lambda: True
        with patch.dict('os.environ', {}, clear=True):
            print_history(current, history, out)
        best, = (line for line in out.getvalue().splitlines() if '\x1b[32m' in line)
        self.assertIn('a1', best)
        self.assertIn('best', best)
        self.assertIn('c3' * 20, out.getvalue())
        self.assertIn('-25.00%', out.getvalue())
        self.assertIn('-50.00%', out.getvalue())
        _, header, divider, *table_rows = out.getvalue().splitlines()
        self.assertEqual(len(header.split('Run')[0]), table_rows[-1].index('current'))
        self.assertEqual(current['time'][:19].replace('T', ' '), table_rows[-1][:19])
        self.assertEqual('  ', table_rows[-1][19:21])
        self.assertTrue(divider.startswith('-' * 19))

    def test_new_best_shows_improvement_over_previous_best(self):
        old = dict(module='core', module_commit='old', mean_ns=100)
        newer = dict(module='core', module_commit='new', mean_ns=96)
        out = StringIO()
        out.isatty = lambda: True
        with patch.dict('os.environ', {}, clear=True):
            print_history(newer, [old], out)
        best, = (line for line in out.getvalue().splitlines() if '\x1b[32m' in line)
        self.assertIn('+4.00%', best)
        self.assertIn('current / best vs previous best', best)
        self.assertIn('-4.17%', out.getvalue())

    def test_history_compares_fresh_guests_without_mixing_ghosts(self):
        base = dict(command='.core.echo.msg.test.html', config='test',
                    profile='yappi-cpu-message', module='core', count=2, module_commit='a1', mean_ns=1000)
        with TemporaryDirectory() as tmp:
            logdir = Path(tmp)
            record(logdir, dict(base, user='ghost', identity='ghost'))
            record(logdir, dict(base, user='Perf_1{web}', identity='guest'))
            history = record(logdir, dict(base, user='Perf_2{web}', identity='guest'))
        self.assertEqual(['Perf_1{web}'], [run['user'] for run in history])
