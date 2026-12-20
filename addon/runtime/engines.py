"""Reviewed system-to-engine rules. A catalogue never names executable paths."""

LIBRETRO = {
    "fceumm": ("fceumm", (".nes",)),
    "pcsx": ("pcsx_rearmed", (".cue", ".chd", ".m3u", ".pbp")),
    "snes9x": ("snes9x", (".sfc", ".smc")),
    "gambatte": ("gambatte", (".gb", ".gbc")),
    "genesis-plus-gx": ("genesis_plus_gx", (".md", ".gen", ".smd", ".bin", ".sms", ".gg")),
    "mgba": ("mgba", (".gba",)),
    "gpsp": ("gpsp", (".gba",)),
    "fbneo": ("fbneo", (".zip",)),
}
SYSTEM_ENGINES = {
    "nes": ("fceumm",), "psx": ("pcsx",), "snes": ("snes9x",),
    "gb": ("gambatte",), "gbc": ("gambatte",),
    "megadrive": ("genesis-plus-gx",), "mastersystem": ("genesis-plus-gx",),
    "gamegear": ("genesis-plus-gx",), "gba": ("mgba", "gpsp"), "arcade": ("fbneo",),
}
STANDALONE = {"psp": (".iso", ".cso")}
GATED = {system: options[0] for system, options in SYSTEM_ENGINES.items()}
GATED.update({"psp": "standalone", "ports": "native"})
SYSTEM_FORMATS = {system: set(LIBRETRO[options[0]][1]) for system, options in SYSTEM_ENGINES.items()}
SYSTEM_FORMATS.update({"ports": {".native"}, **STANDALONE})

# Direct single-file content is a separate capability from engine availability.
# Dependency-bearing descriptors and arcade sets require a future closure contract.
REMOTE_SINGLE_EXCLUDED = {".cue", ".m3u", ".zip", ".pbp"}
REMOTE_PLATFORM_FORMATS = {
    "gb": {".gb"}, "gbc": {".gbc"},
    "megadrive": {".md", ".gen", ".smd", ".bin"},
    "mastersystem": {".sms"}, "gamegear": {".gg"},
}
REMOTE_SINGLE_FORMATS = {
    system: {ext[1:] for ext in LIBRETRO[options[0]][1]
             if ext not in REMOTE_SINGLE_EXCLUDED
             and ext in REMOTE_PLATFORM_FORMATS.get(system, LIBRETRO[options[0]][1])}
    for system, options in SYSTEM_ENGINES.items()
    if system != "arcade"
}
REMOTE_SINGLE_FORMATS = {system: formats for system, formats in REMOTE_SINGLE_FORMATS.items() if formats}
