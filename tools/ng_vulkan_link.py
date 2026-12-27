"""Reproduce the physically exercised VK18B7 private glibc link, with the R24 menu."""
import os
from pathlib import Path
import shlex
import subprocess
import sys


def link_command(lines, cc, cxx, crt, libraries, output, gcc_file):
    commands = []
    for line in lines.splitlines():
        try:
            args = shlex.split(line)
        except ValueError:
            continue
        if args and args[0] in (cc, cxx) and "-o" in args and args[args.index("-o") + 1:] and args[args.index("-o") + 1] == "retroarch":
            commands.append(args)
    if len(commands) != 1:
        raise ValueError(f"Expected one RetroArch link command, found {len(commands)}")
    args = commands[0]
    driver = args[0]
    result = [driver, "-nostartfiles", "-nodefaultlibs", "-no-pie",
              str(crt / "crt1.o"), str(crt / "crti.o"), gcc_file(driver, "crtbegin.o"),
              "-L" + str(libraries), "-Wl,-rpath-link," + str(libraries)]
    skip = {"-lc", "-lm", "-lrt", "-ldl", "-lpthread", "-lstdc++", "-lgcc", "-lgcc_s", "-pie"}
    i = 1
    while i < len(args):
        arg = args[i]
        if arg == "-o":
            result.extend(("-o", str(output)))
            i += 2
            continue
        if arg not in skip:
            result.append(arg)
        i += 1
    result.extend(str(libraries / n) for n in ("libstdc++.so.6", "libm.so.6", "libdl.so.2",
                  "libpthread.so.0", "librt.so.1", "libgcc_s.so.1"))
    result.extend(("-lgcc", str(libraries / "libc.so.6"), str(crt / "libc_nonshared.a"),
                   str(libraries / "ld-linux-aarch64.so.1"), gcc_file(driver, "crtend.o"),
                   str(crt / "crtn.o")))
    return result


def gcc_file(driver, name):
    result = subprocess.check_output([driver, "-print-file-name=" + name], text=True).strip()
    if not Path(result).is_file():
        raise ValueError("Missing GCC startup object: " + name)
    return result


if __name__ == "__main__":
    log, glibc, libraries, output = map(Path, sys.argv[1:])
    command = link_command(log.read_text(), os.environ["CC"], os.environ["CXX"],
                           glibc / "usr/lib64", libraries, output, gcc_file)
    output.with_suffix(".link.txt").write_text(shlex.join(command) + "\n")
    subprocess.run(command, check=True)
