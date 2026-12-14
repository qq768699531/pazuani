import os
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import app
import resource_server


class ResourceServerTests(unittest.TestCase):
    def test_launcher_initializes_real_server_with_configured_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "UI").mkdir()
            (runtime / "UI" / "sample.assetbundle").write_bytes(b"resource")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            for name in ("original-cipher.key", "original-signature.key"):
                (runtime / name).write_bytes(b"test-key")
            (runtime / "resource-root.txt").write_text(str(runtime), encoding="utf-8")
            (runtime / "resource-candidate-0.sqlite").touch()
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "0"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(app, "original_test_address"),
                  mock.patch.object(app.AccountServer, "serve_forever") as serve,
                  mock.patch.object(resource_server.logging, "basicConfig")):
                resource_server.main()
            serve.assert_called_once()

    def test_launcher_uses_configured_runtime_and_closes_server(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource-root.txt").write_text(str(runtime), encoding="utf-8")
            (runtime / "resource-candidate-53184.sqlite").touch()
            server = mock.Mock()
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "53184"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(app, "original_test_address"),
                  mock.patch.object(app, "AccountServer", return_value=server) as create,
                  mock.patch.object(resource_server, "ResourceCatalog") as catalog,
                  mock.patch.object(resource_server.logging, "basicConfig"),
                  mock.patch.object(resource_server.service, "load_config", return_value=()),
                  mock.patch.object(resource_server.service, "load_character_catalog", return_value=None),
                  mock.patch.object(resource_server.story_gifts, "load_catalog", return_value={}),
                  mock.patch.object(resource_server.recovery, "load_rules", return_value=None)):
                resource_server.main()
            self.assertEqual(create.call_args.args[0], ("127.0.0.1", 53184))
            self.assertTrue(create.call_args.kwargs["original_test_enabled"])
            self.assertEqual(server.resource_catalog, catalog.return_value)
            self.assertIs(server.RequestHandlerClass, resource_server.ServerHandler)
            server.serve_forever.assert_called_once()
            server.server_close.assert_called_once()

    def test_launcher_requires_existing_database(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource-root.txt").write_text(str(runtime), encoding="utf-8")
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "53184"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(resource_server, "ResourceCatalog"),
                  mock.patch.object(app, "AccountServer") as create):
                with self.assertRaises(FileNotFoundError):
                    resource_server.main()
                create.assert_not_called()

    def test_launcher_passes_optional_game_seed_to_shared_server(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource-root.txt").write_text(str(runtime), encoding="utf-8")
            (runtime / "resource-candidate-53184.sqlite").touch()
            seed_path = runtime / "game-seed.json"
            seed_path.write_bytes(Path(__file__).with_name("example_seed.json").read_bytes())
            settings = {"PAZUANI_SERVER_RUNTIME": str(runtime), "PAZUANI_SERVER_PORT": "53184"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(resource_server, "ResourceCatalog"),
                  mock.patch.object(resource_server.game_state, "load_seed",
                                    wraps=resource_server.game_state.load_seed) as load,
                  mock.patch.object(resource_server.service, "load_config", return_value=()),
                  mock.patch.object(resource_server.service, "load_character_catalog", return_value=None),
                  mock.patch.object(resource_server.story_gifts, "load_catalog", return_value={}),
                  mock.patch.object(resource_server.recovery, "load_rules", return_value=None),
                  mock.patch.object(app, "AccountServer") as create):
                resource_server.main()
            load.assert_called_once_with(seed_path)
            self.assertEqual(create.call_args.args[3]["initial_team"], ["local_character_1"])

    def test_reverse_access_remains_loopback_only(self):
        handler = object.__new__(resource_server.ServerHandler)
        handler.server = SimpleNamespace(server_address=("127.0.0.1", 53184))
        handler.client_address = ("127.0.0.1", 1234)
        handler.headers = Message()
        handler.headers["Host"] = "localhost:53164"
        self.assertIsNone(handler.local_access(allow_adb_reverse=True))
        handler.headers["Origin"] = "https://example.invalid"
        self.assertEqual(handler.local_access(allow_adb_reverse=True), 403)


if __name__ == "__main__":
    unittest.main()
