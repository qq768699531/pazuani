import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import character_inventory as inventory
import local_character_collection


class CharacterInventoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.path.join(self.directory.name, "characters.sqlite")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TABLE original_test_saves (user_id TEXT PRIMARY KEY, character_id INTEGER NOT NULL)"
            )
            connection.executemany("INSERT INTO original_test_saves VALUES (?, 1)", [("a",), ("b",)])
        inventory.initialize(self.db)
        inventory.initialize(self.db)

    @staticmethod
    def character(char_id=7, serial_no=1):
        return {"char_id": char_id, "serial_no": serial_no, "lv": 1, "exp": 0,
                "param": {"em_id": char_id, "em_name": "例", "model_id": 7},
                "skill": [], "grace": [], "new_flag": True}

    @staticmethod
    def table(table_id, *slots):
        return {"tblId": table_id, "slotList": list(slots)}

    def test_inventory_preserves_instances_and_isolates_users(self):
        first, second = self.character(), self.character(serial_no=2)
        self.assertTrue(inventory.grant(self.db, "a", first))
        inventory.grant(self.db, "a", second)
        inventory.grant(self.db, "b", self.character(9))
        self.assertEqual(inventory.stock(self.db, "a"), {"stock_array": [first, second]})
        self.assertEqual(inventory.mypage_stock(self.db, "a"), {"stockCharaList": [first, second]})
        self.assertEqual(inventory.count(self.db, "a"), {"num": 2})
        self.assertEqual(inventory.count(self.db, "b"), {"num": 1})
        self.assertIsNone(inventory.stock(self.db, "missing"))
        self.assertIsNone(inventory.count(self.db, "missing"))
        self.assertIsNone(inventory.grant(self.db, "missing", first))
        with self.assertRaises(sqlite3.IntegrityError):
            inventory.grant(self.db, "a", first)

    def test_local_collection_uses_distinct_owned_character_parameters(self):
        first = self.character(7, 1)
        inventory.grant(self.db, "a", first)
        inventory.grant(self.db, "a", self.character(7, 2))
        inventory.grant(self.db, "a", self.character(9, 1))
        inventory.grant(self.db, "b", self.character(10, 1))
        result = local_character_collection.from_stock(inventory.stock(self.db, "a"))
        self.assertEqual([entry["collection_no"] for entry in result["chara_array"]], [7, 9])
        self.assertEqual(result["chara_array"][0]["param"], first["param"])
        self.assertTrue(all(entry["got_flag"] and entry["find_flag"]
                            for entry in result["chara_array"]))
        self.assertEqual(local_character_collection.from_stock({"stock_array": []}),
                         {"chara_array": []})

    def test_collection_adds_paired_resource_models_and_separates_ownership(self):
        root = "/~app03/AssetBundles/v63000/Android/UI/"
        paths = [
            root + "img_character/texture_char/No_1.assetbundle",
            root + "img_character_s/texture_char_s/S_No_1.assetbundle",
            root + "img_character/texture_char/No_2.assetbundle",
            root + "img_character_s/texture_char_s/S_No_2.assetbundle",
            root + "img_character/texture_char/No_3.assetbundle",
            root + "img_character_s/texture_char_s/S_No_04.assetbundle",
        ]
        stock = {"stock_array": [{"char_id": 7, "param": {"em_id": 7, "model_id": 1}}]}
        result = local_character_collection.from_stock(stock, resource_paths=paths)["chara_array"]
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["param"]["em_id"], 7)
        self.assertTrue(result[0]["got_flag"])
        self.assertTrue(result[0]["find_flag"])
        self.assertEqual(result[1]["param"]["model_id"], 2)
        self.assertEqual(result[1]["collection_no"], 2)
        self.assertFalse(result[1]["got_flag"])
        self.assertFalse(result[1]["find_flag"])

    def test_collection_prefers_configured_identity_and_keeps_unlisted_stock(self):
        catalog = {9: {"id": 9, "name": "Named", "model_id": 4, "rarity": 3}}
        stock = {"stock_array": [{"char_id": 7, "param": {"em_id": 7, "model_id": 2}}]}
        entries = local_character_collection.from_stock(stock, catalog)["chara_array"]
        self.assertEqual([entry["param"]["em_id"] for entry in entries], [7, 9])
        self.assertEqual(entries[1]["param"]["em_name"], "Named")
        self.assertEqual(entries[1]["param"]["rarity_id"], 3)
        self.assertFalse(entries[1]["got_flag"])

    def test_collection_full_view_does_not_change_stock(self):
        catalog = {9: {"id": 9, "name": "Named", "model_id": 4, "rarity": 3}}
        stock = {"stock_array": [{"char_id": 7, "param": {"em_id": 7, "model_id": 2}}]}
        entries = local_character_collection.from_stock(stock, catalog, show_all=True)["chara_array"]
        self.assertTrue(all(entry["got_flag"] and entry["find_flag"] for entry in entries))
        normal = local_character_collection.from_stock(stock, catalog)["chara_array"]
        self.assertTrue(normal[0]["got_flag"])
        self.assertFalse(normal[1]["got_flag"])
        self.assertEqual(len(stock["stock_array"]), 1)

    def test_collection_detail_view_does_not_grant_character(self):
        catalog = {9: {"id": 9, "name": "Named", "model_id": 4, "rarity": 3}}
        stock = {"stock_array": [{"char_id": 7, "param": {"em_id": 7, "model_id": 2}}]}
        view = local_character_collection.detail_stock(stock, catalog, (), 9)
        self.assertEqual(view["stock_array"][1]["param"]["em_id"], 9)
        self.assertEqual(len(stock["stock_array"]), 1)
        self.assertIs(local_character_collection.detail_stock(stock, catalog, (), 10), stock)

    def test_test_starter_bootstrap_is_atomic_and_does_not_replace_state(self):
        starter = self.character(1, 0)
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(
                lambda _: inventory.bootstrap_test_character(self.db, "a", starter), range(8)))
        self.assertEqual(results, [True] * 8)
        self.assertEqual(inventory.count(self.db, "a"), {"num": 1})
        self.assertEqual(inventory.equip_data(self.db, "a")["equipData"]["tbl_list"][0]["charaList"],
                         [starter] + [{"char_id": -1}] * 4)
        inventory.grant(self.db, "a", self.character(7, 1))
        inventory.save_formation(self.db, "a", 0, [self.table(0, {"id": 7, "sn": 1})])
        self.assertTrue(inventory.bootstrap_test_character(self.db, "a", starter))
        self.assertEqual(inventory.count(self.db, "a"), {"num": 2})
        self.assertEqual(inventory.equip_data(self.db, "a")["equipData"]["tbl_list"][0]["charaList"],
                         [self.character(7, 1)])
        self.assertIsNone(inventory.bootstrap_test_character(self.db, "missing", starter))
        with self.assertRaises(ValueError):
            inventory.bootstrap_test_character(self.db, "b", self.character(2, 0))
        inventory.grant(self.db, "b", self.character(9, 1))
        with self.assertRaises(LookupError):
            inventory.bootstrap_test_character(self.db, "b", starter)
        self.assertEqual(inventory.count(self.db, "b"), {"num": 1})

    def test_formation_round_trip_and_partial_update(self):
        first, second = self.character(), self.character(serial_no=2)
        inventory.grant(self.db, "a", first)
        inventory.grant(self.db, "a", second)
        one, two = {"id": 7, "sn": 1}, {"id": 7, "sn": 2}
        inventory.save_formation(self.db, "a", 0, [
            self.table(0, one, None, two), self.table(1, two),
        ])
        self.assertEqual(inventory.equip_data(self.db, "a"), {"equipData": {
            "equip_tbl_id": 0, "tbl_list": [
                {"tbl_id": 0, "charaList": [first, {"char_id": -1}, second]},
                {"tbl_id": 1, "charaList": [second]},
            ],
        }})
        inventory.save_formation(self.db, "a", 0, [self.table(0, two)])
        inventory.save_formation(self.db, "a", 1, [])
        self.assertEqual(inventory.equip_data(self.db, "a")["equipData"], {
            "equip_tbl_id": 1, "tbl_list": [
                {"tbl_id": 0, "charaList": [second]}, {"tbl_id": 1, "charaList": [second]},
            ],
        })
        self.assertIsNone(inventory.equip_data(self.db, "missing"))
        with self.assertRaises(LookupError):
            inventory.equip_data(self.db, "b")

    def test_invalid_or_unowned_data_never_changes_formation(self):
        inventory.grant(self.db, "a", self.character())
        inventory.grant(self.db, "b", self.character(8))
        one = {"id": 7, "sn": 1}
        inventory.save_formation(self.db, "a", 0, [self.table(0, one)])
        before = inventory.equip_data(self.db, "a")
        with self.assertRaises(LookupError):
            inventory.save_formation(self.db, "a", 0, [self.table(0, {"id": 8, "sn": 1})])
        with self.assertRaises(LookupError):
            inventory.save_formation(self.db, "a", 5, [self.table(0, None)])
        for selected, tables in (
            (True, [self.table(0, one)]), (0, [self.table(0, one, one)]),
            (0, [self.table(0, {"id": True, "sn": 1})]),
            (0, [self.table(0, one), self.table(0, one)]),
        ):
            with self.subTest(tables=tables), self.assertRaises(ValueError):
                inventory.save_formation(self.db, "a", selected, tables)
        self.assertEqual(inventory.equip_data(self.db, "a"), before)
        self.assertIsNone(inventory.save_formation(self.db, "missing", 0, [self.table(0, one)]))

    def test_grant_rejects_bad_data(self):
        for character in (
            {"char_id": 7}, dict(self.character(), char_id=True),
            dict(self.character(), param={"em_id": 8}),
            dict(self.character(), exp=-1), dict(self.character(), extra=float("nan")),
        ):
            with self.subTest(character=character), self.assertRaises(ValueError):
                inventory.grant(self.db, "a", character)
        self.assertEqual(inventory.count(self.db, "a"), {"num": 0})

    def test_failed_write_rolls_back_all_tables(self):
        inventory.grant(self.db, "a", self.character())
        one = {"id": 7, "sn": 1}
        inventory.save_formation(self.db, "a", 0, [self.table(0, one), self.table(1, one)])
        before = inventory.equip_data(self.db, "a")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TRIGGER reject_second BEFORE INSERT ON local_character_formation_slots "
                "WHEN NEW.tbl_id = 1 BEGIN SELECT RAISE(ABORT, 'rejected'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            inventory.save_formation(self.db, "a", 0, [self.table(0, None), self.table(1, None)])
        self.assertEqual(inventory.equip_data(self.db, "a"), before)

    def test_concurrent_duplicate_grant_has_one_winner(self):
        def attempt(_):
            try:
                return inventory.grant(self.db, "a", self.character())
            except sqlite3.IntegrityError:
                return False

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, range(2)))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(inventory.count(self.db, "a"), {"num": 1})


if __name__ == "__main__":
    unittest.main()
