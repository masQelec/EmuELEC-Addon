from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import subprocess
import unittest
from xml.etree import ElementTree as XML

from download_status import document, publish, refresh, storage_status
from download_storage import Volume
from package import FRONTEND_PATCHES, ES_SPANISH_EXTRA

ROOT = Path(__file__).resolve().parents[1]


def volume(uuid, readonly=False):
    return Volume(uuid, Path("/media/private"), 2, "ext4", 1000, 400, 500, readonly)


class DownloadStatus(unittest.TestCase):
    def test_exact_capacity_and_no_authority(self):
        raw = document({"internal": volume("internal"),
                        "usb": (volume("B", True), volume("A"))}, observed=123)
        root = XML.fromstring(raw)
        self.assertEqual(root.attrib, dict(version="1", observed="123", status="ok",
                                          downloads="unavailable"))
        rows = root.findall("volume")
        self.assertEqual([r.get("id") for r in rows], ["internal", "A", "B"])
        self.assertEqual([r.get("status") for r in rows],
                         ["INTERNAL_DISABLED", "CLOUD_TRANSFER_UNAVAILABLE", "READ_ONLY"])
        self.assertEqual(rows[1].get("free"), "500")
        self.assertNotIn(b"/media", raw)
        self.assertNotIn(b"secret", raw)
        self.assertNotIn(b"selectable", raw)

    def test_pilot_projection_has_durable_progress_without_credentials(self):
        job = dict(id="a"*32,game="g",usb_uuid="A",phase="RUNNING",total_bytes=100,
                   done_bytes=50,held=False,cancel_requested=False,secret="never expose",
                   path="/private",token="b"*64)
        snapshot = dict(available=True,handoff_pending=False,mode="CATALOG",jobs=(job,))
        raw = document({"internal":None,"usb":(volume("A"),)},observed=123,downloads=snapshot)
        root = XML.fromstring(raw)
        self.assertEqual(root.get("downloads"),"pilot")
        self.assertEqual(root.find("volume").get("status"), "UNKNOWN_SIZE")
        self.assertEqual(root.find("job").get("done"),"50")
        self.assertEqual(root.find("job").get("token"),"b"*64)
        self.assertNotIn(b"/private",raw)
        self.assertNotIn(b"secret",raw)
        snapshot["handoff_pending"] = True
        self.assertEqual(XML.fromstring(document(None,observed=123,downloads=snapshot)).get("downloads"),"paused")
        inventory = {"internal": None, "usb": (volume("A"),)}
        for available, pending, state, volume_state in (
                (False, False, "blocked", "CLOUD_TRANSFER_UNAVAILABLE"),
                (True, True, "paused", "CLOUD_TRANSFER_UNAVAILABLE"),
                (True, False, "pilot", "UNKNOWN_SIZE")):
            snapshot.update(available=available, handoff_pending=pending)
            root = XML.fromstring(document(inventory, observed=123, downloads=snapshot))
            self.assertEqual(root.get("downloads"), state)
            self.assertEqual(root.find("volume").get("status"), volume_state)


    def test_completion_generation_only_changes_after_publication(self):
        job = dict(id="a"*32,game="g",usb_uuid="A",phase="RUNNING",total_bytes=100,
                   done_bytes=50,held=False,cancel_requested=False)
        snapshot = dict(available=True,handoff_pending=False,mode="CATALOG",jobs=(job,))
        inventory = {"internal":None,"usb":(volume("A"),volume("B"),volume("C",True))}
        def view():
            return XML.fromstring(document(inventory,observed=123,downloads=snapshot,
                                           permitted=lambda uuid: uuid != "B"))
        root = view()
        self.assertEqual([x.get("candidate") for x in root.findall("volume")],["1","0","0"])
        before = root.get("completion")
        job["done_bytes"] = 100
        self.assertEqual(view().get("completion"),before)
        job["phase"] = "COMPLETE"
        self.assertNotEqual(view().get("completion"),before)

    def test_unknown_and_excessive_inventory(self):
        self.assertEqual(XML.fromstring(document(None, observed=0)).get("status"), "unavailable")
        with self.assertRaises(ValueError):
            document({"internal": None, "usb": tuple(volume(str(i)) for i in range(65))}, observed=3)

    def test_publish_atomic_readonly_replacement(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "storage.xml"
            publish(path, b"old")
            before = path.stat().st_ino
            publish(path, b"new")
            self.assertNotEqual(path.stat().st_ino, before)
            self.assertEqual(path.stat().st_mode & 0o777, 0o444)
            self.assertEqual(path.read_bytes(), b"new")
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_failed_inventory_replaces_previous_data(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "storage.xml"
            publish(path, document({"internal": volume("internal"), "usb": ()}, observed=1))
            class Stop:
                def is_set(self):
                    return False
                def wait(self, _):
                    return True
            def unavailable():
                raise OSError("USB removed")
            refresh(path, unavailable, Stop(), clock=lambda: 2)
            result = XML.parse(path).getroot()
            self.assertEqual(result.get("status"), "unavailable")
            self.assertEqual(result.get("observed"), "2")
            self.assertEqual(len(result), 0)

    def test_session_cleanup_and_no_wait_for_blocked_probe(self):
        entered, release = Event(), Event()
        def slow():
            entered.set()
            release.wait(5)
            return {"internal": None, "usb": (volume("A"),)}
        with TemporaryDirectory() as work:
            try:
                with storage_status(protection={}, parent=Path(work), observe=slow) as path:
                    self.assertTrue(entered.wait(2))
                    self.assertTrue(path.is_file())
                    self.assertEqual(XML.parse(path).getroot().get("status"), "unavailable")
                    self.assertEqual(path.parent.stat().st_mode & 0o777, 0o755)
                self.assertFalse(path.exists())
            finally:
                release.set()

    def test_frontend_patch_and_locale(self):
        patch = "frontend-r29-storage-view.patch"
        self.assertIn(patch, FRONTEND_PATCHES)
        source = (ROOT / "tools/src" / patch).read_text()
        self.assertIn("MASQELEC_STORAGE_VIEW", source)
        self.assertIn("R29StorageView::cloud(game)", source)
        self.assertIn("MasqelecSource", source)
        self.assertIn("now - observed > 30", source)
        self.assertIn(("STORAGE AND DOWNLOADS", "ALMACENAMIENTO Y DESCARGAS"), ES_SPANISH_EXTRA)
        supervisor = (ROOT / "addon/runtime/supervisor.py").read_text()
        self.assertIn("self.usb_service.enter_context(storage_status(", supervisor)
        self.assertIn("--property=LoadCredential=storage-view:", supervisor)
        self.assertNotIn("--setenv=MASQELEC_STORAGE_VIEW=", supervisor)

    def test_filtered_environment_uses_live_credential_path(self):
        # Exercise the actual shell block in an otherwise empty environment,
        # as seccomp-launch does, using only fixture paths. No systemd/root required.
        frontend = (ROOT / "addon/runtime/frontend.sh").read_text()
        block = frontend.split("# R29: the filtered launcher", 1)[1]
        block = block[block.index("\n") + 1:block.index('export MASQELEC_RETURN_BACKGROUND')]
        launcher = (ROOT / "tools/src/seccomp-launch.c").read_text()
        self.assertNotIn("MASQELEC_STORAGE_VIEW", launcher)
        with TemporaryDirectory() as work:
            folder = Path(work)
            pointer = folder / "credential"
            directory = folder / "masqelec-storage-view-a1_b2c3d"
            directory.mkdir()
            path = directory / "storage.xml"
            publish(path, b"initial")
            block = block.replace("/run/credentials/masqelec-retro-frontend.service/storage-view", str(pointer))
            block = block.replace("/run/masqelec-storage-view-", str(folder) + "/masqelec-storage-view-")
            block += '\nprintf "PATH=%s\\n" "${MASQELEC_STORAGE_VIEW:-}"\n'
            block += 'if [ -n "${MASQELEC_STORAGE_VIEW:-}" ]; then /bin/cat "$MASQELEC_STORAGE_VIEW"; fi\n'
            def run():
                return subprocess.check_output(["/bin/sh", "-eu", "-c", block],
                                               env={"PATH": "/usr/bin:/bin", "LC_ALL": "C",
                                                    "MASQELEC_STORAGE_VIEW": "/untrusted/path"}, text=True)
            self.assertIn("R29 STORAGE_VIEW=UNAVAILABLE\nPATH=\n", run())
            pointer.write_text(str(path) + "\n")
            self.assertIn("R29 STORAGE_VIEW=VISIBLE", run())
            self.assertTrue(run().endswith("initial"))
            publish(path, b"updated")
            self.assertTrue(run().endswith("updated"))
            for rejected in (folder / "other.xml", folder / "masqelec-storage-view-../../storage.xml",
                             folder / "masqelec-storage-view-ABCDEFGH/storage.xml"):
                pointer.write_text(str(rejected) + "\n")
                self.assertIn("R29 STORAGE_VIEW=UNAVAILABLE\nPATH=\n", run())

