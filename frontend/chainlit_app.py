"""Chainlit frontend for the assistant onboarding and chat experience.

The app collects persona and profile choices, saves them through the backend API,
and then starts the conversational interface with the selected assistant identity.
"""

import os
import uuid
from typing import Any

import chainlit as cl
import httpx
from chainlit.input_widget import (
    Select,
    Slider,
    Switch,
    TextInput,
)
from dotenv import load_dotenv


load_dotenv()

BACKEND_URL = os.getenv(
    "BACKEND_URL",
    "http://localhost:8000",
)

# Development only. Replace this with authenticated identity.
DEV_USER_ID = os.getenv(
    "DEV_USER_ID",
    "test-user-1",
)


def auth_headers() -> dict[str, str]:
    return {
        "X-User-ID": DEV_USER_ID,
    }


async def backend_get(path: str) -> Any:
    async with httpx.AsyncClient(
        timeout=30.0
    ) as client:
        response = await client.get(
            f"{BACKEND_URL}{path}",
            headers=auth_headers(),
        )
        response.raise_for_status()
        return response.json()


async def backend_put(
    path: str,
    payload: dict[str, Any],
) -> Any:
    url = f"{BACKEND_URL}{path}"

    print("PUT URL:", url)
    print("PUT payload:", payload)

    async with httpx.AsyncClient(
        timeout=30.0
    ) as client:
        response = await client.put(
            url,
            headers=auth_headers(),
            json=payload,
        )

    print("Backend status:", response.status_code)
    print("Backend response:", response.text)

    response.raise_for_status()
    return response.json()


# Turn schema metadata into the appropriate Chainlit form widgets.
def build_widget(
    field: dict[str, Any],
    current_values: dict[str, Any],
):
    key = field["key"]
    initial = current_values.get(
        key,
        field["default"],
    )

    common = {
        "id": key,
        "label": field["label"],
        "description": field.get("description", ""),
    }

    if field["field_type"] == "text":
        return TextInput(
            **common,
            initial=str(initial),
        )

    if field["field_type"] == "slider":
        return Slider(
            **common,
            initial=int(initial),
            min=int(field["minimum"]),
            max=int(field["maximum"]),
            step=int(field["step"]),
        )

    if field["field_type"] == "select":
        options = field["options"]

        try:
            initial_index = options.index(initial)
        except ValueError:
            initial_index = 0

        return Select(
            **common,
            values=options,
            initial_index=initial_index,
        )

    if field["field_type"] == "switch":
        return Switch(
            **common,
            initial=bool(initial),
        )

    raise ValueError(
        f"Unsupported persona field type: "
        f"{field['field_type']}"
    )


async def show_persona_settings(
    *,
    schema: dict[str, Any],
    current_values: dict[str, Any],
) -> dict[str, Any]:
    widgets = [
        build_widget(field, current_values)
        for field in schema["fields"]
    ]

    settings = await cl.ChatSettings(
        widgets
    ).send()

    return dict(settings)


async def ask_text_field(
    field: dict[str, Any],
    *,
    step: int,
    total_steps: int,
) -> str:
    default = field["default"]

    content = (
        f"### Step {step} of {total_steps}\n\n"
        f"## {field['question']}\n\n"
        f"{field.get('instruction', '')}\n\n"
        f"If you are unsure, you can enter **{default}**."
    )

    while True:
        result = await cl.AskUserMessage(
            content=content,
            timeout=600,
        ).send()

        if result is None:
            await cl.Message(
                content=(
                    "There is no hurry. Select **Continue** "
                    "when you are ready."
                )
            ).send()
            continue

        value = str(result.get("output", "")).strip()

        if not value:
            value = str(default)

        max_length = field.get("max_length")

        if max_length and len(value) > max_length:
            await cl.Message(
                content=(
                    f"Please use a shorter name—no more than "
                    f"{max_length} characters."
                )
            ).send()
            continue

        return value


async def ask_choice_field(
    field: dict[str, Any],
    *,
    step: int,
    total_steps: int,
) -> Any:
    option_lines = []

    for option in field["options"]:
        line = f"**{option['label']}**"

        if option.get("description"):
            line += f" — {option['description']}"

        option_lines.append(line)

    content = (
        f"### Step {step} of {total_steps}\n\n"
        f"## {field['question']}\n\n"
        f"{field.get('instruction', '')}\n\n"
        + "\n\n".join(option_lines)
    )

    actions = [
        cl.Action(
            name=f"choose_{field['key']}",
            label=option["label"],
            payload={
                "field": field["key"],
                "value": option["value"],
            },
        )
        for option in field["options"]
    ]

    while True:
        result = await cl.AskActionMessage(
            content=content,
            actions=actions,
            timeout=600,
        ).send()

        if result is None:
            continue

        payload = result.get("payload", {})

        if "value" in payload:
            return payload["value"]


