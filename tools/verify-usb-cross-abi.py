"""Check the same synthetic GBA SRAM and savestate across the pinned lab2 ABIs."""

import argparse
import hashlib
import os
from pathlib import Path
import resource
import runpy
import subprocess
import time


PROBE = runpy.run_path(str(Path(__file__).with_name("verify-r22-reload.py")))
MANIFESTS = {
    "ng": "873b73f3635926ac132a336135f4e3d31b407784dbc54d41ba59a92b8d68a1f6",
    "ne": "a5a95c3635cff93652e1b953777ca0c5f0446b651f7780b96ce5209f28b6525c",
}


def run_session(env_args, sandbox, phase):
    package, qemu, guest, firmware = env_args
    libraries = ":".join(map(str, (guest / "lib", guest / "mali", package / "lib",
                                    firmware, firmware / "pulseaudio")))
    overrides = sandbox / "headless.cfg"
    overrides.write_text('video_driver = "null"\nvideo_context_driver = ""\n'
                         'input_driver = "null"\ninput_joypad_driver = "null"\n'
                         'stdin_cmd_enable = "true"\n'
                         f'savefile_directory = "{sandbox}"\nsavestate_directory = "{sandbox}"\n'
                         'savefiles_in_content_dir = "false"\nsavestates_in_content_dir = "false"\n'
                         'sort_savefiles_enable = "false"\nsort_savestates_enable = "false"\n'
                         'quit_press_twice = "false"\n'
                         'config_save_on_exit = "false"\n')
    alsa = sandbox / "alsa-null.conf"
    alsa.write_text("pcm.!default { type null }\n")
    argv = [str(qemu), "-L", str(guest), "-E", "LD_LIBRARY_PATH=" + libraries,
            "-E", f"ALSA_CONFIG_PATH={alsa}", str(package / "bin/retroarch"), "--verbose",
            "--config", str(package / "config/nes.cfg"), "--appendconfig", str(overrides),
            "-L", str(package / "cores/mgba_libretro.so"), str(sandbox / "advance-wars-2.gba")]
    log = sandbox / (phase + ".log")
    with log.open("wb") as error, subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=error, bufsize=0,
            cwd=sandbox, env={**os.environ, "HOME": str(sandbox), "XDG_CONFIG_HOME": str(sandbox)}) as process:
        try:
            until = time.monotonic() + 15
            while b"Detected SRAM savegame" not in log.read_bytes():
                if process.poll() is not None or time.monotonic() >= until:
                    raise RuntimeError(f"mGBA did not initialize the SRAM marker. See {log}")
                time.sleep(0.05)
            if phase == "reject":
                PROBE["send"](process, "LOAD_STATE")
                until = time.monotonic() + 6
                while b"Savestate is for a different game" not in log.read_bytes():
                    if process.poll() is not None or time.monotonic() >= until:
                        raise RuntimeError(f"Different-ROM rejection not observed. See {log}")
                    time.sleep(0.05)
                if PROBE["read_memory"](process, "2000000") == "A6":
                    raise RuntimeError("The incompatible savestate restored its marker")
                PROBE["send"](process, "QUIT")
            else:
                PROBE["exercise"](process, sandbox, phase == "restore")
            if process.wait(timeout=10):
                raise RuntimeError(f"RetroArch failed. See {log}")
        finally:
            if process.poll() is None:
                process.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    for arch in MANIFESTS:
        parser.add_argument("--" + arch, nargs=4, type=Path, required=True,
                            metavar=("PACKAGE", "QEMU", "GUEST", "FIRMWARE_LIB"))
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    packages = {}
    for arch, expected in MANIFESTS.items():
        values = tuple(path.resolve(strict=True) for path in getattr(args, arch))
        if hashlib.sha256((values[0] / "SHA256SUMS").read_bytes()).hexdigest() != expected:
            parser.error(f"{arch} must be the frozen lab2 candidate")
        subprocess.run(["sha256sum", "--check", "--strict", "--status", "SHA256SUMS"], cwd=values[0],
                       check=True, timeout=30)
        packages[arch] = values
    out = args.out.resolve()
    out.mkdir()
    for origin, target in (("ng", "ne"), ("ne", "ng")):
        direction = origin + "-to-" + target
        workspace = out / direction
        workspace.mkdir()
        PROBE["fixture_rom"](workspace / "advance-wars-2.gba")
        run_session(packages[origin], workspace, "write")
        before = (workspace / "advance-wars-2.srm").read_bytes()
        if before[:1] != b"\x5a":
            raise RuntimeError(f"{direction}: missing SRAM marker after write")
        run_session(packages[target], workspace, "restore")
        if (workspace / "advance-wars-2.srm").read_bytes() != before:
            raise RuntimeError(f"{direction}: SRAM changed during restore")
        print(f"{direction} PASS LAB SRAM_RELOAD SAVESTATE_RELOAD", flush=True)
        incompatible = out / (direction + "-different-rom")
        incompatible.mkdir()
        name = "advance-wars-2.gba"
        fixture = bytearray((workspace / name).read_bytes())
        fixture[0xAC:0xB0] = b"LAB2"
        fixture[0xBD] = (-sum(fixture[0xA0:0xBD]) - 0x19) & 0xFF
        (incompatible / name).write_bytes(fixture)
        state = "advance-wars-2.state"
        (incompatible / state).write_bytes((workspace / state).read_bytes())
        run_session(packages[target], incompatible, "reject")
        print(f"{direction} PASS LAB SAVESTATE_OTHER_ROM_REJECTED", flush=True)


if __name__ == "__main__":
    main()
