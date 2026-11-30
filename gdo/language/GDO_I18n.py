from gdo.base.GDO import GDO
from gdo.core.GDT_Char import GDT_Char
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_Text import GDT_Text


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
        ]
