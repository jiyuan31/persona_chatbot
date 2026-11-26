"""Every album sticker, in each season it belongs to.

Each sticker gets the season's backdrop, a soft rim so it never melts into
a pale backdrop, and a touch of the season placed from the drawing's own
outline (shapes.json, from measure.cjs):

* winter: snow lying along its upward-facing edges
* spring: a flower tucked on one shoulder
* summer: a glint of sunshine at its top corner
* autumn: a leaf resting on top, and one fallen at its foot

The five drawn by hand (cat, teddy bear, cake, tree, camera) keep their own
outfits from make_variants.py. Weather pictures, and flowers in spring, are
already the season: backdrop only.

usage: python make_all.py <persona_chatbot dir> [--install]
Writes frontend-next/public/previews/sticker-variants/all/<season>/<name>.svg,
labels.json there, and all.html beside index.html, to look through. With
--install it also puts them where the album reads them:
media/games/stickers/<season>/<name>.svg and
backend/games/core/sticker_labels.json.

Adding a sticker to a season's pool (backend/games/core/collection.py):
1. refresh the list, python -m scripts.stickers.make_list (stickers.json),
   and the outlines, node measure.cjs <persona_chatbot dir> <this folder>
   (shapes.json; it uses sharp from frontend-next's packages)
2. python make_all.py <persona_chatbot dir>, look at all.html, then again
   with --install. tests/test_games.py checks every pool sticker has one.
"""

import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_variants as mv  # noqa: E402  (backdrops, leaf, blossom, the hand-drawn five)

HERE = Path(__file__).resolve().parent
ROOT = Path(sys.argv[1])
MEDIA = ROOT / "media" / "games"
OUT = ROOT / "frontend-next" / "public" / "previews" / "sticker-variants"
ALL = OUT / "all"

LIST = json.loads((HERE / "stickers.json").read_text(encoding="utf-8"))
SHAPES = json.loads((HERE / "shapes.json").read_text(encoding="utf-8"))
SEASONS = ["winter", "spring", "summer", "autumn"]

# Already the season, or weather: a touch would be odd (a flower on a tulip).
NO_TOUCH = {
    "winter": {"winter", "rain", "sun"},
    "spring": {"spring", "rain", "sun", "tulip", "daisy", "rose", "flower"},
    "summer": {"summer", "sun", "rain"},
    "autumn": {"rain", "sun"},
}
PHRASE = {
    "winter": "in the snow",
    "spring": "with a spring flower",
    "summer": "in the sunshine",
    "autumn": "with an autumn leaf",
}
LEAVES = ["#e0893a", "#c4552e", "#f2b84b"]


def pick(name: str, season: str, n: int) -> int:
    return int(hashlib.sha1(f"{name}/{season}".encode()).hexdigest(), 16) % n


def drawing(name: str) -> str:
    text = (MEDIA / LIST["pictures"][name]).read_text(encoding="utf-8")
    body = text.split(">", 1)[1].rsplit("</svg>", 1)[0]
    return re.sub(r"<rect width=\"240\" height=\"240\"[^>]*/>", "", body, count=1).strip()


def flat_runs(top: list[int], max_slope: float = 1.1, min_cols: int = 5) -> list[tuple[int, int]]:
    """Runs of columns (2px apart) where the top edge is gentle enough for
    snow to lie on: [(first, last)]."""
    ok = []
    for i in range(len(top)):
        a, b = top[max(0, i - 1)], top[min(len(top) - 1, i + 1)]
        ok.append(top[i] >= 0 and a >= 0 and b >= 0 and abs(b - a) / 4 <= max_slope)
    runs, start = [], None
    for i, good in enumerate(ok + [False]):
        if good and start is None:
            start = i
        elif not good and start is not None:
            if i - start >= min_cols:
                runs.append((start, i - 1))
            start = None
    return runs


def snow(shape) -> str:
    top = shape["top"]
    parts = []
    for a, b in flat_runs(top):
        upper, lower = [], []
        for i in range(a, b + 1):
            x, y = 2 * i, top[i]
            ramp = min(1.0, (i - a + 1) / 3, (b - i + 1) / 3)
            # Thick enough to read at album size: a soft heap on top, a few drips.
            upper.append(f"{x} {y - 4 - 2.4 * ramp * (1 + math.sin(i * 1.3)):.1f}")
            drip = 5 if i % 7 == 3 and ramp == 1 else 0
            lower.append(f"{x} {y + (7 + drip) * ramp:.1f}")
        d = "M" + " L".join(upper + lower[::-1]) + "Z"
        parts.append(
            f'<path d="{d}" fill="#ffffff" stroke="#8fa9cc" stroke-width="2.4" stroke-linejoin="round"/>'
        )
    return "".join(parts)


def column_at(shape, frac: float) -> int:
    x0, _, x1, _ = shape["box"]
    i = round((x0 + (x1 - x0) * frac) / 2)
    top = shape["top"]
    # nearest column that has drawing in it
    for d in range(0, 40):
        for j in (i - d, i + d):
            if 0 <= j < len(top) and top[j] >= 0:
                return j
    return i


