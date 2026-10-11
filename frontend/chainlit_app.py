"""Chainlit frontend for the assistant onboarding and chat experience.

The app collects persona and profile choices, saves them through the backend API,
and then starts the conversational interface with the selected assistant identity.
"""

import asyncio
import os
import re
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
    """Return the HTTP headers used to identify the mock development user."""
    return {
        "X-User-ID": DEV_USER_ID,
    }


async def backend_get(path: str) -> Any:
    """Send a GET request to the backend API and return the JSON payload."""
    url = f"{BACKEND_URL}{path}"

    async with httpx.AsyncClient(
        timeout=30.0
    ) as client:
        response = await client.get(
            url,
            headers=auth_headers(),
        )

    if response.status_code >= 400:
        print("GET URL:", url)
        print("Backend status:", response.status_code)
        print("Backend response:", response.text)

    response.raise_for_status()
    return response.json()


async def backend_put(
    path: str,
    payload: dict[str, Any],
) -> Any:
    """Send a PUT request to the backend API and return the parsed JSON response."""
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


async def backend_post(
    path: str,
    payload: dict[str, Any],
) -> Any:
    """Send a POST request to the backend and return its JSON response."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{BACKEND_URL}{path}",
            headers=auth_headers(),
            json=payload,
        )
    response.raise_for_status()
    return response.json()


async def backend_patch(
    path: str,
    payload: dict[str, Any],
) -> Any:
    """Send a PATCH request to the backend and return its JSON response."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.patch(
            f"{BACKEND_URL}{path}",
            headers=auth_headers(),
            json=payload,
        )
    response.raise_for_status()
    return response.json()


