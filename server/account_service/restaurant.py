"""本地餐厅状态；初始空腹、不衰减及不开启活动均为自建规则。"""

from datetime import datetime, timezone

import database


SCHEMA = """
CREATE TABLE IF NOT EXISTS original_test_restaurant (
    user_id TEXT PRIMARY KEY REFERENCES original_test_saves(user_id) ON DELETE CASCADE,
    manpuku_rate REAL NOT NULL DEFAULT 0
        CHECK(typeof(manpuku_rate) IN ('integer', 'real') AND manpuku_rate BETWEEN 0 AND 1),
    last_home_at TEXT,
    last_exit_at TEXT,
    realtime_countdown_end INTEGER NOT NULL DEFAULT 0
        CHECK(realtime_countdown_end IN (0, 1))
);
"""

LOCAL_TEST_ODANGO_PRICE = 100
LOCAL_TEST_GAINS = (0.1, 0.2, 0.3, 0.4, 0.5)
LOCAL_TEST_GAUGE_LIMITS = {
    "gauge_red_white_limit": 100, "gauge_red_limit": 80,
    "gauge_orange_limit": 60, "gauge_yellow_limit": 40,
    "gauge_white_limit": 20, "gauge_black_limit": 0,
}
MAX_INT = 2 ** 31 - 1


class InsufficientMoney(LookupError):
    pass


class InsufficientItems(LookupError):
    pass


class AlreadyFull(LookupError):
    pass


def _test_rules_enabled(allow_test_defaults):
    if type(allow_test_defaults) is not bool:
        raise ValueError("invalid restaurant test mode")
    if not allow_test_defaults:
        raise LookupError("restaurant rules unavailable outside local test mode")


def details(db, user_id, character_catalog, *, allow_test_defaults=False):
    _test_rules_enabled(allow_test_defaults)
    with database.connect(db) as connection:
        connection.execute("BEGIN")
        with connection:
            row = connection.execute(
                "SELECT s.character_id, COALESCE(r.manpuku_rate, 0) "
                "FROM original_test_saves s LEFT JOIN original_test_restaurant r "
                "ON r.user_id = s.user_id WHERE s.user_id = ?", (user_id,),
            ).fetchone()
            if row is None:
                return None
            character = None if character_catalog is None else character_catalog.get(row[0])
            if character is None:
                raise LookupError("restaurant character data unavailable")
            if (not isinstance(character, dict)
                    or not isinstance(character.get("name"), str) or not character["name"]
                    or type(character.get("model_id")) is not int
                    or not 0 < character["model_id"] <= MAX_INT):
                raise ValueError("invalid restaurant character data")
            return {
                "manpuku_rate": float(row[1]),
                "model_id": character["model_id"], "chara_name": character["name"],
                **LOCAL_TEST_GAUGE_LIMITS,
                "odango_price": LOCAL_TEST_ODANGO_PRICE,
                "is_reward_get": False, "is_reduce_gauge": False,
                "reduce_gauge_rate": 0.0, "reward": None,
                "add_param": {"hp_max": 0, "attack_max": 0, "recovery_max": 0},
            }


def give(db, user_id, osyokuji_type, *, allow_test_defaults=False):
    _test_rules_enabled(allow_test_defaults)
    if type(osyokuji_type) is not int or not 0 <= osyokuji_type <= 4:
        raise ValueError("invalid restaurant meal")
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            row = connection.execute(
                "SELECT COALESCE(r.manpuku_rate, 0) FROM original_test_saves s "
                "LEFT JOIN original_test_restaurant r ON r.user_id = s.user_id "
                "WHERE s.user_id = ?", (user_id,),
            ).fetchone()
            if row is None:
                return None
            if row[0] >= 1:
                raise AlreadyFull("restaurant already full")
            if osyokuji_type == 0:
                changed = connection.execute(
                    "UPDATE local_wallets SET money = money - ? "
                    "WHERE user_id = ? AND money >= ?",
                    (LOCAL_TEST_ODANGO_PRICE, user_id, LOCAL_TEST_ODANGO_PRICE),
                ).rowcount
                if not changed:
                    raise InsufficientMoney("insufficient restaurant money")
            else:
                changed = connection.execute(
                    "UPDATE original_test_user_items SET num = num - 1 "
                    "WHERE user_id = ? AND item_id = ? AND num >= 1",
                    (user_id, 50 + osyokuji_type),
                ).rowcount
                if not changed:
                    raise InsufficientItems("insufficient restaurant items")
            rate = min(1.0, round(row[0] + LOCAL_TEST_GAINS[osyokuji_type], 6))
            connection.execute(
                "INSERT INTO original_test_restaurant (user_id, manpuku_rate) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET manpuku_rate = excluded.manpuku_rate",
                (user_id, rate),
            )
            return {"manpuku_rate": rate, "osyokujiType": osyokuji_type, "reward": None}


def initialize(db):
    with database.connect(db) as connection:
        connection.executescript(SCHEMA)


def _server_date(now):
    if now is None:
        now = datetime.now(timezone.utc)
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("restaurant time must have a timezone")
    # 与客户端当天倒计时使用同一日历，避免本机时区改变服务日期。
    return now.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def home(db, user_id, is_realtime_countdown_end, *, now=None):
    if type(is_realtime_countdown_end) is not bool:
        raise ValueError("invalid restaurant countdown flag")
    server_date = _server_date(now)
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            if connection.execute(
                "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
            ).fetchone() is None:
                return None
            connection.execute(
                "INSERT INTO original_test_restaurant "
                "(user_id, last_home_at, realtime_countdown_end) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET "
                "last_home_at = excluded.last_home_at, "
                "realtime_countdown_end = excluded.realtime_countdown_end",
                (user_id, server_date, int(is_realtime_countdown_end)),
            )
            rate = connection.execute(
                "SELECT manpuku_rate FROM original_test_restaurant WHERE user_id = ?",
                (user_id,),
            ).fetchone()[0]
            return {
                "is_reduce_gauge": False,
                "is_count_down": False,
                "is_event": False,
                "reduce_gauge_rate": 0.0,
                "manpuku_rate": float(rate),
                "server_date": server_date,
            }


def exit_restaurant(db, user_id, *, now=None):
    server_date = _server_date(now)
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE")
        with connection:
            if connection.execute(
                "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
            ).fetchone() is None:
                return None
            connection.execute(
                "INSERT INTO original_test_restaurant (user_id, last_exit_at) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET last_exit_at = excluded.last_exit_at",
                (user_id, server_date),
            )
            return {}
