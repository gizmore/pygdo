import hashlib
from typing import TYPE_CHECKING

from gdo.base.Application import Application
from gdo.base.LazyImporter import LazyImporter
from gdo.base.WithPygdo import WithPygdo

if TYPE_CHECKING:
    from gdo.base.GDO import GDO

import mysql.connector
from mysql.connector import ProgrammingError, DatabaseError, IntegrityError, FieldFlag, FieldType
from mysql.connector.conversion import MySQLConverter

from gdo.base.Exceptions import GDODBException
from gdo.base.Logger import Logger
from gdo.base.Result import Result


class NopeConverter(MySQLConverter):
    def row_to_python(self, row, desc):
        return tuple(
            None if v is None else
            v.decode('charmap') if desc[i][7] & FieldFlag.BINARY
            else v.decode()
            for i, v in enumerate(row)
        )


class Database(WithPygdo):
    supports_native_delete_cascade = True
    cascade_placeholder = '%s'

    db_host: str
    db_name: str
    username: str
    password: str
    locks: list[str]

    def __init__(self, host, name, user, pw):
        self.link = None
        self.db_host = host
        self.db_name = name
        self.username = user
        self.password = pw
        self.locks = []

    def __del__(self):
        if self.link:
            self.link.close()
            self.link = None

    def get_link(self):
        if self.link is None:
            self.link = mysql.connector.connect(
                host=self.db_host,
                user=self.username,
                password=self.password,
                converter_class=NopeConverter,
                auth_plugin='mysql_native_password',

            )
            self.link.autocommit = True
            self.link.database = self.db_name
            self.query('SET NAMES utf8mb4')
            self.query("SET time_zone = '+00:00'")
            self.query("SET interactive_timeout=78000")
            self.query("SET wait_timeout=78000")
        return self.link

    def reconnect(self):
        self.link = None

    def insert_id(self) -> str:
        return self.get_link().insert_id()

    def query(self, query: str, debug: bool = False):
        try:
            link = self.get_link()
            #PYPP#START#
            self.application().DB_WRITES += 1
            self.debug_query(query, debug)
            #PYPP#END#
            cursor = self.cursor(False)
            cursor.execute(query)
            return cursor
        except (ProgrammingError, DatabaseError, IntegrityError) as ex:
            Logger.exception(ex, "Database.query")
            raise GDODBException(ex.msg, query)

    def select(self, query: str, dictionary: bool = True, gdo: 'GDO' = None, debug: bool = False):
        try:
            #PYPP#START#
            self.application().DB_READS += 1
            self.debug_query(query, debug)
            #PYPP#END#
            cursor = self.cursor(dictionary)
            cursor.execute(query)
            return Result(cursor, gdo)
        except (ProgrammingError, DatabaseError, IntegrityError) as ex:
            raise GDODBException(ex.msg, query)

    #PYPP#START#
    def debug_query(self, query: str, debug: bool = False):
        level = Application.config('debug.db')
        if level != '0' or debug:
            self.util('msg')('%s', (query,), no_log=True)
            Logger.debug("#" + str(Application.DB_READS + Application.DB_WRITES) + ": " + query)
            if level == '2':
                traceback = LazyImporter.import_once('import traceback')
                Logger.debug("".join(traceback.format_stack()))
    #PYPP#END#

    def cursor(self, dictionary=True):
        return self.get_link().cursor(dictionary=dictionary, buffered=True)

    def create_table(self, gdo: 'GDO'):
        cols = []
        prim = []
        for name, gdt in gdo.columns().items():
            if define := gdt.gdo_column_define():
                cols.append(define)
                if gdt.is_primary():
                    prim.append(name)
        if prim:
            primary = ",".join(prim)
            cols.append(f"PRIMARY KEY ({primary})")
        engine = gdo.gdo_table_engine()
        query = f"CREATE TABLE IF NOT EXISTS {gdo.gdo_table_name()} (" + ",\n".join(cols) + f") ENGINE = {engine}"
        self.query(query)

    @staticmethod
    def constraint_name(kind: str, table_name: str, column_name: str) -> str:
        """Return a stable, readable MySQL-safe constraint name.

        MySQL accepts identifiers up to 64 characters.  Keep ordinary names
        useful in schema inspection, but retain uniqueness for long names by
        replacing their tail with an MD5 digest of the complete name.
        """
        name = f"GDO__{kind}__{table_name}__{column_name}"
        if len(name) <= 64:
            return name
        return f"{name[:30]}__{hashlib.md5(name.encode()).hexdigest()}"

    def create_table_fk(self, gdo: 'GDO'):
        from gdo.core.GDT_Unique import GDT_Unique
        Application.db().foreign_keys(False)
        self.delete_all_fk(gdo)
        Application.db().foreign_keys(True)
        for name, gdt in gdo.columns().items():
            if fk := gdt.column_define_fk():
                cn = self.constraint_name('FK', gdo.gdo_table_name(), name)
                self.query(f"ALTER TABLE {gdo.gdo_table_name()} ADD CONSTRAINT {cn} {fk}")
            if gdt.is_unique():
                cn = self.constraint_name('UNIQUE', gdo.gdo_table_name(), name)
                self.query(f"ALTER TABLE {gdo.gdo_table_name()} ADD CONSTRAINT {cn} UNIQUE({name})")
            if isinstance(gdt, GDT_Unique):
                cn = self.constraint_name('UNIQUE', gdo.gdo_table_name(), name)
                self.query(f"ALTER TABLE {gdo.gdo_table_name()} ADD CONSTRAINT {cn} UNIQUE({', '.join(gdt._column_names)})")

    def delete_all_fk(self, gdo: 'GDO'):
        from gdo.base.Application import Application
        try:
            self.foreign_keys(False)
            db_name = Application.config('db.name')
            query = (f'SELECT CONSTRAINT_NAME FROM information_schema.TABLE_CONSTRAINTS '
                     f'WHERE CONSTRAINT_TYPE IN ("FOREIGN KEY", "UNIQUE") AND TABLE_SCHEMA = "{db_name}" AND TABLE_NAME="{gdo.gdo_table_name()}"')
            result = self.select(query, False)
            while cn := result.fetch_val():
                self.delete_fk(gdo, cn)
        finally:
            self.foreign_keys(True)

    def delete_fk(self, gdo: 'GDO', constraint_name: str):
        from gdo.base.Application import Application
        if "UNIQUE" in constraint_name:
            query = f"ALTER TABLE {gdo.gdo_table_name()} DROP INDEX {constraint_name}"
        else:
            query = f"ALTER TABLE {gdo.gdo_table_name()} DROP FOREIGN KEY {constraint_name}"
        result = self.query(query)

    def is_configured(self):
        return self.db_host is not None

    def drop_table(self, tablename):
        query = f"DROP TABLE IF EXISTS {tablename}"
        self.query(query)

    def foreign_keys(self, state: bool = False):
        query = f"SET FOREIGN_KEY_CHECKS = %i" % state
        return self.query(query)

    def cascade_tables(self):
        """All installed GDO table definitions, including disabled modules."""
        raise NotImplementedError('The backend must provide its complete cascade schema')

    def cascade_transaction(self):
        """Return a context manager yielding a DB-API cursor on the write connection.

        The scope must roll back on failure, including when nested, and prevent
        concurrent writes from changing the selected parents or their references.
        """
        raise NotImplementedError('The backend must provide a write-isolated cascade transaction')

    def delete_with_cascade(self, gdo: 'GDO', where: str):
        from gdo.base.DeleteCascade import DeleteCascade
        return DeleteCascade(self).execute(gdo, where)

    def lock(self, name: str, timeout: float = 10.0) -> bool:
        return self.select(f"SELECT GET_LOCK('{name}', {timeout})", False).fetch_val() == '1'

    def unlock(self, name: str):
        return self.select(f"SELECT RELEASE_LOCK('{name}')", False).fetch_val() == '1'

    ###############
    # Transaction #
    ###############

    def begin(self):
        Application.DB_TRANSACTIONS += 0.5 #PYPP#DELETE#
        if self.is_in_transaction():
            Application.transaction_begin()
            return self
        self.get_link().start_transaction()
        Application.transaction_begin()
        return self

    def is_in_transaction(self) -> bool:
        return self.get_link().in_transaction

    def commit(self):
        Application.DB_TRANSACTIONS += 0.5 #PYPP#DELETE#
        if Application.transaction_depth() > 1:
            Application.transaction_commit()
            return self
        self.get_link().commit()
        Application.transaction_commit()
        return self

    def rollback(self):
        Application.DB_TRANSACTIONS += 0.25 #PYPP#DELETE#
        self.get_link().rollback()
        Application.transaction_rollback()
        return self
