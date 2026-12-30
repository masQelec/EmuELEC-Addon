"""Private PortMaster adapter selection and EmulationStation catalog generation."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import struct
from xml.etree import ElementTree as XML

GAME_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
HDMI_MODES = {"50": "1080p50hz", "60": "1080p60hz"}
ABI = {(1, 40): "armhf", (2, 183): "aarch64"}
ABI_ORDER = ("aarch64", "armhf")


@dataclass(frozen=True)
class Variant:
    binary: str
    adapter: str
    sha256: str


@dataclass(frozen=True)
class Game:
    title: str
    folder: str
    variants: dict


@dataclass(frozen=True)
class Launch:
    game_id: str
    abi: str
    adapter: str
    content: Path
    binary: Path
    saves: Path
    shader_cache: Path
    controller_config: Path
    hdmi_mode: str | None


# Bundled registry. An ES catalog entry can select an ID and never supplies a
# binary, adapter, environment, arguments, or paths to the supervisor.
GALAXY_ID = "super-mario-galaxy"
GAMES = {
    GALAXY_ID: Game("Super Mario Galaxy", "smg", {
        "aarch64": Variant("galaxy.aarch64", "galaxy-0.1.15",
                           "50d70cc8d3a9588b24475bb102485960160b1712bffa28131f8e4d90760394bf"),
    }),
}


# R26 relinked the R25 engine for pause. Its bytes survive the authenticated
# R26 -> R27-B -> R28 -> R28-FIX NG package chain. FIX3 packaging MUST confirm
# the observed identity inside the independently pinned R28-FIX archive.
# Do not change GAMES: that registry authenticates original user content.
R25_PACKAGED_SHA256 = "9292636c9e9a77dfc0e842bc4297d13cba062559e0efb042c69c858edaca65f8"
R26_PACKAGED_SHA256 = "c596953b7bf64caf2ca7e12edd38e670ea2107d9507b7f8cae524db91fe60ad2"


def cloud_engine_release(game_id, target, abi, digest):
    """Fixed local execution identities, not an authority from a receipt/catalog."""
    if (game_id, target, abi) != (GALAXY_ID, "Amlogic-ng.arm", "aarch64"):
        return None
    return {
        GAMES[GALAXY_ID].variants["aarch64"].sha256: "ORIGINAL",
        R25_PACKAGED_SHA256: "R25",
        R26_PACKAGED_SHA256: "R26_PAUSE",
    }.get(digest)


@dataclass(frozen=True)
class ContentProfile:
    """Local adapter policy; Cloud cannot supply or extend these values."""
    markers: tuple[tuple[str, str], ...]
    roots: tuple[str, ...]
    marker: str
    targets: tuple[str, ...]

    @property
    def variants(self):
        return tuple(variant for _, variant in self.markers)


CLOUD_PROFILES = {
    GALAXY_ID: ContentProfile((("RMGE01 revision 0, setup 1", "RMGE01-r0-s1"),
                               ("RMGP01 revision 0, setup 1", "RMGP01-r0-s1")),
                             ("gamedata", "embedded"), "gamedata/.prepared",
                             ("Amlogic-ng.arm",)),
}


def native_identity(game_id, variant):
    profile = CLOUD_PROFILES.get(game_id)
    if profile is None or variant not in profile.variants:
        raise ValueError("Unregistered native data variant")
    return "np-" + hashlib.sha256((game_id + "\0" + variant).encode()).hexdigest()[:32]


def elf_abi(header):
    if len(header) < 52 or header[:4] != b"\x7fELF" or header[5:7] != b"\x01\x01":
        raise ValueError("Cabecera ELF incompatible")
    machine = struct.unpack_from("<H", header, 18)[0]
    abi = ABI.get((header[4], machine))
    if abi == "aarch64" and len(header) < 64:
        raise ValueError("Cabecera AArch64 incompleta")
    if abi == "armhf" and struct.unpack_from("<I", header, 36)[0] & 0x600 != 0x400:
        raise ValueError("El ELF ARM32 no declara EABI hard float")
    if abi is None:
        raise ValueError("ABI ELF fuera del catálogo")
    return abi


def checked_path(root, *components):
    path = root.joinpath(*components)
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError("Ruta no canónica en el port")
    return path


def select(game_id, ports, data, validated_abis, refresh="auto", registry=GAMES):
    if not GAME_ID.fullmatch(game_id) or game_id not in registry:
        raise ValueError("Port desconocido")
    if refresh != "auto" and refresh not in HDMI_MODES:
        raise ValueError("Modo HDMI fuera del catálogo")
    game = registry[game_id]
    abi = next((name for name in ABI_ORDER if name in validated_abis and name in game.variants), None)
    if abi is None:
        raise ValueError("El port carece de runtime validado en este dispositivo")
    variant = game.variants[abi]
    content = checked_path(ports, game.folder)
    binary = checked_path(content, variant.binary)
    with binary.open("rb") as stream:
        if elf_abi(stream.read(64)) != abi:
            raise ValueError("ABI ELF distinto del registro")
        stream.seek(0)
        if hashlib.file_digest(stream, "sha256").hexdigest() != variant.sha256:
            raise ValueError("SHA-256 del port distinto del registro")
    game_data = checked_path(data, game_id)
    return Launch(game_id, abi, variant.adapter, content, binary,
                  checked_path(game_data, "saves"), checked_path(game_data, "shadercache"),
                  checked_path(game_data, "controllers.json"), HDMI_MODES.get(refresh))


def entry_id(rom, catalog, registry=GAMES):
    """Treat the .native path in a launch request as untrusted data."""
    game_id = rom.stem
    if not GAME_ID.fullmatch(game_id) or game_id not in registry:
        raise ValueError("Identificador de port desconocido")
    if rom != checked_path(catalog, game_id + ".native") or not rom.is_file():
        raise ValueError("Entrada fuera del catálogo")
    return game_id


def catalog_xml(catalog, enabled, registry=GAMES):
    """Make ES metadata for ports that passed the local adapter gate."""
    root = XML.Element("gameList")
    catalog.mkdir(parents=True, exist_ok=True)
    for game_id in enabled:
        if not GAME_ID.fullmatch(game_id) or game_id not in registry:
            raise ValueError("Port desconocido")
        name = game_id + ".native"
        checked_path(catalog, name).touch(exist_ok=True)
        game = XML.SubElement(root, "game")
        XML.SubElement(game, "path").text = "./" + name
        XML.SubElement(game, "name").text = registry[game_id].title
    return XML.tostring(root, encoding="unicode")
