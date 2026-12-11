import asyncio
import json

from gdo.base.Application import Application
from gdo.base.Exceptions import GDOException
from gdo.base.GDO_GDOTable import GDO_GDOTable
from gdo.base.Logger import Logger
from gdo.base.Method import Method
from gdo.base.Util import module_enabled
from gdo.core.GDT_String import GDT_String
from gdo.core.GDT_UInt import GDT_UInt
from gdo.language.GDO_I18n import GDO_I18n
from gdo.language.GDO_Language import GDO_Language
from gdo.language.WithTranslation import WithTranslation


class ipc_translate(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_method_hidden(self):
        return True

    def gdo_transactional(self):
        return False

    def gdo_parameters(self):
        return [
            GDT_UInt('table_id').min(1).not_null().positional(),
            GDT_String('object_key').ascii().maxlen(768).not_null().positional(),
            GDT_String('field').ascii().maxlen(64).not_null().positional(),
            GDT_String('target').ascii().maxlen(2).not_null().positional(),
            GDT_String('revision').ascii().maxlen(64).not_null().positional(),
        ]

    async def gdo_execute(self):
        if Application.IS_DOG and self._env_user.is_system() and module_enabled('translate'):
            await self.translate(*(self.param_val(name) for name in
                                   ('table_id', 'object_key', 'field', 'target', 'revision')))
        return self.empty()

    @staticmethod
    async def translate(table_id, object_key, field, target, revision):
        from gdo.translate.GTranslate import GTranslate, GTranslateError
        from gdo.translate.module_translate import module_translate

        supported = GDO_Language.table().get_by_id(target)
        if not supported or supported.gdo_val('lang_supported') != '1':
            return
        if not (api_key := module_translate.instance().cfg_google_api_key()):
            return
        identity = {'i18n_table': table_id, 'i18n_object': object_key, 'i18n_field': field}
        table = GDO_I18n.table()
        source_key = {**identity, 'i18n_is_source': '1'}
        target_key = {**identity, 'i18n_lang': target}
        original = table.get_by_vals(source_key)
        if not original or table.get_by_vals(target_key):
            return
        source = original.gdo_val('i18n_lang')
        text = original.gdo_val('i18n_text')
        if source == target or not text.strip() or WithTranslation.translation_revision(text) != revision:
            return
        if not (row := ipc_translate.resolve_owner(table_id, object_key, field)):
            return
        try:
            translated = await asyncio.wait_for(
                GTranslate.translate(text, source=source, target=target, api_key=api_key), timeout=5)
        except (TimeoutError, GTranslateError):
            Logger.warning(f'Automatic translation unavailable for {source} → {target}.')
            return
        ipc_translate.store(row, identity, source, text, target, translated.text)

    @staticmethod
    def resolve_owner(table_id, object_key, field):
        if not (registered := GDO_GDOTable.table().get_by_aid(table_id)):
            return
        model = registered.get_ref_table()
        if not isinstance(model, WithTranslation) or field not in model.translation_fields():
            return
        try:
            ids = json.loads(object_key)
        except ValueError:
            return
        if (not isinstance(ids, list) or len(ids) != len(tuple(model.get_pk_columns()))
                or not all(isinstance(part, str) for part in ids)):
            return
        return model.get_by_id(*ids)

    @staticmethod
    def store(row, identity, source, text, target, translated):
        if not translated.strip():
            return

        table = GDO_I18n.table()
        source_key = {**identity, 'i18n_is_source': '1'}
        target_key = {**identity, 'i18n_lang': target}
        field = identity['i18n_field']
        db = Application.db()
        db.begin()
        try:
            owner = row.translation_owner(lock=True)
            current = table.get_by_vals(source_key) if owner else None
            if (not current or current.gdo_val('i18n_lang') != source
                    or current.gdo_val('i18n_text') != text or owner.gdo_val(field) != text
                    or table.get_by_vals(target_key)):
                db.rollback()
                return
            owner.set_translation(field, target, translated, overwrite=False,
                                  machine_translated_src_lang=source)
            db.commit()
        except GDOException:
            db.rollback()
            return
        except Exception:
            db.rollback()
            raise
        owner.on_translation_changed(field)
