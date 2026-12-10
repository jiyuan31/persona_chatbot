""""Remember from this summary": facts picked out of a saved summary are
offered, never kept on their own; only the ones the user ticks are kept,
checked again as memories the user adds; the summary is unchanged."""

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select

from backend.database.models import JournalEntry, UserMemory
from backend.memory.models import (
    MemoryCandidate,
    MemoryExtractionResult,
    MemorySensitivity,
    MemoryType,
)
from test_conversation_api import _setup, _teardown

SUMMARY = (
    "You told me your granddaughter Lily is visiting on Sunday, and that you love baking scones. "
    "You said you have felt a bit lonely lately."
)


def candidate(value, key, memory_type=MemoryType.INTEREST, **extra):
    return MemoryCandidate(
        memory_type=memory_type,
        key=key,
        value=value,
        confidence=0.95,
        sensitivity=extra.pop("sensitivity", MemorySensitivity.LOW),
        explicitly_stated=True,
        suitable_for_long_term_memory=True,
        **extra,
    )


async def add_entry(sessions, *, user_id="user-a", summary=SUMMARY):
    entry_id = str(uuid4())
    async with sessions() as session:
        async with session.begin():
            session.add(
                JournalEntry(
                    id=entry_id,
                    user_id=user_id,
                    conversation_id=None,
                    kind="summary",
                    title="Lily's visit",
                    summary=summary,
                    transcript=None,
                    created_at=datetime.now(UTC),
                )
            )
    return entry_id


def fake_extractor(main, monkeypatch, candidates, seen=None):
    async def extract(**kwargs):
        if seen is not None:
            seen.append(kwargs)
        return MemoryExtractionResult(candidates=candidates)

    monkeypatch.setattr(main.memory_extractor, "extract", extract)


def test_suggestions_are_offered_not_kept(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        seen = []
        fake_extractor(
            main,
            monkeypatch,
            [
                candidate("Granddaughter visits on Sunday", "granddaughter_visit", MemoryType.TEMPORARY_CONTEXT, expires_in_days=4),
                candidate("Loves baking scones", "baking"),
                # Refused by the same rules as any memory: never offered.
                candidate("Takes metformin daily", "medicine", MemoryType.ROUTINE),
                candidate("Feels lonely", "mood", sensitivity=MemorySensitivity.HIGH),
            ],
            seen,
        )
        try:
            entry_id = await add_entry(sessions)
            response = await client.post(f"/users/me/summaries/{entry_id}/memory-suggestions?local_today=2026-12-08")
            assert response.status_code == 200, response.text
            suggestions = response.json()["suggestions"]
            assert [s["value"] for s in suggestions] == ["Granddaughter visits on Sunday", "Loves baking scones"]
            assert suggestions[0]["expires_in_days"] == 4 and suggestions[1]["expires_in_days"] is None
            assert seen[0]["user_message"] == SUMMARY
            assert seen[0]["from_summary"]["local_today"] == "2026-12-08"
            async with sessions() as session:
                assert (await session.scalars(select(UserMemory))).all() == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_only_ticked_ones_are_kept_and_the_summary_is_unchanged(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            entry_id = await add_entry(sessions)
            kept = await client.post(
                f"/users/me/summaries/{entry_id}/memories",
                json={
                    "memories": [
                        {"key": "granddaughter_visit", "memory_type": "temporary_context", "value": "Granddaughter visits on Sunday", "expires_in_days": 4},
                        {"key": "baking", "memory_type": "interest", "value": "Loves baking scones"},
                    ]
                },
            )
            assert kept.status_code == 200, kept.text
            assert [m["value"] for m in kept.json()["saved"]] == ["Granddaughter visits on Sunday", "Loves baking scones"]
            # Shown under What I remember like any other memory.
            assert "Loves baking scones" in str((await client.get("/users/me/memories")).json())
            async with sessions() as session:
                rows = (await session.scalars(select(UserMemory).order_by(UserMemory.value))).all()
                assert [(r.status, r.source_type) for r in rows] == [("active", "from_summary")] * 2
                visit = next(r for r in rows if r.key == "granddaughter_visit")
                assert visit.expires_at is not None
                assert next(r for r in rows if r.key == "baking").expires_at is None
                assert (await session.get(JournalEntry, entry_id)).summary == SUMMARY

            again = await client.post(
                f"/users/me/summaries/{entry_id}/memories",
                json={"memories": [{"key": "baking", "memory_type": "interest", "value": "Loves baking scones"}]},
            )
            assert again.json() == {"saved": [], "already": ["Loves baking scones"]}
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_kept_memories_are_checked_again(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            entry_id = await add_entry(sessions)
            url = f"/users/me/summaries/{entry_id}/memories"
            refused = await client.post(url, json={"memories": [{"key": "medicine", "memory_type": "routine", "value": "Takes metformin every morning"}]})
            assert refused.status_code == 422
            assert refused.json()["detail"]["code"] == "MEMORY_NOT_ALLOWED"
            no_end = await client.post(url, json={"memories": [{"key": "trip", "memory_type": "temporary_context", "value": "Visiting Ann"}]})
            assert no_end.status_code == 422
            care = await client.post(url, json={"memories": [{"key": "radio", "memory_type": "routine", "value": "Likes the radio", "subject": "care_recipient"}]})
            assert care.status_code == 422  # not a caregiver
            bad_key = await client.post(url, json={"memories": [{"key": "Bad Key!", "memory_type": "interest", "value": "Likes tea"}]})
            assert bad_key.status_code == 422
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_another_users_summary_or_memory_off(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        fake_extractor(main, monkeypatch, [candidate("Loves baking scones", "baking")])
        try:
            theirs = await add_entry(sessions, user_id="user-b")
            assert (await client.post(f"/users/me/summaries/{theirs}/memory-suggestions")).status_code == 404
            assert (await client.post(f"/users/me/summaries/missing/memory-suggestions")).status_code == 404

            mine = await add_entry(sessions)

            async def memory_off(**_kwargs):
                return False

            monkeypatch.setattr(main.memory_repository, "is_enabled", memory_off)
            off = await client.post(f"/users/me/summaries/{mine}/memory-suggestions")
            assert off.status_code == 409 and off.json()["detail"]["code"] == "MEMORY_OFF"
            keep = await client.post(
                f"/users/me/summaries/{mine}/memories",
                json={"memories": [{"key": "baking", "memory_type": "interest", "value": "Loves baking scones"}]},
            )
            assert keep.status_code == 409
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
