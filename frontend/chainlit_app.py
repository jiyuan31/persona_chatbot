"""Chainlit frontend for the assistant onboarding and chat experience.

The app collects persona and profile choices, saves them through the backend API,
and then starts the conversational interface with the selected assistant identity.
"""

import asyncio
import os
import re
import uuid
from typing import Any
from urllib.parse import quote

from dotenv import load_dotenv

load_dotenv()

import chainlit as cl
import httpx

try:
    from frontend.game_renderer import render_game_view
except ModuleNotFoundError as exc:
    if exc.name != "frontend":
        raise
    from game_renderer import render_game_view
from chainlit.input_widget import (
    Select,
    Slider,
    Switch,
    TextInput,
)

BACKEND_URL = os.getenv(
    "BACKEND_URL",
    "http://localhost:8000",
)


def auth_headers() -> dict[str, str]:
    """Return the bearer header for the current server-issued session."""
    token = cl.user_session.get("access_token")
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


async def ensure_application_session() -> dict[str, Any]:
    """Validate the Chainlit-held token or start a new guest identity."""
    token = cl.user_session.get("access_token")
    replaced_expired_session = False
    if token:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    f"{BACKEND_URL}/auth/me",
                    headers={"Authorization": f"Bearer {token}"},
                )
            if response.status_code == 200:
                session_data = response.json()
                cl.user_session.set(
                    "account_type",
                    session_data["user"]["account_type"],
                )
                cl.user_session.set("guest_session_replaced", False)
                return session_data
            if response.status_code != 401:
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 401:
                raise
        cl.user_session.set("access_token", None)
        replaced_expired_session = True

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(f"{BACKEND_URL}/auth/guest")
    response.raise_for_status()
    session_data = response.json()
    cl.user_session.set("access_token", session_data["access_token"])
    cl.user_session.set("account_type", session_data["user"]["account_type"])
    cl.user_session.set("guest_session_replaced", replaced_expired_session)
    return {"user": session_data["user"]}


async def handle_expired_authentication(response: httpx.Response) -> None:
    """Start a replacement guest session after 401 without replaying the request."""
    if response.status_code != 401 or not cl.user_session.get("access_token"):
        return
    cl.user_session.set("access_token", None)
    await ensure_application_session()
    cl.user_session.set("guest_session_replaced", False)
    await cl.Message(
        content="Your session expired and has been refreshed."
    ).send()


async def offer_optional_sign_in(
    *,
    authentication_config: dict[str, Any],
) -> None:
    if (
        not authentication_config.get("account_login_enabled")
        or cl.user_session.get("account_type") != "guest"
    ):
        return

    response = await cl.AskActionMessage(
        content=(
            "You can keep chatting as a guest. If you choose **Save guest "
            "data to an account**, your conversations and memories will be transferred; "
            "existing account persona, avatar, accessibility, and memory "
            "settings will be kept."
        ),
        actions=[
            cl.Action(
                name="continue_as_guest",
                label="Continue as guest",
                payload={"decision": "guest"},
            ),
            cl.Action(
                name="save_guest_data",
                label="Save guest data to an account",
                payload={"decision": "sign_in"},
            ),
        ],
        timeout=600,
    ).send()
    decision = response.get("payload", {}).get("decision") if response else None
    if decision == "sign_in":
        await begin_optional_login()


async def begin_optional_login() -> None:
    try:
        login_flow = await backend_post("/auth/login/start", {})
    except httpx.HTTPError:
        await cl.Message(
            content=(
                "Account sign-in could not be started. You can continue "
                "using the guest session."
            )
        ).send()
        return
    await cl.Message(
        content=(
            "Open this link to sign in securely:\n\n"
            f"[Sign in]({login_flow['authorization_url']})\n\n"
            "The guest data transfer happens only after sign-in succeeds."
        )
    ).send()
    task = asyncio.create_task(poll_login_flow(login_flow["flow_id"]))
    cl.user_session.set("auth_login_task", task)


async def poll_login_flow(flow_id: str) -> None:
    for _ in range(120):
        await asyncio.sleep(2)
        try:
            status = await backend_get(f"/auth/login/status/{flow_id}")
        except httpx.HTTPError:
            await cl.Message(
                content=(
                    "Sign-in could not be checked. Your guest session is "
                    "still available; you can try signing in again."
                )
            ).send()
            return

        if status["status"] == "completed":
            account_session = status.get("session")
            if account_session is None:
                await cl.Message(
                    content="Sign-in completed without a usable account session."
                ).send()
                return
            try:
                await backend_post(
                    "/auth/login/complete",
                    {
                        "flow_id": flow_id,
                        "merge_guest_data": True,
                    },
                    headers={
                        "Authorization": (
                            f"Bearer {account_session['access_token']}"
                        )
                    },
                )
            except httpx.HTTPError:
                await cl.Message(
                    content=(
                        "Sign-in succeeded, but guest data could not be "
                        "transferred. You can keep using this guest session "
                        "and try again."
                    )
                ).send()
                return
            cl.user_session.set("access_token", account_session["access_token"])
            cl.user_session.set("account_type", "account")
            await cl.Message(
                content="Your account is connected and guest data was saved."
            ).send()
            return

        if status["status"] in {"expired", "failed", "consumed"}:
            await cl.Message(
                content=(
                    "Sign-in did not complete. Your guest session is still "
                    "available, and you can try again later."
                )
            ).send()
            return

    await cl.Message(
        content=(
            "Sign-in took too long. Your guest session is still available; "
            "you can try again later."
        )
    ).send()


