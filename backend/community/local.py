"""Groups that serve one area, shown only to people who live there.

Most groups under ``resources/groups`` serve a whole country and are shown to
everyone in it. A local group (a county caregiver programme, a support group
that meets in one building) lists the places it serves in
``metadata.serves_places``, and optionally its U.S. state in
``metadata.serves_state``. It is shown only when the city or region in the
user's profile names one of those places.

The match is done here, on the server: the city a user typed is never sent to
anyone. It is a plain word match, so a place name shared by two states
("Bethlehem" in Pennsylvania and Georgia) matches both, unless the user also
typed another state ("Bethlehem, GA"). Each card says which area it serves.
"""

from difflib import SequenceMatcher
from typing import Any

from ..user_profile.places import US_STATE_NAMES, plain_text


# Two-letter codes and names, to tell "Bethlehem, PA" from "Bethlehem, GA".
US_STATES: dict[str, str] = {code: plain_text(name) for code, name in US_STATE_NAMES}


# How big an area a local group serves, smallest first: "Near you" lists the
# most local help first (``metadata.area_scope``, required on a local group).
AREA_SCOPES: tuple[str, ...] = ("town", "county", "region", "state")


def area_rank(metadata: dict[str, Any] | None) -> int:
    """Sort key: a local group by its area_scope, country-wide groups last."""
    scope = (metadata or {}).get("area_scope")
    if is_local(metadata) and scope in AREA_SCOPES:
        return AREA_SCOPES.index(scope)
    return len(AREA_SCOPES)


def _mentions(text: str, phrase: str) -> bool:
    """Whole words only: "york" is not in "new yorker", "pa" is not in "paris"."""
    return bool(phrase) and f" {phrase} " in f" {text} "


def check_area_metadata(metadata: dict[str, Any]) -> None:
    """Raise ValueError when a group file's area fields are malformed."""
    places = metadata.get("serves_places")
    if places is not None:
        if (
            not isinstance(places, list)
            or not places
            or not all(isinstance(place, str) and plain_text(place) for place in places)
        ):
            raise ValueError("metadata.serves_places must be a non-empty list of place names.")
    scope = metadata.get("area_scope")
    if places is not None and scope not in AREA_SCOPES:
        raise ValueError(
            "A local group needs metadata.area_scope: one of " + ", ".join(AREA_SCOPES) + "."
        )
    if places is None and scope is not None:
        raise ValueError("metadata.area_scope needs metadata.serves_places.")
    state = metadata.get("serves_state")
    if state is not None:
        if places is None:
            raise ValueError("metadata.serves_state needs metadata.serves_places.")
        if not isinstance(state, str) or plain_text(state) not in US_STATES.values():
            raise ValueError("metadata.serves_state must be a U.S. state name, e.g. \"Pennsylvania\".")


def is_local(metadata: dict[str, Any] | None) -> bool:
    return bool((metadata or {}).get("serves_places"))


def serves_location(metadata: dict[str, Any] | None, location: str | None) -> bool:
    """Whether a group should be shown to someone who typed ``location``.

    Country-wide groups (no ``serves_places``) are always shown. A local group
    is shown when the location names one of its places and no other state.
    """
    metadata = metadata or {}
    if not is_local(metadata):
        return True
    text = plain_text(location or "")
    if not text:
        return False
    state = metadata.get("serves_state")
    if state:
        own = plain_text(state)
        for code, name in US_STATES.items():
            if name == own:
                continue
            if _mentions(text, name) or _mentions(text, code):
                return False
    return any(_mentions(text, plain_text(place)) for place in metadata["serves_places"])


# "Did you mean Bethlehem?" (About you): how alike a typed city part must be
# to a place a local group serves. 0.8 catches one or two wrong, missing or
# swapped letters in a name ("Bethlehm", "Allentwon") but not a different
# town ("Bethel" for "Bethlehem" is 0.67).
SUGGESTION_SIMILARITY = 0.8