async def backend_delete(path: str) -> Any:
    """Send a DELETE request to the backend and return its JSON response."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.delete(
            f"{BACKEND_URL}{path}",
            headers=auth_headers(),
        )
    response.raise_for_status()
    return response.json()


# Turn schema metadata into the appropriate Chainlit form widgets.
def build_widget(
    field: dict[str, Any],
    current_values: dict[str, Any],
):
    """Construct the matching Chainlit input widget for a schema field."""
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
    """Display the persona settings panel and return the selected values."""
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
    """Prompt the user for a text answer, enforcing the configured length limit."""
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
    """Prompt the user to choose among the options defined in the schema."""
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
    """Ask for a single persona field using the correct interactive prompt."""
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
    """Guide the user through the persona onboarding flow and return the saved values."""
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
    """Return a human-readable summary value for a field before confirmation."""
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
    """Ask the user to confirm the persona selections before saving them."""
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
    """Ask a single profile or persona field using the matching choice or text flow."""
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
    """Run a reusable onboarding wizard for either profile or persona setup."""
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
    """Return the label associated with a chosen option or fallback to the raw value."""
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
    """Ask the user to confirm all onboarding values before saving them."""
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
    """Fetch an image from the backend and return it as a Chainlit media element."""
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


async def show_activity_card(
    *,
    activity: dict[str, Any],
    conversation_id: str,
) -> None:
    elements = []
    for media in activity.get("media", []):
        if media.get("media_type") != "image":
            continue
        try:
            elements.append(
                await create_image_element(
                    image_url=(
                        f"{BACKEND_URL}{media['media_url']}"
                    ),
                    name=media.get("alt_text") or activity["title"],
                )
            )
        except Exception as exc:
            print("Activity demonstration could not be loaded:", repr(exc))

    instructions = "\n".join(
        f"{index}. {instruction}"
        for index, instruction in enumerate(
            activity.get("instructions", []),
            start=1,
        )
    )
    precautions = "\n".join(
        f"- {item}" for item in activity.get("precautions", [])
    )
    stop_conditions = "\n".join(
        f"- {item}" for item in activity.get("stop_conditions", [])
    )
    duration = activity.get("duration_text") or "Not specified"

    content = (
        f"## {activity['title']}\n\n"
        f"{activity['summary']}\n\n"
        f"**Suggested duration:** {duration}\n\n"
        f"### Instructions\n{instructions}\n\n"
        f"### Take care\n{precautions}\n\n"
        f"### Stop if\n{stop_conditions}"
    )
    await cl.Message(content=content, elements=elements).send()

    response = await cl.AskActionMessage(
        content="Would you like to try this activity?",
        actions=[
            cl.Action(
                name="try_activity",
                label="Try this",
                payload={"action": "accepted"},
            ),
            cl.Action(
                name="later_activity",
                label="Maybe later",
                payload={"action": "later"},
            ),
            cl.Action(
                name="decline_activity",
                label="Not for me",
                payload={"action": "declined"},
            ),
        ],
        timeout=600,
    ).send()

    payload = response.get("payload") or {} if response else {}
    action = payload.get("action")
    if action not in {"accepted", "later", "declined"}:
        return

    try:
        await backend_post(
            f"/users/me/activities/{activity['id']}/action",
            {
                "conversation_id": conversation_id,
                "action": action,
            },
        )
    except (httpx.HTTPError, ValueError) as exc:
        print("Activity response could not be recorded:", repr(exc))
        await cl.Message(
            content="I couldn’t record that choice just now."
        ).send()
        return

    messages = {
        "accepted": "Okay. You can stop at any time if something feels wrong.",
        "later": "Of course. We can leave it for another time.",
        "declined": "Understood. I won’t suggest this activity again for a while.",
    }
    await cl.Message(content=messages[action]).send()


# Present the avatar catalog and let the user pick a visual identity.
async def choose_catalog_avatar(
    catalog_response: dict,
) -> str | None:
    """Display the avatar catalog and let the user pick or skip a visual identity."""
    avatars = catalog_response["avatars"]
    index = 0

    while True:
        avatar = avatars[index]

        try:
            image = await create_image_element(
                image_url=avatar["portrait_url"],
                name=avatar["label"],
            )

            await cl.Message(
                content=(
                    f"## {avatar['label']}\n\n"
                    f"{avatar['description']}"
                ),
                elements=[image],
            ).send()

        except Exception as exc:
            print("Avatar image error:", exc)

            await cl.Message(
                content=(
                    f"## {avatar['label']}\n\n"
                    f"{avatar['description']}\n\n"
                    "The picture could not be displayed."
                )
            ).send()

        actions = [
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
                label="Next picture",
                payload={
                    "decision": "next",
                },
            ),
            cl.Action(
                name="previous_avatar",
                label="Previous picture",
                payload={
                    "decision": "previous",
                },
            ),
            cl.Action(
                name="no_avatar",
                label="Use no picture",
                payload={
                    "decision": "none",
                },
            ),
        ]

        result = await cl.AskActionMessage(
            content=(
                f"Picture {index + 1} of "
                f"{len(avatars)}\n\n"
                "Would you like to use this picture?"
            ),
            actions=actions,
            timeout=600,
        ).send()

        if result is None:
            continue

        payload = result.get("payload") or {}
        decision = payload.get("decision")

        if decision == "choose":
            avatar_id = payload.get("avatar_id")

            if not isinstance(avatar_id, str):
                await cl.Message(
                    content=(
                        "That picture could not be selected. "
                        "Please try again."
                    )
                ).send()
                continue

            return avatar_id

        if decision == "none":
            return None

        if decision == "next":
            index = (index + 1) % len(avatars)
            continue

        if decision == "previous":
            index = (index - 1) % len(avatars)
            continue


async def save_avatar_selection(
    catalog_avatar_id: str | None,
):
    """Persist the user's chosen avatar selection to the backend."""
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


def display_persona_value(
    field: dict,
    value,
) -> str:
    if field["field_type"] == "text":
        return str(value)

    for option in field.get("options", []):
        if option["value"] == value:
            return option["label"]

    return str(value)


def find_avatar(
    catalog: dict,
    avatar_id: str | None,
) -> dict | None:
    if avatar_id is None:
        return None

    return next(
        (
            avatar
            for avatar in catalog["avatars"]
            if avatar["id"] == avatar_id
        ),
        None,
    )


