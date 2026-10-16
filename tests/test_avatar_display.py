from pathlib import Path

from backend.avatar.catalog import get_public_avatar_catalog


def test_every_catalog_avatar_has_a_chainlit_author_image():
    project_root = Path(__file__).resolve().parents[2]
    avatar_directories = (
        project_root / "public" / "avatars",
        project_root / "persona_chatbot" / "public" / "avatars",
    )

    for avatar in get_public_avatar_catalog():
        author = avatar["label"].strip().lower().replace(" ", "_").replace(".", "_")
        assert all(
            (directory / f"{author}.png").is_file()
            for directory in avatar_directories
        )
