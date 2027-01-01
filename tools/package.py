"""Build a Kodi ZIP from the canonical addon and the pinned NG or NE runtime."""
import argparse
from io import BytesIO
import hashlib
import gettext
import os
import json
from pathlib import Path
import shutil
import stat
import struct
import re
import zlib
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as XML
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageDraw, ImageFont

ADDON = Path(__file__).resolve().parents[1] / "addon"
RUNTIME_MANIFEST = {
    "ng": "5360c7b2b92ccff4794d1639f806432939deb279ac69aad51fab01317d3c3baf",
    "ne": "e56368034f22c4ea7c17a3238a70cade641cb36cf6b77541b895a802937ed63f",
}
NG_ONLY = {"runtime/cloud_pilot.py", "runtime/cloud_game.py", "runtime/cloud_navigation.py",
           "runtime/gaming_catalog.py", "runtime/gaming_session.py", "runtime/gaming_mixed.py",
           "runtime/arcade_cache.py", "runtime/native_mixed.py", "runtime/native_runtime.py", "runtime/native_session.py", "runtime/c13_incremental.py", "runtime/editorial_worker.py", "runtime/editorial_queue.py"}
# Historical directories in the accredited base are replaced by the canonical flat runtime.
LEGACY_PREFIXES = tuple("runtime/" + part + "/" for part in
                        ("r13", "r14", "r15", "r16", "r20", "r22", "r23", "r24", "native_ports"))
REMOVED = {"runtime/gaming_v1.py", "r15-engines.json"}
FRONTEND_SOURCE = "3097bf6bcc08e25a24cc1f9067d9e04df801d96f"
FRONTEND_PATCHES = ("emulationstation.patch", "catalog-platforms.patch", "editorial-image.patch", "frontend-r21.patch", "frontend-r23.patch", "frontend-r24-graphics.patch", "frontend-r27-visual.patch", "frontend-kodielec-scripting.patch", "frontend-r27-controls.patch", "frontend-r28-addon-menu.patch", "frontend-r28-persistence.patch", "frontend-r29-cloud-indicator.patch", "frontend-r29-storage-view.patch", "frontend-r29-download-controls.patch", "frontend-r29-ui-fix.patch", "frontend-r29-ui-fix2.patch", "frontend-r29-ui-fix5.patch", "frontend-r29-premium.patch", "frontend-r29-premium-layout.patch", "frontend-r26-n23-native-hold.patch", "frontend-r26-n23-live-origin.patch", "frontend-r34-history-audio.patch", "frontend-r34-fix1-loop.patch")

ES_PO = "locale/lang/es_ES/LC_MESSAGES/emulationstation2.po"
ES_PO_BLOB = "de476207ff585ddd89e7fb54b8000e1cc65a6023"
ES_MO = "bin/locale/lang/es_ES/LC_MESSAGES/emulationstation2.mo"
ES_MESSAGES = "bin/locale/runtime/en_US.utf8/LC_MESSAGES/SYS_LC_MESSAGES"


