"""已核实的原版请求；未核实的接口不在此伪造。"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import wire_protocol


VERSION_PATH = "/~app03/v63000/request_app_version.php"
TEMPORARY_CREDENTIAL_PATH = "/~app03/v63000/request_temporary_credential.php"
TOKEN_CREDENTIAL_PATH = "/~app03/v63000/request_token_credential.php"
ROOT_FLAG_UPDATE_PATH = "/~app03/v63000/request_root_flag_update.php"
SAVE_CHECK_PATH = "/~app03/v63000/request_savedata_check.php"
SAVE_CREATE_PATH = "/~app03/v63000/request_savedata_create.php"
TEST_SESSION = {"user_id": "1", "session_id": "pazuani-local-session-1"}
REQUEST_PATHS = frozenset({
    VERSION_PATH,
    TEMPORARY_CREDENTIAL_PATH,
    TOKEN_CREDENTIAL_PATH,
    ROOT_FLAG_UPDATE_PATH,
    SAVE_CHECK_PATH,
    SAVE_CREATE_PATH,
    "/~app03/v63000/request_mypage.php",
})


def load_config(environ):
    names = ("PAZUANI_ORIGINAL_CIPHER_KEY_FILE", "PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE",
             "PAZUANI_ORIGINAL_APP_VERSION")
    values = [environ.get(name) for name in names]
    if not any(values):
        return None
    if not all(values):
        raise ValueError("all original service settings are required")
    cipher_key = Path(values[0]).read_bytes()
    signature_key = Path(values[1]).read_bytes()
    if not cipher_key or not signature_key:
        raise ValueError("original service keys must not be empty")
    version = int(values[2])
    if not 1 <= version <= 2147483647:
        raise ValueError("invalid original app version")
    return cipher_key, signature_key, version


def response(config, data):
    cipher_key, signature_key, _ = config
    header = '{"id":0,"statusCode":200,"description":"","bCompress":false}'
    body = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    return wire_protocol.encode_response(header, body, cipher_key, signature_key).encode("ascii")


def version_response(config):
    return response(config, {"app_version": config[2]})


def initialize_test_saves(db):
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS original_test_saves ("
            "user_id TEXT PRIMARY KEY, character_id INTEGER NOT NULL)"
        )
        connection.commit()


def test_save_request(db, path, payload):
    user_id = payload.get("user_id")
    if not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256:
        raise ValueError("invalid user identifier")
    with closing(sqlite3.connect(db, timeout=10)) as connection:
        if path == SAVE_CREATE_PATH:
            character_id = payload.get("character_id")
            invite_code = payload.get("inviteCode")
            if (type(character_id) is not int or not -(2 ** 31) <= character_id < 2 ** 31
                    or not isinstance(invite_code, str)):
                raise ValueError("invalid save request")
            connection.execute(
                "INSERT INTO original_test_saves (user_id, character_id) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO NOTHING", (user_id, character_id)
            )
            connection.commit()
            return {}
        row = connection.execute(
            "SELECT 1 FROM original_test_saves WHERE user_id = ?", (user_id,)
        ).fetchone()
        return {"result": 1 if row else 0}