def normalize_game_command(content: str) -> str:
    normalized = content.casefold().lstrip("/")
    normalized = re.sub(r"[^\w\s]", " ", normalized)
    return " ".join(normalized.split())


async def backend_get(path: str) -> Any:
    """Send a GET request to the backend API and return the JSON payload."""
    async with httpx.AsyncClient(
        timeout=30.0
    ) as client:
        response = await client.get(
            f"{BACKEND_URL}{path}",
            headers=auth_headers(),
        )

    await handle_expired_authentication(response)
    response.raise_for_status()
    return response.json()


async def backend_put(
    path: str,
    payload: dict[str, Any],
) -> Any:
    """Send a PUT request to the backend API and return the parsed JSON response."""
    async with httpx.AsyncClient(
        timeout=30.0
    ) as client:
        response = await client.put(
            f"{BACKEND_URL}{path}",
            headers=auth_headers(),
            json=payload,
        )

    await handle_expired_authentication(response)
    response.raise_for_status()
    return response.json()


async def backend_post(
    path: str,
    payload: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
) -> Any:
    """Send a POST request to the backend and return its JSON response."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{BACKEND_URL}{path}",
            headers={**auth_headers(), **(headers or {})},
            json=payload,
        )
    await handle_expired_authentication(response)
    response.raise_for_status()
    return response.json()


async def ensure_backend_conversation() -> str:
    """Register the session's client-made conversation ID with the backend.

    The backend no longer creates conversations implicitly, so the first
    message (or game) in a conversation registers it. Registration is
    idempotent, so retrying after a failure is safe.
    """
    conversation_id = cl.user_session.get("conversation_id")
    if not cl.user_session.get("conversation_registered"):
        await backend_post("/conversations", {"id": conversation_id})
        cl.user_session.set("conversation_registered", True)
    return conversation_id


async def backend_upload_audio(
    *,
    audio: bytes,
    mime_type: str,
    language: str,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{BACKEND_URL}/speech/transcribe",
            headers=auth_headers(),
            data={"language": language},
            files={"audio": ("recording", audio, mime_type)},
        )
    await handle_expired_authentication(response)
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
    await handle_expired_authentication(response)
    response.raise_for_status()
    return response.json()


async def backend_delete(path: str) -> Any:
    """Send a DELETE request to the backend and return its JSON response."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.delete(
            f"{BACKEND_URL}{path}",
            headers=auth_headers(),
        )
    await handle_expired_authentication(response)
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


def build_accessibility_widgets(
    *,
    schema: dict[str, Any],
    values: dict[str, Any],
):
    widgets = []
    for field in schema["fields"]:
        key = field["key"]
        common = {
            "id": key,
            "label": field["question"],
            "description": field.get("instruction", ""),
        }
        if field["field_type"] == "boolean":
            widgets.append(
                Switch(**common, initial=bool(values.get(key, field["default"])))
            )
        else:
            options = field["options"]
            current_value = values.get(key, field["default"])
            labels = [option["label"] for option in options]
            selected_index = next(
                (
                    index
                    for index, option in enumerate(options)
                    if option["value"] == current_value
                ),
                0,
            )
            widgets.append(
                Select(
                    **common,
                    values=labels,
                    initial_index=selected_index,
                )
            )
    return widgets


async def show_accessibility_settings() -> None:
    schema, saved = await asyncio.gather(
        backend_get("/accessibility/schema"),
        backend_get("/users/me/accessibility"),
    )
    values = saved.get("values", schema["defaults"])
    cl.user_session.set("accessibility", values)
    await cl.ChatSettings(
        build_accessibility_widgets(schema=schema, values=values)
    ).send()
    await cl.Message(
        content=(
            "Accessibility preferences are separate from assistant style. "
            "Audio never plays automatically, and typed chat remains available."
        )
    ).send()


