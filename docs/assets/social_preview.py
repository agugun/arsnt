"""Render the repository's 1280 × 640 social preview with Pillow and Noto Sans.

    python docs/assets/social_preview.py docs/assets/social-preview.png

The contour lines are decorative and do not represent study data.
"""
import math
import sys

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, SCALE = 1280, 640, 3
NAVY, WHITE, MINT = "#102b3e", "#ffffff", "#8ee2d1"


def render():
    canvas = Image.new("RGB", (WIDTH * SCALE, HEIGHT * SCALE), NAVY)
    draw = ImageDraw.Draw(canvas)

    def label(y, text, size, weight="Regular", color=WHITE):
        path = f"/usr/share/fonts/truetype/noto/NotoSans-{weight}.ttf"
        font = ImageFont.truetype(path, size * SCALE)
        draw.text((84 * SCALE, y * SCALE), text, font=font, fill=color, anchor="lt")

    # Nested contours evoke a structure map without implying measured values.
    for ring in range(12):
        points = []
        for degree in range(361):
            t = math.radians(degree)
            r = (38 + ring * 19) * (1 + .12 * math.sin(3 * t) + .06 * math.cos(5 * t))
            x = 1030 + r * math.cos(t) * .9 + 2 * ring
            y = 301 + r * (math.sin(t) * 1.17 - .54 * math.cos(t))
            points.append((round(x * SCALE), round(y * SCALE)))
        draw.line(points, fill=MINT if ring == 4 else "#47777e", width=SCALE * 3, joint="curve")

    label(119, "ARSNT", 153, "Bold")
    label(304, "Reservoir simulation", 58)
    label(383, "workflows", 58)
    label(489, "Open-source tools · Optional AI", 36, "Bold", MINT)
    return canvas.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    render().save(sys.argv[1], optimize=True)
