"""Web Push for reminders: saving and removing a device's subscription, and
the dispatcher pushing a due reminder once plus its single follow-up, never
in a private session. ``webpush`` is mocked; nothing leaves the test."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

from pywebpush import WebPushException
from sqlalchemy import select

from backend.database.models import Conversation, PushSubscription
from backend.reminders import push as push_module
from backend.reminders.dispatch import dispatch_tick
from test_conversation_api import _setup, _teardown
from test_reminders import _due, reminder_body

ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-a"
SUBSCRIPTION = {"endpoint": ENDPOINT, "keys": {"p256dh": "BPublicKey", "auth": "authSecret"}}


def _vapid(monkeypatch):
    monkeypatch.setenv("VAPID_PUBLIC_KEY", "BTestPublicKey")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "test-private-key")
    monkeypatch.setenv("VAPID_SUBJECT", "mailto:admin@example.org")


def _no_vapid(monkeypatch):
    for name in ("VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "VAPID_SUBJECT"):
        monkeypatch.delenv(name, raising=False)


def _mock_webpush(monkeypatch, status=None):
    """Records every push; ``status`` makes the push service refuse it."""
    sent = []

    def fake_webpush(*, subscription_info, data, **kwargs):
        sent.append({"endpoint": subscription_info["endpoint"], "data": json.loads(data), **kwargs})
        if status is not None:
            response = type("Response", (), {"status_code": status})()
            raise WebPushException("refused", response=response)

    monkeypatch.setattr(push_module, "webpush", fake_webpush)
    return sent


async def _subscriptions(sessions):
    async with sessions() as session:
        return list((await session.execute(select(PushSubscription))).scalars())


async def _due_reminder(client, sessions, **changes):
    tomorrow = (datetime.now(UTC) + timedelta(days=2)).date().isoformat()
    reminder = (
        await client.post(
            "/users/me/reminders",
            json=reminder_body(repeat="none", start_date=tomorrow, **changes),
        )
    ).json()
    due, _ = await _due(sessions, reminder["id"])
    return due


# --- Subscription endpoints -----------------------------------------------


def test_push_config_reports_whether_the_server_sends_push(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        try:
            _no_vapid(monkeypatch)
            assert (await client.get("/users/me/push")).json() == {"available": False, "public_key": None}
            refused = await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            assert refused.status_code == 503
            assert refused.json()["detail"]["code"] == "PUSH_UNAVAILABLE"
            assert await _subscriptions(sessions) == []

            _vapid(monkeypatch)
            assert (await client.get("/users/me/push")).json() == {
                "available": True,
                "public_key": "BTestPublicKey",
            }
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_save_refresh_and_delete_a_subscription(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        try:
            saved = await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            assert saved.status_code == 204, saved.text
            # Subscribing again (new keys) refreshes the same row.
            renewed = {**SUBSCRIPTION, "keys": {"p256dh": "BNewKey", "auth": "newAuth"}}
            assert (await client.put("/users/me/push/subscription", json=renewed)).status_code == 204
            [row] = await _subscriptions(sessions)
            assert (row.user_id, row.p256dh, row.auth) == ("user-a", "BNewKey", "newAuth")

            # Another user cannot remove it...
            current["user"] = "user-b"
            gone = await client.request("DELETE", "/users/me/push/subscription", json={"endpoint": ENDPOINT})
            assert gone.status_code == 204
            assert len(await _subscriptions(sessions)) == 1
            # ...but the owner can, and removing it twice is fine.
            current["user"] = "user-a"
            for _ in range(2):
                gone = await client.request(
                    "DELETE", "/users/me/push/subscription", json={"endpoint": ENDPOINT}
                )
                assert gone.status_code == 204
            assert await _subscriptions(sessions) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_device_that_signs_in_to_another_account_moves_its_subscription(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        try:
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            current["user"] = "user-b"
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            [row] = await _subscriptions(sessions)
            assert row.user_id == "user-b"
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_subscription_must_be_a_push_service_url(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        try:
            for endpoint in ("http://push.example.org/x", "javascript:alert(1)", ""):
                bad = await client.put(
                    "/users/me/push/subscription", json={**SUBSCRIPTION, "endpoint": endpoint}
                )
                assert bad.status_code == 422
            missing_keys = await client.put("/users/me/push/subscription", json={"endpoint": ENDPOINT})
            assert missing_keys.status_code == 422
            assert await _subscriptions(sessions) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_only_the_newest_devices_are_kept(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        try:
            limit = push_module.MAXIMUM_SUBSCRIPTIONS_PER_USER
            for n in range(limit + 2):
                await client.put(
                    "/users/me/push/subscription", json={**SUBSCRIPTION, "endpoint": f"{ENDPOINT}-{n}"}
                )
            assert len(await _subscriptions(sessions)) == limit
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


# --- Push dispatch --------------------------------------------------------


def test_a_due_reminder_is_pushed_once_and_once_more_for_its_follow_up(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        sent = _mock_webpush(monkeypatch)
        try:
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            due = await _due_reminder(client, sessions, title="Take my pills")

            assert await dispatch_tick(sessions, due) == 1
            [first] = sent
            assert first["endpoint"] == ENDPOINT
            assert first["data"]["title"] == "Reminder"
            assert first["data"]["body"] == "Take my pills"
            assert first["vapid_claims"] == {"sub": "mailto:admin@example.org"}
            delivery_id = first["data"]["tag"]

            # Nothing more while it waits, however often the dispatcher runs.
            for minutes in (1, 10, 29):
                await dispatch_tick(sessions, due + timedelta(minutes=minutes))
            assert len(sent) == 1

            # The single follow-up, under the same tag (replaces the first).
            await dispatch_tick(sessions, due + timedelta(minutes=31))
            assert len(sent) == 2
            assert sent[1]["data"]["title"] == "Just checking in"
            assert sent[1]["data"]["tag"] == delivery_id

            # Then never again.
            for minutes in (45, 90, 121, 300):
                await dispatch_tick(sessions, due + timedelta(minutes=minutes))
            assert len(sent) == 2
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_an_answered_reminder_gets_no_follow_up_push(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        sent = _mock_webpush(monkeypatch)
        try:
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            due = await _due_reminder(client, sessions)
            await dispatch_tick(sessions, due)
            [card] = (await client.get("/users/me/reminders/due")).json()["due"]
            await client.post(
                f"/users/me/reminders/deliveries/{card['delivery_id']}/response", json={"action": "done"}
            )
            await dispatch_tick(sessions, due + timedelta(minutes=31))
            assert len(sent) == 1
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_no_push_while_the_user_is_in_a_private_session(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        sent = _mock_webpush(monkeypatch)
        try:
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            due = await _due_reminder(client, sessions)
            async with sessions() as session, session.begin():
                session.add(
                    Conversation(
                        id="private-1",
                        user_id="user-a",
                        privacy_mode="ephemeral",
                        last_message_at=due - timedelta(minutes=5),
                        expires_at=due + timedelta(hours=24),
                    )
                )
            await dispatch_tick(sessions, due)
            assert sent == []
            # The in-app card still shows it.
            assert len((await client.get("/users/me/reminders/due")).json()["due"]) == 1
            # Not pushed late either, once the private session is idle: only
            # the follow-up, which comes after it.
            await dispatch_tick(sessions, due + timedelta(minutes=20))
            assert sent == []
            await dispatch_tick(sessions, due + timedelta(minutes=40))
            assert [s["data"]["title"] for s in sent] == ["Just checking in"]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_pushes_go_only_to_the_reminders_owner(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        sent = _mock_webpush(monkeypatch)
        try:
            current["user"] = "user-b"
            await client.put(
                "/users/me/push/subscription", json={**SUBSCRIPTION, "endpoint": f"{ENDPOINT}-b"}
            )
            current["user"] = "user-a"
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            due = await _due_reminder(client, sessions)
            await dispatch_tick(sessions, due)
            assert [s["endpoint"] for s in sent] == [ENDPOINT]
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_subscription_the_push_service_dropped_is_deleted(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        sent = _mock_webpush(monkeypatch, status=410)
        try:
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            due = await _due_reminder(client, sessions)
            await dispatch_tick(sessions, due)
            assert len(sent) == 1
            assert await _subscriptions(sessions) == []
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_a_failed_push_keeps_the_subscription_and_is_not_retried(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        sent = _mock_webpush(monkeypatch, status=500)
        try:
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            due = await _due_reminder(client, sessions)
            await dispatch_tick(sessions, due)
            await dispatch_tick(sessions, due + timedelta(minutes=1))
            assert len(sent) == 1
            assert len(await _subscriptions(sessions)) == 1
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def test_without_vapid_keys_nothing_is_pushed(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
        _no_vapid(monkeypatch)
        sent = _mock_webpush(monkeypatch)
        try:
            due = await _due_reminder(client, sessions)
            assert await dispatch_tick(sessions, due) == 1
            assert sent == []
            assert len((await client.get("/users/me/reminders/due")).json()["due"]) == 1
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())
