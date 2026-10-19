from pathlib import Path

from backend.avatar.catalog import get_public_avatar_catalog


def test_every_catalog_avatar_has_a_chainlit_author_image():
    project_root = Path(__file__).resolve().parents[2]
    avatar_directory = (
        project_root / "public" / "avatars"
    )

    for avatar in get_public_avatar_catalog():
        author = avatar["label"].strip().lower().replace(" ", "_").replace(".", "_")
        assert (avatar_directory / f"{author}.png").is_file()
