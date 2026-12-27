"""No unverified loader digest or cross-ABI activation."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from vulkan_provider import SOURCE_COMMIT, receipt, verified_build_provider


class VulkanProvider(unittest.TestCase):
    def test_explicit_digests(self):
        driver, loader = "d" * 64, "a" * 64
        with patch("vulkan_provider.inspect", side_effect=[
                {"sha256": loader}, {"sha256": driver}]):
            self.assertEqual(receipt(Path("/fixture"), "b" * 40, driver, loader)["abi"], "aarch64")
        with patch("vulkan_provider.inspect", side_effect=[
                {"sha256": loader}, {"sha256": driver}]):
            with self.assertRaisesRegex(ValueError, "Unaccredited Vulkan loader"):
                receipt(Path("/fixture"), "b" * 40, driver, "c" * 64)
        with patch("vulkan_provider.inspect") as inspect:
            with self.assertRaises(ValueError):
                receipt(Path("/fixture"), "b" * 40, driver, "")
            inspect.assert_not_called()

    def test_build_provider_rejects_receipt_mismatch_and_wrong_commit(self):
        driver, loader = "d" * 64, "a" * 64
        libraries = [{"sha256": loader, "bytes": 64, "needed": []},
                     {"sha256": driver, "bytes": 64, "needed": ["libc.so.6"]}]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with patch("vulkan_provider.inspect", side_effect=libraries):
                expected = receipt(directory, SOURCE_COMMIT, driver, loader)
            path = directory / "receipt.json"
            path.write_text(json.dumps(expected))
            with patch("vulkan_provider.inspect", side_effect=libraries):
                self.assertEqual(verified_build_provider(directory), expected)
            expected = json.loads(path.read_text())
            expected["files"]["libvulkan.so.1"]["bytes"] = 65
            path.write_text(json.dumps(expected))
            with patch("vulkan_provider.inspect", side_effect=libraries):
                with self.assertRaisesRegex(ValueError, "receipt mismatch"):
                    verified_build_provider(directory)
            expected["commit"] = "0" * 40
            path.write_text(json.dumps(expected))
            with patch("vulkan_provider.inspect") as inspect:
                with self.assertRaisesRegex(ValueError, "source commit"):
                    verified_build_provider(directory)
                inspect.assert_not_called()