# R28: supplemental messages absent from the pinned upstream Spanish PO.
ES_SPANISH_EXTRA = (
    ("NAVIGATION", "NAVEGACIÓN"),
    ("LANGUAGE AND REGION", "IDIOMA Y REGIÓN"),
    ("ACCESSIBILITY", "ACCESIBILIDAD"),
    ("MUSIC SOURCES", "FUENTES DE MÚSICA"),
    ("BACKGROUND SONG", "CANCIÓN DE FONDO"),
    ("PLAYER ASSIGNMENT", "ASIGNACIÓN DE JUGADORES"),
    ("INDICATORS", "INDICADORES"),
    ("ACCESSORIES", "ACCESORIOS"),
    ("SYSTEM ORGANIZATION", "ORGANIZACIÓN DE SISTEMAS"),
    ("DEVICE INFORMATION", "INFORMACIÓN DEL DISPOSITIVO"),
    ("KODIELEC GAMING", "KODIELEC GAMING"),
    ("SERVICES AND CONNECTIVITY", "SERVICIOS Y CONECTIVIDAD"),
    ("GENERAL", "GENERAL"),
    ("SORT AND FILTERS", "ORDEN Y FILTROS"),
    ("SYSTEM CONFIGURATION", "CONFIGURACIÓN POR SISTEMA"),
    ("MODEL", "MODELO"),
    ("KERNEL", "KERNEL"),
    ("USERSPACE", "ARQUITECTURA DE USUARIO"),
    ("PROCESSOR", "PROCESADOR"),
    ("TOTAL MEMORY", "MEMORIA TOTAL"),
    ("AVAILABLE MEMORY", "MEMORIA DISPONIBLE"),
    ("RESOLUTION", "RESOLUCIÓN"),
    ("ADDON VERSION", "VERSIÓN DEL ADDON"),
    ("FIRMWARE", "FIRMWARE"),
    ("FRONTEND VERSION", "VERSIÓN DEL FRONTEND"),
    ("CATALOG", "CATÁLOGO"),
    ("LOADED", "CARGADO"),
    ("NOT AVAILABLE", "NO DISPONIBLE"),
    ("NOT VERIFIED", "NO VERIFICADO"),
    ("SYSTEMS", "SISTEMAS"),
    ("GAMES", "JUEGOS"),
    ("METADATA", "METADATOS"),
    ("CONTROLLERS", "MANDOS"),

    ("DOWNLOADS", "DESCARGAS"),
    ("NO ACTIVE DOWNLOADS", "NO HAY DESCARGAS ACTIVAS"),
    ("UNKNOWN GAME", "JUEGO SIN TÍTULO"),
    ("USB STORAGE", "ALMACENAMIENTO USB"),
    ("USB SCRAPER", "SCRAPER USB"),
    ("PAUSE / RESUME", "PAUSAR / REANUDAR"),
    ("PAUSE", "PAUSAR"),
    ("RESUME", "REANUDAR"),
    ("MANAGE GAME DOWNLOAD", "GESTIONAR DESCARGA DEL JUEGO"),
    ("DOWNLOAD TO USB", "DESCARGAR AL USB"),
    ("DOWNLOAD", "DESCARGA"),
    ("QUEUED", "EN COLA"),
    ("DOWNLOADING", "DESCARGANDO"),
    ("PAUSING DOWNLOAD", "PAUSANDO DESCARGA"),
    ("PAUSED", "EN PAUSA"),
    ("RECOVERING DOWNLOAD", "RECUPERANDO DESCARGA"),
    ("DOWNLOAD COMPLETE", "DESCARGA COMPLETADA"),
    ("CANCELLED", "CANCELADA"),
    ("CANCELLING DOWNLOAD", "CANCELANDO DESCARGA"),
    ("DOWNLOAD FAILED", "DESCARGA FALLIDA"),
    ("DOWNLOAD REQUEST ACCEPTED", "SOLICITUD DE DESCARGA ACEPTADA"),
    ("DOWNLOAD REQUEST NOT CONFIRMED - CHECK THE QUEUE", "SOLICITUD NO CONFIRMADA. CONSULTA LA COLA"),
    ("REFRESH USB LIBRARY", "ACTUALIZAR BIBLIOTECA USB"),
    ("REFRESH USB LIBRARY?", "¿ACTUALIZAR BIBLIOTECA USB?"),
    ("CATALOG REFRESH UNAVAILABLE", "ACTUALIZACIÓN DEL CATÁLOGO NO DISPONIBLE"),
    ("RESUME DOWNLOAD", "REANUDAR DESCARGA"),
    ("PAUSE DOWNLOAD", "PAUSAR DESCARGA"),
    ("CANCEL DOWNLOAD", "CANCELAR DESCARGA"),
    ("CANCEL DOWNLOAD?", "¿CANCELAR DESCARGA?"),
    ("DOWNLOAD TO THIS USB?", "¿DESCARGAR EN ESTE USB?"),
    ("SPACE WILL BE VERIFIED BEFORE DOWNLOADING", "SE COMPROBARÁ EL ESPACIO ANTES DE DESCARGAR"),
    ("STORAGE AND DOWNLOADS", "ALMACENAMIENTO Y DESCARGAS"),
    ("STORAGE INFORMATION UNAVAILABLE", "INFORMACIÓN DE ALMACENAMIENTO NO DISPONIBLE"),
    ("CLOUD DOWNLOADS CURRENTLY UNAVAILABLE", "DESCARGAS DE LA NUBE NO DISPONIBLES"),
    ("DOWNLOAD PILOT NOT ENABLED", "PILOTO DE DESCARGAS NO HABILITADO"),
    ("DOWNLOADS REQUIRE USB SESSION", "DESCARGAS REQUIEREN UNA SESIÓN USB"),
    ("DOWNLOADS TEMPORARILY PAUSED", "DESCARGAS TEMPORALMENTE EN PAUSA"),
    ("INTERNAL STORAGE", "MEMORIA INTERNA"),
    ("INTERNAL STORAGE UNAVAILABLE", "MEMORIA INTERNA NO DISPONIBLE"),
    ("INTERNAL DOWNLOADS DISABLED", "DESCARGAS EN MEMORIA INTERNA DESACTIVADAS"),
    ("TOTAL SPACE", "ESPACIO TOTAL"),
    ("USED SPACE", "ESPACIO UTILIZADO"),
    ("FREE SPACE", "ESPACIO LIBRE"),
    ("READ-ONLY STORAGE", "ALMACENAMIENTO DE SOLO LECTURA"),
    ("NO COMPATIBLE USB STORAGE", "NO HAY USB COMPATIBLES CONECTADOS"),
    ("Never", "Nunca"),
    ("Always", "Siempre"),
    ("NEVER", "NUNCA"),
    ("ALWAYS", "SIEMPRE"),
    ("Automatic", "Automático"),
    ("None", "Ninguno"),
    ("Default", "Predeterminado"),
    ("Enabled", "Activado"),
    ("Disabled", "Desactivado"),
    ("EMUELEC SETTINGS", "AJUSTES DE EMUELEC"),
    ("RETURN TO KODI", "VOLVER A KODI"),
    ("RETURN TO KODI?", "¿VOLVER A KODI?"),
    ("CUSTOM MENU SCROLL SOUND", "SONIDO PERSONALIZADO AL DESPLAZARSE POR EL MENÚ"),
    ("GAME MEDIAS DURING FAST SCROLLING", "MULTIMEDIA DE JUEGOS DURANTE EL DESPLAZAMIENTO RÁPIDO"),
    ("Ignore 'The' and 'A' if at the start.", "Ignora «The» y «A» al principio del nombre."),
    ("PLAY ONLY SONGS FROM YOUR FAVORITES PLAYLIST", "REPRODUCIR SOLO CANCIONES DE FAVORITOS"),
    ("SELECTION OF FAVORITE SONGS", "SELECCIÓN DE CANCIONES FAVORITAS"),
    ("SHOW FOLDERS FIRST", "MOSTRAR CARPETAS PRIMERO"),
    ("SHOW GUN ICON", "MOSTRAR ICONO DE PISTOLA"),
    ("SHOW RETROACHIEVEMENTS ICON", "MOSTRAR ICONO DE RETROACHIEVEMENTS"),
    ("SHOW SPINNER ICON", "MOSTRAR ICONO DE MANDO GIRATORIO"),
    ("SHOW TRACKBALL ICON", "MOSTRAR ICONO DE TRACKBALL"),
    ("SHOW WHEEL ICON", "MOSTRAR ICONO DE VOLANTE"),
    ("REMOVE CURRENT SONG FROM THE FAVORITES PLAYLIST", "QUITAR CANCIÓN ACTUAL DE FAVORITOS"),
    ("SAVE CURRENT SONG TO THE FAVORITES PLAYLIST", "AÑADIR CANCIÓN ACTUAL A FAVORITOS"),
    ("Reset values of GameTime, PlayCount and LastPlayed metadata.", "Restablece el tiempo de juego, el número de partidas y la última vez que se jugó."),
    ("Remove unused entries, and clean references to missing medias.", "Elimina entradas sin usar y referencias a archivos multimedia que faltan."),
    ("Reset customized file extensions filters to default.", "Restablece los filtros personalizados de extensiones de archivo."),
    ("Reduces lag when entering gamelists from the system menu, increases boot time", "Reduce el retardo al entrar en las listas de juegos, pero aumenta el tiempo de arranque."),
    ("Reduces lag when scrolling through a fully scraped gamelist, increases boot time", "Reduce el retardo al recorrer una lista de juegos con datos multimedia, pero aumenta el tiempo de arranque."),
    ("If no image is specified in the gamelist, try to find media with the same filename to use.", "Si no se indica una imagen en la lista, busca un archivo multimedia con el mismo nombre."),
    ("USE SCRAPED MEDIA", "UTILIZAR MULTIMEDIA DEL SCRAPER"),
    ("Whether to show or hide game filtering related settings in the view options.", "Muestra u oculta los ajustes de filtrado de juegos en las opciones de vista."),
    ("fast fade", "fundido rápido"),
    ("fast slide", "deslizamiento rápido"),
    ("Available Memory", "Memoria disponible"),
    ("Display Resolution", "Resolución de pantalla"),
    ("Display Refresh Rate", "Frecuencia de refresco"),
    ("OpenGL Driver Version", "Versión del controlador OpenGL"),
    ("Vulkan Driver Name", "Nombre del controlador Vulkan"),
    ("Vulkan Driver Version", "Versión del controlador Vulkan"),
    ("Data Partition Format", "Formato de la partición de datos"),
    ("Data Partition Available Space", "Espacio disponible en la partición de datos"),
    ("Network IP Address", "Dirección IP de red"),
    ("UEFI Boot", "Arranque UEFI"),
    ("Secure Boot", "Arranque seguro"),
    ("DISPLAY SETTINGS", "AJUSTES DE PANTALLA"),
    ("MENU FONT SCALE", "ESCALA DE FUENTE DEL MENÚ"),
    ("FONT SCALE", "ESCALA DE FUENTE"),
    ("THEME FONT SCALE", "ESCALA DE FUENTE DEL TEMA"),
    ("FULL SCREEN MENUS", "MENÚS A PANTALLA COMPLETA"),
    ("FORCE SMALL SCREEN THEMING", "FORZAR TEMA PARA PANTALLAS PEQUEÑAS"),
    ("QUICK JUMP LETTER", "SALTO RÁPIDO POR LETRA"),
    ("SWITCH CONFIRM & CANCEL BUTTONS IN EMULATIONSTATION", "INTERCAMBIAR BOTONES DE ACEPTAR Y CANCELAR EN EMULATIONSTATION"),
    ("Switches the South and East buttons' functionality", "Intercambia las funciones de los botones inferior y derecho"),
    ("THEME", "TEMA"),
    ("TIMEZONE", "ZONA HORARIA"),
    ("ACCOUNTS", "CUENTAS"),
    ("BIOS SETTINGS", "AJUSTES DE BIOS"),
    ("VIDEO FILTER", "FILTRO DE VÍDEO"),
    ("HIDE SORTNAMES IN GAMELIST", "OCULTAR NOMBRES DE ORDENACIÓN EN LA LISTA"),
    ("RESET GAMELISTS USAGE DATA", "RESTABLECER DATOS DE USO DE LOS JUEGOS"),
    ("SHOW CLOCK IN 12-HOUR FORMAT", "MOSTRAR RELOJ EN FORMATO DE 12 HORAS"),
)