async def ask_persona_field(
    field: dict[str, Any],
    *,
    step: int,
    total_steps: int,
) -> Any:
    if field["field_type"] == "text":
        return await ask_text_field(
            field,
            step=step,
            total_steps=total_steps,
        )

    if field["field_type"] in {
        "choice",
        "boolean",
    }:
        return await ask_choice_field(
            field,
            step=step,
            total_steps=total_steps,
        )

    raise ValueError(
        f"Unsupported field type: {field['field_type']}"
    )


async def run_persona_onboarding(
    schema: dict[str, Any],
) -> dict[str, Any] | None:
    await cl.Message(
        content=(
            "# Welcome\n\n"
            f"{schema['introduction']}\n\n"
            "Choose the answers that feel right to you. "
            "There are no wrong answers."
        )
    ).send()

    fields = schema["fields"]
    values: dict[str, Any] = {}

    for index, field in enumerate(fields, start=1):
        values[field["key"]] = await ask_persona_field(
            field,
            step=index,
            total_steps=len(fields),
        )

    confirmed = await confirm_persona(
        fields=fields,
        values=values,
    )

    if not confirmed:
        return await run_persona_onboarding(schema)

    return values


def get_display_value(
    field: dict[str, Any],
    value: Any,
) -> str:
    if field["field_type"] == "text":
        return str(value)

    for option in field.get("options", []):
        if option["value"] == value:
            return option["label"]

    return str(value)


async def confirm_persona(
    *,
    fields: list[dict[str, Any]],
    values: dict[str, Any],
) -> bool:
    summary_lines = []

    for field in fields:
        display_value = get_display_value(
            field,
            values[field["key"]],
        )

        summary_lines.append(
            f"- **{field['question']}**  \n"
            f"  {display_value}"
        )

    response = await cl.AskActionMessage(
        content=(
            "# Your assistant is ready\n\n"
            + "\n\n".join(summary_lines)
            + "\n\nWould you like to save these choices?"
        ),
        actions=[
            cl.Action(
                name="save_persona",
                label="Save and start",
                payload={"decision": "save"},
            ),
            cl.Action(
                name="restart_persona",
                label="Change my choices",
                payload={"decision": "restart"},
            ),
        ],
        timeout=600,
    ).send()

    if response is None:
        return False

    return (
        response.get("payload", {}).get("decision")
        == "save"
    )


async def ask_schema_field(
    field: dict,
    *,
    step: int,
    total_steps: int,
):
    field_type = field["field_type"]

    if field_type == "text":
        return await ask_text_field(
            field,
            step=step,
            total_steps=total_steps,
        )

    if field_type in {
        "choice",
        "single_choice",
        "multiple_choice",
        "boolean",
    }:
        return await ask_choice_field(
            field,
            step=step,
            total_steps=total_steps,
        )

    raise ValueError(
        f"Unsupported onboarding field type: {field_type}"
    )


# Generic onboarding wizard used for both profile and persona configuration.
async def run_schema_wizard(
    schema: dict[str, Any],
) -> dict[str, Any] | None:
    title = schema.get("title", "Setup")
    introduction = schema.get(
        "introduction",
        "Please answer a few short questions.",
    )

    await cl.Message(
        content=(
            f"# {title}\n\n"
            f"{introduction}\n\n"
            "There are no wrong answers. "
            "You can change your choices later."
        )
    ).send()

    fields = schema["fields"]
    values: dict[str, Any] = {}

    for index, field in enumerate(fields, start=1):
        values[field["key"]] = await ask_schema_field(
            field,
            step=index,
            total_steps=len(fields),
        )

    confirmed = await confirm_schema_values(
        fields=fields,
        values=values,
    )

    if not confirmed:
        return await run_schema_wizard(schema)

    return values


def get_option_label(
    field: dict,
    value: Any,
) -> str:
    if field["field_type"] == "text":
        return str(value) if value else "Not provided"

    for option in field.get("options", []):
        if option["value"] == value:
            return option["label"]

    return str(value)


async def confirm_schema_values(
    *,
    fields: list[dict],
    values: dict[str, Any],
) -> bool:
    summary = []

    for field in fields:
        label = get_option_label(
            field,
            values[field["key"]],
        )

        summary.append(
            f"- **{field['question']}**  \n"
            f"  {label}"
        )

    result = await cl.AskActionMessage(
        content=(
            "# Please check your choices\n\n"
            + "\n\n".join(summary)
            + "\n\nWould you like to save these choices?"
        ),
        actions=[
            cl.Action(
                name="save_choices",
                label="Save and continue",
                payload={"decision": "save"},
            ),
            cl.Action(
                name="change_choices",
                label="Change my choices",
                payload={"decision": "restart"},
            ),
        ],
        timeout=600,
    ).send()

    if result is None:
        return False

    return (
        result.get("payload", {}).get("decision")
        == "save"
    )


