import tempfile
import unittest
from pathlib import Path

from resource_catalog import ROOT_PATH, ResourceCatalog


class ResourceCatalogTests(unittest.TestCase):
    def test_empty_default_catalog_exposes_no_placeholder_resources(self):
        catalog = ResourceCatalog()
        self.assertEqual(catalog.files, {})
        self.assertEqual(catalog.manifests, {})
        with self.assertRaises(ValueError):
            ResourceCatalog(source_root=Path("."))

    def test_only_available_indexed_ui_and_known_events_are_exposed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "UI").mkdir()
            (root / "UI" / "present.assetbundle").write_bytes(b"resource")
            (root / "Event" / "xml").mkdir(parents=True)
            (root / "Event" / "xml" / "xml_Event_000001.assetbundle").write_bytes(b"event")
            (root / "Event" / "xml" / "unknown.assetbundle").write_bytes(b"ignored")
            index = root / "index.txt"
            index.write_text("0,UI/present,1,\n0,UI/missing,1,\n", encoding="ascii")
            catalog = ResourceCatalog(root, {"AssetListTutorial.txt": index})
            self.assertEqual(catalog.manifests[f"{ROOT_PATH}/AssetListTutorial.txt"],
                             b"0,UI/present,1,0,8\n")
            self.assertEqual(len(catalog.files), 2)
            self.assertIn(f"{ROOT_PATH}/Android/Event/xml/xml_Event_000001.assetbundle", catalog.files)

    def test_rejects_empty_or_unsafe_index(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index = root / "index.txt"
            for content in ("0,UI/missing,1,\n", "0,UI/../outside,1,\n"):
                index.write_text(content, encoding="ascii")
                with self.assertRaises(ValueError):
                    ResourceCatalog(root, {"AssetListTutorial.txt": index})


if __name__ == "__main__":
    unittest.main()
