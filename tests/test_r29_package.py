"""Repack uses a pinned base, preserving every authenticated native engine."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import package as pkg

spec = importlib.util.spec_from_file_location("r29_pack", Path(__file__).resolve().parents[1] / "tools/repackage-r29.py")
r29 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r29)


class R29Package(unittest.TestCase):
    def test_pinned_base_and_exact_theme(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            base = folder / r29.ROOT
            base.mkdir()
            records = {}
            original = {
                "addon.xml": b'<addon version="1.0.36"/>',
                "platform.txt": b"Amlogic-ng.arm\n",
                "bin/emulationstation": b"old",
                "bin/retroarch": b"engine",
                "bin/themes/iconic-es/stale.xml": b"<theme/>",
                pkg.ES_MESSAGES: b"libc locale",
            }
            for name,data in original.items():
                pkg.install_data(base,records,name,data)
                (base/name).chmod(0o755 if name in {"bin/emulationstation","bin/retroarch"} else 0o644)
            registry = {"sha256":{"bin/retroarch":records["bin/retroarch"],
                                  "bin/emulationstation":records["bin/emulationstation"]}}
            pkg.install_data(base,records,"engines.json",json.dumps(registry).encode())
            (base/"SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in sorted(records.items())))
            pkg.pack(base,records)
            archive = folder / (r29.ROOT + "-1.0.36.zip")
            output = folder / "result"
            theme = {"bin/themes/iconic-es/theme.xml":b"<theme/>"}
            native = b"r29-enqueue r29-hold MASQELEC_R29_GENERATION DOWNLOAD PILOT NOT ENABLED masqelec-menu/ KodiELEC Gaming"
            sources = [("addon.xml",b'<addon version="1.0.44"/>',0o644),
                       ("runtime/download_runtime.py",b"fixture",0o644),
                       ("runtime/play_history.py",b"history",0o644),
                       ("bin/resources/masqelec-menu/circle.svg",b"<svg/>",0o644)]
            with patch.dict(r29.BASES,ng=("1.0.36",pkg.sha(archive))), \
                 patch.object(pkg,"frontend_bytes",return_value=native), \
                 patch.object(pkg,"frontend_locales",return_value={pkg.ES_MESSAGES:b"not target",pkg.ES_MO:b"es"}), \
                 patch.object(r29.iconic_theme_final,"addon_assets",return_value=theme), \
                 patch.object(r29,"source_files",return_value=sources):
                r29.repackage(archive,output,"ng",folder,folder,folder)
            out = output/r29.ROOT
            self.assertEqual((out/"bin/retroarch").read_bytes(),original["bin/retroarch"])
            self.assertEqual((out/pkg.ES_MESSAGES).read_bytes(),original[pkg.ES_MESSAGES])
            self.assertFalse((out/"bin/themes/iconic-es/stale.xml").exists())
            self.assertEqual((out/"bin/themes/iconic-es/theme.xml").read_bytes(),theme["bin/themes/iconic-es/theme.xml"])
            with ZipFile(output/(r29.ROOT+"-1.0.44.zip")) as result:
                self.assertIsNone(result.testzip())
                self.assertEqual(result.read(r29.ROOT+"/runtime/play_history.py"), b"history")
                self.assertEqual(result.read(r29.ROOT+"/bin/resources/masqelec-menu/circle.svg"), b"<svg/>")

    def test_rejects_unknown_base_before_output(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            base = folder/"wrong.zip"
            base.write_bytes(b"not known")
            with self.assertRaisesRegex(ValueError,"Base ZIP"):
                r29.repackage(base,folder/"result","ng",folder,folder,folder)
            self.assertFalse((folder/"result").exists())
