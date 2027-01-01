"""R29-FIX6 presentation/queue contract; target rendering is a separate gate."""
import hashlib
from pathlib import Path
import re
import unittest
from xml.etree import ElementTree as XML

from download_status import completion_generation, document
from download_storage import Volume
from package import ES_SPANISH_EXTRA, FRONTEND_PATCHES

ROOT = Path(__file__).resolve().parents[1]
PATCH = "frontend-r29-premium.patch"

def task(letter, phase, *, game=None, usb="A"):
    return dict(id=letter*32, game=game or letter, library="lib", revision="a"*64,
                usb_uuid=usb, phase=phase, total_bytes=100, done_bytes=50,
                held=False, cancel_requested=phase=="CANCELLING")

class Premium(unittest.TestCase):
    def test_only_active_and_failed_visible_terminal_history_preserved(self):
        jobs = (task("a","COMPLETE"), task("b","CANCELLED"),
                task("c","CANCELLING"), task("d","FAILED"), task("e","PAUSED"),
                task("f","RUNNING"), task("1","QUEUED"))
        state = dict(available=True,handoff_pending=False,mode="CATALOG",jobs=jobs)
        inventory = {"internal":None,"usb":(Volume("A",Path("/media/usb"),1,"ext4",1000,1,999,False),)}
        view = XML.fromstring(document(inventory,observed=1,downloads=state))
        self.assertEqual([x.get("phase") for x in view.findall("job")],
                         ["CANCELLING","FAILED","PAUSED","RUNNING","QUEUED"])
        self.assertEqual(view.get("completion"),hashlib.sha256(("a"*32).encode()).hexdigest())
        self.assertEqual(len(state["jobs"]),7)
        before = completion_generation(state)
        jobs[2]["phase"] = "CANCELLED"
        view = XML.fromstring(document(inventory,observed=2,downloads=state))
        self.assertNotIn("c"*32,[x.get("id") for x in view.findall("job")])
        self.assertEqual(view.get("completion"),before)
        jobs[5]["phase"] = "COMPLETE"
        view = XML.fromstring(document(inventory,observed=3,downloads=state))
        self.assertNotIn("f"*32,[x.get("id") for x in view.findall("job")])
        self.assertNotEqual(view.get("completion"),before)

    def test_terminal_rows_do_not_reappear_on_reenqueue(self):
        jobs=(task("a","FAILED",game="g"),task("b","CANCELLED",game="g"),
              task("c","QUEUED",game="g"),task("d","COMPLETE",game="g",usb="B"))
        state=dict(available=True,handoff_pending=False,mode="CATALOG",jobs=jobs)
        view=XML.fromstring(document({"internal":None,"usb":()},observed=1,downloads=state))
        self.assertEqual([x.get("id") for x in view.findall("job")],["c"*32])

    def test_menu_icon_parameter_does_not_collide_with_legacy_glyph_label(self):
        # The pinned upstream implementation declares a local std::string label
        # for legacy glyphs. The new parameter must be distinct in both the
        # implementation and header, and the premium lookup must consume it.
        patch = (ROOT / "tools/src" / PATCH).read_text()
        additions = "\n".join(line[1:] for line in patch.splitlines()
                              if line.startswith("+"))
        signatures = re.findall(r"addMenuIcon\(Window\* window, ComponentListRow& row, "
                                r"const std::string& iconName, const std::string& (\w+)",
                                additions)
        self.assertEqual(signatures, ["menuLabel", "menuLabel"])
        self.assertIn("PremiumMenu::iconFor(iconName, menuLabel)", additions)
        self.assertNotIn("PremiumMenu::iconFor(iconName, label)", additions)

    def test_premium_assets_and_labels(self):
        self.assertEqual(FRONTEND_PATCHES[-5],PATCH)
        patch=(ROOT/"tools/src"/PATCH).read_text()
        additions="\n".join(line[1:] for line in patch.splitlines() if line.startswith("+"))
        assets=ROOT/"addon/bin/resources/masqelec-menu"
        paths=sorted(assets.glob("*.svg"))
        self.assertGreaterEqual(len(paths),40)
        for file in paths:
            node=XML.parse(file).getroot()
            self.assertEqual(node.get("viewBox"),"0 0 24 24")
            self.assertEqual(node.get("fill"),"none")
            self.assertEqual(node.get("stroke"),"#fff")
            self.assertFalse(any("href" in a for element in node.iter() for a in element.attrib))
        circle=XML.parse(assets/"circle.svg").getroot()
        self.assertEqual(len(circle),1)
        self.assertTrue(circle[0].tag.endswith("circle"))
        header=additions.split("namespace PremiumMenu",1)[1]
        roles=set(re.findall(r'\{"[^"]+",\s*"([a-z-]+)"\}',header))
        roles.update(re.findall(r'PremiumMenu::path\("([a-z-]+)"\)',additions))
        self.assertTrue(roles)
        self.assertEqual(roles-{p.stem for p in paths},set())
        self.assertIn("PremiumMenu::gap()",additions)
        self.assertIn("visibleJob(job)",additions)
        self.assertNotIn("id.substr",additions)
        manager=additions.split("++ b/es-app/src/guis/R29StorageView.h",1)[1].split("++ b/es-core/",1)[0]
        self.assertNotIn('addEntry(_("REFRESH USB LIBRARY")',manager)
        self.assertIn("Diagnostic fallback",additions)
        self.assertIn(("NO ACTIVE DOWNLOADS","NO HAY DESCARGAS ACTIVAS"),ES_SPANISH_EXTRA)
        self.assertIn('if (PremiumMenu::enabled() && it->first == BUTTON_BACK)',additions)
        self.assertNotIn("r29-enqueue",additions)
        self.assertNotIn("r29-hold",additions)
        self.assertNotIn("r29-cancel",additions)
