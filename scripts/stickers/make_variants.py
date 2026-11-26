"""Preview of seasonal sticker variants: backdrop only, and dressed for the season.

Writes SVGs and an index.html into frontend-next/public/previews/sticker-variants.
The games' own pictures are only read, never changed.
"""

import math
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")  # persona_chatbot
MEDIA = ROOT / "media" / "games"
OUT = ROOT / "frontend-next" / "public" / "previews" / "sticker-variants"

SOURCES = {
    "cat": "picture-matching/cat.svg",
    "teddy-bear": "sort-it-out/items/teddy-bear.svg",
    "cake": "odd-one-out/items/cake.svg",
    "tree": "picture-matching/tree.svg",
    "camera": "memory-lane/pictures/camera.svg",
}
SEASONS = ["winter", "spring", "summer", "autumn"]
TITLES = {"winter": "Winter cosy", "spring": "Spring garden", "summer": "Summer seaside", "autumn": "Autumn harvest"}


def inner(name: str) -> str:
    """The drawing without its svg wrapper and background tile."""
    text = (MEDIA / SOURCES[name]).read_text(encoding="utf-8")
    body = text.split(">", 1)[1].rsplit("</svg>", 1)[0]
    return re.sub(r"<rect width=\"240\" height=\"240\"[^>]*/>", "", body, count=1).strip()


# ---- backdrops: a light tint and a few accents in the corners, behind the drawing ----

def leaf(x, y, angle, colour, size=1.0):
    return (
        f'<g transform="translate({x} {y}) rotate({angle}) scale({size})">'
        f'<path d="M0 -16 C10 -10 10 8 0 16 C-10 8 -10 -10 0 -16Z" fill="{colour}"/>'
        f'<path d="M0 -14 V14" stroke="#8a4a20" stroke-width="1.6" opacity=".55"/></g>'
    )


def snowflake(x, y, r, colour="#9db5d6"):
    arms = []
    for i in range(6):
        a = math.radians(i * 60)
        ex, ey = x + r * math.cos(a), y + r * math.sin(a)
        arms.append(f"M{x} {y}L{ex:.1f} {ey:.1f}")
        # little branches
        bx, by = x + r * 0.6 * math.cos(a), y + r * 0.6 * math.sin(a)
        for d in (-0.6, 0.6):
            cx, cy = bx + r * 0.3 * math.cos(a + d), by + r * 0.3 * math.sin(a + d)
            arms.append(f"M{bx:.1f} {by:.1f}L{cx:.1f} {cy:.1f}")
    return f'<path d="{" ".join(arms)}" stroke="{colour}" stroke-width="2.6" stroke-linecap="round"/>'


def starfish(x, y, r):
    points = []
    for i in range(10):
        a = math.radians(i * 36 - 90)
        d = r if i % 2 == 0 else r * 0.45
        points.append(f"{x + d * math.cos(a):.1f} {y + d * math.sin(a):.1f}")
    return f'<path d="M{" L".join(points)}Z" fill="#f08a4b" stroke="#b85a26" stroke-width="1.4" stroke-linejoin="round"/>'


def blossom(x, y, r, petal="#f4a6c0", centre="#f2c14e", edge=None):
    # On a sticker, a white flower gets a soft edge so it shows on pale ground.
    line = f' stroke="{edge}" stroke-width="1.6"' if edge else ""
    petals = "".join(
        f'<circle cx="{x + r * math.cos(math.radians(i * 72 - 90)):.1f}" cy="{y + r * math.sin(math.radians(i * 72 - 90)):.1f}" r="{r * 0.62:.1f}" fill="{petal}"{line}/>'
        for i in range(5)
    )
    return petals + f'<circle cx="{x}" cy="{y}" r="{r * 0.5:.1f}" fill="{centre}"/>'


