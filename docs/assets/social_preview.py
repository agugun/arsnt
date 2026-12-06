"""ARSNT's social preview, docs/assets/social-preview.png (1280x640, uploaded in the repository's Settings >
Social preview, #147): name, what it is, and a corner-point grid coloured like a saturation map.

    uv run --no-project --with pillow python docs/assets/social_preview.py docs/assets/social-preview.png
"""
import math
import sys
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 640
S = 2                                   # drawn at twice the size, then scaled down (smooth edges)
img = Image.new("RGB", (W * S, H * S), (13, 33, 48))
d = ImageDraw.Draw(img)
F = "/usr/share/fonts/truetype/noto/NotoSans-"
font = lambda w, px: ImageFont.truetype(f"{F}{w}.ttf", px * S)

def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

STOPS = [(0.0, (31, 76, 140)), (0.45, (38, 150, 160)), (0.75, (120, 190, 90)), (1.0, (236, 178, 60))]
def ramp(t):
    t = min(max(t, 0), 1)
    for (t0, c0), (t1, c1) in zip(STOPS, STOPS[1:]):
        if t <= t1:
            return lerp(c0, c1, (t - t0) / (t1 - t0))
    return STOPS[-1][1]

# the grid: a tilted block of cells, a gentle anticline, cells coloured by a smooth saturation-like field
NI, NJ = 22, 15
ox, oy = 680, 170                     # top-left corner
for j in range(NJ):
    for i in range(NI):
        def corner(ii, jj):
            x = ox + ii * 23 + jj * 11
            y = oy + jj * 22 - ii * 5 - 30 * math.exp(-((ii - 11) ** 2) / 60) + 4 * math.sin(jj * 0.7)
            return (x * S, y * S)
        quad = [corner(i, j), corner(i + 1, j), corner(i + 1, j + 1), corner(i, j + 1)]
        r = math.hypot((i - 7) / 8, (j - 6) / 6)
        val = 0.95 - 0.55 * r + 0.08 * math.sin(i * 0.9) * math.cos(j * 0.6)
        fade = min(1.0, (i + 1) / 6)          # fades into the background towards the text
        col = lerp((13, 33, 48), ramp(val), 0.25 + 0.6 * fade)
        d.polygon(quad, fill=col, outline=lerp((13, 33, 48), (200, 220, 230), 0.25 * fade))
# two wells
for (wi, wj, c) in ((7, 6, (255, 255, 255)), (16, 9, (120, 200, 255))):
    x = (ox + wi * 23 + wj * 11 + 12) * S
    y = (oy + wj * 22 - wi * 5 - 30 * math.exp(-((wi - 11) ** 2) / 60)) * S
    d.line([(x, y - 140 * S), (x, y + 6 * S)], fill=c, width=4 * S)
    d.ellipse([x - 9 * S, y - 148 * S, x + 9 * S, y - 130 * S], fill=c)

# the text
x0 = 72
d.text((x0 * S, 120 * S), "ARSNT", font=font("Bold", 150), fill=(255, 255, 255))
d.text((x0 * S, 300 * S), "A Reservoir Simulation ageNT", font=font("Regular", 40), fill=(186, 214, 230))
lines = ["From field data to a history-matched model,", "on OPM Flow and open-source engines."]
for k, ln in enumerate(lines):
    d.text((x0 * S, (380 + 40 * k) * S), ln, font=font("Regular", 28), fill=(225, 235, 240))
d.text((x0 * S, 478 * S), "AI agents orchestrate  ·  you approve every model", font=font("Bold", 28),
       fill=(236, 178, 60))
d.text((x0 * S, 566 * S), "github.com/agugun/arsnt  ·  free software, GPL-3.0", font=font("Regular", 22),
       fill=(130, 160, 178))

img.resize((W, H), Image.LANCZOS).save(sys.argv[1], optimize=True)
print("wrote", sys.argv[1])
