"""Catalog metadata for the built-in assistant avatar options.

The UI receives only public URLs, while internal image paths remain private to
this backend module.
"""

import os
from dataclasses import asdict, dataclass


MEDIA_BASE_URL = os.getenv(
    "MEDIA_BASE_URL",
    "http://localhost:8000/media",
)


@dataclass(frozen=True)
class CatalogAvatar:
    """A built-in avatar option exposed in the public catalog."""
    id: str
    label: str
    description: str
    portrait_path: str
    thumbnail_path: str
    alt_text: str
    enabled: bool = True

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
        label="Mei",
        description="Calm and friendly appearance.",
        portrait_path="avatars/mei-01.png",
        thumbnail_path="avatars/mei-01-thumb.png",
        alt_text=(
            "Illustrated assistant with short dark hair "
            "and a warm smile."
        ),
    ),
    CatalogAvatar(
        id="sam-01",
        label="Sam",
        description="Warm and practical appearance.",
        portrait_path="avatars/sam-01.png",
        thumbnail_path="avatars/sam-01-thumb.png",
        alt_text=(
            "Illustrated assistant with glasses and "
            "a friendly expression."
        ),
    ),
    CatalogAvatar(
        id="alex-01",
        label="Alex",
        description="Cheerful and welcoming appearance.",
        portrait_path="avatars/alex-01.png",
        thumbnail_path="avatars/alex-01-thumb.png",
        alt_text=(
            "Illustrated assistant wearing smart-casual clothing."
        ),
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