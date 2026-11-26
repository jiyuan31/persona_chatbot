"""Sticker albums: one album a season, filled by finishing games.

How it works (tried out first in a preview, then built as agreed):

* Albums follow the calendar quarters (January to March, April to June, July
  to September, October to December), so every year has four, none crossing
  New Year, each three months long. In the north the first quarter is winter;
  in the south (from the profile's country), summer.
* Each album has 33 stickers, picked for that season and year from a larger
  seasonal pool: the same for everyone, partly new each year.
* The first game a player finishes each day earns that day's sticker (at
  most one a day: something to come back for, never a streak to lose). The
  game played only nudges which sticker it is (sorting vegetables may bring
  an onion); any game can bring any sticker, so no game is needed and none
  owns a sticker.
* Nothing new is stored: albums are worked out from the games already
  finished, so earlier games count, and nothing can be lost. A game stopped
  early earns nothing.
* After a year of playing, a "year of games together" sticker.
* A "day" is the player's own, midnight to midnight where they are (the
  browser sends its time zone), not the server's: a game at 9 pm in New
  York counts for that day, not the next.
"""

import json
import os
import random
from collections.abc import Iterable
from pathlib import Path
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .models import GameOption

MEDIA_BASE_URL = os.getenv("MEDIA_BASE_URL", "http://localhost:8000/media").rstrip("/")
ALBUM_SIZE = 33

_SORT = set(
    "ambulance ant bowler-hat broccoli cheese chips coffee crown doughnut dragonfly dress fan flat-cap "
    "fried-egg grandfather-clock grasshopper harp helicopter hen honey horse hot-air-balloon hot-water-bottle "
    "lantern lemon lemonade lollipop lorry motorbike mouse onion orange-juice pea-pod pizza pliers pocket-watch "
    "roast-chicken sailing-boat sausages shoe shower snowman sock spanner squirrel strawberry street-lamp "
    "sunglasses sun-hat table tambourine teddy-bear toilet toothpaste top-hat torch trainer wall-clock wardrobe "
    "whale winter-coat".split()
)
_MEMORY = set(
    "alarm-clock bicycle biscuit-tin bus camera chalk-slate cinema-ticket hand-whisk iron kite knitting letter "
    "milk-bottles picnic-basket radio record-player rotary-phone sewing-machine steam-train suitcase television "
    "typewriter wristwatch".split()
)
_MATCHING = set("apple bird cat dog elephant fish flower sun teacup tree".split())


def picture_path(name: str) -> str:
    """Where a sticker's picture is, under media/games (the games' own drawings)."""
    if name in _SORT:
        return f"sort-it-out/items/{name}.svg"
    if name in _MEMORY:
        return f"memory-lane/pictures/{name}.svg"
    if name in _MATCHING:
        return f"picture-matching/{name}.svg"
    return f"odd-one-out/items/{name}.svg"


def _label(name: str) -> str:
    text = name.replace("-", " ")
    return text[:1].upper() + text[1:]


# The album shows each sticker in its season: the game's drawing on the
# season's backdrop with a touch of the season (snow on top, a spring
# flower, a glint of sunshine, an autumn leaf), and a few dressed for it
# (a cat in a scarf, a Christmas cake). The games keep their plain
# pictures. Drawn by scripts/stickers/make_all.py.
_SEASON_LABELS: dict[str, dict[str, str]] = json.loads(
    (Path(__file__).with_name("sticker_labels.json")).read_text(encoding="utf-8")
)


def sticker_path(name: str, season: str) -> str:
    """A sticker's seasonal picture, under media/games."""
    return f"stickers/{season}/{name}.svg"


def sticker_label(name: str, season: str) -> str:
    """Its name in that season ("Camera in the snow"), or its plain name."""
    return _SEASON_LABELS.get(season, {}).get(name) or _label(name)


