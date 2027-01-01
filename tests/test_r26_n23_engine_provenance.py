"""FIX3: separate content identity, pinned archive proof and Cloud admission."""
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import native_registry as reg
import native_runtime as rt
import native_session as ns

spec = importlib.util.spec_from_file_location("engine_audit", Path(__file__).resolve().parents[1] / "tools/audit-native-engine.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

TARGET = "Amlogic-ng.arm"
OBSERVED = "c596953b7bf64caf2ca7e12edd38e670ea2107d9507b7f8cae524db91fe60ad2"


class Provenance(unittest.TestCase):
    def test_exact_release_identities_and_scope(self):
        original = reg.GAMES[reg.GALAXY_ID].variants["aarch64"].sha256
        self.assertEqual(original, "50d70cc8d3a9588b24475bb102485960160b1712bffa28131f8e4d90760394bf")
        for digest, release in ((original, "ORIGINAL"), (reg.R25_PACKAGED_SHA256, "R25"), (OBSERVED, "R26_PAUSE")):
            self.assertEqual(reg.cloud_engine_release(reg.GALAXY_ID, TARGET, "aarch64", digest), release)
            for game, target, abi in (("other", TARGET, "aarch64"), (reg.GALAXY_ID, "Amlogic-ne.aarch64", "aarch64"), (reg.GALAXY_ID, TARGET, "armhf")):
                self.assertIsNone(reg.cloud_engine_release(game, target, abi, digest))
        self.assertIsNone(reg.cloud_engine_release(reg.GALAXY_ID, TARGET, "aarch64", "a"*64))

    def test_actual_discovery_uses_manifest_after_bundle_and_launcher(self):
        # The trusted tree/ELF authentication is tested separately; use real
        # directory descriptors and actual discovery/marker/manifest code.
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / rt.LAUNCHER).parent.mkdir()
            (root / rt.LAUNCHER).write_bytes(b"R26_N23_NATIVE_ATTACH_V1 R26_N23_INTERNAL_STATE_V1")
            snap = {root / rt.ENGINE: object()}
            tree = Mock(root=root)
            @contextmanager
            def opened():
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    yield fd, snap
                finally:
                    os.close(fd)
            tree.open.side_effect = opened
            selection = SimpleNamespace(port_id=reg.GALAXY_ID, variant="RMGE01-r0-s1", transport="native-tree/1")
            for digest in (OBSERVED, "a"*64):
                (root / "SHA256SUMS").write_text(f"{digest}  {rt.ENGINE}\n")
                with patch.object(ns, "bundle", return_value=(tree, snap)) as bundle, patch("builtins.print") as log:
                    if digest == OBSERVED:
                        result = ns.CloudNativeSession.discover_candidate(root, Mock(), Mock(), selection, admission_guard=lambda: True, enabled=True)
                        self.assertTrue(result.enabled)
                        log.assert_any_call(f"R26 NATIVE_ENGINE=PASS release=R26_PAUSE sha256={digest}", flush=True)
                    else:
                        with self.assertRaises(ns.NativeCloudEngineDenied) as cm:
                            ns.CloudNativeSession.discover_candidate(root, Mock(), Mock(), selection, admission_guard=lambda: True, enabled=True)
                        self.assertEqual(cm.exception.digest, digest)
                        self.assertEqual(cm.exception.code, "NATIVE_ENGINE_NOT_ACCREDITED")
                    bundle.assert_called_once_with(root, restore_modes=True)
            (root / rt.LAUNCHER).write_bytes(b"old")
            (root / "SHA256SUMS").write_text(f"{OBSERVED}  {rt.ENGINE}\n")
            with patch.object(ns, "bundle", return_value=(tree, snap)), self.assertRaisesRegex(PermissionError, "attach launcher"):
                ns.CloudNativeSession.discover_candidate(root, Mock(), Mock(), selection, admission_guard=lambda: True, enabled=True)

    def test_archive_must_match_independent_pin_and_receipt_and_expected_engine(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "base.zip"
            elf = bytearray(64)
            elf[:7] = b"\x7fELF\x02\x01\x01"
            elf[18:20] = b"\xb7\x00"
            data = {n: b"fixture" for n in rt.PACKAGE_FILES}
            data[rt.ENGINE] = bytes(elf)
            hashes = {n: hashlib.sha256(v).hexdigest() for n,v in data.items()}
            data[rt.RECEIPT] = json.dumps(dict(schema="emuelec-native-runtime/2", platform="ng", files=hashes)).encode()
            data["addon.xml"] = b'<addon version="1.0.36"/>'
            data["platform.txt"] = TARGET.encode()
            data["SHA256SUMS"] = "".join(f"{hashlib.sha256(v).hexdigest()}  {n}\n" for n,v in data.items()).encode()
            with ZipFile(path, "w") as archive:
                for n,v in data.items():
                    archive.writestr(audit.ROOT+n, v)
            with self.assertRaisesRegex(ValueError, "Unaccredited historical"):
                audit.audit(path, "1.0.36")
            with patch.dict(audit.ARCHIVES, {"1.0.36": hashlib.sha256(path.read_bytes()).hexdigest()}):
                with self.assertRaisesRegex(ValueError, "PROVENANCE_MISMATCH"):
                    audit.audit(path, "1.0.36")
                with patch.object(audit, "R26_PACKAGED_SHA256", hashes[rt.ENGINE]):
                    self.assertEqual(audit.audit(path, "1.0.36"), hashes[rt.ENGINE])
