"""Draws the LiveLang icon (pure shapes, no fonts or third-party art) and writes
livelang/assets/icon.png (256 px) and livelang/assets/icon.ico (16-256 px).

Run: .venv\\Scripts\\python tools\\make_icon.py
Design: purple rounded square (the app's accent), a white chat bubble with text lines
(the translation chat) and a cyan numbered badge (the numbered boxes on the preview).
"""
from pathlib import Path

from PIL import Image, ImageDraw

S = 1024  # drawn large, then downsampled for smooth edges
OUT = Path(__file__).resolve().parent.parent / "livelang" / "assets"


def _lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def draw(size: int = S) -> Image.Image:
    k = size / 1024
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # background: rounded square with a vertical purple gradient
    grad = Image.new("RGBA", (size, size))
    gd = ImageDraw.Draw(grad)
    top, bottom = (0xA9, 0x70, 0xFF), (0x5B, 0x1F, 0xC9)
    for y in range(size):
        gd.line([(0, y), (size, y)], fill=_lerp(top, bottom, y / size) + (255,))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=int(220 * k), fill=255)
    img.paste(grad, (0, 0), mask)

    d = ImageDraw.Draw(img)
    # chat bubble with a tail at the bottom left
    bx0, by0, bx1, by1 = 140 * k, 260 * k, 800 * k, 730 * k
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=int(110 * k), fill=(255, 255, 255, 255))
    d.polygon([(250 * k, 680 * k), (420 * k, 700 * k), (215 * k, 880 * k)], fill=(255, 255, 255, 255))

    # translated "text" lines
    ink = (0x3A, 0x14, 0x8C, 255)
    for (x0, x1), y in zip(((230, 560), (230, 640), (230, 520)), (375, 490, 605)):
        d.rounded_rectangle([x0 * k, (y - 32) * k, x1 * k, (y + 32) * k], radius=int(32 * k), fill=ink)

    # numbered badge (cyan circle with a "1" drawn as shapes)
    cx, cy, r = 755 * k, 275 * k, 150 * k
    d.ellipse([cx - r - 26 * k, cy - r - 26 * k, cx + r + 26 * k, cy + r + 26 * k], fill=(0x5B, 0x1F, 0xC9, 255))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(0x2E, 0xE6, 0xD6, 255))
    one = (0x10, 0x10, 0x18, 255)
    d.rounded_rectangle([cx - 22 * k, cy - 95 * k, cx + 30 * k, cy + 95 * k], radius=int(10 * k), fill=one)
    d.polygon([(cx - 22 * k, cy - 95 * k), (cx + 30 * k, cy - 95 * k), (cx - 80 * k, cy - 35 * k), (cx - 92 * k, cy - 70 * k)], fill=one)
    d.rounded_rectangle([cx - 70 * k, cy + 60 * k, cx + 78 * k, cy + 95 * k], radius=int(10 * k), fill=one)
    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    big.resize((256, 256), Image.LANCZOS).save(OUT / "icon.ico", sizes=[(s, s) for s in sizes])
    print("wrote", OUT / "icon.png", "and", OUT / "icon.ico")


if __name__ == "__main__":
    main()
