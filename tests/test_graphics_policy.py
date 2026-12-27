import unittest
from graphics_policy import resolve


class GraphicsPolicy(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(resolve("gles", "vulkan", "gles",
                                 available=("gles", "vulkan")), ("gles", "explicit"))
        self.assertEqual(resolve("gles", "vulkan",
                                 available=("gles", "vulkan")), ("vulkan", "explicit"))

    def test_auto_and_inheritance(self):
        self.assertEqual(resolve("vulkan", game_mode="auto"), ("gles", "automatic"))
        self.assertEqual(resolve(available=("vulkan",)), ("vulkan", "automatic"))

    def test_unavailable_explicit(self):
        with self.assertRaisesRegex(ValueError, "no disponible"):
            resolve("vulkan")
        with self.assertRaises(ValueError):
            resolve(available=())
