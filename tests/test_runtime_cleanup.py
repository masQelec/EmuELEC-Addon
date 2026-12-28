"""One flat runtime and a catalog protocol that cannot be paired with the old ES."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from dispatcher import projection
from storage import Source
from dispatcher import catalog_entries

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("emuelec_package", REPO / "tools/package.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class RuntimeCleanup(unittest.TestCase):
    def test_flat_runtime_no_historical_imports(self):
        runtime = REPO / "addon/runtime"
        self.assertFalse(any(p.is_dir() and p.name != "__pycache__" for p in runtime.iterdir()))
        for path in runtime.glob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    name = node.module or ""
                    self.assertFalse(name.split(".")[0] in
                                     {"r13", "r14", "r15", "r16", "r20", "r22", "r23", "r24", "native_ports"}, path)

    def test_projection_replaces_duplicate_platform_but_preserves_original(self):
        from xml.etree import ElementTree as XML
        with tempfile.TemporaryDirectory() as work:
            home = Path(work)
            data = home / "roms/gba"
            data.mkdir(parents=True)
            (data / "test.gba").write_bytes(b"fixture")
            config = home / ".emulationstation/es_systems_custom.cfg"
            config.parent.mkdir()
            original = b"<systemList><system><name>gba</name></system><system><name>r15-gba</name></system><system><name>custom</name></system></systemList>"
            config.write_bytes(original)
            run = home / "run"
            run.mkdir()
            projection(catalog_entries((Source("usb-a", home / "roms", True),), {}), run, home)
            names = [item.findtext("name") for item in XML.parse(run / "catalog-systems.cfg").getroot()]
            self.assertEqual(names, ["gba"])
            self.assertEqual(config.read_bytes(), original)

    def test_packaging_refuses_old_frontend_protocol(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)
            data = bytearray(64)
            data[:7] = b"\x7fELF\x02\x01\x01"
            data[18:20] = (183).to_bytes(2, "little")
            patches = {name: package.sha(REPO / "tools/src" / name) for name in package.FRONTEND_PATCHES}
            def write(data):
                (path / "emulationstation").write_bytes(data)
                (path / "frontend-build.json").write_text(json.dumps({
                    "arch": "ne", "source": package.FRONTEND_SOURCE, "patches": patches,
                    "sha256": hashlib.sha256(data).hexdigest(),
                }))
            write(data)
            with self.assertRaisesRegex(ValueError, "catalog protocol"):
                package.frontend_bytes(path, "ne")
            data += b"MASQELEC_CATALOG\0catalog-systems.cfg\0.game"
            write(data)
            with self.assertRaisesRegex(ValueError, "scripting policy"):
                package.frontend_bytes(path, "ne")
            data += (b"MASQELEC_KODIELEC_MODE\0MASQELEC_VISUAL_HANDOFF\0"
                     b"MASQELEC_STARTUP_BACKGROUND\0Scripting disabled in KodiELEC mode")
            write(data)
            with self.assertRaisesRegex(ValueError, "return background policy"):
                package.frontend_bytes(path, "ne")
            data += b"R27 KODI_RETURN_BACKGROUND_ONLY"
            write(data)
            self.assertEqual(package.frontend_bytes(path, "ne"), data)
            receipt = json.loads((path / "frontend-build.json").read_text())
            receipt["patches"].pop("frontend-kodielec-scripting.patch")
            (path / "frontend-build.json").write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, "receipt"):
                package.frontend_bytes(path, "ne")
            write(data)
            with self.assertRaises(ValueError):
                package.frontend_bytes(path, "ng")
