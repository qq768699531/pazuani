import copy
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing

import character_detail
import character_detail_simulation
import character_inventory
from .test_character_detail import fixture


def stock(em_id=0, model_id=1, name="1"):
    return {"stock_array": [{"char_id": em_id, "serial_no": 1, "param": {
        "em_id": em_id, "model_id": model_id, "em_name": name,
    }}]}


class CharacterDetailSimulationTests(unittest.TestCase):
    def test_existing_stock_uses_em_id_not_model_id(self):
        inventory = stock()
        payload = {"em_id": 0}
        result = character_detail_simulation.status(payload, {}, inventory)
        self.assertEqual(set(result), character_detail.STATUS_FIELDS)
        self.assertTrue(result["has_description"])
        self.assertIn("ローカル仮設定", result["em_spat"]["em_spatname"])
        for key in ("em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"):
            self.assertIn("ローカル仮設定", result[key]["em_cnatname"])
        description = character_detail_simulation.description(payload, {}, inventory)
        self.assertEqual(description["name"], "1")
        self.assertIn("ローカル仮設定", description["description"])
        with self.assertRaises(LookupError):
            character_detail_simulation.status({"em_id": 1}, {}, inventory)

    def test_catalog_and_inventory_data_take_precedence(self):
        inventory = stock(5, 8, "existing")
        known = fixture()
        result = character_detail_simulation.status({"em_id": 5}, known, inventory)
        self.assertEqual(result, known[5]["status"])
        self.assertEqual(character_detail_simulation.description({"em_id": 5}, known, inventory),
                         known[5]["description"])
        result["em_cnat"]["em_cnatname"] = "changed"
        self.assertEqual(known[5]["status"]["em_cnat"]["em_cnatname"], "skill")
        param = inventory["stock_array"][0]["param"]
        param["em_spat"] = copy.deepcopy(known[5]["status"]["em_spat"])
        param["em_cnat"] = copy.deepcopy(known[5]["status"]["em_cnat"])
        param["has_description"] = False
        partial = character_detail_simulation.status({"em_id": 5}, {}, inventory)
        self.assertEqual(partial["em_spat"], param["em_spat"])
        self.assertEqual(partial["em_cnat"], param["em_cnat"])
        self.assertFalse(partial["has_description"])
        self.assertIn("ローカル仮設定", partial["em_cnat2"]["em_cnatname"])

    def test_rejects_unowned_invalid_and_ambiguous_details(self):
        inventory = stock()
        for value in (True, -1, "0", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                character_detail_simulation.status({"em_id": value}, {}, inventory)
        with self.assertRaises(LookupError):
            character_detail_simulation.description({"em_id": 0}, {}, stock(7))
        conflict = copy.deepcopy(inventory["stock_array"][0])
        conflict["param"]["model_id"] = 2
        inventory["stock_array"].append(conflict)
        with self.assertRaises(ValueError):
            character_detail_simulation.status({"em_id": 0}, {}, inventory)
        with self.assertRaises(ValueError):
            character_detail_simulation.status({"em_id": 5}, {5: {"status": {}}}, stock(5))
        with self.assertRaises(ValueError):
            character_detail_simulation.status({"em_id": 5}, {5: None}, stock(5))

    def test_inventory_connection_is_user_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, "stock.sqlite")
            with closing(sqlite3.connect(db)) as connection, connection:
                connection.execute(
                    "CREATE TABLE original_test_saves "
                    "(user_id TEXT PRIMARY KEY, character_id INTEGER NOT NULL)"
                )
                connection.executemany("INSERT INTO original_test_saves VALUES (?, 0)",
                                       [("owner",), ("other",)])
            character_inventory.initialize(db)
            character = stock()["stock_array"][0]
            character.update({"lv": 1, "exp": 0})
            character_inventory.grant(db, "owner", character)
            owner_stock = character_inventory.stock(db, "owner")
            other_stock = character_inventory.stock(db, "other")
            self.assertEqual(character_detail_simulation.description(
                {"em_id": 0}, {}, owner_stock)["name"], "1")
            with self.assertRaises(LookupError):
                character_detail_simulation.description({"em_id": 0}, {}, other_stock)


if __name__ == "__main__":
    unittest.main()
