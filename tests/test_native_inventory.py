import importlib.util
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("native_inventory", Path(__file__).resolve().parents[1] /
                                            "tools/inventory-native-ports.py")
inventory = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(inventory)


class NativeInventory(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for directory in ("smg/gamedata", "smg/embedded", "smg/gamefiles", "smg/saves",
                          "mkwiita-nextos/data/cooked", "mkwiita-nextos/.nxrelease",
                          "mkwiita-nextos/runtime"):
            (self.root / directory).mkdir(parents=True)
        for name, value in {
            "smg/gamedata/.prepared": "RMGE01 revision 0, setup 1\n",
            "smg/gamedata/a": "abc", "smg/embedded/b": "xy",
            "smg/gamefiles/original": "excluded", "smg/saves/personal": "excluded",
            "smg/galaxy-gamedata.sha1": "original SHA1 evidence",
            "mkwiita-nextos/nxrun.plan": "nxrun-plan/1\nport-id=mkwiita-nextos\n"
            "prepare-root=data\nprepare-input=gamedata\n",
            "mkwiita-nextos/data/cooked/example": "data",
            "mkwiita-nextos/data/.prepared.json": json.dumps({"schema": "nxrun-prepared/1",
                "contract": "PREPARE/1", "outputs": [{"path": "example"}]}),
            "mkwiita-nextos/.nxrelease/generation.json": "{}",
            "mkwiita-nextos/runtime/executable": "excluded",
        }.items():
            (self.root / name).write_text(value)

    def test_summary_does_not_hash_data(self):
        result = inventory.describe(self.root)
        self.assertFalse(result["hashes_calculated"])
        self.assertFalse(result["publication_authorized"])
        self.assertEqual(result["galaxy"]["variant_id"], "RMGE01")
        self.assertEqual(result["galaxy"]["trees"][1]["bytes"], 2)
        self.assertEqual(result["galaxy"]["trees"][0]["files"], 2)
        self.assertNotIn("entries", result["galaxy"])
        self.assertEqual(result["nextos"]["prepared_metadata"][0]["outputs_entries"], 1)

    def test_hash_only_selected_trees_and_repeatably(self):
        result = inventory.describe(self.root, hashes=True)
        self.assertEqual(result, inventory.describe(self.root, hashes=True))
        galaxy = result["galaxy"]["entries"]
        self.assertEqual(next(row["sha256"] for row in galaxy if row["path"] == "gamedata/a"),
                         hashlib.sha256(b"abc").hexdigest())
        self.assertFalse(any("gamefiles" in row["path"] or "saves" in row["path"] for row in galaxy))
        self.assertTrue(all(row["path"].startswith("data") for row in result["nextos"]["entries"]))

    def test_rejects_link_in_data(self):
        (self.root / "smg/embedded/link").symlink_to("/etc/passwd")
        with self.assertRaises(ValueError):
            inventory.describe(self.root)

    def test_rejects_identity_change(self):
        (self.root / "smg/gamedata/.prepared").write_text("unknown")
        with self.assertRaises(ValueError):
            inventory.describe(self.root)


if __name__ == "__main__":
    unittest.main()
