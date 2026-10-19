from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from ..gmmar.state_repository import conversation_state_repository
from ..schemas import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationHistoryResponse,
    ConversationMessagesPage,
    ConversationSummary,
    ConversationUpdateRequest,
)
from .privacy import ConversationPrivacyMode
from ..gmmar.session_modes import SessionType
from .repository import ConversationNotFoundError, ConversationRepository

router = APIRouter(prefix="/conversations", tags=["conversations"])
repository = ConversationRepository()

NOT_FOUND = {
    "code": "CONVERSATION_NOT_FOUND",
    "message": "Conversation was not found.",
}


def _summary(conversation, *, preview=None, message_count=0) -> ConversationSummary:
    return ConversationSummary(
        id=conversation.id,
        title=conversation.title,
        preview=preview,
        message_count=message_count,
        status=conversation.status,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        last_message_at=conversation.last_message_at,
        privacy_mode=conversation.privacy_mode,
        expires_at=conversation.expires_at,
        session_type=conversation.session_type,
    )


@router.get("", response_model=ConversationHistoryResponse)
async def list_conversations(
    offset: int = Query(0, ge=0, le=100_000),
    limit: int = Query(10, ge=1, le=50),  # default 10 keeps Chainlit's page math
    status: Literal["active", "archived"] = Query("active"),
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationHistoryResponse:
    async with session.begin():
        rows = await repository.list_for_user(
            session=session,
            user_id=user_id,
            limit=limit + 1,
            offset=offset,
            status=status,
        )
    return ConversationHistoryResponse(
        conversations=rows[:limit],
        next_offset=offset + limit if len(rows) > limit else None,
    )


@router.post("", response_model=ConversationSummary, status_code=201)
async def create_conversation(
    payload: ConversationCreateRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationSummary:
    async with session.begin():
        try:
            conversation = await repository.create(
                session=session,
                user_id=user_id,
                conversation_id=str(payload.id) if payload.id else None,
                title=payload.title,
                privacy_mode=ConversationPrivacyMode(payload.privacy_mode),
                session_type=SessionType(payload.session_type),
            )
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        summary = _summary(conversation)
    return summary


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationDetailResponse:
    async with session.begin():
        conversation = await repository.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        count = await repository.count_messages(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        messages = await repository.get_transcript(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            limit=50,
        )
        summary = _summary(
            conversation,
            preview=messages[-1]["content"] if messages else None,
            message_count=count,
        )
    return ConversationDetailResponse(
        **summary.model_dump(),
        messages=messages,
        has_older_messages=count > len(messages),
    )


@router.get("/{conversation_id}/messages", response_model=ConversationMessagesPage)
async def list_older_messages(
    conversation_id: str,
    before: UUID,
    limit: int = Query(50, ge=1, le=100),
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationMessagesPage:
    async with session.begin():
        conversation = await repository.get_owned(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        rows = await repository.get_messages_before(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            before_id=str(before),
            limit=limit + 1,
        )
    return ConversationMessagesPage(
        messages=rows[-limit:],
        has_older_messages=len(rows) > limit,
    )


@router.patch("/{conversation_id}", response_model=ConversationSummary)
async def update_conversation(
    conversation_id: str,
    payload: ConversationUpdateRequest,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationSummary:
    async with session.begin():
        if payload.status is not None:
            existing = await repository.get_owned(
                session=session,
                user_id=user_id,
                conversation_id=conversation_id,
            )
            if (
                existing is not None
                and existing.privacy_mode == ConversationPrivacyMode.EPHEMERAL.value
            ):
                # Archiving would keep it around; private sessions only end.
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "PRIVATE_SESSION",
                        "message": "Private sessions cannot be archived or restored.",
                    },
                )
        conversation = await repository.update(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
            title=payload.title,
            status=payload.status,
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        count = await repository.count_messages(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        summary = _summary(conversation, message_count=count)
    return summary


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    async with session.begin():
        # Ending a private session deletes it permanently; saved
        # conversations keep the existing soft delete.
        deleted = await repository.purge_private(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        ) or await repository.soft_delete(
            session=session,
            user_id=user_id,
            conversation_id=conversation_id,
        )
    await conversation_state_repository.forget(
        user_id=user_id, conversation_id=conversation_id
    )
    if not deleted:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return Response(status_code=204)