async def confirm_onboarding(
    *,
    persona_schema: dict,
    persona_values: dict,
    avatar_catalog: dict,
    avatar_id: str | None,
) -> str:
    summary_lines = []

    for field in persona_schema["fields"]:
        value = persona_values[field["key"]]
        display_value = display_persona_value(
            field,
            value,
        )

        summary_lines.append(
            f"- **{field['question']}**  \n"
            f"  {display_value}"
        )

    avatar = find_avatar(
        avatar_catalog,
        avatar_id,
    )

    avatar_label = (
        avatar["label"]
        if avatar
        else "No picture"
    )

    summary_lines.append(
        f"- **Assistant picture**  \n"
        f"  {avatar_label}"
    )

    result = await cl.AskActionMessage(
        content=(
            "# Please check your choices\n\n"
            + "\n\n".join(summary_lines)
            + "\n\nYou can change these choices later."
        ),
        actions=[
            cl.Action(
                name="save_onboarding",
                label="Save and start",
                payload={"decision": "save"},
            ),
            cl.Action(
                name="change_persona",
                label="Change how it speaks",
                payload={
                    "decision": "change_persona"
                },
            ),
            cl.Action(
                name="change_avatar",
                label="Change picture",
                payload={
                    "decision": "change_avatar"
                },
            ),
            cl.Action(
                name="restart_onboarding",
                label="Start again",
                payload={"decision": "restart"},
            ),
        ],
        timeout=600,
    ).send()

    if result is None:
        return "review"

    return (
        result.get("payload", {}).get(
            "decision",
            "review",
        )
    )


async def run_onboarding(
    *,
    status: dict,
    persona_schema: dict,
    avatar_catalog: dict,
) -> dict | None:
    existing_persona = status.get("persona")

    persona_values = (
        existing_persona.get("values", {})
        if existing_persona
        else {}
    )

    existing_avatar = status.get("avatar")
    avatar_id = None

    if (
        existing_avatar
        and existing_avatar.get("source") == "catalog"
    ):
        avatar_id = existing_avatar.get(
            "configuration",
            {},
        ).get("catalog_avatar_id")

    await cl.Message(
        content=(
            "# Welcome\n\n"
            "Before we begin, we will ask a few short "
            "questions about your assistant.\n\n"
            "**There are no wrong answers. "
            "You can change your choices later.**"
        )
    ).send()

    # Collect missing parts first.
    if existing_persona is None:
        persona_values = await collect_persona_values(
            persona_schema
        )

    if existing_avatar is None:
        avatar_id = await choose_catalog_avatar(
            avatar_catalog
        )

    while True:
        decision = await confirm_onboarding(
            persona_schema=persona_schema,
            persona_values=persona_values,
            avatar_catalog=avatar_catalog,
            avatar_id=avatar_id,
        )

        if decision == "save":
            try:
                saved = await backend_put(
                    "/users/me/onboarding",
                    {
                        "persona_values": persona_values,
                        "catalog_avatar_id": avatar_id,
                    },
                )

                return saved

            except httpx.HTTPStatusError as exc:
                print(
                    "Onboarding save failed:",
                    exc.response.status_code,
                    exc.response.text,
                )

                message = (
                    "We could not save your choices. "
                    "Your answers are still here; review them "
                    "and select **Save and start** to retry."
                )

                try:
                    detail = exc.response.json().get(
                        "detail",
                        {},
                    )
                except ValueError:
                    detail = {}

                if isinstance(detail, dict):
                    error_code = detail.get("code")

                    if error_code == "INVALID_AVATAR":
                        message = (
                            "That avatar is no longer available. "
                            "Your other choices are still here. "
                            "Select **Change picture**, choose another "
                            "avatar, then save again."
                        )
                    elif error_code == "INVALID_PERSONA":
                        errors = detail.get("errors", {})

                        if isinstance(errors, dict):
                            field_questions = {
                                field["key"]: field["question"]
                                for field in persona_schema["fields"]
                            }
                            error_lines = [
                                (
                                    f"- **{field_questions.get(key, key)}**: "
                                    f"{error}"
                                )
                                for key, error in errors.items()
                            ]

                            if error_lines:
                                message = (
                                    "Please correct these choices. "
                                    "Your answers are still here:\n\n"
                                    + "\n".join(error_lines)
                                    + "\n\nReview them and save again."
                                )

                await cl.Message(
                    content=message
                ).send()
                continue

            except httpx.RequestError as exc:
                print(
                    "Onboarding save connection failed:",
                    repr(exc),
                )

                await cl.Message(
                    content=(
                        "We could not reach the server to save your "
                        "choices. Your answers are still here. Check "
                        "the connection, then select **Save and start** "
                        "to retry."
                    )
                ).send()
                continue

        if decision == "change_persona":
            persona_values = await collect_persona_values(
                persona_schema,
                existing_values=persona_values,
            )
            continue

        if decision == "change_avatar":
            avatar_id = await choose_catalog_avatar(
                avatar_catalog
            )
            continue

        if decision == "restart":
            persona_values = await collect_persona_values(
                persona_schema
            )

            avatar_id = await choose_catalog_avatar(
                avatar_catalog
            )
            continue


