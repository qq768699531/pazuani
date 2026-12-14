"""本地账号设置；初始关闭各选项，原服务默认值未确认。"""

import database


REMOTE_FIELDS = (
    "rem_gacha", "rem_gacha_10", "rem_gacha_boss", "rem_battle",
    "rem_friend", "rem_help", "rem_evo",
)


def initialize(db):
    with database.connect(db) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_preferences ("
            "user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "awake_picture INTEGER NOT NULL DEFAULT 0, "
            "rem_gacha INTEGER NOT NULL DEFAULT 0, rem_gacha_10 INTEGER NOT NULL DEFAULT 0, "
            "rem_gacha_boss INTEGER NOT NULL DEFAULT 0, rem_battle INTEGER NOT NULL DEFAULT 0, "
            "rem_friend INTEGER NOT NULL DEFAULT 0, rem_help INTEGER NOT NULL DEFAULT 0, "
            "rem_evo INTEGER NOT NULL DEFAULT 0)"
        )
        connection.commit()


def get(db, user_id):
    with database.connect(db) as connection:
        row = connection.execute(
            "SELECT COALESCE(p.awake_picture, 0), COALESCE(p.rem_gacha, 0), "
            "COALESCE(p.rem_gacha_10, 0), COALESCE(p.rem_gacha_boss, 0), "
            "COALESCE(p.rem_battle, 0), COALESCE(p.rem_friend, 0), "
            "COALESCE(p.rem_help, 0), COALESCE(p.rem_evo, 0) "
            "FROM original_test_saves s LEFT JOIN original_test_preferences p "
            "ON p.user_id = s.user_id WHERE s.user_id = ?", (user_id,)
        ).fetchone()
    if row is None:
        return None
    return {"awake_picture": row[0], **dict(zip(REMOTE_FIELDS, row[1:]))}


def set_picture(db, user_id, value):
    with database.connect(db) as connection:
        connection.execute(
            "INSERT INTO original_test_preferences (user_id, awake_picture) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET awake_picture = excluded.awake_picture",
            (user_id, value),
        )
        connection.commit()


def set_remote(db, user_id, values):
    with database.connect(db) as connection:
        connection.execute(
            "INSERT INTO original_test_preferences "
            "(user_id, rem_gacha, rem_gacha_10, rem_gacha_boss, rem_battle, "
            "rem_friend, rem_help, rem_evo) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET rem_gacha = excluded.rem_gacha, "
            "rem_gacha_10 = excluded.rem_gacha_10, rem_gacha_boss = excluded.rem_gacha_boss, "
            "rem_battle = excluded.rem_battle, rem_friend = excluded.rem_friend, "
            "rem_help = excluded.rem_help, rem_evo = excluded.rem_evo",
            (user_id, *(values[name] for name in REMOTE_FIELDS)),
        )
        connection.commit()
