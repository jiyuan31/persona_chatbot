"""Catalog metadata for the built-in assistant avatar options.

The UI receives only public URLs, while internal image paths remain private to
this backend module.
"""

import os
from dataclasses import asdict, dataclass, field
from typing import Any, Literal


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
)


@dataclass(frozen=True)
class CatalogAvatar:
    """A built-in avatar option exposed in the public catalog."""
    id: str
    pair_id: str
    presentation: Literal["female", "male"]
    label: str
    # The persona, shown under the picture: what talking with it is like,
    # not what it looks like (the picture shows that).
    description: str
    portrait_path: str
    # The face alone (avatars/<id>-face.png, a square crop of the portrait):
    # beside each reply the whole photo, shrunk to a small circle, was mostly
    # sweater and room. The picture picker shows the portrait.
    thumbnail_path: str
    alt_text: str
    enabled: bool = True

    # Defaults proposed after selecting this avatar: its name and the
    # speaking style its description promises. The user can still change both.
    persona_defaults: dict[str, Any] = field(
        default_factory=dict
    )

    def public_definition(self) -> dict:
        """Serialize an avatar into the public JSON schema consumed by the frontend."""
        result = asdict(self)

        result["portrait_url"] = (
            f"{MEDIA_BASE_URL}/{self.portrait_path}"
        )
        result["thumbnail_url"] = (
            f"{MEDIA_BASE_URL}/{self.thumbnail_path}"
        )

        # Internal paths do not need to be sent to the frontend.
        result.pop("portrait_path")
        result.pop("thumbnail_path")

        return result


AVATAR_CATALOG: tuple[CatalogAvatar, ...] = (
    CatalogAvatar(
        id="mei-01",
        pair_id="pair-01",
        presentation="female",
        label="Mei",
        description="Calm and gentle: patient, warm and unhurried.",
        portrait_path="avatars/mei-01.png",
        thumbnail_path="avatars/mei-01-face.png",
        alt_text=(
            "Illustrated assistant with short dark hair "
            "and a warm smile."
        ),
        persona_defaults={
            "display_name": "Mei",
            "speaking_style": "calm_gentle",
        },
    ),
    CatalogAvatar(
        id="ming-01",
        pair_id="pair-01",
        presentation="male",
        label="Ming",
        description="Calm and gentle: patient, warm and unhurried.",
        portrait_path="avatars/ming-01.png",
        thumbnail_path="avatars/ming-01-face.png",
        alt_text="Illustrated assistant with a male-presenting appearance.",
        persona_defaults={
            "display_name": "Ming",
            "speaking_style": "calm_gentle",
        },
    ),
    CatalogAvatar(
        id="sarah-01",
        pair_id="pair-02",
        presentation="female",
        label="Sarah",
        description="Clear and practical: direct, organized and easy to follow.",
        portrait_path="avatars/sarah-01.png",
        thumbnail_path="avatars/sarah-01-face.png",
        alt_text="Illustrated assistant with a female-presenting appearance.",
        persona_defaults={
            "display_name": "Sarah",
            "speaking_style": "clear_practical",
        },
    ),
    CatalogAvatar(
        id="sam-01",
        pair_id="pair-02",
        presentation="male",
        label="Sam",
        description="Clear and practical: direct, organized and easy to follow.",
        portrait_path="avatars/sam-01.png",
        thumbnail_path="avatars/sam-01-face.png",
        alt_text=(
            "Illustrated assistant with glasses and "
            "a friendly expression."
        ),
        persona_defaults={
            "display_name": "Sam",
            "speaking_style": "clear_practical",
        },
    ),
    CatalogAvatar(
        id="alex-01",
        pair_id="pair-03",
        presentation="female",
        label="Alex",
        description="Cheerful and encouraging: positive, friendly and energetic.",
        portrait_path="avatars/alex-01.png",
        thumbnail_path="avatars/alex-01-face.png",
        alt_text=(
            "Illustrated assistant wearing smart-casual clothing."
        ),
        persona_defaults={
            "display_name": "Alex",
            "speaking_style": "cheerful_encouraging",
        },
    ),
    CatalogAvatar(
        id="arthur-01",
        pair_id="pair-03",
        presentation="male",
        label="Arthur",
        description="Cheerful and encouraging: positive, friendly and energetic.",
        portrait_path="avatars/arthur-01.png",
        thumbnail_path="avatars/arthur-01-face.png",
        alt_text="Illustrated assistant with a male-presenting appearance.",
        persona_defaults={
            "display_name": "Arthur",
            "speaking_style": "cheerful_encouraging",
        },
    ),
)


AVATAR_CATALOG_BY_ID = {
    avatar.id: avatar
    for avatar in AVATAR_CATALOG
}


def get_public_avatar_catalog() -> list[dict]:
    """Return the public avatar catalog for the frontend to display."""
    return [
        avatar.public_definition()
        for avatar in AVATAR_CATALOG
        if avatar.enabled
    ]


def get_public_avatar_pairs() -> list[dict]:
    """Return enabled avatars grouped into female- and male-presenting pairs."""
    grouped: dict[str, list[CatalogAvatar]] = {}
    for avatar in AVATAR_CATALOG:
        if avatar.enabled:
            grouped.setdefault(avatar.pair_id, []).append(avatar)

    pairs = []
    for pair_id, avatars in sorted(grouped.items()):
        ordered_avatars = sorted(
            avatars,
            key=lambda avatar: (
                0 if avatar.presentation == "female" else 1
            ),
        )
        if (
            len(ordered_avatars) != 2
            or {avatar.presentation for avatar in ordered_avatars}
            != {"female", "male"}
        ):
            raise ValueError(
                f"Avatar group {pair_id!r} must contain exactly one "
                "female-presenting and one male-presenting avatar."
            )

        pairs.append({
            "pair_id": pair_id,
            "avatars": [
                avatar.public_definition()
                for avatar in ordered_avatars
            ],
        })

    return pairs