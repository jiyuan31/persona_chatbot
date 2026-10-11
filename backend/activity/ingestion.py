import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, select

from ..database.models import Activity, ActivityMedia
from ..database.session import async_session_factory
from .models import ActivityCatalogInput


def parse_datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def ingest_activity(
    *,
    session,
    activity_input: ActivityCatalogInput,
) -> Activity:
    result = await session.execute(
        select(Activity).where(Activity.id == activity_input.id)
    )
    activity = result.scalar_one_or_none()
    values = {
        "title": activity_input.title,
        "category": activity_input.category,
        "locale": activity_input.locale,
        "status": activity_input.status,
        "summary": activity_input.summary,
        "duration_text": activity_input.duration_text,
        "intensity": activity_input.intensity,
        "instructions": activity_input.instructions,
        "precautions": activity_input.precautions,
        "stop_conditions": activity_input.stop_conditions,
        "eligibility_rules": activity_input.eligibility_rules,
        "reviewer": activity_input.reviewer,
        "reviewed_at": parse_datetime(activity_input.reviewed_at),
        "review_due_at": parse_datetime(activity_input.review_due_at),
        "version": activity_input.version,
    }
    if activity is None:
        activity = Activity(id=activity_input.id, **values)
        session.add(activity)
        await session.flush()
    else:
        for key, value in values.items():
            setattr(activity, key, value)
        await session.execute(
            delete(ActivityMedia).where(
                ActivityMedia.activity_id == activity.id
            )
        )
        await session.flush()

    for media_input in activity_input.media:
        session.add(
            ActivityMedia(
                activity_id=activity.id,
                media_type=media_input.media_type,
                media_url=media_input.media_url,
                thumbnail_url=media_input.thumbnail_url,
                alt_text=media_input.alt_text,
                caption=media_input.caption,
                review_status=media_input.review_status,
                reviewer=media_input.reviewer,
                reviewed_at=parse_datetime(media_input.reviewed_at),
                review_due_at=parse_datetime(media_input.review_due_at),
                display_order=media_input.display_order,
            )
        )
    await session.flush()
    return activity


async def ingest_directory(directory: Path) -> int:
    files = sorted(directory.glob("*.json"))
    if not files:
        raise ValueError(f"No activity JSON files found in {directory}.")
    async with async_session_factory() as session:
        async with session.begin():
            for path in files:
                raw = json.loads(path.read_text(encoding="utf-8"))
                activity_input = ActivityCatalogInput.model_validate(raw)
                await ingest_activity(
                    session=session,
                    activity_input=activity_input,
                )
    return len(files)


async def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(
            "Usage: python -m backend.activity.ingestion <activity-json-dir>"
        )
    count = await ingest_directory(Path(sys.argv[1]))
    print(f"Imported {count} activity resource(s).")


if __name__ == "__main__":
    asyncio.run(main())