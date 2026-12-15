import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import evolution_inventory
import save_storage
import story_gifts
import wallet


GIFT = {
    "adv_part_id": 1, "event_type": 1, "id": 42, "evolveitem_id": 7,
    "evolveitem_num": 2, "evolveitem_icon": 8, "ctgry_id": 4,
    "price": 5, "anitama": 2, "title": "Local", "msg": "Local gift",
    "evolveitem_name": "Local item", "evolveitem_message": "",
}


class StoryGiftsTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.path.join(self.directory.name, "game.sqlite")
        save_storage.initialize(self.db)
        wallet.initialize(self.db)
        evolution_inventory.initialize(self.db)
        story_gifts.initialize(self.db)
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.executemany("INSERT INTO original_test_saves VALUES (?, 1)", [("a",), ("b",)])
        self.catalog = {(1, 1, 42): GIFT}

    def test_claim_and_retry_share_inventory_and_isolate_players(self):
        before = story_gifts.list_gifts(self.db, "a", 1, 1, self.catalog)
        self.assertFalse(before["advPartPresentList"][0]["isReceived"])
        self.assertEqual(before["advPartPresentList"][0]["evolveitem_numNow"], 0)
        result = story_gifts.claim(self.db, "a", 1, 1, 42, self.catalog)
        self.assertTrue(result["advPartPresent"]["isReceived"])
        self.assertEqual(result["advPartPresent"]["evolveitem_numNow"], 2)
        self.assertEqual(story_gifts.claim(self.db, "a", 1, 1, 42, self.catalog), result)
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 2)
        self.assertEqual(evolution_inventory.stock(self.db, "b")["item_array"], [])
        self.assertIsNone(story_gifts.claim(self.db, "missing", 1, 1, 42, self.catalog))
        with self.assertRaises(LookupError):
            story_gifts.claim(self.db, "a", 1, 1, 99, self.catalog)

    def test_concurrent_claim_and_failed_grant_are_atomic(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                lambda _: story_gifts.claim(self.db, "a", 1, 1, 42, self.catalog), range(2)))
        self.assertTrue(all(result["advPartPresent"]["evolveitem_numNow"] == 2 for result in results))
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "INSERT INTO local_evolution_items VALUES "
                "('b', 7, 2147483647, 1, 4, 8, 5, 2, 'Local item', '', 1)"
            )
        with self.assertRaises(OverflowError):
            story_gifts.claim(self.db, "b", 1, 1, 42, self.catalog)
        self.assertFalse(story_gifts.list_gifts(self.db, "b", 1, 1, self.catalog)
                         ["advPartPresentList"][0]["isReceived"])

    def test_claim_insert_failure_rolls_back_inventory(self):
        with closing(sqlite3.connect(self.db)) as connection, connection:
            connection.execute(
                "CREATE TRIGGER reject_claim BEFORE INSERT ON local_story_gift_claims "
                "BEGIN SELECT RAISE(ABORT, 'rejected'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            story_gifts.claim(self.db, "a", 1, 1, 42, self.catalog)
        self.assertEqual(evolution_inventory.stock(self.db, "a"), {"item_array": []})
        self.assertFalse(story_gifts.list_gifts(self.db, "a", 1, 1, self.catalog)
                         ["advPartPresentList"][0]["isReceived"])

    def test_claimed_gift_cannot_be_redefined(self):
        story_gifts.claim(self.db, "a", 1, 1, 42, self.catalog)
        changed = {(1, 1, 42): {**GIFT, "evolveitem_num": 20}}
        with self.assertRaises(story_gifts.ItemConflict):
            story_gifts.claim(self.db, "a", 1, 1, 42, changed)
        with self.assertRaises(story_gifts.ItemConflict):
            story_gifts.list_gifts(self.db, "a", 1, 1, changed)
        self.assertEqual(evolution_inventory.stock(self.db, "a")["item_array"][0]["evo_item_num"], 2)

    def test_catalog_validation(self):
        path = os.path.join(self.directory.name, "gifts.json")
        for entries in ([GIFT, GIFT], [{**GIFT, "evolveitem_num": True}],
                        [{**GIFT, "evolveitem_num": 0}], [{**GIFT, "price": -1}]):
            with open(path, "w", encoding="utf-8") as file:
                json.dump(entries, file)
            with self.assertRaises(ValueError):
                story_gifts.load_catalog(path)
        with open(path, "w", encoding="utf-8") as file:
            json.dump([GIFT], file)
        self.assertEqual(story_gifts.load_catalog(path), self.catalog)


if __name__ == "__main__":
    unittest.main()
