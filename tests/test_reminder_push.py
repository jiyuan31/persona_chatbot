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
from backend.conversation import cleanup as conversation_cleanup
from backend.reminders import dispatch as dispatch_module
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


# --- Errors that must not stop reminders ----------------------------------


def test_a_subject_the_push_library_refuses_turns_push_off_with_one_error(monkeypatch, caplog):
    # On mercy, "https://personabot.cse.lehigh.edu:8010" (a port) made every
    # push raise, which ended the dispatcher (November 2026).
    _vapid(monkeypatch)
    monkeypatch.setattr(push_module, "_reported_subjects", set())
    monkeypatch.setenv("VAPID_SUBJECT", "https://personabot.example.edu:8010")
    with caplog.at_level("ERROR", logger=push_module.logger.name):
        assert push_module.vapid_config() is None
        assert push_module.vapid_config() is None
    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == 1  # once, not every minute
    assert "VAPID_SUBJECT" in errors[0].getMessage()


def test_the_subjects_the_push_library_accepts():
    for subject in ("mailto:admin@example.org", "https://personabot.example.edu", "https://localhost"):
        assert push_module.subject_is_valid(subject), subject
    for subject in ("https://personabot.example.edu:8010", "https://example.org/contact", "admin@example.org", "http://example.org"):
        assert not push_module.subject_is_valid(subject), subject


def test_an_unexpected_error_in_one_push_still_sends_the_others(monkeypatch):
    async def run():
        main, engine, sessions, client, current = await _setup(monkeypatch)
        _vapid(monkeypatch)
        sent = []

        def flaky_webpush(*, subscription_info, data, **kwargs):
            if subscription_info["endpoint"] == ENDPOINT:
                raise ValueError("not a push-service error")
            sent.append(subscription_info["endpoint"])

        monkeypatch.setattr(push_module, "webpush", flaky_webpush)
        try:
            other = {**SUBSCRIPTION, "endpoint": "https://fcm.googleapis.com/fcm/send/device-b"}
            await client.put("/users/me/push/subscription", json=SUBSCRIPTION)
            await client.put("/users/me/push/subscription", json=other)
            due = await _due_reminder(client, sessions)
            assert await dispatch_tick(sessions, due) == 1
            assert sent == [other["endpoint"]]
            # The failing device keeps its subscription (it was not "gone").
            assert len(await _subscriptions(sessions)) == 2
        finally:
            await _teardown(main, engine, client)

    asyncio.run(run())


def _stop_after(calls: int):
    """An asyncio.sleep stand-in that ends the loop after ``calls`` sleeps."""
    slept = []

    async def fake_sleep(seconds):
        slept.append(seconds)
        if len(slept) >= calls:
            raise asyncio.CancelledError

    return slept, fake_sleep


def test_the_reminder_loop_keeps_running_after_an_unexpected_error(monkeypatch):
    ticks = []

    async def tick():
        ticks.append(1)
        if len(ticks) == 1:
            raise RuntimeError("anything but a database error")
        return 0

    slept, fake_sleep = _stop_after(3)
    monkeypatch.setattr(dispatch_module, "dispatch_tick", tick)
    monkeypatch.setattr(dispatch_module.asyncio, "sleep", fake_sleep)
    try:
        asyncio.run(dispatch_module.run_reminder_dispatch())
    except asyncio.CancelledError:
        pass
    assert len(ticks) == 3  # it ran again after the error


def test_the_private_session_cleanup_keeps_running_after_an_unexpected_error(monkeypatch):
    sweeps = []

    async def sweep():
        sweeps.append(1)
        if len(sweeps) == 1:
            raise RuntimeError("anything but a database error")
        return 0

    slept, fake_sleep = _stop_after(2)
    monkeypatch.setattr(conversation_cleanup, "purge_expired_private_sessions", sweep)
    monkeypatch.setattr(conversation_cleanup.asyncio, "sleep", fake_sleep)
    try:
        asyncio.run(conversation_cleanup.run_private_session_cleanup())
    except asyncio.CancelledError:
        pass
    assert len(sweeps) == 2
