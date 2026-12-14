"""本地测试存档的 SQLite 存储。"""

import database


TUTORIAL_CLEAR = 9


def initialize(db):
    with database.connect(db) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_saves ("
            "user_id TEXT PRIMARY KEY, character_id INTEGER NOT NULL)"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_pending_tutorial ("
            "user_id TEXT PRIMARY KEY, progress INTEGER NOT NULL DEFAULT 0)"
        )
        columns = {row[1] for row in connection.execute(
            "PRAGMA table_info(original_test_pending_tutorial)"
        )}
        if "progress" not in columns:
            connection.execute(
                "ALTER TABLE original_test_pending_tutorial "
                "ADD COLUMN progress INTEGER NOT NULL DEFAULT 0"
            )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_completed_tutorial ("
            "user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE)"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_tutorial_topics ("
            "user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "seen INTEGER NOT NULL CHECK(seen BETWEEN 0 AND 4294967295))"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_story_played ("
            "user_id TEXT NOT NULL, adv_part_id INTEGER NOT NULL, event_type INTEGER NOT NULL, "
            "PRIMARY KEY (user_id, adv_part_id, event_type))"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_user_items ("
            "user_id TEXT NOT NULL REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "item_id INTEGER NOT NULL CHECK(typeof(item_id) = 'integer' "
            "AND item_id BETWEEN -2147483648 AND 2147483647), "
            "num INTEGER NOT NULL CHECK(typeof(num) = 'integer' "
            "AND num BETWEEN 0 AND 2147483647), "
            "use_item_id INTEGER NOT NULL CHECK(typeof(use_item_id) = 'integer' "
            "AND use_item_id BETWEEN -2147483648 AND 2147483647), "
            "name TEXT NOT NULL CHECK(typeof(name) = 'text'), "
            "txt TEXT NOT NULL CHECK(typeof(txt) = 'text'), "
            "ctgry_id INTEGER NOT NULL CHECK(typeof(ctgry_id) = 'integer' "
            "AND ctgry_id BETWEEN -2147483648 AND 2147483647), "
            "icon_id INTEGER NOT NULL CHECK(typeof(icon_id) = 'integer' "
            "AND icon_id BETWEEN -2147483648 AND 2147483647), "
            "PRIMARY KEY (user_id, item_id))"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_tutorial_bp ("
            "user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "remaining INTEGER NOT NULL CHECK(remaining BETWEEN 0 AND 1), "
            "consumed INTEGER NOT NULL CHECK(consumed IN (0, 1)))"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_boss_results ("
            "user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "damage INTEGER NOT NULL CHECK(damage >= 0), "
            "medal_boost_rate REAL NOT NULL, "
            "remaining_bp INTEGER NOT NULL CHECK(remaining_bp BETWEEN 0 AND 1))"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_mail ("
            "user_id TEXT NOT NULL REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "uid TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, "
            "received_at TEXT NOT NULL, is_html INTEGER NOT NULL CHECK(is_html IN (0, 1)), "
            "opened INTEGER NOT NULL CHECK(opened IN (0, 1)), "
            "PRIMARY KEY (user_id, uid))"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_mission_battles ("
            "user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE, "
            "parameters TEXT NOT NULL)"
        )
        connection.commit()


def tutorial_pending(db, user_id):
    with database.connect(db) as connection:
        return connection.execute(
            "SELECT 1 FROM original_test_pending_tutorial WHERE user_id = ?", (user_id,)
        ).fetchone() is not None


def is_tutorial_complete(db, user_id):
    with database.connect(db) as connection:
        return connection.execute(
            "SELECT 1 FROM original_test_completed_tutorial WHERE user_id = ?", (user_id,)
        ).fetchone() is not None


def tutorial_progress(db, user_id):
    with database.connect(db) as connection:
        row = connection.execute(
            "SELECT progress FROM original_test_pending_tutorial WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is not None:
            return row[0]
        completed = connection.execute(
            "SELECT 1 FROM original_test_completed_tutorial WHERE user_id = ?", (user_id,)
        ).fetchone()
        return TUTORIAL_CLEAR if completed else 0


def update_tutorial_progress(db, user_id, progress):
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT p.progress FROM original_test_pending_tutorial p "
            "JOIN original_test_saves s ON s.user_id = p.user_id WHERE p.user_id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            return progress == TUTORIAL_CLEAR and connection.execute(
                "SELECT 1 FROM original_test_completed_tutorial WHERE user_id = ?", (user_id,)
            ).fetchone() is not None
        if progress < row[0]:
            return False
        if progress == TUTORIAL_CLEAR:
            connection.execute(
                "INSERT INTO original_test_completed_tutorial (user_id) VALUES (?)", (user_id,)
            )
            connection.execute(
                "DELETE FROM original_test_pending_tutorial WHERE user_id = ?", (user_id,)
            )
        else:
            connection.execute(
                "UPDATE original_test_pending_tutorial SET progress = ? WHERE user_id = ?",
                (progress, user_id),
            )
        connection.commit()
        return True


def tutorial_topics(db, user_id):
    with database.connect(db) as connection:
        row = connection.execute(
            "SELECT COALESCE(t.seen, 0) FROM original_test_saves s "
            "LEFT JOIN original_test_tutorial_topics t ON t.user_id = s.user_id "
            "WHERE s.user_id = ?", (user_id,)
        ).fetchone()
        return None if row is None else row[0]


def update_tutorial_topics(db, user_id, seen):
    with database.connect(db) as connection:
        connection.execute(
            "INSERT INTO original_test_tutorial_topics (user_id, seen) "
            "SELECT user_id, ? FROM original_test_saves WHERE user_id = ? "
            "ON CONFLICT(user_id) DO UPDATE SET seen = seen | excluded.seen",
            (seen, user_id),
        )
        changed = connection.total_changes > 0
        connection.commit()
        return changed


def mark_tutorial_complete(db, user_id):
    """将本地待教程存档原子切换为完成状态，允许重复提交。"""
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(
            "SELECT 1 FROM original_test_completed_tutorial WHERE user_id = ?", (user_id,)
        ).fetchone():
            return True
        row = connection.execute(
            "SELECT 1 FROM original_test_saves s "
            "JOIN original_test_pending_tutorial p ON p.user_id = s.user_id "
            "WHERE s.user_id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return False
        connection.execute(
            "INSERT INTO original_test_completed_tutorial (user_id) VALUES (?)", (user_id,))
        connection.execute(
            "DELETE FROM original_test_pending_tutorial WHERE user_id = ?", (user_id,))
        connection.commit()
        return True


def tutorial_character(db, user_id):
    with database.connect(db) as connection:
        row = connection.execute(
            "SELECT s.character_id FROM original_test_saves s "
            "JOIN original_test_pending_tutorial p ON p.user_id = s.user_id "
            "WHERE s.user_id = ?", (user_id,)
        ).fetchone()
    return row[0] if row else None


def supported_character(db, user_id):
    with database.connect(db) as connection:
        row = connection.execute(
            "SELECT s.character_id FROM original_test_saves s WHERE s.user_id = ? "
            "AND (EXISTS (SELECT 1 FROM original_test_pending_tutorial p "
            "WHERE p.user_id = s.user_id) OR EXISTS "
            "(SELECT 1 FROM original_test_completed_tutorial c WHERE c.user_id = s.user_id))",
            (user_id,)
        ).fetchone()
    return row[0] if row else None


def items(db, user_id):
    with database.connect(db) as connection:
        rows = connection.execute(
            "SELECT i.item_id, i.num, i.use_item_id, i.name, i.txt, i.ctgry_id, i.icon_id "
            "FROM original_test_saves s LEFT JOIN original_test_user_items i "
            "ON i.user_id = s.user_id WHERE s.user_id = ? ORDER BY i.item_id",
            (user_id,)
        ).fetchall()
    if not rows:
        return None
    return [row for row in rows if row[0] is not None]


def item_parameters(db, user_id, item_id):
    with database.connect(db) as connection:
        return connection.execute(
            "SELECT i.use_item_id, i.name, i.txt, i.ctgry_id, i.icon_id "
            "FROM original_test_saves s LEFT JOIN original_test_user_items i "
            "ON i.user_id = s.user_id AND i.item_id = ? WHERE s.user_id = ?",
            (item_id, user_id)
        ).fetchone()


def unopened_mail_count(db, user_id):
    with database.connect(db) as connection:
        row = connection.execute(
            "SELECT count(m.uid) FROM original_test_saves s "
            "LEFT JOIN original_test_mail m ON m.user_id = s.user_id AND m.opened = 0 "
            "WHERE s.user_id = ? GROUP BY s.user_id", (user_id,)
        ).fetchone()
    return row[0] if row is not None else None


def tutorial_bp(db, user_id):
    with database.connect(db) as connection:
        row = connection.execute(
            "SELECT COALESCE(b.remaining, 1) FROM original_test_saves s "
            "LEFT JOIN original_test_tutorial_bp b ON b.user_id = s.user_id "
            "WHERE s.user_id = ? AND (EXISTS (SELECT 1 FROM original_test_pending_tutorial p "
            "WHERE p.user_id = s.user_id) OR EXISTS "
            "(SELECT 1 FROM original_test_completed_tutorial c WHERE c.user_id = s.user_id))",
            (user_id,)
        ).fetchone()
    return row[0] if row is not None else None


def consume_tutorial_bp(db, user_id):
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT COALESCE(b.remaining, 1), COALESCE(b.consumed, 0) "
            "FROM original_test_saves s "
            "JOIN original_test_pending_tutorial p ON p.user_id = s.user_id "
            "LEFT JOIN original_test_tutorial_bp b ON b.user_id = s.user_id "
            "WHERE s.user_id = ?", (user_id,)
        ).fetchone()
        if row is None or (row[0] < 1 and not row[1]):
            return False
        if not row[1]:
            connection.execute(
                "INSERT INTO original_test_tutorial_bp (user_id, remaining, consumed) "
                "VALUES (?, 0, 1) ON CONFLICT(user_id) DO UPDATE "
                "SET remaining = 0, consumed = 1", (user_id,)
            )
        connection.commit()
        return True


def record_tutorial_boss_result(db, user_id, damage, rate):
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT r.damage, r.medal_boost_rate, r.remaining_bp, b.remaining, b.consumed "
            "FROM original_test_pending_tutorial p "
            "JOIN original_test_saves s ON s.user_id = p.user_id "
            "JOIN original_test_tutorial_bp b ON b.user_id = s.user_id "
            "LEFT JOIN original_test_boss_results r ON r.user_id = s.user_id "
            "WHERE s.user_id = ?", (user_id,)
        ).fetchone()
        if row is None or not row[4]:
            return None
        if row[0] is not None:
            return row[2] if row[0] == damage and row[1] == rate else None
        connection.execute(
            "INSERT INTO original_test_boss_results "
            "(user_id, damage, medal_boost_rate, remaining_bp) VALUES (?, ?, ?, ?)",
            (user_id, damage, rate, row[3])
        )
        connection.commit()
        return row[3]


def record_tutorial_mission_battle(db, user_id, parameters):
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT m.parameters FROM original_test_pending_tutorial p "
            "JOIN original_test_boss_results b ON b.user_id = p.user_id "
            "LEFT JOIN original_test_mission_battles m ON m.user_id = p.user_id "
            "WHERE p.user_id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return False
        if row[0] is not None:
            return row[0] == parameters
        connection.execute(
            "INSERT INTO original_test_mission_battles (user_id, parameters) VALUES (?, ?)",
            (user_id, parameters)
        )
        connection.commit()
        return True


def record_story_played(db, user_id, adv_part_id, event_type):
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT 1 FROM original_test_saves s "
            "JOIN original_test_pending_tutorial p ON p.user_id = s.user_id "
            "WHERE s.user_id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return False
        connection.execute(
            "INSERT INTO original_test_story_played (user_id, adv_part_id, event_type) "
            "VALUES (?, ?, ?) ON CONFLICT (user_id, adv_part_id, event_type) DO NOTHING",
            (user_id, adv_part_id, event_type)
        )
        connection.commit()
        return True


def create_save(db, user_id, character_id):
    with database.connect(db) as connection:
        created = connection.execute(
            "INSERT INTO original_test_saves (user_id, character_id) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO NOTHING", (user_id, character_id)
        )
        if created.rowcount:
            connection.execute(
                "INSERT INTO original_test_pending_tutorial (user_id) VALUES (?)", (user_id,)
            )
        connection.commit()


def save_exists(db, user_id):
    with database.connect(db) as connection:
        return connection.execute(
            "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
        ).fetchone() is not None
