"""SQLite 连接配置。"""

import sqlite3
from contextlib import closing, contextmanager


@contextmanager
def connect(path, *, isolation_level=""):
    with closing(sqlite3.connect(path, timeout=10, isolation_level=isolation_level)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        yield connection
