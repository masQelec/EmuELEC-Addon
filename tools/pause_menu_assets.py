"""Generate small immutable glyph atlases for the independent native pause menu.

The layout is the ABI of the pinned RetroArch patch (masqelec_pause.h);
no runtime fonts, image codecs, or extra SDL surfaces are needed.
"""
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/runtime"))
from native_i18n import ASSET_LANGUAGES, translator

WIDTH = 300
HEIGHT = 32
LABELS = ("Pause", "Resume", "Save state slot", "Save state", "Load state",
          "Restart game", "Exit game", "Confirm", "Cancel", "-", *tuple("0123456789"))
BYTES = WIDTH * HEIGHT * len(LABELS)


def assets():
    for language in sorted(ASSET_LANGUAGES):
        translate = translator(language)
        atlas = Image.new("L", (WIDTH, HEIGHT * len(LABELS)))
        for index, key in enumerate(LABELS):
            label = translate(key) if index < 9 else key
            limit = 198 if index == 2 else 16 if index >= 9 else WIDTH
            strip = Image.new("L", (WIDTH, HEIGHT))
            draw = ImageDraw.Draw(strip)
            for size in range(24, 11, -1):
                font = ImageFont.load_default(size=size)
                box = draw.textbbox((0, 0), label, font=font)
                if box[2] - box[0] <= limit and box[3] - box[1] <= HEIGHT:
                    break
            else:
                raise ValueError(f"Pause menu label does not fit: {language}: {key}")
            draw.text((-box[0], (HEIGHT - (box[3] - box[1])) // 2 - box[1]),
                      label, font=font, fill=255)
            if not strip.getbbox():
                raise ValueError(f"Empty pause menu label: {language}: {key}")
            atlas.paste(strip, (0, HEIGHT * index))
        data = atlas.tobytes()
        assert len(data) == BYTES
        yield f"resources/locale/{language}/pause-menu.mask", data