BACKDROPS = {
    "autumn": (
        "#fbe8cf",
        leaf(26, 30, -30, "#e0893a")
        + leaf(48, 16, 40, "#c4552e", 0.75)
        + leaf(214, 34, 25, "#f2b84b")
        + leaf(24, 212, 60, "#c4552e", 0.85)
        + leaf(214, 214, -50, "#e0893a", 0.9),
    ),
    "winter": (
        "#e4edf8",
        snowflake(28, 30, 13)
        + snowflake(212, 26, 10)
        + snowflake(216, 76, 7)
        + snowflake(24, 84, 7)
        # Snow on the ground: white on top with a blue-grey edge, shading to
        # a cool blue at the bottom, so the tile's lower edge never melts
        # into a white page or card behind it.
        + '<linearGradient id="snow" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#ffffff"/><stop offset=".55" stop-color="#f2f6fb"/><stop offset="1" stop-color="#c9d8ec"/></linearGradient>'
        + '<path d="M0 214 Q40 202 80 212 T160 210 T240 212 V240 H0Z" fill="url(#snow)"/>'
        + '<path d="M0 214 Q40 202 80 212 T160 210 T240 212" fill="none" stroke="#a9bdd8" stroke-width="2.5"/>',
    ),
    "spring": (
        "#ecf6e2",
        blossom(28, 28, 9)
        + blossom(214, 30, 7, "#ffffff")
        + blossom(50, 16, 5, "#ffffff")
        + blossom(22, 214, 7, "#ffffff")
        + blossom(216, 212, 9),
    ),
    "summer": (
        "#e1f0fb",
        '<circle cx="18" cy="18" r="30" fill="#f7cf4a"/>'
        + "".join(
            f'<path d="M{18 + 38 * math.cos(math.radians(a)):.1f} {18 + 38 * math.sin(math.radians(a)):.1f}L{18 + 50 * math.cos(math.radians(a)):.1f} {18 + 50 * math.sin(math.radians(a)):.1f}" stroke="#f2b83a" stroke-width="5" stroke-linecap="round"/>'
            for a in (10, 35, 60, 80)
        )
        # The seaside: a band of sea with a white wave edge, then sand along
        # the bottom, with a shell and a starfish in the corners.
        + '<path d="M0 186 Q30 178 60 186 T120 186 T180 186 T240 186 V240 H0Z" fill="#7cc0e8"/>'
        + '<path d="M0 186 Q30 178 60 186 T120 186 T180 186 T240 186" fill="none" stroke="#ffffff" stroke-width="3"/>'
        + '<path d="M0 206 Q60 196 120 204 T240 202 V240 H0Z" fill="#f2d79b"/>'
        + '<path d="M18 226 a10 10 0 0 1 20 0Z" fill="#f4a6a0" stroke="#c0706a" stroke-width="1.5"/>'
        + '<path d="M22 226 l6 -9 M28 226 v-10 M34 226 l-6 -9" stroke="#c0706a" stroke-width="1.2"/>'
        + starfish(220, 222, 11),
    ),
}

SCALE = 0.82
SHIFT = 120 - 120 * SCALE


def tile(season: str | None, drawing: str, label: str) -> str:
    if season is None:
        bg, accents = "#fff5e8", ""
    else:
        bg, accents = BACKDROPS[season]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" role="img" aria-label="{label}">'
        f'<clipPath id="t"><rect width="240" height="240" rx="24"/></clipPath>'
        f'<g clip-path="url(#t)"><rect width="240" height="240" fill="{bg}"/>{accents}'
        + (f'<g transform="translate({SHIFT:.1f} {SHIFT:.1f}) scale({SCALE})">{drawing}</g>' if season else drawing)
        + "</g>"
        # A faint edge all round, so a pale backdrop keeps its shape on a white page.
        + ('<rect x="1" y="1" width="238" height="238" rx="23" fill="none" stroke="#1d2a3a" stroke-opacity=".16" stroke-width="2"/>' if season else "")
        + "</svg>"
    )


# ---- dressed for the season: drawn in the original 240 space ----

