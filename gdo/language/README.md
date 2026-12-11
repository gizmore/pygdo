# Language

Provides languages and reusable translated text records for PyGDO modules.

# Language (For Humans)

## GDOs

Modules can store a text in several languages under the same named resource.
When a requested translation is missing, they may use a fallback language.

# Language (For ALs)

## GDOs

`GDO_LangText` stores a text per namespace, resource key and ISO language.
Its composite primary key prevents duplicate translations. The `put` helper
writes a translation and `lookup` returns a requested translation, then an
optional fallback, or `None` if neither exists. Callers control resource keys,
access permissions and transaction boundaries.

`GDO_LangText.put` and `WithTranslation.set_translation` accept an optional
`machine_translated_src_lang`, for example `de`. Manual translations leave it
empty. Existing translations are not assigned a guessed source on migration.

`WithTranslation` records the request language as the original language the
first time each `GDT_I18n` field gets non-blank text. Edits preserve that language
and invalidate the derived translations. With the optional `translate` module
enabled, creating records also queues one batch after commit for the supported
target languages. Related creates can share the batch, as with a poll and its
choices. The worker groups source texts by language pair. Reading a missing
translation still returns the original immediately and queues that target.
Both paths pass the recorded source explicitly and discard outdated results.
Migrate the `language` schema before deploying these writes. Older i18n
entries without a recorded original remain readable; a source is recorded for
them the next time their original field is edited.
