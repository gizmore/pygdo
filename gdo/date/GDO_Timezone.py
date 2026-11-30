import time
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from gdo.base.GDO import GDO
from gdo.base.Trans import t


class GDO_Timezone(GDO):

    ##########
    # Static #
    ##########

    @classmethod
    def get_by_name(cls, timezone_name: str):
        return cls.table().get_by('tz_name', timezone_name)

    #######
    # GDO #
    #######
    
    def __init__(self):
        super().__init__()

    def gdo_columns(self):
        from gdo.core.GDT_AutoInc import GDT_AutoInc
        from gdo.core.GDT_Int import GDT_Int
        from gdo.core.GDT_Name import GDT_Name
        return [
            GDT_AutoInc('tz_id'),
            GDT_Name('tz_name').unique(),
            GDT_Int('tz_offset').not_null().initial('0')
        ]

    def gdo_persistent(self) -> bool:
        return True

    ##########
    # Getter #
    ##########
    def get_offset(self) -> int:
        return self.gdo_value('tz_offset')

    def get_delta(self) -> timedelta:
        return timedelta(seconds=self.get_offset())

    def render_name(self) -> str:
        from gdo.date.Time import Time
        name, zone = self.gdo_val('tz_name'), timezone(timedelta(seconds=int(self.gdo_val('tz_offset'))))
        with suppress(ZoneInfoNotFoundError, ValueError):
            zone = ZoneInfo(name)
        return f'{name}({Time.display_datetime(datetime.fromtimestamp(time.time(), zone), Time.FMT_TIME_ONLY)})'
