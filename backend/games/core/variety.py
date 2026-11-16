"""Picking a game's questions so a player meets new ones before repeats.

Each game draws a few items (questions, words, rounds, pictures) from a pool.
Drawn at random each time, a second game repeated about half the first; so a
new game takes items this player has not seen first, then the ones seen
longest ago, and only then the most recent.
"""

import random
from collections.abc import Iterable, Sequence

# How many of the player's latest games of the same kind to look back over.
RECENT_GAME_LOOKBACK = 20


def pick_fresh(
    pool: Iterable[str],
    k: int,
    recently_seen: Sequence[str] = (),
    *,
    rng: random.Random | None = None,
) -> list[str]:
    """``k`` ids from ``pool``, in random order: unseen ones first, then the
    ones seen longest ago. ``recently_seen`` is most recent first (it may
    repeat ids and include ids not in the pool)."""
    rng = rng or random
    pool = list(dict.fromkeys(pool))
    if not 0 <= k <= len(pool):
        raise ValueError("Cannot pick more items than the pool holds.")
    last_seen: dict[str, int] = {}
    for position, item_id in enumerate(recently_seen):
        last_seen.setdefault(item_id, position)

    unseen = [item_id for item_id in pool if item_id not in last_seen]
    rng.shuffle(unseen)
    # Seen longest ago (furthest down the list) first.
    seen = sorted(
        (item_id for item_id in pool if item_id in last_seen),
        key=lambda item_id: -last_seen[item_id],
    )
    chosen = (unseen + seen)[:k]
    rng.shuffle(chosen)
    return chosen


def reached(item_ids: Sequence[str], current_index: int, finished: bool) -> list[str]:
    """The items a game actually showed: those before the current one, and the
    current one too unless the game ended there (``current_index`` is then one
    past the last shown)."""
    shown = current_index if finished else current_index + 1
    return list(item_ids[: max(0, shown)])
