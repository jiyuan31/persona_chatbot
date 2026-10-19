import asyncio

import httpx

from frontend import chainlit_app


def test_initialize_chat_session_retries_transient_backend_errors(monkeypatch):
    attempts = 0
    delays = []

    async def ensure_application_session():
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise httpx.ConnectError("Backend is starting.")

    async def backend_get(path):
        assert path == "/auth/config"
        return {"account_login_enabled": False}

    async def sleep(delay):
        delays.append(delay)

    monkeypatch.setattr(
        chainlit_app,
        "ensure_application_session",
        ensure_application_session,
    )
    monkeypatch.setattr(chainlit_app, "backend_get", backend_get)
    monkeypatch.setattr(chainlit_app.asyncio, "sleep", sleep)

    result = asyncio.run(chainlit_app.initialize_chat_session())

    assert result == {"account_login_enabled": False}
    assert attempts == 3
    assert delays == [1, 2]
