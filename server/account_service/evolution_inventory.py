"""本地进化素材库存；出售单价及余额由本地数据提供，原服务规则未确认。"""

import database


MAX_INT = 2 ** 31 - 1
FIELDS = (
    "evo_item_id", "evo_item_num", "entry_date", "ctgry_id", "icon_id",
    "price", "anitama", "evolveitem_name", "evolveitem_message", "got_flag",
)


def initialize(db):
    with database.connect(db) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS local_evolution_items ("
            "user_id TEXT NOT NULL REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "evo_item_id INTEGER NOT NULL CHECK(typeof(evo_item_id) = 'integer' "
            "AND evo_item_id BETWEEN 0 AND 2147483647), "
            "evo_item_num INTEGER NOT NULL CHECK(typeof(evo_item_num) = 'integer' "
            "AND evo_item_num BETWEEN 0 AND 2147483647), "
            "entry_date INTEGER NOT NULL CHECK(typeof(entry_date) = 'integer' "
            "AND entry_date BETWEEN -2147483648 AND 2147483647), "
            "ctgry_id INTEGER NOT NULL CHECK(typeof(ctgry_id) = 'integer' "
            "AND ctgry_id BETWEEN -2147483648 AND 2147483647), "
            "icon_id INTEGER NOT NULL CHECK(typeof(icon_id) = 'integer' "
            "AND icon_id BETWEEN -2147483648 AND 2147483647), "
            "price INTEGER NOT NULL CHECK(typeof(price) = 'integer' AND price BETWEEN 0 AND 2147483647), "
            "anitama INTEGER NOT NULL CHECK(typeof(anitama) = 'integer' AND anitama BETWEEN 0 AND 2147483647), "
            "evolveitem_name TEXT NOT NULL CHECK(typeof(evolveitem_name) = 'text'), "
            "evolveitem_message TEXT NOT NULL CHECK(typeof(evolveitem_message) = 'text'), "
            "got_flag INTEGER NOT NULL CHECK(typeof(got_flag) = 'integer' AND got_flag IN (0, 1)), "
            "PRIMARY KEY(user_id, evo_item_id))"
        )
        connection.commit()


def stock(db, user_id):
    with database.connect(db) as connection:
        if connection.execute(
                "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
        ).fetchone() is None:
            return None
        rows = connection.execute(
            "SELECT evo_item_id, evo_item_num, entry_date, ctgry_id, icon_id, price, "
            "anitama, evolveitem_name, evolveitem_message, got_flag "
            "FROM local_evolution_items WHERE user_id = ? ORDER BY evo_item_id",
            (user_id,),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(zip(FIELDS, row))
        item["got_flag"] = bool(item["got_flag"])
        result.append(item)
    return {"item_array": result}


def sell(db, user_id, item_id, num):
    if (type(item_id) is not int or not 0 <= item_id <= MAX_INT
            or type(num) is not int or not 1 <= num <= MAX_INT):
        raise ValueError("invalid evolution item sale")
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(
                "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
        ).fetchone() is None:
            return None
        item = connection.execute(
            "SELECT evo_item_num, price, anitama FROM local_evolution_items "
            "WHERE user_id = ? AND evo_item_id = ?", (user_id, item_id),
        ).fetchone()
        if item is None or item[0] < num:
            raise LookupError("insufficient evolution items")
        connection.execute(
            "INSERT OR IGNORE INTO local_wallets (user_id, money, anitama) VALUES (?, 0, 0)",
            (user_id,),
        )
        wallet = connection.execute(
            "SELECT money, anitama FROM local_wallets WHERE user_id = ?", (user_id,),
        ).fetchone()
        sell_money, sell_anitama = item[1] * num, item[2] * num
        new_money, new_anitama = wallet[0] + sell_money, wallet[1] + sell_anitama
        if new_money > MAX_INT or new_anitama > MAX_INT:
            raise OverflowError("item wallet limit exceeded")
        connection.execute(
            "UPDATE local_evolution_items SET evo_item_num = evo_item_num - ? "
            "WHERE user_id = ? AND evo_item_id = ?", (num, user_id, item_id),
        )
        connection.execute(
            "UPDATE local_wallets SET money = ?, anitama = ? WHERE user_id = ?",
            (new_money, new_anitama, user_id),
        )
        connection.commit()
        return {"sell_money": sell_money, "new_money": new_money,
                "sell_anitama": sell_anitama, "new_anitama": new_anitama}