# Each season: its album title, its cover until the first sticker, and its pool.
SEASONS: dict[str, dict[str, Any]] = {
    "winter": {
        "title": "Winter cosy",
        "cover": "snowman",
        "pool": (
            "snowman winter woolly-hat gloves hot-water-bottle teapot candle cake teddy-bear winter-coat slipper "
            "scarf pillow bed sofa lamp light-bulb alarm-clock wall-clock television rotary-phone chocolate coffee "
            "milk-bottles roast-chicken sausages pizza chips crown top-hat bowler-hat piano harp violin knitting "
            "book lantern radio typewriter cat dog teacup grandfather-clock pocket-watch biscuit-tin"
        ).split(),
    },
    "spring": {
        "title": "Spring garden",
        "cover": "tulip",
        "pool": (
            "tulip daisy rose flower bee butterfly ladybird dragonfly grasshopper robin sparrow duck pigeon hen sheep "
            "horse rabbit ant bird tree kite bicycle umbrella rain watering-can spade wheelbarrow pea-pod carrot "
            "cabbage lemon cherries strawberry spring camera chalk-slate letter cat dog teapot cake picnic-basket "
            "broccoli onion apple"
        ).split(),
    },
    "summer": {
        "title": "Summer seaside",
        "cover": "sun",
        "pool": (
            "sun ice-cream sailing-boat strawberry sunglasses sun-hat picnic-basket crab starfish lemonade "
            "hot-air-balloon sandals fan orange-juice fish whale salmon ball banana orange lollipop doughnut guitar "
            "drum trumpet camera suitcase steam-train bus aeroplane cinema-ticket helicopter cherries grapes pear "
            "lemon bicycle kite teapot cake motorbike tambourine"
        ).split(),
    },
    "autumn": {
        "title": "Autumn harvest",
        "cover": "oak",
        "pool": (
            "oak owl pear apple grapes wheelbarrow squirrel mouse boot scarf umbrella rain lantern torch street-lamp "
            "candle bread cheese honey potato onion biscuit-tin radio record-player knitting typewriter letter "
            "chalk-slate sewing-machine teapot picnic-basket alarm-clock pocket-watch grandfather-clock cake coffee "
            "teddy-bear hand-whisk iron rotary-phone book hot-water-bottle cat tree cabbage broccoli cinema-ticket "
            "camera violin"
        ).split(),
    },
}
NORTH_QUARTERS = ("winter", "spring", "summer", "autumn")
FLIP = {"winter": "summer", "summer": "winter", "spring": "autumn", "autumn": "spring"}
MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

# Pictures that suit a game: only a nudge for which sticker comes next.
SUITS: dict[str, frozenset[str]] = {
    "friendly_trivia": frozenset("owl oak bee butterfly ladybird whale robin".split()),
    "picture_matching": frozenset("apple cat tree flower bird sun fish dog teacup".split()),
    "odd_one_out": frozenset("boot scarf umbrella rain watering-can sandals sunglasses sun-hat woolly-hat gloves".split()),
    "word_unscramble": frozenset("teapot picnic-basket lantern guitar cherry banana".split()),
    "everyday_maths": frozenset("bread cheese biscuit-tin lemonade coffee cake".split()),
    "memory_lane": frozenset(
        "radio record-player knitting bicycle kite camera steam-train cinema-ticket television rotary-phone "
        "typewriter sewing-machine letter hand-whisk iron milk-bottles".split()
    ),
    "what_comes_next": frozenset("alarm-clock pocket-watch grandfather-clock wall-clock".split()),
    "sort_it_out": frozenset(
        "potato onion honey pea-pod carrot cabbage strawberry lemon lollipop sausages pizza chips cheese bread "
        "apple pear grapes banana orange cherries broccoli".split()
    ),
    "noughts_crosses": frozenset("chalk-slate letter".split()),
    "word_search": frozenset(
        "wheelbarrow squirrel mouse rose robin sparrow crab starfish sailing-boat snowman winter-coat "
        "hot-water-bottle".split()
    ),
    "daily_puzzle": frozenset("candle lantern torch street-lamp".split()),
}

# Countries (profile ``country_other`` codes) where the seasons are the other
# way round. Everyone else, including "prefer not to say", is northern.
SOUTHERN = frozenset(
    "au nz za ar cl uy py br bo pe na bw zw mz mg mw zm ao ls sz mu fj to ws vu nc pf sb".split()
)

ANNIVERSARY = ("year-together", "A year of games together", "cake")


def is_southern(profile_values: dict[str, Any] | None) -> bool:
    values = profile_values or {}
    return values.get("country") == "other" and str(values.get("country_other") or "") in SOUTHERN


def quarter_of(day: date) -> int:
    """0 for January to March, up to 3 for October to December."""
    return (day.month - 1) // 3


def season_of(quarter: int, southern: bool) -> str:
    north = NORTH_QUARTERS[quarter]
    return FLIP[north] if southern else north


def album_stickers(season: str, year: int) -> list[str]:
    """This season's album for this year: 33 from its pool, the same for everyone."""
    return random.Random(f"sticker-album:{season}:{year}").sample(SEASONS[season]["pool"], ALBUM_SIZE)


def _sticker(name: str, season: str, earned_on: date | None = None) -> GameOption:
    return GameOption(
        id=name,
        label=sticker_label(name, season),
        # The season, for "You earned a new autumn sticker"; the day, for the caption.
        description=f"{season}|{earned_on.isoformat()}" if earned_on else season,
        image_url=f"{MEDIA_BASE_URL}/games/{sticker_path(name, season)}",
    )


def zone_named(name: str | None) -> tzinfo:
    """The player's time zone from its name ("America/New_York"), as the
    browser gives it; UTC when there is none or it is not a real zone."""
    if not name or len(name) > 64:
        return UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def _aware(when: datetime) -> datetime:
    # Timestamps saved without a zone are UTC.
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def day_of(when: datetime, zone: tzinfo = UTC) -> date:
    """The player's calendar day at that moment."""
    return _aware(when).astimezone(zone).date()


