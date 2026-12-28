import hashlib
from pathlib import Path
from types import SimpleNamespace
import unittest
from threading import Event
from unittest.mock import Mock

from gaming_mixed import canonical
from cloud_navigation import Navigation
from gaming_session import Session, token_for
from gaming_catalog import artwork_ready

LIBRARY = "11111111-2222-4333-8444-555555555555"
GAME = "gc-" + "0" * 32


def response():
    index = {"schema": "gaming-navigation/1", "library": LIBRARY,
             "games": {GAME: {"title": "Game", "description": "", "platform": "gba",
                              "format": "gba", "availability": "UNVERIFIED", "images": {}}}}
    raw = canonical(index)
    return {"version": "gaming-navigation/1", "result": "OK", "storage": "OFFLINE",
            "view": {"index": index, "manifest": {"schema": "gaming-navigation/1", "library": LIBRARY,
                                                 "revision": 1, "bytes": len(raw),
                                                 "generation": hashlib.sha256(raw).hexdigest()}}}


class NavigationTests(unittest.TestCase):
    def test_artwork_waits_during_game_and_honors_shutdown(self):
        paused, done = Event(), Mock()
        paused.set()
        done.wait.side_effect = lambda _: (paused.clear() or False)
        done.is_set.return_value = False
        self.assertTrue(artwork_ready(done, paused))
        done.wait.assert_called_once_with(0.25)
        paused.set()
        done.wait.side_effect = None
        done.wait.return_value = True
        self.assertFalse(artwork_ready(done, paused))

    def test_view_visible_without_reservation(self):
        view = Navigation(Mock(), response())
        doc, _ = view.document(Path("/run/view"))
        self.assertIn("sin conexión", doc["systems"]["gba"][GAME]["status"])
        self.assertIsNone(doc["systems"]["gba"][GAME]["strategy"])
        doc, _ = view.document(Path("/run/view"), can_resolve=True)
        self.assertEqual(doc["systems"]["gba"][GAME]["strategy"], "LOCAL_PREPARATION")

    def test_unavailable_catalog_explains_reason_without_enabling_game(self):
        for system, fmt, options, reason in (
            ("psp", "iso", {"remote": True, "can_resolve": True}, "plataforma no habilitada"),
            ("snes", "zip", {"remote": True, "can_resolve": True}, "formato .zip no habilitado"),
            ("gba", "gba", {"remote": True, "can_resolve": False}, "sesión sin admisión"),
            ("snes", "sfc", {"remote": False, "can_resolve": True}, "lectura remota no habilitada"),
            ("gba", "gba", {"remote": True, "can_resolve": True, "allowed": set()}, "juego no habilitado"),
        ):
            with self.subTest(reason=reason):
                data = response()
                data["storage"] = "UNVERIFIED"
                data["view"]["index"]["games"][GAME].update(platform=system, format=fmt)
                raw = canonical(data["view"]["index"])
                data["view"]["manifest"].update(bytes=len(raw), generation=hashlib.sha256(raw).hexdigest())
                view = Navigation(Mock(), data)
                doc, _ = view.document(Path("/run/view"), **options)
                row = doc["systems"][system][GAME]
                self.assertIn(reason, row["status"])
                self.assertIsNone(row["strategy"])

    def test_reject_modified_index(self):
        data = response()
        data["view"]["index"]["games"][GAME]["title"] = "Changed"
        with self.assertRaises(ValueError):
            Navigation(Mock(), data)

    def test_resolve_requires_pinned_c12_generation(self):
        import json
        client = SimpleNamespace(session="session", boot="boot", preparation=("LOCAL_PREPARATION",))
        pinned = SimpleNamespace(library=LIBRARY, generation="a"*64)
        cmd = Mock(return_value=json.dumps({"version": "gaming-navigation/1", "result": "OK",
                    "library": LIBRARY, "generation": "b"*64, "system": "gba", "game": "c12-game"}))
        nav = Navigation(cmd, response())
        self.assertIsNone(nav.resolve(client, pinned, "gba", GAME))
        cmd.assert_called_once_with("resolve", "session", "boot", "gba", GAME, nav.generation)
        cmd.return_value = json.dumps({"version": "gaming-navigation/1", "result": "OK",
                            "library": LIBRARY, "generation": pinned.generation,
                            "system": "gba", "game": "c12-game"})
        self.assertEqual(nav.resolve(client, pinned, "gba", GAME), "c12-game")
