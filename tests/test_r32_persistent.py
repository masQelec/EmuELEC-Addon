"""Persistent presentation is independent of launch authority and runtime lifetime."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import persistent_library as library
from navigation_cache import Cache
from cloud_navigation import Navigation
from gaming_mixed import canonical
from native_cloud_catalog import LIBRARY


def response(revision=17):
    index = dict(schema="gaming-navigation/1", library=LIBRARY, games={})
    raw = canonical(index)
    return dict(version=index["schema"], result="OK", storage="UNVERIFIED",
                view=dict(index=index, manifest=dict(schema=index["schema"],
                library=LIBRARY, revision=revision, bytes=len(raw),
                generation=hashlib.sha256(raw).hexdigest())))


class Persistent(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)

    def test_only_changed_rows_and_systems_are_written(self):
        root = library.root_for(self.home)
        a, b = "a"*64+".game", "b"*64+".game"
        rows = {a: ("First", {"masqelecSource":"cloud"}), b: ("Second", {})}
        self.assertEqual(library.project_system(root, "ports", rows), (2, True))
        library.project_system(root, "gba", {b: ("Other", {})})
        other = library.stamp(root/"gba"/"gamelist.xml")
        target = root/"ports"/"gamelist.xml"
        before = library.stamp(target)
        with patch.object(library, "element", side_effect=AssertionError("rebuild")):
            self.assertEqual(library.project_system(root, "ports", rows), (0, False))
        self.assertEqual(library.stamp(target), before)
        self.assertTrue(library.projection_unchanged(root,"ports"))
        rows[a] = ("First", {"masqelecSource":"usb"})
        with patch.object(library,"element", wraps=library.element) as element:
            self.assertEqual(library.project_system(root, "ports", rows), (1, True))
            element.assert_called_once()
        self.assertEqual(library.stamp(root/"gba"/"gamelist.xml"),other)
        self.assertIn(b"usb", target.read_bytes())
        del rows[a]
        self.assertEqual(library.project_system(root,"ports",rows),(1,True))
        self.assertFalse((root/"ports"/a).exists())

    def test_edited_projection_invalidates_receipt(self):
        root = library.root_for(self.home)
        rows = {"a"*64+".game": ("First", {})}
        library.project_system(root,"ports",rows)
        target = root/"ports"/"gamelist.xml"
        target.write_bytes(b"<gameList/>")
        self.assertFalse(library.projection_unchanged(root,"ports"))
        library.project_system(root,"ports",rows)
        self.assertIn(b"First",target.read_bytes())
        self.assertTrue(library.projection_unchanged(root,"ports"))

    def test_offline_cache_never_grants_live_transport(self):
        old = os.umask(0o077)
        try:
            cache = Cache(self.home/"cache")
        finally:
            os.umask(old)
        self.assertEqual(cache.media.stat().st_mode & 0o777, 0o755)
        raw = response()
        Navigation(None,raw)
        cache.save_view(raw)
        saved = library.stamp(cache.path/"view.json")
        with patch("navigation_cache.json.dumps", side_effect=AssertionError("serialized again")):
            cache.save_view(raw)
        self.assertEqual(saved,library.stamp(cache.path/"view.json"))
        offline = cache.offline()
        self.assertTrue(offline.offline_cache)
        self.assertEqual(offline.storage,"OFFLINE")
        self.assertEqual(offline.revision,17)
        with self.assertRaises(RuntimeError):
            offline.command("resolve")
        cache.save_view(response(18))
        self.assertEqual(cache.offline().revision,18)

    def test_cache_artwork_is_not_retransferred(self):
        cache = Cache(self.home/"cache")
        view = Navigation(Mock(side_effect=AssertionError("IPC")),response())
        view.image_cache = cache
        raw = b"fixture"
        digest = hashlib.sha256(raw).hexdigest()
        target = cache.media/("image-"+digest)
        target.write_bytes(raw)
        target.chmod(0o444)
        from threading import Event
        view.images({target:{"bytes":len(raw),"sha256":digest,"type":"image/png"}},Event())
        view.command.assert_not_called()

    def test_signed_sidecar_reused_only_for_exact_revision(self):
        from test_r26_n23_native_catalog import SignedCatalog, GALAXY_ID, VARIANT
        from native_library import navigation_game
        from native_cloud_catalog import authenticate
        fixture = SignedCatalog()
        SignedCatalog.setUpClass()
        self.addCleanup(SignedCatalog.doClassCleanups)
        fixture.setUp()
        raw = response()
        game = navigation_game(LIBRARY, GALAXY_ID, VARIANT)
        raw["view"]["index"]["games"][game] = dict(platform="ports",format="native",
            title="Fixture",description="",images={},availability="UNVERIFIED",
            resource_revision=fixture.port["revision"])
        encoded = canonical(raw["view"]["index"])
        binding = raw["view"]["manifest"]
        binding.update(bytes=len(encoded), generation=hashlib.sha256(encoded).hexdigest())
        envelope = fixture.sign(binding=binding)
        gateway = Mock()
        gateway.native_catalog.side_effect = lambda expected: authenticate(
            envelope, expected, key_reader=fixture.public.read_bytes)
        cache = Cache(self.home/"cache")
        first = Navigation(None,raw).bind_native(gateway,cache=cache)
        with patch("native_cloud_catalog.authenticate", side_effect=lambda e,b:
                   authenticate(e,b,key_reader=fixture.public.read_bytes)):
            second = Navigation(None,raw).bind_native(gateway,cache=cache)
            self.assertEqual(second.native_binding, first.native_binding)
            self.assertEqual(gateway.native_catalog.call_count,1)
            binding["revision"] += 1
            with self.assertRaises((ValueError,RuntimeError)):
                Navigation(None,raw).bind_native(gateway,cache=cache)
        self.assertEqual(gateway.native_catalog.call_count,2)
