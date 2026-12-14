"""本地测试账号的共享余额；初始余额为本地规则。"""

import database


def initialize(db):
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS local_wallets ("
            "user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "money INTEGER NOT NULL CHECK(typeof(money) = 'integer' AND money BETWEEN 0 AND 2147483647), "
            "anitama INTEGER NOT NULL CHECK(typeof(anitama) = 'integer' AND anitama BETWEEN 0 AND 2147483647))"
        )
        legacy = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'local_item_wallets'"
        ).fetchone()
        if legacy:
            conflicts = connection.execute(
                "SELECT 1 FROM local_item_wallets old JOIN local_wallets current USING(user_id) "
                "WHERE old.money IS NOT current.money OR old.anitama IS NOT current.anitama LIMIT 1"
            ).fetchone()
            if conflicts:
                raise ValueError("conflicting wallet balances")
            connection.execute(
                "INSERT INTO local_wallets SELECT old.user_id, old.money, old.anitama "
                "FROM local_item_wallets old WHERE NOT EXISTS "
                "(SELECT 1 FROM local_wallets current WHERE current.user_id = old.user_id)"
            )
            connection.execute("DROP TABLE local_item_wallets")
        connection.commit()


def balance(db, user_id):
    with database.connect(db) as connection:
        row = connection.execute(
            "SELECT COALESCE(w.money, 0), COALESCE(w.anitama, 0) "
            "FROM original_test_saves s LEFT JOIN local_wallets w ON w.user_id = s.user_id "
            "WHERE s.user_id = ?", (user_id,)
        ).fetchone()
        return None if row is None else {"money": row[0], "anitama": row[1]}
