"""Resolve an opaque ES selection within the existing R09 handoff."""
from dataclasses import replace
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as XML

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).absolute().parent))

from editorial import durable_replace
from path_trust import descriptor_mount
from storage import (SOURCE_PREFERENCES, USB_PROTECTION, local_source, observed_block_devices,
                         observed_mounts, resolve_usb, validate_source_preferences)
from library import combine, file_under, references
from native_library import unify, personal_entry, legacy_token
from profiles import directory, read_profile, state_directory
from engines import GATED, LIBRETRO, STANDALONE, SYSTEM_ENGINES, SYSTEM_FORMATS, OPTIONAL_SYSTEMS, installed_entries

TOKEN = re.compile(r"[a-f0-9]{64}")
ABI = {"Amlogic-ng.arm": (1, 40), "Amlogic-ne.aarch64": (2, 183)}



def local_phase(phase):
    if os.environ.get("MASQELEC_KODIELEC_MODE") and os.environ.get("MASQELEC_CATALOG"):
        from arcade_progress import Display
        Display(Path(__file__).absolute().parents[1] / "resources").show(phase, None)


def key_for(entry):
    return hashlib.sha256(entry.key.encode()).hexdigest()


def elf(path, expected):
    with path.open("rb") as stream:
        header = stream.read(64)
    if (len(header) < 52 or header[:4] != b"\x7fELF" or header[5:7] != b"\x01\x01"
            or (header[4], struct.unpack_from("<H", header, 18)[0]) != expected):
        raise ValueError("Incompatible engine ABI")
    if expected[0] == 1 and struct.unpack_from("<I", header, 36)[0] & 0x600 != 0x400:
        raise ValueError("Incompatible ARM floating point ABI")


def artifacts(root, records, name, abi=None):
    if name not in records:
        raise ValueError("Engine dependency unavailable")
    path = file_under(root, root / name)
    info = path.stat()
    if info.st_mode & 0o022:
        raise ValueError("Engine dependency is writable by other users")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != records[name]:
        raise ValueError("Engine integrity mismatch")
    if abi:
        elf(path, abi)
    return path


def sources(settings, admitted, *, mounts=None, devices=None, protection=None):
    mounts = observed_mounts() if mounts is None else mounts
    if admitted == "LOCAL":
        # Legacy IPC identifier is not a visible ROM library.
        return ()
    if admitted == "USB":
        uuids = settings.get("usb_uuids", [])
        if not isinstance(uuids, list) or not all(isinstance(item, str) and item for item in uuids):
            raise ValueError("Invalid USB selection")
        return resolve_usb(observed_block_devices(mounts=mounts, protection=protection) if devices is None else devices,
                           mounts, enabled=True,
                           selectors=tuple({"uuid": uuid} for uuid in uuids),
                           folder=settings.get("usb_rom_root", "roms"),
                           common_layout=settings.get("common_layout", False))
    raise ValueError("CLOUD_RESOURCE_UNVERIFIED")


def select(entries, token, *, mixed=False):
    if not TOKEN.fullmatch(token):
        raise ValueError("Invalid launch marker")
    for entry in entries:
        if key_for(entry) != token:
            continue
        if entry.key.startswith("np-") and entry.source == "cloud" and not cloud_launchable(entry):
            raise ValueError("NATIVE_CLOUD_HOLD")
        if entry.source == "cloud" and mixed:
            return entry
        if entry.source == "cloud" or entry.strategy == "CLOUD_RESOURCE_UNVERIFIED":
            raise ValueError("CLOUD_RESOURCE_UNVERIFIED")
        if entry.available:
            return entry
    raise ValueError("Game or source unavailable")


def cloud_launchable(entry):
    # The root-owned session projection and token bridge determine the
    # actual eligible format, engine, ROMset and reservation, not the UI.
    return entry.source == "cloud" and (entry.strategy == "REMOTE_READ" or
            (entry.system == "gba" and entry.strategy == "LOCAL_PREPARATION"))


def private_workspace(home, token):
    for name in ("personal", f"personal/{token}"):
        target = home / name
        target.mkdir(mode=0o700, exist_ok=True)
        directory(target, home)
    return target


