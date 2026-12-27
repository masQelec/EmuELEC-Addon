"""No unverified loader digest or cross-ABI activation."""
from pathlib import Path
import unittest
from unittest.mock import patch
from vulkan_provider import receipt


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
