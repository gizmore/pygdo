import json
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from gdo.base.Application import Application
from gdo.base.GDO_GDOTable import GDO_GDOTable
from gdo.language.GDO_I18n import GDO_I18n
from gdo.language.GDO_Language import GDO_Language
from gdo.language.WithTranslation import WithTranslation
from gdo.language.method.ipc_translate import ipc_translate
from gdo.language.method.ipc_translate_batch import ipc_translate_batch


def record(**values):
    return Mock(gdo_val=Mock(side_effect=values.get))


class LazyTranslationTest(TestCase):
    def test_related_objects_flush_as_one_batch_after_commit(self):
        refs = [('12', '["3"]', 'title', 'rev1'), ('13', '["8"]', 'choice', 'rev2')]
        with (patch.object(Application, 'is_unit_test', return_value=False),
              patch.object(Application, 'transaction_depth', return_value=1),
              patch.object(Application, 'defer_after_commit') as defer,
              patch('gdo.language.WithTranslation.module_enabled', return_value=True),
              patch('gdo.language.WithTranslation.IPC.send_to_dog') as send):
            with WithTranslation.batch_created_translations():
                WithTranslation._creation_batch.get().append(refs[0])
                with WithTranslation.batch_created_translations():
                    WithTranslation._creation_batch.get().append(refs[1])
                defer.assert_not_called()
            defer.assert_called_once()
            _, event, (payload,) = defer.call_args.args
            self.assertEqual('language.ipc_translate_batch', event)
            self.assertEqual([list(ref) for ref in refs], json.loads(payload))
            send.assert_not_called()

    def test_existing_source_language_is_kept_on_edit(self):
        source = record(i18n_lang='de', i18n_text='Hallo')
        table = Mock(get_by_vals=Mock(return_value=source))
        obj = WithTranslation()
        obj.translation_table_id = Mock(return_value='12')
        obj.translation_object_key = Mock(return_value='["3"]')
        with (patch.object(GDO_I18n, 'table', return_value=table),
              patch.object(obj, 'delete_derived_translations') as delete):
            self.assertEqual('de', obj.remember_translation_source('title', 'Guten Tag', 'en', invalidate=True))
        source.save_val.assert_called_once_with('i18n_text', 'Guten Tag')
        delete.assert_called_once_with(table, {
            'i18n_table': '12', 'i18n_object': '["3"]', 'i18n_field': 'title',
        })
        table.blank.assert_not_called()

    def test_read_only_enqueues_missing_target_even_when_source_is_returned_first(self):
        obj = Mock(is_persisted=Mock(return_value=True), translation_object_key=Mock(return_value='["3"]'))
        source = record(i18n_object='["3"]', i18n_field='title', i18n_lang='de',
                        i18n_is_source='1', i18n_text='Hallo')
        translated = record(i18n_object='["3"]', i18n_field='title', i18n_lang='en', i18n_text='Hello')
        with (patch.object(WithTranslation, 'translation_table_id', return_value='12'),
              patch.object(GDO_I18n, 'table') as table,
              patch.object(Application, 'is_unit_test', return_value=False),
              patch('gdo.language.WithTranslation.module_enabled', return_value=True),
              patch.object(WithTranslation, 'queue_translation') as queue):
            table.return_value.quote.side_effect = lambda value: repr(value)
            query = table.return_value.select.return_value.where.return_value.nocache.return_value
            query.exec.return_value = [source, translated]
            self.assertEqual({'["3"]': {'title': 'Hello'}}, WithTranslation.translations_for([obj], 'en'))
            queue.assert_not_called()
            query.exec.return_value = [source]
            self.assertEqual({}, WithTranslation.translations_for([obj], 'en'))
        queue.assert_called_once_with(('12', '["3"]', 'title', 'en', WithTranslation.translation_revision('Hallo')))


