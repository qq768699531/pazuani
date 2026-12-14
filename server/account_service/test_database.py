import os
import sqlite3
import tempfile
import unittest

import database
import save_storage


class DatabaseTest(unittest.TestCase):
    def test_tutorial_state_migrates_existing_saves_and_persists(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.sqlite")
            with database.connect(path) as connection:
                connection.executescript(
                    "CREATE TABLE original_test_saves (user_id TEXT PRIMARY KEY, "
                    "character_id INTEGER NOT NULL);"
                    "CREATE TABLE original_test_pending_tutorial (user_id TEXT PRIMARY KEY);"
                    "INSERT INTO original_test_saves VALUES ('1', 42);"
                    "INSERT INTO original_test_pending_tutorial VALUES ('1');"
                )
            save_storage.initialize(path)
            save_storage.initialize(path)
            self.assertEqual(save_storage.tutorial_progress(path, "1"), 0)
            self.assertTrue(save_storage.update_tutorial_progress(path, "1", 3))
            self.assertFalse(save_storage.update_tutorial_progress(path, "1", 2))
            self.assertEqual(save_storage.tutorial_progress(path, "1"), 3)
            self.assertTrue(save_storage.update_tutorial_topics(path, "1", 1))
            self.assertTrue(save_storage.update_tutorial_topics(path, "1", 4))
            self.assertEqual(save_storage.tutorial_topics(path, "1"), 5)
            self.assertTrue(save_storage.update_tutorial_progress(path, "1", 9))
            self.assertTrue(save_storage.is_tutorial_complete(path, "1"))
            self.assertFalse(save_storage.tutorial_pending(path, "1"))
            self.assertEqual(save_storage.tutorial_progress(path, "1"), 9)
            self.assertTrue(save_storage.mark_tutorial_complete(path, "1"))
            self.assertFalse(save_storage.update_tutorial_progress(path, "1", 8))
            self.assertFalse(save_storage.update_tutorial_progress(path, "missing", 9))
            self.assertFalse(save_storage.update_tutorial_topics(path, "missing", 1))

    def test_connections_enforce_foreign_keys_and_rollback_uncommitted_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.sqlite")
            with database.connect(path) as connection:
                connection.executescript(
                    "CREATE TABLE parent (id INTEGER PRIMARY KEY);"
                    "CREATE TABLE child (parent_id INTEGER REFERENCES parent(id));"
                )
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute("INSERT INTO child VALUES (1)")
            with self.assertRaises(RuntimeError):
                with database.connect(path) as connection:
                    connection.execute("INSERT INTO parent VALUES (1)")
                    raise RuntimeError("interrupt transaction")
            with database.connect(path) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM parent").fetchone()[0], 0)
