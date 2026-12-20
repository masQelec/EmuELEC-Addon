"""Drive the admitted source through a real user unit and the filtered frontend."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from supervisor import Journal, Supervisor, Systemd

LAB = Path(__file__).resolve().parents[1]
REPO = LAB
ADDON = REPO / "addon"
UUID = "R18-USB-FIXTURE"


class HandoffTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.area = Path(workspace.name)
        self.runtime = self.area / "runtime"
        self.data = self.area / "data"
        self.runtime_dir = self.area / "run"
        self.unit = f"emuelec-fix5-{self.area.name}.service"
        self.credential = Path(f"/run/user/{os.getuid()}/credentials/{self.unit}/usb-system-disks")
        for path in (self.runtime, self.data, self.runtime_dir, self.area / "bin",
                     self.area / "fixtures", self.data / ".r15"):
            path.mkdir(mode=0o700)
        for name in ("local", "usb"):
            content = self.area / name / "nes"
            content.mkdir(parents=True)
            (content / f"{name}-only.nes").write_bytes(b"fixture")
        (self.data / ".r15/sources.json").write_text(json.dumps({
            "local_root": str(self.area / "local"), "usb_uuids": [UUID], "usb_rom_root": "usb"}))
        (self.data / ".r15/sources.json").chmod(0o600)
        (self.area / "platform.txt").write_text("Amlogic-ng.arm")
        (self.area / "engines.json").write_text('{"platform":"Amlogic-ng.arm"}')
        for module in (ADDON / "runtime").glob("*.py"):
            if module.name not in {"gaming_catalog.py", "gaming_session.py", "cloud_game.py", "cloud_navigation.py", "cloud_pilot.py"}:
                shutil.copyfile(module, self.runtime / module.name)
        shutil.copyfile(REPO / "addon/runtime/frontend.sh", self.runtime / "frontend.sh")
        fixed_dispatch = self.runtime / "dispatcher.py"
        body = fixed_dispatch.read_text()
        # Substitute only kernel observations for the two synthetic source folders.
        fixture = f'''
from storage import Mount
USB_PROTECTION = Path({str(self.credential)!r})
observed_mounts = lambda: [
    Mount("/dev/sdb1", Path({str(self.area)!r}), "ext4", False),
]
def observed_block_devices(*, protection, **kwargs):
    if protection != {{"fixture": True}}:
        raise ValueError("Missing authenticated device fixture")
    return [{{"path": "/dev/sdb1", "type": "part", "tran": "usb", "uuid": {UUID!r}}}]
'''
        fixed_dispatch.write_text(body.replace('if __name__ == "__main__":\n    try:',
                                               fixture + '\nif __name__ == "__main__":\n    try:'))
        (self.area / "fixtures/masqelec-test.nes").write_bytes(b"diagnostic")
        core = self.runtime / "retro-kodi-launch"
        core.write_text('#!/bin/sh\nprintf "DIAGNOSTIC_CORE=%s\\n" "$1"\n')
        core.chmod(0o755)
        es = self.area / "bin/emulationstation"
        es.write_text('''#!/bin/sh
set -eu
[ -z "${R18_PARENT_SECRET+x}" ]
if [ -n "${MASQELEC_CATALOG:-}" ]; then
    [ -z "${MASQELEC_PILOT_PROGRESS+x}" ]
    printf 'CATALOG_SOURCE=%s\\n' "$MASQELEC_R15_SOURCE"
    for entry in "$MASQELEC_CATALOG"/nes/gamelist.xml; do cat "$entry"; done
else
    [ -e "$MASQELEC_PILOT_PROGRESS" ]
    if [ ! -e "$XDG_RUNTIME_DIR/launched" ]; then
        : > "$XDG_RUNTIME_DIR/launched"
        : > "$MASQELEC_PILOT_HANDOFF"
    fi
fi
''')
        es.chmod(0o755)

    def build_harness(self):
        prefix = os.environ.get("R18_SECCOMP_PREFIX")
        library = os.environ.get("R18_LIBSECCOMP")
        if not prefix or not library:
            self.skipTest("Provide R18_SECCOMP_PREFIX and R18_LIBSECCOMP")
        seccomp = Path(prefix)
        body = (REPO / "tools/src/seccomp-launch.c").read_text()
        # The host unit lacks KodiELEC's device setup and immutable install.
        # Keep the actual seccomp filter, UID check, FD hygiene and exec chain.
        body = body.replace('!unit_boundary() || size < 0', 'size < 0')
        body = body.replace('|| !immutable(directory, true) || !immutable(self, false) || !immutable(script, false)', '')
        body = body.replace('"/storage/.kodi/addons/script.masqelec.retro.prototype/runtime', f'"{self.runtime}')
        body = body.replace('#define DATA "/var/lib/masqelec_retro"', f'#define DATA "{self.data}"')
        body = body.replace('#define RUN "/run/masqelec-retro-runtime"', f'#define RUN "{self.runtime_dir}"')
        source = self.area / "harness.c"
        source.write_text(body)
        (self.area / "lib").mkdir()
        shutil.copyfile(library, self.area / "lib/libseccomp.so.2")
        subprocess.run(["gcc", "-O2", "-I", str(seccomp / "include"), str(source),
                        "-L", str(seccomp / "lib"), "-Wl,-rpath,$ORIGIN/../lib",
                        "-lseccomp", "-o", str(self.runtime / "seccomp-launch")], check=True)

    def start_unit(self, argv, *, altered=None):
        launcher = str(self.runtime / "seccomp-launch")
        binary_index = argv.index(launcher)
        env = [item for item in argv[:binary_index] if item.startswith("--setenv=MASQELEC_R15_SOURCE=")]
        credentials = [item for item in argv[:binary_index] if item.startswith("--property=LoadCredential=")]
        if altered is not None:
            env = [] if not altered else [f"--setenv=MASQELEC_R15_SOURCE={altered}"]
        return subprocess.run(
            ["systemd-run", "--user", "--wait", "--pipe", "--collect", f"--unit={self.unit}", *env, *credentials,
             "--setenv=R18_PARENT_SECRET=fixture", "/usr/bin/setpriv", "--inh-caps=-all", "--", *argv[binary_index:]], timeout=18,
            capture_output=True, text=True,
        )

    def admitted_argv(self, source):
        platform = Systemd(self.area)
        fake = Mock(session="r18-session")
        journal = Journal(self.area / "journal", boot_id="lab-boot")
        supervisor = Supervisor(journal, platform, source=source, gaming=lambda *_: fake)
        with patch.object(platform, "kodi_invocation", return_value="lab-kodi"), patch.object(platform, "check_pvr"):
            supervisor.admit()
        self.assertEqual(fake.method_calls, [unittest.mock.call.prepare(source), unittest.mock.call.confirm()])
        self.assertEqual(journal.state["cloud_session"], "r18-session")
        self.assertEqual(journal.state["phase"], "CLOUD_CONFIRMED")
        commands = []

        def capture(*args):
            command = list(args)
            for index, option in enumerate(command):
                if option.startswith("--property=LoadCredential="):
                    name, source = option.rsplit(":", 1)
                    supplied = Path(source)
                    self.assertEqual(supplied.stat().st_mode & 0o777, 0o600)
                    fixture = self.area / "snapshot.json"
                    fixture.write_bytes(supplied.read_bytes())
                    command[index] = f"{name}:{fixture}"
            commands.append(command)

        with patch.object(platform, "call", side_effect=capture), \
                patch("supervisor.LOCK_PATH", self.area), \
                patch("storage.usb_protection_snapshot", return_value={"fixture": True}):
            platform.start_frontend()
        command, = commands
        self.assertFalse(any("RuntimeMaxSec" in item for item in command))
        return command

    def test_local_and_usb_reach_their_distinct_catalogs(self):
        self.build_harness()
        for source in ("LOCAL", "USB"):
            with self.subTest(source=source):
                result = self.start_unit(self.admitted_argv(source))
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertIn(f"CATALOG_SOURCE={source}", result.stdout)
                self.assertIn(f"{source.lower()}-only", result.stdout)
                other = "usb" if source == "LOCAL" else "local"
                self.assertNotIn(f"{other}-only", result.stdout)
                self.assertNotIn("DIAGNOSTIC_CORE", result.stdout)

    def test_missing_invalid_and_mismatched_unit_values_fail_closed(self):
        self.build_harness()
        argv = self.admitted_argv("LOCAL")
        for supplied in ("", "USB", "CLOUD", "local"):
            with self.subTest(supplied=supplied):
                result = self.start_unit(argv, altered=supplied)
                self.assertEqual(result.returncode, 125, result.stderr)
                self.assertNotIn("A6 ES_START", result.stdout)
        for invalid in ("CLOUD", "local"):
            refused = self.start_unit([*argv[:-1], invalid], altered=invalid)
            self.assertEqual(refused.returncode, 125, refused.stderr)
            self.assertIn("fuente no autorizada", refused.stderr)
        result = self.start_unit(argv[:-1])
        self.assertEqual(result.returncode, 125, result.stderr)

    def test_diagnostic_explicit_and_ordinary_empty_marker_rejected(self):
        self.build_harness()
        platform = Systemd(self.area, diagnostic=True)
        with patch.object(platform, "call") as call:
            platform.start_frontend()
        command = list(call.call_args.args)
        result = self.start_unit(command, altered="USB")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DIAGNOSTIC_CORE=", result.stdout)
        es = self.area / "bin/emulationstation"
        es.write_text('#!/bin/sh\n: > "$MASQELEC_PILOT_HANDOFF"\n')
        result = self.start_unit(self.admitted_argv("LOCAL"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("Handoff del catálogo sin selección válida", result.stderr)
        self.assertNotIn("DIAGNOSTIC_CORE=", result.stdout)

    def test_ordinary_missing_profile_stops_before_emulationstation(self):
        self.build_harness()
        (self.data / ".r15/sources.json").unlink()
        result = self.start_unit(self.admitted_argv("LOCAL"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("perfil del dispatcher", result.stderr)
        self.assertNotIn("A6 ES_START", result.stdout)

    def test_no_catalog_launch_without_confirmation(self):
        platform = Systemd(self.area)
        with self.assertRaisesRegex(RuntimeError, "fuente admitida"):
            platform.start_frontend()
        fake = Mock(session="r18-uncertain")
        fake.confirm.side_effect = RuntimeError("no confirmado")
        supervisor = Supervisor(Journal(self.area / "journal", boot_id="lab-boot"), platform,
                                gaming=lambda *_: fake)
        with patch.object(platform, "kodi_invocation", return_value="lab-kodi"):
            with self.assertRaisesRegex(RuntimeError, "no confirmado"):
                supervisor.admit()
        with self.assertRaisesRegex(RuntimeError, "fuente admitida"):
            platform.start_frontend()
