"""启动现有资源和存档的本机联调服务。"""

import logging
import os
from pathlib import Path

import app
import recovery
import service
import story_gifts
from local_resource_catalog import ResourceCatalog, ResourceHandler


class LocalHandler(ResourceHandler):
    def local_access(self, allow_adb_reverse=False):
        hosts = self.headers.get_all("Host", [])
        if (allow_adb_reverse and self.server.server_address == ("127.0.0.1", self.server.local_port)
                and self.client_address[0] == "127.0.0.1"
                and not self.headers.get_all("Origin") and len(hosts) == 1
                and hosts[0].lower() in ("localhost:53164", "127.0.0.1:53164")):
            return None
        return super().local_access(allow_adb_reverse)


def main():
    runtime = Path(os.environ["PAZUANI_LOCAL_RUNTIME"]).resolve(strict=True)
    port = int(os.environ["PAZUANI_ISOLATED_PORT"])
    resource_root = Path((runtime / "resource-root.txt").read_text(encoding="utf-8").strip())
    catalog = ResourceCatalog(resource_root, {
        "AssetListTutorial.txt": runtime / "AssetListTutorial.txt",
        "AssetList_android.txt": runtime / "AssetList.txt",
    })
    os.environ.update({
        "PAZUANI_ORIGINAL_CIPHER_KEY_FILE": str(runtime / "original-cipher.key"),
        "PAZUANI_ORIGINAL_SIGNATURE_KEY_FILE": str(runtime / "original-signature.key"),
        "PAZUANI_ORIGINAL_APP_VERSION": "63000",
    })
    db = runtime / f"resource-candidate-{port}.sqlite"
    if not db.is_file():
        raise FileNotFoundError(db)
    app.original_test_address = lambda address: address == ("127.0.0.1", port)
    logging.basicConfig(
        filename=runtime / f"resource-candidate-{port}.log",
        encoding="utf-8", level=logging.INFO, format="%(levelname)s: %(message)s",
    )
    server = app.AccountServer(
        ("127.0.0.1", port), str(db), [], None, service.load_config(os.environ),
        original_test_enabled=True,
        character_catalog=service.load_character_catalog(os.environ.get("PAZUANI_CHARACTER_CATALOG")),
        character_test_defaults=True,
        story_gift_catalog=story_gifts.load_catalog(os.environ.get("PAZUANI_STORY_GIFTS")),
        restaurant_test_defaults=True, character_inventory_test=True,
        recovery_rules=recovery.load_rules(os.environ),
    )
    server.local_port = port
    server.resource_catalog = catalog
    server.RequestHandlerClass = LocalHandler
    logging.info("Local resource server listening on 127.0.0.1:%d", port)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
