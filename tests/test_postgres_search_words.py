"""The words the PostgreSQL search looks for (backend/knowledge/repository.py).

The search matches any of them (like the SQLite search), not all: needing
every word found nothing for "How can I sleep better at night?" on the
deployed app. Checked against a Neon branch by hand (six everyday health
questions: the same number of chunks from the same sources on both)."""

import asyncio
from types import SimpleNamespace

from backend.knowledge.repository import TOPIC_MATCH_SCORE, KnowledgeRepository, postgres_query_words


class _CapturingSession:
    """Records the PostgreSQL statement instead of running it (the tests use SQLite)."""

    def __init__(self):
        self.sql = ""
        self.parameters = {}

    def get_bind(self):
        return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

    async def execute(self, statement, parameters):
        self.sql = str(statement)
        self.parameters = parameters
        return []


def test_a_topic_match_scores_as_a_fraction_not_zero():
    # Beside "ELSE 0", asyncpg sent the topic score as an integer: 0.05 became
    # 0, so a topic's chunks (no query words in them) fell under the
    # retrieval cut-off and a chair-exercise question got no approved sources.
    # Found on a Neon branch; this pins the cast that fixed it.
    session = _CapturingSession()
    asyncio.run(
        KnowledgeRepository().search_full_text(
            session=session,
            query="What are some easy exercises I can do sitting in a chair?",
            locale="en-US",
            topics=["physical_activity"],
        )
    )
    assert "CAST(:topic_score AS double precision)" in session.sql
    assert "ELSE 0.0 END" in session.sql
    assert session.parameters["topic_score"] == TOPIC_MATCH_SCORE > 0.01


def test_only_plain_words_are_kept_for_the_tsquery():
    assert postgres_query_words("How can I sleep better at night?") == ["sleep", "better", "night"]
    # Nothing that to_tsquery would read as an operator gets through.
    assert postgres_query_words("knees & hips | (pain) !walking:*") == ["knees", "hips", "pain", "walking"]
    assert postgres_query_words("Is it OK? Is it OK?") == []
