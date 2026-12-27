"""Conservative admission floor for the existing runtime filesystem.

This is not a reservation or an estimate of all engine allocations.
Never delete files or prevent persistence/recovery to satisfy the floor.
"""
import os


def require_space(path, minimum, *, statvfs=os.statvfs):
    info = statvfs(path)
    available = info.f_bavail * info.f_frsize
    if available < minimum or (info.f_files and info.f_favail == 0):
        raise ValueError(
            "Espacio temporal insuficiente: "
            f"{available // (1024 * 1024)} MiB libres; "
            f"mínimo {minimum // (1024 * 1024)} MiB. "
            "Libera espacio temporal antes de iniciar el juego."
        )
    return available
