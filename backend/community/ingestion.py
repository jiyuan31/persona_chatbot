"""Load the group files under ``resources/groups`` into the database.

    python -m backend.community.ingestion resources/groups

Re-running it updates groups by ``external_id``.
"""

import json
from pathlib import Path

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


async def ingest_directory(directory: Path) -> int:
    from ..database.session import async_session_factory

    groups = load_group_files(directory)
    repository = CommunityGroupRepository()
    async with async_session_factory() as session:
        async with session.begin():
            for group_input in groups:
                await repository.upsert(session=session, group_input=group_input)
    return len(groups)


if __name__ == "__main__":
    import asyncio
    import sys

    if len(sys.argv) < 2:
        print("Usage: python -m backend.community.ingestion <groups_dir>")
        raise SystemExit(1)
    count = asyncio.run(ingest_directory(Path(sys.argv[1])))
    print(f"Loaded {count} group(s).")