def cat(season):
    base = inner("cat")
    if season == "winter":
        extra = (
            '<path d="M82 124 Q120 146 158 124 L160 140 Q120 160 80 140Z" fill="#c8402f"/>'
            '<path d="M92 132 L96 146 M108 137 L110 151 M124 138 L124 152 M140 136 L138 150" stroke="#fff" stroke-width="4"/>'
            '<path d="M138 140 L158 140 L162 192 L144 192Z" fill="#c8402f"/>'
            '<path d="M142 156 H160 M143 172 H161" stroke="#fff" stroke-width="4"/>'
            '<path d="M146 192 v8 M152 192 v9 M158 192 v8" stroke="#c8402f" stroke-width="3" stroke-linecap="round"/>'
        )
        return base + extra, "Cat in a scarf"
    if season == "autumn":
        extra = (
            leaf(70, 204, -70, "#e0893a", 1.3) + leaf(100, 212, 80, "#c4552e", 1.2)
            + leaf(132, 210, -80, "#f2b84b", 1.3) + leaf(166, 206, 70, "#e0893a", 1.2)
            + leaf(150, 216, 20, "#c4552e", 1.0) + leaf(86, 218, -20, "#f2b84b", 1.0)
            + leaf(108, 56, -35, "#e0893a", 0.9)
        )
        return base + extra, "Cat in the leaves"
    if season == "spring":
        extra = blossom(92, 60, 11, edge="#c0607e") + blossom(120, 52, 12, "#ffffff", edge="#8a7a6a") + blossom(148, 60, 11, edge="#c0607e")
        return base + extra, "Cat with a flower crown"
    extra = (
        '<ellipse cx="120" cy="64" rx="66" ry="13" fill="#e9c46a" stroke="#9a7420" stroke-width="3"/>'
        '<path d="M88 64 Q88 26 120 26 Q152 26 152 64Z" fill="#f2d48a" stroke="#9a7420" stroke-width="3"/>'
        '<path d="M88 56 H152 V64 H88Z" fill="#d94a5a"/>'
    )
    return base + extra, "Cat in a sun hat"


def teddy(season):
    base = inner("teddy-bear")
    if season == "winter":
        extra = (
            '<path d="M80 72 Q80 32 120 32 Q160 32 160 72Z" fill="#4a78b8"/>'
            '<path d="M92 44 V70 M106 36 V70 M120 33 V70 M134 36 V70 M148 44 V70" stroke="#3c6499" stroke-width="3"/>'
            '<rect x="76" y="64" width="88" height="14" rx="7" fill="#ffffff" stroke="#3c6499" stroke-width="3"/>'
            '<circle cx="120" cy="28" r="11" fill="#ffffff" stroke="#3c6499" stroke-width="3"/>'
        )
        return base + extra, "Teddy in a woolly hat"
    if season == "autumn":
        # A big red umbrella held up over the bear's head, the handle in its right paw.
        extra = (
            '<path d="M176 22 V164" stroke="#5b3a22" stroke-width="6"/>'
            '<path d="M176 164 q0 14 -12 14" stroke="#5b3a22" stroke-width="6" fill="none" stroke-linecap="round"/>'
            '<path d="M70 34 Q76 -6 140 -8 Q204 -6 222 34 Q204 24 188 34 Q170 24 152 34 Q134 24 116 34 Q98 24 86 34 Q78 28 70 34Z" fill="#d9573b"/>'
            '<path d="M152 34 Q150 6 140 -8 M116 34 Q118 8 140 -8 M188 34 Q178 6 140 -8" stroke="#b8442c" stroke-width="2.5" fill="none"/>'
            '<path d="M40 70 l-4 10 M30 110 l-4 10 M210 80 l-4 10 M214 124 l-4 10" stroke="#6f9fd0" stroke-width="4" stroke-linecap="round"/>'
        )
        return base + extra, "Teddy with an umbrella"
    if season == "spring":
        extra = (
            '<path d="M70 176 Q56 140 58 104" stroke="#5f9e4f" stroke-width="5" fill="none" stroke-linecap="round"/>'
            '<path d="M62 140 Q44 132 42 118 Q58 122 62 140Z" fill="#6fb05e"/>'
            + "".join(
                f'<ellipse cx="{58 + 13 * math.cos(math.radians(a)):.1f}" cy="{96 + 13 * math.sin(math.radians(a)):.1f}" rx="9" ry="6" fill="#f7d54a" stroke="#b8860b" stroke-width="1.8" transform="rotate({a} {58 + 13 * math.cos(math.radians(a)):.1f} {96 + 13 * math.sin(math.radians(a)):.1f})"/>'
                for a in range(0, 360, 60)
            )
            + '<circle cx="58" cy="96" r="9" fill="#f29a2e"/>'
        )
        return base + extra, "Teddy with a daffodil"
    extra = (
        '<rect x="88" y="66" width="28" height="20" rx="8" fill="#1f2a36"/>'
        '<rect x="124" y="66" width="28" height="20" rx="8" fill="#1f2a36"/>'
        '<path d="M116 72 H124 M88 72 L78 68 M152 72 L162 68" stroke="#1f2a36" stroke-width="4" stroke-linecap="round"/>'
        '<path d="M94 70 l8 0" stroke="#7fa7c9" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M130 70 l8 0" stroke="#7fa7c9" stroke-width="3" stroke-linecap="round"/>'
    )
    return base + extra, "Teddy in sunglasses"


