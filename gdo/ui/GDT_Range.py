from gdo.core.GDT_Select import GDT_Select


class GDT_Range(GDT_Select):
    """Small inclusive integer range with an optional zero sentinel for infinity."""

    def __init__(self, name: str, minimum: int, maximum: int, *, unlimited: bool = False):
        super().__init__(name)
        if minimum > maximum or (unlimited and minimum <= 0 <= maximum):
            raise ValueError("Invalid range or conflicting infinity value")
        self.not_null()
        choices = {str(n): str(n) for n in range(minimum, maximum + 1)}
        if unlimited:
            choices['0'] = '∞'
        self.choices(choices)

    def to_value(self, val: str | None) -> int | None:
        # Select normally accepts partial matches; never guess a numeric setting.
        return int(val) if val in self._choices else None

    def to_val(self, value: int | None) -> str | None:
        return None if value is None else str(value)
