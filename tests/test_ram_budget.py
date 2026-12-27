from types import SimpleNamespace
import unittest

from ram_budget import require_space


class RamBudget(unittest.TestCase):
    def test_exact_floor(self):
        self.assertEqual(require_space("/run", 4096, statvfs=lambda _: SimpleNamespace(
            f_bavail=1, f_frsize=4096, f_files=10, f_favail=1)), 4096)

    def test_full_bytes_or_inodes(self):
        for blocks, inodes in ((0, 1), (10, 0)):
            with self.assertRaisesRegex(ValueError, "Espacio temporal insuficiente"):
                require_space("/run", 4096, statvfs=lambda _: SimpleNamespace(
                    f_bavail=blocks, f_frsize=4096, f_files=10, f_favail=inodes))
