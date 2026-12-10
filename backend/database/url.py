"""The database address as the app's async driver needs it.

Hosted Postgres services (Neon, Render, Supabase) hand out addresses like
``postgresql://user:pw@host/db?sslmode=require&channel_binding=require``.
The app uses SQLAlchemy's asyncpg driver, which needs ``postgresql+asyncpg://``
and takes ``ssl=require`` instead of ``sslmode``; ``channel_binding`` it does
not know at all. So the address can be pasted exactly as the service shows it.
A connection pooler in transaction mode (Neon's ``-pooler`` hosts) cannot keep
asyncpg's prepared statements between requests, so they are turned off there.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_SSL_MODES = {"require", "verify-ca", "verify-full", "prefer", "allow", "disable"}


def async_database_url(raw: str) -> tuple[str, dict[str, Any]]:
    """``(url, connect_args)`` for ``create_async_engine``."""
    url = raw.strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix):]
            break
    if not url.startswith("postgresql+asyncpg://"):
        return url, {}  # SQLite and anything else: as given
    parts = urlsplit(url)
    query: list[tuple[str, str]] = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key == "sslmode":
            if value in _SSL_MODES and value != "disable":
                query.append(("ssl", "require" if value in ("prefer", "allow") else value))
        elif key != "channel_binding":
            query.append((key, value))
    connect_args: dict[str, Any] = {}
    if "-pooler." in (parts.hostname or ""):
        connect_args["statement_cache_size"] = 0
        query.append(("prepared_statement_cache_size", "0"))
    return urlunsplit(parts._replace(query=urlencode(query))), connect_args
