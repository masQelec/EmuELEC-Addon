"""Import the exact original Iconic ES archive into the candidate."""
import hashlib
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from pathlib import PurePosixPath
import stat
import xml.etree.ElementTree as ET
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
    text = data.decode("utf-8-sig")
    if name == "theme.xml":
        text = text.replace(
            "</variables>",
            '</variables>\n    <variables lang="es"><r28SpanishLogo>./_inc/logos/${system.theme}.webp</r28SpanishLogo><systemDescription>Consulta y juega a ${system.fullName}.</systemDescription></variables>',
            1,
        )
    elif name == "_inc/ui-components/system-carousel.xml":
        text = text.replace(
            '<path>./_inc/logos/${system.theme}.webp</path>',
            '<path>./_inc/logos/${system.theme}.webp</path>'
            '<path lang="es">${r28SpanishLogo}</path>',
            1,
        )
    elif name == "_inc/ui-components/menu.xml":
        text = text.replace(
            "</menuIcons>",
            "<iconEmuelec>./_inc/icons/menu-icon-system.svg</iconEmuelec>\n    </menuIcons>",
            1,
        )
    elif name in ("_inc/ui-components/game-info-details.xml", "_inc/ui-components/game-info-basic.xml"):
        text = text.replace(
            '<path>./_inc/logos/${system.theme}.webp</path>',
            '<path>./_inc/logos/${system.theme}.webp</path>'
            '<path lang="es">${r28SpanishLogo}</path>',
        )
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
            f'<r28SpanishLogo>./_inc/logos/es/{PurePosixPath(name).stem}.webp</r28SpanishLogo>'
            '<systemManufacturer>Varios</systemManufacturer>'
            '<systemReleaseYear>0</systemReleaseYear>'
            '<systemHardwareType>Colección automática</systemHardwareType></variables>',
            1,
        )
    result = text.encode("utf-8")
    ET.fromstring(result)
    if name == "_inc/ui-components/menu.xml" and "<iconEmuelec>" not in text:
        raise ValueError("Missing EmuELEC icon override")
    if name == "_inc/ui-components/system-carousel.xml" and '<path lang="es">${r28SpanishLogo}</path>' not in text:
        raise ValueError("Missing localized carousel path")
    return result


def spanish_logo(original, font_bytes, label):
    with Image.open(BytesIO(original)) as source:
        width, height = source.size
    image = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(image)
    for size in range(max(8, int(height * 0.65)), 7, -1):
        font = ImageFont.truetype(BytesIO(font_bytes), size)
        left, top, right, bottom = draw.textbbox((0, 0), label, font=font, stroke_width=2)
        if right - left <= width * 0.94 and bottom - top <= height * 0.9:
            break
    else:
        raise ValueError(f"Localized logo does not fit: {label}")
    draw.text(((width - right - left) / 2, (height - bottom - top) / 2),
              label, font=font, fill="white", stroke_width=2, stroke_fill="#202020")
    output = BytesIO()
    image.save(output, format="WEBP", lossless=True)
    return output.getvalue()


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

            font = archive.read(str(root / "_inc/fonts/ChangaOne-Italic.ttf"))
            for key, (title, _) in sorted(_COLLECTIONS.items()):
                original = archive.read(str(root / f"_inc/logos/{key}.webp"))
                name = f"bin/themes/{NAME}/_inc/logos/es/{key}.webp"
                if name in seen:
                    raise ValueError("Duplicate localized logo")
                seen.add(name)
                yield name, spanish_logo(original, font, title.upper())
