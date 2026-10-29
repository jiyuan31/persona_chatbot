"""The rolling conversation summary: when it is written, how it builds up,
and that later replies get it (it is how older messages stay in context once
they fall out of the recent-message window)."""

import asyncio

from backend.memory.models import ConversationSummaryResult
from backend.memory.summary import SUMMARY_INSTRUCTION, SUMMARY_INTERVAL
from backend.schemas import ChatResponse
from test_after_reply_work import _memory_off, patch_onboarded_user, send
from test_conversation_api import _setup, _teardown


async def add_messages(main, sessions, conversation, count, start=0):
    async with sessions() as session, session.begin():
        for index in range(start, start + count):
            await main.conversation_repository.append(
                session=session,
                user_id="user-a",
                conversation_id=conversation,
                role="user" if index % 2 == 0 else "assistant",
                content=f"message {index}",
            )


async def saved_summary(main, sessions, conversation):
    async with sessions() as session, session.begin():
        return await main.conversation_summary_repository.get(
            session=session, user_id="user-a", conversation_id=conversation
        )


def run_chat(monkeypatch, scenario):
    async def run():
        main, engine, sessions, client, _current = await _setup(monkeypatch)
        patch_onboarded_user(main, monkeypatch)
        calls = {"summarize": [], "respond": []}

        async def respond(**kwargs):
            calls["respond"].append(kwargs)
            return ChatResponse(message="That sounds lovely.")

        async def summarize(*, previous_summary, messages):
            calls["summarize"].append((previous_summary, [m["content"] for m in messages]))
            return ConversationSummaryResult(summary=f"Summary {len(calls['summarize'])}.")

        monkeypatch.setattr(main.chatbot_service, "respond", respond)
        monkeypatch.setattr(main.conversation_summarizer, "summarize", summarize)
        monkeypatch.setattr(main, "safety_service", None)
        monkeypatch.setattr(main.memory_repository, "is_enabled", _memory_off)
        try:
            conversation = (await client.post("/conversations", json={})).json()["id"]
            await scenario(main, sessions, conversation, calls)
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_no_summary_before_the_interval(monkeypatch):
    async def scenario(main, sessions, conversation, calls):
        # 12 earlier messages + this turn's 2 = 14, below the interval.
        await add_messages(main, sessions, conversation, SUMMARY_INTERVAL - 4)
        await send(main, sessions, conversation, "Hello again.")
        assert calls["summarize"] == []
        assert await saved_summary(main, sessions, conversation) is None

    run_chat(monkeypatch, scenario)


def test_the_summary_builds_on_the_previous_one(monkeypatch):
    async def scenario(main, sessions, conversation, calls):
        await add_messages(main, sessions, conversation, SUMMARY_INTERVAL - 2)
        await send(main, sessions, conversation, "First round.")
        first = await saved_summary(main, sessions, conversation)
        assert first["summary"] == "Summary 1."
        assert first["covered_message_count"] == SUMMARY_INTERVAL
        previous, messages = calls["summarize"][0]
        assert previous is None
        assert len(messages) == SUMMARY_INTERVAL and messages[0] == "message 0"

        # A turn that adds too few new messages does not summarize again.
        await send(main, sessions, conversation, "In between.")
        assert len(calls["summarize"]) == 1

        # Once enough new messages build up, only those are summarized,
        # together with the previous summary.
        await add_messages(main, sessions, conversation, SUMMARY_INTERVAL - 4, start=100)
        await send(main, sessions, conversation, "Second round.")
        previous, messages = calls["summarize"][1]
        assert previous == "Summary 1."
        assert len(messages) == SUMMARY_INTERVAL
        assert "message 0" not in messages and messages[-2] == "Second round."
        second = await saved_summary(main, sessions, conversation)
        assert second["summary"] == "Summary 2."
        assert second["covered_message_count"] == 2 * SUMMARY_INTERVAL

    run_chat(monkeypatch, scenario)


def test_later_replies_get_the_summary(monkeypatch):
    async def scenario(main, sessions, conversation, calls):
        await add_messages(main, sessions, conversation, SUMMARY_INTERVAL - 2)
        await send(main, sessions, conversation, "Before the summary.")
        before = calls["respond"][0]["approved_context"]
        assert not any(item["type"] == "conversation_summary" for item in before)

        await send(main, sessions, conversation, "After the summary.")
        after = calls["respond"][1]["approved_context"]
        assert {"type": "conversation_summary", "content": "Summary 1."} in after

    run_chat(monkeypatch, scenario)


def test_the_prompt_asks_to_keep_specific_details():
    # The live failure: "every Tuesday afternoon" became "weekly".
    for phrase in ("days and times", "every Tuesday", "names of pets", "Do not generalize"):
        assert phrase in SUMMARY_INSTRUCTION


def test_blank_runs_in_the_model_output_are_collapsed():
    from types import SimpleNamespace

    from backend.memory.summary import ConversationSummarizer

    class Router:
        async def generate_structured(self, **_):
            padded = "Sister visits every Tuesday.  \n\n\n" + " \n" * 300 + "They bake bread."
            return SimpleNamespace(value=ConversationSummaryResult(summary=padded))

    result = asyncio.run(
        ConversationSummarizer(router=Router()).summarize(previous_summary=None, messages=[])
    )
    assert result.summary == "Sister visits every Tuesday. They bake bread."
