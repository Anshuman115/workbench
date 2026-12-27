"""Generate the application mark: a stage stack inside a rounded tile.

Run from the repository root: .venv/bin/python scripts/make_favicons.py
Writes the favicons and install icons in workflow_app/static, and the icons in extension/icons.
"""

from pathlib import Path

from PIL import Image, ImageDraw

TILE = (30, 31, 37, 255)
BARS = ((255, 143, 112, 255), (116, 181, 255, 255), (98, 211, 157, 255))
SIZES = (16, 32, 48, 64, 128)
INSTALL_SIZES = (192, 512)
EXTENSION_SIZES = (16, 32, 48, 128)


def draw(size):
    scale = 4
    canvas = size * scale
    image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw_ctx = ImageDraw.Draw(image)
    radius = int(canvas * 0.22)
    draw_ctx.rounded_rectangle([0, 0, canvas - 1, canvas - 1], radius=radius, fill=TILE)
    stroke = max(int(canvas * 0.105), 3)
    left = int(canvas * 0.25)
    widths = (0.50, 0.33, 0.17)
    tops = (0.33, 0.5, 0.67)
    for width, top, colour in zip(widths, tops, BARS):
        x0, x1 = left, left + int(canvas * width)
        y = int(canvas * top)
        draw_ctx.rounded_rectangle([x0, y - stroke // 2, x1, y + stroke // 2], radius=stroke // 2, fill=colour)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def maskable(size):
    """Android crops this one to its own shape, so the tile fills the square and the bars stay in the middle."""
    image = Image.new("RGB", (size, size), TILE[:3])
    mark = draw(int(size * 0.7))
    image.paste(mark, ((size - mark.width) // 2,) * 2, mark)
    return image


def main():
    root = Path(__file__).resolve().parent.parent
    static = root / "workflow_app" / "static"
    largest = draw(max(SIZES))
    largest.save(static / "favicon.ico", format="ICO", sizes=[(size, size) for size in (16, 32, 48, 64)])
    for size in INSTALL_SIZES:
        draw(size).save(static / f"icon-{size}.png", optimize=True)
    maskable(512).save(static / "icon-maskable-512.png", optimize=True)
    icons = root / "extension" / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    for size in EXTENSION_SIZES:
        draw(size).save(icons / f"{size}.png", optimize=True)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32">'
        '<rect width="32" height="32" rx="8" fill="#1e1f25"/>'
        '<g stroke-linecap="round" stroke-width="3.4">'
        '<path stroke="#ff8f70" d="M8 10.5h16"/>'
        '<path stroke="#74b5ff" d="M8 16h10.5"/>'
        '<path stroke="#62d39d" d="M8 21.5h5.5"/>'
        "</g></svg>"
    )
    (static / "favicon.svg").write_text(svg + "\n")
    print({"ico": str(static / "favicon.ico"), "svg": str(static / "favicon.svg"), "sizes": SIZES})


if __name__ == "__main__":
    main()