def supplement_spanish_po(po):
    """Append only missing msgids, including when upstream wraps strings."""
    existing = set()
    lines = po.decode("utf-8").splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("msgid "):
            continue
        parts = [json.loads(line[len("msgid "):])]
        j = i + 1
        while j < len(lines) and lines[j].startswith('"'):
            parts.append(json.loads(lines[j]))
            j += 1
        existing.add("".join(parts))
    return po + b"\n\n" + "\n\n".join(
        "msgid " + json.dumps(key, ensure_ascii=False) + "\nmsgstr " + json.dumps(value, ensure_ascii=False)
        for key, value in ES_SPANISH_EXTRA if key not in existing
    ).encode("utf-8") + b"\n"


def spanish_assets(source):
    """Compile the pinned ES catalogue and a minimal private glibc message locale."""
    po = subprocess.check_output(["git", "-C", str(source), "show", f"{FRONTEND_SOURCE}:{ES_PO}"])
    blob = hashlib.sha1(f"blob {len(po)}\0".encode() + po).hexdigest()
    if blob != ES_PO_BLOB:
        raise ValueError("Unexpected Spanish EmulationStation source catalogue")
    with TemporaryDirectory(prefix="emuelec-locale-") as work:
        root = Path(work)
        source_po = root / "emulationstation2.po"
        source_po.write_bytes(supplement_spanish_po(po))
        catalog = root / ES_MO
        catalog.parent.mkdir(parents=True)
        subprocess.run(["msgfmt", "-o", str(catalog), str(source_po)], check=True)
        mo = catalog.read_bytes()
        translations = gettext.GNUTranslations(BytesIO(mo))
        if (translations.gettext("MAIN MENU") != "MENÚ PRINCIPAL"
                or translations.gettext("QUIT") != "SALIR"):
            raise ValueError("Incomplete Spanish EmulationStation catalogue")

        # glibc gettext ignores LANGUAGE under C/POSIX (including C.UTF-8).
        # Only LC_MESSAGES is needed; retain the firmware's other locale categories.
        messages = root / ES_MESSAGES
        messages.parent.mkdir(parents=True)
        host = Path("/usr/lib/locale/en_US.utf8/LC_MESSAGES/SYS_LC_MESSAGES")
        if host.is_file():
            shutil.copyfile(host, messages)
        else:
            generated = root / "en_US.UTF-8"
            generated.mkdir()
            subprocess.run(["localedef", "--no-archive", "-i", "en_US",
                            "-f", "UTF-8", str(generated)], check=True)
            shutil.copyfile(generated / "LC_MESSAGES/SYS_LC_MESSAGES", messages)
        # Exercise libc, not just Python's independent gettext implementation.
        env = {**os.environ, "LANG": "C", "LANGUAGE": "es_ES",
               "LC_MESSAGES": "en_US.UTF-8",
               "LOCPATH": str(root / "bin/locale/runtime")}
        env.pop("LC_ALL", None)
        probe = ('import ctypes, locale, sys; locale.setlocale(locale.LC_MESSAGES, ""); '
                 'lib = ctypes.CDLL(None); lib.bindtextdomain(b"emulationstation2", sys.argv[1].encode()); '
                 'lib.textdomain(b"emulationstation2"); lib.bind_textdomain_codeset(b"emulationstation2", b"UTF-8"); '
                 'lib.gettext.restype = ctypes.c_char_p; '
                 'assert lib.gettext(b"MAIN MENU").decode("utf-8") == "MENÚ PRINCIPAL"')
        subprocess.run([sys.executable, "-c", probe, str(root / "bin/locale/lang")],
                       env=env, check=True)
        print(f"ES_SPANISH_CATALOG=PASS SHA256={hashlib.sha256(mo).hexdigest()}", flush=True)
        return {ES_MO: mo, ES_MESSAGES: messages.read_bytes()}


