"""Problems and suggestions users sent from the Send feedback page.

    python -m backend.feedback.inbox
    python -m backend.feedback.inbox --kind problem --days 7
    python -m backend.feedback.inbox --json feedback.json
    python -m backend.feedback.inbox --save-images feedback-images

Read-only. Newest first; who sent each one is not printed. Pictures are
counted; ``--save-images`` writes them to a folder, named after their report.
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import AppFeedback, AppFeedbackImage
from .repository import image_ids_for
from .schemas import APP_FEEDBACK_AREAS, APP_FEEDBACK_KINDS

EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg"}


async def load_feedback(
    session: AsyncSession,
    *,
    since: datetime | None = None,
    kind: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    query = select(AppFeedback).order_by(AppFeedback.created_at.desc()).limit(limit)
    if since is not None:
        query = query.where(AppFeedback.created_at >= since)
    if kind is not None:
        query = query.where(AppFeedback.kind == kind)
    rows = list((await session.execute(query)).scalars())
    pictures = await image_ids_for(session, [row.id for row in rows])
    return [
        {
            "id": str(row.id),
            "kind": row.kind,
            "area": row.area,
            "message": row.message,
            "user_agent": row.user_agent,
            "images": [str(image_id) for image_id in pictures.get(row.id, [])],
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


async def save_images(session: AsyncSession, items: list[dict[str, Any]], folder: Path) -> list[Path]:
    """Writes the pictures of these reports as <report date>_<report id>_<n>.<ext>."""
    saved = []
    folder.mkdir(parents=True, exist_ok=True)
    for item in items:
        for number, image_id in enumerate(item["images"], start=1):
            picture = await session.get(AppFeedbackImage, UUID(image_id))
            if picture is None:
                continue
            day = item["created_at"][:10]
            path = folder / f"{day}_{item['id'][:8]}_{number}.{EXTENSIONS[picture.content_type]}"
            path.write_bytes(picture.data)
            saved.append(path)
    return saved


def format_inbox(items: list[dict[str, Any]]) -> str:
    if not items:
        return "No feedback yet."
    lines = []
    for item in items:
        area = APP_FEEDBACK_AREAS.get(item["area"], "Not said") if item["area"] else "Not said"
        lines.append(f"[{item['created_at'][:16]}] {APP_FEEDBACK_KINDS[item['kind']]} · {area}")
        lines.extend(f"    {line}" for line in item["message"].splitlines())
        if item["images"]:
            count = len(item["images"])
            lines.append(f"    {count} {'picture' if count == 1 else 'pictures'} (report {item['id'][:8]})")
        if item["user_agent"]:
            lines.append(f"    ({item['user_agent']})")
        lines.append("")
    return "\n".join(lines).rstrip()


async def run(
    *,
    days: int | None,
    kind: str | None,
    limit: int,
    json_path: Path | None,
    images_folder: Path | None = None,
) -> list[dict[str, Any]]:
    from ..database.session import async_session_factory

    since = datetime.now(UTC) - timedelta(days=days) if days else None
    async with async_session_factory() as session:
        items = await load_feedback(session, since=since, kind=kind, limit=limit)
        saved = await save_images(session, items, images_folder) if images_folder else []
    print(format_inbox(items))
    if images_folder is not None:
        print(f"\nSaved {len(saved)} pictures to {images_folder}.")
    if json_path is not None:
        json_path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    return items


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Show problems and suggestions users sent.")
    parser.add_argument("--days", type=int, default=None, help="only feedback from the last N days")
    parser.add_argument("--kind", choices=sorted(APP_FEEDBACK_KINDS), default=None)
    parser.add_argument("--limit", type=int, default=100, help="at most this many (default 100)")
    parser.add_argument("--json", type=Path, default=None, help="also save them as JSON")
    parser.add_argument("--save-images", type=Path, default=None, help="also save their pictures to this folder")
    arguments = parser.parse_args()
    asyncio.run(
        run(
            days=arguments.days,
            kind=arguments.kind,
            limit=arguments.limit,
            json_path=arguments.json,
            images_folder=arguments.save_images,
        )
    )
