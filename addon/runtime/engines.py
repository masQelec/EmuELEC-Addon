"""Reviewed system-to-engine rules. A catalogue never names executable paths."""

LIBRETRO = {
    "fceumm": ("fceumm", (".nes", ".fds")),
    "pcsx": ("pcsx_rearmed", (".cue", ".chd", ".m3u", ".pbp")),
    "snes9x": ("snes9x", (".sfc", ".smc")),
    "gambatte": ("gambatte", (".gb", ".gbc")),
    "genesis-plus-gx": ("genesis_plus_gx", (".md", ".gen", ".smd", ".bin", ".sms", ".gg", ".cue", ".chd")),
    "mgba": ("mgba", (".gba",)),
    "gpsp": ("gpsp", (".gba",)),
    "fbneo": ("fbneo", (".zip",)),
    "mame2003-plus": ("mame2003_plus", (".zip",)),
    "mame2010": ("mame2010", (".zip",)),
    "mednafen-pce-fast": ("mednafen_pce_fast", (".pce",)),
    "flycast": ("flycast", (".chd", ".gdi")),
    "ppsspp": ("ppsspp", (".iso", ".cso")),
    "picodrive": ("picodrive", (".32x", ".bin")),
    "melonds": ("melonds", (".nds",)),
    "mupen64plus-next": ("mupen64plus_next", (".n64", ".z64", ".v64")),
}
SYSTEM_ENGINES = {
    "nes": ("fceumm",), "psx": ("pcsx",), "snes": ("snes9x",),
    "gb": ("gambatte",), "gbc": ("gambatte",),
    "megadrive": ("genesis-plus-gx",), "segacd": ("genesis-plus-gx",), "mastersystem": ("genesis-plus-gx",),
    "gamegear": ("genesis-plus-gx",), "gba": ("mgba", "gpsp"), "arcade": ("fbneo",),
    "fbneo": ("fbneo",), "mame": ("mame2003-plus", "fbneo", "mame2010"),
    "neogeo": ("fbneo", "mame2010"), "mame2010": ("mame2010",),
    "pcengine": ("mednafen-pce-fast",),
    "dreamcast": ("flycast",), "psp": ("ppsspp",),
    "sega32x": ("picodrive",), "nds": ("melonds",), "n64": ("mupen64plus-next",),
}
STANDALONE = {}
GATED = {system: options[0] for system, options in SYSTEM_ENGINES.items()}
GATED.update({"ports": "native"})
SYSTEM_FORMATS = {system: set(LIBRETRO[options[0]][1]) for system, options in SYSTEM_ENGINES.items()}
SYSTEM_FORMATS.update({"megadrive": {".md", ".gen", ".smd", ".bin"},
                       "mastersystem": {".sms"}, "gamegear": {".gg"},
                       "segacd": {".cue", ".chd"}})
SYSTEM_FORMATS.update({"ports": {".native"}, **STANDALONE})

# Direct single-file content is a separate capability from engine availability.
# Dependency-bearing descriptors and arcade sets require a future closure contract.
REMOTE_SINGLE_EXCLUDED = {".fds", ".cue", ".m3u", ".zip", ".pbp"}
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
    if system not in {"arcade", "fbneo", "mame", "mame2010", "dreamcast", "segacd",
                      "psp", "sega32x", "nds", "n64", "neogeo"}
}
REMOTE_SINGLE_FORMATS = {system: formats for system, formats in REMOTE_SINGLE_FORMATS.items() if formats}

# Optional non-commercial development cores are visible to USB only when packaged.
MAME_SYSTEMS = {"mame": "cores/mame2003_plus_libretro.so",
                "mame2010": "cores/mame2010_libretro.so"}

PLATFORM_SYSTEMS = {"sega32x": "cores/picodrive_libretro.so",
                    "nds": "cores/melonds_libretro.so",
                    "n64": "cores/mupen64plus_next_libretro.so"}
PCE_SYSTEMS = {"pcengine": "cores/mednafen_pce_fast_libretro.so"}
DISC_SYSTEMS = {"dreamcast": "cores/flycast_libretro.so", "psp": "cores/ppsspp_libretro.so"}
OPTIONAL_SYSTEMS = {**MAME_SYSTEMS, **PLATFORM_SYSTEMS, **DISC_SYSTEMS, **PCE_SYSTEMS}


def installed_entries(entries, records):
    return tuple(entry for entry in entries if entry.source == "cloud"
                 or entry.system not in OPTIONAL_SYSTEMS or OPTIONAL_SYSTEMS[entry.system] in records)
