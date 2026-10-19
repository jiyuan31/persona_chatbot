import asyncio

from frontend import chainlit_app


def test_initial_avatar_selection_seeds_persona_name_from_avatar(
    monkeypatch,
):
    async def choose_avatar(_catalog):
        return "ming-01"

    async def collect_persona_values(*, schema, existing_values=None):
        return existing_values

    async def confirm_onboarding(**_kwargs):
        return "save"

    async def backend_put(_path, payload):
        saved_payload.update(payload)
        return {"completed": True}

    class Message:
        async def send(self):
            return None

    saved_payload = {}
    avatar_catalog = {
        "avatars": [
            {
                "id": "ming-01",
                "label": "Ming",
                "persona_defaults": {
                    "display_name": "Ming",
                },
            },
        ],
    }

    monkeypatch.setattr(
        chainlit_app,
        "choose_catalog_avatar",
        choose_avatar,
    )
    monkeypatch.setattr(
        chainlit_app,
        "collect_persona_values",
        collect_persona_values,
    )
    monkeypatch.setattr(
        chainlit_app,
        "confirm_onboarding",
        confirm_onboarding,
    )
    monkeypatch.setattr(
        chainlit_app,
        "backend_put",
        backend_put,
    )
    monkeypatch.setattr(
        chainlit_app.cl,
        "Message",
        lambda **_kwargs: Message(),
    )

    saved = asyncio.run(
        chainlit_app.run_onboarding(
            status={
                "persona": None,
                "avatar": None,
            },
            persona_schema={
                "defaults": {
                    "display_name": "Mei",
                },
                "fields": [],
            },
            avatar_catalog=avatar_catalog,
        )
    )

    assert saved == {"completed": True}
    assert saved_payload["persona_values"]["display_name"] == "Ming"
    assert saved_payload["catalog_avatar_id"] == "ming-01"
