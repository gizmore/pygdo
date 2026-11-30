import re

from gdo.base.Trans import t
from gdo.date.GDT_Timestamp import GDT_Timestamp


class GDT_Date(GDT_Timestamp):

    def __init__(self, name):
        super().__init__(name)
        self._input_type = 'date'

    def gdo_column_define(self) -> str:
        return f"{self._name} DATE {self.gdo_column_define_null()}{self.gdo_column_define_default()}"

    def milliseconds(self, val: str | None) -> str:
        if not val:
            return ''
        # A date input submits YYYY-MM-DD rather than a datetime-local value.
        if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', val):
            return self.filter_date(val) or ''
        timestamp = super().milliseconds(val)
        return (self.filter_date(timestamp[:10]) or '') if timestamp else ''

    def filter_has_time(self) -> bool:
        return False

    @staticmethod
    def render_birthday(month_day: str | None) -> str:
        """Render a yearless birthday."""
        if not month_day or not re.fullmatch(r'[0-9]{2}-[0-9]{2}', month_day):
            return '---'
        return month_day

    @staticmethod
    def render_birth_year(year: int | None, age: int | None) -> str:
        if year is None or age is None:
            return ''
        return t('date_birth_year_and_age', (year, age))
