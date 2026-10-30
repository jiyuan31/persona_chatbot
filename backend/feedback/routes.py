from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from .repository import FeedbackRepository, feedback_dict
from .schemas import FeedbackRequest, MessageFeedbackOut

router = APIRouter(tags=["feedback"])
repository = FeedbackRepository()

NOT_FOUND = {"code": "MESSAGE_NOT_FOUND", "message": "That reply was not found."}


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
