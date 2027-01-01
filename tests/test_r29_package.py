"""Repack uses a pinned base, preserving every authenticated native engine."""
import importlib.util
import json
import os
import stat
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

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
            (base/"engines.json").chmod(0o644)
            (base/"SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in sorted(records.items())))
            pkg.pack(base,records)
            archive = folder / (r29.ROOT + "-1.0.36.zip")
            output = folder / "result"
            theme = {"bin/themes/iconic-es/theme.xml":b"<theme/>"}
            native = b"r29-enqueue r29-hold MASQELEC_R29_GENERATION DOWNLOAD PILOT NOT ENABLED masqelec-menu/ KodiELEC Gaming MASQELEC_RETRO_MUSIC masqelec.backgroundSong"
            sources = [("addon.xml",b'<addon version="1.0.57"/>',0o644),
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
            with ZipFile(output/(r29.ROOT+"-1.0.57.zip")) as result:
                self.assertIsNone(result.testzip())
                self.assertEqual(result.read(r29.ROOT+"/runtime/play_history.py"), b"history")
                self.assertEqual(result.read(r29.ROOT+"/bin/resources/masqelec-menu/circle.svg"), b"<svg/>")

    def test_r33_panels_and_real_preload_counts(self):
        import zlib
        from arcade_progress import panel_frame, dimensions
        from native_i18n import ASSET_LANGUAGES
        panels = dict(r29.squashfs_panels())
        self.assertEqual(len(panels), 8 * len(ASSET_LANGUAGES))
        for name, data in panels.items():
            raw = zlib.decompress(data) if name.endswith(".z") else data
            width,height = (1280,720) if "1280x720" in name else (1920,1080)
            w,h = dimensions(width,height)
            self.assertEqual(len(raw), w*h*4)
        w,h = dimensions(1280,720)
        base=panels["resources/arcade-SQUASHFS_PREPARING-1280x720.bgra"]
        raw=dict(phase="PRELOADING",bytes_verified=8*1024**2,bytes_required=16*1024**2,
                 bytes_total=64*1024**2,background_rate=0)
        frame=panel_frame(base,w,h,raw)
        self.assertEqual(len(frame),len(base))
        self.assertNotEqual(frame,base)
        y=h*7//10
        x=(w-w*4//5)//2
        self.assertEqual(frame[(y*w+x)*4:(y*w+x)*4+4],b"\x75\xc9\x29\xff")
        self.assertEqual(frame[(y*w+x+w*3//5)*4:(y*w+x+w*3//5)*4+4],b"\x45\x45\x45\xff")

    def test_native_launcher_overlay_only_changes_launcher_and_receipt(self):
        import struct
        from native_runtime import LAUNCHER, RECEIPT, ENGINE
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            records = {}
            pkg.install_data(folder,records,LAUNCHER,b"old launcher")
            pkg.install_data(folder,records,ENGINE,b"preserved engine")
            receipt = {"schema":"emuelec-native-runtime/2","platform":"ng",
                       "files":dict(records)}
            pkg.install_data(folder,records,RECEIPT,json.dumps(receipt).encode())
            registry = {"sha256":dict(records)}
            before = dict(records)
            launcher = folder/"new"
            data = bytearray(120)
            data[:7] = b"\x7fELF\x02\x01\x01"
            struct.pack_into("<HH",data,16,2,183)
            struct.pack_into("<Q",data,32,64)
            struct.pack_into("<HH",data,54,56,1)
            struct.pack_into("<I",data,64,1)
            data.extend(b"R26_N23_NATIVE_ATTACH_V1 R26_N23_INTERNAL_STATE_V1 R33_NATIVE_SQUASHFS_V1")
            launcher.write_bytes(data)
            with self.assertRaises(ValueError):
                r29.replace_native_launcher(folder,records,registry,"ne",launcher,pkg.sha(launcher))
            with self.assertRaisesRegex(ValueError, "NATIVE_ENGINE_PROVENANCE_MISMATCH"):
                r29.replace_native_launcher(folder,records,registry,"ng",launcher,pkg.sha(launcher))
            self.assertEqual(records, before)
            with patch("native_registry.R26_PACKAGED_SHA256", before[ENGINE]):
                with self.assertRaises(ValueError):
                    r29.replace_native_launcher(folder,records,registry,"ng",launcher,"0"*64)
                with self.assertRaisesRegex(ValueError, "SquashFS data gates"):
                    r29.replace_native_launcher(folder,records,registry,"ng",launcher,pkg.sha(launcher))
                launcher.write_bytes(data + b"SQUASHFS_R01_LOCAL_DATA_V1")
                changed = r29.replace_native_launcher(folder,records,registry,"ng",launcher,pkg.sha(launcher))
            self.assertEqual(changed,{LAUNCHER,RECEIPT})
            self.assertEqual(records[ENGINE],before[ENGINE])
            self.assertEqual((folder/ENGINE).read_bytes(),b"preserved engine")
            self.assertEqual(registry["sha256"],records)
            self.assertEqual(json.loads((folder/RECEIPT).read_bytes())["files"][LAUNCHER],records[LAUNCHER])

    def test_rejects_unknown_base_before_output(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            base = folder/"wrong.zip"
            base.write_bytes(b"not known")
            with self.assertRaisesRegex(ValueError,"Base ZIP"):
                r29.repackage(base,folder/"result","ng",folder,folder,folder)
            self.assertFalse((folder/"result").exists())

    def test_generated_manifest_mode_ignores_umask(self):
        for mask in (0o002, 0o022, 0o077):
            with self.subTest(mask=oct(mask)), tempfile.TemporaryDirectory() as work:
                folder = Path(work)
                base = folder / r29.ROOT
                base.mkdir()
                old_mask = os.umask(mask)
                try:
                    records = {}
                    pkg.install_data(base, records, "addon.xml", b'<addon version="1.0.36"/>')
                    (base/"addon.xml").chmod(0o644)
                    (base/"SHA256SUMS").write_text("".join(f"{h}  {n}\n" for n,h in sorted(records.items())))
                    pkg.pack(base, records)
                finally:
                    os.umask(old_mask)
                with ZipFile(folder/(r29.ROOT+"-1.0.36.zip")) as archive:
                    info = archive.getinfo(r29.ROOT+"/SHA256SUMS")
                    self.assertTrue(stat.S_ISREG(info.external_attr >> 16))
                    self.assertEqual(stat.S_IMODE(info.external_attr >> 16), 0o644)

    def test_input_manifest_mode_remains_strict(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            base = folder/"unsafe.zip"
            info = ZipInfo(r29.ROOT+"/SHA256SUMS")
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o664) << 16
            with ZipFile(base, "w") as archive:
                archive.writestr(info, b"")
            native = b"r29-enqueue r29-hold MASQELEC_R29_GENERATION DOWNLOAD PILOT NOT ENABLED masqelec-menu/ KodiELEC Gaming MASQELEC_RETRO_MUSIC masqelec.backgroundSong"
            with patch.dict(r29.BASES, ng=("1.0.36", pkg.sha(base))), \
                 patch.object(pkg,"frontend_bytes",return_value=native), \
                 patch.object(pkg,"frontend_locales",return_value={pkg.ES_MESSAGES:b"not target"}), \
                 patch.object(r29.iconic_theme_final,"addon_assets",return_value={}):
                with self.assertRaisesRegex(ValueError, "Unexpected base ZIP member"):
                    r29.repackage(base, folder/"result", "ng", folder, folder, folder)
