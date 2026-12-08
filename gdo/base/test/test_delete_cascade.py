import sqlite3
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from gdo.base.Application import Application
from gdo.base.Database import Database
from gdo.base.Exceptions import GDODBException
from gdo.base.Query import Query, Type
from gdo.base.Render import Mode
from gdo.core.GDT_Object import GDT_Object


def table(name, keys, **columns):
    model = Mock()
    model.gdo_table_name.return_value = name
    model.gdo_cached.return_value = False
    fields = {key: Mock(**{'is_primary.return_value': True, 'get_name.return_value': key}) for key in keys}
    model.primary_key_column.return_value = fields[keys[0]]
    model.columns.return_value = fields | columns
    return model


class TestBackend(Database):
    supports_native_delete_cascade = False
    cascade_placeholder = '?'

    def __init__(self, path, models):
        super().__init__(None, None, None, None)
        self.link = sqlite3.connect(path, isolation_level=None)
        self.link.execute('PRAGMA foreign_keys = ON')
        self.models = models

    def cascade_tables(self):
        return self.models

    @contextmanager
    def cascade_transaction(self):
        self.link.execute('BEGIN IMMEDIATE')
        with self.link:
            yield self.link.cursor()


class DeleteCascadeTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'cascade.sqlite'
        self.parent = table('parent', ('id',))
        with patch.object(Application, 'get_mode', return_value=Mode.render_cli):
            child = table('child', ('id',), parent_id=GDT_Object('parent_id').table(self.parent).cascade_delete())
            grandchild = table('grandchild', ('id', 'part'), child_id=GDT_Object('child_id').table(child).cascade_delete())
        self.backend = TestBackend(self.path, (self.parent, child, grandchild))
        self.link = self.backend.link
        self.link.executescript('''
            CREATE TABLE parent (id TEXT PRIMARY KEY NOT NULL);
            CREATE TABLE child (id TEXT PRIMARY KEY NOT NULL, parent_id TEXT REFERENCES parent(id));
            CREATE TABLE grandchild (id TEXT, part TEXT, child_id TEXT REFERENCES child(id), PRIMARY KEY (id, part));
            INSERT INTO parent VALUES ('A'), ('B');
            INSERT INTO child VALUES ('one', 'A'), ('two', 'B');
            INSERT INTO grandchild VALUES ('leaf', 'a', 'one'), ('leaf', 'b', 'one'), ('leaf', 'c', 'two');
        ''')
        db_patch = patch.object(Application, 'db', return_value=self.backend)
        db_patch.start()
        self.addCleanup(db_patch.stop)
        self.addCleanup(self.close_backend)

    def close_backend(self):
        self.link.close()
        self.backend.link = None

    def delete_a(self):
        return Query().gdo(self.parent).table('parent').type(Type.DELETE).where("id = 'A'").exec()

    def test_composite_children_and_grandchildren(self):
        self.assertEqual(self.delete_a().rowcount, 1)
        self.assertEqual(self.link.execute('SELECT id FROM parent').fetchall(), [('B',)])
        self.assertEqual(self.link.execute('SELECT id FROM child').fetchall(), [('two',)])
        self.assertEqual(self.link.execute('SELECT id, part FROM grandchild').fetchall(), [('leaf', 'c')])
        self.assertEqual(self.delete_a().rowcount, 0)

    def test_backend_constraint_rolls_back_children(self):
        self.link.executescript("CREATE TABLE guard (id TEXT REFERENCES parent(id)); INSERT INTO guard VALUES ('A');")
        with self.assertRaises(sqlite3.IntegrityError):
            self.delete_a()
        self.assertEqual(self.link.execute('SELECT COUNT(*) FROM child').fetchone(), (2,))
        self.assertEqual(self.link.execute('SELECT COUNT(*) FROM grandchild').fetchone(), (3,))

    def test_concurrent_insert_cannot_create_an_orphan(self):
        other = sqlite3.connect(self.path, isolation_level=None, timeout=0)
        self.addCleanup(other.close)
        other.execute('PRAGMA foreign_keys = ON')
        insert = "INSERT INTO child VALUES ('racer', 'A')"

        def attempt_insert():
            with self.assertRaisesRegex(sqlite3.OperationalError, 'locked'):
                other.execute(insert)
            return 0

        self.link.create_function('attempt_insert', 0, attempt_insert)
        self.link.executescript('CREATE TRIGGER race BEFORE DELETE ON parent BEGIN SELECT attempt_insert(); END;')
        self.assertEqual(self.delete_a().rowcount, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            other.execute(insert)

    def test_untyped_delete_is_rejected(self):
        with self.assertRaisesRegex(GDODBException, 'requires a GDO delete'):
            Query().table('parent').type(Type.DELETE).all().exec()

    def test_self_referencing_cycle_fails_without_deleting_rows(self):
        self.link.executescript('''
            ALTER TABLE parent ADD COLUMN peer TEXT REFERENCES parent(id);
            UPDATE parent SET peer = CASE id WHEN 'A' THEN 'B' ELSE 'A' END;
        ''')
        with patch.object(Application, 'get_mode', return_value=Mode.render_cli):
            self.parent.columns()['peer'] = GDT_Object('peer').table(self.parent).cascade_delete()
        with self.assertRaisesRegex(GDODBException, 'encountered a cycle'):
            self.delete_a()
        self.assertEqual(self.link.execute('SELECT id, peer FROM parent ORDER BY id').fetchall(), [('A', 'B'), ('B', 'A')])
        self.assertEqual(self.link.execute('SELECT COUNT(*) FROM child').fetchone(), (2,))

    def test_native_backend_uses_the_original_delete(self):
        self.backend.supports_native_delete_cascade = True
        with patch.object(self.backend, 'query') as query:
            self.assertIs(self.delete_a(), query.return_value)
            query.assert_called_once_with("DELETE FROM parent  WHERE (id = 'A')", False)
