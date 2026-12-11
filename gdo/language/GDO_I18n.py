from gdo.base.GDO import GDO
from gdo.core.GDT_Bool import GDT_Bool
from gdo.core.GDT_Char import GDT_Char
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_Text import GDT_Text
from gdo.core.GDT_Unique import GDT_Unique
from gdo.language.GDT_TranslationSource import GDT_TranslationSource


class GDO_I18n(GDO):
    """One translation per registered table, object, field and language."""

    def gdo_cached(self):
        return False

    def gdo_columns(self):
        from gdo.core.GDT_TableName import GDT_TableName

        return [
            GDT_TableName('i18n_table').primary().cascade_delete(),
            GDT_String('i18n_object').ascii().case_s().maxlen(768).primary(),
            GDT_String('i18n_field').ascii().case_s().maxlen(64).primary(),
            GDT_Char('i18n_lang').ascii().case_s().maxlen(2).primary(),
            GDT_Text('i18n_text').maxlen(16383).not_null(),
            GDT_Bool('i18n_is_source'),
            GDT_TranslationSource(),
            # SQL UNIQUE allows multiple NULLs, but only one source marker.
            GDT_Unique('i18n_source_identity').unique_columns(
                'i18n_table', 'i18n_object', 'i18n_field', 'i18n_is_source'),
        ]