def suggest_city(
    location: str | None, metadatas: list[dict[str, Any] | None], *, state: str | None = None
) -> str | None:
    """``location`` with a near-miss place name corrected ("Bethlehm, PA" ->
    "Bethlehem, PA"), or None. Only places that the local groups in
    ``metadatas`` serve, in ``state`` (a state name) when one is chosen, are
    suggested, and nothing when the location already names one of them: a
    correctly spelled town with no groups is left alone. All local; the city
    is never sent anywhere.
    """
    text = (location or "").strip()
    local = [m for m in metadatas if is_local(m)]
    if len(plain_text(text)) < 4 or not local:
        return None
    wanted_state = plain_text(state) if state else None
    places: dict[str, str] = {}
    for metadata in local:
        served_state = metadata.get("serves_state")
        if wanted_state and served_state and plain_text(served_state) != wanted_state:
            continue
        for place in metadata["serves_places"]:
            name = plain_text(place)
            # A state-wide group lists its state ("Pennsylvania", "PA"):
            # not a city to suggest, and a typed "PA" is not a city either.
            if name in US_STATES or name in US_STATES.values():
                continue
            places.setdefault(name, place)
    if not places:
        return None
    plain = plain_text(text)
    if any(_mentions(plain, name) for name in places):
        return None  # already names a place a group serves
    best: tuple[float, int, str] | None = None
    parts = text.split(",")
    for index, part in enumerate(parts):
        words = [w for w in plain_text(part).split() if w not in US_STATES and w not in US_STATES.values()]
        typed = " ".join(words)
        if len(typed) < 4:
            continue
        for name, place in places.items():
            ratio = SequenceMatcher(None, typed, name).ratio()
            if ratio >= SUGGESTION_SIMILARITY and (best is None or ratio > best[0]):
                best = (ratio, index, place)
    if best is None:
        return None
    _ratio, index, place = best
    # The rest of what they typed stays as it was ("Bethlehm, PA" -> "Bethlehem, PA").
    leading = parts[index][: len(parts[index]) - len(parts[index].lstrip())]
    parts[index] = leading + place
    return ",".join(parts).strip()


def local_groups_note(groups: list[Any], *, has_location: bool) -> dict[str, str]:
    """Reference context for a reply when the user asks about groups.

    ``groups`` are the local groups shown to this user (CommunityGroupOut).
    Without this the model only had country-wide sources, and answered a
    question about groups "in Bethlehem" with national ones without saying
    why.
    """
    rule = (
        "Do not name any local group, organisation, address or phone number "
        "that is not listed here; these are the only local listings a person "
        "has checked."
    )
    if groups:
        lines = [
            "Checked local groups and programmes for the area in the user's "
            "profile. If the user asks about groups or support near them, "
            "mention the relevant ones by name, with how to reach them, and "
            "say they can see the details under Support. " + rule,
        ]
        for group in groups:
            facts = [f"{group.name} ({group.organization})", f"area: {group.area}"]
            if group.phone:
                facts.append(f"phone: {group.phone}")
            if group.hours:
                facts.append(f"when: {group.hours}")
            facts.append(f"how to join: {group.how_to_join}")
            facts.append(f"website: {group.website}")
            lines.append("- " + "; ".join(facts))
        return {"type": "local_groups", "content": "\n".join(lines)}
    if has_location:
        content = (
            "No checked local groups are listed for the area in the user's "
            "profile yet. If the user asks for groups near them, say plainly "
            "that you do not have checked local listings for their area yet, "
            "then point to the national services in the sources or under "
            "Support, which can help find a group nearby. " + rule
        )
    else:
        content = (
            "The user's profile has no city or region, so no local groups can "
            "be matched. If the user asks for groups near them, say so: they "
            "can add their country and city in Settings, under About you, to see checked "
            "local groups where there are any. Meanwhile point to the national "
            "services in the sources or under Support. " + rule
        )
    return {"type": "local_groups", "content": content}