def edged_leaf(x, y, angle, colour, size):
    # A leaf with a dark edge and vein: autumn colours sit close to the peach ground.
    return (
        f'<g transform="translate({x:.1f} {y:.1f}) rotate({angle}) scale({size})">'
        '<path d="M0 -16 C10 -10 10 8 0 16 C-10 8 -10 -10 0 -16Z" fill="' + colour + '" stroke="#7a3412" stroke-width="2"/>'
        '<path d="M0 -14 V18" stroke="#7a3412" stroke-width="1.8"/></g>'
    )


def autumn(name, shape) -> str:
    top, box = shape["top"], shape["box"]
    out = []
    runs = flat_runs(top, max_slope=0.9, min_cols=6)
    if runs:
        a, b = max(runs, key=lambda r: r[1] - r[0])
        i = (a + b) // 2
        size = 1.45 if b - a >= 12 else 1.1
        tilt = (-12, 8, 15)[pick(name, "autumn", 3)]
        out.append(edged_leaf(2 * i, top[i] - 7 * size, 90 + tilt, LEAVES[pick(name, "a1", 3)], size))
    else:
        # nowhere flat: one caught on its shoulder
        i = column_at(shape, 0.7)
        out.append(edged_leaf(2 * i, shape["top"][i] - 4, 120, LEAVES[pick(name, "a1", 3)], 1.2))
    # one fallen at its foot, where there is room
    if box[2] + 26 < 238:
        out.append(edged_leaf(box[2] + 14, box[3] - 8, 60, LEAVES[pick(name, "a2", 3)], 1.2))
    elif box[0] - 26 > 2:
        out.append(edged_leaf(box[0] - 14, box[3] - 8, -60, LEAVES[pick(name, "a2", 3)], 1.2))
    return "".join(out)


def spring(name, shape) -> str:
    left = pick(name, "spring", 2) == 0
    i = column_at(shape, 0.26 if left else 0.74)
    x, y = 2 * i, shape["top"][i]
    pink = pick(name, "petal", 3) != 0
    petal, edge = ("#f4a6c0", "#c0607e") if pink else ("#ffffff", "#8a7a6a")
    side = -1 if left else 1
    leaves = (
        f'<path d="M{x} {y + 4} q{side * 20} -3 {side * 26} 13 q{side * -18} 5 {side * -26} -13Z" fill="#5f9e4f" stroke="#3f7a35" stroke-width="1.6"/>'
    )
    return leaves + mv.blossom(x, y, 13, petal, "#f2c14e", edge=edge)


def summer(name, shape) -> str:
    i = column_at(shape, 0.8)
    x, y = 2 * i + 4, shape["top"][i] - 2
    pts = []
    for k in range(8):
        a = math.radians(k * 45 - 90)
        r = 18 if k % 2 == 0 else 5.5
        pts.append(f"{x + r * math.cos(a):.1f} {y + r * math.sin(a):.1f}")
    # A bright glint with an amber edge: pale yellow alone vanished on the sky.
    star = f'<path d="M{" L".join(pts)}Z" fill="#ffe36e" stroke="#b8780a" stroke-width="2.2" stroke-linejoin="round"/>'
    dots = (
        f'<circle cx="{x - 20}" cy="{y + 14}" r="4.5" fill="#ffe36e" stroke="#b8780a" stroke-width="1.6"/>'
        f'<circle cx="{x + 15}" cy="{y + 22}" r="3.2" fill="#ffe36e" stroke="#b8780a" stroke-width="1.4"/>'
    )
    return star + dots


TOUCH = {"winter": lambda n, s: snow(s), "spring": spring, "summer": summer, "autumn": autumn}

def rim(firm: bool) -> str:
    """A soft dark rim round the drawing's own shape; firmer for a drawing
    whose colours are close to the backdrop (a white pillow on winter blue)."""
    radius, opacity = (3.4, 0.78) if firm else (2.6, 0.45)
    return (
        '<filter id="stk-rim" x="-8%" y="-8%" width="116%" height="116%">'
        f'<feMorphology in="SourceAlpha" operator="dilate" radius="{radius}" result="grown"/>'
        f'<feFlood flood-color="#2b3440" flood-opacity="{opacity}"/>'
        '<feComposite in2="grown" operator="in" result="rim"/>'
        '<feMerge><feMergeNode in="rim"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
    )


CLASH = 0.3  # share of the drawing close to the backdrop's colour or brightness


def tile(season: str, art: str, touch: str, label: str, firm: bool = False) -> str:
    bg, accents = mv.BACKDROPS[season]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" role="img" aria-label="{label}">'
        f'<defs><clipPath id="stk-clip"><rect width="240" height="240" rx="24"/></clipPath>{rim(firm)}</defs>'
        f'<g clip-path="url(#stk-clip)"><rect width="240" height="240" fill="{bg}"/>{accents}'
        f'<g transform="translate({mv.SHIFT:.1f} {mv.SHIFT:.1f}) scale({mv.SCALE})">'
        f'<g filter="url(#stk-rim)">{art}</g>{touch}</g></g>'
        '<rect x="1" y="1" width="238" height="238" rx="23" fill="none" stroke="#1d2a3a" stroke-opacity=".16" stroke-width="2"/>'
        "</svg>"
    )


