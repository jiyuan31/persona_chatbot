"""Load the group files under ``resources/groups`` into the database.

    python -m backend.community.ingestion resources/groups

Re-running it updates groups by ``external_id``. A group whose file has been
deleted is retired (hidden from the page), so deleting a file drops the group.
Pass the whole groups folder: a group in no file under it is retired.
"""

import json
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from .models import CommunityGroupInput
from .repository import CommunityGroupRepository


def group_files(directory: Path) -> list[Path]:
    return sorted(directory.rglob("*.json"))


def load_group_files(directory: Path) -> list[CommunityGroupInput]:
    """Validate every file first, so one bad file loads nothing."""
    return [
        CommunityGroupInput.model_validate(
            json.loads(path.read_text(encoding="utf-8"))
        )
        for path in group_files(directory)
    ]


async def ingest_groups(
    *,
    session: AsyncSession,
    groups: list[CommunityGroupInput],
) -> list[str]:
    """Load ``groups`` and retire every other group; return the retired names."""
    if not groups:
        # A wrong or empty folder must not retire the whole directory.
        raise ValueError("No group files found; nothing was loaded or retired.")
    repository = CommunityGroupRepository()
    for group_input in groups:
        await repository.upsert(session=session, group_input=group_input)
    return await repository.retire_missing(
        session=session,
        keep_external_ids={group.external_id for group in groups},
    )


async def ingest_directory(directory: Path) -> tuple[int, list[str]]:
    from ..database.session import async_session_factory

    groups = load_group_files(directory)
    async with async_session_factory() as session:
        async with session.begin():
            retired = await ingest_groups(session=session, groups=groups)
    return len(groups), retired


if __name__ == "__main__":
    import asyncio
    import sys

    if len(sys.argv) < 2:
        print("Usage: python -m backend.community.ingestion <groups_dir>")
        raise SystemExit(1)
    count, retired = asyncio.run(ingest_directory(Path(sys.argv[1])))
    print(f"Loaded {count} group(s).")
    for name in retired:
        print(f"Retired (its file is gone): {name}")
