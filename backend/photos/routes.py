"""Photo album: the user's own photos, each with a title and, if they like,
when it was taken and the story behind it (frontend app/chat/photos).

The browser redraws each photo before sending it (frontend-next/lib/images.ts),
which drops its metadata, such as where it was taken, and shrinks large
ones; here only PNG and JPEG are accepted, checked by their own first bytes.
Photos are kept in the database with the user and shown only to them. The
picture is never sent to the model; its words are, in a conversation the user
starts with "Talk about this photo" (backend/photos/story.py).
"""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import UserPhoto
from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from ..feedback.schemas import image_type

router = APIRouter(tags=["photos"])

MAXIMUM_PHOTO_BYTES = 3 * 1024 * 1024
MAXIMUM_PHOTOS = 200
TITLE_LENGTH = 80
TAKEN_LENGTH = 60
STORY_LENGTH = 2000
NOT_FOUND = {"code": "PHOTO_NOT_FOUND", "message": "That photo was not found."}


class PhotoOut(BaseModel):
    id: str
    title: str
    taken: str | None
    story: str | None
    width: int | None
    height: int | None
    created_at: datetime
    updated_at: datetime


class PhotoList(BaseModel):
    photos: list[PhotoOut]
    maximum: int


class PhotoChanges(BaseModel):
    title: str = Field(max_length=TITLE_LENGTH)
    taken: str | None = Field(default=None, max_length=TAKEN_LENGTH)
    story: str | None = Field(default=None, max_length=STORY_LENGTH)


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _out(photo: UserPhoto) -> PhotoOut:
    return PhotoOut(
        id=str(photo.id),
        title=photo.title,
        taken=photo.taken,
        story=photo.story,
        width=photo.width,
        height=photo.height,
        created_at=_aware(photo.created_at),
        updated_at=_aware(photo.updated_at),
    )


def _tidy(text: str | None) -> str | None:
    text = (text or "").strip()
    return text or None


def _field_errors(errors: dict[str, str]) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "INVALID_FIELDS", "message": "Please check the highlighted boxes.", "errors": errors},
    )


def _checked_text(title: str, taken: str | None, story: str | None) -> tuple[str, str | None, str | None]:
    title = " ".join(title.split())
    taken, story = _tidy(taken), _tidy(story)
    errors: dict[str, str] = {}
    if not title:
        errors["title"] = "Please give the photo a title."
    elif len(title) > TITLE_LENGTH:
        errors["title"] = f"Please use at most {TITLE_LENGTH} characters."
    if taken and len(taken) > TAKEN_LENGTH:
        errors["taken"] = f"Please use at most {TAKEN_LENGTH} characters."
    if story and len(story) > STORY_LENGTH:
        errors["story"] = f"Please use at most {STORY_LENGTH} characters."
    if errors:
        raise _field_errors(errors)
    return title, taken, story


def _size(value: int | None) -> int | None:
    # The browser's measurement of the redrawn photo, for laying out the grid.
    return value if value and 0 < value <= 10_000 else None


async def _owned(session: AsyncSession, user_id: str, photo_id: str) -> UserPhoto:
    try:
        key = UUID(photo_id)
    except ValueError:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    photo = await session.get(UserPhoto, key)
    if photo is None or photo.user_id != user_id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return photo


@router.post("/users/me/photos", response_model=PhotoOut, status_code=201)
async def add_photo(
    image: Annotated[UploadFile, File()],
    title: Annotated[str, Form(max_length=500)],
    taken: Annotated[str | None, Form(max_length=500)] = None,
    story: Annotated[str | None, Form(max_length=5000)] = None,
    width: Annotated[int | None, Form()] = None,
    height: Annotated[int | None, Form()] = None,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> PhotoOut:
    title, taken, story = _checked_text(title, taken, story)
    data = await image.read(MAXIMUM_PHOTO_BYTES + 1)
    await image.close()
    if len(data) > MAXIMUM_PHOTO_BYTES:
        raise _field_errors({"image": "That photo is too large. Please choose a smaller one."})
    content_type = image_type(data)
    if content_type is None:
        raise _field_errors({"image": "Please choose a photo (a JPEG or PNG picture)."})
    async with session.begin():
        count = await session.scalar(select(func.count()).select_from(UserPhoto).where(UserPhoto.user_id == user_id))
        if (count or 0) >= MAXIMUM_PHOTOS:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "ALBUM_FULL",
                    "message": f"The album holds up to {MAXIMUM_PHOTOS} photos. Please remove one to add another.",
                },
            )
        now = datetime.now(UTC)
        photo = UserPhoto(
            user_id=user_id,
            title=title,
            taken=taken,
            story=story,
            content_type=content_type,
            data=data,
            size=len(data),
            width=_size(width),
            height=_size(height),
            # Set here: SQLite's CURRENT_TIMESTAMP has whole seconds only,
            # and photos added a moment apart must keep their order.
            created_at=now,
            updated_at=now,
        )
        session.add(photo)
        await session.flush()
        return _out(photo)


@router.get("/users/me/photos", response_model=PhotoList)
async def list_photos(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> PhotoList:
    """The user's photos, newest first, without the pictures themselves."""
    async with session.begin():
        rows = await session.scalars(
            select(UserPhoto)
            .where(UserPhoto.user_id == user_id)
            .order_by(UserPhoto.created_at.desc())
        )
        return PhotoList(photos=[_out(row) for row in rows], maximum=MAXIMUM_PHOTOS)


@router.get("/users/me/photos/{photo_id}/image")
async def photo_image(
    photo_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    async with session.begin():
        photo = await _owned(session, user_id, photo_id)
        data, content_type = photo.data, photo.content_type
    # The picture never changes (edits change only its words); private: it is the user's own.
    return Response(content=data, media_type=content_type, headers={"cache-control": "private, max-age=86400"})


@router.patch("/users/me/photos/{photo_id}", response_model=PhotoOut)
async def change_photo(
    photo_id: str,
    changes: PhotoChanges,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> PhotoOut:
    """Change a photo's title, when it was taken and its story."""
    title, taken, story = _checked_text(changes.title, changes.taken, changes.story)
    async with session.begin():
        photo = await _owned(session, user_id, photo_id)
        photo.title, photo.taken, photo.story = title, taken, story
        photo.updated_at = datetime.now(UTC)
        await session.flush()
        return _out(photo)


class StoryAddition(BaseModel):
    text: str = Field(min_length=1, max_length=STORY_LENGTH)


@router.post("/users/me/photos/{photo_id}/story-addition", response_model=PhotoOut)
async def add_to_story(
    photo_id: str,
    addition: StoryAddition,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> PhotoOut:
    """Add what the user chose (from a conversation about the photo,
    backend/photos/story.py) to the end of its story, as a new paragraph."""
    text = _tidy(addition.text)
    if text is None:
        raise _field_errors({"text": "Please write something to add."})
    async with session.begin():
        photo = await _owned(session, user_id, photo_id)
        story = f"{photo.story}\n\n{text}" if photo.story else text
        if len(story) > STORY_LENGTH:
            raise _field_errors(
                {"text": f"The story would be longer than {STORY_LENGTH} characters. Please shorten what you add."}
            )
        photo.story = story
        photo.updated_at = datetime.now(UTC)
        await session.flush()
        return _out(photo)


@router.delete("/users/me/photos/{photo_id}", status_code=204)
async def delete_photo(
    photo_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    async with session.begin():
        photo = await _owned(session, user_id, photo_id)
        await session.delete(photo)
    return Response(status_code=204)
