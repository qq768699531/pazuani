"""独立账号服务；此接口是新协议，并非原服务器或 Mobage 协议。"""

import hashlib
import json
import logging
import os
import re
import socket
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import accounts
from config import game_origins, parse_config


MAX_BODY = 4096
USERNAME = re.compile(r"[A-Za-z0-9_]{3,32}\Z", re.ASCII)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z", re.ASCII)


class AccountServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, db, origins=()):
        self.db = db
        self.origins = tuple(origins)
        accounts.initialize_db(db)
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, AccountHandler)

    def handle_error(self, request, client_address):
        # 不输出请求内容、凭据或异常详情。
        logging.error("Account service connection failed: %s", type(sys.exc_info()[1]).__name__)


class AccountHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, format, *args):
        # URL 和请求头均可能含有敏感信息。
        pass

    def respond(self, status, payload=None):
        body = b"" if payload is None else json.dumps(
            payload, ensure_ascii=True, separators=(",", ":")
        ).encode("utf-8")
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        origin = self.headers.get("Origin")
        if origin in self.server.origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Connection", "close")
        self.end_headers()
        if body:
            self.wfile.write(body)
        self.close_connection = True

    def send_error(self, code, message=None, explain=None):
        self.respond(code, {"error": "invalid request"})

    def credentials(self):
        lengths = self.headers.get_all("Content-Length", [])
        if (self.headers.get_all("Transfer-Encoding") or len(lengths) != 1
                or not re.fullmatch(r"[0-9]{1,10}", lengths[0])):
            raise ValueError("invalid content length")
        length = int(lengths[0])
        if length > MAX_BODY:
            raise ValueError("request too large")
        content_types = self.headers.get_all("Content-Type", [])
        if len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower() != "application/json":
            raise ValueError("JSON content type required")
        try:
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError
            data = json.loads(body.decode("utf-8"))
            if not isinstance(data, dict) or set(data) != {"username", "password"}:
                raise ValueError
            username, password = data["username"], data["password"]
            if (not isinstance(username, str) or not USERNAME.fullmatch(username)
                    or not isinstance(password, str) or not 8 <= len(password) <= 128):
                raise ValueError
            password.encode("utf-8")
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError("invalid credentials format") from None
        return username, password

    def bearer(self):
        values = self.headers.get_all("Authorization", [])
        if len(values) != 1 or not values[0].startswith("Bearer "):
            return None
        token = values[0][7:]
        return hashlib.sha256(token.encode("ascii")).digest() if TOKEN.fullmatch(token) else None

    def do_POST(self):
        if self.path not in ("/api/accounts", "/api/sessions"):
            self.respond(404, {"error": "not found"})
            return
        try:
            username, password = self.credentials()
            if self.path == "/api/accounts":
                try:
                    account = accounts.register(self.server.db, username, password)
                except sqlite3.IntegrityError:
                    self.respond(409, {"error": "account already exists"})
                    return
                self.respond(201, account)
            else:
                session = accounts.authenticate(self.server.db, username, password)
                if session is None:
                    self.respond(401, {"error": "invalid credentials"})
                else:
                    self.respond(200, session)
        except (ValueError, UnicodeError):
            self.respond(400, {"error": "invalid request"})
        except sqlite3.Error as error:
            logging.error("Account database error: %s", type(error).__name__)
            self.respond(500, {"error": "service unavailable"})

    def session_request(self, revoke):
        token_hash = self.bearer()
        if token_hash is None:
            self.respond(401, {"error": "invalid session"})
            return
        try:
            if revoke:
                valid = accounts.revoke_session(self.server.db, token_hash)
                self.respond(204 if valid else 401, None if valid else {"error": "invalid session"})
            else:
                session = accounts.find_session(self.server.db, token_hash)
                if session is None:
                    self.respond(401, {"error": "invalid session"})
                else:
                    self.respond(200, session)
        except sqlite3.Error as error:
            logging.error("Account database error: %s", type(error).__name__)
            self.respond(500, {"error": "service unavailable"})

    def do_GET(self):
        if self.path == "/api/login-config":
            self.respond(200, {"origins": self.server.origins})
        elif self.path in ("/login", "/login.js", "/login.css"):
            self.page()
        elif self.path != "/api/session":
            self.respond(404, {"error": "not found"})
        else:
            self.session_request(False)

    def page(self):
        name, content_type = {
            "/login": ("login.html", "text/html; charset=utf-8"),
            "/login.js": ("login.js", "text/javascript; charset=utf-8"),
            "/login.css": ("login.css", "text/css; charset=utf-8"),
        }[self.path]
        body = (Path(__file__).parent / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'self' " + " ".join(self.server.origins))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_OPTIONS(self):
        origin = self.headers.get("Origin")
        if self.path != "/api/session" or origin not in self.server.origins:
            self.respond(403, {"error": "origin not allowed"})
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "GET, DELETE")
        self.send_header("Access-Control-Allow-Headers", "Authorization")
        self.send_header("Vary", "Origin")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_DELETE(self):
        if self.path != "/api/session":
            self.respond(404, {"error": "not found"})
        else:
            self.session_request(True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    host, port, db = parse_config(os.environ)
    # 非回环部署必须通过本地反向代理提供 HTTPS；本服务本身不终止 TLS。
    server = AccountServer((host, port), db, game_origins(os.environ))
    logging.info("Account service listening on %s:%d", host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
