from typing import Any

from .catalog import AVATAR_CATALOG_BY_ID


def resolve_avatar(
    saved: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Convert a saved avatar row into the API-safe public payload used by the frontend."""
    if saved is None:
        return None

    source = saved["source"]

    if source == "none":
        return {
            "id": saved["id"],
            "source": "none",
            "version": saved["version"],
            "portrait_url": None,
            "thumbnail_url": None,
            "alt_text": None,
            "configuration": {},
        }

    if source == "catalog":
        catalog_avatar_id = saved[
            "configuration"
        ].get("catalog_avatar_id")

        catalog_avatar = AVATAR_CATALOG_BY_ID.get(
            catalog_avatar_id
        )

        # The catalog image may have been removed after the
        # user selected it.
        if catalog_avatar is None:
            return {
                "id": saved["id"],
                "source": "none",
                "version": saved["version"],
                "portrait_url": None,
                "thumbnail_url": None,
                "alt_text": None,
                "configuration": {},
            }

        public_avatar = (
            catalog_avatar.public_definition()
        )

        return {
            "id": saved["id"],
            "source": "catalog",
            "version": saved["version"],
            "portrait_url": public_avatar[
                "portrait_url"
            ],
            "thumbnail_url": public_avatar[
                "thumbnail_url"
            ],
            "alt_text": catalog_avatar.alt_text,
            # For read-aloud: a voice that matches the picture.
            "presentation": catalog_avatar.presentation,
            "configuration": saved[
                "configuration"
            ],
        }

    # Reserved for later generated/uploaded avatars.
    return {
        "id": saved["id"],
        "source": source,
        "version": saved["version"],
        "portrait_url": None,
        "thumbnail_url": None,
        "alt_text": None,
        "configuration": saved["configuration"],
    }