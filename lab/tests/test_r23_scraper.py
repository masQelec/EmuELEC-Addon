"""Directed R23 checks for Unix transport, egress policy and USB scrape dates."""

from dataclasses import replace
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree as XML

from r13.storage import Source
from r15.dispatch import catalog_entries, key_for, projection
from r15.usb_gamelist import reconcile
from r15.usb_persistence import Broker
from r23 import scraper_service as r23


TOKEN = "a" * 64
SECRET = "b" * 64
PROVIDER = {"devid": "fixture", "devpassword": "fixture-only"}
XML_FIXTURE = b"""<Data><jeu><noms><nom>Fixture</nom></noms><medias>
 <media type="ss" format="png">https://www.screenscraper.fr/medias/12/123/ss.png</media>
 <media type="video" format="mp4">https://www.screenscraper.fr/medias/12/123/video.mp4</media>
 <media type="ss" format="png">http://127.0.0.1/other.png</media>
 <media type="ss" format="png">https://api.screenscraper.fr/api2/mediaServeur.php?jeuid=123&amp;media=wheel(eu)</media>
 </medias></jeu></Data>"""


class ScraperTest(unittest.TestCase):
    def setUp(self):
        self.upstream = []

        def fetch(host, path, limit, allowed):
            self.upstream.append((host, path))
            if host == r23.API:
                return "application/xml", XML_FIXTURE
            return "image/png", b"\x89PNG\r\n\x1a\n" + b"fixture"

        self.scraper = r23.Scraper(PROVIDER, {TOKEN: {"system": "gba", "filename": "Juego (EU).gba"}}, fetch)
        self.scraper.throttle = lambda: None

    def test_scoped_http_uses_native_curl_auth_and_ignores_unissued_images(self):
        with TemporaryDirectory() as work:
            endpoint = Path(work) / "scraper.sock"
            with r23.UnixStreamServer(str(endpoint), r23.Handler) as server:
                server.authorization = ("Bearer " + SECRET).encode()
                server.scraper = self.scraper
                worker = Thread(target=server.serve_forever)
                worker.start()
                try:
                    def curl(path, secret=SECRET):
                        return subprocess.run(
                            ["curl", "--silent", "--fail", "--noproxy", "*", "--unix-socket",
                             str(endpoint), "--oauth2-bearer", secret, "http://localhost" + path],
                            capture_output=True, timeout=5)

                    self.assertNotEqual(curl("/game/" + TOKEN, "wrong").returncode, 0)
                    self.assertNotEqual(curl("/game/" + "c" * 64).returncode, 0)
                    self.assertNotEqual(curl("/image/" + "c" * 64).returncode, 0)
                    self.assertEqual(self.upstream, [])
                    response = curl("/game/" + TOKEN)
                    self.assertEqual(response.returncode, 0, response.stderr)
                    pictures = XML.fromstring(response.stdout).findall(".//media")
                    self.assertEqual([node.get("type") for node in pictures], ["ss", "ss"])
                    for picture in pictures:
                        self.assertTrue(picture.text.startswith("http://localhost/image/"))
                    self.assertNotIn(b"fixture-only", response.stdout)
                    self.assertEqual(len(self.upstream), 1)
                    self.assertEqual(parse_qs(urlsplit(self.upstream[0][1]).query)["romnom"], ["Juego (EU).gba"])
                    self.assertEqual(parse_qs(urlsplit(self.upstream[0][1]).query)["systemeid"], ["12"])
                    image = curl(urlsplit(pictures[0].text).path)
                    self.assertEqual(image.returncode, 0)
                    self.assertTrue(image.stdout.startswith(b"\x89PNG\r\n\x1a\n"))
                    self.assertEqual(self.upstream[-1], (r23.MEDIA, "/medias/12/123/ss.png"))
                    search = curl("/game/" + TOKEN + "?q=Consulta%20manual")
                    self.assertEqual(search.returncode, 0)
                    self.assertIn("/api2/jeuRecherche.php?", self.upstream[-1][1])
                finally:
                    server.shutdown()
                    worker.join(timeout=3)

    def test_private_provider_address_and_video_routes_are_rejected(self):
        for url in (
            "https://www.screenscraper.fr/image.php?gameid=123&media=video-normalized",
            "https://www.screenscraper.fr:444/medias/12/123/ss.png",
            "https://www.screenscraper.fr/medias/12/123/../ss.png",
            "https://api.screenscraper.fr/api2/mediaServeur.php?jeuid=1&media=manual",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                r23.image_path(url)
        address = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        with patch("r23.scraper_service.socket.getaddrinfo", return_value=[address]), patch(
                "r23.scraper_service.socket.socket") as connection:
            with self.assertRaises(OSError):
                r23.ProviderConnection(r23.API).connect()
            connection.assert_not_called()

    def test_scrape_date_follows_writable_usb_and_readonly_is_excluded(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            volume = root / "volume"
            library = volume / "emulators"
            system = library / "roms/gba"
            system.mkdir(parents=True)
            (system / "fixture.gba").write_bytes(b"fixture")
            source = Source("usb-FIXTURE", library / "roms", False, library, volume)
            entries = catalog_entries((source,), {})
            self.assertEqual(list(r23.games_for(entries, key_for)), [key_for(entries[0])])
            self.assertEqual(r23.games_for((replace(entries[0], readonly=True),), key_for), {})
            runtime = root / "runtime"
            runtime.mkdir()
            projection(entries, runtime, root)
            gamelist = runtime / "r15-catalog/gba/gamelist.xml"
            edited = XML.parse(gamelist)
            date = "20261218T220000"
            XML.SubElement(edited.getroot()[0], "scrap", name="ScreenScraper", date=date)
            edited.write(gamelist)
            with Broker(root / "broker.sock", (source,)) as credential:
                reconcile(entries, (source,), runtime, credential, key_for)
            imported = catalog_entries((source,), {})
            self.assertEqual(dict(imported[0].metadata)["scrap"], date)
            projection(imported, runtime, root)
            self.assertEqual(XML.parse(gamelist).find(".//scrap").get("date"), date)
