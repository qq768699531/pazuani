"""自建角色库存和编队存储；授予数据、槽位规则和原服务规则尚未确认。"""

import json

import database


MAX_INT = 2 ** 31 - 1


class InventoryConflict(LookupError):
    pass


def initialize(db):
    with database.connect(db) as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS local_character_instances (
                user_id TEXT NOT NULL REFERENCES original_test_saves(user_id) ON DELETE CASCADE,
                char_id INTEGER NOT NULL CHECK(typeof(char_id) = 'integer' AND char_id BETWEEN 0 AND 2147483647),
                serial_no INTEGER NOT NULL CHECK(typeof(serial_no) = 'integer' AND serial_no BETWEEN 0 AND 2147483647),
                data TEXT NOT NULL,
                PRIMARY KEY (user_id, char_id, serial_no)
            );
            CREATE TABLE IF NOT EXISTS local_character_test_bootstrap (
                user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS local_character_formation (
                user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE,
                equip_tbl_id INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS local_character_formation_tables (
                user_id TEXT NOT NULL REFERENCES original_test_saves(user_id) ON DELETE CASCADE,
                tbl_id INTEGER NOT NULL,
                PRIMARY KEY (user_id, tbl_id)
            );
            CREATE TABLE IF NOT EXISTS local_character_formation_slots (
                user_id TEXT NOT NULL,
                tbl_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                char_id INTEGER,
                serial_no INTEGER,
                PRIMARY KEY (user_id, tbl_id, position),
                FOREIGN KEY (user_id, tbl_id) REFERENCES local_character_formation_tables(user_id, tbl_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (user_id, char_id, serial_no)
                    REFERENCES local_character_instances(user_id, char_id, serial_no),
                CHECK ((char_id IS NULL AND serial_no IS NULL) OR
                       (char_id IS NOT NULL AND serial_no IS NOT NULL))
            );
        """)


def _integer(value):
    return type(value) is int and 0 <= value <= MAX_INT


def _save_exists(connection, user_id):
    return connection.execute(
        "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
    ).fetchone() is not None


def test_bootstrapped(db, user_id):
    with database.connect(db) as connection:
        return connection.execute(
            "SELECT 1 FROM local_character_test_bootstrap WHERE user_id = ?", (user_id,)
        ).fetchone() is not None


def _encode_character(character):
    if (not isinstance(character, dict) or not _integer(character.get("char_id"))
            or not _integer(character.get("serial_no"))
            or not _integer(character.get("lv")) or character["lv"] == 0
            or not _integer(character.get("exp"))
            or not isinstance(character.get("param"), dict)
            or character["param"].get("em_id") != character["char_id"]
            or type(character["param"].get("em_id")) is not int):
        raise ValueError("invalid character instance")
    try:
        data = json.dumps(character, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        json.loads(data)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("invalid character instance") from None
    return data


def grant(db, user_id, character):
    """仅供服务内部授予已经准备好的实例，不提供客户端授予接口。"""
    data = _encode_character(character)
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if not _save_exists(connection, user_id):
            return None
        connection.execute(
            "INSERT INTO local_character_instances VALUES (?, ?, ?, ?)",
            (user_id, character["char_id"], character["serial_no"], data),
        )
        connection.commit()
        return True


def bootstrap_test_character(db, user_id, character):
    """由已有测试存档及教程测试角色初始化，不覆盖现有库存或编队。"""
    data = _encode_character(character)
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            row = connection.execute(
                "SELECT character_id FROM original_test_saves WHERE user_id = ?", (user_id,)
            ).fetchone()
            if row is None:
                return None
            if connection.execute(
                "SELECT 1 FROM local_character_test_bootstrap WHERE user_id = ?", (user_id,)
            ).fetchone():
                return True
            if row[0] != character["char_id"]:
                raise ValueError("test starter does not match save")
            for table in ("local_character_instances", "local_character_formation",
                          "local_character_formation_tables"):
                if connection.execute(
                    f"SELECT 1 FROM {table} WHERE user_id = ? LIMIT 1", (user_id,)
                ).fetchone():
                    raise InventoryConflict("character inventory already initialized")
            connection.execute(
                "INSERT INTO local_character_instances VALUES (?, ?, ?, ?)",
                (user_id, character["char_id"], character["serial_no"], data),
            )
            connection.execute(
                "INSERT INTO local_character_formation_tables VALUES (?, 0)", (user_id,)
            )
            connection.execute(
                "INSERT INTO local_character_formation_slots VALUES (?, 0, 0, ?, ?)",
                (user_id, character["char_id"], character["serial_no"]),
            )
            for position in range(1, 5):
                connection.execute(
                    "INSERT INTO local_character_formation_slots VALUES (?, 0, ?, NULL, NULL)",
                    (user_id, position),
                )
            connection.execute(
                "INSERT INTO local_character_formation VALUES (?, 0)", (user_id,)
            )
            connection.execute(
                "INSERT INTO local_character_test_bootstrap VALUES (?)", (user_id,)
            )
            return True


def stock(db, user_id):
    with database.connect(db) as connection:
        if not _save_exists(connection, user_id):
            return None
        rows = connection.execute(
            "SELECT data FROM local_character_instances WHERE user_id = ? ORDER BY char_id, serial_no",
            (user_id,),
        ).fetchall()
        return {"stock_array": [json.loads(row[0]) for row in rows]}


def mypage_stock(db, user_id):
    result = stock(db, user_id)
    return None if result is None else {"stockCharaList": result["stock_array"]}


def count(db, user_id):
    with database.connect(db) as connection:
        if not _save_exists(connection, user_id):
            return None
        row = connection.execute(
            "SELECT COUNT(*) FROM local_character_instances WHERE user_id = ?", (user_id,)
        ).fetchone()
        return {"num": row[0]}


def save_formation(db, user_id, equip_tbl_id, tables):
    """内部规范格式为 tblId 和 slotList；None 表示保留当前选择或空槽。"""
    if (equip_tbl_id is not None and not _integer(equip_tbl_id)) or not isinstance(tables, list):
        raise ValueError("invalid formation")
    seen_tables = set()
    for table in tables:
        if (not isinstance(table, dict) or set(table) != {"tblId", "slotList"}
                or not _integer(table["tblId"]) or table["tblId"] in seen_tables
                or not isinstance(table["slotList"], list)):
            raise ValueError("invalid formation table")
        seen_tables.add(table["tblId"])
        seen_characters = set()
        for slot in table["slotList"]:
            if slot is None:
                continue
            if (not isinstance(slot, dict) or set(slot) != {"id", "sn"}
                    or not _integer(slot["id"]) or not _integer(slot["sn"])):
                raise ValueError("invalid formation slot")
            key = (slot["id"], slot["sn"])
            if key in seen_characters:
                raise ValueError("duplicate formation character")
            seen_characters.add(key)
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if not _save_exists(connection, user_id):
            return None
        if equip_tbl_id is None:
            current = connection.execute(
                "SELECT equip_tbl_id FROM local_character_formation WHERE user_id = ?", (user_id,)
            ).fetchone()
            if current is None:
                raise LookupError("formation not initialized")
            equip_tbl_id = current[0]
        for table in tables:
            for slot in table["slotList"]:
                if slot is not None and not connection.execute(
                    "SELECT 1 FROM local_character_instances WHERE user_id = ? AND char_id = ? AND serial_no = ?",
                    (user_id, slot["id"], slot["sn"]),
                ).fetchone():
                    raise LookupError("formation character not owned")
        for table in tables:
            table_id = table["tblId"]
            connection.execute(
                "INSERT OR IGNORE INTO local_character_formation_tables VALUES (?, ?)",
                (user_id, table_id),
            )
            connection.execute(
                "DELETE FROM local_character_formation_slots WHERE user_id = ? AND tbl_id = ?",
                (user_id, table_id),
            )
            for position, slot in enumerate(table["slotList"]):
                connection.execute(
                    "INSERT INTO local_character_formation_slots VALUES (?, ?, ?, ?, ?)",
                    (user_id, table_id, position, None if slot is None else slot["id"],
                     None if slot is None else slot["sn"]),
                )
        if not connection.execute(
            "SELECT 1 FROM local_character_formation_tables WHERE user_id = ? AND tbl_id = ?",
            (user_id, equip_tbl_id),
        ).fetchone():
            raise LookupError("selected formation not found")
        connection.execute(
            "INSERT INTO local_character_formation VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET equip_tbl_id = excluded.equip_tbl_id",
            (user_id, equip_tbl_id),
        )
        connection.commit()
        return True


def equip_data(db, user_id):
    with database.connect(db) as connection:
        connection.execute("BEGIN")
        if not _save_exists(connection, user_id):
            return None
        selected = connection.execute(
            "SELECT equip_tbl_id FROM local_character_formation WHERE user_id = ?", (user_id,)
        ).fetchone()
        if selected is None:
            raise LookupError("formation not initialized")
        rows = connection.execute(
            "SELECT t.tbl_id, s.position, c.data FROM local_character_formation_tables t "
            "LEFT JOIN local_character_formation_slots s ON s.user_id = t.user_id AND s.tbl_id = t.tbl_id "
            "LEFT JOIN local_character_instances c ON c.user_id = s.user_id "
            "AND c.char_id = s.char_id AND c.serial_no = s.serial_no "
            "WHERE t.user_id = ? ORDER BY t.tbl_id, s.position",
            (user_id,),
        ).fetchall()
        tables = []
        for table_id, position, data in rows:
            if not tables or tables[-1]["tbl_id"] != table_id:
                tables.append({"tbl_id": table_id, "charaList": []})
            if position is not None:
                tables[-1]["charaList"].append({"char_id": -1} if data is None else json.loads(data))
        return {"equipData": {"equip_tbl_id": selected[0], "tbl_list": tables}}


def home_party(db, user_id):
    equipment = equip_data(db, user_id)
    if equipment is None:
        return None
    data = equipment["equipData"]
    selected = next((table for table in data["tbl_list"]
                     if table["tbl_id"] == data["equip_tbl_id"]), None)
    if selected is None:
        raise LookupError("formation not initialized")
    party = []
    for character in selected["charaList"]:
        if character["char_id"] == -1:
            continue
        param = character.get("param")
        if (not isinstance(param, dict)
                or not _integer(param.get("model_id"))
                or not _integer(param.get("em_attribute"))):
            raise LookupError("character appearance unavailable")
        party.append({"iImageNo": param["model_id"], "iAttribute": param["em_attribute"]})
    if not party:
        raise LookupError("formation has no characters")
    return party
