"""Render the repository's 1280 × 640 social preview with Pillow and Noto Sans.

    python docs/assets/social_preview.py docs/assets/social-preview.png

The grid and wells are schematic and do not represent study data.
"""
import math
import sys

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, SCALE = 1280, 640, 3
INK, TEAL, PAPER = "#10334a", "#00796f", "#f5faf9"


def render():
    canvas = Image.new("RGB", (WIDTH * SCALE, HEIGHT * SCALE), PAPER)
    draw = ImageDraw.Draw(canvas)

    def label(y, text, size, weight="Regular", color=INK):
        path = f"/usr/share/fonts/truetype/noto/NotoSans-{weight}.ttf"
        font = ImageFont.truetype(path, size * SCALE)
        draw.text((74 * SCALE, y * SCALE), text, font=font, fill=color, anchor="lt")

    def line(points, color, width):
        draw.line([(round(x*SCALE), round(y*SCALE)) for x, y in points],
                  fill=color, width=round(width*SCALE), joint="curve")

    def grid(i, j, k=0):
        # Oblique view of a dipping, folded grid. Depth increases down the page.
        crest = math.exp(-((i - 7 - .27*j) / 4.4)**2)
        return 675 + i*19 + j*16, 343 - i*8 + j*11 - 68*crest + k*(17 + crest*2)

    # Front and side faces share the same corner points as the top.
    for face, length, layers in [
        (lambda i, k: grid(0, i, k), 12, ["#c9eae5", "#a5d9d2", "#83c5bf"]),
        (lambda i, k: grid(i, 12, k), 18, ["#e2f4ef", "#c4e8e0", "#a3d9d3"]),
    ]:
        for k in range(6):
            for i in range(length):
                cell = [face(i, k), face(i+1, k), face(i+1, k+1), face(i, k+1)]
                draw.polygon([(round(x*SCALE), round(y*SCALE)) for x, y in cell],
                             fill=layers[k//2])
                line(cell + cell[:1], "#539e9e", 1.1)

    for j in range(12):
        for i in range(18):
            cell = [grid(i, j), grid(i+1, j), grid(i+1, j+1), grid(i, j+1)]
            draw.polygon([(round(x*SCALE), round(y*SCALE)) for x, y in cell],
                         fill="#e0f5f0")
            line(cell + cell[:1], "#439c9b", 1.3)

    # A vertical well and a directional well, with open wellhead symbols.
    for i, j, top, offset in [(4, 4, 137, 0), (14, 7, 78, -100)]:
        x, y = grid(i, j)
        bore = [(x, top), (x, y+26)]
        for step in range(1, 21):
            t = step/20
            bore.append((x + offset*t*t, y + 26 + 64*t - (35 if offset else 0)*t*t))
        line(bore, PAPER, 10)
        line(bore, INK, 5)
        line([(x-14, top+14), (x+14, top+14)], INK, 5)
        for cy, radius, color in [(top, 9, INK), (y, 7, TEAL)]:
            draw.ellipse(((x-radius)*SCALE, (cy-radius)*SCALE,
                          (x+radius)*SCALE, (cy+radius)*SCALE),
                         fill=PAPER, outline=color, width=4*SCALE)

    label(84, "ARSNT", 145, "Bold")
    label(218, "/ar-SENT/.", 36, color=TEAL)
    label(274, "A Reservoir Simulation ageNT.", 36)
    label(369, "ARSNT integrates open-source tools and AI", 27, "Bold", TEAL)
    label(412, "to run and review reservoir simulations.", 27, "Bold", TEAL)

    font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 27 * SCALE)
    x = 74 * SCALE
    for tag in ("arsnt", "arsnt-studio"):
        width = round(draw.textlength(tag, font=font)) + 46 * SCALE
        draw.rounded_rectangle((x, 493*SCALE, x+width, 551*SCALE), radius=29*SCALE,
                               fill="#dcefeb", outline="#a6d5cd", width=SCALE)
        draw.text((x+width//2, 521*SCALE), tag, font=font, fill=INK, anchor="mm")
        x += width + 15 * SCALE
    return canvas.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    render().save(sys.argv[1], optimize=True)