# Start the app by checking whether onboarding is complete and then opening chat.
@cl.on_chat_start
async def on_chat_start():
    """Initialize the session, run onboarding if needed, and open the main chat experience."""
    conversation_id = str(uuid.uuid4())

    cl.user_session.set(
        "conversation_id",
        conversation_id,
    )
    cl.user_session.set(
        "chat_history",
        [],
    )

    cl.user_session.set(
        "onboarding_completed",
        False,
    )

    try:
        (
            status,
            persona_schema,
            avatar_catalog,
            profile_schema,
            profile,
        ) = await asyncio.gather(
            backend_get("/users/me/onboarding"),
            backend_get("/persona/schema"),
            backend_get("/avatars/catalog"),
            backend_get("/user-profile/schema"),
            backend_get("/users/me/profile"),
        )

    except httpx.HTTPError as exc:
        print("Startup error:", repr(exc))

        await cl.Message(
            content=(
                "# We could not start the application\n\n"
                "Please check your connection and try again."
            )
        ).send()
        return

    if not status["completed"]:
        saved = await run_onboarding(
            status=status,
            persona_schema=persona_schema,
            avatar_catalog=avatar_catalog,
        )

        if saved is None:
            await cl.Message(
                content=(
                    "Setup was not completed. "
                    "Please restart the application."
                )
            ).send()
            return

        status = saved

    if profile is None:
        profile_values = await run_schema_wizard(
            profile_schema
        )

        if profile_values is None:
            await cl.Message(
                content=(
                    "Profile setup was not completed. "
                    "Please restart the application."
                )
            ).send()
            return

        try:
            profile = await backend_put(
                "/users/me/profile",
                {"values": profile_values},
            )
        except httpx.HTTPError as exc:
            print("Profile save failed:", repr(exc))

            await cl.Message(
                content=(
                    "We could not save your profile. "
                    "Please restart the application and try again."
                )
            ).send()
            return

    cl.user_session.set(
        "persona",
        status["persona"],
    )

    cl.user_session.set(
        "avatar",
        status["avatar"],
    )

    avatar = status.get("avatar")
    selected_avatar = None

    if (
        avatar
        and avatar.get("source") == "catalog"
    ):
        avatar_id = avatar.get(
            "configuration",
            {},
        ).get("catalog_avatar_id")
        selected_avatar = find_avatar(
            avatar_catalog,
            avatar_id,
        )

    assistant_author = (
        selected_avatar["label"]
        if selected_avatar
        else None
    )
    cl.user_session.set(
        "assistant_author",
        assistant_author,
    )

    cl.user_session.set(
        "onboarding_completed",
        True,
    )

    display_name = status[
        "persona"
    ]["values"].get(
        "display_name",
        "Your assistant",
    )

    await cl.Message(
        author=assistant_author,
        content=(
            f"# Hello, I’m {display_name}\n\n"
            "I’m an AI assistant. I can provide general "
            "wellness support, but I do not replace a doctor "
            "or caregiver.\n\n"
            "**What would you like to talk about?**"
        ),
    ).send()


