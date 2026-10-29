"""Any conversation, not only a journaling one, can be summarized and the
summary kept in the Journal, where it outlives the conversation."""

import asyncio
import json
from types import SimpleNamespace

from backend.journal.summary import (
    CONVERSATION_SUMMARY_INSTRUCTION,
    JOURNAL_SUMMARY_INSTRUCTION,
    JournalSummarizer,
    JournalSummary,
)
from test_conversation_api import _setup, _teardown

ADVICE = "You asked about night waking. You could try a calm bedtime routine."


def summarize_with(session_type):
    seen = {}

    class Router:
        async def generate_structured(self, **kwargs):
            seen.update(kwargs)
            return SimpleNamespace(value=JournalSummary(title="Night waking", summary=ADVICE))

    result = asyncio.run(
        JournalSummarizer(router=Router()).summarize(
            [{"role": "user", "content": "My mom wakes up at night."}], session_type=session_type
        )
    )
    return result, seen["system_instruction"]


def test_a_conversation_summary_keeps_the_suggestions():
    result, instruction = summarize_with("talk")
    assert instruction == CONVERSATION_SUMMARY_INSTRUCTION
    assert result.summary == ADVICE


def test_a_journal_summary_still_drops_advice():
    result, instruction = summarize_with("journal")
    assert instruction == JOURNAL_SUMMARY_INSTRUCTION
    assert result.summary == "You asked about night waking."


def test_any_conversation_can_be_summarized_and_the_summary_kept(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        seen = {}

        async def summarize(messages, *, session_type):
            seen["session_type"] = session_type
            return JournalSummary(title="Night waking", summary=ADVICE)

        monkeypatch.setattr(main.app.state, "journal_summarizer", SimpleNamespace(summarize=summarize))
        try:
            conversation = (
                await client.post("/conversations", json={"session_type": "information"})
            ).json()["id"]
            async with sessions() as session:
                async with session.begin():
                    for role, content in (
                        ("user", "My mom wakes up at night. What helps?"),
                        ("assistant", "A calm bedtime routine can help."),
                    ):
                        await main.conversation_repository.append(
                            session=session,
                            user_id="user-a",
                            conversation_id=conversation,
                            role=role,
                            content=content,
                        )

            summary = await client.post(f"/conversations/{conversation}/journal-summary")
            assert summary.status_code == 200
            assert seen["session_type"] == "information"

            saved = await client.post(
                "/users/me/journal",
                json={"conversation_id": conversation, "kind": "summary", "summary": ADVICE},
            )
            assert saved.status_code == 201
            assert saved.json()["title"] == "Conversation summary"

            # Deleting the conversation keeps the summary the user chose to save.
            assert (await client.delete(f"/conversations/{conversation}")).status_code == 204
            entries = (await client.get("/users/me/journal")).json()["entries"]
            assert [(e["summary"], e["conversation_id"]) for e in entries] == [(ADVICE, None)]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_cited_sources_reach_the_summarizer():
    seen = {}

    class Router:
        async def generate_structured(self, **kwargs):
            seen.update(kwargs)
            return SimpleNamespace(value=JournalSummary(title="Night waking", summary=ADVICE))

    citation = {"title": "Managing Personality and Behavior Changes", "publisher": "U.S. National Institute on Aging (NIA), NIH"}
    asyncio.run(
        JournalSummarizer(router=Router()).summarize(
            [
                {"role": "user", "content": "What helps at bedtime?"},
                {"role": "assistant", "content": "Keep a routine.", "metadata": {"citations": [citation]}},
            ],
            session_type="talk",
        )
    )
    assert json.loads(seen["contents"])["conversation"][1]["sources"] == [
        "Managing Personality and Behavior Changes (U.S. National Institute on Aging (NIA), NIH)"
    ]