async def create_image_element(
    *,
    image_url: str,
    name: str,
) -> cl.Image:
    async with httpx.AsyncClient(
        timeout=30.0,
        follow_redirects=True,
    ) as client:
        response = await client.get(image_url)
        response.raise_for_status()

    content_type = response.headers.get(
        "content-type",
        "",
    )

    if not content_type.startswith("image/"):
        raise ValueError(
            f"Expected an image, received {content_type}"
        )

    return cl.Image(
        name=name,
        content=response.content,
        display="inline",
    )


# Present the avatar catalog and let the user pick a visual identity.
async def choose_catalog_avatar(
    catalog_response: dict,
) -> str | None:
    await cl.Message(
        content=(
            "# Choose your assistant’s picture\n\n"
            f"{catalog_response['instruction']}"
        )
    ).send()

    for avatar in catalog_response["avatars"]:
        # 1. Send the image first using a standard Message
        avatar_image = await create_image_element(
            image_url=avatar["portrait_url"],
            name=avatar["label"],
        )
        
        await cl.Message(
            content=(
                f"## {avatar['label']}\n\n"
                f"{avatar['description']}"
            ),
            elements=[avatar_image],
        ).send()

        print(avatar["portrait_url"])

        # 2. Then prompt for the action right below it
        result = await cl.AskActionMessage(
            content="What would you like to do?",
            actions=[
                cl.Action(
                    name="choose_avatar",
                    label=f"Choose {avatar['label']}",
                    payload={
                        "decision": "choose",
                        "avatar_id": avatar["id"],
                    },
                ),
                cl.Action(
                    name="next_avatar",
                    label="Show another picture",
                    payload={
                        "decision": "next",
                    },
                ),
            ],
            timeout=600,
        ).send()

        if result is None:
            continue

        payload = result.get("payload", {})

        if payload.get("decision") == "choose":
            return payload["avatar_id"]

    no_avatar = await cl.AskActionMessage(
        content=(
            "Would you prefer to use your assistant "
            "without a picture?"
        ),
        actions=[
            cl.Action(
                name="restart_avatar_list",
                label="Show the pictures again",
                payload={"decision": "restart"},
            ),
            cl.Action(
                name="no_avatar",
                label="Use no picture",
                payload={"decision": "none"},
            ),
        ],
        timeout=600,
    ).send()

    if (
        no_avatar
        and no_avatar.get("payload", {}).get("decision")
        == "none"
    ):
        return None

    return await choose_catalog_avatar(catalog_response)


async def save_avatar_selection(
    catalog_avatar_id: str | None,
):
    if (
        catalog_avatar_id is not None
        and not isinstance(catalog_avatar_id, str)
    ):
        raise TypeError(
            "catalog_avatar_id must be a string or None; "
            f"received {type(catalog_avatar_id).__name__}: "
            f"{catalog_avatar_id!r}"
        )

    return await backend_put(
        "/users/me/avatar/selection",
        {
            "catalog_avatar_id": catalog_avatar_id,
        },
    )


