"""R29-FIX7 UI contract. Physical rendering remains a separate gate."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from xml.etree import ElementTree as XML

from package import ES_SPANISH_EXTRA, FRONTEND_PATCHES

ROOT = Path(__file__).resolve().parents[1]
PATCH = "frontend-r29-premium-layout.patch"


class PremiumLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patch = (ROOT / "tools/src" / PATCH).read_text()
        cls.added = "\n".join(line[1:] for line in cls.patch.splitlines()
                              if line.startswith("+") and not line.startswith("+++"))

    def test_patch_order_and_brand(self):
        self.assertEqual(FRONTEND_PATCHES[-6:-2], ("frontend-r29-premium.patch", PATCH,
                                               "frontend-r26-n23-native-hold.patch", "frontend-r26-n23-live-origin.patch"))
        self.assertIn('label = "KodiELEC Gaming"', self.added)
        self.assertNotIn("MenuComponent::addMenuIcon(mWindow, row, iconName, name)", self.patch)

    def test_headers_are_not_actions_and_regular_rows_are_undecorated(self):
        self.assertIn("row.selectable = false", self.added)
        self.assertIn("row.group = true", self.added)
        self.assertIn("PremiumMenu::headingFont()", self.added)
        self.assertIn("PremiumMenu::headingIcon(label)", self.added)
        self.assertIn("mList->addRow(row, setCursorHere, true, userData)", self.added)
        self.assertNotIn("decorated.elements.insert", self.added)

    def test_origin_aliases_and_font_rebuild(self):
        self.assertIn("0xF8E0 ? 0xF0C2 : 0xF0A0", self.added)
        self.assertIn("pGlyph->advance.x() = slot", self.added)
        self.assertIn("originGlyph(it->first)", self.added)
        self.assertIn("if (std::getenv(\"MASQELEC_KODIELEC_MODE\")) return false;", self.added)

    def test_storage_headers_no_action_or_internal_identifier(self):
        self.assertIn('addGroup(_("DOWNLOADS")', self.added)
        self.assertIn('info(_("NO ACTIVE DOWNLOADS"))', self.added)
        self.assertNotIn("mExpanded", self.added)
        self.assertNotIn("r29-enqueue", self.added)
        self.assertNotIn("r29-cancel", self.added)
        self.assertNotIn("r29-hold", self.added)
        self.assertIn("getMenu().setCursorToButtons()", self.added)

    def test_read_only_information_no_tvheadend_or_unverified_availability(self):
        self.assertNotIn("Tvheadend", self.added)
        self.assertIn('value("GamingCloud", _("NOT VERIFIED"))', self.added)
        self.assertIn("R29StorageView::readSnapshot(storage)", self.added)
        self.assertIn('addon.child("addon").attribute("version")', self.added)
        self.assertNotIn("getShOutput", self.added)
        self.assertNotIn("systemctl", self.added)

    def test_new_roles_use_existing_assets_and_spanish(self):
        assets = ROOT / "addon/bin/resources/masqelec-menu"
        roles = set(re.findall(r'\{"[^"]+","([a-z-]+)"\}', self.added))
        roles.update(re.findall(r'PremiumMenu::path\("([a-z-]+)"\)', self.added))
        self.assertTrue(roles)
        for role in roles:
            node = XML.parse(assets / (role + ".svg")).getroot()
            self.assertEqual(node.get("fill"), "none")
        self.assertIn(("NOT VERIFIED", "NO VERIFICADO"), ES_SPANISH_EXTRA)
        self.assertIn(("DEVICE INFORMATION", "INFORMACIÓN DEL DISPOSITIVO"), ES_SPANISH_EXTRA)

    @unittest.skipUnless(shutil.which("g++"), "host C++ compiler unavailable")
    def test_native_origin_mapping(self):
        # Compile and execute the actual new mapping function, not a Python copy.
        start = self.added.index("static unsigned int originGlyph")
        end = self.added.index("\n}", start) + 2
        code = "#include <cstdlib>\n#include <cassert>\n" + self.added[start:end] + """
int main() {
    unsetenv("MASQELEC_KODIELEC_MODE");
    assert(originGlyph(0xF8E0) == 0xF8E0);
    setenv("MASQELEC_KODIELEC_MODE", "1", 1);
    assert(originGlyph(0xF8E0) == 0xF0C2);
    assert(originGlyph(0xF8E1) == 0xF0A0);
    assert(originGlyph(0xF0C2) == 0xF0C2);
    assert(originGlyph('A') == 'A');
}
"""
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "probe.cpp"
            output = Path(work) / "probe"
            source.write_text(code)
            subprocess.run(["g++", "-std=c++14", "-Wall", "-Wextra", "-Werror",
                            str(source), "-o", str(output)], check=True)
            subprocess.run([str(output)], check=True)