def cake(season):
    base = inner("cake")
    # Without its cherry and stem: each season has its own topping.
    base = re.sub(r'<path d="M120 86[^>]*/>', "", base)
    base = re.sub(r'<circle cx="120" cy="94"[^>]*/>', "", base)

    def outline(colour):
        # A firm edge round the cake, so pale icing and sponge never melt into the backdrop.
        return (
            '<path d="M50 112 A70 18 0 0 1 190 112 V184 A70 16 0 0 1 50 184 Z" fill="none" '
            f'stroke="{colour}" stroke-width="3.5" stroke-linejoin="round"/>'
        )

    if season == "winter":
        body = base.replace("#f5d7a1", "#8a5232").replace("#f4a9b8", "#ffffff")
        dots = "".join(f'<circle cx="{x}" cy="{y}" r="3" fill="#5a3018"/>' for x, y in [(66, 140), (90, 172), (118, 142), (146, 176), (172, 140), (78, 182), (160, 166)])
        holly = (
            '<path d="M120 98 Q100 84 86 96 Q96 100 94 108 Q104 104 120 98Z" fill="#2f7d3a"/>'
            '<path d="M120 98 Q140 84 154 96 Q144 100 146 108 Q136 104 120 98Z" fill="#2f7d3a"/>'
            '<circle cx="114" cy="92" r="7" fill="#d23a3a"/><circle cx="126" cy="92" r="7" fill="#d23a3a"/><circle cx="120" cy="84" r="7" fill="#d23a3a"/>'
        )
        return body + dots + outline("#5a3018") + holly, "Christmas cake"
    if season == "autumn":
        body = base.replace("#f4a9b8", "#d9954a").replace("#f5d7a1", "#e8c07a")
        apple = (
            '<circle cx="120" cy="88" r="17" fill="#c9412f"/>'
            '<path d="M120 72 Q121 64 126 60" stroke="#6b4423" stroke-width="4" fill="none" stroke-linecap="round"/>'
            '<path d="M124 68 Q136 58 144 66 Q134 74 124 68Z" fill="#5f9e4f"/>'
            '<path d="M112 82 q-3 4 -2 10" stroke="#ffffff" stroke-width="3" opacity=".6" fill="none" stroke-linecap="round"/>'
        )
        return body + outline("#8a5a22") + apple, "Apple cake"
    if season == "spring":
        # Strong lemon icing over a pale sponge, a firm outline, and daisies
        # with an edge so they stand out from the icing and the pale green.
        body = base.replace("#f4a9b8", "#f0b92e").replace("#f5d7a1", "#fbe9c4")
        leaves = (
            '<path d="M84 100 Q70 88 60 96 Q70 106 84 100Z" fill="#4f9a45"/>'
            '<path d="M156 100 Q170 88 180 96 Q170 106 156 100Z" fill="#4f9a45"/>'
        )

        def daisy(x, y, r):
            petals = "".join(
                f'<circle cx="{x + r * math.cos(math.radians(i * 72 - 90)):.1f}" cy="{y + r * math.sin(math.radians(i * 72 - 90)):.1f}" '
                f'r="{r * 0.62:.1f}" fill="#ffffff" stroke="#8a7a4a" stroke-width="1.8"/>'
                for i in range(5)
            )
            return petals + f'<circle cx="{x}" cy="{y}" r="{r * 0.5:.1f}" fill="#e08a1e"/>'

        daisies = daisy(98, 98, 10) + daisy(120, 88, 11) + daisy(142, 98, 10)
        return body + outline("#9a6a1e") + leaves + daisies, "Lemon cake with daisies"
    body = base.replace("#f4a9b8", "#ffffff")
    jam = '<path d="M50 150 A70 16 0 0 0 190 150 V158 A70 16 0 0 1 50 158 Z" fill="#d94a5a"/>'

    def berry(x, y):
        return (
            f'<path d="M{x} {y + 16} Q{x - 13} {y + 2} {x - 9} {y - 6} Q{x} {y - 10} {x + 9} {y - 6} Q{x + 13} {y + 2} {x} {y + 16}Z" fill="#e0353f"/>'
            f'<path d="M{x - 8} {y - 6} L{x} {y - 2} L{x + 8} {y - 6} L{x} {y - 12}Z" fill="#4f9a45"/>'
        )

    return body + jam + outline("#a0603a") + berry(98, 98) + berry(120, 90) + berry(142, 98), "Strawberry sponge"