def consume_marker(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise ValueError("Untrusted R09 launch request")
        raw = stream.read(66)
    current = path.lstat()
    if (info.st_dev, info.st_ino) != (current.st_dev, current.st_ino):
        raise ValueError("R09 launch request changed")
    path.unlink()
    token = raw.decode("ascii").removesuffix("\n")
    if not TOKEN.fullmatch(token) or raw != (token + "\n").encode():
        raise ValueError("Malformed R09 launch request")
    return token


def usb_capabilities(available, credential):
    """Use the supervisor's admitted write capability, not sandbox mount flags."""
    writable = credential.get("writable", {}) if credential else {}
    if not isinstance(writable, dict):
        raise ValueError("Invalid USB persistence capabilities")
    return tuple(replace(source, readonly=not (
        source.volume is not None and writable.get(source.identity) == str(source.volume)))
        if source.identity.startswith("usb-") else source for source in available)


def local_game(entry, source, home, root, engine_plan, profile, *, run=subprocess.run, native=None,
               runtime_dir=None, usb_credential=None):
    """Run a packaged driver in the current R09 cgroup, using argv only."""
    if entry.source != source.identity or entry.source == "cloud" or not entry.available:
        raise ValueError("Selected resource no longer belongs to the admitted source")
    usb = source.identity.startswith("usb-")
    if usb and runtime_dir is None:
        raise ValueError("Falta el espacio temporal de la biblioteca USB")
    if usb:
        directory(runtime_dir, runtime_dir)
        with tempfile.TemporaryDirectory(dir=runtime_dir, prefix="emuelec-usb-") as scratch:
            boundary = Path(scratch)
            workspace = private_workspace(boundary, key_for(entry))
            personal = None
            content = entry.path
            if entry.system == "gba" and entry.path.suffix.lower() == ".gba":
                try:
                    os.close(os.open(content, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK))
                except PermissionError:
                    from usb_persistence import Personal

                    if usb_credential is None:
                        raise ValueError("La ROM USB GBA requiere el broker de lectura")
                    content = boundary / "content.gba"
                    Personal(usb_credential, source.identity, entry.system, key_for(entry)).load_gba(content)
                    print("R15 USB_GBA_READ_OK", flush=True)
            if not source.readonly:
                from usb_persistence import Personal

                if usb_credential is None:
                    raise ValueError("El almacenamiento personal del USB no está disponible")
                personal = Personal(usb_credential, source.identity, entry.system, key_for(entry))
                personal.load(workspace)
                try:
                    selected = read_profile(workspace / "game-profile.json", boundary)
                except FileNotFoundError:
                    selected = {}
                if not isinstance(selected, dict) or selected.keys() - {"engine", "bios", "bios_sha256", "refresh"}:
                    raise ValueError("Configuración particular USB inválida")
                profile = {**profile, **selected}
                if usb_credential.get("download_pilot") is True:
                    from download_personal import seed_from_origin
                    outcome = seed_from_origin(workspace, home, key_for(entry),
                                               profile.get("engine", GATED.get(entry.system)),
                                               usb_credential,
                                               staged_gba=entry.system == "gba" and content == boundary / "content.gba")
                    print("R29 USB SRAM=" + outcome, flush=True)
            status = launch_game(entry, source, home, root, engine_plan, profile, run, native,
                                 workspace, boundary, content=content)
            if status == 0 and personal is not None:
                local_phase("SAVING_GAME")
                if entry.system == "gba" and usb_credential.get("download_pilot") is True:
                    from download_personal import stamp_usb_engine, ENGINE_RECEIPT
                    # Remove stale provenance first; an ambiguous legacy pair
                    # must not accidentally authorize the previous engine.
                    (workspace / ENGINE_RECEIPT).unlink(missing_ok=True)
                    try:
                        stamp_usb_engine(workspace, profile.get("engine", GATED[entry.system]))
                    except (OSError, ValueError, RuntimeError):
                        print("R29 USB SRAM_ENGINE=UNVERIFIED", flush=True)
                personal.save(workspace)
            return status
    workspace = private_workspace(home, key_for(entry))
    return launch_game(entry, source, home, root, engine_plan, profile, run, native, workspace, home)


def launch_game(entry, source, home, root, engine_plan, profile, run, native, workspace, boundary, *, content=None):
    abi = ABI[engine_plan["platform"]]
    records = engine_plan["sha256"]
    engine = profile.get("engine", GATED.get(entry.system))
    readonly_usb = source.identity.startswith("usb-") and source.readonly
    if readonly_usb and engine not in SYSTEM_ENGINES.get(entry.system, ()):
        raise ValueError("Este juego requiere un USB con escritura")
    if engine == "native" and entry.system == "ports" and native:
        # The existing PortMaster/native registry owns executable, ABI and controller policy.
        file_under(source.library or source.roms, entry.path)
        local_phase("LAUNCHING")
        return native(entry, profile, workspace)
    if engine == "standalone" and entry.system in STANDALONE:
        if entry.path.suffix.lower() not in STANDALONE[entry.system]:
            raise ValueError("Unsupported standalone content")
        binary = artifacts(root, records, f"bin/standalone/{entry.system}", abi)
        command = [str(binary), str(file_under(source.roms, entry.path))]
    elif engine in SYSTEM_ENGINES.get(entry.system, ()):
        if (entry.path.suffix.lower() not in LIBRETRO[engine][1]
                or entry.path.suffix.lower() not in SYSTEM_FORMATS[entry.system]):
            raise ValueError("Unsupported Libretro content")
        binary = artifacts(root, records, "bin/retroarch", abi)
        core = LIBRETRO[engine][0] + "_libretro.so"
        library = artifacts(root, records, "cores/" + core, abi)
        config_name = "config/pcsx.cfg" if engine == "pcsx" else "config/nes.cfg"
        cfg = artifacts(root, records, config_name)
        references(source, entry.path)
        if entry.path.suffix.lower() == ".m3u":
            fd = os.open(entry.path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as stream:
                raw = stream.read(65537)
            if len(raw) > 65536:
                raise ValueError("Playlist exceeds the accredited PCSX limits")
            rows = [line.strip() for line in raw.decode("utf-8-sig").splitlines()
                    if line.strip() and not line.startswith("#")]
            if not 2 <= len(rows) <= 8 or any(len(row.encode()) > 1022 for row in rows):
                raise ValueError("Playlist exceeds the accredited PCSX limits")
        command = [str(binary), "--config", str(cfg), "-L", str(library)]
    else:
        raise ValueError("Engine unavailable or mismatched")

    environment = {**os.environ, "HOME": str(workspace), "XDG_DATA_HOME": str(workspace),
                   "XDG_CONFIG_HOME": str(workspace), "LD_LIBRARY_PATH": str(root / "lib")}
    for variable in ("LD_PRELOAD", "LD_AUDIT", "GLIBC_TUNABLES"):
        environment.pop(variable, None)
    if engine == "standalone":
        local_phase("LAUNCHING")
        return run(command, cwd=workspace, env=environment, check=False).returncode
    return retroarch(command, entry.path if content is None else content, workspace, home, environment, engine, profile, run,
                     library=(source.library or source.volume) if source.identity.startswith("usb-") else home,
                     workspace_root=boundary, portable=boundary != home, asset_root=root, asset_records=records,
                     video_selection=(entry.system, key_for(entry)), local_progress=True)


# Known retail BIOS fingerprints from the Libretro core documentation.
# MD5 identifies compatible dumps, not authenticity of an untrusted source.
GBA_BIOS = {"gba_bios.bin": (16384, "a860e8c0b6d573d191e4ec7db1b1e4f6")}
BIOS_RULES = {
    "mgba": GBA_BIOS, "gpsp": GBA_BIOS,
    "fceumm": {"disksys.rom": (8192, "ca30b50f880eb660a320674ed365ef7a")},
    "flycast": {"dc/dc_boot.bin": (2097152, "e10c53c2f8b90bab96ead2d368858623")},
    "pcsx": {
        "scph5501.bin": (524288, "490f666e1afb15b7362b406ed1cea246"),
        "scph5502.bin": (524288, "32736f17079d0b2b7024407c39bd3050"),
        "scph5500.bin": (524288, "8dd7d5296a650fac7319bce665a6a53c"),
        "scph1001.bin": (524288, "924e392ed05558ffdb115408c263dccf"),
    },
}


def read_bios(root, name, size):
    """Read only from the selected library, without following links or submounts."""
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("Ruta de BIOS inválida")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        root_fd = os.open(root, flags)
        stack.callback(os.close, root_fd)
        mount = descriptor_mount(root_fd)
        parent = root_fd
        for part in ("bios", *parts[:-1]):
            parent = os.open(part, flags, dir_fd=parent)
            stack.callback(os.close, parent)
            if descriptor_mount(parent) != mount:
                raise ValueError("La BIOS está fuera de la biblioteca seleccionada")
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (descriptor_mount(stream.fileno()) != mount or not stat.S_ISREG(info.st_mode)
                    or info.st_size != size):
                raise ValueError(f"BIOS inválida: {name}")
            data = stream.read(size + 1)
            if len(data) != size:
                raise ValueError(f"BIOS incompleta: {name}")
            return data


def select_bios(engine, profile, library):
    """Remote launchers pass no library; only their admitted resources may be used."""
    rules = BIOS_RULES.get(engine, {})
    name = profile.get("bios")
    expected = profile.get("bios_sha256")
    if name is not None:
        if not isinstance(name, str) or name not in rules:
            raise ValueError("BIOS no compatible con el núcleo")
        if not isinstance(expected, str) or not TOKEN.fullmatch(expected):
            raise ValueError("Falta SHA-256 de la BIOS seleccionada")
    elif expected is not None:
        raise ValueError("Falta el nombre de la BIOS seleccionada")
    if library is not None:
        for candidate in (name,) if name is not None else rules:
            size, fingerprint = rules[candidate]
            try:
                data = read_bios(library, candidate, size)
            except FileNotFoundError:
                if name is not None:
                    raise ValueError(f"Falta la BIOS {name} en la biblioteca seleccionada")
                continue
            if (hashlib.md5(data, usedforsecurity=False).hexdigest() != fingerprint
                    or expected is not None and hashlib.sha256(data).hexdigest() != expected):
                raise ValueError(f"BIOS no válida: {candidate}")
            return candidate, data
    if name is not None or engine == "gpsp":
        raise ValueError("Falta una BIOS válida en la biblioteca seleccionada")
    return None


# Each group is optional as a whole; partial sets must not reach a core.
BIOS_GROUPS = {
    "segacd": {
        "bios_CD_E.bin": (131072, "e66fa1dc5820d254611fdcdba0662372"),
        "bios_CD_J.bin": (131072, "278a9397d192149e84e820ac621a8edd"),
        "bios_CD_U.bin": (131072, "2efd74e3232ff260e371b99f84024f7f"),
    },
    "melonds": {
        "bios7.bin": (16384, "df692a80a5b1bc90728bc3dfc76cd948"),
        "bios9.bin": (4096, "a392174eb3e572fed6447e956bde4b25"),
        "firmware.bin": (262144, "e45033d9b0fa6b0de071292bba7c9d13"),
    },
}


def select_bios_files(engine, profile, library):
    group = BIOS_GROUPS.get(engine)
    if group is None:
        selected = select_bios(engine, profile, library)
        return () if selected is None else (selected,)
    if profile.get("bios") is not None or profile.get("bios_sha256") is not None:
        raise ValueError("Este núcleo requiere un conjunto de BIOS")
    if library is None:
        return ()
    selected, missing = [], []
    for name, (size, fingerprint) in group.items():
        try:
            data = read_bios(library, name, size)
        except FileNotFoundError:
            missing.append(name)
            continue
        if hashlib.md5(data, usedforsecurity=False).hexdigest() != fingerprint:
            raise ValueError(f"BIOS no válida: {name}")
        selected.append((name, data))
    if selected and missing:
        raise ValueError("Conjunto de BIOS incompleto: " + ", ".join(missing))
    return tuple(selected)


def retroarch(command, content, workspace, home, environment, engine, profile, run, *, library=None,
              workspace_root=None, portable=False, asset_root=None, asset_records=None,
              approved_bios=None, video_selection=None, local_progress=False):
    """Give the core only the BIOS admitted for this game, never stale copies."""
    is_fds = engine == "fceumm" and content is not None and Path(content).suffix.lower() == ".fds"
    is_segacd = engine == "genesis-plus-gx" and content is not None and Path(content).suffix.lower() in {".cue", ".chd"}
    if approved_bios is not None:
        if library is not None:
            raise ValueError("Las BIOS técnicas Cloud no pueden mezclarse con la biblioteca")
        selected = approved_bios
    elif is_segacd:
        selected = select_bios_files("segacd", profile, library)
        if not selected:
            raise ValueError("Faltan las BIOS regionales de Mega CD")
    elif engine == "fceumm" and not is_fds and not profile.get("bios") and not profile.get("bios_sha256"):
        selected = ()
    else:
        selected = select_bios_files(engine, profile, library)
    if is_fds and not selected:
        raise ValueError("Falta la BIOS disksys.rom para Famicom Disk System")
    directory(workspace, workspace_root or home)
    with tempfile.TemporaryDirectory(dir=workspace, prefix="bios-") as temporary:
        bios = Path(temporary)
        for name, data in selected:
            (bios / name).parent.mkdir(parents=True, exist_ok=True)
            durable_replace(bios / name, data)
            if hashlib.sha256((bios / name).read_bytes()).digest() != hashlib.sha256(data).digest():
                raise ValueError("Falló la copia de la BIOS")
        if engine == "ppsspp":
            prefix = "system/PPSSPP/"
            records = asset_records or {}
            if asset_root is None or prefix + "compat.ini" not in records:
                raise ValueError("Faltan los recursos PPSSPP verificados")
            for name in sorted(records):
                if name.startswith(prefix):
                    relative = Path(name).relative_to("system")
                    if ".." in relative.parts:
                        raise ValueError("Ruta de recurso PPSSPP inválida")
                    target = bios / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    durable_replace(target, artifacts(asset_root, records, name).read_bytes())
        pause_asset = None
        if asset_root is not None and asset_records is not None:
            from native_i18n import profile_language, asset_language
            locale = asset_language(profile_language(home))
            name = f"resources/locale/{locale}/pause-menu.mask"
            if name in asset_records:
                pause_asset = artifacts(asset_root, asset_records, name)
        return run_retroarch(command, content, workspace, environment, run, bios,
                             workspace_root or home, portable, home=home,
                             video_selection=video_selection, local_progress=local_progress,
                             engine=engine, pause_asset=pause_asset,
                             asset_root=asset_root, asset_records=asset_records)


def broker_gba_save_paths(workspace):
    """Match the actual staged ROM basename without losing older portable saves."""
    from shutil import copyfileobj

    # RetroArch on NG writes content.srm/content.state for the broker's content.gba.
    # An existing content save is authoritative; never replace it with a legacy copy.
    for source in sorted(workspace.glob("game.*")):
        suffix = source.name.removeprefix("game")
        if not (suffix == ".srm" or re.fullmatch(r"\.state(?:[0-9]+|\.auto)?", suffix)):
            continue
        target = workspace / ("content" + suffix)
        if os.path.lexists(target):
            continue
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.getuid() or info.st_size > 128 * 1024**2):
                raise ValueError("Invalid legacy portable save")
            target_fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            with os.fdopen(target_fd, "wb") as output:
                copyfileobj(stream, output)
    return workspace / "content.srm", workspace / "content.state"


# Exact option keys/values of the pinned Mupen64Plus-Next 222acbd core.
# Leave DYNAREC, HLE, GLideN64, framebuffer emulation and game timing
# at their existing defaults; reduce graphics workload only.
N64_DEFAULT_OPTIONS = (
    'mupen64plus-43screensize = "320x240"\n'
    'mupen64plus-169screensize = "640x360"\n'
    'mupen64plus-EnableNativeResFactor = "1"\n'
    'mupen64plus-HybridFilter = "False"\n'
)


def n64_core_options(workspace, workspace_root):
    """Seed an isolated, user-editable core options file once per game."""
    directory(workspace, workspace_root)
    path = workspace / "retroarch-core-options.cfg"
    created = False
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        created = True
    except FileExistsError:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        parent_fd = os.open(workspace, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            same_mount = descriptor_mount(fd) == descriptor_mount(parent_fd)
        finally:
            os.close(parent_fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1
                or info.st_size > 65536 or not same_mount
                or not os.path.samestat(info, path.lstat())):
            raise ValueError("Unsafe N64 core options file")
        if created:
            with os.fdopen(fd, "w", encoding="ascii", closefd=False) as output:
                output.write(N64_DEFAULT_OPTIONS)
                output.flush()
                os.fsync(output.fileno())
    except BaseException:
        if created:
            try:
                if os.path.samestat(os.fstat(fd), path.lstat()):
                    path.unlink()
            except FileNotFoundError:
                pass
        raise
    finally:
        os.close(fd)
    print("R21 N64_PROFILE core_options=" + ("seeded" if created else "existing"), flush=True)
    return path


def graphics_launch(command, environment, requested, engine, selection, root, records, pause_asset):
    from graphics_policy import resolve
    from vulkan_runtime import (ENGINE, NG, NG_CORE, NG_LOADER, NG_MALI, eligible, environment_for, firmware_mali,
                                validate, physical_display, private_library_path)
    command = list(command)
    environment = environment_for(environment)
    if requested != "vulkan":
        # Auto is deliberately GLES until the experimental device gate passes.
        return command, environment, resolve(requested)[0]
    renderer = "gles"
    reason = "platform-or-engine"
    if root is not None and records is not None and selection is not None:
        platform = (root / "platform.txt").read_text().strip() if (root / "platform.txt").is_file() else ""
        if eligible(platform, selection[0], engine):
            reason = "missing-experimental-engine"
            if validate(root, records, platform, artifacts):
                # Disallow a test launch that would lose the configured independent menu.
                reason = "pause-controller-or-display"
                if pause_asset is not None and environment.get("MASQELEC_PAUSE_HOTKEYS") and physical_display():
                    private = platform == NG
                    mali = (artifacts(root, records, NG_MALI, (2, 183))
                            if private else firmware_mali(elf))
                    reason = "firmware-egl"
                    if mali is not None:
                        if private:
                            # Replace executable AND core together; never pass ARM32 to ARM64.
                            if command.count("-L") != 1 or command.index("-L") + 1 >= len(command):
                                raise ValueError("Invalid private Libretro command")
                            command[command.index("-L") + 1] = str(root / NG_CORE)
                            command[0] = str(root / ENGINE)
                            command = [str(root / NG_LOADER), "--inhibit-cache",
                                       "--library-path", private_library_path(root), *command]
                        else:
                            command[0] = str(root / ENGINE)
                        environment = environment_for(environment, root, mali, private=private)
                        renderer, reason = resolve(requested, available=("gles", "vulkan"))
    if renderer != "vulkan":
        print(f"R23 GRAPHICS requested={requested} effective=none reason={reason}", flush=True)
        resolve(requested, available=("gles",))
    print(f"R23 GRAPHICS requested={requested} effective={renderer} reason={reason}", flush=True)
    return command, environment, renderer


def run_retroarch(command, content, workspace, environment, run, bios, workspace_root, portable, *,
                  home=None, video_selection=None, local_progress=False, engine=None, pause_asset=None,
                  asset_root=None, asset_records=None):
    remaps = workspace / "remaps"
    remaps.mkdir(mode=0o700, exist_ok=True)
    directory(remaps, workspace_root)
    profile_home = home if home is not None else workspace_root
    captures = (workspace if portable else profile_home) / "screenshots"
    captures.mkdir(mode=0o700, exist_ok=True)
    directory(captures, workspace_root if portable else profile_home)
    if any(char in str(workspace) + str(captures) for char in '\r\n"\\'):
        raise ValueError("Workspace cannot be expressed as a RetroArch setting")
    core_options = n64_core_options(workspace, workspace_root) if engine == "mupen64plus-next" else None
    from native_i18n import profile_language, retroarch_language
    language = retroarch_language(profile_language(profile_home))
    with tempfile.NamedTemporaryFile(mode="w", dir=workspace, suffix=".cfg") as extra:
        extra.write(f'system_directory = "{bios}"\n'
                    f'savefile_directory = "{workspace}"\nsavestate_directory = "{workspace}"\n'
                    f'input_remapping_directory = "{remaps}"\n'
                    'savefiles_in_content_dir = "false"\nsavestates_in_content_dir = "false"\n'
                    'config_save_on_exit = "false"\nnetwork_cmd_enable = "false"\n'
                    f'user_language = "{language}"\n'
                    'sort_savefiles_enable = "false"\nsort_savestates_enable = "false"\n'
                    'input_menu_toggle_gamepad_combo = "4"\ninput_quit_gamepad_combo = "0"\n'
                    'quit_press_twice = "true"\n')
        environment = dict(environment)
        environment.pop("MASQELEC_R23_MENU", None)
        environment.pop("SDL_GAMECONTROLLERCONFIG", None)
        environment.pop("MASQELEC_PAUSE_ASSET", None)
        environment.pop("MASQELEC_PAUSE_HOTKEYS", None)
        from pause_theme import ENV, SKIN_ENV
        environment.pop(ENV, None)
        environment.pop(SKIN_ENV, None)
        if pause_asset is not None:
            from controller_profiles import optional_pause_hotkeys
            hotkeys = optional_pause_hotkeys(profile_home)
            if hotkeys:
                environment["MASQELEC_PAUSE_ASSET"] = str(pause_asset)
                environment["MASQELEC_PAUSE_HOTKEYS"] = hotkeys

        if core_options is not None:
            extra.write(f'core_options_path = "{core_options}"\n')
        # USB captures travel with the save archive; Cloud captures remain private locally.
        extra.write(f'screenshot_directory = "{captures}"\n')
        from retro_preferences import load, native_values, launch_directives
        try:
            legacy = load(profile_home)
        except (OSError, ValueError):
            legacy = {}
            print("EmuELEC: preferencias RetroArch no válidas", flush=True)
        try:
            native = native_values(profile_home, *video_selection) if video_selection else {}
        except (OSError, ValueError):
            native = {}
            print("EmuELEC: preferencias de vídeo ES no válidas", flush=True)
        extra.write(launch_directives(legacy, native))
        command, environment, renderer = graphics_launch(
            command, environment, native.get("renderer", "auto"), engine,
            video_selection, asset_root, asset_records, pause_asset)
        if renderer == "vulkan":
            from vulkan_runtime import NG_LOADER, private_dependency_check
            if asset_root is not None and command[0] == str(asset_root / NG_LOADER):
                private_dependency_check(asset_root, asset_records, environment)
            extra.write('video_driver = "vulkan"\nvideo_context_driver = "khr_display"\n'
                        'video_threaded = "false"\n')
        extra.flush()
        save, state = workspace / "game.srm", workspace / "game.state"
        broker_gba = portable and content is not None and Path(content).name == "content.gba"
        if broker_gba:
            save, state = broker_gba_save_paths(workspace)
            print(f"R15 USB_GBA_SRAM_LOAD {save.name} bytes={save.stat().st_size if save.is_file() else 0}",
                  flush=True)
        command += ["--appendconfig", extra.name, "--save", str(save),
                    "--savestate", str(state)]
        if content is not None:
            command.append(str(content))
        if local_progress:
            local_phase("LAUNCHING")
        status = run(command, cwd=workspace, env=environment, check=False).returncode
        if broker_gba and status == 0:
            print(f"R15 USB_GBA_SRAM_EXIT {save.name} bytes={save.stat().st_size if save.is_file() else 0}",
                  flush=True)
        return status


def native_launcher(root, home, source, plan, *, run=subprocess.run):
    """Offer the existing R12 recipe only when its reviewed adapter is installed."""
    if not (plan.get("ports") or plan.get("native_abis")):
        return None
    import native_registry as registry
    from native_prepared import resolve

    def launch(entry, profile, workspace):
        if profile.get("refresh", "auto") != "auto":
            raise ValueError("HDMI changes require the R12 supervisor profile")
        # A .native entry names an existing registration. It never names a command.
        if entry.path.stem in plan.get("ports", {}):
            abi = ABI[plan["platform"]]
            def verified(path, *, executable=False):
                return artifacts(root, plan["sha256"], path, abi if executable else None)
            recipe = resolve(entry.path, source.library or source.roms, plan["ports"], verified)
            env = {**os.environ, "HOME": str(workspace), "XDG_DATA_HOME": str(workspace),
                   "XDG_CONFIG_HOME": str(workspace), "XDG_CACHE_HOME": str(workspace / "cache"),
                   "LD_LIBRARY_PATH": os.pathsep.join(map(str, (*recipe.libraries, root / "lib")))}
            for variable in ("LD_PRELOAD", "LD_AUDIT", "GLIBC_TUNABLES"):
                env.pop(variable, None)
            if recipe.core is not None:
                binary = verified("bin/retroarch", executable=True)
                config = verified("config/nes.cfg")
                return retroarch([str(binary), "--config", str(config), "-L", str(recipe.core)],
                                 recipe.content, workspace, home, env, "port", {}, run,
                                 video_selection=(entry.system, key_for(entry)), local_progress=True)
            (workspace / "cache").mkdir(mode=0o700, exist_ok=True)
            directory(workspace / "cache", workspace)
            if recipe.content is not None:
                saves = workspace / "saves"
                saves.mkdir(mode=0o700, exist_ok=True)
                directory(saves, workspace)
                arguments = ["-iwad", str(recipe.content), "-savedir", str(saves)]
            else:
                arguments = []
            return run([str(recipe.executable), *arguments], cwd=workspace, env=env, check=False).returncode
        if not plan.get("native_abis"):
            raise ValueError("R12 adapter unavailable for this port")
        game_id = registry.entry_id(entry.path, source.system_directory("ports"))
        for path in (workspace / "saves", workspace / "shadercache"):
            path.mkdir(mode=0o700, exist_ok=True)
            directory(path, workspace)
        data = directory(home / "native", home)
        ports = directory(home / "native-content", home)
        native = registry.select(game_id, ports, data, plan["native_abis"])
        abi = (2, 183) if native.abi == "aarch64" else (1, 40)
        adapter = artifacts(root, plan["sha256"], "bin/native/" + native.adapter, abi)
        environment = {**os.environ, "HOME": str(workspace), "XDG_DATA_HOME": str(workspace),
                       "LD_LIBRARY_PATH": str(root / "lib" / native.abi)}
        for variable in ("LD_PRELOAD", "LD_AUDIT", "GLIBC_TUNABLES"):
            environment.pop(variable, None)
        command = [str(adapter), str(native.binary), str(native.content),
                   str(workspace / "saves"), str(workspace / "shadercache"), str(native.controller_config)]
        return run(command, cwd=workspace, env=environment, check=False).returncode

    return launch


def catalog_entries(available, settings, *, c13_view=None, engine_records=None):
    """Combine the admitted local snapshot and an already verified C13 view."""
    identities = {(row["source"], row["path"]): row["identity"]
                  for row in settings.get("identity_proofs", [])}
    entries = combine(available, cloud=c13_view, identity_proofs=identities)
    if any(entry.source != "cloud" and entry.system in OPTIONAL_SYSTEMS for entry in entries):
        if engine_records is None:
            try:
                engine_records = json.loads((Path(__file__).absolute().parents[1] / "engines.json").read_bytes())["sha256"]
            except FileNotFoundError:
                engine_records = {}
        entries = installed_entries(entries, engine_records)
    return entries


def completed_game(home, entry, status):
    """Never count a rejected/cancelled or failed launch as played."""
    if status != 0:
        return status
    from play_history import record
    metadata = dict(entry.metadata)
    try:
        if personal_entry(entry):
            from cloud_personal import load, FIELDS
            metadata = {k: v for k, v in metadata.items() if k not in FIELDS}
            # A damaged legacy overlay must not prevent writing private history.
            try:
                metadata.update(load(home).get(key_for(entry), {}))
            except (OSError, ValueError):
                print("EmuELEC: datos personales Cloud no disponibles", flush=True)
        if legacy_token(entry):
            from play_history import load as load_history, merged
            metadata = merged(metadata, load_history(home).get(legacy_token(entry)))
        record(home, key_for(entry), metadata)
        print("R29 PLAY_HISTORY=PASS", flush=True)
    except (OSError, ValueError):
        print("EmuELEC: historial no actualizado; conservado sin modificar", flush=True)
    return status


def projection(entries, run_dir, home, *, only=None, catalog_root=None):
    root = catalog_root if catalog_root is not None else run_dir / "catalog"
    root.mkdir(mode=0o700, exist_ok=True)
    # Production systems are exclusively the admitted USB and Cloud projection.
    # Preserve native user configuration on disk, but never execute its commands.
    systems = XML.Element("systemList")
    from cloud_personal import load, FIELDS
    from play_history import load as load_history, merged as merge_history
    try:
        history = load_history(home)
    except (OSError, ValueError):
        print("EmuELEC: historial no disponible; conservado sin modificar", flush=True)
        history = {}
    personal = {}
    if any(personal_entry(entry) for entry in entries):
        try:
            personal = load(home)
        except (OSError, ValueError):
            print("EmuELEC: datos personales Cloud no disponibles; conservados sin modificar", flush=True)
    grouped = {}
    for entry in entries:
        grouped.setdefault(entry.system, []).append(entry)
    platforms = set(grouped)
    updated, changed = 0, 0
    for system in sorted(platforms):
        section = root / system
        if only is None or system in only:
            section.mkdir(mode=0o700, exist_ok=True)
            records = {}
            games = XML.Element("gameList")
            for entry in grouped[system]:
                token = key_for(entry)
                marker = token + ".game"
                title = entry.title + " (USB de solo lectura, sin guardado)" if entry.readonly else entry.title
                metadata = {k: v for k, v in entry.metadata
                            if k not in {"masqelecSource", "masqelecStatus"}}
                if personal_entry(entry):
                    metadata = {k: v for k, v in metadata.items() if k not in FIELDS}
                    metadata.update(personal.get(token, {}))
                if entry.source == "cloud":
                    metadata["masqelecSource"] = entry.display_source or "cloud"
                    if entry.cloud_status:
                        metadata["masqelecStatus"] = entry.cloud_status
                elif entry.source.startswith("usb-") or entry.strategy == "NATIVE_USB":
                    metadata["masqelecSource"] = "usb"
                    from scraper_service import eligible
                    if eligible(entry):
                        metadata["masqelecStatus"] = "usb-scrape"
                elif entry.source in {"local", "native-local"}:
                    metadata["masqelecSource"] = "local"
                old_token = legacy_token(entry)
                if old_token:
                    metadata = merge_history(metadata, history.get(old_token))
                metadata = merge_history(metadata, history.get(token))
                records[marker] = (title, metadata)
            if catalog_root is not None:
                from persistent_library import project_system
                count, written = project_system(root, system, records)
                changed += count
                updated += int(written)
            else:
                from persistent_library import element
                for marker, (title, metadata) in records.items():
                    os.close(os.open(section / marker, os.O_CREAT | os.O_NOFOLLOW | os.O_RDONLY, 0o600))
                    games.append(element(marker, title, metadata))
                gamelist = XML.tostring(games, encoding="utf-8")
                target = section / "gamelist.xml"
                if not target.is_file() or target.read_bytes() != gamelist:
                    durable_replace(target, gamelist)
                for stale in section.glob("*.game"):
                    if stale.name not in records and re.fullmatch(r"[a-f0-9]{64}\.game", stale.name):
                        stale.unlink()
                if any(personal_entry(entry) or (entry.source.startswith("usb-") and not entry.readonly)
                       for entry in grouped[system]):
                    baseline = run_dir / ("catalog-baseline-" + system + ".xml")
                    if not baseline.is_file() or baseline.read_bytes() != gamelist:
                        durable_replace(baseline, gamelist)
        item = XML.SubElement(systems, "system")
        for key, value in {"name": system, "fullname": "Sega Mega CD" if system == "segacd" else system.upper(), "path": str(section),
                           "extension": ".game", "command": "/bin/false",
                           "platform": "ignore" if system == "ports" else
                           "arcade" if system in {"mame", "mame2010", "fbneo"} else system,
                           "theme": system}.items():
            XML.SubElement(item, key).text = value
    from persistent_library import put
    put(run_dir / "catalog-systems.cfg", XML.tostring(systems, encoding="utf-8"))
    if catalog_root is not None:
        print(f"R32 LIBRARY systems={len(platforms)} updated={updated} changed_rows={changed}", flush=True)


def main():
    action, *options = sys.argv[1:]
    home = state_directory(os.environ["MASQELEC_DATA"])
    run_dir = Path(os.environ["XDG_RUNTIME_DIR"])
    directory(run_dir, run_dir)
    from persistent_library import root_for
    catalog_root = root_for(home) if action in {"prepare", "commit"} else None
    root = Path(__file__).absolute().parents[1]
    profile = home / ".r15/sources.json"
    try:
        settings = read_profile(profile, home)
    except FileNotFoundError:
        if not SOURCE_PREFERENCES.exists():
            raise
        settings = {}
    if SOURCE_PREFERENCES.exists():
        preferences = read_profile(SOURCE_PREFERENCES, SOURCE_PREFERENCES.parent)
        settings.update(validate_source_preferences(preferences))
    admitted = os.environ["MASQELEC_R15_SOURCE"]
    protection = None
    if admitted == "USB":
        protection = read_profile(USB_PROTECTION, USB_PROTECTION.parent)
    available = sources(settings, admitted, protection=protection)
    usb_credential = None
    if admitted == "USB":
        from usb_persistence import CREDS

        if CREDS.is_file():
            usb_credential = read_profile(CREDS, CREDS.parent)
            if action in {"prepare", "commit", "run"} and usb_credential.get("download_pilot") is True:
                from download_runtime import library_capabilities
                usb_credential = library_capabilities(usb_credential, refresh=action in {"prepare", "run"})
                if action == "run":
                    available = sources(settings, admitted, protection=protection)
                if action == "prepare":
                    from download_runtime import TOKEN as DOWNLOAD_TOKEN
                    completion = usb_credential["completion"]
                    if not DOWNLOAD_TOKEN.fullmatch(completion):
                        raise ValueError("Invalid catalog completion generation")
                    durable_replace(run_dir / "r29-catalog-generation", (completion + "\n").encode("ascii"))
                    available = sources(settings, admitted, protection=protection)
        available = usb_capabilities(available, usb_credential)
    mixed = None
    if admitted == "USB" and (root / "runtime/gaming_catalog.py").is_file():
        from gaming_catalog import load_view

        mixed = load_view()
    engine_plan = json.loads((root / "engines.json").read_bytes())
    entries = catalog_entries(available, settings, c13_view=mixed, engine_records=engine_plan["sha256"])
    native_credential = Path("/run/credentials/masqelec-retro-frontend.service/native-selection")
    if admitted in {"LOCAL", "USB"} and native_credential.is_file():
        from native_session import selection
        native = selection(native_credential, available=available,
                           runtime_dir=run_dir if action == "prepare" else None, stable=True)
        if native is not None:
            entries = (*entries, native)
    # Snapshot exact native grant before de-duplication, so the stable marker
    # reaches the root route even if a previously preferred USB tree disappears.
    native_routes = {key_for(row) for row in entries if row.key.startswith("np-")
                     and row.source == "cloud" and row.strategy == "REMOTE_READ"}
    entries = unify(entries)
    if admitted == "USB" and not entries and action == "preflight":
        raise ValueError("No matching admitted library")
    if (root / "platform.txt").read_text().strip() != engine_plan["platform"]:
        raise ValueError("Engine registry differs from the runtime platform")
    if action == "preflight":
        abi = ABI[engine_plan["platform"]]
        native_elfs = {name for recipe in engine_plan.get("ports", {}).values()
                       for name in (recipe["binary"], *recipe.get("libraries", ()))}
        for name in engine_plan["sha256"]:
            is_elf = name in native_elfs or name.startswith(("cores/", "bin/"))
            artifacts(root, engine_plan["sha256"], name, abi if is_elf else None)
        from vulkan_runtime import validate as validate_vulkan
        validate_vulkan(root, engine_plan["sha256"], engine_plan["platform"], artifacts)
        print(json.dumps({"platform": engine_plan["platform"],
                          "sources": [source.identity for source in available],
                          "entries": len(entries),
                          "engines": sorted(engine_plan["sha256"].keys())}))
        return 0
    if action == "prepare":
        from play_history import adopt
        try:
            adopt(home, ((key_for(row), legacy_token(row)) for row in entries if legacy_token(row)))
        except (OSError, ValueError):
            print("EmuELEC: historial anterior conservado", flush=True)
        aliases = usb_credential.get("aliases", []) if usb_credential else []
        if aliases:
            from download_catalog import persist_titles
            from live_origin import projection as live_projection
            try:
                from cloud_personal import adopt_verified
                adopt_verified(home, entries, aliases)
                adopt(home, aliases)
            except (OSError, ValueError):
                print("EmuELEC: datos personales anteriores conservados", flush=True)
            persist_titles(entries, aliases, available, usb_credential, key_for)
            entries = live_projection(entries, aliases)
        durable_replace(run_dir / "r29-focus-aliases",
                        "".join(f"{local} {remote}\n" for remote, local in aliases).encode("ascii"))
        from ram_budget import require_space
        require_space(run_dir, 16 * 1024 * 1024)
        from presentation import defaults

        defaults(home, root)
        projection(entries, run_dir, home, catalog_root=catalog_root)
        if admitted == "USB":
            from usb_collections import native_directory, project

            project(entries, available, run_dir, native_directory(home), key_for, home=home, catalog_root=catalog_root)
        return 0
    if action == "commit":
        if admitted == "LOCAL":
            from cloud_personal import persist as persist_cloud
            try:
                persist_cloud(home, entries, run_dir, key_for, catalog_root=catalog_root)
            except (OSError, ValueError):
                print("EmuELEC: datos personales nativos conservados", flush=True)
        if admitted == "USB":
            if usb_credential and usb_credential.get("aliases"):
                from live_origin import projection as live_projection
                entries = live_projection(entries, usb_credential["aliases"])
            from usb_collections import native_directory, persist
            from usb_gamelist import reconcile
            from cloud_personal import persist as persist_cloud
            try:
                persist_cloud(home, entries, run_dir, key_for, catalog_root=catalog_root)
            except (OSError, ValueError):
                print("EmuELEC: no se actualizaron los datos personales Cloud", flush=True)
            if any(not source.readonly for source in available):
                from play_history import load as load_history
                try:
                    history = load_history(home)
                except (OSError, ValueError):
                    history = {}
                reconcile(entries, available, run_dir, usb_credential, key_for, history=history, catalog_root=catalog_root)
            persist(entries, available, run_dir, native_directory(home), usb_credential, key_for, home=home, catalog_root=catalog_root)
        return 0
    if action != "run" or len(options) != 1:
        raise ValueError("Unknown R09 dispatch action")
    if Path(options[0]) != run_dir / "r09-a6-pilot-handoff":
        raise ValueError("Unexpected R09 marker path")
    token = consume_marker(Path(options[0]))
    from live_origin import resolve, require_external_route
    entry, logical = resolve(entries, token, usb_credential.get("aliases", []) if usb_credential else [])
    if entry is None:
        entry = select(entries, token, mixed=mixed is not None)
    if logical is None:
        logical = entry
    token = key_for(entry)
    if require_external_route(entry, usb_credential):
        print("R26 SAVE_ORIGIN=INTERNAL_USB_ABSENT", flush=True)
    if usb_credential is not None and "download_pilot" in usb_credential:
        from download_runtime import launch_gate
        launch_gate(usb_credential,token)
        if logical is not entry:
            from download_runtime import confirm_route
            confirm_route(usb_credential, key_for(logical), token)
    from ram_budget import require_space
    require_space(run_dir, 32 * 1024 * 1024)
    if token in native_routes:
        from gaming_catalog import launch_selection
        return completed_game(home, logical, launch_selection(token))
    if entry.source == "cloud":
        if not cloud_launchable(entry):
            raise ValueError("Este juego Cloud aún no está disponible para ejecución")
        from gaming_catalog import launch_selection

        if usb_credential is not None and usb_credential.get("download_pilot") is True:
            from download_personal import seed_from_origin, SHARED_ENGINES
            if entry.system in SHARED_ENGINES:
                outcome = seed_from_origin(private_workspace(home, token), home, token,
                                           SHARED_ENGINES[entry.system], usb_credential)
                print("R29 CLOUD SRAM=" + outcome, flush=True)
        return completed_game(home, entry, launch_selection(token))
    if entry.source == "native-local":
        from gaming_catalog import launch_selection
        from native_i18n import asset_language, profile_language
        from native_pause_skin import generate, publish
        with ExitStack() as assets:
            try:
                language = profile_language(home)
                name = f"resources/locale/{asset_language(language)}/pause-menu.mask"
                atlas = artifacts(root, engine_plan["sha256"], name)
                with native_credential.open("rb") as stream:
                    credential = json.loads(stream.read(4097))
                data = generate(home, root, atlas, language)
                assets.enter_context(publish(run_dir, credential["secret"], data))
            except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                print("R25 NATIVE_PAUSE=FALLBACK", flush=True)
            return completed_game(home, entry, launch_selection(token, credential_path=native_credential))
    local_phase("VERIFYING_LOCAL")
    source, = (item for item in available if item.identity == entry.source)
    game_profile = {} if admitted == "USB" else settings.get("games", {}).get(token, {})
    status = local_game(entry, source, home, root, engine_plan, game_profile,
                        native=native_launcher(root, home, source, engine_plan), runtime_dir=run_dir,
                        usb_credential=usb_credential)
    status = completed_game(home, logical, status)
    local_phase("RESTORING_CATALOG" if status == 0 else "FAILED")
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError) as error:
        print(f"R15: {error}", file=sys.stderr)
        sys.exit(2)
