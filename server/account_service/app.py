"""独立游戏服务及客户端协议入口。"""

import base64
import hashlib
import ipaddress
import json
import logging
import os
import re
import socket
import sqlite3
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import accounts
import character_detail_simulation
import character_formation_protocol
import character_inventory
import evolution_inventory
import game_state
import local_character_collection
import local_identity
import local_gacha
import mail
import news_service
import preferences
import recovery
import restaurant
import save_storage
import service
import story_gifts
import tutorial_fixture
import wallet
import wire_protocol
from config import game_origins, parse_config


MAX_BODY = 4096
USERNAME = re.compile(r"[A-Za-z0-9_]{3,32}\Z", re.ASCII)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z", re.ASCII)


def original_test_address(address):
    return address in (("127.0.0.1", 53164), ("127.0.0.1", 53165))


class AccountServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, db, origins=(), seed=None, original_config=None,
                 local_identity_enabled=False, original_test_enabled=False,
                 character_catalog=None, character_test_defaults=False, story_gift_catalog=None,
                 restaurant_test_defaults=False, character_inventory_test=False,
                 recovery_rules=None):
        self.db = db
        self.origins = tuple(origins)
        self.seed = seed
        self.original_config = original_config
        self.local_identity_enabled = local_identity_enabled
        self.original_test_enabled = original_test_enabled
        self.character_catalog = character_catalog
        self.character_test_defaults = character_test_defaults
        self.restaurant_test_defaults = restaurant_test_defaults
        self.character_inventory_test = character_inventory_test
        self.recovery_rules = recovery_rules
        self.story_gift_catalog = story_gift_catalog if story_gift_catalog is not None else {}
        self.diagnostic_stream = None
        self.collection_full_test_user = None
        if local_identity_enabled and not ipaddress.ip_address(address[0]).is_loopback:
            raise ValueError("local identity requires a loopback listener")
        if original_test_enabled and not original_test_address(address):
            raise ValueError("original test mode requires 127.0.0.1:53164 or 127.0.0.1:53165")
        if character_test_defaults and not original_test_enabled:
            raise ValueError("character test defaults require local test mode")
        if restaurant_test_defaults and not original_test_enabled:
            raise ValueError("restaurant test defaults require local test mode")
        if character_inventory_test and not original_test_enabled:
            raise ValueError("character inventory test requires local test mode")
        if recovery_rules is not None and (not original_test_enabled or not isinstance(recovery_rules, recovery.Rules)):
            raise ValueError("recovery rules require local test mode")
        collection_user_path = os.environ.get("PAZUANI_COLLECTION_FULL_TEST_USER_FILE")
        if collection_user_path:
            path = Path(collection_user_path)
            if not original_test_enabled or not path.is_absolute():
                raise ValueError("full collection requires local test mode and an absolute user file")
            path = path.resolve(strict=True)
            repository = Path(__file__).resolve().parents[2]
            if (not path.is_file() or Path(__file__).resolve().parents[1] in path.parents
                    or ((repository / ".git").exists() and repository in path.parents)):
                raise ValueError("full collection user file must be outside the repository")
            user = path.read_text(encoding="utf-8").strip()
            if not user or len(user) > 256 or "\n" in user or "\r" in user:
                raise ValueError("invalid full collection test user")
            self.collection_full_test_user = user
        diagnostic_path = os.environ.get("PAZUANI_LOCAL_DIAGNOSTIC_LOG")
        if diagnostic_path:
            path = Path(diagnostic_path)
            if (not original_test_enabled or not ipaddress.ip_address(address[0]).is_loopback
                    or not path.is_absolute()):
                raise ValueError("diagnostic log requires local test mode and an absolute path")
            path = path.resolve(strict=True)
            repository = Path(__file__).resolve().parents[2]
            if (not path.is_file() or Path(__file__).resolve().parents[1] in path.parents
                    or ((repository / ".git").exists() and repository in path.parents)):
                raise ValueError("diagnostic log must be an existing file outside the repository")
        accounts.initialize_db(db)
        game_state.initialize_db(db)
        if local_identity_enabled:
            local_identity.initialize_db(db)
        if original_test_enabled:
            save_storage.initialize(db)
            character_inventory.initialize(db)
            local_gacha.initialize(db)
            preferences.initialize(db)
            restaurant.initialize(db)
            wallet.initialize(db)
            mail.initialize(db)
            evolution_inventory.initialize(db)
            story_gifts.initialize(db)
            if recovery_rules is not None:
                recovery.initialize(db)
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, AccountHandler)
        if diagnostic_path:
            try:
                self.diagnostic_stream = path.open("a", encoding="utf-8")
            except OSError:
                super().server_close()
                raise
            self.diagnostic_lock = threading.Lock()

    def server_close(self):
        super().server_close()
        if self.diagnostic_stream is not None:
            self.diagnostic_stream.close()

    def handle_error(self, request, client_address):
        # 不输出请求内容、凭据或异常详情。
        logging.error("Account service connection failed: %s", type(sys.exc_info()[1]).__name__)


class AccountHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def handle_one_request(self):
        self.request_handler = "unmatched"
        self.request_body = None
        self.diagnostic_payload = None
        self.path = ""
        self.headers = None
        super().handle_one_request()

    def log_message(self, format, *args):
        # URL 和请求头均可能含有敏感信息。
        pass

    def log_request(self, code="-", size="-"):
        target = getattr(self, "path", "").partition("?")[0].partition("#")[0]
        method = getattr(self, "command", None) or "-"
        if not re.fullmatch(r"[A-Z]{1,16}|-", method):
            method = "-"
        handler = getattr(self, "request_handler", "unmatched")
        catalog = getattr(getattr(self, "server", None), "resource_catalog", None)
        if handler == "unmatched" and method == "GET" and catalog is not None:
            if target in catalog.files or target in catalog.manifests:
                handler = "resource"
        if re.fullmatch(r"/~app03/v63000/request_[A-Za-z0-9_]+\.php", target):
            path = target
        elif target.startswith("/~app03/AssetBundles/v63000/Android/Message/"):
            path = "/~app03/AssetBundles/v63000/Android/Message/<resource>"
        elif target in ("/news", "/local/test-session", "/api/accounts", "/api/sessions",
                        "/api/session", "/api/v1/accounts", "/api/v1/sessions",
                        "/api/v1/session", "/api/v1/home", "/api/v1/team", "/api/v1/battles",
                        "/local/identities", "/local/identities/verify", "/local/sessions",
                        "/local/sessions/verify", "/local/sessions/revoke"):
            path = target
        elif re.fullmatch(r"/api/v1/battles/[A-Za-z0-9_-]{32}/result", target):
            path = "/api/v1/battles/<id>/result"
        elif handler == "resource":
            path = "/~app03/AssetBundles/<resource>"
        else:
            path = "<redacted>"
        logging.info("HTTP time=%s method=%s path=%s status=%s handler=%s",
                     datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     method, json.dumps(path), code, handler)
        server = getattr(self, "server", None)
        diagnostic = getattr(server, "diagnostic_stream", None)
        if diagnostic is not None:
            headers = getattr(self, "headers", None)
            body = getattr(self, "request_body", None)
            record = json.dumps({
                "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "method": getattr(self, "command", None),
                "target": getattr(self, "path", None),
                "status": code,
                "handler": handler,
                "headers": list(headers.raw_items()) if headers is not None else [],
                "body": body.decode("utf-8", errors="backslashreplace") if body is not None else None,
                "body_base64": base64.b64encode(body).decode("ascii") if body is not None else None,
                "decoded_payload": getattr(self, "diagnostic_payload", None),
            }, ensure_ascii=True, separators=(",", ":"))
            with server.diagnostic_lock:
                diagnostic.write(record + "\n")
                diagnostic.flush()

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
            body = self.request_body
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

    def receive_body(self):
        lengths = self.headers.get_all("Content-Length", [])
        self.request_body = None
        if (not self.headers.get_all("Transfer-Encoding") and len(lengths) == 1
                and re.fullmatch(r"[0-9]{1,10}", lengths[0]) and int(lengths[0]) <= MAX_BODY):
            self.request_body = self.rfile.read(int(lengths[0]))

    def do_POST(self):
        self.receive_body()
        if self.path in service.IMPLEMENTED_POST_PATHS:
            self.request_handler = "original_test"
            self.original_test_post()
            return
        if self.path in ("/local/identities", "/local/identities/verify",
                         "/local/sessions", "/local/sessions/verify",
                         "/local/sessions/revoke"):
            self.request_handler = "local_identity"
            self.local_identity_request()
            return
        if self.path == "/api/v1/battles":
            self.request_handler = "game"
            self.game_request("start")
            return
        match = re.fullmatch(r"/api/v1/battles/([A-Za-z0-9_-]{32})/result", self.path)
        if match:
            self.request_handler = "game"
            self.game_request("result", match.group(1))
            return
        if self.path not in ("/api/accounts", "/api/sessions", "/api/v1/accounts", "/api/v1/sessions"):
            self.respond(404, {"error": "not found"})
            return
        self.request_handler = "account"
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

    def local_access(self, allow_adb_reverse=False):
        hosts = self.headers.get_all("Host", [])
        if (not ipaddress.ip_address(self.client_address[0]).is_loopback
                or self.headers.get_all("Origin") or len(hosts) != 1):
            return 403
        try:
            host = urlsplit("http://" + hosts[0])
            reverse_port = (allow_adb_reverse and self.server.server_address == ("127.0.0.1", 53165)
                            and host.port == 53164)
            if (not host.hostname or host.username is not None or host.password is not None
                    or host.path or host.query or host.fragment
                    or (host.port != self.server.server_address[1] and not reverse_port)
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
        access_error = self.local_access(allow_adb_reverse=True)
        if access_error:
            self.respond(access_error, {"error": "local access required"})
            return False
        if self.server.original_config is None:
            self.respond(503, {"error": "original service not configured"})
            return False
        return True

    def prepare_test_inventory(self, user_id, character_id):
        try:
            ready = service.bootstrap_test_inventory(
                self.server.db, user_id, character_id, self.server.character_catalog,
                self.server.character_test_defaults)
        except character_inventory.InventoryConflict:
            self.respond(409, {"error": "character inventory conflict"})
            return False
        except LookupError:
            self.respond(404, {"error": "character data unavailable"})
            return False
        if ready is None:
            self.respond(409, {"error": "save unavailable"})
            return False
        if not ready:
            self.respond(503, {"error": "character catalog not configured"})
            return False
        logging.warning("Character inventory uses synthetic local test data")
        return True

    def original_test_post(self):
        lengths = self.headers.get_all("Content-Length", [])
        if not self.original_test_available():
            return
        try:
            content_types = self.headers.get_all("Content-Type", [])
            if (self.headers.get_all("Transfer-Encoding") or len(lengths) != 1
                    or not re.fullmatch(r"[0-9]{1,10}", lengths[0])
                    or int(lengths[0]) > MAX_BODY or len(content_types) != 1
                    or content_types[0].split(";", 1)[0].strip().lower()
                    != "application/x-www-form-urlencoded"):
                raise ValueError("invalid request form")
            length = int(lengths[0])
            if len(self.request_body) != length:
                raise ValueError("invalid request form")
            config = self.server.original_config
            payload = wire_protocol.decode_signed_form(self.request_body, config[0], config[1])
            self.diagnostic_payload = payload
            if self.path == service.TOKEN_CREDENTIAL_PATH:
                if not all(isinstance(payload.get(name), str)
                           for name in ("verifier", "session_id", "user_id", "device_id")):
                    raise ValueError("invalid test session request")
                data = {"session_id": service.TEST_SESSION["session_id"]}
            elif self.path == service.ROOT_FLAG_UPDATE_PATH:
                data = {}
            elif self.path == service.ASSET_UPDATE_PATH:
                data = {"val01": 0, "val02": 0}
            elif self.path == service.FINISH_ASSET_UPDATE_PATH:
                if (not all(isinstance(payload.get(name), str)
                            for name in ("session_id", "user_id", "device_id", "ver_code"))
                        or any(type(payload.get(name)) is not int
                               or not -(2 ** 31) <= payload[name] < 2 ** 31
                               for name in ("val00", "val01", "val02", "val03"))):
                    raise ValueError("invalid test request")
                # 本地服务仅确认收到，原服务对更新状态的处理未知。
                data = None
            elif self.path == service.TUTORIAL_BATTLE_PATH:
                data = service.test_tutorial_battle(self.server.db, payload)
                if data is None:
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
            elif self.path == service.BATTLE_COMPO_PATH:
                character_id = service.test_tutorial_character(self.server.db, payload)
                if character_id is None:
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                if (any(type(payload.get(key)) is not int
                        or not -(2 ** 31) <= payload[key] < 2 ** 31
                        for key in ("help", "discovery"))
                        or type(payload.get("big_boss")) is not bool):
                    raise ValueError("invalid test request")
                logging.warning("Battle composition uses synthetic local tutorial data")
                data = tutorial_fixture.build_tutorial_composition(character_id)
                if self.server.character_inventory_test:
                    if not self.prepare_test_inventory(payload["user_id"], character_id):
                        return
                    try:
                        equipment = character_inventory.equip_data(self.server.db, payload["user_id"])
                    except LookupError:
                        self.respond(409, {"error": "formation not initialized"})
                        return
                    if equipment is None:
                        self.respond(409, {"error": "save unavailable"})
                        return
                    equip = equipment["equipData"]
                    selected = next((table["charaList"] for table in equip["tbl_list"]
                                     if table["tbl_id"] == equip["equip_tbl_id"]), None)
                    if (not selected or len(selected) > 5
                            or all(character["char_id"] == -1 for character in selected)):
                        self.respond(409, {"error": "tutorial formation unavailable"})
                        return
                    data["equip_array"] = selected + [{"char_id": -1} for _ in range(5 - len(selected))]
            elif self.path == service.USER_ITEM_PATH:
                data = service.test_saved_items(self.server.db, payload)
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.CHARACTER_COUNT_PATH, service.CHARACTER_STOCK_PATH,
                               service.CHARACTER_PAGE_PATH,
                               service.CHARACTER_MYPAGE_STOCK_PATH):
                user_id = service.test_user_id(payload)
                character_id = save_storage.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_test:
                    if self.path != service.CHARACTER_COUNT_PATH:
                        self.respond(503, {"error": "character inventory test not enabled"})
                        return
                    data = {"num": 1}
                else:
                    if not self.prepare_test_inventory(user_id, character_id):
                        return
                    if self.path == service.CHARACTER_COUNT_PATH:
                        data = character_inventory.count(self.server.db, user_id)
                    elif self.path == service.CHARACTER_STOCK_PATH:
                        data = character_inventory.stock(self.server.db, user_id)
                    else:
                        data = character_inventory.mypage_stock(self.server.db, user_id)
                    if data is None:
                        self.respond(409, {"error": "save unavailable"})
                        return
                    if self.path == service.CHARACTER_PAGE_PATH:
                        data.update({
                            "synCamData": {"enableFlag": False, "rate": 1.0, "last_second": 0},
                            "awakeRaccoonDog": [],
                            "ryo_cost_rate": 1.0,
                            "ryo_lv_rate": 1.0,
                        })
            elif self.path in (service.CHARACTER_STATUS_PATH, service.CHARACTER_DESCRIPTION_PATH):
                user_id = service.test_user_id(payload)
                character_id = save_storage.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_test or not self.server.character_test_defaults:
                    self.respond(503, {"error": "character detail simulation not enabled"})
                    return
                if not self.prepare_test_inventory(user_id, character_id):
                    return
                stock = character_inventory.stock(self.server.db, user_id)
                if stock is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                if user_id == getattr(self.server, "collection_full_test_user", None):
                    resources = getattr(self.server, "resource_catalog", None)
                    paths = () if resources is None else resources.files
                    stock = local_character_collection.detail_stock(
                        stock, self.server.character_catalog, paths, payload.get("em_id"))
                try:
                    if self.path == service.CHARACTER_STATUS_PATH:
                        data = character_detail_simulation.status(payload, {}, stock)
                    else:
                        data = character_detail_simulation.description(payload, {}, stock)
                except LookupError:
                    self.respond(404, {"error": "character detail unavailable"})
                    return
                logging.warning("Character details use synthetic local test data")
            elif self.path == service.CHARACTER_COLLECTION_PATH:
                user_id = service.test_user_id(payload)
                character_id = save_storage.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_test:
                    self.respond(503, {"error": "character inventory test not enabled"})
                    return
                if not self.prepare_test_inventory(user_id, character_id):
                    return
                stock = character_inventory.stock(self.server.db, user_id)
                if stock is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                resources = getattr(self.server, "resource_catalog", None)
                paths = () if resources is None else resources.files
                data = local_character_collection.from_stock(
                    stock, self.server.character_catalog, paths,
                    show_all=user_id == getattr(self.server, "collection_full_test_user", None))
                logging.warning("Character collection uses synthetic local test rules")
            elif self.path in (service.GACHA_PARAM_PATH, service.FRIEND_GACHA_PATH):
                user_id = service.test_user_id(payload)
                character_id = save_storage.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_test or not self.server.character_test_defaults:
                    self.respond(503, {"error": "local gacha test not enabled"})
                    return
                if self.path == service.FRIEND_GACHA_PATH:
                    expected = {"gacha_id": 1, "use_item": 0, "app_time": -1}
                    if (any(type(payload.get(key)) is not int or payload[key] != value
                            for key, value in expected.items())
                            or type(payload.get("num")) is not int
                            or payload["num"] not in (1, 10)
                            or ("local_request_id" in payload
                                and not isinstance(payload["local_request_id"], str))):
                        raise ValueError("invalid local gacha request")
                if not self.prepare_test_inventory(user_id, character_id):
                    return
                if self.path == service.GACHA_PARAM_PATH:
                    data = local_gacha.parameters()
                else:
                    try:
                        characters = local_gacha.draw(
                            self.server.db, user_id, payload["num"], payload.get("local_request_id"))
                    except local_gacha.RequestConflict:
                        self.respond(409, {"error": "local request id conflict"})
                        return
                    except (LookupError, OverflowError):
                        self.respond(409, {"error": "local gacha unavailable"})
                        return
                    data = {"chara_array": characters, "first_flag": [0] * len(characters),
                            "getItemParam": None, "getItemNum": 0, "daruma_type": None,
                            "contents_array": None}
                logging.warning("Gacha uses synthetic local test rules")
            elif self.path == service.EQUIP_SAVE_PATH:
                user_id = service.test_user_id(payload)
                character_id = save_storage.supported_character(self.server.db, user_id)
                if character_id is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not self.server.character_inventory_test:
                    self.respond(503, {"error": "character inventory test not enabled"})
                    return
                if not self.prepare_test_inventory(user_id, character_id):
                    return
                selected, tables = character_formation_protocol.decode(payload)
                try:
                    saved = character_inventory.save_formation(
                        self.server.db, user_id, selected, tables)
                except LookupError:
                    self.respond(409, {"error": "formation unavailable"})
                    return
                if saved is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                data = None
            elif self.path == service.ITEM_PARAM_PATH:
                try:
                    data = service.test_item_parameters(self.server.db, payload)
                except LookupError:
                    self.respond(404, {"error": "item data unavailable"})
                    return
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path == service.LOGIN_BONUS_PATH:
                data = service.test_login_bonus(self.server.db, payload)
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path == service.GIFT_PARAM_LIST_PATH:
                user_id = service.test_user_id(payload)
                if save_storage.supported_character(self.server.db, user_id) is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                # 本地暂未配置礼物，不推测原版发放规则。
                data = {
                    "allGiftList": [], "inviteGiftList": [], "mobaFriendGiftList": [],
                    "startPlayGiftList": [], "comebackGiftList": [], "preEntry": False,
                }
            elif self.path == service.SUPPORT_NOTICE_PATH:
                user_id = service.test_user_id(payload)
                if save_storage.supported_character(self.server.db, user_id) is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                # 本地暂未实现支援与友情点数。
                data = {"friendNum": 0, "wandererNum": 0, "getPoint": 0,
                        "nowPoint": 0, "gachaPoint": 0}
            elif self.path in (service.OPTION_GET_PATH, service.OPTION_SET_PATH,
                               service.REMOTE_GET_PATH, service.REMOTE_SET_PATH):
                user_id = service.test_user_id(payload)
                if not save_storage.save_exists(self.server.db, user_id):
                    self.respond(409, {"error": "save unavailable"})
                    return
                if self.path in (service.OPTION_GET_PATH, service.REMOTE_GET_PATH):
                    target = payload.get("get_user_id")
                    if type(target) is not int or not -(2 ** 31) <= target < 2 ** 31:
                        raise ValueError("invalid test request")
                    settings = preferences.get(self.server.db, user_id if target == -1 else str(target))
                    if settings is None:
                        self.respond(404, {"error": "save unavailable"})
                        return
                    if self.path == service.OPTION_GET_PATH:
                        data = {"awake_picture": settings["awake_picture"]}
                    else:
                        data = {field: settings[field] for field in preferences.REMOTE_FIELDS}
                        # 客户端仅声明读取此字段，本地不提供对应设置。
                        data["rem_revo"] = 0
                else:
                    fields = (("awake_picture",) if self.path == service.OPTION_SET_PATH
                              else preferences.REMOTE_FIELDS)
                    if any(type(payload.get(field)) is not int
                           or not -(2 ** 31) <= payload[field] < 2 ** 31 for field in fields):
                        raise ValueError("invalid test request")
                    if self.path == service.OPTION_SET_PATH:
                        preferences.set_picture(self.server.db, user_id, payload["awake_picture"])
                    else:
                        preferences.set_remote(self.server.db, user_id, payload)
                    data = None
            elif self.path == service.ADV_STOCK_HOME_PATH:
                user_id = service.test_user_id(payload)
                if save_storage.supported_character(self.server.db, user_id) is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                # 本地暂未配置主页待播放剧情；已播放记录不代表待播放库存。
                data = {"advPartIdList": []}
            elif self.path in (service.RESTAURANT_HOME_PATH, service.RESTAURANT_EXIT_PATH):
                user_id = service.test_user_id(payload)
                if self.path == service.RESTAURANT_HOME_PATH:
                    data = restaurant.home(self.server.db, user_id,
                                           payload.get("is_realtime_countdown_end"))
                else:
                    data = restaurant.exit_restaurant(self.server.db, user_id)
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.RESTAURANT_DETAIL_PATH, service.RESTAURANT_GIVE_PATH):
                user_id = service.test_user_id(payload)
                if not self.server.restaurant_test_defaults:
                    self.respond(503, {"error": "restaurant test rules not enabled"})
                    return
                if self.path == service.RESTAURANT_DETAIL_PATH:
                    character_id = save_storage.supported_character(self.server.db, user_id)
                    if character_id is None:
                        self.respond(409, {"error": "save unavailable"})
                        return
                    try:
                        characters = service.character_list(
                            {"chara_id_list": json.dumps([character_id])},
                            self.server.character_catalog, self.server.character_test_defaults)
                    except LookupError:
                        self.respond(404, {"error": "character data unavailable"})
                        return
                    if characters is None:
                        self.respond(503, {"error": "character catalog not configured"})
                        return
                    catalog = {character_id: {"name": characters["nameList"][0],
                                              "model_id": characters["modelIdList"][0]}}
                    data = restaurant.details(self.server.db, user_id, catalog,
                                              allow_test_defaults=True)
                else:
                    try:
                        data = restaurant.give(self.server.db, user_id, payload.get("osyokuji_type"),
                                               allow_test_defaults=True)
                    except restaurant.InsufficientMoney:
                        self.respond(409, {"error": "insufficient restaurant money"})
                        return
                    except restaurant.InsufficientItems:
                        self.respond(409, {"error": "insufficient restaurant items"})
                        return
                    except restaurant.AlreadyFull:
                        self.respond(409, {"error": "restaurant already full"})
                        return
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                logging.warning("Restaurant uses synthetic local test rules")
            elif self.path == service.MAIL_NUM_PATH:
                data = service.test_mail_count(self.server.db, payload)
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.MAIL_LIST_PATH, service.MAIL_OPEN_PATH,
                               service.MAIL_ALL_OPEN_PATH):
                user_id = service.test_user_id(payload)
                try:
                    if self.path == service.MAIL_LIST_PATH:
                        data = mail.list_mail(self.server.db, user_id, payload.get("page"))
                    elif self.path == service.MAIL_OPEN_PATH:
                        data = mail.open_mail(self.server.db, user_id, payload.get("uid"))
                    else:
                        data = mail.open_all(self.server.db, user_id)
                except LookupError:
                    self.respond(404, {"error": "mail not found"})
                    return
                except OverflowError:
                    self.respond(409, {"error": "wallet limit exceeded"})
                    return
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path in (service.MONEY_PATH, service.EVO_STOCK_PATH, service.EVO_SELL_PATH):
                user_id = service.test_user_id(payload)
                if self.path == service.MONEY_PATH:
                    data = wallet.balance(self.server.db, user_id)
                elif self.path == service.EVO_STOCK_PATH:
                    data = evolution_inventory.stock(self.server.db, user_id)
                else:
                    try:
                        data = evolution_inventory.sell(
                            self.server.db, user_id, payload.get("evo_item_id"),
                            payload.get("evo_item_num"))
                    except LookupError:
                        self.respond(409, {"error": "insufficient evolution items"})
                        return
                    except OverflowError:
                        self.respond(409, {"error": "wallet limit exceeded"})
                        return
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path == service.MISSION_BATTLE_PATH:
                if not service.record_tutorial_mission_battle(self.server.db, payload):
                    self.respond(409, {"error": "tutorial mission battle unavailable"})
                    return
                data = None
            elif self.path in (service.TUTORIAL_PROGRESS_UPDATE_PATH,
                               service.TUTORIAL_TOPICS_UPDATE_PATH):
                user_id = service.test_user_id(payload)
                if self.path == service.TUTORIAL_PROGRESS_UPDATE_PATH:
                    progress = payload.get("progress")
                    if type(progress) is not int or not 0 <= progress <= service.TUTORIAL_CLEAR:
                        raise ValueError("invalid test request")
                    # 本地进度只能前进，完成后不可回退。
                    updated = save_storage.update_tutorial_progress(self.server.db, user_id, progress)
                else:
                    topics = payload.get("saw_tutorial_topics")
                    if type(topics) is not int or not 0 <= topics < 2 ** 32:
                        raise ValueError("invalid test request")
                    # 本地已读提示位只增不减。
                    updated = save_storage.update_tutorial_topics(self.server.db, user_id, topics)
                if not updated:
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                data = None
            elif self.path == service.TUTORIAL_CLEAR_PATH:
                user_id = service.test_user_id(payload)
                if not save_storage.mark_tutorial_complete(self.server.db, user_id):
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                data = None
            elif self.path == service.USE_BP_PATH:
                if (service.test_tutorial_character(self.server.db, payload) is None
                        or not save_storage.consume_tutorial_bp(
                            self.server.db, payload["user_id"])):
                    self.respond(409, {"error": "tutorial BP unavailable"})
                    return
                data = {"m_bp_rec_all": 0}
            elif self.path == service.BIG_BOSS_RESULT_PATH:
                data = service.test_boss_result(self.server.db, payload)
                if data is None:
                    self.respond(409, {"error": "tutorial result unavailable"})
                    return
            elif self.path == service.CHARACTER_LIST_PATH:
                if service.test_supported_character(self.server.db, payload) is None:
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                try:
                    data = service.character_list(payload, self.server.character_catalog,
                                                  self.server.character_test_defaults)
                except LookupError:
                    self.respond(404, {"error": "character data unavailable"})
                    return
                if data is None:
                    self.respond(503, {"error": "character catalog not configured"})
                    return
            elif self.path == service.HOME_PARAM_PATH:
                character_id = service.test_supported_character(self.server.db, payload)
                if character_id is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                if not isinstance(payload.get("vc"), str):
                    raise ValueError("invalid test request")
                if self.server.character_inventory_test:
                    if not self.prepare_test_inventory(payload["user_id"], character_id):
                        return
                    try:
                        party = character_inventory.home_party(self.server.db, payload["user_id"])
                    except LookupError:
                        self.respond(409, {"error": "formation appearance unavailable"})
                        return
                    if party is None:
                        self.respond(409, {"error": "save unavailable"})
                        return
                else:
                    try:
                        characters = service.character_list(
                            {"chara_id_list": json.dumps([character_id])},
                            self.server.character_catalog, self.server.character_test_defaults)
                    except LookupError:
                        self.respond(404, {"error": "character data unavailable"})
                        return
                    if characters is None:
                        self.respond(503, {"error": "character catalog not configured"})
                        return
                    party = [{"iImageNo": characters["modelIdList"][0], "iAttribute": 0}]
                logging.warning("Home menu uses synthetic local test data")
                data = tutorial_fixture.build_home_menu(party, restaurant.LOCAL_TEST_GAUGE_LIMITS)
            elif self.path in (service.ADV_PRESENT_LIST_PATH, service.ADV_PRESENT_CLAIM_PATH):
                if service.test_supported_character(self.server.db, payload) is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
                if any(type(payload.get(key)) is not int
                       or not -(2 ** 31) <= payload[key] < 2 ** 31
                       for key in ("adv_part_id", "event_type")):
                    raise ValueError("invalid test request")
                story = (payload["adv_part_id"], payload["event_type"])
                configured = any(key[:2] == story for key in self.server.story_gift_catalog)
                if not configured and story not in ((1, 1), (1, 2)):
                    self.respond(404, {"error": "not found"})
                    return
                if self.path == service.ADV_PRESENT_LIST_PATH:
                    try:
                        data = story_gifts.list_gifts(
                            self.server.db, payload["user_id"], *story, self.server.story_gift_catalog)
                    except story_gifts.ItemConflict:
                        self.respond(409, {"error": "conflicting story gift data"})
                        return
                else:
                    present = payload.get("presentParam")
                    if not isinstance(present, str):
                        raise ValueError("invalid test request")
                    try:
                        gift = json.loads(present)
                    except RecursionError:
                        raise ValueError("invalid test request") from None
                    if not isinstance(gift, dict) or type(gift.get("id")) is not int:
                        raise ValueError("invalid test request")
                    try:
                        data = story_gifts.claim(
                            self.server.db, payload["user_id"], *story, gift["id"],
                            self.server.story_gift_catalog)
                    except LookupError:
                        self.respond(404, {"error": "story gift unavailable"})
                        return
                    except OverflowError:
                        self.respond(409, {"error": "evolution item limit exceeded"})
                        return
                    except story_gifts.ItemConflict:
                        self.respond(409, {"error": "conflicting evolution item data"})
                        return
                if data is None:
                    self.respond(409, {"error": "save unavailable"})
                    return
            elif self.path == service.ADV_PLAY_FLAG_PATH:
                if any(type(payload.get(key)) is not int
                       or not -(2 ** 31) <= payload[key] < 2 ** 31
                       for key in ("adv_part_id", "event_type")):
                    raise ValueError("invalid test request")
                logging.info("Story play flag: adv_part_id=%d event_type=%d",
                             payload["adv_part_id"], payload["event_type"])
                if payload["adv_part_id"] != 1 or payload["event_type"] not in (0, 1, 2, 3):
                    self.respond(404, {"error": "not found"})
                    return
                if not service.record_tutorial_story_played(self.server.db, payload):
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                data = None
            elif self.path in (service.MY_PAGE_PATH, service.MY_FRIENDS_PATH,
                               service.EQUIP_DATA_PATH, service.CHARA_BOOST_PATH,
                               service.CHARA_LEVEL_PATH, service.ADV_PART_PATH):
                character_id = (service.test_tutorial_character(self.server.db, payload)
                                if self.path == service.ADV_PART_PATH
                                else service.test_supported_character(self.server.db, payload))
                if character_id is None:
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                if self.path == service.MY_PAGE_PATH:
                    bp = save_storage.tutorial_bp(self.server.db, payload["user_id"])
                    if bp is None:
                        self.respond(409, {"error": "tutorial state unavailable"})
                        return
                    mail_count = save_storage.unopened_mail_count(
                        self.server.db, payload["user_id"])
                    if mail_count is None:
                        self.respond(409, {"error": "save unavailable"})
                        return
                    completed = save_storage.is_tutorial_complete(self.server.db, payload["user_id"])
                    tutorial_step = save_storage.tutorial_progress(self.server.db, payload["user_id"])
                    topics = save_storage.tutorial_topics(self.server.db, payload["user_id"])
                    data = tutorial_fixture.build_tutorial_home(
                        character_id, bp, mail_count, tutorial_step, not completed, topics)
                    if completed and self.server.recovery_rules is not None:
                        try:
                            resources = recovery.update(
                                self.server.db, payload["user_id"], self.server.recovery_rules)
                        except recovery.RecoveryConflict:
                            self.respond(409, {"error": "local recovery unavailable"})
                            return
                        if resources is None:
                            self.respond(409, {"error": "save unavailable"})
                            return
                        data["user_status"].update({
                            "stamina": resources["stamina"], "bp": resources["bp"],
                            "bp_max": resources["bp_max"],
                            "stm_need_sec": resources["stamina_next"] or self.server.recovery_rules.stamina_interval,
                            "bp_need_sec": resources["bp_next"] or self.server.recovery_rules.bp_interval,
                        })
                        data["lv_status"]["pl_maxconsumption"] = resources["stamina_max"]
                        data["rec_stm_h"] = 3600 // self.server.recovery_rules.stamina_interval
                        data["rec_bp_h"] = 3600 // self.server.recovery_rules.bp_interval
                    balance = wallet.balance(self.server.db, payload["user_id"])
                    if balance is None:
                        self.respond(409, {"error": "save unavailable"})
                        return
                    data["user_status"]["ryo"] = balance["money"]
                    data["user_status"]["anitama"] = balance["anitama"]
                elif self.path == service.MY_FRIENDS_PATH:
                    data = {"userName": "Local test", "friendList": []}
                elif self.path == service.EQUIP_DATA_PATH:
                    if self.server.character_inventory_test:
                        if not self.prepare_test_inventory(payload["user_id"], character_id):
                            return
                        try:
                            data = character_inventory.equip_data(self.server.db, payload["user_id"])
                        except LookupError:
                            self.respond(409, {"error": "formation not initialized"})
                            return
                    else:
                        data = tutorial_fixture.build_tutorial_equip(character_id)
                elif self.path == service.CHARA_BOOST_PATH:
                    data = {"boost_list": []}
                elif self.path == service.CHARA_LEVEL_PATH:
                    data = tutorial_fixture.build_tutorial_level_data()
                else:
                    if (type(payload.get("adv_part_id")) is not int
                            or type(payload.get("area_id")) is not int):
                        raise ValueError("invalid test request")
                    if payload["adv_part_id"] != 1 or payload["area_id"] != -1:
                        self.respond(404, {"error": "not found"})
                        return
                    data = tutorial_fixture.build_tutorial_story()
            elif self.path == service.SAVE_INITIALIZE_PATH:
                user_id = payload.get("user_id")
                if (not isinstance(user_id, str) or not user_id
                        or len(user_id.encode("utf-8")) > 256
                        or not isinstance(payload.get("device_id"), str)
                        or not payload["device_id"]):
                    raise ValueError("invalid test request")
                if not save_storage.tutorial_pending(self.server.db, user_id):
                    self.respond(409, {"error": "tutorial state unavailable"})
                    return
                data = None
            elif self.path in (service.TUTORIAL_PROGRESS_PATH,
                               service.UPDATE_DISPLAY_NAME_PATH,
                               service.ACCOUNT_DELETE_CHECK_PATH,
                               service.TITLE_PARAM_PATH):
                if not all(isinstance(payload.get(name), str)
                           for name in ("session_id", "user_id", "device_id")):
                    raise ValueError("invalid test request")
                if self.path == service.TUTORIAL_PROGRESS_PATH:
                    progress = save_storage.tutorial_progress(self.server.db, payload["user_id"])
                    data = {"progress": progress, "new_tutorial": False}
                elif self.path == service.ACCOUNT_DELETE_CHECK_PATH:
                    data = {"isAccountDelete": False}
                elif self.path == service.TITLE_PARAM_PATH:
                    if not isinstance(payload.get("vc"), str):
                        raise ValueError("invalid test request")
                    save = service.test_save_request(
                        self.server.db, service.SAVE_CHECK_PATH, payload)
                    pending = save_storage.tutorial_pending(self.server.db, payload["user_id"])
                    completed = save_storage.is_tutorial_complete(self.server.db, payload["user_id"])
                    if save["result"] and not pending and not completed:
                        self.respond(503, {"error": "existing save state unsupported"})
                        return
                    if completed:
                        title_route = service.TITLE_OPEN_HOME
                    elif pending:
                        title_route = service.TITLE_RESUME_TUTORIAL
                    else:
                        title_route = service.TITLE_FIRST_PLAY
                    data = {"br": title_route, "title_bg_name": ""}
                else:
                    data = None
            else:
                data = service.test_save_request(self.server.db, self.path, payload)
            self.original_response(service.response(config, data))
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
        news = news_service.route("GET", self.path)
        if news is not None:
            self.request_handler = "news"
            if not self.server.original_test_enabled:
                self.respond(404, {"error": "not found"})
                return
            access_error = self.local_access(allow_adb_reverse=True)
            if access_error:
                self.respond(access_error, {"error": "local access required"})
                return
            self.send_response(news.status)
            for name, value in news.headers:
                self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(news.body)
            self.close_connection = True
        elif self.path == "/local/test-session":
            self.request_handler = "local_identity"
            if not self.server.original_test_enabled:
                self.respond(404, {"error": "not found"})
                return
            access_error = self.local_access()
            if access_error:
                self.respond(access_error, {"error": "local access required"})
                return
            self.respond(200, service.TEST_SESSION)
        elif self.path == service.VERSION_PATH:
            self.request_handler = "version"
            if self.server.original_config is None:
                self.respond(503, {"error": "original service not configured"})
                return
            self.original_response(service.version_response(self.server.original_config))
        elif self.path == service.TEMPORARY_CREDENTIAL_PATH:
            self.request_handler = "original_test"
            if self.original_test_available():
                self.original_response(service.response(
                    self.server.original_config,
                    {"session_id": service.TEST_SESSION["session_id"], "oauth_token": ""}
                ))
        elif self.path == "/api/v1/home":
            self.request_handler = "game"
            self.game_request("home")
        elif self.path not in ("/api/session", "/api/v1/session"):
            self.respond(404, {"error": "not found"})
        else:
            self.request_handler = "session"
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
        self.receive_body()
        if self.path == "/api/v1/team":
            self.request_handler = "game"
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
        self.request_handler = "cors"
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
        self.receive_body()
        if self.path not in ("/api/session", "/api/v1/session"):
            self.respond(404, {"error": "not found"})
        else:
            self.request_handler = "session"
            self.session_request(True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    host, port, db = parse_config(os.environ)
    # 非回环部署必须通过本地反向代理提供 HTTPS；本服务本身不终止 TLS。
    seed_path = os.environ.get("PAZUANI_GAME_SEED")
    seed = game_state.load_seed(seed_path) if seed_path else None
    original_config = service.load_config(os.environ)
    character_catalog = service.load_character_catalog(os.environ.get("PAZUANI_CHARACTER_CATALOG"))
    story_gift_catalog = story_gifts.load_catalog(os.environ.get("PAZUANI_STORY_GIFTS"))
    local_mode = os.environ.get("PAZUANI_LOCAL_IDENTITY", "0")
    if local_mode not in ("0", "1"):
        raise ValueError("PAZUANI_LOCAL_IDENTITY must be 0 or 1")
    original_test = os.environ.get("PAZUANI_ORIGINAL_LOCAL_TEST", "0")
    if original_test not in ("0", "1"):
        raise ValueError("PAZUANI_ORIGINAL_LOCAL_TEST must be 0 or 1")
    character_defaults = os.environ.get("PAZUANI_CHARACTER_TEST_DEFAULTS", "0")
    if character_defaults not in ("0", "1"):
        raise ValueError("PAZUANI_CHARACTER_TEST_DEFAULTS must be 0 or 1")
    inventory_test = os.environ.get("PAZUANI_CHARACTER_INVENTORY_TEST", "0")
    if inventory_test not in ("0", "1"):
        raise ValueError("PAZUANI_CHARACTER_INVENTORY_TEST must be 0 or 1")
    restaurant_defaults = os.environ.get("PAZUANI_RESTAURANT_TEST_DEFAULTS", "0")
    if restaurant_defaults not in ("0", "1"):
        raise ValueError("PAZUANI_RESTAURANT_TEST_DEFAULTS must be 0 or 1")
    server = AccountServer((host, port), db, game_origins(os.environ), seed,
                           original_config, local_identity_enabled=local_mode == "1",
                           original_test_enabled=original_test == "1",
                           character_catalog=character_catalog,
                           character_test_defaults=character_defaults == "1",
                           story_gift_catalog=story_gift_catalog,
                           restaurant_test_defaults=restaurant_defaults == "1",
                           character_inventory_test=inventory_test == "1",
                           recovery_rules=recovery.load_rules(os.environ))
    logging.info("Account service listening on %s:%d", host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
