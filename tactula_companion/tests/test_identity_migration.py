import sqlite3
import unittest
from identity_migration import migration_candidates, migrate_verified, legacy_identity


class IdentityMigrationTests(unittest.TestCase):
    old = 'touchdeck_abcdef'
    new = 'tactula_abcdef'
    key = b'a' * 32

    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE devices (id TEXT PRIMARY KEY, name TEXT, firmware TEXT);
            CREATE TABLE secure_keys (id TEXT PRIMARY KEY, key BLOB, state TEXT);
            CREATE TABLE display_geometry (id TEXT PRIMARY KEY, rotation INTEGER);
            CREATE TABLE device_identity_aliases (id TEXT PRIMARY KEY, legacy_id TEXT UNIQUE);
            CREATE TRIGGER clear_display_geometry AFTER DELETE ON devices
                BEGIN DELETE FROM display_geometry WHERE id=OLD.id; END;
        """)
        self.db.execute('INSERT INTO devices VALUES (?,?,?)', (self.old, 'Big Boy', '2.0.1'))
        self.db.execute('INSERT INTO secure_keys VALUES (?,?,?)', (self.old, self.key, 'paired'))
        self.db.execute('INSERT INTO display_geometry VALUES (?,?)', (self.old, 1))
        self.db.commit()

    def test_migrates_verified_pair_and_geometry_without_rekeying(self):
        self.assertEqual(migration_candidates(self.db, {self.old:self.key}, set()), {self.new:self.old})
        with self.db:
            self.assertTrue(migrate_verified(self.db, self.old, self.new, self.key, {self.new}, set()))
        self.assertEqual(self.db.execute('SELECT * FROM devices').fetchall(), [(self.new, 'Big Boy', '2.0.1')])
        self.assertEqual(self.db.execute('SELECT * FROM secure_keys').fetchall(), [(self.new, self.key, 'paired')])
        self.assertEqual(self.db.execute('SELECT * FROM display_geometry').fetchall(), [(self.new, 1)])
        self.assertEqual(legacy_identity(self.db, self.new), self.old)
        self.assertEqual(legacy_identity(self.db, 'tactula_123abc'), 'tactula_123abc')
        self.assertFalse(migrate_verified(self.db, self.old, self.new, self.key, {self.new}, set()))

    def test_no_migration_without_authenticated_new_identity(self):
        for alive, active, key in [
            (set(), set(), self.key),
            ({self.old, self.new}, set(), self.key),
            ({self.new}, {self.new}, self.key),
            ({self.new}, {self.old}, self.key),
            ({self.new}, set(), b'b'*32),
        ]:
            self.assertFalse(migrate_verified(self.db, self.old, self.new, key, alive, active))
        self.assertEqual(self.db.execute('SELECT id FROM devices').fetchone()[0], self.old)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM device_identity_aliases').fetchone()[0], 0)

    def test_existing_target_never_overwritten(self):
        self.db.execute('INSERT INTO secure_keys VALUES (?,?,?)', (self.new, b'b'*32, 'pending'))
        self.assertEqual(migration_candidates(self.db, {self.old:self.key}, set()), {})
        self.assertFalse(migrate_verified(self.db, self.old, self.new, self.key, {self.new}, set()))
        self.assertEqual(self.db.execute('SELECT key FROM secure_keys WHERE id=?', (self.new,)).fetchone()[0], b'b'*32)

    def test_pending_legacy_not_migrated(self):
        self.db.execute("UPDATE secure_keys SET state='pending'")
        self.assertEqual(migration_candidates(self.db, {self.old:self.key}, set()), {})
        self.assertFalse(migrate_verified(self.db, self.old, self.new, self.key, {self.new}, set()))

    def test_revoked_while_awaiting_heartbeat(self):
        self.db.execute('DELETE FROM secure_keys WHERE id=?', (self.old,))
        self.assertFalse(migrate_verified(self.db, self.old, self.new, self.key, {self.new}, set()))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM secure_keys').fetchone()[0], 0)
