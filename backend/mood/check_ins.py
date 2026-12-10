"""Mood check-in: the user says how they feel (one of six feelings) and may
add a note. The first page after logging in (frontend app/chat/check-in).

Saved only because the user chose to check in, so it is kept whether Mood
tracking is on or off, and shown only to them, on Your mood, where each one
can be forgotten. Only when they ask how they have been, with Mood tracking
on, is the feeling (never the note) given to the reply (mood/overview.py).
"""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import MoodCheckIn
from ..database.session import get_db_session
from ..dependencies import get_current_user_id

router = APIRouter(tags=["mood"])

# Not Senior Support's six: Tired instead of Calm (close to Okay), since the
# chat's mood buttons and Your mood already use Tired.
Feeling = Literal["happy", "okay", "tired", "worried", "sad", "lonely"]
FEELINGS: tuple[str, ...] = ("happy", "okay", "tired", "worried", "sad", "lonely")
NOTE_LENGTH = 500
HISTORY_LIMIT = 300
NOT_FOUND = {"code": "CHECK_IN_NOT_FOUND", "message": "That check-in was not found."}


class CheckInRequest(BaseModel):
    feeling: Feeling
    note: str | None = Field(default=None, max_length=NOTE_LENGTH)

    @field_validator("note")
    @classmethod
    def _tidy_note(cls, note: str | None) -> str | None:
        note = (note or "").strip()
        return note or None


class CheckInView(BaseModel):
    id: str
    feeling: Feeling
    note: str | None
    created_at: datetime


class CheckInList(BaseModel):
    check_ins: list[CheckInView]


def _view(check_in: MoodCheckIn) -> CheckInView:
    created_at = check_in.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    return CheckInView(
        id=str(check_in.id),
        feeling=check_in.feeling,  # type: ignore[arg-type]
        note=check_in.note,
        created_at=created_at,
    )


@router.post("/users/me/mood-check-ins", response_model=CheckInView, status_code=201)
async def save_check_in(
    request: CheckInRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> CheckInView:
    async with session.begin():
        check_in = MoodCheckIn(
            user_id=user_id,
            feeling=request.feeling,
            note=request.note,
            # Set here, not by the database: SQLite's CURRENT_TIMESTAMP has
            # whole seconds only, and two check-ins a moment apart must keep
            # their order.
            created_at=datetime.now(UTC),
        )
        session.add(check_in)
        await session.flush()
        return _view(check_in)


@router.get("/users/me/mood-check-ins", response_model=CheckInList)
async def list_check_ins(
    days: int = Query(30, ge=1, le=365),
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> CheckInList:
    """The user's check-ins from the last ``days`` days, newest first."""
    since = datetime.now(UTC) - timedelta(days=days)
    async with session.begin():
        rows = await session.scalars(
            select(MoodCheckIn)
            .where(MoodCheckIn.user_id == user_id, MoodCheckIn.created_at >= since)
            .order_by(MoodCheckIn.created_at.desc())
            .limit(HISTORY_LIMIT)
        )
        return CheckInList(check_ins=[_view(row) for row in rows])


@router.delete("/users/me/mood-check-ins/{check_in_id}", status_code=204)
async def forget_check_in(
    check_in_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    try:
        key = UUID(check_in_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    async with session.begin():
        check_in = await session.get(MoodCheckIn, key)
        if check_in is None or check_in.user_id != user_id:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        await session.delete(check_in)
    return Response(status_code=204)
