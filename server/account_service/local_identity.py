"""仅供离线客户端使用的本地身份，不代表第三方账号。"""

import hashlib
import hmac
import re
import secrets
import sqlite3
from contextlib import closing


USER_ID = re.compile(r"[1-9][0-9]{0,9}\Z", re.ASCII)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z", re.ASCII)


def initialize_db(db):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS local_identities ("
            "user_id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (user_id <= 2147483647), "
            "token_hash BLOB NOT NULL UNIQUE, "
            "device_hash BLOB NOT NULL)"
        )
        connection.commit()


def device_hash(device_id):
    if not isinstance(device_id, str) or not device_id.isprintable():
        raise ValueError("invalid device identifier")
    encoded = device_id.encode("utf-8")
    if not 1 <= len(encoded) <= 256:
        raise ValueError("invalid device identifier")
    return hashlib.sha256(encoded).digest()


def create(db, digest):
    token = secrets.token_urlsafe(32)
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        cursor = connection.execute(
            "INSERT INTO local_identities (token_hash, device_hash) VALUES (?, ?)",
            (hashlib.sha256(token.encode("ascii")).digest(), digest),
        )
        connection.commit()
    return {"user_id": str(cursor.lastrowid), "local_token": token}


def verify(db, user_id, digest, token):
    if (not isinstance(user_id, str) or not USER_ID.fullmatch(user_id)
            or int(user_id) > 2147483647
            or not isinstance(token, str) or not TOKEN.fullmatch(token)):
        return False
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        row = connection.execute(
            "SELECT device_hash FROM local_identities WHERE user_id = ? AND token_hash = ?",
            (user_id, hashlib.sha256(token.encode("ascii")).digest()),
        ).fetchone()
    return row is not None and hmac.compare_digest(row[0], digest)