# Start the app by checking whether onboarding is complete and then opening chat.
@cl.on_chat_start
async def on_chat_start():
    conversation_id = str(uuid.uuid4())

    cl.user_session.set(
        "conversation_id",
        conversation_id,
    )
    cl.user_session.set("chat_history", [])
    cl.user_session.set(
        "onboarding_completed",
        False,
    )

    try:
        # Fetch both schemas and existing records.
        profile_schema = await backend_get(
            "/user-profile/schema"
        )
        existing_profile = await backend_get(
            "/users/me/profile"
        )

        persona_schema = await backend_get(
            "/persona/schema"
        )
        existing_persona = await backend_get(
            "/users/me/persona"
        )

    except httpx.HTTPError as exc:
        print("Onboarding initialization error:", repr(exc))

        await cl.Message(
            content=(
                "We could not start the application. "
                "Please try again."
            )
        ).send()
        return

    # -----------------------------------------------
    # Step 1: collect the USER PROFILE first
    # -----------------------------------------------

    if (
        existing_profile is None
        or not existing_profile.get(
            "onboarding_completed",
            False,
        )
    ):
        profile_values = await run_schema_wizard(
            profile_schema
        )

        if profile_values is None:
            return

        try:
            existing_profile = await backend_put(
                "/users/me/profile",
                {
                    "values": profile_values,
                },
            )

        except httpx.HTTPStatusError as exc:
            print(
                "Profile save error:",
                exc.response.status_code,
                exc.response.text,
            )

            await cl.Message(
                content=(
                    "We could not save your information. "
                    "Please try again."
                )
            ).send()
            return

    cl.user_session.set(
        "user_profile",
        existing_profile,
    )

    # -----------------------------------------------
    # Step 2: customize the AGENT PERSONA
    # -----------------------------------------------

    if (
        existing_persona is None
        or not existing_persona.get(
            "onboarding_completed",
            False,
        )
    ):
        persona_values = await run_schema_wizard(
            persona_schema
        )

        if persona_values is None:
            return

        try:
            existing_persona = await backend_put(
                "/users/me/persona",
                {
                    "values": persona_values,
                },
            )

        except httpx.HTTPStatusError as exc:
            print(
                "Persona save error:",
                exc.response.status_code,
                exc.response.text,
            )

            await cl.Message(
                content=(
                    "We could not save your assistant choices. "
                    "Please try again."
                )
            ).send()
            return

    cl.user_session.set(
        "agent_persona",
        existing_persona,
    )

    # Both onboarding sections are now complete.
    cl.user_session.set(
        "onboarding_completed",
        True,
    )

    # Avatar
    catalog = await backend_get("/avatars/catalog")

    selected_avatar_id = await choose_catalog_avatar(
        catalog
    )

    saved_avatar = await save_avatar_selection(
        selected_avatar_id
    )

    cl.user_session.set("avatar", saved_avatar)

    selected_avatar = next(
        (
            avatar
            for avatar in catalog["avatars"]
            if avatar["id"] == selected_avatar_id
        ),
        None,
    )
    assistant_author = (
        selected_avatar["label"]
        if selected_avatar is not None
        else "Assistant"
    )
    cl.user_session.set(
        "assistant_author",
        assistant_author,
    )

    profile_values = existing_profile["values"]
    persona_values = existing_persona["values"]

    preferred_name = profile_values.get(
        "preferred_name",
        "",
    )
    assistant_name = persona_values.get(
        "display_name",
        "your assistant",
    )

    if preferred_name:
        greeting = (
            f"Welcome, {preferred_name}. "
            f"I’m {assistant_name}, your AI assistant."
        )
    else:
        greeting = (
            f"Welcome. I’m {assistant_name}, "
            "your AI assistant."
        )

    await cl.Message(
        content=(
            f"# {greeting}\n\n"
            "I can provide general wellness support, "
            "but I do not replace a doctor or caregiver.\n\n"
            "**What would you like to talk about?**"
        ),
        author=assistant_author,
    ).send()


@cl.on_settings_update
async def on_settings_update(
    settings: dict[str, Any],
):
    try:
        persona = await backend_put(
            "/users/me/persona",
            {
                "values": dict(settings),
            },
        )

    except httpx.HTTPStatusError:
        await cl.Message(
            content=(
                "I could not save those settings. "
                "Please check the values and try again."
            )
        ).send()
        return

    cl.user_session.set(
        "persona",
        persona,
    )
    cl.user_session.set(
        "onboarding_completed",
        True,
    )

    await cl.Message(
        content="Your assistant preferences have been updated."
    ).send()


@cl.on_message
async def on_message(message: cl.Message):
    onboarding_completed = cl.user_session.get(
        "onboarding_completed"
    )

    if not onboarding_completed:
        await cl.Message(
            content=(
                "Please complete assistant customization "
                "before starting the conversation."
            )
        ).send()
        return

    conversation_id = cl.user_session.get(
        "conversation_id"
    )
    recent_history = cl.user_session.get(
        "chat_history",
        [],
    )

    loading_message = cl.Message(
        content="",
        author=cl.user_session.get(
            "assistant_author",
            "Assistant",
        ),
    )
    await loading_message.send()

    try:
        async with httpx.AsyncClient(
            timeout=60.0
        ) as client:
            response = await client.post(
                f"{BACKEND_URL}/chat",
                headers=auth_headers(),
                json={
                    "conversation_id": conversation_id,
                    "message": message.content,
                    "recent_history": recent_history[-20:],
                },
            )

            print("Backend status:", response.status_code)
            print("Backend response:", response.text)

            response.raise_for_status()
            result = response.json()

    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 409:
            loading_message.content = (
                "Please complete assistant customization first."
            )
        else:
            loading_message.content = (
                "The assistant could not process the request."
            )

        await loading_message.update()
        return

    except httpx.RequestError:
        loading_message.content = (
            "I could not connect to the assistant backend."
        )
        await loading_message.update()
        return

    loading_message.content = result["message"]
    await loading_message.update()

    recent_history.extend([
        {
            "role": "user",
            "text": message.content,
        },
        {
            "role": "model",
            "text": result["message"],
        },
    ])
    cl.user_session.set(
        "chat_history",
        recent_history[-20:],
    )