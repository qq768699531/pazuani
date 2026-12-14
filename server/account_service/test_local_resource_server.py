import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app
import local_resource_server


class LocalResourceServerTests(unittest.TestCase):
    def test_launcher_initializes_real_server_with_isolated_runtime(self):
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
            settings = {"PAZUANI_LOCAL_RUNTIME": str(runtime), "PAZUANI_ISOLATED_PORT": "0"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(app, "original_test_address"),
                  mock.patch.object(app.AccountServer, "serve_forever") as serve,
                  mock.patch.object(local_resource_server.logging, "basicConfig")):
                local_resource_server.main()
            serve.assert_called_once()

    def test_launcher_uses_existing_runtime_and_closes_its_server(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource-root.txt").write_text(str(runtime), encoding="utf-8")
            (runtime / "resource-candidate-53184.sqlite").touch()
            server = mock.Mock()
            settings = {"PAZUANI_LOCAL_RUNTIME": str(runtime), "PAZUANI_ISOLATED_PORT": "53184"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(app, "original_test_address"),
                  mock.patch.object(app, "AccountServer", return_value=server) as create,
                  mock.patch.object(local_resource_server, "ResourceCatalog") as catalog,
                  mock.patch.object(local_resource_server.logging, "basicConfig"),
                  mock.patch.object(local_resource_server.service, "load_config", return_value=()),
                  mock.patch.object(local_resource_server.service, "load_character_catalog", return_value=None),
                  mock.patch.object(local_resource_server.story_gifts, "load_catalog", return_value={}),
                  mock.patch.object(local_resource_server.recovery, "load_rules", return_value=None)):
                local_resource_server.main()
            self.assertEqual(create.call_args.args[0], ("127.0.0.1", 53184))
            self.assertTrue(create.call_args.kwargs["original_test_enabled"])
            self.assertEqual(server.resource_catalog, catalog.return_value)
            self.assertIs(server.RequestHandlerClass, local_resource_server.LocalHandler)
            server.serve_forever.assert_called_once()
            server.server_close.assert_called_once()

    def test_launcher_requires_existing_database(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            (runtime / "resource-root.txt").write_text(str(runtime), encoding="utf-8")
            settings = {"PAZUANI_LOCAL_RUNTIME": str(runtime), "PAZUANI_ISOLATED_PORT": "53184"}
            with (mock.patch.dict(os.environ, settings, clear=True),
                  mock.patch.object(local_resource_server, "ResourceCatalog"),
                  mock.patch.object(app, "AccountServer") as create):
                with self.assertRaises(FileNotFoundError):
                    local_resource_server.main()
                create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
