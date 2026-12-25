"""Малює іконку: куля з хвилями і кільце. Запускати лише якщо треба змінити вигляд."""
import math
from pathlib import Path
from PIL import Image, ImageDraw
HERE = Path(__file__).parent


def draw(n):
    k = 4; s = n * k
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.ellipse((0, 0, s - 1, s - 1), fill=(6, 15, 19, 255))
    c, r = s / 2, s * .30
    w = max(k * 1.1, s * .030)
    d.arc((s * .07, s * .07, s * .93, s * .93), 150, 262, fill=(56, 176, 207, 255), width=int(w * 1.1))
    d.arc((s * .07, s * .07, s * .93, s * .93), 330, 82, fill=(255, 154, 74, 255), width=int(w * 1.1))
    rows = 7 if n >= 48 else 5 if n >= 24 else 3
    for i in range(rows):                                   # хвилясті паралелі
        v = (i + .5) / rows * 2 - 1
        half = math.sqrt(1 - v * v) * r
        pts = [(c + x / 40 * half, c + v * r + math.sin(x / 40 * 4.2 + i * .9) * r * (.09 if n >= 24 else .05)) for x in range(-40, 41)]
        d.line(pts, fill=(255, 154 + int(50 * (1 - abs(v))), 74 + int(70 * (1 - abs(v))), 255), width=int(w * (1.15 if n >= 24 else 1.7)), joint="curve")
    return im.resize((n, n), Image.LANCZOS)


sizes = [16, 24, 32, 48, 64, 128, 256]
ims = [draw(n) for n in sizes]
ims[-1].save(HERE / "jarvis.ico", sizes=[(n, n) for n in sizes], append_images=ims[:-1])
ims[-1].save(HERE.parent / "app" / "jarvis" / "data" / "icon.png")