async def ask_text_field(
    field: dict[str, Any],
    *,
    step: int,
    total_steps: int,
    default_override: str | None = None,
) -> str:
    """Prompt the user for a text answer, enforcing the configured length limit."""
    default = (
        default_override
        if default_override is not None
        else str(field["default"])
    )

    # Optional text fields with no current value (such as location)
    # can be skipped instead of asking for a name.
    can_skip = not field.get("required") and not default

    content = (
        f"### Step {step} of {total_steps}\n\n"
        f"## {field['question']}\n\n"
        f"{field.get('instruction', '')}\n\n"
        + (
            "Type **skip** to leave this blank."
            if can_skip
            else f"The current name is **{default}**."
        )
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

        if can_skip and value.lower() == "skip":
            return ""

        if not value:
            await cl.Message(
                content=(
                    "Please type a short name, "
                    "or enter the current name."
                )
            ).send()
            continue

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


async def ask_multiple_choice_field(
    field: dict[str, Any],
    *,
    step: int,
    total_steps: int,
) -> list[Any]:
    """Let the user toggle any number of options before continuing."""
    selected_values: list[Any] = []
    maximum_selections = field.get("maximum_selections")

    while True:
        option_lines = []
        actions = []

        for option in field["options"]:
            selected = option["value"] in selected_values
            marker = "[x]" if selected else "[ ]"
            option_lines.append(
                f"- {marker} **{option['label']}**"
            )

            if (
                selected
                or maximum_selections is None
                or len(selected_values) < maximum_selections
            ):
                actions.append(
                    cl.Action(
                        name=f"toggle_{field['key']}_{option['value']}",
                        label=(
                            f"Remove {option['label']}"
                            if selected
                            else f"Choose {option['label']}"
                        ),
                        payload={
                            "field": field["key"],
                            "value": option["value"],
                            "decision": "toggle",
                        },
                    )
                )

        content = (
            f"### Step {step} of {total_steps}\n\n"
            f"## {field['question']}\n\n"
            f"{field.get('instruction', '')}\n\n"
            + "\n".join(option_lines)
        )
        actions.append(
            cl.Action(
                name=f"finish_{field['key']}",
                label="Continue",
                payload={"field": field["key"], "decision": "finish"},
            )
        )

        result = await cl.AskActionMessage(
            content=content,
            actions=actions,
            timeout=600,
        ).send()

        if result is None:
            continue

        payload = result.get("payload") or {}
        if payload.get("decision") == "finish":
            return selected_values

        if payload.get("decision") != "toggle":
            continue

        value = payload.get("value")
        if value in selected_values:
            selected_values.remove(value)
        elif (
            maximum_selections is None
            or len(selected_values) < maximum_selections
        ):
            selected_values.append(value)


async def ask_persona_field(
    field: dict[str, Any],
    *,
    current_value: Any,
    step: int,
    total_steps: int,
) -> Any:
    """Ask for a single persona field using the correct interactive prompt."""
    onboarding_mode = field.get(
        "onboarding_mode",
        "ask",
    )

    if onboarding_mode == "confirm_or_edit":
        return await ask_confirm_or_edit_field(
            field,
            proposed_value=current_value,
            step=step,
            total_steps=total_steps,
        )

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


async def ask_country_name(
    field: dict[str, Any],
    *,
    step: int,
    total_steps: int,
) -> str:
    """Ask for a country by name and return its code ("Malaysia" -> "my").

    The Next.js app shows a list; here the name is typed and checked against
    the same list, so a misspelling is asked again rather than saved.
    """
    names = {option["value"]: option["label"] for option in field.get("options", [])}
    while True:
        typed = await ask_text_field(
            {
                **field,
                "instruction": "Type the name of your country.",
                "default": "",
                "max_length": 60,
            },
            step=step,
            total_steps=total_steps,
        )
        if not typed:
            return ""
        code = country_code_for(typed) or next(
            (value for value, label in names.items() if label.casefold() == typed.casefold()),
            None,
        )
        if code in names:
            return code
        await cl.Message(
            content=(
                f"I could not find a country called **{typed}**. "
                "Please check the spelling, or type **skip**."
            )
        ).send()


async def save_profile_values(profile_values: dict[str, Any]) -> Any:
    """Save the profile, asking first when the country and city disagree."""
    try:
        return await backend_put("/users/me/profile", {"values": profile_values})
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 409:
            raise
        detail = exc.response.json().get("detail", {})
        if detail.get("code") != "PLACE_MISMATCH":
            raise
    response = await cl.AskActionMessage(
        content=f"**Is your country right?**\n\n{detail.get('message', '')}",
        actions=[
            cl.Action(name="keep_place", label="Keep my answers", payload={"decision": "keep"}),
            cl.Action(name="fix_place", label="Change my answers", payload={"decision": "fix"}),
        ],
        timeout=600,
    ).send()
    if response and response.get("payload", {}).get("decision") == "keep":
        return await backend_put(
            "/users/me/profile",
            {"values": profile_values, "confirm_place": True},
        )
    return None


async def ask_schema_field(
    field: dict,
    *,
    step: int,
    total_steps: int,
):
    """Ask a single profile or persona field using the matching choice or text flow."""
    field_type = field["field_type"]

    if field.get("long_list"):
        # Too many options for buttons (the country list): type the name.
        return await ask_country_name(field, step=step, total_steps=total_steps)

    if field_type == "text":
        return await ask_text_field(
            field,
            step=step,
            total_steps=total_steps,
        )

    if field_type == "multiple_choice":
        return await ask_multiple_choice_field(
            field,
            step=step,
            total_steps=total_steps,
        )

    if field_type in {
        "choice",
        "single_choice",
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


def schema_field_is_shown(
    field: dict[str, Any],
    values: dict[str, Any],
) -> bool:
    """Return whether a field applies, given the answers so far (its show_if rule)."""
    show_if = field.get("show_if")
    if not show_if:
        return True
    return values.get(show_if["field"]) in show_if["values"]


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
    step = 0

    for field in fields:
        if not schema_field_is_shown(field, values):
            continue
        step += 1
        values[field["key"]] = await ask_schema_field(
            field,
            step=step,
            total_steps=len(fields),
        )

    confirmed = await confirm_schema_values(
        fields=[
            field
            for field in fields
            if field["key"] in values
        ],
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

    if field["field_type"] == "multiple_choice":
        selected_values = set(value)
        labels = [
            option["label"]
            for option in field.get("options", [])
            if option["value"] in selected_values
        ]
        return ", ".join(labels) if labels else "Not provided"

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


async def create_avatar_image(
    avatar: dict,
) -> cl.Image:
    async with httpx.AsyncClient(
        timeout=30.0,
        follow_redirects=True,
    ) as client:
        response = await client.get(
            avatar["portrait_url"]
        )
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
        name=avatar["label"],
        content=response.content,
        display="inline",
        # size="large",
    )


async def show_avatar_pair(
    avatars: list[dict],
):
    if len(avatars) != 2:
        raise ValueError(
            "show_avatar_pair expects exactly two avatars."
        )

    images = []
    unavailable_labels = []
    for avatar in avatars:
        try:
            images.append(
                await create_avatar_image(avatar)
            )
        except (httpx.HTTPError, ValueError) as exc:
            print(
                f"Avatar image for {avatar['id']} could not be loaded:",
                repr(exc),
            )
            unavailable_labels.append(avatar["label"])

    presentation_labels = {
        "female": "Female-presenting",
        "male": "Male-presenting",
    }
    descriptions = "\n\n".join(
        (
            f"**{presentation_labels[avatar['presentation']]} — "
            f"{avatar['label']}**\n\n"
            f"{avatar['description']}"
        )
        for avatar in avatars
    )
    unavailable_message = (
        "\n\nPicture unavailable for: "
        + ", ".join(unavailable_labels)
        + ". You can still select it by name."
        if unavailable_labels
        else ""
    )

    await cl.Message(
        content=(
            "# Choose your assistant’s picture\n\n"
            "Select the picture you feel most comfortable with. "
            "This choice does not determine the assistant’s personality "
            "or speaking style.\n\n"
            f"{descriptions}{unavailable_message}"
        ),
        elements=images,
    ).send()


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
    """Display paired avatars and let the user pick or skip a visual identity."""
    pairs = catalog_response.get("pairs", [])
    if not pairs:
        raise ValueError(
            "The avatar catalog does not contain any configured pairs."
        )

    index = 0

    while True:
        pair = pairs[index]
        avatars = pair["avatars"]
        await show_avatar_pair(avatars)

        actions = [
            cl.Action(
                name=f"choose_avatar_{avatar['id']}",
                label=f"Choose {avatar['label']}",
                payload={
                    "decision": "choose",
                    "avatar_id": avatar["id"],
                },
            )
            for avatar in avatars
        ]
        actions.extend([
            cl.Action(
                name="next_avatar_pair",
                label="Show another pair",
                payload={"decision": "next"},
            ),
            cl.Action(
                name="previous_avatar_pair",
                label="Previous pair",
                payload={"decision": "previous"},
            ),
            cl.Action(
                name="no_avatar",
                label="Use no picture",
                payload={"decision": "none"},
            ),
        ])

        result = await cl.AskActionMessage(
            content=(
                f"Pair {index + 1} of {len(pairs)}\n\n"
                "Choose either picture, browse another pair, or continue "
                "without a picture."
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
            index = (index + 1) % len(pairs)
            continue

        if decision == "previous":
            index = (index - 1) % len(pairs)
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
    existing_avatar = status.get("avatar")

    existing_persona_values = (
        existing_persona.get("values", {})
        if existing_persona
        else {}
    )

    selected_avatar = None

    if (
        existing_avatar
        and existing_avatar.get("source") == "catalog"
    ):
        existing_avatar_id = existing_avatar.get(
            "configuration",
            {},
        ).get("catalog_avatar_id")

        selected_avatar = find_avatar(
            avatar_catalog,
            existing_avatar_id,
        )

    await cl.Message(
        content=(
            "# Welcome\n\n"
            "Before we begin, let's set up your assistant."
            "We will ask a few short "
            "questions about your assistant.\n\n"
            "**There are no wrong answers. "
            "You can change your choices later.**"
        )
    ).send()

    # Collect missing parts first.
    if existing_avatar is None:
        avatar_id = await choose_catalog_avatar(
            avatar_catalog
        )
        selected_avatar = find_avatar(
            avatar_catalog,
            avatar_id,
        )

    initial_persona_values = (
        build_persona_initial_values(
            persona_schema=persona_schema,
            selected_avatar=selected_avatar,
            existing_values=existing_persona_values,
        )
    )

    if existing_persona is None:
        persona_values = await collect_persona_values(
            schema=persona_schema,
            existing_values=(
                initial_persona_values
            ),
        )
    else:
        persona_values = existing_persona_values

    while True:
        avatar_id = (
            selected_avatar["id"]
            if selected_avatar
            else None
        )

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

        if decision == "change_avatar":
            selected_avatar = find_avatar(
                avatar_catalog,
                await choose_catalog_avatar(avatar_catalog),
            )
            continue

        if decision == "change_persona":
            persona_values = await collect_persona_values(
                persona_schema,
                existing_values=persona_values,
            )
            continue

        if decision == "restart":
            selected_avatar = find_avatar(
                avatar_catalog,
                await choose_catalog_avatar(avatar_catalog),
            )

            initial_persona_values = (
                build_persona_initial_values(
                    persona_schema=persona_schema,
                    selected_avatar=selected_avatar,
                )
            )

            persona_values = (
                await collect_persona_values(
                    schema=persona_schema,
                    existing_values=(
                        initial_persona_values
                    ),
                )
            )


async def initialize_chat_session() -> dict[str, Any]:
    """Wait briefly for a backend that is still starting after a restart."""
    for attempt in range(4):
        try:
            await ensure_application_session()
            return await backend_get("/auth/config")
        except httpx.HTTPError as exc:
            retryable_status = (
                isinstance(exc, httpx.HTTPStatusError)
                and exc.response.status_code >= 500
            )
            if attempt == 3 or not (
                isinstance(exc, httpx.TransportError) or retryable_status
            ):
                raise
            await asyncio.sleep(2**attempt)


# Start the app by checking whether onboarding is complete and then opening chat.
@cl.on_chat_start
async def on_chat_start():
    """Initialize the session, run onboarding if needed, and open the main chat experience."""
    conversation_id = str(uuid.uuid4())

    try:
        await initialize_chat_session()
    except (httpx.HTTPError, RuntimeError) as exc:
        print("Authentication startup error:", repr(exc))
        await cl.Message(
            content=(
                "We could not create or validate your session. "
                "Please check your connection and try again."
            )
        ).send()
        return

    cl.user_session.set(
        "conversation_id",
        conversation_id,
    )
    cl.user_session.set("conversation_registered", False)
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
            accessibility_schema,
            accessibility,
        ) = await asyncio.gather(
            backend_get("/users/me/onboarding"),
            backend_get("/persona/schema"),
            backend_get("/avatars/catalog"),
            backend_get("/user-profile/schema"),
            backend_get("/users/me/profile"),
            backend_get("/accessibility/schema"),
            backend_get("/users/me/accessibility"),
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

    if accessibility.get("id") is None:
        accessibility = {
            "id": None,
            "version": 1,
            "values": accessibility_schema["defaults"],
        }
        try:
            accessibility = await backend_put(
                "/users/me/accessibility",
                {"values": accessibility_schema["defaults"]},
            )
        except httpx.HTTPError as exc:
            print("Accessibility defaults could not be saved:", repr(exc))
            await cl.Message(
                content=(
                    "I could not save the recommended accessibility "
                    "settings. Text chat is still available."
                )
            ).send()

    # If the user has not completed profile setup, run the profile wizard first.
    while profile is None:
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
            # None when the user chose to change a country and city that
            # disagree: the questions are asked again.
            profile = await save_profile_values(profile_values)
        except httpx.HTTPError as exc:
            print("Profile save failed:", repr(exc))

            await cl.Message(
                content=(
                    "We could not save your profile. "
                    "Please restart the application and try again."
                )
            ).send()
            return

    # If the user has not completed onboarding, run the onboarding process.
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

    cl.user_session.set(
        "persona",
        status["persona"],
    )
    cl.user_session.set(
        "accessibility",
        accessibility["values"],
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
        actions=[
            cl.Action(
                name="show_conversation_history",
                label="Conversation history",
                payload={"offset": 0},
            ),
            cl.Action(
                name="start_new_conversation",
                label="New conversation",
                payload={},
            ),
        ],
    ).send()


@cl.action_callback("show_conversation_history")
async def show_conversation_history(action: cl.Action) -> None:
    offset = action.payload.get("offset", 0)
    if (
        not isinstance(offset, int)
        or isinstance(offset, bool)
        or offset < 0
    ):
        await cl.Message(
            content="I couldn’t load that page of conversation history."
        ).send()
        return

    try:
        result = await backend_get(f"/conversations?offset={offset}")
        conversations = result["conversations"]
        if not isinstance(conversations, list):
            raise ValueError("Conversation history response must be a list.")
        next_offset = result.get("next_offset")
        if next_offset is not None and (
            not isinstance(next_offset, int)
            or isinstance(next_offset, bool)
            or next_offset <= offset
        ):
            raise ValueError("Conversation history next offset is invalid.")
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        print("Conversation history could not be loaded:", repr(exc))
        await cl.Message(
            content="I couldn’t load your conversation history just now."
        ).send()
        return

    if not conversations and offset == 0:
        await cl.Message(
            content="You don’t have any saved conversations yet."
        ).send()
        return

    if not conversations:
        await cl.Message(
            content="There are no older conversations on this page.",
            actions=[
                cl.Action(
                    name="show_conversation_history",
                    label="Back to recent conversations",
                    payload={"offset": 0},
                )
            ],
        ).send()
        return

    try:
        actions = []
        for conversation in conversations:
            if not isinstance(conversation, dict):
                raise ValueError(
                    "Conversation history entries must be objects."
                )
            conversation_id = conversation.get("id")
            if not isinstance(conversation_id, str):
                raise ValueError(
                    "Conversation history entry is missing its ID."
                )
            title = conversation.get("title") or conversation.get("preview")
            if not isinstance(title, str) or not title.strip():
                title = f"Conversation {conversation_id[:8]}"
            label = " ".join(title.split())
            if len(label) > 55:
                label = f"{label[:52].rstrip()}..."
            actions.append(
                cl.Action(
                    name="open_saved_conversation",
                    label=label,
                    payload={"conversation_id": conversation_id},
                )
            )
        actions.append(
            cl.Action(
                name="start_new_conversation",
                label="New conversation",
                payload={},
            )
        )
        if offset:
            actions.append(
                cl.Action(
                    name="show_conversation_history",
                    label="Recent conversations",
                    payload={"offset": 0},
                )
            )
        if next_offset is not None:
            actions.append(
                cl.Action(
                    name="show_conversation_history",
                    label="Show older conversations",
                    payload={"offset": next_offset},
                )
            )
    except (TypeError, ValueError) as exc:
        print("Conversation history response was invalid:", repr(exc))
        await cl.Message(
            content="I couldn’t display your conversation history."
        ).send()
        return
    await cl.Message(
        content=f"Choose a conversation to continue (page {offset // 10 + 1}):",
        actions=actions,
    ).send()


@cl.action_callback("open_saved_conversation")
async def open_saved_conversation(action: cl.Action) -> None:
    conversation_id = action.payload.get("conversation_id")
    if not isinstance(conversation_id, str) or not conversation_id:
        await cl.Message(
            content="I couldn’t open that conversation. Please choose it again."
        ).send()
        return

    try:
        conversation = await backend_get(
            f"/conversations/{quote(conversation_id, safe='')}"
        )
        if not isinstance(conversation, dict):
            raise ValueError("Conversation detail must be an object.")
        messages = conversation["messages"]
        if not isinstance(messages, list):
            raise ValueError("Conversation transcript must be a list.")
        transcript = []
        recent_history = []
        for message in messages:
            if not isinstance(message, dict):
                raise ValueError(
                    "Conversation transcript entries must be objects."
                )
            role = message.get("role")
            content = message.get("content")
            if role == "system":
                continue
            if role not in {"user", "assistant"} or not isinstance(
                content, str
            ):
                raise ValueError(
                    "Conversation transcript entry was malformed."
                )
            speaker = "You" if role == "user" else "Assistant"
            transcript.append(f"**{speaker}**\n\n{content}")
            recent_history.append(
                {
                    "role": "user" if role == "user" else "model",
                    "text": content,
                }
            )
        title = conversation.get("title")
        if not isinstance(title, str) or not title.strip():
            title = "Saved conversation"
        has_older_messages = conversation.get("has_older_messages") is True
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        print("Conversation could not be opened:", repr(exc))
        await cl.Message(
            content="I couldn’t open that conversation just now."
        ).send()
        return

    cl.user_session.set("conversation_id", conversation_id)
    cl.user_session.set("conversation_registered", True)
    cl.user_session.set("conversation_title", title)
    cl.user_session.set("chat_history", recent_history[-20:])
    cl.user_session.set("active_game_session_id", None)

    content = (
        f"## Continuing: {title}\n\n"
        "New replies will be saved to this conversation. Earlier messages "
        "already shown in this chat remain visible.\n\n"
        + ("\n\n---\n\n".join(transcript) if transcript else "_No messages yet._")
    )
    if has_older_messages:
        content = (
            "Showing the latest saved messages.\n\n" + content
        )
    await cl.Message(
        author=cl.user_session.get("assistant_author"),
        content=content,
        actions=[
            cl.Action(
                name="show_conversation_history",
                label="Conversation history",
                payload={},
            ),
            cl.Action(
                name="start_new_conversation",
                label="New conversation",
                payload={},
            ),
        ],
    ).send()


@cl.action_callback("start_new_conversation")
async def start_new_conversation() -> None:
    conversation_id = str(uuid.uuid4())
    cl.user_session.set("conversation_id", conversation_id)
    cl.user_session.set("conversation_registered", False)
    cl.user_session.set("conversation_title", None)
    cl.user_session.set("chat_history", [])
    cl.user_session.set("active_game_session_id", None)
    await cl.Message(
        content=(
            "Started a new conversation. Earlier messages remain visible in "
            "this Chainlit chat, but future replies will be saved separately."
        ),
        actions=[
            cl.Action(
                name="show_conversation_history",
                label="Conversation history",
                payload={},
            ),
        ],
    ).send()


@cl.on_settings_update
async def on_settings_update(
    settings: dict[str, Any],
):
    """Persist user changes made through the settings panel and confirm the update."""
    if "font_size" in settings:
        try:
            schema = await backend_get("/accessibility/schema")
            values = {}
            for field in schema["fields"]:
                key = field["key"]
                selected = settings.get(key, field["default"])
                if field["field_type"] == "choice":
                    selected = next(
                        (
                            option["value"]
                            for option in field["options"]
                            if option["label"] == selected
                            or option["value"] == selected
                        ),
                        field["default"],
                    )
                values[key] = selected
            saved = await backend_put(
                "/users/me/accessibility",
                {"values": values},
            )
        except httpx.HTTPError:
            await cl.Message(
                content="I could not save accessibility preferences. Please try again."
            ).send()
            return
        cl.user_session.set("accessibility", saved["values"])
        await cl.Message(
            content="Your accessibility preferences have been updated."
        ).send()
        return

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
    normalized_game_command = normalize_game_command(message.content)
    if normalized_game_command in {"games", "play a game", "play games"}:
        await show_game_menu()
        return
    if normalized_message in {
        "accessibility",
        "accessibility settings",
        "text and voice settings",
    }:
        await show_accessibility_settings()
        return
    if normalized_message in {"resume game", "continue game"}:
        session_id = cl.user_session.get("active_game_session_id")
        if not session_id:
            await cl.Message(
                content="There isn’t a paused game to resume."
            ).send()
            return
        await run_game_session(session_id=session_id)
        return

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
        content="Thinking + 0s",
        author=cl.user_session.get("assistant_author"),
    )
    await loading.send()

    async def update_thinking_status() -> None:
        loop = asyncio.get_running_loop()
        started_at = loop.time()
        while True:
            await asyncio.sleep(1)
            elapsed_seconds = int(loop.time() - started_at)
            loading.content = f"Thinking + {elapsed_seconds}s"
            await loading.update()

    thinking_task = asyncio.create_task(update_thinking_status())
    result: dict[str, Any] | None = None

    try:
        await ensure_backend_conversation()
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

        await handle_expired_authentication(response)
        response.raise_for_status()
        result = response.json()

    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 409:
            final_content = (
                "Please complete assistant setup first."
            )
        else:
            final_content = (
                "The assistant could not process your message. "
                "Please try again."
            )

    except httpx.RequestError:
        final_content = (
            "The assistant could not be reached. "
            "Please check your connection and try again."
        )
    else:
        final_content = result["message"]
    finally:
        thinking_task.cancel()
        await asyncio.wait({thinking_task})
        if not thinking_task.cancelled():
            thinking_task.result()

    loading.content = final_content
    await loading.update()
    if result is None:
        return

    activity = result.get("activity")
    if activity:
        if not isinstance(conversation_id, str):
            await cl.Message(
                content="I couldn’t attach this activity to a conversation."
            ).send()
            return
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


MAX_VOICE_BUFFER_BYTES = 10 * 1024 * 1024
try:  # The country list lives in the backend (backend/user_profile/places.py).
    from backend.user_profile.places import country_code_for
except ModuleNotFoundError:  # pragma: no cover - backend not on sys.path
    def country_code_for(text: Any) -> str | None:
        return None

try:  # The rule now lives in the backend (backend/speech/policy.py).
    from backend.speech.policy import (
        TRANSCRIPT_CONFIRMATION_TERMS,
        voice_transcript_requires_confirmation,
    )
except ModuleNotFoundError:  # pragma: no cover - backend not on sys.path
    TRANSCRIPT_CONFIRMATION_TERMS = ()

    def voice_transcript_requires_confirmation(
        *,
        text: str,
        preferences: dict[str, Any],
    ) -> bool:
        # Fail safe: always ask the user to confirm.
        return True


@cl.on_audio_start
async def on_audio_start():
    preferences = cl.user_session.get("accessibility") or {}
    if not preferences.get("voice_input_enabled", True):
        await cl.Message(
            content="Voice input is turned off. You can type your message instead."
        ).send()
        return False
    cl.user_session.set("voice_audio_buffer", bytearray())
    cl.user_session.set("voice_audio_mime", "audio/webm")
    cl.user_session.set("voice_audio_overflow", False)
    await cl.Message(
        content="Recording started. Speak now, then stop the recording when you’re finished."
    ).send()
    return True


@cl.on_audio_chunk
async def on_audio_chunk(chunk):
    if chunk.isStart or cl.user_session.get("voice_audio_buffer") is None:
        cl.user_session.set("voice_audio_buffer", bytearray())
        cl.user_session.set("voice_audio_mime", chunk.mimeType)
        cl.user_session.set("voice_audio_overflow", False)
    buffer = cl.user_session.get("voice_audio_buffer")
    if buffer is None:
        return
    if len(buffer) + len(chunk.data) > MAX_VOICE_BUFFER_BYTES:
        cl.user_session.set("voice_audio_overflow", True)
        return
    buffer.extend(chunk.data)


@cl.on_audio_end
async def on_audio_end():
    audio = bytes(cl.user_session.get("voice_audio_buffer") or b"")
    mime_type = cl.user_session.get("voice_audio_mime") or "audio/webm"
    overflow = cl.user_session.get("voice_audio_overflow", False)
    cl.user_session.set("voice_audio_buffer", None)
    cl.user_session.set("voice_audio_mime", None)
    cl.user_session.set("voice_audio_overflow", False)

    if overflow:
        await cl.Message(
            content="That recording was too large. Please record a shorter message or type instead."
        ).send()
        return
    if not audio:
        await cl.Message(
            content="I couldn’t hear a message. Please try again or type instead."
        ).send()
        return

    preferences = cl.user_session.get("accessibility") or {}
    try:
        transcript = await backend_upload_audio(
            audio=audio,
            mime_type=mime_type,
            language=preferences.get("language", "en-SG"),
        )
        audio = b""
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.json().get("detail")
        except ValueError:
            detail = None
        await cl.Message(
            content=(
                detail
                or "The recording could not be transcribed. Please try again or type instead."
            )
        ).send()
        return
    except httpx.RequestError:
        await cl.Message(
            content="The recording could not be sent. Text chat is still available."
        ).send()
        return

    text = str(transcript.get("text", "")).strip()
    if not text:
        await cl.Message(
            content="I couldn’t hear a message. Please record again or type instead."
        ).send()
        return

    await cl.Message(content=f"**Transcript:** {text}").send()
    requires_confirmation = voice_transcript_requires_confirmation(
        text=text,
        preferences=preferences,
    )
    if not requires_confirmation:
        await on_message(cl.Message(content=text))
        return

    result = await cl.AskActionMessage(
        content="Is this transcript correct?",
        actions=[
            cl.Action(
                name="confirm_voice_transcript",
                label="Yes, send this",
                payload={"decision": "send"},
            ),
            cl.Action(
                name="edit_voice_transcript",
                label="Change the words",
                payload={"decision": "edit"},
            ),
            cl.Action(
                name="retry_voice_recording",
                label="Record again",
                payload={"decision": "retry"},
            ),
            cl.Action(
                name="cancel_voice_transcript",
                label="Cancel",
                payload={"decision": "cancel"},
            ),
        ],
        timeout=600,
    ).send()
    decision = (result.get("payload") or {}).get("decision") if result else None
    if decision == "send":
        await on_message(cl.Message(content=text))
    elif decision == "edit":
        edited = await cl.AskUserMessage(
            content="Type the message exactly as you want it sent.",
            timeout=600,
        ).send()
        corrected_text = str((edited or {}).get("output", "")).strip()
        if corrected_text:
            await on_message(cl.Message(content=corrected_text))
    elif decision == "retry":
        await cl.Message(
            content="Press the microphone control when you’re ready to record again."
        ).send()


async def show_game_menu() -> None:
    try:
        payload = await backend_get("/games")
    except (httpx.HTTPError, ValueError) as exc:
        print("Game catalog could not be loaded:", repr(exc))
        await cl.Message(
            content="Games are unavailable right now. Please try again later."
        ).send()
        return

    games = payload.get("games", [])
    actions = [
        cl.Action(
            name="start_registered_game",
            label=game["title"],
            payload={"game_id": game["id"]},
        )
        for game in games
        if game.get("enabled")
    ]
    if not actions:
        await cl.Message(content="There are no games available right now.").send()
        return
    actions.append(
        cl.Action(
            name="close_game_menu",
            label="Return to chat",
            payload={"game_id": None},
        )
    )
    selected = await cl.AskActionMessage(
        content="# Choose a game",
        actions=actions,
        timeout=600,
    ).send()
    game_id = (selected.get("payload") or {}).get("game_id") if selected else None
    if not isinstance(game_id, str):
        return

    try:
        conversation_id = await ensure_backend_conversation()
        started = await backend_post(
            f"/games/{game_id}/sessions",
            {
                "conversation_id": conversation_id,
                "preferences": {},
            },
        )
    except (httpx.HTTPError, ValueError) as exc:
        print("Game could not be started:", repr(exc))
        await cl.Message(
            content="I couldn’t start that game just now. Please try again."
        ).send()
        return

    session_id = started["session_id"]
    cl.user_session.set("active_game_session_id", session_id)
    await run_game_session(
        session_id=session_id,
        response=started,
    )


async def run_game_session(
    *,
    session_id: str,
    response: dict[str, Any] | None = None,
) -> None:
    if response is None:
        try:
            response = await backend_get(f"/game-sessions/{session_id}")
        except (httpx.HTTPError, ValueError) as exc:
            print("Game session could not be resumed:", repr(exc))
            await cl.Message(
                content="I couldn’t reopen that game session."
            ).send()
            cl.user_session.set("active_game_session_id", None)
            return

            assert response is not None
    current = response
    while True:
        action = await render_game_view(
            current["view"],
            status=current["status"],
        )
        if action is None:
            return

        try:
            current = await backend_post(
                f"/game-sessions/{session_id}/actions",
                {"action": action},
            )
        except (httpx.HTTPError, ValueError) as exc:
            print("Game action failed:", repr(exc))
            await cl.Message(
                content="I couldn’t update the game just now."
            ).send()
            return

        if current.get("safety_message"):
            await cl.Message(content=current["safety_message"]).send()
        if current["status"] in {"completed", "cancelled"}:
            await render_game_view(
                current["view"],
                status=current["status"],
            )
            cl.user_session.set("active_game_session_id", None)
            return


async def collect_persona_values(
    schema: dict,
    existing_values: dict | None = None,
) -> dict:
    fields = schema["fields"]
    values = dict(existing_values or {})

    for index, field in enumerate(fields, start=1):
        current_value = values.get(
            field["key"],
            field["default"],
        )
        values[field["key"]] = (
            await ask_persona_field(
                field,
                current_value=current_value,
                step=index,
                total_steps=len(fields),
            )
        )

    return values


def build_persona_initial_values(
    *,
    persona_schema: dict[str, Any],
    selected_avatar: dict[str, Any] | None,
    existing_values: dict[str, Any] | None = None,
) -> dict[str, Any]:
    values = dict(
        persona_schema.get("defaults", {})
    )

    if selected_avatar is not None:
        values.update(
            selected_avatar.get(
                "persona_defaults",
                {},
            )
        )

    # Existing user values should take priority over avatar defaults.
    if existing_values:
        values.update(existing_values)

    return values


async def ask_confirm_or_edit_field(
    field: dict[str, Any],
    *,
    proposed_value: Any,
    step: int,
    total_steps: int,
) -> Any:
    template = field.get(
        "confirmation_template"
    ) or "Would you like to use **{value}**?"

    content = template.format(
        value=proposed_value
    )

    result = await cl.AskActionMessage(
        content=(
            f"### Step {step} of {total_steps}\n\n"
            f"## {content}\n\n"
            "You can keep this name or choose another one."
        ),
        actions=[
            cl.Action(
                name=f"keep_{field['key']}",
                label=f"Yes, use {proposed_value}",
                payload={
                    "decision": "keep",
                },
            ),
            cl.Action(
                name=f"edit_{field['key']}",
                label="Choose another name",
                payload={
                    "decision": "edit",
                },
            ),
        ],
        timeout=600,
    ).send()

    if result is None:
        return proposed_value

    decision = (
        result.get("payload", {})
        .get("decision")
    )

    if decision == "keep":
        return proposed_value

    if decision == "edit":
        return await ask_text_field(
            field,
            step=step,
            total_steps=total_steps,
            default_override=str(proposed_value),
        )

    return proposed_value