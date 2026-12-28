"""Per-run scene markers in the same monotonic clock as the render trace."""
import fcntl
import json
from pathlib import Path
import sys
import time

CASES = ("50-1", "60-1", "50-2", "60-2", "50-3", "60-3")
GAME_SECONDS = 45
PRE_GAME_SECONDS = 110
TRANSITIONS = {"launch": ("menu",), "menu": ("loading", "gameplay"),
               "loading": ("cinematic", "gameplay"), "cinematic": ("gameplay",),
               "gameplay": ()}
STAGE = Path(__file__).resolve().parent


def read_markers(stage, case):
    path = stage / f"{case}.phases.jsonl"
    if not path.exists():
        return []
    with path.open() as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        return [json.loads(row) for row in stream]


def mark(stage, case, phase):
    if case not in CASES:
        raise ValueError("Ronda desconocida")
    with (stage / f"{case}.phases.jsonl").open("a+") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        if (stage / "trial.current").read_text().strip() != case:
            raise ValueError("La ronda activa cambió")
        stream.seek(0)
        rows = [json.loads(row) for row in stream]
        last = rows[-1]["phase"] if rows else "launch"
        if phase not in TRANSITIONS[last]:
            raise ValueError(f"No se admite {last} → {phase}")
        row = {"phase": phase, "ns": time.monotonic_ns()}
        print(json.dumps(row), file=stream, flush=True)
        return row


if __name__ == "__main__":
    print(json.dumps(mark(STAGE, *sys.argv[1:])))
