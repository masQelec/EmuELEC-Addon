"""Directed tests for the physical Amlogic viewport and bounded writes."""

from array import array
import os
from pathlib import Path
import stat
from tempfile import TemporaryFile
import unittest
from unittest.mock import Mock, patch

from splash_handoff import BGRA, Fixed, GET_FIXED, GET_VARIABLE, UNBLANK, show, viewport, write_frame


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

    def test_return_frame_enables_the_osd_only_after_writing(self):
        layout = (1280, 720, 0, 5120)
        variable = array("I", [1280, 720, 1280, 720, 0, 0, 32, 0] + BGRA + [0] * 20)
        fixed = Fixed(id=b"OSD FB", smem_len=1280 * 720 * 4, line_length=5120, visual=2)
        operations = []

        def ioctl(_fd, operation, field):
            if operation == GET_VARIABLE:
                field[:] = variable
            elif operation == GET_FIXED:
                field[:] = bytes(fixed)
            else:
                operations.append((operation, field))

        image = b"example"
        with patch("splash_handoff.os.open", return_value=42), \
                patch("splash_handoff.os.fstat", return_value=Mock(
                    st_mode=stat.S_IFCHR, st_rdev=os.makedev(29, 0))), \
                patch("splash_handoff.os.close") as close, \
                patch("splash_handoff.fcntl.ioctl", side_effect=ioctl), \
                patch("splash_handoff.write_frame", side_effect=lambda *args: operations.append(args)), \
                patch.object(Path, "open") as opener:
            opener.return_value.__enter__.return_value.read.return_value = image
            self.assertTrue(show(Path("/assets"), returning=True))
            opener.assert_called_once_with("rb")
            self.assertEqual(operations, [(42, image, layout), (UNBLANK, 0)])
            close.assert_called_once_with(42)

    def test_handoff_populates_both_verified_pages_before_unblank(self):
        w, h = 1280, 720
        stride = w * 4
        variable = array("I", [w, h, w, h * 2, 0, h, 32, 0] + BGRA + [0] * 20)
        fixed = Fixed(id=b"OSD FB", smem_len=stride * h * 2, line_length=stride, visual=2)
        operations = []

        def ioctl(_fd, operation, field):
            if operation == GET_VARIABLE:
                field[:] = variable
            elif operation == GET_FIXED:
                field[:] = bytes(fixed)
            else:
                operations.append((operation, field))

        image = b"example"
        with patch("splash_handoff.os.open", return_value=42), \
                patch("splash_handoff.os.fstat", return_value=Mock(
                    st_mode=stat.S_IFCHR, st_rdev=os.makedev(29, 0))), \
                patch("splash_handoff.os.close"), \
                patch("splash_handoff.fcntl.ioctl", side_effect=ioctl), \
                patch("splash_handoff.write_frame", side_effect=lambda *args: operations.append(args)), \
                patch("splash_handoff.splash_image", return_value=image):
            self.assertTrue(show(Path("/assets"), language=None))
            self.assertEqual(operations, [(42, image, (w, h, 0, stride)),
                                          (42, image, (w, h, stride * h, stride)),
                                          (UNBLANK, 0)])
            # Nonstandard triple-buffer layouts are not inferred.
            variable[3] = 3 * h
            operations.clear()
            self.assertTrue(show(Path("/assets"), language=None))
            self.assertEqual(operations, [(42, image, (w, h, stride * h, stride)), (UNBLANK, 0)])
