from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..conversation.repository import ConversationRepository
from ..database.models import Conversation, JournalEntry
from ..database.session import get_db_session
from ..dependencies import get_current_user_id
from ..llm.router import AllModelsUnavailableError
from .summary import JournalSummarizer, JournalSummary

router = APIRouter(tags=["journal"])
conversations = ConversationRepository()

NOT_FOUND = {"code": "CONVERSATION_NOT_FOUND", "message": "Conversation was not found."}


class JournalEntryCreate(BaseModel):
    conversation_id: str = Field(min_length=1)
    # "summary": keep only the summary (which the user may have edited).
    # "entry": keep the summary plus the whole conversation.
    kind: Literal["summary", "entry"]
    title: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=4000)


class JournalEntryResponse(BaseModel):
    id: str
    conversation_id: str | None
    kind: Literal["summary", "entry"]
    title: str | None
    summary: str | None
    transcript: str | None
    created_at: datetime


class JournalList(BaseModel):
    entries: list[JournalEntryResponse]


def _summarizer(request: Request) -> JournalSummarizer:
    return request.app.state.journal_summarizer


def _entry(row: JournalEntry) -> JournalEntryResponse:
    return JournalEntryResponse(
        id=row.id,
        conversation_id=row.conversation_id,
        kind=row.kind,  # type: ignore[arg-type]
        title=row.title,
        summary=row.summary,
        transcript=row.transcript,
        created_at=row.created_at,
    )


async def _owned_messages(session: AsyncSession, user_id: str, conversation_id: str):
    conversation = await conversations.get_owned(
        session=session, user_id=user_id, conversation_id=conversation_id
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    messages = await conversations.get_transcript(
        session=session, user_id=user_id, conversation_id=conversation_id, limit=400
    )
    return conversation, [m for m in messages if m["role"] in ("user", "assistant")]


@router.post("/conversations/{conversation_id}/journal-summary", response_model=JournalSummary)
async def summarize_reflection(
    conversation_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
    summarizer: JournalSummarizer = Depends(_summarizer),
) -> JournalSummary:
    """A private summary of any conversation for the user to read. It is NOT stored."""
    async with session.begin():
        conversation, messages = await _owned_messages(session, user_id, conversation_id)
    if not any(m["role"] == "user" for m in messages):
        raise HTTPException(
            status_code=409,
            detail={"code": "NOTHING_TO_SUMMARIZE", "message": "There is nothing to summarize yet."},
        )
    try:
        return await summarizer.summarize(messages, session_type=conversation.session_type)
    except AllModelsUnavailableError:
        raise HTTPException(
            status_code=503,
            detail={"code": "SUMMARY_UNAVAILABLE", "message": "A summary could not be made right now."},
        )


@router.get("/users/me/journal", response_model=JournalList)
async def list_journal(
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> JournalList:
    async with session.begin():
        rows = await session.execute(
            select(JournalEntry)
            .where(JournalEntry.user_id == user_id)
            .order_by(JournalEntry.created_at.desc())
            .limit(200)
        )
        return JournalList(entries=[_entry(row) for row in rows.scalars()])


@router.post("/users/me/journal", response_model=JournalEntryResponse, status_code=201)
async def save_journal_entry(
    payload: JournalEntryCreate,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> JournalEntryResponse:
    """Keep what the user chose: the summary, or the summary and the conversation."""
    summary = (payload.summary or "").strip() or None
    if payload.kind == "summary" and not summary:
        raise HTTPException(status_code=422, detail="A summary is required.")
    async with session.begin():
        conversation, messages = await _owned_messages(session, user_id, payload.conversation_id)
        transcript = None
        if payload.kind == "entry":
            # Copied from storage, never taken from the client.
            transcript = "\n\n".join(
                f"{'You' if m['role'] == 'user' else 'Assistant'}: {m['content']}" for m in messages
            )
        fallback = "Reflection" if conversation.session_type == "journal" else "Conversation summary"
        row = JournalEntry(
            id=str(uuid4()),
            user_id=user_id,
            conversation_id=conversation.id,
            kind=payload.kind,
            title=((payload.title or "").strip() or conversation.title or fallback)[:200],
            summary=summary,
            transcript=transcript,
            created_at=datetime.now(UTC),
        )
        session.add(row)
        await session.flush()
        return _entry(row)


@router.delete("/users/me/journal/{entry_id}", status_code=204)
async def delete_journal_entry(
    entry_id: str,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    async with session.begin():
        row = await session.get(JournalEntry, entry_id)
        if row is None or row.user_id != user_id:
            raise HTTPException(status_code=404, detail="Journal entry was not found.")
        # Conversations started from it stop using it as context.
        await session.execute(
            update(Conversation)
            .where(Conversation.user_id == user_id, Conversation.context_entry_id == entry_id)
            .values(context_entry_id=None)
        )
        await session.delete(row)  # a real delete: the user asked for it to be gone
    return Response(status_code=204)
