"""已核实的原版请求；未核实的接口不在此伪造。"""

import json
from pathlib import Path

import wire_protocol


VERSION_PATH = "/~app03/v63000/request_app_version.php"
REQUEST_PATHS = frozenset({
    VERSION_PATH,
    "/~app03/v63000/request_temporary_credential.php",
    "/~app03/v63000/request_token_credential.php",
    "/~app03/v63000/request_savedata_check.php",
    "/~app03/v63000/request_savedata_create.php",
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


def version_response(config):
    cipher_key, signature_key, version = config
    header = '{"id":0,"statusCode":200,"description":"","bCompress":false}'
    body = json.dumps({"app_version": version}, separators=(",", ":"))
    return wire_protocol.encode_response(header, body, cipher_key, signature_key).encode("ascii")
