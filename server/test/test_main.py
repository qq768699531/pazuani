import os
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SERVER_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_DIR / "account_service"))

import app
import main as server_main


class MainServerTests(unittest.TestCase):
    def test_launcher_initializes_real_server_with_configured_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "UI").mkdir()
            (runtime / "UI" / "sample.assetbundle").write_bytes(b"resource")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            (runtime / "resource-root.txt").write_text(str(runtime), encoding="utf-8")
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "0"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(app, "original_test_address"),
                  mock.patch.object(app.AccountServer, "serve_forever") as serve,
                  mock.patch.object(server_main.logging, "basicConfig")):
                server_main.main()
            serve.assert_called_once()

    def test_launcher_uses_configured_runtime_and_closes_server(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            server = mock.Mock()
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "53184"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(app, "original_test_address"),
                  mock.patch.object(app, "AccountServer", return_value=server) as create,
                  mock.patch.object(server_main, "ResourceCatalog") as catalog,
                  mock.patch.object(server_main.logging, "basicConfig"),
                  mock.patch.object(server_main.service, "load_config", return_value=()),
                  mock.patch.object(server_main.service, "load_character_catalog", return_value=None),
                  mock.patch.object(server_main.story_gifts, "load_catalog", return_value={}),
                  mock.patch.object(server_main.recovery, "load_rules", return_value=None)):
                server_main.main()
            self.assertEqual(create.call_args.args[0], ("127.0.0.1", 53184))
            self.assertTrue(create.call_args.kwargs["original_test_enabled"])
            self.assertEqual(server.resource_catalog, catalog.return_value)
            self.assertIs(server.RequestHandlerClass, server_main.ServerHandler)
            server.serve_forever.assert_called_once()
            server.server_close.assert_called_once()

    def test_launcher_creates_database_without_external_resource_or_key_files(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / "runtime"
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "53184"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(app.AccountServer, "serve_forever"),
                  mock.patch.object(server_main.logging, "basicConfig")):
                server_main.main()
            db = runtime / "resource-candidate-53184.sqlite"
            self.assertTrue(db.is_file())
            import sqlite3
            connection = sqlite3.connect(db)
            try:
                tables = {row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                connection.close()
            self.assertIn("accounts", tables)
            self.assertIn("game_profiles", tables)
            self.assertFalse((runtime / "original-cipher.key").exists())
            self.assertFalse((runtime / "original-signature.key").exists())

    def test_partial_original_protocol_key_pair_fails_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            key = runtime / "original-cipher.key"
            key.write_bytes(b"existing key material")
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "53184"}
            with mock.patch.dict(os.environ, settings, clear=True):
                with self.assertRaisesRegex(FileNotFoundError, "both original protocol key files"):
                    server_main.main()
            self.assertEqual(key.read_bytes(), b"existing key material")

    def test_partial_resource_catalog_configuration_fails_clearly(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource-root.txt").write_text(directory, encoding="utf-8")
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "53184"}
            with mock.patch.dict(os.environ, settings, clear=True):
                with self.assertRaisesRegex(FileNotFoundError, "both asset lists"):
                    server_main.main()

    def test_launcher_passes_optional_game_seed_to_shared_server(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            seed_path = runtime / "game-seed.json"
            seed_path.write_bytes((SERVER_DIR / "account_service" / "example_seed.json").read_bytes())
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "53184"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(server_main, "ResourceCatalog"),
                  mock.patch.object(server_main.game_state, "load_seed",
                                    wraps=server_main.game_state.load_seed) as load,
                  mock.patch.object(server_main.service, "load_config", return_value=()),
                  mock.patch.object(server_main.service, "load_character_catalog", return_value=None),
                  mock.patch.object(server_main.story_gifts, "load_catalog", return_value={}),
                  mock.patch.object(server_main.recovery, "load_rules", return_value=None),
                  mock.patch.object(app, "AccountServer") as create,
                  mock.patch.object(server_main.logging, "basicConfig")):
                server_main.main()
            load.assert_called_once_with(seed_path)
            self.assertEqual(create.call_args.args[3]["initial_team"], ["local_character_1"])

    def test_reverse_access_remains_loopback_only(self):
        handler = object.__new__(server_main.ServerHandler)
        handler.server = SimpleNamespace(server_address=("127.0.0.1", 53184))
        handler.client_address = ("127.0.0.1", 1234)
        handler.headers = Message()
        handler.headers["Host"] = "localhost:53164"
        self.assertIsNone(handler.local_access(allow_adb_reverse=True))
        handler.headers["Origin"] = "https://example.invalid"
        self.assertEqual(handler.local_access(allow_adb_reverse=True), 403)


if __name__ == "__main__":
    unittest.main()
