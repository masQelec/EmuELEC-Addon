"""Directed tests for the physical Amlogic viewport and bounded writes."""

from array import array
from tempfile import TemporaryFile
import unittest

from r23.splash_handoff import BGRA, Fixed, viewport, write_frame


class SplashHandoff(unittest.TestCase):
    def test_selects_the_visible_page_without_panning(self):
        variable = array("I", [1920, 1080, 1920, 2160, 0, 1080, 32, 0] + BGRA + [0] * 20)
        fixed = Fixed(smem_len=1920 * 2160 * 4, line_length=1920 * 4, visual=2)
        self.assertEqual(viewport(variable, fixed), (1920, 1080, 1920 * 1080 * 4, 1920 * 4))
        fixed.smem_len -= 1
        self.assertIsNone(viewport(variable, fixed))
        fixed.smem_len += 1
        variable[8] = 0
        self.assertIsNone(viewport(variable, fixed))

    def test_does_not_overwrite_framebuffer_padding(self):
        with TemporaryFile() as output:
            output.write(b"z" * 48)
            output.flush()
            write_frame(output.fileno(), b"A" * 8 + b"B" * 8, (2, 2, 4, 16))
            output.seek(0)
            self.assertEqual(output.read(), b"z" * 4 + b"A" * 8 + b"z" * 8 + b"B" * 8 + b"z" * 20)
            with self.assertRaises(ValueError):
                write_frame(output.fileno(), b"", (2, 2, 4, 16))
