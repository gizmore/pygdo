import re

from gdo.core.GDT_String import GDT_String


class GDT_TranslationSource(GDT_String):
    """Optional source-language tag reported by a translation provider."""

    def __init__(self):
        super().__init__('machine_translated_src_lang')
        self.ascii().case_s().maxlen(35)

    @staticmethod
    def normalize(language: str | None) -> str | None:
        if not isinstance(language, str):
            return None
        language = language.strip().lower()
        if (len(language) <= 35 and language not in ('auto', 'und')
                and re.fullmatch(r'[a-z]{2,3}(?:-[a-z0-9]{1,8})*', language)):
            return language
        return None
