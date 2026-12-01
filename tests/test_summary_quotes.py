"""Quoted words in a summary are the user's own (CareMirror, Shi et al. 2026, §7.3.4)."""

import asyncio
from types import SimpleNamespace

from backend.journal.summary import (
    CONVERSATION_SUMMARY_INSTRUCTION,
    JOURNAL_SUMMARY_INSTRUCTION,
    JournalSummarizer,
    JournalSummary,
    mark_user_quotes,
)

SAID = ["Honestly I'm completely worn out.", "Mom didn’t recognise me at lunch."]


def test_a_quote_of_the_users_words_is_kept_with_curly_marks():
    assert mark_user_quotes('You said you felt "completely worn out".', SAID) == (
        "You said you felt “completely worn out”."
    )
    # Case, spacing, curly or straight apostrophes and edge punctuation don't matter.
    assert mark_user_quotes('You wrote "mom didn\'t  recognise me".', SAID) == (
        "You wrote “mom didn't  recognise me”."
    )
    assert mark_user_quotes("You said “Completely worn out.”", SAID) == "You said “Completely worn out.”"


def test_words_the_user_never_wrote_lose_their_quotation_marks():
    # A paraphrase, or the assistant's words, are not the user's own.
    assert mark_user_quotes('You felt "exhausted and alone".', SAID) == "You felt exhausted and alone."
    assert mark_user_quotes('You read "Caring for a parent" from the NIA.', SAID) == (
        "You read Caring for a parent from the NIA."
    )
    assert mark_user_quotes("No quotes here.", SAID) == "No quotes here."


def test_both_instructions_ask_for_the_users_own_words_in_quotes():
    for instruction in (JOURNAL_SUMMARY_INSTRUCTION, CONVERSATION_SUMMARY_INSTRUCTION):
        assert "word for" in instruction and "word, in" in instruction
        assert "never the assistant" in instruction


class FakeRouter:
    def __init__(self, summary: str):
        self.summary = summary

    async def generate_structured(self, **_kwargs):
        return SimpleNamespace(value=JournalSummary(title="A long day", summary=self.summary))


def summarize(summary: str, session_type: str) -> str:
    messages = [
        {"role": "user", "content": SAID[0]},
        {"role": "assistant", "content": "That sounds really hard. Caring for a parent is a lot."},
        {"role": "user", "content": SAID[1]},
    ]
    summarizer = JournalSummarizer(router=FakeRouter(summary))
    return asyncio.run(summarizer.summarize(messages, session_type=session_type)).summary


def test_the_summarizer_checks_quotes_against_the_users_messages_only():
    text = summarize(
        'You said you felt "completely worn out". You heard that "caring for a parent is a lot".',
        "talk",
    )
    assert "“completely worn out”" in text
    # The assistant said this one, not the user.
    assert "“caring for a parent" not in text and "caring for a parent is a lot" in text


def test_journal_summaries_mark_quotes_too():
    text = summarize('You wrote that "mom didn’t recognise me at lunch". It was a hard day.', "journal")
    assert "“mom didn’t recognise me at lunch”" in text
