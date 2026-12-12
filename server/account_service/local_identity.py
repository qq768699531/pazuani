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
        connection.executescript(
            "CREATE TABLE IF NOT EXISTS local_identities ("
            "user_id INTEGER PRIMARY KEY AUTOINCREMENT CHECK (user_id <= 2147483647), "
            "token_hash BLOB NOT NULL UNIQUE, "
            "device_hash BLOB NOT NULL);"
            "CREATE TABLE IF NOT EXISTS local_sessions ("
            "user_id INTEGER PRIMARY KEY REFERENCES local_identities(user_id), "
            "session_hash BLOB NOT NULL UNIQUE);"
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


def valid_identity(connection, user_id, digest, token):
    if (not isinstance(user_id, str) or not USER_ID.fullmatch(user_id)
            or int(user_id) > 2147483647
            or not isinstance(token, str) or not TOKEN.fullmatch(token)):
        return False
    row = connection.execute(
        "SELECT device_hash FROM local_identities WHERE user_id = ? AND token_hash = ?",
        (user_id, hashlib.sha256(token.encode("ascii")).digest()),
    ).fetchone()
    return row is not None and hmac.compare_digest(row[0], digest)


def verify(db, user_id, digest, token):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        return valid_identity(connection, user_id, digest, token)


def create_session(db, user_id, digest, token):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        if not valid_identity(connection, user_id, digest, token):
            return None
        session_id = secrets.token_urlsafe(32)
        connection.execute(
            "INSERT INTO local_sessions (user_id, session_hash) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET session_hash = excluded.session_hash",
            (user_id, hashlib.sha256(session_id.encode("ascii")).digest()),
        )
        connection.commit()
        return session_id


def verify_session(db, user_id, digest, token, session_id, revoke=False):
    if not isinstance(session_id, str) or not TOKEN.fullmatch(session_id):
        return False
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        if revoke:
            connection.execute("BEGIN IMMEDIATE")
        if not valid_identity(connection, user_id, digest, token):
            return False
        session_hash = hashlib.sha256(session_id.encode("ascii")).digest()
        row = connection.execute(
            "SELECT session_hash FROM local_sessions WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row is None or not hmac.compare_digest(row[0], session_hash):
            return False
        if revoke:
            connection.execute("DELETE FROM local_sessions WHERE user_id = ?", (user_id,))
            connection.commit()
        return True