def variant(name: str, season: str) -> tuple[str, str]:
    label = LIST["labels"][name]
    shape = SHAPES[name]
    firm = shape["clash"][season] > CLASH
    if name in mv.DRESS:
        art, special = mv.DRESS[name](season)
        # The hand-drawn outfits are part of the drawing: rim them all together.
        # Their colours were chosen against the backdrop already.
        return tile(season, art, "", special), special
    if name in NO_TOUCH[season]:
        return tile(season, drawing(name), "", label, firm), label
    full = f"{label} {PHRASE[season]}"
    return tile(season, drawing(name), TOUCH[season](name, shape), full, firm), full


def main() -> None:
    labels: dict[str, dict[str, str]] = {}
    for season in SEASONS:
        folder = ALL / season
        folder.mkdir(parents=True, exist_ok=True)
        labels[season] = {}
        for name in LIST["seasons"][season]:
            svg, label = variant(name, season)
            (folder / f"{name}.svg").write_text(svg, encoding="utf-8")
            labels[season][name] = label
    (ALL / "labels.json").write_text(json.dumps(labels, indent=1), encoding="utf-8")

    sections = []
    for season in SEASONS:
        figs = "".join(
            f'<figure><img src="all/{season}/{n}.svg" alt="" loading="lazy"><figcaption>{labels[season][n]}</figcaption></figure>'
            for n in LIST["seasons"][season]
        )
        sections.append(
            f'<section><h2>{mv.TITLES[season]} <span>{len(LIST["seasons"][season])} stickers</span></h2>'
            f'<div class="grid">{figs}</div></section>'
        )
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Every seasonal sticker</title>
<style>
:root {{ --text:#1d1d1f; --muted:#5b5b63; --line:#d9d4cb; --bg:#fbf8f3; --surface:#fff; --size:104px; }}
body {{ margin:0; padding:24px 16px 48px; background:var(--bg); color:var(--text); font:17px/1.5 system-ui,sans-serif; }}
main {{ max-width:1180px; margin:0 auto; }}
h1 {{ font-size:1.6rem; margin:0 0 4px; }}
p.lead {{ color:var(--muted); margin:0 0 12px; max-width:52em; }}
.controls {{ display:flex; flex-wrap:wrap; gap:8px 20px; margin:0 0 8px; }}
section {{ background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:12px 16px 16px; margin:16px 0; }}
h2 {{ font-size:1.2rem; margin:0 0 10px; }}
h2 span {{ font-weight:400; color:var(--muted); font-size:.95rem; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(var(--size),1fr)); gap:12px 10px; }}
figure {{ margin:0; }}
figure img {{ display:block; width:var(--size); height:var(--size); border-radius:14px; }}
figcaption {{ font-size:.78rem; color:var(--muted); margin-top:4px; line-height:1.25; max-width:var(--size); }}
.small {{ --size:64px; }}
.small figcaption {{ display:none; }}
.hc figure img {{ outline:2px solid #000; }}
</style></head>
<body><main>
<h1>Every seasonal sticker</h1>
<p class="lead">All {sum(len(v) for v in LIST["seasons"].values())} album stickers, each in its season: the season's backdrop, a soft rim so it stands out, and a touch of the season (snow on top, a spring flower, a glint of sunshine, an autumn leaf). The cat, teddy bear, cake, tree and camera have their own outfits. Weather pictures, and flowers in spring, have the backdrop only. The games keep their plain pictures.</p>
<div class="controls">
<label><input type="checkbox" id="small"> Album size (64px)</label>
<label><input type="checkbox" id="hc"> Black edges (the app's high-contrast look)</label>
</div>
{''.join(sections)}
</main>
<script>
const b = document.body;
document.getElementById('small').addEventListener('change', e => b.classList.toggle('small', e.target.checked));
document.getElementById('hc').addEventListener('change', e => b.classList.toggle('hc', e.target.checked));
</script>
</body></html>
"""
    (OUT / "all.html").write_text(html, encoding="utf-8")
    print("wrote", sum(len(v) for v in labels.values()), "stickers")
    if "--install" in sys.argv:
        import shutil

        for season in SEASONS:
            target = MEDIA / "stickers" / season
            target.mkdir(parents=True, exist_ok=True)
            for name in LIST["seasons"][season]:
                shutil.copyfile(ALL / season / f"{name}.svg", target / f"{name}.svg")
        (ROOT / "backend" / "games" / "core" / "sticker_labels.json").write_text(
            json.dumps(labels, indent=1, ensure_ascii=False), encoding="utf-8"
        )
        print("installed into media/games/stickers and sticker_labels.json")


if __name__ == "__main__":
    main()