@cl.on_settings_update
async def on_settings_update(
    settings: dict[str, Any],
):
    """Persist user changes made through the settings panel and confirm the update."""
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
    """Handle a user chat message once onboarding has been completed."""
    if not cl.user_session.get(
        "onboarding_completed"
    ):
        await cl.Message(
            content=(
                "Please finish setting up your assistant "
                "before starting the conversation."
            )
        ).send()
        return

    normalized_message = message.content.strip().casefold()
    if normalized_message in {
        "what do you remember about me",
        "what do you remember about me?",
        "show my memories",
        "show what you remember",
    }:
        memory_data = await backend_get("/users/me/memories")
        memories = memory_data.get("memories", [])
        if not memories:
            content = (
                "I don’t have any saved memories."
                if memory_data.get("memory_enabled", True)
                else "Memory is turned off, and there are no saved memories."
            )
        else:
            lines = ["Things you asked me to remember:"]
            lines.extend(
                f"- {item['value']}"
                for item in memories
            )
            content = "\n".join(lines)
        await cl.Message(content=content).send()
        return

    if normalized_message in {
        "turn off memory",
        "disable memory",
        "stop remembering things",
    }:
        await backend_put(
            "/users/me/memory-settings",
            {"memory_enabled": False},
        )
        await cl.Message(
            content=(
                "Memory is turned off. I will not use or create "
                "long-term memories. Your saved memories remain available "
                "for you to review or delete."
            )
        ).send()
        return

    if normalized_message in {
        "turn on memory",
        "enable memory",
        "start remembering things",
    }:
        await backend_put(
            "/users/me/memory-settings",
            {"memory_enabled": True},
        )
        await cl.Message(
            content="Memory is turned on. I will ask before saving anything."
        ).send()
        return

    correction_prefixes = ("change memory ", "update memory ")
    if normalized_message.startswith(correction_prefixes):
        correction = normalized_message
        for prefix in correction_prefixes:
            if correction.startswith(prefix):
                correction = correction[len(prefix):]
                break
        if " to " in correction:
            old_text, new_value = correction.split(" to ", maxsplit=1)
            memory_data = await backend_get("/users/me/memories")
            matches = [
                item
                for item in memory_data.get("memories", [])
                if old_text.strip() in item["value"].casefold()
            ]
            if len(matches) == 1 and new_value.strip():
                await backend_patch(
                    f"/users/me/memories/{matches[0]['id']}",
                    {"value": new_value.strip()},
                )
                content = "I updated that memory."
            elif matches:
                content = (
                    "I found more than one matching memory. Please review "
                    "your saved memories and use a more specific description."
                )
            else:
                content = "I could not find a saved memory to change."
        else:
            content = (
                "Please use this format: “Change memory [saved detail] "
                "to [new detail]”."
            )
        await cl.Message(content=content).send()
        return

    if normalized_message in {
        "forget all my memories",
        "delete all my memories",
        "forget everything you remember about me",
    }:
        response = await cl.AskActionMessage(
            content="Would you like me to delete all your saved memories?",
            actions=[
                cl.Action(
                    name="confirm_delete_all_memories",
                    label="Yes, delete them",
                    payload={"confirm": True},
                ),
                cl.Action(
                    name="cancel_delete_all_memories",
                    label="Keep them",
                    payload={"confirm": False},
                ),
            ],
            timeout=600,
        ).send()
        payload = response.get("payload", {}) if response else {}
        if payload.get("confirm") is True:
            await backend_delete("/users/me/memories")
            content = "I deleted your saved memories."
        else:
            content = "I kept your saved memories."
        await cl.Message(content=content).send()
        return

    forget_prefixes = ("forget that ", "forget about ", "forget ")
    if normalized_message.startswith(forget_prefixes):
        requested = normalized_message
        for prefix in forget_prefixes:
            if requested.startswith(prefix):
                requested = requested[len(prefix):].strip(" .?!")
                break
        requested_terms = set(
            re.findall(r"[a-z0-9]+", requested)
        ) - {
            "about",
            "an",
            "and",
            "i",
            "my",
            "that",
            "the",
            "this",
            "to",
            "please",
            "like",
            "enjoy",
            "prefer",
            "what",
            "you",
            "remember",
            "saved",
            "memory",
            "memories",
            "forget",
            "said",
        }
        memory_data = await backend_get("/users/me/memories")
        matches = [
            item
            for item in memory_data.get("memories", [])
            if requested
            and (
                requested in item["value"].casefold()
                or (
                    requested_terms
                    and requested_terms.intersection(
                        set(
                            re.findall(
                                r"[a-z0-9]+",
                                item["value"].casefold(),
                            )
                        )
                    )
                )
            )
        ]
        if len(matches) == 1:
            selected = matches[0]
            response = await cl.AskActionMessage(
                content=f"Would you like me to forget: **{selected['value']}**?",
                actions=[
                    cl.Action(
                        name="confirm_forget_memory",
                        label="Yes, forget this",
                        payload={"confirm": True},
                    ),
                    cl.Action(
                        name="cancel_forget_memory",
                        label="Keep this memory",
                        payload={"confirm": False},
                    ),
                ],
                timeout=600,
            ).send()
            payload = response.get("payload", {}) if response else {}
            if payload.get("confirm") is True:
                await backend_delete(
                    f"/users/me/memories/{selected['id']}"
                )
                content = "I forgot that."
            else:
                content = "I kept that memory."
        elif matches:
            content = (
                "I found more than one possible memory. Please use "
                "“What do you remember about me?” to review them."
            )
        else:
            content = "I could not find a saved memory matching that."
        await cl.Message(content=content).send()
        return

    conversation_id = cl.user_session.get(
        "conversation_id"
    )
    recent_history = cl.user_session.get(
        "chat_history",
        [],
    )

    loading = cl.Message(
        content="",
        author=cl.user_session.get("assistant_author"),
    )
    await loading.send()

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
                    "recent_history": recent_history,
                },
            )

        if response.status_code >= 400:
            print(
                "Chat backend response:",
                response.status_code,
                response.text,
            )

        response.raise_for_status()
        result = response.json()

    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 409:
            loading.content = (
                "Please complete assistant setup first."
            )
        else:
            loading.content = (
                "The assistant could not process your message. "
                "Please try again."
            )

        await loading.update()
        return

    except httpx.RequestError:
        loading.content = (
            "The assistant could not be reached. "
            "Please check your connection and try again."
        )
        await loading.update()
        return

    loading.content = result["message"]
    await loading.update()

    activity = result.get("activity")
    if activity:
        await show_activity_card(
            activity=activity,
            conversation_id=conversation_id,
        )

    candidates = result.get("memory_candidates", [])
    if candidates:
        candidate = candidates[0]
        response = await cl.AskActionMessage(
            content=(
                "Would you like me to remember this for future "
                f"conversations?\n\n**{candidate['value']}**"
            ),
            actions=[
                cl.Action(
                    name="confirm_memory",
                    label="Yes, remember this",
                    payload={
                        "decision": "confirm",
                        "memory_id": candidate["id"],
                    },
                ),
                cl.Action(
                    name="reject_memory",
                    label="No, do not save it",
                    payload={
                        "decision": "reject",
                        "memory_id": candidate["id"],
                    },
                ),
            ],
            timeout=600,
        ).send()
        choice = response.get("payload", {}) if response else {}
        if (
            choice.get("memory_id") == candidate["id"]
            and choice.get("decision") in {"confirm", "reject"}
        ):
            await backend_post(
                f"/users/me/memories/{candidate['id']}/decision",
                {"decision": choice["decision"]},
            )
            confirmation = (
                "I’ll remember that. You can ask me to change or forget it later."
                if choice["decision"] == "confirm"
                else "I won’t save that."
            )
            await cl.Message(content=confirmation).send()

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


