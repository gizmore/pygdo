import hashlib
import json
import re
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy
from threading import Lock
from time import monotonic

from gdo.base.Application import Application
from gdo.base.Exceptions import GDOException
from gdo.base.GDO_GDOTable import GDO_GDOTable
from gdo.base.IPC import IPC
from gdo.base.Util import module_enabled
from gdo.language.GDO_I18n import GDO_I18n
from gdo.language.GDT_I18n import GDT_I18n
from gdo.language.GDT_TranslationSource import GDT_TranslationSource


class WithTranslation:
    _translation_pending = OrderedDict()
    _translation_pending_lock = Lock()
    _creation_batch = ContextVar('i18n_creation_batch', default=None)

    @classmethod
    @contextmanager
    def batch_created_translations(cls):
        """Collect related creates (for example a poll and all its choices)."""
        if cls._creation_batch.get() is not None:
            yield
            return
        refs = []
        token = cls._creation_batch.set(refs)
        try:
            yield
        finally:
            cls._creation_batch.reset(token)
        cls.queue_created_translations(refs)

    @staticmethod
    def queue_created_translations(refs):
        if not refs or Application.is_unit_test() or not module_enabled('translate'):
            return
        for offset in range(0, len(refs), 32):
            payload = json.dumps(refs[offset:offset + 32], ensure_ascii=True, separators=(',', ':'))
            if Application.transaction_depth():
                Application.defer_after_commit(IPC.send_to_dog, 'language.ipc_translate_batch', (payload,))
            else:
                IPC.send_to_dog('language.ipc_translate_batch', (payload,))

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
        language = cls.translation_language(language)
        iso = table.quote(language)
        lazy = not Application.is_unit_test() and module_enabled('translate')
        selected = f'(i18n_lang={iso} OR i18n_is_source=1)' if lazy else f'i18n_lang={iso}'
        query = table.select().where(f'i18n_table={table.quote(table_id)} AND {selected}'
                                     f' AND i18n_object IN ({quoted})')
        translations = {}
        sources = []
        for row in query.nocache().exec():
            key, field, iso = (row.gdo_val(column) for column in ('i18n_object', 'i18n_field', 'i18n_lang'))
            text = row.gdo_val('i18n_text')
            if iso == language:
                translations.setdefault(key, {})[field] = text
            elif lazy and row.gdo_val('i18n_is_source') == '1' and text.strip():
                sources.append((key, field, text))
        for key, field, text in sources:
            if field not in translations.get(key, {}):
                cls.queue_translation((table_id, key, field, language, cls.translation_revision(text)))
        return translations

    @staticmethod
    def translation_revision(text):
        return hashlib.sha256(text.encode()).hexdigest()

    @classmethod
    def queue_translation(cls, args):
        if Application.transaction_depth():
            Application.defer_after_commit(cls.queue_translation, args)
            return
        now = monotonic()
        with cls._translation_pending_lock:
            pending = cls._translation_pending
            if pending.get(args, 0) > now:
                return
            pending[args] = now + 30
            pending.move_to_end(args)
            if len(pending) > 1024:
                pending.popitem(last=False)
        IPC.send_to_dog('language.ipc_translate', args)

    def translations(self, language=None):
        if not self.is_persisted():
            return {}
        return self.translations_for((self,), language).get(self.translation_object_key(), {})

    def translated(self, field, language=None, *, translations=None):
        if translations is None:
            translations = self.translations(language)
        return translations.get(field, self.gdo_val(field))

    def remember_translation_source(self, field, text, first_language, *, invalidate=False):
        """Record the first source language for a field; caller serializes edits."""
        if not (table_id := self.translation_table_id()):
            return None
        table = GDO_I18n.table()
        identity = {'i18n_table': table_id, 'i18n_object': self.translation_object_key(), 'i18n_field': field}
        original = table.get_by_vals({**identity, 'i18n_is_source': '1'})
        if original:
            if original.gdo_val('i18n_text') != (text or ''):
                original.save_val('i18n_text', text or '')
        if invalidate:
            self.delete_derived_translations(table, identity)
        if original:
            return original.gdo_val('i18n_lang')
        if not isinstance(text, str) or not text.strip():
            return None
        first_language = self.translation_language(first_language)
        # Older rows have unknown provenance. The first explicitly supplied
        # source replaces any old translation under the same language key.
        identity['i18n_lang'] = first_language
        values = {'i18n_text': text, 'i18n_is_source': '1', 'machine_translated_src_lang': None}
        if row := table.get_by_vals(identity):
            row.save_vals(values)
        else:
            table.blank({**identity, **values}).insert()
        return first_language

    @staticmethod
    def delete_derived_translations(table, identity):
        query = table.delete_query().where('i18n_is_source IS NULL')
        for key, value in identity.items():
            query.where(f'{key}={table.quote(value)}')
        query.exec()

    def translation_fields(self):
        return tuple(name for name, field in self.columns().items() if isinstance(field, GDT_I18n))

    def translation_owner(self, *, lock=False):
        query = self.table().select().where(self.pk_where()).first().nocache()
        if lock:
            query.for_update()
        result = query.exec()
        try:
            return result.fetch_object()
        finally:
            result.close()

    def gdo_after_create(self, gdo):
        super().gdo_after_create(gdo)
        refs = []
        for field in self.translation_fields():
            text = self.gdo_val(field)
            source = self.remember_translation_source(field, text, Application.get_lang_iso())
            if source and isinstance(text, str) and text.strip():
                refs.append((self.translation_table_id(), self.translation_object_key(), field,
                             self.translation_revision(text)))
        if (batch := self._creation_batch.get()) is None:
            self.queue_created_translations(refs)
        else:
            batch.extend(refs)

    def gdo_before_update(self, gdo):
        super().gdo_before_update(gdo)
        fields = tuple(field for field in self.translation_fields() if self._all_dirty or field in self._dirty)
        self._changed_translation_fields = ()
        if fields and (previous := self.translation_owner(lock=bool(Application.transaction_depth()))):
            self._changed_translation_fields = tuple(
                field for field in fields if self.gdo_val(field) != previous.gdo_val(field))

    def gdo_after_update(self, gdo):
        super().gdo_after_update(gdo)
        for field in self._changed_translation_fields:
            self.remember_translation_source(field, self.gdo_val(field), Application.get_lang_iso(), invalidate=True)
            self.on_translation_changed(field)

    def on_translation_changed(self, field):
        """Invalidate any module-specific display caches after a write."""

    def set_translation(self, field, language, text, *, overwrite=True, machine_translated_src_lang=None):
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
                self.delete_derived_translations(table, identity)
            return
        value = copy(descriptor).val(text)
        if not value.validated():
            raise GDOException(value.render_error())
        values = {
            'i18n_text': value.get_val(),
            'machine_translated_src_lang': GDT_TranslationSource.normalize(machine_translated_src_lang),
        }
        if row := table.get_by_vals(identity):
            if (overwrite and row.gdo_val('i18n_is_source') != '1'
                    and any(row.gdo_val(key) != val for key, val in values.items())):
                row.save_vals(values)
        else:
            table.blank({**identity, **values}).insert()

    def gdo_after_delete(self, gdo):
        super().gdo_after_delete(gdo)
        if table_id := self.translation_table_id():
            GDO_I18n.table().delete_by_vals({
                'i18n_table': table_id, 'i18n_object': self.translation_object_key(),
            })
