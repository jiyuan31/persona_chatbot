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

router = APIRouter(tags=["summaries"])
conversations = ConversationRepository()

NOT_FOUND = {"code": "CONVERSATION_NOT_FOUND", "message": "Conversation was not found."}


class JournalEntryCreate(BaseModel):
    conversation_id: str = Field(min_length=1)
    # "summary": keep only the summary (which the user may have edited).
    # "entry": keep the summary plus the whole conversation.
    kind: Literal["summary", "entry"]
    title: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=4000)
    # The user chose to replace this earlier save of the same conversation
    # instead of keeping both.
    replaces_entry_id: str | None = Field(default=None, min_length=1, max_length=64)


class JournalEntryUpdate(BaseModel):
    # Either or both. The saved conversation itself is never edited: it is
    # the record of what was said.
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


@router.post("/conversations/{conversation_id}/summary", response_model=JournalSummary)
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


@router.get("/users/me/summaries", response_model=JournalList)
async def list_journal(
    conversation_id: str | None = None,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> JournalList:
    """All entries, or (``conversation_id``) the ones saved from one conversation."""
    query = select(JournalEntry).where(JournalEntry.user_id == user_id)
    if conversation_id is not None:
        query = query.where(JournalEntry.conversation_id == conversation_id)
    async with session.begin():
        rows = await session.execute(
            query.order_by(JournalEntry.created_at.desc()).limit(200)
        )
        return JournalList(entries=[_entry(row) for row in rows.scalars()])


@router.post("/users/me/summaries", response_model=JournalEntryResponse, status_code=201)
async def save_journal_entry(
    payload: JournalEntryCreate,
    response: Response,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> JournalEntryResponse:
    """Keep what the user chose: the summary, or the summary and the conversation,
    as a new entry or in place of an earlier one from the same conversation."""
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
        title = ((payload.title or "").strip() or conversation.title or fallback)[:200]
        if payload.replaces_entry_id is not None:
            row = await session.get(JournalEntry, payload.replaces_entry_id)
            if row is None or row.user_id != user_id or row.conversation_id != conversation.id:
                raise HTTPException(status_code=404, detail="Journal entry was not found.")
            row.kind = payload.kind
            row.title = title
            row.summary = summary
            row.transcript = transcript
            # Shown as when it was saved, so the list puts it first again.
            row.created_at = datetime.now(UTC)
            response.status_code = 200
        else:
            row = JournalEntry(
                id=str(uuid4()),
                user_id=user_id,
                conversation_id=conversation.id,
                kind=payload.kind,
                title=title,
                summary=summary,
                transcript=transcript,
                created_at=datetime.now(UTC),
            )
            session.add(row)
        await session.flush()
        return _entry(row)


@router.patch("/users/me/summaries/{entry_id}", response_model=JournalEntryResponse)
async def update_journal_entry(
    entry_id: str,
    payload: JournalEntryUpdate,
    user_id: str = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_db_session),
) -> JournalEntryResponse:
    """Rename a saved summary (to find it, or to keep it discreet) or rewrite
    its text. Its date is unchanged."""
    if payload.title is None and payload.summary is None:
        raise HTTPException(status_code=422, detail="Nothing to change.")
    title = payload.title.strip() if payload.title is not None else None
    if title == "":
        raise HTTPException(status_code=422, detail="A name is required.")
    async with session.begin():
        row = await session.get(JournalEntry, entry_id)
        if row is None or row.user_id != user_id:
            raise HTTPException(status_code=404, detail="Journal entry was not found.")
        if payload.summary is not None:
            summary = payload.summary.strip() or None
            # An entry that kept the conversation is still something without
            # a summary; a summary-only entry would be empty.
            if summary is None and row.kind == "summary":
                raise HTTPException(status_code=422, detail="A summary is required.")
            row.summary = summary
        if title is not None:
            row.title = title
        await session.flush()
        return _entry(row)


@router.delete("/users/me/summaries/{entry_id}", status_code=204)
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
