"""Flag colours in each sticker variant that sit too close to its backdrop tint."""
import re
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
BG = {"winter": "#e4edf8", "spring": "#ecf6e2", "summer": "#e1f0fb", "autumn": "#fbe8cf"}


def lum(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


for f in sorted(OUT.glob("*-dressed.svg")):
    season = next(s for s in BG if f"-{s}-" in f.name)
    text = f.read_text(encoding="utf-8")
    drawing = text.split("scale(0.82)\">", 1)[1]
    fills = set(re.findall(r'fill="(#[0-9a-fA-F]{3,6})"', drawing))
    low = sorted((round(ratio(c, BG[season]), 2), c) for c in fills if ratio(c, BG[season]) < 1.35)
    if low:
        print(f.name, low)
