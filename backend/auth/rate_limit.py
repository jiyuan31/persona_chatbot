from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import AuthRateLimit
from .tokens import hash_flow_secret


_RATE_LIMITS: dict[str, tuple[int, int]] = {
    "/auth/guest": (10, 60),
    "/auth/login/start": (5, 600),
    # A care home's residents may share one address: room for a few at once.
    "/auth/register": (10, 600),
    "/auth/password-login": (10, 60),
    "/auth/login/status": (30, 60),
    "/auth/oidc/callback": (15, 60),
    "/chat": (30, 60),
    "/speech/transcribe": (10, 60),
}


def _request_policy(path: str) -> tuple[str, int, int] | None:
    if path.startswith("/auth/login/status/"):
        key = "/auth/login/status"
    elif path == "/chat/stream":
        # Streamed replies share the /chat limit.
        key = "/chat"
    else:
        key = path
    limits = _RATE_LIMITS.get(key)
    return (key, *limits) if limits else None


async def enforce_request_rate_limit(
    *,
    request: Request,
    session: AsyncSession,
) -> None:
    policy = _request_policy(request.url.path)
    if policy is None:
        return
    route, maximum, window_seconds = policy
    client_ip = request.client.host if request.client is not None else "unknown"
    rate_key = hash_flow_secret(f"rate:{route}:{client_ip}")
    now = datetime.now(UTC)
    window_timestamp = int(now.timestamp()) // window_seconds * window_seconds
    window_started_at = datetime.fromtimestamp(window_timestamp, UTC)

    dialect_name = session.bind.dialect.name if session.bind is not None else ""
    if dialect_name == "postgresql":
        insert = postgresql_insert
    elif dialect_name == "sqlite":
        insert = sqlite_insert
    else:
        raise RuntimeError(
            f"Database dialect {dialect_name!r} does not support authentication rate limiting."
        )

    statement = insert(AuthRateLimit).values(
        key=rate_key,
        window_started_at=window_started_at,
        request_count=1,
    )
    statement = statement.on_conflict_do_update(
        index_elements=[AuthRateLimit.key],
        set_={
            "window_started_at": case(
                (
                    AuthRateLimit.window_started_at != window_started_at,
                    window_started_at,
                ),
                else_=AuthRateLimit.window_started_at,
            ),
            "request_count": case(
                (
                    AuthRateLimit.window_started_at != window_started_at,
                    1,
                ),
                else_=AuthRateLimit.request_count + 1,
            ),
        },
    )
    result = await session.execute(
        statement.returning(AuthRateLimit.request_count)
    )
    request_count = result.scalar_one()

    if request_count == 1 and now.minute == 0:
        await session.execute(
            delete(AuthRateLimit).where(
                AuthRateLimit.window_started_at < now - timedelta(days=1)
            )
        )
    await session.commit()

    if request_count > maximum:
        retry_after = window_seconds - int(now.timestamp()) % window_seconds
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )
