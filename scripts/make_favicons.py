"""Generate the application mark: a stage stack inside a rounded tile.

Run from the repository root: .venv/bin/python scripts/make_favicons.py
Writes workflow_app/static/favicon.svg and workflow_app/static/favicon.ico.
"""

from pathlib import Path

from PIL import Image, ImageDraw

TILE = (26, 26, 26, 255)
STROKE = (242, 242, 242, 255)
SIZES = (16, 32, 48, 64, 128)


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
    for width, top in zip(widths, tops):
        x0, x1 = left, left + int(canvas * width)
        y = int(canvas * top)
        draw_ctx.rounded_rectangle([x0, y - stroke // 2, x1, y + stroke // 2], radius=stroke // 2, fill=STROKE)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main():
    root = Path(__file__).resolve().parent.parent
    static = root / "workflow_app" / "static"
    largest = draw(max(SIZES))
    largest.save(static / "favicon.ico", format="ICO", sizes=[(size, size) for size in (16, 32, 48, 64)])
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32">'
        '<rect width="32" height="32" rx="7" fill="#1c1c1c"/>'
        '<g stroke="#f5f5f5" stroke-linecap="round" stroke-width="3.4">'
        '<path d="M8 10.5h16"/>'
        '<path d="M8 16h10.5"/>'
        '<path d="M8 21.5h5.5"/>'
        "</g></svg>"
    )
    (static / "favicon.svg").write_text(svg + "\n")
    print({"ico": str(static / "favicon.ico"), "svg": str(static / "favicon.svg"), "sizes": SIZES})


if __name__ == "__main__":
    main()
