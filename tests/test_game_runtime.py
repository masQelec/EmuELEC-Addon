"""Regression for systemd 255's migration of the frontend runtime directory."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from gaming_session import Session, UNIT
from supervisor import Systemd


class GameRuntime(unittest.TestCase):
    def test_game_uses_distinct_managed_scratch_and_fixed_namespace_alias(self):
        frontend = Systemd.runtime_options()
        game = Systemd.runtime_options(cloud_pilot=True, mixed_game=True)
        self.assertIn("--property=RuntimeDirectory=masqelec-retro-runtime", frontend)
        self.assertNotIn("--property=RuntimeDirectory=masqelec-retro-runtime", game)
        self.assertIn("--property=RuntimeDirectory=masqelec-retro-game-runtime", game)
        self.assertIn("--property=BindPaths=/run/masqelec-retro-game-runtime:/run/masqelec-retro-runtime:norbind", game)
        for option in ("StateDirectory=masqelec_retro", "DynamicUser=yes",
                       "NoNewPrivileges=yes", "PrivateNetwork=yes", "ReadOnlyPaths=/run",
                       "ReadWritePaths=/run/masqelec-retro-runtime", "ProtectSystem=strict"):
            self.assertIn("--property=" + option, frontend)
            self.assertIn("--property=" + option, game)
        self.assertTrue(any(x.endswith(" -/storage/emulators") for x in game))

    def test_game_start_uses_new_options_without_preserving_runtime(self):
        client, platform = Mock(boot="boot"), Mock()
        platform.root = Path("/addon")
        platform.runtime_options.side_effect = Systemd.runtime_options
        session = SimpleNamespace(client=client)
        with TemporaryDirectory() as work:
            lane = Path(work)
            Session.start(session, platform, lane, Path("/proc/1/fd/8"), lane / "content.gba",
                          {"reservation": "fixture"}, (1024, None), identity={})
        command = platform.call.call_args.args
        self.assertIn("--unit=" + UNIT, command)
        self.assertIn("--property=RuntimeDirectory=masqelec-retro-game-runtime", command)
        self.assertFalse(any("RuntimeDirectoryPreserve" in option for option in command))
        self.assertIn("--property=BindReadOnlyPaths=/proc/1/fd/8:" + str(lane / "content.gba") + ":norbind", command)
        self.assertIn("--frontend-diagnostic", command)

    def test_retirement_requires_empty_game_cgroup(self):
        platform = Mock()
        with patch("gaming_session.exited", side_effect=RuntimeError("busy")), \
                patch("recovery_units.retire_transients") as retire:
            with self.assertRaises(RuntimeError):
                Systemd.retire_game_unit(platform)
            retire.assert_not_called()
        with patch("gaming_session.exited"), patch("recovery_units.retire_transients") as retire:
            Systemd.retire_game_unit(platform)
            retire.assert_called_once_with(platform.call, (UNIT,))
