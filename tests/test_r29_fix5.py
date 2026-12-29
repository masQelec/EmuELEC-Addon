"""R29 FIX5: exact local identity, title, external-only status and scraper."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from xml.etree import ElementTree as XML

from dispatcher import key_for, projection
from download_catalog import prefer_local
from download_status import document
from download_storage import Volume
from library import Entry
from scraper_service import games_for

class Fix5(unittest.TestCase):
    def test_exact_identity_title_and_projection(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            cloud = Entry("lib:nes:game", "nes", "Jetman", "cloud", root/"game.cloud", "LOCAL", True, (("desc","Editorial"),))
            usb = Entry("usb-A:nes/gc-file/Jetman (ESP).nes", "nes", "Jetman (ESP)", "usb-A", root/"Jetman (ESP).nes", "LOCAL", True)
            other = Entry("usb-B:gba/other.gba", "gba", "Other", "usb-B", root/"other.gba", "LOCAL", True)
            rows = (cloud,usb,other)
            self.assertEqual(prefer_local(rows, [], key_for),rows)
            result = prefer_local(rows, [[key_for(cloud),key_for(usb)]], key_for)
            self.assertEqual({r.key for r in result},{usb.key, other.key})
            self.assertEqual(result[0].title,"Jetman")
            self.assertEqual(dict(result[0].metadata)["desc"],"Editorial")
            run,home = root/"run",root/"home"
            run.mkdir();home.mkdir(mode=0o700)
            projection(rows,run,home)
            untouched = run/"catalog/gba/gamelist.xml"
            before = untouched.stat().st_ino
            projection(result,run,home)
            self.assertEqual(untouched.stat().st_ino,before)
            self.assertFalse((run/"catalog/nes"/(key_for(cloud)+".game")).exists())
            self.assertEqual(XML.parse(run/"catalog/nes/gamelist.xml").findtext("game/name"),"Jetman")

    def test_portable_editorial_title_writes_only_verified_game(self):
        from unittest.mock import patch
        from storage import Source
        from download_catalog import persist_titles
        with TemporaryDirectory() as work:
            root = Path(work)
            roms = root/"roms"; nes = roms/"nes"; nes.mkdir(parents=True)
            file = nes/"Jetman (ESP).nes"; file.write_bytes(b"fixture")
            other = nes/"Other.nes"; other.write_bytes(b"other")
            old = b'<gameList><game><path>./Other.nes</path><name>Other custom</name></game></gameList>'
            (nes/"gamelist.xml").write_bytes(old)
            local = Entry("usb-A:nes/Jetman (ESP).nes","nes","Jetman (ESP)","usb-A",file,"LOCAL",True)
            cloud = Entry("lib:nes:jetman","nes","Jetman","cloud",root/"cloud.cloud","LOCAL",True)
            source = Source("usb-A",roms,False,None,root)
            with patch("usb_persistence.Personal") as broker:
                persist_titles((local,cloud),[[key_for(cloud),key_for(local)]],(source,),{},key_for)
                payload, previous = broker.return_value.gamelist.call_args.args
                entries = {row.findtext("path"):row.findtext("name") for row in XML.fromstring(payload)}
                self.assertEqual(entries,{"./Other.nes":"Other custom","./Jetman (ESP).nes":"Jetman"})
                import hashlib
                self.assertEqual(previous,hashlib.sha256(old).hexdigest())
                broker.return_value.gamelist.reset_mock()
                persist_titles((local,cloud),[],(source,),{},key_for)
                broker.return_value.gamelist.assert_not_called()

    def test_scraper_only_manual_writable_usb(self):
        from dataclasses import replace
        p = Path("/media/test/roms/nes/test.nes")
        usb = Entry("usb-A:nes/test.nes","nes","test","usb-A",p,"LOCAL",True)
        rows = [usb, replace(usb,key="managed",path=p.parent/("gc-"+"a"*64)/p.name),
                replace(usb,key="cloud",source="cloud"),replace(usb,key="local",source="local"),
                replace(usb,key="readonly",readonly=True)]
        self.assertEqual(set(games_for(rows,key_for)),{key_for(usb)})

    def test_single_live_row_external_only_and_completion_generation(self):
        v = Volume("A",Path("/media/test"),1,"ext4",1000,1,999,False)
        internal = Volume("internal",Path("/storage"),1,"ext4",1000,1,999,False)
        job = dict(id="a"*32,game="g",library="lib",revision="a"*64,usb_uuid="A",
                   phase="COMPLETE",total_bytes=100,done_bytes=100,held=False,cancel_requested=False)
        active = dict(job,id="b"*32,phase="RUNNING",done_bytes=50)
        snapshot = dict(available=True,handoff_pending=False,mode="CATALOG",jobs=(job,active))
        view = XML.fromstring(document({"internal":internal,"usb":(v,)},observed=1,downloads=snapshot))
        self.assertEqual([x.get("id") for x in view.findall("volume")],["A"])
        self.assertEqual([x.get("id") for x in view.findall("job")],["b"*32])
        self.assertEqual(view.find("job").get("done"),"50")