class TranslationWorkerTest(IsolatedAsyncioTestCase):
    async def test_batch_sends_poll_texts_together_to_every_missing_supported_target(self):
        owners = [Mock() for _ in range(3)]
        fields = [('12', '["3"]', 'title', 'Frage?'), ('13', '["8"]', 'choice', 'Ja'),
                  ('13', '["9"]', 'choice', 'Nein')]
        refs = [(table, key, field, WithTranslation.translation_revision(text))
                for table, key, field, text in fields]
        source_rows = [[record(i18n_lang='de', i18n_is_source='1', i18n_text=text)]
                       for _, _, _, text in fields]
        source_rows[1].append(record(i18n_lang='fr', i18n_text='Oui'))
        with (patch.object(GDO_I18n, 'table') as table,
              patch.object(GDO_Language, 'table') as languages,
              patch.object(ipc_translate, 'resolve_owner', side_effect=owners),
              patch.object(ipc_translate, 'store') as store,
              patch('gdo.translate.module_translate.module_translate.instance') as provider,
              patch('gdo.translate.GTranslate.GTranslate.translate_many', new_callable=AsyncMock) as translate):
            query = Mock()
            query.where.return_value = query
            query.exec.side_effect = source_rows
            table.return_value.select.return_value.nocache.return_value = query
            languages.return_value.select.return_value.where.return_value.nocache.return_value.exec.return_value = [
                Mock(get_id=Mock(return_value=iso)) for iso in ('de', 'en', 'fr')]
            provider.return_value.cfg_google_api_key.return_value = 'test'
            translate.side_effect = lambda texts, **kwargs: [Mock(text='translated') for _ in texts]
            await ipc_translate_batch.translate_batch(json.dumps(refs))
        requests = {call.kwargs['target']: call.args[0] for call in translate.await_args_list}
        self.assertEqual({'en': ['Frage?', 'Ja', 'Nein'], 'fr': ['Frage?', 'Nein']}, requests)
        self.assertTrue(all(call.kwargs['source'] == 'de' for call in translate.await_args_list))
        self.assertEqual(5, store.call_count)

    async def test_source_is_explicit_and_stale_results_are_discarded(self):
        source = record(i18n_lang='de', i18n_text='Hallo')
        supported = record(lang_supported='1')
        owner = record(title='Hallo')
        model = WithTranslation()
        model.translation_fields = Mock(return_value=('title',))
        model.get_pk_columns = Mock(return_value=(object(),))
        model.get_by_id = Mock(return_value=Mock(translation_owner=Mock(return_value=owner)))
        registered = Mock(get_ref_table=Mock(return_value=model))
        revision = WithTranslation.translation_revision('Hallo')
        with (patch.object(GDO_I18n, 'table') as table,
              patch.object(GDO_Language, 'table') as languages,
              patch.object(GDO_GDOTable, 'table') as registry,
              patch('gdo.translate.module_translate.module_translate.instance') as provider,
              patch('gdo.translate.GTranslate.GTranslate.translate', new_callable=AsyncMock) as translate,
              patch.object(Application, 'db') as db):
            languages.return_value.get_by_id.return_value = supported
            registry.return_value.get_by_aid.return_value = registered
            provider.return_value.cfg_google_api_key.return_value = 'test'
            translate.return_value = Mock(text='Hello', source_language='fr')
            lookup = table.return_value.get_by_vals
            lookup.side_effect = [source, None, source, None]
            await ipc_translate.translate('12', '["3"]', 'title', 'en', revision)
            translate.assert_awaited_once_with('Hallo', source='de', target='en', api_key='test')
            owner.set_translation.assert_called_once_with(
                'title', 'en', 'Hello', overwrite=False, machine_translated_src_lang='de')
            db.return_value.commit.assert_called_once()

            owner.set_translation.reset_mock()
            lookup.side_effect = [source, None, record(i18n_lang='de', i18n_text='Geändert')]
            await ipc_translate.translate('12', '["3"]', 'title', 'en', revision)
            owner.set_translation.assert_not_called()
            db.return_value.rollback.assert_called_once()

    async def test_ipc_rejects_non_system_users(self):
        method = ipc_translate.__new__(ipc_translate)
        method._env_user = Mock(is_system=Mock(return_value=False))
        with (patch.object(Application, 'IS_DOG', True),
              patch.object(method, 'translate', new_callable=AsyncMock) as translate,
              patch.object(method, 'empty')):
            await method.gdo_execute()
        translate.assert_not_awaited()
