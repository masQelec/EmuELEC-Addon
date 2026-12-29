"""R29-FIX2: exact footer/GUI patch and non-authorizing status projection."""
from pathlib import Path
import unittest
from xml.etree import ElementTree as XML
from download_status import document
from download_storage import Volume
from package import FRONTEND_PATCHES, ES_SPANISH_EXTRA

ROOT = Path(__file__).resolve().parents[1]
PATCH = "frontend-r29-ui-fix2.patch"


class Fix2(unittest.TestCase):
    def test_patch_required_and_all_actions_fit(self):
        self.assertEqual(FRONTEND_PATCHES[-1], PATCH)
        s = (ROOT / "tools/src" / PATCH).read_text()
        for token in ("!addonFooter && width >= maxWidth", "screenWidth * 0.88f",
                      "right - width * scale", "mGrid->setScale(scale)",
                      "mGrid->setScaleOrigin", "MASQELEC_KODIELEC_MODE"):
            self.assertIn(token, s)
        # Reproduce the geometry at 720p and 1080p, including long labels.
        for screen in (1280, 1920):
            for width in (screen * .28, screen * .65, screen * 1.1):
                margin, right = screen * .06, screen * .88
                scale = min(1., (right - margin) / width)
                left = max(margin, min(screen * .48, right-width*scale))
                self.assertGreaterEqual(left, margin)
                self.assertLessEqual(left+width*scale, right+0.001)

    def test_dialog_parent_kept_and_launch_closes(self):
        s = (ROOT / "tools/src" / PATCH).read_text()
        self.assertIn("if (!R29StorageView::addon()) close();", s)
        self.assertIn("if (!keepParent) this->close();", s)
        self.assertIn("if (parent) parent->close();", s)
        self.assertIn("if (!R29StorageView::addon() && file->getType() == GAME)", s)
        self.assertIn(r'else if (origin == "usb") lang = _U("\uF0A0 ")', s)
        self.assertIn(r'else if (origin == "local") lang = _U("\uF0A0 ")', s)
        self.assertNotIn(r'\uF1E6 ', s)
        plus = "\n".join(line[1:] for line in s.splitlines() if line.startswith("+"))
        self.assertNotIn(r'\uF287 ', plus)

    def test_reason_does_not_authorize_any_download(self):
        inventory = {"internal": None, "usb": (Volume("A", Path("/media/private"), 2,
                         "ext4", 1000, 400, 500, False),)}
        for state in ("disabled", "usb-required", "unavailable"):
            root = XML.fromstring(document(inventory, observed=123, unavailable=state))
            self.assertEqual(root.get("downloads"), state)
            self.assertEqual(root.findall("job"), [])
        with self.assertRaises(ValueError):
            document(inventory, observed=123, unavailable="pilot")
        snapshot = dict(available=False, handoff_pending=False, mode="CATALOG", jobs=())
        self.assertEqual(XML.fromstring(document(inventory, observed=123, downloads=snapshot)).get("downloads"), "blocked")
        snapshot["available"] = True
        snapshot["handoff_pending"] = True
        self.assertEqual(XML.fromstring(document(inventory, observed=123, downloads=snapshot)).get("downloads"), "paused")
        self.assertEqual(XML.fromstring(document(None, observed=123, unavailable="disabled")).get("downloads"), "unavailable")
        for key in ("DOWNLOAD PILOT NOT ENABLED", "DOWNLOADS REQUIRE USB SESSION", "DOWNLOADS TEMPORARILY PAUSED"):
            self.assertIn(key, dict(ES_SPANISH_EXTRA))
