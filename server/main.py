"""组合启动账号、新闻、资源和游戏接口。"""

import logging
import os
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SERVER_DIR / "account_service"))

import app
import game_state
import recovery
import service
import story_gifts
from resource_catalog import ResourceCatalog, ResourceHandler
from config import game_origins


class ServerHandler(ResourceHandler):
    def local_access(self, allow_adb_reverse=False):
        hosts = self.headers.get_all("Host", [])
        if (allow_adb_reverse and self.server.server_address[0] == "127.0.0.1"
                and self.client_address[0] == "127.0.0.1"
                and not self.headers.get_all("Origin") and len(hosts) == 1
                and hosts[0].lower() in ("localhost:53164", "127.0.0.1:53164")):
            return None
        return super().local_access(allow_adb_reverse)


def main():
    runtime = Path(os.environ["PAZUANI_SERVER_RUNTIME"]).resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    port = int(os.environ["PAZUANI_SERVER_PORT"])
    resource_files = (
        runtime / "resource-root.txt",
        runtime / "AssetList.txt",
        runtime / "AssetListTutorial.txt",
    )
    present_resources = [path.exists() for path in resource_files]
    if any(present_resources) and not all(present_resources):
        raise FileNotFoundError("resource-root.txt and both asset lists must be configured together")
    if all(present_resources):
        if not all(path.is_file() for path in resource_files):
            raise FileNotFoundError("resource catalog files must be regular files")
        resource_root_value = resource_files[0].read_text(encoding="utf-8").strip()
        if not resource_root_value:
            raise ValueError("resource root must not be empty")
        resource_root = Path(resource_root_value)
        catalog = ResourceCatalog(resource_root, {
            "AssetListTutorial.txt": resource_files[2],
            "AssetList_android.txt": resource_files[1],
        })
    else:
        catalog = ResourceCatalog()

    cipher_key = runtime / "original-cipher.key"
    signature_key = runtime / "original-signature.key"
    if cipher_key.exists() != signature_key.exists():
        raise FileNotFoundError("both original protocol key files must be present together")
    service_config = dict(os.environ)
    for name in (
        "PAZUANI_ORIGINAL_CIPHER_KEY_FILE",
        "PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE",
        "PAZUANI_ORIGINAL_APP_VERSION",
    ):
        service_config.pop(name, None)
    if cipher_key.exists():
        service_config.update({
            "PAZUANI_ORIGINAL_CIPHER_KEY_FILE": str(cipher_key),
            "PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE": str(signature_key),
            "PAZUANI_ORIGINAL_APP_VERSION": "63000",
        })
    db = runtime / f"resource-candidate-{port}.sqlite"
    seed_path = runtime / "game-seed.json"
    seed = game_state.load_seed(seed_path) if seed_path.is_file() else None
    original_test_address = app.original_test_address
    app.original_test_address = lambda address: address == ("127.0.0.1", port)
    logging.basicConfig(
        filename=runtime / f"resource-candidate-{port}.log",
        encoding="utf-8", level=logging.INFO, format="%(levelname)s: %(message)s",
    )
    server = app.AccountServer(
        ("127.0.0.1", port), str(db), game_origins(os.environ), seed,
        service.load_config(service_config),
        original_test_enabled=True,
        character_catalog=service.load_character_catalog(os.environ.get("PAZUANI_CHARACTER_CATALOG")),
        character_test_defaults=True,
        story_gift_catalog=story_gifts.load_catalog(os.environ.get("PAZUANI_STORY_GIFTS")),
        restaurant_test_defaults=True, character_inventory_test=True,
        recovery_rules=recovery.load_rules(os.environ),
    )
    server.resource_catalog = catalog
    server.RequestHandlerClass = ServerHandler
    if not all(present_resources):
        logging.info("No resource catalog configured; asset routes are unavailable.")
    if not cipher_key.exists():
        logging.info("Original protocol keys are not configured; legacy signed routes return 503.")
    logging.info("Server listening on 127.0.0.1:%d", port)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        app.original_test_address = original_test_address


if __name__ == "__main__":
    main()
