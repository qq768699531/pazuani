import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import evolution_inventory
import wallet


class EvolutionInventoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.path.join(self.directory.name, "inventory.sqlite")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TABLE original_test_saves (user_id TEXT PRIMARY KEY, character_id INTEGER NOT NULL)"
            )
            connection.executemany("INSERT INTO original_test_saves VALUES (?, 1)", [("a",), ("b",)])
        wallet.initialize(self.db)
        evolution_inventory.initialize(self.db)
        evolution_inventory.initialize(self.db)

    def seed_item(self, user_id="a", quantity=3, price=5, anitama=2):
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "INSERT INTO local_evolution_items VALUES (?, 7, ?, 123, 4, 8, ?, ?, '素材', '説明', 1)",
                (user_id, quantity, price, anitama),
            )

    def seed_wallet(self, user_id="a", money=10, anitama=20):
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute("INSERT INTO local_wallets VALUES (?, ?, ?)",
                               (user_id, money, anitama))

    def test_stock_shape_missing_save_and_user_isolation(self):
        self.seed_item()
        self.seed_item("b", quantity=8)
        self.assertIsNone(evolution_inventory.stock(self.db, "missing"))
        self.assertEqual(evolution_inventory.stock(self.db, "a"), {"item_array": [{
            "evo_item_id": 7, "evo_item_num": 3, "entry_date": 123, "ctgry_id": 4,
            "icon_id": 8, "price": 5, "anitama": 2, "evolveitem_name": "素材",
            "evolveitem_message": "説明", "got_flag": True,
        }]})
        self.assertEqual(evolution_inventory.stock(self.db, "b")["item_array"][0]["evo_item_num"], 8)

    def test_sale_updates_stock_and_wallet_atomically(self):
        self.seed_item()
        self.seed_wallet()
        self.assertEqual(evolution_inventory.sell(self.db, "a", 7, 2),
                         {"sell_money": 10, "new_money": 20, "sell_anitama": 4, "new_anitama": 24})
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 1)
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(connection.execute(
                "SELECT money, anitama FROM local_wallets WHERE user_id = 'a'"
            ).fetchone(), (20, 24))

    def test_rejections_do_not_change_stock(self):
        self.seed_item()
        self.assertIsNone(evolution_inventory.sell(self.db, "missing", 7, 1))
        self.seed_wallet(money=evolution_inventory.MAX_INT)
        for item_id, num in ((True, 1), (7, True), (7, 0), (7, -1), (-1, 1), (7, 2 ** 31)):
            with self.subTest(item_id=item_id, num=num), self.assertRaises(ValueError):
                evolution_inventory.sell(self.db, "a", item_id, num)
        with self.assertRaises(LookupError):
            evolution_inventory.sell(self.db, "a", 7, 4)
        with self.assertRaises(OverflowError):
            evolution_inventory.sell(self.db, "a", 7, 1)
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 3)

    def test_failure_after_stock_update_rolls_back(self):
        self.seed_item()
        self.seed_wallet()
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TRIGGER reject_wallet BEFORE UPDATE ON local_wallets "
                "BEGIN SELECT RAISE(ABORT, 'rejected'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            evolution_inventory.sell(self.db, "a", 7, 1)
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 3)

    def test_concurrent_sales_cannot_oversell(self):
        self.seed_item(quantity=1)
        self.seed_wallet()

        def attempt(_):
            try:
                return evolution_inventory.sell(self.db, "a", 7, 1)
            except LookupError:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 0)

    def test_existing_wallet_migration_and_new_balance(self):
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TABLE local_item_wallets (user_id TEXT PRIMARY KEY, money INTEGER, anitama INTEGER)"
            )
            connection.execute("INSERT INTO local_item_wallets VALUES ('a', 13, 7)")
        wallet.initialize(self.db)
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 13, "anitama": 7})
        self.assertEqual(wallet.balance(self.db, "b"), {"money": 0, "anitama": 0})
        self.assertIsNone(wallet.balance(self.db, "missing"))
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertIsNone(connection.execute(
                "SELECT 1 FROM sqlite_master WHERE name='local_item_wallets'"
            ).fetchone())

    def test_conflicting_wallet_migration_preserves_both(self):
        self.seed_wallet()
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TABLE local_item_wallets (user_id TEXT PRIMARY KEY, money INTEGER, anitama INTEGER)"
            )
            connection.execute("INSERT INTO local_item_wallets VALUES ('a', 99, 7)")
        with self.assertRaises(ValueError):
            wallet.initialize(self.db)
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 10, "anitama": 20})
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(connection.execute(
                "SELECT money, anitama FROM local_item_wallets WHERE user_id='a'"
            ).fetchone(), (99, 7))

    def test_first_sale_creates_wallet(self):
        self.seed_item()
        self.assertEqual(evolution_inventory.sell(self.db, "a", 7, 1),
                         {"sell_money": 5, "new_money": 5, "sell_anitama": 2, "new_anitama": 2})
        self.assertEqual(wallet.balance(self.db, "a"), {"money": 5, "anitama": 2})

    def test_invalid_legacy_wallet_is_not_silently_discarded(self):
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TABLE local_item_wallets (user_id TEXT PRIMARY KEY, money INTEGER, anitama INTEGER)"
            )
            connection.executemany("INSERT INTO local_item_wallets VALUES (?, ?, ?)",
                                   [("a", 10, 4), ("b", -1, 0)])
        with self.assertRaises(sqlite3.IntegrityError):
            wallet.initialize(self.db)
        with closing(sqlite3.connect(self.db)) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM local_item_wallets").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM local_wallets").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
