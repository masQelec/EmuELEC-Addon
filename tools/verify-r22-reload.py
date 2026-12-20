"""Exercise the pinned NG runtime with a synthetic ROM and ALSA null PCM."""

import argparse
import json
import os
from pathlib import Path
import re
import resource
import select
import stat
import struct
import subprocess
import sys
import time
from unittest.mock import patch
from uuid import uuid4


MANIFEST_SHA256 = "9d1b64cddb00acc5770c4282758c3c08f47f88cf47221aa04e665e90522b9d71"
WORKSPACE_KEY = "5fe653f1a4ba3de0cbd34c2969c61fa82ff2b3513b350166e9c4f3ce23caddd2"


def fixture_rom(path):
    rom = bytearray(4096)
    struct.pack_into("<I", rom, 0, 0xEA00002E)
    rom[0xA0:0xAC] = b"R22 LAB SRAM"
    rom[0xAC:0xB0] = b"R22A"
    rom[0xB2] = 0x96
    rom[0xBD] = (-sum(rom[0xA0:0xBD]) - 0x19) & 0xFF
    # Read a byte at 0x0E000000 to select the SRAM device, then keep running.
    struct.pack_into("<III", rom, 0xC0, 0xE3A0040E, 0xE5D01000, 0xEAFFFFFE)
    rom[0x100:0x109] = b"SRAM_V113"
    path.write_bytes(rom)


def receive(process, prefix, deadline):
    while time.monotonic() < deadline:
        if not select.select([process.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
            break
        line = process.stdout.readline()
        if not line:
            break
        if line.startswith(prefix):
            return line.decode().strip()
    raise RuntimeError(f"Missing RetroArch reply {prefix!r}")


def send(process, command):
    process.stdin.write(command.encode() + b"\n")


def read_memory(process, address):
    opcode = f"READ_CORE_MEMORY {address}"
    send(process, opcode + " 1")
    return receive(process, opcode.encode() + b" ", time.monotonic() + 8).rsplit(" ", 1)[-1]


def write_memory(process, address, value):
    opcode = f"WRITE_CORE_MEMORY {address}"
    send(process, opcode + " " + value)
    if receive(process, opcode.encode() + b" ", time.monotonic() + 8) != opcode + " 1":
        raise RuntimeError(f"Core did not write fixture byte {address}")


def exercise(process, cwd, reload):
    if reload:
        if read_memory(process, "e000000") != "5A" or read_memory(process, "2000000") == "A6":
            raise RuntimeError("The new process did not reload SRAM independently from the state")
        send(process, "LOAD_STATE")
        deadline = time.monotonic() + 6
        while read_memory(process, "2000000") != "A6":
            if time.monotonic() >= deadline:
                raise RuntimeError("Loading the persisted state did not restore the EWRAM byte")
            time.sleep(0.05)
    else:
        write_memory(process, "e000000", "5A")
        write_memory(process, "2000000", "A6")
        send(process, "SAVE_STATE")
        deadline = time.monotonic() + 6
        while not (cwd / "advance-wars-2.state").is_file():
            if time.monotonic() >= deadline:
                raise RuntimeError("RetroArch did not write the state")
            time.sleep(0.05)
    send(process, "QUIT")


def timing(log):
    keys = ("FPS:", "Set audio input rate", "Period:", "Buffer size:", "Timings deviate",
            "synchronous audio driver")
    return [line for line in log.splitlines() if any(key in line for key in keys)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("candidate", "qemu", "guest", "firmware_lib", "output"):
        parser.add_argument(argument, type=lambda path: Path(path).resolve())
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    digest = subprocess.check_output(["sha256sum", "SHA256SUMS"], cwd=args.candidate, timeout=5).split()[0]
    if digest.decode() != MANIFEST_SHA256:
        parser.error("Use the frozen NG candidate from 388fa58")
    subprocess.run(["sha256sum", "--check", "--strict", "--status", "SHA256SUMS"],
                   cwd=args.candidate, check=True, timeout=15)
    args.output.mkdir(mode=0o700)
    sys.path.insert(0, str(args.candidate / "runtime"))
    import cloud_pilot as pilot

    content = args.output / "advance-wars-2.gba"
    fixture_rom(content)
    boot = args.output / "boot-id"
    boot_id = str(uuid4())
    boot.write_text(boot_id + "\n")
    credential = args.output / "selection"
    home = args.output / "state"
    home.mkdir(mode=0o700)
    alsa = args.output / "alsa-null.conf"
    alsa.write_text("pcm.!default { type null }\n")
    config = args.output / "headless.cfg"
    libs = ":".join(map(str, (args.guest / "lib", args.guest / "mali", args.candidate / "lib",
                               args.firmware_lib, args.firmware_lib / "pulseaudio")))

    def run(command, *, cwd, env, check=False):
        argv = [str(args.qemu), "-L", str(args.guest), "-E", "LD_LIBRARY_PATH=" + libs,
                "-E", f"ALSA_CONFIG_PATH={alsa}", command[0], "--verbose", *command[1:]]
        argv[argv.index("--appendconfig") + 1] += "|" + str(config)
        name = "reload-50hz" if reload else "write-default"
        log_path = args.output / (name + ".log")
        with log_path.open("wb") as log:
            with subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=log, bufsize=0,
                                  env={k: v for k, v in env.items() if k != "LD_LIBRARY_PATH"}) as process:
                try:
                    deadline = time.monotonic() + 12
                    while b"Detected SRAM savegame" not in log_path.read_bytes():
                        if process.poll() is not None or time.monotonic() >= deadline:
                            raise RuntimeError("The synthetic ROM did not initialize SRAM")
                        time.sleep(0.05)
                    exercise(process, cwd, reload)
                    result = process.wait(timeout=10)
                finally:
                    if process.poll() is None:
                        process.kill()
        return subprocess.CompletedProcess(argv, result)

    # Keep Cloud admission and the physical bind test out of this isolated run.
    with patch.object(pilot, "CONTENT", content), patch.object(pilot, "BOOT", boot), \
            patch.object(pilot, "CREDENTIAL", credential), patch.object(pilot, "verify_content"):
        for reload in (False, True):
            credential.write_text(json.dumps(pilot.selection(boot_id, str(uuid4()))))
            config.write_text('video_driver = "null"\nvideo_context_driver = ""\n'
                              'input_driver = "null"\ninput_joypad_driver = "null"\n'
                              'stdin_cmd_enable = "true"\n'
                              + ('video_refresh_rate = "50"\n' if reload else ""))
            if pilot.launch(args.candidate, str(home), run=run):
                raise RuntimeError("RetroArch failed")
    workspace, = (home / "personal").iterdir()
    sram, state = (workspace / ("advance-wars-2" + suffix) for suffix in (".srm", ".state"))
    if (workspace.name != WORKSPACE_KEY or sram.read_bytes()[:1] != b"\x5a"
            or any(stat.S_IMODE(path.stat().st_mode) != 0o600 for path in (sram, state))):
        raise RuntimeError("Unexpected workspace or persisted SRAM marker")
    print(f"PASS LAB SRAM_WRITE SRAM_RELOAD SAVESTATE_WRITE SAVESTATE_RELOAD workspace={workspace.name}")
    for log in sorted(args.output.glob("*.log")):
        contents = re.sub(r"\x1b\[[0-9;]*m", "", log.read_text(errors="replace"))
        print(log.name, *timing(contents), sep="\n")


if __name__ == "__main__":
    main()
