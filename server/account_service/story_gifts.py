"""自建剧情素材赠礼；配置与发放规则不代表原版服务器。"""

import hashlib
import json
import time
from pathlib import Path

import database


MAX_INT = 2 ** 31 - 1
INTEGER_FIELDS = (
    "adv_part_id", "event_type", "id", "evolveitem_id", "evolveitem_num",
    "evolveitem_icon", "ctgry_id", "price", "anitama",
)
TEXT_FIELDS = ("title", "msg", "evolveitem_name", "evolveitem_message")


class ItemConflict(Exception):
    pass


def load_catalog(path):
    if not path:
        return {}
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError("invalid story gift catalog")
    result = {}
    for entry in entries:
        if (not isinstance(entry, dict)
                or set(entry) != set(INTEGER_FIELDS + TEXT_FIELDS)
                or any(type(entry[k]) is not int or not 0 <= entry[k] <= MAX_INT
                       for k in INTEGER_FIELDS)
                or entry["evolveitem_num"] == 0
                or any(not isinstance(entry[k], str) for k in TEXT_FIELDS)):
            raise ValueError("invalid story gift catalog")
        key = (entry["adv_part_id"], entry["event_type"], entry["id"])
        if key in result:
            raise ValueError("duplicate story gift")
        result[key] = entry
    return result


def initialize(db):
    with database.connect(db) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS local_story_gift_claims ("
            "user_id TEXT NOT NULL REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "adv_part_id INTEGER NOT NULL, event_type INTEGER NOT NULL, gift_id INTEGER NOT NULL, "
            "gift_hash TEXT NOT NULL, "
            "PRIMARY KEY(user_id, adv_part_id, event_type, gift_id))"
        )
        connection.commit()


def _response(connection, user_id, gift, claimed):
    row = connection.execute(
        "SELECT evo_item_num FROM local_evolution_items WHERE user_id = ? AND evo_item_id = ?",
        (user_id, gift["evolveitem_id"]),
    ).fetchone()
    balance = connection.execute(
        "SELECT money FROM local_wallets WHERE user_id = ?", (user_id,)
    ).fetchone()
    return {
        "id": gift["id"], "title": gift["title"], "msg": gift["msg"],
        "money": 0, "moneyNow": balance[0] if balance else 0,
        "friendpoints": 0, "friendpointsNow": 0,
        "em_id": 0, "em_lv": 0, "em_num": 0, "em_name": "", "em_attribute": 0, "em_icon": 0,
        "evolveitem_id": gift["evolveitem_id"], "evolveitem_num": gift["evolveitem_num"],
        "evolveitem_name": gift["evolveitem_name"], "evolveitem_icon": gift["evolveitem_icon"],
        "evolveitem_numNow": row[0] if row else 0,
        "use_item_id": 0, "use_item_num": 0, "use_item_name": "", "use_item_icon": 0,
        "use_item_numNow": 0, "anitama": 0, "isReceived": claimed,
    }


def _gift_hash(gift):
    return hashlib.sha256(json.dumps(gift, sort_keys=True, ensure_ascii=True,
                                     separators=(",", ":")).encode("ascii")).hexdigest()


def list_gifts(db, user_id, adv_part_id, event_type, catalog):
    with database.connect(db) as connection:
        connection.execute("BEGIN")
        if connection.execute(
            "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
        ).fetchone() is None:
            return None
        rows = connection.execute(
            "SELECT gift_id, gift_hash FROM local_story_gift_claims "
            "WHERE user_id = ? AND adv_part_id = ? AND event_type = ?",
            (user_id, adv_part_id, event_type),
        ).fetchall()
        claimed = dict(rows)
        if any(key[:2] == (adv_part_id, event_type) and key[2] in claimed
               and claimed[key[2]] != _gift_hash(gift) for key, gift in catalog.items()):
            raise ItemConflict("changed claimed story gift")
        return {"advPartPresentList": [
            _response(connection, user_id, gift, key[2] in claimed)
            for key, gift in sorted(catalog.items()) if key[:2] == (adv_part_id, event_type)
        ]}


def claim(db, user_id, adv_part_id, event_type, gift_id, catalog):
    gift = catalog.get((adv_part_id, event_type, gift_id))
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(
            "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
        ).fetchone() is None:
            return None
        if gift is None:
            raise LookupError("story gift unavailable")
        key = (user_id, adv_part_id, event_type, gift_id)
        claimed = connection.execute(
            "SELECT gift_hash FROM local_story_gift_claims WHERE user_id = ? "
            "AND adv_part_id = ? AND event_type = ? AND gift_id = ?", key
        ).fetchone()
        if claimed is not None and claimed[0] != _gift_hash(gift):
            raise ItemConflict("changed claimed story gift")
        if claimed is None:
            item = connection.execute(
                "SELECT evo_item_num, ctgry_id, icon_id, price, anitama, "
                "evolveitem_name, evolveitem_message FROM local_evolution_items "
                "WHERE user_id = ? AND evo_item_id = ?",
                (user_id, gift["evolveitem_id"]),
            ).fetchone()
            properties = (gift["ctgry_id"], gift["evolveitem_icon"], gift["price"],
                          gift["anitama"], gift["evolveitem_name"], gift["evolveitem_message"])
            if item is not None and tuple(item[1:]) != properties:
                raise ItemConflict("conflicting story gift item data")
            count = (item[0] if item else 0) + gift["evolveitem_num"]
            if count > MAX_INT:
                raise OverflowError("evolution item limit exceeded")
            if item:
                connection.execute(
                    "UPDATE local_evolution_items SET evo_item_num = ?, got_flag = 1 "
                    "WHERE user_id = ? AND evo_item_id = ?",
                    (count, user_id, gift["evolveitem_id"]),
                )
            else:
                connection.execute(
                    "INSERT INTO local_evolution_items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                    (user_id, gift["evolveitem_id"], count, int(time.time()), *properties),
                )
            connection.execute(
                "INSERT INTO local_story_gift_claims VALUES (?, ?, ?, ?, ?)", (*key, _gift_hash(gift))
            )
        result = {"advPartPresent": _response(connection, user_id, gift, True)}
        connection.commit()
        return result
