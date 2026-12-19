import re

from gdo.core.GDT_String import GDT_String


class GDT_Domain(GDT_String):
    """Bare ASCII DNS domain, without a scheme, port or trailing dot."""
    LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
    DOMAIN = re.compile(rf'(?:{LABEL}\.)+(?![0-9]+$){LABEL}', re.ASCII | re.I)

    def __init__(self, name):
        super().__init__(name)
        self.ascii().maxlen(253).case_i()

    def validate_pattern(self, val):
        if not self.DOMAIN.fullmatch(val):
            return self.error('err_invalid_domain')
        return super().validate_pattern(val)

    def val(self, val):
        return super().val(val.lower() if isinstance(val, str) and val.isascii() else val)
