"""Import the exact original Iconic ES archive into the candidate."""
import hashlib
from pathlib import PurePosixPath
import stat
from zipfile import ZipFile

SHA256 = "02dff428ae90ed8829a28722cfb58d20f416a20d2ca5d1f6ed7e6215aa13c84e"
NAME = "iconic-es"

# Language-filtered overrides preserve the original English and other locales.
_COLLECTIONS = {
    "auto-allgames": ("Todos los juegos", "Consulta y juega a todos los juegos de tu biblioteca."),
    "auto-favorites": ("Favoritos", "Consulta y juega a tus juegos favoritos de toda la biblioteca."),
    "auto-lastplayed": ("Últimos jugados", "Consulta los juegos que has jugado recientemente."),
}


def localize(name, data):
    if not name.endswith(".xml"):
        return data
    text = data.decode("utf-8")
    if name == "theme.xml":
        text = text.replace(
            "</variables>",
            '</variables>\n    <variables lang="es"><systemDescription>Consulta y juega a ${system.fullName}.</systemDescription></variables>',
            1,
        )
    elif name == "_inc/ui-components/menu.xml":
        text = text.replace(
            "</menuIcons>",
            "<iconEmuelec>./_inc/icons/menu-icon-system.svg</iconEmuelec>\n    </menuIcons>",
            1,
        )
    elif name in ("_inc/ui-components/game-info-details.xml", "_inc/ui-components/game-info-basic.xml"):
        for original, translated in (("Unknown", "Desconocido"), ("Never", "Nunca")):
            text = text.replace(
                f"<value>{original}</value>",
                f'<value>{original}</value><value lang="es">{translated}</value>',
            )
    elif name.startswith("_inc/metadata/") and PurePosixPath(name).stem in _COLLECTIONS:
        title, description = _COLLECTIONS[PurePosixPath(name).stem]
        text = text.replace(
            "</variables>",
            f'</variables>\n  <variables lang="es"><systemName>{title}</systemName>'
            f'<systemDescription>{description}</systemDescription>'
            '<systemManufacturer>Varios</systemManufacturer>'
            '<systemHardwareType>Colección automática</systemHardwareType></variables>',
            1,
        )
    return text.encode("utf-8")


def assets(path):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA256:
            raise ValueError("Unexpected Iconic ES archive digest")
        stream.seek(0)
        with ZipFile(stream) as archive:
            members = archive.infolist()
            roots = [PurePosixPath(i.filename).parent for i in members
                     if PurePosixPath(i.filename).name == "theme.xml" and not i.is_dir()]
            if not roots:
                raise ValueError("Missing theme.xml")
            root = min(roots, key=lambda p: len(p.parts))
            seen = set()
            for item in members:
                p = PurePosixPath(item.filename)
                if p.is_absolute() or ".." in p.parts or "\\" in item.filename or stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError("Unsafe theme archive member")
                if item.is_dir() or not p.is_relative_to(root):
                    continue
                rel = p.relative_to(root)
                name = f"bin/themes/{NAME}/{rel}"
                if name in seen:
                    raise ValueError("Duplicate theme asset")
                seen.add(name)
                yield name, localize(str(rel), archive.read(item))
