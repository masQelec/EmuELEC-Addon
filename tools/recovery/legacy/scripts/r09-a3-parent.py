"""Prove the disposable unfiltered parent keeps its own policy."""
import ctypes
import socket
import subprocess
import sys

prctl = ctypes.CDLL(None, use_errno=True).prctl
def state():
    return prctl(21, 0, 0, 0, 0), prctl(39, 0, 0, 0, 0)
baseline = state()
assert baseline == (0, 1), baseline
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM):
    pass
subprocess.run([sys.argv[1], "--probe"], check=True, timeout=5)
assert state() == baseline
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM):
    pass
print("PASS parent seccomp=0 and NNP=1 unchanged, AF_INET creation unaffected")