async def ask_text_field(
    field: dict,
    *,
    step: int,
    total_steps: int,
) -> str:
    default = str(field["default"])

    while True:
        result = await cl.AskUserMessage(
            content=(
                f"### Step {step} of {total_steps}\n\n"
                f"## {field['question']}\n\n"
                f"{field.get('instruction', '')}\n\n"
                f"If you are not sure, enter **{default}**."
            ),
            timeout=600,
        ).send()

        if result is None:
            await cl.Message(
                content=(
                    "Take your time. Please enter an answer "
                    "when you are ready."
                )
            ).send()
            continue

        value = str(
            result.get("output", "")
        ).strip()

        if not value:
            value = default

        maximum = field.get("max_length")

        if maximum and len(value) > maximum:
            await cl.Message(
                content=(
                    f"Please use no more than "
                    f"{maximum} characters."
                )
            ).send()
            continue

        return value


async def ask_choice_field(
    field: dict,
    *,
    step: int,
    total_steps: int,
):
    actions = [
        cl.Action(
            name=f"choose_{field['key']}",
            label=option["label"],
            payload={
                "value": option["value"],
            },
        )
        for option in field["options"]
    ]

    descriptions = "\n\n".join(
        (
            f"**{option['label']}**"
            + (
                f" — {option['description']}"
                if option.get("description")
                else ""
            )
        )
        for option in field["options"]
    )

    while True:
        result = await cl.AskActionMessage(
            content=(
                f"### Step {step} of {total_steps}\n\n"
                f"## {field['question']}\n\n"
                f"{field.get('instruction', '')}\n\n"
                f"{descriptions}"
            ),
            actions=actions,
            timeout=600,
        ).send()

        if result is None:
            continue

        payload = result.get("payload") or {}

        if "value" in payload:
            return payload["value"]


async def ask_persona_field(
    field: dict,
    *,
    step: int,
    total_steps: int,
):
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
        f"Unsupported field type: "
        f"{field['field_type']}"
    )


async def collect_persona_values(
    schema: dict,
    existing_values: dict | None = None,
) -> dict:
    fields = schema["fields"]
    values = dict(existing_values or {})

    for index, field in enumerate(fields, start=1):
        values[field["key"]] = (
            await ask_persona_field(
                field,
                step=index,
                total_steps=len(fields),
            )
        )

    return values