import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from gdo.core.Cronjob import Cronjob


class CronScheduleTest(unittest.TestCase):
    def matches(self, schedule, day, hour, minute):
        method = SimpleNamespace(gdo_run_at=lambda: schedule)
        timestamp = int(datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc).timestamp())
        return Cronjob.should_run_at(method, timestamp)

    def test_hourly_matches_only_minute_zero(self):
        self.assertTrue(self.matches('0 * * * *', 7, 8, 0))
        self.assertFalse(self.matches('0 * * * *', 7, 8, 1))

    def test_weekly_matches_named_weekday_and_hour(self):
        self.assertTrue(self.matches('0 8 * * MON', 7, 8, 0))
        self.assertFalse(self.matches('0 8 * * MON', 8, 8, 0))
        self.assertFalse(self.matches('0 8 * * MON', 7, 9, 0))

    def test_lists_can_include_ranges(self):
        self.assertTrue(self.matches('0,10-12 * * * *', 7, 8, 11))
        self.assertFalse(self.matches('0,10-12 * * * *', 7, 8, 13))
