from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_Text import GDT_Text


class GDT_I18n(GDT_String):
    """Stored source text. Read a localized value explicitly for display."""

    def translated(self, language=None):
        return self._gdo.translated(self.get_name(), language)


class GDT_I18nText(GDT_I18n, GDT_Text):
    """Multiline version with the normal GDT_Text form and storage."""
