"""自建免费好友抽取模拟，规则和概率均不代表原版服务。"""

import json
import re

import character_inventory
import database


MAX_INVENTORY = character_inventory.MAX_INT


class RequestConflict(Exception):
    pass


def initialize(db):
    with database.connect(db) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS local_gacha_draws ("
            "id INTEGER PRIMARY KEY, "
            "user_id TEXT NOT NULL REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "request_id TEXT, count INTEGER NOT NULL, result TEXT NOT NULL, "
            "UNIQUE(user_id, request_id))"
        )


def parameters():
    # 只有好友抽取可用；其余面板占位不表示存在原版卡池。
    unavailable = {
        "num": 0, "title": "ローカル：利用不可", "txt": "未対応",
        "defCost": 1, "nowCost": 1, "campaignTimer": 0,
        "pictureName": "", "start_date": 0, "end_date": 0, "numExec": 1,
    }
    friend = {
        **unavailable, "title": "ローカル無料テスト",
        "txt": "所持済み初期キャラのコピー", "defCost": 0, "nowCost": 0,
        "lunch": False, "limited": 0, "maturi_txt": "",
    }
    return {
        "friend": friend, "rare": None, "rare_10": None,
        "gold": unavailable.copy(), "silver": unavailable.copy(),
        "black": unavailable.copy(), "wonder": unavailable.copy(),
        "stepup": None, "absolute": None, "sengoku": None, "sengoku10": None,
        "box": {**unavailable, "boxReset": 0, "numRemain": 0, "soldOut": 1,
                "boxMode": 0, "medalName": ""},
        "gachaPossible": True,
    }


def draw(db, user_id, count, request_id=None):
    """从存档初始角色制作 1 或 10 个副本；失败抛出异常，不返回成功结果。"""
    if not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256:
        raise ValueError("invalid user id")
    if type(count) is not int or count not in (1, 10):
        raise ValueError("invalid draw count")
    if request_id is not None and (not isinstance(request_id, str)
                                   or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id)):
        raise ValueError("invalid local request id")

    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            if request_id is not None:
                previous = connection.execute(
                    "SELECT count, result FROM local_gacha_draws WHERE user_id = ? AND request_id = ?",
                    (user_id, request_id),
                ).fetchone()
                if previous is not None:
                    if previous[0] != count:
                        raise RequestConflict("local request id reused")
                    return json.loads(previous[1])
            save = connection.execute(
                "SELECT character_id FROM original_test_saves WHERE user_id = ?", (user_id,)
            ).fetchone()
            if save is None:
                raise LookupError("save not found")
            char_id = save[0]
            if not character_inventory._integer(char_id):
                raise ValueError("invalid starter character id")
            source = connection.execute(
                "SELECT serial_no, data FROM local_character_instances "
                "WHERE user_id = ? AND char_id = ? ORDER BY serial_no LIMIT 1",
                (user_id, char_id),
            ).fetchone()
            if source is None:
                raise LookupError("starter character not owned")
            original = json.loads(source[1])
            character_inventory._encode_character(original)
            if original["char_id"] != char_id or original["serial_no"] != source[0]:
                raise ValueError("inconsistent character instance")

            total, last_serial = connection.execute(
                "SELECT COUNT(*), MAX(CASE WHEN char_id = ? THEN serial_no END) "
                "FROM local_character_instances WHERE user_id = ?", (char_id, user_id)
            ).fetchone()
            if total + count > MAX_INVENTORY or last_serial + count > character_inventory.MAX_INT:
                raise OverflowError("character inventory capacity exceeded")

            results = []
            for serial_no in range(last_serial + 1, last_serial + count + 1):
                character = {
                    "char_id": char_id, "serial_no": serial_no, "lv": 1, "exp": 0,
                    "param": original["param"], "awake_param": {}, "grace": [], "skill": [],
                    "new_flag": True,
                }
                data = character_inventory._encode_character(character)
                connection.execute(
                    "INSERT INTO local_character_instances (user_id, char_id, serial_no, data) "
                    "VALUES (?, ?, ?, ?)", (user_id, char_id, serial_no, data)
                )
                results.append(json.loads(data))
            connection.execute(
                "INSERT INTO local_gacha_draws (user_id, request_id, count, result) VALUES (?, ?, ?, ?)",
                (user_id, request_id, count, json.dumps(results, ensure_ascii=True)),
            )
            return results
