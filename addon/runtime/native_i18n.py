"""Translations for addon-owned native UI, independent of Kodi."""
import gettext
from pathlib import Path
import re

SPANISH = {
    "Resume": "Continuar",
    "Save state": "Guardar estado",
    "Load state": "Cargar estado",
    "Save state slot": "Ranura de guardado",
    "Restart game": "Reiniciar juego",
    "Settings": "Configuración",
    "Exit game": "Salir del juego",
    "Automatic": "Automático",
    "Cancel": "Cancelar",
    "Confirm": "Confirmar",
    "Pause": "Pausa",
}


def translator(language, locale_dir=None):
    if not isinstance(language, str) or not re.fullmatch(r"[a-z]{2,3}(?:_[A-Z]{2})?", language):
        raise ValueError("Invalid UI language")
    directory = locale_dir or Path(__file__).resolve().parents[1] / "resources/locale"
    catalog = gettext.translation("masqelec", localedir=str(directory),
                                  languages=[language], fallback=True)

    def translate(message):
        translated = catalog.gettext(message)
        if translated == message and language.split("_")[0] == "es":
            return SPANISH.get(message, message)
        return translated
    return translate
