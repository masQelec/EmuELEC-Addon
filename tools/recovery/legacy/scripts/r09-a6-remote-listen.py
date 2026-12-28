"""Observe KodiELEC remote input without grabbing devices or sending events."""
import os
from pathlib import Path
import selectors
import socket
import struct
import time

session = selectors.DefaultSelector()
event = struct.Struct("@llHHi")
for item in sorted(Path("/dev/input").glob("event[0-7]")):
    try:
        fd = os.open(item, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        name = (Path("/sys/class/input") / item.name / "device/name").read_text().strip()
        session.register(fd, selectors.EVENT_READ, ("evdev", name))
    except OSError as error:
        print(item, error, flush=True)
lirc = socket.socket(socket.AF_UNIX)
try:
    lirc.connect("/run/lirc/lircd")
    lirc.setblocking(False)
    session.register(lirc, selectors.EVENT_READ, ("lircd", "lircd"))
except OSError as error:
    print("lircd", error, flush=True)

print("READY, 55 s", flush=True)
end = time.monotonic() + 55
while time.monotonic() < end:
    for key, _ in session.select(timeout=max(0, end - time.monotonic())):
        method, name = key.data
        try:
            if method == "evdev":
                for _, _, kind, code, value in event.iter_unpack(os.read(key.fd, event.size * 16)):
                    if kind == 1 and value in (0, 1):
                        print(method, name, code, value, flush=True)
            else:
                data = lirc.recv(4096)
                if data:
                    for line in data.decode(errors="replace").splitlines():
                        fields = line.split()
                        if len(fields) == 4:
                            print(method, fields[2], fields[1], flush=True)
                else:
                    session.unregister(lirc)
        except (BlockingIOError, OSError):
            continue