def tree(season):
    base = inner("tree")
    if season == "winter":
        # Still a green tree, with snow lying along the top of it.
        body = (
            base.replace("#62a66c", "#4f8a64").replace("#78bb78", "#6a9f78").replace("#4c965d", "#3f7a55").replace("#b7d7a8", "#ffffff")
        )
        snow = (
            '<path d="M58 104 Q60 80 84 74 Q86 50 106 40 Q130 26 152 44 Q176 46 184 72 Q198 82 200 100 '
            'Q186 92 178 100 Q168 86 156 96 Q144 80 132 92 Q120 78 108 92 Q96 82 86 96 Q74 90 58 104Z" fill="#ffffff" stroke="#8fa9cc" stroke-width="3"/>'
            '<path d="M76 132 q10 -8 20 0 M146 128 q10 -8 20 0 M110 120 q8 -6 16 0" stroke="#ffffff" stroke-width="6" stroke-linecap="round" fill="none"/>'
        )
        return body + snow, "Tree in the snow"
    if season == "autumn":
        body = (
            base.replace("#62a66c", "#e0893a").replace("#78bb78", "#f2b84b").replace("#4c965d", "#c4552e").replace("#b7d7a8", "#e3b47c")
        )
        fallen = leaf(66, 204, 70, "#c4552e", 0.6) + leaf(176, 206, -60, "#f2b84b", 0.6) + leaf(160, 180, 30, "#e0893a", 0.55)
        return body + fallen, "Tree in autumn colours"
    if season == "spring":
        body = base.replace("#62a66c", "#8cc584").replace("#78bb78", "#a8d69a").replace("#4c965d", "#76b673")
        spots = "".join(blossom(x, y, 6) for x, y in [(70, 112), (100, 64), (128, 104), (160, 70), (186, 118), (96, 136), (150, 140)])
        return body + spots, "Tree in blossom"
    body = base.replace("#62a66c", "#3f8f4f").replace("#78bb78", "#5aa860").replace("#4c965d", "#2f7a42")
    swing = (
        '<path d="M150 150 V186 M170 150 V186" stroke="#7a5230" stroke-width="3"/>'
        '<rect x="144" y="184" width="32" height="7" rx="3" fill="#b5783f"/>'
    )
    return body + swing, "Tree with a swing"


