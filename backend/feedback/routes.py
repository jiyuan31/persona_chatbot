from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from .repository import AppFeedbackRepository, FeedbackRepository, app_feedback_dict, feedback_dict
from .schemas import (
    MAXIMUM_APP_FEEDBACK_IMAGE_BYTES,
    MAXIMUM_APP_FEEDBACK_IMAGES,
    AppFeedbackCreate,
    AppFeedbackList,
    AppFeedbackOut,
    FeedbackRequest,
    MessageFeedbackOut,
    image_type,
)

router = APIRouter(tags=["feedback"])
repository = FeedbackRepository()
app_feedback = AppFeedbackRepository()

NOT_FOUND = {"code": "MESSAGE_NOT_FOUND", "message": "That reply was not found."}
# Enough for anyone writing in; stops a script filling the table.
MAXIMUM_APP_FEEDBACK_PER_DAY = 10
TOO_MANY = {
    "code": "TOO_MUCH_FEEDBACK",
    "message": "Thank you for all your feedback today. Please send more tomorrow.",
}
TOO_MANY_IMAGES = {
    "code": "TOO_MANY_IMAGES",
    "message": f"Please add at most {MAXIMUM_APP_FEEDBACK_IMAGES} pictures.",
}
IMAGE_TOO_LARGE = {
    "code": "IMAGE_TOO_LARGE",
    "message": "One of the pictures is too large. Please try a smaller one.",
}
NOT_AN_IMAGE = {
    "code": "NOT_AN_IMAGE",
    "message": "One of the files is not a picture we can read. Please use a PNG or JPEG.",
}
IMAGE_NOT_FOUND = {"code": "IMAGE_NOT_FOUND", "message": "That picture was not found."}


@router.put("/messages/{message_id}/feedback", response_model=MessageFeedbackOut)
async def rate_reply(
    message_id: UUID,
    payload: FeedbackRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> MessageFeedbackOut:
    """Rate one of the user's assistant replies; rating it again replaces the rating."""
    async with session.begin():
        found = await repository.get_ratable_message(
            session=session, user_id=user_id, message_id=message_id
        )
        # Another user's message, a user message, or a hidden conversation: 404.
        if found is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        message, conversation = found
        row = await repository.save(
            session=session,
            user_id=user_id,
            message=message,
            conversation=conversation,
            rating=payload.rating,
            # Reasons explain "Not helpful" only.
            reasons=list(payload.reasons) if payload.rating == -1 else [],
            comment=payload.comment,
        )
        return MessageFeedbackOut(**feedback_dict(row))


@router.delete("/messages/{message_id}/feedback", status_code=204)
async def remove_rating(
    message_id: UUID,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    async with session.begin():
        found = await repository.get_ratable_message(
            session=session, user_id=user_id, message_id=message_id
        )
        if found is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        # Removing a rating that does not exist is not an error.
        await repository.delete(session=session, user_id=user_id, message_id=message_id)
    return Response(status_code=204)


@router.post("/users/me/feedback", response_model=AppFeedbackOut, status_code=201)
async def send_app_feedback(
    request: Request,
    kind: Annotated[str, Form()],
    message: Annotated[str, Form()],
    area: Annotated[str | None, Form()] = None,
    images: Annotated[list[UploadFile], File()] = [],
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> AppFeedbackOut:
    """A problem or suggestion about the app, from the Send feedback page.

    Sent as a form so pictures can come with it (``images``, optional).
    """
    # Checked by the model; FastAPI does not read a form model beside files.
    try:
        payload = AppFeedbackCreate(kind=kind, area=area or None, message=message)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False, include_context=False)) from exc
    pictures = await _read_pictures(images)
    async with session.begin():
        since = datetime.now(UTC) - timedelta(days=1)
        if await app_feedback.count_since(session=session, user_id=user_id, since=since) >= MAXIMUM_APP_FEEDBACK_PER_DAY:
            raise HTTPException(status_code=429, detail=TOO_MANY)
        row, image_ids = await app_feedback.add(
            session=session,
            user_id=user_id,
            kind=payload.kind,
            area=payload.area,
            message=payload.message,
            user_agent=request.headers.get("user-agent"),
            images=pictures,
        )
        return AppFeedbackOut(**app_feedback_dict(row, image_ids))


async def _read_pictures(images: list[UploadFile]) -> list[tuple[str, bytes]]:
    if len(images) > MAXIMUM_APP_FEEDBACK_IMAGES:
        raise HTTPException(status_code=422, detail=TOO_MANY_IMAGES)
    pictures = []
    for image in images:
        data = await image.read(MAXIMUM_APP_FEEDBACK_IMAGE_BYTES + 1)
        await image.close()
        if len(data) > MAXIMUM_APP_FEEDBACK_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail=IMAGE_TOO_LARGE)
        content_type = image_type(data)
        if content_type is None:
            raise HTTPException(status_code=415, detail=NOT_AN_IMAGE)
        pictures.append((content_type, data))
    return pictures


@router.get("/users/me/feedback", response_model=AppFeedbackList)
async def list_app_feedback(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> AppFeedbackList:
    """What the user has sent, newest first, so they can see it arrived."""
    rows = await app_feedback.for_user(session=session, user_id=user_id)
    return AppFeedbackList(
        items=[AppFeedbackOut(**app_feedback_dict(row, image_ids)) for row, image_ids in rows]
    )


@router.get("/users/me/feedback/images/{image_id}")
async def app_feedback_image(
    image_id: UUID,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """A picture the user sent; another user's is not found."""
    picture = await app_feedback.get_image(session=session, user_id=user_id, image_id=image_id)
    if picture is None:
        raise HTTPException(status_code=404, detail=IMAGE_NOT_FOUND)
    # Never changes once sent; private because it may show the user's conversations.
    return Response(
        content=picture.data,
        media_type=picture.content_type,
        headers={"cache-control": "private, max-age=86400"},
    )
