from collections import defaultdict
from dataclasses import dataclass

from gdo.base.Cache import Cache
from gdo.base.Exceptions import GDODBException


@dataclass(frozen=True)
class DeleteResult:
    rowcount: int


def identifier(name):
    return '"' + name.replace('"', '""') + '"'


class DeleteCascade:
    """Emulate declared ON DELETE CASCADE edges without firing child hooks."""

    def __init__(self, db):
        self.db = db
        self.incoming = defaultdict(list)
        self.tables = {}
        self.keys = {}
        self.visiting = set()
        self.deleted = set()

    def execute(self, root, where):
        from gdo.core.WithObject import WithObject

        for table in self.db.cascade_tables():
            name = table.gdo_table_name()
            self.tables[name] = table
            for column in table.columns().values():
                if isinstance(column, WithObject) and (ref := column.cascade_delete_reference()):
                    target, target_column = ref
                    self.incoming[target.gdo_table_name()].append((target_column, name, column.get_name()))

        name = root.gdo_table_name()
        if name not in self.tables:
            raise GDODBException(f'Software cascade table is not registered: {name}', where)

        with self.db.cascade_transaction() as cursor:
            roots = self.select(cursor, name, where)
            for row in roots:
                self.delete(cursor, name, row)
        return DeleteResult(len(roots))

    def select(self, cursor, table, where, args=()):
        names = dict.fromkeys((*self.primary_key(table), *(ref[0] for ref in self.incoming[table])))
        columns = ', '.join(map(identifier, names))
        cursor.execute(f'SELECT {columns} FROM {identifier(table)} WHERE {where}', args)
        names = [col[0] for col in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def primary_key(self, table):
        if table not in self.keys:
            self.keys[table] = tuple(name for name, col in self.tables[table].columns().items() if col.is_primary())
        if not self.keys[table]:
            raise GDODBException(f'Software cascade requires a primary key: {table}', '')
        return self.keys[table]

    def delete(self, cursor, table, row):
        keys = self.primary_key(table)
        values = tuple(row[name] for name in keys)
        if None in values:
            raise GDODBException(f'Software cascade encountered a null primary key: {table}', '')
        identity = table, values
        if identity in self.visiting:
            raise GDODBException(f'Software cascade encountered a cycle: {table}', '')
        if identity in self.deleted:
            return
        self.visiting.add(identity)
        placeholder = self.db.cascade_placeholder
        for parent_col, child_table, child_col in self.incoming[table]:
            value = row[parent_col]
            if value is not None:
                for child in self.select(cursor, child_table, f'{identifier(child_col)} = {placeholder}', (value,)):
                    self.delete(cursor, child_table, child)
        predicate = ' AND '.join(f'{identifier(name)} = {placeholder}' for name in keys)
        cursor.execute(f'DELETE FROM {identifier(table)} WHERE {predicate}', values)
        if cursor.rowcount != 1:
            raise GDODBException(f'Software cascade did not delete exactly one row: {table}', '')
        gdo = self.tables[table]
        if gdo.gdo_cached():
            Cache.obj_search_id(gdo, {key: str(value) for key, value in zip(keys, values)}, True)
        self.visiting.remove(identity)
        self.deleted.add(identity)