def camera(season):
    """An everyday object given the season too: a touch on it, and its colours."""
    base = inner("camera")
    if season == "winter":
        # A dusting of snow on top, and a little hanging off the edge.
        snow = (
            '<path d="M92 60 Q96 50 106 52 Q114 46 124 50 Q134 46 142 52 Q150 52 150 62 Z" fill="#ffffff" stroke="#8fa9cc" stroke-width="3"/>'
            '<path d="M34 80 Q34 64 52 66 Q62 58 74 64 Q86 60 92 68 L150 68 Q160 60 172 66 Q184 58 194 66 Q208 64 206 80 '
            'Q196 76 188 82 Q178 76 168 82 Q158 76 148 80 L92 80 Q82 76 72 82 Q62 76 52 82 Q42 76 34 80Z" fill="#ffffff" stroke="#8fa9cc" stroke-width="3"/>'
            '<path d="M60 82 v8 M176 82 v10 M128 80 v6" stroke="#ffffff" stroke-width="5" stroke-linecap="round"/>'
        )
        return base + snow, "Camera in the snow"
    if season == "spring":
        # Pastel casing, and a flower tucked by the shutter button.
        # Lilac, not mint: a green case vanished into the spring green ground.
        body = base.replace("#3a3a3a", "#9f86cc").replace("#6b4f3a", "#f4b8c8")
        body += (
            '<path d="M90 72 L100 56 H140 L150 72 Z" fill="none" stroke="#5e4a8a" stroke-width="3" stroke-linejoin="round"/>'
            '<rect x="34" y="72" width="172" height="104" rx="12" fill="none" stroke="#5e4a8a" stroke-width="3.5"/>'
        )
        flower = blossom(84, 58, 9) + '<path d="M84 66 Q86 74 82 80" stroke="#5f9e4f" stroke-width="3" fill="none" stroke-linecap="round"/>'
        return body + flower, "Camera with a spring flower"
    if season == "summer":
        # A teal band, and the sun catching the lens.
        body = base.replace("#6b4f3a", "#2a9d9b")
        flare = (
            '<path d="M150 92 l6 -16 l6 16 l16 6 l-16 6 l-6 16 l-6 -16 l-16 -6Z" fill="#fff6c8"/>'
            '<circle cx="104" cy="140" r="5" fill="#fff6c8" opacity=".85"/>'
            '<circle cx="92" cy="154" r="3" fill="#fff6c8" opacity=".7"/>'
            '<path d="M128 108 l10 -10" stroke="#ffffff" stroke-width="4" stroke-linecap="round" opacity=".8"/>'
        )
        return body + flare, "Camera in the sunshine"
    # Warm sepia and leather, with a fallen leaf resting on top.
    body = base.replace("#3a3a3a", "#4a3426").replace("#6b4f3a", "#a5672f").replace("#3d5a80", "#7a5a3a").replace("#9fc3e6", "#e8c99a")
    return body + leaf(164, 60, 70, "#e0893a", 1.6) + leaf(70, 168, -20, "#c4552e", 1.1), "Camera with an autumn leaf"


DRESS = {"cat": cat, "teddy-bear": teddy, "cake": cake, "tree": tree, "camera": camera}
PLAIN = {"cat": "Cat", "teddy-bear": "Teddy bear", "cake": "Cake", "tree": "Tree", "camera": "Camera"}

