import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import closing


ITERATIONS = 600_000
SESSION_SECONDS = 24 * 60 * 60


def initialize_db(db):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                salt BLOB NOT NULL,
                password_hash BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash BLOB PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES accounts(id),
                expires_at INTEGER NOT NULL
            );
        """)


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)


def register(db, username, password):
    salt = secrets.token_bytes(16)
    digest = password_hash(password, salt)
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        cursor = connection.execute(
            "INSERT INTO accounts (username, salt, password_hash) VALUES (?, ?, ?)",
            (username, salt, digest),
        )
        account_id = cursor.lastrowid
        connection.commit()
        return {"account_id": account_id, "username": username}


def authenticate(db, username, password):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        row = connection.execute(
            "SELECT id, salt, password_hash FROM accounts WHERE username = ?", (username,)
        ).fetchone()
        # 未知用户也执行同等成本的密码派生。
        salt = row[1] if row else bytes(16)
        digest = password_hash(password, salt)
        if not hmac.compare_digest(digest, row[2] if row else bytes(32)) or row is None:
            return None
        token = secrets.token_urlsafe(32)
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
        connection.execute(
            "INSERT INTO sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)",
            (hashlib.sha256(token.encode("ascii")).digest(), row[0],
             int(time.time()) + SESSION_SECONDS),
        )
        connection.commit()
        return {"account_id": row[0], "username": username, "token": token}


def find_session(db, token_hash):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        row = connection.execute(
            "SELECT accounts.id, accounts.username FROM sessions JOIN accounts "
            "ON accounts.id = sessions.account_id WHERE sessions.token_hash = ? "
            "AND sessions.expires_at > ?", (token_hash, int(time.time()))
        ).fetchone()
        return None if row is None else {"account_id": row[0], "username": row[1]}


def revoke_session(db, token_hash):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        cursor = connection.execute(
            "DELETE FROM sessions WHERE token_hash = ? AND expires_at > ?",
            (token_hash, int(time.time())),
        )
        valid = cursor.rowcount == 1
        connection.commit()
        return valid
