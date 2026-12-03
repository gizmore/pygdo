import tomlkit

from gdo.base.Application import Application
from gdo.base.Cache import Cache
from gdo.base.GDO import GDO
from gdo.base.GDO_GDOTable import GDO_GDOTable
from gdo.base.GDO_Module import GDO_Module
from gdo.base.Logger import Logger
from gdo.base.ModuleLoader import ModuleLoader
from gdo.base.Render import Render
from gdo.base.Result import ResultType
from gdo.base.Util import Arrays, msg, Files, gdo_print


class Installer:

    @classmethod
    async def install_modules(cls, modules: list[GDO_Module], verbose: bool = False, strict: bool = False):
        if verbose:
            gdo_print("Collecting modules and dependencies.")
        modules = cls.modules_with_deps(modules)

        if verbose:
            gdo_print(f"Installing {len(modules)} module entries.")
        tables_by_module = []
        for module in modules:
            tables = cls._install_module_schema(module, verbose)
            if tables is not None:
                tables_by_module.append((module, tables))
            elif strict and module.is_installable():
                raise RuntimeError(f'Installation failed for module {module.get_name}')

        # A bootstrap module may create a table owned by a later module.
        # Register only after the owner has received its database ID.
        for module, tables in tables_by_module:
            try:
                for table in tables:
                    cls.install_gdo_table(table)
            except Exception as ex:
                Logger.exception(ex)
                if strict:
                    raise RuntimeError(f'Table registration failed for module {module.get_name}') from ex

        if verbose:
            gdo_print("Re-Loading installed modules.")
        loader = ModuleLoader.instance()
        loader.load_modules_db(True)
        loader.init_modules(True, True)
        # ``load_modules_db`` imports the freshly installed module, but the
        # running process also needs its methods registered immediately.  In
        # particular, ``safe.install`` must not require a Dog restart before
        # the new module's text commands can be used.
        loader.init_cli()
        cls.migrate_user_settings()

        if verbose:
            gdo_print("Calling module install hooks")
        for module in modules:
            await module.gdo_install()
        return True

    @classmethod
    def migrate_user_settings(cls):
        """Synchronise the settings-key enum after all modules registered it.

        User settings are contributed by many modules but share the one
        ``gdo_usersetting.uset_key`` enum column owned by core.  Creating an
        already existing table cannot extend that enum, so a later module
        install otherwise leaves its new settings impossible to persist.
        """
        from gdo.core.GDO_UserSetting import GDO_UserSetting

        table = GDO_UserSetting.table()
        key = table.column('uset_key')
        # The table can have been created before enabled modules registered
        # their settings.  GDT_Select caches its initial choices, so rebuild
        # this enum from the now complete GDT_UserSetting.KNOWN registry.
        if hasattr(key, '_choices'):
            del key._choices
        Application.db().query(
            f"ALTER TABLE {table.gdo_table_name()} MODIFY COLUMN {key.gdo_column_define()}"
        )

    @classmethod
    def modules_with_deps(cls, modules: list) -> [GDO_Module]:
        loader = ModuleLoader.instance()
        modules.append(loader.load_module_fs('core'))
        deps = Arrays.unique(modules)
        before = len(deps)
        after = 0

        while before != after:
            before = after
            for dep in deps:
                more = dep.gdo_dependencies()
                for name in more:
                    mod = loader.load_module_fs(name)
                    if mod not in deps:
                        deps.append(mod)
            after = len(deps)
        return sorted(deps, key=lambda m: m._priority)

    @classmethod
    def _install_module_schema(cls, module: GDO_Module, verbose: bool = False) -> list[type[GDO]] | None:
        try:
            if not module.is_installable():
                return None
            if verbose:
                print(f"Installing module {Render.bold(module.get_name)}")
            classes = module.gdo_classes()
            for classname in classes:
                if verbose:
                    print(f"[+] Installing table {classname.__name__.lower()}")
                cls.install_gdo(classname)
            for classname in classes:
                cls.install_gdo_fk(classname)
            module = cls.install_module_entry(module)
            ModuleLoader.instance().on_module_installed(module)
            return classes
        except Exception as ex:
            Logger.exception(ex)
            return None

    @classmethod
    def install_module_entry(cls, module: GDO_Module):
        loader = ModuleLoader.instance()
        db = loader.load_module_db(module.get_name)
        if db is not None:
            # vals() clears dirty state.  Reinstalling a previously disabled
            # module must therefore explicitly persist its enabled flag.
            module = db
            module.save_vals({
                'module_enabled': '1',
                'module_priority': str(module._priority),
            })
        else:
            module.vals({
                'module_id': '0',
                'module_name': module.get_name,
                'module_enabled': '1',
                'module_priority': str(module._priority),
                'module_sort': str(module._priority),
            })
            module.all_dirty().soft_replace()

        return module

    @classmethod
    def install_gdo(cls, class_name):
        table = Cache.table_for(class_name)
        return Application.db().create_table(table)

    @classmethod
    def install_gdo_table(cls, class_name: type[GDO]):
        GDO_GDOTable.register_table(class_name)

    @classmethod
    def install_gdo_fk(cls, class_name: str):
        table = Cache.table_for(class_name)
        return Application.db().create_table_fk(table)

    @classmethod
    def migrate_module(cls, module: GDO_Module):
        for class_name in module.gdo_classes():
            table = Cache.table_for(class_name)
            cls.migrate_gdo(table)

    @classmethod
    def migrate_gdo(cls, gdo: GDO):
        db = Application.db()
        restore_from_zzz = False # If error occurs, try to rename zzz table to table
        created_temp = False
        tablename = gdo.gdo_table_name()
        temptable = f"zzz_temp_{tablename}"
        try:
            db.foreign_keys(False)
            # The temporary table is only a data snapshot used to restore
            # columns after recreating the destination schema.  Copying the
            # original CREATE TABLE statement also copies named indexes and
            # constraints; prefixing the table name can then push those names
            # beyond MySQL's 64-character identifier limit.  A CTAS snapshot
            # contains exactly the old columns we need, without constraints.
            db.query(f"CREATE TABLE {temptable} AS SELECT * FROM {tablename} WHERE 0")
            created_temp = True
            if cols := cls.column_names(gdo, temptable):  # something changed?
                columns = ",".join(cols)
                db.query(f"INSERT INTO {temptable} SELECT * FROM {tablename}")  # copy old to zzz
                restore_from_zzz = True  # At this point we can restore on error
                db.drop_table(tablename)  # Drop old
                db.create_table(gdo)  # Create new
                db.query(f"INSERT INTO {tablename} ({columns}) SELECT {columns} FROM {temptable}")  # Copy zzz to new
                # Copy before restoring constraints.  gdo_user.user_link is a
                # self-reference, so a bulk insert can otherwise encounter a
                # linked user before the referenced user has been restored.
                # Adding the FKs afterwards still validates the complete,
                # restored table.
                db.create_table_fk(gdo)  # with FKs
                restore_from_zzz = False
        except Exception as ex:
            Logger.exception(ex)
            if restore_from_zzz:
                db.foreign_keys(False)
                db.drop_table(tablename)  # Remove old temp table
                db.query(f"RENAME TABLE {temptable} TO {tablename}")
                created_temp = False
                db.create_table_fk(gdo)
            raise
        finally:
            if created_temp and not restore_from_zzz:
                db.drop_table(temptable)
            db.foreign_keys(True)

    @classmethod
    def migrate_modules(cls, modules):
        for module in modules:
            cls.migrate_module(module)
        cls.migrate_user_settings()

    @classmethod
    def column_names(cls, gdo, temptable) -> list:

        db = Application.db()

        # Old column names
        query = ('SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS '
                 f"WHERE TABLE_SCHEMA = '{db.db_name}' AND TABLE_NAME = '{temptable}'"
                 )
        result = db.select(query, False)
        old = [row[0] for row in result.iter(ResultType.ROW).fetch_all()]

        # The destination table does not exist yet.  Comparing against the
        # current table here made a removed source column part of the restore
        # INSERT, which fails after the replacement table has been created.
        # The GDO declaration is the destination schema.
        new = list(gdo.columns().keys())
        if old == new:
            return []
        return [column for column in new if column in old]

    @classmethod
    def wipe(cls, module: GDO_Module):
        db = Application.db()
        try:
            db.foreign_keys(False)
            cls.wipe_configuration(module)
            for klass in reversed(module.gdo_classes()):
                db.drop_table(klass.table().gdo_table_name())
            db.foreign_keys(True)
            module.set_val('module_enabled', '0')
            module.delete()
        except Exception as ex:
            Logger.exception(ex)
            raise
        finally:
            db.foreign_keys(True)

    @classmethod
    def wipe_configuration(cls, module: GDO_Module):
        """Remove every configuration row owned by *module* before wiping it.

        Module values are tied directly to the module row.  Method values are
        tied to the method registry instead, and user settings only carry their
        setting key.  Foreign keys are deliberately disabled during a wipe so
        that module tables can be dropped in any order; consequently all three
        groups must be removed explicitly.
        """
        from gdo.base.GDO_ModuleVal import GDO_ModuleVal
        from gdo.core.GDO_Method import GDO_Method
        from gdo.core.GDO_MethodValChannel import GDO_MethodValChannel
        from gdo.core.GDO_MethodValChannelBlob import GDO_MethodValChannelBlob
        from gdo.core.GDO_MethodValServer import GDO_MethodValServer
        from gdo.core.GDO_MethodValServerBlob import GDO_MethodValServerBlob
        from gdo.core.GDO_MethodValUser import GDO_MethodValUser
        from gdo.core.GDO_MethodValUserBlob import GDO_MethodValUserBlob
        from gdo.core.GDO_UserSetting import GDO_UserSetting

        GDO_ModuleVal.table().delete_by_vals({'mv_module': module.get_id()})

        # Delete the method overrides.  Keep registry rows: long-lived Dog
        # method instances cache their method ID, and the registry itself is
        # shared metadata rather than module configuration.
        method_prefix = GDO_Method.quote(f'{module.get_name}.%')
        methods = GDO_Method.table().all(f'm_name LIKE {method_prefix}')
        method_value_tables = (
            GDO_MethodValChannel,
            GDO_MethodValChannelBlob,
            GDO_MethodValServer,
            GDO_MethodValServerBlob,
            GDO_MethodValUser,
            GDO_MethodValUserBlob,
        )
        for method in methods:
            for table in method_value_tables:
                table.table().delete_by_vals({'mv_method': method.get_id()})

        # User configuration and user settings share gdo_usersetting.  Keys
        # are globally unique by convention, so removing this module's keys
        # resets its users to the field initials on a later reinstall.
        for gdt in (*module.gdo_user_config(), *module.gdo_user_settings()):
            if gdt is not None:
                GDO_UserSetting.table().delete_by_vals({'uset_key': gdt.get_name()})

    @classmethod
    def load_provider_toml(cls):
        path = Application.file_path('gdo/base/res/deps.toml')
        content = Files.get_contents(path)
        return tomlkit.loads(content)

    @classmethod
    def get_repo_info(cls, module: GDO_Module):
        return cls.load_provider_toml()[module.get_name]

    @classmethod
    def wipe_all(cls, database: str = None):
        database = Application.config('db.name') if database is None else database
        Application.db().query(f"DROP DATABASE {database}")
        Application.db().query(f"CREATE DATABASE {database}")
        Application.db().query(f"USE {database}")