def main():
    global cells
    OUT.mkdir(parents=True, exist_ok=True)
    cells = {}
    for name in SOURCES:
        (OUT / f"{name}-plain.svg").write_text(tile(None, inner(name), PLAIN[name]), encoding="utf-8")
        for season in SEASONS:
            (OUT / f"{name}-{season}-backdrop.svg").write_text(tile(season, inner(name), PLAIN[name]), encoding="utf-8")
            drawing, label = DRESS[name](season)
            if drawing:
                (OUT / f"{name}-{season}-dressed.svg").write_text(tile(season, drawing, label), encoding="utf-8")
            cells[(name, season)] = label


    def img(src, label, size=104):
        return f'<figure><img src="{src}" alt="" width="{size}" height="{size}"><figcaption>{label}</figcaption></figure>'


    rows = []
    for name in SOURCES:
        tds = [f"<th scope=row>{img(f'{name}-plain.svg', PLAIN[name] + ' (as in the games)')}</th>"]
        for season in SEASONS:
            parts = [img(f"{name}-{season}-backdrop.svg", "Backdrop only")]
            if cells[(name, season)]:
                parts.append(img(f"{name}-{season}-dressed.svg", cells[(name, season)]))
            else:
                parts.append('<figure class="none"><div>Backdrop only:<br>an everyday object</div></figure>')
            tds.append(f'<td class="{season}"><div class="pair">{"".join(parts)}</div></td>')
        rows.append(f"<tr>{''.join(tds)}</tr>")

    strips = []
    for season in SEASONS:
        items = []
        for name in SOURCES:
            src = f"{name}-{season}-dressed.svg" if cells[(name, season)] else f"{name}-{season}-backdrop.svg"
            items.append(f'<li><img src="{src}" alt="" width="64" height="64"></li>')
        strips.append(f'<div class="strip"><h3>{TITLES[season]}</h3><ul>{"".join(items)}</ul></div>')

    html = f"""<!doctype html>
    <html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Seasonal sticker variants</title>
    <style>
    :root {{ --text:#1d1d1f; --muted:#5b5b63; --line:#d9d4cb; --bg:#fbf8f3; --surface:#fff; }}
    body {{ margin:0; padding:24px 16px 48px; background:var(--bg); color:var(--text); font:17px/1.5 system-ui,sans-serif; }}
    main {{ max-width:1180px; margin:0 auto; }}
    h1 {{ font-size:1.6rem; margin:0 0 4px; }}
    p.lead {{ color:var(--muted); margin:0 0 20px; max-width:52em; }}
    .wrap {{ overflow-x:auto; }}
    table {{ border-collapse:separate; border-spacing:8px; }}
    th, td {{ background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:10px; vertical-align:top; }}
    thead th {{ font-size:1rem; text-align:left; }}
    .pair {{ display:flex; gap:10px; }}
    figure {{ margin:0; width:104px; }}
    figure img {{ display:block; border-radius:14px; }}
    figcaption {{ font-size:.8rem; color:var(--muted); margin-top:4px; line-height:1.3; }}
    figure.none div {{ width:104px; height:104px; display:grid; place-items:center; text-align:center; font-size:.8rem; color:var(--muted); border:2px dashed var(--line); border-radius:14px; }}
    h2 {{ margin:32px 0 6px; font-size:1.25rem; }}
    .strips {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(360px,1fr)); gap:12px; }}
    .strip {{ background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:10px 14px; }}
    .strip h3 {{ margin:0 0 8px; font-size:1rem; }}
    .strip ul {{ display:flex; gap:8px; margin:0; padding:0; list-style:none; }}
    .strip img {{ display:block; border-radius:10px; }}
    .hc .strip img, .hc figure img {{ outline:2px solid #000; }}
    label {{ display:inline-flex; gap:8px; align-items:center; margin:0 0 12px; }}
    </style></head>
    <body><main>
    <h1>Seasonal sticker variants</h1>
    <p class="lead">Each picture as the games show it, then for each season: the light seasonal backdrop alone, and a version dressed for the season. The games keep their plain pictures; these would be for the album only. The camera shows how an everyday object takes the season too: snow on it, a flower by the shutter, the sun on its lens, a leaf resting on it, and colours to match.</p>
    <label><input type="checkbox" id="hc"> Show with black edges (the app's default high-contrast look)</label>
    <div class="wrap" id="board"><table>
    <thead><tr><th>As in the games</th><th>Winter</th><th>Spring</th><th>Summer</th><th>Autumn</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div>
    <h2>How each album would look</h2>
    <p class="lead">The same five, dressed where they can be, at the size they are in the album.</p>
    <div class="strips" id="strips">{''.join(strips)}</div>
    </main>
    <script>
    document.getElementById('hc').addEventListener('change', e => document.body.classList.toggle('hc', e.target.checked));
    </script>
    </body></html>
    """
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
