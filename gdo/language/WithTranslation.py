import json
import re
from copy import copy

from gdo.base.Application import Application
from gdo.base.Exceptions import GDOException
from gdo.base.GDO_GDOTable import GDO_GDOTable
from gdo.language.GDO_I18n import GDO_I18n
from gdo.language.GDT_I18n import GDT_I18n


class WithTranslation:
    @classmethod
    def translation_table_id(cls):
        row = GDO_GDOTable.table().get_by_vals({
            'gdot_module': cls.gdo_module().get_id(), 'gdot_name': cls.__name__,
        })
        return row.get_id() if row else None

    def translation_object_key(self):
        # Encode the individual PK columns without relying on a separator.
        key = json.dumps(self.get_ids(), ensure_ascii=True, separators=(',', ':'))
        if len(key) > 768:
            raise ValueError('Translation object key exceeds 768 ASCII characters')
        return key

    @staticmethod
    def translation_language(language=None):
        iso = (language or Application.get_lang_iso()).lower()
        if not re.fullmatch(r'[a-z]{2}', iso):
            raise ValueError('Expected a two-letter language code')
        return iso

    @classmethod
    def translations_for(cls, objects, language=None):
        """Fetch the selected language in one query for a batch of objects."""
        keys = {obj.translation_object_key() for obj in objects if obj.is_persisted()}
        if not keys or not (table_id := cls.translation_table_id()):
            return {}
        table = GDO_I18n.table()
        quoted = ','.join(table.quote(key) for key in sorted(keys))
        iso = table.quote(cls.translation_language(language))
        query = table.select().where(f'i18n_table={table.quote(table_id)} AND i18n_lang={iso}'
                                     f' AND i18n_object IN ({quoted})')
        translations = {}
        for row in query.nocache().exec():
            translations.setdefault(row.gdo_val('i18n_object'), {})[row.gdo_val('i18n_field')] = row.gdo_val('i18n_text')
        return translations

    def translations(self, language=None):
        if not self.is_persisted():
            return {}
        return self.translations_for((self,), language).get(self.translation_object_key(), {})

    def translated(self, field, language=None, *, translations=None):
        if translations is None:
            translations = self.translations(language)
        return translations.get(field, self.gdo_val(field))

    def set_translation(self, field, language, text, *, overwrite=True):
        descriptor = self.column(field, False)
        if not isinstance(descriptor, GDT_I18n):
            raise ValueError(f'Not a translatable field: {field}')
        if not self.is_persisted() or not (table_id := self.translation_table_id()):
            raise ValueError('Translations require a persisted object in a registered table')
        identity = {
            'i18n_table': table_id, 'i18n_object': self.translation_object_key(),
            'i18n_field': field, 'i18n_lang': self.translation_language(language),
        }
        table = GDO_I18n.table()
        if text is None or not text.strip():
            if overwrite:
                table.delete_by_vals(identity)
            return
        value = copy(descriptor).val(text)
        if not value.validated():
            raise GDOException(value.render_error())
        text = value.get_val()
        if row := table.get_by_vals(identity):
            if overwrite and row.gdo_val('i18n_text') != text:
                row.save_val('i18n_text', text)
        else:
            table.blank({**identity, 'i18n_text': text}).insert()

    def gdo_after_delete(self, gdo):
        super().gdo_after_delete(gdo)
        if table_id := self.translation_table_id():
            GDO_I18n.table().delete_by_vals({
                'i18n_table': table_id, 'i18n_object': self.translation_object_key(),
            })
