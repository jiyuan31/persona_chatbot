"""Write stickers.json: every album sticker's picture, name and season pools,
from backend/games/core/collection.py. Step 1 before measure.cjs and make_all.py.

usage (from persona_chatbot): python -m scripts.stickers.make_list
"""

import json
from pathlib import Path

from backend.games.core.collection import SEASONS, _label, picture_path

names = sorted({name for season in SEASONS.values() for name in season["pool"]})
listing = {
    "pictures": {name: picture_path(name) for name in names},
    "labels": {name: _label(name) for name in names},
    "seasons": {season: list(info["pool"]) for season, info in SEASONS.items()},
}
out = Path(__file__).resolve().parent / "stickers.json"
out.write_text(json.dumps(listing, indent=1), encoding="utf-8")
print("wrote", out, len(names), "pictures")
