import os
import sqlite3
import tempfile
import unittest
from contextlib import closing

import character_formation_protocol as protocol
import character_inventory as inventory


class FormationProtocolTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.path.join(self.directory.name, "formations.sqlite")
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TABLE original_test_saves (user_id TEXT PRIMARY KEY, character_id INTEGER NOT NULL)"
            )
            connection.executemany("INSERT INTO original_test_saves VALUES (?, 7)", [("a",), ("b",)])
        inventory.initialize(self.db)
        inventory.grant(self.db, "a", {
            "char_id": 7, "serial_no": 2, "lv": 1, "exp": 0, "param": {"em_id": 7},
        })
        inventory.save_formation(
            self.db, "a", 0, [{"tblId": 0, "slotList": [{"id": 7, "sn": 2}]}]
        )

    def test_partial_update_preserves_selection_and_writes_empty_slot(self):
        payload = {
            "user_id": "a", "session_id": "s", "device_id": "d",
            "tbl_id0_id0": 7, "tbl_id0_sn0": 2,
            "tbl_id0_id1": -1, "tbl_id0_sn1": 0,
            "tbl_id3_id0": -1, "tbl_id3_sn0": 0,
        }
        selected, tables = protocol.decode(payload)
        self.assertIsNone(selected)
        self.assertEqual(tables, [
            {"tblId": 0, "slotList": [{"id": 7, "sn": 2}, None]},
            {"tblId": 3, "slotList": [None]},
        ])
        self.assertTrue(inventory.save_formation(self.db, "a", selected, tables))
        equip = inventory.equip_data(self.db, "a")["equipData"]
        self.assertEqual(equip["equip_tbl_id"], 0)
        self.assertEqual(equip["tbl_list"][0]["charaList"][1], {"char_id": -1})
        self.assertEqual(equip["tbl_list"][1], {"tbl_id": 3, "charaList": [{"char_id": -1}]})
        selected, tables = protocol.decode({"equip_tbl_id": 3})
        inventory.save_formation(self.db, "a", selected, tables)
        self.assertEqual(inventory.equip_data(self.db, "a")["equipData"]["equip_tbl_id"], 3)

    def test_missing_selection_requires_initialized_profile(self):
        self.assertEqual(protocol.decode({}), (None, []))
        with self.assertRaises(LookupError):
            inventory.save_formation(self.db, "b", *protocol.decode({}))
        self.assertIsNone(inventory.save_formation(self.db, "missing", *protocol.decode({})))

    def test_rejects_malformed_and_ambiguous_fields(self):
        for payload in (
            {"equip_tbl_id": -1}, {"equip_tbl_id": True},
            {"tbl_id0_id0": 7}, {"tbl_id0_id1": 7, "tbl_id0_sn1": 2},
            {"tbl_id00_id0": 7, "tbl_id00_sn0": 2},
            {"tbl_id0_id0": -1, "tbl_id0_sn0": -1},
            {"tbl_id0_id0": 7, "tbl_id0_sn0": True},
            {"tbl_id2147483648_id0": 7}, {"tbl_id0_id99999999999": 7},
            {"unexpected": 1},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                protocol.decode(payload)

    def test_decoded_unowned_character_rolls_back(self):
        before = inventory.equip_data(self.db, "a")
        selected, tables = protocol.decode({
            "equip_tbl_id": 1, "tbl_id1_id0": 9, "tbl_id1_sn0": 1,
        })
        with self.assertRaises(LookupError):
            inventory.save_formation(self.db, "a", selected, tables)
        self.assertEqual(inventory.equip_data(self.db, "a"), before)


if __name__ == "__main__":
    unittest.main()
