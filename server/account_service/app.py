"""独立服务：账号原型与已核实的原版请求。"""

import hashlib
import ipaddress
import json
import logging
import os
import re
import socket
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import accounts
import game_state
import local_identity
import original_service
import wire_protocol
from config import game_origins, parse_config


MAX_BODY = 4096
USERNAME = re.compile(r"[A-Za-z0-9_]{3,32}\Z", re.ASCII)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z", re.ASCII)


def original_test_address(address):
    return address == ("127.0.0.1", 53164)


class AccountServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, db, origins=(), seed=None, original_config=None,
                 local_identity_enabled=False, original_test_enabled=False):
        self.db = db
        self.origins = tuple(origins)
        self.seed = seed
        self.original_config = original_config
        self.local_identity_enabled = local_identity_enabled
        self.original_test_enabled = original_test_enabled
        if local_identity_enabled and not ipaddress.ip_address(address[0]).is_loopback:
            raise ValueError("local identity requires a loopback listener")
        if original_test_enabled and not original_test_address(address):
            raise ValueError("original test mode requires 127.0.0.1:53164")
        accounts.initialize_db(db)
        game_state.initialize_db(db)
        if local_identity_enabled:
            local_identity.initialize_db(db)
        if original_test_enabled:
            original_service.initialize_test_saves(db)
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

    def log_request(self, code="-", size="-"):
        path = getattr(self, "path", "").partition("?")[0]
        if path not in original_service.REQUEST_PATHS:
            path = "<other>"
        method = getattr(self, "command", None)
        if method not in ("GET", "POST", "PUT", "DELETE", "OPTIONS"):
            method = "<other>"
        logging.info("HTTP %s %s %s", method, path, code)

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
        headers = getattr(self, "headers", None)
        origin = headers.get("Origin") if headers is not None else None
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

    def json_body(self):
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
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError("invalid JSON") from None
        return data

    def credentials(self):
        data = self.json_body()
        if set(data) != {"username", "password"}:
            raise ValueError("invalid credentials format")
        username, password = data["username"], data["password"]
        if (not isinstance(username, str) or not USERNAME.fullmatch(username)
                or not isinstance(password, str) or not 8 <= len(password) <= 128):
            raise ValueError("invalid credentials format")
        password.encode("utf-8")
        return username, password

    def bearer(self):
        values = self.headers.get_all("Authorization", [])
        if len(values) != 1 or not values[0].startswith("Bearer "):
            return None
        token = values[0][7:]
        return hashlib.sha256(token.encode("ascii")).digest() if TOKEN.fullmatch(token) else None

    def do_POST(self):
        if self.path in (original_service.SAVE_CHECK_PATH, original_service.SAVE_CREATE_PATH,
                         original_service.TOKEN_CREDENTIAL_PATH,
                         original_service.ROOT_FLAG_UPDATE_PATH):
            self.original_test_post()
            return
        if self.path in ("/local/identities", "/local/identities/verify",
                         "/local/sessions", "/local/sessions/verify",
                         "/local/sessions/revoke"):
            self.local_identity_request()
            return
        if self.path == "/api/v1/battles":
            self.game_request("start")
            return
        match = re.fullmatch(r"/api/v1/battles/([A-Za-z0-9_-]{32})/result", self.path)
        if match:
            self.game_request("result", match.group(1))
            return
        if self.path not in ("/api/accounts", "/api/sessions", "/api/v1/accounts", "/api/v1/sessions"):
            self.respond(404, {"error": "not found"})
            return
        try:
            username, password = self.credentials()
            if self.path in ("/api/accounts", "/api/v1/accounts"):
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

    def local_access(self):
        hosts = self.headers.get_all("Host", [])
        if (not ipaddress.ip_address(self.client_address[0]).is_loopback
                or self.headers.get_all("Origin") or len(hosts) != 1):
            return 403
        try:
            host = urlsplit("http://" + hosts[0])
            if (not host.hostname or host.username is not None or host.password is not None
                    or host.path or host.query or host.fragment
                    or host.port != self.server.server_address[1]
                    or (host.hostname != "localhost"
                        and not ipaddress.ip_address(host.hostname).is_loopback)):
                raise ValueError
            return None
        except ValueError:
            return 400

    def local_identity_request(self):
        if not self.server.local_identity_enabled:
            self.respond(404, {"error": "not found"})
            return
        access_error = self.local_access()
        if access_error:
            self.respond(access_error, {"error": "local access required"})
            return
        try:
            data = self.json_body()
            if self.path == "/local/identities":
                if set(data) != {"device_id"}:
                    raise ValueError
                digest = local_identity.device_hash(data["device_id"])
                self.respond(201, local_identity.create(self.server.db, digest))
            elif self.path in ("/local/identities/verify", "/local/sessions"):
                tokens = self.headers.get_all("X-Local-Session", [])
                if set(data) != {"user_id", "device_id"}:
                    raise ValueError
                digest = local_identity.device_hash(data["device_id"])
                token = tokens[0] if len(tokens) == 1 else ""
                if self.path == "/local/identities/verify":
                    valid = local_identity.verify(self.server.db, data["user_id"], digest, token)
                    self.respond(200 if valid else 401, {"valid": valid})
                else:
                    session = local_identity.create_session(
                        self.server.db, data["user_id"], digest, token
                    )
                    if session is None:
                        self.respond(401, {"error": "invalid credentials"})
                    else:
                        self.respond(201, {"local_session_id": session})
            else:
                tokens = self.headers.get_all("X-Local-Session", [])
                if set(data) != {"user_id", "device_id", "local_session_id"}:
                    raise ValueError
                digest = local_identity.device_hash(data["device_id"])
                token = tokens[0] if len(tokens) == 1 else ""
                valid = local_identity.verify_session(
                    self.server.db, data["user_id"], digest, token, data["local_session_id"],
                    revoke=self.path == "/local/sessions/revoke"
                )
                self.respond(200 if valid else 401, {"valid": valid})
        except (ValueError, UnicodeError):
            self.respond(400, {"error": "invalid request"})
        except sqlite3.Error as error:
            logging.error("Local identity database error: %s", type(error).__name__)
            self.respond(500, {"error": "service unavailable"})

    def original_test_available(self):
        if not self.server.original_test_enabled:
            self.respond(404, {"error": "not found"})
            return False
        access_error = self.local_access()
        if access_error:
            self.respond(access_error, {"error": "local access required"})
            return False
        if self.server.original_config is None:
            self.respond(503, {"error": "original service not configured"})
            return False
        return True

    def original_test_post(self):
        if not self.original_test_available():
            return
        try:
            lengths = self.headers.get_all("Content-Length", [])
            content_types = self.headers.get_all("Content-Type", [])
            if (self.headers.get_all("Transfer-Encoding") or len(lengths) != 1
                    or not re.fullmatch(r"[0-9]{1,10}", lengths[0])
                    or int(lengths[0]) > MAX_BODY or len(content_types) != 1
                    or content_types[0].split(";", 1)[0].strip().lower()
                    != "application/x-www-form-urlencoded"):
                raise ValueError("invalid request form")
            length = int(lengths[0])
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("invalid request form")
            config = self.server.original_config
            payload = wire_protocol.decode_signed_form(body, config[0], config[1])
            if self.path == original_service.TOKEN_CREDENTIAL_PATH:
                if not all(isinstance(payload.get(name), str)
                           for name in ("verifier", "session_id", "user_id", "device_id")):
                    raise ValueError("invalid test session request")
                data = {"session_id": original_service.TEST_SESSION["session_id"]}
            elif self.path == original_service.ROOT_FLAG_UPDATE_PATH:
                data = {}
            else:
                data = original_service.test_save_request(self.server.db, self.path, payload)
            self.original_response(original_service.response(config, data))
        except (ValueError, UnicodeError):
            self.respond(400, {"error": "invalid request"})
        except sqlite3.Error as error:
            logging.error("Original test save database error: %s", type(error).__name__)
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
        if self.path == "/local/test-session":
            if not self.server.original_test_enabled:
                self.respond(404, {"error": "not found"})
                return
            access_error = self.local_access()
            if access_error:
                self.respond(access_error, {"error": "local access required"})
                return
            self.respond(200, original_service.TEST_SESSION)
        elif self.path == original_service.VERSION_PATH:
            if self.server.original_config is None:
                self.respond(503, {"error": "original service not configured"})
                return
            self.original_response(original_service.version_response(self.server.original_config))
        elif self.path == original_service.TEMPORARY_CREDENTIAL_PATH:
            if self.original_test_available():
                self.original_response(original_service.response(
                    self.server.original_config,
                    {"session_id": original_service.TEST_SESSION["session_id"], "oauth_token": ""}
                ))
        elif self.path == "/api/v1/home":
            self.game_request("home")
        elif self.path not in ("/api/session", "/api/v1/session"):
            self.respond(404, {"error": "not found"})
        else:
            self.session_request(False)

    def original_response(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_PUT(self):
        if self.path == "/api/v1/team":
            self.game_request("team")
        else:
            self.respond(404, {"error": "not found"})

    def game_request(self, action, battle_id=None):
        token_hash = self.bearer()
        if token_hash is None:
            self.respond(401, {"error": "invalid session"})
            return
        try:
            session = accounts.find_session(self.server.db, token_hash)
            if session is None:
                self.respond(401, {"error": "invalid session"})
                return
            if self.server.seed is None:
                self.respond(503, {"error": "game seed not configured"})
                return
            data = None if action == "home" else self.json_body()
            result = game_state.execute(self.server.db, session["account_id"],
                                        self.server.seed, action, data, battle_id)
            self.respond(201 if action == "start" else 200, result)
        except game_state.GameError as error:
            self.respond(error.status, {"error": error.message})
        except (ValueError, UnicodeError):
            self.respond(400, {"error": "invalid request"})
        except sqlite3.Error as error:
            logging.error("Game database error: %s", type(error).__name__)
            self.respond(500, {"error": "service unavailable"})

    def do_OPTIONS(self):
        origin = self.headers.get("Origin")
        methods = {
            "/api/accounts": "POST",
            "/api/sessions": "POST",
            "/api/session": "GET, DELETE",
            "/api/v1/accounts": "POST",
            "/api/v1/sessions": "POST",
            "/api/v1/session": "GET, DELETE",
            "/api/v1/home": "GET",
            "/api/v1/team": "PUT",
            "/api/v1/battles": "POST",
        }
        method = methods.get(self.path)
        if re.fullmatch(r"/api/v1/battles/[A-Za-z0-9_-]{32}/result", self.path):
            method = "POST"
        if method is None or origin not in self.server.origins:
            self.respond(403, {"error": "origin not allowed"})
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", method)
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Vary", "Origin")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_DELETE(self):
        if self.path not in ("/api/session", "/api/v1/session"):
            self.respond(404, {"error": "not found"})
        else:
            self.session_request(True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    host, port, db = parse_config(os.environ)
    # 非回环部署必须通过本地反向代理提供 HTTPS；本服务本身不终止 TLS。
    seed_path = os.environ.get("PAZUANI_GAME_SEED")
    seed = game_state.load_seed(seed_path) if seed_path else None
    original_config = original_service.load_config(os.environ)
    local_mode = os.environ.get("PAZUANI_LOCAL_IDENTITY", "0")
    if local_mode not in ("0", "1"):
        raise ValueError("PAZUANI_LOCAL_IDENTITY must be 0 or 1")
    original_test = os.environ.get("PAZUANI_ORIGINAL_LOCAL_TEST", "0")
    if original_test not in ("0", "1"):
        raise ValueError("PAZUANI_ORIGINAL_LOCAL_TEST must be 0 or 1")
    server = AccountServer((host, port), db, game_origins(os.environ), seed,
                           original_config, local_identity_enabled=local_mode == "1",
                           original_test_enabled=original_test == "1")
    logging.info("Account service listening on %s:%d", host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
