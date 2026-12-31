"""One native language selection for addon-owned UI and emulator adapters."""
import gettext
import json
import os
from pathlib import Path
import re
from functools import lru_cache

LOCALE = Path(__file__).resolve().parents[1] / "resources/locale"
ASSET_LANGUAGES = frozenset(("es", "en", "fr", "de", "it", "pt", "pt_BR", "ca", "gl"))
LANGUAGE = re.compile(r"[a-z]{2,3}(?:_[A-Z]{2})?")
# Stable enum from the pinned RetroArch libretro.h (850cc561).
RA_LANGUAGE = {
    "en": 0, "ja": 1, "fr": 2, "es": 3, "de": 4, "it": 5, "nl": 6,
    "pt_BR": 7, "pt": 8, "ru": 9, "ko": 10, "zh_TW": 11, "zh": 12,
    "eo": 13, "pl": 14, "vi": 15, "ar": 16, "el": 17, "tr": 18,
    "sk": 19, "fa": 20, "he": 21, "ast": 22, "fi": 23, "id": 24,
    "sv": 25, "uk": 26, "cs": 27, "ca": 29, "en_GB": 30, "hu": 31,
    "be": 32, "gl": 33, "nb": 34, "nn": 34, "no": 34, "ga": 35,
    "zh_HK": 11,
}


def valid(language):
    if not isinstance(language, str) or not LANGUAGE.fullmatch(language):
        raise ValueError("Invalid UI language")
    return language


def profile_language(home=None):
    """Read the private ES setting, without using the firmware/Kodi locale."""
    from presentation import selected_language
    from profiles import state_directory
    try:
        if home is None:
            home = state_directory(os.environ["MASQELEC_DATA"])
        return valid(selected_language(Path(home)))
    except (OSError, ValueError, KeyError):
        return "es_ES"


def retroarch_language(language):
    language = valid(language)
    return RA_LANGUAGE.get(language, RA_LANGUAGE.get(language.split("_")[0], 0))


@lru_cache(maxsize=4)
def native_catalogs(directory=LOCALE):
    path = Path(directory) / "native.json"
    try:
        with path.open("rb") as stream:
            raw = stream.read(262145)
    except FileNotFoundError:
        return {}
    if len(raw) > 262144:
        raise ValueError("Oversized native language catalog")
    return json.loads(raw)


def asset_language(language):
    language = valid(language)
    return next((key for key in (language, language.split("_")[0]) if key in ASSET_LANGUAGES), "en")


def translator(language, locale_dir=None):
    language = valid(language)
    directory = Path(locale_dir) if locale_dir else LOCALE
    catalog = gettext.translation("masqelec", localedir=str(directory),
                                  languages=[language], fallback=True)
    catalogs = native_catalogs(directory)
    table = catalogs.get(language, catalogs.get(language.split("_")[0], {}))

    def translate(message):
        translated = catalog.gettext(message)
        return table.get(message, message) if translated == message else translated
    return translate

VIDEO_LABELS = ("Video (Libretro)", "Automatic", "Automatic (fullscreen)", "Inherit",
                "Fullscreen", "Original (core)", "Vertical synchronization (VSync)",
                "Graphics backend", "Vulkan (experimental)")


def video_labels(language):
    translate = translator(language)
    labels = [translate(label) for label in VIDEO_LABELS]
    if any(not label or any(char in label for char in "|\r\n") for label in labels):
        return "|".join(VIDEO_LABELS)
    return "|".join(labels)


def frontend_labels(language):
    """One locale/config read and translator for the frontend labels."""
    translate = translator(language)
    originals = ("Preparing game...", "Returning to Kodi...", *VIDEO_LABELS)
    labels = [translate(label) for label in originals]
    if any(not label or any(char in label for char in "|\r\n") for label in labels):
        labels = originals
    return "|".join((language, *labels))


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).absolute().parent))
    labels = {"prepare": "Preparing game...", "return": "Returning to Kodi..."}
    if sys.argv[1:] == ["frontend"]:
        print(frontend_labels(profile_language()))
        sys.exit(0)
    if sys.argv[1:] == ["video"]:
        print(video_labels(profile_language()))
        sys.exit(0)
    if len(sys.argv) != 2 or sys.argv[1] not in labels:
        sys.exit(2)
    print(translator(profile_language())(labels[sys.argv[1]]))
