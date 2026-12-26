"""Строит theme.css из доминирующего цвета аватарки."""
import colorsys
import sys
from pathlib import Path

from PIL import Image


def palette(image):
    """Одна палитра для статической сборки и для живого профиля."""
    small = image.convert("RGB").resize((96, 96)).quantize(colors=10)
    colors = small.getpalette()
    hue, best_score = 0.6, -1
    for count, idx in small.getcolors():
        r, g, b = colors[idx * 3:idx * 3 + 3]
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if v < 0.25 or s < 0.15:
            continue
        score = count * (0.3 + s) * v
        if score > best_score:
            hue, best_score = h, score

    def color(saturation, lightness):
        rgb = colorsys.hls_to_rgb(hue, lightness, saturation)
        return "#%02x%02x%02x" % tuple(round(c * 255) for c in rgb)

    return {
        "night": color(0.45, 0.08),
        "deep": color(0.40, 0.16),
        "frost": color(0.35, 0.94),
        "mist": color(0.20, 0.66),
        "lamp": color(0.85, 0.72),
    }


def stylesheet(theme):
    lamp = ", ".join(map(str, bytes.fromhex(theme["lamp"][1:])))
    props = "".join(f"    --{key}: {value};\n" for key, value in theme.items())
    return f":root {{\n{props}    --lamp-rgb: {lamp};\n}}\n"


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "img/avatar.jpg"
    out = sys.argv[2] if len(sys.argv) > 2 else "theme.css"
    with Image.open(src) as image:
        css = stylesheet(palette(image))
    Path(out).write_text(css, encoding="utf-8")
    print(css)
