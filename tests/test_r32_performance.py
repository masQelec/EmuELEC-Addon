"""Operation counts, immutable-root cost and fail-closed poll fallback."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from threading import Thread
from contextlib import contextmanager

from cloud_game import UNIT
from gaming_session import game_running
from supervisor import Systemd, FRONTEND, KODI
from path_trust import TrustedTree, Mount, CONTENT_FLAGS
from download_status import refresh


class BatchedPoll(TestCase):
    def setUp(self):
        self.platform = Systemd(Path("/tmp"))
        self.pvr = "service.tvheadend43.service"
        self.platform.pvr_pids = {self.pvr: "3886"}

    def response(self, active="active"):
        rows = []
        for unit, state, pid in ((KODI, "inactive", "0"), (FRONTEND, "active", "1"),
                                 (self.pvr, "active", "3886"), (UNIT, active, "2")):
            rows.append(f"Id={unit}\nLoadState=loaded\nActiveState={state}\n"
                        f"SubState={'dead' if state == 'inactive' else 'running'}\n"
                        f"MainPID={pid}\nControlGroup=/system.slice/{unit}")
        return SimpleNamespace(stdout="\n\n".join(rows), returncode=0)

    def guard(self):
        self.platform.check_pvr()
        self.assertEqual(self.platform.unit_status(FRONTEND)[0], "active")
        self.assertEqual(self.platform.kodi_state(), "stopped")

    def test_one_query_per_cycle_and_fresh_next_cycle(self):
        with patch.object(self.platform, "call", side_effect=[self.response(), self.response("inactive")]) as call, \
             patch.object(self.platform, "cgroup_pids", return_value=set()):
            self.assertTrue(game_running(self.platform, self.guard))
            self.assertFalse(game_running(self.platform, self.guard))
            self.assertEqual(call.call_count, 2)
            self.assertIsNone(self.platform._poll_properties)

    def test_incomplete_response_uses_original_queries(self):
        with patch.object(self.platform, "call", side_effect=[
                SimpleNamespace(stdout="Id=kodi.service", returncode=0),
                SimpleNamespace(stdout="LoadState=loaded\nActiveState=inactive\nMainPID=0", returncode=0)
        ]) as call:
            self.assertFalse(game_running(self.platform, lambda: self.fail("guard after exit")))
            self.assertEqual(call.call_count, 2)

    def test_thread_isolation_and_exception_cleanup(self):
        with patch.object(self.platform, "call", return_value=self.response()):
            with self.assertRaisesRegex(RuntimeError, "guard"):
                with self.platform.session_poll(game=True):
                    result = []
                    thread = Thread(target=lambda: result.append(self.platform._poll_properties))
                    thread.start()
                    thread.join()
                    self.assertEqual(result, [None])
                    raise RuntimeError("guard")
            self.assertIsNone(self.platform._poll_properties)


class ImmutableSnapshot(TestCase):
    def test_live_check_does_not_iterate_content_inventory(self):
        root = Path("/storage/roms/ports/smg")
        mount = Mount(2, 1, "7:1", "/", root, "squashfs", True, True, CONTENT_FLAGS)
        tree = TrustedTree(root, (), squashfs_content=True)
        roots = {path: (mount,) for path in (root, *root.parents)}
        class Snapshot(dict):
            def items(self):
                raise AssertionError("Full inventory walked during game")
            def __iter__(self):
                raise AssertionError("Full inventory walked during game")
        snapshot = Snapshot(roots)
        snapshot.update({root / str(i): (mount,) for i in range(2376)})
        @contextmanager
        def opened(*, root_only=False):
            self.assertTrue(root_only)
            yield None, roots
        with patch.object(tree, "_open", opened):
            tree.verify_content_root(snapshot)

    def test_mutable_content_is_not_promoted(self):
        root = Path("/storage/roms/ports/smg")
        mount = Mount(2, 1, "7:1", "/", root, "ext4", True, True, CONTENT_FLAGS)
        tree = TrustedTree(root, (), squashfs_content=True)
        self.assertFalse(tree.immutable_content({root: (mount,)}))


class PausedDisplay(TestCase):
    def test_no_inventory_or_publication_during_native_game(self):
        from unittest.mock import Mock
        done = Mock()
        done.is_set.return_value = False
        done.wait.return_value = True
        observe = Mock(side_effect=AssertionError("storage probe during play"))
        with patch("download_status.publish") as publish:
            refresh(Path("/unused"), observe, done, paused=lambda: True)
        observe.assert_not_called()
        publish.assert_not_called()
