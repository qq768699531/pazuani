"""本地邮件领域；原服务端排序、分页、投递和奖励规则未确认。

调用方负责身份验证、初始化存档表、共享钱包表和本模块附件表，以及 HTTP 映射。
分页从 1 开始，每页 20 条，按接收时间文本及 uid 降序；空邮箱仍有第 1 页。
本地投递只支持无附件和货币附件；money 和 anitama 为本次领取增量。
不存在的存档返回 None，不存在的邮件抛出 LookupError，错误参数抛出 ValueError。
"""

from contextlib import contextmanager

import database


PAGE_SIZE = 20
MAX_INT = 2 ** 31 - 1


@contextmanager
def _transaction(db, *, write=False):
    with database.connect(db) as connection:
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        with connection:
            yield connection


def _save_exists(connection, user_id):
    return connection.execute(
        "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
    ).fetchone() is not None


def initialize(db):
    with _transaction(db, write=True) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS local_mail_rewards ("
            "user_id TEXT NOT NULL, uid TEXT NOT NULL, "
            "money INTEGER NOT NULL CHECK(typeof(money) = 'integer' AND money BETWEEN 0 AND 2147483647), "
            "anitama INTEGER NOT NULL CHECK(typeof(anitama) = 'integer' AND anitama BETWEEN 0 AND 2147483647), "
            "claimed INTEGER NOT NULL CHECK(claimed IN (0, 1)), "
            "PRIMARY KEY (user_id, uid), FOREIGN KEY (user_id, uid) "
            "REFERENCES original_test_mail(user_id, uid) ON DELETE CASCADE)"
        )


def deliver(db, user_id, uid, subject, body, received_at, is_html, *, money=0, anitama=0):
    """本地投递；相同 uid 与内容可重试，内容冲突时不覆盖已有邮件。"""
    if (not isinstance(uid, str) or not uid
            or any(not isinstance(value, str) for value in (subject, body, received_at))
            or type(is_html) is not bool
            or any(type(value) is not int or not 0 <= value <= MAX_INT
                   for value in (money, anitama))):
        raise ValueError("invalid mail delivery")
    with _transaction(db, write=True) as connection:
        if not _save_exists(connection, user_id):
            return None
        existing = connection.execute(
            "SELECT m.subject, m.body, m.received_at, m.is_html, r.money, r.anitama "
            "FROM original_test_mail m LEFT JOIN local_mail_rewards r "
            "ON r.user_id = m.user_id AND r.uid = m.uid WHERE m.user_id = ? AND m.uid = ?",
            (user_id, uid)
        ).fetchone()
        if existing is not None:
            if existing != (subject, body, received_at, int(is_html), money, anitama):
                raise ValueError("conflicting mail delivery")
            return True
        connection.execute(
            "INSERT INTO original_test_mail "
            "(user_id, uid, subject, body, received_at, is_html, opened) VALUES (?, ?, ?, ?, ?, ?, 0)",
            (user_id, uid, subject, body, received_at, int(is_html))
        )
        connection.execute(
            "INSERT INTO local_mail_rewards (user_id, uid, money, anitama, claimed) VALUES (?, ?, ?, ?, 0)",
            (user_id, uid, money, anitama)
        )
        return True


def _claim(connection, user_id, uid=None):
    sql = ("SELECT r.uid, r.money, r.anitama FROM local_mail_rewards r "
           "WHERE r.user_id = ? AND r.claimed = 0")
    params = (user_id,)
    if uid is not None:
        sql += " AND r.uid = ?"
        params += (uid,)
    rewards = connection.execute(sql, params).fetchall()
    money = sum(row[1] for row in rewards)
    anitama = sum(row[2] for row in rewards)
    if money > MAX_INT or anitama > MAX_INT:
        raise OverflowError("mail reward limit exceeded")
    if money or anitama:
        wallet = connection.execute(
            "SELECT money, anitama FROM local_wallets WHERE user_id = ?", (user_id,)
        ).fetchone()
        old_money, old_anitama = wallet if wallet is not None else (0, 0)
        if old_money + money > MAX_INT or old_anitama + anitama > MAX_INT:
            raise OverflowError("wallet limit exceeded")
        if wallet is None:
            connection.execute(
                "INSERT INTO local_wallets (user_id, money, anitama) VALUES (?, ?, ?)",
                (user_id, money, anitama)
            )
        else:
            connection.execute(
                "UPDATE local_wallets SET money = ?, anitama = ? WHERE user_id = ?",
                (old_money + money, old_anitama + anitama, user_id)
            )
    connection.executemany(
        "UPDATE local_mail_rewards SET claimed = 1 WHERE user_id = ? AND uid = ?",
        ((user_id, reward[0]) for reward in rewards)
    )
    return money, anitama


def count(db, user_id):
    with _transaction(db) as connection:
        row = connection.execute(
            "SELECT count(m.uid) FROM original_test_saves s "
            "LEFT JOIN original_test_mail m ON m.user_id = s.user_id AND m.opened = 0 "
            "WHERE s.user_id = ? GROUP BY s.user_id", (user_id,)
        ).fetchone()
        return None if row is None else {"notOpenNum": row[0]}


def list_mail(db, user_id, page):
    if type(page) is not int or not 1 <= page < 2 ** 31:
        raise ValueError("invalid mail page")
    with _transaction(db) as connection:
        if not _save_exists(connection, user_id):
            return None
        total, unread = connection.execute(
            "SELECT count(*), count(CASE WHEN opened = 0 THEN 1 END) "
            "FROM original_test_mail WHERE user_id = ?", (user_id,)
        ).fetchone()
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        rows = connection.execute(
            "SELECT opened, received_at, subject, uid FROM original_test_mail "
            "WHERE user_id = ? ORDER BY received_at DESC, uid DESC LIMIT ? OFFSET ?",
            (user_id, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        ).fetchall()
        return {
            "mailList": [
                {"read": bool(opened), "receive": received_at, "subject": subject, "uid": uid}
                for opened, received_at, subject, uid in rows
            ],
            "pageNo": page, "pageNum": pages, "newMailNum": unread,
        }


def open_mail(db, user_id, uid):
    if not isinstance(uid, str) or not uid:
        raise ValueError("invalid mail uid")
    with _transaction(db, write=True) as connection:
        if not _save_exists(connection, user_id):
            return None
        row = connection.execute(
            "SELECT subject, body, is_html FROM original_test_mail "
            "WHERE user_id = ? AND uid = ?", (user_id, uid)
        ).fetchone()
        if row is None:
            raise LookupError("mail not found")
        money, anitama = _claim(connection, user_id, uid)
        connection.execute(
            "UPDATE original_test_mail SET opened = 1 WHERE user_id = ? AND uid = ?",
            (user_id, uid)
        )
        return {
            "mail": {"subject": row[0], "body": row[1], "isHTML": bool(row[2])},
            "money": money, "anitama": anitama, "updateChara": False,
            "updateItem": False, "updateEvo": False, "gachaPossible": False,
            "getAdvPartStageNameList": [], "getAdvPartCharaNameList": [],
        }


def open_all(db, user_id):
    with _transaction(db, write=True) as connection:
        if not _save_exists(connection, user_id):
            return None
        money, anitama = _claim(connection, user_id)
        connection.execute(
            "UPDATE original_test_mail SET opened = 1 WHERE user_id = ? AND opened = 0",
            (user_id,)
        )
        return {
            "money": money, "anitama": anitama, "gachaPossible": False,
            "getAdvPartStageNameList": [], "getAdvPartCharaNameList": [],
        }