def sticker_days(finished: Iterable[tuple[str, datetime]], zone: tzinfo = UTC) -> list[tuple[date, str]]:
    """(day, game) for each day's first finished game, oldest first: the days
    that earned a sticker. ``finished`` is (game id, when it was finished);
    the days are the player's own, in ``zone``."""
    first: dict[date, tuple[datetime, str]] = {}
    for game_id, when in finished:
        moment = _aware(when)
        day = day_of(moment, zone)
        if day not in first or moment < first[day][0]:
            first[day] = (moment, game_id)
    return [(day, first[day][1]) for day in sorted(first)]


def build_albums(
    finished: Iterable[tuple[str, datetime]],
    *,
    southern: bool,
    zone: tzinfo = UTC,
) -> dict[tuple[int, int], list[tuple[str, date]]]:
    """Every album with stickers: (year, quarter) -> [(sticker, day earned)]."""
    albums: dict[tuple[int, int], list[tuple[str, date]]] = {}
    for day, game_id in sticker_days(finished, zone):
        key = (day.year, quarter_of(day))
        have = albums.setdefault(key, [])
        if len(have) >= ALBUM_SIZE:
            continue
        season = season_of(key[1], southern)
        owned = {name for name, _ in have}
        left = [name for name in album_stickers(season, key[0]) if name not in owned]
        suited = [name for name in left if name in SUITS.get(game_id, frozenset())]
        have.append(((suited or left)[0], day))
    return albums


def new_sticker_for(
    finished: Iterable[tuple[str, datetime]],
    *,
    southern: bool,
    just_finished: datetime,
    zone: tzinfo = UTC,
) -> tuple[GameOption | None, str | None]:
    """What finishing a game just now brought: (the new sticker, None), or
    (None, a short note): today's sticker was already earned, or the album
    is full."""
    finished = list(finished)
    moment = _aware(just_finished)
    today = day_of(moment, zone)
    earlier_today = [when for _, when in finished if day_of(when, zone) == today and _aware(when) < moment]
    if earlier_today:
        return None, "Today’s new sticker is already in your album. Come back tomorrow for another."
    album = build_albums(finished, southern=southern, zone=zone).get((today.year, quarter_of(today)), [])
    last = album[-1] if album else None
    if last is None or last[1] != today:
        season = SEASONS[season_of(quarter_of(today), southern)]["title"]
        return None, f"Your {season} album is complete. A new album starts next season."
    return _sticker(last[0], season_of(quarter_of(today), southern), today), None


def collection_view(
    finished: Iterable[tuple[str, datetime]],
    *,
    southern: bool,
    today: date | None = None,
    zone: tzinfo = UTC,
) -> dict[str, Any]:
    """Everything the Games page shows: this season's album, the shelf of
    albums by year (with this year's later quarters still to come), and the
    anniversary sticker once a year has passed."""
    finished = list(finished)
    today = today or datetime.now(zone).date()
    albums = build_albums(finished, southern=southern, zone=zone)
    days = sticker_days(finished, zone)
    current_key = (today.year, quarter_of(today))

    def album_json(key: tuple[int, int]) -> dict[str, Any]:
        year, quarter = key
        season = season_of(quarter, southern)
        have = albums.get(key, [])
        cover = have[0][0] if have else SEASONS[season]["cover"]
        return {
            "id": f"{year}-q{quarter + 1}",
            "year": year,
            "quarter": quarter + 1,
            "season": season,
            "title": SEASONS[season]["title"],
            "months": f"{MONTHS[quarter * 3]} to {MONTHS[quarter * 3 + 2]}",
            "total": ALBUM_SIZE,
            "cover_url": f"{MEDIA_BASE_URL}/games/{sticker_path(cover, season)}",
            "stickers": [
                {
                    "id": name,
                    "label": sticker_label(name, season),
                    "image_url": f"{MEDIA_BASE_URL}/games/{sticker_path(name, season)}",
                    "earned_on": day.isoformat(),
                }
                for name, day in have
            ],
        }

    keys = sorted(set(albums) | {current_key}, reverse=True)
    coming = [
        {
            "id": f"{today.year}-q{quarter + 1}",
            "year": today.year,
            "quarter": quarter + 1,
            "season": season_of(quarter, southern),
            "title": SEASONS[season_of(quarter, southern)]["title"],
            "starts": MONTHS[quarter * 3],
        }
        for quarter in range(current_key[1] + 1, 4)
    ]
    started = days[0][0] if days else None
    anniversary = None
    if started and today >= started + timedelta(days=365):
        sticker_id, label, picture = ANNIVERSARY
        anniversary = {
            "id": sticker_id,
            "label": label,
            "image_url": f"{MEDIA_BASE_URL}/games/{picture_path(picture)}",
        }
    return {
        "today": today.isoformat(),
        "today_earned": bool(days and days[-1][0] == today),
        "current": f"{current_key[0]}-q{current_key[1] + 1}",
        "albums": [album_json(key) for key in keys],
        "coming": coming,
        "anniversary": anniversary,
        "started_on": started.isoformat() if started else None,
        "has_any": bool(days),
    }
