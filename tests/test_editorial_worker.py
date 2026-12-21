from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from scraper_service import editorial_lookup, API, MEDIA
from editorial_queue import update_file
from editorial_worker import step, prepare_selected, review_rows, select_review, selected_batch, deliver_selected, EditorialCancelled
from c13_incremental import decode, read_file
from test_c13_incremental import LIBRARY, GAME, REV, GEN

PNG = b"\x89PNG\r\n\x1a\nfixture"
XML = b"""<Data><jeux><jeu id="123"><noms><nom region="eu">Game</nom></noms>
<synopsis><synopsis langue="es">Descripcion</synopsis></synopsis>
<note>0</note><joueurs>2</joueurs><medias><media type="box-2D" format="png"
region="eu">https://www.screenscraper.fr/medias/12/123/box.png</media></medias>
</jeu></jeux></Data>"""


def view():
    return SimpleNamespace(library=LIBRARY,generation=GEN,revision=1,games={
        GAME:{"platform":"gba","title":"Game","resource_revision":REV,"description":"","images":{},"rating":0}})


class EditorialWorker(unittest.TestCase):
    def result(self):
        def fetch(host,path,limit,types):
            return ("application/xml",XML) if host==API else ("image/png",PNG)
        return editorial_lookup({"devid":"fixture","devpassword":"fixture"},{"system":"gba","title":"Game"},fetcher=fetch)

    def test_scoped_search_and_cover(self):
        result=self.result()
        self.assertEqual(result["candidates"][0]["metadata"]["description"],"Descripcion")
        self.assertEqual(result["candidates"][0]["metadata"]["rating"],0)
        self.assertIsNotNone(result["candidates"][0]["cover"])

    def test_ambiguous_search_no_media(self):
        lookup=Mock(return_value=("application/xml",XML.replace(b"Game",b"Other")))
        result=editorial_lookup({"devid":"fixture","devpassword":"fixture"},{"system":"gba","title":"Game"},fetcher=lookup)
        self.assertIsNone(result["candidates"][0]["cover"])
        self.assertEqual(lookup.call_count,1)

    def test_durable_review_no_repeat_and_rights(self):
        with TemporaryDirectory() as work:
            folder=Path(work)
            update_file(folder,view())
            lookup=Mock(return_value=self.result())
            self.assertEqual(step(folder,view(),lookup,now=100)["status"],"REVIEW")
            self.assertEqual(step(folder,view(),lookup,now=200)["status"],"EMPTY")
            self.assertEqual(lookup.call_count,1)
            file,=list((folder/"review").glob("*.json"))
            self.assertEqual(review_rows(folder,view())[0]["candidates"],["Game"])
            self.assertEqual(decode(read_file(file))["selected"],0)
            self.assertIsNone(selected_batch(folder,view(),decode(read_file(folder/(LIBRARY+".json")))))
            self.assertEqual(select_review(folder,view(),GAME,REV,0),"Game")
            review=decode(read_file(file,12*1024**2))
            self.assertEqual(review["selected"],0)
            with self.assertRaises(ValueError):
                select_review(folder,view(),GAME,"f"*64,0)
            with self.assertRaises(PermissionError):
                prepare_selected(review,0,view())
            batch, media=prepare_selected(review,0,view(),rights_confirmed=True)
            self.assertNotIn("rating",batch["games"][GAME]["metadata"]) # existing zero is valid
            self.assertNotIn("title",batch["games"][GAME]["metadata"])
            self.assertEqual(len(media),1)

    def test_failure_backoff_and_revision(self):
        with TemporaryDirectory() as work:
            folder=Path(work)
            update_file(folder,view())
            lookup=Mock(side_effect=OSError("fixture"))
            self.assertEqual(step(folder,view(),lookup,now=100)["status"],"RETRY")
            self.assertEqual(step(folder,view(),lookup,now=200)["status"],"EMPTY")
            self.assertEqual(lookup.call_count,1)
            self.assertEqual(step(folder,view(),lookup,now=3700)["status"],"RETRY")
            queue=decode(read_file(folder/(LIBRARY+".json")))
            self.assertEqual(queue["jobs"][GAME]["attempts"],2)

    def test_cancel_does_not_consume_retry(self):
        with TemporaryDirectory() as work:
            folder=Path(work)
            update_file(folder,view())
            self.assertEqual(step(folder,view(),Mock(side_effect=EditorialCancelled()),now=100)["status"],"CANCELLED")
            job=decode(read_file(folder/(LIBRARY+".json")))["jobs"][GAME]
            self.assertEqual(job["status"],"PENDING")
            self.assertEqual(job.get("attempts",0),0)

    def test_authorized_single_batch_waits_for_ack(self):
        with TemporaryDirectory() as work:
            folder=Path(work)
            inbox=folder/"inbox"
            inbox.mkdir(mode=0o700)
            update_file(folder,view())
            step(folder,view(),Mock(return_value=self.result()),now=100)
            state=decode(read_file(folder/(LIBRARY+".json")))
            self.assertIsNone(deliver_selected(folder,view(),state,inbox,None))
            sha=deliver_selected(folder,view(),state,inbox,None,authorized=True)
            self.assertIsNotNone(sha)
            self.assertIsNone(deliver_selected(folder,view(),state,inbox,None,authorized=True))
            self.assertEqual(decode(read_file(inbox/"ready-v2.json"))["sha256"],sha)

    def test_worker_and_session_locks_are_independent(self):
        from profile_storage import control_lock
        with TemporaryDirectory() as work:
            control=Path(work)/"control"
            control.mkdir(mode=0o700)
            with control_lock(control,"editorial.lock"):
                with self.assertRaises(BlockingIOError):
                    with control_lock(control,"editorial.lock"):
                        self.fail("duplicate worker")
                with control_lock(control,"launch.lock"):
                    with self.assertRaises(BlockingIOError):
                        with control_lock(control,"launch.lock"):
                            self.fail("duplicate launch")
                    with control_lock(control):
                        pass