def frontend_locales(source):
    """Compile every catalogue actually present in the pinned ES tree."""
    result = spanish_assets(source)
    raw = subprocess.check_output(["git", "-C", str(source), "ls-tree", "-r",
                                   "--name-only", "-z", FRONTEND_SOURCE, "locale/lang"])
    available = sorted(set(raw.decode().split("\0")))
    with TemporaryDirectory(prefix="emuelec-locales-") as work:
        source_po = Path(work) / "source.po"
        compiled = Path(work) / "catalog.mo"
        for name in available:
            if name == ES_PO or not re.fullmatch(
                    r"locale/lang/[a-z]{2,3}(?:_[A-Z]{2})?/LC_MESSAGES/emulationstation2\.po", name):
                continue
            source_po.write_bytes(subprocess.check_output(
                ["git", "-C", str(source), "show", f"{FRONTEND_SOURCE}:{name}"]))
            subprocess.run(["msgfmt", "-o", str(compiled), str(source_po)], check=True)
            data = compiled.read_bytes()
            gettext.GNUTranslations(BytesIO(data))
            result["bin/" + name.removesuffix(".po") + ".mo"] = data
    print(f"ES_LOCALES={len(result) - 1}", flush=True)
    return result


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_manifest(base):
    records = {}
    for line in (base / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        member = Path(name)
        if member.is_absolute() or ".." in member.parts or member.as_posix() != name or name in records:
            raise ValueError(f"Untrusted manifest member {name}")
        records[name] = digest
    return records


def verify_tree(base, records):
    paths = {}
    for entry in base.rglob("*"):
        mode = entry.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError(f"Unexpected file type {entry}")
        paths[entry.relative_to(base).as_posix()] = entry
    if paths.keys() != records.keys() | {"SHA256SUMS"}:
        raise ValueError("Unexpected candidate members")
    for name, digest in records.items():
        if sha(paths[name]) != digest:
            raise ValueError(f"Unexpected candidate checksum {name}")


def install_data(out, records, name, data):
    path = out / name
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(path.stat().st_mode & ~0o022)
    records[str(name)] = hashlib.sha256(data).hexdigest()


def install_pause_assets(out, records, registry):
    """The launchers authenticate the atlas against the engine registry."""
    from pause_menu_assets import assets
    for name, data in assets():
        if name in records or name in registry["sha256"]:
            raise ValueError(f"Unexpected pause asset collision: {name}")
        install_data(out, records, name, data)
        registry["sha256"][name] = records[name]


def pack(out, records):
    version = XML.parse(out / "addon.xml").getroot().get("version")
    destination = out.parent / f"{out.name}-{version}.zip"
    # This file is generated by our packaging recipes, not an incoming ZIP
    # member. Normalize its mode independently of the caller's umask. Do
    # not relax the strict mode checks when reading an accredited base.
    manifest = out / "SHA256SUMS"
    info = manifest.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Invalid generated SHA256SUMS")
    manifest.chmod(0o644)
    files = sorted((*records, "SHA256SUMS"))
    members = [f"{out.name}/{name}" for name in files]
    with ZipFile(destination, "x", ZIP_DEFLATED, compresslevel=5) as archive:
        for name, member in zip(files, members):
            archive.write(out / name, member)
    with ZipFile(destination) as archive:
        if archive.namelist() != members or archive.testzip() is not None:
            raise ValueError("Invalid Kodi ZIP")
        for name, member in zip(files, members):
            if (stat.S_IMODE(archive.getinfo(member).external_attr >> 16)
                    != stat.S_IMODE((out / name).stat().st_mode)):
                raise ValueError(f"ZIP mode mismatch: {member}")
            with archive.open(member) as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != sha(out / name):
                    raise ValueError(f"ZIP digest mismatch: {member}")
    digest = sha(destination)
    with destination.with_suffix(".zip.sha256").open("x", encoding="ascii") as checksum:
        checksum.write(f"{digest}  {destination.name}\n")
    print(f"ZIP_SHA256={digest}")


def frontend_bytes(directory, arch):
    binary = directory / "emulationstation"
    receipt = json.loads((directory / "frontend-build.json").read_bytes())
    patches = {name: sha(Path(__file__).resolve().parent / "src" / name) for name in FRONTEND_PATCHES}
    data = binary.read_bytes()
    if receipt != {"arch": arch, "source": FRONTEND_SOURCE,
                   "sha256": hashlib.sha256(data).hexdigest(), "patches": patches}:
        raise ValueError("Frontend build receipt does not match the catalog patch")
    validate_frontend_data(data, arch)
    return data


def validate_frontend_data(data, arch):
    if arch not in {"ng", "ne"}:
        raise ValueError("Unknown frontend architecture")
    expected = (1, 40) if arch == "ng" else (2, 183)
    if (len(data) < 64 or data[:4] != b"\x7fELF" or data[5:7] != b"\x01\x01"
            or (data[4], struct.unpack_from("<H", data, 18)[0]) != expected):
        raise ValueError("Frontend has the wrong ABI")
    if arch == "ng" and struct.unpack_from("<I", data, 36)[0] & 0x600 != 0x400:
        raise ValueError("Frontend has the wrong ARM floating point ABI")
    if not all(token in data for token in (b"MASQELEC_CATALOG", b"catalog-systems.cfg", b".game")):
        raise ValueError("Frontend does not contain the new catalog protocol")
    if not all(token in data for token in (b"MASQELEC_KODIELEC_MODE",
                                           b"Scripting disabled in KodiELEC mode",
                                           b"MASQELEC_VISUAL_HANDOFF", b"MASQELEC_STARTUP_BACKGROUND")):
        raise ValueError("Frontend lacks R27 visual or scripting policy")
    if b"R27 KODI_RETURN_BACKGROUND_ONLY" not in data:
        raise ValueError("Frontend lacks R27 return background policy")


def startup_assets(fanart_path):
    """One committed frame for every renderer, with a locale-neutral title.

    The real localized phases stay in Kodi until commitment. Scale the same
    composed pixels for both admitted Amlogic framebuffer resolutions.
    """
    with Image.open(fanart_path) as artwork:
        frame = artwork.convert("RGB").resize((1920, 1080), Image.Resampling.LANCZOS)
        ImageDraw.Draw(frame).text((960, 864), "EmulationStation…",
                                   font=ImageFont.load_default(size=43),
                                   fill="white", anchor="mm", stroke_width=2, stroke_fill="black")
        output = BytesIO()
        frame.save(output, format="PNG")
        yield "resources/startup.png", output.getvalue()
        for width, height in ((1280, 720), (1920, 1080)):
            image = frame.resize((width, height), Image.Resampling.LANCZOS).convert("RGBA")
            yield f"resources/startup-{width}x{height}.bgra", image.tobytes("raw", "BGRA")


def transition_assets(fanart_path):
    """Generate bounded BGRA assets without host fonts or runtime image libraries."""
    sys.path.insert(0, str(ADDON / "runtime"))
    from arcade_progress import dimensions, MESSAGES, PHASES, SPLASH_MESSAGES, CANCEL_HINT
    from native_i18n import translator
    translate = translator("es_ES")
    with Image.open(fanart_path) as fanart:
        for width, height in ((1280, 720), (1920, 1080)):
            scaled = fanart.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
            background = scaled.convert("RGBA")
            font = ImageFont.load_default(size=height // 25)
            for name, message in SPLASH_MESSAGES.items():
                message = translate(message)
                frame = background.copy()
                ImageDraw.Draw(frame).text((width // 2, 4 * height // 5), message, font=font,
                                           fill="white", anchor="mm", stroke_width=2, stroke_fill="black")
                yield f"resources/{name}-{width}x{height}.bgra", frame.tobytes("raw", "BGRA")
            w, h = dimensions(width, height)
            for phase, message in MESSAGES.items():
                message = translate(message)
                panel = Image.new("RGBA", (w, h), (0, 0, 0, 255))
                draw = ImageDraw.Draw(panel)
                draw.text((w // 2, h // 2), message, font=ImageFont.load_default(size=h // 7),
                          fill="white", anchor="mm")
                if phase in PHASES:
                    draw.text((w // 2, h * 9 // 10), translate(CANCEL_HINT),
                              font=ImageFont.load_default(size=h // 12), fill="#aaaaaa", anchor="mm")
                yield f"resources/arcade-{phase}-{width}x{height}.bgra", panel.tobytes("raw", "BGRA")


def localized_transition_assets(fanart_path):
    """One neutral background per resolution; language variants are compressed
    text strips. Decode at most one frame in RAM, without touching /run."""
    sys.path.insert(0, str(ADDON / "runtime"))
    from arcade_progress import dimensions, MESSAGES, PHASES, SPLASH_MESSAGES, CANCEL_HINT
    from native_i18n import ASSET_LANGUAGES, native_catalogs, translator
    from splash_handoff import splash_strip
    if set(native_catalogs()) != ASSET_LANGUAGES - {"en"}:
        raise ValueError("Native catalog and asset language mismatch")
    languages = sorted(ASSET_LANGUAGES - {"es"})
    with Image.open(fanart_path) as fanart:
        for width, height in ((1280, 720), (1920, 1080)):
            base = fanart.convert("RGB").resize(
                (width, height), Image.Resampling.LANCZOS).convert("RGBA")
            yield f"resources/background-{width}x{height}.bgra", base.tobytes("raw", "BGRA")
            top, rows = splash_strip(height)
            w, h = dimensions(width, height)
            for language in languages:
                translate = translator(language)
                prefix = f"resources/locale/{language}/"
                for name, message in SPLASH_MESSAGES.items():
                    panel = base.crop((0, top, width, top + rows))
                    draw = ImageDraw.Draw(panel)
                    draw.text((width // 2, 4 * height // 5 - top), translate(message),
                              font=ImageFont.load_default(size=height // 25),
                              fill="white", anchor="mm", stroke_width=2, stroke_fill="black")
                    yield prefix + f"{name}-{width}x{height}.bgra.z", zlib.compress(panel.tobytes("raw", "BGRA"), 6)
                for phase, message in MESSAGES.items():
                    panel = Image.new("RGBA", (w, h), (0, 0, 0, 255))
                    draw = ImageDraw.Draw(panel)
                    font = ImageFont.load_default(size=h // 7)
                    label = translate(message)
                    if draw.textlength(label, font=font) > w * 9 // 10:
                        raise ValueError(f"Too long transition label: {language} {phase}")
                    draw.text((w // 2, h // 2), label, font=font, fill="white", anchor="mm")
                    if phase in PHASES:
                        draw.text((w // 2, h * 9 // 10), translate(CANCEL_HINT),
                                  font=ImageFont.load_default(size=h // 12), fill="#aaaaaa", anchor="mm")
                    yield prefix + f"arcade-{phase}-{width}x{height}.bgra.z", zlib.compress(panel.tobytes("raw", "BGRA"), 6)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=tuple(RUNTIME_MANIFEST))
    parser.add_argument("runtime", type=Path, help="directory with the pinned runtime and SHA256SUMS")
    parser.add_argument("output", type=Path, help="new directory named script.emuelec.masqelec")
    parser.add_argument("--frontend-build", required=True, type=Path, help="catalog frontend build directory for this ABI")
    parser.add_argument("--es-source", required=True, type=Path,
                        help="repository containing the pinned EmulationStation source and Spanish PO")
    parser.add_argument("--mame-build", type=Path, help="explicit non-commercial MAME lab build directory")
    parser.add_argument("--platform-build", type=Path, help="explicit platform lot for non-commercial lab use")
    parser.add_argument("--disc-build", type=Path, help="explicit disc core development overlay")
    parser.add_argument("--pce-build", type=Path, help="explicit verified Beetle PCE Fast build")
    parser.add_argument("--iconic-theme", type=Path, help="manually translated Iconic ES ZIP")
    parser.add_argument("--iconic-theme-sha256", help="explicit SHA256 of the manually translated archive")
    parser.add_argument("--retroarch-build", required=True, type=Path, help="verified R23 engine build")
    parser.add_argument("--vulkan-provider", type=Path, help="explicit clean ARM64 provider")
    parser.add_argument("--retroarch-vulkan-build", type=Path, help="architecture-specific experimental ARM64 engine")
    parser.add_argument("--vulkan-ng-ne-runtime", type=Path, help="pinned NE base for the ARM64 SNES core")
    parser.add_argument("--vulkan-ng-closure", type=Path, help="original verified VK18B8 dependency tree")
    parser.add_argument("--vulkan-ng-closure-sha256")
    parser.add_argument("--ng-dual-launcher", type=Path, help="verified ARM32/AArch64 seccomp and canary build")
    parser.add_argument("--native-runtime", type=Path, help="accredited local R12 ARM64 runtime (NG pilot)")
    parser.add_argument("--native-runtime-manifest-sha256")
    parser.add_argument("--native-launcher", type=Path, help="locally rebuilt static ARM64 launcher")
    parser.add_argument("--native-launcher-sha256")
    parser.add_argument("--native-engine", type=Path, help="authorized locally built Galaxy ARM64 engine")
    parser.add_argument("--native-engine-sha256")
    args = parser.parse_args()
    if bool(args.iconic_theme) != bool(args.iconic_theme_sha256):
        parser.error("Final Iconic theme requires both ZIP and explicit SHA256")
    theme = {}
    if args.iconic_theme:
        from iconic_theme_final import addon_assets as final_theme_assets
        theme = final_theme_assets(args.iconic_theme, args.iconic_theme_sha256)
    if args.retroarch_vulkan_build and not args.vulkan_provider:
        parser.error("Experimental Vulkan engine requires an explicit provider")
    private = args.arch == "ng" and args.retroarch_vulkan_build is not None
    private_args = (args.vulkan_ng_ne_runtime, args.vulkan_ng_closure, args.vulkan_ng_closure_sha256, args.ng_dual_launcher)
    if (private and not all(private_args)) or (not private and any(private_args)):
        parser.error("Private NG engine requires the pinned NE runtime and VK18 closure manifest")
    native_args = (args.native_runtime, args.native_runtime_manifest_sha256,
                   args.native_launcher, args.native_launcher_sha256)
    if any(native_args) and not all(native_args):
        parser.error("Native runtime requires all four explicitly verified inputs")
    if (args.native_engine is None) != (args.native_engine_sha256 is None) or (args.native_engine and not all(native_args)):
        parser.error("Native engine requires a SHA256 and all four runtime inputs")
    native = {}
    if all(native_args):
        from native_runtime_overlay import verified_files as native_files
        native = native_files(*native_args, args.arch, engine=args.native_engine, engine_sha=args.native_engine_sha256)
        if args.native_engine is not None:
            from native_engine_audit import audit
            count = audit(native)
            print(f"NATIVE_ENGINE_PRIVATE_CLOSURE=PASS ELF={count}", flush=True)
    if private and not native:
        parser.error("Private NG Vulkan requires the verified native runtime")
    from mame_overlay import verified_files
    mame = verified_files(args.mame_build, args.arch) if args.mame_build else {}
    from platform_overlay import verified_files as platform_files
    platforms = platform_files(args.platform_build, args.arch) if args.platform_build else {}
    from disc_overlay import verified_files as disc_files
    discs = disc_files(args.disc_build, args.arch) if args.disc_build else {}
    from pce_overlay import verified_files as pce_files
    pce = pce_files(args.pce_build, args.arch) if args.pce_build else {}
    base, out = args.runtime.resolve(strict=True), args.output.resolve()
    identity = XML.parse(ADDON / "addon.xml").getroot()
    if out.name != identity.get("id") or out.is_relative_to(base) or out.is_relative_to(ADDON):
        parser.error("output must be a new addon directory outside the source and pinned runtime")
    if sha(base / "SHA256SUMS") != RUNTIME_MANIFEST[args.arch]:
        parser.error("runtime manifest does not match the selected architecture")
    records = read_manifest(base)
    verify_tree(base, records)
    from retroarch_overlay import verified_bytes as retroarch_bytes
    retroarch = retroarch_bytes(args.retroarch_build.resolve(strict=True), args.arch, base / "bin/retroarch")
    vulkan = {}
    if args.vulkan_provider:
        from vulkan_overlay import verified_files as vulkan_files
        vulkan = vulkan_files(args.vulkan_provider.resolve(strict=True),
                              args.retroarch_vulkan_build.resolve(strict=True) if args.retroarch_vulkan_build else None,
                              args.arch, base / "bin/retroarch", native=native,
                              ne_runtime=args.vulkan_ng_ne_runtime.resolve(strict=True) if private else None,
                              extra_runtime=args.vulkan_ng_closure.resolve(strict=True) if private else None,
                              extra_sha=args.vulkan_ng_closure_sha256)
    dual = {}
    if private:
        from ng_dual_launcher import verified_files as dual_files
        dual = dual_files(args.ng_dual_launcher.resolve(strict=True), base / "runtime/seccomp-launch")
    frontend = frontend_bytes(args.frontend_build.resolve(strict=True), args.arch)
    locales = frontend_locales(args.es_source.resolve(strict=True))
    records = {name: digest for name, digest in records.items()
               if name not in REMOVED and not name.startswith(LEGACY_PREFIXES)
               and not (args.arch == "ne" and name in NG_ONLY)}
    if args.iconic_theme:
        records = {name: digest for name, digest in records.items() if not name.startswith("bin/themes/")}
    out.mkdir(parents=True, mode=0o755)
    for name in records:
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(base / name, target)
    for source in sorted(ADDON.rglob("*")):
        name = source.relative_to(ADDON).as_posix()
        if not source.is_file() or "__pycache__" in source.parts or source.suffix == ".pyc":
            continue
        if args.iconic_theme and name.startswith("bin/themes/"):
            continue
        if args.arch == "ne" and name in NG_ONLY:
            continue
        install_data(out, records, name, source.read_bytes())
        (out / name).chmod(stat.S_IMODE(source.stat().st_mode) & ~0o022)
    install_data(out, records, "bin/retroarch", retroarch)
    (out / "bin/retroarch").chmod(0o755)
    print("RETROARCH_R23_OVERLAY=PASS", flush=True)
    for name, data in dual.items():
        install_data(out, records, name, data)
        (out / name).chmod(0o755)
    if dual:
        print("NG_DUAL_LAUNCHER_OVERLAY=PASS", flush=True)
    install_data(out, records, "bin/emulationstation", frontend)
    (out / "bin/emulationstation").chmod(0o755)
    for name, data in locales.items():
        install_data(out, records, name, data)
    # The pinned runtime registry is authenticated before overlaying source.
    # Only canonical configuration files may change its engine hashes.
    registry_name = "engines.json"
    registry = json.loads((base / "r15-engines.json").read_bytes())
    original = read_manifest(base)
    for name, digest in registry["sha256"].items():
        if original.get(name) != digest:
            raise ValueError(f"Invalid pinned engine registry: {name}")
        if records.get(name) != digest:
            if name not in {"bin/emulationstation", "bin/retroarch"} | dual.keys() and (name not in {"config/nes.cfg", "config/pcsx.cfg"} or not (ADDON / name).is_file()):
                raise ValueError(f"Unexpected engine overlay: {name}")
            registry["sha256"][name] = records[name]
    overlays = (mame, platforms, discs, pce)
    if len(set().union(*(set(items) for items in overlays))) != sum(len(items) for items in overlays):
        raise ValueError("Overlapping core overlays")
    for name, data in {**mame, **platforms, **discs, **pce}.items():
        if name in records or name in registry["sha256"]:
            raise ValueError(f"Unexpected core overlay collision: {name}")
        install_data(out, records, name, data)
        if name.startswith(("cores/", "system/")):
            (out / name).chmod(0o644)
            registry["sha256"][name] = records[name]
    if mame:
        print("MAME_LAB_OVERLAY=PASS", flush=True)
    if platforms:
        print("PLATFORM_LAB_OVERLAY=PASS", flush=True)
    if discs:
        print("DISC_LAB_OVERLAY=PASS", flush=True)
    if pce:
        print("PCE_LAB_OVERLAY=PASS", flush=True)
    if native:
        from native_runtime import EXECUTABLES
        for name, data in native.items():
            if name in records:
                raise ValueError(f"Native runtime overlay collision: {name}")
            install_data(out, records, name, data)
            (out / name).chmod(0o755 if name in EXECUTABLES else 0o644)
        print("NATIVE_RUNTIME_NG_OVERLAY=PASS", flush=True)
    if vulkan:
        from vulkan_runtime import ENGINE, NG_SHARED
        if private:
            for name in NG_SHARED:
                registry["sha256"][name] = records[name]
        for name, data in vulkan.items():
            if name in records or name in registry["sha256"]:
                raise ValueError(f"Vulkan runtime overlay collision: {name}")
            install_data(out, records, name, data)
            (out / name).chmod(0o755 if name == ENGINE else 0o644)
            registry["sha256"][name] = records[name]
        print("PRIVATE_VULKAN_OVERLAY=PASS", flush=True)
    install_pause_assets(out, records, registry)
    install_data(out, records, registry_name,
                 (json.dumps(registry, indent=2, sort_keys=True) + "\n").encode())
    for name, data in startup_assets(out / "resources/fanart.jpg"):
        install_data(out, records, name, data)
    for name, data in transition_assets(out / "resources/fanart.jpg"):
        install_data(out, records, name, data)
    for name, data in localized_transition_assets(out / "resources/fanart.jpg"):
        install_data(out, records, name, data)
    # Each bundled theme is self-contained when copied into userdata.
    if args.iconic_theme:
        from iconic_theme_final import verify_records
        for name, data in theme.items():
            install_data(out, records, name, data)
        verify_records(records, theme)
        print(f"ICONIC_ES=PASS SHA256={args.iconic_theme_sha256.lower()} ASSETS={len(theme)} BYTE_EXACT=YES", flush=True)
    for name in (() if args.iconic_theme else ("emuelec-ligero", "emuelec-contraste")):
        image = BytesIO()
        Image.new("RGBA", (1, 1), (255, 255, 255, 255)).save(image, format="PNG")
        install_data(out, records, f"bin/themes/{name}/white.png", image.getvalue())
    manifest = "".join(f"{digest}  {name}\n" for name, digest in sorted(records.items())).encode()
    (out / "SHA256SUMS").write_bytes(manifest)
    verify_tree(out, records)
    print(f"{args.arch.upper()}_MANIFEST={hashlib.sha256(manifest).hexdigest()}")
    pack(out, records)
    if args.iconic_theme:
        from iconic_theme_final import verify_package
        verify_package(out.parent / f"{out.name}-{identity.get('version')}.zip", theme)
        print("ICONIC_BYTE_EXACT_PACKAGE=PASS", flush=True)


if __name__ == "__main__":
    main()
