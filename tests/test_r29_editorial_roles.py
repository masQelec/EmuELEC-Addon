"""Cloud semantic artwork must reach the corresponding Iconic metadata slot."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from xml.etree import ElementTree as XML
from base64 import b64encode

from cloud_navigation import Navigation
from dispatcher import key_for, projection
from gaming_catalog import frontend_view, image_index, load_view, publish_images
from gaming_mixed import canonical
from library import combine, usb_metadata
from media_ro import image_path
from test_navigation import response, GAME, LIBRARY


def descriptor(payload, mime="image/png"):
    return {"type": mime, "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest()}


PAYLOADS = {role: b"\x89PNG\r\n\x1a\n" + role.encode()
            for role in ("cover", "screenshot", "logo")}
IMAGES = {role: descriptor(payload) for role, payload in PAYLOADS.items()}
SLOTS = {"thumbnail": "cover", "image": "screenshot", "marquee": "logo"}


def navigation(images, *, media_ro=False, command=None):
    value = response()
    value["view"]["index"]["games"][GAME]["images"] = images
    value["view"]["index"]["games"][GAME].update(
        description="Descripción en español", release_date="2004-09-16",
        developer="Developer", publisher="Publisher", genre="Aventura",
        players=2, rating=0.8)
    raw = canonical(value["view"]["index"])
    value["view"]["manifest"].update(bytes=len(raw),
                                   generation=hashlib.sha256(raw).hexdigest())
    nav = Navigation(command or Mock(), value)
    nav.media_ro = media_ro
    return nav


def mixed(images):
    return SimpleNamespace(library=LIBRARY, storage="OFFLINE", platforms={
        "gba": {GAME: {"metadata": {"title": "Game"}, "images": images,
                       "strategy": None, "availability": "UNVERIFIED"}}})


class EditorialRoles(unittest.TestCase):
    def test_navigation_pinned_media_roles_and_no_new_requests(self):
        nav = navigation(IMAGES, media_ro=True)
        doc, assets = nav.document(Path("/run/view"))
        metadata = doc["systems"]["gba"][GAME]["metadata"]
        for field, role in SLOTS.items():
            self.assertEqual(metadata[field], str(image_path(IMAGES[role]["sha256"])))
        self.assertEqual(assets, {})
        nav.command.assert_not_called()
        self.assertEqual(metadata["desc"], "Descripción en español")
        self.assertEqual(metadata["releasedate"], "20040916T000000")
        self.assertEqual(metadata["players"], "2")
        self.assertEqual(metadata["rating"], "0.8")
        self.assertEqual(metadata["genre"], "Aventura")
        self.assertIsNone(doc["systems"]["gba"][GAME]["strategy"])

    def test_navigation_legacy_download_and_final_gamelist(self):
        import json
        with TemporaryDirectory() as area:
            root = Path(area)
            nav = navigation(IMAGES)
            doc, assets = nav.document(root)
            nav.command.side_effect = lambda operation, digest: json.dumps({
                "version": "gaming-navigation/1", "result": "OK", "type": "image/png",
                "data": b64encode(next(PAYLOADS[role] for role in IMAGES
                                      if IMAGES[role]["sha256"] == digest)).decode()})
            nav.images(assets, Event())
            catalog = root / "catalog.json"
            catalog.write_text(json.dumps(doc))
            entries = combine((), cloud=load_view(catalog))
            self.assertEqual(len(entries), 1)
            entry = entries[0]
            self.assertEqual(entry.key, f"{LIBRARY}:gba:{GAME}")
            projection(entries, root, root)
            game = XML.parse(root / "catalog/gba/gamelist.xml").find("game")
            self.assertEqual(game.findtext("path"), "./" + key_for(entry) + ".game")
            for field, role in SLOTS.items():
                self.assertEqual(Path(game.findtext(field)).read_bytes(), PAYLOADS[role])
            self.assertEqual(nav.command.call_count, 3)

    def test_mixed_projection_keeps_artwork_hash_verification(self):
        with TemporaryDirectory() as area:
            root = Path(area)
            pinned = mixed(IMAGES)
            fields, assets = image_index(pinned, root)
            metadata = frontend_view(pinned, fields)["systems"]["gba"][GAME]["metadata"]
            client = Mock()
            def call(operation, *, sha256, **kwargs):
                raw = next(PAYLOADS[role] for role in IMAGES if IMAGES[role]["sha256"] == sha256)
                # The unverified screenshot must not become a cache object.
                if raw == PAYLOADS["screenshot"]:
                    raw += b"!"
                return {"result": "OK", "sha256": sha256, "type": "image/png",
                        "data": b64encode(raw).decode()}
            client.call.side_effect = call
            publish_images(client, assets, Event())
            self.assertFalse(Path(metadata["image"]).exists())
            self.assertEqual(Path(metadata["thumbnail"]).read_bytes(), PAYLOADS["cover"])
            self.assertEqual(Path(metadata["marquee"]).read_bytes(), PAYLOADS["logo"])

    def test_missing_resources_are_not_fabricated(self):
        for role, field in (("cover", "thumbnail"), ("screenshot", "image"),
                            ("logo", "marquee")):
            with self.subTest(role=role):
                doc, assets = navigation({role: IMAGES[role]}).document(Path("/run/view"))
                metadata = doc["systems"]["gba"][GAME]["metadata"]
                self.assertEqual(set(metadata) & set(SLOTS), {field})
                self.assertEqual(len(assets), 1)
                images, mixed_assets = image_index(mixed({role: IMAGES[role]}), Path("/run/view"))
                self.assertEqual(set(images["gba", GAME]), {field})
                self.assertEqual(len(mixed_assets), 1)
        self.assertEqual(image_index(mixed({}), Path("/run/view")), ({}, {}))

    def test_semantic_roles_win_over_aliases_regardless_of_input_order(self):
        aliases = {key: descriptor(key.encode()) for key in ("image", "boxart", "thumbnail", "marquee")}
        for source in ({**aliases, **IMAGES}, {**IMAGES, **aliases}):
            fields, assets = image_index(mixed(source), Path("/run/view"))
            for field, role in SLOTS.items():
                self.assertEqual(fields["gba", GAME][field],
                                 "/run/view/" + IMAGES[role]["sha256"] + ".png")
            self.assertEqual(len(assets), 3)
        # A malformed canonical descriptor may fall back to a valid alias.
        fields, _ = image_index(mixed({"cover": {}, "thumbnail": aliases["thumbnail"],
                                       "image": aliases["image"]}), Path("/run/view"))
        self.assertTrue(fields["gba", GAME]["thumbnail"].endswith(aliases["thumbnail"]["sha256"] + ".png"))
        self.assertTrue(fields["gba", GAME]["image"].endswith(aliases["image"]["sha256"] + ".png"))

    def test_manual_usb_gamelist_fields_unchanged(self):
        with TemporaryDirectory() as area:
            root = Path(area)
            (root / "game.gba").write_bytes(b"fixture")
            (root / "existing-image.png").write_bytes(b"image")
            (root / "existing-thumbnail.png").write_bytes(b"thumbnail")
            (root / "gamelist.xml").write_text(
                "<gameList><game><path>./game.gba</path><name>Juego</name>"
                "<image>./existing-image.png</image>"
                "<thumbnail>./existing-thumbnail.png</thumbnail></game></gameList>")
            _, metadata = usb_metadata(root)[root / "game.gba"]
            self.assertEqual(dict(metadata)["image"], str(root / "existing-image.png"))
            self.assertEqual(dict(metadata)["thumbnail"], str(root / "existing-thumbnail.png"))
