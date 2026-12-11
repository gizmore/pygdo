import asyncio
import json
import re
from collections import defaultdict

from gdo.base.Application import Application
from gdo.base.Logger import Logger
from gdo.base.Method import Method
from gdo.base.Util import module_enabled
from gdo.core.GDT_String import GDT_String
from gdo.language.GDO_I18n import GDO_I18n
from gdo.language.GDO_Language import GDO_Language
from gdo.language.WithTranslation import WithTranslation
from gdo.language.method.ipc_translate import ipc_translate


class ipc_translate_batch(Method):
    @classmethod
    def gdo_trigger(cls):
        return ''

    def gdo_method_hidden(self):
        return True

    def gdo_transactional(self):
        return False

    def gdo_parameters(self):
        return [GDT_String('refs').ascii().maxlen(65535).not_null().positional()]

    async def gdo_execute(self):
        if Application.IS_DOG and self._env_user.is_system() and module_enabled('translate'):
            await self.translate_batch(self.param_val('refs'))
        return self.empty()

    @classmethod
    async def translate_batch(cls, payload):
        from gdo.translate.GTranslate import GTranslate, GTranslateError
        from gdo.translate.module_translate import module_translate

        try:
            refs = json.loads(payload)
        except (ValueError, TypeError):
            return
        if not isinstance(refs, list) or not 1 <= len(refs) <= 32:
            return
        if not (api_key := module_translate.instance().cfg_google_api_key()):
            return
        targets = {row.get_id() for row in
                   GDO_Language.table().select().where('lang_supported=1').nocache().exec()}
        jobs = cls.collect_jobs(refs, targets)

        async def translate(source, target, entries):
            try:
                results = await asyncio.wait_for(
                    GTranslate.translate_many([entry[2] for entry in entries],
                                              source=source, target=target, api_key=api_key), timeout=5)
            except (TimeoutError, GTranslateError):
                Logger.warning(f'Automatic batch translation unavailable for {source} → {target}.')
                return ()
            return [(row, identity, source, text, target, result.text)
                    for (row, identity, text), result in zip(entries, results)]

        requests = [(source, target, entries) for (source, target), entries in jobs.items()]
        for offset in range(0, len(requests), 4):
            # Only API calls run concurrently; writes use the Dog DB connection in sequence.
            for results in await asyncio.gather(*(translate(*job) for job in requests[offset:offset + 4])):
                for args in results:
                    ipc_translate.store(*args)

    @staticmethod
    def collect_jobs(refs, targets):
        table = GDO_I18n.table()
        jobs = defaultdict(list)
        seen = set()
        for ref in refs:
            if not isinstance(ref, list) or len(ref) != 4 or not all(isinstance(part, str) for part in ref):
                continue
            table_id, object_key, field, revision = ref
            if (not re.fullmatch(r'[1-9][0-9]{0,9}', table_id) or len(object_key) > 768
                    or not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]{0,63}', field)):
                continue
            if tuple(ref) in seen:
                continue
            seen.add(tuple(ref))
            identity = {'i18n_table': table_id, 'i18n_object': object_key, 'i18n_field': field}
            query = table.select().nocache()
            for key, value in identity.items():
                query.where(f'{key}={table.quote(value)}')
            rows = {row.gdo_val('i18n_lang'): row for row in query.exec()}
            original = next((row for row in rows.values() if row.gdo_val('i18n_is_source') == '1'), None)
            if not original:
                continue
            text = original.gdo_val('i18n_text')
            source = original.gdo_val('i18n_lang')
            missing = targets.difference(rows)
            if (not missing or not text.strip() or WithTranslation.translation_revision(text) != revision
                    or not (owner := ipc_translate.resolve_owner(table_id, object_key, field))):
                continue
            for target in sorted(missing):
                jobs[source, target].append((owner, identity, text))
        return jobs
